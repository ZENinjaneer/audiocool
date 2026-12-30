"""Records through the Record page in a real browser, and checks what comes out.

    .venv/bin/python tools/record_check.py [--shots DIR] [--seconds 8]

Starts AudioCool Desktop on a spare port with the fake engines (no models, a library in a
temporary folder), opens its web UI in headless Chrome with a fake microphone that plays a
generated stereo WAV (a 440 Hz tone on the left, 1000 Hz on the right, in bursts), and uses the
page as a person would:

1. the page before a recording (the recorder alone) and while one runs (a strip, the words and
   the notes); a recording with a title, a typed note, a mark, a pause, and another page opened meanwhile;
   then the session it made is looked at: the recording's channels, rate and length, the notes
   and their moments, the live text and the transcript of the job that followed;
2. the sessions made last, listed under the recorder; a recording during which the server is
   killed and started again;
3. the page opened over plain HTTP at this machine's own address, where a browser refuses the
   microphone: it has to say so;
4. a recording whose tab is closed without stopping;
5. every sample, in both ways of recording: a second Chrome whose microphone plays a tone
   without a break (and, for a meeting, a share whose sound is another tone, made in the page),
   each tone dipping in loudness every two seconds by its own clock. The microphone is tested
   with the page's Test button, then recorded alone, then a meeting on screen is recorded (the
   page's first audio graph), each for ``--tone-seconds``. Each recording has to be as long as
   the time it ran (within LENGTH_S), every channel's tone in it whole: its dips two seconds
   apart by the recording's own samples, so that sound lost from both channels at once shows,
   and no splice (tools/find_splices.py) or run of silence other than where the page said it
   put silence in; and a meeting's two channels in step (their dips don't move against each
   other). A meeting's graph may have put in or dropped a buffer of one source by itself here
   and there (GRAPH_FIXES): that is let pass in one channel, where the other is whole, and only
   where the dips move by one buffer or it is a buffer of silence (``tone_faults``).
   By default the browser's page processes run with their
   timers waking up to 15.6 ms late (tools/timer_slack.py), as Windows' do, while the fake
   microphone keeps time: the Record page used to lose a fifth of the microphone's sound under
   that, in pieces of 10 ms, from 30 s into a recording on (Chrome runs an audio graph whose
   output is silent from a timer after 30 s), and this is the check that it doesn't any more.
   ``--hold-up stop`` instead stops the page's processes 25 ms of every 40 from the 32nd second
   on (SIGSTOP), which also makes the browser drop a buffer now and then that it couldn't hold for
   the stopped page; the page has to know of each. Then two recordings during which the page is
   stopped at once, for three seconds recording the microphone alone and for eight recording a
   meeting: what the browser can't hold for it meanwhile is lost whatever the capture, and the
   page has to say so while it records (without telling somebody in Chrome to use Chrome), keep
   the microphone's time with silence, and the session page has to say what is missing, in one
   notice for the recording. Then a meeting stopped once and recorded on until what the stop lost
   is under a hundredth of it (LONG_MEETING): the page says the session will tell, and so the
   session has to. Last, the browser says the microphone's track is muted for a few seconds (its
   'mute' and 'unmute', while the fake microphone plays on), in the test and in a recording: the
   test mustn't say sound is missing, nor the session, and the recording's time must count it.

``--shots`` saves screenshots of the page along the way (light, dark and at phone width).
Needs Chrome or Chromium on the PATH; nothing else beyond the app's own environment. Holding the
page up needs Linux; elsewhere (or with ``--hold-up none``) section 5 runs without it.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import wave
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

RATE = 48_000
LEFT_HZ, RIGHT_HZ = 440.0, 1000.0


def make_wav(path: Path, seconds: float) -> None:
    """Stereo, 16-bit: bursts of tone (2.2 s on, 1.1 s off) so that the fake live engine hears phrases."""
    t = np.arange(int(RATE * seconds)) / RATE
    on = (t % 3.3) < 2.2
    left = 0.4 * np.sin(2 * np.pi * LEFT_HZ * t) * on
    right = 0.25 * np.sin(2 * np.pi * RIGHT_HZ * t) * on
    samples = (np.stack([left, right], axis=1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.tobytes())


#: Section 5: the microphone's tone on each channel, and the meeting's (226.9, 334.6 and 165.4 Hz).
#: Each is 100/26 Hz times a number prime to 26, so that no piece of 10 to 250 ms of it (a whole
#: number of the browser's 10 ms buffers, up to the page's own piece of a quarter of a second)
#: holds a whole number of its cycles, nor comes nearer one than 1/26 of a cycle, the most that
#: any tone can be kept from one over so many lengths: a piece lost from it leaves a step in its
#: phase, which shows as a splice (tools/find_splices.py). (440 and 660 Hz repeat every 50 ms,
#: and 330 Hz every 100: a lost piece of the page's left no mark on them at all.) At each of those
#: lengths, one of the microphone's two tones, and one of its first and the meeting's, is about a
#: fifth of a cycle or more from a whole number, so that a piece lost from both channels shows on
#: one of them at least.
TONE_HZ, MEETING_HZ = (5900 / 26, 8700 / 26), 4300 / 26
#: Section 5: each tone dips in loudness (to a fifth, and back, smoothly) this often and for this
#: long (s): the dips are the tones' clocks, by which each channel is seen to keep the
#: recording's time, and the two channels of a meeting to stay in step.
DIP_EVERY_S, DIP_S, DIP_DEPTH = 2.0, 0.04, 0.8
#: Section 5: a channel's dips come DIP_EVERY_S apart by its source's clock, and so, to a tenth of
#: a ms or so, by the recording's own samples (the clocks of Chrome's fake devices are the
#: computer's). Where one comes more than DIP_MOVE_MS sooner or later than that after the one
#: before, sound was lost (sooner) or put in (later) between the two: a loss common to both
#: channels shows so, which the channels' dips against each other can't show. The moves smaller
#: than that may add up to CLOCKS_PPM of the time between the first dip and the last, the most a
#: source's clock and the recording's are let differ.
DIP_MOVE_MS, CLOCKS_PPM = 1.0, 100.0
#: Section 5, a meeting (two sources through an audio graph): how many places in each channel's
#: tone, in 50 s, the browser may have put in or dropped one buffer (BUFFER_MS, within
#: BUFFER_WITHIN_MS) of that source by itself, and how far (ms) the two channels may move against
#: each other over a recording. Chromium's graph does that now and then where the page's timers
#: are late: it puts in a buffer of silence where a source's sound comes late to it (and may drop
#: one where too much has gathered), and the page can't see it, as the graph hands it whole, even
#: blocks. Seen on a busy machine with late timers: up to two such places in a channel in 50 s,
#: and up to 20 ms apart (docs/evaluation/recording.md, "Every sample from the Record page").
#: Such a place is let pass only in one channel, with the other whole within PLACE_S of it, and
#: only where the dips move by one buffer over it or it is a run of silence one buffer long
#: (``tone_faults``): a loss in the page's own capture is in both channels at once, and what this
#: check is for loses hundreds of buffers, or seconds at the start.
GRAPH_FIXES, IN_STEP_MS = 2, 25.0
BUFFER_MS, BUFFER_WITHIN_MS, PLACE_S = 10.0, 2.0, 0.04
#: Section 5: how far (s) a recording may be from the time it ran, either way. The capture holds
#: 350 ms of sound at most (a piece of a quarter of a second, pcm-worklet.js, and on a track up to
#: ten buffers of 10 ms waiting to be judged, AHEAD in pcm-reader.js), which it hands over when the
#: recording stops; the rest is the moment the check sees the recording start, a tenth of a second
#: or so after it did. A loss at the very start or end shows by nothing else.
LENGTH_S = 0.4
#: Section 5, held up by stopping the page's processes (--hold-up stop): when that starts (s into
#: a recording: after Chrome's 30 s of silent output), and how (ms stopped of every so many ms).
STALL_FROM_S, STALL_MS, STALL_EVERY_MS = 32.0, 25.0, 40.0
#: Section 5, a meeting stopped once and recorded on (s): when the page is stopped, for how long,
#: and how long the meeting may run at most. A graph's sources hold a second to three for a
#: stopped page (seen on two machines), so a stop this long loses more than half a second; the
#: meeting then runs on until what it lost is under a hundredth of it (LONG_SHARE, below the
#: hundredth to leave room for rounding), and at least a minute past the stop, so that the page
#: has done warning of it.
LONG_MEETING, LONG_SHARE = (60.0, 5.0, 900.0), 0.008
#: Section 5: how long the browser says the microphone's track is muted (s).
MUTED_S = 5.0
#: Put into the page for section 5's mute: keeps the microphone's track where the check can
#: dispatch the browser's 'mute' and 'unmute' on it.
KEEP_MIC = """(() => {
  const real = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia = async (c) => { const m = await real(c); window.__mic = m.getAudioTracks()[0]; return m; };
})();"""
TOOLS = Path(__file__).resolve().parent


def dips(t: np.ndarray) -> np.ndarray:
    """How loud a tone is at the moments ``t`` (s): 1, but for a smooth dip every DIP_EVERY_S."""
    into = np.abs(((t + DIP_EVERY_S / 2) % DIP_EVERY_S) - DIP_EVERY_S / 2)  # (s from the nearest dip's middle)
    bump = np.where(into < DIP_S / 2, 0.5 + 0.5 * np.cos(2 * np.pi * into / DIP_S), 0.0)
    return 1 - DIP_DEPTH * bump


#: Put into the page before its script runs, for section 5: what is shared of the screen comes
#: with a tone for its sound, made in the page (a muted Chrome gives a shared tab silence), with
#: its dips. The tone is played to the page's output too (which --mute-audio keeps from the
#: loudspeakers): a graph whose output is silent is run from a timer after 30 s, and would glitch
#: of itself where the page's timers are late, which the meeting's real sound doesn't.
TONE_SHARE = f"""(() => {{
  const real = navigator.mediaDevices.getDisplayMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getDisplayMedia = async (options) => {{
    const media = await real({{ ...options, audio: false }});
    const ctx = new AudioContext();
    if (ctx.state !== 'running') await ctx.resume();
    const tone = new OscillatorNode(ctx, {{ frequency: {MEETING_HZ} }});
    const shape = new GainNode(ctx, {{ gain: 1 }});
    const curve = new Float32Array(64).map((_, i) => 1 - {DIP_DEPTH} * (0.5 - 0.5 * Math.cos(2 * Math.PI * i / 63)));
    const t0 = ctx.currentTime + 0.2;
    for (let k = 0; k < 600; k++) shape.gain.setValueCurveAtTime(curve, t0 + k * {DIP_EVERY_S} - {DIP_S / 2}, {DIP_S});
    const out = new MediaStreamAudioDestinationNode(ctx);
    const level = tone.connect(shape).connect(new GainNode(ctx, {{ gain: 0.25 }}));
    level.connect(out);
    level.connect(ctx.destination);
    tone.start();
    // A meeting's sound is coming at its pace when it is shared: so is this, before it is handed
    // over (a graph that has just started can stand still a moment, and then hand over a burst).
    const marks = [];
    for (let i = 0; i < 80; i++) {{
      marks.push([performance.now() / 1000, ctx.currentTime]);
      const a = marks[Math.max(marks.length - 11, 0)], b = marks[marks.length - 1];
      if (marks.length > 10 && Math.abs((b[1] - a[1]) - (b[0] - a[0])) < 0.05) break;
      await new Promise((r) => setTimeout(r, 100));
    }}
    media.addTrack(out.stream.getAudioTracks()[0]);
    return media;
  }};
}})();"""


def make_tone_wav(path: Path, seconds: float) -> None:
    """Stereo, 16-bit: a tone on each channel without a break, so that anything missing shows,
    each with the same dips (``dips``)."""
    t = np.arange(int(RATE * seconds)) / RATE
    loud = dips(t)
    samples = (np.stack([0.4 * loud * np.sin(2 * np.pi * TONE_HZ[0] * t), 0.3 * loud * np.sin(2 * np.pi * TONE_HZ[1] * t)], axis=1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.tobytes())


def dips_in(samples: np.ndarray, rate: int) -> np.ndarray:
    """The moments (s) of the dips in a recorded tone (``dips``): where its loudness, taken over
    a few ms, falls under half of what it usually is, the middle of each such stretch. A
    meeting's first channel is the microphone's two channels together, and two tones together
    rise and fall in loudness at their difference: so the loudness is evened out over one such
    beat (9.3 ms), three times over, which leaves no trace of the beat and moves the dips by
    0.2 ms at most (measured on a meeting recorded through the page), where once moves each by up
    to a ms or so, as the beat falls in it. (The loudness is taken before it is evened out, so
    that a join, where the tone's phase jumps, makes no dip.)"""
    from scipy.signal import hilbert

    loud = np.abs(hilbert(samples.astype(np.float64)))
    width = max(int(round(rate / abs(TONE_HZ[1] - TONE_HZ[0]))), 1)
    for _ in range(3):
        loud = np.convolve(loud, np.ones(width) / width, mode="same")
    low = loud < 0.5 * np.median(loud)
    edges = np.flatnonzero(np.diff(low.astype(np.int8)))
    found = []
    for a, b in zip(edges[::2], edges[1::2]) if low[0] == 0 else zip(edges[1::2], edges[2::2]):
        if (b - a) / rate < DIP_S:  # (a dip, not a stretch of silence)
            found.append((a + b) / 2 / rate)
    return np.array(found)


def in_step(first: np.ndarray, second: np.ndarray) -> tuple[float, int, list[tuple[float, float]]]:
    """How far apart the two channels' dips move over the recording: the most minus the least of
    the distance from each of the first's dips to the second's nearest (ms), over how many dips;
    and those of the first's that have none of the second's within 50 ms of where the others say
    ([(s, ms off)]: at the ends, where the other's may have been cut off, or anything that isn't
    a dip; sound lost on one channel moves the dips by its length, tens of ms at most here)."""
    if not len(first) or not len(second):
        return float("inf"), 0, [(float(t), float("nan")) for t in first]
    apart = np.array([second[np.argmin(np.abs(second - t))] - t for t in first])
    mid = np.median(apart)
    close = np.abs(apart - mid) < 0.05
    near = apart[close]
    if not len(near):
        return float("inf"), 0, [(float(t), float("nan")) for t in first]
    others = [(round(float(t), 2), round(float((a - mid) * 1000), 1)) for t, a, c in zip(first, apart, close) if not c]
    return float((near.max() - near.min()) * 1000), len(near), others


def quiet_runs(samples: np.ndarray, rate: int, least_ms: float = 3.0) -> list[tuple[float, float]]:
    """Where a recorded tone falls to nearly nothing (under a twentieth of its loudest) for longer
    than ``least_ms``: [(s, ms)]. That is silence put in: a tone passes so low only for some µs
    where it crosses zero (the microphone's two together, a ms at most, where they beat against
    each other in a dip), and its dips go down to a fifth. A buffer of zeros put into a tone
    comes out of the AAC encoder nearly as long as it went in (10 ms within half of one)."""
    a = np.abs(np.asarray(samples, dtype=np.float64))
    if not len(a):
        return []
    low = a < 0.05 * np.percentile(a, 99.9)
    edges = np.flatnonzero(np.diff(np.r_[0, low.astype(np.int8), 0]))
    return [(s0 / rate, (s1 - s0) / rate * 1000) for s0, s1 in zip(edges[::2], edges[1::2]) if s1 - s0 > rate * least_ms / 1000]


@dataclass
class Place:
    """Somewhere in one channel of a tone recording that the tone doesn't simply go on: between
    ``lo`` and ``hi`` (s; the dips either side, if the dips saw it), how much the dips after it
    came later than they should (ms: sound put in; less than nothing, lost), the splices found
    there and the runs of silence (s, ms), and the dips missing there or found where there are none."""
    lo: float
    hi: float
    dipped: bool = False
    moved_ms: float = 0.0
    missing: int = 0
    extra: int = 0
    splices: list[float] = field(default_factory=list)
    quiet: list[tuple[float, float]] = field(default_factory=list)
    fault: str = ""  # why it isn't let pass, if it isn't

    def where(self) -> tuple[float, float]:
        """As near as it is known: the splices and silence, if any; else between the dips."""
        marks = self.splices + [t for t, _ in self.quiet] + [t + ms / 1000 for t, ms in self.quiet]
        return (min(marks), max(marks)) if marks else (self.lo, self.hi)

    def __str__(self) -> str:
        lo, hi = self.where()
        bits = [f"{lo:.2f} s" if hi - lo < 0.05 else f"{lo:.2f}-{hi:.2f} s"]
        if self.dipped:
            bits.append(f"dips moved {self.moved_ms:+.1f} ms")
        if self.missing:
            bits.append(f"{self.missing} dip(s) missing")
        if self.extra:
            bits.append(f"{self.extra} dip(s) where there is none")
        if self.splices:
            bits.append(f"{len(self.splices)} splice(s)")
        if self.quiet:
            bits.append("silence " + ", ".join(f"{ms:.1f} ms" for _, ms in self.quiet))
        return " ".join([bits[0] + ":", ", ".join(bits[1:])] + ([f"({self.fault})"] if self.fault else []))


def places_in(samples: np.ndarray, rate: int, known: list[tuple[float, float]] = ()) -> tuple[list[Place], list[float], float, float]:
    """The places in one channel of a recorded tone (``dips``) where it doesn't simply go on,
    leaving out what lies within ``known`` ([(s, s)]: where the page said it put silence in), and
    0.3 s at either end; and the dips (s), how much they moved outside the places all told (ms)
    and over how long (s), which is the source's clock against the recording's.

    Each dip is DIP_EVERY_S after the one before by the source's clock: from one to the next the
    dips may move DIP_MOVE_MS, and more is a place, from the dip before to the one after (those
    next to each other one place, as sound lost in a dip moves it by part of the loss). Splices
    (tools/find_splices.py) and runs of silence (``quiet_runs``) are of the place they are in, or
    places of their own, those within PLACE_S of each other one. A run of silence is no dip, and
    a dip missing where one is is a place unless silence or what the page put in is there."""
    from find_splices import find_splices

    cut = int(0.3 * rate)
    part = np.asarray(samples, dtype=np.float64)[cut:-cut]
    off = cut / rate
    near_known = lambda a, b=None: any(lo <= a and (b if b is not None else a) <= hi for lo, hi in known)  # noqa: E731
    silent = [(t + off, ms) for t, ms in quiet_runs(part, rate)]
    splices = [s.seconds + off for s in find_splices(part, rate, listed=100_000).listed if not near_known(s.seconds + off)]
    quiet = [(t, ms) for t, ms in silent if not near_known(t, t + ms / 1000)]
    dips = [float(d) + off for d in dips_in(part, rate) if not any(t - 0.025 <= d + off <= t + ms / 1000 + 0.025 for t, ms in silent)]
    explained = lambda at: (any(t - PLACE_S <= at <= t + ms / 1000 + PLACE_S for t, ms in silent)  # noqa: E731
                            or any(lo - PLACE_S <= at <= hi + PLACE_S for lo, hi in known))
    places: list[Place] = []
    clocks, span = 0.0, (dips[-1] - dips[0]) if dips else 0.0
    ends = [off] + dips + [len(part) / rate + off]
    for i in range(len(ends) - 1):
        a, b = ends[i], ends[i + 1]
        if 0 < i < len(ends) - 2:  # (from one dip to the next)
            n = round((b - a) / DIP_EVERY_S)
            moved = ((b - a) - n * DIP_EVERY_S) * 1000
            missing = sum(1 for k in range(1, n) if not explained(a + k * (b - a) / n))
            extra = int(n == 0)
        else:  # (at either end, a stretch longer than DIP_EVERY_S without a dip has lost one)
            n = int((b - a - 0.1) // DIP_EVERY_S)
            moved, extra = 0.0, 0
            missing = sum(1 for k in range(1, n + 1) if not explained(b - k * DIP_EVERY_S if i == 0 else a + k * DIP_EVERY_S))
        if abs(moved) <= DIP_MOVE_MS and not missing and not extra:
            clocks += moved
            continue
        last = places[-1] if places else None
        if last is not None and last.dipped and last.hi == a and 0 < i < len(ends) - 2:
            last.hi, last.moved_ms, last.missing, last.extra = b, last.moved_ms + moved, last.missing + missing, last.extra + extra
        else:
            places.append(Place(lo=a, hi=b, dipped=0 < i < len(ends) - 2, moved_ms=moved, missing=missing, extra=extra))
    loose: list[tuple[float, float, str]] = sorted([(t, t, "s") for t in splices] + [(t, t + ms / 1000, "q") for t, ms in quiet])
    alone: list[Place] = []
    for t0, t1, kind in loose:
        home = next((p for p in places if p.dipped and p.lo <= t0 <= p.hi), None)
        if home is None:
            if alone and t0 - alone[-1].where()[1] <= PLACE_S:
                home = alone[-1]
            else:
                home = Place(lo=t0, hi=t1)
                alone.append(home)
        if kind == "s":
            home.splices.append(t0)
        else:
            home.quiet.append((t0, (t1 - t0) * 1000))
    places = sorted(places + alone, key=lambda p: p.lo)
    return places, dips, clocks, span


def tone_faults(samples: np.ndarray, rate: int, ran: float, tones: list[float], how: str,
                known: list[tuple[float, float]] = ()) -> tuple[list[tuple[bool, str]], int]:
    """Section 5's judgement of a recording of the tones (channels by samples): whether it is as
    long as the time it ran (``ran``, s, within LENGTH_S), each channel's tone whole and keeping
    the recording's time (``places_in``), each the tone it should be (``tones``), and the two of a
    meeting in step. Read straight from a track (``how``), nothing but what the page said it put
    silence in (``known``) is let pass. Through a graph, a place in a channel is let pass where the
    graph put in or dropped a buffer of its own (GRAPH_FIXES): in one channel only, the other
    whole within PLACE_S of it (or, where the dips alone saw it, between the dips either side),
    and only where the dips move by one buffer over it or it is a run of silence one buffer long.
    Returns the checks ([(ok, what)]) and how many places were let pass."""
    out: list[tuple[bool, str]] = []
    seconds = samples.shape[1] / rate
    out.append((abs(seconds - ran) < LENGTH_S, f"the recording is as long as the time it ran ({seconds:.2f} s, {ran:.2f} s)"))
    found = [places_in(samples[ch], rate, known) for ch in range(samples.shape[0])]
    one = lambda ms: abs(abs(ms) - BUFFER_MS) <= BUFFER_WITHIN_MS  # noqa: E731
    for ch, (places, _, _, _) in enumerate(found):
        for p in places:
            if how != "graph":
                p.fault = "read straight from the track, the browser puts nothing in"
            elif p.missing or p.extra:
                p.fault = "a dip missing, or one where there is none"
            elif p.dipped and not one(p.moved_ms):
                p.fault = "the dips moved by more or less than one buffer"
            elif any(not one(ms) for _, ms in p.quiet):
                p.fault = "silence longer or shorter than one buffer"
            elif not p.dipped and not p.quiet:
                p.fault = "a splice where the dips can't tell what moved"
            else:
                lo, hi = p.where()
                lo, hi = (lo - PLACE_S, hi + PLACE_S) if p.splices or p.quiet else (lo, hi)
                if any(q.where()[0] <= hi and lo <= q.where()[1] for o, (others, _, _, _) in enumerate(found) if o != ch for q in others):
                    p.fault = "the other channel isn't whole there"
    fixes = 0
    for ch, (places, dips, clocks, span) in enumerate(found):
        passed = [p for p in places if not p.fault]
        faults = [p for p in places if p.fault]
        fixes += len(passed)
        too_many = len(passed) > GRAPH_FIXES
        drift = abs(clocks) <= CLOCKS_PPM * 1e-6 * span * 1000 + DIP_MOVE_MS
        out.append((not faults and not too_many and drift and len(dips) > 1,
                    f"the tone of channel {ch + 1} is whole, its {len(dips)} dips {DIP_EVERY_S:g} s apart by the recording's samples"
                    + f" ({clocks:+.1f} ms off over {span:.0f} s" + ("" if drift else f", more than {CLOCKS_PPM:g} ppm") + ")"
                    + (", without a splice or silence the page didn't know of" if not places else "")
                    + (f"; {len(passed)} place(s) where a graph put in or dropped a buffer of its own"
                       + (f", more than the {GRAPH_FIXES} let pass" if too_many else "") + ": " + "; ".join(map(str, passed)) if passed else "")
                    + (f"; {len(faults)} place(s) where sound is missing or was put in: " + "; ".join(map(str, faults[:6])) if faults else "")))
    for ch, hz in enumerate(tones):
        part = samples[ch, rate:rate * 3]
        got = float(np.argmax(np.abs(np.fft.rfft(part))) * rate / len(part))
        out.append((abs(got - hz) < 5, f"channel {ch + 1} has its tone ({got:.0f} Hz)"))
    if how == "graph" and samples.shape[0] == 2:
        # Each tone dips every two seconds by its own clock: the microphone's, and the meeting's.
        # Sound lost on one channel and not the other moves its dips against the other's. (Each
        # channel's dips, as places_in took them: a run of silence is none.)
        cut = int(0.3 * rate)
        spread, matched, others = in_step(np.array(found[0][1]), np.array(found[1][1]))
        expected = int((samples.shape[1] - 2 * cut) / rate / DIP_EVERY_S)
        # (A buffer put in or dropped moves the dips after it in its channel.)
        out.append((spread < IN_STEP_MS and matched >= expected - 2 and len(others) <= 2 + fixes,
                    f"the two channels stay in step ({matched} dips of each, of about {expected}, moving {spread:.1f} ms against each other"
                    + (f"; without the other's near: {others}" if others else "") + ")"))
    return out, fixes


class Stall:
    """Holds up Chrome's page processes: stops them (SIGSTOP) for ``stop_ms`` of every
    ``every_ms`` from ``after_s`` seconds on, until ``end``. A stand-in, on a computer whose timers
    are fine, for one whose timers wake late: whatever runs in the page on a timer runs late."""

    def __init__(self, chrome: "Chrome", after_s: float, stop_ms: float, every_ms: float):
        self.pids = chrome.renderers()
        self.done = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(after_s, stop_ms / 1000, every_ms / 1000), daemon=True)
        self.thread.start()

    def _signal(self, sig: int) -> None:
        for pid in list(self.pids):
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                self.pids.remove(pid)

    def _run(self, after_s: float, stop_s: float, every_s: float) -> None:
        if self.done.wait(after_s):
            return
        while not self.done.is_set():
            self._signal(signal.SIGSTOP)
            time.sleep(stop_s)
            self._signal(signal.SIGCONT)
            self.done.wait(every_s - stop_s)

    def end(self) -> None:
        self.done.set()
        self.thread.join(2)
        self._signal(signal.SIGCONT)


def late_timers(log: Path) -> tuple[str, ...]:
    """Chrome's switch that starts its page processes through timer_slack.py, whose timers then
    wake up to 15.6 ms late; each says in ``log`` what it got (``slack_of``)."""
    os.environ["TIMER_SLACK_LOG"] = str(log)
    return (f"--renderer-cmd-prefix={sys.executable} {TOOLS / 'timer_slack.py'}",)


def slack_of(log: Path) -> list[int]:
    """The timer slack each page process started through timer_slack.py got (ns)."""
    try:
        return [int(line.split()[1]) for line in log.read_text().splitlines() if len(line.split()) == 2]
    except OSError:
        return []


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("0.0.0.0", 0))
        return s.getsockname()[1]


class Tab:
    """One page of headless Chrome, driven over the DevTools protocol."""

    def __init__(self, ws_url: str):
        from websockets.sync.client import connect

        self.connection = connect(ws_url, max_size=None)
        self.ws = self.connection.__enter__()
        self.next_id = 0
        self.problems: list[str] = []  # what the page's script complained about
        for domain in ("Page", "Runtime", "Log"):
            self.call(f"{domain}.enable")

    def call(self, method: str, **params):
        self.next_id += 1
        self.ws.send(json.dumps({"id": self.next_id, "method": method, "params": params}))
        while True:
            message = json.loads(self.ws.recv(timeout=60))
            if message.get("id") == self.next_id:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message.get("result", {})
            if message.get("method") == "Runtime.exceptionThrown":
                details = message["params"]["exceptionDetails"]
                self.problems.append(details.get("exception", {}).get("description") or details.get("text", "exception"))
            elif message.get("method") == "Runtime.consoleAPICalled" and message["params"]["type"] == "error":
                self.problems.append(" ".join(str(a.get("value", a.get("description", ""))) for a in message["params"]["args"]))

    def js(self, expression: str):
        result = self.call("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in result:
            raise RuntimeError(f"{expression}: {result['exceptionDetails'].get('exception', {}).get('description')}")
        return result["result"].get("value")

    def wait(self, expression: str, timeout: float = 20.0, what: str | None = None):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = self.js(expression)
            if value:
                return value
            time.sleep(0.1)
        raise TimeoutError(f"waited {timeout:.0f} s for {what or expression}; page problems: {self.problems}")

    def size(self, width: int, height: int, mobile: bool = False) -> None:
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=mobile)

    def click(self, selector: str) -> None:
        """A real click in the middle of the element, as the mouse would make it."""
        box = self.wait(f"(() => {{ const e = document.querySelector({selector!r}); if (!e || e.disabled) return null; e.scrollIntoView({{block: 'center'}});"
                        " const r = e.getBoundingClientRect(); return r.width ? {x: r.x + r.width / 2, y: r.y + r.height / 2} : null; })()",
                        what=f"{selector} to be there and enabled")
        for kind in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", type=kind, x=box["x"], y=box["y"], button="left", clickCount=1)

    def type(self, text: str) -> None:
        self.call("Input.insertText", text=text)

    def press_enter(self) -> None:
        for kind in ("keyDown", "keyUp"):
            self.call("Input.dispatchKeyEvent", type=kind, key="Enter", code="Enter", windowsVirtualKeyCode=13, text="\r" if kind == "keyDown" else "")

    def shot(self, path: Path) -> None:
        path.write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))

    def text(self, selector: str) -> str:
        return " ".join((self.js(f"(document.querySelector({selector!r}) || {{textContent: ''}}).textContent") or "").split())


class Chrome:
    """Headless Chrome with a fake microphone that plays ``wav``. It is always muted: nothing a
    page plays reaches this computer's loudspeakers.

    ``prompts`` has it answer the browser's own questions about the microphone by itself. Left
    off, for a check that shares a tab (to which that switch gives a made-up screen instead),
    the microphone has to be allowed with ``allow_microphone``. ``switches`` are further ones."""

    def __init__(self, wav: Path, profile: Path, binary: str, prompts: bool = True, switches: tuple[str, ...] = ()):
        # --password-store=basic: the profile is made for the check and thrown away after, and
        # left to itself Chrome asks the desktop's keyring over D-Bus for the key its cookies are
        # kept with as its first page loads. Where a session bus answers and no keyring does,
        # that first page waits for D-Bus to give up: 18 to 25 s on one machine, of the 30 s a
        # check gives a step.
        self.process = subprocess.Popen([
            binary, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={profile}", "--password-store=basic",
            "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--hide-scrollbars", "--mute-audio",
            *(["--use-fake-ui-for-media-stream"] if prompts else []), "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={wav}%noloop",
            "--autoplay-policy=no-user-gesture-required", *switches, "about:blank",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        self.port = None
        for line in self.process.stderr:
            found = re.search(r"DevTools listening on ws://127\.0\.0\.1:(\d+)/", line)
            if found:
                self.port = int(found.group(1))
                break
        if self.port is None:
            raise RuntimeError("Chrome didn't start")
        threading.Thread(target=lambda: [None for _ in self.process.stderr], daemon=True).start()  # keep its pipe drained
        pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/list"))
        self.first = Tab(next(p["webSocketDebuggerUrl"] for p in pages if p["type"] == "page"))

    def new_tab(self, url: str) -> tuple[Tab, str]:
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/json/new?{url}", method="PUT")
        page = json.load(urllib.request.urlopen(request))
        return Tab(page["webSocketDebuggerUrl"]), page["id"]

    def close_tab(self, target_id: str) -> None:
        """Closes a tab the way its close button does."""
        urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/close/{target_id}").read()

    def renderers(self) -> list[int]:
        """The processes of this Chrome that run its pages (Linux: read from /proc; elsewhere none)."""
        found = []
        for d in Path("/proc").glob("[0-9]*"):
            try:
                if b"--type=renderer" not in (d / "cmdline").read_bytes():  # (Chrome's is one string: it sets its title)
                    continue
                pid = int(d.name)
                while pid > 1 and pid != self.process.pid:
                    pid = int((Path("/proc") / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()[1])
            except (OSError, ValueError):
                continue
            if pid == self.process.pid:
                found.append(int(d.name))
        return found

    def allow_microphone(self, origin: str) -> None:
        """Lets the pages of ``origin`` have the microphone without the browser asking."""
        self.first.call("Browser.grantPermissions", permissions=["audioCapture"], origin=origin)

    def close(self) -> None:
        self.process.terminate()
        try:
            self.process.wait(5)
        except subprocess.TimeoutExpired:
            self.process.kill()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seconds", type=float, default=8.0, help="how long the first recording runs before its pause (default 8)")
    p.add_argument("--shots", help="folder for screenshots of the page along the way")
    p.add_argument("--chrome", default=None, help="the browser to drive (default: google-chrome, chromium or chromium-browser on the PATH)")
    p.add_argument("--tone-seconds", type=float, default=50.0, help="how long each recording of section 5 runs (default 50: past Chrome's 30 s)")
    p.add_argument("--hold-up", choices=("late-timers", "stop", "none"), default="late-timers",
                   help="how section 5 holds the page up: its timers made to wake up to 15.6 ms late (the default), its processes stopped 25 ms of every 40, or not at all")
    p.add_argument("--no-stall", action="store_const", const="none", dest="hold_up", help="the same as --hold-up none")
    p.add_argument("--tone-only", action="store_true", help="run section 5 alone")
    p.add_argument("--keep", help="folder to copy section 5's recordings to, to look at afterwards (they are made-up tones)")
    args = p.parse_args()
    binary = args.chrome or next((b for b in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser") if shutil.which(b)), None)
    if binary is None:
        print("No Chrome or Chromium on the PATH.", file=sys.stderr)
        return 2
    shots = Path(args.shots) if args.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)

    import av
    import uvicorn

    from audiocool_desktop import netinfo
    from audiocool_desktop.app import App
    from audiocool_desktop.config import Config
    from audiocool_desktop.summaries import Summaries
    from audiocool_desktop.engines import ModelSpec, Registry
    from audiocool_desktop.engines.fake import FakeEngine, FakeLive
    from audiocool_desktop.server import create_app

    work = Path(tempfile.mkdtemp(prefix="audiocool-record-check-"))
    port = free_port()
    running: dict = {}

    def serve() -> None:
        """Starts the app and its server (again, after ``kill``), on the same port and folders."""
        config = Config(work / "home", library=work / "library")
        config.update(name="Studio PC")  # what the page calls this computer (and what the screenshots show)
        engine = FakeEngine("fake-best", "Fake best", delay_s=1.0)
        app = App(config, Registry([ModelSpec("fake-best", "Fake best", "A stand-in", "cuda", lambda dev: engine)], cuda=False), live=FakeLive(),
                  summaries=Summaries(work / "summaries"))  # its own: never desktop/.cache, where a real summary model may be
        server = uvicorn.Server(uvicorn.Config(create_app(app, port=port), host="0.0.0.0", port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        while not server.started:
            time.sleep(0.05)
        running.update(app=app, server=server, thread=thread)

    def kill() -> None:
        """Stops the server as a killed process stops: the streams' files are let go as they are."""
        app, server = running["app"], running["server"]
        server.should_exit = server.force_exit = True
        running["thread"].join(10)
        manager = app.streams
        manager._stop.set()
        if manager._thread is not None:
            manager._thread.join(5)
        for stream in manager.all():
            stream.writer.abandon()
        manager._streams.clear()
        app.close()

    def audio_of(entry, rec) -> tuple[np.ndarray, int]:
        with av.open(str(entry.folder / rec["file"])) as container:
            stream = container.streams.audio[0]
            return np.concatenate([f.to_ndarray() for f in container.decode(stream)], axis=1), stream.codec_context.sample_rate

    serve()
    linux = sys.platform.startswith("linux")
    hold_up = args.hold_up if linux else "none"
    wav = work / "microphone.wav"
    make_wav(wav, 600)
    chrome = Chrome(wav, work / "chrome", binary)
    tab = chrome.first
    failures: list[str] = []

    def check(ok: bool, what: str) -> None:
        print(f"  {'ok  ' if ok else 'FAIL'} {what}")
        if not ok:
            failures.append(what)

    def shot(name: str, page: Tab | None = None) -> None:
        if shots:
            (page or tab).shot(shots / f"{name}.png")

    try:
        if not args.tone_only:
            tab.size(1280, 900)
            tab.call("Page.navigate", url=f"http://localhost:{port}/")
            tab.wait("!!document.querySelector('#rec-main')", what="the Record page")
            print("1. The page, and a recording made with it")
            check(tab.js("location.hash") in ("", "#/"), "the web UI opens on the Record page")
            check(tab.js("document.querySelector('.nav a.active').dataset.nav") == "record", "Record is the active page in the navigation")
            check(tab.js("[...document.querySelectorAll('.nav a')].map(a => a.dataset.nav).join()") == "record,library,jobs,import,pair,settings", "the Library and the other pages are in the navigation")
            check(tab.js("window.isSecureContext") is True, "localhost is a secure context, so the microphone is allowed")
            shown = "((sel) => { const e = document.querySelector(sel); return !!e && !!e.offsetParent; })"
            check(tab.js("document.querySelector('#rec-main').getBoundingClientRect().bottom") < 450 and not tab.js(f"{shown}('.rec-panes')") and not tab.js(f"{shown}('#rec-recent')"),
                  "before a recording the page is the recorder alone: the button on the first screen, no empty panes under it")
            shot("1-ready")
            # The microphone can be opened without recording, and another one picked.
            tab.click("#rec-test")
            tab.wait("document.querySelector('.rec-status').textContent.includes('Microphone open')", what="the microphone to open for a test")
            tab.wait("document.querySelectorAll('#rec-mic option').length > 1 && document.querySelector('#rec-mic option:nth-child(2)').textContent.trim() !== ''", what="the microphones to be listed by name")
            names = tab.js("[...document.querySelectorAll('#rec-mic option')].map(o => o.textContent.trim())")
            check(len(names) >= 3, f"the picker lists the microphones ({names})")
            other = tab.js("document.querySelector('#rec-mic option:last-child').value")
            tab.js(f"(() => {{ const s = document.querySelector('#rec-mic'); s.value = {other!r}; s.dispatchEvent(new Event('change', {{bubbles: true}})); }})()")
            tab.wait(f"document.querySelector('#rec-granted').textContent.includes({names[-1]!r})", what="the other microphone to be opened")
            check(True, f"picking another microphone opens that one ({names[-1]})")
            check(tab.js("document.querySelector('#rec-clock').textContent") == "00:00", "testing the microphone records nothing")
            shot("1b-microphone-open")

            tab.click("#rec-title")
            tab.type("Design review")
            tab.click("#rec-main")
            tab.wait("!!document.querySelector('.rec-status .badge.rec')", what="recording to start")
            started = time.monotonic()
            granted = tab.text("#rec-granted")
            print(f"       the page says: {granted}")
            check("The browser gave:" in granted and "two channels" in granted, "the page shows what the browser granted")
            check(tab.text("#rec-main") == "Stop and save" and tab.js("document.querySelectorAll('#recorder button').length") == 2,
                  "while it records the one button says what it does now, Stop and save, with Pause beside it")
            check(tab.js(f"{shown}('.rec-panes')") and not tab.js(f"{shown}('#rec-title')") and tab.text("#rec-summary") == "Design review",
                  "the words and the notes take the page, and what was set up is a line under the recorder")
            tab.wait("document.querySelectorAll('#rec-lines .line').length > 0", what="live text to appear")
            time.sleep(1.2)
            tab.click("#rec-note")
            tab.type("Decide on the colour")
            typed_at = (time.monotonic() - started) * 1000
            time.sleep(1.5)  # the note is finished later than it was begun
            tab.type(" by Friday")
            tab.press_enter()
            tab.wait("document.querySelectorAll('#rec-notes .note-item').length === 1", what="the note to be listed")
            tab.click("#rec-mark")
            marked_at = (time.monotonic() - started) * 1000
            tab.wait("document.querySelectorAll('#rec-notes .note-item').length === 2", what="the mark to be listed")
            # (The fake microphone's tone comes in bursts, so the meters are watched for a while.)
            levels = tab.js("new Promise((done) => { const top = [0, 0]; const t0 = performance.now(); const look = () => {"
                            " document.querySelectorAll('.meter-fill').forEach((e, i) => { top[i] = Math.max(top[i], parseFloat(e.style.getPropertyValue('--level')) || 0); });"
                            " if (performance.now() - t0 > 3400) done(top); else setTimeout(look, 50); }; look(); })")
            check(tab.js("document.querySelectorAll('.meter-fill').length") == 2 and min(levels) > 50, f"a level meter for each channel, moving ({levels})")
            check(tab.js("document.querySelector('#rec-badge').hidden") is False, "the navigation shows that a recording is running")
            tab.wait("!!document.querySelector('#rec-tail .line.tail') || document.querySelectorAll('#rec-lines .line').length > 1", what="the phrase being said to show")
            tail_colour = tab.js("(() => { const t = document.querySelector('#rec-tail .line-text'), l = document.querySelector('#rec-lines .line-text');"
                                 " return t && l ? [getComputedStyle(t).color, getComputedStyle(l).color] : null; })()")
            if tail_colour:
                check(tail_colour[0] != tail_colour[1], f"the phrase still being said is in a lighter colour than the settled lines ({tail_colour[0]} / {tail_colour[1]})")
            shot("2-recording")
            if shots:
                # (The app is dark unless a theme was chosen: each picture's is put on as the theme
                # button puts it, and the default put back after.)
                tab.js("document.documentElement.dataset.theme = 'dark'")
                time.sleep(0.5)  # the colours fade from one scheme to the other
                shot("3-recording-dark")
                tab.size(390, 844, mobile=True)
                time.sleep(0.4)
                shot("4-recording-phone-dark")
                tab.js("document.documentElement.dataset.theme = 'light'")
                time.sleep(0.5)
                shot("4-recording-phone")
                tab.size(1280, 900)
                tab.js("document.documentElement.dataset.theme = 'dark'")
                time.sleep(0.4)
            # The recording goes on while another page is open.
            tab.js("location.hash = '#/library'")
            tab.wait("!!document.querySelector('.session-card .badge.rec')", what="the library to show the session as recording")
            shot("5-library-while-recording")
            tab.js("location.hash = '#/'")
            tab.wait("!!document.querySelector('#rec-pause')", what="the Record page to come back, still recording")
            time.sleep(max(args.seconds - (time.monotonic() - started) - 0.3, 0))
            tab.click("#rec-pause")
            tab.wait("document.querySelector('.rec-status').textContent.includes('Paused')", what="the pause")
            recorded = time.monotonic() - started
            clock = tab.text("#rec-clock")
            time.sleep(2.0)
            check(tab.text("#rec-clock") == clock, f"the clock stands still while paused ({clock})")
            shot("6-paused")
            tab.click("#rec-resume")
            tab.wait("!!document.querySelector('#rec-pause')", what="recording to resume")
            resumed = time.monotonic()
            time.sleep(2.0)
            lines_on_page = tab.js("document.querySelectorAll('#rec-lines .line').length")
            tab.click("#rec-main")
            recorded += time.monotonic() - resumed
            tab.wait("location.hash.startsWith('#/session/')", what="the session page after stopping")
            sid = tab.js("location.hash").split("/")[-1]
            tab.wait("!!document.querySelector('#title')", what="the session page to load")
            check(True, f"stopping opened the session page ({sid})")
            shot("7-session-after-stop")

            app = running["app"]
            app.jobs.wait_idle(30)
            tab.wait("document.querySelector('#model-label') && document.querySelector('#model-label').textContent.includes('Fake best')", what="the job's transcript on the session page")
            shot("8-session-transcribed")
            entry = app.library.get(sid)
            session = entry.session
            check(session["title"] == "Design review", f"the session has the title that was typed ({session['title']!r})")
            check(len(session["recordings"]) == 1 and session["recordings"][0]["file"] == "recording-1.m4a", "one recording, recording-1.m4a")
            rec = session["recordings"][0]
            files = sorted(f.name for f in entry.folder.iterdir())
            check(files == ["audiocool-desktop.json", "notes.md", "recording-1.m4a", "session.json"], f"the session folder holds {files}")
            samples, rate = audio_of(entry, rec)
            seconds = samples.shape[1] / rate
            print(f"       audio: {samples.shape[0]} channel(s), {rate} Hz, {seconds:.2f} s (recorded for about {recorded:.2f} s, pause left out); durationMs {rec['durationMs']}")
            # (Taking the screenshots holds headless Chrome's fake microphone up for a moment each time.)
            check(abs(seconds - recorded) < (3.0 if shots else 1.5), "the recording is as long as the time spent recording, the pause not counted")
            check(abs(rec["durationMs"] / 1000 - seconds) < 0.05, "the session gives the recording's length")
            check(samples.shape[0] == 2, "the recording has two channels")
            if samples.shape[0] == 2:
                def tone(ch: int) -> float:
                    part = samples[ch, rate:rate * 3]
                    return float(np.argmax(np.abs(np.fft.rfft(part))) * rate / len(part))
                check(abs(tone(0) - LEFT_HZ) < 5 and abs(tone(1) - RIGHT_HZ) < 5, f"left and right are the microphone's own ({tone(0):.0f} Hz, {tone(1):.0f} Hz)")
            notes = session["notes"]
            check(len(notes) == 2 and notes[0]["text"] == "Decide on the colour by Friday" and notes[1]["text"] == "★ Marked", f"the note and the mark are in the session ({[n['text'] for n in notes]})")
            if len(notes) == 2:
                check(all(n.get("recId") == rec["id"] for n in notes), "both are linked to the recording")
                print(f"       note at {notes[0]['offsetMs']} ms (typing began about {typed_at:.0f} ms in); mark at {notes[1]['offsetMs']} ms (clicked about {marked_at:.0f} ms in)")
                check(abs(notes[0]["offsetMs"] - typed_at) < 700, "the note is linked to when its typing began, not to when it was finished")
                check(abs(notes[1]["offsetMs"] - marked_at) < 700, "the mark is at the moment it was made")
            check(lines_on_page >= 2, f"live lines were on the page while recording ({lines_on_page})")
            transcript = [seg["t"] for seg in rec.get("transcript") or []]
            check(transcript == ["First half by fake-best.", "Second half by fake-best."] and rec.get("transcriptModel") == "fake-best",
                  "the job queued at the end made the transcript, in place of the live text")
            check("- [00:0" in (entry.folder / "notes.md").read_text(), "notes.md lists the notes at their moments")

            print("2. A server that is killed and started again while recording")
            tab.js("location.hash = '#/'")
            tab.wait("!!document.querySelector('#rec-recent .session-card')", what="the sessions made last, under the recorder")
            check(tab.text("#rec-recent .session-title") == "Design review" and tab.js("document.querySelector('#rec-recent .session-card').getAttribute('href')") == f"#/session/{sid}",
                  "back on the Record page, the session just made is listed under the recorder, a click away")
            tab.click("#rec-main")
            tab.wait("!!document.querySelector('.rec-status .badge.rec')", what="the second recording to start")
            started = time.monotonic()
            time.sleep(3.0)
            kill()
            tab.wait("!!document.querySelector('.rec-net')", timeout=15, what="the page to say that the server isn't answering")
            check(True, f"the page says so: {tab.text('.rec-net')!r}")
            shot("9-server-gone")
            time.sleep(1.5)
            serve()
            try:
                # (A request the dead server took with it gets no answer; the page gives it up after ten seconds.)
                tab.wait("!document.querySelector('.rec-net')", timeout=45, what="the page to reach the server again")
            except TimeoutError:
                print(f"       the page still says: {tab.text('.rec-net')!r}; {tab.text('#rec-problem')!r}")
                raise
            check(tab.js("!!document.querySelector('.rec-status .badge.rec')"), "it is still recording when the server is back")
            time.sleep(3.0)
            tab.click("#rec-main")
            recorded = time.monotonic() - started
            tab.wait("location.hash.startsWith('#/session/')", what="the session page after stopping")
            sid2 = tab.js("location.hash").split("/")[-1]
            app = running["app"]
            entry = app.library.get(sid2)
            recs = entry.session["recordings"]
            samples, rate = audio_of(entry, recs[0])
            seconds = samples.shape[1] / rate
            print(f"       audio: {seconds:.2f} s in {len(recs)} recording(s), for about {recorded:.2f} s of recording across the restart")
            check(len(recs) == 1 and recs[0]["file"] == "recording-1.m4a", "it is one recording, picked up where the disk said it stopped")
            check(abs(seconds - recorded) < 1.0, "none of it was lost: what the server missed was sent when it came back")

            lan = next((ip for ip in netinfo.lan_addresses() if not ip.startswith("127.")), None) or netinfo._route_source_ip()
            if lan and not lan.startswith("127."):
                print(f"3. Over plain HTTP at this machine's address ({lan}), where a browser refuses the microphone")
                other, target = chrome.new_tab(f"http://{lan}:{port}/")
                other.size(1280, 900)
                other.wait("!!document.querySelector('.rec-alert')", what="the page to say that it can't have the microphone")
                said = other.text(".rec-alert")
                check(other.js("window.isSecureContext") is False, "the page is not a secure context there")
                check("won't give this page the microphone" in said and "HTTPS" in said and "localhost" in said, "it says that the browser won't give it the microphone, and why")
                check("--https-self-signed" in said and f"ssh -L {port}:localhost:{port}" in said and lan in said, "it says what to do: HTTPS on the server, or an SSH tunnel, with this address in both")
                check(other.js("!document.querySelector('#rec-main')") and other.js("document.querySelector('#rec-note').disabled"), "there is no record button to fail silently")
                shot("10-plain-http", other)
                other.js("location.hash = '#/library'")
                other.wait("document.querySelectorAll('.session-card').length >= 2", what="the library there")
                check(True, "the library and the other pages work there as they are")
                check(not other.problems, f"that page's script raised nothing ({other.problems})")
                chrome.close_tab(target)
            else:
                print("3. (skipped: this machine has no address but localhost)")

            print("4. A tab that is closed in the middle of a recording")
            tab.js("location.hash = '#/'")
            tab.click("#rec-main")
            tab.wait("!!document.querySelector('.rec-status .badge.rec')", what="the third recording to start")
            check(not tab.problems, f"the page's script raised nothing in all of this ({tab.problems})")
            time.sleep(2.5)
            stream = app.streams.all()[0]
            pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{chrome.port}/json/list"))
            chrome.close_tab(next(p["id"] for p in pages if p["type"] == "page" and f"localhost:{port}" in p["url"]))
            deadline = time.monotonic() + 10
            while app.streams.busy and time.monotonic() < deadline:
                time.sleep(0.1)
            check(not app.streams.busy, "closing the tab ended the stream at once (not ten minutes later)")
            entry = app.library.get(stream.session_id)
            rec = entry.session["recordings"][0]
            check(rec["file"] == "recording-1.m4a" and 1500 <= rec["durationMs"] <= 4000, f"what was recorded until then is saved ({rec['durationMs']} ms)")
        chrome.close()

        print("5. Every sample of a tone, recorded both ways" + {
            "late-timers": " (the page's timers wake up to 15.6 ms late, as on Windows)",
            "stop": " (the page's processes are stopped 25 ms of every 40 from 32 s on)",
            "none": " (the page isn't held up: --hold-up none, or not Linux)"}[hold_up])

        tone_wav = work / "tone.wav"
        make_tone_wav(tone_wav, 5 * args.tone_seconds + 180)
        # Late timers: Chrome starts each page process through timer_slack.py, and its fake
        # microphone, in another process, keeps time.
        late = late_timers(work / "timer-slack.log") if hold_up == "late-timers" else ()
        chrome = Chrome(tone_wav, work / "chrome-tone", binary, switches=late)
        tab = chrome.first
        tab.size(1280, 900)
        tab.call("Page.addScriptToEvaluateOnNewDocument", source=TONE_SHARE)
        tab.call("Page.navigate", url=f"http://localhost:{port}/")
        tab.wait("!!document.querySelector('#rec-main')", what="the Record page")
        tab.js("localStorage.setItem('ac-record', 'mic'); localStorage.setItem('ac-headphones', '1'); localStorage.setItem('ac-sources', 'both')")
        tab.call("Page.reload")
        tab.wait("!!document.querySelector('#rec-test')", what="the Record page again")
        if late:
            slack = slack_of(work / "timer-slack.log")
            check(bool(slack) and all(ns >= 15_000_000 for ns in slack), f"the page's processes run with late timers ({sorted(set(slack))} ns, {len(slack)} of them)")

        def mode(meeting: bool) -> None:
            name = "meeting" if meeting else "mic"
            tab.click(f'[data-mode="{name}"]')
            tab.wait(f"document.querySelector('[data-mode=\"{name}\"]').getAttribute('aria-pressed') === 'true'", what=f"the {name} mode")

        def tone_recording(what: str, meeting: bool, seconds: float, stall: bool = False, stop_at: float | None = None,
                           stop_s: float = 3.0) -> tuple[str, float, dict]:
            """Records for ``seconds``, the page's processes stopped 25 ms of every 40 from
            STALL_FROM_S on (``stall``), or for ``stop_s`` at once at ``stop_at`` s; returns
            the session, the time it ran (s) and what the page said meanwhile."""
            mode(meeting)
            tab.click("#rec-main")
            tab.wait("!!document.querySelector('.rec-status .badge.rec')", what=f"{what} to start recording")
            began = time.monotonic()
            staller = Stall(chrome, STALL_FROM_S, STALL_MS, STALL_EVERY_MS) if stall else None
            said = {"loss": "", "stopped": None}
            try:
                while time.monotonic() - began < seconds:
                    if stop_at is not None and said["stopped"] is None and time.monotonic() - began >= stop_at:
                        pids = chrome.renderers()
                        for pid in pids:
                            os.kill(pid, signal.SIGSTOP)
                        said["stopped"] = time.monotonic() - began
                        time.sleep(stop_s)
                        for pid in pids:
                            os.kill(pid, signal.SIGCONT)
                    time.sleep(1.0)
                    now_said = tab.text("#rec-loss")
                    if now_said and now_said[:40] not in said["loss"]:  # (each thing it says, once)
                        said["loss"] = f"{said['loss']} | {now_said}" if said["loss"] else now_said
                    if "losing" in said["loss"] and stop_at is not None:
                        shot("11-sound-lost")
            finally:
                if staller:
                    staller.end()
            said["how"] = tab.js("document.querySelector('#rec-granted').textContent")
            tab.click("#rec-main")
            ran = time.monotonic() - began
            tab.wait("location.hash.startsWith('#/session/')", timeout=60, what=f"the session page after {what}")
            return tab.js("location.hash").split("/")[-1], ran, said

        def recorded(sid: str):
            app = running["app"]
            entry = app.library.get(sid)
            rec = entry.session["recordings"][0]
            samples, rate = audio_of(entry, rec)
            return app, entry, rec, samples, rate

        def whole(what: str, sid: str, ran: float, tones: list[float], how: str) -> None:
            """Checks the recording a tone_recording made: as long as the time it ran, each
            channel's tone in it, whole, and the two of a meeting in step."""
            app, entry, rec, samples, rate = recorded(sid)
            seconds = samples.shape[1] / rate
            print(f"       {what}: {samples.shape[0]} channel(s) at {rate} Hz, {seconds:.2f} s for {ran:.2f} s of recording")
            if args.keep:
                Path(args.keep).mkdir(parents=True, exist_ok=True)
                shutil.copy(entry.folder / rec["file"], Path(args.keep) / f"{'-'.join(what.split())}.m4a")
            capture = (entry.stream_info(rec["id"]) or {}).get("capture") or {}
            # Holding the page up can make the browser drop a buffer before it reaches the page
            # now and then (it holds only a few for a page that doesn't read them). Read straight
            # from the track, the page sees that by the buffers' moments, and puts silence in: a
            # splice there is one it knows of, and said where. Any other is sound lost without
            # anybody knowing; and through a graph, the browser itself now and then puts in or
            # drops a buffer of one source (GRAPH_FIXES), which tone_faults lets pass. (The AAC
            # encoder's first frame comes before the sound: in the file, what the page put at a
            # moment of its recording comes a frame later.)
            from audiocool_desktop.adts import SAMPLES_PER_FRAME

            lead = SAMPLES_PER_FRAME / rate
            known = [(at / 1000 + lead - 0.02, (at + ms) / 1000 + lead + 0.02) for at, ms in capture.get("places") or []]
            judged, _ = tone_faults(samples, rate, ran, tones, how, known)
            for ok, words in judged:
                check(ok, f"{what}: {words}")
            check(capture.get("how") == how and capture.get("lostMs", 1e9) < 500 and abs(capture.get("recordingMs", 0) / 1000 - ran) < LENGTH_S,
                  f"{what}: the page told the server it read it {how!r} and lost next to none of it ({ {k: capture.get(k) for k in ('how', 'recordingMs', 'lostMs', 'gaps')} })")
            check(not (recording_info_of(app, entry, rec).get("delivery") or {}).get("missing"), f"{what}: the session doesn't say any of it is missing")

        def recording_info_of(app, entry, rec) -> dict:
            from audiocool_desktop.server import recording_info
            return recording_info(app, entry, rec)

        def shows(expression: str, timeout: float) -> bool:
            """Whether the page comes to show something (a check that fails, not one that ends this)."""
            try:
                tab.wait(expression, timeout=timeout)
                return True
            except TimeoutError:
                return False

        def back() -> None:
            tab.js("location.hash = '#/'")
            tab.wait("!!document.querySelector('#rec-main') && !document.querySelector('#rec-main').disabled", what="the Record page")

        # The page's test of the microphone says whether all of its sound arrives.
        tab.click("#rec-test")
        tab.wait("document.querySelector('.rec-status').textContent.includes('Microphone open')", what="the microphone to open for a test")
        check(shows("document.querySelector('#rec-check') && document.querySelector('#rec-check').textContent.includes('has arrived')", 15),
              f"the microphone's test says that all of its sound arrives: {tab.text('#rec-check')!r}")
        check("read straight from the microphone" in tab.text("#rec-granted"), "this Chrome reads the microphone straight from its track")
        tab.click("#rec-close")
        tab.wait("!!document.querySelector('#rec-test')", what="the microphone to close")

        sid, ran, said = tone_recording("the microphone alone", False, args.tone_seconds, stall=hold_up == "stop")
        check(not said["loss"], f"the microphone alone: the page didn't say sound was being lost ({said['loss']!r})")
        whole("the microphone alone", sid, ran, list(TONE_HZ), "track")
        back()
        # (The page's first audio graph: the microphone alone was read without one.)
        sid, ran, said = tone_recording("a meeting on screen", True, args.tone_seconds, stall=hold_up == "stop")
        check(not said["loss"], f"a meeting on screen: the page didn't say sound was being lost ({said['loss']!r})")
        whole("a meeting on screen", sid, ran, [TONE_HZ[0], MEETING_HZ], "graph")

        if linux and hold_up != "none":
            # The page stopped for some seconds at once: what the browser can't hold for it
            # meanwhile is lost, whatever reads it. Read straight, the page puts silence in its
            # place; through a graph, it can't, and the recording is that much short. (A graph's
            # sources hold about three seconds for it here, so a meeting is stopped for longer.)
            for meeting in (False, True):
                stop_s = 8.0 if meeting else 3.0
                what = f"a meeting stopped for {stop_s:g} seconds" if meeting else f"the microphone stopped for {stop_s:g} seconds"
                back()
                sid, ran, said = tone_recording(what, meeting, 12.0 + stop_s, stop_at=5.0, stop_s=stop_s)
                check("losing" in said["loss"], f"{what}: while it records, the page says that sound is being lost: {said['loss']!r}")
                if meeting:
                    check("Chrome and Edge" not in said["loss"], f"{what}: it doesn't tell somebody in Chrome to record in Chrome")
                app, entry, rec, samples, rate = recorded(sid)
                seconds = samples.shape[1] / rate
                lost = recording_info_of(app, entry, rec).get("delivery") or {}
                places = lost.get("places") or []
                print(f"       {what}: {seconds:.2f} s for {ran:.2f} s; the stream's record: {lost}")
                # (What the browser held for the page while it was stopped isn't lost: up to about a
                # second, here. The rest is.)
                check(lost.get("missing") is True and 1000 <= lost.get("missingMs", 0) <= stop_s * 1000 + 500,
                      f"{what}: the recording is known to miss what didn't wait for the page ({lost.get('missingMs')} ms)")
                if meeting:
                    check(abs(seconds + lost.get("missingMs", 0) / 1000 - ran) < 1.0, f"{what}: the recording is short by as much ({seconds:.2f} s for {ran:.2f} s)")
                else:
                    check(abs(seconds - ran) < 1.0 and abs(lost.get("filledMs", 0) - lost.get("missingMs", 0)) < 500,
                          f"{what}: what was lost is silence in the recording, which keeps its time ({seconds:.2f} s for {ran:.2f} s; {lost.get('filledMs')} ms of silence)")
                    check(any(abs(at / 1000 - said["stopped"]) < 1.5 for at, _ in places), f"{what}: and where: {places} (the page was stopped {said['stopped']:.1f} s in)")
                key = f"lost:{sid}:{rec['id']}"
                check(shows(f"!!document.querySelector('.notice[data-notice={json.dumps(key)}]')", 20),
                      f"{what}: the session page says that sound is missing, in one notice for the recording ({key}): {tab.text('.notice[data-notice^=lost]')!r}")
                shot(f"12-session-sound-missing{'-meeting' if meeting else ''}")

        # -- what the page promises the session will say, and the microphone muted ------------

        def notices_of_loss() -> int:
            return tab.js("document.querySelectorAll('.notice[data-notice^=\"lost:\"]').length")

        def long_meeting() -> None:
            """A meeting stopped once for some seconds, and recorded on until what that lost is
            under a hundredth of it: through a graph nothing is put back as silence, and it has no
            places. The page warns, says the session will tell how much (not where), and the
            session has to, in one notice. (Not tone_recording: how long this one runs depends on
            what the stop lost, which the page says.)"""
            stop_at, stop_s, longest = LONG_MEETING
            what = f"a meeting stopped for {stop_s:g} s and recorded on"
            back()
            mode(True)
            tab.click("#rec-main")
            tab.wait("!!document.querySelector('.rec-status .badge.rec')", what=f"{what} to start recording")
            began = time.monotonic()
            said: list[str] = []
            stopped, lost_s = None, 0.0
            while time.monotonic() - began < longest:
                if stopped is None and time.monotonic() - began >= stop_at:
                    pids = chrome.renderers()
                    for pid in pids:
                        os.kill(pid, signal.SIGSTOP)
                    stopped = time.monotonic() - began
                    time.sleep(stop_s)
                    for pid in pids:
                        os.kill(pid, signal.SIGCONT)
                time.sleep(1.0)
                now_said = tab.text("#rec-loss")
                if now_said and now_said[:40] not in " | ".join(said):  # (each thing it says, once)
                    said.append(now_said)
                # What it says it lost: ", 2.1 s of the 01:05 recorded" while it warns, "About 2.1 s
                # of the sound went missing earlier" after.
                for figure in re.findall(r"(?:, |About )([\d.]+) s of the (?:[\d:]+ recorded|sound went missing)", now_said):
                    lost_s = max(lost_s, float(figure))
                ran = time.monotonic() - began
                if stopped is not None and ran >= stopped + stop_s + 65 and lost_s < LONG_SHARE * ran:
                    break
            tab.click("#rec-main")
            ran = time.monotonic() - began
            tab.wait("location.hash.startsWith('#/session/')", timeout=60, what=f"the session page after {what}")
            sid = tab.js("location.hash").split("/")[-1]
            words = " | ".join(said)
            print(f"       {what}: the page said {words!r}")
            check(any("losing" in w and "its session will say how much is missing." in w for w in said) and "and where" not in words,
                  f"{what}: while it records, the page says sound is being lost, and that the session will say how much, not where")
            check(any("went missing earlier" in w and "The session will say how much." in w for w in said),
                  f"{what}: and once that is over, that some went missing earlier, which the session will say")
            app, entry, rec, samples, rate = recorded(sid)
            capture = (entry.stream_info(rec["id"]) or {}).get("capture") or {}
            lost = recording_info_of(app, entry, rec).get("delivery") or {}
            print(f"       {what}: {samples.shape[1] / rate:.2f} s for {ran:.2f} s; the page's report: { {k: capture.get(k) for k in ('how', 'recordingMs', 'lostMs', 'filledMs', 'worstMinuteMs')} }")
            check(capture.get("how") == "graph" and 500 <= capture.get("lostMs", 0) < 0.01 * capture.get("recordingMs", 0),
                  f"{what}: what it lost is more than half a second and under a hundredth of the recording, which is the case to check ({capture.get('lostMs')} ms of {capture.get('recordingMs')} ms)")
            check(capture.get("worstMinuteMs", 0) >= 500, f"{what}: the page told the server the most it lost within a minute ({capture.get('worstMinuteMs')} ms)")
            check(lost.get("missing") is True and not lost.get("places"), f"{what}: the session knows it is missing part of its sound, with no places ({lost})")
            key = f"lost:{sid}:{rec['id']}"
            check(shows(f"!!document.querySelector('.notice[data-notice={json.dumps(key)}]')", 20) and notices_of_loss() == 1,
                  f"{what}: the session page says that sound is missing, in one notice for the recording ({key}): {tab.text('.notice[data-notice^=lost]')!r}")
            shot("13-session-sound-missing-long-meeting")

        def muted(on: bool) -> None:
            tab.js(f"window.__mic.dispatchEvent(new Event({'mute' if on else 'unmute'!r}))")

        def muted_test() -> None:
            """The microphone's test, its track said to be muted for MUTED_S: it says so
            meanwhile, and then that all of the sound has arrived, the muted time left out."""
            back()
            mode(False)
            tab.js(KEEP_MIC)
            tab.click("#rec-test")
            tab.wait("document.querySelector('.rec-status').textContent.includes('Microphone open')", what="the microphone to open for a test")
            check(shows("document.querySelector('#rec-check') && document.querySelector('#rec-check').textContent.includes('has arrived')", 15),
                  f"muted in the test: before, the test says all of the sound arrives: {tab.text('#rec-check')!r}")
            muted(True)
            time.sleep(1.5)
            during = tab.text("#rec-check")
            check("is muted" in during, f"muted in the test: meanwhile it says the microphone is muted: {during!r}")
            time.sleep(MUTED_S - 1.5)
            muted(False)
            after = []
            for _ in range(8):
                time.sleep(1.0)
                after.append(tab.text("#rec-check"))
            check(not any("missing" in a or "Not all" in a for a in after) and "has arrived" in after[-1] and "muted left out" in after[-1],
                  f"muted in the test: after, it doesn't say sound is missing, and says the muted time is left out: {sorted(set(after))!r}")
            tab.click("#rec-close")
            tab.wait("!!document.querySelector('#rec-test')", what="the microphone to close")

        def muted_recording() -> None:
            """The microphone alone recorded, its track said to be muted for MUTED_S from 5 s in
            (the fake microphone plays on, so the recording has its sound): the page says so
            meanwhile and nothing of loss after, the page's report counts the muted time in the
            recording's, and the session says nothing is missing."""
            what = f"the microphone said to be muted for {MUTED_S:g} s"
            tab.js(KEEP_MIC)
            tab.click("#rec-main")
            tab.wait("!!document.querySelector('.rec-status .badge.rec')", what=f"{what} to start recording")
            began = time.monotonic()
            time.sleep(5.0)
            muted(True)
            time.sleep(1.5)
            during = tab.text("#rec-loss")
            check("is muted" in during and "with silence in its place" in during, f"{what}: meanwhile the page says it is muted: {during!r}")
            time.sleep(MUTED_S - 1.5)
            muted(False)
            after = set()
            for _ in range(10):
                time.sleep(1.0)
                after.add(tab.text("#rec-loss"))
            check(not any(after), f"{what}: after, the page says nothing of sound lost: {sorted(after)!r}")
            tab.click("#rec-main")
            ran = time.monotonic() - began
            tab.wait("location.hash.startsWith('#/session/')", timeout=60, what=f"the session page after {what}")
            sid = tab.js("location.hash").split("/")[-1]
            app, entry, rec, samples, rate = recorded(sid)
            capture = (entry.stream_info(rec["id"]) or {}).get("capture") or {}
            lost = recording_info_of(app, entry, rec).get("delivery") or {}
            seconds = samples.shape[1] / rate
            print(f"       {what}: {seconds:.2f} s for {ran:.2f} s; the page's report: { {k: capture.get(k) for k in ('how', 'recordingMs', 'lostMs', 'filledMs', 'worstMinuteMs')} }")
            check(capture.get("how") == "track" and abs(capture.get("recordingMs", 0) / 1000 - seconds) < 1.0 and capture.get("lostMs", 1e9) < 500,
                  f"{what}: the page's report counts the muted time in the recording's, and nothing lost ({capture.get('recordingMs')} ms, the recording {seconds:.2f} s; lost {capture.get('lostMs')} ms)")
            loaded = shows("!!document.querySelector('#title')", 20)
            time.sleep(2.0)  # (its notices come with what the page loads next)
            check(not lost.get("missing") and loaded and notices_of_loss() == 0, f"{what}: the session doesn't say any of it is missing ({lost})")

        if linux and hold_up != "none":
            long_meeting()
        muted_test()
        muted_recording()
        check(not tab.problems, f"the page's script raised nothing in section 5 ({tab.problems})")
    finally:
        chrome.close()
        try:
            kill()
        except Exception:  # noqa: BLE001 - it is going away anyway
            pass
        shutil.rmtree(work, ignore_errors=True)
    print(f"\n{'FAILED: ' + '; '.join(failures) if failures else 'All of it came out right.'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
