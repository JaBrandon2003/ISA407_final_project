"""Mongo 访问层：users / sessions / messages / files。

路由层不写查询，统一走这里；所有查询强制带 user_id / session_id 过滤。
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

from campus_api.db import get_db

CHECKPOINT_COLLECTIONS = ("checkpoints", "checkpoint_writes", "checkpoint_blobs")


# ---------- 通用工具 ----------


def utcnow() -> datetime:
    return datetime.now(UTC)


def to_oid(value: str) -> ObjectId | None:
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        return None


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def session_view(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "title": doc.get("title") or "新会话",
        "status": doc.get("status") or "active",
        "message_count": int(doc.get("message_count") or 0),
        "last_message_at": iso(doc.get("last_message_at")),
        "created_at": iso(doc.get("created_at")),
        "updated_at": iso(doc.get("updated_at")),
    }


def message_view(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "session_id": str(doc.get("session_id")),
        "role": doc.get("role", "assistant"),
        "content": doc.get("content") or "",
        "status": doc.get("status") or "done",
        "seq": int(doc.get("seq") or 0),
        "attachments": doc.get("attachments") or [],
        "citations": doc.get("citations") or [],
        "tool_trace": doc.get("tool_trace") or [],
        "token_usage": doc.get("token_usage") or {},
        "created_at": iso(doc.get("created_at")),
    }


def file_view(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "name": doc.get("name") or "",
        "size": int(doc.get("size") or 0),
        "mime": doc.get("mime") or "",
        "kind": doc.get("kind") or "image",
        "status": doc.get("status") or "uploaded",
        "url": f"/api/v1/files/{doc['_id']}/content",
        "created_at": iso(doc.get("created_at")),
    }


# ---------- 索引 ----------


async def ensure_indexes() -> None:
    db = get_db()
    try:
        # 旧版本在 email 上建过唯一索引，未填 email 的用户会互相冲突
        await db.users.drop_index("uniq_email")
    except Exception:  # noqa: BLE001, S110 - 索引不存在时忽略
        pass

    indexes = {
        "sessions": [
            ([("user_id", ASCENDING), ("updated_at", DESCENDING)], {"name": "user_updated"}),
        ],
        "messages": [
            (
                [("session_id", ASCENDING), ("seq", ASCENDING)],
                {"unique": True, "name": "session_seq"},
            ),
        ],
        "files": [
            (
                [("session_id", ASCENDING), ("created_at", DESCENDING)],
                {"name": "session_created"},
            ),
            (
                [("user_id", ASCENDING), ("sha256", ASCENDING)],
                {"unique": True, "name": "user_sha"},
            ),
        ],
        "users": [
            ([("external_id", ASCENDING)], {"unique": True, "name": "uniq_external_id"}),
        ],
        "email_codes": [
            ([("expires_at", ASCENDING)], {"expireAfterSeconds": 0, "name": "ttl_expires"}),
        ],
    }
    for collection, specs in indexes.items():
        for keys, options in specs:
            await db[collection].create_index(keys, **options)


# ---------- users ----------


async def ensure_user(external_id: str) -> str:
    await get_db().users.update_one(
        {"_id": external_id},
        {
            "$setOnInsert": {
                "external_id": external_id,
                "name": "",
                "created_at": utcnow(),
            }
        },
        upsert=True,
    )
    return external_id


async def create_user(email: str, password_hash: str, name: str) -> dict | None:
    """创建注册用户；邮箱已存在时返回 None。"""
    doc = {
        "_id": email,
        "external_id": email,
        "email": email,
        "name": name,
        "password_hash": password_hash,
        "created_at": utcnow(),
    }
    try:
        await get_db().users.insert_one(dict(doc))
    except DuplicateKeyError:
        return None
    return doc


async def get_user(external_id: str) -> dict | None:
    return await get_db().users.find_one({"_id": external_id})


# ---------- email_codes ----------


async def get_email_code(email: str) -> dict | None:
    return await get_db().email_codes.find_one({"_id": email})


async def save_email_code(
    email: str,
    code_hash: str,
    *,
    expires_at: datetime,
    sent_at: datetime,
    window_start: datetime,
    sent_count: int,
) -> None:
    await get_db().email_codes.replace_one(
        {"_id": email},
        {
            "_id": email,
            "code_hash": code_hash,
            "expires_at": expires_at,
            "sent_at": sent_at,
            "window_start": window_start,
            "sent_count": sent_count,
            "attempts": 0,
        },
        upsert=True,
    )


async def increment_email_code_attempts(email: str) -> int:
    doc = await get_db().email_codes.find_one_and_update(
        {"_id": email},
        {"$inc": {"attempts": 1}},
        return_document=ReturnDocument.AFTER,
    )
    return int((doc or {}).get("attempts") or 0)


async def delete_email_code(email: str) -> None:
    await get_db().email_codes.delete_one({"_id": email})


# ---------- sessions ----------


async def create_session(user_id: str, title: str | None) -> dict:
    now = utcnow()
    doc = {
        "user_id": user_id,
        "title": (title or "").strip(),
        "status": "active",
        "message_count": 0,
        "seq": 0,
        "last_message_at": None,
        "context_dirty": False,
        "created_at": now,
        "updated_at": now,
        "deleted_at": None,
    }
    result = await get_db().sessions.insert_one(doc)
    doc["_id"] = result.inserted_id
    return doc


async def list_sessions(
    user_id: str, cursor: str | None, limit: int, q: str | None
) -> tuple[list[dict], str | None]:
    query: dict[str, Any] = {"user_id": user_id, "deleted_at": None}
    if q:
        query["title"] = {"$regex": re.escape(q), "$options": "i"}
    if cursor:
        ts_text, _, oid_text = cursor.partition("|")
        oid = to_oid(oid_text)
        if oid is None:
            raise ValueError("cursor 非法")
        try:
            ts = datetime.fromisoformat(ts_text)
        except ValueError as exc:
            raise ValueError("cursor 非法") from exc
        query["$or"] = [
            {"updated_at": {"$lt": ts}},
            {"updated_at": ts, "_id": {"$lt": oid}},
        ]

    docs = (
        await get_db()
        .sessions.find(query)
        .sort([("updated_at", DESCENDING), ("_id", DESCENDING)])
        .limit(limit + 1)
        .to_list(limit + 1)
    )
    next_cursor = None
    if len(docs) > limit:
        docs = docs[:limit]
        last = docs[-1]
        next_cursor = f"{iso(last['updated_at'])}|{last['_id']}"
    return docs, next_cursor


async def get_session(session_id: str, user_id: str) -> dict | None:
    oid = to_oid(session_id)
    if oid is None:
        return None
    return await get_db().sessions.find_one(
        {"_id": oid, "user_id": user_id, "deleted_at": None}
    )


async def update_session(session_id: str, user_id: str, update: dict) -> dict | None:
    oid = to_oid(session_id)
    if oid is None:
        return None
    return await get_db().sessions.find_one_and_update(
        {"_id": oid, "user_id": user_id, "deleted_at": None},
        update,
        return_document=ReturnDocument.AFTER,
    )


async def delete_session(session_id: str, user_id: str) -> list[dict] | None:
    """硬删除会话并级联清理消息、文件、checkpoint，返回被删文件（供调用方删 S3）。"""
    oid = to_oid(session_id)
    if oid is None:
        return None
    db = get_db()
    doc = await db.sessions.find_one_and_delete({"_id": oid, "user_id": user_id})
    if doc is None:
        return None

    await db.messages.delete_many({"session_id": oid})
    files = await db.files.find({"session_id": oid}).to_list(1000)
    await db.files.delete_many({"session_id": oid})

    prefix = re.compile(f"^{session_id}")
    for name in CHECKPOINT_COLLECTIONS:
        await db[name].delete_many({"thread_id": prefix})
    return files


async def clone_session(session: dict, user_id: str) -> dict:
    """复制会话与全部消息（fork）。"""
    db = get_db()
    now = utcnow()
    new_doc = {
        "user_id": user_id,
        "title": f"{session.get('title') or '新会话'}（副本）"[:50],
        "status": "active",
        "message_count": 0,
        "seq": 0,
        "last_message_at": None,
        "context_dirty": False,
        "created_at": now,
        "updated_at": now,
        "deleted_at": None,
    }
    result = await db.sessions.insert_one(new_doc)
    new_doc["_id"] = result.inserted_id

    messages = (
        await db.messages.find({"session_id": session["_id"], "deleted_at": None})
        .sort([("seq", ASCENDING)])
        .to_list(1000)
    )
    if messages:
        copies = []
        for message in messages:
            copies.append(
                {
                    "session_id": result.inserted_id,
                    "user_id": user_id,
                    "role": message.get("role"),
                    "content": message.get("content") or "",
                    "content_format": message.get("content_format") or "md",
                    "attachments": message.get("attachments") or [],
                    "citations": message.get("citations") or [],
                    "tool_trace": message.get("tool_trace") or [],
                    "token_usage": message.get("token_usage") or {},
                    "status": message.get("status") or "done",
                    "seq": message.get("seq"),
                    "created_at": now,
                    "deleted_at": None,
                }
            )
        await db.messages.insert_many(copies)
    return await db.sessions.find_one({"_id": result.inserted_id})


async def touch_session(session_id: str, **fields: Any) -> None:
    oid = to_oid(session_id)
    if oid is None:
        return
    await get_db().sessions.update_one(
        {"_id": oid},
        {"$set": {"updated_at": utcnow(), **fields}},
    )


# ---------- messages ----------


async def next_seq(session_id: str) -> int:
    oid = to_oid(session_id)
    if oid is None:
        raise ValueError("session_id 非法")
    doc = await get_db().sessions.find_one_and_update(
        {"_id": oid},
        {"$inc": {"seq": 1}},
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        raise ValueError("会话不存在")
    return int(doc.get("seq") or 0)


async def add_message(
    session_id: str,
    user_id: str,
    role: str,
    content: str,
    *,
    status: str = "done",
    attachments: list[Any] | None = None,
) -> dict:
    doc = {
        "session_id": to_oid(session_id),
        "user_id": user_id,
        "role": role,
        "content": content,
        "content_format": "md",
        "attachments": attachments or [],
        "citations": [],
        "tool_trace": [],
        "token_usage": {},
        "status": status,
        "seq": await next_seq(session_id),
        "created_at": utcnow(),
        "deleted_at": None,
    }
    result = await get_db().messages.insert_one(doc)
    doc["_id"] = result.inserted_id
    return doc


async def list_messages(
    session_id: str, cursor: str | None, limit: int
) -> tuple[list[dict], str | None]:
    oid = to_oid(session_id)
    if oid is None:
        return [], None
    query: dict[str, Any] = {"session_id": oid, "deleted_at": None}
    if cursor:
        try:
            query["seq"] = {"$lt": int(cursor)}
        except ValueError as exc:
            raise ValueError("cursor 非法") from exc

    docs = (
        await get_db()
        .messages.find(query)
        .sort([("seq", DESCENDING)])
        .limit(limit + 1)
        .to_list(limit + 1)
    )
    next_cursor = None
    if len(docs) > limit:
        docs = docs[:limit]
        next_cursor = str(docs[-1]["seq"])
    docs.reverse()
    return docs, next_cursor


async def recent_messages(session_id: str, limit: int = 20) -> list[dict]:
    oid = to_oid(session_id)
    if oid is None:
        return []
    docs = (
        await get_db()
        .messages.find({"session_id": oid, "deleted_at": None})
        .sort([("seq", DESCENDING)])
        .limit(limit)
        .to_list(limit)
    )
    docs.reverse()
    return docs


async def all_messages(session_id: str) -> list[dict]:
    oid = to_oid(session_id)
    if oid is None:
        return []
    return (
        await get_db()
        .messages.find({"session_id": oid, "deleted_at": None})
        .sort([("seq", ASCENDING)])
        .to_list(5000)
    )


async def get_message(message_id: str, user_id: str) -> dict | None:
    oid = to_oid(message_id)
    if oid is None:
        return None
    return await get_db().messages.find_one(
        {"_id": oid, "user_id": user_id, "deleted_at": None}
    )


async def update_message(message_id: str, update: dict) -> dict | None:
    oid = to_oid(message_id)
    if oid is None:
        return None
    return await get_db().messages.find_one_and_update(
        {"_id": oid, "deleted_at": None},
        update,
        return_document=ReturnDocument.AFTER,
    )


async def soft_delete_message(message_id: str, user_id: str) -> dict | None:
    oid = to_oid(message_id)
    if oid is None:
        return None
    doc = await get_db().messages.find_one_and_update(
        {"_id": oid, "user_id": user_id, "deleted_at": None},
        {"$set": {"deleted_at": utcnow(), "status": "deleted"}},
        return_document=ReturnDocument.AFTER,
    )
    if doc is not None:
        await touch_session(str(doc["session_id"]), context_dirty=True)
    return doc


async def previous_user_message(message: dict) -> dict | None:
    return await get_db().messages.find_one(
        {
            "session_id": message["session_id"],
            "deleted_at": None,
            "role": "user",
            "seq": {"$lt": message["seq"]},
        },
        sort=[("seq", DESCENDING)],
    )


# ---------- files ----------


async def add_file(doc: dict) -> dict:
    doc.setdefault("created_at", utcnow())
    result = await get_db().files.insert_one(doc)
    doc["_id"] = result.inserted_id
    return doc


async def get_file_by_sha(user_id: str, sha256: str) -> dict | None:
    return await get_db().files.find_one({"user_id": user_id, "sha256": sha256})


async def get_file(file_id: str, user_id: str) -> dict | None:
    oid = to_oid(file_id)
    if oid is None:
        return None
    return await get_db().files.find_one({"_id": oid, "user_id": user_id})


async def delete_file(file_id: str, user_id: str) -> dict | None:
    oid = to_oid(file_id)
    if oid is None:
        return None
    return await get_db().files.find_one_and_delete({"_id": oid, "user_id": user_id})


async def session_upload_bytes(session_id: str) -> int:
    oid = to_oid(session_id)
    if oid is None:
        return 0
    pipeline = [{"$match": {"session_id": oid}}, {"$group": {"_id": None, "total": {"$sum": "$size"}}}]
    cursor = await get_db().files.aggregate(pipeline)
    rows = await cursor.to_list(1)
    return int(rows[0]["total"]) if rows else 0


async def latest_publish_date() -> str:
    doc = await get_db().articles.find_one(
        {"publish_time": {"$gt": 0}}, sort=[("publish_time", DESCENDING)]
    )
    if not doc:
        return ""
    return datetime.fromtimestamp(int(doc["publish_time"]), UTC).strftime("%Y-%m-%d")
