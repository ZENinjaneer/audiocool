/* The Record page's microphone, read straight from its track: a worker that is handed the
 * readable side of a MediaStreamTrackProcessor (Chrome and Edge), reads the track's audio as the
 * capture delivers it, and hands the page the same messages as the capture node in
 * pcm-worklet.js: the format, pieces of 16-bit PCM, the levels, 'flushed' and 'begun'.
 *
 * No audio graph is involved, so nothing here depends on how the browser drives one: every
 * buffer the microphone delivers comes here, and the worker reads them whether or not the page
 * is busy or in the background. Each comes with its moment of capture (AudioData.timestamp), so
 * the worker can tell when some went missing on the way (a stall long enough for the track's
 * queue to drop the oldest, or the device skipping): from then on the buffers come later than
 * the sound before them says they should. A buffer that is only late, while the ones after it are
 * on time again, lost nothing: so the buffers wait here a tenth of a second, and a gap counts
 * only where all of the buffers after it are late too. What is missing is put back as silence,
 * so that what follows keeps its time in the recording (the transcript's times hang on it), and
 * each piece says where it has done so.
 *
 * The moments can also move without anything being lost (a capture that changes its estimate of
 * its own delay, or is restarted under the same track). Two things tell that apart from a loss.
 * What a lost buffer leaves is a whole buffer, or several; and sound that was lost was still
 * captured at its moment, so the buffers after the gap reach the worker no sooner after their
 * moments than buffers did before it, whereas after moments that moved on with nothing lost they
 * seem to arrive sooner than is possible. Either way the moments are taken as they are from then on.
 *
 * Messages from the page: {type: 'start', readable}, 'flush', 'begin', {type: 'muted', on},
 * {type: 'stop'}.
 *   'flush'   hand on all that is held, then say 'flushed'
 *   'begin'   what is held, and the piece being gathered, are let go: the recording (or what
 *             follows a pause) starts from the next buffer on, or, while the track is muted,
 *             from now, with silence for the rest of the muted time (muted since it opened, up
 *             to its first buffer); then say 'begun'
 *   'muted'   the browser says the track is muted, or no longer: a gap while it was is silence
 *             the microphone didn't give, not sound that was lost
 * Messages to it, beside those of pcm-worklet.js:
 *   {type: 'audio', ..., holes: [[at, frames, filled, muted]]}  where in the piece the track's
 *       audio stopped (at: sample frames into the piece), for how long, whether that much silence
 *       was put in, and whether the track was muted then
 *   {type: 'ended'}                                       the track has ended
 *   {type: 'error', message}                              reading it failed
 */
'use strict';

importScripts('pcm-worklet.js');

/** Buffers later than the sound before them says, by more than this share of a buffer's length
 * (and at least this many µs), mean that sound was lost in between. Chosen by reasoning: a lost
 * buffer is a whole one, and the moments of capture jitter by less than half of one. */
const LATE_SHARE = 0.5, LATE_US = 3000;
/** How far from a whole number of buffers a gap may be and still be lost buffers: this share of
 * one, or this many µs if that is more (reasoned, as above). */
const WHOLE_SHARE = 0.3, WHOLE_US = 2000;
/** How many buffers wait to see whether those after a late one are late too (about a tenth of a
 * second of 10 ms buffers), and how many at the start of the track settle its schedule first
 * (a capture's first moments can be off), both chosen by reasoning. */
const AHEAD = 10, SETTLE = 50;
/** How many of the buffers handed on last say how soon after its moment a buffer can arrive
 * (about five seconds of them), and how many it takes to say it at all. */
const TRANSIT_KEEP = 500, TRANSIT_LEAST = 20;
/** The longest gap filled with silence (s). A longer one is no lost buffer but the computer
 * asleep, or the microphone stopped for a while: it is reported, and not filled. Where the track
 * was muted meanwhile, the silence is the microphone's, and is put in up to the longer figure. */
const FILL_MOST_S = 5, FILL_MUTED_S = 600;

let pieces = null; // once the first buffer has said what the microphone delivers
let rate = 0; // the stream's: the first buffer's
let reader = null;
let first = null; // the first buffer's moment of capture (µs)
let heard = 0; // the length of the sound received since then (µs)
let level = 0; // how late the buffers have come, all told, once what was lost is counted (µs)
let rebase = false; // the next buffer handed on sets the level, whatever it is
let last = null; // the last buffer taken: {late, arrived, length}
let seen = 0; // buffers taken
let handed = 0; // buffers handed on
const waiting = []; // buffers waiting to be handed on: {planes, frames, late, length, transit}
const transits = []; // how long after its moment each of the last buffers handed on arrived (µs)
let holes = []; // what goes with the piece being gathered
let mutedUntil = -1; // a gap is the track's muting up to this many buffers handed on (-1: none)
let begunMuted = null; // when the recording began, where the track was muted then and had given nothing yet (ms)
let resample = null; // where the microphone's rate changed after the start: {from, pos, last}

const post = (m, transfer) => postMessage(m, transfer || []);
const takeHoles = () => { const h = holes; holes = []; return { holes: h }; };
const now = () => (typeof performance !== 'undefined' ? performance.now() : Date.now());

onmessage = (e) => {
  const m = e.data;
  if (m === 'flush') {
    handOn(0, false);
    if (pieces) pieces.send();
    post({ type: 'flushed' });
  } else if (m === 'begin') {
    waiting.length = 0;
    holes = [];
    if (pieces) pieces.drop();
    begunMuted = null;
    if (mutedUntil === Infinity && last) {
      // Begun while the track is muted: the muted time from now on is the recording's, and its
      // silence goes in once the track comes again. What came before now isn't: the time since
      // the last buffer was due counts as already late.
      level = last.late + Math.max((now() - last.arrived) * 1000 - last.length, 0);
      rebase = false;
    } else {
      rebase = true; // (what went missing while nothing was being kept doesn't matter)
      // Muted since it opened, the track has no moments yet to set the silence by: the time
      // from now to its first buffer's is (take).
      if (mutedUntil === Infinity) begunMuted = now();
    }
    post({ type: 'begun' });
  } else if (m && m.type === 'muted') {
    mutedUntil = m.on ? Infinity : handed + waiting.length + 2 * AHEAD;
  } else if (m && m.type === 'start') {
    read(m.readable);
  } else if (m && m.type === 'stop') {
    if (reader) reader.cancel().catch(() => {});
  }
};

async function read(readable) {
  reader = readable.getReader();
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      try { take(value); } finally { value.close(); }
    }
  } catch (e) {
    post({ type: 'error', message: (e && e.message) || String(e) });
  }
  handOn(0, false);
  if (pieces) pieces.send();
  post({ type: 'ended' });
}

/** One buffer of the track, which arrived at `arrived` (ms, the worker's clock): its channels as
 * floats, in line behind those that wait. */
function take(data, arrived = now()) {
  const frames = data.numberOfFrames, from = data.sampleRate;
  if (!frames) return;
  const channels = Math.min(data.numberOfChannels, 2);
  if (!pieces) {
    rate = from;
    pieces = new PcmPieces(rate, channels, false, post);
    pieces.extra = takeHoles;
  }
  // How late it is: its moment against the sound received before it.
  const length = (frames / from) * 1e6;
  if (first === null) {
    first = data.timestamp;
    if (begunMuted !== null) silenceSince(begunMuted, arrived, length);
  }
  const late = data.timestamp - first - heard;
  heard += length;
  const transit = arrived * 1000 - data.timestamp;
  last = { late, arrived, length };
  const planes = [];
  for (let c = 0; c < channels; c++) {
    planes.push(new Float32Array(frames));
    copyPlane(data, c, planes[c]);
  }
  if (from === rate) {
    resample = null;
    waiting.push({ planes, frames, late, length, transit });
  } else {
    const [out, n] = resampled(planes, frames, from);
    waiting.push({ planes: out, frames: n, late, length, transit });
  }
  seen += 1;
  handOn(AHEAD, true);
}

/** Hands on the buffers that wait, all but the last `keep`. Before each, sound was lost where it
 * and every buffer after it are later than the buffers before were: by the least of those. With
 * `judge` false (the page wants what is held now, and nothing comes after it to compare it with),
 * they are handed on as they are. */
function handOn(keep, judge) {
  while (waiting.length > keep) {
    const b = waiting[0];
    let least = Infinity, soonest = Infinity;
    for (const w of waiting) { least = Math.min(least, w.late); soonest = Math.min(soonest, w.transit); }
    const lost = least - level;
    if (judge && !rebase && seen > SETTLE && lost > Math.max(b.length * LATE_SHARE, LATE_US)) gap(b, lost, soonest);
    // (Lateness that comes on slowly, a microphone's clock against the computer's, is no loss.)
    level = least;
    rebase = false;
    waiting.shift();
    transits.push(b.transit);
    if (transits.length > TRANSIT_KEEP) transits.shift();
    handed += 1;
    pieces.add(b.planes, b.frames);
  }
}

/** The buffers from `b` on came `lost` µs later than those before: sound lost in between (put
 * back as silence, and said), or moments that moved on with nothing lost (taken as they are). */
function gap(b, lost, soonest) {
  const silent = handed <= mutedUntil;
  if (!silent) {
    const whole = Math.round(lost / b.length);
    if (whole < 1 || Math.abs(lost - whole * b.length) > Math.max(b.length * WHOLE_SHARE, WHOLE_US)) return;
    if (transits.length >= TRANSIT_LEAST) {
      let before = Infinity;
      for (const t of transits) before = Math.min(before, t);
      if (soonest < before - lost / 2) { transits.length = 0; return; } // (sooner than can be: they moved)
    }
    lost = whole * b.length;
  }
  const missing = Math.round((lost / 1e6) * rate);
  const fill = missing <= (silent ? FILL_MUTED_S : FILL_MOST_S) * rate;
  holes.push([pieces.filled, missing, fill ? 1 : 0, silent ? 1 : 0]);
  if (fill) pieces.silence(missing);
}

/** The recording began at `since` (ms) while the track was muted, before it had given any sound:
 * the time from then to the moment of its first buffer, which arrived at `arrived` after taking
 * its own `length` (µs) to gather, is the microphone's silence, put in ahead of it. (Its moment
 * of capture can't be set against the worker's clock with nothing before it: the time the buffer
 * took to arrive, a few milliseconds, counts as silence too.) */
function silenceSince(since, arrived, length) {
  begunMuted = null;
  const muted = (arrived - since) * 1000 - length;
  if (muted <= Math.max(length * LATE_SHARE, LATE_US)) return;
  const missing = Math.round((muted / 1e6) * rate);
  const fill = missing <= FILL_MUTED_S * rate;
  holes.push([pieces.filled, missing, fill ? 1 : 0, 1]);
  if (fill) pieces.silence(missing);
}

/** Channel `c` of `data` as floats, whatever form the browser keeps it in. */
function copyPlane(data, c, plane) {
  try {
    data.copyTo(plane, { planeIndex: c, format: 'f32-planar' });
    return;
  } catch (e) { /* a browser that converts no form into another: read it as it is */ }
  const frames = data.numberOfFrames, n = data.numberOfChannels, form = data.format;
  if (form === 'f32-planar') { data.copyTo(plane, { planeIndex: c }); return; }
  if (form === 's16-planar') {
    const s = new Int16Array(frames);
    data.copyTo(s, { planeIndex: c });
    for (let i = 0; i < frames; i++) plane[i] = s[i] / 32768;
    return;
  }
  const all = form === 's16' ? new Int16Array(frames * n) : new Float32Array(frames * n);
  data.copyTo(all, { planeIndex: 0 });
  const scale = form === 's16' ? 1 / 32768 : 1;
  for (let i = 0; i < frames; i++) plane[i] = all[i * n + c] * scale;
}

/** Where the microphone's rate changed after the recording began (another device taken as
 * the default, say): its audio brought to the recording's rate by straight lines between the
 * samples, which is plenty for an exception, and keeps the recording going. */
function resampled(planes, frames, from) {
  if (!resample || resample.from !== from) resample = { from, pos: 0, last: planes.map((p) => p[0]) };
  const step = from / rate;
  const out = planes.map(() => new Float32Array(Math.ceil(frames / step) + 2));
  let p = resample.pos, n = 0;
  while (p < frames - 1) {
    const i = Math.floor(p), f = p - i;
    for (let c = 0; c < planes.length; c++) {
      const a = i < 0 ? resample.last[c] : planes[c][i];
      out[c][n] = a + (planes[c][i + 1] - a) * f;
    }
    n++;
    p += step;
  }
  resample.pos = p - frames;
  resample.last = planes.map((plane) => plane[frames - 1]);
  return [out, n];
}
