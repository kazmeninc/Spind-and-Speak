"""Extensible, data-driven achievements.

An achievement row is `(code, metric, threshold)`. It unlocks when the user's
value for `metric` reaches `threshold`. Every metric below is computed from
real stored activity; nothing here estimates speaking quality.

Adding an achievement on an existing metric = one seed row.
Adding a new metric = one entry in `compute_metrics`.
"""
import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Achievement,
    SessionStatus,
    SpeakingSession,
    UserAchievement,
    UserDailyStats,
    UserTopicHistory,
)
from app.schemas.stats import AchievementOut, AchievementsOut
from app.schemas.topic import AchievementUnlock
from app.utils.streaks import longest_streak

logger = logging.getLogger("spin_speak.achievements")

KNOWN_METRICS = frozenset({
    "topics_spun", "topics_explored", "completed_sessions", "total_speaking_seconds",
    "categories_explored", "active_days", "longest_streak",
})


async def compute_metrics(db: AsyncSession, user_id: uuid.UUID) -> dict[str, int]:
    spun, explored = (
        await db.execute(
            select(
                func.count(UserTopicHistory.id),
                func.count(func.distinct(UserTopicHistory.topic_id)),
            ).where(UserTopicHistory.user_id == user_id)
        )
    ).one()

    completed, seconds, categories = (
        await db.execute(
            select(
                func.count(SpeakingSession.id),
                func.coalesce(func.sum(SpeakingSession.actual_duration_seconds), 0),
                func.count(func.distinct(SpeakingSession.category_name)),
            ).where(
                SpeakingSession.user_id == user_id,
                SpeakingSession.status == SessionStatus.COMPLETED,
            )
        )
    ).one()

    active_dates = (
        await db.execute(
            select(UserDailyStats.date)
            .where(UserDailyStats.user_id == user_id, UserDailyStats.completed_sessions > 0)
            .order_by(UserDailyStats.date)
        )
    ).scalars().all()

    return {
        "topics_spun": spun,
        "topics_explored": explored,
        "completed_sessions": completed,
        "total_speaking_seconds": int(seconds),
        "categories_explored": categories,
        "active_days": len(active_dates),
        "longest_streak": longest_streak(active_dates),
    }


async def evaluate(db: AsyncSession, user_id: uuid.UUID) -> list[AchievementUnlock]:
    """Unlock everything the user now qualifies for; return only the new ones.

    Idempotent and race-safe: the unique (user, achievement) constraint plus
    ON CONFLICT DO NOTHING means repeated or concurrent evaluations can never
    create a duplicate unlock, and RETURNING yields only rows inserted *now*.
    Does not commit; the caller owns the transaction.
    """
    await db.flush()
    achievements = (
        await db.execute(select(Achievement).where(Achievement.is_active.is_(True)))
    ).scalars().all()
    if not achievements:
        return []

    metrics = await compute_metrics(db, user_id)
    earned = [a for a in achievements if metrics.get(a.metric, 0) >= a.threshold]
    if not earned:
        return []

    inserted = (
        await db.execute(
            pg_insert(UserAchievement)
            .values([{"user_id": user_id, "achievement_id": a.id} for a in earned])
            .on_conflict_do_nothing(constraint="uq_user_achievements_user_achievement")
            .returning(UserAchievement.achievement_id)
        )
    ).scalars().all()
    new_ids = set(inserted)
    unlocked = [a for a in earned if a.id in new_ids]
    for a in unlocked:
        logger.info(
            "achievement_unlocked", extra={"ctx": {"user_id": str(user_id), "code": a.code}}
        )
    return [
        AchievementUnlock(code=a.code, name=a.name, description=a.description, icon=a.icon)
        for a in sorted(unlocked, key=lambda a: a.display_order)
    ]


async def list_for_user(db: AsyncSession, user_id: uuid.UUID) -> AchievementsOut:
    achievements = (
        await db.execute(
            select(Achievement)
            .where(Achievement.is_active.is_(True))
            .order_by(Achievement.display_order, Achievement.id)
        )
    ).scalars().all()
    unlocked_at = dict(
        (
            await db.execute(
                select(UserAchievement.achievement_id, UserAchievement.unlocked_at)
                .where(UserAchievement.user_id == user_id)
            )
        ).all()
    )
    metrics = await compute_metrics(db, user_id)

    items = []
    for a in achievements:
        if a.metric not in KNOWN_METRICS:
            logger.warning("unknown_achievement_metric", extra={"ctx": {"code": a.code}})
        value = metrics.get(a.metric, 0)
        is_unlocked = a.id in unlocked_at
        percent = 100 if is_unlocked else min(100, int(value * 100 / a.threshold))
        items.append(AchievementOut(
            code=a.code, name=a.name, description=a.description, icon=a.icon,
            metric=a.metric, threshold=a.threshold, current_value=value,
            progress_percent=percent, unlocked=is_unlocked,
            unlocked_at=unlocked_at.get(a.id),
        ))
    return AchievementsOut(
        unlocked_count=sum(1 for i in items if i.unlocked), total_count=len(items), items=items
    )
