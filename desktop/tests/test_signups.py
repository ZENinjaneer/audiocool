"""Sign-up (signups.py): people who sign up themselves at the provider wait in a group of their
own until an admin lets them in, through the teams client, or turns them away. What a sign-up is
shown (the waiting page, and nothing of anybody's), who counts as one (not somebody who has left
the users group), an admin's list, Let in and Turn away, the count beside an admin's account, and
the settings. Keycloak is test_keycloak_teams.py's stand-in with the waiting group and what
docs/deploy/keycloak.md ("Sign-up's permissions") lets the teams client do besides; the provider's
keys and tokens are test_auth.py's; the people are invented, and their addresses are at the invented
domains of the tests (audiocool.test, example.com)."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import time
import types

import pytest

from audiocool_desktop import auth, signups
from audiocool_desktop import teams as teams_module
from audiocool_desktop.__main__ import main
from audiocool_desktop.spaces import Spaces, space_key
from conftest import wait_for
from test_auth import ADMINS, ISSUER, USERS, settings, token
from test_keycloak_teams import ADA, GRACE, MALLORY, PARENT, FakeKeycloak, made, refused, secret_file, team_settings, who  # noqa: F401
from test_refused import NAVIGATION
from test_spaces import Server

WAITING = "/audiocool-signups"
SIGNOUT = "https://audiocool.example.com/oauth2/sign_out?rd=%2F"
#: The people of the server's tests, as their tokens name them: ada an admin, grace in the users group.
ADA_T = {"sub": ADA, "preferred_username": "ada", "name": "Ada Lovelace", "groups": [USERS, ADMINS]}
GRACE_T = {"sub": GRACE, "preferred_username": "grace", "name": "Grace Hopper", "groups": [USERS]}


class SignupKeycloak(FakeKeycloak):
    """test_keycloak_teams' Keycloak with the waiting group (the realm's default group, so every
    sign-up is in it) and what docs/deploy/keycloak.md ("Sign-up's permissions") gives the teams
    client besides: the membership of the users group, and of the waiting group's people, whose
    groups it may change as it may those of the users group's people. The waiting group itself it
    can't change."""

    def __init__(self):
        super().__init__()
        self.waiting = self.add_group("audiocool-signups")
        self.no_manage.add(self.waiting)
        self.no_membership.discard(self.users_group)
        self.made_at = 1_766_300_000_000

    def add_signup(self, username: str, first: str | None = None, last: str | None = None, email: str | None = None,
                   enabled: bool = True, uid: str | None = None) -> str:
        """Somebody who signed up on the sign-in page: in the waiting group, their address
        unproved, made a minute after the one before."""
        uid = self.add_user(username, [self.waiting], first, last, enabled=enabled, uid=uid)
        self.users[uid].update(email=email or f"{username}@audiocool.test", emailVerified=False, createdTimestamp=self.made_at)
        self.made_at += 60_000
        return uid

    def route(self, method: str, path: str, query: dict, body):
        if (m := re.fullmatch(r"/users/([^/]+)/groups/([^/]+)", path)) and method in ("PUT", "DELETE"):
            uid, gid = m.groups()
            if uid not in self.users:
                return 404, {"error": "User not found"}
            if (uid, self.users_group) not in self.member and (uid, self.waiting) not in self.member:
                return 403, {"error": "HTTP 403 Forbidden"}  # manage-group-membership: the users group's and the waiting group's people
            if gid not in self.groups:
                return 404, {"error": "Group not found"}
            if gid in self.no_membership:
                return 403, {"error": "HTTP 403 Forbidden"}
            (self.member.add if method == "PUT" else self.member.discard)((uid, gid))
            return 204, None
        return super().route(method, path, query, body)


class Signed:
    """The spaces of a server, as sign-up looks at them: those of the subjects given have been
    signed in to."""

    def __init__(self, *subjects: str):
        self.subjects = list(subjects)

    def all(self):
        return [types.SimpleNamespace(profile={"subject": s, "username": f"someone-{i}"}) for i, s in enumerate(self.subjects)]


@pytest.fixture
def kc():
    return SignupKeycloak()


@pytest.fixture
def t(kc, secret_file):
    return made(kc, secret_file)


def signups_of(kc, t, home, spaces=None) -> signups.Signups:
    return signups.Signups(signups.Settings(WAITING), t, spaces if spaces is not None else Signed(), home, clock=lambda: kc.now)


@pytest.fixture
def s(kc, t, tmp_path):
    return signups_of(kc, t, tmp_path / "home")


def refused_setting(words: str):
    """A SettingsError whose words have ``words`` in them."""
    return pytest.raises(auth.SettingsError, match=re.escape(words))


def signup_token(kc, username: str, groups=None, **more) -> dict:
    """What the token of somebody who signed up says: their groups as Keycloak has them (by
    default), their address unproved."""
    uid = kc.uid(username)
    return {"sub": uid, "preferred_username": username, "name": None, "email": f"{username}@audiocool.test", "email_verified": False,
            "groups": kc.paths_of(uid) if groups is None else groups, **more}


def identity_of(claims: dict) -> auth.Identity:
    return auth.Identity(subject=claims["sub"], username=claims["preferred_username"], name=claims.get("name"), email=None,
                         groups=tuple(claims.get("groups", ())), admin=False, client="audiocool", issuer=ISSUER)


# -- the settings ------------------------------------------------------------------------------------


def test_sign_up_is_off_without_its_setting(secret_file):
    assert signups.Settings.from_env({}, settings(), team_settings(secret_file)) is None
    assert signups.Settings.from_env({"AUDIOCOOL_TEAMS_CLIENT_ID": "audiocool-teams"}, settings(), team_settings(secret_file)) is None


def test_sign_up_needs_sign_in_and_the_teams_client(secret_file):
    env = {"AUDIOCOOL_SIGNUP_GROUP": WAITING}
    with refused_setting("needs sign-in through a provider"):
        signups.Settings.from_env(env, None, team_settings(secret_file))
    with refused_setting("needs the teams client"):
        signups.Settings.from_env(env, settings(), None)
    assert signups.Settings.from_env(env, settings(), team_settings(secret_file)) == signups.Settings(WAITING)


def test_the_waiting_group_is_a_full_path_and_none_of_the_others_nor_above_or_under_one(secret_file):
    teams_ = team_settings(secret_file)
    assert signups.Settings.from_env({"AUDIOCOOL_SIGNUP_GROUP": "/audiocool-signups/"}, settings(), teams_).group == WAITING
    for group, words in (("", "is empty"), ("audiocool-signups", "isn't a group's full path"), (USERS, "the users group"),
                         (USERS + "/signups", "the users group"), (ADMINS, "the admins group"), (ADMINS + "/x", "the admins group"),
                         (PARENT, "teams' parent group"), (PARENT + "/signups", "teams' parent group")):
        with refused_setting(words):
            signups.Settings.from_env({"AUDIOCOOL_SIGNUP_GROUP": group}, settings(), teams_)
    # Above one of them: the users group under the waiting group.
    with refused_setting("the users group"):
        signups.Settings.from_env({"AUDIOCOOL_SIGNUP_GROUP": "/org"}, settings(users_group="/org/audiocool-users"),
                                  team_settings(secret_file, users_group="/org/audiocool-users"))


def test_an_unknown_sign_up_setting_stops_it(secret_file):
    with refused_setting("unknown setting AUDIOCOOL_SIGNUP_DOMAINS"):
        signups.Settings.from_env({"AUDIOCOOL_SIGNUP_GROUP": WAITING, "AUDIOCOOL_SIGNUP_DOMAINS": "example.com"}, settings(),
                                  team_settings(secret_file))


def test_the_server_stops_on_sign_up_settings_it_cant_take(tmp_path, monkeypatch, capsys, secret_file):
    monkeypatch.setattr("audiocool_desktop.teams.Teams.audit_soon", lambda self: None)
    for name, value in (("AUDIOCOOL_OIDC_ISSUER", ISSUER), ("AUDIOCOOL_OIDC_AUDIENCE", "audiocool"), ("AUDIOCOOL_OIDC_USERS_GROUP", USERS),
                        ("AUDIOCOOL_SIGNUP_GROUP", WAITING)):
        monkeypatch.setenv(name, value)
    assert main(["--home", str(tmp_path / "home"), "--port", "1"]) == 2
    assert "Sign-up (AUDIOCOOL_SIGNUP_*) needs sign-in through a provider (AUDIOCOOL_OIDC_*) and the teams client" in capsys.readouterr().err
    monkeypatch.setenv("AUDIOCOOL_TEAMS_CLIENT_ID", "audiocool-teams")
    monkeypatch.setenv("AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE", str(secret_file))
    monkeypatch.setenv("AUDIOCOOL_SIGNUP_GROUP", USERS + "/waiting")
    assert main(["--home", str(tmp_path / "home"), "--port", "1"]) == 2
    err = capsys.readouterr().err
    assert "Can't take sign-ups: AUDIOCOOL_SIGNUP_GROUP: the waiting group /audiocool-users/waiting can't be the users group" in err
    assert "Port 1" not in err and not (tmp_path / "home").exists()
    monkeypatch.setenv("AUDIOCOOL_SIGNUP_GROUP", WAITING)
    assert main(["--home", str(tmp_path / "home"), "--port", "1"]) == 2  # (port 1 isn't this account's: it stops there)
    assert "Port 1" in capsys.readouterr().err



# -- who is a sign-up, from the token alone --------------------------------------------------------------


def test_a_sign_up_is_told_from_their_token_without_asking_keycloak(kc, s):
    kim = kc.add_signup("kim")
    assert s.standing(identity_of(signup_token(kc, "kim"))) == "waiting"
    # In a group under the waiting group: in it, by sign-in's rule.
    assert s.standing(identity_of(signup_token(kc, "kim", groups=[WAITING + "/2026"]))) == "waiting"
    for groups in ([], ["/other-team"], ["/audiocool-signups-old"]):
        assert s.standing(identity_of(signup_token(kc, "kim", groups=groups))) is None, groups
    assert s.standing(identity_of({"sub": kim, "preferred_username": "service-account-x", "groups": [WAITING]})) is None
    assert kc.calls == []


def test_somebody_who_has_signed_in_here_before_is_no_sign_up(kc, t, tmp_path):
    kim = kc.add_signup("kim")
    s = signups_of(kc, t, tmp_path / "home", Signed(kim))
    # (They were let in once, and have left the users group since: refused as before, not listed.)
    assert s.standing(identity_of(signup_token(kc, "kim"))) is None
    assert s.listing(who(kc, "ada")) == {"waiting": [], "turnedAway": []}
    with refused(signups.NotFound, signups.NOBODY):
        s.let_in(who(kc, "ada"), kim)
    # A space the copy-in tool made for them, that nobody has signed in to, is nobody's yet.
    copied = types.SimpleNamespace(all=lambda: [types.SimpleNamespace(profile={"subject": kim, "username": None, "copiedFor": "kim"})])
    assert signups_of(kc, t, tmp_path / "home", copied).standing(identity_of(signup_token(kc, "kim"))) == "waiting"


# -- an admin's list ----------------------------------------------------------------------------------


def test_an_admin_lists_who_waits_oldest_first_with_their_names_addresses_and_when(kc, s):
    kim = kc.add_signup("kim", "Kim", "Example")
    pat = kc.add_signup("pat", email="pat@example.com")
    made_at = {u: kc.users[u]["createdTimestamp"] for u in (kim, pat)}
    assert s.listing(who(kc, "ada")) == {"waiting": [
        {"id": kim, "username": "kim", "name": "Kim Example", "email": "kim@audiocool.test", "createdAt": made_at[kim]},
        {"id": pat, "username": "pat", "name": None, "email": "pat@example.com", "createdAt": made_at[pat]}], "turnedAway": []}
    assert kc.changes() == []


def test_who_isnt_a_sign_up_isnt_listed(kc, s):
    kim = kc.add_signup("kim")
    kc.add_signup("off", enabled=False)                       # switched off at Keycloak
    kc.add_signup("service-account-reports")                  # a client's service account (the realm's default group)
    half = kc.add_signup("half")
    kc.member.add((half, kc.users_group))                     # let in already (a Let in that stopped half way)
    boss = kc.add_signup("boss")
    kc.member.add((boss, kc.admins_group))                    # an admin
    assert [p["id"] for p in s.listing(who(kc, "ada"))["waiting"]] == [kim]


def test_only_an_admin_by_keycloak_now_lists_lets_in_or_turns_away(kc, s):
    kim = kc.add_signup("kim")
    with refused(signups.Forbidden, "only an admin of this server can do that"):
        s.listing(who(kc, "grace"))
    # An admin by their token, whom Keycloak no longer has in the admins group.
    kc.member.discard((ADA, kc.admins_group))
    for work in (s.listing, lambda w: s.let_in(w, kim), lambda w: s.turn_away(w, kim)):
        with refused(signups.Forbidden, "only an admin of this server can do that"):
            work(who(kc, "ada", admin=True))
    assert kc.changes() == [] and not s.record.path.exists()


# -- Let in --------------------------------------------------------------------------------------


def test_let_in_puts_them_in_the_users_group_then_out_of_the_waiting_one(kc, s, t):
    kim = kc.add_signup("kim", "Kim", "Example")
    pat = kc.add_signup("pat")
    t.logins(who(kc, "grace"), "kim")  # (the login search keeps the users group's people for a while)
    got = s.let_in(who(kc, "ada"), kim)
    assert kc.paths_of(kim) == [USERS] and kc.changes() == [("PUT", f"/users/{kim}/groups/{kc.users_group}"),
                                                             ("DELETE", f"/users/{kim}/groups/{kc.waiting}")]
    assert got["letIn"] == {"id": kim, "username": "kim", "name": "Kim Example", "email": "kim@audiocool.test",
                            "createdAt": kc.users[kim]["createdTimestamp"]}
    assert [p["id"] for p in got["waiting"]] == [pat] and got["turnedAway"] == []
    # Their next token names the users group, and the teams' login search finds them at once.
    assert auth.in_group(kc.paths_of(kim), USERS)
    assert [p["username"] for p in t.logins(who(kc, "grace"), "kim")["people"]] == ["kim"]


def test_let_in_takes_nobody_who_isnt_waiting(kc, s):
    off = kc.add_signup("off", enabled=False)
    robot = kc.add_signup("service-account-reports")
    boss = kc.add_signup("boss")
    kc.member.add((boss, kc.admins_group))
    for user in (MALLORY, GRACE, ADA, off, robot, boss, "5b0a0000-0000-4000-8000-000000000000", "../users", "", None, 7):
        with refused(signups.NotFound, signups.NOBODY):
            s.let_in(who(kc, "ada"), user)
        with refused(signups.NotFound, signups.NOBODY):
            s.turn_away(who(kc, "ada"), user)
    assert kc.changes() == [] and not s.record.path.exists()


def test_a_let_in_that_stopped_half_way_is_finished(kc, s):
    kim = kc.add_signup("kim")
    kc.member.add((kim, kc.users_group))
    s.let_in(who(kc, "ada"), kim)
    assert kc.paths_of(kim) == [USERS] and kc.changes() == [("DELETE", f"/users/{kim}/groups/{kc.waiting}")]


def test_a_let_in_that_keycloak_refuses_changes_nothing_here(kc, s):
    kim = kc.add_signup("kim")
    s.turn_away(who(kc, "ada"), kim)
    kc.answers[("PUT", f"/users/{kim}/groups/{kc.users_group}")] = (403, {"error": "HTTP 403 Forbidden"})
    with refused(signups.TeamsError, "Keycloak didn't let AudioCool do that"):
        s.let_in(who(kc, "ada"), kim)
    assert kc.paths_of(kim) == [WAITING] and s.record.turned_away(kim) is not None


# -- Turn away -------------------------------------------------------------------------------------


def test_turn_away_is_written_down_here_and_changes_nothing_at_keycloak(kc, s, t, tmp_path):
    kim = kc.add_signup("kim")
    pat = kc.add_signup("pat")
    before = int(time.time() * 1000)
    got = s.turn_away(who(kc, "ada"), kim)
    assert kc.changes() == [] and kc.paths_of(kim) == [WAITING]
    assert [p["id"] for p in got["waiting"]] == [pat]
    (away,) = got["turnedAway"]
    assert away["id"] == kim and away["by"] == "ada" and before <= away["at"] <= int(time.time() * 1000)
    assert s.standing(identity_of(signup_token(kc, "kim"))) == "turned-away"
    # Kept in the settings folder, for the owner of the server's files alone, and read again at a start.
    assert oct(s.record.path.stat().st_mode & 0o777) == "0o600"
    assert json.loads(s.record.path.read_text()) == {"version": 1, "turnedAway": {kim: {"at": away["at"], "by": "ada"}}}
    again = signups_of(kc, t, tmp_path / "home")
    assert again.standing(identity_of(signup_token(kc, "kim"))) == "turned-away"
    # And an admin can still let them in, which forgets it.
    got = again.let_in(who(kc, "ada"), kim)
    assert kc.paths_of(kim) == [USERS] and got["turnedAway"] == [] and again.record.turned_away(kim) is None
    assert json.loads(again.record.path.read_text()) == {"version": 1, "turnedAway": {}}


def test_who_keycloak_no_longer_has_is_forgotten(kc, s):
    kim = kc.add_signup("kim")
    s.turn_away(who(kc, "ada"), kim)
    del kc.users[kim]
    kc.member = {(u, g) for u, g in kc.member if u != kim}
    assert s.listing(who(kc, "ada")) == {"waiting": [], "turnedAway": []} and s.record.all() == {}


def test_a_record_that_cant_be_read_is_nobody_turned_away(tmp_path, caplog):
    path = tmp_path / "signups.json"
    path.write_text("{not json")
    with caplog.at_level(logging.WARNING, "audiocool_desktop.signups"):
        assert signups.Record(path).all() == {}
    assert "can't be read" in caplog.text
    path.write_text(json.dumps({"version": 1, "turnedAway": {"../x": {"at": 1, "by": "ada"}, "abc": "no", "ok-1": {"at": "x", "by": 3}}}))
    assert signups.Record(path).all() == {"ok-1": {"at": None, "by": None}}


# -- the count ------------------------------------------------------------------------------------


def test_the_count_is_read_in_a_thread_of_its_own_and_never_waited_on(kc, s):
    kc.add_signup("kim")
    kc.add_signup("pat")
    kc.delay = 0.3
    started = time.monotonic()
    assert s.count() is None and time.monotonic() - started < 0.2
    assert wait_for(lambda: s.count() == 2, timeout=10)
    calls = len(kc.calls)
    assert s.count() == 2 and len(kc.calls) == calls  # (kept: Keycloak isn't asked again within COUNT_FRESH)
    kc.add_signup("lee")
    kc.now += signups.COUNT_FRESH + 1
    assert s.count() == 2  # the last count, while the new one is read
    assert wait_for(lambda: s.count() == 3, timeout=10)


def test_a_count_that_cant_be_had_keeps_the_last_and_waits_before_asking_again(kc, s, caplog):
    kc.add_signup("kim")
    s.count()
    assert wait_for(lambda: s.count() == 1, timeout=10)
    kc.now += signups.COUNT_FRESH + 1
    kc.down = True
    with caplog.at_level(logging.INFO, "audiocool_desktop.signups"):
        assert s.count() == 1
        assert wait_for(lambda: "couldn't be counted" in caplog.text and not s._counting, timeout=10)
    # Keycloak answers again, and somebody else has signed up: the last count stands until it is
    # COUNT_FRESH seconds old, and Keycloak isn't asked before then.
    kc.down = False
    kc.add_signup("pat")
    asked = len(kc.calls)
    assert s.count() == 1 and not s._counting and len(kc.calls) == asked
    kc.now += signups.COUNT_FRESH + 1
    s.count()
    assert wait_for(lambda: s.count() == 2, timeout=10)


def test_let_in_and_turn_away_count_again_at_once(kc, s):
    kim = kc.add_signup("kim")
    pat = kc.add_signup("pat")
    s.listing(who(kc, "ada"))
    assert s.count() == 2
    s.turn_away(who(kc, "ada"), kim)
    assert s.count() == 1
    s.let_in(who(kc, "ada"), pat)
    assert s.count() == 0


# -- through the server ----------------------------------------------------------------------------------


@pytest.fixture
def site(env, kc, t):
    """The signed-in server as the chart sets it up with sign-up on: the teams client, the waiting
    group, and Sign out at the proxy's."""
    s = signups.Signups(signups.Settings(WAITING), t, Spaces.of_app(env.app), env.home, clock=lambda: kc.now)
    server = Server(env, teams=t, signups=s, signout=SIGNOUT)
    server.signups = s
    yield server
    server.close()


def page(server: Server, claims: dict, path: str = "/"):
    return server.client.get(path, headers={"X-Forwarded-Access-Token": token(**claims), **NAVIGATION})


def links(text: str) -> dict[str, str]:
    return {m.group(1): m.group(2).replace("&amp;", "&") for m in re.finditer(r'<a id="([^"]+)" href="([^"]*)"', text)}


def test_a_sign_ups_browser_is_shown_that_they_wait_and_nothing_else(site, kc):
    kc.add_signup("kim")
    kim = signup_token(kc, "kim")
    for path in ("/", "/record", "/library"):
        r = page(site, kim, path)
        assert r.status_code == 403 and r.headers["content-type"] == "text/html; charset=utf-8", path
        assert 'id="waiting"' in r.text and "You have signed up for AudioCool" in r.text and "has still to let you in" in r.text
        # Check again is a new sign-in at the provider, through the proxy; Sign out is the page's own.
        assert links(r.text) == {"check-again": signups.CHECK_AGAIN, "sign-out": SIGNOUT}
        assert "<script" not in r.text and "/static/" not in r.text and "src=" not in r.text
        assert r.headers["cache-control"] == "no-store" and r.headers["x-frame-options"] == "DENY"
        (style,) = re.findall(r"<style>(.*?)</style>", r.text, re.S)
        policy = r.headers["content-security-policy"]
        assert f"style-src 'sha256-{base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()}'" in policy
        assert "default-src 'none'" in policy and "script-src" not in policy
    # The page's API and its files say the same in words, and no space is made for them.
    r = site.ui(kim, "GET", "/info")
    assert r.status_code == 403 and r.json() == {"error": signups.WAITING}
    r = site.client.get("/static/app.js", headers={"X-Forwarded-Access-Token": token(**kim)})
    assert r.status_code == 403 and r.text == f"AudioCool: {signups.WAITING}\n"
    assert site.spaces.get(space_key(ISSUER, kim["sub"])) is None
    assert kc.calls == []  # (nothing is asked of Keycloak for it)


def test_nothing_of_anybodys_reaches_somebody_who_hasnt_been_let_in(site, kc):
    site.sync(ADA_T, title="Mitochondria standup")
    ada_space = site.space(ADA_T).key
    site.ui(GRACE_T, "GET", "/info")
    kc.add_signup("kim")
    kim = signup_token(kc, "kim")
    bearer = {"Authorization": f"Bearer {token(**kim)}"}
    answers = [site.ui(kim, method, path) for method, path in (
        ("GET", "/sessions"), ("GET", "/sessions/a1b2c3d4e5f6"), ("GET", "/shared"), ("GET", f"/shared/{ada_space}/a1b2c3d4e5f6"),
        ("GET", "/search?q=Mitochondria"), ("GET", "/people"), ("GET", "/teams"), ("GET", "/logins?q=a"), ("GET", "/admin/accounts"),
        ("GET", "/admin/signups"), ("GET", "/settings"), ("GET", "/pair"), ("POST", "/agents/token"))]
    answers += [site.client.request(method, path, headers=bearer, **({"json": {}} if method == "POST" else {}))
                for method, path in (("GET", "/api/v1/sessions"), ("GET", "/api/v1/ping"), ("POST", "/mcp"))]
    for r in answers:
        assert r.status_code == 403 and r.json() == {"error": signups.WAITING}, (r.request.method, r.request.url)
        assert "Mitochondria" not in r.text and "ada" not in r.text and "grace" not in r.text
    assert site.spaces.get(space_key(ISSUER, kim["sub"])) is None


def test_once_let_in_their_next_sign_in_is_in(site, kc):
    kim_id = kc.add_signup("kim", "Kim", "Example")
    r = site.ui(ADA_T, "POST", f"/admin/signups/{kim_id}/let-in")
    assert r.status_code == 200 and r.json()["letIn"]["username"] == "kim" and r.json()["waiting"] == []
    # The token from before Let in still says they wait; the next one (Check again) names the users group.
    assert 'id="waiting"' in page(site, signup_token(kc, "kim", groups=[WAITING])).text
    kim = signup_token(kc, "kim")
    assert kim["groups"] == [USERS]
    r = page(site, kim)
    assert r.status_code == 200 and "<title>AudioCool Desktop</title>" in r.text
    r = site.ui(kim, "GET", "/info")
    assert r.status_code == 200 and r.json()["signedIn"]["username"] == "kim" and "signUps" not in r.json()["signedIn"]


def test_a_sign_up_turned_away_is_told_so_and_can_still_be_let_in(site, kc):
    kim_id = kc.add_signup("kim")
    r = site.ui(ADA_T, "POST", f"/admin/signups/{kim_id}/turn-away")
    assert r.status_code == 200 and r.json()["waiting"] == [] and [p["id"] for p in r.json()["turnedAway"]] == [kim_id]
    kim = signup_token(kc, "kim")
    r = page(site, kim)
    assert r.status_code == 403 and 'id="turned-away"' in r.text and "An admin has turned your sign-up away" in r.text
    assert links(r.text) == {"check-again": signups.CHECK_AGAIN, "sign-out": SIGNOUT}
    assert site.ui(kim, "GET", "/info").json() == {"error": signups.TURNED_AWAY}
    assert site.ui(ADA_T, "POST", f"/admin/signups/{kim_id}/let-in").status_code == 200
    assert page(site, signup_token(kc, "kim")).status_code == 200


def test_somebody_who_has_left_is_refused_as_before_even_in_the_waiting_group(site, kc):
    """Grace was let in, signed in, and has left the users group: whichever groups she is in, she
    gets the refusal she had, her phone's code stops, and she isn't listed."""
    code = site.code(GRACE_T)
    kc.member.discard((GRACE, kc.users_group))
    kc.member.add((GRACE, kc.waiting))
    r = page(site, {**GRACE_T, "groups": [WAITING]})
    assert r.status_code == 403 and auth.NotAllowed.public.replace("'", "&#x27;") in r.text and 'id="check-again"' not in r.text
    assert site.phone(code, "GET", "/sessions").status_code == 401
    assert site.ui(ADA_T, "GET", "/admin/signups").json() == {"waiting": [], "turnedAway": []}


def test_somebody_in_neither_group_and_not_waiting_is_refused_as_before(site, kc):
    r = page(site, {"sub": MALLORY, "preferred_username": "mallory", "groups": ["/other-team"]})
    assert r.status_code == 403 and auth.NotAllowed.public.replace("'", "&#x27;") in r.text and 'id="check-again"' not in r.text


def test_without_sign_up_a_token_of_the_waiting_group_is_refused_as_before(env, kc):
    server = Server(env, signout=SIGNOUT)
    try:
        kc.add_signup("kim")
        r = page(server, signup_token(kc, "kim"))
        assert r.status_code == 403 and auth.NotAllowed.public.replace("'", "&#x27;") in r.text and 'id="waiting"' not in r.text
        assert server.ui(ADA_T, "GET", "/admin/signups").status_code == 404
        assert "signUps" not in server.ui(ADA_T, "GET", "/info").json()["signedIn"]
    finally:
        server.close()


def test_the_admins_routes_are_an_admins_alone(site, kc):
    kim_id = kc.add_signup("kim")
    for method, path in (("GET", "/admin/signups"), ("POST", f"/admin/signups/{kim_id}/let-in"), ("POST", f"/admin/signups/{kim_id}/turn-away")):
        r = site.ui(GRACE_T, method, path)
        assert r.status_code == 403 and r.json() == {"error": "only an admin of this server can do that"}, path
    assert kc.calls == [] and kc.paths_of(kim_id) == [WAITING]
    # An admin by their token whom Keycloak no longer has as one.
    kc.member.discard((ADA, kc.admins_group))
    r = site.ui(ADA_T, "POST", f"/admin/signups/{kim_id}/let-in")
    assert r.status_code == 403 and kc.paths_of(kim_id) == [WAITING]
    # Without the header that a page on another site can't send, nothing.
    kc.member.add((ADA, kc.admins_group))
    r = site.client.post(f"/ui/api/admin/signups/{kim_id}/let-in", headers={"X-Forwarded-Access-Token": token(**ADA_T)})
    assert r.status_code == 403 and kc.paths_of(kim_id) == [WAITING]
    r = site.ui(ADA_T, "POST", "/admin/signups/not-an-id!/let-in")
    assert r.status_code == 404 and r.json() == {"error": signups.NOBODY}


def test_an_admins_page_is_told_how_many_wait_and_nobody_elses(site, kc):
    kc.add_signup("kim")
    first = site.ui(ADA_T, "GET", "/info").json()["signedIn"]
    assert "signUps" in first and first["signUps"] in (None, 1)
    assert wait_for(lambda: site.ui(ADA_T, "GET", "/info").json()["signedIn"]["signUps"] == 1, timeout=10)
    assert "signUps" not in site.ui(GRACE_T, "GET", "/info").json()["signedIn"]
    assert site.ui(ADA_T, "GET", "/settings").json()["signedIn"]["signUps"] == 1


def test_keycloak_out_of_reach_is_a_503_for_the_admin_in_words_the_page_shows(site, kc):
    kc.add_signup("kim")
    kc.down = True
    r = site.ui(ADA_T, "GET", "/admin/signups")
    assert r.status_code == 503 and r.json() == {"error": teams_module.UNAVAILABLE}
