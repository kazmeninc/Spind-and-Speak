import { useCallback, useEffect, useRef, useState } from 'react';
import gsap from 'gsap';
import { useGSAP } from '@gsap/react';
import {
  Volume2,
  VolumeX,
  History,
  X,
  ChevronDown,
  Sparkles,
  ArrowUpRight,
  Mic,
  Layers,
  Music,
  Music2,
  UserRound,
} from 'lucide-react';
import logoSrc from '../assets/Spin & Speak_ Own the Stage.png';
import {
  CATEGORIES,
  Category,
  CategoryFilter,
  DIFFICULTIES,
  DifficultyFilter,
  MachinePhase,
  SessionStats,
  Topic,
} from './types';
import { selectRandomTopic } from './utils/topicEngine';
import { soundEngine } from './utils/soundEngine';
import { TopicRoller } from './components/TopicRoller';
import { TopicRevealPanel } from './components/TopicRevealPanel';
import { SpeakingStage } from './components/SpeakingStage';
import { AccountPanel } from './components/AccountPanel';
import { TOPICS } from './data/topics';
import {
  AchievementUnlock,
  ApiError,
  ApiSession,
  ApiTopic,
  ApiUser,
  Dashboard,
  addFavorite,
  getDashboard,
  getRandomTopic,
  isApiConfigured,
  listFavorites,
  login,
  logout,
  register,
  removeFavorite,
  restoreSession,
} from './api/client';
import { createTopicIdResolver, useSessionSync } from './hooks/useSessionSync';

gsap.registerPlugin(useGSAP);

const STATS_STORAGE_KEY = 'spin_speak_stats_v1';
const THEME_STORAGE_KEY = 'spin_speak_theme_v1';

const TOPIC_BY_ID = new Map(TOPICS.map((t) => [t.id, t]));

/** 'Humor & Fun' -> 'humor-fun' (matches the category slugs seeded in the API). */
const categorySlug = (name: string): string =>
  name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '');

/** Prefer the bundled topic; fall back to the API record for topics newer than this build. */
function toLocalTopic(api: ApiTopic): Topic {
  return (
    TOPIC_BY_ID.get(api.slug) ?? {
      id: api.slug,
      prompt: api.title,
      category: api.category.name as Category,
      difficulty: api.difficulty,
      lens: api.challenge_type,
    }
  );
}

function formatSpoken(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return m > 0 ? `${m}m ${String(s).padStart(2, '0')}s` : `${s}s`;
}

type ToastTone = 'info' | 'success' | 'warn';
interface Toast {
  id: number;
  text: string;
  tone: ToastTone;
}

function loadStats(): SessionStats {
  try {
    const raw = localStorage.getItem(STATS_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<SessionStats>;
      return {
        topicsCompleted: parsed.topicsCompleted ?? 0,
        currentStreak: parsed.currentStreak ?? 0,
        bestStreak: parsed.bestStreak ?? 0,
        totalMinutesSpoken: parsed.totalMinutesSpoken ?? 0,
      };
    }
  } catch {
    // Ignore storage errors
  }
  return {
    topicsCompleted: 0,
    currentStreak: 0,
    bestStreak: 0,
    totalMinutesSpoken: 0,
  };
}

function loadDarkMode(): boolean {
  try {
    return localStorage.getItem(THEME_STORAGE_KEY) === 'dark';
  } catch {
    return false;
  }
}

export function App() {
  const shellRef = useRef<HTMLDivElement>(null);
  const introRef = useRef<HTMLDivElement>(null);
  const diffTrackRef = useRef<HTMLDivElement>(null);
  const diffThumbRef = useRef<HTMLSpanElement>(null);

  const [showIntro, setShowIntro] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false;
    return !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  });

  const [categoryFilter, setCategoryFilter] = useState<CategoryFilter>('ALL');
  const [difficultyFilter, setDifficultyFilter] =
    useState<DifficultyFilter>('ALL');
  const [surpriseMode, setSurpriseMode] = useState<boolean>(false);

  const [phase, setPhase] = useState<MachinePhase>('idle');
  const [currentTopic, setCurrentTopic] = useState<Topic | null>(null);
  const [spinNonce, setSpinNonce] = useState<number>(0);

  const [recentTopicIds, setRecentTopicIds] = useState<string[]>([]);
  const [recentTopics, setRecentTopics] = useState<Topic[]>([]);
  const [showHistory, setShowHistory] = useState<boolean>(false);

  const [selectedMinutes, setSelectedMinutes] = useState<number>(2);
  const [muted, setMuted] = useState<boolean>(() => soundEngine.isMuted());
  const [darkMode, setDarkMode] = useState<boolean>(loadDarkMode);
  const [stats, setStats] = useState<SessionStats>(loadStats);

  // ---- Account (only active when VITE_API_BASE_URL is configured) ----
  const [user, setUser] = useState<ApiUser | null>(null);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [favoriteIds, setFavoriteIds] = useState<Set<string>>(() => new Set());
  const [showAccount, setShowAccount] = useState<boolean>(false);
  const [spinPending, setSpinPending] = useState<boolean>(false);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const spinBusyRef = useRef<boolean>(false);
  const toastIdRef = useRef<number>(0);
  const lastSyncWarningRef = useRef<number>(0);
  const topicIds = useRef(createTopicIdResolver()).current;

  const notify = useCallback((text: string, tone: ToastTone = 'info') => {
    const id = ++toastIdRef.current;
    setToasts((prev) => [...prev.slice(-3), { id, text, tone }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 5000);
  }, []);

  const announceAchievements = useCallback(
    (unlocked: AchievementUnlock[] | undefined) => {
      for (const a of unlocked ?? []) notify(`Achievement unlocked: ${a.name}`, 'success');
    },
    [notify]
  );

  /** A request failed while signed in: say so once, and drop to guest on 401. */
  const handleSyncError = useCallback(
    (error: unknown) => {
      if (error instanceof ApiError && error.status === 401) {
        setUser(null);
        notify('You have been signed out. This session is not being saved.', 'warn');
        return;
      }
      const now = Date.now();
      if (now - lastSyncWarningRef.current < 10000) return;
      lastSyncWarningRef.current = now;
      notify('Could not reach the server. This session may not be saved.', 'warn');
    },
    [notify]
  );

  const refreshAccount = useCallback(async () => {
    try {
      const [nextDashboard, favorites] = await Promise.all([getDashboard(), listFavorites()]);
      favorites.forEach((f) => topicIds.remember(f.slug, f.id));
      setDashboard(nextDashboard);
      setFavoriteIds(new Set(favorites.map((f) => f.slug)));
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) setUser(null);
    }
  }, [topicIds]);

  // Restore a saved sign-in on load.
  useEffect(() => {
    if (!isApiConfigured) return;
    let cancelled = false;
    void restoreSession().then((restored) => {
      if (!cancelled && restored) setUser(restored);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (user) {
      void refreshAccount();
    } else {
      setDashboard(null);
      setFavoriteIds(new Set());
    }
  }, [user, refreshAccount]);

  const sync = useSessionSync({
    enabled: user !== null,
    resolveTopicId: topicIds.resolve,
    onError: handleSyncError,
  });

  /** A server session just closed: report it and refresh the numbers. */
  const afterSessionClosed = useCallback(
    (result: ApiSession | null) => {
      if (!result) return;
      if (result.status === 'COMPLETED') {
        notify(`Session saved: ${formatSpoken(result.actual_duration_seconds ?? 0)} spoken.`, 'success');
        announceAchievements(result.newly_unlocked_achievements);
      }
      void refreshAccount();
    },
    [notify, announceAchievements, refreshAccount]
  );

  useEffect(() => {
    try {
      localStorage.setItem(STATS_STORAGE_KEY, JSON.stringify(stats));
    } catch {
      // Ignore storage errors
    }
  }, [stats]);

  useEffect(() => {
    try {
      localStorage.setItem(THEME_STORAGE_KEY, darkMode ? 'dark' : 'light');
    } catch {
      // Ignore storage errors
    }

    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) {
      const color =
        phase === 'speaking' ? '#121210' : darkMode ? '#0E0E0D' : '#FAF8F5';
      meta.setAttribute('content', color);
    }
  }, [darkMode, phase]);

  // Smoothly slide difficulty pill thumb on selection change
  useEffect(() => {
    const track = diffTrackRef.current;
    const thumb = diffThumbRef.current;
    if (!track || !thumb) return;

    const activeBtn = track.querySelector<HTMLButtonElement>(
      '.dock-diff-btn.is-active'
    );
    if (!activeBtn) return;

    const prefersReducedMotion =
      typeof window !== 'undefined' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    if (prefersReducedMotion) {
      gsap.set(thumb, {
        x: activeBtn.offsetLeft,
        width: activeBtn.offsetWidth,
      });
    } else {
      gsap.to(thumb, {
        x: activeBtn.offsetLeft,
        width: activeBtn.offsetWidth,
        duration: 0.28,
        ease: 'power3.out',
      });
    }
  }, [difficultyFilter, phase]);

  // Signature Opening Curtain + Staggered Stage Entrance
  useGSAP(
    () => {
      const prefersReducedMotion =
        typeof window !== 'undefined' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (prefersReducedMotion) return;

      const tl = gsap.timeline({
        onComplete: () => setShowIntro(false),
      });

      if (introRef.current) {
        tl.from('.intro-logo', {
          scale: 0.88,
          opacity: 0,
          duration: 0.42,
          ease: 'power3.out',
        })
          .fromTo(
            '.intro-line',
            { scaleX: 0 },
            { scaleX: 1, duration: 0.45, ease: 'power3.inOut' },
            '-=0.18'
          )
          .to(
            introRef.current,
            {
              yPercent: -100,
              duration: 0.52,
              ease: 'power4.inOut',
            },
            '+=0.1'
          );
      }

      tl.from(
        '.anim-enter',
        {
          y: 18,
          opacity: 0,
          duration: 0.5,
          stagger: 0.06,
          ease: 'power3.out',
          clearProps: 'transform,opacity',
        },
        '-=0.22'
      );
    },
    { scope: shellRef }
  );

  const triggerSpin = useCallback(() => {
    if (phase === 'spinning' || spinBusyRef.current) return;

    soundEngine.unlock();
    soundEngine.playButtonClick();
    soundEngine.playMachineStartup();

    const startSpin = (topic: Topic, resetHistory: boolean) => {
      setRecentTopicIds((prev) =>
        resetHistory ? [topic.id] : [...prev.slice(-39), topic.id]
      );
      setCurrentTopic(topic);
      setPhase('spinning');
      setSpinNonce((n) => n + 1);
      setShowHistory(false);
      setShowAccount(false);
    };

    const pickLocally = () => {
      const { topic, resetHistory } = selectRandomTopic({
        categoryFilter,
        difficultyFilter,
        surpriseMode,
        recentTopicIds,
      });
      startSpin(topic, resetHistory);
    };

    // Guests (and builds without an API) pick from the bundled bank.
    if (!user) {
      pickLocally();
      return;
    }

    // Signed in: the server picks, so the topic lands in the user's history
    // and never repeats across devices.
    spinBusyRef.current = true;
    setSpinPending(true);
    getRandomTopic({
      category: categoryFilter === 'ALL' ? undefined : [categorySlug(categoryFilter)],
      difficulty: difficultyFilter === 'ALL' ? undefined : difficultyFilter,
      wildcard: surpriseMode,
    })
      .then((result) => {
        topicIds.remember(result.topic.slug, result.topic.id);
        if (result.topic.is_favorite) {
          setFavoriteIds((prev) => new Set(prev).add(result.topic.slug));
        }
        announceAchievements(result.newly_unlocked_achievements);
        if (result.newly_unlocked_achievements.length > 0) void refreshAccount();
        startSpin(toLocalTopic(result.topic), result.history_reset);
      })
      .catch((error: unknown) => {
        // Never block the roller on the network: fall back and say so.
        if (error instanceof ApiError && error.status === 401) {
          setUser(null);
          notify('You have been signed out. Spinning as a guest.', 'warn');
        } else {
          notify('Could not reach the server. This spin is not saved to your history.', 'warn');
        }
        pickLocally();
      })
      .finally(() => {
        spinBusyRef.current = false;
        setSpinPending(false);
      });
  }, [
    phase,
    categoryFilter,
    difficultyFilter,
    surpriseMode,
    recentTopicIds,
    user,
    topicIds,
    announceAchievements,
    refreshAccount,
    notify,
  ]);

  const handleSpinComplete = useCallback(() => {
    setPhase('revealed');
    setRecentTopics((prev) => {
      if (!currentTopic) return prev;
      const deduped = prev.filter((t) => t.id !== currentTopic.id);
      return [currentTopic, ...deduped].slice(0, 12);
    });
  }, [currentTopic]);

  const handleToggleMute = () => {
    soundEngine.unlock();
    const next = !muted;
    soundEngine.setMuted(next);
    setMuted(next);
    if (!next) {
      soundEngine.playButtonClick();
    }
  };

  const handleToggleDarkMode = () => {
    soundEngine.unlock();
    soundEngine.playButtonClick();
    setDarkMode((d) => !d);
  };

  const handleFinishSession = useCallback(
    (minutes: number) => {
      setPhase('idle');
      if (user) {
        // Signed in: the server holds the record (and measured the real time).
        void sync.finish().then(afterSessionClosed);
        return;
      }
      // Guest: stats live in this browser only.
      setStats((prev) => {
        const nextStreak = prev.currentStreak + 1;
        return {
          topicsCompleted: prev.topicsCompleted + 1,
          currentStreak: nextStreak,
          bestStreak: Math.max(prev.bestStreak, nextStreak),
          totalMinutesSpoken: prev.totalMinutesSpoken + minutes,
        };
      });
    },
    [user, sync, afterSessionClosed]
  );

  const handleStartSpeaking = useCallback(() => {
    setPhase('speaking');
    setShowAccount(false);
    if (user && currentTopic) void sync.begin(currentTopic.id, selectedMinutes * 60);
  }, [user, currentTopic, selectedMinutes, sync]);

  /** Leave the stage without finishing (the timer state is lost). */
  const leaveStage = useCallback(
    (nextPhase: MachinePhase) => {
      if (user) void sync.discard('left_stage').then(afterSessionClosed);
      setPhase(nextPhase);
    },
    [user, sync, afterSessionClosed]
  );

  const handleSignIn = useCallback(
    async (identifier: string, password: string) => {
      const signedIn = await login(identifier, password);
      setUser(signedIn);
      setShowAccount(false);
      notify(`Welcome back, ${signedIn.display_name}. Your sessions are being saved.`, 'success');
    },
    [notify]
  );

  const handleRegister = useCallback(
    async (input: { username: string; email: string; password: string }) => {
      const created = await register(input);
      setUser(created);
      setShowAccount(false);
      notify('Account created. Your sessions are now saved to it.', 'success');
    },
    [notify]
  );

  const handleSignOut = useCallback(async () => {
    await sync.discard('signed_out');
    await logout();
    setUser(null);
    setShowAccount(false);
    notify('Signed out. You are practising as a guest.', 'info');
  }, [sync, notify]);

  const handleToggleFavorite = useCallback(async () => {
    const topic = currentTopic;
    if (!topic || !user) return;
    const wasFavorite = favoriteIds.has(topic.id);
    const apply = (favorite: boolean) =>
      setFavoriteIds((prev) => {
        const next = new Set(prev);
        if (favorite) next.add(topic.id);
        else next.delete(topic.id);
        return next;
      });
    apply(!wasFavorite); // optimistic
    try {
      const id = await topicIds.resolve(topic.id);
      if (wasFavorite) await removeFavorite(id);
      else await addFavorite(id);
    } catch {
      apply(wasFavorite);
      notify('Could not update your favorites. Try again.', 'warn');
    }
  }, [currentTopic, user, favoriteIds, topicIds, notify]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (phase === 'speaking' || phase === 'spinning' || showIntro) return;
      const tag = (e.target as HTMLElement)?.tagName;
      if (
        tag === 'INPUT' ||
        tag === 'SELECT' ||
        tag === 'TEXTAREA' ||
        tag === 'BUTTON'
      ) {
        return;
      }
      if (e.code === 'Space') {
        e.preventDefault();
        triggerSpin();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [phase, showIntro, triggerSpin]);

  return (
    <div
      ref={shellRef}
      className={`site-shell ${darkMode ? 'is-dark' : ''} ${
        phase === 'speaking' ? 'is-speaking-mode' : ''
      }`}
    >
      {/* Opening Curtain Animation */}
      {showIntro && (
        <div ref={introRef} className="intro-curtain" aria-hidden="true">
          <div className="intro-center">
            <div className="intro-notes">
              <Music className="w-4 h-4 intro-note note-1" />
              <Music2 className="w-4 h-4 intro-note note-2" />
              <Music className="w-4 h-4 intro-note note-3" />
            </div>
            <img src={logoSrc} alt="" className="intro-logo" />
            <div className="intro-eq">
              <span className="eq-bar bar-1" />
              <span className="eq-bar bar-2" />
              <span className="eq-bar bar-3" />
              <span className="eq-bar bar-4" />
              <span className="eq-bar bar-5" />
            </div>
            <div className="intro-line" />
          </div>
        </div>
      )}

      {/* Modern Architectural Header */}
      <header className="site-header anim-enter">
        <a
          href="#top"
          className="site-brand-logo"
          onClick={(e) => {
            e.preventDefault();
            if (phase === 'speaking') leaveStage('idle');
          }}
          aria-label="Spin & Speak Home"
        >
          <img
            src={logoSrc}
            alt="Spin & Speak — One spin. One topic. Own the stage."
            className="brand-logo-img"
          />
        </a>

        <nav className="site-nav" aria-label="Session utilities">
          <div className="nav-pill-group">
            <a className="nav-action-btn nav-about" href="./landing.html">
              About
            </a>
            <span className="nav-sep nav-about-sep" aria-hidden="true" />
            <span className="nav-stat">
              <span className="nav-stat-num">
                {user && dashboard
                  ? dashboard.totals.completed_sessions
                  : stats.topicsCompleted}
              </span>{' '}
              completed
            </span>

            {recentTopics.length > 0 && (
              <>
                <span className="nav-sep" aria-hidden="true" />
                <button
                  type="button"
                  className={`nav-action-btn ${showHistory ? 'is-active' : ''}`}
                  onClick={() => {
                    soundEngine.playButtonClick();
                    setShowAccount(false);
                    setShowHistory((v) => !v);
                  }}
                  aria-label="Topic history"
                >
                  <History className="w-3.5 h-3.5" />
                  <span>History</span>
                </button>
              </>
            )}

            <span className="nav-sep" aria-hidden="true" />

            <button
              type="button"
              className="nav-action-btn"
              onClick={handleToggleMute}
              aria-label={muted ? 'Unmute sound' : 'Mute sound'}
              title={muted ? 'Unmute sound' : 'Mute sound'}
            >
              {muted ? (
                <VolumeX className="w-3.5 h-3.5" />
              ) : (
                <Volume2 className="w-3.5 h-3.5" />
              )}
              <span>{muted ? 'Muted' : 'Sound'}</span>
            </button>

            <span className="nav-sep" aria-hidden="true" />

            {/* Mic Dark / Light Stage Mode Switch */}
            <button
              type="button"
              className={`mic-theme-btn ${darkMode ? 'is-stage-dark' : ''}`}
              onClick={handleToggleDarkMode}
              aria-label={
                darkMode ? 'Switch to light studio' : 'Switch to dark stage'
              }
              aria-pressed={darkMode}
              title={darkMode ? 'Stage Dark Mode (On)' : 'Light Studio Mode'}
            >
              <span className="mic-icon-wrap">
                <Mic className="w-3.5 h-3.5 mic-svg" />
                <span className="mic-live-dot" aria-hidden="true" />
              </span>
              <span className="mic-label">{darkMode ? 'Stage' : 'Studio'}</span>
            </button>

            {isApiConfigured && (
              <>
                <span className="nav-sep" aria-hidden="true" />
                <button
                  type="button"
                  className={`nav-action-btn account-btn ${
                    showAccount ? 'is-active' : ''
                  } ${user ? 'is-signed-in' : ''}`}
                  onClick={() => {
                    soundEngine.playButtonClick();
                    setShowHistory(false);
                    setShowAccount((v) => !v);
                  }}
                  aria-expanded={showAccount}
                  aria-label={user ? 'Your account' : 'Sign in'}
                >
                  <UserRound className="w-3.5 h-3.5" />
                  <span className="account-btn-label">
                    {user ? user.display_name : 'Sign in'}
                  </span>
                </button>
              </>
            )}
          </div>
        </nav>
      </header>

      {/* Topic History Drawer */}
      {showHistory && recentTopics.length > 0 && (
        <aside className="history-panel" aria-label="Topic history">
          <div className="history-panel-head">
            <span>Recent topics</span>
            <button
              type="button"
              className="history-close-btn"
              onClick={() => setShowHistory(false)}
              aria-label="Close history"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <ul className="history-list">
            {recentTopics.map((t) => (
              <li key={t.id}>
                <button
                  type="button"
                  className="history-row"
                  onClick={() => {
                    soundEngine.playButtonClick();
                    setCurrentTopic(t);
                    setPhase('revealed');
                    setShowHistory(false);
                  }}
                >
                  <span className="history-row-prompt">{t.prompt}</span>
                  <span className="history-row-meta">
                    {t.category} · {t.difficulty}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </aside>
      )}

      {/* Account Drawer */}
      {showAccount && isApiConfigured && (
        <AccountPanel
          user={user}
          dashboard={dashboard}
          favorites={TOPICS.filter((t) => favoriteIds.has(t.id))}
          onSignIn={handleSignIn}
          onRegister={handleRegister}
          onSignOut={() => void handleSignOut()}
          onOpenTopic={(t) => {
            soundEngine.playButtonClick();
            if (phase === 'speaking') leaveStage('revealed');
            else setPhase('revealed');
            setCurrentTopic(t);
            setShowAccount(false);
          }}
          onClose={() => setShowAccount(false)}
        />
      )}

      {/* Status messages */}
      <div className="toast-stack" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.tone}`}>
            {t.text}
          </div>
        ))}
      </div>

      {/* Main Content */}
      <main className="site-main">
        {phase === 'speaking' && currentTopic ? (
          <SpeakingStage
            topic={currentTopic}
            durationMinutes={selectedMinutes}
            onChangeDuration={setSelectedMinutes}
            onFinishSession={handleFinishSession}
            onBackToRoller={() => leaveStage('revealed')}
            onTimerRun={(fresh, minutes) => {
              if (!user) return;
              if (fresh) void sync.begin(currentTopic.id, minutes * 60);
              else void sync.resume();
            }}
            onTimerPause={() => void sync.pause()}
            onTimerReset={(reason) => void sync.discard(reason).then(afterSessionClosed)}
            onTimerComplete={sync.markTimerDone}
            saveNote={
              !isApiConfigured
                ? undefined
                : user
                ? 'Saving to your account. Your speaking time is measured by the server.'
                : 'Guest mode: this session stays in this browser. Sign in to save it.'
            }
          />
        ) : (
          <>
            {/* Modern Editorial Hero */}
            <section className="hero-block anim-enter">
              <h1 className="hero-title">
                Find something <em>worth</em> talking about.
              </h1>
              <p className="hero-copy">
                One random topic. Land on something unfamiliar? Look it up
                before you start the timer.
              </p>
            </section>

            {/* Studio Control Dock */}
            <section className="control-dock anim-enter" aria-label="Topic filters">
              <div className="dock-select-pill">
                <Layers className="w-3.5 h-3.5 dock-icon" aria-hidden="true" />
                <label htmlFor="category-select" className="sr-only">
                  Category
                </label>
                <select
                  id="category-select"
                  className="dock-select"
                  value={categoryFilter}
                  disabled={surpriseMode || phase === 'spinning'}
                  onChange={(e) => {
                    soundEngine.playButtonClick();
                    setCategoryFilter(e.target.value as CategoryFilter);
                  }}
                >
                  <option value="ALL">All {CATEGORIES.length} categories</option>
                  {CATEGORIES.map((cat) => (
                    <option key={cat} value={cat}>
                      {cat}
                    </option>
                  ))}
                </select>
                <ChevronDown
                  className="dock-chevron w-3.5 h-3.5"
                  aria-hidden="true"
                />
              </div>

              <div className="dock-divider" aria-hidden="true" />

              <div
                ref={diffTrackRef}
                className="dock-diff-track"
                role="group"
                aria-label="Difficulty"
              >
                <span
                  ref={diffThumbRef}
                  className="dock-diff-thumb"
                  aria-hidden="true"
                />
                <button
                  type="button"
                  disabled={surpriseMode || phase === 'spinning'}
                  className={`dock-diff-btn ${
                    difficultyFilter === 'ALL' ? 'is-active' : ''
                  }`}
                  onClick={() => {
                    soundEngine.playButtonClick();
                    setDifficultyFilter('ALL');
                  }}
                >
                  All
                </button>
                {DIFFICULTIES.map((diff) => (
                  <button
                    key={diff}
                    type="button"
                    disabled={surpriseMode || phase === 'spinning'}
                    className={`dock-diff-btn diff-${diff.toLowerCase()} ${
                      difficultyFilter === diff ? 'is-active' : ''
                    }`}
                    onClick={() => {
                      soundEngine.playButtonClick();
                      setDifficultyFilter(diff);
                    }}
                  >
                    <span className="diff-dot" aria-hidden="true" />
                    {diff}
                  </button>
                ))}
              </div>

              <div className="dock-divider" aria-hidden="true" />

              <button
                type="button"
                disabled={phase === 'spinning'}
                className={`dock-surprise-btn ${surpriseMode ? 'is-active' : ''}`}
                onClick={() => {
                  soundEngine.playButtonClick();
                  setSurpriseMode((v) => !v);
                }}
                aria-pressed={surpriseMode}
              >
                <Sparkles className="w-3.5 h-3.5 surprise-icon" />
                <span>Surprise</span>
              </button>
            </section>

            {/* Centerpiece Vertical Topic Roller */}
            <div className="roller-enter-wrap anim-enter">
              <TopicRoller
                targetTopic={currentTopic}
                spinNonce={spinNonce}
                isSpinning={phase === 'spinning'}
                hasRevealed={phase === 'revealed'}
                categoryFilter={categoryFilter}
                difficultyFilter={difficultyFilter}
                surpriseMode={surpriseMode}
                onSpinComplete={handleSpinComplete}
              />
            </div>

            {/* Primary SPIN Action */}
            {phase !== 'revealed' && (
              <div className="spin-action-row anim-enter">
                <button
                  type="button"
                  className={`spin-primary-btn ${
                    phase === 'spinning' || spinPending ? 'is-busy' : ''
                  }`}
                  disabled={phase === 'spinning' || spinPending}
                  onClick={triggerSpin}
                >
                  <span>
                    {phase === 'spinning' || spinPending ? 'Rolling…' : 'Spin'}
                  </span>
                  <ArrowUpRight className="w-4 h-4 spin-btn-arrow" />
                </button>
                <span className="spin-shortcut">Space</span>
              </div>
            )}

            {/* Unified Result Controls */}
            {phase === 'revealed' && currentTopic && (
              <TopicRevealPanel
                topic={currentTopic}
                selectedMinutes={selectedMinutes}
                onSelectMinutes={setSelectedMinutes}
                onStartSpeaking={handleStartSpeaking}
                onSpinAgain={triggerSpin}
                isFavorite={user ? favoriteIds.has(currentTopic.id) : undefined}
                onToggleFavorite={user ? () => void handleToggleFavorite() : undefined}
              />
            )}
          </>
        )}
      </main>
    </div>
  );
}

export default App;
