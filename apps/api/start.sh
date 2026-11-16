cd /home/JaBrandon/campus-agent
nohup uv run --package campus-api uvicorn campus_api.main:app \
  --host 0.0.0.0 --port 8000 --reload > /tmp/campus-api.log 2>&1 &