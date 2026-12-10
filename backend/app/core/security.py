"""Password hashing (Argon2id), JWT access tokens and opaque refresh tokens."""
import asyncio
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from argon2.low_level import Type

from app.core.config import get_settings
from app.utils.clock import utcnow

# Argon2id, RFC 9106 "second recommended" profile (64 MiB, t=3, p=4).
_hasher = PasswordHasher(
    time_cost=3, memory_cost=64 * 1024, parallelism=4, hash_len=32, type=Type.ID
)

# Verified against when the account does not exist, so that login takes the
# same time whether or not the identifier is registered.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed: str | None) -> bool:
    try:
        return _hasher.verify(hashed or _DUMMY_HASH, password) and hashed is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(hashed: str) -> bool:
    return _hasher.check_needs_rehash(hashed)


# Argon2 is deliberately expensive (tens of ms of CPU, 64 MiB): run it in a
# worker thread so it never blocks the event loop.
async def hash_password_async(password: str) -> str:
    return await asyncio.to_thread(hash_password, password)


async def verify_password_async(password: str, hashed: str | None) -> bool:
    return await asyncio.to_thread(verify_password, password, hashed)


# --- Access tokens (JWT, short-lived, stateless) -----------------------------

ACCESS_TOKEN_TYPE = "access"


def create_access_token(user_id: uuid.UUID, token_version: int) -> tuple[str, int]:
    """Return (jwt, expires_in_seconds)."""
    settings = get_settings()
    now = utcnow()
    ttl = timedelta(minutes=settings.access_token_expire_minutes)
    payload = {
        "sub": str(user_id),
        "type": ACCESS_TOKEN_TYPE,
        "ver": token_version,
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()),
        "iss": settings.jwt_issuer,
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, int(ttl.total_seconds())


def decode_access_token(token: str) -> dict:
    """Validate signature, expiry, issuer and type. Raises jwt.PyJWTError."""
    settings = get_settings()
    payload = jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],  # pinned: no alg confusion / "none"
        issuer=settings.jwt_issuer,
        options={"require": ["sub", "exp", "iat", "type", "ver"]},
    )
    if payload.get("type") != ACCESS_TOKEN_TYPE:
        raise jwt.InvalidTokenError("Not an access token")
    return payload


# --- Refresh tokens (opaque, rotated, stored only as a digest) ---------------

def generate_refresh_token() -> tuple[str, str, str]:
    """Return (raw_token, token_id, token_hash).

    The raw token is `<token_id>.<secret>`. The secret carries 384 bits of
    entropy, so an unsalted SHA-256 digest is sufficient for storage.
    """
    token_id = uuid.uuid4().hex
    raw = f"{token_id}.{secrets.token_urlsafe(48)}"
    return raw, token_id, hash_refresh_token(raw)


def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def parse_refresh_token_id(raw: str) -> str | None:
    token_id, sep, secret = raw.partition(".")
    if not sep or not secret or len(token_id) != 32:
        return None
    return token_id


def refresh_expiry() -> datetime:
    return utcnow() + timedelta(days=get_settings().refresh_token_expire_days)


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())
