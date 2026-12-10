"""Domain enumerations.

String values deliberately match the deployed frontend vocabulary
(src/types.ts) so the API is drop-in compatible.
"""
import enum

from sqlalchemy import Enum as SAEnum


class Difficulty(str, enum.Enum):
    EASY = "Easy"
    MEDIUM = "Medium"
    HARD = "Hard"
    WILDCARD = "Wildcard"


class ChallengeType(str, enum.Enum):
    """Challenge type (the frontend calls this the "speaking lens").

    Persuade  = defend your position
    Debate    = take a side / oppose the statement
    Storytell = storytelling
    Analyze   = explain a concept
    Reframe   = hypothetical scenario / flip the lens
    Inspire   = open, motivational discussion
    """

    PERSUADE = "Persuade"
    ANALYZE = "Analyze"
    STORYTELL = "Storytell"
    DEBATE = "Debate"
    INSPIRE = "Inspire"
    REFRAME = "Reframe"


class SessionStatus(str, enum.Enum):
    CREATED = "CREATED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    ABANDONED = "ABANDONED"


class SessionEventType(str, enum.Enum):
    CREATED = "created"
    STARTED = "started"
    PAUSED = "paused"
    RESUMED = "resumed"
    COMPLETED = "completed"
    ABANDONED = "abandoned"


def enum_type(enum_cls: type[enum.Enum], name: str) -> SAEnum:
    """VARCHAR + CHECK constraint (not a native PG enum, so adding a value is
    a cheap constraint swap instead of ALTER TYPE)."""
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        length=20,
        create_constraint=True,
        values_callable=lambda e: [m.value for m in e],
    )
