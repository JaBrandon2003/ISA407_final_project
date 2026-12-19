"""文章入库：切片 → 向量化 → 写入 Milvus，原文与元数据写入 MongoDB。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime

from pymilvus import MilvusClient
from pymongo import MongoClient

from .chunking import chunk_text, count_tokens
from .config import Settings, get_settings
from .embedding import Embedder
from .store.schema import TENANT_PUBLIC


def hash_id(*parts: str, length: int = 32) -> str:
    raw = "|".join(parts).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:length]


@dataclass
class IngestResult:
    doc_id: str
    title: str
    num_chunks: int
    total_tokens: int
    inserted: bool
    chunk_previews: list[str] = field(default_factory=list)


class Ingestor:
    """负责单篇文章的完整入库流程，幂等（同 doc_id 先删后写）。"""

    def __init__(
        self,
        milvus_client: MilvusClient | None = None,
        embedder: Embedder | None = None,
        settings: Settings | None = None,
        with_mongo: bool = True,
    ):
        self.settings = settings or get_settings()
        self.milvus = milvus_client or MilvusClient(uri=self.settings.milvus_uri)
        self.embedder = embedder or Embedder(self.settings)
        self.collection = self.settings.milvus_collection

        self.articles = None
        if with_mongo:
            self._mongo = MongoClient(self.settings.mongo_uri)
            self.articles = self._mongo[self.settings.mongo_db]["articles"]

    def ingest(
        self,
        title: str,
        text: str,
        *,
        url: str = "",
        account: str = "",
        publish_time: int = 0,
        doc_id: str | None = None,
    ) -> IngestResult:
        doc_id = doc_id or hash_id(url or title, text[:500])
        chunks = chunk_text(
            text,
            max_tokens=self.settings.chunk_tokens,
            overlap_ratio=self.settings.chunk_overlap_ratio,
        )
        if not chunks:
            return IngestResult(doc_id, title, 0, 0, inserted=False)

        # 分片前缀，提升召回可读性与上下文完整度
        prefix = f"【{account} > {title}】" if account else f"【{title}】"
        contents = [f"{prefix}\n{chunk}" for chunk in chunks]

        vectors = self.embedder.embed_texts(contents)

        rows = [
            {
                "pk": hash_id(doc_id, str(i), chunk, length=16),
                "doc_id": doc_id,
                "chunk_index": i,
                "content": content[:8192],
                "embedding": vector,
                "tenant_id": TENANT_PUBLIC,
                "account": account[:128],
                "title": title[:512],
                "publish_time": publish_time,
                "meta": {
                    "url": url,
                    "title_path": [account, title] if account else [title],
                    "images": [],
                },
            }
            for i, (content, vector, chunk) in enumerate(
                zip(contents, vectors, chunks, strict=True)
            )
        ]

        # 幂等：先清掉该文档的旧分片，避免重跑产生残片
        self.milvus.delete(
            collection_name=self.collection, filter=f'doc_id == "{doc_id}"'
        )
        self.milvus.upsert(collection_name=self.collection, data=rows)

        if self.articles is not None:
            self.articles.update_one(
                {"_id": doc_id},
                {
                    "$set": {
                        "article_id": doc_id,
                        "title": title,
                        "account": account,
                        "url": url,
                        "publish_time": publish_time,
                        "text": text,
                        "num_chunks": len(chunks),
                        "updated_at": datetime.now(UTC),
                    }
                },
                upsert=True,
            )

        return IngestResult(
            doc_id=doc_id,
            title=title,
            num_chunks=len(chunks),
            total_tokens=sum(count_tokens(c) for c in chunks),
            inserted=True,
            chunk_previews=[c[:40].replace("\n", " ") for c in contents[:3]],
        )


def load_article_file(path) -> tuple[str, str]:
    """读取归档 txt：首行标题，空行后为正文。"""
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n", 1)
    title = lines[0].strip()
    body = lines[1].lstrip() if len(lines) > 1 else ""
    return title, body
