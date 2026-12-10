"""Shared FastAPI dependencies: database session and authentication."""
import uuid
from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthenticationError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User

DbSession = Annotated[AsyncSession, Depends(get_db)]

# auto_error=False so that missing credentials produce our own error envelope.
_bearer = HTTPBearer(auto_error=False, description="JWT access token")
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


async def _authenticate(db: AsyncSession, token: str) -> User:
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(payload["sub"])
    except jwt.ExpiredSignatureError:
        raise AuthenticationError("Access token has expired", code="token_expired") from None
    except (jwt.PyJWTError, ValueError, KeyError):
        raise AuthenticationError("Invalid access token", code="invalid_token") from None

    user = await db.get(User, user_id)
    # token_version mismatch = token issued before a logout-all / password change.
    if user is None or not user.is_active or user.token_version != payload.get("ver"):
        raise AuthenticationError("Invalid access token", code="invalid_token")
    return user


async def get_current_user(db: DbSession, credentials: Credentials) -> User:
    if credentials is None:
        raise AuthenticationError("Authentication required", code="not_authenticated")
    return await _authenticate(db, credentials.credentials)


async def get_optional_user(db: DbSession, credentials: Credentials) -> User | None:
    """Guest-friendly endpoints. No header -> guest. A header that is present
    but invalid is still a 401: silently downgrading to guest would drop the
    user's history without telling them."""
    if credentials is None:
        return None
    return await _authenticate(db, credentials.credentials)


CurrentUser = Annotated[User, Depends(get_current_user)]
OptionalUser = Annotated[User | None, Depends(get_optional_user)]
