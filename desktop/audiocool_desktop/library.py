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
spoke each line), title edits made in the web UI, cached audio durations and, for a session made
from an imported audio or video file, where its audio came from. The phone never writes that
file, so even if the phone (or a sync tool) overwrites session.json, the desktop's transcripts
survive and are merged back in.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import secrets
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import media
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
        if key not in ("transcripts", "audio", "title", "import"):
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
    return out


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
    """The session as the desktop presents it: desktop transcripts and title edits win.

    ``transcriptModel`` (which the app also writes, for its own transcripts) is set to the model
    of the desktop's transcript where there is one, and left as the phone sent it elsewhere.

    A desktop transcript that says who spoke brings its speaker turns and voices, in the app's
    own shapes: the turns replace the recording's ``speakers`` and the voices join the session's
    ``voices``, after the phone's own. A name the phone has for one of them is kept.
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
            if d.get("speakers"):
                rec["speakers"] = copy.deepcopy(d["speakers"])
                for voice in d.get("voices", []):
                    found.setdefault(voice["id"], copy.deepcopy(voice))
    if found:
        # session.json on disk is this merged view, so the desktop's voices may be in it already;
        # and the phone may know one of them (from a backup, say) and have given it a name.
        phone = s["voices"] if isinstance(s.get("voices"), list) else []
        for v in phone:
            if _phone_named(v, found):
                found[v["id"]]["name"] = v["name"]
        s["voices"] = [v for v in phone if _voice_id(v) not in found] + list(found.values())
    return s


def _voice_id(voice: Any) -> int | None:
    """The id of an entry of a session's ``voices``, if it is one."""
    return voice["id"] if isinstance(voice, dict) and type(voice.get("id")) is int else None


def _phone_named(voice: Any, desktop: dict[int, dict]) -> bool:
    """True for a voice of the desktop's that carries a name the desktop's own record of it lacks:
    the phone's doing."""
    return _voice_id(voice) in desktop and "name" not in desktop[voice["id"]] and isinstance(voice.get("name"), str) and bool(voice["name"].strip())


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
    def __init__(self, root: Path, probe_duration: Callable[[Path], int] | None = None):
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
            if _apply_title_rule(base.get("title", ""), sidecar):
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
        entry = Entry(id=base["id"], folder=folder, session=effective, sidecar=sidecar)
        # Render first, so a problem shows up before anything is half-written.
        md = fmt.session_markdown(effective, include_transcript=True, model_names=entry.model_names(), limitations=entry.limitations())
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
        except one the phone has named: that name is the phone's.
        """
        base = copy.deepcopy(entry.session)
        owned = entry.sidecar.get("transcripts", {})
        found: dict[int, dict] = {}
        for rec in base.get("recordings", []):
            d = owned.get(rec["id"])
            if d is not None:
                rec.pop("transcript", None)
                rec.pop("transcriptModel", None)
                if d.get("speakers"):
                    rec.pop("speakers", None)
                    found.update((voice["id"], voice) for voice in d.get("voices", []))
        if found and isinstance(base.get("voices"), list):
            base["voices"] = [v for v in base["voices"] if _voice_id(v) not in found or _phone_named(v, found)]
            if not base["voices"]:
                del base["voices"]  # as the app writes a session nobody has sorted by voice
        return base

    def set_transcript(self, session_id: str, rec_id: str, segments: list[dict], model: str, model_name: str,
                       line_voices: list[int] | None = None, **meta: Any) -> None:
        """Saves a transcript made on the desktop; it replaces the phone's from now on.

        ``line_voices``, from a model that tells speakers apart, says who spoke each segment: a
        number for each one, the same number for the same voice. The transcript then keeps a
        speaker turn for every line and the voices heard, in the shapes the app uses for them.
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
            for key in ("speakers", "voices"):  # only ever made here, from line_voices
                transcript.pop(key, None)
            if line_voices is not None:
                lines = transcript["segments"]
                if (not isinstance(line_voices, list) or len(line_voices) != len(lines)
                        or not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in line_voices)):
                    raise BadInput("line_voices must give a voice number for every transcript line")
                if lines:
                    ids = self._new_voice_ids(entry, rec_id, line_voices)
                    transcript["speakers"] = [[seg["s"], seg["e"], ids[v]] for seg, v in zip(lines, line_voices)]
                    transcript["voices"] = [{"id": i} for i in ids.values()]
            # Engines may supply extra model/provenance metadata. Check it before any disk
            # write, and keep reserved ownership fields authoritative over extra metadata.
            try:
                json.dumps(transcript, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise BadInput("transcript metadata must contain finite JSON values") from exc
            sidecar = copy.deepcopy(entry.sidecar)
            sidecar.setdefault("transcripts", {})[rec_id] = transcript
            self._write(entry.folder, self._base(entry), sidecar)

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
            (entry.folder / rec["file"]).unlink(missing_ok=True)
            base["updatedAt"] = max(fmt.now_ms(), base.get("updatedAt", 0))
            self._write(entry.folder, base, sidecar)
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
            folder.mkdir(parents=True, exist_ok=True)

        # 2. Copy next to their destination and measure the audio, without the lock: long .aac files
        #    take a while to read through, and the phone API shouldn't wait for that.
        staged: list[tuple[str, Path, dict | None, int]] = []
        try:
            for rec in audio:
                tmp = folder / f".{rec['file']}.{secrets.token_hex(6)}.part"
                shutil.copyfile(src / rec["file"], tmp)
                staged.append((rec["file"], tmp, rec, self._probe_safely(tmp)))
            for name in photos:
                tmp = folder / f".{name}.{secrets.token_hex(6)}.part"
                shutil.copyfile(src / name, tmp)
                staged.append((name, tmp, None, 0))

            # 3. Put everything in place, against the session as it is now.
            with self._lock:
                entry = self.get(session["id"])
                if entry is None:
                    # ``folder`` may be one the library skipped as unreadable: what the desktop
                    # owns there is kept. Only a folder with nothing of its own takes the
                    # sidecar that comes with the import.
                    sidecar = _sidecar_on_disk(folder)
                    if sidecar == new_sidecar():
                        try:  # only read: the folder imported from stays as it is
                            sidecar = clean_sidecar(_read_json(src / SIDECAR))
                        except (OSError, ValueError):
                            pass
                    base, status, target = session, "added", folder
                else:
                    sidecar, target = copy.deepcopy(entry.sidecar), entry.folder
                    if session.get("updatedAt", 0) > entry.session.get("updatedAt", 0):
                        base, status = session, "updated"
                    else:
                        base, status = self._base(entry), "unchanged"
                _apply_title_rule(base.get("title", ""), sidecar)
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
        media.py). A file imported before (same SHA-256) gives the session it made then.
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
