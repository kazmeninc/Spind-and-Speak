"""Test harness.

* Uses a SEPARATE PostgreSQL database (TEST_DATABASE_URL, name must end in
  `_test`). It is dropped/re-created, migrated with Alembic and seeded before
  the suite, so migrations and seeding are tested on every run.
* Requests go through the real ASGI app via HTTPX; nothing is mocked.
* User-owned tables are truncated between tests; reference data stays.
"""
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# --- Environment must be set before the application is imported --------------
_DEFAULT_TEST_URL = "postgresql+asyncpg://spin:spin_dev_password@localhost:5432/spin_speak_test"
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", _DEFAULT_TEST_URL)
if not TEST_DATABASE_URL.rsplit("/", 1)[-1].split("?")[0].endswith("_test"):
    raise RuntimeError("TEST_DATABASE_URL must point at a database whose name ends in '_test'")

os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["APP_ENV"] = "test"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["CORS_ORIGINS"] = "http://localhost:5173,https://example.github.io"
os.environ.setdefault("JWT_SECRET", "test-only-secret-not-used-anywhere-else-0123456789")

import httpx  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.rate_limit import auth_limiter  # noqa: E402
from app.db.session import dispose_engine, get_session_factory  # noqa: E402
from app.main import app  # noqa: E402
from app.utils import clock as clock_module  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]
API = "/api/v1"
PASSWORD = "Sup3rSecret!pw"


def pytest_sessionstart(session):
    """Build the test database from nothing: create -> migrate -> seed."""
    env = {**os.environ, "PYTHONPATH": str(BACKEND_DIR)}
    for cmd in (
        [sys.executable, "-m", "tests.prepare_db"],
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        [sys.executable, "-m", "seed.run"],
        [sys.executable, "-m", "seed.run"],  # twice: seeding must be repeatable
    ):
        result = subprocess.run(cmd, cwd=BACKEND_DIR, env=env, capture_output=True, text=True)
        if result.returncode != 0:
            pytest.exit(
                f"Test database setup failed: {' '.join(cmd)}\n{result.stdout}\n{result.stderr}",
                returncode=1,
            )


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _engine_lifecycle():
    yield
    await dispose_engine()


@pytest_asyncio.fixture(autouse=True)
async def _clean_user_data():
    """Each test starts with no users (cascades to every user-owned table)."""
    async with get_session_factory()() as db:
        await db.execute(text("TRUNCATE TABLE users RESTART IDENTITY CASCADE"))
        await db.execute(text("UPDATE topics SET is_active = true WHERE NOT is_active"))
        await db.commit()
    auth_limiter.reset()
    yield


@pytest_asyncio.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest_asyncio.fixture
async def db():
    async with get_session_factory()() as session:
        yield session


@pytest.fixture
def settings():
    """Mutable settings; any change is undone after the test."""
    s = get_settings()
    snapshot = s.model_dump()
    yield s
    for key, value in snapshot.items():
        setattr(s, key, value)


class Clock:
    """Controls the server clock used by the business logic."""

    def __init__(self, monkeypatch):
        self._monkeypatch = monkeypatch
        self.now: datetime | None = None

    def set(self, moment: datetime) -> datetime:
        assert moment.tzinfo is not None
        self.now = moment
        self._monkeypatch.setattr(clock_module, "_now_provider", lambda: self.now)
        return moment

    def advance(self, **delta) -> datetime:
        assert self.now is not None, "call clock.set() first"
        self.now = self.now + timedelta(**delta)
        return self.now


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


def utc(year, month, day, hour=12, minute=0, second=0) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)


class Account:
    def __init__(self, payload: dict, username: str, email: str):
        self.user = payload["user"]
        self.id = payload["user"]["id"]
        self.username = username
        self.email = email
        self.password = PASSWORD
        self.access_token = payload["tokens"]["access_token"]
        self.refresh_token = payload["tokens"]["refresh_token"]

    @property
    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.access_token}"}


@pytest.fixture
def make_user(client):
    """Register a new account through the API. Tokens are issued with the real
    clock, so call this before freezing time."""
    counter = 0

    async def _make(username: str | None = None, **overrides) -> Account:
        nonlocal counter
        counter += 1
        username = username or f"speaker{counter}"
        email = overrides.pop("email", f"{username}@example.com")
        body = {"username": username, "email": email, "password": PASSWORD, **overrides}
        resp = await client.post(f"{API}/auth/register", json=body)
        assert resp.status_code == 201, resp.text
        return Account(resp.json(), username, email)

    return _make


@pytest_asyncio.fixture
async def user(make_user) -> Account:
    return await make_user()


@pytest_asyncio.fixture
async def other_user(make_user) -> Account:
    return await make_user("intruder")


@pytest_asyncio.fixture
async def topics(client) -> list[dict]:
    """The full seeded topic bank."""
    items, page = [], 1
    while True:
        resp = await client.get(f"{API}/topics", params={"page": page, "page_size": 100})
        assert resp.status_code == 200, resp.text
        data = resp.json()
        items.extend(data["items"])
        if page >= data["pages"]:
            return items
        page += 1


async def run_session(
    client, account: Account, topic_id: str, clock: Clock, *,
    speak_seconds: int = 60, selected: int = 120, finish: str = "complete",
) -> dict:
    """Create -> start -> (speak) -> complete/abandon. Requires a set clock."""
    resp = await client.post(
        f"{API}/sessions", headers=account.headers,
        json={"topic_id": topic_id, "selected_duration_seconds": selected},
    )
    assert resp.status_code == 201, resp.text
    session_id = resp.json()["id"]
    resp = await client.post(f"{API}/sessions/{session_id}/start", headers=account.headers)
    assert resp.status_code == 200, resp.text
    clock.advance(seconds=speak_seconds)
    resp = await client.post(f"{API}/sessions/{session_id}/{finish}", headers=account.headers)
    assert resp.status_code == 200, resp.text
    return resp.json()
