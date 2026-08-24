import os
import secrets
from datetime import datetime, timedelta, timezone

from .db import execute, query_one

COOKIE_NAME = "civic_admin_session"
SESSION_DAYS = 7


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def verify_password(password: str) -> bool:
    expected = os.environ.get("ADMIN_PASSWORD", "civic-admin")
    return secrets.compare_digest(password, expected)


def create_session() -> str:
    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
    execute(
        "INSERT INTO sessions (token, created_at) VALUES (?, ?)",
        (token, expires.isoformat()),
    )
    return token


def session_valid(token: str | None) -> bool:
    if not token:
        return False
    row = query_one("SELECT created_at FROM sessions WHERE token = ?", (token,))
    if not row:
        return False
    try:
        expiry = datetime.fromisoformat(row["created_at"])
    except ValueError:
        return False
    return datetime.now(timezone.utc) < expiry


def destroy_session(token: str | None) -> None:
    if token:
        execute("DELETE FROM sessions WHERE token = ?", (token,))
