#!/usr/bin/env python3
"""一次性脚本：遍历 articles.json 中的微信公众号链接，调用解析接口抓取文章，
每篇按 `序号_标题.txt` 归档到 data_collection/articles_txt/。

接口：POST http://20.205.143.4:5000/api/article
请求体：{"url": "https://mp.weixin.qq.com/s/xxxxx"}
取用字段：title、plain_content

用法：
    python3 data_collection/fetch_articles.py                # 增量抓取
    python3 data_collection/fetch_articles.py --force        # 全部重抓
    python3 data_collection/fetch_articles.py --limit 2      # 只抓前 2 条（试跑）
    python3 data_collection/fetch_articles.py --base-url http://127.0.0.1:5000
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# ============================================================================
# 接口配置
# ============================================================================

DEFAULT_BASE_URL = "http://20.205.143.4:5000"
ARTICLE_PATH = "/api/article"

TIMEOUT = 60          # 单篇解析含抓取+清洗，留足时间
MAX_RETRIES = 5
RETRY_BACKOFF = 2

# 接口有速率限制：连发 2 次就会被拦，需按最小间隔串行请求
MIN_INTERVAL = 1.2        # 两次请求之间的最小间隔（秒）
RATE_LIMIT_WAIT = 16      # 被限流后的冷却时间（秒）

TITLE_KEY = "title"
CONTENT_KEY = "plain_content"


# ============================================================================
# 实现
# ============================================================================

# ============================================================================
# 限速器：保证任意两次请求之间至少间隔 MIN_INTERVAL 秒
# ============================================================================

_rate_lock = threading.Lock()
_last_request_at = 0.0


def throttle() -> None:
    """按全局最小间隔阻塞，配合 --concurrency 1 使用时是严格的串行节流。"""
    global _last_request_at
    with _rate_lock:
        now = time.monotonic()
        wait = MIN_INTERVAL - (now - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        _last_request_at = time.monotonic()


class RateLimited(Exception):
    """接口明确返回限流。"""


def fetch_one(base_url: str, article_url: str) -> dict:
    """调用 /api/article 抓取单篇，返回 {'url','title','plain_content'}。"""
    endpoint = f"{base_url.rstrip('/')}{ARTICLE_PATH}"
    body = json.dumps({"url": article_url}).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "campus-agent/1.0",
    }

    last_error: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            throttle()
            req = urllib.request.Request(
                endpoint, data=body, headers=headers, method="POST"
            )
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)

            # 接口统一返回 {"success": bool, "data": ..., "error": str}
            if isinstance(data, dict) and data.get("success") is False:
                err = str(data.get("error") or "未知错误")
                if "Rate limited" in err or "过快" in err or "频繁" in err:
                    raise RateLimited(err)
                raise ValueError(err)

            # 兼容 {"data": {...}} / {"result": {...}} 包裹
            payload = data
            if isinstance(data, dict):
                for key in ("data", "result", "article"):
                    inner = data.get(key)
                    if isinstance(inner, dict) and (
                        TITLE_KEY in inner or CONTENT_KEY in inner
                    ):
                        payload = inner
                        break

            if not isinstance(payload, dict):
                raise ValueError(f"返回结构异常: {raw[:200]}")

            title = str(payload.get(TITLE_KEY) or "").strip()
            content = str(payload.get(CONTENT_KEY) or "").strip()
            if not title and not content:
                raise ValueError(
                    f"返回中缺少 {TITLE_KEY}/{CONTENT_KEY}: {raw[:200]}"
                )

            return {"url": article_url, "title": title, "plain_content": content}

        except RateLimited as exc:
            last_error = exc
            if attempt < MAX_RETRIES:
                print(f"    限流，冷却 {RATE_LIMIT_WAIT}s 后重试（第 {attempt} 次）")
                time.sleep(RATE_LIMIT_WAIT)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:200]
            last_error = RuntimeError(f"HTTP {exc.code}: {detail}")
            if exc.code == 429 and attempt < MAX_RETRIES:
                time.sleep(RATE_LIMIT_WAIT)
            elif attempt < MAX_RETRIES:
                time.sleep(RETRY_BACKOFF * attempt)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_BACKOFF * attempt)

    raise RuntimeError(f"重试 {MAX_RETRIES} 次仍失败: {last_error}")


def safe_filename(text: str, limit: int = 80) -> str:
    """把标题清洗成合法文件名。"""
    text = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", text)
    text = re.sub(r"\s+", " ", text).strip(" ._")
    return (text[:limit] or "untitled").rstrip(" ._")


def load_urls(path: Path) -> list[str]:
    """读取并去重链接，保持原顺序。"""
    data = json.loads(path.read_text(encoding="utf-8"))
    urls = data.get("urls", data) if isinstance(data, dict) else data
    seen: set[str] = set()
    ordered: list[str] = []
    for url in urls:
        url = (url or "").strip()
        if url and url not in seen:
            seen.add(url)
            ordered.append(url)
    return ordered


def main() -> int:
    global MIN_INTERVAL
    base_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="批量抓取公众号文章并归档为 txt")
    parser.add_argument("--input", type=Path, default=base_dir / "articles.json")
    parser.add_argument("--out", type=Path, default=base_dir / "articles_txt")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--concurrency", type=int, default=1, help="并发数，接口限流建议保持 1")
    parser.add_argument("--interval", type=float, default=MIN_INTERVAL, help="请求最小间隔（秒）")
    parser.add_argument("--limit", type=int, default=0, help="只处理前 N 条，0 表示全部")
    parser.add_argument("--force", action="store_true", help="忽略归档记录全部重抓")
    args = parser.parse_args()

    MIN_INTERVAL = max(0.0, args.interval)

    urls = load_urls(args.input)
    if args.limit > 0:
        urls = urls[: args.limit]

    args.out.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / "manifest.json"

    manifest: dict[str, dict] = {}
    if manifest_path.exists() and not args.force:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    pending: list[tuple[int, str]] = []
    for idx, url in enumerate(urls, start=1):
        record = manifest.get(url)
        if record and (args.out / record["file"]).exists():
            continue
        pending.append((idx, url))

    print(
        f"总链接 {len(urls)} 条，已归档 {len(urls) - len(pending)} 条，"
        f"待抓取 {len(pending)} 条，接口 {args.base_url}{ARTICLE_PATH}"
    )
    if not pending:
        return 0

    ok = 0
    empty = 0
    failed: list[tuple[str, str]] = []

    with ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as pool:
        futures = {pool.submit(fetch_one, args.base_url, url): (idx, url)
                   for idx, url in pending}
        for done, future in enumerate(as_completed(futures), start=1):
            idx, url = futures[future]
            try:
                item = future.result()
                name = f"{idx:03d}_{safe_filename(item['title'])}.txt"
                text = f"{item['title']}\n\n{item['plain_content']}\n"
                (args.out / name).write_text(text, encoding="utf-8")
                manifest[url] = {
                    "file": name,
                    "title": item["title"],
                    "chars": len(item["plain_content"]),
                }
                ok += 1
                if not item["plain_content"]:
                    empty += 1
                print(f"[{done}/{len(pending)}] OK   {name} ({len(item['plain_content'])} 字)")
            except Exception as exc:  # noqa: BLE001
                failed.append((url, str(exc)))
                print(f"[{done}/{len(pending)}] FAIL {url}\n      {exc}")

            # 每完成一条即落盘，支持断点续跑
            manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    print(f"\n完成：成功 {ok} 篇（其中空正文 {empty} 篇），失败 {len(failed)} 条")
    print(f"输出目录：{args.out}")
    if failed:
        print("\n失败清单：")
        for url, err in failed:
            print(f"  - {url}\n    {err}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
