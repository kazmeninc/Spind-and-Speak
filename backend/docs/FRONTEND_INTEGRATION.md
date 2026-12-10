# Frontend integration guide

How the GitHub Pages frontend (Vite + React, repo root) talks to this API.

**Current state.** The app is wired to the API through
[`src/api/client.ts`](../../src/api/client.ts) and
[`src/hooks/useSessionSync.ts`](../../src/hooks/useSessionSync.ts):

| In the app | What happens |
| --- | --- |
| Header "Sign in" | Register, sign in, sign out; the sign-in survives a reload |
| Spin (signed in) | The server picks the topic, records it and prevents repeats |
| Start / Pause / Resume / Finish | Mirrored to a server session; the server measures the time |
| Reset, change duration, Back | The open server session is abandoned (or completed, if the countdown had finished) |
| Heart on a revealed topic | Add / remove a favorite |
| Account panel | Sessions, time spoken, streak, daily goal, achievements, favorites |

Guests, and any build without `VITE_API_BASE_URL`, use the bundled topic bank
and `localStorage` exactly as before; the account button is not shown at all.

Not built yet: preferences (timezone, daily goal, default duration), change
password, delete account, session history list, and the statistics charts. The
endpoints exist; there is no screen for them.

## 1. Configure the API base URL

The client reads `VITE_API_BASE_URL` at build time.

```bash
# .env.local (git-ignored) for local development
VITE_API_BASE_URL=http://localhost:8000
```

For the GitHub Pages build, add a repository **variable** (Settings → Secrets and
variables → Actions → Variables) named `VITE_API_BASE_URL`. The build step in
`.github/workflows/deploy.yml` passes it through:

```yaml
      - name: Build
        run: npm run build
        env:
          VITE_API_BASE_URL: ${{ vars.VITE_API_BASE_URL }}
```

(That step is already in the workflow; only the variable needs setting.)

The API URL is not a secret — it is visible in every browser. **Never** put
`JWT_SECRET`, database credentials or any other backend secret in a `VITE_`
variable or anywhere in the frontend: everything in the bundle is public.

If the variable is unset, `isApiConfigured` is `false` and the app stays in
guest/demo mode, exactly as it works today.

## 2. CORS

Set `CORS_ORIGINS` on the API to the **origin** of the site: scheme and host only.

| Site URL | Origin to allow |
| --- | --- |
| `https://kazmeninc.github.io/Spind-and-Speak/` | `https://kazmeninc.github.io` |
| `http://localhost:5173` (Vite dev) | `http://localhost:5173` |

```
CORS_ORIGINS=https://kazmeninc.github.io,http://localhost:5173
```

A path or trailing slash will not match. The API must be served over **HTTPS**:
a page on `https://…github.io` cannot call an `http://` API (mixed content).

A CORS failure appears in the browser console as a blocked request with no
readable status. Check the origin value first.

## 3. Authentication flow

Tokens are sent in the `Authorization` header. Cookies are not used.

| Token | Lifetime | Where the client keeps it |
| --- | --- | --- |
| Access token (JWT) | 15 minutes | Memory only |
| Refresh token (opaque, rotating) | 30 days | `localStorage` (`spin_speak_refresh_v1`) |

```
register / login ──► { user, tokens }          store both tokens
any request      ──► Authorization: Bearer <access>
        401      ──► POST /auth/refresh { refresh_token }
                        200 ► store the NEW pair, retry the request once
                        401 ► clear tokens, user is signed out
page reload      ──► access token is gone ► refresh ► GET /auth/me
logout           ──► POST /auth/logout { refresh_token }, clear tokens
```

`src/api/client.ts` implements all of this: `register`, `login`, `logout`,
`restoreSession`, and a `request()` helper that attaches the token, refreshes on
`401`, and retries once.

**Rotation rule.** Each refresh token works exactly once. Always replace the
stored token with the one returned by `/auth/refresh`. Sending an old one again
is treated as theft and signs that login session out. The client therefore runs
refreshes single-flight (concurrent requests share one refresh call).

### CSRF, cookies and XSS

- **CSRF does not apply.** CSRF abuses credentials the browser attaches
  automatically (cookies). Nothing is attached automatically here: a request has
  no authority unless script on the allowed origin adds the header. For the same
  reason the API runs CORS with `allow_credentials` off.
- **Why not HttpOnly cookies?** The site (`github.io`) and the API are different
  sites, so the cookie would be third-party: it needs `SameSite=None; Secure`, is
  blocked by default in Safari and restricted elsewhere, and would bring CSRF
  back. If the frontend later moves to the same site as the API (for example
  `app.example.com` and `api.example.com`), switching the refresh token to an
  `HttpOnly; Secure; SameSite=Strict` cookie becomes the better choice.
- **The real risk is XSS.** Script running on the page could read the refresh
  token from `localStorage`. Mitigations in place: the access token is never
  persisted, refresh tokens rotate with reuse detection, "log out everywhere"
  revokes everything instantly. On the frontend: keep rendering user-supplied
  text through React (no `dangerouslySetInnerHTML`), avoid third-party scripts,
  and consider a Content-Security-Policy `<meta>` tag.

## 4. What needs an account

| Action in the app | Guest | Signed in | Endpoint |
| --- | --- | --- | --- |
| Browse categories and topics | ✅ | ✅ | `GET /topics/categories`, `GET /topics` |
| Spin for a random topic | ✅ stateless | ✅ saved to history | `GET /topics/random` |
| Avoid repeat topics | ✅ send `exclude_ids` | ✅ automatic | `GET /topics/random` |
| Run the speaking timer | ✅ local only | ✅ | – |
| Record a speaking session | ❌ | ✅ | `POST /sessions` + lifecycle |
| Session history | ❌ | ✅ | `GET /sessions` |
| Favorite topics | ❌ | ✅ | `/topics/{id}/favorite`, `GET /topics/favorites` |
| Streaks, statistics, achievements | ❌ (local stats only) | ✅ | `/dashboard`, `/statistics/*` |
| Preferences synced across devices | ❌ | ✅ | `/users/me/preferences` |

### Guest mode without silent data loss

- A guest's sessions exist only in the browser (`spin_speak_stats_v1`). Say so in
  the UI ("Sign in to save your progress") rather than implying it is saved.
- The API never downgrades a signed-in user to a guest: an expired or invalid
  token on a guest-capable endpoint returns `401`, the client refreshes and
  retries, and the spin is recorded. A request is anonymous only when it sends no
  `Authorization` header.
- If the API is unreachable, fall back to the bundled bank so the roller still
  works, and tell the user that this session is not being saved.
- Local guest statistics are **not** imported on sign-up: the server only counts
  sessions it timed itself. Tell users their saved history starts when they sign in.

## 5. Mapping the existing UI

| Frontend (`src/types.ts`) | API |
| --- | --- |
| `Topic.id` (`'tech-01'`) | `topic.slug` — use `topic.id` (UUID) in API calls |
| `Topic.prompt` | `topic.title` |
| `Topic.category` (name) | `topic.category.name`; filter with `topic.category.slug` |
| `Topic.difficulty` | `topic.difficulty` (same values) |
| `Topic.lens` | `topic.challenge_type` (same values) |
| Category filter `'ALL'` | omit `category` |
| Difficulty filter `'ALL'` | omit `difficulty` |
| Surprise mode | `wildcard=true` |
| `recentTopicIds` | guests: `exclude_ids`; signed in: handled by the server |
| `SessionStats.topicsCompleted` | `overview.completed_sessions` |
| `SessionStats.currentStreak` / `bestStreak` | `streaks.current_streak` / `longest_streak` |
| `SessionStats.totalMinutesSpoken` | `overview.total_speaking_seconds / 60` |
| Timer presets 1/2/3/5 min | `selected_duration_seconds` 60/120/180/300 |

## 6. Examples

```ts
import {
  ApiError, getRandomTopic, isApiConfigured, login, restoreSession, sessions,
} from './api/client';

// On app start: are we signed in?
const user = await restoreSession();            // null = guest

// Spin (guest or signed in)
const { topic, history_reset } = await getRandomTopic({
  category: ['humor-fun'],
  difficulty: 'Easy',
  excludeIds: user ? undefined : locallySeenTopicIds,
});

// A speaking session (signed in). The timer runs locally in between.
const session = await sessions.create(topic.id, 120);
await sessions.start(session.id);
// ... user speaks; optional sessions.pause(id) / sessions.resume(id) ...
const result = await sessions.complete(session.id);
result.actual_duration_seconds;                 // measured by the server
result.newly_unlocked_achievements;             // show a toast for each

// Leaving mid-speech
await sessions.abandon(session.id);

// After a page refresh: restore the timer from the server
const restored = await sessions.get(session.id);
startLocalTimer(restored.remaining_seconds, { paused: restored.is_paused });
```

Error handling:

```ts
try {
  await login(identifier, password);
} catch (err) {
  if (!(err instanceof ApiError)) throw err;    // network failure, CORS, ...
  switch (err.code) {
    case 'invalid_credentials': showError('Wrong email or password.'); break;
    case 'rate_limited':        showError('Too many attempts. Try again in a minute.'); break;
    case 'validation_error':    showFieldErrors(err.details); break;  // [{ field, message }]
    default:                    showError(err.message);
  }
}
```

Plain `fetch`, for reference:

```ts
const res = await fetch(`${API}/api/v1/topics/random?category=humor-fun`, {
  headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
});
const body = await res.json();
if (!res.ok) throw new Error(`${body.error.code}: ${body.error.message}`);
```

## 7. Error conventions

- Every failure is `{ "error": { code, message, details?, request_id } }`.
- Branch on `code` (stable); display `message` (human-readable).
- `401 token_expired` / `invalid_token`: refresh and retry once (the client does this).
- `409` on a session transition: the session is already in a final state — reload it with `sessions.get(id)`.
- `429`: wait for the `Retry-After` header (seconds).
- `5xx` or a network error: keep the app usable from local data and say that saving is unavailable.
- Include `request_id` (also in the `X-Request-ID` response header) in bug reports.

## 8. Local development

```bash
# Terminal 1
cd backend && cp .env.example .env && docker compose up --build

# Terminal 2 (repo root)
echo "VITE_API_BASE_URL=http://localhost:8000" > .env.local
npm run dev                      # http://localhost:5173 is allowed by default
```

OpenAPI for generating types: <http://localhost:8000/openapi.json>
(for example `npx openapi-typescript http://localhost:8000/openapi.json -o src/api/schema.d.ts`).
