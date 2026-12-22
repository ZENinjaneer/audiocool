"""Who spoke how much is for the server's admins (server.sees_figures). On a server people sign in
to, a meeting's answer, its exports and the agents' get_meeting have the figures (stats.py), the
places where somebody started while somebody else was speaking (talkover.py) and how long anybody
spoke or was marked as speaking on the meeting's screen only for somebody in the admins group as
the server knows them now, whoever's the meeting is: not for its owner as such, nor a team's
people, nor those it is shared with. An agent let in by its owner's agent token has them while
the provider says its owner is in the admins group. The single-user app shows them as it always
has, and the phone's API never had them. The people and the meeting are invented (the page's
side: test_figures_page.py)."""

from __future__ import annotations

import pytest

import test_spaces
from audiocool_desktop.library import turns_key
from conftest import T0, aac_bytes, phone_session
from test_auth import ADMINS, AUDIENCE, USERS, settings, token
from test_sharing import key, person, share, shared
from test_spaces import ADA, BOB, BOSS, SID, Server, server  # noqa: F401 (server is a fixture)
from test_talkover import ON, line
from test_team_libraries import MEMBER, OWNER, TKEY, TeamsHere, into, moved

ADA_N, GRACE_N, ALAN_N = "Ada Lovelace", "Grace Hopper", "Alan Turing"
BOSS_SID = "b0b0b0b0b0b0"
SCRIPT = "audiocool-cli"  # a script's client at the provider, whose tokens the server takes too (test_auth.py)


def talk(sid: str = SID) -> dict:
    """A meeting as the phone sends it, with its words and speaker turns: Grace asks "which
    fence" in a pause of Ada's, and Ada goes on (a place where somebody came in: test_talkover.py)."""
    lines = [line(0, "so the beds go along the fence this year and the herbs"), line(3500, "which fence"), line(4200, ON)]
    rec = {"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 12_000, "transcript": lines,
           "speakers": [[0, 3250, 0], [3500, 4050, 1], [4200, 10_450, 0]]}
    return phone_session(sid, title="Garden plans", recordings=[rec], notes=[]) | {"voices": [{"id": 0, "name": ADA_N}, {"id": 1, "name": GRACE_N}]}


def on_screen(app, sid: str = SID) -> None:
    """What the meeting's screen would have said of it: Ada's tile and Grace's marked as speaking,
    and Alan's for half a minute with no sound of his in the recording (naming.missed)."""
    lib = app.library
    lib.set_screen_read(sid, "r1", {"detector": "google-meet", "tiles": [
        {"name": ADA_N, "marked": [[0, 3250, 0], [4200, 10_450, 0]]}, {"name": GRACE_N, "marked": [[3500, 4050, 0]]}, {"name": ALAN_N, "marked": []}]})
    lib.set_evidence(sid, "r1", "screen", {"tiles": [
        {"name": ADA_N, "markedMs": 9_500, "silentMs": 0}, {"name": GRACE_N, "markedMs": 550, "silentMs": 0},
        {"name": ALAN_N, "markedMs": 30_000, "silentMs": 30_000, "silent": [{"t": 5000, "box": [1, 2, 3, 4]}]}]},
        turns=turns_key(lib.get(sid).recording("r1")))


def sync(server: Server, who: dict, sid: str = SID) -> None:
    """The meeting sent by the person's phone, with its sound, into their space, with what its
    screen said."""
    data = aac_bytes(server.env.tmp, 12.0)
    r = server.phone(who, "PUT", f"/sessions/{sid}", json={"session": talk(sid), "files": {"recording-1.m4a": len(data)}})
    assert r.status_code == 200, r.text
    assert server.phone(who, "PUT", f"/sessions/{sid}/files/recording-1.m4a", content=data).status_code == 204
    on_screen(server.space(who).app, sid)
    server.env.wait_jobs()


def figures_in(d: dict) -> dict:
    """Which of the figures of how much anybody spoke a meeting's answer has."""
    screens = d["who"]["screens"].values()
    return {"statistics": "statistics" in d, "talkover": "talkover" in d,
            "speech": any(k in v for v in d["who"]["voices"].values() for k in ("speechMs", "aloneMs")),
            "tiles": any(k in t for s in screens for t in s["read"]["tiles"] for k in ("markedMs", "silentMs")),
            "missed": any(k in m for s in screens for m in s["missed"] for k in ("markedMs", "silentMs"))}


ALL = dict.fromkeys(("statistics", "talkover", "speech", "tiles", "missed"), True)
NONE = dict.fromkeys(ALL, False)


def all_of_them(d: dict) -> None:
    """The figures, as the single-user app has always given them."""
    assert figures_in(d) == ALL
    people = {row["name"]: row for row in d["statistics"]["rows"] if row["kind"] == "person"}
    assert set(people) == {ADA_N, GRACE_N} and people[GRACE_N]["talkOver"]["started"] == 1 and people[ADA_N]["words"] == 33
    assert [(m["by"], m["over"], m["byWords"]) for m in d["talkover"]["r1"]] == [(1, 0, "which fence")]
    assert d["who"]["voices"]["0"]["speechMs"] > d["who"]["voices"]["1"]["speechMs"] > 0
    screen = d["who"]["screens"]["r1"]
    assert [(t["name"], t["markedMs"]) for t in screen["read"]["tiles"]] == [(ADA_N, 9_500), (GRACE_N, 550), (ALAN_N, 30_000)]
    assert [(m["name"], m["markedMs"], m["silentMs"]) for m in screen["missed"]] == [(ALAN_N, 30_000, 30_000)]


def none_of_them(d: dict) -> None:
    """No figure, and the rest as it was: who said each line, the names on the screen, and that
    the screen shows somebody speaking whom the recording didn't hear, with where."""
    assert figures_in(d) == NONE
    assert d["voiceNames"] == {"0": ADA_N, "1": GRACE_N} and d["speakers"] == {"r1": [0, 1, 0]}
    screen = d["who"]["screens"]["r1"]
    assert [t["name"] for t in screen["read"]["tiles"]] == [ADA_N, GRACE_N, ALAN_N]
    assert screen["missed"] == [{"name": ALAN_N, "moments": [{"t": 5000, "box": [1, 2, 3, 4]}]}]


def exported(get, path: str) -> tuple[bool, bool]:
    """Whether the Markdown and the plain text export begin with who spoke how much."""
    md, txt = get(f"{path}/export.md"), get(f"{path}/export.txt")
    assert md.status_code == txt.status_code == 200 and "which fence" in md.text and "which fence" in txt.text
    return "| Speaker | Speaking |" in md.text, "SPEAKERS" in txt.text


def spoke(server: Server, tok: str, meeting: str) -> list[dict]:
    """Each speaker of a meeting as an agent's get_meeting has them: their name, and how much they spoke where it says."""
    got = server.tool(tok, "get_meeting", meeting=meeting)
    assert got["isError"] is False, got
    return [{k: s[k] for k in ("name", "shareOfSpeaking", "spoke", "words") if k in s} for s in got["structuredContent"]["speakers"]]


NAMES_ONLY = [{"name": ADA_N}, {"name": GRACE_N}]


def told(speakers: list[dict]) -> bool:
    return [s["name"] for s in speakers] == [ADA_N, GRACE_N] and all(s["shareOfSpeaking"].endswith("%") and s["words"] > 0 for s in speakers)


def test_the_single_user_app_shows_the_figures_as_it_always_has(env):
    assert env.put_session(talk()).status_code == 200
    on_screen(env.app)
    env.wait_jobs()
    all_of_them(env.ui("GET", f"/sessions/{SID}").json())
    all_of_them(env.ui("PATCH", f"/sessions/{SID}", json={"title": "Garden plans, again"}).json())
    assert exported(lambda path: env.ui("GET", path), f"/sessions/{SID}") == (True, True)
    tok = env.ui("POST", "/agents/token").json()["token"]
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_meeting", "arguments": {"meeting": SID}}}
    speakers = env.client.post("/mcp", headers={"Authorization": f"Bearer {tok}"}, json=call).json()["result"]["structuredContent"]["speakers"]
    assert told([{k: s[k] for k in ("name", "shareOfSpeaking", "spoke", "words")} for s in speakers])
    # (The phone was never told any of it.)
    phone = env.client.get(f"/api/v1/sessions/{SID}", headers=env.auth).json()
    assert "statistics" not in phone and "talkover" not in phone and "statistics" not in phone["session"]


def test_signed_in_the_figures_are_the_admins_alone_whoever_the_meeting_is(server, env):
    sync(server, ADA)
    mine = server.ui(ADA, "GET", f"/sessions/{SID}").json()
    none_of_them(mine)
    assert mine["access"]["role"] == "owner"
    assert exported(lambda path: server.ui(ADA, "GET", path), f"/sessions/{SID}") == (False, False)
    # What she changes is answered without them too.
    none_of_them(server.ui(ADA, "PATCH", f"/sessions/{SID}", json={"title": "Garden"}).json())
    none_of_them(server.ui(ADA, "PUT", f"/sessions/{SID}/voices/1", json={"name": GRACE_N}).json())
    # Bob, whom she shares it with to change it, has none of them either.
    share(server, ADA, SID, person(BOB, "editor"))
    theirs = shared(server, BOB, ADA).json()
    none_of_them(theirs)
    assert theirs["session"] == server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]
    assert exported(lambda path: server.ui(BOB, "GET", path), f"/shared/{key(ADA)}/{SID}") == (False, False)
    none_of_them(shared(server, BOB, ADA, method="PATCH", json={"title": "Garden plans"}).json())
    # An admin opening it is shown all of them, as the single-user app shows them.
    d = shared(server, BOSS, ADA).json()
    assert d["access"]["role"] == "admin"
    all_of_them(d)
    assert exported(lambda path: server.ui(BOSS, "GET", path), f"/shared/{key(ADA)}/{SID}") == (True, True)
    # And their own meetings', which are theirs as anybody's are.
    sync(server, BOSS, BOSS_SID)
    all_of_them(server.ui(BOSS, "GET", f"/sessions/{BOSS_SID}").json())
    all_of_them(server.ui(BOSS, "PATCH", f"/sessions/{BOSS_SID}", json={"title": "The boss's garden"}).json())
    assert exported(lambda path: server.ui(BOSS, "GET", path), f"/sessions/{BOSS_SID}") == (True, True)
    # The phone's API is as it was: the session, with none of them.
    phone = server.phone(BOSS, "GET", f"/sessions/{BOSS_SID}").json()
    assert set(phone) == {"session", "transcriptModels", "jobs"} and "statistics" not in phone["session"]


def test_in_a_teams_library_its_owners_and_members_have_no_figures_and_an_admin_has(env):
    here = TeamsHere()
    server = Server(env, teams=here)
    try:
        sync(server, ADA)
        moved(server, OWNER, SID, to=into())
        for who in (OWNER, MEMBER):
            d = shared(server, who, TKEY).json()
            assert d["access"]["role"] == "member"
            none_of_them(d)
            assert exported(lambda path: server.ui(who, "GET", path), f"/shared/{TKEY}/{SID}") == (False, False)
        all_of_them(shared(server, BOSS, TKEY).json())
        # Nor does the agent of somebody on the team have them.
        here.groups[MEMBER["sub"]] = [USERS, *MEMBER["groups"]]
        agent = server.ui(MEMBER, "POST", "/agents/token").json()["token"]
        assert spoke(server, agent, f"{TKEY}/{SID}") == NAMES_ONLY
    finally:
        server.close()


def test_an_agent_is_told_how_much_each_spoke_while_its_owner_is_an_admin_as_the_provider_says_now(env):
    here = TeamsHere()
    server = Server(env, teams=here)
    try:
        sync(server, ADA)
        sync(server, BOSS, BOSS_SID)
        share(server, ADA, SID, person(BOSS), person(BOB))
        ada, boss, bob = (server.ui(who, "POST", "/agents/token").json()["token"] for who in (ADA, BOSS, BOB))
        here.groups = {ADA["sub"]: [USERS], BOB["sub"]: [USERS], BOSS["sub"]: [USERS, ADMINS]}
        assert spoke(server, ada, SID) == NAMES_ONLY
        assert spoke(server, bob, f"{key(ADA)}/{SID}") == NAMES_ONLY
        assert told(spoke(server, boss, BOSS_SID)) and told(spoke(server, boss, f"{key(ADA)}/{SID}"))
        # Out of the admins group, as the provider says now: his agent is told none of it.
        here.groups[BOSS["sub"]] = [USERS]
        assert spoke(server, boss, BOSS_SID) == NAMES_ONLY and spoke(server, boss, f"{key(ADA)}/{SID}") == NAMES_ONLY
        # Where the provider can't say, the server doesn't know him for an admin.
        del here.groups[BOSS["sub"]]
        assert spoke(server, boss, BOSS_SID) == NAMES_ONLY
        # An agent that brings a token of the provider's is known by that token's groups.
        assert told(spoke(server, token(**BOSS), BOSS_SID)) and spoke(server, token(**ADA), SID) == NAMES_ONLY
    finally:
        server.close()


def test_with_teams_off_an_agent_let_in_by_its_agent_token_is_told_none_of_it(server, env):
    # (Nothing says which groups its owner is in now: an admin's agent too is told what anybody's is.)
    sync(server, BOSS, BOSS_SID)
    boss = server.ui(BOSS, "POST", "/agents/token").json()["token"]
    assert spoke(server, boss, BOSS_SID) == NAMES_ONLY
    all_of_them(server.ui(BOSS, "GET", f"/sessions/{BOSS_SID}").json())


def test_a_scripts_token_is_shown_them_by_the_groups_it_names(env, monkeypatch):
    # A script's own token is no admin's in the server's rights (auth.py), and its person is an
    # admin all the same: it is shown the figures if its groups have the admins group.
    monkeypatch.setattr(test_spaces, "settings", lambda: settings(clients=(AUDIENCE, SCRIPT)))
    server = Server(env)
    try:
        sync(server, ADA)
        sync(server, BOSS, BOSS_SID)
        boss = {"Authorization": f"Bearer {token(**{**BOSS, 'groups': [USERS, ADMINS]}, azp=SCRIPT)}"}
        ada = {"Authorization": f"Bearer {token(**ADA, azp=SCRIPT)}"}
        all_of_them(server.client.get(f"/ui/api/sessions/{BOSS_SID}", headers=boss).json())
        none_of_them(server.client.get(f"/ui/api/sessions/{SID}", headers=ada).json())
        assert exported(lambda path: server.client.get(f"/ui/api{path}", headers=boss), f"/sessions/{BOSS_SID}") == (True, True)
        assert exported(lambda path: server.client.get(f"/ui/api{path}", headers=ada), f"/sessions/{SID}") == (False, False)
    finally:
        server.close()


@pytest.mark.parametrize("who", [ADA, BOSS])
def test_the_page_is_told_whether_its_person_is_an_admin(server, who):
    # (What the page goes by to show the figures or not: test_figures_page.py.)
    assert server.ui(who, "GET", "/info").json()["signedIn"]["admin"] is (who is BOSS)
