## 注意！如果要在windows上运行，请使用git bash（安装git for windows后自带）

## 导航到campus-agent目录下
cd ../../
nohup uv run --package campus-api uvicorn campus_api.main:app \
  --host 0.0.0.0 --port 8000 --reload > /tmp/campus-api.log 2>&1 &