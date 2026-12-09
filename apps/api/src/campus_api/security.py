"""鉴权：JWT Bearer。

- 配置了 `JWT_SECRET`：必须携带有效 Bearer token，payload.sub 为登录用户 ID（学生邮箱）；
- 未配置：保留开发模式（无 Authorization 头时使用开发用户，有头时把 token 当作用户 ID）。
"""

from __future__ import annotations

import hmac

from fastapi import Header, HTTPException

from campus_api import repositories as repo
from campus_api.auth import decode_access_token
from campus_api.config import settings

INTERNAL_USER_ID = "internal-service"


async def current_user(
    authorization: str | None = Header(default=None),
    x_internal_token: str | None = Header(default=None),
) -> str:
    # 内部服务（Agent 的只读知识库工具）用共享令牌调用，不对外暴露
    if (
        settings.internal_token
        and x_internal_token
        and hmac.compare_digest(x_internal_token, settings.internal_token)
    ):
        return await repo.ensure_user(INTERNAL_USER_ID)

    if settings.jwt_secret:
        if not authorization:
            raise HTTPException(status_code=401, detail="请先登录")
        scheme, _, token = authorization.partition(" ")
        token = token.strip()
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(status_code=401, detail="Authorization 需为 Bearer token")

        user_id = decode_access_token(token)
        if not user_id:
            raise HTTPException(status_code=401, detail="登录已过期，请重新登录")
        if await repo.get_user(user_id) is None:
            raise HTTPException(status_code=401, detail="用户不存在，请重新登录")
        return user_id

    external_id = settings.dev_user_id
    if authorization:
        scheme, _, token = authorization.partition(" ")
        token = token.strip()
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(status_code=401, detail="Authorization 需为 Bearer token")
        external_id = token

    return await repo.ensure_user(external_id)
