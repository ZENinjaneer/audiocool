"""A Microsoft Teams meeting window, drawn: what the Teams detector of screenread.py reads.

Drawn here from a description of the layout, not from any picture of it: a toolbar along the
top, the participants' tiles on a dark grey panel, each with a thin border a little lighter than
the panel, a circle with initials or a "camera" in it, and the name in a dark pill at its bottom
left beside a microphone icon. The tile of whoever is speaking has a lavender outline instead of
the border. While something is shared the tiles are a strip under the toolbar (``strip_frame``)
or a column beside what is shared (``column_frame``), with a slide filling the rest; with
nothing shared they are a grid (``gallery_frame``). The person recording has a tile of their
own, with icons and no name. The names are written as they are given ("Lovelace, Ada", or cut
short: "Hopper, Gr..."); the stand-in reader (``standins.FakeReader``) is told them in that form.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

PANEL = (31, 31, 31)
TOOLBAR = (41, 41, 41)
FILL = (40, 40, 40)
BORDER = (64, 64, 64)
LAVENDER = (127, 133, 245)
PILL = (18, 18, 18)
SLIDE = (16, 30, 64)
#: What a "camera" shows: a flat colour, not light, so that the white names stand out.
CAMERAS = [(96, 72, 60), (60, 84, 110), (70, 96, 84), (110, 60, 60)]
SIZE = (960, 600)


def _initials(name: str) -> str:
    parts = [part.strip() for part in name.replace(".", "").split(",")]
    if len(parts) == 2 and parts[1]:
        return (parts[1][0] + parts[0][0]).upper()
    return parts[0][:2].upper()


def _tile(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], name: str | None, marked: bool, camera: int | None, labelled: bool = True):
    x0, y0, x1, y1 = box
    draw.rounded_rectangle((x0, y0, x1 - 1, y1 - 1), radius=4, fill=FILL if camera is None else CAMERAS[camera % len(CAMERAS)],
                           outline=LAVENDER if marked else BORDER, width=2 if marked else 1)
    cx, cy, r = (x0 + x1) // 2, y0 + (y1 - y0) * 2 // 5, min(x1 - x0, y1 - y0) // 5
    if camera is None:
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(205, 208, 232))
        draw.text((cx - 6, cy - 5), _initials(name or "Me"), fill=(40, 44, 90))
    else:
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=tuple(c + 30 for c in CAMERAS[camera % len(CAMERAS)]))
    if not labelled:
        return
    # The pill at the bottom left: the name (none on the tile of the person recording), and the
    # microphone's icon, a slashed bar (in a grey the stand-in reader takes for no text).
    width = min((6 * len(name) + 16 if name else 0) + 16, x1 - x0 - 16)  # inside the tile, clear of its sides
    top = y1 - 22
    draw.rounded_rectangle((x0 + 5, top, x0 + 5 + width, top + 16), radius=3, fill=PILL)
    if name:
        draw.text((x0 + 9, top + 3), name, fill=(255, 255, 255))
    mic = x0 + 5 + width - 12
    draw.line((mic + 3, top + 4, mic + 3, top + 11), fill=(140, 140, 140), width=2)
    draw.line((mic, top + 3, mic + 7, top + 13), fill=(140, 140, 140), width=1)


def _toolbar(draw: ImageDraw.ImageDraw, width: int, bottom: int = 44):
    draw.rectangle((0, 0, width, bottom), fill=TOOLBAR)
    draw.text((12, 16), "12:34", fill=(220, 220, 220))
    for i in range(7):  # icons, each with a word under it
        x = width - 420 + 50 * i
        draw.rectangle((x + 8, 8, x + 22, 20), outline=(200, 200, 200))
        draw.text((x, 26), "Item", fill=(200, 200, 200))
    draw.rounded_rectangle((width - 60, 10, width - 14, 34), radius=4, fill=(196, 49, 75))  # Leave
    draw.line((0, bottom, width, bottom), fill=(70, 70, 70))


def _slide(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], boxes: bool = True):
    """What is shared: a dark slide with a title, lines of text and, to tempt the detector, a row
    of outlined boxes side by side."""
    x0, y0, x1, y1 = box
    draw.rectangle(box, fill=SLIDE)
    draw.text((x0 + 30, y0 + 24), "Roadmap", fill=(240, 240, 240))
    for i in range(4):
        draw.text((x0 + 40, y0 + 60 + 18 * i), f"- point number {i + 1} of the plan", fill=(210, 210, 220))
    if boxes:
        w = (x1 - x0 - 80) // 4
        for i in range(4):
            bx = x0 + 30 + i * (w + 6)
            draw.rounded_rectangle((bx, y1 - 140, bx + w - 1, y1 - 40), radius=4, fill=(24, 40, 80), outline=(70, 90, 130))
            draw.text((bx + 8, y1 - 60), f"Stage {i + 1}", fill=(230, 230, 230))


def strip_boxes(count: int, size: tuple[int, int] = SIZE, tile: tuple[int, int] = (150, 110)) -> list[tuple[int, int, int, int]]:
    """Where ``count`` tiles of the strip are, then the tile of the person recording, apart
    from them past the strip's arrow."""
    w, h = tile
    top, left, gap = 52, 34, 4
    boxes = [(left + i * (w + gap), top, left + i * (w + gap) + w, top + h) for i in range(count)]
    right = boxes[-1][2] + 34 if boxes else left
    return boxes + [(right, top, right + w * 3 // 2, top + h)]


def strip_frame(names: list[str], speaking: str | list[str] | None = None, size: tuple[int, int] = SIZE, cameras: dict[str, int] | None = None,
                you_speaking: bool = False, slide: bool = True, tile: tuple[int, int] = (150, 110)) -> np.ndarray:
    """Teams while something is shared: the toolbar, a strip of tiles under it (one for each of
    ``names``, then the tile of the person recording), and the slide below."""
    image = Image.new("RGB", size, PANEL)
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"  # letters of whole pixels, as standins.meeting_frame draws them
    _toolbar(draw, size[0])
    marked = [speaking] if isinstance(speaking, str) else list(speaking or [])
    boxes = strip_boxes(len(names), size, tile)
    for name, box in zip(names, boxes):
        _tile(draw, box, name, name in marked, (cameras or {}).get(name))
    # The strip's arrow, and the tile of the person recording.
    arrow = (boxes[-2][2] + 6, boxes[0][1], boxes[-2][2] + 28, boxes[0][3]) if len(boxes) > 1 else None
    if arrow:
        draw.rounded_rectangle(arrow, radius=3, fill=(38, 38, 38))
        draw.text((arrow[0] + 8, (arrow[1] + arrow[3]) // 2 - 5), ">", fill=(200, 200, 200))
    _tile(draw, boxes[-1], None, you_speaking, None)
    draw.line((0, boxes[0][3] + 6, size[0], boxes[0][3] + 6), fill=(70, 70, 70))
    if slide:
        _slide(draw, (90, boxes[0][3] + 20, size[0] - 90, size[1] - 20))
    return np.array(image)


def column_boxes(count: int, size: tuple[int, int] = SIZE, tile: tuple[int, int] = (84, 64)) -> list[tuple[int, int, int, int]]:
    """Where ``count`` tiles of the column beside what is shared are: two across, a few pixels
    apart, then the tile of the person recording, the width of both, under them."""
    w, h = tile
    gap = 4
    left, top = size[0] - 2 * w - gap - 6, 90
    boxes = [(left + (i % 2) * (w + gap), top + (i // 2) * (h + gap), left + (i % 2) * (w + gap) + w, top + (i // 2) * (h + gap) + h) for i in range(count)]
    below = boxes[-1][3] + gap if boxes else top
    return boxes + [(left, below, left + 2 * w + gap, below + h * 3 // 2)]


def column_frame(names: list[str], speaking: str | list[str] | None = None, size: tuple[int, int] = SIZE, labelled: bool = False,
                 tile: tuple[int, int] = (84, 64)) -> np.ndarray:
    """Teams with what is shared on the left and the tiles in a column of two on the right.
    Tiles this small carry no name (``labelled`` draws one all the same)."""
    image = Image.new("RGB", size, PANEL)
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"
    _toolbar(draw, size[0])
    marked = [speaking] if isinstance(speaking, str) else list(speaking or [])
    boxes = column_boxes(len(names), size, tile)
    _slide(draw, (10, 70, boxes[0][0] - 14, size[1] - 30))
    for name, box in zip(names, boxes):
        _tile(draw, box, name if labelled else None, name in marked, None, labelled=labelled)
    _tile(draw, boxes[-1], None, False, None, labelled=False)
    return np.array(image)


def gallery_boxes(count: int, size: tuple[int, int] = SIZE, columns: int = 3) -> list[tuple[int, int, int, int]]:
    """Where ``count`` tiles of the gallery are, nothing being shared: a grid under the toolbar,
    a few pixels apart."""
    rows = -(-count // columns)
    gap, left, top = 4, 10, 52
    w = (size[0] - 2 * left - (columns - 1) * gap) // columns
    h = (size[1] - top - 10 - (rows - 1) * gap) // rows
    return [(left + (i % columns) * (w + gap), top + (i // columns) * (h + gap), left + (i % columns) * (w + gap) + w,
             top + (i // columns) * (h + gap) + h) for i in range(count)]


def gallery_frame(names: list[str], speaking: str | list[str] | None = None, size: tuple[int, int] = SIZE, columns: int = 3) -> np.ndarray:
    """Teams with nothing shared: every participant's tile in a grid, names on them."""
    image = Image.new("RGB", size, PANEL)
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"
    _toolbar(draw, size[0])
    marked = [speaking] if isinstance(speaking, str) else list(speaking or [])
    for name, box in zip(names, gallery_boxes(len(names), size, columns)):
        _tile(draw, box, name, name in marked, None)
    return np.array(image)


def slides_frame(size: tuple[int, int] = SIZE, page: int = 0) -> np.ndarray:
    """A screen with no meeting on it: a slide shown full screen, boxes and all."""
    image = Image.new("RGB", size, (0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"
    _slide(draw, (0, 0, size[0] - 1, size[1] - 1))
    draw.text((size[0] - 80, size[1] - 20), f"page {page}", fill=(200, 200, 200))
    return np.array(image)


def calendar_frame(columns: int, rows: int, size: tuple[int, int] = (1920, 1080)) -> np.ndarray:
    """A screen with no meeting on it that looks much like one: a dark calendar, its days cells
    with a thin border a few pixels apart, many more of them than a meeting has tiles."""
    image = Image.new("RGB", size, PANEL)
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"
    w, h = (size[0] - 20) // columns, (size[1] - 80) // rows
    for i in range(columns * rows):
        x, y = 10 + (i % columns) * w, 70 + (i // columns) * h
        draw.rectangle((x, y, x + w - 3, y + h - 3), fill=FILL, outline=BORDER)
        draw.text((x + 4, y + 4), str(i + 1), fill=(220, 220, 220))
    return np.array(image)
