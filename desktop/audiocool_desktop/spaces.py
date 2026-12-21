"""People's own spaces, on a server that people sign in to (auth.py).

With sign-in on, everybody who signs in has a space of their own: their library of sessions,
their voice library (prints and pictures of people), their settings, their phone's pairing code
and their agent token. Nothing of one space is seen, heard, searched, changed or matched from
another: each space has an App of its own (App.for_person), whose library is the space's folder,
and the server gives each request the space of the person it is from and nothing else.

A space is known by its key, made from the provider's issuer and the person's subject (``sub``)
together, which the provider keeps for them whatever they are renamed to (OIDC Core 1.0,
section 5.7: those two together are what identifies a person). On disk:

    <settings folder>/spaces/<key>/space.json         who it is: issuer, subject, the name they
                                                      signed in with lately, when first and last seen
    <settings folder>/spaces/<key>/config.json        their settings, pairing code and agent token
                                                      (config.PersonConfig)
    <settings folder>/spaces/<key>/people.json        their voice library (people.py), and
    <settings folder>/spaces/<key>/people-pictures/   its pictures, and
    <settings folder>/spaces/<key>/people-clips/      the speech of its prints and samples
    <library folder>/spaces/<key>/                    their sessions, as a single-user library
                                                      holds them

So a person's things are folders that can be copied, and a single-user library and its voice
library can be moved in as somebody's (``copy_in``, and ``python -m audiocool_desktop.spaces``).
Each session's sidecar also records whose it is (Library's ``owner``), and so does each job of the
queue (jobs.py's ``owner``: the space's key). When the provider's issuer changes (a Keycloak
realm renamed keeps every person's subject, and gives them another issuer), every space of the
old issuer is moved to its key under the new one, with the server stopped (``reissue``).

A meeting can be shared with other people and groups (sharing.py): its sidecar says with whom.
``shares`` (a sharing.ShareIndex, filled as the spaces are opened and kept as their libraries
change) says where to look for what is shared with a person, and what they may do with a meeting
is worked out from its sidecar and their token at each request (``access_to``, ``shared_with``).

The phone and agents have no provider token of their own: a phone sends its owner's pairing code
on ``/api``, an agent its owner's agent token on ``/mcp``, and the server finds the space whose
code or token it is (``by_pairing_code``, ``by_agent_token``). The owner can change the code or
take the token back at any time, as on the single-user app, and so can an admin
(``reset_pairing``, ``drop_agent``), who sees whose space each is. An admin may open any
meeting, and each opening of one that isn't theirs or shared with them is written in its
sidecar for its owner to see (``admin_opened``).

A code and a token lapse (``Space.lapsed``): they stop working once their owner hasn't signed in
through the browser (the proxy's own client) for ``lapse_days`` ($AUDIOCOOL_TOKENS_LAPSE_DAYS,
30 unless set; 0 for never), and at once when a browser sign-in of theirs is refused because
they are no longer in the users group (``refused``). Their next browser sign-in lets them work
again, with a token the provider issued later than the one it refused: a token a browser of
theirs was given before they left still names the users group, and says nothing new (a token's
time of issue is in whole seconds, so one of the same second as the refused one could be either,
and doesn't count). So somebody who
has left keeps no way in through a phone or an agent: the provider says so at their next
sign-in, or the days run out. Only a browser sign-in counts: a script's token (another client
of the provider's) neither keeps the codes from lapsing nor stops them. The time of the last
browser sign-in is kept in ``space.json`` (``browserAt``), written down at most every
SEEN_EVERY_S, and at once where it makes a lapsed code work again; a refusal (``refusedAt``, and
``refusedIssued``, when the refused token was issued) is written down at once, and taken away
by the good sign-in that ends it, whatever the clock has done in between.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import logging
import re
import secrets
import shutil
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import sharing
from .config import PERSONAL, PersonConfig, atomic_write_text, normalize_token
from .sessionfmt import now_ms

log = logging.getLogger(__name__)

#: The folder of the spaces in the settings folder, and in the library folder.
SPACES = "spaces"
#: Who a space is, in its settings folder.
PROFILE = "space.json"
#: A space's key: "u" and 32 hex digits of a SHA-256 of the issuer and the subject.
KEY = re.compile(r"u[0-9a-f]{32}")
#: How seldom the time a person was last seen, and last signed in through the browser, is written
#: down (the first is for an admin's list, the second for when their codes lapse).
SEEN_EVERY_S = 600
#: How many days a person's pairing code and agent token work after their last sign-in through
#: the browser, unless $AUDIOCOOL_TOKENS_LAPSE_DAYS says otherwise (0: they don't lapse).
TOKENS_LAPSE_DAYS = 30
DAY_MS = 24 * 3600 * 1000
_MADE = threading.Lock()  # Spaces.of_app, one at a time


def canonical_issuer(issuer: str) -> str:
    """The provider's issuer as a space's key is made from: as written, without any trailing
    slash. Signing in (the tokens' ``iss``) and the copy-in tool (an issuer typed by hand, with
    a slash or without) come to the same space through this, and only this."""
    return issuer.strip().rstrip("/")


def space_key(issuer: str, subject: str) -> str:
    """The key of the space of the person ``subject`` of the provider ``issuer``."""
    issuer = canonical_issuer(issuer or "")
    if not issuer or not subject:
        raise ValueError("a space is a person's: it needs the issuer and the subject")
    return "u" + hashlib.sha256(f"{issuer}\n{subject}".encode()).hexdigest()[:32]


def lapse_days(text: str | None) -> float:
    """The days a code works after a browser sign-in ($AUDIOCOOL_TOKENS_LAPSE_DAYS): a number
    of 0 or more (0: no lapse); TOKENS_LAPSE_DAYS when unset or empty. ValueError otherwise."""
    if text is None or not text.strip():
        return float(TOKENS_LAPSE_DAYS)
    try:
        days = float(text.strip())
    except ValueError:
        days = -1.0
    if not (0 <= days < 100_000):
        raise ValueError(f"{text.strip()!r} isn't a number of days (0 or more; 0: codes don't lapse)")
    return days


def _day(ms: int | None) -> str:
    """A moment, for the log and the copy-in tool: its date and time, in UTC."""
    import datetime

    if not ms:
        return "never"
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


class NotTheirs(Exception):
    """A good sign-in to a space that the copy-in tool made for another username, which nobody
    has signed in to yet (Spaces.of): the person is kept out of it. ``public`` and ``status`` are
    what the request is answered with."""

    status = 403
    public = "your space here was set up for somebody else: ask an admin of this AudioCool to see to it"


@dataclass
class Space:
    """One person's space: its key, folders, settings and App (App.for_person)."""

    key: str
    home: Path
    library: Path
    config: PersonConfig
    app: Any
    profile: dict
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _written_at: int = field(default=0, repr=False)  # when the profile was last written down here

    @property
    def owner(self) -> dict:
        """Whose space it is, as the provider names them."""
        return {"issuer": self.profile["issuer"], "subject": self.profile["subject"]}

    @property
    def person(self) -> dict:
        """Whose space it is, as others are shown it: the username and name they signed in with lately."""
        return {"username": self.profile.get("username"), "name": self.profile.get("name")}

    def identity(self, client: str):
        """Who a request with this space's pairing code or agent token is from (``client``
        says which of them), as an auth.Identity: its owner, in no group and no admin (what an
        admin may do is done in the web UI, signed in, not with a code or a token)."""
        from .auth import Identity

        return Identity(subject=self.profile["subject"], username=self.profile.get("username") or self.profile["subject"],
                        name=self.profile.get("name"), email=None, groups=(), admin=False, client=client, expires=0.0,
                        issuer=self.profile["issuer"])

    def seen(self, identity: Any, browser: bool = False, days: float = TOKENS_LAPSE_DAYS) -> None:
        """Notes what the person is called now and when they were last here, and with
        ``browser`` (a sign-in through the proxy's own client) when they last signed in so: in
        memory each time, on disk now and then (SEEN_EVERY_S), and at once where it changes
        what is written or makes their lapsed codes work again (``days``: Spaces.lapse_days)."""
        name = getattr(identity, "name", None)
        username = getattr(identity, "username", None)
        with self._lock:
            now = now_ms()
            renamed = self.profile.get("username") != username or self.profile.get("name") != name
            again = browser and self.lapsed(now, days) is not None
            self.profile.update(username=username, name=name, seenAt=now)
            if browser and self._refused():
                # A token issued before the refused one doesn't end the refusal: it (another
                # browser's, a minute old) still names the group the person has left. The
                # provider's times are compared with each other, not with this clock, and are
                # in whole seconds: a token of the same second as the refused one may be the
                # older (the kind cluster run of stage1e had a browser's token from the second
                # before the person left end the refusal at once), so it doesn't end it either.
                before = self.profile.get("refusedIssued")
                if isinstance(before, (int, float)) and getattr(identity, "issued", 0.0) <= before:
                    browser = again = False
                else:
                    self.profile.pop("refusedAt", None)
                    self.profile.pop("refusedIssued", None)
            if browser:
                self.profile["browserAt"] = now
            if renamed or again or now - self._written_at >= SEEN_EVERY_S * 1000:
                _write_profile(self.home, self.profile)
                self._written_at = now

    def last_browser(self) -> int:
        """When the person last signed in through the browser (ms). A space nobody has signed
        in to through the browser yet (a script's token made it, or the copy-in tool) counts
        from when it was made: what a script does, which moves ``seenAt``, never counts."""
        for name in ("browserAt", "createdAt"):
            value = self.profile.get(name)
            if isinstance(value, int) and value > 0:
                return value
        return 0

    def _refused(self) -> bool:
        """Whether a refusal of a browser sign-in stands (no good one has ended it since)."""
        refused = self.profile.get("refusedAt")
        return isinstance(refused, int) and refused >= self.last_browser()

    def lapsed(self, now: int, days: float) -> str | None:
        """Why the space's pairing code and agent token no longer work, for the log; None while
        they do. They stop once a browser sign-in of the person's has been refused since their
        last good one (they have left the users group), and once ``days`` have gone by since
        that (0: never for that)."""
        last, refused = self.last_browser(), self.profile.get("refusedAt")
        if self._refused():
            return f"their browser sign-in was refused at {_day(refused)} (they are no longer in the users group)"
        if days > 0 and now - last > days * DAY_MS:
            return f"they haven't signed in through the browser for {days:g} days (last {_day(last)})"
        return None

    def lapses_at(self, days: float) -> int | None:
        """When the space's code and token will lapse unless the person signs in through the
        browser again (ms); None where they don't lapse by days."""
        return self.last_browser() + int(days * DAY_MS) if days > 0 else None

    def refuse(self, issued: float = 0.0) -> bool:
        """A browser sign-in of the person's has been refused, as they are no longer in the users
        group: their code and token stop now (``issued``: when the provider issued the token
        it refused, by its clock; 0 where that isn't known). Written down at once; True if it
        wasn't already."""
        with self._lock:
            if self._refused():
                return False
            now = now_ms()
            self.profile["refusedAt"] = max(now, self.last_browser())
            if issued > 0:
                self.profile["refusedIssued"] = issued
            else:
                self.profile.pop("refusedIssued", None)
            _write_profile(self.home, self.profile)
            self._written_at = now
            return True

    def account(self, days: float = TOKENS_LAPSE_DAYS) -> dict:
        """What an admin is shown of the space: whose it is, whether an agent may use it, and
        until when its pairing code and agent token work (``days``: Spaces.lapse_days): when
        its person last signed in through the browser (``browserAt``), when a browser sign-in
        of theirs was refused, which stopped them at once (``refusedAt``, while that stands),
        and when they lapse, or lapsed, unless the person signs in through the browser again
        (``lapsesAt``; None where they don't lapse by days), and whether they don't work now
        (``lapsed``: by the server's clock and rule, as the admin's browser's clock may be
        another)."""
        with self._lock:
            refused = self.profile.get("refusedAt") if self._refused() else None
            browser = self.profile.get("browserAt")
            return {"key": self.key, "username": self.profile.get("username"), "name": self.profile.get("name"),
                    "createdAt": self.profile.get("createdAt"), "seenAt": self.profile.get("seenAt"),
                    "agents": self.config.agent_token is not None,
                    "browserAt": browser if isinstance(browser, int) else None, "refusedAt": refused, "lapsesAt": self.lapses_at(days),
                    "lapsed": self.lapsed(now_ms(), days) is not None}


def _write_profile(home: Path, profile: dict) -> None:
    atomic_write_text(home / PROFILE, json.dumps(profile, indent=2, ensure_ascii=False) + "\n", mode=0o600)


def _read_profile(home: Path) -> dict | None:
    try:
        profile = json.loads((home / PROFILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not (isinstance(profile, dict) and isinstance(profile.get("issuer"), str) and isinstance(profile.get("subject"), str)):
        return None
    return profile


class Spaces:
    """Everybody's spaces on this server: opened when the server starts (so that their jobs
    and unfinished streams go on), and made when somebody signs in for the first time."""

    def __init__(self, app: Any, home: Path | None = None, library: Path | None = None, lapse_days: float = TOKENS_LAPSE_DAYS):
        self.app = app
        app.signed_in = True
        # One person's prompts to the summary model leave nothing that speeds up another's.
        app.summaries.keep_prompts = False
        #: How many days a code and a token work after a browser sign-in (0: no lapse by days).
        self.lapse_days = lapse_days
        self.home = Path(home or app.config.home) / SPACES
        self.library = Path(library or app.config.library) / SPACES
        self._lock = threading.RLock()
        self._spaces: dict[str, Space] = {}
        #: Which meetings are shared with whom, across the spaces (sharing.py).
        self.shares = sharing.ShareIndex()
        #: The clock an admin's openings are written down by (seconds since 1970), and when each
        #: admin's last opening of each meeting was written down: (space, session, subject) -> then.
        self.clock = time.time
        self._opened: dict[tuple[str, str, str], float] = {}
        self._opened_lock = threading.Lock()
        self.home.mkdir(parents=True, exist_ok=True)
        self.library.mkdir(parents=True, exist_ok=True)
        unfinished = _read_journal(self.home / JOURNAL)
        if unfinished is not None:
            # A move of every space from one issuer to another (``reissue``) was stopped halfway:
            # some spaces are under the new key, some under the old. Opened now, a person of one
            # not moved yet would be given a new, empty space at the key the move is to put
            # theirs at, and the move could then finish for nobody.
            raise RuntimeError(f"{self.home / JOURNAL}: a move of every space from {unfinished['from']} to {unfinished['to']} "
                               "(python -m audiocool_desktop.spaces reissue) was begun and hasn't ended: run it again with the "
                               "same --from and --to to finish it, then start the server")
        for folder in sorted(self.home.iterdir()):
            if not (folder.is_dir() and KEY.fullmatch(folder.name)):
                continue
            profile = _read_profile(folder)
            if profile is None or space_key(profile["issuer"], profile["subject"]) != folder.name:
                log.warning("Skipping the space %s: its %s is missing or isn't its own", folder.name, PROFILE)
                continue
            try:
                self._open(folder.name, profile)
            except Exception:  # noqa: BLE001 - one damaged space mustn't keep the others shut
                log.exception("Couldn't open the space %s", folder.name)

    @classmethod
    def of_app(cls, app: Any) -> Spaces:
        """The spaces of an App: made the first time they are asked for, then the same ones, as
        each space has one App of its own (App.for_person)."""
        with _MADE:
            found = app.__dict__.get("_signed_in_spaces")
            if found is None:
                found = app.__dict__["_signed_in_spaces"] = cls(app)
            return found

    def _open(self, key: str, profile: dict) -> Space:
        home, library = self.home / key, self.library / key
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        library.mkdir(parents=True, exist_ok=True)
        config = PersonConfig(home, library, system=self.app.config)
        space = Space(key, home, library, config, None, profile)
        space.app = self.app.for_person(key, config, who=space.owner, watch=functools.partial(self.shares.update, key))
        self._spaces[key] = space
        return space

    def of(self, identity: Any, browser: bool = False) -> Space:
        """The space of the person a provider's token names (``identity.key``: the issuer and
        the subject), made the first time they come. ``browser``: they came through the browser
        (the proxy's own client), which keeps their codes from lapsing (``Space.seen``)."""
        issuer, subject = identity.key
        key = space_key(issuer, subject)
        with self._lock:
            space = self._spaces.get(key)
            if space is None:
                # Made since the server started (the copy-in tool, run while it ran): opened as
                # at the start, not made again over what is there.
                found = _read_profile(self.home / key)
                if found is not None and space_key(found["issuer"], found["subject"]) == key:
                    space = self._open(key, found)
            meant = space.profile.get("copiedFor") if space is not None and not space.profile.get("username") else None
            if meant and meant != identity.username:
                # The copy-in tool made this space for the username it was given, and nobody has
                # signed in to it yet: the subject it was given was somebody else's by mistake,
                # and what it copied isn't theirs to see. It stays as it is until an operator
                # sees to it (deletes the space's folders, and copies in again).
                log.warning("Refused %s (%s): the space of that subject was made by the copy-in tool for another username",
                            identity.username, key)
                raise NotTheirs(f"the space {key} was copied in for another username")
            if space is None:
                now = now_ms()
                profile = {"version": 1, "issuer": issuer, "subject": subject, "username": identity.username,
                           "name": identity.name, "createdAt": now, "seenAt": now, **({"browserAt": now} if browser else {})}
                (self.home / key).mkdir(mode=0o700, parents=True, exist_ok=True)
                _write_profile(self.home / key, profile)
                space = self._open(key, profile)
                space._written_at = now
                log.info("Made a space for %s (%s)", identity.username, key)
                return space
        space.seen(identity, browser, self.lapse_days)
        return space

    def refused(self, identity: Any) -> None:
        """A browser sign-in has been refused because the person is in neither group now: the
        pairing code and agent token of their space, if they have one, stop at once. No space
        is made for them."""
        issuer, subject = identity.key
        space = self.get(space_key(issuer, subject))
        if space is not None and space.refuse(getattr(identity, "issued", 0.0)):
            log.info("The pairing code and agent token of %s (%s) stop now: their browser sign-in was refused",
                     getattr(identity, "username", None), space.key)

    def lapsed(self, space: Space) -> str | None:
        """Why a space's code and token don't work now (Space.lapsed); None while they do."""
        return space.lapsed(now_ms(), self.lapse_days)

    def lapses_at(self, space: Space) -> int | None:
        """When a space's code and token lapse unless its owner signs in through the browser."""
        return space.lapses_at(self.lapse_days)

    def get(self, key: str) -> Space | None:
        with self._lock:
            return self._spaces.get(key)

    def all(self) -> list[Space]:
        with self._lock:
            return list(self._spaces.values())

    def by_pairing_code(self, code: str) -> Space | None:
        """The space whose pairing code this is, if any. Every space's is compared, in time
        that doesn't depend on which, or whether one, matches."""
        presented = normalize_token(code)
        if not presented:
            return None
        found = None
        for space in self.all():
            if secrets.compare_digest(presented.encode(), normalize_token(space.config.token).encode()):
                found = space
        return found

    def by_agent_token(self, token: str) -> Space | None:
        """The space whose agent token this is, if any (as ``by_pairing_code``)."""
        found = None
        for space in self.all():
            if space.config.check_agent_token(token):
                found = space
        return found

    def accounts(self) -> list[dict]:
        """For an admin: everybody's space, who it is, whether agents may use it, and until when
        its code and token work (Space.account)."""
        return sorted((s.account(self.lapse_days) for s in self.all()), key=lambda a: ((a["username"] or "").casefold(), a["key"]))

    def reset_pairing(self, key: str) -> bool:
        """An admin's: gives a space a new pairing code, so that the phone paired with the old
        one is let in no more (its owner pairs it again). The code isn't shown to the admin."""
        space = self.get(key)
        if space is None:
            return False
        space.config.reset_token()
        return True

    def drop_agent(self, key: str) -> bool:
        """An admin's: takes a space's agent token back, so that no agent is let into it."""
        space = self.get(key)
        if space is None:
            return False
        space.config.drop_agent_token()
        return True

    # -- meetings shared between people (sharing.py) -------------------------------------------

    def access_to(self, identity: Any, own: str | None, key: str, session_id: str) -> tuple[Space, Any, sharing.Access] | None:
        """The space ``key``, its session ``session_id`` (a library Entry) and what the person
        ``identity`` names, whose own space is ``own``, may do with it (sharing.access). None
        where there is no such space or session, and where the session is neither theirs nor
        shared with them and they are no admin: alike, as they aren't to learn which it is."""
        space = self.get(key) if isinstance(key, str) and KEY.fullmatch(key) else None
        entry = space.app.library.get(session_id) if space is not None else None
        if entry is None:
            return None
        found = sharing.access(identity, own, key, space.person, entry.sidecar)
        return None if found is None else (space, entry, found)

    def shared_with(self, identity: Any, own: str | None) -> list[tuple[Space, Any, sharing.Access]]:
        """Every meeting of somebody else's that is shared with the person ``identity`` names
        (whose own space is ``own``), with the groups their token names now, newest first: its
        space, its session and what they may do with it. What an admin may open for being one
        isn't shared with them."""
        found = []
        for key, session_id in self.shares.candidates(identity.subject, identity.groups):
            if key == own:
                continue
            got = self.access_to(identity, own, key, session_id)
            if got is not None and got[2].role in sharing.ROLES:
                found.append(got)
        found.sort(key=lambda f: (-(f[1].session.get("createdAt") or 0), f[0].key, f[1].id))
        return found

    def known(self, issuer: str, subject: str) -> dict | None:
        """The username and name of the person ``subject`` of ``issuer`` as their space here has
        them (Space.person); None where they have no space here yet, or it doesn't say."""
        try:
            space = self.get(space_key(issuer, subject))
        except ValueError:
            return None
        return space.person if space is not None and space.profile.get("username") else None

    def admin_opened(self, space: Space, session_id: str, identity: Any) -> None:
        """Writes down an admin's opening of a meeting that is neither theirs nor shared with
        them, in its sidecar for its owner to see (Library.note_admin_open): once a visit. Each of
        their requests about it (its page asks for it every few seconds, a recording played, its
        pictures) is kept here, when, and one that comes sharing.VISIT_GAP_S or more after the
        one before begins a new visit, which is written down; a restart begins one too. Where it
        can't be written down, it raises (NotFound where the meeting has gone) and the visit
        hasn't begun: the admin isn't let in to a meeting whose owner wouldn't be shown that
        they were."""
        now = self.clock()
        mark = (space.key, session_id, identity.subject)
        with self._opened_lock:
            last = self._opened.get(mark)
            if last is not None and 0 <= now - last < sharing.VISIT_GAP_S:
                self._opened[mark] = now  # the same visit, going on
                return
        try:
            written = space.app.library.note_admin_open(session_id, identity, now)
        except Exception:
            log.exception("Couldn't write down %s's opening of %s/%s", getattr(identity, "username", None), space.key, session_id)
            raise
        if written == now:
            log.info("Admin %s opened %s/%s, which isn't theirs", getattr(identity, "username", None), space.key, session_id)
        with self._opened_lock:
            if len(self._opened) > 10_000:
                self._opened = {m: t for m, t in self._opened.items() if 0 <= now - t < sharing.VISIT_GAP_S}
            self._opened[mark] = now

    def drop_group_shares(self, path: str) -> int:
        """Takes away every share with the group ``path``, or with a group under it, from every
        meeting of every space (a team that has been deleted, and before one is made under the
        name of one that is gone: so that a team made again under a name gets nothing of what
        the one before had). The index says where they are, and each meeting's sidecar is written
        without them. Returns how many shares went; raises, once it has seen to all the others,
        where one couldn't be written (so that a team isn't made again over shares left of it)."""
        path = path.rstrip("/")
        if not path.startswith("/"):
            return 0
        count, failed = 0, []
        for key, session_id in sorted(self.shares.shared_with_groups_under(path)):
            space = self.get(key)
            if space is None:
                continue
            try:
                count += space.app.library.drop_group_shares(session_id, path)
            except Exception:  # noqa: BLE001 - the others go all the same; this one is told of below
                log.exception("Couldn't take the shares with %s away from %s/%s", path, key, session_id)
                failed.append(f"{key}/{session_id}")
        if count:
            log.info("Took %d share(s) with %s and the groups under it away", count, path)
        if failed:
            raise RuntimeError(f"the shares with {path} couldn't be taken away from {len(failed)} meeting(s)")
        return count


# -- moving a single-user library in -------------------------------------------------------------


#: What the space's profile says of whose it is, as the copy-in tool shows it.
SHOWN = ("username", "name", "createdAt", "seenAt", "browserAt", "refusedAt")
#: A session folder that a copy-in had begun to copy when it was stopped (``copy_in``).
PART = re.compile(r"\..+\.[0-9a-f]{8}\.part")


def whose(issuer: str, subject: str, home: Path) -> dict | None:
    """What the space of the person ``subject`` of ``issuer`` says of whose it is (SHOWN), on a
    server whose settings folder is ``home``; None where there is no such space yet. Changes
    nothing: the copy-in Job shows it before anything is copied, for the operator to check that
    the subject they gave is the person's they meant."""
    issuer = canonical_issuer(issuer or "")
    profile = _read_profile(Path(home).expanduser() / SPACES / space_key(issuer, subject))
    if profile is None:
        return None
    if (canonical_issuer(profile["issuer"]), profile["subject"]) != (issuer, subject):
        raise ValueError("that space's space.json is somebody else's")
    # (and, for a space the copy-in tool made that nobody has signed in to yet, whose it was made for)
    return {**{k: profile.get(k) for k in SHOWN}, **({"copiedFor": profile["copiedFor"]} if profile.get("copiedFor") else {})}


def described(found: dict | None) -> str:
    """``whose``, said in a line."""
    if found is None:
        return "there is no space for that subject yet: one will be made, and is the person's when they sign in"
    nobody = f"nobody known yet (nobody has signed in to it; copied in for {found['copiedFor']})" if found.get("copiedFor") \
        else "nobody known yet (nobody has signed in to it)"
    return (f"the space is {found.get('username') or nobody}'s"
            f"{' (' + found['name'] + ')' if found.get('name') else ''}: made {_day(found.get('createdAt'))}, "
            f"last signed in through the browser {_day(found.get('browserAt'))}"
            + (f"; a browser sign-in was refused {_day(found['refusedAt'])} (no longer in the users group)"
               if isinstance(found.get("refusedAt"), int) and found["refusedAt"] >= (found.get("browserAt") or 0) else ""))


def copy_in(issuer: str, subject: str, from_home: Path, from_library: Path, home: Path, library: Path,
            username: str | None = None) -> dict:
    """Copies a single-user app's library of sessions (``from_library``) and voice library and
    settings (from its settings folder, ``from_home``) into the space of the person ``subject``
    of the provider ``issuer``, on a server whose settings folder is ``home`` and library
    folder ``library``. Run it with that server stopped. What is copied:

    - each session folder, unless the space has a session of that id or a folder of that name
      already (it is then left out, and said so);
    - ``people.json``, ``people-pictures/`` and ``people-clips/``, unless the space has a voice
      library with somebody in it already;
    - the settings that are a person's (config.PERSONAL), the glossary among them, that the
      space hasn't got: what the person has set in their space since is theirs and stays; not
      the pairing code or the agent token (the phone is paired again, and a new token made),
      nor the server's settings.

    ``username``, where given, is whose the space is to be: a space that exists and was signed
    in to as somebody else (or copied in for somebody else) is refused, with nothing copied (a
    subject given by mistake would otherwise put the library in a colleague's space). A space it
    makes keeps that username (``copiedFor``), and until somebody has signed in to it, a
    sign-in as anybody else is refused (Spaces.of, NotTheirs). A copy that was stopped half-way (the
    pod killed) leaves a hidden folder, which the next run deletes and copies again.

    Nothing is changed where it is copied from. The sessions' sidecars say whose they are as
    soon as the space's library is read. It needs nothing but the folders: no provider, no
    models, no network, and it writes nowhere else, so that it can be run in a pod that has
    the server's two volumes and the single-user folders. Returns what was done; ``existed``
    says whether the space was there already (somebody signed in, or an earlier copy-in), and
    ``profile`` what its space.json says of it then."""
    from_home, from_library = Path(from_home).expanduser(), Path(from_library).expanduser()
    issuer = canonical_issuer(issuer or "")
    key = space_key(issuer, subject)
    target_home, target_library = Path(home).expanduser() / SPACES / key, Path(library).expanduser() / SPACES / key
    if not from_library.is_dir():
        raise ValueError(f"{from_library} is not a folder")
    if not (from_home / "config.json").is_file():
        raise ValueError(f"{from_home} has no config.json: is it the single-user app's settings folder?")
    profile = _read_profile(target_home)
    if profile is not None and (canonical_issuer(profile["issuer"]), profile["subject"]) != (issuer, subject):
        raise ValueError(f"{target_home} is somebody else's space")
    whose = profile and (profile.get("username") or profile.get("copiedFor"))
    if username and whose and whose != username:
        raise ValueError(f"the space of that subject is {whose}'s, not {username}'s: check the subject")
    target_home.mkdir(mode=0o700, parents=True, exist_ok=True)
    target_library.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"key": key, "home": str(target_home), "library": str(target_library), "existed": profile is not None,
                              "profile": {k: profile.get(k) for k in SHOWN} if profile is not None else None,
                              "sessions": 0, "skipped": [], "people": False, "settings": [], "kept": []}
    if profile is None:
        now = now_ms()
        # Whose it is to be, where that was given: the first to sign in to it must be them
        # (Spaces.of), so that a subject given by mistake doesn't hand the library to a colleague
        # who hasn't signed in yet.
        _write_profile(target_home, {"version": 1, "issuer": issuer, "subject": subject, "username": None, "name": None,
                                     "createdAt": now, "seenAt": None, **({"copiedFor": username} if username else {})})

    # What a run that was stopped had begun to copy is no session of the space's (the library
    # doesn't read hidden folders): it goes, and is copied again below.
    for folder in list(target_library.iterdir()):
        if folder.is_dir() and PART.fullmatch(folder.name):
            shutil.rmtree(folder)
    have_ids, have_names = set(), set()
    for folder in target_library.iterdir():
        if folder.name.startswith("."):
            continue
        have_names.add(folder.name)
        sid = _session_id(folder)
        if sid:
            have_ids.add(sid)
    for folder in sorted(p for p in from_library.iterdir() if p.is_dir() and not p.name.startswith(".")):
        sid = _session_id(folder)
        if sid is None:
            continue
        if sid in have_ids or folder.name in have_names:
            report["skipped"].append(folder.name)
            continue
        tmp = target_library / f".{folder.name}.{secrets.token_hex(4)}.part"
        shutil.copytree(folder, tmp)
        _without_sharing(tmp)
        tmp.rename(target_library / folder.name)
        have_ids.add(sid)
        report["sessions"] += 1

    from . import people

    theirs = _people_in(target_home / people.FILE)
    if theirs:
        report["people"] = False
        report["skipped"].append(f"{people.FILE}: the space has a voice library already")
    elif (from_home / people.FILE).is_file():
        shutil.copy2(from_home / people.FILE, target_home / people.FILE)
        (target_home / people.FILE).chmod(0o600)
        for folder in (people.PICTURES, people.CLIPS):  # its pictures, and the speech of its prints
            if (from_home / folder).is_dir():
                shutil.rmtree(target_home / folder, ignore_errors=True)
                shutil.copytree(from_home / folder, target_home / folder)
        report["people"] = True

    source = json.loads((from_home / "config.json").read_text(encoding="utf-8"))
    try:
        settings = json.loads((target_home / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    for name in PERSONAL:
        if name not in source:
            continue
        if name in settings:
            report["kept"].append(name)
        else:
            settings[name] = source[name]
            report["settings"].append(name)
    atomic_write_text(target_home / "config.json", json.dumps(settings, indent=2) + "\n", mode=0o600)
    return report


def _without_sharing(folder: Path) -> None:
    """A copied session's sidecar without whom it was shared with or which admins opened it
    (sharing.without): those are the space's own to say, as for an import (library.py)."""
    from .library import SIDECAR

    path = folder / SIDECAR
    try:
        sidecar = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return  # none, or one the library won't read either
    if isinstance(sidecar, dict) and (sharing.SHARING in sidecar or sharing.ADMIN_OPENS in sidecar):
        atomic_write_text(path, json.dumps(sharing.without(sidecar), indent=2, ensure_ascii=False) + "\n")


def _session_id(folder: Path) -> str | None:
    try:
        sid = json.loads((folder / "session.json").read_text(encoding="utf-8")).get("id")
    except (OSError, ValueError, AttributeError):
        return None
    return sid if isinstance(sid, str) and sid else None


def _people_in(path: Path) -> int:
    try:
        found = json.loads(path.read_text(encoding="utf-8")).get("people")
    except (OSError, ValueError, AttributeError):
        return 0
    return len(found) if isinstance(found, list) else 0


# -- moving every space of one issuer to another --------------------------------------------------


#: The record of a move from one issuer to another that has begun and not ended (``reissue``), in
#: the spaces' folder of the settings folder: the issuers, and each space's key before and after
#: with what it held then (``tally``). While it is there, no server opens the spaces (Spaces).
JOURNAL = ".reissue.json"
#: The job queue's database, in the settings folder: each job says whose it is by its space's key.
JOBS_DB = "jobs.db"
#: The files SQLite keeps beside a database in WAL mode while it is open (jobs.py has the queue's
#: so), and deletes as the last connection closes it.
OPEN_DB = ("-wal", "-shm")
#: What ``tally`` counts of a space.
TALLIED = ("sessions", "files", "people", "pictures", "clips", "shares", "jobs")


class Refused(ValueError):
    """A move ``reissue`` won't make, with nothing changed: what is wrong, said to the operator."""


class Stuck(RuntimeError):
    """A move that ``reissue`` began and can't go on with as things are: what it found, said to
    the operator. What it had done stays, and its record (JOURNAL) with it, so that nothing opens
    the spaces before somebody has looked."""


def _read_journal(path: Path) -> dict | None:
    """The record of a move that hasn't ended (JOURNAL), or None where there is none. One that is
    there but can't be read raises Stuck: half the spaces may be moved."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as e:
        raise Stuck(f"{path} can't be read ({e.strerror}): a move from one issuer to another may be half done") from None
    try:
        journal = json.loads(text)
        if not (isinstance(journal, dict) and isinstance(journal.get("from"), str) and isinstance(journal.get("to"), str)
                and isinstance(journal.get("spaces"), list)
                and all(isinstance(s, dict) and KEY.fullmatch(str(s.get("from"))) and KEY.fullmatch(str(s.get("to")))
                        for s in journal["spaces"])):
            raise ValueError("not a move's record")
    except ValueError:
        raise Stuck(f"{path} isn't the record of a move this version can read: a move from one issuer to another may be "
                    "half done") from None
    return journal


#: A file that config.atomic_write_text was writing when it was stopped (killed, say), which
#: takes the place of nothing: not counted (``tally``), so that a move stopped while it wrote a
#: sidecar counts the same files when it is finished.
_WRITING = re.compile(r"\..+\.[0-9a-f]{8}\.tmp")


def _files_in(folder: Path) -> int:
    """How many files are in a folder and every folder in it (0 where it isn't there), but for
    any that a write was stopped in the middle of (_WRITING)."""
    if not folder.is_dir():
        return 0
    return sum(1 for p in folder.rglob("*") if p.is_file() and not p.is_symlink() and not _WRITING.fullmatch(p.name))


def _job_counts(db: Path) -> dict[str, int]:
    """How many jobs the queue's database has of each owner (a space's key), changing nothing.
    (Opened as the server opens it, as SQLite keeps a database in WAL mode only that way; closed
    again, by the last connection to it, SQLite takes the two files it keeps beside it away.)"""
    if not db.is_file():
        return {}
    import sqlite3

    con = sqlite3.connect(str(db), timeout=30)
    try:
        if "owner" not in {row[1] for row in con.execute("PRAGMA table_info(jobs)")}:
            return {}  # a queue from before there were owners: the single-user app's jobs
        return {owner: n for owner, n in con.execute("SELECT owner, COUNT(*) FROM jobs GROUP BY owner") if owner}
    finally:
        con.close()


def tally(home: Path, library: Path, key: str, jobs: dict[str, int] | None = None) -> dict:
    """What the space ``key`` holds, in counts only (TALLIED), on a server whose settings folder
    is ``home`` and library folder ``library``: its sessions (folders the library reads), the files
    of its two folders together, the people of its voice library, their pictures and the speech
    of their prints and samples (clips), whom its sessions are shared with (shares, each person
    or group once a session), and its jobs (``jobs``: the queue's counts by owner, _job_counts).
    Nothing that names anybody or anything."""
    from . import people
    from .library import SIDECAR

    settings, sessions = Path(home) / SPACES / key, Path(library) / SPACES / key
    found = {name: 0 for name in TALLIED}
    if sessions.is_dir():
        for folder in sessions.iterdir():
            if not folder.is_dir() or folder.name.startswith(".") or _session_id(folder) is None:
                continue
            found["sessions"] += 1
            try:
                sidecar = json.loads((folder / SIDECAR).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            found["shares"] += len(sharing.shares_of(sidecar))
    found["files"] = _files_in(settings) + _files_in(sessions)
    found["people"] = _people_in(settings / people.FILE)
    found["pictures"] = _files_in(settings / people.PICTURES)
    found["clips"] = _files_in(settings / people.CLIPS)
    found["jobs"] = (jobs or {}).get(key, 0)
    return found


def _spaces_of(home: Path, issuer: str) -> tuple[list[tuple[str, dict]], int]:
    """The spaces of the settings folder ``home`` that are the issuer's (``issuer``, in
    canonical_issuer's form), each in its own folder (key, space.json), by key; and how many other
    spaces there are (another issuer's, or a folder whose space.json is missing or isn't its own,
    which the server skips too)."""
    root = Path(home) / SPACES
    theirs, others = [], 0
    for folder in sorted(root.iterdir()) if root.is_dir() else ():
        if not (folder.is_dir() and KEY.fullmatch(folder.name)):
            continue
        profile = _read_profile(folder)
        if profile is not None and canonical_issuer(profile["issuer"]) == issuer and space_key(issuer, profile["subject"]) == folder.name:
            theirs.append((folder.name, profile))
        else:
            others += 1
    return theirs, others


def server_left_open(home: Path) -> str | None:
    """Why the settings folder ``home`` looks as if a server had it open, where it does; None
    where it doesn't. SQLite keeps two files beside the queue's database while it is open in WAL
    mode (OPEN_DB), and the last connection to close it takes them away: asked once the database
    has been opened and closed here (_job_counts), they are there only while another connection
    has it open, a server's (one that was killed rather than stopped leaves them, and the close
    here takes them away)."""
    there = [JOBS_DB + end for end in OPEN_DB if (Path(home) / (JOBS_DB + end)).exists()]
    if not there:
        return None
    return f"{' and '.join(there)} {'are' if len(there) > 1 else 'is'} in {home}: a server seems to have its job queue open"


def _reown(folder: Path, old: str, new: str, subject: str) -> bool:
    """A session's sidecar made to say that it is the person ``subject``'s of the issuer ``new``,
    where it says they are of ``old`` (Library's ``owner``); whether it was written. A session
    without a sidecar, or with one the library won't read either, is left as it is: the library
    writes its owner as it reads it."""
    from .library import OWNER, SIDECAR

    path = folder / SIDECAR
    try:
        sidecar = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    owner = sidecar.get(OWNER) if isinstance(sidecar, dict) else None
    if not (isinstance(owner, dict) and isinstance(owner.get("issuer"), str) and canonical_issuer(owner["issuer"]) == old
            and owner.get("subject") == subject):
        return False
    sidecar[OWNER] = {"issuer": new, "subject": subject}
    # (As the library writes it: Library._write_sidecar.)
    atomic_write_text(path, json.dumps(sidecar, indent=2, ensure_ascii=False) + "\n")
    return True


def _move_space(home: Path, library: Path, old: str, new: str, move: dict) -> None:
    """Moves one space from its key under the issuer ``old`` to its key under ``new`` (``move``:
    the keys, ``from`` and ``to``), each step of it done only where it isn't done already, so that
    a move stopped at any point is finished by doing it again: its library folder is renamed,
    then each of its sessions' sidecars says whose it is under ``new``, then its settings folder is
    renamed, and last its space.json says the issuer ``new``. Until then the space's space.json
    names the old issuer, and the server, which keys a space by its space.json, wouldn't take the
    folder for the new key's (the journal keeps it from opening any, all the same). Nothing is
    deleted: a folder is renamed, a file written in place of itself. Stuck where both keys have a
    folder, or neither has a settings folder with the person's space.json."""
    a, b = move["from"], move["to"]
    homes, libraries = Path(home) / SPACES, Path(library) / SPACES
    profile = _read_profile(homes / a) or _read_profile(homes / b)
    if profile is None:
        raise Stuck(f"neither {homes / a} nor {homes / b} has a space.json that can be read")
    subject = profile["subject"]
    if space_key(old, subject) != a or space_key(new, subject) != b:
        raise Stuck(f"the space.json of the space {a} (or {b}) is another person's than the move's record says")
    for root in (libraries, homes):
        if (root / a).exists() and (root / b).exists():
            raise Stuck(f"both {root / a} and {root / b} are there: something made one since the move began (a server "
                        "started meanwhile?); look at both before going on")
    if (libraries / a).exists():
        (libraries / a).rename(libraries / b)
    if (libraries / b).is_dir():
        for folder in sorted((libraries / b).iterdir()):
            if folder.is_dir() and not folder.name.startswith("."):
                _reown(folder, old, new, subject)
    if (homes / a).exists():
        (homes / a).rename(homes / b)
    profile = _read_profile(homes / b)
    if profile is None:
        raise Stuck(f"{homes / b / PROFILE} can't be read")
    if canonical_issuer(profile["issuer"]) != new:
        profile["issuer"] = new
        _write_profile(homes / b, profile)


def _move_jobs(db: Path, moves: list[tuple[str, str]]) -> int:
    """The queue's jobs of each space moved (``moves``: its key before and after) made the new
    key's, all at once (one transaction); how many there were. A queue from before there were
    owners holds the single-user app's jobs only, and none is changed."""
    if not db.is_file():
        return 0
    import sqlite3

    con = sqlite3.connect(str(db), timeout=30)
    try:
        if "owner" not in {row[1] for row in con.execute("PRAGMA table_info(jobs)")}:
            return 0
        with con:
            return sum(con.execute("UPDATE jobs SET owner=? WHERE owner=?", (b, a)).rowcount for a, b in moves)
    finally:
        con.close()


def reissue(old: str, new: str, home: Path, library: Path, dry_run: bool = False, server_stopped: bool = False) -> dict:
    """Moves every space of the provider's issuer ``old`` to its key under the issuer ``new`` (a
    Keycloak realm renamed: its people keep their subjects, and get another issuer), on a server
    whose settings folder is ``home`` and library folder ``library``. Run it with the server
    stopped. Each space keeps everything it holds, as it is: its two folders are renamed to the new
    key (in each volume: nothing is copied), its space.json says the new issuer, each of its
    sessions' sidecars says it is the person's under it (``owner``), and its jobs in the queue
    (``jobs.db``) are the new key's. Whom a meeting is shared with, who shared it and the admins'
    openings of it name people by their subjects, and groups by their paths, which stay: so do
    they. The pairing code and agent token are in the space's config.json, which moves with it.
    Spaces of other issuers are left as they are.

    What it touches: ``home``/spaces/ (each space's folder renamed, its space.json written, and
    JOURNAL while it works), ``home``/jobs.db (one column of the moved spaces' jobs), and
    ``library``/spaces/ (each space's folder renamed, its sessions' sidecars written). Nothing
    else, and nothing is deleted.

    Before anything is changed, a move whose new key has a folder already, in either place, is
    refused (Refused), as is one with the folders looking open by a server (``server_left_open``)
    unless ``server_stopped`` says it is stopped. Then the move is written down (JOURNAL), and
    while that is there no server opens the spaces; it goes once every space has moved and been
    counted again. A move stopped at any point (the pod killed, the volume full) is finished by
    running it again, with the same issuers, which does only what is left. Stuck where something
    has changed under it since it began. A second run finds no space of ``old``, and changes
    nothing.

    ``dry_run`` changes nothing, and says what would be done. Returns what was done, or would
    be: the issuers, and for each space its key before and after and what it held (``tally``) before
    and after, in counts only."""
    old, new = canonical_issuer(old or ""), canonical_issuer(new or "")
    if not old or not new:
        raise Refused("give the issuer the spaces are under now (--from) and the one they are to be under (--to)")
    if old == new:
        raise Refused(f"the two issuers are the same ({old})")
    home, library = Path(home).expanduser(), Path(library).expanduser()
    homes = home / SPACES
    if not homes.is_dir():
        raise Refused(f"{home} has no {SPACES}/ folder: is it the settings folder of a server people sign in to?")
    journal = _read_journal(homes / JOURNAL)
    if journal is not None and (canonical_issuer(journal["from"]), canonical_issuer(journal["to"])) != (old, new):
        raise Refused(f"a move of every space from {journal['from']} to {journal['to']} was begun and hasn't ended: "
                      "run that one again first, to finish it")
    jobs = _job_counts(home / JOBS_DB)
    theirs, others = _spaces_of(home, old)
    if journal is not None:
        moves = journal["spaces"]
    else:
        moves = [{"from": key, "to": space_key(new, profile["subject"]), "before": tally(home, library, key, jobs)}
                 for key, profile in theirs]
        taken = [m["to"] for m in moves if (homes / m["to"]).exists() or (library / SPACES / m["to"]).exists()]
        if taken:
            raise Refused(f"{len(taken)} of the {len(moves)} spaces would move to a key that has a folder already: "
                          f"{', '.join(taken)} (somebody signed in under the new issuer before the move?). Nothing was moved")
    # (``others``: the spaces left as they are, another issuer's or a folder the server skips too.)
    report: dict[str, Any] = {"from": old, "to": new, "dryRun": dry_run, "resumed": journal is not None, "others": others,
                              "spaces": [{"from": m["from"], "to": m["to"], "before": m.get("before")} for m in moves],
                              "jobsMoved": 0, "left": 0}
    if dry_run or not moves:
        return report
    if not server_stopped:
        why = server_left_open(home)
        if why is not None:
            raise Refused(f"{why}. Stop the server before moving the spaces; if it is stopped, say so with --server-stopped")
    if journal is None:
        atomic_write_text(homes / JOURNAL, json.dumps({"version": 1, "from": old, "to": new, "startedAt": now_ms(),
                                                       "spaces": moves}, indent=2) + "\n", mode=0o600)
    for move in moves:
        _move_space(home, library, old, new, move)
    report["jobsMoved"] = _move_jobs(home / JOBS_DB, [(m["from"], m["to"]) for m in moves])
    # Counted again: each space has what it had, at its new key, and nothing is left at its old.
    jobs = _job_counts(home / JOBS_DB)
    for shown, move in zip(report["spaces"], moves):
        shown["after"] = after = tally(home, library, move["to"], jobs)
        before = move.get("before")
        left = [str(root / SPACES / move["from"]) for root in (home, library) if (root / SPACES / move["from"]).exists()]
        if left or jobs.get(move["from"]):
            raise Stuck(f"the space {move['from']} still has {', '.join(left) or 'jobs in the queue'} after its move")
        if isinstance(before, dict) and any(after[name] != before.get(name) for name in TALLIED):
            raise Stuck(f"the space {move['to']} holds other counts than {move['from']} did before its move: "
                        + ", ".join(f"{name} {before.get(name)} then, {after[name]} now" for name in TALLIED
                                    if after[name] != before.get(name)))
    (homes / JOURNAL).unlink()
    # A space of the old issuer that the move stopped before didn't name (a server ran in between
    # and made it) is left for the next run, which moves it as any other.
    report["left"] = len(_spaces_of(home, old)[0])
    return report


def _counted(found: dict | None) -> str:
    """``tally``'s counts, said in a line."""
    if not found:
        return "(not counted)"
    return ", ".join(f"{found.get(name, 0)} {name}" for name in TALLIED)


def chosen_issuer(given: str | None, environ: dict | None = None) -> str:
    """The issuer the tool works with: the one given, else $AUDIOCOOL_OIDC_ISSUER, the server's.
    One given that isn't the server's (in canonical_issuer's form) is refused, as nobody signing
    in would ever reach the space it makes. ValueError when there is none, or they differ."""
    import os

    server = (os.environ if environ is None else environ).get("AUDIOCOOL_OIDC_ISSUER", "").strip()
    issuer = (given or "").strip() or server
    if not issuer:
        raise ValueError("give the provider's issuer with --issuer, or set AUDIOCOOL_OIDC_ISSUER as the server has it")
    if server and canonical_issuer(issuer) != canonical_issuer(server):
        raise ValueError(f"the issuer {issuer!r} isn't the server's ({server!r}, AUDIOCOOL_OIDC_ISSUER): "
                         "nobody signing in there would reach that space")
    return canonical_issuer(issuer)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m audiocool_desktop.spaces",
                                description="People's spaces on a server people sign in to (see the module's docstring).")
    sub = p.add_subparsers(dest="command", required=True)
    key = sub.add_parser("key", help="print the key of a person's space (the name of its folders)")
    show = sub.add_parser("whose", help="say whose a person's space is, if there is one, changing nothing")
    copy = sub.add_parser("copy-in", help="copy a single-user library, voice library and settings into a person's space; "
                                          "run it with the server stopped")
    for each in (key, show, copy):
        each.add_argument("--issuer", help="the provider's issuer, as AUDIOCOOL_OIDC_ISSUER has it (a trailing slash makes no "
                                           "difference); by default $AUDIOCOOL_OIDC_ISSUER, and another one is refused")
        each.add_argument("--subject", required=True, help="the person's subject (sub) at that provider")
    for each in (show, copy):
        each.add_argument("--home", required=True, help="the server's settings folder (AUDIOCOOL_HOME)")
    copy.add_argument("--from-home", required=True, help="the single-user app's settings folder")
    copy.add_argument("--from-library", required=True, help="the single-user app's library folder")
    copy.add_argument("--library", required=True, help="the server's library folder (AUDIOCOOL_LIBRARY)")
    copy.add_argument("--username", help="whose the space is to be: one that somebody else has signed in to is refused")
    move = sub.add_parser("reissue", help="move every space of one issuer to its key under another (a Keycloak realm renamed); "
                                          "run it with the server stopped")
    move.add_argument("--from", dest="old", required=True, help="the issuer the spaces are under now (a trailing slash makes "
                                                                 "no difference)")
    move.add_argument("--to", dest="new", required=True, help="the issuer they are to be under: the server's from now on")
    move.add_argument("--home", required=True, help="the server's settings folder (AUDIOCOOL_HOME)")
    move.add_argument("--library", required=True, help="the server's library folder (AUDIOCOOL_LIBRARY)")
    move.add_argument("--dry-run", action="store_true", help="change nothing: say what would be moved, in counts and keys")
    move.add_argument("--server-stopped", action="store_true", help="go on though the job queue's database looks open")
    move.add_argument("--json", action="store_true", help="say it as JSON (the report reissue returns) rather than in words")
    args = p.parse_args(argv)
    if args.command == "reissue":
        return _reissue_main(args)
    try:
        issuer = chosen_issuer(args.issuer)
    except ValueError as e:
        print(f"Can't tell whose space it is: {e}", file=sys.stderr)
        return 2
    if args.command == "key":
        print(space_key(issuer, args.subject))
        return 0
    if args.command == "whose":
        try:
            found = whose(issuer, args.subject, Path(args.home))
        except ValueError as e:
            print(f"Can't tell whose space it is: {e}", file=sys.stderr)
            return 2
        print(described(found), file=sys.stderr)
        print(json.dumps(found))
        return 0
    try:
        report = copy_in(issuer, args.subject, Path(args.from_home), Path(args.from_library), Path(args.home), Path(args.library),
                         username=args.username)
    except ValueError as e:
        print(f"Can't copy it in: {e}", file=sys.stderr)
        return 2
    if report["existed"]:
        was = report["profile"] or {}
        print(f"The space {report['key']} was there already (made {_day(was.get('createdAt'))}, "
              f"last signed in {_day(was.get('seenAt'))}{' as ' + was['username'] if was.get('username') else ''}): "
              "only what it didn't have was copied in"
              f"{' (its own ' + ', '.join(report['kept']) + ' kept)' if report['kept'] else ''}.", file=sys.stderr)
    else:
        print(f"Made the space {report['key']}: it is the person's when they sign in.", file=sys.stderr)
    print(json.dumps(report, indent=2))
    return 0


def _reissue_main(args: argparse.Namespace) -> int:
    """``reissue`` from the command line: what it did, or would do, by keys and counts only, on
    stdout, in words or (``--json``) as the report; 2 for a move refused, with nothing changed,
    and 3 for one that can't go on, either said on stderr. (One stream for what it did: where the
    two are read as one, as a pod's log is, nothing of one comes in the middle of the other.)"""
    say = functools.partial(print, file=sys.stderr)
    try:
        report = reissue(args.old, args.new, Path(args.home), Path(args.library), dry_run=args.dry_run,
                         server_stopped=args.server_stopped)
    except Refused as e:
        say(f"Can't move the spaces: {e}")
        return 2
    except Stuck as e:
        say(f"The move can't go on: {e}. What it had done stays as it is, and so does its record "
            f"({Path(args.home) / SPACES / JOURNAL}), which keeps the server from opening the spaces until it has ended.")
        return 3
    if args.json:
        print(json.dumps(report, indent=2))
        return 0
    say = print
    spaces = report["spaces"]
    if not spaces:
        say(f"No space here is under {report['from']}: nothing to move ({report['others']} other space(s) left as they are).")
    elif report["dryRun"]:
        say(("A move begun earlier hasn't ended: the next run finishes it, moving " if report["resumed"] else "Would move ")
            + f"{len(spaces)} space(s) from {report['from']} to {report['to']}; nothing is changed now:")
        for each in spaces:
            say(f"  {each['from']} -> {each['to']}: {_counted(each['before'])}")
        say(f"Left as they are: {report['others']} other space(s) (another issuer's, or a folder the server doesn't open either).")
    else:
        say(("Finished the move begun earlier: " if report["resumed"] else "Moved ")
            + f"{len(spaces)} space(s) from {report['from']} to {report['to']}, and {report['jobsMoved']} job(s) of theirs:")
        for each in spaces:
            say(f"  {each['from']} -> {each['to']}: before {_counted(each['before'])}; after {_counted(each['after'])}")
        say(f"Left as they are: {report['others']} other space(s).")
        if report["left"]:
            say(f"{report['left']} space(s) of {report['from']} that the move begun earlier didn't name are still to be "
                "moved: run it again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
