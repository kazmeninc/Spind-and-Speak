from fastapi import APIRouter, Depends, Response, status

from app.api.dependencies import CurrentUser, DbSession
from app.core.rate_limit import auth_rate_limit
from app.schemas.auth import (
    AuthResponse,
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
)
from app.schemas.common import ErrorResponse
from app.schemas.user import UserOut
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])

_limited = [Depends(auth_rate_limit)]
_errors = {
    401: {"model": ErrorResponse, "description": "Authentication failed"},
    422: {"model": ErrorResponse, "description": "Validation error"},
    429: {"model": ErrorResponse, "description": "Rate limit exceeded"},
}


@router.post(
    "/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED,
    dependencies=_limited,
    responses={409: {"model": ErrorResponse, "description": "Email or username taken"},
               **_errors},
    summary="Create an account",
)
async def register(data: RegisterRequest, db: DbSession):
    """Creates the account with default preferences and signs the user in."""
    user, tokens = await auth_service.register(db, data)
    return AuthResponse(user=UserOut.model_validate(user), tokens=tokens)


@router.post(
    "/login", response_model=AuthResponse, dependencies=_limited, responses=_errors,
    summary="Sign in with email or username",
)
async def login(data: LoginRequest, db: DbSession):
    """Any failure returns the same generic `invalid_credentials` error."""
    user, tokens = await auth_service.login(db, data.identifier, data.password)
    return AuthResponse(user=UserOut.model_validate(user), tokens=tokens)


@router.post(
    "/refresh", response_model=TokenPair, dependencies=_limited, responses=_errors,
    summary="Rotate the refresh token",
)
async def refresh(data: RefreshRequest, db: DbSession):
    """Exchanges a refresh token for a new access + refresh pair. The old
    refresh token stops working immediately; replaying it revokes the whole
    session (reuse detection)."""
    return await auth_service.refresh(db, data.refresh_token)


@router.post(
    "/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Sign out this device",
)
async def logout(data: LogoutRequest, db: DbSession):
    """Revokes the given refresh token. Always 204, even for unknown tokens."""
    await auth_service.logout(db, data.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/logout-all", status_code=status.HTTP_204_NO_CONTENT, responses=_errors,
    summary="Sign out every device",
)
async def logout_all(user: CurrentUser, db: DbSession):
    """Revokes all refresh tokens and invalidates all issued access tokens."""
    await auth_service.logout_all(db, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserOut, responses=_errors, summary="Current user")
async def me(user: CurrentUser):
    return user


@router.post(
    "/change-password", response_model=TokenPair, dependencies=_limited, responses=_errors,
    summary="Change password",
)
async def change_password(data: ChangePasswordRequest, user: CurrentUser, db: DbSession):
    """Signs out every other device and returns a fresh token pair for this one."""
    return await auth_service.change_password(
        db, user, data.current_password, data.new_password
    )
