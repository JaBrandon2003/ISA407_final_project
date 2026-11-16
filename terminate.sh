#!/usr/bin/env bash
# 停止所有基础设施容器（保留数据卷，不删除）
# 用法：bash terminate.sh
set -euo pipefail

cd "$(dirname "$0")"

echo ">>> 停止基础设施容器"
sudo docker compose -f deploy/docker-compose.yml down

echo ""
echo ">>> 容器已停止，数据卷保留在 deploy/volumes/"
echo "    如需连同数据一起清理：sudo docker compose -f deploy/docker-compose.yml down -v"
