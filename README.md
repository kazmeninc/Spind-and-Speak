<div align="center">
  <img src="./assets/Spin%20%26%20Speak_%20Own%20the%20Stage.png" alt="Spin & Speak — One spin. One topic. Own the stage." width="340" />

  <p><strong>An editorial, GSAP-powered impromptu speaking machine built for 1–5 minute practice rounds.</strong></p>

  <p>
    <img src="https://img.shields.io/badge/React-19-121210?style=flat-square" alt="React 19" />
    <img src="https://img.shields.io/badge/TypeScript-5.7-121210?style=flat-square" alt="TypeScript" />
    <img src="https://img.shields.io/badge/GSAP-3.12-D9381E?style=flat-square" alt="GSAP" />
    <img src="https://img.shields.io/badge/Offline--First-100%25%20Client--Side-121210?style=flat-square" alt="Offline-First" />
    <img src="https://img.shields.io/badge/GitHub%20Pages-Ready-D9381E?style=flat-square" alt="GitHub Pages Ready" />
  </p>
</div>

---

## Overview

**SPIN & SPEAK** replaces generic prompt lists with a tactile, single-roller speaking stage. Pick a category and difficulty (or engage **Surprise**), hit **Spin** (or press `Space`), watch the vertical stream accelerate and coast down onto a random prompt, and step straight into a distraction-free speaking timer.

The app runs 100% in the browser with no sign-in. An optional backend ([`backend/`](backend/README.md)) adds accounts, saved sessions, favorites, streaks and achievements. Build with `VITE_API_BASE_URL` set to switch those on; without it the app is the same guest-only experience as before.

---

## Features

- **Kinetic Vertical Topic Roller (`TopicRoller`)**
  - Driven by GSAP (`useGSAP`) directly on DOM refs for smooth 60 FPS motion without React re-renders during spins.
  - High-velocity launch, motion-blur envelope, suspenseful `power4.out` coast-down, and a crisp lock-in settle onto the center selection band.
  - Respects `prefers-reduced-motion` with a clean fade/settle fallback.
- **254 Curated Speaking Prompts**
  - 17 categories, spanning *Technology & AI*, *AI & Future*, *Psychology*, *Philosophy*, *Society & Culture*, *Business & Entrepreneurship*, *Personal Development*, *Relationships*, *Education*, *Science*, *Environment*, *Creativity*, *Leadership*, *Current Affairs*, *Abstract & Imagination*, *Controversial Discussions*, and **Humor & Fun** — a 30-prompt funny bank (motivate a houseplant, eulogise a phone charger, settle the hot-dog question). The other categories have 14 prompts each.
  - 4 difficulty levels (**Easy**, **Medium**, **Hard**, **Wildcard**) plus **Surprise** mode (2× Wildcard weighting across the full bank).
  - Anti-repeat session memory ensures you won't see the same prompt twice until the filtered pool is exhausted.
  - Includes a one-click **Research topic ↗** link on reveal so you can quickly look up an unfamiliar subject before starting the clock.
- **Focused Speaking Mode (`SpeakingStage`)**
  - Smooth dark-stage canvas inversion with `1m`, `2m`, `3m`, and `5m` timer presets.
  - Uses `Date.now()` delta calculations so the countdown stays accurate even when browser tabs are inactive.
  - Includes **Start / Pause / Resume**, two-step **Confirm reset?** protection, and **Finish session** tracking.
- **Procedural Web Audio Synthesizer (`soundEngine`)**
  - All mechanical ticks, startup swells, lock-in chimes, and timer completion bells are synthesized locally via the browser's Web Audio API—no external audio files required.
- **Studio / Stage Mic Switch**
  - Toggle between **Studio** (warm alabaster `#FAF8F5`) and **Stage** (obsidian `#0E0E0D`) using the animated Microphone switch in the header.
- **Session History & Stats**
  - Tracks completed sessions, speaking streaks, and your last 12 drawn prompts in `localStorage`.

---

## Tech Stack

- **Framework:** React 19 + TypeScript + Vite 6
- **Animation:** GSAP (`gsap` + `@gsap/react`)
- **Icons:** `lucide-react`
- **Audio:** Native Web Audio API
- **Deployment:** Static build (`base: './'`) with GitHub Actions workflow for GitHub Pages

---

## Local Development

```bash
# Install dependencies
npm install

# Start the development server
npm run dev

# Type-check and build for production
npm run build

# Preview the production build locally
npm run preview
```

---

## Project Structure

```text
├── .github/workflows/deploy.yml   # Automated GitHub Pages deployment
├── assets/
│   └── Spin & Speak_ Own the Stage.png
├── backend/                       # FastAPI + PostgreSQL API (see backend/README.md)
├── landing.html                   # Landing page (playable roller, live clock)
├── landing-assets/                # Landing page CSS and JS
├── src/
│   ├── api/
│   │   └── client.ts              # Typed API client with JWT auth
│   ├── hooks/
│   │   └── useSessionSync.ts      # Mirrors the timer to a server-side session
│   ├── components/
│   │   ├── TopicRoller.tsx        # GSAP 60fps vertical topic roller
│   │   ├── TopicRevealPanel.tsx   # Metadata, research link, and timer presets
│   │   └── SpeakingStage.tsx      # Focused dark-stage countdown timer
│   ├── data/
│   │   └── topics.ts              # 254 curated prompts across 17 categories
│   ├── utils/
│   │   ├── topicEngine.ts         # Filtered pool & anti-repeat selection logic
│   │   └── soundEngine.ts         # Local Web Audio API synthesizer
│   ├── App.tsx                    # Main layout, intro curtain, and control dock
│   ├── index.css                  # Editorial design tokens & responsive styles
│   └── types.ts                   # Shared TypeScript definitions
└── vite.config.ts                 # Relative base ('./') for static hosting
```

---

## Backend (optional)

A production-ready API lives in [`backend/`](backend/README.md): FastAPI, async SQLAlchemy, PostgreSQL, Alembic, JWT auth with rotating refresh tokens, a server-side random topic engine with no-repeat selection, server-timed speaking sessions, statistics, streaks and achievements.

```bash
cd backend
cp .env.example .env
docker compose up --build                     # API on http://localhost:8000, docs at /docs
docker compose --profile test run --rm test   # automated tests
```

To connect the app locally, create `.env.local` in the repo root with `VITE_API_BASE_URL=http://localhost:8000` and run `npm run dev`. The app is at <http://localhost:5173/> and the landing page at <http://localhost:5173/landing.html> (open it through the dev server: its scripts are modules, which browsers do not run from a `file://` path).

- [`backend/README.md`](backend/README.md) — architecture, schema, deployment
- [`backend/docs/API.md`](backend/docs/API.md) — endpoint reference
- [`backend/docs/FRONTEND_INTEGRATION.md`](backend/docs/FRONTEND_INTEGRATION.md) — connecting this frontend (set `VITE_API_BASE_URL`)

---

## Deploying to GitHub Pages

This repository includes a preconfigured workflow at [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml):

1. Push your code to the `main` branch on GitHub.
2. Open **Settings → Pages** in your repository.
3. Under **Build and deployment → Source**, choose **GitHub Actions**.
4. Every push to `main` will automatically build and publish `dist/` to GitHub Pages.
