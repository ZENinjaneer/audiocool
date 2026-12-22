"""Which team a meeting of somebody's own Library might be moved to, by the people named in it.

On a server people sign in to, with teams on (teams.py), a meeting in a person's own Library is
suggested to go to one of the teams they are on where at least MIN_PEOPLE of the other people named
in it are on that team: the names its voices go by, as its page shows them, matched to the names
and usernames the team's people have at Keycloak. The person whose Library it is, who recorded it
or put it there, counts for nobody, and nor does the voice on its microphone. Nothing moves until
they say so: the meeting's page offers to move it there or not, the Library's card has a hint, and
its select mode moves each meeting ticked to its own suggested team, as any move (POST
/ui/api/move). What a suggestion says is how many people are named and how many of them are on
the team, never how much anybody spoke.

Names are compared folded (``fold``): under Unicode's compatibility forms, case folded, accents
dropped, a remark in brackets ("Ada Lovelace (Guest)") left out, apostrophes dropped and any other
mark that is no letter or digit read as a space. A name fits one of a team's people when its words,
in any order, are:

  - the words of their first and last names ("Ada Lovelace", or "Lovelace, Ada" as a meeting app
    may show it), or those of their first given name and last name ("Ada Lovelace" for Ada Augusta
    Lovelace);
  - the words of their first name, or its first word alone ("Ada");
  - their username, or for one that is an address its part before the @ ("ada", "ada.lovelace").

A name that is an address is taken by its part before the @ too. A last name alone, or one with an
initial in it, fits nobody. A name that fits several of a team's people counts once, and so do two
names that fit only one of them: what is counted is the most names that can each be a different
person on the team (a matching). A name that fits the person whose Library it is (their own name at
Keycloak, the one they sign in with, their username, or the name Settings has for them) is theirs,
and counts for nobody.

Of the teams that MIN_PEOPLE fit, the one with the most of the people named is suggested; of teams
with as many, the one with fewer people on it (the meeting is more that team's), and then by name.
A team turned down for a meeting ("Not this one") isn't suggested for it again, whatever its names
become later (another team still may be), and nor is a team the meeting was moved out of into a
person's Library. That is kept in the meeting's sidecar (``audiocool-desktop.json``), never in
``session.json``::

    "teamSuggestion": {"declined": [{"team": "<the team's group id>", "at": 1790000000000},
                                    {"team": "<id>", "at": 1790000100000, "movedOut": true}]}
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable, Mapping, Sequence

from . import naming, sharing

#: The fewest of the people named in a meeting (its recorder aside) on a team for it to be suggested.
MIN_PEOPLE = 2
#: The sidecar's section, and the most teams it keeps turned down for one meeting (the latest).
KEY = sharing.SUGGESTION
DECLINED_KEPT = 200
#: The most names of one meeting looked at (its first, in the order of its voices).
MOST_NAMES = 100
#: A team's id, as Keycloak gives a group's (teams.ID): what "Not this one" may name.
TEAM_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")

_REMARK = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")
_APOSTROPHES = re.compile("['’ʼ`]")


def fold(text: Any) -> str:
    """A name as it is compared: under Unicode's compatibility forms, without a remark in
    brackets, case folded, without accents or apostrophes, and with whatever is no letter or
    digit read as a space, its spaces run together ("Lovelace, Zoë (Guest)": "lovelace zoe")."""
    if not isinstance(text, str):
        return ""
    text = _REMARK.sub(" ", unicodedata.normalize("NFKC", text)).casefold()
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if unicodedata.category(c) != "Mn")
    text = _APOSTROPHES.sub("", text)
    return " ".join("".join(c if c.isalnum() else " " for c in text).split())


def _words(text: Any) -> tuple[str, ...]:
    return tuple(fold(text).split())


def _local(text: Any) -> Any:
    """An address's part before its @ (a username, or a name, that is one); anything else as it is."""
    if isinstance(text, str) and "@" in text and not text.strip().count(" "):
        return text.strip().split("@", 1)[0]
    return text


def name_form(name: Any) -> tuple[str, ...]:
    """What a meeting's name is compared by: its words folded, in order of themselves (so in any
    order they were written), an address by its part before the @; () for no name."""
    return tuple(sorted(_words(_local(name))))


def member_forms(person: Mapping[str, Any]) -> set[tuple[str, ...]]:
    """The forms (name_form's) of the names that fit one of a team's people, ``{id, username,
    first, last}`` as teams.Teams.people_on_teams gives them: their first and last names, their
    first given name and last name, their first name or its first word alone, and their username
    (an address's part before the @)."""
    first, last = _words(person.get("first")), _words(person.get("last"))
    forms: set[tuple[str, ...]] = set()
    if first or last:
        forms.add(tuple(sorted(first + last)))
    if len(first) > 1 and last:
        forms.add(tuple(sorted(first[:1] + last)))
    if first:
        forms.add(tuple(sorted(first)))
        forms.add(first[:1])
    username = tuple(sorted(_words(_local(person.get("username")))))
    if username:
        forms.add(username)
    return forms


def declined(sidecar: Any) -> set[str]:
    """The ids of the teams a meeting is not to be suggested to (its sidecar's)."""
    section = sidecar.get(KEY) if isinstance(sidecar, dict) else None
    found = section.get("declined") if isinstance(section, dict) else None
    return {d["team"] for d in found if isinstance(d, dict) and isinstance(d.get("team"), str)} if isinstance(found, list) else set()


def decline(sidecar: dict, team: str, at: int, moved_out: bool = False) -> dict:
    """The sidecar with the team of the id ``team`` turned down for its meeting at ``at`` (ms):
    "Not this one", or (``moved_out``) the meeting moved out of that team's library into a
    person's. It is never suggested to that team again; at most DECLINED_KEPT are kept, the latest."""
    section = sidecar.get(KEY) if isinstance(sidecar.get(KEY), dict) else {}
    before = section.get("declined") if isinstance(section.get("declined"), list) else []
    kept = [d for d in before if isinstance(d, dict) and isinstance(d.get("team"), str) and d["team"] != team]
    kept.append({"team": team, "at": int(at), **({"movedOut": True} if moved_out else {})})
    sidecar[KEY] = {**section, "declined": kept[-DECLINED_KEPT:]}
    return sidecar


def _matched(candidates: Sequence[set[str]]) -> int:
    """How many of the names (each one's ``candidates``, the people on a team it fits) can each be
    a different one of them: the largest matching, found by augmenting paths."""
    holder: dict[str, int] = {}

    def place(i: int, seen: set[str]) -> bool:
        for person in candidates[i]:
            if person in seen:
                continue
            seen.add(person)
            if person not in holder or place(holder[person], seen):
                holder[person] = i
                return True
        return False

    return sum(1 for i in range(len(candidates)) if candidates[i] and place(i, set()))


class _Team:
    """One of the person's teams, its people by the forms of the names that fit each (but the
    person's own)."""

    def __init__(self, team: Any, people: Iterable[Mapping[str, Any]], own: str | None):
        self.team = team
        self.size = 0
        self.fits: dict[tuple[str, ...], set[str]] = {}
        for person in people:
            if not isinstance(person, Mapping) or not isinstance(person.get("id"), str):
                continue
            self.size += 1
            if person["id"] == own:
                continue
            for form in member_forms(person):
                self.fits.setdefault(form, set()).add(person["id"])


class Suggester:
    """The suggestions for one person's meetings: ``teams``, the teams they are on, each with
    everybody on it (teams.Teams.people_on_teams: ``[(team, people)]``, a team with ``id``,
    ``name`` and ``path``); ``own``, their login's id; ``names``, the names that are theirs
    besides those Keycloak has for them (their name in Settings, the name and username they sign
    in with). Made once for a request, and asked of each meeting (``of``)."""

    def __init__(self, teams: Iterable[tuple[Any, Iterable[Mapping[str, Any]]]], own: str | None, names: Iterable[Any] = ()):
        teams = [(team, list(people)) for team, people in teams]
        self.teams = [_Team(team, people, own) for team, people in teams]
        self.own: set[tuple[str, ...]] = {name_form(n) for n in [*names, naming.RECORDER_LABEL]} - {()}
        for _, people in teams:
            for person in people:
                if isinstance(person, Mapping) and own is not None and person.get("id") == own:
                    self.own |= member_forms(person)

    def named(self, session: Any) -> list[tuple[str, ...]]:
        """The forms of the people named in a meeting (its voices' names as they go by now), each
        once, but those that are its recorder's: the voice on the microphone, and any name that
        fits the person whose Library it is."""
        raw = session.get("voices") if isinstance(session, dict) else None
        voices = [v for v in raw if isinstance(v, dict) and isinstance(v.get("name"), str) and v["name"].strip()] if isinstance(raw, list) else []
        mine = set(self.own)
        for v in voices:
            if naming.MICROPHONE in str(v.get("nameSource") or "").split("+"):
                mine.add(name_form(v["name"]))
        found: list[tuple[str, ...]] = []
        for v in voices:
            form = name_form(v["name"])
            if form and form not in mine and form not in found:
                found.append(form)
                if len(found) >= MOST_NAMES:
                    break
        return found

    def of(self, session: Any, sidecar: Any) -> dict | None:
        """The team a meeting (its ``session`` as it is now, and its ``sidecar``) is suggested to
        go to: ``{"team": {"id", "name", "path"}, "named", "onTeam"}``, how many people other than
        its recorder are named in it and how many of them are on the team; None where no team
        has MIN_PEOPLE of them, or only one turned down for it."""
        named = self.named(session)
        if len(named) < MIN_PEOPLE:
            return None
        no = declined(sidecar)
        best: tuple | None = None
        for t in self.teams:
            team_id = getattr(t.team, "id", None)
            if not isinstance(team_id, str) or team_id in no:
                continue
            count = _matched([t.fits.get(form, set()) for form in named])
            if count < MIN_PEOPLE:
                continue
            name = str(getattr(t.team, "name", "") or "")
            rank = (-count, t.size, name.casefold(), name, team_id)
            if best is None or rank < best[0]:
                best = (rank, t, count)
        if best is None:
            return None
        _, t, count = best
        return {"team": {"id": t.team.id, "name": t.team.name, "path": t.team.path}, "named": len(named), "onTeam": count}
