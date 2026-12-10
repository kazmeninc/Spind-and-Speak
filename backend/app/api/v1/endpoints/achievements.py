from fastapi import APIRouter

from app.api.dependencies import CurrentUser, DbSession
from app.schemas.common import ErrorResponse
from app.schemas.stats import AchievementsOut
from app.services import achievements as achievements_service

# Mounted under /statistics so the path is /api/v1/statistics/achievements.
router = APIRouter(prefix="/statistics", tags=["Achievements"])


@router.get(
    "/achievements", response_model=AchievementsOut,
    responses={401: {"model": ErrorResponse, "description": "Not authenticated"}},
    summary="Achievement progress",
)
async def achievements(user: CurrentUser, db: DbSession):
    """Every achievement with the user's current progress and unlock status."""
    return await achievements_service.list_for_user(db, user.id)
