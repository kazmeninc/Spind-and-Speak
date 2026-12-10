from datetime import date, datetime

from pydantic import BaseModel, Field

from app.schemas.session import SessionOut
from app.schemas.user import UserOut


class DateRange(BaseModel):
    start: date | None
    end: date | None


class CategoryStat(BaseModel):
    category_id: int | None
    category_name: str
    total_sessions: int
    completed_sessions: int
    total_speaking_seconds: int
    share_of_sessions: float = Field(description="Fraction (0-1) of sessions in the range")


class StreakOut(BaseModel):
    current_streak: int = Field(
        description="Consecutive days with a completed session, ending today or yesterday"
    )
    longest_streak: int
    last_active_date: date | None
    practiced_today: bool
    today: date = Field(description="Today's date in the user's timezone")
    timezone: str


class DailyGoalOut(BaseModel):
    date: date
    goal: int = Field(description="Completed sessions targeted per day")
    completed: int
    remaining: int
    progress_percent: int = Field(description="0-100")
    goal_met: bool


class OverviewOut(BaseModel):
    range: DateRange
    total_sessions: int
    completed_sessions: int
    abandoned_sessions: int
    completion_rate: float = Field(description="completed / total (0-1); 0 when no sessions")
    total_speaking_seconds: int = Field(description="Sum over completed sessions")
    average_session_seconds: int = Field(description="Mean over completed sessions")
    topics_explored: int = Field(description="Distinct topics with at least one session")
    active_days: int = Field(description="Days with at least one completed session")
    favorite_categories: list[CategoryStat] = Field(description="Top categories by sessions")
    current_streak: int
    longest_streak: int


class PeriodStat(BaseModel):
    period_start: date
    period_end: date
    label: str
    total_sessions: int
    completed_sessions: int
    total_speaking_seconds: int
    topics_attempted: int
    active_days: int = Field(description="Days with at least one completed session")


class DailyStat(BaseModel):
    date: date
    total_sessions: int
    completed_sessions: int
    total_speaking_seconds: int
    topics_attempted: int
    goal: int
    goal_met: bool


class SeriesOut(BaseModel):
    range: DateRange
    timezone: str
    items: list


class DailySeriesOut(SeriesOut):
    items: list[DailyStat]


class PeriodSeriesOut(SeriesOut):
    items: list[PeriodStat]


class CategoryStatsOut(BaseModel):
    range: DateRange
    items: list[CategoryStat]


class AchievementOut(BaseModel):
    code: str
    name: str
    description: str
    icon: str | None
    metric: str
    threshold: int
    current_value: int
    progress_percent: int = Field(description="0-100")
    unlocked: bool
    unlocked_at: datetime | None


class AchievementsOut(BaseModel):
    unlocked_count: int
    total_count: int
    items: list[AchievementOut]


class DashboardOut(BaseModel):
    user: UserOut
    today: DailyGoalOut
    streak: StreakOut
    totals: OverviewOut
    last_7_days: list[DailyStat]
    active_session: SessionOut | None = Field(
        description="An unfinished session to resume, if any"
    )
    recent_sessions: list[SessionOut]
    achievements: AchievementsOut
