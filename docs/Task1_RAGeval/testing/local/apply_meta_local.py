"""Local stack only: copy account / publish_time from data_collection/articles_meta.json into
the local MongoDB `articles` (matched by url), offline. backfill_meta.py skips items already in
its state file, so it never writes them to a fresh database. Then run
scripts/sync_metadata_to_milvus.py to copy the fields onto the Milvus chunks.

    uv run python testing/local/apply_meta_local.py
"""

import json
from pathlib import Path

from campus_rag.config import get_settings
from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[2]
meta = json.loads((ROOT / "data_collection" / "articles_meta.json").read_text(encoding="utf-8"))
s = get_settings()
assert "127.0.0.1" in s.mongo_uri or "localhost" in s.mongo_uri, "local MongoDB only"
col = MongoClient(s.mongo_uri)[s.mongo_db]["articles"]
n = 0
for url, m in meta.items():
    if m.get("status") != "ok":
        continue
    r = col.update_one({"url": url}, {"$set": {"account": m.get("author", ""), "publish_time": int(m.get("publish_time") or 0)}})
    n += r.matched_count
print(f"updated {n} articles")
