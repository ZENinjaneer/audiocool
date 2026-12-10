"""The session library on disk.

Same layout as the phone's backup folder, so a backup can be imported or used directly:

    <library>/2026-09-22_15-05_a1b2c3d4e5f6/
        session.json            the session (phone format), with the best transcripts merged in
        recording-1.m4a         audio, exactly as uploaded
        photo-<id>.jpg          photos attached to notes (they arrive with backups, not the API)
        notes.md                human-readable notes and transcript
        audiocool-desktop.json  desktop-only data (see below)

``audiocool-desktop.json`` (the "sidecar") holds what the desktop owns: transcripts made here
(per recording, with the model that made them and, from a model that tells speakers apart, who
spoke each line), title edits made in the web UI, cached audio durations, for a session made
from an imported audio or video file where its audio came from, and who is who: the names
given to voices in the web UI and what the machine sources found about them (``names``, see
naming.py), with the reduced copy of an imported video's picture that one of them reads
(``screen``, see screen.py) and the speaker turns a model that tells voices apart found for
another model's transcript (``turns``, see turns.py), and the session's recap, which the summary
model writes (``recap``, see recap.py). The phone never writes that file, so even if the phone (or a sync
tool) overwrites session.json, the desktop's transcripts and names survive and are merged back in.

The slides found in a recording's kept picture (``slides`` in the sidecar, by recording) have
their pictures in a folder of the session's own, ``slides/slide-<recording number>-<batch>-<n>.jpg``.
They are the desktop's alone: the phone neither sends nor gets them, and its backups don't look
into folders within a session's. They outlive the kept picture they were found in, and stay
while a copy of ``session.json`` that lacks their recording is in place (the phone's own lacks
the recordings made on the desktop): they go when the recording is taken back
(``discard_recording``) or the session is deleted.
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np

from . import media, naming, recap, screen, stats
from . import sessionfmt as fmt
from .config import atomic_write_text
from .sessionfmt import AUDIO_NAME, PHOTO_NAME, BadInput

log = logging.getLogger(__name__)

SESSION_JSON = "session.json"
NOTES_MD = "notes.md"
SIDECAR = "audiocool-desktop.json"
PHONE_MODEL = "phone"
# A replacement audio file whose length differs by more than this is a different recording
# (e.g. the first upload was cut short), so a transcript of the old file no longer applies.
STALE_TRANSCRIPT_MS = 2000
# Voices the desktop finds get ids from here up. The app numbers its own from 0, a voice at a
# time, and doesn't know the desktop's: starting far above keeps the two from ever meeting.
DESKTOP_VOICE_ID = 1000
#: What the models can be given of a meeting recorded with the microphone beside it (``models_hear``):
#: both channels in step, the meeting's sound alone, or the microphone alone.
HEAR = ("both", "meeting", "mic")
#: Where a session's slides are kept (see above), and what their pictures are called: a batch is
#: the slides of one finding, so that those found again never take the names of those they replace.
SLIDES_DIR = "slides"
SLIDE_NAME = re.compile(r"slide-\d+-[0-9a-f]{8}-\d{1,5}\.jpg")
#: Most characters of the words kept for one slide.
SLIDE_TEXT_CHARS = 20_000


class NotFound(LookupError):
    """Unknown session, recording or file; the API turns it into a 404 response."""


def new_sidecar() -> dict:
    return {"version": 1, "transcripts": {}, "audio": {}}


def clean_sidecar(raw: Any) -> dict:
    """A sidecar read from disk, keeping only well-formed parts (it may be hand-edited or old)."""
    out = new_sidecar()
    if not isinstance(raw, dict):
        return out
    for key, value in raw.items():
        if key not in ("transcripts", "audio", "title", "import", "names", "screen", "turns", "slides"):
            out[key] = value
    transcripts = raw.get("transcripts")
    if isinstance(transcripts, dict):
        for rid, t in transcripts.items():
            if not (isinstance(t, dict) and isinstance(t.get("model"), str)):
                continue
            try:
                segments = fmt.validate_transcript(t.get("segments"), "segments", repair_timing=True)
            except BadInput:
                continue
            record = {**t, "segments": segments}
            # Who spoke each line goes to the phone as it is, and the app's decoder refuses a
            # session whose voices or turns aren't what it expects: unless both are, neither is kept.
            speakers, voices = _clean_speakers(record.pop("speakers", None), record.pop("voices", None))
            if speakers:
                record.update(speakers=speakers, voices=voices)
            out["transcripts"][str(rid)] = record
    if isinstance(raw.get("audio"), dict):
        out["audio"] = {k: v for k, v in raw["audio"].items() if isinstance(v, dict)}
    title = raw.get("title")
    if isinstance(title, dict) and isinstance(title.get("value"), str):
        out["title"] = title
    if isinstance(raw.get("import"), dict):
        out["import"] = raw["import"]
    names = naming.clean(raw.get("names"))
    if names is not None:
        out["names"] = names
    if isinstance(raw.get("screen"), dict):
        kept = {rec_id: info for rec_id, info in raw["screen"].items() if isinstance(info, dict) and info}
        if kept:
            out["screen"] = kept
    if isinstance(raw.get("turns"), dict):
        kept = {rec_id: heard for rec_id, heard in raw["turns"].items()
                if isinstance(heard, dict) and isinstance(heard.get("model"), str) and fmt.speaker_turns({"speakers": heard.get("turns")})}
        if kept:
            out["turns"] = kept
    if isinstance(raw.get("slides"), dict):
        # Each recording's record as it is, fields this version doesn't know included, so that a
        # newer version's survive this one: it is checked where it is read (Entry.slides).
        kept = {str(rec_id): found for rec_id, found in raw["slides"].items() if isinstance(found, dict)}
        if kept:
            out["slides"] = kept
    return out


def slide_pictures(sidecar: dict) -> set[str]:
    """The names of the pictures the sidecar's slides refer to, every recording's, whether this
    version takes the slide for a well-formed one or not."""
    found = sidecar.get("slides")
    return {item["file"] for record in (found.values() if isinstance(found, dict) else ()) if isinstance(record, dict)
            for item in (record.get("items") if isinstance(record.get("items"), list) else ())
            if isinstance(item, dict) and isinstance(item.get("file"), str) and SLIDE_NAME.fullmatch(item["file"])}


def _count(value: Any) -> int | None:
    """A whole number of 0 or more as JSON has it (not a bool), else None."""
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= fmt.MAX_MS else None


def clean_slides(raw: Any) -> dict | None:
    """What is kept of a recording's slides, keeping only well-formed slides (it may be
    hand-edited or damaged); None if it isn't a record of slides at all.

    ``{"at", "method", "frames", "stepMs", "reader", "textError", "items": [{"id", "t", "end",
    "shot", "box", "file", "width", "height", "again", "text"}, ...]}``: ``again`` is the ``id`` of
    the earlier slide that showed the same picture, or None; ``text`` the words read on it (on
    the first showing, for one shown again)."""
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
        return None
    items, ids = [], {}
    for item in raw["items"]:
        if not isinstance(item, dict):
            continue
        t, end, shot = _count(item.get("t")), _count(item.get("end")), _count(item.get("shot"))
        box = item.get("box")
        box = [int(v) for v in box] if isinstance(box, list) and len(box) == 4 and all(_count(v) is not None for v in box) else None
        sid, name = item.get("id"), item.get("file")
        if (t is None or end is None or not isinstance(sid, str) or not sid or sid in ids or not isinstance(name, str)
                or not SLIDE_NAME.fullmatch(name)):
            continue
        # A slide shown again points at an earlier one, and so at the first showing, which has no
        # ``again`` of its own.
        again = item.get("again")
        again = (ids[again] or again) if isinstance(again, str) and again in ids else None
        ids[sid] = again
        text = item.get("text") if isinstance(item.get("text"), str) else ""
        if again is not None:
            text = next(first["text"] for first in items if first["id"] == again)  # a slide shown again has the words of the first
        items.append({"id": sid, "t": t, "end": max(end, t), "shot": shot if shot is not None else t, "box": box, "file": name,
                      "width": _count(item.get("width")) or 0, "height": _count(item.get("height")) or 0,
                      "again": again, "text": text[:SLIDE_TEXT_CHARS]})
    return {"at": _count(raw.get("at")) or 0, "method": raw.get("method") if isinstance(raw.get("method"), str) else None,
            "frames": _count(raw.get("frames")), "stepMs": _count(raw.get("stepMs")),
            "reader": raw.get("reader") if isinstance(raw.get("reader"), str) else None,
            "textError": raw.get("textError") if isinstance(raw.get("textError"), str) else None, "items": items}


def _clean_speakers(speakers: Any, voices: Any) -> tuple[list[list[int]], list[dict]]:
    """A desktop transcript's speaker turns and voices if they are well formed (every turn's
    voice among the voices, each voice there once), else nothing."""
    known = fmt.voices({"voices": voices})
    turns = fmt.speaker_turns({"speakers": speakers})
    ids = {v["id"] for v in known}
    if (not turns or not isinstance(speakers, list) or not isinstance(voices, list) or len(turns) != len(speakers)
            or len(known) != len(voices) or any(e < s or voice not in ids for s, e, voice in turns)):
        return [], []
    return [list(t) for t in turns], known


def _sidecar_on_disk(folder: Path) -> dict:
    """What the desktop already owns in ``folder``: its sidecar, or a new one if it has none.

    A sidecar that can't be read is never taken for an empty one, which the next write would put
    in its place. An I/O error is raised, so that the caller writes nothing and the folder is
    tried again later; a file whose content is damaged is set aside under a name that keeps it.
    """
    path = folder / SIDECAR
    try:
        raw = _read_json(path)
        if not isinstance(raw, dict):
            raise ValueError("not a JSON object")
    except FileNotFoundError:
        return new_sidecar()
    except ValueError as e:
        aside = _set_aside(path)
        log.warning("%s in %s is damaged (%s): kept as %s, and a new one started", SIDECAR, folder.name, e, aside.name)
        return new_sidecar()
    return clean_sidecar(raw)


def _set_aside(path: Path) -> Path:
    """Renames a file out of the way, to a name next to it that isn't taken yet."""
    aside = path.with_name(f"{path.name}.bad")
    n = 2
    while aside.exists():
        aside = path.with_name(f"{path.name}.bad-{n}")
        n += 1
    os.replace(path, aside)
    return aside


def _read_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _stat_key(folder: Path) -> tuple:
    """Changes whenever session.json or the sidecar changes on disk."""
    try:
        st = (folder / SESSION_JSON).stat()
    except FileNotFoundError:
        return ()
    try:
        sc = (folder / SIDECAR).stat()
        sc_key = (sc.st_mtime_ns, sc.st_size)
    except FileNotFoundError:
        sc_key = (0, 0)
    return (st.st_mtime_ns, st.st_size) + sc_key


@dataclass
class Entry:
    """One session as loaded from its folder."""

    id: str
    folder: Path
    session: dict  # effective view: phone data with desktop transcripts and title merged in
    sidecar: dict
    key: tuple = ()
    _search: list | None = field(default=None, repr=False)
    _photos: list | None = field(default=None, repr=False)
    _statistics: dict | None = field(default=None, repr=False)
    _participants: dict | None = field(default=None, repr=False)

    def recording(self, rec_id: str) -> dict | None:
        return fmt.recording(self.session, rec_id)

    def desktop_transcript(self, rec_id: str) -> dict | None:
        return self.sidecar.get("transcripts", {}).get(rec_id)

    def transcript_models(self) -> dict[str, str]:
        """recording id -> id of the model that made the transcript the desktop holds for it.
        The live text of a stream isn't one: the transcript proper is still to be made."""
        return {rid: t["model"] for rid, t in self.sidecar.get("transcripts", {}).items()
                if self.recording(rid) and not t.get("live")}

    def model_names(self) -> dict[str, str]:
        return {rid: t.get("modelName") or t["model"] for rid, t in self.sidecar.get("transcripts", {}).items()}

    def limitations(self) -> dict[str, list[str]]:
        """recording id -> what to know about the model that made its transcript, as it was kept
        with the transcript (for the models that have something to say)."""
        out = {}
        for rid, t in self.sidecar.get("transcripts", {}).items():
            kept = t.get("limitations")
            lines = [line.strip() for line in kept if isinstance(line, str) and line.strip()] if isinstance(kept, list) else []
            if lines:
                out[rid] = lines
        return out

    def voice_ids(self) -> list[int]:
        return [v["id"] for v in fmt.voices(self.session)]

    def phone_names(self) -> dict[int, str]:
        """The names the phone has for the session's voices (not the desktop's own)."""
        phone = _phone_voices(self.session.get("voices"), self.sidecar)
        return {v["id"]: v["name"] for v in fmt.voices({"voices": phone}) if "name" in v}

    def who(self) -> dict[int, dict]:
        """Each voice's name with where it came from, the evidence and the suggestions (naming.resolve)."""
        return naming.resolve(self.sidecar, self.voice_ids(), self.phone_names())

    def screen_info(self, rec_id: str) -> dict | None:
        """What is kept of a recording's picture (screen.py), if its file is here."""
        info = self.sidecar.get("screen", {}).get(rec_id)
        if not isinstance(info, dict) or not screen.FILE_NAME.fullmatch(str(info.get("file"))):
            return None
        return info if (self.folder / info["file"]).is_file() else None

    def screen_file(self, rec_id: str) -> Path | None:
        info = self.screen_info(rec_id)
        return self.folder / info["file"] if info else None

    def screen_read(self, rec_id: str) -> dict | None:
        """What was read off a recording's picture (screenread.read): the timeline of whose tile
        was marked as speaking. It outlives the picture's file."""
        info = self.sidecar.get("screen", {}).get(rec_id)
        read = info.get("read") if isinstance(info, dict) else None
        return read if isinstance(read, dict) and isinstance(read.get("tiles"), list) else None

    def slides(self, rec_id: str) -> dict | None:
        """The slides found in a recording's picture (``clean_slides``), whether or not its
        copy is still kept; None if they haven't been looked for."""
        found = self.sidecar.get("slides")
        return clean_slides(found.get(rec_id)) if isinstance(found, dict) else None

    def slide_file(self, rec_id: str, name: str) -> Path | None:
        """The picture of one of a recording's slides, by its file's name, if it is here."""
        found = self.slides(rec_id)
        if found is None or not any(item["file"] == name for item in found["items"]):
            return None
        path = self.folder / SLIDES_DIR / name
        return path if path.is_file() else None

    def screen_frames(self, rec_id: str) -> Path | None:
        """The pictures a stream sent with a recording, still waiting to be made into its
        picture (screen.FrameFile), if there are any."""
        rec = self.recording(rec_id)
        path = self.folder / screen.frames_name_for(rec["file"]) if rec is not None else None
        return path if path is not None and path.is_file() and path.stat().st_size > 0 else None

    def stream_info(self, rec_id: str) -> dict | None:
        """What is kept about the stream a recording arrived as (``streams`` in the sidecar)."""
        streams = self.sidecar.get("streams")
        about = streams.get(rec_id) if isinstance(streams, dict) else None
        return about if isinstance(about, dict) else None

    def channel_roles(self, rec_id: str) -> list[str] | None:
        """What a recording's two channels are, where the stream it arrived as said so:
        ``["recorder", "meeting"]`` (the microphone of whoever recorded it and the sound of the
        meeting they were in), or the other way round."""
        roles = (self.stream_info(rec_id) or {}).get("channelRoles")
        if isinstance(roles, list) and sorted(str(role) for role in roles) == ["meeting", "recorder"]:
            return [str(role) for role in roles]
        return None

    def models_hear(self, rec_id: str) -> str | None:
        """For a recording whose two channels are the microphone and a meeting's sound: what the
        models are to hear of it (kept as ``hear`` with its stream; chosen when it is transcribed
        again), ``"both"`` (the two in step, channels.heard), ``"meeting"`` or ``"mic"`` (that
        channel alone). None for any other recording."""
        if self.channel_roles(rec_id) is None:
            return None
        hear = (self.stream_info(rec_id) or {}).get("hear")
        return hear if hear in HEAR else "both"

    def channel_lag(self, rec_id: str) -> dict | None:
        """How far apart a recording's two channels are, as measured for its audio as it is now
        (channels.lag_ms; kept as ``lag`` with its stream): ``{"ms": 480}``, how much later the
        meeting's sound is on its own channel than on the microphone, or ``{"ms": None}`` where
        the microphone holds no copy of it. None if it hasn't been measured, or the audio has
        changed since."""
        lag = (self.stream_info(rec_id) or {}).get("lag")
        rec = self.recording(rec_id) if isinstance(lag, dict) else None
        path = self.audio_file(rec) if rec is not None else None
        if path is None or lag.get("bytes") != path.stat().st_size:
            return None
        ms = lag.get("ms")
        return {"ms": ms if isinstance(ms, int) and not isinstance(ms, bool) else None}

    def audio_turns(self, rec_id: str) -> dict | None:
        """The speaker turns a model that tells voices apart found in a recording's sound, kept
        apart from any transcript: ``{"model", "modelName", "turns": [[start, end, voice], ...]}``."""
        return self.sidecar.get("turns", {}).get(rec_id)

    def participants(self) -> dict:
        """Who is in this session, for a list of sessions to say: the names in use, how many
        people its voices are (voices with one name are one), and how many names wait for a
        person's word (a room whose person isn't known, a name a machine only suggests)."""
        if self._participants is None:
            _, found = stats.people(self.session)
            resolved = self.who()
            asked = sum(1 for room in naming.rooms(resolved) if room["asked"]) + sum(1 for r in resolved.values() for c in r["suggestions"] if not c.get("room"))
            self._participants = {"names": [person["name"] for person in found.values() if person["named"]], "count": len(found), "toConfirm": asked}
        return self._participants

    def statistics(self) -> dict:
        """Who spoke how much in this session (stats.py): worked out once for the session as it
        is, from its transcripts and speaker turns, the turns a model heard in the sound and
        what was read off a meeting's screen."""
        if self._statistics is None:
            recs = self.session.get("recordings", [])
            evidence = naming.section(self.sidecar)["evidence"]
            screens = {r["id"]: {"tiles": self.screen_read(r["id"])["tiles"], "measured": evidence.get(r["id"], {}).get(naming.SCREEN)}
                       for r in recs if self.screen_read(r["id"]) is not None}
            try:
                self._statistics = stats.session_statistics(
                    self.session, durations={r["id"]: self.audio_duration_ms(r) for r in recs},
                    heard={r["id"]: self.audio_turns(r["id"]) for r in recs if self.audio_turns(r["id"])}, screens=screens)
            except Exception:  # noqa: BLE001 - the figures are an extra: a session is saved and shown without them
                log.exception("The statistics of session %s could not be worked out", self.id)
                self._statistics = stats.session_statistics({})
        return self._statistics

    def audio_file(self, rec: dict) -> Path | None:
        """The recording's audio on disk. While a renamed file (.aac -> .m4a) is still on its way,
        the old one with the same number stands in."""
        path = self.folder / rec["file"]
        if path.is_file():
            return path
        stem = Path(rec["file"]).stem
        for ext in (".m4a", ".aac"):
            alt = self.folder / f"{stem}{ext}"
            if alt.is_file():
                return alt
        return None

    def has_audio(self, rec: dict) -> bool:
        return (self.folder / rec["file"]).is_file()

    def audio_duration_ms(self, rec: dict) -> int:
        """Length of the recording: the phone's figure, else what the desktop measured."""
        d = int(rec.get("durationMs") or 0)
        if d > 0:
            return d
        cached = self.sidecar.get("audio", {}).get(rec["file"]) or {}
        return int(cached.get("durationMs") or 0)

    def photo_names(self) -> list[str]:
        """Photo files the session's notes refer to (safe names only)."""
        if self._photos is None:
            names: list[str] = []
            for note in self.session.get("notes", []):
                name = note.get("photo")
                if isinstance(name, str) and PHOTO_NAME.fullmatch(name) and name not in names:
                    names.append(name)
            self._photos = names
        return self._photos

    def photo_file(self, name: str) -> Path | None:
        if name not in self.photo_names():
            return None
        path = self.folder / name
        return path if path.is_file() else None

    def thumbnail(self) -> str | None:
        """The photo that stands for the session in lists, chosen as the app does: the note named
        by ``thumbnail``, else the first photo in timeline order (if its file is here)."""
        notes = [n for n in fmt.ordered_notes(self.session) if isinstance(n.get("photo"), str)]
        chosen = next((n for n in notes if n.get("id") == self.session.get("thumbnail")), None) or (notes[0] if notes else None)
        if chosen is None:
            return None
        return chosen["photo"] if self.photo_file(chosen["photo"]) else None


def merge(base: dict, sidecar: dict) -> dict:
    """The session as the desktop presents it: desktop transcripts, title edits and names win.

    ``transcriptModel`` (which the app also writes, for its own transcripts) is set to the model
    of the desktop's transcript where there is one, and left as the phone sent it elsewhere.

    A desktop transcript that says who spoke brings its speaker turns and voices, in the app's
    own shapes: the turns replace the recording's ``speakers`` and the voices join the session's
    ``voices``, after the phone's own. Turns that were made from a meeting's screen, not heard
    by a model, say so: ``"speakersFrom": "screen"`` on the recording.

    Every voice then carries the name it goes by (naming.py): one given in the web UI, else the
    phone's, else one a machine source is sure of. A machine's name is marked with where it came
    from, ``{"id": 1000, "name": "Ada Lovelace", "nameSource": "screen"}``, which the app
    ignores; a name without that mark is one a person gave. A voice that is one of several at
    one tile of a recorded meeting says whose tile: ``{"id": 1001, "room": "Ada Lovelace"}``.

    A recap the desktop made (recap.py) is the session's ``summary``, in the phone's shape and
    with the names the voices go by now; the phone's own summary gives way to it.
    """
    s = copy.deepcopy(base)
    title = sidecar.get("title")
    if isinstance(title, dict) and isinstance(title.get("value"), str):
        s["title"] = title["value"]
    transcripts = sidecar.get("transcripts", {})
    found: dict[int, dict] = {}
    for rec in s.get("recordings", []):
        d = transcripts.get(rec["id"])
        if d is not None:
            rec["transcript"] = copy.deepcopy(d["segments"])
            rec["transcriptModel"] = d["model"]
            rec.pop("speakersFrom", None)
            if d.get("speakers"):
                rec["speakers"] = copy.deepcopy(d["speakers"])
                if isinstance(d.get("speakersFrom"), str):
                    rec["speakersFrom"] = d["speakersFrom"]  # not a model that heard them: the screen
                for voice in d.get("voices", []):
                    found.setdefault(voice["id"], copy.deepcopy(voice))
    # session.json on disk is this merged view, so it may hold the desktop's voices and names
    # already: what the phone itself has is that without them.
    phone = _phone_voices(s.get("voices"), sidecar)
    if isinstance(phone, list):
        s["voices"] = phone
    if found:
        # The phone may know one of the desktop's voices (from a backup, say) and have named it.
        phone = phone if isinstance(phone, list) else []
        for v in phone:
            if _phone_named(v, found):
                found[v["id"]]["name"] = v["name"]
        s["voices"] = [v for v in phone if _voice_id(v) not in found] + list(found.values())
    if isinstance(s.get("voices"), list):
        known = fmt.voices(s)
        found_out = naming.resolve(sidecar, [v["id"] for v in known], {v["id"]: v["name"] for v in known if "name" in v})
        seen: set[int] = set()
        for v in s["voices"]:
            voice = _voice_id(v)
            who = found_out.get(voice) if voice not in seen else None
            if who is not None and who["name"] and who["source"] != naming.PHONE:
                v["name"] = who["name"]
                if naming.is_machine(who["source"]):
                    v["nameSource"] = who["source"]
            if who is not None and who["room"]:
                v["room"] = who["room"]["name"]  # one of several voices at that name's tile
            seen.add(voice)
    recap.without(s)  # session.json on disk may hold the recap as it was merged in before
    summary = recap.summary_for(s, sidecar.get("recap"))
    if summary is not None:
        s["summary"] = summary
    return s


def _voice_id(voice: Any) -> int | None:
    """The id of an entry of a session's ``voices``, if it is one."""
    return voice["id"] if isinstance(voice, dict) and type(voice.get("id")) is int else None


def _phone_named(voice: Any, desktop: dict[int, dict]) -> bool:
    """True for a voice of the desktop's that carries a name the desktop's own record of it lacks:
    the phone's doing."""
    return _voice_id(voice) in desktop and "name" not in desktop[voice["id"]] and isinstance(voice.get("name"), str) and bool(voice["name"].strip())


def _phone_voices(voices: Any, sidecar: dict) -> Any:
    """A session's ``voices`` as the phone has them: without the names the desktop merged in.

    A name marked as a machine's goes. A voice named in the web UI gets back the name the
    phone had for it when it was (``phoneName``), or none. Anything that isn't a list of voices
    is the phone's as it is."""
    if not isinstance(voices, list):
        return voices
    given = naming.section(sidecar)["given"]
    out = []
    for v in voices:
        voice = _voice_id(v)
        if voice is not None and "room" in v:
            v = {k: value for k, value in v.items() if k != "room"}  # which tile a voice is at: the desktop's finding
        if voice is not None and ("nameSource" in v or str(voice) in given):
            v = {k: value for k, value in v.items() if k not in ("name", "nameSource")}
            before = naming.clean_name(given.get(str(voice), {}).get("phoneName"))
            if before:
                v["name"] = before
        out.append(v)
    return out


def _apply_names_rule(base: dict, sidecar: dict, from_phone: bool = False) -> bool:
    """Keeps a voice's name given on the desktop until the phone names the voice itself.

    As with titles: the sidecar remembers what the phone called the voice when the name was
    given, and if the phone now calls it something else again, that is the newer name and wins.
    ``from_phone`` says ``base`` is what the phone just sent (not a session.json read back,
    which may hold the desktop's own names): what the phone calls each voice is then brought up
    to date. Returns True if the sidecar changed.
    """
    names = sidecar.get("names")
    given = names.get("given") if isinstance(names, dict) else None
    if not isinstance(given, dict) or not given:
        return False
    said: dict[int, str] = {}
    for v in base.get("voices") if isinstance(base.get("voices"), list) else []:
        voice = _voice_id(v)
        if voice is not None and voice not in said and "nameSource" not in v:
            said[voice] = naming.clean_name(v.get("name"))
    changed = False
    for key in list(given):
        entry = given[key]
        if not isinstance(entry, dict) or not key.isdigit():
            continue
        now, mine, before = said.get(int(key), ""), naming.clean_name(entry.get("name")), naming.clean_name(entry.get("phoneName"))
        if now and not naming.same_name(now, mine) and not naming.same_name(now, before):
            del given[key]
            changed = True
        elif from_phone and now != before:
            # The phone has dropped its name for the voice, or has taken up the desktop's.
            entry.pop("phoneName", None)
            if now:
                entry["phoneName"] = now
            changed = True
    return changed


def turns_key(rec: dict) -> str:
    """Stands for a recording's speaker turns: what a machine source found about its voices
    holds for as long as this stays the same."""
    return hashlib.sha256(json.dumps(fmt.speaker_turns(rec)).encode()).hexdigest()[:16]


def _same_voices(old: list, new: list) -> dict[int, int]:
    """Which voice of a recording's new speaker turns each voice of its old ones is: the one
    that speaks at least four fifths of what it spoke, if the old one in turn speaks four fifths
    of what that one speaks. Transcribing a recording again mostly finds the same voices at the
    same moments, and then each is itself; a voice with no such counterpart (it is gone, or has
    been split in two, or joined with another) is not in the result."""
    step = 100  # ms
    cells = max([-(-end // step) for _, end, _ in list(old) + list(new)] or [0])

    def speech(turns: list) -> dict[int, np.ndarray]:
        out: dict[int, np.ndarray] = {}
        for start, end, voice in turns:
            out.setdefault(voice, np.zeros(cells, bool))[start // step:-(-end // step)] = True
        return out

    before, after = speech(old), speech(new)
    same = {}
    for was, a in before.items():
        for now, b in after.items():
            both = int((a & b).sum())
            if 5 * both >= 4 * int(a.sum()) and 5 * both >= 4 * int(b.sum()):
                same[was] = now
    return same


def _carry_names(sidecar: dict, old: dict | None, new: dict) -> None:
    """A recording has a new transcript: the names given to its voices (and the names they were
    said not to be) go to the voices of the new one that are the same, and are dropped for the
    voices that are gone."""
    names = sidecar.get("names")
    before = {v["id"] for v in (old or {}).get("voices", [])}
    if not isinstance(names, dict) or not before:
        return
    same = _same_voices((old or {}).get("speakers") or [], new.get("speakers") or [])
    for part in ("given", "rejected"):
        kept = names.get(part)
        if not isinstance(kept, dict):
            continue
        moved = {str(same[voice]): kept[str(voice)] for voice in sorted(before) if str(voice) in kept and voice in same}
        for voice in before:
            kept.pop(str(voice), None)
        kept.update(moved)


def _tidy_names(session: dict, sidecar: dict) -> bool:
    """Drops what the sidecar's ``names`` say about voices the session no longer has, and what
    a machine source found about speaker turns that have changed since (each finding says which
    turns it is about: ``turns``, see ``turns_key``). Returns True if the sidecar changed."""
    names = sidecar.get("names")
    if not isinstance(names, dict):
        return False
    changed = False
    voices = {str(v["id"]) for v in fmt.voices(session)}
    for part in ("given", "rejected"):
        kept = names.get(part)
        for key in [k for k in kept if k not in voices] if isinstance(kept, dict) else []:
            del kept[key]
            changed = True
    evidence = names.get("evidence")
    for rec_id in list(evidence) if isinstance(evidence, dict) else []:
        rec = fmt.recording(session, rec_id)
        key = turns_key(rec) if rec is not None and fmt.speaker_turns(rec) else None
        sources = evidence[rec_id] if isinstance(evidence[rec_id], dict) else {}
        for source in [source for source, found in sources.items() if not isinstance(found, dict) or found.get("turns") != key]:
            del sources[source]
            changed = True
        if not sources:
            del evidence[rec_id]
            changed = True
    refused = names.get("rejected")
    for key in [key for key, said in refused.items() if not said] if isinstance(refused, dict) else []:
        del refused[key]
        changed = True
    for part in [part for part in ("given", "rejected", "evidence") if part in names and not names[part]]:
        del names[part]
        changed = True
    if not names:
        del sidecar["names"]
    return changed


def _apply_title_rule(base_title: str, sidecar: dict) -> bool:
    """Keeps a title edited on the desktop until the phone renames the session itself.

    The sidecar remembers which phone title the edit replaced; if the phone now sends a different
    title, the phone's rename is newer and wins. Returns True if the sidecar changed.
    """
    t = sidecar.get("title")
    if not isinstance(t, dict):
        return False
    if base_title in (t.get("phoneTitle"), t.get("value")):
        return False
    sidecar.pop("title", None)
    return True


class Library:
    def __init__(self, root: Path, probe_duration: Callable[[Path], int] | None = None, keep_screen: Callable[[], bool] = lambda: True):
        """``keep_screen`` says whether an imported video's picture is kept, reduced (a setting)."""
        self.keep_screen = keep_screen
        self._lock = threading.RLock()
        self._import_lock = threading.Lock()  # media files are imported one at a time
        self._entries: dict[str, Entry] = {}
        self._by_folder: dict[Path, Entry] = {}
        self._last_scan = 0.0
        self._probe = probe_duration
        self.root = Path(root)
        self.set_root(self.root)

    # -- scanning ---------------------------------------------------------------------------

    def set_root(self, root: Path) -> None:
        with self._lock:
            self.root = Path(root).expanduser()
            self.root.mkdir(parents=True, exist_ok=True)
            self._entries.clear()
            self._by_folder.clear()
            self.refresh(force=True)

    def refresh(self, force: bool = False, max_age: float = 1.0) -> None:
        """Picks up sessions added, changed or removed on disk (e.g. by a backup sync)."""
        with self._lock:
            now = time.monotonic()
            if not force and now - self._last_scan < max_age:
                return
            self._last_scan = now
            found: dict[str, Entry] = {}
            by_folder: dict[Path, Entry] = {}
            try:
                dirs = [Path(d.path) for d in os.scandir(self.root) if d.is_dir() and not d.name.startswith(".")]
            except FileNotFoundError:
                self.root.mkdir(parents=True, exist_ok=True)
                dirs = []
            for folder in sorted(dirs):
                key = _stat_key(folder)
                if not key:
                    continue
                entry = self._by_folder.get(folder)
                if entry is None or entry.key != key:
                    entry = self._load(folder)
                    if entry is None:
                        continue
                by_folder[folder] = entry
                other = found.get(entry.id)
                if other is not None:
                    keep = entry if entry.session.get("updatedAt", 0) > other.session.get("updatedAt", 0) else other
                    log.warning("Session %s is in two folders (%s, %s); using %s", entry.id, other.folder.name, folder.name, keep.folder.name)
                    entry = keep
                found[entry.id] = entry
            self._entries = found
            self._by_folder = by_folder

    def _load(self, folder: Path) -> Entry | None:
        """Reads one session folder; a damaged one is skipped (and logged), never fatal."""
        try:
            base = fmt.validate_session(_read_json(folder / SESSION_JSON), repair_timing=True)
        except (OSError, ValueError) as e:
            log.warning("Skipping %s: unreadable session.json (%s)", folder, e)
            return None
        try:
            sidecar = _sidecar_on_disk(folder)
        except OSError as e:
            # Loaded without it, the session's next write would replace what the desktop owns here.
            log.warning("Skipping %s for now: unreadable %s (%s)", folder, SIDECAR, e)
            return None
        try:
            # (Both rules are applied: "or" would stop at the first that changed something.)
            changed = [_apply_title_rule(base.get("title", ""), sidecar), _apply_names_rule(base, sidecar)]
            if any(changed):
                self._write_sidecar(folder, sidecar)
            return Entry(id=base["id"], folder=folder, session=merge(base, sidecar), sidecar=sidecar, key=_stat_key(folder))
        except Exception as e:  # noqa: BLE001 - one bad folder mustn't take the library down
            log.warning("Skipping %s: %s", folder, e)
            return None

    def entries(self) -> list[Entry]:
        self.refresh()
        with self._lock:
            return list(self._entries.values())

    def get(self, session_id: str) -> Entry | None:
        with self._lock:
            entry = self._entries.get(session_id)
            if entry is not None:
                key = _stat_key(entry.folder)
                if key == entry.key:
                    return entry
                if key:
                    fresh = self._load(entry.folder)
                    if fresh is not None and fresh.id == session_id:
                        self._remember(fresh)
                        return fresh
            self.refresh(force=entry is not None)
            return self._entries.get(session_id)

    def require(self, session_id: str) -> Entry:
        entry = self.get(session_id)
        if entry is None:
            raise NotFound(f"no session {session_id}")
        return entry

    def _remember(self, entry: Entry) -> None:
        entry.key = _stat_key(entry.folder)
        entry._search = None
        entry._photos = None
        self._entries[entry.id] = entry
        self._by_folder[entry.folder] = entry

    # -- writing ----------------------------------------------------------------------------

    @staticmethod
    def _write_sidecar(folder: Path, sidecar: dict) -> None:
        atomic_write_text(folder / SIDECAR, json.dumps(sidecar, indent=2, ensure_ascii=False) + "\n")

    def _write(self, folder: Path, base: dict, sidecar: dict, sidecar_changed: bool = True) -> Entry:
        """Saves a session (phone data + sidecar) and regenerates notes.md."""
        effective = merge(base, sidecar)
        if _tidy_names(effective, sidecar):
            sidecar_changed, effective = True, merge(base, sidecar)
        entry = Entry(id=base["id"], folder=folder, session=effective, sidecar=sidecar)
        # Render first, so a problem shows up before anything is half-written.
        md = fmt.session_markdown(effective, include_transcript=True, model_names=entry.model_names(), limitations=entry.limitations(),
                                  statistics=entry.statistics())
        folder.mkdir(parents=True, exist_ok=True)
        if sidecar_changed or not (folder / SIDECAR).exists():
            self._write_sidecar(folder, sidecar)
        atomic_write_text(folder / SESSION_JSON, json.dumps(effective, indent=2, ensure_ascii=False) + "\n")
        md_path = folder / NOTES_MD
        try:
            unchanged = md_path.read_text(encoding="utf-8") == md
        except OSError:
            unchanged = False
        if not unchanged:
            atomic_write_text(md_path, md)
        self._remember(entry)
        return entry

    def _new_folder(self, session: dict) -> Path:
        folder = self.root / fmt.folder_name(session)
        n = 2
        while folder.exists() and (folder / SESSION_JSON).exists():
            try:
                if _read_json(folder / SESSION_JSON).get("id") == session["id"]:
                    return folder
            except (OSError, ValueError, AttributeError):
                pass
            folder = self.root / f"{fmt.folder_name(session)}-{n}"
            n += 1
        return folder

    def put_session(self, session: dict, files: dict[str, int]) -> list[str]:
        """Stores a session sent by the phone; returns the audio files it should upload.

        A file is needed when the phone offers it (it is in ``files``), the session references
        it, and the desktop doesn't have it at that size. Transcripts made on the desktop are kept.
        """
        with self._lock:
            entry = self.get(session["id"])
            if entry is not None:
                folder, sidecar = entry.folder, copy.deepcopy(entry.sidecar)
            else:
                # This may be a folder the library skipped as unreadable. What the desktop owns
                # there (its transcripts, corrections, a title edit) is kept, not started afresh.
                folder = self._new_folder(session)
                sidecar = _sidecar_on_disk(folder)
            _apply_title_rule(session.get("title", ""), sidecar)
            _apply_names_rule(session, sidecar, from_phone=True)
            entry = self._write(folder, session, sidecar)
            needed = []
            # Recordings, then (an extension of the API) photos attached to notes.
            for name in [r["file"] for r in session.get("recordings", [])] + entry.photo_names():
                if name not in files:
                    continue
                path = folder / name
                if not path.is_file() or path.stat().st_size != files[name]:
                    needed.append(name)
            self._remove_replaced_audio(folder, session)
            self._remove_unused_photos(entry)
            return needed

    @staticmethod
    def _remove_unused_photos(entry: Entry) -> None:
        """Deletes photos no note uses any more (e.g. deleted on the phone), as the app's backup does."""
        used = set(entry.photo_names())
        for path in entry.folder.iterdir():
            if PHOTO_NAME.fullmatch(path.name) and path.name not in used:
                log.info("Removing %s/%s (no note uses it)", entry.folder.name, path.name)
                path.unlink(missing_ok=True)

    def commit_photo(self, session_id: str, name: str, tmp: Path) -> None:
        """Moves an uploaded photo into place (atomically)."""
        with self._lock:
            entry = self.get(session_id)
            if entry is None or name not in entry.photo_names():
                tmp.unlink(missing_ok=True)
                raise NotFound(f"{name} is not a photo of session {session_id}")
            os.replace(tmp, entry.folder / name)

    def _remove_replaced_audio(self, folder: Path, session: dict) -> None:
        """Deletes audio the session no longer uses once its replacement is here (.aac -> .m4a)."""
        used = {r["file"] for r in session.get("recordings", [])}
        present_stems = {Path(n).stem for n in used if (folder / n).is_file()}
        for path in folder.iterdir():
            if AUDIO_NAME.fullmatch(path.name) and path.name not in used and path.stem in present_stems:
                log.info("Removing %s/%s (replaced)", folder.name, path.name)
                path.unlink(missing_ok=True)

    def _note_new_audio(self, sidecar: dict, folder: Path, rec: dict, duration: int) -> None:
        """Records a new audio file's length and drops a desktop transcript made of different audio."""
        name = rec["file"]
        st = (folder / name).stat()
        sidecar.setdefault("audio", {})[name] = {"size": st.st_size, "durationMs": duration}
        old = sidecar.get("transcripts", {}).get(rec["id"])
        if old and duration and old.get("audioDurationMs") and abs(duration - old["audioDurationMs"]) > STALE_TRANSCRIPT_MS:
            log.info("New audio for %s/%s is %d ms (transcript was of %d ms); dropping the old transcript",
                     folder.name, rec["id"], duration, old["audioDurationMs"])
            sidecar["transcripts"].pop(rec["id"], None)
            if isinstance(sidecar.get("turns"), dict):
                sidecar["turns"].pop(rec["id"], None)  # the speaker turns heard in the old audio

    def commit_audio(self, session_id: str, name: str, tmp: Path) -> None:
        """Moves a fully received upload into place (atomically) and tidies up after it."""
        duration = self._probe_safely(tmp)
        with self._lock:
            entry = self.get(session_id)
            rec = None if entry is None else next((r for r in entry.session["recordings"] if r["file"] == name), None)
            if entry is None or rec is None:
                tmp.unlink(missing_ok=True)
                raise NotFound(f"{name} is not part of session {session_id}")
            os.replace(tmp, entry.folder / name)
            sidecar = copy.deepcopy(entry.sidecar)
            self._note_new_audio(sidecar, entry.folder, rec, duration)
            base = self._base(entry)
            self._write(entry.folder, base, sidecar)
            self._remove_replaced_audio(entry.folder, base)

    def _probe_safely(self, path: Path) -> int:
        if self._probe is None:
            return 0
        try:
            return int(self._probe(path))
        except Exception as e:  # a bad file still gets stored; transcription will report the problem
            log.warning("Couldn't read the length of %s: %s", path.name, e)
            return 0

    @staticmethod
    def _base(entry: Entry) -> dict:
        """The phone's part of a session: the effective view minus what the sidecar contributes.

        Where a desktop transcript replaced the phone's, the phone's version isn't kept, so the
        recording has no transcript of its own until the phone sends one again. The same goes for
        the speaker turns of a desktop transcript that has them, and its voices leave the session,
        except one the phone has named: that name is the phone's. The names the desktop merged
        into the voices (given in the web UI, or a machine's) leave too, and so does a summary
        that is the desktop's recap (the phone's own, which it replaced, isn't kept).
        """
        base = copy.deepcopy(entry.session)
        recap.without(base)
        if isinstance(base.get("voices"), list):
            base["voices"] = _phone_voices(base["voices"], entry.sidecar)
        owned = entry.sidecar.get("transcripts", {})
        found: dict[int, dict] = {}
        for rec in base.get("recordings", []):
            d = owned.get(rec["id"])
            if d is not None:
                rec.pop("transcript", None)
                rec.pop("transcriptModel", None)
                if d.get("speakers"):
                    rec.pop("speakers", None)
                    rec.pop("speakersFrom", None)
                    found.update((voice["id"], voice) for voice in d.get("voices", []))
        if found and isinstance(base.get("voices"), list):
            base["voices"] = [v for v in base["voices"] if _voice_id(v) not in found or _phone_named(v, found)]
            if not base["voices"]:
                del base["voices"]  # as the app writes a session nobody has sorted by voice
        return base

    def set_transcript(self, session_id: str, rec_id: str, segments: list[dict], model: str, model_name: str,
                       line_voices: list[int | None] | None = None, speakers_from: str | None = None, **meta: Any) -> None:
        """Saves a transcript made on the desktop; it replaces the phone's from now on.

        ``line_voices``, from a model that tells speakers apart, says who spoke each segment: a
        number for each one, the same number for the same voice (None: nobody that was heard).
        The transcript then keeps a speaker turn for each such line and the voices heard, in
        the shapes the app uses for them.
        ``speakers_from`` says what told the speakers apart when it wasn't the model ("screen").
        The names given to the voices of the transcript this replaces go to the same voices of
        this one (``_carry_names``).
        """
        with self._lock:
            entry = self.require(session_id)
            if entry.recording(rec_id) is None:
                raise NotFound(f"no recording {rec_id} in session {session_id}")
            if not isinstance(model, str) or not model.strip():
                raise BadInput("transcript model must be a nonempty string")
            if not isinstance(model_name, str):
                raise BadInput("transcript model name must be a string")
            transcript = {
                **copy.deepcopy(meta),
                "model": model,
                "modelName": model_name,
                "origin": "desktop",
                "createdAt": fmt.now_ms(),
                "edited": False,
                "segments": fmt.validate_transcript(segments),
            }
            for key in ("speakers", "voices", "speakersFrom"):  # only ever made here, from line_voices
                transcript.pop(key, None)
            if line_voices is not None:
                self._add_speakers(entry, rec_id, transcript, line_voices, speakers_from)
            # Engines may supply extra model/provenance metadata. Check it before any disk
            # write, and keep reserved ownership fields authoritative over extra metadata.
            try:
                json.dumps(transcript, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise BadInput("transcript metadata must contain finite JSON values") from exc
            sidecar = copy.deepcopy(entry.sidecar)
            _carry_names(sidecar, sidecar.get("transcripts", {}).get(rec_id), transcript)
            sidecar.setdefault("transcripts", {})[rec_id] = transcript
            self._write(entry.folder, self._base(entry), sidecar)

    def _add_speakers(self, entry: Entry, rec_id: str, transcript: dict, line_voices: list[int | None], source: str | None) -> None:
        """Gives a transcript record its speaker turns (one for each line that is somebody's)
        and voices. A line whose voice is None is nobody's: it gets no turn, and no voice is
        made for it."""
        lines = transcript["segments"]
        if (not isinstance(line_voices, list) or len(line_voices) != len(lines)
                or not all(v is None or (isinstance(v, int) and not isinstance(v, bool) and v >= 0) for v in line_voices)):
            raise BadInput("line_voices must give a voice number, or null, for every transcript line")
        heard = [v for v in line_voices if v is not None]
        if heard:
            ids = self._new_voice_ids(entry, rec_id, heard)
            transcript["speakers"] = [[seg["s"], seg["e"], ids[v]] for seg, v in zip(lines, line_voices) if v is not None]
            transcript["voices"] = [{"id": i} for i in ids.values()]
            if source:
                transcript["speakersFrom"] = source

    def set_speakers(self, session_id: str, rec_id: str, segments: list[dict], line_voices: list[int | None], source: str, created_at: int) -> bool:
        """Tells apart the speakers of a transcript the desktop made that doesn't (or whose
        speakers were told apart this way before): its lines become ``segments``, the same words
        cut where the speaker changes, and ``line_voices`` says who spoke each. ``source`` is
        what told them apart: "screen", or the model whose turns they are. Nothing happens, and
        False is returned, if the transcript made at ``created_at`` isn't the one there now, or
        if the model that wrote it heard its speakers itself."""
        with self._lock:
            entry = self.require(session_id)
            old = entry.desktop_transcript(rec_id)
            if old is None or old.get("live") or old.get("createdAt") != created_at or (old.get("speakers") and not old.get("speakersFrom")):
                return False
            new = {k: copy.deepcopy(v) for k, v in old.items() if k not in ("speakers", "voices", "speakersFrom")}
            new["segments"] = fmt.validate_transcript(segments)
            self._add_speakers(entry, rec_id, new, line_voices, source)
            sidecar = copy.deepcopy(entry.sidecar)
            _carry_names(sidecar, old, new)
            sidecar["transcripts"][rec_id] = new
            self._write(entry.folder, self._base(entry), sidecar)
            return True

    @staticmethod
    def _new_voice_ids(entry: Entry, rec_id: str, line_voices: list[int]) -> dict[int, int]:
        """Ids for the voices of a new transcript of ``rec_id``, in the order they are first heard
        (the app calls an unnamed voice "Speaker 2" by where its id falls among the session's).
        They are the first ones free that no other voice of the session has, the phone's or
        another recording's: transcribing a recording again gives its voices the ids they had."""
        replaced = {v["id"] for v in (entry.desktop_transcript(rec_id) or {}).get("voices", [])}
        taken = {v["id"] for v in fmt.voices(entry.session)} - replaced
        ids: dict[int, int] = {}
        free = DESKTOP_VOICE_ID
        for voice in line_voices:
            if voice not in ids:
                while free in taken:
                    free += 1
                ids[voice] = free
                free += 1
        if free - 1 > fmt.VOICE_ID_MAX:
            raise BadInput("this session has no voice ids left")
        return ids

    def edit_transcript_line(self, session_id: str, rec_id: str, index: int, text: str, start_ms: int | None = None) -> dict:
        """Corrects one transcript line from the web UI. Editing the phone's transcript makes it a
        desktop-owned copy (still labelled with the phone's model), so the correction survives the
        next sync and goes back to the phone."""
        with self._lock:
            entry = self.require(session_id)
            rec = entry.recording(rec_id)
            if rec is None:
                raise NotFound(f"no recording {rec_id} in session {session_id}")
            sidecar = copy.deepcopy(entry.sidecar)
            record = sidecar.setdefault("transcripts", {}).get(rec_id)
            if record is None:
                if not rec.get("transcript"):
                    raise NotFound("this recording has no transcript")
                phone_model = rec.get("transcriptModel") if isinstance(rec.get("transcriptModel"), str) else None
                record = {"model": phone_model or PHONE_MODEL, "modelName": "Phone", "origin": "phone",
                          "createdAt": fmt.now_ms(), "segments": copy.deepcopy(rec["transcript"])}
                sidecar["transcripts"][rec_id] = record
            segs = record["segments"]
            if not 0 <= index < len(segs):
                raise BadInput("no such transcript line")
            if start_ms is not None and segs[index]["s"] != start_ms:
                raise BadInput("the transcript changed; reload and try again")
            corrected = text.strip()
            if corrected != segs[index]["t"]:
                # A text edit is not a new alignment, even when its word count is unchanged.
                segs[index].pop("w", None)
                segs[index].pop("we", None)
                segs[index].pop("timingEstimated", None)
            segs[index]["t"] = corrected
            record["edited"] = True
            record["editedAt"] = fmt.now_ms()
            self._write(entry.folder, self._base(entry), sidecar)
            return segs[index]

    def rename(self, session_id: str, title: str) -> None:
        title = title.strip()
        if not title:
            raise BadInput("the title can't be empty")
        with self._lock:
            entry = self.require(session_id)
            sidecar = copy.deepcopy(entry.sidecar)
            previous = sidecar.get("title")
            phone_title = previous.get("phoneTitle") if isinstance(previous, dict) else entry.session.get("title", "")
            sidecar["title"] = {"value": title, "phoneTitle": phone_title}
            base = self._base(entry)
            self._write(entry.folder, base, sidecar)

    def set_recap(self, session_id: str, found: dict | None) -> None:
        """Keeps a session's recap (recap.py; ``None``: forgets it). The action items somebody
        marked as done in the recap it replaces are still done in it (``recap.carried``).

        The recap's title becomes the session's while the session has none of its own: while
        it is called after the file it was imported from, or after its date, and nobody has
        renamed it. Such a title is kept like one edited here (and marked as the recap's), so
        it stays until the phone renames the session, and follows the recap until you do."""
        with self._lock:
            entry = self.require(session_id)
            sidecar = copy.deepcopy(entry.sidecar)
            if found is None:
                sidecar.pop("recap", None)
            else:
                made = recap.summary_for(entry.session, found)
                if made is None:
                    raise BadInput("that is not a recap")
                # What somebody marked as done in the recap before this one is still done in it.
                sidecar["recap"] = recap.carried(copy.deepcopy(found), entry.sidecar.get("recap"))
                title = sidecar.get("title")
                if made.get("title") and isinstance(title, dict) and title.get("from") == "recap":
                    title["value"] = made["title"]
                elif made.get("title") and not isinstance(title, dict) and recap.stand_in_title(entry.session.get("title", ""), sidecar):
                    sidecar["title"] = {"value": made["title"], "phoneTitle": entry.session.get("title", ""), "from": "recap"}
            self._write(entry.folder, self._base(entry), sidecar)

    def mark_action(self, session_id: str, action: str, done: bool) -> None:
        """Marks an action item of a session's recap as done, as of now, or as not done after
        all. The mark is somebody's word and is kept with the item, in the sidecar."""
        with self._lock:
            entry = self.require(session_id)
            kept = recap.marked(entry.sidecar.get("recap"), action, fmt.now_ms() if done else None)
            if kept is None:
                raise NotFound(f"no action item {action!r} in session {session_id}")
            sidecar = copy.deepcopy(entry.sidecar)
            sidecar["recap"] = kept
            self._write(entry.folder, self._base(entry), sidecar)

    # -- who is who (naming.py) --------------------------------------------------------------

    def _names_of(self, session_id: str, voice: int | None = None) -> tuple[Entry, dict, dict]:
        """A session, a copy of its sidecar to change, and that copy's ``names``."""
        entry = self.require(session_id)
        if voice is not None and voice not in entry.voice_ids():
            raise NotFound(f"no voice {voice} in session {session_id}")
        sidecar = copy.deepcopy(entry.sidecar)
        if not isinstance(sidecar.get("names"), dict):
            sidecar["names"] = {}
        return entry, sidecar, sidecar["names"]

    def name_voice(self, session_id: str, voice: int, name: str, person: str | None = None, source: str | None = None) -> None:
        """Gives a voice a name, as a person does in the web UI. ``person`` is who it is in the
        voice library; ``source`` the machine source of a suggestion that was accepted.

        The name is the desktop's: it is kept in the sidecar with what the phone called the
        voice at the time, and stays until the phone gives the voice another name itself."""
        name = naming.clean_name(name)
        if not name:
            raise BadInput("the name can't be empty")
        with self._lock:
            entry, sidecar, names = self._names_of(session_id, voice)
            record: dict[str, Any] = {"name": name, "at": fmt.now_ms()}
            if person:
                record["person"] = person
            if source in naming.MACHINES:
                record["from"] = source
            phone = entry.phone_names().get(voice)
            if phone:
                record["phoneName"] = phone
            names.setdefault("given", {})[str(voice)] = record
            # A name given is no longer one the voice was said not to be.
            refused = names.get("rejected", {}).get(str(voice))
            if refused:
                names["rejected"][str(voice)] = [r for r in refused if not naming.same_name(r, name)]
            self._write(entry.folder, self._base(entry), sidecar)

    def clear_voice_name(self, session_id: str, voice: int) -> None:
        """Takes back the name given to a voice in the web UI. What the phone or a machine
        source calls it shows again, if they call it anything."""
        with self._lock:
            entry, sidecar, names = self._names_of(session_id, voice)
            if names.get("given", {}).pop(str(voice), None) is not None:
                self._write(entry.folder, self._base(entry), sidecar)

    def reject_voice_name(self, session_id: str, voice: int, name: str) -> None:
        """Says a voice is not ``name``: no machine source applies or suggests it for that voice again."""
        name = naming.clean_name(name)
        if not name:
            raise BadInput("the name can't be empty")
        with self._lock:
            entry, sidecar, names = self._names_of(session_id, voice)
            refused = names.setdefault("rejected", {}).setdefault(str(voice), [])
            if not any(naming.same_name(r, name) for r in refused):
                refused.append(name)
            if naming.same_name(names.get("given", {}).get(str(voice), {}).get("name"), name):
                del names["given"][str(voice)]
            self._write(entry.folder, self._base(entry), sidecar)

    def set_evidence(self, session_id: str, rec_id: str, source: str, found: dict | None, turns: str | None = None) -> None:
        """Keeps what a machine source found about a recording's voices (``None``: forgets it).
        ``turns`` stands for the speaker turns it looked at (``turns_key``): if the recording's
        turns are others by now, the finding is about voices that are gone and isn't kept."""
        if source not in naming.MACHINES:
            raise BadInput(f"unknown source {source!r}")
        with self._lock:
            entry, sidecar, names = self._names_of(session_id)
            if entry.recording(rec_id) is None:
                raise NotFound(f"no recording {rec_id} in session {session_id}")
            sources = names.setdefault("evidence", {}).setdefault(rec_id, {})
            if found is None:
                sources.pop(source, None)
            else:
                sources[source] = {**copy.deepcopy(found), "turns": turns}
            self._write(entry.folder, self._base(entry), sidecar)

    def rename_person(self, person: str, name: str) -> int:
        """A person of the voice library has a new name: the voices given that person, and
        what matching found of them, are called it too. Returns how many sessions changed."""
        return self._each_person_mention(person, lambda record: record.update(name=name), keep_matches=True)

    def forget_person(self, person: str) -> int:
        """A person of the voice library is gone, with their prints: voices given that person
        keep the name as a plain one, and what matching found of them is dropped."""
        return self._each_person_mention(person, lambda record: record.pop("person", None), keep_matches=False)

    def rename_recorder(self, name: str | None, before: str | None = None) -> int:
        """The name set for the person who records meetings from the browser has changed from
        ``before`` to ``name`` (``None``: none, naming.RECORDER_LABEL): the voices the microphone
        says are that person's are called by it from now on, in every session. So is a voice
        whose suggestion from the microphone was accepted under the old name. A voice said not
        to be the person under the old name is said not to be them under the new one too. A
        name given to a voice by hand stays as it is. Returns how many sessions changed."""
        name, before = naming.clean_name(name) or None, naming.clean_name(before) or None
        old, new = before or naming.RECORDER_LABEL, name or naming.RECORDER_LABEL
        count = 0
        for found in self.entries():
            with self._lock:
                entry = self.get(found.id)
                if entry is None:
                    continue
                sidecar = copy.deepcopy(entry.sidecar)
                names = naming.section(sidecar)
                hit = False
                for sources in names["evidence"].values():
                    heard = sources.get(naming.MICROPHONE)
                    if heard is not None and (naming.clean_name(heard.get("name")) or None) != name:
                        heard.pop("name", None)
                        if name:
                            heard["name"] = name
                        hit = True
                for record in names["given"].values():
                    if record.get("from") == naming.MICROPHONE and naming.same_name(record.get("name"), old) and not naming.same_name(old, new):
                        record["name"] = new
                        hit = True
                for refused in names["rejected"].values():
                    if any(naming.same_name(r, old) for r in refused) and not any(naming.same_name(r, new) for r in refused):
                        refused.append(new)
                        hit = True
                if hit:
                    sidecar["names"] = names
                    self._write(entry.folder, self._base(entry), sidecar)
                    count += 1
        return count

    def _each_person_mention(self, person: str, change: Callable[[dict], Any], keep_matches: bool) -> int:
        count = 0
        for found in self.entries():
            with self._lock:
                entry = self.get(found.id)
                if entry is None:
                    continue
                sidecar = copy.deepcopy(entry.sidecar)
                names = naming.section(sidecar)
                hit = False
                for record in names["given"].values():
                    if record.get("person") == person:
                        change(record)
                        hit = True
                for sources in names["evidence"].values():
                    for voice in (sources.get(naming.VOICEPRINT, {}).get("voices") or {}).values():
                        matches = voice.get("matches") if isinstance(voice, dict) else None
                        for match in [m for m in matches if isinstance(m, dict) and m.get("person") == person] if isinstance(matches, list) else []:
                            hit = True
                            if keep_matches:
                                change(match)
                            else:
                                matches.remove(match)
                if hit:
                    sidecar["names"] = names
                    self._write(entry.folder, self._base(entry), sidecar)
                    count += 1
        return count

    def set_audio_turns(self, session_id: str, rec_id: str, heard: dict | None) -> None:
        """Keeps the speaker turns a model that tells voices apart found in a recording's sound
        (``None``: forgets them). They are kept apart from the transcript, whichever model
        writes that, and put onto its lines (turns.py)."""
        with self._lock:
            entry = self.require(session_id)
            if entry.recording(rec_id) is None:
                raise NotFound(f"no recording {rec_id} in session {session_id}")
            sidecar = copy.deepcopy(entry.sidecar)
            if heard is None:
                sidecar.get("turns", {}).pop(rec_id, None)
            else:
                sidecar.setdefault("turns", {})[rec_id] = copy.deepcopy(heard)
            if not sidecar.get("turns"):
                sidecar.pop("turns", None)
            self._write(entry.folder, self._base(entry), sidecar)

    def set_screen_read(self, session_id: str, rec_id: str, read: dict) -> None:
        """Keeps what was read off a recording's picture (screenread.read)."""
        with self._lock:
            entry = self.require(session_id)
            if entry.recording(rec_id) is None:
                raise NotFound(f"no recording {rec_id} in session {session_id}")
            sidecar = copy.deepcopy(entry.sidecar)
            kept = sidecar.setdefault("screen", {}).setdefault(rec_id, {})
            kept["read"] = copy.deepcopy(read)
            self._write(entry.folder, self._base(entry), sidecar)

    def set_screen_kept(self, session_id: str, rec_id: str, kept: dict) -> None:
        """Notes the reduced copy that was made of a recording's picture (screen.keep_frames),
        beside what was read off an earlier one, if anything was."""
        with self._lock:
            entry = self.require(session_id)
            if entry.recording(rec_id) is None:
                raise NotFound(f"no recording {rec_id} in session {session_id}")
            sidecar = copy.deepcopy(entry.sidecar)
            before = sidecar.setdefault("screen", {}).get(rec_id)
            sidecar["screen"][rec_id] = {**copy.deepcopy(kept), **({"read": before["read"]} if isinstance(before, dict) and "read" in before else {})}
            self._write(entry.folder, self._base(entry), sidecar)

    def set_slides(self, session_id: str, rec_id: str, found: dict) -> None:
        """Keeps the slides found in a recording's picture, in place of any found before: their
        record (``clean_slides``), whose pictures are already in the session's ``slides`` folder.
        The pictures no recording's slides use any more are deleted then. NotFound if the
        recording is gone, and nothing is kept."""
        with self._lock:
            entry = self.require(session_id)
            if entry.recording(rec_id) is None:
                raise NotFound(f"no recording {rec_id} in session {session_id}")
            sidecar = copy.deepcopy(entry.sidecar)
            sidecar.setdefault("slides", {})[rec_id] = copy.deepcopy(found)
            entry = self._write(entry.folder, self._base(entry), sidecar)
            self._remove_unused_slides(entry)

    @staticmethod
    def _remove_unused_slides(entry: Entry) -> None:
        """Deletes the pictures of slides the sidecar doesn't refer to (those found before they
        were found again, or left by a job that was stopped). The slides of a recording that a
        copy of ``session.json`` lacks for now are referred to all the same. Only a job that
        finds slides calls this, and those run one at a time: no other is halfway through then."""
        folder = entry.folder / SLIDES_DIR
        used = slide_pictures(entry.sidecar)
        try:
            names = [path.name for path in folder.iterdir()]
        except FileNotFoundError:
            return
        for name in names:
            if SLIDE_NAME.fullmatch(name) and name not in used:
                (folder / name).unlink(missing_ok=True)
        if not used:
            with contextlib.suppress(OSError):
                folder.rmdir()  # only if it is empty: nothing of anybody else's is touched

    def drop_screen(self, session_id: str, rec_id: str) -> None:
        """Deletes the copy kept of a recording's picture. What was read from it stays, and so
        do the slides found in it."""
        with self._lock:
            entry = self.require(session_id)
            info = entry.sidecar.get("screen", {}).get(rec_id)
            if not isinstance(info, dict) or "file" not in info:
                raise NotFound("no picture of this recording is kept")
            if screen.FILE_NAME.fullmatch(str(info["file"])):
                (entry.folder / info["file"]).unlink(missing_ok=True)
            sidecar = copy.deepcopy(entry.sidecar)
            sidecar["screen"][rec_id] = {k: v for k, v in info.items() if k == "read"}
            if not sidecar["screen"][rec_id]:
                del sidecar["screen"][rec_id]
            if not sidecar["screen"]:
                del sidecar["screen"]
            self._write(entry.folder, self._base(entry), sidecar)

    def delete(self, session_id: str) -> None:
        with self._lock:
            entry = self.require(session_id)
            shutil.rmtree(entry.folder)
            self._entries.pop(session_id, None)
            self._by_folder.pop(entry.folder, None)

    # -- recordings that arrive as streams (see streams.py) ---------------------------------
    #
    # The sidecar's ``streams`` says, for each recording that arrived as a stream, what sent it
    # and in what form, and whether the stream is still running ("live") or has ended.

    def start_recording(self, session_id: str | None, stream: dict, title: str | None = None) -> tuple[Entry, dict]:
        """Adds a recording that is about to arrive as a stream, to ``session_id`` or else to a
        new session; returns the session and the recording.

        The session looks as the phone's does while it records: the new recording is
        ``recording-N.aac`` with no length yet. ``stream`` (what is sending it, and in what
        form) is kept in the sidecar under ``streams`` with the state ``live`` until the stream
        ends, which is how a recording that a stopped server left unfinished is found again.
        """
        now = fmt.now_ms()
        with self._lock:
            if session_id is None:
                while True:
                    sid = secrets.token_hex(6)  # 12 hex digits, like the phone's ids
                    folder = self.root / fmt.folder_name({"id": sid, "createdAt": now})
                    if sid not in self._entries and not folder.exists():
                        break
                base = fmt.validate_session({
                    "version": 1, "id": sid, "title": title or fmt.default_title(now), "createdAt": now,
                    "updatedAt": now, "recordings": [], "notes": [],
                })
                sidecar = new_sidecar()
            else:
                entry = self.require(session_id)
                folder, base, sidecar = entry.folder, self._base(entry), copy.deepcopy(entry.sidecar)
            # The next number no recording of this session has had, as the phone picks it.
            n = len(base["recordings"]) + 1
            stems = {Path(r["file"]).stem for r in base["recordings"]}
            while f"recording-{n}" in stems or any((folder / f"recording-{n}{ext}").exists() for ext in (".aac", ".m4a")):
                n += 1
            ids = {r["id"] for r in base["recordings"]}
            rec_id = next(i for i in iter(lambda: secrets.token_hex(6), None) if i not in ids)
            rec = {"id": rec_id, "file": f"recording-{n}.aac", "createdAt": now, "durationMs": 0}
            base["recordings"].append(rec)
            base["updatedAt"] = max(now, base.get("updatedAt", 0))
            streams = sidecar.get("streams")
            sidecar["streams"] = {**(streams if isinstance(streams, dict) else {}),
                                  rec_id: {**stream, "state": "live", "startedAt": now, "newSession": session_id is None}}
            entry = self._write(folder, base, sidecar)
            return entry, copy.deepcopy(rec)

    def unfinished_streams(self) -> list[tuple[Entry, str, dict]]:
        """Recordings whose stream never ended, across the library: the session, the recording's
        id and what ``start_recording`` kept about the stream."""
        found = []
        for entry in self.entries():
            streams = entry.sidecar.get("streams")
            for rec_id, stream in (streams.items() if isinstance(streams, dict) else ()):
                if isinstance(stream, dict) and stream.get("state") == "live" and entry.recording(rec_id) is not None:
                    found.append((entry, rec_id, copy.deepcopy(stream)))
        return found

    def update_stream(self, session_id: str, rec_id: str, **values: Any) -> None:
        """Changes what the sidecar keeps about a recording's stream."""
        with self._lock:
            entry = self.require(session_id)
            sidecar = copy.deepcopy(entry.sidecar)
            stream = sidecar.get("streams", {}).get(rec_id) if isinstance(sidecar.get("streams"), dict) else None
            if not isinstance(stream, dict):
                raise NotFound(f"no stream for recording {rec_id} in session {session_id}")
            stream.update(copy.deepcopy(values))
            self._write(entry.folder, self._base(entry), sidecar)

    def set_live_text(self, session_id: str, rec_id: str, segments: list[dict], model: str, model_name: str,
                      duration_ms: int, device: str | None = None) -> None:
        """Saves what a stream has so far: the lines its live text has settled, as the
        recording's transcript until the real one is made, and how long the recording is by now.

        The transcript is marked ``live``. It shows wherever a transcript does, but it doesn't
        count as one the desktop made (``Entry.transcript_models``), and it never replaces one.
        """
        with self._lock:
            entry = self.require(session_id)
            rec = entry.recording(rec_id)
            if rec is None:
                raise NotFound(f"no recording {rec_id} in session {session_id}")
            sidecar = copy.deepcopy(entry.sidecar)
            old = sidecar.setdefault("transcripts", {}).get(rec_id)
            if segments and (old is None or old.get("live")):
                sidecar["transcripts"][rec_id] = {
                    "model": model, "modelName": model_name, "origin": "desktop", "live": True, "device": device,
                    "createdAt": old["createdAt"] if old else fmt.now_ms(), "edited": False,
                    "segments": fmt.validate_transcript(segments),
                }
            path = entry.folder / rec["file"]
            size = path.stat().st_size if path.is_file() else 0
            sidecar.setdefault("audio", {})[rec["file"]] = {"size": size, "durationMs": duration_ms}
            self._write(entry.folder, self._base(entry), sidecar)

    def finish_recording(self, session_id: str, rec_id: str, file: str, duration_ms: int, closed: str) -> Entry:
        """A stream has ended and its audio is now ``file``, the .m4a made of its .aac: the
        recording gets that name and its length, as when the phone finishes one. ``closed``
        says what ended the stream."""
        now = fmt.now_ms()
        with self._lock:
            entry = self.require(session_id)
            base = self._base(entry)
            rec = fmt.recording(base, rec_id)
            if rec is None:
                raise NotFound(f"no recording {rec_id} in session {session_id}")
            sidecar = copy.deepcopy(entry.sidecar)
            sidecar.get("audio", {}).pop(rec["file"], None)
            rec["file"], rec["durationMs"] = file, duration_ms
            base["updatedAt"] = max(now, base.get("updatedAt", 0))
            stream = sidecar["streams"].get(rec_id) if isinstance(sidecar.get("streams"), dict) else None
            if isinstance(stream, dict):
                stream.update(state="ended", endedAt=now, closed=closed)
            self._note_new_audio(sidecar, entry.folder, rec, duration_ms)
            entry = self._write(entry.folder, base, sidecar)
            self._remove_replaced_audio(entry.folder, base)
            return entry

    def discard_recording(self, session_id: str, rec_id: str) -> bool:
        """Takes back a recording whose stream ended before any audio arrived. A session that
        was made for that stream and holds nothing else goes with it; returns whether the
        session is still there."""
        with self._lock:
            entry = self.require(session_id)
            base = self._base(entry)
            rec = fmt.recording(base, rec_id)
            if rec is None:
                return True
            sidecar = copy.deepcopy(entry.sidecar)
            streams = sidecar.get("streams") if isinstance(sidecar.get("streams"), dict) else {}
            stream = streams.pop(rec_id, None)
            base["recordings"].remove(rec)
            for note in base["notes"]:
                if note.get("recId") == rec_id:  # a note made during it stays, no longer linked
                    note.pop("recId", None)
                    note.pop("offsetMs", None)
            made_for_it = isinstance(stream, dict) and stream.get("newSession")
            if made_for_it and not base["recordings"] and not base["notes"]:
                self.delete(session_id)
                return False
            sidecar.get("transcripts", {}).pop(rec_id, None)
            sidecar.get("audio", {}).pop(rec["file"], None)
            # Its slides, were there any, go with it, pictures and all.
            found = sidecar.get("slides") if isinstance(sidecar.get("slides"), dict) else {}
            pictures = slide_pictures({"slides": {rec_id: found.pop(rec_id)}}) if rec_id in found else set()
            if isinstance(sidecar.get("slides"), dict) and not sidecar["slides"]:
                del sidecar["slides"]
            (entry.folder / rec["file"]).unlink(missing_ok=True)
            (entry.folder / screen.frames_name_for(rec["file"])).unlink(missing_ok=True)  # pictures of a recording that isn't one
            base["updatedAt"] = max(fmt.now_ms(), base.get("updatedAt", 0))
            self._write(entry.folder, base, sidecar)
            for name in pictures - slide_pictures(sidecar):  # once nothing refers to them
                (entry.folder / SLIDES_DIR / name).unlink(missing_ok=True)
            return True

    def add_note(self, session_id: str, text: str, rec_id: str | None = None, offset_ms: int | None = None) -> dict:
        """Adds a note to a session as the phone writes one: linked to a moment of a recording
        when ``rec_id`` and ``offset_ms`` say which."""
        now = fmt.now_ms()
        with self._lock:
            entry = self.require(session_id)
            if rec_id is not None and entry.recording(rec_id) is None:
                raise NotFound(f"no recording {rec_id} in session {session_id}")
            base = self._base(entry)
            ids = {n["id"] for n in base["notes"]}
            note = {"id": next(i for i in iter(lambda: secrets.token_hex(6), None) if i not in ids), "text": text, "createdAt": now}
            if rec_id is not None and offset_ms is not None:
                note.update(recId=rec_id, offsetMs=offset_ms)
            base["notes"].append(note)
            base["updatedAt"] = max(now, base.get("updatedAt", 0))
            self._write(entry.folder, base, copy.deepcopy(entry.sidecar), sidecar_changed=False)
            return copy.deepcopy(note)

    # -- importing --------------------------------------------------------------------------

    def import_folder(self, src: Path) -> str:
        """Imports one session folder in the backup layout. Returns 'added', 'updated' or 'unchanged'.

        The newer copy of the session (by updatedAt) wins, files included: audio and photos the
        library lacks are always copied, and ones it has at a different size are replaced only
        when the imported copy is the newer one. Transcripts made on the desktop are kept (unless
        the audio they were made from is replaced by a recording of a different length).
        """
        src = Path(src)
        try:
            session = fmt.validate_session(_read_json(src / SESSION_JSON), repair_timing=True)
        except (OSError, ValueError) as e:
            raise BadInput(f"{src.name}: unreadable session.json ({e})") from e

        def wanted(name: str, folder: Path, newer: bool) -> bool:
            s_path, d_path = src / name, folder / name
            if not s_path.is_file():
                return False
            return not d_path.is_file() or (newer and d_path.stat().st_size != s_path.stat().st_size)

        # 1. Decide what to copy (briefly holding the lock).
        with self._lock:
            entry = self.get(session["id"])
            if entry is not None and entry.folder.resolve() == src.resolve():
                return "unchanged"
            newer = entry is None or session.get("updatedAt", 0) > entry.session.get("updatedAt", 0)
            folder = entry.folder if entry is not None else self._new_folder(session)
            source = session if newer else entry.session
            audio = [r for r in source.get("recordings", []) if wanted(r["file"], folder, newer)]
            photos = [n for n in Entry(id=session["id"], folder=folder, session=source, sidecar={}).photo_names() if wanted(n, folder, newer)]
            # A session new to the library takes the sidecar that comes with it (below), and with
            # it the pictures of its slides, where they came along.
            slides = sorted(name for name in slide_pictures(_imported_sidecar(src)) if (src / SLIDES_DIR / name).is_file()) if entry is None else []
            folder.mkdir(parents=True, exist_ok=True)

        # 2. Copy next to their destination and measure the audio, without the lock: long .aac files
        #    take a while to read through, and the phone API shouldn't wait for that.
        staged: list[tuple[str, Path, dict | None, int]] = []
        staged_slides: list[tuple[str, Path]] = []
        try:
            for rec in audio:
                tmp = folder / f".{rec['file']}.{secrets.token_hex(6)}.part"
                shutil.copyfile(src / rec["file"], tmp)
                staged.append((rec["file"], tmp, rec, self._probe_safely(tmp)))
            for name in photos:
                tmp = folder / f".{name}.{secrets.token_hex(6)}.part"
                shutil.copyfile(src / name, tmp)
                staged.append((name, tmp, None, 0))
            if slides:
                (folder / SLIDES_DIR).mkdir(exist_ok=True)
            for name in slides:
                tmp = folder / SLIDES_DIR / f".{name}.{secrets.token_hex(6)}.part"
                shutil.copyfile(src / SLIDES_DIR / name, tmp)
                staged_slides.append((name, tmp))

            # 3. Put everything in place, against the session as it is now.
            with self._lock:
                entry = self.get(session["id"])
                if entry is None:
                    # ``folder`` may be one the library skipped as unreadable: what the desktop
                    # owns there is kept. Only a folder with nothing of its own takes the
                    # sidecar that comes with the import.
                    sidecar = _sidecar_on_disk(folder)
                    if sidecar == new_sidecar():
                        sidecar = _imported_sidecar(src)
                        for name, tmp in staged_slides:
                            os.replace(tmp, folder / SLIDES_DIR / name)
                        _keep_slides_here(folder, sidecar)
                    base, status, target = session, "added", folder
                else:
                    sidecar, target = copy.deepcopy(entry.sidecar), entry.folder
                    if session.get("updatedAt", 0) > entry.session.get("updatedAt", 0):
                        base, status = session, "updated"
                    else:
                        base, status = self._base(entry), "unchanged"
                _apply_title_rule(base.get("title", ""), sidecar)
                _apply_names_rule(base, sidecar, from_phone=base is session)
                for name, tmp, rec, duration in staged:
                    os.replace(tmp, target / name)
                    if rec is not None:
                        self._note_new_audio(sidecar, target, rec, duration)
                if status != "unchanged" or staged:
                    entry = self._write(target, base, sidecar)
                    self._remove_replaced_audio(target, base)
                    if base is session:
                        self._remove_unused_photos(entry)
                    if status == "unchanged":
                        status = "updated"
                return status
        finally:
            for _, tmp, _, _ in staged:
                tmp.unlink(missing_ok=True)
            for _, tmp in staged_slides:
                tmp.unlink(missing_ok=True)
            with contextlib.suppress(OSError):
                (folder / SLIDES_DIR).rmdir()  # made for pictures that weren't taken after all; only if it is empty

    def import_tree(self, src: Path, max_depth: int = 3) -> dict:
        """Imports every session folder found under ``src`` (a backup folder, or one session)."""
        src = Path(src).expanduser()
        if not src.is_dir():
            raise BadInput(f"{src} is not a folder")
        result: dict[str, Any] = {"added": 0, "updated": 0, "unchanged": 0, "errors": [], "sessions": []}
        for folder in _session_folders(src, max_depth):
            try:
                status = self.import_folder(folder)
                result[status] += 1
                result["sessions"].append({"folder": folder.name, "status": status})
            except Exception as e:  # noqa: BLE001 - report it and go on with the other sessions
                log.warning("Couldn't import %s: %s", folder, e)
                result["errors"].append(f"{folder.name}: {e}")
        if not result["sessions"] and not result["errors"]:
            raise BadInput("no sessions found (looking for folders that contain session.json)")
        return result

    def import_media(self, src: Path, name: str | None = None, modified_ms: int | None = None, move: bool = False) -> tuple[Entry, bool]:
        """Makes a session of an audio or video file; returns it, and whether it is new.

        The session is what the phone would have sent had it made the recording: one recording,
        no notes, the file's name as the title. It dates from when the media says it was created,
        else from when the file was last modified (``modified_ms`` for an upload, which has no
        date of its own). The sidecar says where the audio came from and how it was stored (see
        media.py) and, for a video, what is kept of its picture (``screen``, see screen.py). A
        file imported before (same SHA-256) gives the session it made then.
        ``move`` lets a temporary ``src`` be moved into the library instead of copied.
        """
        src = Path(src)
        name = media.file_name(src.name if name is None else name)
        info = media.probe(src)
        digest, stat = media.sha256(src), src.stat()
        if modified_ms is None:
            modified_ms = int(stat.st_mtime * 1000)
        created = info.created_ms if info.created_ms is not None else max(modified_ms, 0)
        # One at a time: the same file sent twice at once waits here and finds the first's session.
        with self._import_lock:
            with self._lock:
                existing = self._imported(digest)
                if existing is not None:
                    return existing, False
                while True:
                    sid = secrets.token_hex(6)  # 12 hex digits, like the phone's ids
                    folder = self.root / fmt.folder_name({"id": sid, "createdAt": created})
                    if sid not in self._entries and not folder.exists():
                        break
                folder.mkdir(parents=True)
            # Copying or encoding takes a while and needs no lock: a folder without session.json
            # isn't a session yet.
            try:
                file, how = media.store(src, folder, info, move=move)
                kept = info if how == media.COPIED else media.probe(folder / file)
                # Of a video, the picture too, much reduced: who speaks can be read from a meeting's screen.
                picture = screen.keep(src, folder / screen.name_for(file)) if not info.audio_only and self.keep_screen() else None
                rec = {"id": secrets.token_hex(6), "file": file, "createdAt": created, "durationMs": kept.duration_ms}
                session = fmt.validate_session({
                    "version": 1, "id": sid, "title": media.title_of(name), "createdAt": created,
                    "updatedAt": max(fmt.now_ms(), created), "recordings": [rec], "notes": [],
                })
                sidecar = new_sidecar()
                sidecar["import"] = {
                    "name": name,
                    "sha256": digest,
                    "size": stat.st_size,
                    "stored": how,
                    "channels": kept.channels,
                    "sampleRate": kept.sample_rate,
                    "source": {"container": info.container, "codec": info.codec, "channels": info.channels, "sampleRate": info.sample_rate},
                    "importedAt": fmt.now_ms(),
                }
                if picture is not None:
                    sidecar["screen"] = {rec["id"]: picture}
                with self._lock:
                    self._note_new_audio(sidecar, folder, rec, kept.duration_ms)
                    entry = self._write(folder, session, sidecar)
            except BaseException:
                shutil.rmtree(folder, ignore_errors=True)
                raise
            log.info("Imported %s as %s (%s)", name, folder.name, how)
            return entry, True

    def _imported(self, digest: str) -> Entry | None:
        """The session an earlier import of the same file made, if the library still has it."""
        return next((e for e in self.entries() if e.sidecar.get("import", {}).get("sha256") == digest), None)


def _imported_sidecar(src: Path) -> dict:
    """The sidecar of a folder being imported, cleaned (a new one if it has none). Only read:
    the folder imported from stays as it is."""
    try:
        return clean_sidecar(_read_json(src / SIDECAR))
    except (OSError, ValueError):
        return new_sidecar()


def _keep_slides_here(folder: Path, sidecar: dict) -> None:
    """Of the slides a sidecar that came with an imported folder has, keeps those whose picture
    came along into ``folder``; a recording none of whose slides' pictures came is left as never
    looked at, so that its slides are found again where its picture is kept."""
    found = sidecar.get("slides")
    if not isinstance(found, dict):
        return
    for rec_id, record in list(found.items()):
        items = record.get("items") if isinstance(record.get("items"), list) else []
        here = [item for item in items if not (isinstance(item, dict) and isinstance(item.get("file"), str)
                                               and SLIDE_NAME.fullmatch(item["file"]) and not (folder / SLIDES_DIR / item["file"]).is_file())]
        if items and not any(isinstance(item, dict) for item in here):
            del found[rec_id]
        else:
            record["items"] = here
    if not found:
        del sidecar["slides"]


def _session_folders(root: Path, max_depth: int) -> list[Path]:
    found = []

    def walk(folder: Path, depth: int) -> None:
        if (folder / SESSION_JSON).is_file():
            found.append(folder)
            return
        if depth >= max_depth:
            return
        try:
            children = sorted(p for p in folder.iterdir() if p.is_dir() and not p.name.startswith("."))
        except OSError:
            return
        for child in children:
            walk(child, depth + 1)

    walk(root, 0)
    return found
