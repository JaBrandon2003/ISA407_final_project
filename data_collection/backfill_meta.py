#!/usr/bin/env python3
"""一次性脚本：为 MongoDB 中的文章回填公众号名称与发布时间。

接口：POST http://20.205.143.4:5000/api/article
请求体：{"url": "https://mp.weixin.qq.com/s/xxxxx"}
取用字段：title、author、publish_time（Unix 秒）

匹配方式：用接口返回的 title 精确匹配 `campus_agent.articles`，
        回填 account=author、publish_time=publish_time。
        找不到对应记录的文章（如已剔除的纯图片文章）直接跳过。

用法：
    uv run python data_collection/backfill_meta.py            # 断点续跑
    uv run python data_collection/backfill_meta.py --force    # 忽略进度全部重跑
    uv run python data_collection/backfill_meta.py --limit 2  # 只跑前 2 条
"""

from __future__ import annotations

import argparse
import json
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from pymongo import MongoClient

from campus_rag.config import get_settings

# ============================================================================
# 接口配置（与 fetch_articles.py 保持一致）
# ============================================================================

DEFAULT_BASE_URL = "http://20.205.143.4:5000"
ARTICLE_PATH = "/api/article"

TIMEOUT = 60
MAX_RETRIES = 5
RETRY_BACKOFF = 2

MIN_INTERVAL = 12.5      # 接口单 IP 5 次/分钟，串行保守取 12.5s
RATE_LIMIT_WAIT = 16     # 被限流后的冷却时间（秒）


# ============================================================================
# 限速与请求
# ============================================================================

_rate_lock = threading.Lock()
_last_request_at = 0.0


def throttle() -> None:
    """保证任意两次请求之间至少间隔 MIN_INTERVAL 秒。"""
    global _last_request_at
    with _rate_lock:
        now = time.monotonic()
        wait = MIN_INTERVAL - (now - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        _last_request_at = time.monotonic()


class RateLimited(Exception):
    """接口明确返回限流。"""


def fetch_meta(base_url: str, article_url: str) -> dict:
    """调用接口取单篇的 title / author / publish_time。"""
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

            if isinstance(data, dict) and data.get("success") is False:
                err = str(data.get("error") or "未知错误")
                if "Rate limited" in err or "过快" in err or "频繁" in err:
                    raise RateLimited(err)
                raise ValueError(err)

            payload = data
            if isinstance(data, dict):
                for key in ("data", "result", "article"):
                    inner = data.get(key)
                    if isinstance(inner, dict) and "title" in inner:
                        payload = inner
                        break
            if not isinstance(payload, dict):
                raise ValueError(f"返回结构异常: {raw[:200]}")

            title = str(payload.get("title") or "").strip()
            if not title:
                raise ValueError(f"返回中缺少 title: {raw[:200]}")

            author = str(payload.get("author") or "").strip()
            publish_time = payload.get("publish_time")
            try:
                publish_time = int(publish_time) if publish_time else 0
            except (TypeError, ValueError):
                publish_time = 0

            return {
                "url": article_url,
                "title": title,
                "author": author,
                "publish_time": publish_time,
            }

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
    parser = argparse.ArgumentParser(description="回填文章 author / publish_time 到 MongoDB")
    parser.add_argument("--input", type=Path, default=base_dir / "articles.json")
    parser.add_argument("--state", type=Path, default=base_dir / "articles_meta.json")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--interval", type=float, default=MIN_INTERVAL, help="请求最小间隔（秒）")
    parser.add_argument("--limit", type=int, default=0, help="只处理前 N 条，0 表示全部")
    parser.add_argument("--force", action="store_true", help="忽略进度记录全部重跑")
    args = parser.parse_args()

    MIN_INTERVAL = max(0.0, args.interval)

    urls = load_urls(args.input)
    if args.limit > 0:
        urls = urls[: args.limit]

    settings = get_settings()
    client = MongoClient(settings.mongo_uri)
    articles = client[settings.mongo_db]["articles"]

    state: dict[str, dict] = {}
    if args.state.exists() and not args.force:
        state = json.loads(args.state.read_text(encoding="utf-8"))

    pending = [
        url for url in urls
        if not (state.get(url, {}).get("status") in {"ok", "skip"})
    ]

    print(
        f"总链接 {len(urls)} 条，已完成 {len(urls) - len(pending)} 条，"
        f"待处理 {len(pending)} 条，目标库 {settings.mongo_db}.articles"
    )
    if not pending:
        return 0

    ok = skipped = 0
    failed: list[tuple[str, str]] = []
    started = time.time()

    for done, url in enumerate(pending, start=1):
        try:
            meta = fetch_meta(args.base_url, url)
        except Exception as exc:  # noqa: BLE001
            failed.append((url, str(exc)))
            print(f"[{done}/{len(pending)}] FAIL {url}\n      {exc}")
            continue

        doc = articles.find_one({"title": meta["title"]}, {"_id": 1})
        if doc is None:
            skipped += 1
            state[url] = {"status": "skip", "title": meta["title"], "author": meta["author"]}
            print(f"[{done}/{len(pending)}] SKIP {meta['title'][:40]}（库中无此文）")
        else:
            articles.update_one(
                {"_id": doc["_id"]},
                {
                    "$set": {
                        "account": meta["author"],
                        "publish_time": meta["publish_time"],
                        "updated_at": datetime.now(),
                    }
                },
            )
            ok += 1
            state[url] = {
                "status": "ok",
                "title": meta["title"],
                "author": meta["author"],
                "publish_time": meta["publish_time"],
            }
            ts = (
                datetime.fromtimestamp(meta["publish_time"]).strftime("%Y-%m-%d")
                if meta["publish_time"] else "-"
            )
            print(
                f"[{done}/{len(pending)}] OK   {meta['title'][:36]}"
                f" | {meta['author']} | {ts}"
            )

        args.state.write_text(
            json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    elapsed = int(time.time() - started)
    print(
        f"\n完成：回填 {ok} 篇，跳过 {skipped} 篇，失败 {len(failed)} 条，"
        f"耗时 {elapsed // 60} 分 {elapsed % 60} 秒"
    )
    if failed:
        print("\n失败清单：")
        for url, err in failed:
            print(f"  - {url}\n    {err}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
