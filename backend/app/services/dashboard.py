"""Composite dashboard: one request for everything the home screen needs."""
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.schemas.stats import DashboardOut
from app.schemas.user import UserOut
from app.services import achievements, sessions, statistics


async def get_dashboard(db: AsyncSession, user: User) -> DashboardOut:
    streak = await statistics.streaks(db, user)
    week = await statistics.daily(
        db, user, start=streak.today - timedelta(days=6), end=streak.today
    )
    recent = await sessions.list_sessions(db, user, page=1, page_size=5)
    return DashboardOut(
        user=UserOut.model_validate(user),
        today=await statistics.daily_goal(db, user),
        streak=streak,
        totals=await statistics.overview(db, user),
        last_7_days=week.items,
        active_session=await sessions.get_open_session(db, user),
        recent_sessions=recent.items,
        achievements=await achievements.list_for_user(db, user.id),
    )
