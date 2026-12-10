"""Authentication: registration, login, refresh-token rotation, revocation."""
import logging
import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.core.exceptions import AuthenticationError, ConflictError
from app.models import RefreshToken, User, UserPreferences
from app.repositories import users as users_repo
from app.schemas.auth import RegisterRequest, TokenPair
from app.utils.clock import utcnow

logger = logging.getLogger("spin_speak.auth")

# One generic message for every credential failure (no account enumeration).
_INVALID_CREDENTIALS = "Invalid credentials"
_INVALID_REFRESH = "Invalid or expired refresh token"


def _issue_tokens(db: AsyncSession, user: User, family_id: str | None = None) -> TokenPair:
    """Create an access token and persist a new (hashed) refresh token."""
    access, expires_in = security.create_access_token(user.id, user.token_version)
    raw, token_id, token_hash = security.generate_refresh_token()
    db.add(RefreshToken(
        id=token_id,
        user_id=user.id,
        token_hash=token_hash,
        family_id=family_id or uuid.uuid4().hex,
        expires_at=security.refresh_expiry(),
        created_at=utcnow(),
    ))
    return TokenPair(access_token=access, refresh_token=raw, expires_in=expires_in)


async def register(db: AsyncSession, data: RegisterRequest) -> tuple[User, TokenPair]:
    if await users_repo.get_by_email(db, data.email):
        raise ConflictError("An account with this email already exists", code="email_taken")
    if await users_repo.get_by_username(db, data.username):
        raise ConflictError("This username is already taken", code="username_taken")

    user = User(
        id=uuid.uuid4(),
        username=data.username,
        email=data.email,
        hashed_password=await security.hash_password_async(data.password),
        display_name=data.display_name or data.username,
        last_login_at=utcnow(),
    )
    user.preferences = UserPreferences(preferred_categories=[])
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        # Lost a race with a concurrent registration; the unique indexes decide.
        await db.rollback()
        raise ConflictError(
            "An account with this email or username already exists", code="account_exists"
        ) from None
    tokens = _issue_tokens(db, user)
    await db.commit()
    logger.info("user_registered", extra={"ctx": {"user_id": str(user.id)}})
    return user, tokens


async def login(db: AsyncSession, identifier: str, password: str) -> tuple[User, TokenPair]:
    user = await users_repo.get_by_identifier(db, identifier)
    # Always run one Argon2 verification so timing does not reveal whether the
    # account exists.
    password_ok = await security.verify_password_async(
        password, user.hashed_password if user else None
    )
    if user is None or not password_ok or not user.is_active:
        logger.info("login_failed")
        raise AuthenticationError(_INVALID_CREDENTIALS, code="invalid_credentials")

    if security.password_needs_rehash(user.hashed_password):
        user.hashed_password = await security.hash_password_async(password)
    now = utcnow()
    user.last_login_at = now
    await users_repo.delete_expired_tokens(db, user.id, now)
    tokens = _issue_tokens(db, user)
    await db.commit()
    logger.info("login_succeeded", extra={"ctx": {"user_id": str(user.id)}})
    return user, tokens


async def refresh(db: AsyncSession, raw_token: str) -> TokenPair:
    """Rotate a refresh token: the presented token is revoked and replaced.

    Presenting an already-rotated/revoked token means it was copied, so the
    whole token family is revoked and every device in it must log in again.
    """
    error = AuthenticationError(_INVALID_REFRESH, code="invalid_refresh_token")
    token_id = security.parse_refresh_token_id(raw_token)
    if token_id is None:
        raise error

    # Row lock: two concurrent refreshes with the same token are serialized,
    # so exactly one rotates and the other is treated as reuse.
    stored = await users_repo.get_refresh_token_for_update(db, token_id)
    if stored is None or not security.constant_time_equals(
        stored.token_hash, security.hash_refresh_token(raw_token)
    ):
        raise error

    now = utcnow()
    if stored.revoked_at is not None:
        await users_repo.revoke_family(db, stored.family_id, now)
        await db.commit()
        logger.warning(
            "refresh_token_reuse_detected",
            extra={"ctx": {"user_id": str(stored.user_id), "family_id": stored.family_id}},
        )
        raise error
    if stored.expires_at <= now:
        raise error

    user = await db.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise error

    tokens = _issue_tokens(db, user, family_id=stored.family_id)
    stored.revoked_at = now
    stored.replaced_by = security.parse_refresh_token_id(tokens.refresh_token)
    await db.commit()
    return tokens


async def logout(db: AsyncSession, raw_token: str) -> None:
    """Revoke the session (token family) the refresh token belongs to.
    Unknown tokens are ignored so the endpoint reveals nothing."""
    token_id = security.parse_refresh_token_id(raw_token)
    if token_id is None:
        return
    stored = await users_repo.get_refresh_token_for_update(db, token_id)
    if stored is None or not security.constant_time_equals(
        stored.token_hash, security.hash_refresh_token(raw_token)
    ):
        return
    await users_repo.revoke_family(db, stored.family_id, utcnow())
    await db.commit()


async def logout_all(db: AsyncSession, user: User) -> None:
    """Revoke every refresh token and invalidate outstanding access tokens."""
    await users_repo.revoke_all_for_user(db, user.id, utcnow())
    user.token_version += 1
    await db.commit()
    logger.info("logout_all", extra={"ctx": {"user_id": str(user.id)}})


async def change_password(
    db: AsyncSession, user: User, current_password: str, new_password: str
) -> TokenPair:
    if not await security.verify_password_async(current_password, user.hashed_password):
        raise AuthenticationError(
            "Current password is incorrect", code="invalid_credentials"
        )
    user.hashed_password = await security.hash_password_async(new_password)
    # Sign out everywhere, then hand this device a fresh token pair.
    await users_repo.revoke_all_for_user(db, user.id, utcnow())
    user.token_version += 1
    tokens = _issue_tokens(db, user)
    await db.commit()
    logger.info("password_changed", extra={"ctx": {"user_id": str(user.id)}})
    return tokens
