"""The picture of an imported video, kept small, and single frames out of it.

A meeting recorded from the screen shows who is speaking: the meeting app marks that person's
tile, and writes a name on it. To read that later (``screenread.py``) the library keeps a reduced
copy of the picture next to the recording: ``screen-N.mp4`` beside ``recording-N.m4a``, two frames
a second at the size recorded (no wider than 1920), H.264, no sound. The names on the tiles are
small, so the size is kept and the frame rate is what is given up; two frames a second still
place a change of speaker within half a second.

Frame ``k`` of the copy shows the picture ``k / FPS`` seconds into the recording's audio, so a
time in the transcript finds its frame without the copy's own timestamps.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
from fractions import Fraction
from pathlib import Path
from typing import Callable, Iterator

import av
import numpy as np
from av.stream import Disposition

log = logging.getLogger(__name__)

FILE_NAME = re.compile(r"screen-\d+\.mp4")
#: Frames a second in the copy.
FPS = 2
#: The copy is no wider than this; a larger picture is scaled down to it.
MAX_WIDTH = 1920
#: x264's quality setting for the copy: text stays sharp, and a mostly still screen costs little.
CRF = "26"
#: A frame the decoder can start from every this many frames (ten seconds), so that a single
#: frame is found without decoding much before it.
KEY_EVERY = 20


def name_for(audio_file: str) -> str:
    """The copy's file name for a recording's audio file: screen-1.mp4 for recording-1.m4a."""
    return f"screen-{Path(audio_file).stem.rsplit('-', 1)[-1]}.mp4"


def _picture(container):
    """The video stream of a file, if it has one that isn't cover art."""
    return next((s for s in container.streams if s.type == "video" and not s.disposition & Disposition.attached_pic), None)


def keep(src: str | Path, dst: str | Path, progress: Callable[[float], None] | None = None) -> dict | None:
    """Writes the reduced copy of ``src``'s picture to ``dst`` and returns what it is: its
    frame rate, size, number of frames and bytes, and what the source's picture was. None, and
    no file, when ``src`` has no picture or none that can be read.

    Times are counted from where the audio starts, as the recording's are (``media.store``
    gives the audio its own start as time 0). Written to a temporary file and renamed into place.
    """
    src, dst = Path(src), Path(dst)
    tmp = dst.with_name(f".{dst.name}.{secrets.token_hex(6)}.part")
    try:
        with av.open(str(src)) as inp:
            picture = _picture(inp)
            if picture is None:
                return None
            sound = next((s for s in inp.streams if s.type == "audio"), None)
            # Where the audio starts on the file's clock; the picture's times are taken from there.
            zero = float(sound.start_time * sound.time_base) if sound is not None and sound.start_time is not None else 0.0
            picture.thread_type = "AUTO"
            total = float(picture.duration * picture.time_base) if picture.duration else (inp.duration or 0) / 1e6
            with av.open(str(tmp), mode="w", format="mp4") as out:
                target = held = None
                last = -1
                for frame in inp.decode(picture):
                    if frame.pts is None:
                        continue
                    k = int((float(frame.pts * picture.time_base) - zero) * FPS + 1e-6)
                    if k <= last or k < 0:
                        continue
                    if target is None:
                        width, height = frame.width, frame.height
                        if width > MAX_WIDTH:
                            width, height = MAX_WIDTH, round(height * MAX_WIDTH / width)
                        width, height = width - width % 2, height - height % 2  # yuv420p needs even sides
                        target = out.add_stream("libx264", rate=FPS)
                        target.width, target.height, target.pix_fmt = width, height, "yuv420p"
                        target.options = {"crf": CRF, "preset": "veryfast", "g": str(KEY_EVERY)}
                        source = {"codec": picture.codec_context.name, "width": frame.width, "height": frame.height,
                                  "fps": round(float(picture.average_rate), 3) if picture.average_rate else None}
                    # A step the source has no frame for (the capture stood still) shows the frame before it.
                    for step in range(max(last + 1, k - FPS * 3600), k) if held is not None else ():
                        still = av.VideoFrame.from_ndarray(held.to_ndarray(), format="yuv420p")
                        still.pts, still.time_base = step, Fraction(1, FPS)
                        for packet in target.encode(still):
                            out.mux(packet)
                    held = frame.reformat(width=target.width, height=target.height, format="yuv420p")
                    held.pts, held.time_base = k, Fraction(1, FPS)
                    for packet in target.encode(held):
                        out.mux(packet)
                    last = k
                    if progress is not None and total > 0 and k % 40 == 0:
                        progress(min(k / FPS / total, 1.0))
                if target is None:
                    return None
                for packet in target.encode(None):
                    out.mux(packet)
        with open(tmp, "rb+") as f:
            os.fsync(f.fileno())
        os.replace(tmp, dst)
    except (av.FFmpegError, ValueError) as e:
        if isinstance(e, (OSError, MemoryError)):
            raise
        log.warning("Couldn't keep the picture of %s (%s); the recording has its sound only", src.name, e)
        return None
    finally:
        tmp.unlink(missing_ok=True)
    return {"file": dst.name, "fps": FPS, "width": width, "height": height, "frames": last + 1, "bytes": dst.stat().st_size, "source": source}


def frames(path: str | Path, start: int = 0, step: int = 1) -> Iterator[tuple[int, np.ndarray]]:
    """The frames of a kept copy from frame ``start`` on, every ``step``-th one, as
    ``(frame number, picture)``; the picture is height x width x 3, RGB, 8 bits. Frame ``k`` is
    ``k * 1000 // FPS`` ms into the recording."""
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        rate = float(stream.time_base) * FPS  # frames to a tick of the file's clock
        if start > 0:
            container.seek(int(start / rate), stream=stream)  # lands on the key frame before it
        for frame in container.decode(stream):
            if frame.pts is None:
                continue
            k = round(frame.pts * rate)
            if k >= start and (k - start) % step == 0:
                yield k, frame.to_ndarray(format="rgb24")


def frame_at(path: str | Path, ms: int) -> np.ndarray | None:
    """The picture ``ms`` into the recording, or None past the end of the copy."""
    k = max(int(ms) * FPS // 1000, 0)
    return next((image for n, image in frames(path, start=k) if n >= k), None)
