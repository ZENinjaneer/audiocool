"""A meeting transcribed by three models together: Cohere Transcribe 2.0 writes the words, SE-DiCoW
writes them where people talk at once, and Nemotron 3 Diarization says who spoke each one.

Cohere Transcribe 2.0 is the most accurate recognizer measured on AMI's meetings, but it writes one
stream of words: where two people talk at once it loses most of what one of them says, and it
doesn't say who is speaking. BUT's SE-DiCoW is told who speaks when (by the diarizer) and writes
every speaker separately, which keeps those words, but writes the rest less well. The hybrid takes
SE-DiCoW's words where two or more people are speaking and Cohere's everywhere else, and gives
every word to a speaker (hybrid_join.py has the rules). Measured on AMI's held-out meetings it made
fewer errors than either model alone (docs/evaluation/speech-recognition.md, "Meetings, on the
desktop").

Where Pandemonium is set up too (``pandemoniumPython``), the engine runs it as well, last, and each
of Cohere's words is given the speaker Pandemonium hears saying it (hybrid_join.py's rule 5): on the
same meetings, fewer words given to the wrong speaker, with the same words. Pandemonium only says
who spoke them; if it fails, the transcript is made as without it, and its engineInfo says why.

None of the three runs in the desktop's environment: each needs other versions of PyTorch and
Transformers. So each lives in an environment of its own (tools/setup_hybrid.sh builds them) and
this engine runs ``hybrid_worker.py`` there as a child process, one model after another, for each
recording: the diarizer, then SE-DiCoW, then Cohere (and then ``pandemonium_worker.py``, in
Pandemonium's environment, where it is set up). Cohere's pass is otherwise the desktop's own
pipeline, as every engine's is: the same speech detection and chunks (of at most 30 s), and the
word times from the desktop's forced aligner (Qwen3-ForcedAligner, in this process). The engine is
on offer only when ``nemotronPython``, ``seDicowPython`` and ``coherePython`` in config.json name
those environments' Pythons (see ``default_specs``).

Each part lets go of the GPU as it ends, so between two of them the GPU looks free when it isn't.
Where the server waits for room on its GPUs (gpus.WAIT_FOR_ROOM), each part waits before it is
loaded until the GPU has room for it (``room``); and while a recording is transcribed, its GPU
is marked as held (gpus.holding), which the summary model keeps off. Where the server keeps a GPU's
memory for itself (gpuhold.py), each part is given its room from what the server holds there as it
starts, and the hold takes it back as it ends (``_run``); so is the aligner, in this process.
"""

from __future__ import annotations

import contextlib
import json
import logging
import math
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

from .. import audio as audio_io
from .. import gpuhold, gpus
from . import hybrid_join, hybrid_worker, pandemonium
from .base import SR, Cancelled, Engine, IsCancelled, Progress, Result, _never, _noop, _scaled, batches_by_length, coverage_quality
from .pandemonium import speaker_lines, write_wav
from .qwen3 import Qwen3Engine

log = logging.getLogger(__name__)

MODEL_ID = "hybrid"
MODEL_NAME = "Cohere Transcribe 2.0 + SE-DiCoW + Nemotron 3 Diarization"
DESCRIPTION = ("Optional. Transcribes a meeting with Cohere Transcribe 2.0, with SE-DiCoW writing where people talk at "
               "once, and says who spoke each line. Read its limitations.")
WORKER = Path(__file__).with_name("hybrid_worker.py")
#: The result format this engine reads (the worker's VERSION).
RESULT_VERSION = 1
#: Shorter than this isn't sent to the models (the worker's MIN_SECONDS).
MIN_SECONDS = 0.5
#: Chunks Cohere is given at once, at most, as many as the desktop's Qwen3-ASR on a GPU (and the
#: aligner after it): 24, and no more than 24 x 30 s of audio.
BATCH = 24

#: What to know before relying on a transcript made by this engine. Shown where the model is
#: chosen, above every transcript it made and at the top of that transcript's exports, and kept
#: with the transcript. Each was checked against the three model cards or measured
#: (docs/desktop/engines.md, "The hybrid's limitations"); that page repeats them, word for word,
#: and a test keeps the two the same.
LIMITATIONS = (
    "Where two or more people talk at once the words are SE-DiCoW's, and so are those of each stretch of one person's "
    "speech around such a moment (in AMI's meetings, nearly half of all the words): lowercase, with no punctuation. "
    "Everywhere else they are Cohere Transcribe 2.0's, with capitals and punctuation.",
    "It takes no glossary: names and uncommon terms can't be spelled out for it, as they can for Qwen3-ASR.",
    "At most eight speakers. One person can be split into two or two merged into one, and the words of anyone it "
    "misses are given to someone else.",
    "Speaker labels are machine guesses, least reliable where people talk at once. Words spoken over someone else, and "
    'short interjections such as "yeah", are also the words it gets wrong most.',
    "English only.",
    "Its measured accuracy (14.18% word error on AMI's held-out meetings, against Qwen3-ASR's 19.35%) may flatter it: "
    "SE-DiCoW and the diarizer were trained on other AMI meetings, so recordings from elsewhere may score worse.",
    "It needs an NVIDIA GPU with about 12 GB free, and three Python environments of its own (and Pandemonium's, where "
    "that is set up too, which it then runs as well). Each of its models has as long as the recording lasts, and ten "
    "minutes more, to do its part; one that takes longer is stopped, and the job fails, unless it is Pandemonium, "
    "without which the transcript is made.",
)
#: What it takes of a GPU's memory, in MiB, with a little to spare: at most 11.3 GB on AMI's
#: meetings, CUDA's own included (11,526 MiB by nvidia-smi, in the aligner, in this process, in
#: batches of 24 x 30 s as Qwen3-ASR's; each worker took at most 6.8 GB, the diarizer about 4 GB
#: for an hour). The parts take turns, so this is the most any one of them needs.
GPU_MIB = 12 * 1024
#: What SE-DiCoW, Cohere and the aligner each take of a GPU's memory, in MiB, CUDA's own included,
#: with half a GB or more to spare: on AMI's meetings at most 6.6 GB (five speakers; more take
#: more), 6.8 GB and 11.3 GB, by nvidia-smi. Where the server waits for room, each is loaded only
#: once the engine's GPU has that much free (``room``), as is the diarizer (``diarizer_mib``).
SE_DICOW_MIB = 7680
COHERE_MIB = 7680
ALIGNER_MIB = GPU_MIB
#: What Pandemonium takes (its engine's figure: about 12 GB for an hour-long recording).
PANDEMONIUM_MIB = pandemonium.GPU_MIB
#: The parts' names, as messages give them.
NAMES = {**hybrid_worker.NAMES, "pandemonium": "Pandemonium"}
#: How long each part may run, in seconds, besides as long as the recording lasts: one that runs
#: longer is taken to have hung (in a GPU driver that no longer answers, say) and is stopped, and
#: the job fails, rather than hold the queue until somebody cancels it. On AMI's meetings the
#: slowest, SE-DiCoW, took at most 6.3 minutes for each hour of meeting (4.6 minutes for TS3003d's
#: 44), starting and loading included.
PART_LIMIT_S = 600.0
#: How long a part that is stopped has to end by itself, removing what it made, before it is killed.
STOP_S = 10.0


def diarizer_mib(seconds: float) -> int:
    """What the diarizer takes of a GPU's memory, in MiB, for a recording of ``seconds``: 1.5 GB
    and 1 MiB for each second (5 GB for an hour). On AMI's meetings it took from 1.6 GB (14
    minutes) to 3.4 GB (49.5 minutes, the longest), CUDA's own included, by nvidia-smi: this
    leaves at least 0.75 GB to spare on each of them."""
    return 1536 + math.ceil(max(seconds, 0.0))


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _whole(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _read(path: Path) -> dict:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("version") != RESULT_VERSION:
        raise ValueError(f"not a version {RESULT_VERSION} result")
    if not isinstance(raw.get("meta", {}), dict):
        raise ValueError("its meta isn't an object")
    return raw


def read_diarization(path: Path, probs_path: Path) -> dict:
    """The diarizer's result, checked: ``{"speakers": n, "frame": frame length s, "turns": [(start
    s, end s, speaker), ...], "probs": speakers x frames, "meta": {...}}``. Raises ValueError if
    it isn't that."""
    raw = _read(path)
    n = raw.get("speakers")
    if not _whole(n) or n < 0:
        raise ValueError("the number of speakers isn't a number")
    turns = []
    for t in raw.get("turns") or []:
        if not (isinstance(t, list) and len(t) == 3 and _number(t[0]) and _number(t[1]) and _whole(t[2])
                and 0 <= t[0] <= t[1] and 0 <= t[2] < n):
            raise ValueError("a turn isn't [start, end, speaker]")
        turns.append((float(t[0]), float(t[1]), t[2]))
    probs = np.load(probs_path, allow_pickle=False)
    frame = raw.get("frameSeconds")
    if probs.ndim != 2 or probs.shape[0] != n or (n and not (_number(frame) and frame > 0)) or not np.isfinite(probs).all():
        raise ValueError("the speakers' probabilities don't fit the speakers found")
    return {"speakers": n, "frame": float(frame or 0.0), "turns": turns, "probs": probs.astype(np.float32, copy=False),
            "meta": raw.get("meta", {})}


def read_segments(path: Path, speakers: int) -> dict:
    """SE-DiCoW's result, checked: ``{"segments": [(speaker, start s, end s, text), ...], "meta": {...}}``."""
    raw = _read(path)
    segments = []
    for s in raw.get("segments") or []:
        if not (isinstance(s, list) and len(s) == 4 and _whole(s[0]) and 0 <= s[0] < speakers and _number(s[1])
                and _number(s[2]) and isinstance(s[3], str)):
            raise ValueError("a segment isn't [speaker, start, end, text]")
        segments.append((s[0], float(s[1]), float(s[2]), s[3]))
    return {"segments": segments, "meta": raw.get("meta", {})}


def read_texts(path: Path, chunks: int) -> dict:
    """Cohere's result, checked: ``{"texts": [one for each chunk], "meta": {...}}``."""
    raw = _read(path)
    texts = raw.get("texts")
    if not (isinstance(texts, list) and len(texts) == chunks and all(isinstance(t, str) for t in texts)):
        raise ValueError("there isn't a text for each chunk")
    return {"texts": texts, "meta": raw.get("meta", {})}


def voice_numbers(line_speakers: list[int], turns: list[tuple[float, float, int]], speakers: int) -> dict[int, int]:
    """Each diarizer speaker's voice: numbered 0, 1, 2... in the order of their first line (as
    ``build_lines`` numbers them), then those with turns but no lines in the order of their first
    turn, then any others the diarizer kept."""
    number: dict[int, int] = {}
    for speaker in line_speakers:
        number.setdefault(speaker, len(number))
    for _, _, speaker in sorted(turns):
        number.setdefault(speaker, len(number))
    for speaker in range(speakers):
        number.setdefault(speaker, len(number))
    return number


class _CohereLines(Qwen3Engine):
    """Cohere Transcribe 2.0's pass, through the desktop's own pipeline: its speech detection,
    chunks of at most 30 s, the forced aligner's word times (Qwen3Engine.recognize's), filler
    removal and lines. The text of each chunk comes from the worker, run on all of them at once;
    the aligner is loaded from its checked files at a fixed revision, once the worker has ended, so
    that the two are never on the GPU together."""

    max_chunk_s = 30.0

    def __init__(self, texts_for, device: str, make_room=None):
        """``make_room(progress, cancelled)`` returns once there is room for the aligner on the GPU
        (HybridEngine._room), before it is loaded."""
        super().__init__("hybrid-cohere", "Cohere Transcribe 2.0", device)
        self.texts_for = texts_for
        self.make_room = make_room
        self.stored: dict[int, str] = {}
        self.aligner = None
        self._folder: tempfile.TemporaryDirectory | None = None

    def load(self) -> None:
        # Nothing is loaded before the texts are written (recognize loads the aligner).
        self.model = True

    def load_aligner(self) -> None:
        if self.aligner is not None:
            return
        import torch
        from transformers import AutoModelForTokenClassification, AutoProcessor

        from .base import quiet_transformers

        try:
            files = hybrid_worker.model_files("aligner")
        except hybrid_worker.Problem as e:
            raise RuntimeError(str(e)) from e
        quiet_transformers()
        self.dtype = torch.bfloat16 if self.device == "cuda" else torch.float32
        self._folder = tempfile.TemporaryDirectory(prefix="audiocool-aligner-")
        folder = str(hybrid_worker.linked(files, Path(self._folder.name) / "model"))
        self.aligner_processor = AutoProcessor.from_pretrained(folder)
        # On a GPU the server holds, the hold gives the aligner its room, until it is let go of.
        with gpuhold.room_here(self, ALIGNER_MIB, loaded=lambda engine: engine.aligner is not None, what="the aligner"):
            self.aligner = AutoModelForTokenClassification.from_pretrained(folder, dtype=self.dtype).to(self.torch_device).eval()

    def unload(self) -> None:
        super().unload()
        if self._folder is not None:
            self._folder.cleanup()
            self._folder = None

    def recognize(self, chunks, offsets_s, progress, cancelled):
        # Qwen3Engine.recognize counts recognition as the first 85% and the aligner as the rest.
        texts = self.texts_for(chunks, offsets_s, _scaled(progress, 0.0, 0.85), cancelled)
        self.stored = {id(c): t for c, t in zip(chunks, texts)}
        if cancelled():
            raise Cancelled()
        if self.aligner is None and self.make_room is not None:
            self.make_room(lambda f, phase=None: progress(0.85, phase), cancelled)
        self.load_aligner()
        return super().recognize(chunks, offsets_s, lambda f, phase=None: progress(max(f, 0.85), phase), cancelled)

    def _transcribe_batch(self, audios: list[np.ndarray]) -> list[str]:
        return [self.stored[id(a)] for a in audios]


class HybridEngine(Engine):
    #: Cohere's chunks: the desktop's speech detection, at most 30 s each.
    max_chunk_s = 30.0
    #: Its models run as programs of their own (``_run``), and the aligner is given its room as it
    #: loads (_CohereLines.load_aligner).
    loads_here = False

    def __init__(self, nemotron_python: str | Path, se_dicow_python: str | Path, cohere_python: str | Path,
                 worker: str | Path = WORKER, model_id: str = MODEL_ID, name: str = MODEL_NAME, device: str = "cuda",
                 pandemonium_python: str | Path | None = None, pandemonium_worker: str | Path = pandemonium.WORKER):
        """``device`` "cuda:N" has the workers and the aligner run on this process's GPU numbered N.
        ``pandemonium_python``, Pandemonium's environment's, has it say who spoke Cohere's words."""
        super().__init__(model_id, name, device)
        self.pythons = {"diarize": str(nemotron_python), "se-dicow": str(se_dicow_python), "cohere": str(cohere_python)}
        if pandemonium_python:
            self.pythons["pandemonium"] = str(pandemonium_python)
        self.worker = Path(worker)
        self.pandemonium_worker = Path(pandemonium_worker)
        #: Where the server waits for room (gpus.WAIT_FOR_ROOM), what a part waits with, before it is
        #: loaded, until the engine's GPU has room for it: ``room(gpu, what, need_mib, tell,
        #: cancelled)``, Registry.wait_on, which the app gives the engine a job runs with
        #: (App._parts_wait_for_room). None: each part goes as the one before it ends.
        self.room = None

    @property
    def loaded(self) -> bool:
        # Nothing stays in this process: the workers load the models for each recording, and the
        # aligner is let go at its end, so the GPU is given back.
        return False

    def transcribe_array(self, samples: np.ndarray, progress: Progress = _noop, cancelled: IsCancelled = _never) -> Result:
        if cancelled():
            raise Cancelled()
        duration_ms = int(len(samples) * 1000 // SR)
        if len(samples) < MIN_SECONDS * SR:
            return Result(segments=[], duration_ms=duration_ms, device=self.device, quality=coverage_quality(samples, [], [], []))
        progress(0.0, f"Starting {self.name}")
        t0 = time.monotonic()
        timings: dict = {}
        info: dict = {}
        limit = self._limit(samples)
        with self._holding(), tempfile.TemporaryDirectory(prefix="audiocool-hybrid-") as tmp:
            work = Path(tmp)
            wav = work / "audio.wav"
            write_wav(wav, samples, self.name)
            timings["wav"] = round(time.monotonic() - t0, 3)

            heard = self._diarize(work, wav, samples, _scaled(progress, 0.02, 0.08), cancelled, timings)
            regions = hybrid_join.overlap_regions(heard["probs"], heard["frame"])

            segments: list[tuple[int, float, float, str]] = []
            said: dict = {"meta": {}}
            if regions and heard["turns"]:
                # Only where two people talk at once are SE-DiCoW's words kept: with no such stretch
                # it has nothing to write that would be kept, and isn't run.
                step = _scaled(progress, 0.10, 0.40)
                self._room("se-dicow", SE_DICOW_MIB, step, cancelled)
                t = time.monotonic()
                self._run("se-dicow", ["--audio", wav, "--turns", work / "diarizer.json", "--out", work / "se-dicow.json"],
                          work / "se-dicow.log", step, cancelled, limit, SE_DICOW_MIB)
                said = self._result(read_segments, work / "se-dicow.json", heard["speakers"])
                segments = said["segments"]
                timings["seDicow"] = round(time.monotonic() - t, 3)

            def texts_for(chunks: list[np.ndarray], offsets_s: list[float], progress: Progress, cancelled: IsCancelled) -> list[str]:
                starts = [int(round(o * SR)) for o in offsets_s]
                lengths = [len(c) for c in chunks]
                order = batches_by_length(lengths, max_items=BATCH, max_total=BATCH * 30 * SR)
                (work / "chunks.json").write_text(json.dumps(
                    {"chunks": [[a, a + n] for a, n in zip(starts, lengths)], "batches": order}), encoding="utf-8")
                self._room("cohere", COHERE_MIB, progress, cancelled)
                t = time.monotonic()
                self._run("cohere", ["--audio", wav, "--chunks", work / "chunks.json", "--out", work / "cohere.json"],
                          work / "cohere.log", progress, cancelled, limit, COHERE_MIB)
                wrote = self._result(read_texts, work / "cohere.json", len(chunks))
                timings["cohere"] = round(time.monotonic() - t, 3)
                info["cohere"] = wrote["meta"]
                return wrote["texts"]

            t = time.monotonic()
            asks = "pandemonium" in self.pythons
            cohere = _CohereLines(texts_for, self.torch_device,
                                  make_room=lambda progress, cancelled: self._room("aligner", ALIGNER_MIB, progress, cancelled))
            try:
                written = cohere.transcribe_array(samples, _scaled(progress, 0.50, 0.30 if asks else 0.47), cancelled)
            finally:
                cohere.unload()
                if self.device == "cuda":
                    gpuhold.empty_cache()
            timings["cohereAndAlignment"] = round(time.monotonic() - t, 3)
            heard_by_pandemonium = None
            if asks:
                heard_by_pandemonium = self._pandemonium(work, wav, _scaled(progress, 0.80, 0.17), cancelled, limit, timings, info)

        t = time.monotonic()
        joined = hybrid_join.join(heard["probs"], heard["frame"], segments, hybrid_join.line_words(written.segments))
        if heard_by_pandemonium is not None:
            joined = hybrid_join.pandemonium_speakers(joined, heard["probs"], heard["frame"], heard_by_pandemonium)
        # Lines of one speaker each, as Pandemonium's are; the words' times are left as they are.
        lines, line_speakers = speaker_lines(joined.words, max_word_s=None)
        number = voice_numbers(line_speakers, heard["turns"], heard["speakers"])
        voices = [number[speaker] for speaker in line_speakers]
        # Where the aligner couldn't time a chunk's words, the lines there are marked, as every engine's are.
        estimated = written.quality.get("alignment", {}).get("estimatedTiming", [])
        for line in lines:
            if any(line["s"] < a["e"] and line["e"] > a["s"] for a in estimated):
                line["timingEstimated"] = True
        turns, overlaps = self._turns(heard, joined.regions, number)
        timings["join"] = round(time.monotonic() - t, 3)
        timings["total"] = round(time.monotonic() - t0, 3)
        quality = dict(written.quality)
        quality["hybrid"] = joined.counts
        progress(1.0)
        parts = {"diarizer": heard["meta"], "seDicow": said["meta"], "cohere": info.get("cohere", {}),
                 "pandemonium": info.get("pandemonium", {})}
        asked = {}
        if "pandemonium" in self.pythons:
            # Whether Pandemonium said who spoke Cohere's words, and of how many it changed the speaker.
            asked = ({"pandemoniumError": info["pandemoniumError"]} if "pandemoniumError" in info
                     else {"wordsGivenPandemoniumSpeaker": joined.counts.get("cohereWordsGivenPandemoniumSpeaker", 0)})
        return Result(
            segments=lines,
            duration_ms=duration_ms,
            device=self.device,
            timings=timings,
            speech_s=written.speech_s,
            chunks=written.chunks,
            quality=quality,
            line_voices=voices if lines else None,
            # How many speakers the diarizer found and how many words came back, from which model,
            # before hesitations are dropped; then what each part ran on and took of the GPU.
            engine_info={"speakersFound": heard["speakers"], "wordsRecognized": len(joined.words),
                         "wordsFromSeDicow": joined.counts["seDicowWordsKept"], "wordsFromCohere": joined.counts["cohereWordsKept"],
                         **asked,
                         **{name: {k: m[k] for k in ("gpu", "torch", "peakGpuGb", "peakGpuReservedGb", "seconds")
                                   if isinstance(m.get(k), (str, int, float))} for name, m in parts.items() if m}},
            turns=turns,
            overlaps=overlaps,
        )

    def turns_file(self, path: str | Path, progress: Progress = _noop, cancelled: IsCancelled = _never) -> Result:
        """Who speaks when in a recording, and no words: the diarizer alone, for a transcript that
        another model wrote (App.find_speakers asks an engine that has this for it). The result has
        no lines; its turns and overlaps are those transcribe_array gives, the voices numbered in
        the order they are first heard."""
        t0 = time.monotonic()
        progress(0.0, "Reading the audio")
        samples = audio_io.decode(path)
        decode_s = time.monotonic() - t0
        progress(0.03)
        result = self.turns_array(samples, _scaled(progress, 0.03, 0.97), cancelled)
        result.timings = {"decode": round(decode_s, 3), **result.timings}
        return result

    def turns_array(self, samples: np.ndarray, progress: Progress = _noop, cancelled: IsCancelled = _never) -> Result:
        if cancelled():
            raise Cancelled()
        duration_ms = int(len(samples) * 1000 // SR)
        if len(samples) < MIN_SECONDS * SR:
            return Result(segments=[], duration_ms=duration_ms, device=self.device, turns=[], overlaps=[])
        t0 = time.monotonic()
        with self._holding(), tempfile.TemporaryDirectory(prefix="audiocool-hybrid-") as tmp:
            work = Path(tmp)
            write_wav(work / "audio.wav", samples, self.name)
            heard = self._diarize(work, work / "audio.wav", samples, _scaled(progress, 0.0, 0.98), cancelled)
        regions = hybrid_join.overlap_regions(heard["probs"], heard["frame"])
        turns, overlaps = self._turns(heard, regions, voice_numbers([], heard["turns"], heard["speakers"]))
        progress(1.0)
        meta = heard["meta"]
        return Result(segments=[], duration_ms=duration_ms, device=self.device, timings={"total": round(time.monotonic() - t0, 3)},
                      engine_info={"speakersFound": heard["speakers"],
                                   "diarizer": {k: meta[k] for k in ("gpu", "torch", "peakGpuGb", "peakGpuReservedGb", "seconds")
                                                if isinstance(meta.get(k), (str, int, float))}},
                      turns=turns, overlaps=overlaps)

    def _diarize(self, work: Path, wav: Path, samples: np.ndarray, progress: Progress, cancelled: IsCancelled,
                 timings: dict | None = None) -> dict:
        need = diarizer_mib(len(samples) / SR)
        self._room("diarizer", need, progress, cancelled)
        t = time.monotonic()
        self._run("diarize", ["--audio", wav, "--out", work / "diarizer.json", "--probs", work / "diarizer.npy"],
                  work / "diarizer.log", progress, cancelled, self._limit(samples), need)
        if timings is not None:
            timings["diarization"] = round(time.monotonic() - t, 3)
        return self._result(read_diarization, work / "diarizer.json", work / "diarizer.npy")

    def _pandemonium(self, work: Path, wav: Path, progress: Progress, cancelled: IsCancelled, limit: float,
                     timings: dict, info: dict) -> list[tuple[str, float, float, int]] | None:
        """Pandemonium's words, for who said each of Cohere's (hybrid_join.pandemonium_speakers); None
        where it failed, which ``info`` keeps ("pandemoniumError"), and the words are given their
        speakers as without it: Pandemonium only says who spoke them, so a transcript isn't lost
        with it. A job cancelled meanwhile is cancelled."""
        t = time.monotonic()
        try:
            self._room("pandemonium", PANDEMONIUM_MIB, progress, cancelled)
            self._run("pandemonium", ["--audio", wav, "--out", work / "pandemonium.json"], work / "pandemonium.log",
                      progress, cancelled, limit, PANDEMONIUM_MIB)
            found = self._result(pandemonium.read_result, work / "pandemonium.json")
        except RuntimeError as e:
            log.warning("%s: Pandemonium didn't say who spoke Cohere's words, so they keep the diarizer's speakers: %s",
                        self.name, e)
            info["pandemoniumError"] = str(e)[:400]
            return None
        finally:
            timings["pandemonium"] = round(time.monotonic() - t, 3)
        info["pandemonium"] = found["meta"]
        return found["words"]

    def _holding(self):
        """While a recording is transcribed on the GPU: its parts let go of the GPU one after
        another, so it is marked as held (gpus.holding), and the summary model keeps off it."""
        return gpus.holding(self.gpu) if self.device == "cuda" else contextlib.nullcontext()

    def _room(self, part: str, need_mib: int, progress: Progress, cancelled: IsCancelled) -> None:
        """Where the server waits for room (``room``): returns once this engine's GPU has
        ``need_mib`` free for ``part`` (of hybrid_worker.NAMES), which is about to be loaded there,
        the job's phase saying meanwhile what it waits for. Each part lets go of the GPU as it
        ends, and another program may have taken it before the next is loaded."""
        if self.room is None:
            return
        waited: list[str] = []

        def tell(line: str) -> None:
            waited.append(line)
            progress(0.0, line)

        self.room(self.gpu, NAMES[part], need_mib, tell, cancelled)
        if waited:
            progress(0.0, f"Loading {NAMES[part]}")

    @staticmethod
    def _limit(samples: np.ndarray) -> float:
        """How long a part may run on a recording, in seconds (PART_LIMIT_S)."""
        return PART_LIMIT_S + len(samples) / SR

    @staticmethod
    def _turns(heard: dict, regions: list[tuple[float, float]], number: dict[int, int]) -> tuple[list, list]:
        """The diarizer's turns, [start ms, end ms, voice] in the order they start, and the
        stretches where two or more people talk at once, [start ms, end ms, [voices]]."""
        turns = sorted([round(a * 1000), max(round(b * 1000), round(a * 1000) + 1), number[k]] for a, b, k in heard["turns"])
        overlaps = [[round(a * 1000), round(b * 1000), sorted(number[k] for k in speakers if k in number)]
                    for (a, b), speakers in zip(regions, hybrid_join.region_speakers(heard["probs"], heard["frame"], regions))]
        return turns, overlaps

    def _result(self, read, *args):
        try:
            return read(*args)
        except FileNotFoundError:
            raise RuntimeError(f"{self.name} ended without a result") from None
        except ValueError as e:
            raise RuntimeError(f"{self.name} gave a result that can't be read ({e})") from e

    def _run(self, part: str, args: list, logfile: Path, progress: Progress, cancelled: IsCancelled,
             limit_s: float = math.inf, need_mib: int = 0) -> None:
        """Runs one part's worker to its end, passing on its progress; stops it if the job is
        cancelled, or once it has run for ``limit_s`` seconds (``_limit``). On a GPU the server
        holds, the part is given ``need_mib`` from the hold before it starts, and the hold takes
        it back once the part has ended, however it ended; a part that runs out of memory with
        that is run once more with all the hold has (gpuhold.run_out)."""
        gpuhold.run_out(self.device, self.gpu, NAMES[_PART_FILES[part]], need_mib,
                        lambda: self._run_part(part, args, logfile, progress, cancelled, limit_s))

    def _run_part(self, part: str, args: list, logfile: Path, progress: Progress, cancelled: IsCancelled,
                  limit_s: float) -> None:
        python = self.pythons[part]
        name = NAMES[_PART_FILES[part]]
        # -I: the worker's environment is its own. No PYTHONPATH from this one, no script folder.
        if part == "pandemonium":
            cmd = [python, "-I", str(self.pandemonium_worker), *map(str, args)]
        else:
            cmd = [python, "-I", str(self.worker), "--part", part, *map(str, args)]
        # It runs on the GPU chosen for it (gpus.py), and sees no other. Its temporary files go in
        # the recording's folder (the log's), which goes when the recording is done: so nothing of
        # the meeting is left behind by a part that has to be killed.
        env = {**os.environ, **gpus.environment(self.gpu), "TMPDIR": str(logfile.parent)}
        with open(logfile, "wb") as errors:
            try:
                proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors,
                                        text=True, encoding="utf-8", errors="replace", env=env)
            except OSError as e:
                raise RuntimeError(f"{self.name} couldn't start {name} ({python}: {e.strerror or e})") from e

        def follow() -> None:
            for line in proc.stdout:
                kind, _, rest = line.strip().partition(" ")
                fraction, _, phase = rest.partition(" ")
                try:
                    if kind == "progress":
                        progress(min(max(float(fraction), 0.0), 1.0), phase or None)
                except ValueError:
                    pass

        reader = threading.Thread(target=follow, name=f"hybrid-{part}-progress", daemon=True)
        reader.start()
        give_up = time.monotonic() + limit_s
        hung = False
        try:
            while True:
                try:
                    proc.wait(timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    if cancelled():
                        raise Cancelled() from None
                    if time.monotonic() >= give_up:
                        hung = True
                        break
        finally:
            if proc.poll() is None:
                # Asked to end first, it removes what it made as it goes (hybrid_worker.main).
                proc.terminate()
                try:
                    proc.wait(timeout=STOP_S)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=STOP_S)
                    except subprocess.TimeoutExpired:  # in the GPU driver for good, say: nothing more can be done here
                        log.warning("%s (%s) hasn't ended, though it was killed (process %d)", self.name, part, proc.pid)
            reader.join(timeout=5)
            proc.stdout.close()
        if hung:
            log.warning("%s (%s) was stopped after %.0f s, as long as it may run on this recording", self.name, part, limit_s)
            raise RuntimeError(f"{self.name} failed: {name} was stopped after {limit_s / 60:.0f} minutes, as long as the "
                               f"recording and {PART_LIMIT_S / 60:.0f} minutes more, as it seemed to have hung")
        if proc.returncode != 0:
            said = logfile.read_text(encoding="utf-8", errors="replace")[-20_000:]
            log.warning("%s (%s) ended with status %s. Its last lines:\n%s", self.name, part, proc.returncode, said[-3000:])
            lines = [line.strip() for line in said.splitlines() if line.strip()]
            reason = next((line[7:] for line in reversed(lines) if line.startswith("ERROR: ")), None)
            raise RuntimeError(f"{self.name} failed: {(reason or (lines[-1] if lines else f'exit status {proc.returncode}'))[:400]}")


#: Which of the worker's file sets each part loads (for its name in messages).
_PART_FILES = {"diarize": "diarizer", "se-dicow": "se-dicow", "cohere": "cohere", "pandemonium": "pandemonium"}
