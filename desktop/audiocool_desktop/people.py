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

The model is the phone's (3D-Speaker's ERes2Net, English; the same file at the same revision
as ``speakers/VoiceModel.kt`` in the app), run by the same toolkit, sherpa-onnx, so a print made
here and one made on the phone are of one kind. The rules for trusting a match are in naming.py.
"""

from __future__ import annotations

import base64
import json
import logging
import os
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
        return self._people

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
        """Forgets a person, with every print of theirs."""
        with self._lock:
            self._load().remove(self.get(person))
            self._save()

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
