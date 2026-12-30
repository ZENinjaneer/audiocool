/* AudioCool Desktop web UI: a small single-page app, no build step, no dependencies. */
'use strict';

(() => {
  // ---------------------------------------------------------------------------------------
  // Helpers

  const $ = (sel, el = document) => el.querySelector(sel);
  const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
  const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESC[c]);

  class Raw { constructor(s) { this.s = s; } toString() { return this.s; } }
  const raw = (s) => new Raw(s);
  const out = (v) => (v == null || v === false ? '' : v instanceof Raw ? v.s : Array.isArray(v) ? v.map(out).join('') : esc(v));
  /** Tagged template that escapes interpolated values (wrap trusted HTML with raw()). */
  const html = (strings, ...vals) => raw(strings.reduce((acc, s, i) => acc + s + (i < vals.length ? out(vals[i]) : ''), ''));

  const ICONS = {
    play: '<svg viewBox="0 0 24 24"><path d="M8 5.6v12.8a1 1 0 0 0 1.53.85l10.2-6.4a1 1 0 0 0 0-1.7L9.53 4.75A1 1 0 0 0 8 5.6Z"/></svg>',
    pause: '<svg viewBox="0 0 24 24"><rect x="6" y="5" width="4.2" height="14" rx="1.3"/><rect x="13.8" y="5" width="4.2" height="14" rx="1.3"/></svg>',
    back: '<svg viewBox="0 0 24 24"><path d="M3.5 12a8.5 8.5 0 1 0 2.6-6.1"/><path d="M3 4.5v5h5"/><path d="M10 9.5v5M13.5 9.5h2.2v5h-2.2z"/></svg>',
    fwd: '<svg viewBox="0 0 24 24"><path d="M20.5 12a8.5 8.5 0 1 1-2.6-6.1"/><path d="M21 4.5v5h-5"/><path d="M8.5 9.5v5M12 9.5h2.2v5H12z"/></svg>',
    search: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
    note: '<svg viewBox="0 0 24 24"><path d="M5 4h14v10.5L14.5 19H5z"/><path d="M14 19v-5h5"/><path d="M8.5 8.5h7M8.5 12h4"/></svg>',
    speech: '<svg viewBox="0 0 24 24"><path d="M4 5.5h16v10.5H10l-4.5 3.5V16H4z"/><path d="M8 9.5h8M8 12.5h5"/></svg>',
    mic: '<svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/></svg>',
    clock: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.2 2"/></svg>',
    edit: '<svg viewBox="0 0 24 24"><path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/></svg>',
    plus: '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>',
    undo: '<svg viewBox="0 0 24 24"><path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/></svg>',
    download: '<svg viewBox="0 0 24 24"><path d="M12 4v11m0 0-4.5-4.5M12 15l4.5-4.5M5 20h14"/></svg>',
    upload: '<svg viewBox="0 0 24 24"><path d="M12 16V5m0 0L7.5 9.5M12 5l4.5 4.5M5 20h14"/></svg>',
    folder: '<svg viewBox="0 0 24 24"><path d="M3 7.5A2.5 2.5 0 0 1 5.5 5H9l2 2h7.5A2.5 2.5 0 0 1 21 9.5v7a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 16.5z"/></svg>',
    trash: '<svg viewBox="0 0 24 24"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/></svg>',
    dots: '<svg viewBox="0 0 24 24"><circle cx="5" cy="12" r="1.4" fill="currentColor"/><circle cx="12" cy="12" r="1.4" fill="currentColor"/><circle cx="19" cy="12" r="1.4" fill="currentColor"/></svg>',
    left: '<svg viewBox="0 0 24 24"><path d="m15 18-6-6 6-6"/></svg>',
    sun: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6 6 6M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"/></svg>',
    moon: '<svg viewBox="0 0 24 24"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>',
    auto: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor"/></svg>',
    wave: '<svg viewBox="0 0 24 24"><path d="M3 12h1.5M7 8.5v7M11 5v14M15 8v8M19 10.5v3"/></svg>',
    phone: '<svg viewBox="0 0 24 24"><rect x="7" y="2.5" width="10" height="19" rx="2.2"/><path d="M11 18.5h2"/></svg>',
    x: '<svg viewBox="0 0 24 24"><path d="M18 6 6 18M6 6l12 12"/></svg>',
    check: '<svg viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7"/></svg>',
    alert: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.5h.01"/></svg>',
    copy: '<svg viewBox="0 0 24 24"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h8"/></svg>',
    refresh: '<svg viewBox="0 0 24 24"><path d="M20 12a8 8 0 1 1-2.34-5.66L20 8.5"/><path d="M20 3.5v5h-5"/></svg>',
    chip: '<svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9.5 2.5v3.5M14.5 2.5v3.5M9.5 18v3.5M14.5 18v3.5M2.5 9.5H6M2.5 14.5H6M18 9.5h3.5M18 14.5h3.5"/></svg>',
    heading: '<svg viewBox="0 0 24 24"><path d="M6 4.5v15M18 4.5v15M6 12h12"/></svg>',
    image: '<svg viewBox="0 0 24 24"><rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="9" cy="10" r="1.6"/><path d="m4 17 5-4.5 3.5 3 3-2.5 4.5 4"/></svg>',
    screen: '<svg viewBox="0 0 24 24"><rect x="3" y="4.5" width="18" height="12" rx="2"/><path d="M8.5 20h7M12 16.5V20"/></svg>',
    user: '<svg viewBox="0 0 24 24"><circle cx="12" cy="8.5" r="3.5"/><path d="M5 20a7 7 0 0 1 14 0"/></svg>',
    down: '<svg viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg>',
    info: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.5h.01"/></svg>',
    target: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3.2"/><path d="M12 3v3.2M12 17.8V21M3 12h3.2M17.8 12H21"/></svg>',
    arrowdown: '<svg viewBox="0 0 24 24"><path d="M12 5v14m0 0-5-5m5 5 5-5"/></svg>',
    right: '<svg viewBox="0 0 24 24"><path d="m9 18 6-6-6-6"/></svg>',
    up: '<svg viewBox="0 0 24 24"><path d="m6 15 6-6 6 6"/></svg>',
    slide: '<svg viewBox="0 0 24 24"><path d="M3 4h18M4.5 4v10a1.5 1.5 0 0 0 1.5 1.5h12a1.5 1.5 0 0 0 1.5-1.5V4M12 15.5V19m-3.5 2L12 19l3.5 2"/><path d="M8 8.5h8M8 11.5h5"/></svg>',
    overlap: '<svg viewBox="0 0 24 24"><path d="M3.5 4.5h11v8h-6l-3.5 3v-3H3.5z"/><path d="M14.5 8.5h6v8.5H19v3l-3.5-3H10v-4.5"/></svg>',
    team: '<svg viewBox="0 0 24 24"><circle cx="9" cy="8.5" r="3.2"/><path d="M3 19.5a6 6 0 0 1 12 0"/><path d="M15.5 5.6a3.2 3.2 0 0 1 0 5.8M17.5 14a6 6 0 0 1 3.5 5.5"/></svg>',
    share: '<svg viewBox="0 0 24 24"><circle cx="18" cy="5.5" r="2.5"/><circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="18.5" r="2.5"/><path d="m8.3 10.8 7.4-4.1M8.3 13.2l7.4 4.1"/></svg>',
    lock: '<svg viewBox="0 0 24 24"><rect x="5" y="10.5" width="14" height="10" rx="2.2"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/></svg>',
    sliders: '<svg viewBox="0 0 24 24"><path d="M4 7h8M16.5 7H20M4 12h2.5M11 12h9M4 17h10M18.5 17H20"/><circle cx="14.2" cy="7" r="2.2"/><circle cx="8.8" cy="12" r="2.2"/><circle cx="16.2" cy="17" r="2.2"/></svg>',
    signout: '<svg viewBox="0 0 24 24"><path d="M10 4.5H7A2.5 2.5 0 0 0 4.5 7v10A2.5 2.5 0 0 0 7 19.5h3"/><path d="M14.5 8 18.5 12l-4 4M18.5 12H9.5"/></svg>',
  };
  const icon = (name) => raw(ICONS[name] || '');

  async function api(path, opts = {}) {
    const init = { method: opts.method || 'GET', headers: {} };
    if (init.method !== 'GET') init.headers['X-AudioCool'] = '1';
    if (opts.json !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.json);
    }
    const res = await fetch('/ui/api' + path, init);
    let data = null;
    try { data = await res.json(); } catch (e) { /* not JSON */ }
    if (!res.ok) throw Object.assign(new Error((data && data.error) || `${res.status} ${res.statusText}`), { status: res.status });
    return data;
  }

  const pad2 = (n) => String(n).padStart(2, '0');
  /** "05:07" under an hour, "1:02:05" from an hour on (same as the phone). */
  function fmtTime(ms) {
    const t = Math.max(0, Math.floor((ms || 0) / 1000));
    const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
    return h > 0 ? `${h}:${pad2(m)}:${pad2(s)}` : `${pad2(m)}:${pad2(s)}`;
  }
  function fmtDuration(ms) {
    const t = Math.round((ms || 0) / 1000);
    if (t < 60) return `${t} s`;
    const h = Math.floor(t / 3600), m = Math.round((t % 3600) / 60);
    if (h === 0) return `${m} min`;
    return m ? `${h} h ${m} min` : `${h} h`;
  }
  const fmtDate = (ms) => new Date(ms).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
  const fmtClock = (ms) => new Date(ms).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
  const fmtDateTime = (ms) => `${fmtDate(ms)} · ${fmtClock(ms)}`;
  const plural = (n, word) => `${n} ${n === 1 ? word : /(s|x|ch|sh)$/.test(word) ? `${word}es` : `${word}s`}`;
  /** Seconds of speech as a whole number, rounded down: a voice just short of what is needed is never said to have it. */
  const wholeSeconds = (s) => Math.floor((s || 0) + 1e-6);
  function ago(ms) {
    const s = Math.round((Date.now() - ms) / 1000);
    if (s < 45) return 'just now';
    if (s < 3600) return `${Math.round(s / 60)} min ago`;
    if (s < 86400) return `${Math.round(s / 3600)} h ago`;
    return fmtDate(ms);
  }

  /** Text with <mark>s; ranges are code-point offsets from the server. */
  function highlight(text, ranges) {
    const chars = Array.from(text || '');
    let res = '', pos = 0;
    for (const [a, b] of ranges || []) {
      res += esc(chars.slice(pos, a).join('')) + '<mark>' + esc(chars.slice(a, b).join('')) + '</mark>';
      pos = b;
    }
    return raw(res + esc(chars.slice(pos).join('')));
  }

  function toast(message, kind = '') {
    const el = document.createElement('div');
    el.className = `toast ${kind}`;
    el.textContent = message;
    $('#toasts').append(el);
    setTimeout(() => { el.style.opacity = '0'; el.style.transition = 'opacity .3s'; }, kind === 'err' ? 5200 : 2600);
    setTimeout(() => el.remove(), kind === 'err' ? 5600 : 3000);
  }

  /** Repeats fn every ms (a number or a function returning one; at most every 10 s while the tab
   * is hidden); returns a stop function. */
  function poll(fn, ms) {
    let timer = null, stopped = false;
    const interval = () => {
      const base = Number(typeof ms === 'function' ? ms() : ms) || 4000;
      return document.hidden ? Math.max(base, 10000) : base;
    };
    const tick = async () => {
      if (stopped) return;
      try { await fn(); } catch (e) { /* keep polling */ }
      if (!stopped) timer = setTimeout(tick, interval());
    };
    timer = setTimeout(tick, interval());
    return () => { stopped = true; clearTimeout(timer); };
  }

  /** Where a voice's name came from, in words and as a small mark: a person's word has no mark. */
  const NAME_SOURCES = {
    you: { words: 'named by you' },
    phone: { words: 'named on the phone', icons: ['phone'] },
    voiceprint: { words: 'recognized by voice', icons: ['wave'] },
    screen: { words: 'read from the screen', icons: ['screen'] },
    'voiceprint+screen': { words: 'recognized by voice, and read from the screen', icons: ['wave', 'screen'] },
    microphone: { words: 'heard on your microphone', icons: ['mic'] },
    'microphone+voiceprint': { words: 'heard on your microphone, and recognized by voice', icons: ['mic', 'wave'] },
    'microphone+screen': { words: 'heard on your microphone, and read from the screen', icons: ['mic', 'screen'] },
    'microphone+voiceprint+screen': { words: 'heard on your microphone, recognized by voice, and read from the screen', icons: ['mic', 'wave', 'screen'] },
    context: { words: 'from what was said', icons: ['speech'] },
  };
  /** The bands a voice is heard in (the server's naming.py): how a person's voice is known in
   * each, and what a voice heard in it came through. */
  const BAND_ON = { wide: 'in a meeting', narrow: 'on a phone line' };
  const BAND_HEARD = { wide: 'a meeting’s sound', narrow: 'a phone line' };
  /** What the session page says of a voice that sounded different here from how its person was
   * known, so that it was kept as another way they sound (``profile``: People.started_in). */
  function soundedDifferent(profile) {
    if (!profile || !profile.name) return '';
    const name = profile.name;
    return profile.why === 'band' ? `${name} sounded different here (${BAND_HEARD[profile.band] || 'another way'}): kept as another way ${name} sounds.`
      : `${name} sounded different here: kept as another way ${name} sounds ${BAND_ON[profile.band] || ''}.`.replace(' .', '.');
  }
  /** What a job that isn't a transcription is doing, what it is for (said while it runs), and
   * what is said when it is done. A summary (the recap) is the session's, not a recording's. */
  const JOB_KINDS = { screen: 'Reading the screen', voices: 'Matching voices', speakers: 'Telling voices apart', recap: 'Writing the summary', slides: 'Finding the slides' };
  const JOB_AIMS = { screen: 'working out who is who', voices: 'working out who is who', speakers: 'working out who is who' };
  const JOB_DONE = { screen: 'The screen has been read', voices: 'Voices matched', speakers: 'Voices told apart', recap: 'Summary written', slides: 'The slides have been looked for' };
  const jobDoes = (j, what) => JOB_KINDS[j.kind] || what;

  function closeMenus(except) {
    $$('.menu-pop').forEach((m) => { if (m !== except) m.hidden = true; });
  }
  /** How far a menu that spans ``left`` to ``right`` (px) is moved sideways to be inside a window
   * ``width`` wide, 8 px from its edges: one opened from a button near the right edge (the
   * Library's Move to…, at 1280 px) is moved left, and none further than its own left edge
   * allows. 0 for one that is inside already. */
  function intoView(left, right, width) {
    if (right > width - 8) return Math.round(Math.max(width - 8 - right, 8 - left));
    return left < 8 ? Math.round(8 - left) : 0;
  }
  /** Moves a menu just opened inside the window (intoView). */
  function keepInside(pop) {
    pop.style.transform = '';
    const r = pop.getBoundingClientRect(), by = intoView(r.left, r.right, document.documentElement.clientWidth);
    if (by) pop.style.transform = `translateX(${by}px)`;
  }
  document.addEventListener('click', (e) => {
    const toggle = e.target.closest('[data-menu]');
    if (toggle) {
      const pop = toggle.parentElement.querySelector('.menu-pop');
      closeMenus(pop);
      pop.hidden = !pop.hidden;
      if (!pop.hidden) keepInside(pop);
      e.stopPropagation();
      return;
    }
    if (!e.target.closest('.menu-pop')) closeMenus();
  });

  // ---------------------------------------------------------------------------------------
  // Theme

  // Dark unless the person chose otherwise with the button: light, dark, or 'system' (the
  // system's setting). The choice is kept in localStorage (ac-theme), and only when it is made:
  // 'auto', which the page used to keep for everybody before dark was the default, counts as no
  // choice. Keycloak's sign-in pages read the same choice where they are at the page's address
  // (deploy/keycloak/themes/audiocool/login/resources/js/theme.js), and index.html puts it on
  // before the page is drawn.
  const THEMES = ['dark', 'light', 'system'];
  function currentTheme() {
    try { const t = localStorage.getItem('ac-theme'); return THEMES.includes(t) ? t : 'dark'; } catch (e) { return 'dark'; }
  }
  function applyTheme(t, keep) {
    if (t === 'system') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
    if (keep) { try { localStorage.setItem('ac-theme', t); } catch (e) { /* private mode */ } }
    const btn = $('#theme-btn');
    btn.innerHTML = ICONS[t === 'system' ? 'auto' : t === 'light' ? 'sun' : 'moon'];
    btn.title = `Theme: ${t === 'system' ? "the system's" : t} (click to change)`;
  }
  $('#theme-btn').addEventListener('click', () => applyTheme(THEMES[(THEMES.indexOf(currentTheme()) + 1) % THEMES.length], true));
  applyTheme(currentTheme(), false);

  // ---------------------------------------------------------------------------------------
  // What this browser keeps, and whose it is
  //
  // On a server that several people sign in to, a browser may be one that people take turns on.
  // What the page keeps of a person's meetings (what is heard of a recording, by session and
  // recording id; the notices put away, whose keys have those ids and a participant's name) is
  // then kept under a mark of that person's own, and only theirs is ever read: when somebody else's
  // page opens in this browser, what the one before kept goes. Signing out takes everything the
  // page keeps, but the theme, and a page left for another site comes back from the browser's
  // back/forward cache only by being loaded again (below). On the single-user app all of it is
  // as it always was: kept under the plain names, for whoever has the page.

  /** What is kept of a person's meetings, in localStorage. */
  const PERSONAL_KEPT = ['ac-hear-by', 'ac-notices'];
  /** What signing out leaves: how the screen looks, which is the browser's and nobody's own. */
  const SIGN_OUT_LEAVES = ['ac-theme'];

  /** A short mark for a person, to keep their things under: not their name, which would
   * otherwise be left readable in the browser's storage. Two FNV-1a hashes, 64 bits in all. */
  function personMark(text) {
    let a = 0x811c9dc5, b = 0x050c5d1f;
    for (const ch of String(text)) {
      const c = ch.codePointAt(0);
      a = Math.imul(a ^ c, 0x01000193) >>> 0;
      b = Math.imul(b ^ c, 0x01000193) >>> 0;
    }
    return a.toString(16).padStart(8, '0') + b.toString(16).padStart(8, '0');
  }

  const keeping = {
    /** Whose page this is: undefined until the server has said, '' on the single-user app, and
     * a person's mark once signed in. Until it is known, nothing of a person's is read or kept. */
    who: undefined,
    /** The name something of a person's is kept under. */
    name(key) { return this.who ? `${key}@${this.who}` : key; },
    get(key) {
      if (this.who === undefined) return null;
      try { return localStorage.getItem(this.name(key)); } catch (e) { return null; }
    },
    set(key, value) {
      if (this.who === undefined) return;
      try { localStorage.setItem(this.name(key), value); } catch (e) { /* private mode: for this visit */ }
    },
    /** The server says who is signed in (``signedIn`` of /info: null on the single-user app). The
     * first time, what anybody else kept here goes. Another person after that (somebody else
     * signed in on this browser while the page was open): the page is loaded again, for them, and
     * false is returned. */
    know(signedIn) {
      const who = signedIn ? personMark(signedIn.key || signedIn.username || '') : '';
      if (this.who === undefined) {
        this.who = who;
        if (who) this.dropOthers();
        return true;
      }
      if (who === this.who) return true;
      this.who = undefined;
      leavePage();
      location.reload();
      return false;
    },
    /** Takes what is kept of anybody's meetings but this person's: the plain names included,
     * which a page from before people signed in would have left. */
    dropOthers() {
      try {
        for (let i = localStorage.length - 1; i >= 0; i -= 1) {
          const k = localStorage.key(i);
          const [base, mark] = k.split('@');
          if ((PERSONAL_KEPT.includes(base) || base === 'ac-hear' || base === 'ac-hear-2') && mark !== this.who) localStorage.removeItem(k);
        }
      } catch (e) { /* nothing kept, then */ }
    },
  };

  /** Takes everything the page keeps in this browser but SIGN_OUT_LEAVES: localStorage and
   * sessionStorage, and whatever is in the Cache API, a service worker or IndexedDB for this
   * site. The page puts nothing in the last three; anything that is there goes too, so that
   * nothing a later version keeps there is left behind. It waits at most a second and a half for
   * those, which the browser can take its time over. */
  async function forgetEverything() {
    keeping.who = undefined; // (nothing more is kept from here)
    try {
      for (let i = localStorage.length - 1; i >= 0; i -= 1) {
        const k = localStorage.key(i);
        if (!SIGN_OUT_LEAVES.includes(k)) localStorage.removeItem(k);
      }
    } catch (e) { /* none to take */ }
    try { sessionStorage.clear(); } catch (e) { /* none to take */ }
    const rest = (async () => {
      try { if (window.caches) for (const k of await caches.keys()) await caches.delete(k); } catch (e) { /* none */ }
      try { if (navigator.serviceWorker) for (const r of await navigator.serviceWorker.getRegistrations()) await r.unregister(); } catch (e) { /* none */ }
      try {
        if (window.indexedDB && indexedDB.databases) {
          for (const d of await indexedDB.databases()) if (d.name) indexedDB.deleteDatabase(d.name);
        }
      } catch (e) { /* none */ }
    })();
    await Promise.race([rest, new Promise((resolve) => { setTimeout(resolve, 1500); })]);
  }

  /** Where Sign out goes: the address the server gives (``signOutUrl``, which ends the
   * provider's session as well as the proxy's cookie), else the proxy's own sign-out. Only an
   * address on this site or an http(s) one is taken. */
  function signOutUrl(...from) {
    for (const x of from) {
      const url = x && x.signOutUrl;
      if (typeof url === 'string' && (/^\/(?!\/)/.test(url) || /^https?:\/\//i.test(url))) return url;
    }
    return '/oauth2/sign_out';
  }

  let signingOut = false;
  /** Signing out: what the page keeps goes, then the browser goes to sign out (signOutUrl). */
  async function signOut(url) {
    signingOut = true;
    await forgetEverything();
    location.assign(url);
  }

  /** What a person had on the page goes from it as it is left (signed in only): what is on
   * the screen, the search, the menu of their account, and the recording in the player.
   * Nothing of theirs is then left in the page a browser keeps for its Back button. */
  function leavePage() {
    $('#view').innerHTML = '';
    $('#search-input').value = '';
    $('#toasts').innerHTML = '';
    drawAccount(null);
    const player = $('#audio');
    try { player.pause(); player.removeAttribute('src'); delete player.dataset.src; player.load(); } catch (e) { /* not playing */ }
  }
  window.addEventListener('pagehide', () => { if (keeping.who || signingOut) leavePage(); });
  // A page the browser brings back from its back/forward cache, signed in, is loaded again:
  // the person may have signed out since, or somebody else signed in.
  window.addEventListener('pageshow', (e) => {
    if (e.persisted && (keeping.who || signingOut)) { leavePage(); location.reload(); }
  });

  /** Signed in, the server said the person isn't (signed out in another tab, say): nothing of
   * theirs stays on the page, which says so. */
  function signedOutHere() {
    leavePage();
    keeping.who = undefined;
    $('#view').innerHTML = out(html`<div class="card card-pad empty" id="signed-out">${icon('user')}<h2>You are signed out</h2><p>Nothing of yours is shown here any more.</p><a class="btn primary" href="/">Sign in again</a></div>`);
  }

  // ---------------------------------------------------------------------------------------
  // Shared state: models and job count (refreshed in the background)

  /** Whether this server pairs phones (``pairing`` of /ui/api/info, ``info``): not where it says
   * pairing is off (--no-pairing, AUDIOCOOL_PAIRING=off), and then the page offers nothing of it,
   * neither the Pair page nor a code nor a hint (phoneWords). A server that says nothing of it
   * (one from before it could) pairs, as it always did. */
  function pairingOn(info) {
    return !(info && info.pairing === false);
  }

  /** The words of the pages that speak of a phone, as this server has it (``pairing``:
   * pairingOn): where it pairs phones, as they always were; where pairing is off, the same with
   * nothing of a phone in them. Each is a string, or a function of what it says beside it. */
  function phoneWords(pairing) {
    if (pairing) {
      return {
        library: 'Record one here, pair the AudioCool app on your phone and send a session, or import an audio or video file or a phone backup folder.',
        jobs: 'Transcriptions you start here or from the phone show up in this list, with what follows them.',
        kept: ' (the phone keeps its copy)',
        awaited: 'Waiting for the audio from the phone.',
        awaitedFile: (file) => `The audio for this recording (${file}) hasn't arrived from the phone yet.`,
        model: 'Used when the phone or the Transcribe button doesn\'t pick one.',
        name: () => 'Shown on the phone when it finds this computer.',
        folder: 'Sessions are stored here in the phone\'s backup layout: this can be the phone\'s backup folder.',
        voicesKept: 'never in the library of sessions or on the phone',
        backup: 'Sessions from an AudioCool phone backup (Backup & restore on the phone) update the ones already here; desktop transcripts are kept.',
        summaries: (model, cuda) => [`${model} writes each session's summary here, and the phone's while the phone can reach this computer.`,
          `The phone then has it write its summaries here (chapters, whole sessions, answers to questions) instead of its own much smaller model: better, and quicker on ${cuda ? 'this GPU' : 'this computer'}. A session's summary has its topics, decisions and action items (the Summary tab of a session's page). It runs only while it is needed.`],
        summariesDelete: (model) => `Delete ${model}? The phone goes back to its own model until it's downloaded again.`,
        accounts: ['Everybody who has signed in has a space of their own: their meetings, voice library, phone and agents.',
          'Nobody else sees it unless they share a meeting. An admin can open anybody\'s meeting from here, and its owner is shown on its page that they did. Here an admin can also stop a lost phone or a leaked agent token from getting in: the person pairs the phone again, or makes a new token, on their own Settings.'],
      };
    }
    return {
      library: 'Record one here, or import an audio or video file or a backup.',
      jobs: 'Transcriptions you start here show up in this list, with what follows them.',
      kept: '',
      awaited: 'Its audio isn\'t in the library.',
      awaitedFile: (file) => `The audio for this recording (${file}) isn't in the library.`,
      model: 'Used when the Transcribe button doesn\'t pick one.',
      name: (server) => `What the Record page calls this ${server ? 'server' : 'computer'}.`,
      folder: 'Sessions are stored here, a folder for each.',
      voicesKept: 'never in the library of sessions',
      backup: 'Sessions from an AudioCool backup update the ones already here; desktop transcripts are kept.',
      summaries: (model) => [`${model} writes each session's summary here.`,
        'A session\'s summary has its topics, decisions and action items (the Summary tab of a session\'s page). It runs only while it is needed.'],
      summariesDelete: (model) => `Delete ${model}? No summary is written here until it is downloaded again.`,
      accounts: ['Everybody who has signed in has a space of their own: their meetings, voice library and agents.',
        'Nobody else sees it unless they share a meeting. An admin can open anybody\'s meeting from here, and its owner is shown on its page that they did. Here an admin can also stop a leaked agent token from getting in: the person makes a new token on their own Settings.'],
    };
  }

  let INFO = null;
  let refused = 0; // how many answers in a row have said, to a page signed in, that nobody is
  async function loadInfo() {
    let got;
    try {
      got = await api('/info');
    } catch (e) {
      // (Twice: once can be a token that ran out a moment before the proxy renewed it.)
      refused = e.status === 401 ? refused + 1 : 0;
      if (refused >= 2 && keeping.who) signedOutHere();
      throw e;
    }
    refused = 0;
    if (!keeping.know(got.signedIn)) return got;
    INFO = got;
    const badge = $('#jobs-badge');
    badge.hidden = !INFO.activeJobs;
    badge.textContent = INFO.activeJobs || '';
    // (Pair is only where the server pairs phones: index.html has it hidden until this says so.)
    $('#pair-nav').hidden = !pairingOn(INFO);
    // (Teams are only on a server people sign in to, and so is the menu of a person's account.)
    $('#teams-nav').hidden = !INFO.signedIn;
    drawAccount(INFO.signedIn);
    drawSignupCount(INFO.signedIn);
    return INFO;
  }
  // (Once at the start as well: signed in, what anybody else kept in this browser goes as soon
  // as the page opens, not only once a page asks who is signed in.)
  loadInfo().catch(() => { /* the pages ask again */ });
  poll(loadInfo, 4000);

  // ---------------------------------------------------------------------------------------
  // Router

  const view = $('#view');
  let page = null; // { name, key, cleanup, update, sections }
  const routes = {};

  function parseHash() {
    const h = location.hash.replace(/^#\/?/, '');
    const [path, query] = h.split('?');
    const parts = path.split('/').filter(Boolean).map(decodeURIComponent);
    // The page the app opens on is Record (record.js); the library is #/library.
    return { name: parts[0] || 'record', args: parts.slice(1), params: new URLSearchParams(query || '') };
  }

  async function route() {
    const r = parseHash();
    const key = `${r.name}/${r.args.join('/')}`;
    $$('.nav a').forEach((a) => a.classList.toggle('active', a.dataset.nav === r.name || ((r.name === 'session' || r.name === 'shared') && a.dataset.nav === 'library')));
    openAccount(false);
    // A page with addresses of its own under its name (``sections``: Settings, a section at each)
    // shows another of them itself, without being drawn again.
    if (page && page.update && (page.key === key || (page.sections && page.name === r.name))) { page.key = key; page.update(r); return; }
    if (page && page.cleanup) page.cleanup();
    closeMenus();
    if (r.name !== 'search' && document.activeElement !== searchInput) searchInput.value = '';
    const fn = routes[r.name] || routes.notfound;
    page = { name: r.name, key };
    const mine = page;
    view.innerHTML = '';
    window.scrollTo(0, 0);
    try {
      const res = await fn(view, r);
      if (page === mine && res) Object.assign(page, res); else if (res && res.cleanup) res.cleanup();
    } catch (e) {
      if (page === mine) view.innerHTML = out(html`<div class="card card-pad empty">${icon('alert')}<h2>Something went wrong</h2><p>${e.message}</p><a class="btn" href="#/library">Back to the library</a></div>`);
    }
  }
  window.addEventListener('hashchange', route);

  // Search box in the top bar
  const searchInput = $('#search-input');
  let searchTimer = null;
  $('#search-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const q = searchInput.value.trim();
    if (q) location.hash = `#/search?q=${encodeURIComponent(q)}`;
  });
  searchInput.addEventListener('input', () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      const q = searchInput.value.trim();
      if (q.length >= 2) {
        const target = `#/search?q=${encodeURIComponent(q)}`;
        if (location.hash !== target) {
          if (parseHash().name === 'search') history.replaceState(null, '', target); else history.pushState(null, '', target);
          route();
        }
      }
    }, 280);
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === '/' && !isTyping(e.target)) { e.preventDefault(); searchInput.focus(); searchInput.select(); }
  });
  const isTyping = (el) => el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));

  // ---------------------------------------------------------------------------------------
  // Teams and sharing: only on a server people sign in to
  //
  // A meeting is its owner's. They (or an admin) share it with people, and with the groups they
  // are in (Keycloak's groups: a team is one of them), each as a viewer or an editor. Somebody it
  // is shared with finds it under "Shared with you" in the Library and opens it at
  // #/shared/<space>/<id>, where every request of its page goes to the server's routes for a
  // shared meeting, /ui/api/shared/<space>/<id>/... The server decides what each may do; the
  // page shows each what they may (sessionRights). On the single-user app none of it is shown.

  /** What a person may do with a session, by their part in it (``access.role`` in its answer, on
   * a server people sign in to). Its owner may do everything. An editor changes what is in it
   * (its title, its lines' words, the names of its voices in this meeting, its action items;
   * finding its slides, summarizing it again), but neither deletes it nor changes its sharing,
   * nor has a voice of it remembered in anybody's voice library, nor does what would match its
   * voices against its owner's voice library: transcribing it again, telling its voices apart and
   * reading its screen (``rerun``), and saying who said a line and taking or turning down a name
   * suggested (``match``), which are its owner's alone. A viewer opens, reads, plays and exports it. An
   * admin opening somebody else's may delete it and change its sharing, and changes nothing in
   * it. Where the server says so (``mayEdit``, ``mayManage``: deleting and sharing) its word is
   * taken over the role's. A session whose answer has no ``access`` is the person's own (the
   * single-user app); sharing is only where people sign in (``signedIn``).
   *
   * A meeting in a team's library (``access.team``) is the team's: everybody on it (``member``)
   * changes what is in it as an editor does, and also transcribes it again, tells its voices
   * apart and reads its screen (``rerun``: these run in the team's library, against its own voice
   * library, nobody's), and its owners and the server's admins (``mayManage``) also delete it,
   * share it beyond the team and move it out (``move``). A person's own meeting is moved into one
   * of their teams by them (``move`` too). Nobody in a team's meeting says who said a line, takes
   * a suggestion or has a voice remembered (``match``, ``remember``: they go by a person's voice
   * library). Those who run its jobs again also cancel them (``cancel``). */
  function sessionRights(access, signedIn) {
    const role = !access ? 'owner' : typeof access.role === 'string' ? access.role : '';
    const owner = role === 'owner', team = !!(access && access.team && access.team.id);
    const edit = access && typeof access.mayEdit === 'boolean' ? access.mayEdit : owner || role === 'editor' || role === 'member';
    const manage = access && typeof access.mayManage === 'boolean' ? access.mayManage : owner || role === 'admin';
    const rerun = owner || (team && role === 'member' && edit);
    // (Where people sign in, the server says nobody which folder it keeps a session in.)
    return { role, owner, team, edit, rerun, match: owner, remember: owner, delete: manage, share: !!signedIn && manage, cancel: rerun, folder: owner && !signedIn, dropScreen: owner,
      move: !!signedIn && (owner || (team && manage)) };
  }

  /** Whether the page shows how much each person spoke: the Stats tab, each speaker's share of
   * the speaking and the bar of the shares on the Speakers tab, the marks in the transcript where
   * somebody came in while somebody else was speaking, and how long each tile of a meeting's
   * screen was marked as speaking. On the single-user app (``about.signedIn`` null) always; where
   * people sign in, to the server's admins alone, whoever's the meeting is, so that nobody else
   * makes a contest of them. The server sends nobody else the figures either (server.py,
   * sees_figures): this keeps the page from showing any that come all the same. */
  function showsFigures(about) {
    return !(about && about.signedIn) || about.signedIn.admin === true;
  }

  /** Whether the page has how long ``x`` was marked as speaking, to show: a tile read off a
   * meeting's screen, or somebody the screen shows speaking whom the recording didn't hear
   * (who.screens[].read.tiles, .missed). The server gives it only to those it shows the figures,
   * and the page shows it only to them (showsFigures); the others have the names alone. */
  const markedFor = (x) => showsFigures(INFO) && !!x && typeof x.markedMs === 'number';

  /** The tiles read off a meeting's screen, for its Details: each one's name, with how long it was
   * marked as speaking where the page has that (markedFor), and what the screen can't tell. */
  function screenTiles(read) {
    const never = read.tiles.filter((t) => markedFor(t) && !t.markedMs).length;
    return html`<p>${plural(read.tiles.length, 'tile')} read from the picture.</p>
      <ul>${read.tiles.map((t) => html`<li><strong>${t.name || "A tile whose name couldn't be read"}</strong>
        ${!markedFor(t) ? '' : t.markedMs ? `marked as speaking for ${fmtDuration(t.markedMs)}` : 'never marked as speaking'}${markedFor(t) && t.silentMs >= 10000 && t.silentMs >= t.markedMs / 2
          ? html`<span class="limit">; for ${fmtDuration(t.silentMs)} of that the recording has no speech, so their sound may not be in it (the microphone of whoever recorded?)</span>` : ''}</li>`)}</ul>
      <p class="limit">What the screen can't tell: the meeting app marks the loudest source, which isn't always the person speaking; one tile can be a room with several people under one name${never ? '; and somebody who never speaks is never marked' : ''}.</p>`;
  }

  /** What is said of somebody the screen shows speaking whom the recording didn't hear (``m``,
   * who.screens[].missed): for how long, where the page has that (markedFor). */
  const missedWords = (m) => (markedFor(m) ? `Marked as speaking for ${fmtDuration(m.markedMs)}; for ${fmtDuration(m.silentMs)} of that the recording has no speech.`
    : 'Marked as speaking on the screen, with no speech of theirs in the recording.');

  /** Whether a person (``rights``, sessionRights) may take back the name a voice has from the
   * page (``w``, the voice in the session's answer: ``source`` "you" for a name a person gave it,
   * ``via`` "share" for one given by somebody the meeting is shared with). Its owner may take
   * back any such name; an editor only one given through a share, which gives the voice the
   * name it had before again: the owner's stays theirs. */
  function mayTakeBack(w, rights) {
    if (!w || w.source !== 'you' || !rights || !rights.edit) return false;
    return !!rights.owner || w.via === 'share';
  }
  /** Who gave a voice the name it has, in words, for the person looking (``rights``): for a name
   * a person gave it, "named by you" to its owner, and to anybody else "named by its owner"; for
   * one given through a share, "named by somebody it is shared with"; else as NAME_SOURCES says. */
  function nameSourceWords(w, rights) {
    if (!w) return '';
    if (w.source === 'you' && w.via === 'share') return 'named by somebody it is shared with';
    if (w.source === 'you' && rights && !rights.owner) return 'named by its owner';
    return (NAME_SOURCES[w.source] || { words: '' }).words;
  }

  /** Where a session's routes are, under /ui/api: its own (/sessions/<id>), or those of a
   * session shared with the person or opened by an admin (/shared/<space>/<id>). */
  function sessionBase(sid, space) {
    return space ? `/shared/${encodeURIComponent(space)}/${encodeURIComponent(sid)}` : `/sessions/${encodeURIComponent(sid)}`;
  }

  /** Where a session's page is: the person's own at #/session/<id>, one shared with them
   * (``shared``: {space}, as the search marks its hits) at #/shared/<space>/<id>. */
  function sessionHash(sid, shared) {
    return shared && shared.space ? `#/shared/${encodeURIComponent(shared.space)}/${encodeURIComponent(sid)}` : `#/session/${encodeURIComponent(sid)}`;
  }
  /** Where an admin opens a meeting ``x`` from the list of a person's (Settings, the space
   * ``key``): one of their own (``me``, signedIn) as their own, anybody else's through the shared
   * routes, which shows its owner that they did. */
  function meetingHash(x, key, me) {
    const space = x.space || key;
    return sessionHash(x.id, me && me.key && space === me.key ? null : { space });
  }

  /** An address in a shared session's answer as the page asks for it: one of the session's own
   * (a photo, a slide, a speaker's picture), given as its owner's routes have it, goes to the
   * shared routes (``base``, sessionBase) instead. Anything else stays as it was given. */
  function underBase(url, sid, base) {
    const own = `/ui/api/sessions/${encodeURIComponent(sid)}/`;
    return typeof url === 'string' && url.startsWith(own) && base !== sessionBase(sid) ? `/ui/api${base}/${url.slice(own.length)}` : url;
  }

  /** A session's answer with the addresses in it under ``base`` (underBase): the photos, the
   * slides' pictures and the speakers' pictures. */
  function sharedAnswer(d, sid, base) {
    const fix = (url) => underBase(url, sid, base);
    if (d && d.photos && typeof d.photos === 'object') for (const k of Object.keys(d.photos)) d.photos[k] = fix(d.photos[k]);
    for (const set of Object.values((d && d.slides) || {})) {
      for (const x of set && Array.isArray(set.items) ? set.items : []) { if (x.url) x.url = fix(x.url); if (x.thumb) x.thumb = fix(x.thumb); }
    }
    for (const v of Object.values((d && d.who && d.who.voices) || {})) if (v && v.picture && v.picture.url) v.picture.url = fix(v.picture.url);
    return d;
  }

  /** A space's key and a session's id, as the server makes them (spaces.KEY and
   * sessionfmt.SESSION_ID): neither has a dot or a slash in it. A person's space is "u" and a
   * team's library "t", each followed by 32 hex digits. */
  const SPACE_KEY = /^[ut][0-9a-f]{32}$/;
  const SESSION_ID = /^[A-Za-z0-9_-]{1,64}$/;
  /** The meeting a #/shared/<space>/<id> address names, from its parts as parseHash decoded them:
   * {space, sid}, or null where it isn't one (more parts or fewer, ".", "..", a slash inside a
   * part), so that its page asks for nothing outside the shared routes. */
  function sharedRoute(args) {
    if (!Array.isArray(args) || args.length !== 2) return null;
    const [space, sid] = args;
    if ([space, sid].some((x) => typeof x !== 'string' || x === '.' || x === '..')) return null;
    return SPACE_KEY.test(space) && SESSION_ID.test(sid) ? { space, sid } : null;
  }

  /** A group's name from its path: the last part ("/audiocool-teams/research": "research"). */
  const groupName = (path) => String(path || '').split('/').filter(Boolean).pop() || String(path || '');
  /** A group as the page names it among ``groups`` (the person's, signedIn.groups): by ``name``
   * or the last part of its path, and where another of them has the same name, with the path of
   * the group it is under too ("ops (/departments)"), so that no two read the same. (The users
   * group, named EVERYONE, is no other's twin.) */
  function groupCalled(path, groups, name) {
    const own = name || groupName(path), same = own.toLowerCase();
    const twin = (Array.isArray(groups) ? groups : []).some((g) => g && typeof g.path === 'string' && g.path !== path && g.users !== true
      && (g.name || groupName(g.path)).toLowerCase() === same);
    return twin ? `${own} (/${String(path || '').split('/').filter(Boolean).slice(0, -1).join('/')})` : own;
  }
  /** The server's words as a sentence of the page's: a capital first, a stop last. */
  const sentence = (text) => { const t = String(text || '').trim(); return t && `${t[0].toUpperCase()}${t.slice(1)}${/[.!?]$/.test(t) ? '' : '.'}`; };
  /** What the people a session is shared with can do with it, in words. */
  const ROLE_WORDS = { viewer: 'can view', editor: 'can edit' };

  /** Everybody with a login on the server, as the page names the deployment's users group
   * (the one of ``signedIn.groups`` marked ``users``). */
  const EVERYONE = 'Everyone with a login here';
  /** A group as the page names it: the users group as EVERYONE (``groups``, the person's, say
   * which it is), any other as groupCalled does. */
  function groupWords(path, groups, name) {
    if ((Array.isArray(groups) ? groups : []).some((g) => g && g.users === true && g.path === path)) return EVERYONE;
    return groupCalled(path, groups, name);
  }
  /** The same, in the middle of a sentence ("shared with everyone with a login here"). */
  const groupInWords = (path, groups) => { const w = groupWords(path, groups); return w === EVERYONE ? 'everyone with a login here' : w; };

  /** Whom a share is with, as the page names them: a person by name, a group by its name, the
   * users group as EVERYONE (``groups``: the person's, signedIn.groups). */
  function shareName(x, groups) {
    if (!x) return '';
    if (x.kind === 'group') return groupWords(x.path, groups, x.name) || 'a group';
    return x.name || x.username || 'somebody';
  }

  /** What a session's page says of whose it is and what the person may do with it, where it
   * isn't their own: "Grace Hopper's · shared with you · you can view it", "… · shared with
   * research · you can edit it", or for an admin, that its owner is shown the opening. A team's
   * meeting is the team's: "research's · in the team's library · you can edit it" (and for its
   * owners, that they also move it, share it and delete it). '' for their own. ``groups``: the
   * person's (signedIn.groups), which say which is the users group. */
  function accessWords(access, groups) {
    if (!access || !access.role || access.role === 'owner') return '';
    const owner = access.owner || {}, team = access.team && access.team.id ? access.team : null;
    const name = team ? team.name || groupName(team.path) : owner.name || owner.username;
    const whose = name ? `${name}'s` : 'Somebody else\'s';
    if (access.role === 'admin') return `${whose} · opened as an admin: ${team ? 'everybody on the team' : 'its owner'} is shown that you did`;
    if (access.role === 'member') {
      return `${whose} · in the team's library · you can ${access.mayManage === true ? 'edit it, move it, share it and delete it' : access.mayEdit === false ? 'view it' : 'edit it'}`;
    }
    const via = typeof access.via === 'string' && access.via && access.via !== 'person' ? `shared with ${groupInWords(access.via, groups)}` : 'shared with you';
    return `${whose} · ${via} · you ${ROLE_WORDS[access.role] || 'can view'} it`;
  }

  /** The admin trail of a session, as its owner is shown it (``adminOpens``: [{subject,
   * username, name, at}], ``at`` an ISO time): who opened it as an admin and when, the latest
   * first, with the openings of one admin on one day as one line: {who, at, times}, ``at`` the
   * last of them. */
  function adminTrail(opens) {
    const list = (Array.isArray(opens) ? opens : []).map((x) => ({ who: (x && (x.name || x.username)) || 'An admin', by: (x && (x.subject || x.username)) || '', at: Date.parse(x && x.at) }))
      .filter((x) => Number.isFinite(x.at)).sort((a, b) => b.at - a.at);
    const lines = [], day = new Map();
    for (const x of list) {
      const key = `${x.by || x.who}\n${fmtDate(x.at)}`, line = day.get(key);
      if (line) line.times += 1;
      else { day.set(key, { who: x.who, at: x.at, times: 1 }); lines.push(day.get(key)); }
    }
    return lines;
  }
  /** A line of the trail in words: "Boss Example, Dec 18, 2026 · 3:12 PM", or for more than one
   * opening that day, "Boss Example, 3 times on Dec 18, 2026, the last at 3:12 PM". */
  const trailLine = (x) => (x.times > 1 ? `${x.who}, ${plural(x.times, 'time')} on ${fmtDate(x.at)}, the last at ${fmtClock(x.at)}` : `${x.who}, ${fmtDateTime(x.at)}`);
  /** The latest line of the trail, in words, and how many openings there were before it; '' for none. */
  function trailWords(opens) {
    const list = adminTrail(opens);
    if (!list.length) return '';
    const before = list.slice(1).reduce((n, x) => n + x.times, 0);
    return `Opened by an admin: ${trailLine(list[0])}${before ? ` (and ${plural(before, 'time')} before)` : ''}`;
  }

  /** The person's groups a meeting is shared with from the page (``signedIn.groups``): the
   * teams first, then their other groups, and the users group (everybody with a login) last;
   * never the admins group, whose admins open every meeting anyway (and its owner is shown). */
  function shareableGroups(groups) {
    const rank = (g) => (g.users === true ? 2 : g.team === true ? 0 : 1);
    return (Array.isArray(groups) ? groups : []).filter((g) => g && typeof g.path === 'string' && g.path && g.admins !== true)
      .map((g, i) => [g, i]).sort(([a, i], [b, j]) => rank(a) - rank(b) || i - j).map(([g]) => g);
  }
  /** The answers to "Who can see it?" as a recording is set up, and again when it ends: only
   * me, or one of the person's groups (shareableGroups), which can view it or edit it. Each is
   * [value, words, share]: the value '' for only me, else the role, a space and the path. */
  function shareChoices(groups) {
    const out = [['', 'Only me', null]];
    for (const g of shareableGroups(groups)) {
      const name = g.name || groupName(g.path), words = g.users === true ? EVERYONE : groupCalled(g.path, groups, name);
      for (const role of ['viewer', 'editor']) out.push([`${role} ${g.path}`, `${words} ${ROLE_WORDS[role]} it`, { kind: 'group', path: g.path, name, role }]);
    }
    return out;
  }
  /** The shares a choice stands for (shareChoices): none for only me, or one it doesn't offer. */
  function choiceShares(value, groups) {
    const hit = shareChoices(groups).find(([v]) => v === value);
    return hit && hit[2] ? [hit[2]] : [];
  }
  /** Which choice a session's shares stand for: '' (only me) where no group has it, the group's
   * where one has it, and null where that isn't one of the choices (two groups, say). Shares with
   * people aren't the question's. */
  function choiceOf(shares, groups) {
    const g = (Array.isArray(shares) ? shares : []).filter((x) => x && x.kind === 'group');
    if (!g.length) return '';
    const value = g.length === 1 ? `${g[0].role} ${g[0].path}` : null;
    return value !== null && shareChoices(groups).some(([v]) => v === value) ? value : null;
  }
  /** A session's shares with the answer given as its recording ended put in: the groups' shares
   * give way to the group chosen (to none for only me); its shares with people stay. */
  function withChoice(shares, value, groups) {
    return [...(Array.isArray(shares) ? shares : []).filter((x) => x && x.kind !== 'group'), ...choiceShares(value, groups)];
  }
  /** What a share is sent as: what says whom it is with, and what they may do. */
  const shareOut = (x) => (x.kind === 'group' ? { kind: 'group', path: x.path, name: x.name || groupName(x.path), role: x.role }
    : { kind: 'person', subject: x.subject || x.id, username: x.username || '', name: x.name || '', role: x.role });
  /** Whether two shares are with the same person (by their lasting id, else their username) or
   * the same group (by its path). */
  function sameShare(a, b) {
    if (!a || !b || (a.kind === 'group') !== (b.kind === 'group')) return false;
    if (a.kind === 'group') return !!a.path && a.path === b.path;
    const one = a.subject || a.id || '', other = b.subject || b.id || '';
    return one || other ? one === other : !!a.username && a.username === b.username;
  }
  /** Whom the meetings ticked in the Library are shared with (``meetings``: [{id, shares}]): each
   * person and group once, with the ids of the meetings shared with them, the groups first, then
   * by name (``groups``: the person's, signedIn.groups): [{share, ids}]. */
  function sharedAmong(meetings, groups) {
    const found = [];
    for (const m of Array.isArray(meetings) ? meetings : []) {
      for (const x of m && Array.isArray(m.shares) ? m.shares : []) {
        const hit = x && found.find((f) => sameShare(f.share, x));
        if (hit && !hit.ids.includes(m.id)) hit.ids.push(m.id);
        else if (x && !hit) found.push({ share: x, ids: [m.id] });
      }
    }
    const rank = (x) => (x.kind === 'group' ? 0 : 1);
    return found.sort((a, b) => rank(a.share) - rank(b.share) || shareName(a.share, groups).localeCompare(shareName(b.share, groups)));
  }

  /** The people a session is shared with by name (its ``shares``), in a few words: "Grace
   * Example", "Grace Example and Alan Example", "Grace Example and 2 others"; '' for nobody. They
   * keep it whatever is answered to "Who can see it?" (withChoice). */
  function peopleWords(shares) {
    const names = (Array.isArray(shares) ? shares : []).filter((x) => x && x.kind !== 'group').map((x) => shareName(x));
    return names.length > 2 ? `${names[0]} and ${plural(names.length - 1, 'other')}` : names.join(' and ');
  }
  /** The answer "only me" to "Who can see it?" as a recording ends, for a session whose ``shares``
   * are these: "Only me", or with the people it stays shared with ("Only me and Grace Example");
   * and as said once it is given ("only you can see it", "you and Grace Example can see it"). */
  function onlyMeWords(shares) {
    const people = peopleWords(shares);
    return people ? { choice: `Only me and ${people}`, said: `you and ${people} can see it` } : { choice: 'Only me', said: 'only you can see it' };
  }

  /** What Enter in a search for people adds: the one person in the list ``found`` (people and
   * groups) where it was found for exactly what the box says now (``foundFor``, ``typed``), and
   * nobody otherwise: not from the list of something typed before, never a group (a group is
   * chosen with a click), and nobody where it has more than one person. */
  function enterPicks(found, foundFor, typed) {
    const now = typeof typed === 'string' ? typed.trim() : '';
    if (!now || foundFor !== now) return null;
    const people = (Array.isArray(found) ? found : []).filter((x) => x && x.kind !== 'group');
    return people.length === 1 ? people[0] : null;
  }

  /** A team's people from its answer (``GET /ui/api/teams/{id}``), each once, as {id, username,
   * name, owner}: the owners may come as a list of their own or be marked among the members, and
   * either is read. The owners first, then by name. */
  function teamPeople(team) {
    const t = team || {}, owners = Array.isArray(t.owners) ? t.owners : [], members = Array.isArray(t.members) ? t.members : [];
    const isOwner = new Set(owners.map((p) => p && p.id).filter(Boolean));
    const seen = new Map();
    for (const p of [...owners, ...members]) {
      if (!p || !p.id) continue;
      const was = seen.get(p.id) || {};
      seen.set(p.id, { id: p.id, username: was.username || p.username || '', name: was.name || p.name || '', owner: !!(was.owner || isOwner.has(p.id) || p.owner === true) });
    }
    const named = (p) => (p.name || p.username).toLowerCase();
    return [...seen.values()].sort((a, b) => (b.owner - a.owner) || named(a).localeCompare(named(b)));
  }

  /** The groups a person is in, in a few words: "in research", "in research and design", "in
   * 3 teams" (or groups, where they aren't all teams), "in no team yet". */
  function groupsWords(groups) {
    const list = (Array.isArray(groups) ? groups : []).filter((g) => g && (g.name || g.path));
    if (!list.length) return 'in no team yet';
    if (list.length <= 2) return `in ${list.map((g) => groupCalled(g.path, list, g.name)).join(' and ')}`;
    return `in ${plural(list.length, list.every((g) => g.team) ? 'team' : 'group')}`;
  }

  /** The person's groups, as the server says them (``signedIn.groups``); none without sign-in. */
  const myGroups = (about) => (about && about.signedIn && Array.isArray(about.signedIn.groups) ? about.signedIn.groups : []);

  /** Where the logins of the users group are looked for (by a part of a name or username, or by a
   * whole address), to add to a team or to share with. (/ui/api/people is a person's voice library.) */
  const LOGINS = '/logins';
  /** The logins a search found, from the server's answer ({people: [...]}, or a list). */
  const loginsOf = (res) => (Array.isArray(res) ? res : res && Array.isArray(res.people) ? res.people : []).filter((p) => p && p.id);

  /** A session that was being recorded and has just ended, on the Record page: its id and what
   * was chosen for who can see it then (the value of shareChoices). Its page asks again (once). */
  let justRecorded = null;
  function recorded(sessionId, choice) { justRecorded = sessionId ? { sessionId, choice: choice || '' } : null; }

  // A team's library: on a server people sign in to with teams on, each team has a library of
  // its own beside each person's, its meetings the team's and nobody else's. Everybody on the
  // team opens them and changes what is in them; its owners and the server's admins also delete
  // them, share them beyond the team and move them out. A person moves their own meetings into
  // any team they are on, and records or uploads straight into one. A team's meeting opens at
  // #/shared/<team's key>/<id>, as a shared one does, and the server answers there with what the
  // person may do (``access.team``).

  /** The teams the person is on, with their libraries, as /ui/api/team-libraries last said:
   * {teams: [{id, name, path, space, owner, mayManage, sessions}], partial}; null until asked,
   * and no teams where they are off (404) or can't be had (``failed``, the server's words). */
  let teamLibraries = null;
  async function loadTeamLibraries() {
    // (Only a server people sign in to has teams: the single-user app isn't asked.)
    if (!INFO) { try { await loadInfo(); } catch (e) { /* as if nobody were signed in, this once */ } }
    if (!(INFO && INFO.signedIn)) return (teamLibraries = { teams: [], partial: false, failed: '' });
    try {
      const got = await api('/team-libraries');
      teamLibraries = { teams: (got && Array.isArray(got.teams) ? got.teams : []).filter((t) => t && t.id), partial: !!(got && got.partial), failed: '' };
    } catch (e) {
      if (e.status === 404 || !teamLibraries) teamLibraries = { teams: [], partial: e.status !== 404, failed: e.status === 404 ? '' : e.message };
    }
    return teamLibraries;
  }
  /** A team as the page names it. */
  const teamName = (t) => (t && (t.name || groupName(t.path))) || 'a team';
  /** Where a team's list is in the Library. */
  const teamHash = (t) => `#/library/team/${encodeURIComponent(t.id)}`;
  /** Where the sessions of a list may be moved (``from``: the team whose list it is, null for the
   * person's own; ``teams``: the person's, teamLibraries): their own into any of their teams, a
   * team's (by its owners and admins) into another of them or into the person's own Library.
   * [{to, words, said, hint}]: ``to`` as POST /ui/api/move takes it, ``words`` in the menu and
   * ``said`` in a sentence. */
  function moveTargets(teams, from) {
    const into = (Array.isArray(teams) ? teams : []).filter((t) => t && t.id && !(from && t.id === from.id)).map((t) => ({ to: { team: t.id }, words: teamName(t), said: teamName(t),
      hint: `${teamName(t)}'s library: everybody on the team can open it and change what is in it, and the team's owners can also move it, share it and delete it.` }));
    return from ? [...into, { to: { library: true }, words: 'My Library', said: 'your Library', hint: 'Your own Library: yours alone, but for whom it is shared with now.' }] : into;
  }

  // Which team a session of the person's own Library might go to: the server suggests the team of
  // theirs on which at least two of the other people named in it are (``teamSuggestion``: {team,
  // named, onTeam}, how many are named besides the person and how many of them are on the team;
  // suggest.py). Its page offers to move it there or not ("Not this one", which the server keeps),
  // its row in the Library says so, and the Library's select mode moves each ticked to its own.
  // Nothing moves unless the person moves it.

  /** A suggestion in words: "4 of the 5 people named are on research"; '' for none. */
  function suggestionWords(sg) {
    if (!sg || !sg.team || !(sg.onTeam > 0) || !(sg.named > 0)) return '';
    const name = teamName(sg.team);
    if (sg.onTeam >= sg.named) return sg.named === 2 ? `Both people named are on ${name}` : `All ${sg.named} people named are on ${name}`;
    return `${sg.onTeam} of the ${sg.named} people named are on ${name}`;
  }
  /** The hint on a session's row in the Library where a team is suggested for it: {words, title}, or null. */
  function suggestHint(s) {
    const said = suggestionWords(s && s.teamSuggestion);
    return said ? { words: `Suggested: ${teamName(s.teamSuggestion.team)}`, title: `${said}. Its page moves it there, or Select here.` } : null;
  }
  /** The sessions ticked (``list``) by the team suggested for each: {moves: [{team, sessions}],
   * none: [those with none]}, the teams in the order they first come. */
  function suggestedPlan(list) {
    const moves = new Map(), none = [];
    for (const s of Array.isArray(list) ? list : []) {
      const t = s && s.teamSuggestion && s.teamSuggestion.team;
      if (!t || !t.id) { none.push(s); continue; }
      if (!moves.has(t.id)) moves.set(t.id, { team: t, sessions: [] });
      moves.get(t.id).sessions.push(s);
    }
    return { moves: [...moves.values()], none };
  }
  /** Where the sessions of a suggestedPlan go, in a sentence: the team's name, or for more than
   * one team "the teams suggested for them (2 to research, 1 to design)". */
  function suggestedTo(plan) {
    const moves = plan && Array.isArray(plan.moves) ? plan.moves.filter((m) => m.sessions.length) : [];
    if (moves.length === 1) return teamName(moves[0].team);
    return `the teams suggested for them (${moves.map((m) => `${m.sessions.length} to ${teamName(m.team)}`).join(', ')})`;
  }
  /** Where a new recording or upload goes (``teams``: the person's, teamLibraries): their own
   * Library, or one of their teams', so that a team's meeting never sits in their own Library
   * first. [[value, words]], the value '' for their own and a team's id for one of theirs. */
  function whereChoices(teams) {
    return [['', 'My Library'], ...(Array.isArray(teams) ? teams : []).filter((t) => t && t.id).map((t) => [t.id, `${teamName(t)} (team library)`])];
  }
  /** "Shared by you": the person's own sessions (``sessions``, /ui/api/sessions's, each with its
   * ``shares``) by whom they are shared with, each session under each of them, with what they
   * can do: the teams first, then the person's other groups, everybody with a login, and the
   * people, each by name (``groups``: the person's, signedIn.groups). [{key, label, kind, rows:
   * [{s, role}]}], ``kind`` "group" or "person". */
  function sharedByYou(sessions, groups) {
    const parts = new Map(), mine = Array.isArray(groups) ? groups : [];
    for (const s of Array.isArray(sessions) ? sessions : []) {
      for (const x of s && Array.isArray(s.shares) ? s.shares : []) {
        const group = x && x.kind === 'group';
        const key = !x ? '' : group ? (x.path ? `group ${x.path}` : '') : x.subject || x.username ? `person ${x.subject || x.username}` : '';
        if (!key) continue;
        const g = group ? mine.find((y) => y && y.path === x.path) || {} : null;
        if (!parts.has(key)) parts.set(key, { key, label: shareName(x, mine), kind: group ? 'group' : 'person', rank: !group ? 3 : g.users === true ? 2 : g.team === true ? 0 : 1, rows: [] });
        parts.get(key).rows.push({ s, role: x.role === 'editor' ? 'editor' : 'viewer' });
      }
    }
    return [...parts.values()].sort((a, b) => a.rank - b.rank || a.label.localeCompare(b.label)).map(({ key, label, kind, rows }) => ({ key, label, kind, rows }));
  }

  // ---------------------------------------------------------------------------------------
  // The account menu: on a server people sign in to
  //
  // At the end of the top bar, on every page: the initials of who is signed in, on a button that
  // opens the menu of their account. It says who they are (their name and username, and whether
  // they are an admin) and which teams they are in, and has the way to the Teams page, Settings
  // and Sign out. It is drawn from what the server says of them (``signedIn`` of /info, asked
  // every few seconds), and goes with whatever else of theirs is on the page as it is left or as
  // they are found to be signed out (leavePage). The single-user app has none.

  /** A person's initials, for the button of their account: the first letters of the first and
   * the last word of their name ("Ada Lovelace": "AL", "Ada": "A"), or where it has none, of the
   * first and the last part of their username ("ada.lovelace": "AL"; an address by the part
   * before its @). A word that doesn't begin with a letter or a figure, "(she/her)" say, is
   * passed over. '' where there is neither. */
  function initials(name, username) {
    const firsts = (text, apart) => String(text || '').normalize('NFC').split(apart).map((w) => (w.match(/^[\p{L}\p{N}]/u) || [''])[0]).filter(Boolean);
    let got = firsts(name, /\s+/);
    if (!got.length) got = firsts(String(username || '').split('@')[0], /[\s._-]+/);
    // (A letter whose capital is two, as ß's is, stays as it is.)
    const capital = (c) => (c.toUpperCase().length === c.length ? c.toUpperCase() : c);
    return got.filter((c, i) => i === 0 || i === got.length - 1).map(capital).join('');
  }

  /** The menu of a person's account (``me``: ``signedIn`` of /info; ``about``: the rest of the
   * answer): who they are, the teams they are in, in a few words, as the way to the Teams page,
   * Settings, and Sign out, which goes where the server says (signOutUrl). */
  function accountMenu(me, about) {
    return html`<div class="account-who" id="account-who">
        <span class="account-face" aria-hidden="true">${initials(me.name, me.username) || icon('user')}</span>
        <span class="account-names"><strong>${me.name || me.username || 'You'}</strong>${me.name && me.username || me.admin ? html` <span class="desc">${me.name ? me.username || '' : ''}${me.admin ? html` <span class="badge accent">Admin</span>` : ''}</span>` : ''}</span></div>
      <div role="menu" id="account-menu" aria-labelledby="account-who">
        <a role="menuitem" href="#/teams" id="account-teams">${icon('team')}<span>Teams <span class="desc">You are ${groupsWords(myGroups({ signedIn: me }).filter((g) => g.team))}</span></span></a>
        <a role="menuitem" href="#/settings" id="account-settings">${icon('sliders')}<span>Settings</span></a>
        <div class="hr" role="separator"></div>
        <button role="menuitem" type="button" id="sign-out" data-href="${signOutUrl(me, about)}">${icon('signout')}<span>Sign out</span></button>
      </div>`;
  }

  /** How many people the count beside the menu of an admin's account shows (``me``: ``signedIn``
   * of /info): those who signed up themselves and wait for an admin to let them in, where the
   * server takes sign-ups (Settings › People lists them). 0, and no count, for anybody who isn't
   * an admin, where nobody waits, and while the server hasn't the number yet (null). */
  function signupCount(me) {
    return me && me.admin && Number.isInteger(me.signUps) && me.signUps > 0 ? me.signUps : 0;
  }
  /** The count's words, for its label and its title: "1 person waits to be let in". */
  function signupCountWords(n) {
    return `${n} ${n === 1 ? 'person waits' : 'people wait'} to be let in`;
  }

  const accountBox = $('#account-box'), accountBtn = $('#account-btn'), accountPop = $('#account-pop');
  const signupBadge = $('#signup-count');
  /** Draws the count beside the account's button (signupCount), a way to Settings › People, or
   * hides it. It is apart from the menu, which isn't drawn again for it. */
  function drawSignupCount(me) {
    const n = signupCount(me);
    signupBadge.hidden = !n;
    signupBadge.textContent = n > 99 ? '99+' : n ? String(n) : '';
    if (n) {
      signupBadge.setAttribute('aria-label', `${signupCountWords(n)}: Settings, People`);
      signupBadge.title = signupCountWords(n);
    }
  }
  /** What the account's menu was last drawn from. It is drawn again only when that changes: the
   * server is asked every few seconds, and the keyboard's place in the menu would go each time. */
  let accountDrawn = '';
  /** Draws the button and the menu of the account of ``me`` (``signedIn`` of /info), or takes
   * them away (null: nobody is signed in, or the person has been signed out). */
  function drawAccount(me) {
    const from = me ? JSON.stringify([me.name, me.username, me.admin, signOutUrl(me, INFO), myGroups({ signedIn: me }).filter((g) => g.team)]) : '';
    if (from === accountDrawn) return;
    accountDrawn = from;
    const open = !!me && !accountPop.hidden;
    // (The item the keyboard is on, if it is in the menu: it is there again once drawn, or the
    // button is, should the menu go.)
    const had = accountPop.contains(document.activeElement) ? document.activeElement.id || 'account-btn' : '';
    openAccount(false);
    accountBox.hidden = !me;
    if (!me) {
      accountBtn.textContent = '';
      accountBtn.removeAttribute('aria-label');
      accountBtn.removeAttribute('title');
      accountPop.innerHTML = '';
      return;
    }
    const who = `${me.name || me.username || 'You'}${me.name && me.username ? ` (${me.username})` : ''}`;
    accountBtn.innerHTML = out(initials(me.name, me.username) || icon('user'));
    accountBtn.setAttribute('aria-label', `Your account: ${who}`);
    accountBtn.title = `Your account: ${who}`;
    accountPop.innerHTML = out(accountMenu(me, INFO));
    if (open) openAccount(true);
    if (had) (document.getElementById(had) || accountBtn).focus();
  }
  /** The items of the account's menu, in order. */
  const accountItems = () => $$('[role="menuitem"]', accountPop);
  /** Opens the account's menu, or closes it. Opened from the keyboard, its first item has the
   * keyboard (``focus`` 'first'), or its last ('last'). */
  function openAccount(open, focus = null) {
    if (open && accountBox.hidden) return;
    accountPop.hidden = !open;
    accountBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    const items = open && focus ? accountItems() : [];
    if (items.length) items[focus === 'last' ? items.length - 1 : 0].focus();
  }
  // (A click with no detail is one the keyboard made, with Enter or Space.)
  accountBtn.addEventListener('click', (e) => { const open = accountPop.hidden; openAccount(open, open && e.detail === 0 ? 'first' : null); });
  accountBtn.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    e.preventDefault();
    e.stopPropagation();
    openAccount(true, e.key === 'ArrowUp' ? 'last' : 'first');
  });
  // In the menu the arrows, Home and End go from item to item, and Space opens a link as Enter
  // does; none of them is left for the page under it (which would scroll a transcript, say).
  accountPop.addEventListener('keydown', (e) => {
    const items = accountItems(), at = items.indexOf(document.activeElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: items.length - 1 }[e.key];
    if (to !== undefined && items.length) {
      e.preventDefault();
      e.stopPropagation();
      items[(to + items.length) % items.length].focus();
    } else if (e.key === ' ' && at >= 0 && items[at].tagName === 'A') {
      e.preventDefault();
      e.stopPropagation();
      items[at].click();
    }
  });
  accountPop.addEventListener('click', (e) => {
    const item = e.target.closest('[role="menuitem"]');
    if (!item) return;
    openAccount(false);
    if (item.id === 'sign-out') signOut(item.dataset.href);
  });
  // Escape closes it (the keyboard goes back to its button), and so does a click anywhere else,
  // or the keyboard going on past it.
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || accountPop.hidden) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    const inside = accountBox.contains(document.activeElement);
    openAccount(false);
    if (inside) accountBtn.focus();
  }, true);
  document.addEventListener('click', (e) => { if (!accountPop.hidden && !accountBox.contains(e.target)) openAccount(false); });
  signupBadge.addEventListener('click', () => openAccount(false));
  accountBox.addEventListener('focusout', (e) => { if (!accountPop.hidden && e.relatedTarget && !accountBox.contains(e.relatedTarget)) openAccount(false); });

  // ---------------------------------------------------------------------------------------
  // Library

  /** What a session is doing or lacks, where there is something to say: a session that is simply
   * transcribed says nothing, so that the ones that want attention stand out. */
  function statusBadge(s) {
    // A recording is streaming into it right now (the Record page, or another recorder).
    if (s.streams && s.streams.length) return html`<span class="badge rec run"><span class="dot"></span>Recording</span>`;
    const running = s.activeJobs.find((j) => j.status === 'running');
    if (running) {
      const done = Math.round(running.progress * 100);
      return html`<span class="badge accent run" title="${running.phase || ''}"><span class="dot"></span>${jobDoes(running, 'Transcribing')} ${done}%</span><div class="progress ${done === 0 ? 'indet' : ''}"><div style="width:${done}%"></div></div>`;
    }
    if (s.activeJobs.length) return html`<span class="badge accent run"><span class="dot"></span>Queued</span>`;
    const recs = s.recordings;
    if (!recs.length) return html`<span class="muted">Notes only</span>`;
    const desktop = recs.filter((r) => r.transcriptSource === 'desktop' || r.transcriptSource === 'phone-edited');
    if (desktop.length === recs.length) {
      const asks = s.people ? s.people.toConfirm : 0;
      const models = [...new Set(recs.filter((r) => r.transcriptSource === 'desktop').map((r) => r.modelName))];
      return asks ? html`<span class="badge warn" title="Names a machine suggests, for you to confirm">${plural(asks, 'name')} to confirm</span>` : html`<span class="done" title="Transcribed${models.length ? ` with ${models.join(', ')}` : ''}"></span>`;
    }
    if (s.lastError && !desktop.length) return html`<span class="badge err" title="${s.lastError}">${icon('alert')}Failed</span>`;
    if (!recs.some((r) => r.hasAudio)) return html`<span class="badge warn">Waiting for audio</span>`;
    if (desktop.length) return html`<span class="muted">${desktop.length} of ${recs.length} transcribed</span>`;
    if (recs.some((r) => r.transcriptSource === 'live')) return html`<span class="muted">Live text only</span>`;
    if (recs.some((r) => r.transcriptSource === 'phone')) return html`<span class="muted">Phone transcript</span>`;
    return html`<span class="muted">Not transcribed</span>`;
  }

  const dayOf = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const daysAgo = (ms) => Math.round((dayOf(new Date()) - dayOf(new Date(ms))) / 86400000);

  function groupLabel(ms) {
    const diff = daysAgo(ms);
    if (diff === 0) return 'Today';
    if (diff === 1) return 'Yesterday';
    if (diff < 7) return 'This week';
    return new Date(ms).toLocaleDateString(undefined, { month: 'long', year: 'numeric' });
  }

  /** When a session was made, as its row says it under the label of its group: the time for
   * today's and yesterday's, the day for this week's, the date for the rest. */
  function whenLabel(ms) {
    const d = new Date(ms), diff = daysAgo(ms);
    if (diff < 2) return fmtClock(ms);
    if (diff < 7) return `${d.toLocaleDateString(undefined, { weekday: 'short' })} ${d.getDate()}`;
    return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
  }

  /** Who was in a session: the names in use, and how many more were told apart. */
  function peopleLine(s) {
    const people = s.people;
    if (!people || !people.count) return '';
    const names = people.names.slice(0, 3), more = people.count - names.length;
    if (!names.length) return `${plural(people.count, 'speaker')}, not named yet`;
    return names.join(', ') + (more > 0 ? ` and ${more} more` : '');
  }

  /** A session as a row of a list: when, what and who, how long, and its state. ``opts``: where it
   * opens (``href``: its own page unless given), a line under who was in it (``also``: who added
   * it to a team's library, say), and in the Library's select mode (``pick``: true or false,
   * whether it is ticked) a row that ticks it instead of opening it. */
  function sessionCard(s, when = whenLabel(s.createdAt), opts = {}) {
    const recs = s.recordings.length;
    const who = [peopleLine(s), opts.also].filter(Boolean).join(' · ');
    // (A team suggested for it, by the people named in it: suggestHint.)
    const hint = suggestHint(s);
    const facts = [recs ? fmtDuration(s.durationMs) : null, s.noteCount ? plural(s.noteCount, 'note') : null, recs > 1 ? `${recs} recordings` : null].filter(Boolean).join(' · ');
    const body = html`<span class="session-when">${when}</span>
      <span class="session-main">${s.thumbnail ? html`<img class="session-thumb" src="${s.thumbnail}" alt="" loading="lazy">` : ''}
        <div><div class="session-title">${s.title || 'Untitled'}</div>${who || hint ? html`<div class="session-people">${who}${hint ? html`<span class="session-suggest" title="${hint.title}">${who ? ' · ' : ''}${icon('team')}${hint.words}</span>` : ''}</div>` : ''}</div></span>
      <span class="session-facts">${facts}</span>
      <span class="session-status">${statusBadge(s)}</span>`;
    if (typeof opts.pick === 'boolean') {
      return html`<label class="session-card pick ${opts.pick ? 'picked' : ''}" title="${fmtDateTime(s.createdAt)}">
        <input type="checkbox" class="pick-box" data-pick="${s.id}" ${opts.pick ? 'checked' : ''} aria-label="Select ${s.title || 'Untitled'}">${body}</label>`;
    }
    return html`<a class="session-card" href="${opts.href || `#/session/${encodeURIComponent(s.id)}`}" title="${fmtDateTime(s.createdAt)}">${body}</a>`;
  }

  /** Draws ``box`` again (``draw``) with the keyboard where it was: on the tick of the same session. */
  function keepFocus(box, draw) {
    const was = document.activeElement && box.contains(document.activeElement) && document.activeElement.dataset ? document.activeElement.dataset.pick : null;
    draw();
    if (was != null) box.querySelector(`[data-pick="${CSS.escape(was)}"]`)?.focus({ preventScroll: true });
  }

  /** Signed in, the Library has the person's own sessions, a list for each team they are on (its
   * library, as teamLibraries last said: ``which`` is then the team's id), those shared with them
   * (``shared``: how many, where that is known) and those of their own they share with others. */
  const libraryTabs = (which, shared) => html`<nav class="rec-tabs lib-tabs" aria-label="Whose sessions">
    <a class="rec-tab ${which === 'mine' ? 'active' : ''}" href="#/library" ${which === 'mine' ? raw('aria-current="page"') : ''}>Yours</a>
    ${(teamLibraries ? teamLibraries.teams : []).map((t) => html`<a class="rec-tab team-tab ${which === t.id ? 'active' : ''}" href="${teamHash(t)}" data-team-tab="${t.id}" title="${teamName(t)}'s library: the team's sessions" ${which === t.id ? raw('aria-current="page"') : ''}>${icon('team')}${teamName(t)}</a>`)}
    <a class="rec-tab ${which === 'shared' ? 'active' : ''}" href="#/library/shared" ${which === 'shared' ? raw('aria-current="page"') : ''}>Shared with you<span id="shared-count">${shared ? ` · ${shared}` : ''}</span></a>
    <a class="rec-tab ${which === 'by-you' ? 'active' : ''}" href="#/library/by-you" ${which === 'by-you' ? raw('aria-current="page"') : ''}>Shared by you</a></nav>`;
  /** The tabs drawn again as the teams become known (once asked, not waited for). */
  function libraryTabsAgain(el, which) {
    const nav = $('.lib-tabs', el);
    if (!nav) return;
    const count = $('#shared-count', el) ? $('#shared-count', el).textContent : '';
    nav.outerHTML = out(libraryTabs(which, 0));
    if ($('#shared-count', el)) $('#shared-count', el).textContent = count;
  }
  /** A moment the server gives in ms or as an ISO time, in ms (0 where it gives neither). */
  const whenMs = (v) => (typeof v === 'number' ? v : Date.parse(v) || 0);

  /** How "Shared with you" can be grouped: by day, as the person's own are; by the person who
   * shared each meeting; or by the way it came to them, a team (or another group) or by name. */
  const SHARED_BY = { date: 'By date', person: 'By person', team: 'By team' };
  /** Who shared a meeting with the person (``s``, one of /ui/api/shared's: ``sharedBy``, else its
   * owner), as "Shared with you" groups and filters them: {key, words}, by their username. */
  function sharerOf(s) {
    const by = s && s.sharedBy && (s.sharedBy.username || s.sharedBy.name) ? s.sharedBy : null;
    const o = by || (s && s.owner) || {};
    return { key: `person ${o.username || o.name || ''}`, words: o.name || o.username || 'Somebody else' };
  }
  /** The way a meeting came to the person: through a group (``via``, its path), or shared with
   * them by name: {key, words, rank}, the rank putting those by name first, then the teams, their
   * other groups, and everybody with a login last (``groups``: the person's, signedIn.groups). */
  function cameThrough(s, groups) {
    const via = s && typeof s.via === 'string' && s.via && s.via !== 'person' ? s.via : '';
    if (!via) return { key: 'via person', words: 'With you directly', rank: 0 };
    const g = (Array.isArray(groups) ? groups : []).find((x) => x && x.path === via) || {};
    return { key: `via ${via}`, words: groupWords(via, groups), rank: g.users === true ? 3 : g.team === true ? 1 : 2 };
  }
  /** The choices of whose meetings "Shared with you" shows (``list``, its meetings): all of them,
   * each person whose some of them are, and each way they came, with how many each:
   * {people: [[value, words]], ways: [[value, words]]}, a value '' for all of them. */
  function sharedFilters(list, groups) {
    const people = new Map(), ways = new Map();
    for (const s of Array.isArray(list) ? list : []) {
      const o = sharerOf(s), w = cameThrough(s, groups);
      people.set(o.key, { ...o, n: (people.has(o.key) ? people.get(o.key).n : 0) + 1 });
      ways.set(w.key, { ...w, n: (ways.has(w.key) ? ways.get(w.key).n : 0) + 1 });
    }
    const named = (x) => [x.key, `${x.words} (${x.n})`];
    return { people: [...people.values()].sort((a, b) => a.words.localeCompare(b.words)).map(named),
      ways: [...ways.values()].sort((a, b) => a.rank - b.rank || a.words.localeCompare(b.words)).map(named) };
  }
  /** Whether a meeting is among those a choice of sharedFilters shows. */
  function sharedShown(s, only, groups) {
    return !only || sharerOf(s).key === only || cameThrough(s, groups).key === only;
  }
  /** "Shared with you" in groups (``by``, one of SHARED_BY; ``list`` newest first, and each
   * group's meetings in that order): [{key, label, rows}]. By day, the label is the day's
   * (``dayLabel`` of the meeting's start); by person, the name of each who shared them, in the
   * order of their names; by team, the way they came, in cameThrough's order. */
  function sharedGroups(list, by, groups, dayLabel) {
    const parts = new Map();
    for (const s of Array.isArray(list) ? list : []) {
      const g = by === 'person' ? sharerOf(s) : by === 'team' ? cameThrough(s, groups) : { key: dayLabel(whenMs(s.startedAt)), rank: 0 };
      if (!parts.has(g.key)) parts.set(g.key, { key: g.key, label: g.words || g.key, rank: g.rank || 0, rows: [] });
      parts.get(g.key).rows.push(s);
    }
    const all = [...parts.values()];
    if (by === 'person' || by === 'team') all.sort((a, b) => a.rank - b.rank || a.label.localeCompare(b.label));
    return all.map(({ key, label, rows }) => ({ key, label, rows }));
  }

  // -- the Library's select mode -----------------------------------------------------------
  //
  // Signed in, the sessions of the person's own list, and of a team's list for the team's owners
  // and the server's admins, can be ticked (or all those the list shows at once). The bar over
  // the list then offers what the person may do to them: share them with a person or a group, as
  // viewers or editors, each one's other shares staying as they are; stop sharing them with one
  // of those they are shared with; and move them, the person's own into one of their teams (or
  // each into the team suggested for it), a team's into another team or into the person's own
  // Library. The server does each session on
  // its own (POST /ui/api/sharing and /ui/api/move), so that one refused leaves the others done,
  // and the bar says what was done and, for each it refused, why, in its words.

  /** What one of the bar's actions came to, in words: what was done to how many (``done``), and
   * why each the server refused was refused (``refused``: [{title, why}]). ``what``: {act: 'share',
   * whom, role}, {act: 'unshare', whom} or {act: 'move', to}, ``whom`` and ``to`` in words.
   * {said, refused: [line]}, ``said`` '' where nothing was done. */
  function bulkSaid(what, done, refused) {
    const n = plural(done, 'session');
    const said = !done ? '' : what.act === 'share' ? `${what.whom} ${ROLE_WORDS[what.role] || 'can view'} ${n} now`
      : what.act === 'unshare' ? `${n} ${done === 1 ? 'isn’t' : 'aren’t'} shared with ${what.whom} any more` : `${n} moved to ${what.to}`;
    return { said, refused: (Array.isArray(refused) ? refused : []).map((x) => `“${(x && x.title) || 'Untitled'}”: ${sentence(x && x.why) || 'Refused.'}`) };
  }

  /** What the server's answer to one of the bar's requests (``got``: {results: [{space, id, ok,
   * changed, error}]}) says of each session asked for (``list``, named in the request as
   * ``refs``, {space, id}): {done, ok, refused}, ``ok`` the ids of those it took, ``done`` those
   * of them that count as done (for Stop sharing, only those that were shared with them), and
   * ``refused`` [{title, why}] for each of the rest, in the server's words. */
  function bulkOutcome(list, refs, got, act) {
    const results = got && Array.isArray(got.results) ? got.results : [], done = [], ok = [], refused = [];
    (Array.isArray(list) ? list : []).forEach((s, i) => {
      const ref = (refs && refs[i]) || {};
      const x = results.find((y) => y && y.id === s.id && (!ref.space || !y.space || y.space === ref.space));
      if (x && x.ok === true) { ok.push(s.id); if (act !== 'unshare' || x.changed !== false) done.push(s.id); }
      else refused.push({ title: s.title, why: (x && x.error) || 'the server said nothing of it' });
    });
    return { done, ok, refused };
  }

  /** The select mode of one of the Library's lists, drawn into its ``#pick-bar``. ``how``:
   * ``all()`` and ``shown()``, the sessions of the list (each with its ``shares``) and those its
   * filter shows now; ``ref(s)``, a session as the server's bulk routes name it ({space, id});
   * ``share``, whether the person may share them; ``targets()``, where they may be moved
   * (moveTargets; none: no Move); ``notWith``, a group the search for whom to share with leaves
   * out (a team's own, for a team's sessions); ``changed()``, which draws the list again (ticks
   * and all); ``reload()``, which asks for the list again once something is done. */
  function libraryPicker(el, how) {
    // (``how.suggested``: the person's own list, whose sessions may each have a team suggested.)
    const picked = new Set();
    let on = false, busy = false, said = null, found = [], among = [], searching = 0, searchTimer = 0;
    const groups = () => myGroups(INFO);
    const ticked = () => how.all().filter((s) => picked.has(s.id));
    const bar = () => $('#pick-bar', el);
    const roleSelect = html`<select class="select sm-select" id="bulk-role" aria-label="What they can do">${Object.entries(ROLE_WORDS).map(([v, w]) => html`<option value="${v}">${w[0].toUpperCase()}${w.slice(1)}</option>`)}</select>`;

    /** The bar: how many are ticked, all of those shown at once, the actions, and what the last one did. */
    function draw() {
      const box = bar();
      if (!box) return;
      box.hidden = !on;
      if (!on) { box.innerHTML = ''; return; }
      const targets = how.targets();
      box.innerHTML = out(html`<div class="card pick-bar" role="region" aria-label="The sessions selected">
        <label class="toggle"><input type="checkbox" id="pick-all"><span id="pick-all-words"></span></label>
        <strong class="pick-count" id="pick-count"></strong>
        <span class="pick-acts">
        ${how.share ? html`<span class="menu"><button class="btn sm" type="button" data-menu id="bulk-share">${icon('share')}Share with…</button>
            <div class="menu-pop share-pop left" id="bulk-share-pop" role="dialog" aria-label="Share the sessions selected" hidden></div></span>
          <span class="menu"><button class="btn sm" type="button" data-menu id="bulk-unshare">${icon('lock')}Stop sharing with…</button>
            <div class="menu-pop share-pop left" id="bulk-unshare-pop" role="dialog" aria-label="Stop sharing the sessions selected" hidden></div></span>` : ''}
        ${targets.length ? html`<span class="menu"><button class="btn sm" type="button" data-menu id="bulk-move">${icon('folder')}Move to…</button>
            <div class="menu-pop left" id="bulk-move-pop" role="dialog" aria-label="Move the sessions selected" hidden></div></span>` : ''}
        ${how.suggested ? html`<button class="btn sm" type="button" id="bulk-suggested" title="Each session ticked that has a team suggested for it, by the people named in it, into that team's library">${icon('team')}Move to suggested teams</button>` : ''}
        </span><span class="grow"></span>
        <button class="btn sm ghost" type="button" id="pick-done">Done</button></div>
        <div class="pick-said" id="pick-said" role="status"></div>`);
      sync();
      drawSaid();
    }
    /** What the bar says of what is ticked, kept up as ticks change (the menus stay as they are). */
    function sync() {
      const box = bar();
      if (!box || !on) return;
      const shown = how.shown(), n = ticked().length, all = shown.length > 0 && shown.every((s) => picked.has(s.id));
      const every = $('#pick-all', box);
      every.checked = all;
      every.indeterminate = !all && shown.some((s) => picked.has(s.id));
      every.disabled = !shown.length;
      $('#pick-all-words', box).textContent = `All ${shown.length}`;
      $('#pick-count', box).textContent = n ? `${n} selected` : 'Tick sessions, or all of them';
      $$('#bulk-share, #bulk-unshare, #bulk-move', box).forEach((b) => { b.disabled = !n || busy; });
      const suggested = $('#bulk-suggested', box);
      if (suggested) suggested.disabled = busy || !suggestedPlan(ticked()).moves.length;
    }
    function drawSaid() {
      const box = $('#pick-said', el);
      if (!box) return;
      box.innerHTML = out(!said ? '' : said.busy ? html`<div class="result">${said.busy}</div>`
        : html`${said.said ? html`<div class="result ok"><strong>${said.said}</strong></div>` : ''}
          ${said.refused.length ? html`<div class="result err" id="pick-refused"><strong>${said.said ? `Not done for ${plural(said.refused.length, 'session')}` : 'Nothing was done'}</strong>
            <ul class="small">${said.refused.map((line) => html`<li>${line}</li>`)}</ul></div>` : ''}`);
    }

    /** Sends ``ask`` (POST ``path``, with the sessions ticked as ``meetings``) and says what came
     * of it (bulkOutcome); those moved are no longer ticked. */
    async function run(what, path, ask) {
      const list = ticked();
      if (!list.length || busy) return;
      busy = true;
      closeMenus();
      said = { busy: `${what.act === 'move' ? 'Moving' : what.act === 'share' ? 'Sharing' : 'Changing'} ${plural(list.length, 'session')}…` };
      sync();
      drawSaid();
      const refs = list.map(how.ref);
      let outcome;
      try {
        outcome = bulkOutcome(list, refs, await api(path, { method: 'POST', json: { ...ask, meetings: refs } }), what.act);
      } catch (e) { outcome = { done: [], ok: [], refused: list.map((s) => ({ title: s.title, why: e.message })) }; }
      if (what.act === 'move') outcome.ok.forEach((id) => picked.delete(id));
      busy = false;
      said = bulkSaid(what, outcome.done.length, outcome.refused);
      if (said.said) toast(said.said);
      drawSaid();
      sync();
      await how.reload();
    }
    async function shareWith(x) {
      if (!x) return;
      const role = ($('#bulk-role', el) || { value: 'viewer' }).value, whom = shareName(x, groups()), n = ticked().length;
      if (!confirm(`Share ${plural(n, 'session')} with ${whom}? ${role === 'editor' ? 'They can open them and change what is in them.' : 'They can open, play and export them.'} The other people and groups each is shared with keep it as they have it.`)) return;
      await run({ act: 'share', whom, role }, '/sharing', { add: shareOut({ ...x, role }) });
    }
    async function stopSharing(x) {
      if (!x) return;
      const whom = x.kind === 'group' ? groupInWords(x.path, groups()) : shareName(x, groups());
      if (!confirm(`Stop sharing the ${plural(ticked().length, 'session')} selected with ${whom}? Everybody else each is shared with keeps it.`)) return;
      const remove = x.kind === 'group' ? { kind: 'group', path: x.path } : { kind: 'person', subject: x.subject || x.id };
      await run({ act: 'unshare', whom }, '/sharing', { remove });
    }
    async function move(t) {
      const n = ticked().length;
      if (!t || !confirm(`Move ${plural(n, 'session')} to ${t.said}? ${t.hint}`)) return;
      await run({ act: 'move', to: t.said }, '/move', { to: t.to });
    }
    /** Moves each session ticked into the team suggested for it (POST /ui/api/move, once for each
     * team), and says what came of it; one with no team suggested stays where it is, and the bar
     * says so. */
    async function moveSuggested() {
      const plan = suggestedPlan(ticked()), n = plan.moves.reduce((a, m) => a + m.sessions.length, 0);
      if (!n || busy || !confirm(`Move ${plural(n, 'session')} to ${suggestedTo(plan)}? Each is then the team's and no longer yours: everybody on the team can open it and change what is in it.`)) return;
      busy = true;
      closeMenus();
      said = { busy: `Moving ${plural(n, 'session')}…` };
      sync();
      drawSaid();
      const refused = plan.none.map((s) => ({ title: s.title, why: 'no team is suggested for it' })), moved = new Set();
      for (const m of plan.moves) {
        const refs = m.sessions.map(how.ref);
        let outcome;
        try {
          outcome = bulkOutcome(m.sessions, refs, await api('/move', { method: 'POST', json: { meetings: refs, to: { team: m.team.id } } }), 'move');
        } catch (e) { outcome = { done: [], ok: [], refused: m.sessions.map((s) => ({ title: s.title, why: e.message })) }; }
        outcome.ok.forEach((id) => { picked.delete(id); moved.add(id); });
        refused.push(...outcome.refused);
      }
      busy = false;
      const to = suggestedTo({ moves: plan.moves.map((m) => ({ team: m.team, sessions: m.sessions.filter((s) => moved.has(s.id)) })) });
      said = bulkSaid({ act: 'move', to }, moved.size, refused);
      if (said.said) toast(said.said);
      drawSaid();
      sync();
      await how.reload();
    }

    /** Share with…: a search for a person or a group, and what they may do. */
    function openShare() {
      const pop = $('#bulk-share-pop', el);
      found = [];
      pop.innerHTML = out(html`<div class="share-body">
        <h3>Share ${plural(ticked().length, 'session')} with</h3>
        <div class="share-add"><input class="input" id="bulk-find" type="search" placeholder="A name, a username, a team…" aria-label="A person or a group to share them with" autocomplete="off" spellcheck="false">
          ${roleSelect}</div>
        <div class="share-found" id="bulk-found"></div>
        <p class="small muted">Each one's other people and groups keep it as they have it; where one is shared with whom you pick already, they get what is chosen here.</p></div>`);
      setTimeout(() => $('#bulk-find', pop)?.focus({ preventScroll: true }), 0);
    }
    async function lookFor(q) {
      const mine = ++searching, words = q.trim().toLowerCase(), box = $('#bulk-found', el);
      const me = (INFO && INFO.signedIn) || {};
      const inGroups = !words ? [] : shareableGroups(groups()).filter((g) => g.path !== how.notWith && `${g.users === true ? EVERYONE : ''} ${g.name || ''} ${g.path}`.toLowerCase().includes(words))
        .map((g) => ({ kind: 'group', path: g.path, name: g.name || groupName(g.path) }));
      let people = [];
      if (words.length >= 2) { try { people = loginsOf(await api(`${LOGINS}?q=${encodeURIComponent(q.trim())}`)); } catch (e) { people = []; } }
      if (mine !== searching || !box) return;
      found = [...inGroups, ...people.filter((p) => !(me.username && p.username === me.username)).map((p) => ({ kind: 'person', id: p.id, subject: p.id, username: p.username, name: p.name }))].slice(0, 12);
      box.innerHTML = out(found.length ? found.map((x, i) => html`<button type="button" data-bulk-add="${i}"><span class="share-who">${icon(x.kind === 'group' ? 'team' : 'user')}<span><span class="share-name">${shareName(x, groups())}</span>
          <span class="desc">${x.kind === 'group' ? x.path : x.username || ''}</span></span></span><span class="desc">${x.kind === 'group' ? 'your group' : ''}</span></button>`)
        : words.length >= 2 ? html`<p class="muted small">Nobody with a login here, and none of your groups, matches “${q.trim()}”.</p>` : '');
    }
    /** Stop sharing with…: whom the sessions ticked are shared with (as the list last had it). */
    function openUnshare() {
      const pop = $('#bulk-unshare-pop', el), list = ticked();
      among = sharedAmong(list.map((s) => ({ id: s.id, shares: Array.isArray(s.shares) ? s.shares : [] })), groups());
      pop.innerHTML = out(html`<div class="share-body"><h3>Stop sharing ${plural(list.length, 'session')} with</h3>
        ${among.length ? html`<div class="share-found">${among.map((x, i) => html`<button type="button" data-bulk-drop="${i}"><span class="share-who">${icon(x.share.kind === 'group' ? 'team' : 'user')}<span><span class="share-name">${shareName(x.share, groups())}</span>
            <span class="desc">${list.length > 1 ? `${x.ids.length} of the ${list.length}` : ROLE_WORDS[x.share.role] || ''}</span></span></span></button>`)}</div>`
          : html`<p class="muted small">${list.length > 1 ? 'None of them is' : 'It isn’t'} shared with anybody.</p>`}</div>`);
    }
    /** Move to…: where they may go. */
    function openMove() {
      const pop = $('#bulk-move-pop', el), targets = how.targets();
      pop.innerHTML = out(html`<div class="share-body"><h3>Move ${plural(ticked().length, 'session')} to</h3>
        <div class="share-found">${targets.map((t, i) => html`<button type="button" data-bulk-move="${i}"><span class="share-who">${icon(t.to.team ? 'team' : 'user')}<span><span class="share-name">${t.words}</span>
          <span class="desc">${t.hint || ''}</span></span></span></button>`)}</div></div>`);
    }

    /** Listens to the bar and the list (once each: they are drawn again inside, and made anew
     * only with the page's head). */
    function bind() {
      const box = bar(), list = $('#sessions', el);
      if (list && !list.dataset.picks) {
        list.dataset.picks = '1';
        list.addEventListener('change', (e) => {
          const id = e.target.dataset && e.target.dataset.pick;
          if (id == null) return;
          if (e.target.checked) picked.add(id); else picked.delete(id);
          e.target.closest('.session-card').classList.toggle('picked', e.target.checked);
          sync();
        });
      }
      if (!box || box.dataset.bound) return;
      box.dataset.bound = '1';
      box.addEventListener('click', (e) => {
        const b = e.target.closest('button');
        if (!b || b.disabled) return;
        if (b.id === 'pick-done') { stop(); return; }
        if (b.id === 'bulk-suggested') { moveSuggested(); return; }
        // (Opened, its menu is drawn afresh; the page's own click on [data-menu] opens it after.)
        const pop = b.parentElement.querySelector('.menu-pop');
        if (b.id === 'bulk-share' && pop.hidden) openShare();
        if (b.id === 'bulk-unshare' && pop.hidden) openUnshare();
        if (b.id === 'bulk-move' && pop.hidden) openMove();
        if (b.dataset.bulkAdd != null) shareWith(found[Number(b.dataset.bulkAdd)]);
        if (b.dataset.bulkDrop != null) stopSharing((among[Number(b.dataset.bulkDrop)] || {}).share);
        if (b.dataset.bulkMove != null) move(how.targets()[Number(b.dataset.bulkMove)]);
      });
      box.addEventListener('input', (e) => {
        if (e.target.id !== 'bulk-find') return;
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => lookFor(e.target.value), 250);
      });
      box.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') { closeMenus(); return; }
        if (e.key === 'Enter' && e.target.id === 'bulk-find') e.preventDefault();
      });
      box.addEventListener('change', (e) => {
        if (e.target.id !== 'pick-all') return;
        for (const s of how.shown()) { if (e.target.checked) picked.add(s.id); else picked.delete(s.id); }
        how.changed();
        sync();
      });
    }
    /** Select mode on or off: the bar and the ticks, and the Select button pressed or not. */
    function toggle(now) {
      on = now;
      said = null;
      if (!on) { picked.clear(); closeMenus(); }
      $('#pick-on', el)?.setAttribute('aria-pressed', on ? 'true' : 'false');
      draw();
      bind();
      how.changed();
    }
    const start = () => toggle(true), stop = () => toggle(false);
    return {
      get on() { return on; },
      /** A session's row: in select mode, one that ticks it. */
      card: (s, opts = {}) => sessionCard(s, undefined, on ? { ...opts, pick: picked.has(s.id) } : opts),
      /** The list was asked for again: what has gone from it is no longer ticked. */
      kept() { const ids = new Set(how.all().map((s) => s.id)); for (const id of [...picked]) if (!ids.has(id)) picked.delete(id); sync(); },
      start, stop, draw, bind, sync,
    };
  }

  /** Signed in: the sessions shared with the person (/ui/api/shared), whose each is and what they
   * may do with it, by day as their own are, by whose each is or by the way it came to them
   * (``?by=`` of the address, SHARED_BY), and of everybody's or of one person's or way's alone
   * (``?only=``, sharedFilters). Each opens at #/shared/<space>/<id>. */
  async function sharedLibrary(el, r) {
    el.innerHTML = '<div class="skeleton"></div><div class="skeleton"></div>';
    let last = null, wanted = '', failed = '';
    let by = SHARED_BY[r.params.get('by')] ? r.params.get('by') : 'date', only = r.params.get('only') || '';
    const matches = (s) => {
      const text = `${s.title || ''} ${s.owner ? `${s.owner.name || ''} ${s.owner.username || ''}` : ''}`.toLowerCase();
      return wanted.toLowerCase().split(/\s+/).filter(Boolean).every((word) => text.includes(word)) && sharedShown(s, only, myGroups(INFO));
    };
    /** The address says how the list is grouped and whose it shows, so that it comes back so. */
    const keepInAddress = () => {
      const p = new URLSearchParams();
      if (by !== 'date') p.set('by', by);
      if (only) p.set('only', only);
      history.replaceState(null, '', `#/library/shared${p.toString() ? `?${p}` : ''}`);
    };
    const row = (s) => {
      // (One in a team's library is the team's; who shared it is said where it isn't its owner.)
      const at = whenMs(s.startedAt), who = s.team && s.team.id ? `${teamName(s.team)}'s library` : s.owner && (s.owner.name || s.owner.username) ? `${s.owner.name || s.owner.username}'s` : 'Somebody else\'s';
      const by = s.sharedBy && (s.sharedBy.name || s.sharedBy.username), byOwner = s.sharedBy && s.owner && s.sharedBy.username && s.sharedBy.username === s.owner.username;
      const via = `${typeof s.via === 'string' && s.via && s.via !== 'person' ? `shared with ${groupInWords(s.via, myGroups(INFO))}` : 'shared with you'}${by && !byOwner ? ` by ${by}` : ''}`;
      return html`<a class="session-card" href="#/shared/${encodeURIComponent(s.space)}/${encodeURIComponent(s.id)}" title="${at ? fmtDateTime(at) : ''}">
        <span class="session-when">${at ? whenLabel(at) : ''}</span>
        <span class="session-main"><div><div class="session-title">${s.title || 'Untitled'}</div><div class="session-people">${who} · ${via}</div></div></span>
        <span class="session-facts">${s.durationMs ? fmtDuration(s.durationMs) : ''}</span>
        <span class="session-status"><span class="badge ${s.role === 'editor' ? 'accent' : ''}" title="${s.role === 'editor' ? 'You can change what is in it' : 'You can open, play and export it'}">${s.role === 'editor' ? 'Can edit' : 'Can view'}</span></span></a>`;
    };
    /** The choice of whose meetings are shown: drawn again as the list changes, and one whose
     * meetings have all gone falls back to everybody's. */
    function drawOnly() {
      const sel = $('#shared-only', el);
      if (!sel) return;
      const { people, ways } = sharedFilters(last || [], myGroups(INFO));
      if (only && ![...people, ...ways].some(([v]) => v === only)) { only = ''; keepInAddress(); }
      const options = (list) => list.map(([v, words]) => html`<option value="${v}" ${v === only ? 'selected' : ''}>${words}</option>`);
      sel.innerHTML = out(html`<option value="">Everybody's</option><optgroup label="Whose">${options(people)}</optgroup><optgroup label="Shared through">${options(ways)}</optgroup>`);
      sel.value = only;
      $('#shared-choose', el).hidden = !(last || []).length;
    }
    function draw() {
      const list = (last || []).filter(matches), box = $('#sessions', el);
      if (!box) return;
      if (document.activeElement !== $('#shared-only', el)) drawOnly();
      if (!(last || []).length) {
        box.innerHTML = out(html`<div class="card empty" id="shared-none">${raw(`<svg class="big" viewBox="0 0 24 24">${ICONS.team.replace(/<\/?svg[^>]*>/g, '')}</svg>`)}<h2>Nothing is shared with you yet</h2>
          <p>A meeting somebody shares with you, or with a team you are in, is listed here, with whose it is and whether you can edit it.</p>${failed ? html`<p class="small">${failed}</p>` : ''}</div>`);
        return;
      }
      if (!list.length) { box.innerHTML = out(html`<p class="muted">${wanted ? html`No shared session's title or owner matches “${wanted}”${only ? ' among these' : ''}.` : 'None of them.'}</p>`); return; }
      box.innerHTML = out(sharedGroups(list, by, myGroups(INFO), groupLabel).map((g) => html`<h2 class="group-label" data-shared-group="${g.key}">${g.label}</h2><div class="card sessions">${g.rows.map(row)}</div>`));
    }
    async function load() {
      let list;
      try {
        const data = await api('/shared');
        list = (data && Array.isArray(data.sessions) ? data.sessions : []).filter((s) => s && s.id && s.space);
        failed = '';
      } catch (e) {
        if (last !== null) return; // (kept as it was: asked again shortly)
        list = []; failed = `The server didn't say: ${e.message}`;
      }
      list.sort((a, b) => whenMs(b.startedAt) - whenMs(a.startedAt));
      if (last !== null && JSON.stringify(list) === JSON.stringify(last)) return;
      last = list;
      if (!$('#sessions', el)) {
        el.innerHTML = out(html`
          <div class="page-head">
            <div><h1>Library</h1><div class="sub" id="lib-sub"></div></div>
            <div class="spacer"></div>
            <div class="lib-tools">
              <span class="lib-choose" id="shared-choose" hidden>
                <select class="select sm-select" id="shared-by" aria-label="Group the shared sessions">${Object.entries(SHARED_BY).map(([v, words]) => html`<option value="${v}" ${v === by ? 'selected' : ''}>${words}</option>`)}</select>
                <select class="select sm-select" id="shared-only" aria-label="Whose shared sessions to show"></select></span>
              <label class="lib-filter">${icon('search')}<input class="input" id="lib-filter" type="search" placeholder="Filter by title or owner" aria-label="Filter the shared sessions by title or owner" spellcheck="false"></label></div>
          </div>
          ${libraryTabs('shared', list.length)}
          <div id="sessions"></div>`);
        $('#lib-filter', el).addEventListener('input', (e) => { wanted = e.target.value.trim(); draw(); });
        $('#shared-by', el).addEventListener('change', (e) => { by = SHARED_BY[e.target.value] ? e.target.value : 'date'; keepInAddress(); draw(); });
        $('#shared-only', el).addEventListener('change', (e) => { only = e.target.value; keepInAddress(); draw(); });
      }
      $('#shared-count', el).textContent = list.length ? ` · ${list.length}` : '';
      $('#lib-sub', el).textContent = list.length ? `${plural(list.length, 'session')} shared with you · ${fmtDuration(list.reduce((a, s) => a + (s.durationMs || 0), 0))} of audio` : 'Shared with you';
      draw();
    }
    await load();
    loadTeamLibraries().then(() => libraryTabsAgain(el, 'shared')).catch(() => { /* no teams' tabs, then */ });
    return { cleanup: poll(load, 5000) };
  }

  /** Signed in: the person's own sessions that are shared with others (each session's
   * ``shares`` in /ui/api/sessions), by the team, group or person each is shared with
   * (sharedByYou), with whether they can view it or edit it. Each opens its own page. */
  async function sharedByYouLibrary(el) {
    el.innerHTML = '<div class="skeleton"></div><div class="skeleton"></div>';
    let last = '', data = null, wanted = '';
    const matches = (s) => wanted.toLowerCase().split(/\s+/).filter(Boolean).every((word) => (s.title || '').toLowerCase().includes(word));
    const row = (s, role) => html`<a class="session-card" href="#/session/${encodeURIComponent(s.id)}" title="${fmtDateTime(s.createdAt)}">
      <span class="session-when">${whenLabel(s.createdAt)}</span>
      <span class="session-main"><div><div class="session-title">${s.title || 'Untitled'}</div>${peopleLine(s) ? html`<div class="session-people">${peopleLine(s)}</div>` : ''}</div></span>
      <span class="session-facts">${s.recordings.length ? fmtDuration(s.durationMs) : ''}</span>
      <span class="session-status"><span class="badge ${role === 'editor' ? 'accent' : ''}" title="${role === 'editor' ? 'They can change what is in it' : 'They can open, play and export it'}">${role === 'editor' ? 'Can edit' : 'Can view'}</span></span></a>`;
    function draw() {
      const box = $('#sessions', el);
      if (!box || !data) return;
      const all = sharedByYou(data.sessions, myGroups(INFO));
      if (!all.length) {
        box.innerHTML = out(html`<div class="card empty" id="shared-by-none">${raw(`<svg class="big" viewBox="0 0 24 24">${ICONS.share.replace(/<\/?svg[^>]*>/g, '')}</svg>`)}<h2>You share none of yours</h2>
          <p>A session of yours that you share with a team, a group or a person, from its page or by ticking it in your list, is listed here under whom it is shared with.</p></div>`);
        return;
      }
      const parts = all.map((g) => ({ ...g, rows: g.rows.filter((x) => matches(x.s)) })).filter((g) => g.rows.length);
      if (!parts.length) { box.innerHTML = out(html`<p class="muted">No title of those you share matches “${wanted}”.</p>`); return; }
      box.innerHTML = out(parts.map((g) => html`<h2 class="group-label shared-by-group" data-shared-by="${g.key}">${icon(g.kind === 'group' ? 'team' : 'user')}${g.label}<span class="count"> · ${plural(g.rows.length, 'session')}</span></h2>
        <div class="card sessions">${g.rows.map((x) => row(x.s, x.role))}</div>`));
    }
    async function load() {
      const got = await api('/sessions');
      const sig = JSON.stringify(got);
      if (sig === last) return;
      last = sig;
      data = { sessions: (got && Array.isArray(got.sessions) ? got.sessions : []).filter((s) => s && Array.isArray(s.shares) && s.shares.length) };
      if (!$('#sessions', el)) {
        el.innerHTML = out(html`
          <div class="page-head">
            <div><h1>Library</h1><div class="sub" id="lib-sub"></div></div>
            <div class="spacer"></div>
            <div class="lib-tools"><label class="lib-filter">${icon('search')}<input class="input" id="lib-filter" type="search" placeholder="Filter by title" aria-label="Filter the sessions you share by title" spellcheck="false"></label></div>
          </div>
          ${libraryTabs('by-you', 0)}
          <div id="sessions"></div>`);
        $('#lib-filter', el).addEventListener('input', (e) => { wanted = e.target.value.trim(); draw(); });
      }
      $('#lib-sub', el).textContent = data.sessions.length ? `${plural(data.sessions.length, 'session')} of yours shared with others` : 'Shared by you';
      draw();
    }
    await load();
    api('/shared').then((d) => { const c = $('#shared-count', el), n = d && Array.isArray(d.sessions) ? d.sessions.length : 0; if (c) c.textContent = n ? ` · ${n}` : ''; }).catch(() => { /* the tab is there all the same */ });
    loadTeamLibraries().then(() => libraryTabsAgain(el, 'by-you')).catch(() => { /* no teams' tabs, then */ });
    return { cleanup: poll(load, 5000) };
  }

  /** What a team's list says of what the person may do with its sessions (``t``, one of
   * teamLibraries': ``owner``, ``mayManage``). */
  function teamAbout(t) {
    const name = teamName(t);
    if (t && t.mayManage && t.owner) return `You are one of its owners: everybody on ${name} can open these and change what is in them, and you can also move them, share them beyond the team and delete them.`;
    if (t && t.mayManage) return `As an admin, you can move these, share them beyond the team and delete them; everybody on ${name} can open them and change what is in them.`;
    return `Everybody on ${name} can open these and change what is in them; its owners can also move them, share them beyond the team and delete them.`;
  }

  /** Signed in, with teams on: a team's library (``id``, its group's id), one of those of
   * /ui/api/team-libraries, by day as the person's own are, each session with who put it there,
   * opening at #/shared/<team's key>/<id>. Its owners and the server's admins tick sessions to
   * share them beyond the team, stop sharing them, or move them to another team or into their own
   * Library. */
  async function teamLibrary(el, id) {
    el.innerHTML = '<div class="skeleton"></div><div class="skeleton"></div>';
    let wanted = '', sig = '';
    const team = () => (teamLibraries ? teamLibraries.teams.find((t) => t.id === id) : null) || null;
    const sessions = () => (team() && Array.isArray(team().sessions) ? team().sessions : []);
    const matches = (s) => {
      const text = `${s.title || ''} ${s.people ? s.people.names.join(' ') : ''} ${s.addedBy ? `${s.addedBy.name || ''} ${s.addedBy.username || ''}` : ''}`.toLowerCase();
      return wanted.toLowerCase().split(/\s+/).filter(Boolean).every((word) => text.includes(word));
    };
    let picker = null;
    const added = (s) => (s.addedBy && (s.addedBy.name || s.addedBy.username) ? `added by ${s.addedBy.name || s.addedBy.username}` : '');
    const row = (s) => {
      const opts = { href: sessionHash(s.id, { space: s.space }), also: added(s) };
      return picker ? picker.card(s, opts) : sessionCard(s, undefined, opts);
    };
    function draw() {
      const box = $('#sessions', el), t = team();
      if (!box || !t) return;
      const list = sessions().filter(matches);
      if (!sessions().length) {
        box.innerHTML = out(html`<div class="card empty" id="team-none">${raw(`<svg class="big" viewBox="0 0 24 24">${ICONS.team.replace(/<\/?svg[^>]*>/g, '')}</svg>`)}<h2>Nothing is in ${teamName(t)}'s library yet</h2>
          <p>A session moved here from somebody's own Library, or recorded or uploaded straight into it, is the team's: everybody on the team can open it and change what is in it, and its owners can also move it, share it beyond the team and delete it.</p>
          <div class="row wrap" style="justify-content:center"><a class="btn primary" href="#/?team=${encodeURIComponent(t.id)}">${icon('mic')}Record into it</a><a class="btn" href="#/import?team=${encodeURIComponent(t.id)}">${icon('upload')}Upload into it</a><a class="btn" href="#/library">${icon('folder')}Move yours here</a></div></div>`);
        return;
      }
      if (!list.length) { box.innerHTML = out(html`<p class="muted">No session's title, people or who added it match “${wanted}”.</p>`); return; }
      const groups = [];
      for (const s of list) {
        const g = groupLabel(s.createdAt);
        if (!groups.length || groups[groups.length - 1].label !== g) groups.push({ label: g, rows: [] });
        groups[groups.length - 1].rows.push(row(s));
      }
      keepFocus(box, () => { box.innerHTML = out(groups.map((g) => html`<h2 class="group-label">${g.label}</h2><div class="card sessions">${g.rows}</div>`)); });
    }
    async function load() {
      await loadTeamLibraries();
      const t = team();
      const now = JSON.stringify([t, teamLibraries && teamLibraries.partial, teamLibraries && teamLibraries.failed]);
      if (now === sig) return;
      sig = now;
      if (!t) {
        if (picker && picker.on) picker.stop();
        el.innerHTML = out(html`<div class="page-head"><div><h1>Library</h1><div class="sub">A team's library</div></div></div>
          ${libraryTabs(id, 0)}
          <div class="card empty" id="team-gone">${icon('alert')}<h2>You aren't on this team</h2>
            <p>${teamLibraries && teamLibraries.failed ? `The teams can't be had just now: ${teamLibraries.failed}` : 'It isn\'t one of the teams you are on, or it has gone. A team you were put on just now counts from your next sign-in.'}</p>
            <a class="btn" href="#/library">Back to the library</a></div>`);
        return;
      }
      if (!picker && t.mayManage) {
        picker = libraryPicker(el, {
          all: sessions, shown: () => sessions().filter(matches), ref: (s) => ({ space: s.space, id: s.id }), share: true, notWith: t.path,
          targets: () => moveTargets(teamLibraries ? teamLibraries.teams : [], team()), changed: () => draw(), reload: () => load(),
        });
      }
      const list = sessions(), total = list.reduce((a, s) => a + (s.durationMs || 0), 0);
      if (!$('#sessions', el)) {
        el.innerHTML = out(html`
          <div class="page-head">
            <div><h1>Library</h1><div class="sub" id="lib-sub"></div></div>
            <div class="spacer"></div>
            <div class="lib-tools">
              <label class="lib-filter">${icon('search')}<input class="input" id="lib-filter" type="search" placeholder="Filter by title or person" aria-label="Filter the team's sessions by title or person" spellcheck="false"></label>
              ${picker ? html`<button class="btn" type="button" id="pick-on" title="Tick sessions to share them beyond the team, stop sharing them or move them">${icon('check')}Select</button>` : ''}
              <a class="btn primary" href="#/?team=${encodeURIComponent(t.id)}" title="Record a session straight into ${teamName(t)}'s library">${icon('mic')}Record</a>
              <a class="btn" href="#/import?team=${encodeURIComponent(t.id)}" title="Upload audio or video straight into ${teamName(t)}'s library">${icon('upload')}Import</a>
            </div>
          </div>
          ${libraryTabs(id, 0)}
          <p class="small muted team-about" id="team-about"></p>
          <div id="pick-bar" hidden></div>
          <div id="sessions"></div>`);
        $('#lib-filter', el).addEventListener('input', (e) => { wanted = e.target.value.trim(); draw(); if (picker) picker.sync(); });
        if (picker) {
          $('#pick-on', el).addEventListener('click', () => (picker.on ? picker.stop() : picker.start()));
          picker.draw();
          picker.bind();
        }
        api('/shared').then((d) => { const c = $('#shared-count', el), n = d && Array.isArray(d.sessions) ? d.sessions.length : 0; if (c) c.textContent = n ? ` · ${n}` : ''; }).catch(() => { /* the tab is there all the same */ });
      }
      if (picker) picker.kept();
      $('#lib-sub', el).textContent = `${teamName(t)}'s library · ${plural(list.length, 'session')}${total ? ` · ${fmtDuration(total)} of audio` : ''}`;
      $('#team-about', el).textContent = `${teamAbout(t)}${teamLibraries.partial ? ' Some of your teams may be missing: the sign-in service can\'t be asked just now.' : ''}`;
      libraryTabsAgain(el, id);
      draw();
    }
    await load();
    return { cleanup: poll(load, 5000) };
  }

  routes.library = async (el, r) => {
    el.innerHTML = '<div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div>';
    if (!INFO) { try { await loadInfo(); } catch (e) { /* drawn without it */ } }
    const signedIn = !!(INFO && INFO.signedIn);
    if (signedIn && r.args[0] === 'shared') return sharedLibrary(el, r);
    if (signedIn && r.args[0] === 'by-you') return sharedByYouLibrary(el);
    if (signedIn && r.args[0] === 'team') return teamLibrary(el, r.args[1]);
    // (How many are shared with the person, and their teams, for the tabs: asked once, not waited for.)
    let sharedCount = 0;
    if (signedIn) {
      api('/shared').then((d) => {
        sharedCount = d && Array.isArray(d.sessions) ? d.sessions.length : 0;
        const c = $('#shared-count', el);
        if (c) c.textContent = sharedCount ? ` · ${sharedCount}` : '';
      }).catch(() => { /* the tab is there all the same */ });
      loadTeamLibraries().then(() => { libraryTabsAgain(el, 'mine'); if (picker) picker.draw(); }).catch(() => { /* no teams' tabs, then */ });
    }
    let last = '', lastData = null;
    let wanted = ''; // what is typed in the filter: rows are shown whose title or people have every word of it
    const matches = (s) => {
      const text = `${s.title || ''} ${s.people ? s.people.names.join(' ') : ''}`.toLowerCase();
      return wanted.toLowerCase().split(/\s+/).filter(Boolean).every((word) => text.includes(word));
    };
    const sessions = () => (lastData ? lastData.sessions : []);
    // Signed in, sessions are ticked to be shared, or moved into one of the person's teams.
    const picker = signedIn ? libraryPicker(el, {
      all: sessions, shown: () => sessions().filter(matches), ref: (s) => ({ id: s.id }), share: true, suggested: true,
      targets: () => moveTargets(teamLibraries ? teamLibraries.teams : [], null),
      changed: () => draw(lastData), reload: () => load(),
    }) : null;
    function draw(data) {
      const list = data.sessions.filter(matches);
      const box = $('#sessions', el);
      if (!box) return;
      if (!list.length) { box.innerHTML = out(html`<p class="muted">No session's title or people match “${wanted}”.</p>`); return; }
      const groups = [];
      for (const s of list) {
        const g = groupLabel(s.createdAt);
        if (!groups.length || groups[groups.length - 1].label !== g) groups.push({ label: g, rows: [] });
        groups[groups.length - 1].rows.push(picker ? picker.card(s) : sessionCard(s));
      }
      keepFocus(box, () => { box.innerHTML = out(groups.map((g) => html`<h2 class="group-label">${g.label}</h2><div class="card sessions">${g.rows}</div>`)); });
    }
    async function load() {
      const data = await api('/sessions');
      const sig = JSON.stringify(data);
      if (sig === last) return;
      last = sig;
      lastData = data;
      const list = data.sessions;
      const total = list.reduce((a, s) => a + s.durationMs, 0);
      if (picker) picker.kept();
      if (!list.length) {
        if (picker && picker.on) picker.stop();
        el.innerHTML = out(html`
          <div class="page-head"><div><h1>Library</h1><div class="sub">No sessions yet</div></div></div>
          ${signedIn ? libraryTabs('mine', sharedCount) : ''}
          <div class="card empty">
            <svg class="big" viewBox="0 0 24 24">${raw(ICONS.mic.replace(/<\/?svg[^>]*>/g, ''))}</svg>
            <h2>No sessions yet</h2>
            <p>${phoneWords(pairingOn(INFO)).library}
               ${data.library ? html`Sessions are kept in <span class="mono">${data.library}</span>.` : ''}</p>
            <div class="row wrap" style="justify-content:center"><a class="btn primary" href="#/">${icon('mic')}Record</a>${pairingOn(INFO) ? html`<a class="btn" href="#/pair">${icon('phone')}Pair your phone</a>` : ''}<a class="btn" href="#/import">${icon('upload')}Import audio or a backup</a></div>
          </div>`);
        return;
      }
      // The head stays as it is while the list is drawn again, so that what is typed in the filter isn't lost.
      if (!$('#sessions', el)) {
        el.innerHTML = out(html`
          <div class="page-head">
            <div><h1>Library</h1><div class="sub" id="lib-sub"></div></div>
            <div class="spacer"></div>
            <div class="lib-tools">
              <label class="lib-filter">${icon('search')}<input class="input" id="lib-filter" type="search" placeholder="Filter by title or person" aria-label="Filter sessions by title or person" spellcheck="false"></label>
              ${picker ? html`<button class="btn" type="button" id="pick-on" title="Tick sessions to share them, stop sharing them or move them to a team">${icon('check')}Select</button>` : ''}
              <a class="btn primary" href="#/">${icon('mic')}Record</a>
              <a class="btn" href="#/import">${icon('upload')}Import</a>
            </div>
          </div>
          ${signedIn ? libraryTabs('mine', sharedCount) : ''}
          <div id="pick-bar" hidden></div>
          <div id="sessions"></div>`);
        $('#lib-filter', el).addEventListener('input', (e) => { wanted = e.target.value.trim(); draw(lastData); if (picker) picker.sync(); });
        if (picker) {
          $('#pick-on', el).addEventListener('click', () => (picker.on ? picker.stop() : picker.start()));
          picker.draw();
          picker.bind();
        }
      }
      $('#lib-sub', el).textContent = `${plural(list.length, 'session')} · ${fmtDuration(total)} of audio`;
      draw(data);
    }
    await load();
    return { cleanup: poll(load, 3000) };
  };

  // ---------------------------------------------------------------------------------------
  // Search

  routes.search = async (el, r) => {
    const render = async (q) => {
      searchInput.value = q;
      if (!q.trim()) {
        el.innerHTML = out(html`<div class="page-head"><h1>Search</h1></div><p class="muted">Type in the search box above. Every word must match; case and accents don't matter.</p>`);
        return;
      }
      const data = await api(`/search?q=${encodeURIComponent(q)}&limit=400`);
      if (searchInput.value.trim() !== q.trim() && document.activeElement === searchInput) return; // stale
      // (A session shared with the person is told from their own by its space: the ids are each space's.)
      const groups = [];
      const byId = new Map();
      for (const h of data.hits) {
        const key = sessionHash(h.sessionId, h.shared);
        if (!byId.has(key)) { byId.set(key, []); groups.push(key); }
        byId.get(key).push(h);
      }
      const hitLink = (h) => {
        const p = new URLSearchParams();
        if (h.recId) p.set('rec', h.recId);
        if (h.atMs != null) p.set('t', h.atMs);
        if (h.noteId) p.set('note', h.noteId);
        if (h.line != null) p.set('line', h.line);
        // Words on a slide: the session plays from the moment the slide came up, not a hair before.
        if (h.kind === 'slide') p.set('slide', h.slide != null ? h.slide : h.atMs);
        return `${sessionHash(h.sessionId, h.shared)}?${p}`;
      };
      const KIND_WORDS = { note: 'Note', speech: 'Transcript', title: 'Title', photo: 'On a photo', slide: 'On a slide' };
      const KIND_ICONS = { note: 'note', speech: 'speech', title: 'heading', photo: 'image', slide: 'slide' };
      el.innerHTML = out(html`
        <div class="page-head"><div><h1>Search</h1>
          <div class="sub">${data.total ? html`${plural(data.total, 'match')} for “${q}”${data.truncated ? ` (showing ${data.hits.length})` : ''}` : html`Nothing matches “${q}”`}</div></div></div>
        ${groups.map((key) => {
          const hits = byId.get(key), whose = hits[0].shared ? accessWords({ ...hits[0].shared, role: hits[0].shared.role || 'viewer' }, myGroups(INFO)).split(' · ').slice(0, 2).join(' · ') : '';
          return html`<div class="card hit-group">
            <div class="hit-group-head"><a href="${key}">${hits[0].sessionTitle || 'Untitled'}</a>
              <span class="muted small">${fmtDateTime(hits[0].sessionCreatedAt)}</span>${whose ? html`<span class="muted small">· ${whose}</span>` : ''}<span class="muted small">· ${plural(hits.length, 'match')}</span></div>
            ${hits.map((h) => html`<a class="hit" href="${hitLink(h)}">
              <span class="kind ${h.kind}" title="${KIND_WORDS[h.kind]}" role="img" aria-label="${KIND_WORDS[h.kind]}">${icon(KIND_ICONS[h.kind])}</span>
              <span class="chip">${h.kind === 'title' ? 'title' : h.label || '—'}</span>
              <span>${highlight(h.text, h.matches)}</span></a>`)}
          </div>`;
        })}`);
    };
    await render(r.params.get('q') || '');
    return { update: (r2) => render(r2.params.get('q') || '') };
  };

  // ---------------------------------------------------------------------------------------
  // Session

  const LEAD_IN_MS = 3000; // a note plays from a little before it, like on the phone
  const LINE_LEAD_MS = 150; // a transcript line starts a hair early so its first word is heard whole
  /** Within a speaker's turn a new paragraph begins after a pause this long, or this many lines, or this much time. */
  const PARA_PAUSE_MS = 2000, PARA_LINES = 5, PARA_MS = 40000;
  /** A slide is taken to be up from a hair before its moment: the audio's clock, set to a slide's
   * start, can read back a little short of it. */
  const SLIDE_SLACK_MS = 5;
  /** How near a slide's mark on the seek bar a click has to be to play from that slide, at most
   * (in pixels): less where the marks are close, so that a click between them still seeks. */
  const SLIDE_SNAP_PX = 5;
  /** How many of the slides' small pictures are fetched at once, after the one pointed at. */
  const SLIDE_THUMBS_AT_ONCE = 4;
  /** Whether the current slide's picture is folded away, in this browser: for every session.
   * Until somebody chooses, it is folded on a narrow window, where it would stand over the
   * transcript and leave little of it in view, and shown on a wide one. */
  const slideFold = {
    chosen: (() => { try { const v = localStorage.getItem('ac-slide-folded'); return v === '1' ? true : v === '0' ? false : null; } catch (e) { return null; } })(),
    get on() { return this.chosen != null ? this.chosen : window.matchMedia('(max-width: 1039px)').matches; },
    set(on) {
      this.chosen = on;
      try { localStorage.setItem('ac-slide-folded', on ? '1' : '0'); } catch (e) { /* kept for this visit only */ }
    },
  };
  /** A speaker's picture beside their turn is asked for this wide (twice the 40 px it is shown,
   * for a screen of high density); the larger one, shown when it is pointed at, at most
   * FACE_BIG_PX wide and asked for at twice that, once the pointer has rested FACE_REST_MS on it. */
  const FACE_FETCH_PX = 80, FACE_BIG_PX = 240, FACE_BIG_FETCH_PX = 480, FACE_REST_MS = 300;
  /** The narrowest the words under the larger picture are set in, where the picture is small. */
  const FACE_SAID_PX = 150;
  const audio = $('#audio');
  /** What the models can be given of a meeting recorded with the microphone beside it, as said on the page. */
  const MADE_OF = { both: 'both channels, in step', meeting: 'the meeting\'s sound only', mic: 'the microphone only' };

  /** What is heard of a recording made on two channels, the microphone of whoever recorded it and
   * the meeting's sound (channels.py): both together, in step where how far apart they are has
   * been measured (channelLag); one of them alone, in both ears; or the two as they were recorded,
   * one in each ear. For all but the last, the audio element is put through the page's own audio
   * graph the first time it plays such a recording, and it stays there: a browser lets that be
   * done once. Where the graph can't be made the recording plays as it was recorded.
   *
   * A recording starts on both where its microphone has nothing of the meeting's sound
   * (micHasMeeting false: headphones, say): that is everybody, once. Where the microphone has the
   * meeting too (loudspeakers in the room), both together have everybody it picked up twice,
   * as one delay can't put every way the sound came by in step; so such a recording starts on
   * the meeting's sound alone, and so does one where that isn't known. A choice made on the
   * page is kept for that recording, in this browser: the most recent HEAR_KEPT of them. */
  const HEAR_KEPT = 500;
  const hearing = {
    ctx: null, source: null, splitter: null, gains: null, delays: null, info: null, key: null, routed: undefined,
    /** The choices made, by recording ("<session>/<recording>": value), oldest first: the
     * person's whose page this is (keeping), read the first time they are needed. */
    keptOf: undefined, keptChoices: null,
    get kept() {
      if (this.keptChoices && this.keptOf === keeping.who) return this.keptChoices;
      try {
        // What an earlier version kept, one choice for every recording, no longer applies.
        localStorage.removeItem('ac-hear'); localStorage.removeItem('ac-hear-2');
      } catch (e) { /* private mode */ }
      let v = null;
      try { v = JSON.parse(keeping.get('ac-hear-by') || '{}'); } catch (e) { v = null; }
      this.keptOf = keeping.who;
      this.keptChoices = v && typeof v === 'object' && !Array.isArray(v) ? v : {};
      return this.keptChoices;
    },
    /** The choices for a recording, [value, label]: none for one that isn't on two channels. */
    choices(info) {
      if (!info || !Array.isArray(info.channelRoles)) return [];
      return [...(info.channelLag ? [['both', 'Both, in step']] : []), ['meeting', 'The meeting'], ['mic', 'The microphone'], ['recorded', 'As recorded']];
    },
    /** What a recording starts on, before anybody chooses (above). Once it has played on a visit
     * to its page it stays so for that visit (``started``): a measurement that arrives later, as
     * a job adds it, doesn't change what a person is listening to under them; it is taken from
     * the next visit, or until the recording is first played. */
    start(info) {
      if (this.key && this.started[this.key]) return this.started[this.key];
      return info && info.micHasMeeting === false && this.choices(info).some(([v]) => v === 'both') ? 'both' : 'meeting';
    },
    /** What each recording played on this visit started on, by its key. */
    started: {},
    /** A visit to a session's page begins: what its recordings start on is worked out afresh. */
    visit() { this.started = {}; },
    /** The recording in the player starts to play: what it started on stays for this visit. */
    hold() { if (this.key && this.choices(this.info).length && !this.started[this.key]) this.started[this.key] = this.start(this.info); },
    /** The choice made for the recording in the player, where it can still be had. */
    chosen(info) {
      const v = this.key ? this.kept[this.key] : null;
      return this.choices(info).some(([c]) => c === v) ? v : null;
    },
    /** What is heard of it. */
    current(info) { return this.chosen(info) || this.start(info); },
    choose(value) {
      if (this.key) {
        delete this.kept[this.key];
        this.kept[this.key] = value; // (the newest last)
        const keys = Object.keys(this.kept);
        for (const k of keys.slice(0, Math.max(0, keys.length - HEAR_KEPT))) delete this.kept[k];
        keeping.set('ac-hear-by', JSON.stringify(this.kept)); // (or for this visit only, in private mode)
      }
      this.route();
      this.say();
    },
    /** In a few words, what is heard and why: the choice's title, and (``short``) the heading of
     * its list, where a person looks when choosing, on a phone too. */
    why(info, short = false) {
      if (!this.choices(info).length) return '';
      const value = this.current(info), has = info.micHasMeeting;
      const [long, brief] = this.chosen(info) ? {
        both: has === true ? ['Both, as chosen for this recording. Your microphone also picked up the meeting, so what it picked up is heard twice.', 'Chosen. Your microphone picked up the meeting too: it echoes']
          : has === false ? ['Both, as chosen for this recording: your microphone has only you, so everybody is heard once.', 'Chosen for this recording']
            : ['Both, as chosen for this recording. If your microphone picked up the meeting too, that is heard twice.', 'Chosen. If your microphone picked up the meeting, it echoes'],
        meeting: ['The meeting\'s sound alone, as chosen for this recording.', 'Chosen for this recording'],
        mic: ['Your microphone alone, as chosen for this recording.', 'Chosen for this recording'],
        recorded: ['As recorded, as chosen for this recording: your microphone in one ear, the meeting in the other.', 'Chosen for this recording'],
      }[value] : value === 'both' ? (has === false ? ['Both: your microphone picked up nothing of the meeting, so everybody is heard once.', 'Both: your microphone has only you']
        : ['Both, as it started on this visit. Your microphone also picked up the meeting, so the next time it starts on the meeting\'s sound alone.', 'Both until opened again: your microphone picked up the meeting'])
        : has === true ? ['The meeting\'s sound alone: your microphone also picked up the meeting, and both together would echo.', 'The meeting alone: your microphone picked it up too']
          : has === false ? ['The meeting\'s sound alone, as it started on this visit. Your microphone has only you, so the next time it starts on both.', 'The meeting alone until opened again: your microphone has only you']
            : ['The meeting\'s sound alone: whether your microphone also picked up the meeting isn\'t known yet.', 'The meeting alone: not known if your microphone picked it up'];
      return short ? brief : long;
    },
    /** The words of ``why`` again, once a choice is made. */
    say() {
      const pick = document.getElementById('hear');
      if (!pick) return;
      pick.title = this.why(this.info);
      const group = pick.querySelector('optgroup');
      if (group) group.label = this.why(this.info, true);
    },
    /** The recording now in the player, and what its choice is kept under. */
    show(info, key) { this.info = info; this.key = key; if (this.ctx) this.route(); },
    route() {
      const info = this.info, choice = this.current(info), plain = !this.choices(info).length || choice === 'recorded';
      if (!this.ctx && (plain || !this.build())) return; // the element plays it as it is
      // Put through again only when something has changed: that is heard, as a click.
      const key = JSON.stringify(plain ? null : [info.channelRoles, info.channelLag, choice]);
      if (key === this.routed) return;
      this.routed = key;
      this.source.disconnect();
      if (plain) { this.source.connect(this.ctx.destination); return; }
      this.source.connect(this.splitter);
      const mic = info.channelRoles.indexOf('recorder'), meeting = info.channelRoles.indexOf('meeting');
      const lag = (info.channelLag && info.channelLag.ms) || 0;
      // The channel that has the meeting's sound first waits for the other. The transcript keeps
      // the meeting channel's time, so that channel is held back only to play both together.
      this.delays[mic].delayTime.value = Math.max(lag, 0) / 1000;
      this.delays[meeting].delayTime.value = choice === 'both' ? Math.max(-lag, 0) / 1000 : 0;
      this.gains[mic].gain.value = choice === 'meeting' ? 0 : choice === 'both' ? 0.7 : 1;
      this.gains[meeting].gain.value = choice === 'mic' ? 0 : choice === 'both' ? 0.7 : 1;
    },
    build() {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return false;
      try {
        const ctx = new Ctx();
        const source = ctx.createMediaElementSource(audio);
        const splitter = ctx.createChannelSplitter(2);
        const gains = [ctx.createGain(), ctx.createGain()], delays = [ctx.createDelay(2), ctx.createDelay(2)];
        // Each channel on its own is one track, which the browser sends to both ears.
        for (const i of [0, 1]) { splitter.connect(gains[i], i); gains[i].connect(delays[i]); delays[i].connect(ctx.destination); }
        Object.assign(this, { ctx, source, splitter, gains, delays });
        return true;
      } catch (e) {
        return false;
      }
    },
  };
  // A recording is routed as it starts to play, which somebody has asked for: a browser starts
  // the page's own sound only then.
  audio.addEventListener('play', () => {
    hearing.hold();
    hearing.route();
    if (hearing.ctx && hearing.ctx.state === 'suspended') hearing.ctx.resume().catch(() => {});
  });

  /** The notices somebody has put away, kept in this browser. What to know about a model is put
   * away for every session; a notice about one recording, for that recording. */
  const putAway = {
    kept: null, keptOf: undefined, // (the person's whose page this is: keeping)
    all() {
      if (this.kept && this.keptOf === keeping.who) return this.kept;
      this.keptOf = keeping.who;
      try { const v = JSON.parse(keeping.get('ac-notices') || '[]'); this.kept = Array.isArray(v) ? v : []; } catch (e) { this.kept = []; }
      return this.kept;
    },
    has(key) { return this.all().includes(key); },
    add(key) {
      this.kept = this.all().filter((x) => x !== key).concat(key).slice(-500);
      keeping.set('ac-notices', JSON.stringify(this.kept)); // (or for this visit only, in private mode)
    },
  };

  /** A length of time to the second: "58 s", "2 min 26 s", "1 h 05 min". */
  function fmtSpan(ms) {
    const t = Math.round((ms || 0) / 1000);
    if (t < 60) return `${t} s`;
    if (t < 3600) return `${Math.floor(t / 60)} min ${pad2(t % 60)} s`;
    return `${Math.floor(t / 3600)} h ${pad2(Math.floor((t % 3600) / 60))} min`;
  }
  const pct = (x) => `${Math.round((x || 0) * 100)}%`;
  const num = (n) => Number(n || 0).toLocaleString('en-US');
  const nWords = (n) => `${num(n)} ${n === 1 ? 'word' : 'words'}`;
  /** A name as the server compares names (naming.same_name: spacing aside, case folded). Upper
   * case then lower stands in for Python's casefold, which JavaScript lacks: "ß" and "SS" meet
   * as "ss", "ς" and "Σ" as "σ", as they do there. */
  const oneName = (name) => String(name).replace(/\s+/g, ' ').trim().toUpperCase().toLowerCase();

  // A session's page: the person's own at #/session/<id>, and one shared with them (or opened
  // by an admin) at #/shared/<space>/<id>, whose every request goes to its shared routes.
  routes.session = (el, r) => sessionPage(el, r, r.args[0], null);
  routes.shared = async (el, r) => {
    const about = INFO || (await loadInfo());
    // (The single-user app has no such page, as it had none before. Nor is an address that
    // doesn't name a meeting by its space and id one: see sharedRoute.)
    const at = sharedRoute(r.args);
    if (!(about && about.signedIn) || !at) return routes.notfound(el);
    return sessionPage(el, r, at.sid, at.space);
  };

  async function sessionPage(el, r, sid, space) {
    /** Where the session's routes are, under /ui/api (sessionBase). */
    const base = sessionBase(sid, space);
    hearing.visit();
    el.innerHTML = '<div class="skeleton" style="height:60px"></div><div class="skeleton" style="height:110px"></div><div class="skeleton" style="height:320px"></div>';
    let data;
    try {
      // (With the server's info, which says whether it pairs phones (phoneWords), first opened here.)
      const [got] = await Promise.all([api(base), INFO ? null : loadInfo().catch(() => null)]);
      data = sharedAnswer(got, sid, base);
    } catch (e) {
      // (A team's library has a key of its own: "t" and the rest.)
      el.innerHTML = out(space && space[0] === 't' ? html`<div class="card empty" id="not-shared">${icon('alert')}<h2>This session isn't in a library of yours</h2>
        <p>It may have been moved out of its team's library or deleted, or you are no longer on the team (${e.message}).</p><a class="btn" href="#/library">Back to the library</a></div>`
        : space ? html`<div class="card empty" id="not-shared">${icon('alert')}<h2>This session isn't shared with you</h2>
        <p>It may no longer be shared with you or your teams, or it was deleted (${e.message}).</p><a class="btn" href="#/library/shared">Shared with you</a></div>`
        : html`<div class="card empty">${icon('alert')}<h2>Session not found</h2>
        <p>It may have been deleted, or the library folder changed (${e.message}).</p><a class="btn" href="#/library">Back to the library</a></div>`);
      return null;
    }
    if (!INFO) await loadInfo();
    // (Signed in, the teams it may be moved into: asked as it opens, not waited for.)
    if (INFO && INFO.signedIn) loadTeamLibraries().then(() => drawMove()).catch(() => { /* no Move, then */ });
    /** What the person may do with it (sessionRights), as the server last said. */
    const may = () => sessionRights(data.access, INFO && INFO.signedIn);
    /** Who it is shared with ({shares}), for its owner and an admin, once asked (null before). */
    let sharing = null;
    /** The question asked as a recording of it ended, who can see it (justRecorded), until it is
     * answered: ``choice``, the answer given as it was set up, and ``pick``, the one shown now. */
    let ended = !space && justRecorded && justRecorded.sessionId === sid && INFO && INFO.signedIn ? { ...justRecorded, pick: justRecorded.choice } : null;
    if (ended) justRecorded = null;
    el.classList.add('view-session');
    let recIdx = 0;
    let follow = true;
    let editing = false;
    let lastSig = '';
    let activeLine = -1, activeEl = null, activeNote = null;
    let raf = 0;
    let wasActive = new Set(data.jobs.filter((j) => j.status === 'queued' || j.status === 'running').map((j) => j.id));
    let pendingSeek = null;
    let naming = null; // the voice whose name is being typed, if one is
    let namingAt = null; // where: the name that was clicked in the transcript, or null for the Speakers tab
    let sideTab = null; // the tab of the panel beside the transcript that is open
    let pane = 'transcript'; // on a narrow window: the transcript, or the panel
    const openRows = new Set(); // the rows of the Speakers tab that are open
    let hand = -1; // the transcript line whose controls are shown (its number), if one is
    let linePop = null; // the line whose menu is open: {i, step: 'menu' | 'who', rest: false}

    const s = () => data.session;
    const rec = () => s().recordings[recIdx];
    const recInfo = () => data.summary.recordings[recIdx];
    const segs = () => (rec() && rec().transcript) || [];

    function pickRecording(params) {
      const want = params.get('rec');
      const i = s().recordings.findIndex((x) => x.id === want);
      if (i >= 0) recIdx = i;
    }
    pickRecording(r.params);

    /** The model picker and its button: transcribing is for every recording of the session. */
    const transcribeForm = (again) => {
      const models = INFO ? INFO.models : [];
      const defaultModel = INFO ? INFO.defaultModel : '';
      const picker = html`<select class="select" id="model" aria-label="Model">
        ${models.map((m) => html`<option value="${m.id}" ${m.id === defaultModel ? 'selected' : ''}>${m.name}${m.device === 'cpu' && !m.id.endsWith('-cpu') ? ' (CPU)' : ''}</option>`)}</select>`;
      const button = html`<button class="btn primary" id="transcribe" type="button">${icon('wave')}${again ? 'Transcribe again' : 'Transcribe'}</button>`;
      if (!again) return html`<div class="split-btn" title="Transcribe every recording in this session">${picker}${button}</div><div id="model-note"></div>`;
      // A meeting recorded with the microphone beside it: what the models hear of its two channels.
      const two = data.summary.recordings.find((x) => Array.isArray(x.channelRoles));
      const hearPick = two ? html`<label class="field small">What the models hear
        <select class="select" id="models-hear" aria-label="What the models hear">
          ${Object.entries(MADE_OF).map(([v, label]) => html`<option value="${v}" ${(two.hear || 'both') === v ? 'selected' : ''}>${label[0].toUpperCase()}${label.slice(1)}</option>`)}
        </select><span class="hint">Where voices are told apart by themselves (Settings), that is done again in the same sound.</span></label>` : '';
      return html`<div class="menu-form">
        <h3>Transcribe again</h3>${picker}${hearPick}<div id="model-note"></div>
        <span class="small muted">Replaces the transcript of every recording in this session. The names you gave stay with their voices.</span>${button}</div>`;
    };

    function render() {
      const sess = s();
      const recs = sess.recordings;
      const transcribed = data.summary.recordings.some((x) => x.transcriptSource);
      if (namingAt) { naming = null; namingAt = null; } // a name field under a name in the transcript goes with the transcript
      linePop = null; // and so does a line's menu
      const can = may();
      // The "⋯" menu has only what the person may do; somebody who may only view it has none.
      // (Transcribing again is its owner's, and in a team's library everybody's on the team: it
      // matches the voices against the voice library of the library it is in, ``rerun``.)
      const more = [
        can.rerun && recs.length && transcribed ? html`${transcribeForm(true)}<div class="hr"></div>` : '',
        can.edit && slidesFindable() ? html`<button type="button" data-find-slides>${icon('slide')}<span>${slidesLookedFor() ? 'Find the slides again' : 'Find the slides'}<span class="desc">What was shared, in the screen video kept of ${s().recordings.length > 1 ? 'each recording' : 'this meeting'}</span></span></button>` : '',
        can.folder ? html`<button type="button" id="copy-folder">${icon('folder')}<span>Copy folder path<span class="desc mono">${data.folder}</span></span></button>` : '',
        can.delete ? html`${can.folder ? html`<div class="hr"></div>` : ''}<button type="button" id="delete" class="danger">${icon('trash')}<span>Delete session…<span class="desc">${can.owner ? 'Removes the folder from the library' : teamOf() ? 'Removes it from the team\'s library' : 'Removes it from its owner\'s library'}</span></span></button>` : '',
      ].filter(Boolean);
      const added = data.addedBy && (data.addedBy.name || data.addedBy.username) ? `added by ${data.addedBy.name || data.addedBy.username}${data.addedAt ? `, ${fmtDate(whenMs(data.addedAt))}` : ''}` : '';
      const whose = [accessWords(data.access, myGroups(INFO)), teamOf() ? added : ''].filter(Boolean).join(' · '), trail = seesTrail() ? trailWords(data.adminOpens) : '';
      const back = backTo();
      el.innerHTML = out(html`
        <div class="session-head">
          <a class="back" href="${back.href}">${icon('left')}${back.words}</a>
          <h1 class="title-edit" id="title" contenteditable="${can.edit ? 'true' : 'false'}" spellcheck="false" title="${can.edit ? 'Click to rename' : 'Only its owner, and people it is shared with as editors, rename it'}">${sess.title || 'Untitled'}</h1>
          <div class="actions">
            <div class="menu" id="move-menu" hidden></div>
            ${can.share ? html`<div class="menu">
              <button class="btn" type="button" data-menu id="share-btn" aria-haspopup="dialog">${icon(sharedWith() ? 'team' : 'lock')}<span id="share-label">${shareLabel()}</span></button>
              <div class="menu-pop share-pop" id="share-pop" role="dialog" aria-label="Who can see this session" hidden></div>
            </div>` : ''}
            <div class="menu">
              <button class="btn" type="button" data-menu>${icon('download')}Export</button>
              <div class="menu-pop" hidden>
                <a href="/ui/api${base}/export.md" download>${icon('note')}<span>Markdown<span class="desc">Notes and transcript (.md)</span></span></a>
                <a href="/ui/api${base}/export.txt" download>${icon('note')}<span>Plain text<span class="desc">Notes and transcript (.txt)</span></span></a>
                ${recs.map((x, i) => html`<a href="/ui/api${base}/export.srt?recording=${encodeURIComponent(x.id)}" download class="${x.transcript && x.transcript.length ? '' : 'disabled'}">${icon('speech')}<span>Subtitles${recs.length > 1 ? ` · recording ${i + 1}` : ''}<span class="desc">${x.transcript && x.transcript.length ? 'Transcript with timings (.srt)' : 'No transcript yet'}</span></span></a>`)}
              </div>
            </div>
            ${more.length ? html`<div class="menu">
              <button class="icon-btn" type="button" data-menu id="more" aria-label="More">${icon('dots')}</button>
              <div class="menu-pop" hidden>${more}</div>
            </div>` : ''}
          </div>
          <div class="session-meta">
            <span>${fmtDateTime(sess.createdAt)}</span><span class="sep"></span>
            <span>${recs.length ? fmtDuration(data.summary.durationMs) : 'no audio'}</span><span class="sep"></span>
            <span>${plural(sess.notes.length, 'note')}</span>
            ${recs.length > 1 ? html`<span class="sep"></span><span>${recs.length} recordings</span>` : ''}
            <span id="model-by" hidden><span class="sep"></span><span class="model-label" id="model-label"></span></span>
          </div>
          ${whose ? html`<div class="session-access" id="session-access">${icon(can.role === 'admin' ? 'alert' : 'team')}<span>${whose}</span></div>` : ''}
          ${trail ? html`<div class="session-access trail" id="admin-trail">${icon('alert')}<span>${trail}</span>${can.share ? html` <button class="link small" type="button" id="trail-more">All of them</button>` : ''}</div>` : ''}
        </div>
        ${recs.length > 1 ? html`<div class="rec-tabs" role="tablist">${recs.map((x, i) => html`<button class="rec-tab ${i === recIdx ? 'active' : ''}" type="button" data-rec="${i}" role="tab">Recording ${i + 1} · ${fmtTime(data.summary.recordings[i].durationMs)}</button>`)}</div>` : ''}
        <div class="tabs view-tabs" role="tablist" aria-label="Parts of this session" id="view-tabs"></div>
        ${recs.length ? html`<div class="player" id="player"></div>` : ''}
        <div class="session-body" id="session-body">
          <aside class="card side" id="side" aria-label="About this session">
            <section class="slide-now" id="slide-now" aria-label="The slide on screen" hidden></section>
            <div class="tabs" role="tablist" aria-label="About this session" id="side-tabs"></div>
            <div class="tab-panels" id="tab-panels">
              <div class="tab-panel" id="tab-summary" role="tabpanel" hidden></div>
              <div class="tab-panel" id="tab-actions" role="tabpanel" hidden></div>
              <div class="tab-panel" id="tab-speakers" role="tabpanel" hidden></div>
              <div class="tab-panel" id="tab-stats" role="tabpanel" hidden></div>
              <div class="tab-panel" id="tab-notes" role="tabpanel" hidden><div class="notes" id="notes"></div></div>
              <div class="tab-panel" id="tab-details" role="tabpanel" hidden></div>
            </div>
          </aside>
          <section class="reading" aria-label="Transcript">
            <div id="ended"></div>
            <div id="suggest"></div>
            <div id="banner"></div>
            <div id="notices"></div>
            <div class="card transcript" id="transcript"></div>
          </section>
        </div>
        <button class="now-pill" type="button" id="now-pill" hidden>${icon('arrowdown')}<span></span></button>`);
      bindHead();
      renderPlayer();
      renderSummary();
      renderActions();
      renderSpeakers();
      renderStats();
      renderNotes();
      renderDetails();
      renderTranscript();
      renderTabs();
      renderSlide();
      renderBanner();
      renderSuggestion();
    }

    /** Draws the page again where it stands: the window and the panel keep their places. */
    function redraw() {
      const y = window.scrollY, side = $('#tab-panels', el) ? $('#tab-panels', el).scrollTop : 0, said = $('#transcript', el) ? $('#transcript', el).scrollTop : 0;
      render();
      if ($('#tab-panels', el)) $('#tab-panels', el).scrollTop = side;
      if ($('#transcript', el)) $('#transcript', el).scrollTop = said;
      window.scrollTo(0, y);
    }

    // -- header ------------------------------------------------------------------------
    /** How many it is shared with, as last asked (0 before), and the Share button's words. */
    const sharedWith = () => (sharing && Array.isArray(sharing.shares) ? sharing.shares.length : 0);
    const shareLabel = () => (sharedWith() ? `Shared with ${sharedWith()}` : 'Share');
    /** The team whose library it is in, as the server says ({id, name, path}), or null. */
    const teamOf = () => (data && data.access && data.access.team && data.access.team.id ? data.access.team : null);
    /** Whether the admins' visits to it are the person's to see: its owner's, and in a team's
     * library everybody's on the team (the server sends them to those alone: ``adminOpens``). */
    const seesTrail = () => may().owner || (!!teamOf() && may().role === 'member');
    /** Where the page's Back goes: a team's list for a meeting of one of the person's teams,
     * "Shared with you" for one shared with them (or opened as an admin), else the Library. */
    function backTo() {
      const team = teamOf();
      if (team && may().role === 'member') return { href: teamHash(team), words: teamName(team) };
      return space ? { href: '#/library/shared', words: 'Shared with you' } : { href: '#/library', words: 'Library' };
    }

    // -- moving it: its owner into one of their teams, a team's owners and admins out of it ---
    /** Where it may be moved (moveTargets), as the person's teams were last known. */
    const moveOffer = () => (may().move ? moveTargets(teamLibraries ? teamLibraries.teams : [], teamOf()) : []);
    /** The Move button, where it may be moved somewhere: drawn again as the teams become known. */
    function drawMove() {
      const box = $('#move-menu', el);
      if (!box || (box.firstElementChild && !$('#move-pop', box).hidden)) return;
      const targets = moveOffer(), team = teamOf();
      box.hidden = !targets.length;
      box.innerHTML = out(!targets.length ? '' : html`<button class="btn" type="button" data-menu id="move-btn" aria-haspopup="dialog">${icon('folder')}${team ? 'Move…' : 'Move to a team…'}</button>
        <div class="menu-pop share-pop move-pop" id="move-pop" role="dialog" aria-label="Move this session" hidden><div class="share-body">
          <h3>Move it to</h3>
          <div class="share-found">${targets.map((t, i) => html`<button type="button" data-move-to="${i}"><span class="share-who">${icon(t.to.team ? 'team' : 'user')}<span><span class="share-name">${t.words}</span>
            <span class="desc">${t.hint}</span></span></span></button>`)}</div>
          <p class="small muted">${team ? `It is ${teamName(team)}'s now. Moved, it keeps whom it is shared with, its names and its transcript.`
            : 'Moved into a team, it is the team\'s and no longer yours: it keeps whom it is shared with, its names and its transcript, and nothing of your voice library goes with it.'}</p></div></div>`);
      $('#move-pop', box)?.addEventListener('click', (e) => {
        e.stopPropagation(); // (a click in the panel keeps it open, and is nobody else's)
        const b = e.target.closest('[data-move-to]');
        if (b && !b.disabled) moveTo(moveOffer()[Number(b.dataset.moveTo)], b);
      });
    }
    /** Moves it (POST /ui/api/move) and opens it where it is now; the server's words where it won't. */
    async function moveTo(t, b) {
      if (!t || !confirm(`Move “${s().title || 'Untitled'}” to ${t.said}? ${t.hint}`)) return;
      b.disabled = true;
      try {
        const got = await api('/move', { method: 'POST', json: { meetings: [space ? { space, id: sid } : { id: sid }], to: t.to } });
        const x = got && Array.isArray(got.results) ? got.results[0] : null;
        if (!x || !x.ok) throw new Error((x && x.error) || 'the server said nothing of it');
        const to = x.moved || {}, me = INFO && INFO.signedIn;
        gone = true; // (what this page asks for is no longer there: it is opened where it is now)
        closeMenus();
        toast(`Moved to ${t.said}`);
        location.hash = sessionHash(to.id || sid, to.space && !(me && me.key === to.space) ? { space: to.space } : null);
      } catch (e) { b.disabled = false; toast(sentence(e.message), 'err'); }
    }

    function bindHead() {
      const title = $('#title', el);
      let before = title.textContent;
      if (may().edit) {
        title.addEventListener('focus', () => { before = title.textContent; });
        title.addEventListener('keydown', (e) => {
          if (e.key === 'Enter') { e.preventDefault(); title.blur(); }
          if (e.key === 'Escape') { title.textContent = before; title.blur(); }
        });
        title.addEventListener('blur', async () => {
          const t = title.textContent.replace(/\s+/g, ' ').trim();
          if (!t) { title.textContent = before; return; }
          if (t === before) return;
          try {
            data = sharedAnswer(await api(base, { method: 'PATCH', json: { title: t } }), sid, base);
            toast('Renamed');
          } catch (e) { title.textContent = before; toast(e.message, 'err'); }
        });
      }
      $$('[data-rec]', el).forEach((b) => b.addEventListener('click', () => {
        recIdx = Number(b.dataset.rec);
        hand = -1;
        redraw();
      }));
      $('#copy-folder', el)?.addEventListener('click', async () => {
        try { await navigator.clipboard.writeText(data.folder); toast('Folder path copied'); } catch (e) { toast(data.folder); }
        closeMenus();
      });
      $('#delete', el)?.addEventListener('click', async () => {
        closeMenus();
        const whose = may().owner ? '' : `${accessWords(data.access, myGroups(INFO)).split(' · ')[0]} `;
        if (!confirm(`Delete ${whose}“${s().title}” and its audio from the library?${may().folder ? `\n\n${data.folder}` : ''}${keptWords((data.who || {}).keptFrom)}\n\nThis can't be undone${phoneWords(pairingOn(INFO)).kept}.`)) return;
        try { await api(base, { method: 'DELETE' }); toast('Session deleted'); location.hash = backTo().href; } catch (e) { toast(e.message, 'err'); }
      });
      const shareBtn = $('#share-btn', el);
      if (shareBtn) {
        // Opening it asks who the session is shared with now.
        shareBtn.addEventListener('click', () => { if ($('#share-pop', el).hidden) openShare(); });
        $('#share-pop', el).addEventListener('click', onShareClick);
        $('#share-pop', el).addEventListener('change', onShareChange);
        $('#share-pop', el).addEventListener('input', onShareInput);
        $('#share-pop', el).addEventListener('keydown', onShareKey);
      }
      $('#trail-more', el)?.addEventListener('click', (e) => { e.stopPropagation(); closeMenus(); openShare(true); $('#share-pop', el).hidden = false; });
      if (ended) renderEnded();
      drawMove();
    }

    // -- sharing: who can see it, for its owner and an admin ---------------------------
    let shareFound = []; // the people and groups the search in the panel found: [{kind, ...}]
    let shareFoundFor = null; // what was typed (trimmed) that they were found for
    let shareSearch = 0; // (a later search's answer is the one shown)
    let shareRole = 'viewer'; // what the next person or group added may do
    let shareBusy = false;
    /** Asks who it is shared with (``${base}/sharing``), and brings the button up to date. (Asked
     * by two parts of the page at once, it is asked once.) */
    let sharingAsked = null;
    function loadSharing() {
      sharingAsked = sharingAsked || api(`${base}/sharing`).then((got) => {
        sharing = { shares: got && Array.isArray(got.shares) ? got.shares : [] };
        shareButton();
        return sharing;
      }).finally(() => { sharingAsked = null; });
      return sharingAsked;
    }
    /** The Share button says how many it is shared with, with a lock while it is only its owner's. */
    function shareButton() {
      const label = $('#share-label', el), btn = $('#share-btn', el);
      if (label) label.textContent = shareLabel();
      if (btn && btn.querySelector('svg')) btn.querySelector('svg').outerHTML = ICONS[sharedWith() ? 'team' : 'lock'];
    }
    /** Opens the panel: who it is shared with, the way to add a person or a group, and for its
     * owner who has opened it as an admin. ``trail``: with the trail in view. */
    async function openShare(trail = false) {
      const pop = $('#share-pop', el);
      if (!pop) return;
      shareFound = []; shareFoundFor = null;
      pop.innerHTML = out(html`<div class="share-body"><p class="muted small">Asking who can see it…</p></div>`);
      try { await loadSharing(); } catch (e) { pop.innerHTML = out(html`<div class="share-body"><p class="err-text small">${e.message}</p></div>`); return; }
      drawShare();
      if (trail) $('#share-trail', pop)?.scrollIntoView({ block: 'nearest' });
      $('#share-find', pop)?.focus({ preventScroll: true });
    }
    /** The panel as it stands. */
    function drawShare() {
      const pop = $('#share-pop', el);
      if (!pop) return;
      const shares = (sharing && sharing.shares) || [];
      const typed = $('#share-find', pop) ? $('#share-find', pop).value : '';
      const opens = seesTrail() ? adminTrail(data.adminOpens) : [];
      const named = (x) => shareName(x, myGroups(INFO));
      const who = (x) => html`<span class="share-who">${icon(x.kind === 'group' ? 'team' : 'user')}<span><span class="share-name">${named(x)}</span>
        <span class="desc">${x.kind === 'group' ? (x.path && x.path !== `/${named(x)}` ? x.path : 'a group') : x.username || ''}</span></span></span>`;
      const roleSelect = (attrs, value) => html`<select class="select sm-select" ${raw(attrs)}>${Object.entries(ROLE_WORDS).map(([v, w]) => html`<option value="${v}" ${value === v ? 'selected' : ''}>${w[0].toUpperCase()}${w.slice(1)}</option>`)}</select>`;
      pop.innerHTML = out(html`<div class="share-body">
        <h3>Who can see it</h3>
        <p class="small muted">${teamOf() ? `Everybody on ${teamName(teamOf())}, ` : may().owner ? 'You, ' : 'Its owner, '}and the people and groups here: a viewer can open, play and export it; an editor can also change what is in it. Only ${teamOf() ? 'the team\'s owners' : 'its owner'} and admins delete it or change who can see it.</p>
        <div class="share-list">${shares.length ? shares.map((x, i) => html`<div class="share-row">${who(x)}
            ${roleSelect(`data-share-role="${i}" aria-label="What ${esc(named(x))} can do" ${shareBusy ? 'disabled' : ''}`, x.role)}
            <button class="icon-btn sm" type="button" data-share-drop="${i}" aria-label="Stop sharing with ${named(x)}" title="Stop sharing with ${named(x)}" ${shareBusy ? 'disabled' : ''}>${icon('x')}</button></div>`)
          : html`<div class="share-row none">${icon('lock')}<span>Only ${teamOf() ? `the team, ${teamName(teamOf())}` : may().owner ? 'you' : 'its owner'}.</span></div>`}</div>
        <h3>Add a person or a group</h3>
        <div class="share-add"><input class="input" id="share-find" type="search" placeholder="A name, a username, a team…" aria-label="A person or a group to share it with" autocomplete="off" spellcheck="false" value="${typed}">
          ${roleSelect('id="share-new-role" aria-label="What they can do"', shareRole)}</div>
        <div class="share-found" id="share-found">${shareFound.map((x, i) => html`<button type="button" data-share-add="${i}" ${shareBusy ? 'disabled' : ''}>${who(x)}<span class="desc">${x.kind === 'group' ? 'your group' : ''}</span></button>`)}</div>
        ${opens.length ? html`<div class="share-trail" id="share-trail"><h3>Opened by an admin</h3>
          <ul class="plain small">${opens.slice(0, 20).map((x) => html`<li>${trailLine(x)}</li>`)}</ul>
          ${opens.length > 20 ? html`<p class="muted small">And ${plural(opens.slice(20).reduce((n, x) => n + x.times, 0), 'time')} before.</p>` : ''}
          <p class="muted small">Admins of this server can open every session. Their visits to ${teamOf() ? 'the team\'s' : 'yours'} are listed here, one line for each admin and day with how many times.</p></div>` : ''}
      </div>`);
    }
    /** Sends who it is to be shared with, and draws the panel and the button as the server then
     * says (true if it took it). */
    async function saveShares(shares, said) {
      shareBusy = true;
      drawShare();
      let took = false;
      try {
        const got = await api(`${base}/sharing`, { method: 'PUT', json: { shares } });
        sharing = { shares: got && Array.isArray(got.shares) ? got.shares : shares };
        took = true;
        toast(said);
      } catch (e) { toast(e.message, 'err'); }
      shareBusy = false;
      drawShare();
      shareButton();
      return took;
    }
    /** Whom a share is with in the middle of a sentence ("not shared with everyone with a login here any more"). */
    const groupInWordsOf = (x) => (x.kind === 'group' ? groupInWords(x.path, myGroups(INFO)) : shareName(x, myGroups(INFO)));
    /** Looks for people (the logins of the users group) and the person's own groups by what is
     * typed. ``enter``: Enter was pressed before this was found, and adds what it finds where
     * enterPicks says so, if the box still says the same and the panel is open. */
    async function findShares(q, enter = false) {
      const mine = ++shareSearch, words = q.trim().toLowerCase();
      const shares = (sharing && sharing.shares) || [];
      const taken = (x) => shares.some((y) => (x.kind === 'group' ? y.kind === 'group' && y.path === x.path : y.kind !== 'group' && (y.subject === x.id || (y.username && y.username === x.username))));
      // (The person's own groups, the teams first and everybody with a login last, found by their
      // names and paths, the users group by its words too; never the admins group.)
      const mineToo = myGroups(INFO);
      // (A team's meeting is the team's own already: not its team, nor the person, who is on it.)
      const team = teamOf();
      const groups = !words ? [] : shareableGroups(mineToo).filter((g) => !(team && g.path === team.path) && `${g.users === true ? EVERYONE : ''} ${g.name || ''} ${g.path}`.toLowerCase().includes(words))
        .map((g) => ({ kind: 'group', path: g.path, name: g.name || groupName(g.path) }));
      let people = [];
      if (words.length >= 2) {
        try { people = loginsOf(await api(`${LOGINS}?q=${encodeURIComponent(q.trim())}`)); } catch (e) { people = []; }
      }
      if (mine !== shareSearch) return;
      // (Not the owner: it is theirs already.)
      const owner = (!team && data.access && data.access.owner) || (INFO && INFO.signedIn) || {};
      shareFound = [...groups, ...people.filter((p) => !(owner.username && p.username === owner.username)).map((p) => ({ kind: 'person', id: p.id, subject: p.id, username: p.username, name: p.name }))]
        .filter((x) => !taken(x)).slice(0, 12);
      shareFoundFor = q.trim();
      const box = $('#share-found', el);
      if (box) box.innerHTML = out(shareFound.map((x, i) => html`<button type="button" data-share-add="${i}">${html`<span class="share-who">${icon(x.kind === 'group' ? 'team' : 'user')}<span><span class="share-name">${shareName(x, mineToo)}</span>
        <span class="desc">${x.kind === 'group' ? x.path : x.username || ''}</span></span></span>`}<span class="desc">${x.kind === 'group' ? 'your group' : ''}</span></button>`));
      if (box && words.length >= 2 && !shareFound.length) box.innerHTML = out(html`<p class="muted small">Nobody with a login here, and none of your groups, matches “${q.trim()}”.</p>`);
      const find = $('#share-find', el), pop = $('#share-pop', el);
      if (enter && find && pop && !pop.hidden) addShare(enterPicks(shareFound, shareFoundFor, find.value));
    }
    /** Shares it with a person or a group the search found, as what the panel says they may do. */
    function addShare(x) {
      if (!x || shareBusy || !sharing) return;
      shareFound = []; shareFoundFor = null;
      const find = $('#share-find', el);
      if (find) find.value = '';
      saveShares([...sharing.shares.map(shareOut), shareOut({ ...x, role: shareRole })], `${shareName(x, myGroups(INFO))} ${ROLE_WORDS[shareRole]} it now`)
        .then(() => $('#share-find', el)?.focus({ preventScroll: true }));
    }
    let shareTimer = 0;
    const onShareInput = (e) => {
      if (e.target.id !== 'share-find') return;
      clearTimeout(shareTimer);
      shareTimer = setTimeout(() => findShares(e.target.value), 250);
    };
    const onShareKey = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); closeMenus(); $('#share-btn', el)?.focus(); }
      if (e.key === 'Enter' && e.target.id === 'share-find') {
        e.preventDefault();
        // Enter adds the one person found for what the box says now (enterPicks). Pressed before
        // that has been found, it is looked for at once, and what is found then is what it adds.
        if (shareFoundFor === e.target.value.trim()) { addShare(enterPicks(shareFound, shareFoundFor, e.target.value)); return; }
        clearTimeout(shareTimer);
        findShares(e.target.value, true);
      }
    };
    const onShareChange = (e) => {
      if (e.target.id === 'share-new-role') { shareRole = e.target.value; return; }
      const i = e.target.dataset.shareRole;
      if (i == null) return;
      const shares = sharing.shares.map((x, k) => shareOut(k === Number(i) ? { ...x, role: e.target.value } : x));
      saveShares(shares, `${shareName(sharing.shares[Number(i)], myGroups(INFO))} ${ROLE_WORDS[e.target.value]} it now`);
    };
    const onShareClick = (e) => {
      e.stopPropagation(); // (a click in the panel keeps it open, and is nobody else's)
      const b = e.target.closest('button');
      if (!b || b.disabled) return;
      if (b.dataset.shareDrop != null) {
        const x = sharing.shares[Number(b.dataset.shareDrop)];
        saveShares(sharing.shares.filter((y) => y !== x).map(shareOut), `Not shared with ${groupInWordsOf(x)} any more`);
      } else if (b.dataset.shareAdd != null) {
        addShare(shareFound[Number(b.dataset.shareAdd)]);
      }
    };

    // -- the team it might go to, by the people named in it: its owner's, in their own Library --
    let suggestShown = null; // what the box says now, so that it is drawn again only as that changes
    /** Says which team the server suggests for it (suggestionWords), with Move to it and Not this
     * one, which the server keeps (and then says what it suggests instead, if anything). */
    function renderSuggestion() {
      const box = $('#suggest', el);
      if (!box) return;
      const sg = !space && may().owner && data.teamSuggestion && data.teamSuggestion.team && suggestionWords(data.teamSuggestion) ? data.teamSuggestion : null;
      const sig = JSON.stringify(sg);
      if (sig === suggestShown && !!box.firstElementChild === !!sg) return;
      suggestShown = sig;
      if (!sg) { box.innerHTML = ''; return; }
      const name = teamName(sg.team);
      box.innerHTML = out(html`<div class="card ended-share team-suggest" role="region" aria-label="A team for this session">
        <span class="ended-icon">${icon('team')}</span>
        <div class="grow"><strong id="suggest-words">${suggestionWords(sg)}.</strong>
          <span class="muted small"> Moved into ${name}'s library, it is the team's and no longer yours: everybody on the team can open it and change what is in it. Nothing moves unless you move it.</span>
          <div class="row wrap"><button class="btn sm primary" type="button" id="suggest-move">${icon('team')}Move to ${name}</button>
            <button class="btn sm" type="button" id="suggest-not">Not this one</button></div></div></div>`);
      $('#suggest-move', box).addEventListener('click', (e) => moveTo(moveTargets([sg.team], null)[0], e.currentTarget));
      $('#suggest-not', box).addEventListener('click', async (e) => {
        const b = e.currentTarget;
        b.disabled = true;
        try {
          const got = await api(`${base}/team-suggestion/${encodeURIComponent(sg.team.id)}`, { method: 'DELETE' });
          data.teamSuggestion = (got && got.teamSuggestion) || null;
          toast(`It won’t be suggested for ${name} again`);
          renderSuggestion();
        } catch (err) { b.disabled = false; toast(sentence(err.message), 'err'); }
      });
    }

    // -- the question as a recording ends: who can see it, kept or changed --------------
    /** Asks once more who can see the meeting that has just been recorded: the answer given as
     * it was set up, kept with a click, or changed (saved through its sharing). */
    async function renderEnded() {
      const box = $('#ended', el);
      if (!box || !ended) return;
      const groups = myGroups(INFO);
      if (shareChoices(groups).length < 2 && !ended.choice) { box.innerHTML = ''; return; } // (no group to choose: only them, as it was)
      let now = null; // what its shares stand for now (choiceOf), where that is known
      try { now = choiceOf((sharing || (await loadSharing())).shares, groups); } catch (e) { now = null; }
      if (!ended || !box.isConnected) return;
      // (Only me is said with the people it is shared with by name, who keep it whatever the
      // answer: from the Share panel meanwhile, say.)
      const shares = () => (sharing && sharing.shares) || [];
      const choices = () => shareChoices(groups).map((c) => (c[0] === '' ? ['', onlyMeWords(shares()).choice, null] : c));
      const said = (value) => (value ? (choices().find(([v]) => v === value) || [null, value])[1] : onlyMeWords(shares()).said);
      const draw = () => {
        const value = ended.pick, same = value === now, people = peopleWords(shares());
        box.innerHTML = out(html`<div class="card ended-share" role="region" aria-label="Who can see this meeting">
          <span class="ended-icon">${icon(value || people ? 'team' : 'lock')}</span>
          <div class="grow"><strong>Who can see this meeting?</strong>
            <span class="muted small"> You chose this as it was set up${now !== null && now !== ended.choice ? ', and it doesn\'t have it yet' : ''}: keep it, or change it. Share, above, changes it later too.${people ? ` It is shared with ${people} by name as well, whatever is chosen here.` : ''}</span>
            <div class="row wrap"><select class="select" id="ended-who" aria-label="Who can see this meeting">${choices().map(([v, words]) => html`<option value="${v}" ${v === value ? 'selected' : ''}>${words}</option>`)}</select>
              <button class="btn sm primary" type="button" id="ended-keep">${same ? 'Keep it' : 'Save'}</button></div></div>
          <button class="icon-btn sm" type="button" id="ended-x" aria-label="Put this away" title="Put this away (it stays as it is now)">${icon('x')}</button></div>`);
        const sel = $('#ended-who', box);
        sel.value = value;
        sel.addEventListener('change', () => { ended.pick = sel.value; draw(); $('#ended-who', box).focus(); });
        $('#ended-x', box).addEventListener('click', () => { ended = null; box.innerHTML = ''; });
        $('#ended-keep', box).addEventListener('click', async (e) => {
          const chosen = sel.value, btn = e.currentTarget;
          if (chosen === now) { ended = null; box.innerHTML = ''; toast(`Kept: ${said(chosen)}`); return; }
          btn.disabled = true;
          try {
            const current = sharing ? sharing.shares : (await loadSharing()).shares;
            const got = await api(`${base}/sharing`, { method: 'PUT', json: { shares: withChoice(current, chosen, groups).map(shareOut) } });
            sharing = { shares: got && Array.isArray(got.shares) ? got.shares : withChoice(current, chosen, groups) };
            ended = null; box.innerHTML = '';
            shareButton();
            toast(`Saved: ${said(chosen)}`);
          } catch (err) { toast(err.message, 'err'); btn.disabled = false; }
        });
      };
      draw();
    }

    /** The model picker, wherever it stands just now: in the page's menu, or where the transcript will be. */
    function bindTranscribe() {
      // Picking a model that has limitations says what they are, before it is used.
      const picker = $('#model', el), note = $('#model-note', el);
      const showLimits = () => {
        const m = (INFO ? INFO.models : []).find((x) => x.id === picker.value);
        const limits = m && Array.isArray(m.limitations) ? m.limitations : [];
        note.innerHTML = out(limits.length ? html`<div class="limits-note small"><strong>Limitations of ${m.name}</strong><ul>${limits.map((x) => html`<li>${x}</li>`)}</ul></div>` : '');
      };
      if (picker && note) { picker.addEventListener('change', showLimits); showLimits(); }
      const tb = $('#transcribe', el);
      if (tb && may().rerun) tb.addEventListener('click', async () => {
        // What a person corrected is said before it is replaced: the words, and who said lines.
        const given = data.summary.recordings.reduce((n, x) => n + (x.speakersCorrected || 0), 0), edited = data.summary.recordings.some((x) => x.edited);
        if ((edited || given) && !confirm(`Transcribing again replaces the transcript${edited ? ', including the lines you corrected' : ''}.${given
          ? ` Of the ${plural(given, 'line')} you gave to somebody else, only those that come out with the same times and words stay theirs.` : ''} Continue?`)) return;
        tb.disabled = true;
        try {
          const model = $('#model', el).value, hearBox = $('#models-hear', el);
          const res = await api(`${base}/transcribe`, { method: 'POST', json: { model, recordingIds: null, ...(hearBox ? { hear: hearBox.value } : {}) } });
          res.jobs.forEach((j) => wasActive.add(j.id));
          toast(`Queued ${plural(res.jobs.length, 'recording')} for ${INFO.models.find((m) => m.id === model)?.name || model}`);
          closeMenus();
          await refresh(true);
        } catch (e) { toast(e.message, 'err'); }
        tb.disabled = false;
      });
    }

    // -- tabs: the panel beside the transcript -----------------------------------------
    const TABS = { summary: 'Summary', actions: 'Actions', speakers: 'Speakers', stats: 'Stats', notes: 'Notes', details: 'Details' };
    let tabsThere = ['notes', 'details'];

    function renderTabs() {
      const { order } = voiceColours();
      const scr = rec() && data.who.screens[rec().id];
      const engine = speakerEngine();
      const rc = recapOf();
      // A tab is there when it has something to show (Notes too: notes are taken while recording).
      tabsThere = [summaryThere() && 'summary', actionsThere() && 'actions', (order.length || scr || (engine && engine.can && may().rerun)) && 'speakers', statRows().people.length && 'stats',
        s().notes.length && 'notes', 'details'].filter(Boolean);
      // The panel opens on the summary where there is one (or one is being written): it is what
      // a meeting is opened for. Otherwise on its first other tab; where that would be Speakers
      // with nobody told apart yet (the tab is there to offer it), and the session has notes,
      // on the notes.
      if (!tabsThere.includes(sideTab)) {
        sideTab = rc && (rc.text || rc.job) ? 'summary' : !order.length && !scr && s().notes.length ? 'notes' : tabsThere.find((k) => k !== 'summary');
      }
      // Of the action items, the tab counts those still to do: one marked as done is off the count.
      const counts = { actions: rc && rc.text ? (rc.actions || []).filter((a) => !a.done).length : 0, speakers: order.length, notes: s().notes.length };
      const asks = may().match ? toConfirm().length : 0; // (only its owner is asked: a suggestion is matched against their voice library)
      const tab = (key, selected) => html`<button class="tab" type="button" role="tab" aria-selected="${selected ? 'true' : 'false'}" ${raw(key === 'transcript' ? 'data-pane="transcript"' : `data-side="${key}" aria-controls="tab-${key}"`)}>${key === 'transcript' ? 'Transcript' : TABS[key]}${counts[key] ? html`<span class="count">${counts[key]}</span>` : ''}${key === 'speakers' && asks ? html`<span class="ask-dot" title="${plural(asks, 'name')} to confirm"></span>` : ''}</button>`;
      $('#side-tabs', el).innerHTML = out(tabsThere.map((key) => tab(key, key === sideTab)));
      $('#view-tabs', el).innerHTML = out([tab('transcript', pane === 'transcript'), ...tabsThere.map((key) => tab(key, pane === 'side' && key === sideTab))]);
      // Tabs that don't all fit: the open one is brought into view, and the strip fades where more are.
      for (const strip of [$('#side-tabs', el), $('#view-tabs', el)]) {
        const open = strip.querySelector('[aria-selected="true"]');
        if (open && strip.offsetParent) strip.scrollLeft = Math.max(0, Math.min(strip.scrollLeft, open.offsetLeft - 8), open.offsetLeft + open.offsetWidth - strip.clientWidth + 8);
        const fade = () => strip.classList.toggle('more', strip.scrollLeft + strip.clientWidth < strip.scrollWidth - 1);
        strip.onscroll = fade;
        fade();
      }
      const body = $('#session-body', el);
      body.dataset.pane = pane;
      body.dataset.side = sideTab;
      $$('.tab-panel', el).forEach((p) => { p.hidden = p.id !== `tab-${sideTab}`; });
    }
    /** Opens a tab of the panel (on a narrow window the panel takes the transcript's place). */
    function showTab(key) {
      if (key === 'transcript') pane = 'transcript'; else { pane = 'side'; sideTab = key; }
      renderTabs();
      if (pane === 'transcript') markActive(audio.currentTime * 1000, true);
    }
    /** Opens the Details tab at one of its parts, and marks it for a moment. */
    function showDetail(id) {
      showTab('details');
      const part = document.getElementById(id);
      if (!part) return;
      part.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      part.classList.remove('flash');
      requestAnimationFrame(() => part.classList.add('flash'));
    }

    // -- player ------------------------------------------------------------------------
    function durationMs() {
      const d = audio.duration;
      return Number.isFinite(d) && d > 0 ? d * 1000 : (recInfo() ? recInfo().durationMs : 0);
    }

    function linkedNotes() {
      const r0 = rec();
      if (!r0) return [];
      return s().notes.filter((n) => n.recId === r0.id && n.offsetMs != null).sort((a, b) => a.offsetMs - b.offsetMs);
    }

    /** The stretches the transcript's review points at: sound without words, and words whose timing was estimated. */
    function flagged() {
      const quality = recInfo() && recInfo().quality;
      if (!quality) return [];
      const valid = (g) => g && Number.isFinite(g.s) && Number.isFinite(g.e) && g.s >= 0 && g.e >= g.s;
      const gaps = (Array.isArray(quality.gaps) ? quality.gaps : []).filter((g) => valid(g) && g.audible);
      const estimates = (Array.isArray((quality.alignment || {}).estimatedTiming) ? quality.alignment.estimatedTiming : []).filter(valid);
      return [...gaps.map((g) => ({ s: g.s, e: g.e, what: 'Untranscribed audio' })), ...estimates.map((g) => ({ s: g.s, e: g.e, what: 'Estimated word timing' }))];
    }

    function renderPlayer() {
      const box = $('#player', el);
      if (!box) return;
      const info = recInfo();
      if (!info.hasAudio) {
        audio.removeAttribute('src');
        box.innerHTML = out(html`<div class="player-row muted">${icon('alert')}<span>${phoneWords(pairingOn(INFO)).awaitedFile(rec().file)}</span></div>`);
        return;
      }
      const src = `/ui/api${base}/audio/${encodeURIComponent(rec().id)}`;
      if (audio.dataset.src !== src) {
        audio.pause();
        audio.dataset.src = src;
        audio.src = src;
        audio.load();
      }
      const total = durationMs() || 1;
      const at = (ms) => Math.min(100, (ms / total) * 100);
      hearing.show(info, `${sid}/${info.id}`);
      const hear = hearing.choices(info);
      const markers = linkedNotes().map((n) => html`<div class="seek-marker" data-note="${n.id}" style="left:${at(n.offsetMs)}%"></div>`);
      const flags = flagged().map((g) => html`<div class="seek-flag" data-review-ms="${g.s}" data-what="${g.what}" style="left:${at(g.s)}%;width:${Math.max(0, at(g.e) - at(g.s))}%"></div>`);
      // Where a slide came up: a thin cut through the track, as chapters are marked. (Its clicks
      // are worked out from where the pointer is, not by the mark: they are a few pixels apart.)
      const cuts = slideList().map((x, k) => html`<div class="seek-slide" data-slide="${k}" style="left:${at(x.t)}%" aria-hidden="true"></div>`);
      box.innerHTML = out(html`
        <div class="player-row">
          <button class="icon-btn" id="back" type="button" title="Back 10 s (the ← key: 5 s)" aria-label="Back 10 seconds">${icon('back')}</button>
          <button class="play-btn" id="play" type="button" title="Play or pause (Space)" aria-label="Play">${icon(audio.paused ? 'play' : 'pause')}</button>
          <button class="icon-btn" id="fwd" type="button" title="Forward 10 s (the → key: 5 s)" aria-label="Forward 10 seconds">${icon('fwd')}</button>
          <span class="time" id="time">00:00</span>
          <div class="seek" id="seek" role="slider" aria-label="Position" aria-valuemin="0" aria-valuemax="${Math.round(total / 1000)}" tabindex="0">
            <div class="seek-track"></div><div class="seek-fill"></div>${cuts}${markers}${flags}<div class="seek-thumb"></div>
            <div class="seek-hover" hidden><img class="seek-pic" alt="" hidden><span class="seek-said"></span></div>
          </div>
          <span class="time total">${fmtTime(total)}</span>
          <select class="select speed" id="speed" aria-label="Playback speed">
            ${[0.75, 1, 1.25, 1.5, 1.75, 2].map((v) => html`<option value="${v}" ${audio.playbackRate === v ? 'selected' : ''}>${v}×</option>`)}
          </select>
          ${hear.length ? html`<select class="select hear" id="hear" aria-label="What to hear" title="${hearing.why(info)}">
            <optgroup label="${hearing.why(info, true)}">
            ${hear.map(([v, label]) => html`<option value="${v}" ${hearing.current(info) === v ? 'selected' : ''}>${label}</option>`)}
            </optgroup>
          </select>` : ''}
          <label class="toggle follow" title="Follow the playback: keep the line being played in view"><input type="checkbox" id="follow" aria-label="Follow the playback" ${follow ? 'checked' : ''}>${icon('target')}<span>Follow</span></label>
        </div>`);
      $('#play', box).addEventListener('click', togglePlay);
      $('#back', box).addEventListener('click', () => seekBy(-10000));
      $('#fwd', box).addEventListener('click', () => seekBy(10000));
      $('#speed', box).addEventListener('change', (e) => { audio.playbackRate = Number(e.target.value); });
      if (hear.length) $('#hear', box).addEventListener('change', (e) => hearing.choose(e.target.value));
      $('#follow', box).addEventListener('change', (e) => setFollow(e.target.checked));
      bindSeek($('#seek', box));
      updateTime();
    }

    function bindSeek(bar) {
      const tip = $('.seek-hover', bar), pic = $('.seek-pic', tip), said = $('.seek-said', tip);
      const frac = (e) => { const r0 = bar.getBoundingClientRect(); return Math.min(1, Math.max(0, (e.clientX - r0.left) / r0.width)); };
      let dragging = false, near = null, fetched = false;
      /** The slide whose mark the pointer is on, if it is on one: within a few pixels of it, and
       * nearer to it than to the marks beside it. */
      const slideMarkAt = (e) => {
        const items = slideList(), total = durationMs();
        if (!items.length || !total) return -1;
        const r0 = bar.getBoundingClientRect(), x = e.clientX - r0.left, px = (k) => (items[k].t / total) * r0.width;
        const { i } = slideAt((x / r0.width) * total);
        let best = -1, gap = Infinity;
        for (const k of [i, i + 1]) if (k >= 0 && k < items.length && Math.abs(px(k) - x) < gap) { best = k; gap = Math.abs(px(best) - x); }
        if (best < 0) return -1;
        const room = Math.min(best > 0 ? px(best) - px(best - 1) : Infinity, best + 1 < items.length ? px(best + 1) - px(best) : Infinity);
        return gap <= Math.min(SLIDE_SNAP_PX, room / 3) ? best : -1;
      };
      const markNear = (k) => {
        if (near) near.classList.remove('near');
        near = k >= 0 ? bar.querySelector(`.seek-slide[data-slide="${k}"]`) : null;
        if (near) near.classList.add('near');
      };
      bar.addEventListener('pointerdown', (e) => {
        const m = e.target.closest('.seek-marker');
        if (m) { const n = s().notes.find((x) => x.id === m.dataset.note); if (n) playNote(n); return; }
        const flag = e.target.closest('.seek-flag');
        if (flag) { seekTo(Math.max(0, Number(flag.dataset.reviewMs)), true); return; }
        const k = slideMarkAt(e);
        if (k >= 0) { seekTo(slideList()[k].t, true); return; }
        dragging = true; bar.setPointerCapture(e.pointerId);
        seekTo(frac(e) * durationMs());
      });
      bar.addEventListener('pointerenter', (e) => {
        // The small pictures of the slides, fetched the first time the bar is pointed at, so
        // that running along it shows each at once: the one under the pointer first, alone (the
        // tip shows it as it arrives), then the others, nearest first, a few at a time.
        if (fetched) return;
        fetched = true;
        const items = slideList(), total = durationMs();
        if (!items.length || !total) return;
        const from = Math.max(0, slideAt(frac(e) * total).i);
        const order = items.map((_, k) => k).filter((k) => k !== from).sort((a, b) => Math.abs(a - from) - Math.abs(b - from));
        const loading = []; // (kept, so that none is dropped before it has loaded)
        const fetch = (k, then) => {
          const img = new Image();
          loading.push(img);
          img.onload = img.onerror = then;
          img.src = items[k].thumb;
        };
        const next = () => { if (order.length && bar.isConnected) fetch(order.shift(), next); };
        fetch(from, () => { for (let n = 0; n < SLIDE_THUMBS_AT_ONCE; n++) next(); });
      });
      bar.addEventListener('pointermove', (e) => {
        const f = frac(e);
        const ms = f * durationMs();
        if (dragging) seekTo(ms);
        const m = e.target.closest('.seek-marker');
        const note = m ? s().notes.find((x) => x.id === m.dataset.note) : null;
        const flag = e.target.closest('.seek-flag');
        // Elsewhere, the slide on screen at that moment; on a slide's mark, that slide from its start.
        const k = note || flag || dragging ? -1 : slideMarkAt(e);
        markNear(k);
        const items = slideList(), up = k >= 0 ? null : slideAt(ms);
        const slide = note || flag ? null : k >= 0 ? items[k] : up.up ? items[up.i] : null;
        const n = slide ? items.indexOf(slide) : -1;
        const when = note ? note.offsetMs : flag ? Number(flag.dataset.reviewMs) : k >= 0 ? slide.t : ms;
        said.innerHTML = out(html`${fmtTime(when)}${slide ? html`<span class="slide-tip"> · Slide ${n + 1}</span>` : ''}${note ? html`<span class="note-tip">${note.text.slice(0, 120)}</span>` : flag ? html`<span class="note-tip">${flag.dataset.what}</span>` : ''}`);
        if (slide) {
          if (pic.getAttribute('src') !== slide.thumb) { pic.style.aspectRatio = `${slide.width || 16} / ${slide.height || 9}`; pic.src = slide.thumb; }
          pic.alt = `Slide ${n + 1}`;
        }
        pic.hidden = !slide;
        tip.classList.toggle('has-pic', !!slide);
        tip.hidden = false;
        // Centred over the pointer, and kept inside the window where the bar runs to its edge.
        const r0 = bar.getBoundingClientRect(), half = tip.offsetWidth / 2;
        const x = Math.min(Math.max(e.clientX, half + 6), document.documentElement.clientWidth - half - 6);
        tip.style.left = `${x - r0.left}px`;
      });
      bar.addEventListener('pointerup', () => { dragging = false; });
      bar.addEventListener('pointerleave', () => { tip.hidden = true; markNear(-1); });
      bar.addEventListener('keydown', (e) => {
        if (e.key === 'ArrowLeft') { seekBy(-5000); e.preventDefault(); e.stopPropagation(); }
        if (e.key === 'ArrowRight') { seekBy(5000); e.preventDefault(); e.stopPropagation(); }
      });
    }

    function togglePlay() {
      if (!audio.src) return;
      if (audio.paused) audio.play().catch(() => toast('Press play to start the audio')); else audio.pause();
    }
    function seekTo(ms, play = false) {
      if (!audio.src) return;
      const apply = () => {
        audio.currentTime = Math.max(0, ms / 1000);
        updateTime();
        if (play) audio.play().catch(() => toast('Press play to start the audio'));
      };
      if (audio.readyState >= 1) apply(); else { pendingSeek = apply; }
    }
    function seekBy(delta) { seekTo(audio.currentTime * 1000 + delta); }
    function playNote(n) {
      const prev = linkedNotes().map((x) => x.offsetMs).filter((o) => o < n.offsetMs);
      seekTo(Math.max(n.offsetMs - LEAD_IN_MS, prev.length ? Math.max(...prev) : 0, 0), true);
    }

    function updateTime() {
      const box = $('#player', el);
      if (!box || !audio.src) return;
      const pos = audio.currentTime * 1000;
      if (sample && !audio.paused && pos >= sample.e) { stopSample(); return; } // a voice's sample has been heard
      const total = durationMs() || 1;
      const f = Math.min(1, pos / total);
      const fill = $('.seek-fill', box), thumb = $('.seek-thumb', box), time = $('#time', box), bar = $('#seek', box);
      if (fill) fill.style.width = `${f * 100}%`;
      if (thumb) thumb.style.left = `${f * 100}%`;
      if (time) time.textContent = fmtTime(pos);
      if (bar) { bar.setAttribute('aria-valuenow', String(Math.round(pos / 1000))); bar.setAttribute('aria-valuetext', `${fmtTime(pos)} of ${fmtTime(total)}`); }
      markActive(pos);
      markSlide(pos);
    }

    // -- slides: what was shared on the screen, in step with the audio ---------------------
    /** The slides found in the recording shown ({at, items}), or null where they haven't been
     * looked for. A slide is a recording's, as its transcript is. */
    const slideSet = () => (rec() && data.slides && data.slides[rec().id]) || null;
    const slideList = () => { const x = slideSet(); return x && Array.isArray(x.items) ? x.items : []; };
    /** The slide pictured at ``pos``: the last to have come up by then (``i``, -1 before the
     * first), and whether it is still up then or nothing has been shared since (``up``). */
    function slideAt(pos) {
      const items = slideList();
      let i = -1, lo = 0, hi = items.length - 1;
      while (lo <= hi) { const mid = (lo + hi) >> 1; if (items[mid].t <= pos + SLIDE_SLACK_MS) { i = mid; lo = mid + 1; } else hi = mid - 1; }
      return { i, up: i >= 0 && pos + SLIDE_SLACK_MS < items[i].end };
    }
    /** Whether a recording of the session has a kept picture to find slides in, and whether every
     * such one has had them looked for. */
    const keptPictures = () => s().recordings.filter((x) => data.who.screens[x.id] && data.who.screens[x.id].kept);
    const slidesFindable = () => keptPictures().length > 0;
    const slidesLookedFor = () => keptPictures().every((x) => data.slides && data.slides[x.id]);
    /** Whether the slides of a recording are being looked for (its own job, not another's). */
    const slidesBusy = (recId) => data.jobs.some((j) => j.kind === 'slides' && j.recordingId === recId && (j.status === 'queued' || j.status === 'running'));
    /** A slide's words for a screen reader: its number and, where they were read, its first words. */
    function slideAlt(k) {
      const x = slideList()[k], words = String((x && x.text) || '').split('\n').map((l) => l.trim()).filter(Boolean).join('. ');
      return `Slide ${k + 1} of ${slideList().length}${words ? `: ${words.length > 160 ? `${words.slice(0, 157)}…` : words}` : ''}`;
    }
    /** The shape of the panel's picture box for a recording's slides: the one most of the time is
     * spent on (each slide's width over its height, weighed by how long it was up: the shape at
     * the middle of that time), within reason. A shared screen that is tall, or very wide, or a
     * slide of another shape, is letterboxed in it. It doesn't change while the audio plays. */
    function slideShape(items) {
      const shaped = items.map((x) => ({ r: (x.width || 16) / (x.height || 9), w: Math.max(1, (x.end || 0) - (x.t || 0)) })).sort((a, b) => a.r - b.r);
      const half = shaped.reduce((sum, x) => sum + x.w, 0) / 2;
      let seen = 0, shape = shaped.length ? shaped[0].r : 16 / 9;
      for (const x of shaped) { seen += x.w; shape = x.r; if (seen >= half) break; }
      return Math.min(2.4, Math.max(1.25, shape));
    }
    /** The slide pictured and how (the key markSlide compares), and whether its words are open. */
    let slideShown = null, slideWords = false;

    /** The current slide, at the top of the panel beside the transcript: its picture (a click
     * enlarges it), which slide of how many, the way to the one before and after, its words, and
     * the fold. Only where the recording has slides. The box keeps one size while the audio
     * plays, so nothing round it moves: where nothing is shared at the moment, it shows the slide
     * shown last, faded, and says so; before the first, the first, faded, and when it comes up. */
    function renderSlide() {
      const box = $('#slide-now', el);
      if (!box) return;
      const items = slideList();
      slideShown = null;
      box.hidden = !items.length;
      $('#side', el).classList.toggle('has-slide', items.length > 0);
      if (!items.length) { box.innerHTML = ''; return; }
      const folded = slideFold.on, anyWords = items.some((x) => x.text && x.text.trim());
      // (The words go with the picture: folded away, they are too, and "Text" says so.)
      const wordsOpen = slideWords && !folded;
      box.classList.toggle('folded', folded);
      box.innerHTML = out(html`
        <div class="slide-head">
          <h3 class="slide-count" id="slide-count" aria-live="off"></h3>
          <span class="grow"></span>
          <button class="icon-btn sm" type="button" id="slide-prev" aria-label="The slide before" title="The slide before">${icon('left')}</button>
          <button class="icon-btn sm" type="button" id="slide-next" aria-label="The slide after" title="The slide after">${icon('right')}</button>
          ${anyWords ? html`<button class="slide-words-btn" type="button" id="slide-words-btn" aria-expanded="${wordsOpen ? 'true' : 'false'}" aria-controls="slide-words" title="The words read on the slide">Text</button>` : ''}
          <button class="icon-btn sm slide-fold" type="button" id="slide-fold" aria-expanded="${folded ? 'false' : 'true'}" aria-label="${folded ? 'Show the slide' : 'Fold the slide away'}" title="${folded ? 'Show the slide' : 'Fold the slide away'}">${icon(folded ? 'down' : 'up')}</button>
        </div>
        <button class="slide-pic" type="button" id="slide-pic" style="aspect-ratio: ${slideShape(items).toFixed(3)}" title="Enlarge the slide" ${folded ? 'hidden' : ''}>
          <img alt="" id="slide-img" decoding="async"><span class="slide-off" id="slide-off" hidden></span></button>
        ${anyWords ? html`<div class="slide-words" id="slide-words" role="region" aria-label="The words on the slide" tabindex="0" ${wordsOpen ? '' : 'hidden'}></div>` : ''}`);
      $('#slide-prev', box).addEventListener('click', () => stepSlide(-1));
      $('#slide-next', box).addEventListener('click', () => stepSlide(1));
      $('#slide-pic', box).addEventListener('click', () => { const { i } = slideAt(audio.currentTime * 1000); openSlide(Math.max(0, i)); });
      $('#slide-fold', box).addEventListener('click', () => {
        slideFold.set(!slideFold.on);
        renderSlide();
        const fold = $('#slide-fold', el);
        if (fold) fold.focus();
      });
      const wordsBtn = $('#slide-words-btn', box);
      if (wordsBtn) wordsBtn.addEventListener('click', () => {
        // Folded, "Text" shows the picture and the words; else it opens or closes the words.
        if (slideFold.on) { slideFold.set(false); slideWords = true; } else slideWords = !slideWords;
        renderSlide();
        const b = $('#slide-words-btn', el);
        if (b) b.focus();
      });
      markSlide(audio.src ? audio.currentTime * 1000 : 0);
    }

    /** Brings the current slide up to date with the playback: only where the slide pictured, or
     * whether it is up, has changed (the picture is swapped, nothing else is drawn again). Folded
     * away, the picture isn't fetched: it is set when the panel is unfolded (renderSlide). */
    function markSlide(pos) {
      const box = $('#slide-now', el), items = slideList();
      if (!box || box.hidden || !items.length) return;
      const { i, up } = slideAt(pos);
      const key = `${i}:${up}`;
      if (key === slideShown) return;
      slideShown = key;
      const k = Math.max(0, i), x = items[k], folded = box.classList.contains('folded');
      const img = $('#slide-img', box), off = $('#slide-off', box);
      const faded = !up;
      off.hidden = !faded;
      off.textContent = i < 0 ? `First slide at ${fmtTime(x.t)}` : faded ? 'Nothing shared now' : '';
      // (The picture's words are the button's name, as a screen reader says it: a click on it enlarges it.)
      img.alt = `${slideAlt(k)}${faded ? ` (${off.textContent.toLowerCase()})` : ''}`;
      if (!folded) {
        // (The picture shown stays until the next one has loaded: the browser swaps them then.)
        if (img.getAttribute('src') !== x.url) img.src = x.url;
        if (items[k + 1]) new Image().src = items[k + 1].url; // the next, ready for when it comes up
      }
      $('#slide-pic', box).classList.toggle('off', faded);
      $('#slide-count', box).textContent = i < 0 ? plural(items.length, 'slide') : `Slide ${i + 1} of ${items.length}`;
      $('#slide-prev', box).disabled = i < 0 || (up && i === 0);
      $('#slide-next', box).disabled = i >= items.length - 1;
      const words = $('#slide-words', box);
      if (words) {
        const text = i >= 0 ? String(x.text || '').trim() : '';
        words.textContent = text || (i < 0 ? 'No slide is up yet.' : 'No words were read on this slide.');
        words.classList.toggle('none', !text);
      }
    }

    /** Seeks the audio to the start of the slide before the one pictured, or after it. (Where
     * nothing is shared at the moment, the one before is the faded one pictured.) */
    function stepSlide(by) {
      const items = slideList();
      const { i, up } = slideAt(audio.currentTime * 1000);
      const k = by < 0 ? (up ? i - 1 : i) : i + 1;
      if (k < 0 || k >= items.length) return;
      seekTo(items[k].t);
    }

    /** A slide enlarged over the page: the arrow keys go through the slides (the audio stays
     * where it is until "Play from this slide"), Escape or a click beside it closes it. It holds
     * the slide's id, not its place or its element: the page may be drawn again under it (a
     * rename, a job that ends, the slides found again), and the slide is found again in what is
     * drawn then. */
    let slideView = null; // { box, id, said }
    const slideViewAt = () => (slideView ? slideList().findIndex((x) => x.id === slideView.id) : -1);
    function openSlide(k) {
      closeSlide(false);
      const box = document.createElement('div');
      box.className = 'slide-view';
      box.setAttribute('role', 'dialog');
      box.setAttribute('aria-modal', 'true');
      // What a step says to a screen reader: a polite word of its own, kept while the card is drawn anew.
      const said = document.createElement('div');
      said.className = 'sr-only';
      said.setAttribute('aria-live', 'polite');
      box.append(said);
      document.body.append(box);
      slideView = { box, id: null, said };
      box.addEventListener('click', (e) => {
        const b = e.target.closest('button'), at = slideViewAt();
        if (b && b.dataset.go) { stepView(Number(b.dataset.go)); return; }
        if (b && 'play' in b.dataset) { const x = slideList()[at]; closeSlide(); if (x) seekTo(x.t, true); return; }
        if (b && 'close' in b.dataset) { closeSlide(); return; }
        if (b && 'words' in b.dataset) { slideViewWords = !slideViewWords; showSlide(at, false); return; }
        if (!e.target.closest('.slide-view-card')) closeSlide();
      });
      showSlide(k, false);
      $('[data-close]', box).focus();
    }
    /** Goes to the slide before or after the one enlarged; closes the view if that slide is gone. */
    function stepView(by) {
      const at = slideViewAt();
      if (at < 0) { closeSlide(); return; }
      showSlide(at + by, true);
    }
    let slideViewWords = false;
    function showSlide(k, announce) {
      const items = slideList();
      if (!slideView || k < 0 || k >= items.length) return;
      slideView.id = items[k].id;
      const x = items[k], first = x.again != null ? items.find((y) => y.id === String(x.again)) : null;
      const text = String(x.text || '').trim();
      // The keyboard's place stays where it was (on the arrow it pressed, where that is still
      // there to press), though the card is drawn anew.
      const was = document.activeElement, inBox = slideView.box.contains(was);
      const place = !inBox ? null : was.dataset.go ? `[data-go="${was.dataset.go}"]` : was.dataset.words != null ? '[data-words]' : was.dataset.play != null ? '[data-play]' : '[data-close]';
      slideView.box.setAttribute('aria-label', `Slide ${k + 1} of ${items.length}`);
      const made = document.createElement('div');
      made.innerHTML = out(html`<div class="slide-view-card ${text && slideViewWords ? 'words' : ''}">
        <img src="${x.url}" alt="${slideAlt(k)}" style="--ar: ${((x.width || 16) / (x.height || 9)).toFixed(3)}">
        <div class="slide-view-bar">
          <button class="icon-btn" type="button" data-go="-1" aria-label="The slide before" title="The slide before (←)" ${k === 0 ? 'disabled' : ''}>${icon('left')}</button>
          <span class="slide-view-what"><strong>Slide ${k + 1} of ${items.length}</strong>
            <span class="muted">${fmtTime(x.t)}–${fmtTime(x.end)}${first ? ` · shown before at ${fmtTime(first.t)}` : ''}</span></span>
          <button class="icon-btn" type="button" data-go="1" aria-label="The slide after" title="The slide after (→)" ${k === items.length - 1 ? 'disabled' : ''}>${icon('right')}</button>
          <span class="grow"></span>
          ${text ? html`<button class="slide-words-btn" type="button" data-words aria-expanded="${slideViewWords ? 'true' : 'false'}" title="The words read on the slide">Text</button>` : ''}
          <button class="btn sm primary" type="button" data-play>${icon('play')}Play from this slide</button>
          <button class="icon-btn" type="button" data-close aria-label="Close" title="Close (Esc)">${icon('x')}</button>
        </div>
        ${text && slideViewWords ? html`<div class="slide-words slide-view-words" role="region" aria-label="The words on the slide" tabindex="0">${text}</div>` : ''}
      </div>`);
      const card = $('.slide-view-card', slideView.box);
      if (card) card.replaceWith(made.firstElementChild); else slideView.box.prepend(made.firstElementChild);
      if (announce) slideView.said.textContent = slideAlt(k);
      if (items[k + 1]) new Image().src = items[k + 1].url;
      if (place) ($(`${place}:not([disabled])`, slideView.box) || $('[data-close]', slideView.box)).focus();
    }
    /** Closes the enlarged slide, and puts the keyboard back on the panel's picture (``back``),
     * as it is drawn now; not where the page is being left, or the keyboard has gone elsewhere. */
    function closeSlide(back = true) {
      if (!slideView) return;
      const { box } = slideView;
      const inside = box.contains(document.activeElement) || document.activeElement === document.body;
      slideView = null;
      box.remove();
      const pic = $('#slide-pic', el);
      if (back && inside && pic && !pic.hidden) pic.focus({ preventScroll: true });
    }
    // While a slide is enlarged its keys are its own: those it takes (Escape, the arrows, Tab
    // kept inside it), and no other reaches the page's own (the player's, the transcript's, the
    // search's "/"), though each still does what the browser does with it (a button pressed,
    // the words scrolled). A key with Alt, Ctrl or Meta is left alone, as is one typed in a
    // field. (In the capture phase, so that it comes before the page's.)
    const onSlideKey = (e) => {
      if (!slideView || e.altKey || e.ctrlKey || e.metaKey || isTyping(e.target)) return;
      if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); closeSlide(); return; }
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        e.preventDefault(); e.stopImmediatePropagation();
        stepView(e.key === 'ArrowLeft' ? -1 : 1);
        return;
      }
      if (e.key === 'Tab') {
        // The keyboard stays in the enlarged slide while it is open.
        const all = $$('button:not([disabled]), [tabindex="0"]', slideView.box);
        if (!all.length) return;
        const at = all.indexOf(document.activeElement);
        if (e.shiftKey && at <= 0) { e.preventDefault(); all[all.length - 1].focus(); } else if (!e.shiftKey && at === all.length - 1) { e.preventDefault(); all[0].focus(); }
        return;
      }
      e.stopImmediatePropagation();
    };
    document.addEventListener('keydown', onSlideKey, true);

    // -- notes -------------------------------------------------------------------------
    /** A note's photo (a slide, say), if its file came with the session (via an imported backup). */
    function photoBlock(n) {
      const url = data.photos && data.photos[n.photo];
      if (!url) return html`<div class="photo-missing">${icon('image')}<span>Photo not on this computer (${n.photo})</span></div>`;
      return html`<a class="note-photo" href="${url}" target="_blank" rel="noopener" title="Open the photo"><img src="${url}" alt="${n.text || 'Photo'}" loading="lazy"></a>`;
    }

    function renderNotes() {
      const box = $('#notes', el);
      const sess = s();
      const recNum = (id) => sess.recordings.findIndex((x) => x.id === id) + 1;
      const ordered = [...sess.notes].sort((a, b) => key(a) - key(b) || a.createdAt - b.createdAt);
      function key(n) {
        const r0 = sess.recordings.find((x) => x.id === n.recId);
        return r0 && n.offsetMs != null ? r0.createdAt + n.offsetMs : n.createdAt;
      }
      if (!ordered.length) { box.innerHTML = '<div class="transcript-empty">No notes in this session.</div>'; return; }
      box.innerHTML = out(ordered.map((n) => {
        const linked = n.offsetMs != null && recNum(n.recId) > 0;
        const label = linked ? (sess.recordings.length > 1 ? `#${recNum(n.recId)} ${fmtTime(n.offsetMs)}` : fmtTime(n.offsetMs)) : '—';
        return html`<div class="note-item ${linked ? 'linked' : ''} ${n.photo ? 'has-photo' : ''}" data-note="${n.id}" title="${linked ? 'Play from just before this note' : 'Not linked to the audio'}">
          <span class="chip">${label}</span>
          <div>${n.photo ? photoBlock(n) : ''}${n.text ? html`<div class="note-text">${n.text}</div>` : ''}
            ${n.photoText ? html`<details class="photo-text"><summary>Text in the photo</summary><div>${n.photoText}</div></details>` : ''}
            ${linked ? '' : html`<div class="when">written ${fmtDateTime(n.createdAt)}</div>`}</div></div>`;
      }));
      $$('.note-item.linked', box).forEach((item) => item.addEventListener('click', (e) => {
        if (e.target.closest('a, details')) return; // opening a photo or its text isn't "play"
        const n = sess.notes.find((x) => x.id === item.dataset.note);
        const i = sess.recordings.findIndex((x) => x.id === n.recId);
        if (i !== recIdx) { recIdx = i; redraw(); }
        playNote(n);
      }));
      activeNote = null;
    }

    // -- summary: what the meeting was about, and what is to happen after it -------------
    /** The session's summary (the server's recap): a paragraph, the topics, the decisions, the
     * action items and the questions left open, written by the summary model and checked against
     * the transcript there. An item's owner, task and date are the model's reading, so each item
     * has the words it rests on, which a click plays. */
    const recapOf = () => data.recap || null;
    /** Whether the panel has a Summary tab: there is a summary, one is being written or failed to
     * be, or the summary model could write one. Without that model a session has no tab for it. */
    function summaryThere() {
      const rc = recapOf();
      return !!rc && (!!rc.text || !!rc.job || !!rc.error || (!!rc.available && !!rc.possible));
    }
    /** "Fri, Dec 11" for a day the server worked out ("2026-12-11"), with the year if it isn't this one. */
    function fmtDay(iso) {
      const [y, m, d] = String(iso).split('-').map(Number);
      if (!y || !m || !d) return '';
      return new Date(y, m - 1, d).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric', ...(y !== new Date().getFullYear() ? { year: 'numeric' } : {}) });
    }
    /** What the job writing the summary is doing: while it waits for the session's other jobs, and as it reads. */
    function recapJobHtml(job) {
      const run = job.status === 'running', done = Math.round((job.progress || 0) * 100);
      // (A queued job with a phase was put off, and says what it waits for: a GPU with room.)
      return html`<div class="recap-doing"><strong>${run ? job.phase || JOB_KINDS.recap : job.phase || 'Waiting to be written'}</strong>
        <span class="muted">${run ? ` · ${done}%` : job.phase ? '' : ' · after the other jobs of this session'}</span></div>
        <div class="progress ${run && done === 0 ? 'indet' : ''}"><div style="width:${run ? Math.max(done, 2) : 0}%"></div></div>`;
    }
    /** Brings the job's line up to date where the tab is drawn, without drawing the page again. */
    function renderRecapJob() {
      const job = recapOf() && recapOf().job;
      if (job) $$('.recap-job', el).forEach((box) => { box.innerHTML = out(recapJobHtml(job)); });
    }
    /** How an owner came to have the task, where it isn't that they said they would. */
    const HOW = { assigned: ['asked', 'Somebody else asked them to'], implied: ['implied', 'Implied, not said outright'] };

    /** The state of the summary, over each tab that shows it: being written (or waiting to be),
     * failed, or written before the transcript or its speakers last changed. */
    function recapState(rc) {
      if (rc.job) return html`<div class="recap-state recap-job">${recapJobHtml(rc.job)}</div>`;
      const again = rc.possible && may().edit; // (writing it again is for those who may change the session)
      if (rc.error) {
        return html`<div class="recap-state err">${icon('alert')}<div><strong>The summary couldn't be written.</strong> ${rc.error}</div>
          ${again ? html`<button class="btn sm" type="button" data-recap>${icon('refresh')}Try again</button>` : ''}</div>`;
      }
      if (rc.text && rc.stale) {
        return html`<div class="recap-state">${icon('info')}<div>Written before the transcript or its speakers last changed.</div>
          ${again ? html`<button class="btn sm" type="button" data-recap>${icon('refresh')}Summarize again</button>` : ''}</div>`;
      }
      return '';
    }
    /** Which model wrote the summary and when, what to make of it, and the way to write it again. */
    function recapFoot(rc) {
      const by = `Written by ${rc.modelName || 'the summary model'}${rc.at ? `, ${ago(rc.at)}` : ''}.`;
      return html`<div class="side-foot"><span class="small muted">${by} It is the model’s reading of the meeting: before relying on an item, check it against the words it rests on.${!rc.job && !rc.possible && rc.why ? ` ${rc.why}` : ''}</span>
        ${!rc.job && rc.possible && !rc.stale && may().edit ? html`<button class="btn sm" type="button" data-recap>${icon('refresh')}Summarize again</button>` : ''}</div>`;
    }

    function renderSummary() {
      const box = $('#tab-summary', el);
      if (!box) return;
      const rc = recapOf();
      if (!rc || !summaryThere()) { box.innerHTML = ''; return; }
      // A moment of the summary: its time, and a click plays from it and takes the transcript
      // there (``go``: on a narrow window, in the transcript's place). One the transcript doesn't
      // have (the model's time was wrong) has no time and no click.
      const row = (x) => (x.ms == null
        ? html`<li><div class="recap-item"><span class="chip">—</span><span>${x.text}</span></div></li>`
        : html`<li><button class="recap-item linked" type="button" data-seek="${x.ms}" data-rec="${x.recordingId}" data-go title="Play from ${x.time}"><span class="chip">${x.time}</span><span>${x.text}</span></button></li>`);
      const list = (title, items) => (items.length ? html`<div class="panel-head"><h3>${title}</h3><span class="muted small">${items.length}</span></div><ol class="recap-list">${items.map(row)}</ol>` : '');
      if (!rc.text) {
        // No summary yet: being written, failed (said above), or to be asked for.
        box.innerHTML = out(html`${recapState(rc)}
          ${rc.job ? html`<p class="recap-why">The summary, the topics, the decisions and the action items appear when it is done.</p>`
            : rc.error ? '' : html`<div class="recap-empty"><p>No summary of this session yet.</p>
              <p class="recap-why">The summary model reads the transcript on this computer for what the meeting was about, the decisions made, who is to do what, and the questions left open.</p>
              ${may().edit ? html`<button class="btn sm primary" type="button" data-recap>${icon('note')}Summarize</button>` : ''}</div>`}`);
        return;
      }
      // The action items have a tab of their own (Actions), beside this one.
      box.innerHTML = out(html`${recapState(rc)}
        <p class="recap-text">${rc.text}</p>
        ${list('Topics', rc.topics || [])}
        ${list('Decisions', rc.decisions || [])}
        ${list('Open questions', rc.questions || [])}
        ${(rc.actions || []).length ? '' : html`<p class="recap-why">No action items were found.</p>`}
        ${recapFoot(rc)}`);
    }

    // -- actions: what is to happen after the meeting, and who is to do it -------------------
    /** Whether the panel has an Actions tab: the summary has action items. */
    const actionsThere = () => { const rc = recapOf(); return !!rc && !!rc.text && (rc.actions || []).length > 0; };

    function renderActions() {
      const box = $('#tab-actions', el);
      if (!box) return;
      if (!actionsThere()) { box.innerHTML = ''; return; }
      const rc = recapOf();
      const { slots } = voiceColours();
      // An owner as a speaker is shown: their colour and name (a person named aloud who isn't one
      // of the voices has a hollow mark). The name is the voice's, so it follows a rename.
      const owner = (o) => html`<span class="owner" style="${colour(o.voice != null ? slots[o.voice] : 0)}" title="${o.name}: the model's reading of who is to do it"><span class="swatch ${o.voice == null || slots[o.voice] == null ? 'hollow' : ''}"></span>${o.name}</span>`;
      const action = (a) => {
        const how = a.owners.length ? HOW[a.how] : null;
        const meta = [
          a.owners.length ? html`<span class="owners">${a.owners.map(owner)}</span>` : '',
          a.due ? html`<span class="due" title="When it is due, as it was said">${icon('clock')}${a.due.said}${a.due.date ? `, ${fmtDay(a.due.date)}` : ''}</span>` : '',
          how ? html`<span class="how" title="${how[1]}">${how[0]}</span>` : '',
        ].filter(Boolean);
        const quote = !a.quote ? '' : a.ms == null ? html`<div class="quote"><q>${a.quote}</q></div>`
          : html`<button class="quote" type="button" data-seek="${a.ms}" data-rec="${a.recordingId}" title="Hear it, from ${a.time}">${icon('play')}<q>${a.quote}</q><span class="chip">${a.time}</span></button>`;
        // The tick at its left marks it as done, and takes that back: a person's word, kept with the item.
        // (Somebody who may only view the session sees the tick, and can't change it.)
        const tickWhy = !may().edit ? `${a.done ? `Marked as done ${ago(a.done)}. ` : ''}Only its owner, and people it is shared with as editors, mark items as done.`
          : a.done ? `Marked as done ${ago(a.done)}. Click to take that back.` : 'Mark as done';
        return html`<li class="action ${a.status === 'checked' ? '' : 'possible'} ${a.done ? 'done' : ''}">
          <button class="tick" type="button" role="checkbox" aria-checked="${a.done ? 'true' : 'false'}" data-done="${a.id}" aria-label="Done: ${a.task}" title="${tickWhy}" ${may().edit ? '' : 'disabled'}>${icon('check')}</button>
          <div class="action-body"><div class="action-task">${a.task}</div>
          ${meta.length ? html`<div class="action-meta">${meta}</div>` : ''}${quote}
          ${a.status !== 'checked' && a.note ? html`<div class="action-note">${a.note}</div>` : ''}</div></li>`;
      };
      // Those somebody is to do, then those only said to be needed, then, set apart, those the
      // transcript doesn't bear out; and last, out of the way, those marked as done.
      const acts = rc.actions.filter((a) => !a.done);
      const done = rc.actions.filter((a) => a.done);
      const owned = acts.filter((a) => a.status === 'checked' && a.owners.length);
      const nobody = acts.filter((a) => a.status === 'checked' && !a.owners.length);
      const possible = acts.filter((a) => a.status !== 'checked');
      const group = (items, head, why) => (items.length ? html`<div class="recap-sub">${head}<span class="muted"> · ${items.length}</span></div>${why ? html`<p class="recap-why">${why}</p>` : ''}<ol class="actions-list">${items.map(action)}</ol>` : '');
      box.innerHTML = out(html`${recapState(rc)}
        ${group(owned, 'With an owner')}
        ${group(nobody, 'Needed, nobody took it on')}
        ${group(possible, 'Possibly', 'The transcript doesn’t bear these out as the model read them: check them against what was said.')}
        ${acts.length ? '' : html`<p class="recap-why">Nothing left to do here: every item is marked as done.</p>`}
        ${group(done, 'Done')}
        ${recapFoot(rc)}`);
    }

    /** Marks an action item as done, or takes that back, and draws the tab again where it stands. */
    async function markDone(b) {
      const item = ((recapOf() || {}).actions || []).find((a) => a.id === b.dataset.done);
      if (!item) return;
      b.disabled = true;
      try {
        data = sharedAnswer(await api(`${base}/recap/actions/${encodeURIComponent(item.id)}`, { method: 'PUT', json: { done: !item.done } }), sid, base);
      } catch (e) { toast(e.message, 'err'); b.disabled = false; return; }
      lastSig = signature(data);
      const panels = $('#tab-panels', el);
      const y = panels ? panels.scrollTop : 0;
      renderActions();
      renderTabs();
      if (panels) panels.scrollTop = y;
    }

    /** Has the summary model write the session's summary (again): a job after the session's others. */
    async function writeRecap(b) {
      b.disabled = true;
      try {
        const res = await api(`${base}/recap`, { method: 'POST' });
        res.jobs.forEach((j) => wasActive.add(j.id));
        toast(JOB_KINDS.recap);
        await refresh(true);
      } catch (err) { toast(err.message, 'err'); if (b.isConnected) b.disabled = false; }
    }

    // -- a voice's sample: a few seconds of it, to tell who it is when naming it ----------
    const SAMPLE_MS = 8000; // the longest a sample plays
    /** Where a voice can be heard in the recording shown, best first: its turns (its lines one
     * after another), the longest first, each played for at most SAMPLE_MS. */
    function samplesOf(v) {
      const voices = (data.speakers && rec() && data.speakers[rec().id]) || [];
      const lines = segs(), turns = [];
      lines.forEach((seg, i) => {
        if (voices[i] !== v) return;
        const last = turns[turns.length - 1];
        if (last && last.to === i - 1) { last.to = i; last.e = seg.e; } else turns.push({ to: i, s: seg.s, e: seg.e });
      });
      return turns.filter((t) => t.e - t.s >= 1500).sort((a, b) => (b.e - b.s) - (a.e - a.s)).slice(0, 6)
        .map((t) => ({ s: Math.max(0, t.s - 100), e: Math.min(t.e + 300, t.s + SAMPLE_MS) }));
    }
    let sample = null; // the sample being played: { voice, e, back, wasPlaying }
    const heard = new Map(); // how many samples of each voice have been played: the next is another
    /** The button that plays a voice's sample, as it stands: none where the voice can't be heard here. */
    function sampleButton(v) {
      const n = audio.src ? samplesOf(v).length : 0;
      if (!n) return '';
      const on = sample && sample.voice === v;
      return html`<button class="btn sm" type="button" data-sample="${v}" title="${on ? 'Stop' : 'Play a few seconds of this voice'}">${icon(on ? 'pause' : 'play')}${on ? 'Stop' : !heard.get(v) ? 'Hear them' : n > 1 ? 'Hear another' : 'Hear again'}</button>`;
    }
    /** Brings the sample buttons up to date in place (the one clicked keeps its place and its focus). */
    const redrawSampleButtons = () => $$('[data-sample]', el).forEach((b) => {
      const now = document.createElement('div');
      now.innerHTML = out(sampleButton(Number(b.dataset.sample)));
      if (!now.firstElementChild) { b.remove(); return; }
      b.innerHTML = now.firstElementChild.innerHTML;
      b.title = now.firstElementChild.title;
    });
    /** Plays a few seconds of a voice (another moment of it each time), and then goes back to
     * where the playback was. The transcript doesn't follow it, so a name field stays in view. */
    function playSample(v) {
      if (sample && sample.voice === v) { stopSample(); return; }
      stopSample();
      const all = samplesOf(v);
      if (!all.length || !audio.src) return;
      const n = heard.get(v) || 0, at = all[n % all.length];
      heard.set(v, n + 1);
      sample = { voice: v, e: at.e, back: audio.currentTime * 1000, wasPlaying: !audio.paused };
      seekTo(at.s, true);
      redrawSampleButtons();
    }
    function stopSample() {
      if (!sample) return;
      const { back, wasPlaying } = sample;
      sample = null;
      audio.pause();
      seekTo(back, wasPlaying);
      redrawSampleButtons();
    }

    // -- speakers: who is who ----------------------------------------------------------
    const whoOf = (voice) => (data.who && data.who.voices[voice]) || { suggestions: [], evidence: [], speechMs: 0, aloneMs: 0 };
    /** The voices in the order they are numbered, and a colour for each: voices with one name are
     * one person, one colour. The eight colours go to the first eight people; the rest are grey. */
    function voiceColours() {
      const order = Object.keys(data.voiceNames || {}).map(Number).sort((a, b) => a - b);
      const slots = {}, people = new Map();
      for (const v of order) {
        const name = whoOf(v).name;
        const key = name ? `n:${oneName(name)}` : `v:${v}`;
        if (!people.has(key)) people.set(key, people.size < 8 ? people.size + 1 : 0);
        slots[v] = people.get(key);
      }
      return { order, slots };
    }
    const colour = (slot) => `--sp: var(--sp-${slot || 0})`;
    /** A voice's label without the room it is in: the room is said beside it. */
    const plainName = (v) => ((data.voiceNames || {})[v] || `voice ${v}`).replace(/ \(.*'s tile\)$/, '');
    /** The tile a voice shares with others (a room), by the name on it. */
    function roomOf(voice) {
      const room = (data.who.rooms || []).find((x) => x.voices.includes(voice));
      return room || null;
    }
    // -- a speaker's picture -----------------------------------------------------------------
    /** A voice's picture, as the server gives it (who.voices[v].picture): cut from the voice's own
     * tile on this meeting's screen, or the one the voice library keeps of the person the voice
     * stands for, remembered from another meeting; or none. The server alone decides who has one
     * (one rule for what a meeting shows and what the library keeps); the page only draws it.
     * A picture that couldn't be had on this page isn't drawn again here. */
    const facesFailed = new Set();
    /** Whether the server sent a picture for a voice, whether or not it could be had: the layout
     * (the transcript's wider margin, the Speakers tab's places) is decided by that, so that a
     * picture that fails doesn't move anything. */
    const facePromised = (v) => { const p = whoOf(v).picture; return !!(p && typeof p.url === 'string' && p.url); };
    /** Whether any voice of the session has a picture: only then has the transcript's margin room for them. */
    const anyFaces = () => Object.keys((data.who && data.who.voices) || {}).some(facePromised);
    function faceOf(v) {
      const p = whoOf(v).picture;
      return p && typeof p.url === 'string' && p.url && !facesFailed.has(p.url) ? p : null;
    }
    /** Where a picture comes from, as the page says it (it draws both alike). */
    const FACE_FROM = { screen: 'from this meeting’s screen', library: 'remembered from another meeting' };
    /** A picture's address asking for it ``w`` pixels wide: the server scales it down to that, never
     * up (a picture cut from a small tile is only so sharp). */
    const faceSized = (url, w) => (/[?&]w=\d+/.test(url) ? url.replace(/([?&]w=)\d+/, `$1${w}`) : `${url}${url.includes('?') ? '&' : '?'}w=${w}`);
    /** A voice's picture as the page draws it, in a place of its own size, fetched when it comes
     * into view (twice the size it is shown, for a screen of high density; one address for the
     * transcript and the Speakers tab). Pointed at, focused or tapped, it is shown larger over
     * the page. ``tab``: whether the Tab key stops at it (in the Speakers tab; in the transcript,
     * whose lines it doesn't stop at either, not). */
    const faceImg = (p, name, tab = false) => html`<button class="face-btn" type="button" tabindex="${tab ? '0' : '-1'}" data-face="${p.url}" data-face-name="${name}" data-face-from="${FACE_FROM[p.from] || ''}"
      aria-label="${name}’s picture${FACE_FROM[p.from] ? `, ${FACE_FROM[p.from]}` : ''}"><img class="face" src="${faceSized(p.url, FACE_FETCH_PX)}" alt="" loading="lazy" decoding="async" width="40" height="40"></button>`;
    // A picture that can't be had hides itself, and isn't drawn again on this page. (In the
    // capture phase: an image's error doesn't bubble.)
    const onFaceError = (e) => {
      const img = e.target;
      if (!(img instanceof HTMLImageElement) || !img.classList.contains('face')) return;
      const btn = img.closest('.face-btn'), url = btn ? btn.dataset.face : img.getAttribute('src');
      facesFailed.add(url);
      $$('.face-btn', el).forEach((x) => { if (x.dataset.face === url) { x.hidden = true; $('img', x).hidden = true; } });
    };
    el.addEventListener('error', onFaceError, true);

    /** The larger picture, over the page beside the small one: asked for only when wanted, shown
     * once it has arrived, no larger than it is (nor than FACE_BIG_PX), and nothing moves for it.
     * - The pointer resting on the small one shows it; the pointer leaving takes it away.
     * - A click (or a tap) shows it, and a second click takes it away, as does a click elsewhere.
     * - The keyboard reaching the small one shows it, and holds it open while it stays there
     *   (``held``): that is the only focus that does. Escape takes it away, before anything else.
     * - The page drawn again under it takes it away, or shows it again for the same picture
     *   where the pointer is still on it. */
    let faceBig = null, faceWait = 0, facePointer = null; // { box, from: the small picture's button, held, watch }
    function showFace(btn, held = false) {
      if (faceBig && faceBig.from === btn) { faceBig.held = faceBig.held || held; return; }
      hideFace();
      const box = document.createElement('div');
      box.className = 'face-big';
      box.setAttribute('aria-hidden', 'true'); // (the button's name says whose it is and where it is from)
      const img = new Image();
      img.alt = '';
      img.decoding = 'async';
      // (Drawn again under it, the small one goes: it is shown again for the same picture where the pointer still is.)
      const watch = new MutationObserver(() => { if (faceBig && faceBig.box === box && !btn.isConnected) faceRedrawn(btn.dataset.face); });
      watch.observe(el, { childList: true, subtree: true });
      faceBig = { box, from: btn, held, watch };
      img.onload = () => {
        if (!faceBig || faceBig.box !== box || !btn.isConnected) return;
        const side = Math.min(FACE_BIG_PX, img.naturalWidth);
        img.width = side; img.height = Math.round(side * (img.naturalHeight / img.naturalWidth));
        const said = document.createElement('div');
        said.className = 'face-big-said';
        said.textContent = btn.dataset.faceFrom ? `${btn.dataset.faceName}, ${btn.dataset.faceFrom}` : btn.dataset.faceName;
        // (The card is as wide as the picture, or a little wider for the words under a small one.)
        said.style.width = `${Math.max(side, FACE_SAID_PX)}px`;
        img.style.margin = '0 auto';
        box.append(img, said);
        document.body.append(box);
        placeFace();
      };
      img.src = faceSized(btn.dataset.face, FACE_BIG_FETCH_PX);
    }
    /** Puts the larger picture beside the small one, to its right (or its left, where the window
     * ends), inside the window; where the small one has been scrolled out of view, takes it away. */
    function placeFace() {
      if (!faceBig || !faceBig.box.isConnected) return;
      const { box, from } = faceBig, r0 = from.getBoundingClientRect();
      if (!from.isConnected || r0.bottom < 0 || r0.top > innerHeight || !r0.width) { hideFace(); return; }
      const w = box.offsetWidth, h = box.offsetHeight;
      const left = r0.right + 10 + w <= innerWidth - 8 ? r0.right + 10 : Math.max(8, r0.left - 10 - w);
      box.style.left = `${Math.round(left)}px`;
      box.style.top = `${Math.round(Math.min(Math.max(8, r0.top + r0.height / 2 - h / 2), innerHeight - h - 8))}px`;
    }
    function hideFace() {
      clearTimeout(faceWait);
      if (!faceBig) return;
      faceBig.watch.disconnect();
      faceBig.box.remove();
      faceBig = null;
    }
    function faceRedrawn(url) {
      hideFace();
      const at = facePointer && document.elementFromPoint(facePointer.x, facePointer.y);
      const btn = at && at.closest && at.closest('.face-btn');
      if (btn && btn.dataset.face === url && el.contains(btn)) showFace(btn);
    }
    const faceAt = (e) => (e.target instanceof Element ? e.target.closest('.face-btn') : null);
    const onFacePointer = (e) => { facePointer = e.pointerType === 'touch' ? null : { x: e.clientX, y: e.clientY }; };
    const onFaceOver = (e) => {
      const btn = faceAt(e);
      if (!btn || e.pointerType === 'touch') return;
      clearTimeout(faceWait);
      faceWait = setTimeout(() => showFace(btn), FACE_REST_MS);
    };
    const onFaceOut = (e) => {
      const btn = faceAt(e);
      if (!btn || btn.contains(e.relatedTarget)) return;
      clearTimeout(faceWait);
      if (faceBig && !faceBig.held) hideFace();
    };
    const onFaceFocus = (e) => { const btn = faceAt(e); if (btn && btn.matches(':focus-visible')) showFace(btn, true); };
    const onFaceBlur = (e) => { if (faceAt(e) && faceBig && faceBig.held) hideFace(); };
    const onFaceTap = (e) => {
      const btn = faceAt(e);
      if (!btn) { if (faceBig) hideFace(); return; }
      clearTimeout(faceWait);
      if (faceBig && faceBig.from === btn) hideFace(); else showFace(btn);
    };
    // (In the capture phase: the larger picture is over everything else, so Escape takes it away
    // alone, and not also the name field under it.)
    const onFaceKey = (e) => { if (e.key === 'Escape' && faceBig) { e.preventDefault(); e.stopImmediatePropagation(); hideFace(); } };
    document.addEventListener('pointermove', onFacePointer, { passive: true });
    el.addEventListener('pointerover', onFaceOver);
    el.addEventListener('pointerout', onFaceOut);
    el.addEventListener('focusin', onFaceFocus);
    el.addEventListener('focusout', onFaceBlur);
    document.addEventListener('click', onFaceTap, true);
    document.addEventListener('keydown', onFaceKey, true);
    // (Where the page, the transcript or the panel scrolls, the larger picture follows the small one, while that is in view.)
    window.addEventListener('scroll', placeFace, { passive: true });
    el.addEventListener('scroll', placeFace, { passive: true, capture: true });

    /** The small mark beside a name a machine gave: where it came from, and why on hover. */
    function sourceMark(w) {
      const src = NAME_SOURCES[w.source];
      if (!src || !src.icons) return '';
      return html`<span class="src" title="${src.words}${w.why ? `: ${w.why}` : ''}">${src.icons.map((i) => icon(i))}</span>`;
    }
    /** A claim's moments as cropped frames of the screen (click one to hear it). */
    function momentsHtml(claim) {
      const kept = data.who.screens[claim.recording] && data.who.screens[claim.recording].kept;
      if (!kept || !claim.moments || !claim.moments.length) return '';
      const frame = `/ui/api${base}/screen/${encodeURIComponent(claim.recording)}/frame`;
      return html`<div class="moments">${claim.moments.map((m) => html`<button type="button" class="moment" data-seek="${m.t}" data-rec="${claim.recording}" title="Play from ${fmtTime(m.t)}">
        <img src="${frame}?t=${m.t}&box=${m.box.join(',')}" alt="The screen at ${fmtTime(m.t)}" loading="lazy"><span>${fmtTime(m.t)}</span></button>`)}</div>`;
    }

    /** Who spoke how much (the server's figures): the rows, the people among them (a room's people
     * too), what is nobody's, and the totals; none for somebody not shown them (showsFigures). */
    function statRows() {
      const st = showsFigures(INFO) ? data.statistics : null;
      const rows = (st && Array.isArray(st.rows)) ? st.rows : [];
      const people = rows.flatMap((row) => (row.kind === 'room' ? row.people : row.kind === 'person' ? [row] : []));
      return { rows, people, nobody: rows.find((row) => row.kind === 'unattributed') || null, totals: st ? st.totals : null, onScreen: !!(st && st.onScreen) };
    }

    /** The model that tells voices apart by their sound, for the recording shown: its name,
     * whether it can be run on this recording for its speaker turns (and why not, where it
     * can't), whether it has been, and whether it is at work. The server says which
     * (who.tellVoices), with a picture or without; a server that doesn't say is taken to
     * offer it for recordings with a meeting's screen, as it did before it said. */
    function speakerEngine() {
      const model = data.who.speakerModel, info = recInfo();
      if (!model || !info) return null;
      const told = data.who.tellVoices, found = told && told.recordings ? told.recordings[info.id] : null;
      const scr = data.who.screens[info.id], heard = (data.who.turns || {})[info.id];
      return { name: model.name,
        can: found ? !!found.possible : !!scr && info.hasAudio,
        done: found ? !!found.done : !!heard || (!!info.transcriptSource && !info.speakersFrom && !!(data.speakers && data.speakers[info.id])),
        why: (found && typeof found.why === 'string' && found.why) || '',
        busy: data.jobs.some((j) => j.kind === 'speakers' && (j.status === 'queued' || j.status === 'running')) };
    }
    /** The button that has it tell the voices apart, and what it says while it does. Its words
     * are few, for the panel it stands in is narrow and a model's name can be long: the name is
     * in the sentence beside the button (and in what the button says when pointed at). */
    const tellVoices = (engine) => html`<button class="btn sm" type="button" data-tell-voices title="${engine.busy ? `${engine.name} is at work` : `With ${engine.name}`}" ${engine.busy ? 'disabled' : ''}>${icon('wave')}${
      engine.busy ? 'Telling the voices apart' : engine.done ? 'Tell them apart again' : 'Tell the voices apart'}</button>`;

    /** The names that wait for a person's word: a room whose person isn't known, and the names
     * a machine suggests without being sure. */
    function toConfirm() {
      const { order } = voiceColours();
      const rooms = (data.who.rooms || []).filter((x) => x.asked && x.voices.some((v) => order.includes(v)))
        .map((x) => ({ room: x, open: x.voices.filter((v) => order.includes(v) && whoOf(v).suggestions.some((c) => c.room)) })).filter((x) => x.open.length);
      const names = order.flatMap((v) => whoOf(v).suggestions.filter((c) => !c.room).map((c) => ({ voice: v, claim: c })));
      return [...rooms, ...names];
    }

    /** What "Remember this voice" would do for voice ``v`` named ``name``: whether it can be
     * done at all (``can``), what the hint beside it says, and what is said once it is done. The
     * voice's own speech (``keep``, as the server counts it) is kept as a print from
     * ``rememberSeconds`` up, which has it recognized from now on, and as a sample from
     * ``sampleSeconds``: a sample is added to what the voice library has of the person of that
     * name already, and the server has worked out where each person of the library would stand
     * then (``keep.after``: the seconds that would count, each meeting once, and whether they
     * would be recognized), so that the page says what the server will do. */
    function rememberPlan(v, name) {
      const w = whoOf(v), need = data.who.rememberSeconds, least = data.who.sampleSeconds || need;
      const has = w.keep ? w.keep.seconds : 0;
      const kept = 'Its voiceprint is kept with the settings on this computer, never with the recordings.';
      if (!w.keep) return { can: false, hint: 'This voice has no speech to itself here with its audio, so it can’t be remembered.' };
      if (has < least) return { can: false, hint: `Keeping a voice takes ${least} s of it speaking alone; this one has ${wholeSeconds(has)} s.` };
      const person = name ? (data.who.library || []).find((p) => oneName(p.name) === oneName(name)) : null;
      const called = person ? person.name : name;
      if (has >= need) {
        return { can: true, hint: `${called ? `${called} will be` : 'It will be'} recognized in other recordings from now on. ${kept}`, done: `${called}'s voice will be recognized from now on` };
      }
      const after = person && w.keep.after ? w.keep.after[person.id] : null;
      const total = after ? after.seconds : has;
      if (person && person.recognized && after && after.recognized) {
        return { can: true, hint: `Kept as a sample of ${wholeSeconds(has)} s, added to what the voice library has of ${called}, who is recognized already. ${kept}`, done: `A sample of ${called}'s voice is kept` };
      }
      if (after ? after.recognized : total >= need) {
        return { can: true, hint: `Kept as a sample of ${wholeSeconds(has)} s: with what the voice library has of ${called} already, that is ${wholeSeconds(total)} s of the ${need} s needed, so ${called} will be recognized in other recordings from now on. ${kept}`,
          done: `${called}'s voice will be recognized from now on` };
      }
      return { can: true, hint: `Kept as a sample: ${wholeSeconds(total)} s of the ${need} s ${called ? `needed before ${called} is` : 'needed to be'} recognized in other recordings. Samples from other meetings add up. ${kept}`,
        done: `A sample of ${called}'s voice is kept: ${wholeSeconds(total)} s of ${need} s` };
    }

    /** Whether confirming a name suggested for voice ``v`` also remembers the voice as how that
     * person sounds there: a suggestion across the band (``across``: the person's voice is known
     * only from the other band), by somebody who may confirm suggestions and remember voices (the
     * meeting's owner: ``match``, ``remember``), where the voice can be. */
    const remembersOnYes = (v, c) => !!(c && c.across && may().match && may().remember && data.who.voiceLibrary && rememberPlan(v, c.name).can);

    /** The field a voice's name is typed in, with what goes with it. Under a name in the
     * transcript it also offers the names suggested for the voice. */
    function nameForm(v, inTranscript) {
      const w = whoOf(v);
      const plan = rememberPlan(v, w.name || '');
      const can = data.who.voiceLibrary && plan.can;
      const hear = sampleButton(v);
      return html`<form class="voice-form" data-voice="${v}">
        <input class="input" name="name" list="known-people" value="${w.name || ''}" placeholder="Who is this?" maxlength="120" autocomplete="off" spellcheck="false" aria-label="Name of ${plainName(v)}">
        ${hear ? html`<div class="row wrap sample-row">${hear}<span class="hint">a few seconds of this voice, to tell who it is</span></div>` : ''}
        ${inTranscript && may().match ? w.suggestions.map((c) => html`<div class="guess">Suggested${c.across ? html` (${BAND_ON[c.band] || 'heard another way'})` : ''}: <button class="btn sm" type="button" data-accept="${v}" data-name="${c.name}" ${remembersOnYes(v, c) ? 'data-remember' : ''}>${icon('check')}${c.name}</button>
          <button class="btn sm ghost" type="button" data-reject="${v}" data-name="${c.name}">Not ${c.name}</button></div>`) : ''}
        ${data.who.voiceLibrary && may().remember ? html`<label class="toggle"><input type="checkbox" name="remember" ${can ? '' : 'disabled'}>Remember this voice, to recognize it in other recordings</label>
          <span class="hint remember-hint">${w.remembered ? 'This person is in the voice library. ' : ''}${plan.hint}</span>` : ''}
        ${!may().owner ? html`<span class="hint share-name-hint">A name given here is for this meeting alone: it is linked to nobody in its owner's voice library, and the name its owner gave the voice, if any, is kept under it and comes back if this one is taken back.</span>` : ''}
        <div class="row wrap">
          <button class="btn sm primary" type="submit">Save</button>
          ${mayTakeBack(w, may()) ? html`<button class="btn sm" type="button" data-clear="${v}" ${raw(w.via === 'share' ? 'title="A name given by somebody it is shared with: taken back, the voice has the name it had before"' : '')}>${w.via === 'share' ? 'Take back this name' : 'Clear'}</button>` : ''}
          <button class="btn sm ghost" type="button" data-cancel>Cancel</button>
        </div>
      </form>`;
    }

    function renderSpeakers() {
      const box = $('#tab-speakers', el);
      if (!box) return;
      const { order, slots } = voiceColours();
      const scr = rec() && data.who.screens[rec().id];
      const engine = speakerEngine();
      if (!order.length && !scr && !(engine && engine.can && may().rerun)) { box.innerHTML = ''; return; }
      const st = statRows();
      const statOf = (v) => st.people.find((p) => p.voices.includes(v)) || null;
      // Somebody the session is shared with to view it reads the names and hears the samples:
      // naming is for those who may change it, confirming names for its owner alone (``match``:
      // they go by the owner's voice library), and telling the voices apart for its owner and,
      // in a team's library, everybody on the team (``rerun``).
      const edit = may().edit, match = may().match, rerun = may().rerun;

      // Who spoke how much, as one bar over the list: the list's dots are its key.
      const inOrder = [...st.people].sort((a, b) => Math.min(...a.voices) - Math.min(...b.voices));
      const bar = inOrder.length ? html`<div class="share-bar" role="img" aria-label="Share of the speaking time: ${inOrder.map((p) => `${p.name} ${pct(p.share)}`).join(', ')}">
          ${inOrder.map((p) => html`<span style="${colour(slots[p.voices[0]])}; flex: ${Math.max(p.speechMs, 1)} 0 0" title="${p.name}: ${fmtSpan(p.speechMs)}, ${pct(p.share)}"></span>`)}
          ${st.nobody && st.nobody.speechMs ? html`<span style="${colour(0)}; flex: ${st.nobody.speechMs} 0 0" title="Not attributed: ${fmtSpan(st.nobody.speechMs)}, ${pct(st.nobody.share)}"></span>` : ''}</div>
        <div class="share-cap"><span>Share of the speaking time</span><span>${fmtSpan(st.totals.speechMs)} of speech</span></div>` : '';

      // The names that wait for an answer: one question each, its buttons, the reason one click off.
      const asks = (match ? toConfirm() : []).map((ask) => {
        if (ask.room) {
          const r0 = ask.room, claim = whoOf(ask.open[0]).suggestions.find((c) => c.room);
          const members = r0.voices.filter((v) => order.includes(v));
          return html`<div class="confirm">
            <div class="confirm-q">Which of them is ${r0.name}?</div>
            <div class="confirm-why">${['', 'One voice speaks', 'Two voices speak', 'Three voices speak'][members.length] || `${members.length} voices speak`} from ${r0.name}’s tile, so it is a room. The screen can't say which of them is ${r0.name}: you can, or a remembered voice.</div>
            <div class="row wrap">${ask.open.map((v) => html`<button class="btn sm" type="button" data-accept="${v}" data-name="${r0.name}" style="${colour(slots[v])}"><span class="swatch"></span>${plainName(v)}</button>`)}
              <button class="btn sm ghost" type="button" data-reject="${ask.open.join(',')}" data-name="${r0.name}">${ask.open.length > 2 ? 'None of them' : 'Neither'}</button></div>
            <details><summary>Why it asks</summary><div>The screen marks the tile; the voices at it were told apart by their sound.
              ${r0.sameSpeaker ? html` They never speak at once: if they are one person heard as several voices, pick one, then “Also ${r0.name}” on the others.` : ''}${claim ? momentsHtml(claim) : ''}</div></details>
          </div>`;
        }
        const v = ask.voice, c = ask.claim, src = NAME_SOURCES[c.source] || { words: '' };
        // A voice heard another way than its person is known (``across``): only ever asked about,
        // and the answer, yes, keeps it as how they sound that way.
        const keeps = remembersOnYes(v, c);
        return html`<div class="confirm ${c.conflict ? 'conflict' : ''}">
          <div class="confirm-q"><span class="swatch" style="${colour(slots[v])}; display: inline-block; margin-right: 7px"></span>Is ${plainName(v)} ${c.name}${c.across && c.band === 'narrow' ? ', on a phone line' : ''}?</div>
          <div class="confirm-why">${c.conflict ? html`<span class="badge warn">${icon('alert')}sources disagree</span> ` : ''}${c.across
            ? `Sounds like ${c.name} as ${c.name} sounds ${BAND_ON[c.against] || 'elsewhere'}; this voice came through ${BAND_HEARD[c.band] || 'another way'}, so it is only asked`
            : `${src.words.charAt(0).toUpperCase() + src.words.slice(1)}${c.strong ? '' : ', not sure enough to apply'}`}.${keeps ? ` Yes also keeps this voice in the voice library as how ${c.name} sounds ${BAND_ON[c.band] || 'here'}, so that ${c.name} is recognized that way from now on.` : ''}</div>
          <div class="row wrap"><button class="btn sm primary" type="button" data-accept="${v}" data-name="${c.name}" ${keeps ? 'data-remember' : ''}>${icon('check')}Yes</button>
            <button class="btn sm" type="button" data-reject="${v}" data-name="${c.name}">Not ${c.name}</button>${sampleButton(v)}</div>
          <details><summary>Why it asks</summary><div>${c.why}${c.note ? html` <span class="limit">${c.note}</span>` : ''}${momentsHtml(c)}</div></details>
        </div>`;
      });

      const seen = new Set();
      // Where any of them has a picture, each row's colour has a place of the picture's size, so
      // that the names line up; a picture that can't be had leaves the colour showing.
      const withFaces = order.some(facePromised);
      const mark = (v) => (!withFaces ? html`<span class="swatch"></span>`
        : html`<span class="face-slot"><span class="swatch"></span>${v != null && faceOf(v) ? faceImg(faceOf(v), plainName(v), true) : ''}</span>`);
      const row = (v) => {
        const w = whoOf(v), src = NAME_SOURCES[w.source], stat = statOf(v), room = roomOf(v);
        const machine = src && src.icons && w.source !== 'phone';
        const open = openRows.has(`v${v}`) || (naming === v && !namingAt);
        // A person heard as several voices has their share once, on the first of them.
        const first = stat && !seen.has(stat);
        if (stat) seen.add(stat);
        const nobody = !stat && st.nobody && st.nobody.voices.includes(v);
        const also = room && room.person != null && room.person !== v && !w.name;
        return html`<div class="voice ${open ? 'open' : ''}" data-voice="${v}" style="${colour(slots[v])}">
          <div class="voice-head">${mark(v)}
            ${edit ? html`<button class="who ${w.name ? '' : 'unnamed'}" type="button" data-name-voice="${v}" title="Click to ${w.name ? 'rename' : 'name'} this speaker">${plainName(v)}</button>`
              : html`<span class="who still ${w.name ? '' : 'unnamed'}">${plainName(v)}</span>`}${sourceMark(w)}
            ${room && !(w.name && oneName(w.name) === oneName(room.name)) ? html`<span class="room-tag" title="This voice is one of the room at ${room.name}’s tile in the call">in the room at ${room.name}’s tile</span>` : ''}
            ${w.profile && match ? html`<span class="room-tag sounded" title="${soundedDifferent(w.profile)}">sounded different</span>` : ''}
            <span class="grow"></span>
            ${stat ? html`<span class="share">${first ? pct(stat.share) : 'same person'}</span>` : nobody ? html`<span class="share" title="Written while no voice was heard">no voice heard</span>` : ''}
            <button class="icon-btn sm" type="button" data-expand="v${v}" aria-expanded="${open ? 'true' : 'false'}" aria-label="More about ${plainName(v)}">${icon('down')}</button></div>
          ${open ? html`<div class="voice-body">
            ${naming === v && !namingAt ? nameForm(v, false) : ''}
            ${src ? html`<div><strong>${sentence(nameSourceWords(w, may()))}</strong>${machine && w.why ? ` ${w.why}` : ''}</div>` : ''}
            ${w.profile && match ? html`<div class="sounded-different">${soundedDifferent(w.profile)}</div>` : ''}
            ${machine ? w.evidence.map((c) => momentsHtml(c)) : ''}
            ${room ? html`<div>At ${room.name}’s tile, which is a room: ${plural(room.voices.length, 'voice')} under one name.${also ? ` One of them is ${room.name}. If this voice is the same person, heard as a second voice:` : ''}</div>` : ''}
            ${nobody ? html`<div>These lines were written while no voice was heard: nobody the recording knows. Name the voice if you know who it is.</div>` : ''}
            ${stat ? html`<div class="figures">Spoke ${fmtSpan(stat.speechMs)} in ${plural(stat.turns, 'turn')} · ${nWords(stat.words)}${stat.wordsPerMinute != null ? ` · ${Math.round(stat.wordsPerMinute)} words a minute` : ''}</div>` : ''}
            <div class="row wrap">
              ${naming === v && !namingAt ? '' : html`${edit ? html`<button class="btn sm" type="button" data-name-voice="${v}">${icon('edit')}${w.name ? 'Rename' : 'Name'}</button>` : ''}${sampleButton(v)}`}
              ${also && match ? html`<button class="btn sm" type="button" data-accept="${v}" data-name="${room.name}">Also ${room.name}</button>` : ''}
              ${machine && match ? html`<button class="btn sm" type="button" data-reject="${v}" data-name="${w.name}">Not ${w.name}</button>` : ''}
            </div></div>` : ''}
        </div>`;
      };
      // Somebody the screen shows speaking whom the recording didn't hear.
      const unheard = ((scr && scr.missed) || []).map((m, k) => {
        const open = openRows.has(`m${k}`);
        const name = m.name || "A participant whose name couldn't be read";
        return html`<div class="voice unheard ${open ? 'open' : ''}">
          <div class="voice-head">${mark(null)}<span class="who">${name}</span><span class="badge warn">not in the recording</span><span class="grow"></span>
            <button class="icon-btn sm" type="button" data-expand="m${k}" aria-expanded="${open ? 'true' : 'false'}" aria-label="More about ${name}">${icon('down')}</button></div>
          ${open ? html`<div class="voice-body"><div>${missedWords(m)} If this is your own tile, your microphone was probably not captured by the recorder.</div>
            ${momentsHtml({ recording: rec().id, moments: m.moments })}</div>` : ''}
        </div>`;
      });
      const read = scr && scr.read;
      box.innerHTML = out(html`
        <datalist id="known-people">${(data.who.people || []).map((n) => html`<option value="${n}"></option>`)}</datalist>
        ${bar}
        ${asks.length ? html`<div class="panel-head"><h3>To confirm</h3><span class="muted small">${asks.length}</span></div>${asks}<div class="panel-head"><h3>Speakers</h3></div>` : ''}
        <div class="voices">${order.map(row)}${unheard}</div>
        ${order.length || unheard.length ? '' : html`<p class="muted small">No speakers are told apart in this recording yet.</p>`}
        ${engine && engine.can ? html`<div class="side-foot"><span class="small muted">${engine.busy ? `${engine.name} is listening for who speaks when.`
          : recInfo().speakersFrom === 'screen' ? `These speakers were told apart by the screen alone: people who share a tile are one speaker. ${engine.name} can tell them apart by their voices.`
            : engine.done ? `The voices were told apart by ${engine.name}.` : `${engine.name} can tell the voices apart by their sound.`}</span>${rerun ? tellVoices(engine) : ''}</div>` : ''}
        ${scr ? html`<div class="side-foot"><span class="small muted">${read && read.detector ? 'Names can come from the screen of this recorded call.' : read ? 'No meeting was found on this recording’s screen.' : 'This recording’s screen hasn’t been read yet.'}</span>
          <button class="link small" type="button" data-detail="d-screen">The screen${read && read.detector ? `: ${plural(read.tiles.length, 'tile')}` : ''}</button></div>` : ''}`);
    }

    // -- statistics: who spoke how much ------------------------------------------------
    function renderStats() {
      const box = $('#tab-stats', el);
      if (!box) return;
      const st = statRows();
      if (!st.people.length) { box.innerHTML = ''; return; }
      const { slots } = voiceColours();
      // Both bars of every row are on one scale: the largest share fills the width.
      const top = Math.max(...st.people.map((p) => Math.max(p.share, p.wordShare)), st.nobody ? Math.max(st.nobody.share, st.nobody.wordShare) : 0, 0.0001);
      const onTile = (row) => (st.onScreen && row.markedMs != null ? html`<span class="tile-time" title="How long their tile was marked as speaking on the screen">tile marked ${fmtSpan(row.markedMs)}</span>` : '');
      const bars = (row, name, slot, under) => html`<div class="stat" style="${colour(slot)}">
        <div class="stat-name"><span class="swatch"></span><span>${name}</span>${onTile(row)}</div>
        <div class="bar-row" title="${name}: ${fmtSpan(row.speechMs)} of speech, ${pct(row.share)} of it"><div class="bar-track"><div class="bar" style="width:${(row.share / top) * 100}%"></div></div><span class="fig"><b>${pct(row.share)}</b> · ${fmtSpan(row.speechMs)}</span></div>
        <div class="bar-row" title="${name}: ${nWords(row.words)}, ${pct(row.wordShare)} of them"><div class="bar-track"><div class="bar two" style="width:${(row.wordShare / top) * 100}%"></div></div><span class="fig"><b>${pct(row.wordShare)}</b> · ${nWords(row.words)}</span></div>
        <div class="stat-more">${under}</div></div>`;
      const more = (p) => [p.wordsPerMinute != null ? `${Math.round(p.wordsPerMinute)} words a minute` : null, p.turns != null ? plural(p.turns, 'turn') : null,
        p.longestTurnMs != null ? `longest turn ${fmtSpan(p.longestTurnMs)}` : null].filter(Boolean).join(' · ');
      const rows = st.rows.map((row) => {
        if (row.kind === 'person') return bars(row, row.name, slots[row.voices[0]], more(row));
        if (row.kind === 'room') {
          return html`<div class="stat-room"><div class="stat-name"><span>${row.name}’s tile</span><span class="badge">a room</span>${onTile(row)}</div>
            <div class="stat-more">${pct(row.share)} of the speaking · ${fmtSpan(row.speechMs)} · ${nWords(row.words)}</div>
            ${row.people.map((p) => bars(p, p.name, slots[p.voices[0]], more(p)))}</div>`;
        }
        if (row.kind === 'missed') {
          return html`<div class="stat"><div class="stat-name"><span class="swatch hollow"></span><span>${row.name || "A participant whose name couldn't be read"}</span><span class="badge warn">not in the recording</span></div>
            <div class="stat-more">Tile marked as speaking for ${fmtSpan(row.markedMs)}; no speech of theirs in the recording.</div></div>`;
        }
        return bars(row, `Not attributed${row.shownAs && row.shownAs.length ? ` (${row.shownAs.join(', ')} in the transcript)` : ''}`, 0,
          row.wordsPerMinute != null && row.words ? `${Math.round(row.wordsPerMinute)} words a minute · no voice is known for these` : 'no voice is known for these');
      });
      const t = st.totals;
      box.innerHTML = out(html`
        <div class="panel-head"><h3>Who spoke how much</h3></div>
        <dl class="kv totals"><dt>Length</dt><dd>${fmtSpan(t.lengthMs)}</dd><dt>Speech</dt><dd>${fmtSpan(t.speechMs)}</dd><dt>Silence</dt><dd>${fmtSpan(t.silenceMs)}</dd>
          <dt>At once</dt><dd title="The time more than one person was speaking">${fmtSpan(t.overlapMs)}</dd></dl>
        <div class="stats-key"><span><i></i>share of the speaking time</span><span><i class="two"></i>share of the words</span></div>
        ${rows}
        <p class="stat-foot small muted">A pause of up to a second in someone’s speech counts as theirs.${t.overlapMs ? ' Where people speak at once the time counts for each of them, so the shares are of all the speaking.' : ''}</p>
        ${overStats(st, slots)}`);
    }
    /** For each person: how often they started while someone else was in the middle of speaking,
     * what came of it and how loud they were, and how often someone else started while they were
     * (the server's figures, stats.py). Figures and nothing else: whether it was called for, the
     * words say, and each place is marked in the transcript with both people's. */
    function overStats(st, slots) {
      const to = data.statistics && data.statistics.talkOver;
      if (!to) return '';
      const people = st.people.filter((p) => p.talkOver);
      const louder = (o) => (o.measured ? `${o.louder} of ${o.measured}` : '–');
      const table = html`<table class="over-table">
        <thead><tr><th scope="col"><span class="sr-only">Who</span></th><th scope="col" title="Started while someone else was in the middle of speaking">Came in</th>
          <th scope="col" title="Of those, the one speaking stopped within 2 s and they went on">Other stopped</th>
          <th scope="col" title="Of those, they stopped within 2 s and the one speaking went on">They stopped</th>
          <th scope="col" title="Of those whose level could be measured, how often they were ${to.louderDb} dB or more above their own usual level">Louder</th>
          <th scope="col" title="Someone else started while they were in the middle of speaking">Came in on them</th></tr></thead>
        <tbody>${people.map((p) => html`<tr style="${colour(slots[p.voices[0]])}"><th scope="row"><span class="swatch"></span><span>${p.name}</span></th>
          <td>${p.talkOver.started}</td><td>${p.talkOver.took}</td><td>${p.talkOver.stopped}</td><td>${louder(p.talkOver)}</td><td>${p.talkOver.overThem}</td></tr>`)}</tbody></table>`;
      return html`<div class="over-stats" id="over-stats">
        <div class="panel-head"><h3>Starting while someone else speaks</h3>${to.places ? html`<span class="muted small" title="${plural(to.places, 'place')} in the transcript">${to.places}</span>` : ''}</div>
        ${to.places ? table : html`<p class="small muted">${st.totals.overlapMs ? 'Nobody started while someone else was in the middle of speaking.'
          : 'Nobody speaks at once in the speaker turns of this session, so where someone started while someone else was speaking can’t be told.'}</p>`}
        <p class="stat-foot small muted">Came in: started while someone else was in the middle of speaking, after they had begun and before
          the end of what they were saying; a “yeah” or “mm-hmm” isn’t counted. Each place is marked in the transcript with what both said.${
          to.places && !st.totals.overlapMs ? ' Nobody speaks at once in the speaker turns of this session, so only those who came in during a pause of under a second are counted.' : ''}
          Louder: ${to.louderDb} dB or more above their own usual level. That is measured from the one microphone, which hears both at once:
          it can’t tell someone coming in louder from the other getting louder too, and on open test meetings it was right about six times in ten.${
          to.pending ? ' The levels of this session are still being measured.' : ''}</p></div>`;
    }

    // -- details: what stands behind the page -------------------------------------------
    function renderDetails() {
      const box = $('#tab-details', el);
      if (!box) return;
      const info = recInfo();
      const parts = [];
      // Reading the screen and the slides again is a change to the session; deleting its picture,
      // and where its folder is on the server, are its owner's.
      const can = may();
      if (info) {
        const scr = data.who.screens[info.id];
        ((scr && scr.missed) || []).forEach((m, k) => parts.push(html`<div class="detail" id="d-missed-${k}"><h3>Not in the recording</h3>
          <p><strong>${m.name || "A participant whose name couldn't be read"}</strong> appears to have spoken${markedFor(m) ? ` for about ${fmtDuration(m.silentMs)}` : ''} (the tile was marked as speaking), but the recording has no sound from them.
            If this is your own tile, your microphone was probably not captured by the recorder.</p>
          ${momentsHtml({ recording: info.id, moments: m.moments })}</div>`));
        const lost = info.delivery;
        if (lost && lost.missing) {
          const places = Array.isArray(lost.places) ? lost.places.filter((p) => Array.isArray(p) && p.length === 2) : [];
          parts.push(html`<div class="detail" id="d-delivery"><h3>Missing sound</h3>
            <p>${lostWords(lost)}</p>
            <p>${lost.measuredBy === 'server' ? 'This recording was made before the Record page measured what reached it, so how much is missing comes from the clock alone.'
              : 'The browser didn\'t hand all of the sound to the page while it was recorded. Where pieces are missing the sound jumps, or falls silent for a moment, and is heard as clicks or crackle.'}
              The missing sound can't be got back; what was recorded is transcribed as it is.</p>
            ${places.length ? html`<p>Where it is silence in its place:</p><ul class="plain">${places.slice(0, 50).map(([at, ms]) => html`<li><button class="quality-jump" type="button" data-review-ms="${at}">${fmtTime(at)}</button> ${ms < 1000 ? `${ms} ms` : fmtDuration(ms)}</li>`)}</ul>
              ${places.length > 50 ? html`<p class="muted">And ${places.length - 50} more.</p>` : ''}` : ''}</div>`);
        }
        const quality = info.quality, warnings = quality && Array.isArray(quality.warnings) ? quality.warnings.filter((w) => w && typeof w.message === 'string') : [];
        if (warnings.length) {
          const marked = flagged();
          parts.push(html`<div class="detail" id="d-review"><h3>To review</h3>
            ${warnings.map((w) => html`<p>${w.message}</p>`)}
            ${marked.length ? html`<ul class="plain">${marked.map((g) => html`<li><button class="quality-jump" type="button" data-review-ms="${g.s}">${fmtTime(g.s)}–${fmtTime(g.e)}</button> ${g.what}</li>`)}</ul>` : ''}
            ${(quality.coverage && quality.coverage.gapsTruncated) || (quality.alignment && quality.alignment.truncated) ? html`<p>Only a limited set of intervals is shown. Review the rest of the recording too.</p>` : ''}</div>`);
        }
        const device = info.device ? ` on the ${info.device === 'cuda' ? 'GPU' : 'CPU'}` : '';
        const made = info.transcriptSource === 'live' ? html`<p><strong>${info.modelName}</strong> wrote this text while the recording was made: a preview until it is transcribed.</p>`
          : info.transcriptSource === 'desktop' || info.transcriptSource === 'phone-edited' ? html`<p><strong>${info.modelName}</strong> wrote the words${info.transcribedAt ? `, ${ago(info.transcribedAt)}` : ''}${device}.${info.edited ? ' Lines of it were corrected by hand.' : ''}</p>`
            : info.transcriptSource === 'phone' ? html`<p>The transcript is the phone’s own.</p>` : html`<p>${info.hasAudio ? 'Not transcribed yet.' : phoneWords(pairingOn(INFO)).awaited}</p>`;
        const fromScreen = info.speakersFrom === 'screen' ? html`<p><strong>Speakers told apart by the screen.</strong></p><ul>
          <li>Each line goes to whoever the meeting app marked as speaking when it was said, by the name on their tile; ${info.modelName} doesn't tell voices apart.</li>
          <li>The app marks the loudest source, which isn't always the person speaking, and is slow to move its mark: words where two people change over can be given to the wrong one.</li>
          <li>A tile that is a room with several people is one speaker here. ${speakerEngine() ? `${speakerEngine().name} separates them by their voices.` : 'A model that tells voices apart (Pandemonium, if it is set up) separates them.'}</li></ul>
          ${speakerEngine() && speakerEngine().can && can.rerun ? html`<div class="row wrap">${tellVoices(speakerEngine())}</div>` : ''}` : '';
        const fromVoices = info.speakersFrom && info.speakersFrom !== 'screen' ? html`<p><strong>${info.speakersName}</strong> told the speakers apart.</p><ul>
          <li>Each word was given to the voice ${info.speakersName} heard speaking then, and the lines were cut where the voice changes.</li>
          <li>Its voices are machine guesses: one person can be split into two voices or two merged into one, and where people talk at once the words go to one of them.</li></ul>` : '';
        const engine = speakerEngine();
        const notTold = engine && !engine.can && engine.why && info.transcriptSource && !(data.speakers && data.speakers[info.id])
          ? html`<p class="muted">${engine.name} hasn't told this recording's speakers apart. ${engine.why}</p>` : '';
        parts.push(html`<div class="detail" id="d-transcript"><h3>Transcript</h3>${made}${fromScreen}${fromVoices}${notTold}</div>`);
        const limits = data.limitations && data.limitations[info.id];
        if (Array.isArray(limits) && limits.length) parts.push(html`<div class="detail" id="d-limits"><h3>Limitations of ${info.modelName}</h3><ul>${limits.map((x) => html`<li>${x}</li>`)}</ul></div>`);
        if (scr) {
          const read = scr.read, size = scr.kept ? `${Math.max(1, Math.round(scr.kept.bytes / 1e6))} MB` : '';
          const busy = data.jobs.some((j) => j.kind === 'screen' && (j.status === 'queued' || j.status === 'running'));
          let body;
          if (!read) body = html`<p>A reduced copy of this recording's picture is kept (${size}). Its screen ${busy ? 'is being read' : "hasn't been read yet"}.</p>`;
          else if (!read.detector) body = html`<p>No meeting was found on the screen: nothing in the picture looks like a layout this can read (Google Meet's grid and Microsoft Teams' strip and gallery, in their dark themes, are the ones it knows).</p>`;
          else body = screenTiles(read);
          parts.push(html`<div class="detail" id="d-screen"><h3>The screen</h3>${body}
            <div class="row wrap">${scr.kept ? html`${can.rerun ? html`<button class="btn sm" type="button" id="read-screen" ${busy ? 'disabled' : ''}>${icon('refresh')}Read the screen again</button>` : ''}
              ${can.dropScreen ? html`<button class="btn sm danger" type="button" id="drop-screen">${icon('trash')}Delete the picture (${size})</button>` : ''}` : html`<span class="muted small">The picture itself has been deleted.</span>`}</div></div>`);
        }
        // What was shared on the screen: whether it has been looked for, what was found, and the
        // way to look (again) where the picture is kept. (Slides outlive the picture.)
        const found = data.slides && data.slides[info.id];
        if (found || (scr && scr.kept)) {
          const busy = slidesBusy(info.id), items = found && Array.isArray(found.items) ? found.items : [];
          const said = busy ? 'The slides are being looked for in this recording’s picture.'
            : !found ? 'Nothing shared on the screen has been looked for in this recording’s picture yet.'
              : items.length ? `${plural(items.length, 'slide')} shared on the screen, found ${found.at ? ago(found.at) : 'in its picture'}. They show on the seek bar and over the tabs here, in step with the audio.`
                : `Nothing shared was found on this recording’s screen${found.at ? ` (looked for ${ago(found.at)})` : ''}.`;
          parts.push(html`<div class="detail" id="d-slides"><h3>Slides</h3><p>${said}</p>
            ${scr && scr.kept && can.edit ? html`<div class="row wrap"><button class="btn sm" type="button" data-find-slides="${info.id}" ${busy ? 'disabled' : ''}>${icon(found ? 'refresh' : 'slide')}${found ? 'Find the slides again' : 'Find the slides'}</button></div>` : ''}</div>`);
        }
        parts.push(html`<div class="detail" id="d-recording"><h3>Recording</h3>
          <dl class="kv"><dt>File</dt><dd class="mono">${info.file}</dd><dt>Length</dt><dd>${fmtSpan(info.durationMs)}</dd>${can.folder ? html`<dt>Folder</dt><dd class="mono">${data.folder}</dd>` : ''}</dl></div>`);
      } else if (can.folder) {
        parts.push(html`<div class="detail"><h3>Session</h3><dl class="kv"><dt>Folder</dt><dd class="mono">${data.folder}</dd></dl></div>`);
      }
      box.innerHTML = out(parts);
    }

    /** Sends a change to who is who, and shows the session as it then is. */
    async function changeWho(method, path, json) {
      try {
        data = sharedAnswer(await api(`${base}${path}`, { method, json }), sid, base);
      } catch (e) { toast(e.message, 'err'); return false; }
      stopSample();
      naming = null; namingAt = null;
      lastSig = signature(data);
      redraw();
      return true;
    }
    /** Puts the name field away, wherever it is open. */
    function closeNaming() {
      if (naming == null) return false;
      stopSample();
      naming = null; namingAt = null;
      $$('.name-pop', el).forEach((p) => p.remove());
      renderSpeakers();
      return true;
    }
    /** Opens the field for a voice's name: under the name that was clicked in the transcript
     * (``anchor``), or in the voice's row of the Speakers tab. */
    function openNaming(voice, anchor) {
      closeNaming();
      naming = voice;
      if (anchor) {
        namingAt = anchor;
        const head = anchor.closest('.turn-head');
        head.insertAdjacentHTML('beforeend', out(html`<div class="name-pop" role="dialog" aria-label="Name this speaker">${nameForm(voice, true)}</div>`));
        const pop = $('.name-pop', head), input = $('input[name=name]', pop);
        pop.scrollIntoView({ block: 'nearest' });
        input.focus({ preventScroll: true }); input.select();
        return;
      }
      openRows.add(`v${voice}`);
      if (sideTab !== 'speakers' || pane !== 'side') showTab('speakers');
      renderSpeakers();
      const row = $(`#tab-speakers .voice[data-voice="${voice}"]`, el);
      const input = row && $('input[name=name]', row);
      if (row) row.scrollIntoView({ block: 'nearest' });
      if (input) { input.focus({ preventScroll: true }); input.select(); }
    }
    const onNamed = async (e) => {
      const f = e.target.closest('.voice-form');
      if (!f) return;
      e.preventDefault();
      const name = f.elements.name.value.replace(/\s+/g, ' ').trim();
      if (!name) { f.elements.name.focus(); return; }
      const remember = !!(f.elements.remember && f.elements.remember.checked);
      const plan = rememberPlan(f.dataset.voice, name);
      const before = whoOf(f.dataset.voice).profile;
      $$('button', f).forEach((b) => { b.disabled = true; });
      if (await changeWho('PUT', `/voices/${f.dataset.voice}`, { name, remember })) {
        toast(remember ? newWayOfSounding(f.dataset.voice, before) || plan.done || `${name}'s voice will be remembered` : 'Named');
      } else $$('button', f).forEach((b) => { b.disabled = false; });
    };
    /** What to say when remembering voice ``v`` has just kept it as another way its person
     * sounds (its ``profile`` is new: ``before`` was what the page had until then); '' if it didn't. */
    const newWayOfSounding = (v, before) => {
      const now = whoOf(v).profile;
      return now && !(before && before.profile === now.profile) ? soundedDifferent(now) : '';
    };
    /** As a name is typed, the hint beside "Remember this voice" says what it would do for that name. */
    const onNameTyped = (e) => {
      const f = e.target.closest('.voice-form');
      if (!f || e.target.name !== 'name') return;
      const hint = $('.remember-hint', f);
      if (hint) hint.textContent = rememberPlan(f.dataset.voice, e.target.value.replace(/\s+/g, ' ').trim()).hint;
    };
    /** Queues work on who is who (reading the screen, telling voices apart) and says so. */
    async function queue(b, path, said) {
      b.disabled = true;
      try {
        const res = await api(`${base}${path}`, { method: 'POST' });
        res.jobs.forEach((j) => wasActive.add(j.id));
        toast(said);
        await refresh(true);
        // Drawn again, the button says what its job is doing. Where the page had no need to be
        // drawn again the job is over already (or there was none), and the button is free.
        if (b.isConnected) b.disabled = atWork(data).length > 0;
      } catch (err) { toast(err.message, 'err'); b.disabled = false; }
    }
    /** Every click on the page that isn't bound where it is drawn: the tabs, the notices, who is
     * who, and the transcript's lines. */
    const onClick = async (e) => {
      const b = e.target.closest('button');
      if (b && el.contains(b)) {
        // What changes the session is for those who may change it: its controls aren't drawn for
        // anybody else, and this is the same rule wherever one is.
        const changes = b.dataset.nameVoice != null || b.dataset.clear != null || b.dataset.accept != null || b.dataset.reject != null || 'tellVoices' in b.dataset
          || 'recap' in b.dataset || b.dataset.done != null || b.id === 'read-screen' || 'findSlides' in b.dataset || 'openTranscribe' in b.dataset
          || b.classList.contains('edit-btn') || !!b.closest('.line-pop:not(.over-pop)');
        // And what would match its voices against its owner's voice library is the owner's alone
        // (``match``: a suggestion taken or turned down), but for running its jobs again, which in
        // a team's library everybody on the team does too (``rerun``), as is taking back a name
        // that wasn't given through a share (mayTakeBack).
        const matches = b.dataset.accept != null || b.dataset.reject != null;
        const reruns = 'tellVoices' in b.dataset || b.id === 'read-screen' || 'openTranscribe' in b.dataset;
        if ((changes && !may().edit) || (matches && !may().match) || (reruns && !may().rerun) || (b.dataset.clear != null && !mayTakeBack(whoOf(b.dataset.clear), may()))
          || (b.id === 'drop-screen' && !may().dropScreen)) return;
        if (b.classList.contains('tab')) { showTab(b.dataset.pane || b.dataset.side); return; }
        if (b.dataset.detail) { showDetail(b.dataset.detail); return; }
        if (b.classList.contains('notice-x')) { putAway.add(b.closest('.notice').dataset.notice); renderNotices(); return; }
        if (b.dataset.expand) {
          if (openRows.has(b.dataset.expand)) openRows.delete(b.dataset.expand); else openRows.add(b.dataset.expand);
          if (naming != null && !namingAt && b.dataset.expand === `v${naming}`) naming = null;
          renderSpeakers();
          return;
        }
        if (b.dataset.nameVoice) { if (!editing) openNaming(Number(b.dataset.nameVoice), b.closest('#transcript') ? b : null); return; }
        if (b.classList.contains('over-mark')) {
          const k = Number(b.dataset.over), info = recInfo();
          if (overOpen && overOpen.k === k && overOpen.rec === info.id) closeOverPop();
          else { overOpen = { rec: info.id, k }; drawOverPop(); }
          return;
        }
        if ('cancel' in b.dataset) { closeNaming(); return; }
        if (b.dataset.clear) {
          const back = whoOf(b.dataset.clear).via === 'share';
          if (await changeWho('DELETE', `/voices/${b.dataset.clear}`)) toast(back ? 'Name taken back' : 'Name cleared');
          return;
        }
        if (b.dataset.accept) {
          // One voice, or several the screen takes for one person heard as more. A voice suggested
          // across the band is remembered with it (``data-remember``: remembersOnYes).
          const remember = 'remember' in b.dataset, voices = b.dataset.accept.split(',');
          const before = voices.map((v) => whoOf(v).profile);
          for (const v of voices) if (!(await changeWho('POST', `/voices/${v}/suggestion`, { name: b.dataset.name, accept: true, ...(remember ? { remember: true } : {}) }))) return;
          const kept = remember ? voices.map((v, i) => newWayOfSounding(v, before[i])).find(Boolean) : '';
          toast(kept ? `Named ${b.dataset.name}. ${kept}` : remember ? `Named ${b.dataset.name}, and the voice is remembered` : `Named ${b.dataset.name}`);
          return;
        }
        if (b.dataset.reject) {
          // One voice, or every voice of a room ("none of them").
          for (const v of b.dataset.reject.split(',')) if (!(await changeWho('POST', `/voices/${v}/suggestion`, { name: b.dataset.name, accept: false }))) return;
          toast(`Not ${b.dataset.name}: it won't be offered again here`);
          return;
        }
        if ('tellVoices' in b.dataset) {
          // The voices are numbered afresh: what becomes of the lines given to somebody else is said first.
          const given = data.summary.recordings.reduce((n, x) => n + (x.speakersCorrected || 0), 0);
          if (given && !confirm(`Telling the voices apart again numbers them afresh. Of the ${plural(given, 'line')} you gave to somebody else, `
            + 'those given to a new speaker, to a name or a person, to a voice you named, or to a voice that is heard again stay theirs; those given to a voice nobody named that isn’t heard again go back to whoever the model hears. Continue?')) return;
          queue(b, '/speakers', 'Telling the voices apart');
          return;
        }
        if (onLineMenuClick(b)) return;
        if ('recap' in b.dataset) { writeRecap(b); return; }
        if (b.dataset.done) { markDone(b); return; }
        if (b.dataset.sample) { playSample(Number(b.dataset.sample)); return; }
        if (b.id === 'read-screen') { queue(b, '/who', 'Reading the screen again'); return; }
        if ('findSlides' in b.dataset) {
          // From a recording's Details, that recording's slides; from the page's menu, every recording's.
          const rid = b.dataset.findSlides;
          closeMenus();
          queue(b, rid ? `/slides?recording=${encodeURIComponent(rid)}` : '/slides', 'Finding the slides');
          return;
        }
        if (b.id === 'drop-screen') {
          if (!confirm("Delete the picture kept of this recording? The names read from it stay; it can't be read again, and the moments shown as evidence go.")) return;
          if (await changeWho('DELETE', `/screen/${encodeURIComponent(rec().id)}`)) toast('Picture deleted');
          return;
        }
        if (b.dataset.seek) {
          // A moment of the summary also takes the transcript there, following the playback;
          // a topic, a decision or a question (``go``) shows the transcript on a narrow window.
          const fromSummary = !!b.closest('#tab-summary, #tab-actions');
          if ('go' in b.dataset && pane === 'side') showTab('transcript');
          const i = s().recordings.findIndex((x) => x.id === b.dataset.rec);
          if (i >= 0 && i !== recIdx) { recIdx = i; redraw(); }
          seekTo(Math.max(0, Number(b.dataset.seek) - LINE_LEAD_MS), true);
          if (fromSummary) setTimeout(() => setFollow(true), 150);
          return;
        }
        if (b.dataset.reviewMs) { const ms = Number(b.dataset.reviewMs); if (Number.isFinite(ms)) seekTo(Math.max(0, ms), true); return; }
        if (b.id === 'now-pill') { setFollow(true); return; }
        if ('openTranscribe' in b.dataset) { const more = $('#more', el); if (more) { more.click(); const picker = $('#model', el); if (picker) picker.focus(); } e.stopPropagation(); return; }
        if (b.classList.contains('edit-btn')) {
          // A line's pencil opens its menu, and closes it again.
          const line = b.closest('.line');
          if (line && linePop && linePop.i === Number(line.dataset.i)) closeLineMenu(true);
          else if (line && !editing) openLineMenu(Number(line.dataset.i));
          return;
        }
        if (b.classList.contains('t')) {
          // A time in the margin: play from the line it stands beside.
          const line = (b.closest('.para') || b.closest('.turn')).querySelector('.line');
          if (line && !editing) seekTo(Math.max(0, segs()[Number(line.dataset.i)].s - LINE_LEAD_MS), true);
          return;
        }
        return;
      }
      const line = e.target.closest('#transcript .line');
      if (line && !editing && !e.target.closest('.name-pop, .line-pop')) {
        setHand(Number(line.dataset.i)); // (on a touch screen, how a line's pencil is had)
        seekTo(Math.max(0, segs()[Number(line.dataset.i)].s - LINE_LEAD_MS), true);
      }
    };
    /** A click anywhere else puts the name field under a name in the transcript away, and so does Escape. */
    // (By where the click was when it happened: what was clicked may have been drawn again since.)
    const onOutside = (e) => {
      const path = e.composedPath();
      if (naming != null && namingAt && !path.some((n) => n instanceof Element && n.matches('.name-pop, [data-name-voice]'))) closeNaming();
      if (linePop && !path.some((n) => n instanceof Element && n.matches('.line-pop, .edit-btn'))) closeLineMenu();
      if (overOpen && !path.some((n) => n instanceof Element && n.matches('.over-pop, .over-mark'))) closeOverPop();
    };
    const onEscape = (e) => {
      if (e.key === 'Escape' && overOpen) { e.preventDefault(); closeOverPop(); }
      else if (e.key === 'Escape' && naming != null && !editing) { e.preventDefault(); closeNaming(); }
      else if (e.key === 'Escape' && hand >= 0 && !editing && !linePop) setHand(-1); // the pencil shown on a touch screen put away
    };
    // (On the view and the document, which outlive this page: taken off again when the page is left.)
    el.addEventListener('submit', onNamed);
    el.addEventListener('input', onNameTyped);
    el.addEventListener('click', onClick);
    document.addEventListener('click', onOutside);
    document.addEventListener('keydown', onEscape);

    // -- notices -----------------------------------------------------------------------
    /** How much of a recording's sound is missing, in a sentence (info.delivery, streams.delivery on the server).
     * Less than half a second, which whole seconds would round to "0 s", is said as less than a
     * second: the most the page measured missing within a minute (worstMinuteMs) can carry a
     * recording over the rule while what it measured missing at the end is under half a second. */
    function lostWords(lost) {
      if (lost.measuredBy === 'server') {
        return `Its stream ran for ${fmtDuration(lost.ranMs)} and it holds ${fmtDuration(lost.heldMs)} of sound: the rest is missing, unless the recording was paused.`;
      }
      const much = lost.missingMs < 500 ? 'Less than a second' : `About ${fmtDuration(lost.missingMs)}`;
      return `${much} of the ${fmtDuration(lost.recordingMs)} recorded didn't reach the page that recorded it${lost.filledMs ? '; where the browser said so, it is silence here, so that the rest keeps its time' : ''}.`;
    }

    /** What to know about the transcript shown, a line each: the most pressing first, each with
     * the way to its detail, and without those somebody has put away. */
    function renderNotices() {
      const box = $('#notices', el);
      if (!box) return;
      const info = recInfo();
      const found = [];
      if (info) {
        const scr = data.who.screens[info.id];
        ((scr && scr.missed) || []).forEach((m, k) => found.push({ kind: 'warn', key: `missed:${sid}:${info.id}:${m.name || k}`, head: `${m.name || 'A participant'} is not in this recording.`,
          more: markedFor(m) ? `Marked as speaking for ${fmtDuration(m.silentMs)}, without sound.` : 'Marked as speaking on the screen, without sound.', link: 'Details', detail: `d-missed-${k}` }));
        const lost = info.delivery;
        if (lost && lost.missing) {
          // (One notice for the recording, put away once: not again each time the figure moves.)
          found.push({ kind: 'warn', key: `lost:${sid}:${info.id}`,
            head: lost.measuredBy === 'server' ? 'Part of this recording\'s sound may be missing.' : 'Part of this recording\'s sound is missing.',
            more: lostWords(lost), link: 'Details', detail: 'd-delivery' });
        }
        const quality = info.quality;
        if (quality && Array.isArray(quality.warnings) && quality.warnings.some((w) => w && typeof w.message === 'string')) {
          const marked = flagged(), gaps = marked.filter((g) => g.what === 'Untranscribed audio').length, estimates = marked.length - gaps;
          found.push({ kind: 'warn', key: `review:${sid}:${info.id}:${info.transcribedAt || ''}`,
            head: gaps ? `${plural(gaps, 'stretch')} ${gaps === 1 ? 'has' : 'have'} sound but no words.` : estimates ? `${plural(estimates, 'line')} ${estimates === 1 ? 'has' : 'have'} estimated word timing.` : 'This transcript has something to review.',
            more: gaps && estimates ? `${plural(estimates, 'line')} ${estimates === 1 ? 'has' : 'have'} estimated word timing.` : '', link: 'Review', detail: 'd-review' });
        }
        if (info.speakersFrom === 'screen') {
          found.push({ kind: 'info', key: 'by-screen', head: 'Speakers told apart by the screen alone.', more: 'A tile several people share is one speaker.', link: 'Details', detail: 'd-transcript',
            action: speakerEngine() && speakerEngine().can && may().rerun ? tellVoices(speakerEngine()) : '' });
        } else if (info.speakersFrom) {
          found.push({ kind: 'info', key: `voices:${info.speakersFrom}`, head: `Speakers by ${info.speakersName}.`, more: 'Its voices are machine guesses.', link: 'Details', detail: 'd-transcript' });
        }
        const limits = data.limitations && data.limitations[info.id];
        if (Array.isArray(limits) && limits.length) {
          found.push({ kind: 'info', key: `limits:${info.model}`, head: `Limitations of ${info.modelName}.`, more: `${plural(limits.length, 'thing')} to know.`, link: 'Read them', detail: 'd-limits' });
        }
      }
      const shown = found.filter((n) => !putAway.has(n.key));
      box.innerHTML = out(shown.length ? html`<div class="card notices" aria-label="About this transcript">${shown.map((n) => html`<div class="notice ${n.kind} ${n.action ? 'has-action' : ''}" data-notice="${n.key}">${icon(n.kind === 'warn' ? 'alert' : 'info')}
        <span class="notice-text"><strong>${n.head}</strong>${n.more ? html` <span class="notice-more">${n.more}</span>` : ''}</span>${n.action || ''}
        <button class="link" type="button" data-detail="${n.detail}">${n.link}</button>
        <button class="icon-btn sm notice-x" type="button" aria-label="Put this notice away" title="Put away (it stays under Details)">${icon('x')}</button></div>`)}</div>` : '');
    }

    // -- transcript --------------------------------------------------------------------
    function renderTranscript() {
      const box = $('#transcript', el);
      const label = $('#model-label', el);
      const info = recInfo();
      const lines = segs();
      activeLine = -1; activeEl = null;
      // Which model made the transcript, said beside the session's date; the rest is under Details.
      label.textContent = !info ? '' : info.transcriptSource === 'live' ? `${info.modelName}, a preview until it is transcribed`
        : info.transcriptSource === 'desktop' || info.transcriptSource === 'phone-edited' ? `${info.modelName}${MADE_OF[info.heard] ? ` · ${MADE_OF[info.heard]}` : ''}${info.transcribedAt ? ` · ${ago(info.transcribedAt)}` : ''}${info.edited ? ' · edited' : ''}`
          : info.transcriptSource === 'phone' ? 'Phone transcript' : '';
      $('#model-by', el).hidden = !label.textContent;
      renderNotices();
      if (!info) { box.innerHTML = '<div class="transcript-empty">This session has no recordings.</div>'; bindTranscribe(); return; }
      if (!lines.length) {
        const untouched = !data.summary.recordings.some((x) => x.transcriptSource);
        box.innerHTML = out(html`<div class="transcript-empty"><svg viewBox="0 0 24 24">${raw(ICONS.speech.replace(/<\/?svg[^>]*>/g, ''))}</svg>
          <div>${info.transcriptSource ? 'No words were recognized. Listen to the recording to check for missed speech.' : info.hasAudio ? 'Not transcribed yet.' : phoneWords(pairingOn(INFO)).awaited}</div>
          ${!info.transcriptSource && data.summary.lastError ? html`<div class="failed">The last attempt failed: ${data.summary.lastError}</div>` : ''}
          ${!info.transcriptSource && info.hasAudio && may().rerun ? (untouched ? transcribeForm(false) : html`<div><button class="btn primary" type="button" data-open-transcribe>${icon('wave')}Transcribe…</button></div>`) : ''}</div>`);
        bindTranscribe();
        return;
      }
      // Who spoke each line, where the recording has speaker turns: once a turn, not on every line.
      const voices = (data.speakers && data.speakers[info.id]) || [];
      // Where someone came in while someone else was speaking: a mark before the line they came in with.
      const cameIn = new Map();
      overMarks().forEach((m, k) => { if (!cameIn.has(m.line)) cameIn.set(m.line, []); cameIn.get(m.line).push(k); });
      const fixed = (data.corrected && data.corrected[info.id]) || {}; // the lines a person gave to somebody else
      const names = data.voiceNames || {};
      const { slots } = voiceColours();
      const personOf = (v) => (v == null || !names[v] ? null : whoOf(v).name ? `n:${oneName(whoOf(v).name)}` : `v:${v}`);
      const time = (seg) => html`<button class="t" type="button" tabindex="-1" title="Play from ${fmtTime(seg.s)}">${fmtTime(seg.s)}</button>`;
      // Somebody who may only view it reads the names, and has no pencil on the lines; an editor's
      // pencil corrects the words, and who said a line is its owner's to say (``match``).
      const edit = may().edit, match = may().match;
      const pencil = edit ? html`<button class="edit-btn" type="button" title="${match ? 'Correct this line, or who said it' : 'Correct this line'}" aria-label="Change this line" aria-haspopup="menu">${icon('edit')}</button>` : '';
      const parts = [];
      const asked = new Set(); // the voices whose suggested name has been pointed out: once, where the voice first speaks
      let turn, paraStart = 0, paraLines = 0, lastEnd = 0;
      lines.forEach((seg, i) => {
        const v = voices[i], person = personOf(v);
        if (i === 0 || person !== turn) {
          if (i) parts.push(raw('</p></section>'));
          turn = person;
          if (person == null) {
            parts.push(raw('<section class="turn plain">'), voices.some((x) => x != null) ? html`<div class="turn-head">${time(seg)}<span class="nobody" title="No voice is known for these words">not attributed</span></div>${raw('<p class="para">')}` : html`${raw('<p class="para">')}${time(seg)}`);
          } else {
            const w = whoOf(v), room = roomOf(v), face = faceOf(v);
            // (Their picture stands in the margin, over the top of their colour's rail: the names
            // of turns with a picture and without one line up. The name stands alone: the room a
            // voice is in, said beside it, read as if it were the speaker; the Speakers tab says it.)
            parts.push(html`<section class="turn ${face ? 'has-face' : ''}" style="${colour(slots[v])}"><div class="turn-head">${face ? faceImg(face, plainName(v)) : ''}${time(seg)}
              ${edit ? html`<button class="who ${w.name ? '' : 'unnamed'}" type="button" tabindex="-1" data-name-voice="${v}" title="Click to ${w.name ? 'rename' : 'name'} this speaker">${plainName(v)}</button>`
                : html`<span class="who still ${w.name ? '' : 'unnamed'}">${plainName(v)}</span>`}${sourceMark(w)}
              ${match && !w.name && !asked.has(v) && w.suggestions.some((c) => !c.room) ? html`<button class="ask" type="button" tabindex="-1" data-name-voice="${v}" title="${w.suggestions.find((c) => !c.room).name}? Click to confirm." aria-label="A name is suggested for ${plainName(v)}">?</button>` : ''}</div>`, raw('<p class="para">'));
            asked.add(v);
          }
          paraStart = seg.s; paraLines = 0;
        } else if (seg.s - lastEnd >= PARA_PAUSE_MS || paraLines >= PARA_LINES || seg.s - paraStart >= PARA_MS) {
          parts.push(raw('</p><p class="para">'), time(seg));
          paraStart = seg.s; paraLines = 0;
        }
        const was = String(i) in fixed ? fixed[String(i)] : undefined;
        const said = was === undefined ? fmtTime(seg.s) : `${fmtTime(seg.s)} · ${v != null ? plainName(v) : 'nobody'}, as you said (the machine had ${was != null ? plainName(was) : 'nobody'})`;
        for (const k of cameIn.get(i) || []) parts.push(overMark(k));
        parts.push(html`<span class="line ${i === hand ? 'hand' : ''} ${was === undefined ? '' : 'said'}" data-i="${i}" title="${said}"><span class="line-text">${seg.t}</span>${pencil}</span> `);
        paraLines += 1;
        lastEnd = seg.e;
      });
      parts.push(raw('</p></section>'));
      box.classList.toggle('with-faces', anyFaces());
      box.innerHTML = out(parts);
      // A turn with lines a person gave to its speaker says so, quietly, beside the name.
      $$('.turn', box).forEach((t) => {
        const n = $$('.line.said', t).length, head = $('.turn-head', t);
        if (n && head) head.insertAdjacentHTML('beforeend', out(html`<span class="said-tag" title="${n === 1 ? 'A line of this turn was' : `${n} lines of this turn were`} given to this speaker by hand">corrected</span>`));
      });
      box.ondblclick = (e) => {
        const line = e.target.closest('.line');
        if (line && e.target.closest('.line-text') && !editing && may().edit) startEdit(line, Number(line.dataset.i));
      };
      box.onpointermove = onLinePointer;
      box.onpointerleave = (e) => { if (e.pointerType !== 'touch') leaveLines(); };
      box.oncontextmenu = (e) => {
        // A right click on a line opens its menu where it is, unless words are picked out to copy
        // (or the person may only view it: the browser's own menu, then).
        const line = e.target.closest('.line');
        if (!line || editing || !may().edit || e.target.closest('.line-pop') || String(getSelection()).trim()) return;
        e.preventDefault();
        openLineMenu(Number(line.dataset.i));
      };
      bindTranscribe();
      markActive(audio.currentTime * 1000, true);
      if (overOpen) drawOverPop();
    }

    // -- where someone came in while someone else was speaking (talkover.py on the server) ----
    let overOpen = null; // the place whose words are shown: {rec, k}
    /** The places of the recording shown, each with both people's words (the server's ``talkover``);
     * none for somebody not shown how much each person spoke (showsFigures). */
    const overMarks = () => { const info = recInfo(); return (showsFigures(INFO) && info && (data.talkover || {})[info.id]) || []; };
    const secs = (ms) => (ms < 9950 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms / 1000)} s`);
    /** The mark before the line someone came in with: whom they came in on. */
    function overMark(k) {
      const m = overMarks()[k];
      return html`<button class="over-mark" type="button" data-over="${k}" aria-haspopup="dialog" aria-expanded="false"
        title="${fmtTime(m.s)} · ${plainName(m.by)} started while ${plainName(m.over)} was speaking: what both said">${icon('overlap')}<span>while ${plainName(m.over)} spoke</span></button>`;
    }
    /** What came of it, in words: who stopped, and how soon. */
    function overOutcome(m) {
      const by = plainName(m.by), over = plainName(m.over);
      if (m.outcome === 'took') return `${over} stopped ${secs(m.aEnd - m.s)} after ${by} came in, and ${by} went on.`;
      if (m.outcome === 'tried') return `${by} stopped ${secs(m.bEnd - m.s)} after coming in, and ${over} went on.`;
      return Math.min(m.aEnd, m.bEnd) - m.s > 2000 ? `Both went on speaking for more than 2 s.` : 'Both stopped within a second of each other.';
    }
    /** How loud the one who came in was, against their own usual level. */
    function overLevel(m) {
      if (m.usualDb == null) return '';
      const by = plainName(m.by), db = Math.round(Math.abs(m.usualDb));
      return db === 0 ? ` ${by} spoke at their usual level.` : ` ${by} spoke ${db} dB ${m.usualDb > 0 ? 'above' : 'below'} their usual level.`;
    }
    function overPop(m) {
      const { slots } = voiceColours();
      return html`<div class="line-pop over-pop" role="dialog" aria-label="${plainName(m.by)} started while ${plainName(m.over)} was speaking">
        <div class="pop-head">${fmtTime(m.s)} · ${plainName(m.by)} started while ${plainName(m.over)} was speaking</div>
        <div class="over-said" style="${colour(slots[m.over])}"><span class="over-who"><span class="swatch"></span>${plainName(m.over)}</span>
          <span class="over-words">…${m.overBefore} ${raw('<span class="came-in" title="Here the other came in"></span>')} ${m.overAfter}…</span></div>
        <div class="over-said" style="${colour(slots[m.by])}"><span class="over-who"><span class="swatch"></span>${plainName(m.by)}</span>
          <span class="over-words">${m.byWords}…</span></div>
        <p class="over-what">${overOutcome(m)}${overLevel(m)}</p>
        <button type="button" data-seek="${Math.max(0, m.s - 2000)}" data-rec="${recInfo().id}">${icon('play')}<span>Play from just before</span></button>
      </div>`;
    }
    function drawOverPop() {
      $$('.over-pop', el).forEach((p) => p.remove());
      $$('#transcript .over-mark[aria-expanded="true"]', el).forEach((x) => x.setAttribute('aria-expanded', 'false'));
      const info = recInfo();
      const b = overOpen && info && overOpen.rec === info.id ? $(`#transcript .over-mark[data-over="${overOpen.k}"]`, el) : null;
      const turn = b && b.closest('.turn'), m = b && overMarks()[overOpen.k];
      if (!turn || !m) { overOpen = null; return; }
      const made = document.createElement('div');
      made.innerHTML = out(overPop(m));
      const pop = made.firstElementChild;
      turn.appendChild(pop);
      b.setAttribute('aria-expanded', 'true');
      const r = b.getBoundingClientRect(), t = turn.getBoundingClientRect();
      pop.style.top = `${Math.round(r.bottom - t.top + 4)}px`;
      pop.style.left = `${Math.round(Math.min(Math.max(0, r.left - t.left), Math.max(0, t.width - pop.offsetWidth)))}px`;
      pop.style.right = 'auto';
      pop.scrollIntoView({ block: 'nearest' });
    }
    function closeOverPop() {
      if (!overOpen) return false;
      overOpen = null;
      $$('.over-pop', el).forEach((p) => p.remove());
      $$('#transcript .over-mark[aria-expanded="true"]', el).forEach((x) => x.setAttribute('aria-expanded', 'false'));
      return true;
    }

    /** Takes a line's words apart, so the one being said can be marked, or puts them back together. */
    function words(line, apart) {
      const text = line && $('.line-text', line), seg = line && segs()[Number(line.dataset.i)];
      if (!text || !seg) return null;
      if (!apart) { if (text.dataset.apart) { text.textContent = seg.t; delete text.dataset.apart; } return null; }
      const said = seg.t.trim() ? seg.t.trim().split(' ') : [];
      if (!Array.isArray(seg.w) || seg.w.length !== said.length || !said.length) return null;
      if (!text.dataset.apart) { text.innerHTML = said.map((w) => `<span class="w">${esc(w)}</span>`).join(' '); text.dataset.apart = '1'; }
      return text.children;
    }

    function startEdit(line, i) {
      closeNaming();
      words(line, false);
      const textEl = $('.line-text', line);
      const before = textEl.textContent;
      editing = true;
      textEl.contentEditable = 'true';
      textEl.focus();
      const range = document.createRange();
      range.selectNodeContents(textEl);
      range.collapse(false);
      const sel = getSelection(); sel.removeAllRanges(); sel.addRange(range);
      const finish = async (save) => {
        textEl.contentEditable = 'false';
        textEl.removeEventListener('keydown', onKey);
        textEl.removeEventListener('blur', onBlur);
        const t = textEl.textContent.replace(/\s+/g, ' ').trim();
        if (!save || t === before || !t) { textEl.textContent = before; editing = false; return; }
        try {
          const seg = segs()[i];
          const res = await api(`${base}/recordings/${encodeURIComponent(rec().id)}/transcript/${i}`, { method: 'PATCH', json: { text: t, s: seg.s } });
          seg.t = res.segment.t;
          delete seg.w; delete seg.we; // a corrected line has no word timing any more
          line.classList.add('edited');
          toast('Line saved');
        } catch (e) { textEl.textContent = before; toast(e.message, 'err'); }
        editing = false;
        refresh(true);
      };
      const onKey = (e) => {
        if (e.key === 'Enter') { e.preventDefault(); finish(true); }
        if (e.key === 'Escape') { e.preventDefault(); finish(false); }
        e.stopPropagation();
      };
      const onBlur = () => finish(true);
      textEl.addEventListener('keydown', onKey);
      textEl.addEventListener('blur', onBlur);
    }

    // -- a line's controls -------------------------------------------------------------
    // A line's pencil stands in the margin beside the row where the line ends, and is shown for
    // the line "in hand": the one the pointer is on, the one last tapped or clicked (a touch
    // screen has no pointer that hovers), or the one the keyboard has reached. A line often ends
    // in the middle of a row, so on the way to its pencil the pointer crosses the line after it:
    // the pencil stays with its line while the pointer heads for it (or is in the margin), and
    // goes to the line crossed only if the pointer stays there. Nothing of this follows the
    // playback. The pencil opens the line's menu (so does a right click on the line): its words,
    // and who said it.
    const HAND_SETTLE_MS = 350;
    let trail = [], handTimer = 0;
    function setHand(i) {
      clearTimeout(handTimer);
      if (i === hand) return;
      const box = $('#transcript', el);
      const before = box && hand >= 0 ? box.querySelector(`.line[data-i="${hand}"]`) : null;
      if (before) before.classList.remove('hand');
      const now = box && i >= 0 ? box.querySelector(`.line[data-i="${i}"]`) : null;
      if (now) now.classList.add('hand');
      hand = i;
      // The pencil the keyboard was at goes with it: lines that end in one row have their pencils in one place.
      const at = document.activeElement;
      if (at && at.classList && at.classList.contains('edit-btn') && at.closest('.line') !== now) at.blur();
    }
    /** Whether the pointer is on its way to the pencil of the line in hand (or barely moving). */
    function towardControls(e) {
      const b = hand >= 0 ? $(`#transcript .line[data-i="${hand}"] > .edit-btn`, el) : null;
      if (!b || trail.length < 2) return false;
      const r0 = b.getBoundingClientRect(), from = trail[0];
      const vx = e.clientX - from.x, vy = e.clientY - from.y, speed = Math.hypot(vx, vy);
      const tx = Math.min(Math.max(e.clientX, r0.left), r0.right) - e.clientX, ty = Math.min(Math.max(e.clientY, r0.top), r0.bottom) - e.clientY;
      const far = Math.hypot(tx, ty);
      if (speed < 3 || far < 1) return true;
      return (vx * tx + vy * ty) / (speed * far) > 0.7;
    }
    function onLinePointer(e) {
      if (e.pointerType === 'touch' || linePop || editing) return;
      const t = performance.now();
      trail.push({ x: e.clientX, y: e.clientY, t });
      while (trail.length > 2 && t - trail[0].t > 120) trail.shift();
      const line = e.target.closest('.line');
      const i = line ? Number(line.dataset.i) : -1;
      clearTimeout(handTimer);
      if (i < 0 || i === hand) return; // in the margin, or between paragraphs: the pencil stays where it is
      if (hand >= 0 && towardControls(e)) { handTimer = setTimeout(() => setHand(i), HAND_SETTLE_MS); return; }
      setHand(i);
    }
    function leaveLines() {
      clearTimeout(handTimer);
      trail = [];
      if (!linePop && !($('#transcript', el) || document.body).contains(document.activeElement)) setHand(-1);
    }
    /** The lines after a line in its turn, as the page shows the turn. */
    const restOfTurn = (line) => {
      const turn = line && line.closest('.turn'), i = line ? Number(line.dataset.i) : -1;
      return turn ? $$('.line', turn).map((x) => Number(x.dataset.i)).filter((k) => k > i) : [];
    };
    const isFixed = (i) => String(i) in (((data.corrected || {})[rec().id]) || {});

    function openLineMenu(i, step = 'menu') {
      if (editing) return;
      closeNaming();
      const rest = linePop && linePop.i === i ? linePop.rest : false;
      $$('.line-pop', el).forEach((p) => p.remove());
      setHand(i);
      linePop = { i, step, rest };
      drawLineMenu();
    }
    function closeLineMenu(focus = false) {
      if (!linePop) return false;
      const i = linePop.i;
      linePop = null;
      $$('.line-pop', el).forEach((p) => p.remove());
      const box = $('#transcript', el);
      if (box) box.style.paddingBottom = '';
      const b = focus ? $(`#transcript .line[data-i="${i}"] > .edit-btn`, el) : null;
      if (b) b.focus({ preventScroll: true });
      return true;
    }
    function drawLineMenu() {
      $$('.line-pop', el).forEach((p) => p.remove());
      const box = $('#transcript', el);
      if (box) box.style.paddingBottom = '';
      const line = linePop && $(`#transcript .line[data-i="${linePop.i}"]`, el);
      const turn = line && line.closest('.turn');
      if (!turn) { linePop = null; return; }
      const made = document.createElement('div');
      made.innerHTML = out(linePop.step === 'who' ? whoPicker(line) : lineMenu(line));
      const pop = made.firstElementChild;
      turn.appendChild(pop);
      // Under the row where the line ends, by its pencil; over the line where there is no room
      // under it in view and there is over it; else the transcript makes room for it at its foot
      // (a page that scrolls ends at the transcript's foot), until it is put away.
      const b = $('.edit-btn', line).getBoundingClientRect(), t = turn.getBoundingClientRect();
      pop.style.top = `${Math.round(b.bottom - t.top + 4)}px`;
      const band = readingBand(), r0 = pop.getBoundingClientRect(), row = line.getClientRects()[0], tabs = $('#view-tabs', el);
      const over = Math.max(band.top, tabs && tabs.offsetHeight ? tabs.getBoundingClientRect().bottom + 8 : 0); // (the tabs of a narrow window, where they are)
      if (r0.bottom > band.bottom && row && row.top - r0.height - 4 >= over) pop.style.top = `${Math.round(row.top - t.top - r0.height - 4)}px`;
      else if (r0.bottom > band.bottom && box) {
        const past = r0.bottom - box.getBoundingClientRect().bottom;
        if (past > 0) box.style.paddingBottom = `${Math.ceil(parseFloat(getComputedStyle(box).paddingBottom) + past + 12)}px`;
      }
      pop.scrollIntoView({ block: 'nearest' });
      const first = $('button:not([disabled]):not([aria-checked="false"])', pop);
      if (first) first.focus({ preventScroll: true });
    }
    function lineMenu(line) {
      const info = recInfo(), i = Number(line.dataset.i), v = ((data.speakers || {})[info.id] || [])[i];
      const fixed = (data.corrected || {})[info.id] || {}, back = String(i) in fixed;
      const was = back ? fixed[String(i)] : null;
      const more = back ? restOfTurn(line).filter(isFixed) : [];
      const why = info.cannotCorrectSpeakers;
      // (Who said a line is its owner's to say: it goes by their voice library. An editor corrects the words.)
      const match = may().match;
      return html`<div class="line-pop" role="menu" aria-label="The line at ${fmtTime(segs()[i].s)}">
        <button type="button" role="menuitem" data-line-act="edit">${icon('edit')}<span>Correct the words<span class="desc">Or double-click the line</span></span></button>
        ${match ? html`<button type="button" role="menuitem" data-line-act="who" ${why ? 'disabled' : ''}>${icon('user')}<span>Somebody else said this<span class="desc">${why || (v != null ? `Now ${plainName(v)}` : 'Now nobody')}</span></span></button>` : ''}
        ${match && back ? html`<button type="button" role="menuitem" data-line-act="back">${icon('undo')}<span>Give it back to ${was != null ? plainName(was) : 'nobody'}<span class="desc">Whom the machine had for it</span></span></button>` : ''}
        ${match && more.length ? html`<button type="button" role="menuitem" data-line-act="back-rest">${icon('undo')}<span>Give back the rest of the turn too<span class="desc">${plural(more.length + 1, 'line')} you gave</span></span></button>` : ''}
      </div>`;
    }
    /** Who said a line: one of the meeting's speakers (a person once, by a voice of this
     * recording where they have one), a person of the voice library, a name typed, or a new
     * speaker; for the line, or from it to the end of its turn. */
    function whoPicker(line) {
      const info = recInfo(), i = Number(line.dataset.i), v = ((data.speakers || {})[info.id] || [])[i];
      const { order, slots } = voiceColours();
      const here = new Set(((data.speakers || {})[info.id] || []).filter((x) => x != null));
      const keyOf = (x) => (whoOf(x).name ? `n:${oneName(whoOf(x).name)}` : `v:${x}`);
      const people = new Map();
      for (const x of order) {
        const had = people.get(keyOf(x));
        if (had == null || (!here.has(had) && here.has(x))) people.set(keyOf(x), x);
      }
      const named = new Set(order.map((x) => whoOf(x).name).filter(Boolean).map(oneName));
      // (The voice library is its owner's: somebody it is shared with gives a line to a name.)
      const library = may().remember ? (data.who.library || []).filter((p) => !named.has(oneName(p.name))) : [];
      const now = v != null ? keyOf(v) : null, rest = restOfTurn(line);
      return html`<div class="line-pop who-pop" role="dialog" aria-label="Who said the line at ${fmtTime(segs()[i].s)}">
        <div class="pop-head">Who said this?</div>
        ${rest.length ? html`<div class="scope" role="radiogroup" aria-label="Which lines">
          <button type="button" role="radio" aria-checked="${linePop.rest ? 'false' : 'true'}" data-line-scope="line">This line</button>
          <button type="button" role="radio" aria-checked="${linePop.rest ? 'true' : 'false'}" data-line-scope="rest">To the turn’s end (${rest.length + 1})</button></div>` : ''}
        <div class="pick-list">
          ${[...people.entries()].map(([key, x]) => html`<button type="button" data-to-voice="${x}" ${key === now ? 'disabled aria-current="true"' : ''}><span class="swatch" style="${colour(slots[x])}"></span><span class="grow">${plainName(x)}</span>${key === now ? html`<span class="desc">now</span>` : ''}</button>`)}
          ${library.map((p) => html`<button type="button" data-to-person="${p.id}"><span class="swatch hollow"></span><span class="grow">${p.name}</span><span class="desc">voice library</span></button>`)}
        </div>
        <form class="pick-name"><input class="input" name="name" list="known-people" placeholder="Somebody else…" maxlength="120" autocomplete="off" spellcheck="false" aria-label="Who said it, by name"><button class="btn sm" type="submit">Give</button></form>
        <button type="button" class="pick-new" data-to-new>${icon('plus')}<span>A new speaker<span class="desc">Somebody nobody has named yet</span></span></button>
      </div>`;
    }
    /** Says who said lines (by number), or gives them back (``to``: {back: true}), and shows the
     * session as it then is. */
    async function sayWho(lines, to) {
      const ss = segs(), at = lines[0];
      try {
        data = sharedAnswer(await api(`${base}/recordings/${encodeURIComponent(rec().id)}/speakers`,
          { method: 'PUT', json: { lines, s: lines.map((k) => ss[k].s), e: lines.map((k) => ss[k].e), ...to } }), sid, base);
      } catch (e) {
        if (e.status !== 409) { toast(e.message, 'err'); return false; }
        // The lines are not those the page has any more (cut where the speaker changes, say):
        // it is shown as it is now, to be done again there.
        closeLineMenu();
        toast('The transcript has changed since it was shown here. Here it is as it is now: try again.', 'err');
        await refresh(true);
        return false;
      }
      linePop = null;
      lastSig = signature(data);
      redraw();
      const v = ((data.speakers || {})[rec().id] || [])[at];
      const who = v != null ? plainName(v) : 'nobody';
      toast(to.back ? `${lines.length > 1 ? `${plural(lines.length, 'line')} given` : 'Given'} back to ${who}` : `${lines.length > 1 ? plural(lines.length, 'line') : 'The line'} given to ${who}`);
      const b = $(`#transcript .line[data-i="${at}"] > .edit-btn`, el);
      if (b) b.focus({ preventScroll: true });
      return true;
    }
    /** What a click in a line's menu does; true if it was one. */
    function onLineMenuClick(b) {
      if (!b.closest('.line-pop') || !linePop) return false;
      const p = linePop, line = $(`#transcript .line[data-i="${p.i}"]`, el);
      const lines = () => [p.i, ...(p.rest ? restOfTurn(line) : [])];
      // (Saying who said lines is its owner's: for anybody else this menu corrects the words alone.)
      const saysWho = ['who', 'back', 'back-rest'].includes(b.dataset.lineAct) || b.dataset.lineScope || b.dataset.toVoice || b.dataset.toPerson || 'toNew' in b.dataset;
      if (saysWho && !may().match) return true;
      if (b.dataset.lineAct === 'edit') { closeLineMenu(); if (line) startEdit(line, p.i); }
      else if (b.dataset.lineAct === 'who') openLineMenu(p.i, 'who');
      else if (b.dataset.lineAct === 'back') sayWho([p.i], { back: true });
      else if (b.dataset.lineAct === 'back-rest') sayWho([p.i, ...restOfTurn(line).filter(isFixed)], { back: true });
      else if (b.dataset.lineScope) { linePop.rest = b.dataset.lineScope === 'rest'; drawLineMenu(); $(`[data-line-scope="${b.dataset.lineScope}"]`, el).focus({ preventScroll: true }); }
      else if (b.dataset.toVoice) sayWho(lines(), { voice: Number(b.dataset.toVoice) });
      else if (b.dataset.toPerson) sayWho(lines(), { person: b.dataset.toPerson });
      else if ('toNew' in b.dataset) sayWho(lines(), { new: true });
      return true;
    }
    const onLineName = (e) => {
      const f = e.target.closest('.pick-name');
      if (!f || !linePop) return;
      e.preventDefault();
      if (!may().match) return; // (who said a line is its owner's to say)
      const name = f.elements.name.value.replace(/\s+/g, ' ').trim();
      if (!name) { f.elements.name.focus(); return; }
      const line = $(`#transcript .line[data-i="${linePop.i}"]`, el);
      sayWho([linePop.i, ...(linePop.rest ? restOfTurn(line) : [])], { name });
    };
    // In a line's menu the arrow keys go from one choice to the next, and Escape puts it away.
    // Space and Enter there choose (the player's keys are not the menu's, however it was opened).
    const onLineMenuKey = (e) => {
      const pop = e.target.closest && e.target.closest('.line-pop');
      if (!pop) return;
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeLineMenu(true); return; }
      if ([' ', 'Enter', 'ArrowLeft', 'ArrowRight', 'Home', 'End', 'PageUp', 'PageDown'].includes(e.key)) { e.stopPropagation(); return; }
      if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && !isTyping(e.target)) {
        const all = $$('button:not([disabled])', pop), k = all.indexOf(e.target);
        e.preventDefault(); e.stopPropagation();
        all[(k + (e.key === 'ArrowDown' ? 1 : all.length - 1)) % all.length].focus();
      }
    };
    // The keyboard at a line's pencil makes that line the one in hand.
    const onLineFocus = (e) => { const b = e.target.closest && e.target.closest('#transcript .edit-btn'); if (b) setHand(Number(b.closest('.line').dataset.i)); };
    el.addEventListener('submit', onLineName);
    el.addEventListener('keydown', onLineMenuKey, true);
    el.addEventListener('focusin', onLineFocus);

    /** Highlights the transcript line and the word at the playback position, and the note. */
    function markActive(pos, force = false) {
      const lines = segs();
      let i = -1, lo = 0, hi = lines.length - 1;
      while (lo <= hi) { const mid = (lo + hi) >> 1; if (lines[mid].s <= pos + LINE_LEAD_MS + 50) { i = mid; lo = mid + 1; } else hi = mid - 1; }
      if (i >= 0 && pos > lines[i].e + 1500 && (i + 1 >= lines.length || pos < lines[i + 1].s)) i = -1; // in a long pause
      const box = $('#transcript', el);
      if ((i !== activeLine || force) && box) {
        if (activeEl) { activeEl.classList.remove('active'); if (!editing) words(activeEl, false); }
        activeEl = i >= 0 ? box.querySelector(`.line[data-i="${i}"]`) : null;
        if (activeEl) activeEl.classList.add('active');
        activeLine = i;
        if (follow && activeEl && !editing && !sample && (!audio.paused || force)) scrollToActive(false); // (a voice's sample isn't followed)
        showPill();
      }
      if (activeEl && !editing) {
        const spans = words(activeEl, true);
        if (spans) {
          const seg = lines[i];
          let now = 0;
          for (let k = 0; k < seg.w.length; k++) if (seg.s + seg.w[k] <= pos + LINE_LEAD_MS) now = k;
          for (let k = 0; k < spans.length; k++) spans[k].classList.toggle('now', k === now);
        }
      }
      const notes = linkedNotes();
      let n = null;
      for (const x of notes) { if (x.offsetMs <= pos) n = x; else break; }
      const nid = n ? n.id : null;
      if (nid !== activeNote) {
        activeNote = nid;
        const list = $('#notes', el);
        if (list) {
          $$('.note-item.current', list).forEach((x) => x.classList.remove('current'));
          if (nid) { const item = list.querySelector(`.note-item[data-note="${CSS.escape(nid)}"]`); if (item) item.classList.add('current'); }
        }
      }
    }

    /** What the transcript scrolls in: its own card on a wide window (the page stays put), or
     * null where the page scrolls as a whole. */
    function scroller() {
      const box = $('#transcript', el);
      return box && /auto|scroll/.test(getComputedStyle(box).overflowY) ? box : null;
    }
    /** The part of the window the transcript is read in: its card, or under what stays at the
     * top of a page that scrolls and over the player. */
    function readingBand() {
      const sc = scroller();
      if (sc) { const r0 = sc.getBoundingClientRect(); return { top: r0.top + 12, bottom: r0.bottom - 12 }; }
      const bar = $('.topbar'), tabs = $('#view-tabs', el), dock = $('#player', el);
      const top = (bar && getComputedStyle(bar).position === 'sticky' ? bar.offsetHeight : 0) + (tabs && tabs.offsetHeight ? tabs.offsetHeight : 0);
      return { top: top + 12, bottom: window.innerHeight - (dock ? dock.offsetHeight : 0) - 12 };
    }
    const inBand = (line) => { const r0 = line.getBoundingClientRect(), band = readingBand(); return r0.top >= band.top && r0.bottom <= band.bottom; };
    function scrollToActive(force) {
      if (!activeEl || !activeEl.offsetParent) return; // (on a narrow window the panel may be in the transcript's place)
      const r0 = activeEl.getBoundingClientRect(), band = readingBand();
      if (force || r0.top < band.top + 30 || r0.bottom > band.bottom - 40) {
        const by = r0.top - band.top - (band.bottom - band.top) / 3, sc = scroller();
        if (sc) sc.scrollTo({ top: Math.max(0, sc.scrollTop + by), behavior: 'smooth' });
        else window.scrollTo({ top: Math.max(0, window.scrollY + by), behavior: 'smooth' });
      }
    }
    function setFollow(on) {
      follow = on;
      const box = $('#follow', el);
      if (box) box.checked = on;
      if (on) scrollToActive(true);
      showPill();
    }
    /** The way back to the line being played, shown while the page has been scrolled away from it. */
    function showPill() {
      const pill = $('#now-pill', el);
      if (!pill) return;
      const away = !follow && activeEl && activeEl.offsetParent && !inBand(activeEl);
      pill.hidden = !away;
      if (away) pill.lastElementChild.textContent = `Back to ${fmtTime(audio.currentTime * 1000)}`;
    }
    // Scrolling the transcript by hand while it plays stops the following (the panel and the
    // menus scroll by themselves; where the transcript has its own card, nothing else scrolls it).
    const stopFollow = (e) => {
      if (!follow || audio.paused || !e.target.closest || e.target.closest('.side, .menu-pop, .player, .name-pop')) return;
      if (scroller() && !e.target.closest('#transcript')) return;
      setFollow(false);
    };
    const onScroll = () => { if (!follow) showPill(); };
    window.addEventListener('wheel', stopFollow, { passive: true });
    window.addEventListener('touchmove', stopFollow, { passive: true });
    window.addEventListener('scroll', onScroll, { passive: true });
    el.addEventListener('scroll', onScroll, { passive: true, capture: true }); // (the transcript's card, which is drawn anew)

    // -- jobs banner -------------------------------------------------------------------
    function renderBanner() {
      const box = $('#banner', el);
      if (!box) return;
      const jobs = data.jobs;
      const active = jobs.filter((j) => j.status === 'queued' || j.status === 'running');
      const recNum = (id) => s().recordings.findIndex((x) => x.id === id) + 1;
      const nRecs = s().recordings.length;
      const modelName = (id) => (INFO && INFO.models.find((m) => m.id === id)?.name) || id;
      const streaming = data.summary.streams || [];
      if (streaming.length) {
        // A recording is streaming into this session now; its live text shows below as it is saved.
        const st = streaming[0];
        box.innerHTML = out(html`<div class="card job-banner">
          <div class="grow"><span class="badge rec run"><span class="dot"></span>Recording</span>
            <strong> ${nRecs > 1 ? `recording ${recNum(st.recordingId)} of ${nRecs}` : 'in progress'}</strong>
            <span class="muted"> · ${fmtTime(st.durationMs)} so far${st.source ? ` · ${st.source}` : ''} · it is transcribed in full when it ends</span></div></div>`);
        return;
      }
      if (active.length) {
        const run = active.find((j) => j.status === 'running');
        const j = run || active[0];
        const done = Math.round(j.progress * 100);
        const what = nRecs > 1 ? `recording ${recNum(j.recordingId)} of ${nRecs}` : 'the recording';
        // (A summary is the session's: it has no recording.)
        const doing = JOB_KINDS[j.kind] ? `${JOB_KINDS[j.kind]}${nRecs > 1 && j.recordingId ? ` of recording ${recNum(j.recordingId)}` : ''}` : `Transcribing ${what}`;
        // (One that is queued with a phase was put off, and says what it waits for: a GPU with room.)
        const said = [JOB_KINDS[j.kind] ? (run ? JOB_AIMS[j.kind] : JOB_KINDS[j.kind]) : modelName(j.model), (run || j.phase) && j.phase !== JOB_KINDS[j.kind] && j.phase, run && `${done}%`,
          active.length > 1 && `${active.length - 1} more queued`].filter(Boolean);
        box.innerHTML = out(html`<div class="card job-banner">
          <div class="grow"><strong>${run || j.phase ? doing : 'Waiting in the queue'}</strong>
            <span class="muted">${said.length ? ` · ${said.join(' · ')}` : ''}</span>
            <div class="progress ${run && done === 0 ? 'indet' : ''}"><div style="width:${run ? Math.max(done, 2) : 0}%"></div></div></div>
          ${may().cancel ? html`<button class="btn sm" type="button" id="cancel-job">Cancel</button>` : ''}</div>`);
        // (Cancelled through the meeting's routes: its owner's, and in a team's library everybody's who runs its jobs again.)
        $('#cancel-job', box)?.addEventListener('click', async () => {
          try { for (const a of active) await api(`${base}/jobs/${a.id}`, { method: 'DELETE' }); toast('Cancelled'); refresh(true); } catch (e) { toast(e.message, 'err'); }
        });
        return;
      }
      const lastErr = [...jobs].reverse().find((j) => j.status === 'error' && j.error !== 'Cancelled' && wasActive.has(j.id));
      if (lastErr) {
        box.innerHTML = out(html`<div class="card job-banner err"><span style="color:var(--err)">${icon('alert')}</span>
          <div class="grow"><strong>${JOB_KINDS[lastErr.kind] ? `${JOB_KINDS[lastErr.kind]} failed` : 'Transcription failed'}</strong><div class="small">${lastErr.error}</div></div>
          <button class="btn sm ghost" type="button" id="dismiss" aria-label="Dismiss">${icon('x')}</button></div>`);
        $('#dismiss', box).addEventListener('click', () => { wasActive.delete(lastErr.id); box.innerHTML = ''; });
        return;
      }
      box.innerHTML = '';
    }

    // -- refresh -----------------------------------------------------------------------
    /** What the page is drawn from, to tell when to draw it again: the session, and whether the
     * jobs that parts of the page speak of are at work (the model that tells voices apart, the
     * reading of the screen). A job of those starts and ends without the session changing. */
    const atWork = (d) => ['speakers', 'screen', 'slides'].filter((kind) => d.jobs.some((j) => j.kind === kind && (j.status === 'queued' || j.status === 'running')));
    /** The summary as the page is drawn from it: its job by whether it waits or runs (how far it
     * has got is brought up to date where it is shown, without drawing the page again). */
    const recapSig = (rc) => (rc ? { ...rc, job: rc.job ? rc.job.status : null } : null);
    const signature = (d) => JSON.stringify([d.session, d.summary.recordings, d.photos, d.who, d.statistics, atWork(d), recapSig(d.recap), d.slides || null,
      d.access || null, d.adminOpens || null]); // (what the person may do with it, and the admin trail, as well)

    let gone = false; // the page has been left: what a refresh still on its way brings is dropped
    async function refresh(force = false) {
      if (gone) return;
      let fresh;
      try {
        fresh = sharedAnswer(await api(base), sid, base);
      } catch (e) {
        // A session shared with the person that is refused now: the share was taken away (which
        // stops at once), or it was deleted. Nothing of it stays on the page.
        if (space && !gone && (e.status === 403 || e.status === 404)) {
          gone = true;
          audio.pause();
          el.classList.remove('view-session');
          // (A team's: moved out of its library, deleted, or the person is no longer on the team.)
          const team = may().role === 'member' ? teamOf() : null;
          el.innerHTML = out(team ? html`<div class="card empty" id="not-shared">${icon('alert')}<h2>This session isn't in ${teamName(team)}'s library any more</h2>
            <p>It was moved out of it or deleted, or you are no longer on the team.</p><a class="btn" href="${teamHash(team)}">${teamName(team)}</a></div>`
            : html`<div class="card empty" id="not-shared">${icon('alert')}<h2>This session isn't shared with you any more</h2>
            <p>Its owner stopped sharing it with you or your team, or it was deleted.</p><a class="btn" href="#/library/shared">Shared with you</a></div>`);
        }
        throw e;
      }
      if (gone) return;
      const sessionSig = signature(fresh);
      const changed = sessionSig !== lastSig;
      // Job news first, so nothing is missed while an edit holds back the redraw.
      for (const j of fresh.jobs.filter((x) => wasActive.has(x.id) && x.status === 'done')) {
        wasActive.delete(j.id);
        const found = j.kind === 'slides' && fresh.slides && fresh.slides[j.recordingId];
        toast(found ? ((found.items || []).length ? `${plural(found.items.length, 'slide')} found` : 'Nothing shared was found on the screen')
          : JOB_KINDS[j.kind] ? JOB_DONE[j.kind] : `Transcript ready (${(INFO && INFO.models.find((m) => m.id === j.model)?.name) || j.model})`);
        // The same work failing before it (a summary tried again, say) is no longer news.
        fresh.jobs.filter((x) => x.status === 'error' && x.kind === j.kind && x.recordingId === j.recordingId && x.createdAt <= j.createdAt).forEach((x) => wasActive.delete(x.id));
      }
      fresh.jobs.filter((j) => j.status === 'queued' || j.status === 'running').forEach((j) => wasActive.add(j.id));
      // Something is being typed or picked: a name, a correction, the title, a menu's choice, who can see it.
      const busy = editing || naming != null || linePop != null || (document.activeElement && ['title', 'ended-who'].includes(document.activeElement.id)) || $$('.menu-pop', el).some((m) => !m.hidden);
      if (changed && busy) {
        // Keep what's on screen (and what an edit refers to) until the edit is done; the next
        // refresh after it brings the new content.
        data.jobs = fresh.jobs;
        data.teamSuggestion = fresh.teamSuggestion;
        renderBanner();
        renderSuggestion();
        return;
      }
      data = fresh;
      if (changed) redraw(); else { renderBanner(); renderRecapJob(); renderSuggestion(); }
      lastSig = sessionSig;
      if (force) renderBanner();
    }

    // -- audio events ------------------------------------------------------------------
    const onPlay = () => { const b = $('#play', el); if (b) { b.innerHTML = ICONS.pause; b.setAttribute('aria-label', 'Pause'); } loop(); };
    const onPause = () => { const b = $('#play', el); if (b) { b.innerHTML = ICONS.play; b.setAttribute('aria-label', 'Play'); } cancelAnimationFrame(raf); updateTime(); };
    const onMeta = () => {
      if (pendingSeek) { const f = pendingSeek; pendingSeek = null; f(); }
      renderPlayer();
    };
    const onSeeked = () => updateTime();
    function loop() { updateTime(); if (!audio.paused) raf = requestAnimationFrame(loop); }
    audio.addEventListener('play', onPlay);
    audio.addEventListener('pause', onPause);
    audio.addEventListener('ended', onPause);
    audio.addEventListener('loadedmetadata', onMeta);
    audio.addEventListener('seeked', onSeeked);
    const onKey = (e) => {
      if (isTyping(e.target) || e.metaKey || e.ctrlKey || e.altKey) return;
      // Space plays and pauses, except on a button or a link the keyboard has gone to: there it presses that.
      if (e.key === ' ') { if (e.target.closest && e.target.closest('button, a, summary') && e.target.matches(':focus-visible')) return; e.preventDefault(); togglePlay(); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); seekBy(-5000); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); seekBy(5000); }
      else if (['PageDown', 'PageUp', 'Home', 'End', 'ArrowDown', 'ArrowUp'].includes(e.key) && scroller() && !(e.target.closest && e.target.closest('.side, .menu-pop, select'))) {
        // Where the transcript has its own card, the keys that would scroll the page scroll it.
        const sc = scroller(), page = sc.clientHeight * 0.85;
        e.preventDefault();
        if (follow && !audio.paused) setFollow(false);
        if (e.key === 'Home') sc.scrollTo({ top: 0 });
        else if (e.key === 'End') sc.scrollTo({ top: sc.scrollHeight });
        else sc.scrollBy({ top: { PageDown: page, PageUp: -page, ArrowDown: 60, ArrowUp: -60 }[e.key] });
      }
    };
    document.addEventListener('keydown', onKey);

    function applyParams(params) {
      const before = recIdx;
      pickRecording(params);
      if (before !== recIdx) redraw();
      const t = params.get('t');
      const noteId = params.get('note');
      if (noteId) {
        const item = $(`.note-item[data-note="${CSS.escape(noteId)}"]`, el);
        if (item) {
          // A note found by the search: its tab, with the note in view (beside the transcript, or in its place if it has no moment to play).
          sideTab = 'notes';
          if (t == null) pane = 'side';
          renderTabs();
          item.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
          item.classList.add('current');
        }
      }
      if (t != null && rec() && recInfo().hasAudio) {
        follow = true;
        const f = $('#follow', el); if (f) f.checked = true;
        const note = noteId && s().notes.find((n) => n.id === noteId && n.recId === rec().id && n.offsetMs != null);
        // Words found on a slide: from the moment it came up, so that it is the slide shown.
        const wanted = params.get('slide'), slide = wanted != null && slideList().find((x) => x.id === wanted || x.t === Number(t));
        if (note) playNote(note); // from just before the note, as when clicking it
        else if (slide) seekTo(slide.t, true);
        else seekTo(Math.max(0, Number(t) - LINE_LEAD_MS), true);
        setTimeout(() => scrollToActive(true), 150);
      }
    }

    lastSig = signature(data);
    render();
    // The Share button says how many it is shared with once that is known.
    if (may().share && !sharing) loadSharing().catch(() => {});
    applyParams(r.params);
    const stopPoll = poll(() => refresh(), () => (data.jobs.some((j) => j.status === 'queued' || j.status === 'running') || (data.summary.streams || []).length ? 1000 : 4000));

    return {
      update: (r2) => applyParams(r2.params),
      cleanup: () => {
        stopPoll();
        cancelAnimationFrame(raf);
        audio.pause();
        audio.removeEventListener('play', onPlay);
        audio.removeEventListener('pause', onPause);
        audio.removeEventListener('ended', onPause);
        audio.removeEventListener('loadedmetadata', onMeta);
        audio.removeEventListener('seeked', onSeeked);
        document.removeEventListener('keydown', onKey);
        document.removeEventListener('click', onOutside);
        document.removeEventListener('keydown', onEscape);
        document.removeEventListener('keydown', onSlideKey, true);
        el.removeEventListener('error', onFaceError, true);
        hideFace();
        el.removeEventListener('pointerover', onFaceOver);
        el.removeEventListener('pointerout', onFaceOut);
        el.removeEventListener('focusin', onFaceFocus);
        el.removeEventListener('focusout', onFaceBlur);
        el.removeEventListener('scroll', placeFace, { capture: true });
        document.removeEventListener('click', onFaceTap, true);
        document.removeEventListener('keydown', onFaceKey, true);
        document.removeEventListener('pointermove', onFacePointer);
        window.removeEventListener('scroll', placeFace);
        closeSlide(false); // (the keyboard stays where it went: the page is being left)
        gone = true;
        window.removeEventListener('wheel', stopFollow);
        window.removeEventListener('touchmove', stopFollow);
        window.removeEventListener('scroll', onScroll);
        el.removeEventListener('scroll', onScroll, { capture: true });
        el.removeEventListener('submit', onNamed);
        el.removeEventListener('input', onNameTyped);
        el.removeEventListener('click', onClick);
        el.removeEventListener('submit', onLineName);
        el.removeEventListener('keydown', onLineMenuKey, true);
        el.removeEventListener('focusin', onLineFocus);
        clearTimeout(handTimer);
        el.classList.remove('view-session');
      },
    };
  };

  // ---------------------------------------------------------------------------------------
  // Jobs

  /** The jobs, a group for each session: a transcription and what follows it (reading the screen,
   * telling voices apart, matching them, writing the summary) are steps of one meeting's work. A
   * group whose work is going on, or failed, is open on its steps; a finished one is one row,
   * with its steps named in it, and opens with a click. */
  routes.jobs = async (el) => {
    // (What the empty list says of a phone is as this server pairs phones: phoneWords.)
    if (!INFO) { try { await loadInfo(); } catch (e) { /* drawn without it */ } }
    let last = '';
    let jobs = [];
    const opened = new Map(); // a group opened or closed by hand: session id -> true or false
    const watched = new Set(); // groups shown open while at work: they stay open once done, for this visit
    const isActive = (j) => j.status === 'queued' || j.status === 'running';
    const failed = (j) => j.status === 'error' && j.error !== 'Cancelled';
    const took = (j) => (j.startedAt && j.finishedAt ? j.finishedAt - j.startedAt : 0);
    /** What a step does, and with which model where that says something (the speech model of a
     * transcription, the one that tells voices apart). */
    const stepName = (j) => jobDoes(j, 'Transcribing');
    const stepModel = (j) => (!JOB_KINDS[j.kind] ? j.modelName : j.kind === 'speakers' ? (INFO && INFO.models.find((m) => m.id === j.model)?.name) || '' : '');

    /** The jobs by session, the session at work first, then the one most recently at work (the
     * order the server lists the jobs in); a session's steps in the order they ran. */
    function groups() {
      const by = new Map();
      for (const j of jobs) {
        if (!by.has(j.sessionId)) by.set(j.sessionId, []);
        by.get(j.sessionId).push(j);
      }
      return [...by.entries()].map(([sid, steps]) => {
        steps.sort((a, b) => (a.startedAt || Infinity) - (b.startedAt || Infinity) || a.createdAt - b.createdAt);
        const running = steps.find((j) => j.status === 'running');
        // A step that failed and has been done since (a summary tried again) is no longer news.
        const fails = steps.filter((j) => failed(j) && !steps.some((k) => k.status === 'done' && k.kind === j.kind && k.recordingId === j.recordingId && k.createdAt >= j.createdAt));
        const state = running ? 'running' : steps.some((j) => j.status === 'queued') ? 'queued' : fails.length ? 'error' : steps.some((j) => j.status === 'done') ? 'done' : 'cancelled';
        return { sid, steps, running, fails, state, title: steps[0].sessionTitle, first: Math.min(...steps.map((j) => j.createdAt)),
          busy: steps.filter(isActive).map((j) => j.id), work: steps.reduce((sum, j) => sum + took(j), 0) };
      });
    }
    const isOpen = (g) => {
      if (opened.has(g.sid)) return opened.get(g.sid);
      if (g.state !== 'done' && g.state !== 'cancelled') { watched.add(g.sid); return true; }
      return watched.has(g.sid);
    };

    /** How many jobs are ahead of a waiting one, where the server says (``ahead``: on a server
     * several people use, everybody's jobs, of which a person sees only their own; how many is
     * all that is said of the others). */
    const aheadOf = (j) => (j.status === 'queued' && Number.isInteger(j.ahead) && j.ahead >= 0 ? j.ahead : null);
    /** Under a waiting step's or group's state, a line saying so: "2 ahead", or "next". */
    const aheadLine = (n) => (n == null ? '' : html`<div class="ahead muted small">${n === 0 ? 'next' : `${n} ahead`}</div>`);
    /** Of a group's waiting steps, the one nearest its turn. */
    const groupAhead = (g) => {
      const all = g.steps.map(aheadOf).filter((n) => n != null);
      return all.length ? Math.min(...all) : null;
    };
    const badge = (g) => {
      if (g.state === 'running') return html`<span class="badge accent run"><span class="dot"></span>Running ${Math.round(g.running.progress * 100)}%</span>`;
      if (g.state === 'queued') return html`<span class="badge"><span class="dot"></span>Queued</span>`;
      if (g.state === 'done') return html`<span class="badge ok">${icon('check')}Done</span>`;
      if (g.state === 'cancelled') return html`<span class="badge">Cancelled</span>`;
      return html`<span class="badge err">${icon('alert')}Failed</span>`;
    };
    /** A step's state, quieter than a group's: a mark and a word. */
    const state = (j) => {
      if (j.status === 'running') return html`<span class="step-state run"><span class="dot"></span>${Math.round(j.progress * 100)}%</span>`;
      if (j.status === 'queued') return html`<span class="step-state">${icon('clock')}Queued</span>`;
      if (j.status === 'done') return html`<span class="step-state ok">${icon('check')}Done</span>`;
      if (j.error === 'Cancelled') return html`<span class="step-state">${icon('x')}Cancelled</span>`;
      return html`<span class="step-state err">${icon('alert')}Failed</span>`;
    };
    const where = (j) => (j.recordingCount > 1 && j.recordingNumber > 0 ? html`<span class="muted"> · recording ${j.recordingNumber}</span>` : '');

    /** The steps of a group in one line, in the order they ran; a step done several times in a
     * row (a recording transcribed again, say) is named once, with how many times. */
    const stepsLine = (g) => {
      const runs = [];
      for (const j of g.steps) {
        const last = runs[runs.length - 1];
        if (last && last.kind === (j.kind || 'transcribe') && last.rec === j.recordingId) last.jobs.push(j);
        else runs.push({ kind: j.kind || 'transcribe', rec: j.recordingId, jobs: [j] });
      }
      return html`<div class="steps-line">${runs.map((r, i) => {
        const j = r.jobs[r.jobs.length - 1];
        const mark = r.jobs.some((x) => x.status === 'running') ? 'run' : r.jobs.some((x) => g.fails.includes(x)) ? 'err' : j.status === 'done' ? 'ok' : '';
        return html`${i ? html`<span class="step-sep" aria-hidden="true">›</span>` : ''}<span class="step-chip ${mark}">${stepName(j)}${where(j)}${r.jobs.length > 1 ? html`<span class="muted"> ×${r.jobs.length}</span>` : ''}</span>`;
      })}</div>`;
    };

    const stepRow = (j) => html`<div class="job step">
      <div>${state(j)}${aheadLine(aheadOf(j))}</div>
      <div style="min-width:0">
        <div class="step-name">${stepName(j)}${where(j)}</div>
        ${j.status === 'running' ? html`<div class="progress" style="margin-top:6px"><div style="width:${Math.max(2, Math.round(j.progress * 100))}%"></div></div>${j.phase ? html`<div class="muted small" style="margin-top:3px">${j.phase}…</div>` : ''}` : ''}
        ${j.status === 'queued' && j.phase ? html`<div class="muted small" style="margin-top:3px">${j.phase}…</div>` : ''}
        ${failed(j) ? html`<div class="err-text">${j.error}</div>` : ''}
        ${j.info ? html`<div class="muted small">${j.info}</div>` : ''}
      </div>
      <div class="c-model small">${stepModel(j)}${j.device ? html`<span class="muted">${stepModel(j) ? ' · ' : ''}${j.device === 'cuda' ? 'GPU' : 'CPU'}</span>` : ''}</div>
      <div class="c-time small muted">${ago(j.createdAt)}${took(j) ? html`<br>took ${fmtDuration(took(j))}` : ''}</div>
      <div>${isActive(j) ? html`<button class="btn sm" type="button" data-cancel="${j.id}">Cancel</button>` : ''}</div>
    </div>`;

    function render() {
      const all = groups();
      const active = jobs.filter(isActive).length;
      el.innerHTML = out(html`
        <div class="page-head"><div><h1>Jobs</h1><div class="sub">${active ? `${plural(active, 'job')} waiting or running` : 'Nothing running'} · a meeting's work in one place · ${INFO && INFO.signedIn ? 'your own jobs · one at a time on this server, for everybody: a waiting one says how many are ahead of it' : 'one job at a time, oldest first'}</div></div></div>
        ${all.length ? html`<div class="card jobs">
          <div class="job job-head"><span>Status</span><span>Session</span><span class="c-model">Steps</span><span class="c-time">When</span><span></span></div>
          ${all.map((g) => {
            const open = isOpen(g);
            return html`<div class="job-group ${open ? 'open' : ''}" data-group="${g.sid}">
              <div class="job group-row" data-toggle="${g.sid}">
                <div>${badge(g)}${aheadLine(g.state === 'queued' ? groupAhead(g) : null)}</div>
                <div style="min-width:0">
                  <div class="title"><button class="disclose" type="button" data-toggle="${g.sid}" aria-expanded="${open ? 'true' : 'false'}" aria-label="${open ? 'Hide' : 'Show'} the steps">${icon('down')}</button>${g.title ? html`<a href="#/session/${encodeURIComponent(g.sid)}">${g.title}</a>` : html`<span class="muted">Deleted session</span>`}</div>
                  ${open ? '' : stepsLine(g)}
                </div>
                <div class="c-model small muted">${plural(g.steps.length, 'step')}</div>
                <div class="c-time small muted">${ago(g.first)}${g.work && !g.busy.length ? html`<br>took ${fmtDuration(g.work)}` : ''}</div>
                <div>${g.busy.length ? html`<button class="btn sm" type="button" data-cancel="${g.busy.join(',')}" title="Cancel this meeting's waiting and running steps">Cancel</button>` : ''}</div>
              </div>
              ${open ? g.steps.map(stepRow) : ''}
            </div>`;
          })}
        </div>` : html`<div class="card empty"><svg class="big" viewBox="0 0 24 24">${raw(ICONS.wave.replace(/<\/?svg[^>]*>/g, ''))}</svg><h2>No jobs yet</h2><p>${phoneWords(pairingOn(INFO)).jobs}</p></div>`}`);
    }

    async function load() {
      ({ jobs } = await api('/jobs'));
      const sig = JSON.stringify(jobs);
      if (sig === last) return;
      last = sig;
      render();
    }
    // Opening or closing a group, and cancelling (a step, or a group's waiting and running steps).
    const onClick = async (e) => {
      const cancel = e.target.closest('[data-cancel]');
      if (cancel) {
        cancel.disabled = true;
        try { for (const id of cancel.dataset.cancel.split(',')) await api(`/jobs/${id}`, { method: 'DELETE' }); toast('Cancelled'); } catch (err) { toast(err.message, 'err'); }
        last = ''; load();
        return;
      }
      const toggle = e.target.closest('[data-toggle]');
      if (!toggle || e.target.closest('a')) return;
      const g = groups().find((x) => x.sid === toggle.dataset.toggle);
      if (!g) return;
      opened.set(g.sid, !isOpen(g));
      render();
    };
    el.addEventListener('click', onClick);
    if (!INFO) { try { await loadInfo(); } catch (e) { /* the list says what it can without it */ } }
    await load();
    const stop = poll(load, 1200);
    return { cleanup: () => { stop(); el.removeEventListener('click', onClick); } };
  };

  // ---------------------------------------------------------------------------------------
  // Import

  function resultHtml(res, into = null) {
    const parts = [];
    if (res.added) parts.push(`${res.added} added`);
    if (res.updated) parts.push(`${res.updated} updated`);
    if (res.unchanged) parts.push(`${res.unchanged} already up to date`);
    return html`<div class="result ${res.errors && res.errors.length && !parts.length ? 'err' : 'ok'}">
      <strong>${parts.join(', ') || 'Nothing imported'}</strong>${parts.length ? html` · <a href="${into ? teamHash(into) : '#/library'}">open ${into ? `${into.name}'s library` : 'the library'}</a>` : ''}
      ${(res.errors || []).map((e) => html`<div class="small" style="color:var(--err)">${e}</div>`)}</div>`;
  }

  /** What became of one audio or video file: its session, new or the one it made before (in a
   * team's library, ``into``: {name}, at the address the answer's ``space`` gives it there). */
  function mediaResultHtml(res, into = null) {
    const what = !res.created ? `already in ${into ? `${into.name}'s library` : 'the library'}` : `${into ? `imported into ${into.name}'s library` : 'imported'}${res.jobs.length ? ', transcription queued' : ''}`;
    return html`<div class="result ok"><strong>${res.title}</strong> · ${what} · <a href="${uploadedHash(res, into)}">open</a></div>`;
  }
  /** Where a file uploaded opens: in a team's library at its address there, else the person's own. */
  const uploadedHash = (res, into) => (into && res.space ? sessionHash(res.id, { space: res.space }) : `#/session/${encodeURIComponent(res.id)}`);
  /** What an upload's address says of where its sessions go and who can see them (``team``: the
   * team's id, '' for the person's own Library; ``shares``: whom they are shared with there, as
   * shareChoices' choice stands for them), beside the file's own name and the rest. */
  function uploadQuery(query, team, shares) {
    const q = new URLSearchParams(query);
    if (team) q.set('team', team); else if (Array.isArray(shares) && shares.length) q.set('sharing', JSON.stringify({ shares }));
    return q;
  }

  routes.import = async (el, r) => {
    // (With the server's info, which says whether it pairs phones (phoneWords), first opened here.)
    const [s] = await Promise.all([api('/settings'), INFO ? null : loadInfo().catch(() => null)]);
    // Signed in to a server that several people use, files are uploaded: the server's own disk is nobody's to import from.
    const signedIn = !!s.signedIn;
    // Signed in: where the files go (the person's own Library or one of their teams', offered once
    // the teams are known; #/import?team=<id>, from a team's list, chooses that team) and, for
    // their own Library, who can see them.
    const about = { signedIn: s.signedIn }, asked = (r && r.params && r.params.get('team')) || '';
    el.innerHTML = out(html`
      <div class="page-head"><div><h1>Import</h1><div class="sub">Any audio or video file becomes a session of its own, with its channels kept. ${phoneWords(pairingOn(INFO)).backup}</div></div></div>
      <div class="grid-2">
        <section class="card card-pad stack" ${signedIn ? 'hidden' : ''}>
          <div><h2>${icon('folder')} From a path on this computer</h2>
          <p class="muted small">An audio or video file (nothing is uploaded, so this is the quick way for a big one), the phone's backup folder (it holds one folder per session, like <span class="mono">2026-09-22_15-05_a1b2c3d4e5f6</span>), a single session folder, or a zip of a backup. Windows drives are under <span class="mono">/mnt/c/…</span></p></div>
          <form id="path-form" class="row wrap">
            <input class="input" style="flex:1 1 260px" id="path" placeholder="/mnt/c/Users/you/Documents/Sound Recordings/Recording.m4a" spellcheck="false">
            <button class="btn primary" type="submit">Import</button>
          </form>
          <div id="path-result"></div>
        </section>
        <section class="card card-pad stack">
          <div><h2>${icon('upload')} Drop files</h2><p class="muted small">Audio or video in any usual format (m4a, mp3, wav, flac, ogg, mp4, mkv, webm…), several at once if you like, or a zip of the backup folder.</p></div>
          <label class="drop" id="drop">
            ${icon('upload')}<div style="margin-top:6px"><strong>Drop audio, video or a backup .zip here</strong> or click to choose</div>
            <input type="file" id="file" multiple hidden>
          </label>
          ${signedIn ? html`<div class="up-where row wrap">
            <label class="field" id="up-where-field" hidden>Where they go<select class="select" id="up-where"></select><span class="hint" id="up-where-hint"></span></label>
            <label class="field" id="up-who-field">Who can see them<select class="select" id="up-who">${shareChoices(myGroups(about)).map(([v, words]) => html`<option value="${v}">${words}</option>`)}</select>
              <span class="hint">The sessions they make; a file imported before keeps the session it made then, as it is.</span></label></div>` : ''}
          <div id="up-progress" hidden><div class="row small muted"><span id="up-label">Uploading…</span></div><div class="progress"><div id="up-bar" style="width:0"></div></div></div>
          <div id="up-result"></div>
        </section>
      </div>
      <div style="margin-top:14px"><label class="toggle"><input type="checkbox" id="auto" checked>Transcribe audio and video files as they are imported (with the default model)</label></div>
      <section class="card card-pad" style="margin-top:18px" ${signedIn ? 'hidden' : ''}>
        <h2>Or use the backup folder as the library</h2>
        <p class="muted">The library uses the same layout as the phone's backup folder, so you can point it at that folder directly (for example one synced to this PC) in <a href="#/settings/about">Settings</a>.${s.library ? html` Current library: <span class="mono">${s.library}</span>` : ''}</p>
      </section>`);
    const drop = $('#drop', el), file = $('#file', el), auto = $('#auto', el), whereBox = $('#up-where', el), whoBox = $('#up-who', el);
    /** Shows the session a file became, unless this page was left in the meantime. */
    const open = (res, into = null) => { if (drop.isConnected) location.hash = uploadedHash(res, into); };
    /** The team the files go into ({id, name}), or null for the person's own Library. */
    const into = () => {
      const t = whereBox && whereBox.value && teamLibraries ? teamLibraries.teams.find((x) => x.id === whereBox.value) : null;
      return t ? { id: t.id, name: teamName(t) } : null;
    };
    const whereSaid = () => {
      if (!whereBox) return;
      const t = into();
      $('#up-where-hint', el).textContent = t ? `${t.name}'s from the start: everybody on the team can open them and change what is in them.` : 'Your own Library.';
      $('#up-who-field', el).hidden = !!t;
    };
    if (whereBox) {
      whereBox.addEventListener('change', whereSaid);
      loadTeamLibraries().then((known) => {
        if (!whereBox.isConnected) return;
        const choices = whereChoices(known ? known.teams : []);
        whereBox.innerHTML = out(choices.map(([v, words]) => html`<option value="${v}" ${v === asked ? 'selected' : ''}>${words}</option>`));
        $('#up-where-field', el).hidden = choices.length < 2;
        whereSaid();
      }).catch(() => { /* the person's own Library, then */ });
    }
    $('#path-form', el).addEventListener('submit', async (e) => {
      e.preventDefault();
      const box = $('#path-result', el);
      const path = $('#path', el).value.trim();
      if (!path) return;
      box.innerHTML = '<div class="result">Importing…</div>';
      try {
        // A media file answers with its session; a backup with what was added and updated.
        const res = await api('/import/path', { method: 'POST', json: { path, transcribe: auto.checked } });
        box.innerHTML = out(res.id ? mediaResultHtml(res) : resultHtml(res));
        if (res.id) open(res);
      } catch (err) { box.innerHTML = out(html`<div class="result err">${err.message}</div>`); }
    });
    const prog = $('#up-progress', el), bar = $('#up-bar', el), label = $('#up-label', el), box = $('#up-result', el);
    /** Sends one file as a request body, showing how far it is; resolves with the server's answer. */
    const send = (f, url) => new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', url);
      xhr.setRequestHeader('X-AudioCool', '1');
      xhr.setRequestHeader('Content-Type', f.type || 'application/octet-stream');
      xhr.upload.onprogress = (e) => { if (e.lengthComputable) { bar.style.width = `${(e.loaded / e.total) * 100}%`; label.textContent = `Uploading ${f.name}… ${Math.round((e.loaded / e.total) * 100)}%`; } };
      // All sent: now it is checked and stored (converted if need be), which has no percentage.
      xhr.upload.onload = () => { label.textContent = `Importing ${f.name}…`; bar.parentNode.classList.add('indet'); };
      xhr.onload = () => {
        let res = null; try { res = JSON.parse(xhr.responseText); } catch (e) { /* ignore */ }
        if (xhr.status >= 200 && xhr.status < 300 && res) resolve(res);
        else reject(new Error((res && res.error) || `Upload failed (${xhr.status})`));
      };
      xhr.onerror = () => reject(new Error('Upload failed'));
      xhr.send(f);
    });
    const queue = [];
    let running = false;
    /** Imports the files one after another: a .zip as a backup, anything else as audio or video. */
    const upload = async (files) => {
      queue.push(...files);
      if (running || !queue.length) return;
      running = true;
      box.innerHTML = '';
      const sessions = [];
      let count = 0;
      while (queue.length) {
        const f = queue.shift();
        count += 1;
        prog.hidden = false; bar.style.width = '0'; bar.parentNode.classList.remove('indet'); label.textContent = `Uploading ${f.name}…`;
        const zip = /\.zip$/i.test(f.name), team = into(), shares = whoBox ? choiceShares(whoBox.value, myGroups(about)) : [];
        const query = uploadQuery(zip ? {} : { name: f.name, modified: f.lastModified || '', transcribe: auto.checked ? '1' : '0' }, team ? team.id : '', shares);
        try {
          const res = await send(f, `/ui/api/import/${zip ? 'zip' : 'media'}${query.toString() ? `?${query}` : ''}`);
          if (!zip) sessions.push({ res, team });
          box.insertAdjacentHTML('beforeend', out(zip ? resultHtml(res, team) : mediaResultHtml(res, team)));
        } catch (err) {
          box.insertAdjacentHTML('beforeend', out(html`<div class="result err">${f.name}: ${err.message}</div>`));
        }
      }
      prog.hidden = true; running = false; file.value = '';
      if (count === 1 && sessions.length === 1) open(sessions[0].res, sessions[0].team);
    };
    file.addEventListener('change', () => upload([...file.files]));
    ['dragenter', 'dragover'].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add('over'); }));
    ['dragleave', 'drop'].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove('over'); }));
    drop.addEventListener('drop', (e) => upload([...e.dataTransfer.files]));
  };

  // ---------------------------------------------------------------------------------------
  // Pair

  /** When a person's pairing code or agent token stops working, in words (``codesLapseAt`` in
   * ``signedIn``, the moment in ms the server gives where they lapse: once the person hasn't
   * signed in through the browser for a while), as a line and the rest, with what puts it off:
   * [line, rest]. null where it doesn't lapse. */
  function lapseParts(at, what) {
    const ms = typeof at === 'number' ? at : NaN;
    if (!Number.isFinite(ms)) return null;
    if (ms <= Date.now()) return [`${what} has stopped working (since ${fmtDate(ms)}).`, ''];
    const days = Math.ceil((ms - Date.now()) / 86400000);
    return [`${what} works until ${fmtDate(ms)} (${days === 1 ? 'a day' : `${days} days`} from now).`,
      'Each time you sign in here through the browser, that is put off again; without that, it stops working then. It stops at once if a sign-in shows that your account may no longer use this server.'];
  }
  /** The same in a few sentences; '' where it doesn't lapse. */
  function lapseWords(at, what) {
    const parts = lapseParts(at, what);
    return parts ? parts.filter(Boolean).join(' ') : '';
  }

  /** For an admin's list of people: whether a person's pairing code and agent token work, in
   * words, from what the server says of each (``refusedAt``: when a browser sign-in of theirs
   * was refused, which stopped them at once; ``lapsesAt``: when they stop, or stopped, without a
   * browser sign-in; ``lapsed``: whether they have stopped now, by the server's clock;
   * ``browserAt``: the last one): a line and the rest, [line, rest]. null where nothing is known
   * or they don't lapse. Where the server pairs no phone (``pairing`` false: pairingOn), of their
   * agent token alone, and nothing for somebody who lets no agent in (``agents``), who has none. */
  function accountCodesWords(a, pairing = true) {
    if (!pairing && a.agents !== true) return null;
    const what = pairing ? 'Their pairing code and agent token' : 'Their agent token', again = pairing ? 'They work again' : 'It works again';
    if (typeof a.refusedAt === 'number') {
      return [`${what} stopped working on ${fmtDateTime(a.refusedAt)}: their sign-in through the browser was refused.`,
        `Their account isn't in the users group any more. ${again} once a sign-in of theirs is let in.`];
    }
    if (typeof a.lapsesAt !== 'number') return null;
    const since = typeof a.browserAt === 'number' ? `since ${fmtDate(a.browserAt)}` : 'since their space was made';
    if (a.lapsed === true) return [`${what} stopped working on ${fmtDate(a.lapsesAt)}: they haven't signed in through the browser ${since}.`, `${again} once they do.`];
    return [`${what} ${pairing ? 'work' : 'works'} until ${fmtDate(a.lapsesAt)}.`,
      `Last signed in through the browser: ${typeof a.browserAt === 'number' ? fmtDate(a.browserAt) : 'never; counted from when their space was made'}. Each sign-in through the browser puts that off.`];
  }

  /** The card of Settings › People that lists the people who signed up themselves (``list``: of
   * /ui/api/admin/signups), for an admin: who waits to be let in, oldest first, each with their
   * name, address and when they signed up, and Let in and Turn away; then who was turned away,
   * with when and by whom, and Let in. ``opened``: the ids of the folds that are open (foldHint's). */
  function signupsCard(list, opened = []) {
    const waiting = (list && Array.isArray(list.waiting) && list.waiting) || [], away = (list && Array.isArray(list.turnedAway) && list.turnedAway) || [];
    const line = (p, turned) => html`<div class="account signup" data-signup-of="${p.id}">
        <div class="account-top"><div class="grow"><div><strong>${p.name || p.username}</strong>${p.name ? html` <span class="muted small">${p.username}</span>` : ''}</div>
            <div class="muted small">${p.email ? html`<span class="signup-address">${p.email}</span> · ` : ''}${turned
              ? `Turned away${typeof p.at === 'number' ? ` on ${fmtDateTime(p.at)}` : ''}${p.by ? ` by ${p.by}` : ''}`
              : `Signed up${typeof p.createdAt === 'number' ? ` on ${fmtDateTime(p.createdAt)}` : ''}`}</div></div>
          <div class="row wrap account-acts"><button class="btn sm primary" type="button" data-let-in="${p.id}">Let in…</button>
            ${turned ? '' : html`<button class="btn sm danger" type="button" data-turn-away="${p.id}">Turn away…</button>`}</div></div></div>`;
    return html`<div><h2>Waiting to be let in</h2>
        ${foldHint('signups', 'People who sign up themselves wait here until an admin lets them in.',
          'Nothing has checked that an address is theirs, so let in only somebody you know. Let in puts them in the users group: they are in at their next sign-in, which the page they wait on has a way to (Check again). Turn away keeps them out and tells them so; they are listed under Turned away, and can still be let in from there.',
          opened.includes('signups'))}</div>
      ${waiting.length ? html`<div class="accounts" id="signups-waiting">${waiting.map((p) => line(p, false))}</div>` : html`<p class="muted small" id="signups-waiting">Nobody is waiting.</p>`}
      ${away.length ? html`<div><h3>Turned away</h3><div class="accounts" id="signups-away">${away.map((p) => line(p, true))}</div></div>` : ''}`;
  }

  /** When the signed-in person's codes lapse (ms), from what the server said of them; null otherwise. */
  const codesLapseAt = (...from) => {
    for (const x of from) if (x && x.signedIn && typeof x.signedIn.codesLapseAt === 'number') return x.signedIn.codesLapseAt;
    return null;
  };

  routes.pair = async (el, r) => {
    // Where the server pairs no phone (pairingOn), its address is answered as an unknown one's,
    // and no code is asked for.
    const about = await loadInfo().catch(() => null);
    if (!pairingOn(about)) return routes.notfound(el, r);
    const first = await api('/pair');
    const lapsesAt = codesLapseAt(about);
    let info = first;
    let shown = 0;
    function render() {
      const code = info.codes[shown];
      el.innerHTML = out(html`
        <div class="page-head"><div><h1>Pair your phone</h1><div class="sub">The phone and this computer must be on the same Wi-Fi network.</div></div></div>
        <section class="card card-pad pair">
          <div class="qr-box">${code ? raw(code.svg) : html`<div style="width:264px;height:264px;display:grid;place-items:center;color:#555;line-height:1.4;padding:20px;text-align:center">No LAN address found. Connect this computer to Wi-Fi or Ethernet.</div>`}</div>
          <div class="stack">
            <div><h3>Pairing code</h3><div class="code" id="code">${Array.from(info.token).map((c, i) => html`<span${raw(i === 3 ? ' style="margin-right:.6em"' : '')}>${c}</span>`)}</div>
              ${lapseWords(lapsesAt, 'This code') ? html`<p class="muted small" id="pair-lapse">${lapseWords(lapsesAt, 'This code')}</p>` : ''}</div>
            <div><h3>Address</h3><div class="url-list">${info.urls.length ? info.urls.map((u, i) => html`<div class="row"><code>${u}</code>${info.urls.length > 1 ? html`<button class="btn sm ${i === shown ? 'primary' : ''}" data-show="${i}">${i === shown ? 'Shown' : 'Show QR'}</button>` : ''}</div>`) : html`<span class="muted">none found</span>`}</div></div>
            <ol class="steps">
              <li>Open AudioCool on the phone and start pairing with a desktop.</li>
              <li>Scan this QR code, or type the address and the code.</li>
              <li>If the phone can't connect, allow port ${info.port} through the Windows firewall (below).</li>
            </ol>
            <div class="row wrap">
              <button class="btn" id="copy">${icon('copy')}Copy code</button>
              <button class="btn danger" id="reset">${icon('refresh')}New code…</button>
            </div>
          </div>
        </section>
        <section class="card card-pad" style="margin-top:18px">
          <h2>Windows firewall (one time)</h2>
          <p class="muted">With WSL's mirrored networking the phone connects to this PC's own address, so two firewalls must let port ${info.port} in: Windows Defender Firewall and the Hyper-V firewall that guards WSL. Run in <strong>PowerShell as Administrator</strong>:</p>
          <pre class="cmd">New-NetFirewallRule -DisplayName "AudioCool Desktop" -Direction Inbound -Protocol TCP -LocalPort ${info.port} -Action Allow

New-NetFirewallHyperVRule -Name "AudioCool-Desktop" -DisplayName "AudioCool Desktop (WSL)" -Direction Inbound \`
  -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol TCP -LocalPorts ${info.port}</pre>
          <p class="muted small" style="margin-top:10px">Still no luck? Check that the phone is on the same Wi-Fi and that Windows treats it as a <em>Private</em> network. docs/desktop/run.md, "Let the phone in through the Windows firewall", has more (including how to undo these rules).</p>
        </section>`);
      $('#copy', el).addEventListener('click', async () => { try { await navigator.clipboard.writeText(info.token); toast('Code copied'); } catch (e) { toast(info.token); } });
      $('#reset', el).addEventListener('click', async () => {
        if (!confirm('Make a new pairing code? Phones paired with the old code will have to pair again.')) return;
        try { info = await api('/pair/reset', { method: 'POST' }); render(); toast('New pairing code made'); } catch (e) { toast(e.message, 'err'); }
      });
      $$('[data-show]', el).forEach((b) => b.addEventListener('click', () => { shown = Number(b.dataset.show); render(); }));
    }
    render();
  };

  // ---------------------------------------------------------------------------------------
  // Teams: on a server people sign in to

  /** The teams a person is in (/ui/api/teams), each with its people when it is opened; for its
   * owners, adding people, making them owners and taking them off; leaving one; and making a
   * team where the server lets them. A team is a group of the sign-in service under the server's
   * teams group, and being in it is what a meeting shared with it goes by. Where teams aren't
   * made or changed from here, the groups the server says the person is in are shown as they are.
   * The server refuses what isn't the person's to do (taking off a team's last owner, say), and
   * its words are shown where it was asked. */
  routes.teams = async (el) => {
    el.innerHTML = '<div class="skeleton"></div><div class="skeleton"></div>';
    const about = INFO || (await loadInfo());
    const me = about && about.signedIn;
    // (The single-user app has no such page, as it had none before.)
    if (!me) return routes.notfound(el);
    let list = null; // the server's answer: {teams, canCreate}; null where it has no teams to manage
    let off = ''; // why not, in words
    const open = new Map(); // a team's id: its people (GET /teams/{id}), for each team that is open
    const said = new Map(); // a team's id: the server's words for what it last refused, or '' (asking)
    const found = new Map(); // a team's id: the logins its search found
    const foundFor = new Map(); // a team's id: what was typed (trimmed) that they were found for
    let making = false, madeSaid = '', madeName = ''; // the form for a team: open, what the server said of it, the name typed
    const groups = myGroups(about);
    const inToken = (path) => groups.some((g) => g.path === path);
    const nameOf = (p) => p.name || p.username || 'Somebody';
    const headcount = (n) => `${n} ${n === 1 ? 'person' : 'people'}`;

    async function load() {
      try {
        const got = await api('/teams');
        list = { teams: Array.isArray(got && got.teams) ? got.teams.filter((t) => t && t.id) : [], canCreate: !!(got && got.canCreate) };
        off = '';
      } catch (e) {
        list = null;
        off = e.status === 404 ? 'Teams aren\'t made or changed from AudioCool on this server: an admin of the sign-in service sets up its groups.'
          : `The teams can't be had just now: ${e.message}`;
      }
    }

    /** A team's people, and what its owners (and the person) can do with them. */
    function body(t) {
      const team = open.get(t.id), words = said.get(t.id);
      if (!team) return html`<div class="team-body">${words ? html`<p class="err-text small" role="alert" data-team-said="${t.id}">${words}</p>` : html`<p class="muted small">Asking who is in it…</p>`}</div>`;
      const people = teamPeople(team), owners = people.filter((p) => p.owner).length;
      const manage = !!team.canManage;
      const self = (p) => !!p.username && p.username === me.username;
      return html`<div class="team-body">
        <div class="team-people">${people.length ? people.map((p) => html`<div class="team-person" data-person="${p.id}">
            <span class="share-who">${icon('user')}<span><span class="share-name">${nameOf(p)}${self(p) ? ' (you)' : ''}</span><span class="desc">${p.username || ''}</span></span></span>
            ${p.owner ? html`<span class="badge accent" title="${owners === 1 ? 'Its only owner: a team keeps one at least' : 'Adds and takes off people, and makes owners'}">Owner</span>` : ''}
            <span class="grow"></span>
            ${manage ? html`<button class="btn sm" type="button" data-team-owner="${p.owner ? '0' : '1'}" data-team="${t.id}" data-user="${p.id}">${p.owner ? 'Not an owner' : 'Make an owner'}</button>` : ''}
            ${manage && !self(p) ? html`<button class="btn sm danger" type="button" data-team-drop="${p.id}" data-team="${t.id}" data-name="${nameOf(p)}">Take off</button>` : ''}
            ${self(p) ? html`<button class="btn sm" type="button" data-team-leave="${p.id}" data-team="${t.id}">Leave</button>` : ''}</div>`)
          : html`<p class="muted small">Nobody is in it.</p>`}</div>
        ${words ? html`<p class="err-text small" role="alert" data-team-said="${t.id}">${words}</p>` : ''}
        ${manage ? html`<div class="team-add"><h3>Add a person</h3>
          <div class="row wrap"><input class="input" type="search" data-team-find="${t.id}" placeholder="A name or a username" aria-label="A person to add to ${t.name}" autocomplete="off" spellcheck="false">
            <label class="toggle"><input type="checkbox" data-team-as-owner="${t.id}">as an owner</label></div>
          <div class="share-found" data-team-found="${t.id}"></div>
          <p class="muted small">Anybody with a login on this server. A change counts for what is shared with the team from that person's next sign-in.</p></div>` : ''}
        ${me.admin ? html`<div class="row"><span class="grow"></span><button class="btn sm danger" type="button" data-team-delete="${t.id}" data-name="${t.name}">${icon('trash')}Delete the team…</button></div>` : ''}
      </div>`;
    }

    /** A team as its row says it: its name, how many are in it, and the person's part in it. */
    function teamCard(t) {
      const isOpen = open.has(t.id) || said.has(t.id);
      const part = t.owner ? 'you are an owner' : t.member ? 'you are in it' : 'you see it as an admin';
      const later = t.member && !inToken(t.path) ? ' · counts for sharing from your next sign-in' : '';
      return html`<section class="card team ${isOpen ? 'open' : ''}" data-team-card="${t.id}">
        <button class="team-head" type="button" data-team-open="${t.id}" aria-expanded="${isOpen ? 'true' : 'false'}">
          <span class="ended-icon">${icon('team')}</span>
          <span class="grow"><strong>${t.name || groupName(t.path)}</strong><span class="muted small"> · ${headcount(Number(t.members) || 0)} · ${part}${later}</span></span>
          ${icon('down')}</button>
        ${isOpen ? body(t) : ''}
      </section>`;
    }

    function draw() {
      const page = $('#teams-page', el);
      if (!page) return;
      found.clear(); foundFor.clear(); // (the boxes are drawn empty again, without what they found)
      const teams = list ? list.teams : [];
      const mine = teams.filter((t) => t.member || t.owner), others = teams.filter((t) => !(t.member || t.owner));
      // (Their groups that are neither teams nor the users and admins groups, which everybody and
      // the admins are in: what a meeting can be shared with besides a team.)
      const notTeams = groups.filter((g) => g && g.path && !g.users && !g.admins && !(g.team || teams.some((t) => t.path === g.path)));
      page.innerHTML = out(html`
        <div class="page-head"><div><h1>Teams</h1><div class="sub">You are ${groupsWords(list ? mine.map((t) => ({ name: t.name || groupName(t.path), path: t.path, team: true })) : groups.filter((g) => g.team))} · a meeting shared with a team is shared with everybody in it</div></div>
          <div class="spacer"></div>
          ${list && list.canCreate ? html`<button class="btn primary" type="button" id="team-make">${icon('plus')}Make a team</button>` : ''}</div>
        ${making ? html`<form class="card card-pad stack team-new" id="team-new">
          <label class="field">Name of the team<span class="hint">You are its first owner. Its name is how it is shared with, and nobody can change it here later.</span>
            <input class="input" id="team-name" maxlength="60" autocomplete="off" spellcheck="false" required value="${madeName}"></label>
          ${madeSaid ? html`<p class="err-text small" role="alert" id="team-new-said">${madeSaid}</p>` : ''}
          <div class="row"><button class="btn primary" type="submit">Make the team</button><button class="btn ghost" type="button" id="team-new-cancel">Cancel</button></div></form>` : ''}
        ${off ? html`<div class="card card-pad stack" id="teams-off"><p class="small">${off}</p>
          ${groups.length ? html`<div class="team-people">${groups.map((g) => html`<div class="team-person"><span class="share-who">${icon('team')}<span><span class="share-name">${g.name || groupName(g.path)}</span><span class="desc mono">${g.path}</span></span></span>
            <span class="grow"></span>${g.team ? html`<span class="badge">team</span>` : ''}${g.owner ? html`<span class="badge accent">Owner</span>` : ''}</div>`)}</div>`
            : html`<p class="muted small">The sign-in service says you are in no group.</p>`}</div>` : ''}
        ${list && !mine.length ? html`<div class="card card-pad" id="teams-none"><p class="small">You are in no team yet. ${list.canCreate ? 'Make one, or ask' : 'Ask'} the owner of a team to add you.</p></div>` : ''}
        ${mine.map(teamCard)}
        ${others.length ? html`<h2 class="group-label">Other teams on this server</h2><p class="muted small">You see them as an admin of this server.</p>${others.map(teamCard)}` : ''}
        ${list && notTeams.length ? html`<h2 class="group-label">Your other groups</h2>
          <div class="card card-pad small" id="other-groups"><p>${notTeams.map((g) => groupCalled(g.path, groups, g.name)).join(', ')}.</p>
            <p class="muted">An admin of the sign-in service puts people in them. A meeting can be shared with them too.</p></div>` : ''}`);
      if (making) { const box = $('#team-name', page); if (box) { box.focus(); box.select(); } }
    }

    /** Asks for a team's people (and draws its card), or puts them away. */
    async function toggle(id) {
      if (open.has(id) || said.has(id)) { open.delete(id); said.delete(id); found.delete(id); foundFor.delete(id); draw(); return; }
      said.set(id, '');
      draw();
      try { open.set(id, await api(`/teams/${encodeURIComponent(id)}`)); said.delete(id); } catch (e) { said.set(id, sentence(e.message)); }
      draw();
    }
    /** Sends a change to a team's people, and draws it as the server then has it. */
    async function change(id, path, opts, done) {
      try {
        const got = await api(`/teams/${encodeURIComponent(id)}${path}`, opts);
        said.delete(id);
        if (got && got.id) {
          open.set(id, got);
          const t = list && list.teams.find((x) => x.id === id);
          if (t) Object.assign(t, { owner: !!got.owner, member: !!got.member, canManage: !!got.canManage, members: teamPeople(got).length });
        }
        if (done) toast(done);
        return true;
      } catch (e) {
        // (The server's own words: "a team keeps one owner at least", say.)
        if (open.has(id)) said.set(id, sentence(e.message)); else toast(e.message, 'err');
        return false;
      } finally { draw(); }
    }

    let searching = 0, searchTimer = 0;
    const findBox = (id) => $(`[data-team-find="${CSS.escape(id)}"]`, el);
    /** Looks for logins to add to a team by what is typed. ``enter``: Enter was pressed before
     * this was found, and adds what it finds where enterPicks says so, if the box still says the same. */
    async function search(id, q, enter = false) {
      const mine = ++searching, box = () => $(`[data-team-found="${CSS.escape(id)}"]`, el);
      const words = q.trim();
      if (words.length < 2) { found.set(id, []); foundFor.set(id, words); if (box()) box().innerHTML = ''; return; }
      let people = [];
      try { people = loginsOf(await api(`${LOGINS}?q=${encodeURIComponent(words)}`)); } catch (e) {
        if (mine !== searching) return;
        found.set(id, []); foundFor.delete(id);
        if (box()) box().innerHTML = out(html`<p class="err-text small">${e.message}</p>`);
        return;
      }
      if (mine !== searching) return;
      const inIt = new Set(teamPeople(open.get(id)).map((p) => p.id));
      const hits = people.filter((p) => !inIt.has(p.id)).slice(0, 12);
      found.set(id, hits); foundFor.set(id, words);
      if (box()) box().innerHTML = out(hits.length ? hits.map((p, i) => html`<button type="button" data-team-add="${i}" data-team="${id}"><span class="share-who">${icon('user')}<span><span class="share-name">${nameOf(p)}</span><span class="desc">${p.username || ''}</span></span></span><span class="desc">Add</span></button>`)
        : html`<p class="muted small">Nobody with a login here, who isn't in it already, matches “${words}”.</p>`);
      if (enter && findBox(id)) addPerson(id, enterPicks(hits, words, findBox(id).value));
    }
    /** Adds a person the search found to a team, as an owner where that is ticked. */
    async function addPerson(id, p) {
      if (!p) return;
      const owner = !!$(`[data-team-as-owner="${CSS.escape(id)}"]`, page)?.checked;
      found.set(id, []); foundFor.delete(id);
      if (findBox(id)) findBox(id).value = '';
      if (await change(id, '/members', { method: 'POST', json: { user: p.id, owner } }, `${nameOf(p)} is in the team now${owner ? ', as an owner' : ''}`)) findBox(id)?.focus();
    }

    el.innerHTML = '<div class="teams-page settings" id="teams-page"></div>';
    const page = $('#teams-page', el);
    // (On the page's own element, which goes with the page.)
    page.addEventListener('click', async (e) => {
      const b = e.target.closest('button');
      if (!b || b.disabled) return;
      const id = b.dataset.team;
      if (b.dataset.teamOpen) { toggle(b.dataset.teamOpen); return; }
      if (b.id === 'team-make') { making = !making; madeSaid = ''; madeName = ''; draw(); return; }
      if (b.id === 'team-new-cancel') { making = false; madeSaid = ''; madeName = ''; draw(); return; }
      if (b.dataset.teamOwner != null) {
        const p = teamPeople(open.get(id)).find((x) => x.id === b.dataset.user);
        b.disabled = true;
        change(id, '/members', { method: 'POST', json: { user: b.dataset.user, owner: b.dataset.teamOwner === '1' } },
          p ? `${nameOf(p)} ${b.dataset.teamOwner === '1' ? 'is an owner now' : 'is no longer an owner'}` : 'Saved');
        return;
      }
      if (b.dataset.teamDrop) {
        if (!confirm(`Take ${b.dataset.name} off the team? What is shared with the team is no longer theirs to see, from their next request.`)) return;
        b.disabled = true;
        change(id, `/members/${encodeURIComponent(b.dataset.teamDrop)}`, { method: 'DELETE' }, `${b.dataset.name} is off the team`);
        return;
      }
      if (b.dataset.teamLeave) {
        if (!confirm('Leave the team? What is shared with it is no longer yours to see, and only an owner can add you again.')) return;
        b.disabled = true;
        if (await change(id, `/members/${encodeURIComponent(b.dataset.teamLeave)}`, { method: 'DELETE' }, 'You have left the team')) {
          open.delete(id);
          await load();
          draw();
        }
        return;
      }
      if (b.dataset.teamAdd != null) {
        const p = (found.get(id) || [])[Number(b.dataset.teamAdd)];
        if (!p) return;
        b.disabled = true;
        await addPerson(id, p);
        return;
      }
      if (b.dataset.teamDelete) {
        if (!confirm(`Delete the team ${b.dataset.name}? Its people stay; what was shared with it is no longer shared with them. This can't be undone.`)) return;
        b.disabled = true;
        try { await api(`/teams/${encodeURIComponent(b.dataset.teamDelete)}`, { method: 'DELETE' }); toast(`${b.dataset.name} deleted`); open.delete(b.dataset.teamDelete); said.delete(b.dataset.teamDelete); }
        catch (err) { said.set(b.dataset.teamDelete, sentence(err.message)); }
        await load();
        draw();
      }
    });
    page.addEventListener('input', (e) => {
      const id = e.target.dataset && e.target.dataset.teamFind;
      if (id == null) return;
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => search(id, e.target.value), 250);
    });
    page.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && e.target.dataset && e.target.dataset.teamFind != null) {
        e.preventDefault();
        // Enter adds the one person found for what the box says now (enterPicks). Pressed before
        // that has been found, it is looked for at once, and what is found then is what it adds.
        const id = e.target.dataset.teamFind, typed = e.target.value;
        if (foundFor.get(id) === typed.trim()) { addPerson(id, enterPicks(found.get(id), foundFor.get(id), typed)); return; }
        clearTimeout(searchTimer);
        search(id, typed, true);
      }
    });
    page.addEventListener('submit', async (e) => {
      if (e.target.id !== 'team-new') return;
      e.preventDefault();
      const name = $('#team-name', page).value.replace(/\s+/g, ' ').trim();
      if (!name) return;
      madeName = name;
      $$('button', e.target).forEach((x) => { x.disabled = true; });
      try {
        const made = await api('/teams', { method: 'POST', json: { name } });
        making = false; madeSaid = ''; madeName = '';
        toast(`${(made && made.name) || name} made: you are its owner`);
        await load();
        if (made && made.id) open.set(made.id, made);
      } catch (err) { madeSaid = sentence(err.message); }
      draw();
    });
    await load();
    draw();
    return null;
  };

  // ---------------------------------------------------------------------------------------
  // Settings
  //
  // In sections, one shown at a time, each at an address of its own (#/settings for the first,
  // #/settings/<key> for any other), with a menu of them at the side that is a row of tabs on a
  // narrow window. Every section is drawn as the page opens, and going to another only shows it:
  // nothing typed in one goes by looking at another. A section's form saves its own fields, and
  // of those only what changed. A hint is a line, with the rest of what there is to say folded
  // under its "More"; the voice library is a line for each person, which opens on the rest.

  /** The sections of Settings a person gets, in the order of the menu, as [key, name]: People
   * (the spaces on the server) is an admin's alone, and what is the computer's is called This
   * server where people sign in to it. ``signedIn``: of /info or /settings (null on the
   * single-user app). Where the server pairs no phone (``pairing`` false: pairingOn), the phone's
   * and the agents' section is the agents' alone, at an address of its own (#/settings/agents). */
  function settingsSections(signedIn, pairing = true) {
    return [['you', 'You'], ['transcription', 'Transcription'], ['voices', 'Voices'], ['summaries', 'Summaries'],
      pairing ? ['phone', 'Phone and agents'] : ['agents', 'Agents'],
      ...(signedIn && signedIn.admin ? [['people', 'People']] : []), ['about', signedIn ? 'This server' : 'This computer']];
  }
  /** Where a section of Settings is (``key``, of the person's ``sections``): the first at
   * #/settings, any other at #/settings/<key>. */
  function settingsHash(key, sections) {
    return key === sections[0][0] ? '#/settings' : `#/settings/${encodeURIComponent(key)}`;
  }
  /** The section an address of Settings shows (``args``, parseHash's after "settings"): the one it
   * names, of the person's ``sections``; the first for #/settings and for any address that names
   * none of theirs (People, say, for somebody who isn't an admin). */
  function settingsShown(args, sections) {
    const named = Array.isArray(args) && args.length === 1 ? args[0] : null;
    return (sections.find(([key]) => key === named) || sections[0])[0];
  }
  /** The fields each section's form saves, by the names /ui/api/settings has for them. */
  const SECTION_FIELDS = { you: ['yourName', 'glossary'], transcription: ['defaultModel', 'liveModel'], about: ['name', 'library'] };
  /** What saving a section sends: of its fields (``keys``), those whose value in the form
   * (``now``) isn't the one saved (``saved``). Nothing of another section's, changed or not. */
  function sectionChanges(now, saved, keys) {
    return Object.fromEntries(keys.filter((k) => Object.prototype.hasOwnProperty.call(now, k) && now[k] !== saved[k]).map((k) => [k, now[k]]));
  }
  /** What a Save in any section of Settings sends: what changed in every section (sectionChanges
   * of all their fields), as the page's one Save did before it had sections, so that a change
   * left in a section not shown isn't lost; and the sections it is in (``sections``, in the
   * menu's order), each of which then says it is saved. */
  function settingsChanges(now, saved) {
    const changes = sectionChanges(now, saved, Object.values(SECTION_FIELDS).flat());
    const has = (k) => Object.prototype.hasOwnProperty.call(changes, k);
    return { changes, sections: Object.keys(SECTION_FIELDS).filter((key) => SECTION_FIELDS[key].some(has)) };
  }

  /** A hint of a line, with the rest of what there is to say (``rest``, if any) folded under it
   * and opened by its "More" (``id`` names it; ``open``: whether it is open). Its line is at
   * #hint-<id>, for a field to be described by. ``cls``: the class of its words. */
  function foldHint(id, line, rest, open = false, cls = 'hint') {
    if (!rest) return html`<div class="${cls}" id="hint-${id}">${line}</div>`;
    return html`<div class="fold"><div class="${cls}" id="hint-${id}">${line} <button class="link more" type="button" data-more="${id}" aria-expanded="${open ? 'true' : 'false'}" aria-controls="more-${id}">${open ? 'Less' : 'More'}</button></div>
      <div class="${cls} more-text" id="more-${id}" ${open ? '' : 'hidden'}>${rest}</div></div>`;
  }

  /** How much of a voice's speech there is (seconds), rounded down to the second as everything
   * of a voice's is (wholeSeconds): "45 s", "4 min 10 s", "1 h 5 min". */
  function speechLength(seconds) {
    const t = wholeSeconds(seconds), h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), sec = t % 60;
    if (t < 60) return `${t} s`;
    if (!h) return sec ? `${m} min ${sec} s` : `${m} min`;
    return m ? `${h} h ${m} min` : `${h} h`;
  }
  /** A person of the voice library in a line (``p``, of /ui/api/people), as their row in Settings
   * says it while it is closed: what is kept of their voice and how much speech that is, and the
   * ways it is known where there is more than one, or the one isn't a meeting's sound: "3
   * voiceprints, 2 samples, 4 min 10 s of speech, known 2 ways". */
  function voiceLine(p) {
    const prints = (p.prints || []).length, samples = (p.samples || []).length, ways = Array.isArray(p.profiles) ? p.profiles : [];
    const known = ways.length > 1 ? `known ${ways.length} ways` : ways.length === 1 && ways[0].band !== 'wide' ? `known ${BAND_ON[ways[0].band] || 'one way'}` : '';
    return [prints ? plural(prints, 'voiceprint') : '', samples ? plural(samples, 'sample') : '', `${speechLength(p.seconds)} of speech`, known].filter(Boolean).join(', ');
  }
  /** How a print or sample (``x``, of /ui/api/people) sounded, in a few words, from what was
   * measured of the speech it is made of: a phone line or the full sound (``heard.band``), its
   * signal-to-noise ratio within the speech (``quality.stnrDb``) and how alike its pieces are to
   * each other (``quality.agreement``, their mean cosine). "Not measured" for one kept before
   * any of that was. */
  function soundWords(x) {
    const heard = (x && x.heard) || {}, q = (x && x.quality) || {};
    const said = [heard.band === 'narrow' ? 'phone line' : heard.band === 'wide' ? 'full sound' : '',
      Number.isFinite(q.stnrDb) ? `${Math.round(q.stnrDb)} dB signal to noise` : '',
      Number.isFinite(q.agreement) ? `pieces ${q.agreement.toFixed(2)} alike` : ''].filter(Boolean);
    return said.length ? said.join(', ') : 'sound not measured';
  }
  /** What there is to play of prints and samples (``entries``, of /ui/api/people), one after
   * another: the addresses of their clips, each one's seconds, and the seconds of all of them. */
  function clipQueue(entries) {
    const clips = (entries || []).flatMap((x) => (x && Array.isArray(x.clips) ? x.clips : [])).filter((c) => c && c.url);
    const lengths = clips.map((c) => Number(c.seconds) || 0);
    return { urls: clips.map((c) => c.url), lengths, seconds: lengths.reduce((a, b) => a + b, 0) };
  }
  /** Seconds as minutes and seconds (0:45, 2:00), for a Play button. */
  function clipClock(seconds) {
    const t = Math.max(0, Math.floor((seconds || 0) + 1e-6));
    return `${Math.floor(t / 60)}:${pad2(t % 60)}`;
  }
  /** A Play button for what ``q`` holds (clipQueue's, or one address and its seconds), named
   * ``label`` for those who can't see it: its length, which counts on as it plays (the Voices
   * section's player plays it). */
  function playButton(q, label) {
    const seconds = q.lengths.reduce((a, n) => a + (n || 0), 0);
    return html`<button class="play-clip" type="button" data-play="${q.urls.join(' ')}" data-seconds="${q.lengths.join(' ')}" aria-pressed="false" aria-label="Play ${label}" title="Play ${label}, ${clipClock(seconds)}">${icon('play')}<span>${clipClock(seconds)}</span></button>`;
  }
  /** What is to be said of a print's or sample's clip (``x``), or '' for nothing: where it has
   * none, why (its meeting has been deleted; its speech couldn't be cut from it, ``clipTrouble``;
   * or it hasn't been yet); where it was cut later from a transcript that has changed since, how
   * much of the voice's speech there is now against what the print was made of. */
  function clipNote(x) {
    const q = clipQueue([x]);
    if (!q.urls.length) {
      if (x.meeting === false) return 'its meeting has been deleted: nothing to play';
      return x.clipTrouble ? `nothing to play: ${x.clipTrouble}` : 'nothing to play yet: its speech is being cut from its meeting';
    }
    return x.clips.some((c) => c.transcriptChanged)
      ? `cut later from its meeting, whose transcript has changed since: ${speechLength(q.seconds)} of its speech there now, of the ${speechLength(x.seconds)} this was made of` : '';
  }

  /** What deleting a meeting says of the voiceprints and samples of the voice library made from
   * it (``n``, the session's ``who.keptFrom``), which stay with their speech: '' for none. */
  function keptWords(n) {
    if (!n) return '';
    return n === 1
      ? '\n\nA voiceprint or sample of the voice library was made from it: it stays, with up to 2 minutes of the speech it was made of, until you delete it in Settings › Voices.'
      : `\n\n${n} voiceprints or samples of the voice library were made from it: they stay, with up to 2 minutes each of the speech they were made of, until you delete them in Settings › Voices.`;
  }

  routes.settings = async (el, r) => {
    // (Left while the server was being asked, the page draws nothing: what is shown, and its
    // address, are the page gone to.)
    const here = page;
    const [s, info] = await Promise.all([api('/settings'), loadInfo()]);
    if (page !== here) return null;
    // Signed in to a server that several people use, what is the server's (its name, the model
    // for live text, the summary model) is an admin's to change, and the library folder nobody's.
    const me = s.signedIn, admin = !me || me.admin;
    const servers = admin ? '' : 'disabled';
    // Signed in, the glossary is the person's own, among their settings (when the server has it there).
    const hasGlossary = Object.prototype.hasOwnProperty.call(s, 'glossary');
    // Where the server pairs no phone, nothing here speaks of one: no section, card or hint of it.
    const pairing = pairingOn(info), words = phoneWords(pairing);
    const sections = settingsSections(me, pairing);
    const opened = new Set(); // the folds that are open (foldHint's ids): they stay open as their part of the page is drawn again
    const fold = (id, line, rest, cls) => foldHint(id, line, rest, opened.has(id), cls);
    // A speech model in a line: its name and what it runs on; what it is and what to know of it folded under that.
    const modelRow = (m) => {
      const limits = Array.isArray(m.limitations) ? m.limitations : [];
      const head = html`<span class="model-name"><strong>${m.name}</strong>${m.default ? html` <span class="badge accent">default</span>` : ''}</span>
        <span class="model-badges">${limits.length ? html`<span class="muted small">${plural(limits.length, 'limitation')}</span>` : ''}${m.loaded ? html`<span class="badge ok">loaded</span>` : ''}<span class="badge">${icon('chip')}${m.device === 'cuda' ? 'GPU' : 'CPU'}</span>${m.status ? html`<span class="badge ${m.status === 'ready' ? '' : 'warn'}">${m.status === 'ready' ? 'downloaded' : m.status}</span>` : ''}</span>`;
      if (!m.description && !limits.length) return html`<div class="model-row" data-model="${m.id}"><div class="model-line">${head}</div></div>`;
      return html`<details class="model-row" data-model="${m.id}"><summary class="model-line">${head}${icon('down')}</summary>
        <div class="model-more">${m.description ? html`<div class="muted small">${m.description}</div>` : ''}${limits.length ? html`<ul class="limits muted small">${limits.map((x) => html`<li>${x}</li>`)}</ul>` : ''}</div></details>`;
    };
    el.innerHTML = out(html`
      <div class="page-head"><div><h1>Settings</h1></div></div>
      <div class="settings-page" id="settings-page">
        <nav class="settings-nav" id="settings-nav" aria-label="Sections of Settings">${sections.map(([key, name]) => html`<a href="${settingsHash(key, sections)}" data-section="${key}">${name}</a>`)}</nav>
        <div class="settings">
          <section class="settings-section" data-section="you" hidden>
            ${me ? html`<div class="card card-pad signed-in" id="signed-in">
              <span class="account-face big" aria-hidden="true">${initials(me.name, me.username) || icon('user')}</span>
              <div class="grow"><div class="signed-in-name">${me.name || me.username}${me.admin ? html` <span class="badge accent">Admin</span>` : ''}</div>
                <div class="muted small">${me.name && me.username ? `${me.username} · ` : ''}You are <a href="#/teams" id="my-teams">${groupsWords(myGroups(s).filter((g) => g.team))}</a></div></div>
              <button class="btn" type="button" id="settings-sign-out" data-href="${signOutUrl(me, s)}">${icon('signout')}Sign out</button></div>` : ''}
            <form class="card card-pad stack" id="you-form" data-save="you">
              <div class="field"><label for="your-name">Your name</label>
                ${fold('your-name', 'What your own voice is called in the meetings you record on the Record page.', `It is the voice on your microphone there. Left empty, it is “${s.recorderLabel || 'You'}”. A change renames that voice in the meetings recorded before as well, except where you named it yourself.`)}
                <input class="input" id="your-name" value="${s.yourName || ''}" placeholder="${s.recorderLabel || 'You'}" maxlength="120" autocomplete="name" spellcheck="false" aria-describedby="hint-your-name"></div>
              ${hasGlossary ? html`<div class="field"><label for="glossary">Names and terms</label>
                ${fold('glossary', `Names and words that come up in ${me ? 'your' : 'the'} meetings, separated by commas, for the speech model to spell them ${me ? 'your' : 'this'} way.`,
                  `Such as “Ada Lovelace, Kestrel, R&D”. A model that takes none leaves them aside.${me ? ' They are yours: used for your recordings only, and nobody else on this server sees them.' : ''}`)}
                <input class="input wide" id="glossary" value="${s.glossary || ''}" maxlength="4000" autocomplete="off" spellcheck="false" aria-describedby="hint-glossary"></div>` : ''}
              <div class="row"><button class="btn primary" type="submit">Save</button><span class="muted small" id="you-saved"></span></div>
            </form>
          </section>
          <section class="settings-section" data-section="transcription" hidden>
            <form class="card card-pad stack" id="transcription-form" data-save="transcription">
              <div class="field"><label for="model">Default model</label>
                ${fold('model', words.model)}
                <select class="select" id="model" aria-describedby="hint-model">${info.models.map((m) => html`<option value="${m.id}" ${m.id === s.defaultModel ? 'selected' : ''}>${m.name}</option>`)}</select></div>
              <div class="field"><label for="live-model">Live text while recording</label>
                ${fold('live-model', `The words that show as a recording is made: the default model writes them unless another is picked here.${admin ? '' : ' Set by an admin of this server.'}`,
                  `${info.cuda ? '' : 'Without a GPU, it is the model made for the CPU whatever is picked. '}Whichever it is, the recording is transcribed again with the default model when it stops.`)}
                <select class="select" id="live-model" ${servers} aria-describedby="hint-live-model"><option value="">The default model</option>${info.models.filter((m) => (s.liveModels || []).includes(m.id)).map((m) => html`<option value="${m.id}" ${m.id === s.liveModel ? 'selected' : ''}>${m.name}</option>`)}</select></div>
              <div class="row"><button class="btn primary" type="submit">Save</button><span class="muted small" id="transcription-saved"></span></div>
            </form>
            <div class="card card-pad" id="models">
              <h2>Speech models</h2>
              <div class="model-list">${info.models.map(modelRow)}</div>
            </div>
          </section>
          <section class="settings-section" data-section="voices" hidden><div class="settings-cards" id="who"></div><audio id="voice-player" preload="none" hidden></audio></section>
          <section class="settings-section" data-section="summaries" hidden><div class="card card-pad stack" id="summaries"></div></section>
          <section class="settings-section" data-section="${pairing ? 'phone' : 'agents'}" hidden>
            ${pairing ? html`<div class="card card-pad stack" id="phone"></div>` : ''}
            <div class="card card-pad stack" id="agents"></div>
          </section>
          ${me && me.admin ? html`<section class="settings-section" data-section="people" hidden>${Object.prototype.hasOwnProperty.call(me, 'signUps') ? html`<div class="card card-pad stack" id="signups"></div>` : ''}<div class="card card-pad stack" id="accounts"></div></section>` : ''}
          <section class="settings-section" data-section="about" hidden>
            <form class="card card-pad stack" id="about-form" data-save="about">
              <div class="field"><label for="name">Computer name</label>
                ${fold('name', `${words.name(!!me)}${admin ? '' : ' Set by an admin of this server.'}`)}
                <input class="input" id="name" value="${s.name}" maxlength="60" ${servers} aria-describedby="hint-name"></div>
              ${s.library != null ? html`<div class="field"><label for="library">Library folder</label>
                ${fold('library', `${words.folder}${s.libraryOverridden ? ' (Currently set by --library / AUDIOCOOL_LIBRARY for this run.)' : ''}`)}
                <input class="input wide mono" id="library" value="${s.library}" spellcheck="false" aria-describedby="hint-library"></div>` : ''}
              ${admin ? html`<div class="row"><button class="btn primary" type="submit">Save</button><span class="muted small" id="about-saved"></span></div>` : ''}
            </form>
            <div class="card card-pad" id="about">
              <h2>AudioCool Desktop</h2>
              <dl class="kv"><dt>Version</dt><dd>${info.version}</dd><dt>API</dt><dd>${info.apiVersion}</dd>
                <dt>GPU</dt><dd>${info.cuda ? html`<strong>${info.gpu}</strong> (CUDA)` : 'None found: models run on the CPU'}</dd></dl>
            </div>
          </section>
        </div>
      </div>`);
    const root = $('#settings-page', el), nav = $('#settings-nav', el);
    // (On a narrow window, where the menu is a row of tabs that may run past its end: it fades there.)
    const fade = () => nav.classList.toggle('more', nav.scrollLeft + nav.clientWidth < nav.scrollWidth - 1);
    /** Shows a section, marked in the menu; on a narrow window its tab is brought into view. */
    const show = (key) => {
      $$('.settings-section', root).forEach((x) => { x.hidden = x.dataset.section !== key; });
      if (key !== 'voices') $('#voice-player', root).pause(); // (what was playing of a voice stops as its section goes)
      $$('a', nav).forEach((a) => { if (a.dataset.section === key) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
      const on = $(`a[data-section="${key}"]`, nav);
      if (on && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = Math.max(0, Math.min(nav.scrollLeft, on.offsetLeft - 8), on.offsetLeft + on.offsetWidth - nav.clientWidth + 8);
      fade();
    };
    /** Shows the section an address names (settingsShown). One that names none of the person's
     * gives way to #/settings, which is what is shown (while the address is still Settings'). */
    const showFor = (args) => {
      const key = settingsShown(args, sections);
      if (!(args.length === 1 && args[0] === key) && location.hash !== settingsHash(key, sections) && parseHash().name === 'settings') history.replaceState(null, '', settingsHash(key, sections));
      show(key);
    };
    nav.addEventListener('scroll', fade);
    window.addEventListener('resize', fade);
    showFor(r.args);
    // A fold's "More" opens it, and "Less" closes it.
    root.addEventListener('click', (e) => {
      const b = e.target.closest('[data-more]');
      if (!b) return;
      const rest = $(`#more-${CSS.escape(b.dataset.more)}`, root);
      if (!rest) return;
      const open = rest.hidden;
      rest.hidden = !open;
      b.setAttribute('aria-expanded', open ? 'true' : 'false');
      b.textContent = open ? 'Less' : 'More';
      if (open) opened.add(b.dataset.more); else opened.delete(b.dataset.more);
    });
    // Who is who (keeping a video's picture, telling voices apart), and the voice library: its
    // switch, and a line for each of its people, which opens on what is kept of them.
    const openPeople = new Set(); // the people whose lines are open: they stay open as the list is drawn again
    // The other meetings a person's voice is named in, which nothing kept of them is from (asked
    // for as their line opens, and again after anything is kept or deleted): for each person asked
    // about, the last answer, the list or what went wrong (asked again as the line opens again).
    // An answer is taken only if it is that of the latest ask for that person; until it comes,
    // the one before stays. The line says how many there are, and shows them when asked to
    // (``showOthers``, kept as the list is drawn again): so that nothing below it moves as an
    // answer comes, under a pointer about to click it.
    const others = new Map(), asked = new Map(), showOthers = new Set();
    const askOthers = async (pid) => {
      const n = (asked.get(pid) || 0) + 1;
      asked.set(pid, n);
      let found;
      try { found = (await api(`/people/${encodeURIComponent(pid)}/meetings`)).meetings || []; } catch (err) { found = err.message; }
      if (asked.get(pid) !== n) return; // (asked again meanwhile: that answer is the one)
      others.set(pid, found);
      const dd = $$('#who [data-others]', el).find((x) => x.dataset.others === pid);
      if (dd) { dd.innerHTML = out(othersOf(pid)); paint(); }
    };
    const toAsk = (pid) => !others.has(pid) || typeof others.get(pid) === 'string';
    // After something is kept or deleted: the open lines' lists asked for again, the others' forgotten.
    const askAgain = () => {
      for (const pid of [...others.keys()]) if (!openPeople.has(pid)) { others.delete(pid); asked.set(pid, (asked.get(pid) || 0) + 1); }
      for (const pid of openPeople) askOthers(pid);
    };
    $('#who', el).addEventListener('toggle', (e) => {
      const row = e.target;
      if (!row.matches || !row.matches('details.person')) return;
      if (row.open) openPeople.add(row.dataset.person); else openPeople.delete(row.dataset.person);
      if (row.open && toAsk(row.dataset.person)) askOthers(row.dataset.person);
    }, true);
    // The speech of the voice library, to listen to: a Play button holds the addresses of what it
    // plays (one clip, or a way's one after another) and their seconds; one player for all of
    // them, outside the list, so that what plays goes on as the list is drawn again.
    const player = $('#voice-player', el);
    let queue = null; // what the player has: { key (the button's addresses), urls, lengths, at (which of them) }
    const playable = (b) => ({ key: b.dataset.play, urls: b.dataset.play.split(' '), lengths: (b.dataset.seconds || '').split(' ').map(Number) });
    /** Shows on each Play button whether it is what plays, and how far into it the player is
     * (its whole length where it isn't). Only what changed is changed, as it plays (four times
     * a second): its time's words, and its icon as it starts or stops; a press on a button whose
     * insides were made again meanwhile would be no click. */
    function paint() {
      for (const b of $$('#who [data-play]', el)) {
        const on = !!queue && b.dataset.play === queue.key, playing = on && !player.paused, { lengths } = playable(b), sum = (xs) => xs.reduce((a, n) => a + (n || 0), 0);
        const clock = clipClock(on ? sum(lengths.slice(0, queue.at)) + (player.currentTime || 0) : sum(lengths)), shows = playing ? 'pause' : 'play';
        b.classList.toggle('on', on);
        b.setAttribute('aria-pressed', playing ? 'true' : 'false');
        const time = b.querySelector('span');
        if (b.dataset.shows !== shows || !time) {
          b.dataset.shows = shows;
          b.innerHTML = out(html`${icon(shows)}<span>${clock}</span>`);
        } else if (time.textContent !== clock) {
          time.textContent = clock;
        }
      }
    }
    const stopPlaying = () => {
      queue = null;
      player.pause();
      player.removeAttribute('src');
      player.load();
      paint();
    };
    const playAt = (k) => {
      queue.at = k;
      player.src = queue.urls[k];
      player.play().catch(() => {});
    };
    $('#who', el).addEventListener('click', (e) => {
      const b = e.target.closest('[data-play]');
      if (!b) return;
      if (queue && queue.key === b.dataset.play) {
        if (player.paused) player.play().catch(() => {}); else player.pause();
        return;
      }
      queue = { ...playable(b), at: 0 };
      playAt(0);
      paint();
    });
    player.addEventListener('ended', () => {
      if (queue && queue.at + 1 < queue.urls.length) playAt(queue.at + 1); else if (queue) stopPlaying();
    });
    player.addEventListener('error', () => {
      if (!queue) return;
      toast('That speech could not be played', 'err');
      stopPlaying();
    });
    ['play', 'pause', 'timeupdate'].forEach((name) => player.addEventListener(name, paint));
    // In a person's line: the other meetings their voice is named in, each with its speech to
    // listen to and to be kept too, or instead of a print or sample kept of them.
    const othersOf = (pid) => {
      const got = others.get(pid), p = (shownPeople.find((x) => x.id === pid) || { prints: [], samples: [] });
      if (got == null) return html`<span class="muted">Looking…</span>`;
      if (typeof got === 'string') return html`<span class="muted">${got}</span>`;
      if (!got.length) return html`<span class="muted">No other meeting here names their voice.</span>`;
      const shown = showOthers.has(pid);
      const line = html`<div>${got.length === 1 ? '1 other meeting' : `${got.length} other meetings`} · <button class="link small" type="button" data-show-others="${pid}" aria-expanded="${shown ? 'true' : 'false'}">${shown ? 'Hide' : 'Show them'}</button></div>`;
      if (!shown) return line;
      const kept = [...p.prints, ...(p.samples || [])];
      const where = (x) => `${x.title || 'a session'}${x.date ? ` (${fmtDate(x.date)})` : ''}`;
      return html`${line}<ul class="plain">${got.map((m) => html`<li class="kept">${playButton({ urls: [m.sound], lengths: [m.seconds] }, `their speech in ${where(m)}`)}<span class="kept-what">${where(m)}, ${speechLength(m.seconds)}${m.seconds < shownMin ? ', a sample' : ''}${m.band === 'narrow' ? ', on a phone line' : ''}
        <span class="kept-by">· ${m.by === 'voiceprint' ? 'recognized' : 'named by you'}</span></span>
        <span class="kept-act"><button class="link small" type="button" data-keep-too="${m.session}" data-voice="${m.voice}" data-person="${pid}">keep this too</button>
        ${kept.length ? html`<select class="select sm-select keep-instead" data-keep-instead="${m.session}" data-voice="${m.voice}" data-person="${pid}" aria-label="Keep this instead of a voiceprint or sample kept of them">
          <option value="">instead of…</option>${kept.map((x) => html`<option value="${x.id}">${where(x)}, ${speechLength(x.seconds)}${p.prints.includes(x) ? '' : ', a sample'}</option>`)}</select>` : ''}</span></li>`)}</ul>`;
    };
    // (Where there is nothing to play, its place, empty, so that the lines' words line up.)
    const noPlay = html`<span class="play-clip none" aria-hidden="true">${icon('play')}<span>0:00</span></span>`;
    let shownPeople = [], shownMin = 30; // the people of the list as last drawn, and the seconds a print needs
    /** Keeps a person's voice in another meeting (``b``: its button or list), too or instead of
     * one kept of them; then the list is drawn again. */
    const keepOther = async (b, replace) => {
      const { person, voice } = b.dataset, sid = b.dataset.keepToo || b.dataset.keepInstead;
      try {
        await api(`/people/${encodeURIComponent(person)}/meetings/${encodeURIComponent(sid)}/voices/${encodeURIComponent(voice)}`, { method: 'POST', json: replace ? { replace } : {} });
        toast(replace ? 'Kept instead' : 'Kept');
      } catch (err) { toast(err.message, 'err'); }
      askAgain();
      renderWho();
    };
    $('#who', el).addEventListener('click', (e) => {
      const b = e.target.closest('[data-keep-too]');
      if (b) keepOther(b, null);
      const show = e.target.closest('[data-show-others]');
      if (!show) return;
      const pid = show.dataset.showOthers, dd = show.closest('[data-others]');
      if (showOthers.has(pid)) showOthers.delete(pid); else showOthers.add(pid);
      if (dd) { dd.innerHTML = out(othersOf(pid)); paint(); $('[data-show-others]', dd)?.focus(); }
    });
    $('#who', el).addEventListener('change', (e) => {
      const s = e.target.closest('[data-keep-instead]');
      if (!s || !s.value) return;
      const name = (shownPeople.find((x) => x.id === s.dataset.person) || {}).name || 'them';
      const instead = s.options[s.selectedIndex].textContent;
      if (!confirm(`Keep ${name}'s voice in this meeting instead of what is kept from ${instead}? That is deleted, with its speech.`)) { s.value = ''; return; }
      keepOther(s, s.value);
    });
    const renderWho = async () => {
      const box = $('#who', el);
      if (!box || !document.body.contains(box)) return;
      let lib, now;
      try { [lib, now] = await Promise.all([api('/people'), api('/settings')]); } catch (err) { return; }
      shownPeople = lib.people;
      shownMin = lib.minSeconds;
      const where = (x) => html`${x.title || 'a session'}${x.date ? ` (${fmtDate(x.date)})` : ''}`;
      // A person's picture, kept from the last meeting in which they had a tile of their own, is
      // shown wherever their voice is named. It can be forgotten; none is kept again until it is
      // allowed again. A person without one has the picture's place, empty, so that the names line up.
      const personFace = (p) => (p.picture ? html`<img class="person-face" src="${p.picture.url}" alt="" loading="lazy" decoding="async" width="36" height="36">`
        : html`<span class="person-face none" aria-hidden="true"></span>`);
      // What is kept of a person's voice: their prints (each of 30 s or more of one recording) and
      // the samples of less, which add up; a print or sample that is wrong can be deleted by itself.
      const samplesOf = (p) => p.samples || [];
      const pictureLine = (p) => {
        if (p.picture) {
          const from = [...p.prints, ...samplesOf(p)].find((x) => x.session === p.picture.session);
          return html`<div>Picture from ${from ? where(from) : where({ date: p.picture.date })}, shown wherever they are named.</div>
            <div><button class="link small" type="button" data-forget-picture="${p.id}" data-name="${p.name}">Forget the picture</button> · none is kept again until you allow it</div>`;
        }
        if (p.keepPicture) return html`<div>No picture yet: one is kept from a meeting where they have a tile of their own on the screen.</div>`;
        return html`<div>No picture is kept: it was forgotten.</div>
          <div><button class="link small" type="button" data-allow-picture="${p.id}">Allow one again</button> · kept from the next meeting where they have a tile of their own</div>`;
      };
      // The ways a person's voice is known (profiles: by the band it was heard in, then by how it
      // sounded), each matched by itself; listed where there is more than one, or the one isn't
      // of a meeting's sound. Each can be forgotten with everything kept of it.
      const waysOf = (p) => {
        const ways = p.profiles || [];
        if (!ways.length || (ways.length === 1 && ways[0].band === 'wide')) return '';
        const byId = new Map([...p.prints, ...samplesOf(p)].map((x) => [x.id, x]));
        // (Each with its voiceprints and samples to listen to one after another.)
        const playOf = (f) => clipQueue((f.entries || []).map((id) => byId.get(id)).filter(Boolean));
        return html`<dt>Known</dt><dd class="person-profiles"><ul class="plain">${ways.map((f) => html`<li class="kept">${playOf(f).urls.length ? playButton(playOf(f), `how ${p.name} sounds ${BAND_ON[f.band] || f.band}: what is kept of it, one after another`) : noPlay}<span class="kept-what">${BAND_ON[f.band] || f.band}${f.started && f.started.why === 'sound' ? ', sounding different' : ''}${f.recognized ? '' : ', not recognized yet'}:
          ${f.sessions.length ? f.sessions.map((x, k) => html`${k ? ', ' : ''}${where(x)}`) : 'no meeting here'}</span>
          <span class="kept-act"><button class="link small" type="button" data-forget-profile="${f.id}" data-person="${p.id}" data-name="${p.name}" data-band="${BAND_ON[f.band] || f.band}" data-count="${f.entries.length}">forget</button></span></li>`)}</ul></dd>`;
      };
      // A print or sample: where it is from and the seconds of speech it was made of, how it
      // sounded, and that speech to listen to (kept with it, or cut later from its meeting), or why
      // there is none.
      const keptLine = (p, x) => {
        const what = p.prints.includes(x) ? 'voiceprint' : 'sample', q = clipQueue([x]), note = clipNote(x);
        return html`<li class="kept">${q.urls.length ? playButton(q, `the speech this ${what} is made of`) : noPlay}<span class="kept-what">${where(x)}, ${speechLength(x.seconds)}${what === 'sample' ? ', a sample' : ''}</span>
          <span class="kept-act"><button class="link small" type="button" data-delete-print="${x.id}" data-person="${p.id}" data-name="${p.name}" data-what="${what}">delete</button></span>
          <span class="kept-sound">${soundWords(x)}</span>${note ? html`<span class="kept-note">${note}</span>` : ''}</li>`;
      };
      // A person as a line (their picture, their name, whether they are recognized, and how much
      // is kept of them), which opens on the rest: why they aren't recognized yet, each print and
      // sample with where it is from, the ways they are known, the other meetings their voice is
      // named in, their picture, Rename and Delete.
      const personRow = (p) => html`<details class="person" data-person="${p.id}" ${openPeople.has(p.id) ? 'open' : ''}>
        <summary class="person-line">${personFace(p)}<span class="person-name"><strong>${p.name}</strong>${p.recognized ? '' : html` <span class="badge warn">not recognized yet</span>`}</span>
          <span class="person-count">${voiceLine(p)}</span>${icon('down')}</summary>
        <div class="person-body">
          ${p.recognized ? '' : html`<div class="small person-standing">Not recognized in other recordings yet: ${wholeSeconds(p.voiceSeconds)} s of their speech counts, of the ${lib.minSeconds} s needed (each meeting once, by the most one recording of it gave). Samples from other meetings add up.</div>`}
          <dl class="kv small person-kv">
            <dt>Kept from</dt><dd class="person-voice"><ul class="plain">${[...p.prints, ...samplesOf(p)].map((x) => keptLine(p, x))}</ul></dd>
            ${waysOf(p)}
            <dt>Also named in</dt><dd class="person-others" data-others="${p.id}">${othersOf(p.id)}</dd>
            <dt>Picture</dt><dd class="person-picture">${pictureLine(p)}</dd>
          </dl>
          <div class="row"><button class="btn sm" type="button" data-rename="${p.id}" data-name="${p.name}">Rename</button><button class="btn sm danger" type="button" data-forget="${p.id}" data-name="${p.name}">Delete</button></div>
        </div></details>`;
      // What the model that tells voices apart is called, if one is set up.
      const teller = info.speakerModel ? (info.models.find((m) => m.id === info.speakerModel) || {}).name || info.speakerModel : null;
      box.innerHTML = out(html`
        <div class="card card-pad stack">
          <div><h2>Who is who</h2>
            ${fold('who', 'Voices get names from you, from the names on a recorded meeting\'s screen, and from voices you asked to have remembered.', 'A name a machine gave is marked as such on the session\'s page, and can be changed there.')}</div>
          <div class="switch"><label class="toggle"><input type="checkbox" id="keep-screen" aria-describedby="hint-keep-screen" ${now.keepScreen ? 'checked' : ''}>Keep a reduced copy of an imported video's picture</label>
            ${fold('keep-screen', 'To read who is speaking from a meeting\'s screen: two frames a second at the size recorded, far smaller than a video.', 'It shows the participants; it can be deleted from a session\'s page once read.')}</div>
          ${teller && typeof now.autoTellVoices === 'boolean' ? html`<div class="switch"><label class="toggle"><input type="checkbox" id="auto-tell" aria-describedby="hint-auto-tell" ${now.autoTellVoices ? 'checked' : ''}>Tell the voices apart after a transcription, with ${teller}</label>
            ${fold('auto-tell', `A recording transcribed by a model that doesn't say who speaks is then listened to by ${teller} for its speaker turns.`, 'With a picture or without. Switched off, the Speakers tab of a session\'s page has a button for it.')}</div>` : ''}
        </div>
        <div class="card card-pad stack">
          <div class="card-title"><h2>Voice library</h2>${lib.people.length ? html`<span class="muted small">${lib.people.length === 1 ? '1 person' : `${lib.people.length} people`}</span>` : ''}</div>
          <div class="switch"><label class="toggle"><input type="checkbox" id="voice-library" aria-describedby="hint-voice-library" ${now.voiceLibrary ? 'checked' : ''}>Remember voices when asked, and recognize them in other recordings</label>
            ${fold('voice-library', 'A voice is remembered only when you tick "Remember this voice" on a name you gave.', `A voice with less than ${lib.minSeconds} s of its own speech (but ${lib.sampleSeconds} s or more) is kept as a sample, and a person is recognized once what is kept of them comes to ${lib.minSeconds} s. Its voiceprint identifies the person, so it is kept with the settings on this computer, ${words.voicesKept}. Switched off, nothing is remembered or matched; what is listed below stays until you delete it.`)}</div>
          <div class="people">${lib.people.length ? lib.people.map(personRow) : html`<p class="muted small">Nobody's voice is remembered yet.</p>`}</div>
        </div>`);
      const flip = (id, key) => $(id, box) && $(id, box).addEventListener('change', async (e) => {
        try { await api('/settings', { method: 'PUT', json: { [key]: e.target.checked } }); toast('Saved'); } catch (err) { toast(err.message, 'err'); }
        renderWho();
      });
      flip('#keep-screen', 'keepScreen');
      flip('#voice-library', 'voiceLibrary');
      flip('#auto-tell', 'autoTellVoices');
      $$('[data-rename]', box).forEach((b) => b.addEventListener('click', async () => {
        const name = prompt(`A new name for ${b.dataset.name} (the voices given this person in your sessions are renamed too):`, b.dataset.name);
        if (!name || !name.trim() || name.trim() === b.dataset.name) return;
        try { await api(`/people/${b.dataset.rename}`, { method: 'PATCH', json: { name: name.trim() } }); toast('Renamed'); } catch (err) { toast(err.message, 'err'); }
        renderWho();
      }));
      $$('[data-forget-picture]', box).forEach((b) => b.addEventListener('click', async () => {
        if (!confirm(`Forget ${b.dataset.name}'s picture? Meetings in which they have no tile of their own won't show it, and none is kept of them again until you allow it.`)) return;
        try { await api(`/people/${b.dataset.forgetPicture}/picture`, { method: 'DELETE' }); toast('Picture forgotten'); } catch (err) { toast(err.message, 'err'); }
        renderWho();
      }));
      $$('[data-allow-picture]', box).forEach((b) => b.addEventListener('click', async () => {
        try { await api(`/people/${b.dataset.allowPicture}`, { method: 'PATCH', json: { keepPicture: true } }); toast('A picture will be kept again'); } catch (err) { toast(err.message, 'err'); }
        renderWho();
      }));
      // (A person's picture that can't be had leaves its place empty.)
      $$('img.person-face', box).forEach((img) => img.addEventListener('error', () => { img.replaceWith(Object.assign(document.createElement('span'), { className: 'person-face none' })); }));
      // What plays goes on, shown on its button drawn again, unless that is gone (deleted, or kept).
      paint();
      if (queue && !$$('[data-play]', box).some((b) => b.dataset.play === queue.key)) stopPlaying();
      for (const p of lib.people) if (openPeople.has(p.id) && toAsk(p.id)) askOthers(p.id);
      $$('[data-delete-print]', box).forEach((b) => b.addEventListener('click', async () => {
        if (!confirm(`Delete this ${b.dataset.what} of ${b.dataset.name}'s voice, with its speech? ${b.dataset.name} stays in the voice library, with whatever else is kept of them.`)) return;
        try { await api(`/people/${b.dataset.person}/prints/${b.dataset.deletePrint}`, { method: 'DELETE' }); toast('Deleted'); } catch (err) { toast(err.message, 'err'); }
        askAgain(); // (its meeting may be one that their voice is named in, and nothing kept is from, now)
        renderWho();
      }));
      $$('[data-forget-profile]', box).forEach((b) => b.addEventListener('click', async () => {
        if (!confirm(`Forget how ${b.dataset.name} sounds ${b.dataset.band}, with the ${b.dataset.count === '1' ? 'voiceprint or sample' : `${b.dataset.count} voiceprints and samples`} kept of it and their speech? ${b.dataset.name} stays in the voice library, with whatever else is kept of them.`)) return;
        try { await api(`/people/${b.dataset.person}/profiles/${b.dataset.forgetProfile}`, { method: 'DELETE' }); toast('Forgotten'); } catch (err) { toast(err.message, 'err'); }
        askAgain();
        renderWho();
      }));
      $$('[data-forget]', box).forEach((b) => b.addEventListener('click', async () => {
        if (!confirm(`Delete ${b.dataset.name} from the voice library, with their voiceprints and the speech kept of them? The names you gave in sessions stay; names that only matching gave go.`)) return;
        try { await api(`/people/${b.dataset.forget}`, { method: 'DELETE' }); toast('Deleted'); } catch (err) { toast(err.message, 'err'); }
        askAgain();
        renderWho();
      }));
    };
    renderWho();
    // Summaries: the model's download, whether it's running, and whether it summarizes a session by itself.
    let autoRecap = s.autoRecap !== false;
    const renderSummaries = async () => {
      const box = $('#summaries', el);
      if (!box || !document.body.contains(box)) return;
      let st;
      try { st = await api('/summaries'); } catch (err) { return; }
      const gb = (st.downloadBytes / 1e9).toFixed(1);
      const pct = Math.round(st.progress * 100);
      box.innerHTML = out(html`
        <div><h2>Summaries</h2>
          ${fold('summaries', ...words.summaries(st.model, info.cuda))}</div>
        ${st.state === 'ready' ? html`<div class="row small"><span class="badge ok">ready</span>${admin && st.running ? html`<span class="badge accent">running</span>` : ''}${admin && st.lastSeconds != null ? html`<span class="muted">last reply took ${st.lastSeconds} s</span>` : ''}<span style="flex:1"></span>${admin ? html`<button class="btn sm danger" type="button" id="sum-delete">Delete (frees ${gb} GB)</button>` : ''}</div>` : ''}
        ${st.state === 'downloading' ? html`<div class="stack"><div class="progress ${pct === 0 ? 'indet' : ''}"><div style="width:${pct}%"></div></div><div class="row small"><span class="muted">Downloading ${st.model}: ${pct}% of ${gb} GB</span><span style="flex:1"></span>${admin ? html`<button class="btn sm" type="button" id="sum-cancel">Stop</button>` : ''}</div></div>` : ''}
        ${st.state === 'missing' || st.state === 'error' ? html`<div class="row">${st.error ? html`<span class="badge warn">${st.error}</span>` : ''}${admin ? html`<button class="btn primary" type="button" id="sum-download">Download ${st.model} (${gb} GB)</button>` : html`<span class="muted small">Not downloaded yet: an admin of this server downloads it.</span>`}</div>` : ''}
        ${st.state === 'unsupported' ? html`<p class="muted small">Not available on this computer: it needs Linux on x86-64 (WSL counts).</p>`
          : html`<div class="switch"><label class="toggle"><input type="checkbox" id="auto-recap" aria-describedby="hint-auto-recap" ${autoRecap ? 'checked' : ''}>Summarize a session by itself once its recordings are transcribed</label>
            ${fold('auto-recap', 'After the transcription and the telling apart of voices, and again when either leaves another transcript.', 'Switched off, a session\'s Summary tab has a button for it.')}</div>`}`);
      $('#auto-recap', box)?.addEventListener('change', async (e) => {
        try {
          const res = await api('/settings', { method: 'PUT', json: { autoRecap: e.target.checked } });
          autoRecap = res && typeof res.autoRecap === 'boolean' ? res.autoRecap : e.target.checked;
          toast('Saved');
        } catch (err) { toast(err.message, 'err'); }
        renderSummaries();
      });
      const act = (id, path, method) => $(id, box)?.addEventListener('click', async () => {
        try { await api(path, { method }); } catch (err) { toast(err.message, 'err'); }
        renderSummaries();
      });
      act('#sum-download', '/summaries/download', 'POST');
      act('#sum-cancel', '/summaries/cancel', 'POST');
      $('#sum-delete', box)?.addEventListener('click', async () => {
        if (!confirm(words.summariesDelete(st.model))) return;
        try { await api('/summaries', { method: 'DELETE' }); } catch (err) { toast(err.message, 'err'); }
        renderSummaries();
      });
      // (Whether the model is at work, and how long it took, are an admin's to see: they tell of
      // other people's summaries. Nobody else's page asks again for them.)
      if (st.state === 'downloading' || (admin && st.running)) setTimeout(renderSummaries, st.state === 'downloading' ? 1500 : 5000);
    };
    renderSummaries();
    // The phone: where it is paired, and signed in, until when its pairing code works (lapseParts)
    // and how to stop it. (Where the server pairs no phone, there is no card for it.)
    const renderPhone = () => {
      const box = $('#phone', el);
      if (!box || !document.body.contains(box)) return;
      const lapse = lapseParts(codesLapseAt(s, info), 'Your pairing code');
      box.innerHTML = out(html`<div><h2>Your phone</h2>
        ${lapse ? html`<div id="phone-lapse">${fold('phone-lapse', lapse[0], html`${lapse[1] ? `${lapse[1]} ` : ''}A phone paired with this server gets in with your pairing code. To stop it at any time, make a new code on the <a href="#/pair">Pair page</a>; an admin can do that too.`, 'small')}</div>`
          : html`<div class="hint">Pair ${me ? 'your phone with this server' : 'a phone with this computer'} on the <a href="#/pair">Pair page</a>.</div>`}</div>`);
    };
    renderPhone();
    // Agents (MCP, agents.py on the server): whether AI agents are let in, where they connect, with what.
    let showToken = false;
    const renderAgents = async () => {
      const box = $('#agents', el);
      if (!box || !document.body.contains(box)) return;
      let st;
      try { st = await api('/agents'); } catch (err) { return; }
      const url = `${location.origin}${st.path}`;
      const command = (token) => `claude mcp add --transport http audiocool ${url} --header "Authorization: Bearer ${token}"`;
      const hidden = '•'.repeat(16);
      const lapse = lapseParts(codesLapseAt(s, info), 'The token');
      box.innerHTML = out(html`
        <div><h2>Agents (MCP)</h2>
          ${fold('agents', 'AI agents, such as Claude Code, can use this library through the Model Context Protocol. Nothing they can do deletes.',
            'They list and search the meetings, read their transcripts, summaries and action items, name speakers, rename meetings, and have summaries and transcriptions made. An agent reads what it asks for, and one that runs a cloud model sends that to its provider.')}</div>
        ${st.token ? html`
          <dl class="kv"><dt>Address</dt><dd class="mono">${url}</dd>
            <dt>Token</dt><dd><span class="mono" id="agent-token">${showToken ? st.token : hidden}</span> <button class="link small" type="button" id="agent-show">${showToken ? 'Hide' : 'Show'}</button></dd></dl>
          ${lapse ? html`<div id="agent-lapse">${fold('agent-lapse', lapse[0], `${lapse[1] ? `${lapse[1]} ` : ''}To stop it sooner, let no agent in, below; an admin can take it back too.`, 'small')}</div>` : ''}
          <div><span class="muted small">For Claude Code, in a terminal:</span><pre class="cmd" id="agent-command">${command(showToken ? st.token : hidden)}</pre></div>
          ${st.certificate ? html`<p class="muted small">This server's certificate is its own (self-signed), so the agent's computer has to trust it: <a href="/ui/api/agents/certificate" download>download it</a> and start Claude Code with <span class="mono">NODE_EXTRA_CA_CERTS=</span> set to where you saved it.</p>` : ''}
          <div class="row wrap"><button class="btn sm" type="button" id="agent-copy">${icon('copy')}Copy the command</button>
            <button class="btn sm" type="button" id="agent-new">${icon('refresh')}New token…</button>
            <button class="btn sm danger" type="button" id="agent-off">Let no agent in…</button></div>`
          : html`<div class="row wrap"><button class="btn primary" type="button" id="agent-on">Let agents in</button><span class="muted small">Makes a token for them, which you can change or take back here.</span></div>`}`);
      const act = async (method, said) => {
        try { await api('/agents/token', { method }); toast(said); } catch (err) { toast(err.message, 'err'); }
        renderAgents();
      };
      $('#agent-on', box)?.addEventListener('click', () => act('POST', 'Agents can come in with the token'));
      $('#agent-new', box)?.addEventListener('click', () => { if (confirm('Make a new token? Agents set up with the old one stop working until they have the new one.')) act('POST', 'New token made'); });
      $('#agent-off', box)?.addEventListener('click', () => { if (confirm('Let no agent in any more? The token stops working.')) act('DELETE', 'No agent can come in now'); });
      $('#agent-show', box)?.addEventListener('click', () => { showToken = !showToken; renderAgents(); });
      $('#agent-copy', box)?.addEventListener('click', async () => {
        try { await navigator.clipboard.writeText(command(st.token)); toast('Command copied'); } catch (err) { toast(command(st.token)); }
      });
    };
    renderAgents();
    // An admin's: everybody's space on this server, whose it is, and taking back the pairing
    // code of a phone (where the server pairs phones) or the token of an agent. What is in a
    // space isn't shown, nor any code.
    // Then each team's library (``teams`` of the same answer), whose meetings an admin opens from
    // here as anybody's: one that isn't on the team has no other way to them.
    let teamLibs = [];
    const renderAccounts = async (given) => {
      const box = $('#accounts', el);
      if (!box || !document.body.contains(box)) return;
      let list = given;
      if (!list) {
        try {
          const got = await api('/admin/accounts');
          list = got.accounts;
          teamLibs = (got && Array.isArray(got.teams) ? got.teams : []).filter((t) => t && typeof t.key === 'string' && SPACE_KEY.test(t.key));
        } catch (err) { return; }
      }
      box.innerHTML = out(html`
        <div><h2>People on this server</h2>
          ${fold('accounts', ...words.accounts)}</div>
        <div class="accounts">${list.map((a) => {
          const codes = accountCodesWords(a, pairing), stopped = typeof a.refusedAt === 'number' || a.lapsed === true;
          return html`<div class="account" data-account="${a.key}">
            <div class="account-top"><div class="grow"><div><strong>${a.name || a.username || a.key}</strong>${a.name && a.username ? html` <span class="muted small">${a.username}</span>` : ''}</div>
                <div class="muted small">Last here: ${a.seenAt ? `${groupLabel(a.seenAt)}, ${whenLabel(a.seenAt)}` : 'not yet'}${a.agents ? ' · lets agents in' : ''}</div></div>
              <div class="row wrap account-acts"><button class="btn sm" type="button" data-meetings="${a.key}" aria-expanded="${meetingsOpen.has(a.key) ? 'true' : 'false'}">Meetings</button>
                ${pairing ? html`<button class="btn sm" type="button" data-pairing="${a.key}">New pairing code…</button>` : ''}
                ${a.agents ? html`<button class="btn sm danger" type="button" data-agents="${a.key}">Take back the agent token…</button>` : ''}</div></div>
            ${codes ? html`<div class="small ${stopped ? 'err-text' : 'muted'}" data-codes="${a.key}">${fold(`codes-${a.key}`, codes[0], codes[1], '')}</div>` : ''}
            ${meetingsOpen.has(a.key) ? html`<div class="account-meetings" data-meetings-of="${a.key}">${accountMeetings(a.key)}</div>` : ''}</div>`;
        })}</div>
        ${teamLibs.length ? html`<div><h2>Team libraries</h2>
          <p class="muted small">Each team's meetings, which everybody on the team opens. An admin opens one from here as anybody's, and everybody on the team is shown on its page that they did.</p></div>
          <div class="accounts">${teamLibs.map((t) => html`<div class="account" data-team-library="${t.key}">
            <div class="account-top"><div class="grow"><div><strong>${teamName(t.team)}</strong>${t.team && t.team.path ? html` <span class="muted small">${t.team.path}</span>` : ''}</div>
                <div class="muted small">${plural(typeof t.sessions === 'number' ? t.sessions : 0, 'meeting')}${whenMs(t.createdAt) ? ` · since ${fmtDate(whenMs(t.createdAt))}` : ''}</div></div>
              <div class="row wrap account-acts"><button class="btn sm" type="button" data-meetings="${t.key}" aria-expanded="${meetingsOpen.has(t.key) ? 'true' : 'false'}">Meetings</button></div></div>
            ${meetingsOpen.has(t.key) ? html`<div class="account-meetings" data-meetings-of="${t.key}">${accountMeetings(t.key)}</div>` : ''}</div>`)}</div>` : ''}`);
      const act = (attr, path, method, ask, said) => $$(`[data-${attr}]`, box).forEach((b) => b.addEventListener('click', async () => {
        if (!confirm(ask)) return;
        try { const res = await api(`/admin/accounts/${encodeURIComponent(b.dataset[attr])}/${path}`, { method }); toast(said); renderAccounts(res.accounts); } catch (err) { toast(err.message, 'err'); }
      }));
      act('pairing', 'pairing', 'POST', 'Give this person a new pairing code? Their phone stops getting in until they pair it again.', 'New pairing code made');
      act('agents', 'agents', 'DELETE', 'Take back this person\'s agent token? Their agents stop getting in.', 'Agent token taken back');
      // A person's meetings, by their date and length alone: what one is about is seen by opening
      // it, and its owner is shown each opening.
      $$('[data-meetings]', box).forEach((b) => b.addEventListener('click', async () => {
        const key = b.dataset.meetings;
        if (meetingsOpen.has(key)) { meetingsOpen.delete(key); renderAccounts(list); return; }
        meetingsOpen.set(key, null);
        renderAccounts(list);
        try {
          const got = await api(`/admin/accounts/${encodeURIComponent(key)}/sessions`);
          meetingsOpen.set(key, (got && Array.isArray(got.sessions) ? got.sessions : []).filter((x) => x && x.id));
        } catch (err) { meetingsOpen.set(key, err.status === 404 ? 'This server doesn\'t list a person\'s meetings.' : err.message); }
        if (meetingsOpen.has(key)) renderAccounts(list);
      }));
    };
    /** The meetings of a person as an admin is shown them (meetingsOpen), each a link to open it. */
    const meetingsOpen = new Map(); // the key of a space: its meetings, null while asked, or words why not
    const accountMeetings = (key) => {
      const got = meetingsOpen.get(key);
      if (got == null) return html`<span class="muted small">Asking…</span>`;
      if (typeof got === 'string') return html`<span class="muted small">${got}</span>`;
      if (!got.length) return html`<span class="muted small">No meetings.</span>`;
      const sorted = [...got].sort((x, y) => whenMs(y.startedAt) - whenMs(x.startedAt));
      return html`<ul class="plain small">${sorted.map((x) => html`<li><a href="${meetingHash(x, key, me)}">${whenMs(x.startedAt) ? fmtDateTime(whenMs(x.startedAt)) : 'A meeting'}</a>${x.durationMs ? ` · ${fmtDuration(x.durationMs)}` : ''}</li>`)}</ul>
        ${key === (me && me.key) ? '' : html`<p class="muted small">Opening one is shown to ${key[0] === 't' ? 'everybody on the team' : 'its owner'}, with your name and when.</p>`}`;
    };
    renderAccounts();
    // An admin's, where people sign up themselves: who waits to be let in, and who was turned
    // away (signupsCard). Each Let in or Turn away is asked first, and the count beside the
    // account's menu is asked for again after it.
    const renderSignups = async (given) => {
      const box = $('#signups', el);
      if (!box || !document.body.contains(box)) return;
      let list = given;
      if (!list) {
        try { list = await api('/admin/signups'); } catch (err) {
          box.innerHTML = out(html`<div><h2>Waiting to be let in</h2></div><p class="err-text small" id="signups-error">${err.message}</p>`);
          return;
        }
      }
      box.innerHTML = out(signupsCard(list, [...opened]));
      const people = [...(list.waiting || []), ...(list.turnedAway || [])];
      const named = (id) => { const p = people.find((x) => x.id === id) || {}; return `${p.name || p.username || 'them'}${p.email ? ` (${p.email})` : ''}`; };
      const act = (attr, path, ask, said) => $$(`[data-${attr}]`, box).forEach((b) => b.addEventListener('click', async () => {
        const id = b.getAttribute(`data-${attr}`);
        if (!confirm(ask(named(id)))) return;
        b.disabled = true;
        try {
          const res = await api(`/admin/signups/${encodeURIComponent(id)}/${path}`, { method: 'POST' });
          toast(said);
          renderSignups(res);
        } catch (err) { toast(err.message, 'err'); renderSignups(); }
        loadInfo().catch(() => { /* the count is asked for again in a moment */ });
      }));
      act('let-in', 'let-in', (who) => `Let ${who} in? Nothing has checked that the address is theirs. They can use this AudioCool from their next sign-in.`, 'Let in');
      act('turn-away', 'turn-away', (who) => `Turn ${who} away? They are told so, and stay listed here, where they can still be let in.`, 'Turned away');
    };
    renderSignups();
    // What the forms have, as it was last saved. The glossary only where the server has one to give.
    const savedOf = (x) => ({ name: x.name, yourName: x.yourName || '', defaultModel: x.defaultModel, library: x.library, liveModel: x.liveModel || '',
      ...(hasGlossary ? { glossary: x.glossary || '' } : {}) });
    let saved = savedOf(s);
    // The default model the form has. With none to pick (no model on the server) it is the saved
    // one, so that saving the rest doesn't send an empty one, which the server refuses.
    const pickedModel = (select, before) => (select.options.length ? select.value : before);
    // What every field has now, by the names /ui/api/settings has for them.
    // (The library folder only where the server says which it is: the single-user app's.)
    const fields = () => ({ name: $('#name', el).value.trim(), yourName: $('#your-name', el).value.trim(), defaultModel: pickedModel($('#model', el), saved.defaultModel),
      ...($('#library', el) ? { library: $('#library', el).value.trim() } : {}), liveModel: $('#live-model', el).value, ...(hasGlossary ? { glossary: $('#glossary', el).value.trim() } : {}) });
    $('#settings-sign-out', el)?.addEventListener('click', (e) => signOut(e.currentTarget.dataset.href));
    // A section's Save sends what changed, in it and in the sections not shown (settingsChanges):
    // saving the library folder also rescans it (and makes a --library folder given for this run
    // the saved one). Each section saved says so; the toast names them, unless it is the form's own alone.
    root.addEventListener('submit', async (e) => {
      const form = e.target.closest('form[data-save]');
      if (!form) return;
      e.preventDefault();
      const { changes, sections: changed } = settingsChanges(fields(), saved);
      if (!Object.keys(changes).length) { toast('Nothing changed'); return; }
      if (changes.glossary === '') changes.glossary = null; // (none)
      try {
        const res = await api('/settings', { method: 'PUT', json: changes });
        saved = savedOf(res);
        await loadInfo();
        for (const key of changed) {
          const said = $(`#${key}-saved`, el);
          if (said) said.textContent = 'Saved';
        }
        const names = changed.map((key) => (sections.find(([k]) => k === key) || [])[1]).filter(Boolean);
        toast(changed.length === 1 && changed[0] === form.dataset.save ? 'Settings saved' : `Settings saved: ${names.join(', ')}`);
      } catch (err) { toast(err.message, 'err'); }
    });
    return { sections: true, update: (r2) => { showFor(r2.args); window.scrollTo(0, 0); }, cleanup: () => { window.removeEventListener('resize', fade); player.pause(); } };
  };

  routes.notfound = async (el) => {
    el.innerHTML = out(html`<div class="card empty"><h2>Page not found</h2><p><a href="#/library">Back to the library</a></p></div>`);
  };

  // Pages kept in files of their own (record.js) use these and add themselves to `routes`; the
  // first page is shown once every script has run.
  window.AudioCool = { $, $$, html, raw, out, icon, ICONS, api, toast, poll, fmtTime, fmtDuration, plural, isTyping, routes, loadInfo, info: () => INFO, sessionCard, daysAgo,
    myGroups, shareChoices, choiceShares, groupCalled, recorded, loadTeamLibraries, teams: () => teamLibraries, whereChoices, teamName, sessionHash };
  window.addEventListener('DOMContentLoaded', route);
})();
