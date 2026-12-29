from __future__ import annotations

import hashlib
import hmac
import secrets
import time

import bcrypt

from app.core.config import settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode())
    except ValueError:
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sign(value: str, expires_at: int) -> str:
    msg = f"{value}:{expires_at}".encode()
    return hmac.new(settings.secret_key.encode(), msg, hashlib.sha256).hexdigest()


def make_signed_params(value: str, ttl: int | None = None) -> dict:
    exp = int(time.time()) + (ttl or settings.signed_url_ttl_seconds)
    return {"exp": exp, "sig": sign(value, exp)}


def check_signature(value: str, exp: int, sig: str) -> bool:
    if exp < int(time.time()):
        return False
    return hmac.compare_digest(sign(value, exp), sig)


def password_problems(password: str) -> list[str]:
    problems = []
    if len(password) < 10:
        problems.append("at least 10 characters")
    if not any(c.isalpha() for c in password):
        problems.append("a letter")
    if not any(c.isdigit() for c in password):
        problems.append("a number")
    if len(password) > 128:
        problems.append("at most 128 characters")
    return problems
