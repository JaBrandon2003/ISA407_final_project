"""通用小工具：文本解码、标题正文拆分、时间参数解析。"""

from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException


def decode_text(raw: bytes) -> str:
    """上传文件解码：优先 UTF-8，退回 GB18030。"""
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def split_title_body(text: str) -> tuple[str, str]:
    """按归档约定拆分：首行为标题，其后为正文。"""
    normalized = text.replace("\r\n", "\n")
    title, _, body = normalized.partition("\n")
    return title.strip(), body.lstrip("\n")


def coerce_timestamp(value: object) -> int:
    """尽量把 int / 数字串 / ISO 日期转成 Unix 秒，失败时返回 0（默认值兜底）。"""
    if value is None or value == "" or isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    try:
        return int(datetime.fromisoformat(text).timestamp())
    except ValueError:
        return 0


def parse_publish_after(value: str | int | None) -> int | None:
    """把 `2026-01-01` / `1767225600` 统一转成 Unix 秒。"""
    if value is None or value == "":
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    try:
        return int(datetime.fromisoformat(text).timestamp())
    except ValueError:
        raise HTTPException(
            status_code=422, detail=f"publish_after 格式非法: {value}（用 ISO 日期或 Unix 秒）"
        ) from None
