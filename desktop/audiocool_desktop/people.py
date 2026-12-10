"""The voice library: people whose voices the desktop was asked to remember, and telling
whether a voice in a new recording is one of them.

A voiceprint is a list of numbers a model makes of somebody's speech; two prints of the same
person point the same way (their cosine similarity is high). It identifies a person, so it is
kept apart from the recordings: in ``people.json`` in the settings folder, readable by its owner
only, never in the library of sessions, which is often a synced or shared folder and goes back
to the phone. Nothing is added to it except by "Remember this voice" on a name a person gave.

    {"version": 1, "people": [
      {"id": "p4f2a9c81d3e", "name": "Ada Lovelace", "createdAt": ..., "updatedAt": ...,
       "prints": [{"id": "...", "model": "3dspeaker-eres2net-en-voxceleb-16k", "modelSha256": "c591...",
                   "vector": "<192 little-endian floats, Base64>", "seconds": 212.5,
                   "session": "a1b2c3d4e5f6", "recording": "r1", "voices": [1000], "title": "Standup",
                   "date": 1790000000000, "addedAt": ...}]}]}

One print for each recording a person was remembered from, with the model that made it (prints
of different models can't be compared), how much speech went into it and where it came from, so
that a print that turns out wrong can be found and removed. A person is matched by all their
prints of the current model together, each weighted by its seconds.

A person may also have a picture: the latest one of them cut from their own tile in a meeting's
screen, a small square JPEG in ``people-pictures/`` beside ``people.json``, readable by its owner
only, and in their record where it came from (``picture``: the file, the session and its date,
the recording, the moment and the box). ``noPicture`` says somebody asked for none to be kept;
``pictureSources`` are the sessions that last gave them one, where another is looked for when
theirs is taken back. A picture no record names (``people.json`` was damaged and set aside) is
deleted when the library is read.

    "picture": {"file": "p4f2a9c81d3e-1a2b3c4d.jpg", "session": "a1b2c3d4e5f6", "date": 1790000000000,
                "recording": "r1", "t": 61000, "box": [120, 40, 270, 190], "at": 1790000500000}

The model is the phone's (3D-Speaker's ERes2Net, English; the same file at the same revision
as ``speakers/VoiceModel.kt`` in the app), run by the same toolkit, sherpa-onnx, so a print made
here and one made on the phone are of one kind. The rules for trusting a match are in naming.py.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import secrets
import threading
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from . import naming
from .config import atomic_write_text
from .sessionfmt import BadInput, now_ms

log = logging.getLogger(__name__)

FILE = "people.json"
#: The folder of the people's pictures, beside ``people.json``, and what a picture is called: a
#: name made at random for it, so that a new picture never has an old one's name (the record
#: says whose it is).
PICTURES = "people-pictures"
PICTURE_NAME = re.compile(r"p[0-9a-f]{12}-[0-9a-f]{8}\.jpg")
#: How many of the sessions that gave a person a picture are remembered (``picture_sources``).
SOURCES = 12
#: How many pixels a side a person's picture is kept at.
PICTURE_PX = 192
RATE = 16_000
#: A print is made of a voice's speech in pieces this long, their prints averaged.
PIECE_S = 10.0
#: No more speech than this goes into a print: a print of two minutes was as good as one of
#: a whole meeting, and making it takes a fraction of the time.
MAX_SECONDS = 120.0
MIN_SECONDS = naming.PRINT_MIN_SECONDS

#: The model: repository, revision, file, size in bytes, SHA-256. As the phone pins it.
MODEL_ID = "3dspeaker-eres2net-en-voxceleb-16k"
MODEL = ("csukuangfj/speaker-embedding-models", "0743f301363dec56491a490f6d6cbc9d67f9a3bf",
         "3dspeaker_speech_eres2net_sv_en_voxceleb_16k.onnx", 26_485_263,
         "c59158379255ad66e161679cca6af8d52d51e389e3224ab7d7a7baae295c2db5")


class NotKnown(LookupError):
    """No such person or print; the API turns it into a 404 response."""


class Cancelled(Exception):
    """The job was cancelled while matching."""


class Embedder(Protocol):
    """Makes voiceprints. ``model`` and ``sha256`` say which model's they are."""

    model: str
    sha256: str

    def embed(self, samples: np.ndarray) -> np.ndarray | None:
        """The print of a stretch of speech (16 kHz mono float32), or None if it is too short."""


class SherpaEmbedder:
    """The phone's voiceprint model, run by sherpa-onnx on the processor."""

    model = MODEL_ID
    sha256 = MODEL[4]

    def __init__(self, threads: int = 2) -> None:
        self.threads = threads
        self._extractor = None
        self._lock = threading.Lock()

    def load(self) -> None:
        if self._extractor is not None:
            return
        import sherpa_onnx
        from huggingface_hub import hf_hub_download

        from .screenread import sha256

        repo, revision, name, size, digest = MODEL
        try:
            path = hf_hub_download(repo, name, revision=revision)
        except Exception as e:  # offline, disk full...
            raise RuntimeError(f"Couldn't download the voiceprint model ({name} from {repo}): {' '.join(str(e).split())[:200]}") from e
        if os.path.getsize(path) != size or sha256(path) != digest:
            raise RuntimeError(f"{name} in the model cache is not the file this was tested with (its size or SHA-256 differs). "
                               f"Delete {os.path.realpath(path)} and try again.")
        self._extractor = sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=path, num_threads=self.threads))

    def embed(self, samples: np.ndarray) -> np.ndarray | None:
        with self._lock:
            self.load()
            stream = self._extractor.create_stream()
            stream.accept_waveform(sample_rate=RATE, waveform=np.ascontiguousarray(samples, dtype=np.float32))
            stream.input_finished()
            if not self._extractor.is_ready(stream):
                return None
            return np.array(self._extractor.compute(stream), dtype=np.float32)


# ---------------------------------------------------------------------------------------------
# A voice's print


def unit(vector: np.ndarray) -> np.ndarray:
    length = float(np.linalg.norm(vector))
    return (vector / length).astype(np.float32) if length > 0 else vector.astype(np.float32)


def own_speech(turns: list[tuple[int, int, int]], voice: int) -> list[tuple[int, int]]:
    """The stretches (start ms, end ms) a voice speaks with nobody else speaking: what a print
    is made of, since speech under another voice would put that voice in it."""
    mine = sorted((s, e) for s, e, v in turns if v == voice and e > s)
    others = sorted((s, e) for s, e, v in turns if v != voice and e > s)
    out = []
    for start, end in mine:
        at = start
        for s, e in others:
            if e <= at:
                continue
            if s >= end:
                break
            if s > at:
                out.append((at, s))
            at = max(at, e)
        if at < end:
            out.append((at, end))
    # Turns of one voice may overlap each other (lines cut at a pause): count each moment once.
    merged: list[tuple[int, int]] = []
    for start, end in sorted(out):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def voice_pieces(samples: np.ndarray, turns: list[tuple[int, int, int]], voice: int, embedder: Embedder) -> tuple[list[np.ndarray], float]:
    """The prints of a voice's own speech in a recording (16 kHz mono), piece by piece, and the
    seconds of speech it has to itself. No pieces when that is less than ``MIN_SECONDS``.

    Its longest stretches are used, up to ``MAX_SECONDS``, run together and cut into pieces of
    ``PIECE_S``.
    """
    stretches = [(s, e) for s, e in own_speech(turns, voice) if e - s >= 500]
    seconds = sum(e - s for s, e in stretches) / 1000
    if seconds < MIN_SECONDS:
        return [], seconds
    used, left = [], int(MAX_SECONDS * 1000)
    for start, end in sorted(stretches, key=lambda x: x[0] - x[1]):
        if left <= 0:
            break
        used.append((start, min(end, start + left)))
        left -= end - start
    speech = np.concatenate([samples[s * RATE // 1000:e * RATE // 1000] for s, e in sorted(used)])
    piece = int(PIECE_S * RATE)
    cuts = list(range(0, len(speech), piece))
    if len(cuts) > 1 and len(speech) - cuts[-1] < piece // 3:
        cuts.pop()  # a short remainder goes with the piece before it
    prints = []
    for i, at in enumerate(cuts):
        found = embedder.embed(speech[at:cuts[i + 1] if i + 1 < len(cuts) else len(speech)])
        if found is not None:
            prints.append(unit(found))
    return prints, seconds


def voice_print(samples: np.ndarray, turns: list[tuple[int, int, int]], voice: int, embedder: Embedder) -> tuple[np.ndarray | None, float]:
    """A voice's print from a recording and its speaker turns, and the seconds of speech that
    went into it: the average of its pieces' prints (``voice_pieces``). No print (None) when
    the voice has less than ``MIN_SECONDS`` to itself: the seconds are then how much it has."""
    prints, seconds = voice_pieces(samples, turns, voice, embedder)
    if not prints:
        return None, seconds
    return unit(np.mean(prints, axis=0)), min(seconds, MAX_SECONDS)


def encode(vector: np.ndarray) -> str:
    """A print as the app writes one: little-endian 32-bit floats, Base64."""
    return base64.b64encode(np.asarray(vector, dtype="<f4").tobytes()).decode("ascii")


def decode(text: Any) -> np.ndarray | None:
    try:
        vector = np.frombuffer(base64.b64decode(text, validate=True), dtype="<f4")
    except (ValueError, TypeError):
        return None
    return vector.astype(np.float32) if len(vector) and np.isfinite(vector).all() else None


# ---------------------------------------------------------------------------------------------
# The library


class People:
    """``people.json``: read when first needed, written whole on every change."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._people: list[dict] | None = None

    def _load(self) -> list[dict]:
        if self._people is None:
            people: list[dict] = []
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                for p in raw.get("people", []) if isinstance(raw, dict) else []:
                    if isinstance(p, dict) and isinstance(p.get("id"), str) and naming.clean_name(p.get("name")):
                        prints = [x for x in p.get("prints", []) if isinstance(x, dict) and decode(x.get("vector")) is not None] \
                            if isinstance(p.get("prints"), list) else []
                        people.append({**p, "name": naming.clean_name(p["name"]), "prints": prints})
            except FileNotFoundError:
                pass
            except (OSError, ValueError) as e:
                # Never replaced by an empty one: kept beside it, and a new one started.
                aside = self.path.with_name(f"{self.path.name}.bad-{now_ms()}")
                log.warning("%s can't be read (%s): kept as %s, and a new one started", self.path, e, aside.name)
                try:
                    os.replace(self.path, aside)
                except OSError:
                    pass
            self._people = people
            self._clear_unnamed_pictures()
        return self._people

    def _clear_unnamed_pictures(self) -> None:
        """Deletes the pictures in ``people-pictures/`` that no person's record names (theirs was
        in a ``people.json`` that couldn't be read and was set aside, or a write was cut short):
        faces nothing in the app could show or delete. A picture is made again from its session
        (App.keep_all_pictures); a voiceprint isn't, which is why the prints are kept aside."""
        named = {p["picture"]["file"] for p in self._people if isinstance(p.get("picture"), dict) and isinstance(p["picture"].get("file"), str)}
        try:
            found = list(self.pictures.iterdir())
        except OSError:
            return
        for path in found:
            if (PICTURE_NAME.fullmatch(path.name) and path.name not in named) or path.name.endswith(".jpg.part"):
                log.info("Removing %s: no person of the voice library has it", path.name)
                path.unlink(missing_ok=True)

    def _save(self) -> None:
        text = json.dumps({"version": 1, "people": self._people}, indent=1, ensure_ascii=False) + "\n"
        atomic_write_text(self.path, text, mode=0o600)

    # -- reading --------------------------------------------------------------------------

    def all(self) -> list[dict]:
        """Everybody, for showing: each print with where it came from, without its numbers."""
        with self._lock:
            return [{**{k: v for k, v in p.items() if k != "prints"},
                     "prints": [{k: v for k, v in x.items() if k != "vector"} for x in p["prints"]],
                     "seconds": round(sum(float(x.get("seconds") or 0) for x in p["prints"]), 1)}
                    for p in sorted(self._load(), key=lambda p: p["name"].casefold())]

    def names(self) -> list[str]:
        with self._lock:
            return sorted((p["name"] for p in self._load()), key=str.casefold)

    def get(self, person: str) -> dict:
        with self._lock:
            found = next((p for p in self._load() if p["id"] == person), None)
            if found is None:
                raise NotKnown("no such person in the voice library")
            return found

    def named(self, name: str) -> dict | None:
        """The person called ``name``, letter case aside."""
        with self._lock:
            return next((p for p in self._load() if naming.same_name(p["name"], name)), None)

    def only_named(self, name: str | None) -> dict | None:
        """The one person called ``name``; None if nobody is, or more than one (a library
        written by hand, or by another version), when the name tells nobody apart."""
        with self._lock:
            found = [p for p in self._load() if naming.same_name(p["name"], name)]
            return found[0] if len(found) == 1 else None

    def has_prints(self, embedder: Embedder) -> bool:
        with self._lock:
            return any(self._usable(p, embedder) for p in self._load())

    @staticmethod
    def _usable(person: dict, embedder: Embedder) -> list[dict]:
        return [x for x in person["prints"] if x.get("model") == embedder.model and x.get("modelSha256") == embedder.sha256]

    def match(self, vector: np.ndarray, embedder: Embedder, pieces: list[np.ndarray] | None = None) -> list[dict]:
        """How like each person's stored voice a print is, most alike first:
        ``{"person", "name", "score", "seconds", "prints"}``. A person's stored voice is their
        prints of this model together, each weighted by the seconds of speech in it. With the
        ``pieces`` the print was made of, also how like it each of them is (``"pieces"``): a
        voice that is somebody's is theirs piece by piece, not only on average."""
        out = []
        with self._lock:
            for p in self._load():
                prints = self._usable(p, embedder)
                vectors = [(decode(x["vector"]), float(x.get("seconds") or 1.0)) for x in prints]
                vectors = [(v, w) for v, w in vectors if v is not None and v.shape == vector.shape]
                if not vectors:
                    continue
                stored = unit(np.sum([unit(v) * w for v, w in vectors], axis=0))
                found = {"person": p["id"], "name": p["name"], "score": round(float(np.dot(stored, unit(vector))), 4),
                         "seconds": round(sum(w for _, w in vectors), 1), "prints": len(vectors)}
                if pieces is not None:
                    found["pieces"] = [round(float(np.dot(stored, unit(piece))), 3) for piece in pieces if piece.shape == vector.shape]
                out.append(found)
        return sorted(out, key=lambda m: -m["score"])

    # -- changing -------------------------------------------------------------------------

    def remember(self, name: str, vector: np.ndarray, seconds: float, embedder: Embedder, session: str, recording: str, voice: int,
                 title: str = "", date: int = 0, person: str | None = None) -> dict:
        """Adds a print to the person called ``name`` (or ``person``, by id), who is new if nobody
        is called that. A person has one print for each recording: a voice remembered again
        replaces its print, and another voice of the same recording is averaged into it."""
        name = naming.clean_name(name)
        if not name:
            raise BadInput("the name can't be empty")
        now = now_ms()
        with self._lock:
            people = self._load()
            who = next((p for p in people if p["id"] == person), None) if person else self.named(name)
            if who is None:
                who = {"id": "p" + secrets.token_hex(6), "name": name, "createdAt": now, "updatedAt": now, "prints": []}
                people.append(who)
            made = {"id": secrets.token_hex(6), "model": embedder.model, "modelSha256": embedder.sha256, "vector": encode(unit(vector)),
                    "seconds": round(float(seconds), 1), "session": session, "recording": recording, "voices": [voice], "title": title,
                    "date": date, "addedAt": now}
            old = next((x for x in self._usable(who, embedder) if x.get("session") == session and x.get("recording") == recording), None)
            if old is not None and voice not in (old.get("voices") or []):
                before, weight = decode(old["vector"]), float(old.get("seconds") or 1.0)
                made["vector"] = encode(unit(unit(before) * weight + unit(vector) * float(seconds)))
                made["seconds"] = round(weight + float(seconds), 1)
                made["voices"] = sorted({*(old.get("voices") or []), voice})
            if old is not None:
                who["prints"].remove(old)
            who["prints"].append(made)
            who["updatedAt"] = now
            self._save()
            return who

    def rename(self, person: str, name: str) -> dict:
        name = naming.clean_name(name)
        if not name:
            raise BadInput("the name can't be empty")
        with self._lock:
            who = self.get(person)
            other = self.named(name)
            if other is not None and other is not who:
                raise BadInput(f"somebody else in the voice library is called {other['name']}")
            who.update(name=name, updatedAt=now_ms())
            self._save()
            return who

    def delete(self, person: str) -> None:
        """Forgets a person, with every print of theirs and their picture."""
        with self._lock:
            who = self.get(person)
            self._load().remove(who)
            self._save()
            self._unlink(who.get("picture"))

    # -- a person's picture ---------------------------------------------------------------

    @property
    def pictures(self) -> Path:
        return self.path.parent / PICTURES

    def picture_file(self, person: str) -> Path | None:
        """The file of a person's picture, if they have one and it is there."""
        with self._lock:
            kept = self.get(person).get("picture")
            if not (isinstance(kept, dict) and isinstance(kept.get("file"), str) and PICTURE_NAME.fullmatch(kept["file"])):
                return None
            path = self.pictures / kept["file"]
            return path if path.is_file() else None

    def keep_picture(self, person: str, picture: bytes, about: dict) -> bool:
        """Makes ``picture`` (a JPEG of the person) theirs, with where it came from (``about``:
        ``session``, ``date`` (the session's), ``recording``, ``t``, ``box``), unless somebody
        asked for none to be kept of them, or theirs is from a later session; the same session's
        replaces it. Returns whether it was kept."""
        with self._lock:
            who = self.get(person)
            kept = who.get("picture") if isinstance(who.get("picture"), dict) else None
            if who.get("noPicture") or self.has_later_picture(person, about):
                return False
            name = f"p{secrets.token_hex(6)}-{secrets.token_hex(4)}.jpg"
            self.pictures.mkdir(mode=0o700, parents=True, exist_ok=True)
            tmp = self.pictures / f".{name}.part"
            try:
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "wb") as out:
                    out.write(picture)
                os.replace(tmp, self.pictures / name)
            finally:
                tmp.unlink(missing_ok=True)
            who["picture"] = {"file": name, **{k: about.get(k) for k in ("session", "date", "recording", "t", "box")}, "at": now_ms()}
            who["updatedAt"] = now_ms()
            self._save()
            self._unlink(kept)
            return True

    def has_later_picture(self, person: str, about: dict) -> bool:
        """Whether a person's picture, there on disk, is from a later session than ``about``'s: by
        the sessions' dates, and of one date by their ids, so that two sessions of one date fall
        the same way whichever is seen to first. The same session's is not later."""
        with self._lock:
            kept = self.get(person).get("picture")
            if not isinstance(kept, dict) or kept.get("session") == about.get("session") or self.picture_file(person) is None:
                return False
            return (int(kept.get("date") or 0), str(kept.get("session") or "")) > (int(about.get("date") or 0), str(about.get("session") or ""))

    def note_source(self, person: str, about: dict) -> None:
        """Remembers that a session gives a person a picture (``picture_sources``), whether or not
        it is the one kept: where to look for another when theirs is taken back."""
        with self._lock:
            who = self.get(person)
            sources = [s for s in who.get("pictureSources") or [] if isinstance(s, dict) and s.get("session") != about.get("session")]
            sources.append({"session": about.get("session"), "date": int(about.get("date") or 0)})
            sources.sort(key=lambda s: (int(s.get("date") or 0), str(s.get("session"))), reverse=True)
            if sources[:SOURCES] != who.get("pictureSources"):
                who["pictureSources"] = sources[:SOURCES]
                self._save()

    def drop_source(self, person: str, session: str) -> None:
        """Forgets that a session gives a person a picture: it doesn't any more."""
        with self._lock:
            who = self.get(person)
            sources = who.get("pictureSources") or []
            kept = [s for s in sources if isinstance(s, dict) and s.get("session") != session]
            if len(kept) != len(sources):
                who["pictureSources"] = kept
                self._save()

    def picture_sources(self, person: str) -> list[dict]:
        """The sessions that last gave a person a picture, the latest first: ``{"session", "date"}``."""
        with self._lock:
            return [dict(s) for s in self.get(person).get("pictureSources") or [] if isinstance(s, dict) and isinstance(s.get("session"), str)]

    def take_back_picture(self, person: str) -> None:
        """Deletes a person's picture because what it came from doesn't give it any more (unlike
        ``forget_picture``, another may be kept of them)."""
        with self._lock:
            who = self.get(person)
            kept = who.pop("picture", None)
            if kept is not None:
                who["updatedAt"] = now_ms()
                self._save()
                self._unlink(kept)

    def has_picture_from(self, person: str, about: dict) -> bool:
        """Whether a person's picture is the one ``about`` would make (the same session,
        recording, moment and box), so that it needn't be cut again."""
        with self._lock:
            kept = self.get(person).get("picture")
            return (isinstance(kept, dict) and all(kept.get(k) == about.get(k) for k in ("session", "recording", "t", "box"))
                    and self.picture_file(person) is not None)

    def forget_picture(self, person: str) -> None:
        """Deletes a person's picture, and keeps none of them again until it is allowed."""
        with self._lock:
            who = self.get(person)
            kept = who.pop("picture", None)
            who.update(noPicture=True, updatedAt=now_ms())
            self._save()
            self._unlink(kept)

    def allow_picture(self, person: str, allowed: bool = True) -> dict:
        """Lets a picture of the person be kept again (or, ``allowed`` False, as forget_picture)."""
        if not allowed:
            self.forget_picture(person)
            return self.get(person)
        with self._lock:
            who = self.get(person)
            if who.pop("noPicture", None):
                who["updatedAt"] = now_ms()
                self._save()
            return who

    def _unlink(self, kept: Any) -> None:
        if isinstance(kept, dict) and isinstance(kept.get("file"), str) and PICTURE_NAME.fullmatch(kept["file"]):
            (self.pictures / kept["file"]).unlink(missing_ok=True)

    def delete_print(self, person: str, print_id: str) -> None:
        with self._lock:
            who = self.get(person)
            found = next((x for x in who["prints"] if x.get("id") == print_id), None)
            if found is None:
                raise NotKnown("no such print")
            who["prints"].remove(found)
            who["updatedAt"] = now_ms()
            self._save()


def matches(samples: np.ndarray, turns: list[tuple[int, int, int]], people: People, embedder: Embedder,
            progress=lambda fraction, phase=None: None, cancelled=lambda: False) -> dict:
    """Matches every voice of a recording against the voice library. Returns what
    ``names.evidence[<recording>].voiceprint`` keeps::

        {"at": ..., "model": "3dspeaker-eres2net-en-voxceleb-16k", "minSeconds": 30,
         "voices": {"1000": {"seconds": 212.5, "matches": [{"person": "p4f2...", "name": "Ada Lovelace", "score": 0.83,
                                                             "pieces": [0.81, 0.79, ...], ...}, ...]},
                    "1003": {"seconds": 12.0}}}

    ``score`` is how like the person's stored voice the voice's speech is taken together, and
    ``pieces`` how like it each ten-second piece of that speech is. A voice with too little
    speech of its own has its seconds and no matches. The prints themselves are not kept. At
    most the three people a voice is most like are listed.
    """
    voices = sorted({voice for _, _, voice in turns})
    out: dict[str, Any] = {"at": now_ms(), "model": embedder.model, "modelSha256": embedder.sha256, "minSeconds": MIN_SECONDS, "voices": {}}
    for i, voice in enumerate(voices):
        if cancelled():
            raise Cancelled()
        progress(i / max(len(voices), 1), "Matching voices")
        prints, seconds = voice_pieces(samples, turns, voice, embedder)
        entry: dict[str, Any] = {"seconds": round(seconds, 1)}
        if prints:
            entry["matches"] = people.match(unit(np.mean(prints, axis=0)), embedder, prints)[:3]
        out["voices"][str(voice)] = entry
    progress(1.0)
    return out
