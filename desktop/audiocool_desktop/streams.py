"""Recordings that arrive in pieces: a microphone in a browser, or any recorder that sends as it records.

A stream is one recording on its way in. Its only real operation is "append these bytes at this
offset": the sender posts about a quarter of a second of 16-bit PCM at a time and is told how
much the server has. A piece sent at the wrong offset is refused with the right one, so a sender
whose answer got lost, or whose connection dropped, is told where to carry on from; nothing is
written twice and nothing is skipped.

On disk a stream is an ordinary session from its first moment. The audio is encoded as it
arrives and appended to ``recording-N.aac`` (ADTS AAC, as the phone records) with all its
channels, and synced about once a second. When the stream ends, the file becomes
``recording-N.m4a`` without being encoded again, the recording gets its length, and its
transcription is queued with the default model. A stream nobody has sent to for ten minutes
ends by itself.

A server that stops in the middle leaves a file that plays up to its last whole frame, and a
note of the stream in the session's sidecar. The next start picks the stream up where the disk
says it stopped: the sender, if it is still there, is told that offset and carries on; if it
isn't, the stream ends when its ten minutes are up.

While a stream runs, a live engine (engines/live.py) hears it too and gives lines that are
settled plus a tail that may still change. The settled lines are saved every few seconds as the
recording's transcript, marked as live, until the job's transcript replaces them. Transcription
jobs wait while any stream is running, as they wait on the phone while it records.

A stream of two channels can say what they are (``channelRoles``): one the microphone of
whoever is recording, the other the sound of the meeting they are in. That is kept with the
stream and stays with the recording, and is what tells that person's voice from the others'
(channels.py).

A stream can bring a picture as well as sound: a meeting recorded from a browser sends what is
on the screen as single pictures, about two a second, each with its moment on the recording's
clock. They are kept beside the audio as they arrive (``screen-N.frames``, see screen.py), and
when the stream has ended the reduced copy an imported video gets is made of them, by the job
that then reads the screen.
"""

from __future__ import annotations

import logging
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Callable

import av

from . import adts, media, screen
from . import sessionfmt as fmt
from .engines.base import SR, Cancelled
from .engines import live as live_text
from .engines.live import LiveEngine, LiveSession
from .library import Entry, Library, NotFound
from .sessionfmt import BadInput

log = logging.getLogger(__name__)

#: The one form a stream's audio comes in for now: 16-bit little-endian PCM, channels interleaved.
PCM = "pcm_s16le"
#: A stream with no sender for this long ends by itself.
IDLE_CLOSE_S = 600.0
#: Audio that has been written is synced to the disk about this often.
SYNC_EVERY_S = 1.0
#: The live lines go to the session's files this often when there are new ones, and the
#: recording's length so far at least this often.
SAVE_LINES_EVERY_S = 3.0
SAVE_LENGTH_EVERY_S = 15.0
#: How often streams are looked after: live text, syncing, saving, ending the idle ones.
TICK_S = 0.25
#: Streams that may run at once.
MAX_STREAMS = 4
#: Streams that one person may run at once, on a server people sign in to (spaces.py).
MAX_OWN_STREAMS = 2
#: The longest piece taken in one append, and the longest a stream may get.
MAX_APPEND_S = 30
MAX_STREAM_S = 12 * 3600
#: How long ending a stream waits for the live engine to settle the last phrase.
LAST_PHRASE_WAIT_S = 10.0
#: What a channel of a two-channel stream can be said to be: the microphone of the person
#: recording, and the sound of the meeting they are in (everybody else).
RECORDER, MEETING = "recorder", "meeting"
#: A picture may be from this much later than the audio that has arrived, and no later: its
#: sender stamps it with the recording's clock, which runs a moment ahead of the audio it has sent.
PICTURE_AHEAD_MS = 2000
#: A recording is missing part of its sound where its sender saw that much go missing and put
#: silence in its place (each gap seen by itself, by the moments of the sound around it), where
#: its sender measured that much missing within one minute of it (``worstMinuteMs``: what the
#: Record page warns of while it records, and which a clock's drift can't reach in a minute), or
#: where more than both of these is missing by the clock alone: the time recorded against the
#: sound that arrived, which a microphone's clock parting from the computer's moves too, by far
#: less than a hundredth (reasoned). Half a second, and a hundredth of the recording. The Record
#: page promises that the session will say so where one of the first two holds, which only grow
#: as a recording goes on (``sessionWillSay`` in static/record.js), and not on the third, which is
#: judged on the whole recording: a change here is a change there.
LOSS_MS, LOSS_SHARE = 500, 0.01
#: For a recording from a browser made before the page measured what arrived, all there is to go
#: on is the time its stream ran against the sound it holds; pauses, the setting up and the sending
#: of what the page held at the end count in that too, so only more than both of these is called
#: missing (reasoned: a minute, and a tenth of the time).
RAN_LONGER_MS, RAN_LONGER_SHARE = 60_000, 0.10
#: The places a sender may say sound went missing at, at most.
LOSS_PLACES = 200


class Conflict(Exception):
    """A piece arrived at the wrong offset; the API answers 409 with the right one."""

    def __init__(self, offset: int, durable: int):
        super().__init__(f"the stream is at offset {offset}")
        self.offset, self.durable = offset, durable


class Ahead(Exception):
    """A picture arrived for a moment the audio hasn't reached; the API answers 409 with how
    far the audio has got."""

    def __init__(self, position_ms: int):
        super().__init__(f"the audio has only got to {position_ms} ms: send the audio of a moment before its picture")
        self.position_ms = position_ms


class Stream:
    """One recording on its way in. ``lock`` lets one thread at a time write to it."""

    def __init__(self, stream_id: str, session_id: str, rec: dict, folder: Path, sample_rate: int, channels: int,
                 source: str, writer: adts.Writer, base: int = 0, lines: list[dict] | None = None, roles: list[str] | None = None):
        self.id, self.session_id, self.rec_id, self.file = stream_id, session_id, rec["id"], rec["file"]
        self.folder, self.source = folder, source
        self.sample_rate, self.channels, self.frame_bytes = sample_rate, channels, 2 * channels
        #: What the channels are, if the sender said: ["recorder", "meeting"], or the other way round.
        self.roles = list(roles) if roles else None
        #: The pictures that came with the sound, once one has (see screen.FrameFile).
        self.pictures: screen.FrameFile | None = None
        if (folder / screen.frames_name_for(self.file)).exists():  # a stream picked up after a restart
            self.pictures = screen.FrameFile(folder / screen.frames_name_for(self.file))
        self.started_ms = int(rec.get("createdAt") or fmt.now_ms())
        self.lock = threading.RLock()
        self.writer = writer
        #: PCM bytes taken so far, and how many of them no crash or power cut can lose now.
        #: ``base`` is where this writer began: 0, or where a stopped server's stream was picked up.
        self.base = self.offset = self.durable = base
        self.last_seen = self.synced_at = time.monotonic()
        #: What ended the stream ("ended", "idle"...), once it has; and the answer that was given.
        self.closed: str | None = None
        self.result: dict | None = None
        #: The live text's settled lines, and the session hearing the stream (None without live text).
        self.lines: list[dict] = list(lines or [])
        self.session: LiveSession | None = None
        self.live_note: str | None = None  # why this stream has no live text, when it should
        self._to_16k: av.AudioResampler | None = None
        self.saved_lines = len(self.lines)
        self.saved_ms = 0
        self.saved_at = time.monotonic()
        #: Whose it is, on a server people sign in to (spaces.py): their space's key, the library
        #: its session is in, what queues its job, and whether its pictures are kept. The
        #: manager gives it its own (one library for everything) when it makes or picks it up.
        self.owner = ""
        self.library: Library | None = None
        self.queue: Callable[[str, str], dict | None] | None = None
        self.keep_pictures: Callable[[], bool] = lambda: True

    @property
    def position_ms(self) -> int:
        """How much audio has arrived, as time."""
        return self.offset // self.frame_bytes * 1000 // self.sample_rate

    def append(self, offset: int | None, data: bytes) -> None:
        with self.lock:
            if self.closed is not None:
                raise NotFound("that stream has ended")
            self.last_seen = time.monotonic()
            if offset is not None and offset != self.offset:
                raise Conflict(self.offset, self.durable)
            if not data:
                return  # a keep-alive
            if offset is None:
                raise BadInput("offset is required: how many bytes of the stream came before these")
            if len(data) % self.frame_bytes:
                raise BadInput(f"a piece must be whole samples: a multiple of {self.frame_bytes} bytes")
            if (self.offset + len(data)) // self.frame_bytes > MAX_STREAM_S * self.sample_rate:
                raise BadInput(f"a stream can be {MAX_STREAM_S // 3600} hours long at most; end this one and start another")
            self.writer.write(data)
            self.offset += len(data)
            # Taken once: the streams thread lets go of the live text (it failed, or fell behind)
            # without this lock, and the piece, which is on the disk already, is taken all the same.
            session = self.session
            if session is not None:
                for mono in self._to_16k.resample(adts.pcm_frame(data, self.sample_rate, self.channels)):
                    session.feed(mono.to_ndarray().reshape(-1))
            if time.monotonic() - self.synced_at >= SYNC_EVERY_S:
                self.sync()

    def sync(self) -> None:
        with self.lock:
            if self.writer.closed:
                return
            self.writer.sync()
            if self.pictures is not None:
                self.pictures.sync()
            self.synced_at = time.monotonic()
            self.durable = min(self.offset, self.base + self.writer.settled_samples * self.frame_bytes)

    def add_picture(self, at_ms: int, data: bytes) -> bool:
        """Keeps a picture of the moment ``at_ms`` on the recording's clock; False if the
        stream has that half second's picture already (or a later one's)."""
        with self.lock:
            if self.closed is not None:
                raise NotFound("that stream has ended")
            self.last_seen = time.monotonic()
            if at_ms < 0:
                raise BadInput("at must be milliseconds from the start of the recording")
            if at_ms > self.position_ms + PICTURE_AHEAD_MS:
                raise Ahead(self.position_ms)
            if self.pictures is None:
                self.pictures = screen.FrameFile(self.folder / screen.frames_name_for(self.file))
            return self.pictures.add(at_ms, data)

    def hear(self, session: LiveSession) -> None:
        """Starts live text from the audio that arrives from now on."""
        with self.lock:
            if self.closed is not None:
                return
            session.origin_ms = self.position_ms
            # The same mix-down to 16 kHz mono that a transcription job hears (audio.decode).
            self._to_16k = av.AudioResampler(format="flt", layout="mono", rate=SR)
            self.session = session

    def take_lines(self, session: LiveSession) -> None:
        self.lines.extend(session.take_lines())

    def info(self) -> dict:
        return {
            "id": self.id, "sessionId": self.session_id, "recordingId": self.rec_id, "source": self.source,
            "format": PCM, "sampleRate": self.sample_rate, "channels": self.channels, "channelRoles": self.roles,
            "startedAt": self.started_ms, "durationMs": self.position_ms,
            "idleMs": int((time.monotonic() - self.last_seen) * 1000),
            "frames": self.pictures.count if self.pictures is not None else 0,
        }


class StreamManager:
    """The streams that are running, and the one thread that looks after them.

    ``queue(session id, recording id)`` queues a finished recording's transcription and returns
    the job. ``live`` is the engine for live text (None: streams are only recorded);
    ``before_live`` is called before it is loaded, and ``after_end`` after a stream has ended.
    ``keep_pictures`` says whether the pictures a stream sends are kept (a setting).

    On a server that people sign in to, the streams of every space are here, so that the one
    live engine hears them all and they count together; each stream has its space's library,
    queue and setting, and ``OwnStreams`` is what one space sees of them.
    """

    def __init__(self, library: Library, queue: Callable[[str, str], dict | None], live: LiveEngine | None = None,
                 before_live: Callable[[], None] | None = None, tick_s: float = TICK_S, idle_close_s: float = IDLE_CLOSE_S,
                 max_streams: int = MAX_STREAMS, keep_pictures: Callable[[], bool] = lambda: True, max_own: int = MAX_OWN_STREAMS,
                 after_end: Callable[[], None] | None = None):
        self.library, self._queue, self.live, self._before_live = library, queue, live, before_live
        self._after_end = after_end
        self.keep_pictures = keep_pictures
        self.tick_s, self.idle_close_s, self.max_streams, self.max_own = tick_s, idle_close_s, max_streams, max_own
        self._lock = threading.RLock()  # guards the two dicts and the live engine's state
        self._streams: dict[str, Stream] = {}
        self._ended: dict[str, tuple[str, dict]] = {}  # whose and the answers of streams ended lately, for an end asked twice
        self._live_lock = threading.Lock()  # one thread in the live engine at a time
        self._live_state = "off" if live is None else "idle"  # idle, loading, ready or failed
        self._live_error: str | None = None
        #: While the live engine's model waits for a GPU with room for it (``_load_live``): what it
        #: waits for, a line for people, which each stream's state says (``live.waiting``).
        self._live_waiting: str | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    # -- the streams ------------------------------------------------------------------------

    @property
    def busy(self) -> bool:
        """Whether any stream is running."""
        return bool(self._streams)

    @property
    def live_loading(self) -> bool:
        """Whether the live engine is being loaded for the streams now (it waits for a job that
        has the registry's engine, then loads)."""
        return self._live_state == "loading"

    def owners(self) -> set[str]:
        """Whose streams are running: the keys of their spaces ("" for the single-user app's).
        The jobs of each wait while theirs runs (App)."""
        with self._lock:
            return {stream.owner for stream in self._streams.values()}

    def all(self) -> list[Stream]:
        with self._lock:
            return list(self._streams.values())

    def for_session(self, session_id: str) -> list[dict]:
        return [s.info() for s in self.all() if s.session_id == session_id and s.closed is None]

    def get(self, stream_id: str) -> Stream:
        with self._lock:
            stream = self._streams.get(stream_id)
        if stream is None or stream.closed is not None:
            raise NotFound("no such stream: it has ended, or never was")
        return stream

    def _own(self, stream: Stream, space: OwnStreams | None) -> Stream:
        """Gives a stream its space's library, queue and setting (the manager's own without one)."""
        if space is None:
            stream.library, stream.queue, stream.keep_pictures = self.library, self._queue, self.keep_pictures
        else:
            stream.owner, stream.library, stream.queue, stream.keep_pictures = space.owner, space.library, space.queue, space.keep_pictures
        return stream

    def room_for(self, owner: str | None = None) -> None:
        """Raises BadInput where another stream can't be started now: by the person whose space's
        key is ``owner`` (their own limit, within the server's, and nothing said of what anybody
        else is recording), or on the single-user app (None). Asked before a team's library is
        made for one (server.py), and again as it starts (``create``)."""
        with self._lock:
            if owner is not None:
                if sum(1 for s in self._streams.values() if s.owner == owner) >= self.max_own:
                    raise BadInput(f"{self.max_own} of your recordings are streaming already; end one of them first")
                if len(self._streams) >= self.max_streams:
                    raise BadInput("this server can't take another recording just now; try again shortly")
            elif len(self._streams) >= self.max_streams:
                raise BadInput(f"{self.max_streams} recordings are streaming already; end one of them first")

    def create(self, sample_rate: int, channels: int, source: str = "", session_id: str | None = None, title: str | None = None,
               roles: list[str] | None = None, space: OwnStreams | None = None, shares: list[dict] | None = None,
               team: dict | None = None) -> Stream:
        """Starts a stream into ``session_id``, or into a new session. ``roles`` says what its
        two channels are, where the sender knows. ``space``: the space it is made in; ``shares``,
        whom a new session is shared with there (Library.set_sharing), and ``team``, in a team's
        library, who added it (Library.start_recording). Signed in, the stream's record says
        whose it is (``recorder``: the space's key), so that one into a team's library is still
        its recorder's when a restart picks it up (``recover``)."""
        library = self.library if space is None else space.library
        with self._lock:
            self.room_for(space.owner if space is not None else None)
            stream_id = secrets.token_hex(8)
            about = {"id": stream_id, "format": PCM, "sampleRate": sample_rate, "channels": channels, "source": source}
            if roles:
                about["channelRoles"] = list(roles)
            if space is not None:
                about["recorder"] = space.owner
            entry, rec = library.start_recording(session_id, about, title, shares=shares, team=team)
            try:
                writer = adts.Writer(entry.folder / rec["file"], sample_rate, channels)
            except BaseException:
                library.discard_recording(entry.id, rec["id"])
                raise
            stream = self._own(Stream(stream_id, entry.id, rec, entry.folder, sample_rate, channels, source, writer, roles=roles), space)
            self._streams[stream_id] = stream
        log.info("Stream %s: %s, %d Hz, %d channel(s)%s, into %s/%s", stream_id, source or "unnamed source", sample_rate, channels,
                 f" ({' and '.join(roles)})" if roles else "", entry.folder.name, rec["file"])
        self._look_after()
        return stream

    def append(self, stream_id: str, offset: int | None, data: bytes) -> Stream:
        stream = self.get(stream_id)
        stream.append(offset, data)
        return stream

    def finalize(self, stream_id: str) -> Stream:
        """Settles the phrase that is open (the sender paused, say), without waiting for a silence."""
        stream = self.get(stream_id)
        with stream.lock:
            stream.last_seen = time.monotonic()
            session = stream.session
        if session is not None:
            session.finalize()
            self._settle(stream, session)
        return stream

    def add_picture(self, stream_id: str, at_ms: int, data: bytes) -> dict:
        """Takes a picture of what the stream's sender had on its screen ``at_ms`` into the
        recording: ``data`` is a JPEG, WebP or PNG. One is kept for each half second of the
        recording, and none from further on than its audio has got (``Ahead``). The answer says
        whether this one was kept and how many are."""
        stream = self.get(stream_id)
        if not stream.keep_pictures():
            with stream.lock:
                stream.last_seen = time.monotonic()
            return {"kept": False, "frames": 0, "at": at_ms}
        if len(data) > screen.MAX_PICTURE_BYTES:
            raise BadInput(f"a frame can be {screen.MAX_PICTURE_BYTES // 2**20} MB at most")
        try:
            screen.picture_form(data)
        except ValueError as e:
            raise BadInput(str(e)) from e
        kept = stream.add_picture(at_ms, data)
        return {"kept": kept, "frames": stream.pictures.count if stream.pictures is not None else 0, "at": at_ms}

    def note_capture(self, stream_id: str, report: dict) -> dict:
        """Keeps what the sender measured of how much of the sound reached it (``check_capture``)
        with the stream's record, as ``capture``, where the session page finds it (``delivery``).
        Each report says all there is so far; one that covers less time than the one kept is an
        older one that came late, and is let go. Returns the one kept."""
        stream = self.get(stream_id)
        with stream.lock:
            stream.last_seen = time.monotonic()
            kept = (stream.library.require(stream.session_id).stream_info(stream.rec_id) or {}).get("capture")
            if isinstance(kept, dict) and isinstance(kept.get("recordingMs"), int) and kept["recordingMs"] > report["recordingMs"]:
                return kept
            stream.library.update_stream(stream.session_id, stream.rec_id, capture=report)
        return report

    def add_note(self, stream_id: str, text: str, offset_ms: int | None = None) -> dict:
        """A note in the stream's session, linked to ``offset_ms`` of its recording (else to now)."""
        stream = self.get(stream_id)
        return stream.library.add_note(stream.session_id, text, stream.rec_id, stream.position_ms if offset_ms is None else offset_ms)

    def state(self, stream: Stream, have: int = 0) -> dict:
        """What a sender is told after each piece: where the stream is, and its live text from
        line ``have`` on (the number of lines the sender already holds)."""
        session, lines = stream.session, stream.lines
        have = min(max(have, 0), len(lines))
        tail = session.tail if session is not None else None
        with self._lock:
            shown = self._live_state
            if stream.owner and shown == "ready" and stream.session is None and stream.live_note is None:
                # Signed in, a stream's live text is ready once the engine hears it, not when the
                # engine is: one loaded already for somebody else's recording would say there is one.
                shown = "loading"
            model = self.live_model(stream.owner)
            live = {"state": shown, "model": model[1] if model else None,
                    "error": self._live_error if self._live_state == "failed" else stream.live_note}
            if shown == "loading" and self._live_waiting is not None:
                # Its model waits for a GPU with room for it (where the server waits for room): the
                # recording goes on, and the live text starts once a GPU has room.
                live["waiting"] = self._live_waiting
        return {
            "id": stream.id, "sessionId": stream.session_id, "recordingId": stream.rec_id,
            "offset": stream.offset, "durable": stream.durable,
            "channelRoles": stream.roles,
            # Whether this server keeps pictures a stream sends, and how: how many a second of the
            # recording, how large each may be, and how many it has. None: it keeps none.
            "picture": {"fps": screen.FPS, "maxBytes": screen.MAX_PICTURE_BYTES, "maxWidth": screen.MAX_WIDTH,
                        "frames": stream.pictures.count if stream.pictures is not None else 0} if stream.keep_pictures() else None,
            "lines": [{"id": i, "s": line["s"], "e": line["e"], "t": line["t"]} for i, line in enumerate(lines[have:], have)],
            "buffer": tail["t"] if tail else "",
            "bufferStart": tail["s"] if tail else None,
            "lagMs": max(stream.position_ms - session.heard_ms, 0) if session is not None else None,
            "live": live,
            # Whether most of the sound for the last minute or so hasn't been speech, as the live
            # text heard it (engines/live.py's NotSpeech). None while no live text hears the stream,
            # or while its detector is behind the audio (NOT_SPEECH_BEHIND_S): there is nobody then
            # to say so of the sound as it is now.
            "notSpeech": self._not_speech(stream, session),
        }

    @staticmethod
    def _not_speech(stream: Stream, session: LiveSession | None) -> dict | None:
        if session is None or session.not_speech is None:
            return None
        if stream.position_ms - session.scored_ms > live_text.NOT_SPEECH_BEHIND_S * 1000:
            return None
        return session.not_speech.state()

    def live_model(self, owner: str = "") -> tuple[str, str, str] | None:
        """The live text's model: its id, name and device ("cuda" or "cpu"); None where there is
        no live text. Signed in (``owner``, a space's key), the one the settings choose
        (LiveEngine.chosen), not the one in use: that one was chosen when the first of the
        recordings under way began, and so may say that somebody else's is."""
        live = self.live
        if live is None:
            return None
        return live.chosen if owner else (live.id, live.name, live.device)

    # -- ending -----------------------------------------------------------------------------

    def end(self, stream_id: str, closed: str = "ended", owner: str | None = None) -> dict:
        """Ends a stream: its recording becomes an .m4a with a length and is queued for
        transcription. ``closed`` says what ended it. Asking again gets the same answer.
        ``owner``: only a stream of that space's (another's is no such stream)."""
        with self._lock:
            stream = self._streams.get(stream_id)
            if stream is not None and owner is not None and stream.owner != owner:
                stream = None
            if stream is None:
                ended = self._ended.get(stream_id)
                if ended is not None and (owner is None or ended[0] == owner):
                    return ended[1]
                raise NotFound("no such stream: it has ended, or never was")
        with stream.lock:
            if stream.result is None:
                stream.closed = closed
                stream.writer.close()
                if stream.pictures is not None:
                    stream.pictures.close()
                session, stream.session = stream.session, None
                if session is not None:
                    session.finalize()
                    self._settle(stream, session)
                try:
                    stream.result = self._finish(stream, closed)
                except NotFound as e:  # the session was deleted, or the phone sent it without this recording
                    log.warning("Stream %s ended, but its session no longer has the recording (%s)", stream.id, e)
                    stream.result = {"id": stream.id, "sessionId": None, "recordingId": None, "durationMs": 0, "closed": closed, "discarded": True, "frames": 0, "jobs": []}
            result = stream.result
        with self._lock:
            self._streams.pop(stream_id, None)
            self._ended[stream_id] = (stream.owner, result)
            for old in list(self._ended)[:-50]:
                del self._ended[old]
            last = not self._streams
        if last:
            self._rest_live()
        if self._after_end is not None:
            self._after_end()
        log.info("Stream %s ended (%s): %s ms", stream_id, closed, result["durationMs"])
        return result

    def _finish(self, stream: Stream, closed: str) -> dict:
        """Turns the stream's .aac into the session's finished recording and queues its job."""
        answer = {"id": stream.id, "sessionId": stream.session_id, "recordingId": stream.rec_id, "durationMs": 0, "closed": closed, "discarded": False,
                  "frames": stream.pictures.count if stream.pictures is not None else 0, "jobs": []}
        folder, aac = stream.folder, stream.folder / stream.file
        frames, valid = adts.whole_frames(aac) if aac.is_file() else (0, 0)
        if frames == 0:  # nothing ever arrived: no recording was made
            if not stream.library.discard_recording(stream.session_id, stream.rec_id):
                answer["sessionId"] = None
            return {**answer, "recordingId": None, "discarded": True, "frames": 0}
        if valid != aac.stat().st_size:  # a frame the server was killed in the middle of
            with open(aac, "rb+") as f:
                f.truncate(valid)
        if stream.lines and stream.saved_lines != len(stream.lines):
            self._save(stream)
        name, duration = stream.file, frames * adts.SAMPLES_PER_FRAME * 1000 // adts.aac_rate(stream.sample_rate)
        m4a = Path(stream.file).with_suffix(".m4a").name
        tmp = folder / f".{m4a}.{secrets.token_hex(6)}.part"
        try:
            media.to_m4a(aac, tmp)
            os.replace(tmp, folder / m4a)
            name = m4a
        except Exception as e:  # noqa: BLE001 - the .aac is a recording as it is, and stays one
            log.warning("Couldn't turn %s/%s into an .m4a (%s); keeping the .aac", folder.name, stream.file, e)
        finally:
            tmp.unlink(missing_ok=True)
        stream.library.finish_recording(stream.session_id, stream.rec_id, name, duration, closed)
        job = stream.queue(stream.session_id, stream.rec_id)
        return {**answer, "durationMs": duration, "jobs": [job] if job else []}

    def forget_session(self, session_id: str, owner: str | None = None, library: Library | None = None) -> None:
        """Lets go of the streams into a session that is being deleted (``owner``: of that space;
        ``library``: into that library, whoever records them, a team's library being recorded
        into by one of its members)."""
        for stream in self.all():
            if stream.session_id == session_id and (stream.library is library if library is not None
                                                    else owner is None or stream.owner == owner):
                with stream.lock:
                    stream.closed, stream.session = "deleted", None
                    stream.writer.abandon()
                    if stream.pictures is not None:
                        stream.pictures.abandon()
                with self._lock:
                    self._streams.pop(stream.id, None)
        if not self._streams:
            self._rest_live()

    def end_all(self, closed: str = "ended", owner: str | None = None) -> None:
        for stream in self.all():
            if owner is not None and stream.owner != owner:
                continue
            try:
                self.end(stream.id, closed)
            except Exception:  # noqa: BLE001 - one stream's trouble mustn't keep the others open
                log.exception("Couldn't end stream %s", stream.id)

    # -- across restarts --------------------------------------------------------------------

    def recover(self, space: OwnStreams | None = None) -> None:
        """Picks up the streams that a server which stopped left unfinished (``space``: in that
        space's library). One whose sender has been gone for ten minutes ends here and now; the
        others wait for theirs."""
        library = self.library if space is None else space.library
        for entry, rec_id, about in library.unfinished_streams():
            try:
                stream = self._reopen(entry, rec_id, about, library, space)
            except Exception:  # noqa: BLE001 - one bad folder mustn't keep the server from starting
                log.exception("Couldn't pick up the stream into %s", entry.folder.name)
                continue
            if time.monotonic() - stream.last_seen > self.idle_close_s:
                self.end(stream.id, "idle")
        if self._streams:
            self._look_after()

    def _reopen(self, entry: Entry, rec_id: str, about: dict, library: Library, space: OwnStreams | None = None) -> Stream:
        """A stream picked up again, in the manager's streams with its owner, library and queue
        (``_own``) from the moment it is there: the thread that looks after the streams may be
        running already (another space's are picked up first), and may end it as idle at once."""
        rec = entry.recording(rec_id)
        path = entry.folder / rec["file"]
        rate, channels = about.get("sampleRate"), about.get("channels")
        if not (isinstance(rate, int) and rate > 0 and channels in (1, 2)):
            raise ValueError("the sidecar doesn't say what form the stream's audio has")
        # How long ago the last piece arrived, before the file is touched again.
        idle = max(time.time() - path.stat().st_mtime, 0.0) if path.is_file() else self.idle_close_s + 1
        writer = adts.Writer(path, rate, channels, append=True)
        frame_bytes = 2 * channels
        # Where the sender carries on. A stream that was closed in good order wrote that down;
        # otherwise it is what the frames on the disk give back whole (all but the last).
        base = about.get("base") if isinstance(about.get("base"), dict) else {}
        frames_then, offset_then = int(base.get("frames") or 0), int(base.get("offset") or 0)
        since = max(writer.frames - frames_then - 1, 0) * adts.SAMPLES_PER_FRAME * rate // writer.rate
        offset = offset_then + since * frame_bytes
        library.update_stream(entry.id, rec_id, base={"frames": writer.frames, "offset": offset})
        live = entry.desktop_transcript(rec_id)
        lines = live["segments"] if live and live.get("live") else []
        stream_id = about.get("id") if isinstance(about.get("id"), str) and about.get("id") else secrets.token_hex(8)
        if stream_id in self._streams:  # (a sidecar copied from elsewhere: the id another stream has here)
            stream_id = secrets.token_hex(8)
        roles = check_roles(about.get("channelRoles"), channels, strict=False)
        stream = Stream(stream_id, entry.id, rec, entry.folder, rate, channels, str(about.get("source") or ""), writer, base=offset, lines=lines, roles=roles)
        stream.last_seen = time.monotonic() - idle
        self._own(stream, space)
        recorder = about.get("recorder")
        if space is not None and space.others_record and isinstance(recorder, str) and recorder and recorder != space.owner:
            # Into a team's library, by one of its members: still theirs to send the rest of.
            stream.owner = recorder
        with self._lock:
            self._streams[stream.id] = stream
        log.info("Picked up stream %s into %s/%s at offset %d (%d ms)", stream.id, entry.folder.name, rec["file"], offset, stream.position_ms)
        return stream

    def close(self) -> None:
        """The server is stopping: what has arrived is written out and synced, and each stream
        notes where it stands, so that the next start can pick it up exactly there."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(5.0)
            self._thread = None
        for stream in self.all():
            with stream.lock:
                if stream.closed is not None:
                    continue
                stream.closed, stream.session = "stopped", None
                try:
                    if stream.pictures is not None:
                        stream.pictures.close()
                    stream.writer.close()
                    self._save(stream, force=True)
                    stream.library.update_stream(stream.session_id, stream.rec_id, base={"frames": stream.writer.frames, "offset": stream.offset})
                except Exception:  # noqa: BLE001 - shutting down goes on
                    log.exception("Couldn't close stream %s cleanly", stream.id)
        with self._lock:
            self._streams.clear()
        if self.live is not None:
            self.live.unload()

    # -- looking after them -----------------------------------------------------------------

    def _look_after(self) -> None:
        """Starts the thread that looks after the streams, and the live engine's loading."""
        with self._lock:
            if self._thread is None and not self._stop.is_set():
                self._thread = threading.Thread(target=self._run, name="streams", daemon=True)
                self._thread.start()
            if self.live is None or self._live_state not in ("idle", "failed"):
                return
            self._live_state, self._live_error = "loading", None
        threading.Thread(target=self._load_live, name="live-text-load", daemon=True).start()

    def _load_live(self) -> None:
        with self._lock:
            serves = set(self._streams)  # the recordings it is loaded for

        def unwanted() -> bool:
            return self._stop.is_set() or not any(stream_id in self._streams for stream_id in serves)

        try:
            if self._before_live is not None:
                self._before_live()
            # Where the server waits for room (gpus.py), the model may wait for a GPU with room for
            # it, for as long as the recordings it is loaded for go on, and each stream's state says
            # so meanwhile (``_wait_for_room``). The recordings go on all the while: their sound is
            # written as it arrives, whatever the live text does, and only the live text waits.
            self.live.load(cancelled=unwanted, waiting=self._wait_for_room)
        except Cancelled:
            # Its recordings have ended, or the server is stopping, while it waited: no live text is
            # wanted for them now. A recording that began meanwhile has it loaded again, for itself.
            with self._lock:
                self._live_state, self._live_waiting = "idle", None
                again = bool(self._streams) and not self._stop.is_set()
            if again:
                self._look_after()
            return
        except Exception as e:  # noqa: BLE001 - no live text; the recording goes on
            log.warning("Live text isn't available: %s", e)
            with self._lock:
                self._live_state, self._live_error = "failed", (str(e).splitlines()[0][:300] if str(e) else type(e).__name__)
                self._live_waiting = None
            return
        with self._lock:
            self._live_state, self._live_waiting = "ready", None
            unused = not self._streams
        if unused:
            self._rest_live()

    def _wait_for_room(self, said: str | None) -> None:
        """While the live engine's model waits for a GPU with room for it: what it waits for, for
        the streams' state, and None once it has one. The summary model is let go of again each
        time, as before the live text loads (``before_live``): a reply for the phone that was being
        written then kept it."""
        if said is not None and self._before_live is not None:
            self._before_live()
        with self._lock:
            self._live_waiting = said

    def _rest_live(self) -> None:
        """Unloads the live engine when no stream is left, so the jobs that follow have the
        memory (the GPU's, above all) to themselves. Live text that failed is let go of too:
        the next recording loads it again from the start, waiting for a job that has the
        engine as a first load does, rather than taking up a model a job may have by then."""
        with self._lock:
            if self.live is None or self._streams or self._live_state not in ("ready", "failed"):
                return
            self._live_state = "idle"
        with self._live_lock:
            if not self._streams:
                try:
                    self.live.unload()
                except Exception:  # noqa: BLE001
                    log.exception("Couldn't unload the live engine")

    def _run(self) -> None:
        while not self._stop.wait(self.tick_s):
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - the thread has to outlive any one failure
                log.exception("Looking after the streams failed")

    def tick(self) -> None:
        """One round: end the idle streams, sync and save the others, bring the live text up to date."""
        now = time.monotonic()
        for stream in self.all():
            if stream.closed is None and now - stream.last_seen > self.idle_close_s:
                log.info("Stream %s has had no sender for %d s", stream.id, int(now - stream.last_seen))
                try:
                    self.end(stream.id, "idle")
                except Exception:  # noqa: BLE001
                    log.exception("Couldn't end idle stream %s", stream.id)
        streams = [s for s in self.all() if s.closed is None]
        for stream in streams:
            if now - stream.synced_at >= SYNC_EVERY_S:
                stream.sync()
        self._live_round(streams)
        for stream in streams:
            lines = len(stream.lines) != stream.saved_lines and now - stream.saved_at >= SAVE_LINES_EVERY_S
            length = stream.position_ms != stream.saved_ms and now - stream.saved_at >= SAVE_LENGTH_EVERY_S
            if lines or length:
                with stream.lock:
                    if stream.closed is None:
                        try:
                            self._save(stream)
                        except Exception:  # noqa: BLE001 - tried again in a few seconds
                            log.exception("Couldn't save the live text of stream %s", stream.id)
                            stream.saved_at = now

    def _live_round(self, streams: list[Stream]) -> None:
        if self.live is None or self._live_state != "ready":
            return
        for stream in streams:
            if stream.session is None and stream.live_note is None:
                stream.hear(self.live.open())
        with self._live_lock:
            hearing = [(s, s.session) for s in streams if s.session is not None]
            if not hearing or self._live_state != "ready":
                return
            try:
                self.live.step([session for _, session in hearing])
            except Exception as e:  # noqa: BLE001 - live text stops; the recordings go on
                log.exception("Live text failed")
                with self._lock:
                    self._live_state, self._live_error = "failed", (str(e).splitlines()[0][:300] if str(e) else type(e).__name__)
                for stream, _ in hearing:
                    stream.session = None
                return
            for stream, session in hearing:
                stream.take_lines(session)
                if getattr(session, "overrun", False):
                    stream.session, stream.live_note = None, "Live text fell too far behind and stopped. The recording goes on."

    def _settle(self, stream: Stream, session: LiveSession) -> None:
        """Has the live engine settle a session's last phrase now, if it gets round to it in time."""
        if self.live is None or self._live_state != "ready" or not self._live_lock.acquire(timeout=LAST_PHRASE_WAIT_S):
            return
        try:
            if self._live_state == "ready":
                self.live.step([session])
                stream.take_lines(session)
        except Exception as e:  # noqa: BLE001 - the lines so far stand
            log.warning("Couldn't settle the last live phrase of stream %s: %s", stream.id, e)
        finally:
            self._live_lock.release()

    def _save(self, stream: Stream, force: bool = False) -> None:
        """Puts the stream's settled lines and its length so far into the session's files,
        where the session page of any viewer finds them."""
        count, length = len(stream.lines), stream.position_ms
        if not force and count == stream.saved_lines and length == stream.saved_ms:
            return
        live = self.live_model(stream.owner)
        stream.library.set_live_text(
            stream.session_id, stream.rec_id, stream.lines[:count],
            model=live[0] if live else "live", model_name=f"Live text ({live[1]})" if live else "Live text",
            duration_ms=length, device=live[2] if live else None,
        )
        stream.saved_lines, stream.saved_ms, stream.saved_at = count, length, time.monotonic()


class OwnStreams:
    """The streams as one person's space sees them (spaces.py): the calls of ``StreamManager``
    that the app and the server make, for that space's streams alone, made in its library. A
    stream of another space is no such stream to it, whatever its id. Whether any stream is
    running (``busy``) is everybody's: the one live engine hears all of them.

    A person recording into a team's library has streams of theirs made in the team's library,
    queued for the team's jobs (the server makes one of these for it, with the team's
    ``library`` and ``queue``). A team's own (``others_record``) picks up after a restart the
    streams its members were recording into it, as theirs."""

    def __init__(self, manager: StreamManager, owner: str, library: Library, queue: Callable[[str, str], dict | None],
                 keep_pictures: Callable[[], bool], others_record: bool = False):
        if not owner:
            raise ValueError("a space's streams need its key")
        self.manager, self.owner, self.library, self.queue, self.keep_pictures = manager, owner, library, queue, keep_pictures
        self.others_record = others_record

    @property
    def busy(self) -> bool:
        return self.manager.busy

    @property
    def live(self) -> LiveEngine | None:
        return self.manager.live

    def all(self) -> list[Stream]:
        return [s for s in self.manager.all() if s.owner == self.owner]

    def for_session(self, session_id: str) -> list[dict]:
        return [s.info() for s in self.all() if s.session_id == session_id and s.closed is None]

    def get(self, stream_id: str) -> Stream:
        stream = self.manager.get(stream_id)
        if stream.owner != self.owner:
            raise NotFound("no such stream: it has ended, or never was")
        return stream

    def create(self, sample_rate: int, channels: int, source: str = "", session_id: str | None = None, title: str | None = None,
               roles: list[str] | None = None, shares: list[dict] | None = None, team: dict | None = None) -> Stream:
        return self.manager.create(sample_rate, channels, source, session_id, title, roles, space=self, shares=shares, team=team)

    def append(self, stream_id: str, offset: int | None, data: bytes) -> Stream:
        return self.manager.append(self.get(stream_id).id, offset, data)

    def finalize(self, stream_id: str) -> Stream:
        return self.manager.finalize(self.get(stream_id).id)

    def add_picture(self, stream_id: str, at_ms: int, data: bytes) -> dict:
        return self.manager.add_picture(self.get(stream_id).id, at_ms, data)

    def note_capture(self, stream_id: str, report: dict) -> dict:
        return self.manager.note_capture(self.get(stream_id).id, report)

    def add_note(self, stream_id: str, text: str, offset_ms: int | None = None) -> dict:
        return self.manager.add_note(self.get(stream_id).id, text, offset_ms)

    def state(self, stream: Stream, have: int = 0) -> dict:
        return self.manager.state(stream, have)

    def live_model(self) -> tuple[str, str, str] | None:
        return self.manager.live_model(self.owner)

    def end(self, stream_id: str, closed: str = "ended") -> dict:
        return self.manager.end(stream_id, closed, owner=self.owner)

    def forget_session(self, session_id: str) -> None:
        self.manager.forget_session(session_id, owner=self.owner, library=self.library)

    def end_all(self, closed: str = "ended") -> None:
        self.manager.end_all(closed, owner=self.owner)

    def recover(self) -> None:
        self.manager.recover(space=self)


def check_roles(value: Any, channels: int, strict: bool = True) -> list[str] | None:
    """What a stream's channels are said to be: None if nothing is said, else the two roles in
    the channels' order. Anything else is refused (``strict``) or taken for nothing said."""
    if value is None:
        return None
    if channels == 2 and isinstance(value, list) and sorted(str(role) for role in value) == sorted((RECORDER, MEETING)) and all(isinstance(role, str) for role in value):
        return list(value)
    if strict:
        raise BadInput(f'channelRoles must be ["{RECORDER}", "{MEETING}"] (or the other way round) for a stream of two channels, or left out')
    return None


def check_format(body: Any) -> tuple[int, int, str, str | None, str | None, list[str] | None]:
    """What a request to start a stream asks for: sample rate, channels, source, session, title
    and what the channels are."""
    if not isinstance(body, dict):
        raise BadInput('expected {"format": "pcm_s16le", "sampleRate": 48000, "channels": 2}')
    if body.get("format", PCM) != PCM:
        raise BadInput(f"the only format streams take is {PCM}: 16-bit little-endian PCM, channels interleaved")
    rate, channels = body.get("sampleRate"), body.get("channels")
    if isinstance(rate, bool) or not isinstance(rate, int) or not 8_000 <= rate <= 192_000:
        raise BadInput("sampleRate must be a whole number from 8000 to 192000")
    if isinstance(channels, bool) or channels not in (1, 2):
        raise BadInput("channels must be 1 or 2")
    source = body.get("source", "")
    if not isinstance(source, str) or len(source) > 200:
        raise BadInput("source must be a short text saying what is recording")
    session_id = body.get("sessionId")
    if session_id is not None and not (isinstance(session_id, str) and fmt.SESSION_ID.fullmatch(session_id)):
        raise BadInput("invalid session id")
    title = body.get("title")
    if title is not None and (not isinstance(title, str) or len(title) > 10_000):
        raise BadInput("title must be text")
    roles = check_roles(body.get("channelRoles"), channels)
    return rate, channels, " ".join(source.split()), session_id, (title.strip() or None) if title else None, roles


def check_capture(body: Any) -> dict:
    """What a sender (the Record page) says it measured of how much of the sound reached it,
    all of it so far: how it read the sound (``how``: "track", straight from the microphone's
    track, or "graph", through an audio graph), how long it has been recording, pauses left out
    (``recordingMs``), how much of that is missing (``lostMs``), how much of that it put back as
    silence (``filledMs``), the most it measured missing within any one minute of the recording
    (``worstMinuteMs``; a page from before it measured that leaves it out, and it is taken as 0),
    how many times it saw sound go missing (``gaps``), and where it put the silence in
    (``places``: [[ms into the recording, ms long], ...])."""
    if not isinstance(body, dict):
        raise BadInput('expected {"recordingMs": 60000, "lostMs": 0, ...}')
    how = body.get("how")
    if how not in (None, "track", "graph"):
        raise BadInput('how must be "track" or "graph"')
    report: dict[str, Any] = {"how": how}
    for key in ("recordingMs", "lostMs", "filledMs", "worstMinuteMs", "gaps"):
        value = body.get(key, 0)
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= fmt.MAX_MS:
            raise BadInput(f"{key} must be a whole number, 0 or more")
        report[key] = value
    places = body.get("places", [])
    if not isinstance(places, list) or len(places) > LOSS_PLACES or not all(
            isinstance(p, list) and len(p) == 2 and all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= fmt.MAX_MS for v in p) for p in places):
        raise BadInput(f"places must be at most {LOSS_PLACES} pairs [ms into the recording, ms long]")
    report["places"] = [list(p) for p in places]
    report["at"] = fmt.now_ms()
    return report


def delivery(about: dict | None, held_ms: int) -> dict | None:
    """Whether a recording that arrived as a stream is missing part of its sound, from what its
    stream's record keeps (``about``) and how long the recording is (``held_ms``); None where
    nothing is known.

    Where its sender measured it (``capture``, see check_capture), that is what counts, beside
    the server's own check: the time the sender says it spent recording against the sound that
    arrived, which tells of sound lost and not put back as silence. What it measured missing
    within a minute counts whatever the recording's length (LOSS_MS); a report from before the
    page measured that is judged without it. Where it didn't (a recording
    from a browser made before the page measured it), the time the stream ran is set against the
    sound it holds; that can't tell sound lost from a pause, and says so (``measuredBy``)."""
    if not isinstance(about, dict):
        return None
    held = max(int(held_ms or 0), 0)
    capture = about.get("capture")
    if isinstance(capture, dict) and isinstance(capture.get("recordingMs"), int):
        recording, filled = capture["recordingMs"], int(capture.get("filledMs") or 0)
        ended = about.get("state") == "ended"
        # (While it runs, the sound that has arrived is behind what the page has recorded.)
        unaccounted = max(recording - held, 0) if ended else 0
        unfilled = max(int(capture.get("lostMs") or 0) - filled, unaccounted)
        worst = int(capture.get("worstMinuteMs") or 0)
        return {"measuredBy": "page", "how": capture.get("how"), "recordingMs": recording, "heldMs": held, "missingMs": filled + unfilled,
                "filledMs": filled, "worstMinuteMs": worst, "gaps": int(capture.get("gaps") or 0), "places": capture.get("places") or [],
                # (The Record page promises the first and the last of these: sessionWillSay.)
                "missing": filled >= LOSS_MS or unfilled >= max(LOSS_MS, LOSS_SHARE * recording) or worst >= LOSS_MS}
    started, ended_at = about.get("startedAt"), about.get("endedAt")
    if (about.get("state") != "ended" or about.get("closed") != "ended" or not str(about.get("source") or "").startswith("Browser")
            or not isinstance(started, int) or not isinstance(ended_at, int) or ended_at <= started):
        return None
    ran = ended_at - started
    missing = max(ran - held, 0)
    return {"measuredBy": "server", "ranMs": ran, "heldMs": held, "missingMs": missing,
            "missing": missing >= max(RAN_LONGER_MS, RAN_LONGER_SHARE * ran)}
