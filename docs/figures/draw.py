#!/usr/bin/env python3
"""Draw the figures of the record of tests (docs/EVALUATION.md) as SVG files for GitHub.

`figures.json`, beside this file, holds every figure's words and numbers. This script draws each
figure twice, `<id>-light.svg` and `<id>-dark.svg`, because GitHub shows a Markdown image as it is
and picks between the two by its own theme:

    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="figures/<id>-dark.svg">
      <img src="figures/<id>-light.svg" alt="...the figure's alt...">
    </picture>

It uses Python's standard library only, as the repository takes no new dependencies, and writes
the same bytes on every run: nothing in a file depends on the date, the machine or chance.

    python3 docs/figures/draw.py          # write both files of every figure
    python3 docs/figures/draw.py --check  # write nothing; exit 1, saying why, if a file on disk
                                          # is not what would be written, or a number is not in
                                          # the page of the record it is said to come from

Importing it does nothing; a test can call `figures()`, `render(figure, mode)` and `check()`
(a list of complaints, empty when all is well).

Adding a figure
---------------
1. Add an entry to the "figures" list of figures.json. Every entry has:
   - `id`: the files' names (`<id>-light.svg`, `<id>-dark.svg`); lower case and hyphens.
   - `form`: one of the forms below.
   - `title`: the finding, as a sentence. No stronger than the numbers.
   - `sub`: what is measured, on what, and "Shorter is better." or "Longer is better."
   - `footer`: the data and the mark (Automated, Agent-run, Agent-checked, Person-checked).
   - `alt`: one or two plain sentences giving the finding and the main numbers.
   - `facts` (any form, optional): one to three small tiles under the plot, each
     {"big": "0.97", "label": "...", "mark": "...", "values": [value, ...]}.
2. Every number drawn is a value: {"v": "17.69", "from": "docs/evaluation/word-times.md",
   "quote": "17.69 / 16.29 / 16.30 %"}. `v` is the string exactly as the record writes it
   (never rounded or recomputed); `from` is the page of the record it is in, a path from the
   top of the repository; `quote` is a few words of that page around it, copied exactly (line
   breaks don't matter), so that the check finds this number and not another one that happens
   to be written the same way. A value that is a sum of whole counts gives its parts instead,
   {"v": "109", "sum": [value, ...]}, and the figure draws the parts too; a count of things
   lists them, {"v": "8", "count": [value, ...]}, each item a value whose `v` is the thing's
   name; a statement of none lists where the record says so, {"v": "0", "basis": [value, ...]}.
   Where a value sits beside text that is drawn (a tile, a fact, a board's count), its `v` must
   be in that text, and the check says so if it isn't.
3. Run `python3 docs/figures/draw.py`, look at both files in a browser at full width and at about
   350 px (a phone), then run it with `--check`.
4. Paste the <picture> markup above into the page, with the figure's `alt`.

The forms
---------
- `tiles`: headline numbers in a row that wraps. `tiles`: [{"value": value, "label": "...",
  "parts": "...", "values": [the values in parts]}]; `per_row` (default 3). A tile may have a
  `word` (a name, drawn smaller) instead of a `value`, then a `note` under it, and a `text`
  after its `label`: the data sets and the marks are drawn so.
- `bars`: horizontal bars on one axis. `series`: [{"name", "key" (a letter, optional), "color"}]
  (a legend is drawn for two or more); `unit` (" %"); `axis`: {"max", "step"}; `rows`:
  [{"label", "sub", "note", "highlight", "values"}], or `sections`: [{"title", "note", "rows"}].
  A row's `values` has one value for each series; with `panels`: [{"name"}] (side by side, one
  scale) it has a list of them for each panel. `label_width` sets the names' column.
- `progress`: "this much of that much". `rows`: [{"label", "sub", "note", "color", "done": value,
  "of": value (the whole) or "rest": value (what is still to come), "text": "51.8 s of 74.9 s"}];
  every track is its row's own whole; `text` is drawn at the end and must hold the numbers.
- `ranges`: spans on one axis, both ends written. `series` for the legend, `unit`, `axis`,
  `rows`: [{"label", "sub", "note", "color", "lo": value, "hi": value}].
- `board`: pass-or-fail checks. `tiles`: [{"status": "passed" | "fixed" | "failed" |
  "unfinished", "what", "count", "mark", "values"}]; the status is drawn as an icon and a word.
- `flow`: boxes in a row with arrows between them. `steps`: [{"head", "text", "highlight", "tag",
  "values"}]; `per_row` (default 4) wraps longer flows onto further rows.
- `grid`: who can do what. `columns`: ["Open it", "Edit it", ...] (names of actions; they wrap);
  `states`: {"own": {"kind": "partly", "word": "Only their own"}, ...}, each of a kind among
  yes, partly, no and na (does not apply); `rows`: [{"label", "sub", "cells": [...]}], one cell
  for each column, a state's key or {"state": key, "word": "..."} to word it otherwise. A cell is
  drawn as its kind's icon with its word under it, never colour alone. Keep to a few columns:
  five fit a phone's width, and a grid with more breaks into bands of at most five (`per_band`),
  each with the rows' names again. A grid's cells are read from the code, not the record:
  `cites` names the modules they come from, and a number in its words (a limit's default, say)
  is a value whose `from` is the module that sets it, in a row's `values`.

Colours are by role (`grey` for the way things are today, `orange`, `blue`) and come from
THEMES below, checked with the dataviz skill's palette validator against each card's surface
(see the notes kept with the charts). Text never wears a series colour.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
DATA = HERE / "figures.json"
MODES = ("light", "dark")
FORMS = ("tiles", "bars", "progress", "ranges", "board", "flow", "grid")
GRID_KINDS = ("yes", "partly", "no", "na")
STATUSES = ("passed", "fixed", "failed", "unfinished")

W = 880          # the viewBox's width; GitHub's text column is about 830 px and scales it down
PAD = 28         # the card's inner margin
FONT = '-apple-system, "Segoe UI", Helvetica, Arial, sans-serif'

# Type sizes, used both in the style sheet and in the layout, and the line height of each. None is
# under 13 px at full width; the values, names and titles are larger, because on a phone GitHub
# shows the figure at about 350 px, some four tenths of its size.
S_TITLE, S_SUB, S_LEG, S_HEAD, S_RSUB, S_VAL, S_KEY, S_TICK, S_NOTE, S_FOOT = \
    24, 16, 16, 18, 15, 20, 14, 14, 15, 14
S_BIG, S_FACT, S_BODY, S_TAG = 42, 24, 16, 14


def lh(size: float) -> int:
    """The line height for a type size."""
    return round(size * 1.34)


# Each mode's card, inks and marks. The card draws its own surface so that a figure reads on
# GitHub's white, dark (#0d1117) and dimmed (#22272e) pages alike. Series colours are the page
# the owner liked (grey for today's way, orange, blue); a track is a pale step of its fill's hue.
# Status colours are a separate set, always drawn with an icon and a word.
THEMES = {
    "light": {
        "card": "#ffffff", "edge": "#d8d8d8", "tile": "#f9f9f9", "wash": "#f2f2f2",
        "ink": "#191919", "ink2": "#666666", "grid": "#e7e7e7", "axis": "#c2c2c2",
        "series": {"grey": "#8a8a8a", "orange": "#f47230", "blue": "#257de0"},
        "track": {"grey": "#e7e7e7", "orange": "#fde3d3", "blue": "#cce3fd"},
        "status": {"passed": "#0aac23", "fixed": "#fbb315", "failed": "#dc3c3d",
                   "unfinished": "#f18a59"},
        "on_status": {"passed": "#ffffff", "fixed": "#0b0b0b", "failed": "#ffffff",
                      "unfinished": "#0b0b0b"},
    },
    "dark": {
        "card": "#191919", "edge": "#3a3a3a", "tile": "#111111", "wash": "#252525",
        "ink": "#efefef", "ink2": "#adadad", "grid": "#303030", "axis": "#474747",
        "series": {"grey": "#8f8f8f", "orange": "#e76624", "blue": "#338ced"},
        "track": {"grey": "#303030", "orange": "#5a2a12", "blue": "#0f3d73"},
        "status": {"passed": "#0aac23", "fixed": "#fbb315", "failed": "#dc3c3d",
                   "unfinished": "#f18a59"},
        "on_status": {"passed": "#ffffff", "fixed": "#0b0b0b", "failed": "#ffffff",
                      "unfinished": "#0b0b0b"},
    },
}
STATUS_WORDS = {"passed": "Passed", "fixed": "Failed, then fixed", "failed": "Failed",
                "unfinished": "Not finished"}


# -- text -------------------------------------------------------------------------------------
# The standard library cannot measure type, so widths are estimated from Helvetica's (Arial's)
# advance widths in thousandths of an em, and then made 5 % wider to allow for San Francisco,
# Segoe UI and the like. Too wide an estimate only leaves room; the renders are the real check.
_REG = dict(zip(" !\"#$%&'()*+,-./0123456789:;<=>?@", [278, 278, 355, 556, 556, 889, 667, 191,
            333, 333, 389, 584, 278, 333, 278, 278] + [556] * 10 + [278, 278, 584, 584, 584, 556,
            1015]))
_REG.update(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", [667, 667, 722, 722, 667, 611, 778, 722, 278, 500,
            667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]))
_REG.update(zip("abcdefghijklmnopqrstuvwxyz", [556, 556, 500, 556, 556, 278, 556, 556, 222, 222,
            500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500]))
_BOLD = dict(_REG)
_BOLD.update(zip("abcdefghijklmnopqrstuvwxyz", [556, 611, 556, 611, 556, 333, 611, 611, 278, 278,
             556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500]))
_BOLD.update(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", [722, 722, 722, 722, 667, 611, 778, 722, 278, 556,
             722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]))
_BOLD.update({"'": 238, '"': 474, "?": 611, "!": 333, ":": 333, ";": 333})


def text_width(s: str, size: float, bold: bool = False) -> float:
    table = _BOLD if bold else _REG
    return sum(table.get(ch, 600) for ch in s) / 1000 * size * 1.05


def wrap(s: str, size: float, bold: bool, width: float) -> list:
    """Greedy word wrap of s into lines no wider than width (by the estimate above)."""
    out, line = [], ""
    for word in s.split():
        trial = word if not line else line + " " + word
        if line and text_width(trial, size, bold) > width:
            out.append(line)
            line = word
        else:
            line = trial
    if line:
        out.append(line)
    return out


def text_height(s: str, size: float, bold: bool, width: float) -> int:
    return len(wrap(s, size, bold, width)) * lh(size)


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def num(x: float) -> str:
    """A coordinate, to a tenth, without trailing zeros, so that the files stay small and stable."""
    s = f"{x:.1f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def value_of(v: dict) -> float:
    return float(v["v"].replace(",", ""))


# -- the canvas -------------------------------------------------------------------------------
class Canvas:
    """SVG elements in two layers: what lies behind (washes, grid) and the marks and text."""

    def __init__(self):
        self.back, self.front = [], []

    def text(self, x, y, s, cls, anchor="start"):
        a = "" if anchor == "start" else f' text-anchor="{anchor}"'
        self.front.append(f'<text x="{num(x)}" y="{num(y)}" class="{cls}"{a}>{esc(s)}</text>')

    def rect(self, x, y, w, h, fill, rx=0, stroke=None, sw=1, back=False):
        r = f' rx="{num(rx)}"' if rx else ""
        st = f' stroke="{stroke}" stroke-width="{num(sw)}"' if stroke else ""
        (self.back if back else self.front).append(
            f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}"{r} fill="{fill}"{st}/>')

    def line(self, x1, y1, x2, y2, stroke, sw=1):
        self.back.append(f'<path d="M{num(x1)} {num(y1)}L{num(x2)} {num(y2)}" stroke="{stroke}" '
                         f'stroke-width="{num(sw)}"/>')

    def path(self, d, fill="none", stroke=None, sw=None, extra=""):
        st = f' stroke="{stroke}" stroke-width="{num(sw)}"' if stroke else ""
        self.front.append(f'<path d="{d}" fill="{fill}"{st}{extra}/>')

    def circle(self, cx, cy, r, fill):
        self.front.append(f'<circle cx="{num(cx)}" cy="{num(cy)}" r="{num(r)}" fill="{fill}"/>')


def lines(c, x, y, s, cls, size, bold, width, anchor="start"):
    """Draw s wrapped to width from the top y; return the y under the last line."""
    h = lh(size)
    for ln in wrap(s, size, bold, width):
        c.text(x, y + (h - size) / 2 + size * 0.8, ln, cls, anchor)
        y += h
    return y


def mid(y, h, size):
    """The baseline that centres text of a size on a band from y, h high."""
    return y + h / 2 + size * 0.36


def bar_path(x0, y, x1, h, r=4):
    """A horizontal bar, square at its baseline x0 and rounded (r) at its data end x1."""
    w = x1 - x0
    if w <= 0:
        return None
    r = min(r, w, h / 2)
    return (f"M{num(x0)} {num(y)}H{num(x1 - r)}A{num(r)} {num(r)} 0 0 1 {num(x1)} {num(y + r)}"
            f"V{num(y + h - r)}A{num(r)} {num(r)} 0 0 1 {num(x1 - r)} {num(y + h)}H{num(x0)}Z")


def nice_axis(vmax: float, axis: dict) -> tuple:
    """The axis's top and step: the figure's own if it gives them, else a round step."""
    if axis.get("max") and axis.get("step"):
        return float(axis["max"]), float(axis["step"])
    for step in (1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000):
        top = step * -(-vmax // step)
        if top / step <= 6:
            return float(top), float(step)
    return float(vmax), float(vmax)


def tick_label(t: float, unit: str) -> str:
    return (str(int(t)) if t == int(t) else f"{t:g}") + unit


def ticks(c, sx, low, top_v, step, unit, plotw, y, segments, th):
    """The grid and its labels: a hairline at each step, darker at zero, behind the marks; a
    label only where there is room for it, and the unit on the last label alone."""
    n = int(round((top_v - low) / step))
    widest = text_width(tick_label(top_v, ""), S_TICK) + 16
    every = 1
    while plotw * step / (top_v - low) * every < widest:
        every += 1
    for i in range(n + 1):
        t = low + i * step
        for a, b in segments:
            c.line(sx(t), a, sx(t), b, th["axis"] if t == 0 else th["grid"])
        if i % every == 0:
            last = i + every > n
            c.text(sx(t), y + 18, tick_label(t, unit if last else ""), "x", "middle")


# -- the parts every figure has -----------------------------------------------------------------
def header(c, fig, th):
    y = PAD - 4
    y = lines(c, PAD, y, fig["title"], "t", S_TITLE, True, W - 2 * PAD) + 4
    y = lines(c, PAD, y, fig["sub"], "s", S_SUB, False, W - 2 * PAD)
    return y + 16


def legend(c, series, y, th):
    """A swatch, the series' key in bold and its name, for two or more series; wraps if need be."""
    x, row = PAD, lh(S_LEG) + 4
    for s in series:
        key = (s["key"] + ": ") if s.get("key") else ""
        w = 20 + text_width(key, S_LEG, True) + text_width(s["name"], S_LEG) + 26
        if x > PAD and x + w > W - PAD:
            x, y = PAD, y + row
        c.rect(x, y + (row - 13) / 2 - 1, 13, 13, th["series"][s["color"]], rx=3)
        tx = x + 20
        if key:
            c.text(tx, mid(y - 1, row, S_LEG), key.strip(), "gb")
            tx += text_width(key, S_LEG, True)
        c.text(tx, mid(y - 1, row, S_LEG), s["name"], "g")
        x += w
    return y + row + 14


def facts(c, fig, y, th):
    items = fig.get("facts") or []
    if not items:
        return y
    y += 4
    n, gap = len(items), 14
    w = (W - 2 * PAD - gap * (n - 1)) / n
    inner = w - 30

    def height(f):
        h = 14 + text_height(f["big"], S_FACT, True, inner) + 2 + text_height(f["label"], S_NOTE, False, inner)
        if f.get("mark"):
            h += 6 + text_height(f["mark"], S_FOOT, False, inner)
        return h + 14
    h = max(height(f) for f in items)
    for i, f in enumerate(items):
        x = PAD + i * (w + gap)
        c.rect(x, y, w, h, th["tile"], rx=8, stroke=th["edge"])
        yy = lines(c, x + 15, y + 14, f["big"], "fb", S_FACT, True, inner) + 2
        yy = lines(c, x + 15, yy, f["label"], "pn", S_NOTE, False, inner)
        if f.get("mark"):
            lines(c, x + 15, yy + 6, f["mark"], "f", S_FOOT, False, inner)
    return y + h + 10


def footer(c, fig, y, th):
    if not fig.get("footer"):
        return y
    return lines(c, PAD, y + 6, fig["footer"], "f", S_FOOT, False, W - 2 * PAD)


# -- the forms ----------------------------------------------------------------------------------
def _section_head(c, sec, y):
    """A section's name and note, across the card."""
    if not sec.get("title"):
        return y
    y = lines(c, PAD, y, sec["title"], "h", S_HEAD, True, W - 2 * PAD)
    if sec.get("note"):
        y = lines(c, PAD, y, sec["note"], "n", S_NOTE, False, W - 2 * PAD)
    return y + 10


def _row_label(c, row, x, y, width, with_note=False):
    """A row's name in bold, what it is under it, and (in bars) its note; the height used."""
    yy = lines(c, x, y, row["label"], "h", S_HEAD, True, width)
    if row.get("sub"):
        yy = lines(c, x, yy, row["sub"], "r", S_RSUB, False, width)
    if with_note and row.get("note"):
        yy = lines(c, x, yy + 4, row["note"], "n", S_NOTE, False, width)
    return yy - y


def _label_height(row, width, with_note=False):
    h = text_height(row["label"], S_HEAD, True, width)
    if row.get("sub"):
        h += text_height(row["sub"], S_RSUB, False, width)
    if with_note and row.get("note"):
        h += 4 + text_height(row["note"], S_NOTE, False, width)
    return h


def _sections(fig):
    return fig.get("sections") or [{"rows": fig["rows"]}]


def _tile_lines(t):
    """A tile's text under its headline, top to bottom: (words, class, size, bold, space above)."""
    out = []
    if t.get("note"):
        out.append((t["note"], "n", S_NOTE, False, 0))
    if t.get("label"):
        out.append((t["label"], "hb", S_BODY, True, 6 if t.get("word") else 0))
    if t.get("text"):
        out.append((t["text"], "p", S_BODY, False, 2 if t.get("label") else 6))
    if t.get("parts"):
        out.append((t["parts"], "f", S_FOOT, False, 6))
    return out


def draw_tiles(c, fig, y, th):
    per, gap = fig.get("per_row", 3), 14
    w = (W - 2 * PAD - gap * (per - 1)) / per
    inner = w - 32
    tiles = fig["tiles"]

    def head(t):
        # A number is drawn large on one line; a word (a name) smaller, and wrapped if need be.
        if t.get("word"):
            return text_height(t["word"], S_FACT, True, inner) + 2
        return S_BIG + 10

    def height(t):
        h = 16 + head(t)
        for words, _, size, bold, space in _tile_lines(t):
            h += space + text_height(words, size, bold, inner)
        return h + 16
    for start in range(0, len(tiles), per):
        row = tiles[start:start + per]
        h = max(height(t) for t in row)
        for i, t in enumerate(row):
            x = PAD + i * (w + gap)
            c.rect(x, y, w, h, th["tile"], rx=10, stroke=th["edge"])
            if t.get("word"):
                lines(c, x + 16, y + 16, t["word"], "fb", S_FACT, True, inner)
            else:
                c.text(x + 16, y + 16 + S_BIG * 0.82, t["value"]["v"], "big")
            yy = y + 16 + head(t)
            for words, cls, size, bold, space in _tile_lines(t):
                yy = lines(c, x + 16, yy + space, words, cls, size, bold, inner)
        y += h + gap
    return y + 2


def draw_bars(c, fig, y, th):
    series = fig["series"]
    ns = len(series)
    panels = fig.get("panels") or [{}]
    npan = len(panels)
    unit = fig.get("unit", "")
    sections = _sections(fig)

    def cells(row):
        return row["values"] if fig.get("panels") else [row["values"]]

    allv = [v for sec in sections for row in sec["rows"] for p in cells(row) for v in p if v]
    bt = {1: 20, 2: 17}.get(ns, 15)          # thin bars, at most 24 px; thinner with more series
    bgap = 6
    block = ns * bt + (ns - 1) * bgap
    lw = fig.get("label_width", 260)
    keyw = 22 if any(s.get("key") for s in series) else 0
    vr = max(text_width(v["v"] + unit, S_VAL, True) for v in allv) + 12
    pgap = 30
    xs = PAD + lw + 16
    avail = W - PAD - xs
    pw = (avail - pgap * (npan - 1)) / npan
    plotw = pw - keyw - vr
    top_v, step = nice_axis(max(value_of(v) for v in allv), fig.get("axis", {}))
    x0s = [xs + p * (pw + pgap) + keyw for p in range(npan)]

    def sx(p, v):
        return x0s[p] + v / top_v * plotw

    if fig.get("panels"):
        for p, pan in enumerate(panels):
            lines(c, x0s[p] - keyw, y, pan["name"], "h", S_HEAD, True, pw)
        y += max(text_height(pan["name"], S_HEAD, True, pw) for pan in panels) + 10

    segments = []            # the stretches of the grid, one for each section
    for si, sec in enumerate(sections):
        y = _section_head(c, sec, y)
        seg_top = y - 6
        for ri, row in enumerate(sec["rows"]):
            row_h = max(_label_height(row, lw, True), block + 2)
            if row.get("highlight"):
                c.rect(PAD - 12, y - 7, W - 2 * PAD + 24, row_h + 14, th["wash"], rx=6, back=True)
            # The name's first line is centred on the first bar.
            _row_label(c, row, PAD, y + 2 + bt / 2 - lh(S_HEAD) / 2, lw, True)
            for p, cell in enumerate(cells(row)):
                for k, v in enumerate(cell):
                    by = y + 2 + k * (bt + bgap)
                    if keyw and series[k].get("key"):
                        c.text(x0s[p] - 7, mid(by, bt, S_KEY), series[k]["key"], "k", "end")
                    if not v:
                        continue
                    x1 = sx(p, value_of(v))
                    d = bar_path(x0s[p], by, x1, bt)
                    if d:
                        c.path(d, th["series"][series[k]["color"]])
                    c.text(x1 + 7, mid(by, bt, S_VAL), v["v"] + unit, "v")
            y += row_h
            if ri < len(sec["rows"]) - 1:
                y += 20
        segments.append((seg_top, y + 6))
        y += 28 if si < len(sections) - 1 else 0
    bottom = y + 6
    for p in range(npan):
        ticks(c, lambda v, p=p: sx(p, v), 0, top_v, step, unit, plotw, bottom, segments, th)
    y = bottom + 26
    if fig.get("axis", {}).get("label"):
        for p in range(npan):
            c.text(x0s[p] + plotw / 2, y + 16, fig["axis"]["label"], "x", "middle")
        y += 22
    return y + 12


def draw_progress(c, fig, y, th):
    lw = fig.get("label_width", 260)
    xs = PAD + lw + 16
    sections = _sections(fig)
    tr = max(text_width(r["text"], S_VAL, True) for sec in sections for r in sec["rows"]) + 14
    track, bt = W - PAD - xs - tr, 18
    for si, sec in enumerate(sections):
        y = _section_head(c, sec, y)
        for ri, row in enumerate(sec["rows"]):
            row_h = max(_label_height(row, lw), bt + 4)
            _row_label(c, row, PAD, y + 2 + bt / 2 - lh(S_HEAD) / 2, lw)
            done = value_of(row["done"])
            whole = value_of(row["of"]) if row.get("of") else done + value_of(row["rest"])
            color = row.get("color", "blue")
            by = y + 2
            c.path(bar_path(xs, by, xs + track, bt), th["track"][color])
            d = bar_path(xs, by, xs + track * done / whole, bt)
            if d:
                c.path(d, th["series"][color])
            c.text(xs + track + 10, mid(by, bt, S_VAL), row["text"], "v")
            y += row_h
            if row.get("note"):
                y = lines(c, xs, y + 4, row["note"], "n", S_NOTE, False, W - PAD - xs)
            if ri < len(sec["rows"]) - 1:
                y += 20
        y += 30 if si < len(sections) - 1 else 0
    return y + 20


def draw_ranges(c, fig, y, th):
    unit = fig.get("unit", "")
    lw = fig.get("label_width", 240)
    xs = PAD + lw + 16
    rows = fig["rows"]
    hi_w = max(text_width(r["hi"]["v"] + unit, S_VAL, True) for r in rows) + 12
    lo_w = max(text_width(r["lo"]["v"], S_VAL, True) for r in rows) + 12
    top_v, step = nice_axis(max(value_of(r["hi"]) for r in rows), fig.get("axis", {}))
    # A span is read by where its ends are, not by its length from zero, so its axis may start
    # elsewhere (`axis.min`); room is then kept for the label at a span's left end.
    low = float(fig.get("axis", {}).get("min", 0))
    if low:
        xs += lo_w
    plotw = W - PAD - xs - hi_w

    def sx(v):
        return xs + (v - low) / (top_v - low) * plotw

    top, bt = y - 6, 14
    for ri, row in enumerate(rows):
        row_h = max(_label_height(row, lw), bt + 4)
        _row_label(c, row, PAD, y + 2 + bt / 2 - lh(S_HEAD) / 2, lw)
        x0, x1 = sx(value_of(row["lo"])), sx(value_of(row["hi"]))
        by = y + 2
        # No end of a span is a baseline, so both ends are fully round.
        c.rect(x0, by, x1 - x0, bt, th["series"][row.get("color", "blue")], rx=min(bt / 2, (x1 - x0) / 2))
        c.text(x0 - 7, mid(by, bt, S_VAL), row["lo"]["v"], "v", "end")
        c.text(x1 + 7, mid(by, bt, S_VAL), row["hi"]["v"] + unit, "v")
        y += row_h
        if row.get("note"):
            y = lines(c, xs, y + 4, row["note"], "n", S_NOTE, False, W - PAD - xs)
        if ri < len(rows) - 1:
            y += 20
    bottom = y + 6
    ticks(c, sx, low, top_v, step, unit, plotw, bottom, [(top, bottom)], th)
    y = bottom + 26
    if fig.get("axis", {}).get("label"):
        c.text(xs + plotw / 2, y + 16, fig["axis"]["label"], "x", "middle")
        y += 22
    return y + 12


def status_icon(c, cx, cy, status, th):
    """A filled circle in the status colour with a mark in it: a tick, a tick (fixed), a cross,
    or three dots (not finished). The word beside it carries the meaning as well."""
    c.circle(cx, cy, 11, th["status"][status])
    ink = th["on_status"][status]
    if status in ("passed", "fixed"):
        c.path(f"M{num(cx - 5)} {num(cy + 0.2)}L{num(cx - 1.4)} {num(cy + 3.9)}L{num(cx + 5.2)} {num(cy - 3.7)}",
               stroke=ink, sw=2.4, extra=' stroke-linecap="round" stroke-linejoin="round"')
    elif status == "failed":
        c.path(f"M{num(cx - 4.2)} {num(cy - 4.2)}L{num(cx + 4.2)} {num(cy + 4.2)}M{num(cx + 4.2)} {num(cy - 4.2)}"
               f"L{num(cx - 4.2)} {num(cy + 4.2)}", stroke=ink, sw=2.4, extra=' stroke-linecap="round"')
    else:
        for dx in (-5, 0, 5):
            c.circle(cx + dx, cy, 1.8, ink)


def draw_board(c, fig, y, th):
    per, gap = 2, 14
    w = (W - 2 * PAD - gap * (per - 1)) / per
    inner = w - 32
    tiles = fig["tiles"]
    head = 16 + 24 + 10            # the icon and the status word, and the space under them

    def height(t):
        h = head + text_height(t["what"], S_BODY, True, inner) + 4 + text_height(t["count"], S_BODY, False, inner)
        if t.get("mark"):
            h += 6 + text_height(t["mark"], S_FOOT, False, inner)
        return h + 16
    for start in range(0, len(tiles), per):
        row = tiles[start:start + per]
        h = max(height(t) for t in row)
        for i, t in enumerate(row):
            x = PAD + i * (w + gap)
            c.rect(x, y, w, h, th["tile"], rx=10, stroke=th["edge"])
            status_icon(c, x + 27, y + 28, t["status"], th)
            c.text(x + 46, mid(y + 16, 24, S_BODY), STATUS_WORDS[t["status"]], "hb")
            yy = lines(c, x + 16, y + head, t["what"], "hb", S_BODY, True, inner) + 4
            yy = lines(c, x + 16, yy, t["count"], "p", S_BODY, False, inner)
            if t.get("mark"):
                lines(c, x + 16, yy + 6, t["mark"], "f", S_FOOT, False, inner)
        y += h + gap
    return y + 2


def draw_flow(c, fig, y, th):
    steps = fig["steps"]
    per, gap = fig.get("per_row", 4), 28
    w = (W - 2 * PAD - gap * (per - 1)) / per
    inner = w - 24

    def height(s):
        h = 12 + text_height(s["head"], S_BODY, True, inner) + 4 + text_height(s["text"], S_NOTE, False, inner)
        if s.get("tag"):
            h += 8 + text_height(s["tag"], S_TAG, True, inner)
        return h + 12
    h = max(height(s) for s in steps)
    for start in range(0, len(steps), per):
        row = steps[start:start + per]
        if start:
            # From the middle of the last row's last box down and back to this row's first.
            xa, xb = PAD + (per - 1) * (w + gap) + w / 2, PAD + w / 2
            c.path(f"M{num(xa)} {num(y - 20)}V{num(y - 10)}H{num(xb)}V{num(y - 2)}",
                   stroke=th["ink2"], sw=1.5)
        for i, s in enumerate(row):
            x = PAD + i * (w + gap)
            if s.get("highlight"):
                c.rect(x + 1, y + 1, w - 2, h - 2, th["card"], rx=8, stroke=th["ink"], sw=2)
            else:
                c.rect(x, y, w, h, th["tile"], rx=8, stroke=th["edge"])
            yy = lines(c, x + 12, y + 12, s["head"], "hb", S_BODY, True, inner) + 4
            lines(c, x + 12, yy, s["text"], "n", S_NOTE, False, inner)
            if s.get("tag"):
                lines(c, x + 12, y + h - 12 - text_height(s["tag"], S_TAG, True, inner),
                      s["tag"], "tag", S_TAG, True, inner)
            if i < len(row) - 1:
                ax, ay = x + w + 6, y + h / 2
                c.path(f"M{num(ax)} {num(ay)}H{num(ax + gap - 16)}", stroke=th["ink2"], sw=1.5)
                c.path(f"M{num(ax + gap - 19)} {num(ay - 4.5)}L{num(ax + gap - 12)} {num(ay)}"
                       f"L{num(ax + gap - 19)} {num(ay + 4.5)}Z", th["ink2"])
        y += h + 28
    return y - 12


def grid_icon(c, cx, cy, kind, th):
    """A cell's icon, told apart by its shape as well as its fill: a filled circle with a tick
    (yes), a half-filled circle (partly), an empty circle with a cross (no), a dash (does not
    apply). The word under it says the same again."""
    r, blue = 13, th["series"]["blue"]
    if kind == "yes":
        c.circle(cx, cy, r, blue)
        c.path(f"M{num(cx - 5.5)} {num(cy + 0.3)}L{num(cx - 1.5)} {num(cy + 4.3)}L{num(cx + 5.8)} {num(cy - 4)}",
               stroke="#ffffff", sw=2.6, extra=' stroke-linecap="round" stroke-linejoin="round"')
    elif kind == "partly":
        c.path(f"M{num(cx)} {num(cy - r)}A{r} {r} 0 0 0 {num(cx)} {num(cy + r)}Z", blue)
        c.front.append(f'<circle cx="{num(cx)}" cy="{num(cy)}" r="{r - 1}" fill="none" stroke="{blue}" '
                       f'stroke-width="2"/>')
    elif kind == "no":
        c.front.append(f'<circle cx="{num(cx)}" cy="{num(cy)}" r="{r - 1}" fill="none" '
                       f'stroke="{th["ink2"]}" stroke-width="1.5"/>')
        c.path(f"M{num(cx - 4.5)} {num(cy - 4.5)}L{num(cx + 4.5)} {num(cy + 4.5)}M{num(cx + 4.5)} {num(cy - 4.5)}"
               f"L{num(cx - 4.5)} {num(cy + 4.5)}", stroke=th["ink2"], sw=2, extra=' stroke-linecap="round"')
    else:
        c.path(f"M{num(cx - 7)} {num(cy)}H{num(cx + 7)}", stroke=th["ink2"], sw=2.5,
               extra=' stroke-linecap="round"')


def _cell(fig, cell):
    """A cell's kind and word: its state's, or its own word if it gives one."""
    key = cell.get("state") if isinstance(cell, dict) else cell
    state = fig["states"][key]
    return state["kind"], (cell.get("word") if isinstance(cell, dict) else None) or state["word"]


def draw_grid(c, fig, y, th):
    cols, rows = fig["columns"], fig["rows"]
    n = len(cols)
    # Five columns are as many as stay readable on a phone, so more are drawn in bands, each
    # with the rows' names again; the bands share out the columns evenly and have one width.
    bands = -(-n // fig.get("per_band", 5))
    per = -(-n // bands)
    lw = fig.get("label_width", 200)
    cw = (W - 2 * PAD - lw) / per
    inner = cw - 12
    for b in range(bands):
        band = list(range(b * per, min(n, (b + 1) * per)))
        hh = max(text_height(cols[j], S_HEAD, True, inner) for j in band)
        for k, j in enumerate(band):
            cx = PAD + lw + k * cw + cw / 2
            lines(c, cx, y + hh - text_height(cols[j], S_HEAD, True, inner), cols[j], "h", S_HEAD,
                  True, inner, "middle")
        y += hh + 10
        c.line(PAD, y, W - PAD, y, th["axis"])
        for row in rows:
            cells = [_cell(fig, row["cells"][j]) for j in band]
            words_h = max(text_height(word, S_BODY, False, inner) for _, word in cells)
            rh = max(14 + 26 + 6 + words_h + 14, 14 + _label_height(row, lw - 16) + 14)
            _row_label(c, row, PAD, y + 14 + 13 - lh(S_HEAD) / 2, lw - 16)
            for k, (kind, word) in enumerate(cells):
                cx = PAD + lw + k * cw + cw / 2
                grid_icon(c, cx, y + 14 + 13, kind, th)
                lines(c, cx, y + 14 + 26 + 6, word, "p", S_BODY, False, inner, "middle")
            y += rh
            c.line(PAD, y, W - PAD, y, th["grid"])
        y += 28 if b < bands - 1 else 0
    return y + 18


DRAW = {"tiles": draw_tiles, "bars": draw_bars, "progress": draw_progress,
        "ranges": draw_ranges, "board": draw_board, "flow": draw_flow, "grid": draw_grid}


def style(th):
    """The style sheet: one font stack, the type sizes above, the inks of the mode."""
    ink = th["ink"]
    return (f'<style>text{{font-family:{FONT};fill:{th["ink2"]};font-size:{S_TICK}px}}'
            f'.t{{font-size:{S_TITLE}px;font-weight:650;fill:{ink}}}'
            f'.s{{font-size:{S_SUB}px}}.g{{font-size:{S_LEG}px}}'
            f'.gb{{font-size:{S_LEG}px;font-weight:600;fill:{ink}}}'
            f'.h{{font-size:{S_HEAD}px;font-weight:600;fill:{ink}}}'
            f'.hb{{font-size:{S_BODY}px;font-weight:600;fill:{ink}}}'
            f'.r{{font-size:{S_RSUB}px}}.n{{font-size:{S_NOTE}px}}.f{{font-size:{S_FOOT}px}}'
            f'.v{{font-size:{S_VAL}px;font-weight:600;fill:{ink}}}'
            f'.k{{font-size:{S_KEY}px}}.x{{font-size:{S_TICK}px;font-variant-numeric:tabular-nums}}'
            f'.p{{font-size:{S_BODY}px;fill:{ink}}}.pn{{font-size:{S_NOTE}px;fill:{ink}}}'
            f'.big{{font-size:{S_BIG}px;font-weight:650;fill:{ink}}}'
            f'.fb{{font-size:{S_FACT}px;font-weight:650;fill:{ink}}}'
            f'.tag{{font-size:{S_TAG}px;font-weight:600;fill:{ink}}}</style>')


def render(fig: dict, mode: str) -> str:
    """The SVG text of one figure in one mode ("light" or "dark")."""
    th = THEMES[mode]
    c = Canvas()
    y = header(c, fig, th)
    # A legend for two or more series; one series is named by the title and sub.
    y = legend(c, fig["series"], y, th) if len(fig.get("series", [])) > 1 else y + 4
    y = DRAW[fig["form"]](c, fig, y, th)
    y = facts(c, fig, y, th)
    y = footer(c, fig, y, th)
    h = int(y + 22)
    fid = f'{fig["id"]}-{mode}'
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" '
        f'role="img" aria-labelledby="{fid}-title {fid}-desc">',
        f'<title id="{fid}-title">{esc(fig["title"])}</title>',
        f'<desc id="{fid}-desc">{esc(fig["alt"])}</desc>',
        style(th),
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{h - 1}" rx="12" fill="{th["card"]}" '
        f'stroke="{th["edge"]}"/>',
        *c.back, *c.front, "</svg>", ""])


# -- the data and the check ---------------------------------------------------------------------
def figures() -> list:
    """Every figure of figures.json, in its order."""
    return json.loads(DATA.read_text(encoding="utf-8"))["figures"]


def _norm(s: str) -> str:
    return " ".join(s.split())


_pages = {}


def _page(rel: str):
    if rel not in _pages:
        p = ROOT / rel
        _pages[rel] = _norm(p.read_text(encoding="utf-8")) if p.is_file() else None
    return _pages[rel]


def _has(hay: str, needle: str) -> bool:
    """needle in hay, not as part of a longer number (so "1.0" is not found in "11.05")."""
    return re.search(r"(?<![\d.,])" + re.escape(needle) + r"(?![\d]|[.,]\d)", hay) is not None


def _whole(s: str) -> int:
    return int(s.replace(",", ""))


def check_value(v: dict, where: str) -> list:
    """Complaints about one value: its source, its quote, its parts."""
    out = []
    if not isinstance(v, dict) or not isinstance(v.get("v"), str):
        return [f"{where}: a value must be an object with a string v: {v!r}"]
    if "sum" in v:
        parts = v["sum"]
        for i, p in enumerate(parts):
            out += check_value(p, f"{where} part {i + 1}")
        try:
            if sum(_whole(p["v"]) for p in parts) != _whole(v["v"]):
                out.append(f"{where}: {v['v']} is not the sum of its parts "
                           f"({' + '.join(p['v'] for p in parts)})")
        except (ValueError, KeyError, TypeError):
            out.append(f"{where}: a sum must be of whole counts")
        return out
    if "count" in v:
        for i, p in enumerate(v["count"]):
            out += check_value(p, f"{where} item {i + 1}")
        if len(v["count"]) != _whole(v["v"]):
            out.append(f"{where}: {v['v']} things counted, but {len(v['count'])} listed")
        return out
    if "basis" in v:
        for i, p in enumerate(v["basis"]):
            out += check_value(p, f"{where} basis {i + 1}")
        return out
    page = _page(v.get("from", ""))
    if not v.get("from"):
        return [f"{where}: {v['v']!r} says no page of the record it comes from"]
    if page is None:
        return [f"{where}: {v['from']} is not a page of the repository"]
    if v.get("quote"):
        q = _norm(v["quote"])
        if q not in page:
            out.append(f"{where}: the quote {v['quote']!r} is not in {v['from']}")
        if not _has(q, v["v"]) and v["v"] not in q:
            out.append(f"{where}: {v['v']!r} is not in its own quote {v['quote']!r}")
    elif not _has(page, v["v"]) and v["v"] not in page:
        out.append(f"{where}: {v['v']!r} is not in {v['from']}")
    return out


def _values(node, path):
    """Every value in a figure, with where it is, and whether it must be in drawn text beside it."""
    if isinstance(node, dict):
        if "v" in node:
            yield path, node
            return
        for k, x in node.items():
            yield from _values(x, f"{path}.{k}")
    elif isinstance(node, list):
        for i, x in enumerate(node):
            yield from _values(x, f"{path}[{i}]")


def _all_values(node, path=""):
    """Every value, the parts of sums and counts included."""
    for where, v in _values(node, path):
        yield where, v
        for key in ("sum", "count", "basis"):
            for i, p in enumerate(v.get(key, [])):
                yield from _all_values(p, f"{where}.{key}[{i}]")


def _froms(node):
    if isinstance(node, dict):
        if "from" in node:
            yield node["from"]
        for x in node.values():
            yield from _froms(x)
    elif isinstance(node, list):
        for x in node:
            yield from _froms(x)


# The fields whose words are drawn, and which drawn text a list of values sits beside.
_TEXT_KEYS = ("title", "sub", "footer", "label", "parts", "note", "name", "big", "mark", "what",
              "count", "head", "text", "tag", "alt", "word")
_BESIDE = {"facts": ("big", "label"), "tiles": ("word", "note", "label", "text", "parts", "what",
                                                 "count"),
           "steps": ("head", "text"), "rows": ("text",)}
_NUMBER = re.compile(r"(?<![\w.,/-])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)*(?![\w])")
# "In every 100 words" is how the figures say "word error rate"; it is not a figure of the record.
_PHRASES = ("every 100 words",)


def _drawn_texts(node):
    if isinstance(node, dict):
        for k, x in node.items():
            if k in _TEXT_KEYS and isinstance(x, str):
                yield x
            elif k == "columns" and isinstance(x, list):
                yield from (s for s in x if isinstance(s, str))
            elif isinstance(x, (dict, list)):
                yield from _drawn_texts(x)
    elif isinstance(node, list):
        for x in node:
            yield from _drawn_texts(x)


def check_figure(fig: dict) -> list:
    fid = fig.get("id", "?")
    out = []
    for key in ("id", "form", "title", "sub", "alt"):
        if not fig.get(key):
            out.append(f"{fid}: no {key}")
    if fig.get("form") not in FORMS:
        out.append(f"{fid}: unknown form {fig.get('form')!r}")
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", fid):
        out.append(f"{fid}: an id is lower case words joined by hyphens")
    for path, v in _values(fig, fid):
        out += check_value(v, path)
    # A list of values beside drawn text: each value must be in that text, as drawn.
    for group, keys in _BESIDE.items():
        items = list(fig.get(group) or [])
        for sec in fig.get("sections") or []:
            items += sec.get(group, []) if group == "rows" else []
        for i, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            drawn = " ".join(item.get(k, "") for k in keys if isinstance(item.get(k), str))
            if group == "rows":
                beside = [item[k] for k in ("done", "of", "rest") if "text" in item and k in item]
            else:
                beside = item.get("values", [])
            for v in beside:
                if not _has(drawn, v["v"]) and v["v"] not in drawn:
                    out.append(f"{fid}.{group}[{i}]: {v['v']!r} is not in the text drawn beside it")
    # A number in the figure's words that is in none of the pages it cites is probably a slip.
    cited = [p for p in (_page(f) for f in sorted(set(_froms(fig)) | set(fig.get("cites", [])))) if p]
    own = {v["v"] for _, v in _all_values(fig)}      # sums drawn with their parts are the figure's own
    for s in _drawn_texts(fig):
        for phrase in _PHRASES:
            s = s.replace(phrase, "")
        for n in _NUMBER.findall(s):
            if n not in own and not any(_has(p, n) for p in cited):
                out.append(f"{fid}: the number {n} in {s[:60]!r} is in none of the pages it cites")
    for status in (t.get("status") for t in fig.get("tiles", []) if fig.get("form") == "board"):
        if status not in STATUSES:
            out.append(f"{fid}: unknown status {status!r}")
    if fig.get("form") == "grid":
        out += _check_grid(fig)
    return out


def _check_grid(fig: dict) -> list:
    """A grid's states each have a kind and a word, and every row a known state for each column."""
    fid, out = fig.get("id", "?"), []
    states = fig.get("states") or {}
    for key, st in states.items():
        if not isinstance(st, dict) or st.get("kind") not in GRID_KINDS:
            out.append(f"{fid}: the state {key!r} needs a kind, one of {', '.join(GRID_KINDS)}")
        elif not st.get("word"):
            out.append(f"{fid}: the state {key!r} needs a word; an icon is never drawn alone")
    n = len(fig.get("columns") or [])
    if not n:
        out.append(f"{fid}: a grid needs columns")
    for i, row in enumerate(fig.get("rows") or []):
        cells = row.get("cells") or []
        if len(cells) != n:
            out.append(f"{fid}.rows[{i}]: {len(cells)} cells for {n} columns")
        for cell in cells:
            key = cell.get("state") if isinstance(cell, dict) else cell
            if key not in states:
                out.append(f"{fid}.rows[{i}]: unknown state {key!r}")
    return out


def check() -> list:
    """Every complaint: a figure's data, a value's source, a file on disk not as it would be written."""
    out = []
    try:
        figs = figures()
    except (OSError, ValueError, KeyError) as e:
        return [f"{DATA.name}: cannot be read: {e}"]
    ids = [f.get("id") for f in figs]
    for fid in sorted({i for i in ids if ids.count(i) > 1}):
        out.append(f"{fid}: two figures have this id")
    want = set()
    for fig in figs:
        out += check_figure(fig)
        for mode in MODES:
            name = f'{fig["id"]}-{mode}.svg'
            want.add(name)
            p = HERE / name
            try:
                body = render(fig, mode)
            except (KeyError, TypeError, ValueError, ZeroDivisionError) as e:
                out.append(f"{name}: cannot be drawn: {e!r}")
                continue
            if not p.is_file():
                out.append(f"{name}: missing; run draw.py")
            elif p.read_bytes() != body.encode("utf-8"):
                out.append(f"{name}: differs from what draw.py writes; run draw.py")
    for p in sorted(HERE.glob("*.svg")):
        if p.name not in want:
            out.append(f"{p.name}: no figure in figures.json draws it")
    return out


def write() -> list:
    written = []
    for fig in figures():
        for mode in MODES:
            p = HERE / f'{fig["id"]}-{mode}.svg'
            p.write_bytes(render(fig, mode).encode("utf-8"))
            written.append(p)
    return written


def main(argv) -> int:
    if argv[1:] == ["--check"]:
        complaints = check()
        for line in complaints:
            print(line)
        n = len(figures()) if not any(c.startswith(DATA.name) for c in complaints) else 0
        if complaints:
            print(f"draw.py --check: {len(complaints)} complaint(s)")
            return 1
        values = sum(1 for f in figures() for _ in _values(f, ""))
        print(f"draw.py --check: ok, {n} figures, {2 * n} files, {values} values in the record")
        return 0
    if argv[1:]:
        print(__doc__.split("\n\n")[2])
        return 2
    for p in write():
        print(p.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
