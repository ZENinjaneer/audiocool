"""Which team a meeting of somebody's own Library is suggested to go to, by the people named in it
(suggest.py, teams.Teams.people_on_teams, server.py): its voices' names matched to the names and
usernames of the people on the teams its owner is on, at least two of them besides the person
recording; shown to that person alone, in their own Library and on the meeting's page; "Not this
one" kept in the meeting's sidecar. The people and teams are invented; the teams are
test_team_libraries.py's stand-in, or test_keycloak_teams.py's stand-in for Keycloak."""

from __future__ import annotations

import json
import time

import pytest

from audiocool_desktop import sharing, suggest
from audiocool_desktop import teams as teams_module
from audiocool_desktop.library import SIDECAR, MovedRefused
from audiocool_desktop.spaces import Spaces
from conftest import Env, aac_bytes, phone_session, wait_for
from test_auth import USERS
from test_keycloak_teams import kc, made, secret_file, t, team_of, who  # noqa: F401 (kc, secret_file and t are fixtures)
from test_sharing import key, member, person
from test_spaces import ADA, BOB, BOSS, Server
from test_team_libraries import CAROL, DESIGN, DESIGN_ID, RESEARCH, RESEARCH_ID, TKEY, TeamsHere, into, moved

DORA = {"sub": "d07a0000-1111-4222-8333-444455556666", "preferred_username": "dora", "name": "Dora Example"}
EZRA = {"sub": "e2a00000-1111-4222-8333-444455556666", "preferred_username": "ezra", "name": "Ezra Example"}
# Ada owns research (with Bob and Carol on it) and is on design (with Dora and Ezra) as her token
# says; Bob is on research alone.
ADA_ON_BOTH = member(ADA, RESEARCH, RESEARCH + "/owners", DESIGN)
ADA_ON_RESEARCH = member(ADA, RESEARCH, RESEARCH + "/owners")
BOB_ON_RESEARCH = member(BOB, RESEARCH)
SIDS = ("5a5a5a5a5a5a", "5b5b5b5b5b5b", "5c5c5c5c5c5c")


def login(who: dict, first: str | None = None, last: str | None = None) -> dict:
    """Somebody as Keycloak has them on a team (Teams.people_on_teams): by default their name in
    their token, its first word their first name."""
    name_first, _, name_last = who["name"].partition(" ")
    return {"id": who["sub"], "username": who["preferred_username"], "first": first or name_first, "last": last or name_last or None}


def team(team_id: str = RESEARCH_ID, name: str = "research", path: str = RESEARCH) -> teams_module.Team:
    return teams_module.Team(team_id, name, path)


def voices(*names, mic: str | None = None) -> dict:
    """A meeting's session with voices called ``names`` (None: a voice not named), and one on the
    microphone called ``mic``."""
    found = [{"id": 1000 + i, **({"name": n} if n else {})} for i, n in enumerate(names)]
    if mic:
        found.append({"id": 2000, "name": mic, "nameSource": "microphone"})
    return {"voices": found}


# ---------------------------------------------------------------------------------------------
# Names, and how they are matched (suggest.py)


def test_names_are_compared_folded_whatever_the_case_accents_marks_or_order():
    assert suggest.fold("  Zoë   O'Brien-Smith ") == "zoe obrien smith"
    assert suggest.fold("ＡＤＡ　Ｌｏｖｅｌａｃｅ") == "ada lovelace"          # (full-width, as some keyboards type)
    assert suggest.fold("Lovelace, Ada (Guest)") == suggest.fold("lovelace ada [ACME]") == "lovelace ada"
    assert suggest.fold("İlker") == "ilker" and suggest.fold("Straße") == "strasse"
    assert suggest.name_form("Lovelace, Ada") == suggest.name_form("ADA lovelace") == ("ada", "lovelace")
    assert suggest.name_form("ada.lovelace@example.org") == ("ada", "lovelace")  # (an address by its part before the @)
    assert suggest.name_form("(Guest)") == () and suggest.name_form(None) == ()


@pytest.mark.parametrize("name, fits", [
    ("Ada Lovelace", True), ("lovelace, ada", True), ("Ada Augusta Lovelace", True), ("Ada Lovelace (Guest)", True),
    ("Ada", True), ("Ada Augusta", True), ("alovelace", True), ("ALovelace", True), ("ada.lovelace@example.org", True),
    ("alovelace@example.org", True), ("Lovelace", False), ("A. Lovelace", False), ("Ada Byron", False), ("Augusta", False)])
def test_a_name_fits_by_first_and_last_name_first_name_or_username(name, fits):
    ada = {"id": "a", "username": "alovelace", "first": "Ada Augusta", "last": "Lovelace"}
    assert (suggest.name_form(name) in suggest.member_forms(ada)) is fits


def test_somebody_keycloak_has_only_a_username_for_fits_by_it_alone():
    assert suggest.member_forms({"id": "a", "username": "grace.hopper@example.org", "first": None, "last": None}) == {("grace", "hopper")}


PEOPLE = [login(ADA), login(BOB), login(CAROL)]


def suggested(session: dict, teams=None, own: str = ADA["sub"], names=("Ada Example", "ada"), sidecar=None) -> dict | None:
    return suggest.Suggester(teams if teams is not None else [(team(), PEOPLE)], own, names).of(session, sidecar or {})


def test_a_team_is_suggested_where_two_of_the_other_people_named_are_on_it():
    assert suggested(voices("Bob Example", None, "Someone Else")) is None  # one of them on research: not enough
    found = suggested(voices("Bob Example", "Carol Example", "Someone Else", None))
    assert found == {"team": {"id": RESEARCH_ID, "name": "research", "path": RESEARCH}, "named": 3, "onTeam": 2}
    # (Each voice of a person counts once: two voices of Bob's are one person.)
    assert suggested(voices("Bob Example", "bob example", "Someone Else")) is None


def test_the_person_recording_counts_for_nobody():
    # Ada's own voice, by any name of hers, or the one on her microphone, or "You": she and one more are not two.
    for mine in ("Ada Example", "Example, Ada", "ada", "Ada", "Ada E.", "You"):
        assert suggested(voices(mine, "Bob Example"), names=("Ada Example", "ada", "Ada E.")) is None, mine
    assert suggested(voices("Bob Example", mic="Kev")) is None
    assert suggested(voices("Bob Example", "Kev", mic="Kev")) is None  # (the microphone's name is hers wherever it is)
    # Nor is she one of the team's people for somebody else's name that fits her: "Ada" is hers.
    with_two_adas = [(team(), [*PEOPLE, {"id": "x", "username": "ab", "first": "Ada", "last": "Byron"}])]
    assert suggested(voices("Ada", "Bob Example"), teams=with_two_adas) is None
    assert suggested(voices("Ada Byron", "Bob Example"), teams=with_two_adas)["onTeam"] == 2
    # Two others and her: two of the two others.
    assert suggested(voices("Ada Example", "Bob Example", "Carol Example")) == {
        "team": {"id": RESEARCH_ID, "name": "research", "path": RESEARCH}, "named": 2, "onTeam": 2}


def test_a_name_that_fits_several_counts_once_and_so_do_two_names_of_one_person():
    twins = [(team(), [login(ADA), {"id": "b1", "username": "bob1", "first": "Bob", "last": "One"},
                       {"id": "b2", "username": "bob2", "first": "Bob", "last": "Two"}])]
    assert suggested(voices("Bob", "Someone Else"), teams=twins) is None                    # "Bob" is one of them, not both
    assert suggested(voices("Bob", "bob1", "Someone Else"), teams=twins)["onTeam"] == 2      # one each
    one = [(team(), [login(ADA), login(BOB), {"id": "c", "username": "cee", "first": "Cee", "last": "Example"}])]
    assert suggested(voices("Bob Example", "bob", "Example, Bob"), teams=one) is None       # all three are Bob


def test_the_team_with_the_most_of_them_is_suggested_and_of_as_many_the_smaller():
    design = team(DESIGN_ID, "design", DESIGN)
    big = [login(ADA), login(BOB), login(CAROL), login(DORA), login(EZRA)]
    small = [login(ADA), login(BOB), login(CAROL)]
    # Three on design, two on research: design.
    found = suggested(voices("Bob Example", "Carol Example", "Dora Example"), teams=[(team(), small), (design, big)])
    assert (found["team"]["name"], found["onTeam"], found["named"]) == ("design", 3, 3)
    # Two on each: the team with fewer people on it, whatever the order they come in.
    for order in ([(team(), small), (design, big)], [(design, big), (team(), small)]):
        assert suggested(voices("Bob Example", "Carol Example"), teams=order)["team"]["name"] == "research"
    # As many people on each as well: by name.
    assert suggested(voices("Bob Example", "Carol Example"), teams=[(design, small), (team(), small)])["team"]["name"] == "design"


def test_a_team_turned_down_isnt_suggested_again_and_another_may_be():
    design = team(DESIGN_ID, "design", DESIGN)
    both = [(team(), [*PEOPLE, login(DORA)]), (design, [login(ADA), login(BOB), login(CAROL), login(DORA), login(EZRA)])]
    session = voices("Bob Example", "Carol Example")
    assert suggested(session, teams=both)["team"]["id"] == RESEARCH_ID
    sidecar = suggest.decline({}, RESEARCH_ID, 1000)
    assert sidecar == {"teamSuggestion": {"declined": [{"team": RESEARCH_ID, "at": 1000}]}}
    assert suggested(session, teams=both, sidecar=sidecar)["team"]["id"] == DESIGN_ID
    suggest.decline(sidecar, DESIGN_ID, 2000, moved_out=True)
    assert suggest.declined(sidecar) == {RESEARCH_ID, DESIGN_ID} and suggested(session, teams=both, sidecar=sidecar) is None
    # Turned down again, it is kept once, as the latest; at most so many are kept.
    suggest.decline(sidecar, RESEARCH_ID, 3000)
    assert sidecar["teamSuggestion"]["declined"] == [{"team": DESIGN_ID, "at": 2000, "movedOut": True}, {"team": RESEARCH_ID, "at": 3000}]
    for n in range(suggest.DECLINED_KEPT + 5):
        suggest.decline(sidecar, f"team-{n}", n)
    assert len(sidecar["teamSuggestion"]["declined"]) == suggest.DECLINED_KEPT and RESEARCH_ID not in suggest.declined(sidecar)
    # A sidecar written by hand is read for what it says, and nothing else.
    assert suggest.declined({"teamSuggestion": {"declined": [{"team": 7}, "x", {"team": "a"}]}}) == {"a"}
    assert suggest.declined({"teamSuggestion": "x"}) == suggest.declined(None) == set()


def test_an_import_brings_no_teams_turned_down():
    assert sharing.without({"teamSuggestion": {"declined": [{"team": "a", "at": 1}]}, "title": {"value": "x"}}) == {"title": {"value": "x"}}


# ---------------------------------------------------------------------------------------------
# The people on somebody's teams, from Keycloak (teams.py)


def test_the_people_on_somebodys_teams_are_read_once_a_minute_with_their_names_apart(kc, t):
    research = team_of(t, kc, "Research", by="grace")
    for name in ("linus", "barbara"):
        t.put_member(who(kc, "grace"), research["id"], kc.uid(name))
    kc.users[kc.uid("barbara")]["enabled"] = False  # (switched off: on the team, but nobody to match)
    found = t.people_on_teams(who(kc, "grace"), wait=10)
    assert [(tm.id, tm.name, tm.path) for tm, _ in found] == [(research["id"], "Research", f"{research['path']}")]
    assert sorted(found[0][1], key=lambda p: p["username"]) == [
        {"id": kc.uid("grace"), "username": "grace", "first": "Grace", "last": "Hopper"},
        {"id": kc.uid("linus"), "username": "linus", "first": "Linus", "last": "Torvalds"}]
    # Within the minute it is as it was read, unasked; Linus, on the same team, has its people unasked too.
    asked = len(kc.calls)
    kc.now += teams_module.GROUPS_FRESH - 1
    assert t.people_on_teams(who(kc, "grace"), wait=10) == found and len(kc.calls) == asked
    linus = t.people_on_teams(who(kc, "linus"), wait=10)
    assert linus == found and not [c for c in kc.calls[asked:] if "/members" in c[1]]
    # After it, the last answer at once, and Keycloak's again a moment later.
    kc.now += 1
    kc.users[kc.uid("barbara")]["enabled"] = True
    assert t.people_on_teams(who(kc, "grace"), wait=0) == found
    wait_for(lambda: len(t.people_on_teams(who(kc, "grace"), wait=0)[0][1]) == 3)


def test_only_the_teams_the_token_names_too_and_a_change_made_here_counts_at_once(kc, t):
    research = team_of(t, kc, "Research", by="grace")
    assert t.people_on_teams(who(kc, "grace", groups=[USERS]), wait=10) == []  # her token doesn't name it yet
    assert t.people_on_teams(who(kc, "linus"), wait=10) == []
    before = len(t.people_on_teams(who(kc, "grace"), wait=10)[0][1])
    t.put_member(who(kc, "grace"), research["id"], kc.uid("linus"))
    assert len(t.people_on_teams(who(kc, "grace"), wait=10)[0][1]) == before + 1
    assert [tm.name for tm, _ in t.people_on_teams(who(kc, "linus"), wait=10)] == ["Research"]
    t.remove_member(who(kc, "grace"), research["id"], kc.uid("linus"))
    assert len(t.people_on_teams(who(kc, "grace"), wait=10)[0][1]) == before


def test_without_keycloak_nothing_is_suggested_and_that_is_kept_for_a_minute(kc, t, caplog):
    team_of(t, kc, "Research", by="grace")
    kc.down = True
    assert t.people_on_teams(who(kc, "grace"), wait=10) is None
    kc.down = False
    calls = len(kc.calls)
    assert t.people_on_teams(who(kc, "grace"), wait=10) is None and len(kc.calls) == calls  # not asked again by every request...
    kc.now += teams_module.GROUPS_FRESH
    assert t.people_on_teams(who(kc, "grace"), wait=10) is None  # (...but after the minute: the last answer at once,)
    wait_for(lambda: t.people_on_teams(who(kc, "grace"), wait=0) is not None)  # and Keycloak's a moment later


def test_a_slow_keycloak_holds_up_no_list_and_so_many_are_read_at_once(kc, t):
    team_of(t, kc, "Research", by="grace")
    kc.delay = 0.3
    started = time.monotonic()
    assert t.people_on_teams(who(kc, "grace"), wait=0.05) is None
    assert time.monotonic() - started < 0.25
    wait_for(lambda: t.people_on_teams(who(kc, "grace"), wait=0) is not None, timeout=20)
    kc.delay = 0.0
    for _ in range(teams_module.WORKERS):
        assert t._readers.acquire(blocking=False)  # as many reading for others as there may be
    try:
        calls = len(kc.calls)
        assert t.people_on_teams(who(kc, "linus"), wait=1) is None and len(kc.calls) == calls
    finally:
        for _ in range(teams_module.WORKERS):
            t._readers.release()
    assert t.people_on_teams(who(kc, "linus"), wait=10) == []  # (the None before wasn't kept)


# ---------------------------------------------------------------------------------------------
# On the server: the Library's summaries and a meeting's answer


class TeamsWithPeople(TeamsHere):
    """test_team_libraries.py's teams, with the people on each as Keycloak would give them
    (people_on_teams), counted as they are asked for. ``known`` False: as Teams is before it
    has read them, when they come only to a request that waits for them."""

    def __init__(self):
        super().__init__()
        self.people = {RESEARCH_ID: [login(ADA), login(BOB), login(CAROL)],
                       DESIGN_ID: [login(ADA), login(DORA), login(EZRA)]}
        self.asked = 0
        self.known = True

    def people_on_teams(self, identity, wait=teams_module.PEOPLE_WAIT):
        self.asked += 1
        if self.down or (not self.known and not wait):
            return None
        return [(tm, tuple(self.people.get(tm.id, ()))) for tm in self.teams_of(identity)]


@pytest.fixture
def here():
    return TeamsWithPeople()


@pytest.fixture
def server(env, here):
    s = Server(env, teams=here)
    yield s
    s.close()


def meeting(server: Server, who: dict, sid: str, *names, title: str = "Planning") -> None:
    """A meeting of ``who``'s from their phone, its voices called ``names``, its audio in and
    nothing queued: as it would be moved at once."""
    data = aac_bytes(server.env.tmp, 2.0)
    session = {**phone_session(sid, title=title, notes=[]), **voices(*names)}
    r = server.phone(who, "PUT", f"/sessions/{sid}", json={"session": session, "files": {"recording-1.m4a": len(data)}})
    assert r.status_code == 200, r.text
    assert server.phone(who, "PUT", f"/sessions/{sid}/files/recording-1.m4a", content=data).status_code == 204


def listed(server: Server, who: dict) -> dict:
    r = server.ui(who, "GET", "/sessions")
    assert r.status_code == 200, r.text
    return {s["id"]: s["teamSuggestion"] for s in r.json()["sessions"]}


RESEARCH_SHOWN = {"id": RESEARCH_ID, "name": "research", "path": RESEARCH}


def test_the_library_and_a_meetings_page_suggest_the_team_of_the_people_named(server, here):
    meeting(server, ADA, SIDS[0], "Bob Example", "Carol Example", "Ada Example", title="Research sync")
    meeting(server, ADA, SIDS[1], "Bob Example", "Somebody Else", title="With one of them")
    meeting(server, ADA, SIDS[2], title="Nobody named")
    here.asked = 0
    assert listed(server, ADA_ON_RESEARCH) == {SIDS[0]: {"team": RESEARCH_SHOWN, "named": 2, "onTeam": 2}, SIDS[1]: None, SIDS[2]: None}
    # The people on her teams are asked for once for the whole list, however many meetings it has.
    assert here.asked == 1
    d = server.ui(ADA_ON_RESEARCH, "GET", f"/sessions/{SIDS[0]}").json()
    assert d["teamSuggestion"] == {"team": RESEARCH_SHOWN, "named": 2, "onTeam": 2}
    assert server.ui(ADA_ON_RESEARCH, "GET", f"/sessions/{SIDS[1]}").json()["teamSuggestion"] is None
    # Who spoke how much has nothing to do with it: no figures come with it.
    assert "statistics" not in d and set(d["teamSuggestion"]) == {"team", "named", "onTeam"}
    # Nothing moved: it is in her Library until she moves it.
    assert server.space(ADA).app.library.get(SIDS[0]) is not None
    # And moved from the suggestion as any move is: then it is the team's, and suggested nowhere.
    answer = moved(server, ADA_ON_RESEARCH, SIDS[0], to=into(d["teamSuggestion"]["team"]["id"]))
    assert answer["results"][0]["ok"] is True and answer["to"]["space"] == TKEY
    there = server.ui(ADA_ON_RESEARCH, "GET", f"/shared/{TKEY}/{SIDS[0]}").json()
    assert there["teamSuggestion"] is None and SIDS[0] not in listed(server, ADA_ON_RESEARCH)


def test_a_meetings_page_opened_first_waits_for_the_people_on_her_teams(server, here):
    meeting(server, ADA, SIDS[0], "Bob Example", "Carol Example", title="Research sync")
    # Opened from a link before any list has asked for them: its page's own answer waits for
    # them (out of the event loop), as the Library's list does, and has the suggestion at once.
    here.known = False
    assert server.ui(ADA_ON_RESEARCH, "GET", f"/sessions/{SIDS[0]}").json()["teamSuggestion"] == \
        {"team": RESEARCH_SHOWN, "named": 2, "onTeam": 2}
    # The answers of the routes that run in the event loop never wait: there it is null until
    # the people are known, and the page's next answer has it.
    r = server.ui(ADA_ON_RESEARCH, "PATCH", f"/sessions/{SIDS[0]}", json={"title": "Research sync, renamed"})
    assert r.status_code == 200 and r.json()["session"]["title"] == "Research sync, renamed" and r.json()["teamSuggestion"] is None


def test_only_the_teams_its_owner_is_on_are_suggested(server, here):
    meeting(server, ADA, SIDS[0], "Dora Example", "Ezra Example")
    # Design's people, but her token doesn't name design: no team of hers has them.
    assert listed(server, ADA_ON_RESEARCH) == {SIDS[0]: None}
    assert listed(server, ADA_ON_BOTH)[SIDS[0]]["team"]["name"] == "design"
    # Bob, on research alone, with research's people in a meeting of his: research; Boss, on no team, nothing.
    meeting(server, BOB, SIDS[1], "Ada Example", "Carol Example")
    assert listed(server, BOB_ON_RESEARCH)[SIDS[1]] == {"team": RESEARCH_SHOWN, "named": 2, "onTeam": 2}
    meeting(server, BOSS, SIDS[2], "Ada Example", "Carol Example", "Bob Example")
    assert listed(server, BOSS) == {SIDS[2]: None}
    # With teams that can't be had just now, nothing, and the Library as it is.
    here.down = True
    assert listed(server, ADA_ON_BOTH) == {SIDS[0]: None}


def test_nobody_but_its_owner_in_their_own_library_is_suggested_anything(server, here):
    meeting(server, ADA, SIDS[0], "Bob Example", "Carol Example")
    assert server.ui(ADA_ON_RESEARCH, "PUT", f"/sessions/{SIDS[0]}/sharing", json={"shares": [person(BOB, "editor")]}).status_code == 200
    # Bob, an editor of it, who is on research with them; Boss, an admin opening it.
    for whom in (BOB_ON_RESEARCH, BOSS):
        r = server.ui(whom, "GET", f"/shared/{key(ADA)}/{SIDS[0]}")
        assert r.status_code == 200 and r.json()["teamSuggestion"] is None, whom["preferred_username"]
    # Nor may anybody but her turn it down, through the shared routes or as an admin.
    for whom in (BOB_ON_RESEARCH, BOSS):
        r = server.ui(whom, "DELETE", f"/shared/{key(ADA)}/{SIDS[0]}/team-suggestion/{RESEARCH_ID}")
        assert r.status_code in (403, 404), r.text
    assert server.space(ADA).app.library.get(SIDS[0]).sidecar.get("teamSuggestion") is None
    # In the team's library, its meetings go nowhere: neither its list nor its members' pages say anything.
    moved(server, ADA_ON_RESEARCH, SIDS[0], to=into())
    teams = server.ui(BOB_ON_RESEARCH, "GET", "/team-libraries").json()["teams"]
    (shown,) = [s for tm in teams for s in tm["sessions"]]
    assert "teamSuggestion" not in shown
    assert server.ui(BOB_ON_RESEARCH, "GET", f"/shared/{TKEY}/{SIDS[0]}").json()["teamSuggestion"] is None


def test_the_single_user_app_and_a_server_without_teams_suggest_nothing(env, tmp_path):
    env.sync_with_audio()
    env.wait_jobs()
    (one,) = env.client.get("/ui/api/sessions").json()["sessions"]
    assert "teamSuggestion" not in one
    plain = Server(Env(tmp_path / "plain"))
    try:
        meeting(plain, ADA, SIDS[0], "Bob Example", "Carol Example")
        assert listed(plain, ADA_ON_RESEARCH) == {SIDS[0]: None}
        r = plain.ui(ADA_ON_RESEARCH, "GET", f"/sessions/{SIDS[0]}")
        assert r.json()["teamSuggestion"] is None
    finally:
        plain.close()
        plain.env.close()


def test_not_this_one_is_kept_in_the_sidecar_and_isnt_undone_by_new_names(server, here):
    meeting(server, ADA, SIDS[0], "Bob Example", "Carol Example", "Dora Example", "Ezra Example")
    # Two on each team, and as many people on each: by name.
    assert listed(server, ADA_ON_BOTH)[SIDS[0]]["team"]["name"] == "design"
    r = server.ui(ADA_ON_BOTH, "DELETE", f"/sessions/{SIDS[0]}/team-suggestion/{DESIGN_ID}")
    assert r.status_code == 200, r.text
    # The other team the names fit is suggested now.
    assert r.json() == {"teamSuggestion": {"team": RESEARCH_SHOWN, "named": 4, "onTeam": 2}}
    entry = server.space(ADA).app.library.get(SIDS[0])
    assert [d["team"] for d in json.loads((entry.folder / SIDECAR).read_text())["teamSuggestion"]["declined"]] == [DESIGN_ID]
    assert "teamSuggestion" not in json.loads((entry.folder / "session.json").read_text())  # (the phone's file says nothing of it)
    r = server.ui(ADA_ON_BOTH, "DELETE", f"/sessions/{SIDS[0]}/team-suggestion/{RESEARCH_ID}")
    assert r.json() == {"teamSuggestion": None} and listed(server, ADA_ON_BOTH)[SIDS[0]] is None
    # Names given later, even more of design's people, don't bring it back.
    assert server.ui(ADA_ON_BOTH, "PUT", f"/sessions/{SIDS[0]}/voices/1000", json={"name": "Dora"}).status_code == 200
    assert listed(server, ADA_ON_BOTH)[SIDS[0]] is None
    assert server.ui(ADA_ON_BOTH, "GET", f"/sessions/{SIDS[0]}").json()["teamSuggestion"] is None
    # What isn't a team's id, or a meeting that isn't there, is refused.
    assert server.ui(ADA_ON_BOTH, "DELETE", f"/sessions/{SIDS[0]}/team-suggestion/not_an_id").status_code == 400
    assert server.ui(ADA_ON_BOTH, "DELETE", f"/sessions/{SIDS[0]}/team-suggestion/{'a' * 65}").status_code == 400
    assert server.ui(ADA_ON_BOTH, "DELETE", f"/sessions/ffffffffffff/team-suggestion/{RESEARCH_ID}").status_code == 404


def test_a_meeting_moved_out_of_a_team_isnt_suggested_to_go_back(server, here):
    meeting(server, ADA, SIDS[0], "Bob Example", "Carol Example")
    moved(server, ADA_ON_RESEARCH, SIDS[0], to=into())
    answer = moved(server, ADA_ON_RESEARCH, (TKEY, SIDS[0]), to={"library": True})
    assert answer["results"][0]["ok"] is True
    assert listed(server, ADA_ON_RESEARCH) == {SIDS[0]: None}
    declined = server.space(ADA).app.library.get(SIDS[0]).sidecar["teamSuggestion"]["declined"]
    assert [(d["team"], d.get("movedOut")) for d in declined] == [(RESEARCH_ID, True)]


def test_nothing_is_suggested_for_a_meeting_that_couldnt_be_moved_just_now(server, here, monkeypatch):
    meeting(server, ADA, SIDS[0], "Bob Example", "Carol Example")
    monkeypatch.setattr(Spaces, "move_refused", lambda self, source, entry, streams=True: MovedRefused("a job of it is queued or running"))
    assert listed(server, ADA_ON_RESEARCH) == {SIDS[0]: None}
    assert server.ui(ADA_ON_RESEARCH, "GET", f"/sessions/{SIDS[0]}").json()["teamSuggestion"] is None
    monkeypatch.undo()
    assert listed(server, ADA_ON_RESEARCH)[SIDS[0]]["team"] == RESEARCH_SHOWN

