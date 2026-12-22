"""Teams' libraries (spaces.py, sharing.py, server.py): a team's meetings are kept in a library of
its own, a space keyed by the issuer and the team's group id, which is nobody's: no pairing code
or agent token reaches it, and an admin's list of people hasn't got it. The team's members, by
the groups their token names, open and edit its meetings; its owners and the server's admins also
delete them, move them out and share them beyond the team. Meetings are moved in and out many at
a time, shared and unshared many at a time, and recorded or uploaded straight into a team, where
the voice library of whoever added one names it until its first jobs are done; nothing of
anybody's voice library goes with a meeting into a team or out of one. A team whose library has
meetings isn't deleted, and a realm's rename moves the teams' libraries too. The teams are a
stand-in (TeamsHere) or test_keycloak_teams.py's Keycloak; the people and groups are invented."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pytest
from fastapi import FastAPI

from audiocool_desktop import audio, channels, naming
from audiocool_desktop import library as library_module
from audiocool_desktop import sessionfmt
from audiocool_desktop.app import App
from audiocool_desktop import teams as teams_module
from audiocool_desktop.auth import in_group
from audiocool_desktop.library import SIDECAR, Library, MovedRefused
from audiocool_desktop.spaces import SPACES, Spaces, reissue, space_key, team_key
from conftest import T0, Env, aac_bytes, pcm, phone_session, tone
from test_auth import ISSUER, USERS
from test_keycloak_teams import PARENT, kc, made, secret_file, t, team_of, who  # noqa: F401 (kc, secret_file and t are fixtures)
from test_sharing import GRACE, RESEARCH, TeamsOn, group, key, listed, member, person, share, shared, zipped
from test_spaces import ADA, BOB, BOSS, HIGH, LOW, NOBODYS, SID, Server, recording, same

RESEARCH_ID, DESIGN_ID = "3f2a6c1e-8b4d-4e7a-9c5b-1d2e3f4a5b6c", "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d"
DESIGN = "/audiocool-teams/design"
TKEY, DKEY = team_key(ISSUER, RESEARCH_ID), team_key(ISSUER, DESIGN_ID)
SECOND, BOBS = "a2a2a2a2a2a2", "b0b0b0b0b0b0"
# Ada owns the research team, Bob is on it, Carol owns it too; Grace is on no team; Boss is an
# admin on none.
OWNER, MEMBER = member(ADA, RESEARCH, RESEARCH + "/owners"), member(BOB, RESEARCH)
CAROL = {"sub": "5f0c2e8a-7d1b-4c3a-9e6f-2b4d6a8c0e1f", "preferred_username": "carol", "name": "Carol Example"}
CO_OWNER = member(CAROL, RESEARCH, RESEARCH + "/owners")


class TeamsHere(TeamsOn):
    """The server's teams (teams.Teams), for what the teams' libraries ask of them besides
    sharing's: which team an id is now (lookup) and which teams somebody is on (teams_of), from
    the teams kept here, and which groups a person is in now (current_groups, for their agent).
    ``down``: Keycloak can't be asked."""

    def __init__(self):
        super().__init__()
        self.teams = {RESEARCH_ID: teams_module.Team(RESEARCH_ID, "research", RESEARCH),
                      DESIGN_ID: teams_module.Team(DESIGN_ID, "design", DESIGN)}
        self.down = False
        self.groups: dict[str, list[str]] = {}

    def lookup(self, team_id):
        if self.down:
            raise teams_module.Unavailable(teams_module.UNAVAILABLE)
        return self.teams.get(team_id)

    def teams_of(self, identity):
        if self.down:
            raise teams_module.Unavailable(teams_module.UNAVAILABLE)
        return [team for team in self.teams.values() if in_group(identity.groups, team.path)]

    def current_groups(self, subject):
        return self.groups.get(subject)


@pytest.fixture
def here():
    return TeamsHere()


@pytest.fixture
def server(env, here):
    s = Server(env, teams=here)
    yield s
    s.close()


def moved(server: Server, by: dict, *meetings, to: dict, status: int = 200) -> dict:
    """POST /ui/api/move: each meeting a session id of the mover's own, or (space, id)."""
    asked = [{"id": m} if isinstance(m, str) else {"space": m[0], "id": m[1]} for m in meetings]
    r = server.ui(by, "POST", "/move", json={"meetings": asked, "to": to})
    assert r.status_code == status, r.text
    return r.json()


def into(team_id: str = RESEARCH_ID) -> dict:
    return {"team": team_id}


def libraries(server: Server, who: dict) -> list[dict]:
    r = server.ui(who, "GET", "/team-libraries")
    assert r.status_code == 200, r.text
    return r.json()["teams"]


def sidecar(server: Server, space_key_: str, sid: str = SID) -> dict:
    return json.loads((server.spaces.get(space_key_).app.library.get(sid).folder / SIDECAR).read_text())


def jobs_of(env: Env, sid: str) -> list[tuple[str, str]]:
    """The owner and the status of every job of a session id, in the queue's own database."""
    con = sqlite3.connect(str(env.home / "jobs.db"))
    try:
        return [tuple(row) for row in con.execute("SELECT owner, status FROM jobs WHERE session_id=? ORDER BY seq", (sid,))]
    finally:
        con.close()


def tones(server: Server, name: str, parts: list[tuple[float, float]]) -> bytes:
    """An .m4a of tones one after another, ``(seconds, pitch)`` (the stand-in voiceprints hear pitch)."""
    path = server.env.tmp / name
    audio.encode_aac(np.concatenate([tone(seconds, pitch) for seconds, pitch in parts]), path)
    return path.read_bytes()


# ---------------------------------------------------------------------------------------------
# The library of a team


def test_a_meeting_moved_into_a_team_is_the_teams_in_a_library_of_its_own_that_nobody_signs_in_as(tmp_path):
    env, here = Env(tmp_path), TeamsHere()
    server = Server(env, teams=here)
    try:
        server.sync(ADA)
        env.wait_jobs()
        finished = jobs_of(env, SID)
        assert finished and {owner for owner, _ in finished} == {key(ADA)}
        answer = moved(server, OWNER, SID, to=into())
        assert answer == {"to": {"space": TKEY, "team": {"id": RESEARCH_ID, "name": "research", "path": RESEARCH}},
                          "results": [{"space": key(ADA), "id": SID, "ok": True, "moved": {"space": TKEY, "id": SID}}]}
        team = server.spaces.get(TKEY)
        assert TKEY.startswith("t") and len(TKEY) == 33 and team.home == env.home / SPACES / TKEY
        assert team.app.library.get(SID).folder.parent == env.library / SPACES / TKEY
        profile = json.loads((team.home / "space.json").read_text())
        assert {k: profile[k] for k in ("kind", "team")} == {"kind": "team", "team": {"id": RESEARCH_ID, "path": RESEARCH, "name": "research"}}
        assert "subject" not in profile and "username" not in profile
        # It is no longer hers: gone from her list, her page, her phone.
        assert server.ui(ADA, "GET", "/sessions").json()["sessions"] == []
        assert server.ui(ADA, "GET", f"/sessions/{SID}").status_code == 404
        assert server.phone(ADA, "GET", "/sessions").json()["sessions"] == []
        # Its finished jobs went with it, and who put it there and when is kept.
        assert jobs_of(env, SID) == [(TKEY, status) for _, status in finished]
        record = sidecar(server, TKEY)["team"]
        assert record["addedBy"] == {"subject": ADA["sub"], "username": "ada", "name": "Ada Example"} and record["addedAt"] > T0
        assert sidecar(server, TKEY)["owner"] == {"issuer": ISSUER, "team": RESEARCH_ID}
        page = shared(server, MEMBER, TKEY).json()
        assert page["addedBy"] == {"username": "ada", "name": "Ada Example"} and page["addedAt"] == record["addedAt"]
        # No code or token is anybody's way in to it: it has no identity, and is nobody's account.
        assert server.spaces.by_pairing_code(team.config.token) is None
        assert server.phone(team.config.token, "GET", "/sessions").status_code == 401
        team.config.make_agent_token()
        assert server.spaces.by_agent_token(team.config.agent_token) is None
        assert server.rpc(team.config.agent_token, "tools/list").status_code == 401
        with pytest.raises(ValueError):
            team.identity("phone")
        assert TKEY not in {s.key for s in server.spaces.people()} and server.spaces.known(ISSUER, RESEARCH_ID) is None
        accounts = server.ui(BOSS, "GET", "/admin/accounts").json()
        assert TKEY not in {a["key"] for a in accounts["accounts"]}
        assert accounts["teams"] == [{"key": TKEY, "team": {"id": RESEARCH_ID, "name": "research", "path": RESEARCH},
                                      "createdAt": profile["createdAt"], "sessions": 1}]
        assert [s["id"] for s in server.ui(BOSS, "GET", f"/admin/accounts/{TKEY}/sessions").json()["sessions"]] == [SID]
        for method, path in (("POST", f"/admin/accounts/{TKEY}/pairing"), ("DELETE", f"/admin/accounts/{TKEY}/agents")):
            r = server.ui(BOSS, method, path)
            assert r.status_code == 404 and r.json()["error"] == "no such account", path
    finally:
        server.close()
        env.close()
    # Started again, the team's library is opened with the others.
    env.open()
    server = Server(env, teams=here)
    try:
        assert server.spaces.get(TKEY) is not None
        assert [s["id"] for s in libraries(server, MEMBER)[0]["sessions"]] == [SID]
    finally:
        server.close()
        env.close()


def test_members_edit_a_teams_meetings_and_its_owners_and_the_admins_manage_them(server, env, here):
    server.sync(ADA)
    env.wait_jobs()
    moved(server, OWNER, SID, to=into())
    rid = shared(server, MEMBER, TKEY).json()["session"]["recordings"][0]["id"]
    team = {"id": RESEARCH_ID, "name": "research", "path": RESEARCH}
    d = shared(server, MEMBER, TKEY).json()
    assert d["access"] == {"role": "member", "owner": {"username": None, "name": "research"}, "via": RESEARCH, "space": TKEY,
                           "mayEdit": True, "mayManage": False, "team": team}
    assert d["who"]["voiceLibrary"] is False and d["folder"] is None
    # A member edits it, and may have it transcribed again (in the team's library, by its own
    # voice library, which is nobody's).
    r = shared(server, MEMBER, TKEY, method="PATCH", json={"title": "Team standup"})
    assert r.status_code == 200 and r.json()["session"]["title"] == "Team standup"
    r = shared(server, MEMBER, TKEY, rest="/transcribe", method="POST")
    assert r.status_code == 200 and r.json()["jobs"], r.text
    env.wait_jobs()
    assert {owner for owner, _ in jobs_of(env, SID)} == {TKEY}
    # What only manages it is the team owners' and the admins'.
    for rest, method, kw in (("", "DELETE", {}), ("/sharing", "GET", {}), ("/sharing", "PUT", {"json": {"shares": []}})):
        r = shared(server, MEMBER, TKEY, rest=rest, method=method, **kw)
        assert r.status_code == 403 and r.json()["error"] == "only the team's owners and the server's admins can do that", (method, rest)
    # What rests on a voice library's suggestions is nobody's in a team's meeting.
    for by in (MEMBER, OWNER):
        r = shared(server, by, TKEY, rest=f"/recordings/{rid}/speakers", method="PUT", json={"lines": [0], "name": "Somebody"})
        assert r.status_code == 403 and "voice library" in r.json()["error"]
        r = shared(server, by, TKEY, rest="/voices/1000/suggestion", method="POST", json={"accept": True})
        assert r.status_code == 403 and "voice library" in r.json()["error"]
    assert shared(server, OWNER, TKEY).json()["access"]["mayManage"] is True
    assert shared(server, OWNER, TKEY, rest="/sharing").json() == {"shares": []}
    # Somebody on no team can't tell it is there; nor can a member of another team.
    for outsider in (GRACE, member(GRACE, DESIGN), member(GRACE, RESEARCH + "-old")):
        theirs, nobodys = shared(server, outsider, TKEY), shared(server, outsider, TKEY, sid=NOBODYS)
        assert theirs.status_code == 404 and same(theirs, nobodys)
    # An admin on no team opens it as an admin: written down, for the team's members to see.
    d = shared(server, BOSS, TKEY).json()
    assert (d["access"]["role"], d["access"]["team"], d["access"]["mayManage"]) == ("admin", team, True)
    assert [o["subject"] for o in shared(server, MEMBER, TKEY).json()["adminOpens"]] == [BOSS["sub"]]
    assert "adminOpens" not in shared(server, BOSS, TKEY).json()
    # The team renamed in Keycloak: its members reach it by its path there now.
    here.teams[RESEARCH_ID] = teams_module.Team(RESEARCH_ID, "lab", "/audiocool-teams/lab")
    assert shared(server, MEMBER, TKEY).status_code == 404
    d = shared(server, member(BOB, "/audiocool-teams/lab"), TKEY).json()
    assert d["access"]["owner"] == {"username": None, "name": "lab"} and d["access"]["team"]["path"] == "/audiocool-teams/lab"
    assert json.loads((server.spaces.get(TKEY).home / "space.json").read_text())["team"]["path"] == "/audiocool-teams/lab"
    # While Keycloak can't be asked, the path last known counts.
    here.down = True
    assert shared(server, member(BOB, "/audiocool-teams/lab"), TKEY).status_code == 200
    # Gone from Keycloak (deleted there): nobody on any team reaches it, an admin still does.
    here.down = False
    del here.teams[RESEARCH_ID]
    for by in (MEMBER, member(BOB, "/audiocool-teams/lab")):
        assert shared(server, by, TKEY).status_code == 404
    assert shared(server, BOSS, TKEY).json()["access"]["role"] == "admin"


def test_while_a_teams_meeting_is_being_recorded_its_recorder_and_the_admins_alone_reach_it(server, env):
    made_ = server.ui(MEMBER, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Bob's call", "team": RESEARCH_ID})
    assert made_.status_code == 201, made_.text
    stream, sid = made_.json()["id"], made_.json()["sessionId"]
    assert made_.json()["space"] == TKEY
    assert server.ui(MEMBER, "PATCH", f"/streams/{stream}?offset=0", content=pcm(1.0, sr=16000)).status_code == 200
    assert shared(server, MEMBER, TKEY, sid=sid).json()["access"]["role"] == "member"
    theirs, nobodys = shared(server, OWNER, TKEY, sid=sid), shared(server, OWNER, TKEY, sid=NOBODYS)
    assert theirs.status_code == 404 and same(theirs, nobodys, sid)
    assert [s["sessions"] for s in libraries(server, OWNER)] == [[]]
    assert shared(server, BOSS, TKEY, sid=sid).json()["access"]["role"] == "admin"
    assert server.ui(MEMBER, "POST", f"/streams/{stream}/end").status_code == 200
    env.wait_jobs()
    assert shared(server, OWNER, TKEY, sid=sid).json()["access"]["role"] == "member"


def test_a_team_made_again_under_a_gone_teams_name_reaches_nothing_of_its_library(server, env, here):
    server.sync(ADA)
    env.wait_jobs()
    moved(server, OWNER, SID, to=into())
    assert server.spaces.team_meetings(RESEARCH_ID) == 1 and server.spaces.team_meetings(DESIGN_ID) == 0
    # Research is deleted in Keycloak and made again: a group of another id at the same path,
    # before which what was shared with that path is dropped (teams.py, Teams.create).
    del here.teams[RESEARCH_ID]
    here.teams["7e6d5c4b-3a29-4180-9f8e-7d6c5b4a3928"] = teams_module.Team("7e6d5c4b-3a29-4180-9f8e-7d6c5b4a3928", "research", RESEARCH)
    server.spaces.drop_group_shares(RESEARCH)
    assert json.loads((server.spaces.get(TKEY).home / "space.json").read_text())["team"]["path"] is None
    # Its library has forgotten that path: even while Keycloak can't be asked, the new team's
    # members don't reach it, and their list is of the new team, which has no library yet.
    here.down = True
    assert shared(server, MEMBER, TKEY).status_code == 404
    here.down = False
    assert shared(server, MEMBER, TKEY).status_code == 404
    assert [(t["name"], t["space"]) for t in libraries(server, MEMBER)] == [("research", None)]
    assert shared(server, BOSS, TKEY).status_code == 200  # (an admin may still open it, to move it somewhere)


# ---------------------------------------------------------------------------------------------
# The lists


def test_each_person_is_listed_their_teams_with_their_meetings(server, env, here):
    server.sync(ADA)
    server.sync(ADA, sid=SECOND, title="Kept to herself")
    env.wait_jobs()
    share(server, ADA, SID, person(GRACE))  # shared beyond the team, before it went into it
    moved(server, OWNER, SID, to=into())
    (research,) = libraries(server, MEMBER)
    assert {k: research[k] for k in ("id", "name", "path", "space", "owner", "mayManage")} == \
        {"id": RESEARCH_ID, "name": "research", "path": RESEARCH, "space": TKEY, "owner": False, "mayManage": False}
    (one,) = research["sessions"]
    assert (one["id"], one["title"], one["space"], one["addedBy"], one["shares"], one["streams"]) == \
        (SID, "Mitochondria standup", TKEY, {"username": "ada", "name": "Ada Example"}, None, [])
    assert one["access"]["role"] == "member" and one["addedAt"] > T0 and one["durationMs"] == 2000
    # Hers: she owns research, whose shares beyond the team she is shown; and design, which has
    # no library yet, is listed with nothing in it.
    mine = {t["name"]: t for t in libraries(server, member(ADA, RESEARCH, RESEARCH + "/owners", DESIGN))}
    assert (mine["research"]["owner"], mine["research"]["mayManage"]) == (True, True)
    assert [s["subject"] for s in mine["research"]["sessions"][0]["shares"]] == [GRACE["sub"]]
    assert (mine["design"]["space"], mine["design"]["sessions"], mine["design"]["owner"]) == (None, [], False)
    assert server.spaces.get(DKEY) is None  # (listing it made nothing)
    # Her own list has her own meetings, each with whom it is shared with.
    assert [(s["id"], s["shares"]) for s in server.ui(ADA, "GET", "/sessions").json()["sessions"]] == [(SECOND, [])]
    share(server, ADA, SECOND, person(BOB, "editor"))
    (kept,) = server.ui(ADA, "GET", "/sessions").json()["sessions"][0]["shares"]
    assert (kept["subject"], kept["role"], kept["by"]) == (BOB["sub"], "editor", ADA["sub"])
    # Shared with you: a team's meetings aren't there for its members, and are for somebody it is
    # shared with beyond it, who is told which team's it is and who shared it.
    assert [s["id"] for s in listed(server, MEMBER)] == [SECOND]
    (graces,) = listed(server, GRACE)
    assert {k: graces[k] for k in ("space", "id", "owner", "role", "via", "sharedBy", "team")} == {
        "space": TKEY, "id": SID, "owner": {"username": None, "name": "research"}, "role": "viewer", "via": "person",
        "sharedBy": {"username": "ada", "name": "Ada Example"}, "team": {"id": RESEARCH_ID, "name": "research", "path": RESEARCH}}
    assert "team" not in listed(server, MEMBER)[0]
    # Their search finds in their teams' meetings too, and says whose.
    (hit,) = [h for h in server.ui(MEMBER, "GET", "/search?q=mitochondria").json()["hits"] if h["kind"] == "title"]
    assert hit["sessionId"] == SID and hit["shared"]["role"] == "member" and hit["shared"]["team"]["id"] == RESEARCH_ID
    # On no team, nothing; an admin is listed the teams they are on, no other.
    assert libraries(server, GRACE) == [] and libraries(server, BOSS) == []
    # Keycloak can't be asked: the libraries here that their token names, said to be a part.
    here.down = True
    r = server.ui(MEMBER, "GET", "/team-libraries").json()
    assert r["partial"] is True and [(t["space"], [s["id"] for s in t["sessions"]]) for t in r["teams"]] == [(TKEY, [SID])]
    assert server.ui(OWNER, "GET", "/team-libraries").json()["partial"] is True


def test_an_agent_reads_its_owners_teams_meetings_and_changes_none(server, env, here):
    server.sync(ADA)
    env.wait_jobs()
    moved(server, OWNER, SID, to=into())
    agent = server.ui(MEMBER, "POST", "/agents/token").json()["token"]
    # Its token names no group: the groups Keycloak has its owner in now.
    assert server.tool(agent, "list_meetings")["structuredContent"]["meetings"] == []
    here.groups[BOB["sub"]] = [USERS, RESEARCH]
    meeting = f"{TKEY}/{SID}"
    (found,) = server.tool(agent, "list_meetings")["structuredContent"]["meetings"]
    assert found["id"] == meeting and found["shared"] == {"owner": "research", "role": "member"}
    r = server.tool(agent, "rename_meeting", meeting=meeting, title="Bob's now")
    assert r["isError"] is True and "shared with you to read" in r["content"][0]["text"]
    assert shared(server, MEMBER, TKEY).json()["session"]["title"] == "Mitochondria standup"


def test_without_teams_there_are_no_team_routes(env):
    server = Server(env)
    try:
        server.sync(ADA)
        env.wait_jobs()
        assert server.ui(ADA, "GET", "/team-libraries").status_code == 404
        r = server.ui(ADA, "POST", "/move", json={"meetings": [{"id": SID}], "to": into()})
        assert r.status_code in (404, 405)
        r = server.ui(OWNER, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "team": RESEARCH_ID})
        assert r.status_code == 404 and r.json()["error"] == "no such team"
        # Sharing many at once is there all the same.
        r = server.ui(ADA, "POST", "/sharing", json={"meetings": [{"id": SID}], "add": person(BOB)})
        assert r.status_code == 200 and r.json()["results"][0]["ok"] is True
    finally:
        server.close()


def test_the_single_user_apps_answers_are_as_they_were(env):
    env.sync_with_audio()
    env.wait_jobs()
    assert "shares" not in env.ui("GET", "/sessions").json()["sessions"][0]
    d = env.ui("GET", f"/sessions/{SID}").json()
    assert "addedBy" not in d and "access" not in d
    for method, path in (("GET", "/team-libraries"), ("POST", "/move"), ("POST", "/sharing")):
        assert env.ui(method, path, json={}).status_code in (404, 405), path
    made_ = env.ui("POST", "/streams", json={"sampleRate": 16000, "channels": 1, "team": RESEARCH_ID})
    assert made_.status_code == 201 and "space" not in made_.json()
    env.ui("POST", f"/streams/{made_.json()['id']}/end")


# ---------------------------------------------------------------------------------------------
# Moving


def test_a_move_is_refused_meeting_by_meeting_saying_why(server, env, here, monkeypatch):
    server.sync(ADA)
    server.sync(ADA, sid=SECOND, title="Second")
    server.sync(BOB, sid=BOBS, title="Bob's")
    env.wait_jobs()
    share(server, BOB, BOBS, person(ADA, "editor"))
    moved(server, OWNER, SID, to=into())
    # (Another meeting of that id, of hers; not by her phone, which doesn't make one moved away again.)
    data, lib = aac_bytes(env.tmp, 2.0), server.space(ADA).app.library
    lib.put_session(phone_session(SID), {"recording-1.m4a": len(data)})
    (env.tmp / "again.part").write_bytes(data)
    lib.commit_audio(SID, "recording-1.m4a", env.tmp / "again.part")
    live = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Live"}).json()
    busy = server.space(ADA).app.jobs

    def active(session_id, kinds=None):
        return [{"id": "j1"}] if session_id == SECOND else []

    monkeypatch.setattr(busy, "active_for", active)
    answer = moved(server, OWNER, (key(BOB), BOBS), NOBODYS, (TKEY, SID), SECOND, live["sessionId"], SID, (TKEY, "a bad id"), to=into())
    assert answer["results"] == [
        {"space": key(BOB), "id": BOBS, "ok": False, "status": 403, "error": "only your own meetings and your teams' meetings can be moved"},
        {"space": key(ADA), "id": NOBODYS, "ok": False, "status": 404, "error": f"unknown session {NOBODYS}"},
        {"space": TKEY, "id": SID, "ok": False, "status": 400, "error": "it is in that library already"},
        {"space": key(ADA), "id": SECOND, "ok": False, "status": 409, "error": "a job of it is queued or running: move it once its jobs are done"},
        {"space": key(ADA), "id": live["sessionId"], "ok": False, "status": 409,
         "error": "it is being recorded: move it once its recording has ended"},
        {"space": key(ADA), "id": SID, "ok": False, "status": 409, "error": "that library has a meeting of that id already"},
        {"space": TKEY, "id": "a bad id", "ok": False, "status": 400, "error": "invalid session id"}]
    # A member who doesn't own the team moves none of its meetings out.
    (refused,) = moved(server, MEMBER, (TKEY, SID), to={"library": True})["results"]
    assert (refused["status"], refused["error"]) == (403, "only the team's owners and the server's admins can move its meetings")
    # Refused as a whole: a team that isn't, or isn't theirs, or that can't be asked about; a
    # body that doesn't say what to move or where.
    for to in (into("0000"), into(DESIGN_ID), into(7)):
        r = server.ui(OWNER, "POST", "/move", json={"meetings": [{"id": SECOND}], "to": to})
        assert r.status_code in (400, 404), (to, r.text)
    assert server.ui(OWNER, "POST", "/move", json={"meetings": [{"id": SECOND}], "to": into(DESIGN_ID)}).json() == {"error": "no such team"}
    for body in ({"meetings": [], "to": into()}, {"meetings": [{"id": SECOND}] * 501, "to": into()}, {"meetings": [SECOND], "to": into()},
                 {"meetings": [{"id": SECOND}]}, {"meetings": [{"id": SECOND}], "to": {"library": False}},
                 {"meetings": [{"id": SECOND}], "to": {"team": RESEARCH_ID, "library": True}}):
        assert server.ui(OWNER, "POST", "/move", json=body).status_code == 400, body
    here.down = True
    r = server.ui(OWNER, "POST", "/move", json={"meetings": [{"id": SECOND}], "to": into()})
    assert r.status_code == 503 and "try again" in r.json()["error"]
    here.down = False
    # None of that moved anything.
    assert sorted(s["id"] for s in server.ui(ADA, "GET", "/sessions").json()["sessions"]) == sorted([SID, SECOND, live["sessionId"]])
    assert [s["id"] for s in libraries(server, OWNER)[0]["sessions"]] == [SID]
    server.ui(ADA, "POST", f"/streams/{live['id']}/end")


def test_many_meetings_move_in_one_request_and_out_again_keeping_their_shares(server, env):
    server.sync(ADA)
    server.sync(ADA, sid=SECOND, title="Second")
    env.wait_jobs()
    share(server, OWNER, SID, person(GRACE), person(CAROL, "editor"), group(RESEARCH))
    answer = moved(server, OWNER, SID, SECOND, to=into())
    assert [r["ok"] for r in answer["results"]] == [True, True]
    # Grace, it was shared with beyond the team, finds it where it is now, by the index.
    assert [(s["space"], s["id"]) for s in listed(server, GRACE)] == [(TKEY, SID)]
    assert shared(server, GRACE, ADA).status_code == 404 and shared(server, GRACE, TKEY).status_code == 200
    # Carol, an owner of the team, moves one into her own Library: the share with her means
    # nothing there and goes; the others stay, and it is hers, no longer the team's.
    (out,) = moved(server, CO_OWNER, (TKEY, SID), to={"library": True})["results"]
    assert out == {"space": TKEY, "id": SID, "ok": True, "moved": {"space": key(CAROL), "id": SID}}
    kept = server.ui(CAROL, "GET", f"/sessions/{SID}/sharing").json()["shares"]
    assert [s.get("subject") or s.get("path") for s in kept] == [GRACE["sub"], RESEARCH]
    page = server.ui(CAROL, "GET", f"/sessions/{SID}").json()
    assert page["access"]["role"] == "owner" and (page["addedBy"], page["addedAt"]) == (None, None)
    assert "team" not in sidecar(server, key(CAROL)) and sidecar(server, key(CAROL))["owner"] == {"issuer": ISSUER, "subject": CAROL["sub"]}
    assert {owner for owner, _ in jobs_of(env, SID)} == {key(CAROL)}
    assert [(s["space"], s["id"]) for s in listed(server, GRACE)] == [(key(CAROL), SID)]
    assert [s["id"] for s in libraries(server, OWNER)[0]["sessions"]] == [SECOND]
    # The other, from one team into another: an admin may, into any team.
    (across,) = moved(server, BOSS, (TKEY, SECOND), to=into(DESIGN_ID))["results"]
    assert across["ok"] is True and across["moved"] == {"space": DKEY, "id": SECOND}
    assert sidecar(server, DKEY, SECOND)["team"]["addedBy"]["subject"] == BOSS["sub"]
    assert [o["subject"] for o in shared(server, member(GRACE, DESIGN), DKEY, sid=SECOND).json()["adminOpens"]] == [BOSS["sub"]]


def test_a_moved_meetings_names_are_its_own_and_nothing_of_a_voice_library_goes_with_it(server, env):
    first = recording(server, ADA, SID, [(45, LOW), (5, HIGH)])
    low = str(first[LOW])
    assert server.ui(ADA, "PUT", f"/sessions/{SID}/voices/{low}", json={"name": "Grace Hopper", "remember": True}).status_code == 200
    env.wait_jobs()
    (hers,) = server.ui(ADA, "GET", "/people").json()["people"]
    # Her next meeting with that voice is named by her voice library.
    third = recording(server, ADA, SECOND, [(40, LOW), (5, HIGH)], title="Retro")
    known = server.ui(ADA, "GET", f"/sessions/{SECOND}").json()["who"]["voices"][str(third[LOW])]
    assert (known["name"], known["source"], known["person"]) == ("Grace Hopper", "voiceprint", hers["id"])
    moved(server, OWNER, SID, SECOND, to=into())
    env.wait_jobs()
    # In the team, each is called as it was, linked to nobody of her voice library.
    for sid, voice in ((SID, low), (SECOND, str(third[LOW]))):
        page = shared(server, MEMBER, TKEY, sid=sid).json()
        assert page["voiceNames"][voice] == "Grace Hopper", sid
        names = sidecar(server, TKEY, sid)["names"]
        assert "person" not in names["given"][voice] and all("voiceprint" not in sources for sources in names.get("evidence", {}).values())
    assert sidecar(server, TKEY, SECOND)["names"]["given"][str(third[LOW])]["from"] == "voiceprint"
    # She renames the person of her voice library, then deletes them: the team's names stay.
    assert server.ui(ADA, "PATCH", f"/people/{hers['id']}", json={"name": "Grace B. Hopper"}).status_code == 200
    assert server.ui(ADA, "DELETE", f"/people/{hers['id']}").status_code == 200
    env.wait_jobs()
    assert [shared(server, MEMBER, TKEY, sid=sid).json()["voiceNames"][v] for sid, v in ((SID, low), (SECOND, str(third[LOW])))] == \
        ["Grace Hopper", "Grace Hopper"]
    # Matched again in the team, against the team's own voice library, which is empty: as they are.
    assert shared(server, MEMBER, TKEY, sid=SECOND, rest="/who", method="POST").status_code == 200
    env.wait_jobs()
    assert shared(server, MEMBER, TKEY, sid=SECOND).json()["voiceNames"][str(third[LOW])] == "Grace Hopper"
    assert server.spaces.get(TKEY).app.people.all() == []


# ---------------------------------------------------------------------------------------------
# Sharing many at once


def test_one_share_is_added_to_many_meetings_and_taken_away_again(server, env):
    server.sync(ADA)
    server.sync(ADA, sid=SECOND, title="Second")
    server.sync(BOB, sid=BOBS, title="Bob's")
    env.wait_jobs()
    share(server, BOB, BOBS, person(ADA, "editor"))
    share(server, ADA, SECOND, person(CAROL))
    meetings = [{"id": SID}, {"space": key(ADA), "id": SECOND}, {"space": key(BOB), "id": BOBS}, {"id": NOBODYS}]
    r = server.ui(ADA, "POST", "/sharing", json={"meetings": meetings, "add": person(GRACE, "editor")})
    assert r.status_code == 200, r.text
    results = r.json()["results"]
    assert [(x["id"], x["ok"], x.get("changed"), x.get("status")) for x in results] == \
        [(SID, True, True, None), (SECOND, True, True, None), (BOBS, False, None, 403), (NOBODYS, False, None, 404)]
    assert results[2]["error"] == "only the meeting's owner and the server's admins can do that"
    assert [s["subject"] for s in results[1]["shares"]] == [CAROL["sub"], GRACE["sub"]]  # (the others left as they were)
    assert sorted(s["id"] for s in listed(server, GRACE)) == sorted([SID, SECOND])
    # Asked again, nothing changes; another role, that is all that changes, who made it and when kept.
    again = server.ui(ADA, "POST", "/sharing", json={"meetings": meetings[:2], "add": person(GRACE, "editor")}).json()["results"]
    assert [x["changed"] for x in again] == [False, False] and again[1]["shares"] == results[1]["shares"]
    viewer = server.ui(ADA, "POST", "/sharing", json={"meetings": meetings[:1], "add": person(GRACE)}).json()["results"][0]
    assert viewer["changed"] is True and viewer["shares"][0]["role"] == "viewer"
    # Each is checked as PUT /sharing checks it.
    for add, words in ((person(ADA), "that is whose the meeting is"), (group(DESIGN), "isn't one of your groups"),
                       ({"kind": "person", "subject": BOB["sub"], "role": "owner"}, "a share's role")):
        (x,) = server.ui(ADA, "POST", "/sharing", json={"meetings": meetings[:1], "add": add}).json()["results"]
        assert x["ok"] is False and x["status"] == 400 and words in x["error"], (add, x)
    # Taken away from them all: where there is none, it is fine and nothing changes.
    r = server.ui(ADA, "POST", "/sharing", json={"meetings": meetings[:2], "remove": {"kind": "person", "subject": GRACE["sub"]}})
    assert [(x["ok"], x["changed"]) for x in r.json()["results"]] == [(True, True), (True, True)]
    assert listed(server, GRACE) == [] and [s["subject"] for s in r.json()["results"][1]["shares"]] == [CAROL["sub"]]
    r = server.ui(ADA, "POST", "/sharing", json={"meetings": meetings[:1], "remove": {"kind": "group", "path": RESEARCH}})
    assert [(x["ok"], x["changed"]) for x in r.json()["results"]] == [(True, False)]
    # A body that says neither, or both, or no meetings, is refused whole.
    for body in ({"meetings": meetings}, {"meetings": meetings, "add": person(GRACE), "remove": person(GRACE)},
                 {"meetings": [], "add": person(GRACE)}, {"meetings": meetings, "remove": {"kind": "team"}}):
        assert server.ui(ADA, "POST", "/sharing", json=body).status_code == 400, body


def test_a_teams_meetings_are_shared_beyond_it_by_its_owners_and_the_admins(server, env):
    server.sync(ADA)
    env.wait_jobs()
    moved(server, OWNER, SID, to=into())
    meetings = [{"space": TKEY, "id": SID}]
    (refused,) = server.ui(MEMBER, "POST", "/sharing", json={"meetings": meetings, "add": person(GRACE)}).json()["results"]
    assert (refused["status"], refused["error"]) == (403, "only the team's owners and the server's admins can share it beyond the team")
    (done,) = server.ui(OWNER, "POST", "/sharing", json={"meetings": meetings, "add": person(GRACE)}).json()["results"]
    assert done["ok"] is True and [s["subject"] for s in done["shares"]] == [GRACE["sub"]]
    assert [s["id"] for s in listed(server, GRACE)] == [SID]
    # An admin's change to a meeting that isn't theirs is written down as their opening of it.
    (boss,) = server.ui(BOSS, "POST", "/sharing", json={"meetings": meetings, "remove": person(GRACE)}).json()["results"]
    assert boss["changed"] is True and listed(server, GRACE) == []
    assert [o["subject"] for o in shared(server, MEMBER, TKEY).json()["adminOpens"]] == [BOSS["sub"]]


# ---------------------------------------------------------------------------------------------
# Recording and uploading straight into a team


def test_a_recording_into_a_team_is_its_recorders_stream_and_the_teams_meeting(tmp_path):
    env, here = Env(tmp_path), TeamsHere()
    server = Server(env, teams=here)
    try:
        body = {"sampleRate": 16000, "channels": 1, "title": "Ada's call"}
        for asked, status, words in (({"team": RESEARCH_ID, "sessionId": SID}, 400, '"team" and "sessionId" together'),
                                     ({"team": "0000"}, 404, "no such team"), ({"team": DESIGN_ID}, 404, "no such team")):
            r = server.ui(OWNER, "POST", "/streams", json={**body, **asked})
            assert r.status_code == status and words in r.json()["error"], (asked, r.text)
        r = server.ui(MEMBER, "POST", "/streams", json={**body, "team": RESEARCH_ID, "sharing": [person(GRACE)]})
        assert r.status_code == 403 and r.json()["error"] == "only the team's owners and admins share its meetings beyond the team"
        r = server.ui(MEMBER, "POST", "/import/zip?team=" + RESEARCH_ID + "&sharing=" + quote(json.dumps([person(GRACE)])),
                      content=zipped(("one", phone_session("0c0c0c0c0c0c", title="Zipped", notes=[]), None)))
        assert r.status_code == 403
        here.down = True
        assert server.ui(OWNER, "POST", "/streams", json={**body, "team": RESEARCH_ID}).status_code == 503
        here.down = False
        assert server.spaces.get(TKEY) is None  # (nothing made by any of that)
        made_ = server.ui(OWNER, "POST", "/streams", json={**body, "team": RESEARCH_ID, "sharing": [person(GRACE)]})
        assert made_.status_code == 201, made_.text
        stream, sid = made_.json()["id"], made_.json()["sessionId"]
        assert made_.json()["space"] == TKEY
        team = server.spaces.get(TKEY)
        assert team.app.library.get(sid) is not None and server.space(ADA).app.library.get(sid) is None
        assert sidecar(server, TKEY, sid)["team"]["namesFrom"] == key(ADA)
        # The stream is hers: in her list, saying where its meeting is; nobody else's to send to.
        assert [(s["id"], s["space"]) for s in server.ui(ADA, "GET", "/streams").json()["streams"]] == [(stream, TKEY)]
        assert server.ui(ADA, "PATCH", f"/streams/{stream}?offset=0", content=pcm(1.0, sr=16000)).status_code == 200
        for other in (MEMBER, CO_OWNER):
            assert server.ui(other, "GET", f"/streams/{stream}").status_code == 404
        assert server.ui(ADA, "GET", "/sessions").json()["sessions"] == []
        # A member may record into it, shared with nobody beyond it.
        bobs = server.ui(MEMBER, "POST", "/streams", json={**body, "team": RESEARCH_ID, "sharing": {"shares": []}})
        assert bobs.status_code == 201 and bobs.json()["space"] == TKEY, bobs.text
        server.ui(MEMBER, "POST", f"/streams/{bobs.json()['id']}/end")
        # Their own recordings are as they were: in their own Library, which the answer says.
        own = server.ui(MEMBER, "POST", "/streams", json=body).json()
        assert own["space"] == key(BOB) and server.space(BOB).app.library.get(own["sessionId"]) is not None
        server.ui(MEMBER, "POST", f"/streams/{own['id']}/end")
        # And the phone's are as they always were.
        phone = server.phone(BOB, "POST", "/streams", json={**body, "team": RESEARCH_ID}).json()
        assert "space" not in phone and server.space(BOB).app.library.get(phone["sessionId"]) is not None
        server.phone(BOB, "POST", f"/streams/{phone['id']}/end")
    finally:
        server.close()
        env.close()
    # The server restarts mid-recording: the stream is picked up, still hers.
    env.open()
    server = Server(env, teams=here)
    try:
        assert server.ui(ADA, "GET", f"/streams/{stream}").status_code == 200
        assert server.ui(MEMBER, "GET", f"/streams/{stream}").status_code == 404
        r = server.ui(ADA, "GET", f"/streams/{stream}").json()
        assert server.ui(ADA, "PATCH", f"/streams/{stream}?offset={r['offset']}", content=pcm(0.5, sr=16000)).status_code == 200
        ended = server.ui(ADA, "POST", f"/streams/{stream}/end")
        assert ended.status_code == 200, ended.text
        env.wait_jobs()
        # Its jobs ran in the team's library, its names are its own once they were done, and it is
        # shared beyond the team as she asked.
        assert jobs_of(env, sid) and {owner for owner, _ in jobs_of(env, sid)} == {TKEY}
        assert "namesFrom" not in sidecar(server, TKEY, sid)["team"]
        assert shared(server, MEMBER, TKEY, sid=sid).json()["access"]["role"] == "member"
        assert [s["id"] for s in listed(server, GRACE)] == [sid]
    finally:
        server.close()
        env.close()


def two_voices(self, job, progress, cancelled) -> dict:
    """A transcription (App._run_job) that tells its recording's two voices apart, the low one
    for 40 s and then the high one, and has them matched against the voice library after it, as
    a model that tells speakers apart has."""
    self.library.set_transcript(job["sessionId"], job["recordingId"], [{"s": 0, "e": 40000, "t": "low"}, {"s": 40000, "e": 45000, "t": "high"}],
                                model="talkers", model_name="Talkers", line_voices=[0, 1])
    self.name_voices(job["sessionId"], job["recordingId"])
    return {}


def test_an_upload_into_a_team_is_named_by_its_adders_voice_library_in_its_first_jobs_alone(server, env, here, monkeypatch):
    first = recording(server, ADA, SID, [(45, LOW), (5, HIGH)])
    assert server.ui(ADA, "PUT", f"/sessions/{SID}/voices/{first[LOW]}", json={"name": "Grace Hopper", "remember": True}).status_code == 200
    env.wait_jobs()
    data = tones(server, "talk.m4a", [(40, LOW), (5, HIGH)])
    for query, status in (("&team=0000", 404), (f"&team={DESIGN_ID}", 404), (f"&team={RESEARCH_ID}&sharing={quote(json.dumps([person(GRACE)]))}", 403)):
        r = server.ui(MEMBER, "POST", f"/import/media?name=talk.m4a&transcribe=0{query}", content=data)
        assert r.status_code == status, (query, r.text)
    assert server.spaces.get(TKEY) is None
    # Its first jobs match its voices against her voice library, as if it had been made in her Library.
    monkeypatch.setattr(App, "_run_job", two_voices)
    r = server.ui(OWNER, "POST", f"/import/media?name=talk.m4a&team={RESEARCH_ID}", content=data)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert r.json()["space"] == TKEY and server.space(ADA).app.library.get(sid) is None
    team = server.spaces.get(TKEY).app
    env.wait_jobs()
    monkeypatch.undo()
    page = shared(server, MEMBER, TKEY, sid=sid).json()
    assert page["voiceNames"]["1000"] == "Grace Hopper"
    # Its first jobs done, its names are its own: her voice library names it no more.
    record = sidecar(server, TKEY, sid)
    assert "namesFrom" not in record["team"] and record["names"]["given"]["1000"]["from"] == "voiceprint"
    assert all("voiceprint" not in sources for sources in record["names"].get("evidence", {}).values())
    (hers,) = server.ui(ADA, "GET", "/people").json()["people"]
    assert {p["session"] for p in hers["prints"] + hers.get("samples", [])} == {SID}
    assert team.people.all() == []
    # One added with no first jobs is named by nobody's voice library: telling its voices apart
    # later, as a member may, goes by the team's own.
    r = server.ui(OWNER, "POST", f"/import/media?name=later.m4a&transcribe=0&team={RESEARCH_ID}",
                  content=tones(server, "later.m4a", [(40, LOW), (5, HIGH), (1, LOW)]))
    later = r.json()["id"]
    assert r.status_code == 201 and "namesFrom" not in sidecar(server, TKEY, later)["team"]
    two_voices(team, {"sessionId": later, "recordingId": team.library.get(later).session["recordings"][0]["id"]}, None, None)
    env.wait_jobs()
    assert shared(server, MEMBER, TKEY, sid=later).json()["voiceNames"]["1000"] == "Speaker 1"
    # Nor one whose first job failed, nor one that somebody changes through the team while its
    # first jobs are still to do.
    def broken(self, job, progress, cancelled):
        raise RuntimeError("the engine broke")

    monkeypatch.setattr(App, "_run_job", broken)
    r = server.ui(OWNER, "POST", f"/import/media?name=failed.m4a&team={RESEARCH_ID}", content=aac_bytes(env.tmp, 1.2))
    env.wait_jobs()
    assert [status for _, status in jobs_of(env, r.json()["id"])] == ["error"]
    assert "namesFrom" not in sidecar(server, TKEY, r.json()["id"])["team"]
    held = threading.Event()

    def waits(self, job, progress, cancelled):
        held.wait(20)
        return {}

    monkeypatch.setattr(App, "_run_job", waits)
    r = server.ui(OWNER, "POST", f"/import/media?name=held.m4a&team={RESEARCH_ID}", content=aac_bytes(env.tmp, 1.4))
    held_sid = r.json()["id"]
    try:
        assert sidecar(server, TKEY, held_sid)["team"]["namesFrom"] == key(ADA)
        assert server.ui(MEMBER, "PATCH", f"/shared/{TKEY}/{held_sid}", json={"title": "Bob's title"}).status_code == 200
        assert "namesFrom" not in sidecar(server, TKEY, held_sid)["team"]
    finally:
        held.set()
    env.wait_jobs()
    monkeypatch.undo()
    # An upload with ?team= transcribed, and its jobs are the team's.
    r = server.ui(OWNER, "POST", f"/import/media?name=other.m4a&team={RESEARCH_ID}", content=aac_bytes(env.tmp, 1.5))
    assert r.status_code == 201 and r.json()["jobs"] and r.json()["space"] == TKEY, r.text
    env.wait_jobs()
    assert {owner for owner, _ in jobs_of(env, r.json()["id"])} == {TKEY}
    # Into her own Library, the answer says so; the phone's upload takes no team.
    mine = server.ui(ADA, "POST", "/import/media?name=mine.m4a&transcribe=0", content=aac_bytes(env.tmp, 2.5))
    assert mine.json()["space"] == key(ADA)
    phone = server.phone(BOB, "POST", f"/imports?name=phone.m4a&transcribe=0&team={RESEARCH_ID}", content=aac_bytes(env.tmp, 3.0))
    assert phone.status_code == 201 and "space" not in phone.json() and server.space(BOB).app.library.get(phone.json()["id"]) is not None
    env.wait_jobs()


def test_a_zip_imported_into_a_team_is_the_teams(server, env):
    r = server.ui(OWNER, "POST", f"/import/zip?team={RESEARCH_ID}",
                  content=zipped(("one", phone_session("0a0a0a0a0a0a", title="Imported", notes=[]), None)))
    assert r.status_code == 200 and r.json()["added"] == 1 and r.json()["space"] == TKEY, r.text
    record = sidecar(server, TKEY, "0a0a0a0a0a0a")["team"]
    assert record["addedBy"]["subject"] == ADA["sub"] and "namesFrom" not in record
    assert [s["id"] for s in libraries(server, MEMBER)[0]["sessions"]] == ["0a0a0a0a0a0a"]
    # A sidecar from elsewhere that says it was a team's says nothing of it here.
    elsewhere = {"version": 1, "team": {"addedBy": {"subject": BOSS["sub"], "username": "boss", "name": "Boss"}, "addedAt": T0, "namesFrom": key(BOB)}}
    r = server.ui(ADA, "POST", "/import/zip", content=zipped(("two", phone_session("0b0b0b0b0b0b", title="Another", notes=[]), elsewhere)))
    assert r.status_code == 200 and r.json()["space"] == key(ADA)
    assert "team" not in sidecar(server, key(ADA), "0b0b0b0b0b0b")
    assert server.ui(ADA, "GET", "/sessions/0b0b0b0b0b0b").json()["addedBy"] is None


# ---------------------------------------------------------------------------------------------
# A team's deletion, the realm's rename


def test_a_team_whose_library_has_meetings_is_not_deleted(kc, t):
    team = team_of(t, kc)["id"]
    counted = []

    class Spaces:
        def drop_group_shares(self, path):
            pass

        def team_meetings(self, team_id):
            counted.append(team_id)
            return len(counted) if len(counted) < 3 else 0

    teams_module.routes(FastAPI(), t, Spaces())
    ada = who(kc, "ada")
    with pytest.raises(teams_module.Conflict) as e:
        t.delete(ada, team)
    assert e.value.public == "the team's library has 1 meeting: move them out or delete them first"
    with pytest.raises(teams_module.Conflict) as e:
        t.delete(ada, team)
    assert e.value.public == "the team's library has 2 meetings: move them out or delete them first"
    assert kc.gid(PARENT + "/Research") is not None and counted == [team, team]
    assert t.delete(ada, team) is None and kc.gid(PARENT + "/Research") is None
    # A library that can't be counted is a team that isn't deleted either.
    team = team_of(t, kc)["id"]
    t.meetings_of = lambda team_id: 1 / 0
    with pytest.raises(teams_module.Unavailable):
        t.delete(ada, team)
    assert kc.gid(PARENT + "/Research") is not None


def test_a_teams_id_is_looked_up_and_kept_a_minute_but_a_deleted_one_at_once_no_more(kc, t):
    team = team_of(t, kc)["id"]
    found = t.lookup(team)
    assert (found.id, found.name, found.path) == (team, "Research", PARENT + "/Research")
    asked = len(kc.calls)
    assert t.lookup(team) == found and len(kc.calls) == asked  # (kept)
    assert t.lookup("0000") is None and t.lookup(None) is None and t.lookup("../x") is None
    # Deleted here: forgotten at once, so a team made again under its name is another.
    t.delete(who(kc, "ada"), team)
    assert t.lookup(team) is None
    again = team_of(t, kc)["id"]
    assert again != team and t.lookup(again).path == PARENT + "/Research" and t.lookup(team) is None
    # Keycloak down: it can't say, which the caller hears (and goes by what it last knew).
    kc.now += teams_module.GROUPS_FRESH + 1
    kc.down = True
    with pytest.raises(teams_module.TeamsError):
        t.lookup(again)
    kc.down = False
    kc.now += 10  # (Keycloak is asked again a few seconds after it couldn't be reached)
    # The teams somebody is on, by their token and by Keycloak.
    t.put_member(who(kc, "grace"), again, kc.uid("linus"))
    linus = who(kc, "linus")
    assert [x.id for x in t.teams_of(linus)] == [again]
    assert t.teams_of(who(kc, "linus", groups=[USERS])) == []  # (a token from before he was put on it)


def test_a_realms_rename_moves_the_teams_libraries_too(tmp_path):
    new = "https://sso.example.com/realms/audiocool"
    env, here = Env(tmp_path), TeamsHere()
    server = Server(env, teams=here)
    try:
        server.sync(ADA)
        env.wait_jobs()
        moved(server, OWNER, SID, to=into())
        r = server.ui(OWNER, "POST", f"/import/media?name=talk.m4a&transcribe=0&team={RESEARCH_ID}", content=aac_bytes(env.tmp, 1.0))
        upload = r.json()["id"]
        path = server.spaces.get(TKEY).app.library.get(upload).folder / SIDECAR
    finally:
        server.close()
        env.close()
    # (As one whose first jobs were still to do would have it.)
    found = json.loads(path.read_text())
    found["team"]["namesFrom"] = key(ADA)
    path.write_text(json.dumps(found))
    report = reissue(ISSUER, new, env.home, env.library)
    moves = {s["from"]: s for s in report["spaces"]}
    assert moves[TKEY]["to"] == team_key(new, RESEARCH_ID) and moves[key(ADA)]["to"] == space_key(new, ADA["sub"])
    assert moves[TKEY]["after"] == moves[TKEY]["before"] and moves[TKEY]["after"]["sessions"] == 2
    there = env.library / SPACES / team_key(new, RESEARCH_ID)
    assert not (env.library / SPACES / TKEY).exists() and not (env.home / SPACES / TKEY).exists()
    for found in there.glob(f"*/{SIDECAR}"):
        assert json.loads(found.read_text())["owner"] == {"issuer": new, "team": RESEARCH_ID}
    # The key of whoever added it, which names it till its first jobs are done, is hers there too.
    (record,) = [json.loads(f.read_text())["team"] for f in there.glob(f"*/{SIDECAR}") if json.loads(f.read_text()).get("team", {}).get("namesFrom")]
    assert record["namesFrom"] == space_key(new, ADA["sub"])
    assert json.loads((env.home / SPACES / team_key(new, RESEARCH_ID) / "space.json").read_text())["issuer"] == new
    assert reissue(ISSUER, new, env.home, env.library)["spaces"] == []


# ---------------------------------------------------------------------------------------------
# Moving safely, and what is put into a team's library


def test_a_meeting_whose_audio_is_still_arriving_from_the_phone_isnt_moved_nor_made_twice(server, env):
    data = aac_bytes(env.tmp, 2.0)
    sent = {"session": phone_session(SID), "files": {"recording-1.m4a": len(data)}}
    assert server.phone(ADA, "PUT", f"/sessions/{SID}", json=sent).json() == {"needed": ["recording-1.m4a"]}
    why = "its audio is still arriving from the phone: move it once it is in"
    (refused,) = moved(server, OWNER, SID, to=into())["results"]
    assert (refused["status"], refused["error"]) == (409, why)
    assert server.spaces.get(TKEY) is None  # (nor is the team's library made for it)
    lib = server.space(ADA).app.library
    assert server.phone(ADA, "PUT", f"/sessions/{SID}/files/recording-1.m4a", content=data).status_code == 204
    with lib.arriving(SID):  # (its audio sent again, say)
        (refused,) = moved(server, OWNER, SID, to=into())["results"]
        assert (refused["status"], refused["error"]) == (409, why)
    assert moved(server, OWNER, SID, to=into())["results"][0]["ok"] is True
    # Sent again by her phone, it isn't made afresh in her Library, a second copy of it.
    r = server.phone(ADA, "PUT", f"/sessions/{SID}", json=sent)
    assert r.status_code == 404 and lib.get(SID) is None, r.text
    assert server.phone(ADA, "PUT", f"/sessions/{SID}/files/recording-1.m4a", content=data).status_code == 404
    # Moved back into her Library, it is hers to send again.
    assert moved(server, OWNER, (TKEY, SID), to={"library": True})["results"][0]["ok"] is True
    assert server.phone(ADA, "PUT", f"/sessions/{SID}", json=sent).json() == {"needed": []}


def test_a_recording_begun_as_a_meeting_is_moved_stops_the_move(server, env, monkeypatch):
    server.sync(ADA)
    env.wait_jobs()
    mine, started, move_to = server.space(ADA).app, [], Library.move_to

    def begun_meanwhile(self, *args, **kwargs):
        # (Its owner starts recording into it after the move's first look, as it takes the locks.)
        if not started:
            started.append(mine.streams.state(mine.streams.create(16000, 1, "", SID))["id"])
        return move_to(self, *args, **kwargs)

    monkeypatch.setattr(Library, "move_to", begun_meanwhile)
    (refused,) = moved(server, OWNER, SID, to=into())["results"]
    assert (refused["status"], refused["error"]) == (409, "it is being recorded: move it once its recording has ended")
    assert server.ui(ADA, "POST", f"/streams/{started[0]}/end").status_code == 200
    assert mine.library.get(SID) is not None


def test_one_meetings_trouble_in_a_move_or_a_share_of_many_is_its_own(server, env, monkeypatch):
    third = "a3a3a3a3a3a3"
    for sid, title in ((SID, "First"), (SECOND, "Second"), (third, "Third")):
        server.sync(ADA, sid=sid, title=title)
    env.wait_jobs()
    move_to, set_sharing, load = Library.move_to, Library.set_sharing, Library._load

    def full(self, session_id, *args, **kwargs):
        if session_id == SID:
            raise OSError(28, "No space left on device")
        return move_to(self, session_id, *args, **kwargs)

    monkeypatch.setattr(Library, "move_to", full)
    first, second = moved(server, OWNER, SID, SECOND, to=into())["results"]
    assert first == {"space": key(ADA), "id": SID, "ok": False, "status": 500, "error": "it couldn't be moved just now: try again"}
    assert second["ok"] is True and server.space(ADA).app.library.get(SID) is not None

    def unwritable(self, session_id, shares):
        if session_id == SID:
            raise OSError(13, "Permission denied")
        return set_sharing(self, session_id, shares)

    monkeypatch.setattr(Library, "set_sharing", unwritable)
    r = server.ui(OWNER, "POST", "/sharing", json={"meetings": [{"id": SID}, {"space": TKEY, "id": SECOND}], "add": person(GRACE)})
    assert r.status_code == 200, r.text
    first, second = r.json()["results"]
    assert (first["status"], first["error"], second["ok"]) == (500, "it couldn't be shared just now: try again", True)
    # A meeting that can't be read where it has gone has its jobs there all the same.
    monkeypatch.setattr(Library, "_load", lambda self, folder: None if third in str(folder) and "spaces/" + TKEY in str(folder) else load(self, folder))
    (gone,) = moved(server, OWNER, third, to=into())["results"]
    assert gone["status"] == 500
    assert {owner for owner, _ in jobs_of(env, third)} == {TKEY}


def test_a_refused_upload_stream_zip_or_move_makes_the_team_no_library(server, env, monkeypatch):
    for path, content, why in ((f"/import/media?name=talk.m4a&team={RESEARCH_ID}", b"", "the request has no body: send the file's bytes"),
                               (f"/import/media?name=talk.m4a&team={RESEARCH_ID}", b"not a sound", "that isn't an audio or video file"),
                               (f"/import/zip?team={RESEARCH_ID}", b"not a zip", "that isn't a zip file")):
        r = server.ui(MEMBER, "POST", path, content=content)
        assert (r.status_code, r.json()["error"]) == (400, why), path
    monkeypatch.setattr(server.space(BOB).app.streams.manager, "max_own", 0)
    r = server.ui(MEMBER, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "team": RESEARCH_ID})
    assert r.status_code == 400 and "end one of them first" in r.json()["error"]
    (refused,) = moved(server, MEMBER, NOBODYS, to=into())["results"]
    assert refused["status"] == 404
    assert server.spaces.get(TKEY) is None and not (env.home / SPACES / TKEY).exists()


def test_a_move_cut_short_leaves_no_team_record_where_it_doesnt_belong(server, env, monkeypatch):
    server.sync(ADA)
    server.sync(ADA, sid=SECOND, title="Second")
    env.wait_jobs()
    rename, seen = library_module.os.rename, []

    def cut_short(src, dst):
        seen.append(json.loads((Path(src) / SIDECAR).read_text()))
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(library_module.os, "rename", cut_short)
    assert moved(server, OWNER, SID, to=into())["results"][0]["status"] == 500
    monkeypatch.setattr(library_module.os, "rename", rename)
    assert moved(server, OWNER, SID, to=into())["results"][0]["ok"] is True
    assert shared(server, OWNER, TKEY, rest="/sharing", method="PUT", json={"shares": [person(CAROL)]}).status_code == 200
    monkeypatch.setattr(library_module.os, "rename", cut_short)
    assert moved(server, CO_OWNER, (TKEY, SID), to={"library": True})["results"][0]["status"] == 500
    monkeypatch.setattr(library_module.os, "rename", rename)
    # Going into the team, the meeting had no team's record before it was there; coming out of
    # it, the team's meeting still had its own record and its share with Carol.
    assert "team" not in seen[0]
    assert seen[1]["team"]["addedBy"]["subject"] == ADA["sub"] and [s["subject"] for s in seen[1]["sharing"]["shares"]] == [CAROL["sub"]]
    # A team's record found in a person's Library is no record of it.
    path = server.space(ADA).app.library.get(SECOND).folder / SIDECAR
    found = json.loads(path.read_text())
    path.write_text(json.dumps({**found, "team": {"addedBy": {"subject": BOB["sub"], "username": "bob", "name": "Bob"}, "addedAt": T0}}))
    assert "team" not in server.space(ADA).app.library.get(SECOND).sidecar
    assert server.ui(ADA, "GET", f"/sessions/{SECOND}").json()["addedBy"] is None


def test_a_team_isnt_deleted_while_a_meeting_is_put_into_its_library(server, env, kc, t):
    team = team_of(t, kc)["id"]
    teams_module.routes(FastAPI(), t, server.spaces)
    ada = who(kc, "ada")
    with server.spaces.putting_into(team):
        with pytest.raises(teams_module.Conflict) as e:
            t.delete(ada, team)
    assert e.value.public == "a meeting is being put into the team's library just now: try again shortly"
    assert t.delete(ada, team) is None
    with pytest.raises(MovedRefused) as gone, server.spaces.putting_into(team):
        pass
    assert (gone.value.status, str(gone.value)) == (404, "no such team")
    # While one is being deleted, nothing goes into its library.
    with server.spaces.team_closing(RESEARCH_ID) as free:
        assert free is True
        r = server.ui(OWNER, "POST", f"/import/media?name=talk.m4a&team={RESEARCH_ID}", content=aac_bytes(env.tmp, 1.0))
        assert (r.status_code, r.json()["error"]) == (409, "that team is being deleted just now")
    assert server.spaces.get(TKEY) is None


class Cancelled(Exception):
    pass


def until_cancelled(self, job, progress, cancelled) -> dict:
    """A job (App._run_job) that runs until it is cancelled."""
    deadline = time.monotonic() + 20
    while not cancelled() and time.monotonic() < deadline:
        time.sleep(0.01)
    raise Cancelled()


def test_those_who_run_a_teams_meetings_jobs_again_cancel_them(server, env, monkeypatch):
    server.sync(ADA)
    server.sync(ADA, sid=SECOND, title="Second")
    env.wait_jobs()
    share(server, ADA, SECOND, person(BOB, "editor"))
    moved(server, OWNER, SID, to=into())
    monkeypatch.setattr(App, "_run_job", until_cancelled)
    r = server.ui(MEMBER, "POST", f"/shared/{TKEY}/{SID}/transcribe", json={})
    assert r.status_code == 200, r.text
    (job,) = r.json()["jobs"]
    try:
        # It holds up the meeting's being moved; an editor of somebody's meeting cancels none of
        # its jobs, and a job of another meeting isn't this one's to cancel.
        (refused,) = moved(server, OWNER, (TKEY, SID), to={"library": True})["results"]
        assert refused["error"] == "a job of it is queued or running: move it once its jobs are done"
        r = server.ui(BOB, "DELETE", f"/shared/{key(ADA)}/{SECOND}/jobs/{job['id']}")
        assert (r.status_code, r.json()["error"]) == (403, "only the meeting's owner can cancel its jobs")
        assert server.ui(MEMBER, "DELETE", f"/shared/{TKEY}/{SECOND}/jobs/{job['id']}").status_code == 404
        r = server.ui(MEMBER, "DELETE", f"/shared/{TKEY}/{SID}/jobs/{job['id']}")
        assert r.status_code == 200 and r.json() == {"cancelled": job["id"]}, r.text
        env.wait_jobs()
    finally:
        monkeypatch.undo()
    assert [status for owner, status in jobs_of(env, SID) if owner == TKEY][-1] == "error"
    assert moved(server, OWNER, (TKEY, SID), to={"library": True})["results"][0]["ok"] is True


def test_the_voice_on_the_microphone_keeps_its_recorders_name_wherever_its_meeting_goes(server, env, monkeypatch):
    assert server.ui(OWNER, "PUT", "/settings", json={"yourName": "Ada L."}).status_code == 200
    assert server.ui(CO_OWNER, "PUT", "/settings", json={"yourName": "Carol E."}).status_code == 200
    made_ = server.ui(OWNER, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "team": RESEARCH_ID}).json()
    sid, rid = made_["sessionId"], made_["recordingId"]
    assert server.ui(ADA, "PATCH", f"/streams/{made_['id']}?offset=0", content=pcm(1.0, sr=16000)).status_code == 200
    assert server.ui(ADA, "POST", f"/streams/{made_['id']}/end").status_code == 200
    env.wait_jobs()
    team = server.spaces.get(TKEY).app
    # What her microphone's moments said in its first jobs: the voice there is hers.
    team.library.set_evidence(sid, rid, naming.MICROPHONE, {"name": "Ada L.", "voices": {}})
    monkeypatch.setattr(App, "moments_of", lambda self, entry, rec: object())
    monkeypatch.setattr(App, "_made_speakers", lambda self, *args: None)
    monkeypatch.setattr(channels, "measure", lambda moments, heard, nobody: {"voices": {}})
    monkeypatch.setattr(sessionfmt, "speaker_turns", lambda rec: [[0, 1000, 0]])

    def on_the_microphone(space_key_: str):
        return sidecar(server, space_key_, sid)["names"]["evidence"][rid]["microphone"].get("name")

    # A member's telling its voices apart again, in the team's library, whose Settings name nobody.
    team.apply_speakers(sid, rid)
    assert on_the_microphone(TKEY) == "Ada L."
    # Nor in Carol's Library, where it is moved, though she has a name of her own.
    assert moved(server, CO_OWNER, (TKEY, sid), to={"library": True})["results"][0]["ok"] is True
    server.space(CAROL).app.apply_speakers(sid, rid)
    assert on_the_microphone(key(CAROL)) == "Ada L."
    assert server.ui(CO_OWNER, "PUT", "/settings", json={"yourName": "Carol Example"}).status_code == 200
    assert on_the_microphone(key(CAROL)) == "Ada L."


def test_a_deleted_teams_library_goes_with_it(server, env, kc, t):
    team = team_of(t, kc)["id"]
    teams_module.routes(FastAPI(), t, server.spaces)
    library = server.spaces.team_space(ISSUER, teams_module.Team(team, "research", PARENT + "/Research"))
    assert library.home.exists() and library.library.exists()
    assert t.delete(who(kc, "ada"), team) is None
    assert server.spaces.get(library.key) is None and not library.home.exists() and not library.library.exists()
    assert server.ui(BOSS, "GET", "/admin/accounts").json()["teams"] == []


def test_the_empty_libraries_of_teams_gone_at_the_provider_go_and_one_with_meetings_stays_for_the_admins(server, env, here):
    server.sync(ADA)
    env.wait_jobs()
    moved(server, OWNER, SID, to=into())
    design = server.spaces.team_space(ISSUER, here.teams[DESIGN_ID])
    # Both teams deleted at the provider itself: the one with a meeting is listed, its team gone,
    # and the other is neither listed nor on disk.
    del here.teams[RESEARCH_ID], here.teams[DESIGN_ID]
    listed = server.ui(BOSS, "GET", "/admin/accounts").json()["teams"]
    assert [(x["key"], x["team"]["path"], x["sessions"]) for x in listed] == [(TKEY, None, 1)]
    assert server.spaces.get(DKEY) is None and not design.home.exists() and not design.library.exists()
    # Its meeting is the admins' to move out, and then it goes too.
    assert moved(server, BOSS, (TKEY, SID), to={"library": True})["results"][0]["ok"] is True
    assert server.ui(BOSS, "GET", "/admin/accounts").json()["teams"] == []
    assert server.spaces.get(TKEY) is None and not (env.home / SPACES / TKEY).exists()
