/* AudioCool Desktop: the Record page, the one the app opens on.
 *
 * It records from this browser's microphone straight into the library: the audio goes to the
 * server as a stream (16-bit PCM, about four pieces a second; see streams.py), the server keeps
 * it as it arrives and sends back live text, and when the recording stops it is an ordinary
 * session. The recorder belongs to the whole app, not to this page: a recording goes on while
 * the library or a session is open, and the navigation shows that it is running.
 */
'use strict';

(() => {
  const { $, html, raw, out, icon, api, poll, toast, fmtTime, routes, loadInfo, info, sessionCard, daysAgo } = window.AudioCool;

  const ICON = {
    stop: '<svg viewBox="0 0 24 24"><rect x="6.5" y="6.5" width="11" height="11" rx="2.2" fill="currentColor" stroke="none"/></svg>',
    mic: '<svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/></svg>',
    star: '<svg viewBox="0 0 24 24"><path d="m12 3.6 2.6 5.3 5.8.8-4.2 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.2-4.1 5.8-.8z"/></svg>',
    lock: '<svg viewBox="0 0 24 24"><rect x="5" y="10.5" width="14" height="10" rx="2.2"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/></svg>',
  };
  const svg = (name) => raw(ICON[name]);

  /** The longest piece sent at once when catching up (the server takes up to 30 s). */
  const PIECE_SECONDS = 5;
  /** Audio this tab will hold for a server that doesn't answer before it stops recording. */
  const HOLD_BYTES = 600 * 1024 * 1024;
  const KEEP_ALIVE_MS = 15000;
  /** How many of the sessions made last the page lists under the recorder. */
  const RECENT = 3;
  const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
  /** A signal that gives a request up after `ms`. */
  function within(ms) {
    if (window.AbortSignal && AbortSignal.timeout) return AbortSignal.timeout(ms);
    const stop = new AbortController();
    setTimeout(() => stop.abort(), ms);
    return stop.signal;
  }
  const number = (n) => Number(n).toLocaleString('en-US');

  // ---------------------------------------------------------------------------------------
  // The recorder

  const rec = {
    state: 'idle', // idle, opening, ready (microphone open, not recording), starting, recording, paused, stopping
    problem: null, // {title, text, session} about the last attempt, shown until the next one
    net: null, // why audio isn't getting to the server at the moment, if it isn't
    // the microphone
    ctx: null, media: null, node: null, format: null, granted: null, label: '', devices: [], deviceId: null,
    levels: [0, 0],
    capturing: false,
    // the stream on the server
    stream: null, // {id, url, sessionId, recordingId}
    title: '', // what the session being recorded is called
    chunks: [], // captured audio the server hasn't called durable yet: [{offset, bytes}]
    captured: 0, // bytes captured since the recording started
    acked: 0, // bytes the server has
    durable: 0, // bytes the server has safely on disk
    pumping: false,
    lines: [], tail: '', tailStart: null, lagMs: null, live: null,
    notes: [],
  };
  try { rec.deviceId = localStorage.getItem('ac-mic') || null; } catch (e) { /* private mode */ }

  const listeners = new Set();
  function changed(what = 'state') {
    listeners.forEach((fn) => fn(what));
    if (what === 'state') navBadge();
  }

  const active = () => rec.state === 'recording' || rec.state === 'paused' || rec.state === 'stopping' || rec.state === 'starting';
  const frameBytes = () => (rec.format ? rec.format.channels * 2 : 2);
  /** How much has been recorded, as time: where a note written now belongs. The audio comes
   * from the capture a quarter of a second at a time, so the time since the last piece counts too. */
  function positionMs() {
    if (!rec.format) return 0;
    const pieces = (rec.captured / frameBytes()) * 1000 / rec.format.sampleRate;
    const since = rec.capturing && rec.state === 'recording' ? Math.min(performance.now() - rec.lastAudioAt, 250) : 0;
    return Math.floor(pieces + Math.max(since, 0));
  }

  /** Why this page can't have the microphone, if it can't: browsers give it only to secure pages. */
  function micBarrier() {
    if (!window.isSecureContext) return 'insecure';
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.AudioWorkletNode) return 'unsupported';
    return null;
  }

  async function listDevices() {
    if (micBarrier()) return;
    try {
      const all = await navigator.mediaDevices.enumerateDevices();
      rec.devices = all.filter((d) => d.kind === 'audioinput' && d.deviceId && d.deviceId !== 'default' && d.deviceId !== 'communications');
    } catch (e) { rec.devices = []; }
    changed('devices');
  }

  function micProblem(e) {
    const name = e && e.name;
    if (name === 'NotAllowedError' || name === 'SecurityError') {
      return { title: 'The browser didn\'t allow the microphone', text: 'Allow it for this site (the microphone or padlock icon in the address bar), then press the button again.' };
    }
    if (name === 'NotFoundError' || name === 'OverconstrainedError') return { title: 'No microphone was found', text: 'Plug one in, or check that the system has one switched on, then press the button again.' };
    if (name === 'NotReadableError' || name === 'AbortError') return { title: 'The microphone can\'t be opened', text: 'Another program may be using it. Close that, then press the button again.' };
    return { title: 'The microphone can\'t be used', text: (e && e.message) || String(e) };
  }

  /** Opens the microphone, raw (no echo cancellation, noise suppression or gain control) and with
   * two channels asked for, and starts the capture. Resolves once audio is arriving. */
  async function openMic() {
    await closeMic();
    const wanted = { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 2 };
    let media;
    try {
      media = await navigator.mediaDevices.getUserMedia({ audio: rec.deviceId ? { ...wanted, deviceId: { exact: rec.deviceId } } : wanted });
    } catch (e) {
      if (!rec.deviceId || (e.name !== 'OverconstrainedError' && e.name !== 'NotFoundError')) throw e;
      rec.deviceId = null; // the microphone chosen last time isn't there: the default one, then
      try { localStorage.removeItem('ac-mic'); } catch (e2) { /* private mode */ }
      media = await navigator.mediaDevices.getUserMedia({ audio: wanted });
    }
    const track = media.getAudioTracks()[0];
    const ctx = new AudioContext({ latencyHint: 'interactive' });
    try {
      await ctx.audioWorklet.addModule('/static/pcm-worklet.js');
      const source = ctx.createMediaStreamSource(media);
      const node = new AudioWorkletNode(ctx, 'pcm-capture', { numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1] });
      const silent = ctx.createGain();
      silent.gain.value = 0; // the graph has to end somewhere for the browser to run it; nothing is played
      source.connect(node).connect(silent).connect(ctx.destination);
      const format = new Promise((resolve, reject) => {
        const giveUp = setTimeout(() => reject(new Error('The microphone opened, but no audio came from it.')), 8000);
        node.port.onmessage = (e) => {
          const m = e.data;
          if (m.type === 'format') { clearTimeout(giveUp); resolve({ channels: m.channels, sampleRate: m.sampleRate }); }
          else if (m.type === 'audio') onAudio(m.pcm);
          else if (m.type === 'level') rec.levels = m.peaks;
          else if (m.type === 'flushed' && rec.flushed) { rec.flushed(); rec.flushed = null; }
        };
      });
      if (ctx.state !== 'running') await ctx.resume();
      Object.assign(rec, { ctx, media, node });
      rec.format = await format;
    } catch (e) {
      media.getTracks().forEach((t) => t.stop());
      ctx.close().catch(() => {});
      Object.assign(rec, { ctx: null, media: null, node: null, format: null });
      throw e;
    }
    rec.granted = track.getSettings ? track.getSettings() : {};
    rec.label = track.label || 'Microphone';
    if (rec.granted.deviceId && rec.devices.some((d) => d.deviceId === rec.granted.deviceId)) rec.deviceId = rec.granted.deviceId;
    track.addEventListener('ended', () => { if (rec.media === media) micLost(); });
    listDevices(); // now that it is allowed, the list has names
  }

  async function closeMic() {
    const { ctx, media } = rec;
    Object.assign(rec, { ctx: null, media: null, node: null, format: active() ? rec.format : null, capturing: false, levels: [0, 0] });
    if (media) media.getTracks().forEach((t) => t.stop());
    if (ctx) await ctx.close().catch(() => {});
  }

  /** Has the capture hand over what it holds (under a quarter of a second). */
  function flush() {
    if (!rec.node || !rec.ctx || rec.ctx.state !== 'running') return Promise.resolve();
    return new Promise((resolve) => {
      const done = () => { clearTimeout(timer); resolve(); };
      const timer = setTimeout(() => { rec.flushed = null; resolve(); }, 600);
      rec.flushed = done;
      rec.node.port.postMessage('flush');
    });
  }

  function onAudio(pcm) {
    if (!rec.capturing) return;
    const bytes = new Uint8Array(pcm);
    rec.chunks.push({ offset: rec.captured, bytes });
    rec.captured += bytes.length;
    rec.lastAudioAt = performance.now();
    if (rec.captured - rec.durable > HOLD_BYTES) {
      fail({ title: 'Recording stopped: the server hasn\'t answered for too long', text: 'This tab was holding more audio than it can keep. What reached the server is in the library.' });
      return;
    }
    pump();
  }

  // -- sending ---------------------------------------------------------------------------

  /** The audio from `offset` on that hasn't been sent, up to a few seconds of it; null if none. */
  function unsent(offset) {
    const limit = PIECE_SECONDS * rec.format.sampleRate * frameBytes();
    const parts = [];
    let size = 0;
    for (const chunk of rec.chunks) {
      const end = chunk.offset + chunk.bytes.length;
      if (end <= offset) continue;
      const part = chunk.offset < offset ? chunk.bytes.subarray(offset - chunk.offset) : chunk.bytes;
      if (size && size + part.length > limit) break;
      parts.push(part);
      size += part.length;
    }
    return size ? new Blob(parts) : null;
  }

  function setNet(text) {
    if (rec.net !== text) { rec.net = text; changed(); }
  }

  /** Sends what hasn't been sent, one piece after the other, each after the answer to the one
   * before. A piece the server refuses as out of place is sent again from where the server says
   * it is; while the server can't be reached, the audio waits here. */
  async function pump(keepAlive = false) {
    if (rec.pumping) return;
    rec.pumping = true;
    try {
      while (rec.stream) {
        const stream = rec.stream;
        const body = unsent(rec.acked);
        if (!body && !keepAlive) break;
        let res, data = null;
        try {
          // A request that gets no answer is given up after a while and sent again: a connection
          // can go dead without saying so (the network dropped, the server lost power), and the
          // offset sorts out whether the piece arrived.
          const seconds = body ? body.size / frameBytes() / rec.format.sampleRate : 0;
          res = await fetch(`${stream.url}?offset=${rec.acked}&lines=${rec.lines.length}`, {
            method: 'PATCH', headers: { 'X-AudioCool': '1', 'Content-Type': 'application/octet-stream' }, body: body || undefined,
            signal: within(10000 + 2000 * seconds),
          });
          data = await res.json().catch(() => null);
        } catch (e) {
          setNet('The server isn\'t answering. The recording goes on in this tab and is sent as soon as it does.');
          await sleep(1000);
          continue;
        }
        if (rec.stream !== stream) break;
        if (res.status === 409 && data && Number.isInteger(data.offset)) {
          const held = rec.chunks.length ? rec.chunks[0].offset : rec.captured;
          if (data.offset < held || data.offset > rec.captured) {
            fail({ title: 'Recording stopped: the server and this tab disagree', text: 'The server asked for audio this tab no longer has. What reached it is in the library.' });
            break;
          }
          rec.acked = data.offset;
          continue;
        }
        if (res.status === 404) {
          fail({ title: 'The server closed this recording', text: 'No audio had reached it for ten minutes, or it was ended from somewhere else. What it received is in the library.' });
          break;
        }
        if (!res.ok || !data) {
          setNet(`The server answered with an error (${(data && data.error) || res.status}). Trying again.`);
          await sleep(1000);
          continue;
        }
        keepAlive = false;
        setNet(null);
        heard(data);
      }
    } finally {
      rec.pumping = false;
    }
  }

  /** Takes in the server's answer: how far it has got, and the live text. */
  function heard(data) {
    rec.acked = data.offset;
    rec.durable = data.durable;
    while (rec.chunks.length && rec.chunks[0].offset + rec.chunks[0].bytes.length <= rec.durable) rec.chunks.shift();
    for (const line of data.lines || []) if (line.id >= rec.lines.length) rec.lines.push(line);
    rec.tail = data.buffer || '';
    rec.tailStart = data.bufferStart;
    rec.lagMs = data.lagMs;
    rec.live = data.live || null;
    changed('text');
  }

  async function call(path, body) {
    const res = await fetch(`${rec.stream.url}${path}`, {
      method: 'POST', headers: { 'X-AudioCool': '1', 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body),
      signal: within(60000),
    });
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new Error((data && data.error) || `${res.status} ${res.statusText}`);
    return data;
  }

  /** Waits until everything captured has reached the server. */
  async function drained() {
    for (;;) {
      await pump();
      if (!rec.stream || rec.acked >= rec.captured) return;
      await sleep(50);
    }
  }

  // -- what the buttons do ---------------------------------------------------------------

  /** Opens the microphone without recording, to see its level and what the browser gives. */
  async function test() {
    if (rec.state !== 'idle' && rec.state !== 'ready') return;
    rec.state = 'opening'; rec.problem = null; changed();
    try {
      await openMic();
      rec.state = 'ready';
    } catch (e) {
      rec.state = 'idle'; rec.problem = micProblem(e);
    }
    changed();
  }

  async function start(title) {
    if (rec.state !== 'idle' && rec.state !== 'ready') return;
    const wasOpen = rec.state === 'ready';
    rec.title = title || defaultTitle();
    rec.state = wasOpen ? 'starting' : 'opening'; rec.problem = null; changed();
    try {
      if (!wasOpen) await openMic();
    } catch (e) {
      rec.state = 'idle'; rec.problem = micProblem(e); changed();
      return;
    }
    rec.state = 'starting'; changed();
    Object.assign(rec, { chunks: [], captured: 0, acked: 0, durable: 0, lines: [], tail: '', tailStart: null, lagMs: null, live: null, notes: [], net: null });
    try {
      const res = await fetch('/ui/api/streams', {
        method: 'POST', headers: { 'X-AudioCool': '1', 'Content-Type': 'application/json' },
        body: JSON.stringify({ format: 'pcm_s16le', sampleRate: rec.format.sampleRate, channels: rec.format.channels, source: `Browser microphone: ${rec.label}`.slice(0, 200), title: rec.title }),
      });
      const data = await res.json().catch(() => null);
      if (!res.ok || !data) throw new Error((data && data.error) || `${res.status} ${res.statusText}`);
      rec.stream = { id: data.id, url: `/ui/api/streams/${encodeURIComponent(data.id)}`, sessionId: data.sessionId, recordingId: data.recordingId };
      rec.live = data.live || null;
    } catch (e) {
      await closeMic();
      rec.state = 'idle'; rec.problem = { title: 'The recording couldn\'t be started', text: e.message }; changed();
      return;
    }
    rec.capturing = true;
    rec.lastAudioAt = performance.now();
    rec.state = 'recording';
    keepAlive();
    changed();
  }

  async function pause() {
    if (rec.state !== 'recording') return;
    rec.state = 'paused'; changed();
    await flush();
    rec.capturing = false;
    if (rec.ctx) await rec.ctx.suspend().catch(() => {});
    rec.levels = [0, 0];
    await drained();
    // The phrase that was being said is settled now, not when the next silence comes.
    if (rec.stream && rec.state === 'paused') { try { heard(await call(`/finalize?lines=${rec.lines.length}`)); } catch (e) { /* the text catches up later */ } }
  }

  async function resume() {
    if (rec.state !== 'paused' || !rec.ctx) return;
    await rec.ctx.resume().catch(() => {});
    rec.capturing = true;
    rec.lastAudioAt = performance.now();
    rec.state = 'recording'; changed();
  }

  /** Stops and saves: the rest of the audio is sent, the stream ended, and the session opened. */
  async function stop(lastNote) {
    if (rec.state !== 'recording' && rec.state !== 'paused') return;
    const stream = rec.stream;
    rec.state = 'stopping'; changed();
    await flush();
    rec.capturing = false;
    await closeMic();
    await drained();
    if (rec.stream !== stream) return; // it failed meanwhile, and said so
    if (lastNote && lastNote.text) await addNote(lastNote.text, lastNote.at, true);
    let done = null;
    for (;;) {
      try { done = await call('/end'); break; } catch (e) {
        if (/no such stream/.test(e.message)) break;
        setNet('The server isn\'t answering. Still trying to finish the recording.');
        await sleep(1000);
      }
    }
    Object.assign(rec, { state: 'idle', stream: null, chunks: [], net: null, format: null });
    clearInterval(rec.keepAlive);
    changed();
    if (done && done.discarded) {
      toast('Nothing was recorded.');
    } else {
      // (If the server had already closed the stream, its session is there all the same.)
      toast(done && done.jobs && done.jobs.length ? 'Recording saved. It is being transcribed.' : 'Recording saved.');
      location.hash = `#/session/${encodeURIComponent((done && done.sessionId) || stream.sessionId)}`;
    }
  }

  /** Recording can't go on: says why, and leaves what the server has to the server. */
  function fail(problem) {
    const stream = rec.stream;
    clearInterval(rec.keepAlive);
    Object.assign(rec, { state: 'idle', stream: null, chunks: [], net: null, capturing: false });
    rec.problem = { ...problem, session: stream ? stream.sessionId : null };
    closeMic();
    changed();
  }

  function micLost() {
    if (rec.state === 'recording' || rec.state === 'paused') {
      toast('The microphone was unplugged or taken away. Saving what was recorded.', 'err');
      stop();
    } else if (rec.state === 'ready') {
      closeMic().then(() => { rec.state = 'idle'; changed(); });
    }
  }

  /** While nothing is being sent (paused, say), a word to the server now and then keeps the stream open. */
  function keepAlive() {
    clearInterval(rec.keepAlive);
    rec.keepAlive = setInterval(() => { if (rec.stream && rec.state !== 'stopping') pump(true); }, KEEP_ALIVE_MS);
  }

  async function addNote(text, at, quiet = false) {
    if (!rec.stream) return null;
    const mark = text === null;
    try {
      const data = await call('/notes', mark ? { mark: true, offsetMs: at } : { text, offsetMs: at });
      rec.notes.push(data.note);
      changed('notes');
      return data.note;
    } catch (e) {
      if (!quiet) toast(`The note wasn't saved: ${e.message}`, 'err');
      return null;
    }
  }

  async function pickDevice(id) {
    rec.deviceId = id || null;
    try { if (id) localStorage.setItem('ac-mic', id); else localStorage.removeItem('ac-mic'); } catch (e) { /* private mode */ }
    if (rec.state === 'ready') { rec.state = 'idle'; await test(); }
  }

  /** 'Tue Sep 22, 3:05 PM': what the phone calls a session until it is renamed, in this computer's time. */
  function defaultTitle(now = new Date()) {
    const day = now.toLocaleDateString('en-US', { weekday: 'short' });
    const month = now.toLocaleDateString('en-US', { month: 'short' });
    const hour = now.getHours() % 12 || 12;
    return `${day} ${month} ${now.getDate()}, ${hour}:${String(now.getMinutes()).padStart(2, '0')} ${now.getHours() < 12 ? 'AM' : 'PM'}`;
  }

  // The navigation says so while a recording runs, whatever page is open.
  function navBadge() {
    const badge = document.getElementById('rec-badge');
    if (!badge) return;
    badge.hidden = !active();
    badge.classList.toggle('paused', rec.state === 'paused');
    badge.textContent = active() ? fmtTime(positionMs()) : '';
  }
  setInterval(() => { if (active()) navBadge(); }, 1000);

  window.addEventListener('beforeunload', (e) => {
    if (rec.state === 'recording' || rec.state === 'paused') { e.preventDefault(); e.returnValue = ''; }
  });
  window.addEventListener('pagehide', () => {
    // The tab is going: end the stream so the recording is saved now, not when the server gives up on it.
    if (rec.stream) fetch(`${rec.stream.url}/end`, { method: 'POST', headers: { 'X-AudioCool': '1' }, keepalive: true }).catch(() => {});
  });
  if (!micBarrier()) navigator.mediaDevices.addEventListener('devicechange', listDevices);

  // ---------------------------------------------------------------------------------------
  // The page

  /** Loudness on a meter: 0 at -60 dB or below, 1 at full scale. */
  const meter = (peak) => (peak > 0.001 ? Math.max(0, Math.min(1, 1 + (20 * Math.log10(peak)) / 60)) : 0);

  function barrierCard(kind) {
    const host = location.hostname;
    const port = location.port || '80';
    if (kind === 'unsupported') {
      return html`<section class="card rec-alert"><span class="rec-alert-icon">${icon('alert')}</span><div>
        <h2>This browser can't record</h2>
        <p>It has no microphone capture for web pages (getUserMedia and AudioWorklet). A current Chrome, Edge, Firefox or Safari has. The library and the other pages work as they are.</p></div></section>`;
    }
    return html`<section class="card rec-alert"><span class="rec-alert-icon">${svg('lock')}</span><div>
      <h2>The browser won't give this page the microphone</h2>
      <p>Browsers allow the microphone only on pages that came over HTTPS or from <span class="mono">localhost</span>, and this one was opened as <span class="mono">${location.origin}</span>. Nothing is wrong with the microphone. To record from this computer, do one of these:</p>
      <ol>
        <li><strong>Serve it over HTTPS.</strong> On the server, start AudioCool Desktop with <span class="mono">--https-self-signed</span> next to <span class="mono">--remote-ui</span>, then open <a href="https://${host}:${port}/">https://${host}:${port}/</a> and tell the browser to go on when it warns about the certificate (once).</li>
        <li><strong>Or come in through an SSH tunnel</strong>, which needs neither switch. On this computer run <span class="mono">ssh -L ${port}:localhost:${port} you@${host}</span> and open <a href="http://localhost:${port}/">http://localhost:${port}/</a>.</li>
      </ol>
      <p class="muted small">The library, search and the other pages work as they are; only recording needs this. README.md, "Hosting it on a server", has more.</p></div></section>`;
  }

  routes.record = async (el) => {
    if (!info()) { try { await loadInfo(); } catch (e) { /* the page works without it */ } }
    const INFO = info() || {};
    const barrier = micBarrier();
    let draftAt = null; // the moment the note being typed belongs to: when its first letter was typed
    let drawn = -1; // how many settled lines are on the page (-1: the empty state is)
    let frame = 0;
    let shown = { peaks: [0, 0], hold: [0, 0], held: [0, 0] };
    let wasOn = false; // whether a recording was running when the page was last drawn

    // Before a recording the page is the recorder and the sessions made last; while one runs
    // (data-rec="on") it is a strip with the words and the notes under it. record.css has both.
    el.innerHTML = out(html`<div class="record" id="record" data-rec="off">
      <div class="page-head"><div><h1>Record</h1>
        <div class="sub">From this computer's microphone straight into the library${INFO.name ? html` on <strong>${INFO.name}</strong>` : ''}, with the words as they are said.</div></div></div>
      <div id="rec-problem"></div>
      ${barrier ? barrierCard(barrier) : html`<section class="card recorder" id="recorder">
        <div class="rec-top">
          <div class="rec-main"><button class="rec-btn" id="rec-main" type="button"></button><span class="rec-word" aria-hidden="true">Record</span></div>
          <div class="rec-now">
            <div class="rec-clock" id="rec-clock">00:00</div>
            <div class="rec-status" id="rec-status"></div>
          </div>
          <div class="rec-side">
            <div class="rec-meters" id="rec-meters" aria-label="Microphone level"></div>
            <div class="rec-actions" id="rec-actions"></div>
          </div>
        </div>
        <div class="rec-setup">
          <label class="field">Title<input class="input" id="rec-title" maxlength="200" placeholder="${defaultTitle()}" autocomplete="off"></label>
          <label class="field">Microphone<select class="select" id="rec-mic"></select></label>
          <div class="rec-summary" id="rec-summary"></div>
          <div class="rec-granted small" id="rec-granted"></div>
        </div>
      </section>`}
      <div class="panes rec-panes">
        <section class="card pane pane-transcript">
          <div class="pane-head"><h3>Live transcript</h3><span class="model-label" id="rec-live"></span></div>
          <div class="pane-body scroll" id="rec-text"></div>
          <div class="rec-about" id="rec-about"></div>
        </section>
        <section class="card pane pane-notes">
          <div class="pane-head"><h3>Notes</h3><span class="muted small" id="rec-note-count"></span></div>
          <form class="rec-compose" id="rec-compose">
            <textarea class="input" id="rec-note" rows="2" placeholder="Type a note. It is linked to the moment you start typing."></textarea>
            <div class="row">
              <button class="btn sm" type="button" id="rec-mark" title="Mark this moment without writing anything">${svg('star')}Mark</button>
              <span class="muted small grow" id="rec-note-at"></span>
              <button class="btn sm primary" type="submit" id="rec-add">Add note</button>
            </div>
          </form>
          <div class="pane-body scroll" id="rec-notes"></div>
        </section>
      </div>
      <section class="rec-recent" id="rec-recent" aria-label="Recent sessions"></section>
    </div>`);

    const page = $('#record', el);
    const mainBtn = $('#rec-main', el), status = $('#rec-status', el), actions = $('#rec-actions', el);
    const clock = $('#rec-clock', el), meters = $('#rec-meters', el), granted = $('#rec-granted', el);
    const titleBox = $('#rec-title', el), micBox = $('#rec-mic', el);
    const noteBox = $('#rec-note', el), noteAt = $('#rec-note-at', el), notesBox = $('#rec-notes', el), textBox = $('#rec-text', el);

    // -- the recorder card -------------------------------------------------------------
    function renderState() {
      const problem = $('#rec-problem', el);
      problem.innerHTML = rec.problem ? out(html`<div class="card job-banner err"><span style="color:var(--err)">${icon('alert')}</span>
        <div class="grow"><strong>${rec.problem.title}</strong><div class="small">${rec.problem.text}
          ${rec.problem.session ? html` <a href="#/session/${encodeURIComponent(rec.problem.session)}">Open the session</a>` : ''}</div></div>
        <button class="btn sm ghost" id="rec-dismiss" aria-label="Dismiss">${icon('x')}</button></div>`) : '';
      const dismiss = $('#rec-dismiss', problem);
      if (dismiss) dismiss.addEventListener('click', () => { rec.problem = null; changed(); });
      const on = active();
      page.dataset.rec = on ? 'on' : 'off';
      if (wasOn && !on) loadRecent(); // the list comes back into view: with what was just recorded, if it stayed here
      wasOn = on;
      $('#rec-compose', el).classList.toggle('off', !rec.stream);
      noteBox.disabled = $('#rec-mark', el).disabled = $('#rec-add', el).disabled = !rec.stream;
      if (barrier) return;
      const busy = rec.state === 'opening' || rec.state === 'starting' || rec.state === 'stopping';
      mainBtn.className = `rec-btn ${on ? 'on' : ''} ${rec.state === 'recording' ? 'live' : ''}`;
      mainBtn.disabled = busy;
      // The one button: round, with "Record" under it; a recording made, it says what it does then.
      mainBtn.innerHTML = on ? `${ICON.stop}<span>Stop and save</span>` : ICON.mic;
      mainBtn.title = on ? 'Stop and save' : 'Start recording';
      mainBtn.setAttribute('aria-label', mainBtn.title);
      const badge = {
        idle: html`<span class="muted">Not recording</span>`,
        opening: html`<span class="badge"><span class="dot"></span>Opening the microphone…</span>`,
        ready: html`<span class="badge ok">${icon('check')}Microphone open</span><span class="muted">not recording yet</span>`,
        starting: html`<span class="badge"><span class="dot"></span>Starting…</span>`,
        recording: html`<span class="badge rec run"><span class="dot"></span>Recording</span>`,
        paused: html`<span class="badge warn">Paused</span><span class="muted">nothing is being recorded</span>`,
        stopping: html`<span class="badge accent run"><span class="dot"></span>Saving…</span>`,
      }[rec.state];
      status.innerHTML = out(html`${badge}${rec.net ? html`<span class="rec-net">${icon('alert')}${rec.net}</span>` : ''}`);
      actions.innerHTML = out(
        rec.state === 'recording' ? html`<button class="btn" id="rec-pause" type="button">${icon('pause')}Pause</button>`
          : rec.state === 'paused' ? html`<button class="btn primary" id="rec-resume" type="button">${svg('mic')}Resume</button>`
            : rec.state === 'idle' ? html`<button class="btn" id="rec-test" type="button">${svg('mic')}Test the microphone</button>`
              : rec.state === 'ready' ? html`<button class="btn" id="rec-close" type="button">Close the microphone</button>` : '');
      const bind = (id, fn) => { const b = $(id, actions); if (b) b.addEventListener('click', fn); };
      bind('#rec-pause', pause); bind('#rec-resume', resume); bind('#rec-test', test);
      bind('#rec-close', async () => { await closeMic(); rec.state = 'idle'; changed(); });
      titleBox.disabled = on || busy;
      micBox.disabled = on || busy;
      // What was set up, in words: the fields can't be changed while it records, and aren't shown.
      $('#rec-summary', el).innerHTML = on ? out(html`<strong>${rec.title}</strong>`) : '';
      renderGranted();
      renderMeters();
    }

    function renderMeters() {
      const channels = rec.format ? rec.format.channels : 2;
      const names = channels === 2 ? ['L', 'R'] : [''];
      if (meters.dataset.channels !== String(channels)) {
        meters.dataset.channels = String(channels);
        meters.innerHTML = out(names.map((name) => html`<div class="meter-row">${name ? html`<span class="meter-name">${name}</span>` : ''}
          <div class="meter"><div class="meter-fill"></div><div class="meter-hold"></div></div></div>`));
      }
      meters.classList.toggle('off', !rec.ctx || rec.state === 'paused');
    }

    function renderGranted() {
      if (!rec.format || !rec.granted) {
        granted.innerHTML = out(html`<span class="muted">Asks the browser for the microphone as it is: two channels, with echo cancellation, noise suppression and automatic gain switched off. What it gives is shown here.</span>`);
        return;
      }
      const g = rec.granted;
      const kept = [['echoCancellation', 'echo cancellation'], ['noiseSuppression', 'noise suppression'], ['autoGainControl', 'automatic gain']];
      const on = kept.filter(([key]) => g[key] === true || (typeof g[key] === 'string' && g[key] !== 'none')).map(([, name]) => name);
      const unknown = kept.filter(([key]) => g[key] === undefined).map(([, name]) => name);
      const channels = rec.format.channels;
      const micRate = g.sampleRate && g.sampleRate !== rec.format.sampleRate ? ` (the microphone runs at ${number(g.sampleRate)} Hz)` : '';
      granted.innerHTML = out(html`<span class="rec-got"><strong>The browser gave:</strong> ${channels === 2 ? 'two channels' : 'one channel'} at ${number(rec.format.sampleRate)} Hz${micRate}, from ${rec.label}.</span>
        ${channels === 1 ? html`<span class="muted"> Two were asked for; this microphone, or this browser, gives one.</span>` : ''}
        ${on.length ? html`<span class="rec-kept"> It kept ${on.join(' and ')} switched on, which changes the sound.</span>` : html`<span class="muted"> Echo cancellation, noise suppression and automatic gain are off${unknown.length ? ` (it doesn't say about ${unknown.join(' or ')})` : ''}.</span>`}`);
    }

    function renderDevices() {
      // The one chosen; with none chosen and the microphone open, the one the browser picked.
      const current = rec.deviceId || (rec.media && rec.granted && rec.granted.deviceId) || '';
      const named = rec.devices.some((d) => d.label);
      micBox.innerHTML = out(html`<option value="">${named || !rec.devices.length ? 'The system\'s default microphone' : 'Default (names appear once the browser allows the microphone)'}</option>
        ${rec.devices.map((d, i) => html`<option value="${d.deviceId}" ${d.deviceId === current ? 'selected' : ''}>${d.label || `Microphone ${i + 1}`}</option>`)}`);
    }

    // -- live transcript ---------------------------------------------------------------
    function renderText() {
      const label = $('#rec-live', el);
      const live = rec.live;
      // The head says only what needs saying about the live text: that it is starting, has
      // stopped or is behind. Which model writes it is in the quiet line under the words.
      if (!rec.stream) {
        label.innerHTML = '';
      } else if (!live || live.state === 'off') {
        label.innerHTML = out(html`<span class="badge">No live text on this server</span>`);
      } else if (live.state === 'failed' || live.error) {
        label.innerHTML = out(html`<span class="badge warn" title="${live.error || ''}">${icon('alert')}Live text stopped</span><span>the recording goes on</span>`);
      } else if (live.state !== 'ready') {
        label.innerHTML = out(html`<span class="badge"><span class="dot"></span>Live text is starting…</span>`);
      } else {
        label.innerHTML = rec.lagMs != null && rec.lagMs > 4000 ? out(html`<span>${Math.round(rec.lagMs / 1000)} s behind</span>`) : '';
      }
      const liveModel = (live && live.model) || INFO.liveModel;
      const finalModel = INFO.models ? (INFO.models.find((m) => m.id === INFO.defaultModel) || {}).name : null;
      const none = rec.stream && live && (live.state === 'failed' || live.state === 'off');
      $('#rec-about', el).innerHTML = out(html`${liveModel && !none ? html`Live text is written by ${liveModel} as you speak. ` : 'This recording has no live text. '}
        When you stop, the whole recording is transcribed again${finalModel ? html` by ${finalModel}` : ''}, and that is the transcript that is kept.`);
      if (!rec.lines.length && !rec.tail) {
        drawn = -1;
        textBox.innerHTML = out(html`<div class="transcript-empty"><svg viewBox="0 0 24 24">${raw(window.AudioCool.ICONS.speech.replace(/<\/?svg[^>]*>/g, ''))}</svg>
          <div>${none ? 'No words will show here for this recording.' : 'The words appear here as they are said.'}</div></div>`);
        return;
      }
      // The settled lines are only added to; the tail under them is redrawn as it changes.
      const atEnd = textBox.scrollHeight - textBox.scrollTop - textBox.clientHeight < 60;
      if (drawn < 0) { textBox.innerHTML = '<div id="rec-lines"></div><div id="rec-tail"></div>'; drawn = 0; }
      if (rec.lines.length > drawn) {
        $('#rec-lines', textBox).insertAdjacentHTML('beforeend', out(rec.lines.slice(drawn).map((line) =>
          html`<div class="line said"><span class="chip">${fmtTime(line.s)}</span><span class="line-text">${line.t}</span></div>`)));
        drawn = rec.lines.length;
      }
      $('#rec-tail', textBox).innerHTML = rec.tail
        ? out(html`<div class="line said tail"><span class="chip">${fmtTime(rec.tailStart || 0)}</span><span class="line-text">${rec.tail}</span></div>`) : '';
      if (atEnd) textBox.scrollTop = textBox.scrollHeight;
    }

    // -- the sessions made last --------------------------------------------------------
    let recent = '';
    async function loadRecent() {
      if (active()) return; // (out of view while a recording runs)
      let data;
      try { data = await api('/sessions'); } catch (e) { return; }
      const box = $('#rec-recent', el);
      const list = data.sessions.slice(0, RECENT);
      const sig = JSON.stringify([list, data.sessions.length]);
      if (!box || sig === recent) return;
      recent = sig;
      // (They have no days over them as the library's rows have, so yesterday's says so.)
      box.innerHTML = list.length ? out(html`<div class="panel-head"><h3>Recent</h3><span class="grow"></span>
        <a class="small" href="#/library">${data.sessions.length > list.length ? `All ${data.sessions.length} sessions` : 'Library'}</a></div>
        <div class="card sessions">${list.map((s) => sessionCard(s, daysAgo(s.createdAt) === 1 ? 'Yesterday' : undefined))}</div>`) : '';
    }

    // -- notes -------------------------------------------------------------------------
    function renderNotes() {
      $('#rec-note-count', el).textContent = rec.notes.length ? String(rec.notes.length) : '';
      if (!rec.notes.length) {
        notesBox.innerHTML = out(html`<div class="transcript-empty">${rec.stream ? 'No notes yet.' : 'Notes and marks are for a recording in progress. They go into its session, each at its moment.'}</div>`);
        return;
      }
      notesBox.innerHTML = out(rec.notes.map((n) => html`<div class="note-item linked said"><span class="chip">${fmtTime(n.offsetMs)}</span><div class="note-text">${n.text}</div></div>`));
      notesBox.scrollTop = notesBox.scrollHeight;
    }

    function noteMoment() {
      noteAt.textContent = draftAt == null ? '' : `at ${fmtTime(draftAt)}`;
    }
    noteBox.addEventListener('input', () => {
      // A note belongs to the moment its first letter was typed, not to when it was finished.
      if (!noteBox.value.trim()) draftAt = null; else if (draftAt == null) draftAt = positionMs();
      noteMoment();
    });
    const takeDraft = () => {
      const text = noteBox.value.trim();
      const at = draftAt == null ? positionMs() : draftAt;
      noteBox.value = ''; draftAt = null; noteMoment();
      return text ? { text, at } : null;
    };
    $('#rec-compose', el).addEventListener('submit', (e) => {
      e.preventDefault();
      const draft = takeDraft();
      if (draft) addNote(draft.text, draft.at);
      noteBox.focus();
    });
    noteBox.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('#rec-compose', el).requestSubmit(); }
    });
    $('#rec-mark', el).addEventListener('click', () => addNote(null, positionMs()));

    // -- buttons -----------------------------------------------------------------------
    const begin = () => start(titleBox.value.trim());
    const finish = () => stop(takeDraft());
    if (!barrier) {
      mainBtn.addEventListener('click', () => (active() ? finish() : begin()));
      micBox.addEventListener('change', () => pickDevice(micBox.value));
    }

    // -- clock and meters, each frame --------------------------------------------------
    function tick() {
      frame = requestAnimationFrame(tick);
      if (barrier) return;
      clock.textContent = fmtTime(positionMs());
      const now = performance.now();
      const fills = meters.querySelectorAll('.meter-fill'), holds = meters.querySelectorAll('.meter-hold');
      for (let c = 0; c < fills.length; c++) {
        const level = meter(rec.levels[c] || 0);
        shown.peaks[c] = level > shown.peaks[c] ? level : Math.max(level, shown.peaks[c] - 0.02); // falls back gently
        if (level >= shown.hold[c] || now - shown.held[c] > 1500) { shown.hold[c] = level; shown.held[c] = now; }
        fills[c].style.setProperty('--level', `${(shown.peaks[c] * 100).toFixed(1)}%`);
        holds[c].style.left = `${(shown.hold[c] * 100).toFixed(1)}%`;
        holds[c].classList.toggle('clip', (rec.levels[c] || 0) >= 0.98);
      }
    }

    const onChange = (what) => {
      if (what === 'state') { renderState(); renderText(); renderNotes(); }
      else if (what === 'text') renderText();
      else if (what === 'notes') renderNotes();
      else if (what === 'devices' && !barrier) renderDevices();
    };
    listeners.add(onChange);
    renderState(); renderText(); renderNotes();
    if (!barrier) { renderDevices(); listDevices(); }
    tick();
    loadRecent(); // (not waited for: the button is there at once)
    const stopRecent = poll(loadRecent, 5000);

    return {
      cleanup: () => {
        listeners.delete(onChange);
        cancelAnimationFrame(frame);
        stopRecent();
        // A microphone that was only being tested is let go; a recording goes on.
        if (rec.state === 'ready') closeMic().then(() => { rec.state = 'idle'; changed(); });
      },
    };
  };
})();
