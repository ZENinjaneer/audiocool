"""A meeting transcribed speaker by speaker: BUT's Pandemonium, fed by NVIDIA's Nemotron 3 Diarization.

An ordinary recognizer writes one stream of words, so where two people talk at once it loses most
of what the second one says. Pandemonium is told who speaks when (by the diarizer) and transcribes
every speaker separately, which keeps those words and says who spoke each line.

It can't be imported here: it needs NeMo at a development commit and a newer PyTorch than the
desktop's. So it lives in an environment of its own (tools/setup_pandemonium.sh builds it) and
this engine runs ``pandemonium_worker.py`` there as a child process, once for each recording: the
audio goes to it as a wav file and the words come back as JSON. The engine is on offer only when
``pandemoniumPython`` in config.json names that environment's Python (see ``default_specs``).
"""

from __future__ import annotations

import json
import logging
import math
import os
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

from .. import gpuhold, gpus
from .base import SR, Cancelled, Engine, IsCancelled, Progress, Result, _never, _noop, coverage_quality
from .segmenter import Word, build_segments, drop_fillers

log = logging.getLogger(__name__)

MODEL_ID = "pandemonium"
MODEL_NAME = "Pandemonium + Nemotron 3 Diarization"
DESCRIPTION = ("Optional. Transcribes a meeting speaker by speaker, which keeps words said while someone else is talking, "
               "and says who spoke each line. Read its limitations.")
WORKER = Path(__file__).with_name("pandemonium_worker.py")
#: The result format this engine reads (the worker's VERSION).
RESULT_VERSION = 1
#: Shorter than this isn't sent to the models (the worker's MIN_SECONDS).
MIN_SECONDS = 0.5
#: No word is taken to last longer than this. Pandemonium's decoding now and then joins two
#: fragments said far apart into one "word", which then seems to last a minute, and its line
#: with it; an ordinary word lasts well under a second.
MAX_WORD_S = 2.0

#: What to know before relying on a transcript made by this engine. Shown where the model is
#: chosen, above every transcript it made and at the top of that transcript's exports, and kept
#: with the transcript. Each was checked against the two model cards or measured
#: (docs/desktop/engines.md, "Pandemonium's limitations"); that page repeats them, word for word,
#: and a test keeps the two the same.
LIMITATIONS = (
    "The text is lowercase, with no punctuation.",
    "It takes no glossary: names and uncommon terms can't be spelled out for it, as they can for Qwen3-ASR.",
    "At most eight speakers. One person can be split into two or two merged into one, and anyone it misses is left out "
    "of the transcript.",
    "Speaker labels are machine guesses, least reliable where people talk at once. Words spoken over someone else, and "
    'short interjections such as "yeah", are also the words it gets wrong most.',
    "English only.",
    "Its measured accuracy (14.8% word error on AMI test meetings, against Qwen3-ASR's 19.35%) may flatter it: it was "
    "trained on other AMI meetings, so recordings from elsewhere may score worse.",
    "It is made for several people talking. One person speaking, as in a lecture, is transcribed better by Qwen3-ASR or Parakeet.",
    "It needs an NVIDIA GPU with about 12 GB free for an hour-long recording, more for a longer one, and its own Python environment.",
)
#: What it takes of a GPU's memory for an hour-long recording, in MiB (as above, from its card).
GPU_MIB = 12 * 1024


def write_wav(path: Path, samples: np.ndarray, what: str = "Pandemonium") -> None:
    """16 kHz mono as 32-bit float: the samples as decoded, so the models hear exactly what the
    other engines do. ``what`` is the engine it is for, as a recording too long for a wav file
    (over 18 hours) says."""
    if samples.size * 4 > 0xFFFF_FF00:
        raise RuntimeError(f"The recording is too long for {what} (over 18 hours)")
    data = np.ascontiguousarray(samples, dtype="<f4")
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 36 + data.nbytes) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 3, 1, SR, SR * 4, 4, 32)
                + b"data" + struct.pack("<I", data.nbytes))
        data.tofile(f)


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def read_result(path: Path) -> dict:
    """The worker's JSON, checked: ``{"speakers": how many it found, "words": [(text, start s,
    end s, speaker), ...], "activity": [(start s, end s), ...], "meta": {...}}``. Raises ValueError
    if it isn't that."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("version") != RESULT_VERSION:
        raise ValueError(f"not a version {RESULT_VERSION} result")
    speakers = raw.get("speakers")
    if not isinstance(speakers, list) or not all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in speakers):
        raise ValueError("the speakers found aren't a list of numbers")
    words = []
    for w in raw.get("words") or []:
        if not (isinstance(w, list) and len(w) == 4 and isinstance(w[0], str) and _number(w[1]) and _number(w[2])
                and isinstance(w[3], int) and not isinstance(w[3], bool) and w[3] in speakers and 0 <= w[1] <= w[2]):
            raise ValueError("a word isn't [text, start, end, speaker]")
        if w[0].strip():
            words.append((w[0].strip(), float(w[1]), float(w[2]), w[3]))
    activity = []
    for a in raw.get("activity") or []:
        if not (isinstance(a, list) and len(a) >= 2 and _number(a[0]) and _number(a[1]) and 0 <= a[0] <= a[1]):
            raise ValueError("a stretch of speech isn't [start, end, speaker]")
        activity.append((float(a[0]), float(a[1])))
    meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    return {"speakers": len(speakers), "words": words, "activity": activity, "meta": meta}


def timed_words(words: list[tuple[str, float, float, int]], max_word_s: float | None = MAX_WORD_S) -> list[tuple[Word, int]]:
    """The worker's words as the line builder takes them, each with its speaker; none longer than
    ``max_word_s`` (None: as long as they are)."""
    return [(Word(text, start, end if max_word_s is None else min(end, start + max_word_s)), speaker)
            for text, start, end, speaker in words]


def build_lines(words: list[tuple[str, float, float, int]], max_word_s: float | None = MAX_WORD_S) -> tuple[list[dict], list[int]]:
    """Transcript lines of one speaker each, and who spoke each one.

    Each speaker's words are cut into lines by the rules every engine's are (``build_segments``: a
    new line after a pause of 1.5 s, lines of 2 to 20 s), separately from the other speakers, so a
    line never mixes two people. The lines are then put in the order they start. Where people talk
    at once their lines overlap in time: a line that starts while another is still going comes
    after it. Voices are numbered 0, 1, 2... in the order of their first line.
    """
    lines, speakers = speaker_lines(words, max_word_s)
    number: dict[int, int] = {}
    return lines, [number.setdefault(speaker, len(number)) for speaker in speakers]


def speaker_lines(words: list[tuple[str, float, float, int]], max_word_s: float | None = MAX_WORD_S) -> tuple[list[dict], list[int]]:
    """``build_lines``' lines, with the speaker of each as the words have it (not yet numbered)."""
    by_speaker: dict[int, list[Word]] = {}
    for word, speaker in timed_words(words, max_word_s):
        by_speaker.setdefault(speaker, []).append(word)
    lines = []
    for speaker, spoken in by_speaker.items():
        spoken.sort(key=lambda w: w.start)
        lines += [(seg, speaker) for seg in build_segments(drop_fillers(spoken))]
    lines.sort(key=lambda line: (line[0]["s"], line[0]["e"], line[1]))
    return [seg for seg, _ in lines], [speaker for _, speaker in lines]


class PandemoniumEngine(Engine):
    #: Its models run in a program of its own (``_run``).
    loads_here = False

    def __init__(self, python: str | Path, worker: str | Path = WORKER, model_id: str = MODEL_ID, name: str = MODEL_NAME,
                 device: str = "cuda"):
        """``device`` "cuda:N" has the worker run on this process's GPU numbered N and see no other."""
        super().__init__(model_id, name, device)
        self.python = str(python)
        self.worker = Path(worker)

    @property
    def loaded(self) -> bool:
        # Nothing stays in this process: the worker loads the models for each recording and gives
        # the GPU back when it ends.
        return False

    def transcribe_array(self, samples: np.ndarray, progress: Progress = _noop, cancelled: IsCancelled = _never) -> Result:
        if cancelled():
            raise Cancelled()
        duration_ms = int(len(samples) * 1000 // SR)
        if len(samples) < MIN_SECONDS * SR:
            return Result(segments=[], duration_ms=duration_ms, device=self.device, quality=coverage_quality(samples, [], [], []))
        progress(0.0, f"Starting {self.name}")
        t0 = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="audiocool-pandemonium-") as tmp:
            wav, out = Path(tmp) / "audio.wav", Path(tmp) / "result.json"
            write_wav(wav, samples)
            t_wav = time.monotonic() - t0
            self._run(wav, out, Path(tmp) / "worker.log", progress, cancelled)
            try:
                found = read_result(out)
            except FileNotFoundError:
                raise RuntimeError(f"{self.name} ended without a result") from None
            except ValueError as e:
                raise RuntimeError(f"{self.name} gave a result that can't be read ({e})") from e
        segments, voices = build_lines(found["words"])
        meta = found["meta"]
        heard = [(int(a * SR), int(b * SR)) for a, b in found["activity"]]
        quality = coverage_quality(samples, heard, [(0, len(samples))], [word for word, _ in timed_words(found["words"])])
        quality["detector"] = {"name": "nemotron-3-diarization", "setting": "offline", "models": meta.get("models")}
        timings = {"wav": round(t_wav, 3), "worker": round(time.monotonic() - t0 - t_wav, 3)}
        for key, name in (("loadSeconds", "load"), ("diarizationSeconds", "diarization"), ("transcriptionSeconds", "asr")):
            if _number(meta.get(key)):
                timings[name] = round(float(meta[key]), 3)
        progress(1.0)
        return Result(
            segments=segments,
            duration_ms=duration_ms,
            device=meta.get("device") if meta.get("device") in ("cuda", "cpu") else self.device,
            timings=timings,
            speech_s=round(quality["coverage"]["vadSpeechMs"] / 1000, 2),
            chunks=1,
            quality=quality,
            line_voices=voices if segments else None,
            # How many speakers the diarizer found and how many words came back, before hesitations
            # are dropped and voices without a line with them; then what it ran on.
            engine_info={"speakersFound": found["speakers"], "wordsRecognized": len(found["words"]),
                         **{k: meta[k] for k in ("gpu", "torch", "peakGpuGb", "peakGpuReservedGb") if isinstance(meta.get(k), (str, int, float))}},
        )

    def _run(self, wav: Path, out: Path, logfile: Path, progress: Progress, cancelled: IsCancelled) -> None:
        """Runs the worker to its end, passing on its progress; stops it if the job is cancelled. On
        a GPU the server holds, it is given its room (GPU_MIB) from the hold before it starts, and the
        hold takes it back once it has ended, however it ended; where it runs out of memory with
        that (a recording of more than an hour), it is run once more with all the hold has
        (gpuhold.run_out)."""
        gpuhold.run_out(self.device, self.gpu, self.name, GPU_MIB,
                        lambda: self._run_worker(wav, out, logfile, progress, cancelled))

    def _run_worker(self, wav: Path, out: Path, logfile: Path, progress: Progress, cancelled: IsCancelled) -> None:
        # -I: the worker's environment is its own. No PYTHONPATH from this one, no script folder.
        cmd = [self.python, "-I", str(self.worker), "--audio", str(wav), "--out", str(out)]
        # It runs on the GPU chosen for it (gpus.py), and sees no other.
        env = {**os.environ, **gpus.environment(self.gpu)}
        with open(logfile, "wb") as errors:
            try:
                proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors,
                                        text=True, encoding="utf-8", errors="replace", env=env)
            except OSError as e:
                raise RuntimeError(f"{self.name} couldn't start ({self.python}: {e.strerror or e})") from e

        def follow() -> None:
            for line in proc.stdout:
                kind, _, rest = line.strip().partition(" ")
                fraction, _, phase = rest.partition(" ")
                try:
                    if kind == "progress":
                        progress(0.02 + 0.96 * min(max(float(fraction), 0.0), 1.0), phase or None)
                except ValueError:
                    pass

        reader = threading.Thread(target=follow, name="pandemonium-progress", daemon=True)
        reader.start()
        try:
            while True:
                try:
                    proc.wait(timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    if cancelled():
                        raise Cancelled() from None
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            reader.join(timeout=5)
            proc.stdout.close()
        if proc.returncode != 0:
            said = logfile.read_text(encoding="utf-8", errors="replace")[-20_000:]
            log.warning("%s ended with status %s. Its last lines:\n%s", self.name, proc.returncode, said[-3000:])
            lines = [line.strip() for line in said.splitlines() if line.strip()]
            reason = next((line[7:] for line in reversed(lines) if line.startswith("ERROR: ")), None)
            raise RuntimeError(f"{self.name} failed: {(reason or (lines[-1] if lines else f'exit status {proc.returncode}'))[:400]}")
