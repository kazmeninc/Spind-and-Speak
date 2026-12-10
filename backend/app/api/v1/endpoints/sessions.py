import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.dependencies import CurrentUser, DbSession
from app.models import ChallengeType, Difficulty, SessionStatus
from app.schemas.common import ErrorResponse, Page, PageParams
from app.schemas.session import (
    SessionAbandonRequest,
    SessionCompleteRequest,
    SessionCreate,
    SessionDetailOut,
    SessionOut,
    SessionResultOut,
)
from app.services import sessions as sessions_service

router = APIRouter(prefix="/sessions", tags=["Speaking sessions"])

_errors = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    404: {"model": ErrorResponse, "description": "Session not found (or not yours)"},
    422: {"model": ErrorResponse, "description": "Validation error"},
}
_transition = {
    409: {"model": ErrorResponse, "description": "Transition not allowed in the current state"},
    **_errors,
}


@router.post(
    "", response_model=SessionOut, status_code=status.HTTP_201_CREATED,
    responses={200: {"model": SessionOut,
                     "description": "An unstarted session for this topic already existed"},
               **_errors},
    summary="Create a session",
)
async def create_session(
    data: SessionCreate, response: Response, user: CurrentUser, db: DbSession
):
    """Creates a session in `CREATED` state for a topic and snapshots the
    topic. Any other unfinished session is abandoned. Posting again for the
    same topic before starting returns the existing session with `200`."""
    session, created = await sessions_service.create_session(db, user, data)
    if not created:
        response.status_code = status.HTTP_200_OK
    return session


@router.get("", response_model=Page[SessionOut], responses=_errors, summary="My sessions")
async def list_sessions(
    user: CurrentUser,
    db: DbSession,
    pages: Annotated[PageParams, Depends()],
    session_status: Annotated[SessionStatus | None, Query(alias="status")] = None,
    category: Annotated[str | None, Query(max_length=80, description="Category slug")] = None,
    difficulty: Difficulty | None = None,
    challenge_type: ChallengeType | None = None,
    start_date: Annotated[date | None, Query(description="Inclusive, user-local date")] = None,
    end_date: Annotated[date | None, Query(description="Inclusive, user-local date")] = None,
    sort: Annotated[
        str,
        Query(description="created_at | completed_at | actual_duration_seconds | "
              "selected_duration_seconds; prefix '-' for descending"),
    ] = "-created_at",
):
    """The caller's session history with filtering, sorting and pagination."""
    return await sessions_service.list_sessions(
        db, user, status=session_status, category=category, difficulty=difficulty,
        challenge_type=challenge_type, start_date=start_date, end_date=end_date,
        sort=sort, page=pages.page, page_size=pages.page_size,
    )


@router.get(
    "/{session_id}", response_model=SessionDetailOut, responses=_errors,
    summary="Get a session",
)
async def get_session(session_id: uuid.UUID, user: CurrentUser, db: DbSession):
    """Includes lifecycle events and the server-computed `remaining_seconds`,
    which lets the client restore its timer after a page refresh."""
    return await sessions_service.get_session(db, user, session_id)


@router.post(
    "/{session_id}/start", response_model=SessionOut, responses=_transition,
    summary="Start speaking",
)
async def start_session(session_id: uuid.UUID, user: CurrentUser, db: DbSession):
    return await sessions_service.start_session(db, user, session_id)


@router.post(
    "/{session_id}/pause", response_model=SessionOut, responses=_transition,
    summary="Pause the timer",
)
async def pause_session(session_id: uuid.UUID, user: CurrentUser, db: DbSession):
    return await sessions_service.pause_session(db, user, session_id)


@router.post(
    "/{session_id}/resume", response_model=SessionOut, responses=_transition,
    summary="Resume the timer",
)
async def resume_session(session_id: uuid.UUID, user: CurrentUser, db: DbSession):
    return await sessions_service.resume_session(db, user, session_id)


@router.post(
    "/{session_id}/complete", response_model=SessionResultOut, responses=_transition,
    summary="Finish the session",
)
async def complete_session(
    session_id: uuid.UUID, user: CurrentUser, db: DbSession,
    data: SessionCompleteRequest | None = None,
):
    """Finalizes the session. The duration is computed from server timestamps
    (pauses excluded); a second call returns `409 session_already_completed`."""
    return await sessions_service.complete_session(
        db, user, session_id,
        data.client_reported_duration_seconds if data else None,
    )


@router.post(
    "/{session_id}/abandon", response_model=SessionOut, responses=_transition,
    summary="Abandon the session",
)
async def abandon_session(
    session_id: uuid.UUID, user: CurrentUser, db: DbSession,
    data: SessionAbandonRequest | None = None,
):
    return await sessions_service.abandon_session(
        db, user, session_id, data.reason if data else None
    )
