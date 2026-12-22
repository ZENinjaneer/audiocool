"""Who the meeting page shows how much each person spoke (showsFigures in static/app.js): on the
single-user app whoever has the page, and where people sign in the server's admins alone. The Stats
tab and the Speakers tab's shares come from statRows, the transcript's marks where somebody came in
while somebody else was speaking from overMarks, and how long a tile of the meeting's screen was
marked as speaking from markedFor (screenTiles, missedWords). The server sends nobody else the
figures (test_figures_for_admins.py); the page doesn't show any that come all the same. The page's
own functions are taken out of its script and run in Node. Skipped where Node isn't installed (it
is no dependency of the app)."""

import json
import re
import subprocess

import pytest

from test_loss_promise import NODE, STATIC, declaration

pytestmark = pytest.mark.skipif(NODE is None, reason="needs Node to run the page's script")

PAGE = ["const ESC", "const esc", "class Raw", "const raw", "const out", "const html", "function fmtDuration(", "const plural",
        "function showsFigures(", "const markedFor", "function screenTiles(", "const missedWords", "function statRows(", "const overMarks"]

#: /ui/api/info's ``signedIn`` for whoever has the page: nobody (the single-user app), one of the
#: server's admins, somebody who isn't, and somebody signed in to a server that says nothing of it.
ALONE, ADMIN, MEMBER, UNSAID = None, {"username": "boss", "admin": True}, {"username": "ada", "admin": False}, {"username": "ada"}

#: A meeting's answer with the figures in it, as the server gives them to an admin: who spoke how
#: much, a place where Grace came in on Ada, and the screen's tiles with how long each was marked.
FIGURES = {
    "statistics": {"rows": [{"kind": "person", "name": "Ada Lovelace", "voices": [0], "share": 0.9, "speechMs": 9500, "words": 33, "turns": 2},
                            {"kind": "person", "name": "Grace Hopper", "voices": [1], "share": 0.1, "speechMs": 550, "words": 2, "turns": 1},
                            {"kind": "unattributed", "voices": [2], "share": 0, "speechMs": 0, "words": 0}],
                   "totals": {"speechMs": 10050, "lengthMs": 12000}, "onScreen": True},
    "talkover": {"r1": [{"line": 1, "by": 1, "on": 0, "words": "which fence"}]},
    "who": {"screens": {"r1": {"read": {"detector": "meet", "tiles": [
        {"name": "Ada Lovelace", "markedMs": 9500, "silentMs": 0}, {"name": "Grace Hopper", "markedMs": 0, "silentMs": 0},
        {"name": "Alan Turing", "markedMs": 30000, "silentMs": 30000}]},
        "missed": [{"name": "Alan Turing", "markedMs": 30000, "silentMs": 30000, "moments": [{"t": 5000}]}]}}},
}


def without_figures(d: dict) -> dict:
    """The same meeting's answer as the server gives it to anybody but an admin: no statistics nor
    talkover, and the screen's tiles and those not heard by name alone (server.py, who_is_who)."""
    screen = d["who"]["screens"]["r1"]
    return {"who": {"screens": {"r1": {"read": {**screen["read"], "tiles": [{"name": t["name"]} for t in screen["read"]["tiles"]]},
                                       "missed": [{"name": m["name"], "moments": m["moments"]} for m in screen["missed"]]}}}}


def page(cases: list) -> list:
    """What the page makes of each of ``cases`` ([signedIn, the meeting's answer]): whether it
    shows the figures, the people of its Stats tab (none: no Stats tab, no shares on the Speakers
    tab), its totals, the transcript's marks, and the words of the screen's tiles and of those the
    recording didn't hear."""
    app = (STATIC / "app.js").read_text()
    code = "\n".join(declaration(app, n) for n in PAGE)
    program = rf"""'use strict';
let INFO = null, data = null;
const recInfo = () => ({{ id: 'r1' }});
{code}
const words = (r) => out(r).replace(/<[^>]+>/g, '').replace(/\s+/g, ' ').trim();
process.stdout.write(JSON.stringify({json.dumps(cases)}.map(([signedIn, d]) => {{
  INFO = {{ signedIn }}; data = d;
  const st = statRows(), screen = d.who.screens.r1;
  return {{ shows: showsFigures(INFO), people: st.people.map((p) => p.name), totals: st.totals, nobody: !!st.nobody, marks: overMarks().length,
           tiles: words(screenTiles(screen.read)), missed: screen.missed.map(missedWords) }};
}})));
"""
    done = subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_figures_are_shown_on_the_single_user_app_and_to_a_servers_admins_alone():
    assert [p["shows"] for p in page([[who, FIGURES] for who in (ALONE, ADMIN, MEMBER, UNSAID)])] == [True, True, False, False]


def test_an_admin_and_the_single_user_app_have_the_stats_tab_the_shares_and_the_marks():
    for seen in page([[ALONE, FIGURES], [ADMIN, FIGURES]]):
        assert seen["people"] == ["Ada Lovelace", "Grace Hopper"] and seen["nobody"] and seen["totals"]["speechMs"] == 10050
        assert seen["marks"] == 1
        assert "Ada Lovelace marked as speaking for 10 s" in seen["tiles"] and "Grace Hopper never marked as speaking" in seen["tiles"]
        assert "for 30 s of that the recording has no speech" in seen["tiles"] and "somebody who never speaks is never marked" in seen["tiles"]
        assert seen["missed"] == ["Marked as speaking for 30 s; for 30 s of that the recording has no speech."]


def test_anybody_else_has_names_and_no_figures_even_where_the_answer_has_them():
    # As the server answers them, and (should a figure come all the same, from an older server or
    # a cached answer) with the figures in the answer: no Stats tab, no shares, no marks, and the
    # screen's tiles and those the recording didn't hear by name, the warning in words.
    for seen in page([[who, d] for who in (MEMBER, UNSAID) for d in (without_figures(FIGURES), FIGURES)]):
        assert seen["people"] == [] and not seen["nobody"] and seen["totals"] is None and seen["marks"] == 0
        tiles = seen["tiles"]
        assert tiles.startswith("3 tiles read from the picture.") and all(n in tiles for n in ("Ada Lovelace", "Grace Hopper", "Alan Turing"))
        assert "marked as speaking" not in tiles and "of that the recording" not in tiles and "never marked" not in tiles
        assert re.search(r"\d+ (s|min)\b", tiles) is None
        assert seen["missed"] == ["Marked as speaking on the screen, with no speech of theirs in the recording."]


def test_how_long_somebody_unheard_was_marked_is_said_only_where_the_page_has_it_to_show():
    # The Details' and the notices' words for somebody the screen shows speaking whom the
    # recording didn't hear, and the Speakers tab's (missedWords, run above): each says for how
    # long only behind markedFor.
    app = (STATIC / "app.js").read_text()
    lines = [line for line in app.splitlines() if re.search(r"\bm\.(markedMs|silentMs)\b", line)]
    assert len(lines) == 3 and all("markedFor(m)" in line for line in lines)
    # And the figures of a meeting's answer are read by the functions above alone (renderStats,
    # overStats and the Speakers tab's shares go by statRows), so that none goes round them.
    uses = lambda pattern: [line.strip()[:40] for line in app.splitlines() if re.search(pattern, line)]  # noqa: E731
    assert uses(r"\bdata\.statistics\b") == ["const st = showsFigures(INFO) ? data.sta", "const to = data.statistics && data.stati"]
    assert uses(r"\bdata\.talkover\b") == ["const overMarks = () => { const info = r"]
    assert "statRows().people.length && 'stats'" in app
