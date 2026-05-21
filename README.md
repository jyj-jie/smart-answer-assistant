# 答题助手

Windows 桌面端 OCR + 大模型答题辅助工具。

## 功能
- 屏幕框选/全屏识别，支持实时 OCR。
- 题库优先命中，命中结果显示 `[题库]` 前缀。
- 本地缓存命中，命中结果显示 `[缓存]` 前缀。
- API 选择题三档策略（`stable` / `fast+retry` / `fast-only`）。

## 环境要求
- Windows 10/11（64 位）
- Python 3.10+（源码运行）
- Tesseract OCR（必装）

## 快速启动
1. 安装依赖

```bash
pip install -r requirements.txt
```

2. 启动程序

```bash
python main.py
```

3. 程序内完成初始化
- 点击“设置 Tesseract”设置 OCR 路径。
- 点击“API设置”填写 `API Key`、`Base URL`、`Model`。

## 设置说明
- `API设置`页仅保留连接参数，不再提供选择题加速细分参数。
- `API Key` 默认可为空；填写/修改后立即生效并自动保存，下次启动自动加载。
### 默认 API
- `Base URL`: `https://api.deepseek.com/`
- `Model`: `deepseek-v4-flash`
- 环境变量（可选）：参考 `.env.example`

### 策略档位
- **stable** (推荐): 稳定优先，流式加持下平均 2-3s 返回。
- **fast+retry**: 速度优先，带一次快速重试。
- **fast-only**: 极致速度，单次请求 1-2s 返回。

## 压测（测试题库）
使用 `测试题库.txt` 做稳定性/速度验证：

```bash
python tests/stability_test_bank.py --bank 测试题库.txt --runs 5
```

如果提供标准答案文件（默认会读取 `测试题库答案.txt`），压测会额外输出真实准确率指标：
- `major_accuracy`: 每题多数答案准确率
- `call_accuracy`: 所有调用级准确率

报告输出：`records/api_stability_report.json`

## 打包
执行：

```bash
python build_exe.py
```

打包脚本会先清理历史构建产物，并在完成后清理多余文件，仅保留：
- `dist/答题助手.exe`
- `dist/答题助手_便携版/`

常见问题：
- `WinError 32`：通常是旧的 exe 或打包目录被占用，先关闭正在运行的答题助手后重试。
- `WinError 2`：脚本已使用 `python -m PyInstaller`，不再依赖把 Scripts 加到 PATH；仍出现说明 Python 环境异常。

## 交付前一键自检
建议每次发版前先执行：

```bash
python preflight_check.py --run-tests --check-exe
```

运行后在项目目录下自动生成自检报告文件

## 题库格式
- TXT（三种格式均支持）：
  - 题目行 + 答案行（无空行也可）
  - 纯题目列表 + 同目录标准答案文件（如 `测试题库.txt` + `测试题库答案.txt`，按题号对齐）
  - 旧版空行分块（每题一块，块内至少两行：题目/答案）
- JSON：`[{"question":"...", "answer":"..."}]`
- CSV：`问题,答案`

更详细的格式示例与导入建议见：`题库使用说明.md`。

## 排错
- `401 Authorization Required`：API Key 无效/过期/权限不足；请在“API设置”里更新 Key。

## 声明
本项目仅用于学习与研究。
