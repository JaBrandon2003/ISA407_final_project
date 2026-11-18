"""注册 / 登录 / 当前用户 API（注册需邮箱验证码）。"""

from __future__ import annotations

import asyncio
import hmac
import logging
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from campus_api import repositories as repo
from campus_api.auth import (
    MAX_CODE_ATTEMPTS,
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    create_access_token,
    display_name,
    generate_code,
    hash_code,
    hash_password,
    is_student_email,
    normalize_email,
    verify_password,
)
from campus_api.config import settings
from campus_api.mailer import send_verification_email
from campus_api.security import current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

EMAIL_HINT = "请使用西交利物浦学生邮箱，格式如 Letian.Lyu26@student.xjtlu.edu.cn"
CODE_HINT = "请先获取邮箱验证码"


class SendCodeIn(BaseModel):
    email: str = Field(min_length=5, max_length=120)


class RegisterIn(BaseModel):
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH)
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class LoginIn(BaseModel):
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)


class UserOut(BaseModel):
    id: str
    email: str
    name: str


class AuthOut(BaseModel):
    token: str
    user: UserOut


class SendCodeOut(BaseModel):
    ok: bool = True
    expires_in: int
    cooldown: int


def _user_out(doc: dict) -> UserOut:
    return UserOut(
        id=str(doc["_id"]),
        email=doc.get("email") or str(doc["_id"]),
        name=doc.get("name") or "",
    )


def _aware(value: datetime | None) -> datetime | None:
    """Mongo 取出的 datetime 默认是 naive UTC，统一补上时区。"""
    if not isinstance(value, datetime):
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


@router.post("/send-code", response_model=SendCodeOut, status_code=202)
async def send_code(payload: SendCodeIn) -> SendCodeOut:
    email = normalize_email(payload.email)
    if not is_student_email(email):
        raise HTTPException(status_code=400, detail=EMAIL_HINT)
    if await repo.get_user(email) is not None:
        raise HTTPException(status_code=409, detail="该邮箱已注册，请直接登录")

    now = datetime.now(UTC)
    cooldown = settings.verification_code_cooldown_seconds
    ttl = settings.verification_code_ttl_minutes

    window_start = now
    sent_count = 1
    record = await repo.get_email_code(email)
    if record is not None:
        sent_at = _aware(record.get("sent_at"))
        if sent_at is not None:
            elapsed = (now - sent_at).total_seconds()
            if elapsed < cooldown:
                wait = int(cooldown - elapsed) + 1
                raise HTTPException(
                    status_code=429,
                    detail=f"发送过于频繁，请 {wait} 秒后再试",
                    headers={"Retry-After": str(wait)},
                )

        started = _aware(record.get("window_start"))
        if started is not None and (now - started).total_seconds() < 3600:
            window_start = started
            sent_count = int(record.get("sent_count") or 0) + 1
            if sent_count > settings.verification_code_hourly_limit:
                raise HTTPException(
                    status_code=429, detail="该邮箱获取验证码次数过多，请稍后再试"
                )

    code = generate_code()
    try:
        await asyncio.to_thread(send_verification_email, email, code, ttl)
    except Exception as exc:  # noqa: BLE001 - SMTP 失败统一转为 502
        logger.exception("发送验证码邮件失败: %s", email)
        raise HTTPException(status_code=502, detail="验证码发送失败，请稍后重试") from exc

    await repo.save_email_code(
        email,
        hash_code(email, code),
        expires_at=now + timedelta(minutes=ttl),
        sent_at=now,
        window_start=window_start,
        sent_count=sent_count,
    )
    return SendCodeOut(expires_in=ttl * 60, cooldown=cooldown)


@router.post("/register", response_model=AuthOut, status_code=201)
async def register(payload: RegisterIn) -> AuthOut:
    email = normalize_email(payload.email)
    if not is_student_email(email):
        raise HTTPException(status_code=400, detail=EMAIL_HINT)
    if await repo.get_user(email) is not None:
        raise HTTPException(status_code=409, detail="该邮箱已注册，请直接登录")

    record = await repo.get_email_code(email)
    if record is None or not record.get("code_hash"):
        raise HTTPException(status_code=400, detail=CODE_HINT)

    now = datetime.now(UTC)
    expires_at = _aware(record.get("expires_at"))
    if expires_at is not None and expires_at <= now:
        await repo.delete_email_code(email)
        raise HTTPException(status_code=400, detail="验证码已过期，请重新获取")

    expected = str(record["code_hash"])
    if not hmac.compare_digest(hash_code(email, payload.code), expected):
        attempts = await repo.increment_email_code_attempts(email)
        if attempts >= MAX_CODE_ATTEMPTS:
            await repo.delete_email_code(email)
            raise HTTPException(status_code=429, detail="验证码错误次数过多，请重新获取")
        raise HTTPException(status_code=400, detail="验证码不正确")

    doc = await repo.create_user(email, hash_password(payload.password), display_name(email))
    if doc is None:
        raise HTTPException(status_code=409, detail="该邮箱已注册，请直接登录")

    await repo.delete_email_code(email)
    return AuthOut(token=create_access_token(email), user=_user_out(doc))


@router.post("/login", response_model=AuthOut)
async def login(payload: LoginIn) -> AuthOut:
    email = normalize_email(payload.email)
    doc = await repo.get_user(email)
    if doc is None or not verify_password(payload.password, doc.get("password_hash") or ""):
        raise HTTPException(status_code=401, detail="邮箱或密码错误")

    return AuthOut(token=create_access_token(email), user=_user_out(doc))


@router.get("/me", response_model=UserOut)
async def me(user_id: str = Depends(current_user)) -> UserOut:
    doc = await repo.get_user(user_id)
    if doc is None:
        raise HTTPException(status_code=401, detail="用户不存在，请重新登录")
    return _user_out(doc)
