"""The session.json format shared with the Android app, plus the Markdown / SRT / TXT exports.

A session is plain JSON (see the app's SessionJson.kt). Times are epoch milliseconds; a note's
``offsetMs`` and a transcript segment's ``s``/``e`` are milliseconds from the start of that
recording's audio file. Unknown fields are kept, since the phone ignores them too.
"""

from __future__ import annotations

import copy
import re
import time
from bisect import bisect_left, bisect_right
from datetime import datetime
from typing import Any, Iterable

AUDIO_NAME = re.compile(r"recording-\d+\.(aac|m4a)")
#: Photos the app attaches to notes (BackupManager.PHOTO in the app is photo-[\w-]+\.jpg).
PHOTO_NAME = re.compile(r"photo-[\w-]+\.(jpg|jpeg|png|webp)", re.IGNORECASE)
SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
ITEM_ID_MAX = 128


class BadInput(ValueError):
    """Raised for malformed input; the API turns it into a 400 response."""


# ---------------------------------------------------------------------------------------------
# Validation


#: Largest time accepted (ms): the end of year 9999, which dates can still be formatted.
MAX_MS = 253_402_300_799_999
#: What the line of an action item that is marked as done starts with where the phone lists it
#: (recap.shown). An export ticks the item's box and leaves the word out.
DONE = "Done: "


def _int(value: Any, what: str, default: int | None = None, minimum: int | None = 0, maximum: int | None = MAX_MS) -> int:
    if value is None:
        if default is None:
            raise BadInput(f"{what} is required")
        return default
    # bool is a subclass of int; a JSON true/false is not a number here.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BadInput(f"{what} must be a number")
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise BadInput(f"{what} must be a finite number")
        value = int(value)
    if minimum is not None and value < minimum:
        raise BadInput(f"{what} must be >= {minimum}")
    if maximum is not None and value > maximum:
        raise BadInput(f"{what} is too large")
    return value


def _str(value: Any, what: str, default: str | None = None, max_len: int = 1_000_000) -> str:
    if value is None:
        if default is None:
            raise BadInput(f"{what} is required")
        return default
    if not isinstance(value, str):
        raise BadInput(f"{what} must be a string")
    if len(value) > max_len:
        raise BadInput(f"{what} is too long")
    return value


def _check_word_timing(seg: dict, clean: dict, s: int, t: str, path: str) -> None:
    """Validates a line's optional word timing (``w``, ``we``, ``timingEstimated``) in ``clean``."""
    words = seg.get("w")
    if words is None:
        clean.pop("w", None)
    else:
        word_path = f"{path}.w"
        if not isinstance(words, list):
            raise BadInput(f"{word_path} must be a list")
        pieces = t.strip().split(" ") if t.strip() else []
        if len(words) != len(pieces):
            raise BadInput(f"{word_path} must have one offset per space-separated word")
        previous = 0
        for j, offset in enumerate(words):
            if isinstance(offset, bool) or not isinstance(offset, int):
                raise BadInput(f"{word_path}[{j}] must be an integer")
            if not 0 <= offset <= min(clean["e"] - s, 2_147_483_647):
                raise BadInput(f"{word_path}[{j}] must be within the segment and Android Int range")
            if offset < previous:
                raise BadInput(f"{word_path} must be in nondecreasing order")
            previous = offset
    ends = seg.get("we")
    if ends is None:
        clean.pop("we", None)
    else:
        end_path = f"{path}.we"
        if words is None or not isinstance(ends, list) or len(ends) != len(words):
            raise BadInput(f"{end_path} must have one end offset per word in w")
        for j, offset in enumerate(ends):
            if isinstance(offset, bool) or not isinstance(offset, int):
                raise BadInput(f"{end_path}[{j}] must be an integer")
            if not words[j] <= offset <= min(clean["e"] - s, 2_147_483_647):
                raise BadInput(f"{end_path}[{j}] must follow its word start and be within the segment and Android Int range")
    if "timingEstimated" in clean and not isinstance(clean["timingEstimated"], bool):
        raise BadInput(f"{path}.timingEstimated must be a boolean")


def validate_transcript(value: Any, what: str = "transcript", repair_timing: bool = False) -> list[dict]:
    """Validate the shared segment schema, retaining extension fields without aliasing input.

    ``w`` is the Android app's optional list of signed-Int millisecond offsets from ``s``.
    Its entries correspond to ``t.trim().split(' ')`` in Timeline.kt, not absolute times
    or a generic whitespace tokenizer. ``we`` optionally retains matching word-end offsets
    for desktop consumers; older phones ignore it. Missing/null timing remains valid.

    An engine's output with word timing that doesn't fit its line is rejected. ``repair_timing``
    is for data an older version may have written that way (its line editor changed the text and
    kept the offsets), on disk or in the copy a phone sends back: there the line is kept and only
    its timing dropped.
    """
    if not isinstance(value, list):
        raise BadInput(f"{what} must be a list")
    out = []
    for i, seg in enumerate(value):
        if not isinstance(seg, dict):
            raise BadInput(f"{what}[{i}] must be an object")
        s = _int(seg.get("s"), f"{what}[{i}].s")
        e = _int(seg.get("e"), f"{what}[{i}].e")
        t = _str(seg.get("t"), f"{what}[{i}].t", default="")
        clean = copy.deepcopy(seg)
        clean.update(s=s, e=max(e, s), t=t)
        try:
            _check_word_timing(seg, clean, s, t, f"{what}[{i}]")
        except BadInput:
            if not repair_timing:
                raise
            # Timing left behind by an older version that no longer fits the line. The text
            # and its times are still good, so only the word timing goes.
            for key in ("w", "we", "timingEstimated"):
                clean.pop(key, None)
        out.append(clean)
    return out


def validate_session(obj: Any, expected_id: str | None = None, repair_timing: bool = False) -> dict:
    """Checks a session object from the phone and returns a cleaned copy (unknown fields kept).

    Lenient where the phone's own decoder is lenient (missing numbers default to 0), strict where
    the server depends on a value: ids, and audio file names, which become paths on disk.
    """
    if not isinstance(obj, dict):
        raise BadInput("session must be an object")
    s = copy.deepcopy(obj)
    sid = _str(s.get("id"), "session.id", max_len=64)
    if not SESSION_ID.fullmatch(sid):
        raise BadInput("session.id may only contain letters, digits, '-' and '_' (max 64)")
    if expected_id is not None and sid != expected_id:
        raise BadInput("session.id does not match the URL")
    s["version"] = _int(s.get("version"), "session.version", default=1)
    s["title"] = _str(s.get("title"), "session.title", default="Untitled", max_len=10_000)
    s["createdAt"] = _int(s.get("createdAt"), "session.createdAt", default=0)
    s["updatedAt"] = _int(s.get("updatedAt"), "session.updatedAt", default=0)

    recs = s.get("recordings")
    if recs is None:
        recs = []
    if not isinstance(recs, list):
        raise BadInput("session.recordings must be a list")
    rec_ids: set[str] = set()
    files: set[str] = set()
    clean_recs = []
    for i, r in enumerate(recs):
        what = f"recordings[{i}]"
        if not isinstance(r, dict):
            raise BadInput(f"{what} must be an object")
        r = dict(r)
        rid = _str(r.get("id"), f"{what}.id", max_len=ITEM_ID_MAX)
        if not rid:
            raise BadInput(f"{what}.id must not be empty")
        if rid in rec_ids:
            raise BadInput(f"duplicate recording id {rid!r}")
        rec_ids.add(rid)
        f = _str(r.get("file"), f"{what}.file", max_len=64)
        if not AUDIO_NAME.fullmatch(f):
            raise BadInput(f"{what}.file must look like recording-N.aac or recording-N.m4a")
        if f in files:
            raise BadInput(f"two recordings use the file {f}")
        files.add(f)
        r["id"], r["file"] = rid, f
        r["createdAt"] = _int(r.get("createdAt"), f"{what}.createdAt", default=0)
        r["durationMs"] = _int(r.get("durationMs"), f"{what}.durationMs", default=0)
        if r.get("transcript") is not None:
            r["transcript"] = validate_transcript(r["transcript"], f"{what}.transcript", repair_timing=repair_timing)
        else:
            r.pop("transcript", None)
        clean_recs.append(r)
    s["recordings"] = clean_recs

    notes = s.get("notes")
    if notes is None:
        notes = []
    if not isinstance(notes, list):
        raise BadInput("session.notes must be a list")
    clean_notes = []
    for i, n in enumerate(notes):
        what = f"notes[{i}]"
        if not isinstance(n, dict):
            raise BadInput(f"{what} must be an object")
        n = dict(n)
        n["id"] = _str(n.get("id"), f"{what}.id", max_len=ITEM_ID_MAX)
        n["text"] = _str(n.get("text"), f"{what}.text", default="")
        n["createdAt"] = _int(n.get("createdAt"), f"{what}.createdAt", default=0)
        if n.get("recId") is not None:
            n["recId"] = _str(n["recId"], f"{what}.recId", max_len=ITEM_ID_MAX)
        else:
            n.pop("recId", None)
        if n.get("offsetMs") is not None:
            n["offsetMs"] = _int(n["offsetMs"], f"{what}.offsetMs")
        else:
            n.pop("offsetMs", None)
        clean_notes.append(n)
    s["notes"] = clean_notes
    return s


def validate_files(obj: Any) -> dict[str, int]:
    """The ``files`` map of a session upload: file name -> size in bytes."""
    if not isinstance(obj, dict):
        raise BadInput("files must be an object mapping file names to sizes")
    out = {}
    for name, size in obj.items():
        if not isinstance(name, str) or len(name) > 64:
            raise BadInput("files keys must be file names")
        out[name] = _int(size, f"files[{name!r}]")
    return out


# ---------------------------------------------------------------------------------------------
# Helpers mirroring the app (Models.kt / Format.kt)


def recording(session: dict, rec_id: str | None) -> dict | None:
    if rec_id is None:
        return None
    return next((r for r in session.get("recordings", []) if r.get("id") == rec_id), None)


def recording_number(session: dict, rec_id: str | None) -> int:
    """1-based position of a recording in the session, or 0 if it isn't there."""
    for i, r in enumerate(session.get("recordings", [])):
        if r.get("id") == rec_id:
            return i + 1
    return 0


def note_is_linked(session: dict, note: dict) -> bool:
    return note.get("offsetMs") is not None and recording(session, note.get("recId")) is not None


def timeline_key(session: dict, note: dict) -> int:
    rec = recording(session, note.get("recId"))
    off = note.get("offsetMs")
    if rec is not None and off is not None:
        return int(rec.get("createdAt", 0)) + int(off)
    return int(note.get("createdAt", 0))


def ordered_notes(session: dict) -> list[dict]:
    """Notes in timeline order: linked notes by the audio moment they point at, others by time written."""
    notes = list(session.get("notes", []))
    return sorted(notes, key=lambda n: (timeline_key(session, n), int(n.get("createdAt", 0))))


def total_duration_ms(session: dict) -> int:
    return sum(int(r.get("durationMs", 0)) for r in session.get("recordings", []))


def format_time(ms: int) -> str:
    """'05:07' under an hour, '1:02:05' from an hour on (like the app)."""
    total = max(int(ms), 0) // 1000
    h, m, s = total // 3600, total % 3600 // 60, total % 60
    return f"{h}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def format_date(ms: int) -> str:
    """'Sep 22, 2026 · 3:05 PM' in local time (like the app's formatDate)."""
    try:
        dt = datetime.fromtimestamp(int(ms) / 1000)
    except (OverflowError, OSError, ValueError):
        return "(unknown date)"
    hour = dt.hour % 12 or 12
    return f"{dt.strftime('%b')} {dt.day}, {dt.year} · {hour}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


#: The text of a note that only marks a moment (the app's MARK_TEXT).
MARK_TEXT = "★ Marked"


def default_title(ms: int) -> str:
    """'Tue Sep 22, 3:05 PM' in local time: what the app calls a session until it is renamed."""
    try:
        dt = datetime.fromtimestamp(int(ms) / 1000)
    except (OverflowError, OSError, ValueError):
        return "Untitled"
    hour = dt.hour % 12 or 12
    return f"{dt.strftime('%a %b')} {dt.day}, {hour}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def time_label(session: dict, rec_id: str | None, offset_ms: int) -> str | None:
    """'03:12', or '#2 03:12' when the session has several recordings; None if the recording is gone."""
    number = recording_number(session, rec_id)
    if number == 0:
        return None
    t = format_time(offset_ms)
    return f"#{number} {t}" if len(session.get("recordings", [])) > 1 else t


def note_label(session: dict, note: dict) -> str | None:
    off = note.get("offsetMs")
    return time_label(session, note.get("recId"), off) if off is not None else None


def folder_name(session: dict) -> str:
    """Backup folder name used by the app: start time (local) and id, e.g. 2026-09-22_15-05_a1b2c3d4e5f6."""
    created = int(session.get("createdAt", 0)) / 1000
    try:
        stamp = datetime.fromtimestamp(created).strftime("%Y-%m-%d_%H-%M")
    except (OverflowError, OSError, ValueError):
        stamp = "1970-01-01_00-00"
    return f"{stamp}_{session['id']}"


def now_ms() -> int:
    return int(time.time() * 1000)


# ---------------------------------------------------------------------------------------------
# Who said what: the app's voices (on the session) and speaker turns (on a recording)

#: The app reads a voice's id as an Int.
VOICE_ID_MAX = 2_147_483_647


def _whole(value: Any, maximum: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= maximum


def voices(session: dict) -> list[dict]:
    """The session's voices as the app reads them (SessionJson.kt): ``{"id": 3}``, with a
    ``"name"`` once it has been given one. What the phone sends isn't checked on the way in, so
    anything that isn't a voice is skipped here."""
    out, seen = [], set()
    raw = session.get("voices")
    for v in raw if isinstance(raw, list) else []:
        if isinstance(v, dict) and _whole(v.get("id"), VOICE_ID_MAX) and v["id"] not in seen:
            seen.add(v["id"])
            name = v.get("name")
            out.append({"id": v["id"], "name": name.strip()} if isinstance(name, str) and name.strip() else {"id": v["id"]})
    return out


#: How a name's source reads where a name a machine gave is pointed out (the session's voices
#: carry it as ``nameSource``, several that agree joined by "+"; see naming.py).
NAME_SOURCES = {"microphone": "from the microphone", "voiceprint": "by voice", "screen": "from the screen"}


def _source_words(source: Any) -> str | None:
    """A ``nameSource`` in words ("voiceprint+screen": "by voice and from the screen"); None
    for anything that isn't one."""
    parts = source.split("+") if isinstance(source, str) else []
    return " and ".join(NAME_SOURCES[part] for part in parts) if parts and all(part in NAME_SOURCES for part in parts) else None


def unconfirmed_names(session: dict) -> list[str]:
    """The names in use that a machine gave and no person has confirmed, each once with where
    it came from: "Ada Lovelace (from the screen)"."""
    out: list[str] = []
    raw = session.get("voices")
    for v in raw if isinstance(raw, list) else []:
        words = _source_words(v.get("nameSource")) if isinstance(v, dict) else None
        if words and isinstance(v.get("name"), str) and v["name"].strip():
            said = f"{v['name'].strip()} ({words})"
            if said not in out:
                out.append(said)
    return out


def voice_names(session: dict) -> dict[int, str]:
    """What each voice is called: its name, or "Speaker 2" until it has one, numbered in the order
    of the voices' ids, as the app does (Voices.name). A voice without a name that is one of
    several at one tile of a recorded meeting (``room``, the name on the tile) says so:
    "Speaker 2 (Ada Lovelace's tile)"."""
    raw = session.get("voices")
    rooms = {v["id"]: " ".join(v["room"].split()) for v in (raw if isinstance(raw, list) else [])
             if isinstance(v, dict) and _whole(v.get("id"), VOICE_ID_MAX) and isinstance(v.get("room"), str) and v["room"].strip()}
    out = {}
    for i, v in enumerate(sorted(voices(session), key=lambda v: v["id"])):
        out[v["id"]] = v.get("name") or (f"Speaker {i + 1} ({rooms[v['id']]}'s tile)" if v["id"] in rooms else f"Speaker {i + 1}")
    return out


def speaker_turns(rec: dict) -> list[tuple[int, int, int]]:
    """A recording's speaker turns ``(start ms, end ms, voice id)`` in the order they are stored,
    skipping anything that isn't one."""
    raw = rec.get("speakers")
    return [(t[0], t[1], t[2]) for t in (raw if isinstance(raw, list) else [])
            if isinstance(t, (list, tuple)) and len(t) == 3 and _whole(t[0], MAX_MS) and _whole(t[1], MAX_MS) and _whole(t[2], VOICE_ID_MAX)]


def own_turns(rec: dict) -> list[int | None] | None:
    """For a recording whose speaker turns are its transcript's own, a turn for a line with the
    line's times and in the lines' order (a transcript the desktop made speaker by speaker, or
    cut by speaker afterwards): the voice of each line. A line that is nobody's has no turn,
    and None here. None altogether when the turns are not the lines' (the app's own, which
    follow the audio), or there are none."""
    lines = rec.get("transcript") or []
    turns = speaker_turns(rec)
    if not turns or len(turns) > len(lines):
        return None
    out: list[int | None] = []
    at = 0
    for seg in lines:
        if at < len(turns) and turns[at][0] == seg["s"] and turns[at][1] == seg["e"]:
            out.append(turns[at][2])
            at += 1
        else:
            out.append(None)
    return out if at == len(turns) else None


def line_voices(rec: dict) -> list[int | None]:
    """The voice that spoke each line of a recording's transcript; None where no turn says.

    A transcript the desktop made speaker by speaker has a turn for each line, in the same
    order, and that turn's voice is the line's (``own_turns``): two people talking at once have
    lines that overlap in time, so the times alone couldn't tell them apart. Otherwise (the
    app's own turns, which follow the audio and not the lines) a line goes to the voice that
    speaks for most of it, the turn stored first winning a tie, as in the app (Voices.voiceAt).
    """
    lines = rec.get("transcript") or []
    turns = speaker_turns(rec)
    if not turns:
        return [None] * len(lines)
    own = own_turns(rec)
    if own is not None:
        return own
    # By start time, with the latest end so far, so that only the turns around a line are looked at.
    order = sorted(range(len(turns)), key=lambda i: turns[i][0])
    starts = [turns[i][0] for i in order]
    reach, furthest = [], 0
    for i in order:
        furthest = max(furthest, turns[i][1])
        reach.append(furthest)
    out: list[int | None] = []
    for seg in lines:
        best, most, first = None, 0, len(turns)
        for k in range(bisect_right(reach, seg["s"]), bisect_left(starts, seg["e"])):
            i = order[k]
            overlap = min(turns[i][1], seg["e"]) - max(turns[i][0], seg["s"])
            if overlap > most or (overlap == most and most > 0 and i < first):
                best, most, first = turns[i][2], overlap, i
        out.append(best)
    return out


def line_speakers(session: dict, rec: dict) -> list[str | None]:
    """Who spoke each line of the recording's transcript, by name; None where it isn't known."""
    names = voice_names(session)
    return [names.get(voice) if voice is not None else None for voice in line_voices(rec)]


# ---------------------------------------------------------------------------------------------
# Exports


def _transcript_lines(session: dict) -> Iterable[tuple[dict, dict, str | None]]:
    """Every transcript line with its recording and, where the speaker changes, who is speaking
    (when the recording has speaker turns), as the app's notes.md marks them."""
    for rec in session.get("recordings", []):
        last = None
        for seg, who in zip(rec.get("transcript") or [], line_speakers(session, rec)):
            # Two voices with one name are one person, however the name was typed each time.
            yield rec, seg, who if who is None or last is None or _one_name(who) != _one_name(last) else None
            last = who or last


def _one_name(name: str) -> str:
    return " ".join(name.split()).casefold()


def _model_names_used(session: dict, model_names: dict[str, str] | None) -> list[str]:
    """Names of the models behind the transcripts that are present, for a 'Transcribed with' line."""
    names = model_names or {}
    return sorted({names[r["id"]] for r in session.get("recordings", []) if r.get("transcript") and names.get(r["id"])})


def _limitations_used(session: dict, model_names: dict[str, str] | None, limitations: dict[str, list[str]] | None) -> list[tuple[str, list[str]]]:
    """The limitations kept with the transcripts that are present, each list once, with a heading
    naming the model it is about."""
    out: list[tuple[str, list[str]]] = []
    for r in session.get("recordings", []):
        lines = (limitations or {}).get(r.get("id"))
        if r.get("transcript") and lines:
            name = (model_names or {}).get(r["id"])
            note = (f"Limitations of {name}" if name else "Limitations of this transcript", list(lines))
            if note not in out:
                out.append(note)
    return out


def _span(ms: int) -> str:
    """A length of time to the nearest second, written like a moment: '05:07', '1:02:05'."""
    return format_time((int(ms) + 500) // 1000 * 1000)


def _statistics_cells(statistics: dict) -> tuple[list[str], list[list[str]]]:
    """Who spoke how much (``stats.session_statistics``) as the cells of a table: its heading
    and a row for each person, a room's people under it, then whom the recording didn't hear
    and what is nobody's. The time on screen is a column only where a screen was read."""
    on_screen = bool(statistics.get("onScreen"))
    head = ["Speaker", "Speaking", "Share", "Words", "Share", "Words a minute", "Turns", "Longest turn"] + (["On screen"] if on_screen else [])

    def cells(row: dict, label: str) -> list[str]:
        heard = row["kind"] != "missed"
        out = [label, _span(row["speechMs"]) if heard else "–", f"{int(row['share'] * 100 + 0.5)}%" if heard else "–",
               f"{row['words']:,}" if heard else "–", f"{int(row['wordShare'] * 100 + 0.5)}%" if heard else "–",
               str(int(row["wordsPerMinute"] + 0.5)) if row.get("wordsPerMinute") is not None else "–",
               str(row["turns"]) if row.get("turns") is not None else "–",
               _span(row["longestTurnMs"]) if row.get("longestTurnMs") is not None else "–"]
        return out + ([_span(row["markedMs"]) if row.get("markedMs") is not None else "–"] if on_screen else [])

    rows = []
    for row in statistics["rows"]:
        if row["kind"] == "room":
            rows.append(cells(row, f"{row['name']}'s tile (a room)"))
            rows += [cells(person, f"↳ {person['name']}") for person in row["people"]]
        elif row["kind"] == "missed":
            rows.append(cells(row, f"{row['name'] or 'A participant whose name could not be read'} (not in the recording)"))
        elif row["kind"] == "unattributed":
            shown = row.get("shownAs") or []
            rows.append(cells(row, "Not attributed" + (f" ({', '.join(shown)} in the transcript)" if shown else "")))
        else:
            rows.append(cells(row, row["name"]))
    return head, rows


def _statistics_totals(statistics: dict) -> list[str]:
    """The session's totals in a line, and under it what the shares are shares of, where people spoke at once."""
    t = statistics["totals"]
    out = [f"Length {_span(t['lengthMs'])} · speech {_span(t['speechMs'])} · silence {_span(t['silenceMs'])} · "
           f"more than one person speaking {_span(t['overlapMs'])}"]
    if t["overlapMs"]:
        out.append("Where people speak at once the time counts for each of them, so the shares are of all the speaking.")
    return out


def statistics_markdown(statistics: dict | None) -> list[str]:
    """Who spoke how much as a Markdown table with the totals under it; nothing for a session
    whose speakers aren't told apart."""
    if not statistics or not statistics.get("rows"):
        return []
    head, rows = _statistics_cells(statistics)
    out = ["| " + " | ".join(head) + " |", "|:--|" + "--:|" * (len(head) - 1)]
    out += ["| " + " | ".join(cell.replace("|", "\\|") for cell in row) + " |" for row in rows]
    return out + [""] + [f"_{line}_" for line in _statistics_totals(statistics)] + [""]


def statistics_text(statistics: dict | None) -> list[str]:
    """Who spoke how much as a table of plain text, its columns lined up, with the totals under it."""
    if not statistics or not statistics.get("rows"):
        return []
    head, rows = _statistics_cells(statistics)
    widths = [max(len(row[i]) for row in [head] + rows) for i in range(len(head))]
    out = ["  ".join(cell.ljust(widths[i]) if i == 0 else cell.rjust(widths[i]) for i, cell in enumerate(row)).rstrip() for row in [head] + rows]
    return out + [""] + _statistics_totals(statistics)


def summary_lines(session: dict) -> list[str]:
    """A session's summary for the top of an export: its text, then what it lists, as the
    app's notes.md lists them. A recap made on the desktop (recap.py) lists the topics, the
    decisions, the action items and the open questions, each with its time, and under an
    action item the words of the transcript it rests on; an action item marked as done has
    its box ticked. The phone's own summary lists its key
    points and its action items. Nothing for a session without a summary."""
    summary = session.get("summary")
    if not isinstance(summary, dict) or not isinstance(summary.get("text"), str) or not summary["text"].strip():
        return []
    out = [summary["text"].strip()]

    def listed(key: str, kind: type) -> list:
        return [item for item in summary[key] if isinstance(item, kind)] if isinstance(summary.get(key), list) else []

    def timed(key: str, heading: str) -> bool:
        items = [item for item in listed(key, dict) if isinstance(item.get("text"), str) and item["text"].strip()]
        if items:
            out.extend(["", heading] + [f"- [{item['time']}] {item['text']}" if isinstance(item.get("time"), str) else f"- {item['text']}" for item in items])
        return bool(items)

    if not timed("topics", "Topics:") and listed("keyPoints", str):
        out += ["", "Key points:"] + [f"- {point}" for point in listed("keyPoints", str)]
    timed("decisions", "Decisions:")
    actions = [item for item in listed("actions", dict) if isinstance(item.get("text"), str) and item["text"].strip()]
    if actions:
        out += ["", "Action items:"]
        for item in actions:
            # One that is marked as done has its box ticked, and doesn't say so in words as well.
            done = bool(item.get("done"))
            out.append(f"- [{'x' if done else ' '}] {item['text'][len(DONE):] if done and item['text'].startswith(DONE) else item['text']}")
            if isinstance(item.get("quote"), str) and item["quote"].strip() and isinstance(item.get("time"), str):
                out.append(f"  [{item['time']}] \u201c{item['quote'].strip()}\u201d")
    elif listed("actionItems", str):
        out += ["", "Action items:"] + [f"- [ ] {item}" for item in listed("actionItems", str)]
    timed("questions", "Open questions:")
    return out


def session_markdown(session: dict, include_transcript: bool = True, model_names: dict[str, str] | None = None,
                     limitations: dict[str, list[str]] | None = None, statistics: dict | None = None) -> str:
    """notes.md, in the same layout the app writes (sessionMarkdown in Format.kt).

    ``model_names`` maps recording id -> name of the model that made its transcript; when given,
    a line under the Transcript heading says which model it was. ``limitations`` maps recording
    id -> what to know about that model's transcripts; they are quoted above the first line.
    ``statistics`` (``stats.session_statistics``) puts who spoke how much at the top, as a
    table, where the session's speakers are told apart; the app writes none. A session's
    summary comes before that (``summary_lines``; the app writes its own after the notes).
    """
    out: list[str] = [f"# {session.get('title', '')}"]
    header = format_date(session.get("createdAt", 0))
    recs = session.get("recordings", [])
    if recs:
        n = len(recs)
        header += f" · {n} recording{'s' if n > 1 else ''} · {format_time(total_duration_ms(session))}"
    out += [header, ""]
    summary, table, notes = summary_lines(session), statistics_markdown(statistics), ordered_notes(session)
    if summary:
        out += ["## Summary", ""] + summary + [""]
    # Under a summary, what follows gets headings of its own: it would read as part of it otherwise.
    out += (["## Speakers", ""] if summary and table else []) + table + (["## Notes", ""] if summary and notes else [])
    for note in notes:
        label = note_label(session, note)
        text = note.get("text", "")
        photo = note.get("photo")
        if isinstance(photo, str) and PHOTO_NAME.fullmatch(photo):
            # A photo shows as an image (its file is in the same folder), as in the app's notes.md;
            # the caption is kept on one line and its brackets escaped so the link stays intact.
            caption = " ".join(text.split()).replace("[", "\\[").replace("]", "\\]") or "Photo"
            text = f"![{caption}]({photo})"
        out.append(f"- [{label}] {text}" if label else f"- {text}")
    if recs:
        out.append("")
        out.append("Audio: " + ", ".join(f"{r['file']} ({format_time(r.get('durationMs', 0))})" for r in recs))
    if include_transcript and any(r.get("transcript") for r in recs):
        out += ["", "## Transcript", ""]
        names = _model_names_used(session, model_names)
        if names:
            out += [f"_Transcribed with {', '.join(names)}._", ""]
        for heading, lines in _limitations_used(session, model_names, limitations):
            out += [f"> **{heading}**"] + [f"> - {line}" for line in lines] + [""]
        if unconfirmed_names(session):
            out += [f"_Speaker names not confirmed by a person: {', '.join(unconfirmed_names(session))}._", ""]
        for rec, seg, who in _transcript_lines(session):
            out.append(f"- [{time_label(session, rec['id'], seg['s'])}] {f'**{who}:** ' if who else ''}{seg.get('t', '')}")
    return "\n".join(out) + "\n"


def session_text(session: dict, model_names: dict[str, str] | None = None, limitations: dict[str, list[str]] | None = None,
                 statistics: dict | None = None) -> str:
    """Plain-text export: header, the summary if there is one (``summary_lines``), who spoke how
    much (with ``statistics``), notes and transcript with [time] labels."""
    out: list[str] = [session.get("title", ""), format_date(session.get("createdAt", 0))]
    recs = session.get("recordings", [])
    if recs:
        n = len(recs)
        out[-1] += f" · {n} recording{'s' if n > 1 else ''} · {format_time(total_duration_ms(session))}"
    if summary_lines(session):
        out += ["", "SUMMARY", ""] + [f"- {line[6:]}" if line.startswith("- [ ] ") else f"- {line[6:]} (done)" if line.startswith("- [x] ") else line
                                      for line in summary_lines(session)]
    if statistics_text(statistics):
        out += ["", "SPEAKERS", ""] + statistics_text(statistics)
    notes = ordered_notes(session)
    if notes:
        out += ["", "NOTES", ""]
        for note in notes:
            label = note_label(session, note)
            text = note.get("text", "")
            if isinstance(note.get("photo"), str) and note["photo"]:
                text = f"[photo {note['photo']}] {text}".rstrip()
            out.append(f"[{label}] {text}" if label else text)
    if any(r.get("transcript") for r in recs):
        out += ["", "TRANSCRIPT", ""]
        names = _model_names_used(session, model_names)
        if names:
            out += [f"(Transcribed with {', '.join(names)})", ""]
        for heading, lines in _limitations_used(session, model_names, limitations):
            out += [f"{heading}:"] + [f"- {line}" for line in lines] + [""]
        if unconfirmed_names(session):
            out += [f"(Speaker names not confirmed by a person: {', '.join(unconfirmed_names(session))})", ""]
        for rec, seg, who in _transcript_lines(session):
            out.append(f"[{time_label(session, rec['id'], seg['s'])}] {f'{who}: ' if who else ''}{seg.get('t', '')}")
    return "\n".join(out) + "\n"


def _srt_time(ms: int) -> str:
    ms = max(int(ms), 0)
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def recording_srt(rec: dict, speakers: list[str | None] | None = None) -> str:
    """SubRip subtitles for one recording's transcript (times relative to its audio file).
    ``speakers`` names who spoke each line (``line_speakers``); a subtitle is seen on its own, so
    each one that has a speaker starts with the name."""
    blocks = []
    lines = rec.get("transcript") or []
    if speakers is None or len(speakers) != len(lines):
        speakers = [None] * len(lines)
    for i, (seg, who) in enumerate(zip(lines, speakers), start=1):
        text = (seg.get("t") or "").strip() or "…"
        blocks.append(f"{i}\n{_srt_time(seg['s'])} --> {_srt_time(max(seg['e'], seg['s'] + 1))}\n{f'{who}: ' if who else ''}{text}\n")
    return "\n".join(blocks)


def safe_filename(title: str, fallback: str = "session") -> str:
    """A file name made from a title, as the app does when sharing."""
    name = re.sub(r"[^\w .-]", "_", title).strip()[:60].strip()
    return name or fallback
