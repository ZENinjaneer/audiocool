"""The picture of a recording, kept small, and single frames out of it.

A meeting recorded from the screen shows who is speaking: the meeting app marks that person's
tile, and writes a name on it. To read that later (``screenread.py``) the library keeps a reduced
copy of the picture next to the recording: ``screen-N.mp4`` beside ``recording-N.m4a``, two frames
a second at the size recorded (no wider than 1920), H.264, no sound. The names on the tiles are
small, so the size is kept and the frame rate is what is given up; two frames a second still
place a change of speaker within half a second.

Frame ``k`` of the copy shows the picture ``k / FPS`` seconds into the recording's audio, so a
time in the transcript finds its frame without the copy's own timestamps.

The picture comes from one of two places. An imported video has it in the file (``keep``). A
meeting recorded from a browser sends it as single pictures while it records, each with its
moment on the recording's clock: they are appended to ``screen-N.frames`` as they arrive
(``FrameFile``), and the same copy is made of them when the recording has ended (``keep_frames``).
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import struct
from fractions import Fraction
from pathlib import Path
from typing import Callable, Iterable, Iterator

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
#: A picture a stream sends is at most this many bytes, and this many pixels a side.
MAX_PICTURE_BYTES = 2 * 1024 * 1024
MAX_PICTURE_SIDE = 4096
#: The forms a stream's pictures come in, as Pillow names them.
PICTURE_FORMATS = ("JPEG", "WEBP", "PNG")


class Cancelled(Exception):
    """The job was cancelled while the copy was being made."""


def name_for(audio_file: str) -> str:
    """The copy's file name for a recording's audio file: screen-1.mp4 for recording-1.m4a."""
    return f"screen-{Path(audio_file).stem.rsplit('-', 1)[-1]}.mp4"


def frames_name_for(audio_file: str) -> str:
    """The name of the file a stream's pictures wait in: screen-1.frames for recording-1.aac."""
    return f"{Path(name_for(audio_file)).stem}.frames"


def _picture(container):
    """The video stream of a file, if it has one that isn't cover art."""
    return next((s for s in container.streams if s.type == "video" and not s.disposition & Disposition.attached_pic), None)


def _write(dst: Path, pictures: Iterable[tuple[int, av.VideoFrame]], step_done: Callable[[int], None] | None = None) -> dict | None:
    """Writes the copy to ``dst`` from ``(step, frame)`` in order, where step ``k`` is the
    picture ``k / FPS`` seconds into the recording. Of several frames for one step the first is
    taken, and a step there is no frame for (the capture stood still) shows the frame before
    it. Returns the copy's size and number of frames and the size of the first frame, or None
    (and no file) if there were no frames. Written to a temporary file and renamed into place."""
    tmp = dst.with_name(f".{dst.name}.{secrets.token_hex(6)}.part")
    try:
        with av.open(str(tmp), mode="w", format="mp4") as out:
            target = held = None
            last = -1
            for k, frame in pictures:
                if k <= last or k < 0:
                    continue
                if target is None:
                    first = (frame.width, frame.height)
                    width, height = first
                    if width > MAX_WIDTH:
                        width, height = MAX_WIDTH, round(height * MAX_WIDTH / width)
                    width, height = max(width - width % 2, 2), max(height - height % 2, 2)  # yuv420p needs even sides
                    target = out.add_stream("libx264", rate=FPS)
                    target.width, target.height, target.pix_fmt = width, height, "yuv420p"
                    target.options = {"crf": CRF, "preset": "veryfast", "g": str(KEY_EVERY)}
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
                if step_done is not None and k % 40 == 0:
                    step_done(k)
            if target is None:
                return None
            for packet in target.encode(None):
                out.mux(packet)
        with open(tmp, "rb+") as f:
            os.fsync(f.fileno())
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)
    return {"file": dst.name, "fps": FPS, "width": width, "height": height, "frames": last + 1, "bytes": dst.stat().st_size, "first": first}


def keep(src: str | Path, dst: str | Path, progress: Callable[[float], None] | None = None) -> dict | None:
    """Writes the reduced copy of ``src``'s picture to ``dst`` and returns what it is: its
    frame rate, size, number of frames and bytes, and what the source's picture was. None, and
    no file, when ``src`` has no picture or none that can be read.

    Times are counted from where the audio starts, as the recording's are (``media.store``
    gives the audio its own start as time 0).
    """
    src, dst = Path(src), Path(dst)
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
            source = {"codec": picture.codec_context.name, "fps": round(float(picture.average_rate), 3) if picture.average_rate else None}
            steps = ((int((float(frame.pts * picture.time_base) - zero) * FPS + 1e-6), frame) for frame in inp.decode(picture) if frame.pts is not None)
            made = _write(dst, steps, (lambda k: progress(min(k / FPS / total, 1.0))) if progress is not None and total > 0 else None)
    except (av.FFmpegError, ValueError) as e:
        if isinstance(e, (OSError, MemoryError)):
            raise
        log.warning("Couldn't keep the picture of %s (%s); the recording has its sound only", src.name, e)
        return None
    if made is None:
        return None
    width, height = made.pop("first")
    return {**made, "source": {"codec": source["codec"], "width": width, "height": height, "fps": source["fps"]}}


# ---------------------------------------------------------------------------------------------
# The pictures a stream sends


#: Each picture in a frames file is behind this: a mark, its moment (ms) and its length (bytes).
_HEAD = struct.Struct("<4sII")
_MARK = b"ACFR"


def picture_form(data: bytes) -> tuple[str, int, int]:
    """What a picture a stream sent is: its form ("jpeg", "webp" or "png"), width and height,
    read from its first bytes without decoding it. ValueError if it is none of those, or larger
    than a picture may be."""
    import io

    from PIL import Image

    try:
        with Image.open(io.BytesIO(data), formats=PICTURE_FORMATS) as image:
            form, (width, height) = image.format, image.size
    except Exception as e:  # noqa: BLE001 - whatever Pillow makes of bytes that are no picture
        raise ValueError("a frame must be one picture: JPEG, WebP or PNG") from e
    if not (0 < width <= MAX_PICTURE_SIDE and 0 < height <= MAX_PICTURE_SIDE):
        raise ValueError(f"a frame can be {MAX_PICTURE_SIDE} pixels a side at most")
    return form.lower(), width, height


class FrameFile:
    """The pictures of a recording that is streaming in, kept as they arrive: appended to one
    file, each behind a small header, and written through to the system at once, so that a
    server that is killed loses none it has answered for. One picture is kept for each step of
    the copy (``1000 / FPS`` ms of the recording's clock), in the order of the clock.

    Opening a file that is there already (a stream picked up after a restart) goes through it,
    cuts off a picture the server was killed in the middle of, and carries on behind the rest.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        #: How many pictures the file holds, the moment and step of the last, and its bytes.
        self.count, self.last_ms, self.last_step, self.bytes = 0, -1, -1, 0
        if self.path.exists():
            for at, _, end in _records(self.path, load=False):
                self.count, self.last_ms, self.last_step, self.bytes = self.count + 1, at, at * FPS // 1000, end
            with open(self.path, "rb+") as f:
                f.truncate(self.bytes)
        self._file = open(self.path, "ab", buffering=0)
        self._synced = True

    def add(self, at_ms: int, data: bytes) -> bool:
        """Keeps a picture for the moment ``at_ms``; False, and nothing kept, if the file has
        the picture of that step already, or of a later one."""
        step = at_ms * FPS // 1000
        if step <= self.last_step or self._file.closed:
            return False
        record = memoryview(_HEAD.pack(_MARK, at_ms, len(data)) + data)
        while record:  # an unbuffered write may take only part of what it is given
            record = record[self._file.write(record):]
        self.count, self.last_ms, self.last_step, self.bytes = self.count + 1, at_ms, step, self.bytes + _HEAD.size + len(data)
        self._synced = False
        return True

    def sync(self) -> None:
        """Makes what has been written survive a power cut, not only a crash of this program."""
        if not self._file.closed and not self._synced:
            os.fsync(self._file.fileno())
            self._synced = True

    def close(self) -> None:
        if not self._file.closed:
            self.sync()
            self._file.close()

    def abandon(self) -> None:
        """Lets go of the file as a killed process would: nothing more is synced."""
        if not self._file.closed:
            self._file.close()


def _records(path: Path, load: bool = True) -> Iterator[tuple[int, bytes | None, int]]:
    """The whole pictures of a frames file in order: the moment of each (ms), its bytes (None
    unless ``load``) and where it ends in the file. Stops at the first that isn't whole."""
    try:
        size = path.stat().st_size
        with open(path, "rb") as f:
            at_byte = 0
            while True:
                head = f.read(_HEAD.size)
                if len(head) < _HEAD.size:
                    break
                mark, at, length = _HEAD.unpack(head)
                at_byte += _HEAD.size + length
                if mark != _MARK or length > MAX_PICTURE_BYTES or at_byte > size:
                    break
                data = f.read(length) if load else None
                if load and len(data) < length:
                    break
                if not load:
                    f.seek(at_byte)
                yield at, data, at_byte
    except FileNotFoundError:
        return


def pictures(path: str | Path) -> Iterator[tuple[int, bytes]]:
    """The pictures waiting in a frames file, as ``(moment in ms, the picture's bytes)``."""
    return ((at, data) for at, data, _ in _records(Path(path)))


def keep_frames(src: str | Path, dst: str | Path, progress: Callable[[float], None] | None = None,
                cancelled: Callable[[], bool] = lambda: False) -> dict | None:
    """Writes the reduced copy to ``dst`` from the pictures a stream sent (the frames file
    ``src``): the same copy ``keep`` makes of a video, described the same way. Each picture is
    at the step its moment falls in; a picture that can't be read is left out, and the one
    before it shows in its place. None, and no file, if none of them can be read."""
    import io

    from PIL import Image

    src, dst = Path(src), Path(dst)
    seen = {"pictures": 0, "form": None}
    end = max((at for at, _, _ in _records(src, load=False)), default=0)

    def steps() -> Iterator[tuple[int, av.VideoFrame]]:
        for at, data in pictures(src):
            if cancelled():
                raise Cancelled()
            try:
                form, _, _ = picture_form(data)
                with Image.open(io.BytesIO(data), formats=PICTURE_FORMATS) as image:
                    frame = av.VideoFrame.from_ndarray(np.ascontiguousarray(image.convert("RGB")), format="rgb24")
            except Exception as e:  # noqa: BLE001 - one bad picture: the one before it stands in
                log.warning("A picture of %s can't be read (%s); left out", src.name, e)
                continue
            seen["pictures"] += 1
            seen["form"] = seen["form"] or form
            yield at * FPS // 1000, frame

    made = _write(dst, steps(), (lambda k: progress(min(k * 1000 / FPS / end, 1.0))) if progress is not None and end > 0 else None)
    if made is None:
        return None
    width, height = made.pop("first")
    return {**made, "source": {"codec": seen["form"], "width": width, "height": height, "fps": None, "pictures": seen["pictures"]}}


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
