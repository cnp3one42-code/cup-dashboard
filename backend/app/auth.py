# -*- coding: utf-8 -*-
"""Viewer/admin session auth (PRD §8). Gated by AUTH_ENABLED.

When AUTH_ENABLED is false (default dev mode) the auth dependency is a no-op,
preserving the current open behaviour. Sessions are HMAC-signed, httpOnly
cookies scoped to the app base path; passwords come from env, never shipped.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from fastapi import HTTPException, Request

from .config import settings

COOKIE_NAME = "cup_session"
SESSION_TTL = 8 * 3600  # 8 hours
ROLES = ("admin", "viewer")


_generated_secret: str | None = None


def _secret() -> str:
    if settings.secret_key:
        return settings.secret_key
    global _generated_secret
    if _generated_secret is None:
        # Stable per boot; sessions are invalidated on restart, which is fine for
        # a dev fallback when SECRET_KEY isn't configured.
        import secrets

        _generated_secret = secrets.token_hex(32)
    return _generated_secret


def _sign(data: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), data, hashlib.sha256).hexdigest()


def create_session(username: str, role: str) -> str:
    payload = base64.urlsafe_b64encode(
        json.dumps({"u": username, "r": role, "e": int(time.time()) + SESSION_TTL}).encode()
    ).decode()
    return f"{payload}.{_sign(payload.encode(), _secret())}"


def read_session(token: str | None) -> dict | None:
    if not token:
        return None
    try:
        payload, signature = token.rsplit(".", 1)
        if not hmac.compare_digest(_sign(payload.encode(), _secret()), signature):
            return None
        data = json.loads(base64.urlsafe_b64decode(payload))
        if data.get("e", 0) < time.time():
            return None
        return data
    except (ValueError, KeyError, json.JSONDecodeError, TypeError):
        return None


def password_for(role: str) -> str:
    return settings.admin_password if role == "admin" else settings.viewer_password


def authenticate(username: str, password: str) -> dict | None:
    """Validate credentials. A role must have a configured password to log in."""
    if username not in ROLES:
        return None
    expected = password_for(username)
    if not expected:
        return None
    if hmac.compare_digest(str(password), expected):
        return {"username": username, "role": username}
    return None


def cookie_path() -> str:
    return settings.base_path or "/"


def attach_session(response, user: dict) -> None:
    response.set_cookie(
        COOKIE_NAME,
        create_session(user["username"], user["role"]),
        httponly=True,
        samesite="lax",
        max_age=SESSION_TTL,
        path=cookie_path(),
    )


def detach_session(response) -> None:
    response.delete_cookie(COOKIE_NAME, path=cookie_path())


def current_user(request: Request) -> dict | None:
    session = read_session(request.cookies.get(COOKIE_NAME))
    if session is None:
        return None
    return {"username": session.get("u"), "role": session.get("r")}


def require_auth(request: Request) -> dict | None:
    """FastAPI dependency for protected data endpoints."""
    if not settings.auth_enabled:
        return None
    user = current_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="กรุณาเข้าสู่ระบบ")
    return user


def require_admin(request: Request) -> dict | None:
    """FastAPI dependency for /api/admin/* routes."""
    if not settings.auth_enabled:
        return None
    user = current_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="กรุณาเข้าสู่ระบบ")
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="ไม่มีสิทธิ์ผู้ดูแลระบบ")
    return user