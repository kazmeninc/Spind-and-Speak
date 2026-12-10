"""Topic catalogue, random selection engine, favorites and history."""
import asyncio
import uuid

from sqlalchemy import text

from tests.conftest import API

RANDOM = f"{API}/topics/random"


async def _spin(client, account=None, **params) -> dict:
    resp = await client.get(RANDOM, params=params, headers=account.headers if account else {})
    assert resp.status_code == 200, resp.text
    return resp.json()


# --- Catalogue ---

async def test_categories(client):
    resp = await client.get(f"{API}/topics/categories")
    assert resp.status_code == 200
    categories = resp.json()
    assert len(categories) == 17
    assert [c["display_order"] for c in categories] == sorted(c["display_order"] for c in categories)
    by_slug = {c["slug"]: c for c in categories}
    assert by_slug["humor-fun"]["name"] == "Humor & Fun"
    assert by_slug["humor-fun"]["topic_count"] == 30
    assert sum(c["topic_count"] for c in categories) >= 250


async def test_list_topics_pagination(client, topics):
    assert len(topics) >= 250
    assert len({t["id"] for t in topics}) == len(topics)
    assert len({t["title"].lower() for t in topics}) == len(topics)  # no duplicate prompts

    resp = await client.get(f"{API}/topics", params={"page": 2, "page_size": 10})
    page = resp.json()
    assert page["page"] == 2 and page["page_size"] == 10 and len(page["items"]) == 10
    assert page["total"] == len(topics) and page["pages"] == -(-len(topics) // 10)
    beyond = (await client.get(f"{API}/topics", params={"page": 999})).json()
    assert beyond["items"] == [] and beyond["total"] == len(topics)

    for bad in ({"page": 0}, {"page_size": 0}, {"page_size": 101}, {"page": "x"}):
        assert (await client.get(f"{API}/topics", params=bad)).status_code == 422, bad


async def test_list_topics_filter_sort_search(client):
    resp = await client.get(f"{API}/topics", params={
        "category": "philosophy", "difficulty": "Hard", "page_size": 100})
    items = resp.json()["items"]
    assert items
    assert all(t["category"]["slug"] == "philosophy" and t["difficulty"] == "Hard" for t in items)

    multi = (await client.get(f"{API}/topics", params={
        "category": ["philosophy", "science"], "page_size": 100})).json()["items"]
    assert {t["category"]["slug"] for t in multi} == {"philosophy", "science"}

    lens = (await client.get(f"{API}/topics", params={
        "challenge_type": "Storytell", "page_size": 100})).json()["items"]
    assert lens and all(t["challenge_type"] == "Storytell" for t in lens)

    asc = (await client.get(f"{API}/topics", params={"sort": "title", "page_size": 100})).json()
    desc = (await client.get(f"{API}/topics", params={"sort": "-title", "page_size": 100})).json()
    assert asc["items"][0]["title"] != desc["items"][0]["title"]
    by_difficulty = (await client.get(
        f"{API}/topics", params={"sort": "difficulty", "page_size": 5})).json()["items"]
    assert all(t["difficulty"] == "Easy" for t in by_difficulty)

    found = (await client.get(f"{API}/topics", params={"q": "PINEAPPLE"})).json()
    assert found["total"] == 1 and "Pineapple" in found["items"][0]["title"]
    # LIKE wildcards in the query are matched literally, not as patterns.
    assert (await client.get(f"{API}/topics", params={"q": "_"})).json()["total"] == 0
    assert (await client.get(f"{API}/topics", params={"q": "%"})).json()["total"] == 2
    assert (await client.get(f"{API}/topics", params={"q": "70% intensity"})).json()["total"] == 1

    assert (await client.get(f"{API}/topics", params={"sort": "password"})).status_code == 422
    assert (await client.get(f"{API}/topics", params={"difficulty": "Brutal"})).status_code == 422
    unknown = await client.get(f"{API}/topics", params={"category": "nope"})
    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "unknown_category"


async def test_get_topic(client, topics):
    topic = topics[0]
    resp = await client.get(f"{API}/topics/{topic['id']}")
    assert resp.status_code == 200
    assert resp.json()["title"] == topic["title"]
    assert resp.json()["is_favorite"] is None  # guest
    assert (await client.get(f"{API}/topics/{uuid.uuid4()}")).status_code == 404
    assert (await client.get(f"{API}/topics/not-a-uuid")).status_code == 422


async def test_get_topic_by_slug(client, user, topics):
    by_slug = {t["slug"]: t for t in topics}
    resp = await client.get(f"{API}/topics/by-slug/hum-10")
    assert resp.status_code == 200
    assert resp.json()["id"] == by_slug["hum-10"]["id"]
    assert resp.json()["category"]["slug"] == "humor-fun"
    assert resp.json()["is_favorite"] is None
    assert (await client.get(f"{API}/topics/by-slug/HUM-10")).json()["slug"] == "hum-10"

    await client.post(f"{API}/topics/{by_slug['hum-10']['id']}/favorite", headers=user.headers)
    signed_in = await client.get(f"{API}/topics/by-slug/hum-10", headers=user.headers)
    assert signed_in.json()["is_favorite"] is True

    assert (await client.get(f"{API}/topics/by-slug/nope-99")).status_code == 404
    assert (await client.get(f"{API}/topics/by-slug/bad slug!")).status_code == 422
    assert (await client.get(f"{API}/topics/by-slug/{'x' * 41}")).status_code == 422


async def test_inactive_topics_are_hidden(client, topics, db):
    target = topics[0]
    await db.execute(text("UPDATE topics SET is_active = false WHERE id = :id"),
                     {"id": target["id"]})
    await db.commit()
    assert (await client.get(f"{API}/topics/{target['id']}")).status_code == 404
    listing = (await client.get(f"{API}/topics", params={"page_size": 1})).json()
    assert listing["total"] == len(topics) - 1
    for _ in range(30):
        picked = await _spin(client, category=target["category"]["slug"])
        assert picked["topic"]["id"] != target["id"]


# --- Random selection: guests ---

async def test_random_topic_for_guest(client, db):
    result = await _spin(client)
    assert result["recorded"] is False and result["history_reset"] is False
    assert result["pool_size"] >= 250
    assert result["topic"]["is_favorite"] is None
    # Guest spins are stateless: nothing is written.
    assert (await db.execute(text("SELECT count(*) FROM user_topic_history"))).scalar_one() == 0


async def test_random_is_actually_random(client):
    picks = {(await _spin(client))["topic"]["id"] for _ in range(25)}
    assert len(picks) > 5


async def test_random_respects_filters(client):
    for _ in range(15):
        r = await _spin(client, category="science", difficulty="Easy")
        assert r["topic"]["category"]["slug"] == "science"
        assert r["topic"]["difficulty"] == "Easy"
    for _ in range(10):
        r = await _spin(client, challenge_type="Debate")
        assert r["topic"]["challenge_type"] == "Debate"
    for _ in range(10):
        r = await _spin(client, category=["humor-fun", "leadership"])
        assert r["topic"]["category"]["slug"] in {"humor-fun", "leadership"}
    assert (await _spin(client, category="humor-fun"))["pool_size"] == 30


async def test_random_validates_filters(client):
    cases = [
        ({"category": "does-not-exist"}, "unknown_category"),
        ({"difficulty": "Nightmare"}, "validation_error"),
        ({"challenge_type": "Yell"}, "validation_error"),
        ({"exclude_ids": "not-a-uuid"}, "validation_error"),
        ({"wildcard": "perhaps"}, "validation_error"),
        # Filters are validated even when wildcard mode would ignore them.
        ({"wildcard": "true", "category": "does-not-exist"}, "unknown_category"),
    ]
    for params, code in cases:
        resp = await client.get(RANDOM, params=params)
        assert resp.status_code == 422, params
        assert resp.json()["error"]["code"] == code
    too_many = await client.get(
        RANDOM, params={"exclude_ids": [str(uuid.uuid4()) for _ in range(201)]})
    assert too_many.status_code == 422


async def test_random_404_when_no_topic_matches(client, db):
    await db.execute(text(
        "UPDATE topics SET is_active = false WHERE category_id = "
        "(SELECT id FROM categories WHERE slug = 'science') AND difficulty = 'Wildcard'"))
    await db.commit()
    resp = await client.get(RANDOM, params={"category": "science", "difficulty": "Wildcard"})
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "no_topics_available"


async def test_guest_exclude_ids_prevent_repeats(client):
    """A guest keeps its own history client-side and sends it as exclude_ids."""
    seen: list[str] = []
    for _ in range(14):
        r = await _spin(client, category="psychology", exclude_ids=seen)
        assert r["topic"]["id"] not in seen
        assert r["history_reset"] is False
        seen.append(r["topic"]["id"])
    assert len(set(seen)) == 14  # the whole category, no repeats
    # Everything excluded: the server relaxes the rule and says so.
    r = await _spin(client, category="psychology", exclude_ids=seen)
    assert r["history_reset"] is True and r["topic"]["id"] in seen


# --- Random selection: signed-in users ---

async def test_no_repeat_until_pool_is_exhausted(client, user):
    seen = []
    for _ in range(14):
        r = await _spin(client, user, category="leadership")
        assert r["recorded"] is True and r["history_reset"] is False
        seen.append(r["topic"]["id"])
    assert len(set(seen)) == 14, "a topic repeated before the category was exhausted"

    # 15th spin: the pool is exhausted, a new cycle starts...
    r = await _spin(client, user, category="leadership")
    assert r["history_reset"] is True
    # ...but never with one of the most recently served topics.
    assert r["topic"]["id"] not in seen[-7:]


async def test_no_repeat_across_the_whole_bank(client, user):
    ids = [(await _spin(client, user))["topic"]["id"] for _ in range(60)]
    # Within the 40-topic no-repeat window every pick is distinct.
    for i in range(1, len(ids)):
        assert ids[i] not in ids[max(0, i - 40):i]


async def test_exclude_recent_false_ignores_history(client, user, db):
    r = await _spin(client, user, category="education", difficulty="Wildcard")
    pool = r["pool_size"]
    seen = {r["topic"]["id"]}
    for _ in range(pool * 6):
        r = await _spin(client, user, category="education", difficulty="Wildcard",
                        exclude_recent="false")
        assert r["history_reset"] is False
        seen.add(r["topic"]["id"])
    assert len(seen) <= pool


async def test_history_is_per_user(client, user, other_user):
    mine = {(await _spin(client, user, category="creativity"))["topic"]["id"] for _ in range(14)}
    assert len(mine) == 14
    # Another user's spins are unaffected by my history.
    r = await _spin(client, other_user, category="creativity")
    assert r["history_reset"] is False


async def test_concurrent_spins_never_return_the_same_topic(client, user, db):
    """Double-clicks / multiple tabs: the per-user lock keeps picks distinct."""
    results = await asyncio.gather(*[
        client.get(RANDOM, params={"category": "environment"}, headers=user.headers)
        for _ in range(12)
    ])
    assert all(r.status_code == 200 for r in results)
    ids = [r.json()["topic"]["id"] for r in results]
    assert len(set(ids)) == 12
    rows = (await db.execute(text("SELECT count(*) FROM user_topic_history"))).scalar_one()
    assert rows == 12


async def test_wildcard_mode_ignores_filters(client):
    categories = set()
    for _ in range(40):
        r = await _spin(client, wildcard="true", category="science", difficulty="Easy")
        categories.add(r["topic"]["category"]["slug"])
        assert r["pool_size"] >= 250  # the whole bank
    assert len(categories) > 1


async def test_wildcard_mode_favours_wildcard_topics(client, settings):
    settings.wildcard_weight = 1_000_000.0  # make the weighting observable
    for _ in range(15):
        r = await _spin(client, wildcard="true")
        assert r["topic"]["difficulty"] == "Wildcard"


async def test_invalid_token_on_guest_endpoint_is_not_silently_downgraded(client):
    resp = await client.get(RANDOM, headers={"Authorization": "Bearer expired-or-bad"})
    assert resp.status_code == 401


# --- History ---

async def test_topic_history(client, user, other_user):
    spun = [(await _spin(client, user))["topic"]["id"] for _ in range(3)]
    await _spin(client, other_user)

    resp = await client.get(f"{API}/topics/history", headers=user.headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 3
    assert [i["topic"]["id"] for i in body["items"]] == list(reversed(spun))  # newest first
    assert all(i["session_id"] is None for i in body["items"])
    assert (await client.get(f"{API}/topics/history")).status_code == 401

    paged = (await client.get(
        f"{API}/topics/history", headers=user.headers, params={"page_size": 2})).json()
    assert len(paged["items"]) == 2 and paged["pages"] == 2


# --- Favorites ---

async def test_favorites_lifecycle(client, user, topics):
    a, b = topics[0]["id"], topics[1]["id"]
    assert (await client.post(f"{API}/topics/{a}/favorite", headers=user.headers)).status_code == 200
    again = await client.post(f"{API}/topics/{a}/favorite", headers=user.headers)
    assert again.status_code == 200 and again.json() == {"topic_id": a, "is_favorite": True}
    await client.post(f"{API}/topics/{b}/favorite", headers=user.headers)

    listing = (await client.get(f"{API}/topics/favorites", headers=user.headers)).json()
    assert listing["total"] == 2  # favoriting twice did not duplicate
    assert [f["topic"]["id"] for f in listing["items"]] == [b, a]
    assert all(f["topic"]["is_favorite"] for f in listing["items"])

    # The flag shows up on catalogue endpoints for the signed-in user only.
    assert (await client.get(f"{API}/topics/{a}", headers=user.headers)).json()["is_favorite"] is True
    assert (await client.get(f"{API}/topics/{topics[2]['id']}", headers=user.headers)).json()[
        "is_favorite"] is False

    assert (await client.delete(f"{API}/topics/{a}/favorite", headers=user.headers)).status_code == 204
    assert (await client.delete(f"{API}/topics/{a}/favorite", headers=user.headers)).status_code == 204
    listing = (await client.get(f"{API}/topics/favorites", headers=user.headers)).json()
    assert [f["topic"]["id"] for f in listing["items"]] == [b]


async def test_concurrent_favorite_requests_create_one_row(client, user, topics, db):
    topic_id = topics[5]["id"]
    results = await asyncio.gather(*[
        client.post(f"{API}/topics/{topic_id}/favorite", headers=user.headers) for _ in range(6)
    ])
    assert all(r.status_code == 200 for r in results)
    assert (await db.execute(text("SELECT count(*) FROM favorite_topics"))).scalar_one() == 1


async def test_favorites_errors(client, user, topics):
    assert (await client.post(
        f"{API}/topics/{uuid.uuid4()}/favorite", headers=user.headers)).status_code == 404
    assert (await client.post(f"{API}/topics/{topics[0]['id']}/favorite")).status_code == 401
    assert (await client.get(f"{API}/topics/favorites")).status_code == 401
    assert (await client.delete(f"{API}/topics/{topics[0]['id']}/favorite")).status_code == 401
