#!/usr/bin/env python3
"""入库脚本：读取归档 txt，切片、向量化并写入 Milvus / MongoDB。

默认只处理 1 篇，确认链路可用后再逐步放开：
    python3 scripts/ingest_articles.py                 # 只入库第 1 篇
    python3 scripts/ingest_articles.py --limit 5       # 入库前 5 篇
    python3 scripts/ingest_articles.py --file 001_xxx.txt
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from campus_rag.config import get_settings
from campus_rag.ingest import Ingestor, load_article_file

REPO_ROOT = Path(__file__).resolve().parents[1]
ARTICLE_DIR = REPO_ROOT / "data_collection" / "articles_txt"


def main() -> int:
    parser = argparse.ArgumentParser(description="文章切片入库")
    parser.add_argument("--dir", type=Path, default=ARTICLE_DIR)
    parser.add_argument("--file", default="", help="只入库指定文件名")
    parser.add_argument("--limit", type=int, default=1, help="最多处理多少篇")
    parser.add_argument("--no-mongo", action="store_true", help="只写 Milvus，不写原文到 MongoDB")
    args = parser.parse_args()

    settings = get_settings()
    manifest_path = args.dir / "manifest.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.exists()
        else {}
    )
    url_by_file = {rec["file"]: url for url, rec in manifest.items()}

    if args.file:
        files = [args.dir / args.file]
    else:
        files = sorted(args.dir.glob("*.txt"))[: max(1, args.limit)]

    if not files:
        print(f"未找到待入库文件: {args.dir}", file=sys.stderr)
        return 1

    ingestor = Ingestor(settings=settings, with_mongo=not args.no_mongo)
    print(
        f"切片配置: {settings.chunk_tokens} token/片，"
        f"重叠 {int(settings.chunk_overlap_ratio * 100)}%，"
        f"embedding={settings.embedding_model}({settings.embedding_dim}d)"
    )

    ok = 0
    failed: list[tuple[str, str]] = []
    for path in files:
        try:
            title, body = load_article_file(path)
            result = ingestor.ingest(
                title=title,
                text=body,
                url=url_by_file.get(path.name, ""),
            )
        except Exception as exc:  # noqa: BLE001 - 单篇失败不中断批量
            failed.append((path.name, str(exc)))
            print(f"[FAIL] {path.name}: {exc}")
            continue

        ok += 1
        print(
            f"[{ok}/{len(files)}] {path.name}\n"
            f"    doc_id={result.doc_id}  分片={result.num_chunks}  "
            f"token≈{result.total_tokens}"
        )
        for preview in result.chunk_previews:
            print(f"    · {preview}…")

    print(f"\n完成：成功 {ok} 篇，失败 {len(failed)} 篇")
    if failed:
        for name, err in failed:
            print(f"  - {name}: {err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
