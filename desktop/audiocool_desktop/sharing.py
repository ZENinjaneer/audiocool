"""Meetings shared between people, on a server people sign in to (spaces.py).

A meeting is its owner's: it is in their space, and only they and the server's admins delete it
or change whom it is shared with. They share it with a person, by the provider's lasting id for
them (``sub``), or with one of their own groups at the provider, by the group's full path (a
Keycloak group: a team), as a viewer or as an editor. A viewer opens it, reads it, plays it,
exports it and searches it, and their agents read it. An editor may also change what is in it:
its title, the words of its transcript, what its voices are called (in that meeting alone:
``SHARED_NAME``), its action items, and have its recap written or its slides found again, which
are its owner's jobs. Nothing a sharer does changes or uses the owner's voice library: no
voice is linked to anybody in it or remembered, nothing is matched against it, and the owner's
passes that keep its pictures read the meeting's names as its owner left them (``owners_own``).
So what would match against it is the owner's to do: transcribing again, telling the voices
apart, reading the screen, saying who said a line, taking a suggestion. A meeting that is being
recorded is shared with nobody until its recording ends (``recording``). The shares are kept in
the session's sidecar (library.py), beside its owner; ``session.json`` doesn't change:

    "sharing": {"shares": [
        {"kind": "person", "subject": "<sub>", "username": "grace", "name": "Grace Hopper",
         "role": "viewer", "by": "<the sub of whoever shared it>", "at": "2026-12-18T18:45:00Z"},
        {"kind": "group", "path": "/audiocool-teams/research", "name": "research",
         "role": "editor", "by": "<sub>", "at": "2026-12-18T18:46:10Z"}]}

What a request may do with a meeting is worked out at that request, from its own token: the
person it names, and the groups it names, where a group under the one shared with counts as in it
(auth.in_group's rule). So a share taken away stops at once, and so does a group the person has
left, with their next token. A group share is made only with one of the sharer's own groups, as
their token names them or as the page is shown them (a team they own: ``sharable_groups``), and
never with the teams' parent group itself. A share never counts for whoever made it (an admin
who shares a meeting with themselves is still an admin opening it). A share that is in any way
not as above counts for nothing. A team that is deleted takes its shares with it
(Spaces.drop_group_shares), so that a team made again under its name gets none of them. An agent let
in by its owner's agent token has no token of the provider's to name groups: with teams on, it
has the groups the provider says its owner is in now (``current_groups``), and else, or where the
provider can't say, none, so that only what is shared with its owner by name reaches it.

An admin of the server may open any meeting, and delete it or change its sharing as its owner
may. Each opening by an admin of one that isn't theirs and isn't shared with them is written in
its sidecar, once a visit (a page left open asks for it every few seconds: VISIT_GAP_S), and
shown to its owner on its page; where it can't be written, the admin isn't let in:

    "adminOpens": [{"subject": "<sub>", "username": "boss", "name": "Boss Example", "at": "..."}]

``ShareIndex`` keeps what is shared with whom across everybody's spaces, so that what is shared
with a person is found without reading every sidecar. Each space's library tells it of every
session it reads or writes, and of every session that goes (Library's ``watch``): so it is filled
as the spaces are opened at the start and kept as they change. It only says where to look: what a
request is answered rests on the session's own sidecar as it is at that request.

A meeting may also be a team's: in the library of a team (spaces.py, a space of the team's own),
moved there by its owner, or recorded or uploaded there. Everybody on the team (whose token names
the team's group, as for a group share) is a ``MEMBER`` of it: they open it and change what is in
it as an editor does, and may have it transcribed again, its voices told apart and who is who
worked out again, which use the team's own voice library (it has none in this version), nobody
else's. The team's owners (their token names its ``owners`` group) and the server's admins also
manage it: delete it, move it out, and share it beyond the team, where it is shared as any other
meeting. While it is being recorded only the person recording it, who added it, is a member of
it. Its sidecar says who added it to the team and when (``TEAM``)::

    "team": {"addedBy": {"subject": "<sub>", "username": "ada", "name": "Ada Example"},
             "addedAt": 1790000000000, "namesFrom": "<the adder's space's key>"}

``namesFrom`` is there only for a meeting recorded or uploaded into the team, until its first jobs
are done: its voices are matched meanwhile against the voice library of the person who added it,
as if it had been made in their space and moved (App, library.py's ``settle_names``).
"""

from __future__ import annotations

import datetime
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from .sessionfmt import BadInput

log = logging.getLogger(__name__)

#: Where a sidecar keeps whom its session is shared with, and the admins' openings of it.
SHARING = "sharing"
ADMIN_OPENS = "adminOpens"
#: What a share lets a person do: read the meeting, or change what is in it as well.
VIEWER, EDITOR = "viewer", "editor"
ROLES = (VIEWER, EDITOR)
#: Whom a share is with: one person, or a group of the provider's.
PERSON, GROUP = "person", "group"
#: The roles a request has besides those: the meeting is theirs, or it is an admin's opening of it.
OWNER, ADMIN = "owner", "admin"
#: And for a meeting in a team's library, being on the team.
MEMBER = "member"
#: The roles by which a person reaches a meeting that isn't theirs, other than an admin's opening:
#: a share's, or being on the team whose it is. Their search and their agents have these.
REACHED = (VIEWER, EDITOR, MEMBER)
#: Where a sidecar says who put the meeting in a team's library, and when (the module's docstring).
TEAM = "team"
#: Where it keeps the teams it is not to be suggested to go to (suggest.KEY).
SUGGESTION = "teamSuggestion"
#: A team's group of its owners, under the team's own (teams.py).
OWNERS = "owners"
#: The most shares a meeting has, and the longest a subject, a username or a name in one may be.
MAX_SHARES = 200
TEXT_MAX = 256
#: An admin's opening of a meeting is written down once a visit: when they haven't asked for it
#: for this long (seconds; Spaces.admin_opened, in memory: a restart begins a new visit). Two
#: written down of one admin are never closer than OPEN_EVERY_S, and a meeting keeps OPENS_KEPT
#: of them, the latest.
VISIT_GAP_S = 30 * 60
OPEN_EVERY_S = 60
OPENS_KEPT = 500
#: A name a voice was given by somebody the meeting is shared with is marked ``"via": "share"``
#: among the sidecar's given names (naming.py), with the one it took the place of (``"was"``, the
#: owner's, or None): the owner's passes over their voice library read that instead (owners_own).
SHARED_NAME = "share"


def iso(ms: int | None = None) -> str:
    """A moment as the sidecar writes it (``ms`` since 1970; now unless given): ISO 8601, UTC."""
    when = datetime.datetime.now(datetime.timezone.utc) if ms is None else datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def seconds_of(text: Any) -> float | None:
    """The moment one of the sidecar's times stands for, in seconds since 1970; None if it isn't one."""
    if not isinstance(text, str):
        return None
    try:
        when = datetime.datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return (when if when.tzinfo is not None else when.replace(tzinfo=datetime.timezone.utc)).timestamp()


def _text(value: Any) -> str | None:
    """A subject, a username or a name as a share keeps it: text, trimmed, not too long; else None."""
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > TEXT_MAX:
        return None
    return value.strip()


def _path(value: Any) -> bool:
    """Whether a share's group is a full path as auth.normalize_group leaves one (``/a/b``)."""
    return (isinstance(value, str) and value.startswith("/") and len(value) > 1 and not value.endswith("/") and "//" not in value
            and value == value.strip() and len(value) <= 4 * TEXT_MAX)


def shares_of(sidecar: Any) -> list[dict]:
    """A sidecar's shares that are well formed; the others count for nothing."""
    found = sidecar.get(SHARING) if isinstance(sidecar, dict) else None
    shares = found.get("shares") if isinstance(found, dict) else None
    out = []
    for share in shares if isinstance(shares, list) else ():
        if not isinstance(share, dict) or share.get("role") not in ROLES:
            continue
        if share.get("kind") == PERSON and _text(share.get("subject")) == share.get("subject") \
                or share.get("kind") == GROUP and _path(share.get("path")):
            out.append(share)
    return out


def _who(share: dict) -> tuple[str, str]:
    return (PERSON, share["subject"]) if share["kind"] == PERSON else (GROUP, share["path"])


def share_key(share: Any) -> tuple[str, str]:
    """Whom a share is with, ``(PERSON, subject)`` or ``(GROUP, path)``, of one a meeting has or
    one a request names (``{"kind", "subject" | "path"}``, the path as checked takes it), for
    finding it among a meeting's shares; BadInput for anything else."""
    from .auth import SettingsError, normalize_group

    kind = share.get("kind") if isinstance(share, dict) else None
    if kind == PERSON:
        subject = _text(share.get("subject"))
        if subject is not None:
            return PERSON, subject
        raise BadInput("a person is shared with by their subject (the provider's sub for them)")
    if kind == GROUP:
        try:
            path = normalize_group(share["path"]) if isinstance(share.get("path"), str) else None
        except SettingsError:
            path = None
        if path is not None and _path(path):
            return GROUP, path
        raise BadInput("a group is shared with by its full path, such as /audiocool-teams/research")
    raise BadInput(f'a share\'s kind is "{PERSON}" or "{GROUP}"')


def role_of(shares: Iterable[dict], subject: str, groups: Iterable[str]) -> tuple[str, str] | None:
    """What ``shares`` (well formed: shares_of) let the person ``subject``, in ``groups`` (as their
    token names them), do: the role and what it is by (PERSON, or the group's path). An editor's
    share counts over a viewer's, and one with the person over one with a group; None where none
    is theirs."""
    from .auth import in_group  # (auth.py needs PyJWT, which the single-user app does without)

    groups = tuple(groups)
    best = None
    for share in shares:
        if share["kind"] == PERSON:
            if share["subject"] != subject:
                continue
            via = PERSON
        elif in_group(groups, share["path"]):
            via = share["path"]
        else:
            continue
        rank = (share["role"] == EDITOR, via == PERSON)
        if best is None or rank > best[0]:
            best = (rank, share["role"], via)
    return None if best is None else (best[1], best[2])


@dataclass(frozen=True)
class Access:
    """What a request may do with a meeting: its ``role`` (OWNER, EDITOR, VIEWER, MEMBER of the
    team whose it is, or ADMIN for an admin's opening of one that isn't theirs or shared with
    them), what that is by (``via``: PERSON, a group's path, the team's path for a member, or None
    for the owner and an admin), the key of the space the meeting is in and whose that is
    (``owner``: their username and name; a team's: no username, the team's name), whether it may
    change what is in the meeting (``edit``) and delete it or change its sharing (``manage``), and
    for a meeting in a team's library, the team (``team``: its id, name and path)."""

    role: str
    via: str | None
    space: str
    owner: dict
    edit: bool
    manage: bool
    team: Any = field(default=None, compare=False)

    def shown(self) -> dict:
        """As the meeting's answer gives it (``access``); ``team`` only for a team's meeting."""
        found = {"role": self.role, "owner": dict(self.owner), "via": self.via, "space": self.space, "mayEdit": self.edit,
                 "mayManage": self.manage}
        if self.team is not None:
            found["team"] = dict(self.team)
        return found


def team_record(sidecar: Any) -> dict | None:
    """Who put a meeting in a team's library and when, as its sidecar says (``TEAM``); None where
    it says nothing of that. Only the parts that are well formed."""
    found = sidecar.get(TEAM) if isinstance(sidecar, dict) else None
    if not isinstance(found, dict):
        return None
    by = found.get("addedBy")
    out: dict[str, Any] = {"addedBy": {k: by.get(k) for k in ("subject", "username", "name")} if isinstance(by, dict)
                           and isinstance(by.get("subject"), str) else None,
                           "addedAt": found.get("addedAt") if isinstance(found.get("addedAt"), int) else None}
    if isinstance(found.get("namesFrom"), str) and found["namesFrom"]:
        out["namesFrom"] = found["namesFrom"]
    return out


def added(who: Any, names_from: str | None = None, now: int | None = None) -> dict:
    """The record (``TEAM``) of a meeting the person ``who`` (an auth.Identity) puts in a team's
    library now; ``names_from``, for one they record or upload there, is their space's key."""
    from .sessionfmt import now_ms

    found: dict[str, Any] = {"addedBy": {"subject": who.subject, "username": who.username, "name": who.name},
                             "addedAt": now_ms() if now is None else now}
    if names_from:
        found["namesFrom"] = names_from
    return found


def owns_team(groups: Iterable[str], path: str) -> bool:
    """Whether the groups a token names make the person an owner of the team of ``path``: its
    ``owners`` group, as teams.py has a team's owners."""
    return f"{path.rstrip('/')}/{OWNERS}" in {g for g in groups if isinstance(g, str)}


def recording(sidecar: Any) -> bool:
    """Whether a meeting is being recorded now: a recording of it is still arriving as a stream
    (the sidecar's ``streams``, library.py). Until it ends the meeting is shared with nobody."""
    streams = sidecar.get("streams") if isinstance(sidecar, dict) else None
    return isinstance(streams, dict) and any(isinstance(s, dict) and s.get("state") == "live" for s in streams.values())


def access(identity: Any, own: str, space: str, owner: dict, sidecar: Any, team: dict | None = None) -> Access | None:
    """What the person ``identity`` names, whose space is ``own``, may do with a meeting of the
    space ``space`` (whose is ``owner``) with that ``sidecar``; None where it is neither theirs nor
    shared with them, and they are no admin: they aren't to learn that it is there. A share made
    by the asker counts for nothing for them (only the owner needs none), and no share counts
    while the meeting is being recorded (``recording``); an admin is then an admin opening it.
    ``team``, for a meeting in a team's library, is the team as it is now (``id``, ``name``, and
    ``path``: None where the team is gone): somebody on it is a MEMBER, and manages the meeting
    if they own the team or are an admin (the module's docstring); while it is being recorded,
    only whoever added it is."""
    if space == own:
        return Access(OWNER, None, space, owner, True, True)
    live = recording(sidecar)
    shown = None if team is None else {k: team.get(k) for k in ("id", "name", "path")}
    path = team.get("path") if team is not None else None
    if isinstance(path, str) and path.startswith("/") and on_team(identity.groups, path):
        record = team_record(sidecar)
        adder = (record.get("addedBy") or {}).get("subject") if record else None
        if not live or (adder is not None and adder == identity.subject):
            return Access(MEMBER, path, space, owner, True, bool(identity.admin) or owns_team(identity.groups, path), shown)
    theirs = [] if live else [s for s in shares_of(sidecar) if s.get("by") != identity.subject]
    found = role_of(theirs, identity.subject, identity.groups)
    if found is not None:
        role, via = found
        return Access(role, via, space, owner, role == EDITOR, bool(identity.admin), shown)
    if identity.admin:
        return Access(ADMIN, None, space, owner, False, True, shown)
    return None


def on_team(groups: Iterable[str], path: str) -> bool:
    """Whether the groups a token names put the person on the team (or in the group) of
    ``path``: in its group or one under it (auth.in_group), as a group share counts."""
    from .auth import SettingsError, in_group

    try:
        return in_group(tuple(g for g in groups if isinstance(g, str)), path)
    except SettingsError:
        return False


def shared_by(sidecar: Any, identity: Any, via: str | None) -> str | None:
    """The subject of whoever made the share that lets the person ``identity`` names into a
    meeting (``via``: as Access has it, PERSON or a group's path), for showing who shared it with
    them; None where no share does (a member, an admin) or it doesn't say."""
    if via is None:
        return None
    for share in shares_of(sidecar):
        if share.get("by") == identity.subject:
            continue
        if via == PERSON and share["kind"] == PERSON and share["subject"] == identity.subject \
                or via != PERSON and share["kind"] == GROUP and share["path"] == via:
            return share.get("by") if isinstance(share.get("by"), str) else None
    return None


def sharable_groups(identity: Any, teams: Any = None) -> set[str]:
    """The groups a person may share a meeting with: those their token names, and those the page
    is shown them (groups_shown: with teams on, a team they own by being in its ``owners``
    group). The teams' parent group is refused whatever (``checked``'s ``never``)."""
    found = {group.rstrip("/") for group in getattr(identity, "groups", ()) if isinstance(group, str)}
    found |= {g["path"].rstrip("/") for g in groups_shown(identity, teams) if isinstance(g, dict) and isinstance(g.get("path"), str)}
    found.discard("")
    return found


def checked(body: Any, sharer: Any, owner_subject: str, before: list[dict],
            known: Callable[[str], dict | None] = lambda subject: None, groups: Iterable[str] | None = None,
            never: Iterable[str] = ()) -> list[dict]:
    """The shares a request gives a meeting (``{"shares": [...]}``, or the list alone), checked,
    as they are to be kept: each with a person's ``subject``, or a group's ``path``, and a
    ``role``. The person ``sharer`` names (an auth.Identity) shares; ``owner_subject`` is whose the
    meeting is, who is not shared with, and the sharer is not shared with either (a share counts
    for nothing for whoever made it), but for a share with them somebody else made, kept as it
    was; ``before`` its shares as they are; ``known(subject)`` the username and name a person
    has in their space here, which are kept in place of those given (they are for showing: what
    is let in is the subject). A group must be one of ``groups``, the sharer's (sharable_groups;
    their token's where not given), unless the meeting is shared with it in that role already (by
    an admin, say): its owner can still change the rest. A group of ``never`` (the teams' parent)
    is refused whatever. A share as it was keeps who made it and when. BadInput for anything
    else."""
    from .auth import SettingsError, normalize_group

    shares = body.get("shares") if isinstance(body, dict) else body
    if not isinstance(shares, list):
        raise BadInput('expected {"shares": [{"kind": "person", "subject": "...", "role": "viewer"}, ...]}')
    if len(shares) > MAX_SHARES:
        raise BadInput(f"a meeting is shared with {MAX_SHARES} people and groups at most")
    kept = {_who(share): share for share in before}
    own_groups = ({group.rstrip("/") for group in groups if isinstance(group, str)} if groups is not None
                  else {group.rstrip("/") for group in getattr(sharer, "groups", ()) if isinstance(group, str)})
    refused = {group.rstrip("/") for group in never if isinstance(group, str)}
    out, seen = [], set()
    for share in shares:
        if not isinstance(share, dict):
            raise BadInput("each share is an object")
        role = share.get("role")
        if role not in ROLES:
            raise BadInput(f'a share\'s role is "{VIEWER}" or "{EDITOR}"')
        kind = share.get("kind")
        if kind == PERSON:
            subject = _text(share.get("subject"))
            if subject is None:
                raise BadInput("a person is shared with by their subject (the provider's sub for them)")
            if subject == owner_subject:
                raise BadInput("that is whose the meeting is")
            old = kept.get((PERSON, subject))
            if subject == sharer.subject and not (old is not None and old["role"] == role and old.get("by") not in (None, subject)):
                # (One somebody else made with them, an admin may keep as it is while they change the rest.)
                raise BadInput("a share with yourself counts for nothing: whoever makes a share isn't let in by it")
            found = known(subject)
            names = (found.get("username"), found.get("name")) if found else (_text(share.get("username")), _text(share.get("name")))
            made = {"kind": PERSON, "subject": subject, "username": names[0], "name": names[1], "role": role}
        elif kind == GROUP:
            try:
                path = normalize_group(share["path"]) if isinstance(share.get("path"), str) else None
            except SettingsError:
                path = None
            if path is None or not _path(path):
                raise BadInput("a group is shared with by its full path, such as /audiocool-teams/research")
            if path in refused:
                raise BadInput(f"{path} holds every team: share with a team of yours instead")
            old = kept.get((GROUP, path))
            if path not in own_groups and not (old is not None and old["role"] == role):
                raise BadInput(f"{path} isn't one of your groups: a meeting is shared with the sharer's own groups only")
            made = {"kind": GROUP, "path": path, "name": path.rsplit("/", 1)[-1], "role": role}
        else:
            raise BadInput(f'a share\'s kind is "{PERSON}" or "{GROUP}"')
        who = _who(made)
        if who in seen:
            raise BadInput(f"{who[1]} is in the list twice")
        seen.add(who)
        old = kept.get(who)
        if old is not None and old["role"] == role and isinstance(old.get("by"), str) and isinstance(old.get("at"), str):
            made.update(by=old["by"], at=old["at"])
        else:
            made.update(by=sharer.subject, at=iso())
        out.append(made)
    return out


def opens_of(sidecar: Any) -> list[dict]:
    """The admins' openings a sidecar records, oldest first: who and when."""
    found = sidecar.get(ADMIN_OPENS) if isinstance(sidecar, dict) else None
    return [{k: o.get(k) for k in ("subject", "username", "name", "at")} for o in (found if isinstance(found, list) else ())
            if isinstance(o, dict) and isinstance(o.get("subject"), str) and isinstance(o.get("at"), str)]


def last_opened(sidecar: Any, subject: str) -> float | None:
    """When the last opening by the admin ``subject`` that a sidecar records was (seconds since 1970)."""
    return next((seconds_of(o["at"]) for o in reversed(opens_of(sidecar)) if o["subject"] == subject), None)


def opened(sidecar: Any, who: Any, now: float | None = None) -> list[dict] | None:
    """A sidecar's ``adminOpens`` with an opening by the admin ``who`` (an auth.Identity) at ``now``
    (seconds since 1970) added, the latest OPENS_KEPT of them; None where the last one written
    down of theirs is from less than OPEN_EVERY_S before."""
    now = time.time() if now is None else now
    opens = opens_of(sidecar)
    last = last_opened(sidecar, who.subject)
    if last is not None and 0 <= now - last < OPEN_EVERY_S:
        return None
    opens.append({"subject": who.subject, "username": who.username, "name": who.name, "at": iso(int(now * 1000))})
    return opens[-OPENS_KEPT:]


def without(sidecar: dict) -> dict:
    """A sidecar that came with an import, without whom its session was shared with or who opened
    it, nor who put it in a team's library, nor the teams it was not to be suggested to
    (suggest.KEY): what a meeting is shared with is said by whoever imports it, for their own copy,
    and so is which team it goes to."""
    sidecar.pop(SHARING, None)
    sidecar.pop(ADMIN_OPENS, None)
    sidecar.pop(TEAM, None)
    sidecar.pop(SUGGESTION, None)
    return sidecar


def owners_own(sidecar: Any) -> Any:
    """A sidecar with its voices' names as the meeting's owner left them, for the owner's passes
    over their voice library (App.keep_pictures, the pictures it keeps of people): each name
    given by somebody the meeting is shared with (SHARED_NAME) is put back to the one it took the
    place of, or to none. The sidecar itself is left as it is."""
    names = sidecar.get("names") if isinstance(sidecar, dict) else None
    given = names.get("given") if isinstance(names, dict) else None
    if not isinstance(given, dict) or not any(isinstance(g, dict) and g.get("via") == SHARED_NAME for g in given.values()):
        return sidecar
    theirs = {}
    for voice, entry in given.items():
        if isinstance(entry, dict) and entry.get("via") == SHARED_NAME:
            was = entry.get("was")
            if isinstance(was, dict) and was.get("via") != SHARED_NAME:
                theirs[voice] = was
        else:
            theirs[voice] = entry
    return {**sidecar, "names": {**names, "given": theirs}}


def ancestors(group: str) -> list[str]:
    """A group a token names and every group it is under: ``/a/b`` gives ``/a`` and ``/a/b``."""
    return [group[:i] for i in range(1, len(group)) if group[i] == "/"] + [group]


class ShareIndex:
    """Which meetings are shared with each person and each group, across everybody's spaces (the
    module's docstring). Safe to use from several threads."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._of: dict[tuple[str, str], tuple[tuple[str, str], ...]] = {}  # (space, session) -> whom it is shared with
        self._with: dict[tuple[str, str], set[tuple[str, str]]] = {}      # (PERSON, subject) or (GROUP, path) -> sessions

    def update(self, space: str, session_id: str, sidecar: dict | None) -> None:
        """What the session ``session_id`` of the space ``space`` is shared with now, by its
        ``sidecar`` (None: it has gone)."""
        key = (space, session_id)
        now = tuple(dict.fromkeys(_who(share) for share in shares_of(sidecar))) if sidecar is not None else ()
        with self._lock:
            for who in self._of.pop(key, ()):
                found = self._with.get(who)
                if found is not None:
                    found.discard(key)
                    if not found:
                        del self._with[who]
            if now:
                self._of[key] = now
                for who in now:
                    self._with.setdefault(who, set()).add(key)

    def candidates(self, subject: str, groups: Iterable[str]) -> set[tuple[str, str]]:
        """The (space, session) of every meeting shared with the person ``subject``, or with a
        group that one of ``groups`` is or is under: where to look, not yet what they may see."""
        wanted = [(PERSON, subject)] + [(GROUP, path) for group in groups if isinstance(group, str) for path in ancestors(group)]
        with self._lock:
            return set().union(*(self._with.get(who, ()) for who in wanted))

    def shared_with_groups_under(self, path: str) -> set[tuple[str, str]]:
        """The (space, session) of every meeting shared with the group ``path`` or with a group
        under it (a team that is gone, its owners group among them)."""
        path = path.rstrip("/")
        with self._lock:
            return set().union(*(found for (kind, at), found in self._with.items()
                                 if kind == GROUP and (at == path or at.startswith(path + "/"))))

    def __len__(self) -> int:
        with self._lock:
            return len(self._of)


class SharedEntry:
    """A meeting of somebody else's that is shared with a person, as their search and their
    agents see it beside their own: the library Entry, with ``id`` ``<space>/<session id>`` (so
    that it is never taken for one of their own of the same id) and ``access``, what they may do
    with it. Everything else is the Entry's. ``detail()`` is its page's answer, as they are given
    it (server.py)."""

    def __init__(self, entry: Any, access: Access, detail: Callable[[], dict] | None = None):
        self.entry, self.access, self.id, self._detail = entry, access, f"{access.space}/{entry.id}", detail

    def __getattr__(self, name: str) -> Any:
        if name == "entry":  # (not set yet: copying, say)
            raise AttributeError(name)
        return getattr(self.entry, name)

    def detail(self) -> dict:
        if self._detail is None:
            raise LookupError("no detail for this meeting")
        return self._detail()

    @property
    def owner_name(self) -> str | None:
        """Whose it is, as people are shown it: their name, else their username."""
        return self.access.owner.get("name") or self.access.owner.get("username")


def groups_shown(identity: Any, teams: Any = None) -> list[dict]:
    """A person's groups, as their token names them, for the page: each one's ``path`` and
    ``name``, whether it is a team (``team``) and whether they are one of its owners (``owner``).
    The teams' own module says (``teams.shown_groups``, given the server's ``teams``, which is
    None while teams are off); without it no group is a team, and nobody owns one."""
    if teams is not None:
        try:
            from .teams import shown_groups  # type: ignore[attr-defined]
        except ImportError:
            shown_groups = None
        found = shown_groups(identity, teams) if shown_groups is not None else None
        if found is not None:
            return found
    return [{"path": group, "name": group.rstrip("/").rsplit("/", 1)[-1] or group, "team": False, "owner": False}
            for group in identity.groups if isinstance(group, str)]


def current_groups(teams: Any, subject: str) -> tuple[str, ...] | None:
    """The groups the provider says the person ``subject`` is in now, by their full paths, for
    an agent let in by their agent token, which names none: the teams' own module asks it
    (``teams.current_groups``, given the server's ``teams``; an answer at most a minute old).
    None while teams are off, and wherever it can't say: then no group share reaches the agent."""
    if teams is None:
        return None
    try:
        from .teams import current_groups as asked  # type: ignore[attr-defined]
    except ImportError:
        return None
    try:
        found = asked(teams, subject)
    except Exception:  # noqa: BLE001 - whatever went wrong, no group is taken to be theirs
        log.exception("Couldn't find the groups %s is in now, for their agent", subject)
        return None
    if found is None or isinstance(found, str):
        return None
    return tuple(group for group in found if isinstance(group, str))
