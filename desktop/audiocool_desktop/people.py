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
that a print that turns out wrong can be found and removed. A person is matched by their prints
of the current model, those of each profile of theirs (below) together, each weighted by its
seconds.

A voice with less than ``MIN_SECONDS`` of its own, but ``SAMPLE_MIN_SECONDS`` or more, is kept
as a sample: a print like the others, of the same shape, in ``samples`` beside ``prints``.
Samples add up: a profile's voice is its prints and samples of the current model together, each
weighted by its seconds, so that every second of the person's speech counts the same whichever
recording it came from. A profile is matched against other recordings only once what counts of
it comes to ``MIN_SECONDS``: each session once, by the most one recording of it gave
(``People._counted_seconds``), since a session's recordings may be one meeting heard twice. A
print counts as enough by itself. Until one of their profiles is, a person is one of the library
for everything that goes by name, and not recognized. Samples are a list of their own so that a version of the
app from before them, which knows ``prints`` only, never matches anybody on less than
``MIN_SECONDS``; it keeps them as they are when it writes the file.

    "samples": [{"id": "...", "model": ..., "modelSha256": ..., "vector": ..., "seconds": 18.4,
                 "session": ..., "recording": ..., "voices": [1002], "title": ..., "date": ..., "addedAt": ...}]

A print or sample that two voices of one recording gave keeps what each gave (``parts``: their
voices, vector and seconds), so that one of them remembered again replaces its own part only.

Each print and sample, and each of its parts, says how its voice was heard (``heard``) and how
good its sound was (``quality``), each with a version of its own (``v``) so that a later version
can tell what it is reading:

    "heard":   {"v": 1, "band": "narrow", "hfDb": -53.2, "via": "meeting"},
    "quality": {"v": 1, "pieces": 12, "agreement": 0.71, "stnrDb": 31.4, "norm": 20.3}

``band`` is measured on the speech the print is made of (``heard_in``): the energy from 4 to
7.5 kHz against that from 0.3 to 3.4 kHz (``hfDb``) is below ``NARROW_DB`` for a voice that came
through a telephone's band, "narrow", and "wide" for anything else. Each stretch of the voice alone
is measured on its own and the stretches' energy added up (``band_db``), as the steps where two
stretches are run together have sound of their own above 4 kHz. Of a recording whose channels the
models hear mixed (a meeting recorded with headphones on, its microphone beside its sound; a file
of two channels), each stretch is measured on the channel with the most of its energy, which
carries the voice there (``voice_stretches``): mixed, a room's sound on the microphone would read a
phone line's voice as a meeting's. The print is made of the mix, as the models hear it. (The
voice-quality study's recordings are of one channel: that rule is not measured on open data.)
``via`` is how the recording reached the desktop (``VIA``). ``quality`` is the print's pieces, how
alike they are to each other (the mean cosine of each pair), the signal-to-noise ratio within the
speech and the mean length of the model's output before it is made of unit length: kept for later,
not used in matching. An entry without ``heard`` (remembered by an older version) wasn't measured
and counts as the wide band. A telephone's prints are in ``prints`` and ``samples`` with the rest,
so that an older version, which knows nothing of bands, still matches by them.

A person's prints and samples are grouped into profiles, the ways they sound: by band first, then
by sound. Each entry names its profile (``profile``), and the one that started a profile says why
(``newProfile``): ``{"why": "first"}`` for the person's first; ``"band"``, the first of its band;
``"sound"``, a voice of ``MIN_SECONDS`` or more less than ``JOIN`` alike to each profile of the
person's in its band (``"alike"``: to the nearest), which sounded different; ``"confirmed": true``
where a person confirmed a name suggested across the band. Such a voice, of a person with no
profile of its band recognized, is kept so that it names from then on, as the page says Yes does:
it joins the nearest of the band's profiles that a voice sounding different didn't start, if it
is ``JOIN`` alike to it (the samples already kept there, say), and else starts a "band" profile,
never a "sound" one. A profile's id says which kind it is:
"f" for the first of a person's band, made from the person and the band, "s" for one that a voice
sounding different started, made at random (``Profile.sound``), so that it stays so whichever of
its entries goes and whatever an older version writes. A voice remembered otherwise joins the
nearest profile of its band; a sample, always, where the band has one: so little speech can't say
that a voice sounds different. An entry without a profile, or of a profile of another band (an
older version's), belongs to the first profile of its band (``_band_profile``): a library from
before profiles is one profile for each band. Each profile is matched on its own, by its
seconds-weighted average, and is recognized on its own (a print, or samples that come to
``MIN_SECONDS``): samples add up within a profile, not across them. A person's score is that of
their best profile of the voice's band or, where they have none recognized there, of the other
band, which naming.py then only suggests. A match marks a profile that a voice sounding different
started and only one session has given (``"once"``: the sessions of its prints, and of those of
its samples at least ``JOIN`` alike to what other sessions gave it), which naming.py names nobody
by either; and, only where the window near the line between the bands is set
(naming.PRINT_NEAR_DB, off as the desktop ships), one all of whose speech was measured in it
(``"near"``, ``near_line``).

A person may also have a picture: the latest one of them cut from their own tile in a meeting's
screen, a small square JPEG in ``people-pictures/`` beside ``people.json``, readable by its owner
only, and in their record where it came from (``picture``: the file, the session and its date,
the recording, the moment and the box). ``noPicture`` says somebody asked for none to be kept;
``pictureSources`` are the sessions that last gave them one, where another is looked for when
theirs is taken back. A picture no record names (``people.json`` was damaged and set aside) is
deleted when the library is read.

    "picture": {"file": "p4f2a9c81d3e-1a2b3c4d.jpg", "session": "a1b2c3d4e5f6", "date": 1790000000000,
                "recording": "r1", "t": 61000, "box": [120, 40, 270, 190], "at": 1790000500000}

Each print and sample keeps the speech it is made of, to be listened to (``clip``): its voice's
longest stretches alone, up to ``MAX_SECONDS``, run together (``voice_speech``), 16 kHz mono as
the model heard them, as AAC in MP4 (audio.m4a_bytes), in a file of its own in ``people-clips/``
beside ``people.json``, readable by its owner only, with a name made at random as a picture's is.
Of one made of ``parts``, each part keeps its own, the speech of its voice. Its record says the
file, its seconds, when it was kept and how (``made``): "remembered", with its print, or "later",
cut from the print's meeting as its transcript then was, for one kept before clips were
(App.queue_clips); ``"transcriptChanged": true`` where that transcript gave the voice other seconds
of its own than the print or sample says it was made of (it was corrected since), so that the
clip may not be what the print heard. A clip outlives its meeting, as its print does; it goes with
its print or sample, with the profile and with the person it is of, and a clip no record names (a
version from before clips, which keeps none, replaced its print) is deleted when the library is
read, but for as long as a ``people.json`` that couldn't be read is set aside beside it (which may
be put back). Nothing of it goes into the library of sessions or to the phone.

    "clip": {"file": "c4f2a9c81d3e-1a2b3c4d.m4a", "seconds": 120.0, "at": 1790000500000, "made": "remembered"}

The model is the phone's (3D-Speaker's ERes2Net, English; the same file at the same revision
as ``speakers/VoiceModel.kt`` in the app), run by the same toolkit, sherpa-onnx, so a print made
here and one made on the phone are of one kind. The rules for trusting a match are in naming.py.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import os
import re
import secrets
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from . import naming
from .config import atomic_write_text
from .naming import BANDS, NARROW, WIDE
from .sessionfmt import BadInput, now_ms

log = logging.getLogger(__name__)

FILE = "people.json"
#: The folder of the people's pictures, beside ``people.json``, and what a picture is called: a
#: name made at random for it, so that a new picture never has an old one's name (the record
#: says whose it is).
PICTURES = "people-pictures"
PICTURE_NAME = re.compile(r"p[0-9a-f]{12}-[0-9a-f]{8}\.jpg")
#: The folder of the speech the prints and samples are made of (``clip``), beside ``people.json``,
#: and what a clip is called: a name made at random, as a picture's is.
CLIPS = "people-clips"
CLIP_NAME = re.compile(r"c[0-9a-f]{12}-[0-9a-f]{8}\.m4a")
#: How a clip was made (``clip.made``): with its print or sample, or cut from its meeting later.
REMEMBERED, LATER = "remembered", "later"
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

#: A voice came through a telephone's band (``heard.band`` "narrow") when the energy of its
#: speech from 4 to 7.5 kHz is this far below that from 0.3 to 3.4 kHz, or further. From the
#: voice-quality study (AMI and OpenSLR 28, open data), and kept when its prints were measured
#: again stretch by stretch (``band_db``): 464 of its 468 telephone prints are below it and 14 of
#: its 1,560 others, all of those in rooms whose echo carries little above 4 kHz. Lines from -38
#: to -44 dB gave the same wrong names there; below this one, a dial-in print read as a meeting's
#: had somebody not in the library suggested as its person (docs/evaluation/voices.md, "A voice
#: heard another way" and "Voices that sound different").
NARROW_DB = -40.0
#: The versions of ``heard`` and ``quality`` this version writes.
HEARD_V = QUALITY_V = 1
#: How a recording reached the desktop (``heard.via``): the sound of a meeting (of a recording of
#: two channels, the one that isn't the microphone of the person recording), a microphone (the
#: Record page's, or anything streamed as one channel), the phone app's recording, a file imported.
VIA = ("meeting", "mic", "phone", "file")
#: A voice of ``MIN_SECONDS`` or more remembered for a person joins the nearest of their profiles
#: of its band if it is at least this alike to that profile's voice, and starts a profile of its
#: own if it is less alike to each one: it sounded different. By band, the threshold from which a
#: voice is named there (naming.PRINT_WITHIN): a voice its profile wouldn't have named sounds
#: different from it. In the voice-quality study's prints (AMI, open data), the same person's
#: prints of two meetings in one condition were less alike than that 1 % of the time in the wide
#: band and never in the narrow one; within the wide band the voices that sounded different were
#: nearly all those heard with other voices or noise in the sound (docs/evaluation/voices.md,
#: "Voices that sound different"). Measured from 0.50 to 0.80, the threshold changed how many were
#: named right by 1.2 points at most (wideband voices; 0.9 of all), and gave no other wrong name.
JOIN = {band: values[0] for band, values in naming.PRINT_WITHIN.items()}
#: A profile's id: "f" and ten hexadecimal digits, or "s" for one a voice that sounded different
#: started (``Profile.sound``).
PROFILE_ID = re.compile(r"[fs][0-9a-f]{10}")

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


def _stretches(turns: list[tuple[int, int, int]], voice: int) -> tuple[list[tuple[int, int]], float]:
    """What a voice's print is made of: its longest stretches alone (of half a second or more),
    up to ``MAX_SECONDS``, in time order; and the seconds of speech it has to itself, all of it."""
    stretches = [(s, e) for s, e in own_speech(turns, voice) if e - s >= 500]
    seconds = sum(e - s for s, e in stretches) / 1000
    used, left = [], int(MAX_SECONDS * 1000)
    for start, end in sorted(stretches, key=lambda x: x[0] - x[1]):
        if left <= 0:
            break
        used.append((start, min(end, start + left)))
        left -= end - start
    return sorted(used), seconds


def voice_speech(samples: np.ndarray, turns: list[tuple[int, int, int]], voice: int) -> tuple[np.ndarray, float]:
    """The speech a voice's print is made of (``_stretches``), run together, from a recording
    (16 kHz mono), and the seconds of speech the voice has to itself."""
    used, seconds = _stretches(turns, voice)
    speech = np.concatenate([samples[s * RATE // 1000:e * RATE // 1000] for s, e in used]) if used else np.zeros(0, np.float32)
    return speech, seconds


def _pieces(speech: np.ndarray, embedder: Embedder) -> tuple[list[np.ndarray], list[float]]:
    """The prints of speech cut into pieces of ``PIECE_S``, each of unit length, and the length
    of each as the model made it (``quality.norm``)."""
    piece = int(PIECE_S * RATE)
    cuts = list(range(0, len(speech), piece))
    if len(cuts) > 1 and len(speech) - cuts[-1] < piece // 3:
        cuts.pop()  # a short remainder goes with the piece before it
    prints, norms = [], []
    for i, at in enumerate(cuts):
        found = embedder.embed(speech[at:cuts[i + 1] if i + 1 < len(cuts) else len(speech)])
        if found is not None:
            prints.append(unit(found))
            norms.append(float(np.linalg.norm(found)))
    return prints, norms


def voice_pieces(samples: np.ndarray, turns: list[tuple[int, int, int]], voice: int, embedder: Embedder,
                 least: float = MIN_SECONDS) -> tuple[list[np.ndarray], float]:
    """The prints of a voice's own speech in a recording (16 kHz mono), piece by piece, and the
    seconds of speech it has to itself. No pieces when that is less than ``least``: when a voice
    is matched, always ``MIN_SECONDS``; when one is remembered, ``SAMPLE_MIN_SECONDS``.

    Its longest stretches are used, up to ``MAX_SECONDS``, run together and cut into pieces of
    ``PIECE_S``.
    """
    used, seconds = _stretches(turns, voice)
    if seconds < least:
        return [], seconds
    return _pieces(voice_speech(samples, turns, voice)[0], embedder)[0], seconds


def voice_print(samples: np.ndarray, turns: list[tuple[int, int, int]], voice: int, embedder: Embedder,
                least: float = MIN_SECONDS) -> tuple[np.ndarray | None, float]:
    """A voice's print from a recording and its speaker turns, and the seconds of speech that
    went into it: the average of its pieces' prints (``voice_pieces``). No print (None) when
    the voice has less than ``least`` to itself: the seconds are then how much it has."""
    prints, seconds = voice_pieces(samples, turns, voice, embedder, least)
    if not prints:
        return None, seconds
    return unit(np.mean(prints, axis=0)), min(seconds, MAX_SECONDS)


@dataclass
class VoiceSound:
    """A voice's print from a recording, piece by piece, with how it was heard and how good its
    sound was (``voice_sound``)."""

    pieces: list[np.ndarray]
    #: The seconds of speech the voice has to itself.
    seconds: float
    #: ``{"v", "band", "hfDb"}`` (``heard_in``; ``via`` is the caller's to say), or None.
    heard: dict | None = None
    #: ``{"v", "pieces", "agreement", "stnrDb", "norm"}`` (``quality_of``), or None.
    quality: dict | None = None

    @property
    def vector(self) -> np.ndarray | None:
        """The voice's print: the average of its pieces' (as ``voice_print``)."""
        return unit(np.mean(self.pieces, axis=0)) if self.pieces else None

    @property
    def band(self) -> str | None:
        return self.heard["band"] if self.heard else None


def voice_sound(samples: np.ndarray, turns: list[tuple[int, int, int]], voice: int, embedder: Embedder,
                least: float = MIN_SECONDS, tracks: np.ndarray | None = None) -> VoiceSound:
    """A voice's print as ``voice_pieces`` makes it, and the measures of the speech it is made
    of: the band it was heard in (``heard_in``, stretch by stretch; with ``tracks``, the
    recording's channels apart where ``samples`` mixes them, on the channel that carries the
    voice: ``voice_stretches``) and its quality (``quality_of``). The print is made of
    ``samples`` all the same. No pieces, and nothing measured, when the voice has less than
    ``least`` of its own speech."""
    used, seconds = _stretches(turns, voice)
    if seconds < least:
        return VoiceSound([], seconds)
    speech = voice_speech(samples, turns, voice)[0]
    prints, norms = _pieces(speech, embedder)
    if not prints:
        return VoiceSound([], seconds)
    return VoiceSound(prints, seconds, heard_in(voice_stretches(samples, turns, voice, tracks)), quality_of(prints, norms, speech))


# ---------------------------------------------------------------------------------------------
# How a voice was heard, and how good its sound was


#: The window of the band's measure: 512 samples (32 ms), half of each the next one's.
BAND_WINDOW = 512


def _carrier(stretch: np.ndarray) -> np.ndarray:
    """A stretch of sound as its band is measured: of several channels, (channels, samples), the
    one with the most of the stretch's energy, which carries the voice there."""
    x = np.asarray(stretch, np.float64)
    if x.ndim == 2:
        x = x[int(np.argmax(np.einsum("ij,ij->i", x, x)))] if len(x) else np.zeros(0)
    return x


def band_db(speech: np.ndarray | list[np.ndarray]) -> float | None:
    """The energy of speech (16 kHz mono) from 4 to 7.5 kHz against that from 0.3 to 3.4 kHz, in
    dB, from Welch's average of the periodograms of windows of ``BAND_WINDOW``, as the
    voice-quality study measured it. A telephone's band carries next to nothing above 3.4 kHz.

    Given a voice's stretches (a list of them), each is measured on its own and the windows of
    all of them averaged together, each window counting the same: no window then spans the join
    between two stretches, a step in the sound with energy of its own above 4 kHz, which would
    read a telephone's voice nearer a meeting's the more its speech is cut up. A stretch shorter
    than one window is left out. Given one array, it is measured whole: the voice's speech run
    together is what the study measured, and what this measured before. A stretch of several
    channels apart, (channels, samples), is measured on the channel with the most of its energy
    (``_carrier``): the others' sound would be measured with the voice's if they were mixed, a
    room's on a microphone beside a phone line's voice in a meeting's sound. None for less sound
    than one window."""
    from scipy import signal

    stretches = [_carrier(x) for x in (speech if isinstance(speech, list) else [speech])]
    stretches = [x for x in stretches if len(x) >= BAND_WINDOW]
    if not stretches:
        return None
    high = low = 0.0
    for x in stretches:
        freqs, power = signal.welch(x, RATE, nperseg=BAND_WINDOW)
        windows = 1 + (len(x) - BAND_WINDOW) // (BAND_WINDOW // 2)  # as many as Welch averaged
        high += windows * float(power[(freqs >= 4000) & (freqs <= 7500)].sum())
        low += windows * float(power[(freqs >= 300) & (freqs <= 3400)].sum())
    return float(10 * np.log10((high + 1e-20) / (low + 1e-20)))


def heard_in(speech: np.ndarray | list[np.ndarray]) -> dict | None:
    """The band speech was heard in: ``{"v", "band", "hfDb"}``, "narrow" where ``band_db`` is
    below ``NARROW_DB`` (a telephone line), else "wide". A voice's speech is given as its
    stretches, each measured on its own (``band_db``). None for too little sound to say."""
    db = band_db(speech)
    if db is None:
        return None
    return {"v": HEARD_V, "band": NARROW if db < NARROW_DB else WIDE, "hfDb": round(db, 1)}


def voice_stretches(samples: np.ndarray, turns: list[tuple[int, int, int]], voice: int,
                    tracks: np.ndarray | None = None) -> list[np.ndarray]:
    """The stretches of a recording (16 kHz mono) a voice's print is made of (``_stretches``),
    each on its own, as the band is measured on them (``heard_in``). ``tracks`` are the
    recording's channels apart, (channels, samples) on the timeline of ``samples``, where
    ``samples`` is them mixed: each stretch is then of every channel, for the band to be measured
    on the one that carries the voice there (``band_db``). A stretch they don't reach is of
    ``samples``."""
    used, _ = _stretches(turns, voice)
    apart = tracks is not None and np.ndim(tracks) == 2 and len(tracks) > 1
    out = []
    for s, e in used:
        start, end = s * RATE // 1000, e * RATE // 1000
        out.append(tracks[:, start:end] if apart and tracks.shape[1] >= end else samples[start:end])
    return out


def stnr_db(speech: np.ndarray) -> float | None:
    """The signal-to-noise ratio within speech, as NIST's ``stnr`` takes it: the loud end of its
    20 ms frames' energies (the 95th percentile, frames every 10 ms) over the quiet end (the
    10th), in dB. None for less than one frame."""
    x = np.asarray(speech, np.float64)
    if len(x) < 320:
        return None
    total = np.concatenate([[0.0], np.cumsum(x * x)])
    starts = np.arange(0, len(x) - 320 + 1, 160)
    energy = 10 * np.log10(np.maximum((total[starts + 320] - total[starts]) / 320, 0.0) + 1e-12)
    return float(np.percentile(energy, 95) - np.percentile(energy, 10))


def quality_of(pieces: list[np.ndarray], norms: list[float], speech: np.ndarray) -> dict:
    """The measures of a print's sound kept beside it: how many pieces it is made of, how alike
    they are to each other (the mean cosine of each pair; a voice heard badly, or that isn't one
    person, has pieces that disagree), the speech's own signal-to-noise ratio (``stnr_db``), and
    the mean length of the model's output for its pieces before they were made of unit length."""
    out: dict[str, Any] = {"v": QUALITY_V, "pieces": len(pieces)}
    if len(pieces) >= 2:
        both = np.stack(pieces) @ np.stack(pieces).T
        out["agreement"] = round(float((both.sum() - np.trace(both)) / (len(pieces) * (len(pieces) - 1))), 3)
    stnr = stnr_db(speech)
    if stnr is not None:
        out["stnrDb"] = round(stnr, 1)
    if norms:
        out["norm"] = round(float(np.mean(norms)), 2)
    return out


def _heard(heard: Any) -> dict | None:
    """``heard`` as it is kept: its known fields of the right kinds (``{"v", "band", "hfDb",
    "via"}`` and ``"later"``, measured after the voice was remembered); None if it says no band."""
    if not (isinstance(heard, dict) and heard.get("band") in BANDS):
        return None
    out: dict[str, Any] = {"v": HEARD_V, "band": heard["band"]}
    if _number(heard.get("hfDb")) is not None:
        out["hfDb"] = round(float(heard["hfDb"]), 1)
    if heard.get("via") in VIA:
        out["via"] = heard["via"]
    if heard.get("later") is True:
        out["later"] = True
    return out


def _quality(quality: Any) -> dict | None:
    """``quality`` as it is kept: its known fields of the right kinds; None if it has none."""
    if not isinstance(quality, dict):
        return None
    out: dict[str, Any] = {"v": QUALITY_V}
    if isinstance(quality.get("pieces"), int) and not isinstance(quality["pieces"], bool) and quality["pieces"] >= 0:
        out["pieces"] = quality["pieces"]
    for key, digits in (("agreement", 3), ("stnrDb", 1), ("norm", 2)):
        if _number(quality.get(key)) is not None:
            out[key] = round(float(quality[key]), digits)
    return out if len(out) > 1 else None


def near_line(hf_db: Any) -> bool:
    """Whether a band measured at ``hf_db`` is near the line between the two, so that it may be
    the other: within naming.PRINT_NEAR_DB, and never while that is off (None), as it ships."""
    window, db = naming.PRINT_NEAR_DB, _number(hf_db)
    return window is not None and db is not None and window[0] <= db < window[1]


def _measured(entry: dict) -> dict | None:
    """An entry's ``heard``, if it is of a version that says a band."""
    heard = entry.get("heard")
    if isinstance(heard, dict) and isinstance(heard.get("v"), int) and not isinstance(heard["v"], bool) and heard["v"] >= 1 \
            and heard.get("band") in BANDS:
        return heard
    return None


def entry_band(entry: dict) -> str:
    """The band a print or sample was heard in: its ``heard.band`` (of any version of ``heard``
    that says one), or the wide band for one that wasn't measured."""
    heard = _measured(entry)
    return heard["band"] if heard else WIDE


def entry_near(entry: dict) -> bool:
    """Whether a print or sample was heard near the line between the bands (``near_line``). One
    that wasn't measured is taken as the wide band it always was, and isn't."""
    heard = _measured(entry)
    return bool(heard) and near_line(heard.get("hfDb"))


def _of_parts(parts: list[dict]) -> tuple[dict | None, dict | None]:
    """The ``heard`` and ``quality`` of a print or sample made of ``parts`` (what each voice of
    its recording gave): those of its one part; of several, the band most of their seconds were
    heard in and the way the most of them came, the other figures weighted by the parts' seconds
    (and the pieces added up)."""
    if len(parts) == 1:
        return _heard(parts[0].get("heard")), _quality(parts[0].get("quality"))
    weights = [max(float(p.get("seconds") or 0.0), 0.0) for p in parts]
    heard = [(h, w) for p, w in zip(parts, weights) if (h := _heard(p.get("heard"))) is not None]
    out_heard = None
    if heard:
        by_band: dict[str, float] = {}
        for h, w in heard:
            by_band[h["band"]] = by_band.get(h["band"], 0.0) + w
        band = max(BANDS, key=lambda b: (by_band.get(b, -1.0), b == NARROW))
        out_heard = {"v": HEARD_V, "band": band}
        dbs = [(h["hfDb"], w) for h, w in heard if "hfDb" in h]
        if dbs and sum(w for _, w in dbs) > 0:
            out_heard["hfDb"] = round(sum(db * w for db, w in dbs) / sum(w for _, w in dbs), 1)
        most = max(heard, key=lambda hw: hw[1])[0]
        if "via" in most:
            out_heard["via"] = most["via"]
    measured = [(q, w) for p, w in zip(parts, weights) if (q := _quality(p.get("quality"))) is not None]
    out_quality = None
    if measured:
        out_quality = {"v": QUALITY_V}
        if all("pieces" in q for q, _ in measured):
            out_quality["pieces"] = sum(q["pieces"] for q, _ in measured)
        for key, digits in (("agreement", 3), ("stnrDb", 1), ("norm", 2)):
            found = [(q[key], w) for q, w in measured if key in q]
            if found and sum(w for _, w in found) > 0:
                out_quality[key] = round(sum(v * w for v, w in found) / sum(w for _, w in found), digits)
    return out_heard, out_quality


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


def _clip(record: Any) -> dict | None:
    """A ``clip`` as it is kept, if it names a clip's file (``CLIP_NAME``); None otherwise."""
    return record if isinstance(record, dict) and isinstance(record.get("file"), str) and CLIP_NAME.fullmatch(record["file"]) else None


def _clip_holders(entry: dict) -> list[dict]:
    """What of a print or sample keeps a clip of its own: each of its parts, where several voices
    of its recording gave it (``parts``, well formed: else it is one part, as ``_combined`` takes
    it), and else the print or sample itself."""
    parts = entry.get("parts")
    return parts if isinstance(parts, list) and parts and all(_part(p) for p in parts) else [entry]


def _clip_files(entry: dict | None) -> set[str]:
    """The names of the clips' files a print or sample names, its own and its parts'."""
    if not isinstance(entry, dict):
        return set()
    holders = [entry, *(p for p in entry.get("parts") or [] if isinstance(p, dict))] if isinstance(entry.get("parts"), list) else [entry]
    return {found["file"] for holder in holders if (found := _clip(holder.get("clip"))) is not None}


def kept_seconds(seconds: float) -> float:
    """The seconds of a voice's own speech as a print or sample keeps them, once no more than
    ``MAX_SECONDS``: to a tenth, a sample's rounded down (so that samples never add up to more
    than they hold)."""
    own = float(seconds)
    return round(own, 1) if own >= MIN_SECONDS else tenths(own)


def _bare(entry: dict) -> dict:
    """A print or sample for showing: without its numbers, or its parts' numbers (nor its clip's
    record: ``People.all`` says what there is to play)."""
    return {k: v for k, v in entry.items() if k not in ("vector", "parts", "clip")}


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
# Profiles: the ways a person sounds


def _band_profile(person_id: str, band: str) -> str:
    """The id of a person's first profile of a band, the one a print or sample without a profile
    of its own belongs to (an older version's): made of the person and the band, so that it is the
    same each time the library is read."""
    return "f" + hashlib.sha256(f"{person_id} {band}".encode()).hexdigest()[:10]


def _membership(person: dict) -> list[tuple[str, str, list[dict]]]:
    """A person's profiles, as ``(id, band, prints and samples)``, the oldest first (by the
    oldest of each, ``addedAt``; of those added in the same millisecond, as they are listed, prints
    first), whatever model made them. An entry is of the profile it names if that profile is of
    its band (a profile's band is its oldest entry's, and a band's first profile is of that band);
    else, as one without a profile, of its band's first profile."""
    # (A stable sort: entries are appended as they are remembered, and their ids are random.)
    entries = sorted((x for kind in ("prints", "samples") for x in person.get(kind) or [] if isinstance(x, dict)),
                     key=lambda x: _number(x.get("addedAt")) or 0.0)
    bands = {_band_profile(person["id"], band): band for band in BANDS}
    groups: dict[str, list[dict]] = {}
    for x in entries:
        band, pid = entry_band(x), x.get("profile")
        if not (isinstance(pid, str) and PROFILE_ID.fullmatch(pid)) or bands.setdefault(pid, band) != band:
            pid = _band_profile(person["id"], band)
        groups.setdefault(pid, []).append(x)
    return [(pid, bands[pid], xs) for pid, xs in groups.items()]


@dataclass
class Profile:
    """One way a person sounds: some of their prints and samples (``entries``, of any model), and
    of those what it is matched by with the current model (``voice``: (entry, vector, seconds,
    whether a print), as ``People._entries``)."""

    id: str
    band: str
    entries: list[dict]
    voice: list[tuple[dict, np.ndarray, float, bool]]

    @property
    def stored(self) -> np.ndarray:
        """Its stored voice: the unit sum of its prints and samples, each weighted by its seconds."""
        return unit(np.sum([unit(v) * w for _, v, w, _ in self.voice], axis=0))

    @property
    def line(self) -> list[tuple[Any, float, bool]]:
        return [(x.get("session"), w, is_print) for x, _, w, is_print in self.voice]

    @property
    def counted(self) -> float:
        """The seconds that count towards ``MIN_SECONDS`` (``People._counted_seconds``)."""
        return People._counted_seconds(self.line)

    @property
    def recognized(self) -> bool:
        """Whether it is matched in other recordings: it has a print, or its samples come to
        ``MIN_SECONDS`` (each session once)."""
        return any(is_print for _, _, is_print in self.line) or round(self.counted, 1) >= MIN_SECONDS

    @property
    def seconds(self) -> float:
        return sum(w for _, _, w, _ in self.voice)

    @property
    def prints(self) -> int:
        return sum(1 for _, _, _, is_print in self.voice if is_print)

    @property
    def samples(self) -> int:
        return sum(1 for _, _, _, is_print in self.voice if not is_print)

    @property
    def started(self) -> dict | None:
        """What its first entry says of why it was made (``newProfile``), if any does; for one a
        voice that sounded different started whose first entry is gone, ``{"why": "sound"}``."""
        found = next((x["newProfile"] for x in self.entries if isinstance(x.get("newProfile"), dict)), None)
        return found if found is not None or not self.id.startswith("s") else {"why": "sound"}

    @property
    def sound(self) -> bool:
        """Whether a voice that sounded different within its band started it ("sound"). Its id
        says so ("s"), and every entry of it carries the id (``profile``), so that it stays one
        whichever entry goes: the one that started it deleted, or kept again in the other band, or
        kept again by an older version, which knows nothing of profiles."""
        return (self.started or {}).get("why") == "sound"

    def _alike_to_rest(self, i: int) -> float:
        """How like the rest of the profile its ``i``-th print or sample is: its prints and samples
        of other sessions, weighted by their seconds, as two of one meeting (its two recordings)
        would only say that meeting sounds like itself. -1 where there is no rest."""
        session = self.voice[i][0].get("session")
        rest = [unit(v) * w for j, (x, v, w, _) in enumerate(self.voice) if j != i and x.get("session") != session]
        return float(np.dot(unit(np.sum(rest, axis=0)), unit(self.voice[i][1]))) if rest else -1.0

    @property
    def near(self) -> bool:
        """Whether its band may be the other one: every print and sample of it it is matched by
        was heard near the line between the bands (``entry_near``)."""
        return bool(self.voice) and all(entry_near(x) for x, _, _, _ in self.voice)

    @property
    def once(self) -> bool:
        """Whether it is a way of sounding heard in one meeting only: started by a voice that
        sounded different within its band (``sound``), with nothing of another session in it yet
        that sounds like it. Such a voice is often one that holds somebody else's speech too, and
        others' voices in the same sound are alike, so it names nobody until another meeting backs
        it (naming.py, ``"once"``). What backs it is a print of another session (a print joins a
        profile only at ``JOIN`` alike or more), or a sample at least that alike to what other
        sessions gave the profile (``_alike_to_rest``): a sample joins the nearest profile of its
        band however unlike it is, and two of one meeting are alike to each other."""
        if not self.sound:
            return False
        sessions = {x.get("session") for x, _, _, is_print in self.voice if is_print}
        for i, (x, _, _, is_print) in enumerate(self.voice):
            if not is_print and x.get("session") not in sessions and self._alike_to_rest(i) >= JOIN[self.band]:
                sessions.add(x.get("session"))
        return len(sessions) < 2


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
            unread = False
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
                unread = True
                try:
                    os.replace(self.path, aside)
                except OSError:
                    pass
            self._people = people
            self._clear_unnamed_pictures()
            if not unread:
                self._clear_unnamed_clips()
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
        numbers, with what there is to play of it (``clips``, ``_shown_clips``), and the seconds of
        speech in all of them. A sample whose seconds are damaged (``sample_seconds``) isn't shown
        or counted; it stays in the file."""
        with self._lock:
            shown = []
            for p in sorted(self._load(), key=lambda p: p["name"].casefold()):
                samples = [x for x in _samples(p) if sample_seconds(x) is not None]
                shown.append({**{k: v for k, v in p.items() if k not in ("prints", "samples")},
                              "prints": [{**_bare(x), "clips": self._shown_clips(x)} for x in p["prints"]],
                              "samples": [{**_bare(x), "clips": self._shown_clips(x)} for x in samples],
                              "seconds": round(sum(float(x.get("seconds") or 0) for x in p["prints"]) + sum(sample_seconds(x) for x in samples), 1)})
            return shown

    def standing(self, embedder: Embedder) -> dict[str, dict]:
        """Where each person stands with the current model, by id: ``{"seconds", "recognized"}``,
        the seconds of their speech that count towards ``MIN_SECONDS`` in the profile that has the
        most (``Profile.counted``: samples add up within a profile, as they are one way the person
        sounds), and whether they are recognized, matched in other recordings: whether any profile
        of theirs is."""
        with self._lock:
            return {p["id"]: self._stand([π.line for π in self._profiles(p, embedder)]) for p in self._load()}

    @classmethod
    def _stand(cls, lines: list[list[tuple[Any, float, bool]]]) -> dict:
        """``standing``'s answer for a person whose profiles count these (``Profile.line``)."""
        counted = [round(cls._counted_seconds(line), 1) for line in lines]
        return {"seconds": max(counted, default=0.0),
                "recognized": any(any(is_print for _, _, is_print in line) or c >= MIN_SECONDS for line, c in zip(lines, counted))}

    def after(self, person: str, session: str, recording: str, voice: int, seconds: float, embedder: Embedder,
              band: str | None = None) -> dict:
        """Where a person would stand (as ``standing``) if a voice of a recording with
        ``seconds`` of its own speech were remembered for them now (``remember``): in the profile
        of what they have from that recording, if anything; else, as nobody can tell how the voice
        sounds before its print is made, in their profile with the most that counts (of ``band``,
        the band the voice was heard in, where that is known: none there, it would be a profile
        of its own). Where the band isn't known (matched by a version from before bands), as it
        would stand them in the band where that is worse: remembering measures the band, and the
        voice may join a profile of theirs or start one of its own, whichever band they are known
        in."""
        with self._lock:
            who = self.get(person)
            old, parts = self._combined(who, embedder, session, recording, voice, None, seconds)
            total = round(sum(part["seconds"] for part in parts), 1)
            profiles = self._profiles(who, embedder)
            if old is None and band is None and any(π.voice for π in profiles):
                return min((self.after(person, session, recording, voice, seconds, embedder, band=b) for b in BANDS),
                           key=lambda s: (s["recognized"], s["seconds"]))
            target = next((π for π in profiles if any(x is old for x in π.entries)), None) if old is not None else None
            if target is None:
                pool = [π for π in profiles if π.voice and (band is None or π.band == band)]
                target = max(pool, key=lambda π: π.counted) if pool else None  # (of equals, the oldest)
            lines = [[(x.get("session"), w, is_print) for x, _, w, is_print in π.voice if x is not old] for π in profiles]
            mine = (session, total, total >= MIN_SECONDS)
            if target is None:
                lines.append([mine])
            else:
                lines[profiles.index(target)].append(mine)
            return self._stand(lines)

    def profiles(self, embedder: Embedder) -> dict[str, list[dict]]:
        """Each person's profiles for showing, by person, the oldest first: ``{"id", "band",
        "prints", "samples", "seconds", "recognized", "entries", "sessions"}`` and, for one made
        because a voice sounded different, ``"started"`` (its ``newProfile``). ``prints``,
        ``samples`` and ``seconds`` are of the current model, as it is matched by; ``entries`` are
        the ids of all its prints and samples, of any model, and ``sessions`` the sessions they
        came from (``{"session", "title", "date"}``), the latest first."""
        with self._lock:
            out = {}
            for p in self._load():
                shown = []
                for π in self._profiles(p, embedder):
                    sessions: dict[str, dict] = {}
                    for x in π.entries:
                        if isinstance(x.get("session"), str):
                            sessions.setdefault(x["session"], {"session": x["session"], "title": x.get("title") or "", "date": x.get("date") or 0})
                    item = {"id": π.id, "band": π.band, "prints": π.prints, "samples": π.samples, "seconds": round(π.seconds, 1),
                            "recognized": π.recognized, "entries": [x.get("id") for x in π.entries],
                            "sessions": sorted(sessions.values(), key=lambda s: (-(_number(s["date"]) or 0), s["session"]))}
                    if π.started and π.started.get("why") in ("band", "sound"):
                        item["started"] = dict(π.started)
                    shown.append(item)
                out[p["id"]] = shown
            return out

    def started_in(self, session: str) -> list[dict]:
        """The profiles voices of a session started because they sounded different (``newProfile``
        "band" or "sound"): ``{"person", "name", "profile", "band", "why", "voices", "recording"}``,
        with ``"alike"`` and ``"confirmed"`` where they are kept."""
        with self._lock:
            out = []
            for p in self._load():
                for pid, band, xs in _membership(p):
                    for x in xs:
                        started = x.get("newProfile")
                        if x.get("session") == session and isinstance(started, dict) and started.get("why") in ("band", "sound"):
                            item = {"person": p["id"], "name": p["name"], "profile": pid, "band": band, "why": started["why"],
                                    "voices": [v for v in x.get("voices") or [] if isinstance(v, int)], "recording": x.get("recording")}
                            for key in ("alike", "confirmed"):
                                if key in started:
                                    item[key] = started[key]
                            out.append(item)
            return out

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

    def _profiles(self, person: dict, embedder: Embedder, shape: tuple | None = None) -> list[Profile]:
        """A person's profiles (``_membership``), each with what it is matched by with this model
        (``_entries``), the oldest first."""
        usable = {id(item[0]): item for item in self._entries(person, embedder, shape)}
        return [Profile(pid, band, xs, [usable[id(x)] for x in xs if id(x) in usable]) for pid, band, xs in _membership(person)]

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
        """Whether a person is matched in other recordings: a profile of theirs is
        (``Profile.recognized``): it has a print of this model (one counts as enough by itself,
        whatever seconds it says, as prints always have), or what counts of its samples comes to
        ``MIN_SECONDS`` (``_counted_seconds``)."""
        return any(π.recognized for π in self._profiles(person, embedder, shape))

    def match(self, vector: np.ndarray, embedder: Embedder, pieces: list[np.ndarray] | None = None, band: str | None = None) -> list[dict]:
        """How like each recognized person a print is, most alike first: ``{"person", "name",
        "score", "seconds", "prints", "against", "profile"}`` (and ``"samples"``, how many, when
        there are any; ``"once"`` and ``"near"``, ``Profile.once`` and ``Profile.near``, where
        true). A person is as alike as the profile of theirs the print is most like, of those
        recognized (``Profile.stored``: its prints and samples of this model together, each
        weighted by the seconds of speech in it); ``seconds``, ``prints`` and ``samples`` are that
        profile's, ``against`` its band and ``profile`` its id (by which deleting a print of it
        takes back what it gave: App.voice_taken_from). A print heard in ``band`` is set against
        the person's profiles of that band, where they have one, else against those of the other
        band (which naming.py only ever suggests); without a band, against all of them. A person
        with no profile recognized yet is left out. With the ``pieces`` the print was made of,
        also how like that profile each of them is (``"pieces"``): a voice that is somebody's is
        theirs piece by piece, not only on average."""
        out = []
        probe = unit(vector)
        with self._lock:
            for p in self._load():
                ways = [π for π in self._profiles(p, embedder, vector.shape) if π.voice and π.recognized]
                if not ways:
                    continue
                chosen = [π for π in ways if band is None or π.band == band] or ways
                scored = [(float(np.dot(π.stored, probe)), π) for π in chosen]
                score, best = max(scored, key=lambda s: s[0])  # (of equals, the oldest)
                found = {"person": p["id"], "name": p["name"], "score": round(score, 4), "seconds": round(best.seconds, 1),
                         "prints": best.prints, "against": best.band, "profile": best.id}
                if best.near:
                    found["near"] = True
                if best.once:
                    found["once"] = True
                if best.samples:
                    found["samples"] = best.samples
                if pieces is not None:
                    stored = best.stored
                    found["pieces"] = [round(float(np.dot(stored, unit(piece))), 3) for piece in pieces if piece.shape == vector.shape]
                out.append(found)
        return sorted(out, key=lambda m: -m["score"])

    def _combined(self, who: dict, embedder: Embedder, session: str, recording: str, voice: int,
                  vector: np.ndarray | None, seconds: float, heard: dict | None = None,
                  quality: dict | None = None, clip: dict | None = None) -> tuple[dict | None, list[dict]]:
        """What remembering a voice of a recording would make of what a person has from that
        recording: the print or sample it replaces (None if there is none), and the parts of the
        one it makes, each what one voice gave (``{"voices", "vector", "seconds"}``, and how it was
        heard, its quality and its speech's ``clip`` where they are known): the parts kept before,
        but the voice's own, and the voice's now. A print or sample without parts (one voice's, or
        merged by a version from before parts were kept) is one part; merged, it goes whole when one
        of its voices is remembered again, as it always did, since what each gave can't be taken out
        of it."""
        old = next((x for x in self._usable(who, embedder) + self._usable(who, embedder, "samples")
                    if x.get("session") == session and x.get("recording") == recording), None)
        parts: list[dict] = []
        if old is not None:
            kept = old.get("parts")
            if not (isinstance(kept, list) and kept and all(_part(p) for p in kept)):
                kept = [{"voices": list(old.get("voices") or []), "vector": old["vector"], "seconds": float(old.get("seconds") or 1.0),
                         **{k: old[k] for k in ("heard", "quality", "clip") if isinstance(old.get(k), dict)}}]
            parts = [dict(p) for p in kept if voice not in p["voices"]]
        parts.append({"voices": [voice], "vector": encode(unit(vector)) if vector is not None else None, "seconds": kept_seconds(seconds),
                      **({"heard": heard} if heard else {}), **({"quality": quality} if quality else {}), **({"clip": clip} if clip else {})})
        return old, parts

    def _profile_for(self, who: dict, embedder: Embedder, old: dict | None, made: dict, confirmed: bool) -> dict:
        """The profile a print or sample about to be kept goes to: ``{"profile"}``, and
        ``"newProfile"`` (why it starts one) where it does. What replaces something of the same
        recording, heard in the same band, stays in its profile. Else, by the band it was heard
        in: the person's first profile of that band starts there ("first", or "band" for a person
        known in the other band only, with how alike it is to the nearest profile there); a sample
        joins the nearest profile of the band, and so does a print at least ``JOIN`` alike to it; a
        print less alike to every one of the band starts a profile of its own ("sound").

        With ``confirmed``, where none of the person's profiles of the band is recognized, the
        voice is kept so that it names from then on, as the page said Yes would: it joins only a
        profile of the band that a voice sounding different didn't start (such a one names nobody
        until another meeting backs it: ``Profile.once``), and where it joins none, it starts a
        "band" profile, an "f" one, beside what the band has."""
        band, vector = entry_band(made), decode(made["vector"])
        if old is not None:
            pid = next(pid for pid, _, xs in _membership(who) if any(x is old for x in xs))
            if entry_band(old) == band:
                return {"profile": pid, **({"newProfile": old["newProfile"]} if isinstance(old.get("newProfile"), dict) else {})}
            # (Heard in another band this time, as one an older version kept, unmeasured, can be:
            # placed as if it were new, by the rest.)
        rest = {**who, **{kind: [x for x in who.get(kind) or [] if x is not old] for kind in ("prints", "samples")}}
        membership = _membership(rest)
        profiles = [π for π in self._profiles(rest, embedder, vector.shape) if π.entries]
        here = [π for π in profiles if π.band == band]
        naming_way = confirmed and not any(π.recognized for π in here)
        if naming_way:
            here = [π for π in here if not π.sound]
        alike = sorted(((float(np.dot(π.stored, vector)), π) for π in here if π.voice), key=lambda s: -s[0])
        if alike and (made["seconds"] < MIN_SECONDS or alike[0][0] >= JOIN[band]):
            return {"profile": alike[0][1].id}
        if here and not alike:
            return {"profile": here[0].id}  # (all of another model: nothing to tell it apart by)
        started: dict[str, Any] = {"why": "sound" if here and not naming_way else "band" if profiles else "first"}
        nearest = alike or sorted(((float(np.dot(π.stored, vector)), π) for π in profiles if π.voice), key=lambda s: -s[0])
        if started["why"] != "first" and nearest:
            started["alike"] = round(nearest[0][0], 3)
        if confirmed:
            started["confirmed"] = True
        # One a voice that sounded different starts has an id that says so ("s": Profile.sound).
        taken, mark = {pid for pid, _, _ in membership}, "s" if started["why"] == "sound" else "f"
        pid = _band_profile(who["id"], band) if mark == "f" else mark + secrets.token_hex(5)
        while pid in taken:
            pid = mark + secrets.token_hex(5)
        return {"profile": pid, "newProfile": started}

    # -- changing -------------------------------------------------------------------------

    def remember(self, name: str, vector: np.ndarray, seconds: float, embedder: Embedder, session: str, recording: str, voice: int,
                 title: str = "", date: int = 0, person: str | None = None, heard: dict | None = None, quality: dict | None = None,
                 confirmed: bool = False, clip: tuple[bytes, float] | None = None) -> dict:
        """Adds a voice's print to the person called ``name`` (or ``person``, by id), who is new
        if nobody is called that: as a print if ``MIN_SECONDS`` or more of speech went into it,
        else as a sample (BadInput below ``SAMPLE_MIN_SECONDS``). A person has one print or
        sample for each recording: a voice remembered again replaces what it gave, so that it
        counts once, and another voice of the same recording is averaged into it, weighted by
        their seconds (two samples of one recording that come to ``MIN_SECONDS`` are a print).
        What each voice gave is kept apart in such a print or sample (``parts``, ``_combined``),
        so that one remembered again leaves the others' speech in it.

        ``heard`` is how the voice was heard (``heard_in``, with ``via``) and ``quality`` the
        measures of its sound (``quality_of``), kept with it; without ``heard`` it counts as the
        wide band. ``clip`` is the speech it is made of, to be listened to (its file's bytes,
        audio.m4a_bytes, and its seconds): kept as the voice's (``clip``, "remembered"), and the
        clip of what it replaces is deleted. It goes to one of the person's profiles, or starts
        one (``_profile_for``); ``confirmed`` says a person confirmed a name suggested for it
        across the band, which a profile it starts keeps (``newProfile``). What came of it:
        ``kept_in``."""
        name = naming.clean_name(name)
        if not name:
            raise BadInput("the name can't be empty")
        if float(seconds) < SAMPLE_MIN_SECONDS:
            raise BadInput(f"this voice has {whole(seconds)} s of speech to itself; keeping even a sample of a voice takes {SAMPLE_MIN_SECONDS:.0f} s")
        now = now_ms()
        with self._lock:
            people = self._load()
            # (Its file first, named only once the record that names it is saved: else it goes. A
            # file that can't be written leaves the voice remembered without it, to be cut later.)
            try:
                sound = self._write_clip(*clip, made=REMEMBERED) if clip is not None else None
            except OSError:
                log.exception("The speech of a voice remembered couldn't be written: the voice is remembered without it")
                sound = None
            try:
                who = next((p for p in people if p["id"] == person), None) if person else self.named(name)
                if who is None:
                    who = {"id": "p" + secrets.token_hex(6), "name": name, "createdAt": now, "updatedAt": now, "prints": []}
                    people.append(who)
                old, parts = self._combined(who, embedder, session, recording, voice, vector, seconds, _heard(heard), _quality(quality), sound)
                total = round(sum(part["seconds"] for part in parts), 1)
                made = {"id": secrets.token_hex(6), "model": embedder.model, "modelSha256": embedder.sha256,
                        "vector": encode(unit(np.sum([unit(decode(part["vector"])) * part["seconds"] for part in parts], axis=0))),
                        "seconds": total, "session": session, "recording": recording,
                        "voices": sorted({v for part in parts for v in part["voices"]}), "title": title, "date": date, "addedAt": now}
                if len(parts) > 1:
                    made["parts"] = parts
                elif _clip(parts[0].get("clip")):
                    made["clip"] = parts[0]["clip"]
                made_heard, made_quality = _of_parts(parts)
                if made_heard:
                    made["heard"] = made_heard
                if made_quality:
                    made["quality"] = made_quality
                made.update(self._profile_for(who, embedder, old, made, confirmed))
                if old is not None:
                    for kind in ("prints", "samples"):
                        if any(x is old for x in who.get(kind) or []):
                            who[kind] = [x for x in who[kind] if x is not old]
                who["prints" if total >= MIN_SECONDS else "samples"] = [*(who.get("prints" if total >= MIN_SECONDS else "samples") or []), made]
                if not who.get("samples"):
                    who.pop("samples", None)
                who["updatedAt"] = now
                self._save()
            except BaseException:
                if sound is not None:
                    self._unlink_clips({sound["file"]})
                self._people = None  # (read again: nothing of what was half done stays)
                raise
            # The speech of what it replaced goes with it, but for the parts it keeps.
            self._unlink_clips(_clip_files(old) - _clip_files(made))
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
        """Forgets a person, with every print and sample of theirs, their speech and their picture."""
        with self._lock:
            who = self.get(person)
            self._load().remove(who)
            self._save()
            self._unlink(who.get("picture"))
            self._unlink_clips({name for kind in ("prints", "samples") for x in who.get(kind) or [] for name in _clip_files(x)})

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

    # -- the speech of the prints and samples (their clips) ---------------------------------

    @property
    def clips(self) -> Path:
        return self.path.parent / CLIPS

    def _write_clip(self, data: bytes, seconds: float, made: str, transcript_changed: bool = False) -> dict:
        """Writes a clip's file, readable by its owner only, and returns the record that is to
        name it (``clip``)."""
        name = f"c{secrets.token_hex(6)}-{secrets.token_hex(4)}.m4a"
        self.clips.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = self.clips / f".{name}.part"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as out:
                out.write(data)
            os.replace(tmp, self.clips / name)
        finally:
            tmp.unlink(missing_ok=True)
        record = {"file": name, "seconds": round(float(seconds), 1), "at": now_ms(), "made": made}
        if transcript_changed:
            record["transcriptChanged"] = True
        return record

    def _unlink_clips(self, names: set[str]) -> None:
        for name in names:
            if CLIP_NAME.fullmatch(name):
                (self.clips / name).unlink(missing_ok=True)

    def _clear_unnamed_clips(self) -> None:
        """Deletes the clips in ``people-clips/`` that no print, sample or part of one names: a
        version from before clips replaced or merged its print (it keeps none), or a write was
        cut short. What a clip of a meeting still in the library held is cut from it again
        (App.queue_clips). Not while a ``people.json`` that couldn't be read is set aside beside
        it (nor as one is): put back by hand, it names its clips still, and the speech of a
        meeting deleted since can't be cut again, as a picture can be made again."""
        if any(self.path.parent.glob(f"{self.path.name}.bad-*")):
            return
        named = {name for p in self._people for kind in ("prints", "samples") for x in p.get(kind) or [] for name in _clip_files(x)}
        try:
            found = list(self.clips.iterdir())
        except OSError:
            return
        for path in found:
            if (CLIP_NAME.fullmatch(path.name) and path.name not in named) or path.name.endswith(".m4a.part"):
                log.info("Removing %s: no print or sample of the voice library has it", path.name)
                path.unlink(missing_ok=True)

    def _shown_clips(self, entry: dict) -> list[dict]:
        """What there is to play of a print or sample, for showing: for each of its parts (or for
        itself, of one voice) whose clip is there, ``{"part", "file", "seconds", "made", "at"}``
        and ``"transcriptChanged"`` where it says so."""
        out = []
        for i, holder in enumerate(_clip_holders(entry)):
            found = _clip(holder.get("clip"))
            if found is not None and (self.clips / found["file"]).is_file():
                out.append({"part": i, "file": found["file"], "seconds": _number(found.get("seconds")) or 0.0,
                            **{k: found[k] for k in ("made", "at") if k in found}, **({"transcriptChanged": True} if found.get("transcriptChanged") is True else {})})
        return out

    def clip_file(self, person: str, entry: str, part: int = 0) -> Path | None:
        """The file of the speech a print or sample of a person's is made of (``part``: of the
        part of one that several voices gave, in the order of its ``parts``), if it has one and it
        is there. NotKnown if there is no such person, or print or sample of theirs."""
        with self._lock:
            found = next((x for kind in ("prints", "samples") for x in self.get(person).get(kind) or [] if x.get("id") == entry), None)
            if found is None:
                raise NotKnown("no such print")
            holders = _clip_holders(found)
            kept = _clip(holders[part].get("clip")) if 0 <= part < len(holders) else None
            path = self.clips / kept["file"] if kept is not None else None
            return path if path is not None and path.is_file() else None

    def uncut(self) -> list[dict]:
        """The prints and samples, and parts of them, whose speech has no clip there, everybody's:
        ``{"person", "entry", "voices", "seconds", "session", "recording"}`` (the voices are those
        whose speech it is made of, the seconds what it says that came to), for cutting it from
        their meeting (App.queue_clips)."""
        with self._lock:
            out = []
            for p in self._load():
                for x in (x for kind in ("prints", "samples") for x in p.get(kind) or []):
                    for holder in _clip_holders(x) if isinstance(x.get("id"), str) else []:
                        kept = _clip(holder.get("clip"))
                        if kept is not None and (self.clips / kept["file"]).is_file():
                            continue
                        out.append({"person": p["id"], "entry": x["id"], "voices": [v for v in holder.get("voices") or [] if isinstance(v, int)],
                                    "seconds": _number(holder.get("seconds")) or 0.0, "session": x.get("session"), "recording": x.get("recording")})
            return out

    def keep_clip(self, person: str, entry: str, voices: list[int], data: bytes, seconds: float, transcript_changed: bool = False) -> bool:
        """Keeps the speech of ``voices`` cut later from the meeting of a print or sample of a
        person's (``entry``, by id) as its clip, or its part's of those voices ("later"; with
        ``transcript_changed``, the voices' own seconds there now are not what it says it was
        made of). Not where there is no such person, print, sample or part any more, nor where it
        has a clip there now (made meanwhile): returns whether it was kept."""
        with self._lock:
            who = next((p for p in self._load() if p["id"] == person), None)
            found = next((x for kind in ("prints", "samples") for x in (who or {}).get(kind) or [] if x.get("id") == entry), None)
            holder = next((h for h in _clip_holders(found) if sorted(v for v in h.get("voices") or [] if isinstance(v, int)) == sorted(voices)), None) \
                if found is not None else None
            if holder is None:
                return False
            kept = _clip(holder.get("clip"))
            if kept is not None and (self.clips / kept["file"]).is_file():
                return False
            before = holder.get("clip", None)
            holder["clip"] = self._write_clip(data, seconds, LATER, transcript_changed)
            try:
                self._save()
            except BaseException:
                self._unlink_clips({holder["clip"]["file"]})
                if before is None:
                    holder.pop("clip")
                else:
                    holder["clip"] = before
                raise
            return True

    def way_of(self, person: str, entry: str | None = None, profile: str | None = None) -> tuple[str, str] | None:
        """The profile a print or sample of a person's is of (``entry``, by id), or the profile of
        that id: ``(its id, its band)``, as what matching finds names it (``match``'s
        ``profile``). None if there is none. NotKnown if there is no such person."""
        with self._lock:
            for pid, band, xs in _membership(self.get(person)):
                if pid == profile or (entry is not None and any(x.get("id") == entry for x in xs)):
                    return pid, band
            return None

    def delete_print(self, person: str, print_id: str) -> None:
        """Deletes one print or sample of a person's, and its speech (the person stays, with or
        without any)."""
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
                    self._unlink_clips(_clip_files(found))
                    return
            raise NotKnown("no such print")

    def forget_profile(self, person: str, profile: str) -> int:
        """Deletes one of a person's profiles: every print and sample of it, of any model, and
        their speech (the person stays, with or without any). Returns how many there were."""
        with self._lock:
            who = self.get(person)
            found = next((xs for pid, _, xs in _membership(who) if pid == profile), None)
            if not found:
                raise NotKnown("no such profile")
            for kind in ("prints", "samples"):
                if kind in who:
                    who[kind] = [x for x in who[kind] if not any(x is y for y in found)]
            if not who.get("samples"):
                who.pop("samples", None)
            who["updatedAt"] = now_ms()
            self._save()
            self._unlink_clips({name for x in found for name in _clip_files(x)})
            return len(found)


def matches(samples: np.ndarray, turns: list[tuple[int, int, int]], people: People, embedder: Embedder,
            progress=lambda fraction, phase=None: None, cancelled=lambda: False, tracks: np.ndarray | None = None) -> dict:
    """Matches every voice of a recording against the voice library. ``tracks`` are the
    recording's channels apart, where ``samples`` mixes them: each voice's band is measured on the
    channel that carries it (``voice_stretches``), its print made of ``samples``. Returns what
    ``names.evidence[<recording>].voiceprint`` keeps::

        {"at": ..., "model": "3dspeaker-eres2net-en-voxceleb-16k", "minSeconds": 30,
         "voices": {"1000": {"seconds": 212.5, "band": "wide",
                             "matches": [{"person": "p4f2...", "name": "Ada Lovelace", "score": 0.83, "against": "wide",
                                          "pieces": [0.81, 0.79, ...], ...}, ...]},
                    "1003": {"seconds": 12.0, "band": "narrow"}}}

    ``band`` is the band the voice's speech was heard in (``heard_in``), also for a voice too short
    to be matched that could be kept as a sample (``SAMPLE_MIN_SECONDS``), with ``"near": true``
    where it was measured near the line between the bands, if that window is set (``near_line``:
    naming.PRINT_NEAR_DB, off as the desktop ships); ``score`` how like the person's profile it is
    most like (``People.match``) the voice's speech is taken together, ``against`` the band of
    that profile, and ``pieces`` how like it each ten-second piece of that speech is. A voice with
    too little speech of its own has its seconds and no matches, and so has every voice while
    nobody in the library is recognized. The prints themselves are not kept, nor anything else of
    a person's voice. At most the three people a voice is most like are listed.
    """
    voices = sorted({voice for _, _, voice in turns})
    out: dict[str, Any] = {"at": now_ms(), "model": embedder.model, "modelSha256": embedder.sha256, "minSeconds": MIN_SECONDS, "voices": {}}
    # With nobody recognized there is nothing to match a voice against: no print is made, and
    # what is kept is each voice's seconds and band.
    anybody = people.has_prints(embedder)
    for i, voice in enumerate(voices):
        if cancelled():
            raise Cancelled()
        progress(i / max(len(voices), 1), "Matching voices")
        sound = voice_sound(samples, turns, voice, embedder, tracks=tracks) if anybody else VoiceSound([], _stretches(turns, voice)[1])
        entry: dict[str, Any] = {"seconds": round(sound.seconds, 1)}
        heard = sound.heard
        if not sound.pieces and sound.seconds >= SAMPLE_MIN_SECONDS:
            # Not matched (too little to, or nobody to match it against), enough to keep: the band
            # it would be kept in, for what remembering it would do (People.after).
            heard = heard_in(voice_stretches(samples, turns, voice, tracks))
        if heard:
            entry["band"] = heard["band"]
            if near_line(heard.get("hfDb")):
                entry["near"] = True
        if sound.pieces:
            entry["matches"] = people.match(sound.vector, embedder, sound.pieces, band=sound.band)[:3]
        out["voices"][str(voice)] = entry
    progress(1.0)
    return out
