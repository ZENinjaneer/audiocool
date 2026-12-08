"""Stand-ins for the two models that work out who is who, and a meeting drawn for them.

``FakeReader`` reads names off a picture and ``FakeEmbedder`` makes voiceprints, without a model
or a download: the reader knows the names it may meet and how they look when drawn, and a
"voice" is a tone, told from another by its pitch. ``meeting_frame`` draws a video call as a
screen recorder would capture it: tiles in a grid on a dark background, a name at the bottom left
of each, a light-blue outline round the tile of whoever is speaking.
"""

from __future__ import annotations

from fractions import Fraction

import av
import numpy as np
from PIL import Image, ImageDraw

from audiocool_desktop import audio
from audiocool_desktop.engines.base import Result
from audiocool_desktop.engines.fake import FakeEngine
from audiocool_desktop.screenread import Line

BACKGROUND = (18, 18, 18)
OUTLINE = (168, 199, 250)
#: What is behind each tile's participant: a flat colour, not bright, so the white names stand out.
FILLS = [(96, 72, 60), (20, 12, 70), (70, 96, 84), (84, 60, 96), (60, 84, 110), (100, 90, 50), (50, 100, 100), (110, 60, 60)]
SIZE = (640, 360)


def _drawn(text: str) -> np.ndarray:
    """Where a text has ink when it is drawn as ``meeting_frame`` draws names, cut to the ink."""
    image = Image.new("L", (12 * len(text) + 8, 24), 0)
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"  # whole pixels, as meeting_frame draws them
    draw.text((2, 2), text, fill=255)
    ink = np.asarray(image) > 128
    rows, cols = np.flatnonzero(ink.any(axis=1)), np.flatnonzero(ink.any(axis=0))
    return ink[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]


class FakeReader:
    """Reads the names it was told about: a line of light text is the name whose drawing it
    looks most like (so it also "reads" through the blur of a compressed video)."""

    name = "stand-in reader"

    def __init__(self, names: list[str] = ()):
        self.shapes = {name: _drawn(name) for name in names}
        self.calls = 0

    def read(self, picture: np.ndarray) -> list[Line]:
        self.calls += 1
        light = (picture >= 150).all(axis=2)
        lines = []
        rows = np.flatnonzero(light.any(axis=1))
        for band in np.split(rows, np.flatnonzero(np.diff(rows) > 1) + 1) if len(rows) else []:
            top, bottom = int(band[0]), int(band[-1]) + 1
            cols = np.flatnonzero(light[top:bottom].any(axis=0))
            for run in np.split(cols, np.flatnonzero(np.diff(cols) > 12) + 1):
                left, right = int(run[0]), int(run[-1]) + 1
                text, score = self._name(light[top:bottom, left:right])
                if text:
                    lines.append(Line(text, score, (left, top, right, bottom)))
        return lines

    def _name(self, ink: np.ndarray) -> tuple[str | None, float]:
        best, most = None, 0.0
        for name, shape in self.shapes.items():
            if abs(shape.shape[0] - ink.shape[0]) > 3 or abs(shape.shape[1] - ink.shape[1]) > 4:
                continue
            height, width = max(shape.shape[0], ink.shape[0]), max(shape.shape[1], ink.shape[1])
            a, b = np.zeros((height, width), bool), np.zeros((height, width), bool)
            a[:shape.shape[0], :shape.shape[1]] = shape
            b[:ink.shape[0], :ink.shape[1]] = ink
            alike = (a & b).sum() / max((a | b).sum(), 1)
            if alike > most:
                best, most = name, float(alike)
        return (best, round(0.5 + most / 2, 3)) if most >= 0.35 else (None, 0.0)


class FakeEmbedder:
    """A voiceprint that is the sound's spectrum in coarse bands: two tones of one pitch give
    the same print, tones of different pitches prints at right angles."""

    model = "stand-in-voiceprints"
    sha256 = "0" * 64

    def __init__(self) -> None:
        self.calls = 0

    def embed(self, samples: np.ndarray) -> np.ndarray | None:
        self.calls += 1
        if len(samples) < 1600:
            return None
        spectrum = np.abs(np.fft.rfft(samples[:len(samples) // 1600 * 1600].reshape(-1, 1600) * np.hanning(1600), axis=1)).mean(axis=0)
        bands = spectrum[:320].reshape(32, 10).sum(axis=1)  # 100 Hz each, up to 3.2 kHz
        return bands.astype(np.float32)


class WordsEngine(FakeEngine):
    """A model that writes the words and doesn't say who spoke them: a word every second
    ("w0 w1 w2 ..."), in lines of ten seconds with word timing, as Qwen3-ASR's are. ``spoken``
    limits the words to stretches ``(start ms, end ms)``: the rest is silence."""

    def __init__(self, model_id: str = "fake-best", name: str = "Fake best", spoken: list[tuple[int, int]] | None = None):
        super().__init__(model_id, name)
        self.spoken = spoken

    def transcribe_file(self, path, progress=lambda f, phase=None: None, cancelled=lambda: False) -> Result:
        self.calls.append(str(path))
        duration = audio.probe_duration_ms(path)
        said = [at for at in range(0, duration - 999, 1000) if self.spoken is None or any(a <= at < b for a, b in self.spoken)]
        segments = []
        for at in said:
            if segments and at - segments[-1]["s"] < 10_000 and at - (segments[-1]["s"] + segments[-1]["w"][-1]) == 1000:
                line = segments[-1]
                line["t"] += f" w{at // 1000}"
                line["w"].append(at - line["s"])
                line["we"].append(at - line["s"] + 800)
                line["e"] = at + 800
            else:
                segments.append({"s": at, "e": at + 800, "t": f"w{at // 1000}", "w": [0], "we": [800]})
        return Result(segments=segments, duration_ms=duration, device=self.device)


class TalkersEngine(FakeEngine):
    """A model that tells voices apart: it "hears" the stretches it was told, ``(start ms,
    end ms, voice)``, each a line of its own with its voice. (What it writes is beside the
    point: it is run for its speaker turns.)"""

    speakers = True

    def __init__(self, model_id: str = "talkers", name: str = "Talkers", heard: list[tuple[int, int, int]] = ()):
        super().__init__(model_id, name)
        self.heard = list(heard)

    def transcribe_file(self, path, progress=lambda f, phase=None: None, cancelled=lambda: False) -> Result:
        self.calls.append(str(path))
        if self.fail:
            raise RuntimeError(self.fail)
        heard = sorted(self.heard)
        return Result(segments=[{"s": s, "e": e, "t": f"voice {v} speaking"} for s, e, v in heard], duration_ms=audio.probe_duration_ms(path),
                      device=self.device, line_voices=[v for _, _, v in heard] if heard else None)


def tile_boxes(count: int, size: tuple[int, int] = SIZE, columns: int = 3, right: int = 0) -> list[tuple[int, int, int, int]]:
    """Where ``count`` tiles of a grid are, as (x0, y0, x1, y1): ``columns`` across, a gap of 6
    between them, a margin all round. ``right`` leaves room at the right, as an open side panel does."""
    width, height = size
    rows = -(-count // columns)
    left, top, gap = 8, 30, 6
    w = (width - right - 2 * left - (columns - 1) * gap) // columns
    h = (height - top - 24 - (rows - 1) * gap) // rows
    return [(left + (i % columns) * (w + gap), top + (i // columns) * (h + gap), left + (i % columns) * (w + gap) + w,
             top + (i // columns) * (h + gap) + h) for i in range(count)]


def meeting_frame(names: list[str], speaking: str | list[str] | None = None, size: tuple[int, int] = SIZE, columns: int = 3,
                  right: int = 0, cover: str | None = None) -> np.ndarray:
    """A frame of a video call: a tile for each name, the tiles of those ``speaking`` outlined.
    ``cover`` puts a pop-up over the end of that name's label."""
    image = Image.new("RGB", size, BACKGROUND)
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"  # letters of whole pixels: they look the same on every background
    draw.text((10, 8), "4:22 PM | abc-defg-hij", fill=(200, 200, 200))
    marked = [speaking] if isinstance(speaking, str) else list(speaking or [])
    for i, (name, (x0, y0, x1, y1)) in enumerate(zip(names, tile_boxes(len(names), size, columns, right))):
        draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=FILLS[i % len(FILLS)])
        draw.ellipse(((x0 + x1) // 2 - 22, (y0 + y1) // 2 - 30, (x0 + x1) // 2 + 22, (y0 + y1) // 2 + 14), fill=tuple(c + 40 for c in FILLS[i % len(FILLS)]))
        if name in marked:
            draw.rectangle((x0, y0, x1 - 1, y1 - 1), outline=OUTLINE, width=3)
        draw.text((x0 + 10, y1 - 20), name, fill=(255, 255, 255))
        if name == cover:
            draw.rectangle((x0 + 46, y1 - 24, x0 + 150, y1 - 6), fill=(60, 60, 64))
    return np.array(image)


def write_meeting(path, frames: list[np.ndarray], fps: int, sound: np.ndarray, rate: int = 16_000, at: list[int] | None = None):
    """A screen recording: ``frames`` at ``fps`` with mono ``sound``, as H.264 and AAC in MP4.
    ``at`` gives each frame's place in time, counted in frames, for a capture that stood still."""
    height, width, _ = frames[0].shape
    with av.open(str(path), "w") as out:
        picture = out.add_stream("libx264", rate=fps)
        picture.width, picture.height, picture.pix_fmt = width, height, "yuv420p"
        picture.options = {"preset": "ultrafast", "crf": "20"}
        audio = out.add_stream("aac", rate=rate)
        audio.layout = "mono"
        for i, frame in enumerate(frames):
            image = av.VideoFrame.from_ndarray(np.ascontiguousarray(frame), format="rgb24")
            image.pts, image.time_base = at[i] if at else i, Fraction(1, fps)
            for packet in picture.encode(image):
                out.mux(packet)
        for packet in picture.encode(None):
            out.mux(packet)
        data = np.asarray(sound, np.float32).reshape(1, -1)
        for i in range(0, data.shape[1], 16_384):
            block = av.AudioFrame.from_ndarray(np.ascontiguousarray(data[:, i:i + 16_384]), format="fltp", layout="mono")
            block.sample_rate, block.pts = rate, i
            for packet in audio.encode(block):
                out.mux(packet)
        for packet in audio.encode(None):
            out.mux(packet)
    return path
