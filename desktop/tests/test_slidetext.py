"""Reading the words on a slide (slidetext.py): finding a page's lines in the detector's map, the
order they are read in, what is left out, and the two kinds of reader it is given.

The fast tests use no model: the boxes, maps and readers are made here. The one slow test reads
a slide drawn with invented words through the real models.
"""

from __future__ import annotations

import types
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from audiocool_desktop import screenread, slidetext
from audiocool_desktop.screenread import Line
from standins import FakeReader


def lines_of(boxes: list[tuple], rows: list[list[int]]) -> list[list[tuple]]:
    return [[boxes[i] for i in row] for row in rows]


def column(x: int, top: int, count: int, high: int = 20, pitch: int = 28, wide: int = 300) -> list[tuple]:
    return [(x, top + k * pitch, x + wide - (k % 3) * 40, top + k * pitch + high) for k in range(count)]


# ---------------------------------------------------------------------------------------------
# Reading order


def test_a_title_comes_first_then_each_column_from_the_top_and_the_footer_last():
    label = (80, 40, 220, 52)
    title = (80, 64, 900, 104)
    left = column(80, 140, 6)
    right = column(620, 150, 5, high=17, pitch=24, wide=260)  # a box of smaller text, its lines between the left's
    footer = (380, 660, 820, 674)
    boxes = [footer, *right, title, *left, label]  # in no particular order
    order = slidetext.order(boxes)
    assert lines_of(boxes, order) == [[b] for b in [label, title, *left, *right, footer]]
    # A footer at the left, under one column only, still comes after both.
    footer = (80, 660, 400, 674)
    boxes = [footer, *right, *left]
    assert lines_of(boxes, slidetext.order(boxes)) == [[b] for b in [*left, *right, footer]]


def test_a_column_that_ends_early_doesnt_cut_the_one_beside_it():
    title = (80, 60, 900, 100)
    # Bullets on the left with room between them, longer than the column on the right: under the
    # right one's end, the gaps between bullets run across the whole page.
    left = [box for k in range(5) for box in column(80, 140 + k * 90, 2, pitch=26, wide=420)]
    right = column(620, 140, 3, wide=300)
    boxes = [*right, *left, title]
    assert lines_of(boxes, slidetext.order(boxes)) == [[b] for b in [title, *left, *right]]


def test_a_narrow_gap_between_two_lines_of_a_box_doesnt_cut_through_the_columns():
    # The left column ends with a row of two notes lower than the box beside it; between two of
    # the box's lines there is a thin gap across the page, which isn't where to cut.
    left = [(100, 340, 450, 366), (100, 380, 530, 398), (100, 440, 560, 480), (110, 530, 330, 552), (350, 530, 600, 552)]
    right = [(700, 365, 980, 390), (720, 402, 950, 420), (720, 446, 930, 462), (735, 470, 890, 486), (735, 493, 860, 509), (735, 516, 880, 532)]
    footer, links = (427, 636, 806, 652), [(955, 598, 1185, 612), (955, 617, 1175, 632)]
    boxes = [footer, *links, *right, *left]
    notes = [left[3], left[4]]  # side by side, closer than a column's gap: one line
    assert lines_of(boxes, slidetext.order(boxes)) == [*[[b] for b in left[:3]], notes, *[[b] for b in [*right, footer, *links]]]


def test_a_tables_cells_are_read_row_by_row_and_each_row_is_one_line():
    title = (80, 60, 500, 100)
    cells = [[(80 + c * 260, 140 + r * 48, 80 + c * 260 + 120 + 30 * ((r + c) % 3), 160 + r * 48) for c in range(3)] for r in range(5)]
    boxes = [title, *[cell for row in reversed(cells) for cell in row]]
    assert lines_of(boxes, slidetext.order(boxes)) == [[title], *cells]


def test_boxes_of_text_side_by_side_are_read_box_by_box_though_their_lines_are_level():
    # Three cards in a row, each a heading and a paragraph wrapped under it: the lines of one
    # card are at the same heights as those of the next, but they run on, so it isn't a table.
    cards = [[(80 + c * 380, 140, 300 + c * 380, 158), *column(80 + c * 380, 166, 3, high=18, pitch=22, wide=300)] for c in range(3)]
    boxes = [box for card in reversed(cards) for box in card]
    assert lines_of(boxes, slidetext.order(boxes)) == [[b] for card in cards for b in card]


def test_a_few_labels_at_one_height_are_not_a_table():
    # A row of three boxes in a diagram, each a name and a line under it...
    boxes = [box for c in range(3) for box in [(100 + c * 400, 200, 260 + c * 400, 224), (90 + c * 400, 250, 290 + c * 400, 266)]]
    assert lines_of(boxes, slidetext.order(boxes)) == [[b] for b in boxes]
    # ...or two lines under it, smaller than the name.
    boxes = [box for c in range(3) for box in [(100 + c * 400, 200, 260 + c * 400, 224), (90 + c * 400, 250, 290 + c * 400, 266),
                                               (95 + c * 400, 280, 285 + c * 400, 296)]]
    assert lines_of(boxes, slidetext.order(boxes)) == [[b] for b in boxes]


def test_a_diagrams_boxes_are_read_row_by_row_when_the_rows_are_nearly_as_far_apart_as_the_columns():
    # Two rows of three boxes, each a name and a line under it, and a caption under them that
    # reaches across two of the columns.
    rows = [[box for c in range(3) for box in [(100 + c * 300, 200 + r * 150, 260 + c * 300, 224 + r * 150),
                                                (90 + c * 300, 250 + r * 150, 290 + c * 300, 266 + r * 150)]] for r in range(2)]
    caption = (90, 480, 600, 496)
    boxes = [caption, *rows[1], *rows[0]]
    assert lines_of(boxes, slidetext.order(boxes)) == [[b] for b in [*rows[0], *rows[1], caption]]


def test_pieces_of_one_line_and_lines_that_overlap_are_read_across_then_down():
    boxes = [(290, 100, 420, 120), (100, 102, 280, 121), (100, 140, 400, 160)]
    assert slidetext.order(boxes) == [[1, 0], [2]]
    assert slidetext.order([]) == [] and slidetext.order([(1, 2, 3, 4)]) == [[0]]


# ---------------------------------------------------------------------------------------------
# Lines in the detector's map


def test_lines_are_found_in_the_map_grown_back_round_their_letters():
    likely = np.zeros((300, 800), np.float32)
    likely[40:48, 50:650] = 0.9  # a line's core, 8 high
    likely[100:106, 60:300] = 0.9  # two columns whose lines are at different heights...
    likely[110:116, 420:700] = 0.9  # ...stay apart
    likely[160:166, 60:200] = 0.9  # two pieces of one line, close: joined
    likely[160:166, 206:330] = 0.9
    likely[220:226, 60:300] = 0.4  # a region the detector isn't sure of
    likely[260:262, 500:502] = 0.9  # a speck
    boxes = slidetext.lines_in(likely)
    assert len(boxes) == 4
    first = boxes[0]
    # Grown by the area over the perimeter, times 1.5: 8 x 600 -> about 6 on every side.
    assert first[0] in range(42, 46) and first[1] in range(33, 36) and first[2] in range(654, 658) and first[3] in range(54, 57)
    assert [b[0] < 70 for b in boxes] == [True, True, False, True]
    assert boxes[3][0] < 60 and boxes[3][2] > 330  # the pieces joined
    assert slidetext.lines_in(np.zeros((50, 50), np.float32)) == []


# ---------------------------------------------------------------------------------------------
# Readers


class PlainReader:
    """A reader that is only a TextReader: it gives back the lines it was told to."""

    name = "plain"

    def __init__(self, lines: list[Line]):
        self.lines = lines
        self.pictures = []

    def read(self, picture):
        self.pictures.append(picture.shape)
        return list(self.lines)


def test_a_plain_reader_is_given_the_whole_slide_and_its_lines_are_put_in_order():
    reader = PlainReader([
        Line("Second point under it", 0.95, (80, 190, 500, 210)),
        Line("Results so far", 0.97, (80, 60, 600, 100)),
        Line("First point of the slide", 0.9, (80, 150, 520, 170)),
        Line("A", 0.99, (300, 300, 312, 318)),  # the mouse pointer, read as a letter
        Line("~ -", 0.9, (400, 400, 440, 410)),  # an arrow
        Line("faint words", 0.3, (500, 500, 600, 520)),  # read without confidence
    ])
    picture = np.zeros((720, 1280, 3), np.uint8)
    assert slidetext.read(picture, reader) == "Results so far\nFirst point of the slide\nSecond point under it"
    assert reader.pictures == [(720, 1280, 3)]
    assert slidetext.read(picture, PlainReader([])) == ""
    assert slidetext.read(np.zeros((4, 900, 3), np.uint8), reader) == ""  # nothing to read in a sliver


@pytest.mark.parametrize("read, meant", [
    ("EWI Al-driven hardware: Al is an enabler", "EWI AI-driven hardware: AI is an enabler"),
    ("Then an Al-controlled mobile sensor network", "Then an AI-controlled mobile sensor network"),
    ("Investigate Al on-demand imagery", "Investigate AI on-demand imagery"),
    ("Commercial data → vendor APls", "Commercial data → vendor APIs"),
    ("social media / CAl (after legal)", "social media / CAI (after legal)"),
    ("Generative Al.", "Generative AI."),
    ("Al & ML", "AI & ML"),
    ("A new GUl", "A new GUI"),
])
def test_a_capital_i_read_as_a_lower_case_l_is_put_back(read, meant):
    assert slidetext.capital_i(read) == meant


@pytest.mark.parametrize("words", [
    "All of it", "ALL HANDS", "Also", "Although", "Ally", "Albert", "Alpha", "already all",
    "Al Gore spoke first",  # a name: before a capitalized word
    "Al-Hassan",
    "Al 6061 sheet", "Al2O3 coating", "4Al + 3O2", "Cl",  # aluminium, alumina, chlorine
    "Als", "SQL", "LLMs", "HTML",
    "I7, over I4", "edge (17, over 14)",  # digits are left as read
])
def test_words_that_only_look_like_a_misread_i_are_left_alone(words):
    assert slidetext.capital_i(words) == words


def test_the_slides_text_has_its_capital_is_put_back():
    reader = PlainReader([Line("Al at the edge", 0.9, (80, 60, 600, 100)), Line("Al Gore", 0.9, (80, 150, 400, 170))])
    assert slidetext.read(np.zeros((720, 1280, 3), np.uint8), reader) == "AI at the edge\nAl Gore"


def test_the_test_suites_stand_in_reader_reads_a_slide():
    picture = Image.new("RGB", (640, 360), (20, 24, 40))
    draw = ImageDraw.Draw(picture)
    draw.fontmode = "1"
    draw.text((40, 200), "Grace Hopper", fill=(255, 255, 255))
    draw.text((40, 40), "Ada Lovelace", fill=(255, 255, 255))
    assert slidetext.read(np.asarray(picture), FakeReader(["Ada Lovelace", "Grace Hopper"])) == "Ada Lovelace\nGrace Hopper"


class PageReader:
    """A reader with a map and a recognizer of its own, as PaddleReader has: its "detector" marks
    the middle of every light block of the picture, and its "recognizer" reads a cut as the grey
    of the block in it."""

    name = "page"

    def __init__(self):
        self.seen, self.cuts, self.batches = [], [], []

    def likely(self, picture):
        self.seen.append(picture.shape)
        light = picture.mean(axis=2) >= 100
        core = np.zeros(light.shape, np.float32)
        rows = np.flatnonzero(light.any(axis=1))
        for band in np.split(rows, np.flatnonzero(np.diff(rows) > 1) + 1):
            top, bottom = band[0], band[-1] + 1
            inner = slice(top + (bottom - top) * 3 // 10, bottom - (bottom - top) * 3 // 10)
            core[inner] = light[inner]
        return core

    def recognize(self, cuts, batch=None):
        self.batches.append(batch)
        self.cuts += [cut.shape for cut in cuts]
        read = []
        for cut in cuts:
            grey = int(np.median(cut[cut.mean(axis=2) >= 100][:, 0])) if (cut.mean(axis=2) >= 100).any() else 0
            read.append((f"line {grey}", 0.4 if grey == 150 else 0.9))
        return read


def test_a_reader_with_a_map_and_a_recognizer_has_the_page_cut_into_lines():
    picture = np.zeros((720, 1280, 3), np.uint8)
    picture[80:120, 100:900] = 250  # a title, 40 high
    picture[200:220, 100:500] = 200  # two columns
    picture[205:225, 700:1100] = 180
    picture[250:270, 100:480] = 190
    picture[400:420, 700:900] = 150  # read without confidence
    reader = PageReader()
    assert slidetext.read(picture, reader) == "line 250\nline 200\nline 190\nline 180"
    assert reader.seen == [(720, 1280, 3)] and reader.batches == [slidetext.BATCH]
    # Each line is cut out whole, though the map marked only its middle.
    high, wide, _ = reader.cuts[0]
    assert 40 <= high <= 48 and 800 <= wide <= 830


def test_a_small_slide_is_enlarged_before_its_lines_are_looked_for():
    picture = np.zeros((300, 480, 3), np.uint8)
    picture[40:52, 40:400] = 220
    picture[100:112, 40:300] = 200
    reader = PageReader()
    assert slidetext.read(picture, reader) == "line 220\nline 200"
    assert reader.seen == [(600, 960, 3)]


def test_the_paddle_reader_reads_cuts_in_batches_and_gives_them_back_in_order():
    # The recognizer stood in for: it "reads" each picture of a batch as the characters whose
    # numbers are its width in tens of pixels, so the text tells which cut it came from.
    reader = screenread.PaddleReader()
    calls = []

    def recognize(pixel_values):
        import torch

        calls.append(tuple(pixel_values.shape))
        logits = torch.zeros(pixel_values.shape[0], 6, 5)
        for i in range(pixel_values.shape[0]):
            wide = int((pixel_values[i, 0, 0] != 0).sum())  # the cut's width, before the padding
            logits[i, 0, min(wide // 100, 4)] = 1  # one character, then "nothing here"
            logits[i, 1:, 0] = 1
        return types.SimpleNamespace(last_hidden_state=logits)

    reader._find, reader._recognize, reader._characters = object(), recognize, ["", "a", "b", "c", "d"]
    cuts = [np.full((48, w, 3), 255, np.uint8) for w in (420, 130, 330, 240, 30)]
    together = reader.recognize(cuts)
    assert [text for text, _ in together] == ["d", "a", "c", "b", ""] and calls == [(5, 3, 48, 420)]
    calls.clear()
    assert reader.recognize(cuts, batch=2) == together
    assert sorted(call[0] for call in calls) == [1, 2, 2] and max(call[3] for call in calls) == 420
    assert min(call[3] for call in calls) == reader.line_width  # the narrow ones are padded to its least width only
    assert reader.recognize([]) == []


# ---------------------------------------------------------------------------------------------
# The real models


FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")


@pytest.mark.slow
@pytest.mark.skipif(not FONT.exists(), reason="needs the DejaVu Sans font")
def test_the_real_models_read_a_drawn_slide():
    from PIL import ImageFont

    picture = Image.new("RGB", (1366, 768), (14, 22, 52))
    draw = ImageDraw.Draw(picture)
    title = ImageFont.truetype(str(FONT), 40)
    body = ImageFont.truetype(str(FONT), 22)
    small = ImageFont.truetype(str(FONT), 11)
    drawn = ["Harbor survey plans for the winter", "Measure the river depth at four stations",
             "Compare the samples with last season", "Budget $2.4M across three phases",
             "Field crews start in March 2027", "Reports go to the board each quarter",
             "Prepared for the planning group, not for release"]
    draw.text((100, 80), drawn[0], font=title, fill=(240, 240, 245))
    for k, line in enumerate(drawn[1:4]):
        draw.text((100, 200 + 44 * k), line, font=body, fill=(230, 232, 240))
    draw.rectangle((740, 190, 1270, 300), fill=(235, 238, 245), outline=(120, 160, 255))
    for k, line in enumerate(drawn[4:6]):
        draw.text((760, 210 + 40 * k), line, font=body, fill=(30, 30, 30))  # dark letters in a light box
    draw.text((470, 730), drawn[6], font=small, fill=(170, 176, 190))
    text = slidetext.read(np.asarray(picture), screenread.PaddleReader())
    assert text.split("\n") == drawn
