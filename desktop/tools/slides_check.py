"""How well the slide finder (audiocool_desktop/slides.py) does on meetings drawn for it.

    .venv/bin/python tools/slides_check.py                    # every kind of meeting, three seeds, 960 x 540
    .venv/bin/python tools/slides_check.py --seeds 5 --size 1280x720 --json out.json
    .venv/bin/python tools/slides_check.py --kinds strip grid-only

Each meeting is drawn frame by frame (tests/drawn_meetings.py: a meeting app's window with its
toolbar and tiles, and an invented deck shared in it) with known slide changes, encoded as the
desktop keeps a recording's screen (two frames a second, H.264), and given to the finder. What
it found is scored against what was drawn:

- a slide shown (once, however the layout changed round it while it was up) is **found** when
  entries cover at least half of the time it was up, and
  **missed** otherwise; an entry that covers no slide that counts (nothing shared, a slide
  flipped past, a page while it scrolled) is **made up**; a slide shown once that came out as
  two or more entries, not linked by ``again``, is **split**;
- for each found slide, how far its start and end are from the truth (seconds), and how its
  box compares with where the slide was drawn at the moment of its picture (intersection over
  union, and the largest distance of a side in pixels);
- for each slide shown a second time, whether its entry's ``again`` points at the first;
- the time the finder took, per minute of meeting.

The meetings are drawings, not recordings: tiles are drawn heads and rooms, the deck is
invented. They test the finder's logic on the cases it was built for; they say nothing of how
it does on a real meeting.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tests"))

from audiocool_desktop import slides  # noqa: E402
from drawn_meetings import Meeting, write  # noqa: E402

KINDS = ("strip", "column", "light", "dim", "layouts", "share-stops", "flips", "scrolling", "deck", "grid-only")


def meeting(kind: str, seed: int, size: tuple[int, int]) -> tuple[Meeting, list[tuple[int, int]]]:
    """A drawn meeting of a kind, varied by ``seed``, and the stretches (ms) in which a page was
    shared that scrolls by turns: an entry there is a picture of it at rest, not made up."""
    rng = np.random.default_rng(seed)
    tiles = tuple(rng.choice(["camera", "camera", "avatar", "avatar", "logo", "room"], int(rng.integers(4, 8))))
    m = Meeting(size=size, tiles=tiles, theme="light" if kind == "light" else "dark",
                bars=(26, 26, 28) if kind == "dim" else (47, 47, 52), app=kind != "deck")
    other: list[tuple[int, int]] = []
    order = list(rng.permutation(12))
    layout = "column" if kind == "column" else "strip"

    def slide_run(count: int, layout: str = layout, extras: bool = True) -> None:
        for _ in range(count):
            index = order.pop(0) if order else int(rng.integers(0, 12))
            seconds = float(rng.integers(6, 40))
            extra: dict = {}
            roll = rng.random() if extras else 1.0
            if roll < 0.15:
                extra["pointer"] = True
            elif roll < 0.3:
                extra["lines"] = [(0, 1), (3, 2), (6, 3), (9, 5)]
                seconds = max(seconds, 14)
            elif roll < 0.4:
                extra["popup"] = (2, 6)
                seconds = max(seconds, 10)
            elif roll < 0.5:
                extra["video"] = True
            m.show(index, seconds, layout=layout, **extra)
            if rng.random() < 0.15 and m.truth:  # back to an earlier one
                earlier = m.truth[int(rng.integers(0, len(m.truth)))].slide
                m.show(earlier, float(rng.integers(6, 20)), layout=layout)

    if kind == "grid-only":
        m.show(None, 180)
    elif kind == "share-stops":
        m.show(None, float(rng.integers(20, 60)))
        slide_run(4)
        m.show(None, float(rng.integers(20, 60)))
        slide_run(3)
        m.show(None, 20)
    elif kind == "layouts":
        slide_run(3, "strip")
        held = int(rng.integers(0, 12))
        for place in ("strip", "column", "panel"):  # one slide up while the window changes round it
            m.show(held, float(rng.integers(8, 20)), layout=place)
        slide_run(3, "panel")
    elif kind == "flips":
        slide_run(2)
        for _ in range(3):
            # Slides 12 and up are never shown otherwise: each flipped-past one differs from its neighbours.
            for index in rng.permutation(np.arange(12, 30))[:int(rng.integers(2, 6))]:
                m.show(int(index), float(rng.choice([0.5, 1.0, 1.5, 2.0])), layout=layout, counts=False)
            slide_run(2)
    elif kind == "scrolling":
        slide_run(2)
        start = m.k * 500
        m.show(0, 120, layout=layout, scroll=(60, 4, float(rng.integers(3, 12))))
        other.append((start, m.k * 500))
        slide_run(2)
    else:
        slide_run(10)
    return m, other


def showings(m: Meeting) -> list[dict]:
    """The slides shown, one for each time a slide was put up: a slide that stayed up while the
    layout changed round it is one showing, in several places."""
    out: list[dict] = []
    for shown in m.truth:
        if out and out[-1]["slide"] == shown.slide and out[-1]["end"] == shown.t:
            out[-1]["end"] = shown.end
            out[-1]["places"].append((shown.t, shown.end, shown.box))
        else:
            out.append({"t": shown.t, "end": shown.end, "slide": shown.slide, "places": [(shown.t, shown.end, shown.box)]})
    return out


def score(result: dict, m: Meeting, other: list[tuple[int, int]]) -> dict:
    entries = result["slides"]
    truth = showings(m)
    found, missed, starts, ends, ious, sides = 0, 0, [], [], [], []
    used: dict[int, list[int]] = {}
    for n, shown in enumerate(truth):
        cover = [(min(e["end"], shown["end"]) - max(e["t"], shown["t"]), i) for i, e in enumerate(entries)]
        mine = [i for c, i in cover if c > 0]
        total = sum(c for c, _ in cover if c > 0)
        if total * 2 < shown["end"] - shown["t"]:
            missed += 1
            continue
        found += 1
        used[n] = mine
        best = entries[max(cover)[1]]
        starts.append(abs(best["t"] - shown["t"]) / 1000)
        ends.append(abs(best["end"] - shown["end"]) / 1000)
        # The box is scored against where the slide was at the moment its picture is from.
        at = [box for t, end, box in shown["places"] if t <= best["shot"] < end]
        b = at[0] if at else max(shown["places"], key=lambda p: min(best["end"], p[1]) - max(best["t"], p[0]))[2]
        a = best["box"]
        inter = max(min(a[2], b[2]) - max(a[0], b[0]), 0) * max(min(a[3], b[3]) - max(a[1], b[1]), 0)
        union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
        ious.append(inter / union)
        sides.append(max(abs(x - y) for x, y in zip(a, b)))
    claimed = {i for mine in used.values() for i in mine}
    resting = {i for i, e in enumerate(entries) if i not in claimed and any(a <= e["shot"] < b for a, b in other)}
    made_up = sum(1 for i in range(len(entries)) if i not in claimed and i not in resting)
    split = 0
    for n, mine in used.items():
        if len(mine) > 1 and any(entries[i]["again"] not in mine for i in mine[1:]):
            # Neighbouring entries of one showing are fine when one says it is the other again.
            split += sum(1 for i in mine[1:] if entries[i]["again"] not in mine)
    again_right = again_total = 0
    first_of: dict[int, int] = {}
    for n, shown in enumerate(truth):
        if n not in used:
            continue
        entry = max(used[n], key=lambda i: min(entries[i]["end"], shown["end"]) - max(entries[i]["t"], shown["t"]))
        if shown["slide"] in first_of and first_of[shown["slide"]] != entry:
            again_total += 1
            again_right += entries[entry]["again"] == first_of[shown["slide"]] or (
                entries[entry]["again"] is not None and entries[entry]["again"] == entries[first_of[shown["slide"]]]["again"])
        first_of.setdefault(shown["slide"], entry)
    return {"shown": len(truth), "found": found, "missed": missed, "madeUp": made_up, "split": split, "entries": len(entries),
            "scrolledPictures": len(resting), "scrolledMinutes": sum(b - a for a, b in other) / 60_000,
            "startS": starts, "endS": ends, "iou": ious, "sidePx": sides, "againRight": again_right, "againTotal": again_total}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--seeds", type=int, default=3, help="how many meetings of each kind")
    parser.add_argument("--first-seed", type=int, default=1, help="the seed of the first of them")
    parser.add_argument("--size", default="960x540")
    parser.add_argument("--kinds", nargs="*", default=list(KINDS))
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    size = tuple(int(v) for v in args.size.split("x"))
    rows, raw = {}, []
    with tempfile.TemporaryDirectory() as folder:
        for kind in args.kinds:
            totals: dict = {}
            for seed in range(args.first_seed, args.first_seed + args.seeds):
                m, other = meeting(kind, seed, size)
                path = Path(folder) / f"{kind}-{seed}.mp4"
                info = write(m.frames, path)
                began = time.perf_counter()
                result = slides.find(path, info)
                took = time.perf_counter() - began
                scored = score(result, m, other)
                scored.update(kind=kind, seed=seed, minutes=len(m.frames) / 120, seconds=took)
                raw.append(scored)
                for key, value in scored.items():
                    if isinstance(value, list):
                        totals.setdefault(key, []).extend(value)
                    elif isinstance(value, (int, float)) and key != "seed":
                        totals[key] = totals.get(key, 0) + value
                print(f"{kind} seed {seed}: {scored['found']}/{scored['shown']} found, {scored['madeUp']} made up, "
                      f"{scored['split']} split, {took:.1f} s", file=sys.stderr)
            rows[kind] = totals

    def median(values):
        return f"{statistics.median(values):.1f}" if values else "-"

    def high(values, q=0.9):
        return f"{sorted(values)[min(int(q * len(values)), len(values) - 1)]:.1f}" if values else "-"

    print(f"Meetings drawn at {size[0]} x {size[1]}, {args.seeds} of each kind (seeds {args.first_seed} to {args.first_seed + args.seeds - 1}).\n")
    print("| Kind | Minutes | Slides shown | Found | Missed | Made up | Split | Start off, median / 90th (s) | End off, median / 90th (s) "
          "| Box IoU, mean / least | Side off, most (px) | Shown again, linked | Finder, s per minute |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    scrolled = rows.get("scrolling")
    for kind, t in rows.items():
        iou = t.get("iou", [])
        print(f"| {kind} | {t['minutes']:.1f} | {t['shown']} | {t['found']} | {t['missed']} | {t['madeUp']} | {t['split']} "
              f"| {median(t.get('startS', []))} / {high(t.get('startS', []))} | {median(t.get('endS', []))} / {high(t.get('endS', []))} "
              f"| {f'{np.mean(iou):.3f} / {min(iou):.3f}' if iou else '-'} | {max(t.get('sidePx', []), default='-')} "
              f"| {t['againRight']} of {t['againTotal']} | {t['seconds'] / t['minutes']:.2f} |")
    if scrolled:
        print(f"\nA page scrolled by turns for {scrolled['scrolledMinutes']:.1f} minutes in all gave {scrolled['scrolledPictures']} pictures.")
    if args.json:
        args.json.write_text(json.dumps(raw, indent=1))


if __name__ == "__main__":
    main()
