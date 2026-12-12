"""A stand-in engine for tests: no models, deterministic output, optional delay or failure."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import numpy as np

from .. import audio as audio_io
from .base import SR, Cancelled, Engine, IsCancelled, Progress, Result
from .live import RerunLive
from .segmenter import Word

NUMBERS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
#: ``recognize`` hears one word in every half second.
WORD_S = 0.5


class FakeEngine(Engine):
    def __init__(self, model_id: str = "fake", name: str = "Fake model", device: str = "cpu",
                 delay_s: float = 0.0, fail: str | None = None, steps: int = 4):
        super().__init__(model_id, name, device)
        self.delay_s = delay_s
        self.fail = fail
        self.steps = steps
        self.calls: list[str] = []
        self.gate: threading.Event | None = None  # when set by a test, each run waits for it (or a cancel)

    def transcribe_file(self, path: str | Path, progress: Progress = lambda f, phase=None: None, cancelled: IsCancelled = lambda: False) -> Result:
        self.calls.append(str(path))
        duration_ms = audio_io.probe_duration_ms(path)
        if self.gate is not None:
            # As a real engine stops between two pieces of audio, a cancel stops the wait.
            until = time.monotonic() + 10
            while not self.gate.wait(0.02) and time.monotonic() < until:
                if cancelled():
                    raise Cancelled()
        for i in range(self.steps):
            if cancelled():
                raise Cancelled()
            time.sleep(self.delay_s / max(self.steps, 1))
            progress((i + 1) / self.steps)
        if self.fail:
            raise RuntimeError(self.fail)
        half = max(duration_ms // 2, 1)
        segments = [
            {"s": 0, "e": half, "t": f"First half by {self.id}."},
            {"s": half, "e": max(duration_ms, half + 1), "t": f"Second half by {self.id}."},
        ]
        return Result(segments=segments, duration_ms=duration_ms, device=self.device)

    def recognize(self, chunks: list[np.ndarray], offsets_s: list[float], progress: Progress, cancelled: IsCancelled) -> list[list[Word]]:
        """A word for every half second of each chunk, counting up as a sentence: "One two three."."""
        if self.fail:
            raise RuntimeError(self.fail)
        out = []
        for chunk, offset in zip(chunks, offsets_s):
            count = max(int(len(chunk) / SR / WORD_S), 1)
            words = [Word(NUMBERS[i % len(NUMBERS)], offset + i * WORD_S, offset + i * WORD_S + 0.4) for i in range(count)]
            words[0].text = words[0].text.capitalize()
            words[-1].text += "."
            out.append(words)
        return out


class EnergyDetector:
    """Stands in for the speech detector: a window is speech when it is loud enough, so a test's
    tone is a phrase and the silence after it ends one."""

    def __init__(self, level: float = 0.02):
        self.level = level

    def probabilities(self, windows: np.ndarray) -> np.ndarray:
        return (np.sqrt(np.mean(np.square(windows), axis=1)) >= self.level).astype(np.float32)


class FakeLive(RerunLive):
    """Live text for tests: the real phrase logic, hearing with ``EnergyDetector`` and
    recognizing with a ``FakeEngine`` (kept as ``engine``, so a test can make it fail)."""

    def __init__(self, live_id: str = "fake-live", name: str = "Fake live", **options):
        self.engine = FakeEngine(live_id, name)
        self.load_gate: threading.Event | None = None  # when set by a test, loading waits for it
        self.fail_load: str | None = None
        self.loads = 0
        super().__init__(live_id, name, make=lambda device: self.engine, detector=EnergyDetector, **options)

    def load(self, cancelled=lambda: False, waiting=None) -> None:
        if self.loaded:
            return
        if self.load_gate is not None:
            self.load_gate.wait(10)
        if self.fail_load:
            raise RuntimeError(self.fail_load)
        self.loads += 1
        super().load(cancelled, waiting)
