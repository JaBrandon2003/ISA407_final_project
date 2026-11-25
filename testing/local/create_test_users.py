"""Create two local-only test accounts directly in the LOCAL MongoDB (no email code needed).

Only for the local stack (127.0.0.1). Passwords are random and written to
testing/local/test_account.local.txt, which is gitignored. Two users are needed for the
cross-user isolation cases (SES / FIL).

    uv run --package campus-api python testing/local/create_test_users.py
"""

import asyncio
import secrets
from pathlib import Path

from campus_api import repositories as repo
from campus_api.auth import hash_password, normalize_email
from campus_api.config import settings

USERS = ["Local.TesterA01@student.xjtlu.edu.cn", "Local.TesterB02@student.xjtlu.edu.cn"]
OUT = Path(__file__).with_name("test_account.local.txt")


async def main() -> None:
    assert "127.0.0.1" in settings.mongo_uri or "localhost" in settings.mongo_uri, "local MongoDB only"
    lines = []
    for email in map(normalize_email, USERS):
        if await repo.get_user(email) is not None:
            print(f"{email} already exists, skipped (see {OUT.name})")
            return
        pw = secrets.token_urlsafe(10)
        doc = await repo.create_user(email, hash_password(pw), email.split("@")[0])
        lines.append(f"{email}  {pw}  ({'created' if doc else 'failed'})")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(lines)} local test users -> {OUT}")


asyncio.run(main())
