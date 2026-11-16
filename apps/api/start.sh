#!/usr/bin/env bash
# 启动后端 FastAPI（nohup + disown 脱离会话，SSH 断开后继续运行）
# 跨平台：Linux / macOS / Windows Git Bash 均可执行
# 日志写 $TMPDIR/campus-api.log，PID 写 $TMPDIR/campus-api.pid
set -uo pipefail
# 注：不开启 set -e，因为跨平台辅助函数（_add_path、port_listening 等）
# 内部会故意用返回值做判断，set -e 会导致脚本意外退出

# ---- 跨平台：临时目录 ----
if [ -n "${TMPDIR:-}" ]; then
  TMP_BASE="$TMPDIR"
elif [ -d /tmp ]; then
  TMP_BASE="/tmp"
else
  TMP_BASE="$(pwd)"
fi
LOG_FILE="$TMP_BASE/campus-api.log"
PID_FILE="$TMP_BASE/campus-api.pid"

# ---- 跨平台：补齐 PATH ----
# nohup 启动的子进程不读 .bashrc，且 Windows Git Bash 没有 ~/.local/bin
_add_path() {
  [ -d "$1" ] || return 0
  case ":$PATH:" in
    *":$1:"*) return 0 ;;
  esac
  export PATH="$1:$PATH"
  return 0   # 必须显式返回 0，否则顶层调用在 set -e 下会触发退出
}
_add_path "$HOME/.local/bin"
_add_path "$HOME/.cargo/bin"
_add_path "$HOME/.local/share/pnpm"
_add_path "/usr/local/bin"
_add_path "/usr/bin"
_add_path "/bin"

# ---- 跨平台：端口探测 ----
port_listening() {
  local port="$1"
  # Linux / macOS 优先 ss，退化 netstat
  if command -v ss >/dev/null 2>&1; then
    ss -ltn 2>/dev/null | grep -qE "[:.]${port}[[:space:]]" && return 0
  fi
  if command -v netstat >/dev/null 2>&1; then
    netstat -tln 2>/dev/null | grep -qE "[:.]${port}[[:space:]]" && return 0
  fi
  # 最终兜底：Python socket 尝试 connect
  python3 -c "
import socket, sys
s = socket.socket(); s.settimeout(0.5)
r = s.connect_ex(('127.0.0.1', $port))
s.close(); sys.exit(r)
" 2>/dev/null && return 0
  return 1
}

# ---- 跨平台：进程管理 ----
proc_alive() { kill -0 "$1" 2>/dev/null; }

find_my_pids_by_port() {
  local port="$1"
  if command -v ss >/dev/null 2>&1; then
    ss -ltnp 2>/dev/null | grep -E "[:.]${port}[[:space:]]" | grep -oE 'pid=[0-9]+' | sed 's/pid=//' | sort -u
  elif command -v netstat >/dev/null 2>&1 && command -v lsof >/dev/null 2>&1; then
    lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null | sort -u
  fi
}

# ---- 主逻辑 ----
cd "$(dirname "$0")/../.."

if [ -f "$PID_FILE" ]; then
  OLD_PID=$(cat "$PID_FILE")
  if proc_alive "$OLD_PID"; then
    echo ">>> 后端已在运行（PID $OLD_PID），如需重启请先执行 terminate.sh"
    exit 0
  fi
  rm -f "$PID_FILE"
fi

if ! command -v uv >/dev/null 2>&1; then
  echo ">>> 错误：找不到 uv 命令"
  echo "    Linux/macOS 安装：curl -LsSf https://astral.sh/uv/install.sh | sh"
  echo "    Windows Git Bash 安装：powershell -c \"irm https://astral.sh/uv/install.ps1 | iex\""
  exit 1
fi

nohup uv run --package campus-api uvicorn campus_api.main:app \
  --host 0.0.0.0 --port 8000 --reload > "$LOG_FILE" 2>&1 &
API_PID=$!
echo "$API_PID" > "$PID_FILE"
disown "$API_PID"

for i in $(seq 1 12); do
  sleep 1
  port_listening 8000 && break
done

if port_listening 8000; then
  echo ">>> 后端已启动（PID $API_PID）: http://0.0.0.0:8000"
  echo "    日志: tail -f $LOG_FILE"
  echo "    停止: bash apps/api/terminate.sh"
else
  echo ">>> 后端启动失败，请查看日志: tail -f $LOG_FILE"
  tail -5 "$LOG_FILE" 2>/dev/null || true
  rm -f "$PID_FILE"
  exit 1
fi
