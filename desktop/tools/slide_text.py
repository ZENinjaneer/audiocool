"""Measures how well the words on a slide are read (``audiocool_desktop/slidetext.py``), on
slides it draws itself with words it knows.

    .venv/bin/python tools/slide_text.py                     # 36 slides, the real models
    .venv/bin/python tools/slide_text.py --seeds 4 --out /tmp/slides   # more, and keep the pictures

Every slide is drawn in one of six layouts (a title slide; bullets; two columns, the second in a
box with smaller letters; a table; a diagram of labelled boxes; a page of small print), on a
dark or a light background, at 960 x 540, 1366 x 768 or 1920 x 1080 (each layout at each size
with the default three seeds), in one of the fonts the machine has (DejaVu Sans and Serif,
Liberation Sans and Serif, found with ``fc-match``). Titles are large, footers and the labels
above titles small, and a picture with no words in it is put on some slides. The words are
drawn at random from a list of ordinary words, with numbers, dates and sums of money among
them.

Each slide is then read twice: as drawn, and as the app sees it, out of a screen video.
For that, the slides are written as frames of a video by ``screen.py``'s own writer (H.264 at
its quality setting, two frames a second, each slide held for three seconds), and the picture
of each is cut out of the middle of its stretch with ``screenread.crop``, as a JPEG, as the
server keeps a slide.

For each, it counts:

- **words**: of the words drawn, how many were read (as a multiset, case and punctuation as
  drawn), and of the words read, how many were drawn;
- **characters**: the edit distance between each line drawn and the line read that is closest
  to it, over all the characters drawn (a table's cells are lines of their own here);
- **order**: of the lines drawn that were read (within a third of their characters), how many
  come after the one drawn before them, in the text read;
- **time**: how long ``slidetext.read`` took, the models already loaded.

The models are the reader's own (``screenread.PaddleReader``), fetched into the model cache on
first use. The figures are printed, and written as JSON with ``--json``.
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from audiocool_desktop import screen, screenread, slidetext  # noqa: E402

WORDS = """able account across action active added after again against agree ahead allow almost alone
along already also always amount answer appear apply area around arrive ask balance base basic
became before begin behind belief below benefit better between beyond board bring broad budget
build business call capital care carry case center certain chance change chapter check choice
circle claim clear close coast cold collect common compare complete condition consider control
corner cost count country course cover create current cycle daily data deal decide deep degree
deliver design detail develop direct discover distance divide early earth effect effort energy
engine enough entire equal event every evidence exact example expect expert extend factor fair
family field figure final finish first focus follow force forward frame future garden general
gentle global goal ground group grow guide handle harbor health heavy hidden history hold horizon
idea image improve include income increase index inside island issue join journey keep kind
label large later layer lead learn level light limit linear local long machine major manage
market measure method middle mineral model moment motion move native nature network night normal
north notice number object ocean offer office open option order origin output owner paper partner
pattern people period phase place plain plan point policy power practice present price primary
process produce program project proper public quality quarter question quick quiet range rapid
reach ready reason record region report request result return review river round route rule
safety sample scale schedule science season second select series service settle shape share
signal simple single small solid source space speed spring square stable stage standard station
steady stone storage story street strong structure study summer supply surface system table
target task team thermal timber total track trade travel trial trust unit upper useful valley
value vector version village visible volume water wave weather window winter wonder world yellow""".split()

FAMILIES = ("DejaVu Sans", "Liberation Sans", "DejaVu Serif", "Liberation Serif")
SIZES = ((960, 540), (1366, 768), (1920, 1080))
KINDS = ("title", "bullets", "columns", "table", "diagram", "small")
#: The colours of a theme: background top and bottom, text, quieter text, accent, box fill, box edge.
THEMES = {
    "dark": ((10, 16, 38), (18, 34, 78), (236, 238, 244), (170, 178, 196), (112, 160, 255), (22, 30, 54), (66, 84, 124)),
    "light": ((255, 255, 255), (236, 240, 246), (28, 30, 36), (90, 96, 108), (0, 86, 178), (242, 245, 250), (178, 188, 206)),
}
HOLD = 6  # frames each slide is on screen in the video (three seconds)


def font_file(family: str, bold: bool) -> str | None:
    try:
        found = subprocess.run(["fc-match", "-f", "%{file}", f"{family}:{'bold' if bold else 'regular'}"],
                               capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return found if found.endswith((".ttf", ".otf")) else None


class Slide:
    """A slide being drawn, with the lines of text on it in the order they are read."""

    def __init__(self, size: tuple[int, int], theme: str, family: tuple[str, str], rng: random.Random):
        self.width, self.height = size
        self.rng = rng
        self.top, self.bottom, self.ink, self.quiet, self.accent, self.fill, self.edge = THEMES[theme]
        self.family = family
        rows = np.linspace(0, 1, self.height)[:, None, None]
        top, bottom = np.array(self.top, float), np.array(self.bottom, float)
        self.image = Image.fromarray((top + (bottom - top) * rows * np.ones((1, self.width, 1))).astype(np.uint8))
        self.draw = ImageDraw.Draw(self.image)
        self.lines: list[str] = []
        self.unit = self.height / 100  # sizes are in hundredths of the slide's height

    def font(self, size: float, bold: bool = False) -> ImageFont.FreeTypeFont:
        return ImageFont.truetype(self.family[1 if bold else 0], max(int(size * self.unit), 6))

    def words(self, low: int, high: int, capital: bool = True) -> str:
        words = [self.rng.choice(WORDS) for _ in range(self.rng.randint(low, high))]
        for i in range(len(words)):
            roll = self.rng.random()
            if roll < 0.06:
                words[i] = f"{self.rng.randint(2, 98)}%"
            elif roll < 0.10:
                words[i] = f"${self.rng.randint(1, 9)}.{self.rng.randint(0, 9)}M"
            elif roll < 0.13:
                words[i] = str(self.rng.randint(2025, 2031))
            elif roll < 0.16:
                words[i] = "".join(self.rng.choice("ABCDEFGHKLMNPRSTVW") for _ in range(self.rng.randint(2, 4)))
        if capital:
            words[0] = words[0][:1].upper() + words[0][1:]
        return " ".join(words)

    def text(self, xy: tuple[float, float], text: str, size: float, colour=None, bold: bool = False, anchor: str = "la",
             spacing: float = 0, read: bool = True) -> tuple[int, int, int, int]:
        font = self.font(size, bold)
        if spacing:
            x, y = xy
            for c in text:
                self.draw.text((x, y), c, font=font, fill=colour or self.ink)
                x += self.draw.textlength(c, font=font) + spacing * self.unit
            box = (int(xy[0]), int(xy[1]), int(x), int(xy[1] + size * self.unit))
        else:
            self.draw.text(xy, text, font=font, fill=colour or self.ink, anchor=anchor)
            box = self.draw.textbbox(xy, text, font=font, anchor=anchor)
        if read:
            self.lines.append(text)
        return box

    def wrap(self, text: str, size: float, width: float, bold: bool = False) -> list[str]:
        font, lines, line = self.font(size, bold), [], ""
        for word in text.split():
            trial = f"{line} {word}".strip()
            if line and self.draw.textlength(trial, font=font) > width:
                lines.append(line)
                line = word
            else:
                line = trial
        return lines + [line] if line else lines

    def paragraph(self, x: float, y: float, text: str, size: float, width: float, colour=None, bold: bool = False,
                  leading: float = 1.3) -> float:
        for line in self.wrap(text, size, width, bold):
            self.text((x, y), line, size, colour, bold)
            y += size * self.unit * leading
        return y

    def box(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.draw.rounded_rectangle((x0, y0, x1, y1), radius=int(self.unit * 1.2), fill=self.fill, outline=self.edge, width=2)

    def picture(self, x0: float, y0: float, x1: float, y1: float) -> None:
        """A picture with no words in it: soft blobs of colour."""
        w, h = int(x1 - x0), int(y1 - y0)
        noise = np.random.default_rng(self.rng.randint(0, 1 << 30)).integers(0, 255, (max(h // 24, 2), max(w // 24, 2), 3), dtype=np.uint8)
        blob = Image.fromarray(noise).resize((w, h), Image.BICUBIC).filter(ImageFilter.GaussianBlur(6))
        self.image.paste(blob, (int(x0), int(y0)))

    def label(self, y: float) -> float:
        """The small label above a title, its letters spaced out."""
        self.text((8 * self.unit, y), self.words(1, 3).upper(), 1.6, self.accent, bold=True, spacing=0.25)
        return y + 3.5 * self.unit

    def title(self, y: float, size: float = 5.2) -> float:
        self.text((8 * self.unit, y), self.words(3, 6), size)
        return y + size * self.unit * 1.7

    def footer(self) -> None:
        self.text((self.width / 2, 95.5 * self.unit), self.words(5, 9), 1.35, self.quiet, anchor="mt")


def draw(kind: str, size: tuple[int, int], theme: str, family: tuple[str, str], seed: int) -> tuple[np.ndarray, list[str]]:
    """A slide of a kind, and its lines of text in reading order (a table's cells one by one)."""
    s = Slide(size, theme, family, random.Random(f"{kind}-{theme}-{seed}"))
    u, W = s.unit, s.width
    left = 8 * u
    if kind == "title":
        s.text((left, 38 * u), s.words(3, 5), 7.5)
        s.text((left, 50 * u), s.words(4, 8), 3.0, s.quiet)
        s.picture(W - 60 * u, 60 * u, W - 8 * u, 88 * u)
        s.footer()
    elif kind == "bullets":
        y = s.title(s.label(9 * u))
        for _ in range(5):
            s.draw.ellipse((left, y + 1.1 * u, left + 1.0 * u, y + 2.1 * u), fill=s.accent)
            y = s.paragraph(left + 3 * u, y, s.words(6, 16), 2.9, W * 0.62 - left) + 1.6 * u
        s.picture(W * 0.68, 30 * u, W - 8 * u, 80 * u)
        s.footer()
    elif kind == "columns":
        y = s.title(s.label(9 * u))
        x1 = W * 0.52
        s.text((left, y), s.words(2, 3).upper(), 2.0, s.accent, bold=True)
        ly = y + 4.5 * u
        for _ in range(4):
            s.draw.ellipse((left, ly + 1.1 * u, left + 1.0 * u, ly + 2.1 * u), fill=s.accent)
            ly = s.paragraph(left + 3 * u, ly, s.words(6, 14), 2.8, x1 - left - 3 * u) + 1.8 * u
        bx0, bx1 = W * 0.58, W - 8 * u
        s.box(bx0, y - 1 * u, bx1, 78 * u)
        ry = s.paragraph(bx0 + 2.5 * u, y + 1.5 * u, s.words(2, 3).upper(), 1.9, bx1 - bx0 - 5 * u, s.accent, bold=True) + 1.5 * u
        for _ in range(2):
            ry = s.paragraph(bx0 + 2.5 * u, ry, s.words(10, 20), 2.4, bx1 - bx0 - 5 * u) + 1.8 * u
        s.footer()
    elif kind == "table":
        y = s.title(s.label(9 * u))
        columns = 4
        x = [left + i * (W - 2 * left) / columns for i in range(columns + 1)]
        row_h = 7.2 * u
        for r in range(6):
            top = y + r * row_h
            if r == 0 or r % 2 == 0:
                s.draw.rectangle((x[0], top, x[-1], top + row_h), fill=s.edge if r == 0 else s.fill)
            for c in range(columns):
                cell = s.words(1, 2).upper() if r == 0 else (s.words(1, 3) if c else s.words(2, 3))
                cell = s.wrap(cell, 2.3, x[c + 1] - x[c] - 2.5 * u, bold=r == 0)[0]
                s.text((x[c] + 1.2 * u, top + row_h / 2), cell, 2.3, bold=r == 0, anchor="lm")
            s.draw.line((x[0], top + row_h, x[-1], top + row_h), fill=s.edge, width=1)
        s.footer()
    elif kind == "diagram":
        y = s.title(s.label(9 * u))
        bw, gap = (W - 2 * left - 2 * 8 * u) / 3, 8 * u
        for r in range(2):
            top = y + 4 * u + r * 25 * u
            for c in range(3):
                bx = left + c * (bw + gap)
                s.box(bx, top, bx + bw, top + 16 * u)
                s.text((bx + bw / 2, top + 4 * u), s.words(2, 3), 2.3, bold=True, anchor="mt")
                for i, line in enumerate(s.wrap(s.words(4, 10), 1.45, bw - 4 * u)[:2]):
                    s.text((bx + bw / 2, top + 8.5 * u + i * 2.2 * u), line, 1.45, s.quiet, anchor="mt")
                if c < 2:
                    ay = top + 8 * u
                    s.draw.line((bx + bw + 1 * u, ay, bx + bw + gap - 1.5 * u, ay), fill=s.accent, width=3)
                    s.draw.polygon([(bx + bw + gap - 1 * u, ay), (bx + bw + gap - 2.2 * u, ay - 1 * u), (bx + bw + gap - 2.2 * u, ay + 1 * u)], fill=s.accent)
        s.text((left, y + 4 * u + 46 * u), s.words(8, 14), 1.6, s.quiet)
        s.footer()
    elif kind == "small":
        y = s.title(s.label(9 * u), 4.2)
        for _ in range(4):
            y = s.paragraph(left, y, s.words(40, 70), 1.4, W - 2 * left, s.quiet, leading=1.35) + 1.8 * u
        s.footer()
    return np.asarray(s.image), s.lines


def through_the_copy(slides: list[np.ndarray], folder: Path) -> list[np.ndarray]:
    """The slides as the app keeps them: frames of screen.py's copy, each cut out of the middle
    of its stretch as screenread.crop makes a JPEG of it."""
    import io

    def frames():
        for i, picture in enumerate(slides):
            frame = av.VideoFrame.from_ndarray(picture, format="rgb24")
            for k in range(HOLD):
                frame.pts, frame.time_base = i * HOLD + k, Fraction(1, screen.FPS)
                yield i * HOLD + k, frame

    path = folder / "screen-1.mp4"
    screen._write(path, frames())
    out = []
    for i in range(len(slides)):
        jpeg = screenread.crop(path, int((i * HOLD + HOLD // 2) * 1000 / screen.FPS))
        out.append(np.asarray(Image.open(io.BytesIO(jpeg)).convert("RGB")))
    return out


def _edits(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def score(drawn: list[str], read: str) -> dict:
    """How the text read compares with the lines drawn."""
    pieces = [cell for line in read.split("\n") for cell in line.split(slidetext.CELLS) if cell.strip()]
    want, got = " ".join(drawn).split(), read.split()
    left = {}
    for w in got:
        left[w] = left.get(w, 0) + 1
    found = 0
    for w in want:
        if left.get(w, 0):
            left[w] -= 1
            found += 1
    edits, places = 0, []
    for line in drawn:
        best = min(((_edits(line, p), k) for k, p in enumerate(pieces)), default=(len(line), None))
        edits += min(best[0], len(line))
        places.append(best[1] if best[0] <= len(line) / 3 else None)
    matched = [p for p in places if p is not None]
    in_order = sum(1 for a, b in zip(matched, matched[1:]) if b > a)
    return {"words": len(want), "wordsRead": len(got), "wordsFound": found, "chars": sum(len(line) for line in drawn),
            "charEdits": edits, "lines": len(drawn), "linesFound": len(matched), "pairs": max(len(matched) - 1, 0), "pairsInOrder": in_order}


def summary(rows: list[dict]) -> dict:
    total = {k: sum(r[k] for r in rows) for k in ("words", "wordsRead", "wordsFound", "chars", "charEdits", "lines", "linesFound", "pairs", "pairsInOrder")}
    times = [r["seconds"] for r in rows]
    return {**total, "slides": len(rows),
            "wordRecall": round(total["wordsFound"] / total["words"], 4),
            "wordPrecision": round(total["wordsFound"] / max(total["wordsRead"], 1), 4),
            "charErrorRate": round(total["charEdits"] / total["chars"], 4),
            "lineShare": round(total["linesFound"] / total["lines"], 4),
            "inOrder": round(total["pairsInOrder"] / max(total["pairs"], 1), 4),
            "slidesAllInOrder": sum(r["pairsInOrder"] == r["pairs"] for r in rows),
            "secondsMedian": round(statistics.median(times), 2), "secondsMax": round(max(times), 2)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--seeds", type=int, default=3, help="slides of each layout and theme (default 3, which draws each layout at each size)")
    parser.add_argument("--out", type=Path, help="a folder to keep the pictures and what was read in")
    parser.add_argument("--json", type=Path, help="write the figures here")
    args = parser.parse_args()

    families = []
    for family in FAMILIES:
        regular, bold = font_file(family, False), font_file(family, True)
        if regular and bold and all(Path(f).stem.split("-")[0] == family.replace(" ", "") for f in (regular, bold)):
            families.append((family, (regular, bold)))
    if not families:
        sys.exit("No fonts found: this needs fc-match and one of " + ", ".join(FAMILIES))
    print("Fonts:", ", ".join(f"{name} ({Path(files[0]).name}, {Path(files[1]).name})" for name, files in families))

    plan = []
    n = 0
    for seed in range(args.seeds):
        for kind in KINDS:
            for theme in THEMES:
                family = families[n % len(families)]
                plan.append((kind, theme, SIZES[(KINDS.index(kind) + seed) % len(SIZES)], family, seed))
                n += 1
    reader = screenread.PaddleReader()
    reader.load()
    slidetext.read(draw("bullets", SIZES[0], "dark", families[0][1], 99)[0], reader)  # the first run of a model is slower
    print(f"Reader: {reader.name}; {len(plan)} slides")

    folder = Path(tempfile.mkdtemp(prefix="slide-text-"))
    results = {"clean": [], "copy": []}
    try:
        for size in SIZES:
            todo = [p for p in plan if p[2] == size]
            drawn = [draw(kind, size, theme, family[1], seed) for kind, theme, _, family, seed in todo]
            copied = through_the_copy([d[0] for d in drawn], folder)
            for (kind, theme, _, family, seed), (picture, lines), seen in zip(todo, drawn, copied):
                for how, image in (("clean", picture), ("copy", seen)):
                    start = time.perf_counter()
                    text = slidetext.read(image, reader)
                    seconds = time.perf_counter() - start
                    row = {"kind": kind, "theme": theme, "size": f"{size[0]}x{size[1]}", "font": family[0], "seed": seed,
                           "seconds": round(seconds, 3), **score(lines, text)}
                    results[how].append(row)
                    if args.out:
                        args.out.mkdir(parents=True, exist_ok=True)
                        name = f"{kind}-{theme}-{seed}-{how}"
                        Image.fromarray(image).save(args.out / f"{name}.png")
                        (args.out / f"{name}.txt").write_text("DRAWN\n" + "\n".join(lines) + "\n\nREAD\n" + text + "\n", encoding="utf-8")
    finally:
        shutil.rmtree(folder, ignore_errors=True)

    import torch

    report = {"reader": reader.name, "threads": min(torch.get_num_threads(), 4), "fonts": [f[0] for f in families],
              "clean": summary(results["clean"]), "copy": summary(results["copy"]),
              "byKind": {how: {kind: summary([r for r in rows if r["kind"] == kind]) for kind in KINDS} for how, rows in results.items()},
              "byTheme": {how: {theme: summary([r for r in rows if r["theme"] == theme]) for theme in THEMES} for how, rows in results.items()},
              "bySize": {how: {f"{w}x{h}": summary([r for r in rows if r["size"] == f"{w}x{h}"]) for w, h in SIZES} for how, rows in results.items()},
              "slides": results}
    for how in ("clean", "copy"):
        s = report[how]
        print(f"\n{'As drawn' if how == 'clean' else 'Out of the video copy'}: {s['slides']} slides, {s['words']} words, {s['chars']} characters")
        print(f"  words read right {s['wordRecall']:.1%} (of the words read, {s['wordPrecision']:.1%} were drawn); "
              f"character errors {s['charErrorRate']:.2%}; lines found {s['lineShare']:.1%}")
        print(f"  lines in order {s['inOrder']:.1%}; slides wholly in order {s['slidesAllInOrder']} of {s['slides']}; "
              f"seconds a slide: median {s['secondsMedian']}, at most {s['secondsMax']}")
        for kind in KINDS:
            k = report["byKind"][how][kind]
            print(f"    {kind:8} words {k['wordRecall']:.1%}  chars {1 - k['charErrorRate']:.1%}  order {k['inOrder']:.1%}  "
                  f"({k['slidesAllInOrder']}/{k['slides']} wholly)  {k['secondsMedian']} s")
        for theme in THEMES:
            t = report["byTheme"][how][theme]
            print(f"    {theme:8} words {t['wordRecall']:.1%}  chars {1 - t['charErrorRate']:.1%}  order {t['inOrder']:.1%}")
        for size, z in report["bySize"][how].items():
            print(f"    {size:9} words {z['wordRecall']:.1%}  chars {1 - z['charErrorRate']:.1%}  order {z['inOrder']:.1%}  {z['secondsMedian']} s")
    if args.json:
        args.json.write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
