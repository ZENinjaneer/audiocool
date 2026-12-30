"""tools/find_splices.py: the places where pieces of a recording's sound are missing, found in
tones the tests make and cut, and the grid such places fall on when whole buffers went."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

from audiocool_desktop import adts

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from find_splices import find_splices, find_splices_in_file  # noqa: E402

RATE = 48_000


def two_tones(seconds: float, rate: int = RATE) -> np.ndarray:
    t = np.arange(int(rate * seconds)) / rate
    return np.stack([0.4 * np.sin(2 * np.pi * 440 * t), 0.3 * np.sin(2 * np.pi * 1000 * t + 1.0)])


def drop_buffers(x: np.ndarray, size: int, share: float, seed: int = 1) -> tuple[np.ndarray, list[int]]:
    """``x`` with about ``share`` of its buffers of ``size`` samples thrown away, as an audio
    queue that overflows throws them, and where the joins are in what is left."""
    rng = np.random.default_rng(seed)
    kept, joins, length, dropped = [], [], 0, False
    for at in range(0, x.shape[1] - size + 1, size):
        if rng.random() < share:
            dropped = True
            continue
        if dropped and kept:
            joins.append(length)
        dropped = False
        kept.append(x[:, at:at + size])
        length += size
    return np.concatenate(kept, axis=1), joins


def test_a_tone_that_is_whole_has_no_splices():
    report = find_splices(two_tones(20), RATE)
    assert report.splices == 0 and report.grid is None and report.first_s is None


def test_buffers_thrown_away_are_found_where_they_went_and_on_their_grid():
    cut, joins = drop_buffers(two_tones(20), 480, 0.25)
    report = find_splices(cut, RATE, listed=10_000)
    found = np.array([s.sample for s in report.listed])
    near = [int(np.min(np.abs(found - j))) for j in joins]
    # (A join where both sides happen to meet in step leaves no mark to find.)
    assert sum(d <= 12 for d in near) >= 0.85 * len(joins), f"{sum(d <= 12 for d in near)} of {len(joins)} joins found"
    assert all(min(abs(f - j) for j in joins) <= 12 for f in found), "every splice reported is one of the joins"
    assert report.grid == 480 and report.gather > 0.95, (report.grid, report.gather)
    assert report.named[480] > 0.95 and report.named[512] < 0.2
    assert 0 < report.first_s < 0.2 and report.per_minute > 1000
    assert sum(report.windows) == report.splices and len(report.windows) == 4


def test_pieces_missing_anywhere_fall_on_no_grid():
    x = two_tones(20)
    rng = np.random.default_rng(3)
    keep = np.ones(x.shape[1], dtype=bool)
    for at in rng.integers(0, x.shape[1] - 2000, 120):
        keep[at:at + int(rng.integers(50, 1500))] = False
    report = find_splices(x[:, keep], RATE)
    assert report.splices >= 60
    assert report.grid is None, (report.grid, report.gather)


def test_the_grid_of_a_render_quantum():
    cut, _ = drop_buffers(two_tones(10), 128, 0.1)
    report = find_splices(cut, RATE)
    assert report.grid == 128 and report.gather > 0.9


def test_a_recording_as_the_server_keeps_one(tmp_path: Path):
    """Through the encoder streams use and back: a whole tone stays whole, and a cut one is
    found the same as in memory, a piece at a time."""
    def written(x: np.ndarray, name: str) -> Path:
        path = tmp_path / name
        writer = adts.Writer(path, RATE, 2)
        writer.write((x.T * 32767).astype("<i2").tobytes())
        writer.close()
        return path

    whole = find_splices_in_file(written(two_tones(30), "whole.aac"))
    assert whole.channels == 2 and whole.rate == RATE and abs(whole.seconds - 30) < 0.1
    assert whole.splices == 0, [s.seconds for s in whole.listed]
    cut, joins = drop_buffers(two_tones(30), 480, 0.2, seed=5)
    report = find_splices_in_file(written(cut, "cut.aac"))
    assert report.splices >= 0.8 * len(joins) and report.grid == 480, (report.splices, len(joins), report.grid)
    assert report.gather > 0.8


def test_speech_has_edges_of_its_own_on_no_grid_and_lost_buffers_show_by_their_grid():
    """JFK's inaugural clip (public domain, tests/data): speech has sharp edges of its own, so it
    is the grid that tells missing buffers, not the count. The figures docs/evaluation/recording.md
    ("Every sample from the Record page") gives."""
    import av

    with av.open(str(Path(__file__).with_name("data") / "jfk.m4a")) as container:
        resampler = av.AudioResampler(format="flt", layout="mono", rate=RATE)
        frames = [r for f in container.decode(audio=0) for r in resampler.resample(f)] + resampler.resample(None)
    speech = np.concatenate([f.to_ndarray().reshape(-1) for f in frames])[None, :]
    whole = find_splices(speech, RATE)
    assert whole.grid is None and whole.splices <= 40, (whole.splices, whole.grid)
    cut, joins = drop_buffers(speech, 480, 0.25, seed=2)
    report = find_splices(cut, RATE, listed=10_000)
    found = np.array([s.sample for s in report.listed])
    at_joins = sum(min(abs(f - j) for j in joins) <= 12 for f in found)
    print(f"whole: {whole.splices} found; cut: {len(joins)} joins, {report.splices} found, {at_joins} of them joins,"
          f" grid {report.grid} at {report.gather:.2f}")
    assert report.grid == 480 and at_joins > report.splices / 2, (report.grid, report.gather, report.splices, at_joins)


def test_quiet_sound_is_passed_over():
    cut, _ = drop_buffers(two_tones(10) * 0.001, 480, 0.25)
    assert find_splices(cut, RATE).splices == 0
