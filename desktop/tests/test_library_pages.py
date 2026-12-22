"""What the pages make of team libraries, moving meetings and sharing many at once, on a server
people sign in to: "Shared with you" grouped by who shared each meeting or by the way it came to
the person (a team, another of their groups, or by name) and shown for one person or way alone;
"Shared by you" by whom the person's own are shared with; whom the sessions ticked in the Library
are shared with, and what the bar says the server did and refused; where sessions may be moved,
and where a new recording or upload goes (and what the Record and Import pages send for it); what
a person may do in a team's meeting, and how its page says whose it is. The pages' own functions
are taken out of static/app.js and static/record.js and run in Node (as test_sharing_pages.py
does). Skipped where Node isn't installed; tools/sharing_check.py sees the same pages in Chrome."""

import json
import re
import subprocess

import pytest

from test_loss_promise import NODE, STATIC, declaration

pytestmark = pytest.mark.skipif(NODE is None, reason="needs Node to run the pages' script")

APP = ["const plural", "const groupName", "function groupCalled(", "const sentence", "const ROLE_WORDS", "const EVERYONE", "function groupWords(",
       "const groupInWords", "function shareName(", "const shareOut", "const SPACE_KEY", "const SESSION_ID", "function sharedRoute(", "function sessionHash(",
       "function sessionRights(", "function accessWords(", "const whenMs", "const SHARED_BY", "function sharerOf(", "function cameThrough(",
       "function sharedFilters(", "function sharedShown(", "function sharedGroups(", "function sameShare(", "function sharedAmong(", "function bulkSaid(",
       "function bulkOutcome(", "const teamName", "const teamHash", "function moveTargets(", "function whereChoices(", "function sharedByYou(",
       "function teamAbout(", "function uploadQuery(", "const uploadedHash", "function meetingHash("]
RECORD = ["function streamTeam(", "function recordedHash(", "function whereHint("]
#: Stand-ins for what the page has from the browser: a day's label (the page's own says "Today",
#: "Yesterday" and so on, by the clock) as the ISO date.
STAND_INS = "const dayLabel = (ms) => new Date(ms).toISOString().slice(0, 10);\n"
HELPERS = ("const byDay = (list, groups) => sharedGroups(list, 'date', groups, dayLabel);\n"
           "const query = (...a) => uploadQuery(...a).toString();\n")

RESEARCH = {"path": "/audiocool-teams/research", "name": "research", "team": True, "owner": True}
DESIGN = {"path": "/audiocool-teams/design", "name": "design", "team": True, "owner": False}
STAFF = {"path": "/staff", "name": "staff", "team": False, "owner": False}
EVERYBODY = {"path": "/audiocool-users", "name": "audiocool-users", "team": False, "owner": False, "users": True, "admins": False}
GROUPS = [EVERYBODY, STAFF, RESEARCH, DESIGN]
GRACE = {"username": "grace", "name": "Grace Example"}
ALAN = {"username": "alan", "name": "Alan Example"}
ZED = {"username": "zed", "name": ""}
BOSS = {"username": "boss", "name": "Boss Example"}
SID = "2026-12-21_10-00-00_a1b2"
TEAM_KEY = "t" + "0f8fad5b" * 4
PERSON_KEY = "u" + "1a2b3c4d" * 4
#: The person's teams, as /ui/api/team-libraries gives them.
TEAMS = [{"id": "g-research", "name": "research", "path": RESEARCH["path"], "space": TEAM_KEY, "owner": True, "mayManage": True, "sessions": []},
         {"id": "g-design", "name": "design", "path": DESIGN["path"], "space": None, "owner": False, "mayManage": False, "sessions": []}]


def name_of(start: str) -> str:
    return start.split()[1].split("(")[0]


def page(calls: list) -> list:
    """Each of ``calls`` ([name, [arguments]]) run in Node on the pages' functions."""
    app, record = (STATIC / "app.js").read_text(), (STATIC / "record.js").read_text()
    code = "\n".join([declaration(app, n) for n in APP] + [declaration(record, n) for n in RECORD])
    fns = [name_of(n) for n in APP + RECORD if name_of(n)[0].islower()]
    program = (f"'use strict';\n{STAND_INS}{code}\n{HELPERS}\n"
               f"const fns = {{{', '.join(fns)}, byDay, query}};\nconst calls = {json.dumps(calls)};\n"
               "process.stdout.write(JSON.stringify(calls.map(([f, a]) => fns[f](...a) ?? null)));\n")
    out = subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


def shared(sid: str, owner: dict, via: str, day: str, role: str = "viewer", by: dict | None = None, team: dict | None = None) -> dict:
    """One of /ui/api/shared's meetings (``by``: who made the share, the owner unless given)."""
    item = {"space": PERSON_KEY, "id": sid, "title": f"Meeting {sid}", "startedAt": f"{day}T10:00:00Z", "durationMs": 60000,
            "owner": owner, "role": role, "via": via, "sharedBy": by or owner}
    return {**item, "team": team} if team else item


#: Newest first, as the page sorts them.
LIST = [shared("s1", GRACE, RESEARCH["path"], "2026-12-20", "editor"), shared("s2", ALAN, "person", "2026-12-20"),
        shared("s3", GRACE, "person", "2026-12-19"), shared("s4", ZED, STAFF["path"], "2026-12-18"),
        shared("s5", ALAN, EVERYBODY["path"], "2026-12-18"), shared("s6", GRACE, DESIGN["path"], "2026-12-01"),
        shared("s7", ALAN, RESEARCH["path"], "2026-11-30")]


def ids(groups: list) -> list:
    return [(g["label"], [s["id"] for s in g["rows"]]) for g in groups]


def test_shared_with_you_by_who_shared_each_and_by_the_way_it_came():
    by_person, by_team, by_day = page([["sharedGroups", [LIST, "person", GROUPS]], ["sharedGroups", [LIST, "team", GROUPS]], ["byDay", [LIST, GROUPS]]])
    # By person: in the order of their names, each one's newest first; a person without a name by their username.
    assert ids(by_person) == [("Alan Example", ["s2", "s5", "s7"]), ("Grace Example", ["s1", "s3", "s6"]), ("zed", ["s4"])]
    assert [g["key"] for g in by_person] == ["person alan", "person grace", "person zed"]
    # By team: those shared with the person by name first, then the teams, their other groups, and everybody with a login last.
    assert ids(by_team) == [("With you directly", ["s2", "s3"]), ("design", ["s6"]), ("research", ["s1", "s7"]), ("staff", ["s4"]),
                            ("Everyone with a login here", ["s5"])]
    assert [g["key"] for g in by_team] == ["via person", f"via {DESIGN['path']}", f"via {RESEARCH['path']}", f"via {STAFF['path']}", f"via {EVERYBODY['path']}"]
    # By date, as before: a group for each day, in the list's order.
    assert ids(by_day) == [("2026-12-20", ["s1", "s2"]), ("2026-12-19", ["s3"]), ("2026-12-18", ["s4", "s5"]), ("2026-12-01", ["s6"]), ("2026-11-30", ["s7"])]


def test_by_person_is_by_whoever_made_the_share():
    # An admin shared Grace's with the person; a team's owner shared one of the team's beyond it
    # (its owner is then the team); the server didn't know who made one (by its owner, then).
    team = {"id": "g-ops", "name": "ops", "path": "/audiocool-teams/ops"}
    listed = [shared("a1", GRACE, "person", "2026-12-20", by=BOSS), shared("a2", {"username": None, "name": "ops"}, "person", "2026-12-19", by=GRACE, team=team),
              {**shared("a3", ALAN, "person", "2026-12-18"), "sharedBy": None}]
    assert ids(page([["sharedGroups", [listed, "person", GROUPS]]])[0]) == [("Alan Example", ["a3"]), ("Boss Example", ["a1"]), ("Grace Example", ["a2"])]


def test_a_group_the_person_isnt_in_by_that_name_is_told_by_its_own():
    # (Shared with a team the person is in through a group under it, which their token names instead.)
    team_of_hers = {"path": "/audiocool-teams/research/ml", "name": "ml", "team": False, "owner": False}
    groups = page([["sharedGroups", [[shared("s1", GRACE, RESEARCH["path"], "2026-12-20")], "team", [team_of_hers]]]])[0]
    assert ids(groups) == [("research", ["s1"])]
    assert page([["sharedGroups", [[], "team", GROUPS]], ["sharedGroups", [None, "person", GROUPS]]]) == [[], []]


def test_whose_meetings_shared_with_you_are_shown():
    filters = page([["sharedFilters", [LIST, GROUPS]]])[0]
    assert filters["people"] == [["person alan", "Alan Example (3)"], ["person grace", "Grace Example (3)"], ["person zed", "zed (1)"]]
    assert filters["ways"] == [["via person", "With you directly (2)"], [f"via {DESIGN['path']}", "design (1)"], [f"via {RESEARCH['path']}", "research (2)"],
                               [f"via {STAFF['path']}", "staff (1)"], [f"via {EVERYBODY['path']}", "Everyone with a login here (1)"]]
    shown = lambda only: [s["id"] for s, yes in zip(LIST, page([["sharedShown", [s, only, GROUPS]] for s in LIST])) if yes]  # noqa: E731
    assert shown("") == [s["id"] for s in LIST]
    assert shown("person grace") == ["s1", "s3", "s6"]
    assert shown("via person") == ["s2", "s3"]
    assert shown(f"via {RESEARCH['path']}") == ["s1", "s7"]
    assert shown("person nobody") == []
    assert page([["sharedFilters", [[], GROUPS]], ["sharedFilters", [None, GROUPS]]]) == [{"people": [], "ways": []}] * 2


def test_the_shared_list_is_grouped_and_filtered_as_its_address_says():
    # (So that it comes back the way it was left, and a link can open it so.)
    app = (STATIC / "app.js").read_text()
    start = app[app.index("async function sharedLibrary(el, r)"):app.index("async function sharedLibrary(el, r)") + 1600]
    assert "let by = SHARED_BY[r.params.get('by')] ? r.params.get('by') : 'date', only = r.params.get('only') || '';" in start
    assert "sharedShown(s, only, myGroups(INFO))" in start
    assert "if (signedIn && r.args[0] === 'shared') return sharedLibrary(el, r);" in app
    assert "sharedGroups(list, by, myGroups(INFO), groupLabel)" in app
    # (Anything but the choices offered is by date.)
    assert "by = SHARED_BY[e.target.value] ? e.target.value : 'date';" in app


GRACE_SHARE = {"kind": "person", "subject": "s-grace", "username": "grace", "name": "Grace Example", "role": "viewer"}
ALAN_SHARE = {"kind": "person", "subject": "s-alan", "username": "alan", "name": "Alan Example", "role": "editor"}
TEAM_SHARE = {"kind": "group", "path": RESEARCH["path"], "name": "research", "role": "editor"}
ALL_SHARE = {"kind": "group", "path": EVERYBODY["path"], "name": "audiocool-users", "role": "viewer"}


def test_stop_sharing_offers_whom_the_ticked_ones_are_shared_with():
    meetings = [{"id": "m1", "shares": [GRACE_SHARE, TEAM_SHARE]}, {"id": "m2", "shares": [{**TEAM_SHARE, "role": "viewer"}, ALAN_SHARE]},
                {"id": "m3", "shares": [{**GRACE_SHARE, "role": "editor"}, ALL_SHARE, None]}, {"id": "m4", "shares": []}, {"id": "m5"}]
    among = page([["sharedAmong", [meetings, GROUPS]]])[0]
    # Each once, with the meetings shared with them: the groups first, then the people, each by name.
    assert [(x["share"].get("path") or x["share"]["username"], x["ids"]) for x in among] == [
        (EVERYBODY["path"], ["m3"]), (RESEARCH["path"], ["m1", "m2"]), ("alan", ["m2"]), ("grace", ["m1", "m3"])]
    # A person is the same person by their lasting id (or, without one, their username); a group by its path.
    said = page([["sameShare", [GRACE_SHARE, {"kind": "person", "id": "s-grace"}]], ["sameShare", [GRACE_SHARE, {**GRACE_SHARE, "subject": "s-other"}]],
                 ["sameShare", [{"kind": "person", "username": "zed"}, {"kind": "person", "username": "zed"}]], ["sameShare", [TEAM_SHARE, {**TEAM_SHARE, "role": "viewer"}]],
                 ["sameShare", [TEAM_SHARE, {**GRACE_SHARE, "path": RESEARCH["path"]}]], ["sameShare", [TEAM_SHARE, None]],
                 ["sameShare", [{"kind": "person", "subject": "s-x", "username": "zed"}, {"kind": "person", "username": "zed"}]]])
    assert said == [True, False, True, True, False, False, False]
    assert page([["sharedAmong", [None, GROUPS]], ["sharedAmong", [[], GROUPS]]]) == [[], []]


def test_what_the_bar_says_the_server_did_and_refused():
    said = page([["bulkSaid", [{"act": "share", "whom": "research", "role": "editor"}, 3, []]],
                 ["bulkSaid", [{"act": "share", "whom": "Grace Example", "role": "viewer"}, 1, [{"title": "Planning call", "why": "that is whose the meeting is"}]]],
                 ["bulkSaid", [{"act": "unshare", "whom": "research"}, 1, []]], ["bulkSaid", [{"act": "unshare", "whom": "everyone with a login here"}, 2, []]],
                 ["bulkSaid", [{"act": "move", "to": "research"}, 2, [{"title": "", "why": "a job of it is queued or running: move it once its jobs are done"}]]],
                 ["bulkSaid", [{"act": "move", "to": "your Library"}, 0, [{"title": "Standup", "why": ""}]]]])
    assert said[0] == {"said": "research can edit 3 sessions now", "refused": []}
    assert said[1] == {"said": "Grace Example can view 1 session now", "refused": ["“Planning call”: That is whose the meeting is."]}
    assert said[2]["said"] == "1 session isn’t shared with research any more"
    assert said[3]["said"] == "2 sessions aren’t shared with everyone with a login here any more"
    assert said[4] == {"said": "2 sessions moved to research", "refused": ["“Untitled”: A job of it is queued or running: move it once its jobs are done."]}
    assert said[5] == {"said": "", "refused": ["“Standup”: Refused."]}


def test_each_session_ticked_is_told_by_the_servers_answer_for_it():
    # The server answers for each meeting asked for, in the order asked; a team's are told apart
    # by their space as well as their id (two libraries may each have one of an id).
    ticked = [{"id": "a", "title": "One"}, {"id": "b", "title": "Two"}, {"id": "c", "title": "Three"}, {"id": "d", "title": "Four"}]
    refs = [{"space": TEAM_KEY, "id": "a"}, {"space": TEAM_KEY, "id": "b"}, {"space": TEAM_KEY, "id": "c"}, {"space": TEAM_KEY, "id": "d"}]
    got = {"results": [{"space": "t" + "9" * 32, "id": "a", "ok": True}, {"space": TEAM_KEY, "id": "a", "ok": True, "changed": True},
                       {"space": TEAM_KEY, "id": "b", "ok": True, "changed": False}, {"space": TEAM_KEY, "id": "c", "ok": False, "status": 409, "error": "it is being recorded"}]}
    share, unshare, nothing, own = page([["bulkOutcome", [ticked, refs, got, "share"]], ["bulkOutcome", [ticked, refs, got, "unshare"]],
                                         ["bulkOutcome", [ticked, refs, None, "move"]],
                                         ["bulkOutcome", [ticked[:1], [{"id": "a"}], {"results": [{"space": PERSON_KEY, "id": "a", "ok": True}]}, "move"]]])
    assert share == {"done": ["a", "b"], "ok": ["a", "b"], "refused": [{"title": "Three", "why": "it is being recorded"}, {"title": "Four", "why": "the server said nothing of it"}]}
    # (Stopping sharing with somebody a meeting wasn't shared with changes nothing: not counted as done, nor refused.)
    assert unshare["done"] == ["a"] and unshare["ok"] == ["a", "b"] and len(unshare["refused"]) == 2
    assert nothing == {"done": [], "ok": [], "refused": [{"title": t, "why": "the server said nothing of it"} for t in ("One", "Two", "Three", "Four")]}
    assert own == {"done": ["a"], "ok": ["a"], "refused": []}  # (the person's own, named by id alone)


def test_where_sessions_may_be_moved():
    mine, teams_own, none = page([["moveTargets", [TEAMS, None]], ["moveTargets", [TEAMS, TEAMS[0]]], ["moveTargets", [[], None]]])
    # The person's own: into any of their teams.
    assert [(t["to"], t["words"], t["said"]) for t in mine] == [({"team": "g-research"}, "research", "research"), ({"team": "g-design"}, "design", "design")]
    assert mine[0]["hint"].startswith("research's library: everybody on the team can open it and change what is in it")
    # A team's: into another of them, or into the person's own Library.
    assert [(t["to"], t["words"], t["said"]) for t in teams_own] == [({"team": "g-design"}, "design", "design"), ({"library": True}, "My Library", "your Library")]
    assert none == []


def test_where_a_new_recording_or_upload_goes_and_what_is_sent_for_it():
    signed_in = {"signedIn": {"username": "ada", "groups": GROUPS}}
    said = page([["whereChoices", [TEAMS]], ["whereChoices", [[]]], ["whereChoices", [None]],
                 ["streamTeam", [signed_in, "g-design", TEAMS]], ["streamTeam", [signed_in, "", TEAMS]], ["streamTeam", [signed_in, "g-gone", TEAMS]],
                 ["streamTeam", [{"signedIn": None}, "g-design", TEAMS]], ["streamTeam", [None, "g-design", TEAMS]],
                 ["recordedHash", [SID, {"id": "g-research", "space": TEAM_KEY}]], ["recordedHash", [SID, None]], ["recordedHash", [SID, {"id": "g-research", "space": ""}]]])
    assert said[0] == [["", "My Library"], ["g-research", "research (team library)"], ["g-design", "design (team library)"]]
    assert said[1] == said[2] == [["", "My Library"]]  # (no teams: no choice is shown)
    # Into a team only where it is one of the person's, signed in; else their own Library, and nothing is sent.
    assert said[3] == {"id": "g-design", "name": "design"} and said[4:8] == [None] * 4
    # Ended, one recorded into a team's library opens there; one of the person's own as their own.
    assert said[8:] == [f"#/shared/{TEAM_KEY}/{SID}", f"#/session/{SID}", f"#/session/{SID}"]
    hint, own = page([["whereHint", [{"id": "g-design", "name": "design"}]], ["whereHint", [None]]])
    assert hint.startswith("The team's from the start: it never sits in your own Library. Everybody on design can open it once the recording ends")
    assert own.startswith("Your own Library.")
    # What the Record page sends: the team (and no "Who can see it", the team's), else who can see it.
    record = (STATIC / "record.js").read_text()
    assert "const sharing = team ? null : streamSharing(info(), rec.sharing);" in record
    assert "...(sharing ? { sharing } : {}), ...(team ? { team: team.id } : {}) }" in record
    # The question as it ends is for the person's own Library alone; the field is shown only where they have a team.
    assert "if (info() && info().signedIn && !into) recorded(sessionId, sharedAs);" in record and "location.hash = recordedHash(sessionId, into);" in record
    assert "$('#rec-where-field', el).hidden = choices.length < 2;" in record and "if (whoBox) whoBox.closest('label').hidden = !!team;" in record


def test_what_an_upload_says_of_where_it_goes_and_who_can_see_it():
    given = {"name": "call.m4a", "transcribe": "1"}
    said = page([["query", [given, "g-research", [TEAM_SHARE]]], ["query", [given, "", [TEAM_SHARE]]], ["query", [given, "", []]], ["query", [{}, "", None]],
                 ["uploadedHash", [{"id": SID, "space": TEAM_KEY}, {"id": "g-research", "name": "research"}]], ["uploadedHash", [{"id": SID, "space": PERSON_KEY}, None]]])
    assert said[0] == "name=call.m4a&transcribe=1&team=g-research"  # (into a team: the team's, so nobody else is named)
    assert said[1] == "name=call.m4a&transcribe=1&sharing=" + re.sub("%20", "+", __import__("urllib.parse").parse.quote(json.dumps({"shares": [TEAM_SHARE]}, separators=(",", ":")), safe="*-._"))
    assert said[2] == "name=call.m4a&transcribe=1" and said[3] == ""
    assert said[4:] == [f"#/shared/{TEAM_KEY}/{SID}", f"#/session/{SID}"]


def test_shared_by_you_by_whom_they_are_shared_with():
    sessions = [{"id": "m1", "title": "One", "shares": [GRACE_SHARE, TEAM_SHARE]}, {"id": "m2", "title": "Two", "shares": [ALL_SHARE, {**GRACE_SHARE, "role": "editor"}]},
                {"id": "m3", "title": "Three", "shares": [{"kind": "group", "path": STAFF["path"], "name": "staff", "role": "viewer"}, ALAN_SHARE]},
                {"id": "m4", "title": "Four", "shares": []}, {"id": "m5", "title": "Five"}, {"id": "m6", "title": "Six", "shares": [{"kind": "group"}, {"kind": "person"}, None]}]
    parts = page([["sharedByYou", [sessions, GROUPS]]])[0]
    # The teams first, then the person's other groups, everybody with a login, and the people, by name; each with what they can do.
    assert [(g["label"], g["kind"], [(x["s"]["id"], x["role"]) for x in g["rows"]]) for g in parts] == [
        ("research", "group", [("m1", "editor")]), ("staff", "group", [("m3", "viewer")]), ("Everyone with a login here", "group", [("m2", "viewer")]),
        ("Alan Example", "person", [("m3", "editor")]), ("Grace Example", "person", [("m1", "viewer"), ("m2", "editor")])]
    assert page([["sharedByYou", [[], GROUPS]], ["sharedByYou", [None, None]]]) == [[], []]


TEAM = {"id": "g-research", "name": "research", "path": RESEARCH["path"]}


def rights(access, signed_in=True) -> dict:
    return page([["sessionRights", [access, {"username": "ada"} if signed_in else None]]])[0]


def test_what_a_person_may_do_in_a_teams_meeting_and_with_their_own():
    member = rights({"role": "member", "mayEdit": True, "mayManage": False, "team": TEAM})
    assert member["edit"] and member["team"] and not any(member[k] for k in ("delete", "share", "move", "match", "remember", "owner", "folder"))
    # Who runs its jobs again also cancels them (DELETE /ui/api/shared/{space}/{id}/jobs/{jid}).
    assert member["rerun"] and member["cancel"]
    owner = rights({"role": "member", "mayEdit": True, "mayManage": True, "team": TEAM})
    assert owner["edit"] and owner["delete"] and owner["share"] and owner["move"] and not owner["match"] and not owner["remember"]
    admin = rights({"role": "admin", "mayEdit": False, "mayManage": True, "team": TEAM})
    assert admin["move"] and admin["share"] and admin["delete"] and not admin["edit"]
    # A member's part without the server's word edits it, and manages nothing.
    assert rights({"role": "member", "team": TEAM})["edit"] and not rights({"role": "member", "team": TEAM})["move"]
    # The person's own: moved into a team by them, where people sign in; nobody else's is theirs to move.
    assert rights(None)["move"] and not rights(None, signed_in=False)["move"]
    assert not rights({"role": "admin", "mayManage": True})["move"]  # (an admin, in somebody's own Library)
    assert not rights({"role": "editor", "via": "person", "mayEdit": True, "mayManage": False})["move"]
    # Shared beyond the team with somebody not on it: as any shared meeting.
    viewer = rights({"role": "viewer", "via": "person", "mayEdit": False, "mayManage": False, "team": TEAM})
    assert not any(viewer[k] for k in ("edit", "delete", "share", "move", "cancel"))


def test_everybody_on_a_team_runs_its_meetings_jobs_again_and_nobody_matches_them_to_a_voice_library():
    # Transcribing again, telling the voices apart and reading the screen (``rerun``) run in the
    # team's library against its own voice library: everybody on the team who may edit it does
    # them, as the meeting's owner does their own. Who said a line and the names suggested
    # (``match``) go by a person's voice library: the owner's alone, nobody's in a team's meeting.
    def rerun_and_match(access, signed_in=True):
        got = rights(access, signed_in)
        return got["rerun"], got["match"]
    assert rerun_and_match({"role": "member", "mayEdit": True, "mayManage": False, "team": TEAM}) == (True, False)
    assert rerun_and_match({"role": "member", "mayEdit": True, "mayManage": True, "team": TEAM}) == (True, False)
    assert rerun_and_match({"role": "member", "team": TEAM}) == (True, False)
    assert rerun_and_match({"role": "member", "mayEdit": False, "team": TEAM}) == (False, False)  # (the server's word, where it says no)
    assert rerun_and_match(None) == (True, True) and rerun_and_match(None, signed_in=False) == (True, True)  # (the person's own)
    for others in ({"role": "editor", "via": "person", "mayEdit": True, "mayManage": False},
                   {"role": "editor", "via": "person", "mayEdit": True, "mayManage": False, "team": TEAM},  # (shared beyond the team)
                   {"role": "viewer", "via": "person", "mayEdit": False, "mayManage": False, "team": TEAM},
                   {"role": "admin", "mayEdit": False, "mayManage": True, "team": TEAM},
                   {"role": "admin", "mayEdit": False, "mayManage": True},
                   {"role": "member", "mayEdit": True}):  # (no team: no such part anywhere else)
        assert rerun_and_match(others) == (False, False), others


def test_whose_a_teams_meeting_is_in_words():
    team_owner = {"username": None, "name": "research"}
    said = page([["accessWords", [{"role": "member", "owner": team_owner, "via": RESEARCH["path"], "mayEdit": True, "mayManage": False, "team": TEAM}]],
                 ["accessWords", [{"role": "member", "owner": team_owner, "via": RESEARCH["path"], "mayEdit": True, "mayManage": True, "team": TEAM}]],
                 ["accessWords", [{"role": "admin", "owner": team_owner, "mayEdit": False, "mayManage": True, "team": TEAM}]],
                 ["accessWords", [{"role": "viewer", "owner": team_owner, "via": "person", "mayEdit": False, "mayManage": False, "team": TEAM}]],
                 ["accessWords", [{"role": "member", "owner": {}, "team": {"id": "g-x", "path": "/audiocool-teams/x"}}]],
                 ["accessWords", [{"role": "admin", "owner": GRACE}]]])
    assert said == ["research's · in the team's library · you can edit it",
                    "research's · in the team's library · you can edit it, move it, share it and delete it",
                    "research's · opened as an admin: everybody on the team is shown that you did",
                    "research's · shared with you · you can view it",
                    "x's · in the team's library · you can edit it",
                    "Grace Example's · opened as an admin: its owner is shown that you did"]  # (somebody's own, as before)


def test_a_teams_meeting_opens_under_shared_at_its_teams_key():
    said = page([["sharedRoute", [[TEAM_KEY, SID]]], ["sharedRoute", [[PERSON_KEY, SID]]], ["sharedRoute", [["x" + "0" * 32, SID]]],
                 ["sharedRoute", [["t" + "0" * 31, SID]]], ["sharedRoute", [[TEAM_KEY.upper(), SID]]],
                 ["sessionHash", [SID, {"space": TEAM_KEY}]], ["teamHash", [{"id": "g/1 2"}]], ["teamName", [{"path": "/audiocool-teams/ops"}]], ["teamName", [None]]])
    assert said[:5] == [{"space": TEAM_KEY, "sid": SID}, {"space": PERSON_KEY, "sid": SID}, None, None, None]
    assert said[5:] == [f"#/shared/{TEAM_KEY}/{SID}", "#/library/team/g%2F1%202", "ops", "a team"]


def test_a_teams_list_says_what_the_person_may_do_with_its_sessions():
    said = page([["teamAbout", [TEAMS[0]]], ["teamAbout", [{**TEAMS[1], "mayManage": True}]], ["teamAbout", [TEAMS[1]]]])
    assert said[0].startswith("You are one of its owners: everybody on research can open these and change what is in them, and you can also move them")
    assert said[1].startswith("As an admin, you can move these, share them beyond the team and delete them")
    assert said[2] == "Everybody on design can open these and change what is in them; its owners can also move them, share them beyond the team and delete them."


def test_the_library_has_a_list_for_each_team_and_one_of_those_shared_by_you():
    app = (STATIC / "app.js").read_text()
    for line in ("if (signedIn && r.args[0] === 'by-you') return sharedByYouLibrary(el);", "if (signedIn && r.args[0] === 'team') return teamLibrary(el, r.args[1]);",
                 'href="#/library/by-you"', "${(teamLibraries ? teamLibraries.teams : []).map((t) => html`<a class=\"rec-tab team-tab",
                 # Select: signed in, for the person's own; in a team's list, for its owners and the admins alone.
                 "const picker = signedIn ? libraryPicker(el, {", "if (!picker && t.mayManage) {",
                 # Each through the server's routes for many at once, which answer for each.
                 "await run({ act: 'share', whom, role }, '/sharing', { add: shareOut({ ...x, role }) });",
                 "await run({ act: 'unshare', whom }, '/sharing', { remove });", "await run({ act: 'move', to: t.said }, '/move', { to: t.to });",
                 # A meeting's own page moves it, and opens it where it is then.
                 "const got = await api('/move', { method: 'POST', json: { meetings: [space ? { space, id: sid } : { id: sid }], to: t.to } });",
                 "location.hash = sessionHash(to.id || sid, to.space && !(me && me.key === to.space) ? { space: to.space } : null);",
                 # The admins' visits to a team's meeting are shown to everybody on the team (the server
                 # sends them its members), under its date and in its Share panel.
                 "const seesTrail = () => may().owner || (!!teamOf() && may().role === 'member');",
                 "trail = seesTrail() ? trailWords(data.adminOpens) : '';", "const opens = seesTrail() ? adminTrail(data.adminOpens) : [];"):
        assert line in app, line


def test_an_admin_opens_a_teams_meetings_from_settings():
    # An admin who isn't on a team has no other way to its meetings: Settings › People lists each
    # team's library (``teams`` of /ui/api/admin/accounts), its meetings by date and length, each
    # opening at the team's address, and says who is shown the opening.
    me = {"key": PERSON_KEY, "admin": True}
    said = page([["meetingHash", [{"id": SID}, TEAM_KEY, me]], ["meetingHash", [{"id": SID}, PERSON_KEY, me]]])
    assert said == [f"#/shared/{TEAM_KEY}/{SID}", f"#/session/{SID}"]
    app = (STATIC / "app.js").read_text()
    for line in ("teamLibs = (got && Array.isArray(got.teams) ? got.teams : []).filter((t) => t && typeof t.key === 'string' && SPACE_KEY.test(t.key));",
                 '<div class="account" data-team-library="${t.key}">', '<button class="btn sm" type="button" data-meetings="${t.key}"',
                 "Opening one is shown to ${key[0] === 't' ? 'everybody on the team' : 'its owner'}, with your name and when."):
        assert line in app, line


def test_the_functions_taken_out_here_are_each_the_only_one_of_their_name():
    for script, starts in (("app.js", APP), ("record.js", RECORD)):
        source = (STATIC / script).read_text()
        for name in {name_of(s) for s in starts if s.startswith("function ")}:
            assert len(re.findall(rf"\bfunction\s+{name}\s*\(", source)) == 1, f"{script}: {name}"
        for name in {name_of(s) for s in starts if s.startswith("const ")}:
            assert len(re.findall(rf"\bconst\s+{name}\s*=", source)) == 1, f"{script}: {name}"


def test_a_menu_opened_near_the_windows_edge_is_kept_inside_it():
    app = (STATIC / "app.js").read_text()
    # (A menu 360 px wide opened at 1000 px in a window 1280 px wide, as the Library's Move to…
    # is; one inside already; one past the left edge; one wider than the window.)
    program = (f"'use strict';\n{declaration(app, 'function intoView(')}\n"
               "process.stdout.write(JSON.stringify([intoView(1000, 1360, 1280), intoView(400, 760, 1280), intoView(-20, 300, 1280), intoView(100, 1500, 1280)]));")
    out = subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True)
    assert json.loads(out.stdout) == [-88, 0, 28, -92]
    # Each menu is moved so as it opens.
    assert "pop.hidden = !pop.hidden;\n      if (!pop.hidden) keepInside(pop);" in app

