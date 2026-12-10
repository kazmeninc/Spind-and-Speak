"""Statistics derived from real session data.

Definitions (kept deliberately simple so every number is explainable):
  * A session belongs to one calendar day: its `local_date`, the date in the
    user's timezone at the moment the session was created.
  * Speaking time counts COMPLETED sessions only, using the server-measured
    active duration (pauses excluded, capped at the selected duration).
  * A day is "active" when it has at least one completed session.
  * Streaks are runs of consecutive active days.

Nothing here scores or judges speaking quality.
"""
import uuid
from datetime import date, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import UnprocessableError
from app.models import SpeakingSession, User, UserDailyStats
from app.repositories import stats as repo
from app.repositories import users as users_repo
from app.schemas.stats import (
    CategoryStat,
    CategoryStatsOut,
    DailyGoalOut,
    DailySeriesOut,
    DailyStat,
    DateRange,
    OverviewOut,
    PeriodSeriesOut,
    PeriodStat,
    StreakOut,
)
from app.utils.clock import local_date, utcnow
from app.utils.streaks import current_streak, longest_streak

MAX_DAILY_SPAN_DAYS = 366
MAX_PERIOD_SPAN_DAYS = 366 * 5
ONE_DAY = timedelta(days=1)


def _validate_range(
    start: date | None, end: date | None, *, max_days: int | None = None
) -> None:
    if start and end and start > end:
        raise UnprocessableError(
            "start_date must be on or before end_date", code="invalid_date_range"
        )
    if max_days and start and end and (end - start).days + 1 > max_days:
        raise UnprocessableError(
            f"Date range may span at most {max_days} days", code="date_range_too_large"
        )


async def _context(db: AsyncSession, user: User) -> tuple[str, date, int]:
    """(timezone, today in that timezone, daily goal)."""
    prefs = await users_repo.get_preferences(db, user.id)
    return prefs.timezone, local_date(utcnow(), prefs.timezone), prefs.daily_practice_goal


async def streaks(db: AsyncSession, user: User) -> StreakOut:
    tz, today, _ = await _context(db, user)
    dates = await repo.active_dates(db, user.id)
    return StreakOut(
        current_streak=current_streak(dates, today),
        longest_streak=longest_streak(dates),
        last_active_date=dates[-1] if dates else None,
        practiced_today=today in set(dates),
        today=today,
        timezone=tz,
    )


async def daily_goal(db: AsyncSession, user: User) -> DailyGoalOut:
    _, today, goal = await _context(db, user)
    row = (await repo.daily_rows(db, user.id, today, today)).get(today)
    completed = row.completed_sessions if row else 0
    return DailyGoalOut(
        date=today, goal=goal, completed=completed, remaining=max(0, goal - completed),
        progress_percent=min(100, int(completed * 100 / goal)), goal_met=completed >= goal,
    )


def _category_stats(rows) -> list[CategoryStat]:
    total = sum(r.total_sessions for r in rows) or 1
    return [
        CategoryStat(
            category_id=r.category_id, category_name=r.category_name,
            total_sessions=r.total_sessions, completed_sessions=r.completed_sessions,
            total_speaking_seconds=int(r.total_speaking_seconds),
            share_of_sessions=round(r.total_sessions / total, 4),
        )
        for r in rows
    ]


async def overview(
    db: AsyncSession, user: User, start: date | None = None, end: date | None = None
) -> OverviewOut:
    _validate_range(start, end)
    _, today, _ = await _context(db, user)
    t = await repo.totals(db, user.id, start, end)
    categories = _category_stats(await repo.by_category(db, user.id, start, end))
    dates = await repo.active_dates(db, user.id)
    completed = t.completed_sessions
    seconds = int(t.total_speaking_seconds)
    return OverviewOut(
        range=DateRange(start=start, end=end),
        total_sessions=t.total_sessions,
        completed_sessions=completed,
        abandoned_sessions=t.abandoned_sessions,
        completion_rate=round(completed / t.total_sessions, 4) if t.total_sessions else 0.0,
        total_speaking_seconds=seconds,
        average_session_seconds=round(seconds / completed) if completed else 0,
        topics_explored=t.topics_attempted,
        active_days=t.active_days,
        favorite_categories=categories[:3],
        current_streak=current_streak(dates, today),
        longest_streak=longest_streak(dates),
    )


async def daily(
    db: AsyncSession, user: User, start: date | None = None, end: date | None = None
) -> DailySeriesOut:
    """One entry per calendar day (zero-filled), default: the last 30 days."""
    tz, today, goal = await _context(db, user)
    end = end or today
    start = start or end - timedelta(days=29)
    _validate_range(start, end, max_days=MAX_DAILY_SPAN_DAYS)
    rows = await repo.daily_rows(db, user.id, start, end)
    items = []
    day = start
    while day <= end:
        r = rows.get(day)
        completed = r.completed_sessions if r else 0
        items.append(DailyStat(
            date=day,
            total_sessions=r.total_sessions if r else 0,
            completed_sessions=completed,
            total_speaking_seconds=r.total_speaking_seconds if r else 0,
            topics_attempted=r.topics_attempted if r else 0,
            goal=goal,
            goal_met=completed >= goal,
        ))
        day += ONE_DAY
    return DailySeriesOut(range=DateRange(start=start, end=end), timezone=tz, items=items)


def _week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())  # Monday


def _month_start(day: date) -> date:
    return day.replace(day=1)


def _next_month(day: date) -> date:
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1)


async def _periods(
    db: AsyncSession, user: User, period: str, start: date | None, end: date | None,
    default_periods: int,
) -> PeriodSeriesOut:
    tz, today, _ = await _context(db, user)
    end = end or today
    if period == "week":
        start = start or _week_start(end) - timedelta(weeks=default_periods - 1)
        first, step = _week_start(start), lambda d: d + timedelta(weeks=1)
    else:
        if start is None:
            start = _month_start(end)
            for _ in range(default_periods - 1):
                start = _month_start(start - ONE_DAY)
        first, step = _month_start(start), _next_month
    _validate_range(start, end, max_days=MAX_PERIOD_SPAN_DAYS)

    rows = await repo.by_period(db, user.id, period, start, end)
    items = []
    bucket = first
    while bucket <= end:
        nxt = step(bucket)
        r = rows.get(bucket)
        period_start, period_end = max(bucket, start), min(nxt - ONE_DAY, end)
        label = (
            f"{bucket.isocalendar().year}-W{bucket.isocalendar().week:02d}"
            if period == "week" else bucket.strftime("%Y-%m")
        )
        items.append(PeriodStat(
            period_start=period_start, period_end=period_end, label=label,
            total_sessions=r.total_sessions if r else 0,
            completed_sessions=r.completed_sessions if r else 0,
            total_speaking_seconds=int(r.total_speaking_seconds) if r else 0,
            topics_attempted=r.topics_attempted if r else 0,
            active_days=r.active_days if r else 0,
        ))
        bucket = nxt
    return PeriodSeriesOut(range=DateRange(start=start, end=end), timezone=tz, items=items)


async def weekly(db: AsyncSession, user: User, start: date | None, end: date | None):
    """ISO weeks (Monday-Sunday), default: the last 12 weeks."""
    return await _periods(db, user, "week", start, end, default_periods=12)


async def monthly(db: AsyncSession, user: User, start: date | None, end: date | None):
    """Calendar months, default: the last 12 months."""
    return await _periods(db, user, "month", start, end, default_periods=12)


async def categories(
    db: AsyncSession, user: User, start: date | None = None, end: date | None = None
) -> CategoryStatsOut:
    _validate_range(start, end)
    rows = await repo.by_category(db, user.id, start, end)
    return CategoryStatsOut(range=DateRange(start=start, end=end), items=_category_stats(rows))


async def rebuild_all(db: AsyncSession, user_id: uuid.UUID) -> int:
    """Maintenance: rebuild every rollup row for a user from session data."""
    days = (
        await db.execute(
            select(SpeakingSession.local_date)
            .where(SpeakingSession.user_id == user_id).distinct()
        )
    ).scalars().all()
    await db.execute(delete(UserDailyStats).where(UserDailyStats.user_id == user_id))
    await repo.recompute_daily(db, user_id, days)
    return len(days)
