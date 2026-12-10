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

The two channels need not be in step. A browser can hand over a window's or a tab's sound at
another moment than the microphone's, so where the meeting's sound reaches the microphone as
well, through the loudspeakers, the same voice is on both channels a little apart. Played or
mixed as they are, every sentence is there twice, and no model reads that well. So how far apart
the channels are is measured from the sound itself (``lag_ms``) and kept with the recording. The
moments above are then taken with the microphone moved into step; a model is given one track
(``heard``), the meeting's sound as it is and the microphone only where it has the person
recording (``own_voice``); and the session page plays the two in step. Where the microphone
holds no copy of the meeting's sound (headphones), nothing of this changes anything.

A person listening is another matter. Even in step, the two channels played together have
everybody the microphone picked up twice: the loudspeakers' sound reaches it by many paths at
once, off the walls of the room, and somebody beside the person recording who is in the meeting
on a device of their own is on the microphone first and in the meeting's sound later, by another
delay than the lag. So the session page starts on both channels only for a recording whose
microphone has nothing of the meeting (``mic_has_meeting``: headphones, say), and on the
meeting's sound alone for any other, and wherever that isn't known. How much of the meeting's
sound is on the microphone (``copied``) is measured with the lag, from the same levels, and kept
beside it.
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
#: How the two channels sit in time is looked for in stretches of ``LAG_WINDOW_S`` seconds, one
#: every ``LAG_EVERY_S``, at ``LAG_RATE`` samples a second, sliding one channel against the other
#: by up to ``LAG_MOST_MS`` either way...
LAG_WINDOW_S, LAG_EVERY_S, LAG_RATE, LAG_MOST_MS = 30, 60, 8000, 1500
#: ...a stretch says where they fit when its best place stands this many times above the median
#: of the others...
LAG_SHARP = 8.0
#: ...and the recording's lag is where at least this share of those stretches agree, to within
#: ``LAG_AGREE_MS``. The others may fit elsewhere: a sound that reached both channels at once, say.
LAG_AGREEING, LAG_AGREE_MS = 0.6, 100
#: An echo is there all the time the meeting's sound is: the lag is taken only where the
#: microphone, moved into step by it, is ``ECHO_ABOVE_DB`` or more above its background through at
#: least ``ECHO_HEARD`` of the moments the meeting's channel is heard. (Two unrelated sounds can
#: fit each other too, by their edges.) A microphone in a noisy room has its echo little above
#: its background: less than ``HEARD_DB``. The same terms tell whether a microphone has the
#: meeting's sound at all, for the session page (``copied``); there they were chosen by reasoning,
#: and have not been measured on open data.
ECHO_HEARD, ECHO_ABOVE_DB = 0.5, 6.0
#: In step, the microphone's echo of the meeting's sound may come this long before it (ms: the
#: lag is one figure for a whole recording) and goes on this long after it, in the room...
ECHO_BEFORE_MS, ECHO_AFTER_MS = 100, 400
#: ...fading by this much every tenth of a second (dB)...
ECHO_FADE_DB = 6.0
#: ...and the microphone has the person recording, not that echo, where it is this much louder
#: than the echo to be expected there (dB).
ECHO_MARGIN_DB = 10.0
#: Between two moments that are the person recording, ``GAP_MS`` or less (ms) where the microphone
#: is still heard, or no echo is, are them too (a dip between words, a breath); and so is up to
#: ``EDGE_MS`` (ms) on either side of their speech where the microphone is heard (a word's rise
#: and fall). A model is given no stretch of them shorter than ``SHORTEST_MS`` (ms).
GAP_MS, EDGE_MS, SHORTEST_MS = 300, 100, 200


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


def moments(db: np.ndarray, roles: list[str], lag: int | None = None) -> Moments:
    """Which moments are heard, and which are the microphone's (the module's rule), from the
    levels of a recording whose channels are ``roles``. With ``lag`` (``lag_ms``) the
    microphone is moved by that much first, so that a sound is set against itself: the moments
    are then those of the meeting's channel, which the transcript's times are too."""
    mic, meeting = _in_step(db[roles.index(RECORDER)], lag), db[roles.index(MEETING)]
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


# ---------------------------------------------------------------------------------------------
# The two channels in step, and what a model is given of them


def _in_step(level: np.ndarray, lag: int | None) -> np.ndarray:
    """The microphone's levels moved ``lag`` ms later (earlier, if negative), to the nearest
    tenth of a second: silence where nothing was."""
    cells = int(round((lag or 0) / GRID_MS))
    out = np.full(len(level), SILENT_DB)
    if cells >= 0:
        out[cells:] = level[:max(len(level) - cells, 0)]
    else:
        out[:cells] = level[-cells:]
    return out


def _stretches(path: str | Path, window: int, every: int):
    """Stretches of a two-channel file, ``window`` samples of every ``every``, at ``LAG_RATE``:
    arrays of (samples, 2), 16-bit. Nothing for a file that hasn't two channels. The stretches
    don't overlap: ``window`` is no longer than ``every``."""
    if window > every:
        raise ValueError("stretches looked at for the lag can't overlap")
    with av.open(str(path)) as container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None or stream.codec_context.channels != 2:
            return
        resampler = av.AudioResampler(format="s16", layout="stereo", rate=LAG_RATE)
        at, start, kept = 0, 0, []  # samples read so far; where the stretch being gathered starts; its pieces
        for packet in container.demux(stream):
            try:
                frames = packet.decode()
            except av.error.InvalidDataError:
                continue
            for frame in frames:
                for piece in resampler.resample(frame):
                    data = piece.to_ndarray().reshape(-1, 2)
                    first, last = max(start - at, 0), min(start + window - at, len(data))
                    if last > first:
                        kept.append(data[first:last].copy())
                    at += len(data)
                    if at >= start + window:
                        yield np.concatenate(kept)
                        kept, start = [], start + every
        if kept:
            yield np.concatenate(kept)


def lag_ms(path: str | Path, roles: list[str], db: np.ndarray | None = None) -> int | None:
    """How much later (ms) the meeting's sound is on its own channel than on the microphone's
    (negative: sooner), for a recording whose microphone has that sound too. None where the
    microphone holds no copy of it to tell by (somebody recording with headphones on), or where
    the stretches that do don't mostly agree. ``db`` are the recording's levels (``levels``),
    where they have been measured already.

    Each stretch's two channels are slid against each other with every pitch counting alike,
    however loud (the phase transform): in a room, where the echo is coloured by the loudspeakers
    and the walls, the place where the two fit then stands far above the others, or none does.
    That way the sharp edges of two unrelated sounds can fit each other as well, so the lag found
    is then held to the levels: in step by it, the microphone has to be heard while the meeting is
    (``ECHO_HEARD``)."""
    window, every, most = LAG_WINDOW_S * LAG_RATE, LAG_EVERY_S * LAG_RATE, LAG_MOST_MS * LAG_RATE // 1000
    found: list[float] = []
    for block in _stretches(path, window, every):
        mic, meeting = block[:, roles.index(RECORDER)].astype(np.float32), block[:, roles.index(MEETING)].astype(np.float32)
        if len(block) < 5 * LAG_RATE or min(float(mic.std()), float(meeting.std())) < 30:  # too short, or a channel as good as silent
            continue
        size = 1 << (2 * len(block) - 1).bit_length()
        cross = np.fft.rfft(mic, size) * np.conj(np.fft.rfft(meeting, size))
        fit = np.fft.irfft(cross / (np.abs(cross) + 1e-9), size)
        fit = np.abs(np.concatenate([fit[-most:], fit[:most + 1]]))
        best = int(np.argmax(fit))
        if fit[best] >= LAG_SHARP * (float(np.median(fit)) + 1e-12):
            # The microphone has the meeting's sound ``best - most`` samples after its own channel does.
            found.append((most - best) * 1000 / LAG_RATE)
    if not found:
        return None
    middle = float(np.median(found))
    agreeing = [lag for lag in found if abs(lag - middle) <= LAG_AGREE_MS]
    if len(agreeing) < LAG_AGREEING * len(found):
        return None
    lag = int(round(float(np.median(agreeing))))
    db = levels(path) if db is None else db
    mic, meeting = _in_step(db[roles.index(RECORDER)], lag), db[roles.index(MEETING)]
    cells = min(len(mic), len(meeting))
    meeting_heard = meeting[:cells] - background(meeting) >= HEARD_DB
    echoed = meeting_heard & (mic[:cells] - background(mic) >= ECHO_ABOVE_DB)
    return lag if meeting_heard.any() and echoed.sum() >= ECHO_HEARD * meeting_heard.sum() else None


def copied(db: np.ndarray, roles: list[str]) -> float:
    """How much of the meeting's sound is on the microphone too, from the recording's levels: of
    the moments the meeting's channel is heard, the share at which the microphone is
    ``ECHO_ABOVE_DB`` or more above its background, with the microphone moved by whatever
    whole number of tenths of a second, up to ``LAG_MOST_MS`` either way, makes that share
    greatest. It needs no lag: an echo that ``lag_ms`` can't place, or that is too blurred by the
    room to be placed, still keeps the microphone above its background while the meeting is heard.

    Through loudspeakers that is most of those moments, which is what ``lag_ms`` asks of an echo
    (``ECHO_HEARD``). With headphones it is the moments the person recording talks over the
    meeting, or answers so soon after it that the two meet at some offset: far fewer. A
    microphone that was silent, or that echo cancellation left only the faintest copy on, gives
    next to nothing, and playing it beside the meeting adds nothing that can be heard twice. 0
    where the meeting's channel is never heard."""
    mic, meeting = db[roles.index(RECORDER)], db[roles.index(MEETING)]
    cells = min(len(mic), len(meeting))
    mic, meeting = mic[:cells], meeting[:cells]
    meeting_heard = meeting - background(meeting) >= HEARD_DB
    if not meeting_heard.any():
        return 0.0
    floor, most = background(mic), LAG_MOST_MS // GRID_MS
    best = max(int((meeting_heard & (_in_step(mic, shift * GRID_MS) - floor >= ECHO_ABOVE_DB)).sum()) for shift in range(-most, most + 1))
    return round(best / int(meeting_heard.sum()), 3)


def mic_has_meeting(lag: int | None, share: float | None) -> bool | None:
    """Whether a recording's microphone has the meeting's sound too, from what is kept of its
    channels: how far apart they are (``lag_ms``) and how much of the meeting is on the
    microphone (``copied``). A lag is found only where the microphone has that sound; where none
    was, the share decides, by the terms ``lag_ms`` holds an echo to (``ECHO_HEARD``). None where
    it can't be told: the share wasn't measured (a recording measured before it was kept)."""
    if lag is not None:
        return True
    if share is None:
        return None
    return share >= ECHO_HEARD


def _runs(flags: np.ndarray) -> list[tuple[int, int]]:
    """Where each run of True starts and ends (the cell after it)."""
    edges = np.flatnonzero(np.diff(np.concatenate([[0], flags.astype(np.int8), [0]])))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def own_voice(db: np.ndarray, roles: list[str], lag: int) -> np.ndarray:
    """For each tenth of a second of a recording whose microphone has the meeting's sound too,
    ``lag`` ms before its own channel does (``lag_ms``): whether the microphone, moved into step,
    has the person recording. On the meeting channel's timeline, from the levels ``levels`` gives.

    The meeting's sound reaches the microphone about as much louder or quieter all through a
    recording: by how much is measured where both channels are heard, which is mostly that echo.
    The echo to expect at a moment is then the meeting's sound around it, fading after it as in a
    room (``ECHO_AFTER_MS``, ``ECHO_FADE_DB``), by that much; and the microphone is the person
    recording where it is heard and ``ECHO_MARGIN_DB`` louder than that. Somebody who answers at
    once keeps the start of the answer, and somebody who talks over the meeting is kept where they
    are that much louder than its echo on the microphone; what is quieter is lost, as the price of
    not hearing everybody twice."""
    mic, meeting = _in_step(db[roles.index(RECORDER)], lag), db[roles.index(MEETING)]
    cells = min(len(mic), len(meeting))
    mic, meeting = mic[:cells], meeting[:cells]
    mic_floor = background(mic)
    mic_heard = mic - mic_floor >= HEARD_DB
    both = mic_heard & (meeting - background(meeting) >= HEARD_DB)
    coupling = float(np.median(mic[both] - meeting[both])) if both.sum() >= 10 else 0.0
    expected = meeting.copy()
    for k in range(1, ECHO_AFTER_MS // GRID_MS + 1):
        expected[k:] = np.maximum(expected[k:], meeting[:-k] - k * ECHO_FADE_DB)
    for k in range(1, ECHO_BEFORE_MS // GRID_MS + 1):
        expected[:-k] = np.maximum(expected[:-k], meeting[k:])
    expected += coupling
    keep = mic_heard & (mic >= expected + ECHO_MARGIN_DB)
    # The dips between words and the rise and fall of a word go with the words...
    along = mic_heard | (expected < mic_floor + HEARD_DB)
    runs = _runs(keep)
    for (_, end), (start, _) in zip(runs, runs[1:]):
        if (start - end) * GRID_MS <= GAP_MS and along[end:start].all():
            keep[end:start] = True
    edge = EDGE_MS // GRID_MS
    for start, end in _runs(keep):
        before, after = start, end
        while before > max(start - edge, 0) and mic_heard[before - 1]:
            before -= 1
        while after < min(end + edge, cells) and mic_heard[after]:
            after += 1
        keep[before:after] = True
    # ...and a moment alone is a click or a cough, not worth a model's while.
    for start, end in _runs(keep):
        if (end - start) * GRID_MS < SHORTEST_MS:
            keep[start:end] = False
    return keep


def _decoded(path: str | Path, sample_rate: int) -> np.ndarray:
    """A two-channel file as float samples at ``sample_rate``, (samples, 2), on the file's
    timeline as ``audio.decode`` has it: damaged packets skipped, a late start preceded by
    silence."""
    chunks: list[np.ndarray] = []
    with av.open(str(path)) as container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            raise ValueError(f"{Path(path).name} has no audio")
        resampler = av.AudioResampler(format="flt", layout="stereo", rate=sample_rate)
        first = True
        for packet in container.demux(stream):
            try:
                frames = packet.decode()
            except av.error.InvalidDataError:
                continue
            for frame in frames:
                if first:
                    first = False
                    if frame.pts is not None and frame.time_base is not None and 0 < float(frame.pts * frame.time_base) < 30:
                        chunks.append(np.zeros((int(round(float(frame.pts * frame.time_base) * sample_rate)), 2), np.float32))
                chunks.extend(out.to_ndarray().reshape(-1, 2) for out in resampler.resample(frame))
        chunks.extend(out.to_ndarray().reshape(-1, 2) for out in resampler.resample(None))
    return np.concatenate(chunks) if chunks else np.zeros((0, 2), np.float32)


def one(path: str | Path, roles: list[str], which: str, lag: int | None = None, sample_rate: int = 16_000) -> np.ndarray:
    """One channel of a meeting recorded on two, as a model is given it when that is chosen: mono
    float32 at ``sample_rate``, on the meeting channel's timeline (the microphone moved into step
    by ``lag``, where there is one). ``which`` is ``RECORDER`` or ``MEETING``."""
    both = _decoded(path, sample_rate)
    track = np.ascontiguousarray(both[:, roles.index(which)])
    shift = min(abs(int(round((lag or 0) * sample_rate / 1000))), len(track)) if which == RECORDER else 0
    if shift:
        moved = np.zeros_like(track)
        if lag > 0:
            moved[shift:] = track[:len(track) - shift]
        else:
            moved[:len(track) - shift] = track[shift:]
        track = moved
    return track


def heard(path: str | Path, roles: list[str], lag: int, db: np.ndarray | None = None, sample_rate: int = 16_000) -> np.ndarray:
    """What a model is given of a meeting recorded on two channels whose microphone has the
    meeting's sound too, ``lag`` ms apart (``lag_ms``): one track, mono float32 at
    ``sample_rate``, on the meeting channel's timeline. The meeting's sound as it is, and the
    microphone moved into step and only where it has the person recording (``own_voice``), so
    that every voice is in it once. ``db`` are the recording's levels, where they have been
    measured already."""
    keep = own_voice(levels(path) if db is None else db, roles, lag)
    both = _decoded(path, sample_rate)
    mic, out = both[:, roles.index(RECORDER)], np.array(both[:, roles.index(MEETING)], np.float32)
    count = len(out)
    shift = int(round(lag * sample_rate / 1000))  # the microphone's sample t is the meeting's t + shift
    cell = sample_rate * GRID_MS // 1000
    # The microphone comes in and goes out over a fiftieth of a second, not at a click. Only the
    # stretches kept are copied, one at a time: an hour of meeting is long.
    ramp = np.linspace(0.0, 1.0, max(sample_rate // 50, 2), dtype=np.float32)
    for start, end in _runs(keep):
        first, last = max(start * cell - shift, 0), min(min(end * cell, count) - shift, count)
        if last <= first:
            continue
        piece = mic[first:last].astype(np.float32)
        fade = min(len(ramp), len(piece) // 2)
        piece[:fade] *= ramp[:fade]
        piece[len(piece) - fade:] *= ramp[:fade][::-1]
        out[first + shift:last + shift] += piece
    return out
