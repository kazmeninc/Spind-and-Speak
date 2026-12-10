"""Cross-user access (IDOR), malformed input, rate limiting, safe errors."""
import json
import logging

import pytest
from sqlalchemy import text

from app.core import security
from app.core.config import Settings
from app.core.logging import JsonFormatter
from app.services import topics as topics_service
from tests.conftest import API, PASSWORD, run_session, utc

# --- Cross-user access ---

async def test_user_data_is_never_visible_to_another_user(
    client, user, other_user, topics, clock
):
    clock.set(utc(2026, 3, 10))
    await client.get(f"{API}/topics/random", headers=user.headers)
    await client.post(f"{API}/topics/{topics[0]['id']}/favorite", headers=user.headers)
    await client.patch(f"{API}/users/me/preferences", headers=user.headers,
                       json={"timezone": "Europe/Paris", "daily_practice_goal": 5})
    session = await run_session(client, user, topics[1]["id"], clock)

    h = other_user.headers
    assert (await client.get(f"{API}/topics/favorites", headers=h)).json()["total"] == 0
    assert (await client.get(f"{API}/topics/history", headers=h)).json()["total"] == 0
    assert (await client.get(f"{API}/sessions", headers=h)).json()["total"] == 0
    assert (await client.get(f"{API}/sessions/{session['id']}", headers=h)).status_code == 404
    prefs = (await client.get(f"{API}/users/me/preferences", headers=h)).json()
    assert prefs["timezone"] == "UTC" and prefs["daily_practice_goal"] == 1
    assert (await client.get(f"{API}/users/me", headers=h)).json()["id"] == other_user.id
    assert (await client.get(f"{API}/topics/{topics[0]['id']}", headers=h)).json()[
        "is_favorite"] is False

    # Removing "their" favorite only ever touches my own rows.
    await client.delete(f"{API}/topics/{topics[0]['id']}/favorite", headers=h)
    assert (await client.get(f"{API}/topics/favorites", headers=user.headers)).json()["total"] == 1


async def test_there_are_no_routes_addressing_other_users_by_id(client, user, other_user):
    """The API exposes only /me resources, so a user id can never be swapped in."""
    for path in (f"/users/{other_user.id}", f"/users/{other_user.id}/preferences",
                 f"/statistics/overview/{other_user.id}"):
        assert (await client.get(f"{API}{path}", headers=user.headers)).status_code == 404
    # Query parameters cannot redirect a request to another account either.
    resp = await client.get(
        f"{API}/statistics/overview", headers=user.headers, params={"user_id": other_user.id})
    assert resp.status_code == 200 and resp.json()["total_sessions"] == 0
    resp = await client.get(
        f"{API}/sessions", headers=user.headers, params={"user_id": other_user.id})
    assert resp.json()["total"] == 0


async def test_every_private_endpoint_requires_authentication(client, topics):
    tid, sid = topics[0]["id"], "00000000-0000-0000-0000-000000000000"
    private = [
        ("GET", "/auth/me"), ("POST", "/auth/logout-all"), ("POST", "/auth/change-password"),
        ("GET", "/users/me"), ("PATCH", "/users/me"), ("DELETE", "/users/me"),
        ("GET", "/users/me/preferences"), ("PATCH", "/users/me/preferences"),
        ("GET", "/topics/history"), ("GET", "/topics/favorites"),
        ("POST", f"/topics/{tid}/favorite"), ("DELETE", f"/topics/{tid}/favorite"),
        ("POST", "/sessions"), ("GET", "/sessions"), ("GET", f"/sessions/{sid}"),
        ("POST", f"/sessions/{sid}/start"), ("POST", f"/sessions/{sid}/pause"),
        ("POST", f"/sessions/{sid}/resume"), ("POST", f"/sessions/{sid}/complete"),
        ("POST", f"/sessions/{sid}/abandon"),
        ("GET", "/dashboard"), ("GET", "/statistics/overview"), ("GET", "/statistics/daily"),
        ("GET", "/statistics/weekly"), ("GET", "/statistics/monthly"),
        ("GET", "/statistics/categories"), ("GET", "/statistics/streaks"),
        ("GET", "/statistics/achievements"),
    ]
    for method, path in private:
        for headers in ({}, {"Authorization": "Bearer forged.token.value"}):
            resp = await client.request(method, f"{API}{path}", headers=headers, json={})
            assert resp.status_code == 401, f"{method} {path} {headers}"
            assert resp.json()["error"]["code"] in {"not_authenticated", "invalid_token"}


async def test_public_endpoints_work_for_guests(client, topics):
    for path in ("/topics", "/topics/categories", "/topics/random",
                 f"/topics/{topics[0]['id']}"):
        assert (await client.get(f"{API}{path}")).status_code == 200, path


# --- Malformed / hostile input ---

async def test_sql_injection_attempts_are_inert(client, user, db):
    payloads = ["' OR '1'='1", "'; DROP TABLE users; --", "admin'--", '" OR ""="',
                "1; SELECT pg_sleep(5)", "%' UNION SELECT hashed_password FROM users --"]
    for payload in payloads:
        login = await client.post(
            f"{API}/auth/login", json={"identifier": payload, "password": payload})
        assert login.status_code == 401
        search = await client.get(f"{API}/topics", params={"q": payload})
        assert search.status_code == 200 and search.json()["total"] == 0
        assert (await client.get(f"{API}/topics", params={"category": payload})).status_code == 422
        assert (await client.get(f"{API}/topics", params={"sort": payload})).status_code == 422
        assert (await client.get(f"{API}/topics/{payload}")).status_code in (404, 422)
        assert (await client.get(
            f"{API}/sessions", headers=user.headers, params={"sort": payload})).status_code == 422
    assert (await db.execute(text("SELECT count(*) FROM users"))).scalar_one() == 1
    assert (await client.get(f"{API}/auth/me", headers=user.headers)).status_code == 200


async def test_malformed_requests_get_structured_422s(client, user):
    cases = [
        ("POST", "/auth/login", {"content": b"{not json", "headers": {"Content-Type": "application/json"}}),
        ("POST", "/auth/login", {"json": ["a", "list"]}),
        ("POST", "/auth/login", {"json": {"identifier": {"$ne": None}, "password": {"$ne": None}}}),
        ("POST", "/auth/login", {"json": {"identifier": "a" * 300, "password": "x"}}),
        ("POST", "/auth/login", {"json": {"identifier": "a@b.co", "password": "x" * 5000}}),
        ("POST", "/auth/register", {"json": {"username": "ok_name", "email": "a@b.co",
                                              "password": "x1" * 100}}),
        ("POST", "/auth/refresh", {"json": {"refresh_token": "x" * 5000}}),
        ("GET", "/topics", {"params": {"page_size": 100000}}),
        ("GET", "/topics", {"params": {"q": "x" * 500}}),
        ("GET", "/topics/random", {"params": {"category": ["a"] * 50}}),
    ]
    for method, path, kwargs in cases:
        kwargs.setdefault("headers", {}).update(user.headers)
        resp = await client.request(method, f"{API}{path}", **kwargs)
        assert resp.status_code == 422, (method, path, list(kwargs))
        error = resp.json()["error"]
        assert error["code"] == "validation_error" and error["request_id"]


async def test_unicode_and_markup_are_stored_as_plain_data(client, user):
    name = "Zoë <script>alert(1)</script> 🎤"
    resp = await client.patch(
        f"{API}/users/me", headers=user.headers, json={"display_name": name})
    assert resp.status_code == 200
    assert resp.json()["display_name"] == name      # returned verbatim as JSON data
    assert resp.headers["content-type"].startswith("application/json")
    control = await client.patch(
        f"{API}/users/me", headers=user.headers, json={"display_name": "bad\x00name"})
    assert control.status_code == 422


async def test_method_not_allowed_uses_error_envelope(client):
    resp = await client.put(f"{API}/topics")
    assert resp.status_code == 405
    assert resp.json()["error"]["code"] == "method_not_allowed"


# --- Rate limiting ---

async def test_login_is_rate_limited(client, user, settings):
    settings.rate_limit_enabled = True
    settings.rate_limit_auth_per_minute = 5
    body = {"identifier": user.email, "password": "Wrong-pass1"}
    codes = [(await client.post(f"{API}/auth/login", json=body)).status_code for _ in range(5)]
    assert codes == [401] * 5

    blocked = await client.post(f"{API}/auth/login", json=body)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    assert 1 <= int(blocked.headers["retry-after"]) <= 61
    # Even the correct password is refused while limited (brute force is throttled).
    correct = await client.post(
        f"{API}/auth/login", json={"identifier": user.email, "password": PASSWORD})
    assert correct.status_code == 429
    # Limits are per endpoint: other routes keep working.
    assert (await client.get(f"{API}/topics/random")).status_code == 200
    assert (await client.get(f"{API}/auth/me", headers=user.headers)).status_code == 200


async def test_registration_and_refresh_are_rate_limited(client, settings):
    settings.rate_limit_enabled = True
    settings.rate_limit_auth_per_minute = 3
    for path, body in (("/auth/register", {"username": "x"}),
                       ("/auth/refresh", {"refresh_token": "a.b"})):
        codes = [(await client.post(f"{API}{path}", json=body)).status_code for _ in range(4)]
        assert codes[:3] != [429] * 3 and codes[3] == 429, path


async def test_rate_limit_window_expires(settings, monkeypatch):
    from app.core import rate_limit
    from app.core.exceptions import RateLimitedError

    limiter = rate_limit.RateLimiter(window_seconds=60)
    now = [1000.0]
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now[0])
    for _ in range(3):
        limiter.check("k", limit=3)
    with pytest.raises(RateLimitedError):
        limiter.check("k", limit=3)
    limiter.check("other", limit=3)          # independent keys
    now[0] += 61
    limiter.check("k", limit=3)              # window slid: allowed again


# --- Safe failure ---

async def test_internal_errors_do_not_leak_details(client, monkeypatch, caplog):
    async def boom(*args, **kwargs):
        raise RuntimeError("secret internal detail: db password is hunter2")

    monkeypatch.setattr(topics_service, "list_categories", boom)
    with caplog.at_level(logging.ERROR, logger="spin_speak.errors"):
        resp = await client.get(
            f"{API}/topics/categories", headers={"Origin": "https://example.github.io"})
    assert resp.status_code == 500
    assert resp.json() == {"error": {
        "code": "internal_error", "message": "An internal error occurred",
        "request_id": resp.headers["x-request-id"]}}
    assert "hunter2" not in resp.text and "Traceback" not in resp.text
    # CORS headers survive, so the browser can read the error.
    assert resp.headers["access-control-allow-origin"] == "https://example.github.io"
    # The full detail is available to operators in the server log.
    assert any("Unhandled error" in r.message for r in caplog.records)


def test_log_formatter_redacts_secrets():
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "event", None, None)
    record.ctx = {"user_id": "u1", "password": "hunter2", "refresh_token": "r.t",
                  "access_token": "a.b.c", "Authorization": "Bearer x"}
    line = JsonFormatter().format(record)
    data = json.loads(line)
    assert data["user_id"] == "u1"
    assert "hunter2" not in line and "r.t" not in line and "Bearer x" not in line
    assert data["password"] == data["refresh_token"] == "[REDACTED]"


# --- Security primitives & configuration ---

def test_password_hashing_is_argon2id_and_salted():
    first, second = security.hash_password(PASSWORD), security.hash_password(PASSWORD)
    assert first.startswith("$argon2id$") and first != second
    assert security.verify_password(PASSWORD, first)
    assert not security.verify_password("Wrong-pass1", first)
    assert not security.verify_password(PASSWORD, None)          # unknown user path
    assert not security.verify_password(PASSWORD, "not-a-hash")


def test_refresh_tokens_are_unpredictable_and_stored_hashed():
    raw, token_id, digest = security.generate_refresh_token()
    other = security.generate_refresh_token()[0]
    assert raw != other and len(raw) > 80
    assert security.parse_refresh_token_id(raw) == token_id
    assert digest == security.hash_refresh_token(raw) and raw not in digest
    assert security.parse_refresh_token_id("no-dot") is None
    assert security.parse_refresh_token_id(".secret") is None


def test_production_refuses_insecure_configuration():
    good = dict(app_env="production", jwt_secret="s" * 48,
                cors_origins="https://example.github.io", _env_file=None)
    assert Settings(**good).is_production
    for override in ({"jwt_secret": "short"},
                     {"jwt_secret": "insecure-dev-secret-change-me-0123456789abcdef"},
                     {"cors_origins": "*"},
                     {"app_debug": True},
                     {"jwt_algorithm": "none"}):
        with pytest.raises(ValueError):
            Settings(**{**good, **override})
