#!/bin/bash

echo "=========================================="
echo "AI网格交易系统 - 启动脚本"
echo "=========================================="

# 检查 Python 版本
python_version=$(python3 --version 2>&1 | awk '{print $2}')
echo "Python版本: $python_version"

# 创建虚拟环境
if [ ! -d "venv" ]; then
    echo "创建虚拟环境..."
    python3 -m venv venv
fi

# 激活虚拟环境
echo "激活虚拟环境..."
source venv/bin/activate

# 安装依赖
echo "安装依赖..."
pip install -q --upgrade pip
pip install -q -r requirements.txt

# 检查环境变量
if [ -z "$BINANCE_API_KEY" ] || [ -z "$BINANCE_API_SECRET" ]; then
    echo "警告: 未设置 BINANCE_API_KEY 或 BINANCE_API_SECRET"
    echo "请设置环境变量后再运行"
    exit 1
fi

# 创建必要目录
mkdir -p logs data

# 启动系统
echo "启动AI网格交易系统..."
echo "按 Ctrl+C 停止"
echo "=========================================="
python src/main.py