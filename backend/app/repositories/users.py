import uuid
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import RefreshToken, User, UserPreferences


async def get_by_email(db: AsyncSession, email: str) -> User | None:
    return (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()


async def get_by_username(db: AsyncSession, username: str) -> User | None:
    return (
        await db.execute(select(User).where(User.username == username))
    ).scalar_one_or_none()


async def get_by_identifier(db: AsyncSession, identifier: str) -> User | None:
    """Look up by email (contains '@') or username. Usernames cannot contain '@'."""
    if "@" in identifier:
        return await get_by_email(db, identifier)
    return await get_by_username(db, identifier)


async def get_preferences(db: AsyncSession, user_id: uuid.UUID) -> UserPreferences:
    prefs = (
        await db.execute(select(UserPreferences).where(UserPreferences.user_id == user_id))
    ).scalar_one_or_none()
    if prefs is None:  # self-heal: every user should have a row
        prefs = UserPreferences(user_id=user_id, preferred_categories=[])
        db.add(prefs)
        await db.flush()
    return prefs


async def get_timezone(db: AsyncSession, user_id: uuid.UUID) -> str:
    tz = (
        await db.execute(
            select(UserPreferences.timezone).where(UserPreferences.user_id == user_id)
        )
    ).scalar_one_or_none()
    return tz or "UTC"


# --- Refresh tokens ---

async def get_refresh_token_for_update(db: AsyncSession, token_id: str) -> RefreshToken | None:
    return (
        await db.execute(
            select(RefreshToken).where(RefreshToken.id == token_id).with_for_update()
        )
    ).scalar_one_or_none()


async def revoke_family(db: AsyncSession, family_id: str, now: datetime) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def revoke_all_for_user(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def delete_expired_tokens(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> None:
    await db.execute(
        delete(RefreshToken).where(
            RefreshToken.user_id == user_id, RefreshToken.expires_at < now
        )
    )


async def delete_user(db: AsyncSession, user_id: uuid.UUID) -> None:
    # Foreign keys are ON DELETE CASCADE: this removes every personal record
    # (preferences, tokens, sessions + events, history, favorites, stats,
    # achievements) in one statement.
    await db.execute(delete(User).where(User.id == user_id))
