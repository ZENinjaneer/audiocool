"""The Record page's track reader (static/pcm-reader.js) on made-up buffers, run in Node by
pcm_reader_cases.js: where it puts silence in for sound that was lost, where it must not, and what
it holds back at a pause. Skipped where Node isn't installed (it is no dependency of the app; the
browser checks in tools/record_check.py run the reader in Chrome)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

NODE = shutil.which("node") or shutil.which("nodejs")
pytestmark = pytest.mark.skipif(NODE is None, reason="needs Node to run the page's script")

RATE, FRAMES = 48_000, 480


@pytest.fixture(scope="module")
def cases() -> dict:
    out = subprocess.run([NODE, str(Path(__file__).with_name("pcm_reader_cases.js"))], capture_output=True, text=True, timeout=120, check=True)
    return {c["name"]: c for c in map(json.loads, out.stdout.splitlines())}


def filled(case: dict) -> int:
    return sum(frames for _, frames, fill, *_ in case["holes"] if fill)


def test_whole_sound_comes_out_whole(cases):
    for name in ("steady", "jitter 4.9 ms", "rate change"):
        case = cases[name]
        assert case["holes"] == [] and abs(case["frames"] - case["expect"]) <= 1, case


def test_lost_buffers_are_silence_in_their_place(cases):
    one = cases["one lost"]
    assert [h[1:] for h in one["holes"]] == [[FRAMES, 1, 0]] and one["frames"] == one["expect"]
    quarter = cases["a quarter lost"]
    assert len(quarter["holes"]) == quarter["runs"] and quarter["frames"] == quarter["expect"]
    # The page held up: the buffers after the five lost came all at once, late. That is a loss.
    held = cases["lost while held up"]
    assert [h[1:] for h in held["holes"]] == [[5 * FRAMES, 1, 0]] and held["frames"] == held["expect"]


def test_moments_that_move_with_nothing_lost_put_no_silence_in(cases):
    # The buffers' moments step later while they arrive as before: nothing was lost, and no
    # silence may go into sound that was whole (it would be a click, and move what follows).
    for name in ("moments step 20 ms, nothing lost", "moments step 13 ms, nothing lost", "moments step 20 ms with jitter"):
        case = cases[name]
        assert case["holes"] == [] and case["frames"] == case["expect"], case


def test_a_flush_judges_nothing_it_cant_compare(cases):
    # Each pause and each stop flushes; the last buffers have nothing after them to say whether
    # they are late, so jitter in their moments mustn't be taken for loss there.
    case = cases["a flush a second, jitter 4 ms"]
    assert case["holes"] == [] and case["frames"] == case["expect"], case


def test_a_muted_track_is_silence_and_keeps_its_time(cases):
    muted = cases["muted 8 s"]
    assert [h[1:] for h in muted["holes"]] == [[8 * RATE, 1, 1]] and muted["frames"] == muted["expect"]
    # Not muted, 8 s without a buffer is the computer asleep or the like: said, and not filled.
    gone = cases["nothing for 8 s"]
    assert [h[1:] for h in gone["holes"]] == [[8 * RATE, 0, 0]] and filled(gone) == 0


def test_after_begin_only_what_came_after_is_handed_on(cases):
    # A pause at buffer 1000, a resume at 1500: what the reader held or was gathering at the
    # resume is from the pause, and isn't recorded.
    pause = cases["pause"]
    assert pause["begun"] and pause["earliest"] == 1500 and pause["frames"] == 500 * FRAMES, pause


def test_a_recording_begun_while_the_track_is_muted_has_its_silence_from_then(cases):
    # Begun 3 s into a 6 s mute: the 3 s from the begin to the track's coming again are silence
    # in the recording (the page says so), and the 3 s before it aren't the recording's.
    muted = cases["begun while muted"]
    assert muted["begun"] and [h[1:] for h in muted["holes"]] == [[round(3.005 * RATE), 1, 1]] and muted["frames"] == muted["expect"], muted
    # A track said to be muted whose sound comes all the same: nothing is put in.
    coming = cases["begun while muted, the sound coming all the same"]
    assert coming["begun"] and coming["holes"] == [] and coming["frames"] == coming["expect"], coming


def test_a_recording_begun_on_a_track_muted_since_it_opened_has_its_silence(cases):
    # Muted from the start, the track has given nothing to set the silence by: the time from the
    # begin to its first buffer is silence all the same, as the page says ("The recording goes
    # on, with silence in its place"), so that the recording keeps its time.
    muted = cases["begun muted since it opened"]
    assert muted["begun"] and [h[1:] for h in muted["holes"]] == [[round(3.005 * RATE), 1, 1]] and muted["frames"] == muted["expect"], muted
    # Not muted, a track that hasn't given anything yet starts the recording at its first buffer.
    plain = cases["begun before the first buffer, not muted"]
    assert plain["begun"] and plain["holes"] == [] and plain["frames"] == plain["expect"], plain
