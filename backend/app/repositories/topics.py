"""Topic queries, including server-side random selection."""
import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import ColumnElement, Select, case, delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, ChallengeType, Difficulty, FavoriteTopic, Topic, UserTopicHistory

# Advisory-lock namespaces (first key of pg_advisory_xact_lock(int, int)).
LOCK_TOPIC_PICK = 1
LOCK_SESSIONS = 2

_ACTIVE_CATEGORY_IDS = select(Category.id).where(Category.is_active.is_(True))


async def lock_user(db: AsyncSession, namespace: int, user_id: uuid.UUID) -> None:
    """Serialize a critical section per user until the transaction ends."""
    await db.execute(
        select(func.pg_advisory_xact_lock(namespace, func.hashtext(str(user_id))))
    )


def pool_conditions(
    *,
    category_ids: Sequence[int] | None = None,
    difficulty: Difficulty | None = None,
    challenge_type: ChallengeType | None = None,
    exclude_ids: Sequence[uuid.UUID] | None = None,
) -> list[ColumnElement[bool]]:
    conds: list[ColumnElement[bool]] = [
        Topic.is_active.is_(True),
        Topic.category_id.in_(_ACTIVE_CATEGORY_IDS),
    ]
    if category_ids:
        conds.append(Topic.category_id.in_(category_ids))
    if difficulty is not None:
        conds.append(Topic.difficulty == difficulty)
    if challenge_type is not None:
        conds.append(Topic.challenge_type == challenge_type)
    if exclude_ids:
        conds.append(Topic.id.not_in(exclude_ids))
    return conds


async def count_pool(db: AsyncSession, conds: Sequence[ColumnElement[bool]]) -> int:
    return (await db.execute(select(func.count()).select_from(Topic).where(*conds))).scalar_one()


async def pick_random(
    db: AsyncSession,
    conds: Sequence[ColumnElement[bool]],
    *,
    exclude: Select | None = None,
    wildcard_weight: float | None = None,
) -> Topic | None:
    """Pick one topic uniformly at random *in the database*.

    With `wildcard_weight`, Wildcard-difficulty topics are that many times more
    likely: each row draws an exponential variate with rate = weight and the
    smallest wins, which selects row i with probability w_i / sum(w).

    ORDER BY random() scans the filtered pool; that is the right trade-off for
    a curated bank of hundreds to low thousands of rows. Past ~10^5 rows switch
    to a random-offset or TABLESAMPLE strategy here, behind the same signature.
    """
    stmt = select(Topic).where(*conds)
    if exclude is not None:
        stmt = stmt.where(Topic.id.not_in(exclude))
    if wildcard_weight is not None:
        weight = case((Topic.difficulty == Difficulty.WILDCARD, wildcard_weight), else_=1.0)
        stmt = stmt.order_by(-func.ln(1.0 - func.random()) / weight)
    else:
        stmt = stmt.order_by(func.random())
    return (await db.execute(stmt.limit(1))).scalars().first()


def recent_topic_ids(
    user_id: uuid.UUID, limit: int, *, within: Sequence[ColumnElement[bool]] | None = None
) -> Select:
    """The user's `limit` most recently served distinct topics (optionally only
    those inside the pool described by `within`)."""
    stmt = select(UserTopicHistory.topic_id).where(UserTopicHistory.user_id == user_id)
    if within is not None:
        stmt = stmt.where(UserTopicHistory.topic_id.in_(select(Topic.id).where(*within)))
    return (
        stmt.group_by(UserTopicHistory.topic_id)
        .order_by(func.max(UserTopicHistory.id).desc())
        .limit(limit)
    )


async def add_history(
    db: AsyncSession, user_id: uuid.UUID, topic_id: uuid.UUID, selected_at: datetime,
    session_id: uuid.UUID | None = None,
) -> UserTopicHistory:
    row = UserTopicHistory(
        user_id=user_id, topic_id=topic_id, selected_at=selected_at, session_id=session_id
    )
    db.add(row)
    await db.flush()
    return row


async def latest_unlinked_history(
    db: AsyncSession, user_id: uuid.UUID, topic_id: uuid.UUID
) -> UserTopicHistory | None:
    return (
        await db.execute(
            select(UserTopicHistory)
            .where(
                UserTopicHistory.user_id == user_id,
                UserTopicHistory.topic_id == topic_id,
                UserTopicHistory.session_id.is_(None),
            )
            .order_by(UserTopicHistory.id.desc())
            .limit(1)
        )
    ).scalars().first()


async def list_history(
    db: AsyncSession, user_id: uuid.UUID, offset: int, limit: int
) -> tuple[list[UserTopicHistory], int]:
    base = UserTopicHistory.user_id == user_id
    total = (
        await db.execute(select(func.count()).select_from(UserTopicHistory).where(base))
    ).scalar_one()
    rows = (
        await db.execute(
            select(UserTopicHistory).where(base)
            .order_by(UserTopicHistory.id.desc()).offset(offset).limit(limit)
        )
    ).scalars().all()
    return list(rows), total


# --- Catalogue ---

async def list_categories_with_counts(db: AsyncSession) -> list[tuple[Category, int]]:
    count = func.count(Topic.id).filter(Topic.is_active.is_(True))
    rows = await db.execute(
        select(Category, count)
        .outerjoin(Topic, Topic.category_id == Category.id)
        .where(Category.is_active.is_(True))
        .group_by(Category.id)
        .order_by(Category.display_order, Category.name)
    )
    return [(c, n) for c, n in rows.all()]


async def get_categories_by_slugs(db: AsyncSession, slugs: Sequence[str]) -> list[Category]:
    if not slugs:
        return []
    rows = await db.execute(
        select(Category).where(Category.slug.in_(slugs), Category.is_active.is_(True))
    )
    return list(rows.scalars().all())


async def get_active_topic(db: AsyncSession, topic_id: uuid.UUID) -> Topic | None:
    return (
        await db.execute(select(Topic).where(Topic.id == topic_id, *pool_conditions()))
    ).scalars().first()


async def get_active_topic_by_slug(db: AsyncSession, slug: str) -> Topic | None:
    return (
        await db.execute(select(Topic).where(Topic.slug == slug, *pool_conditions()))
    ).scalars().first()


SORTABLE = {
    "title": Topic.title,
    "created_at": Topic.created_at,
    "difficulty": case(
        (Topic.difficulty == Difficulty.EASY, 1),
        (Topic.difficulty == Difficulty.MEDIUM, 2),
        (Topic.difficulty == Difficulty.HARD, 3),
        else_=4,
    ),
    "slug": Topic.slug,
}


async def list_topics(
    db: AsyncSession,
    conds: Sequence[ColumnElement[bool]],
    *,
    search: str | None,
    sort: str,
    offset: int,
    limit: int,
) -> tuple[list[Topic], int]:
    conds = list(conds)
    if search:
        # Bound parameter; LIKE wildcards in user input are escaped.
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conds.append(Topic.title.ilike(f"%{escaped}%", escape="\\"))
    total = await count_pool(db, conds)
    descending = sort.startswith("-")
    column = SORTABLE[sort.lstrip("-")]
    order = column.desc() if descending else column.asc()
    rows = (
        await db.execute(
            select(Topic).where(*conds).order_by(order, Topic.slug).offset(offset).limit(limit)
        )
    ).scalars().all()
    return list(rows), total


# --- Favorites ---

async def favorite_ids(
    db: AsyncSession, user_id: uuid.UUID, topic_ids: Sequence[uuid.UUID]
) -> set[uuid.UUID]:
    if not topic_ids:
        return set()
    rows = await db.execute(
        select(FavoriteTopic.topic_id).where(
            FavoriteTopic.user_id == user_id, FavoriteTopic.topic_id.in_(topic_ids)
        )
    )
    return set(rows.scalars().all())


async def add_favorite(db: AsyncSession, user_id: uuid.UUID, topic_id: uuid.UUID) -> bool:
    """Idempotent. Returns True when a new favorite was created."""
    result = await db.execute(
        pg_insert(FavoriteTopic)
        .values(user_id=user_id, topic_id=topic_id)
        .on_conflict_do_nothing(constraint="uq_favorite_topics_user_topic")
        .returning(FavoriteTopic.id)
    )
    return result.scalar_one_or_none() is not None


async def remove_favorite(db: AsyncSession, user_id: uuid.UUID, topic_id: uuid.UUID) -> bool:
    result = await db.execute(
        delete(FavoriteTopic).where(
            FavoriteTopic.user_id == user_id, FavoriteTopic.topic_id == topic_id
        )
    )
    return result.rowcount > 0


async def list_favorites(
    db: AsyncSession, user_id: uuid.UUID, offset: int, limit: int
) -> tuple[list[FavoriteTopic], int]:
    base = FavoriteTopic.user_id == user_id
    total = (
        await db.execute(select(func.count()).select_from(FavoriteTopic).where(base))
    ).scalar_one()
    rows = (
        await db.execute(
            select(FavoriteTopic).where(base)
            .order_by(FavoriteTopic.id.desc()).offset(offset).limit(limit)
        )
    ).scalars().all()
    return list(rows), total
