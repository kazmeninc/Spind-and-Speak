"""Single source of server time.

All business logic reads time through `utcnow()` so that tests can control
the clock deterministically (durations, streaks, timezone boundaries).
"""
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _system_now() -> datetime:
    return datetime.now(timezone.utc)


# Indirection point: tests replace this to control time.
_now_provider = _system_now


def utcnow() -> datetime:
    return _now_provider()


def safe_zone(tz_name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def local_date(moment: datetime, tz_name: str | None) -> date:
    """Calendar date of `moment` in the given IANA timezone."""
    return moment.astimezone(safe_zone(tz_name)).date()
