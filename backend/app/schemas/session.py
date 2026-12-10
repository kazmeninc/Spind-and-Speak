import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import get_settings
from app.models.enums import ChallengeType, Difficulty, SessionEventType, SessionStatus
from app.schemas.common import APIModel
from app.schemas.topic import AchievementUnlock


class SessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic_id: uuid.UUID
    selected_duration_seconds: int = Field(description="Planned speaking time in seconds")

    @field_validator("selected_duration_seconds")
    @classmethod
    def _duration(cls, v: int) -> int:
        s = get_settings()
        if not s.min_session_duration_seconds <= v <= s.max_session_duration_seconds:
            raise ValueError(
                f"Duration must be between {s.min_session_duration_seconds} and "
                f"{s.max_session_duration_seconds} seconds"
            )
        return v


class SessionCompleteRequest(BaseModel):
    """Optional body for /complete. The client value is recorded for
    diagnostics only; the stored duration always comes from server timestamps."""

    model_config = ConfigDict(extra="forbid")

    client_reported_duration_seconds: int | None = Field(default=None, ge=0, le=86_400)


class SessionAbandonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=100)


class SessionOut(APIModel):
    id: uuid.UUID
    status: SessionStatus
    topic_id: uuid.UUID | None = Field(description="null if the topic was later removed")
    topic_title: str = Field(description="Snapshot taken when the session was created")
    category_id: int | None
    category_name: str
    difficulty: Difficulty
    challenge_type: ChallengeType
    selected_duration_seconds: int
    actual_duration_seconds: int | None = Field(
        description="Server-measured active speaking time; set when the session ends"
    )
    is_paused: bool
    elapsed_active_seconds: int = Field(
        description="Server-measured active time so far (excludes pauses)"
    )
    remaining_seconds: int = Field(
        description="selected_duration_seconds - elapsed_active_seconds, floored at 0. "
        "Use it to restore the timer after a page refresh."
    )
    local_date: date = Field(description="Calendar day this session counts toward")
    started_at: datetime | None
    completed_at: datetime | None = Field(description="When the session ended")
    created_at: datetime
    server_time: datetime


class SessionEventOut(APIModel):
    id: int
    event_type: SessionEventType
    event_timestamp: datetime
    metadata: dict | None = Field(default=None, validation_alias="event_metadata")


class SessionDetailOut(SessionOut):
    events: list[SessionEventOut] = []


class SessionResultOut(SessionOut):
    """Returned by /complete: the final session plus anything it unlocked."""

    newly_unlocked_achievements: list[AchievementUnlock] = []
