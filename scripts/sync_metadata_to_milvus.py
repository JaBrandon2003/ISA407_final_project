"""把 MongoDB 中的文章元数据（account / publish_time）同步到 Milvus 分片。

Milvus 2.6 支持 upsert partial_update：只需传主键 + 要改的标量字段，
不会触碰 content / embedding。

用法：
    uv run python scripts/sync_metadata_to_milvus.py --dry-run   # 只看会改多少
    uv run python scripts/sync_metadata_to_milvus.py            # 实际写入
"""

from __future__ import annotations

import argparse

from pymilvus import MilvusClient
from pymongo import MongoClient

from campus_rag.config import get_settings

BATCH_SIZE = 200


def flush(client: MilvusClient, collection: str, rows: list[dict], dry_run: bool) -> int:
    if not rows:
        return 0
    if not dry_run:
        for start in range(0, len(rows), BATCH_SIZE):
            client.upsert(
                collection,
                data=rows[start : start + BATCH_SIZE],
                partial_update=True,
            )
    count = len(rows)
    rows.clear()
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description="同步文章元数据到 Milvus")
    parser.add_argument("--dry-run", action="store_true", help="只统计，不写入")
    args = parser.parse_args()

    settings = get_settings()
    articles = MongoClient(settings.mongo_uri)[settings.mongo_db]["articles"]
    client = MilvusClient(uri=settings.milvus_uri)
    collection = settings.milvus_collection

    synced_articles = 0
    synced_chunks = 0
    skipped = 0
    pending: list[dict] = []

    for doc in articles.find({}, {"account": 1, "publish_time": 1}):
        account = (doc.get("account") or "").strip()
        publish_time = int(doc.get("publish_time") or 0)
        if not account and publish_time <= 0:
            skipped += 1
            continue

        rows = client.query(
            collection,
            filter=f'doc_id == "{doc["_id"]}"',
            output_fields=["pk"],
            limit=16384,
        )
        if not rows:
            skipped += 1
            continue

        pending.extend(
            {"pk": row["pk"], "account": account, "publish_time": publish_time}
            for row in rows
        )
        synced_articles += 1
        synced_chunks += len(rows)
        if len(pending) >= BATCH_SIZE:
            flush(client, collection, pending, args.dry_run)

    flush(client, collection, pending, args.dry_run)
    if not args.dry_run:
        client.flush(collection)

    mode = "DRY-RUN" if args.dry_run else "完成"
    print(
        f"{mode}：文章 {synced_articles} 篇，分片 {synced_chunks} 条，"
        f"跳过（无元数据或无分片）{skipped} 篇"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
