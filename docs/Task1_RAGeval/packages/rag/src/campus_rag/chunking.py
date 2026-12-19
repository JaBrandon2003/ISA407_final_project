"""文本分片。

规则：
- 每片目标 500 token（可通过 CHUNK_TOKENS 调整）
- 相邻片重叠 20%（100 token）
- 每个分片必须以句末标点结尾（。！？!?…），缺失时补「。」

token 计数采用轻量估算：中日韩字符按 1 token，其余字符按 4 字符 1 token。
对中文公众号文章足够准确，且避免引入 tokenizer 依赖。
"""

from __future__ import annotations

import math
import re

# 句末标点：分片必须落在这些字符之后
SENTENCE_END = "。！？!?…"
# 超长句的次级切分点
SOFT_BREAK = "，、；;：:,"

_SENTENCE_RE = re.compile(rf"[^{SENTENCE_END}]+[{SENTENCE_END}]+|[^{SENTENCE_END}]+$")


def count_tokens(text: str) -> int:
    """估算 token 数。"""
    if not text:
        return 0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    return cjk + math.ceil((len(text) - cjk) / 4)


def normalize(text: str) -> str:
    """合并多余空白（公众号正文常带大量空行）。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\u3000]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_sentences(text: str) -> list[str]:
    """按句末标点切句，保留标点。"""
    sentences = [s.strip() for s in _SENTENCE_RE.findall(text)]
    return [s for s in sentences if s]


def _ensure_sentence_end(chunk: str) -> str:
    """保证分片以句末标点结尾。"""
    chunk = chunk.rstrip()
    if not chunk:
        return chunk
    if chunk[-1] in SENTENCE_END:
        return chunk
    return chunk + "。"


def _split_long_sentence(sentence: str, max_tokens: int) -> list[str]:
    """把超过 max_tokens 的单句按次级标点切开；仍超长则硬切。"""
    if count_tokens(sentence) <= max_tokens:
        return [sentence]

    pieces: list[str] = []
    buf = ""
    for ch in sentence:
        # 超过上限且当前字符是次级断点，则在此断开
        if count_tokens(buf) >= max_tokens and ch in SOFT_BREAK:
            pieces.append(_ensure_sentence_end(buf))
            buf = ch
            continue
        buf += ch
        if count_tokens(buf) >= max_tokens:
            pieces.append(_ensure_sentence_end(buf))
            buf = ""

    if buf.strip():
        pieces.append(_ensure_sentence_end(buf))
    return pieces


def chunk_text(
    text: str,
    max_tokens: int = 500,
    overlap_ratio: float = 0.2,
) -> list[str]:
    """把正文切成若干分片，每片以句号结尾，相邻分片按比例重叠。"""
    if max_tokens <= 0:
        raise ValueError("max_tokens 必须为正整数")
    if not 0 <= overlap_ratio < 1:
        raise ValueError("overlap_ratio 必须在 [0, 1) 之间")

    text = normalize(text)
    if not text:
        return []

    overlap_tokens = int(max_tokens * overlap_ratio)

    # 先按句切分，超长句再拆
    sentences: list[str] = []
    for sent in split_sentences(text):
        sentences.extend(_split_long_sentence(sent, max_tokens))

    chunks: list[str] = []
    start = 0
    total = len(sentences)

    while start < total:
        # 贪心累积句子直到逼近上限
        end = start
        tokens = 0
        while end < total:
            next_tokens = count_tokens(sentences[end])
            if tokens + next_tokens > max_tokens and end > start:
                break
            tokens += next_tokens
            end += 1

        chunk = _ensure_sentence_end("".join(sentences[start:end]))
        chunks.append(chunk)

        if end >= total:
            break

        # 从本片尾部回收若干句作为下一片的开头（重叠区）
        overlap_start = end
        overlap_count = 0
        while overlap_start > start and overlap_count < overlap_tokens:
            overlap_start -= 1
            overlap_count += count_tokens(sentences[overlap_start])

        # 避免重叠区吞掉整片导致死循环：至少前进一句
        next_start = max(overlap_start, start + 1)
        start = next_start

    return chunks
