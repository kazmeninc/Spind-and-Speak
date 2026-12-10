"""Pure streak arithmetic over calendar dates (no I/O, trivially testable)."""
from collections.abc import Iterable
from datetime import date, timedelta

ONE_DAY = timedelta(days=1)


def longest_streak(active_dates: Iterable[date]) -> int:
    """Longest run of consecutive calendar days in `active_dates`."""
    best = run = 0
    previous: date | None = None
    for day in sorted(set(active_dates)):
        run = run + 1 if previous is not None and day - previous == ONE_DAY else 1
        best = max(best, run)
        previous = day
    return best


def current_streak(active_dates: Iterable[date], today: date) -> int:
    """Consecutive active days ending today, or ending yesterday if the user
    has not practised yet today (the streak is still alive until midnight)."""
    days = set(active_dates)
    cursor = today if today in days else today - ONE_DAY
    streak = 0
    while cursor in days:
        streak += 1
        cursor -= ONE_DAY
    return streak
