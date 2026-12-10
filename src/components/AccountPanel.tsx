import React, { useState } from 'react';
import { Flame, Heart, LogOut, Trophy, X } from 'lucide-react';
import { ApiError, ApiUser, Dashboard } from '../api/client';
import { Topic } from '../types';

type Mode = 'signin' | 'register';

interface AccountPanelProps {
  user: ApiUser | null;
  dashboard: Dashboard | null;
  favorites: Topic[];
  onSignIn: (identifier: string, password: string) => Promise<void>;
  onRegister: (input: { username: string; email: string; password: string }) => Promise<void>;
  onSignOut: () => void;
  onOpenTopic: (topic: Topic) => void;
  onClose: () => void;
}

/** Turn an API failure into one sentence a person can act on. */
function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'validation_error' && error.details.length > 0) {
      return error.details.map((d) => d.message).join(' ');
    }
    if (error.code === 'invalid_credentials') return 'Wrong email, username or password.';
    if (error.code === 'rate_limited') return 'Too many attempts. Wait a minute and try again.';
    return error.message;
  }
  return 'Could not reach the server. Check your connection and try again.';
}

function formatMinutes(seconds: number): string {
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.round(seconds / 60);
  return minutes < 60 ? `${minutes}m` : `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

export const AccountPanel: React.FC<AccountPanelProps> = ({
  user,
  dashboard,
  favorites,
  onSignIn,
  onRegister,
  onSignOut,
  onOpenTopic,
  onClose,
}) => {
  const [mode, setMode] = useState<Mode>('signin');
  const [identifier, setIdentifier] = useState('');
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      if (mode === 'signin') await onSignIn(identifier.trim(), password);
      else await onRegister({ username: username.trim(), email: email.trim(), password });
      setPassword('');
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  };

  const unlocked = dashboard?.achievements.items.filter((a) => a.unlocked) ?? [];
  const nextUp = dashboard?.achievements.items
    .filter((a) => !a.unlocked)
    .sort((a, b) => b.progress_percent - a.progress_percent)[0];

  return (
    <aside className="account-panel" aria-label="Account">
      <div className="history-panel-head">
        <span>{user ? `Signed in as ${user.display_name}` : 'Your account'}</span>
        <button
          type="button"
          className="history-close-btn"
          onClick={onClose}
          aria-label="Close account panel"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {!user ? (
        <div className="account-guest">
          <p className="account-note">
            You are practising as a guest. Your stats stay in this browser only. Sign in to
            save sessions, streaks, favorites and achievements to your account.
          </p>

          <div className="account-tabs" role="tablist" aria-label="Account action">
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'signin'}
              className={`account-tab ${mode === 'signin' ? 'is-active' : ''}`}
              onClick={() => {
                setMode('signin');
                setError(null);
              }}
            >
              Sign in
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'register'}
              className={`account-tab ${mode === 'register' ? 'is-active' : ''}`}
              onClick={() => {
                setMode('register');
                setError(null);
              }}
            >
              Create account
            </button>
          </div>

          <form className="account-form" onSubmit={submit} noValidate>
            {mode === 'signin' ? (
              <label className="account-field">
                <span>Email or username</span>
                <input
                  type="text"
                  autoComplete="username"
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  required
                />
              </label>
            ) : (
              <>
                <label className="account-field">
                  <span>Username</span>
                  <input
                    type="text"
                    autoComplete="username"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    required
                  />
                </label>
                <label className="account-field">
                  <span>Email</span>
                  <input
                    type="email"
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    required
                  />
                </label>
              </>
            )}
            <label className="account-field">
              <span>Password</span>
              <input
                type="password"
                autoComplete={mode === 'signin' ? 'current-password' : 'new-password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
              {mode === 'register' && (
                <small>At least 8 characters, with a letter and a number.</small>
              )}
            </label>

            {error && (
              <p className="account-error" role="alert">
                {error}
              </p>
            )}

            <button type="submit" className="btn-solid account-submit" disabled={busy}>
              {busy ? 'One moment…' : mode === 'signin' ? 'Sign in' : 'Create account'}
            </button>
          </form>
        </div>
      ) : (
        <div className="account-signed-in">
          {dashboard ? (
            <>
              <dl className="account-stats">
                <div>
                  <dt>Sessions</dt>
                  <dd>{dashboard.totals.completed_sessions}</dd>
                </div>
                <div>
                  <dt>Time spoken</dt>
                  <dd>{formatMinutes(dashboard.totals.total_speaking_seconds)}</dd>
                </div>
                <div>
                  <dt>
                    <Flame className="w-3.5 h-3.5" aria-hidden="true" /> Streak
                  </dt>
                  <dd>
                    {dashboard.streak.current_streak}
                    <small> best {dashboard.streak.longest_streak}</small>
                  </dd>
                </div>
                <div>
                  <dt>Today</dt>
                  <dd>
                    {dashboard.today.completed}
                    <small> of {dashboard.today.goal}</small>
                  </dd>
                </div>
              </dl>

              <div className="account-section">
                <h3>
                  <Trophy className="w-3.5 h-3.5" aria-hidden="true" /> Achievements{' '}
                  <small>
                    {dashboard.achievements.unlocked_count} of {dashboard.achievements.total_count}
                  </small>
                </h3>
                {unlocked.length > 0 ? (
                  <ul className="account-chips">
                    {unlocked.map((a) => (
                      <li key={a.code} title={a.description}>
                        {a.name}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="account-note">Spin a topic to unlock your first one.</p>
                )}
                {nextUp && (
                  <p className="account-next">
                    Next: <strong>{nextUp.name}</strong> — {nextUp.current_value} of{' '}
                    {nextUp.threshold}
                    <span className="account-progress" aria-hidden="true">
                      <span style={{ width: `${nextUp.progress_percent}%` }} />
                    </span>
                  </p>
                )}
              </div>
            </>
          ) : (
            <p className="account-note">Loading your progress…</p>
          )}

          <div className="account-section">
            <h3>
              <Heart className="w-3.5 h-3.5" aria-hidden="true" /> Favorites{' '}
              <small>{favorites.length}</small>
            </h3>
            {favorites.length > 0 ? (
              <ul className="history-list">
                {favorites.map((t) => (
                  <li key={t.id}>
                    <button type="button" className="history-row" onClick={() => onOpenTopic(t)}>
                      <span className="history-row-prompt">{t.prompt}</span>
                      <span className="history-row-meta">
                        {t.category} · {t.difficulty}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="account-note">
                Tap the heart on a topic you would like to come back to.
              </p>
            )}
          </div>

          <button type="button" className="btn-line account-signout" onClick={onSignOut}>
            <LogOut className="w-4 h-4" />
            Sign out
          </button>
        </div>
      )}
    </aside>
  );
};
