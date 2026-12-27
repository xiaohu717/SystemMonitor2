#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVER_URL=""
TOKEN=""
INSTALL_DIR=""
PYTHON_BIN="${PYTHON_BIN:-python3}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --server-url) SERVER_URL="${2:-}"; shift 2 ;;
    --token) TOKEN="${2:-}"; shift 2 ;;
    --install-dir) INSTALL_DIR="${2:-}"; shift 2 ;;
    *) echo "未知参数：$1" >&2; exit 2 ;;
  esac
done

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "未找到 Python 3，请先安装 python3。" >&2
  exit 1
fi

BUNDLED_CONFIG="$SCRIPT_DIR/config.json"
if [[ ( -z "$SERVER_URL" || -z "$TOKEN" ) && -f "$BUNDLED_CONFIG" ]]; then
  mapfile -t CONFIG_VALUES < <("$PYTHON_BIN" - "$BUNDLED_CONFIG" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8-sig") as handle:
    data = json.load(handle)
print(str(data.get("server_url") or "").strip())
print(str(data.get("token") or "").strip())
PY
)
  [[ -z "$SERVER_URL" ]] && SERVER_URL="${CONFIG_VALUES[0]:-}"
  [[ -z "$TOKEN" ]] && TOKEN="${CONFIG_VALUES[1]:-}"
fi

if [[ -z "$SERVER_URL" || -z "$TOKEN" ]]; then
  echo "缺少服务端地址或检测令牌，请使用安装包内的 config.json 或传入参数。" >&2
  exit 2
fi

SERVER_URL="${SERVER_URL%/}"
if [[ -z "$INSTALL_DIR" ]]; then
  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    INSTALL_DIR="/opt/systemmonitor-agent"
  else
    INSTALL_DIR="$HOME/.local/share/systemmonitor-agent"
  fi
fi

mkdir -p "$INSTALL_DIR"

echo "[1/4] 准备检测代理程序..."
BUNDLED_AGENT="$SCRIPT_DIR/systemmonitor_agent.py"
TARGET_AGENT="$INSTALL_DIR/systemmonitor_agent.py"
if [[ -f "$BUNDLED_AGENT" ]]; then
  if [[ "$BUNDLED_AGENT" != "$TARGET_AGENT" ]]; then
    cp -f "$BUNDLED_AGENT" "$TARGET_AGENT"
  fi
  echo "已使用安装包内置的检测代理程序。"
else
  echo "未找到内置检测代理，正在从服务端下载..."
  if command -v curl >/dev/null 2>&1; then
    if [[ "$SERVER_URL" == http://127.0.0.1* || "$SERVER_URL" == http://localhost* ]]; then
      curl --noproxy '*' -fsSL "$SERVER_URL/api/agent/source" -o "$TARGET_AGENT"
    else
      curl -fsSL "$SERVER_URL/api/agent/source" -o "$TARGET_AGENT"
    fi
  else
    "$PYTHON_BIN" - "$SERVER_URL/api/agent/source" "$TARGET_AGENT" <<'PY'
import sys
import urllib.parse
import urllib.request

url, target = sys.argv[1:3]
host = (urllib.parse.urlparse(url).hostname or "").lower()
if host in ("127.0.0.1", "localhost", "::1"):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=30) as response, open(target, "wb") as output:
        output.write(response.read())
else:
    urllib.request.urlretrieve(url, target)
PY
  fi
fi
chmod 750 "$TARGET_AGENT"

echo "[2/4] 写入检测代理配置..."
"$PYTHON_BIN" - "$SERVER_URL" "$TOKEN" "$INSTALL_DIR/config.json" <<'PY'
import json
import os
import sys

server_url, token, target = sys.argv[1:4]
with open(target, "w", encoding="utf-8") as handle:
    json.dump({"server_url": server_url.rstrip("/"), "token": token}, handle, ensure_ascii=False, indent=2)
os.chmod(target, 0o600)
PY

echo "[3/4] 首次心跳与基线检测..."
"$PYTHON_BIN" "$TARGET_AGENT" --config "$INSTALL_DIR/config.json" --once

echo "[4/4] 启动检测代理..."
LAUNCHER="$INSTALL_DIR/run-agent.sh"
cat > "$LAUNCHER" <<EOF
#!/usr/bin/env bash
exec "$PYTHON_BIN" "$TARGET_AGENT" --config "$INSTALL_DIR/config.json" --daemon --initial-delay 30
EOF
chmod 750 "$LAUNCHER"

if [[ "${EUID:-$(id -u)}" -eq 0 ]] && command -v systemctl >/dev/null 2>&1 && [[ -d /run/systemd/system ]]; then
  cat > /etc/systemd/system/systemmonitor-agent.service <<EOF
[Unit]
Description=SystemMonitor Deployment Detection Agent
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=$LAUNCHER
Restart=always
RestartSec=10
User=root

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable --now systemmonitor-agent.service
  echo "检测代理已安装并启动：systemctl status systemmonitor-agent"
else
  nohup "$LAUNCHER" >> "$INSTALL_DIR/agent.log" 2>&1 &
  echo "检测代理已按当前用户模式启动，日志：$INSTALL_DIR/agent.log"
fi

echo "安装完成：$INSTALL_DIR"
