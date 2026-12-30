"""One team password and a signed cookie. Changing the password logs everyone out."""

import hashlib
import hmac
import time

from fastapi import HTTPException, Request

from . import config

COOKIE = "qc_session"
SESSION_SECONDS = 12 * 60 * 60


def _sign(expires: str) -> str:
    key = hashlib.sha256(b"session:" + config.APP_PASSWORD.encode()).digest()
    return hmac.new(key, expires.encode(), hashlib.sha256).hexdigest()


def password_ok(password: str) -> bool:
    return bool(config.APP_PASSWORD) and hmac.compare_digest(password.encode(), config.APP_PASSWORD.encode())


def new_session() -> str:
    expires = str(int(time.time()) + SESSION_SECONDS)
    return f"{expires}.{_sign(expires)}"


def session_ok(cookie: str) -> bool:
    expires, _, signature = cookie.partition(".")
    if not config.APP_PASSWORD or not hmac.compare_digest(signature.encode(), _sign(expires).encode()):
        return False
    return int(expires) > time.time()


def require_login(request: Request) -> None:
    if not session_ok(request.cookies.get(COOKIE, "")):
        raise HTTPException(401, "Please log in.")
