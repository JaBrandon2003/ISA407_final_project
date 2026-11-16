#!/usr/bin/env bash
# 启动所有基础设施容器（Milvus / MongoDB / Redis / SeaweedFS / Attu）
# 用法：bash start.sh
set -euo pipefail

cd "$(dirname "$0")"

echo ">>> 启动基础设施容器"
sudo docker compose -f deploy/docker-compose.yml up -d

echo ""
echo ">>> 等待容器就绪（最多 60s）"
for i in $(seq 1 12); do
  all_ok=true
  while IFS= read -r line; do
    status=$(echo "$line" | awk '{print $NF}')
    name=$(echo "$line" | awk '{print $1}')
    if [ "$status" != "healthy" ]; then
      all_ok=false
      break
    fi
  done < <(sudo docker compose -f deploy/docker-compose.yml ps --format "table {{.Name}}\t{{.Status}}" | tail -n +2)
  $all_ok && break
  sleep 5
done

echo ""
sudo docker compose -f deploy/docker-compose.yml ps

echo ""
echo ">>> 基础设施启动完成"
echo "    Milvus   SDK        http://127.0.0.1:19530"
echo "    Milvus   健康检查  http://127.0.0.1:9091/healthz"
echo "    Attu     可视化    http://127.0.0.1:8002"
echo "    MongoDB             mongodb://campus:campus@127.0.0.1:27017"
echo "    Redis               redis://127.0.0.1:6379"
echo "    S3       兼容      http://127.0.0.1:8333 (minioadmin/minioadmin)"
