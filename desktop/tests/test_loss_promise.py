"""What the pages say of a recording's missing sound, against the server's rule (delivery() in
streams.py): the Record page's promise that the session will say so (sessionWillSay in
static/record.js), and the session page's sentence for it (lostWords in static/app.js). The
pages' own functions are taken out of their scripts and run in Node. Skipped where Node isn't
installed (it is no dependency of the app; tools/record_check.py sees the same in Chrome)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from audiocool_desktop import streams

NODE = shutil.which("node") or shutil.which("nodejs")
pytestmark = pytest.mark.skipif(NODE is None, reason="needs Node to run the pages' script")

STATIC = Path(streams.__file__).with_name("static")


def declaration(source: str, start: str) -> str:
    """The declaration in `source` that begins with `start`: a one-line `const` to its end, or a
    function to its closing brace."""
    at = source.index(start)
    if start.startswith("const "):
        return source[at:source.index(";\n", at) + 1]
    depth, i = 0, source.index("{", at)
    while True:
        depth += {"{": 1, "}": -1}.get(source[i], 0)
        if depth == 0:
            return source[at:i + 1]
        i += 1


def run_page(script: str, names: list[str], calls: list) -> list:
    """Each of `calls` ([name, argument]) run in Node on the declarations `names` of static/`script`."""
    source = (STATIC / script).read_text()
    code = "\n".join(declaration(source, n) for n in names)
    lookup = "{" + ", ".join(n.split()[1].split("(")[0] for n in names if n.split()[1][0].islower()) + "}"
    program = f"'use strict';\n{code}\nconst fns = {lookup};\nconst calls = {json.dumps(calls)};\n" \
              "process.stdout.write(JSON.stringify(calls.map(([f, a]) => fns[f](a))));\n"
    out = subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


def report(recording_ms: int, lost_ms: int, filled_ms: int = 0, worst_ms: int = 0) -> dict:
    return {"how": "graph", "recordingMs": recording_ms, "lostMs": lost_ms, "filledMs": filled_ms, "worstMinuteMs": worst_ms, "gaps": 1, "places": []}


def session_says(final: dict) -> bool:
    """What the session will say of a recording ended with this report, all its sound held."""
    return streams.delivery({"state": "ended", "capture": final}, final["recordingMs"])["missing"]


def test_the_record_page_promises_only_what_the_session_will_say_however_long_it_goes_on():
    # Reports the page can make while it records: losses spread over minutes (the share of the
    # recording so far over a hundredth while no minute had half a second), within a minute,
    # put back as silence, and none. Whatever the page promises on one of them, the session has
    # to say at the end of a recording that went on from there, losing nothing more.
    seen = [
        report(76_000, 877, worst_ms=450),  # 450 ms at 8 s and again at 72 s, at 76 s
        report(60_000, 650, worst_ms=320),
        report(40_000, 405, filled_ms=400, worst_ms=490),
        report(75_000, 545, worst_ms=558),
        report(100_000, 800, filled_ms=800, worst_ms=499),
        report(200_000, 1158, worst_ms=585),
        report(30_000, 520, filled_ms=520, worst_ms=200),
        report(20_000, 0),
    ]
    promised = run_page("record.js", ["const LOSS_MS", "const sessionWillSay"], [["sessionWillSay", r] for r in seen])
    for r, promise in zip(seen, promised):
        for longer in (1, 2, 10, 100):
            final = {**r, "recordingMs": r["recordingMs"] * longer}
            assert not promise or session_says(final), (r, longer)
    # The page promises it where the session will say it whatever the length: half a second put
    # back as silence, or missing within a minute.
    assert promised == [False, False, False, True, True, True, True, False]


def test_the_session_says_less_than_half_a_second_missing_as_less_than_a_second():
    # The most missing within a minute can carry a recording over the rule with what is missing
    # at the end under half a second (the measure runs above the loss for a moment after a hold).
    worst = streams.delivery({"state": "ended", "capture": report(41_000, 460, worst_ms=520)}, 41_000)
    over = streams.delivery({"state": "ended", "capture": report(75_000, 545, worst_ms=558)}, 75_000)
    filled = streams.delivery({"state": "ended", "capture": report(240_000, 2400, filled_ms=2400, worst_ms=2400)}, 240_000)
    assert worst["missing"] and over["missing"] and filled["missing"]
    said = run_page("app.js", ["function fmtDuration", "function lostWords"], [["lostWords", d] for d in (worst, over, filled)])
    assert said[0] == "Less than a second of the 41 s recorded didn't reach the page that recorded it."
    assert said[1] == "About 1 s of the 1 min recorded didn't reach the page that recorded it."
    assert said[2].startswith("About 2 s of the 4 min recorded didn't reach the page that recorded it; where the browser said so, it is silence")
    assert not any(re.search(r"\b0 s\b", s) for s in said), said
