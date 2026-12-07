"""Live text: finding phrases in a stream, settled lines and the tail, and the speech detector a stream keeps."""

from __future__ import annotations

import threading
import time

import numpy as np
import pytest

from audiocool_desktop.engines import ModelSpec, Registry, live, vad
from audiocool_desktop.engines.base import Engine
from audiocool_desktop.engines.fake import EnergyDetector, FakeEngine, FakeLive
from audiocool_desktop.engines.live import WINDOW, PhraseFinder, RerunLive, default_live

SR = 16_000


def sound(seconds: float, level: float = 0.3) -> np.ndarray:
    """16 kHz mono as a live session hears it: a tone, or silence with ``level=0``."""
    t = np.arange(int(SR * seconds)) / SR
    return (level * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


def quiet(seconds: float) -> np.ndarray:
    return sound(seconds, 0.0)


def feed(session, samples: np.ndarray, piece_s: float = 0.25) -> None:
    step = int(SR * piece_s)
    for i in range(0, len(samples), step):
        session.feed(samples[i:i + step])


# --- phrases -----------------------------------------------------------------------------------


def phrases_of(probabilities, **options) -> tuple[list[tuple[int, int]], PhraseFinder]:
    found: list[tuple[int, int]] = []
    finder = PhraseFinder(options.pop("max_length", 12 * SR), lambda a, b: found.append((a, b)), **options)
    for p in probabilities:
        finder.accept(p)
    return found, finder


def test_a_phrase_runs_from_speech_to_half_a_second_of_silence():
    windows = [0.0] * 20 + [0.9] * 40 + [0.0] * 30
    found, finder = phrases_of(windows)
    (start, end), = found
    speech_from, speech_to = 20 * WINDOW, 60 * WINDOW
    # A little context on either side, so that first and last words aren't clipped.
    assert speech_from - 6000 <= start < speech_from
    assert speech_to + 3200 <= end <= speech_to + 3200 + 2 * WINDOW  # 200 ms of the silence that followed
    assert not finder.triggered and finder.position == 90 * WINDOW


def test_short_noises_are_not_phrases_and_short_dips_do_not_end_one():
    blip = [0.0] * 10 + [0.9] * 5 + [0.0] * 40  # 160 ms: too short to be speech
    assert phrases_of(blip)[0] == []
    dip = [0.0] * 10 + [0.9] * 20 + [0.0] * 8 + [0.9] * 20 + [0.0] * 30  # a 256 ms breath in the middle
    assert len(phrases_of(dip)[0]) == 1
    wavering = [0.0] * 10 + [0.9] * 20 + [0.4] * 40 + [0.9] * 5 + [0.0] * 30  # between the two thresholds: still talking
    assert len(phrases_of(wavering)[0]) == 1


def test_a_phrase_that_runs_on_is_cut_at_its_quietest_moment():
    limit = 100 * WINDOW
    windows = [0.9] * 300
    windows[80] = 0.6  # the least speech-like window in the second half of the first stretch
    found, finder = phrases_of(windows, max_length=limit)
    assert len(found) >= 2
    assert found[0][1] == 80 * WINDOW + WINDOW // 2
    assert found[1][0] == found[0][1]  # the next phrase starts where the cut was: nothing is lost
    assert all(b - a <= limit for a, b in found)
    assert finder.triggered  # and the talking is still going on
    count = len(found)
    finder.finish()
    assert len(found) == count + 1 and found[-1] == (found[-2][1], 300 * WINDOW) and not finder.triggered


def test_finish_ends_the_open_phrase_at_the_audio_so_far():
    found, finder = phrases_of([0.0] * 5 + [0.9] * 30)
    assert found == [] and finder.triggered
    start = finder.start
    finder.finish(35 * WINDOW + 100)
    assert found == [(start, 35 * WINDOW + 100)] and not finder.triggered
    assert finder.keep_from >= 35 * WINDOW + 100  # audio before the phrase's end is no longer needed


# --- lines and the tail ------------------------------------------------------------------------


def test_lines_settle_when_a_phrase_ends_and_the_tail_grows_meanwhile():
    engine = FakeLive()
    engine.load()
    session = engine.open()
    assert session.tail is None and session.take_lines() == []
    feed(session, sound(0.6))
    engine.step([session])
    assert session.tail is None  # under a second of the phrase so far: not recognized yet
    tails = []
    for _ in range(4):
        feed(session, sound(0.75))
        engine.step([session])
        tails.append(session.tail["t"])
    assert tails[0].startswith("One") and all(b.startswith(a.rstrip(".")) for a, b in zip(tails, tails[1:]))
    assert len(tails[-1].split()) > len(tails[0].split())  # the same phrase, further along
    assert session.take_lines() == []  # nothing is settled while it is being said
    assert session.tail["s"] < 100
    feed(session, quiet(1.0))
    engine.step([session])
    (line,) = session.take_lines()
    assert session.tail is None
    assert line["t"].startswith(tails[-1].rstrip(".")) and line["t"].endswith(".")
    assert line["s"] < 100 and 3000 <= line["e"] <= 4000  # 3.6 s of tone, in the recording's own time
    assert len(line["w"]) == len(line["t"].split())  # word timing comes along
    assert session.take_lines() == []  # each line is handed over once
    assert session.heard_ms >= 4500


def test_times_are_the_recordings_and_finalize_settles_the_open_phrase():
    engine = FakeLive()
    engine.load()
    session = engine.open(origin_ms=60_000)  # live text began a minute into the recording
    feed(session, quiet(0.5))
    feed(session, sound(2.0))
    engine.step([session])
    assert session.tail and 60_300 <= session.tail["s"] <= 60_500
    session.finalize()  # the sender paused: no silence follows
    engine.step([session])
    (line,) = session.take_lines()
    assert session.tail is None and 60_300 <= line["s"] <= 60_500 and 62_000 <= line["e"] <= 62_500
    # It goes on afterwards, in step with the audio.
    feed(session, sound(1.5))
    feed(session, quiet(1.0))
    engine.step([session])
    (later,) = session.take_lines()
    assert 62_500 <= later["s"] <= 62_700 and 63_400 <= later["e"] <= 64_300


def test_every_streams_phrases_go_to_the_recognizer_together():
    engine = FakeLive()
    engine.load()
    calls = []
    recognize = engine.engine.recognize
    engine.engine.recognize = lambda chunks, *rest: calls.append(len(chunks)) or recognize(chunks, *rest)
    a, b = engine.open(), engine.open(origin_ms=5000)
    feed(a, np.concatenate([sound(1.5), quiet(1.0)]))
    feed(b, np.concatenate([sound(3.0), quiet(1.0)]))
    engine.step([a, b])
    assert calls == [2]  # one batch for both
    (line_a,), (line_b,) = a.take_lines(), b.take_lines()
    assert line_a["e"] < 2000 and 5000 <= line_b["s"] < 5200 and line_b["e"] > 7500
    engine.step([a, b])
    assert calls == [2]  # nothing new was said: the recognizer isn't run


def test_a_long_phrase_is_settled_in_parts():
    engine = FakeLive(max_phrase_s=3.0)
    engine.load()
    session = engine.open()
    feed(session, sound(8.0))
    engine.step([session])
    lines = session.take_lines()
    assert len(lines) == 2 and lines[0]["e"] <= 3100 and lines[1]["s"] >= lines[0]["e"] - 50
    assert session.tail and session.tail["s"] >= lines[1]["e"] - 50  # and the rest is still open


def test_the_recognizers_failure_is_the_callers_to_handle_and_audio_is_bounded(monkeypatch):
    engine = FakeLive()
    engine.load()
    session = engine.open()
    feed(session, sound(2.0))
    engine.engine.fail = "model exploded"
    with pytest.raises(RuntimeError, match="model exploded"):
        engine.step([session])
    # A session nothing takes in stops keeping audio after ten minutes of it.
    monkeypatch.setattr(live, "MAX_WAITING_S", 2.0)
    waiting = engine.open()
    feed(waiting, sound(1.5))
    assert not waiting.overrun
    feed(waiting, sound(1.0))
    assert waiting.overrun and waiting._waiting == []


def test_a_gpu_that_fails_is_given_up_for_the_cpu():
    made = []

    class Flaky(FakeEngine):
        def load(self):
            if self.device == "cuda" and len(made) == 1:
                raise RuntimeError("CUDA out of memory")

        def recognize(self, chunks, offsets_s, progress, cancelled):
            if self.device == "cuda":
                raise RuntimeError("CUDA error: device-side assert triggered")
            return super().recognize(chunks, offsets_s, progress, cancelled)

    def make(device):
        made.append(device)
        return Flaky("fake", "Fake", device)

    engine = RerunLive("fake-live", "Fake", make, EnergyDetector, device=lambda: "cuda")
    engine.load()  # the GPU has no room: loaded on the CPU instead
    assert made == ["cuda", "cpu"] and engine.device == "cpu" and engine.loaded
    engine.unload()
    engine.load()  # this time it loads, and fails in the middle of a phrase
    assert engine.device == "cuda"
    session = engine.open()
    feed(session, np.concatenate([sound(1.5), quiet(1.0)]))
    engine.step([session])
    assert engine.device == "cpu" and len(session.take_lines()) == 1
    assert made == ["cuda", "cpu", "cuda", "cpu"]


# --- live text from the registry's own model ---------------------------------------------------


def registry_of(*engines, cuda: bool = True, default: str | None = None, cpu: tuple = ()) -> Registry:
    def made(engine):
        def factory(device):
            engine.device = device  # the stand-in runs wherever the registry puts it
            return engine
        return factory

    specs = [ModelSpec(e.id, e.name, "for tests", "cpu" if e.id in cpu else "cuda", made(e)) for e in engines]
    return Registry(specs, default_id=default, cuda=cuda)


def test_live_text_comes_from_the_default_model_and_shares_its_loaded_engine():
    best, fast = FakeEngine("fake-best", "Fake best"), FakeEngine("fake-fast", "Fake fast")
    registry = registry_of(best, fast)
    engine = default_live(registry, detector=EnergyDetector)
    assert (engine.id, engine.name, engine.device, engine.loaded) == ("live-fake-best", "Fake best", "cuda", False)
    engine.load()
    assert engine.loaded and registry.is_loaded("fake-best")
    session = engine.open()
    feed(session, np.concatenate([sound(1.6), quiet(1.0)]))
    engine.step([session])
    (line,) = session.take_lines()
    assert line["t"] == "One two three."
    # It is the registry's one engine, the very one the job afterwards uses: nothing is loaded twice.
    assert registry.engine("fake-best") is best
    # A recording that runs on in silence keeps it from being unloaded as idle...
    registry._last_used -= 3600
    engine.step([session])
    registry.unload_if_idle(600)
    assert registry.is_loaded("fake-best")
    # ...and when the last recording has ended it stays, for the job that is queued.
    engine.unload()
    assert registry.is_loaded("fake-best") and not engine.loaded


def test_the_live_model_can_be_set_and_one_that_cannot_do_live_text_is_passed_over():
    best, fast = FakeEngine("fake-best", "Fake best"), FakeEngine("fake-fast", "Fake fast")
    wanted = ["fake-fast"]
    engine = default_live(registry_of(best, fast), wanted=lambda: wanted[0], detector=EnergyDetector)
    assert engine.name == "Fake fast" and engine.id == "live-fake-fast"
    engine.load()
    wanted[0] = None  # a change of mind takes effect with the next recording, not in the middle of one
    assert engine.name == "Fake fast"
    engine.unload()
    assert engine.name == "Fake best"
    wanted[0] = "no-such-model"
    assert engine.name == "Fake best"

    class WholeRecordingsOnly(Engine):  # as a model that runs in a process of its own is
        pass

    whole = WholeRecordingsOnly("whole", "Whole recordings", "cuda")
    engine = default_live(registry_of(whole, fast, default="whole"), wanted=lambda: "whole", detector=EnergyDetector)
    assert engine.model_id == "fake-fast"


def test_without_a_gpu_live_text_is_the_model_made_for_the_cpu():
    best, small = FakeEngine("fake-best", "Fake best"), FakeEngine("fake-cpu", "Fake for the CPU")
    with_gpu = default_live(registry_of(best, small, cpu=("fake-cpu",), default="fake-best"), detector=EnergyDetector)
    assert with_gpu.name == "Fake best"
    # The best model can't keep up with speech on a CPU, whatever is asked for.
    without = default_live(registry_of(best, small, cuda=False, cpu=("fake-cpu",), default="fake-best"), wanted=lambda: "fake-best", detector=EnergyDetector)
    assert (without.name, without.device) == ("Fake for the CPU", "cpu")


def test_live_text_waits_for_the_job_that_is_running():
    best = FakeEngine("fake-best", "Fake best")
    registry = registry_of(best)
    busy = [True]
    engine = default_live(registry, busy=lambda: busy[0], detector=EnergyDetector)
    loading = threading.Thread(target=engine.load, daemon=True)
    loading.start()
    time.sleep(0.5)
    assert not engine.loaded and not registry.is_loaded("fake-best")  # the job has the engine
    busy[0] = False
    loading.join(5)
    assert engine.loaded


def test_an_engine_asked_for_text_alone_gives_a_line_a_phrase():
    class TextOnly(FakeEngine):  # as Qwen3-ASR is: its word times need a second model, which live text leaves out
        asked: list[int] = []

        def transcribe_text(self, chunks):
            self.asked.append(len(chunks))
            return [f"  heard  {len(c) / SR:.1f} seconds " for c in chunks]

        def recognize(self, *args):
            raise AssertionError("the pass that times the words isn't for live text")

    engine = default_live(registry_of(TextOnly("fake-best", "Fake best")), detector=EnergyDetector)
    engine.load()
    session = engine.open(origin_ms=10_000)
    feed(session, np.concatenate([quiet(0.5), sound(2.0)]))
    engine.step([session])
    assert session.tail["t"].startswith("heard 2.") and 10_300 <= session.tail["s"] <= 10_500
    feed(session, quiet(1.0))
    engine.step([session])
    (line,) = session.take_lines()
    assert set(line) == {"s", "e", "t"} and line["t"].startswith("heard 2.") and "  " not in line["t"]
    assert 10_300 <= line["s"] <= 10_500 and 12_600 <= line["e"] <= 12_800  # the phrase, from its start to its end
    assert TextOnly.asked == [1, 1]


def test_qwen3_asr_writes_live_text_without_its_aligner(monkeypatch):
    """The real engine's own code for it, with the model itself stood in for: the text of each
    chunk comes back in order, in the batches the model takes, and the aligner is never asked."""
    from audiocool_desktop.engines.qwen3 import Qwen3Engine

    engine = Qwen3Engine("qwen3-asr-1.7b", "Qwen3-ASR 1.7B", "cpu")
    batches = []
    monkeypatch.setattr(engine, "load", lambda: None)
    monkeypatch.setattr(engine, "_transcribe_batch", lambda audios: batches.append([len(a) for a in audios]) or [f"{len(a) // SR} s of speech" for a in audios])
    monkeypatch.setattr(engine, "_align_batch", lambda *args: pytest.fail("live text has no use for the aligner"))
    chunks = [np.zeros(n * SR, np.float32) for n in (1, 3, 2)]
    assert engine.transcribe_text(chunks) == ["1 s of speech", "3 s of speech", "2 s of speech"]
    assert sorted(map(sorted, batches)) == [[SR], [2 * SR, 3 * SR]]  # two at a time on a CPU, longest first
    assert live.can_do_live(engine)
    assert live.read(engine, chunks, [0.0, 1.0, 4.0]) == [(None, "1 s of speech"), (None, "3 s of speech"), (None, "2 s of speech")]


# --- the detector a stream keeps ---------------------------------------------------------------


def test_a_streams_detector_hears_what_the_whole_file_detector_hears():
    """Fed a few windows at a time, two streams at once, each gets the probabilities the
    one-pass detector gives for its audio. Uses the bundled public-domain clip; no download."""
    pytest.importorskip("torch")
    pytest.importorskip("silero_vad")
    from audiocool_desktop import audio
    from conftest import DATA

    clip = audio.decode(DATA / "jfk.m4a")
    other = np.concatenate([np.zeros(SR, np.float32), clip[: len(clip) // 2]])
    expected, expected_other = vad.speech_probs(clip), vad.speech_probs(other)
    first, second = vad.StreamDetector(), vad.StreamDetector()
    got, got_other = [], []
    for i in range(0, len(clip) // WINDOW, 8):  # a quarter of a second at a time, turn about
        got.append(first.probabilities(clip[i * WINDOW:(i + 8) * WINDOW][: (len(clip) // WINDOW - i) * WINDOW].reshape(-1, WINDOW)))
        rows = other[i * WINDOW:(i + 8) * WINDOW]
        rows = rows[: len(rows) // WINDOW * WINDOW]
        if len(rows):
            got_other.append(second.probabilities(rows.reshape(-1, WINDOW)))
    got, got_other = np.concatenate(got), np.concatenate(got_other)
    np.testing.assert_allclose(got, expected[: len(got)], rtol=1e-4, atol=1e-5)
    np.testing.assert_allclose(got_other, expected_other[: len(got_other)], rtol=1e-4, atol=1e-5)
    assert np.count_nonzero(got > 0.5) > 150  # it is speech


def test_live_phrases_of_real_speech():
    """The real detector with the phone's phrase rules on the bundled clip: the speech is found,
    in phrases that leave none of it out."""
    pytest.importorskip("torch")
    pytest.importorskip("silero_vad")
    from audiocool_desktop import audio
    from conftest import DATA

    clip = audio.decode(DATA / "jfk.m4a")
    engine = RerunLive("fake-live", "Fake", lambda device: FakeEngine("fake", "Fake"), vad.StreamDetector)
    engine.load()
    session = engine.open()
    lines = []
    for i in range(0, len(clip), SR // 4):
        session.feed(clip[i:i + SR // 4])
        engine.step([session])
        lines += session.take_lines()
    session.finalize()
    engine.step([session])
    lines += session.take_lines()
    assert 1 <= len(lines) <= 8
    assert lines[0]["s"] < 1000 and lines[-1]["e"] > 9000  # from "And so, my fellow Americans" to "your country"
    spoken = sum(line["e"] - line["s"] for line in lines)
    assert spoken > 6000 and all(b["s"] >= a["e"] - 50 for a, b in zip(lines, lines[1:]))
