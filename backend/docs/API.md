# SPIN & SPEAK API reference

Base URL: `https://<your-api-host>` · all application routes are under `/api/v1`.

The authoritative, always-current contract is the OpenAPI document served by the
API itself: `/docs` (Swagger UI), `/redoc`, `/openapi.json`. This page is the
human overview.

## Conventions

| | |
| --- | --- |
| Format | JSON in, JSON out. Send `Content-Type: application/json` with bodies. |
| Auth | `Authorization: Bearer <access_token>` |
| IDs | UUID strings. Topics also have a stable `slug` such as `hum-07`. |
| Times | ISO 8601 UTC (`2026-12-10T18:48:35Z`). Dates are `YYYY-MM-DD` in the user's timezone. |
| Durations | Always whole seconds. |
| Request ID | Every response has `X-Request-ID`. Send your own to correlate; quote it in bug reports. |

**Pagination.** List endpoints take `page` (1-based) and `page_size` (default 20,
max 100) and return:

```json
{ "items": [], "total": 254, "page": 1, "page_size": 20, "pages": 13 }
```

**Sorting.** `sort=<field>` ascending, `sort=-<field>` descending.

**Errors.** Every non-2xx response has this shape:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": [
      { "field": "password", "location": "body",
        "message": "Password must be 8-128 characters", "type": "value_error" }
    ],
    "request_id": "3646ca3c6e05486d9caab88259fb532a"
  }
}
```

Branch on `error.code`, show `error.message`. `details` appears for validation errors.

| Status | Codes | Meaning |
| --- | --- | --- |
| 401 | `not_authenticated`, `token_expired`, `invalid_token`, `invalid_credentials`, `invalid_refresh_token` | Missing/expired/invalid credentials |
| 404 | `not_found`, `topic_not_found`, `session_not_found`, `no_topics_available` | Unknown resource, or one that is not yours |
| 409 | `email_taken`, `username_taken`, `account_exists`, `session_not_started`, `session_already_completed`, `session_abandoned` | Conflict with current state |
| 422 | `validation_error`, `unknown_category`, `invalid_sort`, `invalid_date_range`, `date_range_too_large`, `too_many_exclusions` | Invalid input |
| 429 | `rate_limited` | Too many attempts; honour `Retry-After` (seconds) |
| 500 | `internal_error` | Unexpected failure; report the `request_id` |
| 503 | `not_ready` | `/ready` only: database unavailable |

Access: 🔓 public · 👤 optional (guest allowed, more when signed in) · 🔒 requires sign-in.

---

## Operations

| | Endpoint | |
| --- | --- | --- |
| 🔓 | `GET /health` | Liveness. Does not touch the database. |
| 🔓 | `GET /ready` | Readiness: database reachable; returns the schema revision. |

## Authentication

| | Endpoint | Body | Returns |
| --- | --- | --- | --- |
| 🔓 | `POST /api/v1/auth/register` | `username`, `email`, `password`, `display_name?` | `201` `{ user, tokens }` |
| 🔓 | `POST /api/v1/auth/login` | `identifier` (email or username), `password` | `{ user, tokens }` |
| 🔓 | `POST /api/v1/auth/refresh` | `refresh_token` | new `tokens` |
| 🔓 | `POST /api/v1/auth/logout` | `refresh_token` | `204` |
| 🔒 | `POST /api/v1/auth/logout-all` | – | `204` |
| 🔒 | `GET /api/v1/auth/me` | – | `user` |
| 🔒 | `POST /api/v1/auth/change-password` | `current_password`, `new_password` | new `tokens` |

`tokens` is `{ access_token, refresh_token, token_type: "bearer", expires_in }`.

- **Username:** 3–30 characters, letters/digits/underscore, case-insensitive.
- **Password:** 8–128 characters with at least one letter and one digit.
- **Refresh** rotates: the old refresh token dies immediately. Presenting a used
  token again is treated as theft and revokes that whole login session.
- **Logout** ends one device's session. **Logout-all** and **change-password**
  end every session and invalidate access tokens immediately; change-password
  returns a fresh pair for the calling device.
- Register, login, refresh and change-password are rate limited (default 10/min
  per IP per endpoint).

## Users

| | Endpoint | Notes |
| --- | --- | --- |
| 🔒 | `GET /api/v1/users/me` | Profile |
| 🔒 | `PATCH /api/v1/users/me` | Any of `username`, `display_name` (1–80 chars), `avatar_url` (`https://` only; `null` clears) |
| 🔒 | `GET /api/v1/users/me/preferences` | |
| 🔒 | `PATCH /api/v1/users/me/preferences` | Partial update, see below |
| 🔒 | `DELETE /api/v1/users/me` | Body `{ "password": "..." }`. Permanently deletes the account and all its data. `204` |

Preferences:

| Field | Type | Rules |
| --- | --- | --- |
| `preferred_language` | string | `en`, `en-GB`, … |
| `default_speaking_duration` | int | seconds, 30–1800 |
| `default_difficulty` | enum or `null` | `null` = no preference |
| `preferred_categories` | string[] | category slugs; must exist |
| `sound_enabled` | bool | |
| `daily_practice_goal` | int | completed sessions per day, 1–20 |
| `timezone` | string | IANA name, e.g. `Asia/Kolkata`; drives day boundaries and streaks |

## Topics

| | Endpoint | Notes |
| --- | --- | --- |
| 👤 | `GET /api/v1/topics` | Paginated. Filters: `category` (slug, repeatable), `difficulty`, `challenge_type`, `q` (search). Sort: `slug`, `title`, `difficulty`, `created_at`. |
| 🔓 | `GET /api/v1/topics/categories` | Active categories with `topic_count` |
| 👤 | `GET /api/v1/topics/random` | The spin. See below. |
| 🔒 | `GET /api/v1/topics/history` | Topics served to me, newest first (paginated) |
| 🔒 | `GET /api/v1/topics/favorites` | My favorites (paginated) |
| 👤 | `GET /api/v1/topics/{topic_id}` | |
| 👤 | `GET /api/v1/topics/by-slug/{slug}` | Look up by stable key (e.g. `hum-10`); how the frontend maps its bundled topics to API ids |
| 🔒 | `POST /api/v1/topics/{topic_id}/favorite` | Idempotent |
| 🔒 | `DELETE /api/v1/topics/{topic_id}/favorite` | Idempotent, `204` |

Topic:

```json
{
  "id": "77eaea0f-fd58-579c-a60d-c22fd6b60963",
  "slug": "hum-10",
  "title": "Is a hot dog a sandwich? Take a side and defend it with complete seriousness.",
  "description": null,
  "category": { "id": 17, "name": "Humor & Fun", "slug": "humor-fun" },
  "difficulty": "Medium",
  "challenge_type": "Debate",
  "is_favorite": null
}
```

`is_favorite` is `null` for guests and `true`/`false` when signed in.
Values: `difficulty` ∈ `Easy | Medium | Hard | Wildcard`;
`challenge_type` ∈ `Persuade | Analyze | Storytell | Debate | Inspire | Reframe`.

### `GET /api/v1/topics/random`

| Query | Default | Meaning |
| --- | --- | --- |
| `category` | – | Slug; repeat to allow several |
| `difficulty` | – | |
| `challenge_type` | – | |
| `wildcard` | `false` | Surprise mode: ignore the three filters, draw from the whole bank, Wildcard-difficulty topics twice as likely |
| `exclude_ids` | – | Topic ids to avoid (repeatable, max 200). How a guest avoids repeats. |
| `exclude_recent` | `true` | Signed-in: also skip my recently served topics |

```json
{
  "topic": { "...": "..." },
  "pool_size": 30,
  "history_reset": false,
  "recorded": true,
  "newly_unlocked_achievements": []
}
```

- **Guest:** stateless. Nothing is stored; `recorded` is `false`.
- **Signed in:** the pick is saved to history (`recorded: true`) and the 40 most
  recently served topics are skipped. Simultaneous spins never return the same topic.
- **`history_reset: true`** means every matching topic had already been seen, so
  the no-repeat rule was relaxed for this pick (it still avoids the most recent
  half of that pool).
- `404 no_topics_available` if no active topic matches the filters.
- Unknown filter values are `422`, even in wildcard mode.
- An `Authorization` header that is present but invalid is `401` — the request is
  never silently treated as a guest.

## Speaking sessions 🔒

| Endpoint | Notes |
| --- | --- |
| `POST /api/v1/sessions` | Body `{ topic_id, selected_duration_seconds }` (30–1800). `201`; or `200` with the existing session if an unstarted one for that topic exists. |
| `GET /api/v1/sessions` | Paginated. Filters: `status`, `category`, `difficulty`, `challenge_type`, `start_date`, `end_date`. Sort: `created_at`, `completed_at`, `actual_duration_seconds`, `selected_duration_seconds` (default `-created_at`). |
| `GET /api/v1/sessions/{id}` | Session + lifecycle `events` |
| `POST /api/v1/sessions/{id}/start` | `CREATED → IN_PROGRESS` |
| `POST /api/v1/sessions/{id}/pause` | Stops the server-side clock |
| `POST /api/v1/sessions/{id}/resume` | Restarts it |
| `POST /api/v1/sessions/{id}/complete` | `→ COMPLETED`. Returns the session plus `newly_unlocked_achievements`. |
| `POST /api/v1/sessions/{id}/abandon` | `→ ABANDONED`. Optional body `{ "reason": "..." }`. |

```json
{
  "id": "…", "status": "IN_PROGRESS",
  "topic_id": "…", "topic_title": "…", "category_id": 17, "category_name": "Humor & Fun",
  "difficulty": "Medium", "challenge_type": "Debate",
  "selected_duration_seconds": 120, "actual_duration_seconds": null,
  "is_paused": false, "elapsed_active_seconds": 50, "remaining_seconds": 70,
  "local_date": "2026-12-10",
  "started_at": "2026-12-10T18:00:00Z", "completed_at": null,
  "created_at": "2026-12-10T17:59:58Z", "server_time": "2026-12-10T18:00:50Z"
}
```

**How time is measured.** Only server timestamps count. `actual_duration_seconds`
is the total time the session was running (pauses excluded), capped at
`selected_duration_seconds`. `/complete` accepts an optional
`client_reported_duration_seconds`, which is stored in the event log for
diagnostics and otherwise ignored. No calls are needed while the user is speaking.

**After a page refresh**, `GET /sessions/{id}` (or `active_session` on the
dashboard) returns `remaining_seconds` and `is_paused` to restore the timer.

**Transitions.**

| Request | on `CREATED` | on `IN_PROGRESS` (running) | on `IN_PROGRESS` (paused) | on `COMPLETED` | on `ABANDONED` |
| --- | --- | --- | --- | --- | --- |
| `start` | starts | no-op `200` | no-op `200` | `409` | `409` |
| `pause` | `409 session_not_started` | pauses | no-op `200` | `409` | `409` |
| `resume` | `409 session_not_started` | no-op `200` | resumes | `409` | `409` |
| `complete` | `409 session_not_started` | completes | completes | `409 session_already_completed` | `409 session_abandoned` |
| `abandon` | abandons | abandons | abandons | `409` | no-op `200` |

Repeating a request that already took effect is harmless, so retries and
double-clicks are safe. Completing twice is rejected so a session is never
counted twice.

**One open session.** Creating a session abandons any other unfinished session
(event reason `superseded`).

**Ownership.** Someone else's session id returns `404`.

## Dashboard and statistics 🔒

| Endpoint | Returns |
| --- | --- |
| `GET /api/v1/dashboard` | `user`, `today` (goal progress), `streak`, `totals`, `last_7_days`, `active_session`, `recent_sessions`, `achievements` |
| `GET /api/v1/statistics/overview` | Totals, completion rate, average duration, topics explored, top categories, streaks |
| `GET /api/v1/statistics/daily` | One zero-filled entry per day. Default last 30 days; max 366. |
| `GET /api/v1/statistics/weekly` | ISO weeks (Mon–Sun). Default last 12 weeks. |
| `GET /api/v1/statistics/monthly` | Calendar months. Default last 12 months. |
| `GET /api/v1/statistics/categories` | Sessions and speaking time per category |
| `GET /api/v1/statistics/streaks` | `current_streak`, `longest_streak`, `last_active_date`, `practiced_today`, `today`, `timezone` |
| `GET /api/v1/statistics/achievements` | Every achievement with `current_value`, `threshold`, `progress_percent`, `unlocked`, `unlocked_at` |

All except `streaks` and `achievements` accept `start_date` and `end_date`
(inclusive, `YYYY-MM-DD`).

**Definitions.**

- A session counts toward one day: the date, in the user's timezone, when it was created.
- **Speaking time** = sum of `actual_duration_seconds` over **completed** sessions.
- **Average session duration** = speaking time ÷ completed sessions.
- **Topics explored** = distinct topics with at least one session.
- An **active day** has at least one completed session.
- **Current streak** = consecutive active days ending today, or ending yesterday
  if today has no completed session yet. **Longest streak** = the longest such run ever.
- **Daily goal** = completed sessions today vs. `daily_practice_goal`.

Nothing in the API scores or rates how well someone spoke.

**Achievements.**

| Code | Unlocks when |
| --- | --- |
| `first_spin` | 1 topic served |
| `ten_topics_explored` / `fifty_topics_explored` | 10 / 50 different topics served |
| `first_completed_session` | 1 completed session |
| `five_sessions_completed` / `twenty_five_sessions_completed` | 5 / 25 completed sessions |
| `three_day_streak` / `seven_day_streak` / `thirty_day_streak` | longest streak reaches 3 / 7 / 30 days |
| `consistent_speaker` | completed sessions on 10 different days |
| `category_explorer` | completed sessions in 8 different categories |
| `hour_on_stage` | 3600 seconds of completed speaking time |

Unlocks are permanent. Newly unlocked achievements are returned once, in the
response of the spin or completion that earned them.
