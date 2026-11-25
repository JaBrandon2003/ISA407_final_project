"""Load the archived WeChat articles exactly as ``scripts/ingest_articles.py`` does."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache

from . import REPO_ROOT

ARTICLE_DIR = REPO_ROOT / "data_collection" / "articles_txt"
META_PATH = REPO_ROOT / "data_collection" / "articles_meta.json"


@dataclass(frozen=True)
class Article:
    aid: str  # 3-digit file prefix, e.g. "276" -- the id used in benchmark labels
    file: str
    title: str
    text: str  # body without the title line
    url: str
    publish_time: int  # unix seconds, 0 if unknown
    system_doc_id: str  # doc_id that the production ingest assigns (for end-to-end eval)


def _hash_id(*parts: str, length: int = 32) -> str:
    # mirrors campus_rag.ingest.hash_id
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:length]


@lru_cache
def load_corpus() -> dict[str, Article]:
    manifest = json.loads((ARTICLE_DIR / "manifest.json").read_text(encoding="utf-8"))
    url_by_file = {rec["file"]: url for url, rec in manifest.items()}
    meta = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}

    corpus: dict[str, Article] = {}
    for path in sorted(ARTICLE_DIR.glob("*.txt")):
        raw = path.read_text(encoding="utf-8")
        first, _, rest = raw.partition("\n")
        title, body = first.strip(), rest.lstrip()
        url = url_by_file.get(path.name, "")
        aid = path.name.split("_", 1)[0]
        if aid in corpus:
            raise ValueError(f"duplicate article id {aid}: {path.name}")
        corpus[aid] = Article(
            aid=aid,
            file=path.name,
            title=title,
            text=body,
            url=url,
            publish_time=int((meta.get(url) or {}).get("publish_time") or 0),
            system_doc_id=_hash_id(url or title, body[:500]),
        )
    return corpus
