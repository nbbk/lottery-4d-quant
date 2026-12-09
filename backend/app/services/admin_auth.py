import hashlib
import hmac
import secrets
import time
from urllib.parse import urlsplit

from fastapi import Request, Response

from app.core.config import settings

COOKIE = "lottery4d_admin"
SESSION_SECONDS = 8 * 3600


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=1 << 14, r=8, p=1)
    return f"{salt.hex()}:{digest.hex()}"


def password_matches(password: str, stored: str) -> bool:
    salt, digest = stored.split(":")
    result = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=1 << 14, r=8, p=1)
    return hmac.compare_digest(result.hex(), digest)


def _signature(account: dict, prefix: str) -> str:
    material = f"{account['username']}:{account['password_hash']}:{prefix}"
    return hmac.new(settings.admin_api_key.encode(), material.encode(), hashlib.sha256).hexdigest()


def same_origin(request: Request) -> bool:
    origin = urlsplit(request.headers.get("origin", ""))
    return origin.scheme in {"http", "https"} and origin.netloc == request.headers.get("host")


def issue_session(request: Request, response: Response, account: dict) -> None:
    prefix = f"{int(time.time()) + SESSION_SECONDS}.{secrets.token_urlsafe(18)}"
    response.set_cookie(
        COOKIE, f"{prefix}.{_signature(account, prefix)}", max_age=SESSION_SECONDS,
        httponly=True, secure=request.headers.get("origin", "").startswith("https://"), samesite="strict",
    )


def valid_session(request: Request, account: dict) -> bool:
    if not account or not settings.admin_api_key:
        return False
    token = request.cookies.get(COOKIE, "")
    prefix, _, signature = token.rpartition(".")
    expires, _, nonce = prefix.partition(".")
    return bool(
        nonce and expires.isascii() and expires.isdecimal() and len(expires) <= 12
        and int(expires) >= int(time.time())
        and hmac.compare_digest(signature.encode(), _signature(account, prefix).encode())
    )
