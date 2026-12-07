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


def voice_names(session: dict) -> dict[int, str]:
    """What each voice is called: its name, or "Speaker 2" until it has one, numbered in the order
    of the voices' ids, as the app does (Voices.name)."""
    return {v["id"]: v.get("name") or f"Speaker {i + 1}" for i, v in enumerate(sorted(voices(session), key=lambda v: v["id"]))}


def speaker_turns(rec: dict) -> list[tuple[int, int, int]]:
    """A recording's speaker turns ``(start ms, end ms, voice id)`` in the order they are stored,
    skipping anything that isn't one."""
    raw = rec.get("speakers")
    return [(t[0], t[1], t[2]) for t in (raw if isinstance(raw, list) else [])
            if isinstance(t, (list, tuple)) and len(t) == 3 and _whole(t[0], MAX_MS) and _whole(t[1], MAX_MS) and _whole(t[2], VOICE_ID_MAX)]


def line_voices(rec: dict) -> list[int | None]:
    """The voice that spoke each line of a recording's transcript; None where no turn says.

    A transcript the desktop made speaker by speaker has one turn for every line, in the same
    order, and that turn's voice is the line's: two people talking at once have lines that
    overlap in time, so the times alone couldn't tell them apart. Otherwise (the app's own turns,
    which follow the audio and not the lines) a line goes to the voice that speaks for most of it,
    the turn stored first winning a tie, as in the app (Voices.voiceAt).
    """
    lines = rec.get("transcript") or []
    turns = speaker_turns(rec)
    if not turns:
        return [None] * len(lines)
    if len(turns) == len(lines) and all(t[0] == seg["s"] and t[1] == seg["e"] for t, seg in zip(turns, lines)):
        return [t[2] for t in turns]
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
            yield rec, seg, who if who != last else None
            last = who or last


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


def session_markdown(session: dict, include_transcript: bool = True, model_names: dict[str, str] | None = None,
                     limitations: dict[str, list[str]] | None = None) -> str:
    """notes.md, in the same layout the app writes (sessionMarkdown in Format.kt).

    ``model_names`` maps recording id -> name of the model that made its transcript; when given,
    a line under the Transcript heading says which model it was. ``limitations`` maps recording
    id -> what to know about that model's transcripts; they are quoted above the first line.
    """
    out: list[str] = [f"# {session.get('title', '')}"]
    header = format_date(session.get("createdAt", 0))
    recs = session.get("recordings", [])
    if recs:
        n = len(recs)
        header += f" · {n} recording{'s' if n > 1 else ''} · {format_time(total_duration_ms(session))}"
    out += [header, ""]
    for note in ordered_notes(session):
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
        for rec, seg, who in _transcript_lines(session):
            out.append(f"- [{time_label(session, rec['id'], seg['s'])}] {f'**{who}:** ' if who else ''}{seg.get('t', '')}")
    return "\n".join(out) + "\n"


def session_text(session: dict, model_names: dict[str, str] | None = None, limitations: dict[str, list[str]] | None = None) -> str:
    """Plain-text export: header, notes and transcript with [time] labels."""
    out: list[str] = [session.get("title", ""), format_date(session.get("createdAt", 0))]
    recs = session.get("recordings", [])
    if recs:
        n = len(recs)
        out[-1] += f" · {n} recording{'s' if n > 1 else ''} · {format_time(total_duration_ms(session))}"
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
