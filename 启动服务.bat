@echo off
chcp 65001 >nul
title 智能答题助手
cd /d "%~dp0"
echo.
echo === 智能答题助手 ===
echo.
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Python not found in PATH
    echo Please install Python 3.10+
    pause
    exit /b 1
)
echo Python OK, starting...
echo.
python main.py
if %errorlevel% neq 0 (
    echo.
    echo === START FAILED ===
    echo.
    echo Possible fixes:
    echo   1. pip install -r requirements.txt
    echo   2. Install Tesseract OCR
    echo.
)
pause
