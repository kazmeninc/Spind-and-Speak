import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status

from app.api.dependencies import CurrentUser, DbSession, OptionalUser
from app.models import ChallengeType, Difficulty
from app.schemas.common import ErrorResponse, Page, PageParams
from app.schemas.topic import (
    CategoryOut,
    FavoriteOut,
    FavoriteStatus,
    RandomTopicOut,
    TopicHistoryItem,
    TopicOut,
)
from app.services import topics as topics_service

router = APIRouter(prefix="/topics", tags=["Topics"])

_auth_errors = {401: {"model": ErrorResponse, "description": "Not authenticated"}}
_not_found = {404: {"model": ErrorResponse, "description": "Not found"}}
_invalid = {422: {"model": ErrorResponse, "description": "Validation error"}}

CategoryFilter = Annotated[
    list[str],
    Query(description="Category slug; repeat the parameter to allow several", max_length=20),
]

# NOTE: the fixed paths below are declared before "/{topic_id}" on purpose.


@router.get("", response_model=Page[TopicOut], responses=_invalid, summary="List topics")
async def list_topics(
    db: DbSession,
    user: OptionalUser,
    pages: Annotated[PageParams, Depends()],
    category: CategoryFilter = [],
    difficulty: Difficulty | None = None,
    challenge_type: ChallengeType | None = None,
    q: Annotated[str | None, Query(max_length=100, description="Search in the prompt")] = None,
    sort: Annotated[
        str, Query(description="title | slug | difficulty | created_at; prefix '-' for descending")
    ] = "slug",
):
    """Public. `is_favorite` is filled in when the request is authenticated."""
    return await topics_service.list_topics(
        db, user, categories=category, difficulty=difficulty,
        challenge_type=challenge_type, search=q, sort=sort,
        page=pages.page, page_size=pages.page_size,
    )


@router.get("/categories", response_model=list[CategoryOut], summary="List categories")
async def list_categories(db: DbSession):
    """Public. Active categories in display order, with topic counts."""
    return await topics_service.list_categories(db)


@router.get(
    "/random", response_model=RandomTopicOut, summary="Spin: pick a random topic",
    responses={**_not_found, **_invalid, **_auth_errors},
)
async def random_topic(
    db: DbSession,
    user: OptionalUser,
    category: CategoryFilter = [],
    difficulty: Difficulty | None = None,
    challenge_type: ChallengeType | None = None,
    wildcard: Annotated[
        bool,
        Query(description="Surprise mode: ignore the filters, draw from the whole bank "
              "and favour Wildcard-difficulty topics"),
    ] = False,
    exclude_ids: Annotated[
        list[uuid.UUID],
        Query(description="Topic ids to avoid (e.g. a guest's local history); max 200"),
    ] = [],
    exclude_recent: Annotated[
        bool,
        Query(description="Signed-in users: also avoid recently served topics"),
    ] = True,
):
    """Works for guests and signed-in users.

    * **Guest** (no `Authorization` header): stateless. Pass `exclude_ids` to
      avoid repeats; nothing is stored.
    * **Signed in**: the pick is saved to the user's history and recently
      served topics are skipped automatically.

    When every matching topic has been seen, the no-repeat rule is relaxed and
    `history_reset` is `true`.
    """
    return await topics_service.pick_random_topic(
        db, user, categories=category, difficulty=difficulty,
        challenge_type=challenge_type, wildcard=wildcard,
        exclude_ids=exclude_ids, exclude_recent=exclude_recent,
    )


@router.get(
    "/history", response_model=Page[TopicHistoryItem], responses=_auth_errors,
    summary="My topic history",
)
async def topic_history(
    db: DbSession, user: CurrentUser, pages: Annotated[PageParams, Depends()]
):
    """Topics served to the current user, newest first."""
    return await topics_service.list_history(db, user, pages.page, pages.page_size)


@router.get(
    "/favorites", response_model=Page[FavoriteOut], responses=_auth_errors,
    summary="My favorite topics",
)
async def list_favorites(
    db: DbSession, user: CurrentUser, pages: Annotated[PageParams, Depends()]
):
    return await topics_service.list_favorites(db, user, pages.page, pages.page_size)


@router.get(
    "/by-slug/{slug}", response_model=TopicOut, responses={**_not_found, **_invalid},
    summary="Get a topic by slug",
)
async def get_topic_by_slug(
    slug: Annotated[str, Path(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9-]+$")],
    db: DbSession,
    user: OptionalUser,
):
    """Look up a topic by its stable key (e.g. `hum-07`), which is identical in
    every environment and matches the ids in the frontend's bundled bank."""
    return await topics_service.get_topic_by_slug(db, user, slug)


@router.get(
    "/{topic_id}", response_model=TopicOut, responses={**_not_found, **_invalid},
    summary="Get a topic",
)
async def get_topic(topic_id: uuid.UUID, db: DbSession, user: OptionalUser):
    return await topics_service.get_topic(db, user, topic_id)


@router.post(
    "/{topic_id}/favorite", response_model=FavoriteStatus,
    responses={**_not_found, **_auth_errors}, summary="Add a favorite",
)
async def add_favorite(topic_id: uuid.UUID, db: DbSession, user: CurrentUser):
    """Idempotent: favoriting twice has no further effect."""
    return await topics_service.add_favorite(db, user, topic_id)


@router.delete(
    "/{topic_id}/favorite", status_code=status.HTTP_204_NO_CONTENT,
    responses=_auth_errors, summary="Remove a favorite",
)
async def remove_favorite(topic_id: uuid.UUID, db: DbSession, user: CurrentUser):
    """Idempotent: removing a topic that is not a favorite still returns 204."""
    await topics_service.remove_favorite(db, user, topic_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
