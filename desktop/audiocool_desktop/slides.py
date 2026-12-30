"""The slides of a meeting, found in the kept copy of its screen.

What somebody shares in a video call (a deck, a document, a window) behaves differently from the
rest of the meeting window, whatever the app. A slide is exactly still for seconds or minutes and
then changes all at once across one large rectangle; a camera's picture is never exactly still;
an app's toolbar and the pictures of people with their cameras off hardly change at all. So the
finder doesn't know any meeting app's layout. It goes through the copy twice (``screen.py``: two
frames a second), looking at it through a grid of cells about a hundred and sixty across, each the
mean colour of the pixels in it:

1. **Where the shared content is.** A *change* is a large set of cells that change in the same
   frame and are then still, all of the rectangle around them, for ``HOLD_MS`` (a camera moving
   doesn't pass, because the picture around the movement doesn't hold still). Each change is
   widened to the straight edges that bound it in the picture (a step in brightness or colour
   along the whole of a side): the sides of a slide against the bars beside it, or the edges of
   the frame. Boxes from one layout lie inside one another, and the box of a layout is what most
   of its changes agree on, so the pictures of one deck don't jump about. A change over half the
   picture that reaches outside the box (the tiles moved from a strip to a column, a panel
   opened, the sharing started or stopped) starts a new layout, whose box is looked for from the
   middle of the old one and of the window; a small change beside the box moves nothing. A box
   that is small, or a strip, or one of the tiles of a meeting grid, isn't shared content. (The
   grids are those of the layouts ``screenread`` knows, Google Meet's and Teams' gallery: the
   layouts are evidence of what isn't a slide, and the finder doesn't need them to find one.)
   A layout whose first change came inside its box was there from the start of the recording;
   one that only one change speaks for, soon followed by a layout whose box holds it, larger,
   was a part of that one's content (the slide in an editor's window, shared for a few seconds
   before the slideshow started) and gives nothing.
2. **What was on it, and when.** Inside the box, a *hold* is a stretch in which the picture stays
   what it was, give or take a pointer, a caret or an animation in one part of it (cells that
   keep changing are left out of the comparison). Each hold that lasts ``HOLD_MS`` is compared
   with the slide's fullest state so far: if it keeps nearly all of that one's content and adds
   some, it is the same slide building; if it differs in one part only and hides content there,
   something was put over the slide for a while (a pop-up, a hover card); if it is what was there
   before such a thing, it went away; otherwise it is a new slide. Holds shorter than that
   (slides flipped through) are passed over, and so are holds that show a meeting grid's tiles
   where the box is (the sharing stopped, and everyone's camera is off); holds in which much keeps changing (a video in the
   slide, or cameras) count only once their box has also held a slide without that. Content
   that only holds still after moving for a while (a document scrolled, a live demo) needs
   ``SETTLED_MS`` of stillness, and such pictures are thinned to one every ``DEMO_EVERY_MS``.

Each slide's picture is taken from its fullest state, at the frame in it that differs least from
what stayed (so a pointer passing over it is left out where it can be). A slide shown again later
is a new entry whose ``again`` is the first; a slide that only went away for a moment (a layout
change, a quick flip forward and back, less than ``REJOIN_MS``) is one entry. Slides in two
layouts are matched by a fingerprint of the box's picture, which only works when both boxes are
the slide itself.

What can't be found: a slide that is up all through a meeting and never changes looks like any
other still part of the window, so such a meeting has no slides (a recording that shows no
meeting at all is another matter: see below).

A recording that shows no meeting at all (no tiles, no cameras, and no part of the picture that
stays out of the changes) is a deck or a window recorded by itself: by default the whole picture
is what is shared (``no_meeting="whole"``), and with ``no_meeting="none"`` it has no slides.

The thresholds were chosen with private recordings in view and are tested on drawn meetings
(``tests/test_slides.py``, ``tools/slides_check.py``); they have not been measured on real
recordings in public (``docs/evaluation/summaries-and-slides.md`` says what has been done).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

import av
import numpy as np
from scipy import ndimage

from . import screen
from .sessionfmt import now_ms

METHOD = "held-changes 1"

#: A cell has changed when its mean moves this much (of 255) in brightness or in either colour.
#: The copy's compression moves a still cell by 2 at most, nearly always.
CHANGE = 6
#: A slide is on screen at least this long ("a few seconds"): shorter ones were flipped through.
HOLD_MS = 3000
#: Content that came to rest after moving for ``MOVED_MS`` or more (scrolling, a demo) has to
#: stay still this long to count, and such pictures are kept no oftener than ``DEMO_EVERY_MS``.
MOVED_MS = 3000
SETTLED_MS = 8000
DEMO_EVERY_MS = 30_000
#: A hold starts once the picture has been still for this long.
SETTLE_MS = 1000
#: Two entries of the same slide this close together (ms between them) are one.
REJOIN_MS = 60_000
#: The grid is about this many cells across.
ACROSS = 160
#: Of a box's cells: a difference of this share or less doesn't end a hold (a pointer, a caret)...
SMALL = 0.01
#: ...and frame to frame, the picture is still when no more than this share changed.
TINY = 0.003
#: A cell that changed in this many of the last ``BUSY_OF`` frames, once in the last
#: ``BUSY_NOW``, is busy (a pointer jiggling, a video or an animation in a slide) and is left out
#: of the comparison. A picture with more than ``BUSY_MOST`` of its cells busy is moving, not
#: held, unless the busy cells are no more than ``PLAYING_MOST`` of them and all in one part of it
#: no larger than ``PART_MOST`` (a video playing in a slide; a grid of cameras has them all over).
BUSY, BUSY_OF, BUSY_NOW, BUSY_MOST, PLAYING_MOST, PART_MOST = 2, 10, 3, 0.10, 0.35, 0.40
#: A change is cells that changed in one frame (or the one before: a quick fade) covering at least
#: ``CHANGE_LEAST`` of the frame, around which no more than ``AFTER_MOST`` of the cells changed
#: in the ``HOLD_MS`` after.
CHANGE_LEAST, PART_LEAST, AFTER_MOST = 0.01, 0.002, 0.01
#: Shared content is at least this share of the frame, and no more than this many times as wide
#: as it is high (or high as wide).
AREA_LEAST, STRETCH_MOST = 0.08, 3.0
#: An edge of the shared content: a step of ``EDGE`` or more in brightness, or ``EDGE_COLOUR`` in
#: colour, along this share of it.
EDGE, EDGE_COLOUR, EDGE_ALONG = 5, 4, 0.7
#: Two boxes are the same, or one inside the other, give or take this share of the frame's side.
SLACK = 0.025
#: A change over this share of the picture or more, reaching outside the shared content, is a
#: new layout.
RESET = 0.5
#: A layout with fewer than this many changes agreeing on its box may be a part of what the
#: next layout shows whole.
VOTES_LEAST = 2
#: Comparing two holds of a box: they are the same when no more than ``SAME`` of the cells differ;
#: one builds on the other when it keeps all but ``KEPT_MOST`` of the cells that have content
#: (detail: a spread of brightness of ``DETAIL`` or more inside the cell).
SAME, KEPT_MOST, DETAIL = 0.015, 0.3, 8
#: A difference that is all in one part of the box no larger than ``COVER_MOST``, fills at least
#: ``COVER_FILL`` of that part, and hides content, is something put over the slide for a while (a
#: pop-up, a hover card), not a new slide.
COVER_MOST, COVER_FILL = 0.35, 0.5
#: A slide's fingerprint, for finding it again in another box: its picture this many cells across
#: and down; two are the same slide when no more than ``ALIKE_MOST`` of the cells differ by
#: ``ALIKE`` or more.
PRINT_SIZE, ALIKE, ALIKE_MOST = (48, 27), 12, 0.025
#: Shared content in a meeting leaves at least the app's own bar out: a box over more than this
#: share of the picture is something else.
WHOLE = 0.85
#: A meeting grid takes up at least this share of the frame (and a box that is one of its tiles is
#: no shared content); a meeting is seen when this share of the probes find one.
GRID_AREA, GRID_SHARE, PROBES = 0.35, 0.3, 16
#: The window round the shared content is as it was when its mean brightness, in patches a
#: thirty-second of the frame across, moved by no more than this on average.
SAME_WINDOW = 3
#: A cell that changes in this share of a minute's frames is a camera's (or something else alive);
#: a meeting is seen when this share of the grid is alive in two of the recording's minutes (in
#: its one minute, if it is no longer).
ALIVE, ALIVE_LEAST = 0.25, 0.003


class Cancelled(Exception):
    """The job was cancelled while the slides were looked for."""


class Unreadable(Exception):
    """The kept copy of the screen can't be read, so its slides can't be looked for."""


# ---------------------------------------------------------------------------------------------
# Frames as cells


def _decoded(path: str | Path, fps: int) -> Iterator[tuple[int, av.VideoFrame]]:
    """The frames of a copy with their numbers: frame ``k`` is ``k / fps`` seconds in. A copy
    that can't be opened, or that stops decoding partway, raises ``Unreadable``."""
    name = Path(path).name
    try:
        container = av.open(str(path))
    except (av.FFmpegError, OSError) as e:
        raise Unreadable(f"{name} can't be opened ({e}); keep the recording's picture again to look for its slides") from e
    with container:
        if not container.streams.video:
            return
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        rate = float(stream.time_base) * fps
        frames = container.decode(stream)
        while True:
            try:
                frame = next(frames)
            except StopIteration:
                return
            except av.FFmpegError as e:
                raise Unreadable(f"{name} stops being readable partway ({e}); keep the recording's picture again to look for its slides") from e
            if frame.pts is not None:
                yield round(frame.pts * rate), frame


def _planes(frame: av.VideoFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The frame's brightness at full size, and brightness and colour at half size (the colour
    is kept at half size in the copy), without converting it to RGB."""
    if frame.format.name != "yuv420p":
        frame = frame.reformat(format="yuv420p")
    y, u, v = (np.frombuffer(p, np.uint8).reshape(-1, p.line_size)[:p.height, :p.width] for p in frame.planes)
    height, width = min(u.shape[0], (y.shape[0] + 1) // 2), min(u.shape[1], (y.shape[1] + 1) // 2)
    return y, y[::2, ::2][:height, :width], u[:height, :width], v[:height, :width]


@dataclass(frozen=True)
class _Grid:
    """The cells a frame is looked at through: ``side`` half-size pixels a side, ``rows`` by
    ``cols`` of them from the top left; a cell is ``2 * side`` pixels of the frame a side."""

    side: int
    rows: int
    cols: int

    @staticmethod
    def of(width: int, height: int) -> "_Grid":
        side = max(round(width / 2 / ACROSS), 2)
        return _Grid(side, (height // 2) // side, (width // 2) // side)

    @property
    def px(self) -> int:
        return 2 * self.side

    def means(self, planes, r0: int = 0, r1: int | None = None, c0: int = 0, c1: int | None = None) -> np.ndarray:
        """The mean brightness and colours of the cells ``[r0:r1, c0:c1]``: 3 x rows x cols."""
        r1, c1, s = self.rows if r1 is None else r1, self.cols if c1 is None else c1, self.side
        out = np.empty((3, r1 - r0, c1 - c0), np.float32)
        for i, plane in enumerate(planes[1:]):
            part = np.ascontiguousarray(plane[r0 * s:r1 * s, c0 * s:c1 * s])
            sums = part.reshape(r1 - r0, s, -1).sum(axis=1, dtype=np.uint32).reshape(r1 - r0, c1 - c0, s).sum(axis=2)
            out[i] = sums
        out *= 1.0 / (s * s)
        return out

    def detail(self, planes, r0: int, r1: int, c0: int, c1: int) -> np.ndarray:
        """How much the brightness spreads inside each cell (its standard deviation): text,
        lines and pictures have it, a plain background hasn't."""
        s = self.side
        part = planes[1][r0 * s:r1 * s, c0 * s:c1 * s].astype(np.float32)
        cells = part.reshape(r1 - r0, s, c1 - c0, s)
        return cells.std(axis=(1, 3))

    def cells_of(self, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        """The cells wholly inside a box of pixels: (r0, r1, c0, c1)."""
        x0, y0, x1, y1 = box
        p = self.px
        r0, c0 = -(-y0 // p), -(-x0 // p)
        return r0, max(min(y1 // p, self.rows), r0), c0, max(min(x1 // p, self.cols), c0)


def _changed(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The cells in which two pictures of cells differ."""
    d = np.abs(a - b)
    return (d[0] > CHANGE) | (d[1] > CHANGE) | (d[2] > CHANGE)


# ---------------------------------------------------------------------------------------------
# Where the shared content is


def _edge_strength(lines: np.ndarray, least: int, still: np.ndarray) -> np.ndarray:
    """For each place between two columns of ``lines`` (lines x positions), the share of the
    lines with a step of ``least`` or more across it, of those that are ``still`` on one side of
    it at least (a video playing has edges everywhere, and none of them is the side of anything;
    a page being scrolled has its side against still bars). Measured over three pixels, so that
    an edge the scaling and the compression blurred is still one; a place with fewer than three
    quarters of its lines still has no edge."""
    strength = np.zeros(lines.shape[1] + 1)
    if lines.shape[1] >= 4 and lines.shape[0]:
        steps = np.abs(lines[:, 3:].astype(np.int16) - lines[:, :-3]) >= least
        valid = still[:, 3:] | still[:, :-3]
        counted = valid.sum(axis=0)
        share = (steps & valid).sum(axis=0) / np.maximum(counted, 1)
        strength[2:-2] = np.where(counted * 4 >= 3 * lines.shape[0], share, 0.0)  # place b is between columns b-1 and b
    return strength


def _reach(views: list, still: np.ndarray, start: int, step: int) -> int:
    """From place ``start``, going ``step`` (-1 or 1), the first place where an edge runs along
    nearly all of the lines, in brightness or in colour; the end of the lines if there is none.
    ``views`` are (lines x positions, least step) of each plane, ``still`` where the picture held
    still (lines x positions)."""
    strength = np.max([_edge_strength(lines, least, still) for lines, least in views], axis=0)
    size = still.shape[1]
    places = range(min(max(start, 0), size), -1, -1) if step < 0 else range(max(min(start, size), 0), size + 1)
    for b in places:
        if 0 < b < size and strength[b] >= EDGE_ALONG:
            # The sharpest step near it is the edge itself.
            near = range(max(b - 2, 1), min(b + 3, size))
            sharp = [sum(float(np.abs(v[:, i].astype(np.int16) - v[:, i - 1]).mean()) / least for v, least in views) for i in near]
            return near[int(np.argmax(sharp))]
    return 0 if step < 0 else size


def _widen(planes, seed: tuple[int, int, int, int], inside: int, still: np.ndarray) -> tuple[int, int, int, int]:
    """The rectangle bounded by straight edges around ``seed`` (pixels) in a frame: each side is
    moved out from a little inside the seed (``inside`` pixels) to the first edge that runs
    along the whole of that side, twice over so that each side is measured along the others'
    final length. An edge is a step in brightness or in either colour (a dark blue slide beside
    dark grey bars differs in colour more than in brightness), where the picture held still.
    ``planes`` is what ``_planes`` gives for the frame, ``still`` a flag for each of its pixels."""
    y = planes[0]
    height, width = y.shape
    colour = [np.repeat(np.repeat(c, 2, axis=0), 2, axis=1)[:height, :width] for c in planes[2:]]
    full = [(y, EDGE)] + [(c, EDGE_COLOUR) for c in colour]
    x0, y0, x1, y1 = seed
    for _ in range(2):
        rows = [(p[y0:y1], least) for p, least in full]
        x0, x1 = (_reach(rows, still[y0:y1], x, d) for x, d in ((x0 + inside, -1), (x1 - inside, 1)))
        cols = [(p[:, x0:x1].T, least) for p, least in full]
        y0, y1 = (_reach(cols, still[:, x0:x1].T, v, d) for v, d in ((y0 + inside, -1), (y1 - inside, 1)))
    return max(x0, 0), max(y0, 0), min(x1, width), min(y1, height)


def _inside(a, b, slack: tuple[float, float]) -> bool:
    """Whether box ``a`` lies inside box ``b``, give or take ``slack`` (x, y) pixels."""
    sx, sy = slack
    return a[0] >= b[0] - sx and a[1] >= b[1] - sy and a[2] <= b[2] + sx and a[3] <= b[3] + sy


def _agreed(boxes: list[tuple[int, int, int, int]], slack: tuple[float, float]) -> tuple[int, int, int, int]:
    """The box most of ``boxes`` agree on, side by side: each side is the value the most boxes
    have (give or take ``slack``), and on a tie the outermost."""
    out = []
    for side in range(4):
        values = [box[side] for box in boxes]
        tol = slack[side % 2]
        best = max(values, key=lambda v: (sum(abs(v - w) <= tol for w in values), -v if side < 2 else v))
        out.append(int(round(np.median([w for w in values if abs(best - w) <= tol]))))
    return tuple(out)


@dataclass
class _Layout:
    """A stretch of the recording with the shared content in one place."""

    start: int  # the frame it starts at
    boxes: list = field(default_factory=list)
    box: tuple[int, int, int, int] | None = None
    after: bool = False  # it started with most of the picture changing (it wasn't there before)


def _grid_tiles(rgb: np.ndarray) -> list[tuple[int, int, int, int]]:
    """The tiles of a meeting grid in a frame, if it shows one that fills much of it: Google
    Meet's grid, Teams' gallery, or another layout ``screenread`` knows. The finder doesn't need
    the app to find slides; a known layout's grid is only evidence of what isn't one. (A strip
    or a column of tiles beside what is shared doesn't fill enough of the frame to count.)"""
    from .screenread import DETECTORS

    height, width, _ = rgb.shape
    best: list = []
    for detector in DETECTORS:
        try:
            # A fresh one each time: a detector may remember something of the frame before
            # (Meet's, the background's colour), and this frame may be of another recording.
            tiles = [tile.box for tile in type(detector)().tiles(rgb)]
        except Exception:  # noqa: BLE001 - evidence only: a frame it can't make sense of is no grid
            continue
        covered = sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in tiles)
        if len(tiles) >= 2 and covered >= GRID_AREA * width * height and len(tiles) > len(best):
            best = tiles
    return best


@dataclass
class _Seen:
    """What the first pass found."""

    frames: int = 0  # one past the last frame number
    first: int | None = None
    width: int = 0
    height: int = 0
    changes: list = field(default_factory=list)  # (frame, box or None, seed box, whether it was a new layout)
    layouts: list = field(default_factory=list)
    alive: list = field(default_factory=list)  # for each minute, the cells that kept changing (packed bits)
    probes: int = 0
    grids: int = 0  # probes that showed a meeting grid


def _look(path, fps: int, total: int, progress, cancelled) -> _Seen:
    """The first pass: the changes that held, each widened to its box and made into layouts as
    they come; which cells kept changing, minute by minute; and whether spread-out frames show
    a meeting grid."""
    seen = _Seen()
    hold = max(round(HOLD_MS * fps / 1000), 2)
    minute = 60 * fps
    probe_every = max(total // PROBES, 1) if total else 60 * fps
    grid = prev = counts = None
    masks: deque = deque(maxlen=hold + 2)  # (frame, cells changed since the frame before)
    for k, frame in _decoded(path, fps):
        if k % 20 == 0:
            if cancelled():
                raise Cancelled()
            progress(0.5 * min(k / total, 1.0) if total else 0.0, "Looking for what is shared")
        planes = _planes(frame)
        if grid is None:
            seen.height, seen.width = planes[0].shape
            grid = _Grid.of(seen.width, seen.height)
            if grid.rows < 2 or grid.cols < 2:
                break
            counts = np.zeros((grid.rows, grid.cols), np.uint16)
            seen.first = k
        cells = grid.means(planes)
        changed = _changed(cells, prev) if prev is not None else np.zeros((grid.rows, grid.cols), bool)
        prev = cells
        seen.frames = k + 1
        masks.append((k, changed))
        counts += changed
        if (k + 1) % minute == 0:
            seen.alive.append(np.packbits(counts >= ALIVE * minute))
            counts[:] = 0
        if k % probe_every == probe_every // 2:
            seen.probes += 1
            seen.grids += bool(_grid_tiles(frame.to_ndarray(format="rgb24")))
        if len(masks) == masks.maxlen and masks[0][0] == k - hold - 1:
            change = _change(grid, [m for _, m in masks])
            if change is not None and not (seen.changes and seen.changes[-1][0] == k - hold - 1):
                seed, main, moved = change
                still = np.ones(planes[0].shape, bool)
                cells = np.repeat(np.repeat(~moved, grid.px, axis=0), grid.px, axis=1)
                still[:cells.shape[0], :cells.shape[1]] = cells
                _place(seen, k - hold, seed, main, planes, still, frame, grid)
    if counts is not None and seen.frames % minute >= minute // 3:  # the last part of a minute
        seen.alive.append(np.packbits(counts >= ALIVE * (seen.frames % minute)))
    return seen


def _place(seen: _Seen, j: int, seed, main, planes, still: np.ndarray, frame: av.VideoFrame, grid: _Grid) -> None:
    """Takes the change at frame ``j`` into the layouts. Its box is the largest part of it
    (``main``; something else may have changed at the same moment, a banner in the app's bar)
    widened to the edges around it. A change that reaches well outside the layout's box (most of the picture
    changed: the tiles moved, a panel opened, the sharing started or stopped) starts a new
    layout, and there the box is looked for from the middle of where the shared content was
    before, since a seed that is the whole picture says nothing of where it is now."""
    width, height = seen.width, seen.height
    slack = (SLACK * width, SLACK * height)
    current = seen.layouts[-1] if seen.layouts else None
    x0, y0, x1, y1 = seed
    box = _widen(planes, main, grid.px, still)
    # Where the shared content was, or (before any) where this change says it is: a change
    # that stays inside it is a slide changing, however much of the picture that is. (Before
    # any, a change all over the window, the sharing starting, says nothing.)
    known = current is not None and current.box is not None
    where = current.box if known else box
    reset = (x1 - x0) * (y1 - y0) >= RESET * width * height and (
        not _inside(seed, where, slack) or (not known and _area(box) > WHOLE * width * height))
    tiles: list = []

    def tile(box) -> bool:  # the grid's tiles, looked for once and only if needed (it is slow)
        if not tiles:
            tiles.append(_grid_tiles(frame.to_ndarray(format="rgb24")))
        return _is_tile(box, tiles[0])

    if reset:
        # Looked for from the middle of where it was, and of the window: the larger that can be
        # shared content is taken.
        found = []
        for a0, b0, a1, b1 in ([current.box] if known else []) + [(0, 0, width, height)]:
            w, h = a1 - a0, b1 - b0
            middle = (a0 + w * 3 // 10, b0 + h * 3 // 10, a1 - w * 3 // 10, b1 - h * 3 // 10)
            candidate = _widen(planes, middle, 0, still)
            if _fits(candidate, width, height) and not tile(candidate):
                found.append(candidate)
        box = max(found, key=_area) if found else (0, 0, 0, 0)
    if not _fits(box, width, height) or tile(box):
        box = None
    if box is not None and current is not None and current.box is not None and not reset:
        # A change mostly beside the shared content (a tile, the app's bar) that widened over it
        # says nothing of where it is.
        a0, b0, a1, b1 = current.box
        overlap = max(min(main[2], a1) - max(main[0], a0), 0) * max(min(main[3], b1) - max(main[1], b0), 0)
        if overlap < 0.5 * _area(main) and _inside(current.box, box, slack):
            box = None
    seen.changes.append((j, box, seed, reset))
    if box is None:
        if reset:
            seen.layouts.append(_Layout(j, after=True))  # nothing shared that can be told, until a change says where
        return
    if current is not None and current.box is None and not current.boxes:
        current.boxes, current.box = [box], box  # the first change of a layout says where it is
    elif current is not None and current.box is not None and not reset and (
            _inside(box, current.box, slack) or _inside(current.box, box, slack)):
        current.boxes.append(box)
        current.box = _agreed(current.boxes, slack)
    elif current is not None and current.box is not None and reset and _inside(box, current.box, slack) and _inside(current.box, box, slack):
        current.boxes.append(box)  # everything changed, and the shared content is where it was
        current.box = _agreed(current.boxes, slack)
    elif reset or not known or _area(seed) >= AREA_LEAST * width * height:
        seen.layouts.append(_Layout(j, [box], box, after=reset))
    # (A small change elsewhere whose box doesn't agree with the layout's moves nothing: a tile
    # of a grid that came up after the sharing stopped, a panel's contents.)


def _is_tile(box, tiles: list) -> bool:
    """Whether a box is mostly one of the tiles of a meeting grid (``_grid_tiles``), or holds
    much of one."""
    x0, y0, x1, y1 = box
    area = max((x1 - x0) * (y1 - y0), 1)
    for a0, b0, a1, b1 in tiles:
        overlap = max(min(x1, a1) - max(x0, a0), 0) * max(min(y1, b1) - max(y0, b0), 0)
        if overlap >= 0.5 * area or overlap >= 0.5 * (a1 - a0) * (b1 - b0):
            return True
    return False


def _change(grid: _Grid, masks: list[np.ndarray]):
    """Whether the frame ``len(masks) - 2`` frames back brought a change that has held since:
    returns the box (pixels) of all the cells that changed, the box of the largest part of them
    that held, and the cells that moved since; or None. ``masks`` are the cells that changed in
    each frame from the frame before, the oldest first."""
    seed = masks[1] | masks[0]
    least = CHANGE_LEAST * seed.size
    if masks[1].sum() < least:
        return None
    after = np.logical_or.reduce(masks[2:])
    # The cells that changed and have stayed so since: a camera that moved, and moves on, is
    # left out, so that a change beside it isn't joined to it.
    stayed = seed & ~ndimage.binary_dilation(after)
    parts, count = ndimage.label(ndimage.binary_dilation(stayed))
    held = np.zeros_like(seed)
    p = grid.px
    main, most = None, 0
    for i, where in enumerate(ndimage.find_objects(parts), 1):
        mine = stayed[where] & (parts[where] == i)
        size = int(mine.sum())
        if size >= PART_LEAST * seed.size and after[where].mean() <= AFTER_MOST:
            held[where] |= mine
            if size > most:
                rows, cols = np.flatnonzero(mine.any(axis=1)), np.flatnonzero(mine.any(axis=0))
                main = ((where[1].start + int(cols[0])) * p, (where[0].start + int(rows[0])) * p,
                        (where[1].start + int(cols[-1]) + 1) * p, (where[0].start + int(rows[-1]) + 1) * p)
                most = size
    if held.sum() < least:
        return None
    # All that changed and stayed so, whether the rectangle round it held or not: when the tiles
    # move, cameras among them, the parts that held as a whole may be small, though the whole
    # window changed.
    spread = ndimage.binary_opening(stayed)
    if not spread.any():
        spread = held
    rows, cols = np.flatnonzero(spread.any(axis=1)), np.flatnonzero(spread.any(axis=0))
    return (int(cols[0]) * p, int(rows[0]) * p, (int(cols[-1]) + 1) * p, (int(rows[-1]) + 1) * p), main, after


def _area(box) -> int:
    return max(box[2] - box[0], 0) * max(box[3] - box[1], 0)


def _fits(box, width: int, height: int) -> bool:
    """Whether a box is the shape shared content can be: large, and not a strip."""
    w, h = box[2] - box[0], box[3] - box[1]
    return w > 0 and h > 0 and w * h >= AREA_LEAST * width * height and max(w / h, h / w) <= STRETCH_MOST


def _meeting_seen(seen: _Seen, layouts: list[_Layout]) -> bool:
    """Whether the recording shows a meeting: a grid of tiles, cameras (cells that keep changing,
    outside what was found shared: a video playing in a slide is no camera), or shared content
    that leaves part of the picture out."""
    if seen.probes and seen.grids >= GRID_SHARE * seen.probes:
        return True
    area = seen.width * seen.height
    if any(l.box is not None and _area(l.box) <= WHOLE * area for l in layouts):
        return True
    grid = _Grid.of(seen.width, seen.height)
    if not seen.alive:
        return False
    shared = np.zeros((grid.rows, grid.cols), bool)
    for layout in layouts:
        if layout.box is not None:
            r0, r1, c0, c1 = grid.cells_of(layout.box)
            shared[r0:r1, c0:c1] = True
    lively = 0
    for packed in seen.alive:
        alive = np.unpackbits(packed)[:grid.rows * grid.cols].reshape(grid.rows, grid.cols).astype(bool) & ~shared
        if alive.sum() >= ALIVE_LEAST * alive.size:
            lively += 1
    return lively >= min(2, len(seen.alive))


# ---------------------------------------------------------------------------------------------
# What was on it


@dataclass
class _Hold:
    """A stretch in which the picture in a box stayed what it was."""

    start: int
    box: tuple[int, int, int, int]
    cells: tuple[int, int, int, int]  # the box's cells: r0, r1, c0, c1
    ref: np.ndarray  # what the box shows, settled
    moved: int  # how many frames the picture moved before it came to rest
    end: int = 0
    busy: np.ndarray | None = None  # cells busy at some time in it
    best: int = -1  # the frame its picture is taken from...
    best_cells: np.ndarray | None = None  # ...what that frame shows...
    best_detail: np.ndarray | None = None  # ...how much detail each of its cells has...
    best_print: np.ndarray | None = None  # ...and its fingerprint
    grid: bool = False  # it shows a meeting grid's tiles
    best_score: int = 1 << 30

    @property
    def length(self) -> int:
        return self.end - self.start


@dataclass
class _Slide:
    """One slide while it is being found: its holds, and the fullest state it reached."""

    t: int
    end: int
    top: _Hold
    tops: list
    demo: bool


def _print(planes, box: tuple[int, int, int, int]) -> np.ndarray:
    """A slide's fingerprint: the box of the frame, brightness and colour, at ``PRINT_SIZE``
    whatever the size of the box, so that the same slide in another layout has the same one."""
    from PIL import Image

    x0, y0, x1, y1 = box
    parts = [planes[0][y0:y1, x0:x1]] + [c[y0 // 2:-(-y1 // 2), x0 // 2:-(-x1 // 2)] for c in planes[2:]]
    return np.stack([np.asarray(Image.fromarray(np.ascontiguousarray(part)).resize(PRINT_SIZE, Image.BOX), np.float32)
                     for part in parts])


def _alike(a: np.ndarray, b: np.ndarray) -> bool:
    return float((np.abs(a - b).max(axis=0) >= ALIKE).mean()) <= ALIKE_MOST


def _part(cells: np.ndarray) -> float:
    """The share of the grid that the rectangle around the flagged cells takes up."""
    rows, cols = np.flatnonzero(cells.any(axis=1)), np.flatnonzero(cells.any(axis=0))
    if not len(rows):
        return 0.0
    return (rows[-1] + 1 - rows[0]) * (cols[-1] + 1 - cols[0]) / cells.size


def _moving(busy: np.ndarray) -> bool:
    """Whether a picture with these cells busy is moving rather than held."""
    share = float(busy.mean())
    return share > BUSY_MOST and not (share <= PLAYING_MOST and _part(busy) <= PART_MOST)


def _compare(a: _Hold, b: _Hold) -> str:
    """What ``b`` is to ``a``, two holds of one box: "same", "build" (b keeps a's content and
    adds to it), "unbuild" (b is a with something taken away), "cover" (something was put over
    part of a) or "new"."""
    left_out = a.busy | b.busy
    diff = _changed(a.best_cells, b.best_cells) & ~left_out
    counted = max(int((~left_out).sum()), 1)
    if diff.sum() <= SAME * counted:
        return "same"
    had, has = (a.best_detail >= DETAIL) & ~left_out, (b.best_detail >= DETAIL) & ~left_out
    if (diff & had).sum() <= KEPT_MOST * max(int(had.sum()), 1):
        return "build"
    if (diff & has).sum() <= KEPT_MOST * max(int(has.sum()), 1):
        return "unbuild"
    part = _part(diff)
    # Something put over the slide is solid: it changes most of the rectangle it covers. (A new
    # slide that starts with a title and a line differs in two thin bands.)
    return "cover" if part <= COVER_MOST and diff.mean() >= COVER_FILL * part else "new"


class _Finder:
    """The second pass: holds in the box of each layout, made into slides."""

    def __init__(self, grid: _Grid, fps: int):
        self.grid, self.fps = grid, fps
        self.frames = lambda ms: max(round(ms * fps / 1000), 1)
        self.hold: _Hold | None = None
        self.box = self.cells = self.prev = None
        self.ring: deque = deque(maxlen=BUSY_OF)
        self.quiet = 0
        self.moved = 0  # frames in which the picture moved since the last hold
        self.since = 0  # the first frame a hold can start at: the box's first, or the end of the last hold
        self.changed_at = 0  # the last frame the picture changed much in
        self.last_change = None  # for each cell of the box, the frame it last changed in
        self.slide: _Slide | None = None
        self.short: _Hold | None = None  # the hold before, if it was too short to count
        self.trusted: set = set()  # boxes that have held a slide with little in it moving
        self.waiting: list[_Hold] = []  # holds with much moving in a box not trusted yet
        self.grid_seen = None  # (box, the window in brief, whether it showed a grid) when last looked at
        self.found: list[dict] = []  # (entry, fingerprint)

    # -- frames -------------------------------------------------------------------------------

    def see(self, k: int, box, planes, frame: av.VideoFrame | None = None) -> None:
        if box != self.box:
            self._end(k)
            self.box, self.cells, self.prev = box, (self.grid.cells_of(box) if box else None), None
            self.ring.clear()
            self.quiet, self.moved, self.since = 0, 0, k
        if box is None:
            return
        r0, r1, c0, c1 = self.cells
        if r1 - r0 < 2 or c1 - c0 < 2:
            return
        cells = self.grid.means(planes, r0, r1, c0, c1)
        n = cells[0].size
        # The box's first frame counts as a change (nothing has held yet), but not towards which
        # cells keep changing.
        changed = _changed(cells, self.prev) if self.prev is not None else np.ones(cells.shape[1:], bool)
        self.ring.append(changed if self.prev is not None else np.zeros_like(changed))
        self.prev = cells
        if len(self.ring) >= BUSY:
            # Busy: changing again and again, and still at it (not a slide that changed twice).
            busy = (np.sum(self.ring, axis=0) >= BUSY) & np.logical_or.reduce(list(self.ring)[-BUSY_NOW:])
        else:
            busy = np.zeros_like(changed)
        if self.last_change is None or self.last_change.shape != changed.shape:
            self.last_change = np.full(changed.shape, k, np.int64)
        self.last_change[changed] = k
        calm = ~busy
        if self.hold is not None:
            hold = self.hold
            off = _changed(cells, hold.ref) & calm
            if off.sum() > SMALL * n or _moving(busy):
                self.moved, self.quiet, self.since = 0, 0, k
                self._end(k)
            else:
                hold.busy |= busy
                # What changed and has stayed so for a second is part of the picture now (a line
                # of a build that is small, a pointer put down and moved away again).
                settled = off & (k - self.last_change >= self.frames(SETTLE_MS))
                if settled.any():
                    hold.ref[:, settled] = cells[:, settled]
                    hold.best_score = 1 << 30  # the picture is taken after its last change
                    off &= ~settled
                score = int(off.sum() + (changed & calm).sum())
                if score < hold.best_score and k > hold.start:
                    hold.best, hold.best_score, hold.best_cells = k, score, cells.copy()
                    hold.best_detail = self.grid.detail(planes, r0, r1, c0, c1)
                    hold.best_print = _print(planes, box)
                hold.end = k + 1
                if hold.end - hold.start == self.frames(HOLD_MS) and frame is not None:
                    # Once it has held long enough to count: a grid of tiles that came up where
                    # the shared content was (the sharing stopped, and the tiles hold still,
                    # cameras off) is not a slide.
                    hold.grid = self._grid(box, planes, frame)
                return
        # Moving: a hold starts once the picture has been still for a second.
        if (changed & calm).sum() <= TINY * n and not _moving(busy):
            self.quiet += 1
        else:
            self.quiet = 0
        if changed.sum() > TINY * n:
            self.moved += 1
        if (changed & calm).sum() > SMALL * n:
            self.changed_at = k
        if self.quiet >= self.frames(SETTLE_MS):
            # From the frame that brought the picture it holds: the last big change, if the still
            # frames came straight after it (a compressed frame settles over a frame or two).
            last = k - self.quiet
            start = max(self.changed_at if self.changed_at >= last - 2 else last, self.since)
            moved = self.moved
            self.hold = _Hold(start, box, self.cells, cells.copy(), moved, end=k + 1, busy=busy.copy(),
                              best=k, best_cells=cells.copy(), best_detail=self.grid.detail(planes, r0, r1, c0, c1),
                              best_print=_print(planes, box), best_score=0)

    def _grid(self, box, planes, frame: av.VideoFrame) -> bool:
        """Whether the box shows the tiles of a meeting grid. The layouts' detectors are slow,
        so they are asked again only when the rest of the window has changed since they last
        found none: while the app's strip and toolbar are what they were, the sharing goes on."""
        y = planes[1]
        rows, cols = 18, 32
        bh, bw = max(y.shape[0] // rows, 1), max(y.shape[1] // cols, 1)
        rows, cols = min(rows, y.shape[0] // bh), min(cols, y.shape[1] // bw)
        thumb = y[:rows * bh, :cols * bw].reshape(rows, bh, cols, bw).mean(axis=(1, 3))
        x0, y0, x1, y1 = (v // 2 for v in box)
        outside = np.ones((rows, cols), bool)
        outside[y0 // bh:-(-y1 // bh), x0 // bw:-(-x1 // bw)] = False
        if not outside.any():
            return False  # the box is the whole window: no meeting's grid round it
        last = self.grid_seen
        if last is not None and last[0] == box and not last[2] and float(np.abs(thumb - last[1])[outside].mean()) <= SAME_WINDOW:
            return False
        verdict = _is_tile(box, _grid_tiles(frame.to_ndarray(format="rgb24")))
        self.grid_seen = (box, thumb, verdict)
        return verdict

    def finish(self, k: int) -> list[dict]:
        self._end(k)
        self._close()
        return self._thinned()

    # -- holds into slides --------------------------------------------------------------------

    def _end(self, k: int) -> None:
        hold, self.hold = self.hold, None
        if hold is None:
            return
        hold.end = min(hold.end, k)
        short, self.short = self.short, None
        if short is not None and short.box == hold.box and short.end >= hold.start - 1 and _compare(short, hold) in ("same", "build"):
            # A hold cut short by something starting in the slide (a video, a line of a build)
            # was the start of this one.
            hold.start, hold.moved = short.start, short.moved
        moved = hold.moved >= self.frames(MOVED_MS)
        if hold.grid or hold.length < self.frames(SETTLED_MS if moved else HOLD_MS):
            self.moved += hold.moved  # flipped past, or a moment's rest in something moving
            self.short = None if hold.grid else hold
            return
        if float(hold.busy.mean()) > BUSY_MOST and hold.box not in self.trusted:
            # Much of it kept changing (a video playing in a slide, or cameras): that is taken
            # for a slide only once its box has held one without that. Till then it waits.
            if self.waiting and self.waiting[0].box != hold.box:
                self.waiting = []
            self.waiting.append(hold)
            return
        if float(hold.busy.mean()) <= BUSY_MOST:
            self.trusted.add(hold.box)
            waiting, self.waiting = [h for h in self.waiting if h.box == hold.box], []
            for earlier in waiting:
                self._take(earlier)
        self._take(hold)

    def _take(self, hold: _Hold) -> None:
        """Makes a hold that counts part of the slide being found, or the start of a new one."""
        moved = hold.moved >= self.frames(MOVED_MS)
        slide = self.slide
        if slide is not None and hold.start - slide.end <= self.frames(REJOIN_MS):
            kind = _compare(slide.top, hold) if hold.box == slide.top.box else (
                "same" if _alike(slide.top.best_print, hold.best_print) else "new")
            if kind in ("same", "build"):
                slide.top, slide.end = hold, hold.end
                slide.tops.append(hold)
                return
            if kind == "cover":
                slide.end = hold.end  # the slide is still there, under it
                return
            if kind == "unbuild":
                # Something that covered part of it went away: back to the state before it.
                if any(t.box == hold.box and _compare(t, hold) == "same" for t in slide.tops[:-1]):
                    slide.top = hold
                    slide.tops.append(hold)
                slide.end = hold.end
                return
        self._close()
        self.slide = _Slide(hold.start, hold.end, hold, [hold], moved)

    def _close(self) -> None:
        slide, self.slide = self.slide, None
        if slide is None:
            return
        top = slide.top
        step = 1000 // self.fps
        fingerprint = top.best_print
        entry = {"t": slide.t * step, "end": slide.end * step, "shot": top.best * step, "box": [int(v) for v in top.box],
                 "again": None, "demo": slide.demo}
        if self.found:
            last, last_print = self.found[-1]
            if _alike(last_print, fingerprint) and entry["t"] - last["end"] <= REJOIN_MS:
                last.update(end=entry["end"], shot=entry["shot"], box=entry["box"])
                self.found[-1] = (last, fingerprint)
                return
        for index, (earlier, earlier_print) in enumerate(self.found):
            if earlier["again"] is None and _alike(earlier_print, fingerprint):
                entry["again"] = index
                break
        self.found.append((entry, fingerprint))

    def _thinned(self) -> list[dict]:
        """The slides, with pictures of content that kept moving kept no oftener than one every
        ``DEMO_EVERY_MS``: of those closer together, the one that held longest."""
        found = [entry for entry, _ in self.found]
        keep = []
        for entry in found:
            if entry["demo"] and keep and keep[-1]["demo"] and entry["t"] - keep[-1]["t"] < DEMO_EVERY_MS:
                if entry["end"] - entry["t"] > keep[-1]["end"] - keep[-1]["t"]:
                    keep[-1] = entry
                continue
            keep.append(entry)
        # Indexes into the list as it now is; an earlier showing that was thinned away is lost.
        position = {id(entry): i for i, entry in enumerate(keep)}
        out = []
        for entry in keep:
            again = entry["again"]
            again = position.get(id(found[again])) if again is not None else None
            out.append({"t": entry["t"], "end": entry["end"], "shot": entry["shot"], "box": entry["box"], "again": again})
        return out


# ---------------------------------------------------------------------------------------------


def find(path, info: dict, progress: Callable[..., None] = lambda fraction, phase=None: None,
         cancelled: Callable[[], bool] = lambda: False, no_meeting: str = "whole") -> dict:
    """The slides shared in a recording, from the kept copy of its screen (``screen-N.mp4``)::

        {"at": <epoch ms>, "method": "held-changes 1", "frames": 3600, "stepMs": 500,
         "slides": [{"t": 60000, "end": 300000, "shot": 65000, "box": [100, 200, 1300, 875], "again": None}, ...]}

    ``info`` is what the sidecar keeps of the copy (``fps``, ``frames``). Each slide was on screen
    from ``t`` to ``end`` (ms into the recording), its picture is the ``box`` (pixels of the copy:
    x0, y0, x1, y1) of the frame at ``shot``, and ``again`` is the index of the earlier entry that
    showed the same slide. ``no_meeting`` says what a recording that shows no meeting at all is:
    "whole" (the whole picture is what is shared) or "none" (nothing is). Raises ``Cancelled``
    soon after ``cancelled()`` turns true, and ``Unreadable`` when the copy can't be opened or
    stops decoding partway (damaged, or not all of it there yet): that is no finding that it
    has no slides. A copy that opens and has no picture, or a frame or two, or nothing shared in
    it, has none: ``"slides": []``.
    """
    if no_meeting not in ("whole", "none"):
        raise ValueError('no_meeting is "whole" or "none"')
    fps = int(info.get("fps") or screen.FPS)
    total = int(info.get("frames") or 0)
    result = {"at": now_ms(), "method": METHOD, "frames": total, "stepMs": 1000 // fps, "slides": []}
    progress(0.0, "Looking for what is shared")
    seen = _look(path, fps, total, progress, cancelled)
    result["frames"] = max(total, seen.frames)
    if seen.first is None:
        return result
    layouts = list(seen.layouts)
    if _meeting_seen(seen, layouts):
        # A meeting app shows something of its own beside what is shared: a box that is all of
        # the picture is the app or a page after it (the meeting has ended), not shared content.
        # And a layout with fewer than ``VOTES_LEAST`` changes to agree on its box, soon followed
        # by one whose box holds it, larger, is taken for one part of what that one shows whole:
        # the slide canvas of an editor shared for a few seconds before the slideshow started.
        slack = (SLACK * seen.width, SLACK * seen.height)
        for layout, after in zip(layouts, layouts[1:] + [None]):
            part = (layout.box is not None and len(layout.boxes) < VOTES_LEAST and after is not None and after.box is not None
                    and after.start - layout.start <= REJOIN_MS * fps // 1000
                    and _inside(layout.box, after.box, slack) and _area(after.box) > 1.2 * _area(layout.box))
            if layout.box is not None and (_area(layout.box) > WHOLE * seen.width * seen.height or part):
                layout.box = None
    elif no_meeting == "none":
        return result
    else:
        layouts = [_Layout(seen.first, [], (0, 0, seen.width, seen.height))]
    if not any(layout.box is not None for layout in layouts):
        return result
    grid = _Grid.of(seen.width, seen.height)
    finder = _Finder(grid, fps)
    first = layouts[0]
    slack = (SLACK * seen.width, SLACK * seen.height)
    if not first.after and first.box is not None and first.boxes and _inside(first.boxes[0], first.box, slack):
        # The first change came inside the shared content: it was there from the start. (A
        # first change wider than the box its layout settled on was what was there before giving
        # way to it: an editor's window to the slideshow.)
        first.start = seen.first
    starts = [layout.start for layout in layouts]
    at, last = 0, seen.first
    total = total or seen.frames
    for k, frame in _decoded(path, fps):
        if k % 20 == 0:
            if cancelled():
                raise Cancelled()
            progress(0.5 + 0.5 * min(k / total, 1.0), "Finding the slides")
        while at + 1 < len(starts) and starts[at + 1] <= k:
            at += 1
        box = layouts[at].box if k >= starts[0] else None
        finder.see(k, box, _planes(frame), frame)
        last = k
    result["slides"] = finder.finish(last + 1)
    progress(1.0)
    return result
