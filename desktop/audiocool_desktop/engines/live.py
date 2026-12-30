"""Text while a recording is still arriving.

A live engine is given each stream's audio as it comes (16 kHz mono) and keeps, for each stream,
the lines that are settled and a tail that may still change. It is a preview: when the recording
ends, the ordinary transcription job does the whole of it again with the default model, and its
transcript replaces the live one.

``LiveEngine`` and ``LiveSession`` are the interface. ``RerunLive`` is the engine that needs
nothing new: a speech detector per stream finds phrases as the phone's PhraseFinder does, and an
ordinary engine is run again on each stream's open phrase about once a second. A phrase that
has ended is recognized one last time and its lines are settled. All streams' phrases go to the
recognizer in one batch. ``SharedLive``, which the app uses, does that with the registry's own
loaded model: the default model, so the live words come from the model that makes the saved
transcript, and only one model is ever loaded.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass
from typing import Callable, Protocol

import numpy as np

from .. import gpus
from .base import SR, Cancelled, Engine, _never, _noop, is_gpu_failure
from .segmenter import Word, build_segments, drop_fillers, join_words

log = logging.getLogger(__name__)

#: Samples in one of the detector's windows (32 ms).
WINDOW = 512
#: No live phrase is longer than this, so lines keep appearing while someone talks on (the phone's limit).
MAX_PHRASE_S = 12.0
#: An open phrase is recognized again once this much more of it has arrived.
RERUN_S = 1.0
#: Audio a stream may have waiting for the engine. Past this its live text has fallen too far
#: behind to be worth catching up, and stops; the recording itself is not affected.
MAX_WAITING_S = 600.0
#: The notice that most of a stream's sound hasn't been speech (``NotSpeech``): over the last
#: NOT_SPEECH_S seconds of what the live text has heard, the share of the time that was sound
#: loud enough to compete with the speech, which the live text didn't take for speech. It comes on
#: above NOT_SPEECH_ON and goes off again below NOT_SPEECH_OFF. "Loud enough" is a floor on each
#: window's RMS: once SPEECH_FOR_FLOOR_S seconds of the stream have been taken for speech, the
#: level of that speech so far (the mean power of its windows) less SPEECH_MARGIN_DB, and never
#: under SOUND_FLOOR_LOWEST_DB, so that it goes by the recording's own speech whatever its gain;
#: until then SOUND_FLOOR_DB (dB of full scale). Chosen on AMI's meetings with and without music
#: laid under them, at three levels (docs/evaluation/recording.md, "Sound that isn't speech", and
#: tools/not_speech_check.py).
NOT_SPEECH_S = 60.0
SOUND_FLOOR_DB = -45.0
NOT_SPEECH_ON, NOT_SPEECH_OFF = 0.5, 0.35
SPEECH_FOR_FLOOR_S = 10.0
SPEECH_MARGIN_DB = 8.0
SOUND_FLOOR_LOWEST_DB = -55.0
#: The notice is said only while the detector has heard the stream up to within this many seconds
#: of the audio that has arrived. A stream whose live text has fallen behind (a job has the shared
#: model, or the processor is slow: a recognition step on one can take seconds, and the detector
#: runs between them) would otherwise go on saying what was so a while ago, on though the music
#: has stopped or off though it has started.
NOT_SPEECH_BEHIND_S = 15.0


class Detector(Protocol):
    """Speech probability for each 512-sample window of one stream's audio, in order."""

    def probabilities(self, windows: np.ndarray) -> np.ndarray: ...


class LiveSession:
    """One stream's live text. ``feed`` and ``finalize`` may be called from any thread; the
    engine's ``step`` does the work."""

    #: The recording's position (ms) at this session's first sample.
    origin_ms: int = 0
    #: The open phrase as last recognized, ``{"s": ms, "t": text}``, or None between phrases.
    tail: dict | None = None
    #: Whether most of the sound heard lately hasn't been speech; None where the session doesn't say.
    not_speech: "NotSpeech | None" = None

    def feed(self, samples: np.ndarray) -> None:
        """More of the stream's audio: 16 kHz mono float32, any length."""
        raise NotImplementedError

    def finalize(self) -> None:
        """Ends the open phrase at the audio fed so far; the next ``step`` settles its lines."""
        raise NotImplementedError

    def take_lines(self) -> list[dict]:
        """Lines settled since the last call, in order: ``{"s": ms, "e": ms, "t": text}`` in the
        recording's time, with word timing (``w``, ``we``) when the engine gives it."""
        raise NotImplementedError

    @property
    def heard_ms(self) -> int:
        """The recording's position up to which the lines and the tail account for the audio."""
        raise NotImplementedError

    @property
    def scored_ms(self) -> int:
        """The recording's position up to which ``not_speech`` accounts for the audio."""
        return self.heard_ms


class LiveEngine:
    """Speech recognition for recordings in progress. One engine serves every stream; what
    belongs to a stream is in its ``LiveSession``."""

    id = "live"
    name = "Live text"
    device = "cpu"

    @property
    def chosen(self) -> tuple[str, str, str]:
        """The id, name and device of the model the settings choose for live text, whatever is
        in use now (an engine that keeps one model: its own)."""
        return self.id, self.name, self.device

    @property
    def loaded(self) -> bool:
        return True

    def load(self, cancelled: Callable[[], bool] = _never, waiting: Callable[[str | None], None] | None = None) -> None:
        """Gets the model ready. May take minutes the first time (a download), or longer where it
        waits for a GPU with room for it (gpus.py's WAIT_FOR_ROOM): ``waiting`` is told so
        meanwhile, and ``cancelled`` ends that wait (engines' Cancelled)."""

    def unload(self) -> None:
        pass

    def open(self, origin_ms: int = 0) -> LiveSession:
        """A session for a stream whose audio starts ``origin_ms`` into its recording."""
        raise NotImplementedError

    def step(self, sessions: list[LiveSession]) -> None:
        """Takes in what the sessions were fed and brings their lines and tails up to date.
        Called about four times a second, from one thread at a time."""
        raise NotImplementedError


# ---------------------------------------------------------------------------------------------
# Phrases


class PhraseFinder:
    """Finds the phrases in a stream of audio from the speech probability of each window of it.

    A port of the phone's PhraseFinder.kt. A phrase starts after ``min_speech`` samples above
    ``threshold`` and ends after ``min_silence`` samples below threshold - 0.15; each gets
    ``pre_pad`` and ``post_pad`` samples of context so that its first and last words aren't
    clipped. No phrase is longer than ``max_length``: one that runs on is cut at its least
    speech-like window in the second half. Positions are sample indices from the start of the
    audio; ``on_phrase`` gets each phrase's start and end.
    """

    def __init__(self, max_length: int, on_phrase: Callable[[int, int], None], window: int = WINDOW, threshold: float = 0.5,
                 min_speech: int = 4_000, min_silence: int = 8_000, pre_pad: int = 1_600, post_pad: int = 3_200):
        self.max_length, self.on_phrase, self.window = max_length, on_phrase, window
        self.threshold, self.neg_threshold = threshold, max(threshold - 0.15, 0.01)
        self.min_speech, self.min_silence, self.pre_pad, self.post_pad = min_speech, min_silence, pre_pad, post_pad
        #: Samples seen so far.
        self.position = 0
        #: Whether the audio so far ends in speech, and where that phrase starts.
        self.triggered = False
        self.start = 0
        self._speech_since = 0  # end of the window where possible speech began; 0 if none
        self._silence_since = 0  # end of the window where possible silence began; 0 if none
        self._last_end = 0
        # Probabilities of the latest windows, enough to look back over a whole phrase.
        self._history = np.zeros(max_length // window + 2, np.float32)

    @property
    def keep_from(self) -> int:
        """The earliest sample a phrase found from now on can include; audio before it isn't needed."""
        if self.triggered:
            return self.start
        return max(self._last_end, self.position - 2 * self.window - self.min_speech - self.pre_pad, 0)

    def accept(self, probability: float) -> None:
        self._history[(self.position // self.window) % len(self._history)] = probability
        self.position += self.window
        if probability > self.threshold and self._silence_since:
            self._silence_since = 0
        if not self.triggered:
            if probability <= self.threshold:
                self._speech_since = 0
            elif self._speech_since == 0:
                self._speech_since = self.position
            elif self.position - self._speech_since >= self.min_speech:
                self.triggered = True
                self.start = max(self.position - 2 * self.window - self.min_speech - self.pre_pad, self._last_end, 0)
        elif probability <= self.neg_threshold:
            if self._silence_since == 0:
                self._silence_since = self.position
            if self.position - self._silence_since >= self.min_silence:
                self.triggered = False
                self._speech_since = self._silence_since = 0
                self._emit(self.start, min(self.position - self.min_silence + self.post_pad, self.position))
                return
        if self.triggered and self.position - self.start >= self.max_length:
            self._cut()

    def finish(self, end: int | None = None) -> None:
        """Ends the phrase in progress, if any, at ``end`` (the end of the audio so far)."""
        if self.triggered:
            self._emit(self.start, self.position if end is None else end)
        self.triggered = False
        self._speech_since = self._silence_since = 0

    def _cut(self) -> None:
        # The quietest window between halfway to the limit and the limit itself.
        first = (self.start + self.max_length // 2 + self.window - 1) // self.window
        last = (self.start + self.max_length - self.window // 2) // self.window
        size = len(self._history)
        best = last
        for k in range(first, last + 1):
            if self._history[k % size] < self._history[best % size]:
                best = k
        cut = best * self.window + self.window // 2
        self._emit(self.start, cut)
        self.start = cut

    def _emit(self, start: int, end: int) -> None:
        self._last_end = end
        if end > start:
            self.on_phrase(start, end)


class NotSpeech:
    """Whether most of a stream's sound for a while hasn't been speech, from what its live text
    made of each window.

    The live text leaves out what its detector doesn't take for speech, and under music, a video
    or noise it takes less of the speech for speech too: the words said over it are then missing
    from the live text, and can be from the transcript. A window counts here when the live text
    didn't take it for speech (``speech``: above the detector's bar, or within a phrase) and it is
    loud enough to compete with the speech: its RMS above the floor. Once ``speech_s`` seconds of
    windows have been taken for speech, the floor is the level of the speech heard so far (the
    mean power of those windows, in dB) less ``margin_db``, and never under ``lowest_db``; until
    then it is ``floor_db``. So a recording's own quiet (a room's noise, which sits well under the
    speech however loud the recording is made) doesn't count, while music or a video about as
    loud as the speech does, at any gain. ``share`` is the part of the last ``stretch_s`` seconds
    that counted, once that much has been heard; ``on`` comes on when it is above ``on`` and goes
    off when it is below ``off``, so that a share that hovers round one of them doesn't make a
    notice come and go. It is looked at once for each lot of windows taken in, as the live text
    takes them in (about four times a second), and the floor for a lot is the one from before it.
    """

    def __init__(self, stretch_s: float | None = None, floor_db: float | None = None, on: float | None = None,
                 off: float | None = None, margin_db: float | None = None, speech_s: float | None = None,
                 lowest_db: float | None = None, window: int = WINDOW):
        # (Left out, each is this module's setting as it is when the session starts.)
        pick = lambda value, setting: setting if value is None else value  # noqa: E731
        stretch_s, floor_db = pick(stretch_s, NOT_SPEECH_S), pick(floor_db, SOUND_FLOOR_DB)
        on, off = pick(on, NOT_SPEECH_ON), pick(off, NOT_SPEECH_OFF)
        self.margin_db, self.lowest_db = pick(margin_db, SPEECH_MARGIN_DB), pick(lowest_db, SOUND_FLOOR_LOWEST_DB)
        self.stretch_ms = int(stretch_s * 1000)
        self.size = max(int(stretch_s * SR / window), 1)
        self.floor_db = floor_db
        needed = pick(speech_s, SPEECH_FOR_FLOOR_S) * SR / window  # (math.inf: the fixed floor throughout)
        self.speech_needed = needed if math.isinf(needed) else max(int(needed), 1)
        self.on_above, self.off_below = on, off
        self.on = False
        self._marks = np.zeros(self.size, bool)  # the latest windows, in a ring: whether each counted
        self._count = 0  # how many of them did
        self._seen = 0  # windows taken in
        self._speech_windows = 0  # windows taken for speech so far, and the sum of their mean squares
        self._speech_power = 0.0

    @property
    def share(self) -> float | None:
        """The part of the last stretch that was sound the live text didn't take for speech;
        None until a whole stretch has been heard."""
        return self._count / self.size if self._seen >= self.size else None

    @property
    def floor(self) -> float:
        """The level, in dB of full scale, a window has to be over to count: by the speech heard
        so far once there is enough of it, else the fixed floor."""
        if self._speech_windows < self.speech_needed:
            return self.floor_db
        speech_db = 10 * math.log10(max(self._speech_power / self._speech_windows, 1e-30))
        return max(speech_db - self.margin_db, self.lowest_db)

    def add(self, windows: np.ndarray, speech: np.ndarray) -> None:
        """Takes in the next windows of the stream (rows of 16 kHz audio) and whether the live
        text took each for speech."""
        n = len(windows)
        if not n:
            return
        speech = np.asarray(speech, bool)
        power = np.square(windows, dtype=np.float64).mean(axis=1)
        marks = (power > 10 ** (self.floor / 10)) & ~speech
        self._speech_windows += int(speech.sum())
        self._speech_power += float(power[speech].sum())
        if n > self.size:
            marks, skipped = marks[-self.size:], n - self.size
        else:
            skipped = 0
        at = (self._seen + skipped + np.arange(len(marks))) % self.size
        self._count += int(marks.sum()) - int(self._marks[at].sum())
        self._marks[at] = marks
        self._seen += n
        share = self.share
        if share is not None:
            if not self.on and share > self.on_above:
                self.on = True
            elif self.on and share < self.off_below:
                self.on = False

    def state(self) -> dict:
        """For a stream's answer: whether the notice is on, the share it goes by (rounded; None
        until a whole stretch has been heard), and the stretch, in ms."""
        share = self.share
        return {"on": self.on, "share": None if share is None else round(share, 2), "stretchMs": self.stretch_ms}


@dataclass
class _Piece:
    """Audio handed to the recognizer for one session: a phrase that has ended, or the open one so far."""

    session: "PhraseSession"
    start: int  # sample positions in the session's audio
    end: int
    audio: np.ndarray
    final: bool


class PhraseSession(LiveSession):
    """A stream's live text for ``RerunLive``: its detector, its phrases and the audio they need."""

    def __init__(self, detector: Detector, origin_ms: int = 0, max_phrase_s: float = MAX_PHRASE_S, rerun_s: float = RERUN_S, **finder):
        self.origin_ms = origin_ms
        self.tail = None
        self.overrun = False
        self._detector = detector
        self._rerun = int(rerun_s * SR)
        self._lock = threading.Lock()
        self._waiting: list[np.ndarray] = []  # fed, not yet looked at
        self._waiting_samples = 0
        self._flush = False
        self._lines: list[dict] = []
        # What a phrase may still need: _audio[i] is sample _audio_start + i.
        self._audio = np.zeros(0, np.float32)
        self._audio_start = 0
        self._ended: list[tuple[int, int]] = []
        self._finder = PhraseFinder(int(max_phrase_s * SR), lambda a, b: self._ended.append((a, b)), **finder)
        self._recognized_to = 0  # how much of the open phrase the tail accounts for
        self._heard = 0
        self.not_speech = NotSpeech()

    # -- from the stream's threads ----------------------------------------------------------

    def feed(self, samples: np.ndarray) -> None:
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        with self._lock:
            if self.overrun or not len(samples):
                return
            if self._waiting_samples + len(samples) > MAX_WAITING_S * SR:
                self.overrun = True  # nothing has taken the audio in for ten minutes
                self._waiting, self._waiting_samples = [], 0
                return
            self._waiting.append(samples)
            self._waiting_samples += len(samples)

    def finalize(self) -> None:
        with self._lock:
            self._flush = True

    def take_lines(self) -> list[dict]:
        with self._lock:
            lines, self._lines = self._lines, []
        return lines

    @property
    def heard_ms(self) -> int:
        return self.origin_ms + self._heard * 1000 // SR

    @property
    def scored_ms(self) -> int:
        return self.origin_ms + self._finder.position * 1000 // SR  # (every window the detector has scored)

    # -- from the engine's thread -----------------------------------------------------------

    def _ms(self, position: int) -> int:
        return self.origin_ms + position * 1000 // SR

    def take_in(self) -> list[_Piece]:
        """Runs the detector over what was fed and says what the recognizer should hear now:
        each phrase that ended, and the open one if enough of it is new."""
        with self._lock:
            waiting, self._waiting, self._waiting_samples = self._waiting, [], 0
            flush, self._flush = self._flush, False
        if waiting:
            self._audio = np.concatenate([self._audio, *waiting])
        finder = self._finder
        have = self._audio_start + len(self._audio)
        count = (have - finder.position) // WINDOW
        if count > 0:
            first = finder.position - self._audio_start
            windows = self._audio[first:first + count * WINDOW].reshape(count, WINDOW)
            # What the live text takes for speech: a window above the detector's bar, or one in a phrase.
            speech = np.empty(count, bool)
            for i, probability in enumerate(self._detector.probabilities(windows)):
                finder.accept(float(probability))
                speech[i] = probability > finder.threshold or finder.triggered
            self.not_speech.add(windows, speech)
        if flush:
            # The last part of a window (under 32 ms) isn't scored; the phrase still takes it.
            finder.finish(have)
        pieces = [_Piece(self, a, b, self._slice(a, b), True) for a, b in self._ended]
        self._ended = []
        if pieces:
            self._recognized_to = pieces[-1].end
        if finder.triggered:
            self._recognized_to = max(self._recognized_to, finder.start)
            if have - self._recognized_to >= self._rerun:
                pieces.append(_Piece(self, finder.start, have, self._slice(finder.start, have), False))
        elif not pieces:
            self._heard = finder.position  # silence: nothing is waiting to be recognized
        # Audio no phrase can need any more goes; what the detector hasn't scored yet always stays.
        drop = min(max(min(finder.keep_from, finder.position) - self._audio_start, 0), len(self._audio))
        if drop:
            self._audio, self._audio_start = self._audio[drop:].copy(), self._audio_start + drop
        return [p for p in pieces if len(p.audio)]

    def _slice(self, start: int, end: int) -> np.ndarray:
        a = max(start - self._audio_start, 0)
        return self._audio[a:max(end - self._audio_start, a)].copy()

    def result(self, piece: _Piece, words: list[Word] | None, text: str = "") -> None:
        """What the recognizer made of ``piece``: lines if the phrase has ended, else the new tail.

        ``words`` carry times, and a phrase that has ended is then cut into lines as a
        transcript is. A recognizer that gives only ``text`` (the aligner left out) gets one
        line for the phrase, from where the phrase starts to where it ends.
        """
        if words is not None:
            words = drop_fillers([w for w in words if w.text.strip()])
            text = join_words(words)
        text = " ".join(text.split())
        heard = piece.end
        if piece.final:
            if words is not None:
                lines = build_segments(words)
            else:
                lines = [{"s": self._ms(piece.start), "e": self._ms(piece.end), "t": text}] if text else []
            with self._lock:
                self._lines += lines
            self.tail = None
            if not self._finder.triggered:
                heard = self._finder.position  # and nothing has been said since
        else:
            self.tail = {"s": self._ms(piece.start), "t": text} if text else None
            self._recognized_to = piece.end
        self._heard = max(self._heard, heard)


class RerunLive(LiveEngine):
    """Live text from an ordinary engine, run again on each open phrase as it grows.

    ``make(device)`` builds the engine (it is loaded here, apart from the registry's one slot,
    so a transcription job's model stays where it is); ``detector()`` builds a stream's speech
    detector. A GPU that fails, at loading or later, is given up for the CPU.
    """

    def __init__(self, live_id: str, name: str, make: Callable[[str], Engine], detector: Callable[[], Detector],
                 device: Callable[[], str] = lambda: "cpu", max_phrase_s: float = MAX_PHRASE_S, rerun_s: float = RERUN_S):
        self.id, self.name = live_id, name
        self._make, self._detector, self._pick_device = make, detector, device
        self.max_phrase_s, self.rerun_s = max_phrase_s, rerun_s
        self._engine: Engine | None = None
        self.device = "cpu"

    @property
    def loaded(self) -> bool:
        return self._engine is not None and self._engine.loaded

    def load(self, cancelled: Callable[[], bool] = _never, waiting: Callable[[str | None], None] | None = None) -> None:
        # (Its engine is its own, on the device it picks: nothing here waits for a GPU with room.)
        if self.loaded:
            return
        device = self._pick_device()
        try:
            self._load_on(device)
        except Exception as e:
            if device != "cuda" or not is_gpu_failure(e):
                raise
            log.warning("Couldn't load %s on the GPU for live text (%s); using the CPU", self.name, e)
            self._load_on("cpu")

    def _load_on(self, device: str) -> None:
        engine = self._make(device)
        engine.load()
        self._engine, self.device = engine, engine.device

    def unload(self) -> None:
        engine, self._engine = self._engine, None
        if engine is not None:
            engine.unload()

    def open(self, origin_ms: int = 0) -> PhraseSession:
        return PhraseSession(self._detector(), origin_ms, self.max_phrase_s, self.rerun_s)

    def step(self, sessions: list[LiveSession]) -> None:
        pieces = [piece for session in sessions for piece in session.take_in()]
        if not pieces:
            return
        self.load()
        results = self._recognize([p.audio for p in pieces], [p.session._ms(p.start) / 1000 for p in pieces])
        for piece, (words, text) in zip(pieces, results):
            piece.session.result(piece, words, text)

    def _recognize(self, chunks: list[np.ndarray], offsets_s: list[float]) -> list[tuple[list[Word] | None, str]]:
        try:
            return read(self._engine, chunks, offsets_s)
        except Exception as e:
            if self.device != "cuda" or not is_gpu_failure(e):
                raise
            log.warning("The GPU failed during live text (%s); carrying on with the CPU", e)
            self.unload()
            self._load_on("cpu")
            return read(self._engine, chunks, offsets_s)


def read(engine: Engine, chunks: list[np.ndarray], offsets_s: list[float]) -> list[tuple[list[Word] | None, str]]:
    """What ``engine`` hears in each chunk, for live text: its words with their times, or, from
    an engine whose times cost a second model (``transcribe_text``: Qwen3-ASR and its aligner),
    the text alone."""
    text_only = getattr(engine, "transcribe_text", None)
    if text_only is not None:
        return [(None, text) for text in text_only(chunks)]
    return [(words, "") for words in engine.recognize(chunks, offsets_s, _noop, _never)]


def can_do_live(engine: Engine) -> bool:
    """Whether an engine recognizes a piece of audio by itself, as live text needs (one that
    only works on whole recordings, in a process of its own, doesn't)."""
    return type(engine).recognize is not Engine.recognize or hasattr(engine, "transcribe_text")


class SharedLive(RerunLive):
    """Live text from the same loaded model that transcribes the recording afterwards.

    The engine is the registry's one loaded engine, not a second copy: by default the default
    model, the best there is, so the words on the screen come from the model the saved
    transcript will come from, and nothing has to be loaded twice. ``wanted()`` names another
    model if the settings ask for one. Without a GPU the best model can't keep up with speech,
    so live text is then the model made for the CPU.

    The registry's engine may be in the middle of a job when a recording starts (jobs that are
    queued wait for the recording; one that is running doesn't): ``busy()`` says so, and
    loading waits for it, even where the model is loaded already (the job has it). No round of
    live text is recognized while it says so either: the round is left for the next, so that
    the engine is never used by the live text and a job at once, nor heard with the glossary a
    job of somebody else's has set on it. If recognizing takes longer than the second between
    two updates, the updates come less often; no weaker model takes over.
    """

    def __init__(self, registry, wanted: Callable[[], str | None], detector: Callable[[], Detector],
                 busy: Callable[[], bool] = lambda: False, max_phrase_s: float = MAX_PHRASE_S, rerun_s: float = RERUN_S,
                 room_line: Callable[[], str | None] = lambda: None):
        self.registry, self._wanted, self._busy, self._detector = registry, wanted, busy, detector
        #: Where the server waits for room: what the job that has the engine waits for, while it
        #: waits for a GPU with room (App._until_room), for the live text to say as it waits for it.
        self._room_line = room_line
        self.max_phrase_s, self.rerun_s = max_phrase_s, rerun_s
        self._model: str | None = None  # the model in use, from loading until the last stream has ended
        self._able: dict[str, bool] = {}

    def _can(self, model_id: str | None) -> bool:
        spec = self.registry.get(model_id)
        if spec is None:
            return False
        if model_id not in self._able:
            self._able[model_id] = can_do_live(spec.factory(self.registry.device_for(spec)))
        return self._able[model_id]

    def choice(self) -> str:
        """The model live text uses now: the one asked for, else the default one, if it can do
        live text; and without a GPU, the model that runs on the CPU. Of the models on offer
        (Registry.offered): one that isn't there to run is never loaded for it."""
        registry = self.registry
        offered = registry.offered
        if not registry.cuda_available:
            for model_id in offered:
                if registry.specs[model_id].device == "cpu" and self._can(model_id):
                    return model_id
        return next((m for m in (self._wanted(), registry.default_id, *offered) if m in offered and self._can(m)), registry.default_id)

    @property
    def model_id(self) -> str:
        return self._model or self.choice()

    @property
    def id(self) -> str:
        return f"live-{self.model_id}"

    @property
    def name(self) -> str:
        return self.registry.name_of(self.model_id)

    @property
    def chosen(self) -> tuple[str, str, str]:
        # (``id``, ``name`` and ``device`` are the model's in use, which stays the one chosen
        # when the first of the recordings under way began, until the last of them ends.)
        model = self.choice()
        spec = self.registry.get(model)
        return f"live-{model}", self.registry.name_of(model), self.registry.device_for(spec) if spec else "cpu"

    @property
    def device(self) -> str:
        spec = self.registry.get(self.model_id)
        return self.registry.device_for(spec) if spec else "cpu"

    @property
    def loaded(self) -> bool:
        return self._model is not None and self.registry.is_loaded(self._model)

    def load(self, cancelled: Callable[[], bool] = _never, waiting: Callable[[str | None], None] | None = None) -> None:
        if not self.registry.wait_for_room:
            while self._busy():  # a job has the engine: it is let finish, then live text begins
                time.sleep(0.25)
            if self.loaded:
                return
            model = self._model or self.choice()
            self.registry.engine(model, starting=True)
            self._model = model
            return
        # Where the server waits for room (gpus.WAIT_FOR_ROOM), the model is looked for a GPU with
        # room for once a second, each look a try of its own (gpus.until_room), for as long as
        # ``cancelled`` doesn't say that what it is for has ended, and ``waiting`` is told
        # meanwhile what it waits for.
        model = self._model or self.choice()
        spec = self.registry.specs[model]
        wait = gpus.RoomWait(spec.name, spec.gpu_mib)
        if waiting is not None:
            # Once a GPU has room, the model is loaded there, which takes a while: the live text
            # is starting then, and no longer waits for room.
            wait.found = lambda: waiting(None)

        def attempt() -> None:
            while self._busy():
                # A job has the engine: it is let finish. One that waits for a GPU with room has it
                # only while it looks, and is then put off (App._until_room): meanwhile this says
                # what it waits for.
                if cancelled():
                    raise Cancelled()
                if waiting is not None:
                    waiting(self._room_line())
                time.sleep(0.25)
            if not self.loaded:
                self.registry.engine(model, starting=True, cancelled=cancelled, room=wait)

        try:
            gpus.until_room(attempt, wait, cancelled, math.inf, waiting)
        except gpus.Cancelled:
            raise Cancelled() from None
        self._model = model

    def unload(self) -> None:
        """The last recording has ended. The model stays loaded: the job that is queued for
        the recording uses it next, and the registry lets go of it when it has been idle."""
        self._model = None
        self.registry.touch()

    def step(self, sessions: list[LiveSession]) -> None:
        self.registry.touch()  # in use for as long as a recording runs, however quiet: not to be unloaded as idle
        if self._busy():
            # A job has the engine (one that started while nobody was recording): what has been
            # heard waits in each session for a round after it.
            return
        super().step(sessions)

    def _recognize(self, chunks: list[np.ndarray], offsets_s: list[float]) -> list[tuple[list[Word] | None, str]]:
        return read(self.registry.engine(self._model or self.choice()), chunks, offsets_s)


def default_live(registry, wanted: Callable[[], str | None] = lambda: None, busy: Callable[[], bool] = lambda: False,
                 detector: Callable[[], Detector] | None = None, room_line: Callable[[], str | None] = lambda: None) -> LiveEngine:
    """Live text as the app has it: from the registry's models (see ``SharedLive``), each stream
    with a Silero speech detector of its own."""
    if detector is None:
        from .vad import StreamDetector as detector
    return SharedLive(registry, wanted, detector, busy, room_line=room_line)
