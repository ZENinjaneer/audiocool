"""Stand-ins for the finder of slides and the reader of their words, and a presentation drawn
for them, so that a test or a check gives a session slides without the real models.

``StandInFinder`` "finds" the slides it is told of, or one every so often across the whole of
a recording's kept picture, without looking at it; ``StandInWords`` "reads" the words of a
slide from its colour, or makes some up. Pass them to ``App(finder=..., read_slide=...)``, or
set ``app.finder`` and ``app.read_slide`` before the slides are looked for. ``presentation``
draws a screen recording of a meeting with slides shared: a strip of participants along the
top, the slide below, each slide a colour of its own with a line of words on it.
"""

from __future__ import annotations

import time

import numpy as np
from PIL import Image, ImageDraw

from audiocool_desktop import slides
from conftest import tone
from standins import write_meeting

SIZE = (640, 360)
#: Where the slide is in a frame ``presentation`` draws, as [x0, y0, x1, y1].
SLIDE_BOX = [80, 70, 560, 340]


class StandInFinder:
    """Gives the slides it was made with (in slides.find's shape), or else one every
    ``every_ms`` from the start of the kept copy to its end, each the whole picture (``box``
    None) or ``box``, the third of them shown again as the first. ``wait`` seconds go by before
    it answers, cancelled or not, for a test that stops it halfway; ``fail`` is raised."""

    method = "stand-in finder"

    def __init__(self, found: list[dict] | None = None, every_ms: int = 10_000, box: list[int] | None = None,
                 wait: float = 0.0, fail: Exception | None = None):
        self.found, self.every_ms, self.box, self.wait, self.fail = found, every_ms, box, wait, fail
        self.calls: list[tuple] = []

    def __call__(self, path, info, progress=lambda fraction, phase=None: None, cancelled=lambda: False) -> dict:
        self.calls.append((str(path), dict(info)))
        deadline = time.monotonic() + self.wait
        while time.monotonic() < deadline:
            if cancelled():
                raise slides.Cancelled()
            time.sleep(0.01)
        if self.fail is not None:
            raise self.fail
        frames = int(info.get("frames") or 0)
        found = self.found
        if found is None:
            length = frames * 1000 // int(info.get("fps") or 2)
            found = [{"t": t, "end": min(t + self.every_ms, length), "shot": min(t + self.every_ms // 2, max(length - 500, 0)),
                      "box": self.box, "again": 0 if k == 2 else None} for k, t in enumerate(range(0, length, self.every_ms))]
        progress(1.0)
        return {"at": int(time.time() * 1000), "method": self.method, "frames": frames, "stepMs": 500, "slides": [dict(s) for s in found]}


class StandInWords:
    """Reads a slide as the words given for the colour nearest its own (``words``: colour ->
    text), or else as "Slide N" and two more lines, N counting the slides read. ``fail`` is
    raised instead, as when the reader's models can't be loaded."""

    def __init__(self, words: dict[tuple, str] | None = None, fail: Exception | None = None):
        self.words, self.fail = words, fail
        self.calls = 0

    def __call__(self, picture: np.ndarray, reader) -> str:
        self.calls += 1
        if self.fail is not None:
            raise self.fail
        if not self.words:
            return f"Slide {self.calls}\nThe first point\nThe second point"
        colour = np.median(picture.reshape(-1, 3), axis=0)
        return min(self.words.items(), key=lambda kv: float(np.abs(np.array(kv[0]) - colour).sum()))[1]


def slide_frame(fill: tuple, words: str, size: tuple[int, int] = SIZE) -> np.ndarray:
    """A frame of a meeting with a slide shared: four participants' tiles along the top, the
    slide (``fill``, with ``words`` on it) below them."""
    image = Image.new("RGB", size, (24, 24, 28))
    draw = ImageDraw.Draw(image)
    for i in range(4):
        draw.rectangle((170 + i * 76, 8, 238 + i * 76, 60), fill=(70 + 10 * i, 60, 90))
    x0, y0, x1, y1 = SLIDE_BOX
    draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=fill)
    draw.text((x0 + 20, y0 + 20), words, fill=(255, 255, 255))
    return np.array(image)


def presentation(path, shown: list[tuple[float, tuple, str]], fps: int = 2):
    """A screen recording of a meeting in which each of ``shown`` (seconds, colour, words) is
    on the screen in turn, with a tone for its sound."""
    frames = []
    for seconds, fill, words in shown:
        frames += [slide_frame(fill, words)] * int(seconds * fps)
    return write_meeting(path, frames, fps, tone(len(frames) / fps, 300, 16_000))
