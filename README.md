# 智能答题助手

Windows 桌面端 OCR + 大模型答题辅助工具。通过屏幕截取 → OCR 文字识别 → 题库匹配 / API 智能分析，快速获取答案。

## 功能特性

- **屏幕截取**：支持鼠标框选区域或全屏截取，实时 OCR 文字识别。
- **OCR 多模式**：`fast`（单行快速）/ `accurate`（块级精确）/ `auto`（自适应），支持 DPI 感知。
- **题库优先命中**：多格式题库本地匹配，命中结果显示 `[题库]` 前缀。
- **API 智能分析**：接入 DeepSeek 等大模型，支持流式早停、多级答案提取与补偿重试。
- **选择题三档策略**：`stable`（稳定优先）/ `fast+retry`（快速+补偿）/ `fast-only`（极速）。
- **内存缓存**：API 结果缓存（`OrderedDict`，256 条上限），命中显示 `[缓存]` 前缀。
- **答案去重**：自动剥离答案前缀，防止同一问题重复调用 API。
- **学习记录**：答题结果自动保存为 `study_log.jsonl`。
- **现代化 UI**：三页标签界面（基础操作 / 高级设置 / 监控与日志），含可折叠设置组、性能仪表盘、日志查看器、状态指示灯。
- **安全配置**：API Key 等敏感字段使用 `cryptography.Fernet` 加密持久化。
- **性能监控**：后台采集 API 响应、OCR 耗时、缓存命中、内存等 KPI 指标，超标自动告警。
- **内存优化**：弱引用缓存、图像池复用、内存阈值淘汰 LRU。
- **全局热键**：`Ctrl+Shift+F9` 全局启停，多组本地快捷键。
- **一键打包**：`build_exe.py` 生成单文件 EXE + Tesseract 静默安装器。

## 环境要求

- Windows 10 / 11（64 位）
- Python 3.10+（源码运行）
- Tesseract OCR（必装，建议 v5.3.0+）

## 快速启动

1. 安装依赖

```bash
pip install -r requirements.txt
```

2. 启动程序

```bash
python main.py
```

或双击 `启动服务.bat`。

3. 程序内完成初始化
   - 点击「设置 Tesseract」设置 OCR 安装路径（如 `C:\Program Files\Tesseract-OCR\tesseract.exe`）。
   - 点击「API设置」填写 `API Key`、`Base URL`、`Model`，保存后立即生效。

## UI 概览

| 标签页 | 功能 |
|--------|------|
| 基础操作 | 区域选择（框选/全屏）、OCR 模式切换、启停控制、答案展示区 |
| 高级设置 | 题库导入、API 连接参数、选择题调用策略、Tesseract 路径、OCR 高级参数 |
| 监控与日志 | 性能仪表盘（KPI 实时图表）、日志查看器（含过滤与搜索）、内存/缓存状态 |

## 快捷键

| 快捷键 | 作用域 | 功能 |
|--------|--------|------|
| `Ctrl+Space` | 本地 | 开始/停止识别 |
| `Ctrl+R` | 本地 | 框选区域 |
| `Ctrl+F` | 本地 | 使用全屏 |
| `Ctrl+I` | 本地 | 导入题库 |
| `Ctrl+S` | 本地 | 保存记录 |
| `Ctrl+F1` | 本地 | 显示帮助 |
| `Ctrl+Shift+F9` | 全局 | 开始/停止识别（需管理员权限运行） |

## 配置说明

### 环境变量（可选）

参考 `.env.example`：

```env
LEARN_ASSISTANT_API_KEY=
LEARN_ASSISTANT_BASE_URL=https://api.deepseek.com/
LEARN_ASSISTANT_MODEL=deepseek-v4-flash
TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
```

程序启动时自动加载 `.env` 文件中的环境变量，优先级低于应用内保存的配置。

### API 设置

- `API设置` 页仅保留连接参数（`API Key`、`Base URL`、`Model`），不再提供选择题加速细分参数。
- `API Key` 默认可为空；填写/修改后立即生效并加密保存，下次启动自动加载。
- **默认值**：
  - Base URL：`https://api.deepseek.com/`
  - Model：`deepseek-v4-flash`

### 选择题调用策略

策略在「高级设置」中切换，立即生效并自动保存：

| 档位 | 说明 |
|------|------|
| **stable**（推荐） | 稳定优先，流式加持下平均 2-3s 返回 |
| **fast+retry** | 速度优先，带一次快速重试补偿 |
| **fast-only** | 极致速度，单次请求 1-2s 返回 |

## OCR 模式

| 模式 | Tesseract 参数 | 适用场景 |
|------|---------------|---------|
| `fast` | `--oem 1 --psm 7` | 单行文字，速度最快 |
| `accurate` | `--oem 1 --psm 6` | 多行/块级文字，精度更高 |
| `auto`（默认） | 先 fast，结果不足再 accurate | 通用场景，兼顾速度与精度 |

OCR 结果会经过文字归一化处理，选择题自动压缩（≤380 字符），并通过相似度签名（≥93%）去抖避免重复识别。

## 数据流

```
屏幕截图 → 帧哈希去抖 → OCR 识别 → 文字归一化 → 选择题检测
                                                    ├─ 题库匹配（优先）
                                                    │    ├── 精确匹配 (dict O(1))
                                                    │    ├── 关键词粗筛 (Jaccard Top-50)
                                                    │    ├── 全文模糊匹配 (SequenceMatcher ≥ 0.80)
                                                    │    ├── 题干匹配 (≥ 0.72)
                                                    │    └── 编辑距离匹配 (Levenshtein ≥ 0.78)
                                                    └─ API 智能分析（并行）
                                                         ├── 流式早停
                                                         ├── 多级答案提取
                                                         └── 补偿重试
                                                              ↓
                                                         答案展示 + 学习记录
```

## 题库格式

支持以下格式：

### TXT（多种子格式）

- **题目行 + 答案行**：交替排列，无需空行分隔
  ```
  中国的首都是哪里？
  北京
  ```
- **纯题目列表 + 标准答案文件**：如 `测试题库.txt` + `测试题库答案.txt`，按题号对齐
- **空行分块**（旧版兼容）：每题一块，块内至少两行（题目/答案）

### JSON

```json
[{"question": "中国的首都是哪里？", "answer": "北京"}]
```

### CSV

```csv
问题,答案
中国的首都是哪里？,北京
```

### Markdown

```markdown
## 问题
中国的首都是哪里？
## 答案
北京
```

匹配策略：精确匹配 → Jaccard 关键词粗筛 → SequenceMatcher 全文模糊 → 题干单独匹配 → Levenshtein 编辑距离 → OCR 乱码修复重试，确保高召回率。

## 模块架构

| 模块 | 职责 |
|------|------|
| `main.py` | 主入口，Tkinter GUI 应用，区域选择、扫描循环、答案展示 |
| `ocr_processor.py` | OCR 处理器封装，文字归一化、选择题检测、答案提取 |
| `question_bank.py` | 题库管理器，多格式解析、多策略模糊匹配、关键词索引 |
| `api_client.py` | QAClient，DeepSeek API 调用、流式早停、多策略答案提取、内存缓存 |
| `request_coordinator.py` | RequestCoordinator，单并发请求管理、最新待处理请求排队 |
| `runtime_settings.py` | RuntimeSettings / RuntimeSnapshot，线程安全的 UI 设置快照 |
| `secure_config.py` | SecureConfigManager，Fernet 加密配置持久化 |
| `config.py` | ConfigManager，通用 JSON 配置读写 |
| `exceptions.py` | ErrorHandler，分层异常体系（Config/OCR/API/Cache/Validation） |
| `logger_setup.py` | LoggerSetup，多路日志输出（控制台彩色/文件轮转/错误分离） |
| `performance_monitor.py` | PerformanceMonitor，KPI 采集与定时报告 |
| `memory_optimizer.py` | MemoryMonitor / WeakValueCache / OptimizedLRUCache，内存优化 |
| `ui_components.py` | ModernFrame / ModernButton / TabbedInterface 等现代化 UI 组件 |
| `enhanced_cache.py` | 增强缓存模块 |
| `cache_manager.py` | 缓存管理模块 |
| `answer_predictor.py` | 答案预测器 |
| `build_exe.py` | PyInstaller 一键打包脚本 |
| `preflight_check.py` | 交付前自检脚本 |
| `simulate_api.py` | API 模拟器（测试用） |

## 测试

### 单元测试

```bash
# 全部运行
python -m pytest tests/

# 单独运行
python tests/test_question_bank.py
python tests/test_api_client.py
python tests/test_request_coordinator.py
python tests/test_answer_predictor.py
```

### 稳定性压测

使用 `测试题库.txt` 做稳定性/速度验证：

```bash
python tests/stability_test_bank.py --bank 测试题库.txt --runs 5
```

如果提供标准答案文件（默认读取 `测试题库答案.txt`），压测会额外输出真实准确率指标：

- `major_accuracy`：每题多数答案准确率
- `call_accuracy`：所有调用级准确率

报告输出：`records/api_stability_report.json`

## 打包

```bash
python build_exe.py
```

打包脚本会清理历史构建产物，并在完成后清理多余文件，仅保留：

- `dist/智能答题助手.exe`（单文件）
- `dist/智能答题助手_便携版/`（含 Tesseract 安装器 + 一键部署脚本）

### 常见打包问题

- `WinError 32`：旧的 exe 或打包目录被占用，先关闭正在运行的答题助手后重试。
- `WinError 2`：脚本已使用 `python -m PyInstaller`，不再依赖把 Scripts 加到 PATH；仍出现说明 Python 环境异常。

## 交付前自检

```bash
python preflight_check.py --run-tests --check-exe
```

自检项包括：Python 版本、Tesseract 安装、API 配置、语法编译检查、单元测试、EXE 启动验证。完成后在项目目录下生成自检报告文件。

## 排错

| 错误信息 | 原因与解决 |
|---------|-----------|
| `401 Authorization Required` | API Key 无效/过期/权限不足，请在「API设置」中更新 Key |
| `Tesseract not found` | 未安装或路径未配置，请在「高级设置」中设置 Tesseract 路径 |
| OCR 识别为空 | 检查截图区域是否正确，尝试切换 `accurate` 模式 |
| 全局热键无效 | 以管理员权限运行程序 |
| `ImportError` | 依赖未完整安装，重新执行 `pip install -r requirements.txt` |

## 声明

本项目仅用于学习与研究。
