/* SPIN & SPEAK landing: the interactive layer.

   Everything here upgrades markup that is already complete and readable
   without script (the page's illustrations become working controls):

     1. hero roller     a real Spin button over real topics from the app's bank
     2. stage           a clock that runs, pauses and finishes
     3. lenses          pick a lens, hear how the same topic opens
     4. topics          pick a category, see what is inside it
     5. progress        the numbers count up as they come into view

   Motion respects prefers-reduced-motion throughout. */

/* Real prompts from the app's bank (src/data/topics.ts): three per category,
   eight from Humor & Fun. [prompt, category, difficulty, lens] */
const BANK = [
  ["Why friction in software design is sometimes a feature, not a bug.", "Technology & AI", "Hard", "Reframe"],
  ["Has the smartphone made us more connected or merely more reachable?", "Technology & AI", "Easy", "Debate"],
  ["The unspoken social contract of notifications: who owns your attention?", "Technology & AI", "Medium", "Reframe"],
  ["Describe a single ordinary Tuesday in the year 2045.", "Artificial Intelligence & Future", "Easy", "Storytell"],
  ["The paradox of synthetic companionship: comfort without vulnerability.", "Artificial Intelligence & Future", "Hard", "Analyze"],
  ["The danger of outsourcing our first drafts—and our first thoughts—to machines.", "Artificial Intelligence & Future", "Medium", "Persuade"],
  ["How cognitive dissonance makes smart people defend bad decisions.", "Psychology", "Medium", "Analyze"],
  ["Why we remember the ending of an experience far more vividly than its middle.", "Psychology", "Easy", "Analyze"],
  ["Is nostalgia a comforting anchor or a subtle trap that keeps us from the present?", "Psychology", "Hard", "Debate"],
  ["Why silence is often wiser than the fastest hot take.", "Philosophy", "Easy", "Persuade"],
  ["Does progress in science automatically mean progress in wisdom?", "Philosophy", "Medium", "Debate"],
  ["The ethics of luck: how much of success do we truly earn versus inherit?", "Philosophy", "Hard", "Analyze"],
  ["Why hustle culture fell out of favor, and what replaced it.", "Society & Culture", "Easy", "Analyze"],
  ["How architecture shapes the way strangers treat one another in a city.", "Society & Culture", "Medium", "Reframe"],
  ["How the speed of modern news turns complex tragedies into fleeting trends.", "Society & Culture", "Hard", "Analyze"],
  ["How great storytelling turns a commodity into an iconic brand.", "Business & Entrepreneurship", "Easy", "Storytell"],
  ["Why pricing is a signal of positioning, not just a math equation.", "Business & Entrepreneurship", "Medium", "Reframe"],
  ["Is \"move fast and break things\" still viable, or has trust become the ultimate moat?", "Business & Entrepreneurship", "Hard", "Debate"],
  ["Write a 2-minute commencement speech to your 18-year-old self.", "Personal Development", "Wildcard", "Inspire"],
  ["Why protecting your mornings changes the trajectory of your entire week.", "Personal Development", "Easy", "Persuade"],
  ["How to tell the difference between healthy ambition and toxic comparison.", "Personal Development", "Medium", "Reframe"],
  ["Why small, unannounced gestures matter more than grand annual celebrations.", "Relationships", "Easy", "Inspire"],
  ["Why curiosity—not compatibility—is what keeps long-term relationships alive.", "Relationships", "Medium", "Reframe"],
  ["Why \"I’m fine\" is the most expensive two-word phrase in human communication.", "Relationships", "Wildcard", "Reframe"],
  ["How curiosity dies when grades become more important than questions.", "Education", "Hard", "Reframe"],
  ["Design an exam that tests wisdom and adaptability instead of recall.", "Education", "Wildcard", "Reframe"],
  ["Why lifelong learning is no longer a nice hobby—it is basic survival.", "Education", "Medium", "Inspire"],
  ["The Fermi Paradox: if the universe is so vast, where is everybody?", "Science", "Hard", "Analyze"],
  ["How bacteria and fungi quietly run the ecosystems we take credit for.", "Science", "Easy", "Reframe"],
  ["Why science communication matters just as much as the lab work itself.", "Science", "Medium", "Persuade"],
  ["Can endless economic growth coexist with a finite planet?", "Environment", "Hard", "Debate"],
  ["Why repairing what we own is a radical act in a throwaway economy.", "Environment", "Easy", "Persuade"],
  ["Speak as the voice of a 500-year-old tree watching a modern city grow around it.", "Environment", "Wildcard", "Storytell"],
  ["Can rules and checklists coexist with wild imagination?", "Creativity", "Hard", "Debate"],
  ["Why bad first drafts are the price of admission for anything worth making.", "Creativity", "Easy", "Inspire"],
  ["How taste develops faster than skill—and why that gap frustrates beginners.", "Creativity", "Medium", "Inspire"],
  ["Why great leadership looks like gardening, not chess.", "Leadership", "Wildcard", "Reframe"],
  ["Why clarity is the kindest gift a leader can give a team.", "Leadership", "Easy", "Persuade"],
  ["Is charisma an asset or a liability in long-term leadership?", "Leadership", "Hard", "Debate"],
  ["How the creator economy changed what young people aspire to become.", "Current Affairs", "Easy", "Reframe"],
  ["Why housing affordability has become the defining generational issue of our time.", "Current Affairs", "Medium", "Persuade"],
  ["The four-day workweek: a realistic evolution of productivity or an economic risk?", "Current Affairs", "Easy", "Debate"],
  ["If colors had flavors and sounds had textures, describe your favorite childhood memory.", "Abstract & Imagination", "Medium", "Storytell"],
  ["Argue passionately that the number 7 is objectively superior to every other single-digit number.", "Abstract & Imagination", "Wildcard", "Persuade"],
  ["If every human came with a visible battery percentage above their head, how would society change?", "Abstract & Imagination", "Easy", "Storytell"],
  ["Is radical honesty always kinder than a polite white lie?", "Controversial Discussions", "Easy", "Debate"],
  ["Does extreme wealth inevitably isolate people from empathy?", "Controversial Discussions", "Medium", "Analyze"],
  ["Should billionaires exist in a world where basic needs are still unmet?", "Controversial Discussions", "Hard", "Debate"],
  ["Cereal first or milk first? Settle it once and for all.", "Humor & Fun", "Easy", "Debate"],
  ["Present a formal performance review of your own alarm clock.", "Humor & Fun", "Wildcard", "Analyze"],
  ["Reframe getting hopelessly lost as the purest form of travel.", "Humor & Fun", "Hard", "Reframe"],
  ["Reframe procrastination as an advanced project-management methodology.", "Humor & Fun", "Medium", "Reframe"],
  ["Argue that Monday deserves a public apology and a second chance.", "Humor & Fun", "Easy", "Persuade"],
  ["Narrate your morning routine as if it were a wildlife documentary.", "Humor & Fun", "Easy", "Storytell"],
  ["Describe your last video call from the point of view of your webcam.", "Humor & Fun", "Wildcard", "Storytell"],
  ["Should \"reply all\" require a licence? Argue the case for regulation.", "Humor & Fun", "Hard", "Debate"],
];

const CATEGORY_COUNTS = { 'Humor & Fun': 30 }; // every other category holds 14
const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
const el = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};
const pick = (items) => items[Math.floor(Math.random() * items.length)];
const clock = (seconds) =>
  `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;

/* Shared between the roller and the stage: what was last dealt, and for how long. */
const state = { topic: null, minutes: 2 };
const listeners = [];
const publish = () => listeners.forEach((fn) => fn(state));

/* ------------------------------------------------------------------ 1. roller */
function initRoller() {
  const root = $('.rw');
  const frame = $('.hero__frame');
  if (!root || !frame) return null;
  const strip = $('[data-roller]', root);
  const meta = $('.rw__meta', root);
  const dock = $('.rw__dock', root);
  if (!strip || !meta || !dock) return null;

  // The illustration becomes a control: expose it to assistive tech as one.
  frame.removeAttribute('role');
  frame.removeAttribute('aria-label');
  dock.removeAttribute('aria-hidden');
  root.classList.add('is-live');
  // A working roller must be fully on screen: the frame stops fading out at the fold.
  frame.classList.add('is-live');
  frame.closest('.hero')?.classList.add('has-live-roller');

  const live = el('p', 'sr-only');
  live.setAttribute('aria-live', 'polite');
  root.append(live);

  let pool = BANK;
  let funnyOnly = false;
  let spinning = false;
  let seen = [];
  let idleTimer = null;
  let pauseControl = $('[data-roller-pause]');

  const row = (topic) => el('p', 'rw__row', topic[0]);
  const rowHeight = () => strip.firstElementChild.getBoundingClientRect().height;
  const describe = (t) => `${t[1].toUpperCase()} · ${t[2].toUpperCase()} · LENS: ${t[3].toUpperCase()}`;

  /** A topic not shown recently, so repeated spins stay fresh. */
  const next = () => {
    let options = pool.filter((t) => !seen.includes(t[0]));
    if (options.length === 0) {
      seen = [];
      options = pool;
    }
    const topic = pick(options);
    seen = [...seen.slice(-Math.max(0, Math.min(20, pool.length - 2))), topic[0]];
    return topic;
  };

  // The three rows on screen: above the band, in the band, below it.
  let view = [pick(BANK), next(), pick(BANK)];
  const settle = () => {
    strip.replaceChildren(...view.map(row));
    strip.children[1].classList.add('is-landed');
    meta.textContent = describe(view[1]);
  };
  settle();

  // --- controls ---
  const oldSpin = $('.rw__spin', dock);
  const spinBtn = el('button', 'rw__spin');
  spinBtn.type = 'button';
  spinBtn.innerHTML = oldSpin ? oldSpin.innerHTML : 'Spin';
  if (oldSpin) oldSpin.replaceWith(spinBtn);
  else dock.prepend(spinBtn);
  const spinLabel = spinBtn.firstChild;

  const minutes = $('.rw__mins', dock);
  if (minutes) {
    minutes.setAttribute('role', 'group');
    minutes.setAttribute('aria-label', 'Minutes on the clock');
    $$('i', minutes).forEach((chip) => {
      const button = el('button', chip.className, chip.textContent);
      button.type = 'button';
      button.setAttribute('aria-pressed', String(chip.classList.contains('is-on')));
      button.setAttribute('aria-label', `${chip.textContent} minute${chip.textContent === '1' ? '' : 's'}`);
      button.addEventListener('click', () => {
        $$('button', minutes).forEach((b) => {
          b.classList.toggle('is-on', b === button);
          b.setAttribute('aria-pressed', String(b === button));
        });
        state.minutes = Number(button.textContent);
        publish();
      });
      chip.replaceWith(button);
    });
  }

  const funny = el('button', 'rw__funny', 'Funny only');
  funny.type = 'button';
  funny.setAttribute('aria-pressed', 'false');
  dock.append(funny);

  const after = el('p', 'rw__after');
  after.hidden = true;
  const afterLink = el('a', 'rw__after-link', 'Speak on it in the app');
  afterLink.href = './index.html';
  after.append(el('span', '', 'Landed. '), afterLink);
  root.append(after);

  const stopIdle = () => {
    window.clearInterval(idleTimer);
    idleTimer = null;
    if (pauseControl) pauseControl.hidden = true;
  };

  // --- the spin ---
  function spin(category) {
    if (spinning) return;
    stopIdle();
    if (category) {
      funnyOnly = category === 'Humor & Fun';
      funny.setAttribute('aria-pressed', String(funnyOnly));
      pool = BANK.filter((t) => t[1] === category);
      seen = [];
    }
    const target = next();
    const tail = pick(BANK);
    const passing = Array.from({ length: 22 }, () => pick(BANK));

    const finish = () => {
      view = [passing[passing.length - 1], target, tail];
      settle();
      spinning = false;
      root.classList.remove('is-spinning');
      spinBtn.disabled = false;
      spinLabel.textContent = 'Spin again';
      after.hidden = false;
      live.textContent = `Landed on: ${target[0]} ${target[1]}, ${target[2]}, lens ${target[3]}.`;
      state.topic = target;
      publish();
    };

    spinning = true;
    spinBtn.disabled = true;
    spinLabel.textContent = 'Rolling';
    after.hidden = true;

    if (reduceMotion.matches) {
      finish(); // no travel: the new topic simply takes the band
      return;
    }

    // What is on screen, then a run of passing topics, then the target.
    strip.replaceChildren(...[...view, ...passing, target, tail].map(row));
    const distance = (strip.children.length - 3) * rowHeight(); // target stops in the band
    root.classList.add('is-spinning');
    meta.textContent = funnyOnly ? 'HUMOR & FUN · ROLLING' : '254 TOPICS · ROLLING';

    const animation = strip.animate(
      [{ transform: 'translateY(0)' }, { transform: `translateY(${-distance}px)` }],
      { duration: 2400, easing: 'cubic-bezier(0.12, 0.72, 0.1, 1)', fill: 'forwards' }
    );
    // Lift the blur before the roller stops, so the landing reads crisply.
    window.setTimeout(() => root.classList.remove('is-spinning'), 1400);
    animation.onfinish = () => {
      animation.cancel();
      finish();
    };
  }

  spinBtn.addEventListener('click', () => spin());
  funny.addEventListener('click', () => {
    if (spinning) return;
    funnyOnly = !funnyOnly;
    funny.setAttribute('aria-pressed', String(funnyOnly));
    pool = funnyOnly ? BANK.filter((t) => t[1] === 'Humor & Fun') : BANK;
    seen = [];
    spin();
  });

  // Space spins while the roller is on screen and focus is not in a control.
  let rollerVisible = true;
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(([entry]) => { rollerVisible = entry.isIntersecting; }, { threshold: 0.4 })
      .observe(root);
  }
  document.addEventListener('keydown', (event) => {
    if (event.code !== 'Space' || event.repeat || !rollerVisible) return;
    const target = event.target;
    if (target instanceof Element && target.closest('button, a, input, select, textarea, [role="button"]')) return;
    event.preventDefault();
    spin();
  });

  // --- idle: one quiet step every few seconds until the visitor takes over ---
  const tick = () => {
    if (spinning || document.hidden) return;
    const upcoming = next();
    strip.append(row(upcoming));
    const step = strip.animate(
      [{ transform: 'translateY(0)' }, { transform: `translateY(${-rowHeight()}px)` }],
      { duration: 520, easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)', fill: 'forwards' }
    );
    step.onfinish = () => {
      step.cancel();
      if (spinning) return;
      view = [view[1], view[2], upcoming];
      settle();
    };
  };
  if (reduceMotion.matches) {
    if (pauseControl) pauseControl.hidden = true;
  } else {
    idleTimer = window.setInterval(tick, 3200);
    if (pauseControl) {
      // Swap the CSS-loop pause for one that controls this ticker.
      const fresh = pauseControl.cloneNode(true);
      pauseControl.replaceWith(fresh);
      pauseControl = fresh;
      fresh.addEventListener('click', () => {
        const paused = fresh.getAttribute('aria-pressed') !== 'true';
        fresh.setAttribute('aria-pressed', String(paused));
        fresh.setAttribute('aria-label', paused ? 'Play the roller' : 'Pause the roller');
        window.clearInterval(idleTimer);
        idleTimer = paused ? null : window.setInterval(tick, 3200);
      });
    }
  }

  // --- a spotlight that follows the pointer across the frame ---
  if (window.matchMedia('(hover: hover) and (pointer: fine)').matches && !reduceMotion.matches) {
    frame.classList.add('has-spot');
    frame.addEventListener('pointermove', (event) => {
      const box = frame.getBoundingClientRect();
      frame.style.setProperty('--mx', `${event.clientX - box.left}px`);
      frame.style.setProperty('--my', `${event.clientY - box.top}px`);
    });
  }

  return { spin, root };
}

/* Lens for each session shown in the stage's list (from the app's bank). */
const ITEM_LENS = {
  "How cognitive dissonance makes smart people defend bad decisions.": "Analyze",
  "Why pricing is a signal of positioning, not just a math equation.": "Reframe",
  "Describe a single ordinary Tuesday in the year 2045.": "Storytell",
  "Why protecting your mornings changes the trajectory of your entire week.": "Persuade",
  "How architecture shapes the way strangers treat one another in a city.": "Reframe",
  "Does progress in science automatically mean progress in wisdom?": "Debate",
  "Why friction in software design is sometimes a feature, not a bug.": "Reframe",
  "What does it actually mean to live a “well-spent” day?": "Storytell",
  "Why hustle culture fell out of favor, and what replaced it.": "Analyze"
};

/* ------------------------------------------------------------------ 2. stage */
function initStage() {
  const app = $('#stage .app');
  const clockEl = $('.sw__clock', app || document);
  const fill = $('.sw__track i', app || document);
  const topicEl = $('.sw__topic', app || document);
  const metaEl = $('.sw__meta', app || document);
  const ctrl = $('.sw__ctrl', app || document);
  if (!app || !clockEl || !fill || !topicEl || !metaEl || !ctrl) return;

  app.removeAttribute('role');
  app.removeAttribute('aria-label');
  app.classList.add('is-live');
  clockEl.setAttribute('role', 'timer');

  let total = 180;
  let remaining = 102; // the illustration's 01:42
  let running = true;
  let visible = false;
  let done = false;

  const [pauseSpan, finishSpan] = $$('.sw__pill', ctrl);
  const toButton = (span) => {
    const button = el('button', span.className, span.textContent);
    button.type = 'button';
    span.replaceWith(button);
    return button;
  };
  const pauseBtn = toButton(pauseSpan);
  const finishBtn = toButton(finishSpan);
  const note = el('p', 'sw__note', 'This clock is live. Try it.');
  ctrl.after(note);

  const render = () => {
    clockEl.textContent = clock(remaining);
    fill.style.width = `${Math.min(100, ((total - remaining) / total) * 100)}%`;
    app.classList.toggle('is-urgent', running && remaining <= 15 && remaining > 0);
    app.classList.toggle('is-done', done);
    pauseBtn.textContent = done ? 'Restart' : running ? 'Pause' : 'Resume';
  };

  const load = (topic, meta, minutes, startAt) => {
    topicEl.textContent = topic;
    metaEl.textContent = meta;
    total = minutes * 60;
    remaining = startAt ?? total;
    running = true;
    done = false;
    note.textContent = 'This clock is live. Try it.';
    render();
  };

  window.setInterval(() => {
    if (!running || !visible || done || document.hidden) return;
    remaining -= 1;
    if (remaining <= 0) {
      remaining = 0;
      done = true;
      running = false;
      note.textContent = 'Time. In the app, this is where the bell rings.';
    }
    render();
  }, 1000);

  pauseBtn.addEventListener('click', () => {
    if (done) {
      remaining = total;
      done = false;
      running = true;
      note.textContent = 'From the top.';
    } else {
      running = !running;
      note.textContent = running ? 'Running.' : 'Paused. The clock waits for you.';
    }
    render();
  });

  finishBtn.addEventListener('click', () => {
    const spoken = total - remaining;
    remaining = total;
    done = false;
    running = false;
    note.textContent =
      spoken > 0
        ? `Finished after ${clock(spoken)}. In the app, that counts toward your streak.`
        : 'Nothing on the clock yet. Press Start when you are ready.';
    render();
    pauseBtn.textContent = 'Start';
  });

  // The session list is a picker: choose one and it takes the stage.
  const items = $$('.sw__item', app);
  items.forEach((item) => {
    item.setAttribute('role', 'button');
    item.tabIndex = 0;
    const choose = () => {
      items.forEach((i) => i.classList.toggle('is-on', i === item));
      const [category, mins, difficulty] = $('span', item).textContent.split(' · ');
      const lens = ITEM_LENS[$('b', item).textContent] ?? 'Analyze';
      load(
        $('b', item).textContent,
        `${category.toUpperCase()} · ${difficulty.toUpperCase()} · LENS: ${lens.toUpperCase()}`,
        parseInt(mins, 10) || 2
      );
    };
    item.addEventListener('click', choose);
    item.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        choose();
      }
    });
  });

  // Whatever the roller dealt above is what is on stage here.
  listeners.push(({ topic, minutes }) => {
    if (!topic) return;
    items.forEach((i) => i.classList.remove('is-on'));
    load(topic[0], `${topic[1].toUpperCase()} · ${topic[2].toUpperCase()} · LENS: ${topic[3].toUpperCase()}`, minutes);
  });

  if ('IntersectionObserver' in window) {
    new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; }, { threshold: 0.3 }).observe(app);
  } else {
    visible = true;
  }
  render();
}

/* ------------------------------------------------------------------ 3. lenses */
const LENS_DEMOS = [
  {
    topic: 'Is a hot dog a sandwich?',
    lines: {
      PERSUADE: 'By the end of this minute, you will agree it is a sandwich.',
      ANALYZE: 'Start with the definition: bread, a filling, and how the two meet.',
      STORYTELL: 'I was nine, at a ballpark, when my uncle called it a sandwich.',
      DEBATE: 'It is not a sandwich, and here is the line I will defend.',
      INSPIRE: 'If we can settle this one kindly, we can settle anything.',
      REFRAME: 'The real question is who gets to decide what a word means.',
    },
  },
  {
    topic: 'Why rest is not the opposite of productivity.',
    lines: {
      PERSUADE: 'Give me two minutes and I will get you to take tomorrow morning off.',
      ANALYZE: 'Three things happen when you stop: recovery, sorting, and distance.',
      STORYTELL: 'The best idea I had last year arrived on a walk I nearly skipped.',
      DEBATE: 'Hustle without rest is not ambition. It is a slow leak.',
      INSPIRE: 'Picture the work you could do if you arrived at it rested.',
      REFRAME: 'Rest is not time off from the work. It is part of the work.',
    },
  },
];

function initLenses() {
  const grid = $('.lens-grid');
  const head = $('#lenses .section-head');
  if (!grid || !head) return;
  const cards = $$('.card', grid);
  let demo = 0;
  let selected = cards[0];

  const bar = el('div', 'lens-demo');
  const label = el('p', 'lens-demo__label', 'Same topic, six ways in');
  const topic = el('p', 'lens-demo__topic');
  const swap = el('button', 'lens-demo__swap', 'Try another topic');
  swap.type = 'button';
  bar.append(label, topic, swap);
  head.after(bar);

  const render = () => {
    topic.textContent = LENS_DEMOS[demo].topic;
    cards.forEach((card) => {
      const name = $('.lens-chip', card).textContent.trim();
      const on = card === selected;
      card.classList.toggle('is-on', on);
      card.setAttribute('aria-pressed', String(on));
      $('.lens-line', card).textContent = `“${LENS_DEMOS[demo].lines[name]}”`;
    });
  };

  cards.forEach((card) => {
    card.setAttribute('role', 'button');
    card.tabIndex = 0;
    card.append(el('p', 'lens-line'));
    const choose = () => {
      selected = card;
      render();
    };
    card.addEventListener('click', choose);
    card.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        choose();
      }
    });
  });
  swap.addEventListener('click', () => {
    demo = (demo + 1) % LENS_DEMOS.length;
    render();
  });
  grid.classList.add('is-live');
  render();
}

/* ------------------------------------------------------------------ 4. topics */
function initTopics(roller) {
  const list = $('#topics .chip-row');
  if (!list) return;

  const panel = el('div', 'samples');
  const heading = el('p', 'samples__head');
  const items = el('ul', 'samples__list');
  const action = el('button', 'samples__spin', 'Spin this category');
  action.type = 'button';
  panel.append(heading, items, action);
  list.after(panel);
  list.classList.add('has-samples');

  let selected = 'Humor & Fun';
  const chips = $$('li', list).map((li) => {
    const name = li.textContent.trim();
    const button = el('button', 'chip-btn', name);
    button.type = 'button';
    li.replaceChildren(button);
    li.classList.add('has-btn');
    button.addEventListener('click', () => {
      selected = name;
      render();
    });
    return { name, button, li };
  });

  const render = () => {
    chips.forEach(({ name, button, li }) => {
      const on = name === selected;
      li.classList.toggle('is-on', on);
      button.setAttribute('aria-pressed', String(on));
    });
    const count = CATEGORY_COUNTS[selected] ?? 14;
    heading.textContent = `${selected} · ${count} topics. A few of them:`;
    items.replaceChildren(
      ...BANK.filter((t) => t[1] === selected).slice(0, 3).map((t) => {
        const li = el('li');
        li.append(el('span', 'samples__topic', t[0]), el('span', 'samples__meta', `${t[2]} · ${t[3]}`));
        return li;
      })
    );
  };

  action.addEventListener('click', () => {
    if (!roller) return;
    roller.root.scrollIntoView({ behavior: reduceMotion.matches ? 'auto' : 'smooth', block: 'center' });
    window.setTimeout(() => roller.spin(selected), reduceMotion.matches ? 0 : 650);
  });
  render();
}

/* ------------------------------------------------------------------ 5. progress */
function initStats() {
  const numbers = $$('#progress .stat b');
  if (numbers.length === 0 || reduceMotion.matches || !('IntersectionObserver' in window)) return;
  const targets = numbers.map((n) => Number(n.textContent));
  const run = () => {
    const start = performance.now();
    const frame = (now) => {
      const p = Math.min(1, (now - start) / 900);
      const eased = 1 - Math.pow(1 - p, 3);
      numbers.forEach((n, i) => { n.textContent = String(Math.round(targets[i] * eased)); });
      if (p < 1) requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  };
  const observer = new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) return;
    observer.disconnect();
    run();
  }, { threshold: 0.6 });
  observer.observe(numbers[0].closest('.stats-row') ?? numbers[0]);
}

const roller = initRoller();
initStage();
initLenses();
initTopics(roller);
initStats();
