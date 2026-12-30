"""The optional hybrid engine (Cohere Transcribe 2.0 + SE-DiCoW + Nemotron 3 Diarization): its join,
its worker's protocol, and the engine and the app with a stand-in for the worker (no models, no GPU).

The tests marked "Review N" are for the findings of a review of the engine, by their numbers
there, and those marked "Review, a smaller point" for its smaller points; each fails without its
fix."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from audiocool_desktop import gpus
from audiocool_desktop.config import Config
from audiocool_desktop.engines import ModelSpec, Registry, default_specs, hybrid_spec
from audiocool_desktop.engines import hybrid, hybrid_join, hybrid_worker, vad
from audiocool_desktop.engines.base import SR, Cancelled
from audiocool_desktop.engines.hybrid import LIMITATIONS, MODEL_NAME, HybridEngine
from audiocool_desktop.engines.hybrid_join import (Joined, join, line_words, overlap_regions, pandemonium_rows, pandemonium_speakers,
                                                   same_word, segment_words, speaker_of)
from conftest import ENGINES_PAGE, ROOT, Env, list_items, wait_for
from test_summaries import make_ready, requests

FAKE = Path(__file__).parent / "fake_hybrid.py"
PANDEMONIUM = Path(__file__).parent / "fake_pandemonium.py"
WORKER = Path(hybrid_worker.__file__)
SID = "a1b2c3d4e5f6"


def close(got: list[tuple], want: list[tuple]) -> bool:
    """Lists of tuples equal, numbers to within a microsecond."""
    return len(got) == len(want) and all(len(a) == len(b) and all(x == y if isinstance(x, str) else abs(x - y) < 1e-6
                                                                  for x, y in zip(a, b)) for a, b in zip(got, want))


def probs_of(frames: int, active: dict[int, list[tuple[int, int]]], speakers: int = 2, level: float = 0.9) -> np.ndarray:
    """Speakers x frames probabilities: ``level`` in the frames given for each speaker, 0 elsewhere."""
    p = np.zeros((speakers, frames), dtype=np.float32)
    for k, runs in active.items():
        for a, b in runs:
            p[k, a:b] = level
    return p


# -- the join (hybrid_join.py): rule by rule ------------------------------------------------------

def test_rule_1_overlap_is_two_speakers_at_half_or_more_and_close_regions_are_one():
    # Two speakers over frames 100-150 and again 190-200 (0.4 s later: one region), and 300-310
    # (1 s after that: a region of its own); a third speaker's 0.49 doesn't count.
    p = probs_of(400, {0: [(0, 400)], 1: [(100, 150), (190, 200), (300, 310)]}, speakers=3)
    p[2, 50:60] = 0.49
    assert close(overlap_regions(p, 0.01), [(1.0, 2.0), (3.0, 3.1)])
    # Exactly 0.5 is speaking; a region is not widened.
    q = probs_of(100, {0: [(0, 100)], 1: [(20, 30)]}, level=0.5)
    assert close(overlap_regions(q, 0.01), [(0.2, 0.3)])
    # Regions further apart than 0.5 s stay apart.
    r = probs_of(300, {0: [(0, 300)], 1: [(0, 10), (61, 70)]})
    assert close(overlap_regions(r, 0.01), [(0.0, 0.1), (0.61, 0.7)])
    # Nobody, or one speaker, is no overlap.
    assert overlap_regions(np.zeros((0, 0), np.float32), 0.01) == [] and overlap_regions(p[:1], 0.01) == []


def test_rule_2_a_segment_touching_a_region_is_kept_whole_and_others_are_not():
    p = probs_of(1000, {0: [(0, 1000)], 1: [(200, 300)]})  # overlap 2.0-3.0 s
    segments = [(1, 2.9, 4.0, "touches by a little"), (0, 5.0, 6.0, "far from it"), (1, 3.0, 3.5, "starts at its end"),
                (0, 2.5, 2.5, "point"), (0, 1.0, 1.9, "")]
    joined = join(p, 0.01, segments, [])
    # Kept: the first (by 0.1 s), the zero-length one inside; not the one that only meets the
    # region's end, the one far away, or the one with no words.
    assert [(w[0], w[3]) for w in joined.words] == [("point", 0), ("touches", 1), ("by", 1), ("a", 1), ("little", 1)]
    assert joined.counts["seDicowSegmentsKept"] == 2 and joined.sources == "ddddd"


def test_segment_words_share_the_span_by_their_length_in_characters():
    assert segment_words(1.0, 2.0, "ab c") == [("ab", 1.0, 1.6), ("c", 1.6, 2.0)]
    assert segment_words(0.0, 1.0, "  ") == []
    assert segment_words(0.0, 1.0, "a b c")[1] == ("b", 0.333, 0.667)  # rounded to the millisecond


def test_rule_3_cohere_words_inside_a_kept_span_go_and_the_rest_get_the_likeliest_speaker():
    p = probs_of(1000, {0: [(0, 400)], 1: [(300, 1000)]})  # overlap 3.0-4.0 s
    p[0, 600:700], p[1, 600:700] = 0.8, 0.6  # and 6.0-7.0 s, where no segment is kept
    segments = [(1, 3.25, 3.75, "yes it is")]
    cohere = [("Before.", 1.0, 1.5), ("Mid", 3.25, 3.5), ("Edge", 3.5, 4.0), ("After", 3.75, 4.25), ("Later.", 8.0, 8.5),
              ("", 9.0, 9.25), ("Both", 6.25, 6.5)]
    joined = join(p, 0.01, segments, cohere)
    # "Mid" (its midpoint 3.375) and "Edge" (3.75, the span's very end) are inside the kept span
    # 3.25-3.75; "After"'s (4.0) isn't. Each kept word goes to the speaker whose probability is
    # highest on average over its frames: "After" to the second (half its frames are both's), and
    # "Both", in an overlap no segment was kept for, to the first (0.8 against 0.6).
    assert [(w[0], w[3]) for w in joined.words] == [("Before.", 0), ("yes", 1), ("it", 1), ("is", 1), ("After", 1),
                                                    ("Both", 0), ("Later.", 1)]
    assert joined.counts["cohereWordsDropped"] == 2 and joined.counts["cohereWords"] == 6


def test_speaker_of_takes_at_least_one_frame_and_stays_inside_the_recording():
    p = probs_of(100, {0: [(0, 50)], 1: [(50, 100)]})
    assert speaker_of(p, 0.01, 0.3, 0.3) == 0  # no length: its one frame
    assert speaker_of(p, 0.01, 2.0, 2.5) == 1  # past the end: the last frame
    assert speaker_of(p, 0.01, 0.45, 0.6) == 1  # 5 frames the first's, 10 the second's
    tie = probs_of(10, {0: [(0, 10)], 1: [(0, 10)]})
    assert speaker_of(tie, 0.01, 0.0, 0.05) == 0  # a tie goes to the speaker found first


def test_rule_4_words_in_the_order_they_start_and_nothing_else_changes():
    p = probs_of(500, {0: [(0, 500)], 1: [(100, 200)]})
    segments = [(1, 1.0, 2.0, "uh so we"), (0, 2.0, 2.0, "go")]
    cohere = [("Hello,", 0.25, 0.5), ("Then", 2.0, 2.5), ("World!", 2.5, 3.0), ("Ok?", 2.5, 2.75)]
    joined = join(p, 0.01, segments, cohere)
    # SE-DiCoW's words first where one of its words and one of Cohere's start together, each
    # model's in its own order where its words do; case, punctuation and hesitations as written.
    assert [w[0] for w in joined.words] == ["Hello,", "uh", "so", "we", "go", "Then", "World!", "Ok?"]
    assert joined.sources == "cddddccc"
    assert [w[1] for w in joined.words] == sorted(w[1] for w in joined.words)


def test_with_nobody_heard_every_word_is_one_speakers():
    joined = join(np.zeros((0, 0), np.float32), 0.0, [], [("Hi.", 0.0, 0.3)])
    assert joined.words == [("Hi.", 0.0, 0.3, 0)] and joined.regions == []


# -- rule 5: Pandemonium's speakers for Cohere's words ------------------------------------------------

def joined_of(words: list[tuple[tuple[str, float, float, int], str]]) -> Joined:
    """``join``'s result, made by hand: each word with what it is from ("d" SE-DiCoW, "c" Cohere)."""
    return Joined(words=[w for w, _ in words], regions=[], sources="".join(source for _, source in words), counts={"cohereWordsKept": 0})


#: Pandemonium's words for the rule-5 tests. Its speaker 7 talks in the first five seconds, where the
#: diarizer's speaker 0 does; its speaker 3 mostly after them, where the diarizer's 1 does.
HEARD = [("so", 1.0, 1.2, 7), ("we", 1.3, 1.5, 7), ("we", 1.8, 1.9, 3), ("yeah", 2.0, 2.2, 3), ("their", 3.0, 3.3, 7),
         ("right", 6.0, 6.3, 3), ("ok", 7.0, 7.2, 3), ("fine", 8.0, 8.2, 3)]


def test_rule_5_coheres_words_get_the_speaker_pandemonium_hears_saying_them():
    probs = probs_of(1000, {0: [(0, 500)], 1: [(500, 1000)]})
    assert pandemonium_rows(probs, 0.01, HEARD) == {7: 0, 3: 1}
    given = joined_of([
        (("so", 1.0, 1.2, 0), "c"),       # Pandemonium's "so" is its 7's, the diarizer's 0: as it was
        (("we", 1.4, 1.5, 1), "c"),       # two "we"s near it: the nearer, 7's, so 0
        (("yeah", 2.0, 2.2, 0), "d"),     # SE-DiCoW's: keeps its speaker, whatever Pandemonium hears
        (("Yeah,", 2.05, 2.25, 0), "c"),  # the same word, 3's: 1
        (("there", 3.0, 3.2, 1), "c"),    # no "there": the speaker whose words cover most of the window, 7's: 0
        (("Okay.", 7.0, 7.2, 0), "c"),    # "okay" read as "ok": 3's, 1
        (("alone", 9.0, 9.2, 0), "c"),    # no word of Pandemonium's within half a second: as it was
    ])
    got = pandemonium_speakers(given, probs, 0.01, HEARD)
    assert [w[3] for w in got.words] == [0, 0, 0, 1, 0, 1, 0]
    assert [w[:3] for w in got.words] == [w[:3] for w in given.words] and got.sources == given.sources
    assert {k: got.counts[k] for k in ("pandemoniumWords", "cohereWordsAskedPandemonium", "cohereWordsPandemoniumHeardNothing",
                                       "cohereWordsGivenPandemoniumSpeaker")} == {
        "pandemoniumWords": 8, "cohereWordsAskedPandemonium": 6, "cohereWordsPandemoniumHeardNothing": 1,
        "cohereWordsGivenPandemoniumSpeaker": 4}
    assert given.words[3][3] == 0  # (``join``'s own result is left as it was)
    assert (same_word("Okay."), same_word("don't,"), same_word("—")) == ("ok", "don't", "")


def test_rule_5_a_word_pandemonium_seems_to_say_for_a_minute_is_taken_to_end_3_s_after_it_starts():
    """Pandemonium's decoding now and then joins fragments said far apart into one "word" (in AMI's
    meetings one lasted 52 s): it would otherwise give its speaker to everything said meanwhile."""
    probs = probs_of(7100, {0: [(0, 7100)], 1: [(1000, 1300)]}, level=0.6)
    probs[1, 1000:1300] = 0.9
    heard = [("hello", 10.0, 70.0, 3)]
    assert pandemonium_rows(probs, 0.01, [("hello", 10.0, 13.0, 3)]) == {3: 1}
    got = pandemonium_speakers(joined_of([(("hi", 12.0, 12.4, 0), "c"), (("world", 30.0, 30.2, 0), "c")]), probs, 0.01, heard)
    assert [w[3] for w in got.words] == [1, 0] and got.counts["cohereWordsPandemoniumHeardNothing"] == 1


def test_rule_5_with_nothing_from_pandemonium_or_nobody_heard_changes_nothing():
    words = [(("Hello.", 1.0, 1.4, 0), "c")]
    for probs, heard in ((probs_of(500, {0: [(0, 500)]}), []), (np.zeros((0, 500), np.float32), HEARD),
                         (probs_of(500, {0: [(0, 500)], 1: [(0, 500)]}, level=0.6), [(" ", 1.0, 1.4, 1)])):
        got = pandemonium_speakers(joined_of(words), probs, 0.01, heard)
        assert got.words == [("Hello.", 1.0, 1.4, 0)] and got.counts["cohereWordsGivenPandemoniumSpeaker"] == 0


def test_line_words_take_the_aligners_times_or_share_the_line():
    timed = {"s": 1000, "e": 2000, "t": "a bb", "w": [0, 400], "we": [300, 900]}
    untimed = {"s": 0, "e": 1000, "t": "a bbb"}
    no_ends = {"s": 0, "e": 1000, "t": "x y", "w": [0, 500]}
    assert line_words([timed]) == [("a", 1.0, 1.3), ("bb", 1.4, 1.9)]
    assert close(line_words([untimed]), [("a", 0.0, 1 / 3), ("bbb", 1 / 3, 1.0)])
    assert line_words([no_ends]) == [("x", 0.0, 0.5), ("y", 0.5, 1.0)]


# -- the worker (hybrid_worker.py) ----------------------------------------------------------------

def test_every_model_file_is_pinned_by_revision_size_and_sha256():
    for key, (repo, revision, name, size, digest) in hybrid_worker.FILES.items():
        assert re.fullmatch(r"[0-9a-f]{40}", revision) and re.fullmatch(r"[0-9a-f]{64}", digest), key
        assert isinstance(size, int) and size > 0 and name == key.split("/", 1)[-1] or key == "diarizer"
    assert set(hybrid_worker.PARTS) == {"diarizer", "se-dicow", "cohere", "aligner"}
    assert sorted(k for keys in hybrid_worker.PARTS.values() for k in keys) == sorted(hybrid_worker.FILES)
    # The weights of each part, at the revisions the evaluation ran.
    weights = {key: pin[:3] for key, pin in hybrid_worker.FILES.items() if pin[2].endswith((".safetensors", ".nemo"))}
    assert weights == {
        "diarizer": ("nvidia/Nemotron-3-Diarization", "52a432672732425e4c19765b9fec9b5810e6f4ba", "Nemotron-3-Diarization.nemo"),
        "se-dicow/model.safetensors": ("BUT-FIT/SE-DiCoW", "470fce9ffff844dd53a27751cdf6c6df9efecb39", "model.safetensors"),
        "cohere/model.safetensors": ("CohereLabs/cohere-transcribe-2.0", "e317dfd3fbb332e2478a9d8f6672a5a73731ce6b", "model.safetensors"),
        "aligner/model.safetensors": ("Qwen/Qwen3-ForcedAligner-0.6B-hf", "c07281df297b9905d24a508279258cccf987a064", "model.safetensors"),
    }
    # The same diarizer file as Pandemonium's.
    from audiocool_desktop.engines import pandemonium_worker

    assert hybrid_worker.FILES["diarizer"] == pandemonium_worker.FILES["diarizer"]


def test_the_worker_imports_nothing_but_the_standard_library_until_it_runs():
    code = (f"import runpy, sys; m = runpy.run_path({str(WORKER)!r}); "
            "print(sorted(n for n in ('numpy', 'torch', 'transformers', 'huggingface_hub') if n in sys.modules))")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout.strip() == "[]", out.stderr


def run_worker(*args, env=None, timeout=60):
    return subprocess.run([sys.executable, "-I", str(WORKER), *map(str, args)], capture_output=True, text=True,
                          timeout=timeout, env={**os.environ, **(env or {})})


def test_the_worker_says_what_went_wrong_on_its_last_line_and_exits_1(tmp_path):
    (tmp_path / "x.wav").write_bytes(b"not audio at all")
    (tmp_path / "chunks.json").write_text(json.dumps({"chunks": [[0, 10]], "batches": [[0]]}))
    out = run_worker("--part", "cohere", "--audio", tmp_path / "x.wav", "--chunks", tmp_path / "chunks.json", "--out", tmp_path / "o.json")
    assert out.returncode == 1 and out.stderr.strip().splitlines()[-1] == "ERROR: x.wav is not a wav file"
    assert out.stdout == ""  # nothing a library printed could be taken for progress
    # Without what a part needs, it is told how to run it.
    assert run_worker("--part", "se-dicow", "--audio", tmp_path / "x.wav", "--out", tmp_path / "o.json").returncode == 2


def test_the_worker_checks_the_chunks_and_turns_it_is_given(tmp_path):
    with pytest.raises(hybrid_worker.Problem, match="chunks"):
        (tmp_path / "c.json").write_text(json.dumps({"chunks": [[0, 99]], "batches": [[0]]}))
        hybrid_worker.read_chunks(str(tmp_path / "c.json"), 50)  # past the end of the audio
    with pytest.raises(hybrid_worker.Problem, match="every chunk"):
        (tmp_path / "c.json").write_text(json.dumps({"chunks": [[0, 10], [10, 20]], "batches": [[1]]}))
        hybrid_worker.read_chunks(str(tmp_path / "c.json"), 50)
    (tmp_path / "t.json").write_text(json.dumps({"turns": [[0.5, 1.0, 0], [0.7, 2, 1]]}))
    assert hybrid_worker.read_turns(str(tmp_path / "t.json")) == [(0.5, 1.0, 0), (0.7, 2.0, 1)]
    with pytest.raises(hybrid_worker.Problem):
        (tmp_path / "t.json").write_text(json.dumps({"turns": [[0.5, 1.0]]}))
        hybrid_worker.read_turns(str(tmp_path / "t.json"))


def test_the_worker_reads_both_kinds_of_wav_and_nemos_segments(tmp_path):
    samples = (np.arange(1600, dtype=np.float32) / 1600) - 0.5
    hybrid.write_wav(tmp_path / "f.wav", samples)
    assert np.array_equal(hybrid_worker.read_wav(str(tmp_path / "f.wav")), samples)
    assert hybrid_worker.wav_seconds(str(tmp_path / "f.wav")) == 0.1
    import wave

    with wave.open(str(tmp_path / "i.wav"), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes((np.array([0, 16384, -32768], dtype="<i2")).tobytes())
    assert hybrid_worker.read_wav(str(tmp_path / "i.wav")).tolist() == [0.0, 0.5, -1.0]
    assert hybrid_worker.parse_segment("1.25 3.5 speaker_2") == (1.25, 3.5, 2)


def test_hydra_overrides_quote_any_path():
    assert hybrid_worker._quoted(Path("/tmp/a b/it's.jsonl.gz")) == "'/tmp/a b/it\\'s.jsonl.gz'"


def test_the_setup_script_and_the_worker_pin_the_same_code():
    setup = (ROOT / "tools" / "setup_hybrid.sh").read_text()
    url, size, digest = hybrid_worker.TS_ASR_WHISPER
    commit = re.search(r'^TSASR_COMMIT="([0-9a-f]{40})"$', setup, re.M).group(1)
    assert url == f"https://github.com/BUTSpeechFIT/TS-ASR-Whisper/archive/{commit}.tar.gz" and size > 1_000_000
    assert f'TSASR_SHA256="{digest}"' in setup
    for name, value in hybrid_worker.TS_ASR_WHISPER_FROM_BUT.items():
        key = "PATCH_SHA256" if name.endswith(".patch") else "DECODE_SHA256"
        assert f'{key}="{value}"' in setup and Path(name).name in setup
    from audiocool_desktop import model_volume

    assert f"Pandemonium/{model_volume.CODE_COMMIT}/benchmark/systems/dicow" in setup  # the commit Pandemonium's pins


# -- the worker run for real, with stand-ins for its libraries (stub_hybrid_worker.py) --------------

STUB = Path(__file__).parent / "stub_hybrid_worker.py"


@pytest.mark.parametrize("part", ["cohere", "se-dicow"])
def test_a_part_that_is_stopped_removes_what_it_made(tmp_path, monkeypatch, part):
    """A part is stopped (SIGTERM) when its job is cancelled or makes way for a recording. It then
    ends as an error would, and its temporary folder goes: SE-DiCoW's holds the meeting's speaker
    turns. Python's own end of SIGTERM runs no ``finally`` and no ``with``'s exit. (Review 2.)"""
    dummies, scratch, work = tmp_path / "dummies", tmp_path / "tmp", tmp_path / "work"
    for folder in (dummies, scratch, work):
        folder.mkdir()
    monkeypatch.setenv("STUB_DUMMIES", str(dummies))
    monkeypatch.setenv("TMPDIR", str(scratch))  # (the part's temporary folder is in the recording's: work)
    hybrid.write_wav(work / "audio.wav", np.zeros(4 * SR, np.float32))
    if part == "cohere":
        (work / "chunks.json").write_text(json.dumps({"chunks": [[0, 4 * SR]], "batches": [[0]]}))
        args = ["--audio", work / "audio.wav", "--chunks", work / "chunks.json", "--out", work / "cohere.json"]
    else:
        (work / "diarizer.json").write_text(json.dumps({"turns": [[0.5, 2.0, 0], [1.0, 3.0, 1]]}))
        args = ["--audio", work / "audio.wav", "--turns", work / "diarizer.json", "--out", work / "se-dicow.json"]
    phases = []
    with pytest.raises(Cancelled):
        HybridEngine(sys.executable, sys.executable, sys.executable, STUB, device="cpu")._run(
            part, args, work / f"{part}.log", lambda f, phase=None: phases.append(phase), lambda: "stub: never done" in phases)
    assert "stub: never done" in phases, (work / f"{part}.log").read_text()
    left = sorted(p.name for p in work.iterdir() if p.name.startswith("audiocool-"))
    assert left == [] and list(scratch.iterdir()) == [], f"the stopped {part} left {left}"
    if part == "se-dicow":  # (every speaker's words decoded together: Review, a smaller point)
        assert "Transcribing 2 speakers at once" in phases


#: Runs the real worker's Cohere part with the real huggingface_hub, a model cache of dummy files
#: at the pinned revisions and every connection refused; its "transformers" says whether
#: huggingface_hub is offline as the model is loaded. Arguments: the worker's folder, where to
#: write what was found, "there" or "missing" (the model's weights aren't in the cache), and then
#: the worker's own.
OFFLINE_RUN = r"""
import hashlib, json, os, socket, sys, types
sys.path.insert(0, sys.argv[1])
import hybrid_worker as w
tried, offline = [], []

def refuse(self, address, *args):
    tried.append(repr(address))
    raise OSError("no network in this test")

socket.socket.connect = socket.socket.connect_ex = refuse
digest = hashlib.sha256(b"x").hexdigest()
for key in w.PARTS["cohere"]:
    repo, revision, name, _, _ = w.FILES[key]
    w.FILES[key] = (repo, revision, name, 1, digest)
    if sys.argv[3] == "missing" and name == "model.safetensors":
        continue
    snapshot = os.path.join(os.environ["HF_HUB_CACHE"], "models--" + repo.replace("/", "--"), "snapshots", revision)
    os.makedirs(snapshot, exist_ok=True)
    with open(os.path.join(snapshot, name), "wb") as f:
        f.write(b"x")
torch = types.ModuleType("torch")
torch.__version__, torch.bfloat16 = "0+stub", "bfloat16"
torch.OutOfMemoryError = type("OutOfMemoryError", (RuntimeError,), {})
torch.cuda = types.SimpleNamespace(is_available=lambda: True, get_device_name=lambda *a: "Stub GPU",
                                   mem_get_info=lambda *a: (8 << 30, 24 << 30))

def load(*args, **kwargs):
    import huggingface_hub.constants
    offline.append(huggingface_hub.constants.HF_HUB_OFFLINE)
    raise RuntimeError("loaded no further")

transformers = types.ModuleType("transformers")
transformers.AutoProcessor = transformers.AutoModelForSpeechSeq2Seq = types.SimpleNamespace(from_pretrained=load)
utils = types.ModuleType("transformers.utils")
utils.logging = types.SimpleNamespace(disable_progress_bar=lambda: None)
transformers.utils = utils
sys.modules.update({"torch": torch, "transformers": transformers, "transformers.utils": utils})
status = w.main(sys.argv[4:])
with open(sys.argv[2], "w") as f:
    json.dump({"status": status, "tried": tried, "offline": offline}, f)
"""


@pytest.mark.parametrize("cache", ["there", "missing"])
def test_a_part_reaches_nothing_on_the_network(tmp_path, cache):
    """A part, which has the meeting's audio, loads only what is in the model cache: what it
    imports is told it is offline before huggingface_hub is imported, which reads that once, as it
    is imported (and Transformers asks it). With the model's files in the cache it is offline as it
    loads them; with one missing it says how to get it, and asks the network for nothing.
    (Review 4: it was told after huggingface_hub had been imported, and a missing file was
    downloaded.)"""
    hybrid.write_wav(tmp_path / "audio.wav", np.zeros(SR, np.float32))
    (tmp_path / "chunks.json").write_text(json.dumps({"chunks": [[0, SR]], "batches": [[0]]}))
    closed = "http://127.0.0.1:9"  # (were a connection let through, nothing listens there)
    env = {k: v for k, v in os.environ.items() if k not in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_TOKEN")}
    env.update(HF_HUB_CACHE=str(tmp_path / "hub"), HF_TOKEN_PATH=str(tmp_path / "no-token"), HF_ENDPOINT=closed,
               HTTPS_PROXY=closed, HTTP_PROXY=closed, https_proxy=closed, http_proxy=closed, NO_PROXY="", no_proxy="",
               TMPDIR=str(tmp_path))
    out = subprocess.run([sys.executable, "-I", "-c", OFFLINE_RUN, str(WORKER.parent), str(tmp_path / "found.json"), cache,
                          "--part", "cohere", "--audio", str(tmp_path / "audio.wav"), "--chunks", str(tmp_path / "chunks.json"),
                          "--out", str(tmp_path / "cohere.json")], capture_output=True, text=True, timeout=120, env=env)
    assert (tmp_path / "found.json").exists(), out.stderr[-3000:]
    found = json.loads((tmp_path / "found.json").read_text())
    said = out.stderr.strip().splitlines()[-1]
    assert found["status"] == 1 and found["tried"] == [], (found, out.stderr[-3000:])
    if cache == "there":
        assert found["offline"] == [True] and said == "ERROR: RuntimeError: loaded no further"
    else:
        assert found["offline"] == [] and said == (
            f"ERROR: Cohere Transcribe 2.0 isn't downloaded: the model cache ({tmp_path / 'hub'}) lacks model.safetensors "
            "of CohereLabs/cohere-transcribe-2.0 at the revision it was tested with. tools/setup_hybrid.sh downloads the models.")


# -- the engine, with the stand-in worker ---------------------------------------------------------

#: Where the stand-in's Cohere words are said (fake_hybrid.py's COHERE_WORDS).
COHERE_WORDS = [("So", 0.40, 0.56), ("the", 0.64, 0.72), ("kestrel", 0.80, 1.20), ("launch", 1.28, 1.60), ("moved", 1.68, 1.92),
                ("to", 2.00, 2.08), ("Friday.", 2.16, 2.64), ("Friday", 3.44, 3.84), ("works", 3.92, 4.16), ("for", 4.24, 4.32),
                ("me.", 4.40, 4.56), ("Good.", 6.40, 6.64)]


def aligned(texts: list[str]) -> list[list[dict]]:
    """What the forced aligner would say of each chunk's text (the chunk starts at 0 s): its words where they are said."""
    out = []
    for text in texts:
        at, times = 0, []
        for word in text.split():
            at = next(i for i in range(at, len(COHERE_WORDS)) if COHERE_WORDS[i][0] == word)
            times.append({"text": word, "start_time": COHERE_WORDS[at][1], "end_time": COHERE_WORDS[at][2]})
            at += 1
        out.append(times)
    return out


@pytest.fixture
def stand_ins(monkeypatch, tmp_path):
    """No speech detector and no aligner in this process: all of the recording is one stretch of
    speech, and the stand-in aligner says where the stand-in's words are. "loads" has, for each time
    the aligner was loaded, the parts the worker had run by then."""
    for name in ("FAKE_HYBRID", "AUDIOCOOL_NEMOTRON_PYTHON", "AUDIOCOOL_SE_DICOW_PYTHON", "AUDIOCOOL_COHERE_PYTHON"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FAKE_HYBRID_LOG", str(tmp_path / "worker-runs.txt"))
    monkeypatch.setattr(vad, "speech_segments", lambda samples, **kwargs: [(0, len(samples))])
    loads = []

    def load_aligner(self):
        loads.append(runs({"runs": tmp_path / "worker-runs.txt"}))
        self.dtype, self.aligner = None, True

    monkeypatch.setattr(hybrid._CohereLines, "load_aligner", load_aligner)
    monkeypatch.setattr(hybrid._CohereLines, "_align_batch", lambda self, audios, texts: aligned(texts))
    return {"runs": tmp_path / "worker-runs.txt", "loads": loads}


def engine(python=sys.executable) -> HybridEngine:
    return HybridEngine(python, python, python, FAKE, device="cpu")


def runs(stand_ins) -> list[str]:
    return [line.split()[0] for line in stand_ins["runs"].read_text().splitlines()] if stand_ins["runs"].exists() else []


def test_the_engine_joins_the_three_parts_speaker_by_speaker(stand_ins):
    seen = []
    result = engine().transcribe_array(np.zeros(8 * SR, dtype=np.float32), lambda f, phase=None: seen.append((f, phase)))
    # Cohere's lines, but where both speak (1.2-1.5 s) SE-DiCoW's words for both, kept whole: its
    # whole first segment (0.4-2.64 s) and "yeah". Cohere's seven words inside that span are dropped.
    assert [(line["t"], voice) for line, voice in zip(result.segments, result.line_voices)] == [
        ("so the kestrel launch moved to friday", 0), ("yeah", 1), ("Friday works for me.", 1), ("Good.", 0)]
    assert result.segments[1]["s"] == 1200 and result.segments[2]["w"] == [0, 480, 800, 960]
    assert runs(stand_ins) == ["diarize", "se-dicow", "cohere"]
    # The aligner is loaded once Cohere's worker has ended, so the two never share the GPU.
    assert stand_ins["loads"] == [["diarize", "se-dicow", "cohere"]]
    # The diarizer's turns in the voices the lines have, and where two people speak at once.
    assert result.turns == [[400, 2700, 0], [1200, 1500, 1], [3400, 4600, 1], [6400, 6700, 0]]
    assert result.overlaps == [[1200, 1500, [0, 1]]]
    assert result.engine_info["speakersFound"] == 2 and result.engine_info["wordsFromSeDicow"] == 8
    assert result.quality["hybrid"]["cohereWordsDropped"] == 7 and result.quality["detector"]["name"]
    assert [f for f, _ in seen] == sorted(f for f, _ in seen) and seen[-1][0] == 1.0
    assert "Timing the words" in {phase for _, phase in seen}


def test_without_two_people_at_once_se_dicow_isnt_run(stand_ins, monkeypatch, tmp_path):
    # A stand-in whose diarizer hears only one speaker at a time.
    lone = tmp_path / "lone.py"
    lone.write_text(FAKE.read_text().replace("TURNS = [[0.4, 2.7, 0], [1.2, 1.5, 1],", "TURNS = [[0.4, 1.1, 0], [1.2, 1.5, 1],"))
    result = HybridEngine(sys.executable, sys.executable, sys.executable, lone, device="cpu").transcribe_array(np.zeros(8 * SR, np.float32))
    assert runs(stand_ins) == ["diarize", "cohere"] and result.overlaps == []
    assert [line["t"] for line in result.segments][-2:] == ["Friday works for me.", "Good."]


def with_pandemonium(worker: Path = PANDEMONIUM) -> HybridEngine:
    return HybridEngine(sys.executable, sys.executable, sys.executable, FAKE, device="cpu",
                        pandemonium_python=sys.executable, pandemonium_worker=worker)


@pytest.fixture
def pandemonium_runs(stand_ins, monkeypatch):
    """The stand-in Pandemonium, which adds its line to the stand-in worker's (its process id, then
    the recording's length in seconds), so the two say in what order they ran."""
    monkeypatch.delenv("FAKE_PANDEMONIUM", raising=False)
    monkeypatch.setenv("FAKE_PANDEMONIUM_LOG", str(stand_ins["runs"]))
    return stand_ins


def test_rule_5_where_pandemonium_is_set_up_the_hybrid_runs_it_last_for_who_spoke_coheres_words(pandemonium_runs, tmp_path):
    # A stand-in Pandemonium that hears the last "good" from its speaker 2, the diarizer's second;
    # the diarizer finds the first more likely there, and the first four rules give it the first.
    other = tmp_path / "pandemonium.py"
    other.write_text(PANDEMONIUM.read_text().replace('["good", 6.40, 6.64, 1]', '["good", 6.40, 6.64, 2]'))
    seen = []
    result = with_pandemonium(other).transcribe_array(np.zeros(8 * SR, dtype=np.float32), lambda f, phase=None: seen.append((f, phase)))
    assert [(line["t"], voice) for line, voice in zip(result.segments, result.line_voices)] == [
        ("so the kestrel launch moved to friday", 0), ("yeah", 1), ("Friday works for me.", 1), ("Good.", 1)]
    ran = [line.split() for line in pandemonium_runs["runs"].read_text().splitlines()]
    assert [line[0] for line in ran[:3]] == ["diarize", "se-dicow", "cohere"] and ran[3][1] == "8.00" and len(ran) == 4
    assert pandemonium_runs["loads"] == [["diarize", "se-dicow", "cohere"]]  # the aligner, before Pandemonium
    assert result.engine_info["wordsGivenPandemoniumSpeaker"] == 1 and result.engine_info["pandemonium"]["gpu"] == "Stand-in GPU"
    assert result.quality["hybrid"]["cohereWordsAskedPandemonium"] == 5 and result.timings["pandemonium"] >= 0
    assert [f for f, _ in seen] == sorted(f for f, _ in seen) and seen[-1][0] == 1.0
    # Where it hears what the diarizer does, nothing changes.
    same = with_pandemonium().transcribe_array(np.zeros(8 * SR, dtype=np.float32))
    assert [line["t"] for line in same.segments][-1] == "Good." and same.line_voices[-1] == 0
    assert same.engine_info["wordsGivenPandemoniumSpeaker"] == 0


@pytest.mark.parametrize("mode", ["fail", "crash", "garbage"])
def test_rule_5_if_pandemonium_fails_the_transcript_is_made_without_it_and_says_why(pandemonium_runs, monkeypatch, mode):
    monkeypatch.setenv("FAKE_PANDEMONIUM", mode)
    result = with_pandemonium().transcribe_array(np.zeros(8 * SR, dtype=np.float32))
    assert [(line["t"], voice) for line, voice in zip(result.segments, result.line_voices)] == [
        ("so the kestrel launch moved to friday", 0), ("yeah", 1), ("Friday works for me.", 1), ("Good.", 0)]
    said = result.engine_info["pandemoniumError"]
    assert said.startswith(f"{MODEL_NAME} ") and {"fail": "The GPU ran out of memory", "crash": "Segmentation fault",
                                                  "garbage": "can't be read"}[mode] in said
    assert "wordsGivenPandemoniumSpeaker" not in result.engine_info and "pandemonium" not in result.engine_info


def test_rule_5_cancelling_while_pandemonium_runs_cancels_the_job(pandemonium_runs, monkeypatch):
    monkeypatch.setenv("FAKE_PANDEMONIUM", "slow")
    going = threading.Event()
    with pytest.raises(Cancelled):
        with_pandemonium().transcribe_array(np.zeros(8 * SR, np.float32), lambda f, phase=None: phase == "Loading Pandemonium" and going.set(),
                                            going.is_set)
    pid = int(pandemonium_runs["runs"].read_text().splitlines()[-1].split()[0])
    with pytest.raises(OSError):
        os.kill(pid, 0)  # Pandemonium's worker is gone


@pytest.mark.parametrize("mode, said", [
    ("se-dicow:oom", "Cohere Transcribe 2.0 + SE-DiCoW + Nemotron 3 Diarization failed: The GPU ran out of memory in SE-DiCoW"),
    ("cohere:fail", "failed: Segmentation fault"),
    ("diarize:bad", "gave a result that can't be read"),
    ("se-dicow:bad", "gave a result that can't be read (a segment isn't [speaker, start, end, text])"),
])
def test_a_part_that_fails_fails_the_job_with_its_reason(stand_ins, monkeypatch, mode, said):
    monkeypatch.setenv("FAKE_HYBRID", mode)
    with pytest.raises(RuntimeError, match=re.escape(said)):
        engine().transcribe_array(np.zeros(8 * SR, dtype=np.float32))


def test_an_environment_that_isnt_there_is_named(stand_ins, tmp_path):
    with pytest.raises(RuntimeError, match=r"couldn't start Nemotron 3 Diarization \(.*nowhere/python"):
        engine(str(tmp_path / "nowhere" / "python")).transcribe_array(np.zeros(8 * SR, dtype=np.float32))


def test_cancelling_stops_the_part_that_is_running(stand_ins, monkeypatch):
    monkeypatch.setenv("FAKE_HYBRID", "se-dicow:hang")
    stop = threading.Event()
    threading.Timer(1.5, stop.set).start()
    t = time.monotonic()
    with pytest.raises(Cancelled):
        engine().transcribe_array(np.zeros(8 * SR, dtype=np.float32), cancelled=stop.is_set)
    assert time.monotonic() - t < 15
    pid = int(stand_ins["runs"].read_text().splitlines()[-1].split()[1])
    with pytest.raises(OSError):
        os.kill(pid, 0)  # the worker is gone


def test_a_part_that_has_to_be_killed_leaves_nothing_of_the_meeting_behind(stand_ins, monkeypatch, tmp_path):
    """One deaf to SIGTERM is killed STOP_S later, and can't remove what it made: its temporary
    folder is in the recording's (TMPDIR), which goes when the recording is done. (Review 2.)"""
    scratch = tmp_path / "tmp"
    scratch.mkdir()
    monkeypatch.setenv("TMPDIR", str(scratch))  # where a part's temporary files went before
    monkeypatch.setattr(hybrid, "STOP_S", 0.5)
    monkeypatch.setenv("FAKE_HYBRID", "se-dicow:stubborn")
    made = threading.Event()
    with pytest.raises(Cancelled):
        engine().transcribe_array(np.zeros(8 * SR, np.float32), lambda f, phase=None: phase == "stubborn" and made.set(), made.is_set)
    lines = [line.split() for line in stand_ins["runs"].read_text().splitlines()]
    assert [line[0] for line in lines] == ["diarize", "se-dicow"]
    folder = Path(lines[-1][3])
    assert folder.name.startswith("audiocool-hybrid-") and not folder.exists() and list(scratch.iterdir()) == []
    with pytest.raises(OSError):
        os.kill(int(lines[-1][1]), 0)  # killed


def test_a_part_that_runs_on_past_its_time_is_stopped_and_the_job_fails(stand_ins, monkeypatch):
    """One that hangs (in a GPU driver that no longer answers, say) would hold the job, and the
    jobs after it, until somebody cancelled it. Each part has as long as the recording lasts and
    PART_LIMIT_S more. (Review, a smaller point.)"""
    assert HybridEngine._limit(range(3600 * SR)) == 4200 == hybrid.PART_LIMIT_S + 3600
    monkeypatch.setattr(hybrid, "PART_LIMIT_S", 0.5)
    monkeypatch.setenv("FAKE_HYBRID", "diarize:hang")
    t = time.monotonic()
    with pytest.raises(RuntimeError, match=r"failed: Nemotron 3 Diarization was stopped after \d+ minutes, as long as the "
                                           r"recording and \d+ minutes more, as it seemed to have hung"):
        engine().transcribe_array(np.zeros(SR, dtype=np.float32), cancelled=lambda: time.monotonic() - t > 30)
    assert time.monotonic() - t < 15
    with pytest.raises(OSError):
        os.kill(int(stand_ins["runs"].read_text().split()[1]), 0)  # the worker is gone


def test_a_recording_too_long_for_a_wav_file_is_refused_in_the_engines_name(stand_ins):
    """(The wav file is Pandemonium's, and so was the name. Review, a smaller point.)"""
    endless = np.lib.stride_tricks.as_strided(np.zeros(1, np.float32), shape=(0xFFFF_FF00 // 4 + 1,), strides=(0,))
    with pytest.raises(RuntimeError, match=re.escape(f"The recording is too long for {MODEL_NAME} (over 18 hours)")):
        engine().transcribe_array(endless)
    assert runs(stand_ins) == []


def test_a_short_recording_runs_nothing(stand_ins):
    result = engine().transcribe_array(np.zeros(SR // 4, dtype=np.float32))
    assert result.segments == [] and runs(stand_ins) == []
    assert engine().turns_array(np.zeros(SR // 4, dtype=np.float32)).turns == [] and runs(stand_ins) == []


def test_its_turns_alone_take_only_the_diarizer(stand_ins):
    result = engine().turns_array(np.zeros(8 * SR, dtype=np.float32))
    assert runs(stand_ins) == ["diarize"] and stand_ins["loads"] == []
    assert result.segments == [] and result.line_voices is None
    assert result.turns == [[400, 2700, 0], [1200, 1500, 1], [3400, 4600, 1], [6400, 6700, 0]]
    assert result.overlaps == [[1200, 1500, [0, 1]]] and result.engine_info["speakersFound"] == 2


# -- offered, set up, said --------------------------------------------------------------------------

def test_on_offer_only_with_all_three_pythons_and_before_pandemonium(tmp_path, caplog):
    py = tmp_path / "python"
    py.write_text("")
    both = default_specs(pandemonium_python=str(py), hybrid_pythons=(str(py), str(py), str(py)))
    ids = [s.id for s in both]
    assert ids.index("hybrid") < ids.index("pandemonium")
    assert Registry(both, cuda=True).speaker_model == "hybrid"
    spec = next(s for s in both if s.id == "hybrid")
    assert (spec.gpu_only, spec.speakers, spec.gpu_mib, spec.repos) == (True, True, hybrid.GPU_MIB, ())
    # With Pandemonium there too, the hybrid runs it for who spoke Cohere's words, and says so in its name.
    assert spec.limitations == LIMITATIONS and spec.name == f"{MODEL_NAME} + Pandemonium"
    made = spec.factory("cpu")
    assert made.pythons["pandemonium"] == str(py) and made.name == spec.name
    alone = next(s for s in default_specs(hybrid_pythons=(str(py), str(py), str(py))) if s.id == "hybrid")
    assert alone.name == MODEL_NAME and "pandemonium" not in alone.factory("cpu").pythons
    gone = default_specs(pandemonium_python=str(tmp_path / "gone"), hybrid_pythons=(str(py), str(py), str(py)))
    assert [s.name for s in gone if s.id == "hybrid"] == [MODEL_NAME] and "pandemonium" not in [s.id for s in gone]
    missing = default_specs(hybrid_pythons=(str(py), str(tmp_path / "gone"), None))
    assert "hybrid" not in [s.id for s in missing]
    assert "seDicowPython" in caplog.text and "coherePython (not set)" in caplog.text
    assert "hybrid" not in [s.id for s in default_specs(hybrid_pythons=(None, None, None))]


def test_config_names_the_three_pythons(tmp_path, monkeypatch):
    for name in ("AUDIOCOOL_NEMOTRON_PYTHON", "AUDIOCOOL_SE_DICOW_PYTHON", "AUDIOCOOL_COHERE_PYTHON"):
        monkeypatch.delenv(name, raising=False)
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.json").write_text(json.dumps({"nemotronPython": " ~/n/bin/python ", "seDicowPython": "/s/bin/python"}))
    config = Config(home)
    assert config.hybrid_pythons == (os.path.expanduser("~/n/bin/python"), "/s/bin/python", None)
    monkeypatch.setenv("AUDIOCOOL_COHERE_PYTHON", "/c/bin/python")
    monkeypatch.setenv("AUDIOCOOL_SE_DICOW_PYTHON", "/other/bin/python")
    assert Config(home).hybrid_pythons == (os.path.expanduser("~/n/bin/python"), "/other/bin/python", "/c/bin/python")


def test_the_engines_page_gives_the_same_limitations():
    # docs/desktop/engines.md, "The hybrid's limitations": each word for word, an item of its own.
    items = list_items(ENGINES_PAGE)
    for limitation in LIMITATIONS:
        assert " ".join(limitation.split()) in items, limitation


# -- in the app ---------------------------------------------------------------------------------------

@pytest.fixture
def env(tmp_path, monkeypatch, stand_ins):
    """An app whose models are the two fake ones and the hybrid, run by the stand-in worker."""
    e = Env(tmp_path, cuda=True)
    fakes = [ModelSpec(x.id, x.name, f"{x.name} for tests", "cuda", (lambda dev, x=x: x)) for x in e.engines]
    spec = hybrid_spec(sys.executable, sys.executable, sys.executable, FAKE)
    spec.factory = lambda dev, f=spec.factory: f("cpu")  # the aligner stand-in runs anywhere
    e.app.registry = e.registry = Registry(fakes + [spec], cuda=True)
    e.config.update(autoTellVoices=False)
    e.stand_ins = stand_ins
    yield e
    e.close()


def transcribe(env, model="hybrid", sid=SID, seconds=8.0):
    if env.app.library.get(sid) is None:
        env.sync_with_audio(sid, seconds=seconds)
    r = env.client.post(f"/api/v1/sessions/{sid}/transcribe", headers=env.auth, json={"model": model})
    assert r.status_code == 202, r.text
    env.wait_jobs()
    return env.app.jobs.for_session(sid)[-1]


def sidecar(env) -> dict:
    return json.loads((env.app.library.get(SID).folder / "audiocool-desktop.json").read_text())


def test_its_transcript_says_who_spoke_and_its_turns_are_kept_with_the_overlaps(env):
    job = transcribe(env)
    assert job["status"] == "done", job
    detail = env.ui("GET", f"/sessions/{SID}").json()
    rec = detail["session"]["recordings"][0]
    assert [seg["t"] for seg in rec["transcript"]] == ["so the kestrel launch moved to friday", "yeah", "Friday works for me.", "Good."]
    assert detail["speakers"] == {"r1": [1000, 1001, 1001, 1000]}
    owned = sidecar(env)["transcripts"]["r1"]
    assert owned["model"] == "hybrid" and owned["limitations"] == list(LIMITATIONS) and owned["engineInfo"]["speakersFound"] == 2
    kept = sidecar(env)["turns"]["r1"]
    assert (kept["model"], kept["modelName"], kept["voices"]) == ("hybrid", MODEL_NAME, 2)
    assert kept["turns"] == [[400, 2700, 0], [1200, 1500, 1], [3400, 4600, 1], [6400, 6700, 0]]
    assert kept["overlaps"] == [[1200, 1500, [0, 1]]]
    # Its own speakers, so it is not offered for another run of turns alone on this recording.
    assert detail["who"]["tellVoices"]["recordings"]["r1"]["possible"] is False


def test_another_models_words_get_the_diarizers_turns(env):
    env.config.update(autoTellVoices=True)
    transcribe(env, "fake-fast")
    jobs = env.app.jobs.for_session(SID)
    assert [(j["kind"], j["model"], j["status"]) for j in jobs] == [("transcribe", "fake-fast", "done"), ("speakers", "hybrid", "done")]
    # Only the diarizer is run for them: no words are needed of it.
    assert runs(env.stand_ins) == ["diarize"]
    kept = sidecar(env)["turns"]["r1"]
    assert kept["turns"] == [[400, 2700, 0], [1200, 1500, 1], [3400, 4600, 1], [6400, 6700, 0]]
    assert kept["overlaps"] == [[1200, 1500, [0, 1]]] and kept["voices"] == 2
    rec = env.ui("GET", f"/sessions/{SID}").json()["session"]["recordings"][0]
    assert rec["speakersFrom"] == "hybrid"


def test_turns_alone_where_the_diarizer_hears_nobody_leave_no_speakers(env, tmp_path):
    silent = tmp_path / "silent.py"
    silent.write_text(FAKE.read_text().replace("TURNS = [[0.4, 2.7, 0], [1.2, 1.5, 1], [3.4, 4.6, 1], [6.4, 6.7, 0]]", "TURNS = []"))
    spec = hybrid_spec(sys.executable, sys.executable, sys.executable, silent)
    spec.factory = lambda dev, f=spec.factory: f("cpu")
    env.app.registry = env.registry = Registry([s for s in env.registry.specs.values() if s.id != "hybrid"] + [spec], cuda=True)
    env.config.update(autoTellVoices=True)
    transcribe(env, "fake-fast")
    job = env.app.jobs.for_session(SID)[-1]
    assert (job["kind"], job["status"], job["info"]) == ("speakers", "done", "No speech was found, so no speakers.")
    assert runs(env.stand_ins) == ["diarize"] and "r1" not in sidecar(env).get("turns", {})


def quiet_worker(tmp_path) -> Path:
    """A stand-in that hears nobody, as the real worker writes it then: no turns, no speakers."""
    quiet = tmp_path / "quiet.py"
    quiet.write_text(FAKE.read_text()
                     .replace("TURNS = [[0.4, 2.7, 0], [1.2, 1.5, 1], [3.4, 4.6, 1], [6.4, 6.7, 0]]", "TURNS = []")
                     .replace("probs = np.zeros((2, FRAMES), dtype=np.float32)", "probs = np.zeros((0, FRAMES), dtype=np.float32)")
                     .replace('"speakers": 2, "frameSeconds"', '"speakers": 0, "frameSeconds"'))
    return quiet


def test_where_the_diarizer_hears_nobody_a_transcription_keeps_no_turns_as_a_run_for_them_alone_does(env, tmp_path):
    """Both keep none of the diarizer's turns then, and forget those the recording had: every line
    is one voice's. (Review 5: the transcription kept turns of nobody, {"turns": [], "voices": 1},
    where a run for the turns alone keeps none, as the test above has it.)"""
    assert transcribe(env)["status"] == "done" and "r1" in sidecar(env)["turns"]  # two people heard, at first
    spec = hybrid_spec(sys.executable, sys.executable, sys.executable, quiet_worker(tmp_path))
    spec.factory = lambda dev, f=spec.factory: f("cpu")
    env.app.registry = env.registry = Registry([s for s in env.registry.specs.values() if s.id != "hybrid"] + [spec], cuda=True)
    job = transcribe(env)
    assert job["status"] == "done", job
    assert "r1" not in sidecar(env).get("turns", {})
    detail = env.ui("GET", f"/sessions/{SID}").json()
    assert [line["t"] for line in detail["session"]["recordings"][0]["transcript"]] == [
        "So the kestrel launch moved to Friday. Friday works for me.", "Good."]
    assert len(set(detail["speakers"]["r1"])) == 1


# -- in the app, on a server that waits for room on its GPUs ------------------------------------------

@pytest.fixture
def waiting(env, monkeypatch):
    """The app set to wait for room on its GPUs (gpus.WAIT_FOR_ROOM), with one GPU of 24 GB, of
    which ``env.free(the parts run so far)`` MiB are free (20 GB unless a test says otherwise). The
    hybrid is given that GPU, as the registry places it. nvidia-smi is asked a hundred times a
    second, and room that has come free is taken at once."""
    monkeypatch.setattr(gpus, "EVERY_S", 0.01)
    monkeypatch.setattr(gpus, "SETTLE_S", (0.01, 0.02))
    env.free = lambda ran: 20 * 1024

    def nvidia_smi():
        return [gpus.Gpu(0, 0, "GPU-0", env.free(runs(env.stand_ins)), 24 * 1024)]

    others = [spec for spec in env.registry.specs.values() if spec.id != "hybrid"]
    spec = hybrid_spec(sys.executable, sys.executable, sys.executable, FAKE)
    env.app.registry = env.registry = Registry(others + [spec], cuda=True, nvidia_smi=nvidia_smi, wait_for_room=True)
    return env


def start(env, model: str = "hybrid") -> str:
    """Asks for the recording's transcription by ``model``; its job's id."""
    if env.app.library.get(SID) is None:
        env.sync_with_audio(SID, seconds=8.0)
    r = env.client.post(f"/api/v1/sessions/{SID}/transcribe", headers=env.auth, json={"model": model})
    assert r.status_code == 202, r.text
    return r.json()["jobs"][0]["id"]


@pytest.mark.parametrize("after, need", [("diarize", 7.5), ("se-dicow", 7.5), ("cohere", 12.0)])
def test_each_part_waits_for_room_on_the_gpu_before_it_is_loaded(waiting, after, need):
    """Each part lets go of the GPU as it ends, and another program (or the summary model, for a
    phone's reply) may take the GPU before the next part is loaded: SE-DiCoW, Cohere and the
    aligner each wait, the job saying so, until the GPU has room for them, and then go on.
    (Review 1: the GPU was looked at for the diarizer alone, and the parts after it were loaded
    on it minutes later, whatever was on it by then.)"""
    env = waiting
    full = threading.Event()  # another program has taken all but 1 GB of the GPU, once ``after`` has run
    full.set()
    env.free = lambda ran: 1024 if full.is_set() and after in ran else 20 * 1024
    job_id = start(env)
    said = f"Waiting for room on a GPU: 1.0 of the {need:.1f} GB it needs are free"
    assert wait_for(lambda: env.app.jobs.get(job_id)["phase"] == said), env.app.jobs.get(job_id)
    time.sleep(0.2)  # (it goes on looking, and loads nothing)
    parts = ["diarize", "se-dicow", "cohere"]
    assert runs(env.stand_ins) == parts[:parts.index(after) + 1] and env.stand_ins["loads"] == []
    assert env.app.jobs.get(job_id)["status"] == "running"
    full.clear()
    env.wait_jobs()
    assert env.app.jobs.get(job_id)["status"] == "done", env.app.jobs.get(job_id)
    assert runs(env.stand_ins) == parts and env.stand_ins["loads"] == [parts]


def test_rule_5_pandemonium_waits_for_room_on_the_gpu_before_it_is_loaded(waiting, monkeypatch):
    env = waiting
    monkeypatch.delenv("FAKE_PANDEMONIUM", raising=False)
    others = [spec for spec in env.registry.specs.values() if spec.id != "hybrid"]
    spec = hybrid_spec(sys.executable, sys.executable, sys.executable, FAKE, pandemonium_python=sys.executable,
                       pandemonium_worker=PANDEMONIUM)
    def nvidia_smi():
        return [gpus.Gpu(0, 0, "GPU-0", env.free(runs(env.stand_ins)), 24 * 1024)]

    env.app.registry = env.registry = Registry(others + [spec], cuda=True, nvidia_smi=nvidia_smi, wait_for_room=True)
    full = threading.Event()  # another program has taken all but 1 GB of the GPU once the aligner has been loaded
    full.set()
    env.free = lambda ran: 1024 if full.is_set() and env.stand_ins["loads"] else 20 * 1024
    job_id = start(env)
    said = "Waiting for room on a GPU: 1.0 of the 12.0 GB it needs are free"
    assert wait_for(lambda: env.app.jobs.get(job_id)["phase"] == said), env.app.jobs.get(job_id)
    full.clear()
    env.wait_jobs()
    job = env.app.jobs.get(job_id)
    assert job["status"] == "done", job


def test_a_part_that_waits_for_room_is_cancelled_with_its_job(waiting):
    env = waiting
    env.free = lambda ran: 1024 if "diarize" in ran else 20 * 1024
    job_id = start(env)
    assert wait_for(lambda: (env.app.jobs.get(job_id)["phase"] or "").startswith("Waiting for room on a GPU"))
    assert env.ui("DELETE", f"/jobs/{job_id}").status_code == 200
    env.wait_jobs(timeout=5)
    assert env.app.jobs.get(job_id)["error"] == "Cancelled" and runs(env.stand_ins) == ["diarize"]


def test_a_phones_reply_keeps_off_the_gpu_of_a_recording_the_hybrid_transcribes(waiting, monkeypatch):
    """Between two of the parts the GPU looks free, and isn't: the summary model, started for a
    phone's reply, keeps off it while the recording is transcribed, as it keeps off a recording's
    live text, going on another GPU with room or not at all. (Review 1: only the live text's GPU
    was kept off.)"""
    env = waiting
    monkeypatch.setenv("FAKE_HYBRID", "se-dicow:hang")
    make_ready(env.app.summaries)
    found = [gpus.Gpu(0, 0, "GPU-0", 20 * 1024, 24 * 1024)]
    env.app.summaries._nvidia_smi = lambda: found
    job_id = start(env)
    assert wait_for(lambda: runs(env.stand_ins) == ["diarize", "se-dicow"]) and gpus.held() == [0]
    ask = {"prompt": "Summarize: the room is booked.", "maxTokens": 40}
    r = env.client.post("/api/v1/reply", headers=env.auth, json=ask)
    assert r.status_code == 503 and "has no room just now" in r.json()["error"], r.text
    assert requests(env.tmp) == [] and not env.app.summaries.status()["running"]
    found.append(gpus.Gpu(1, 1, "GPU-1", 20 * 1024, 24 * 1024))  # another GPU, with room
    r = env.client.post("/api/v1/reply", headers=env.auth, json=ask)
    assert r.status_code == 200 and env.app.summaries.gpu.cuda == 1, r.text
    assert env.ui("DELETE", f"/jobs/{job_id}").status_code == 200
    env.wait_jobs()
    assert gpus.held() == []


def test_its_turns_alone_wait_only_for_the_room_the_diarizer_needs(waiting):
    """A run for the turns alone loads the diarizer alone, which needs 1.5 GB and 1 MiB for each
    second of the recording (diarizer_mib), not the 12 GB of the three models' transcription.
    (Review, a smaller point: it waited for room it didn't need.)"""
    env = waiting
    assert env.registry.specs["hybrid"].turns_gpu_mib is hybrid.diarizer_mib and hybrid.diarizer_mib(3600) == 5136
    env.free = lambda ran: 6 * 1024
    env.config.update(autoTellVoices=True)
    start(env, "fake-fast")
    env.wait_jobs(timeout=10)
    jobs = env.app.jobs.for_session(SID)
    assert [(j["kind"], j["model"], j["status"]) for j in jobs] == [("transcribe", "fake-fast", "done"), ("speakers", "hybrid", "done")]
    assert runs(env.stand_ins) == ["diarize"]
