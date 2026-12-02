import React, { useEffect, useMemo, useRef } from 'react';
import gsap from 'gsap';
import { useGSAP } from '@gsap/react';
import { TOPICS } from '../data/topics';
import { CategoryFilter, DifficultyFilter, Topic } from '../types';
import { getFilteredPool } from '../utils/topicEngine';
import { soundEngine } from '../utils/soundEngine';

gsap.registerPlugin(useGSAP);

interface TopicRollerProps {
  targetTopic: Topic | null;
  spinNonce: number;
  isSpinning: boolean;
  hasRevealed: boolean;
  categoryFilter: CategoryFilter;
  difficultyFilter: DifficultyFilter;
  surpriseMode: boolean;
  onSpinComplete: () => void;
}

const TOTAL_STRIP_ITEMS = 46;

function pickRandomFrom<T>(arr: T[]): T {
  return arr[Math.floor(Math.random() * arr.length)];
}

export const TopicRoller: React.FC<TopicRollerProps> = ({
  targetTopic,
  spinNonce,
  isSpinning,
  hasRevealed,
  categoryFilter,
  difficultyFilter,
  surpriseMode,
  onSpinComplete,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const stripRef = useRef<HTMLDivElement>(null);
  const bandRef = useRef<HTMLDivElement>(null);
  const prevTopicRef = useRef<Topic>(TOPICS[0]);

  const rollerItems: Topic[] = useMemo(() => {
    const pool = getFilteredPool(categoryFilter, difficultyFilter, surpriseMode);
    const source = pool.length > 0 ? pool : TOPICS;

    if (spinNonce === 0 || !targetTopic) {
      const idlePlaceholder: Topic = {
        id: '__idle__',
        prompt: 'Press Spin to draw your topic.',
        category: source[0].category,
        difficulty: 'Medium',
        lens: 'Persuade',
      };
      return [
        source[0 % source.length],
        source[1 % source.length],
        idlePlaceholder,
        source[2 % source.length],
        source[3 % source.length],
      ];
    }

    const items: Topic[] = new Array(TOTAL_STRIP_ITEMS);
    items[0] = pickRandomFrom(source);
    items[1] = pickRandomFrom(source);
    items[2] = prevTopicRef.current;

    for (let i = 3; i < TOTAL_STRIP_ITEMS - 3; i++) {
      let candidate = pickRandomFrom(source);
      if (source.length > 1 && candidate.id === items[i - 1].id) {
        candidate = pickRandomFrom(source);
      }
      items[i] = candidate;
    }

    items[TOTAL_STRIP_ITEMS - 3] = targetTopic;
    items[TOTAL_STRIP_ITEMS - 2] = pickRandomFrom(source);
    items[TOTAL_STRIP_ITEMS - 1] = pickRandomFrom(source);

    return items;
  }, [spinNonce, targetTopic, categoryFilter, difficultyFilter, surpriseMode]);

  useEffect(() => {
    if (spinNonce > 0 && targetTopic) {
      prevTopicRef.current = targetTopic;
    }
  }, [spinNonce, targetTopic]);

  useGSAP(
    () => {
      if (spinNonce === 0 || !targetTopic || !stripRef.current) return;

      const el = stripRef.current;
      const firstRow = el.firstElementChild as HTMLElement | null;
      const rowH = firstRow ? firstRow.offsetHeight : 88;
      const targetY = -((TOTAL_STRIP_ITEMS - 5) * rowH);

      const prefersReducedMotion =
        typeof window !== 'undefined' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches;

      gsap.set(el, { y: 0, filter: 'blur(0px)', opacity: 1 });

      if (prefersReducedMotion) {
        gsap.set(el, { y: targetY, opacity: 0.25 });
        gsap.to(el, {
          opacity: 1,
          duration: 0.28,
          ease: 'power2.out',
          onComplete: () => {
            soundEngine.playReveal();
            onSpinComplete();
          },
        });
        return;
      }

      let lastTickIndex = 0;
      let lastTickTime = 0;

      const tl = gsap.timeline({
        onComplete: () => {
          soundEngine.playReelStop(2);
          soundEngine.playReveal();

          // Crisp lock-in pulse on the landed center row
          const landedRow = el.children[TOTAL_STRIP_ITEMS - 3] as HTMLElement | undefined;
          if (landedRow) {
            gsap.fromTo(
              landedRow,
              { scale: 1.045 },
              { scale: 1, duration: 0.34, ease: 'power3.out' }
            );
          }

          onSpinComplete();
        },
      });

      // 1. Snappy 70ms recoil
      tl.to(el, {
        y: 14,
        duration: 0.07,
        ease: 'power2.out',
      });

      // 2. Instant high-velocity burst -> long suspenseful coast-down
      tl.to(el, {
        y: targetY,
        duration: 2.55,
        ease: 'power4.out',
        force3D: true,
        onUpdate: function () {
          const currentY = gsap.getProperty(el, 'y') as number;
          const idx = Math.floor(Math.abs(currentY) / rowH);
          const now = performance.now();
          if (idx !== lastTickIndex && now - lastTickTime > 48) {
            lastTickIndex = idx;
            lastTickTime = now;
            soundEngine.playReelTick(1);
          }
        },
      });

      // Motion blur peaks immediately during high speed, clears cleanly as it slows
      tl.fromTo(
        el,
        { filter: 'blur(0px)' },
        { filter: 'blur(3px)', duration: 0.14, ease: 'power2.out' },
        0.07
      );
      tl.to(
        el,
        { filter: 'blur(0px)', duration: 0.95, ease: 'power2.out' },
        0.55
      );
    },
    { scope: containerRef, dependencies: [spinNonce] }
  );

  const landedIndex = spinNonce === 0 ? 2 : rollerItems.length - 3;

  return (
    <section
      ref={containerRef}
      className={`roller-stage ${isSpinning ? 'is-rolling' : ''} ${
        hasRevealed ? 'is-landed' : ''
      }`}
      aria-label="Topic roller"
    >
      {/* Subtle Center Selection Band */}
      <div ref={bandRef} className="roller-focus-band" aria-hidden="true">
        <span className="focus-marker" />
      </div>

      <div className="roller-viewport">
        <div ref={stripRef} className="roller-strip">
          {rollerItems.map((item, idx) => {
            const isTarget = !isSpinning && idx === landedIndex;
            const isIdlePlaceholder = item.id === '__idle__';
            return (
              <div
                key={`${item.id}-${idx}`}
                className={`roller-row ${isTarget ? 'is-selected' : ''} ${
                  isIdlePlaceholder ? 'is-idle-row' : ''
                }`}
              >
                <span className="roller-prompt">{item.prompt}</span>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
};
