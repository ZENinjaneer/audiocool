"""Where in a participant's tile the person is, for their picture.

The app has no face detector, and needs none for this: a tile shows the person, who moves, in
front of a room or a backdrop, which doesn't. Over a few seconds around each moment a voice
speaks alone at its own tile (the screen's evidence for its name), what changes from frame to
frame is the person. Where that is one compact part of the tile, the picture is a square on the
top of it (the head, not the hands): a webcam whose person fills the tile comes out about as the
plain cut does, a little tighter, and a camera on a meeting room comes out on the person in it
rather than on the table. Where nothing moves (a profile photo, initials) or the change is all
over the tile (the camera itself moving, a video played into the call), the plain cut is kept:
the middle of the tile (naming.face_box).

The thresholds below were chosen on drawn tiles and looked at on a few real meetings' tiles,
which aren't open data: how well this finds the person has not been measured on open data.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from scipy import ndimage

from . import naming, screen

#: Frames taken on either side of a moment (the copy has two a second): about four seconds.
AROUND = 4
#: How many of a voice's moments are looked at, at most.
MOMENTS = 6
#: The tile is looked at in cells this many across.
CELLS = 96
#: The edge of the tile left out (a share of its width and height): the outline a meeting app
#: draws round whoever speaks comes and goes there.
EDGE = 0.04
#: A cell changes when its brightness moves by more than this from frame to frame on average
#: (of 255), and by more than this many times the tile's typical change (the video's own
#: flicker). A person who moves changes the cells at their edges by much more; a still picture
#: that a meeting app fades or rings while its owner speaks, by less.
CHANGE, OVER_FLICKER = 10.0, 3.0
#: A part that changes is the person's when it covers at least this share of the tile (smaller
#: is an icon that animates while somebody speaks, or noise); nobody's is where the changes cover
#: more than this share of it (all over: the camera itself moved).
LEAST, MOST = 0.012, 0.5
#: Nobody's either where the tile's typical cell changes by more than this: a webcam close to a
#: person who moves, or one whose picture swims, changes nearly everywhere at once.
BUSY = 2.0
#: Where what changes spans this share of the tile or more, the person fills it (a webcam): the
#: square is the plain cut's, moved down to the top of what changes where that is lower.
FILLS = 0.35
#: A second part that moves (as large as a person's, ``LEAST``) with at least this share of the
#: weight of the part that moves most is a second person: the plain cut is kept. Somebody who
#: listens moves much less than somebody who talks, so this is well under a half.
RIVAL = 0.2
#: The square's side, as shares of the tile's shorter side: no smaller (a face too small to see
#: is still a face) and no larger than the plain cut.
SMALLEST, LARGEST = 0.32, naming.FACE_SHARE
#: The square is this many times as wide as the top of what changes, and starts this share of
#: its side above it.
WIDER, ABOVE = 1.3, 0.18


def portrait(path: str | Path, box: list[float], moments: list[float]) -> dict:
    """The square a person's picture is cut from, in the kept copy's pixels: ``{"box": [x0, y0,
    x1, y1], "how": "moving" | "middle"}``, ``middle`` being the plain cut (``naming.face_box``)
    where nothing tells where the person is. ``box`` is the tile, ``moments`` (ms) when the voice
    spoke alone at it."""
    plain = {"box": naming.face_box(box), "how": "middle"}
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    w, h = x1 - x0, y1 - y0
    if w < 16 or h < 16:
        return plain
    change = _change(Path(path), (x0, y0, x1, y1), moments[:MOMENTS] if len(moments) <= MOMENTS else _spread(moments))
    if change is None:
        return plain
    rows, cols = change.shape
    edge_y, edge_x = max(1, round(rows * EDGE)), max(1, round(cols * EDGE))
    inner = np.zeros_like(change, dtype=bool)
    inner[edge_y:rows - edge_y, edge_x:cols - edge_x] = True
    flicker = float(np.median(change[inner]))
    moving = inner & (change > max(CHANGE, OVER_FLICKER * flicker))
    if flicker > BUSY or moving.sum() > MOST * inner.sum():
        return plain  # all over the tile
    parts, count = ndimage.label(ndimage.binary_dilation(moving, iterations=2) & inner)
    if count == 0:
        return plain
    sizes = ndimage.sum(moving, parts, index=range(1, count + 1))
    weights = ndimage.sum(change * moving, parts, index=range(1, count + 1))
    real = [n + 1 for n in range(count) if sizes[n] >= LEAST * inner.sum()]
    if not real:
        return plain  # nothing, or only something small, moves
    # Another part that moves nearly as much as the most is a second person on the camera
    # (whose speech was too little for the tile to count as a room): which of them is the one
    # named can't be told.
    best = max(real, key=lambda n: weights[n - 1])
    if any(n != best and weights[n - 1] >= RIVAL * weights[best - 1] for n in real):
        return plain
    scale_x, scale_y = w / cols, h / rows
    short = min(w, h)
    # All that moves: a person who fills the tile moves a hand here and their head there.
    everything = np.isin(parts, real) & moving
    ys, xs = np.flatnonzero(everything.any(axis=1)), np.flatnonzero(everything.any(axis=0))
    if (ys[-1] - ys[0] + 1) * (xs[-1] - xs[0] + 1) >= FILLS * inner.sum():
        side = plain["box"][2] - plain["box"][0]
        upper = min(max(int(round(y0 + ys[0] * scale_y - ABOVE * side)), plain["box"][1]), y1 - side)
        return {"box": [plain["box"][0], upper, plain["box"][2], upper + side], "how": "moving"}
    # Otherwise the person is the part that moves most, somewhere in a still room.
    person = (parts == best) & moving
    top = int(np.flatnonzero(person.any(axis=1))[0])
    # The top of what moves: the rows down to about a head's height below its top.
    tall = int(np.flatnonzero(person.any(axis=1))[-1]) - top + 1
    head = person[top:top + max(2, min(tall, round(cols * 0.18)))]
    xs = np.flatnonzero(head.any(axis=0))
    middle = float((head.sum(axis=0) * np.arange(cols)).sum() / max(head.sum(), 1))
    # Back into the copy's pixels.
    side =int(round(min(max((xs[-1] - xs[0] + 1) * scale_x * WIDER, SMALLEST * short), LARGEST * short)))
    left = int(round(x0 + (middle + 0.5) * scale_x - side / 2))
    upper = int(round(y0 + top * scale_y - ABOVE * side))
    left = min(max(left, x0), x1 - side)
    upper = min(max(upper, y0), y1 - side)
    return {"box": [left, upper, left + side, upper + side], "how": "moving"}


def _spread(moments: list[float]) -> list[float]:
    """``MOMENTS`` of the moments, spread over them all."""
    picks = np.linspace(0, len(moments) - 1, MOMENTS).round().astype(int)
    return [moments[i] for i in sorted(set(picks))]


def _change(path: Path, box: tuple[int, int, int, int], moments: list[float]) -> np.ndarray | None:
    """How much each cell of the tile changes from one frame to the next around the moments, on
    average (brightness, 0 to 255): ``CELLS`` across. None if no frames could be had."""
    x0, y0, x1, y1 = box
    step = max(1, (x1 - x0) // CELLS)
    total, n = None, 0
    for t in moments:
        k = max(int(t) * screen.FPS // 1000 - AROUND, 0)
        seen = []
        for number, image in screen.frames(path, start=k):
            if number > k + 2 * AROUND:
                break
            tile = image[y0:y1, x0:x1].astype(np.float32).mean(axis=2)
            rows, cols = tile.shape[0] // step, tile.shape[1] // step
            if rows < 4 or cols < 4:
                return None
            seen.append(tile[:rows * step, :cols * step].reshape(rows, step, cols, step).mean(axis=(1, 3)))
        for a, b in zip(seen, seen[1:]):
            if a.shape != b.shape or (total is not None and a.shape != total.shape):
                continue
            total = np.abs(b - a) if total is None else total + np.abs(b - a)
            n += 1
    return total / n if n else None
