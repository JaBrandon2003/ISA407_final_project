"""SQLite caches so each text is embedded / each rerank prompt is paid for only once."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
import threading

import numpy as np

from . import CACHE_DIR


def _key(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


class _Store:
    def __init__(self, name: str):
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(CACHE_DIR / name, check_same_thread=False)
        self.lock = threading.Lock()
        self.db.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v BLOB)")

    def get(self, k: str):
        with self.lock:
            row = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return row[0] if row else None

    def put_many(self, items: list[tuple[str, bytes | str]]) -> None:
        with self.lock:
            self.db.executemany("INSERT OR REPLACE INTO kv VALUES (?, ?)", items)
            self.db.commit()


class EmbeddingCache:
    """Embeds with the production Embedder; returns L2-normalised float32 matrices."""

    def __init__(self):
        from campus_rag.config import get_settings

        self.settings = get_settings()
        self.tag = f"{self.settings.embedding_model}|{self.settings.embedding_dim}"
        self.store = _Store("embeddings.sqlite")
        self._embedder = None

    @property
    def embedder(self):
        if self._embedder is None:
            from campus_rag.embedding import Embedder

            self._embedder = Embedder(self.settings)
        return self._embedder

    def embed(self, texts: list[str], *, desc: str = "") -> np.ndarray:
        keys = [_key(self.tag, t) for t in texts]
        out: list[np.ndarray | None] = []
        missing: list[int] = []
        for i, k in enumerate(keys):
            blob = self.store.get(k)
            if blob is None:
                out.append(None)
                missing.append(i)
            else:
                out.append(np.frombuffer(blob, dtype=np.float32))

        step = 100
        for start in range(0, len(missing), step):
            idx = missing[start : start + step]
            vecs = self.embedder.embed_texts([texts[i] for i in idx])
            rows = []
            for i, v in zip(idx, vecs):
                arr = np.asarray(v, dtype=np.float32)
                out[i] = arr
                rows.append((keys[i], arr.tobytes()))
            self.store.put_many(rows)
            print(f"  embedded {min(start + step, len(missing))}/{len(missing)} new {desc}", file=sys.stderr)

        mat = np.vstack(out) if out else np.zeros((0, self.settings.embedding_dim), np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        return mat / np.clip(norms, 1e-12, None)


class JsonCache:
    def __init__(self, name: str):
        self.store = _Store(name)

    def get(self, *parts: str):
        v = self.store.get(_key(*parts))
        return None if v is None else json.loads(v)

    def put(self, value, *parts: str) -> None:
        self.store.put_many([(_key(*parts), json.dumps(value, ensure_ascii=False))])
