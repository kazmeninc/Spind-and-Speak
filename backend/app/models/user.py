import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import Difficulty, enum_type


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Stored lower-cased, so the unique indexes are case-insensitive in effect.
    username: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(80))
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    is_verified: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    # Bumped on logout-all / password change: invalidates outstanding access tokens.
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    preferences: Mapped["UserPreferences"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan",
        passive_deletes=True,
    )


class UserPreferences(Base, TimestampMixin):
    __tablename__ = "user_preferences"
    __table_args__ = (
        CheckConstraint("default_speaking_duration > 0", name="duration_positive"),
        CheckConstraint("daily_practice_goal > 0", name="goal_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    preferred_language: Mapped[str] = mapped_column(
        String(10), default="en", server_default="en"
    )
    default_speaking_duration: Mapped[int] = mapped_column(
        Integer, default=120, server_default="120"
    )  # seconds
    # NULL = no preference (the frontend's "ALL").
    default_difficulty: Mapped[Difficulty | None] = mapped_column(
        enum_type(Difficulty, "default_difficulty"), nullable=True
    )
    # List of category slugs; validated against the categories table on write.
    preferred_categories: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    sound_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    daily_practice_goal: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1"
    )  # completed sessions per day
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", server_default="UTC")

    user: Mapped[User] = relationship(back_populates="preferences")


class RefreshToken(Base):
    """Opaque refresh tokens. Only a SHA-256 digest of the token is stored."""

    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # token identifier
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64))
    # All tokens descended from one login share a family; reuse revokes the family.
    family_id: Mapped[str] = mapped_column(String(32), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
