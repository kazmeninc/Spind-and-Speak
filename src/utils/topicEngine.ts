import { TOPICS } from '../data/topics';
import { CategoryFilter, DifficultyFilter, Topic } from '../types';

export interface SpinSelectionOptions {
  categoryFilter: CategoryFilter;
  difficultyFilter: DifficultyFilter;
  surpriseMode: boolean;
  recentTopicIds: string[];
}

export interface SpinSelectionResult {
  topic: Topic;
  poolSize: number;
  resetHistory: boolean;
}

function pickRandom<T>(items: T[]): T {
  if (typeof crypto !== 'undefined' && crypto.getRandomValues) {
    const array = new Uint32Array(1);
    crypto.getRandomValues(array);
    return items[array[0] % items.length];
  }
  return items[Math.floor(Math.random() * items.length)];
}

export function getFilteredPool(
  categoryFilter: CategoryFilter,
  difficultyFilter: DifficultyFilter,
  surpriseMode: boolean
): Topic[] {
  if (surpriseMode) {
    // Surprise mode draws from the entire 224+ topic bank, with 2x weight on Wildcard topics
    const wildcards = TOPICS.filter((t) => t.difficulty === 'Wildcard');
    return [...TOPICS, ...wildcards];
  }

  return TOPICS.filter((topic) => {
    const matchesCategory =
      categoryFilter === 'ALL' || topic.category === categoryFilter;
    const matchesDifficulty =
      difficultyFilter === 'ALL' || topic.difficulty === difficultyFilter;
    return matchesCategory && matchesDifficulty;
  });
}

export function getUniquePoolCount(
  categoryFilter: CategoryFilter,
  difficultyFilter: DifficultyFilter,
  surpriseMode: boolean
): number {
  if (surpriseMode) return TOPICS.length;
  return getFilteredPool(categoryFilter, difficultyFilter, false).length;
}

export function selectRandomTopic({
  categoryFilter,
  difficultyFilter,
  surpriseMode,
  recentTopicIds,
}: SpinSelectionOptions): SpinSelectionResult {
  let pool = getFilteredPool(categoryFilter, difficultyFilter, surpriseMode);

  // Fallback to all topics if a custom combination happens to be empty
  if (pool.length === 0) {
    pool = TOPICS;
  }

  const recentSet = new Set(recentTopicIds);
  const unseen = pool.filter((t) => !recentSet.has(t.id));

  if (unseen.length > 0) {
    return {
      topic: pickRandom(unseen),
      poolSize: pool.length,
      resetHistory: false,
    };
  }

  // All topics in this pool were seen; avoid repeating the very last one if pool > 1
  const lastId = recentTopicIds[recentTopicIds.length - 1];
  const fallbackPool =
    pool.length > 1 ? pool.filter((t) => t.id !== lastId) : pool;

  return {
    topic: pickRandom(fallbackPool),
    poolSize: pool.length,
    resetHistory: true,
  };
}
