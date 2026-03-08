@echo off
chcp 65001 >nul
echo ==========================================
echo AI网格交易系统 - 启动脚本
echo ==========================================

:: 检查Python
python --version >nul 2>&1
if errorlevel 1 (
    echo 错误: 未找到Python
    exit /b 1
)

:: 创建虚拟环境
if not exist "venv" (
    echo 创建虚拟环境...
    python -m venv venv
)

:: 激活虚拟环境
echo 激活虚拟环境...
call venv\Scripts\activate.bat

:: 安装依赖
echo 安装依赖...
pip install -q --upgrade pip
pip install -q -r requirements.txt

:: 检查环境变量
if "%BINANCE_API_KEY%"=="" (
    echo 警告: 未设置 BINANCE_API_KEY
    pause
    exit /b 1
)

:: 创建目录
if not exist "logs" mkdir logs
if not exist "data" mkdir data

:: 启动
echo 启动AI网格交易系统...
echo 按 Ctrl+C 停止
echo ==========================================
python src\main.py

pause