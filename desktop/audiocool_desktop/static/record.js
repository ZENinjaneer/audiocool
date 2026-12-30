/* AudioCool Desktop: the Record page, the one the app opens on.
 *
 * It records from this browser's microphone straight into the library: the audio goes to the
 * server as a stream (16-bit PCM, about four pieces a second; see streams.py), the server keeps
 * it as it arrives and sends back live text, and when the recording stops it is an ordinary
 * session. The recorder belongs to the whole app, not to this page: a recording goes on while
 * the library or a session is open, and the navigation shows that it is running.
 *
 * It records a meeting on screen the same way, with two things added. The browser is asked for
 * a tab, a window or the screen with its sound, and the stream has two channels that mean
 * something: the microphone (whoever is recording) on the first, the meeting's sound (everybody
 * else) on the second. And the picture goes along as single frames, two a second, each with
 * its moment on the recording's clock, from which the server reads who was speaking.
 */
'use strict';

(() => {
  const { $, html, raw, out, icon, api, poll, toast, fmtTime, routes, loadInfo, info, sessionCard, daysAgo, myGroups, shareChoices, choiceShares, groupCalled, recorded,
    loadTeamLibraries, whereChoices, teamName, sessionHash } = window.AudioCool;

  const ICON = {
    screen: '<svg viewBox="0 0 24 24"><rect x="3" y="4.5" width="18" height="12" rx="2"/><path d="M8.5 20h7M12 16.5V20"/></svg>',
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
  /** A frame of the screen goes to the server once its audio has, give or take this (ms). */
  const FRAME_AHEAD_MS = 1000;
  /** A screen on which nothing moves is sent again this often all the same (ms). */
  const FRAME_REFRESH_MS = 5000;
  /** Frames this tab will hold for a server that doesn't answer; beyond that the oldest go. */
  const HOLD_FRAME_BYTES = 48 * 1024 * 1024;
  /** How long stopping waits for the last frames to reach the server (the audio is waited for without limit). */
  const LAST_FRAMES_MS = 8000;
  /** Buffers of the microphone the track's queue holds for a reader that is held up: about two
   * seconds of the 10 ms buffers browsers deliver (beyond that it drops the oldest). */
  const TRACK_QUEUE = 200;
  /** How much of the sound arrives is the time that has passed against the audio received, taken
   * at its least over this long (ms): a moment in which the page was held up and the audio waited
   * for it isn't a loss. */
  const LOSS_WINDOW_MS = 3000;
  /** Sound missing beyond both of these is lost, and the microphone's test says so: half a second,
   * and a hundredth of the time checked. Chosen by reasoning: a microphone's clock and the
   * computer's part by far less than a hundredth, and the capture runs a quarter of a second
   * behind at most. While a recording runs, the page warns where more than the half second went
   * missing over the last minute (LOSS_RECENT_MS): the warning is about sound being lost now, and
   * goes once it no longer is. The session page says what is missing by the same figures
   * (delivery() in streams.py on the server; what of that the page can promise, sessionWillSay). */
  const LOSS_MS = 500, LOSS_SHARE = 0.01, LOSS_RECENT_MS = 60000;
  /** No sound at all from the capture for this long (ms) while it records, and the page says so. */
  const QUIET_MS = 3000;
  // A meeting's recorded sound that is nothing at all (every sample zero) for this long is said on
  // the page; for SILENT_TELL_MS, in the tab's title and a notification too.
  const SILENT_MS = 10000;
  const SILENT_TELL_MS = 30000;
  const SILENT_PEAK = 0.5 / 32767; // below it a sample is sent as 0 (16-bit PCM)
  /** A recording's clock starts once the capture hands its sound over at the pace it is made:
   * this many pieces in a row, over about as long as the sound in them (a graph that has just
   * started can stand still for a couple of seconds although it says it is running). It starts
   * after this long (ms) all the same, and the measure then says what is missing. */
  const PACE_PIECES = 4, PACE_WAIT_MS = 6000;
  /** An audio graph started when a meeting is chosen, so that its start is over before the
   * recording's (it is used for the recording if that comes within this long, ms, and let go after). */
  const WARM_MS = 20000;
  /** What the server is told of it, at most this often while it changes (ms), and of how many places. */
  const LOSS_REPORT_MS = 5000, LOSS_PLACES = 200;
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
    // idle, choosing (the browser is asking what to share), asking (what was shared has no sound:
    // the person decides), opening, ready (microphone open, not recording), starting, recording,
    // paused, stopping
    state: 'idle',
    problem: null, // {title, text, session} about the last attempt, shown until the next one
    net: null, // why audio isn't getting to the server at the moment, if it isn't
    // what to record: 'mic' (the microphone) or 'meeting' (a meeting on screen, and the microphone)
    mode: 'mic',
    headphones: false, // a meeting: the person hears it through headphones, so the microphone is taken as it is
    // a meeting: what of it to record beside its picture, 'both' (the microphone and the meeting's
    // sound, a channel each), 'meeting' (the meeting's sound alone, one channel; the microphone
    // isn't opened) or 'mic' (the microphone as it is, the room and the loudspeakers with it)
    sources: 'both',
    alone: false, // the meeting being recorded is its sound alone
    // the microphone, and the capture that reads it (capture(): {how: 'track' or 'graph', port, ...})
    cap: null, media: null, format: null, granted: null, label: '', devices: [], deviceId: null,
    levels: [0, 0],
    capturing: false,
    delivery: null, // whether the capture gets all the sound there is (newDelivery()), while the microphone is open
    arrivals: [], // when the capture's last pieces came: [[performance.now(), frames]], the last PACE_PIECES
    paced: null, // waits for the pieces to come at their pace (soundAtPace)
    waits: {}, // what waits for the capture's answer: {flushed: fn, begun: fn}
    lastPieceAt: 0, // when the capture's last piece came
    silentSince: null, // since when a meeting's recorded sound has been nothing at all (heardLevel)
    heard: false, // whether a meeting's recorded sound has had any since the recording began
    muted: [], // the sources whose track the browser says is muted ('the microphone', 'the meeting\'s sound')
    gone: null, // a source of a meeting whose track ended while the recording goes on
    warm: null, // an audio graph started ahead of a meeting's recording (warmAudio)
    // what is shared of the screen: {media, video, sound, surface, width, height}
    screen: null,
    roles: null, // what the two channels are, in a meeting recorded with its sound: ['recorder', 'meeting']
    picture: null, // how the server keeps the frames of the screen ({fps, maxBytes, maxWidth}); null: it keeps none
    // the stream on the server
    stream: null, // {id, url, sessionId, recordingId}
    title: '', // what the session being recorded is called
    // On a server people sign in to, who can see what is recorded: a choice of shareChoices ('':
    // only the person), and the one the stream was started with (asked again as it ends).
    sharing: '', sharedAs: '',
    // And where it goes: the person's own Library ('') or one of their teams' (its id), and the
    // team the stream was started into ({id, name, space}; null for their own Library).
    team: '', teamAs: null,
    chunks: [], // captured audio the server hasn't called durable yet: [{offset, bytes}]
    captured: 0, // bytes captured since the recording started
    acked: 0, // bytes the server has
    durable: 0, // bytes the server has safely on disk
    pumping: false,
    lines: [], tail: '', tailStart: null, lagMs: null, live: null,
    notSpeech: null, // the server's notice while most of the sound hasn't been speech (notSpeechWords)
    notes: [],
  };
  try {
    rec.deviceId = localStorage.getItem('ac-mic') || null;
    rec.mode = localStorage.getItem('ac-record') === 'meeting' ? 'meeting' : 'mic';
    rec.headphones = localStorage.getItem('ac-headphones') === '1';
    rec.sources = ['meeting', 'mic'].includes(localStorage.getItem('ac-sources')) ? localStorage.getItem('ac-sources') : 'both';
  } catch (e) { /* private mode */ }

  const listeners = new Set();
  function changed(what = 'state') {
    listeners.forEach((fn) => fn(what));
    if (what === 'state') navBadge();
    if (what === 'state' || what === 'text') alertNotSpeech();
    if (what === 'state' || what === 'delivery') alertSilent();
  }

  /** What the page says of the server's notice that most of the sound hasn't been speech, while
   * a recording runs; '' otherwise. What was shared counts only where its sound is recorded: with
   * the microphone, or alone. */
  function noticeWords() {
    const sharing = rec.screen && (rec.roles || rec.alone) ? rec.screen : null;
    return rec.state === 'recording' ? notSpeechWords(rec.notSpeech, sharing) : '';
  }
  // The notice in the tab's title and in a notification, whatever page is open.
  const notSpeechAlerts = notSpeechAlert({ doc: document, win: window, Notification: window.Notification, answered: () => changed() });
  function alertNotSpeech() { notSpeechAlerts.update(noticeWords()); }
  /** What the tab's title and a notification say once a meeting's recorded sound has been
   * nothing at all for SILENT_TELL_MS, and the page says so (lossState); '' otherwise. Only of a
   * window or the screen, whose sound depends on the device the meeting plays through: a tab's
   * is silent whenever nobody in it makes a sound, which the page alone says. */
  function silentNotice() {
    const ms = silentFor();
    return ms >= SILENT_TELL_MS && allTheSound(rec.screen) && lossState() === 'silent' ? silentWords(rec.screen, ms) : '';
  }
  const silentAlerts = notSpeechAlert({ doc: document, win: window, Notification: window.Notification,
    marks: () => ({ title: SILENT_TITLE, heading: SILENT_HEADING, tag: SILENT_TAG }) });
  function alertSilent() { silentAlerts.update(silentNotice()); }
  document.addEventListener('visibilitychange', alertNotSpeech);
  document.addEventListener('visibilitychange', alertSilent);
  window.addEventListener('focus', alertSilent);
  window.addEventListener('focus', alertNotSpeech);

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
  /** Whether this browser can share a screen at all (a phone's can't). */
  const canShare = () => !micBarrier() && !!navigator.mediaDevices.getDisplayMedia;
  const meetingMode = () => rec.mode === 'meeting' && canShare();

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

  /** Opens the microphone and starts the capture. Resolves once audio is arriving.
   *
   * By itself the microphone is taken raw (no echo cancellation, noise suppression or gain
   * control), with two channels asked for, and read straight from its track where the browser
   * can do that (capture()). With `meeting`, the sound of what is shared of the screen is
   * captured beside it: the microphone, as one channel, is the first channel and the meeting's
   * sound the second. The microphone then has the browser's echo cancellation, which keeps what
   * the loudspeakers play of the meeting out of it, unless the person said they wear headphones. */
  async function openMic(meeting = null) {
    await closeMic();
    const wanted = meeting
      ? { echoCancellation: !rec.headphones, noiseSuppression: false, autoGainControl: false, channelCount: 1 }
      : { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 2 };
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
    try {
      await capture(media, meeting ? new MediaStream(meeting.getAudioTracks()) : null, meeting ? 2 : 0, 'The microphone opened, but no audio came from it.');
    } catch (e) {
      media.getTracks().forEach((t) => t.stop());
      throw e;
    }
    rec.granted = track.getSettings ? track.getSettings() : {};
    rec.label = track.label || 'Microphone';
    if (rec.granted.deviceId && rec.devices.some((d) => d.deviceId === rec.granted.deviceId)) rec.deviceId = rec.granted.deviceId;
    track.addEventListener('ended', () => { if (rec.media === media) micLost(); });
    watchTrack(track, 'the microphone');
    if (meeting) meeting.getAudioTracks().forEach((t) => watchTrack(t, 'the meeting\'s sound'));
    listDevices(); // now that it is allowed, the list has names
  }

  /** Follows what the browser says of a source's track while its capture is open: that the
   * microphone is muted (by the system, or because another program has the device), and that a
   * meeting's sound has ended while the recording goes on (with silence for it). (A meeting's
   * sound that is muted is silence through the graph, as it would be in the meeting: nothing to say.) */
  function watchTrack(track, name) {
    const cap = rec.cap;
    if (name !== 'the microphone') {
      track.addEventListener('ended', () => { if (rec.cap === cap) { rec.gone = name; changed('delivery'); } });
      return;
    }
    const mute = (on) => {
      if (rec.cap !== cap) return;
      rec.muted = rec.muted.filter((n) => n !== name).concat(on ? [name] : []);
      if (cap.mute) cap.mute(on);
      // (A muted track read straight hands over nothing, and its silence is put back once it
      // comes again: the measure stands still meanwhile, in a recording and in the microphone's
      // test alike. Through a graph it is silence as it comes.)
      if (cap.how === 'track' && (rec.capturing || rec.state === 'ready')) {
        if (on) pauseDelivery(); else resumeDelivery();
        if (on && rec.delivery) rec.delivery.wasMuted = true;
      }
      changed('delivery');
    };
    track.addEventListener('mute', () => mute(true));
    track.addEventListener('unmute', () => mute(false));
    if (track.muted) mute(true);
  }

  /** Starts capturing `media` (and `second` beside it, as the second channel) and waits for its
   * format. `channels` is how many the recording has, where that is fixed (0: as the source
   * delivers them).
   *
   * One source by itself is read straight from its track where the browser hands a page a
   * track's audio (MediaStreamTrackProcessor, in Chrome and Edge): the worker in pcm-reader.js
   * gets every buffer the capture delivers, with its moment, and no audio graph is involved.
   * Anywhere else, for two sources, which must stay in step sample for sample, and with `graph`,
   * the sources go through an audio graph into the capture node of pcm-worklet.js. That node has
   * no outputs, so that the browser keeps the graph's real output running (pcm-worklet.js says
   * why). The graph is the one warmAudio started, if there is one. */
  async function capture(media, second, channels, nothing, graph = false) {
    let cap = null;
    Object.assign(rec, { arrivals: [], muted: [], gone: null, lastPieceAt: performance.now() });
    if (!second && !graph && window.MediaStreamTrackProcessor && window.Worker) {
      try { cap = trackCapture(media.getAudioTracks()[0]); } catch (e) { cap = null; } // (the graph, then)
    }
    let ctx = null;
    try {
      if (!cap) {
        ctx = takeWarm() || new AudioContext({ latencyHint: 'interactive' });
        cap = graphCapture(ctx);
        await ctx.audioWorklet.addModule('/static/pcm-worklet.js');
        const node = new AudioWorkletNode(ctx, 'pcm-capture', { numberOfInputs: 1, numberOfOutputs: 0, processorOptions: channels ? { channels } : {} });
        cap.port = node.port;
        const mono = () => new GainNode(ctx, { channelCount: 1, channelCountMode: 'explicit', channelInterpretation: 'speakers' });
        const source = ctx.createMediaStreamSource(media);
        if (second) {
          // Each source as one channel, side by side: the microphone first, then the meeting.
          const both = new ChannelMergerNode(ctx, { numberOfInputs: 2 });
          source.connect(mono()).connect(both, 0, 0);
          ctx.createMediaStreamSource(second).connect(mono()).connect(both, 0, 1);
          both.connect(node);
        } else if (channels === 1) {
          source.connect(mono()).connect(node);
        } else {
          source.connect(node);
        }
      }
      const format = heardFrom(cap.port, nothing);
      if (ctx && ctx.state !== 'running') await ctx.resume();
      Object.assign(rec, { cap, media });
      rec.format = await format;
      closeWarm(); // (one that wasn't used: the microphone is read straight)
    } catch (e) {
      if (cap) cap.close();
      Object.assign(rec, { cap: null, media: null, format: null });
      // A browser that takes the track but hands nothing over from it: the graph, then.
      if (cap && cap.how === 'track' && media.getAudioTracks().every((t) => t.readyState === 'live')) return capture(media, second, channels, nothing, true);
      throw e;
    }
  }

  /** The capture through an audio graph (its capture node's `port` is set once it is made). It
   * runs on while a recording is paused, and the page lets what it hands over go meanwhile. */
  function graphCapture(ctx) {
    return {
      how: 'graph', port: null,
      running: () => ctx.state === 'running',
      close: () => ctx.close().catch(() => {}),
    };
  }

  /** The capture straight from a track: its processor's readable side is handed to the worker,
   * which reads it there, apart from this page's own work. The processor's queue holds a couple
   * of seconds of buffers for a worker that is held up, and drops the oldest beyond that. Throws
   * where the browser can't hand the readable side over. While a recording is paused the worker
   * reads on, so that the queue doesn't fill, and what it hands over is let go. */
  function trackCapture(track) {
    const processor = new MediaStreamTrackProcessor({ track, maxBufferSize: TRACK_QUEUE });
    const worker = new Worker('/static/pcm-reader.js');
    try {
      worker.postMessage({ type: 'start', readable: processor.readable }, [processor.readable]);
    } catch (e) {
      worker.terminate();
      throw e;
    }
    return {
      how: 'track', port: worker,
      running: () => true,
      mute: (on) => worker.postMessage({ type: 'muted', on }),
      close: async () => { worker.postMessage({ type: 'stop' }); setTimeout(() => worker.terminate(), 1000); },
    };
  }

  /** Starts an audio graph ahead of a meeting's recording, while the person chooses what to
   * share: a graph that has just started can stand still for a moment, and this one's moment is
   * then over before the recording starts (capture() takes it). Called where a click is being
   * handled, as a browser wants for sound. */
  function warmAudio() {
    if (!window.AudioContext || micBarrier()) return;
    const w = rec.warm;
    if (w && w.ctx.state !== 'closed' && performance.now() - w.at < WARM_MS / 2) return;
    closeWarm();
    let ctx;
    try { ctx = new AudioContext({ latencyHint: 'interactive' }); } catch (e) { return; }
    if (ctx.state !== 'running') ctx.resume().catch(() => {});
    const warm = { ctx, at: performance.now(), timer: 0 };
    warm.timer = setTimeout(() => { if (rec.warm === warm) closeWarm(); }, WARM_MS);
    rec.warm = warm;
  }

  /** The graph warmAudio started, for the capture to use; null if there is none (or it is old). */
  function takeWarm() {
    const w = rec.warm;
    rec.warm = null;
    if (!w) return null;
    clearTimeout(w.timer);
    if (w.ctx.state !== 'closed' && performance.now() - w.at < WARM_MS) return w.ctx;
    w.ctx.close().catch(() => {});
    return null;
  }

  function closeWarm() {
    const w = rec.warm;
    rec.warm = null;
    if (w) { clearTimeout(w.timer); w.ctx.close().catch(() => {}); }
  }

  /** What the capture says (from the browser's audio thread, or from the worker that reads the
   * track): the format once audio arrives (the promise this returns; it fails with `nothing` if
   * none does within eight seconds), then the audio, its levels, its answers to 'flush' and
   * 'begin', and from the worker that the track ended or couldn't be read. */
  function heardFrom(port, nothing) {
    return new Promise((resolve, reject) => {
      const giveUp = setTimeout(() => reject(new Error(nothing)), 8000);
      port.onmessage = (e) => {
        const m = e.data;
        if (m.type === 'format') { clearTimeout(giveUp); resolve({ channels: m.channels, sampleRate: m.sampleRate }); }
        else if (m.type === 'audio') onAudio(m);
        else if (m.type === 'level') { if (rec.state !== 'paused') rec.levels = m.peaks; heardLevel(m.peaks); }
        else if (m.type === 'flushed' || m.type === 'begun') { const done = rec.waits[m.type]; rec.waits[m.type] = null; if (done) done(); }
        else if ((m.type === 'ended' || m.type === 'error') && rec.cap && rec.cap.port === port) micLost(m.type === 'error' ? m.message || 'it couldn\'t be read' : null);
      };
    });
  }

  /** The channel that is a meeting's sound, where it is recorded; -1 where none is. */
  function meetingChannel() {
    return rec.alone ? 0 : rec.roles ? rec.roles.indexOf('meeting') : -1;
  }

  /** Keeps since when a meeting's sound, while it is recorded, has been nothing at all: the
   * browser gave a track for what was shared, and every sample on it is zero. A window or the
   * screen brings what the computer's default output device plays, so a meeting heard through
   * another device comes as exactly that. And whether any sound has come since the recording
   * began (rec.heard). `peaks` are the capture's, for each channel. */
  function heardLevel(peaks) {
    const c = meetingChannel();
    if (c < 0 || rec.state !== 'recording' || !rec.capturing) { rec.silentSince = null; return; }
    if (peaks[c] >= SILENT_PEAK) { rec.silentSince = null; rec.heard = true; } else if (rec.silentSince === null) rec.silentSince = performance.now();
  }

  /** How long a meeting's recorded sound has been nothing at all, in ms; 0 where it isn't. */
  function silentFor() {
    return rec.silentSince === null ? 0 : performance.now() - rec.silentSince;
  }

  /** Whether to say that a meeting's recorded sound is silent: it has been nothing at all for
   * SILENT_MS. Of a window or the screen at any time: its sound depends on the device the meeting
   * plays through, which can change while it is recorded. Of a tab only until its first sound: a
   * tab that has had some is silent whenever nobody in it makes a sound. */
  function silentNow() {
    return silentFor() >= SILENT_MS && (allTheSound(rec.screen) || !rec.heard);
  }

  /** A meeting's sound alone, as what is shared of the screen brings it: one channel, and no
   * microphone. The person recording isn't in it, as a meeting app doesn't send anybody their own
   * voice; nor is the room, nor any echo of the loudspeakers. It goes through an audio graph,
   * which keeps the time by the sound card: a shared source that hands nothing over for a while
   * (nothing playing) is silence there, as it is in the meeting. */
  async function openMeetingSound(shared) {
    await closeMic();
    const media = new MediaStream(shared.getAudioTracks());
    const track = media.getAudioTracks()[0];
    await capture(media, null, 1, 'The meeting\'s sound was shared, but none of it arrived.', true);
    rec.granted = track.getSettings ? track.getSettings() : {};
    rec.label = 'the meeting\'s sound';
    watchTrack(track, 'the meeting\'s sound');
  }

  async function closeMic() {
    const { cap, media } = rec;
    Object.assign(rec, { cap: null, media: null, format: active() ? rec.format : null, capturing: false, levels: [0, 0], delivery: active() ? rec.delivery : null, muted: [], silentSince: null });
    if (media) media.getTracks().forEach((t) => t.stop());
    if (cap) await cap.close();
  }

  // -- the screen -------------------------------------------------------------------------

  /** Asks the browser what to share: a tab, a window or the screen, with its sound where the
   * browser has it to give and it is to be recorded. The browser shows its own dialog; this has
   * to be called while the click that asked for it is still being handled. */
  function askForScreen() {
    const sound = rec.sources !== 'mic';
    return navigator.mediaDevices.getDisplayMedia({
      // A few frames a second are plenty: two of them a second are kept.
      video: { frameRate: { ideal: 5, max: 10 } },
      // The meeting's sound as it is. Left to itself the browser treats it as a voice of its
      // own to clean up, and takes steady sounds out of it.
      audio: sound ? { echoCancellation: false, noiseSuppression: false, autoGainControl: false, suppressLocalAudioPlayback: false } : false,
      systemAudio: sound ? 'include' : 'exclude', // offer the system's sound with a whole screen, where there is any to offer
      selfBrowserSurface: 'exclude', // not this tab
      monitorTypeSurfaces: 'include',
    });
  }

  /** What came of asking: the picture's track, whether sound came with it, and what kind of
   * thing was chosen ('browser' for a tab, 'window', 'monitor'; undefined if the browser doesn't say). */
  function screenOf(media) {
    const video = media.getVideoTracks()[0];
    const settings = video && video.getSettings ? video.getSettings() : {};
    const screen = { media, video, sound: media.getAudioTracks().length > 0, surface: settings.displaySurface, width: settings.width || 0, height: settings.height || 0 };
    // The person can end the sharing from the browser's own bar, or close what is shared.
    if (video) video.addEventListener('ended', () => { if (rec.screen === screen) screenLost(); });
    return screen;
  }

  function closeScreen() {
    const { screen } = rec;
    rec.screen = null;
    stopShots();
    if (screen) screen.media.getTracks().forEach((t) => t.stop());
  }

  /** Lets go of everything that is being captured. */
  async function closeAll() {
    closeScreen();
    await closeMic();
  }

  function screenProblem(e) {
    const name = e && e.name;
    if (name === 'NotAllowedError' || name === 'SecurityError' || name === 'AbortError') {
      return { title: 'Nothing was shared', text: 'The browser\'s dialog was closed without a choice, or the browser doesn\'t let this site share the screen. Press the button again to choose.' };
    }
    return { title: 'The screen can\'t be shared', text: (e && e.message) || String(e) };
  }

  /** What was shared, in words. */
  function surfaceWords(screen) {
    return { browser: 'a browser tab', window: 'a window', monitor: 'the whole screen' }[screen && screen.surface] || 'the screen';
  }

  /** Whether what was shared brings everything the computer plays. Chrome and Edge give a tab
   * its own sound, but a window or the whole screen only with all of the system's: no browser
   * gives one window's sound by itself (where a window or a screen comes with sound at all, which
   * is on Windows and ChromeOS). */
  function allTheSound(screen) {
    return !!(screen && screen.sound && (screen.surface === 'window' || screen.surface === 'monitor'));
  }

  /** The sound that came with what was shared, in words; '' where none did. */
  function shareSound(screen) {
    return !screen || !screen.sound ? '' : allTheSound(screen) ? 'with all the computer\'s sound' : 'with its sound';
  }

  /** Said beside a recording of what was shared, where its sound is everything the computer plays. */
  function allSoundWarning(screen) {
    return allTheSound(screen)
      ? 'Everything this computer plays is recorded with the meeting: music, videos, notification sounds. Sharing the meeting\'s browser tab instead records the meeting alone; otherwise, pause whatever else is playing.'
      : '';
  }

  /** What the session's recording says it was made from. `sources` is what was recorded: 'both',
   * 'meeting' (its sound alone) or 'mic' (the microphone, and the picture). */
  function meetingSource(screen, sources, label) {
    const what = !screen.sound ? `${surfaceWords(screen)}, without its sound` : sources === 'mic' ? `${surfaceWords(screen)}, its sound not recorded` : `${surfaceWords(screen)} ${shareSound(screen)}`;
    return sources === 'meeting' ? `Browser: a meeting on screen (${what}), without the microphone` : `Browser: a meeting on screen (${what}) and the microphone: ${label}`;
  }

  /** The notice while most of the sound hasn't been speech (`notSpeech` in the server's answer),
   * in words; '' while it is off. `screen` is what was shared, where its sound is recorded. */
  function notSpeechWords(notice, screen) {
    if (!notice || !notice.on) return '';
    const s = Math.round((notice.stretchMs || 60000) / 1000);
    const stretch = s === 60 ? 'the last minute' : s % 60 === 0 ? `the last ${s / 60} minutes` : `the last ${s} seconds`;
    return `For ${stretch}, most of the sound hasn't sounded like speech. The live text leaves such sound out, and the transcript can miss words said over it. `
      + (allTheSound(screen) ? 'Check whether something else is playing: everything this computer plays is recorded.' : 'Check whether something else is playing.');
  }

  /** What the page says while a meeting's recorded sound is nothing at all (heardLevel), for `ms`
   * so far. A window or the screen comes with what the computer's default output device plays,
   * so a meeting heard through another device (which a meeting app may choose by itself) isn't
   * in it; a tab's sound is silent while nothing in the tab plays. */
  function silentWords(screen, ms) {
    const time = ms < 60000 ? `${Math.round(ms / 1000)} s` : `${Math.floor(ms / 60000)} min`;
    const check = allTheSound(screen)
      ? 'The browser records what this computer\'s default output device plays, so a meeting heard through another device (a headset, a conference phone, a dock) isn\'t in it: make that device the default output in the system\'s sound settings, or have the meeting app play through the default one, or share the meeting\'s browser tab instead.'
      : 'Check that the meeting plays in the tab that was shared, and that the tab isn\'t muted.';
    return `The meeting's sound has been completely silent for ${time}: nothing at all is coming with what was shared. If the others are talking, they aren't being recorded. ${check}`;
  }

  /** The notice reaches someone looking at the meeting rather than this page in two more ways.
   * While it is on, the tab's title starts with NOT_SPEECH_TITLE. And where the page isn't in
   * front when it comes on, a desktop notification says it, once each time it comes on: silent,
   * since with a window or the screen shared its sound would be recorded too; under one tag, so
   * that another replaces it rather than stacking; and closed once the notice goes off, the
   * recording ends or the page comes to the front. A click on it brings the page to the front. */
  const NOT_SPEECH_TITLE = '⚠ Not speech · ';
  const NOT_SPEECH_HEADING = 'AudioCool: most of the sound isn\'t speech';
  const NOT_SPEECH_TAG = 'audiocool-not-speech';
  // The same for a meeting's sound that is nothing at all (silentNotice).
  const SILENT_TITLE = '⚠ No sound · ';
  const SILENT_HEADING = 'AudioCool: the meeting\'s sound is silent';
  const SILENT_TAG = 'audiocool-silent';

  /** What does the above, given the page's `document`, `window` and `Notification` (or stand-ins
   * for them) and what to call when the browser has answered whether it may notify. update(words)
   * takes what the page says of the notice ('' while it is off or no recording runs); ask() asks
   * the browser, in a click (the one that starts a recording, or the page's button for it), where
   * it hasn't been answered; notifications() says whether they can be shown: 'on', 'ask' (not
   * allowed yet: never asked, or the question put away unanswered) or 'off' (refused, not in
   * this browser, or a page that isn't secure; then nothing is asked again). Nothing in it throws.
   * `marks`, where the page gives it, answers with another notice's title mark, heading and tag
   * (asked when they are used: the silent share's are declared after the page first asks). */
  function notSpeechAlert(page) {
    const { doc, win, Notification: N, answered = () => {} } = page;
    const marks = () => (page.marks ? page.marks() : { title: NOT_SPEECH_TITLE, heading: NOT_SPEECH_HEADING, tag: NOT_SPEECH_TAG });
    let on = false, shown = null;
    const permission = () => { try { return N && win.isSecureContext !== false ? N.permission : 'denied'; } catch (e) { return 'denied'; } };
    const inFront = () => doc.visibilityState === 'visible' && (typeof doc.hasFocus !== 'function' || doc.hasFocus());
    const close = () => {
      if (!shown) return;
      try { shown.close(); } catch (e) { /* gone already */ }
      shown = null;
    };
    // (A notification says the first sentence and what to do; the page has room for the rest.)
    const brief = (words) => {
      const sentences = words.split('. ');
      return sentences.length > 2 ? `${sentences[0]}. ${sentences[sentences.length - 1]}` : words;
    };
    return {
      notifications: () => ({ granted: 'on', default: 'ask' })[permission()] || 'off',
      ask() {
        if (permission() !== 'default') return;
        try {
          const asked = N.requestPermission(answered); // (the old form calls back; the new one also gives a promise)
          if (asked && typeof asked.then === 'function') asked.then(answered, () => {});
        } catch (e) { /* nothing is asked */ }
      },
      update(words) {
        const now = !!words;
        if (now && !on && !inFront() && permission() === 'granted') {
          close();
          try {
            shown = new N(marks().heading, { body: brief(words), tag: marks().tag, silent: true });
            shown.onclick = () => {
              try { win.focus(); } catch (e) { /* the browser may not let it */ }
              close();
            };
          } catch (e) { shown = null; } // (where only a service worker may show one, as on Android)
        }
        if (!now || inFront()) close();
        on = now;
        const mark = marks().title; // (it stays where it stands: another notice's mark may be before it)
        const title = !on ? doc.title.split(mark).join('') : doc.title.includes(mark) ? doc.title : mark + doc.title;
        if (doc.title !== title) doc.title = title;
      },
    };
  }

  /** What the page says, if anything, where notifications can't be shown (`notifications` as
   * notSpeechAlert gives it) in recorder state `state`: while a recording runs, and where they can
   * still be allowed, also before it (a microphone being tried), so that they can be allowed
   * beforehand. {words, ask: whether to offer the button that asks}, or null. */
  function notificationsNote(state, notifications) {
    const recording = ['starting', 'recording', 'paused', 'stopping'].includes(state);
    if (notifications === 'on' || !(recording || (state === 'ready' && notifications === 'ask'))) return null;
    return { words: 'This page may not show notifications, so a warning (that most of the sound isn\'t speech, or that a meeting\'s sound is silent) shows only here and in the tab\'s title.', ask: notifications === 'ask' };
  }

  // -- frames of the screen ---------------------------------------------------------------

  const shots = {
    reader: null, // of the picture's frames, where the browser gives them one by one
    latest: null, fresh: false, // the frame that came last, and whether it has been sent
    video: null, // else: an element that plays the picture, to draw frames from
    canvas: null, form: 'image/webp', encoding: false,
    queue: [], bytes: 0, sending: null, // frames on their way: [{at, blob}], and the sending of them while it runs
    nextAt: 0, sentAt: -1e9, // the recording's clock: when the next is due, and when the last was taken
    taken: 0, kept: 0,
  };

  /** Starts taking frames of what is shared, if the server keeps them. */
  function startShots() {
    stopShots();
    dropShots();
    const screen = rec.screen;
    if (!screen || !screen.video || !rec.picture) return;
    Object.assign(shots, { nextAt: 0, sentAt: -1e9, taken: 0, kept: 0, form: 'image/webp' });
    if (window.MediaStreamTrackProcessor) {
      // The frames as the capture delivers them, whether or not this tab is in front (a tab
      // in the background draws nothing, and the meeting is usually what is in front).
      let reader;
      try { reader = new MediaStreamTrackProcessor({ track: screen.video, maxBufferSize: 1 }).readable.getReader(); } catch (e) { reader = null; }
      if (reader) {
        shots.reader = reader;
        (async () => {
          try {
            for (;;) {
              const { value, done } = await reader.read();
              if (done) break;
              if (shots.reader !== reader) { value.close(); break; }
              if (shots.latest) shots.latest.close();
              shots.latest = value;
              shots.fresh = true;
            }
          } catch (e) { /* the sharing ended */ }
        })();
        return;
      }
    }
    const video = document.createElement('video');
    video.muted = true; video.playsInline = true; video.srcObject = new MediaStream([screen.video]);
    video.play().catch(() => {});
    shots.video = video;
  }

  /** Stops taking frames. The ones already taken stay in line for the server. */
  function stopShots() {
    const { reader, latest, video } = shots;
    Object.assign(shots, { reader: null, latest: null, fresh: false, video: null });
    if (reader) reader.cancel().catch(() => {});
    if (latest) latest.close();
    if (video) { video.pause(); video.srcObject = null; }
  }

  function dropShots() {
    shots.queue = []; shots.bytes = 0;
  }

  function blobOf(canvas, type, quality) {
    if (canvas.convertToBlob) return canvas.convertToBlob({ type, quality });
    return new Promise((done) => canvas.toBlob(done, type, quality));
  }

  /** Takes a frame of the screen for the moment `at` of the recording, if one is due: reduced
   * to the width the server keeps, as WebP (JPEG where the browser can't make that). A screen
   * on which nothing has moved since the last frame is left out, the server shows the frame
   * before in its place, but not for long, so that the picture ends where the recording does. */
  async function takeShot(at, last = false) {
    if (!rec.stream || !rec.picture || shots.encoding) return;
    if (!last && at < shots.nextAt) return;
    let source = null, width = 0, height = 0;
    if (shots.reader) {
      if (!shots.latest || (!shots.fresh && at - shots.sentAt < (last ? 1 : FRAME_REFRESH_MS))) return;
      source = shots.latest; width = source.displayWidth; height = source.displayHeight;
    } else if (shots.video && shots.video.readyState >= 2) {
      source = shots.video; width = source.videoWidth; height = source.videoHeight;
    }
    if (!source || !width || !height) return;
    const step = 1000 / (rec.picture.fps || 2);
    if (last && Math.floor(at / step) <= Math.floor(shots.sentAt / step)) return; // that half second has its frame
    shots.nextAt = (Math.floor(at / step) + 1) * step;
    shots.sentAt = at;
    shots.fresh = false;
    const scale = Math.min(1, (rec.picture.maxWidth || 1920) / width);
    const w = Math.max(2, Math.round(width * scale)), h = Math.max(2, Math.round(height * scale));
    if (!shots.canvas) shots.canvas = window.OffscreenCanvas ? new OffscreenCanvas(w, h) : document.createElement('canvas');
    const canvas = shots.canvas;
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    shots.encoding = true;
    try {
      canvas.getContext('2d').drawImage(source, 0, 0, w, h);
      let blob = await blobOf(canvas, shots.form, shots.form === 'image/webp' ? 0.6 : 0.7);
      if (blob && blob.type !== shots.form) { // this browser doesn't write WebP: JPEG, then, from now on
        shots.form = 'image/jpeg';
        blob = await blobOf(canvas, shots.form, 0.7);
      }
      const most = rec.picture.maxBytes || 2 * 1024 * 1024;
      if (blob && blob.size > most) blob = await blobOf(canvas, 'image/jpeg', 0.4);
      if (!blob || blob.size > most || !rec.stream) return;
      shots.taken += 1;
      shots.queue.push({ at: Math.floor(at), blob });
      shots.bytes += blob.size;
      while (shots.bytes > HOLD_FRAME_BYTES && shots.queue.length > 1) shots.bytes -= shots.queue.shift().blob.size;
    } catch (e) {
      /* a frame that can't be drawn or encoded is one frame fewer */
    } finally {
      shots.encoding = false;
    }
    pumpShots();
  }

  const ackedMs = () => (rec.format ? (rec.acked / frameBytes()) * 1000 / rec.format.sampleRate : 0);

  /** Sends the frames that wait, one after the other, each once the audio of its moment has
   * reached the server (which takes none from further on than its audio has got). Resolves
   * when none is left that can be sent now. Nothing in the usual course of this waits on a
   * timer: the tab is mostly in the background, where the browser lets timers run seldom. */
  function pumpShots() {
    if (!shots.sending) shots.sending = sendShots().finally(() => { shots.sending = null; });
    return shots.sending;
  }

  async function sendShots() {
    while (rec.stream && shots.queue.length) {
      const stream = rec.stream, shot = shots.queue[0];
      if (shot.at > ackedMs() + FRAME_AHEAD_MS) break; // after the next answer about the audio
      let res;
      try {
        res = await fetch(`${stream.url}/frames?at=${shot.at}`, {
          method: 'POST', headers: { 'X-AudioCool': '1', 'Content-Type': shot.blob.type }, body: shot.blob, signal: within(20000),
        });
      } catch (e) {
        await sleep(1000); // (the audio's own sending says that the server isn't answering)
        continue;
      }
      if (rec.stream !== stream) break;
      if (res.status === 409 || res.status >= 500) { await sleep(500); continue; } // not yet: the audio first
      if (shots.queue[0] === shot) { shots.queue.shift(); shots.bytes -= shot.blob.size; }
      if (res.ok) {
        const data = await res.json().catch(() => null);
        if (data && data.kept) shots.kept += 1;
      }
    }
  }

  /** Waits, but not for long, until the frames that were taken have reached the server. */
  function shotsSent(ms) {
    return Promise.race([pumpShots(), sleep(ms)]);
  }

  /** Sends the capture `message` and waits for its answer `reply` (not for long). */
  function tell(message, reply) {
    if (!rec.cap || !rec.cap.port || !rec.cap.running()) return Promise.resolve();
    return new Promise((resolve) => {
      const timer = setTimeout(() => { rec.waits[reply] = null; resolve(); }, 600);
      rec.waits[reply] = () => { clearTimeout(timer); resolve(); };
      rec.cap.port.postMessage(message);
    });
  }

  /** Has the capture hand over what it holds (under half a second). */
  const flush = () => tell('flush', 'flushed');
  /** Has the capture let go of what it holds, so that the next piece holds only sound from now
   * on: the recording starts, or goes on after a pause, with it. (The capture runs while nothing
   * is recorded, and holds up to a third of a second.) The caller sets `capturing` as this
   * resolves, before the next piece is taken in. */
  const begin = () => tell('begin', 'begun');

  /** Whether the capture hands its sound over at the pace it is made: its last pieces came over
   * about as long as the sound in them, and the last of them lately. */
  function atPace() {
    const a = rec.arrivals, rate = rec.format ? rec.format.sampleRate : 0;
    if (!rate || a.length < PACE_PIECES || performance.now() - a[a.length - 1][0] > 500) return false;
    let sound = 0;
    for (let i = 1; i < a.length; i++) sound += (a[i][1] / rate) * 1000;
    const span = a[a.length - 1][0] - a[0][0];
    return span >= 0.6 * sound && span <= 1.4 * sound;
  }

  /** Waits until the capture hands its sound over at its pace, or `ms` at most. */
  function soundAtPace(ms) {
    if (atPace()) return Promise.resolve(true);
    return new Promise((resolve) => {
      const timer = setTimeout(() => { rec.paced = null; resolve(false); }, ms);
      rec.paced = () => { clearTimeout(timer); rec.paced = null; resolve(true); };
    });
  }

  function onAudio(m) {
    const now = performance.now();
    rec.lastPieceAt = now;
    rec.arrivals.push([now, m.frames]);
    if (rec.arrivals.length > PACE_PIECES) rec.arrivals.shift();
    if (rec.paced && atPace()) rec.paced();
    if (rec.delivery && (rec.capturing || rec.state === 'ready')) measure(m);
    if (!rec.capturing) return;
    const bytes = new Uint8Array(m.pcm);
    rec.chunks.push({ offset: rec.captured, bytes });
    rec.captured += bytes.length;
    rec.lastAudioAt = performance.now();
    if (rec.captured - rec.durable > HOLD_BYTES) {
      fail({ title: 'Recording stopped: the server hasn\'t answered for too long', text: 'This tab was holding more audio than it can keep. What reached the server is in the library.' });
      return;
    }
    pump();
    // The picture keeps the audio's time: a frame is taken as the audio passes each half second,
    // so a pause, during which no audio comes, has no frames and moves none.
    if (rec.screen && rec.picture) takeShot(positionMs());
  }

  // -- whether all of the sound arrives ------------------------------------------------------

  /** A new measure of whether the capture gets all the sound there is, while the microphone is
   * open for a test or a recording runs: the audio received against the time that has passed
   * (pauses left out), and the places where the capture itself saw buffers go missing (the
   * track's own moments, pcm-reader.js: there what is missing is put back as silence). */
  function newDelivery(from = null) {
    return { how: rec.cap ? rec.cap.how : null, spanAt: from, beforeMs: 0, passedMs: 0, received: 0, filled: 0, gaps: 0, places: [],
      window: [], shortMs: 0, lostMs: 0, history: [], recentMs: 0, worstMinuteMs: 0, mutedFrames: 0, wasMuted: false,
      shown: '', toldAt: 0, reported: null, reportedAt: 0, sending: null };
  }

  /** Takes in a piece of audio; without one (`m` null: each second, from the clock), the time
   * that has passed, so that sound that stops coming shows as soon as a piece that comes. */
  function measure(m) {
    const d = rec.delivery, rate = rec.format ? rec.format.sampleRate : 0;
    if (!rate) return;
    const now = performance.now();
    if (m) {
      // (While the browser says a microphone read straight is muted, the measure stands still:
      // nothing comes, and the silence is put back once it comes again. What does come is the
      // recording's all the same, and counts in its time: mutedFrames.)
      if (d.how === 'track' && rec.muted.length) { if (rec.capturing) d.mutedFrames += m.frames; return; }
      if (d.spanAt === null) d.spanAt = now - (m.frames / rate) * 1000; // (the first piece took its own length to gather)
      const at = rec.captured / frameBytes(); // where in the recording this piece begins, in samples
      let silence = 0; // put in for a muted track: its own silence, neither lost nor received
      for (const [offset, frames, filled, muted] of m.holes || []) {
        if (muted) { if (filled) silence += frames; continue; }
        d.gaps += 1;
        if (!filled) continue; // (what wasn't filled shows as time without audio, below)
        d.filled += frames;
        if (rec.capturing && d.places.length < LOSS_PLACES) d.places.push([Math.round(((at + offset) / rate) * 1000), Math.round((frames / rate) * 1000)]);
      }
      d.received += m.frames - silence;
      if (rec.capturing) d.mutedFrames += silence;
    } else if (d.spanAt === null) {
      return;
    }
    d.passedMs = d.beforeMs + (now - d.spanAt);
    d.window.push([now, d.passedMs - (d.received / rate) * 1000]);
    while (now - d.window[0][0] > LOSS_WINDOW_MS) d.window.shift();
    // Pieces that arrive all at once, after the page was held up, say nothing until a second
    // has passed over them: the last of them may still be on its way.
    if (now - d.window[0][0] >= 1000) {
      let short = Infinity;
      for (const [, v] of d.window) short = Math.min(short, v);
      d.shortMs = Math.max(short, 0);
    }
    // (The silence put in is counted as received, so it is added here.)
    d.lostMs = Math.round((d.filled / rate) * 1000 + d.shortMs);
    // What went missing over the last minute: what the page warns of while it records.
    const h = d.history;
    if (!h.length || d.passedMs - h[h.length - 1][0] >= 1000) h.push([d.passedMs, d.lostMs]);
    while (h.length > 1 && d.passedMs - h[1][0] >= LOSS_RECENT_MS) h.shift();
    d.recentMs = Math.max(d.lostMs - h[0][1], 0);
    if (rec.capturing) d.worstMinuteMs = Math.max(d.worstMinuteMs, d.recentMs); // (told the server: the session says it)
    const shown = lossState();
    if (shown !== d.shown || now - d.toldAt >= 1000) { d.shown = shown; d.toldAt = now; changed('delivery'); }
    if (rec.capturing && rec.stream) reportDelivery(false);
  }

  const lossNotable = (lostMs, passedMs) => lostMs >= Math.max(LOSS_MS, LOSS_SHARE * passedMs);

  /** What the server is told of the recording's sound (check_capture in streams.py): how it is
   * read, the recording's time (pauses left out; the time a track was muted is in it, as its
   * silence is in the recording), what is missing of that, what was put back as silence, the
   * most that went missing within any minute of it (what the page warned of, at its worst), how
   * many times the capture saw sound go missing, and where it put the silence. */
  function reportOf(d) {
    const rate = rec.format.sampleRate;
    return { how: d.how, recordingMs: Math.round(d.passedMs + (d.mutedFrames / rate) * 1000), lostMs: d.lostMs, filledMs: Math.round((d.filled / rate) * 1000),
      worstMinuteMs: d.worstMinuteMs, gaps: d.gaps, places: d.places };
  }

  /** Whether the session page will say that the recording is missing part of its sound, however
   * long it goes on, from what the server is told of it (reportOf): the parts of the rule of
   * delivery() in streams.py that only grow as the recording goes on, half a second put back as
   * silence or missing within one minute. The page promises it only where this holds; a change
   * there is a change here. The rest of that rule, a hundredth of the recording missing, is
   * judged on the whole recording once it ends, and a share of the recording so far can fall
   * below it by then: on that alone the page says what was lost and promises nothing. (The
   * session may say more than was promised: that is the safe side.) */
  const sessionWillSay = (r) => r.filledMs >= LOSS_MS || r.worstMinuteMs >= LOSS_MS;

  /** What there is to say of the sound arriving, in a word: '' (nothing), 'muted' (the browser
   * says a source is), 'gone' (a meeting's sound ended), 'quiet' (no sound has come for a few
   * seconds), 'silent' (a meeting's recorded sound is nothing at all: silentNow),
   * 'losing' (sound is being lost: more than LOSS_MS of it over the last minute while
   * recording, or of what the test has heard), 'lost' (some was lost earlier while recording:
   * enough for the session to say so, sessionWillSay, or a hundredth of the recording so far). */
  function lossState() {
    const d = rec.delivery;
    if (!d || !rec.cap || !rec.format) return '';
    const testing = rec.state === 'ready';
    if (!testing && rec.state !== 'recording') return '';
    if (rec.muted.length) return 'muted';
    if (rec.gone) return 'gone';
    if (performance.now() - rec.lastPieceAt > QUIET_MS) return 'quiet';
    if (!testing && silentNow()) return 'silent';
    if (testing) return lossNotable(d.lostMs, d.passedMs) ? 'losing' : '';
    if (d.recentMs >= LOSS_MS) return 'losing';
    const report = reportOf(d);
    return sessionWillSay(report) || lossNotable(report.lostMs - report.filledMs, report.recordingMs) ? 'lost' : '';
  }

  function pauseDelivery() {
    const d = rec.delivery;
    if (!d || d.spanAt === null) return;
    d.beforeMs += performance.now() - d.spanAt;
    d.passedMs = d.beforeMs;
    d.spanAt = null;
    d.window = [];
  }

  function resumeDelivery() {
    const d = rec.delivery;
    if (!d || d.spanAt !== null || (d.how === 'track' && rec.muted.length)) return; // (it goes on once the microphone is no longer muted)
    d.spanAt = performance.now();
    d.window = [];
  }

  /** Tells the server what is known of the recording's sound (the stream's record keeps it):
   * when it has changed, and not more often than every few seconds; at the end, in any case. */
  async function reportDelivery(last) {
    const d = rec.delivery, stream = rec.stream;
    if (!d || !stream || !rec.format) return true; // (nothing to tell)
    const body = reportOf(d);
    const before = d.reported;
    const moved = !before || Math.abs(body.lostMs - before.lostMs) >= 250 || body.worstMinuteMs - before.worstMinuteMs >= 250 || body.gaps !== before.gaps;
    if (!last && (!moved || performance.now() - d.reportedAt < LOSS_REPORT_MS || d.sending)) return true;
    if (!last && !before && !body.lostMs && !body.gaps) return true; // (nothing to say yet)
    d.reportedAt = performance.now();
    d.reported = body;
    const send = fetch(`${stream.url}/capture`, {
      method: 'POST', headers: { 'X-AudioCool': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: within(15000), keepalive: last,
    }).then((res) => res.ok || res.status === 404).catch(() => false);
    d.sending = send;
    const ok = await send;
    d.sending = null;
    if (!ok) d.reported = before; // (sent again with the next change, or at the end)
    return ok;
  }

  /** What is missing, as a person reads it: "4.2 s", or "1:12". */
  const missing = (ms) => (ms < 60000 ? `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)} s` : fmtTime(ms));

  /** What the page says of it (lossState): while a recording runs, only where something is
   * wrong now, and quietly that some sound was lost earlier; while the microphone is open for a
   * test, how the test stands. */
  function deliveryWords() {
    const d = rec.delivery;
    if (!d || !rec.cap) return '';
    const state = lossState();
    const what = rec.screen ? 'the sound' : 'the microphone\'s sound';
    const share = (of) => (of ? Math.round((d.lostMs / of) * 100) : 0);
    // (Where the browser can't read a track straight, one that can may do better with the microphone alone.)
    const advice = d.how === 'graph' && !window.MediaStreamTrackProcessor && !rec.screen
      ? ' Chrome and Edge read the microphone without losing any: recording in one of them may help.' : '';
    const alert = (words) => html`<span class="rec-net rec-loss">${icon('alert')}<span>${words}</span></span>`;
    const testing = rec.state === 'ready';
    if (state === 'muted') {
      return alert(html`The browser says ${rec.muted.join(' and ')} ${rec.muted.length > 1 ? 'are' : 'is'} muted, by the system or because another program has taken it: nothing comes from it meanwhile.
        ${testing ? '' : 'The recording goes on, with silence in its place. '}Check the microphone's switch and the system's sound settings.`);
    }
    if (state === 'gone') return alert(html`The browser stopped sharing ${rec.gone}. The recording goes on${rec.alone ? ', with silence' : ', with silence for it'}; to have it again, stop and save, and record again.`);
    if (state === 'quiet') {
      return alert(html`No sound has come from ${rec.alone ? 'the meeting' : rec.screen ? 'the capture' : 'the microphone'} for ${missing(performance.now() - rec.lastPieceAt)}.
        ${testing ? '' : 'The recording goes on. '}If it doesn't come back, stop and save, and check the microphone.`);
    }
    if (state === 'silent') return alert(silentWords(rec.screen, silentFor()));
    if (!testing) {
      if (!state) return '';
      // What the session will say is promised only where it will say it however long the
      // recording goes on (sessionWillSay, which 'losing' implies); and where, only where
      // silence was put in, which a graph never does.
      const report = reportOf(d), said = sessionWillSay(report), where = d.places.length ? ', and where' : '';
      if (state === 'losing') {
        return alert(html`This browser is losing part of ${what}: about ${missing(d.recentMs)} of the last minute is missing, ${missing(d.lostMs)} of the ${fmtTime(report.recordingMs)} recorded (${share(report.recordingMs)} %).
          The recording goes on${said ? `, and its session will say how much is missing${where}` : ''}. If this goes on, stop and save, reload this page and record again.${advice}`);
      }
      if (state === 'lost') return html`<span class="rec-loss-past">About ${missing(d.lostMs)} of ${what} went missing earlier; none is being lost now.${said ? ` The session will say how much${where}.` : ''}</span>`;
      return '';
    }
    if (d.passedMs < 3000) return html`<span class="rec-check">Checking that all of ${what} arrives…</span>`;
    if (state === 'losing') {
      return html`<span class="rec-check rec-kept">Not all of ${what} is arriving: ${missing(d.lostMs)} of the ${fmtTime(d.passedMs)} checked is missing (${share(d.passedMs)} %). A recording made now would have gaps in it.${advice}</span>`;
    }
    return html`<span class="rec-check rec-whole">All of ${what} has arrived, over the ${fmtTime(d.passedMs)} checked so far${d.wasMuted ? ' (the time it was muted left out)' : ''}.${d.passedMs < 60000
      ? ' Leave it open a minute or more for a fair test: a browser can start losing sound only after half a minute of it.' : ''}</span>`;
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
    rec.notSpeech = data.notSpeech || null;
    changed('text');
    if (shots.queue.length) pumpShots(); // the frames whose audio has now arrived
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
      rec.delivery = newDelivery(); // (from the next piece of audio on)
    } catch (e) {
      rec.state = 'idle'; rec.problem = micProblem(e);
    }
    changed();
  }

  async function start(title) {
    if (rec.state !== 'idle' && rec.state !== 'ready') return;
    if (meetingMode()) return startMeeting(title);
    const wasOpen = rec.state === 'ready';
    rec.title = title || defaultTitle();
    rec.state = wasOpen ? 'starting' : 'opening'; rec.problem = null; changed();
    try {
      if (!wasOpen) await openMic();
    } catch (e) {
      rec.state = 'idle'; rec.problem = micProblem(e); changed();
      return;
    }
    await beginStream(`Browser microphone: ${rec.label}`);
  }

  /** The capture is open: starts the stream on the server and the recording. `roles` says what
   * the two channels are, where they are the microphone and a meeting's sound. */
  async function beginStream(source, roles = null) {
    rec.state = 'starting'; changed();
    // The recording's clock, and with it the picture's, starts once the sound comes at its pace:
    // a graph that has just started can stand still for a couple of seconds although it says it
    // is running, and a recording begun then would be short of them, and its picture ahead.
    await soundAtPace(PACE_WAIT_MS);
    if (!rec.cap || rec.state !== 'starting') { // the microphone, or the sharing, went meanwhile
      await closeAll();
      if (rec.state === 'starting') { rec.state = 'idle'; changed(); }
      return;
    }
    Object.assign(rec, { chunks: [], captured: 0, acked: 0, durable: 0, lines: [], tail: '', tailStart: null, lagMs: null, live: null, notSpeech: null, notes: [], net: null, roles: null, picture: null, heard: false });
    try {
      // (Into a team's library it is the team's: who can see it is the team, and isn't asked.)
      const team = streamTeam(info(), rec.team, teamsKnown());
      const sharing = team ? null : streamSharing(info(), rec.sharing);
      const res = await fetch('/ui/api/streams', {
        method: 'POST', headers: { 'X-AudioCool': '1', 'Content-Type': 'application/json' },
        body: JSON.stringify({ format: 'pcm_s16le', sampleRate: rec.format.sampleRate, channels: rec.format.channels, source: source.slice(0, 200), title: rec.title,
          ...(roles ? { channelRoles: roles } : {}), ...(sharing ? { sharing } : {}), ...(team ? { team: team.id } : {}) }),
      });
      const data = await res.json().catch(() => null);
      if (!res.ok || !data) throw new Error((data && data.error) || `${res.status} ${res.statusText}`);
      rec.stream = { id: data.id, url: `/ui/api/streams/${encodeURIComponent(data.id)}`, sessionId: data.sessionId, recordingId: data.recordingId };
      rec.sharedAs = sharing ? rec.sharing : '';
      rec.teamAs = team ? { ...team, space: data.space || '' } : null;
      rec.live = data.live || null;
      rec.roles = roles;
      rec.picture = (rec.screen && data.picture) || null;
    } catch (e) {
      await closeAll();
      rec.state = 'idle'; rec.problem = { title: 'The recording couldn\'t be started', text: e.message }; changed();
      return;
    }
    startShots();
    await begin(); // (the recording is what comes from now on: not what the capture held)
    rec.delivery = newDelivery(performance.now());
    if (rec.cap && rec.cap.how === 'track' && rec.muted.length) pauseDelivery(); // (until it is no longer muted)
    rec.capturing = true;
    rec.silentSince = null;
    rec.lastAudioAt = performance.now();
    rec.state = 'recording';
    keepAlive();
    changed();
    // The sharing may have been ended while all this was being set up.
    if (rec.screen && rec.screen.video.readyState === 'ended') screenLost();
  }

  /** A meeting on screen: the browser asks what to share, then the microphone is opened beside
   * it. What was shared may have come without sound; the person then says what to do. */
  async function startMeeting(title) {
    const ask = askForScreen(); // (first of all: the click that asked is still being handled)
    ask.catch(() => {}); // (what went wrong is said where it is waited for, below)
    if (rec.sources !== 'mic') warmAudio(); // (the meeting's sound goes through a graph: started while the person chooses)
    rec.title = title || defaultTitle();
    rec.state = 'choosing'; rec.problem = null; changed();
    await closeAll(); // a microphone that was being tested is opened again, as a meeting's
    await shared(ask);
  }

  async function shared(ask) {
    let media;
    try { media = await ask; } catch (e) {
      rec.state = 'idle'; rec.problem = screenProblem(e); changed();
      return;
    }
    rec.screen = screenOf(media);
    if (!rec.screen.video || rec.screen.video.readyState === 'ended') { closeScreen(); rec.state = 'idle'; changed(); return; }
    if (!rec.screen.sound && rec.sources !== 'mic') { rec.state = 'asking'; changed(); return; }
    await meet(rec.screen.sound);
  }

  /** What was shared has no sound, and the person chose again. */
  async function chooseAgain() {
    if (rec.state !== 'asking') return;
    const ask = askForScreen();
    ask.catch(() => {});
    closeScreen();
    rec.state = 'choosing'; changed();
    await shared(ask);
  }

  /** Records what is shared. With its sound, the recording has the microphone on one channel
   * and the meeting on the other, or the meeting's sound alone, as was chosen; without it, or
   * where only the microphone was chosen, it is the microphone as it is, and the picture. */
  async function meet(withSound) {
    if (!rec.screen || (rec.state !== 'choosing' && rec.state !== 'asking')) return;
    const screen = rec.screen;
    const sources = withSound ? rec.sources : 'mic';
    const alone = sources === 'meeting';
    rec.alone = alone;
    rec.state = 'opening'; changed();
    try {
      await (alone ? openMeetingSound(screen.media) : openMic(sources === 'both' ? screen.media : null));
    } catch (e) {
      await closeAll();
      rec.alone = false;
      rec.state = 'idle'; rec.problem = alone ? { title: 'The meeting\'s sound can\'t be recorded', text: (e && e.message) || String(e) } : micProblem(e); changed();
      return;
    }
    if (rec.screen !== screen || screen.video.readyState === 'ended') { // the sharing was ended meanwhile
      await closeAll();
      rec.state = 'idle'; changed();
      return;
    }
    await beginStream(meetingSource(screen, sources, rec.label), sources === 'both' ? ['recorder', 'meeting'] : null);
  }

  async function cancelAsk() {
    if (rec.state !== 'asking') return;
    await closeAll();
    rec.state = 'idle'; changed();
  }

  async function pause() {
    if (rec.state !== 'recording') return;
    rec.state = 'paused'; changed();
    await flush();
    rec.capturing = false;
    pauseDelivery();
    rec.levels = [0, 0];
    await drained();
    // The phrase that was being said is settled now, not when the next silence comes.
    if (rec.stream && rec.state === 'paused') { try { heard(await call(`/finalize?lines=${rec.lines.length}`)); } catch (e) { /* the text catches up later */ } }
  }

  async function resume() {
    if (rec.state !== 'paused' || !rec.cap) return;
    // (The capture ran on during the pause: what it held from then is let go.)
    await begin();
    rec.capturing = true;
    rec.silentSince = null;
    rec.lastAudioAt = performance.now();
    resumeDelivery();
    rec.state = 'recording'; changed();
  }

  /** Stops and saves: the rest of the audio is sent, the stream ended, and the session opened. */
  async function stop(lastNote) {
    if (rec.state !== 'recording' && rec.state !== 'paused') return;
    const stream = rec.stream;
    rec.state = 'stopping'; changed();
    // The screen as the recording ends, first: the sound goes on arriving while it is drawn, and
    // the flush then hands over all of it.
    if (rec.screen && rec.picture) await takeShot(positionMs(), true);
    await flush();
    rec.capturing = false;
    pauseDelivery();
    await closeAll();
    await drained();
    if (rec.stream === stream) await shotsSent(LAST_FRAMES_MS);
    dropShots();
    if (rec.stream !== stream) return; // it failed meanwhile, and said so
    if (lastNote && lastNote.text) await addNote(lastNote.text, lastNote.at, true);
    // What is known of how much of the sound arrived goes with the recording, whatever it is.
    for (let i = 0; i < 3 && !(await reportDelivery(true)); i++) await sleep(1000);
    let done = null;
    for (;;) {
      try { done = await call('/end'); break; } catch (e) {
        if (/no such stream/.test(e.message)) break;
        setNet('The server isn\'t answering. Still trying to finish the recording.');
        await sleep(1000);
      }
    }
    const sharedAs = rec.sharedAs, into = rec.teamAs;
    // (The next recording starts at only me again, into the person's own Library, as every recording does.)
    Object.assign(rec, { state: 'idle', stream: null, chunks: [], net: null, format: null, roles: null, picture: null, alone: false, sharing: '', sharedAs: '', team: '', teamAs: null });
    clearInterval(rec.keepAlive);
    changed();
    if (done && done.discarded) {
      toast('Nothing was recorded.');
    } else {
      // (If the server had already closed the stream, its session is there all the same.) Signed
      // in, its page asks once more who can see it; one recorded into a team's library is the
      // team's, and opens there.
      const sessionId = (done && done.sessionId) || stream.sessionId;
      toast(done && done.jobs && done.jobs.length ? 'Recording saved. It is being transcribed.' : 'Recording saved.');
      if (info() && info().signedIn && !into) recorded(sessionId, sharedAs);
      location.hash = recordedHash(sessionId, into);
    }
  }

  /** Recording can't go on: says why, and leaves what the server has to the server. */
  function fail(problem) {
    const stream = rec.stream;
    clearInterval(rec.keepAlive);
    const into = rec.teamAs;
    Object.assign(rec, { state: 'idle', stream: null, chunks: [], net: null, capturing: false, roles: null, picture: null, alone: false, sharing: '', sharedAs: '', team: '', teamAs: null });
    rec.problem = { ...problem, session: stream ? stream.sessionId : null, at: stream ? recordedHash(stream.sessionId, into) : null };
    dropShots();
    closeAll();
    changed();
  }

  /** The microphone's track ended (unplugged, or taken away), or with `why`, the page could no
   * longer read it: a recording is saved as far as it got. */
  function micLost(why = null) {
    if (rec.state === 'recording' || rec.state === 'paused') {
      toast(why ? `The microphone's sound could no longer be read (${why}). Saving what was recorded.` : 'The microphone was unplugged or taken away. Saving what was recorded.', 'err');
      stop();
    } else if (rec.state === 'ready') {
      closeMic().then(() => { rec.state = 'idle'; changed(); });
    }
  }

  /** The sharing was ended from the browser's own bar, or what was shared was closed. */
  function screenLost() {
    if (rec.state === 'recording' || rec.state === 'paused') {
      toast('The sharing was ended. Saving what was recorded.');
      stop();
    } else if (rec.state === 'asking') {
      closeAll().then(() => { rec.state = 'idle'; changed(); });
    }
    // (While the recording is being set up, setting up notices by itself, and gives up.)
  }

  function pickMode(mode) {
    if (rec.state !== 'idle' && rec.state !== 'ready') return;
    rec.mode = mode === 'meeting' ? 'meeting' : 'mic';
    try { localStorage.setItem('ac-record', rec.mode); } catch (e) { /* private mode */ }
    // A meeting's sound goes through an audio graph: one is started now, ahead of the recording.
    if (meetingMode() && rec.sources !== 'mic') warmAudio(); else closeWarm();
    changed();
  }

  function pickSources(sources) {
    if (rec.state !== 'idle' && rec.state !== 'ready') return;
    rec.sources = ['meeting', 'mic'].includes(sources) ? sources : 'both';
    try { localStorage.setItem('ac-sources', rec.sources); } catch (e) { /* private mode */ }
    if (meetingMode() && rec.sources !== 'mic') warmAudio(); else closeWarm();
    changed();
  }

  function setHeadphones(on) {
    rec.headphones = !!on;
    try { localStorage.setItem('ac-headphones', rec.headphones ? '1' : '0'); } catch (e) { /* private mode */ }
    changed();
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
  setInterval(() => {
    if (active()) navBadge();
    // (Sound that stops coming shows by the clock, not only when a piece comes.)
    if (rec.delivery && ((rec.capturing && rec.state === 'recording') || rec.state === 'ready')) measure(null);
  }, 1000);

  window.addEventListener('beforeunload', (e) => {
    if (rec.state === 'recording' || rec.state === 'paused') { e.preventDefault(); e.returnValue = ''; }
  });
  window.addEventListener('pagehide', () => {
    // The tab is going: end the stream so the recording is saved now, not when the server gives up on it.
    if (rec.stream) {
      pauseDelivery();
      reportDelivery(true); // (sent as it goes, beside the end: the one that arrives second may find the stream ended)
      fetch(`${rec.stream.url}/end`, { method: 'POST', headers: { 'X-AudioCool': '1' }, keepalive: true }).catch(() => {});
    }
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
      <p class="muted small">The library, search and the other pages work as they are; only recording needs this. docs/desktop/hosting.md, "Serve it over HTTPS", has more.</p></div></section>`;
  }

  /** The teams the person is on, as the Library last had them (window.AudioCool.teams). */
  const teamsKnown = () => (window.AudioCool.teams() || { teams: [] }).teams;
  /** The team a new stream goes into (``team``, a team's id as chosen; ``teams``, the person's as
   * last known), on a server people sign in to: {id, name}; null for their own Library, and for
   * an id that isn't one of their teams (then nothing is sent, and it goes into their own). */
  function streamTeam(about, team, teams) {
    if (!about || !about.signedIn || !team) return null;
    const t = (Array.isArray(teams) ? teams : []).find((x) => x && x.id === team);
    return t ? { id: t.id, name: teamName(t) } : null;
  }
  /** Where a session just recorded opens: one recorded into a team's library at its address
   * there (``into``: {space}, from the stream's answer), any other as the person's own. */
  function recordedHash(sessionId, into) {
    return into && into.space ? sessionHash(sessionId, { space: into.space }) : `#/session/${encodeURIComponent(sessionId)}`;
  }
  /** What the choice of where it goes means, beside the field (``team``: streamTeam's). */
  function whereHint(team) {
    return team ? `The team's from the start: it never sits in your own Library. Everybody on ${team.name} can open it once the recording ends and change what is in it; its owners can also move it, share it and delete it.`
      : 'Your own Library. Who can see it is yours to say, here and again when it ends.';
  }

  /** What goes with a new stream for who can see it (``sharing``, as its session's sharing
   * route takes it), on a server people sign in to and where one of the person's groups was
   * chosen (``choice``, a value of shareChoices); null otherwise, and then nothing is sent. */
  function streamSharing(about, choice) {
    if (!about || !about.signedIn || !choice) return null;
    const shares = choiceShares(choice, myGroups(about));
    return shares.length ? { shares } : null;
  }
  /** Who can see a recording, in a few words, for the line said while it records. */
  function whoWords(about, choice) {
    const hit = choice && shareChoices(myGroups(about)).find(([v]) => v === choice);
    return hit ? hit[1] : 'only you can see it';
  }
  /** What the choice of who can see it means, beside the field. (A meeting is shared with nobody
   * while it is being recorded: from when the recording ends. An editor changes its title, the
   * words of its lines and the names of its voices; who said a line is its owner's to say.) */
  function whoHint(about, choice) {
    const hit = choice && shareChoices(myGroups(about)).find(([v]) => v === choice);
    if (!hit) return 'Only you. You can share it from its page later, and you are asked again when it ends.';
    const { name, role, path } = hit[2];
    // (The users group is everybody with a login on the server: its path is said, in small print.)
    const all = myGroups(about).some((g) => g.users === true && g.path === path);
    const who = all ? `Everybody with a login here (the group ${path})` : `Everybody in ${groupCalled(path, myGroups(about), name)}`;
    return role === 'editor' ? `${who} can open it once the recording ends, and change its title, the words of its lines and the names of its voices. Only you say who said a line, or delete it.`
      : `${who} can open it, play it and export it once the recording ends. Only you change or delete it.`;
  }

  routes.record = async (el, r) => {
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
        <div class="sub" id="rec-sub"></div></div></div>
      <div id="rec-problem"></div>
      <div id="rec-ask"></div>
      ${barrier ? barrierCard(barrier) : html`<section class="card recorder" id="recorder">
        <div class="rec-top">
          <div class="rec-main"><button class="rec-btn" id="rec-main" type="button"></button><span class="rec-word" aria-hidden="true">Record</span></div>
          <div class="rec-now">
            <div class="rec-clock" id="rec-clock">00:00</div>
            <div class="rec-status" id="rec-status"></div>
          </div>
          <div class="rec-side">
            <div class="rec-levels">
              <video class="rec-view" id="rec-view" muted playsinline autoplay hidden title="What is being shared"></video>
              <div class="rec-meters" id="rec-meters" aria-label="Sound level"></div>
            </div>
            <div class="rec-actions" id="rec-actions"></div>
          </div>
        </div>
        <div class="rec-setup">
          <div class="rec-what" id="rec-what"></div>
          <label class="field">Title<input class="input" id="rec-title" maxlength="200" placeholder="${defaultTitle()}" autocomplete="off"></label>
          <label class="field">Microphone<select class="select" id="rec-mic"></select></label>
          ${INFO.signedIn ? html`<label class="field rec-where" id="rec-where-field" hidden>Where it goes<select class="select" id="rec-where" aria-describedby="rec-where-hint"></select>
            <span class="hint" id="rec-where-hint"></span></label>` : ''}
          ${INFO.signedIn ? html`<label class="field rec-who">Who can see it<select class="select" id="rec-who">${shareChoices(myGroups(INFO)).map(([v, words]) => html`<option value="${v}">${words}</option>`)}</select>
            <span class="hint" id="rec-who-hint"></span></label>` : ''}
          <div class="rec-how" id="rec-how"></div>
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
    const titleBox = $('#rec-title', el), micBox = $('#rec-mic', el), whoBox = $('#rec-who', el), whereBox = $('#rec-where', el);
    const noteBox = $('#rec-note', el), noteAt = $('#rec-note-at', el), notesBox = $('#rec-notes', el), textBox = $('#rec-text', el);
    /** What the answer to "Who can see it" means, beside the field. */
    function whoSaid() { const hint = $('#rec-who-hint', el); if (hint && whoBox) hint.textContent = whoHint(INFO, whoBox.value); }
    /** What the answer to "Where it goes" means; and "Who can see it", which is asked only for the
     * person's own Library (a team's meeting is the team's). */
    function whereSaid() {
      if (!whereBox) return;
      const team = streamTeam(INFO, whereBox.value, teamsKnown());
      $('#rec-where-hint', el).textContent = whereHint(team);
      if (whoBox) whoBox.closest('label').hidden = !!team;
    }

    // -- the recorder card -------------------------------------------------------------
    function renderState() {
      const problem = $('#rec-problem', el);
      problem.innerHTML = rec.problem ? out(html`<div class="card job-banner err"><span style="color:var(--err)">${icon('alert')}</span>
        <div class="grow"><strong>${rec.problem.title}</strong><div class="small">${rec.problem.text}
          ${rec.problem.session ? html` <a href="${rec.problem.at || `#/session/${encodeURIComponent(rec.problem.session)}`}">Open the session</a>` : ''}</div></div>
        <button class="btn sm ghost" id="rec-dismiss" aria-label="Dismiss">${icon('x')}</button></div>`) : '';
      const dismiss = $('#rec-dismiss', problem);
      if (dismiss) dismiss.addEventListener('click', () => { rec.problem = null; changed(); });
      const on = active();
      page.dataset.rec = on ? 'on' : 'off';
      if (wasOn && !on) loadRecent(); // the list comes back into view: with what was just recorded, if it stayed here
      wasOn = on;
      $('#rec-compose', el).classList.toggle('off', !rec.stream);
      noteBox.disabled = $('#rec-mark', el).disabled = $('#rec-add', el).disabled = !rec.stream;
      const meeting = meetingMode();
      $('#rec-sub', el).innerHTML = out(html`${meeting ? 'A meeting on this computer\'s screen, and your microphone beside it,' : 'From this computer\'s microphone'}
        straight into the library${INFO.name ? html` on <strong>${INFO.name}</strong>` : ''}, with the words as they are said.`);
      if (barrier) return;
      const busy = rec.state === 'opening' || rec.state === 'starting' || rec.state === 'stopping' || rec.state === 'choosing' || rec.state === 'asking';
      mainBtn.className = `rec-btn ${on ? 'on' : ''} ${rec.state === 'recording' ? 'live' : ''}`;
      mainBtn.disabled = busy;
      // The one button: round, with "Record" under it; a recording made, it says what it does then.
      mainBtn.innerHTML = on ? `${ICON.stop}<span>Stop and save</span>` : meeting ? ICON.screen : ICON.mic;
      mainBtn.title = on ? 'Stop and save' : meeting ? 'Choose what to share, and start recording' : 'Start recording';
      mainBtn.setAttribute('aria-label', mainBtn.title);
      renderAsk();
      renderWhat();
      const badge = {
        idle: html`<span class="muted">Not recording</span>`,
        choosing: html`<span class="badge"><span class="dot"></span>Choose what to share in the browser's dialog…</span>`,
        asking: html`<span class="badge warn">${icon('alert')}What was shared has no sound</span>`,
        opening: html`<span class="badge"><span class="dot"></span>Opening the microphone…</span>`,
        ready: html`<span class="badge ok">${icon('check')}Microphone open</span><span class="muted">not recording yet</span>`,
        starting: html`<span class="badge"><span class="dot"></span>Starting…</span>`,
        recording: html`<span class="badge rec run"><span class="dot"></span>Recording</span>`,
        paused: html`<span class="badge warn">Paused</span><span class="muted">nothing is being recorded</span>`,
        stopping: html`<span class="badge accent run"><span class="dot"></span>Saving…</span>`,
      }[rec.state];
      status.innerHTML = out(html`${badge}${rec.net ? html`<span class="rec-net">${icon('alert')}${rec.net}</span>` : ''}<span class="rec-loss-box" id="rec-loss">${active() ? deliveryWords() : ''}</span><span class="rec-loss-box" id="rec-sound"></span>`);
      renderSound();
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
      if (whoBox) whoBox.disabled = on || busy;
      if (whereBox) whereBox.disabled = on || busy;
      // (Ended, the next recording goes into the person's own Library, until they choose otherwise.)
      if (whereBox && !on && !busy && whereBox.value !== rec.team && [...whereBox.options].some((o) => o.value === rec.team)) { whereBox.value = rec.team; whereSaid(); }
      // (A recording ended or stopped, the field is back at only me, as the next one starts.)
      if (whoBox && !on && !busy && whoBox.value !== rec.sharing) { whoBox.value = rec.sharing; whoSaid(); }
      // What was set up, in words: the fields can't be changed while it records, and aren't shown.
      const into = rec.stream ? rec.teamAs : streamTeam(INFO, rec.team, teamsKnown());
      $('#rec-summary', el).innerHTML = on ? out(html`<strong>${rec.title}</strong>${into ? html` · <span id="rec-who-now">into ${into.name}'s library</span>`
        : whoBox ? html` · <span id="rec-who-now">${whoWords(INFO, rec.stream ? rec.sharedAs : rec.sharing)}</span>` : ''}`) : '';
      renderGranted();
      renderMeters();
      // A small view of what is shared, beside the levels.
      const view = $('#rec-view', el), shown = on && rec.screen ? rec.screen.media : null;
      if (view.srcObject !== shown) view.srcObject = shown;
      view.hidden = !shown;
    }

    /** What to record, the microphone or a meeting on screen, and for a meeting what to choose
     * in the browser's dialog, said before it opens. */
    function renderWhat() {
      const fixed = rec.state !== 'idle' && rec.state !== 'ready';
      const meeting = meetingMode();
      // (Neither is there while a recording runs: what was set up is then one line of words.)
      $('#rec-what', el).innerHTML = canShare() && !active() ? out(html`<div class="rec-modes" role="group" aria-label="What to record">
        <button class="rec-mode" type="button" data-mode="mic" aria-pressed="${meeting ? 'false' : 'true'}" ${fixed ? 'disabled' : ''}>${svg('mic')}The microphone</button>
        <button class="rec-mode" type="button" data-mode="meeting" aria-pressed="${meeting ? 'true' : 'false'}" ${fixed ? 'disabled' : ''}>${svg('screen')}A meeting on screen</button></div>`) : '';
      $('#rec-what', el).querySelectorAll('[data-mode]').forEach((b) => b.addEventListener('click', () => pickMode(b.dataset.mode)));
      const mic = rec.sources !== 'meeting', sound = rec.sources !== 'mic';
      // Two switches, one for each source; the one left on can't be switched off: something is recorded.
      const last = 'title="Something has to be recorded: switch the other on first"';
      $('#rec-how', el).innerHTML = meeting && !active() ? out(html`<div class="rec-sources" role="group" aria-label="What to record beside the picture">
          <label class="toggle rec-source" ${mic && !sound ? raw(last) : ''}><input type="checkbox" id="rec-src-mic" ${mic ? 'checked' : ''} ${fixed || (mic && !sound) ? 'disabled' : ''}>Your microphone</label>
          <label class="toggle rec-source" ${sound && !mic ? raw(last) : ''}><input type="checkbox" id="rec-src-meeting" ${sound ? 'checked' : ''} ${fixed || (sound && !mic) ? 'disabled' : ''}>The meeting's sound</label></div>
        <div class="rec-choose">${sound ? html`<strong>The browser will ask what to share.</strong> For the others' sound to come with it, choose one of these:
          <ul><li><strong>A browser tab</strong> (a meeting in Google Meet, or Teams in the browser), with <em>Also share tab audio</em> left switched on. Only that tab's sound is recorded.</li>
            <li>On Windows, <strong>the entire screen</strong> with <em>Also share system audio</em> switched on (the Teams app, or any other program); in Chrome and Edge a single window can bring the same sound.</li></ul>
          <span class="rec-kept">A window or the screen brings everything the computer plays, not one program's sound: music, videos and notification sounds are recorded too. Pause whatever shouldn't be in it.</span> ` : html`<strong>The browser will ask what to share,</strong> for the picture: a tab, a window or the screen. `}${!mic ? html`<span class="rec-alone">Your microphone isn't opened: the recording is the meeting's sound alone. Your own voice isn't in it, as a meeting app doesn't send you your own voice, and nothing of the room is.</span>`
            : !sound ? html`<span class="rec-mic-only">The meeting's sound isn't recorded: the recording is your microphone as it is, with the room, and the others as far as the loudspeakers reach it.</span>`
            : html`Your own voice is recorded from the microphone, beside the meeting's and apart from it,
          and the transcript calls it ${INFO.yourName ? html`<strong class="rec-you">${INFO.yourName}</strong>.` : html`<strong class="rec-you">${INFO.recorderLabel || 'You'}</strong> until your name is set in <a href="#/settings">Settings</a>.`}`}</div>
        ${!mic || !sound ? '' : html`<label class="toggle rec-phones"><input type="checkbox" id="rec-phones" ${rec.headphones ? 'checked' : ''} ${fixed ? 'disabled' : ''}>I'm wearing headphones</label>
        <div class="muted small">${rec.headphones ? 'The microphone is recorded as it is. On loudspeakers the meeting would be in it too.'
          : 'On loudspeakers the meeting\'s sound reaches your microphone too. The browser\'s echo cancellation takes out what it can (of a meeting in another program, often nothing); what it leaves is put in step with the meeting and kept out of what the models hear. With headphones, tick this and the microphone is recorded as it is.'}</div>`}`) : '';
      const micBoxOn = $('#rec-src-mic', el), soundBoxOn = $('#rec-src-meeting', el);
      const chosen = () => pickSources(micBoxOn.checked && soundBoxOn.checked ? 'both' : soundBoxOn.checked ? 'meeting' : 'mic');
      if (micBoxOn) { micBoxOn.addEventListener('change', chosen); soundBoxOn.addEventListener('change', chosen); }
      const phones = $('#rec-phones', el);
      if (phones) phones.addEventListener('change', () => setHeadphones(phones.checked));
    }

    /** What was shared came without sound: says so, and offers what can be done about it. */
    function renderAsk() {
      const box = $('#rec-ask', el);
      if (rec.state !== 'asking' || !rec.screen) { if (box.innerHTML) box.innerHTML = ''; return; }
      const why = {
        browser: 'The tab came without its sound: in the browser\'s dialog, "Also share tab audio" was switched off.',
        window: 'The window came without sound. No browser gives one window\'s sound by itself; on Windows, Chrome and Edge can give a window with all the computer\'s sound, which has everything else it plays in it too.',
        monitor: 'The screen came without the system\'s sound. On Windows the browser\'s dialog has "Also share system audio"; elsewhere a browser may have no system sound to give.',
      }[rec.screen.surface] || 'What was shared came as a picture only.';
      box.innerHTML = out(html`<section class="card rec-ask"><video class="rec-ask-view" id="rec-ask-view" muted playsinline autoplay></video><div>
        <h2>You shared ${surfaceWords(rec.screen)}, and it has no sound</h2>
        <p>${why} Recorded like this, the others in the meeting are heard only as far as your microphone hears them.</p>
        <p>For their sound, choose <strong>a browser tab</strong> with "Also share tab audio" on, or on Windows <strong>the entire screen</strong> with "Also share system audio" on.</p>
        <div class="row wrap"><button class="btn primary" type="button" id="ask-again">${svg('screen')}Choose again</button>
          <button class="btn" type="button" id="ask-mic">${svg('mic')}Record the microphone alone, with this picture</button>
          <button class="btn ghost" type="button" id="ask-cancel">Cancel</button></div></div></section>`);
      $('#rec-ask-view', box).srcObject = rec.screen.media;
      $('#ask-again', box).addEventListener('click', chooseAgain);
      $('#ask-mic', box).addEventListener('click', () => meet(false));
      $('#ask-cancel', box).addEventListener('click', cancelAsk);
    }

    function renderMeters() {
      const channels = rec.format ? rec.format.channels : 2;
      // A meeting's channels are who they are; a microphone's are left and right.
      const names = rec.cap && rec.roles ? rec.roles.map((role) => (role === 'recorder' ? 'You' : 'Meeting'))
        : rec.cap ? (rec.alone ? ['Meeting'] : channels === 2 ? ['L', 'R'] : [''])
          : meetingMode() ? ({ meeting: ['Meeting'], mic: ['L', 'R'] }[rec.sources] || ['You', 'Meeting']) : channels === 2 ? ['L', 'R'] : [''];
      if (meters.dataset.channels !== names.join()) {
        meters.dataset.channels = names.join();
        meters.classList.toggle('named', names[0].length > 1);
        meters.innerHTML = out(names.map((name) => html`<div class="meter-row">${name ? html`<span class="meter-name">${name}</span>` : ''}
          <div class="meter"><div class="meter-fill"></div><div class="meter-hold"></div></div></div>`));
      }
      meters.classList.toggle('off', !rec.cap || rec.state === 'paused');
    }

    /** A meeting: what the browser gave of the screen and of the microphone, and what the two channels are. */
    function grantedMeeting() {
      const g = rec.granted, screen = rec.screen;
      const size = screen.width && screen.height ? ` (${number(screen.width)} × ${number(screen.height)})` : '';
      const echo = g.echoCancellation === true || (typeof g.echoCancellation === 'string' && g.echoCancellation !== 'none');
      const mic = rec.roles
        ? (rec.headphones ? (echo ? html`<span class="rec-kept"> The browser kept echo cancellation on the microphone, though it was asked not to.</span>` : ' The microphone is recorded as it is.')
          : echo ? ' The microphone has the browser\'s echo cancellation, so that the meeting isn\'t recorded twice on loudspeakers.'
            : html`<span class="rec-kept"> The browser gave the microphone without echo cancellation: on loudspeakers the meeting's sound is in it too.</span>`)
        : '';
      // (Its sound is recorded where the channels are the microphone and the meeting, or the meeting alone.)
      const recorded = screen.sound && (rec.roles || rec.alone);
      return html`<span class="rec-got"><strong>The browser gave:</strong> ${surfaceWords(screen)}${!screen.sound ? html` <span class="rec-kept">without sound</span>` : recorded ? ` ${shareSound(screen)}` : ''}${size}${screen.sound && !recorded ? ', its sound not recorded' : ''}${rec.alone ? '' : `, and the microphone ${rec.label}`}, at ${number(rec.format.sampleRate)} Hz.</span>
        ${rec.roles ? ' You are on the first channel, the meeting on the second.' : rec.alone ? ' The recording is the meeting\'s sound alone: your microphone isn\'t recorded.' : ' The recording is the microphone alone.'}${recorded && allSoundWarning(screen) ? html`<span class="rec-kept"> ${allSoundWarning(screen)}</span>` : ''}${mic}
        ${rec.picture ? '' : html`<span class="muted"> This server keeps no picture of a recording (Settings).</span>`}${notificationsOff()}`;
    }

    /** Said where this page may show no notifications (notificationsNote), with a button that
     * asks for them where they can still be allowed. */
    function notificationsOff() {
      const note = notificationsNote(rec.state, notSpeechAlerts.notifications());
      return note ? html`<span class="muted"> ${note.words}</span>${note.ask ? html` <button class="btn sm ghost" type="button" id="rec-notify">Allow notifications</button>` : ''}` : '';
    }

    function renderGranted() {
      drawGranted();
      const allow = $('#rec-notify', granted);
      if (allow) allow.addEventListener('click', () => notSpeechAlerts.ask()); // (a click of its own; the answer draws the page again)
    }

    function drawGranted() {
      if (rec.screen && rec.format && rec.granted && active()) {
        granted.innerHTML = out(grantedMeeting());
        return;
      }
      if (!rec.format || !rec.granted) {
        granted.innerHTML = meetingMode() ? '' : out(html`<span class="muted">Asks the browser for the microphone as it is: two channels, with echo cancellation, noise suppression and automatic gain switched off. What it gives is shown here.</span>`);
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
        ${on.length ? html`<span class="rec-kept"> It kept ${on.join(' and ')} switched on, which changes the sound.</span>` : html`<span class="muted"> Echo cancellation, noise suppression and automatic gain are off${unknown.length ? ` (it doesn't say about ${unknown.join(' or ')})` : ''}.</span>`}
        ${rec.cap ? html`<span class="muted"> ${rec.cap.how === 'track' ? 'It is read straight from the microphone.' : 'It is read through the browser\'s audio graph.'}</span>` : ''}
        ${notificationsOff()}<span class="rec-check-box" id="rec-check">${rec.state === 'ready' ? deliveryWords() : ''}</span>`);
    }

    /** The server's notice, while it holds, that most of the sound for the last minute or so
     * hasn't been speech (only where live text hears the recording: without it nothing is said). */
    function renderSound() {
      const box = $('#rec-sound', el);
      if (!box) return;
      const words = noticeWords();
      if (box.dataset.words === words) return; // (drawn again only when it changes)
      box.dataset.words = words;
      box.innerHTML = words ? out(html`<span class="rec-net rec-loss rec-not-speech">${icon('alert')}<span>${words}</span></span>`) : '';
    }

    /** Brings what is said of how much of the sound arrives up to date (each second or so). */
    function renderDelivery() {
      const check = $('#rec-check', el), loss = $('#rec-loss', el);
      if (check) check.innerHTML = rec.state === 'ready' ? out(deliveryWords()) : '';
      if (loss) loss.innerHTML = active() ? out(deliveryWords()) : '';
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
      } else if (live.state !== 'ready' && live.waiting) {
        // A server set to wait for a GPU with room: the live text starts once one has it.
        label.innerHTML = out(html`<span class="badge" title="${live.waiting}"><span class="dot"></span>Live text waits for room on a GPU</span><span>the recording goes on</span>`);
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
    const begin = () => {
      const started = start(titleBox.value.trim()); // (first: a meeting's share is asked for in this click)
      notSpeechAlerts.ask(); // (in the same click, and not waited for)
      return started;
    };
    const finish = () => stop(takeDraft());
    if (!barrier) {
      mainBtn.addEventListener('click', () => (active() ? finish() : begin()));
      micBox.addEventListener('change', () => pickDevice(micBox.value));
    }
    // Who can see it: only the person as each recording starts, or what they chose since.
    if (whoBox) {
      if (![...whoBox.options].some((o) => o.value === rec.sharing)) rec.sharing = '';
      whoBox.value = rec.sharing;
      whoBox.addEventListener('change', () => { rec.sharing = whoBox.value; whoSaid(); });
      whoSaid();
    }
    // Where it goes: the person's own Library, or one of their teams' (offered once the teams are
    // known; #/?team=<id>, from a team's list, chooses that team as the page opens).
    if (whereBox) {
      const asked = r && r.params ? r.params.get('team') || '' : '';
      whereBox.addEventListener('change', () => { rec.team = whereBox.value; whereSaid(); });
      loadTeamLibraries().then((known) => {
        if (!whereBox.isConnected) return;
        const choices = whereChoices(known ? known.teams : []);
        whereBox.innerHTML = out(choices.map(([v, words]) => html`<option value="${v}">${words}</option>`));
        $('#rec-where-field', el).hidden = choices.length < 2;
        if (asked && !active() && choices.some(([v]) => v === asked)) rec.team = asked;
        if (!choices.some(([v]) => v === rec.team)) rec.team = '';
        whereBox.value = rec.team;
        whereSaid();
        changed();
      }).catch(() => { /* the person's own Library, then */ });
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
      else if (what === 'text') { renderText(); renderSound(); }
      else if (what === 'notes') renderNotes();
      else if (what === 'devices' && !barrier) renderDevices();
      else if (what === 'delivery' && !barrier) renderDelivery();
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
        // A microphone that was only being tested is let go, and so is a share that waits for
        // an answer; a recording goes on.
        if (rec.state === 'ready') closeMic().then(() => { rec.state = 'idle'; changed(); });
        if (rec.state === 'asking') cancelAsk();
      },
    };
  };
})();
