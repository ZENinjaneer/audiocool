"""Any audio or video file as a library recording.

A session's audio is AAC, as the phone records it: ``recording-N.m4a`` (MP4) or ``recording-N.aac``
(ADTS). A file from somewhere else is probed with PyAV and changed as little as it can be:

- AAC already in an MP4/M4A file: the file itself, byte for byte.
- AAC in another container (the track of a video, say): that stream copied into an .m4a, not
  encoded again. A bare ADTS ``.aac`` file is kept as it is.
- anything else PyAV decodes (wav, mp3, flac, ogg/opus, webm...): encoded to AAC in MP4.

The channels are kept (more than two are mixed down to stereo), since telling speakers apart
works better with both. Recognition is unchanged: ``audio.decode`` mixes to mono for the models.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import av
from av.stream import Disposition

from . import audio
from .sessionfmt import BadInput, now_ms

log = logging.getLogger(__name__)

COPIED, REMUXED, ENCODED = "copied", "remuxed", "encoded"
#: Sample rates AAC has that are worth keeping; any other rate goes to the next one up.
AAC_RATES = (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000)
#: What the phone records its one channel at; stereo gets twice that.
BITRATE_PER_CHANNEL = 96_000
#: A creation time outside 1990 .. tomorrow is a clock that was never set, not a date.
EARLIEST_MS = 631_152_000_000
#: Formats FFmpeg reads that are only lists of other files (playlists, concat scripts). What
#: they point at is not what was sent, so they are refused.
LISTS = frozenset({"concat", "hls", "applehttp", "dash", "webm_dash_manifest", "imf", "sdp", "rtsp"})
BLOCK = 1 << 20


@dataclass(frozen=True)
class MediaInfo:
    """What probing found: the file's container and its first audio stream."""

    container: str  # FFmpeg's name for the format: "wav", "matroska,webm", "mov,mp4,m4a,3gp,3g2,mj2"
    codec: str
    channels: int
    sample_rate: int
    duration_ms: int
    created_ms: int | None  # when the container says it was made, if it says so believably
    mp4: bool  # an MP4/M4A file (QuickTime .mov is the same family, but not the same thing)
    audio_only: bool  # nothing else in it: one audio stream and no video (cover art aside)


def _the_files_fault(e: Exception) -> bool:
    """PyAV's errors are the file's doing (bad input) unless they come from the disk or memory."""
    return isinstance(e, (av.FFmpegError, ValueError)) and not isinstance(e, (OSError, MemoryError))


def probe(path: str | Path) -> MediaInfo:
    """Looks at a media file without decoding it. BadInput if it isn't one, or has no audio."""
    try:
        with av.open(str(path)) as container:
            if LISTS.intersection(container.format.name.split(",")):
                raise BadInput("that is a list of other files, not audio or video itself")
            streams = [s for s in container.streams if s.type == "audio"]
            if not streams:
                raise BadInput("that file has no audio")
            stream = streams[0]
            context = stream.codec_context
            if context is None:
                raise BadInput("that file's audio is in a format this can't read")
            video = [s for s in container.streams if s.type == "video" and not s.disposition & Disposition.attached_pic]
            brand = container.metadata.get("major_brand")
            found = dict(
                container=container.format.name,
                codec=context.codec.canonical_name,
                channels=context.layout.nb_channels,
                sample_rate=context.sample_rate,
                created_ms=_creation_time(container.metadata.get("creation_time") or stream.metadata.get("creation_time")),
                mp4="mp4" in container.format.name.split(",") and brand is not None and brand.strip() != "qt",
                audio_only=len(streams) == 1 and not video,
            )
    except BadInput:
        raise
    except OSError as e:
        raise BadInput(f"can't read that file ({e.strerror or e})") from e
    except (av.FFmpegError, ValueError) as e:
        raise BadInput("that isn't an audio or video file") from e
    try:
        duration = audio.probe_duration_ms(path)
    except (av.FFmpegError, ValueError) as e:  # not needed to store the file, which will tell
        log.warning("Couldn't read the length of %s: %s", Path(path).name, e)
        duration = 0
    return MediaInfo(duration_ms=duration, **found)


def _creation_time(value: str | None) -> int | None:
    """A container's ``creation_time`` (ISO 8601, UTC) as epoch ms; None if absent or absurd."""
    if not value:
        return None
    try:
        when = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    ms = int(when.timestamp() * 1000)
    return ms if EARLIEST_MS <= ms <= now_ms() + 86_400_000 else None


def plan(info: MediaInfo) -> tuple[str, str]:
    """How a probed file goes into a session folder: (copied, remuxed or encoded; its file name)."""
    if info.codec == "aac":
        if info.container in ("aac", "adts"):
            return COPIED, "recording-1.aac"
        if info.mp4 and info.audio_only:
            return COPIED, "recording-1.m4a"
        return REMUXED, "recording-1.m4a"
    return ENCODED, "recording-1.m4a"


def store(src: str | Path, folder: Path, info: MediaInfo, move: bool = False) -> tuple[str, str]:
    """Puts ``src``'s audio into ``folder`` as its first recording; returns the file name and how
    it got there (copied, remuxed or encoded).

    Written the way uploads are: to a temporary file in the folder, synced, renamed into place.
    ``move`` says ``src`` is itself a temporary file, which may be taken instead of copied.
    """
    src = Path(src)
    how, name = plan(info)
    tmp = folder / f".{name}.{secrets.token_hex(6)}.part"
    try:
        if how == COPIED:
            _copy_file(src, tmp, move)
        else:
            how = _convert(src, tmp, how)
        with open(tmp, "rb+") as f:
            os.fsync(f.fileno())
        os.replace(tmp, folder / name)
    finally:
        tmp.unlink(missing_ok=True)
    return name, how


def _copy_file(src: Path, dst: Path, move: bool) -> None:
    if move:
        try:
            os.replace(src, dst)
            return
        except OSError:  # on another disk: copy it after all
            pass
    shutil.copyfile(src, dst)


def _convert(src: Path, dst: Path, how: str) -> str:
    """Writes ``src``'s audio to ``dst`` as AAC in MP4; returns how (remuxed or encoded)."""
    if how == REMUXED:
        try:
            _copy_stream(src, dst)
            return REMUXED
        except Exception as e:
            if not _the_files_fault(e):
                raise
            # Timestamps an MP4 can't hold, say. The audio may well still decode.
            log.warning("Couldn't copy the audio of %s as it is (%s); encoding it instead", src.name, e)
    try:
        _encode(src, dst)
    except BadInput:
        raise
    except Exception as e:
        if not _the_files_fault(e):
            raise
        raise BadInput(f"that file's audio can't be read ({getattr(e, 'strerror', None) or e})") from e
    return ENCODED


def _audio_stream(container):
    return next(s for s in container.streams if s.type == "audio")


def _copy_stream(src: Path, dst: Path) -> None:
    """Copies ``src``'s AAC stream into an .m4a as it is, with its own start as time 0."""
    with av.open(str(src)) as inp, av.open(str(dst), mode="w", format="ipod") as out:
        stream = _audio_stream(inp)
        target = out.add_stream_from_template(stream)
        start = stream.start_time
        for packet in inp.demux(stream):
            if packet.dts is None:
                continue  # the empty packet that ends the stream
            if start is None:
                start = packet.dts
            packet.dts -= start
            if packet.pts is not None:
                packet.pts -= start
            packet.stream = target
            out.mux(packet)


def to_m4a(src: str | Path, dst: str | Path) -> None:
    """Rewrites an ADTS ``.aac`` recording as ``.m4a`` without encoding it again, which is what
    the phone does when a recording ends. ``dst`` is synced before this returns."""
    _copy_stream(Path(src), Path(dst))
    with open(dst, "rb+") as f:
        os.fsync(f.fileno())


def _encode(src: Path, dst: Path) -> None:
    """Decodes ``src``'s audio and writes it as AAC in MP4, with one or two channels.

    The first frame decides the sample rate and the channels (a header can be wrong about them).
    Times are counted in samples from 0, so the recording has no gap at its start.
    """
    with av.open(str(src)) as inp, av.open(str(dst), mode="w", format="ipod") as out:
        stream = _audio_stream(inp)
        target = resampler = shape = None
        rate = written = 0

        def write(frames) -> None:
            nonlocal written
            for frame in frames:
                frame.pts, frame.time_base = written, Fraction(1, rate)
                written += frame.samples
                for packet in target.encode(frame):
                    out.mux(packet)

        for packet in inp.demux(stream):
            try:
                frames = packet.decode()
            except av.error.InvalidDataError:
                continue  # a damaged packet is skipped, as audio.decode does
            for frame in frames:
                if target is None:
                    channels = min(frame.layout.nb_channels, 2)
                    rate = next((r for r in AAC_RATES if r >= frame.sample_rate), AAC_RATES[-1])
                    target = out.add_stream("aac", rate=rate)
                    target.layout = "stereo" if channels == 2 else "mono"
                    # AAC has at most 6144 bits for each channel's 1024 samples.
                    target.bit_rate = channels * min(BITRATE_PER_CHANNEL, 6 * rate)
                now = (frame.format.name, frame.layout.name, frame.sample_rate)
                if now != shape:  # the first frame, or the audio changes on the way
                    if resampler is not None:
                        write(resampler.resample(None))
                    resampler, shape = av.AudioResampler(format="fltp", layout=target.layout, rate=rate), now
                write(resampler.resample(frame))
        if target is None:
            raise BadInput("that file's audio is empty")
        write(resampler.resample(None))
        for packet in target.encode(None):
            out.mux(packet)


def sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(BLOCK), b""):
            digest.update(block)
    return digest.hexdigest()


def file_name(name: str) -> str:
    """A file's own name, from what a browser or a path gave: no folders, no control characters."""
    base = re.split(r"[\\/]", name)[-1]
    return "".join(ch for ch in base if ch.isprintable()).strip()[:255]


def title_of(name: str) -> str:
    """A session title from a file name: the name without its extension."""
    title = " ".join(re.sub(r"\.[A-Za-z0-9]{1,5}$", "", name).split())[:200]
    return title or "Untitled"
