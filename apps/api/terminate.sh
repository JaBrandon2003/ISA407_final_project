#!/usr/bin/env bash
# 停止后端 FastAPI
# 跨平台：Linux / macOS / Windows Git Bash 均可执行
set -o pipefail

# ---- 跨平台：临时目录 ----
if [ -n "${TMPDIR:-}" ]; then
  TMP_BASE="$TMPDIR"
elif [ -d /tmp ]; then
  TMP_BASE="/tmp"
else
  TMP_BASE="$(pwd)"
fi
PID_FILE="$TMP_BASE/campus-api.pid"

PORT=8000
PATTERN="campus_api.main:app"

# ---- 跨平台：进程查找/杀死 ----
_kill_pids() {
  local signal="$1"; shift
  local pids=("$@")
  for pid in "${pids[@]}"; do
    [ -n "$pid" ] || continue
    case "$signal" in
      TERM) kill -TERM "$pid" 2>/dev/null || true ;;
      KILL) kill -KILL "$pid" 2>/dev/null || true ;;
    esac
  done
}

_pids_by_pattern() {
  if command -v pgrep >/dev/null 2>&1; then
    pgrep -f "$PATTERN" 2>/dev/null || true
  else
    ps -ef 2>/dev/null | grep -F "$PATTERN" | grep -v grep | awk '{print $2}' || true
  fi
}

_pids_by_port() {
  local port="$1"
  if command -v ss >/dev/null 2>&1; then
    ss -ltnp 2>/dev/null | grep -E "[:.]${port}[[:space:]]" | grep -oE 'pid=[0-9]+' | sed 's/pid=//' | sort -u
  elif command -v lsof >/dev/null 2>&1; then
    lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null | sort -u
  elif command -v netstat >/dev/null 2>&1; then
    netstat -tlnp 2>/dev/null | grep -E "[:.]${port}[[:space:]]" | awk '{for(i=1;i<=NF;i++) if($i ~ /pid=/) {sub(/.*pid=/,"",$i); sub(/,.*/,"",$i); print $i}}' | sort -u
  fi
}

_port_listening() {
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
# 1. 优先按 PID 文件
if [ -f "$PID_FILE" ]; then
  OLD_PID=$(cat "$PID_FILE")
  if kill -0 "$OLD_PID" 2>/dev/null; then
    kill -TERM "$OLD_PID" 2>/dev/null || true
    echo "已发送 TERM 信号给 PID $OLD_PID"
  fi
  rm -f "$PID_FILE"
fi

# 2. 按进程名匹配（覆盖 --reload 子进程）
MATCH_PIDS=$(_pids_by_pattern)
if [ -n "${MATCH_PIDS:-}" ]; then
  echo "$MATCH_PIDS" | while read -r pid; do
    kill -TERM "$pid" 2>/dev/null || true
    echo "已发送 TERM 信号: $PATTERN (pid $pid)"
  done
fi

sleep 2

# 3. 仍未退出则 KILL
if [ -n "${MATCH_PIDS:-}" ]; then
  echo "$MATCH_PIDS" | while read -r pid; do
    kill -0 "$pid" 2>/dev/null && kill -KILL "$pid" 2>/dev/null || true
  done
fi

# 4. 兜底：按端口清理
PORT_PIDS=$(_pids_by_port "$PORT")
if [ -n "${PORT_PIDS:-}" ]; then
  echo "端口 $PORT 仍被占用（pid: $PORT_PIDS），尝试结束"
  echo "$PORT_PIDS" | while read -r pid; do
    kill -TERM "$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true
  done
fi

sleep 1
if _port_listening "$PORT"; then
  echo "警告：端口 $PORT 仍被占用，请手动检查端口占用进程"
  exit 1
fi

echo "campus-api 已停止，端口 $PORT 已释放"
