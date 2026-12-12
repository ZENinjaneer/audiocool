"""tools/record_check.py's judgement of section 5's tone recordings (``tone_faults``), on tones the
tests make, cut and put through the server's AAC encoder: a recording with sound missing fails,
whether one channel lost it or both; what a meeting's audio graph does by itself now and then
(one buffer of one source put in or dropped) passes; so does a whole tone."""

from __future__ import annotations

import sys
from pathlib import Path

import av
import numpy as np
import pytest

from audiocool_desktop import adts
from audiocool_desktop.adts import SAMPLES_PER_FRAME

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from record_check import GRAPH_FIXES, MEETING_HZ, TONE_HZ, dips, tone_faults  # noqa: E402

RATE = 44_100  # (what Chrome records at here)
SECONDS = 20.0
BUFFER = RATE // 100  # a 10 ms buffer
LEAD = SAMPLES_PER_FRAME / RATE  # (the encoder's first frame comes before the sound)


def tones(seconds: float = SECONDS, hz: tuple[float, float] = (TONE_HZ[0], MEETING_HZ)) -> np.ndarray:
    """Two channels as a meeting's are recorded (``hz`` the first tone, and the second channel's):
    the first is the microphone's two channels together, as a meeting's graph takes them (its
    two tones, ``make_tone_wav``'s, at half), and the second the meeting's tone, each dipping
    every two seconds by its own clock (``dips``), the two dips apart. With the microphone's two
    tones for ``hz``, two channels as the microphone alone is recorded."""
    t = np.arange(int(RATE * seconds)) / RATE
    if tuple(hz) == tuple(TONE_HZ):
        loud = dips(t + 0.95)
        return np.stack([0.4 * loud * np.sin(2 * np.pi * hz[0] * t), 0.3 * loud * np.sin(2 * np.pi * hz[1] * t)])
    other = TONE_HZ[1] if hz[0] == TONE_HZ[0] else 1.5 * hz[0]
    mic = 0.5 * dips(t + 0.95) * (0.4 * np.sin(2 * np.pi * hz[0] * t) + 0.3 * np.sin(2 * np.pi * other * t))
    return np.stack([mic, 0.25 * dips(t - 0.21) * np.sin(2 * np.pi * hz[1] * t + 1.0)])


def through_aac(x: np.ndarray, tmp_path: Path) -> np.ndarray:
    """What the server keeps of it: AAC, as streams write it, decoded again."""
    path = tmp_path / "recording.aac"
    writer = adts.Writer(path, RATE, x.shape[0])
    writer.write((np.clip(x.T, -1, 1) * 32767).astype("<i2").tobytes())
    writer.close()
    with av.open(str(path)) as container:
        return np.concatenate([f.to_ndarray() for f in container.decode(container.streams.audio[0])], axis=1)


def at(s: float) -> int:
    return int(s * RATE)


def lose(x: np.ndarray, s: float, ms: float, channels=(0, 1)) -> np.ndarray:
    """``ms`` lost at ``s`` from the channels given (what follows comes sooner); a channel that
    didn't lose it keeps its length, and the other is made up at the end with silence."""
    n = int(round(ms / 1000 * RATE))
    if set(channels) == {0, 1}:
        return np.concatenate([x[:, :at(s)], x[:, at(s) + n:]], axis=1)
    y = x.copy()
    for ch in channels:
        y[ch, at(s):-n], y[ch, -n:] = x[ch, at(s) + n:], 0
    return y


def put_in(x: np.ndarray, s: float, ms: float = 10.0, channels=(0,)) -> np.ndarray:
    """``ms`` of silence put in at ``s`` (what follows comes later; the end is cut off)."""
    n = int(round(ms / 1000 * RATE))
    y = x.copy()
    for ch in channels:
        y[ch, at(s) + n:], y[ch, at(s):at(s) + n] = x[ch, at(s):-n], 0
    return y


def blank(x: np.ndarray, s: float, ms: float = 10.0, channels=(0,)) -> np.ndarray:
    """``ms`` of the channels given made silence at ``s``, keeping the time."""
    y = x.copy()
    for ch in channels:
        y[ch, at(s):at(s) + int(round(ms / 1000 * RATE))] = 0
    return y


def lose_buffers(x: np.ndarray, from_s: float, share: float, seed: int = 1) -> np.ndarray:
    """About ``share`` of the 10 ms buffers thrown away from ``from_s`` on, from both channels,
    on their grid: what the Record page used to do under late timers."""
    rng = np.random.default_rng(seed)
    start = at(from_s) // BUFFER * BUFFER
    kept = [x[:, :start]] + [x[:, i:i + BUFFER] for i in range(start, x.shape[1] - BUFFER + 1, BUFFER) if rng.random() >= share]
    return np.concatenate(kept, axis=1)


def judged(x: np.ndarray, tmp_path: Path, how: str = "graph", known=(), ran: float = SECONDS - 0.1,
           hz: tuple[float, float] = (TONE_HZ[0], MEETING_HZ)) -> tuple[list[str], int]:
    """What fails of the judgement of ``x`` once through the encoder, and the places let pass.
    (The recording comes out a little longer than the time the check saw it run.)"""
    out, fixes = tone_faults(through_aac(x, tmp_path), RATE, ran, list(hz), how, list(known))
    return [what for ok, what in out if not ok], fixes


# Each of these is sound missing, or put in, in a meeting's recording: the first ten are the
# faults the check's reviewer cut into a recording that passed, the rest more of the kind. Those
# marked "old: passed" passed the check as it was (tones of 440 and 330 Hz, a place let pass in
# either channel or both, the length within 1 s).
FAULTS = {
    "a 250 ms piece lost from both channels (old: passed)": lambda x: lose(x, 9.5, 250),
    "two 250 ms pieces lost from both (old: passed)": lambda x: lose(lose(x, 14.2, 250), 7.3, 250),
    "600 ms lost from both (old: passed)": lambda x: lose(x, 9.5, 600),
    "the first 0.8 s lost from both (old: passed)": lambda x: x[:, at(0.8):],
    "the first 2 s lost": lambda x: x[:, at(2.0):],
    "10 ms put into the first channel three times": lambda x: put_in(put_in(put_in(x, 5.3), 9.7), 14.1),
    "100 ms lost from the second channel alone": lambda x: lose(x, 9.5, 100, channels=(1,)),
    "the old fault: a fifth of the buffers lost from 8 s on": lambda x: lose_buffers(x, 8.0, 0.2),
    "the old fault, light: 2 % of them": lambda x: lose_buffers(x, 8.0, 0.02),
    "the old fault, lighter: 0.5 % of them": lambda x: lose_buffers(x, 8.0, 0.005),
    "20 ms lost from the first channel (old: passed)": lambda x: lose(x, 9.5, 20, channels=(0,)),
    "one buffer lost from both channels (old: passed)": lambda x: lose(x, 9.5, 10),
    "one buffer of silence put into both (old: passed)": lambda x: put_in(x, 9.5, channels=(0, 1)),
    "a render quantum lost from both (old: passed)": lambda x: lose(x, 9.5, 128 / RATE * 1000),
    "the last 0.6 s lost from both (old: passed)": lambda x: x[:, :-at(0.6)],
    "a buffer put into one channel and one lost from the other there (old: passed)": lambda x: lose(put_in(x, 9.5), 9.51, 10, channels=(1,)),
}


@pytest.mark.parametrize("fault", list(FAULTS))
def test_sound_missing_from_a_meeting_fails(fault: str, tmp_path: Path):
    failed, _ = judged(FAULTS[fault](tones()), tmp_path)
    assert failed, f"{fault}: passed"


def test_a_whole_meeting_passes(tmp_path: Path):
    """(Its first channel is two tones together, which rise and fall in loudness at their
    difference: the dips are still found where they are, to well within DIP_MOVE_MS.)"""
    failed, fixes = judged(tones(), tmp_path)
    assert not failed and fixes == 0, failed
    from record_check import dips_in

    y = through_aac(tones(), tmp_path)
    found = dips_in(y[0], RATE) - LEAD
    assert len(found) == 10 and np.all(np.abs(found - (np.arange(10) * 2 + 1.05)) < 0.0003), found


def test_a_whole_microphone_passes(tmp_path: Path):
    failed, fixes = judged(tones(hz=TONE_HZ), tmp_path, how="track", hz=TONE_HZ)
    assert not failed and fixes == 0, failed


@pytest.mark.parametrize("where", [(7.3,), (4.1, 13.6), (9.73,)], ids=["once", "twice", "in a dip"])
def test_a_buffer_of_silence_the_graph_puts_into_one_channel_passes(where: tuple[float, ...], tmp_path: Path):
    """What Chromium's graph does now and then under late timers, which the page can't see: a
    10 ms buffer of silence in one source's sound, which moves that source on by as much. (9.73 s
    is inside one of the first channel's dips.)"""
    x = tones()
    for s in where:
        x = put_in(x, s)
    failed, fixes = judged(x, tmp_path)
    assert not failed and fixes == len(where), (failed, fixes)


def test_a_buffer_the_graph_drops_from_one_channel_passes(tmp_path: Path):
    failed, fixes = judged(lose(tones(), 11.1, 10, channels=(1,)), tmp_path)
    assert not failed and fixes == 1, failed


def test_a_buffer_of_one_channel_made_silence_passes(tmp_path: Path):
    failed, fixes = judged(blank(tones(), 11.1), tmp_path)
    assert not failed and fixes == 1, failed


def test_read_straight_from_the_track_nothing_is_let_pass(tmp_path: Path):
    """The microphone alone is read without a graph: a buffer put in, or lost, is a fault there,
    and so is a piece lost from both channels."""
    mic = tones(hz=TONE_HZ)
    for x in (put_in(mic, 7.3), lose(mic, 7.3, 10), lose(mic, 7.3, 250), lose(mic, 7.3, 10, channels=(1,))):
        failed, _ = judged(x, tmp_path, how="track", hz=TONE_HZ)
        assert failed


def test_where_the_page_put_silence_in_passes(tmp_path: Path):
    """Read straight from a track, the page puts silence where it saw buffers go missing, and
    says where (the stream's places): the tone keeps its time, and nothing else is missing."""
    x = blank(tones(hz=TONE_HZ), 7.3, 30, channels=(0, 1))
    failed, _ = judged(x, tmp_path, how="track", hz=TONE_HZ)
    assert failed  # (unknown, it is a fault)
    failed, _ = judged(x, tmp_path, how="track", hz=TONE_HZ, known=[(7.3 + LEAD - 0.02, 7.33 + LEAD + 0.02)])
    assert not failed, failed


def test_the_tones_leave_a_splice_wherever_a_piece_of_whole_buffers_is_lost(tmp_path: Path):
    """No piece of 10 to 250 ms holds a whole number of cycles of the tones: a lost piece shows as
    a splice on one channel at least. (440 and 660 Hz, the microphone's tones before, repeat every
    50 ms: a lost piece of the page's 250 ms left nothing there.)"""
    from find_splices import find_splices

    def splices_at(hz: tuple[float, float], ms: float, s: float = 4.1) -> list[float]:
        y = through_aac(lose(tones(8.0, hz), s, ms), tmp_path)
        return [f.seconds for ch in (0, 1) for f in find_splices(y[ch], RATE, listed=100).listed if abs(f.seconds - LEAD - s) < 0.01]

    for hz in ((TONE_HZ[0], MEETING_HZ), TONE_HZ):
        for ms in (10, 30, 50, 100, 150, 200, 250):
            assert splices_at(hz, ms), (hz, ms)
    assert not splices_at((440.0, 660.0), 250) and not splices_at((440.0, 660.0), 50)
