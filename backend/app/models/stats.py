import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Integer, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UserDailyStats(Base):
    """Per-user, per-day rollup of speaking_sessions.

    Rows are never incremented in place: each write recomputes the whole day
    from the session table inside the same transaction as the session change,
    so the rollup cannot drift or double-count.
    """

    __tablename__ = "user_daily_stats"
    __table_args__ = (
        UniqueConstraint("user_id", "date", name="uq_user_daily_stats_user_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    date: Mapped[date] = mapped_column(Date)  # the user's local calendar day
    total_sessions: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    completed_sessions: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    total_speaking_seconds: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    topics_attempted: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
