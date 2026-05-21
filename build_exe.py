#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
智能答题助手 打包脚本
"""
import os
import sys
import shutil
import subprocess
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DIST_DIR = BASE_DIR / "dist"
TESSERACT_SETUP = "tesseract-ocr-w64-setup-v5.3.0.20221214.exe"

def check_requirements():
    print("=== 检查打包环境 ===")
    try:
        import PyInstaller
        print(f"[OK] PyInstaller: {PyInstaller.__version__}")
    except ImportError:
        print("[INFO] 安装 PyInstaller...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])
        print("[OK] PyInstaller 安装完成")

    if not (BASE_DIR / "main.py").exists():
        print("[ERROR] 找不到 main.py")
        return False
    print("[OK] main.py 存在")
    return True

def clean():
    print("\n=== 清理 ===")
    for d in ["build", "__pycache__"]:
        p = BASE_DIR / d
        if p.exists():
            shutil.rmtree(p)
            print(f"[OK] 清理 {d}")

    if DIST_DIR.exists():
        for _ in range(3):
            try:
                shutil.rmtree(DIST_DIR)
                print("[OK] 清理 dist")
                break
            except PermissionError:
                time.sleep(0.6)
        else:
            raise RuntimeError("dist 目录被占用，请关闭正在运行的程序后重试")

    for f in BASE_DIR.glob("*.spec"):
        f.unlink()
        print(f"[OK] 清理 {f.name}")

def build():
    print("\n=== 打包 EXE ===")
    bd = str(BASE_DIR)
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--clean", "--noconfirm",
        "--onefile", "--windowed",
        "--specpath", str(BASE_DIR / "build"),
        "--distpath", str(DIST_DIR),
        "--name", "智能答题助手",
        "main.py",
    ]
    print(f"  {' '.join(cmd)}")
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=bd)
    if r.returncode != 0:
        (BASE_DIR / "build_error.log").write_text(
            f"STDOUT:\n{r.stdout}\n\nSTDERR:\n{r.stderr}", encoding="utf-8"
        )
        print("[ERROR] 打包失败，详情见 build_error.log")
        return False
    print("[OK] EXE 打包成功")
    return True

def assemble():
    print("\n=== 组装发布包 ===")
    exe_src = DIST_DIR / "智能答题助手.exe"
    if not exe_src.exists():
        print("[ERROR] 找不到 EXE")
        return False

    tesseract_src = BASE_DIR / TESSERACT_SETUP
    if not tesseract_src.exists():
        print(f"[WARN] 未找到 {TESSERACT_SETUP}，跳过")
    else:
        shutil.copy2(tesseract_src, DIST_DIR / TESSERACT_SETUP)
        print(f"[OK] 已复制 {TESSERACT_SETUP}")

    setup_bat = DIST_DIR / "一键部署.bat"
    setup_bat.write_text("""@echo off
chcp 65001 >nul
title 智能答题助手 - 一键部署
cd /d "%~dp0"

echo.
echo ========================================
echo   智能答题助手 - 一键部署
echo ========================================
echo.

set "TESS_DIR=D:\\Tesseract-OCR"
set "TESS_EXE=%TESS_DIR%\\tesseract.exe"

echo [1/3] 安装 Tesseract OCR ...
if exist "%TESS_EXE%" (
    echo Tesseract 已安装，跳过
) else (
    echo 正在静默安装到 %TESS_DIR% ...
    if exist "tesseract-ocr-w64-setup-v5.3.0.20221214.exe" (
        tesseract-ocr-w64-setup-v5.3.0.20221214.exe /S /D=%TESS_DIR%
        if errorlevel 1 (
            echo 安装失败，请手动运行安装包
            pause
            exit /b 1
        )
        echo 安装完成
    ) else (
        echo 错误: 未找到 Tesseract 安装包
        echo 请确保 tesseract-ocr-w64-setup-v5.3.0.20221214.exe 与本文件在同一目录
        pause
        exit /b 1
    )
)

echo.
echo [2/3] 写入 Tesseract 路径配置 ...
> "%TEMP%\\_set_tess.py" echo import json,os
>>"%TEMP%\\_set_tess.py" echo cfg_path = os.path.join(os.getcwd(),'app_config.json')
>>"%TEMP%\\_set_tess.py" echo cfg = json.load(open(cfg_path,'r',encoding='utf-8')) if os.path.exists(cfg_path) else {}
>>"%TEMP%\\_set_tess.py" echo cfg['tesseract_cmd'] = os.environ['TESS_EXE']
>>"%TEMP%\\_set_tess.py" echo json.dump(cfg, open(cfg_path,'w',encoding='utf-8'), ensure_ascii=False, indent=2)
>>"%TEMP%\\_set_tess.py" echo print('OK')
python "%TEMP%\\_set_tess.py"
del "%TEMP%\\_set_tess.py"
if errorlevel 1 (
    echo 配置写入失败，请启动软件后手动设置 Tesseract 路径
) else (
    echo 路径已配置: %TESS_EXE%
)

echo.
echo [3/3] 启动智能答题助手 ...
start "" "智能答题助手.exe"

echo.
echo ========================================
echo   部署完成！
echo   如 Tesseract 路径未生效，请在软件内点击"设置 Tesseract"
echo ========================================
echo.
pause
""", encoding="utf-8")
    print("[OK] 已生成 一键部署.bat")

    guide = DIST_DIR / "使用方法.txt"
    guide.write_text("""智能答题助手 - 使用方法
========================

【首次使用】
1. 双击"一键部署.bat"（会自动安装 Tesseract OCR 并配置路径）
2. 如果已安装过 Tesseract，直接双击"智能答题助手.exe"

【手动设置 Tesseract】
如果一键部署未成功，请：
1. 手动运行 tesseract-ocr-w64-setup-v5.3.0.20221214.exe
2. 安装到 D:\\Tesseract-OCR
3. 启动软件后，点击"设置 Tesseract"，选择 D:\\Tesseract-OCR\\tesseract.exe

【使用流程】
1. 点击"框选区域"或"使用全屏"设置识别范围
2. 点击"开始识别"
3. 软件会自动 OCR 识别屏幕文字并搜题库给出答案

【导入题库】
点击"导入题库"，选择题库文件（支持 .txt .json .csv .md）

【API 设置】（可选）
点击"API设置"，填写 API Key / Base URL / Model 后可调用大模型

【快捷键】
Ctrl+Space  开始/停止识别
Ctrl+R      框选区域
Ctrl+F      使用全屏
Ctrl+I      导入题库
Ctrl+S      保存记录
Esc         停止识别
F5          清除答案

【文件说明】
智能答题助手.exe     主程序
一键部署.bat         一键安装 Tesseract + 启动
tesseract-ocr-*.exe  Tesseract OCR 安装包
使用方法.txt         本文件
""", encoding="utf-8")
    print("[OK] 已生成 使用方法.txt")

    meta = {
        "name": "智能答题助手",
        "version": "1.0",
        "tesseract": TESSERACT_SETUP,
    }
    import json
    (DIST_DIR / "info.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return True

def main():
    print("智能答题助手 打包工具")
    print("=" * 50)
    if not check_requirements():
        return False
    try:
        clean()
    except Exception as e:
        print(f"[ERROR] 清理失败: {e}")
        return False
    if not build():
        return False
    if not assemble():
        return False

    print("\n" + "=" * 50)
    print("[OK] 打包完成！")
    print(f"发布目录: {DIST_DIR}")
    print("包含文件:")
    for f in DIST_DIR.iterdir():
        print(f"  {f.name}")
    return True

if __name__ == "__main__":
    sys.exit(0 if main() else 1)
