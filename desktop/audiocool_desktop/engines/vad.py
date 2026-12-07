"""Speech detection with Silero VAD, preserving recurrent state across the recording.

Independent parallel streams are not equivalent to a chronological pass: a short audio warmup
does not reconstruct the LSTM's hidden/cell state. The resulting probability changes can discard
clear speech far beyond the split boundary. Process frames in order and reset only between files.
"""

from __future__ import annotations

import logging
import threading
from importlib.metadata import PackageNotFoundError, version

import numpy as np

log = logging.getLogger(__name__)

SR = 16_000
WINDOW = 512  # samples per Silero window at 16 kHz
DEFAULT_THRESHOLD = 0.4
MIN_SILENCE_MS = 300
MIN_SPEECH_MS = 250
PAD_MS = 150
#: An over-long stretch of speech is cut at its quietest moment in this many seconds before the limit.
CUT_SEARCH_S = 10.0
_model = None
_lock = threading.Lock()


def settings(threshold: float, max_speech_s: float, neg_threshold: float | None = None,
             min_silence_ms: int = MIN_SILENCE_MS, pad_ms: int = PAD_MS, search_s: float = CUT_SEARCH_S) -> dict:
    """Record the detector and actual settings with the resulting transcript."""
    try:
        package_version = version("silero-vad")
    except PackageNotFoundError:
        package_version = "unknown"
    return {"name": "silero-vad", "packageVersion": package_version, "backend": "torchscript",
        "state": "chronological", "sampleRate": SR, "windowSamples": WINDOW,
        "threshold": threshold, "exitThreshold": neg_threshold, "maxSpeechSeconds": max_speech_s,
        "cut": "quietest", "cutSearchSeconds": search_s,
        "minSilenceMs": min_silence_ms, "minSpeechMs": MIN_SPEECH_MS, "padMs": pad_ms}


def _silero():
    """Imports silero_vad without its side effect: it calls torch.set_num_threads(1) for the whole
    process on import, which would make every CPU model here run ~8x slower."""
    import torch

    threads = torch.get_num_threads()
    import silero_vad
    import silero_vad.utils_vad

    if torch.get_num_threads() != threads:
        torch.set_num_threads(threads)
    return silero_vad


def _load():
    global _model
    with _lock:
        if _model is None:
            _model = _silero().load_silero_vad(onnx=False)
        return _model


def speech_probs(audio: np.ndarray, streams: int | None = None) -> np.ndarray:
    """Speech probability for each 512-sample window of 16 kHz audio.

    ``streams`` is retained for callers of the old API, but no longer partitions recurrent
    history. All values produce the same chronological inference. Working memory, other than
    the returned probabilities, is bounded to one frame; even the last partial frame is scored.
    """
    import torch

    audio = np.asarray(audio, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("VAD audio must be one-dimensional mono samples")
    n = len(audio)
    frames = -(-n // WINDOW)
    if frames == 0:
        return np.zeros(0, np.float32)
    model = _load()
    out = np.empty(frames, dtype=np.float32)
    with _lock, torch.inference_mode():
        threads = torch.get_num_threads()
        torch.set_num_threads(min(threads, 4))
        try:
            model.reset_states()
            for i in range(frames):
                chunk = audio[i * WINDOW:(i + 1) * WINDOW]
                if len(chunk) < WINDOW:
                    chunk = np.pad(chunk, (0, WINDOW - len(chunk)))
                frame = torch.from_numpy(np.ascontiguousarray(chunk)).unsqueeze(0)
                out[i] = float(model(frame, SR).reshape(-1)[0])
        finally:
            try:
                model.reset_states()  # also clear state after an interrupted or failed pass
            finally:
                torch.set_num_threads(threads)
    return out


class StreamDetector:
    """Speech probabilities for one live stream, a few windows at a time.

    ``speech_probs`` keeps one model behind a lock for a whole file. A stream's recurrent state
    has to last as long as the stream does, between calls and next to other streams', so each
    detector has a model of its own (they are small, and load in about 30 ms).
    """

    def __init__(self) -> None:
        self._model = _silero().load_silero_vad(onnx=False)

    def probabilities(self, windows: np.ndarray) -> np.ndarray:
        """The probability of speech in each row of ``windows`` (512 samples of 16 kHz audio),
        which follow on from the rows of the call before."""
        import torch

        out = np.empty(len(windows), dtype=np.float32)
        # One thread is the fastest for a model this small (0.26 ms a window here, against 0.42
        # with six), and it leaves the others to the recognizer.
        threads = torch.get_num_threads()
        torch.set_num_threads(1)
        try:
            with torch.inference_mode():
                for i, window in enumerate(windows):
                    frame = torch.from_numpy(np.ascontiguousarray(window, dtype=np.float32)).unsqueeze(0)
                    out[i] = float(self._model(frame, SR).reshape(-1)[0])
        finally:
            torch.set_num_threads(threads)
        return out


class Speech(list):
    """Stretches of speech, with the detector's probabilities so that ``make_chunks`` can cut
    over-long stretches where the recording is quietest."""

    probs: np.ndarray | None = None


def speech_segments(
    audio: np.ndarray,
    threshold: float = DEFAULT_THRESHOLD,
    max_speech_s: float = float("inf"),
    min_silence_ms: int = MIN_SILENCE_MS,
    min_speech_ms: int = MIN_SPEECH_MS,
    pad_ms: int = PAD_MS,
    neg_threshold: float | None = None,
) -> list[tuple[int, int]]:
    """Stretches of speech as (start, end) sample positions in 16 kHz audio.

    Stretches are not limited in length by default: ``make_chunks`` cuts them, at quiet moments.
    """
    get_speech_timestamps_from_probs = _silero().utils_vad.get_speech_timestamps_from_probs
    probs = speech_probs(audio)
    out = Speech()
    if len(probs) == 0:
        return out
    ts = get_speech_timestamps_from_probs(
        probs.tolist(),
        sampling_rate=SR,
        threshold=threshold,
        neg_threshold=neg_threshold,  # None: Silero's max(threshold - 0.15, 0.01)
        min_speech_duration_ms=min_speech_ms,
        max_speech_duration_s=max_speech_s,
        min_silence_duration_ms=min_silence_ms,
        speech_pad_ms=pad_ms,
        audio_length_samples=len(audio),
    )
    out.extend((int(t["start"]), int(t["end"])) for t in ts if t["end"] > t["start"])
    out.probs = probs
    return out


def quietest_cut(probs: np.ndarray, start: int, limit: int, search_s: float = CUT_SEARCH_S, sr: int = SR) -> int:
    """Where to cut speech that runs from ``start`` past ``limit`` (sample positions): the moment
    in the last ``search_s`` seconds before the limit where speech is least likely (a breath or
    a gap between words), so that no word is split between two recognizer calls."""
    lo, hi = max(start + sr, limit - int(search_s * sr)) // WINDOW, min(limit // WINDOW, len(probs))
    if hi <= lo:
        return limit
    smooth = np.convolve(probs, np.ones(5) / 5, mode="same")
    k = lo + int(np.argmin(smooth[lo:hi]))
    return min(max(k * WINDOW + WINDOW // 2, start + sr), limit)


def make_chunks(
    speech: list[tuple[int, int]],
    max_s: float = 30.0,
    max_gap_s: float = 1.5,
    sr: int = SR,
    probs: np.ndarray | None = None,
    search_s: float = CUT_SEARCH_S,
) -> list[tuple[int, int]]:
    """Groups speech stretches into chunks of at most ``max_s`` seconds for the recognizer.

    A chunk is one contiguous span of audio (short pauses inside it are kept, which helps the
    model); a pause longer than ``max_gap_s`` always starts a new chunk. A stretch longer than
    ``max_s`` is cut at its quietest moment near the limit when the detector's probabilities are
    known (``probs``, or ``speech.probs`` as ``speech_segments`` returns it), else at the limit.
    """
    if probs is None:
        probs = getattr(speech, "probs", None)
    max_len, max_gap = int(max_s * sr), int(max_gap_s * sr)
    chunks: list[list[int]] = []
    for a, b in speech:
        if chunks and a - chunks[-1][1] <= max_gap and b - chunks[-1][0] <= max_len:
            chunks[-1][1] = b
        else:
            chunks.append([a, b])
    out: list[tuple[int, int]] = []
    for a, b in chunks:
        while b - a > max_len:
            cut = a + max_len if probs is None else quietest_cut(probs, a, a + max_len, search_s, sr)
            out.append((a, cut))
            a = cut
        if b > a:
            out.append((a, b))
    return out
