from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import CurrentUser, DbSession
from app.schemas.common import ErrorResponse
from app.schemas.stats import (
    CategoryStatsOut,
    DailySeriesOut,
    OverviewOut,
    PeriodSeriesOut,
    StreakOut,
)
from app.services import statistics as stats_service

router = APIRouter(prefix="/statistics", tags=["Statistics"])

_errors = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    422: {"model": ErrorResponse, "description": "Validation error"},
}

StartDate = Annotated[
    date | None, Query(description="Inclusive start (YYYY-MM-DD, user-local date)")
]
EndDate = Annotated[
    date | None, Query(description="Inclusive end (YYYY-MM-DD, user-local date)")
]


@router.get("/overview", response_model=OverviewOut, responses=_errors, summary="Totals")
async def overview(
    user: CurrentUser, db: DbSession, start_date: StartDate = None, end_date: EndDate = None
):
    """Totals for the optional date range (all time by default). Streaks are
    always all-time."""
    return await stats_service.overview(db, user, start_date, end_date)


@router.get(
    "/daily", response_model=DailySeriesOut, responses=_errors, summary="Daily activity"
)
async def daily(
    user: CurrentUser, db: DbSession, start_date: StartDate = None, end_date: EndDate = None
):
    """One zero-filled entry per day. Default: the last 30 days. Max 366 days."""
    return await stats_service.daily(db, user, start_date, end_date)


@router.get(
    "/weekly", response_model=PeriodSeriesOut, responses=_errors, summary="Weekly progress"
)
async def weekly(
    user: CurrentUser, db: DbSession, start_date: StartDate = None, end_date: EndDate = None
):
    """ISO weeks (Monday to Sunday). Default: the last 12 weeks."""
    return await stats_service.weekly(db, user, start_date, end_date)


@router.get(
    "/monthly", response_model=PeriodSeriesOut, responses=_errors, summary="Monthly progress"
)
async def monthly(
    user: CurrentUser, db: DbSession, start_date: StartDate = None, end_date: EndDate = None
):
    """Calendar months. Default: the last 12 months."""
    return await stats_service.monthly(db, user, start_date, end_date)


@router.get(
    "/categories", response_model=CategoryStatsOut, responses=_errors,
    summary="Activity by category",
)
async def categories(
    user: CurrentUser, db: DbSession, start_date: StartDate = None, end_date: EndDate = None
):
    """Sessions and speaking time per category, most practised first."""
    return await stats_service.categories(db, user, start_date, end_date)


@router.get("/streaks", response_model=StreakOut, responses=_errors, summary="Streaks")
async def streaks(user: CurrentUser, db: DbSession):
    """Current and longest streak, using day boundaries in the user's timezone."""
    return await stats_service.streaks(db, user)
