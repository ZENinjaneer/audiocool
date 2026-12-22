"""Meetings shared between people on a server people sign in to (sharing.py): with a person or
with a group, as a viewer or an editor, through the real guard and test_auth.py's stand-in
provider. A share taken away stops at once, a group share follows the groups each token names,
a viewer changes nothing, an editor neither deletes nor shares nor changes or uses the owner's
voice library, a share never counts for whoever made it, a meeting being recorded is shared with
nobody, a team that is gone takes its shares with it, and nobody it isn't shared with can tell
that the meeting is there. An admin opens anything, and the owner is shown each visit. Agents
read what is shared with their owner and change none of it; the phone has its owner's own
meetings only; the single-user app has none of this. The people and groups are invented."""

from __future__ import annotations

import io
import json
import zipfile
from urllib.parse import quote

import numpy as np
import pytest

from audiocool_desktop import sharing
from audiocool_desktop.config import Config
from audiocool_desktop.library import SIDECAR, NotFound, turns_key
from audiocool_desktop.spaces import SPACES, copy_in, space_key
from conftest import PEOPLE, T0, Env, aac_bytes, pcm, phone_session
from slide_standins import StandInFinder
from standins import FakeEmbedder
from test_auth import ADMINS, ISSUER, USERS, token
from test_people_pictures import video  # noqa: F401 (a fixture)
from test_spaces import ADA, BOB, BOSS, HIGH, LOW, NOBODYS, SID, Server, found, recording, same, server  # noqa: F401 (server is a fixture)

RESEARCH = "/audiocool-teams/research"
GRACE = {"sub": "c56a4180-65aa-42ec-a945-5fd21dec0538", "preferred_username": "grace", "name": "Grace Example"}
MALLORY = {"sub": "2b1c3d4e-5f60-4718-9a2b-3c4d5e6f7081", "preferred_username": "mallory", "name": "Mallory Example", "groups": [ADMINS]}
NOWHERE = "u" + "0" * 32  # the key of a space nobody has


def member(who: dict, *groups: str) -> dict:
    """Somebody as a token of theirs names them while they are in ``groups`` too (besides the
    users group, or for an admin the admins group)."""
    return {**who, "groups": [*who.get("groups", [USERS]), *groups]}


def key(who: dict) -> str:
    return space_key(ISSUER, who["sub"])


def person(who: dict, role: str = "viewer", **names) -> dict:
    return {"kind": "person", "subject": who["sub"], "username": who["preferred_username"], "name": who["name"], "role": role, **names}


def group(path: str, role: str = "viewer") -> dict:
    return {"kind": "group", "path": path, "role": role}


def share(server: Server, owner: dict, sid: str, *shares: dict) -> list[dict]:
    r = server.ui(owner, "PUT", f"/sessions/{sid}/sharing", json={"shares": list(shares)})
    assert r.status_code == 200, r.text
    return r.json()["shares"]


def shared(server: Server, who: dict, owner: dict | str, sid: str = SID, rest: str = "", method: str = "GET", **kw):
    """A request of ``who``'s about a meeting of ``owner``'s space, on the shared routes."""
    return server.ui(who, method, f"/shared/{owner if isinstance(owner, str) else key(owner)}/{sid}{rest}", **kw)


def listed(server: Server, who: dict) -> list[dict]:
    return server.ui(who, "GET", "/shared").json()["sessions"]


class TeamsOn:
    """The server's teams (teams.Teams), for what sharing asks of them: their parent group, and
    the groups a token names marked by teams.py's own rule (mark_groups). Nothing is asked of a
    Keycloak: which groups somebody is in now, it can't say."""

    def __init__(self, parent: str = "/audiocool-teams"):
        self.parent = parent

    def mark(self, groups):
        from audiocool_desktop import teams as teams_module

        return teams_module.mark_groups(groups, self.parent)

    def current_groups(self, subject):
        return None


# ---------------------------------------------------------------------------------------------
# Sharing and taking back


def test_a_meeting_shared_with_a_person_is_theirs_to_read_until_it_is_taken_back(server, env):
    server.sync(ADA)
    env.wait_jobs()
    rid = server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]["recordings"][0]["id"]
    assert listed(server, BOB) == []
    # The username and name sent are for showing; Bob has a space, whose are kept instead.
    (kept,) = share(server, ADA, SID, person(BOB, username="someone", name="Someone Else"))
    assert {k: kept[k] for k in ("kind", "subject", "username", "name", "role", "by")} == \
        {"kind": "person", "subject": BOB["sub"], "username": "bob", "name": "Bob Example", "role": "viewer", "by": ADA["sub"]}
    assert sharing.seconds_of(kept["at"]) is not None and kept["at"].endswith("Z")
    assert server.ui(ADA, "GET", f"/sessions/{SID}/sharing").json() == {"shares": [kept]}
    folder = server.space(ADA).app.library.get(SID).folder
    assert json.loads((folder / SIDECAR).read_text())["sharing"] == {"shares": [kept]}
    assert "sharing" not in json.loads((folder / "session.json").read_text())

    mine = server.ui(ADA, "GET", "/sessions").json()["sessions"][0]
    assert listed(server, BOB) == [{"space": key(ADA), "id": SID, "title": "Mitochondria standup", "startedAt": T0,
                                    "durationMs": mine["durationMs"], "owner": {"username": "ada", "name": "Ada Example"},
                                    "role": "viewer", "via": "person", "sharedBy": {"username": "ada", "name": "Ada Example"}}]
    d = shared(server, BOB, ADA).json()
    assert d["access"] == {"role": "viewer", "owner": {"username": "ada", "name": "Ada Example"}, "via": "person", "space": key(ADA),
                           "mayEdit": False, "mayManage": False}
    assert d["session"]["title"] == "Mitochondria standup" and "adminOpens" not in d
    for rest in (f"/audio/{rid}", "/export.md", "/export.txt", "/export.srt"):
        assert shared(server, BOB, ADA, rest=rest).status_code == 200, rest
    hits = shared(server, BOB, ADA, rest="/search?q=mitochondria").json()["hits"]
    assert [h["kind"] for h in hits] == ["title", "note"]
    # Her own page says whom it is shared with, and what she may do.
    assert server.ui(ADA, "GET", f"/sessions/{SID}").json()["access"] == {
        "role": "owner", "owner": {"username": "ada", "name": "Ada Example"}, "via": None, "space": key(ADA), "mayEdit": True, "mayManage": True}

    # Taken back: at once, and as if it had never been there.
    assert share(server, ADA, SID) == []
    assert listed(server, BOB) == []
    for rest in ("", f"/audio/{rid}", "/export.md", "/search?q=mitochondria"):
        theirs, nobodys = shared(server, BOB, ADA, rest=rest), shared(server, BOB, ADA, sid=NOBODYS, rest=rest)
        assert theirs.status_code == 404 and same(theirs, nobodys), (rest, theirs.text)
    assert "sharing" not in json.loads((folder / SIDECAR).read_text())


def test_a_group_share_follows_the_groups_each_token_names(server, env):
    server.sync(ADA)
    share(server, member(ADA, RESEARCH), SID, group(RESEARCH))
    assert shared(server, member(BOB, RESEARCH), ADA).json()["access"]["via"] == RESEARCH
    assert shared(server, member(BOB, RESEARCH + "/ml"), ADA).status_code == 200  # a team under it is in it
    assert [(s["id"], s["via"]) for s in listed(server, member(BOB, RESEARCH + "/ml"))] == [(SID, RESEARCH)]
    # His next token doesn't name the group (he has left it), or names another: nothing, at once.
    for bob in (BOB, member(BOB, RESEARCH + "-old"), member(BOB, "/audiocool-teams"), member(BOB, "research")):
        theirs, nobodys = shared(server, bob, ADA), shared(server, bob, ADA, sid=NOBODYS)
        assert theirs.status_code == 404 and same(theirs, nobodys), bob["groups"]
        assert listed(server, bob) == []
    # And back in it, with the token after that: there it is again.
    assert listed(server, member(BOB, RESEARCH))[0]["id"] == SID


def test_a_meeting_is_shared_with_the_sharers_own_groups_and_nothing_odd(server, env):
    server.sync(ADA)
    asks = [
        ([group(RESEARCH)], "isn't one of your groups"),  # not hers
        ([group(RESEARCH + "/")], "isn't one of your groups"),
        ([group("research")], "full path"),
        ([{**person(BOB), "role": "owner"}], "role"),
        ([{**person(BOB), "kind": "everybody"}], "kind"),
        ([{"kind": "person", "role": "viewer"}], "subject"),
        ([person(ADA)], "whose the meeting is"),
        ([person(BOB), person(BOB, "editor")], "twice"),
        ([person(BOB)] * (sharing.MAX_SHARES + 1), "at most"),
        ("everybody", "expected"),
    ]
    for shares, why in asks:
        r = server.ui(ADA, "PUT", f"/sessions/{SID}/sharing", json={"shares": shares} if isinstance(shares, list) else shares)
        assert r.status_code == 400 and why in r.json()["error"], (shares, r.text)
    # In a team under it is not being in it, for sharing: the group must be one the token names
    # (with teams off, an owners group is a group like any: test_a_team_owner_shares_with_their_team).
    for groups in ([RESEARCH + "/ml"], [RESEARCH + "/owners"]):
        r = server.ui(member(ADA, *groups), "PUT", f"/sessions/{SID}/sharing", json={"shares": [group(RESEARCH)]})
        assert r.status_code == 400, groups
    assert server.ui(ADA, "GET", f"/sessions/{SID}/sharing").json() == {"shares": []}
    # Somebody else's meeting's sharing is no more there for them than the meeting is.
    for method, kw in (("GET", {}), ("PUT", {"json": {"shares": [person(BOB, "editor")]}})):
        theirs = server.ui(member(BOB, RESEARCH), method, f"/sessions/{SID}/sharing", **kw)
        nobodys = server.ui(member(BOB, RESEARCH), method, f"/sessions/{NOBODYS}/sharing", **kw)
        assert theirs.status_code == 404 and same(theirs, nobodys)
    assert listed(server, BOB) == []


def test_a_share_is_by_the_subject_alone(server, env):
    server.sync(ADA)
    # Somebody who hasn't signed in yet: the names sent are kept, for showing.
    (kept,) = share(server, ADA, SID, person(GRACE, username="grace", name="Grace Example"))
    assert (kept["username"], kept["name"]) == ("grace", "Grace Example")
    # Somebody else with that username or name is not let in by it.
    impostor = {"sub": "9b2e3f4a-0000-4000-8000-000000000001", "preferred_username": "grace", "name": "Grace Example"}
    assert shared(server, impostor, ADA).status_code == 404 and listed(server, impostor) == []
    assert shared(server, GRACE, ADA).status_code == 200


def test_a_share_made_by_an_admin_stays_when_the_owner_changes_the_rest(server, env):
    server.sync(ADA)
    boss = member(BOSS, RESEARCH)
    r = shared(server, boss, ADA, rest="/sharing", method="PUT", json={"shares": [group(RESEARCH)]})
    assert r.status_code == 200
    (theirs,) = r.json()["shares"]
    assert theirs["by"] == BOSS["sub"]
    # Ada isn't in the group, but may keep the share as it is while she adds Bob, and take it away.
    shares = share(server, ADA, SID, theirs, person(BOB))
    assert shares[0] == theirs and shares[1]["subject"] == BOB["sub"]
    r = server.ui(ADA, "PUT", f"/sessions/{SID}/sharing", json={"shares": [{**theirs, "role": "editor"}]})
    assert r.status_code == 400 and "isn't one of your groups" in r.json()["error"]
    assert share(server, ADA, SID, person(BOB))[0]["subject"] == BOB["sub"]


# ---------------------------------------------------------------------------------------------
# What a viewer and an editor may do


def test_a_viewer_changes_nothing_and_an_editor_neither_deletes_nor_shares(server, env):
    voices = recording(server, ADA, SID, [(45, LOW), (5, HIGH)])
    share(server, ADA, SID, person(BOB), person(GRACE, "editor"))
    edits = [("PATCH", "", {"json": {"title": "Renamed"}}), ("PATCH", "/recordings/r1/transcript/0", {"json": {"text": "changed"}}),
             ("PUT", f"/voices/{voices[LOW]}", {"json": {"name": "Alan Turing"}}), ("DELETE", f"/voices/{voices[LOW]}", {}),
             ("PUT", "/recap/actions/a1", {"json": {"done": True}}), ("POST", "/recap", {}), ("POST", "/slides", {})]
    # What would match its voices against Ada's voice library, or takes one of its suggestions.
    owners = [("PUT", "/recordings/r1/speakers", {"json": {"lines": [0], "s": [0], "e": [45000], "new": True}}),
              ("POST", f"/voices/{voices[LOW]}/suggestion", {"json": {"name": "Alan Turing", "accept": False}}),
              ("POST", "/transcribe", {}), ("POST", "/speakers", {}), ("POST", "/who", {})]
    manage = [("DELETE", "", {}), ("GET", "/sharing", {}), ("PUT", "/sharing", {"json": {"shares": []}})]
    before = server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]
    for method, rest, kw in edits + owners + manage:
        r = shared(server, BOB, ADA, rest=rest, method=method, **kw)
        assert r.status_code == 403, (method, rest, r.text)
    for method, rest, kw in owners + manage:
        r = shared(server, GRACE, ADA, rest=rest, method=method, **kw)
        assert r.status_code == 403, (method, rest, r.text)
        assert ("uses their voice library" in r.json()["error"]) == ((method, rest, kw) in owners), (method, rest, r.text)
    env.wait_jobs()
    assert server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"] == before
    # What isn't a route of a shared meeting at all: the screen's picture is its owner's to delete.
    assert shared(server, GRACE, ADA, rest="/screen/r1", method="DELETE").status_code == 404
    assert shared(server, GRACE, ADA, rest="/nothing").status_code == 404

    # Grace, an editor, changes what is in it.
    r = shared(server, GRACE, ADA, method="PATCH", json={"title": "Renamed by Grace"})
    assert r.status_code == 200 and r.json()["session"]["title"] == "Renamed by Grace" and r.json()["access"]["mayEdit"] is True
    assert server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]["title"] == "Renamed by Grace"
    r = shared(server, GRACE, ADA, rest="/recordings/r1/transcript/1", method="PATCH", json={"text": "six hundred hertz"})
    assert r.status_code == 200 and r.json()["segment"]["t"] == "six hundred hertz"
    assert listed(server, BOB)[0]["title"] == "Renamed by Grace"


def given_names(server: Server, owner: dict, sid: str = SID) -> dict:
    """The names given to a meeting's voices, as its sidecar keeps them (naming.py)."""
    return json.loads((server.space(owner).app.library.get(sid).folder / SIDECAR).read_text())["names"]["given"]


def test_an_editor_names_voices_in_that_meeting_alone_and_nobodys_voice_library(server, env):
    voices = recording(server, ADA, SID, [(45, LOW), (5, HIGH)])
    low, high = str(voices[LOW]), str(voices[HIGH])
    assert server.ui(ADA, "PUT", f"/sessions/{SID}/voices/{low}", json={"name": "Grace Hopper", "remember": True}).status_code == 200
    env.wait_jobs()
    (hers,) = server.ui(ADA, "GET", "/people").json()["people"]
    adas = given_names(server, ADA)[low]
    assert adas["person"] == hers["id"]
    share(server, ADA, SID, person(GRACE, "editor"))
    # Remembering a voice is its owner's: it goes into their voice library.
    r = shared(server, GRACE, ADA, rest=f"/voices/{high}", method="PUT", json={"name": "Alan Turing", "remember": True})
    assert r.status_code == 403
    # A name she gives is a name of this meeting: not linked to anybody of Ada's voice library,
    # even one of the same name, and kept apart from Ada's, which stays under it.
    r = shared(server, GRACE, ADA, rest=f"/voices/{high}", method="PUT", json={"name": "Grace Hopper"})
    assert r.status_code == 200 and r.json()["voiceNames"][high] == "Grace Hopper"
    r = shared(server, GRACE, ADA, rest=f"/voices/{low}", method="PUT", json={"name": "Alan Turing"})
    assert r.status_code == 200 and r.json()["voiceNames"][low] == "Alan Turing"
    given = given_names(server, ADA)
    assert {k: given[high][k] for k in ("name", "via", "was")} == {"name": "Grace Hopper", "via": "share", "was": None} and "person" not in given[high]
    assert {k: given[low][k] for k in ("name", "via", "was")} == {"name": "Alan Turing", "via": "share", "was": adas} and "person" not in given[low]
    # The meeting's name is hers for everybody who opens it, Ada too, linked to nobody, and the
    # page is told it was given through a share (the names she may take back).
    mine = server.ui(ADA, "GET", f"/sessions/{SID}").json()
    assert mine["voiceNames"][low] == "Alan Turing" and mine["who"]["voices"][low]["person"] is None
    assert [shared(server, GRACE, ADA).json()["who"]["voices"][v]["via"] for v in (low, high)] == ["share", "share"]
    # She takes back her own name, which gives the voice Ada's again; Ada's she can't take back.
    r = shared(server, GRACE, ADA, rest=f"/voices/{low}", method="DELETE")
    assert r.status_code == 200 and r.json()["voiceNames"][low] == "Grace Hopper" and r.json()["who"]["voices"][low]["via"] is None
    assert given_names(server, ADA)[low] == adas
    r = shared(server, GRACE, ADA, rest=f"/voices/{low}", method="DELETE")
    assert r.status_code == 403 and "given through a share" in r.json()["error"]
    assert given_names(server, ADA)[low] == adas
    r = shared(server, GRACE, ADA, rest=f"/voices/{high}", method="DELETE")
    assert r.status_code == 200 and high not in given_names(server, ADA)
    # Who said a line is Ada's to say: it has the voices matched against her voice library again.
    lines = shared(server, GRACE, ADA).json()["session"]["recordings"][0]["transcript"]
    for to in ({"person": hers["id"]}, {"name": "Edsger Dijkstra"}):
        r = shared(server, GRACE, ADA, rest="/recordings/r1/speakers", method="PUT", json={"lines": [1], "s": [lines[1]["s"]], "e": [lines[1]["e"]], **to})
        assert r.status_code == 403, to
    env.wait_jobs()
    (still,) = server.ui(ADA, "GET", "/people").json()["people"]
    assert {k: still[k] for k in ("id", "name", "prints", "samples") if k in still} == {k: hers[k] for k in ("id", "name", "prints", "samples") if k in hers}
    assert server.ui(GRACE, "GET", "/people").json()["people"] == []
    # Ada's own naming is linked as ever.
    r = server.ui(ADA, "PUT", f"/sessions/{SID}/voices/{low}", json={"name": "Grace Hopper"})
    assert r.status_code == 200 and given_names(server, ADA)[low]["person"] == hers["id"] and "via" not in given_names(server, ADA)[low]


def test_the_owners_name_kept_under_an_editors_follows_their_voice_library(server, env):
    voices = recording(server, ADA, SID, [(45, LOW), (5, HIGH)])
    low = str(voices[LOW])
    assert server.ui(ADA, "PUT", f"/sessions/{SID}/voices/{low}", json={"name": "Grace Hopper", "remember": True}).status_code == 200
    env.wait_jobs()
    (hers,) = server.ui(ADA, "GET", "/people").json()["people"]
    share(server, ADA, SID, person(GRACE, "editor"))
    assert shared(server, GRACE, ADA, rest=f"/voices/{low}", method="PUT", json={"name": "Alan Turing"}).status_code == 200
    # Ada renames the person in her voice library: the voices she gave that person follow, the
    # one under Grace's name too, which the voice has again when Grace takes hers back.
    assert server.ui(ADA, "PATCH", f"/people/{hers['id']}", json={"name": "Grace B. Hopper"}).status_code == 200
    assert given_names(server, ADA)[low]["name"] == "Alan Turing" and given_names(server, ADA)[low]["was"]["name"] == "Grace B. Hopper"
    assert shared(server, GRACE, ADA, rest=f"/voices/{low}", method="DELETE").json()["voiceNames"][low] == "Grace B. Hopper"
    # And deletes the person: the name stays, a plain one, linked to nobody, under Grace's as well.
    assert shared(server, GRACE, ADA, rest=f"/voices/{low}", method="PUT", json={"name": "Alan Turing"}).status_code == 200
    assert server.ui(ADA, "DELETE", f"/people/{hers['id']}").status_code == 200
    assert "person" not in given_names(server, ADA)[low]["was"]
    assert shared(server, GRACE, ADA, rest=f"/voices/{low}", method="DELETE").status_code == 200
    assert given_names(server, ADA)[low]["name"] == "Grace B. Hopper" and "person" not in given_names(server, ADA)[low]


def test_nothing_an_editor_does_takes_a_picture_from_the_owners_voice_library(server, env, video):
    # Ada's voice library has Ada Lovelace in it when the meeting of her tile comes in: her picture
    # is kept from it (test_people_pictures.py). Grace, an editor, names Ada Lovelace's voice
    # otherwise in it, and names another's after her: neither takes the picture away, nor gives
    # one, then or at Ada's own picture passes after.
    lovelace, hopper = PEOPLE[0], PEOPLE[1]
    env.app.finder = StandInFinder([])  # (before Ada's space is made, which takes it up)
    assert server.ui(ADA, "GET", "/sessions").status_code == 200
    ada_app = server.space(ADA).app
    ada_app.people.remember(lovelace, np.ones(32, np.float32), 60.0, FakeEmbedder(), session="s0", recording="r0", voice=1)
    r = server.ui(ADA, "POST", f"/import/media?name={quote(video.name)}", content=video.read_bytes())
    assert r.status_code == 201, r.text
    env.wait_jobs()
    sid = r.json()["id"]

    def library() -> list[dict]:
        return [{k: p.get(k) for k in ("id", "name", "prints", "samples", "picture")}
                for p in json.loads((server.space(ADA).home / "people.json").read_text())["people"]]

    def picture() -> dict | None:
        return next(p for p in server.ui(ADA, "GET", "/people").json()["people"] if p["name"] == lovelace)["picture"]

    kept, before = picture(), library()
    assert kept and kept["session"] == sid
    d = server.ui(ADA, "GET", f"/sessions/{sid}").json()
    assert (d["voiceNames"]["1000"], d["voiceNames"]["1001"]) == (lovelace, hopper)
    share(server, ADA, sid, person(GRACE, "editor"))
    r = shared(server, GRACE, ADA, sid=sid, rest="/voices/1000", method="PUT", json={"name": "Somebody Else"})
    assert r.status_code == 200 and r.json()["voiceNames"]["1000"] == "Somebody Else"
    r = shared(server, GRACE, ADA, sid=sid, rest="/voices/1001", method="PUT", json={"name": lovelace})
    assert r.status_code == 200 and r.json()["voiceNames"]["1001"] == lovelace
    env.wait_jobs()
    assert picture() == kept and library() == before
    # Ada's own picture passes after it, as when she names another voice herself, go by the
    # names she left: Ada Lovelace's picture stays, from her own tile.
    assert server.ui(ADA, "PUT", f"/sessions/{sid}/voices/1001", json={"name": hopper}).status_code == 200
    env.wait_jobs()
    ada_app.keep_pictures(sid)
    assert picture() == kept and library() == before
    # Her jobs (finding the slides is an editor's) are Ada's, queued and cancelled by her.
    r = shared(server, GRACE, ADA, sid=sid, rest="/slides", method="POST")
    assert r.status_code == 200, r.text
    (job,) = r.json()["jobs"]
    assert job["id"] in [j["id"] for j in server.ui(ADA, "GET", "/jobs").json()["jobs"]]
    assert server.ui(GRACE, "GET", "/jobs").json() == {"jobs": []}
    assert server.ui(GRACE, "DELETE", f"/jobs/{job['id']}").status_code == 404  # cancelling is Ada's
    env.wait_jobs()
    assert picture() == kept and library() == before


def test_nobody_it_isnt_shared_with_can_tell_it_is_there(server, env):
    server.sync(ADA)
    env.wait_jobs()
    rid = server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]["recordings"][0]["id"]
    share(server, member(ADA, RESEARCH), SID, person(BOB, "editor"), group(RESEARCH))
    routes = [("GET", "", {}), ("PATCH", "", {"json": {"title": "Mine now"}}), ("DELETE", "", {}),
              ("PATCH", f"/recordings/{rid}/transcript/0", {"json": {"text": "changed"}}),
              ("PUT", f"/recordings/{rid}/speakers", {"json": {"lines": [0], "s": [0], "e": [1000], "name": "Grace"}}),
              ("PUT", "/voices/1000", {"json": {"name": "Grace"}}), ("DELETE", "/voices/1000", {}),
              ("POST", "/voices/1000/suggestion", {"json": {"name": "Grace", "accept": True}}),
              ("POST", "/who", {}), ("POST", "/speakers", {}), ("GET", f"/screen/{rid}/frame?t=0", {}), ("DELETE", f"/screen/{rid}", {}),
              ("POST", "/slides", {}), ("GET", f"/slides/{rid}/slide-1.jpg", {}), ("POST", "/recap", {}),
              ("PUT", "/recap/actions/a1", {"json": {"done": True}}), ("POST", "/transcribe", {}), ("GET", "/photo/photo-n1.jpg", {}),
              ("GET", f"/audio/{rid}", {}), ("GET", "/export.md", {}), ("GET", "/export.srt", {}), ("GET", "/search?q=mitochondria", {}),
              ("GET", "/sharing", {}), ("PUT", "/sharing", {"json": {"shares": []}}), ("GET", "/nothing", {})]
    outsider = member(GRACE, RESEARCH + "-old", "/elsewhere")  # in no group it is shared with
    for method, rest, kw in routes:
        theirs, nobodys = shared(server, outsider, ADA, rest=rest, method=method, **kw), shared(server, outsider, ADA, sid=NOBODYS, rest=rest, method=method, **kw)
        assert theirs.status_code == 404 and same(theirs, nobodys), (method, rest, theirs.text)
        for elsewhere in (NOWHERE, "not-a-space", key(BOB)):
            r = shared(server, outsider, elsewhere, rest=rest, method=method, **kw)
            assert r.status_code == theirs.status_code and r.content == theirs.content, (method, rest, elsewhere)
    assert listed(server, outsider) == []
    assert found(server.ui(outsider, "GET", "/search?q=mitochondria").json()) == found(server.ui(outsider, "GET", "/search?q=zzzz").json())
    # In the group, she may: that is whom it is shared with. Nothing above changed it.
    assert shared(server, member(GRACE, RESEARCH), ADA).json()["access"]["via"] == RESEARCH
    assert server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]["title"] == "Mitochondria standup"


# ---------------------------------------------------------------------------------------------
# New meetings, imports


def test_a_new_meeting_starts_with_the_sharing_asked_for(server, env):
    ada = member(ADA, RESEARCH)
    made = server.ui(ada, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's call",
                                                     "sharing": {"shares": [group(RESEARCH, "editor")]}})
    assert made.status_code == 201, made.text
    stream, sid = made.json()["id"], made.json()["sessionId"]
    assert server.ui(ada, "GET", f"/sessions/{sid}/sharing").json()["shares"][0]["path"] == RESEARCH
    assert server.ui(ada, "PATCH", f"/streams/{stream}?offset=0", content=pcm(1.0, sr=16000)).status_code == 200
    assert server.ui(ada, "POST", f"/streams/{stream}/end").status_code == 200
    env.wait_jobs()
    (one,) = listed(server, member(BOB, RESEARCH))  # (now that its recording has ended: the next test)
    assert (one["id"], one["role"], one["via"]) == (sid, "editor", RESEARCH)
    # Sharing that can't be is refused before anything is made; nor is a stream into a meeting
    # that is there given sharing (that is its sharing's own route).
    count = len(server.ui(ADA, "GET", "/sessions").json()["sessions"])
    for body in ({"sharing": {"shares": [group(RESEARCH)]}}, {"sharing": [{"kind": "person", "role": "viewer"}]}, {"sharing": "everybody"},
                 {"sessionId": sid, "sharing": [person(BOB)]}):
        r = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, **body})
        assert r.status_code == 400, (body, r.text)
    assert len(server.ui(ADA, "GET", "/sessions").json()["sessions"]) == count
    # A bare list is taken too. (Ended before any sound came, that one goes again.)
    made = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "sharing": [person(BOB)]})
    assert made.status_code == 201
    assert server.ui(ADA, "GET", f"/sessions/{made.json()['sessionId']}/sharing").json()["shares"][0]["subject"] == BOB["sub"]
    server.ui(ADA, "POST", f"/streams/{made.json()['id']}/end")
    assert listed(server, BOB) == []

    # An upload, with the sharing in ?sharing=.
    data = aac_bytes(env.tmp, 1.0)
    asked = quote(json.dumps({"shares": [person(GRACE)]}))
    r = server.ui(ADA, "POST", f"/import/media?name=talk.m4a&sharing={asked}", content=data)
    assert r.status_code == 201, r.text
    assert [s["id"] for s in listed(server, GRACE)] == [r.json()["id"]]
    # The same file again is the meeting it made then, left as it is, its sharing too.
    again = server.ui(ADA, "POST", f"/import/media?name=talk.m4a&sharing={quote(json.dumps([person(BOB, 'editor')]))}", content=data)
    assert again.status_code == 200 and again.json()["id"] == r.json()["id"]
    assert r.json()["id"] not in [s["id"] for s in listed(server, BOB)]
    for wrong in ("not json", quote(json.dumps({"shares": [group(RESEARCH)]}))):
        r = server.ui(ADA, "POST", f"/import/media?name=other.m4a&sharing={wrong}", content=aac_bytes(env.tmp, 1.5))
        assert r.status_code == 400, r.text
    env.wait_jobs()
    assert len(server.ui(ADA, "GET", "/sessions").json()["sessions"]) == count + 1


def test_a_meeting_being_recorded_is_shared_with_nobody_until_its_recording_ends(server, env):
    ada, bob = member(ADA, RESEARCH), member(BOB, RESEARCH)
    made = server.ui(ada, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's call",
                                                     "sharing": {"shares": [group(RESEARCH, "editor"), person(GRACE)]}})
    assert made.status_code == 201, made.text
    stream, sid = made.json()["id"], made.json()["sessionId"]
    assert server.ui(ada, "PATCH", f"/streams/{stream}?offset=0", content=pcm(1.0, sr=16000)).status_code == 200
    agent = server.ui(GRACE, "POST", "/agents/token").json()["token"]
    meeting = f"{key(ADA)}/{sid}"

    def anywhere() -> dict:
        """Where Bob and Grace would find it: their lists, their search, Grace's agent, its page."""
        return {"bob": [s["id"] for s in listed(server, bob)], "grace": [s["id"] for s in listed(server, GRACE)],
                "search": [h["sessionId"] for who in (bob, GRACE) for h in server.ui(who, "GET", "/search?q=call").json()["hits"] if "shared" in h],
                "agent": [m["id"] for m in server.tool(agent, "list_meetings")["structuredContent"]["meetings"]],
                "page": [shared(server, who, ADA, sid=sid).status_code for who in (bob, GRACE)]}

    # While it is being recorded, its live text and its sound so far are its owner's alone: to
    # those it is to be shared with, it isn't there.
    assert anywhere() == {"bob": [], "grace": [], "search": [], "agent": [], "page": [404, 404]}
    for who, rest in ((bob, ""), (GRACE, "/export.txt"), (bob, "/search?q=call")):
        theirs, nobodys = shared(server, who, ADA, sid=sid, rest=rest), shared(server, who, ADA, sid=NOBODYS, rest=rest)
        assert same(theirs, nobodys, sid), rest
    r = server.tool(agent, "get_meeting", meeting=meeting)
    assert r["isError"] is True and "no meeting" in r["content"][0]["text"]
    # An admin may open it, as any meeting: written down for its owner, and shown no stream.
    d = shared(server, BOSS, ADA, sid=sid).json()
    assert (d["access"]["role"], d["summary"]["streams"]) == ("admin", [])
    assert [o["subject"] for o in server.ui(ada, "GET", f"/sessions/{sid}").json()["adminOpens"]] == [BOSS["sub"]]
    # Ended, it is shared as asked.
    assert server.ui(ada, "POST", f"/streams/{stream}/end").status_code == 200
    env.wait_jobs()
    assert anywhere() == {"bob": [sid], "grace": [sid], "search": [sid, sid], "agent": [meeting], "page": [200, 200]}


def zipped(*folders: tuple[str, dict, dict | None]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, session, sidecar in folders:
            z.writestr(f"{name}/session.json", json.dumps(session))
            if sidecar is not None:
                z.writestr(f"{name}/{SIDECAR}", json.dumps(sidecar))
    return buf.getvalue()


def test_an_imported_meetings_own_sharing_and_openings_are_not_taken_with_it(server, env):
    # A sidecar that says the meeting is shared, and was opened, as one from another server might.
    sidecar = {"version": 1, "transcripts": {}, "audio": {}, "sharing": {"shares": [{**person(BOB, "editor"), "by": BOB["sub"], "at": "2026-12-01T10:00:00Z"}]},
               "adminOpens": [{"subject": BOSS["sub"], "username": "boss", "name": "Boss Example", "at": "2026-12-01T10:00:00Z"}]}
    r = server.ui(ADA, "POST", "/import/zip", content=zipped(("one", phone_session("0a0a0a0a0a0a", title="Imported", notes=[]), sidecar)))
    assert r.status_code == 200 and r.json()["added"] == 1, r.text
    assert listed(server, BOB) == []
    d = server.ui(ADA, "GET", "/sessions/0a0a0a0a0a0a").json()
    assert d["adminOpens"] == [] and server.ui(ADA, "GET", "/sessions/0a0a0a0a0a0a/sharing").json() == {"shares": []}
    # The sharing the import asks for is given to the meetings it adds, and to no other.
    asked = quote(json.dumps({"shares": [person(GRACE, "editor")]}))
    r = server.ui(ADA, "POST", f"/import/zip?sharing={asked}",
                  content=zipped(("one", phone_session("0a0a0a0a0a0a", title="Imported", notes=[]), None),
                                 ("two", phone_session("0b0b0b0b0b0b", title="Second", notes=[]), sidecar)))
    assert r.status_code == 200 and (r.json()["added"], r.json()["unchanged"]) == (1, 1), r.text
    assert [(s["id"], s["role"]) for s in listed(server, GRACE)] == [("0b0b0b0b0b0b", "editor")]
    assert listed(server, BOB) == []


def test_a_library_copied_in_brings_nothing_of_whom_its_meetings_were_shared_with(tmp_path):
    # A single-user library whose sidecar says its meeting is shared, and was opened, as one
    # copied from a server's space might (spaces.copy_in, run with the server stopped).
    old_home, old_library = tmp_path / "old-home", tmp_path / "old-library"
    Config(old_home, library=old_library)
    folder = old_library / f"2026-12-01_Standup_{SID}"
    folder.mkdir(parents=True)
    (folder / "session.json").write_text(json.dumps(phone_session(SID, title="Standup", recordings=[])))
    sidecar = {"version": 1, "transcripts": {}, "audio": {}, "titles": {"desktop": "Standup", "phone": "Standup"},
               "sharing": {"shares": [{**person(BOB, "editor"), "by": ADA["sub"], "at": "2026-12-01T10:00:00Z"}]},
               "adminOpens": [{"subject": BOSS["sub"], "username": "boss", "name": "Boss Example", "at": "2026-12-01T10:00:00Z"}]}
    (folder / SIDECAR).write_text(json.dumps(sidecar))
    home, library = tmp_path / "home", tmp_path / "library"
    report = copy_in(ISSUER, ADA["sub"], old_home, old_library, home, library)
    assert report["sessions"] == 1, report
    copied = json.loads((library / SPACES / report["key"] / folder.name / SIDECAR).read_text())
    assert copied == {k: v for k, v in sidecar.items() if k not in ("sharing", "adminOpens")}
    assert json.loads((folder / SIDECAR).read_text()) == sidecar  # (nothing changes where it is copied from)


# ---------------------------------------------------------------------------------------------
# Admins


def opens(server: Server, owner: dict = ADA, sid: str = SID) -> list[dict]:
    """The admins' openings of a meeting, as its owner's page is given them."""
    return server.ui(owner, "GET", f"/sessions/{sid}").json()["adminOpens"]


def test_an_admins_opening_is_written_down_and_shown_to_the_owner_alone(server, env):
    server.sync(ADA)
    env.wait_jobs()
    rid = server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]["recordings"][0]["id"]
    share(server, ADA, SID, person(BOB))
    now = [1_800_000_000.0]
    server.spaces.clock = lambda: now[0]
    assert opens(server) == []
    d = shared(server, BOSS, ADA).json()
    assert d["access"] == {"role": "admin", "owner": {"username": "ada", "name": "Ada Example"}, "via": None, "space": key(ADA),
                           "mayEdit": False, "mayManage": True}
    assert "adminOpens" not in d and d["folder"] is None
    # The requests of one look at it (its exports, its sound) are that one opening; restarted
    # meanwhile (a new visit), the trail still says when the last was: no second one within the
    # minute.
    assert shared(server, BOSS, ADA, rest="/export.md").status_code == 200
    now[0] += 30
    server.spaces._opened.clear()
    assert shared(server, BOSS, ADA, rest=f"/audio/{rid}").status_code == 200
    now[0] += 59
    assert shared(server, BOSS, ADA, rest="/export.txt").status_code == 200
    first = {"subject": BOSS["sub"], "username": "boss", "name": "Boss Example", "at": sharing.iso(1_800_000_000_000)}
    assert opens(server) == [first]
    assert [o["subject"] for o in json.loads((server.space(ADA).app.library.get(SID).folder / SIDECAR).read_text())["adminOpens"]] == [BOSS["sub"]]
    # Bob, whom it is shared with, is shown nothing of them; Ada's list says nothing of them either.
    assert "adminOpens" not in shared(server, BOB, ADA).json()
    assert BOSS["sub"] not in server.ui(BOB, "GET", "/shared").text
    # An admin changes nothing in it, but may change its sharing, and delete it.
    assert shared(server, BOSS, ADA, method="PATCH", json={"title": "The boss's"}).status_code == 403
    assert shared(server, BOSS, ADA, rest="/voices/1000", method="PUT", json={"name": "Boss"}).status_code == 403
    assert shared(server, BOSS, ADA, rest="/sharing").json()["shares"][0]["subject"] == BOB["sub"]
    assert shared(server, BOSS, ADA, rest="/sharing", method="PUT", json={"shares": []}).status_code == 200
    assert listed(server, BOB) == []
    assert shared(server, BOSS, ADA, method="DELETE").status_code == 200
    assert server.ui(ADA, "GET", "/sessions").json()["sessions"] == []
    assert shared(server, BOSS, ADA).status_code == 404
    # What is shared with an admin isn't an admin's opening of it; nor is an admin's own meeting.
    server.sync(ADA, sid="0c0c0c0c0c0c")
    share(server, ADA, "0c0c0c0c0c0c", person(BOSS))
    assert shared(server, BOSS, ADA, sid="0c0c0c0c0c0c").json()["access"]["role"] == "viewer"
    server.sync(BOSS, sid="0d0d0d0d0d0d")
    assert shared(server, BOSS, BOSS, sid="0d0d0d0d0d0d").json()["access"]["role"] == "owner"
    assert server.ui(ADA, "GET", "/sessions/0c0c0c0c0c0c").json()["adminOpens"] == []
    assert server.ui(BOSS, "GET", "/sessions/0d0d0d0d0d0d").json()["adminOpens"] == []


def test_an_admins_page_left_open_on_a_meeting_is_one_opening_of_it(server, env):
    server.sync(ADA)
    env.wait_jobs()
    now = [1_800_000_000.0]
    server.spaces.clock = lambda: now[0]
    # Another admin looked at it before.
    assert shared(server, MALLORY, ADA).status_code == 200
    mallorys = {"subject": MALLORY["sub"], "username": "mallory", "name": "Mallory Example", "at": sharing.iso(1_800_000_000_000)}
    # The boss's page is open on it for nine hours, and asks for it every 4 s (some of those
    # asked of the routes here, the rest of what they ask, to be quick about it).
    now[0] += 3600
    start, boss, space = now[0], server.verifier.verify(token(**BOSS)), server.space(ADA)
    for n in range(9 * 3600 // 4):
        if n % 900 == 0:
            assert shared(server, BOSS, ADA).status_code == 200
        else:
            server.spaces.admin_opened(space, SID, boss)
        now[0] += 4
    bosss = {"subject": BOSS["sub"], "username": "boss", "name": "Boss Example", "at": sharing.iso(int(start * 1000))}
    assert opens(server) == [mallorys, bosss]
    # Away from it for less than half an hour, and back: the same visit. For half an hour: another.
    # And after a restart, one more.
    now[0] += 29 * 60
    assert shared(server, BOSS, ADA).status_code == 200
    assert opens(server) == [mallorys, bosss]
    now[0] += 30 * 60
    assert shared(server, BOSS, ADA).status_code == 200
    second = {**bosss, "at": sharing.iso(int(now[0] * 1000))}
    assert opens(server) == [mallorys, bosss, second]
    now[0] += 120
    server.spaces._opened.clear()
    assert shared(server, BOSS, ADA).status_code == 200
    assert opens(server) == [mallorys, bosss, second, {**bosss, "at": sharing.iso(int(now[0] * 1000))}]


def test_an_admin_is_let_in_only_where_their_opening_is_written_down(server, env, monkeypatch):
    server.sync(ADA)
    env.wait_jobs()
    lib = server.space(ADA).app.library
    written = lib.note_admin_open

    def full(*args, **kw):
        raise OSError("No space left on device")

    monkeypatch.setattr(lib, "note_admin_open", full)
    for rest in ("", "/export.md"):
        r = shared(server, BOSS, ADA, rest=rest)
        assert r.status_code == 503 and "couldn't be written down" in r.json()["error"], rest
    # Gone between being found and being written down in: answered as gone.
    def gone(*args, **kw):
        raise NotFound(f"unknown session {SID}")

    monkeypatch.setattr(lib, "note_admin_open", gone)
    theirs, nobodys = shared(server, BOSS, ADA), shared(server, BOSS, ADA, sid=NOBODYS)
    assert theirs.status_code == 404 and same(theirs, nobodys)
    # Written down at last, the next request is let in, and that is the opening.
    monkeypatch.setattr(lib, "note_admin_open", written)
    assert opens(server) == []
    assert shared(server, BOSS, ADA).status_code == 200
    assert [o["subject"] for o in opens(server)] == [BOSS["sub"]]


def test_a_share_never_counts_for_whoever_made_it(server, env):
    server.sync(ADA)
    env.wait_jobs()
    boss = member(BOSS, RESEARCH)
    # An admin sharing it with themselves by name is refused: it would let them in to nothing.
    r = shared(server, boss, ADA, rest="/sharing", method="PUT", json={"shares": [person(BOSS, "editor")]})
    assert r.status_code == 400 and "yourself" in r.json()["error"]
    # With a group they are in, it is shared with the others in it, as an editor; the admin is
    # an admin opening it all the same, written down for its owner, and changes nothing.
    r = shared(server, boss, ADA, rest="/sharing", method="PUT", json={"shares": [group(RESEARCH, "editor")]})
    assert r.status_code == 200
    (theirs,) = r.json()["shares"]
    assert shared(server, member(BOB, RESEARCH), ADA).json()["access"]["role"] == "editor"
    d = shared(server, boss, ADA).json()
    assert (d["access"]["role"], d["access"]["mayEdit"], d["access"]["via"]) == ("admin", False, None)
    assert [o["subject"] for o in opens(server)] == [BOSS["sub"]]
    assert shared(server, boss, ADA, method="PATCH", json={"title": "The boss's"}).status_code == 403
    assert listed(server, boss) == [] and server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]["title"] == "Mitochondria standup"
    # A share somebody else made counts for them as for anybody: Ada shares it with the boss.
    adas = share(server, ADA, SID, theirs, person(BOSS))
    assert shared(server, boss, ADA).json()["access"]["role"] == "viewer"
    assert [s["role"] for s in listed(server, boss)] == ["viewer"]
    # The boss may keep it as it is while changing the rest, not make it more of their own.
    r = shared(server, boss, ADA, rest="/sharing", method="PUT", json={"shares": [*adas, person(BOB)]})
    assert r.status_code == 200 and [s.get("subject") or s["path"] for s in r.json()["shares"]] == [RESEARCH, BOSS["sub"], BOB["sub"]]
    assert r.json()["shares"][1] == adas[1]
    r = shared(server, boss, ADA, rest="/sharing", method="PUT", json={"shares": [theirs, {**adas[1], "role": "editor"}]})
    assert r.status_code == 400 and "yourself" in r.json()["error"]
    assert shared(server, boss, ADA).json()["access"]["role"] == "viewer"


def test_an_admins_list_of_a_persons_meetings_says_nothing_of_what_they_are(server, env):
    server.sync(ADA)
    env.wait_jobs()
    r = server.ui(BOSS, "GET", f"/admin/accounts/{key(ADA)}/sessions")
    assert r.status_code == 200
    (one,) = r.json()["sessions"]
    assert set(one) == {"space", "id", "startedAt", "durationMs"} and (one["space"], one["id"], one["startedAt"]) == (key(ADA), SID, T0)
    assert "Mitochondria" not in r.text
    assert server.ui(BOB, "GET", f"/admin/accounts/{key(ADA)}/sessions").status_code == 403
    assert server.ui(BOSS, "GET", f"/admin/accounts/{NOWHERE}/sessions").status_code == 404
    assert server.ui(ADA, "GET", f"/sessions/{SID}").json()["adminOpens"] == []  # a list is no opening


# ---------------------------------------------------------------------------------------------
# What a shared meeting's answer leaves out, and its pictures


def test_a_shared_meetings_answer_has_nothing_that_is_its_owners_alone(server, env):
    voices = recording(server, ADA, SID, [(45, LOW), (5, HIGH)])
    assert server.ui(ADA, "PUT", f"/sessions/{SID}/voices/{voices[LOW]}", json={"name": "Grace Hopper", "remember": True}).status_code == 200
    other = recording(server, ADA, "a2a2a2a2a2a2", [(10, HIGH)], title="Another")
    assert server.ui(ADA, "PUT", f"/sessions/a2a2a2a2a2a2/voices/{other[HIGH]}", json={"name": "Edsger Dijkstra"}).status_code == 200
    env.wait_jobs()
    (hers,) = server.ui(ADA, "GET", "/people").json()["people"]
    # What matching against her voice library found (naming.py's shape): Grace Hopper's voice,
    # well ahead of the next, and a voice that may be Alan Turing's, a suggestion. Its reasons
    # name the people of her library it was set against.
    lib = server.space(ADA).app.library
    lib.set_evidence(SID, "r1", "voiceprint", {"voices": {
        str(voices[LOW]): {"seconds": 45.0, "matches": [{"name": "Grace Hopper", "person": hers["id"], "score": 0.9, "pieces": [0.9] * 4},
                                                        {"name": "Barbara Liskov", "person": "p-liskov", "score": 0.3}]},
        str(voices[HIGH]): {"seconds": 35.0, "matches": [{"name": "Alan Turing", "person": "p-turing", "score": 0.6}]}}},
        turns=turns_key(lib.get(SID).recording("r1")))
    share(server, ADA, SID, person(BOB))
    mine = server.ui(ADA, "GET", f"/sessions/{SID}").json()
    assert "Edsger Dijkstra" in mine["who"]["people"] and mine["who"]["library"]
    assert [c["name"] for c in mine["who"]["voices"][str(voices[HIGH])]["suggestions"]] == ["Alan Turing"]
    assert mine["summary"]["people"]["toConfirm"] == 1 and "Barbara Liskov" in json.dumps(mine["who"])
    d = shared(server, BOB, ADA).json()
    assert d["folder"] is None and d["who"]["library"] == [] and d["who"]["voiceLibrary"] is False
    assert d["who"]["people"] == ["Grace Hopper"]  # the names of this meeting, none of her others'
    for name in ("Edsger Dijkstra", "Alan Turing", "Barbara Liskov", "p-turing", hers["id"]):
        assert name not in json.dumps(d), name
    low = d["who"]["voices"][str(voices[LOW])]
    assert low["name"] == "Grace Hopper" and (low["person"], low["remembered"], low["keep"]) == (None, False, None)
    assert all(v["suggestions"] == [] and all(c["source"] != "voiceprint" for c in v["evidence"]) for v in d["who"]["voices"].values())
    assert d["summary"]["people"]["toConfirm"] == 0
    assert d["summary"]["streams"] == [] and d["session"] == mine["session"] and d["recap"] == mine["recap"]
    # (Who spoke how much is the server's admins' alone, its owner's no more than Bob's: test_figures_for_admins.py.)
    assert "statistics" not in d and "statistics" not in mine


def test_a_shared_meetings_pictures_are_on_the_shared_routes(server, env, tmp_path_factory):
    from slide_standins import StandInFinder, StandInWords, presentation
    from test_slides_app import FOUND, SHOWN, WORDS

    env.app.finder, env.app.read_slide = StandInFinder(FOUND), StandInWords(WORDS)
    talk = presentation(tmp_path_factory.mktemp("talk") / "Planning review.mp4", SHOWN)
    r = server.ui(ADA, "POST", "/import/media?name=Planning%20review.mp4", content=talk.read_bytes())
    assert r.status_code == 201
    env.wait_jobs()
    sid = r.json()["id"]
    share(server, ADA, sid, person(BOB))
    d = shared(server, BOB, ADA, sid=sid).json()
    rid = d["session"]["recordings"][0]["id"]
    items = d["slides"][rid]["items"]
    assert items and "/ui/api/sessions/" not in json.dumps({k: v for k, v in d.items() if k != "session"})
    there = f"/ui/api/shared/{key(ADA)}/{sid}/"
    frame = f"{there}screen/{rid}/frame?t=5000&w=88"
    for url in (items[0]["url"], items[0]["thumb"], frame):
        assert url.startswith(there)
        r = server.client.get(url, headers={"X-Forwarded-Access-Token": token(**BOB)})
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.headers["cache-control"] == "no-store"
        theirs = server.client.get(url, headers={"X-Forwarded-Access-Token": token(**GRACE)})
        nobodys = server.client.get(url.replace(sid, NOBODYS), headers={"X-Forwarded-Access-Token": token(**GRACE)})
        assert theirs.status_code == 404 and same(theirs, nobodys, sid)
    # The words on its slides are found in Bob's search, as his own meetings' are.
    hits = server.ui(BOB, "GET", "/search?q=budget").json()["hits"]
    assert [h["kind"] for h in hits] == ["slide"] and all((h["sessionId"], h["shared"]["space"]) == (sid, key(ADA)) for h in hits)
    assert server.ui(GRACE, "GET", "/search?q=budget").json()["hits"] == []


# ---------------------------------------------------------------------------------------------
# Search, agents, the phone


def test_the_search_finds_what_is_shared_and_says_so(server, env):
    server.sync(ADA)
    server.sync(BOB, sid="b0b0b0b0b0b0", title="Bob's mitochondria")
    env.wait_jobs()
    assert {h["sessionId"] for h in server.ui(BOB, "GET", "/search?q=mitochondria").json()["hits"]} == {"b0b0b0b0b0b0"}
    share(server, ADA, SID, person(BOB))
    hits = server.ui(BOB, "GET", "/search?q=mitochondria").json()["hits"]
    assert {h["sessionId"] for h in hits if "shared" not in h} == {"b0b0b0b0b0b0"}
    theirs = [h for h in hits if "shared" in h]
    assert theirs and {h["sessionId"] for h in theirs} == {SID}
    assert theirs[0]["shared"] == {"space": key(ADA), "role": "viewer", "via": "person", "owner": {"username": "ada", "name": "Ada Example"}}
    # Hers is hers alone: Bob's meeting isn't shared with her.
    assert all("shared" not in h for h in server.ui(ADA, "GET", "/search?q=mitochondria").json()["hits"])
    assert {h["sessionId"] for h in server.ui(ADA, "GET", "/search?q=mitochondria").json()["hits"]} == {SID}
    assert found(server.ui(GRACE, "GET", "/search?q=mitochondria").json()) == found(server.ui(GRACE, "GET", "/search?q=zzzz").json())


def test_an_agent_reads_what_is_shared_with_its_owner_and_changes_none_of_it(server, env):
    server.sync(ADA)
    server.sync(BOB, title="Bob's own", notes=[])  # of the same id as hers, in his space, and with no word of hers
    env.wait_jobs()
    # Her meeting's recap, with an action item in it (recap.py's shape, written as its job would).
    server.spaces.get(key(ADA)).app.library.set_recap(SID, {"version": 1, "text": "What was said.", "basis": "-", "actions": [
        {"id": "a1", "task": "Send the draft", "owners": [], "status": "checked", "quote": "I'll send the draft"}]})
    bob = server.ui(BOB, "POST", "/agents/token").json()["token"]
    assert [m["id"] for m in server.tool(bob, "list_meetings")["structuredContent"]["meetings"]] == [SID]
    assert server.tool(bob, "list_action_items")["structuredContent"]["actionItems"] == []
    share(server, ADA, SID, person(BOB, "editor"))
    meeting = f"{key(ADA)}/{SID}"
    meetings = {m["id"]: m for m in server.tool(bob, "list_meetings")["structuredContent"]["meetings"]}
    assert set(meetings) == {SID, meeting} and meetings[meeting]["shared"] == {"owner": "Ada Example", "role": "editor"}
    assert "shared" not in meetings[SID] and meetings[meeting]["title"] == "Mitochondria standup"
    got = server.tool(bob, "get_meeting", meeting=meeting)["structuredContent"]
    assert (got["id"], got["title"], got["shared"]) == (meeting, "Mitochondria standup", {"owner": "Ada Example", "role": "editor"})
    assert server.tool(bob, "get_transcript", meeting=meeting)["isError"] is False
    hits = server.tool(bob, "search", query="mitochondria")["structuredContent"]["hits"]
    assert hits and {h["meeting"] for h in hits} == {meeting}
    assert all(h["shared"] == {"owner": "Ada Example", "role": "editor"} for h in hits)
    items = server.tool(bob, "list_action_items")["structuredContent"]["actionItems"]
    assert [(i["meeting"], i["task"], i["shared"]) for i in items] == [(meeting, "Send the draft", {"owner": "Ada Example", "role": "editor"})]
    assert items[0]["url"].endswith(f"/#/shared/{meeting}")
    for which, arguments in [("rename_meeting", {"title": "Bob's now"}), ("transcribe", {}), ("summarize", {}), ("tell_voices_apart", {}),
                             ("name_speaker", {"speaker": 1, "name": "Bob"}), ("mark_action_item", {"item": "a1"})]:
        r = server.tool(bob, which, meeting=meeting, **arguments)
        assert r["isError"] is True and "shared with you to read" in r["content"][0]["text"], (which, r)
    hers = server.ui(ADA, "GET", f"/sessions/{SID}").json()
    assert hers["session"]["title"] == "Mitochondria standup" and not hers["recap"]["actions"][0]["done"]
    assert server.ui(BOB, "GET", f"/sessions/{SID}").json()["session"]["title"] == "Bob's own"
    # Taken back: the agent can't tell it from one that was never there.
    share(server, ADA, SID)
    assert [m["id"] for m in server.tool(bob, "list_meetings")["structuredContent"]["meetings"]] == [SID]
    assert server.tool(bob, "list_action_items")["structuredContent"]["actionItems"] == []
    theirs, nobodys = (server.tool(bob, "get_meeting", meeting=f"{key(ADA)}/{sid}") for sid in (SID, NOBODYS))
    assert theirs["isError"] is True and json.dumps(theirs).replace(SID, NOBODYS) == json.dumps(nobodys)


def test_an_agent_with_its_agent_token_sees_what_is_shared_with_its_owner_by_name(server, env):
    # The agent token is no provider's token and names no group, and with teams off nothing says
    # which groups its owner is in: a group share reaches the agents of those in the group that
    # come with a token of theirs from the provider.
    server.sync(ADA)
    env.wait_jobs()
    share(server, member(ADA, RESEARCH), SID, group(RESEARCH))
    agent = server.ui(member(BOB, RESEARCH), "POST", "/agents/token").json()["token"]
    assert server.tool(agent, "list_meetings")["structuredContent"]["meetings"] == []
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_meetings", "arguments": {}}}
    r = server.client.post("/mcp", headers={"Authorization": f"Bearer {token(**member(BOB, RESEARCH))}"}, json=call)
    assert [m["id"] for m in r.json()["result"]["structuredContent"]["meetings"]] == [f"{key(ADA)}/{SID}"]


def test_with_teams_on_an_agent_with_its_agent_token_has_the_groups_its_owner_is_in_now(env, monkeypatch):
    # The teams' own module (teams.py) asks the provider which groups somebody is in now; where it
    # can't say (None, or it fails), the agent has what is shared with its owner by name alone.
    # Its answer is stood in for here (test_keycloak_teams.py tests the module's own).
    from audiocool_desktop import teams as teams_module

    now: dict = {BOB["sub"]: [USERS, RESEARCH + "/ml"]}
    asked = []

    def current_groups(teams, subject):
        asked.append((teams, subject))
        if now.get(subject) == "down":
            raise ConnectionError("the provider can't be reached")
        return now.get(subject)

    monkeypatch.setattr(teams_module, "current_groups", current_groups)
    teams = TeamsOn()
    server = Server(env, teams=teams)
    try:
        server.sync(ADA)
        env.wait_jobs()
        share(server, member(ADA, RESEARCH), SID, group(RESEARCH))
        agent = server.ui(BOB, "POST", "/agents/token").json()["token"]  # (his browser's token names no team)
        meeting = f"{key(ADA)}/{SID}"

        def meetings():
            return [m["id"] for m in server.tool(agent, "list_meetings")["structuredContent"]["meetings"]]

        assert meetings() == [meeting]
        assert server.tool(agent, "get_meeting", meeting=meeting)["structuredContent"]["shared"] == {"owner": "Ada Example", "role": "viewer"}
        assert asked and set(asked) == {(teams, BOB["sub"])}
        # He has left the group, so his agent has too; and where the provider can't say, or fails
        # to, no group share reaches it.
        for then in ([USERS], None, "down"):
            now[BOB["sub"]] = then
            assert meetings() == [], then
            r = server.tool(agent, "get_meeting", meeting=meeting)
            assert r["isError"] is True and "no meeting" in r["content"][0]["text"], then
        # What is shared with him by name is his agent's whatever the provider says.
        share(server, ADA, SID, person(BOB))
        assert meetings() == [meeting]
        # A provider's token keeps its own groups: nothing is asked for it.
        asked.clear()
        share(server, member(ADA, RESEARCH), SID, group(RESEARCH))
        call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_meetings", "arguments": {}}}
        r = server.client.post("/mcp", headers={"Authorization": f"Bearer {token(**member(BOB, RESEARCH))}"}, json=call)
        assert [m["id"] for m in r.json()["result"]["structuredContent"]["meetings"]] == [meeting] and asked == []
    finally:
        server.close()


def test_the_phone_has_its_owners_own_meetings_alone(server, env):
    server.sync(ADA)
    env.wait_jobs()
    share(server, ADA, SID, person(BOB, "editor"))
    assert server.phone(BOB, "GET", "/sessions").json() == {"sessions": []}
    theirs, nobodys = server.phone(BOB, "GET", f"/sessions/{SID}"), server.phone(BOB, "GET", f"/sessions/{NOBODYS}")
    assert theirs.status_code == 404 and same(theirs, nobodys)
    assert server.phone(BOB, "GET", f"/shared/{key(ADA)}/{SID}").status_code == 404
    # A phone's code on the web UI's shared routes lets nobody in.
    r = server.client.get(f"/ui/api/shared/{key(ADA)}/{SID}", headers={"Authorization": f"Bearer {server.code(BOB)}"})
    assert r.status_code == 401


# ---------------------------------------------------------------------------------------------
# Groups, the index, restarts, and the single-user app


def test_the_page_is_told_the_persons_groups(server):
    # With teams off, every group the token names, none of them a team; the deployment's users
    # group (everybody with a login) and its admins group are marked as such.
    groups = server.ui(member(ADA, RESEARCH, "/staff"), "GET", "/settings").json()["signedIn"]["groups"]
    assert groups == [{"path": USERS, "name": "audiocool-users", "team": False, "owner": False, "users": True, "admins": False},
                      {"path": RESEARCH, "name": "research", "team": False, "owner": False, "users": False, "admins": False},
                      {"path": "/staff", "name": "staff", "team": False, "owner": False, "users": False, "admins": False}]
    assert server.ui(member(ADA, RESEARCH), "GET", "/info").json()["signedIn"]["groups"][1]["path"] == RESEARCH
    boss = server.ui(member(BOSS, USERS), "GET", "/info").json()["signedIn"]["groups"]
    assert [(g["path"], g["users"], g["admins"]) for g in boss] == [(ADMINS, False, True), (USERS, True, False)]


def test_which_groups_are_teams_is_the_teams_modules_to_say(env, monkeypatch):
    # teams.py (the Keycloak teams' own module) says, given the server's teams. Its answer is
    # stood in for here (test_keycloak_teams.py tests the module's own).
    from audiocool_desktop import teams as teams_module

    asked = []

    def shown_groups(identity, teams):
        asked.append((identity.username, teams))
        return [{"path": g, "name": g.rsplit("/", 1)[-1], "team": g.startswith("/audiocool-teams/"), "owner": g == RESEARCH} for g in identity.groups]

    monkeypatch.setattr(teams_module, "shown_groups", shown_groups)
    teams = object()
    server = Server(env, teams=teams)
    try:
        groups = server.ui(member(ADA, RESEARCH), "GET", "/settings").json()["signedIn"]["groups"]
        assert [(g["path"], g["team"], g["owner"]) for g in groups] == [(USERS, False, False), (RESEARCH, True, True)]
        assert asked == [("ada", teams)]
    finally:
        server.close()


def test_a_team_owner_shares_with_their_team_and_nobody_with_every_team(env):
    server = Server(env, teams=TeamsOn())
    try:
        server.sync(ADA)
        # In the team's owners group alone, she is shown the team, hers to share with; and the
        # owners group itself, which her token names.
        owner = member(ADA, RESEARCH + "/owners")
        groups = server.ui(owner, "GET", "/settings").json()["signedIn"]["groups"]
        assert [(g["path"], g["team"], g["owner"]) for g in groups] == [(USERS, False, False), (RESEARCH, True, True)]
        kept = share(server, owner, SID, group(RESEARCH, "editor"), group(RESEARCH + "/owners"))
        assert [s["path"] for s in kept] == [RESEARCH, RESEARCH + "/owners"]
        assert shared(server, member(BOB, RESEARCH), ADA).json()["access"]["role"] == "editor"
        # The teams' parent holds every team: never shared with, whoever's token names it.
        everybody = member(ADA, "/audiocool-teams", RESEARCH + "/owners")
        for path in ("/audiocool-teams", "/audiocool-teams/"):
            r = server.ui(everybody, "PUT", f"/sessions/{SID}/sharing", json={"shares": [*kept, group(path)]})
            assert r.status_code == 400 and "every team" in r.json()["error"], path
            r = shared(server, member(BOSS, "/audiocool-teams"), ADA, rest="/sharing", method="PUT", json={"shares": [group(path)]})
            assert r.status_code == 400 and "every team" in r.json()["error"], path
        # Nor a team she isn't in.
        for path in ("/audiocool-teams/design", RESEARCH + "-old"):
            r = server.ui(owner, "PUT", f"/sessions/{SID}/sharing", json={"shares": [group(path)]})
            assert r.status_code == 400 and "isn't one of your groups" in r.json()["error"], path
        assert [s["path"] for s in server.ui(ADA, "GET", f"/sessions/{SID}/sharing").json()["shares"]] == [RESEARCH, RESEARCH + "/owners"]
    finally:
        server.close()


def test_with_teams_on_the_teams_routes_have_the_spaces(env, monkeypatch):
    # (So that a team that is deleted, or made under the name of one that is gone, has the shares
    # with it taken away: Spaces.drop_group_shares, below.)
    from audiocool_desktop import teams as teams_module

    given = []
    monkeypatch.setattr(teams_module, "routes", lambda api, teams, spaces=None: given.append((teams, spaces)))
    teams = TeamsOn()
    server = Server(env, teams=teams)
    try:
        assert given == [(teams, server.spaces)]
    finally:
        server.close()


def test_a_team_that_is_gone_takes_its_shares_with_it(server, env, monkeypatch):
    design, bobs = "/audiocool-teams/design", "b0b0b0b0b0b0"
    ada = member(ADA, RESEARCH, RESEARCH + "/owners", RESEARCH + "/ml", RESEARCH + "-old", design)
    bob = member(BOB, RESEARCH, design)
    server.sync(ADA)
    server.sync(BOB, sid=bobs, title="Bob's")
    env.wait_jobs()
    share(server, ada, SID, group(RESEARCH), group(RESEARCH + "/owners", "editor"), group(RESEARCH + "/ml"), group(RESEARCH + "-old"),
          group(design), person(BOB))
    share(server, bob, bobs, group(RESEARCH, "editor"), group(design))

    def shares(who: dict, sid: str) -> list[str]:
        return [s.get("path") or s["subject"] for s in json.loads((server.space(who).app.library.get(sid).folder / SIDECAR).read_text())
                .get("sharing", {}).get("shares", [])]

    # The research team is deleted (or made again under its name): its shares, and those with the
    # groups under it, go from every meeting; the rest stay.
    assert server.spaces.drop_group_shares(RESEARCH) == 4
    assert shares(ADA, SID) == [RESEARCH + "-old", design, BOB["sub"]] and shares(BOB, bobs) == [design]
    assert server.ui(ADA, "GET", f"/sessions/{SID}/sharing").json()["shares"][0]["path"] == RESEARCH + "-old"
    # Whoever is in a research team made again is let in to nothing it had.
    newcomer = member(GRACE, RESEARCH, RESEARCH + "/owners", RESEARCH + "/ml")
    assert listed(server, newcomer) == []
    for owner, sid in ((ADA, SID), (BOB, bobs)):
        theirs, nobodys = shared(server, newcomer, owner, sid=sid), shared(server, newcomer, owner, sid=NOBODYS)
        assert theirs.status_code == 404 and same(theirs, nobodys, sid)
    assert server.spaces.shares.candidates(GRACE["sub"], [RESEARCH + "/ml"]) == set()
    assert server.spaces.drop_group_shares(RESEARCH) == 0 and server.spaces.drop_group_shares("research") == 0
    # Where one meeting's sidecar can't be written, the others' go all the same, and it says so.
    def full(*args, **kw):
        raise OSError("No space left on device")

    monkeypatch.setattr(server.space(ADA).app.library, "drop_group_shares", full)
    with pytest.raises(RuntimeError, match="couldn't be taken away from 1 meeting"):
        server.spaces.drop_group_shares(design)
    assert shares(BOB, bobs) == [] and design in shares(ADA, SID)


def test_a_title_and_a_lines_words_are_kept_to_a_length(server, env):
    recording(server, ADA, SID, [(45, LOW), (5, HIGH)])
    share(server, ADA, SID, person(GRACE, "editor"))
    for ask in (lambda method, rest, **kw: server.ui(ADA, method, f"/sessions/{SID}{rest}", **kw),
                lambda method, rest, **kw: shared(server, GRACE, ADA, rest=rest, method=method, **kw)):
        r = ask("PATCH", "", json={"title": "x" * 201})
        assert r.status_code == 400 and "200 characters" in r.json()["error"]
        r = ask("PATCH", "/recordings/r1/transcript/0", json={"text": "y" * 5001})
        assert r.status_code == 400 and "5000 characters" in r.json()["error"]
    assert server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]["title"] == "Standup"
    assert server.ui(ADA, "PATCH", f"/sessions/{SID}", json={"title": "x" * 200}).json()["session"]["title"] == "x" * 200
    r = shared(server, GRACE, ADA, rest="/recordings/r1/transcript/0", method="PATCH", json={"text": "y" * 5000})
    assert r.status_code == 200 and r.json()["segment"]["t"] == "y" * 5000
    # (A line longer already, as a model or the phone wrote it, may be corrected and stay as long.)
    lib = server.space(ADA).app.library
    lines = [{"s": 0, "e": 45000, "t": "z" * 6000}, {"s": 45000, "e": 50000, "t": "600 hertz"}]
    lib.set_transcript(SID, "r1", lines, model="talkers", model_name="Talkers", line_voices=[0, 1])
    r = server.ui(ADA, "PATCH", f"/sessions/{SID}/recordings/r1/transcript/0", json={"text": "Z" * 6000})
    assert r.status_code == 200 and r.json()["segment"]["t"] == "Z" * 6000


def test_the_index_finds_a_persons_and_their_groups_shares():
    index = sharing.ShareIndex()
    made = {"by": "x", "at": "2026-12-18T18:00:00Z"}
    index.update("ua", "s1", {"sharing": {"shares": [{"kind": "person", "subject": "bob", "role": "viewer", **made}]}})
    index.update("ua", "s2", {"sharing": {"shares": [{"kind": "group", "path": "/t/research", "role": "editor", **made},
                                                     {"kind": "group", "path": "nope", "role": "editor"},
                                                     {"kind": "person", "subject": "carol", "role": "owner"}]}})
    index.update("ub", "s1", {"sharing": {"shares": [{"kind": "group", "path": "/t", "role": "viewer", **made}]}})
    assert index.candidates("bob", ()) == {("ua", "s1")}
    assert index.candidates("dan", ["/t/research/ml"]) == {("ua", "s2"), ("ub", "s1")}
    assert index.candidates("dan", ["/t/research-old", "/x"]) == {("ub", "s1")}  # under /t, not /t/research
    assert index.candidates("dan", ["/tx", "research", "/x"]) == set()
    assert index.candidates("carol", ()) == set()  # a share that isn't well formed counts for nothing
    index.update("ua", "s2", None)
    assert index.candidates("dan", ["/t/research"]) == {("ub", "s1")} and len(index) == 2
    shares = sharing.shares_of({"sharing": {"shares": [{"kind": "group", "path": "/t", "role": "viewer"},
                                                       {"kind": "person", "subject": "dan", "role": "editor"}]}})
    assert sharing.role_of(shares, "dan", ["/t/x"]) == ("editor", "person")
    assert sharing.role_of(shares, "eve", ["/t/x"]) == ("viewer", "/t")
    assert sharing.role_of(shares, "eve", ["/tx"]) is None


def test_what_is_shared_is_found_again_after_a_restart(tmp_path):
    env = Env(tmp_path)
    server = Server(env)
    try:
        server.sync(ADA)
        server.sync(BOB, sid="b0b0b0b0b0b0")
        env.wait_jobs()
        share(server, ADA, SID, person(BOB))
        share(server, BOB, "b0b0b0b0b0b0", person(ADA, "editor"))
    finally:
        server.close()
        env.close()
    env.open()
    server = Server(env)
    try:
        assert len(server.spaces.shares) == 2
        assert [s["id"] for s in listed(server, BOB)] == [SID] and [s["role"] for s in listed(server, ADA)] == ["editor"]
    finally:
        server.close()
        env.close()


def test_without_sign_in_there_is_no_sharing(env):
    env.sync_with_audio()
    env.wait_jobs()
    for method, path, kw in (("GET", "/shared", {}), ("GET", f"/sessions/{SID}/sharing", {}), ("PUT", f"/sessions/{SID}/sharing", {"json": {"shares": []}}),
                             ("GET", f"/shared/u{'0' * 32}/{SID}", {})):
        assert env.ui(method, path, **kw).status_code == 404, path
    d = env.ui("GET", f"/sessions/{SID}").json()
    assert "access" not in d and "adminOpens" not in d and env.ui("GET", "/settings").json()["signedIn"] is None
    # What a page sends of sharing is taken for nothing, as anything else it doesn't know.
    made = env.ui("POST", "/streams", json={"sampleRate": 16000, "channels": 1, "sharing": {"shares": [group(RESEARCH)]}})
    assert made.status_code == 201
    env.ui("POST", f"/streams/{made.json()['id']}/end")
    r = env.ui("POST", "/import/media?name=talk.m4a&sharing=nonsense", content=aac_bytes(env.tmp, 1.0))
    assert r.status_code == 201
    env.wait_jobs()
    for entry in env.app.library.entries():
        assert "sharing" not in json.loads((entry.folder / SIDECAR).read_text())
    assert [h["sessionId"] for h in env.ui("GET", f"/sessions/{SID}/search?q=mitochondria").json()["hits"]] == [SID]


def test_a_sessions_own_search_finds_in_it_alone(server, env):
    server.sync(ADA)
    server.sync(ADA, sid="0e0e0e0e0e0e", title="Mitochondria again")
    env.wait_jobs()
    hits = server.ui(ADA, "GET", f"/sessions/{SID}/search?q=mitochondria").json()["hits"]
    assert hits and {h["sessionId"] for h in hits} == {SID}
    theirs, nobodys = server.ui(BOB, "GET", f"/sessions/{SID}/search?q=x"), server.ui(BOB, "GET", f"/sessions/{NOBODYS}/search?q=x")
    assert theirs.status_code == 404 and same(theirs, nobodys)


@pytest.mark.parametrize("rest", ["", "/x/y", "/../../sessions/" + SID])
def test_odd_shared_addresses_are_answered_as_nothing_there(server, env, rest):
    server.sync(ADA)
    share(server, ADA, SID, person(BOB))
    r = server.ui(BOB, "GET", f"/shared/{key(ADA)}{rest}")
    assert r.status_code in (400, 404)
    assert r.status_code == 404 or r.json() == {"error": "invalid session id"}
