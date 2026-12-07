"""AAC in ADTS framing, written while the audio is still arriving.

ADTS is what the phone records in while a recording runs: every frame carries its own 7-byte
header, so a file that stops anywhere (the server killed, the disk full) still plays up to its
last whole frame. A recording that arrives as a stream is stored the same way, and becomes an
.m4a when it ends (``media.to_m4a``), as the phone's does.

The encoder is FFmpeg's, through PyAV. It gives raw AAC frames of 1024 samples; the header is
written here, so that the bytes on disk are whole frames at every moment and can be counted.
"""

from __future__ import annotations

import mmap
import os
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from .media import AAC_RATES, BITRATE_PER_CHANNEL

SAMPLES_PER_FRAME = 1024
HEADER_BYTES = 7
#: A frame's length is a 13-bit field.
MAX_FRAME_BYTES = (1 << 13) - 1
#: The sample rates ADTS can name, in the order of its 4-bit index.
_RATE_INDEX = (96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350)


def aac_rate(sample_rate: int) -> int:
    """The rate audio at ``sample_rate`` is stored at: its own if AAC has it, else the next one
    up (48 kHz at most), as for imported files."""
    return next((r for r in AAC_RATES if r >= sample_rate), AAC_RATES[-1])


def header(payload_bytes: int, rate: int, channels: int) -> bytes:
    """The ADTS header of one AAC-LC frame: MPEG-4, no CRC, one raw data block."""
    size = payload_bytes + HEADER_BYTES
    if size > MAX_FRAME_BYTES:
        raise ValueError("an AAC frame can't be that long")
    index = _RATE_INDEX.index(rate)
    return bytes([
        0xFF,
        0xF1,
        (1 << 6) | (index << 2) | (channels >> 2),
        ((channels & 3) << 6) | (size >> 11),
        (size >> 3) & 0xFF,
        ((size & 7) << 5) | 0x1F,
        0xFC,
    ])


def whole_frames(path: str | Path) -> tuple[int, int]:
    """How many whole ADTS frames a file starts with, and the bytes they take.

    A recording cut off mid-frame (or one with anything else after its audio) ends where the
    count stops; the bytes after that are not audio that can be played.
    """
    size = os.path.getsize(path)
    if size < HEADER_BYTES:
        return 0, 0
    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        pos = count = 0
        while pos + HEADER_BYTES <= size:
            if data[pos] != 0xFF or data[pos + 1] & 0xF6 != 0xF0:
                break
            length = ((data[pos + 3] & 3) << 11) | (data[pos + 4] << 3) | (data[pos + 5] >> 5)
            if length < HEADER_BYTES or pos + length > size:
                break
            pos += length
            count += 1
        return count, pos


def pcm_frame(pcm: bytes, sample_rate: int, channels: int, pts: int = 0) -> av.AudioFrame:
    """16-bit little-endian PCM (channels interleaved) as a PyAV frame."""
    samples = np.frombuffer(pcm, dtype="<i2")
    frame = av.AudioFrame.from_ndarray(samples.reshape(1, -1), format="s16", layout="stereo" if channels == 2 else "mono")
    frame.sample_rate = sample_rate
    frame.pts = pts
    return frame


class Writer:
    """Encodes 16-bit PCM to AAC as it arrives and appends the frames to an ADTS file.

    With ``append``, the file is one a writer was killed in the middle of: anything after its
    last whole frame is cut off and the new frames follow. The new encoder starts from nothing,
    so its first frame adds 1024 samples (about 20 ms) to the recording where the two meet.
    """

    def __init__(self, path: str | Path, sample_rate: int, channels: int, append: bool = False):
        if channels not in (1, 2):
            raise ValueError("one or two channels")
        self.path = Path(path)
        self.sample_rate = sample_rate  # of the PCM coming in
        self.channels = channels
        self.rate = aac_rate(sample_rate)  # of the AAC on disk
        #: Whole frames in the file, and how many of them an earlier writer left there.
        self.frames = self.inherited = 0
        if append and self.path.exists():
            self.frames, valid = whole_frames(self.path)
            self.inherited = self.frames
            with open(self.path, "rb+") as f:
                f.truncate(valid)
        # Unbuffered: each write below is whole frames, and reaches the system before it returns,
        # so killing this program loses no frame it has already written.
        self._file = open(self.path, "ab" if append else "wb", buffering=0)
        #: Frames known to be on the disk itself, not only handed to the system.
        self.synced = self.frames
        self._samples = 0
        self._context = av.CodecContext.create("aac", "w")
        self._context.sample_rate = self.rate
        self._context.layout = "stereo" if channels == 2 else "mono"
        self._context.format = "fltp"
        # AAC has at most 6144 bits for each channel's 1024 samples.
        self._context.bit_rate = channels * min(BITRATE_PER_CHANNEL, 6 * self.rate)
        self._context.time_base = Fraction(1, self.rate)
        self._context.open()
        self._resampler = av.AudioResampler(format="fltp", layout=self._context.layout, rate=self.rate, frame_size=SAMPLES_PER_FRAME)

    @property
    def closed(self) -> bool:
        return self._file.closed

    def write(self, pcm: bytes) -> None:
        """Takes whole sample frames of PCM. What the encoder finishes goes to the file at once;
        up to two frames' worth stays in the encoder until more audio (or ``close``) pushes it out."""
        frame = pcm_frame(pcm, self.sample_rate, self.channels, self._samples)
        self._samples += frame.samples
        self._put(packet for resampled in self._resampler.resample(frame) for packet in self._context.encode(resampled))

    def _put(self, packets) -> None:
        """Appends encoded frames to the file, each behind its header, in one write."""
        out = bytearray()
        count = 0
        for packet in packets:
            payload = bytes(packet)
            out += header(len(payload), self.rate, self.channels) + payload
            count += 1
        if count:
            view = memoryview(out)
            while view:  # an unbuffered write may take only part of what it is given
                view = view[self._file.write(view):]
            self.frames += count

    def sync(self) -> None:
        """Makes what has been written survive a power cut, not only a crash of this program."""
        if self._file.closed or self.synced == self.frames:
            return
        os.fsync(self._file.fileno())
        self.synced = self.frames

    @property
    def settled_samples(self) -> int:
        """Samples of this writer's PCM that the frames on the disk give back whole.

        A frame overlaps the next by half, so the last one written holds audio that only plays
        once its successor is there; everything before it is safe. A writer that takes over this
        file after a crash starts again from this point (see ``Writer(append=True)``).
        """
        mine = self.synced - self.inherited
        return max(mine - 1, 0) * SAMPLES_PER_FRAME * self.sample_rate // self.rate

    def close(self) -> None:
        """Writes out what the encoder still holds, then syncs and closes the file."""
        if self._file.closed:
            return
        try:
            self._put(packet for resampled in self._resampler.resample(None) for packet in self._context.encode(resampled))
            self._put(self._context.encode(None))
            self.sync()
        finally:
            self._file.close()

    def abandon(self) -> None:
        """Lets go of the file as a killed process would: nothing more is encoded or synced."""
        if not self._file.closed:
            self._file.close()

    @property
    def duration_ms(self) -> int:
        """How long the file plays for, counted from its frames."""
        return self.frames * SAMPLES_PER_FRAME * 1000 // self.rate
