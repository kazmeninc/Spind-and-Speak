import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import ChallengeType, Difficulty
from app.schemas.common import APIModel


class AchievementUnlock(BaseModel):
    code: str
    name: str
    description: str
    icon: str | None


class CategoryRef(APIModel):
    id: int
    name: str
    slug: str


class CategoryOut(CategoryRef):
    description: str | None
    icon: str | None
    display_order: int
    topic_count: int = Field(description="Number of active topics in this category")


class TopicOut(APIModel):
    id: uuid.UUID
    slug: str = Field(description="Stable human-readable key, e.g. 'tech-01'")
    title: str = Field(description="The speaking prompt")
    description: str | None
    category: CategoryRef
    difficulty: Difficulty
    challenge_type: ChallengeType
    is_favorite: bool | None = Field(
        default=None, description="null for guests; true/false when authenticated"
    )


class RandomTopicOut(BaseModel):
    topic: TopicOut
    pool_size: int = Field(description="Active topics matching the requested filters")
    history_reset: bool = Field(
        description="true when every matching topic had already been seen, so the "
        "no-repeat window was relaxed for this pick"
    )
    recorded: bool = Field(
        description="true when the pick was saved to the user's history "
        "(authenticated requests only)"
    )
    newly_unlocked_achievements: list[AchievementUnlock] = []


class TopicHistoryItem(BaseModel):
    id: int
    selected_at: datetime
    session_id: uuid.UUID | None
    topic: TopicOut


class FavoriteOut(BaseModel):
    favorited_at: datetime
    topic: TopicOut


class FavoriteStatus(BaseModel):
    topic_id: uuid.UUID
    is_favorite: bool
