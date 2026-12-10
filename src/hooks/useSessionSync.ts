import { useCallback, useMemo, useRef } from 'react';
import { ApiError, ApiSession, getTopicBySlug, sessions } from '../api/client';

/**
 * Mirrors the local speaking timer onto a server-side session.
 *
 * The timer on screen is the source of truth for the UI and never waits for
 * the network. Each timer event is queued and sent in order, so a fast
 * "start, pause, resume" still reaches the server as start, pause, resume.
 * The server measures the real duration from its own clock.
 *
 * Lifecycle
 *   begin(slug, seconds)  timer starts from the top   -> create + start
 *   pause() / resume()    timer paused / resumed      -> pause / resume
 *   markTimerDone()       countdown reached zero
 *   discard(reason)       reset, changed duration, or left the stage
 *                         -> abandon (or complete, if the countdown finished)
 *   finish()              "Finish session"            -> complete
 */
export function useSessionSync(options: {
  enabled: boolean;
  /** Maps a bundled topic id to its API UUID (cached by the caller). */
  resolveTopicId: (slug: string) => Promise<string>;
  onError: (error: unknown) => void;
}) {
  const { enabled, resolveTopicId, onError } = options;

  const queueRef = useRef<Promise<void>>(Promise.resolve());
  const sessionIdRef = useRef<string | null>(null);
  const timerDoneRef = useRef(false);
  const enabledRef = useRef(enabled);
  enabledRef.current = enabled;
  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;
  const resolveRef = useRef(resolveTopicId);
  resolveRef.current = resolveTopicId;

  /** Run `task` after everything queued before it; failures never break the chain. */
  const enqueue = useCallback(<T,>(task: () => Promise<T>): Promise<T | null> => {
    const run = queueRef.current.then(async () => {
      if (!enabledRef.current) return null;
      try {
        return await task();
      } catch (error) {
        // A 409 means the server already has this session in a final state
        // (for example it was superseded). Nothing to recover: forget it.
        if (error instanceof ApiError && (error.status === 409 || error.status === 404)) {
          sessionIdRef.current = null;
          return null;
        }
        onErrorRef.current(error);
        return null;
      }
    });
    queueRef.current = run.then(() => undefined);
    return run;
  }, []);

  /** Close the current server session, if any. */
  const closeCurrent = useCallback(async (reason: string): Promise<ApiSession | null> => {
    const id = sessionIdRef.current;
    if (!id) return null;
    sessionIdRef.current = null;
    const finished = timerDoneRef.current;
    timerDoneRef.current = false;
    // If the countdown ran out, the user did the full session: count it.
    return finished ? sessions.complete(id) : sessions.abandon(id, reason);
  }, []);

  return useMemo(
    () => ({
      begin: (topicSlug: string, durationSeconds: number) =>
        enqueue(async () => {
          await closeCurrent('restarted');
          const topicId = await resolveRef.current(topicSlug);
          const created = await sessions.create(topicId, durationSeconds);
          sessionIdRef.current = created.id;
          timerDoneRef.current = false;
          await sessions.start(created.id);
        }),

      pause: () =>
        enqueue(async () => {
          if (sessionIdRef.current) await sessions.pause(sessionIdRef.current);
        }),

      resume: () =>
        enqueue(async () => {
          if (sessionIdRef.current) await sessions.resume(sessionIdRef.current);
        }),

      markTimerDone: () => {
        void enqueue(async () => {
          if (sessionIdRef.current) timerDoneRef.current = true;
        });
      },

      discard: (reason: string) => enqueue(() => closeCurrent(reason)),

      /** Complete the session. Resolves to the final session, or null if none was running. */
      finish: () =>
        enqueue(async () => {
          const id = sessionIdRef.current;
          if (!id) return null;
          sessionIdRef.current = null;
          timerDoneRef.current = false;
          return sessions.complete(id);
        }),
    }),
    [enqueue, closeCurrent]
  );
}

/** Small cache from bundled topic id ('hum-07') to API UUID. */
export function createTopicIdResolver() {
  const cache = new Map<string, string>();
  return {
    remember: (slug: string, id: string) => void cache.set(slug, id),
    resolve: async (slug: string): Promise<string> => {
      const known = cache.get(slug);
      if (known) return known;
      const topic = await getTopicBySlug(slug);
      cache.set(slug, topic.id);
      return topic.id;
    },
  };
}
