"""
现代化UI组件模块
"""
import tkinter as tk
from tkinter import ttk, messagebox
import threading
from typing import Callable, Optional, Dict, Any
from logger_setup import get_logger

logger = get_logger(__name__)


class ModernFrame(ttk.Frame):
    """现代化框架组件"""
    
    def __init__(self, parent, padding: int = 10, **kwargs):
        # 移除padding参数，因为它不被ttk.Frame支持
        kwargs.pop('padding', None)
        super().__init__(parent, **kwargs)
        self.padding = padding
        # 如果需要padding，通过pack/padding参数处理
        if padding > 0:
            self.pack_propagate(False)
    
    def pack(self, **kwargs):
        """重写pack方法以支持padding"""
        if 'padx' not in kwargs:
            kwargs['padx'] = self.padding
        if 'pady' not in kwargs:
            kwargs['pady'] = self.padding
        super().pack(**kwargs)


class ModernButton(ttk.Button):
    """现代化按钮组件"""
    
    def __init__(self, parent, text: str, command: Callable = None, 
                 style: str = None, **kwargs):
        # 移除style参数，避免样式问题
        kwargs.pop('style', None)
        super().__init__(parent, text=text, command=command, **kwargs)
        # 设置基本样式
        self.configure(padding=(10, 5))


class StatusIndicator(ttk.Frame):
    """状态指示器"""
    
    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        self.status_var = tk.StringVar(value="就绪")
        self.status_color = "green"
        self._create_widgets()
    
    def _create_widgets(self):
        """创建组件"""
        # 状态指示灯
        self.indicator = tk.Canvas(
            self, width=12, height=12, 
            highlightthickness=0, bg="white"
        )
        self.indicator.pack(side=tk.LEFT, padx=(0, 5))
        self._draw_indicator("green")
        
        # 状态文本
        self.status_label = ttk.Label(
            self, textvariable=self.status_var,
            font=("Microsoft YaHei", 8)
        )
        self.status_label.pack(side=tk.LEFT)
    
    def _draw_indicator(self, color: str):
        """绘制指示灯"""
        self.indicator.delete("all")
        self.indicator.create_oval(
            2, 2, 10, 10,
            fill=color, outline=""
        )
    
    def set_status(self, status: str, color: str = "green"):
        """设置状态"""
        self.status_var.set(status)
        self._draw_indicator(color)
        self.status_color = color


class ProgressBar(ttk.Frame):
    """进度条组件"""
    
    def __init__(self, parent, length: int = 200, **kwargs):
        super().__init__(parent, **kwargs)
        self.length = length
        self._create_widgets()
    
    def _create_widgets(self):
        """创建组件"""
        self.progress = ttk.Progressbar(
            self, length=self.length, mode='determinate'
        )
        self.progress.pack(fill=tk.X)
        
        self.percent_label = ttk.Label(
            self, text="0%", font=("Microsoft YaHei", 8)
        )
        self.percent_label.pack()
    
    def set_progress(self, value: int, maximum: int = 100):
        """设置进度"""
        self.progress['maximum'] = maximum
        self.progress['value'] = value
        percent = int((value / maximum) * 100) if maximum > 0 else 0
        self.percent_label.config(text=f"{percent}%")


class CollapsibleFrame(ttk.Frame):
    """可折叠框架"""
    
    def __init__(self, parent, title: str, expanded: bool = True, **kwargs):
        super().__init__(parent, **kwargs)
        self.title = title
        self.expanded = expanded
        self._create_widgets()
    
    def _create_widgets(self):
        """创建组件"""
        # 标题栏
        self.header_frame = ttk.Frame(self)
        self.header_frame.pack(fill=tk.X, pady=(0, 5))
        
        # 展开/折叠按钮
        self.toggle_btn = ttk.Button(
            self.header_frame, text="▼" if self.expanded else "▶",
            command=self.toggle, width=3
        )
        self.toggle_btn.pack(side=tk.LEFT)
        
        # 标题标签
        self.title_label = ttk.Label(
            self.header_frame, text=self.title,
            font=("Microsoft YaHei", 9, "bold")
        )
        self.title_label.pack(side=tk.LEFT, padx=(5, 0))
        
        # 内容框架
        self.content_frame = ttk.Frame(self)
        if self.expanded:
            self.content_frame.pack(fill=tk.BOTH, expand=True)
    
    def toggle(self):
        """切换展开/折叠状态"""
        self.expanded = not self.expanded
        self.toggle_btn.config(text="▼" if self.expanded else "▶")
        
        if self.expanded:
            self.content_frame.pack(fill=tk.BOTH, expand=True, after=self.header_frame)
        else:
            self.content_frame.pack_forget()
    
    def add_widget(self, widget, **kwargs):
        """添加子组件"""
        widget.pack(in_=self.content_frame, **kwargs)


class TabbedInterface(ttk.Notebook):
    """标签页界面"""
    
    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        self.tabs = {}
    
    def add_tab(self, title: str, frame_class: type = ttk.Frame, **kwargs) -> ttk.Frame:
        """添加标签页"""
        frame = frame_class(self, **kwargs)
        self.add(frame, text=title)
        self.tabs[title] = frame
        return frame
    
    def get_tab(self, title: str) -> Optional[ttk.Frame]:
        """获取标签页"""
        return self.tabs.get(title)


class SettingsGroup(CollapsibleFrame):
    """设置组"""
    
    def __init__(self, parent, title: str, expanded: bool = True, **kwargs):
        super().__init__(parent, title, expanded, **kwargs)
        self.settings = {}
    
    def add_setting(self, label: str, widget_type: str = "entry", 
                   variable: tk.Variable = None, **kwargs) -> tk.Widget:
        """添加设置项"""
        # 设置行框架
        row_frame = ttk.Frame(self.content_frame)
        row_frame.pack(fill=tk.X, pady=2)
        
        # 标签
        label_widget = ttk.Label(
            row_frame, text=label, width=15, anchor="w"
        )
        label_widget.pack(side=tk.LEFT, padx=(0, 10))
        
        # 控件
        if widget_type == "entry":
            widget = ttk.Entry(row_frame, textvariable=variable, **kwargs)
        elif widget_type == "combobox":
            widget = ttk.Combobox(row_frame, textvariable=variable, **kwargs)
        elif widget_type == "checkbutton":
            widget = ttk.Checkbutton(row_frame, variable=variable, **kwargs)
        elif widget_type == "spinbox":
            widget = ttk.Spinbox(row_frame, textvariable=variable, **kwargs)
        else:
            widget = ttk.Entry(row_frame, textvariable=variable, **kwargs)
        
        widget.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        # 保存设置引用
        self.settings[label] = {
            'widget': widget,
            'variable': variable,
            'type': widget_type
        }
        
        return widget
    
    def get_setting_value(self, label: str) -> Any:
        """获取设置值"""
        if label in self.settings:
            variable = self.settings[label]['variable']
            if variable:
                return variable.get()
        return None
    
    def set_setting_value(self, label: str, value: Any):
        """设置设置值"""
        if label in self.settings:
            variable = self.settings[label]['variable']
            if variable:
                variable.set(value)


class LogViewer(ttk.Frame):
    """日志查看器"""
    
    def __init__(self, parent, height: int = 10, **kwargs):
        super().__init__(parent, **kwargs)
        self.height = height
        self._create_widgets()
    
    def _create_widgets(self):
        """创建组件"""
        # 工具栏
        toolbar = ttk.Frame(self)
        toolbar.pack(fill=tk.X, pady=(0, 5))
        
        ttk.Button(
            toolbar, text="清空", command=self.clear_log
        ).pack(side=tk.LEFT, padx=(0, 5))
        
        ttk.Button(
            toolbar, text="保存", command=self.save_log
        ).pack(side=tk.LEFT)
        
        # 日志文本框
        self.text = tk.Text(
            self, height=self.height, wrap=tk.WORD,
            font=("Consolas", 9), bg="#1e1e1e", fg="#ffffff"
        )
        self.text.pack(fill=tk.BOTH, expand=True)
        
        # 滚动条
        scrollbar = ttk.Scrollbar(self.text)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.text.config(yscrollcommand=scrollbar.set)
        scrollbar.config(command=self.text.yview)
    
    def add_log(self, message: str, level: str = "INFO"):
        """添加日志"""
        import datetime
        
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        
        # 根据级别设置颜色
        colors = {
            "INFO": "#ffffff",
            "WARNING": "#ffff00",
            "ERROR": "#ff6b6b",
            "DEBUG": "#888888"
        }
        color = colors.get(level, "#ffffff")
        
        self.text.config(state=tk.NORMAL)
        self.text.insert(tk.END, f"[{timestamp}] {level}: {message}\n")
        
        # 设置颜色
        line_start = f"{self.text.index(tk.END)}-2c linestart"
        line_end = f"{self.text.index(tk.END)}-2c lineend"
        self.text.tag_add(level, line_start, line_end)
        self.text.tag_config(level, foreground=color)
        
        self.text.config(state=tk.DISABLED)
        self.text.see(tk.END)
    
    def clear_log(self):
        """清空日志"""
        self.text.config(state=tk.NORMAL)
        self.text.delete(1.0, tk.END)
        self.text.config(state=tk.DISABLED)
    
    def save_log(self):
        """保存日志"""
        from tkinter import filedialog
        
        filename = filedialog.asksaveasfilename(
            defaultextension=".log",
            filetypes=[("日志文件", "*.log"), ("文本文件", "*.txt")]
        )
        
        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(self.text.get(1.0, tk.END))
                messagebox.showinfo("成功", f"日志已保存到: {filename}")
            except Exception as e:
                messagebox.showerror("错误", f"保存日志失败: {e}")


class ToolTip:
    """工具提示"""
    
    def __init__(self, widget, text: str):
        self.widget = widget
        self.text = text
        self.tooltip = None
        self.widget.bind("<Enter>", self.show_tooltip)
        self.widget.bind("<Leave>", self.hide_tooltip)
    
    def show_tooltip(self, event=None):
        """显示工具提示"""
        if self.tooltip:
            return
        
        x, y, _, _ = self.widget.bbox("insert") if hasattr(self.widget, 'bbox') else (0, 0, 0, 0)
        x += self.widget.winfo_rootx() + 25
        y += self.widget.winfo_rooty() + 25
        
        self.tooltip = tk.Toplevel(self.widget)
        self.tooltip.wm_overrideredirect(True)
        self.tooltip.wm_geometry(f"+{x}+{y}")
        
        label = tk.Label(
            self.tooltip, text=self.text,
            background="#ffffe0", relief="solid", borderwidth=1,
            font=("Microsoft YaHei", 8)
        )
        label.pack()
    
    def hide_tooltip(self, event=None):
        """隐藏工具提示"""
        if self.tooltip:
            self.tooltip.destroy()
            self.tooltip = None


def add_tooltip(widget, text: str):
    """添加工具提示的便捷函数"""
    return ToolTip(widget, text)


class ModernMessageBox:
    """现代化消息框"""
    
    @staticmethod
    def show_info(title: str, message: str, parent=None):
        """显示信息消息框"""
        messagebox.showinfo(title, message, parent=parent)
    
    @staticmethod
    def show_warning(title: str, message: str, parent=None):
        """显示警告消息框"""
        messagebox.showwarning(title, message, parent=parent)
    
    @staticmethod
    def show_error(title: str, message: str, parent=None):
        """显示错误消息框"""
        messagebox.showerror(title, message, parent=parent)
    
    @staticmethod
    def ask_yesno(title: str, message: str, parent=None) -> bool:
        """询问是否消息框"""
        return messagebox.askyesno(title, message, parent=parent)
    
    @staticmethod
    def ask_retrycancel(title: str, message: str, parent=None) -> bool:
        """询问重试取消消息框"""
        return messagebox.askretrycancel(title, message, parent=parent)
