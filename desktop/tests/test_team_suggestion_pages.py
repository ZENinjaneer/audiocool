"""What the pages make of the team suggested for a session of the person's own Library, by the
people named in it (``teamSuggestion``, suggest.py): the words of it, the hint on its row in the
Library, and which team each session ticked in the Library's select mode goes to and what the bar
says of it; and that the meeting's page and the bar offer it. The pages' own functions are taken
out of static/app.js and run in Node (as test_library_pages.py does). Skipped where Node isn't
installed; tools/sharing_check.py sees the same pages in Chrome."""

import json
import re
import subprocess

import pytest

from test_loss_promise import NODE, STATIC, declaration

pytestmark = pytest.mark.skipif(NODE is None, reason="needs Node to run the pages' script")

APP = ["const plural", "const groupName", "const sentence", "const ROLE_WORDS", "const teamName", "function moveTargets(", "function bulkSaid(",
       "function bulkOutcome(", "function suggestionWords(", "function suggestHint(", "function suggestedPlan(", "function suggestedTo("]

RESEARCH = {"id": "g-research", "name": "research", "path": "/audiocool-teams/research"}
DESIGN = {"id": "g-design", "name": "design", "path": "/audiocool-teams/design"}


def name_of(start: str) -> str:
    return start.split()[1].split("(")[0]


def page(calls: list) -> list:
    """Each of ``calls`` ([name, [arguments]]) run in Node on the page's functions."""
    app = (STATIC / "app.js").read_text()
    code = "\n".join(declaration(app, n) for n in APP)
    fns = [name_of(n) for n in APP if name_of(n)[0].islower()]
    program = (f"'use strict';\n{code}\nconst fns = {{{', '.join(fns)}}};\nconst calls = {json.dumps(calls)};\n"
               "process.stdout.write(JSON.stringify(calls.map(([f, a]) => fns[f](...a) ?? null)));\n")
    out = subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


def session(sid: str, team: dict | None = None, named: int = 3, on: int = 2) -> dict:
    """One of /ui/api/sessions's, with a team suggested for it (``team``) or none."""
    return {"id": sid, "title": f"Meeting {sid}", "teamSuggestion": {"team": team, "named": named, "onTeam": on} if team else None}


def test_a_suggestion_says_how_many_of_the_people_named_are_on_the_team():
    said = page([["suggestionWords", [{"team": RESEARCH, "named": 5, "onTeam": 4}]],
                 ["suggestionWords", [{"team": RESEARCH, "named": 2, "onTeam": 2}]],
                 ["suggestionWords", [{"team": DESIGN, "named": 3, "onTeam": 3}]],
                 ["suggestionWords", [{"team": {"id": "g-x", "path": "/audiocool-teams/x"}, "named": 4, "onTeam": 2}]],
                 ["suggestionWords", [None]], ["suggestionWords", [{"team": RESEARCH, "named": 0, "onTeam": 0}]]])
    assert said == ["4 of the 5 people named are on research", "Both people named are on research", "All 3 people named are on design",
                    "2 of the 4 people named are on x", "", ""]


def test_a_sessions_row_in_the_library_has_a_hint_of_its_team():
    hint, none, nothing = page([["suggestHint", [session("a", RESEARCH)]], ["suggestHint", [session("b")]], ["suggestHint", [{"id": "c"}]]])
    assert hint == {"words": "Suggested: research", "title": "2 of the 3 people named are on research. Its page moves it there, or Select here."}
    assert none is None and nothing is None


def test_the_sessions_ticked_go_each_to_its_own_team_and_the_bar_says_what_was_done():
    ticked = [session("a", RESEARCH), session("b"), session("c", DESIGN), session("d", RESEARCH)]
    plan, one, mixed, none = page([["suggestedPlan", [ticked]], ["suggestedTo", [{"moves": [{"team": RESEARCH, "sessions": [{"id": "a"}, {"id": "d"}]}]}]],
                                   ["suggestedTo", [{"moves": [{"team": RESEARCH, "sessions": [{"id": "a"}, {"id": "d"}]}, {"team": DESIGN, "sessions": [{"id": "c"}]},
                                                               {"team": {"id": "g-z", "name": "z"}, "sessions": []}]}]],
                                   ["suggestedPlan", [[session("b")]]]])
    # By team, in the order they first come; one with no team suggested is left out of every move.
    assert [(m["team"]["id"], [s["id"] for s in m["sessions"]]) for m in plan["moves"]] == [("g-research", ["a", "d"]), ("g-design", ["c"])]
    assert [s["id"] for s in plan["none"]] == ["b"]
    assert one == "research" and mixed == "the teams suggested for them (2 to research, 1 to design)"
    assert none == {"moves": [], "none": [session("b")]}
    # What the bar says, as for any move: what was moved where, and each not moved with why.
    (said,) = page([["bulkSaid", [{"act": "move", "to": mixed}, 3, [{"title": "Meeting b", "why": "no team is suggested for it"}]]]])
    assert said == {"said": "3 sessions moved to the teams suggested for them (2 to research, 1 to design)",
                    "refused": ["“Meeting b”: No team is suggested for it."]}


def test_the_meeting_page_and_the_librarys_bar_offer_it_to_its_owner_alone():
    app = (STATIC / "app.js").read_text()
    # The meeting's page: for its owner, in their own Library (no ``space``: not shared, not a team's).
    assert "const sg = !space && may().owner && data.teamSuggestion" in app
    for line in ('id="suggest-move">${icon(\'team\')}Move to ${name}</button>', 'id="suggest-not">Not this one</button>',
                 "await api(`${base}/team-suggestion/${encodeURIComponent(sg.team.id)}`, { method: 'DELETE' })",
                 "moveTo(moveTargets([sg.team], null)[0], e.currentTarget)",
                 '<div id="ended"></div>\n            <div id="suggest"></div>'):
        assert line in app, line
    # Drawn with the page, and again as the server's answer to the page's asking changes.
    assert "renderBanner();\n      renderSuggestion();\n    }" in app
    assert "else { renderBanner(); renderRecapJob(); renderSuggestion(); }" in app
    # The Library: its own list has the bar's Move to suggested teams, moved one team at a time
    # as any move is; a team's list hasn't.
    assert app.count("suggested: true") == 1 and "share: true, suggested: true," in app
    assert "json: { meetings: refs, to: { team: m.team.id } }" in app and "if (b.id === 'bulk-suggested') { moveSuggested(); return; }" in app
    assert re.search(r"suggested\.disabled = busy \|\| !suggestedPlan\(ticked\(\)\)\.moves\.length", app)
    # Each row says so, where there is one.
    assert '${hint ? html`<span class="session-suggest" title="${hint.title}">' in app


def test_the_functions_taken_out_here_are_each_the_only_one_of_their_name():
    source = (STATIC / "app.js").read_text()
    for name in {name_of(s) for s in APP if s.startswith("function ")}:
        assert len(re.findall(rf"\bfunction\s+{name}\s*\(", source)) == 1, name
    for name in {name_of(s) for s in APP if s.startswith("const ")}:
        assert len(re.findall(rf"\bconst\s+{name}\s*=", source)) == 1, name
