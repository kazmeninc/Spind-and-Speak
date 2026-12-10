export const CATEGORIES = [
  'Technology & AI',
  'Artificial Intelligence & Future',
  'Psychology',
  'Philosophy',
  'Society & Culture',
  'Business & Entrepreneurship',
  'Personal Development',
  'Relationships',
  'Education',
  'Science',
  'Environment',
  'Creativity',
  'Leadership',
  'Current Affairs',
  'Abstract & Imagination',
  'Controversial Discussions',
  'Humor & Fun',
] as const;

export type Category = (typeof CATEGORIES)[number];

export const DIFFICULTIES = ['Easy', 'Medium', 'Hard', 'Wildcard'] as const;
export type Difficulty = (typeof DIFFICULTIES)[number];

export const SPEAKING_LENSES = [
  'Persuade',
  'Analyze',
  'Storytell',
  'Debate',
  'Inspire',
  'Reframe',
] as const;
export type SpeakingLens = (typeof SPEAKING_LENSES)[number];

export interface Topic {
  id: string;
  prompt: string;
  category: Category;
  difficulty: Difficulty;
  lens: SpeakingLens;
}

export type CategoryFilter = 'ALL' | Category;
export type DifficultyFilter = 'ALL' | Difficulty;

export type MachinePhase = 'idle' | 'spinning' | 'revealed' | 'speaking';

export interface SessionStats {
  topicsCompleted: number;
  currentStreak: number;
  bestStreak: number;
  totalMinutesSpoken: number;
}
