"""Profile, preferences and account deletion."""
import logging

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.core.exceptions import AuthenticationError, ConflictError, UnprocessableError
from app.models import User, UserPreferences
from app.repositories import topics as topics_repo
from app.repositories import users as users_repo
from app.schemas.user import PreferencesUpdate, UserUpdate

logger = logging.getLogger("spin_speak.users")


async def update_profile(db: AsyncSession, user: User, data: UserUpdate) -> User:
    changes = data.model_dump(exclude_unset=True)
    new_username = changes.get("username")
    if new_username and new_username != user.username:
        if await users_repo.get_by_username(db, new_username):
            raise ConflictError("This username is already taken", code="username_taken")
    for field, value in changes.items():
        setattr(user, field, value)
    try:
        await db.commit()
    except IntegrityError:  # lost a race for the username
        await db.rollback()
        raise ConflictError("This username is already taken", code="username_taken") from None
    return user


async def get_preferences(db: AsyncSession, user: User) -> UserPreferences:
    prefs = await users_repo.get_preferences(db, user.id)
    await db.commit()  # persists the row if it had to be self-healed
    return prefs


async def update_preferences(
    db: AsyncSession, user: User, data: PreferencesUpdate
) -> UserPreferences:
    prefs = await users_repo.get_preferences(db, user.id)
    changes = data.model_dump(exclude_unset=True)

    slugs = changes.get("preferred_categories")
    if slugs:
        known = {c.slug for c in await topics_repo.get_categories_by_slugs(db, slugs)}
        unknown = [s for s in slugs if s not in known]
        if unknown:
            raise UnprocessableError(
                "Unknown category: " + ", ".join(unknown),
                code="unknown_category",
                details=[{"field": "preferred_categories", "location": "body",
                          "message": f"Unknown category slug '{s}'",
                          "type": "unknown_category"} for s in unknown],
            )

    for field, value in changes.items():
        setattr(prefs, field, value)
    await db.commit()
    return prefs


async def delete_account(db: AsyncSession, user: User, password: str) -> None:
    """Permanently delete the account and all personal data.

    Requires the password again so a stolen access token alone cannot destroy
    an account. The delete cascades through every user-owned table; shared
    reference data (topics, categories, achievement definitions) is untouched.
    """
    if not await security.verify_password_async(password, user.hashed_password):
        raise AuthenticationError("Password is incorrect", code="invalid_credentials")
    user_id = user.id
    await users_repo.delete_user(db, user_id)
    await db.commit()
    logger.info("account_deleted", extra={"ctx": {"user_id": str(user_id)}})
