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
} from 'lucide-react';
import logoSrc from '../assets/Spin & Speak_ Own the Stage.png';
import {
  CATEGORIES,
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

gsap.registerPlugin(useGSAP);

const STATS_STORAGE_KEY = 'spin_speak_stats_v1';
const THEME_STORAGE_KEY = 'spin_speak_theme_v1';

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
    if (phase === 'spinning') return;

    soundEngine.unlock();
    soundEngine.playButtonClick();
    soundEngine.playMachineStartup();

    const { topic, resetHistory } = selectRandomTopic({
      categoryFilter,
      difficultyFilter,
      surpriseMode,
      recentTopicIds,
    });

    setRecentTopicIds((prev) =>
      resetHistory ? [topic.id] : [...prev.slice(-39), topic.id]
    );
    setCurrentTopic(topic);
    setPhase('spinning');
    setSpinNonce((n) => n + 1);
    setShowHistory(false);
  }, [phase, categoryFilter, difficultyFilter, surpriseMode, recentTopicIds]);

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

  const handleFinishSession = useCallback((minutes: number) => {
    setStats((prev) => {
      const nextStreak = prev.currentStreak + 1;
      return {
        topicsCompleted: prev.topicsCompleted + 1,
        currentStreak: nextStreak,
        bestStreak: Math.max(prev.bestStreak, nextStreak),
        totalMinutesSpoken: prev.totalMinutesSpoken + minutes,
      };
    });
    setPhase('idle');
  }, []);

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
            if (phase === 'speaking') setPhase('idle');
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
            <span className="nav-stat">
              <span className="nav-stat-num">{stats.topicsCompleted}</span>{' '}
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

      {/* Main Content */}
      <main className="site-main">
        {phase === 'speaking' && currentTopic ? (
          <SpeakingStage
            topic={currentTopic}
            durationMinutes={selectedMinutes}
            onChangeDuration={setSelectedMinutes}
            onFinishSession={handleFinishSession}
            onBackToRoller={() => setPhase('revealed')}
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
                  <option value="ALL">All 16 categories</option>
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
                    phase === 'spinning' ? 'is-busy' : ''
                  }`}
                  disabled={phase === 'spinning'}
                  onClick={triggerSpin}
                >
                  <span>{phase === 'spinning' ? 'Rolling…' : 'Spin'}</span>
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
                onStartSpeaking={() => setPhase('speaking')}
                onSpinAgain={triggerSpin}
              />
            )}
          </>
        )}
      </main>
    </div>
  );
}

export default App;
