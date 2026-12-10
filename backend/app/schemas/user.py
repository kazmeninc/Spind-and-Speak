import re
import uuid
from datetime import datetime
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import get_settings
from app.models.enums import Difficulty
from app.schemas.common import APIModel

USERNAME_RE = re.compile(r"^[a-z0-9_]{3,30}$")
LANGUAGE_RE = re.compile(r"^[a-z]{2,3}(-[A-Z]{2})?$")
RESERVED_USERNAMES = frozenset({"admin", "root", "me", "system", "support", "api", "null"})
_TIMEZONES = available_timezones()


def normalize_username(value: str) -> str:
    value = value.strip().lower()
    if not USERNAME_RE.match(value):
        raise ValueError(
            "Username must be 3-30 characters: letters, numbers and underscores only"
        )
    if value in RESERVED_USERNAMES:
        raise ValueError("This username is reserved")
    return value


def validate_display_name(value: str) -> str:
    value = " ".join(value.split())
    if not 1 <= len(value) <= 80:
        raise ValueError("Display name must be 1-80 characters")
    if any(ord(ch) < 32 for ch in value):
        raise ValueError("Display name contains invalid characters")
    return value


def validate_password_strength(value: str) -> str:
    if not 8 <= len(value) <= 128:
        raise ValueError("Password must be 8-128 characters")
    if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ValueError("Password must contain at least one letter and one number")
    return value


class UserOut(APIModel):
    id: uuid.UUID
    username: str
    email: str
    display_name: str
    avatar_url: str | None
    is_active: bool
    is_verified: bool
    created_at: datetime
    updated_at: datetime
    last_login_at: datetime | None


class UserUpdate(BaseModel):
    """Partial update: only the fields present in the body are changed."""

    model_config = ConfigDict(extra="forbid")

    username: str | None = None
    display_name: str | None = None
    avatar_url: str | None = Field(default=None, max_length=500)

    @field_validator("username")
    @classmethod
    def _username(cls, v: str | None) -> str | None:
        if v is None:
            raise ValueError("Username cannot be null")
        return normalize_username(v)

    @field_validator("display_name")
    @classmethod
    def _display_name(cls, v: str | None) -> str | None:
        if v is None:
            raise ValueError("Display name cannot be null")
        return validate_display_name(v)

    @field_validator("avatar_url")
    @classmethod
    def _avatar(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None  # null clears the avatar
        v = v.strip()
        # https only: blocks javascript:/data: URLs and mixed content.
        if not re.match(r"^https://[^\s/$.?#][^\s]*$", v):
            raise ValueError("Avatar URL must be a valid https:// URL")
        return v


class PreferencesOut(APIModel):
    preferred_language: str
    default_speaking_duration: int = Field(description="Seconds")
    default_difficulty: Difficulty | None = Field(description="null = no preference")
    preferred_categories: list[str] = Field(description="Category slugs")
    sound_enabled: bool
    daily_practice_goal: int = Field(description="Completed sessions per day")
    timezone: str
    updated_at: datetime


class PreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preferred_language: str | None = None
    default_speaking_duration: int | None = None
    default_difficulty: Difficulty | None = None
    preferred_categories: list[str] | None = Field(default=None, max_length=50)
    sound_enabled: bool | None = None
    daily_practice_goal: int | None = Field(default=None, ge=1, le=20)
    timezone: str | None = None

    @field_validator("preferred_language")
    @classmethod
    def _language(cls, v: str | None) -> str | None:
        if v is None:
            raise ValueError("Language cannot be null")
        if not LANGUAGE_RE.match(v):
            raise ValueError("Language must be a code such as 'en' or 'en-GB'")
        return v

    @field_validator("default_speaking_duration")
    @classmethod
    def _duration(cls, v: int | None) -> int | None:
        if v is None:
            raise ValueError("Duration cannot be null")
        s = get_settings()
        if not s.min_session_duration_seconds <= v <= s.max_session_duration_seconds:
            raise ValueError(
                f"Duration must be between {s.min_session_duration_seconds} and "
                f"{s.max_session_duration_seconds} seconds"
            )
        return v

    @field_validator("preferred_categories")
    @classmethod
    def _categories(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            raise ValueError("Preferred categories cannot be null (use [])")
        return list(dict.fromkeys(s.strip().lower() for s in v))  # de-dupe, keep order

    @field_validator("sound_enabled", "daily_practice_goal")
    @classmethod
    def _not_null(cls, v):
        if v is None:
            raise ValueError("Value cannot be null")
        return v

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, v: str | None) -> str | None:
        if v is None or v not in _TIMEZONES:
            raise ValueError("Timezone must be a valid IANA name such as 'Asia/Kolkata'")
        return v


class DeleteAccountRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)
