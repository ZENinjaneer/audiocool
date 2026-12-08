"""Who is at the microphone: the two channels of a meeting recorded from a browser.

A meeting recorded on the Record page has two channels that say what they are (``channelRoles``,
see streams.py): the microphone of the person recording, and the meeting's sound, which is
everybody else. A meeting app never sends anybody their own voice, so the person recording is
heard on the microphone and not in the meeting's sound. Everybody else is in the meeting's sound,
and reaches the microphone only as an echo of the loudspeakers or, for somebody in the same room
who is in the meeting on a device of their own, through the air. Either way they are on both
channels at once, and not much louder on the microphone than in the meeting: an echo is weaker
than what it echoes, and the meeting app brings everybody's voice up to a speaking level.

So each channel's level is measured for every tenth of a second (``levels``), and set against
that channel's own background: the level it stays above but for its quietest ``QUIET_SHARE``,
never taken for less than ``FLOOR_DB``. That way the two channels compare however loud each was
captured, and a hiss in the meeting or a fan behind the microphone counts as silence. A moment is

- **heard** when either channel is ``HEARD_DB`` or more above its background;
- **the microphone's** when the microphone is heard, and is at least ``MARGIN_DB`` further above
  its background than the meeting's sound is above its own.

A voice heard on both channels at comparable levels is not the microphone's, however loud it is
on the microphone: an echo of the loudspeakers, somebody in the room, or the person recording
talking over somebody in the meeting. Only where the meeting is quiet, or much quieter than the
microphone, is a moment the microphone's.

What that is used for:

- ``measure``: for each voice of a recording's speaker turns, how much of the speech it had to
  itself was heard, and how much of that was the microphone's. naming.py makes of it the claim
  that a voice is the person recording, and names it so.
- The screen gives no words to the participant marked on it at moments that are the
  microphone's, and doesn't count those moments as evidence about anybody (``mine`` in
  screenread.py): the person recording is speaking then, whichever tile the meeting app marks.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, NamedTuple

import av
import numpy as np

from .screenread import GRID_MS
from .streams import MEETING, RECORDER

#: A channel's background is the level it is above for all but this share of the recording...
QUIET_SHARE = 0.05
#: ...and never less than this (dB below full scale): quieter than this is silence.
FLOOR_DB = -70.0
#: Sound on a channel is this far above its background (dB).
HEARD_DB = 12.0
#: A moment is the microphone's when the microphone is this much further above its background
#: than the meeting's sound is above its own (dB). An echo of the loudspeakers, or somebody in
#: the room, is on both channels and never this much stronger on the microphone.
MARGIN_DB = 15.0
#: What a channel with nothing in it at all measures (dB).
SILENT_DB = -100.0


class Moments(NamedTuple):
    """For each tenth of a second of a recording: whether anything is heard, and whether it is
    the microphone's alone (the person recording)."""

    heard: np.ndarray
    mine: np.ndarray


def levels(path: str | Path) -> np.ndarray:
    """The level of each channel of an audio file for each ``GRID_MS`` of it, in dB below full
    scale: an array of (channels, steps). Decoded a piece at a time, so that an hour of meeting
    takes the room of its levels and not of its sound. A first frame that starts late is
    preceded by silence, as ``audio.decode`` does it, so that step k is k tenths of a second
    into the recording's timeline."""
    sums: list[np.ndarray] = []
    with av.open(str(path)) as container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            raise ValueError(f"{Path(path).name} has no audio")
        pending: list[np.ndarray] = []  # samples not yet measured, (channels, samples) each
        count = 0
        step = converter = None
        first = True
        for packet in container.demux(stream):
            try:
                frames = packet.decode()
            except av.error.InvalidDataError:
                continue
            for frame in frames:
                if step is None:
                    step = max(frame.sample_rate * GRID_MS // 1000, 1)
                    if frame.format.name != "fltp":
                        converter = av.AudioResampler(format="fltp", layout=frame.layout.name, rate=frame.sample_rate)
                for piece in converter.resample(frame) if converter is not None else [frame]:
                    data = piece.to_ndarray().astype(np.float64)
                    if first:
                        first = False
                        if piece.pts is not None and piece.time_base is not None and 0 < float(piece.pts * piece.time_base) < 30:
                            pending.append(np.zeros((data.shape[0], int(round(float(piece.pts * piece.time_base) * piece.sample_rate)))))
                            count += pending[-1].shape[1]
                    pending.append(data)
                    count += data.shape[1]
                    if count >= 100 * step:  # ten seconds at a time
                        block = np.concatenate(pending, axis=1)
                        whole = block.shape[1] // step
                        sums.append(np.square(block[:, :whole * step]).reshape(block.shape[0], whole, step).mean(axis=2))
                        pending, count = [block[:, whole * step:]], block.shape[1] - whole * step
        if count:
            block = np.concatenate(pending, axis=1)
            whole = -(-block.shape[1] // step)
            padded = np.zeros((block.shape[0], whole * step))
            padded[:, :block.shape[1]] = block
            # The last step counts only the samples there are.
            power = np.square(padded).reshape(block.shape[0], whole, step).sum(axis=2)
            counts = np.minimum(np.arange(1, whole + 1) * step, block.shape[1]) - np.arange(whole) * step
            sums.append(power / counts)
    if not sums:
        return np.full((1, 0), SILENT_DB)
    power = np.concatenate(sums, axis=1)
    return np.maximum(10 * np.log10(np.maximum(power, 1e-12)), SILENT_DB)


def background(level: np.ndarray) -> float:
    """A channel's background: the level it is above but for its quietest ``QUIET_SHARE``."""
    return max(float(np.quantile(level, QUIET_SHARE)) if len(level) else FLOOR_DB, FLOOR_DB)


def moments(db: np.ndarray, roles: list[str]) -> Moments:
    """Which moments are heard, and which are the microphone's (the module's rule), from the
    levels of a recording whose channels are ``roles``."""
    mic, meeting = db[roles.index(RECORDER)], db[roles.index(MEETING)]
    mic_up = np.maximum(mic - background(mic), 0.0)
    meeting_up = np.maximum(meeting - background(meeting), 0.0)
    return Moments(heard=(mic_up >= HEARD_DB) | (meeting_up >= HEARD_DB), mine=(mic_up >= HEARD_DB) & (mic_up - meeting_up >= MARGIN_DB))


def fit(flags: np.ndarray, cells: int) -> np.ndarray:
    """Flags on the grid cut or padded (with False) to ``cells``."""
    out = np.zeros(cells, bool)
    out[:min(cells, len(flags))] = flags[:cells]
    return out


def _on_grid(stretches: Iterable[tuple[int, int]], cells: int) -> np.ndarray:
    out = np.zeros(cells, bool)
    for start, end in stretches:
        out[min(start // GRID_MS, cells):min(-(-end // GRID_MS), cells)] = True
    return out


def measure(found: Moments, turns: list[tuple[int, int, int]], nobody: Iterable[tuple[int, int]] = ()) -> dict:
    """Sets a recording's moments against its speaker turns ``(start ms, end ms, voice)``.
    ``nobody`` are the stretches of speech that are no voice's (lines of the transcript nobody
    was heard saying): no voice has that time to itself. Returns the part of
    ``names.evidence[<recording>].microphone`` that is measured::

        {"heardMs": 2410000, "micMs": 702000,
         "voices": {"1000": {"aloneMs": 610000, "heardMs": 540000, "micMs": 531000}, ...}}

    Of a voice, ``aloneMs`` is the speech it had to itself, ``heardMs`` how much of that
    something was heard (not the pauses inside its turns), and ``micMs`` how much of that was
    the microphone's. ``heardMs`` and ``micMs`` at the top are the whole recording's.
    """
    nobody = [(start, end) for start, end in nobody if end > start]
    cells = max([len(found.heard)] + [-(-end // GRID_MS) for _, end, _ in turns] + [-(-end // GRID_MS) for _, end in nobody])
    heard, mine = fit(found.heard, cells), fit(found.mine, cells)
    voices = sorted({voice for _, _, voice in turns})
    speaking = {voice: _on_grid(((s, e) for s, e, v in turns if v == voice), cells) for voice in voices}
    talkers = sum((speaking[voice].astype(np.int16) for voice in voices), _on_grid(nobody, cells).astype(np.int16))
    out: dict = {"heardMs": int(heard.sum()) * GRID_MS, "micMs": int(mine.sum()) * GRID_MS, "voices": {}}
    for voice in voices:
        alone = speaking[voice] & (talkers == 1)
        out["voices"][str(voice)] = {"aloneMs": int(alone.sum()) * GRID_MS, "heardMs": int((alone & heard).sum()) * GRID_MS,
                                     "micMs": int((alone & mine).sum()) * GRID_MS}
    return out
