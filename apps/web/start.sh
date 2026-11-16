#!/usr/bin/env bash
# 启动前端 Vite dev server（nohup + disown 脱离会话，SSH 断开后继续运行）
# 跨平台：Linux / macOS / Windows Git Bash 均可执行
# 日志写 $TMPDIR/campus-web.log，PID 写 $TMPDIR/campus-web.pid
set -uo pipefail
# 注：不开启 set -e，因为跨平台辅助函数内部会故意用返回值做判断

# ---- 跨平台：临时目录 ----
if [ -n "${TMPDIR:-}" ]; then
  TMP_BASE="$TMPDIR"
elif [ -d /tmp ]; then
  TMP_BASE="/tmp"
else
  TMP_BASE="$(pwd)"
fi
LOG_FILE="$TMP_BASE/campus-web.log"
PID_FILE="$TMP_BASE/campus-web.pid"

# ---- 跨平台：补齐 PATH ----
_add_path() {
  [ -d "$1" ] || return 0
  case ":$PATH:" in
    *":$1:"*) return 0 ;;
  esac
  export PATH="$1:$PATH"
  return 0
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
  if command -v ss >/dev/null 2>&1; then
    ss -ltn 2>/dev/null | grep -qE "[:.]${port}[[:space:]]" && return 0
  fi
  if command -v netstat >/dev/null 2>&1; then
    netstat -tln 2>/dev/null | grep -qE "[:.]${port}[[:space:]]" && return 0
  fi
  python3 -c "
import socket, sys
s = socket.socket(); s.settimeout(0.5)
r = s.connect_ex(('127.0.0.1', $port))
s.close(); sys.exit(r)
" 2>/dev/null && return 0
  return 1
}

# ---- 主逻辑 ----
cd "$(dirname "$0")"

if [ ! -d node_modules ]; then
  echo ">>> 首次启动，安装前端依赖"
  if ! command -v pnpm >/dev/null 2>&1; then
    echo ">>> 错误：找不到 pnpm 命令"
    echo "    执行：corepack enable && corepack prepare pnpm@latest --activate"
    exit 1
  fi
  pnpm install
fi

if [ -f "$PID_FILE" ]; then
  OLD_PID=$(cat "$PID_FILE")
  if kill -0 "$OLD_PID" 2>/dev/null; then
    echo ">>> 前端已在运行（PID $OLD_PID），如需重启请先执行 terminate.sh"
    exit 0
  fi
  rm -f "$PID_FILE"
fi

if ! command -v pnpm >/dev/null 2>&1; then
  echo ">>> 错误：找不到 pnpm 命令"
  echo "    执行：corepack enable && corepack prepare pnpm@latest --activate"
  exit 1
fi

nohup pnpm dev --host 0.0.0.0 --port 5173 > "$LOG_FILE" 2>&1 &
WEB_PID=$!
echo "$WEB_PID" > "$PID_FILE"
disown "$WEB_PID"

for i in $(seq 1 12); do
  sleep 1
  port_listening 5173 && break
done

if port_listening 5173; then
  echo ">>> 前端已启动（PID $WEB_PID）: http://0.0.0.0:5173"
  echo "    日志: tail -f $LOG_FILE"
  echo "    停止: bash apps/web/terminate.sh"
else
  echo ">>> 前端启动失败，请查看日志: tail -f $LOG_FILE"
  tail -5 "$LOG_FILE" 2>/dev/null || true
  rm -f "$PID_FILE"
  exit 1
fi
