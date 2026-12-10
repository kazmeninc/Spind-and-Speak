# SPIN & SPEAK — Backend

API for SPIN & SPEAK, a public-speaking practice app: spin for a random topic,
speak against the clock, and track real progress over time.

- **Stack:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, PostgreSQL 16
- **Auth:** Argon2id passwords, short-lived JWT access tokens, rotating refresh tokens with reuse detection
- **Runs anywhere Docker runs.** No Redis, queue or other services are needed.

| Document | Contents |
| --- | --- |
| [docs/API.md](docs/API.md) | Every endpoint, request/response shapes, error codes |
| [docs/FRONTEND_INTEGRATION.md](docs/FRONTEND_INTEGRATION.md) | Wiring the GitHub Pages frontend: base URL, CORS, auth flow, guest mode |
| `/docs`, `/redoc`, `/openapi.json` | Live OpenAPI documentation served by the API |

AI features (transcription, feedback, coaching) are intentionally **not**
implemented. See [Future AI integration](#future-ai-integration) for where they attach.

---

## Quick start

Requires Docker Desktop (or Docker Engine + Compose v2).

```bash
cd backend
cp .env.example .env
docker compose up --build
```

On start the API container applies migrations, seeds reference data and serves on
<http://localhost:8000>.

```bash
curl http://localhost:8000/health                       # {"status":"ok",...}
curl http://localhost:8000/ready                        # database + schema revision
curl "http://localhost:8000/api/v1/topics/random?category=humor-fun"
open http://localhost:8000/docs                         # interactive API docs
```

### Running the tests

```bash
docker compose --profile test run --rm test             # pytest
docker compose --profile test run --rm test ruff check app seed tests scripts migrations
```

The tests use a **separate database** (`spin_speak_test`) on the same PostgreSQL
server. Each run drops and recreates its schema, applies the Alembic migrations
from scratch, seeds twice (to prove seeding is repeatable) and then exercises the
real ASGI app over HTTPX. The suite refuses to run against any database whose
name does not end in `_test`.

### Running without Docker for the API

```bash
docker compose up -d db                                  # PostgreSQL only
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]" -c requirements.lock
alembic upgrade head && python -m seed.run
uvicorn app.main:app --reload
pytest
```

---

## Architecture

```
app/
  main.py                 app factory, CORS, health/readiness, OpenAPI metadata
  core/
    config.py             environment-based settings (validated; strict in production)
    security.py           Argon2id, JWT, refresh-token primitives
    middleware.py         request IDs, access log, security headers, safe 500s
    exceptions.py         domain errors + the single error envelope
    rate_limit.py         sliding-window limiter for credential endpoints
    logging.py            structured JSON logs with secret scrubbing
  api/
    dependencies.py       DB session, current user / optional user
    v1/endpoints/         thin route handlers (validation + delegation only)
  schemas/                Pydantic request/response contracts
  services/               business logic (auth, topics, sessions, statistics, achievements, ...)
  repositories/           SQL: random selection, aggregation, token storage
  models/                 SQLAlchemy models
  db/                     engine/session, declarative base
  utils/                  clock (single source of time), streak arithmetic
migrations/               Alembic environment + versions
seed/                     idempotent reference data (categories, topics, achievements)
scripts/                  container entrypoint, DB role bootstrap, topic import tool
tests/                    pytest + HTTPX suite
```

Request flow: **route handler → service → repository → PostgreSQL**. Handlers
contain no business logic. Each request gets one database session; services own
the transaction and commit once.

### Key design decisions

| Topic | Decision | Why |
| --- | --- | --- |
| Token transport | Access + refresh tokens in JSON; `Authorization: Bearer` header; no cookies | The frontend (GitHub Pages) and the API are on different sites. Cross-site cookies need `SameSite=None` and are blocked by default in Safari and increasingly elsewhere. Header tokens work everywhere and remove the CSRF surface entirely. |
| Refresh tokens | Opaque, 384 bits of entropy, stored as SHA-256 digest, rotated on every use | A database leak exposes no usable token. A replayed (stolen) token revokes its whole family. |
| Immediate revocation | `token_version` on the user, embedded in each JWT | "Log out everywhere" and password changes kill outstanding access tokens instantly, without a token blacklist. |
| Random selection | `ORDER BY random()` (weighted variant for wildcard mode) executed in PostgreSQL | Truly server-side; the bank is never loaded into application memory. Appropriate for a curated bank of hundreds to low thousands of rows. |
| No-repeat | Per-user history table + per-user advisory lock around pick-and-record | Two simultaneous spins can never receive the same topic. |
| Session timing | Server timestamps only; pause/resume intervals accumulated server-side | The client's reported duration is never trusted. The browser timer needs no heartbeat calls. |
| Statistics | `speaking_sessions` is the source of truth; `user_daily_stats` is a rollup **recomputed** (not incremented) in the same transaction as each session change | Retries and duplicate requests cannot double-count; the rollup cannot drift. |
| "Which day?" | Each session stores `local_date` in the user's timezone at creation | Streaks follow the user's midnight, not UTC's, and history does not shift if the user later changes timezone. |
| Enumerations | `VARCHAR` + `CHECK` constraints | Adding a value is a cheap constraint swap, not `ALTER TYPE`. |
| Rate limiting | In-process sliding window | No Redis required for a single deployment unit. Limits are per worker process; see Known limitations. |

---

## Database schema

All primary keys for user-facing resources are UUIDs. Every user-owned table
references `users(id) ON DELETE CASCADE`.

| Table | Purpose | Notable constraints / indexes |
| --- | --- | --- |
| `users` | Accounts | unique `email`, unique `username` (both stored lower-case); `token_version` |
| `user_preferences` | One row per user | unique `user_id`; checks on duration and goal; `preferred_categories` JSONB |
| `refresh_tokens` | Hashed refresh tokens | `id` (token identifier), `token_hash`, `family_id`, `expires_at`, `revoked_at`, `replaced_by` |
| `categories` | 17 topic categories | unique `name`, unique `slug`, `display_order`, `is_active` |
| `topics` | 254 speaking prompts | unique `slug`; FK `category_id` (`RESTRICT`); checks on `difficulty`, `challenge_type`; composite filter index |
| `speaking_sessions` | One practice attempt | FK `user_id` (`CASCADE`), `topic_id`/`category_id` (`SET NULL`); **topic snapshot** columns; `local_date`; partial index on open sessions |
| `session_events` | Lifecycle events with JSONB `metadata` | FK `session_id` (`CASCADE`); 2–5 rows per session, never per timer tick |
| `user_topic_history` | Every topic served to a user | FK `session_id` (`SET NULL`); index `(user_id, selected_at)` |
| `favorite_topics` | Saved topics | unique `(user_id, topic_id)` |
| `user_daily_stats` | Per-user, per-day rollup | unique `(user_id, date)` |
| `achievements` | Definitions: `code`, `metric`, `threshold` | unique `code` |
| `user_achievements` | Unlocks | unique `(user_id, achievement_id)` makes unlocking idempotent |

**Topic snapshot.** A session copies `topic_title`, `category_name`, `difficulty`
and `challenge_type` at creation, so history stays readable if a topic is later
edited or removed.

**Vocabulary.** Category, difficulty and challenge-type values match the deployed
frontend (`src/types.ts`) exactly, so the API is a drop-in data source:

- Difficulty: `Easy`, `Medium`, `Hard`, `Wildcard`
- Challenge type (the UI's "speaking lens"): `Persuade` (defend your position),
  `Debate` (take a side / oppose), `Storytell` (storytelling), `Analyze` (explain a
  concept), `Reframe` (hypothetical / flip the lens), `Inspire` (open discussion)
- Categories: the frontend's 16 plus **Humor & Fun** (the funny bank). The
  frontend combines some names from the original brief — e.g. *Business &
  Entrepreneurship*, *Society & Culture*, *Abstract & Imagination*, and
  *Controversial Discussions* for debate — and those combined names are what is seeded.

---

## Migrations

```bash
docker compose run --rm api alembic upgrade head        # apply
docker compose run --rm api alembic current             # show revision
docker compose run --rm api alembic downgrade -1        # roll back one step
docker compose run --rm api alembic check               # models and schema in sync?

# After changing a model:
docker compose --profile test run --rm \
  -e DATABASE_URL=postgresql+asyncpg://spin:spin_dev_password@db:5432/spin_speak \
  test alembic revision --autogenerate -m "describe the change"
```

| Revision | Contents |
| --- | --- |
| `0001` | All tables, foreign keys, unique and check constraints |
| `0002` | Composite and partial indexes for the hot query paths |

Both are reversible. The container entrypoint runs `alembic upgrade head` before
serving. `create_all()` is never used.

## Seeding

```bash
docker compose run --rm api python -m seed.run
```

Seeds 17 categories, 254 topics and 12 achievements from `seed/data/*.json`.
Rows are upserted on natural keys (category id, topic slug, achievement code), so
the command is safe to run repeatedly and on every deploy (`SEED_ON_START=true`).
Editing the JSON and re-running updates existing rows. A topic that an operator
has deactivated (`is_active = false`) stays deactivated. The seed script
validates the data (no duplicate slugs or prompts, valid enums) before writing.

`seed/data/topics.json` is generated from the frontend bank so both stay
identical: `python backend/scripts/import_frontend_topics.py`.

---

## Environment variables

| Variable | Default | Notes |
| --- | --- | --- |
| `APP_ENV` | `development` | `production` enables HSTS and strict config validation |
| `APP_DEBUG` | `false` | Must be `false` in production |
| `DOCS_ENABLED` | `true` | Serve `/docs`, `/redoc`, `/openapi.json` |
| `DATABASE_URL` | local dev URL | `postgresql+asyncpg://user:pass@host:5432/db` |
| `MIGRATION_DATABASE_URL` | unset | Optional schema-owner URL for Alembic + seeding |
| `TEST_DATABASE_URL` | local `spin_speak_test` | Tests only; name must end in `_test` |
| `JWT_SECRET` | dev placeholder | **Required in production**, at least 32 characters |
| `JWT_ALGORITHM` | `HS256` | `HS256`, `HS384` or `HS512` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `30` | |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated origins; `*` rejected in production |
| `RATE_LIMIT_ENABLED` | `true` | |
| `RATE_LIMIT_AUTH_PER_MINUTE` | `10` | Per client IP, per endpoint |
| `MIN_SESSION_DURATION_SECONDS` / `MAX_SESSION_DURATION_SECONDS` | `30` / `1800` | Allowed speaking durations |
| `NO_REPEAT_WINDOW` | `40` | Recent distinct topics excluded from random picks |
| `WILDCARD_WEIGHT` | `2.0` | Weight of Wildcard topics in wildcard mode |
| `SEED_ON_START`, `WEB_CONCURRENCY`, `PORT`, `FORWARDED_ALLOW_IPS` | `false`, `2`, `8000`, `127.0.0.1` | Read by `scripts/start.sh` |

In production the app **refuses to start** with a missing/short `JWT_SECRET`, a
wildcard CORS origin, or debug mode on.

---

## Security

- **Passwords:** Argon2id (64 MiB, t=3, p=4), hashed off the event loop. Never logged or returned.
- **Login:** one generic `invalid_credentials` error; a dummy hash is verified for unknown accounts so response time does not reveal whether an account exists.
- **JWT:** algorithm pinned, issuer checked, `exp`/`iat`/`sub`/`type`/`ver` required; unsigned (`alg: none`) and wrong-type tokens are rejected.
- **Refresh tokens:** stored hashed, single-use, rotated; reuse revokes the token family.
- **Authorization:** every user-scoped query filters on the authenticated user's id. The API exposes only `/me`-style resources — no route accepts another user's id. Another user's session returns `404`, not `403`, so ids cannot be probed.
- **Input:** all bodies are validated by Pydantic; write models reject unknown fields, so server-owned fields (`status`, `actual_duration_seconds`, `is_verified`, …) cannot be mass-assigned. All SQL is parameterized through SQLAlchemy.
- **CORS:** explicit origin allow-list, no credentials, no wildcard.
- **Rate limiting:** register, login, refresh and change-password, per IP and endpoint, with `Retry-After`.
- **Errors:** unhandled exceptions return a generic 500 envelope with a request id; traces go to the server log only. Validation errors never echo the rejected input.
- **Logs:** structured JSON, request-id correlated, query strings not logged, secret-bearing keys redacted.
- **Database:** `docker-compose.prod.yml` runs the API as a role that can only read/write rows; a separate role owns the schema and runs migrations.
- **Container:** runs as a non-root user.
- **HTTPS:** terminate TLS at your reverse proxy or platform. In production the API sends HSTS and trusts `X-Forwarded-*` only from `FORWARDED_ALLOW_IPS`.

**Account deletion.** `DELETE /api/v1/users/me` (password required) permanently
removes the user and, by cascade, their preferences, refresh tokens, sessions and
session events, topic history, favorites, daily statistics and achievements.
Shared reference data is untouched. No soft-deleted copy is retained.

---

## Deployment

The API is a single stateless container plus PostgreSQL. It does not depend on
any particular cloud.

### Option A — a VPS with Docker

```bash
git clone <repo> && cd <repo>/backend
cp .env.example .env
# Set at least: JWT_SECRET, POSTGRES_PASSWORD, MIGRATOR_DB_PASSWORD, APP_DB_PASSWORD,
#               CORS_ORIGINS=https://kazmeninc.github.io
docker compose -f docker-compose.prod.yml up -d --build
curl http://127.0.0.1:8000/ready
```

`docker-compose.prod.yml` has no default secrets, does not publish PostgreSQL,
creates least-privilege database roles on first start, and binds the API to
`127.0.0.1:8000`. Put a TLS reverse proxy in front. With Caddy this is the
entire configuration (certificates are automatic):

```
api.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

Updating: `git pull && docker compose -f docker-compose.prod.yml up -d --build`
(migrations run automatically before the new version serves).

### Option B — a managed container service + managed PostgreSQL

1. Build and push the image from `backend/Dockerfile`.
2. Create a PostgreSQL database (developed and tested on 16). Optionally create the two roles from
   `scripts/init-db-roles.sh`.
3. Set `APP_ENV=production`, `DATABASE_URL`, (`MIGRATION_DATABASE_URL`),
   `JWT_SECRET`, `CORS_ORIGINS`, and `FORWARDED_ALLOW_IPS` for the platform's proxy.
4. Container port `8000`; liveness probe `GET /health`; readiness probe `GET /ready`.
5. The default command (`scripts/start.sh`) migrates and then starts
   `uvicorn app.main:app --workers $WEB_CONCURRENCY --proxy-headers`. To run
   migrations as a separate release step instead, run `alembic upgrade head`
   there and start the container with the `uvicorn` command directly.

### Backup and restore

```bash
# Backup (custom format, compressed). Schedule daily and copy off the host.
docker compose -f docker-compose.prod.yml exec -T db \
  pg_dump -U postgres -d spin_speak -Fc > backups/spin_speak_$(date +%F).dump

# Restore into an empty database
docker compose -f docker-compose.prod.yml exec -T db \
  pg_restore -U postgres -d spin_speak --clean --if-exists < backups/spin_speak_2026-12-10.dump
```

Test a restore periodically; an untested backup is not a backup. Data lives in the
named volume `pgdata`, which survives `docker compose down` (it is removed only by
`down -v`). On a managed database, enable automated backups and point-in-time
recovery instead. Reference data can always be rebuilt with `python -m seed.run`;
only user data needs backing up.

---

## Known limitations

- **Rate limits are per process.** With several workers or replicas each keeps its
  own counters, so the effective limit is multiplied. Add a limit at the reverse
  proxy, or back `RateLimiter` with a shared store, before scaling out.
- **No email.** There is no email verification or password-reset flow
  (`is_verified` exists but nothing sets it). A user who forgets their password
  cannot recover the account yet.
- **Concurrent refresh from two tabs** using the same refresh token is treated as
  reuse and signs that session out. The provided frontend client avoids this with
  a single-flight refresh within a tab; two tabs refreshing in the same instant
  can still collide.
- **Registration reveals whether an email is taken** (`409 email_taken`). Login
  does not. Closing this fully requires an email-confirmation flow.
- **Very short sessions count.** Completing a session after a few seconds counts
  as a completed session (and toward a streak). There is deliberately no quality
  or minimum-effort judgment.
- **`local_date` is fixed at creation.** A session that starts at 23:59 and ends
  at 00:01 counts for the day it started.
- **Open sessions are closed lazily.** A session left open (tab closed) stays
  open until the user creates their next session, when it is marked abandoned.
- **`ORDER BY random()`** scans the filtered pool; revisit at roughly 100k+ topics.
- **No public deployment exists.** The API runs locally (Docker). The GitHub
  Pages site therefore runs in guest mode until an API is deployed and the
  `VITE_API_BASE_URL` repository variable is set.
- **Frontend coverage is partial.** Sign-in, server-side spins, session
  recording, favorites and an account summary are wired. There are no screens
  yet for preferences, change password, delete account, the session history
  list or statistics charts.
- **Guest progress is not migrated** into an account on sign-up.
- **A session interrupted by a page reload is not resumed** by the frontend; it
  is abandoned when the next one starts. The API supports resuming.
- **No admin API** for managing topics; content changes go through the seed files.

## Future AI integration

AI is out of scope and nothing here fakes it: there are no AI endpoints, no
placeholder scores, and no audio is collected or stored.

The design leaves these attachment points:

- **Per-session analysis.** `speaking_sessions.id` is the anchor. A future module
  adds its own tables (for example `session_transcripts`, `session_analyses` with
  pace / filler-word / feedback JSONB) with a foreign key to the session. The
  session table itself needs no changes.
- **Triggering.** `sessions.complete_session` is the single place a session
  becomes final; an analysis job would be enqueued there (after commit).
  `session_events` already supports new event types with JSONB metadata.
- **New API surface.** Add a router such as `api/v1/endpoints/analysis.py` and a
  `services/analysis/` package; nothing existing has to move.
- **Achievements and statistics.** New achievements on new metrics are one seed
  row plus one entry in `services/achievements.compute_metrics`.
- **Personalization.** `user_preferences` and the per-user history/statistics
  tables already hold the signals a coaching or recommendation module would read.
- **Audio.** Recording requires an explicit product decision, user consent, a
  retention policy and object storage. None exists today by design.
