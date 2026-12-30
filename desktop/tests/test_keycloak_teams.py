"""Teams kept as Keycloak groups (teams.py): the settings, the admin API's client, the rules, and
the routes on the signed-in server. Keycloak is a stand-in (FakeKeycloak) with the permissions
docs/deploy/keycloak.md ("The teams client's permissions") gives the teams client, so nothing goes
over the network but the one check of the HTTP client itself, against a server on this computer's
loopback. (test_teams.py is another thing: Microsoft Teams' meetings.)"""

from __future__ import annotations

import contextlib
import http.server
import json
import logging
import re
import secrets
import threading
import time
import urllib.parse
import uuid

import anyio
import anyio.to_thread
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from audiocool_desktop import auth, teams
from audiocool_desktop.__main__ import main
from audiocool_desktop.server import create_app
from test_auth import ADMINS, ISSUER, USERS, Provider, settings, token

SECRET = "the-teams-client-secret-" + secrets.token_hex(8)
ADA = "0f8fad5b-d9cb-469f-a165-70867728950e"      # test_auth's token() is hers unless told otherwise
GRACE = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
MALLORY = "9b2d4b4e-3e7a-4d6b-8b44-8f1d5c4b2a10"
PARENT = "/audiocool-teams"
UI = {"X-AudioCool": "1"}


class FakeKeycloak:
    """Keycloak's token endpoint and the parts of its admin API that teams.py uses, for the realm
    "example", with the fine-grained permissions docs/deploy/keycloak.md ("The teams client's
    permissions") gives the teams client: it sees every group and their members, and the logins
    that are in a group; it changes the memberships of the users group's own people only; it makes
    and deletes groups, but not the users or admins group; and it changes the members of no group of
    those two, nor of the parent. A group keeps its attributes and the roles it carries
    (``roles``: realm roles, and "client/role" for a client's), and Keycloak's search by attribute
    (``GET /groups?q=``) answers with each match under its ancestors, as Keycloak 26.8 does.
    ``send`` stands in for teams.http_send."""

    def __init__(self):
        self.groups: dict[str, dict] = {}
        self.users: dict[str, dict] = {}
        self.member: set[tuple[str, str]] = set()
        self.secret = SECRET
        self.tokens: dict[str, float] = {}
        self.issued: list[str] = []
        self.now = 0.0
        self.calls: list[tuple[str, str]] = []
        self.token_requests = 0
        self.down = False
        self.refuse_admin_tokens = False
        self.delay = 0.0
        self.answers: dict[tuple[str, str], tuple[int, dict | None]] = {}  # answered instead, once
        self.users_group = self.add_group("audiocool-users")
        self.admins_group = self.add_group("audiocool-admins")
        self.parent = self.add_group("audiocool-teams")
        self.other = self.add_group("other-team")
        self.no_manage = {self.users_group, self.admins_group}
        self.no_membership = {self.users_group, self.admins_group, self.parent}
        self.add_user("ada", [self.users_group, self.admins_group], "Ada", "Lovelace", uid=ADA)
        self.add_user("grace", [self.users_group], "Grace", "Hopper", uid=GRACE)
        self.add_user("mallory", [self.other], uid=MALLORY)
        self.add_user("linus", [self.users_group], "Linus", "Torvalds")
        self.add_user("barbara", [self.users_group], "Barbara", "Liskov")

    # The realm.

    def add_group(self, name: str, parent: str | None = None, attributes: dict | None = None, roles=()) -> str:
        gid = str(uuid.uuid4())
        self.groups[gid] = {"name": name, "parent": parent, "attributes": dict(attributes or {}), "roles": list(roles)}
        return gid

    def add_user(self, username: str, groups=(), first=None, last=None, enabled=True, uid=None) -> str:
        uid = uid or str(uuid.uuid4())
        self.users[uid] = {"id": uid, "username": username, "firstName": first, "lastName": last,
                           "email": f"{username}@example.com", "enabled": enabled, "emailVerified": True}
        for gid in groups:
            self.member.add((uid, gid))
        return uid

    def uid(self, username: str) -> str:
        return next(u for u, rep in self.users.items() if rep["username"] == username)

    def path(self, gid: str) -> str:
        g = self.groups[gid]
        return (self.path(g["parent"]) if g["parent"] else "") + "/" + g["name"]

    def gid(self, path: str) -> str | None:
        return next((g for g in self.groups if self.path(g) == path), None)

    def paths_of(self, uid: str) -> list[str]:
        return sorted(self.path(g) for u, g in self.member if u == uid)

    def members_of(self, path: str) -> list[str]:
        gid = self.gid(path)
        return sorted(self.users[u]["username"] for u, g in self.member if g == gid)

    def changes(self) -> list[tuple[str, str]]:
        return [(m, p) for m, p in self.calls if m != "GET"]

    def rep(self, gid: str, full: bool = False, roles: bool = False) -> dict:
        """A group as Keycloak 26.8 shows it to the teams client: in full, with its attributes,
        and with its roles only where ``roles`` (its list of the top level and its searches show
        them; a group's own, its children and a group by path have them empty)."""
        g = self.groups[gid]
        out = {"id": gid, "name": g["name"], "path": self.path(gid), "subGroupCount": len(self.children(gid)), "subGroups": [],
               "access": {"view": True, "viewMembers": True, "manageMembers": False, "manage": gid not in self.no_manage,
                          "manageMembership": gid not in self.no_membership}}
        if g["parent"]:
            out["parentId"] = g["parent"]
        if full:
            clients: dict[str, list[str]] = {}
            for role in (r for r in g["roles"] if "/" in r and roles):
                clients.setdefault(role.split("/")[0], []).append(role.split("/", 1)[1])
            out.update({"attributes": {k: list(v) for k, v in g["attributes"].items()},
                        "realmRoles": [r for r in g["roles"] if "/" not in r and roles], "clientRoles": clients})
        return out

    def searched(self, query: dict, full: bool) -> list[dict]:
        """GET /groups?q= (the groups with each attribute of q, "key:value ...") or ?search= (by
        name, any part of it and case aside, or exactly), a page of them at any depth, each under
        its ancestors (brief), as Keycloak 26.8 answers."""
        if "q" in query:
            wanted = [pair.split(":", 1) for pair in query["q"].split()]
            found = [g for g in self.groups if all(v in self.groups[g]["attributes"].get(k, []) for k, v in wanted)]
        else:
            s, name = query["search"], (lambda g: self.groups[g]["name"])
            found = [g for g in self.groups if (name(g) == s if query.get("exact") == "true" else s.lower() in name(g).lower())]
        first = int(query.get("first", 0))
        matches = sorted(found, key=self.path)[first:first + int(query.get("max", 100))]
        roots: list[dict] = []
        shown: dict[str, dict] = {}
        for match in matches:
            chain, g = [], match
            while g:
                chain.insert(0, g)
                g = self.groups[g]["parent"]
            above = roots
            for g in chain:
                if g not in shown:
                    shown[g] = self.rep(g, full and g == match, roles=True)
                    above.append(shown[g])
                above = shown[g]["subGroups"]
        return roots

    def children(self, gid: str) -> list[str]:
        return sorted((c for c, g in self.groups.items() if g["parent"] == gid), key=lambda c: self.groups[c]["name"])

    def visible(self, uid: str) -> bool:
        return any(u == uid for u, _ in self.member)

    # HTTP.

    def send(self, method: str, url: str, headers: dict, body: bytes | None, timeout: float):
        assert timeout <= teams.TIMEOUT
        if self.delay:
            time.sleep(self.delay)
        if self.down:
            raise OSError("[Errno 111] Connection refused")
        parts = urllib.parse.urlsplit(url)
        assert parts.scheme == "https" and parts.netloc == "sso.example.com"
        if parts.path == "/realms/example/protocol/openid-connect/token":
            self.token_requests += 1
            form = dict(urllib.parse.parse_qsl(body.decode()))
            if form == {"grant_type": "client_credentials", "client_id": "audiocool-teams", "client_secret": self.secret}:
                tok = secrets.token_urlsafe(24)
                self.tokens[tok] = self.now + 300
                self.issued.append(tok)
                return 200, json.dumps({"access_token": tok, "expires_in": 300, "token_type": "Bearer", "scope": "kc-admin-api"}).encode()
            return 401, json.dumps({"error": "unauthorized_client", "error_description": "Invalid client or Invalid client credentials"}).encode()
        prefix = "/admin/realms/example"
        if not parts.path.startswith(prefix + "/"):
            return 404, b""
        path = parts.path[len(prefix):]
        self.calls.append((method, path))
        tok = headers.get("Authorization", "").removeprefix("Bearer ")
        if self.refuse_admin_tokens or self.tokens.get(tok, -1.0) < self.now:
            return 401, json.dumps({"error": "HTTP 401 Unauthorized"}).encode()
        if (method, path) in self.answers:
            status, answer = self.answers.pop((method, path))
            return status, json.dumps(answer).encode() if answer is not None else b""
        status, answer = self.route(method, path, dict(urllib.parse.parse_qsl(parts.query)), json.loads(body) if body else None)
        return status, json.dumps(answer).encode() if answer is not None else b""

    def route(self, method: str, path: str, query: dict, body):
        def page(items, default):
            first, most = int(query.get("first", 0)), int(query.get("max", default))
            return items[first:first + most]

        if path == "/groups" and method == "GET":
            full = query.get("briefRepresentation") == "false"
            if "q" in query or query.get("search"):
                return 200, self.searched(query, full)
            tops = sorted((g for g in self.groups if not self.groups[g]["parent"]), key=lambda g: self.groups[g]["name"])
            return 200, [self.rep(g, full, roles=True) for g in page(tops, 100)]
        if m := re.fullmatch(r"/group-by-path/(.+)", path):
            gid = self.gid("/" + "/".join(urllib.parse.unquote(s) for s in m.group(1).split("/")))
            return (200, self.rep(gid, True)) if gid else (404, {"error": "Group path does not exist"})
        if m := re.fullmatch(r"/groups/([^/]+)", path):
            gid = m.group(1)
            if gid not in self.groups:
                return 404, {"error": "Could not find group by id"}
            if method == "GET":
                return 200, self.rep(gid, True)
            if method == "DELETE":
                if gid in self.no_manage:
                    return 403, {"error": "HTTP 403 Forbidden"}
                gone = [gid]
                for g in gone:
                    gone += self.children(g)
                for g in gone:
                    del self.groups[g]
                self.member = {(u, g) for u, g in self.member if g not in gone}
                return 204, None
        if m := re.fullmatch(r"/groups/([^/]+)/children", path):
            gid = m.group(1)
            if gid not in self.groups:
                return 404, {"error": "Could not find group by id"}
            if method == "GET":
                found = self.children(gid)
                if "search" in query:
                    s = query["search"]
                    exact = query.get("exact") == "true"
                    found = [c for c in found if (self.groups[c]["name"] == s if exact else s.lower() in self.groups[c]["name"].lower())]
                return 200, [self.rep(c, query.get("briefRepresentation") == "false") for c in page(found, 10)]
            if method == "POST":
                assert "id" not in body, "a POST of a group with an id moves that group: never"
                if gid in self.no_manage:
                    return 403, {"error": "HTTP 403 Forbidden"}
                if any(self.groups[c]["name"] == body["name"] for c in self.children(gid)):
                    return 409, {"errorMessage": f"Sibling group named '{body['name']}' already exists."}
                return 201, self.rep(self.add_group(body["name"], gid, body.get("attributes")), True)
        if m := re.fullmatch(r"/groups/([^/]+)/members", path):
            gid = m.group(1)
            if gid not in self.groups:
                return 404, {"error": "Could not find group by id"}
            found = sorted((u for u, g in self.member if g == gid), key=lambda u: self.users[u]["username"])
            return 200, [self.users[u] for u in page(found, 100)]
        if m := re.fullmatch(r"/users/([^/]+)(/groups)?", path):
            uid = m.group(1)
            if uid not in self.users:
                return 404, {"error": "User not found"}
            if not self.visible(uid):
                return 403, {"error": "HTTP 403 Forbidden"}
            if not m.group(2):
                return 200, {**self.users[uid], "attributes": {}, "requiredActions": []}
            found = sorted((g for u, g in self.member if u == uid), key=self.path)
            return 200, [self.rep(g) for g in (page(found, 10**9) if "max" in query else found)]
        if m := re.fullmatch(r"/users/([^/]+)/groups/([^/]+)", path):
            uid, gid = m.groups()
            if uid not in self.users:
                return 404, {"error": "User not found"}
            if (uid, self.users_group) not in self.member:
                return 403, {"error": "HTTP 403 Forbidden"}  # manage-group-membership: the users group's people only
            if gid not in self.groups:
                return 404, {"error": "Group not found"}
            if gid in self.no_membership:
                return 403, {"error": "HTTP 403 Forbidden"}
            (self.member.add if method == "PUT" else self.member.discard)((uid, gid))
            return 204, None
        return 404, {"error": "Unable to find matching target resource method"}


@pytest.fixture
def kc():
    return FakeKeycloak()


@pytest.fixture
def secret_file(tmp_path):
    path = tmp_path / "client-secret"
    path.write_text(SECRET + "\n")
    return path


def team_settings(secret_file, **changes) -> teams.Settings:
    values = dict(keycloak="https://sso.example.com", realm="example", client_id="audiocool-teams",
                  client_secret_file=secret_file, users_group=USERS, admins_group=ADMINS)
    values.update(changes)
    return teams.Settings(**values)


def made(kc, secret_file, **changes) -> teams.Teams:
    s = team_settings(secret_file, **changes)
    return teams.Teams(s, teams.Keycloak(s, send=kc.send, clock=lambda: kc.now), clock=lambda: kc.now)


@pytest.fixture
def t(kc, secret_file):
    return made(kc, secret_file)


def who(kc, username: str, admin: bool | None = None, groups=None) -> auth.Identity:
    """A person as their token names them: by default with the groups Keycloak has them in, and an
    admin by the browser's sign-in when they are in the admins group."""
    uid = kc.uid(username)
    paths = tuple(kc.paths_of(uid) if groups is None else groups)
    return auth.Identity(subject=uid, username=username, name=None, email=None, groups=paths,
                         admin=auth.in_group(paths, ADMINS) if admin is None else admin, client="audiocool")


@contextlib.contextmanager
def refused(kind: type[teams.TeamsError], words: str = ""):
    """A refusal of ``kind`` that tells the person ``words`` (its public words: str() is the log's)."""
    with pytest.raises(kind) as e:
        yield e
    assert words in e.value.public, e.value.public


def team_of(t, kc, name="Research", by="grace") -> dict:
    return t.create(who(kc, by), name)


# -- settings ---------------------------------------------------------------------------------


def test_teams_are_off_without_their_settings():
    assert teams.Settings.from_env({}, settings()) is None
    assert teams.Settings.from_env({"AUDIOCOOL_OIDC_ISSUER": ISSUER}, settings()) is None
    assert teams.Settings.from_env({}, None) is None


def test_the_settings_come_from_the_environment_and_keycloaks_address_from_the_issuer(secret_file):
    env = {"AUDIOCOOL_TEAMS_CLIENT_ID": "audiocool-teams", "AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE": str(secret_file)}
    s = teams.Settings.from_env(env, settings())
    assert (s.keycloak, s.realm, s.client_id, s.parent, s.creators) == ("https://sso.example.com", "example", "audiocool-teams", PARENT, "users")
    assert (s.users_group, s.admins_group, s.client_secret_file) == (USERS, ADMINS, secret_file)
    assert s.token_url == "https://sso.example.com/realms/example/protocol/openid-connect/token"
    assert s.admin_url == "https://sso.example.com/admin/realms/example"
    s = teams.Settings.from_env({**env, "AUDIOCOOL_TEAMS_PARENT_GROUP": "/groups/teams/", "AUDIOCOOL_TEAMS_CREATORS": "Admins",
                                 "AUDIOCOOL_TEAMS_KEYCLOAK_URL": "http://keycloak.keycloak.svc.cluster.local:8080/"},
                                settings(issuer="http://kc.test/auth/realms/my%20realm", insecure_http=True))
    assert (s.parent, s.creators, s.realm) == ("/groups/teams", "admins", "my realm")
    assert s.admin_url == "http://keycloak.keycloak.svc.cluster.local:8080/admin/realms/my%20realm"
    s = teams.Settings.from_env(env, settings(issuer="https://example.com/auth/realms/staff"))
    assert s.token_url == "https://example.com/auth/realms/staff/protocol/openid-connect/token"


@pytest.mark.parametrize("changes, words", [
    ({"AUDIOCOOL_TEAMS_PARENT": "/x"}, "unknown setting AUDIOCOOL_TEAMS_PARENT"),
    ({"AUDIOCOOL_TEAMS_CLIENT_ID": ""}, "teams need AUDIOCOOL_TEAMS_CLIENT_ID"),
    ({"AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE": None}, "teams need AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE"),
    ({"AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE": "/nowhere/client-secret"}, "can't be read"),
    ({"AUDIOCOOL_TEAMS_CLIENT_ID": "audio cool"}, "isn't a client id"),
    ({"AUDIOCOOL_TEAMS_PARENT_GROUP": USERS}, "can't be the users group"),
    ({"AUDIOCOOL_TEAMS_PARENT_GROUP": USERS + "/teams"}, "can't be the users group"),
    ({"AUDIOCOOL_TEAMS_PARENT_GROUP": ADMINS}, "can't be the admins group"),
    ({"AUDIOCOOL_TEAMS_PARENT_GROUP": "audiocool-teams"}, "isn't a group's full path"),
    ({"AUDIOCOOL_TEAMS_PARENT_GROUP": "//"}, "isn't a group's path"),
    ({"AUDIOCOOL_TEAMS_CREATORS": "everybody"}, "AUDIOCOOL_TEAMS_CREATORS is users"),
    ({"AUDIOCOOL_TEAMS_KEYCLOAK_URL": "http://keycloak:8080"}, "isn't Keycloak's address (https://"),
    ({"AUDIOCOOL_TEAMS_KEYCLOAK_URL": "https://sso.example.com/realms/example"}, "without the realm"),
    ({"AUDIOCOOL_TEAMS_KEYCLOAK_URL": "https://sso.example.com/?x=1"}, "isn't Keycloak's address"),
    ({"AUDIOCOOL_TEAMS_MAX_PER_PERSON": "0"}, "AUDIOCOOL_TEAMS_MAX_PER_PERSON is how many teams one person may make, 1 to 10000"),
    ({"AUDIOCOOL_TEAMS_MAX_PER_PERSON": "ten"}, "AUDIOCOOL_TEAMS_MAX_PER_PERSON is how many teams one person may make"),
    ({"AUDIOCOOL_TEAMS_MAX_PER_PERSON": "20000"}, "1 to 10000, not 20000"),
    ({"AUDIOCOOL_TEAMS_MAX_PER_PERSON": "-3"}, "AUDIOCOOL_TEAMS_MAX_PER_PERSON is how many teams"),
])
def test_settings_that_are_there_but_wrong_are_refused(secret_file, changes, words):
    env = {"AUDIOCOOL_TEAMS_CLIENT_ID": "audiocool-teams", "AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE": str(secret_file), **changes}
    with pytest.raises(auth.SettingsError, match=re.escape(words)):
        teams.Settings.from_env({k: v for k, v in env.items() if v is not None}, settings())


def test_one_person_makes_twenty_teams_unless_the_setting_says_otherwise(secret_file):
    env = {"AUDIOCOOL_TEAMS_CLIENT_ID": "audiocool-teams", "AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE": str(secret_file)}
    assert teams.Settings.from_env(env, settings()).max_per_person == teams.MAX_PER_PERSON == 20
    assert teams.Settings.from_env({**env, "AUDIOCOOL_TEAMS_MAX_PER_PERSON": " 3 "}, settings()).max_per_person == 3
    for wrong in (0, 10001, True, "3", 2.5):
        with pytest.raises(auth.SettingsError, match="how many teams one person may make"):
            team_settings(secret_file, max_per_person=wrong)


def test_teams_need_sign_in_keycloak_and_a_secret_in_their_file(secret_file, tmp_path):
    env = {"AUDIOCOOL_TEAMS_CLIENT_ID": "audiocool-teams", "AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE": str(secret_file)}
    with pytest.raises(auth.SettingsError, match="need sign-in"):
        teams.Settings.from_env(env, None)
    with pytest.raises(auth.SettingsError, match="isn't a Keycloak realm's"):
        teams.Settings.from_env(env, settings(issuer="https://login.example.com/tenant/v2.0"))
    (tmp_path / "empty").write_text("\n")
    with pytest.raises(auth.SettingsError, match="is empty"):
        teams.Settings.from_env({**env, "AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE": str(tmp_path / "empty")}, settings())


def test_the_server_stops_on_teams_settings_without_sign_in_or_wrong_ones(tmp_path, monkeypatch, capsys, secret_file):
    monkeypatch.setenv("AUDIOCOOL_TEAMS_CLIENT_ID", "audiocool-teams")
    assert main(["--home", str(tmp_path / "home"), "--port", "1"]) == 2
    assert "Teams (AUDIOCOOL_TEAMS_*) need sign-in" in capsys.readouterr().err
    for name, value in (("AUDIOCOOL_OIDC_ISSUER", ISSUER), ("AUDIOCOOL_OIDC_AUDIENCE", "audiocool"), ("AUDIOCOOL_OIDC_USERS_GROUP", USERS)):
        monkeypatch.setenv(name, value)
    assert main(["--home", str(tmp_path / "home"), "--port", "1"]) == 2
    err = capsys.readouterr().err
    assert "Can't keep teams: teams need AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE" in err and "Port 1" not in err
    assert not (tmp_path / "home").exists()


def test_the_server_looks_at_the_realms_groups_roles_as_it_starts_with_teams(tmp_path, monkeypatch, capsys, secret_file):
    looked = []
    monkeypatch.setattr(teams.Teams, "audit_soon", lambda self: looked.append(self.settings.parent))
    for name, value in (("AUDIOCOOL_OIDC_ISSUER", ISSUER), ("AUDIOCOOL_OIDC_AUDIENCE", "audiocool"), ("AUDIOCOOL_OIDC_USERS_GROUP", USERS),
                        ("AUDIOCOOL_TEAMS_CLIENT_ID", "audiocool-teams"), ("AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE", str(secret_file))):
        monkeypatch.setenv(name, value)
    assert main(["--home", str(tmp_path / "home"), "--port", "1"]) == 2  # (port 1 isn't this account's: it stops there)
    assert "Port 1" in capsys.readouterr().err and looked == [PARENT]


# -- the admin API's client --------------------------------------------------------------------


def test_the_client_signs_in_with_the_secret_in_its_file_and_keeps_its_token(kc, t, secret_file):
    assert t.logins(who(kc, "ada"))["people"]
    t.list(who(kc, "ada"))
    assert kc.token_requests == 1
    kc.now += 300 - teams.TOKEN_MARGIN + 1  # nearly out: a new one first
    t.list(who(kc, "ada"))
    assert kc.token_requests == 2
    # A new secret, put in the file: Keycloak refuses the token made with the old one, which is
    # fetched again with the new one.
    kc.secret = "a-new-secret-" + secrets.token_hex(4)
    secret_file.write_text(kc.secret)
    kc.tokens.clear()
    t.list(who(kc, "ada"))
    assert kc.token_requests == 3


def test_a_wrong_secret_or_an_admin_api_that_takes_no_token_is_told_plainly(kc, secret_file, caplog):
    caplog.set_level(logging.DEBUG)
    secret_file.write_text("not-the-secret")
    with pytest.raises(teams.Unavailable) as e:
        made(kc, secret_file).list(who(kc, "ada"))
    assert e.value.status == 503 and e.value.public == teams.UNAVAILABLE
    assert "refused the teams client audiocool-teams's sign-in (HTTP 401: unauthorized_client" in str(e.value)
    assert "not-the-secret" not in str(e.value)
    secret_file.write_text(SECRET)
    kc.refuse_admin_tokens = True
    with pytest.raises(teams.Unavailable, match="kc-admin-api"):
        made(kc, secret_file).list(who(kc, "ada"))
    assert kc.token_requests == 3  # the refused token was fetched again once, not over and over
    assert SECRET not in caplog.text


def test_keycloak_out_of_reach_is_unavailable_in_plain_words(kc, t):
    kc.down = True
    with pytest.raises(teams.Unavailable) as e:
        t.list(who(kc, "ada"))
    assert e.value.public == teams.UNAVAILABLE
    assert str(e.value) == "Keycloak can't be reached at https://sso.example.com (OSError: [Errno 111] Connection refused)"


def test_no_token_or_secret_reaches_the_log_or_an_answer(kc, t, caplog):
    caplog.set_level(logging.DEBUG)
    answers = [team_of(t, kc)]
    team = answers[0]["id"]
    answers.append(t.put_member(who(kc, "grace"), team, kc.uid("linus"), True))
    with pytest.raises(teams.TeamsError) as e:
        t.put_member(who(kc, "grace"), team, MALLORY, False)
    answers += [t.list(who(kc, "grace")), t.logins(who(kc, "grace"), "li"), e.value.public, str(e.value)]
    text = json.dumps(answers) + caplog.text
    assert kc.issued and not any(tok in text for tok in kc.issued)
    assert SECRET not in text and "example.com\"" not in json.dumps(answers)  # nor anybody's address


def serve(handler) -> tuple[http.server.ThreadingHTTPServer, str]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def test_http_send_follows_no_redirect_takes_no_plain_http_and_no_endless_answer():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/away":
                self.send_response(302)
                self.send_header("Location", "http://elsewhere.example.net/")
                self.end_headers()
                return
            size = teams.MAX_ANSWER + 1 if self.path == "/big" else 2
            self.send_response(200 if self.path != "/missing" else 404)
            self.send_header("Content-Length", str(size))
            self.end_headers()
            self.wfile.write(b"x" * size)

        def log_message(self, *args):
            pass

    server, base = serve(Handler)
    try:
        assert teams.http_send("GET", base + "/away", {}, None, 5, insecure_http=True)[0] == 302
        assert teams.http_send("GET", base + "/fine", {}, None, 5, insecure_http=True) == (200, b"xx")
        assert teams.http_send("GET", base + "/missing", {}, None, 5, insecure_http=True) == (404, b"xx")
        with pytest.raises(OSError, match="not an https address"):
            teams.http_send("GET", base + "/fine", {}, None, 5)
        with pytest.raises(OSError, match="more than"):
            teams.http_send("GET", base + "/big", {}, None, 5, insecure_http=True)
    finally:
        server.shutdown()


# -- making teams ---------------------------------------------------------------------------------


def test_somebody_in_the_users_group_makes_a_team_and_is_its_first_owner(kc, t):
    answer = team_of(t, kc, "Research")
    assert kc.members_of(PARENT + "/Research") == ["grace"] and kc.members_of(PARENT + "/Research/owners") == ["grace"]
    assert {k: answer[k] for k in ("path", "name", "owner", "member", "canManage")} == {
        "path": PARENT + "/Research", "name": "Research", "owner": True, "member": True, "canManage": True}
    assert answer["members"] == [{"id": GRACE, "username": "grace", "name": "Grace Hopper", "owner": True}]
    assert answer["owners"] == [{"id": GRACE, "username": "grace", "name": "Grace Hopper"}]
    listed = t.list(who(kc, "grace"))
    assert listed["canCreate"] is True and listed["parent"] == PARENT
    assert listed["teams"] == [{"id": answer["id"], "path": PARENT + "/Research", "name": "Research", "owner": True,
                                "member": True, "canManage": True, "members": 1}]
    team, owners = kc.gid(PARENT + "/Research"), kc.gid(PARENT + "/Research/owners")
    assert kc.changes() == [("POST", f"/groups/{kc.parent}/children"), ("POST", f"/groups/{team}/children"),
                            ("PUT", f"/users/{GRACE}/groups/{team}"), ("PUT", f"/users/{GRACE}/groups/{owners}")]


@pytest.mark.parametrize("name, words", [
    ("", "needs a name"), ("   ", "needs a name"), (None, "needs a name"), (["x"], "needs a name"),
    ("a/b", "can't have /"), ("a~b", "can't have /"), ("a\\b", "can't have /"), ("bell\x07", "don't print"),
    ("x" * 65, "at most 64"), ("---", "a letter or a digit"),
])
def test_a_team_needs_a_name_a_path_reads_as_it(kc, t, name, words):
    with refused(teams.BadRequest, words):
        t.create(who(kc, "grace"), name)
    assert kc.changes() == []


def test_a_teams_name_has_its_spaces_run_together_and_is_one_of_its_own(kc, t):
    assert team_of(t, kc, "  Research \t Lab ")["name"] == "Research Lab"
    with refused(teams.Conflict, "there is a team called research lab already"):
        t.create(who(kc, "linus"), "research lab")
    # Made at Keycloak by somebody else in between: Keycloak's own refusal says the same.
    kc.answers[("POST", f"/groups/{kc.parent}/children")] = (409, {"errorMessage": "Sibling group named 'Ops' already exists."})
    with refused(teams.Conflict, "there is a team called Ops already"):
        t.create(who(kc, "linus"), "Ops")


def test_only_admins_make_teams_where_the_setting_says_so(kc, secret_file):
    t = made(kc, secret_file, creators="admins")
    with refused(teams.Forbidden, "only an admin can make a team"):
        t.create(who(kc, "grace"), "Research")
    with refused(teams.Forbidden):
        t.create(who(kc, "ada", admin=False), "Research")  # her command-line token: no admin
    assert t.list(who(kc, "grace"))["canCreate"] is False
    assert t.list(who(kc, "ada"))["canCreate"] is True
    assert t.create(who(kc, "ada"), "Research")["owner"] is True


def test_somebody_keycloak_has_taken_out_of_the_users_group_makes_no_team(kc, t):
    grace = who(kc, "grace")  # her token, from before
    kc.member.discard((GRACE, kc.users_group))
    with refused(teams.Forbidden, "Keycloak doesn't have you in it"):
        t.create(grace, "Research")
    assert kc.changes() == []


def test_a_team_keeps_who_made_it_and_its_names_key(kc, t):
    team = team_of(t, kc, "Café Research")["id"]
    attributes = kc.groups[team]["attributes"]
    assert attributes == {teams.CREATED_BY: [GRACE], teams.NAME_KEY: [teams.name_key("Café Research")]}
    assert re.fullmatch(r"[0-9a-f]{64}", attributes[teams.NAME_KEY][0])


def test_one_person_makes_so_many_teams_and_no_more_however_they_hand_them_over(kc, secret_file):
    t = made(kc, secret_file, max_per_person=2)
    grace, linus = who(kc, "grace"), kc.uid("linus")
    first = team_of(t, kc, "One")["id"]
    team_of(t, kc, "Two")
    with refused(teams.Forbidden, "you have made 2 teams, the most one person may make on this server"):
        team_of(t, kc, "Three")
    # Handing a team over doesn't make room: Keycloak keeps who made each.
    t.put_member(grace, first, linus, True)
    t.remove_member(grace, first, GRACE)
    with refused(teams.Forbidden, "you have made 2 teams"):
        team_of(t, kc, "Three")
    assert kc.gid(PARENT + "/Three") is None
    team_of(t, kc, "Linus's own", by="linus")  # everybody's own count
    # An admin makes as many as she likes; one an admin deletes makes room.
    for n in range(3):
        team_of(t, kc, f"Ada's {n}", by="ada")
    t.delete(who(kc, "ada"), first)
    team_of(t, kc, "Three")
    # Only the teams under the parent count, by the attribute Keycloak finds them by.
    kc.add_group("elsewhere", kc.other, attributes={teams.CREATED_BY: [GRACE]})
    assert t._made_by(kc.parent, GRACE, 10) == 2


def test_somebodys_teams_are_theirs_to_see_however_many_teams_there_are(kc, t, monkeypatch):
    # The list of every team is cut at MAX_TEAMS (an admin's); somebody's own come from their own
    # groups, so none of theirs is left out.
    team_of(t, kc, "Alpha", by="ada")
    beta = team_of(t, kc, "Beta")["id"]
    monkeypatch.setattr(teams, "MAX_TEAMS", 1)
    assert [x["name"] for x in t.list(who(kc, "grace"))["teams"]] == ["Beta"]
    assert [x["name"] for x in t.list(who(kc, "ada"))["teams"]] == ["Alpha"]  # (an admin's: every team, up to the cut)
    # Somebody an admin put in a group under a team only, in Keycloak's console, is on it too.
    below = kc.add_group("helpers", beta)
    kc.member.add((kc.uid("barbara"), below))
    assert [(x["name"], x["member"], x["owner"]) for x in t.list(who(kc, "barbara"))["teams"]] == [("Beta", True, False)]
    assert t.list(who(kc, "linus"))["teams"] == []


def test_a_name_is_looked_for_by_keycloaks_search_not_in_a_list_cut_short(kc, t, monkeypatch):
    team_of(t, kc, "Alpha", by="ada")
    team_of(t, kc, "Beta")
    monkeypatch.setattr(teams, "MAX_TEAMS", 1)
    for same in ("beta", "BETA", " Beta "):
        with refused(teams.Conflict, "there is a team called"):
            team_of(t, kc, same, by="linus")
    assert sorted(kc.groups[c]["name"] for c in kc.children(kc.parent)) == ["Alpha", "Beta"]


def test_names_are_kept_composed_and_the_same_name_is_the_same_however_it_is_written(kc, t):
    made_ = team_of(t, kc, "Cafe\u0301 Club")  # e and a combining accent: kept as é
    assert made_["name"] == "Café Club" and kc.gid(PARENT + "/Café Club") is not None
    for same in ("CAFÉ CLUB", "Café club", "ＣＡＦÉ ＣＬＵＢ", "Cafe\u0301 CLUB", "Café\u3000Club"):
        with refused(teams.Conflict, "there is a team called"):
            team_of(t, kc, same, by="linus")
    team_of(t, kc, "Cafe Club", by="linus")  # no accent: another name
    assert teams.name_key("Straße") == teams.name_key("STRASSE") and teams.folded("ﬁle") == "file"


def test_a_team_made_in_keycloaks_console_is_found_by_its_name_too(kc, t):
    # An admin's team, made in Keycloak's console, keeps no key: Keycloak's search of the parent's
    # groups by name finds it, case aside.
    kc.add_group("Research", kc.parent)
    with refused(teams.Conflict, "there is a team called RESEARCH already"):
        team_of(t, kc, "RESEARCH")
    with refused(teams.Conflict, "there is a team called"):
        team_of(t, kc, "research")


def test_a_half_made_team_is_taken_out_again(kc, t):
    real = kc.route

    def failing(method, path, query, body):
        if method == "PUT" and path.startswith(f"/users/{GRACE}/groups/"):
            return 500, {"error": "unknown_error"}
        return real(method, path, query, body)

    kc.route = failing
    with pytest.raises(teams.Unavailable, match="HTTP 500"):
        team_of(t, kc)
    assert kc.children(kc.parent) == [] and kc.changes()[-1][0] == "DELETE"


# -- who is on a team -------------------------------------------------------------------------------


def test_owners_put_people_on_make_them_owners_and_take_them_off(kc, t):
    team = team_of(t, kc)["id"]
    grace, linus = who(kc, "grace"), kc.uid("linus")
    answer = t.put_member(grace, team, linus)
    assert [(m["username"], m["owner"]) for m in answer["members"]] == [("grace", True), ("linus", False)]
    assert kc.members_of(PARENT + "/Research") == ["grace", "linus"]
    answer = t.put_member(grace, team, linus, True)
    assert [o["username"] for o in answer["owners"]] == ["grace", "linus"]
    assert t.put_member(grace, team, linus)["owners"] == answer["owners"]  # as they were: still an owner
    answer = t.put_member(grace, team, linus, False)
    assert [o["username"] for o in answer["owners"]] == ["grace"] and kc.members_of(PARENT + "/Research") == ["grace", "linus"]
    answer = t.remove_member(grace, team, linus)
    assert [m["username"] for m in answer["members"]] == ["grace"] and kc.paths_of(linus) == [USERS]


def test_only_logins_in_the_users_group_are_put_on_a_team(kc, t):
    team = team_of(t, kc)["id"]
    grace = who(kc, "grace")
    # Any id that isn't a login switched on and directly in the users group is no such login,
    # whoever it is: the answer doesn't tell the realm's other usernames, nor who is switched off.
    below = kc.add_group("guests", kc.users_group)
    lonely = kc.add_user("lonely")  # in no group: Keycloak doesn't let the client see them at all
    off = kc.add_user("dormant", [kc.users_group], enabled=False)
    under = kc.add_user("under", [below])  # in a group under the users group only
    for user, username in ((MALLORY, "mallory"), (str(uuid.uuid4()), ""), (lonely, "lonely"), (off, "dormant"), (under, "under")):
        for owner in (None, False, True):
            with refused(teams.NotFound, "no such login") as e:
                t.put_member(grace, team, user, owner)
            assert e.value.public == "no such login" and (not username or username not in str(e.value)), (username, str(e.value))
    for user in ("grace's", "../../groups", "", None, 7):
        with refused(teams.BadRequest, "say whom"):
            t.put_member(grace, team, user)
    with refused(teams.BadRequest, '"owner" is true or false'):
        t.put_member(grace, team, kc.uid("linus"), "yes")
    assert len(kc.changes()) == 4  # the making of the team, and nothing since


def test_a_member_who_is_no_owner_changes_nobody(kc, t):
    team = team_of(t, kc)["id"]
    t.put_member(who(kc, "grace"), team, kc.uid("linus"))
    before = len(kc.changes())
    linus = who(kc, "linus")
    for attempt in (lambda: t.put_member(linus, team, kc.uid("barbara")), lambda: t.put_member(linus, team, linus.subject, True),
                    lambda: t.put_member(linus, team, GRACE, False), lambda: t.remove_member(linus, team, GRACE)):
        with refused(teams.Forbidden, "only the team's owners and admins"):
            attempt()
    with refused(teams.Forbidden, "only an admin can delete a team"):
        t.delete(linus, team)
    assert len(kc.changes()) == before
    answer = t.detail(linus, team)
    assert (answer["owner"], answer["member"], answer["canManage"]) == (False, True, False)


def test_nobody_takes_off_a_teams_last_owner(kc, t):
    team = team_of(t, kc)["id"]
    grace, ada = who(kc, "grace"), who(kc, "ada")
    with refused(teams.Conflict, "you are the team's last owner"):
        t.remove_member(grace, team, GRACE)
    with refused(teams.Conflict, "grace is the team's last owner"):
        t.put_member(grace, team, GRACE, False)
    with refused(teams.Conflict, "that is the team's last owner"):
        t.remove_member(ada, team, GRACE)  # not even an admin
    assert kc.members_of(PARENT + "/Research/owners") == ["grace"]
    t.put_member(grace, team, kc.uid("linus"), True)
    assert t.remove_member(grace, team, GRACE) is None  # she left, and sees it no more
    assert kc.members_of(PARENT + "/Research/owners") == ["linus"] and kc.paths_of(GRACE) == [USERS]


@pytest.mark.parametrize("gone", ["switched off", "out of the users group", "under the users group only"])
def test_an_owner_who_cant_use_audiocool_doesnt_count_as_one(kc, t, gone):
    team = team_of(t, kc)["id"]
    grace, linus = who(kc, "grace"), kc.uid("linus")
    t.put_member(grace, team, linus, True)
    if gone == "switched off":
        kc.users[linus]["enabled"] = False
    else:
        kc.member.discard((linus, kc.users_group))
        kc.member.add((linus, kc.add_group("guests", kc.users_group) if gone == "under the users group only" else kc.other))
    with refused(teams.Conflict, "you are the team's last owner"):
        t.remove_member(grace, team, GRACE)
    with refused(teams.Conflict, "grace is the team's last owner"):
        t.put_member(grace, team, GRACE, False)
    assert kc.members_of(PARENT + "/Research/owners") == ["grace", "linus"]
    if gone == "switched off":
        # Such an owner is no last owner: taking them off leaves one who counts.
        t.remove_member(grace, team, linus)
        assert kc.members_of(PARENT + "/Research/owners") == ["grace"]
        kc.users[linus]["enabled"] = True
        t.put_member(grace, team, linus, True)
    else:
        kc.member.add((linus, kc.users_group))
    assert t.remove_member(grace, team, GRACE) is None


def test_two_owners_leaving_at_once_leave_one(kc, t):
    team = team_of(t, kc)["id"]
    linus = kc.uid("linus")
    t.put_member(who(kc, "grace"), team, linus, True)
    kc.delay = 0.01  # each call to Keycloak takes a moment, so that the two would overlap
    results = []

    def leave(username):
        try:
            results.append(t.remove_member(who(kc, username), team, kc.uid(username)))
        except teams.Conflict as e:
            results.append(e)

    threads = [threading.Thread(target=leave, args=(username,)) for username in ("grace", "linus")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(kc.members_of(PARENT + "/Research/owners")) == 1
    assert sorted(type(r).__name__ for r in results) == ["Conflict", "NoneType"]


class Spaces:
    """The server's spaces, as teams sees them: what is shared with a group, dropped by path."""

    def __init__(self, kc, fails=False):
        self.kc, self.fails, self.dropped = kc, fails, []

    def drop_group_shares(self, path):
        self.dropped.append((path, self.kc.gid(path) is not None))  # (and whether the group was there then)
        if self.fails:
            raise OSError("the disk is full")


def test_whats_shared_with_a_team_goes_with_it_and_a_team_made_under_its_name_gets_none(kc, t, caplog):
    spaces = Spaces(kc)
    teams.routes(FastAPI(), t, spaces)  # (as the server gives its spaces)
    assert t.drop_shares == spaces.drop_group_shares
    team = team_of(t, kc)["id"]
    assert spaces.dropped == [(PARENT + "/Research", False)]  # before it was made
    t.delete(who(kc, "ada"), team)
    assert spaces.dropped[-1] == (PARENT + "/Research", False)  # after it was deleted
    # A failure to drop them: the delete stands, and is told to the log; a team isn't made.
    team = team_of(t, kc)["id"]
    spaces.fails = True
    with caplog.at_level(logging.WARNING, "audiocool_desktop.teams"):
        t.delete(who(kc, "ada"), team)
    assert kc.gid(PARENT + "/Research") is None and "what was shared with the deleted team /audiocool-teams/Research is still kept" in caplog.text
    with refused(teams.Unavailable, "the team can't be made just now"):
        team_of(t, kc)
    assert kc.gid(PARENT + "/Research") is None
    teams.routes(FastAPI(), t)  # without spaces: nothing to drop
    assert t.drop_shares is None and team_of(t, kc)["name"] == "Research"
    # A stand-in for the teams (as the server's own tests give it) is left as it is.
    for stand_in in (object(), object()):
        teams.routes(FastAPI(), stand_in, spaces)
        teams.routes(FastAPI(), stand_in)


def test_whats_shared_with_a_team_there_is_never_dropped_by_making_it_again(kc, t, monkeypatch):
    # Even where the search for a same name were to miss it, a group of that very path is a team
    # there: its shares stay, and no team is made.
    spaces = Spaces(kc)
    t.drop_shares = spaces.drop_group_shares
    kc.add_group("Research", kc.parent)
    monkeypatch.setattr(t, "_named_so", lambda *a: False)
    with refused(teams.Conflict, "there is a team called Research already"):
        team_of(t, kc)
    assert spaces.dropped == [] and kc.changes() == []
    # Nor where Keycloak has a group there that it doesn't let the client see.
    kc.groups = {g: rep for g, rep in kc.groups.items() if rep["name"] != "Research"}
    kc.answers[("GET", "/group-by-path/audiocool-teams/Research")] = (403, {"error": "HTTP 403 Forbidden"})
    with pytest.raises(teams.Refused):
        team_of(t, kc)
    assert spaces.dropped == [] and kc.changes() == []


def test_a_member_may_leave_and_is_taken_out_of_every_group_under_the_team(kc, t):
    team = team_of(t, kc)["id"]
    linus = kc.uid("linus")
    t.put_member(who(kc, "grace"), team, linus)
    kc.member.add((linus, kc.add_group("night shift", kc.gid(PARENT + "/Research"))))  # an admin's, in the console
    assert [m["username"] for m in t.detail(who(kc, "grace"), team)["members"]] == ["grace", "linus"]
    assert t.remove_member(who(kc, "linus"), team, linus) is None
    assert kc.paths_of(linus) == [USERS]
    with refused(teams.NotFound, "isn't on the team"):
        t.remove_member(who(kc, "grace"), team, linus)


def test_people_off_a_team_learn_nothing_of_it(kc, t):
    team = team_of(t, kc)["id"]
    linus = who(kc, "linus")
    for attempt in (lambda: t.detail(linus, team), lambda: t.put_member(linus, team, linus.subject),
                    lambda: t.remove_member(linus, team, GRACE), lambda: t.delete(linus, team)):
        with refused(teams.NotFound, "no such team"):
            attempt()
    assert t.list(linus)["teams"] == [] and len(kc.changes()) == 4


def test_an_admin_sees_and_runs_every_team_and_alone_deletes_one(kc, t):
    team = team_of(t, kc)["id"]
    team_of(t, kc, "Ops", by="linus")
    ada = who(kc, "ada")
    assert [x["name"] for x in t.list(ada)["teams"]] == ["Ops", "Research"]
    answer = t.detail(ada, team)
    assert (answer["owner"], answer["member"], answer["canManage"]) == (False, False, True)
    t.put_member(ada, team, kc.uid("barbara"), True)
    t.remove_member(ada, team, kc.uid("barbara"))
    with refused(teams.Forbidden, "only an admin can delete a team"):
        t.delete(who(kc, "grace"), team)
    assert t.delete(ada, team) is None
    assert kc.gid(PARENT + "/Research") is None and kc.gid(PARENT + "/Research/owners") is None
    assert kc.paths_of(GRACE) == [USERS]
    with refused(teams.NotFound):
        t.detail(ada, team)


def test_admin_rights_need_the_browsers_sign_in_and_keycloaks_admins_group_now(kc, t):
    team = team_of(t, kc)["id"]
    with refused(teams.NotFound):
        t.detail(who(kc, "ada", admin=False), team)  # her command-line token
    ada = who(kc, "ada")  # her browser's token, from before
    kc.member.discard((ADA, kc.admins_group))
    with refused(teams.NotFound):
        t.detail(ada, team)
    with refused(teams.NotFound):
        t.delete(ada, team)


def test_who_owns_a_team_is_keycloaks_word_now_not_the_tokens(kc, t):
    team = team_of(t, kc)["id"]
    linus = kc.uid("linus")
    t.put_member(who(kc, "grace"), team, linus)
    claims_to_own = who(kc, "linus", groups=[USERS, PARENT + "/Research", PARENT + "/Research/owners"])
    with refused(teams.Forbidden):
        t.put_member(claims_to_own, team, kc.uid("barbara"))
    grace_before = who(kc, "grace", groups=[USERS])  # her token, made before she made the team
    assert t.put_member(grace_before, team, kc.uid("barbara"))["canManage"] is True
    assert t.list(grace_before)["teams"][0]["owner"] is True


def test_groups_outside_the_parent_are_never_teams(kc, t):
    team_of(t, kc)
    top = kc.add_group("audiocool-teams/Research")  # a group at the top whose name only reads like a path
    deeper = kc.add_group("night shift", kc.gid(PARENT + "/Research"))
    before = len(kc.changes())
    ada = who(kc, "ada")
    for gid in (kc.users_group, kc.admins_group, kc.parent, kc.other, top, deeper, kc.gid(PARENT + "/Research/owners"),
                str(uuid.uuid4()), "not an id", "../users"):
        for attempt in (lambda: t.detail(ada, gid), lambda: t.put_member(ada, gid, GRACE, True),
                        lambda: t.remove_member(ada, gid, GRACE), lambda: t.delete(ada, gid)):
            with refused(teams.NotFound, "no such team"):
                attempt()
    assert len(kc.changes()) == before and [x["name"] for x in t.list(ada)["teams"]] == ["Research"]


def test_keycloak_refusing_is_told_plainly_and_its_reason_logged(kc, t):
    team = team_of(t, kc)["id"]
    # A deployment's permissions narrower than those docs/deploy/keycloak.md gives:
    kc.no_membership.add(kc.gid(PARENT + "/Research"))
    with pytest.raises(teams.Refused) as e:
        t.put_member(who(kc, "grace"), team, kc.uid("linus"))
    assert e.value.status == 502 and e.value.public == teams.REFUSED
    assert "HTTP 403" in str(e.value) and "permissions" in str(e.value)


def test_a_parent_keycloak_hasnt_got_is_told_plainly(kc, secret_file):
    t = made(kc, secret_file, parent="/somewhere-else")
    with pytest.raises(teams.Unavailable, match="Keycloak has no group /somewhere-else") as e:
        t.list(who(kc, "grace"))
    assert "aren't set up in Keycloak" in e.value.public


def test_a_team_list_is_read_a_page_at_a_time(kc, t):
    for i in range(teams.PAGE + 5):
        kc.member.add((GRACE, kc.add_group(f"team {i:03}", kc.parent)))
    assert len(t.list(who(kc, "grace"))["teams"]) == teams.PAGE + 5


# -- the login search ------------------------------------------------------------------------------


def test_the_login_search_finds_the_users_groups_logins_only(kc, t):
    def found(q):
        return [p["username"] for p in t.logins(who(kc, "grace"), q)["people"]]

    assert found("") == ["ada", "barbara", "grace", "linus"]
    assert found("gr") == ["grace"] and found("HOPPER") == ["grace"]
    assert found("a") == ["ada", "barbara", "grace", "linus"]  # those whose username starts with it first
    assert found("mallory") == []
    assert t.logins(who(kc, "grace"), "grace")["people"] == [{"id": GRACE, "username": "grace", "name": "Grace Hopper"}]


def test_the_login_search_takes_an_address_only_whole(kc, t):
    # A part of an address finds nobody by it, so nobody learns the addresses a letter at a time;
    # the whole address finds its login, case aside.
    def found(q):
        return [p["username"] for p in t.logins(who(kc, "grace"), q)["people"]]

    kc.users[kc.uid("linus")]["email"] = "l.t@kernel.example.org"
    assert found("l.t@kernel.example.org") == ["linus"] and found(" L.T@Kernel.Example.org ") == ["linus"]
    for part in ("l.t@kernel", "kernel.example.org", "@kernel.example.org", "l.t@kernel.example.or", "example.com", "@", "."):
        assert found(part) == [], part
    assert found("t@kernel.example.org") == []


def test_the_login_search_leaves_out_logins_switched_off_gives_at_most_twenty_and_reads_keycloak_now_and_then(kc, t):
    kc.add_user("off", [kc.users_group], enabled=False)
    for i in range(30):
        kc.add_user(f"user{i:02}", [kc.users_group])
    assert len(t.logins(who(kc, "grace"), "user")["people"]) == teams.LOGINS_SHOWN
    assert t.logins(who(kc, "grace"), "off")["people"] == []
    calls = len(kc.calls)
    kc.add_user("newcomer", [kc.users_group])
    assert t.logins(who(kc, "grace"), "newcomer")["people"] == [] and len(kc.calls) == calls
    kc.now += teams.LOGINS_FRESH
    assert [p["username"] for p in t.logins(who(kc, "grace"), "newcomer")["people"]] == ["newcomer"]


# -- what a token says ---------------------------------------------------------------------------------


def test_mark_groups_says_which_are_teams_and_which_the_person_owns():
    groups = [USERS, PARENT + "/Research", PARENT + "/Research/owners", PARENT + "/Ops", PARENT + "/Ops/night shift",
              PARENT, "/audiocool-teams-old/x", "/other-team", "bare"]
    assert teams.mark_groups(groups, PARENT) == [
        {"path": USERS, "name": "audiocool-users", "team": False, "owner": False},
        {"path": PARENT + "/Research", "name": "Research", "team": True, "owner": True},
        {"path": PARENT + "/Ops", "name": "Ops", "team": True, "owner": False},
        {"path": PARENT + "/Ops/night shift", "name": "night shift", "team": False, "owner": False},
        {"path": PARENT, "name": "audiocool-teams", "team": False, "owner": False},
        {"path": "/audiocool-teams-old/x", "name": "x", "team": False, "owner": False},
        {"path": "/other-team", "name": "other-team", "team": False, "owner": False},
        {"path": "bare", "name": "bare", "team": False, "owner": False},
    ]
    # Only the owners group, as a token of somebody put only there would name it.
    assert teams.mark_groups([PARENT + "/Ops/owners"], PARENT) == [{"path": PARENT + "/Ops", "name": "Ops", "team": True, "owner": True}]
    assert all(not g["team"] and not g["owner"] for g in teams.mark_groups(groups, None))


def test_shown_groups_are_none_while_teams_are_off(kc, t):
    ada = who(kc, "ada", groups=[USERS, PARENT + "/Research/owners"])
    assert teams.shown_groups(ada, None) is None
    assert teams.shown_groups(ada, t) == [{"path": USERS, "name": "audiocool-users", "team": False, "owner": False},
                                          {"path": PARENT + "/Research", "name": "Research", "team": True, "owner": True}]
    assert kc.calls == []


# -- an agent's owner's groups (current_groups) ----------------------------------------------------------


def test_current_groups_are_keycloaks_now_and_kept_for_a_minute(kc, t):
    team = team_of(t, kc)
    assert teams.current_groups(t, GRACE) == sorted([USERS, f"{PARENT}/Research", f"{PARENT}/Research/owners"])
    assert teams.current_groups(t, ADA) == sorted([ADMINS, USERS])
    linus = kc.uid("linus")
    got = teams.current_groups(t, linus)
    assert got == [USERS]
    got.append(f"{PARENT}/Research")  # the caller's copy: what is kept stays as it was
    # Put on the team in Keycloak: within the minute his groups are as they were read, unasked...
    t.put_member(who(kc, "grace"), team["id"], linus)
    asked = len(kc.calls)
    kc.now += teams.GROUPS_FRESH - 1
    assert teams.current_groups(t, linus) == [USERS] and len(kc.calls) == asked
    # ...and then Keycloak's again.
    kc.now += 1
    assert teams.current_groups(t, linus) == sorted([USERS, f"{PARENT}/Research"])
    assert len(kc.calls) > asked


@pytest.mark.parametrize("case", ["no such login", "not an id", "outside the users group", "switched off",
                                  "under the users group only", "in no group the client sees"])
def test_current_groups_are_none_where_keycloak_gives_none(kc, t, case):
    if case == "no such login":
        subject = str(uuid.uuid4())
    elif case == "not an id":
        subject = "../groups"
    elif case == "outside the users group":
        subject = MALLORY
    elif case == "switched off":
        subject = kc.add_user("ken", [kc.users_group], enabled=False)
    elif case == "under the users group only":
        subject = kc.add_user("ivy", [kc.add_group("interns", kc.users_group)])
    else:
        subject = kc.add_user("nemo")
    assert teams.current_groups(t, subject) is None
    assert all(method == "GET" for method, _ in kc.calls)


def test_current_groups_are_none_with_teams_off_or_keycloak_not_answering_and_that_is_kept_too(kc, t, caplog):
    assert teams.current_groups(None, GRACE) is None
    kc.down = True
    with caplog.at_level(logging.WARNING, logger="audiocool_desktop.teams"):
        assert teams.current_groups(t, GRACE) is None
    assert "can't be had from Keycloak" in caplog.text and GRACE in caplog.text and SECRET not in caplog.text
    # Not asked again by every request while it doesn't answer...
    kc.down = False
    assert teams.current_groups(t, GRACE) is None and kc.token_requests == 0
    # ...but after the minute.
    kc.now += teams.GROUPS_FRESH
    assert teams.current_groups(t, GRACE) == [USERS]


def test_current_groups_wait_on_keycloak_in_so_many_threads_at_once_and_others_get_none_at_once(kc, t):
    for _ in range(teams.WORKERS):
        assert t._asking.acquire(blocking=False)  # as many as there may be, each waiting on Keycloak
    calls = len(kc.calls)
    assert t.current_groups(GRACE) is None and len(kc.calls) == calls
    t._asking.release()
    assert t.current_groups(GRACE) == sorted([USERS])  # (the None before wasn't kept)
    for _ in range(teams.WORKERS - 1):
        t._asking.release()


def test_keycloak_out_of_reach_isnt_asked_again_for_a_few_seconds(kc, t):
    sent = []
    send = kc.send
    t.keycloak._send = lambda *a, **k: (sent.append(a[1]), send(*a, **k))[1]
    kc.down = True
    with refused(teams.Unavailable):
        t.detail(who(kc, "grace"), str(uuid.uuid4()))
    assert len(sent) == 1
    kc.down = False
    for _ in range(3):
        with refused(teams.Unavailable) as e:
            t.list(who(kc, "grace"))
        assert "isn't asked again" in str(e.value)
    assert len(sent) == 1  # not asked in that time
    assert t.current_groups(GRACE) is None and len(sent) == 1
    kc.now += teams.DOWN_FOR
    assert t.list(who(kc, "grace"))["teams"] == [] and len(sent) > 1


def test_current_groups_keep_so_many_people_at_most(kc, t, monkeypatch):
    monkeypatch.setattr(teams, "GROUPS_KEPT", 1)
    teams.current_groups(t, GRACE)
    assert teams.current_groups(t, ADA) == sorted([ADMINS, USERS])
    asked = len(kc.calls)
    assert teams.current_groups(t, ADA) == sorted([ADMINS, USERS]) and len(kc.calls) == asked
    assert teams.current_groups(t, GRACE) == [USERS] and len(kc.calls) > asked


# -- the realm's groups that carry roles (at the server's start) ---------------------------------------------


def test_the_look_at_roles_warns_of_each_group_the_client_could_hand_out_roles_by(kc, t, caplog):
    # Keycloak tells the teams client the roles of a group under another only in its search by
    # name (the fake answers as Keycloak 26.8 does), so a group's roles at any depth are found.
    admins = kc.add_group("realm admins", roles=["realm-management/realm-admin"])
    sub = kc.add_group("readers", kc.add_group("apps"), roles=["offline_access", "wiki/read"])
    deep = kc.add_group("deep", sub, roles=["wiki/admin"])
    kc.add_group("readers", kc.add_group("plain apps"))  # the same name, no roles
    denied = kc.add_group("auditors", roles=["audit/read"])
    denied_below = kc.add_group("auditors", kc.add_group("apps 2"), roles=["audit/read"])
    kc.no_manage |= {denied, denied_below}
    kc.no_membership |= {denied, denied_below}
    team = kc.add_group("readers", kc.parent, roles=["wiki/write"])  # under the parent: AudioCool's to change
    kc.add_group("a team's own", team, roles=["wiki/write"])
    kc.add_group("plain")
    with caplog.at_level(logging.WARNING, "audiocool_desktop.teams"):
        assert sorted(t.audit()) == ["/apps/readers", "/apps/readers/deep", "/realm admins"]
    assert "the group /realm admins carries roles (realm-management's realm-admin)" in caplog.text
    assert "the group /apps/readers carries roles (offline_access, wiki's read)" in caplog.text
    assert "the group /apps/readers/deep carries roles (wiki's admin)" in caplog.text
    for unsaid in ("auditors", "a team's own", "plain", "audiocool-teams"):
        assert unsaid not in caplog.text
    assert kc.changes() == [] and admins and deep


def test_the_look_at_roles_reads_keycloaks_search_a_page_at_a_time(kc, t, caplog, monkeypatch):
    monkeypatch.setattr(teams, "PAGE", 2)
    for top in ("a", "b", "c", "d"):
        kc.add_group("readers", kc.add_group(top), roles=["wiki/read"] if top == "d" else ())
    with caplog.at_level(logging.WARNING, "audiocool_desktop.teams"):
        assert t.audit() == ["/d/readers"]
    assert "the group /d/readers carries roles (wiki's read)" in caplog.text


def test_the_look_at_roles_runs_on_its_own_and_tries_again_while_keycloak_doesnt_answer(kc, t, caplog):
    kc.add_group("realm admins", roles=["realm-management/realm-admin"])
    kc.down = True
    with caplog.at_level(logging.INFO, "audiocool_desktop.teams"):
        t.audit_soon(tries=2, wait=0).join(5)
    assert "the realm's groups couldn't be looked at for the roles they carry" in caplog.text
    kc.down, kc.now = False, kc.now + teams.DOWN_FOR
    caplog.clear()
    with caplog.at_level(logging.INFO, "audiocool_desktop.teams"):
        t.audit_soon(tries=1, wait=0).join(5)
    assert "the group /realm admins carries roles" in caplog.text
    kc.groups = {g: rep for g, rep in kc.groups.items() if rep["name"] != "realm admins"}
    caplog.clear()
    with caplog.at_level(logging.INFO, "audiocool_desktop.teams"):
        t.audit_soon(tries=1, wait=0).join(5)
    assert "no group outside /audiocool-teams carries a role that the teams client could give anybody" in caplog.text


# -- the routes -------------------------------------------------------------------------------------------


@pytest.fixture
def server(env, kc, t):
    provider = Provider()
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    with TestClient(create_app(env.app, verifier=verifier, teams=t), base_url="http://audiocool.example.com") as client:
        yield client


def as_(username: str, groups=(USERS,), **claims) -> dict:
    subject = {"ada": ADA, "grace": GRACE, "mallory": MALLORY}[username]
    return {"X-Forwarded-Access-Token": token(sub=subject, preferred_username=username, groups=list(groups), **claims), **UI}


def test_the_routes_are_there_only_with_teams_on(env):
    provider = Provider()
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    with TestClient(create_app(env.app, verifier=verifier)) as client:
        for path in ("/ui/api/teams", "/ui/api/logins?q=a", f"/ui/api/teams/{uuid.uuid4()}"):
            assert client.get(path, headers=as_("ada")).status_code == 404, path


def test_the_teams_routes_through_the_signed_in_server(server, kc):
    r = server.post("/ui/api/teams", headers=as_("grace"), json={"name": "Research"})
    assert r.status_code == 201 and r.json()["owner"] is True and r.headers["cache-control"] == "no-store"
    team = r.json()["id"]
    r = server.get("/ui/api/logins?q=lin", headers=as_("grace"))
    assert r.json() == {"people": [{"id": kc.uid("linus"), "username": "linus", "name": "Linus Torvalds"}]}
    r = server.post(f"/ui/api/teams/{team}/members", headers=as_("grace"), json={"user": kc.uid("linus"), "owner": True})
    assert r.status_code == 200 and [o["username"] for o in r.json()["owners"]] == ["grace", "linus"]
    r = server.get("/ui/api/teams", headers=as_("grace"))
    assert [(x["name"], x["members"], x["owner"]) for x in r.json()["teams"]] == [("Research", 2, True)]
    r = server.delete(f"/ui/api/teams/{team}/members/{kc.uid('linus')}", headers=as_("grace"))
    assert r.status_code == 200 and [m["username"] for m in r.json()["members"]] == ["grace"]
    r = server.delete(f"/ui/api/teams/{team}/members/{GRACE}", headers=as_("grace"))
    assert r.status_code == 409 and r.json() == {"error": "you are the team's last owner: make somebody else an owner first"}
    r = server.post(f"/ui/api/teams/{team}/members", headers=as_("grace"), json={"user": MALLORY})
    assert r.status_code == 404 and r.json()["error"] == "no such login"
    r = server.delete(f"/ui/api/teams/{team}", headers=as_("grace"))
    assert r.status_code == 403 and r.json() == {"error": "only an admin can delete a team"}
    r = server.get(f"/ui/api/teams/{kc.admins_group}", headers=as_("ada", groups=[USERS, ADMINS]))
    assert r.status_code == 404 and r.json() == {"error": "no such team"}
    r = server.delete(f"/ui/api/teams/{team}", headers=as_("ada", groups=[USERS, ADMINS]))
    assert r.status_code == 204 and kc.gid(PARENT + "/Research") is None


def test_the_teams_routes_take_nobody_the_guard_doesnt(server, kc):
    assert server.get("/ui/api/teams").status_code == 401
    assert server.get("/ui/api/logins", headers=as_("mallory", groups=["/other-team"])).status_code == 403
    r = server.post("/ui/api/teams", headers=as_("mallory", groups=["/other-team"]), json={"name": "Mine"})
    assert r.status_code == 403 and kc.calls == []
    headers = as_("grace")
    del headers["X-AudioCool"]
    assert server.post("/ui/api/teams", headers=headers, json={"name": "Research"}).status_code == 403
    assert server.post("/ui/api/teams", headers=as_("grace"), content=b"{not json").status_code == 400
    assert server.post("/ui/api/teams", headers=as_("grace"), json=["Research"]).json() == {"error": "a team needs a name"}
    assert kc.changes() == []


def test_the_teams_routes_wait_on_keycloak_in_threads_of_their_own(server, kc, t, monkeypatch):
    # Not in the server's threads (Starlette's, which its guard needs for every request): the
    # routes' work has a limiter of its own, of WORKERS threads.
    given = []
    run = anyio.to_thread.run_sync

    async def recorded(func, *args, limiter=None, **kwargs):
        work = getattr(func, "func", None)
        given.append((getattr(work, "__name__", None) if getattr(work, "__self__", None) is t else None, limiter))
        return await run(func, *args, limiter=limiter, **kwargs)

    monkeypatch.setattr(anyio.to_thread, "run_sync", recorded)
    assert server.get("/ui/api/teams", headers=as_("grace")).status_code == 200
    assert server.get("/ui/api/logins?q=gr", headers=as_("grace")).status_code == 200
    works = [(name, limiter) for name, limiter in given if name]
    assert [name for name, _ in works] == ["list", "logins"]
    (limiter,) = {limiter for _, limiter in works}
    assert limiter is not None and limiter.total_tokens == teams.WORKERS  # (the server's own has 40)


def test_keycloak_out_of_reach_is_a_503_in_words_the_page_shows(server, kc):
    kc.down = True
    r = server.get("/ui/api/teams", headers=as_("grace"))
    assert r.status_code == 503 and r.json() == {"error": teams.UNAVAILABLE}


def test_the_voice_librarys_people_are_still_at_their_own_address(server, kc):
    r = server.get("/ui/api/people", headers=as_("grace"))
    assert r.status_code == 200 and "people" in r.json() and kc.calls == []
