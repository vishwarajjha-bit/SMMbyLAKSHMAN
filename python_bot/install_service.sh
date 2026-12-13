#!/usr/bin/env bash
set -euo pipefail

# ==========================================================
# SMMVault Prime — 24/7 EC2 Systemd Auto-Restart Installer
# Keeps your Telegram bot live 24/7 even after closing SSH
# and auto-restarts in 3s on reboot or crash.
# ==========================================================

SERVICE_NAME="smmvault-bot"
BOT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$BOT_DIR/.." && pwd)"
RUN_USER="$(whoami)"

if [ -x "$BOT_DIR/venv/bin/python" ]; then
  PY_BIN="$BOT_DIR/venv/bin/python"
elif [ -x "$REPO_DIR/venv/bin/python" ]; then
  PY_BIN="$REPO_DIR/venv/bin/python"
else
  PY_BIN="$(command -v python3)"
fi

echo "Installing systemd service: $SERVICE_NAME"
echo "  User   : $RUN_USER"
echo "  Folder : $BOT_DIR"
echo "  Python : $PY_BIN"

# Ensure full multi-language Unicode Noto fonts exist for zero-tofu receipts
if command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update -qq >/dev/null 2>&1 || true
  sudo apt-get install -y -qq fonts-noto-core fonts-noto-extra fonts-dejavu-core >/dev/null 2>&1 || true
fi

sudo tee "/etc/systemd/system/${SERVICE_NAME}.service" >/dev/null <<EOF
[Unit]
Description=SMMVault Prime Telegram SMM Bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${RUN_USER}
WorkingDirectory=${BOT_DIR}
ExecStart=${PY_BIN} ${BOT_DIR}/bot.py
Restart=always
RestartSec=3
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable "${SERVICE_NAME}"
sudo systemctl restart "${SERVICE_NAME}"

echo ""
echo "Done! Your bot is now running 24/7 in the background."
echo "Useful commands:"
echo "  Live logs : sudo journalctl -u ${SERVICE_NAME} -f"
echo "  Restart   : sudo systemctl restart ${SERVICE_NAME}"
echo "  Stop      : sudo systemctl stop ${SERVICE_NAME}"
echo "  Status    : sudo systemctl status ${SERVICE_NAME}"
