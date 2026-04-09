#!/bin/bash
# 叽里咕噜 RDK-X5 部署脚本
# 使用方式: 上传到 RDK 后运行 ./deploy.sh

set -e

echo "🚀 开始部署 叽里咕噜 到 RDK-X5..."

# 配置
PROJECT_DIR="/root/jiligulu"
REPO_URL="https://github.com/yourusername/jiligulu.git"  # 如果有 git 仓库，请修改

# 颜色输出
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# 检查是否在 RDK 上
if [[ $(uname -m) != "aarch64" && $(uname -m) != "arm64" ]]; then
    echo -e "${YELLOW}⚠️  警告: 似乎不在 ARM64 (RDK-X5) 上，当前架构: $(uname -m)${NC}"
    read -p "是否继续? (y/N) " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        exit 1
    fi
fi

# 安装基础依赖
echo "📦 检查并安装基础依赖..."
apt-get update
apt-get install -y python3 python3-pip python3-venv git curl libgl1 libglib2.0-0 libsm6 libxext6 libxrender-dev 2>/dev/null || true

# 安装 uv (Python 包管理器)
if ! command -v uv &> /dev/null; then
    echo "📦 安装 uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
    echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
fi

# 创建项目目录
mkdir -p $PROJECT_DIR
cd $PROJECT_DIR

# 检查代码是否存在
if [ ! -f "$PROJECT_DIR/pyproject.toml" ]; then
    echo "❌ 错误: 未找到 pyproject.toml"
    echo "请先将代码上传到 $PROJECT_DIR"
    echo ""
    echo "方式1 - 使用 scp 上传:"
    echo "  scp -r /本地/代码/路径/* root@192.168.51.39:$PROJECT_DIR/"
    echo ""
    echo "方式2 - 如果有 git 仓库:"
    echo "  修改本脚本中的 REPO_URL，然后重新运行"
    exit 1
fi

# 设置环境变量
echo "⚙️  配置环境变量..."

# 检查 .env 文件是否存在
if [ ! -f "$PROJECT_DIR/.env" ]; then
    cat > $PROJECT_DIR/.env << 'EOF'
# 叽里咕噜 环境变量配置
# SiliconFlow API (用于 AI 对话和 Timeline)
JILIGULU_HERMES_API_KEY=sk-mfavawxiayxfnvfbylwdbqlqexvxuveuvftznjvcmskilqhc
JILIGULU_TIMELINE_API_KEY=sk-mfavawxiayxfnvfbylwdbqlqexvxuveuvftznjvcmskilqhc

# DashScope API (用于语音识别 ASR)
JILIGULU_ASR_API_KEY=sk-13bc5923714f465c9bc1f56d312b038b

# MiniMax API (用于语音合成 TTS)
JILIGULU_TTS_API_KEY=sk-api-CNhIB_V9OBxk17C74lEBHdVRrN8XpL6R__uapB8XGL7uoZFtWFbZZBgzeh9NDjVt4Qyz9LjEZHrA4jIzFqEJhfrFMWxko2KqriEdtNscDqGp-dIw4-yAE3s

# 硬件配置
JILIGULU_PRINTER_PORT=/dev/ttyUSB0
JILIGULU_CAMERA_DEVICE_INDEX=0
JILIGULU_CAMERA_ENABLED=1
JILIGULU_VOICE_ENABLED=1

# 模型配置
JILIGULU_HERMES_MODEL=Pro/moonshotai/Kimi-K2.5
JILIGULU_TIMELINE_OBSERVATION_MODEL=Qwen/Qwen3.5-122B-A10B

# 可选: 强制使用 dev 模式测试
# JILIGULU_HERMES_FORCE_DEV=1
EOF
    echo -e "${GREEN}✓ 已创建 .env 文件${NC}"
fi

# 加载环境变量
set -a
source $PROJECT_DIR/.env
set +a

# 安装 Python 依赖
echo "📦 安装 Python 依赖..."
cd $PROJECT_DIR

# 检查是否有 reference_code/hermes-agent
if [ ! -d "$PROJECT_DIR/reference_code/hermes-agent" ]; then
    echo -e "${YELLOW}⚠️  警告: 未找到 reference_code/hermes-agent 目录${NC}"
    echo "确保你已经上传了完整的代码（包括 reference_code 目录）"
fi

# 使用 uv 安装依赖
uv pip install -e . --system || pip install -e .

# 创建数据目录
mkdir -p $PROJECT_DIR/server/app/data

# 检查硬件设备
echo "🔍 检查硬件设备..."

# 检查摄像头
if [ -e "/dev/video0" ]; then
    echo -e "${GREEN}✓ 摄像头设备已找到: /dev/video0${NC}"
else
    echo -e "${YELLOW}⚠️  摄像头设备未找到 (/dev/video0)${NC}"
    echo "   请检查 USB 摄像头是否连接"
fi

# 检查打印机
if [ -e "/dev/ttyUSB0" ]; then
    echo -e "${GREEN}✓ 打印机设备已找到: /dev/ttyUSB0${NC}"
    # 设置权限
    chmod 666 /dev/ttyUSB0 2>/dev/null || true
else
    echo -e "${YELLOW}⚠️  打印机设备未找到 (/dev/ttyUSB0)${NC}"
    echo "   请检查打印机 USB 是否连接"
fi

# 创建 systemd 服务（可选）
echo "🔧 创建系统服务..."

cat > /etc/systemd/system/jiligulu.service << EOF
[Unit]
Description=叽里咕噜 AI 面包机助手
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=$PROJECT_DIR
Environment=PATH=$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin
Environment=JILIGULU_HERMES_API_KEY=sk-mfavawxiayxfnvfbylwdbqlqexvxuveuvftznjvcmskilqhc
Environment=JILIGULU_TIMELINE_API_KEY=sk-mfavawxiayxfnvfbylwdbqlqexvxuveuvftznjvcmskilqhc
Environment=JILIGULU_ASR_API_KEY=sk-13bc5923714f465c9bc1f56d312b038b
Environment=JILIGULU_TTS_API_KEY=sk-api-CNhIB_V9OBxk17C74lEBHdVRrN8XpL6R__uapB8XGL7uoZFtWFbZZBgzeh9NDjVt4Qyz9LjEZHrA4jIzFqEJhfrFMWxko2KqriEdtNscDqGp-dIw4-yAE3s
ExecStart=$HOME/.local/bin/uv run uvicorn server.app.main:app --host 0.0.0.0 --port 8080
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable jiligulu.service

echo ""
echo -e "${GREEN}✅ 部署完成！${NC}"
echo ""
echo "启动方式:"
echo "  1. 前台运行 (调试): cd $PROJECT_DIR && uv run uvicorn server.app.main:app --host 0.0.0.0 --port 8080"
echo "  2. 后台服务: systemctl start jiligulu"
echo ""
echo "查看日志:"
echo "  journalctl -u jiligulu -f"
echo ""
echo "访问地址:"
echo "  http://192.168.51.39:8080 (PWA)"
echo "  http://192.168.51.39:8080/console (调试控制台)"
echo ""
echo "API 测试:"
echo "  curl http://192.168.51.39:8080/api/status"
