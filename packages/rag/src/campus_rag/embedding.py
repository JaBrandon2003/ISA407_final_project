"""向量化封装：OpenAI 兼容接口 + 分批 + 重试 + 维度校验。"""

from __future__ import annotations

import time

from openai import OpenAI

from .config import Settings, get_settings

# text-embedding-v4 单次请求最多 10 行
MAX_BATCH_SIZE = 10


class Embedder:
    def __init__(self, settings: Settings | None = None, batch_size: int = MAX_BATCH_SIZE):
        self.settings = settings or get_settings()
        if not self.settings.llm_api_key:
            raise RuntimeError("缺少 LLM_API_KEY，请检查仓库根目录 .env")
        self.batch_size = min(batch_size, MAX_BATCH_SIZE)
        self._client = OpenAI(
            api_key=self.settings.llm_api_key,
            base_url=self.settings.llm_base_url,
        )

    def embed_texts(self, texts: list[str], max_retries: int = 3) -> list[list[float]]:
        """批量向量化，返回顺序与输入一致。"""
        vectors: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            batch = texts[i : i + self.batch_size]
            vectors.extend(self._embed_batch(batch, max_retries))
        return vectors

    def _embed_batch(self, batch: list[str], max_retries: int) -> list[list[float]]:
        last_error: Exception | None = None
        for attempt in range(1, max_retries + 1):
            try:
                resp = self._client.embeddings.create(
                    model=self.settings.embedding_model,
                    input=batch,
                    dimensions=self.settings.embedding_dim,
                    encoding_format="float",
                )
                ordered = sorted(resp.data, key=lambda d: d.index)
                vectors = [list(d.embedding) for d in ordered]
                for vec in vectors:
                    if len(vec) != self.settings.embedding_dim:
                        raise RuntimeError(
                            f"向量维度 {len(vec)} 与配置 {self.settings.embedding_dim} 不一致"
                        )
                return vectors
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                if attempt < max_retries:
                    time.sleep(1.5 * attempt)
        raise RuntimeError(f"向量化失败（重试 {max_retries} 次）: {last_error}")
