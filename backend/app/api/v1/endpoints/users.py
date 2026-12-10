from fastapi import APIRouter, Response, status

from app.api.dependencies import CurrentUser, DbSession
from app.schemas.common import ErrorResponse
from app.schemas.user import (
    DeleteAccountRequest,
    PreferencesOut,
    PreferencesUpdate,
    UserOut,
    UserUpdate,
)
from app.services import users as users_service

router = APIRouter(prefix="/users", tags=["Users"])

_errors = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    422: {"model": ErrorResponse, "description": "Validation error"},
}


@router.get("/me", response_model=UserOut, responses=_errors, summary="Get my profile")
async def get_me(user: CurrentUser):
    return user


@router.patch(
    "/me", response_model=UserOut, summary="Update my profile",
    responses={409: {"model": ErrorResponse, "description": "Username taken"}, **_errors},
)
async def update_me(data: UserUpdate, user: CurrentUser, db: DbSession):
    """Partial update of `username`, `display_name` and `avatar_url`
    (send `null` to clear the avatar)."""
    return await users_service.update_profile(db, user, data)


@router.get(
    "/me/preferences", response_model=PreferencesOut, responses=_errors,
    summary="Get my preferences",
)
async def get_preferences(user: CurrentUser, db: DbSession):
    return await users_service.get_preferences(db, user)


@router.patch(
    "/me/preferences", response_model=PreferencesOut, responses=_errors,
    summary="Update my preferences",
)
async def update_preferences(data: PreferencesUpdate, user: CurrentUser, db: DbSession):
    """Partial update. `default_difficulty: null` means "no preference"."""
    return await users_service.update_preferences(db, user, data)


@router.delete(
    "/me", status_code=status.HTTP_204_NO_CONTENT, responses=_errors,
    summary="Delete my account",
)
async def delete_me(data: DeleteAccountRequest, user: CurrentUser, db: DbSession):
    """Permanently deletes the account and all associated personal data
    (sessions, history, favorites, statistics, achievements, tokens).
    Requires the current password. This cannot be undone."""
    await users_service.delete_account(db, user, data.password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
