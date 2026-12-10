"""Speaking-session lifecycle: transitions, timing, idempotency, ownership."""
import asyncio
import uuid

from sqlalchemy import text

from tests.conftest import API, run_session, utc

SESSIONS = f"{API}/sessions"


async def _create(client, account, topic_id, selected=120, expect=201) -> dict:
    resp = await client.post(SESSIONS, headers=account.headers, json={
        "topic_id": topic_id, "selected_duration_seconds": selected})
    assert resp.status_code == expect, resp.text
    return resp.json()


async def _act(client, account, session_id, action, expect=200, json=None) -> dict:
    resp = await client.post(
        f"{SESSIONS}/{session_id}/{action}", headers=account.headers, json=json)
    assert resp.status_code == expect, f"{action}: {resp.status_code} {resp.text}"
    return resp.json()


# --- Create ---

async def test_create_session_snapshots_the_topic(client, user, topics, clock, db):
    clock.set(utc(2026, 3, 10, 9, 30))
    topic = topics[0]
    s = await _create(client, user, topic["id"], selected=180)
    assert s["status"] == "CREATED"
    assert s["topic_id"] == topic["id"] and s["topic_title"] == topic["title"]
    assert s["category_name"] == topic["category"]["name"]
    assert s["difficulty"] == topic["difficulty"]
    assert s["challenge_type"] == topic["challenge_type"]
    assert s["selected_duration_seconds"] == 180 and s["remaining_seconds"] == 180
    assert s["actual_duration_seconds"] is None and s["started_at"] is None
    assert s["local_date"] == "2026-03-10"

    # Editing (or retiring) the topic later does not rewrite history.
    await db.execute(text("UPDATE topics SET title = 'EDITED', is_active = false WHERE id = :id"),
                     {"id": topic["id"]})
    await db.commit()
    again = (await client.get(f"{SESSIONS}/{s['id']}", headers=user.headers)).json()
    assert again["topic_title"] == topic["title"]
    await db.execute(text("UPDATE topics SET title = :t WHERE id = :id"),
                     {"t": topic["title"], "id": topic["id"]})
    await db.commit()


async def test_create_session_validation(client, user, topics):
    tid = topics[0]["id"]
    bad_bodies = [
        {"topic_id": tid, "selected_duration_seconds": 29},       # below minimum
        {"topic_id": tid, "selected_duration_seconds": 1801},     # above maximum
        {"topic_id": tid, "selected_duration_seconds": -60},
        {"topic_id": tid, "selected_duration_seconds": "long"},
        {"topic_id": tid},
        {"topic_id": "nope", "selected_duration_seconds": 60},
        {"selected_duration_seconds": 60},
        # Clients cannot inject server-owned fields.
        {"topic_id": tid, "selected_duration_seconds": 60, "actual_duration_seconds": 999},
        {"topic_id": tid, "selected_duration_seconds": 60, "status": "COMPLETED"},
        {"topic_id": tid, "selected_duration_seconds": 60, "user_id": str(uuid.uuid4())},
    ]
    for body in bad_bodies:
        resp = await client.post(SESSIONS, headers=user.headers, json=body)
        assert resp.status_code == 422, body
    missing = await client.post(SESSIONS, headers=user.headers, json={
        "topic_id": str(uuid.uuid4()), "selected_duration_seconds": 60})
    assert missing.status_code == 404
    assert (await client.post(SESSIONS, json={
        "topic_id": tid, "selected_duration_seconds": 60})).status_code == 401


async def test_duplicate_create_returns_the_same_unstarted_session(client, user, topics, db):
    first = await _create(client, user, topics[0]["id"], selected=60)
    second = await _create(client, user, topics[0]["id"], selected=120, expect=200)
    assert second["id"] == first["id"] and second["selected_duration_seconds"] == 120
    assert (await db.execute(text("SELECT count(*) FROM speaking_sessions"))).scalar_one() == 1


async def test_creating_a_session_abandons_the_previous_open_one(client, user, topics, clock):
    clock.set(utc(2026, 3, 10))
    old = await _create(client, user, topics[0]["id"])
    await _act(client, user, old["id"], "start")
    clock.advance(seconds=20)
    new = await _create(client, user, topics[1]["id"])

    old_now = (await client.get(f"{SESSIONS}/{old['id']}", headers=user.headers)).json()
    assert old_now["status"] == "ABANDONED" and old_now["actual_duration_seconds"] == 20
    assert old_now["events"][-1]["metadata"]["reason"] == "superseded"
    open_sessions = (await client.get(
        SESSIONS, headers=user.headers, params={"status": "CREATED"})).json()
    assert [s["id"] for s in open_sessions["items"]] == [new["id"]]


async def test_session_is_linked_to_the_spin_that_produced_it(client, user):
    spin = (await client.get(f"{API}/topics/random", headers=user.headers)).json()
    s = await _create(client, user, spin["topic"]["id"])
    history = (await client.get(f"{API}/topics/history", headers=user.headers)).json()
    assert history["total"] == 1  # linked, not duplicated
    assert history["items"][0]["session_id"] == s["id"]


async def test_session_for_a_topic_that_was_not_spun_is_recorded_in_history(
    client, user, topics
):
    s = await _create(client, user, topics[3]["id"])
    history = (await client.get(f"{API}/topics/history", headers=user.headers)).json()
    assert history["total"] == 1 and history["items"][0]["session_id"] == s["id"]


# --- Timing ---

async def test_full_lifecycle_measures_active_time_on_the_server(client, user, topics, clock):
    clock.set(utc(2026, 3, 10, 9, 0, 0))
    s = await _create(client, user, topics[0]["id"], selected=300)
    sid = s["id"]

    started = await _act(client, user, sid, "start")
    assert started["status"] == "IN_PROGRESS" and started["is_paused"] is False
    assert started["started_at"].startswith("2026-03-10T09:00:00")

    clock.advance(seconds=30)                       # speaks 30s
    paused = await _act(client, user, sid, "pause")
    assert paused["is_paused"] is True and paused["elapsed_active_seconds"] == 30

    clock.advance(seconds=600)                      # 10 minute break: not counted
    still_paused = (await client.get(f"{SESSIONS}/{sid}", headers=user.headers)).json()
    assert still_paused["elapsed_active_seconds"] == 30
    assert still_paused["remaining_seconds"] == 270

    resumed = await _act(client, user, sid, "resume")
    assert resumed["is_paused"] is False and resumed["elapsed_active_seconds"] == 30

    clock.advance(seconds=45)                       # speaks 45s more
    done = await _act(client, user, sid, "complete")
    assert done["status"] == "COMPLETED"
    assert done["actual_duration_seconds"] == 75    # 30 + 45, the pause excluded
    assert done["remaining_seconds"] == 225 and done["is_paused"] is False
    assert done["completed_at"].startswith("2026-03-10T09:11:15")

    detail = (await client.get(f"{SESSIONS}/{sid}", headers=user.headers)).json()
    assert [e["event_type"] for e in detail["events"]] == [
        "created", "started", "paused", "resumed", "completed"]
    assert detail["events"][3]["metadata"]["paused_seconds"] == 600
    assert detail["events"][4]["metadata"]["raw_active_seconds"] == 75


async def test_multiple_pause_cycles_and_completing_while_paused(client, user, topics, clock):
    clock.set(utc(2026, 3, 10))
    sid = (await _create(client, user, topics[0]["id"], selected=600))["id"]
    await _act(client, user, sid, "start")
    for speak, rest in ((10, 100), (20, 200), (30, 300)):
        clock.advance(seconds=speak)
        await _act(client, user, sid, "pause")
        clock.advance(seconds=rest)
        await _act(client, user, sid, "resume")
    clock.advance(seconds=5)
    await _act(client, user, sid, "pause")
    clock.advance(seconds=1000)                     # finishes from the paused state
    done = await _act(client, user, sid, "complete")
    assert done["actual_duration_seconds"] == 65    # 10 + 20 + 30 + 5


async def test_duration_is_capped_at_the_selected_duration(client, user, topics, clock):
    """Tab left open for an hour: speaking time cannot exceed the timer."""
    clock.set(utc(2026, 3, 10))
    sid = (await _create(client, user, topics[0]["id"], selected=60))["id"]
    await _act(client, user, sid, "start")
    clock.advance(hours=1)
    mid = (await client.get(f"{SESSIONS}/{sid}", headers=user.headers)).json()
    assert mid["elapsed_active_seconds"] == 60 and mid["remaining_seconds"] == 0
    done = await _act(client, user, sid, "complete")
    assert done["actual_duration_seconds"] == 60
    events = (await client.get(f"{SESSIONS}/{sid}", headers=user.headers)).json()["events"]
    assert events[-1]["metadata"]["capped_to_selected"] is True
    assert events[-1]["metadata"]["raw_active_seconds"] == 3600


async def test_client_reported_duration_is_never_trusted(client, user, topics, clock):
    clock.set(utc(2026, 3, 10))
    sid = (await _create(client, user, topics[0]["id"], selected=300))["id"]
    await _act(client, user, sid, "start")
    clock.advance(seconds=12)
    done = await _act(client, user, sid, "complete",
                      json={"client_reported_duration_seconds": 300})
    assert done["actual_duration_seconds"] == 12
    events = (await client.get(f"{SESSIONS}/{sid}", headers=user.headers)).json()["events"]
    assert events[-1]["metadata"]["client_reported_duration_seconds"] == 300  # audit only
    # Unknown fields that try to set the duration are rejected outright.
    sid2 = (await _create(client, user, topics[1]["id"]))["id"]
    await _act(client, user, sid2, "start")
    await _act(client, user, sid2, "complete", expect=422,
               json={"actual_duration_seconds": 9999})


async def test_page_refresh_can_restore_the_timer(client, user, topics, clock):
    """No calls are needed while speaking; state is recoverable from the server."""
    clock.set(utc(2026, 3, 10))
    sid = (await _create(client, user, topics[0]["id"], selected=120))["id"]
    await _act(client, user, sid, "start")
    clock.advance(seconds=50)                       # ...browser refresh happens here
    restored = (await client.get(f"{SESSIONS}/{sid}", headers=user.headers)).json()
    assert restored["status"] == "IN_PROGRESS"
    assert restored["elapsed_active_seconds"] == 50 and restored["remaining_seconds"] == 70
    assert restored["server_time"].startswith("2026-03-10T12:00:50")
    dashboard = (await client.get(f"{API}/dashboard", headers=user.headers)).json()
    assert dashboard["active_session"]["id"] == sid


# --- Transitions ---

async def test_invalid_transitions_are_rejected(client, user, topics, clock):
    clock.set(utc(2026, 3, 10))
    sid = (await _create(client, user, topics[0]["id"]))["id"]
    # Not started yet.
    for action in ("pause", "resume", "complete"):
        body = await _act(client, user, sid, action, expect=409)
        assert body["error"]["code"] == "session_not_started"

    await _act(client, user, sid, "start")
    clock.advance(seconds=10)
    await _act(client, user, sid, "complete")
    # Completed is final.
    for action in ("start", "pause", "resume", "complete", "abandon"):
        body = await _act(client, user, sid, action, expect=409)
        assert body["error"]["code"] == "session_already_completed"

    sid2 = (await _create(client, user, topics[1]["id"]))["id"]
    await _act(client, user, sid2, "abandon")
    # Abandoned is final.
    for action in ("start", "pause", "resume", "complete"):
        body = await _act(client, user, sid2, action, expect=409)
        assert body["error"]["code"] == "session_abandoned"

    final = (await client.get(f"{SESSIONS}/{sid}", headers=user.headers)).json()
    assert final["status"] == "COMPLETED" and final["actual_duration_seconds"] == 10


async def test_duplicate_requests_are_safe(client, user, topics, clock):
    clock.set(utc(2026, 3, 10))
    sid = (await _create(client, user, topics[0]["id"], selected=300))["id"]

    await _act(client, user, sid, "start")
    clock.advance(seconds=10)
    repeat = await _act(client, user, sid, "start")      # retry / double click
    assert repeat["started_at"].startswith("2026-03-10T12:00:00")  # not restarted
    assert repeat["elapsed_active_seconds"] == 10

    await _act(client, user, sid, "pause")
    clock.advance(seconds=50)
    await _act(client, user, sid, "pause")               # pausing twice changes nothing
    await _act(client, user, sid, "resume")
    clock.advance(seconds=5)
    await _act(client, user, sid, "resume")              # resuming twice changes nothing
    clock.advance(seconds=5)
    done = await _act(client, user, sid, "complete")
    assert done["actual_duration_seconds"] == 20         # 10 + 5 + 5

    events = (await client.get(f"{SESSIONS}/{sid}", headers=user.headers)).json()["events"]
    assert [e["event_type"] for e in events] == [
        "created", "started", "paused", "resumed", "completed"]  # no duplicate events


async def test_completing_twice_is_rejected_and_not_recounted(client, user, topics, clock):
    clock.set(utc(2026, 3, 10))
    sid = (await _create(client, user, topics[0]["id"]))["id"]
    await _act(client, user, sid, "start")
    clock.advance(seconds=40)
    first = await _act(client, user, sid, "complete")
    clock.advance(seconds=40)
    second = await _act(client, user, sid, "complete", expect=409)
    assert second["error"]["code"] == "session_already_completed"

    after = (await client.get(f"{SESSIONS}/{sid}", headers=user.headers)).json()
    assert after["actual_duration_seconds"] == first["actual_duration_seconds"] == 40
    assert after["completed_at"] == first["completed_at"]
    overview = (await client.get(f"{API}/statistics/overview", headers=user.headers)).json()
    assert overview["completed_sessions"] == 1 and overview["total_speaking_seconds"] == 40


async def test_concurrent_completion_counts_once(client, user, topics, clock, db):
    clock.set(utc(2026, 3, 10))
    sid = (await _create(client, user, topics[0]["id"]))["id"]
    await _act(client, user, sid, "start")
    clock.advance(seconds=30)
    results = await asyncio.gather(*[
        client.post(f"{SESSIONS}/{sid}/complete", headers=user.headers) for _ in range(6)
    ])
    assert sorted(r.status_code for r in results) == [200, 409, 409, 409, 409, 409]
    completed_events = (await db.execute(text(
        "SELECT count(*) FROM session_events WHERE event_type = 'completed'"))).scalar_one()
    assert completed_events == 1
    row = (await db.execute(text(
        "SELECT completed_sessions, total_speaking_seconds FROM user_daily_stats"))).one()
    assert (row.completed_sessions, row.total_speaking_seconds) == (1, 30)


async def test_abandon(client, user, topics, clock):
    clock.set(utc(2026, 3, 10))
    # Abandon before starting.
    sid = (await _create(client, user, topics[0]["id"]))["id"]
    gone = await _act(client, user, sid, "abandon", json={"reason": "changed_my_mind"})
    assert gone["status"] == "ABANDONED" and gone["actual_duration_seconds"] == 0
    await _act(client, user, sid, "abandon")             # idempotent

    # Abandon mid-speech: time is recorded but not counted as speaking time.
    sid2 = (await _create(client, user, topics[1]["id"]))["id"]
    await _act(client, user, sid2, "start")
    clock.advance(seconds=25)
    gone2 = await _act(client, user, sid2, "abandon")
    assert gone2["actual_duration_seconds"] == 25

    detail = (await client.get(f"{SESSIONS}/{sid}", headers=user.headers)).json()
    assert [e["event_type"] for e in detail["events"]] == ["created", "abandoned"]
    assert detail["events"][-1]["metadata"]["reason"] == "changed_my_mind"

    overview = (await client.get(f"{API}/statistics/overview", headers=user.headers)).json()
    assert overview["total_sessions"] == 2 and overview["abandoned_sessions"] == 2
    assert overview["completed_sessions"] == 0 and overview["total_speaking_seconds"] == 0


# --- Ownership ---

async def test_other_users_cannot_see_or_change_a_session(
    client, user, other_user, topics, clock
):
    clock.set(utc(2026, 3, 10))
    sid = (await _create(client, user, topics[0]["id"]))["id"]
    await _act(client, user, sid, "start")

    resp = await client.get(f"{SESSIONS}/{sid}", headers=other_user.headers)
    assert resp.status_code == 404  # indistinguishable from "does not exist"
    for action in ("start", "pause", "resume", "complete", "abandon"):
        resp = await client.post(f"{SESSIONS}/{sid}/{action}", headers=other_user.headers)
        assert resp.status_code == 404, action
    assert (await client.get(SESSIONS, headers=other_user.headers)).json()["total"] == 0

    # Unauthenticated access is refused as well.
    assert (await client.get(f"{SESSIONS}/{sid}")).status_code == 401
    assert (await client.post(f"{SESSIONS}/{sid}/complete")).status_code == 401

    # The owner's session is untouched.
    mine = (await client.get(f"{SESSIONS}/{sid}", headers=user.headers)).json()
    assert mine["status"] == "IN_PROGRESS" and mine["is_paused"] is False


async def test_unknown_session(client, user):
    assert (await client.get(f"{SESSIONS}/{uuid.uuid4()}", headers=user.headers)).status_code == 404
    assert (await client.post(
        f"{SESSIONS}/{uuid.uuid4()}/start", headers=user.headers)).status_code == 404
    assert (await client.get(f"{SESSIONS}/not-a-uuid", headers=user.headers)).status_code == 422


# --- Listing ---

async def test_list_sessions_filter_sort_paginate(client, user, topics, clock):
    by_cat = {}
    for t in topics:
        by_cat.setdefault(t["category"]["slug"], []).append(t)
    clock.set(utc(2026, 3, 10))
    await run_session(client, user, by_cat["science"][0]["id"], clock, speak_seconds=30)
    clock.set(utc(2026, 3, 11))
    await run_session(client, user, by_cat["science"][1]["id"], clock, speak_seconds=90)
    clock.set(utc(2026, 3, 12))
    await run_session(client, user, by_cat["humor-fun"][0]["id"], clock, finish="abandon")

    async def listing(**params):
        resp = await client.get(SESSIONS, headers=user.headers, params=params)
        assert resp.status_code == 200, resp.text
        return resp.json()

    everything = await listing()
    assert everything["total"] == 3
    assert [s["local_date"] for s in everything["items"]] == [
        "2026-03-12", "2026-03-11", "2026-03-10"]  # newest first by default

    assert (await listing(status="COMPLETED"))["total"] == 2
    assert (await listing(status="ABANDONED"))["total"] == 1
    assert (await listing(category="science"))["total"] == 2
    assert (await listing(category="humor-fun", status="COMPLETED"))["total"] == 0
    assert (await listing(start_date="2026-03-11", end_date="2026-03-11"))["total"] == 1
    assert (await listing(start_date="2026-03-11"))["total"] == 2

    longest_first = await listing(sort="-actual_duration_seconds", status="COMPLETED")
    assert [s["actual_duration_seconds"] for s in longest_first["items"]] == [90, 30]
    oldest_first = await listing(sort="created_at")
    assert oldest_first["items"][0]["local_date"] == "2026-03-10"

    page = await listing(page=2, page_size=2)
    assert len(page["items"]) == 1 and page["pages"] == 2

    for bad in ({"status": "DONE"}, {"sort": "user_id"}, {"category": "nope"},
                {"start_date": "2026-03-12", "end_date": "2026-03-01"},
                {"start_date": "yesterday"}):
        resp = await client.get(SESSIONS, headers=user.headers, params=bad)
        assert resp.status_code == 422, bad
