"""Speaking-session lifecycle.

State machine:

    CREATED --start--> IN_PROGRESS --complete--> COMPLETED
       |                 |   ^
       |               pause resume   (IN_PROGRESS with paused_at set/unset)
       |                 v   |
       +----abandon------+---+--------------------> ABANDONED

Rules
  * Timing is measured only with server timestamps. The client timer runs on
    its own and never has to call the API while the user is speaking.
  * Active time = sum of the running intervals (pauses excluded), capped at the
    selected duration because the stage timer stops there.
  * COMPLETED and ABANDONED are final.
  * Repeating a request that already took effect (start on a started session,
    pause while paused, resume while running, abandon when abandoned) is a
    harmless no-op, so retries and double-clicks are safe. Completing twice is
    rejected with 409 so a session can never be counted twice.
  * Every transition takes a row lock (SELECT ... FOR UPDATE) so concurrent
    requests for the same session are applied one at a time.
"""
import logging
import uuid
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import InvalidStateError, NotFoundError, UnprocessableError
from app.models import (
    Category,
    ChallengeType,
    Difficulty,
    SessionEvent,
    SessionEventType,
    SessionStatus,
    SpeakingSession,
    User,
)
from app.repositories import stats as stats_repo
from app.repositories import topics as topics_repo
from app.repositories import users as users_repo
from app.schemas.common import Page
from app.schemas.session import (
    SessionCreate,
    SessionDetailOut,
    SessionEventOut,
    SessionOut,
    SessionResultOut,
)
from app.services import achievements
from app.utils.clock import local_date, utcnow

logger = logging.getLogger("spin_speak.sessions")

OPEN_STATUSES = (SessionStatus.CREATED, SessionStatus.IN_PROGRESS)
SORTABLE = {
    "created_at": SpeakingSession.created_at,
    "completed_at": SpeakingSession.completed_at,
    "actual_duration_seconds": SpeakingSession.actual_duration_seconds,
    "selected_duration_seconds": SpeakingSession.selected_duration_seconds,
}


# --- Time accounting ---------------------------------------------------------

def _raw_active_seconds(s: SpeakingSession, now: datetime) -> float:
    """Uncapped active speaking time as of `now`."""
    total = s.accumulated_active_seconds or 0.0
    running = (
        s.status == SessionStatus.IN_PROGRESS
        and s.paused_at is None
        and s.last_resumed_at is not None
    )
    if running:
        total += max(0.0, (now - s.last_resumed_at).total_seconds())
    return total


def _active_seconds(s: SpeakingSession, now: datetime) -> int:
    if s.actual_duration_seconds is not None:
        return s.actual_duration_seconds
    return min(int(_raw_active_seconds(s, now)), s.selected_duration_seconds)


def to_session_out(s: SpeakingSession, now: datetime | None = None) -> SessionOut:
    return SessionOut(**_session_fields(s, now or utcnow()))


def _session_fields(s: SpeakingSession, now: datetime) -> dict:
    elapsed = _active_seconds(s, now)
    return dict(
        id=s.id, status=s.status, topic_id=s.topic_id, topic_title=s.topic_title,
        category_id=s.category_id, category_name=s.category_name,
        difficulty=s.difficulty, challenge_type=s.challenge_type,
        selected_duration_seconds=s.selected_duration_seconds,
        actual_duration_seconds=s.actual_duration_seconds,
        is_paused=s.status == SessionStatus.IN_PROGRESS and s.paused_at is not None,
        elapsed_active_seconds=elapsed,
        remaining_seconds=max(0, s.selected_duration_seconds - elapsed),
        local_date=s.local_date, started_at=s.started_at, completed_at=s.completed_at,
        created_at=s.created_at, server_time=now,
    )


def _event(
    db: AsyncSession, s: SpeakingSession, kind: SessionEventType, now: datetime,
    metadata: dict | None = None,
) -> None:
    db.add(SessionEvent(
        session_id=s.id, event_type=kind, event_timestamp=now, event_metadata=metadata
    ))


# --- Loading (ownership enforced here) ---------------------------------------

async def _get_owned(
    db: AsyncSession, user: User, session_id: uuid.UUID, *, lock: bool = False
) -> SpeakingSession:
    """Load a session only if it belongs to `user`.

    Another user's session is reported as 404, not 403, so session ids cannot
    be probed for existence.
    """
    stmt = select(SpeakingSession).where(
        SpeakingSession.id == session_id, SpeakingSession.user_id == user.id
    )
    if lock:
        stmt = stmt.with_for_update()
    session = (await db.execute(stmt)).scalar_one_or_none()
    if session is None:
        raise NotFoundError("Session not found", code="session_not_found")
    return session


def _reject_final(s: SpeakingSession, action: str) -> None:
    if s.status == SessionStatus.COMPLETED:
        raise InvalidStateError(
            f"Cannot {action}: the session is already completed",
            code="session_already_completed",
        )
    if s.status == SessionStatus.ABANDONED:
        raise InvalidStateError(
            f"Cannot {action}: the session was abandoned", code="session_abandoned"
        )


def _close(
    db: AsyncSession, s: SpeakingSession, status: SessionStatus, now: datetime,
    metadata: dict | None = None,
) -> None:
    """Move an open session to a final state and freeze its duration."""
    raw = _raw_active_seconds(s, now)
    s.accumulated_active_seconds = raw
    s.actual_duration_seconds = min(int(raw), s.selected_duration_seconds)
    s.status = status
    s.completed_at = now
    s.paused_at = None
    s.last_resumed_at = None
    kind = (
        SessionEventType.COMPLETED if status == SessionStatus.COMPLETED
        else SessionEventType.ABANDONED
    )
    _event(db, s, kind, now, {
        "raw_active_seconds": round(raw, 3),
        "capped_to_selected": raw > s.selected_duration_seconds,
        **(metadata or {}),
    })


# --- Commands ----------------------------------------------------------------

async def create_session(
    db: AsyncSession, user: User, data: SessionCreate
) -> tuple[SessionOut, bool]:
    """Create a session for a topic. Returns (session, created).

    * Re-posting for a topic that already has a not-yet-started session returns
      that session (created=False): double-submits do not pile up sessions.
    * Any other open session is abandoned first, so a user has at most one open
      session and a tab that was closed mid-speech cannot linger forever.
    """
    await topics_repo.lock_user(db, topics_repo.LOCK_SESSIONS, user.id)
    topic = await topics_repo.get_active_topic(db, data.topic_id)
    if topic is None:
        raise NotFoundError("Topic not found", code="topic_not_found")

    now = utcnow()
    open_sessions = (
        await db.execute(
            select(SpeakingSession)
            .where(
                SpeakingSession.user_id == user.id,
                SpeakingSession.status.in_(OPEN_STATUSES),
            )
            .order_by(SpeakingSession.created_at.desc())
            .with_for_update()
        )
    ).scalars().all()

    reusable = next(
        (s for s in open_sessions
         if s.status == SessionStatus.CREATED and s.topic_id == topic.id),
        None,
    )
    touched_days: set[date] = set()
    for stale in open_sessions:
        if stale is not reusable:
            _close(db, stale, SessionStatus.ABANDONED, now, {"reason": "superseded"})
            touched_days.add(stale.local_date)

    if reusable is not None:
        reusable.selected_duration_seconds = data.selected_duration_seconds
        session, created = reusable, False
    else:
        timezone = await users_repo.get_timezone(db, user.id)
        category = await db.get(Category, topic.category_id)
        session = SpeakingSession(
            id=uuid.uuid4(),
            user_id=user.id,
            topic_id=topic.id,
            status=SessionStatus.CREATED,
            selected_duration_seconds=data.selected_duration_seconds,
            accumulated_active_seconds=0.0,
            local_date=local_date(now, timezone),
            topic_title=topic.title,
            category_id=topic.category_id,
            category_name=category.name,
            difficulty=topic.difficulty,
            challenge_type=topic.challenge_type,
            created_at=now,
        )
        db.add(session)
        await db.flush()
        _event(db, session, SessionEventType.CREATED, now)
        created = True

        # Tie the session to the spin that produced it, or record the selection
        # if the topic was chosen another way (favorites, guest pick, deep link).
        history = await topics_repo.latest_unlinked_history(db, user.id, topic.id)
        if history is not None:
            history.session_id = session.id
        else:
            await topics_repo.add_history(db, user.id, topic.id, now, session.id)
        touched_days.add(session.local_date)

    if touched_days:
        await stats_repo.recompute_daily(db, user.id, touched_days)
    if created:
        await achievements.evaluate(db, user.id)
    await db.commit()
    return to_session_out(session, now), created


async def start_session(db: AsyncSession, user: User, session_id: uuid.UUID) -> SessionOut:
    s = await _get_owned(db, user, session_id, lock=True)
    _reject_final(s, "start")
    now = utcnow()
    if s.status == SessionStatus.CREATED:
        s.status = SessionStatus.IN_PROGRESS
        s.started_at = now
        s.last_resumed_at = now
        _event(db, s, SessionEventType.STARTED, now)
        await db.commit()
    return to_session_out(s, now)  # already started: idempotent no-op


async def pause_session(db: AsyncSession, user: User, session_id: uuid.UUID) -> SessionOut:
    s = await _get_owned(db, user, session_id, lock=True)
    _reject_final(s, "pause")
    if s.status == SessionStatus.CREATED:
        raise InvalidStateError(
            "Cannot pause: the session has not been started", code="session_not_started"
        )
    now = utcnow()
    if s.paused_at is None:
        s.accumulated_active_seconds = _raw_active_seconds(s, now)
        s.paused_at = now
        s.last_resumed_at = None
        _event(db, s, SessionEventType.PAUSED, now, {
            "active_seconds": round(s.accumulated_active_seconds, 3)
        })
        await db.commit()
    return to_session_out(s, now)


async def resume_session(db: AsyncSession, user: User, session_id: uuid.UUID) -> SessionOut:
    s = await _get_owned(db, user, session_id, lock=True)
    _reject_final(s, "resume")
    if s.status == SessionStatus.CREATED:
        raise InvalidStateError(
            "Cannot resume: the session has not been started", code="session_not_started"
        )
    now = utcnow()
    if s.paused_at is not None:
        paused_for = max(0.0, (now - s.paused_at).total_seconds())
        s.paused_at = None
        s.last_resumed_at = now
        _event(db, s, SessionEventType.RESUMED, now, {"paused_seconds": round(paused_for, 3)})
        await db.commit()
    return to_session_out(s, now)


async def complete_session(
    db: AsyncSession, user: User, session_id: uuid.UUID,
    client_reported_duration_seconds: int | None = None,
) -> SessionResultOut:
    s = await _get_owned(db, user, session_id, lock=True)
    _reject_final(s, "complete")  # second completion -> 409, nothing recounted
    if s.status == SessionStatus.CREATED:
        raise InvalidStateError(
            "Cannot complete: the session has not been started", code="session_not_started"
        )
    now = utcnow()
    metadata = {}
    if client_reported_duration_seconds is not None:
        # Recorded for diagnostics only; never used for the stored duration.
        metadata["client_reported_duration_seconds"] = client_reported_duration_seconds
    _close(db, s, SessionStatus.COMPLETED, now, metadata)
    await stats_repo.recompute_daily(db, user.id, [s.local_date])
    unlocked = await achievements.evaluate(db, user.id)
    await db.commit()
    logger.info("session_completed", extra={"ctx": {
        "user_id": str(user.id), "session_id": str(s.id),
        "actual_duration_seconds": s.actual_duration_seconds,
    }})
    return SessionResultOut(**_session_fields(s, now), newly_unlocked_achievements=unlocked)


async def abandon_session(
    db: AsyncSession, user: User, session_id: uuid.UUID, reason: str | None = None
) -> SessionOut:
    s = await _get_owned(db, user, session_id, lock=True)
    now = utcnow()
    if s.status == SessionStatus.ABANDONED:
        return to_session_out(s, now)  # idempotent
    _reject_final(s, "abandon")
    _close(db, s, SessionStatus.ABANDONED, now, {"reason": reason or "user"})
    await stats_repo.recompute_daily(db, user.id, [s.local_date])
    await db.commit()
    return to_session_out(s, now)


# --- Queries -----------------------------------------------------------------

async def get_session(db: AsyncSession, user: User, session_id: uuid.UUID) -> SessionDetailOut:
    s = await _get_owned(db, user, session_id)
    events = (
        await db.execute(
            select(SessionEvent).where(SessionEvent.session_id == s.id).order_by(SessionEvent.id)
        )
    ).scalars().all()
    return SessionDetailOut(
        **_session_fields(s, utcnow()),
        events=[SessionEventOut.model_validate(e) for e in events],
    )


async def get_open_session(db: AsyncSession, user: User) -> SessionOut | None:
    s = (
        await db.execute(
            select(SpeakingSession)
            .where(
                SpeakingSession.user_id == user.id,
                SpeakingSession.status.in_(OPEN_STATUSES),
            )
            .order_by(SpeakingSession.created_at.desc())
            .limit(1)
        )
    ).scalars().first()
    return to_session_out(s) if s else None


async def list_sessions(
    db: AsyncSession, user: User, *,
    status: SessionStatus | None = None,
    category: str | None = None,
    difficulty: Difficulty | None = None,
    challenge_type: ChallengeType | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    sort: str = "-created_at",
    page: int = 1,
    page_size: int = 20,
) -> Page[SessionOut]:
    if sort.lstrip("-") not in SORTABLE:
        raise UnprocessableError(
            "sort must be one of: " + ", ".join(sorted(SORTABLE)) + " (prefix '-' for descending)",
            code="invalid_sort",
        )
    if start_date and end_date and start_date > end_date:
        raise UnprocessableError(
            "start_date must be on or before end_date", code="invalid_date_range"
        )

    conds = [SpeakingSession.user_id == user.id]  # always scoped to the caller
    if status is not None:
        conds.append(SpeakingSession.status == status)
    if category:
        cats = await topics_repo.get_categories_by_slugs(db, [category.strip().lower()])
        if not cats:
            raise UnprocessableError(
                f"Unknown category: {category}", code="unknown_category"
            )
        conds.append(SpeakingSession.category_id == cats[0].id)
    if difficulty is not None:
        conds.append(SpeakingSession.difficulty == difficulty)
    if challenge_type is not None:
        conds.append(SpeakingSession.challenge_type == challenge_type)
    if start_date is not None:
        conds.append(SpeakingSession.local_date >= start_date)
    if end_date is not None:
        conds.append(SpeakingSession.local_date <= end_date)

    total = (
        await db.execute(select(func.count()).select_from(SpeakingSession).where(*conds))
    ).scalar_one()
    column = SORTABLE[sort.lstrip("-")]
    order = column.desc().nulls_last() if sort.startswith("-") else column.asc().nulls_last()
    rows = (
        await db.execute(
            select(SpeakingSession).where(*conds)
            .order_by(order, SpeakingSession.id)
            .offset((page - 1) * page_size).limit(page_size)
        )
    ).scalars().all()
    now = utcnow()
    return Page.build([to_session_out(s, now) for s in rows], total, page, page_size)
