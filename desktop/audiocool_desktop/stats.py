"""Who spoke how much: a session's speakers in figures.

For each person: how long they spoke and what share of all the speaking that is, their words and
their share of the words, words a minute while speaking, how many turns they took and the
longest; for a recorded meeting, how long their tile was marked as speaking. For the session:
its length, the time somebody was speaking, the silence, and the time more than one person
spoke. Nothing here is stored: the figures are worked out from the session as it is.

How each is counted:

- **A person** is a voice, or the voices that go by one name, as on the page and in the exports.
- **Speaking time** is the time the person's words take, with the pauses that are theirs.
  The words are taken one by one where the transcript has word timing, a line at a time where
  it hasn't. Words less than ``turns.JOIN_MS`` apart are one stretch; and a pause of up to
  ``PAUSE_MS`` between two stretches is the speaker's, if nobody else speaks in it: a breath,
  a thought. A longer silence is nobody's, and a pause somebody else fills is theirs. This is
  the same for every model: one writes words that end when the next begins, another words cut
  short with gaps between them, and counting the words alone would make the second speak half
  as long and twice as fast. Where a model heard the voices in the sound (``turns`` in the
  sidecar), its turns count as well: when two people talk at once the transcript gives the
  words to one of them, and the time is still both's. Turns that follow the audio and not the
  lines (the phone's own) are the time by themselves. A line a person said somebody else said
  is that somebody's, and the model's turn heard then is not the time of the voice it heard.
- **Words** are those of the lines that are the person's, and **words a minute** are those
  words over that time: a speaking rate, pauses for breath included.
- **A turn** is a run of lines by one person, until somebody else has a line; its length is the
  speech in it.
- **Shares** are of all the speaking. Time two people spoke at once counts for each of them,
  so the speaking is more than the time there was speech, and the shares still come to a whole.
- **Not attributed** is speech no voice is known for: lines written while the model that tells
  voices apart heard nobody (or while no tile was marked, where the screen told the speakers
  apart), which have no speaker in the transcript (one made before that was so shows them as a
  voice of their own, counted here until somebody names it); lines no speaker turn covers; and
  voices heard that have no line of the transcript.
- **A room** (one tile of a recorded meeting with several people at it) is a row of its own,
  the sum of its people, who are listed under it. The tile's time on screen is the room's.
- **Not in the recording** is somebody the screen shows speaking and the recording didn't hear
  (``naming.missed``): a row with the tile's time and no speech.
- **Starting while somebody else speaks** (``talkOver``, from the places talkover.py finds that
  the transcript marks, Entry.talkover_events): how often the person started while somebody
  else was in the middle of speaking (a "yeah" or "mm-hmm" left out); of those, how often the
  other stopped and they went on (``took``), how often they stopped and the other went on
  (``stopped``), and how often they were louder than their own usual level (``louder``, of the
  times it could be measured, ``measured``); and how often somebody else started while they
  were speaking (``overThem``). Two voices of one person starting over each other is one person
  speaking on, and not counted.
"""

from __future__ import annotations

from bisect import bisect_right
from typing import Any

from . import naming, screenread, talkover, turns
from . import sessionfmt as fmt

PERSON, ROOM, MISSED, UNATTRIBUTED = "person", "room", "missed", "unattributed"
#: A pause of up to this long (ms) between two stretches of a person's speech is theirs, if
#: nobody else speaks in it. A second: longer than a breath or a moment's thought, shorter than
#: the pause at which a transcript starts a new line (1.5 s, engines/segmenter.py).
PAUSE_MS = 1000


def _merged(stretches: list, join: int = 0) -> list[tuple[int, int]]:
    """Stretches of time ``(start ms, end ms)`` in order, each moment once: those that touch or
    overlap, or lie no further apart than ``join``, become one."""
    out: list[list[int]] = []
    for start, end in sorted(stretches):
        if end <= start:
            continue
        if out and start <= out[-1][1] + join:
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([start, end])
    return [(start, end) for start, end in out]


def _length(stretches: list) -> int:
    return sum(end - start for start, end in stretches)


def _with_pauses(mine: list[tuple[int, int]], others: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """A person's speech with the pauses that are theirs: two of their stretches no more than
    ``PAUSE_MS`` apart are one, where none of ``others`` (everybody else's speech, in order and
    not overlapping) falls between them."""
    ends = [end for _, end in others]
    out: list[list[int]] = []
    for start, end in mine:
        if out and start - out[-1][1] <= PAUSE_MS:
            first = bisect_right(ends, out[-1][1])  # the first of the others still going after the pause begins
            if first == len(others) or others[first][0] >= start:
                out[-1][1] = max(out[-1][1], end)
                continue
        out.append([start, end])
    return [(start, end) for start, end in out]


def _at_once(sources: list[list[tuple[int, int]]]) -> int:
    """How long two or more of ``sources`` (each a list of stretches that don't overlap) go on
    at the same time."""
    events = sorted([(start, 1) for source in sources for start, _ in source] + [(end, -1) for source in sources for _, end in source])
    total, going, since = 0, 0, 0
    for at, change in events:
        if going >= 2:
            total += at - since
        going += change
        since = at
    return total


def _name_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def people(session: dict) -> tuple[dict[int, Any], dict[Any, dict]]:
    """The people of a session: for each voice the person it is, and each person as ``{"name",
    "named", "voices", "room"}``. Voices with one name are one person; a voice without a name
    is a person by itself, called "Speaker 2" as on the page. ``room`` is the name on the tile
    a voice of theirs shares with others, if one does."""
    raw = session.get("voices")
    rooms = {v["id"]: " ".join(v["room"].split()) for v in (raw if isinstance(raw, list) else [])
             if isinstance(v, dict) and type(v.get("id")) is int and isinstance(v.get("room"), str) and v["room"].strip()}
    person_of: dict[int, Any] = {}
    found: dict[Any, dict] = {}
    for i, v in enumerate(sorted(fmt.voices(session), key=lambda v: v["id"])):
        name = v.get("name")
        key = ("name", _name_key(name)) if name else ("voice", v["id"])
        person = found.setdefault(key, {"name": name or f"Speaker {i + 1}", "named": bool(name), "voices": [], "room": None})
        person["voices"].append(v["id"])
        if person["room"] is None:
            person["room"] = rooms.get(v["id"])
        person_of[v["id"]] = key
    return person_of, found


def _heard_for(rec: dict, lines: list[dict], heard: dict | None, tiles: list | None) -> list[int] | None:
    """For a transcript whose speakers were put onto its lines afterwards (by the turns a model
    heard, or by the marks on the screen): what was found for each line, a number for each
    voice or tile and -1 where there was nobody. It is worked out again as it was then, and is
    None where it can't be (the turns or the timeline are gone, or no longer fit the lines)."""
    source = rec.get("speakersFrom")
    if source == naming.SCREEN and tiles:
        try:
            made = screenread.speakers(tiles, lines)
        except (KeyError, IndexError, TypeError, ValueError):  # a sidecar that was edited by hand
            return None
        return made[1] if made is not None and len(made[0]) == len(lines) else None
    if isinstance(source, str) and heard and heard.get("model") == source:
        return turns.heard_lines(heard.get("turns"), lines)  # as talkover.py reads them too
    return None


def _recording(rec: dict, person_of: dict[int, Any], named: set[int], heard: dict | None, tiles: list | None,
               corrected: set[int] = frozenset()) -> dict:
    """The figures of one recording, before they are put together: for each person (by key, None
    for nobody) the time, the words, the turns and the longest; the voices whose lines are
    nobody's; and the recording's speech and the time more than one spoke. ``corrected`` are the
    lines a person said somebody else said: they are that person's whatever a model heard."""
    lines = rec.get("transcript") or []
    heard = heard if isinstance(heard, dict) else None
    voice_of = fmt.line_voices(rec)
    stored = fmt.speaker_turns(rec)
    # One turn for every line, the line's own: a transcript the desktop made speaker by speaker.
    aligned = bool(lines) and fmt.own_turns(rec) is not None
    words, spans, _ = turns.words_of(lines)
    said = [[(start, end) for _, start, end in words[first:last]] for first, last in spans]
    who = _heard_for(rec, lines, heard, tiles) if aligned else None
    keys: list[Any] = []
    unheard: set[int] = set()
    for i, voice in enumerate(voice_of):
        if voice is not None and who is not None and who[i] < 0 and voice not in named and i not in corrected:
            unheard.add(voice)  # written while nobody was heard, and nobody has said who it is
            keys.append(None)
        else:
            keys.append(person_of.get(voice))
    count: dict[Any, int] = {}
    for key, seg in zip(keys, lines):
        count[key] = count.get(key, 0) + len(seg["t"].split())
    if aligned or not stored:
        pieces = list(zip(keys, said))
    else:
        # The turns follow the audio, not the lines: they are the time, and the lines no turn covers are nobody's.
        timed = [(s, person_of.get(v), [(s, e)]) for s, e, v in stored if e > s] + [(seg["s"], None, said[i]) for i, seg in enumerate(lines) if keys[i] is None]
        pieces = [(key, stretches) for _, key, stretches in sorted(timed, key=lambda piece: piece[0])]
    # Who speaks when: each person's stretches (None: nobody's), and the turns, the pieces of
    # one person that follow each other being one.
    speech: dict[Any, list] = {}
    runs: list[tuple[Any, list]] = []
    for key, stretches in pieces:
        speech.setdefault(key, []).extend(stretches)
        if not runs or runs[-1][0] != key:
            runs.append((key, []))
        runs[-1][1].extend(stretches)
    # What a model heard in the sound, for the voices that have lines; a voice it heard that has
    # none is somebody speaking all the same, each a source of its own.
    if who is not None and heard and rec.get("speakersFrom") == heard.get("model"):
        owner = turns.heard_as(who, [None if i in corrected else key for i, key in enumerate(keys)])  # as talkover.py has them
        # A line a person gave to somebody else is not the time of the voice the model heard then.
        given: dict[int, list] = {}
        for i in corrected:
            if i < len(who) and who[i] >= 0 and keys[i] != owner.get(who[i]):
                given.setdefault(who[i], []).append((lines[i]["s"], lines[i]["e"]))
        for s, e, number in fmt.speaker_turns({"speakers": heard.get("turns")}):
            speech.setdefault(owner.get(number, ("heard", number)), []).extend(turns.without((s, e), given.get(number, [])))
    speech = {key: _merged(stretches, turns.JOIN_MS) for key, stretches in speech.items()}
    # Everybody else's speech, for each: a pause is the speaker's only while nobody else speaks.
    others = {key: _merged([stretch for other, stretches in speech.items() if other != key for stretch in stretches]) for key in speech}
    spoken = {key: _with_pauses(stretches, others[key]) for key, stretches in speech.items() if stretches}
    took: dict[Any, int] = {}
    longest: dict[Any, int] = {}
    for key, stretches in runs:
        if key is not None:
            took[key] = took.get(key, 0) + 1
            longest[key] = max(longest.get(key, 0), _length(_with_pauses(_merged(stretches, turns.JOIN_MS), others[key])))
    people_ms = {key: _length(stretches) for key, stretches in spoken.items() if key is not None and key[0] != "heard"}
    return {
        "ms": people_ms, "words": count, "turns": took, "longest": longest, "unheard": unheard,
        "nobodyMs": sum(_length(stretches) for key, stretches in spoken.items() if key is None or key[0] == "heard"),
        "speechMs": _length(_merged([stretch for stretches in spoken.values() for stretch in stretches])),
        "overlapMs": _at_once(list(spoken.values())),
    }


def _tiles(screen: dict) -> dict[str, tuple[str, int]]:
    """A recording's tiles by name: how long each was marked as speaking. As measured against
    the speaker turns where it was (the figures the page shows), else straight off the timeline."""
    measured = screen.get("measured")
    tiles = measured.get("tiles") if isinstance(measured, dict) and isinstance(measured.get("tiles"), list) else None
    if tiles is None:
        tiles = [{"name": t.get("name"), "markedMs": sum(e - s for s, e, _ in fmt.speaker_turns({"speakers": t.get("marked")}))}
                 for t in screen.get("tiles") or [] if isinstance(t, dict)]
    out: dict[str, tuple[str, int]] = {}
    for tile in tiles:
        name = naming.clean_name(tile.get("name")) if isinstance(tile, dict) else ""
        if name and isinstance(tile.get("markedMs"), (int, float)) and not isinstance(tile.get("markedMs"), bool):
            out[_name_key(name)] = (name, out.get(_name_key(name), (name, 0))[1] + int(tile["markedMs"]))
    return out


TALK_OVER = ("started", "took", "stopped", "louder", "measured", "overThem")


def _talk_over(found: dict[str, list[dict]], person_of: dict[int, Any]) -> tuple[dict[Any, dict[str, int]], int, int]:
    """For each person, how often they started while somebody else was speaking and what came
    of it, and how often somebody else started while they were (``TALK_OVER``); with how many
    such places there are in all, and at how many of them the level could be measured."""
    out: dict[Any, dict[str, int]] = {}
    count = measured = 0
    for events in found.values():
        for event in events:
            by, over = person_of.get(event["by"]), person_of.get(event["over"])
            if by is None or over is None or by == over:
                continue  # a voice that is no longer the session's, or one person heard as two voices
            count += 1
            mine = out.setdefault(by, dict.fromkeys(TALK_OVER, 0))
            mine["started"] += 1
            mine["took"] += event["outcome"] == "took"
            mine["stopped"] += event["outcome"] == "tried"
            loud = talkover.louder(event)
            if loud is not None:
                measured += 1
                mine["measured"] += 1
                mine["louder"] += loud
            out.setdefault(over, dict.fromkeys(TALK_OVER, 0))["overThem"] += 1
    return out, count, measured


def _row(kind: str, name: str | None, voices: list[int], ms: int = 0, words: int = 0, took: int | None = None, longest: int | None = None,
         marked: int | None = None) -> dict:
    return {"kind": kind, "name": name, "voices": sorted(voices), "speechMs": ms, "share": 0.0, "words": words, "wordShare": 0.0,
            "wordsPerMinute": round(words * 60_000 / ms, 1) if ms else None, "turns": took, "longestTurnMs": longest, "markedMs": marked}


def session_statistics(session: dict, durations: dict[str, int] | None = None, heard: dict[str, dict] | None = None,
                       screens: dict[str, dict] | None = None, corrected: dict[str, set[int]] | None = None,
                       talk_over: dict[str, list[dict]] | None = None) -> dict:
    """The figures of a session (see the module's own description of each)::

        {"rows": [{"kind": "person", "name": "Ada Lovelace", "named": True, "voices": [1000], "speechMs": 600000, "share": 0.41,
                   "words": 1600, "wordShare": 0.43, "wordsPerMinute": 160.0, "turns": 48, "longestTurnMs": 70000, "markedMs": 500000},
                  {"kind": "room", "name": "Grace Hopper", ..., "people": [{"kind": "person", ...}, ...]},
                  {"kind": "missed", "name": "Alan Turing", "voices": [], "speechMs": 0, ..., "markedMs": 224000, "silentMs": 216000},
                  {"kind": "unattributed", "name": None, "voices": [1003], "shownAs": ["Speaker 4"], ...}],
         "totals": {"lengthMs", "speechMs", "silenceMs", "overlapMs", "spokenMs", "words"},
         "onScreen": True, "talkOver": {"places": 31, "measured": 20, "louderDb": 6.0}}

    Most speech first, a room's people under it; then whom the recording didn't hear, then what
    is nobody's. ``rows`` is empty for a session with no speakers told apart. ``spokenMs`` is all
    the speaking, each person's time added up: what the shares are shares of. ``onScreen`` says
    a recording's screen was read, so ``markedMs`` means something: the time the person's tile
    (their room's; else the one with their name; else the one the screen's evidence puts the
    voice at) was marked as speaking, None where they have no tile.

    ``durations`` gives each recording's length (else its ``durationMs``), ``heard`` the turns
    a model heard in each recording's sound (``Entry.audio_turns``), ``screens`` for each
    recording with a picture ``{"tiles": the timeline read off it, "measured": the screen's
    evidence about its voices}``, and ``corrected`` for each recording the lines a person said
    somebody else said (``Entry.corrected_lines``).

    ``talk_over`` gives, for each recording with speakers told apart, the places where somebody
    started while somebody else was speaking (``Entry.talkover_events``): each person's row then
    has ``talkOver``, ``{"started", "took", "stopped", "louder", "measured", "overThem"}``, and
    the session's ``talkOver`` says how many places there are, at how many the level could be
    measured, and how far above their usual a person is louder (``louderDb``). Without it,
    neither is there.
    """
    recs = [r for r in session.get("recordings", []) if isinstance(r, dict)]
    person_of, found = people(session)
    named = {v["id"] for v in fmt.voices(session) if "name" in v}
    labels = fmt.voice_names(session)
    screens = {rid: screen for rid, screen in (screens or {}).items() if isinstance(screen, dict)}
    ms: dict[Any, int] = {}
    words: dict[Any, int] = {}
    took: dict[Any, int] = {}
    longest: dict[Any, int] = {}
    unheard: set[int] = set()
    totals = {"lengthMs": 0, "speechMs": 0, "silenceMs": 0, "overlapMs": 0, "spokenMs": 0, "words": 0}
    nobody_ms = 0
    for rec in recs:
        rid = rec.get("id")
        screen = screens.get(rid) or {}
        one = _recording(rec, person_of, named, (heard or {}).get(rid), screen.get("tiles") if isinstance(screen.get("tiles"), list) else None,
                         (corrected or {}).get(rid) or frozenset())
        for total, part in ((ms, one["ms"]), (words, one["words"]), (took, one["turns"])):
            for key, value in part.items():
                total[key] = total.get(key, 0) + value
        for key, value in one["longest"].items():
            longest[key] = max(longest.get(key, 0), value)
        unheard |= one["unheard"]
        nobody_ms += one["nobodyMs"]
        length = int((durations or {}).get(rid) or rec.get("durationMs") or 0)
        totals["lengthMs"] += length
        totals["speechMs"] += one["speechMs"]
        totals["silenceMs"] += max(length - one["speechMs"], 0)
        totals["overlapMs"] += one["overlapMs"]

    # Each person's tile: their room's; else the one with their name; else the one the screen's
    # evidence puts their voice at.
    marked: dict[str, tuple[str, int]] = {}
    claimed: dict[int, str] = {}
    absent: dict[str | None, dict] = {}
    for screen in screens.values():
        for key, (name, time) in _tiles(screen).items():
            marked[key] = (name, marked.get(key, (name, 0))[1] + time)
        measured = screen.get("measured") if isinstance(screen.get("measured"), dict) else {}
        for voice, claims in naming.screen_claims(measured).items():
            if voice.isdigit() and claims:
                claimed.setdefault(int(voice), _name_key(claims[0]["name"]))
        for gone in naming.missed(measured):
            entry = absent.setdefault(_name_key(gone["name"]) if gone["name"] else None, {"name": gone["name"], "markedMs": 0, "silentMs": 0})
            entry["markedMs"] += gone["markedMs"]
            entry["silentMs"] += gone["silentMs"]

    def tile_of(person: dict) -> str | None:
        if person["room"]:
            return _name_key(person["room"])
        if person["named"] and _name_key(person["name"]) in marked:
            return _name_key(person["name"])
        return next((claimed[voice] for voice in person["voices"] if voice in claimed), None)

    over, places, measured = _talk_over(talk_over, person_of) if talk_over is not None else ({}, 0, 0)
    rows: list[dict] = []
    in_room: dict[str, list[dict]] = {}
    taken: set[str] = set()
    for key, person in found.items():
        if not ms.get(key) and not words.get(key):
            continue  # no line of the transcript is theirs
        tile = tile_of(person)
        row = _row(PERSON, person["name"], person["voices"], ms.get(key, 0), words.get(key, 0), took.get(key, 0), longest.get(key, 0),
                   marked[tile][1] if tile in marked else None)
        row["named"] = person["named"]
        if talk_over is not None:
            row["talkOver"] = over.get(key, dict.fromkeys(TALK_OVER, 0))
        if tile is not None:
            taken.add(tile)
        if person["room"]:
            in_room.setdefault(_name_key(person["room"]), []).append(row)
            row["room"] = person["room"]
        else:
            rows.append(row)
    for key, members in in_room.items():
        if len(members) < 2:
            rows += members  # the people of that tile are one person by now: no room to list
            continue
        members.sort(key=lambda row: (-row["speechMs"], row["name"]))
        for member in members:
            member["markedMs"] = None  # the tile's time is the room's
        room = _row(ROOM, members[0]["room"], [voice for member in members for voice in member["voices"]], sum(m["speechMs"] for m in members),
                    sum(m["words"] for m in members), sum(m["turns"] for m in members), max(m["longestTurnMs"] for m in members),
                    marked[key][1] if key in marked else None)
        room["people"] = members
        if talk_over is not None:
            room["talkOver"] = {what: sum(m["talkOver"][what] for m in members) for what in TALK_OVER}
        rows.append(room)
    rows.sort(key=lambda row: (-row["speechMs"], row["name"]))
    if rows:
        for key, gone in absent.items():
            if key not in taken:
                row = _row(MISSED, gone["name"], [], marked=gone["markedMs"])
                row["silentMs"] = gone["silentMs"]
                rows.append(row)
        if nobody_ms or words.get(None):
            row = _row(UNATTRIBUTED, None, sorted(unheard), nobody_ms, words.get(None, 0))
            row["shownAs"] = [labels[voice] for voice in sorted(unheard) if voice in labels]
            rows.append(row)
    totals["spokenMs"] = sum(ms.values()) + nobody_ms
    totals["words"] = sum(words.values())
    for row in rows:
        for one in [row] + row.get("people", []):
            one["share"] = round(one["speechMs"] / totals["spokenMs"], 4) if totals["spokenMs"] else 0.0
            one["wordShare"] = round(one["words"] / totals["words"], 4) if totals["words"] else 0.0
    found = {"rows": rows, "totals": totals, "onScreen": bool(marked)}
    if talk_over is not None:
        found["talkOver"] = {"places": places, "measured": measured, "louderDb": talkover.RULES.louder_db}
    return found
