"""Health, readiness, docs, error envelope, request IDs, CORS, seeding."""
from sqlalchemy import text

from tests.conftest import API


async def test_health(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


async def test_ready_reports_database_and_schema_revision(client):
    resp = await client.get("/ready")
    assert resp.status_code == 200
    body = resp.json()
    assert body["database"] == "ok"
    assert body["schema_revision"]  # migrations were applied by Alembic


async def test_openapi_and_docs_are_served(client):
    spec = (await client.get("/openapi.json")).json()
    paths = spec["paths"]
    for path in (
        "/api/v1/auth/register", "/api/v1/auth/login", "/api/v1/auth/refresh",
        "/api/v1/auth/logout", "/api/v1/auth/logout-all", "/api/v1/auth/me",
        "/api/v1/auth/change-password",
        "/api/v1/topics", "/api/v1/topics/{topic_id}", "/api/v1/topics/categories",
        "/api/v1/topics/random", "/api/v1/topics/history", "/api/v1/topics/favorites",
        "/api/v1/topics/by-slug/{slug}",
        "/api/v1/topics/{topic_id}/favorite",
        "/api/v1/sessions", "/api/v1/sessions/{session_id}",
        "/api/v1/sessions/{session_id}/start", "/api/v1/sessions/{session_id}/pause",
        "/api/v1/sessions/{session_id}/resume", "/api/v1/sessions/{session_id}/complete",
        "/api/v1/sessions/{session_id}/abandon",
        "/api/v1/dashboard", "/api/v1/statistics/overview", "/api/v1/statistics/daily",
        "/api/v1/statistics/weekly", "/api/v1/statistics/monthly",
        "/api/v1/statistics/categories", "/api/v1/statistics/streaks",
        "/api/v1/statistics/achievements",
        "/api/v1/users/me", "/api/v1/users/me/preferences",
        "/health", "/ready",
    ):
        assert path in paths, f"missing from OpenAPI: {path}"
    assert set(paths["/api/v1/users/me"]) >= {"get", "patch", "delete"}
    assert (await client.get("/docs")).status_code == 200


async def test_request_id_is_generated_and_echoed(client):
    generated = (await client.get("/health")).headers["x-request-id"]
    assert len(generated) >= 16
    echoed = await client.get("/health", headers={"X-Request-ID": "trace-abc-12345"})
    assert echoed.headers["x-request-id"] == "trace-abc-12345"
    # Unsafe incoming ids are replaced, not reflected.
    unsafe = await client.get("/health", headers={"X-Request-ID": "bad id\twith spaces"})
    assert unsafe.headers["x-request-id"] != "bad id\twith spaces"


async def test_unknown_route_uses_error_envelope(client):
    resp = await client.get(f"{API}/nope")
    assert resp.status_code == 404
    error = resp.json()["error"]
    assert error["code"] == "not_found"
    assert error["request_id"] == resp.headers["x-request-id"]


async def test_security_headers_present(client):
    headers = (await client.get("/health")).headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"


async def test_cors_allows_configured_origin_only(client):
    allowed = await client.options(
        f"{API}/topics/random",
        headers={"Origin": "https://example.github.io",
                 "Access-Control-Request-Method": "GET",
                 "Access-Control-Request-Headers": "authorization"},
    )
    assert allowed.headers["access-control-allow-origin"] == "https://example.github.io"
    # No wildcard and no credentialed CORS.
    assert allowed.headers["access-control-allow-origin"] != "*"
    assert "access-control-allow-credentials" not in allowed.headers

    denied = await client.options(
        f"{API}/topics/random",
        headers={"Origin": "https://evil.example",
                 "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in denied.headers

    simple = await client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in simple.headers


async def test_error_responses_carry_cors_headers(client):
    resp = await client.get(
        f"{API}/auth/me", headers={"Origin": "https://example.github.io"}
    )
    assert resp.status_code == 401
    assert resp.headers["access-control-allow-origin"] == "https://example.github.io"


async def test_seed_data_is_complete_and_not_duplicated(db):
    """conftest seeds twice; counts prove the seed is idempotent."""
    counts = {
        table: (await db.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one()
        for table in ("categories", "topics", "achievements")
    }
    assert counts["categories"] == 17
    assert counts["topics"] >= 250
    assert counts["achievements"] >= 6
    duplicates = (await db.execute(text(
        "SELECT count(*) FROM (SELECT lower(title) FROM topics "
        "GROUP BY lower(title) HAVING count(*) > 1) d"
    ))).scalar_one()
    assert duplicates == 0
    humor = (await db.execute(text(
        "SELECT count(*) FROM topics t JOIN categories c ON c.id = t.category_id "
        "WHERE c.slug = 'humor-fun'"
    ))).scalar_one()
    assert humor == 30
