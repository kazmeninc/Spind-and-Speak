import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import ChallengeType, Difficulty, SessionEventType, SessionStatus, enum_type


class SpeakingSession(Base):
    """One practice attempt.

    Future analysis modules (transcripts, pace, filler words, AI feedback)
    attach to a session through their own tables keyed on `speaking_sessions.id`;
    this table intentionally carries no analysis or audio columns.
    """

    __tablename__ = "speaking_sessions"
    __table_args__ = (
        CheckConstraint("selected_duration_seconds > 0", name="selected_duration_positive"),
        CheckConstraint(
            "actual_duration_seconds IS NULL OR actual_duration_seconds >= 0",
            name="actual_duration_non_negative",
        ),
        Index("ix_speaking_sessions_user_created", "user_id", "created_at"),
        Index("ix_speaking_sessions_user_local_date", "user_id", "local_date"),
        # Fast lookup of a user's open session (resume after a browser refresh).
        Index(
            "ix_speaking_sessions_user_open", "user_id",
            postgresql_where=text("session_status IN ('CREATED', 'IN_PROGRESS')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("topics.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status: Mapped[SessionStatus] = mapped_column(
        "session_status", enum_type(SessionStatus, "session_status"),
        default=SessionStatus.CREATED,
    )
    selected_duration_seconds: Mapped[int] = mapped_column(Integer)
    actual_duration_seconds: Mapped[int | None] = mapped_column(Integer)

    # Server-side active-time accounting across pause/resume cycles.
    accumulated_active_seconds: Mapped[float] = mapped_column(
        default=0.0, server_default="0"
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_resumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # or abandoned

    # Calendar day (in the user's timezone at creation) this session counts toward.
    local_date: Mapped[date] = mapped_column(Date)

    # Snapshot of the topic so history survives later topic edits/removal.
    topic_title: Mapped[str] = mapped_column(Text)
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    category_name: Mapped[str] = mapped_column(String(80))
    difficulty: Mapped[Difficulty] = mapped_column(enum_type(Difficulty, "difficulty"))
    challenge_type: Mapped[ChallengeType] = mapped_column(
        enum_type(ChallengeType, "challenge_type")
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    events: Mapped[list["SessionEvent"]] = relationship(
        back_populates="session", cascade="all, delete-orphan", passive_deletes=True,
        order_by="SessionEvent.id", lazy="raise",
    )


class SessionEvent(Base):
    """Coarse lifecycle events only (never one row per timer tick)."""

    __tablename__ = "session_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("speaking_sessions.id", ondelete="CASCADE"), index=True
    )
    event_type: Mapped[SessionEventType] = mapped_column(
        enum_type(SessionEventType, "event_type")
    )
    event_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Column is named "metadata"; the attribute differs because SQLAlchemy
    # reserves `metadata` on declarative classes.
    event_metadata: Mapped[dict | None] = mapped_column("metadata", JSONB, nullable=True)

    session: Mapped[SpeakingSession] = relationship(back_populates="events")
