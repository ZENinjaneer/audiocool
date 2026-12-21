"""What the pages make of teams and sharing, on a server people sign in to: what a person may do
with a session by their part in it, where a shared session's page asks for it and which
addresses are one, whose it is in words, the admin trail its owner is shown, the question "Who
can see it?" as a recording is set up and as it ends, how groups of one name are told apart, a
team's people, what Enter in a search for people adds, what the Record page sends for it, and
what an editor is offered of naming the voices and saying who said a line: what goes by the
owner's voice library is the owner's alone. And that without sign-in (the single-user app) none of it shows or is sent. The pages' own
functions are taken out of static/app.js and static/record.js and run in Node (as
test_loss_promise.py does). Skipped where Node isn't installed; tools/sharing_check.py sees the
same pages in Chrome."""

import json
import re
import subprocess
from datetime import datetime

import pytest

from test_loss_promise import NODE, STATIC, declaration

pytestmark = pytest.mark.skipif(NODE is None, reason="needs Node to run the pages' script")

APP = ["const plural", "const SPACE_KEY", "const SESSION_ID", "function sharedRoute(", "const groupName", "function groupCalled(", "const sentence",
       "const ROLE_WORDS", "function sessionRights(", "function sessionBase(", "function sessionHash(",
       "function meetingHash(", "function underBase(", "function sharedAnswer(", "const EVERYONE", "function groupWords(", "const groupInWords",
       "function shareName(", "function accessWords(", "function adminTrail(", "const trailLine", "function trailWords(", "function shareableGroups(",
       "function shareChoices(", "function choiceShares(", "function choiceOf(", "function withChoice(", "function peopleWords(", "function onlyMeWords(",
       "function enterPicks(", "function teamPeople(", "function groupsWords(", "const myGroups", "const loginsOf", "const NAME_SOURCES",
       "function mayTakeBack(", "function nameSourceWords("]
RECORD = ["function streamSharing(", "function whoWords(", "function whoHint("]
#: The page's date and time as the tests have them: the ISO time, its day and its hour and minute (UTC).
DATES = ("const fmtDateTime = (ms) => new Date(ms).toISOString();\nconst fmtDate = (ms) => new Date(ms).toISOString().slice(0, 10);\n"
         "const fmtClock = (ms) => new Date(ms).toISOString().slice(11, 16);\n")

RESEARCH = {"path": "/audiocool-teams/research", "name": "research", "team": True, "owner": True}
DESIGN = {"path": "/audiocool-teams/design", "name": "design", "team": True, "owner": False}
STAFF = {"path": "/staff", "name": "staff", "team": False, "owner": False}
# The deployment's users and admins groups, as the server marks them (signedIn.groups).
EVERYBODY = {"path": "/audiocool-users", "name": "audiocool-users", "team": False, "owner": False, "users": True, "admins": False}
ADMINS = {"path": "/audiocool-admins", "name": "audiocool-admins", "team": False, "owner": False, "users": False, "admins": True}
SIGNED_IN = {"signedIn": {"username": "ada", "name": "Ada Example", "groups": [EVERYBODY, ADMINS, STAFF, RESEARCH]}}
SID = "2026-12-18_10-00-00_a1b2"
SPACE = "k-0f8fad5b"


def name_of(start: str) -> str:
    return start.split()[1].split("(")[0]


def page(calls: list) -> list:
    """Each of ``calls`` ([name, [arguments]]) run in Node on the pages' functions."""
    app, record = (STATIC / "app.js").read_text(), (STATIC / "record.js").read_text()
    code = "\n".join([declaration(app, n) for n in APP] + [declaration(record, n) for n in RECORD])
    names = [name_of(n) for n in APP + RECORD]
    # (The date as the page writes it is the page's own; here it is the ISO time, to compare.)
    program = (f"'use strict';\n{DATES}{code}\n"
               f"const fns = {{{', '.join(names)}}};\nconst calls = {json.dumps(calls)};\n"
               "process.stdout.write(JSON.stringify(calls.map(([f, a]) => fns[f](...a) ?? null)));\n")
    out = subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


def rights(access, signed_in=True) -> dict:
    return page([["sessionRights", [access, {"username": "ada"} if signed_in else None]]])[0]


def test_without_sign_in_a_session_is_the_persons_own_and_is_shared_with_nobody():
    # The single-user app: its answers have no access, and it has no signedIn.
    own = rights(None, signed_in=False)
    assert own["owner"] and own["edit"] and own["match"] and own["remember"] and own["delete"] and own["folder"] and own["cancel"] and own["dropScreen"]
    assert not own["share"]
    said = page([["accessWords", [None]], ["trailWords", [None]], ["sessionBase", [SID, None]], ["sessionHash", [SID, None]],
                 ["myGroups", [{"signedIn": None}]], ["streamSharing", [{"signedIn": None}, "viewer /audiocool-teams/research"]],
                 ["streamSharing", [{}, "viewer /audiocool-teams/research"]]])
    assert said == ["", "", f"/sessions/{SID}", f"#/session/{SID}", [], None, None]


def test_what_each_part_in_a_session_lets_a_person_do():
    owner = rights({"role": "owner"})
    assert owner["edit"] and owner["match"] and owner["delete"] and owner["share"] and owner["remember"]
    editor = rights({"role": "editor", "via": "person"})
    assert editor["edit"] and not editor["delete"] and not editor["share"]
    assert not editor["remember"] and not editor["cancel"] and not editor["folder"] and not editor["dropScreen"]
    # An editor changes what is in it, but nothing that goes by its owner's voice library: no
    # transcribing again, telling voices apart, reading the screen, saying who said a line, nor
    # taking or turning down a name suggested (the server's routes for those are its owner's).
    assert not editor["match"]
    viewer = rights({"role": "viewer", "via": "/audiocool-teams/research"})
    assert not any(viewer[k] for k in ("edit", "match", "delete", "share", "remember", "cancel", "folder", "dropScreen"))
    admin = rights({"role": "admin"})
    assert admin["delete"] and admin["share"] and not admin["edit"] and not admin["match"] and not admin["remember"] and not admin["folder"]
    # The server's own word, where it gives one, over the role's: an admin a session is shared
    # with as a viewer still deletes it and changes its sharing; one the server lets edit, edits.
    assert rights({"role": "viewer", "mayEdit": False, "mayManage": True})["share"]
    assert rights({"role": "admin", "mayEdit": True, "mayManage": True})["edit"]
    assert not rights({"role": "admin", "mayEdit": True, "mayManage": True})["match"]  # (the owner's alone, whatever else)
    assert not rights({"role": "editor", "mayEdit": False, "mayManage": False})["edit"]
    # A part the page doesn't know lets nobody do anything.
    odd = rights({"role": 7})
    assert not any(odd[k] for k in ("owner", "edit", "match", "delete", "share", "remember"))


def test_a_shared_session_asks_its_shared_routes_for_everything():
    base = f"/shared/{SPACE}/{SID}"
    answer = {"photos": {"p1.jpg": f"/ui/api/sessions/{SID}/photo/p1.jpg"},
              "slides": {"r1": {"items": [{"url": f"/ui/api/sessions/{SID}/slides/r1/s1.png", "thumb": f"/ui/api/sessions/{SID}/slides/r1/s1t.png"}]}},
              "who": {"voices": {"0": {"picture": {"url": f"/ui/api/sessions/{SID}/screen/r1/frame?t=100"}}, "1": {"picture": {"url": "/ui/api/people/p9/picture"}}}}}
    said = page([["sessionBase", [SID, SPACE]], ["sessionHash", [SID, {"space": SPACE}]],
                 ["underBase", [f"/ui/api/sessions/{SID}/audio/r1", SID, base]], ["underBase", ["/ui/api/sessions/other/audio/r1", SID, base]],
                 ["underBase", [f"/ui/api/sessions/{SID}/audio/r1", SID, f"/sessions/{SID}"]], ["underBase", [f"/ui/api/shared/{SPACE}/{SID}/photo/a", SID, base]],
                 ["sharedAnswer", [answer, SID, base]]])
    assert said[:2] == [base, f"#/shared/{SPACE}/{SID}"]
    assert said[2] == f"/ui/api{base}/audio/r1"
    assert said[3] == "/ui/api/sessions/other/audio/r1"  # another session's: left as it is
    assert said[4] == f"/ui/api/sessions/{SID}/audio/r1"  # the person's own session: left as it is
    assert said[5] == f"/ui/api/shared/{SPACE}/{SID}/photo/a"  # given under the shared routes already
    fixed = said[6]
    assert fixed["photos"]["p1.jpg"] == f"/ui/api{base}/photo/p1.jpg"
    assert fixed["slides"]["r1"]["items"][0] == {"url": f"/ui/api{base}/slides/r1/s1.png", "thumb": f"/ui/api{base}/slides/r1/s1t.png"}
    assert fixed["who"]["voices"]["0"]["picture"]["url"] == f"/ui/api{base}/screen/r1/frame?t=100"
    assert fixed["who"]["voices"]["1"]["picture"]["url"] == "/ui/api/people/p9/picture"
    # Ids that need escaping are escaped, in the address and in the page's own route.
    assert page([["sessionBase", ["a b", "k/1"]], ["sessionHash", ["a b", {"space": "k/1"}]]]) == ["/shared/k%2F1/a%20b", "#/shared/k%2F1/a%20b"]


def test_an_admin_opens_a_persons_meeting_through_the_shared_routes_and_their_own_as_their_own():
    # From Settings' list of a person's meetings (the space SPACE, or the admin's own).
    me = {"username": "boss", "admin": True, "key": "k-boss"}
    said = page([["meetingHash", [{"space": SPACE, "id": SID}, SPACE, me]], ["meetingHash", [{"id": SID}, SPACE, me]],
                 ["meetingHash", [{"space": "k-boss", "id": SID}, "k-boss", me]], ["meetingHash", [{"id": SID}, "k-boss", me]]])
    assert said == [f"#/shared/{SPACE}/{SID}"] * 2 + [f"#/session/{SID}"] * 2


def test_whose_a_session_is_and_what_the_person_may_do_in_words():
    grace = {"username": "grace", "name": "Grace Example"}
    said = page([["accessWords", [{"role": "viewer", "owner": grace, "via": "person"}]],
                 ["accessWords", [{"role": "editor", "owner": grace, "via": "/audiocool-teams/research"}]],
                 ["accessWords", [{"role": "admin", "owner": {"username": "grace"}}]],
                 ["accessWords", [{"role": "owner", "owner": grace}]],
                 ["accessWords", [{"role": "viewer"}]],
                 ["accessWords", [{"role": "viewer", "owner": grace, "via": "/audiocool-users"}, [EVERYBODY, RESEARCH]]],
                 ["accessWords", [{"role": "viewer", "owner": grace, "via": "/audiocool-users"}]]])
    assert said == ["Grace Example's · shared with you · you can view it",
                    "Grace Example's · shared with research · you can edit it",
                    "grace's · opened as an admin: its owner is shown that you did",
                    "",
                    "Somebody else's · shared with you · you can view it",
                    # Shared with the users group: everybody with a login, where the person's groups say which it is.
                    "Grace Example's · shared with everyone with a login here · you can view it",
                    "Grace Example's · shared with audiocool-users · you can view it"]


def test_the_owner_is_shown_who_opened_it_as_an_admin_and_when():
    opens = [{"subject": "s1", "username": "boss", "name": "Boss Example", "at": "2026-12-18T09:00:00Z"},
             {"subject": "s2", "username": "root", "at": "2026-12-18T11:30:00Z"},
             {"subject": "s1", "username": "boss", "name": "Boss Example", "at": "not a time"},
             "not an opening"]
    trail, words, none = page([["adminTrail", [opens]], ["trailWords", [opens]], ["trailWords", [[]]]])
    assert [x["who"] for x in trail] == ["root", "Boss Example"]  # the latest first; what isn't one, left out
    assert words == "Opened by an admin: root, 2026-12-18T11:30:00.000Z (and 1 time before)"
    assert none == ""
    assert page([["trailWords", [opens[:1]]]]) == ["Opened by an admin: Boss Example, 2026-12-18T09:00:00.000Z"]


def ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)


def test_the_trail_has_a_line_for_each_admin_and_day():
    # However often one admin opened it in a day, that is one line of the trail, which says how
    # many times; another admin of the same name, or another day, is a line of its own.
    boss = {"subject": "s1", "username": "boss", "name": "Boss Example"}
    opens = [{**boss, "at": "2026-12-18T09:00:00Z"}, {**boss, "at": "2026-12-18T09:40:00Z"}, {"subject": "s2", "username": "root", "at": "2026-12-18T10:00:00Z"},
             {**boss, "at": "2026-12-18T15:12:00Z"}, {**boss, "at": "2026-12-17T15:00:00Z"},
             {"subject": "s3", "username": "boss2", "name": "Boss Example", "at": "2026-12-18T11:00:00Z"}]
    trail, words = page([["adminTrail", [opens]], ["trailWords", [opens]]])
    assert [(x["who"], x["times"], x["at"]) for x in trail] == [
        ("Boss Example", 3, ms("2026-12-18T15:12:00Z")), ("Boss Example", 1, ms("2026-12-18T11:00:00Z")),
        ("root", 1, ms("2026-12-18T10:00:00Z")), ("Boss Example", 1, ms("2026-12-17T15:00:00Z"))]
    assert page([["trailLine", [x]] for x in trail]) == ["Boss Example, 3 times on 2026-12-18, the last at 15:12", "Boss Example, 2026-12-18T11:00:00.000Z",
                                                         "root, 2026-12-18T10:00:00.000Z", "Boss Example, 2026-12-17T15:00:00.000Z"]
    assert words == "Opened by an admin: Boss Example, 3 times on 2026-12-18, the last at 15:12 (and 3 times before)"
    # The panel says what it lists: the visits (the server writes down one for each), a line for each admin and day.
    app = (STATIC / "app.js").read_text()
    assert "html`<li>${trailLine(x)}</li>`" in app and "Their visits to ${teamOf() ? 'the team\\'s' : 'yours'} are listed here, one line for each admin and day with how many times.</p>" in app


def test_who_can_see_it_as_a_recording_is_set_up_and_as_it_ends():
    groups = [STAFF, RESEARCH]
    choices = page([["shareChoices", [groups]]])[0]
    # Only me first, then each group as viewers and as editors, the teams first.
    assert [c[0] for c in choices] == ["", "viewer /audiocool-teams/research", "editor /audiocool-teams/research", "viewer /staff", "editor /staff"]
    assert [c[1] for c in choices] == ["Only me", "research can view it", "research can edit it", "staff can view it", "staff can edit it"]
    assert choices[2][2] == {"kind": "group", "path": "/audiocool-teams/research", "name": "research", "role": "editor"}
    # The users group last, as everybody with a login; the admins group not at all.
    every = page([["shareChoices", [[EVERYBODY, ADMINS, STAFF, DESIGN, RESEARCH]]]])[0]
    assert [c[0] for c in every] == ["", "viewer /audiocool-teams/design", "editor /audiocool-teams/design", "viewer /audiocool-teams/research",
                                     "editor /audiocool-teams/research", "viewer /staff", "editor /staff", "viewer /audiocool-users", "editor /audiocool-users"]
    assert every[-2][1:] == ["Everyone with a login here can view it", {"kind": "group", "path": "/audiocool-users", "name": "audiocool-users", "role": "viewer"}]
    assert page([["shareChoices", [[ADMINS]]], ["shareableGroups", [[EVERYBODY, ADMINS, RESEARCH]]]]) == [[["", "Only me", None]], [RESEARCH, EVERYBODY]]
    person = {"kind": "person", "subject": "s-grace", "username": "grace", "name": "Grace Example", "role": "viewer"}
    viewers = {"kind": "group", "path": "/audiocool-teams/research", "name": "research", "role": "viewer"}
    said = page([
        ["choiceShares", ["", groups]], ["choiceShares", ["viewer /audiocool-teams/research", groups]], ["choiceShares", ["viewer /elsewhere", groups]],
        ["choiceOf", [[], groups]], ["choiceOf", [[person], groups]], ["choiceOf", [[person, viewers], groups]],
        ["choiceOf", [[viewers, {**viewers, "path": "/staff"}], groups]], ["choiceOf", [[{**viewers, "path": "/elsewhere"}], groups]],
        ["withChoice", [[person, viewers], "editor /staff", groups]], ["withChoice", [[person, viewers], "", groups]],
    ])
    assert said[0] == [] and said[1] == [viewers] and said[2] == []
    # What a session's shares stand for: only me, one group's choice, or none of the choices.
    assert said[3:8] == ["", "", "viewer /audiocool-teams/research", None, None]
    # The answer given as it ends: the groups' shares give way to it; those with people stay.
    assert said[8] == [person, {"kind": "group", "path": "/staff", "name": "staff", "role": "editor"}]
    assert said[9] == [person]


ENDED = ["const ESC", "const esc", "class Raw", "const raw", "const out", "const html", "const plural", "const groupName", "function groupCalled(",
         "const ROLE_WORDS", "const EVERYONE", "function groupWords(", "function shareName(", "function shareableGroups(", "function shareChoices(",
         "function choiceShares(", "function choiceOf(", "function withChoice(", "function peopleWords(", "function onlyMeWords(", "const myGroups",
         "const shareOut", "async function renderEnded("]


def ended_question(shares: list, choice: str, pick: str | None = None) -> dict:
    """The page's own question as a recording ends (renderEnded), on a meeting shared with
    ``shares`` and set up with ``choice``: what it offers and says, and what it sends and says
    once its button is pressed (``pick`` chosen first, where given)."""
    app = (STATIC / "app.js").read_text()
    code = "\n".join(declaration(app, n) for n in ENDED)
    program = f"""'use strict';
const icon = () => raw('');
const toasts = [], sent = [];
const toast = (m) => toasts.push(m);
const element = () => ({{ innerHTML: '', isConnected: true, value: '', disabled: false, on: {{}}, addEventListener(k, f) {{ this.on[k] = f; }}, focus() {{}} }});
const box = element(), sel = element(), keep = element(), shut = element();
const $ = (s) => ({{ '#ended': box, '#ended-who': sel, '#ended-keep': keep, '#ended-x': shut }})[s] || null;
const el = null, base = '/sessions/S';
const INFO = {{ signedIn: {{ username: 'ada', groups: {json.dumps([RESEARCH])} }} }};
let ended = {{ sessionId: 'S', choice: {json.dumps(choice)}, pick: {json.dumps(choice)} }};
let sharing = {{ shares: {json.dumps(shares)} }};
const loadSharing = async () => sharing;
const api = async (path, opts) => {{ sent.push(opts.json.shares); return {{ shares: opts.json.shares }}; }};
const shareButton = () => {{}};
{code}
const options = () => [...box.innerHTML.matchAll(/<option value="([^"]*)"[^>]*>([^<]*)<\\/option>/g)].map((m) => [m[1], m[2]]);
(async () => {{
  await renderEnded();
  const offered = options(), text = box.innerHTML;
  if ({json.dumps(pick)} !== null) {{ sel.value = {json.dumps(pick)}; sel.on.change(); }}
  await keep.on.click({{ currentTarget: keep }});
  process.stdout.write(JSON.stringify({{ offered, text, toasts, sent }}));
}})();
"""
    out = subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


GRACE_SHARE = {"kind": "person", "subject": "s-grace", "username": "grace", "name": "Grace Example", "role": "viewer"}
TEAM_SHARE = {"kind": "group", "path": "/audiocool-teams/research", "name": "research", "role": "viewer"}


def test_only_me_as_a_recording_ends_names_whom_it_stays_shared_with():
    # Shared with Grace from the Share panel before the question is answered: "only me" isn't
    # only her, and the page says who else, kept as it was set up.
    kept = ended_question([GRACE_SHARE], "")
    assert kept["offered"][0] == ["", "Only me and Grace Example"]
    assert "It is shared with Grace Example by name as well" in kept["text"]
    assert kept["toasts"] == ["Kept: you and Grace Example can see it"] and kept["sent"] == []
    # Set up for her team, shared with Grace too, and only me chosen: the team goes, Grace stays.
    saved = ended_question([TEAM_SHARE, GRACE_SHARE], f"viewer {TEAM_SHARE['path']}", "")
    assert saved["sent"] == [[GRACE_SHARE]] and saved["toasts"] == ["Saved: you and Grace Example can see it"]
    # Nobody by name: only me is only her.
    alone = ended_question([TEAM_SHARE], f"viewer {TEAM_SHARE['path']}", "")
    assert alone["offered"][0] == ["", "Only me"] and "by name" not in alone["text"]
    assert alone["sent"] == [[]] and alone["toasts"] == ["Saved: only you can see it"]
    assert ended_question([TEAM_SHARE, GRACE_SHARE], f"viewer {TEAM_SHARE['path']}")["toasts"] == ["Kept: research can view it"]
    alan = {**GRACE_SHARE, "subject": "s-alan", "username": "alan", "name": "Alan Example"}
    said = page([["peopleWords", [[]]], ["peopleWords", [[GRACE_SHARE, TEAM_SHARE]]], ["peopleWords", [[GRACE_SHARE, alan]]],
                 ["peopleWords", [[GRACE_SHARE, alan, {**alan, "name": "", "username": "zed"}]]], ["onlyMeWords", [[TEAM_SHARE]]]])
    assert said == ["", "Grace Example", "Grace Example and Alan Example", "Grace Example and 2 others",
                    {"choice": "Only me", "said": "only you can see it"}]


def test_what_the_record_page_sends_for_who_can_see_it():
    said = page([["streamSharing", [SIGNED_IN, ""]], ["streamSharing", [SIGNED_IN, "viewer /audiocool-teams/research"]],
                 ["streamSharing", [SIGNED_IN, "editor /not/one/of/hers"]], ["streamSharing", [None, "viewer /audiocool-teams/research"]],
                 ["whoWords", [SIGNED_IN, ""]], ["whoWords", [SIGNED_IN, "editor /audiocool-teams/research"]],
                 ["whoHint", [SIGNED_IN, ""]], ["whoHint", [SIGNED_IN, "viewer /audiocool-teams/research"]], ["whoHint", [SIGNED_IN, "editor /staff"]],
                 ["whoWords", [SIGNED_IN, "viewer /audiocool-users"]], ["whoHint", [SIGNED_IN, "viewer /audiocool-users"]],
                 ["streamSharing", [SIGNED_IN, "viewer /audiocool-admins"]]])
    # Only where somebody is signed in and has chosen one of their groups; else nothing goes.
    assert said[0] is None and said[2] is None and said[3] is None
    assert said[1] == {"shares": [{"kind": "group", "path": "/audiocool-teams/research", "name": "research", "role": "viewer"}]}
    assert said[4:6] == ["only you can see it", "research can edit it"]
    assert said[6].startswith("Only you.") and "asked again when it ends" in said[6]
    # (Shared from when the recording ends; an editor changes its title, its lines' words and its
    # voices' names, and who said a line stays the owner's to say.)
    assert said[7] == "Everybody in research can open it, play it and export it once the recording ends. Only you change or delete it."
    assert said[8] == ("Everybody in staff can open it once the recording ends, and change its title, the words of its lines and the names of its voices."
                       " Only you say who said a line, or delete it.")
    assert "who said them" not in said[8]
    assert said[9] == "Everyone with a login here can view it"
    assert said[10].startswith("Everybody with a login here (the group /audiocool-users) can open it, play it and export it once the recording ends.")
    assert said[11] is None  # (the admins group isn't one of the choices: nothing goes)


def test_a_teams_people_each_once_its_owners_first():
    team = {"members": [{"id": "u3", "username": "zed", "name": "Zed Example", "owner": False}, {"id": "u1", "username": "ada", "name": "Ada Example", "owner": True},
                        {"id": "u2", "username": "grace", "name": "Grace Example"}, {"username": "nobody"}],
            "owners": [{"id": "u1", "username": "ada", "name": "Ada Example"}, {"id": "u4", "username": "boss", "name": ""}]}
    people, alone, none = page([["teamPeople", [team]], ["teamPeople", [{"members": [{"id": "u2", "username": "grace", "owner": True}]}]], ["teamPeople", [None]]])
    assert [(p["id"], p["owner"]) for p in people] == [("u1", True), ("u4", True), ("u2", False), ("u3", False)]
    assert people[1] == {"id": "u4", "username": "boss", "name": "", "owner": True}
    assert alone == [{"id": "u2", "username": "grace", "name": "", "owner": True}]  # (owners marked among the members alone)
    assert none == []


def test_the_groups_a_person_is_in_and_the_logins_found_in_words():
    said = page([["groupsWords", [[]]], ["groupsWords", [[RESEARCH]]], ["groupsWords", [[RESEARCH, DESIGN]]],
                 ["groupsWords", [[RESEARCH, DESIGN, {**DESIGN, "path": "/audiocool-teams/ops", "name": "ops"}]]], ["groupsWords", [[RESEARCH, DESIGN, STAFF]]],
                 ["groupsWords", [[{"path": "/audiocool-teams/x"}]]],
                 ["loginsOf", [{"people": [{"id": "u1", "username": "ada"}, {"username": "no id"}]}]], ["loginsOf", [[{"id": "u2"}]]], ["loginsOf", [None]],
                 ["shareName", [{"kind": "group", "path": "/audiocool-teams/research"}]], ["shareName", [{"kind": "person", "username": "grace"}]],
                 ["shareName", [{"kind": "group", "path": "/audiocool-users", "name": "audiocool-users"}, [EVERYBODY]]],
                 ["shareName", [{"kind": "group", "path": "/audiocool-users", "name": "audiocool-users"}, [RESEARCH]]],
                 ["sentence", ["you are the team's last owner: make somebody else an owner first"]], ["sentence", ["Done."]], ["sentence", [""]]])
    assert said[:6] == ["in no team yet", "in research", "in research and design", "in 3 teams", "in 3 groups", "in x"]
    assert said[6:9] == [[{"id": "u1", "username": "ada"}], [{"id": "u2"}], []]
    assert said[9:13] == ["research", "grace", "Everyone with a login here", "audiocool-users"]
    # The server's refusals as the Teams page shows them under a team: as a sentence.
    assert said[13:] == ["You are the team's last owner: make somebody else an owner first.", "Done.", ""]


def test_without_sign_in_the_pages_show_nothing_of_teams_or_sharing():
    # The Teams link is hidden until the server says somebody is signed in, the Record page's
    # question is drawn only then, and #/teams and #/shared/... are no pages without it, as they
    # were none before (tools/sharing_check.py sees all of it in Chrome).
    index = (STATIC / "index.html").read_text()
    link = index[index.index('id="teams-nav"') - 60:index.index("</a>", index.index('id="teams-nav"'))]
    assert 'href="#/teams"' in link and " hidden>" in link
    app = (STATIC / "app.js").read_text()
    assert "$('#teams-nav').hidden = !INFO.signedIn;" in app
    assert "${INFO.signedIn ? html`<label class=\"field rec-who\">Who can see it" in (STATIC / "record.js").read_text()
    for route in ("routes.teams = async", "routes.shared = async"):
        start = app[app.index(route):app.index(route) + 400]
        assert "signedIn" in start and "return routes.notfound(el);" in start, route


def test_enter_adds_only_the_one_person_found_for_what_the_box_says_now():
    grace = {"kind": "person", "id": "s-grace", "username": "grace", "name": "Grace Example"}
    grant = {"kind": "person", "id": "s-grant", "username": "grant", "name": "Grant Example"}
    team = {"kind": "group", "path": "/audiocool-teams/research", "name": "research"}
    login = {"id": "s-alan", "username": "alan", "name": "Alan Example"}  # (the Teams page's lists are of logins)
    said = page([["enterPicks", [[grace, grant], "gra", "grant"]], ["enterPicks", [[grace], "gra", "grant"]],  # found for what was typed before
                 ["enterPicks", [[grant], "grant", "grant"]], ["enterPicks", [[grant], "grant", "  grant "]],  # for what the box says now
                 ["enterPicks", [[grace, grant], "gra", "gra"]],  # more than one person
                 ["enterPicks", [[team], "co", "co"]], ["enterPicks", [[team, grant], "an", "an"]],  # a group never; the one person beside it
                 ["enterPicks", [[login], "alan", "alan"]],
                 ["enterPicks", [[], "", ""]], ["enterPicks", [[grant], None, "grant"]], ["enterPicks", [None, "x", "x"]], ["enterPicks", [[grant], "grant", None]]])
    assert said == [None, None, grant, grant, None, None, grant, login, None, None, None, None]


def test_an_address_under_shared_is_one_meetings_or_no_page():
    # Its two parts as parseHash decodes them: a space's key and a session's id, and nothing that
    # would take its requests out of the shared routes ("..", ".", a slash inside a part).
    key = "u" + "0f8fad5b" * 4
    app = (STATIC / "app.js").read_text()
    code = "\n".join(declaration(app, n) for n in ("function parseHash(", "const SPACE_KEY", "const SESSION_ID", "function sharedRoute("))
    hashes = [f"#/shared/{key}/{SID}", "#/shared/../settings", "#/shared/%2E%2E/teams", f"#/shared/%2E%2E/sessions%2F{SID}", f"#/shared/{key}/..",
              f"#/shared/{key}/%2E", "#/shared/./x", f"#/shared/{key}/{SID}/more", f"#/shared/{key}", f"#/shared/{key}/a%20b", f"#/shared/{key}/a%2Fb",
              f"#/shared/{key.upper()}/{SID}", f"#/shared/somebody/{SID}"]
    program = (f"'use strict';\nconst location = {{ hash: '' }};\n{code}\n"
               f"process.stdout.write(JSON.stringify({json.dumps(hashes)}.map((h) => {{ location.hash = h; return sharedRoute(parseHash().args); }})));\n")
    said = json.loads(subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True).stdout)
    assert said[0] == {"space": key, "sid": SID}
    assert said[1:] == [None] * (len(hashes) - 1)
    assert page([["sharedRoute", [None]], ["sharedRoute", [[key, 7]]]]) == [None, None]
    # The shared session's page is drawn for one, and is Page not found for anything else.
    start = app[app.index("routes.shared = async"):app.index("routes.shared = async") + 600]
    assert "const at = sharedRoute(r.args);" in start and "|| !at) return routes.notfound(el);" in start and "sessionPage(el, r, at.sid, at.space)" in start


OPS_TEAM = {"path": "/audiocool-teams/ops", "name": "ops", "team": True, "owner": False}
OPS_DEPT = {"path": "/departments/ops", "name": "ops", "team": False, "owner": False}


def test_two_groups_of_one_name_are_told_apart_by_where_they_are():
    groups = [EVERYBODY, ADMINS, OPS_TEAM, OPS_DEPT, RESEARCH]
    choices = page([["shareChoices", [groups]]])[0]
    assert [c[1] for c in choices] == ["Only me", "ops (/audiocool-teams) can view it", "ops (/audiocool-teams) can edit it", "research can view it",
                                       "research can edit it", "ops (/departments) can view it", "ops (/departments) can edit it",
                                       "Everyone with a login here can view it", "Everyone with a login here can edit it"]
    assert choices[1][2] == {"kind": "group", "path": "/audiocool-teams/ops", "name": "ops", "role": "viewer"}  # (sent with its own name)
    grace = {"username": "grace", "name": "Grace Example"}
    about = {"signedIn": {"username": "ada", "groups": groups}}
    said = page([["shareName", [{"kind": "group", "path": "/departments/ops", "name": "ops"}, groups]], ["groupInWords", ["/audiocool-teams/ops", groups]],
                 ["accessWords", [{"role": "viewer", "owner": grace, "via": "/departments/ops"}, groups]], ["groupsWords", [[OPS_TEAM, OPS_DEPT]]],
                 ["groupCalled", ["/ops", [OPS_DEPT], "ops"]], ["groupCalled", ["/audiocool-teams/research", groups, "research"]],
                 ["groupCalled", ["/x/audiocool-users", [EVERYBODY], "audiocool-users"]], ["groupCalled", ["/departments/Ops", [OPS_TEAM], "Ops"]],
                 ["whoHint", [about, "viewer /departments/ops"]], ["whoWords", [about, "editor /audiocool-teams/ops"]]])
    assert said[:4] == ["ops (/departments)", "ops (/audiocool-teams)", "Grace Example's · shared with ops (/departments) · you can view it",
                        "in ops (/audiocool-teams) and ops (/departments)"]
    # (A group at the top is under "/"; the users group is named otherwise, and is no other's twin.)
    assert said[4:8] == ["ops (/)", "research", "audiocool-users", "Ops (/departments)"]
    assert said[8].startswith("Everybody in ops (/departments) can open it, play it and export it once the recording ends.")
    assert said[9] == "ops (/audiocool-teams) can edit it"
    # The Teams page's "Your other groups" are told apart the same way.
    assert "notTeams.map((g) => groupCalled(g.path, groups, g.name))" in (STATIC / "app.js").read_text()


def test_every_recording_starts_at_only_me():
    # What was chosen for the recording that ended goes with it (its page asks again); the next
    # one starts at only me, whether the last was stopped or failed.
    record = (STATIC / "record.js").read_text()
    code = "\n".join(declaration(record, n) for n in ("async function stop(", "function fail(", "function recordedHash("))
    program = f"""'use strict';
const sessionHash = (sid, shared) => (shared ? `#/shared/${{shared.space}}/${{sid}}` : `#/session/${{sid}}`);
const rec = {{ state: 'recording', stream: {{ sessionId: 'S1' }}, sharing: 'viewer /audiocool-teams/research', sharedAs: 'viewer /audiocool-teams/research', screen: null }};
const asked = [];
const later = async () => {{}}, nothing = () => {{}};
const changed = nothing, takeShot = later, positionMs = () => 0, flush = later, pauseDelivery = nothing, closeAll = later, drained = later, shotsSent = later;
const LAST_FRAMES_MS = 0, dropShots = nothing, addNote = later, reportDelivery = async () => true, sleep = later, setNet = nothing, toast = nothing;
const call = async () => ({{ sessionId: 'S1', jobs: [] }}), info = () => ({{ signedIn: {{ username: 'ada' }} }}), recorded = (...a) => asked.push(a);
const location = {{ hash: '' }};
{code}
(async () => {{
  await stop();
  const stopped = {{ sharing: rec.sharing, sharedAs: rec.sharedAs, asked, hash: location.hash }};
  Object.assign(rec, {{ state: 'recording', stream: {{ sessionId: 'S2' }}, sharing: 'editor /staff', sharedAs: 'editor /staff' }});
  fail({{ title: 'Recording stopped', text: 'The server closed it.' }});
  process.stdout.write(JSON.stringify({{ stopped, failed: {{ sharing: rec.sharing, sharedAs: rec.sharedAs }} }}));
}})();
"""
    said = json.loads(subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True).stdout)
    assert said["stopped"] == {"sharing": "", "sharedAs": "", "asked": [["S1", "viewer /audiocool-teams/research"]], "hash": "#/session/S1"}
    assert said["failed"] == {"sharing": "", "sharedAs": ""}
    # And the field says so as soon as nothing is being recorded (the Record page's renderState).
    assert "if (whoBox && !on && !busy && whoBox.value !== rec.sharing) { whoBox.value = rec.sharing; whoSaid(); }" in record


EDITOR = {"role": "editor", "via": "/audiocool-teams/research", "mayEdit": True, "mayManage": False}
VIEWER = {"role": "viewer", "via": "/audiocool-teams/research", "mayEdit": False, "mayManage": False}
ADMIN = {"role": "admin", "mayEdit": False, "mayManage": True}
#: Voices as a session's answer has them (who.voices): named by a person (``source`` "you"), by
#: its owner or, ``via`` "share", by somebody it is shared with; and named by a machine.
OWNERS_NAME = {"name": "Ann Example", "source": "you", "via": None, "suggestions": [{"name": "Bea Example", "source": "voiceprint"}]}
SHARES_NAME = {"name": "Cy Example", "source": "you", "via": "share", "suggestions": []}
MACHINES_NAME = {"name": "Dee Example", "source": "voiceprint", "via": None, "suggestions": []}


def test_an_editor_takes_back_only_a_name_given_through_a_share():
    # (The server keeps the owner's name under one given through a share, and gives it back when
    # that one is taken back; anybody it is shared with who deletes the owner's own is refused.)
    signed_in = {"username": "ada"}
    calls = [["mayTakeBack", [w, page([["sessionRights", [a, signed_in]]])[0]]]
             for a in (None, EDITOR, VIEWER, ADMIN) for w in (OWNERS_NAME, SHARES_NAME, MACHINES_NAME)]
    said = page(calls + [["mayTakeBack", [None, {"owner": True, "edit": True}]], ["mayTakeBack", [SHARES_NAME, None]]])
    assert said[0:3] == [True, True, False]  # its owner: any name a person gave, theirs or a share's
    assert said[3:6] == [False, True, False]  # an editor: the one a share gave alone
    assert said[6:12] == [False] * 6  # a viewer and an admin: none
    assert said[12:] == [False, False]
    # Who named it, in words, for each who looks.
    owner, editor = ({"owner": True, "edit": True}, {"owner": False, "edit": True})
    words = page([["nameSourceWords", [OWNERS_NAME, owner]], ["nameSourceWords", [OWNERS_NAME, editor]], ["nameSourceWords", [SHARES_NAME, owner]],
                  ["nameSourceWords", [SHARES_NAME, editor]], ["nameSourceWords", [MACHINES_NAME, editor]], ["nameSourceWords", [{"source": "?"}, owner]],
                  ["nameSourceWords", [None, owner]]])
    assert words == ["named by you", "named by its owner", "named by somebody it is shared with", "named by somebody it is shared with",
                     "recognized by voice", "", ""]


NAME_FORM = ["const ESC", "const esc", "class Raw", "const raw", "const out", "const html", "function sessionRights(", "function mayTakeBack(",
             "const BAND_ON", "const remembersOnYes", "function nameForm("]


def name_form(access, voice: dict, in_transcript: bool = True) -> dict:
    """The page's own field for a voice's name (nameForm), for somebody whose part in the session
    is ``access`` (None: its owner): what it offers, as the page draws it."""
    app = (STATIC / "app.js").read_text()
    code = "\n".join(declaration(app, n) for n in NAME_FORM)
    program = f"""'use strict';
const icon = () => raw('');
const INFO = {{ signedIn: {{ username: 'ada' }} }}, access = {json.dumps(access)}, voice = {json.dumps(voice)};
const data = {{ who: {{ voiceLibrary: true }} }};
const may = () => sessionRights(access, INFO.signedIn);
const whoOf = () => voice, plainName = () => voice.name, sampleButton = () => '';
const rememberPlan = () => ({{ can: true, hint: 'It will be recognized in other recordings.' }});
{code}
process.stdout.write(JSON.stringify(out(nameForm(0, {json.dumps(in_transcript)}))));
"""
    form = json.loads(subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True).stdout)
    clear = re.search(r'<button[^>]*data-clear="0"[^>]*>([^<]*)</button>', form)
    return {"clear": clear.group(1) if clear else None, "suggested": "data-accept=" in form or "data-reject=" in form,
            "remember": 'name="remember"' in form, "meetings": "share-name-hint" in form}


def test_an_editor_names_a_voice_for_the_meeting_and_takes_back_only_a_shares_name():
    # Its owner: "Clear" for their own name, the names suggested, and "Remember this voice".
    assert name_form(None, OWNERS_NAME) == {"clear": "Clear", "suggested": True, "remember": True, "meetings": False}
    assert name_form(None, SHARES_NAME)["clear"] == "Take back this name"
    assert name_form(None, MACHINES_NAME)["clear"] is None
    # An editor: no suggestions (they go by the owner's voice library), nothing to remember, the
    # owner's name not theirs to delete, and a name given through a share theirs to take back.
    assert name_form(EDITOR, OWNERS_NAME) == {"clear": None, "suggested": False, "remember": False, "meetings": True}
    assert name_form(EDITOR, SHARES_NAME) == {"clear": "Take back this name", "suggested": False, "remember": False, "meetings": True}
    assert name_form(EDITOR, MACHINES_NAME)["clear"] is None
    # (Nor in the Speakers tab, where suggestions aren't offered to anybody.)
    assert name_form(EDITOR, OWNERS_NAME, in_transcript=False)["suggested"] is False


LINE_MENU = ["const ESC", "const esc", "class Raw", "const raw", "const out", "const html", "const plural", "function sessionRights(", "function lineMenu("]


def line_menu(access) -> list:
    """What the page's own menu of a transcript line (lineMenu) offers somebody whose part in the
    session is ``access`` (None: its owner), on a line whose speaker was corrected, with more
    of its turn corrected after it."""
    app = (STATIC / "app.js").read_text()
    code = "\n".join(declaration(app, n) for n in LINE_MENU)
    program = f"""'use strict';
const icon = () => raw('');
const INFO = {{ signedIn: {{ username: 'ada' }} }}, access = {json.dumps(access)};
const may = () => sessionRights(access, INFO.signedIn);
const data = {{ speakers: {{ r1: [0, 1, 1, 1] }}, corrected: {{ r1: {{ '1': 0, '2': 0 }} }} }};
const recInfo = () => ({{ id: 'r1', cannotCorrectSpeakers: '' }}), segs = () => [{{ s: 0 }}, {{ s: 1000 }}, {{ s: 2000 }}, {{ s: 3000 }}];
const restOfTurn = () => [2, 3], isFixed = (i) => i === 2, fmtTime = (ms) => `${{ms / 1000}} s`, plainName = (v) => `Speaker ${{v + 1}}`;
{code}
process.stdout.write(JSON.stringify(out(lineMenu({{ dataset: {{ i: '1' }} }}))));
"""
    menu = json.loads(subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True).stdout)
    return re.findall(r'data-line-act="([^"]+)"', menu)


def test_who_said_a_line_is_its_owners_to_say_and_its_words_an_editors_to_correct():
    assert line_menu(None) == ["edit", "who", "back", "back-rest"]
    assert line_menu(EDITOR) == ["edit"]


def test_what_goes_by_the_owners_voice_library_is_offered_to_the_owner_alone():
    # Transcribing (again), telling the voices apart and reading the screen again: each where
    # ``rerun`` is (its owner, and in a team's library everybody on the team:
    # test_library_pages.py); the names to confirm and the question "who is this?" in the
    # transcript where ``match`` is (its owner alone); and what a click would send refused before
    # it is sent (tools/sharing_check.py sees an editor's page, and a team member's, in Chrome).
    app = (STATIC / "app.js").read_text()
    for gate in ("can.rerun && recs.length && transcribed ? html`${transcribeForm(true)}",
                 "info.hasAudio && may().rerun ? (untouched ? transcribeForm(false)",
                 "${rerun ? tellVoices(engine) : ''}", "speakerEngine().can && can.rerun ? html`<div class=\"row wrap\">${tellVoices(speakerEngine())}",
                 "${can.rerun ? html`<button class=\"btn sm\" type=\"button\" id=\"read-screen\"",
                 "if (tb && may().rerun) tb.addEventListener('click'", "(reruns && !may().rerun)",
                 "const reruns = 'tellVoices' in b.dataset || b.id === 'read-screen' || 'openTranscribe' in b.dataset;",
                 "const asks = (match ? toConfirm() : [])", "const asks = may().match ? toConfirm().length : 0;",
                 "${inTranscript && may().match ? w.suggestions.map(", "${also && match ? ", "${machine && match ? ",
                 "if (saysWho && !may().match) return true;", "(matches && !may().match)",
                 "const matches = b.dataset.accept != null || b.dataset.reject != null;",
                 "(b.dataset.clear != null && !mayTakeBack(whoOf(b.dataset.clear), may()))"):
        assert gate in app, gate
    # Nothing that runs a job again is gated by ``match`` any more, nor a suggestion by ``rerun``.
    for gone in ("can.match && recs.length", "may().match ? (untouched", "${match ? tellVoices(", "can.match ? html`<button class=\"btn sm\" type=\"button\" id=\"read-screen\"",
                 "if (tb && may().match)", "${rerun ? w.suggestions", "${also && rerun"):
        assert gone not in app, gone
    named = app[app.index("const onLineName = (e) => {"):app.index("const onLineName = (e) => {") + 300]
    assert "if (!may().match) return;" in named


def test_the_functions_taken_out_here_are_each_the_only_one_of_their_name():
    # (A second function of the same name in the page's script would take the place of the one
    # tested here, without a word, and these tests would test what the page doesn't run. A second
    # const of one name at the top is an error the script wouldn't run with.)
    for script, starts in (("app.js", APP + ENDED + NAME_FORM + LINE_MENU), ("record.js", RECORD)):
        source = (STATIC / script).read_text()
        for name in {s.split("function ", 1)[1].split("(")[0] for s in starts if "function " in s}:
            declared = re.findall(rf"\bfunction\s+{name}\s*\(", source)
            assert len(declared) == 1, f"{script} has {len(declared)} functions called {name}"
