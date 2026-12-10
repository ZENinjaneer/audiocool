"""Meetings with something shared, drawn frame by frame, for the slide finder (``slides.py``):
its tests and its measuring tool (``tools/slides_check.py``).

A ``Meeting`` is a screen recording put together a stretch at a time: a meeting app's window
(a toolbar with a clock, the participants' tiles in a strip, a column or a grid) and, when
something is shared, a slide fitted into the rest with bars beside it, as the apps show it. The
tiles are cameras (a head that never holds still, and the sensor's noise), a camera on an empty
room that hardly moves, still circles with initials, and a still logo. The slides are invented:
a title, a few lines of made-up words, a shape, a footer. Over them can go a pointer, a pop-up,
a video playing in part of the slide, lines appearing one after another.

``truth`` says what a finder should find: for each slide shown, when it was shown, which slide
it was, and where it was drawn. ``write`` encodes the frames through the copy's own writer
(``screen._write``), so a test sees the compression a real copy has.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from audiocool_desktop import screen

FPS = screen.FPS
WINDOW = (36, 36, 40)
BAR = (47, 47, 52)
WORDS = ("plan", "budget", "river", "lantern", "orbit", "harvest", "signal", "copper", "meadow", "engine", "atlas",
         "quartz", "summit", "harbor", "pixel", "garden", "falcon", "beacon", "timber", "cobalt", "delta", "ember")
TITLES = ("Where we are", "Three ideas", "The road ahead", "What we learned", "Numbers so far", "Next quarter",
          "Open questions", "A small test", "Who does what", "Risks", "Thank you", "Field notes", "The timeline",
          "Two options", "Summary")
INITIALS = ("AL", "GH", "AT", "ED", "BL", "KJ", "MC", "RF")


@lru_cache(maxsize=16)
def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.load_default(size=size)


def deck_slide(index: int, width: int, height: int, theme: str = "dark", lines: int | None = None) -> np.ndarray:
    """Slide ``index`` of an invented deck at ``width`` x ``height``: a title, up to five lines
    of words (``lines`` of them, for a slide that is building), a shape and a footer. ``theme``
    "dark" is navy on a dark gradient, as many decks are; "light" is black on white. It is drawn
    at one size and scaled to the one asked for, as a meeting app scales what is shared."""
    return _scaled(index, width, height, theme, lines).copy()


#: The size slides are drawn at before they are scaled.
DRAWN = (960, 540)


@lru_cache(maxsize=256)
def _scaled(index: int, width: int, height: int, theme: str, lines: int | None) -> np.ndarray:
    drawn = _slide(index, *DRAWN, theme, lines)
    return np.asarray(Image.fromarray(drawn).resize((width, height), Image.LANCZOS))


@lru_cache(maxsize=256)
def _slide(index: int, width: int, height: int, theme: str, lines: int | None) -> np.ndarray:
    rng = np.random.default_rng(1000 + index)
    if theme == "dark":
        top, bottom, ink, accent = np.array([14, 20, 38]), np.array([10, 26, 64]), (226, 230, 240), (240, 196, 60)
    else:
        top, bottom, ink, accent = np.array([250, 250, 248]), np.array([236, 238, 244]), (24, 24, 30), (30, 90, 200)
    ramp = np.linspace(0, 1, height)[:, None, None]
    picture = np.broadcast_to((top + (bottom - top) * ramp).astype(np.uint8), (height, width, 3))
    image = Image.fromarray(np.ascontiguousarray(picture))
    draw = ImageDraw.Draw(image)
    unit = height / 20
    draw.text((unit * 1.5, unit * 1.2), TITLES[index % len(TITLES)] + ("" if index < len(TITLES) else f" {index}"),
              fill=ink, font=font(max(int(unit * 1.6), 8)))
    count = int(rng.integers(3, 6))
    for line in range(count if lines is None else min(lines, count)):
        words = " ".join(WORDS[int(w)] for w in rng.integers(0, len(WORDS), int(rng.integers(3, 7))))
        y = unit * (5 + 2.2 * line)
        draw.ellipse((unit * 1.6, y + unit * 0.35, unit * 2.1, y + unit * 0.85), fill=accent)
        draw.text((unit * 2.6, y), words, fill=ink, font=font(max(int(unit * 0.95), 7)))
    shape = int(rng.integers(0, 3))
    x0, y0 = width * 0.62, height * (0.3 + 0.15 * rng.random())
    box = (x0, y0, x0 + width * 0.28, y0 + height * 0.35)
    colour = tuple(int(c) for c in rng.integers(60, 230, 3))
    if shape == 0:
        draw.rectangle(box, fill=colour)
    elif shape == 1:
        draw.ellipse(box, fill=colour)
    else:
        draw.polygon([(box[0], box[3]), ((box[0] + box[2]) / 2, box[1]), (box[2], box[3])], fill=colour)
    draw.text((width * 0.36, height - unit * 1.3), "An invented company, drawn for tests", fill=tuple(c // 2 + 40 for c in ink),
              font=font(max(int(unit * 0.6), 6)))
    return np.asarray(image)


def page(width: int, length: int) -> np.ndarray:
    """A long document (black words on white), ``length`` pixels from top to bottom, to scroll."""
    rng = np.random.default_rng(7)
    image = Image.new("RGB", (width, length), (252, 252, 250))
    draw = ImageDraw.Draw(image)
    size = max(width // 40, 8)
    y = size
    while y < length - size:
        if rng.random() < 0.12:
            draw.rectangle((size, y, width * 0.6, y + size * 4), fill=tuple(int(c) for c in rng.integers(80, 200, 3)))
            y += size * 5
            continue
        words = " ".join(WORDS[int(w)] for w in rng.integers(0, len(WORDS), int(rng.integers(5, 11))))
        draw.text((size, y), words, fill=(20, 20, 20), font=font(size))
        y += int(size * 1.6)
    return np.asarray(image)


# ---------------------------------------------------------------------------------------------
# Tiles


def tile(kind: str, index: int, k: int, width: int, height: int) -> np.ndarray:
    """A participant's tile at frame ``k``: "camera" (a head that moves, and noise), "room" (a
    camera on a nearly still room), "avatar" (initials in a circle) or "logo" (a still mark)."""
    if kind in ("avatar", "logo"):
        return _still_tile(kind, index, width, height).copy()
    rng = np.random.default_rng(index * 100_003 + k)
    picture = _room(index, width, height).astype(np.int16)
    if kind == "camera":
        image = Image.fromarray(picture.astype(np.uint8))
        draw = ImageDraw.Draw(image)
        sway = np.sin(k / 3 + index) * width * 0.06 + rng.normal(0, width * 0.015)
        nod = np.cos(k / 4 + index) * height * 0.04 + rng.normal(0, height * 0.015)
        cx, cy = width / 2 + sway, height * 0.45 + nod
        r = min(width, height) * 0.22
        draw.ellipse((cx - r, cy + r * 0.9, cx + r * 1.9 - r * 0.9, cy + r * 3), fill=(60 + index * 20 % 120, 70, 110))
        draw.ellipse((cx - r * 0.75, cy - r, cx + r * 0.75, cy + r), fill=(205, 160, 130))
        picture = np.asarray(image).astype(np.int16) + rng.normal(0, 4, (height, width, 1)).astype(np.int16)
    else:
        picture += rng.normal(0, 1.5, (height, width, 1)).astype(np.int16)
        if (k // 9) % 5 == 0:  # somebody in the room shifts in their seat now and then
            x = int(width * (0.3 + 0.02 * ((k // 3) % 3)))
            picture[int(height * 0.5):int(height * 0.8), x:x + width // 10] = (90, 60, 50)
    return np.clip(picture, 0, 255).astype(np.uint8)


@lru_cache(maxsize=64)
def _room(index: int, width: int, height: int) -> np.ndarray:
    rng = np.random.default_rng(500 + index)
    image = Image.new("RGB", (width, height), tuple(int(c) for c in rng.integers(90, 170, 3)))
    draw = ImageDraw.Draw(image)
    for _ in range(6):
        x0, y0 = rng.integers(0, width), rng.integers(0, height)
        draw.rectangle((x0, y0, x0 + rng.integers(width // 8, width // 2), y0 + rng.integers(height // 8, height // 2)),
                       fill=tuple(int(c) for c in rng.integers(40, 220, 3)))
    return np.asarray(image)


@lru_cache(maxsize=64)
def _still_tile(kind: str, index: int, width: int, height: int) -> np.ndarray:
    image = Image.new("RGB", (width, height), (58, 58, 64) if kind == "avatar" else (20, 10, 70))
    draw = ImageDraw.Draw(image)
    r = min(width, height) * 0.28
    cx, cy = width / 2, height / 2
    if kind == "avatar":
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(180, 200, 230))
        draw.text((cx, cy), INITIALS[index % len(INITIALS)], fill=(30, 40, 70), font=font(max(int(r * 0.8), 7)), anchor="mm")
    else:
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(190, 60, 230), width=max(int(r / 5), 2))
        draw.rectangle((cx - r / 4, cy - r / 3, cx + r / 4, cy + r / 3), fill=(230, 230, 250))
    return np.asarray(image)


# ---------------------------------------------------------------------------------------------
# A meeting


@dataclass
class Shown:
    """A slide a finder should find: from ``t`` to ``end`` (ms), slide ``slide`` of the deck,
    drawn in ``box`` (x0, y0, x1, y1)."""

    t: int
    end: int
    slide: int
    box: tuple[int, int, int, int]


@dataclass
class Meeting:
    """A screen recording of a meeting, made a stretch at a time with ``show``."""

    size: tuple[int, int] = (640, 360)
    tiles: tuple[str, ...] = ("camera", "avatar", "camera", "avatar", "avatar", "logo")
    theme: str = "dark"
    frames: list = field(default_factory=list)
    truth: list = field(default_factory=list)
    app: bool = True  # draw a meeting app; False: the picture is the slide and nothing else
    bars: tuple[int, int, int] = BAR  # the colour beside the slide

    @property
    def k(self) -> int:
        return len(self.frames)

    def layout(self, layout: str, shared: bool) -> tuple[tuple[int, int, int, int] | None, tuple | None, list]:
        """Where the slide goes, the area it is fitted into (bars beside it) and where the
        tiles go, in ``layout``: "strip" (tiles in a row under the toolbar), "column" (tiles
        down the right), "panel" (a strip, and a side panel open at the right) or "grid" (tiles
        only, nothing shared)."""
        width, height = self.size
        if not self.app:
            return ((0, 0, width, height), (0, 0, width, height), []) if shared else (None, None, [])
        bar = height // 15
        count = len(self.tiles)
        if layout == "grid" or not shared:
            columns = 3
            rows = -(-count // columns)
            gap = 6
            w = (width - 2 * gap - (columns - 1) * gap) // columns
            h = (height - bar - 2 * gap - (rows - 1) * gap) // rows
            tiles = [(gap + (i % columns) * (w + gap), bar + gap + (i // columns) * (h + gap)) for i in range(count)]
            return None, None, [(x, y, x + w, y + h) for x, y in tiles]
        if layout in ("strip", "panel"):
            h = height // 7
            w = h * 16 // 10
            tiles = [(8 + i * (w + 4), bar + 4, 8 + i * (w + 4) + w, bar + 4 + h) for i in range(count)]
            area = (0, bar + h + 10, width - (width // 4 if layout == "panel" else 0), height)
        else:  # column
            w = width // 7
            h = min(w * 10 // 16, (height - bar - 12) // count - 4)
            tiles = [(width - w - 6, bar + 6 + i * (h + 4), width - 6, bar + 6 + i * (h + 4) + h) for i in range(count)]
            area = (0, bar + 4, width - w - 14, height)
        x0, y0, x1, y1 = area
        sw, sh = x1 - x0, y1 - y0
        if sw * 9 > sh * 16:
            sw = sh * 16 // 9
        else:
            sh = sw * 9 // 16
        sx, sy = x0 + (x1 - x0 - sw) // 2, y0 + (y1 - y0 - sh) // 2
        return (sx, sy, sx + sw, sy + sh), area, tiles

    def show(self, slide: int | None, seconds: float, layout: str = "strip", lines: list[tuple[float, int]] | None = None,
             pointer: bool = False, popup: tuple[float, float] | None = None, video: bool = False,
             scroll: tuple[float, float, float] | None = None, editor: float | None = None, counts: bool = True) -> "Meeting":
        """Adds ``seconds`` of the meeting showing ``slide`` (None: nothing shared). ``lines``:
        [(seconds in, lines shown), ...] for a slide that builds; ``pointer``: a pointer moving
        over it now and then; ``popup``: (from, to) seconds in, a notification over its corner;
        ``video``: something playing in a quarter of it; ``scroll``: (pixels a second, seconds
        moving, seconds resting), the slide is a long page scrolled by turns; ``editor``: the
        slide is shown in a presentation editor's window, as somebody shares it before the
        slideshow starts, and this many seconds in a comment appears in its side pane (such a
        stretch is not in ``truth``). ``counts``: whether a finder should find it."""
        start = self.k
        box, area, places = self.layout(layout, slide is not None)
        steps = int(round(seconds * FPS))
        width, height = self.size
        doc = page(box[2] - box[0], 4 * (box[3] - box[1])) if scroll and box else None
        offset = 0.0
        for step in range(steps):
            k = self.k
            frame = np.empty((height, width, 3), np.uint8)
            frame[:] = WINDOW
            if self.app:
                self._toolbar(frame, k)
                for i, (kind, (x0, y0, x1, y1)) in enumerate(zip(self.tiles, places)):
                    frame[y0:y1, x0:x1] = tile(kind, i, k, x1 - x0, y1 - y0)
            if box is not None:
                x0, y0, x1, y1 = box
                a0, b0, a1, b1 = area
                frame[b0:b1, a0:a1] = self.bars
                if editor is not None:
                    frame[b0:b1, a0:a1] = _editor(slide, a1 - a0, b1 - b0, step >= editor * FPS, self.theme)
                    self.frames.append(frame)
                    continue
                if doc is not None:
                    top = int(min(offset, doc.shape[0] - (y1 - y0)))
                    picture = doc[top:top + (y1 - y0)].copy()
                    speed, moving, resting = scroll
                    if (step / FPS) % (moving + resting) < moving:
                        offset += speed / FPS
                else:
                    shown = None
                    if lines:
                        shown = max([n for at, n in lines if at * FPS <= step] or [0])
                    picture = deck_slide(slide, x1 - x0, y1 - y0, self.theme, shown)
                if video:
                    vx0, vy0 = (x1 - x0) // 2, (y1 - y0) // 2
                    rng = np.random.default_rng(k)
                    blocks = rng.integers(0, 255, ((y1 - y0 - vy0) // 8 + 1, (x1 - x0 - vx0) // 8 + 1, 3), dtype=np.uint8)
                    picture[vy0:, vx0:] = np.kron(blocks, np.ones((8, 8, 1), np.uint8))[:y1 - y0 - vy0, :x1 - x0 - vx0]
                if popup and popup[0] * FPS <= step < popup[1] * FPS:
                    pw, ph = (x1 - x0) // 3, (y1 - y0) // 5
                    picture[-ph - 6:-6, -pw - 6:-6] = (240, 240, 245)  # a card with a line on it
                    picture[-ph + 4:-ph + 10, -pw + 4:-pw // 3] = (40, 40, 60)
                frame[y0:y1, x0:x1] = picture
                if pointer and (step // (4 * FPS)) % 3 == 1:
                    px = x0 + int((x1 - x0) * (0.2 + 0.5 * ((step % (4 * FPS)) / (4 * FPS))))
                    py = y0 + int((y1 - y0) * 0.6)
                    _pointer(frame, px, py)
            self.frames.append(frame)
        if slide is not None and box is not None and counts and not scroll and editor is None:
            self.truth.append(Shown(start * 1000 // FPS, self.k * 1000 // FPS, slide, box))
        return self

    def _toolbar(self, frame: np.ndarray, k: int) -> None:
        width, height = self.size
        bar = height // 15
        frame[:bar] = (28, 28, 30)
        image = Image.fromarray(frame[:bar])
        draw = ImageDraw.Draw(image)
        minutes = k // (60 * FPS)
        draw.text((6, bar // 5), f"10:{minutes:02d}", fill=(220, 220, 220), font=font(max(bar // 2, 7)))
        for i in range(8):
            x = width - 20 - i * (bar + 6)
            draw.rectangle((x, bar // 4, x + bar // 2, bar * 3 // 4), outline=(200, 200, 200))
        frame[:bar] = np.asarray(image)


def _editor(slide: int, width: int, height: int, comment: bool, theme: str) -> np.ndarray:
    """A presentation editor's window, ``width`` x ``height``: a ribbon of buttons along the top,
    thumbnails of the slides down the left, a pane of comments on the right (one comment in it
    if ``comment``) and the slide in the middle."""
    image = Image.new("RGB", (width, height), (236, 236, 238))
    draw = ImageDraw.Draw(image)
    ribbon, left, right = height // 7, width // 7, width - width // 6
    draw.rectangle((0, 0, width, ribbon), fill=(224, 224, 228))
    for i in range(12):
        x = 8 + i * (width // 13)
        draw.rectangle((x, ribbon // 4, x + width // 30, ribbon * 3 // 4), outline=(90, 90, 100))
    for i in range(4):
        y = ribbon + 8 + i * (height // 6)
        draw.rectangle((8, y, left - 8, y + height // 8), fill=(30, 36, 60), outline=(120, 120, 140))
    draw.rectangle((right, ribbon, width, height), fill=(248, 248, 250))
    if comment:
        draw.rectangle((right + 6, ribbon + 10, width - 6, ribbon + height // 4), fill=(255, 255, 255), outline=(180, 180, 190))
        for j in range(3):
            draw.line((right + 12, ribbon + 22 + 12 * j, width - 14, ribbon + 22 + 12 * j), fill=(60, 60, 70), width=2)
    sw = right - left - 24
    sh = min(sw * 9 // 16, height - ribbon - 24)
    sw = sh * 16 // 9
    sx, sy = left + (right - left - sw) // 2, ribbon + 12
    picture = np.asarray(image).copy()
    picture[sy:sy + sh, sx:sx + sw] = deck_slide(slide, sw, sh, theme)
    return picture


def _pointer(frame: np.ndarray, x: int, y: int) -> None:
    """A mouse pointer, its tip at (x, y)."""
    image = Image.fromarray(frame)
    draw = ImageDraw.Draw(image)
    draw.polygon([(x, y), (x, y + 14), (x + 4, y + 10), (x + 9, y + 10)], fill=(250, 250, 250), outline=(0, 0, 0))
    frame[:] = np.asarray(image)


def write(frames: list[np.ndarray], path: str | Path) -> dict:
    """Encodes the frames as a kept copy (``screen-N.mp4``), as the copy's writer makes it, and
    returns what the sidecar keeps of it."""
    path = Path(path)

    def pictures():
        for k, frame in enumerate(frames):
            picture = av.VideoFrame.from_ndarray(np.ascontiguousarray(frame), format="rgb24")
            picture.pts, picture.time_base = k, Fraction(1, FPS)
            yield k, picture

    made = screen._write(path, pictures())
    if made is None:
        raise ValueError("no frames")
    made.pop("first", None)
    return made
