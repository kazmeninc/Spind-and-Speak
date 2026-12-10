/* SPIN & SPEAK landing — vanilla JS: hero entrance trigger, nav sheet, roller pause,
   and the dealt iris-opens moment on #topics (scrubbed to the scrollbar, still on
   phones and under reduced motion). */

const doc = document.documentElement;

/* ---------- hero entrance: runs once on load ---------- */
requestAnimationFrame(() => {
  doc.classList.add('m-run');
});

/* ---------- nav sheet ---------- */
const toggle = document.querySelector('.nav__toggle');
const links = document.getElementById('nav-links');
if (toggle && links) {
  const close = () => {
    links.classList.remove('is-open');
    toggle.setAttribute('aria-expanded', 'false');
  };
  toggle.addEventListener('click', () => {
    const open = links.classList.toggle('is-open');
    toggle.setAttribute('aria-expanded', String(open));
  });
  links.addEventListener('click', (e) => {
    if (e.target.closest('a')) close();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') close();
  });
}

/* ---------- the roller loop's pause ---------- */
const pauseBtn = document.querySelector('[data-roller-pause]');
const roller = document.querySelector('.rw');
if (pauseBtn && roller) {
  pauseBtn.addEventListener('click', () => {
    const paused = roller.classList.toggle('is-paused');
    pauseBtn.setAttribute('aria-pressed', String(paused));
    pauseBtn.setAttribute('aria-label', paused ? 'Play the roller' : 'Pause the roller');
  });
}

/* ---------- iris-opens on #topics ----------
   The dark panel opens a disc onto the light topic shelf. Scrubbed to the scrollbar;
   each block fades in whole once the disc holds it. Phones and reduced motion get the
   finished section (nothing mounts), as does a page without script. */
const topics = document.getElementById('topics');
const reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
if (topics && !reduce.matches && window.innerWidth >= 640) {
  const cover = document.createElement('div');
  cover.className = 'iris-cover';
  cover.setAttribute('aria-hidden', 'true');
  const ring = document.createElement('div');
  ring.className = 'iris-ring';
  ring.setAttribute('aria-hidden', 'true');
  topics.append(cover, ring);
  topics.setAttribute('data-moment-live', '');
  doc.classList.add('mo-live');

  const blocks = Array.from(topics.querySelectorAll('[data-ib]'));
  let ticking = false;

  const update = () => {
    ticking = false;
    const rect = topics.getBoundingClientRect();
    const vh = window.innerHeight;
    /* 0 as the section enters, 1 before its top is a fifth of the screen down */
    const p = Math.min(1, Math.max(0, (vh - rect.top) / (vh * 0.8)));
    const cx = rect.width / 2;
    const cy = rect.height / 2;
    const maxR = Math.hypot(cx, cy) + 48;
    const r = p * maxR;
    topics.style.setProperty('--ir', r.toFixed(1) + 'px');
    topics.classList.toggle('is-done', p >= 1);
    for (const b of blocks) {
      const br = b.getBoundingClientRect();
      const bx = br.left - rect.left;
      const by = br.top - rect.top;
      const far = Math.max(
        Math.hypot(bx - cx, by - cy),
        Math.hypot(bx + br.width - cx, by - cy),
        Math.hypot(bx - cx, by + br.height - cy),
        Math.hypot(bx + br.width - cx, by + br.height - cy)
      );
      b.classList.toggle('is-held', p >= 1 || far <= r);
    }
  };

  const onScroll = () => {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(update);
    }
  };
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onScroll, { passive: true });
  update();
}
