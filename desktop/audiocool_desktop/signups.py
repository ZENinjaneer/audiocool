"""Sign-up: people who sign up themselves at the provider, and wait until an admin of AudioCool
lets them in, on a server people sign in to (auth.py) whose provider is a Keycloak realm.

With sign-up on (``AUDIOCOOL_SIGNUP_GROUP``: the chart's ``signup.*``; docs/deploy/keycloak.md,
"Sign-up"), the realm takes sign-ups on its own sign-in page, from addresses at the deployment's
domains only, and puts every login made there in the waiting group that setting names
(``/audiocool-signups`` in the kind realm: the realm's default group). Keycloak sends no mail here,
so nothing proves that an address is the person's, and a sign-up is let in by an admin, never by its
address. Until then the person is in neither the users group nor the admins group, and the server
refuses them as it does anybody else in neither (auth.NotAllowed): no space is made for them, and
nothing of anybody's reaches them. What their browser is shown instead of the refusal is a page that
says they have signed up and wait for an admin, or that an admin has turned them away
(``Signups.standing``; server.waiting_page), with a way to check again (CHECK_AGAIN: a new sign-in
at the provider, which asks for no password while the provider's session lasts, and gives a token
that names their groups as they are then) and a way to sign out.

An admin sees who waits, and who was turned away, in Settings › People (``Signups.listing``: each
person's name, address and when they signed up), and how many wait beside the menu of their
account (``Signups.count``). **Let in** (``Signups.let_in``) puts the person in the users group
through the teams client (teams.py: its client at Keycloak, and its token), then takes them out of
the waiting group, which leaves the client no say over them that it hasn't over everybody in the
users group. **Turn away** (``Signups.turn_away``) changes nothing at Keycloak, where it would take
more than the client may do: the server writes it down (``<settings folder>/signups.json``, by the
login's id), the person stays in the waiting group and is told they were turned away, and an admin
can still let them in. A login deleted at Keycloak is forgotten here at the next listing.

Who is a sign-up. A person who has a space here that they signed in to was let in once and has left
the users group since (an admin took them out): they are refused as before (and their phone's code
and agents' token stop, spaces.py) whichever groups they are in, and aren't listed, since putting
them back is a choice for an admin at Keycloak and not a sign-up's. Only somebody whose token names
the waiting group and who has no such space is a sign-up. A login of the waiting group that is
switched off, a client's service account (SERVICE_ACCOUNT: the realm puts the service account of a
client made later in its default group too) and anybody in the users or the admins group are no
sign-up's either, and aren't listed or let in.

What the teams client may do at Keycloak bounds what the server can do: docs/deploy/keycloak.md
("Sign-up's permissions") gives it the membership of the users group and of the waiting group's
members, and no more. Every decision is taken from what Keycloak has at that moment: whether the
asker is an admin now (teams.Teams's caller, as for teams), and whether the person named is in the
waiting group and in neither of the others. The count is read from Keycloak at most every
COUNT_FRESH seconds, in a thread of its own, and is never waited on: the page asks for /ui/api/info
every few seconds.

A refusal or a failure is a teams.TeamsError: its ``public`` words to the person, ``str()`` to the
operator's log. Neither holds a token or the client's secret.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

import anyio
import anyio.to_thread
from fastapi import Request
from fastapi.responses import JSONResponse, Response

from .auth import SettingsError, in_group, normalize_group
from .config import atomic_write_text
from .sessionfmt import now_ms
from .teams import ID, MAX_MEMBERS, WORKERS, Forbidden, NotFound, Teams, TeamsError, Unavailable

log = logging.getLogger(__name__)

ENV = {"group": "AUDIOCOOL_SIGNUP_GROUP"}
PREFIX = "AUDIOCOOL_SIGNUP_"
#: What the server keeps of sign-ups in its settings folder: who was turned away, when, by whom.
RECORD = "signups.json"
#: The start of the username Keycloak gives a client's service account.
SERVICE_ACCOUNT = "service-account-"
#: Seconds the count of the people waiting is kept before it is read again.
COUNT_FRESH = 30.0
#: Where the waiting page's Check again goes: the proxy's (oauth2-proxy's) start of a sign-in at
#: the provider, and back to the page after it.
CHECK_AGAIN = "/oauth2/start?rd=%2F"
#: What a sign-up's browser and its requests are told, waiting and turned away (server.waiting_page).
WAITING = "you have signed up, and an admin of this AudioCool has still to let you in"
TURNED_AWAY = "an admin of this AudioCool has turned your sign-up away"
#: What an admin is told of an id that is nobody waiting (or turned away) now, and where Keycloak
#: has no waiting group that the teams client can see.
NOBODY = "nobody who signed up has that id, or they may use AudioCool already"
NOT_SET_UP = "sign-up isn't set up in Keycloak yet (an admin can see why in the server's log)"


# -- settings ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Settings:
    """Sign-up's one setting: the group the realm puts each sign-up in, as its full path."""

    group: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "group", normalize_group(self.group))

    def check(self, users_group: str, admins_group: str | None, parent: str | None) -> None:
        """Raises SettingsError where the waiting group is the users group, the admins group or the
        teams' parent, or above or under one of them: under the users group (by sign-in's rule, a
        subgroup counts as in its group) every sign-up would be let in at once, and under the
        parent the waiting group would be a team that people could be put on."""
        for name, other in (("users", users_group), ("admins", admins_group), ("teams' parent", parent)):
            if other is None:
                continue
            other = normalize_group(other)
            if self.group == other or self.group.startswith(other + "/") or other.startswith(self.group + "/"):
                raise SettingsError(f"{ENV['group']}: the waiting group {self.group} can't be the {name} group {other}, "
                                    "nor be above or under it")

    @classmethod
    def from_env(cls, env: Mapping[str, str], signin: Any, teams: Any) -> "Settings | None":
        """The settings in ``env`` (os.environ), for sign-in's settings ``signin`` (auth.Settings,
        or None when sign-in is off) and the teams' ``teams`` (teams.Settings, or None while teams
        are off). None when no ``AUDIOCOOL_SIGNUP_`` name is there; raises SettingsError when one
        is and sign-up can't be had: it needs sign-in, and the teams client, through which an
        admin's Let in puts people in the users group."""
        present = sorted(name for name in env if name.startswith(PREFIX))
        if not present:
            return None
        unknown = [name for name in present if name not in ENV.values()]
        if unknown:
            raise SettingsError(f"unknown setting{'s' if len(unknown) > 1 else ''} {', '.join(unknown)}: "
                                f"sign-up takes {', '.join(sorted(ENV.values()))}")
        if signin is None:
            raise SettingsError(f"sign-up ({ENV['group']}) needs sign-in through a provider (AUDIOCOOL_OIDC_*)")
        if teams is None:
            raise SettingsError(f"sign-up ({ENV['group']}) needs the teams client (AUDIOCOOL_TEAMS_*): "
                                "an admin's Let in puts people in the users group through it")
        group = (env.get(ENV["group"]) or "").strip()
        if not group:
            raise SettingsError(f"{ENV['group']} is empty: give the waiting group's full path (/audiocool-signups)")
        found = cls(group=group)
        found.check(signin.users_group, signin.admins_group, getattr(teams, "parent", None))
        return found


# -- who was turned away --------------------------------------------------------------------------


class Record:
    """Who an admin turned away: ``{"version": 1, "turnedAway": {id: {"at": ms, "by": username}}}``
    in ``path`` (the settings folder's RECORD), by the login's id at Keycloak. A file that can't
    be read is taken as nobody turned away, and written afresh at the next change."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._turned: dict[str, dict[str, Any]] = self._read()

    def _read(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, UnicodeDecodeError) as e:
            log.warning("Sign-up: %s can't be read (%s): nobody is taken as turned away", self.path, type(e).__name__)
            return {}
        found = data.get("turnedAway") if isinstance(data, dict) else None
        return {k: {"at": v["at"] if isinstance(v.get("at"), int) else None, "by": v["by"] if isinstance(v.get("by"), str) else None}
                for k, v in (found.items() if isinstance(found, dict) else ()) if isinstance(k, str) and ID.fullmatch(k) and isinstance(v, dict)}

    def _write(self) -> None:
        atomic_write_text(self.path, json.dumps({"version": 1, "turnedAway": self._turned}, indent=2, sort_keys=True) + "\n", mode=0o600)

    def turned_away(self, user: str) -> dict[str, Any] | None:
        with self._lock:
            found = self._turned.get(user)
            return dict(found) if found is not None else None

    def all(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return {k: dict(v) for k, v in self._turned.items()}

    def turn_away(self, user: str, by: str, at: int) -> None:
        with self._lock:
            self._turned[user] = {"at": at, "by": by}
            self._write()

    def forget(self, users: Iterable[str]) -> None:
        with self._lock:
            gone = [u for u in users if u in self._turned]
            for user in gone:
                del self._turned[user]
            if gone:
                self._write()


# -- the rules --------------------------------------------------------------------------------------


class Signups:
    """The sign-ups of one deployment: ``settings`` (Settings), the server's ``teams`` (teams.Teams,
    whose client and rules are used), its ``spaces`` (spaces.Spaces, for who has signed in here),
    and its settings folder ``home``, where the record of who was turned away is kept. Each public
    method that an admin calls takes their auth.Identity, asks Keycloak what it needs, decides,
    and changes what it may; each raises TeamsError to refuse."""

    def __init__(self, settings: Settings, teams: Teams, spaces: Any, home: Path, clock: Callable[[], float] = time.monotonic):
        self.settings = settings
        self.teams = teams
        self.spaces = spaces
        self.record = Record(Path(home) / RECORD)
        self._clock = clock
        self._guard = threading.Lock()
        self._changing = threading.Lock()  # one Let in or Turn away at a time
        self._count: tuple[float, int | None] | None = None  # (read when, how many wait), or None
        self._counting = False

    @property
    def group(self) -> str:
        return self.settings.group

    # What a refused person is shown: from their token and what is kept here, never asking Keycloak.

    def standing(self, identity: Any) -> str | None:
        """For somebody the server refuses (in neither group, by their token): "waiting" where they
        signed up and wait, "turned-away" where an admin turned them away, and None for anybody
        else, who is refused as before (the module's docstring, "Who is a sign-up")."""
        username = getattr(identity, "username", None) or ""
        if not in_group(getattr(identity, "groups", ()) or (), self.group) or username.startswith(SERVICE_ACCOUNT):
            return None
        if getattr(identity, "subject", None) in self._signed_in():
            return None
        return "turned-away" if self.record.turned_away(identity.subject) is not None else "waiting"

    def _signed_in(self) -> set[str]:
        """The subjects of everybody who has signed in to a space here (a space the copy-in tool
        made, that nobody has signed in to yet, is nobody's)."""
        if self.spaces is None:
            return set()
        return {s.profile.get("subject") for s in self.spaces.all() if s.profile.get("username")}

    # An admin's.

    def listing(self, identity: Any) -> dict[str, Any]:
        """For an admin: who waits, oldest sign-up first, and who was turned away, last turned away
        first: ``{"waiting": [{id, username, name, email, createdAt}], "turnedAway": [{..., at, by}]}``."""
        self._admin(identity)
        return self._listing()

    def let_in(self, identity: Any, user: Any) -> dict[str, Any]:
        """Lets a sign-up in (turned away or not): puts them in the users group, then takes them
        out of the waiting group; their next sign-in at the provider names the users group. The
        listing as it is then, and ``letIn``, who was let in."""
        caller = self._admin(identity)
        with self._changing:
            person, paths = self._signup(user, finishing=True)
            users = self.teams._id_of(self.teams.settings.users_group)
            if self.teams.settings.users_group not in paths:
                self.teams._kc("PUT", f"/users/{person['id']}/groups/{users}", ok=(204,), missing=NOBODY)
            try:
                self.teams._kc("DELETE", f"/users/{person['id']}/groups/{self._waiting_id()}", ok=(204,), missing="")
            except TeamsError as e:
                # They are let in: what is left is only that the waiting group still names them.
                log.warning("Sign-up: %s is let in, but is still in %s: %s", person["username"], self.group, e)
            self.record.forget([person["id"]])
            self.teams.forget_logins()
        log.info("Sign-up: %s let %s (%s) in", caller.username, person["username"], person["id"])
        return {**self._listing(), "letIn": person}

    def turn_away(self, identity: Any, user: Any) -> dict[str, Any]:
        """Turns a sign-up away: written down here, nothing changed at Keycloak (the module's
        docstring). The listing as it is then."""
        caller = self._admin(identity)
        with self._changing:
            person, paths = self._signup(user)
            self.record.turn_away(person["id"], by=caller.username, at=now_ms())
        log.info("Sign-up: %s turned %s (%s) away", caller.username, person["username"], person["id"])
        return self._listing()

    def count(self) -> int | None:
        """How many wait (not turned away), as last read: read again, in a thread of its own,
        once that is COUNT_FRESH seconds old; None until it has been read."""
        with self._guard:
            kept = self._count
            start = (kept is None or self._clock() - kept[0] >= COUNT_FRESH) and not self._counting
            if start:
                self._counting = True
        if start:
            threading.Thread(target=self._recount, name="audiocool-signups-count", daemon=True).start()
        return kept[1] if kept is not None else None

    def _recount(self) -> None:
        try:
            self._listing()
        except Exception as e:  # noqa: BLE001 (a count that can't be had stops nothing)
            (log.info if isinstance(e, TeamsError) else log.exception)("Sign-up: the people waiting couldn't be counted: %s", e)
            with self._guard:  # asked again only after COUNT_FRESH, as the last count still stands
                self._count = (self._clock(), self._count[1] if self._count is not None else None)
        finally:
            with self._guard:
                self._counting = False

    # The parts.

    def _admin(self, identity: Any):
        caller = self.teams._caller(identity)
        if not caller.admin:
            raise Forbidden("only an admin of this server can do that")
        return caller

    def _waiting_id(self) -> str:
        """The waiting group's id, kept once found (teams.Teams's)."""
        try:
            return self.teams._id_of(self.group)
        except Unavailable as e:
            raise Unavailable(NOT_SET_UP, f"Keycloak has no group {self.group} that the teams client can see: make it "
                                          f"(deploy/kind/login.sh signup), or set {ENV['group']} to the group meant ({e})") from None

    def _listing(self) -> dict[str, Any]:
        """Everybody who signed up and may not use AudioCool yet, as Keycloak has them now: the
        waiting group's members, but for those who aren't a sign-up (the module's docstring);
        the count is kept, and the record forgets anybody no longer in the waiting group."""
        try:
            members = self.teams._pages(f"/groups/{self._waiting_id()}/members", MAX_MEMBERS, {"briefRepresentation": "true"},
                                        missing=NOT_SET_UP)
        except NotFound:
            # The group was deleted (and maybe made again, with another id) since its id was kept:
            # looked up again next time.
            self.teams.forget_group(self.group)
            raise Unavailable(NOT_SET_UP, f"Keycloak has no group {self.group} by the id it had") from None
        allowed = {u.get("id") for u in self.teams._users_members() if isinstance(u, dict)}
        admins = self.teams.settings.admins_group
        if admins is not None:
            try:
                allowed |= {u.get("id") for u in self.teams._pages(f"/groups/{self.teams._id_of(admins)}/members", MAX_MEMBERS,
                                                                   {"briefRepresentation": "true"}, missing="") if isinstance(u, dict)}
            except (NotFound, Unavailable):
                pass  # (no admins group at Keycloak: nobody is in it)
        signed_in, turned = self._signed_in(), self.record.all()
        people = []
        for user in members:
            person = _person(user)
            if person is None or user.get("enabled") is not True or person["username"].startswith(SERVICE_ACCOUNT) \
                    or person["id"] in allowed or person["id"] in signed_in:
                continue
            people.append(person)
        if len(members) < MAX_MEMBERS:  # (all of them read: whoever isn't there has gone)
            there = {u.get("id") for u in members if isinstance(u, dict)}
            self.record.forget([u for u in turned if u not in there])
        waiting = sorted((p for p in people if p["id"] not in turned), key=lambda p: (p["createdAt"] or 0, p["username"]))
        away = sorted(({**p, **turned[p["id"]]} for p in people if p["id"] in turned), key=lambda p: (-(p["at"] or 0), p["username"]))
        with self._guard:
            self._count = (self._clock(), len(waiting))
        return {"waiting": waiting, "turnedAway": away}

    def _signup(self, user: Any, finishing: bool = False) -> tuple[dict[str, Any], set[str]]:
        """A sign-up by their login's id, as Keycloak has them now, and the paths of the groups it
        has them directly in: switched on, in the waiting group, in neither the users nor the
        admins group (``finishing``: the users group is let be, for a Let in that stopped half way),
        no service account, and nobody who has signed in here. Anybody else is NOBODY."""
        if not isinstance(user, str) or not ID.fullmatch(user):
            raise NotFound(NOBODY)
        found = self.teams._kc("GET", f"/users/{user}", missing=NOBODY, forbidden=NOBODY)
        person = _person(found)
        if person is None or person["id"] != user or found.get("enabled") is not True or person["username"].startswith(SERVICE_ACCOUNT):
            raise NotFound(NOBODY, f"the login {user} is no sign-up: switched off, or a service account")
        paths = {g["path"] for g in self.teams._groups_of(user)}
        settings = self.teams.settings
        if not in_group(paths, self.group):
            raise NotFound(NOBODY, f"the login {user} isn't in {self.group}")
        if (settings.admins_group is not None and in_group(paths, settings.admins_group)) \
                or (not finishing and in_group(paths, settings.users_group)):
            raise NotFound(NOBODY, f"the login {user} may use AudioCool already")
        if user in self._signed_in():
            raise NotFound(NOBODY, f"the login {user} has signed in here before: it has left the users group, and isn't a sign-up")
        return person, paths


def _person(user: Any) -> dict[str, Any] | None:
    """A sign-up as an admin is shown them: ``{id, username, name, email, createdAt}``. Their
    address is shown here (not in the teams' lists): it is what an admin goes by to let them in,
    though nothing has proved it theirs."""
    if not isinstance(user, dict) or not isinstance(user.get("id"), str) or not isinstance(user.get("username"), str):
        return None
    name = " ".join(str(user.get(k) or "").strip() for k in ("firstName", "lastName")).strip()
    made = user.get("createdTimestamp")
    return {"id": user["id"], "username": user["username"], "name": name or None,
            "email": user["email"] if isinstance(user.get("email"), str) and user["email"] else None,
            "createdAt": made if isinstance(made, int) and not isinstance(made, bool) else None}


# -- the routes ------------------------------------------------------------------------------------


def routes(api: Any, signups: Signups, refused: Callable[[Request], Response | None]) -> None:
    """The admins' routes of sign-up, on the server people sign in to (server.signed_in_routes adds
    them): ``refused`` turns away whoever isn't an admin by their token, and each route's work
    asks Keycloak whether they are one now. The work runs in WORKERS threads of its own at most,
    as the teams' does. (FastAPI reads the routes' annotations by this module's names, so Request
    is imported at its top.)"""
    from .server import error, identity_of

    limiter = anyio.CapacityLimiter(WORKERS)

    async def answer(request: Request, work: Callable[..., Any], *args: Any) -> Response:
        if (no := refused(request)) is not None:
            return no
        who = identity_of(request)
        try:
            result = await anyio.to_thread.run_sync(partial(work, who, *args), limiter=limiter)
        except TeamsError as e:
            (log.warning if e.status >= 500 else log.info)("Sign-up: %s refused for %s: %s", work.__name__, who.username, e)
            return error(e.status, e.public)
        return JSONResponse(result)

    @api.get("/ui/api/admin/signups")
    async def signups_list(request: Request):
        return await answer(request, signups.listing)

    @api.post("/ui/api/admin/signups/{user}/let-in")
    async def signups_let_in(user: str, request: Request):
        return await answer(request, signups.let_in, user)

    @api.post("/ui/api/admin/signups/{user}/turn-away")
    async def signups_turn_away(user: str, request: Request):
        return await answer(request, signups.turn_away, user)
