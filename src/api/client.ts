/**
 * SPIN & SPEAK API client (JWT auth layer).
 *
 * Token strategy
 *   - access token:  short-lived JWT, kept in memory only, sent as
 *                    `Authorization: Bearer <token>`
 *   - refresh token: rotating opaque token, kept in localStorage so a reload
 *                    stays signed in; every refresh replaces it
 *   No cookies are used, so there is no CSRF surface and the API does not need
 *   credentialed CORS. See backend/docs/FRONTEND_INTEGRATION.md.
 *
 * Guest mode
 *   If VITE_API_BASE_URL is not set, `isApiConfigured` is false and the app
 *   keeps working entirely from the bundled topic bank. Nothing here is
 *   required for the roller to spin.
 */
import type { Difficulty, SpeakingLens } from '../types';

export const API_BASE_URL: string = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '');
export const isApiConfigured = API_BASE_URL.length > 0;

const API = `${API_BASE_URL}/api/v1`;
const REFRESH_TOKEN_KEY = 'spin_speak_refresh_v1';

// ---------------------------------------------------------------- types

export interface ApiErrorDetail {
  field?: string;
  location?: string;
  message: string;
  type?: string;
}

/** Every non-2xx response: `{ error: { code, message, details?, request_id? } }`. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: ApiErrorDetail[] = [],
    readonly requestId?: string,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

export interface ApiUser {
  id: string;
  username: string;
  email: string;
  display_name: string;
  avatar_url: string | null;
  is_verified: boolean;
  created_at: string;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: 'bearer';
  expires_in: number;
}

export interface ApiTopic {
  id: string;
  slug: string;
  title: string;
  description: string | null;
  category: { id: number; name: string; slug: string };
  difficulty: Difficulty;
  challenge_type: SpeakingLens;
  is_favorite: boolean | null;
}

export interface AchievementUnlock {
  code: string;
  name: string;
  description: string;
  icon: string | null;
}

export interface RandomTopicResult {
  topic: ApiTopic;
  pool_size: number;
  history_reset: boolean;
  recorded: boolean;
  newly_unlocked_achievements: AchievementUnlock[];
}

export type SessionStatus = 'CREATED' | 'IN_PROGRESS' | 'COMPLETED' | 'ABANDONED';

export interface ApiSession {
  id: string;
  status: SessionStatus;
  topic_id: string | null;
  topic_title: string;
  category_name: string;
  difficulty: Difficulty;
  challenge_type: SpeakingLens;
  selected_duration_seconds: number;
  actual_duration_seconds: number | null;
  is_paused: boolean;
  elapsed_active_seconds: number;
  remaining_seconds: number;
  started_at: string | null;
  completed_at: string | null;
  newly_unlocked_achievements?: AchievementUnlock[];
}

export interface AchievementProgress extends AchievementUnlock {
  threshold: number;
  current_value: number;
  progress_percent: number;
  unlocked: boolean;
  unlocked_at: string | null;
}

export interface Dashboard {
  user: ApiUser;
  today: { date: string; goal: number; completed: number; remaining: number; progress_percent: number; goal_met: boolean };
  streak: { current_streak: number; longest_streak: number; practiced_today: boolean };
  totals: { total_sessions: number; completed_sessions: number; total_speaking_seconds: number; topics_explored: number };
  achievements: { unlocked_count: number; total_count: number; items: AchievementProgress[] };
}

interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface RandomTopicFilters {
  category?: string[];
  difficulty?: Difficulty;
  challengeType?: SpeakingLens;
  wildcard?: boolean;
  /** Guests: topic ids already seen in this browser. */
  excludeIds?: string[];
}

// ---------------------------------------------------------------- tokens

let accessToken: string | null = null;
let refreshInFlight: Promise<boolean> | null = null;

function readRefreshToken(): string | null {
  try {
    return localStorage.getItem(REFRESH_TOKEN_KEY);
  } catch {
    return null;
  }
}

function storeTokens(tokens: TokenPair | null): void {
  accessToken = tokens?.access_token ?? null;
  try {
    if (tokens) localStorage.setItem(REFRESH_TOKEN_KEY, tokens.refresh_token);
    else localStorage.removeItem(REFRESH_TOKEN_KEY);
  } catch {
    /* storage unavailable (private mode): stay signed in for this tab only */
  }
}

/** True when a session can be restored (a refresh token is stored). */
export const hasStoredSession = (): boolean => readRefreshToken() !== null;

// ---------------------------------------------------------------- transport

async function parseError(response: Response): Promise<ApiError> {
  try {
    const { error } = await response.json();
    return new ApiError(response.status, error.code, error.message, error.details, error.request_id);
  } catch {
    return new ApiError(response.status, 'http_error', response.statusText || 'Request failed');
  }
}

async function send(path: string, init: RequestInit, withAuth: boolean): Promise<Response> {
  const headers = new Headers(init.headers);
  if (init.body !== undefined) headers.set('Content-Type', 'application/json');
  if (withAuth && accessToken) headers.set('Authorization', `Bearer ${accessToken}`);
  return fetch(`${API}${path}`, { ...init, headers });
}

/**
 * Exchange the refresh token for a new pair. Single-flight: concurrent callers
 * share one request, because a refresh token can only be used once (replaying
 * it signs the whole session out).
 */
function refreshTokens(): Promise<boolean> {
  refreshInFlight ??= (async () => {
    const refreshToken = readRefreshToken();
    if (!refreshToken) return false;
    try {
      const response = await send(
        '/auth/refresh',
        { method: 'POST', body: JSON.stringify({ refresh_token: refreshToken }) },
        false,
      );
      if (!response.ok) {
        if (response.status === 401) storeTokens(null); // expired or revoked: signed out
        return false;
      }
      storeTokens((await response.json()) as TokenPair);
      return true;
    } catch {
      return false; // offline: keep the stored token and try again later
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE';
  body?: unknown;
  query?: Record<string, string | number | boolean | string[] | undefined>;
  /** 'required' fails fast when signed out; 'optional' sends a token if there is one. */
  auth?: 'required' | 'optional' | 'none';
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  if (!isApiConfigured) throw new ApiError(0, 'api_not_configured', 'The API is not configured');
  const { method = 'GET', body, query, auth = 'required' } = options;

  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value === undefined) continue;
    for (const item of Array.isArray(value) ? value : [value]) params.append(key, String(item));
  }
  const url = params.size ? `${path}?${params}` : path;
  const init: RequestInit = { method, body: body === undefined ? undefined : JSON.stringify(body) };

  const withAuth = auth !== 'none';
  if (withAuth && !accessToken && hasStoredSession()) await refreshTokens();
  if (auth === 'required' && !accessToken) {
    throw new ApiError(401, 'not_authenticated', 'Sign in to continue');
  }

  let response = await send(url, init, withAuth);
  if (response.status === 401 && withAuth && (await refreshTokens())) {
    response = await send(url, init, withAuth); // retry once with the new access token
  }
  if (!response.ok) throw await parseError(response);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

// ---------------------------------------------------------------- auth

interface AuthResponse {
  user: ApiUser;
  tokens: TokenPair;
}

export async function register(input: {
  username: string;
  email: string;
  password: string;
  display_name?: string;
}): Promise<ApiUser> {
  const result = await request<AuthResponse>('/auth/register', { method: 'POST', body: input, auth: 'none' });
  storeTokens(result.tokens);
  return result.user;
}

export async function login(identifier: string, password: string): Promise<ApiUser> {
  const result = await request<AuthResponse>('/auth/login', {
    method: 'POST',
    body: { identifier, password },
    auth: 'none',
  });
  storeTokens(result.tokens);
  return result.user;
}

/** Restore the signed-in user after a page load; null means guest. */
export async function restoreSession(): Promise<ApiUser | null> {
  if (!isApiConfigured || !hasStoredSession()) return null;
  try {
    return await request<ApiUser>('/auth/me');
  } catch {
    return null;
  }
}

export async function logout(): Promise<void> {
  const refreshToken = readRefreshToken();
  storeTokens(null); // sign out locally even if the network call fails
  if (refreshToken) {
    await request<void>('/auth/logout', {
      method: 'POST',
      body: { refresh_token: refreshToken },
      auth: 'none',
    }).catch(() => undefined);
  }
}

// ---------------------------------------------------------------- topics

/** Works for guests and signed-in users (history is only saved when signed in). */
export const getRandomTopic = (filters: RandomTopicFilters = {}): Promise<RandomTopicResult> =>
  request<RandomTopicResult>('/topics/random', {
    auth: 'optional',
    query: {
      category: filters.category,
      difficulty: filters.difficulty,
      challenge_type: filters.challengeType,
      wildcard: filters.wildcard || undefined,
      exclude_ids: filters.excludeIds,
    },
  });

/** Resolve a bundled topic (`'hum-07'`) to its API record (and UUID). */
export const getTopicBySlug = (slug: string): Promise<ApiTopic> =>
  request<ApiTopic>(`/topics/by-slug/${encodeURIComponent(slug)}`, { auth: 'optional' });

export const listFavorites = async (): Promise<ApiTopic[]> => {
  const page = await request<Page<{ favorited_at: string; topic: ApiTopic }>>('/topics/favorites', {
    query: { page_size: 100 },
  });
  return page.items.map((item) => item.topic);
};

export const getDashboard = (): Promise<Dashboard> => request<Dashboard>('/dashboard');

export const addFavorite = (topicId: string) =>
  request<{ topic_id: string; is_favorite: boolean }>(`/topics/${topicId}/favorite`, { method: 'POST' });

export const removeFavorite = (topicId: string) =>
  request<void>(`/topics/${topicId}/favorite`, { method: 'DELETE' });

// ---------------------------------------------------------------- sessions

/**
 * The timer runs in the browser; the server only needs these five calls and
 * measures the real duration itself from its own clock.
 */
export const sessions = {
  create: (topicId: string, durationSeconds: number) =>
    request<ApiSession>('/sessions', {
      method: 'POST',
      body: { topic_id: topicId, selected_duration_seconds: durationSeconds },
    }),
  get: (id: string) => request<ApiSession>(`/sessions/${id}`),
  start: (id: string) => request<ApiSession>(`/sessions/${id}/start`, { method: 'POST' }),
  pause: (id: string) => request<ApiSession>(`/sessions/${id}/pause`, { method: 'POST' }),
  resume: (id: string) => request<ApiSession>(`/sessions/${id}/resume`, { method: 'POST' }),
  complete: (id: string) => request<ApiSession>(`/sessions/${id}/complete`, { method: 'POST' }),
  abandon: (id: string, reason?: string) =>
    request<ApiSession>(`/sessions/${id}/abandon`, {
      method: 'POST',
      body: reason ? { reason } : undefined,
    }),
};
