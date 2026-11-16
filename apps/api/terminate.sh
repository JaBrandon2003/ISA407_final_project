#!/usr/bin/env bash
# 停止 campus-api（uvicorn 主进程、reload 子进程及占用端口的残留进程）
set -u

PORT=8000
PATTERN="campus_api.main:app"

if pgrep -f "$PATTERN" >/dev/null 2>&1; then
  pkill -TERM -f "$PATTERN"
  echo "已发送 TERM 信号: $PATTERN"
  sleep 2
else
  echo "未发现运行中的 campus-api 进程"
fi

# 仍未退出则强制结束
if pgrep -f "$PATTERN" >/dev/null 2>&1; then
  pkill -KILL -f "$PATTERN"
  echo "已强制结束残留进程"
fi

# 兜底：按端口清理（--reload 子进程可能不在上面的匹配范围内）
PORT_PIDS=$(ss -ltnp "sport = :$PORT" 2>/dev/null | grep -oP 'pid=\K[0-9]+' | sort -u)
if [ -n "${PORT_PIDS:-}" ]; then
  echo "端口 $PORT 仍被占用（pid: $PORT_PIDS），尝试结束"
  kill $PORT_PIDS 2>/dev/null || true
  sleep 1
fi

if ss -ltn "sport = :$PORT" 2>/dev/null | grep -q ":$PORT"; then
  echo "警告：端口 $PORT 仍被占用，请手动检查: ss -ltnp | grep :$PORT"
  exit 1
fi

echo "campus-api 已停止，端口 $PORT 已释放"
