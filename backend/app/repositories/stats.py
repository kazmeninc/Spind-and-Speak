"""Aggregation queries. speaking_sessions is the source of truth; the
user_daily_stats rollup is always rebuilt from it, never incremented."""
import uuid
from collections.abc import Iterable
from datetime import date

from sqlalchemy import Date, Text, cast, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SessionStatus, SpeakingSession, UserDailyStats
from app.utils.clock import utcnow

_COMPLETED = SpeakingSession.status == SessionStatus.COMPLETED
_ABANDONED = SpeakingSession.status == SessionStatus.ABANDONED

# A topic counts once per period even if practised repeatedly. Sessions whose
# topic was later deleted fall back to the snapshotted title.
_TOPIC_KEY = func.coalesce(cast(SpeakingSession.topic_id, Text), SpeakingSession.topic_title)

_AGGREGATES = (
    func.count(SpeakingSession.id).label("total_sessions"),
    func.count(SpeakingSession.id).filter(_COMPLETED).label("completed_sessions"),
    func.coalesce(
        func.sum(SpeakingSession.actual_duration_seconds).filter(_COMPLETED), 0
    ).label("total_speaking_seconds"),
    func.count(func.distinct(_TOPIC_KEY)).label("topics_attempted"),
)


def _range(user_id: uuid.UUID, start: date | None, end: date | None) -> list:
    conds = [SpeakingSession.user_id == user_id]
    if start is not None:
        conds.append(SpeakingSession.local_date >= start)
    if end is not None:
        conds.append(SpeakingSession.local_date <= end)
    return conds


async def recompute_daily(db: AsyncSession, user_id: uuid.UUID, days: Iterable[date]) -> None:
    """Rebuild the rollup rows for `days` from session data (idempotent upsert).

    Runs in the caller's transaction, i.e. atomically with the session change
    that made the rollup stale. Because each row is recomputed from scratch,
    retries and duplicate requests cannot double-count.
    """
    await db.flush()
    for day in sorted(set(days)):
        row = (
            await db.execute(
                select(*_AGGREGATES).where(
                    SpeakingSession.user_id == user_id, SpeakingSession.local_date == day
                )
            )
        ).one()
        values = dict(
            total_sessions=row.total_sessions,
            completed_sessions=row.completed_sessions,
            total_speaking_seconds=int(row.total_speaking_seconds),
            topics_attempted=row.topics_attempted,
            updated_at=utcnow(),
        )
        await db.execute(
            pg_insert(UserDailyStats)
            .values(user_id=user_id, date=day, **values)
            .on_conflict_do_update(constraint="uq_user_daily_stats_user_date", set_=values)
        )


async def daily_rows(
    db: AsyncSession, user_id: uuid.UUID, start: date, end: date
) -> dict[date, UserDailyStats]:
    rows = await db.execute(
        select(UserDailyStats).where(
            UserDailyStats.user_id == user_id,
            UserDailyStats.date >= start,
            UserDailyStats.date <= end,
        )
    )
    return {r.date: r for r in rows.scalars().all()}


async def active_dates(db: AsyncSession, user_id: uuid.UUID) -> list[date]:
    """All days with at least one completed session, ascending."""
    rows = await db.execute(
        select(UserDailyStats.date)
        .where(UserDailyStats.user_id == user_id, UserDailyStats.completed_sessions > 0)
        .order_by(UserDailyStats.date)
    )
    return list(rows.scalars().all())


async def totals(db: AsyncSession, user_id: uuid.UUID, start: date | None, end: date | None):
    return (
        await db.execute(
            select(
                *_AGGREGATES,
                func.count(SpeakingSession.id).filter(_ABANDONED).label("abandoned_sessions"),
                func.count(func.distinct(SpeakingSession.local_date))
                .filter(_COMPLETED).label("active_days"),
            ).where(*_range(user_id, start, end))
        )
    ).one()


async def by_period(
    db: AsyncSession, user_id: uuid.UUID, period: str, start: date, end: date
) -> dict[date, object]:
    """Aggregate by ISO week ('week', Monday start) or calendar month ('month')."""
    bucket = cast(func.date_trunc(period, SpeakingSession.local_date), Date).label("bucket")
    rows = await db.execute(
        select(
            bucket,
            *_AGGREGATES,
            func.count(func.distinct(SpeakingSession.local_date))
            .filter(_COMPLETED).label("active_days"),
        )
        .where(*_range(user_id, start, end))
        .group_by(bucket)
    )
    return {r.bucket: r for r in rows.all()}


async def by_category(
    db: AsyncSession, user_id: uuid.UUID, start: date | None, end: date | None
):
    rows = await db.execute(
        select(
            func.max(SpeakingSession.category_id).label("category_id"),
            SpeakingSession.category_name,
            func.count(SpeakingSession.id).label("total_sessions"),
            func.count(SpeakingSession.id).filter(_COMPLETED).label("completed_sessions"),
            func.coalesce(
                func.sum(SpeakingSession.actual_duration_seconds).filter(_COMPLETED), 0
            ).label("total_speaking_seconds"),
        )
        .where(*_range(user_id, start, end))
        .group_by(SpeakingSession.category_name)
        .order_by(func.count(SpeakingSession.id).desc(), SpeakingSession.category_name)
    )
    return rows.all()
