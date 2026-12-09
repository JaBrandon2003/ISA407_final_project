"""Chunking variants built on the production chunker (campus_rag.chunking)."""

from __future__ import annotations

from dataclasses import dataclass

from campus_rag.chunking import chunk_text

from .corpus import Article


@dataclass(frozen=True)
class ChunkConfig:
    max_tokens: int = 500  # production default (CHUNK_TOKENS)
    overlap: float = 0.2  # production default (CHUNK_OVERLAP_RATIO)
    title_prefix: bool = True  # production prepends 【title】 to every chunk

    @property
    def key(self) -> str:
        return f"c{self.max_tokens}_o{int(self.overlap * 100)}_{'p' if self.title_prefix else 'np'}"


@dataclass(frozen=True)
class Chunk:
    cid: str  # "<aid>#<index>"
    aid: str
    index: int
    text: str  # what gets embedded / indexed (with prefix if enabled)
    body: str  # chunk without prefix


def build_chunks(corpus: dict[str, Article], cfg: ChunkConfig) -> list[Chunk]:
    chunks: list[Chunk] = []
    for aid, art in corpus.items():
        pieces = chunk_text(art.text, max_tokens=cfg.max_tokens, overlap_ratio=cfg.overlap)
        if not pieces:  # e.g. image-only article: still index the title
            pieces = [art.title]
        for i, body in enumerate(pieces):
            text = f"【{art.title}】\n{body}" if cfg.title_prefix else body
            chunks.append(Chunk(cid=f"{aid}#{i}", aid=aid, index=i, text=text, body=body))
    return chunks
