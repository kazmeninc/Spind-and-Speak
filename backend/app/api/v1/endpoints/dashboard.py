from fastapi import APIRouter

from app.api.dependencies import CurrentUser, DbSession
from app.schemas.common import ErrorResponse
from app.schemas.stats import DashboardOut
from app.services import dashboard as dashboard_service

router = APIRouter(tags=["Dashboard"])


@router.get(
    "/dashboard", response_model=DashboardOut,
    responses={401: {"model": ErrorResponse, "description": "Not authenticated"}},
    summary="Home-screen summary",
)
async def dashboard(user: CurrentUser, db: DbSession):
    """Profile, today's goal, streak, totals, the last 7 days, an unfinished
    session to resume (if any), recent sessions and achievements."""
    return await dashboard_service.get_dashboard(db, user)
