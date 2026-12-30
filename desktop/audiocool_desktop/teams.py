"""Teams: groups of people that AudioCool's users make and run themselves, kept as Keycloak groups
under one parent group, and changed from AudioCool through Keycloak's admin API.

A team is a group directly under the parent group the deployment names (``/audiocool-teams``
unless it names another): ``/audiocool-teams/research``. Its owners are the members of its child
group ``owners`` (``/audiocool-teams/research/owners``), so that an admin sees and changes them in
Keycloak's console as any group's members, each change is one call that can't half-happen, and
deleting the team deletes them with it. Everybody on a team is put in the team's own group, and
its owners in ``owners`` as well. A person's token names both, and by the rule sign-in has
everywhere (auth.in_group), a subgroup counts as in its group.

Anybody in the users group may make a team, and is then its first owner (``AUDIOCOOL_TEAMS_CREATORS
=admins`` keeps that to admins), up to ``AUDIOCOOL_TEAMS_MAX_PER_PERSON`` teams each (admins: no
limit). The team's owners and the server's admins put people on it, make them owners and take them
off; a member may leave; nobody takes off a team's last owner (the last who is switched on and in
the users group); only an admin deletes a team. Only logins switched on and directly in the users
group are put on a team: any other id is no such login. Two names are the same name when they are
under Unicode's compatibility forms and case folding (``name_key``): "Research" and "ｒｅｓｅａｒｃｈ"
are. A team keeps the id of whoever made it, and its name's key, as attributes of its group.

Every change is made by AudioCool's own client at Keycloak, through its service account (the
client-credentials grant, the secret read from a file), and every decision is taken here from what
Keycloak has at that moment. Who asks comes from their token. Whether they own the team or are an
admin, and whether the person they add may use AudioCool, come from Keycloak's current groups,
never from the request or from what the token remembers. A group named in a request is looked up
and has to be a team, directly under the parent, before anything is done to it. So AudioCool
changes only groups under the parent: the teams, their owners groups, and, when somebody is taken
off a team, any group under that team they are in. What Keycloak lets the client do is wider than
that, as narrow as its fine-grained permissions allow (docs/deploy/keycloak.md, "Why it is that
wide, and what the secret can do").

What a person's token says of their groups is only shown here (``mark_groups``). Sharing goes by
the token's groups, which Keycloak writes afresh at each refresh, so a change of membership
reaches them within oauth2-proxy's refresh interval (a few minutes). A request let in by a
person's agent token carries no groups: ``current_groups`` gives that person's groups as Keycloak
has them, kept for at most a minute, or None, which counts as no groups at all. What was shared
with a team is dropped when the team is deleted and again before a team of that path is made
(``Teams.drop_shares``: the server's spaces), so that a new team of an old name gets none of it.
Each team has a library of its own there (spaces.py), which its members reach by the team's path
as Keycloak has it now (``Teams.lookup``, kept for a minute too); a team is deleted only once its
library has no meetings (``Teams.meetings_of``). Which team a meeting of somebody's own might go
to is suggested by the people named in it who are on their teams (suggest.py): those teams and
their people are read in a thread of their own (``Teams.people_on_teams``), kept for a minute.

The teams' work waits on Keycloak in at most WORKERS threads of its own at once (and
current_groups in at most WORKERS of the server's), and once Keycloak can't be reached it isn't
asked again for DOWN_FOR seconds: so a Keycloak that is slow or gone holds up teams only, never
the rest of the server. At start the server looks for groups outside the parent that carry roles
and that the teams client may change (``Teams.audit_soon``), and warns of each in its log.

The settings come from the environment (``Settings.from_env``, the ``AUDIOCOOL_TEAMS_*`` names in
ENV), with sign-in on. With none of those names there, teams are off. With any of them, teams are
on and the settings must be complete.

A refusal or a failure is told in plain words: ``TeamsError.public`` to the person, ``str()`` to
the operator's log. Neither ever holds a token or the client's secret.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping

import anyio
import anyio.to_thread
from fastapi import Request
from fastapi.responses import JSONResponse, Response

from .auth import Identity, SettingsError, in_group, normalize_group

log = logging.getLogger(__name__)

ENV = {
    "client_id": "AUDIOCOOL_TEAMS_CLIENT_ID",
    "client_secret_file": "AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE",
    "parent": "AUDIOCOOL_TEAMS_PARENT_GROUP",
    "creators": "AUDIOCOOL_TEAMS_CREATORS",
    "keycloak_url": "AUDIOCOOL_TEAMS_KEYCLOAK_URL",
    "max_per_person": "AUDIOCOOL_TEAMS_MAX_PER_PERSON",
}
PREFIX = "AUDIOCOOL_TEAMS_"
DEFAULT_PARENT = "/audiocool-teams"
OWNERS = "owners"                 # each team's group of its owners
CREATORS = ("users", "admins")    # who may make a team: anybody in the users group, or admins only
MAX_PER_PERSON = 20               # the most teams one person makes, unless the deployment says (admins: no limit)
CREATED_BY = "audiocool.createdBy"  # a team group's attribute: the id of the login that made it
NAME_KEY = "audiocool.nameKey"      # and the key of its name (name_key), for finding a name that is the same

TIMEOUT = 10.0                    # seconds for one call to Keycloak, all told
TOKEN_MARGIN = 30.0               # a token is fetched again this long before it runs out
MAX_ANSWER = 8 * 1024 * 1024      # the most taken of one answer
PAGE = 100                        # what is asked for at a time of a list
MAX_TEAMS = 2000                  # the most teams (and subgroups of one group) read
MAX_MEMBERS = 10000               # the most members of one group read
MAX_GROUPS = 1000                 # the most groups of one person read
MAX_SUBGROUPS = 50                # the most groups of one team read for its members
MAX_NAME = 64                     # the longest team name
LOGINS_SHOWN = 20                 # the most people the login search gives
LOGINS_FRESH = 30.0               # seconds the users group's members are kept for the login search
GROUPS_FRESH = 60.0               # seconds a person's groups are kept for current_groups
GROUPS_KEPT = 1000                # the most people whose groups are kept at once
PEOPLE_WAIT = 1.0                 # seconds a request waits at most the first time for people_on_teams
WORKERS = 4                       # the most threads the teams' work waits on Keycloak in at once
DOWN_FOR = 5.0                    # seconds Keycloak isn't asked again after it couldn't be reached
MAX_AUDITED = 5000                # the most groups read at start for the roles they carry
BODY_LIMIT = 16 * 1024            # the largest request body the routes take
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")  # Keycloak's ids (UUIDs), and nothing to escape


# -- errors -----------------------------------------------------------------------------------


class TeamsError(Exception):
    """A refusal or a failure: ``public`` is what the person is told (the answer's "error"),
    ``str()`` what the operator's log is told, ``status`` the answer's HTTP status."""

    status = 400

    def __init__(self, public: str, detail: str | None = None):
        super().__init__(detail or public)
        self.public = public


class BadRequest(TeamsError):
    status = 400


class Forbidden(TeamsError):
    status = 403


class NotFound(TeamsError):
    status = 404


class Conflict(TeamsError):
    status = 409


class Refused(TeamsError):
    """Keycloak didn't let AudioCool's client do what was asked: its permissions there."""

    status = 502


class Unavailable(TeamsError):
    """Keycloak can't be reached, or doesn't sign AudioCool's client in."""

    status = 503


UNAVAILABLE = "teams can't be changed or shown just now: Keycloak doesn't answer AudioCool (an admin can see why in the server's log)"
REFUSED = "Keycloak didn't let AudioCool do that (an admin can see why in the server's log)"


# -- settings ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Settings:
    """Where teams are kept: in ``realm`` at the Keycloak at ``keycloak`` (its address, before
    ``/realms``), under the group ``parent``, changed by the client ``client_id`` with the secret
    in ``client_secret_file``. ``users_group`` and ``admins_group`` are sign-in's."""

    keycloak: str
    realm: str
    client_id: str
    client_secret_file: Path
    users_group: str
    admins_group: str | None = None
    parent: str = DEFAULT_PARENT
    creators: str = "users"
    insecure_http: bool = False
    max_per_person: int = MAX_PER_PERSON

    def __post_init__(self) -> None:
        object.__setattr__(self, "parent", normalize_group(self.parent))
        object.__setattr__(self, "users_group", normalize_group(self.users_group))
        if self.admins_group is not None:
            object.__setattr__(self, "admins_group", normalize_group(self.admins_group))
        object.__setattr__(self, "keycloak", keycloak_address(self.keycloak, self.insecure_http))
        if not self.realm or "/" in self.realm:
            raise SettingsError(f"{self.realm!r} isn't a Keycloak realm's name")
        if not self.client_id or any(c.isspace() for c in self.client_id):
            raise SettingsError(f"{ENV['client_id']}: {self.client_id!r} isn't a client id")
        if self.creators not in CREATORS:
            raise SettingsError(f"{ENV['creators']} is users (anybody in the users group may make a team) or admins, not {self.creators!r}")
        if isinstance(self.max_per_person, bool) or not isinstance(self.max_per_person, int) or not 1 <= self.max_per_person <= 10000:
            raise SettingsError(f"{ENV['max_per_person']} is how many teams one person may make, 1 to 10000, not {self.max_per_person!r}")
        for name, group in (("users", self.users_group), ("admins", self.admins_group)):
            if group is None:
                continue
            group = normalize_group(group)
            if group == self.parent or group.startswith(self.parent + "/") or self.parent.startswith(group + "/"):
                # A team would then be the users or admins group, or one under it: making a team
                # would let people in, and changing one would change who may use the server.
                raise SettingsError(f"teams' parent group {self.parent} can't be the {name} group {group}, nor be above or under it")

    @property
    def token_url(self) -> str:
        return f"{self.keycloak}/realms/{urllib.parse.quote(self.realm, safe='')}/protocol/openid-connect/token"

    @property
    def admin_url(self) -> str:
        return f"{self.keycloak}/admin/realms/{urllib.parse.quote(self.realm, safe='')}"

    @classmethod
    def from_env(cls, env: Mapping[str, str], signin: Any) -> "Settings | None":
        """The settings in ``env`` (os.environ), for sign-in's settings ``signin`` (auth.Settings,
        or None when sign-in is off). None when no ``AUDIOCOOL_TEAMS_`` name is there; raises
        SettingsError when one is and the settings are incomplete or wrong. Keycloak's address
        and the realm are the issuer's unless AUDIOCOOL_TEAMS_KEYCLOAK_URL names another address
        (inside the cluster, say); the client's secret file has to be there and readable."""
        present = sorted(name for name in env if name.startswith(PREFIX))
        if not present:
            return None
        unknown = [name for name in present if name not in ENV.values()]
        if unknown:
            raise SettingsError(f"unknown setting{'s' if len(unknown) > 1 else ''} {', '.join(unknown)}: "
                                f"teams take {', '.join(sorted(ENV.values()))}")
        if signin is None:
            raise SettingsError("teams (AUDIOCOOL_TEAMS_*) need sign-in through a provider (AUDIOCOOL_OIDC_*)")

        def get(key: str) -> str:
            return (env.get(ENV[key]) or "").strip()

        missing = [ENV[key] for key in ("client_id", "client_secret_file") if not get(key)]
        if missing:
            raise SettingsError(f"teams need {' and '.join(missing)}")
        found = re.fullmatch(r"(https?://[^/?#]+(?:/[^?#]*)?)/realms/([^/?#]+)", signin.issuer)
        if found is None:
            raise SettingsError(f"teams are kept in Keycloak, and the issuer {signin.issuer} isn't a Keycloak realm's (…/realms/NAME)")
        secret_file = Path(get("client_secret_file"))
        try:
            readable = bool(secret_file.read_text(encoding="utf-8").strip())
        except (OSError, UnicodeDecodeError) as e:
            raise SettingsError(f"{ENV['client_secret_file']}: {secret_file} can't be read ({type(e).__name__})") from None
        if not readable:
            raise SettingsError(f"{ENV['client_secret_file']}: {secret_file} is empty")
        most = get("max_per_person")
        if most and not re.fullmatch(r"[0-9]{1,5}", most):
            raise SettingsError(f"{ENV['max_per_person']} is how many teams one person may make, 1 to 10000, not {most!r}")
        return cls(keycloak=get("keycloak_url") or found.group(1), realm=urllib.parse.unquote(found.group(2)),
                   client_id=get("client_id"), client_secret_file=secret_file, users_group=signin.users_group,
                   admins_group=signin.admins_group, parent=get("parent") or DEFAULT_PARENT,
                   creators=(get("creators") or "users").lower(), insecure_http=signin.insecure_http,
                   max_per_person=int(most) if most else MAX_PER_PERSON)


def keycloak_address(url: str, insecure_http: bool = False) -> str:
    """Keycloak's address, before ``/realms`` (``https://sso.example.com``, or with a path:
    ``https://example.com/auth``): https only, unless ``insecure_http`` (a test cluster)."""
    parts = urllib.parse.urlsplit(url.strip())
    schemes = ("https", "http") if insecure_http else ("https",)
    if parts.scheme not in schemes or not parts.hostname or parts.query or parts.fragment or parts.username or parts.password:
        raise SettingsError(f"{ENV['keycloak_url']}: {url!r} isn't Keycloak's address ({' or '.join(schemes)}://HOST[:PORT][/PATH])")
    if "/realms/" in parts.path + "/":
        raise SettingsError(f"{ENV['keycloak_url']}: give Keycloak's address without the realm (what comes before /realms/), not {url!r}")
    return url.strip().rstrip("/")


# -- Keycloak's admin API -----------------------------------------------------------------------


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Redirects aren't followed: one could lead from https to http, or anywhere else."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener = urllib.request.build_opener(_NoRedirects)


def http_send(method: str, url: str, headers: Mapping[str, str], body: bytes | None, timeout: float,
              insecure_http: bool = False) -> tuple[int, bytes]:
    """One HTTP request: (status, body). Over HTTPS (plain HTTP only when ``insecure_http``),
    checked against the system's certificate authorities or those in ``$SSL_CERT_FILE``; no
    redirect is followed (its status is the answer), and the whole answer has to come in
    ``timeout`` seconds and MAX_ANSWER bytes. Raises OSError when there is no answer."""
    if not url.startswith(("https://", "http://") if insecure_http else ("https://",)):
        raise OSError("not an https address")
    deadline = time.monotonic() + timeout
    request = urllib.request.Request(url, data=body, method=method, headers={"User-Agent": "AudioCool-Desktop", **headers})
    try:
        response = _opener.open(request, timeout=timeout)
    except urllib.error.HTTPError as e:
        response = e
    with response:
        data = bytearray()
        while chunk := response.read(65536):
            data += chunk
            if len(data) > MAX_ANSWER:
                raise OSError(f"an answer of more than {MAX_ANSWER} bytes")
            if time.monotonic() > deadline:
                raise OSError(f"no whole answer in {timeout:g} s")
        return response.getcode(), bytes(data)


def _said(data: Any) -> str:
    """What Keycloak said of an error, in one short line: its own words, never more."""
    if isinstance(data, (bytes, bytearray)):
        try:
            data = json.loads(data)
        except ValueError:
            return ""
    if not isinstance(data, dict):
        return ""
    words = [str(data[k]) for k in ("error", "errorMessage", "error_description") if isinstance(data.get(k), str)]
    return re.sub(r"[\x00-\x1f\x7f]+", " ", ": ".join(words))[:200]


class Keycloak:
    """Keycloak's admin API for the deployment's realm, called as the teams client's service
    account. ``send`` makes one HTTP request (http_send's arguments; tests give their own). Once a
    request finds Keycloak out of reach (no answer, or none in TIMEOUT), every call fails at once
    for DOWN_FOR seconds, without asking it: so requests don't each wait out the timeout."""

    def __init__(self, settings: Settings, send: Callable[..., tuple[int, bytes]] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.settings = settings
        self._send = send or partial(http_send, insecure_http=settings.insecure_http)
        self._clock = clock
        self._lock = threading.Lock()
        self._token: str | None = None
        self._until = 0.0
        self._down_until = 0.0

    def call(self, method: str, path: str, query: Mapping[str, Any] | None = None, body: Any = None) -> tuple[int, Any]:
        """One call of the admin API (``path`` under ``/admin/realms/REALM``): its status and
        the JSON it answered with (None for none). A token the API refuses is fetched again once."""
        url = self.settings.admin_url + path + ("?" + urllib.parse.urlencode(query) if query else "")
        payload = None if body is None else json.dumps(body).encode()
        headers = {"Accept": "application/json", **({"Content-Type": "application/json"} if payload is not None else {})}
        for fresh in (False, True):
            token = self._bearer(fresh)
            status, data = self._exchange(method, url, {**headers, "Authorization": "Bearer " + token}, payload)
            if status != 401:
                break
        if not data.strip():
            return status, None
        try:
            return status, json.loads(data)
        except ValueError:
            if 200 <= status < 300:
                raise Unavailable(UNAVAILABLE, f"Keycloak answered {method} {path} with something that isn't JSON") from None
            return status, None

    def _bearer(self, fresh: bool) -> str:
        with self._lock:
            if fresh or self._token is None or self._clock() >= self._until:
                self._sign_in()
            return self._token  # type: ignore[return-value]

    def _sign_in(self) -> None:
        """A token for the service account: the client-credentials grant, with the secret read
        from its file each time (so that a new one is taken up without a restart)."""
        path = self.settings.client_secret_file
        try:
            secret = path.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as e:
            raise Unavailable(UNAVAILABLE, f"the teams client's secret can't be read from {path} ({type(e).__name__})") from None
        if not secret:
            raise Unavailable(UNAVAILABLE, f"the teams client's secret file {path} is empty")
        form = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": self.settings.client_id,
                                       "client_secret": secret}).encode()
        status, data = self._exchange("POST", self.settings.token_url,
                                      {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}, form)
        if status != 200:
            said = _said(data)
            raise Unavailable(UNAVAILABLE, f"Keycloak refused the teams client {self.settings.client_id}'s sign-in "
                                           f"(HTTP {status}{': ' + said if said else ''}): check {ENV['client_id']}, the secret "
                                           f"in {path}, and that the client has a service account")
        try:
            answer = json.loads(data)
            token, lifetime = answer["access_token"], float(answer.get("expires_in", 60))
        except (ValueError, KeyError, TypeError):
            token, lifetime = None, 0.0
        if not isinstance(token, str) or not token:
            raise Unavailable(UNAVAILABLE, "Keycloak's token endpoint answered with something that isn't a token")
        self._token = token
        self._until = self._clock() + max(0.0, min(lifetime, 3600.0) - TOKEN_MARGIN)

    def _exchange(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> tuple[int, bytes]:
        where = urllib.parse.urlsplit(url)
        if self._clock() < self._down_until:
            raise Unavailable(UNAVAILABLE, f"Keycloak couldn't be reached at {where.scheme}://{where.netloc} a moment ago, "
                                           f"and isn't asked again for {DOWN_FOR:g} s")
        try:
            return self._send(method, url, headers, body, TIMEOUT)
        except TeamsError:
            raise
        except Exception as e:  # noqa: BLE001 (no answer, whatever the reason: told in one line)
            self._down_until = self._clock() + DOWN_FOR
            raise Unavailable(UNAVAILABLE, f"Keycloak can't be reached at {where.scheme}://{where.netloc} "
                                           f"({type(e).__name__}: {str(e)[:120]})") from None


# -- what a token says ---------------------------------------------------------------------------


def mark_groups(groups: Iterable[str], parent: str | None) -> list[dict[str, Any]]:
    """A person's groups as their token names them, each marked: ``[{path, name, team, owner}]``,
    in the token's order. A team is a group directly under ``parent``; a path under a team puts
    the team in the list, and ``<team>/owners`` makes the person its owner and isn't listed
    itself. A deeper group under a team is listed as it is too, not as a team. With ``parent``
    None (teams off), nothing is a team. Nothing is asked of Keycloak."""
    shown: dict[str, dict[str, Any]] = {}

    def add(path: str, team: bool = False, owner: bool = False) -> None:
        entry = shown.setdefault(path, {"path": path, "name": path.rstrip("/").rsplit("/", 1)[-1] or path, "team": team, "owner": False})
        entry["owner"] = entry["owner"] or owner

    for path in groups:
        if not isinstance(path, str) or not path:
            continue
        if parent and path.startswith(parent + "/") and path[len(parent) + 1:].split("/")[0]:
            name, _, below = path[len(parent) + 1:].partition("/")
            add(f"{parent}/{name}", team=True, owner=below == OWNERS)
            if below and below != OWNERS:
                add(path)
        else:
            add(path)
    return list(shown.values())


def shown_groups(identity: Identity, teams: "Teams | None") -> list[dict[str, Any]] | None:
    """For the page (signedIn's groups): the groups ``identity``'s token names, marked as
    mark_groups does, by the server's ``teams`` (create_app's); None while teams are off."""
    return None if teams is None else teams.mark(identity.groups)


def current_groups(teams: "Teams | None", subject: Any) -> list[str] | None:
    """The full paths of the groups Keycloak has the login ``subject`` (its user id) directly in
    now, by the server's ``teams``; None while teams are off, or where Teams.current_groups has
    none to give. It may wait on Keycloak (TIMEOUT), so call it off the event loop."""
    return None if teams is None else teams.current_groups(subject)


# -- the rules ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Team:
    id: str
    name: str
    path: str


@dataclass(frozen=True)
class Caller:
    """Who asks, as Keycloak has them now: their id and username (from their token), the full
    paths of the groups Keycloak has them directly in (and those groups, ``{id, path, ...}``), and
    what those make them."""

    id: str
    username: str
    paths: frozenset[str]
    admin: bool     # an admin by their token (the browser's sign-in) and in the admins group now
    user: bool      # in the users group now: may be on a team
    allowed: bool   # in the users or the admins group now: may use the server at all
    groups: tuple[dict[str, Any], ...] = field(default=(), compare=False)

    def on(self, team: Team) -> bool:
        return in_group(self.paths, team.path)

    def owns(self, team: Team) -> bool:
        return f"{team.path}/{OWNERS}" in self.paths


def _person(user: Any) -> dict[str, Any] | None:
    """A login as the routes give it: ``{id, username, name}`` (no address)."""
    if not isinstance(user, dict) or not isinstance(user.get("id"), str) or not isinstance(user.get("username"), str):
        return None
    name = " ".join(str(user.get(k) or "").strip() for k in ("firstName", "lastName")).strip()
    return {"id": user["id"], "username": user["username"], "name": name or None}


class Teams:
    """The teams of one deployment, kept at its Keycloak (``keycloak``: a Keycloak, made from the
    settings unless given). Each public method takes the asking person's auth.Identity, asks
    Keycloak what it needs, decides, and changes what it may; each raises TeamsError to refuse.
    The changes to one team, and the making of teams, are made one at a time here."""

    def __init__(self, settings: Settings, keycloak: Keycloak | None = None, clock: Callable[[], float] = time.monotonic):
        self.settings = settings
        self.keycloak = keycloak or Keycloak(settings)
        self._clock = clock
        self._ids: dict[str, str] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self._logins: tuple[float, list[dict[str, Any]]] | None = None
        self._current: dict[str, tuple[float, tuple[str, ...] | None]] = {}
        self._asking = threading.BoundedSemaphore(WORKERS)  # current_groups's calls of Keycloak at once
        #: Drops what is shared with the group of a path and every group under it (the server's
        #: Spaces.drop_group_shares, given by routes): None, and nothing is dropped.
        self.drop_shares: Callable[[str], Any] | None = None
        #: How many meetings the library of the team of an id has (the server's
        #: Spaces.team_meetings, given by routes): a team is deleted only once it has none. None,
        #: and nothing is counted.
        self.meetings_of: Callable[[str], int] | None = None
        #: For deleting the team of an id: a context that says whether it may be deleted now, and
        #: puts nothing into its library meanwhile (the server's Spaces.team_closing, given by
        #: routes). None, and nothing waits on it.
        self.closing: Callable[[str], Any] | None = None
        #: Removes the library of a team that has been deleted, which has no meetings (the
        #: server's Spaces.drop_team_library, given by routes). None, and nothing is removed.
        self.drop_library: Callable[[str], Any] | None = None
        self._looked: dict[str, tuple[float, Team | None]] = {}  # lookup's answers, by id
        self._mine: dict[tuple, tuple[float, tuple[Team, ...]]] = {}  # teams_of's, by subject and token groups
        self._forgot = 0  # how many times they have been forgotten (forget_teams)
        # people_on_teams's answers, by subject and token groups (None: Keycloak couldn't say), the
        # people on each team by its id, the reads of them going on, and how many may at once.
        self._people: dict[tuple, tuple[float, tuple[tuple[Team, tuple[dict[str, Any], ...]], ...] | None]] = {}
        self._on_team: dict[str, tuple[float, tuple[dict[str, Any], ...]]] = {}
        self._reading: dict[tuple, threading.Event] = {}
        self._readers = threading.BoundedSemaphore(WORKERS)
        self._people_forgot = 0  # how many times they have been forgotten (forget_teams, forget_people)

    @property
    def parent(self) -> str:
        return self.settings.parent

    def mark(self, groups: Iterable[str]) -> list[dict[str, Any]]:
        return mark_groups(groups, self.settings.parent)

    def forget_logins(self) -> None:
        """The users group's members, as kept for the login search (LOGINS_FRESH), are read again
        at the next search: somebody has been put in it (signups.py's Let in)."""
        with self._guard:
            self._logins = None

    def forget_teams(self, path: str) -> None:
        """The teams kept by lookup at the path ``path``, or under it, are looked up again at
        their next use: the team there has been deleted, or one is about to be made there."""
        path = path.rstrip("/")
        with self._guard:
            self._forgot += 1
            self._looked = {k: v for k, v in self._looked.items()
                            if not (v[1] is not None and (v[1].path == path or v[1].path.startswith(path + "/")))}
            self._mine.clear()
            self._people_forgot += 1
            self._people.clear()
            self._on_team.clear()

    def forget_people(self, team_id: str) -> None:
        """The people on the team of an id, and everybody's teams with their people
        (people_on_teams), are read again at their next use: somebody was put on it or taken off."""
        with self._guard:
            self._people_forgot += 1
            self._on_team.pop(team_id, None)
            self._people.clear()

    def forget_group(self, path: str) -> None:
        """The id kept of the group of a full path (_id_of) is looked up again at its next use:
        Keycloak no longer has a group by that id."""
        self._ids.pop(path, None)

    # The routes' work.

    def list(self, identity: Identity) -> dict[str, Any]:
        """The asker's teams (every team, for an admin, up to MAX_TEAMS), each with how many are on
        it, and whether they may make one. Somebody's own teams come from the groups Keycloak has
        them in, so every one of them is there, however many teams there are."""
        caller = self._caller(identity)
        teams = self._teams() if caller.admin else self._teams_of(caller)
        with ThreadPoolExecutor(max_workers=4) as pool:
            rosters = list(pool.map(self._roster, teams))
        listed = [{**self._about(team, caller), "members": len(people)} for team, (people, _) in zip(teams, rosters)]
        listed.sort(key=lambda t: (t["name"].casefold(), t["name"]))
        return {"teams": listed, "canCreate": self._may_create(caller), "parent": self.settings.parent}

    def detail(self, identity: Identity, team_id: Any) -> dict[str, Any]:
        """A team, with everybody on it: for its members and owners, and admins."""
        team = self._team(team_id)
        caller = self._caller(identity)
        if not (caller.admin or caller.on(team)):
            raise NotFound("no such team")
        return self._detail(team, caller)

    def create(self, identity: Identity, name: Any) -> dict[str, Any]:
        """Makes a team called ``name``, with the asker as its first owner: not where a team's
        name is the same (name_key), as Keycloak finds them, and not past the asker's
        max_per_person teams (an admin's: no limit). What was shared with a team of its path
        before is dropped first, and nothing is made if that can't be."""
        name = team_name(name)
        key = name_key(name)
        caller = self._caller(identity)
        if self.settings.creators == "admins" and not caller.admin:
            raise Forbidden("only an admin can make a team on this server")
        if not caller.user:
            raise Forbidden(f"only somebody in {self.settings.users_group} can own a team, and Keycloak doesn't have you in it")
        parent = self._id_of(self.settings.parent)
        with self._lock(parent):
            if self._named_so(parent, name, key):
                raise Conflict(f"there is a team called {name} already")
            if not caller.admin:
                mine = self._made_by(parent, caller.id, self.settings.max_per_person)
                if mine >= self.settings.max_per_person:
                    raise Forbidden(f"you have made {mine} teams, the most one person may make on this server: "
                                    "an admin can delete one of them, or make the team")
            path = f"{self.settings.parent}/{name}"
            where = "/".join(urllib.parse.quote(part, safe="") for part in path.strip("/").split("/"))
            try:
                # (A group there that Keycloak doesn't let the client see is a refusal, so nothing
                # of what is shared with it is dropped.)
                self._kc("GET", f"/group-by-path/{where}", missing="")
            except NotFound:
                pass  # no group of that very path: what was shared with one before is no team's
            else:
                raise Conflict(f"there is a team called {name} already")
            try:
                self._drop_shares(path)
            except TeamsError as e:
                raise Unavailable("the team can't be made just now (an admin can see why in the server's log)", str(e)) from None
            made = self._kc("POST", f"/groups/{parent}/children", ok=(201,),
                            body={"name": name, "attributes": {CREATED_BY: [caller.id], NAME_KEY: [key]}},
                            clash=f"there is a team called {name} already")
            team = self._as_team(made, parent)
            if team is None:
                raise Unavailable(UNAVAILABLE, f"Keycloak's answer to making the team {name} isn't the group made under {self.settings.parent}")
            try:
                owners = self._make_owners(team)
                self._kc("PUT", f"/users/{caller.id}/groups/{team.id}", ok=(204,))
                self._kc("PUT", f"/users/{caller.id}/groups/{owners}", ok=(204,))
            except TeamsError:
                try:
                    self._kc("DELETE", f"/groups/{team.id}", ok=(204,))
                except TeamsError as e:
                    log.warning("Teams: the half-made team %s couldn't be taken out again: %s", team.path, e)
                raise
        log.info("Teams: %s made the team %s", caller.username, team.path)
        return self._detail(team, self._caller(identity))

    def put_member(self, identity: Identity, team_id: Any, user: Any, owner: Any = None) -> dict[str, Any]:
        """Puts the login ``user`` (their id) on a team, as an owner (``owner`` true), not as one
        (false: an owner stops being one), or as they are (None: a member if they weren't on it)."""
        if not isinstance(user, str) or not ID.fullmatch(user):
            raise BadRequest("say whom to put on the team: a login's id, as the login search gives it")
        if owner is not None and not isinstance(owner, bool):
            raise BadRequest('"owner" is true or false')
        team = self._team(team_id)
        with self._lock(team.id):
            caller = self._caller(identity)
            self._may_manage(caller, team)
            person = self._login(user)
            groups = self._groups_of(user)
            if self.settings.users_group not in {g["path"] for g in groups}:
                # (Told as no login at all: who the realm has that may not use AudioCool is
                # nobody's business here.)
                raise NotFound("no such login", f"the login {user} isn't directly in {self.settings.users_group}")
            direct = {g["id"] for g in groups}
            owners = self._owners_group(team)
            if team.id not in direct:
                self._kc("PUT", f"/users/{user}/groups/{team.id}", ok=(204,))
            if owner:
                if owners is None:
                    owners = self._make_owners(team)
                if owners not in direct:
                    self._kc("PUT", f"/users/{user}/groups/{owners}", ok=(204,))
            elif owner is False and owners is not None and owners in direct:
                if not self._other_owners(owners, user):
                    raise Conflict(f"{person['username']} is the team's last owner: make somebody else an owner first")
                self._kc("DELETE", f"/users/{user}/groups/{owners}", ok=(204,))
            self.forget_people(team.id)
        log.info("Teams: %s put %s on %s%s", caller.username, person["username"], team.path,
                 " as an owner" if owner else " (not an owner)" if owner is False else "")
        return self._detail(team, self._caller(identity))

    def remove_member(self, identity: Identity, team_id: Any, user: Any) -> dict[str, Any] | None:
        """Takes the login ``user`` off a team: out of its group, its owners group and any group
        under it. The team as it is then, or None when the asker may no longer see it (they left)."""
        team = self._team(team_id)
        if not isinstance(user, str) or not ID.fullmatch(user):
            raise NotFound("that person isn't on the team")
        with self._lock(team.id):
            caller = self._caller(identity)
            if not (user == caller.id and caller.on(team)):  # anybody may leave
                self._may_manage(caller, team)
            groups = self._groups_of(user)
            inside = [g for g in groups if g["path"] == team.path or g["path"].startswith(team.path + "/")]
            if not inside:
                raise NotFound("that person isn't on the team")
            owners = self._owners_group(team)
            if owners is not None and owners in {g["id"] for g in inside} and self._counts_as_owner(user, groups) \
                    and not self._other_owners(owners, user):
                raise Conflict("that is the team's last owner: make somebody else an owner first"
                               if user != caller.id else "you are the team's last owner: make somebody else an owner first")
            for group in sorted(inside, key=lambda g: g["path"].count("/"), reverse=True):
                self._kc("DELETE", f"/users/{user}/groups/{group['id']}", ok=(204,))
            self.forget_people(team.id)
        log.info("Teams: %s took %s off %s", caller.username, "themselves" if user == caller.id else user, team.path)
        caller = self._caller(identity)
        return self._detail(team, caller) if caller.admin or caller.on(team) else None

    def delete(self, identity: Identity, team_id: Any) -> None:
        """Deletes a team, with its owners group: admins only, and only once the team's library
        has no meetings (meetings_of), which would be nobody's to reach; its library, empty, goes
        with it (drop_library)."""
        team = self._team(team_id)
        with self._lock(team.id):
            caller = self._caller(identity)
            if not caller.admin:
                if caller.allowed and caller.on(team):
                    raise Forbidden("only an admin can delete a team")
                raise NotFound("no such team")
            # (Nothing is put into the team's library while it is counted and the team deleted.)
            with self.closing(team.id) if self.closing is not None else contextlib.nullcontext(True) as free:
                if not free:
                    raise Conflict("a meeting is being put into the team's library just now: try again shortly")
                if self.meetings_of is not None:
                    try:
                        count = int(self.meetings_of(team.id))
                    except Exception as e:  # noqa: BLE001 (whatever went wrong: told in one line)
                        raise Unavailable("the team's library can't be read just now, so the team isn't deleted",
                                          f"the meetings of {team.path} couldn't be counted ({type(e).__name__}: {str(e)[:120]})") from None
                    if count:
                        raise Conflict(f"the team's library has {count} meeting{'' if count == 1 else 's'}: "
                                       "move them out or delete them first")
                self._kc("DELETE", f"/groups/{team.id}", ok=(204,), missing="no such team")
            log.info("Teams: %s deleted the team %s", caller.username, team.path)
            if self.drop_library is not None:
                try:
                    self.drop_library(team.id)
                except Exception:  # noqa: BLE001 - the team is deleted all the same; its empty library goes at the next look
                    log.exception("Teams: the library of the deleted team %s couldn't be removed", team.path)
            try:
                self._drop_shares(team.path)
            except TeamsError as e:
                # (Dropped again before a team of that path is made: create.)
                log.warning("Teams: what was shared with the deleted team %s is still kept: %s", team.path, e)

    def logins(self, identity: Identity, q: Any = "") -> dict[str, Any]:
        """The logins in the users group whose username or name has ``q`` in it, or whose
        address is ``q``, for putting them on a team or sharing with them: ``{people: [{id,
        username, name}]}``, at most LOGINS_SHOWN, those whose username starts with ``q`` first.
        Only enabled logins directly in the group. An address is matched only whole, and never
        given: a part of one would let somebody find out the addresses a letter at a time. (The
        guard has let only people in the users or admins group this far; nothing here changes, so
        their token is taken as it is.)"""
        query = " ".join(str(q or "").split()).casefold()[:100]
        found = []
        for user in self._users_members():
            person = _person(user)
            if person is None or user.get("enabled") is False:
                continue
            username, name = person["username"].casefold(), (person["name"] or "").casefold()
            if not query or query in username or query in name or query == str(user.get("email") or "").strip().casefold():
                found.append((not username.startswith(query), username, person))
        found.sort(key=lambda f: f[:2])
        return {"people": [person for _, _, person in found[:LOGINS_SHOWN]]}

    def lookup(self, team_id: Any) -> Team | None:
        """The team of the id ``team_id`` as Keycloak has it now (its name and path), for the
        teams' libraries (the server's Spaces.team_now): None where Keycloak says there is no
        such team. Raises TeamsError where it can't say (Keycloak not answering as it should, or
        WORKERS of these and current_groups waiting on it already), and the caller goes by what
        it last knew. Each answer is kept for GROUPS_FRESH seconds, None too; those of a team
        deleted here, or of the path a team is made at, are forgotten then (forget_teams). It may
        wait on Keycloak, so call it off the event loop."""
        if not isinstance(team_id, str) or not ID.fullmatch(team_id):
            return None
        now = self._clock()
        with self._guard:
            kept, forgot = self._looked.get(team_id), self._forgot
        if kept is not None and 0 <= now - kept[0] < GROUPS_FRESH:
            return kept[1]
        if not self._asking.acquire(blocking=False):
            raise Unavailable(UNAVAILABLE, f"Keycloak is slow: the team {team_id} isn't asked for now")
        try:
            try:
                found: Team | None = self._team(team_id)
            except NotFound:
                found = None
        finally:
            self._asking.release()
        with self._guard:
            if self._forgot == forgot:  # (not where a team went or came meanwhile: asked again next time)
                if len(self._looked) >= GROUPS_KEPT:
                    self._looked = {k: v for k, v in self._looked.items() if 0 <= now - v[0] < GROUPS_FRESH}
                    if len(self._looked) >= GROUPS_KEPT:
                        self._looked.clear()
                self._looked[team_id] = (now, found)
        return found

    def teams_of(self, identity: Identity) -> list[Team]:
        """The teams the person ``identity`` names is on, each as Keycloak has it now (its id),
        of those their token's groups name too, which is what lets them into a team's library:
        for the list of their teams' libraries (the server's /ui/api/team-libraries). Each answer
        is kept for GROUPS_FRESH seconds, for that person with those groups; raises TeamsError
        where Keycloak can't say (and WORKERS of these and current_groups wait on it at most)."""
        groups = tuple(sorted({g for g in identity.groups if isinstance(g, str)}))
        mark, now = (identity.subject, groups), self._clock()
        with self._guard:
            kept, forgot = self._mine.get(mark), self._forgot
        if kept is not None and 0 <= now - kept[0] < GROUPS_FRESH:
            return list(kept[1])
        if not self._asking.acquire(blocking=False):
            raise Unavailable(UNAVAILABLE, f"Keycloak is slow: the teams of {identity.username} aren't asked for now")
        try:
            found = tuple(team for team in self._teams_of(self._caller(identity)) if in_group(groups, team.path))
        finally:
            self._asking.release()
        with self._guard:
            if self._forgot == forgot:
                if len(self._mine) >= GROUPS_KEPT:
                    self._mine = {k: v for k, v in self._mine.items() if 0 <= now - v[0] < GROUPS_FRESH}
                    if len(self._mine) >= GROUPS_KEPT:
                        self._mine.clear()
                self._mine[mark] = (now, found)
        return list(found)

    def people_on_teams(self, identity: Identity, wait: float = PEOPLE_WAIT) -> list[tuple[Team, tuple[dict[str, Any], ...]]] | None:
        """The teams the person ``identity`` names is on, as teams_of finds them, each with
        everybody on it whose login is switched on, ``{id, username, first, last}``: for
        suggesting which team a meeting of theirs goes to, by the people named in it (suggest.py).
        Read from Keycloak in a thread of its own, at most WORKERS at once, at most once every
        GROUPS_FRESH seconds for each person (and each team's people at most once in that time
        for everybody: _team_people), and waited on for at most ``wait`` seconds, and only where
        nothing is known yet of that person: otherwise the last answer is given at once, while it
        is read again. None until there is one, and where Keycloak couldn't say (kept for
        GROUPS_FRESH seconds too). So a slow Keycloak holds up no list of meetings; somebody put
        on a team or taken off here counts at once (forget_people)."""
        groups = tuple(sorted({g for g in identity.groups if isinstance(g, str)}))
        mark, now = (identity.subject, groups), self._clock()
        with self._guard:
            kept, reading = self._people.get(mark), self._reading.get(mark)
            fresh = kept is not None and 0 <= now - kept[0] < GROUPS_FRESH
            start = not fresh and reading is None and self._readers.acquire(blocking=False)
            if start:
                reading = self._reading[mark] = threading.Event()
                forgot = self._people_forgot
        if start:
            try:
                threading.Thread(target=self._read_people, args=(identity, mark, groups, reading, forgot),
                                 name="audiocool-teams-people", daemon=True).start()
            except Exception:  # noqa: BLE001 - no thread to be had: asked again next time
                log.exception("Teams: the people on the teams of %s couldn't be read", identity.username)
                with self._guard:
                    self._reading.pop(mark, None)
                self._readers.release()
                reading.set()
        if kept is None and reading is not None:
            reading.wait(max(0.0, wait))
            with self._guard:
                kept = self._people.get(mark)
        return None if kept is None or kept[1] is None else list(kept[1])

    def _read_people(self, identity: Identity, mark: tuple, groups: tuple[str, ...], reading: threading.Event, forgot: int) -> None:
        """people_on_teams's reading, in a thread of its own: its answer kept, None where Keycloak
        couldn't say (not where a team went or came, or somebody was put on one, meanwhile: asked
        again next time)."""
        found = None
        try:
            mine = [team for team in self._teams_of(self._caller(identity)) if in_group(groups, team.path)]
            found = tuple((team, self._team_people(team)) for team in mine)
        except TeamsError as e:
            log.info("Teams: the people on the teams of %s can't be had from Keycloak now, so no team is suggested to them: %s",
                     identity.username, e)
        except Exception:  # noqa: BLE001 - whatever went wrong: nothing suggested, and told to the log
            log.exception("Teams: the people on the teams of %s couldn't be read", identity.username)
        finally:
            with self._guard:
                if self._people_forgot == forgot:
                    now = self._clock()
                    if len(self._people) >= GROUPS_KEPT:
                        self._people = {k: v for k, v in self._people.items() if 0 <= now - v[0] < GROUPS_FRESH}
                        if len(self._people) >= GROUPS_KEPT:
                            self._people.clear()
                    self._people[mark] = (now, found)
                self._reading.pop(mark, None)
            self._readers.release()
            reading.set()

    def _team_people(self, team: Team) -> tuple[dict[str, Any], ...]:
        """Everybody on a team whose login is switched on, ``{id, username, first, last}``, as
        kept for GROUPS_FRESH seconds for everybody who asks."""
        now = self._clock()
        with self._guard:
            kept, forgot = self._on_team.get(team.id), self._people_forgot
        if kept is not None and 0 <= now - kept[0] < GROUPS_FRESH:
            return kept[1]
        people, _ = self._roster(team, names=True)
        found = tuple(people)
        with self._guard:
            if self._people_forgot == forgot:
                if len(self._on_team) >= GROUPS_KEPT:
                    self._on_team = {k: v for k, v in self._on_team.items() if 0 <= now - v[0] < GROUPS_FRESH}
                    if len(self._on_team) >= GROUPS_KEPT:
                        self._on_team.clear()
                self._on_team[team.id] = (now, found)
        return found

    def current_groups(self, subject: Any) -> list[str] | None:
        """The full paths of the groups Keycloak has the login ``subject`` (its user id) directly
        in now, sorted, for a request that carries no groups of its own (one let in by the
        person's agent token: an agent sees what its owner may see). None where there are none to
        give, which the caller takes as no groups at all: an id that isn't one, a login Keycloak
        hasn't or doesn't let the client see, one switched off, one not directly in the users
        group, or Keycloak not answering as it should. Each answer is kept for GROUPS_FRESH
        seconds, None too, so that a Keycloak that doesn't answer isn't asked again by every
        request in that time. It runs in the server's threads (sharing's, for an agent's
        request): at most WORKERS of them wait on Keycloak here at once, and another request
        meanwhile gets None at once (not kept)."""
        if not isinstance(subject, str) or not ID.fullmatch(subject):
            return None
        now = self._clock()
        with self._guard:
            kept = self._current.get(subject)
        if kept is not None and 0 <= now - kept[0] < GROUPS_FRESH:
            return None if kept[1] is None else list(kept[1])
        if not self._asking.acquire(blocking=False):
            log.info("Teams: Keycloak is slow: the groups of the login %s aren't asked for now, so it counts as in none", subject)
            return None
        found: tuple[str, ...] | None = None
        try:
            user = self._kc("GET", f"/users/{subject}", missing="", forbidden="")
            if isinstance(user, dict) and user.get("id") == subject and user.get("enabled") is True:
                paths = tuple(sorted({g["path"] for g in self._groups_of(subject)}))
                if self.settings.users_group in paths:
                    found = paths
        except TeamsError as e:
            if not isinstance(e, NotFound):
                log.warning("Teams: the groups of the login %s can't be had from Keycloak now, so it counts as in none: %s", subject, e)
        finally:
            self._asking.release()
        with self._guard:
            if len(self._current) >= GROUPS_KEPT:
                self._current = {k: v for k, v in self._current.items() if 0 <= now - v[0] < GROUPS_FRESH}
                if len(self._current) >= GROUPS_KEPT:
                    self._current.clear()
            self._current[subject] = (now, found)
        return None if found is None else list(found)

    # What Keycloak has.

    def _caller(self, identity: Identity) -> Caller:
        groups = self._groups_of(identity.subject)
        paths = frozenset(g["path"] for g in groups)
        admins = self.settings.admins_group
        in_admins = admins is not None and in_group(paths, admins)
        user = in_group(paths, self.settings.users_group)
        return Caller(identity.subject, identity.username, paths, admin=bool(identity.admin) and in_admins, user=user,
                      allowed=user or in_admins, groups=tuple(groups))

    def _may_create(self, caller: Caller) -> bool:
        return caller.user and (self.settings.creators == "users" or caller.admin)

    def _may_manage(self, caller: Caller, team: Team) -> None:
        if not caller.allowed:
            raise Forbidden("Keycloak no longer has you among the people who may use AudioCool")
        if caller.admin or caller.owns(team):
            return
        if caller.on(team):
            raise Forbidden("only the team's owners and admins can change who is on it")
        raise NotFound("no such team")

    def _about(self, team: Team, caller: Caller) -> dict[str, Any]:
        return {"id": team.id, "path": team.path, "name": team.name, "owner": caller.owns(team), "member": caller.on(team),
                "canManage": caller.admin or caller.owns(team)}

    def _detail(self, team: Team, caller: Caller) -> dict[str, Any]:
        people, owners = self._roster(team)
        members = [{**p, "owner": p["id"] in owners} for p in people]
        members.sort(key=lambda p: (not p["owner"], (p["name"] or p["username"]).casefold(), p["username"]))
        return {**self._about(team, caller), "members": members,
                "owners": [{k: p[k] for k in ("id", "username", "name")} for p in members if p["owner"]]}

    def _teams_of(self, caller: Caller) -> list[Team]:
        """The teams somebody is on, by the groups Keycloak has them directly in: a team's own
        group, or one under it (then the team is looked up by its path)."""
        parent, under = self._id_of(self.settings.parent), self.settings.parent + "/"
        found: dict[str, Team | None] = {}
        for group in caller.groups:
            name = group["path"][len(under):].split("/")[0] if group["path"].startswith(under) else ""
            if not name:
                continue
            path = under + name
            if group["path"] == path:
                found[path] = self._as_team({**group, "name": name}, parent)
            else:
                found.setdefault(path, None)
        for path in [p for p, team in found.items() if team is None]:
            where = "/".join(urllib.parse.quote(part, safe="") for part in path.strip("/").split("/"))
            try:
                found[path] = self._as_team(self._kc("GET", f"/group-by-path/{where}", missing="", forbidden=""), parent)
            except NotFound:
                pass
        return [team for team in found.values() if team is not None]

    def _named_so(self, parent: str, name: str, key: str) -> bool:
        """Whether a team under the parent has a name that is the same as ``name`` (its key
        ``key``), as Keycloak finds them: by the key the teams made here keep, and by Keycloak's
        own search of the parent's groups by name (case aside), for a team made elsewhere."""
        if any(isinstance(g.get("attributes"), dict) and key in (g["attributes"].get(NAME_KEY) or [])
               for g in self._searched(parent, NAME_KEY, key, 1)):
            return True
        for words in dict.fromkeys((name, folded(name))):
            for group in self._pages(f"/groups/{parent}/children", MAX_TEAMS, {"search": words, "briefRepresentation": "true",
                                                                               "subGroupsCount": "false"}, missing="teams aren't set up"):
                if isinstance(group, dict) and isinstance(group.get("name"), str) and name_key(group["name"]) == key:
                    return True
        return False

    def _made_by(self, parent: str, user: str, most: int) -> int:
        """How many teams under the parent the login ``user`` made (by the attribute each keeps),
        counted up to ``most``."""
        return sum(1 for g in self._searched(parent, CREATED_BY, user, most)
                   if isinstance(g.get("attributes"), dict) and user in (g["attributes"].get(CREATED_BY) or []))

    def _searched(self, parent: str, attribute: str, value: str, most: int) -> list[dict[str, Any]]:
        """The groups directly under the parent whose ``attribute`` has ``value``, by Keycloak's
        search of the realm's groups by attribute, up to ``most``."""
        out: list[dict[str, Any]] = []

        def has(group: dict[str, Any]) -> bool:
            attributes = group.get("attributes")
            return isinstance(attributes, dict) and value in (attributes.get(attribute) or [])

        if most < 1:
            return out
        for group in self._found({"q": f"{attribute}:{value}"}, has):
            if group.get("parentId") == parent and self._as_team(group, parent) is not None:
                out.append(group)
                if len(out) >= most:
                    break
        return out

    def _found(self, query: Mapping[str, str], match: Callable[[dict[str, Any]], bool]) -> Iterator[dict[str, Any]]:
        """The groups that Keycloak's search of the realm's groups finds (``query``: its q, or its
        search by name), with their attributes and roles, as ``match`` picks them out of its
        answer: a page of the matches at a time, each under its ancestors."""
        first = 0
        while True:
            page = self._kc("GET", "/groups", query={**query, "briefRepresentation": "false", "first": first, "max": PAGE})
            if not isinstance(page, list):
                raise Unavailable(UNAVAILABLE, "Keycloak's answer to its search of the groups isn't a list")
            matched = 0
            queue = [g for g in page if isinstance(g, dict)]
            while queue:
                group = queue.pop()
                queue += [g for g in group.get("subGroups") or [] if isinstance(g, dict)]
                if match(group):
                    matched += 1
                    yield group
            if matched < PAGE:
                return
            first += PAGE

    def _drop_shares(self, path: str) -> None:
        """What is shared with the group ``path`` and every group under it, dropped (drop_shares),
        and the teams kept there forgotten (forget_teams): a team's library that knew that path
        forgets it too (drop_group_shares), and isn't to be told it again by a team kept of it."""
        self.forget_teams(path)
        if self.drop_shares is None:
            return
        try:
            self.drop_shares(path)
        except Exception as e:  # noqa: BLE001 (whatever went wrong: told in one line)
            raise Unavailable(UNAVAILABLE, f"what was shared with {path} couldn't be dropped ({type(e).__name__}: {str(e)[:120]})") from None

    def _teams(self) -> list[Team]:
        parent = self._id_of(self.settings.parent)
        try:
            found = self._pages(f"/groups/{parent}/children", MAX_TEAMS, {"briefRepresentation": "true", "subGroupsCount": "false"},
                                missing="teams aren't set up")
        except NotFound:
            self._ids.pop(self.settings.parent, None)  # the parent was made again since: its new id next time
            raise Unavailable(UNAVAILABLE, f"the parent group {self.settings.parent} went away while it was read") from None
        return [team for group in found if (team := self._as_team(group, parent)) is not None]

    def _team(self, team_id: Any) -> Team:
        """The team of the id a request names: a group directly under the parent, by what
        Keycloak says of it now. Anything else is no team (404), and nothing is done to it."""
        if not isinstance(team_id, str) or not ID.fullmatch(team_id):
            raise NotFound("no such team")
        group = self._kc("GET", f"/groups/{team_id}", missing="no such team", forbidden="no such team")
        team = self._as_team(group, self._id_of(self.settings.parent))
        if team is None and isinstance(group, dict) and group.get("parentId") != self._ids.get(self.settings.parent) \
                and self._as_team({**group, "parentId": None}, None) is not None:
            # Where it should be, under a parent of another id: the parent was made again since.
            self._ids.pop(self.settings.parent, None)
            team = self._as_team(group, self._id_of(self.settings.parent))
        if team is None:
            raise NotFound("no such team", f"the group {team_id} isn't a team: it isn't directly under {self.settings.parent}")
        return team

    def _as_team(self, group: Any, parent: str) -> Team | None:
        if not isinstance(group, dict):
            return None
        gid, name, path = group.get("id"), group.get("name"), group.get("path")
        if not (isinstance(gid, str) and ID.fullmatch(gid) and isinstance(name, str) and name and isinstance(path, str)):
            return None
        if "/" in name or "~" in name or path != f"{self.settings.parent}/{name}" or group.get("parentId", parent) != parent:
            return None
        return Team(gid, name, path)

    def _owners_group(self, team: Team) -> str | None:
        """The id of the team's owners group, None when it has none (an admin took it out)."""
        found = self._kc("GET", f"/groups/{team.id}/children", missing="no such team",
                         query={"search": OWNERS, "exact": "true", "first": 0, "max": 10, "briefRepresentation": "true",
                                "subGroupsCount": "false"})
        for group in found if isinstance(found, list) else []:
            if isinstance(group, dict) and group.get("name") == OWNERS and group.get("path") == f"{team.path}/{OWNERS}" \
                    and isinstance(group.get("id"), str) and ID.fullmatch(group["id"]):
                return group["id"]
        return None

    def _make_owners(self, team: Team) -> str:
        made = self._kc("POST", f"/groups/{team.id}/children", ok=(201,), body={"name": OWNERS}, missing="no such team")
        if not (isinstance(made, dict) and made.get("path") == f"{team.path}/{OWNERS}" and ID.fullmatch(str(made.get("id")))):
            raise Unavailable(UNAVAILABLE, f"Keycloak's answer to making {team.path}/{OWNERS} isn't that group")
        return made["id"]

    def _counts_as_owner(self, user: str, groups: list[dict[str, str]]) -> bool:
        """Whether an owner, in ``groups`` (Keycloak's for them now), counts for the last-owner
        rule: switched on and directly in the users group."""
        if self.settings.users_group not in {g["path"] for g in groups}:
            return False
        try:
            found = self._kc("GET", f"/users/{user}", missing="", forbidden="")
        except NotFound:
            return False
        return isinstance(found, dict) and found.get("enabled") is True

    def _other_owners(self, owners: str, but: str) -> bool:
        """Whether the owners group ``owners`` has an owner besides the login ``but`` who counts
        (_counts_as_owner): one switched off, or no longer directly in the users group, owns
        nothing for the last-owner rule."""
        for user in self._pages(f"/groups/{owners}/members", MAX_MEMBERS, {"briefRepresentation": "true"}, missing="no such team"):
            if isinstance(user, dict) and isinstance(user.get("id"), str) and user["id"] != but and user.get("enabled") is True \
                    and self.settings.users_group in {g["path"] for g in self._groups_of(user["id"])}:
                return True
        return False

    def _roster(self, team: Team, names: bool = False) -> tuple[list[dict[str, Any]], set[str]]:
        """Everybody on a team, each once (its group's members and those of the groups under
        it), and the ids of its owners. With ``names``, only those whose login is switched on,
        each as ``{id, username, first, last}`` (their first and last names apart, as Keycloak
        has them), for matching them to the names in a meeting (people_on_teams)."""
        people: dict[str, dict[str, Any]] = {}
        owners: set[str] = set()
        queue, read = [(team.id, team.path)], 0
        while queue and read < MAX_SUBGROUPS:
            gid, path = queue.pop(0)
            read += 1
            for user in self._pages(f"/groups/{gid}/members", MAX_MEMBERS, {"briefRepresentation": "true"}, missing="no such team"):
                person = _person(user)
                if person is not None and names:
                    person = None if user.get("enabled") is False else {
                        "id": person["id"], "username": person["username"],
                        **{k: str(user.get(field) or "").strip() or None for k, field in (("first", "firstName"), ("last", "lastName"))}}
                if person is not None:
                    people.setdefault(person["id"], person)
                    if path == f"{team.path}/{OWNERS}":
                        owners.add(person["id"])
            for child in self._pages(f"/groups/{gid}/children", MAX_TEAMS, {"briefRepresentation": "true", "subGroupsCount": "false"},
                                     missing="no such team"):
                if isinstance(child, dict) and isinstance(child.get("id"), str) and ID.fullmatch(child["id"]) \
                        and isinstance(child.get("path"), str) and child["path"].startswith(path + "/"):
                    queue.append((child["id"], child["path"]))
        return list(people.values()), owners

    def _login(self, user: str) -> dict[str, Any]:
        """A login that is switched on; any other id is no such login."""
        found = self._kc("GET", f"/users/{user}", missing="no such login", forbidden="no such login")
        person = _person(found)
        if person is None:
            raise NotFound("no such login")
        if found.get("enabled") is not True:
            raise NotFound("no such login", f"the login {user} is switched off")
        return person

    def _groups_of(self, user: str) -> list[dict[str, str]]:
        """The groups Keycloak has a login directly in now, as ``{id, path}`` (and ``parentId``
        where Keycloak gives it): none for a login it doesn't have or doesn't let the client see."""
        if not isinstance(user, str) or not ID.fullmatch(user):
            return []
        try:
            found = self._pages(f"/users/{user}/groups", MAX_GROUPS, {"briefRepresentation": "true"}, missing="", forbidden="")
        except NotFound:
            return []
        return [{"id": g["id"], "path": g["path"], **({"parentId": g["parentId"]} if isinstance(g.get("parentId"), str) else {})}
                for g in found if isinstance(g, dict) and isinstance(g.get("id"), str) and isinstance(g.get("path"), str)]

    def _users_members(self) -> list[dict[str, Any]]:
        """The users group's members, as kept for LOGINS_FRESH seconds."""
        with self._guard:
            kept = self._logins
        if kept is not None and self._clock() - kept[0] < LOGINS_FRESH:
            return kept[1]
        users = self._id_of(self.settings.users_group)
        found = self._pages(f"/groups/{users}/members", MAX_MEMBERS, {"briefRepresentation": "true"}, missing="no users group")
        with self._guard:
            self._logins = (self._clock(), found)
        return found

    def _id_of(self, path: str) -> str:
        """The id of the group of a full path (the parent's, or the users group's), kept once found."""
        known = self._ids.get(path)
        if known is not None:
            return known
        where = "/".join(urllib.parse.quote(part, safe="") for part in path.strip("/").split("/"))
        try:
            group = self._kc("GET", f"/group-by-path/{where}", missing="", forbidden="")
        except NotFound:
            setting = ENV["parent"] if path == self.settings.parent else "AUDIOCOOL_OIDC_USERS_GROUP"
            raise Unavailable("teams aren't set up in Keycloak yet (an admin can see why in the server's log)",
                              f"Keycloak has no group {path} that the teams client can see: make it, or set {setting} "
                              "to the group meant") from None
        if not (isinstance(group, dict) and group.get("path") == path and isinstance(group.get("id"), str) and ID.fullmatch(group["id"])):
            raise Unavailable(UNAVAILABLE, f"Keycloak's answer for the group {path} isn't that group")
        self._ids[path] = group["id"]
        return group["id"]

    def _pages(self, path: str, most: int, query: Mapping[str, Any], **kc: Any) -> list[Any]:
        """A list the admin API gives a page at a time, up to ``most`` items."""
        out: list[Any] = []
        while len(out) < most:
            page = self._kc("GET", path, query={**query, "first": len(out), "max": PAGE}, **kc)
            if not isinstance(page, list):
                raise Unavailable(UNAVAILABLE, f"Keycloak's answer to GET {path} isn't a list")
            out += page
            if len(page) < PAGE:
                break
        else:
            log.warning("Teams: only the first %d of %s were read", most, path)
        return out[:most]

    def _kc(self, method: str, path: str, ok: tuple[int, ...] = (200,), query: Mapping[str, Any] | None = None,
            body: Any = None, missing: str | None = None, forbidden: str | None = None, clash: str | None = None) -> Any:
        """A call of the admin API that has to answer one of ``ok``. Otherwise: ``missing``, when
        given, is the 404's refusal, ``forbidden`` the 403's and ``clash`` the 409's. Any other
        answer is Keycloak's refusal (502) or failure (503), told to the log with what it said."""
        status, answer = self.keycloak.call(method, path, query, body)
        if status in ok:
            return answer
        said = _said(answer)
        detail = f"Keycloak answered {method} {path} with HTTP {status}{': ' + said if said else ''}"
        if status == 404 and missing is not None:
            raise NotFound(missing or "not found", detail)
        if status == 403 and forbidden is not None:
            raise NotFound(forbidden or "not found", detail)
        if status == 409 and clash is not None:
            raise Conflict(clash, detail)
        if status == 403:
            raise Refused(REFUSED, f"{detail}: the teams client's permissions at Keycloak don't allow it "
                                   """(docs/deploy/keycloak.md, "The teams client's permissions")""")
        if status == 401:
            raise Unavailable(UNAVAILABLE, f"{detail}: Keycloak takes the teams client's token, but not for its admin API "
                                           "(does the client have the kc-admin-api client scope?)")
        raise Refused(REFUSED, detail) if 400 <= status < 500 else Unavailable(UNAVAILABLE, detail)

    def _lock(self, key: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())

    # At start.

    def audit(self) -> list[str]:
        """The paths of the groups outside the parent that carry a role (the realm's, or a
        client's) and that the teams client may change or change the members of, each told to the
        log as a warning. With the client's secret, somebody could put the users group's people
        in such a group, and so give them its roles, or rename it or delete it:
        docs/deploy/keycloak.md ("The teams client's permissions") says to deny the client each one.
        Keycloak (26.8) shows the client the roles of a top-level group in its list of them, but
        those of a group under another only in its search of the groups by name (its list of a
        group's children has them empty), so each name under the top level that the client may
        change is searched for. Up to MAX_AUDITED groups are read."""
        risky: list[str] = []
        below: dict[str, set[str]] = {}  # a name under the top level: the paths of that name
        queue: list[str | None] = [None]  # None: the realm's top level
        read = 0
        while queue and read < MAX_AUDITED:
            gid = queue.pop(0)
            where = "/groups" if gid is None else f"/groups/{gid}/children"
            for group in self._pages(where, MAX_AUDITED - read, {"briefRepresentation": "false"}):
                read += 1
                if not (isinstance(group, dict) and isinstance(group.get("path"), str) and isinstance(group.get("id"), str)
                        and ID.fullmatch(group["id"]) and isinstance(group.get("name"), str)):
                    continue
                path = group["path"]
                if path == self.settings.parent or path.startswith(self.settings.parent + "/"):
                    continue  # the teams: what is under the parent is AudioCool's to change
                if gid is None:
                    self._risky(group, risky)
                elif self._changeable(group):
                    below.setdefault(group["name"], set()).add(path)
                if (group.get("subGroupCount") or 0) > 0 or group.get("subGroups"):
                    queue.append(group["id"])
        for name, paths in below.items():
            for group in self._found({"search": name, "exact": "true"}, lambda g, name=name: g.get("name") == name):
                if group.get("path") in paths:
                    paths.discard(group["path"])
                    self._risky(group, risky)
                    if not paths:
                        break
        if queue or read >= MAX_AUDITED:
            log.warning("Teams: only the first %d of the realm's groups were looked at for the roles they carry", read)
        return risky

    @staticmethod
    def _changeable(group: dict[str, Any]) -> bool:
        """Whether Keycloak lets the teams client change the group or who is in it, as the
        group's ``access`` says."""
        access = group.get("access") if isinstance(group.get("access"), dict) else {}
        return bool(access.get("manage") or access.get("manageMembership"))

    def _risky(self, group: dict[str, Any], risky: list[str]) -> None:
        """The group's path added to ``risky`` and told to the log, where it carries roles and the
        teams client may change it."""
        clients = group.get("clientRoles") if isinstance(group.get("clientRoles"), dict) else {}
        roles = [str(r) for r in group.get("realmRoles") or []] + \
                [f"{client}'s {r}" for client, named in clients.items() for r in (named or [])]
        if roles and self._changeable(group):
            risky.append(group["path"])
            log.warning("Teams: the group %s carries roles (%s), and Keycloak lets the teams client change it: with the "
                        "client's secret, somebody could give the users group's people those roles. Deny the client "
                        """that group (docs/deploy/keycloak.md, "The teams client's permissions").""", group["path"],
                        ", ".join(roles[:10]))

    def audit_soon(self, tries: int = 10, wait: float = 30.0) -> threading.Thread:
        """audit, in a thread of its own, at the server's start: again after ``wait`` seconds
        while Keycloak doesn't answer, ``tries`` times at most."""

        def run() -> None:
            for attempt in range(tries):
                try:
                    risky = self.audit()
                except TeamsError as e:
                    if attempt + 1 < tries:
                        time.sleep(wait)
                        continue
                    log.warning("Teams: the realm's groups couldn't be looked at for the roles they carry: %s", e)
                    return
                except Exception:  # noqa: BLE001 (a look that failed stops nothing)
                    log.exception("Teams: the realm's groups couldn't be looked at for the roles they carry")
                    return
                if not risky:
                    log.info("Teams: no group outside %s carries a role that the teams client could give anybody", self.settings.parent)
                return

        thread = threading.Thread(target=run, name="teams-audit", daemon=True)
        thread.start()
        return thread


def team_name(name: Any) -> str:
    """A team's name as asked for, its spaces run together and in Unicode's composed form (NFC):
    1 to MAX_NAME characters, with a letter or digit, and nothing a group's path would read
    otherwise (``/``, ``~``, ``\\``) or that doesn't print."""
    if not isinstance(name, str) or not name.split():
        raise BadRequest("a team needs a name")
    name = unicodedata.normalize("NFC", " ".join(name.split()))
    if len(name) > MAX_NAME:
        raise BadRequest(f"a team's name has at most {MAX_NAME} characters")
    if any(c in "/~\\" or unicodedata.category(c).startswith("C") for c in name):
        raise BadRequest("a team's name can't have /, ~, \\ or characters that don't print in it")
    if not any(c.isalnum() for c in name):
        raise BadRequest("a team's name needs a letter or a digit")
    return name


def folded(name: str) -> str:
    """A name under Unicode's compatibility form and folded for case (NFKC, casefold, NFKC
    again), its spaces run together: two names that fold alike are the same name, so
    "Research", "RESEARCH" and "ｒｅｓｅａｒｃｈ" are one."""
    return " ".join(unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", name).casefold()).split())


def name_key(name: str) -> str:
    """The key of a team's name (folded), as each team keeps it (NAME_KEY): a hex digest, which
    Keycloak's search of attributes takes as it is."""
    return hashlib.sha256(folded(name).encode("utf-8")).hexdigest()


# -- the routes -----------------------------------------------------------------------------------


def routes(api: Any, teams: Teams, spaces: Any = None) -> None:
    """The teams' routes, on the server people sign in to (server.signed_in_routes adds them
    ahead of the routes of each space). Behind its guard, so only people in the users or admins
    group get here, by their provider's token. ``spaces`` (the server's Spaces) drops what is
    shared with a team that goes, and before a team of that path is made (its
    drop_group_shares). Each route's work runs in WORKERS threads of its own at most, never in
    the server's, so a slow Keycloak keeps nobody else waiting. (FastAPI reads the routes'
    annotations by this module's names, so Request is imported at its top.)"""
    from .server import error, identity_of, read_json

    if isinstance(teams, Teams):  # (not a stand-in for them, as a test may give)
        teams.drop_shares = getattr(spaces, "drop_group_shares", None)
        teams.meetings_of = getattr(spaces, "team_meetings", None)
        teams.closing = getattr(spaces, "team_closing", None)
        teams.drop_library = getattr(spaces, "drop_team_library", None)
    limiter = anyio.CapacityLimiter(WORKERS)

    async def answer(request: Request, work: Callable[..., Any], *args: Any, status: int = 200) -> Response:
        who = identity_of(request)
        try:
            result = await anyio.to_thread.run_sync(partial(work, who, *args), limiter=limiter)
        except TeamsError as e:
            # (The route's name, not the path a request gave, which could hold anything.)
            (log.warning if e.status >= 500 else log.info)("Teams: %s refused for %s: %s", work.__name__, who.username, e)
            return error(e.status, e.public)
        return Response(status_code=204) if result is None else JSONResponse(result, status_code=status)

    async def body_of(request: Request) -> dict[str, Any]:
        body = await read_json(request, limit=BODY_LIMIT)
        return body if isinstance(body, dict) else {}

    @api.get("/ui/api/teams")
    async def teams_list(request: Request):
        return await answer(request, teams.list)

    @api.post("/ui/api/teams")
    async def teams_create(request: Request):
        return await answer(request, teams.create, (await body_of(request)).get("name"), status=201)

    @api.get("/ui/api/teams/{team}")
    async def teams_detail(team: str, request: Request):
        return await answer(request, teams.detail, team)

    @api.delete("/ui/api/teams/{team}")
    async def teams_delete(team: str, request: Request):
        return await answer(request, teams.delete, team)

    @api.post("/ui/api/teams/{team}/members")
    async def teams_put_member(team: str, request: Request):
        body = await body_of(request)
        return await answer(request, teams.put_member, team, body.get("user"), body.get("owner"))

    @api.delete("/ui/api/teams/{team}/members/{user}")
    async def teams_remove_member(team: str, user: str, request: Request):
        return await answer(request, teams.remove_member, team, user)

    @api.get("/ui/api/logins")
    async def teams_logins(request: Request, q: str = ""):
        return await answer(request, teams.logins, q)
