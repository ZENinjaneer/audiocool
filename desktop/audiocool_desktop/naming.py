"""Who is who: the name of each voice of a session, where it came from and how sure it is.

A voice (``{"id": 1000}`` in the session's ``voices``) can get a name from several sources:

    you         a name given in the web UI, or a suggestion accepted there
    phone       a name the phone has for the voice (given in the app)
    microphone  the voice is on the microphone of the person recording a meeting, and not in
                the meeting's sound: it is that person (channels.py)
    voiceprint  the voice sounds like a person in the voice library (people.py)
    screen      a meeting app marked the tile with that name while the voice spoke (screenread.py)
    context     the name was said aloud around the voice's turns

The first two are a person's word and are simply taken, the desktop's before the phone's. The
others are machines: each leaves its measurements in the sidecar (``names.evidence``, by
recording and source), and this module turns them into claims, "this voice is Ada Lovelace",
clear or not.

The microphone is the strongest of them. A meeting app never sends anybody their own voice, so a
voice that is on the microphone and not in the meeting's sound is the person recording, or
somebody at their microphone with them; the name is the one set for that person in Settings
("Your name"), or ``RECORDER_LABEL`` when none is. When the microphone is clear, its name is
applied whatever the other sources say (one that names somebody else is shown as disagreeing).
When it isn't, it holds the others back from naming the voice somebody else, as they hold each
other back.

The voiceprint and the screen are peers: the screen is direct evidence about this meeting, a
print is evidence from an earlier one. A name is applied by itself when one of them is clear
about it and the other agrees or has nothing to say. When they name different people, neither
name is applied and the page shows both. What was said aloud only ever suggests. Everything
not applied is a suggestion, for a person to accept or reject.

A wrong name is worse than no name, so every rule leans towards leaving a voice "Speaker 2".

The sidecar's ``names``::

    "names": {
      "given":    {"1000": {"name": "Ada Lovelace", "at": 1790000000000, "person": "p4f2…", "from": "screen"}},
      "rejected": {"1001": ["Grace Hopper"]},
      "evidence": {"<recording id>": {"microphone": {...}, "voiceprint": {...}, "screen": {...}, "context": {...}}}
    }

``given`` holds what a person said in the web UI (``from``: the source of a suggestion that was
accepted; ``person``: the person of the voice library it is; ``phoneName``: what the phone called
the voice then, see ``library.py``). ``rejected`` holds the names a person said a voice is not.
"""

from __future__ import annotations

import copy
import math
import re
from typing import Any

YOU, PHONE, MICROPHONE, VOICEPRINT, SCREEN, CONTEXT = "you", "phone", "microphone", "voiceprint", "screen", "context"
#: A name given through the agents' tools is a name you gave all the same (``given``), marked
#: ``"by": "agent"``: an agent's word that a voice is a person of the voice library doesn't keep
#: that person's picture.
AGENT = "agent"
#: The machine sources, in the order they are listed: the most trusted first.
MACHINES = (MICROPHONE, VOICEPRINT, SCREEN, CONTEXT)
#: The two that can apply a name by themselves, and do so together when they agree.
PEERS = (VOICEPRINT, SCREEN)
NAME_MAX = 120
#: What the person recording a meeting is called where no name is set for them (Settings, "Your name").
RECORDER_LABEL = "You"

# -- the microphone -----------------------------------------------------------------------------
# What is measured (channels.py) is physical: a moment is the microphone's when the microphone is
# much louder than the meeting's sound, each against its own background. The doubt is not about
# a moment but about a voice: the speaker turns can put a little of somebody else into it, and
# somebody else can be at the microphone too.
#: A voice is judged on the speech it had to itself in which something is heard. With less than
#: this, the microphone says nothing about it.
MIC_MIN_MS = 3_000
#: The share of that speech that was the microphone's, from which the voice is suggested to be
#: the person recording...
MIC_SUGGEST = 0.5
#: ...and said to be, given MIC_STRONG_MS of it and no other voice at the microphone.
MIC_STRONG = 0.8
MIC_STRONG_MS = 10_000
#: Another voice is at the microphone too when this much of its own speech is the microphone's
#: (and MIC_SUGGEST of it): then the microphone can't say which of them records.
MIC_ROOM_MS = 10_000

# -- voiceprints ----------------------------------------------------------------------------------
# The rule leans towards not naming: a voice is judged on 30 s or more of its own speech, has to
# be alike taken together and piece by piece, and clearly ahead of the next person. A voice
# that isn't remembered can come out somewhat alike to somebody who is, taken together, while
# none of its pieces is. The rule was measured on AMI's reference turns, by its microphones and
# through simulated phones, calls and rooms (docs/evaluation/voices.md, "A voice heard another
# way"), and by the band each voice was heard in, with ways of sounding ("Voices that sound
# different"); not on the app's own diarized voices.
#: A voice is judged only on this much of its own speech, pooled: single short turns are not.
PRINT_MIN_SECONDS = 30.0
#: Cosine similarity to a person's stored print, of the voice's speech taken together, from
#: which the name is applied...
PRINT_STRONG = 0.70
#: ...if it also leads the next person by this much...
PRINT_MARGIN = 0.10
#: ...and the voice's speech is that person's piece by piece as well: more than PRINT_PIECES of
#: its ten-second pieces (people.PIECE_S) are each this alike.
PRINT_PIECE = 0.60
PRINT_PIECES = 0.5
#: From here up to that the name is only suggested.
PRINT_SUGGEST = 0.50
#: The bands a voice is heard in (people.py, ``heard_in``): "narrow" through a telephone's band,
#: "wide" for anything else. A person's voice is kept as profiles (people.py), each of one band,
#: and a voice is set against the profiles of its own band where the person has one.
WIDE, NARROW = "wide", "narrow"
BANDS = (WIDE, NARROW)
#: The values (PRINT_STRONG, PRINT_MARGIN, PRINT_PIECE) a voice is named by against a profile of
#: its own band. In the wide band today's: within it a print hardly moves, and on the voice-quality
#: study's open data (AMI) they named 94 to 100 % of voices and nobody wrongly. In the narrow band
#: different people are more alike, and today's named unknown voices there (27 judgements of
#: 3,336 in the re-measure with profiles: seven voices of one pair of people, and one person of
#: another group taken for somebody else three times). These, set on one half of the people and
#: on all of them, named none of the other half's (today's named those 3); the values the other
#: half set named 19 on the first, and today's those 24 (docs/evaluation/voices.md, "Voices that
#: sound different").
PRINT_WITHIN = {WIDE: (PRINT_STRONG, PRINT_MARGIN, PRINT_PIECE), NARROW: (0.775, 0.10, 0.675)}
#: A voice set against a profile of the other band (the person was never remembered in its
#: band) is never named by its print: it is only suggested, and only when it passes these values,
#: by the voice's band and the profile's, and never below PRINT_SUGGEST. They are the stricter of
#: the values the voice-quality study's two halves chose for each part across the band
#: (docs/evaluation/voices.md, "A voice heard another way"): a suggestion confirmed keeps the voice
#: as the person's profile in that band, which names from then on (people.People._profile_for), so
#: it is kept to what the study would have trusted.
PRINT_ACROSS = {(NARROW, WIDE): (0.55, 0.10, 0.55), (WIDE, NARROW): (0.50, 0.25, 0.425)}
#: A guard near the line between the bands, off (None) as the desktop ships: a voice is judged by
#: the band measured on its speech. Set to a window of that measure (people.py, ``heard_in``:
#: ``hfDb``), such as (-48.0, -37.0), a voice measured in it, or set against a profile all of whose
#: speech was, would name nobody by its print (``"near"``: its band may be the other one), and
#: across the band would be suggested only on what a name within either band needs. The
#: voice-quality study's prints read in the wrong band all lay between -46.6 and -38.4 dB; on its
#: open data that window cost names of voices on a phone line and kept no wrong name from being
#: given (docs/evaluation/voices.md, "Voices that sound different"), so it is off. Off, it is off
#: for voices and profiles alike, and evidence kept with the mark is judged as if it had none.
PRINT_NEAR_DB: tuple[float, float] | None = None
#: How the page says a band: where a voice was heard, and how a person is known.
BAND_HEARD = {WIDE: "a meeting's sound", NARROW: "a phone line"}
BAND_KNOWN = {WIDE: "in a meeting", NARROW: "on a phone line"}

# -- the screen ---------------------------------------------------------------------------------
#: A voice is judged on the speech it had to itself (nobody else speaking) while some tile was
#: marked. With less than this, the screen says nothing about it.
SCREEN_MIN_MS = 10_000
#: The share of that speech that fell while one name's tile was marked, from which the name is
#: suggested...
SCREEN_SUGGEST = 0.50
#: ...and applied, given SCREEN_STRONG_MS of it and no other voice at the same tile.
SCREEN_STRONG = 0.80
SCREEN_STRONG_MS = 30_000
#: A tile is a room when two or more voices each have this much of their own speech at it:
#: real speech, not a few stray seconds. (As little as the screen judges a voice on at all.)
SCREEN_ROOM_MS = SCREEN_MIN_MS
#: Two voices at one tile that spoke at the same time for no longer than this (and no more than
#: this share of the smaller one's speech) never really did: they may be one person heard as two.
SCREEN_AT_ONCE_MS = 2_000
SCREEN_AT_ONCE = 0.02
#: A participant whose tile was marked as speaking this long with no speech in the recording
#: (and for at least half the time it was marked) is somebody the recording didn't hear.
MISSED_MS = 20_000
MISSED_SHARE = 0.5

# -- names said aloud ---------------------------------------------------------------------------
#: A name said about a voice at least this often is suggested; never applied.
CONTEXT_SUGGEST = 2


def clean_name(value: Any) -> str:
    """A name as it is kept: on one line, without spaces around it. Empty if it isn't one."""
    if not isinstance(value, str):
        return ""
    return " ".join("".join(ch for ch in value if ch.isprintable()).split())[:NAME_MAX]


def same_name(a: str | None, b: str | None) -> bool:
    """Whether two names are one person's: letter case and spacing don't count."""
    return bool(a) and bool(b) and _key(a) == _key(b)


def _key(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip().casefold()


def section(sidecar: dict) -> dict:
    """The sidecar's ``names``, well formed (empty parts for what is missing or damaged)."""
    raw = sidecar.get("names")
    raw = raw if isinstance(raw, dict) else {}
    given = {}
    for voice, entry in (raw.get("given") if isinstance(raw.get("given"), dict) else {}).items():
        if _voice_key(voice) and isinstance(entry, dict) and clean_name(entry.get("name")):
            given[voice] = entry
    rejected = {}
    for voice, names in (raw.get("rejected") if isinstance(raw.get("rejected"), dict) else {}).items():
        kept = [clean_name(n) for n in names if clean_name(n)] if isinstance(names, list) else []
        if _voice_key(voice) and kept:
            rejected[voice] = kept
    evidence = {}
    for rec_id, sources in (raw.get("evidence") if isinstance(raw.get("evidence"), dict) else {}).items():
        if isinstance(sources, dict):
            evidence[rec_id] = {source: found for source, found in sources.items() if source in MACHINES and isinstance(found, dict)}
    return {"given": given, "rejected": rejected, "evidence": evidence}


def _voice_key(voice: Any) -> bool:
    return isinstance(voice, str) and voice.isascii() and voice.isdigit() and len(voice) <= 10


def clean(raw: Any) -> dict | None:
    """``names`` read from a sidecar on disk, keeping its well-formed parts; None if nothing is left."""
    kept = section({"names": raw})
    return kept if any(kept.values()) else None


def settled(sidecar: dict, resolved: dict[int, dict], now: int, recorder: str | None = None) -> bool:
    """Makes a meeting's names its own, as they are (``resolved``: each voice's, as resolve gives
    them, for the meeting as it is now), for a meeting that goes to a library that isn't the one
    whose voice library named it (into a team's, or out of one: sharing.py): no name given stays
    linked to a person of a voice library (``person``), a name given through a share is a name
    given like any other, each name a voiceprint gave is kept as a name given, from the voiceprint,
    and what matching against the voice library found (``voiceprint`` evidence, which names the
    people it was set against) goes. The other sources' evidence stays: it is the meeting's own.
    ``recorder``, where given, is what the voice on the microphone is called where the microphone's
    evidence names nobody (it would else be RECORDER_LABEL, "you" to whoever opens it). Changes
    the sidecar in place; whether it changed."""
    names = sidecar.get("names")
    if not isinstance(names, dict):
        return False
    changed = False
    given = names.get("given") if isinstance(names.get("given"), dict) else None
    for entry in given.values() if given is not None else ():
        if not isinstance(entry, dict):
            continue
        for key in ("person", "via", "was"):
            if key in entry:
                del entry[key]
                changed = True
    for voice, found in resolved.items():
        source = str(found.get("source") or "")
        if found.get("name") and source != YOU and VOICEPRINT in source.split("+"):
            if given is None:
                given = names["given"] = {}
            given[str(voice)] = {"name": found["name"], "at": now, "from": VOICEPRINT}
            changed = True
    evidence = names.get("evidence")
    for sources in evidence.values() if isinstance(evidence, dict) else ():
        if isinstance(sources, dict):
            if sources.pop(VOICEPRINT, None) is not None:
                changed = True
            mic = sources.get(MICROPHONE)
            if recorder and isinstance(mic, dict) and not clean_name(mic.get("name")):
                mic["name"] = recorder
                changed = True
    for part in [part for part, found in list(names.items()) if isinstance(found, dict) and not found]:
        del names[part]
    if isinstance(evidence, dict):
        for rec_id in [rec_id for rec_id, sources in evidence.items() if isinstance(sources, dict) and not sources]:
            del evidence[rec_id]
        if not evidence:
            names.pop("evidence", None)
    if not names:
        del sidecar["names"]
    return changed


# ---------------------------------------------------------------------------------------------
# Claims: what each machine source says, from its measurements


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value else None


def microphone_claims(found: dict) -> dict[str, list[dict]]:
    """What the microphone says (channels.py): a voice whose speech is on the microphone of the
    person recording a meeting, and not in the meeting's sound, is that person, called by the
    name set for them (``name``) or ``RECORDER_LABEL``. It is clear about a voice of which
    ``MIC_STRONG`` of what it said alone was the microphone's, if nobody else is at the
    microphone: another voice with real speech there (``MIC_ROOM_MS``) makes it a suggestion,
    for each of them, as it does for a voice that is often in the meeting's sound too."""
    named = clean_name(found.get("name"))
    name = named or RECORDER_LABEL
    voices = found.get("voices")
    top: dict[str, tuple[float, float]] = {}
    for voice, v in (voices.items() if isinstance(voices, dict) else ()):
        heard, mic = (_number(v.get(key)) if isinstance(v, dict) else None for key in ("heardMs", "micMs"))
        if heard is None or mic is None or heard < MIC_MIN_MS or mic < MIC_SUGGEST * heard:
            continue
        top[voice] = (mic, heard)
    at_mic = [voice for voice, (mic, _) in top.items() if mic >= MIC_ROOM_MS]
    out: dict[str, list[dict]] = {}
    for voice, (mic, heard) in top.items():
        share = min(mic / heard, 1.0)
        others = [other for other in at_mic if other != voice]
        clear = share >= MIC_STRONG and mic >= MIC_STRONG_MS
        why = (f"{round(share * 100)}% of what this voice said alone ({_duration(mic)} of {_duration(heard)}) was on the microphone of the "
               f"person recording, and not in the meeting's sound.")
        if not named:
            why += f" No name is set for that person (Settings, Your name), so the voice is called {RECORDER_LABEL}."
        claim = {"source": MICROPHONE, "name": name, "strong": clear and not others, "confidence": round(share, 3), "why": why}
        if others:
            claim["note"] = (f"{'Another voice is' if len(others) == 1 else f'{len(others)} other voices are'} on the microphone alone as well: "
                             f"somebody was at it with the person recording, or one person is heard as several voices.")
        elif share < MIC_STRONG:
            claim["note"] = "Much of what it said is in the meeting's sound as well: it may be more than one person's speech."
        elif not clear:
            claim["note"] = "Too little of what it said is on the microphone to be sure."
        out[voice] = [claim]
    return out


def print_values(band: Any, against: Any) -> tuple[float, float, float, bool]:
    """The values a voice heard in ``band`` is judged by against a person's profile of
    ``against`` (the threshold, the lead, the pieces' threshold), and whether a name may be applied
    by them: within a band ``PRINT_WITHIN``'s; across it ``PRINT_ACROSS``'s, which only suggest.
    Evidence that says no band (kept before bands were measured) is judged as it always was."""
    if band not in BANDS or against not in BANDS:
        return PRINT_STRONG, PRINT_MARGIN, PRINT_PIECE, True
    if band == against:
        return (*PRINT_WITHIN[band], True)
    return (*PRINT_ACROSS[(band, against)], False)


def voiceprint_claims(found: dict) -> dict[str, list[dict]]:
    """What matching against the voice library says: for each voice, the person whose stored
    print it is most like, if it is like enough (see the PRINT_ thresholds). The name is applied
    only when the voice is that person's taken together, clearly ahead of anybody else, and
    piece by piece as well, and the person's voice is known in the band the voice was heard in
    (``print_values``), ahead of the next person known in that band and of nobody known only in
    the other one like enough to be suggested across it; evidence kept before the pieces were
    compared can only suggest, and so can a way of sounding heard in one meeting only
    (``"once"``). A voice set against a profile
    of the other band is suggested when it passes the values across the band (``"across":
    true``, with the voice's ``band`` and the profile's, ``against``). Only where PRINT_NEAR_DB is
    set (it is off) does a voice, or a profile, whose band was measured near the line between the
    two (``"near"``) only suggest too; and so does every voice of a recording to be matched again
    (``"again"``)."""
    out: dict[str, list[dict]] = {}
    voices = found.get("voices")
    # Somebody's voice changed in the library since this recording was matched (a print deleted,
    # a way forgotten: App.voice_taken_from), and it is to be matched again: what is left only
    # suggests until then.
    held = found.get("again") is True
    for voice, v in (voices.items() if isinstance(voices, dict) else ()):
        matches = [m for m in v.get("matches", []) if isinstance(m, dict) and clean_name(m.get("name")) and _number(m.get("score")) is not None] \
            if isinstance(v, dict) and isinstance(v.get("matches"), list) else []
        seconds = _number(v.get("seconds")) if isinstance(v, dict) else None
        if not matches or seconds is None or seconds < PRINT_MIN_SECONDS:
            continue
        matches.sort(key=lambda m: -m["score"])
        best, score = matches[0], float(matches[0]["score"])
        band, against = v.get("band"), best.get("against")
        strong_at, margin, piece_at, may_apply = print_values(band, against)
        # Within its band a voice must lead the next person set against a way of that band:
        # somebody known only in the other band is scored across it, lower by nature, so a lead
        # over them says little. Such a person like enough to be suggested across the band keeps
        # the name from being applied (``rival``). Across the band, the next person whoever.
        others = [m for m in matches[1:] if not may_apply or band not in BANDS or m.get("against") == against]
        second = others[0] if others else None
        runner_up = float(second["score"]) if second is not None else None
        rival = next((m for m in matches[1:] if may_apply and band in BANDS and m.get("against") in BANDS and m["against"] != band
                      and float(m["score"]) >= max(PRINT_ACROSS[(band, m["against"])][0], PRINT_SUGGEST)), None)
        # Of a band measured near the line, the voice's or the profile's, either may be the other
        # (PRINT_NEAR_DB, while it is on).
        voice_near = PRINT_NEAR_DB is not None and band in BANDS and v.get("near") is True
        near_line = voice_near or (PRINT_NEAR_DB is not None and band in BANDS and best.get("near") is True)
        if not may_apply and near_line:
            # Across a line measured near, the two may be of one band after all: as strict as within either.
            strong_at, margin, piece_at = (max(values) for values in zip((strong_at, margin, piece_at), PRINT_WITHIN[band], PRINT_WITHIN[against]))
        if score < (PRINT_SUGGEST if may_apply else max(strong_at, PRINT_SUGGEST)):
            continue
        lead = runner_up is None or round(score - runner_up, 6) >= margin
        pieces = [float(x) for x in best["pieces"] if _number(x) is not None] if isinstance(best.get("pieces"), list) else []
        alike = sum(1 for x in pieces if x >= piece_at)
        steady = bool(pieces) and alike > PRINT_PIECES * len(pieces)
        if not may_apply and not (lead and steady):
            continue
        near = may_apply and near_line
        # A way of sounding heard in one meeting only may be somebody else's speech in it.
        once = may_apply and best.get("once") is True
        strong = may_apply and not held and not near and not once and rival is None and score >= strong_at and lead and steady
        name = clean_name(best["name"])
        if may_apply:
            why = f"Sounds like {name}'s stored voice: {score:.2f} alike over {_duration(seconds * 1000)} of speech"
        else:
            why = f"Sounds like {name}'s voice as it is known {BAND_KNOWN[against]}: {score:.2f} alike over {_duration(seconds * 1000)} of speech"
        why += f" (the next closest person, {clean_name(matches[1]['name'])}, {float(matches[1]['score']):.2f})." if len(matches) > 1 else "."
        note = None
        if not may_apply:
            note = (f"This voice came through {BAND_HEARD[band]}, and {name} is known only {BAND_KNOWN[against]}: "
                    f"a voice heard another way is only suggested.")
        elif held and score >= strong_at:
            note = ("The voice library has changed since this recording's voices were matched: it is only suggested until "
                    "they are matched again.")
        elif near and score >= strong_at and lead and steady:
            note = ("This voice's sound is near the line between a phone line's and a meeting's, so it may have come the other way: "
                    "it is only suggested." if voice_near else
                    f"{name}'s voice is known {BAND_KNOWN[against]} only from sound near the line between a phone line's and a "
                    f"meeting's, so it may have come the other way: it is only suggested.")
        elif once and score >= strong_at and lead and steady:
            note = (f"It is like the way {name} sounded in one other meeting, unlike how {name} sounds elsewhere: a way of sounding "
                    f"heard in one meeting is only suggested, until a voice of another meeting that sounds like it is remembered.")
        elif rival is not None and score >= strong_at and lead and steady:
            note = (f"It is like {clean_name(rival['name'])}'s voice as it is known {BAND_KNOWN[rival['against']]} too "
                    f"({float(rival['score']):.2f}), and a voice heard another way can't be told apart from that: it is only suggested.")
        elif score >= strong_at and not lead:
            note = f"Too close to {clean_name(second['name'])} to tell them apart by voice."
        elif score >= strong_at and not pieces:
            note = "Matched before voices were compared piece by piece: have the voices matched again for the name to be applied."
        elif score >= strong_at and not steady:
            note = (f"Piece by piece it is less sure: {alike} of {len(pieces)} ten-second pieces of this voice are {piece_at:.2f} "
                    f"or more alike on their own, and most would have to be.")
        claim = {"source": VOICEPRINT, "name": name, "strong": strong, "confidence": round(min(max(score, 0.0), 1.0), 3), "why": why}
        if isinstance(best.get("person"), str):
            claim["person"] = best["person"]
        if note:
            claim["note"] = note
        if not may_apply:
            claim.update(across=True, band=band, against=against)
        out.setdefault(voice, []).append(claim)
    return out


def screen_claims(found: dict) -> dict[str, list[dict]]:
    """What the screen says: for each voice, the name on the tile that was marked as speaking
    for most of the speech the voice had to itself.

    One tile can be a room: several people under one name. The screen marks the tile, the sound
    tells the people in it apart. So when two or more voices each have real speech at one tile,
    the tile is a room and they are its voices (``room``, all of them): the screen doesn't say
    any of them is the person named on the tile, and its claim is a question for a person to
    answer, not a name to apply. ``sameSpeaker`` says the voices never speak at once and each is
    clearly at the tile: they may then be one person heard as two voices.
    """
    voices = found.get("voices")
    voices = voices if isinstance(voices, dict) else {}
    top: dict[str, dict] = {}
    for voice, v in voices.items():
        if not isinstance(v, dict) or not isinstance(v.get("names"), list):
            continue
        basis = _number(v.get("markedMs"))
        names = [n for n in v["names"] if isinstance(n, dict) and clean_name(n.get("name")) and _number(n.get("ms")) is not None]
        if not names or not basis or basis < SCREEN_MIN_MS:
            continue
        best = max(names, key=lambda n: n["ms"])
        top[voice] = {"name": clean_name(best["name"]), "ms": float(best["ms"]), "basis": basis, "share": float(best["ms"]) / basis,
                      "speech": _number(v.get("speechMs")) or basis,
                      "together": v.get("together") if isinstance(v.get("together"), dict) else {},
                      "moments": best.get("moments") if isinstance(best.get("moments"), list) else []}
    out: dict[str, list[dict]] = {}
    for voice, t in top.items():
        if t["share"] < SCREEN_SUGGEST:
            continue
        clear = t["share"] >= SCREEN_STRONG and t["ms"] >= SCREEN_STRONG_MS
        # The other voices with real speech at the same tile; with any, and real speech of its
        # own there, this voice is one of a room's.
        others = sorted((other for other, o in top.items()
                         if other != voice and same_name(o["name"], t["name"]) and o["share"] >= SCREEN_SUGGEST and o["ms"] >= SCREEN_ROOM_MS), key=int)
        in_room = bool(others) and t["ms"] >= SCREEN_ROOM_MS
        claim = {
            "source": SCREEN, "name": t["name"], "strong": clear and not others, "confidence": round(min(t["share"], 1.0), 3),
            "why": f"{round(t['share'] * 100)}% of what this voice said alone ({_duration(t['ms'])} of {_duration(t['basis'])}) "
                   f"came while {t['name']}'s tile was marked as speaking.",
            "moments": copy.deepcopy(t["moments"][:6]),
        }
        if in_room:
            claim["room"] = sorted([int(voice)] + [int(other) for other in others])
            claim["note"] = (f"One of {len(claim['room'])} voices at this tile: a room, with more than one person under one name. "
                             f"The screen can't say which of them is {t['name']}, if any.")
            # (However little each says: the smaller of two such voices is often a fragment.)
            if t["share"] >= SCREEN_STRONG and all(top[other]["share"] >= SCREEN_STRONG and not _at_once(t, top[other], other) for other in others):
                claim["sameSpeaker"] = True
        elif others:
            claim["note"] = f"{t['name']}'s tile is a room with several voices, and this one has too little speech there to count as one of them."
        out.setdefault(voice, []).append(claim)
    return out


def missed(found: dict) -> list[dict]:
    """The participants the screen shows speaking whom the recording didn't hear: tiles marked
    for a good while with no speech in the recording (``MISSED_MS``, and most of the time they
    were marked). Typically the tile of whoever recorded, with a microphone the recorder didn't
    capture. A tile that was never marked is not one: that participant didn't speak."""
    out = []
    for tile in found.get("tiles") if isinstance(found.get("tiles"), list) else []:
        marked, silent = (_number(tile.get(key)) if isinstance(tile, dict) else None for key in ("markedMs", "silentMs"))
        if marked and silent and silent >= MISSED_MS and silent >= MISSED_SHARE * marked:
            out.append({"name": clean_name(tile.get("name")) or None, "markedMs": int(marked), "silentMs": int(silent),
                        "moments": copy.deepcopy(tile["silent"][:4]) if isinstance(tile.get("silent"), list) else []})
    return out


def _at_once(mine: dict, theirs: dict, other: str) -> bool:
    """Whether two voices at one tile really spoke at the same time, more than in passing."""
    both = _number(mine["together"].get(other)) or 0.0
    return both > SCREEN_AT_ONCE_MS or both > SCREEN_AT_ONCE * min(mine["speech"], theirs["speech"])


def context_claims(found: dict) -> dict[str, list[dict]]:
    """What was said aloud: a name used for a voice several times is suggested, never applied."""
    out: dict[str, list[dict]] = {}
    voices = found.get("voices")
    for voice, v in (voices.items() if isinstance(voices, dict) else ()):
        names = [n for n in v.get("names", []) if isinstance(n, dict) and clean_name(n.get("name")) and _number(n.get("count"))] \
            if isinstance(v, dict) and isinstance(v.get("names"), list) else []
        if not names:
            continue
        names.sort(key=lambda n: -n["count"])
        best = names[0]
        if best["count"] < CONTEXT_SUGGEST or (len(names) > 1 and names[1]["count"] >= best["count"]):
            continue
        count = int(best["count"])
        claim = {"source": CONTEXT, "name": clean_name(best["name"]), "strong": False,
                 "confidence": round(min(0.3 + 0.1 * count, 0.6), 3),
                 "why": f"The name {clean_name(best['name'])} was said {count} times just before or after this voice's turns.",
                 "moments": copy.deepcopy(best["moments"][:6]) if isinstance(best.get("moments"), list) else []}
        out.setdefault(voice, []).append(claim)
    return out


CLAIMS = {MICROPHONE: microphone_claims, VOICEPRINT: voiceprint_claims, SCREEN: screen_claims, CONTEXT: context_claims}


def _duration(ms: float) -> str:
    seconds = int(round(ms / 1000))
    return f"{seconds} s" if seconds < 60 else f"{seconds // 60} min {seconds % 60:02d} s"


def claims(sidecar: dict) -> dict[str, list[dict]]:
    """Every machine claim, by voice (as the sidecar keys them: "1000"), most trusted source
    first. Each says which recording its evidence is from."""
    names = section(sidecar)
    out: dict[str, list[dict]] = {}
    for rec_id, sources in names["evidence"].items():
        for source in MACHINES:
            if source in sources:
                for voice, found in CLAIMS[source](sources[source]).items():
                    out.setdefault(voice, []).extend({**claim, "recording": rec_id} for claim in found)
    # A name the screen showed cut short is the whole name it fits, where the session knows
    # exactly one such (from another source, or given by a person).
    whole = {_key(name): name for name in [c["name"] for found in out.values() for c in found] + [g["name"] for g in names["given"].values()]
             if CUT not in name}
    for found in out.values():
        for claim in found:
            fitting = [name for name in whole.values() if fits(claim["name"], name)]
            if len(fitting) == 1:
                claim.update(name=fitting[0], shown=claim["name"],
                             why=f"{claim['why']} The screen showed the name cut short, as {claim['name']}; {fitting[0]} is the one name here that fits it.")
        found.sort(key=lambda c: (MACHINES.index(c["source"]), -c["confidence"]))
    return out


#: Where a name read from a screen was cut short (screenread.spelled).
CUT = "…"


def fits(cut: str, name: str) -> bool:
    """Whether a name shown cut short ("Gr… Hopper", "… Turing") can be ``name`` ("Grace
    Hopper"): word for word, each cut word the start of the other's and a lone ellipsis any one
    word; letter case doesn't count. A whole name fits nothing but itself (``same_name``)."""
    if CUT not in cut or CUT in name:
        return False
    words = [re.escape(word).replace(re.escape(CUT), r"\S*") if word != CUT else r"\S+" for word in cut.split()]
    return re.fullmatch(r"\s+".join(words), name.strip(), re.IGNORECASE) is not None


# ---------------------------------------------------------------------------------------------
# The resolver


def is_machine(source: str | None) -> bool:
    """Whether a name's source is a machine (or two that agree: "voiceprint+screen")."""
    return bool(source) and all(part in MACHINES for part in source.split("+"))


def resolve(sidecar: dict, voices: list[int], phone_names: dict[int, str] | None = None) -> dict[int, dict]:
    """For each of ``voices``: its name (or None), the source of it, how sure, the evidence for
    it, and the suggestions not applied.

    ``{"name", "source", "confidence", "person", "why", "evidence": [claims that agree],
    "suggestions": [claims not applied], "conflict": bool, "room": {...} or None}``. ``source``
    is "you", "phone", a machine source, or several that agree ("voiceprint+screen",
    "microphone+voiceprint", in the order of ``MACHINES``). A suggestion
    marked ``conflict`` says somebody else than the name in use, or than another source: the
    page shows it as a disagreement. ``phone_names`` are the names the phone has for its voices.

    A voice that is one of several at one tile is in a room: ``{"name": the name on the tile,
    "voices": all of them, "recording", "person": the one of them that is that person, if known}``.
    The screen's claim for it is then no claim that it is that person. It neither backs nor
    contradicts a voiceprint, which names people in a room on its own strength; it is the
    question "which of these is the person on the tile?", among the voice's suggestions until
    one of the room's voices has that name or the name is rejected for it.
    """
    names = section(sidecar)
    found = claims(sidecar)
    out: dict[int, dict] = {}
    for voice in voices:
        key = str(voice)
        refused = names["rejected"].get(key, [])
        mine = [c for c in found.get(key, []) if not any(same_name(c["name"], r) for r in refused)]
        asks = [c for c in mine if c.get("room")]
        mine = [c for c in mine if not c.get("room")]
        given = names["given"].get(key)
        phone = clean_name((phone_names or {}).get(voice))
        result: dict[str, Any] = {"name": None, "source": None, "confidence": None, "person": None, "why": None}
        if given is not None:
            result.update(name=clean_name(given["name"]), source=YOU, confidence=1.0,
                          person=given.get("person") if isinstance(given.get("person"), str) else None)
            if given.get("from") in MACHINES:
                result["from"] = given["from"]
            if given.get("by") == AGENT:
                result["by"] = AGENT  # given through the agents' tools, not on the page
        elif phone:
            result.update(name=phone, source=PHONE, confidence=1.0)
        else:
            # The microphone is the strongest: clear, it applies its name whatever the others
            # say, and those that say the same are named with it. Otherwise the voiceprint and
            # the screen are peers: one that is clear applies its name, unless another source
            # names somebody else, however faintly (the microphone too). Then none does.
            mic = [c for c in mine if c["source"] == MICROPHONE]
            peers = [c for c in mine if c["source"] in PEERS]
            if mic and mic[0]["strong"]:
                lead, backing = mic[0], [mic[0]] + [c for c in peers if same_name(c["name"], mic[0]["name"])]
            else:
                clear = [c for c in peers if c["strong"]]
                backing = mic + peers
                lead = clear[0] if clear and len({_key(c["name"]) for c in backing}) == 1 else None
            if lead is not None:
                agreeing = sorted({c["source"] for c in backing}, key=MACHINES.index)
                result.update(name=lead["name"], source="+".join(agreeing), confidence=max(c["confidence"] for c in backing),
                              person=next((c["person"] for c in backing if c.get("person")), None),
                              why=" ".join(dict.fromkeys(c["why"] for c in backing)))
        agree = [c for c in mine if result["name"] and same_name(c["name"], result["name"])]
        others = [c for c in mine if not (result["name"] and same_name(c["name"], result["name"]))]
        disagree = len({_key(c["name"]) for c in others}) > 1 or (bool(result["name"]) and bool(others))
        # Its room, if it is in one: whatever was rejected, the voices at the tile are the same.
        room = next((c for c in found.get(key, []) if c.get("room")), None)
        result["room"] = {"name": room["name"], "voices": list(room["room"]), "recording": room["recording"], "person": None} if room else None
        # In a room the screen asks, it doesn't claim: for a voice that has a name, the question
        # is answered (it is the person on the tile, or it is somebody else).
        result["evidence"] = agree + [c for c in asks if result["name"] and same_name(c["name"], result["name"])]
        result["suggestions"] = [{**c, "conflict": True} if disagree else c for c in _one_each(others)] + ([] if result["name"] else asks[:1])
        result["conflict"] = disagree
        out[voice] = result
    # A room whose person is known asks no more: the others at the tile are somebody else.
    for voice, result in out.items():
        room = result["room"]
        if room is None:
            continue
        room["person"] = next((other for other in room["voices"] if other in out and same_name(out[other]["name"], room["name"])), None)
        if room["person"] is not None and room["person"] != voice:
            result["suggestions"] = [c for c in result["suggestions"] if not c.get("room")]
    return out


def rooms(resolved: dict[int, dict]) -> list[dict]:
    """The rooms among resolved voices (``resolve``), each once: ``{"name": the name on the tile,
    "recording", "voices", "person": the voice that is that person, or None, "asked": whether
    the question who that is is still open, "sameSpeaker": whether the voices still asked about
    never speak at once with the others, as one person heard as several wouldn't}``."""
    out: dict[tuple, dict] = {}
    for voice in sorted(resolved):
        room = resolved[voice]["room"]
        if room is None:
            continue
        entry = out.setdefault((room["recording"], _key(room["name"])), {**room, "asked": False, "sameSpeaker": False})
        asking = next((c for c in resolved[voice]["suggestions"] if c.get("room")), None)
        if asking is not None:
            entry["sameSpeaker"] = bool(asking.get("sameSpeaker")) and (entry["sameSpeaker"] or not entry["asked"])
            entry["asked"] = True
    return list(out.values())


def _one_each(found: list[dict]) -> list[dict]:
    """Claims without repeats: for each name, the claim of each source that is surest."""
    seen, out = set(), []
    for claim in found:
        key = (_key(claim["name"]), claim["source"])
        if key not in seen:
            seen.add(key)
            out.append(claim)
    return out


def applied(sidecar: dict, voices: list[int], phone_names: dict[int, str] | None = None) -> dict[int, tuple[str, str]]:
    """The names in use, for the voices that have one: ``voice -> (name, source)``."""
    return {voice: (r["name"], r["source"]) for voice, r in resolve(sidecar, voices, phone_names).items() if r["name"]}


# ---------------------------------------------------------------------------------------------
# A speaker's own tile, for their picture

#: The square cut from a tile for a speaker's picture: this share of the tile's shorter side,
#: its middle this far down the tile (its name is along the bottom).
FACE_SHARE, FACE_MIDDLE = 0.72, 0.45


def _round(x: float) -> int:
    """Rounded as the page rounds (halves up), so that the page and the server cut alike."""
    return int(math.floor(x + 0.5))


def _good_moment(m: Any) -> bool:
    """A moment of the screen's evidence with a box a picture can be cut from (16 by 16 at least)."""
    def number(x: Any) -> bool:
        return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)

    return (isinstance(m, dict) and number(m.get("t")) and m["t"] >= 0 and isinstance(m.get("box"), list) and len(m["box"]) == 4
            and all(number(x) and x >= 0 for x in m["box"]) and m["box"][2] - m["box"][0] >= 16 and m["box"][3] - m["box"][1] >= 16)


def face_box(box: list[float]) -> list[int]:
    """The middle of a tile: a square of most of its shorter side, a little above its centre,
    inside the tile."""
    x0, y0, x1, y1 = (_round(v) for v in box)
    w, h = x1 - x0, y1 - y0
    side = max(8, _round(min(w, h) * FACE_SHARE))
    left = min(max(_round(x0 + (w - side) / 2), x0), x1 - side)
    top = min(max(_round(y0 + h * FACE_MIDDLE - side / 2), y0), y1 - side)
    return [left, top, left + side, top + side]


def own_tiles(resolved: dict[int, dict], kept: set[str], cuts: dict | None = None) -> dict[int, dict]:
    """The voices of a session that have a tile of their own on a kept screen, and the moment a
    picture of them is cut from: ``voice -> {"recording", "t", "box", "tile", "moments", "cut"}``.
    ``box`` is the square: the one worked out for that tile and those moments where the session
    keeps one (``cuts``, by recording: ``[{"tile", "moments", "box"}, ...]``, see portraits.py),
    else the middle of the tile (``face_box``); ``cut`` says which ("kept" or "middle"); ``tile``
    and ``moments`` are what it is worked out from (the tile's box at the moment, and the times of
    the claim's moments at that box). ``resolved`` is ``resolve``'s answer; ``kept`` the
    recordings whose screen's copy is still kept. A voice has one only where:

    - it has a name, and a claim of the screen's agrees with it (is among its ``evidence``: a
      name somebody gave that differs from the tile's leaves the tile out);
    - the tile is its own: the voice isn't one of a room's, the claim doesn't say it is or that
      other voices speak at that tile (its ``note``), and the tile's name isn't one of the
      session's rooms in that recording;
    - that recording's copy is kept, and the claim has a moment with a box (``_good_moment``).

    The moment is the middle one of the claim's. Voices of one name (one person heard as two
    voices) have the moment of the first of them, by voice id, so that they have one picture.
    """
    found_rooms = rooms(resolved)
    in_room = {voice for room in found_rooms for voice in room["voices"]}
    by_name: dict[str, dict] = {}
    out: dict[int, dict] = {}
    for voice in sorted(resolved):
        r = resolved[voice]
        if not r.get("name") or voice in in_room:
            continue
        claim = next((c for c in r.get("evidence") or [] if c.get("source") == SCREEN and not c.get("room") and not c.get("note")
                      and isinstance(c.get("moments"), list) and any(_good_moment(m) for m in c["moments"])
                      and not any(room["recording"] == c.get("recording") and _key(room["name"]) == _key(c["name"]) for room in found_rooms)),
                     None)
        if claim is None or claim.get("recording") not in kept:
            continue
        moments = [m for m in claim["moments"] if _good_moment(m)]
        moment = moments[len(moments) // 2]
        key = _key(r["name"])
        if key not in by_name:
            tile = [_round(v) for v in moment["box"]]
            times = [_round(m["t"]) for m in moments if [_round(v) for v in m["box"]] == tile]
            found = next((c for c in ((cuts or {}).get(claim["recording"]) or []) if isinstance(c, dict) and c.get("tile") == tile
                          and c.get("moments") == times and _square_in(c.get("box"), tile)), None)
            # ``label``: the name on the tile, and ``whole`` whether it was read so (not filled out
            # from one the screen showed cut short).
            by_name[key] = {"recording": claim["recording"], "t": _round(moment["t"]), "box": found["box"] if found else face_box(tile),
                            "tile": tile, "moments": times, "cut": "kept" if found else "middle",
                            "label": claim["name"], "whole": "shown" not in claim and CUT not in claim["name"]}
        out[voice] = copy.deepcopy(by_name[key])
    return out


def _square_in(box: Any, tile: list[int]) -> bool:
    """Whether a kept cut is a square of whole pixels inside its tile (it may be hand-edited)."""
    return (isinstance(box, list) and len(box) == 4 and all(isinstance(v, int) and not isinstance(v, bool) for v in box)
            and box[2] - box[0] == box[3] - box[1] >= 8 and tile[0] <= box[0] and tile[1] <= box[1] and box[2] <= tile[2] and box[3] <= tile[3])
