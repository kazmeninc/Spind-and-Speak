import React, { useRef } from 'react';
import gsap from 'gsap';
import { useGSAP } from '@gsap/react';
import { Heart, Mic, RotateCw } from 'lucide-react';
import { SpeakingLens, Topic } from '../types';
import { soundEngine } from '../utils/soundEngine';

gsap.registerPlugin(useGSAP);

const LENS_CUE: Record<SpeakingLens, string> = {
  Persuade: 'Win the room',
  Analyze: 'Break it down',
  Storytell: 'Paint a scene',
  Debate: 'Take a stand',
  Inspire: 'Move hearts',
  Reframe: 'Flip the lens',
};

interface TopicRevealPanelProps {
  topic: Topic;
  selectedMinutes: number;
  onSelectMinutes: (mins: number) => void;
  onStartSpeaking: () => void;
  onSpinAgain: () => void;
  /** Signed-in only: whether this topic is a favorite. Omit to hide the button. */
  isFavorite?: boolean;
  onToggleFavorite?: () => void;
}

const PRESETS = [1, 2, 3, 5];

export const TopicRevealPanel: React.FC<TopicRevealPanelProps> = ({
  topic,
  selectedMinutes,
  onSelectMinutes,
  onStartSpeaking,
  onSpinAgain,
  isFavorite,
  onToggleFavorite,
}) => {
  const panelRef = useRef<HTMLElement>(null);

  useGSAP(
    () => {
      const prefersReducedMotion =
        typeof window !== 'undefined' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (prefersReducedMotion) return;

      gsap.from('.reveal-stagger', {
        y: 10,
        opacity: 0,
        duration: 0.38,
        stagger: 0.06,
        ease: 'power3.out',
        clearProps: 'transform,opacity',
      });
    },
    { scope: panelRef, dependencies: [topic.id] }
  );

  return (
    <section
      ref={panelRef}
      className="result-strip"
      aria-live="polite"
      aria-label="Selected topic details and speaking controls"
    >
      <div className="result-meta-row reveal-stagger">
        <span className="meta-tag">{topic.category}</span>
        <span className="meta-sep" aria-hidden="true">/</span>
        <span className="meta-tag">{topic.difficulty}</span>
        <span className="meta-sep" aria-hidden="true">/</span>
        <span className="meta-tag">
          {topic.lens} — {LENS_CUE[topic.lens]}
        </span>
        <span className="meta-sep" aria-hidden="true">·</span>
        <a
          className="meta-research-link"
          href={`https://www.google.com/search?q=${encodeURIComponent(
            topic.prompt
          )}`}
          target="_blank"
          rel="noopener noreferrer"
        >
          Research topic ↗
        </a>
        {onToggleFavorite && (
          <button
            type="button"
            className={`favorite-btn ${isFavorite ? 'is-active' : ''}`}
            onClick={() => {
              soundEngine.playButtonClick();
              onToggleFavorite();
            }}
            aria-pressed={Boolean(isFavorite)}
            aria-label={isFavorite ? 'Remove from favorites' : 'Save to favorites'}
            title={isFavorite ? 'Remove from favorites' : 'Save to favorites'}
          >
            <Heart className="w-3.5 h-3.5" fill={isFavorite ? 'currentColor' : 'none'} />
            <span>{isFavorite ? 'Saved' : 'Save'}</span>
          </button>
        )}
      </div>

      <div className="result-actions-bar reveal-stagger">
        <div className="duration-row" role="group" aria-label="Speaking duration">
          <span className="duration-caption">Timer</span>
          <div className="duration-options">
            {PRESETS.map((mins) => (
              <button
                key={mins}
                type="button"
                className={`duration-opt ${
                  selectedMinutes === mins ? 'is-active' : ''
                }`}
                onClick={() => {
                  soundEngine.playButtonClick();
                  onSelectMinutes(mins);
                }}
              >
                {mins}m
              </button>
            ))}
          </div>
        </div>

        <div className="result-btns">
          <button
            type="button"
            className="btn-line"
            onClick={() => {
              soundEngine.playButtonClick();
              onSpinAgain();
            }}
          >
            <RotateCw className="w-4 h-4" />
            Spin again
          </button>
          <button
            type="button"
            className="btn-solid"
            onClick={() => {
              soundEngine.playTimerStart();
              onStartSpeaking();
            }}
          >
            <Mic className="w-4 h-4" />
            Start speaking
          </button>
        </div>
      </div>
    </section>
  );
};
