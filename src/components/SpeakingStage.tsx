import React, { useEffect, useRef, useState } from 'react';
import {
  Play,
  Pause,
  RotateCcw,
  Check,
  ArrowLeft,
} from 'lucide-react';
import { SpeakingLens, Topic } from '../types';
import { soundEngine } from '../utils/soundEngine';

const LENS_CUE: Record<SpeakingLens, string> = {
  Persuade: 'Win the room',
  Analyze: 'Break it down',
  Storytell: 'Paint a scene',
  Debate: 'Take a stand',
  Inspire: 'Move hearts',
  Reframe: 'Flip the lens',
};

interface SpeakingStageProps {
  topic: Topic;
  durationMinutes: number;
  onChangeDuration: (mins: number) => void;
  onFinishSession: (minutes: number) => void;
  onBackToRoller: () => void;
  /**
   * Timer lifecycle notifications (used to mirror the session to the server).
   * The timer never waits on these.
   *   onTimerRun(fresh, minutes): the clock started. `fresh` = from the top
   *     (first start, after a reset, a duration change or a finished countdown);
   *     otherwise it is a resume from pause.
   */
  onTimerRun?: (fresh: boolean, minutes: number) => void;
  onTimerPause?: () => void;
  onTimerReset?: (reason: 'reset' | 'duration_changed') => void;
  onTimerComplete?: () => void;
  /** Short status line under the controls, e.g. where this session is saved. */
  saveNote?: string;
}

type TimerStatus = 'idle' | 'running' | 'paused' | 'completed';

const PRESETS = [1, 2, 3, 5];

export const SpeakingStage: React.FC<SpeakingStageProps> = ({
  topic,
  durationMinutes,
  onChangeDuration,
  onFinishSession,
  onBackToRoller,
  onTimerRun,
  onTimerPause,
  onTimerReset,
  onTimerComplete,
  saveNote,
}) => {
  const totalMs = durationMinutes * 60 * 1000;
  const [remainingMs, setRemainingMs] = useState<number>(totalMs);
  const [status, setStatus] = useState<TimerStatus>('running');
  const [confirmReset, setConfirmReset] = useState<boolean>(false);

  const endTimeRef = useRef<number>(Date.now() + totalMs);
  const completedFiredRef = useRef<boolean>(false);
  const lastWholeSecRef = useRef<number>(Math.ceil(totalMs / 1000));
  // Latest callbacks, readable from effects without re-subscribing them.
  const callbacksRef = useRef({ onTimerReset, onTimerComplete });
  callbacksRef.current = { onTimerReset, onTimerComplete };
  // True when the next start must count as a brand-new attempt.
  const needsFreshRunRef = useRef<boolean>(false);
  const previousDurationRef = useRef<number>(durationMinutes);

  useEffect(() => {
    if (previousDurationRef.current !== durationMinutes) {
      previousDurationRef.current = durationMinutes;
      needsFreshRunRef.current = true;
      callbacksRef.current.onTimerReset?.('duration_changed');
    }
    const ms = durationMinutes * 60 * 1000;
    setRemainingMs(ms);
    endTimeRef.current = Date.now() + ms;
    lastWholeSecRef.current = Math.ceil(ms / 1000);
    completedFiredRef.current = false;
  }, [durationMinutes]);

  useEffect(() => {
    if (status !== 'running') return;

    const tick = () => {
      const now = Date.now();
      const left = Math.max(0, endTimeRef.current - now);
      setRemainingMs(left);

      const wholeSec = Math.ceil(left / 1000);
      if (wholeSec !== lastWholeSecRef.current) {
        lastWholeSecRef.current = wholeSec;
        if (wholeSec > 0 && wholeSec <= 5) {
          soundEngine.playTimerTick();
        }
      }

      if (left <= 0 && !completedFiredRef.current) {
        completedFiredRef.current = true;
        setStatus('completed');
        soundEngine.playTimerComplete();
        callbacksRef.current.onTimerComplete?.();
      }
    };

    tick();
    const interval = window.setInterval(tick, 100);
    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        tick();
      }
    };
    document.addEventListener('visibilitychange', handleVisibility);

    return () => {
      window.clearInterval(interval);
      document.removeEventListener('visibilitychange', handleVisibility);
    };
  }, [status]);

  useEffect(() => {
    if (!confirmReset) return;
    const t = window.setTimeout(() => setConfirmReset(false), 3000);
    return () => window.clearTimeout(t);
  }, [confirmReset]);

  const handleStartOrResume = () => {
    soundEngine.playButtonClick();
    if (status === 'completed') {
      const ms = durationMinutes * 60 * 1000;
      endTimeRef.current = Date.now() + ms;
      setRemainingMs(ms);
      completedFiredRef.current = false;
      setStatus('running');
      soundEngine.playTimerStart();
      needsFreshRunRef.current = false;
      onTimerRun?.(true, durationMinutes);
      return;
    }
    const fresh = needsFreshRunRef.current || status !== 'paused';
    needsFreshRunRef.current = false;
    endTimeRef.current = Date.now() + remainingMs;
    setStatus('running');
    onTimerRun?.(fresh, durationMinutes);
  };

  const handlePause = () => {
    soundEngine.playButtonClick();
    const left = Math.max(0, endTimeRef.current - Date.now());
    setRemainingMs(left);
    setStatus('paused');
    onTimerPause?.();
  };

  const handleReset = () => {
    if ((status === 'running' || status === 'paused') && !confirmReset) {
      soundEngine.playButtonClick();
      setConfirmReset(true);
      return;
    }
    soundEngine.playButtonClick();
    setConfirmReset(false);
    const ms = durationMinutes * 60 * 1000;
    setRemainingMs(ms);
    endTimeRef.current = Date.now() + ms;
    lastWholeSecRef.current = Math.ceil(ms / 1000);
    completedFiredRef.current = false;
    setStatus('idle');
    needsFreshRunRef.current = true;
    onTimerReset?.('reset');
  };

  const totalSeconds = Math.ceil(remainingMs / 1000);
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  const formattedTime = `${String(mins).padStart(2, '0')}:${String(secs).padStart(
    2,
    '0'
  )}`;

  const progress = totalMs > 0 ? 1 - remainingMs / totalMs : 1;
  const isUrgent = status === 'running' && totalSeconds <= 15 && totalSeconds > 0;

  return (
    <section
      className={`speaking-focus ${status === 'completed' ? 'is-done' : ''} ${
        isUrgent ? 'is-urgent' : ''
      }`}
      aria-label="Speaking mode"
    >
      <div className="speaking-topbar">
        <button
          type="button"
          className="back-link"
          onClick={() => {
            soundEngine.playButtonClick();
            onBackToRoller();
          }}
        >
          <ArrowLeft className="w-4 h-4" />
          Back
        </button>

        <span className="speaking-state-label">
          {status === 'running'
            ? 'Speaking'
            : status === 'paused'
            ? 'Paused'
            : status === 'completed'
            ? 'Time complete'
            : 'Ready'}
        </span>
      </div>

      <div className="result-meta speaking-meta">
        <span>{topic.category}</span>
        <span className="meta-dot" aria-hidden="true">·</span>
        <span>{topic.difficulty}</span>
        <span className="meta-dot" aria-hidden="true">·</span>
        <span>
          {topic.lens} ({LENS_CUE[topic.lens]})
        </span>
      </div>

      <h2 className="speaking-headline">{topic.prompt}</h2>

      {/* Minimal Typographic Countdown + Hairline Progress Track */}
      <div className="clock-block">
        <div className="clock-digits">{formattedTime}</div>
        <div className="clock-track" aria-hidden="true">
          <div
            className="clock-fill"
            style={{ width: `${Math.min(100, Math.max(0, progress * 100))}%` }}
          />
        </div>
      </div>

      {/* 1m / 2m / 3m / 5m Presets */}
      <div className="duration-options speaking-presets" role="group" aria-label="Timer duration">
        {PRESETS.map((m) => (
          <button
            key={m}
            type="button"
            disabled={status === 'running'}
            className={`duration-opt ${durationMinutes === m ? 'is-active' : ''}`}
            onClick={() => {
              soundEngine.playButtonClick();
              onChangeDuration(m);
            }}
          >
            {m}m
          </button>
        ))}
      </div>

      <div className="speaking-controls">
        {status === 'running' ? (
          <button
            type="button"
            className="btn-line"
            onClick={handlePause}
          >
            <Pause className="w-4 h-4" />
            Pause
          </button>
        ) : (
          <button
            type="button"
            className="btn-solid"
            onClick={handleStartOrResume}
          >
            <Play className="w-4 h-4" />
            {status === 'paused'
              ? 'Resume'
              : status === 'completed'
              ? 'Restart'
              : 'Start'}
          </button>
        )}

        <button
          type="button"
          className={`btn-line ${confirmReset ? 'is-danger' : ''}`}
          onClick={handleReset}
        >
          <RotateCcw className="w-4 h-4" />
          {confirmReset ? 'Confirm reset?' : 'Reset'}
        </button>

        <button
          type="button"
          className="btn-finish"
          onClick={() => {
            soundEngine.playButtonClick();
            onFinishSession(durationMinutes);
          }}
        >
          <Check className="w-4 h-4" />
          Finish session
        </button>
      </div>

      {saveNote && <p className="speaking-save-note">{saveNote}</p>}
    </section>
  );
};
