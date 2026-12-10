"""Profile, preferences and account deletion."""
from sqlalchemy import text

from tests.conftest import API, PASSWORD, run_session, utc


async def test_get_and_update_profile(client, user):
    me = await client.get(f"{API}/users/me", headers=user.headers)
    assert me.status_code == 200 and me.json()["username"] == user.username

    resp = await client.patch(f"{API}/users/me", headers=user.headers, json={
        "username": "New_Handle", "display_name": "  Grace   Hopper ",
        "avatar_url": "https://cdn.example.com/a.png",
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["username"] == "new_handle"
    assert body["display_name"] == "Grace Hopper"
    assert body["avatar_url"] == "https://cdn.example.com/a.png"

    # Partial update leaves other fields alone; null clears the avatar.
    resp = await client.patch(
        f"{API}/users/me", headers=user.headers, json={"avatar_url": None})
    assert resp.json()["avatar_url"] is None
    assert resp.json()["username"] == "new_handle"

    # The change is persisted.
    assert (await client.get(f"{API}/users/me", headers=user.headers)).json()[
        "display_name"] == "Grace Hopper"


async def test_username_conflict(client, user, other_user):
    resp = await client.patch(
        f"{API}/users/me", headers=user.headers, json={"username": other_user.username.upper()})
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "username_taken"


async def test_profile_validation(client, user):
    bad_bodies = [
        {"username": "x"},
        {"username": "has space"},
        {"username": None},
        {"display_name": ""},
        {"display_name": "x" * 81},
        {"avatar_url": "http://insecure.example.com/a.png"},
        {"avatar_url": "javascript:alert(1)"},
        {"avatar_url": "data:text/html;base64,AAAA"},
        {"email": "new@example.com"},       # not editable here
        {"is_verified": True},              # privilege escalation attempt
        {"hashed_password": "x"},
    ]
    for body in bad_bodies:
        resp = await client.patch(f"{API}/users/me", headers=user.headers, json=body)
        assert resp.status_code == 422, body
    me = (await client.get(f"{API}/users/me", headers=user.headers)).json()
    assert me["is_verified"] is False and me["email"] == user.email


async def test_preferences_defaults(client, user):
    resp = await client.get(f"{API}/users/me/preferences", headers=user.headers)
    assert resp.status_code == 200
    assert resp.json() | {"updated_at": None} == {
        "preferred_language": "en",
        "default_speaking_duration": 120,
        "default_difficulty": None,
        "preferred_categories": [],
        "sound_enabled": True,
        "daily_practice_goal": 1,
        "timezone": "UTC",
        "updated_at": None,
    }


async def test_preferences_update_persists(client, user):
    update = {
        "preferred_language": "en-GB",
        "default_speaking_duration": 300,
        "default_difficulty": "Hard",
        "preferred_categories": ["humor-fun", "philosophy", "humor-fun"],
        "sound_enabled": False,
        "daily_practice_goal": 3,
        "timezone": "Asia/Kolkata",
    }
    resp = await client.patch(
        f"{API}/users/me/preferences", headers=user.headers, json=update)
    assert resp.status_code == 200, resp.text

    # Re-read with a brand new login to prove it is stored server-side.
    login = await client.post(
        f"{API}/auth/login", json={"identifier": user.email, "password": PASSWORD})
    headers = {"Authorization": f"Bearer {login.json()['tokens']['access_token']}"}
    stored = (await client.get(f"{API}/users/me/preferences", headers=headers)).json()
    assert stored["preferred_categories"] == ["humor-fun", "philosophy"]  # de-duplicated
    for key in ("preferred_language", "default_speaking_duration", "default_difficulty",
                "sound_enabled", "daily_practice_goal", "timezone"):
        assert stored[key] == update[key]

    # Partial update; null difficulty = "no preference".
    resp = await client.patch(
        f"{API}/users/me/preferences", headers=user.headers,
        json={"default_difficulty": None})
    assert resp.json()["default_difficulty"] is None
    assert resp.json()["timezone"] == "Asia/Kolkata"


async def test_preferences_validation(client, user):
    bad_bodies = [
        {"timezone": "Mars/Olympus_Mons"},
        {"timezone": None},
        {"default_speaking_duration": 5},
        {"default_speaking_duration": 100000},
        {"default_difficulty": "Impossible"},
        {"preferred_categories": ["not-a-category"]},
        {"preferred_categories": None},
        {"daily_practice_goal": 0},
        {"daily_practice_goal": 500},
        {"preferred_language": "english"},
        {"sound_enabled": "maybe"},
        {"user_id": "00000000-0000-0000-0000-000000000000"},
    ]
    for body in bad_bodies:
        resp = await client.patch(
            f"{API}/users/me/preferences", headers=user.headers, json=body)
        assert resp.status_code == 422, body
    unchanged = (await client.get(f"{API}/users/me/preferences", headers=user.headers)).json()
    assert unchanged["timezone"] == "UTC" and unchanged["daily_practice_goal"] == 1


async def test_preferences_require_authentication(client):
    assert (await client.get(f"{API}/users/me/preferences")).status_code == 401
    assert (await client.patch(f"{API}/users/me/preferences", json={})).status_code == 401


async def test_delete_account_removes_all_personal_data(
    client, user, other_user, topics, clock, db
):
    clock.set(utc(2026, 5, 1))
    for account in (user, other_user):
        await client.get(f"{API}/topics/random", headers=account.headers)
        await client.post(f"{API}/topics/{topics[0]['id']}/favorite", headers=account.headers)
        await run_session(client, account, topics[1]["id"], clock)

    wrong = await client.request(
        "DELETE", f"{API}/users/me", headers=user.headers, json={"password": "Wrong-pass1"})
    assert wrong.status_code == 401
    assert (await db.execute(text("SELECT count(*) FROM users"))).scalar_one() == 2

    resp = await client.request(
        "DELETE", f"{API}/users/me", headers=user.headers, json={"password": PASSWORD})
    assert resp.status_code == 204

    # Every user-owned table now holds only the other user's rows.
    for table in ("user_preferences", "refresh_tokens", "speaking_sessions",
                  "user_topic_history", "favorite_topics", "user_daily_stats",
                  "user_achievements"):
        owners = (await db.execute(text(f"SELECT DISTINCT user_id::text FROM {table}"))).scalars().all()
        assert owners == [other_user.id], table
    orphans = (await db.execute(text(
        "SELECT count(*) FROM session_events e "
        "LEFT JOIN speaking_sessions s ON s.id = e.session_id WHERE s.id IS NULL"
    ))).scalar_one()
    assert orphans == 0
    # Shared reference data is untouched.
    assert (await db.execute(text("SELECT count(*) FROM topics"))).scalar_one() >= 250

    # The deleted account's tokens no longer work and it cannot log in.
    assert (await client.get(f"{API}/auth/me", headers=user.headers)).status_code == 401
    refresh = await client.post(
        f"{API}/auth/refresh", json={"refresh_token": user.refresh_token})
    assert refresh.status_code == 401
    login = await client.post(
        f"{API}/auth/login", json={"identifier": user.email, "password": PASSWORD})
    assert login.status_code == 401
    # The other account still works.
    assert (await client.get(f"{API}/auth/me", headers=other_user.headers)).status_code == 200
