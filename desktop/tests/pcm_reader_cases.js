// Runs the Record page's track reader (static/pcm-reader.js, with static/pcm-worklet.js) in Node,
// outside a browser, on made-up buffers of audio, and prints what it hands the page in each case
// as one line of JSON: test_pcm_reader.py reads them. Things that are hard to make happen in a
// browser are made here: buffers lost, moments that move with nothing lost, a muted track, a pause.
//
//     node tests/pcm_reader_cases.js
//
// Each sample's value carries the number of the buffer it came from (value * 32767 = buffer
// number % 30000), so where a piece's sound came from can be read back.
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const STATIC = path.join(__dirname, '..', 'audiocool_desktop', 'static');
const RATE = 48000, FRAMES = 480, US = 10000; // buffers of 10 ms

/** A fresh worker: its global scope, what it posts, and its clock (`clock.ms`, which the cases
 * set where the worker reads the time itself; the buffers come with when they arrived). */
function load() {
  const posted = [];
  const clock = { ms: 0 };
  const ctx = {
    console, Math, Float32Array, Int16Array, Array, Infinity, Object, String, Promise, Date,
    performance: { now: () => clock.ms },
    postMessage: (m) => posted.push(m),
    importScripts: (name) => vm.runInContext(fs.readFileSync(path.join(STATIC, name), 'utf8'), ctx, { filename: name }),
  };
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(STATIC, 'pcm-reader.js'), 'utf8'), ctx, { filename: 'pcm-reader.js' });
  const never = { getReader: () => ({ read: () => new Promise(() => {}), cancel: async () => {} }) };
  ctx.onmessage({ data: { type: 'start', readable: never } });
  return { ctx, posted, clock };
}

/** A made-up AudioData: `frames` frames of `channels`, every sample `value`. */
function audio(frames, rate, channels, timestamp, value) {
  return {
    numberOfFrames: frames, sampleRate: rate, numberOfChannels: channels, timestamp, format: 'f32-planar',
    copyTo(dest) { dest.fill(value, 0, frames); },
    close() {},
  };
}

/** A random number generator that gives the same numbers each time. */
function random(seed) {
  let s = seed;
  return () => { s = (s * 16807) % 2147483647; return s / 2147483647; };
}

/** `n` buffers of 10 ms: [{ts, at, idx}], ts the moment of capture (µs), at when it arrived
 * (ms). Their moments jitter by up to `jitterUs` either way, they arrive 5 ms after their moment
 * plus up to `lateMs`, the moments step by `stepUs` from buffer `stepAt` on (with nothing lost:
 * they arrive as before), and those for which `drop` says so are left out. */
function steady(n, { jitterUs = 0, lateMs = 0, drop = () => false, stepAt = -1, stepUs = 0, seed = 1, arrive = null } = {}) {
  const rnd = random(seed);
  const out = [];
  for (let i = 0; i < n; i++) {
    const real = i * US;
    const ts = real + (jitterUs ? (rnd() * 2 - 1) * jitterUs : 0) + (stepAt >= 0 && i >= stepAt ? stepUs : 0);
    const at = arrive ? arrive(i, real) : real / 1000 + 5 + rnd() * lateMs;
    if (!drop(i)) out.push({ ts: Math.round(ts), at, idx: i });
  }
  return out;
}

/** Hands the buffers to a fresh worker; `events` are messages from the page, each after the
 * buffer of that place in the list. Returns what was posted. */
function run(buffers, events = []) {
  const { ctx, posted } = load();
  buffers.forEach((b, i) => {
    ctx.take(audio(b.frames || FRAMES, b.rate || RATE, b.channels || 2, b.ts, (b.idx % 30000) / 32767), b.at);
    for (const e of events) if (e.after === i) ctx.onmessage({ data: e.do });
  });
  ctx.onmessage({ data: 'flush' }); // (the stop: all that is held is handed on)
  return posted;
}

const pieces = (posted) => posted.filter((m) => m.type === 'audio');
function summary(name, posted, expect, more = {}) {
  const got = pieces(posted), holes = got.flatMap((m) => m.holes || []);
  return { name, frames: got.reduce((n, m) => n + m.frames, 0), expect, holes, ...more };
}

/** The buffer numbers a piece's sound came from. */
function sources(piece) {
  const pcm = new Int16Array(piece.pcm), from = new Set();
  for (let i = 0; i < pcm.length; i += 2) from.add(pcm[i]);
  return [...from].sort((a, b) => a - b);
}

const cases = [];
const all = 6000 * FRAMES;
cases.push(summary('steady', run(steady(6000)), all));
cases.push(summary('jitter 4.9 ms', run(steady(6000, { jitterUs: 4900, lateMs: 3 })), all));
cases.push(summary('one lost', run(steady(6000, { drop: (i) => i === 3000 })), all));
{
  const rnd = random(7), keep = new Set();
  for (let i = 0; i < 6000; i++) if (i < 3000 || i >= 5900 || rnd() > 0.25) keep.add(i);
  let runs = 0;
  for (let i = 3000; i < 5900; i++) if (!keep.has(i) && keep.has(i - 1)) runs++;
  cases.push(summary('a quarter lost', run(steady(6000, { drop: (i) => !keep.has(i) })), all, { runs }));
}
// The page was held up for half a second: the track's queue kept the buffers, but dropped five,
// and the rest came all at once when it could read again.
cases.push(summary('lost while held up', run(steady(6000, {
  drop: (i) => i >= 3020 && i < 3025,
  arrive: (i, real) => (i >= 3000 && i < 3050 ? 30500 + 5 + (i - 3000) * 0.05 : real / 1000 + 5),
})), all));
cases.push(summary('moments step 20 ms, nothing lost', run(steady(6000, { stepAt: 3000, stepUs: 20000 })), all));
cases.push(summary('moments step 13 ms, nothing lost', run(steady(6000, { stepAt: 3000, stepUs: 13000 })), all));
cases.push(summary('moments step 20 ms with jitter', run(steady(6000, { stepAt: 3000, stepUs: 20000, jitterUs: 2000, lateMs: 3, seed: 5 })), all));
// Nothing comes for 8 s while the browser says the track is muted, then it comes again.
cases.push(summary('muted 8 s', run(steady(6000, { drop: (i) => i >= 2000 && i < 2800 }), [
  { after: 1999, do: { type: 'muted', on: true } }, { after: 2000, do: { type: 'muted', on: false } },
]), all));
cases.push(summary('nothing for 8 s', run(steady(6000, { drop: (i) => i >= 2000 && i < 2800 })), all));
// A flush every second (each pause and each stop sends one), with jittering moments.
{
  const events = [];
  for (let i = 200; i < 20000; i += 100) events.push({ after: i, do: 'flush' });
  cases.push(summary('a flush a second, jitter 4 ms', run(steady(20000, { jitterUs: 4000, lateMs: 3, seed: 11 }), events), 20000 * FRAMES));
}
// A pause: the page flushes at buffer 999, lets go what comes until it resumes, and sends
// 'begin' at buffer 1499. The pieces after 'begun' hold only buffers from 1500 on.
{
  const posted = run(steady(2000), [{ after: 999, do: 'flush' }, { after: 1499, do: 'begin' }]);
  const begun = posted.findIndex((m) => m.type === 'begun');
  const after = begun < 0 ? [] : pieces(posted.slice(begun + 1));
  const earliest = after.length ? sources(after[0])[0] : null;
  cases.push({ name: 'pause', begun: begun >= 0, earliest, frames: after.reduce((n, m) => n + m.frames, 0) });
}
// A recording begun (or resumed) while the track is muted: nothing comes from 20 s to 26 s, the
// page sends 'begin' at 23 s, 3 s into that, and the track comes again at 26 s. The recording
// starts at 23 s, and the 3 s from then to 26 s are the microphone's silence.
{
  const { ctx, posted, clock } = load();
  const bufs = steady(6000, { drop: (i) => i >= 2000 && i < 2600 });
  for (const b of bufs) {
    if (b.idx === 2600) {
      clock.ms = 23000;
      ctx.onmessage({ data: 'begin' });
      clock.ms = b.at;
      ctx.onmessage({ data: { type: 'muted', on: false } });
    }
    clock.ms = b.at;
    ctx.take(audio(FRAMES, RATE, 2, b.ts, (b.idx % 30000) / 32767), b.at);
    if (b.idx === 1999) ctx.onmessage({ data: { type: 'muted', on: true } });
  }
  ctx.onmessage({ data: 'flush' });
  const begun = posted.findIndex((m) => m.type === 'begun');
  // (From 22.995 s on the track's clock, where 'begin' came 5 ms after the buffers' moments.)
  cases.push(summary('begun while muted', posted.slice(begun + 1), 3400 * FRAMES + Math.round(3.005 * RATE), { begun: begun >= 0 }));
}
// A track muted since it opened, that has given nothing: the page sends 'begin' at 1 s, the
// track comes again at 4 s, and its first buffer arrives at 4.015 s, 5 ms after its 10 ms were
// gathered. The 3.005 s from the begin to that buffer's sound are the microphone's silence (the
// 5 ms it took to arrive among them: nothing says when it was captured). Its moments start
// anywhere (a track's clock isn't the worker's).
{
  const { ctx, posted, clock } = load();
  ctx.onmessage({ data: { type: 'muted', on: true } });
  clock.ms = 1000;
  ctx.onmessage({ data: 'begin' });
  clock.ms = 4000;
  ctx.onmessage({ data: { type: 'muted', on: false } });
  for (const b of steady(3000)) {
    const at = 4000 + 5 + 10 + b.ts / 1000;
    clock.ms = at;
    ctx.take(audio(FRAMES, RATE, 2, 7e9 + b.ts, (b.idx % 30000) / 32767), at);
  }
  ctx.onmessage({ data: 'flush' });
  const begun = posted.findIndex((m) => m.type === 'begun');
  cases.push(summary('begun muted since it opened', posted.slice(begun + 1), 3000 * FRAMES + Math.round(3.005 * RATE), { begun: begun >= 0 }));
}
// The same begun before the track had given anything, but not muted: the recording starts at
// its first buffer, with nothing put in.
{
  const { ctx, posted, clock } = load();
  clock.ms = 1000;
  ctx.onmessage({ data: 'begin' });
  for (const b of steady(3000)) {
    const at = 4000 + 5 + 10 + b.ts / 1000;
    clock.ms = at;
    ctx.take(audio(FRAMES, RATE, 2, 7e9 + b.ts, (b.idx % 30000) / 32767), at);
  }
  ctx.onmessage({ data: 'flush' });
  const begun = posted.findIndex((m) => m.type === 'begun');
  cases.push(summary('begun before the first buffer, not muted', posted.slice(begun + 1), 3000 * FRAMES, { begun: begun >= 0 }));
}
// The same where the browser says the track is muted while its sound comes on all the same:
// nothing is put in.
{
  const { ctx, posted, clock } = load();
  for (const b of steady(6000)) {
    clock.ms = b.at;
    ctx.take(audio(FRAMES, RATE, 2, b.ts, (b.idx % 30000) / 32767), b.at);
    if (b.idx === 1999) ctx.onmessage({ data: { type: 'muted', on: true } });
    if (b.idx === 2299) ctx.onmessage({ data: 'begin' });
    if (b.idx === 2599) ctx.onmessage({ data: { type: 'muted', on: false } });
  }
  ctx.onmessage({ data: 'flush' });
  const begun = posted.findIndex((m) => m.type === 'begun');
  cases.push(summary('begun while muted, the sound coming all the same', posted.slice(begun + 1), 3700 * FRAMES, { begun: begun >= 0 }));
}
// The microphone's rate changes from 48 kHz to 44.1 kHz at 30 s (another device as the default).
{
  const bufs = steady(3000);
  for (let i = 0; i < 3000; i++) bufs.push({ ts: 30e6 + i * US, at: 30000 + i * 10 + 5, idx: 3000 + i, rate: 44100, frames: 441 });
  cases.push(summary('rate change', run(bufs), all));
}

for (const c of cases) process.stdout.write(`${JSON.stringify(c)}\n`);
