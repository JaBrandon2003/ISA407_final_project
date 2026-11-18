#!/usr/bin/env python3
"""初始化 Milvus collection（幂等）。

按 README「Milvus Collection 设计」创建 knowledge_chunks：
    pk / doc_id / chunk_index / content / embedding /
    tenant_id / account / title / publish_time / meta
索引：embedding 建 HNSW(COSINE, M=16, efConstruction=200)，
      account、publish_time 建 INVERTED。

用法：
    python3 scripts/init_milvus_collection.py
    python3 scripts/init_milvus_collection.py --drop      # 删除后重建
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from campus_rag.store import (
    DEFAULT_DIM,
    KNOWLEDGE_COLLECTION,
    ensure_knowledge_collection,
    get_client,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def load_env(path: Path) -> None:
    """极简 .env 加载：已存在的环境变量优先，不覆盖。"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def main() -> int:
    load_env(REPO_ROOT / ".env")

    parser = argparse.ArgumentParser(description="初始化 Milvus collection")
    parser.add_argument(
        "--uri", default=os.getenv("MILVUS_URI", "http://127.0.0.1:19530")
    )
    parser.add_argument(
        "--collection", default=os.getenv("MILVUS_COLLECTION", KNOWLEDGE_COLLECTION)
    )
    parser.add_argument(
        "--dim", type=int, default=int(os.getenv("EMBEDDING_DIM", DEFAULT_DIM))
    )
    parser.add_argument("--drop", action="store_true", help="先删除同名 collection 再重建")
    args = parser.parse_args()

    client = get_client(args.uri)
    print(f"连接 Milvus: {args.uri}")

    if args.drop and args.collection in client.list_collections():
        client.drop_collection(args.collection)
        print(f"已删除 collection: {args.collection}")

    info = ensure_knowledge_collection(
        client, name=args.collection, dim=args.dim
    )

    print(
        f"{'已创建' if info['created'] else '已存在'}"
        f" collection: {info['name']}（维度 {info['dim']}，"
        f"{info['num_fields']} 个字段，{info['num_entities']} 条记录）"
    )
    print("字段:", ", ".join(info["fields"]))
    print("索引:")
    for idx in info["indexes"]:
        metric = f", metric={idx['metric']}" if idx["metric"] else ""
        print(f"  - {idx['field']}: {idx['type']}{metric}")

    print("\n完整概况:")
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
