"""Finds the places where a recording's sound was spliced: where a piece of it is missing and
what came after was joined straight on to what came before.

    .venv/bin/python tools/find_splices.py recording.m4a [--json out.json] [--list 20] [--window 5]

Any file PyAV can decode will do (.m4a, .aac, .wav, a video's sound). The sound is taken at its
own rate, every channel apart.

A missing piece leaves a jump in the waveform where the two sides meet. Speech and music are
smooth below a few kHz, so the waveform is low-passed (3 kHz) and at every sample the change of
its slope (the second difference, which a jump makes large and a smooth wave keeps small) is
compared with the usual change around it (the median over the 10 ms blocks on either side):
one many times the usual, where there is sound to speak of, is a splice. Speech has sharp edges
of its own that pass that test now and then.
Pieces that go missing because a buffer was thrown away go missing whole, so their splices fall
on a grid of the buffer's size (480 samples, 10 ms at 48 kHz, is a capture buffer; 128 is a
Web Audio render quantum). For each period the tool measures how much the splices gather on such
a grid, from 0 (anywhere) to 1 (all of them on it), and names the largest period on which they
gather; splices that are only speech's own sharp edges gather on none.

What it reports: how many splices, how many a minute, when the first one came, how many in each
few seconds (``--window``), the first few (``--list``) with the size of each jump, and the grid.
It can't say how much was missing at each place, only where the joins are.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
from scipy import signal

#: The waveform is looked at below this (Hz): speech has most of its energy there and moves
#: smoothly; above it the steps of fricatives and noise are large of themselves.
CUTOFF_HZ = 3000.0
#: The usual change of slope is measured over blocks this long (s), its own and those either side.
BLOCK_S = 0.010
#: A change of slope this many times the usual one is a splice. Chosen by reasoning: a join at a
#: random point of a tone or a vowel jumps by about the waveform's own size, which, low-passed,
#: bends it tens of times more than the wave itself does; and looked at on public-domain speech
#: cut on purpose (docs/evaluation/recording.md, "Every sample from the Record page"), where
#: lower ratios mostly add speech's own edges and higher ones miss most joins.
RATIO = 8.0
#: Blocks quieter than this, or beside one that is (low-passed RMS, full scale 1), are passed
#: over: about -50 dBFS, where a click can hardly be heard and the changes are mostly noise. A
#: join is of sound to sound, so where sound starts or stops, one side is quiet and nothing is found.
FLOOR = 0.003
#: One splice's jump spreads over a few samples once low-passed: of the samples above the ratio
#: within this many of each other, the largest is the splice.
SPREAD = 32
#: The periods (samples) tried for a grid, and the buffer sizes always named in the report.
PERIODS = range(32, 4097)
NAMED = (128, 256, 441, 480, 512, 882, 960, 1024, 2048)
#: A grid is called one where the splices gather on it this much or more, there are this many
#: splices, and n times the gathering squared is at least GRID_Z. Chosen by reasoning: n places
#: at random gather about 1/sqrt(n) on any one period, and the chance that they gather g on it is
#: about exp(-n g^2) (Rayleigh's test); with some four thousand periods tried, 16 makes a grid
#: found in places at random a chance of about one in two thousand.
GRID_GATHER, GRID_SPLICES, GRID_Z = 0.5, 20, 16.0


@dataclass
class Splice:
    sample: int  # where the join is, in samples from the start (within a few samples)
    seconds: float
    ratio: float  # the jump, in usual changes of slope, in the channel where it is largest
    channels: list[int]  # the channels in which it shows
    same_sign: bool  # whether it jumps the same way in all of those (a join of all channels at once)


@dataclass
class Report:
    rate: int
    channels: int
    seconds: float
    splices: int
    per_minute: float
    first_s: float | None
    both_channels: int  # splices that show in every channel, jumping the same way
    grid: int | None  # the largest period on which the splices gather, if any
    gather: float  # how much they gather on it (0..1)
    named: dict[int, float]  # how much they gather on each usual buffer size
    windows: list[int] = field(default_factory=list)  # splices in each window of --window seconds
    listed: list[Splice] = field(default_factory=list)


class SpliceFinder:
    """Takes the sound a piece at a time (``feed``: channels by samples, floats in -1..1), so
    that a long recording needn't be held whole, and keeps where the splices are."""

    def __init__(self, rate: int, channels: int, ratio: float = RATIO, floor: float = FLOOR, cutoff_hz: float = CUTOFF_HZ):
        self.rate, self.nch, self.ratio, self.floor = rate, channels, ratio, floor
        self.block = max(int(round(rate * BLOCK_S)), 16)
        self.sos = signal.butter(4, min(cutoff_hz, rate * 0.45), fs=rate, output="sos")
        self.zi = np.zeros((self.sos.shape[0], channels, 2))
        # How many samples after a jump its bend is largest, once low-passed: the places found are
        # moved back by that much.
        step = signal.sosfilt(self.sos, np.r_[np.zeros(64), np.ones(256)])
        self.delay = int(np.argmax(np.abs(np.diff(step, n=2)))) + 2 - 64
        self.last = np.zeros((channels, 2))  # the last two low-passed samples, for the next piece's first changes
        self.steps = np.zeros((channels, 0))  # changes of slope not yet looked at (the last two blocks wait for the next)
        self.level = np.zeros((channels, 0))
        self.start = 0  # the sample the first of ``steps`` belongs to
        self.total = 0
        self.found: list[tuple[int, int, float, float]] = []  # (sample, channel, ratio, signed step)

    def feed(self, x: np.ndarray) -> None:
        x = np.asarray(x, dtype=np.float64)
        if x.ndim == 1:
            x = x[None, :]
        if x.shape[1] == 0:
            return
        y, self.zi = signal.sosfilt(self.sos, x, axis=1, zi=self.zi)
        steps = np.diff(np.concatenate([self.last, y], axis=1), n=2, axis=1)
        if self.total == 0:
            steps[:, :2] = 0.0  # (the first two samples have no slope before them)
        self.last = np.concatenate([self.last, y], axis=1)[:, -2:]
        self.total += x.shape[1]
        self.steps = np.concatenate([self.steps, steps], axis=1)
        self.level = np.concatenate([self.level, y], axis=1)
        self._look(final=False)

    def _look(self, final: bool) -> None:
        """Looks for splices in the blocks whose neighbours have come: each block's usual change is
        the median of its own and of the blocks either side. Until the end, the last whole block
        waits for the next, and the one before it is kept for its sake."""
        b, length = self.block, self.steps.shape[1]
        whole = length // b
        if not final and whole < 3:
            return
        n = length if final else whole * b
        k = -(-n // b)  # blocks, a short one at the end included
        med, rms = np.zeros((self.nch, k)), np.zeros((self.nch, k))
        if n // b:
            m = n // b * b
            med[:, :n // b] = np.median(np.abs(self.steps[:, :m]).reshape(self.nch, -1, b), axis=2)
            rms[:, :n // b] = np.sqrt(np.mean(self.level[:, :m].reshape(self.nch, -1, b) ** 2, axis=2))
        if n % b:
            med[:, -1] = np.median(np.abs(self.steps[:, n // b * b:n]), axis=1)
            rms[:, -1] = np.sqrt(np.mean(self.level[:, n // b * b:n] ** 2, axis=1))
        padded = np.pad(med, ((0, 0), (1, 1)), mode="edge")
        usual = np.median(np.stack([padded[:, :-2], padded[:, 1:-1], padded[:, 2:]]), axis=0)
        padded = np.pad(rms, ((0, 0), (1, 1)), mode="edge")
        # A join is of sound to sound: where the sound stops or starts, one side is quiet.
        loud = np.minimum(np.minimum(padded[:, :-2], padded[:, 1:-1]), padded[:, 2:])
        # (The first block kept was looked at last time; at the very start, the filter settles for two.)
        first = 1 if self.start > 0 else 2
        last = k if final else whole - 1  # blocks first..last-1 are looked at now
        lo, hi = first * b, min(last * b, n)
        idx = np.minimum(np.arange(n) // b, k - 1)
        for c in range(self.nch):
            scale, steps = usual[c][idx], self.steps[c, :n]
            ok = (loud[c][idx] >= self.floor) & (scale > 0)
            ratio = np.zeros(n)
            ratio[ok] = np.abs(steps[ok]) / scale[ok]
            for i in np.nonzero(ratio[lo:hi] > self.ratio)[0] + lo:
                a0, a1 = max(i - SPREAD, 0), min(i + SPREAD + 1, n)
                if ratio[i] >= ratio[a0:a1].max():
                    self.found.append((max(self.start + int(i) - self.delay, 0), c, float(ratio[i]), float(steps[i])))
        cut = length if final else (whole - 2) * b
        self.steps, self.level = self.steps[:, cut:], self.level[:, cut:]
        self.start += cut

    def finish(self, window_s: float = 5.0, listed: int = 20) -> Report:
        self._look(final=True)
        splices = merge(self.found, self.nch)
        for s in splices:
            s.seconds = round(s.sample / self.rate, 4)
        seconds = self.total / self.rate if self.rate else 0.0
        positions = np.array([s.sample for s in splices], dtype=np.int64)
        grid, gather = best_grid(positions)
        windows = []
        if window_s > 0 and seconds > 0:
            edges = np.arange(0, seconds + window_s, window_s)
            windows = np.histogram([s.seconds for s in splices], bins=edges)[0].astype(int).tolist()
        return Report(
            rate=self.rate, channels=self.nch, seconds=round(seconds, 3), splices=len(splices),
            per_minute=round(len(splices) / seconds * 60, 2) if seconds else 0.0,
            first_s=splices[0].seconds if splices else None,
            both_channels=sum(1 for s in splices if len(s.channels) == self.nch and s.same_sign) if self.nch > 1 else len(splices),
            grid=grid, gather=round(gather, 3), named={p: round(gathering(positions, p), 3) for p in NAMED},
            windows=windows, listed=splices[:listed],
        )


def merge(found: list[tuple[int, int, float, float]], nch: int) -> list[Splice]:
    """One splice for the hits of the channels at (nearly) the same sample."""
    found = sorted(found)
    out: list[Splice] = []
    i = 0
    while i < len(found):
        j = i
        while j + 1 < len(found) and found[j + 1][0] - found[i][0] <= SPREAD // 2:
            j += 1
        group = found[i:j + 1]
        top = max(group, key=lambda h: h[2])
        signs = {np.sign(h[3]) for h in group}
        out.append(Splice(sample=top[0], seconds=0.0, ratio=round(top[2], 1), channels=sorted({h[1] for h in group}), same_sign=len(signs) == 1))
        i = j + 1
    return out


def gathering(positions: np.ndarray, period: int) -> float:
    """How much the positions gather on a grid of ``period`` samples, whatever its phase: the
    length of the mean of their phases on it, 0 (spread evenly) to 1 (all on the grid)."""
    if len(positions) == 0:
        return 0.0
    return float(np.abs(np.mean(np.exp(2j * np.pi * (positions % period) / period))))


def best_grid(positions: np.ndarray) -> tuple[int | None, float]:
    """The largest period on which the splices gather (``GRID_GATHER``) nearly as much as on
    any: a grid of 480 is a grid of 240 and of 160 as well, and the buffer is the largest."""
    if len(positions) < GRID_SPLICES:
        return None, 0.0
    if len(positions) > 5000:  # plenty to tell a grid by, and quick
        positions = np.random.default_rng(0).choice(positions, 5000, replace=False)
    periods = np.array(PERIODS)
    scores = np.array([gathering(positions, int(p)) for p in periods])
    top = scores.max()
    least = max(GRID_GATHER, float(np.sqrt(GRID_Z / len(positions))))
    if top < least:
        return None, float(top)
    near = np.nonzero(scores >= max(least, 0.85 * top))[0]
    best = int(near[-1])
    return int(periods[best]), float(scores[best])


def find_splices(samples: np.ndarray, rate: int, window_s: float = 5.0, listed: int = 20, **options) -> Report:
    """The splices of sound held whole: ``samples`` is channels by samples (or one channel), floats in -1..1."""
    samples = np.asarray(samples, dtype=np.float64)
    if samples.ndim == 1:
        samples = samples[None, :]
    finder = SpliceFinder(rate, samples.shape[0], **options)
    step = rate * 10
    for at in range(0, samples.shape[1], step):
        finder.feed(samples[:, at:at + step])
    return finder.finish(window_s, listed)


def find_splices_in_file(path: Path, window_s: float = 5.0, listed: int = 20, **options) -> Report:
    import av

    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        rate = stream.codec_context.sample_rate
        finder: SpliceFinder | None = None
        held: list[np.ndarray] = []
        size = 0
        for frame in container.decode(stream):
            a = frame.to_ndarray()
            if a.dtype.kind == "i":
                a = a.astype(np.float64) / float(np.iinfo(a.dtype).max + 1)
            if not frame.format.is_planar:  # packed: one row of interleaved channels
                a = a.reshape(-1, len(frame.layout.channels)).T
            if finder is None:
                finder = SpliceFinder(rate, a.shape[0], **options)
            held.append(a)
            size += a.shape[1]
            if size >= rate * 10:
                finder.feed(np.concatenate(held, axis=1))
                held, size = [], 0
        if finder is None:
            raise ValueError(f"{path} has no sound")
        if held:
            finder.feed(np.concatenate(held, axis=1))
    return finder.finish(window_s, listed)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("audio", type=Path, help="the recording to look at")
    p.add_argument("--json", type=Path, help="write the report here as JSON too")
    p.add_argument("--list", type=int, default=20, help="how many splices to list (default 20)")
    p.add_argument("--window", type=float, default=5.0, help="count the splices in windows this long, in seconds (default 5; 0: don't)")
    p.add_argument("--ratio", type=float, default=RATIO, help=f"a change of slope this many times the usual one is a splice (default {RATIO:g})")
    args = p.parse_args()
    report = find_splices_in_file(args.audio, args.window, args.list, ratio=args.ratio)
    print(f"{args.audio.name}: {report.seconds:.1f} s, {report.rate} Hz, {report.channels} channel(s)")
    print(f"  splices: {report.splices} ({report.per_minute:g} a minute)"
          + (f", the first at {report.first_s:.2f} s" if report.first_s is not None else ""))
    if report.channels > 1:
        print(f"  in every channel at once, the same way: {report.both_channels}")
    if report.grid:
        print(f"  they gather on a grid of {report.grid} samples ({report.grid / report.rate * 1000:.2f} ms): {report.gather:.2f} (1: all of them on it)")
    else:
        print(f"  they gather on no grid (at most {report.gather:.2f})" if report.splices >= GRID_SPLICES else "  too few to look for a grid")
    print("  on the usual buffer sizes: " + ", ".join(f"{k}: {v:.2f}" for k, v in report.named.items()))
    if report.windows:
        print(f"  in each {args.window:g} s: " + " ".join(str(n) for n in report.windows))
    for s in report.listed:
        print(f"    {s.seconds:10.4f} s  sample {s.sample:>10}  {s.ratio:6.1f}x  channels {','.join(map(str, s.channels))}{'' if s.same_sign else ' (opposite ways)'}")
    if args.json:
        args.json.write_text(json.dumps(asdict(report), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
