"""Reading the words on a slide, so that the search finds them.

A slide (``slides.py`` cuts one out of a recording's screen video) is a whole page of text at
many sizes: a title, a small label above it, bullets in one column or two, a table, the labels
of a diagram, a footer. ``read`` gives its words in the order a person reads them, one line of
the slide to a line of text.

The screen reader's models do the reading (``screenread.PaddleReader``): PP-OCRv5's detector
draws a map of where lines of text are, and PP-OCRv6's recognizer reads each line cut out of
the picture. What they were first used for is a name label, where the lines are simply the
rows of the map. A page needs more, and that is what this module adds:

- **Lines** (``lines_in``): each region of the map is a line's core, which the detector draws
  narrower than the letters; it is grown back by as much as the detector shrank it (the rule
  PaddleOCR's own code uses), and pieces of one line side by side are joined. A picture of a
  slide is seen at its own size, which is enough for a footer's small letters; a small one is
  enlarged first.
- **What isn't text** is left out: regions the detector isn't sure of, specks, and lines the
  recognizer reads with little confidence or reads as no letter or digit (a photo, an arrow, the
  mouse pointer).
- **Capital I** (``capital_i``): in a sans-serif font a capital I looks much like a lower-case
  l, and the recognizer reads "AI" as "Al" and "APIs" as "APls". A few such readings are put
  right, narrowly, so that a search for "AI" finds the slide.
- **Reading order** (``order``): the page is cut where its lines leave a gap all the way across
  it, again and again, the widest gap first: between a title and what is under it, between two
  columns, then down each column. A gap from left to right that runs between two paragraphs of
  one column, beside the end of a shorter column, is not cut at first, so the longer column is
  read to its end before the shorter one. Columns are cut first only where their gap is clearly
  wider than the widest from left to right, so a diagram's boxes are read a row of boxes at a
  time. Where the two sides of a gap between columns hold three rows or more of lines of one
  size, at the same heights and none running on under another, they are a table and are read
  row by row instead, each row on one line of text, its cells two spaces apart.

A reader that is nothing more than a ``screenread.TextReader`` (a stand-in in the tests) is given
the whole picture to ``read``, and its lines are put in reading order the same way.
"""

from __future__ import annotations

import re

import numpy as np

#: A pixel of the detector's map is in a line's core from this probability up (as for labels).
CORE = 0.3
#: A region of the map is kept when its pixels are this likely on average (PaddleOCR's own
#: threshold for a box).
SURE_REGION = 0.6
#: A core is grown by its area times this over its perimeter (PaddleOCR's "unclip ratio").
UNCLIP = 1.5
#: A picture whose longer side is shorter than this is enlarged before lines are looked for.
SMALL = 1000
#: The recognizer reads lines of like width this many at a time.
BATCH = 4
#: Lines the recognizer reads with less confidence than this are left out: mostly the tiny print
#: of a screenshot or a map, garbled. (On drawn slides no word is lost to it.)
SURE_TEXT = 0.7
#: Two pieces of one line are joined when the gap between them is at most this share of their height.
JOIN = 0.5
#: A gap between columns is at least this many times as wide as the lines are high.
GUTTER = 1.0
#: Where a page has both, it is cut between columns first if that gap is this many times as wide
#: as the one across: space between columns is wider than space between parts of a column.
WIDER = 1.5
#: How many of the widest gaps from left to right are tried for a clean cut.
CANDIDATES = 8
#: Two lines are at the same height when they overlap by this share of the lower one's height.
SAME_ROW = 0.6
#: The lines on the two sides of a gap are a table's rows when this share of them sit at the
#: same height as one on the other side.
TABLE = 0.8
#: ...and there are at least this many rows on each side, and that share of the lines are within
#: this share of the same height.
TABLE_ROWS = 3
SAME_SIZE = 0.2
#: A line runs on under another when the gap between them is at most this share of its height.
RUN_ON = 0.5
#: The cells of a row of a table, joined into one line of text.
CELLS = "  "

Box = tuple[int, int, int, int]


def read(picture: np.ndarray, reader) -> str:
    """picture: a slide, height x width x 3, RGB, 8 bits. reader: the app's text reader
    (screenread.TextReader; App.reader). Returns the words on the slide in reading order, one
    line of the slide to a line of text, "" if it has none."""
    if picture is None or picture.ndim not in (2, 3) or min(picture.shape[:2]) < 8:
        return ""
    picture = np.ascontiguousarray(np.dstack([picture] * 3) if picture.ndim == 2 else picture[..., :3], dtype=np.uint8)
    if hasattr(reader, "likely") and hasattr(reader, "recognize"):
        found = _read_page(picture, reader)
    else:
        found = [(line.text, line.box) for line in reader.read(picture) if _is_text(line.text, line.score)]
    if not found:
        return ""
    texts, boxes = zip(*((capital_i(text), box) for text, box in found))
    return "\n".join(CELLS.join(texts[i] for i in row) for row in order(list(boxes)))


def _read_page(picture: np.ndarray, reader) -> list[tuple[str, Box]]:
    """The lines of a page read with a reader that gives its detector's map and its recognizer
    separately (``PaddleReader``)."""
    from PIL import Image

    height, width, _ = picture.shape
    scale = 2 if max(height, width) < SMALL else 1
    seen = picture if scale == 1 else np.asarray(Image.fromarray(picture).resize((width * scale, height * scale), Image.BICUBIC))
    boxes = lines_in(reader.likely(seen))
    if not boxes:
        return []
    read = reader.recognize([seen[y0:y1, x0:x1] for x0, y0, x1, y1 in boxes], batch=BATCH)
    return [(text, tuple(-(-v // scale) if k >= 2 else v // scale for k, v in enumerate(box)))
            for box, (text, sure) in zip(boxes, read) if _is_text(text, sure)]


def _is_text(text: str, sure: float) -> bool:
    """Whether a line read is worth keeping: read with confidence, with a letter or a digit in
    it, and more than one character (a single one is mostly a mark that looks like a letter: the
    mouse pointer, a text cursor, an arrowhead)."""
    return sure >= SURE_TEXT and len(text.strip()) > 1 and any(c.isalnum() for c in text)


# ---------------------------------------------------------------------------------------------
# Capital I read as a lower-case l

_WORD = re.compile(r"[A-Za-z]+")
_CAPITALS = re.compile(r"([A-Z]*[A-Z]l[A-Z]*)(s?)")


def capital_i(text: str) -> str:
    """A line read with the capital I's that came out as a lower-case l put back, in the few
    words where an I is far likelier than an l. Two kinds of word are changed:

    - A word of capitals with one l among them, after a capital, two capitals or more besides
      it, and perhaps an "s" at its end: "CAl" is "CAI", "APls" is "APIs", "GUl" is "GUI". Not
      "All" (two), "Cl" (one capital: chlorine), "Als", or a word touching a digit ("4Al").
    - "Al" by itself, which is "AI" before a word in lower case ("Al is", "Al at the edge"),
      before a hyphen and a lower-case word ("Al-driven"), before punctuation, and at the end of
      the line. It stays "Al" before a capitalized word ("Al Gore", and "Al-Hassan"), which may be
      a name, and next to a number ("Al 6061", "Al2O3"), which may be aluminium.

    What it gets wrong: "AI" before a capitalized word ("AI Strategy") stays "Al"; a person
    called Al before a word in lower case or punctuation ("Al, Bob and Carol"), or at the end of
    a line, becomes "AI"; a word of capitals the recognizer really did read with a lower-case l
    (an "SQL" read as "SQl") gets an I. Digits are left alone: an "I7" read as "17" looks like
    any other number.
    """
    def fix(match: re.Match) -> str:
        word, start, end = match.group(), match.start(), match.end()
        before, after = text[start - 1:start], text[end:end + 1]
        if before.isdigit() or after.isdigit():
            return word
        if word == "Al":
            rest = text[end:]
            if re.match(r"-[a-z]", rest) or re.match(r"\s+[a-z]", rest) or not re.match(r"\s*\w|-", rest):
                return "AI"
            return word
        capitals = _CAPITALS.fullmatch(word)
        if capitals and sum(c.isupper() for c in capitals[1]) >= 2:
            return capitals[1].replace("l", "I") + capitals[2]
        return word

    return _WORD.sub(fix, text)


# ---------------------------------------------------------------------------------------------
# Lines


def lines_in(likely: np.ndarray) -> list[Box]:
    """The lines of text in a page's map from the detector (``PaddleReader.likely``), as boxes
    round their letters, top to bottom."""
    from scipy import ndimage

    height, width = likely.shape
    labels, count = ndimage.label(likely >= CORE)
    boxes = []
    for number, where in enumerate(ndimage.find_objects(labels), 1):
        if where is None:
            continue
        ys, xs = where
        inside = labels[where] == number
        area = int(inside.sum())
        tall, wide = ys.stop - ys.start, xs.stop - xs.start
        if tall < 2 or wide < 3 or float(likely[where][inside].mean()) < SURE_REGION:
            continue
        grow = area * UNCLIP / (2 * (tall + wide))
        boxes.append((max(int(xs.start - grow), 0), max(int(ys.start - grow), 0),
                      min(int(np.ceil(xs.stop + grow)), width), min(int(np.ceil(ys.stop + grow)), height)))
    return sorted(_join(boxes), key=lambda b: (b[1], b[0]))


def _join(boxes: list[Box]) -> list[Box]:
    """Pieces of one line side by side, joined: of like height, at the same height, close. Each
    box is set against the lines made so far, left to right, until a pass joins nothing."""
    def joins(a: Box, b: Box) -> bool:
        low, high = sorted((a[3] - a[1], b[3] - b[1]))
        return high <= 1.5 * low and _overlap(a, b) >= SAME_ROW * low and max(a[0], b[0]) - min(a[2], b[2]) <= JOIN * low

    while True:
        lines: list[Box] = []
        for box in sorted(boxes):
            for k, line in enumerate(lines):
                if joins(line, box):
                    lines[k] = (min(line[0], box[0]), min(line[1], box[1]), max(line[2], box[2]), max(line[3], box[3]))
                    break
            else:
                lines.append(box)
        if len(lines) == len(boxes):
            return lines
        boxes = lines


# ---------------------------------------------------------------------------------------------
# Reading order


def _overlap(a: Box, b: Box) -> int:
    """How far two boxes overlap from top to bottom."""
    return min(a[3], b[3]) - max(a[1], b[1])


def _gaps(boxes: list[Box], axis: int) -> list[tuple[int, float]]:
    """The gaps across all the boxes, left to right (axis 0) or top to bottom (axis 1): how wide
    each is and where its middle is, the widest first."""
    spans = sorted((b[axis], b[axis + 2]) for b in boxes)
    gaps = []
    reach = spans[0][1]
    for start, end in spans[1:]:
        if start > reach:
            gaps.append((start - reach, (start + reach) / 2))
        reach = max(reach, end)
    return sorted(gaps, reverse=True)


def _beside(boxes: list[Box], piece: list[int], other: list[int], gutter: float) -> bool:
    """Whether a line of ``piece`` is wholly to one side of all of ``other``, a column's gap away,
    where ``other`` is more than one line: a column beside the one ``other`` continues. (One line,
    such as a footer, continues no column.)"""
    if len(other) < 2:
        return False
    left, right = min(boxes[i][0] for i in other), max(boxes[i][2] for i in other)
    return any(boxes[i][0] >= right + gutter or boxes[i][2] <= left - gutter for i in piece)


def _rows(boxes: list[Box], indices: list[int]) -> list[list[int]]:
    """Boxes in rows, top to bottom, each left to right: a box joins the row it overlaps enough."""
    rows: list[list[int]] = []
    for i in sorted(indices, key=lambda i: (boxes[i][1] + boxes[i][3], boxes[i][0])):
        b = boxes[i]
        for row in rows:
            top, bottom = min(boxes[j][1] for j in row), max(boxes[j][3] for j in row)
            if min(b[3], bottom) - max(b[1], top) >= SAME_ROW * min(b[3] - b[1], bottom - top):
                row.append(i)
                break
        else:
            rows.append([i])
    return [sorted(row, key=lambda i: boxes[i][0]) for row in rows]


def _table(boxes: list[Box], left: list[int], right: list[int]) -> bool:
    """Whether the lines either side of a gap are a table's cells: rows of them, enough to be a
    table, at the same heights on both sides, none running on under another."""
    if min(len(_rows(boxes, left)), len(_rows(boxes, right))) < TABLE_ROWS:
        return False
    # A table's lines are of one size; a diagram's boxes have a name and smaller words under it.
    heights = np.array([boxes[i][3] - boxes[i][1] for i in left + right])
    if np.mean(np.abs(heights - np.median(heights)) <= SAME_SIZE * np.median(heights)) < TABLE:
        return False

    def matched(i: int, others: list[int]) -> bool:
        return any(_overlap(boxes[i], boxes[j]) >= SAME_ROW * min(boxes[i][3] - boxes[i][1], boxes[j][3] - boxes[j][1]) for j in others)

    alike = sum(matched(i, right) for i in left) + sum(matched(j, left) for j in right)
    return alike >= TABLE * (len(left) + len(right)) and not _wrapped(boxes, left) and not _wrapped(boxes, right)


def _wrapped(boxes: list[Box], side: list[int]) -> bool:
    """Whether lines run on under one another on this side, as a paragraph's do: then the two
    sides are columns (or boxes of text side by side), whatever heights their lines are at."""
    def runs_on(a: Box) -> bool:
        high = a[3] - a[1]
        return any(b[1] > a[1] + high // 2 and b[1] - a[3] <= RUN_ON * high and min(a[2], b[2]) - max(a[0], b[0]) >= 0.5 * min(a[2] - a[0], b[2] - b[0])
                   for b in (boxes[j] for j in side))

    return sum(runs_on(boxes[i]) for i in side) * 3 >= len(side)


def order(boxes: list[Box]) -> list[list[int]]:
    """The reading order of a page's lines, given their boxes: a list of lines of text, each the
    indices of the boxes on it, left to right (several only in a table's row)."""
    out: list[list[int]] = []
    todo = [list(range(len(boxes)))] if boxes else []  # parts of the page still to be read, the next last
    while todo:
        indices = todo.pop()
        if len(indices) == 1:
            out.append(indices)
            continue
        part = [boxes[i] for i in indices]
        high = float(np.median([b[3] - b[1] for b in part]))
        across = _gaps(part, 0)[:1]
        # A gap from top to bottom is a clean cut unless one side has a column the other doesn't
        # reach: then it is a gap between paragraphs of one column, beside the end of another. The
        # widest clean one is taken, if it is at least half as wide as the widest of all.
        down, clean = None, False
        for gap in _gaps(part, 1)[:CANDIDATES]:
            if down and gap[0] < down[0] / 2:
                break
            above = [i for i in indices if boxes[i][3] <= gap[1]]
            below = [i for i in indices if boxes[i][3] > gap[1]]
            if not _beside(boxes, above, below, GUTTER * high) and not _beside(boxes, below, above, GUTTER * high):
                down, clean = gap, True
                break
            down = down or gap
        if across and across[0][0] >= GUTTER * high and (not clean or across[0][0] >= WIDER * down[0]):
            x = across[0][1]
            left = [i for i in indices if boxes[i][2] <= x]
            right = [i for i in indices if boxes[i][2] > x]
            if _table(boxes, left, right):
                out.extend(_rows(boxes, indices))
            else:
                todo += [right, left]
        elif down:
            todo += [[i for i in indices if boxes[i][3] > down[1]], [i for i in indices if boxes[i][3] <= down[1]]]
        else:
            # Lines that overlap both ways (or close pieces of one): rows, each read across.
            out.extend(_rows(boxes, indices))
    return out
