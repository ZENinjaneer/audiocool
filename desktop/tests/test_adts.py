"""ADTS AAC written while the audio arrives: frames, channels, a file cut short, a writer taking over."""

from __future__ import annotations

import av
import numpy as np
import pytest

from audiocool_desktop import adts, audio, media
from conftest import pcm


def decoded(path) -> tuple[np.ndarray, int]:
    """A file's audio as float samples, one row for each channel, and its sample rate."""
    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        frames = [frame.to_ndarray() for frame in container.decode(stream)]
        return np.concatenate(frames, axis=1), stream.codec_context.sample_rate


def loudest_hz(samples: np.ndarray, rate: int) -> float:
    spectrum = np.abs(np.fft.rfft(samples))
    return float(np.argmax(spectrum) * rate / len(samples))


def pieces(data: bytes, size: int):
    return (data[i:i + size] for i in range(0, len(data), size))


def test_pcm_becomes_adts_frames_with_both_channels(tmp_path):
    path = tmp_path / "recording-1.aac"
    writer = adts.Writer(path, 48_000, 2)
    sound = pcm(2.0, freqs=(440.0, 1000.0))
    for piece in pieces(sound, 48_000):  # a quarter of a second at a time
        writer.write(piece)
        # What is on the disk is whole frames at every moment.
        assert adts.whole_frames(path) == (writer.frames, path.stat().st_size)
    writer.close()
    frames, size = adts.whole_frames(path)
    assert frames == writer.frames and size == path.stat().st_size
    assert 94 <= frames <= 96  # 2 s is 93.75 frames of 1024 samples, and the encoder adds one or two
    assert writer.duration_ms == frames * 1024 * 1000 // 48_000
    info = media.probe(path)
    assert (info.container, info.codec, info.channels, info.sample_rate) == ("aac", "aac", 2, 48_000)
    assert audio.probe_duration_ms(path) == pytest.approx(writer.duration_ms, abs=1)
    samples, rate = decoded(path)
    assert samples.shape[0] == 2 and rate == 48_000
    # Each channel still holds its own tone: they are not mixed.
    assert loudest_hz(samples[0, 24_000:72_000], rate) == pytest.approx(440, abs=2)
    assert loudest_hz(samples[1, 24_000:72_000], rate) == pytest.approx(1000, abs=2)


@pytest.mark.parametrize("rate,channels,stored", [(44_100, 1, 44_100), (16_000, 1, 16_000), (48_000, 1, 48_000), (96_000, 2, 48_000), (20_000, 1, 22_050)])
def test_rates_and_channels(tmp_path, rate, channels, stored):
    path = tmp_path / "recording-1.aac"
    writer = adts.Writer(path, rate, channels)
    writer.write(pcm(1.0, freqs=(440.0,) * channels, sr=rate))
    writer.close()
    assert writer.rate == stored == adts.aac_rate(rate)
    info = media.probe(path)
    assert (info.channels, info.sample_rate) == (channels, stored)
    assert 1000 <= writer.duration_ms <= 1100
    samples, _ = decoded(path)
    assert loudest_hz(samples[0, stored // 4:stored // 4 + stored // 2], stored) == pytest.approx(440, abs=4)


def test_a_file_cut_mid_frame_ends_at_its_last_whole_frame(tmp_path):
    path = tmp_path / "recording-1.aac"
    writer = adts.Writer(path, 48_000, 2)
    writer.write(pcm(2.0, freqs=(440.0, 1000.0)))
    writer.close()
    whole = path.read_bytes()
    cut = tmp_path / "cut.aac"
    cut.write_bytes(whole[:len(whole) * 2 // 3 + 5])
    frames, valid = adts.whole_frames(cut)
    assert 0 < frames < writer.frames and valid < cut.stat().st_size
    assert whole[:valid] == cut.read_bytes()[:valid]
    # Cut to those frames, it turns into an .m4a of exactly that length without being encoded again.
    cut.write_bytes(whole[:valid])
    media.to_m4a(cut, tmp_path / "cut.m4a")
    info = media.probe(tmp_path / "cut.m4a")
    assert info.mp4 and info.codec == "aac" and info.channels == 2
    assert info.duration_ms == pytest.approx(frames * 1024 * 1000 / 48_000, abs=1)
    samples, _ = decoded(tmp_path / "cut.m4a")
    assert samples.shape == (2, frames * 1024)


def test_whole_frames_of_things_that_are_not_adts(tmp_path):
    empty, junk = tmp_path / "empty.aac", tmp_path / "junk.aac"
    empty.write_bytes(b"")
    junk.write_bytes(b"this is not audio at all, not even a little")
    assert adts.whole_frames(empty) == (0, 0)
    assert adts.whole_frames(junk) == (0, 0)


def test_a_killed_writer_leaves_a_file_that_plays(tmp_path):
    path = tmp_path / "recording-1.aac"
    writer = adts.Writer(path, 48_000, 1)
    sound = pcm(3.0)
    for piece in pieces(sound, 24_000):
        writer.write(piece)
    writer.abandon()  # no last frames, no sync: what a killed process leaves
    frames, size = adts.whole_frames(path)
    assert size == path.stat().st_size
    assert 3 * 48_000 - 3 * 1024 <= frames * 1024 <= 3 * 48_000 + 1024  # all but what the encoder still held
    samples, _ = decoded(path)
    assert loudest_hz(samples[0, 48_000:96_000], 48_000) == pytest.approx(440, abs=2)


def test_settled_samples_follow_the_sync(tmp_path):
    writer = adts.Writer(tmp_path / "recording-1.aac", 48_000, 2)
    assert writer.settled_samples == 0
    writer.write(pcm(1.0, freqs=(440.0, 440.0)))
    assert writer.settled_samples == 0  # written, but not yet synced
    writer.sync()
    settled = writer.settled_samples
    assert 48_000 - 3 * 1024 <= settled <= 48_000 and settled == (writer.frames - 1) * 1024
    writer.close()
    assert writer.settled_samples >= settled


def test_a_writer_takes_over_a_killed_ones_file(tmp_path):
    """The second writer starts from the audio the frames on disk give back whole, and the
    recording comes out continuous but for 1024 samples at the join."""
    rate = 48_000
    path = tmp_path / "recording-1.aac"
    t = np.arange(rate * 4) / rate
    wave = 0.3 * np.sin(2 * np.pi * 220 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))  # a tone that swells, so position matters
    sound = (wave * 32767).astype("<i2").tobytes()
    first = adts.Writer(path, rate, 1)
    first.write(sound[:rate * 2 * 2])
    first.sync()
    resume = first.settled_samples
    first.abandon()
    with open(path, "ab") as f:
        f.write(b"\xff\xf1\x4c\x80\x20")  # and half a header after the last frame
    second = adts.Writer(path, rate, 1, append=True)
    assert second.inherited == first.frames == second.frames  # the torn part is gone
    assert adts.whole_frames(path) == (first.frames, path.stat().st_size)
    second.write(sound[resume * 2:])
    second.close()
    samples, _ = decoded(path)
    out = samples[0]
    # Before the join the file runs 1024 samples behind the input (the encoder's lead-in), after it 2048.
    before = out[1024 + 4096:1024 + resume] - wave[4096:resume]
    after = out[resume + 2048 + 2048:resume + 2048 + rate] - wave[resume + 2048:resume + rate]
    level = float(np.sqrt(np.mean(wave ** 2)))
    assert float(np.sqrt(np.mean(before ** 2))) < 0.05 * level
    assert float(np.sqrt(np.mean(after ** 2))) < 0.05 * level
    assert float(np.max(np.abs(out))) < 0.5  # no burst where the two meet
    assert second.settled_samples == (second.frames - second.inherited - 1) * 1024
