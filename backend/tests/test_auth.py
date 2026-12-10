"""Registration, login, JWT validation, refresh rotation, revocation."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy import text

from app.core.config import get_settings
from app.core.security import hash_refresh_token
from tests.conftest import API, PASSWORD, utc


def _forge(claims: dict, secret: str | None = None, algorithm: str = "HS256") -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "type": "access", "ver": 0, "iss": settings.jwt_issuer,
        "iat": int(now.timestamp()), "exp": int((now + timedelta(minutes=5)).timestamp()),
        **claims,
    }
    return jwt.encode(payload, secret or settings.jwt_secret, algorithm=algorithm)


# --- Registration ---

async def test_register_creates_account_and_signs_in(client, db):
    resp = await client.post(f"{API}/auth/register", json={
        "username": "Ada_Lovelace", "email": "Ada@Example.com",
        "password": PASSWORD, "display_name": "Ada Lovelace",
    })
    assert resp.status_code == 201
    body = resp.json()
    assert body["user"]["username"] == "ada_lovelace"  # normalized
    assert body["user"]["email"] == "ada@example.com"
    assert body["user"]["display_name"] == "Ada Lovelace"
    assert body["user"]["is_active"] is True and body["user"]["is_verified"] is False
    assert body["tokens"]["token_type"] == "bearer"
    assert body["tokens"]["expires_in"] == get_settings().access_token_expire_minutes * 60
    # Nothing secret is ever serialized.
    assert "password" not in resp.text and "hashed_password" not in resp.text

    stored = (await db.execute(text("SELECT hashed_password FROM users"))).scalar_one()
    assert stored.startswith("$argon2id$") and PASSWORD not in stored

    # The refresh token is stored only as a SHA-256 digest.
    raw = body["tokens"]["refresh_token"]
    row = (await db.execute(text("SELECT id, token_hash FROM refresh_tokens"))).one()
    assert row.token_hash == hash_refresh_token(raw)
    assert raw not in (row.token_hash, row.id)

    # Default preferences were created with the account.
    prefs = await client.get(
        f"{API}/users/me/preferences",
        headers={"Authorization": f"Bearer {body['tokens']['access_token']}"},
    )
    assert prefs.status_code == 200 and prefs.json()["timezone"] == "UTC"


async def test_register_rejects_duplicates_case_insensitively(client, make_user):
    await make_user("taken", email="taken@example.com")
    dup_email = await client.post(f"{API}/auth/register", json={
        "username": "different", "email": "TAKEN@example.com", "password": PASSWORD})
    assert dup_email.status_code == 409
    assert dup_email.json()["error"]["code"] == "email_taken"
    dup_name = await client.post(f"{API}/auth/register", json={
        "username": "TAKEN", "email": "new@example.com", "password": PASSWORD})
    assert dup_name.status_code == 409
    assert dup_name.json()["error"]["code"] == "username_taken"


async def test_concurrent_duplicate_registration_creates_one_account(client, db):
    body = {"username": "racer", "email": "racer@example.com", "password": PASSWORD}
    results = await asyncio.gather(
        *[client.post(f"{API}/auth/register", json=body) for _ in range(4)]
    )
    assert sorted(r.status_code for r in results) == [201, 409, 409, 409]
    assert (await db.execute(text("SELECT count(*) FROM users"))).scalar_one() == 1


async def test_register_validation(client):
    cases = [
        {"username": "ab", "email": "a@example.com", "password": PASSWORD},  # short name
        {"username": "bad name!", "email": "a@example.com", "password": PASSWORD},
        {"username": "admin", "email": "a@example.com", "password": PASSWORD},  # reserved
        {"username": "valid_name", "email": "not-an-email", "password": PASSWORD},
        {"username": "valid_name", "email": "a@example.com", "password": "short1"},
        {"username": "valid_name", "email": "a@example.com", "password": "nodigitshere"},
        {"username": "valid_name", "email": "a@example.com", "password": "1234567890"},
        {"username": "valid_name", "email": "a@example.com"},  # missing password
        {"username": "valid_name", "email": "a@example.com", "password": PASSWORD,
         "is_verified": True},  # unknown field (mass-assignment attempt)
    ]
    for body in cases:
        resp = await client.post(f"{API}/auth/register", json=body)
        assert resp.status_code == 422, body
        error = resp.json()["error"]
        assert error["code"] == "validation_error" and error["details"]


async def test_validation_errors_never_echo_the_password(client):
    secret = "leaky-password-without-digits"
    resp = await client.post(f"{API}/auth/register", json={
        "username": "valid_name", "email": "a@example.com", "password": secret})
    assert resp.status_code == 422
    assert secret not in resp.text


# --- Login ---

async def test_login_with_email_or_username(client, user):
    for identifier in (user.email, user.username, user.email.upper()):
        resp = await client.post(
            f"{API}/auth/login", json={"identifier": identifier, "password": PASSWORD})
        assert resp.status_code == 200, identifier
        assert resp.json()["user"]["id"] == user.id
        assert resp.json()["user"]["last_login_at"] is not None


async def test_login_failures_are_indistinguishable(client, user):
    wrong_password = await client.post(
        f"{API}/auth/login", json={"identifier": user.email, "password": "Wrong-pass1"})
    unknown_user = await client.post(
        f"{API}/auth/login", json={"identifier": "ghost@example.com", "password": PASSWORD})
    assert wrong_password.status_code == unknown_user.status_code == 401
    a, b = wrong_password.json()["error"], unknown_user.json()["error"]
    assert (a["code"], a["message"]) == (b["code"], b["message"])
    assert a["code"] == "invalid_credentials"


async def test_deactivated_account_cannot_log_in_or_use_tokens(client, user, db):
    await db.execute(text("UPDATE users SET is_active = false"))
    await db.commit()
    login = await client.post(
        f"{API}/auth/login", json={"identifier": user.email, "password": PASSWORD})
    assert login.status_code == 401
    assert login.json()["error"]["code"] == "invalid_credentials"
    assert (await client.get(f"{API}/auth/me", headers=user.headers)).status_code == 401
    refresh = await client.post(
        f"{API}/auth/refresh", json={"refresh_token": user.refresh_token})
    assert refresh.status_code == 401


# --- Access-token validation ---

async def test_me_returns_current_user(client, user):
    resp = await client.get(f"{API}/auth/me", headers=user.headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == user.id


async def test_protected_route_requires_token(client):
    resp = await client.get(f"{API}/auth/me")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "not_authenticated"
    assert resp.headers["www-authenticate"] == "Bearer"


async def test_expired_access_token_is_rejected(client, user):
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    token = _forge({"sub": user.id, "iat": int(past.timestamp()),
                    "exp": int((past + timedelta(minutes=15)).timestamp())})
    resp = await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "token_expired"


async def test_access_token_issued_by_server_expires(client, user, clock):
    """A token minted 16 minutes ago (15-minute lifetime) no longer works."""
    clock.set(datetime.now(timezone.utc) - timedelta(minutes=16))
    stale = await client.post(
        f"{API}/auth/login", json={"identifier": user.email, "password": PASSWORD})
    assert stale.status_code == 200
    token = stale.json()["tokens"]["access_token"]
    resp = await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "token_expired"


async def test_invalid_tokens_are_rejected(client, user):
    valid = user.access_token
    header, payload, signature = valid.split(".")
    candidates = {
        "garbage": "not-a-jwt",
        "empty": "",
        "tampered signature": f"{header}.{payload}.{signature[:-4]}AAAA",
        "wrong secret": _forge({"sub": user.id}, secret="x" * 48),
        "unsigned (alg=none)": jwt.encode(
            {"sub": user.id, "type": "access", "ver": 0, "exp": 9999999999, "iat": 1},
            key=None, algorithm="none"),
        "wrong type": _forge({"sub": user.id, "type": "refresh"}),
        "wrong issuer": _forge({"sub": user.id, "iss": "someone-else"}),
        "unknown user": _forge({"sub": str(uuid.uuid4())}),
        "non-uuid subject": _forge({"sub": "1 OR 1=1"}),
        "stale token version": _forge({"sub": user.id, "ver": 99}),
        "refresh token used as access token": user.refresh_token,
    }
    for name, token in candidates.items():
        resp = await client.get(
            f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 401, name
    wrong_scheme = await client.get(
        f"{API}/auth/me", headers={"Authorization": f"Basic {valid}"})
    assert wrong_scheme.status_code == 401


# --- Refresh rotation ---

async def test_refresh_rotates_the_token(client, user):
    first = await client.post(
        f"{API}/auth/refresh", json={"refresh_token": user.refresh_token})
    assert first.status_code == 200
    tokens = first.json()
    assert tokens["refresh_token"] != user.refresh_token
    me = await client.get(
        f"{API}/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.status_code == 200
    # The rotated token keeps working for the next rotation.
    second = await client.post(
        f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert second.status_code == 200


async def test_refresh_token_reuse_revokes_the_whole_family(client, user, db):
    rotated = (await client.post(
        f"{API}/auth/refresh", json={"refresh_token": user.refresh_token})).json()

    # An attacker (or a stale client) replays the already-used token.
    replay = await client.post(
        f"{API}/auth/refresh", json={"refresh_token": user.refresh_token})
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "invalid_refresh_token"

    # Reuse burns the legitimate successor too: the session must log in again.
    successor = await client.post(
        f"{API}/auth/refresh", json={"refresh_token": rotated["refresh_token"]})
    assert successor.status_code == 401
    live = (await db.execute(
        text("SELECT count(*) FROM refresh_tokens WHERE revoked_at IS NULL"))).scalar_one()
    assert live == 0


async def test_reuse_in_one_session_does_not_affect_other_devices(client, user):
    other_device = (await client.post(
        f"{API}/auth/login", json={"identifier": user.email, "password": PASSWORD})).json()
    await client.post(f"{API}/auth/refresh", json={"refresh_token": user.refresh_token})
    await client.post(f"{API}/auth/refresh", json={"refresh_token": user.refresh_token})  # reuse
    still_ok = await client.post(
        f"{API}/auth/refresh", json={"refresh_token": other_device["tokens"]["refresh_token"]})
    assert still_ok.status_code == 200


async def test_concurrent_refresh_yields_at_most_one_new_token(client, user):
    results = await asyncio.gather(*[
        client.post(f"{API}/auth/refresh", json={"refresh_token": user.refresh_token})
        for _ in range(5)
    ])
    assert [r.status_code for r in results].count(200) == 1


async def test_expired_refresh_token_is_rejected(client, user, clock):
    clock.set(datetime.now(timezone.utc) + timedelta(days=31))
    resp = await client.post(
        f"{API}/auth/refresh", json={"refresh_token": user.refresh_token})
    assert resp.status_code == 401


async def test_malformed_refresh_tokens_are_rejected(client, user):
    token_id = user.refresh_token.split(".")[0]
    for bad in ("nonsense", f"{token_id}.wrong-secret", f"{'0' * 32}.{'a' * 64}", "a.b"):
        resp = await client.post(f"{API}/auth/refresh", json={"refresh_token": bad})
        assert resp.status_code == 401, bad
    assert (await client.post(f"{API}/auth/refresh", json={})).status_code == 422


# --- Logout / revocation ---

async def test_logout_revokes_the_refresh_token(client, user):
    resp = await client.post(
        f"{API}/auth/logout", json={"refresh_token": user.refresh_token})
    assert resp.status_code == 204
    refresh = await client.post(
        f"{API}/auth/refresh", json={"refresh_token": user.refresh_token})
    assert refresh.status_code == 401
    # Unknown tokens also get 204: the endpoint reveals nothing.
    unknown = await client.post(f"{API}/auth/logout", json={"refresh_token": "x.y"})
    assert unknown.status_code == 204


async def test_logout_all_invalidates_every_token(client, user):
    second = (await client.post(
        f"{API}/auth/login", json={"identifier": user.email, "password": PASSWORD})).json()
    second_headers = {"Authorization": f"Bearer {second['tokens']['access_token']}"}

    resp = await client.post(f"{API}/auth/logout-all", headers=user.headers)
    assert resp.status_code == 204

    # Access tokens stop working immediately, on every device.
    assert (await client.get(f"{API}/auth/me", headers=user.headers)).status_code == 401
    assert (await client.get(f"{API}/auth/me", headers=second_headers)).status_code == 401
    for token in (user.refresh_token, second["tokens"]["refresh_token"]):
        r = await client.post(f"{API}/auth/refresh", json={"refresh_token": token})
        assert r.status_code == 401
    # Logging in again works.
    again = await client.post(
        f"{API}/auth/login", json={"identifier": user.email, "password": PASSWORD})
    assert again.status_code == 200


async def test_logout_all_requires_authentication(client):
    assert (await client.post(f"{API}/auth/logout-all")).status_code == 401


# --- Change password ---

async def test_change_password(client, user):
    new_password = "Brand-new-pass9"
    wrong = await client.post(f"{API}/auth/change-password", headers=user.headers, json={
        "current_password": "Not-the-pass1", "new_password": new_password})
    assert wrong.status_code == 401

    same = await client.post(f"{API}/auth/change-password", headers=user.headers, json={
        "current_password": PASSWORD, "new_password": PASSWORD})
    assert same.status_code == 422

    weak = await client.post(f"{API}/auth/change-password", headers=user.headers, json={
        "current_password": PASSWORD, "new_password": "weak"})
    assert weak.status_code == 422

    ok = await client.post(f"{API}/auth/change-password", headers=user.headers, json={
        "current_password": PASSWORD, "new_password": new_password})
    assert ok.status_code == 200
    fresh = ok.json()

    # Old credentials and old tokens are dead; the returned pair works.
    assert (await client.get(f"{API}/auth/me", headers=user.headers)).status_code == 401
    old_refresh = await client.post(
        f"{API}/auth/refresh", json={"refresh_token": user.refresh_token})
    assert old_refresh.status_code == 401
    old_login = await client.post(
        f"{API}/auth/login", json={"identifier": user.email, "password": PASSWORD})
    assert old_login.status_code == 401
    me = await client.get(
        f"{API}/auth/me", headers={"Authorization": f"Bearer {fresh['access_token']}"})
    assert me.status_code == 200
    new_login = await client.post(
        f"{API}/auth/login", json={"identifier": user.email, "password": new_password})
    assert new_login.status_code == 200


async def test_login_prunes_expired_refresh_tokens(client, user, db, clock):
    clock.set(utc(2030, 1, 1))  # far beyond the 30-day refresh lifetime
    resp = await client.post(
        f"{API}/auth/login", json={"identifier": user.email, "password": PASSWORD})
    assert resp.status_code == 200
    remaining = (await db.execute(text("SELECT count(*) FROM refresh_tokens"))).scalar_one()
    assert remaining == 1  # only the token just issued
