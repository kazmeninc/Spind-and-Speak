"""Topic catalogue, favorites, history and the random selection engine."""
import uuid
from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import NotFoundError, UnprocessableError
from app.models import ChallengeType, Difficulty, Topic, User
from app.repositories import topics as repo
from app.schemas.common import Page
from app.schemas.topic import (
    CategoryOut,
    CategoryRef,
    FavoriteOut,
    FavoriteStatus,
    RandomTopicOut,
    TopicHistoryItem,
    TopicOut,
)
from app.services import achievements
from app.utils.clock import utcnow

MAX_EXCLUDE_IDS = 200


def to_topic_out(topic: Topic, is_favorite: bool | None = None) -> TopicOut:
    return TopicOut(
        id=topic.id, slug=topic.slug, title=topic.title, description=topic.description,
        category=CategoryRef.model_validate(topic.category),
        difficulty=topic.difficulty, challenge_type=topic.challenge_type,
        is_favorite=is_favorite,
    )


async def _resolve_categories(db: AsyncSession, slugs: Sequence[str]) -> list[int]:
    """Validate category slugs; unknown ones are a client error, not an empty result."""
    wanted = list(dict.fromkeys(s.strip().lower() for s in slugs if s.strip()))
    if not wanted:
        return []
    found = {c.slug: c.id for c in await repo.get_categories_by_slugs(db, wanted)}
    unknown = [s for s in wanted if s not in found]
    if unknown:
        raise UnprocessableError(
            "Unknown category: " + ", ".join(unknown),
            code="unknown_category",
            details=[{"field": "category", "location": "query",
                      "message": f"Unknown category slug '{s}'", "type": "unknown_category"}
                     for s in unknown],
        )
    return list(found.values())


async def list_categories(db: AsyncSession) -> list[CategoryOut]:
    return [
        CategoryOut(
            id=c.id, name=c.name, slug=c.slug, description=c.description, icon=c.icon,
            display_order=c.display_order, topic_count=count,
        )
        for c, count in await repo.list_categories_with_counts(db)
    ]


async def list_topics(
    db: AsyncSession, user: User | None, *, categories: Sequence[str],
    difficulty: Difficulty | None, challenge_type: ChallengeType | None,
    search: str | None, sort: str, page: int, page_size: int,
) -> Page[TopicOut]:
    if sort.lstrip("-") not in repo.SORTABLE:
        raise UnprocessableError(
            "sort must be one of: " + ", ".join(sorted(repo.SORTABLE))
            + " (prefix '-' for descending)",
            code="invalid_sort",
        )
    conds = repo.pool_conditions(
        category_ids=await _resolve_categories(db, categories),
        difficulty=difficulty, challenge_type=challenge_type,
    )
    topics, total = await repo.list_topics(
        db, conds, search=(search or "").strip() or None, sort=sort,
        offset=(page - 1) * page_size, limit=page_size,
    )
    favs = await _favorites_for(db, user, topics)
    return Page.build(
        [to_topic_out(t, _flag(favs, t)) for t in topics], total, page, page_size
    )


async def get_topic(db: AsyncSession, user: User | None, topic_id: uuid.UUID) -> TopicOut:
    topic = await repo.get_active_topic(db, topic_id)
    if topic is None:
        raise NotFoundError("Topic not found", code="topic_not_found")
    favs = await _favorites_for(db, user, [topic])
    return to_topic_out(topic, _flag(favs, topic))


async def get_topic_by_slug(db: AsyncSession, user: User | None, slug: str) -> TopicOut:
    topic = await repo.get_active_topic_by_slug(db, slug.strip().lower())
    if topic is None:
        raise NotFoundError("Topic not found", code="topic_not_found")
    favs = await _favorites_for(db, user, [topic])
    return to_topic_out(topic, _flag(favs, topic))


async def _favorites_for(
    db: AsyncSession, user: User | None, topics: Sequence[Topic]
) -> set[uuid.UUID] | None:
    if user is None:
        return None
    return await repo.favorite_ids(db, user.id, [t.id for t in topics])


def _flag(favs: set[uuid.UUID] | None, topic: Topic) -> bool | None:
    return None if favs is None else topic.id in favs


# --- Random selection engine -------------------------------------------------

async def pick_random_topic(
    db: AsyncSession,
    user: User | None,
    *,
    categories: Sequence[str] = (),
    difficulty: Difficulty | None = None,
    challenge_type: ChallengeType | None = None,
    wildcard: bool = False,
    exclude_ids: Sequence[uuid.UUID] = (),
    exclude_recent: bool = True,
) -> RandomTopicOut:
    """Select one topic at random, in the database, honouring no-repeat rules.

    Selection order (first step that yields a topic wins):
      1. pool - client `exclude_ids` - the user's recent history
      2. pool - client `exclude_ids` - the most recent half of the pool
         (everything was seen: start a new cycle without an immediate repeat)
      3. pool only (the client excluded the entire pool)
    Steps 2-3 report `history_reset = true`.

    Wildcard mode ignores the category/difficulty/challenge filters and draws
    from the whole bank, favouring Wildcard-difficulty topics.

    For signed-in users the read-pick-record sequence runs under a per-user
    advisory lock, so concurrent spins (double click, two tabs) can never be
    handed the same topic.
    """
    settings = get_settings()
    if len(exclude_ids) > MAX_EXCLUDE_IDS:
        raise UnprocessableError(
            f"At most {MAX_EXCLUDE_IDS} exclude_ids are allowed", code="too_many_exclusions"
        )

    # Filters are always validated, even when wildcard mode will ignore them.
    category_ids = await _resolve_categories(db, categories)
    if wildcard:
        filters: dict = {}
        weight: float | None = settings.wildcard_weight
    else:
        filters = dict(
            category_ids=category_ids, difficulty=difficulty, challenge_type=challenge_type
        )
        weight = None

    pool = repo.pool_conditions(**filters)
    pool_size = await repo.count_pool(db, pool)
    if pool_size == 0:
        raise NotFoundError(
            "No topics match the selected filters", code="no_topics_available"
        )

    candidates = repo.pool_conditions(**filters, exclude_ids=list(dict.fromkeys(exclude_ids)))
    use_history = user is not None and exclude_recent
    if user is not None:
        await repo.lock_user(db, repo.LOCK_TOPIC_PICK, user.id)

    topic: Topic | None = None
    history_reset = False

    if use_history:
        topic = await repo.pick_random(
            db, candidates, wildcard_weight=weight,
            exclude=repo.recent_topic_ids(user.id, settings.no_repeat_window),
        )
    else:
        topic = await repo.pick_random(db, candidates, wildcard_weight=weight)

    if topic is None:
        history_reset = True
        if use_history:
            remaining = await repo.count_pool(db, candidates)
            if remaining:
                topic = await repo.pick_random(
                    db, candidates, wildcard_weight=weight,
                    exclude=repo.recent_topic_ids(user.id, remaining // 2, within=candidates),
                )
        if topic is None:
            topic = await repo.pick_random(db, pool, wildcard_weight=weight)

    if topic is None:  # pool emptied between the count and the pick
        raise NotFoundError("No topics match the selected filters", code="no_topics_available")

    unlocked = []
    is_favorite: bool | None = None
    if user is not None:
        await repo.add_history(db, user.id, topic.id, utcnow())
        unlocked = await achievements.evaluate(db, user.id)
        is_favorite = topic.id in await repo.favorite_ids(db, user.id, [topic.id])
        await db.commit()

    return RandomTopicOut(
        topic=to_topic_out(topic, is_favorite),
        pool_size=pool_size,
        history_reset=history_reset,
        recorded=user is not None,
        newly_unlocked_achievements=unlocked,
    )


# --- History & favorites -----------------------------------------------------

async def list_history(
    db: AsyncSession, user: User, page: int, page_size: int
) -> Page[TopicHistoryItem]:
    rows, total = await repo.list_history(db, user.id, (page - 1) * page_size, page_size)
    favs = await repo.favorite_ids(db, user.id, [r.topic_id for r in rows])
    items = [
        TopicHistoryItem(
            id=r.id, selected_at=r.selected_at, session_id=r.session_id,
            topic=to_topic_out(r.topic, r.topic_id in favs),
        )
        for r in rows
    ]
    return Page.build(items, total, page, page_size)


async def list_favorites(
    db: AsyncSession, user: User, page: int, page_size: int
) -> Page[FavoriteOut]:
    rows, total = await repo.list_favorites(db, user.id, (page - 1) * page_size, page_size)
    items = [
        FavoriteOut(favorited_at=r.created_at, topic=to_topic_out(r.topic, True)) for r in rows
    ]
    return Page.build(items, total, page, page_size)


async def add_favorite(db: AsyncSession, user: User, topic_id: uuid.UUID) -> FavoriteStatus:
    if await repo.get_active_topic(db, topic_id) is None:
        raise NotFoundError("Topic not found", code="topic_not_found")
    await repo.add_favorite(db, user.id, topic_id)  # idempotent
    await db.commit()
    return FavoriteStatus(topic_id=topic_id, is_favorite=True)


async def remove_favorite(db: AsyncSession, user: User, topic_id: uuid.UUID) -> None:
    await repo.remove_favorite(db, user.id, topic_id)  # idempotent
    await db.commit()
