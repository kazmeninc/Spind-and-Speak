"""Aggregation, streaks, timezone boundaries, achievements, dashboard."""
import uuid
from datetime import date

from sqlalchemy import text

from app.repositories import stats as stats_repo
from app.services import achievements as achievements_service
from app.utils.streaks import current_streak, longest_streak
from tests.conftest import API, run_session, utc

STATS = f"{API}/statistics"


async def _get(client, account, path, **params) -> dict:
    resp = await client.get(f"{STATS}/{path}", headers=account.headers, params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _practice(client, account, topics, clock, day: date, *, n=1, seconds=60, offset=0):
    """Complete `n` sessions at noon UTC on `day`."""
    for i in range(n):
        clock.set(utc(day.year, day.month, day.day, 12, i))
        await run_session(
            client, account, topics[offset + i]["id"], clock, speak_seconds=seconds)


# --- Pure streak arithmetic ---

def test_streak_functions():
    d = date
    assert longest_streak([]) == 0 and current_streak([], d(2026, 1, 10)) == 0
    days = [d(2026, 1, 1), d(2026, 1, 2), d(2026, 1, 3), d(2026, 1, 7), d(2026, 1, 8)]
    assert longest_streak(days) == 3
    assert longest_streak(reversed(days + days)) == 3            # order/duplicates irrelevant
    assert current_streak(days, d(2026, 1, 8)) == 2              # practised today
    assert current_streak(days, d(2026, 1, 9)) == 2              # alive until end of today
    assert current_streak(days, d(2026, 1, 10)) == 0             # missed a full day
    assert longest_streak([d(2025, 12, 31), d(2026, 1, 1)]) == 2  # across a year boundary
    assert longest_streak([d(2024, 2, 28), d(2024, 2, 29), d(2024, 3, 1)]) == 3  # leap day


# --- Aggregation ---

async def test_empty_statistics(client, user):
    overview = await _get(client, user, "overview")
    assert overview["total_sessions"] == overview["completed_sessions"] == 0
    assert overview["total_speaking_seconds"] == overview["average_session_seconds"] == 0
    assert overview["completion_rate"] == 0 and overview["favorite_categories"] == []
    streaks = await _get(client, user, "streaks")
    assert streaks["current_streak"] == streaks["longest_streak"] == 0
    assert streaks["last_active_date"] is None and streaks["practiced_today"] is False
    assert len((await _get(client, user, "daily"))["items"]) == 30
    assert all(d["total_sessions"] == 0 for d in (await _get(client, user, "daily"))["items"])


async def test_overview_reflects_real_sessions(client, user, topics, clock):
    by_cat = {}
    for t in topics:
        by_cat.setdefault(t["category"]["name"], []).append(t)
    clock.set(utc(2026, 4, 6, 10))
    await run_session(client, user, by_cat["Science"][0]["id"], clock, speak_seconds=100, selected=300)
    await run_session(client, user, by_cat["Science"][1]["id"], clock, speak_seconds=50, selected=300)
    await run_session(client, user, by_cat["Philosophy"][0]["id"], clock, speak_seconds=30, selected=300)
    await run_session(client, user, by_cat["Humor & Fun"][0]["id"], clock, finish="abandon")
    # The same topic practised twice counts as one topic explored.
    await run_session(client, user, by_cat["Science"][0]["id"], clock, speak_seconds=20, selected=300)

    o = await _get(client, user, "overview")
    assert o["total_sessions"] == 5
    assert o["completed_sessions"] == 4 and o["abandoned_sessions"] == 1
    assert o["completion_rate"] == 0.8
    assert o["total_speaking_seconds"] == 200           # 100 + 50 + 30 + 20, abandoned excluded
    assert o["average_session_seconds"] == 50
    assert o["topics_explored"] == 4
    assert o["active_days"] == 1
    top = o["favorite_categories"]
    assert top[0]["category_name"] == "Science" and top[0]["total_sessions"] == 3
    assert top[0]["total_speaking_seconds"] == 170 and top[0]["share_of_sessions"] == 0.6
    assert len(top) == 3

    cats = (await _get(client, user, "categories"))["items"]
    assert sum(c["total_sessions"] for c in cats) == 5
    assert abs(sum(c["share_of_sessions"] for c in cats) - 1.0) < 0.001


async def test_daily_rollup_matches_raw_sessions_and_never_double_counts(
    client, user, topics, clock, db
):
    clock.set(utc(2026, 4, 6, 10))
    done = await run_session(client, user, topics[0]["id"], clock, speak_seconds=45)
    sid = done["id"]
    # Hammer every endpoint again: retries must not move any number.
    for action in ("complete", "complete", "start", "pause", "resume", "abandon"):
        resp = await client.post(f"{API}/sessions/{sid}/{action}", headers=user.headers)
        assert resp.status_code == 409
    await run_session(client, user, topics[1]["id"], clock, speak_seconds=15)

    rollup = (await db.execute(text(
        "SELECT total_sessions, completed_sessions, total_speaking_seconds, topics_attempted "
        "FROM user_daily_stats"))).one()
    raw = (await db.execute(text(
        "SELECT count(*), count(*) FILTER (WHERE session_status = 'COMPLETED'), "
        "coalesce(sum(actual_duration_seconds) FILTER (WHERE session_status = 'COMPLETED'), 0), "
        "count(DISTINCT topic_id) FROM speaking_sessions"))).one()
    assert tuple(rollup) == tuple(raw) == (2, 2, 60, 2)

    # Recomputing the rollup is idempotent.
    await stats_repo.recompute_daily(db, uuid.UUID(user.id), [date(2026, 4, 6)] * 3)
    await db.commit()
    again = (await db.execute(text(
        "SELECT total_sessions, completed_sessions, total_speaking_seconds, topics_attempted "
        "FROM user_daily_stats"))).all()
    assert [tuple(r) for r in again] == [(2, 2, 60, 2)]


async def test_daily_weekly_monthly_series_are_consistent(client, user, topics, clock):
    # Mon 30 Mar, Sun 5 Apr (same ISO week), Mon 6 Apr, Thu 30 Apr 2026.
    await _practice(client, user, topics, clock, date(2026, 3, 30), n=2, seconds=30)
    await _practice(client, user, topics, clock, date(2026, 4, 5), n=1, seconds=40, offset=2)
    await _practice(client, user, topics, clock, date(2026, 4, 6), n=1, seconds=50, offset=3)
    await _practice(client, user, topics, clock, date(2026, 4, 30), n=3, seconds=10, offset=4)
    clock.set(utc(2026, 4, 30, 18))
    rng = {"start_date": "2026-03-30", "end_date": "2026-04-30"}

    daily = await _get(client, user, "daily", **rng)
    assert len(daily["items"]) == 32                       # zero-filled, inclusive
    by_day = {d["date"]: d for d in daily["items"]}
    assert by_day["2026-03-30"]["completed_sessions"] == 2
    assert by_day["2026-03-30"]["total_speaking_seconds"] == 60
    assert by_day["2026-03-31"]["total_sessions"] == 0
    assert by_day["2026-04-30"]["topics_attempted"] == 3

    weekly = await _get(client, user, "weekly", **rng)
    weeks = {w["label"]: w for w in weekly["items"]}
    assert list(weeks) == ["2026-W14", "2026-W15", "2026-W16", "2026-W17", "2026-W18"]
    assert weeks["2026-W14"]["completed_sessions"] == 3    # Mon 30 Mar + Sun 5 Apr
    assert weeks["2026-W14"]["active_days"] == 2
    assert weeks["2026-W14"]["period_start"] == "2026-03-30"
    assert weeks["2026-W14"]["period_end"] == "2026-04-05"
    assert weeks["2026-W15"]["completed_sessions"] == 1
    assert weeks["2026-W16"]["total_sessions"] == 0
    assert weeks["2026-W18"]["period_end"] == "2026-04-30"  # clipped to the range

    monthly = await _get(client, user, "monthly", **rng)
    months = {m["label"]: m for m in monthly["items"]}
    assert list(months) == ["2026-03", "2026-04"]
    assert months["2026-03"]["completed_sessions"] == 2
    assert months["2026-04"]["completed_sessions"] == 5
    assert months["2026-04"]["total_speaking_seconds"] == 40 + 50 + 30
    assert months["2026-04"]["active_days"] == 3

    # Every view adds up to the same totals.
    overview = await _get(client, user, "overview", **rng)
    for series in (daily, weekly, monthly):
        assert sum(i["completed_sessions"] for i in series["items"]) == 7
        assert sum(i["total_speaking_seconds"] for i in series["items"]) == \
            overview["total_speaking_seconds"] == 180
    assert overview["completed_sessions"] == 7 and overview["active_days"] == 4


async def test_date_range_filtering_and_validation(client, user, topics, clock):
    await _practice(client, user, topics, clock, date(2026, 1, 10), seconds=30)
    await _practice(client, user, topics, clock, date(2026, 2, 10), seconds=60, offset=1)

    january = await _get(client, user, "overview", start_date="2026-01-01", end_date="2026-01-31")
    assert january["completed_sessions"] == 1 and january["total_speaking_seconds"] == 30
    assert january["range"] == {"start": "2026-01-01", "end": "2026-01-31"}
    since_feb = await _get(client, user, "overview", start_date="2026-02-01")
    assert since_feb["total_speaking_seconds"] == 60
    assert (await _get(client, user, "overview"))["total_speaking_seconds"] == 90
    cats = await _get(client, user, "categories", start_date="2026-03-01")
    assert cats["items"] == []

    bad = [
        ("overview", {"start_date": "2026-02-01", "end_date": "2026-01-01"}),
        ("daily", {"start_date": "2020-01-01", "end_date": "2026-01-01"}),   # > 366 days
        ("daily", {"start_date": "01/02/2026"}),
        ("weekly", {"end_date": "not-a-date"}),
        ("monthly", {"start_date": "2026-13-01"}),
    ]
    for path, params in bad:
        resp = await client.get(f"{STATS}/{path}", headers=user.headers, params=params)
        assert resp.status_code == 422, (path, params)


# --- Streaks ---

async def test_streaks_across_days(client, user, topics, clock):
    for i, day in enumerate([date(2026, 6, 1), date(2026, 6, 2), date(2026, 6, 3)]):
        await _practice(client, user, topics, clock, day, offset=i)
    clock.set(utc(2026, 6, 3, 20))
    s = await _get(client, user, "streaks")
    assert (s["current_streak"], s["longest_streak"]) == (3, 3)
    assert s["practiced_today"] is True and s["last_active_date"] == "2026-06-03"

    clock.set(utc(2026, 6, 4, 9))            # next morning: streak still alive
    s = await _get(client, user, "streaks")
    assert s["current_streak"] == 3 and s["practiced_today"] is False

    clock.set(utc(2026, 6, 5, 9))            # a full day missed: streak broken
    s = await _get(client, user, "streaks")
    assert (s["current_streak"], s["longest_streak"]) == (0, 3)

    await _practice(client, user, topics, clock, date(2026, 6, 5), offset=5)
    await _practice(client, user, topics, clock, date(2026, 6, 6), offset=6)
    s = await _get(client, user, "streaks")
    assert (s["current_streak"], s["longest_streak"]) == (2, 3)


async def test_abandoned_sessions_do_not_extend_a_streak(client, user, topics, clock):
    await _practice(client, user, topics, clock, date(2026, 6, 1))
    clock.set(utc(2026, 6, 2))
    await run_session(client, user, topics[1]["id"], clock, finish="abandon")
    s = await _get(client, user, "streaks")
    assert s["current_streak"] == 1 and s["last_active_date"] == "2026-06-01"
    assert s["practiced_today"] is False


async def test_timezone_decides_which_day_a_session_belongs_to(
    client, make_user, topics, clock
):
    """19:00 UTC on 1 Jan is already 2 Jan in Kolkata and still 1 Jan in LA."""
    kolkata, los_angeles = await make_user("kolkata"), await make_user("losangeles")
    for account, tz in ((kolkata, "Asia/Kolkata"), (los_angeles, "America/Los_Angeles")):
        resp = await client.patch(
            f"{API}/users/me/preferences", headers=account.headers, json={"timezone": tz})
        assert resp.status_code == 200

    clock.set(utc(2026, 1, 1, 19, 0))
    k = await run_session(client, kolkata, topics[0]["id"], clock)
    clock.set(utc(2026, 1, 1, 19, 0))
    la = await run_session(client, los_angeles, topics[0]["id"], clock)
    assert k["local_date"] == "2026-01-02"
    assert la["local_date"] == "2026-01-01"

    k_day = await _get(client, kolkata, "daily", start_date="2026-01-01", end_date="2026-01-02")
    assert [d["completed_sessions"] for d in k_day["items"]] == [0, 1]
    assert k_day["timezone"] == "Asia/Kolkata"
    la_day = await _get(client, los_angeles, "daily", start_date="2026-01-01", end_date="2026-01-02")
    assert [d["completed_sessions"] for d in la_day["items"]] == [1, 0]


async def test_streak_uses_local_midnight_not_utc_midnight(client, user, topics, clock):
    await client.patch(
        f"{API}/users/me/preferences", headers=user.headers, json={"timezone": "Asia/Kolkata"})
    # Two sessions 40 minutes apart in UTC, on the SAME UTC day (10 Mar)...
    clock.set(utc(2026, 3, 10, 18, 10))      # 23:40 on 10 Mar in Kolkata
    await run_session(client, user, topics[0]["id"], clock)
    clock.set(utc(2026, 3, 10, 18, 50))      # 00:20 on 11 Mar in Kolkata
    await run_session(client, user, topics[1]["id"], clock)

    # ...are two consecutive local days: a 2-day streak.
    s = await _get(client, user, "streaks")
    assert (s["current_streak"], s["longest_streak"]) == (2, 2)
    assert s["today"] == "2026-03-11" and s["timezone"] == "Asia/Kolkata"

    # 18:29 UTC on 11 Mar is still 11 Mar locally; 18:31 UTC is 12 Mar.
    clock.set(utc(2026, 3, 11, 18, 29))
    assert (await _get(client, user, "streaks"))["practiced_today"] is True
    clock.set(utc(2026, 3, 11, 18, 31))
    s = await _get(client, user, "streaks")
    assert s["today"] == "2026-03-12" and s["practiced_today"] is False
    assert s["current_streak"] == 2          # alive through the 12th


async def test_daily_goal_progress(client, user, topics, clock):
    await client.patch(
        f"{API}/users/me/preferences", headers=user.headers, json={"daily_practice_goal": 3})
    await _practice(client, user, topics, clock, date(2026, 7, 1), n=2)
    today = (await client.get(f"{API}/dashboard", headers=user.headers)).json()["today"]
    assert today == {"date": "2026-07-01", "goal": 3, "completed": 2, "remaining": 1,
                     "progress_percent": 66, "goal_met": False}
    await _practice(client, user, topics, clock, date(2026, 7, 1), n=2, offset=2)
    today = (await client.get(f"{API}/dashboard", headers=user.headers)).json()["today"]
    assert today["completed"] == 4 and today["goal_met"] is True
    assert today["progress_percent"] == 100 and today["remaining"] == 0
    day = (await _get(client, user, "daily", start_date="2026-07-01", end_date="2026-07-01"))
    assert day["items"][0]["goal"] == 3 and day["items"][0]["goal_met"] is True


# --- Achievements ---

async def _achievements(client, account) -> dict:
    data = await _get(client, account, "achievements")
    return {a["code"]: a for a in data["items"]} | {"_meta": data}


async def test_achievements_start_locked(client, user):
    a = await _achievements(client, user)
    assert a["_meta"]["unlocked_count"] == 0 and a["_meta"]["total_count"] >= 6
    for code in ("first_spin", "first_completed_session", "five_sessions_completed",
                 "seven_day_streak", "fifty_topics_explored", "consistent_speaker"):
        assert a[code]["unlocked"] is False and a[code]["unlocked_at"] is None
        assert a[code]["progress_percent"] == 0


async def test_first_spin_unlocks_on_first_random_topic(client, user):
    first = (await client.get(f"{API}/topics/random", headers=user.headers)).json()
    assert [a["code"] for a in first["newly_unlocked_achievements"]] == ["first_spin"]
    second = (await client.get(f"{API}/topics/random", headers=user.headers)).json()
    assert second["newly_unlocked_achievements"] == []      # reported exactly once
    a = await _achievements(client, user)
    assert a["first_spin"]["unlocked"] is True and a["first_spin"]["unlocked_at"]
    assert a["ten_topics_explored"]["current_value"] == 2
    assert a["ten_topics_explored"]["progress_percent"] == 20


async def test_session_achievements_unlock_at_their_thresholds(client, user, topics, clock):
    clock.set(utc(2026, 8, 1))
    first = await run_session(client, user, topics[0]["id"], clock)
    assert "first_completed_session" in [a["code"] for a in first["newly_unlocked_achievements"]]

    for i in range(1, 4):
        result = await run_session(client, user, topics[i]["id"], clock)
        assert "five_sessions_completed" not in [
            a["code"] for a in result["newly_unlocked_achievements"]]
    a = await _achievements(client, user)
    assert a["five_sessions_completed"]["unlocked"] is False
    assert a["five_sessions_completed"]["current_value"] == 4
    assert a["five_sessions_completed"]["progress_percent"] == 80

    fifth = await run_session(client, user, topics[4]["id"], clock)
    assert [a["code"] for a in fifth["newly_unlocked_achievements"]] == ["five_sessions_completed"]
    sixth = await run_session(client, user, topics[5]["id"], clock)
    assert sixth["newly_unlocked_achievements"] == []
    a = await _achievements(client, user)
    assert a["five_sessions_completed"]["unlocked"] is True
    assert a["_meta"]["unlocked_count"] == 3    # first_spin, first_completed, five_sessions


async def test_abandoned_sessions_do_not_unlock_completion_achievements(
    client, user, topics, clock
):
    clock.set(utc(2026, 8, 1))
    await run_session(client, user, topics[0]["id"], clock, finish="abandon")
    a = await _achievements(client, user)
    assert a["first_completed_session"]["unlocked"] is False
    assert a["first_spin"]["unlocked"] is True   # choosing a topic counts as a spin


async def test_streak_achievements(client, user, topics, clock):
    unlocked = []
    for i in range(7):
        clock.set(utc(2026, 9, 1 + i))
        result = await run_session(client, user, topics[i]["id"], clock)
        unlocked.append([a["code"] for a in result["newly_unlocked_achievements"]])
    assert "three_day_streak" in unlocked[2] and "three_day_streak" not in unlocked[1]
    assert "seven_day_streak" in unlocked[6] and "seven_day_streak" not in unlocked[5]
    a = await _achievements(client, user)
    assert a["seven_day_streak"]["unlocked"] is True
    assert a["thirty_day_streak"]["unlocked"] is False
    assert a["thirty_day_streak"]["current_value"] == 7
    # Unlocks are permanent even after the streak is broken.
    clock.set(utc(2026, 10, 1))
    assert (await _achievements(client, user))["seven_day_streak"]["unlocked"] is True


async def test_topics_explored_achievement(client, user):
    codes = []
    for _ in range(10):
        r = (await client.get(f"{API}/topics/random", headers=user.headers)).json()
        codes.append([a["code"] for a in r["newly_unlocked_achievements"]])
    assert "ten_topics_explored" in codes[9]
    assert all("ten_topics_explored" not in c for c in codes[:9])


async def test_achievement_unlocking_is_idempotent(client, user, topics, clock, db):
    clock.set(utc(2026, 8, 1))
    await run_session(client, user, topics[0]["id"], clock)
    before = (await db.execute(text("SELECT count(*) FROM user_achievements"))).scalar_one()
    assert before == 2
    for _ in range(3):  # re-evaluating grants nothing new and creates no duplicates
        assert await achievements_service.evaluate(db, uuid.UUID(user.id)) == []
        await db.commit()
    after = (await db.execute(text("SELECT count(*) FROM user_achievements"))).scalar_one()
    assert after == before
    first = (await db.execute(text("SELECT min(unlocked_at), max(unlocked_at) FROM user_achievements"))).one()
    assert first[0] is not None


# --- Dashboard & isolation ---

async def test_dashboard(client, user, topics, clock):
    await _practice(client, user, topics, clock, date(2026, 5, 4), n=2, seconds=30)
    await _practice(client, user, topics, clock, date(2026, 5, 5), n=1, seconds=90, offset=2)
    resp = await client.get(f"{API}/dashboard", headers=user.headers)
    assert resp.status_code == 200
    d = resp.json()
    assert d["user"]["id"] == user.id
    assert d["today"]["date"] == "2026-05-05" and d["today"]["goal_met"] is True
    assert d["streak"]["current_streak"] == 2
    assert d["totals"]["completed_sessions"] == 3
    assert d["totals"]["total_speaking_seconds"] == 150
    assert [x["date"] for x in d["last_7_days"]][-1] == "2026-05-05"
    assert len(d["last_7_days"]) == 7
    assert sum(x["completed_sessions"] for x in d["last_7_days"]) == 3
    assert d["active_session"] is None
    assert len(d["recent_sessions"]) == 3
    assert d["recent_sessions"][0]["actual_duration_seconds"] == 90
    assert d["achievements"]["unlocked_count"] >= 2
    assert (await client.get(f"{API}/dashboard")).status_code == 401


async def test_statistics_are_isolated_per_user(client, user, other_user, topics, clock):
    await _practice(client, user, topics, clock, date(2026, 5, 4), n=3)
    for path in ("overview", "daily", "weekly", "monthly", "categories", "streaks"):
        assert (await client.get(f"{STATS}/{path}")).status_code == 401, path
    mine = await _get(client, user, "overview")
    theirs = await _get(client, other_user, "overview")
    assert mine["completed_sessions"] == 3
    assert theirs["total_sessions"] == 0 and theirs["total_speaking_seconds"] == 0
    assert (await _get(client, other_user, "streaks"))["longest_streak"] == 0
    assert (await _get(client, other_user, "categories"))["items"] == []
    assert (await _get(client, other_user, "achievements"))["unlocked_count"] == 0
    dash = (await client.get(f"{API}/dashboard", headers=other_user.headers)).json()
    assert dash["recent_sessions"] == [] and dash["totals"]["total_sessions"] == 0
