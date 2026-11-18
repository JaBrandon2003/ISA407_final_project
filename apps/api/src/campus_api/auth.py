"""注册/登录支撑：西浦学生邮箱校验、密码哈希、JWT 签发与解析。"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta

import jwt

from campus_api.config import settings

# 格式：Firstname.Lastname + 任意长度数字后缀，如 Letian.Lyu26@student.xjtlu.edu.cn
STUDENT_EMAIL_RE = re.compile(r"^[a-z]+\.[a-z]+\d+@student\.xjtlu\.edu\.cn$", re.IGNORECASE)

PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 64
MAX_CODE_ATTEMPTS = 5
_PBKDF2_ROUNDS = 120_000
_HASH_PREFIX = "pbkdf2_sha256"


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def is_student_email(email: str) -> bool:
    return bool(STUDENT_EMAIL_RE.fullmatch(email))


def display_name(email: str) -> str:
    """由邮箱前缀推导显示名：Letian.Lyu26 → Letian Lyu。"""
    local = email.split("@", 1)[0]
    parts = [part for part in local.split(".") if part]
    if not parts:
        return email
    last = re.sub(r"\d+$", "", parts[-1])
    return " ".join([*parts[:-1], last] if last else parts[:-1])


def generate_code(length: int = 6) -> str:
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


def hash_code(email: str, code: str) -> str:
    """验证码只存 HMAC，避免明文落库。"""
    key = settings.jwt_secret.encode("utf-8")
    return hmac.new(key, f"{email}:{code}".encode("utf-8"), hashlib.sha256).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), _PBKDF2_ROUNDS
    ).hex()
    return f"{_HASH_PREFIX}${_PBKDF2_ROUNDS}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, rounds, salt, digest = stored.split("$")
        if algorithm != _HASH_PREFIX:
            return False
        computed = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), int(rounds)
        ).hex()
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(computed, digest)


def create_access_token(user_id: str) -> str:
    if not settings.jwt_secret:
        raise RuntimeError("JWT_SECRET 未配置，无法签发登录令牌")
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> str | None:
    """解析 Bearer token，返回用户 ID；签名错误或过期返回 None。"""
    if not settings.jwt_secret or not token:
        return None
    try:
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
    except Exception:  # noqa: BLE001 - 过期/签名错误统一视为未登录
        return None
    user_id = str(payload.get("sub") or "").strip()
    return user_id or None
