import tkinter as tk
from tkinter import messagebox, scrolledtext, filedialog
from tkinter import ttk
import threading
import time
import os
import sys
import json
import hashlib
import difflib
import re
import ctypes
from dotenv import load_dotenv
from PIL import ImageGrab
import pytesseract

# 导入自定义模块
from ocr_processor import OCRProcessor
from question_bank import QuestionBank
from api_client import QAClient
from runtime_settings import RuntimeSettings
from request_coordinator import RequestCoordinator

# 导入优化模块
from exceptions import (
    ConfigurationError, OCRError,
    APIError, CacheError, global_error_handler
)
from logger_setup import (
    setup_main_logger, setup_ui_logger, setup_ocr_logger,
    setup_api_logger, setup_performance_logger, setup_cache_logger
)
from memory_optimizer import (
    memory_monitor
)
from performance_monitor import (
    performance_monitor
)
from secure_config import SecureConfigManager
from ui_components import (
    ModernFrame, ModernButton, StatusIndicator, ProgressBar,
    CollapsibleFrame, TabbedInterface, SettingsGroup,
    LogViewer, add_tooltip, ModernMessageBox
)

# 获取基础目录
if getattr(sys, 'frozen', False):
    # 打包环境：使用 exe 所在目录
    BASE_DIR = os.path.dirname(sys.executable)
    # 资源文件目录（PyInstaller 临时解压目录）
    RESOURCE_DIR = getattr(sys, '_MEIPASS', BASE_DIR)
else:
    # 开发环境：使用脚本所在目录
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    RESOURCE_DIR = BASE_DIR

RECORDS_DIR = os.path.join(BASE_DIR, "records")
APP_CONFIG_PATH = os.path.join(BASE_DIR, "app_config.json")
CHOICE_PROFILE_LABELS = {
    "stable": "stable（稳定优先）",
    "fast+retry": "fast+retry（快速+补偿）",
    "fast-only": "fast-only（极速）",
}
LEGACY_CHOICE_TUNING_KEYS = (
    "choice_fast_enabled",
    "choice_retry_enabled",
    "choice_first_tokens",
    "choice_second_tokens",
    "choice_first_timeout",
    "choice_second_timeout",
    "choice_total_budget",
    "choice_fallback_enabled",
    "choice_fallback_tokens",
    "choice_fallback_timeout",
)


# 统一复用 OCRProcessor，避免 main.py 中重复实现
normalize_text = OCRProcessor.normalize_text
is_choice_question = OCRProcessor.is_choice_question
compact_choice_text = OCRProcessor.compact_choice_text


def _enable_windows_dpi_awareness():
    """在Windows上启用DPI感知，避免框选坐标与截图坐标错位。"""
    if os.name != "nt":
        return
    try:
        # Per-monitor v2，Win10+ 优先
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        # Per-monitor v1
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        # 系统级DPI感知（旧系统兜底）
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class RegionSelector(tk.Toplevel):
    def __init__(self, parent: tk.Tk, on_selected):
        super().__init__(parent)
        self.on_selected = on_selected
        self.start_x = 0
        self.start_y = 0
        self.rect_id = None

        self.attributes("-fullscreen", True)
        self.attributes("-alpha", 0.25)
        self.attributes("-topmost", True)
        self.configure(bg="black")
        self.overrideredirect(True)

        self.canvas = tk.Canvas(self, bg="black", highlightthickness=0, cursor="cross")
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.bind("<Escape>", lambda e: self.destroy())

    def on_press(self, event):
        self.start_x, self.start_y = event.x, event.y
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        self.rect_id = self.canvas.create_rectangle(
            self.start_x,
            self.start_y,
            self.start_x,
            self.start_y,
            outline="red",
            width=2,
        )

    def on_drag(self, event):
        if self.rect_id:
            self.canvas.coords(self.rect_id, self.start_x, self.start_y, event.x, event.y)

    def on_release(self, event):
        x1, y1 = self.start_x, self.start_y
        x2, y2 = event.x, event.y
        left, top = min(x1, x2), min(y1, y2)
        right, bottom = max(x1, x2), max(y1, y2)
        self.destroy()
        if right - left < 10 or bottom - top < 10:
            self.on_selected(None)
            return
        self.on_selected((left, top, right, bottom))


class RegionOutlineOverlay:
    """Use 4 thin top-level windows to draw a persistent red border."""

    def __init__(self, root: tk.Tk, on_move=None):
        self.root = root
        self.windows = []
        self.handles = []
        self.color = "#ff2a2a"
        self.thickness = 3
        self.handle_size = 12
        self.region = None
        self.on_move = on_move
        self._drag_start = None
        self._drag_origin_region = None
        self._drag_mode = "move"
        self._active_corner = None

    def show(self, region):
        self.hide()
        left, top, right, bottom = region
        width = max(2, right - left)
        height = max(2, bottom - top)
        t = self.thickness
        self.region = (left, top, right, bottom)

        # top, bottom, left, right edges
        self._create_edge(left, top, width, t)
        self._create_edge(left, bottom - t, width, t)
        self._create_edge(left, top, t, height)
        self._create_edge(right - t, top, t, height)
        self._create_handle(left, top, "nw")
        self._create_handle(right, top, "ne")
        self._create_handle(left, bottom, "sw")
        self._create_handle(right, bottom, "se")

    def _create_edge(self, x: int, y: int, w: int, h: int):
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=self.color)
        win.geometry(f"{max(1, w)}x{max(1, h)}+{x}+{y}")
        win.bind("<ButtonPress-1>", self._on_press)
        win.bind("<B1-Motion>", self._on_drag)
        win.bind("<ButtonRelease-1>", self._on_release)
        self.windows.append(win)

    def _create_handle(self, x: int, y: int, corner: str):
        hs = self.handle_size
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=self.color, cursor="size_nw_se" if corner in ("nw", "se") else "size_ne_sw")
        win.geometry(f"{hs}x{hs}+{x - hs // 2}+{y - hs // 2}")
        win.bind("<ButtonPress-1>", lambda e, c=corner: self._on_press(e, mode="resize", corner=c))
        win.bind("<B1-Motion>", self._on_drag)
        win.bind("<ButtonRelease-1>", self._on_release)
        self.handles.append((corner, win))

    def _apply_region(self, region):
        if len(self.windows) != 4:
            return
        left, top, right, bottom = region
        min_size = 20
        if right - left < min_size:
            right = left + min_size
        if bottom - top < min_size:
            bottom = top + min_size
        width = right - left
        height = bottom - top
        t = self.thickness
        geometries = [
            (left, top, width, t),  # top
            (left, bottom - t, width, t),  # bottom
            (left, top, t, height),  # left
            (right - t, top, t, height),  # right
        ]
        for win, (x, y, w, h) in zip(self.windows, geometries):
            if win.winfo_exists():
                win.geometry(f"{max(1, w)}x{max(1, h)}+{x}+{y}")
        hs = self.handle_size
        handle_positions = {
            "nw": (left - hs // 2, top - hs // 2),
            "ne": (right - hs // 2, top - hs // 2),
            "sw": (left - hs // 2, bottom - hs // 2),
            "se": (right - hs // 2, bottom - hs // 2),
        }
        for corner, win in self.handles:
            if win.winfo_exists():
                hx, hy = handle_positions[corner]
                win.geometry(f"{hs}x{hs}+{hx}+{hy}")
        self.region = (left, top, right, bottom)

    def _on_press(self, event, mode="move", corner=None):
        if not self.region:
            return
        self._drag_mode = mode
        self._active_corner = corner
        self._drag_start = (event.x_root, event.y_root)
        self._drag_origin_region = self.region

    def _on_drag(self, event):
        if not self._drag_start or not self._drag_origin_region:
            return
        dx = event.x_root - self._drag_start[0]
        dy = event.y_root - self._drag_start[1]
        left, top, right, bottom = self._drag_origin_region
        if self._drag_mode == "resize" and self._active_corner:
            if self._active_corner == "nw":
                moved = (left + dx, top + dy, right, bottom)
            elif self._active_corner == "ne":
                moved = (left, top + dy, right + dx, bottom)
            elif self._active_corner == "sw":
                moved = (left + dx, top, right, bottom + dy)
            else:  # se
                moved = (left, top, right + dx, bottom + dy)
        else:
            moved = (left + dx, top + dy, right + dx, bottom + dy)
        self._apply_region(moved)
        if self.on_move and self.region:
            self.on_move(self.region, False)

    def _on_release(self, _event):
        if self.region and self.on_move:
            self.on_move(self.region, True)
        self._drag_start = None
        self._drag_origin_region = None
        self._drag_mode = "move"
        self._active_corner = None

    def hide(self):
        for win in self.windows:
            try:
                if win.winfo_exists():
                    win.destroy()
            except tk.TclError:
                pass
        for _corner, win in self.handles:
            try:
                if win.winfo_exists():
                    win.destroy()
            except tk.TclError:
                pass
        self.windows = []
        self.handles = []
        self.region = None
        self._drag_start = None
        self._drag_origin_region = None
        self._drag_mode = "move"
        self._active_corner = None


class StudyAssistantApp:
    def __init__(self, root: tk.Tk):
        # 初始化日志系统
        self.logger = setup_main_logger()
        self.ui_logger = setup_ui_logger()
        self.ocr_logger = setup_ocr_logger()
        self.api_logger = setup_api_logger()
        self.performance_logger = setup_performance_logger()
        self.cache_logger = setup_cache_logger()
        
        self.logger.info("答题助手启动中...")
        
        # 初始化错误处理
        self._setup_error_handlers()
        
        # 初始化窗口
        self.root = root
        self.root.title("智能答题助手")
        self.root.geometry("1024x768")
        self.root.minsize(800, 600)
        
        # 加载配置（使用安全配置管理器）
        load_dotenv(override=False)
        try:
            self.config_manager = SecureConfigManager()
            self.config = self.config_manager.config
            profile = QAClient.normalize_choice_profile(
                self.config.get("choice_profile", QAClient.DEFAULT_CHOICE_PROFILE)
            )
            self.config["choice_profile"] = profile
            config_updated = False
            if not str(self.config.get("base_url", "")).strip():
                self.config["base_url"] = QAClient.DEFAULT_BASE_URL
                config_updated = True
            if not str(self.config.get("model", "")).strip():
                self.config["model"] = QAClient.DEFAULT_MODEL
                config_updated = True
            removed_legacy = False
            for key in LEGACY_CHOICE_TUNING_KEYS:
                if key in self.config:
                    self.config.pop(key, None)
                    removed_legacy = True
                    config_updated = True
            if config_updated:
                self.config_manager.update(self.config)
                self.config_manager.save_config()
            self.logger.info("配置加载成功")
        except Exception as e:
            self.logger.error(f"配置加载失败: {e}")
            self.config = {}
        
        if "api_enabled" not in self.config:
            self.config["api_enabled"] = False
        
        # 设置Tesseract路径
        tess_cmd = self.config.get("tesseract_cmd", "").strip() or os.getenv("TESSERACT_CMD", "").strip()
        if tess_cmd:
            pytesseract.pytesseract.tesseract_cmd = tess_cmd
            self.logger.info(f"Tesseract路径设置: {tess_cmd}")

        # 初始化组件
        self.client = QAClient(self.config)
        self.overlay = RegionOutlineOverlay(self.root, on_move=self.on_overlay_region_moved)

        # 清除旧缓存文件（已废弃API答案缓存机制）
        try:
            for _cache_file in ("cache.db", "cache.json"):
                _p = os.path.join(BASE_DIR, _cache_file)
                if os.path.exists(_p):
                    os.remove(_p)
        except Exception:
            pass
        
        # 初始化状态变量
        self.scan_region = None
        self.running = False
        self.scan_thread = None
        self.last_text = ""
        self.last_signature = ""
        self.last_query_ts = 0.0
        self._record_lock = threading.Lock()
        self._hotkeys_registered = False
        self._startup_messages_shown = False  # 防止重复显示启动信息
        self._closing = False
        
        # 请求锁和状态
        self._processing_shown = False  # 防止重复显示处理提示
        self._current_question_answered = False  # 跟踪当前题目是否已显示答案
        self.request_coordinator = RequestCoordinator()
        self._last_frame_hash = ""
        self._last_incomplete_signature = ""
        self._bank_answer_raw = ""  # 当前题库答案文本
        self._api_answer_raw = ""  # 当前API答案文本
        self._bank_ocr_text = ""  # 当前题库命中时的OCR原文
        self._bank_searched = False  # 本轮是否已搜过题库
        
        # 题库管理器
        self._question_bank = QuestionBank()
        
        # UI变量
        self.interval_var = tk.StringVar(value="0.2")
        self.lang_var = tk.StringVar(value="chi_sim")
        self.ocr_mode_var = tk.StringVar(value="auto")
        self.region_var = tk.StringVar(value="当前区域：未设置")
        self.save_records_var = tk.BooleanVar(value=True)
        self.choice_only_var = tk.BooleanVar(value=True)
        self.latest_only_var = tk.BooleanVar(value=True)
        self.choice_profile_var = tk.StringVar(
            value=QAClient.normalize_choice_profile(
                self.config.get("choice_profile", QAClient.DEFAULT_CHOICE_PROFILE)
            )
        )

        # 运行时快照：避免在后台线程直接读取Tk变量
        self.runtime_settings = RuntimeSettings(
            interval=self.interval_var.get(),
            lang=self.lang_var.get(),
            ocr_mode=self.ocr_mode_var.get(),
            choice_only=self.choice_only_var.get(),
        )
        
        # 启动性能监控
        performance_monitor.start_monitoring(report_interval=30.0)
        
        # 启动内存监控
        memory_monitor.start_monitoring()
        
        # 构建UI
        self.build_ui()
        self._auto_load_question_bank()
        self._update_bank_info()
        self.check_tesseract_availability()
        self.register_hotkeys()
        self.setup_hotkeys()
        self._schedule_runtime_settings_sync()
        
        # 记录启动完成
        self.logger.info("答题助手启动完成")
        performance_monitor.increment_counter("app_startup")
    
    def _setup_error_handlers(self):
        """设置错误处理器"""
        # 注册错误回调
        global_error_handler.register_callback(
            ConfigurationError, 
            self._handle_config_error
        )
        global_error_handler.register_callback(
            OCRError, 
            self._handle_ocr_error
        )
        global_error_handler.register_callback(
            APIError, 
            self._handle_api_error
        )
        global_error_handler.register_callback(
            CacheError, 
            self._handle_cache_error
        )
    
    def _handle_config_error(self, error: ConfigurationError, context: dict = None):
        """处理配置错误"""
        self.logger.error(f"配置错误: {error}")
        self.ui_logger.error(f"配置错误: {error.message}")
    
    def _handle_ocr_error(self, error: OCRError, context: dict = None):
        """处理OCR错误"""
        self.logger.error(f"OCR错误: {error}")
        self.ocr_logger.error(f"OCR处理失败: {error.message}")
    
    def _handle_api_error(self, error: APIError, context: dict = None):
        """处理API错误"""
        self.logger.error(f"API错误: {error}")
        self.api_logger.error(f"API调用失败: {error.message}")
    
    def _handle_cache_error(self, error: CacheError, context: dict = None):
        """处理缓存错误"""
        self.logger.error(f"缓存错误: {error}")
        self.cache_logger.error(f"缓存操作失败: {error.message}")

    def build_ui(self):
        # 创建主容器
        main_container = ModernFrame(self.root, padding=10)
        main_container.pack(fill=tk.BOTH, expand=True)
        
        # 创建标签页界面
        self.notebook = TabbedInterface(main_container)
        self.notebook.pack(fill=tk.BOTH, expand=True)
        
        # 基础操作页
        basic_tab = self.notebook.add_tab("基础操作")
        self._build_basic_ui(basic_tab)
        
        # 高级设置页
        advanced_tab = self.notebook.add_tab("高级设置")
        self._build_advanced_ui(advanced_tab)
        
        # 监控与日志页
        monitor_tab = self.notebook.add_tab("监控与日志")
        self._build_monitor_ui(monitor_tab)
    
    def _build_basic_ui(self, parent):
        """构建基础操作界面"""
        # 工具栏 - 使用普通Frame避免ModernFrame的pack问题
        toolbar = ttk.Frame(parent)
        toolbar.pack(fill=tk.X, pady=(10, 10))
        
        # 第一行按钮
        row1 = ttk.Frame(toolbar)
        row1.pack(fill=tk.X, pady=(0, 5))
        
        btn1 = ModernButton(row1, text="框选区域", command=self.pick_region)
        btn1.pack(side=tk.LEFT, padx=2)
        add_tooltip(btn1, "框选屏幕识别区域")
        
        btn2 = ModernButton(row1, text="使用全屏", command=self.use_fullscreen)
        btn2.pack(side=tk.LEFT, padx=2)
        add_tooltip(btn2, "使用全屏识别")
        
        btn3 = tk.Button(row1, text="开始识别", command=self.start, 
                       bg="#4CAF50", fg="white", padx=15, pady=5)
        btn3.pack(side=tk.LEFT, padx=2)
        add_tooltip(btn3, "开始OCR识别")
        
        btn4 = tk.Button(row1, text="停止识别", command=self.stop,
                       bg="#f44336", fg="white", padx=15, pady=5)
        btn4.pack(side=tk.LEFT, padx=2)
        add_tooltip(btn4, "停止识别")
        
        # 第二行按钮
        row2 = ttk.Frame(toolbar)
        row2.pack(fill=tk.X)
        
        btn5 = ModernButton(row2, text="API设置", command=self.set_api_config)
        btn5.pack(side=tk.LEFT, padx=2)
        add_tooltip(btn5, "配置API密钥和参数")
        
        btn6 = ModernButton(row2, text="导入题库", command=self.import_question_bank)
        btn6.pack(side=tk.LEFT, padx=2)
        add_tooltip(btn6, "导入本地题库文件")
        
        btn7 = ModernButton(row2, text="设置 Tesseract", command=self.set_tesseract_path)
        btn7.pack(side=tk.LEFT, padx=2)
        add_tooltip(btn7, "设置OCR引擎路径")
        
        # 状态栏
        status_frame = ttk.Frame(parent)
        status_frame.pack(fill=tk.X, pady=(0, 15))
        
        # 状态指示器
        self.status_indicator = StatusIndicator(status_frame)
        self.status_indicator.pack(side=tk.LEFT, padx=(0, 20))
        
        # 区域信息
        tk.Label(status_frame, text="识别区域:").pack(side=tk.LEFT, padx=(0, 5))
        self.region_label = tk.Label(status_frame, textvariable=self.region_var, fg="blue")
        self.region_label.pack(side=tk.LEFT, padx=(0, 20))

        # 题库信息
        tk.Label(status_frame, text="已导入题库:").pack(side=tk.LEFT, padx=(0, 5))
        self.bank_info_var = tk.StringVar(value="无")
        self.bank_info_label = tk.Label(status_frame, textvariable=self.bank_info_var, fg="#2e7d32")
        self.bank_info_label.pack(side=tk.LEFT)
        
        # 主要内容区域 - 上下布局
        content_frame = ttk.Frame(parent)
        content_frame.pack(fill=tk.BOTH, expand=True)
        
        # 上方：OCR结果
        ocr_frame = ttk.Frame(content_frame)
        ocr_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 5))
        
        tk.Label(ocr_frame, text="OCR识别结果", font=("Microsoft YaHei", 10, "bold")).pack(anchor="w", pady=(0, 5))
        self.ocr_view = scrolledtext.ScrolledText(
            ocr_frame, height=6, wrap=tk.WORD, font=("Microsoft YaHei", 9)
        )
        self.ocr_view.pack(fill=tk.BOTH, expand=True)
        
        # 下方：答案显示
        answer_frame = ttk.Frame(content_frame)
        answer_frame.pack(fill=tk.BOTH, expand=True, pady=(5, 0))
        
        tk.Label(answer_frame, text="答案结果", font=("Microsoft YaHei", 10, "bold")).pack(anchor="w", pady=(0, 5))
        self.answer_view = scrolledtext.ScrolledText(
            answer_frame, height=6, wrap=tk.WORD, font=("Microsoft YaHei", 9)
        )
        self.answer_view.pack(fill=tk.BOTH, expand=True)
    
    def _build_advanced_ui(self, parent):
        """构建高级设置界面"""
        # OCR设置组
        ocr_group = SettingsGroup(parent, "OCR设置", expanded=True)
        ocr_group.pack(fill=tk.X, pady=(10, 10))
        
        ocr_group.add_setting("OCR模式:", "combobox", self.ocr_mode_var, 
                             values=["auto", "fast", "accurate"])
        ocr_group.add_setting("识别语言:", "entry", self.lang_var)
        ocr_group.add_setting("扫描间隔(秒):", "entry", self.interval_var)
        
        # 识别选项组
        options_group = SettingsGroup(parent, "识别选项", expanded=True)
        options_group.pack(fill=tk.X, pady=(10, 10))
        
        options_group.add_setting("仅识别选择题:", "checkbutton", self.choice_only_var)
        options_group.add_setting("自动保存记录:", "checkbutton", self.save_records_var)

        # API档位组
        profile_group = SettingsGroup(parent, "API档位", expanded=True)
        profile_group.pack(fill=tk.X, pady=(10, 10))
        profile_hint = tk.Label(
            profile_group.content_frame,
            text="选择题调用策略：默认 stable。切换后立即生效并自动保存。",
            justify="left",
        )
        profile_hint.pack(anchor="w", pady=(0, 6))
        for key, text in CHOICE_PROFILE_LABELS.items():
            ttk.Radiobutton(
                profile_group.content_frame,
                text=text,
                variable=self.choice_profile_var,
                value=key,
                command=self.on_choice_profile_changed,
            ).pack(anchor="w", pady=2)
        
        # 性能设置组
        perf_group = SettingsGroup(parent, "性能设置", expanded=False)
        perf_group.pack(fill=tk.X, pady=(10, 10))
        
        # 缓存大小显示
        self.cache_info_label = tk.Label(perf_group.content_frame, text="缓存信息: 加载中...")
        self.cache_info_label.pack(anchor="w", pady=5)
        
        # 缓存详细统计
        self.cache_detail_label = tk.Label(perf_group.content_frame, text="", justify="left")
        self.cache_detail_label.pack(anchor="w", pady=2)
        
        # 缓存管理按钮
        cache_button_frame = ttk.Frame(perf_group.content_frame)
        cache_button_frame.pack(fill=tk.X, pady=5)
        
        ttk.Button(cache_button_frame, text="清空临时数据", command=self.clear_temp_data).pack(side=tk.LEFT, padx=(0, 5))
        
        def update_cache_info():
            try:
                self.cache_detail_label.config(text="题库已加载：%d 题" % self._question_bank.size())
            except Exception:
                pass
            self._safe_after(3000, update_cache_info)
        
        update_cache_info()
    
    def _build_monitor_ui(self, parent):
        """构建监控与日志界面"""
        # 性能指标框架
        perf_frame = ModernFrame(parent, padding=5)
        perf_frame.pack(fill=tk.X, pady=(10, 10))
        
        tk.Label(perf_frame, text="性能指标", font=("Microsoft YaHei", 10, "bold")).pack(anchor="w")
        
        # 创建性能指标显示
        self.perf_labels = {}
        perf_metrics = ["API响应时间", "OCR处理时间", "缓存命中率", "内存使用"]
        
        for i, metric in enumerate(perf_metrics):
            frame = ModernFrame(perf_frame)
            frame.pack(fill=tk.X, pady=2)
            
            tk.Label(frame, text=f"{metric}:", width=15, anchor="w").pack(side=tk.LEFT)
            label = tk.Label(frame, text="--", fg="blue")
            label.pack(side=tk.LEFT)
            self.perf_labels[metric] = label
        
        # 日志查看器
        log_frame = ModernFrame(parent, padding=5)
        log_frame.pack(fill=tk.BOTH, expand=True, pady=(10, 10))
        
        tk.Label(log_frame, text="系统日志", font=("Microsoft YaHei", 10, "bold")).pack(anchor="w")
        
        self.log_viewer = LogViewer(log_frame, height=15)
        self.log_viewer.pack(fill=tk.BOTH, expand=True, pady=(5, 0))
        
        # 定期更新性能指标
        self._update_performance_metrics()
    
    def _update_performance_metrics(self):
        """更新性能指标显示"""
        try:
            report = performance_monitor.get_performance_report()
            kpi = report.get('kpi', {})
            
            # 更新API响应时间
            if 'api' in kpi:
                self.perf_labels["API响应时间"].config(
                    text=f"{kpi['api']['avg_response_time']:.2f}秒"
                )
            
            # 更新OCR处理时间
            if 'ocr' in kpi:
                self.perf_labels["OCR处理时间"].config(
                    text=f"{kpi['ocr']['avg_processing_time']:.2f}秒"
                )
            
            # 更新缓存命中率
            if 'cache' in kpi:
                self.perf_labels["缓存命中率"].config(
                    text=f"{kpi['cache']['hit_rate']:.1f}%"
                )
            
            # 更新内存使用
            if 'memory' in kpi:
                self.perf_labels["内存使用"].config(
                    text=f"{kpi['memory']['avg_usage_mb']:.1f}MB"
                )
            
        except Exception as e:
            self.logger.error(f"更新性能指标失败: {e}")
        
        # 每5秒更新一次
        self._safe_after(5000, self._update_performance_metrics)
        
        # 初始化日志 - 只显示一次
        if not self._startup_messages_shown:
            self.log("程序已启动。请先框选区域或选择全屏。")
            self.log(f"学习记录保存目录：{RECORDS_DIR}")
            self._startup_messages_shown = True
        
    def log(self, msg: str):
        """记录日志到多个位置"""
        timestamp = time.strftime('%H:%M:%S')
        formatted_msg = f"[{timestamp}] {msg}"
        
        # 记录到主日志
        self.logger.info(msg)
        
        # 记录到UI日志查看器（如果存在）
        if hasattr(self, 'log_viewer'):
            self.log_viewer.add_log(msg, "INFO")

    def check_tesseract_availability(self):
        """检查Tesseract是否可用"""
        try:
            import subprocess
            result = subprocess.run([pytesseract.pytesseract.tesseract_cmd, "--version"], 
                                  capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                version = result.stdout.split()[1] if result.stdout else "未知版本"
                self.log(f"Tesseract OCR 已就绪 (版本: {version})")
            else:
                self.log("警告：Tesseract OCR 可能未正确安装")
                self.log("请点击 '设置 Tesseract 路径' 按钮配置正确的路径")
        except FileNotFoundError:
            self.log("警告：未找到 Tesseract OCR")
            self.log("请先安装 Tesseract OCR 或点击 '设置 Tesseract 路径' 按钮")
        except subprocess.TimeoutExpired:
            self.log("警告：Tesseract OCR 启动超时")
        except Exception as e:
            self.log(f"Tesseract 检查异常：{e}")

    def register_hotkeys(self):
        try:
            import keyboard
        except ImportError:
            if not self._startup_messages_shown:
                self.log("未安装 keyboard 时无全局快捷键。执行：pip install keyboard")
            return
        try:
            keyboard.add_hotkey("ctrl+shift+f9", self._on_hotkey_toggle, suppress=False)
            self._hotkeys_registered = True
            if not self._startup_messages_shown:
                self.log("快捷键 Ctrl+Shift+F9：开始/停止识别（若无效可尝试管理员运行）。")
        except Exception as exc:
            if not self._startup_messages_shown:
                self.log(f"快捷键注册失败：{exc}")

    def _on_hotkey_toggle(self):
        try:
            self._safe_after(0, self.toggle_scan)
        except tk.TclError:
            pass

    def setup_hotkeys(self):
        """设置快捷键绑定"""
        # 本地快捷键
        self.root.bind('<Control-F1>', lambda e: self.show_help())
        self.root.bind('<Control-space>', lambda e: self.toggle_scan())
        self.root.bind('<Control-r>', lambda e: self.pick_region())
        self.root.bind('<Control-f>', lambda e: self.use_fullscreen())
        self.root.bind('<Control-i>', lambda e: self.import_question_bank())
        self.root.bind('<Control-s>', lambda e: self.save_current_record())
        self.root.bind('<Escape>', lambda e: self.stop())
        self.root.bind('<F5>', lambda e: self.clear_previous_answer())
        
        # 显示快捷键提示 - 只显示一次
        if not self._startup_messages_shown:
            self.log("快捷键已启用：")
            self.log("  Ctrl+Space - 开始/停止识别")
            self.log("  Ctrl+R - 框选区域")
            self.log("  Ctrl+F - 使用全屏")
            self.log("  Ctrl+I - 导入题库")
            self.log("  Ctrl+S - 保存记录")
            self.log("  Esc - 停止识别")
            self.log("  F5 - 清除答案")
            self.log("  Ctrl+F1 - 显示帮助")

    def cleanup_hotkeys(self):
        if not self._hotkeys_registered:
            return
        try:
            import keyboard

            keyboard.unhook_all()
        except Exception:
            pass
        self._hotkeys_registered = False

    def show_help(self):
        """显示帮助信息"""
        help_text = """
答题助手 - 快捷键指南

本地快捷键：
  Ctrl+Space    - 开始/停止识别
  Ctrl+R        - 框选区域
  Ctrl+F        - 使用全屏
  Ctrl+I        - 导入题库
  Ctrl+S        - 保存记录
  Esc           - 停止识别
  F5            - 清除答案
  Ctrl+F1       - 显示帮助

全局快捷键（需要keyboard库）：
  Ctrl+Shift+F9 - 开始/停止识别

使用提示：
1. 首次使用请先设置Tesseract路径
2. 可以导入题库文件提高准确率
3. 建议配置API以获得智能分析能力
4. 支持多种题库格式：txt、json、csv
        """
        messagebox.showinfo("帮助", help_text)

    def toggle_scan(self):
        if self.running:
            self.stop()
        else:
            self.start()

    def _safe_after(self, delay_ms: int, callback, *args):
        """安全调度UI回调，避免窗口关闭后的TclError。"""
        if self._closing:
            return
        try:
            if not self.root.winfo_exists():
                return
            self.root.after(delay_ms, lambda: self._invoke_if_alive(callback, *args))
        except tk.TclError:
            pass

    def _invoke_if_alive(self, callback, *args):
        if self._closing:
            return
        try:
            if self.root.winfo_exists():
                callback(*args)
        except tk.TclError:
            pass

    def _sync_runtime_settings(self):
        """在UI线程刷新运行时快照，供后台线程读取。"""
        try:
            interval = self.interval_var.get()
            lang = self.lang_var.get()
            ocr_mode = self.ocr_mode_var.get()
            choice_only = self.choice_only_var.get()
        except tk.TclError:
            return

        self.runtime_settings.sync(interval, lang, ocr_mode, choice_only)

    def _schedule_runtime_settings_sync(self):
        self._sync_runtime_settings()
        self._safe_after(500, self._schedule_runtime_settings_sync)

    def _get_runtime_snapshot(self):
        return self.runtime_settings.get_snapshot()

    def _get_scan_interval(self) -> float:
        """读取扫描间隔，运行中出现非法值时自动回退到安全值。"""
        return self.runtime_settings.get_interval()

    def on_close(self):
        self._closing = True
        self.stop()
        try:
            performance_monitor.stop_monitoring()
        except Exception:
            pass
        try:
            memory_monitor.stop_monitoring()
        except Exception:
            pass
        self.cleanup_hotkeys()
        self.overlay.hide()
        self.root.destroy()

    def save_app_config(self):
        try:
            # 优先使用安全配置管理器保存，敏感字段会自动加密
            if hasattr(self, "config_manager") and self.config_manager:
                self.config_manager.update(self.config)
                self.config_manager.save_config()
            else:
                with open(APP_CONFIG_PATH, "w", encoding="utf-8") as f:
                    json.dump(self.config, f, ensure_ascii=False, indent=2)
        except Exception as exc:
            self.log(f"保存配置失败：{exc}")


    def append_study_record(self, ocr_text: str, analysis: str) -> None:
        rec = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "ocr": ocr_text,
            "analysis": analysis,
        }
        os.makedirs(RECORDS_DIR, exist_ok=True)
        path = os.path.join(RECORDS_DIR, "study_log.jsonl")
        line = json.dumps(rec, ensure_ascii=False) + "\n"
        with self._record_lock:
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)

    def save_current_record(self):
        ocr = self.ocr_view.get("1.0", tk.END).strip()
        analysis = self.answer_view.get("1.0", tk.END).strip()
        
        if len(ocr) < 4:
            ModernMessageBox.show_warning("提示", "OCR 区域内容太少，无法保存。")
            return
        if len(analysis) < 10:
            ModernMessageBox.show_warning("提示", "解析区域内容太少，请先完成一次识别。")
            return
        self.append_study_record(ocr, analysis)
        self.log("已手动保存当前界面内容到 study_log.jsonl。")
        ModernMessageBox.show_info("已保存", f"已写入：\n{os.path.join(RECORDS_DIR, 'study_log.jsonl')}")

    def pick_region(self):
        self.root.withdraw()
        self.overlay.hide()
        self._safe_after(
            100,
            lambda: RegionSelector(self.root, self.on_region_selected),
        )

    def on_region_selected(self, region):
        self.root.deiconify()
        if not region:
            self.log("框选取消或区域过小。")
            return
        self.scan_region = region
        self.region_var.set(f"当前区域：{region}")
        self.log(f"区域已设置：{region}")
        self.overlay.show(region)

    def on_overlay_region_moved(self, region, finished: bool):
        region_int = tuple(int(v) for v in region)
        self.scan_region = region_int
        self.region_var.set(f"当前区域：{region_int}")
        if finished:
            self.log(f"区域已微调：{region_int}")

    def use_fullscreen(self):
        img = ImageGrab.grab()
        self.scan_region = (0, 0, img.width, img.height)
        self.region_var.set(f"当前区域：全屏 {self.scan_region}")
        self.log("已切换到全屏扫描。")
        self.overlay.show(self.scan_region)

    def set_tesseract_path(self):
        path = filedialog.askopenfilename(
            title="选择 tesseract.exe",
            filetypes=[("Executable", "*.exe"), ("All Files", "*.*")],
        )
        if not path:
            return
        
        # 验证路径是否有效
        if not os.path.exists(path):
            messagebox.showerror("错误", f"文件不存在：{path}")
            return
            
        try:
            # 测试tesseract是否可以运行
            import subprocess
            result = subprocess.run([path, "--version"], 
                                  capture_output=True, text=True, timeout=5)
            if result.returncode != 0:
                messagebox.showerror("错误", f"Tesseract无法正常运行：\n{result.stderr}")
                return
                
            pytesseract.pytesseract.tesseract_cmd = path
            self.config["tesseract_cmd"] = path
            self.save_app_config()
            version = result.stdout.split()[1] if result.stdout else "未知版本"
            self.log(f"Tesseract 路径已更新：{path} (版本: {version})")
            messagebox.showinfo("成功", f"Tesseract 路径已设置。\n版本：{version}")
        except subprocess.TimeoutExpired:
            messagebox.showerror("错误", "Tesseract 启动超时，请检查路径是否正确。")
        except Exception as e:
            messagebox.showerror("错误", f"设置Tesseract时出错：{e}")

    def on_choice_profile_changed(self):
        profile = QAClient.normalize_choice_profile(self.choice_profile_var.get())
        self.choice_profile_var.set(profile)
        self.config["choice_profile"] = profile
        self.save_app_config()
        self.client.apply_choice_profile(profile)
        self.log(f"API档位已切换：{profile}")

    def _apply_api_config_now(self, api_key: str, base_url: str, model: str):
        profile = QAClient.normalize_choice_profile(
            self.choice_profile_var.get() or self.config.get("choice_profile")
        )
        self.config["api_key"] = api_key
        self.config["base_url"] = base_url
        self.config["model"] = model
        self.config["choice_profile"] = profile
        for key in LEGACY_CHOICE_TUNING_KEYS:
            self.config.pop(key, None)
        self.save_app_config()
        self.client.update_config(api_key, base_url, model, tuning={"choice_profile": profile})

    def set_api_config(self):
        """打开API配置对话框"""
        dialog = tk.Toplevel(self.root)
        dialog.title("API设置")
        dialog.geometry("560x420")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        
        # 居中显示
        dialog.update_idletasks()
        x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
        y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
        dialog.geometry(f"+{x}+{y}")
        
        # 创建输入框和标签
        frame = tk.Frame(dialog, padx=20, pady=20)
        frame.pack(fill=tk.BOTH, expand=True)
        
        # API Key
        tk.Label(frame, text="API Key:", anchor="w").pack(fill=tk.X, pady=(0, 5))
        api_key_var = tk.StringVar(value=self.config.get("api_key", ""))
        api_key_entry = tk.Entry(frame, textvariable=api_key_var, width=60, show="*")
        api_key_entry.pack(fill=tk.X, pady=(0, 15))
        
        # Base URL
        tk.Label(frame, text="Base URL:", anchor="w").pack(fill=tk.X, pady=(0, 5))
        base_url_var = tk.StringVar(value=self.config.get("base_url", self.client.base_url))
        base_url_entry = tk.Entry(frame, textvariable=base_url_var, width=60)
        base_url_entry.pack(fill=tk.X, pady=(0, 15))
        
        # Model
        tk.Label(frame, text="Model:", anchor="w").pack(fill=tk.X, pady=(0, 5))
        model_var = tk.StringVar(value=self.config.get("model", self.client.model))
        model_entry = tk.Entry(frame, textvariable=model_var, width=60)
        model_entry.pack(fill=tk.X, pady=(0, 8))

        # API获取答案开关
        api_enabled_var = tk.BooleanVar(value=self.config.get("api_enabled", False))
        api_enabled_cb = ttk.Checkbutton(
            frame,
            text="启用API获取答案（开启后调用大模型，关闭时仅使用题库搜题）",
            variable=api_enabled_var,
        )
        api_enabled_cb.pack(anchor="w", pady=(0, 8))

        tk.Label(
            frame,
            text="提示：选择题加速参数已迁移到“高级设置 -> API档位”。",
            fg="#666666",
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 10))
        
        # 按钮框架
        button_frame = tk.Frame(frame)
        button_frame.pack(fill=tk.X, pady=(10, 0))
        
        def test_connection():
            """测试API连接"""
            api_key = api_key_var.get().strip()
            base_url = base_url_var.get().strip()
            model = model_var.get().strip()
            
            if not base_url or not model:
                messagebox.showwarning("警告", "请至少填写 Base URL 和 Model")
                return
            
            # 创建临时客户端测试连接
            temp_client = QAClient()
            profile = QAClient.normalize_choice_profile(self.choice_profile_var.get())
            temp_client.update_config(api_key, base_url, model, tuning={"choice_profile": profile})
            
            try:
                test_question = "以下哪项是字母题测试？A.甲 B.乙 C.丙 D.丁"
                result = temp_client.answer(test_question) if api_key else "未配置API Key"
                if "未配置" in result or "失败" in result:
                    messagebox.showerror("测试失败", f"API连接测试失败：\n{result}")
                else:
                    messagebox.showinfo("测试成功", "API连接测试成功！\n配置有效。")
            except Exception as e:
                messagebox.showerror("测试失败", f"API连接测试失败：\n{str(e)}")
        
        def save_config():
            """保存配置"""
            api_key = api_key_var.get().strip()
            base_url = base_url_var.get().strip()
            model = model_var.get().strip()
            api_enabled = api_enabled_var.get()
            
            if not base_url or not model:
                messagebox.showwarning("警告", "请至少填写 Base URL 和 Model")
                return
            
            self.config["api_enabled"] = api_enabled
            self._apply_api_config_now(api_key, base_url, model)
            
            self.log(f"API配置已更新（API获取答案：{'开启' if api_enabled else '关闭'}）")
            messagebox.showinfo("成功", "API配置已保存并立即生效。")
            dialog.destroy()

        def apply_live(*_args):
            self.config["api_enabled"] = api_enabled_var.get()
            self._apply_api_config_now(
                api_key_var.get().strip(),
                base_url_var.get().strip(),
                model_var.get().strip(),
            )

        for var in (api_key_var, base_url_var, model_var):
            var.trace_add("write", apply_live)
        
        # 按钮
        tk.Button(button_frame, text="测试连接", command=test_connection).pack(side=tk.LEFT, padx=(0, 10))
        tk.Button(button_frame, text="保存", command=save_config).pack(side=tk.LEFT, padx=(0, 10))
        tk.Button(button_frame, text="取消", command=dialog.destroy).pack(side=tk.LEFT)
        
        # 绑定回车键
        dialog.bind('<Return>', lambda e: save_config())
        dialog.bind('<Escape>', lambda e: dialog.destroy())

    def start(self):
        if self.running:
            return
        if not self.scan_region:
            messagebox.showwarning("提示", "请先框选区域或选择全屏。")
            return
        try:
            interval = float(self.interval_var.get())
            if interval < 0.2:
                raise ValueError
        except ValueError:
            messagebox.showerror("错误", "间隔必须是 >= 0.2 的数字。")
            return

        self._sync_runtime_settings()

        self.running = True
        self.last_text = ""
        self.last_signature = ""
        self.last_query_ts = 0.0
        self.request_coordinator.clear()
        self._candidate_answer = ""
        self._candidate_hits = 0
        self._bank_answer_raw = ""
        self._api_answer_raw = ""
        self._bank_searched = False
        self._last_frame_hash = ""
        self._last_incomplete_signature = ""
        if self.scan_region:
            self.overlay.show(self.scan_region)
        self.log("开始实时识别。")
        self.scan_thread = threading.Thread(target=self.scan_loop, daemon=True)
        self.scan_thread.start()

    def stop(self):
        self.running = False
        self.request_coordinator.clear()
        if self.scan_thread and self.scan_thread.is_alive():
            self.scan_thread.join(timeout=0.5)
        self.scan_thread = None
        self.overlay.hide()
        self.log("已停止识别。")

    def scan_loop(self):
        while self.running:
            try:
                interval, lang, ocr_mode, choice_only = self._get_runtime_snapshot()
                img = ImageGrab.grab(bbox=self.scan_region)
                frame_hash = self.compute_frame_hash(img)
                if frame_hash == self._last_frame_hash:
                    time.sleep(interval)
                    continue
                self._last_frame_hash = frame_hash
                cleaned = self.run_ocr_with_mode(img, lang, ocr_mode, choice_only)

                self._safe_after(0, self.update_ocr_view, cleaned)
                # 优化：降低最小文本长度要求，提高敏感度
                if len(cleaned) < 6:
                    time.sleep(interval)
                    continue

                if choice_only and not is_choice_question(cleaned):
                    time.sleep(interval)
                    continue

                # 选择题加速处理：默认启用，取消后支持所有题型
                is_choice = is_choice_question(cleaned)
                
                # 如果是选择题，使用加速处理
                if is_choice:
                    compact_text = compact_choice_text(cleaned)
                    # 选择题使用更短的间隔 - 进一步优化
                    query_interval = 0.03  # 选择题极速间隔
                else:
                    compact_text = cleaned  # 非选择题使用完整文本
                    query_interval = 0.08   # 非选择题优化间隔
                
                # 根据题型调整处理策略
                if choice_only and not is_choice:
                    time.sleep(interval)
                    continue
                
                # 检查题目是否发生变化（使用签名去抖，减少OCR轻微抖动触发的重复请求）
                signature = self._question_signature(compact_text)
                is_new_question = not self._is_same_signature(signature, self.last_signature)
                
                # 检查当前题目是否已经显示过答案，如果已显示且题目未变化则跳过
                if not is_new_question and self._current_question_answered:
                    # 当前题目已显示过答案且题目未变化，跳过处理
                    time.sleep(interval)
                    continue
                
                # 只有当题目发生变化时才重新处理，避免重复API调用
                if is_new_question and (time.time() - self.last_query_ts) > query_interval:
                    self.last_text = compact_text
                    self.last_signature = signature
                    self.last_query_ts = time.time()
                    
                    # 重置当前题目的答案状态
                    self._current_question_answered = False
                    self._candidate_answer = ""
                    self._candidate_hits = 0
                    
                    # 检测到新题目时，清除之前的答案显示
                    if self._bank_answer_raw or self._api_answer_raw:
                        self._safe_after(0, self.clear_previous_answer)

                # 标记新题目题库待搜索
                if is_new_question:
                    self._bank_searched = False

                question_complete = True
                if is_choice and not self._has_complete_choice_structure(compact_text):
                    question_complete = False
                    if signature != self._last_incomplete_signature:
                        self._last_incomplete_signature = signature
                        self._safe_after(0, lambda: self.log("题面可能不完整，已继续识别（本次仅尝试精确题库匹配）。"))
                else:
                    self._last_incomplete_signature = ""

                # 题库查找：优先级最高；题面不完整时仅做精确匹配避免误命中
                bank_answer = self._question_bank.find_answer(compact_text, allow_fuzzy=question_complete)
                # 题库命中 → 先展示 [题库] 答案，同时并行调用 API 获取校验答案
                if bank_answer:
                    self._bank_searched = True
                    self._safe_after(
                        0,
                        lambda c=cleaned, a=bank_answer: self.handle_bank_answer(c, a),
                    )
                elif is_new_question and not self._bank_searched:
                    self._bank_searched = True
                    self._safe_after(0, self._show_no_bank_answer)
                # 题库未命中 or 已展示题库 → 都走 API
                if is_new_question:
                    self.submit_answer_request(compact_text, cleaned)
            except Exception as exc:
                self._safe_after(0, lambda e=exc: self.log(f"识别出错：{e}"))
            time.sleep(self._get_scan_interval())

    def run_ocr_with_mode(self, img, lang: str, mode: str, choice_only: bool) -> str:
        if mode == "fast":
            return normalize_text(self.ocr_fast(img, lang))
        if mode == "accurate":
            return normalize_text(self.ocr_accurate(img, lang))
        # auto: 简单有效的智能策略
        quick = normalize_text(self.ocr_fast(img, lang))
        # 优化：更宽松的快速模式条件，减少不必要的精确识别
        if len(quick) >= 6 and (not choice_only or is_choice_question(quick)):
            return quick
        # 如果快速模式结果太短，尝试精确模式
        accurate = normalize_text(self.ocr_accurate(img, lang))
        return accurate if len(accurate) >= len(quick) else quick

    def ocr_fast(self, img, lang: str) -> str:
        fast_img = img.convert("L")
        return pytesseract.image_to_string(fast_img, lang=lang, config="--oem 1 --psm 7")

    def ocr_accurate(self, img, lang: str) -> str:
        accurate_img = img.convert("L")
        return pytesseract.image_to_string(accurate_img, lang=lang, config="--oem 1 --psm 6")

    def submit_answer_request(self, compact_text: str, ocr_text: str):
        if not self.running:
            return
        if not self.config.get("api_enabled", False):
            return
        accepted = self.request_coordinator.submit_or_queue(
            compact_text, ocr_text
        )
        if not accepted:
            return
        
        if not self._processing_shown:
            self._safe_after(0, lambda: self.log("正在获取云端答案..."))
            self._processing_shown = True
        
        worker = threading.Thread(
            target=self._answer_worker,
            args=(compact_text, ocr_text),
            daemon=True,
        )
        worker.start()

    def _answer_worker(self, compact_text: str, ocr_text: str):
        try:
            answer = self.client.answer(ocr_text)
            answer = self._normalize_answer_text(answer)
            if not answer:
                raise Exception("API未返回有效结果")

            if not self.running:
                return
            
            self._safe_after(0, lambda: self.log(f"获得API答案: {answer}"))
            self._safe_after(0, lambda c=ocr_text, a=answer: self._on_answer_done(c, a))
        except Exception as e:
            error_msg = f"API请求失败：{str(e)}"
            self._safe_after(0, lambda: self.log(error_msg))
            self._safe_after(0, lambda: self._on_answer_error(compact_text))

    @staticmethod
    def _question_signature(text: str) -> str:
        """将OCR文本归一化为稳定签名，减少轻微噪声触发的重复API请求。"""
        s = (text or "").strip().upper()
        if not s:
            return ""
        s = s.replace(" AL ", " AI ")
        # 仅保留中文、英数和常见选项符号，压缩空白
        s = re.sub(r"[^\u4e00-\u9fa5A-Z0-9%\.、:\-（）\(\)\?\s]", " ", s)
        s = re.sub(r"\s+", " ", s).strip()
        return s[:260]

    @staticmethod
    def _has_complete_choice_structure(text: str) -> bool:
        """识别题面是否包含完整选择题结构（至少 A/B/C/D 四个选项）。"""
        s = normalize_text(text or "")
        if len(s) < 20:
            return False
        labels = re.findall(r"(?:^|\s)([A-DＡ-Ｄ])[\.\、\)\:\s]", s, flags=re.IGNORECASE)
        mapped = {x.upper().translate(str.maketrans("ＡＢＣＤ", "ABCD")) for x in labels}
        return {"A", "B", "C", "D"}.issubset(mapped)


    @staticmethod
    def _is_same_signature(current: str, previous: str) -> bool:
        """轻量相似度去抖：OCR小幅波动不触发新请求。"""
        if not current or not previous:
            return False
        if current == previous:
            return True
        ratio = difflib.SequenceMatcher(None, current, previous).ratio()
        return ratio >= 0.93

    def _on_answer_error(self, compact_text: str):
        if not self.running:
            return
        self._processing_shown = False
        self.log("API请求未返回结果，建议检查：1.网络 2.API Key 3.题目文字是否完整")

        pending_request = self.request_coordinator.finish_and_get_pending()
        if pending_request:
            compact, ocr = pending_request
            self.submit_answer_request(compact, ocr)

    def _on_answer_done(self, ocr_text: str, answer: str):
        if not self.running:
            return
        self.handle_answer(ocr_text, answer)
        self._processing_shown = False
        pending_request = self.request_coordinator.finish_and_get_pending()
        
        if pending_request:
            compact, ocr = pending_request
            self.submit_answer_request(compact, ocr)

    def clear_previous_answer(self):
        self._current_question_answered = False
        self._processing_shown = False
        self._bank_answer_raw = ""
        self._api_answer_raw = ""
        self._bank_ocr_text = ""
        self._bank_searched = False
        
        if hasattr(self, 'answer_view'):
            self.answer_view.delete("1.0", tk.END)
        

    def update_ocr_view(self, text: str):
        self.ocr_view.delete("1.0", tk.END)
        self.ocr_view.insert(tk.END, text or "(未识别到有效文本)")

    def _strip_answer_prefixes(self, text: str) -> str:
        """递归剥离所有已知的前缀标签，返回纯净的答案文本。"""
        if not text:
            return ""
        
        prefixes = (
            "[缓存]", "[题库答案]", "[题库]", "[API答案]", "[API]",
            "题库答案：", "API答案：", "题库答案:", "API答案:",
        )
        changed = True
        current = text.strip()
        
        while changed:
            changed = False
            for p in prefixes:
                if current.startswith(p):
                    current = current[len(p):].strip()
                    changed = True
        return current

    def _normalize_answer_text(self, answer: str) -> str:
        """清洗答案文本，剥离重复前缀并拦截'答案：'这类空结果。"""
        if not answer:
            return ""
        
        # 1. 剥离所有标签获取核心内容
        core = self._strip_answer_prefixes(answer)
        
        # 2. 检查核心内容是否为有效的“答案：X”格式
        if not core or core in ("答案：", "答案:"):
            return ""
        
        # 检查类似 "答案：  " 的情况
        if core.startswith("答案：") and not core.replace("答案：", "", 1).strip():
            return ""
        if core.startswith("答案:") and not core.replace("答案:", "", 1).strip():
            return ""
            
        for p in ("[题库答案]", "[题库]", "[API答案]", "[API]", "题库答案：", "API答案：", "题库答案:", "API答案:"):
            if answer.startswith(p):
                return f"{p}{core}"
        
        return core

    def _refresh_answer_view(self):
        """清除答案视图并同时渲染题库答案和API答案"""
        if not hasattr(self, 'answer_view'):
            return
        self.answer_view.delete("1.0", tk.END)
        sep = "=" * 52
        lines = []
        if self._bank_answer_raw:
            lines.append(sep)
            lines.append(self._bank_answer_raw)
        if self._api_answer_raw:
            lines.append(sep)
            lines.append(self._api_answer_raw)
        if not lines:
            return
        self.answer_view.insert(tk.END, "\n".join(lines) + "\n")
        self.answer_view.see(tk.END)

        if self.save_records_var.get():
            try:
                self.append_study_record(self._bank_ocr_text or "", "\n".join(lines))
            except Exception as exc:
                self.log(f"自动保存失败：{exc}")

    @staticmethod
    def _extract_answer_value(answer: str) -> str:
        """提取纯答案值，剥离'答案：'前缀"""
        v = (answer or "").strip()
        for prefix in ("答案：", "答案:"):
            if v.startswith(prefix):
                v = v[len(prefix):].strip()
        return v

    def _show_no_bank_answer(self):
        """题库未命中时显示无"""
        self._bank_answer_raw = "【题库答案】：无"
        self._safe_after(0, self._refresh_answer_view)

    def handle_bank_answer(self, ocr_text: str, answer: str):
        """题库命中：存储并刷新显示"""
        answer = self._normalize_answer_text(answer)
        if not answer:
            return
        value = self._extract_answer_value(answer)
        if not value:
            return
        self._bank_answer_raw = f"【题库答案】：{value}"
        self._bank_ocr_text = ocr_text
        self._safe_after(0, self._refresh_answer_view)
        self._safe_after(0, lambda: self.log(f"题库命中: {self._bank_answer_raw}"))

    def handle_answer(self, ocr_text: str, answer: str):
        """API答案：存储并刷新显示，与题库答案同时展示"""
        answer = self._normalize_answer_text(answer)
        if not answer:
            return

        value = self._extract_answer_value(answer)
        if not value:
            return
        self._api_answer_raw = f"【API答案】：{value}"
        self._current_question_answered = True
        self._safe_after(0, self._refresh_answer_view)
        self._safe_after(0, lambda: self.log(f"API命中: {self._api_answer_raw}"))

    def compute_frame_hash(self, img) -> str:
        tiny = img.convert("L").resize((24, 24))
        return hashlib.md5(tiny.tobytes()).hexdigest()


    def import_question_bank(self):
        """导入题库文件"""
        from tkinter import filedialog
        prev_overlay_region = getattr(self.overlay, "region", None)
        try:
            self.overlay.hide()
        except Exception:
            prev_overlay_region = None

        try:
            try:
                self.root.deiconify()
                self.root.lift()
                self.root.focus_force()
            except Exception:
                pass

            file_path = filedialog.askopenfilename(
                title="选择题库文件",
                filetypes=[
                    ("Markdown文件", "*.md"),
                    ("文本文件", "*.txt"),
                    ("JSON文件", "*.json"),
                    ("CSV文件", "*.csv"),
                    ("所有文件", "*.*")
                ]
            )

            if not file_path:
                return

            try:
                self._question_bank.load_from_file(file_path)
                self.config["question_bank_path"] = file_path
                self.save_app_config()
                self._update_bank_info()
                self.log(f"题库导入成功，共导入 {self._question_bank.size()} 道题目")
                ModernMessageBox.show_info("题库导入成功", f"已导入 {self._question_bank.size()} 道题目")
            except Exception as e:
                self.log(f"题库导入失败：{str(e)}")
                ModernMessageBox.show_error("题库导入失败", str(e))
        finally:
            if prev_overlay_region:
                try:
                    self.overlay.show(prev_overlay_region)
                except Exception:
                    pass

    def _auto_load_question_bank(self):
        configured = str(self.config.get("question_bank_path", "")).strip()
        candidates = []
        candidates.append(os.path.join(BASE_DIR, "导入题库.txt"))
        if configured:
            candidates.append(configured)
        candidates.append(os.path.join(BASE_DIR, "测试题库.txt"))

        for path in candidates:
            if not path or not os.path.exists(path):
                continue
            try:
                self._question_bank.load_from_file(path)
                self.config["question_bank_path"] = path
                self.save_app_config()
                self._update_bank_info()
                self.log(f"题库已加载：{path}（{self._question_bank.size()} 题）")
                return
            except Exception as e:
                self.log(f"题库自动加载失败：{path}（{e}）")

    def clear_temp_data(self):
        """清空临时数据"""
        try:
            self._question_bank.clear()
            self._update_bank_info()
            self.log("已清空题库缓存及临时数据")
            ModernMessageBox.show_info("成功", "临时数据已清空")
        except Exception as e:
            self.log(f"清空临时数据失败：{e}")
            ModernMessageBox.show_error("错误", f"清空临时数据失败：{e}")

    def _update_bank_info(self):
        """更新界面上显示的题库信息"""
        try:
            size = self._question_bank.size()
            if size > 0:
                fname = os.path.basename(self._question_bank.file_path or "")
                self.bank_info_var.set(f"{fname}（{size}题）")
            else:
                self.bank_info_var.set("无")
        except Exception:
            self.bank_info_var.set("无")

    def get_bank_answer(self, question: str) -> str:
        """从题库中查找答案"""
        return self._question_bank.find_answer(question)


def main():
    _enable_windows_dpi_awareness()
    root = tk.Tk()
    app = StudyAssistantApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()


if __name__ == "__main__":
    main()
