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

A voice with less than ``MIN_SECONDS`` of its own, but ``SAMPLE_MIN_SECONDS`` or more, is kept
as a sample: a print like the others, of the same shape, in ``samples`` beside ``prints``.
Samples add up: a person's stored voice is their prints and samples of the current model
together, each weighted by its seconds, so that every second of their speech counts the same
whichever recording it came from. A person is matched against other recordings only once what
counts of it comes to ``MIN_SECONDS``: each session once, by the most one recording of it gave
(``People._counted_seconds``), since a session's recordings may be one meeting heard twice. A
print counts as enough by itself. Until then they are a person of the library for everything
that goes by name, and not recognized. Samples are a list of their own so that a version of the
app from before them, which knows ``prints`` only, never matches anybody on less than
``MIN_SECONDS``; it keeps them as they are when it writes the file.

    "samples": [{"id": "...", "model": ..., "modelSha256": ..., "vector": ..., "seconds": 18.4,
                 "session": ..., "recording": ..., "voices": [1002], "title": ..., "date": ..., "addedAt": ...}]

A print or sample that two voices of one recording gave keeps what each gave (``parts``: their
voices, vector and seconds), so that one of them remembered again replaces its own part only.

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
import math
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
#: The least of a voice's own speech that is kept at all, as a sample (shorter than a whole
#: piece, it is one piece of its own length). Chosen by reasoning, not measured on open data: a
#: sample names nobody by itself, and counts only towards the ``MIN_SECONDS`` a person needs,
#: by its length, so a short one can do little harm, while a voice that says little in a
#: meeting would otherwise never be kept. How well a person is recognized from samples pooled
#: this way has not been measured on open data either.
SAMPLE_MIN_SECONDS = 5.0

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
    """Makes voiceprints. ``model`` and ``sha256`` say which model's they are; ``dim``, where an
    embedder has it, how many numbers its prints have (prints of another length are not its)."""

    model: str
    sha256: str

    def embed(self, samples: np.ndarray) -> np.ndarray | None:
        """The print of a stretch of speech (16 kHz mono float32), or None if it is too short."""


class SherpaEmbedder:
    """The phone's voiceprint model, run by sherpa-onnx on the processor."""

    model = MODEL_ID
    sha256 = MODEL[4]
    dim = 192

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


def own_seconds(turns: list[tuple[int, int, int]], voice: int) -> float:
    """The seconds of speech a voice has to itself, as a print counts them: its stretches alone
    of half a second or more (shorter ones are breaths and cut-off words)."""
    return sum(e - s for s, e in own_speech(turns, voice) if e - s >= 500) / 1000


def voice_pieces(samples: np.ndarray, turns: list[tuple[int, int, int]], voice: int, embedder: Embedder,
                 least: float = MIN_SECONDS) -> tuple[list[np.ndarray], float]:
    """The prints of a voice's own speech in a recording (16 kHz mono), piece by piece, and the
    seconds of speech it has to itself. No pieces when that is less than ``least``: when a voice
    is matched, always ``MIN_SECONDS``; when one is remembered, ``SAMPLE_MIN_SECONDS``.

    Its longest stretches are used, up to ``MAX_SECONDS``, run together and cut into pieces of
    ``PIECE_S``.
    """
    stretches = [(s, e) for s, e in own_speech(turns, voice) if e - s >= 500]
    seconds = sum(e - s for s, e in stretches) / 1000
    if seconds < least:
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


def voice_print(samples: np.ndarray, turns: list[tuple[int, int, int]], voice: int, embedder: Embedder,
                least: float = MIN_SECONDS) -> tuple[np.ndarray | None, float]:
    """A voice's print from a recording and its speaker turns, and the seconds of speech that
    went into it: the average of its pieces' prints (``voice_pieces``). No print (None) when
    the voice has less than ``least`` to itself: the seconds are then how much it has."""
    prints, seconds = voice_pieces(samples, turns, voice, embedder, least)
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


def _well_formed(entries: Any) -> list[dict]:
    """The prints (or samples) of a person's record on disk that are prints: the rest is left out."""
    return [x for x in entries if isinstance(x, dict) and decode(x.get("vector")) is not None] if isinstance(entries, list) else []


def _samples(person: dict) -> list[dict]:
    return person.get("samples") or []


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def sample_seconds(sample: dict) -> float | None:
    """A sample's seconds, if they are a sample's: a finite number from ``SAMPLE_MIN_SECONDS``
    to less than ``MIN_SECONDS``. None for anything else (a file damaged, or written by hand),
    and the sample then counts for nothing, so that it can neither have its person recognized
    by itself nor turn their stored voice round. (Prints are taken as they always were.)"""
    seconds = _number(sample.get("seconds"))
    return seconds if seconds is not None and SAMPLE_MIN_SECONDS <= seconds < MIN_SECONDS else None


def _part(part: Any) -> bool:
    """Whether a part of a print or sample (what one voice of its recording gave) is well formed."""
    return (isinstance(part, dict) and isinstance(part.get("voices"), list) and decode(part.get("vector")) is not None
            and (_number(part.get("seconds")) or 0) > 0)


def _bare(entry: dict) -> dict:
    """A print or sample for showing: without its numbers, or its parts' numbers."""
    return {k: v for k, v in entry.items() if k not in ("vector", "parts")}


def _shape(embedder: Embedder) -> tuple | None:
    """The shape of the embedder's prints, where it says it (``dim``)."""
    dim = getattr(embedder, "dim", None)
    return (dim,) if isinstance(dim, int) and not isinstance(dim, bool) else None


def whole(seconds: float) -> int:
    """Seconds as a whole number for saying how much there is: rounded down, so that a voice
    just short of what is needed is never said to have it."""
    return math.floor(float(seconds) + 1e-6)


def tenths(seconds: float) -> float:
    """Seconds to a tenth, rounded down, as a sample keeps them: samples added up never come to
    more than the speech in them, and the page, adding them as the library does, says the same."""
    return math.floor(float(seconds) * 10 + 1e-6) / 10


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
                        person = {**p, "name": naming.clean_name(p["name"]), "prints": _well_formed(p.get("prints"))}
                        # (Only a person who has samples has the key: the others are kept as they were.)
                        person.pop("samples", None)
                        if _well_formed(p.get("samples")):
                            person["samples"] = _well_formed(p["samples"])
                        people.append(person)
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
        """Everybody, for showing: each print and sample with where it came from, without its
        numbers, and the seconds of speech in all of them. A sample whose seconds are damaged
        (``sample_seconds``) isn't shown or counted; it stays in the file."""
        with self._lock:
            shown = []
            for p in sorted(self._load(), key=lambda p: p["name"].casefold()):
                samples = [x for x in _samples(p) if sample_seconds(x) is not None]
                shown.append({**{k: v for k, v in p.items() if k not in ("prints", "samples")},
                              "prints": [_bare(x) for x in p["prints"]], "samples": [_bare(x) for x in samples],
                              "seconds": round(sum(float(x.get("seconds") or 0) for x in p["prints"]) + sum(sample_seconds(x) for x in samples), 1)})
            return shown

    def standing(self, embedder: Embedder) -> dict[str, dict]:
        """Where each person stands with the current model, by id: ``{"seconds", "recognized"}``,
        the seconds of their speech that count towards ``MIN_SECONDS`` (``_counted``), and whether
        they are recognized, matched in other recordings (``_recognized``)."""
        with self._lock:
            return {p["id"]: {"seconds": round(self._counted_seconds(self._line(p, embedder)), 1), "recognized": self._recognized(p, embedder)}
                    for p in self._load()}

    def after(self, person: str, session: str, recording: str, voice: int, seconds: float, embedder: Embedder) -> dict:
        """Where a person would stand (as ``standing``) if a voice of a recording with
        ``seconds`` of its own speech were remembered for them now (``remember``)."""
        with self._lock:
            who = self.get(person)
            old, parts = self._combined(who, embedder, session, recording, voice, None, seconds)
            total = round(sum(part["seconds"] for part in parts), 1)
            kept = [(x.get("session"), w, is_print) for x, _, w, is_print in self._entries(who, embedder) if x is not old]
            kept.append((session, total, total >= MIN_SECONDS))
            counted = self._counted_seconds(kept)
            return {"seconds": round(counted, 1), "recognized": any(is_print for _, _, is_print in kept) or round(counted, 1) >= MIN_SECONDS}

    def sampled_in(self, person: str, embedder: Embedder) -> set[str]:
        """The sessions a person's samples of this model came from."""
        with self._lock:
            return {x["session"] for x in self._usable(self.get(person), embedder, "samples") if isinstance(x.get("session"), str)}

    def kept_from(self, person: str, session: str, voice: int, embedder: Embedder) -> str | None:
        """What a voice of a session gave a person: "print", "sample", or None."""
        with self._lock:
            who = self.get(person)
            for kind, said in (("prints", "print"), ("samples", "sample")):
                if any(x.get("session") == session and voice in (x.get("voices") or []) for x in self._usable(who, embedder, kind)):
                    return said
            return None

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
        """Whether anybody can be matched with this model: somebody is recognized."""
        with self._lock:
            return any(self._recognized(p, embedder) for p in self._load())

    @staticmethod
    def _usable(person: dict, embedder: Embedder, kind: str = "prints") -> list[dict]:
        """A person's prints (or ``kind`` "samples") of this model. A sample counts only with
        seconds in a sample's range (``sample_seconds``), and not where a print of this model is
        of the same session and recording: a version of the app from before samples, which knows
        prints only, made that print beside it, of speech the sample may hold too."""
        found = [x for x in person.get(kind) or [] if x.get("model") == embedder.model and x.get("modelSha256") == embedder.sha256]
        if kind == "samples":
            printed = {(x.get("session"), x.get("recording")) for x in People._usable(person, embedder)}
            found = [x for x in found if sample_seconds(x) is not None and (x.get("session"), x.get("recording")) not in printed]
        return found

    def _entries(self, person: dict, embedder: Embedder, shape: tuple | None = None) -> list[tuple[dict, np.ndarray, float, bool]]:
        """What a person's stored voice is made of: each print and sample of this model whose
        numbers are of ``shape`` (by default, the length of the embedder's prints, where it says
        it), as (the entry, its vector, its seconds, whether it is a print). A print without its
        seconds (written by hand, or by an early version) weighs as one second, as it always did."""
        shape = shape or _shape(embedder)
        out = []
        for kind in ("prints", "samples"):
            for x in self._usable(person, embedder, kind):
                v = decode(x["vector"])
                if v is not None and (shape is None or v.shape == shape):
                    out.append((x, v, float(x.get("seconds") or 1.0) if kind == "prints" else sample_seconds(x), kind == "prints"))
        return out

    def _voice(self, person: dict, embedder: Embedder, shape: tuple | None = None) -> list[tuple[np.ndarray, float, bool]]:
        """A person's stored voice as (vector, its seconds, whether it is a print) (``_entries``)."""
        return [(v, w, is_print) for _, v, w, is_print in self._entries(person, embedder, shape)]

    def _line(self, person: dict, embedder: Embedder, shape: tuple | None = None) -> list[tuple[Any, float, bool]]:
        """What counts towards ``MIN_SECONDS`` for a person: (session, seconds, whether a print)."""
        return [(x.get("session"), w, is_print) for x, _, w, is_print in self._entries(person, embedder, shape)]

    @staticmethod
    def _counted_seconds(line: list[tuple[Any, float, bool]]) -> float:
        """The seconds that count towards ``MIN_SECONDS``: each session once, by the most any
        one entry of it holds. A session's recordings may be one meeting heard twice (two
        channels of it), each with a voice number of its own for the same person, whose speech
        would otherwise count twice; two recordings of one session that really are apart count
        for less than they hold, which is the safe side."""
        most: dict[Any, float] = {}
        for i, (session, seconds, _) in enumerate(line):
            key = session if isinstance(session, str) else ("entry", i)
            most[key] = max(most.get(key, 0.0), seconds)
        return sum(most.values())

    def _recognized(self, person: dict, embedder: Embedder, shape: tuple | None = None) -> bool:
        """Whether a person is matched in other recordings: they have a print of this model
        (one counts as enough by itself, whatever seconds it says, as prints always have), or
        what counts of their samples comes to ``MIN_SECONDS`` (``_counted_seconds``)."""
        line = self._line(person, embedder, shape)
        return any(is_print for _, _, is_print in line) or round(self._counted_seconds(line), 1) >= MIN_SECONDS

    def match(self, vector: np.ndarray, embedder: Embedder, pieces: list[np.ndarray] | None = None) -> list[dict]:
        """How like each recognized person's stored voice a print is, most alike first:
        ``{"person", "name", "score", "seconds", "prints"}`` (and ``"samples"``, how many, when
        there are any). A person's stored voice is their prints and samples of this model
        together, each weighted by the seconds of speech in it; a person whose samples don't come
        to ``MIN_SECONDS`` yet is left out. With the ``pieces`` the print was made of, also how
        like it each of them is (``"pieces"``): a voice that is somebody's is theirs piece by
        piece, not only on average."""
        out = []
        with self._lock:
            for p in self._load():
                voice = self._voice(p, embedder, vector.shape)
                if not voice or not self._recognized(p, embedder, vector.shape):
                    continue
                stored = unit(np.sum([unit(v) * w for v, w, _ in voice], axis=0))
                found = {"person": p["id"], "name": p["name"], "score": round(float(np.dot(stored, unit(vector))), 4),
                         "seconds": round(sum(w for _, w, _ in voice), 1), "prints": sum(1 for _, _, is_print in voice if is_print)}
                if not all(is_print for _, _, is_print in voice):
                    found["samples"] = sum(1 for _, _, is_print in voice if not is_print)
                if pieces is not None:
                    found["pieces"] = [round(float(np.dot(stored, unit(piece))), 3) for piece in pieces if piece.shape == vector.shape]
                out.append(found)
        return sorted(out, key=lambda m: -m["score"])

    def _combined(self, who: dict, embedder: Embedder, session: str, recording: str, voice: int,
                  vector: np.ndarray | None, seconds: float) -> tuple[dict | None, list[dict]]:
        """What remembering a voice of a recording would make of what a person has from that
        recording: the print or sample it replaces (None if there is none), and the parts of the
        one it makes, each what one voice gave (``{"voices", "vector", "seconds"}``): the parts
        kept before, but the voice's own, and the voice's now. A print or sample without parts
        (one voice's, or merged by a version from before parts were kept) is one part; merged, it
        goes whole when one of its voices is remembered again, as it always did, since what each
        gave can't be taken out of it."""
        old = next((x for x in self._usable(who, embedder) + self._usable(who, embedder, "samples")
                    if x.get("session") == session and x.get("recording") == recording), None)
        parts: list[dict] = []
        if old is not None:
            kept = old.get("parts")
            if not (isinstance(kept, list) and kept and all(_part(p) for p in kept)):
                kept = [{"voices": list(old.get("voices") or []), "vector": old["vector"], "seconds": float(old.get("seconds") or 1.0)}]
            parts = [dict(p) for p in kept if voice not in p["voices"]]
        own = float(seconds)
        parts.append({"voices": [voice], "vector": encode(unit(vector)) if vector is not None else None,
                      # (A sample's rounded down, so that samples never add up to more than they hold.)
                      "seconds": round(own, 1) if own >= MIN_SECONDS else tenths(own)})
        return old, parts

    # -- changing -------------------------------------------------------------------------

    def remember(self, name: str, vector: np.ndarray, seconds: float, embedder: Embedder, session: str, recording: str, voice: int,
                 title: str = "", date: int = 0, person: str | None = None) -> dict:
        """Adds a voice's print to the person called ``name`` (or ``person``, by id), who is new
        if nobody is called that: as a print if ``MIN_SECONDS`` or more of speech went into it,
        else as a sample (BadInput below ``SAMPLE_MIN_SECONDS``). A person has one print or
        sample for each recording: a voice remembered again replaces what it gave, so that it
        counts once, and another voice of the same recording is averaged into it, weighted by
        their seconds (two samples of one recording that come to ``MIN_SECONDS`` are a print).
        What each voice gave is kept apart in such a print or sample (``parts``, ``_combined``),
        so that one remembered again leaves the others' speech in it."""
        name = naming.clean_name(name)
        if not name:
            raise BadInput("the name can't be empty")
        if float(seconds) < SAMPLE_MIN_SECONDS:
            raise BadInput(f"this voice has {whole(seconds)} s of speech to itself; keeping even a sample of a voice takes {SAMPLE_MIN_SECONDS:.0f} s")
        now = now_ms()
        with self._lock:
            people = self._load()
            who = next((p for p in people if p["id"] == person), None) if person else self.named(name)
            if who is None:
                who = {"id": "p" + secrets.token_hex(6), "name": name, "createdAt": now, "updatedAt": now, "prints": []}
                people.append(who)
            old, parts = self._combined(who, embedder, session, recording, voice, vector, seconds)
            total = round(sum(part["seconds"] for part in parts), 1)
            made = {"id": secrets.token_hex(6), "model": embedder.model, "modelSha256": embedder.sha256,
                    "vector": encode(unit(np.sum([unit(decode(part["vector"])) * part["seconds"] for part in parts], axis=0))),
                    "seconds": total, "session": session, "recording": recording,
                    "voices": sorted({v for part in parts for v in part["voices"]}), "title": title, "date": date, "addedAt": now}
            if len(parts) > 1:
                made["parts"] = parts
            if old is not None:
                for kind in ("prints", "samples"):
                    if any(x is old for x in who.get(kind) or []):
                        who[kind] = [x for x in who[kind] if x is not old]
            who["prints" if total >= MIN_SECONDS else "samples"] = [*(who.get("prints" if total >= MIN_SECONDS else "samples") or []), made]
            if not who.get("samples"):
                who.pop("samples", None)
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
        """Forgets a person, with every print and sample of theirs and their picture."""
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
        """Deletes one print or sample of a person's (the person stays, with or without any)."""
        with self._lock:
            who = self.get(person)
            for kind in ("prints", "samples"):
                found = next((x for x in who.get(kind) or [] if x.get("id") == print_id), None)
                if found is not None:
                    who[kind].remove(found)
                    if kind == "samples" and not who[kind]:
                        who.pop("samples")
                    who["updatedAt"] = now_ms()
                    self._save()
                    return
            raise NotKnown("no such print")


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
