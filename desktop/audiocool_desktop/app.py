"""Wires the parts together: settings, library, models and the job queue."""

from __future__ import annotations

import contextlib
import copy
import io
import logging
import re
import secrets
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Callable

import numpy as np

from . import DESKTOP_DIR, audio, channels, gpuhold, gpus, models_cache, naming, people, portraits, recap, screen, screenread, sharing, slides, slidetext, talkover, turns
from . import sessionfmt as fmt
from .config import Config
from .engines import Registry, is_gpu_failure, share_threads
from .engines.base import Cancelled
from .engines.live import LiveEngine, SharedLive, default_live
from .jobs import RECAP, SCREEN, SLIDES, SPEAKERS, TRANSCRIBE, VOICES, JobQueue, PutOff
from .library import SLIDE_TEXT_CHARS, SLIDES_DIR, Library, NotFound, turns_key
from .sessionfmt import BadInput
from .streams import OwnStreams, StreamManager
from .summaries import MODEL_ID, MODEL_NAME, NEEDS_MIB, NoRoom, Summaries

log = logging.getLogger(__name__)

#: Free GPU memory after this long without a transcription.
UNLOAD_AFTER_S = 600
#: The levels of this many recordings' two channels are kept in memory (channels.py): a
#: recording's speakers are made and measured several times as its jobs come in one by one.
LEVELS_KEPT = 4
#: The copies of a recording's track made for the models (``file_for_models``) are named so, in
#: the system's temporary folder; one older than ``STALE_TRACK_S`` is left from an app that was
#: stopped mid-job, and goes when the app starts.
TRACK_PREFIX, STALE_TRACK_S = "audiocool-heard-", 24 * 3600


#: What a slides job that can't read the kept copy says (the reason goes in the braces).
_UNREADABLE = ("The kept copy of this recording's picture couldn't be read ({}): it may be damaged. "
               "The slides found in it before, if any, are as they were.")


def _first_line(e: BaseException) -> str:
    """What an exception says, on one line and not too long."""
    return (str(e).splitlines() or [type(e).__name__])[0][:300]


class Busy(Exception):
    """What was asked is being done already; the API turns it into a 409 response."""


class PersonRegistry:
    """The models as one person's space sees them (App.for_person): the server's Registry, but
    with their own default model, which the settings of their space say ("defaultModel"),
    as the single-user app's Registry has the one its settings say."""

    def __init__(self, registry: Registry, config: Config):
        self.__dict__.update(_registry=registry, preferred_default=config.default_model)

    def __getattr__(self, name: str):
        return getattr(self.__dict__["_registry"], name)

    @property
    def default_id(self) -> str:
        """Their own default model, where it is one the server knows and, on a server that
        doesn't fetch models, one that is there to run (Registry.default_id); else the server's."""
        registry = self.__dict__["_registry"]
        chosen = self.preferred_default
        if chosen in registry.specs and (registry.fetches or registry.there(registry.specs[chosen])):
            return chosen
        return registry.default_id

    @property
    def offered(self) -> list[str]:
        return self._registry.offered_with(self.default_id)

    def models(self) -> list[dict]:
        return self._registry.models(self.default_id)

    def describe(self) -> list[dict]:
        return self._registry.describe(self.default_id)


def _clear_stale_tracks() -> None:
    folder = Path(tempfile.gettempdir())
    for path in folder.glob(f"{TRACK_PREFIX}*.wav"):
        try:
            if time.time() - path.stat().st_mtime > STALE_TRACK_S:
                path.unlink()
        except OSError:
            pass


#: How long a job that has no place to run beside somebody else's recording is put off for, in
#: seconds, before it is tried again (App._engine_apart).
APART_RETRY_S = 10.0
#: Where the server waits for a GPU with room (gpus.WAIT_FOR_ROOM): how long a job that has looked
#: for one, and found none, is put off for before it looks again, in seconds (App._until_room). It
#: says meanwhile what it waits for, and the jobs after it go on.
ROOM_RETRY_S = 10.0
#: The share of the processor's threads that a job has while it runs on the processor beside a
#: recording whose live text is on the processor too (a server with no GPU): the live text keeps
#: all of its own, and the job has half as many again (engines.share_threads).
APART_CPU_SHARE = 0.5
#: How long a job that has made way for somebody else's recording waits, at most, for that
#: recording's live text to have loaded before it starts again apart (App.run_job): until then
#: which GPU the live text is on can't be told, and the job would be put on the processor.
LIVE_PLACE_WAIT_S = 120.0
#: The kinds of job that have the registry's engine, or the GPU for the summary model, while
#: they run, which a recording's live text waits for on a server people sign in to. Reading a
#: screen, matching voices and finding slides use neither (they run on the processor).
ENGINE_KINDS = (TRANSCRIBE, SPEAKERS, RECAP)


class MakeWay(Exception):
    """Raised by a job that has stopped where it is to make way for somebody else's recording,
    whose live text needs what the job had (the registry's engine, or the GPU): App.run_job
    starts it again at once, apart, without its going back to the queue, so that its owner
    sees it run on as one job (``run_job`` says how)."""


class App:
    def __init__(self, config: Config, registry: Registry, start_worker: bool = True, summaries: Summaries | None = None,
                 live: LiveEngine | bool | None = True, reader: screenread.TextReader | None = None,
                 embedder: people.Embedder | None = None, finder=None, read_slide=None, recover_streams: bool = True):
        """``recover_streams`` picks up the streams this App's library had going when the server
        stopped (off for a server people sign in to, whose own library is nobody's: each space
        picks up its own). ``live`` is the engine that gives recordings text while they stream in: True for the
        usual one (the registry's own model: the default one, or the settings' "liveModel"),
        None for none, or a stand-in. ``reader`` reads the names on a meeting's screen and
        ``embedder`` makes voiceprints; both load their models when first used, and tests
        pass stand-ins. ``finder`` finds the slides in a recording's kept picture and
        ``read_slide`` reads the words on one (slides.find and slidetext.read, which it stands
        in for, say how); tests and checks pass stand-ins, here or later as the attributes."""
        self.config = config
        self.registry = registry
        self.reader = reader or screenread.PaddleReader()
        self.embedder = embedder or people.SherpaEmbedder()
        self.finder, self.read_slide = finder, read_slide
        self._levels: dict = {}  # (audio file, size, time) -> its channels' levels
        self._levels_lock = threading.Lock()
        _clear_stale_tracks()
        # The voice library is with the settings, not among the sessions (people.py says why).
        self.people = people.People(config.home / people.FILE)
        # Gemma 4 26B for the phone's summaries, once it's downloaded (see summaries.py).
        self.summaries = summaries or Summaries(DESKTOP_DIR / ".cache" / "summaries")
        if config.default_model and registry.get(config.default_model):
            registry.preferred_default = config.default_model
        self.library = Library(config.library, probe_duration=audio.probe_duration_ms, keep_screen=lambda: config.keep_screen)
        # Sessions whose people's pictures are to be kept once their jobs are over (queue_pictures).
        self._pictures_due: dict[str, int] = {}  # session -> how many times asked
        self._due_lock = threading.Lock()
        self._pictures_lock = threading.RLock()  # keep_pictures, one session at a time
        self._going_through = threading.Lock()  # keep_all_pictures, one at a time
        # Sessions where somebody starting while somebody else spoke is to be found again once
        # their jobs are over (queue_talkover), as their pictures are.
        self._talkover_due: dict[str, int] = {}  # session -> how many times asked
        self._talkover_turn = 0  # whose turn it is among this App and the spaces (_between_jobs)
        # The speech of the voice library's prints and samples kept before clips were, to be cut
        # from their meetings between jobs (queue_clips): whether that is still to be done, the
        # recordings tried meanwhile, and why the speech of a print or sample couldn't be cut;
        # how many times it was asked for, and at which of those the pass going on began.
        self._clips_due, self._clips_tried, self.clip_trouble = bool(self.people.uncut()), set(), {}
        self._clips_asked = self._clips_pass = 0
        self._clips_lock = threading.Lock()
        # A voice's speech cut to be listened to before it is kept (voice_clip_in), one at a time
        # in all the spaces: a long meeting's sound is hundreds of MB as it is cut.
        self._cutting = threading.Lock()
        # On a server people sign in to, each person's space has an App of its own that shares
        # this one's models, queue and streams (``for_person``): by the space's key. This one's
        # own key is "", the single-user app's, whose jobs are nobody's in particular.
        self.owner = ""
        self._root: App | None = None
        self._spaces: dict[str, App] = {}
        #: Whether this is the App of a server people sign in to (set by spaces.Spaces).
        self.signed_in = False
        #: Whether the job running now keeps off the registry's loaded model and the live text's
        #: GPU, as it runs beside somebody else's recording (run_job).
        self._running_apart = False
        #: The engines the registry let go of to the job running now, which went on with them beside
        #: a recording (``_go_on_beside``), and what gives the worker its threads back: both are
        #: seen to as the job ends (run_job).
        self._handed: list = []
        self._threads_back = None
        #: Where the server waits for room: the waits for a GPU with room for each model, by its
        #: name and what it needs, shared by the jobs that wait for it and kept from one try to the
        #: next (``_until_room``); the jobs that wait for each; and what the running job waits for.
        self._room_waits: dict[tuple[str, int], gpus.RoomWait] = {}
        self._room_waiters: dict[tuple[str, int], set[str]] = {}
        self._room_line: str | None = None
        #: The models an admin has asked for that the server doesn't have: a job may fetch them.
        self._fetchable: set[str] = set(config.models_asked)
        # While a recording streams in, its live text has the machine, as on the phone while it
        # records: the jobs of whoever is recording wait, and nobody else's (``_held_owners``).
        self.jobs = JobQueue(
            config.home / "jobs.db",
            runner=self.run_job,
            idle_callback=lambda: registry.unload_if_idle(UNLOAD_AFTER_S),
            held=self._held_owners,
            parked=lambda: {""} if self.signed_in else (),
            between=self._between_jobs,
            waiting=lambda: any(bool(each._pictures_due) or bool(each._talkover_due) or each._clips_due for each in (self, *self._spaces.values())),
        )
        # Recordings that arrive as streams, heard by the live engine for text meanwhile. A
        # stream that ends queues its recording for the default model, like an import, and the
        # reading of its screen if it brought pictures. The live text comes from the registry's
        # one loaded model too, once a job that is running has finished with it (a job that runs
        # apart, beside somebody else's recording, never has it). The summary model makes way as
        # it does for a transcription.
        if live is True:
            live = default_live(registry, wanted=lambda: config.live_model, busy=self._live_waits, room_line=lambda: self._room_line)
        self.streams = StreamManager(
            self.library,
            queue=self._queue_stream,
            live=live or None,
            before_live=self.summaries.release,
            keep_pictures=lambda: config.keep_screen,
            # A job put off for want of a place beside a recording (_engine_apart), or of room on
            # a GPU, may have one now.
            after_end=self._after_stream,
        )
        if recover_streams:
            self.streams.recover()
        if start_worker:
            self.jobs.start()

    def close(self) -> None:
        self.streams.close()
        self.jobs.close()
        self.registry.unload()
        self.summaries.close()

    # -- people's spaces (spaces.py) ---------------------------------------------------------

    def for_person(self, owner: str, config: Config, who: dict | None = None,
                   watch: Callable[[str, dict | None], None] | None = None, team: bool = False) -> App:
        """The App of one person's space, on a server people sign in to: their settings
        (``config``, a PersonConfig), their library of sessions (in ``config.library``, its
        sidecars saying ``who`` owns them), their voice library (``people.json`` in
        ``config.home``), their default model, and the queue and the streams as far as they are
        theirs (jobs.OwnJobs, streams.OwnStreams). The models, the summary model, the reader,
        the embedder and the live engine are this App's, shared. Every method works as it does
        here, on what is theirs alone: nobody else's sessions are listed, matched, searched or
        changed through it. Its unfinished streams are picked up. ``owner`` is the space's key;
        ``watch`` is told of the library's sessions as they are read, written and go (Library's
        ``watch``: the index of what is shared, sharing.py). ``team``: it is a team's library
        (spaces.py), which its members record into, each stream theirs (OwnStreams)."""
        if self._root is not None:
            raise RuntimeError("a person's space has no spaces of its own")
        if not owner:
            raise ValueError("a person's space needs its key")
        view = object.__new__(App)
        view.__dict__.update(
            _root=self, _spaces={}, owner=owner, config=config, registry=PersonRegistry(self.registry, config),
            people=people.People(config.home / people.FILE),
            library=Library(config.library, probe_duration=audio.probe_duration_ms, keep_screen=lambda: config.keep_screen, owner=who,
                            watch=watch),
            _pictures_due={}, _talkover_due={}, _due_lock=threading.Lock(), _pictures_lock=threading.RLock(), _going_through=threading.Lock(),
            _clips_tried=set(), clip_trouble={}, _clips_asked=0, _clips_pass=0, _clips_lock=threading.Lock(), jobs=self.jobs.scoped(owner),
        )
        view._clips_due = bool(view.people.uncut())
        view.streams = OwnStreams(self.streams, owner, view.library, view._queue_stream, lambda: config.keep_screen, others_record=team)
        self._spaces[owner] = view
        view.streams.recover()
        return view

    def namer(self, entry) -> App:
        """The App whose voice library and settings name a session's voices: this one, but for a
        meeting recorded or uploaded into a team's library, which until its first jobs are done
        is named by the voice library of whoever added it (sharing.team_record's ``namesFrom``),
        as if it had been made in their space and then moved; this one where theirs isn't here."""
        record = sharing.team_record(entry.sidecar) if entry is not None else None
        key = record.get("namesFrom") if record else None
        if not key or key == self.owner:
            return self
        return (self._root or self)._spaces.get(key) or self

    def __getattr__(self, name: str):
        # The App of a person's space has only what is theirs; the rest (the models, the summary
        # model, the reader and embedder and what tests put in their place) is the server's App's.
        root = self.__dict__.get("_root")
        if root is None:
            raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")
        return getattr(root, name)

    def _space(self, owner: str) -> App | None:
        """The App a job of ``owner``'s is run by: this one for its own, else that space's."""
        return self if owner == self.owner else self._spaces.get(owner)

    def _live_waits(self) -> bool:
        """Whether a recording's live text waits for the job running now (SharedLive's ``busy``):
        one that has the registry's engine, and so doesn't run apart. On a server people sign
        in to, only a job of a kind that has the engine or the GPU (ENGINE_KINDS): somebody
        else's reading of a screen would else hold up the live text, and say that a job of
        somebody's was running. The single-user app's live text waits for any job, as it
        always has."""
        if not self.jobs.busy or self._running_apart:
            return False
        return not self.signed_in or self.jobs.running_kind in ENGINE_KINDS

    def _held_owners(self) -> set[str]:
        """Whose jobs wait now: those of everybody who has a recording streaming in (on the
        single-user app, every job while any recording is). On a server people sign in to, the
        jobs of the server's own library (owner "") wait for good: that library is nobody's,
        and a single-user library moved in where it lies has its sessions copied into a space."""
        owners = self.streams.owners()
        return owners | {""} if self.signed_in else owners

    def _between_jobs(self) -> None:
        """On the worker, between jobs: the pictures that are due, here and in every space, and
        the places where somebody started while somebody else was speaking of one session that
        is due, here or in a space, each in turn; but for those of anybody whose recording is
        streaming in (their jobs wait too). Finding those takes the sound of every recording of
        the session, and many may be due at once (a page or an agent reading many meetings), so
        the next job doesn't wait for them all: the others are seen to between the jobs after,
        and at once while there are none, the worker being told to look again. So is the speech
        of the voice library's prints and samples kept before clips were, one recording at a
        time (``queue_clips``), but only while no job is waiting that could start."""
        streaming = self.streams.owners()
        apps = [each for each in (self, *list(self._spaces.values())) if each.owner not in streaming]
        for each in apps:
            each._keep_due_pictures()
        self._talkover_turn += 1
        first = self._talkover_turn % len(apps) if apps else 0
        for each in apps[first:] + apps[:first]:
            if each._see_to_due_talkover():
                if any(other._talkover_due for other in apps):
                    self.jobs.nudge()
                break
        if not self.jobs.ready():  # (the speech can wait: a job that can start now goes first)
            for each in apps:
                if each._cut_due_clips():
                    self.jobs.nudge()
                    break

    # -- jobs beside somebody else's recording ------------------------------------------------

    @property
    def _apart(self) -> bool:
        """Whether the job running now runs apart (run_job): it may not use the registry's loaded
        model, which is the live text's, nor have the summary model on the live text's GPU."""
        return (self._root or self)._running_apart

    def _own_streaming(self) -> bool:
        """Whether this App's owner has a recording streaming in."""
        return self.owner in (self._root or self).streams.owners()

    def _recording_stops(self) -> bool:
        """Whether a job that makes way for a recording (slides, a recap) is to stop now: one
        that runs apart stops for its own owner's recording only; any other, for any recording,
        whose live text is waiting for the job to be over. Where the live text is on the
        processor, one that is running when somebody else starts recording goes on beside it,
        apart (``_go_on_beside``), rather than start again."""
        if self._others_recording():
            self._go_on_beside()
        return self._own_streaming() if self._apart else self.streams.busy

    def _make_way(self) -> None:
        """A job has stopped to make way for a recording (``_recording_stops``). For somebody
        else's, it starts again beside it (apart) at once, as the same job (MakeWay, run_job),
        with nothing said of why; for its owner's own, the caller queues it again."""
        streaming = (self._root or self).streams.owners()
        if self.owner not in streaming and streaming:
            raise MakeWay("a recording has started")

    def _live_place(self) -> tuple[str, int | None]:
        """What the live text runs on: its device ("cuda" or "cpu") and its GPU (None where
        that isn't known), from the registry's loaded engine where that is the live text's."""
        root = self._root or self
        live = root.streams.live
        device = live.device if live is not None else "cpu"
        engine = root.registry.loaded
        if live is not None and engine is not None and engine.id == getattr(live, "model_id", None) and engine.device == device:
            return device, engine.gpu
        return device, None

    def _engine_apart(self, spec, cancelled, device: str | None = None, need_mib: int | None = None):
        """An engine of a job's own for ``spec``, loaded where it shares nothing with the live
        text (Registry.place_apart), or on ``device``; the job unloads it when it is done.
        Where there is no such place now, the job is put off (jobs.PutOff), and the jobs after
        it go on meanwhile. It says nothing to the job's owner as it loads: the job's phases
        are those it would have with nobody recording (the caller's), or the loading would
        say that somebody is. ``need_mib``: what the job needs of a GPU, where that is less than
        the model's (Registry.engine)."""
        away, gpu = self._live_place()
        where = device or self.registry.place_apart(spec, away, gpu, need_mib)
        if where is None or (device == "cpu" and spec.gpu_only):
            raise PutOff(f"{spec.name} has no GPU of its own just now", seconds=APART_RETRY_S)
        if cancelled():
            raise PutOff("cancelled", seconds=0)
        if where == "cpu" and away == "cpu":
            self._share_processor()  # beside the live text, on the same processor
        engine = self._parts_wait_for_room(spec.factory(where))
        log.info("Loading %s on %s for a job of its own", spec.name, engine.torch_device)
        with gpuhold.room_here(engine, need_mib or spec.gpu_mib):  # on a GPU the server holds
            engine.load()
        return engine

    def _go_on_beside(self, model: str | None = None) -> bool:
        """Whether a job that is running goes on beside a recording of somebody else's that has
        started meanwhile, rather than make way for it (I4): where the live text is on the
        processor (a server with no GPU, or none with room), and the job's engine, if it has the
        registry's (an engine of ``model``), is on the processor too. There, starting again
        apart would only start it from the beginning on that processor. So it runs apart from
        here on, as a job that starts beside the recording does: the registry lets go of its
        engine to it (Registry.hand_over) and the live text loads another of its own; the job
        has a share of the processor's threads (``_share_processor``); and the live text no
        longer waits for it. Where the live text is on a GPU, the job makes way, as before: it
        starts again with a GPU of its own. Called on the worker, by the job's checks for a
        cancel, which a job makes between two pieces of its work."""
        root = self._root or self
        if root._running_apart:
            return True
        if self._live_place()[0] != "cpu":
            return False
        if model is not None:
            # The job has the registry's engine (it doesn't run apart): that is the one loaded.
            engine = root.registry.loaded
            if engine is None or engine.id != model or engine.device != "cpu" or not root.registry.hand_over(engine):
                return False
            root._handed.append(engine)
        # Only now: the live text waits for a job that isn't apart, and would else load the engine the job has.
        root._running_apart = True
        self._share_processor()
        log.info("A job goes on beside a recording, on the processor with the live text")
        return True

    def _share_processor(self) -> None:
        """Has the job running now use a share of the processor's threads (APART_CPU_SHARE) until
        it ends, beside the live text on the same processor. On the worker, the job's thread."""
        root = self._root or self
        if root._threads_back is None:
            root._threads_back = share_threads(APART_CPU_SHARE)

    def _until_room(self, job: dict, what: str, need_mib: int, attempt, progress, stop, then: str | None,
                    cancel: type[Exception] = Cancelled, on_look=None):
        """Where the server waits for a GPU with room (gpus.WAIT_FOR_ROOM): ``attempt(wait)``, which
        looks once for a GPU with room for ``what`` (Registry.engine, Summaries.start), with the
        gpus.RoomWait of the jobs that wait for that model. Where no GPU has room, the job is put
        off at once (PutOff), its phase saying what it waits for, for ROOM_RETRY_S, or for the
        moment it waits before it takes room that has come free (SETTLE_S): so a job that waits
        holds the worker for a look only, however many wait, and the jobs after it go on, as does
        a recording's live text. Of the jobs that wait for the same model one looks at a time: the
        others are put off on its look, until it is due again. The phase is ``then`` once a GPU has
        room. ``stop`` ends the wait with ``cancel``; ``on_look`` is done before each look. The log
        says when the model begins to wait and when it stops, not at each try."""
        root = self._root or self
        self._forget_room_waits()
        key = (what, need_mib)
        wait = root._room_waits.get(key)
        if wait is None:
            wait = root._room_waits[key] = gpus.RoomWait(what, need_mib)
        waiting = root._room_waiters.setdefault(key, set())
        waited = job["id"] in waiting
        try:
            if stop():
                raise cancel()
            now = time.monotonic()
            if wait.looked_at is not None and now - wait.looked_at < ROOM_RETRY_S:
                # Another job that waits for the model has just looked, and found no room.
                line, seconds = wait.line, wait.looked_at + ROOM_RETRY_S - now
            else:
                if on_look is not None:
                    on_look()
                root._room_line = wait.line or None  # (for the live text, if it waits for this job meanwhile)
                wait.found = (lambda: progress(0.0, then)) if waited and then else None
                try:
                    out = attempt(wait)
                except gpus.NoRoomYet as e:
                    line, seconds = e.line, (e.again_s if e.settling else ROOM_RETRY_S)
                else:
                    self._leave_room_wait(key, job["id"])
                    if waited and then:
                        progress(0.0, then)
                    return out
                finally:
                    wait.found, root._room_line = None, None
            waiting.add(job["id"])
            progress(0.0, line)
            if stop():
                raise cancel()
        except BaseException:
            self._leave_room_wait(key, job["id"])
            raise
        raise PutOff(line, seconds=seconds, phase=line, quiet=True)

    def _after_stream(self) -> None:
        """A recording has ended, and its live text's model has been let go of if it was the last:
        the jobs that were put off are tried again now (JobQueue.retry_put_off), and those that
        wait for room look for it again at once, rather than go by the last look (``_until_room``)."""
        for wait in list(self._room_waits.values()):
            wait.looked_at = None
        self.jobs.retry_put_off()

    def _leave_room_wait(self, key: tuple[str, int], job_id: str) -> None:
        """A job no longer waits for room for a model (it has it, has failed, or was cancelled):
        where no other job waits for it, the model's wait ends, and the log says so where no GPU
        had room for it (gpus.RoomWait.give_up)."""
        root = self._root or self
        waiting = root._room_waiters.get(key)
        if waiting is None:
            return
        waiting.discard(job_id)
        if not waiting:
            del root._room_waiters[key]
            wait = root._room_waits.pop(key, None)
            if wait is not None:
                wait.give_up()

    def _forget_room_waits(self) -> None:
        """Lets go of the waits of jobs that have ended while they were put off: cancelled from the
        Jobs page, say, or deleted with their session."""
        root = self._root or self
        for key, waiting in list(root._room_waiters.items()):
            for job_id in list(waiting):
                found = root.jobs.get(job_id)
                if found is None or found["status"] not in ("queued", "running"):
                    self._leave_room_wait(key, job_id)

    def _registry_engine(self, job: dict, spec, progress, cancelled, then: str, need_mib: int | None = None):
        """The registry's engine for a job's model as the job starts (Registry.engine); where the
        server waits for room, once a GPU has room for it (``_until_room``), the summary model let
        go of again at each look: a reply for the phone may have kept it, or started it, since.
        ``need_mib``: what the job needs of the GPU, where that is less than the model's."""
        if not self.registry.wait_for_room:
            return self.registry.engine(spec.id, starting=True, cancelled=cancelled, need_mib=need_mib)
        return self._parts_wait_for_room(self._until_room(
            job, spec.name, need_mib or spec.gpu_mib,
            lambda wait: self.registry.engine(spec.id, starting=True, cancelled=cancelled, room=wait, need_mib=need_mib),
            progress, cancelled, then, on_look=self.summaries.release))

    def _parts_wait_for_room(self, engine):
        """Where the server waits for room: an engine whose models are loaded one after another on
        its GPU, each once the one before has let go of it (the hybrid's, which has ``room``), has
        each of them wait before it is loaded until the GPU has room for it (Registry.wait_on),
        the summary model let go of at each look, as at the job's own look (``_registry_engine``).
        The job waits where it is, saying so: put off, it would have to do its first parts again."""
        if self.registry.wait_for_room and hasattr(engine, "room"):
            engine.room = lambda gpu, what, need_mib, tell, cancelled: self.registry.wait_on(
                gpu, what, need_mib, tell, cancelled, on_look=self.summaries.release)
        return engine

    @contextlib.contextmanager
    def _glossary(self, engine):
        """On a server people sign in to, a job's engine hears the glossary of the job's owner
        (their settings) while the job has it, and none after: the live text and the next
        person's job use the same engine. The single-user app's engine keeps the one it was
        made with (the registry's ``glossary``)."""
        if not self.owner or not hasattr(engine, "context"):
            yield
            return
        engine.context = self.config.glossary
        try:
            yield
        finally:
            engine.context = None

    def allow_fetch(self, model_id: str) -> None:
        """An admin has asked for a model the server doesn't have: a job may fetch it. Kept in the
        server's settings, so that a job queued for it still may after a restart."""
        root = self._root or self
        if model_id not in root._fetchable:
            root._fetchable.add(model_id)
            root.config.update(modelsAsked=sorted(root._fetchable))

    def may_load(self, spec) -> bool:
        """Whether a job of this App may use the model ``spec``: on a server people sign in to,
        only one the server has (or is fetching), or one an admin asked for (``allow_fetch``),
        so that nobody else has it download gigabytes; on the single-user app, any."""
        if not self.owner or not spec.repos or spec.id in (self._root or self)._fetchable:
            return True
        return models_cache.status(spec.repos) in ("ready", "downloading")

    def _queue_stream(self, session_id: str, rec_id: str) -> dict:
        """A stream has ended: its recording is transcribed with the default model, and a
        meeting's screen that came with it is read after that, without asking, as an imported
        video's is, and its slides are looked for. (The reading of the screen makes the copy
        of the pictures the stream sent, first; the slides are looked for in that, and come
        after it in the queue.) Returns the transcription's job."""
        job = self.jobs.submit(session_id, rec_id, self.registry.default_id)
        try:
            self.queue_screen(session_id)
        except Exception:  # noqa: BLE001 - the recording is saved and queued: that stands
            log.exception("The screen of session %s could not be queued for reading", session_id)
        try:
            self.queue_slides(session_id)
        except Exception:  # noqa: BLE001 - as above
            log.exception("The slides of session %s could not be queued to be found", session_id)
        return job

    def set_library(self, path: Path) -> None:
        self.streams.end_all()  # they belong to the library that is being left
        self.config.update(library=str(path))
        self.library.set_root(self.config.library)
        self.streams.recover()
        if self.people.uncut():
            self.queue_clips()  # (meetings of the voice library's that weren't in the other may be here)

    def run_job(self, job: dict, progress, cancelled) -> dict:
        """Does one job (``_do_job``), on the worker thread. As it starts, it is settled whether
        it runs apart: beside a recording of somebody else's (not its owner's, whose jobs wait
        meanwhile) whose live text is the registry's loaded model. Such a job keeps off that
        model and the live text's GPU (``_engine_apart``), and the live text doesn't wait for it.
        On the single-user app every stream and job is owner "", so none runs apart. A job may
        also come to run apart as it goes (``_go_on_beside``): the engine it was handed is
        unloaded as it ends, and the worker has its threads back.

        A job that makes way for somebody else's recording (MakeWay) is started again here at
        once, apart where somebody else is still recording, without going back to the queue:
        it keeps its place, its start and its status, and its progress doesn't go back (what
        it does again, up to where it had got, isn't shown), so that nothing its owner is shown
        says when somebody else began to record. First it waits, for a while, for that
        recording's live text to have loaded, so that a GPU other than the live text's can be
        chosen for it (``_await_live_place``). Until a job makes way, its progress is shown as
        it comes, back to the start too: a transcription the GPU failed starts again on the
        processor from 0, as on the single-user app it always has."""
        if self._root is not None:
            return self._do_job(job, progress, cancelled)
        owner = job.get("owner", "")
        shown = [0.0]  # how far its owner has been shown the job has got
        again = False

        def report(fraction: float, phase: str | None = None) -> None:
            if again and fraction < shown[0]:
                return  # done again after making way: what was shown (and its phase) stands until passed
            shown[0] = fraction
            progress(fraction, phase)

        while True:
            self._running_apart = isinstance(self.streams.live, SharedLive) and bool(self.streams.owners() - {owner})
            try:
                if again:
                    self._await_live_place(owner, cancelled)
                return self._do_job(job, report, cancelled)
            except MakeWay as e:
                log.info("Job %s makes way for a recording, and starts again: %s", job["id"], e)
                again = True
            finally:
                while self._handed:
                    try:
                        self._handed.pop().unload()
                    except Exception:  # noqa: BLE001 - the job's outcome stands
                        log.exception("Couldn't unload the engine a job went on with")
                if self._threads_back is not None:
                    back, self._threads_back = self._threads_back, None
                    back()
                self._running_apart = False

    def _await_live_place(self, owner: str, cancelled) -> None:
        """Before a job that has made way starts again: waits, up to LIVE_PLACE_WAIT_S, while the
        live text of a recording of somebody else's is still loading, so that which GPU it is
        on can be told (``_live_place``) and the job be put on another one with room, rather
        than on the processor. The job runs apart meanwhile, so the live text doesn't wait for
        it."""
        give_up = time.monotonic() + LIVE_PLACE_WAIT_S
        while self._running_apart and not cancelled() and time.monotonic() < give_up:
            if not self.streams.live_loading or not self.streams.owners() - {owner}:
                return
            time.sleep(0.05)

    def _do_job(self, job: dict, progress, cancelled) -> dict:
        """Does one job, by its kind. A job that may have left a
        session with another transcript, or other speakers, has its recap queued to be written
        again; that waits until no other job does. Finding slides changes neither, and nor does
        matching voices, which changes only what voices are called (a recap keeps them by
        voice): so a match queued after a person corrects who said a line doesn't start the
        summary model, as a line's words corrected don't. A job may also have given a voice its own
        tile, or a name of a person of the voice library, or taken one away: the people's
        pictures are seen to once the session's jobs are over (``queue_pictures``).

        A job of a person's space is run by that space's App (``for_person``), on their
        library and their voice library alone."""
        owner = job.get("owner", "")
        if owner != self.owner:
            space = self._space(owner)
            if space is None:
                raise RuntimeError("The session no longer exists")
            return space._do_job(job, progress, cancelled)
        try:
            return self._do_own_job(job, progress, cancelled)
        except BaseException:
            # A first job of a meeting added to a team's library that fails, or is cancelled, ends
            # its first jobs all the same: its names are made its own once none of the others
            # runs (keep_pictures), and nobody's voice library names it after.
            entry = self.library.get(job["sessionId"])
            if entry is not None and (sharing.team_record(entry.sidecar) or {}).get("namesFrom"):
                self.queue_pictures(job["sessionId"])
            raise

    def _do_own_job(self, job: dict, progress, cancelled) -> dict:
        """Does one job of this space's (``_do_job``)."""
        if job.get("kind") == RECAP:
            return self.write_recap(job, progress, cancelled)
        if job.get("kind") == SLIDES:
            return self.find_slides(job, progress, cancelled)
        if job.get("kind") == VOICES:
            # No recap for it; but a match may have linked a voice to a person, whose picture follows.
            outcome = self.match_voices(job, progress, cancelled)
            self.queue_pictures(job["sessionId"])
            return outcome
        outcome = self._run_job(job, progress, cancelled)
        try:
            self.queue_recap(job["sessionId"])
        except Exception:  # noqa: BLE001 - the job itself is done: it doesn't fail for this
            log.exception("The recap of session %s could not be queued", job["sessionId"])
        self.queue_pictures(job["sessionId"])
        self.queue_talkover(job["sessionId"])
        return outcome

    #: The jobs a session's pictures wait for: those that may change who its voices are (not the
    #: slides, nor the recap).
    PICTURES_WAIT_FOR = (TRANSCRIBE, SCREEN, SPEAKERS, VOICES)

    def queue_pictures(self, session_id: str) -> None:
        """Has the people's pictures of a session seen to (``keep_pictures``) on the worker, once
        none of the session's jobs that may change its voices is queued or running: a session's
        voices are told apart, named and matched by several jobs one after another, and only
        what they end up as is to be kept. Not a job of its own (the queue and the page show
        none): it is done between jobs, and is lost if the server stops first, until the next
        job or naming of that session (or ``keep_all_pictures``)."""
        with self._due_lock:
            self._pictures_due[session_id] = self._pictures_due.get(session_id, 0) + 1
        self.jobs.nudge()

    def _keep_due_pictures(self) -> None:
        """On the worker, between jobs: the pictures of each session that is due and whose jobs
        are over. Asked for again meanwhile, it stays due."""
        with self._due_lock:
            due = dict(self._pictures_due)
        for session_id, asked in due.items():
            if self.jobs.active_for(session_id, self.PICTURES_WAIT_FOR):
                continue
            try:
                self.keep_pictures(session_id)
            except Exception:  # noqa: BLE001 - the others are seen to all the same
                log.exception("The pictures of the people of session %s could not be kept", session_id)
            with self._due_lock:
                if self._pictures_due.get(session_id) == asked:
                    del self._pictures_due[session_id]

    #: The jobs that finding where somebody started while somebody else was speaking waits for:
    #: those that may change a session's transcripts or their speaker turns.
    TALKOVER_WAITS_FOR = (TRANSCRIBE, SCREEN, SPEAKERS)

    def queue_talkover(self, session_id: str) -> None:
        """Has the places in a session's recordings where somebody started while somebody else
        was speaking found again where they are not what its recordings are now
        (``see_to_talkover``), on the worker, once none of the session's jobs that may change
        its transcripts or their speakers is queued or running. As the pictures (``queue_pictures``),
        not a job of its own, and lost if the server stops first: meanwhile, they are found
        without the level of the sound where they are shown (Entry.talkover_events), and the
        page asks for them again."""
        with self._due_lock:
            self._talkover_due[session_id] = self._talkover_due.get(session_id, 0) + 1
        self.jobs.nudge()

    def _see_to_due_talkover(self) -> bool:
        """On the worker, between jobs: the places of one session that is due and whose jobs are
        over, the one asked for first (``_between_jobs`` sees to the others). Asked for again
        meanwhile, it stays due. Returns whether there was one."""
        with self._due_lock:
            due = dict(self._talkover_due)
        for session_id, asked in due.items():
            if self.jobs.active_for(session_id, self.TALKOVER_WAITS_FOR):
                continue
            try:
                self.see_to_talkover(session_id)
            except Exception:  # noqa: BLE001 - the others are seen to all the same
                log.exception("Where people started over each other in session %s could not be found", session_id)
            with self._due_lock:
                if self._talkover_due.get(session_id) == asked:
                    del self._talkover_due[session_id]
            return True
        return False

    def see_to_talkover(self, session_id: str) -> int:
        """Finds where somebody started while somebody else was speaking in each recording of a
        session (talkover.py) whose speaker turns or words are others than those of what the
        sidecar keeps for it, with the level of its sound where that can be measured
        (Entry.talkover_inputs), and keeps it; forgets it for a recording that has no speakers
        told apart any more. Returns how many recordings it found them in."""
        entry = self.library.get(session_id)
        if entry is None:
            return 0
        done = 0
        for rec in entry.session.get("recordings", []):
            found = entry.talkover_inputs(rec["id"])
            kept = entry.sidecar.get("talkover", {}).get(rec["id"])
            if found is None:
                if kept is not None:
                    self.library.set_talkover(session_id, rec["id"], None)
                    entry = self.library.require(session_id)
                continue
            turns_found, words, sound, _ = found
            key = talkover.key(*found)
            if isinstance(kept, dict) and kept.get("key") == key:
                continue
            level = None
            if sound is not None:
                try:
                    level = talkover.mono(self._levels_of(entry.audio_file(rec)))
                except Exception as e:  # noqa: BLE001 - the places are found all the same, without how loud
                    log.warning("The level of %s/%s can't be measured (%s)", entry.folder.name, rec["file"], e)
            events = talkover.find(turns_found, words, level)
            self.library.set_talkover(session_id, rec["id"], {"at": fmt.now_ms(), "key": key, "levels": level is not None, "events": events})
            entry = self.library.require(session_id)
            done += 1
        return done

    def _run_job(self, job: dict, progress, cancelled) -> dict:
        if job.get("kind", TRANSCRIBE) == SCREEN:
            return self.read_screen(job, progress, cancelled)

        # A transcription and the finding of speaker turns have the registry's engine, which a
        # recording's live text waits for. Where somebody else starts recording meanwhile, the
        # job stops where it is and starts again at once beside the recording, apart, as a job
        # that starts then does (MakeWay, run_job); their live text doesn't wait for it to finish. Where the live text is on the processor, the job goes
        # on instead, with the engine it has, and the live text has another (``_go_on_beside``).
        # For its owner's own recording it goes on, as on the single-user app, where every job
        # and stream is owner "" and none ever stops for this.
        # Why it stopped is noted as it is told to (``made_way``): the recording may have ended
        # by the time the job has stopped, and the job is to start again all the same, not end
        # as cancelled. A GPU that fails meanwhile (out of memory, say) has it start again too,
        # apart, rather than fail: the retry on the processor (``transcribe``) is for a job
        # that isn't making way.
        made_way: list[bool] = []

        def stop() -> bool:
            if cancelled():
                return True
            if self._others_recording() and not self._go_on_beside(job["model"]):
                made_way.append(True)
                return True
            return False

        try:
            if job.get("kind") == SPEAKERS:
                return self.find_speakers(job, progress, stop)
            return self.transcribe(job, progress, stop)
        except PutOff:
            raise
        except Exception as e:
            stopped = type(e).__name__ == "Cancelled" or is_gpu_failure(e)
            if cancelled() or not stopped or not (made_way or self._others_recording()):
                raise
        raise MakeWay("a recording has started")

    def _others_recording(self) -> bool:
        """Whether a job that has the registry's engine (it doesn't run apart) is to make way:
        somebody other than its owner is recording, and their live text waits for the engine."""
        root = self._root or self
        return not self._apart and isinstance(root.streams.live, SharedLive) and bool(root.streams.owners() - {self.owner})

    # -- who is who --------------------------------------------------------------------------

    def _recording(self, job: dict) -> tuple:
        """The session and recording of a job."""
        entry = self.library.get(job["sessionId"])
        if entry is None:
            raise RuntimeError("The session no longer exists")
        rec = entry.recording(job["recordingId"])
        if rec is None:
            raise RuntimeError("The recording no longer exists")
        return entry, rec

    def queue_screen(self, session_id: str, again: bool = False) -> list[dict]:
        """Queues the reading of the screen of every recording of a session that has a picture
        kept (or the pictures a stream sent, of which the job makes one first) and hasn't been
        read (``again``: or has). An imported video is read without asking, and so is a meeting
        recorded from a browser."""
        entry = self.library.get(session_id)
        if entry is None:
            return []
        return [self.jobs.submit(session_id, rec["id"], SCREEN, kind=SCREEN) for rec in entry.session.get("recordings", [])
                if self._has_picture(entry, rec["id"]) and (again or entry.screen_read(rec["id"]) is None)]

    @staticmethod
    def _has_picture(entry, rec_id: str) -> bool:
        """Whether a recording has a picture to read: the reduced copy, or the pictures its
        stream sent, which the reading makes into one."""
        return entry.screen_file(rec_id) is not None or entry.screen_frames(rec_id) is not None

    def keep_picture(self, entry, rec: dict, progress, cancelled) -> Path | None:
        """Makes the reduced copy of a recording's picture from the pictures its stream sent
        (screen.keep_frames), the copy an imported video gets, and lets the pictures go. None
        if there are none, or none that can be read."""
        pictures = entry.screen_frames(rec["id"])
        if pictures is None:
            return None
        if (entry.stream_info(rec["id"]) or {}).get("state") == "live":
            raise RuntimeError("This recording is still being made")
        progress(0.0, "Putting the picture together")
        kept = screen.keep_frames(pictures, entry.folder / screen.name_for(rec["file"]), progress, cancelled)
        if kept is not None:
            self.library.set_screen_kept(entry.id, rec["id"], kept)
        pictures.unlink(missing_ok=True)
        return entry.folder / kept["file"] if kept is not None else None

    def queue_speakers(self, session_id: str, rec_id: str | None = None, again: bool = False) -> list[dict]:
        """Queues the model that tells voices apart, for its speaker turns alone, on the
        recordings of a session it can be run on (``cannot_tell_voices``; with ``rec_id``, on
        that one only) and whose turns it hasn't found (``again``: or has). Nothing if no such
        model is set up. Its turns are put onto the transcript the recording has, whichever
        model wrote the words. A picture is not needed: where there is a meeting's screen it
        names the voices and this is what tells the people at one tile apart, and where there
        is none the voices are named by a person or by the voice library."""
        entry, model = self.library.get(session_id), self.registry.speaker_model
        if entry is None or model is None:
            return []
        return [self.jobs.submit(session_id, rec["id"], model, kind=SPEAKERS) for rec in entry.session.get("recordings", [])
                if (rec_id is None or rec["id"] == rec_id) and self.cannot_tell_voices(entry, rec) is None
                and (again or entry.audio_turns(rec["id"]) is None or self._heard_apart(entry, rec["id"]))]

    @staticmethod
    def _heard_apart(entry, rec_id: str) -> bool:
        """Whether a recording's speaker turns were found in other sound than its transcript was
        made of: a two-channel recording transcribed again from another choice of it. The turns
        still serve, as every such sound keeps the meeting channel's time, and are to be found
        again in the transcript's sound where that is done by itself. A transcript made before
        there was a choice (no ``heard``) takes whatever turns there are."""
        found, made = entry.audio_turns(rec_id) or {}, entry.desktop_transcript(rec_id) or {}
        return made.get("heard") is not None and found.get("heard") != made.get("heard")

    def cannot_tell_voices(self, entry, rec: dict) -> str | None:
        """Why the model that tells voices apart can't be run on a recording for its speaker
        turns; None if it can. It takes the recording's audio and a transcript made on the
        desktop by a model that doesn't tell speakers apart, for the turns to be put onto."""
        if self.registry.speaker_model is None:
            return "No model that tells voices apart is set up."
        streams = entry.sidecar.get("streams")
        stream = streams.get(rec["id"]) if isinstance(streams, dict) else None
        if isinstance(stream, dict) and stream.get("state") == "live":
            return "This recording is still being made."
        if entry.audio_file(rec) is None:
            return "This recording's audio isn't here yet."
        owned = entry.desktop_transcript(rec["id"])
        if owned is None:
            return "This recording has no transcript made on this computer yet."
        if owned.get("live"):
            return "This recording's transcript is still its live text: the whole recording is transcribed first."
        if not owned.get("segments"):
            return "This recording's transcript has no words."
        if self._heard_by_its_model(entry, rec["id"]):
            return f"{owned.get('modelName') or owned['model']} told the speakers apart itself when it wrote this transcript."
        return None

    def tell_voices(self, entry) -> dict:
        """For the session page, so that it can offer it: whether the model that tells voices
        apart can be run on this session for its speaker turns (``possible``: on at least one
        recording), whether it has been (``done``: on every recording it can be run on), and
        whether that happens by itself after a transcription (``automatic``, the setting). The
        same for each recording, with why not where it can't be."""
        recs = {}
        for rec in entry.session.get("recordings", []):
            why = self.cannot_tell_voices(entry, rec)
            recs[rec["id"]] = {"possible": why is None, "done": entry.audio_turns(rec["id"]) is not None, "why": why}
        can = [found for found in recs.values() if found["possible"]]
        return {"possible": bool(can), "done": bool(can) and all(found["done"] for found in can),
                "automatic": self.config.auto_tell_voices, "recordings": recs}

    @staticmethod
    def _heard_by_its_model(entry, rec_id: str) -> bool:
        """Whether a recording's transcript is by a model that told its speakers apart itself."""
        owned = entry.desktop_transcript(rec_id)
        return bool(owned and owned.get("speakers") and not owned.get("speakersFrom"))

    def find_speakers(self, job: dict, progress, cancelled) -> dict:
        """Runs the model that tells voices apart on a recording for its speaker turns alone:
        the words it wrote are left aside, and the transcript there is, by whichever model,
        gets the turns put onto its lines (turns.py)."""
        entry, rec = self._recording(job)
        path = entry.audio_file(rec)
        if path is None:
            raise RuntimeError(f"{rec['file']} hasn't been uploaded yet")
        spec = self.registry.get(job["model"])
        if spec is None or not spec.speakers:
            raise RuntimeError(f"{job['model']} is not a model that tells speakers apart")
        self.summaries.release()  # as for a transcription: the GPU is needed
        # A model that finds the turns with less of the GPU than it transcribes with (the hybrid's
        # diarizer, by the recording's length) needs only that.
        seconds = entry.audio_duration_ms(rec) / 1000
        need = spec.turns_gpu_mib(seconds) if spec.turns_gpu_mib is not None and seconds > 0 else None
        # Beside somebody else's recording, with an engine of its own (as a transcription has).
        # (One that goes on beside a recording that starts meanwhile is unloaded by run_job.)
        apart = self._apart
        engine = (self._engine_apart(spec, cancelled, need_mib=need) if apart
                  else self._registry_engine(job, spec, progress, cancelled, f"Loading {spec.name}", need_mib=need))
        try:
            with self.file_for_models(entry, rec) as (given, made_of):
                # An engine that hears who speaks when apart from the words (the hybrid's diarizer)
                # is asked for that alone; any other writes its words too, which are left aside.
                heard_only = getattr(engine, "turns_file", None)
                result = (heard_only or engine.transcribe_file)(given, progress, cancelled)
        finally:
            if apart:
                engine.unload()
        self.registry.touch()
        if not (result.turns if result.turns is not None else result.line_voices is not None and result.segments):
            self.library.set_audio_turns(entry.id, rec["id"], None)
            return {"device": result.device, "info": "No speech was found, so no speakers."}
        heard = self._heard_turns(spec, result, made_of)
        self.library.set_audio_turns(entry.id, rec["id"], heard)
        said = self.apply_speakers(entry.id, rec["id"])
        self.queue_voices(entry.id, rec["id"])
        return {"device": result.device, "info": f"{heard['voices']} voices heard. {said}".strip()}

    @staticmethod
    def _heard_turns(spec, result, made_of: str | None) -> dict:
        """What a model that tells voices apart found of who speaks when, as a recording keeps it
        (``Entry.audio_turns``): the turns its engine heard apart from its words where it has them
        (``Result.turns``, with the stretches where people talk at once), else its lines' own."""
        heard = result.turns if result.turns is not None else turns.from_lines(result.segments, result.line_voices)
        return {"model": spec.id, "modelName": spec.name, "at": fmt.now_ms(), "audioDurationMs": result.duration_ms,
                "voices": len({voice for *_, voice in heard} | set(result.line_voices or ())), "turns": heard,
                **({"overlaps": result.overlaps} if result.overlaps is not None else {}),
                # What of a two-channel recording the turns were found in (track_for_models), where it was made for them.
                **({"heard": made_of} if made_of else {})}

    def name_voices(self, session_id: str, rec_id: str, voices: bool = True) -> list[dict]:
        """A recording's transcript is new, or its speaker turns are: finds out who is who in
        it, by every way there is. The speaker turns heard in its sound and what was read off
        its screen are put to it at once, where they are there; where they aren't and could
        be, finding them is queued. So a recording that has just been transcribed by a model
        that doesn't tell speakers apart, and has no speaker turns but what a screen gave it,
        has the model that does run on it by itself, picture or not (unless that is switched
        off in Settings). Matching against the voice library is queued if that is on and has
        anybody in it. Returns the jobs queued."""
        if self.library.get(session_id) is None:
            return []
        self.apply_speakers(session_id, rec_id)
        entry = self.library.get(session_id)  # as it is now: its speakers may just have been made
        rec = entry.recording(rec_id) if entry else None
        if rec is None:
            return []
        jobs = []
        if entry.screen_read(rec_id) is None and self._has_picture(entry, rec_id):
            jobs.append(self.jobs.submit(session_id, rec_id, SCREEN, kind=SCREEN))
        owned = entry.desktop_transcript(rec_id)
        if self.config.auto_tell_voices and (not fmt.speaker_turns(rec) or (owned or {}).get("speakersFrom") == naming.SCREEN
                                             or self._heard_apart(entry, rec_id)):
            jobs += self.queue_speakers(session_id, rec_id)
        if voices:
            jobs += self.queue_voices(session_id, rec_id)
        return jobs

    def queue_voices(self, session_id: str, rec_id: str) -> list[dict]:
        """Queues matching a recording's voices against the voice library, if the recording has
        speaker turns and its audio, and the library is on and has anybody in it, or what
        matching found before names somebody (who may be recognized no longer: matched again,
        that goes). With nobody recognized, matching only measures the band each voice was heard
        in, for what remembering it would do (people.matches, People.after)."""
        entry = self.library.get(session_id)
        rec = entry.recording(rec_id) if entry else None
        namer = self.namer(entry)  # (a team's meeting recorded into it: its adder's voice library)
        if rec is None or not fmt.speaker_turns(rec) or entry.audio_file(rec) is None or not namer.config.voice_library:
            return []
        found = naming.section(entry.sidecar)["evidence"].get(rec_id, {}).get(naming.VOICEPRINT)
        named = isinstance(found, dict) and isinstance(found.get("voices"), dict) and any(
            isinstance(v, dict) and v.get("matches") for v in found["voices"].values())
        if not named and not namer.people.names():
            return []
        return [self.jobs.submit(session_id, rec_id, VOICES, kind=VOICES)]

    def picture_of(self, entry, rec: dict, progress, cancelled, share: float = 0.3):
        """The kept copy of a recording's picture, for a job that reads it: the session as it is
        then, the copy's path, and how much of the job's progress went to making it (none if it
        was there, else ``share``). A meeting recorded from a browser has its copy made of what
        the stream sent, first (``keep_picture``); pictures beside a copy that is there are left
        by a job that was stopped between the two. RuntimeError if no picture is kept."""
        path = entry.screen_file(rec["id"])
        made = 0.0
        if path is None or entry.screen_frames(rec["id"]) is not None:
            path = self.keep_picture(entry, rec, lambda f, phase=None: progress(share * f, phase), cancelled) or path
            entry, made = self.library.require(entry.id), share
        if path is None:
            raise RuntimeError("No picture of this recording is kept")
        return entry, path, made

    def read_screen(self, job: dict, progress, cancelled) -> dict:
        """Reads the picture kept of a recording (screenread.py), keeps the timeline of whose
        tile was marked as speaking, and sets it against the recording's transcript."""
        entry, rec = self._recording(job)
        entry, path, made = self.picture_of(entry, rec, progress, cancelled)
        reading = (lambda f, phase=None: progress(made + (1 - made) * f, phase)) if made else progress
        found = screenread.read(path, entry.screen_info(rec["id"]), self.reader, progress=reading, cancelled=cancelled)
        self.library.set_screen_read(entry.id, rec["id"], found)
        if found["detector"] is None:
            return {"device": "cpu", "info": "No meeting was found on the screen: it shows no layout this can read."}
        had_turns = bool(fmt.speaker_turns(rec))
        said = self.apply_speakers(entry.id, rec["id"])
        if not had_turns:
            self.queue_voices(entry.id, rec["id"])  # the screen has just told its speakers apart
        named = sum(1 for tile in found["tiles"] if tile["name"])
        return {"device": "cpu", "info": f"{len(found['tiles'])} tiles on the screen, {named} with a name read. {said}".strip()}

    def _made_speakers(self, entry, rec_id: str, segments: list[dict], made_of: str | None = None) -> tuple[list[dict], list[int | None], str] | None:
        """A transcript's lines cut by speaker, who spoke each (numbered in the order first
        heard; None for a line nobody was heard saying, which is not a speaker) and what told
        them apart, for a transcript by a model that doesn't: the model that tells voices
        apart, if it has been run on the recording for its turns, or else the marks on the
        recording's screen, if that was read and showed any. ``made_of`` is what of a two-channel
        recording the transcript was made of (track_for_models): the screen's speakers are then
        made with the microphone in step. Turns found in other sound are used all the same (they
        keep the meeting channel's time), and found again in the transcript's (``_heard_apart``)."""
        heard, read = entry.audio_turns(rec_id), entry.screen_read(rec_id)
        made, source = None, None
        if heard is not None and segments:
            made, source = turns.by_voice(heard["turns"], segments), heard["model"]
        if made is None and read is not None and segments:
            # In a meeting recorded with the microphone beside it, what is on the microphone
            # alone is the person recording's, whoever's tile is marked: a speaker of its own.
            found = self.moments_of(entry, entry.recording(rec_id), in_step=made_of is not None)
            made, source = screenread.speakers(read["tiles"], segments, found.mine if found else None), naming.SCREEN
        if made is None:
            return None
        lines, who = made
        numbers: dict[int, int] = {}
        return lines, [None if voice < 0 else numbers.setdefault(voice, len(numbers)) for voice in who], source

    def channels_of(self, entry, rec: dict | None) -> tuple[list[str], np.ndarray, int | None] | None:
        """For a meeting recorded with the microphone of the person recording beside the
        meeting's sound (its channels say so): what the two channels are, their levels, and how
        much later the meeting's sound is on its own channel than on the microphone, where the
        microphone has it too (channels.py). None for any other recording, one that is still
        being made, and one whose audio isn't here, hasn't two channels or can't be read. The
        levels of the last few recordings are kept, so that a recording is decoded once for all
        of its jobs; the lag is measured once and kept with the recording's stream, and so is how
        much of the meeting's sound is on the microphone (``channels.copied``), which tells the
        session page what to play."""
        roles = entry.channel_roles(rec["id"]) if rec is not None else None
        path = entry.audio_file(rec) if roles is not None else None
        if path is None or (entry.stream_info(rec["id"]) or {}).get("state") == "live":
            return None
        try:
            stat = path.stat()
            db = self._levels_of(path)
            if db.shape[0] != 2:
                return None
            kept = entry.channel_lag(rec["id"])
            if kept is None:
                kept = {"ms": channels.lag_ms(path, roles, db)}
                share = self._copied(entry, rec, db, roles)
                self.library.update_stream(entry.id, rec["id"], lag={**kept, **({"copied": share} if share is not None else {}), "bytes": stat.st_size})
            elif not isinstance(entry.stream_info(rec["id"])["lag"].get("copied"), (int, float)):
                # Measured before how much of the meeting is on the microphone was kept beside the
                # lag: that is added from the levels in hand, and the lag left as it was found.
                share = self._copied(entry, rec, db, roles)
                if share is not None:
                    self.library.update_stream(entry.id, rec["id"], lag={**entry.stream_info(rec["id"])["lag"], "copied": share})
        except Exception as e:  # noqa: BLE001 - the voices are named by the other sources all the same
            log.warning("The channels of %s/%s can't be measured (%s)", entry.folder.name, rec["file"], e)
            return None
        return roles, db, kept["ms"]

    def _levels_of(self, path: Path) -> np.ndarray:
        """The levels of an audio file's channels (channels.levels), those of the last few files
        kept, so that a recording is decoded once for all that measures them."""
        stat = path.stat()
        key = (str(path), stat.st_size, stat.st_mtime_ns)
        with self._levels_lock:
            db = self._levels.get(key)
        if db is None:
            db = channels.levels(path)
            with self._levels_lock:
                self._levels[key] = db
                while len(self._levels) > LEVELS_KEPT:
                    del self._levels[next(iter(self._levels))]
        return db

    @staticmethod
    def _copied(entry, rec: dict, db: np.ndarray, roles: list[str]) -> float | None:
        """How much of the meeting's sound is on the microphone (channels.copied), or None where
        it can't be measured: it only tells the session page what to start on, and is left
        unknown (the meeting's sound alone) rather than take the lag and the moments with it."""
        try:
            return channels.copied(db, roles)
        except Exception as e:  # noqa: BLE001 - see above
            log.warning("How much of the meeting is on the microphone of %s/%s can't be measured (%s)", entry.folder.name, rec["file"], e)
            return None

    def moments_of(self, entry, rec: dict | None, in_step: bool | None = None) -> channels.Moments | None:
        """Which moments of such a recording something is heard, and which are the
        microphone's alone (channels.py). None as ``channels_of``. On the time of its transcript:
        with the channels in step where that was made of a track made of them (``heard``;
        ``in_step`` says so for one about to be made), and as they were recorded for one made of
        the recording as it is (before there was a choice)."""
        found = self.channels_of(entry, rec)
        if found is None:
            return None
        if in_step is None:
            in_step = (entry.desktop_transcript(rec["id"]) or {}).get("heard") is not None
        return channels.moments(found[1], found[0], found[2] if in_step else None)

    def track_for_models(self, entry, rec: dict, hear: str | None) -> tuple[np.ndarray | None, str | None]:
        """What the models are given of a recording, and what that is called: ``(None, None)``
        for the recording as it is (one channel, or two whose microphone holds no copy of the
        meeting's sound, mixed as ever, or ``hear`` None); else one track, mono float32 at 16 kHz,
        made of a meeting recorded with the microphone beside it as ``hear`` says (``"both"``, the
        two in step with every voice once, ``channels.heard``; ``"meeting"`` or ``"mic"``, that
        channel alone, ``channels.one``)."""
        found = self.channels_of(entry, rec) if hear is not None else None
        if found is None:
            return None, None
        roles, db, lag = found
        path = entry.audio_file(rec)
        if hear == "meeting":
            return channels.one(path, roles, channels.MEETING), hear
        if hear == "mic":
            return channels.one(path, roles, channels.RECORDER, lag), hear
        if lag is None:
            return None, None
        return channels.heard(path, roles, lag, db), "both"

    def samples_of(self, entry, rec: dict) -> np.ndarray:
        """A recording's sound as its transcript was made of it (``heard``), decoded to one track:
        what its speaker turns are about, for the voice library. Not what the models are to hear
        next (``models_hear``), which may not have been transcribed yet."""
        return self.sound_of(entry, rec, apart=False)[0]

    def sound_of(self, entry, rec: dict, apart: bool = True) -> tuple[np.ndarray, np.ndarray | None]:
        """A recording's sound for the voice library (``samples_of``) and, where that is the
        recording as it is, of more than one channel mixed (a meeting recorded with headphones on,
        its microphone beside its sound; a file of two channels), its channels apart on the same
        timeline, both of one pass through the file (audio.decode_apart): a voice's band is
        measured on the channel that carries it, its print made of the mix
        (people.voice_stretches). No channels (None) for a file of one, for one channel of the two
        alone, for the two in step, the microphone there only where it has the person recording
        (channels.heard), and wherever the channels can't be had apart: the mix is measured then,
        as before channels were. ``apart`` False: none decoded."""
        track, _ = self.track_for_models(entry, rec, (entry.desktop_transcript(rec["id"]) or {}).get("heard"))
        if track is not None:
            return track, None
        path = entry.audio_file(rec)
        if apart:
            try:
                return audio.decode_apart(path)
            except Exception as e:  # noqa: BLE001 - decoded as it always was, mixed, below
                log.warning("%s/%s can't be decoded with its channels apart (%s): the mix is used", entry.folder.name, rec["file"], e)
        return audio.decode(path), None

    @contextlib.contextmanager
    def file_for_models(self, entry, rec: dict):
        """The file a model is given for a recording, and what it is (``track_for_models``): the
        recording itself and None, or a copy of the track made for the models and what it was
        made of, there while the model reads it and deleted afterwards."""
        path = entry.audio_file(rec)
        samples, heard = self.track_for_models(entry, rec, entry.models_hear(rec["id"]))
        if samples is None:
            yield path, None
            return
        peak = float(np.abs(samples).max()) if len(samples) else 0.0
        if peak > 1.0:  # where two people talk at once; as 16-bit samples it would be cut off
            samples /= peak
        with tempfile.NamedTemporaryFile(prefix=TRACK_PREFIX, suffix=".wav", delete=False) as made:
            copy = Path(made.name)
        try:
            with wave.open(str(copy), "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(audio.SAMPLE_RATE)
                out.writeframes((np.clip(samples, -1.0, 1.0) * 32767).astype("<i2").tobytes())
            yield copy, heard
        finally:
            copy.unlink(missing_ok=True)

    def apply_speakers(self, session_id: str, rec_id: str) -> str:
        """Puts what is known of a recording's speakers to its transcript, and says what came
        of it.

        A transcript of the desktop's by a model that doesn't tell speakers apart gets its
        speakers made: from the turns of the model that does, if it was run for them (the voices
        are then the voices it heard), or else from the screen (the voices are then the tiles,
        and the people of a room are one). A line nobody was heard saying, or said while no
        tile was marked, gets no speaker. Speaker turns the transcript's own model heard, or
        the phone found, are left as they are. Whichever turns there are, they are then
        measured against the screen's marks, if it was read: the evidence the resolver names
        the voices by, and by which it knows a tile with several voices for a room.

        A meeting recorded from a browser, with the microphone of the person recording on a
        channel of its own, has its turns measured against its two channels as well
        (channels.py): the voice on the microphone alone is that person. The screen leaves
        those moments to the microphone. In the speakers it makes, the words said then are a
        speaker of their own; in what it measures, they count for nobody.
        """
        entry = self.library.get(session_id)
        rec = entry.recording(rec_id) if entry else None
        if rec is None:
            return ""
        owned = entry.desktop_transcript(rec_id)
        said = ""
        if owned is not None and not owned.get("live") and (not owned.get("speakers") or owned.get("speakersFrom")):
            made = self._made_speakers(entry, rec_id, owned["segments"], owned.get("heard"))
            if (made is not None and any(voice is not None for voice in made[1])
                    and self.library.set_speakers(session_id, rec_id, made[0], made[1], made[2], owned["createdAt"])):
                said = ("The transcript's speakers were told apart by the screen." if made[2] == naming.SCREEN
                        else f"The transcript's lines were given to the voices {self.registry.name_of(made[2])} heard.")
                entry = self.library.require(session_id)
                rec = entry.recording(rec_id)
        read, heard = entry.screen_read(rec_id), fmt.speaker_turns(rec)
        if not heard:
            return said
        # The lines that are nobody's are speech all the same: no silence, and no voice's own time.
        own = fmt.own_turns(rec)
        nobody = [(seg["s"], seg["e"]) for seg, voice in zip(rec.get("transcript") or [], own) if voice is None] if own is not None else []
        moments = self.moments_of(entry, rec)
        if moments is not None:
            mine = self.recorder_name(entry, rec_id)
            found = {"at": fmt.now_ms(), "roles": entry.channel_roles(rec_id), **channels.measure(moments, heard, nobody),
                     **({"name": mine} if mine else {})}
            self.library.set_evidence(session_id, rec_id, naming.MICROPHONE, found, turns=turns_key(rec))
            mics = naming.microphone_claims(found)
            if any(claim["strong"] for claim in sum(mics.values(), [])):
                said = f"{said} The voice on the microphone alone is the person recording.".strip()
            elif mics:
                said = f"{said} {'One voice is' if len(mics) == 1 else f'{len(mics)} voices are'} mostly on the microphone: maybe the person recording.".strip()
        if read is None or not read.get("tiles"):
            return said
        found = {**{k: read.get(k) for k in ("at", "detector", "reader", "frames", "readFrames")},
                 **screenread.measure(read["tiles"], heard, nobody, moments.mine if moments is not None else None)}
        self.library.set_evidence(session_id, rec_id, naming.SCREEN, found, turns=turns_key(rec))
        return f"{said} {len(naming.screen_claims(found))} of {len(found['voices'])} voices point at a name.".strip()

    def recorder_name(self, entry, rec_id: str) -> str | None:
        """What the voice on a recording's microphone is called: the name of whoever recorded it.
        That is the name set in this space's Settings for one recorded here (its stream's
        ``recorder`` this space's key, or not said); during the first jobs of a meeting recorded
        into a team's library, its recorder's (``namer``); and for one recorded in another space
        (a team's meeting, or one moved here), the name its microphone was given before, by its
        first jobs or when its names were made its own (naming.settled), which no Settings here
        are about. Where none is, the one given before stays. None: no name."""
        sources = ((entry.sidecar.get("names") or {}).get("evidence") or {}).get(rec_id)
        heard = sources.get(naming.MICROPHONE) if isinstance(sources, dict) else None
        before = naming.clean_name(heard.get("name")) or None if isinstance(heard, dict) else None
        namer = self.namer(entry)
        if namer is not self:
            return namer.config.your_name or before
        if (entry.stream_info(rec_id) or {}).get("recorder") in (None, self.owner):
            return self.config.your_name or before
        return before

    def match_voices(self, job: dict, progress, cancelled) -> dict:
        """Matches a recording's voices against the voice library (people.py) and keeps what it
        found as evidence for the resolver. The prints of the voices are not kept."""
        entry, rec = self._recording(job)
        turns = fmt.speaker_turns(rec)
        if not turns:
            raise RuntimeError("This recording has no speaker turns to match")
        namer = self.namer(entry)  # (a team's meeting recorded into it: its adder's voice library)
        if not namer.config.voice_library:
            raise RuntimeError("The voice library is switched off (Settings)")
        path = entry.audio_file(rec)
        if path is None:
            raise RuntimeError(f"{rec['file']} hasn't been uploaded yet")
        progress(0.0, "Reading the audio")
        samples, tracks = self.sound_of(entry, rec)
        found = people.matches(samples, turns, namer.people, self.embedder, lambda f, phase=None: progress(0.1 + 0.9 * f, phase), cancelled,
                               tracks=tracks)
        self.library.set_evidence(entry.id, rec["id"], naming.VOICEPRINT, found, turns=turns_key(rec))
        claims = naming.voiceprint_claims(found)
        strong = sum(1 for found_for in claims.values() for claim in found_for if claim["strong"])
        return {"device": "cpu", "info": f"{strong} of {len(found['voices'])} voices matched a remembered person"
                                         + (f", {len(claims) - strong} more as a suggestion." if len(claims) > strong else ".")}

    # -- people's pictures ----------------------------------------------------------------

    def own_tiles(self, entry, resolved: dict | None = None) -> dict[int, dict]:
        """The voices of a session with a tile of their own on a kept screen, and the moment and
        square their picture is cut from (naming.own_tiles): the square worked out for it where
        the session keeps one (``portraits``), else the middle of the tile. Nothing is decoded."""
        kept = {rec["id"] for rec in entry.session.get("recordings", []) if entry.screen_info(rec["id"]) is not None}
        return naming.own_tiles(entry.who() if resolved is None else resolved, kept, entry.portraits())

    def work_out_portraits(self, entry, resolved: dict | None = None) -> dict[int, dict]:
        """Works out where in their tile the pictured voices of a session are (portraits.py), for
        those whose square isn't kept yet, keeps the squares in the session, and returns the
        voices' tiles with them (``own_tiles``)."""
        tiles = self.own_tiles(entry, resolved)
        missing = [tile for tile in tiles.values() if tile["cut"] != "kept"]
        if not missing:
            return tiles
        by_recording: dict[str, dict[tuple, dict]] = {}
        stored = entry.portraits()
        for tile in tiles.values():
            key = (tuple(tile["tile"]), tuple(tile["moments"]))
            cuts = by_recording.setdefault(tile["recording"], {})
            if key in cuts:
                continue
            if tile["cut"] == "kept":  # what is kept for the tiles in use stays; the rest goes
                cuts[key] = next(c for c in stored.get(tile["recording"], []) if c.get("tile") == tile["tile"] and c.get("moments") == tile["moments"])
                continue
            try:
                found = portraits.portrait(entry.screen_file(tile["recording"]), tile["tile"], tile["moments"])
            except Exception as e:  # noqa: BLE001 - the picture is the middle of the tile until it can be worked out
                log.warning("Where the person is in a tile of %s couldn't be worked out: %s", entry.folder.name, e)
                continue
            cuts[key] = {"tile": tile["tile"], "moments": tile["moments"], **found, "at": fmt.now_ms()}
        for rec_id, cuts in by_recording.items():
            if any(tile["recording"] == rec_id and tile["cut"] != "kept" for tile in missing):
                self.library.set_portraits(entry.id, rec_id, list(cuts.values()))
        return self.own_tiles(self.library.require(entry.id), resolved)

    def _linked(self, found: dict) -> dict | None:
        """The person of the voice library a resolved voice's name is linked to (a name given
        with its link, or applied from a voiceprint), if they are still there and are still
        called that: a link made before the person was renamed is no link to this name."""
        if not found.get("person"):
            return None
        try:
            person = self.people.get(found["person"])
        except people.NotKnown:
            return None
        return person if naming.same_name(person["name"], found.get("name")) else None

    def person_for(self, found: dict) -> dict | None:
        """The person of the voice library a resolved voice stands for, for showing their
        picture: the one its name is linked to (``_linked``), or else the one person of the
        library with the name it goes by (a name from the screen or the phone is linked to
        nobody). None while the voice library is switched off."""
        if not self.config.voice_library or not found.get("name"):
            return None
        return self._linked(found) or self.people.only_named(found["name"])

    def _keeper(self, found: dict, tile: dict) -> dict | None:
        """The person of the voice library a voice's own tile is a picture of, for keeping it:
        stricter than ``person_for``, as a wrong face kept is worse than none. The voice's name
        is linked to them by a person (not an agent's word) or by a voiceprint (``_linked``), or
        else the tile's own label, read whole and not filled out from one the screen cut short,
        is the name the voice has and the name of exactly one person of the library (a meeting
        named from its screen before the library had anybody in it)."""
        if found.get("by") != naming.AGENT:
            linked = self._linked(found)
            if linked is not None:
                return linked
        if tile.get("whole") and naming.same_name(tile.get("label"), found.get("name")):
            return self.people.only_named(found["name"])
        return None

    def settle_names(self, session_id: str) -> bool:
        """For a meeting recorded or uploaded into a team's library, named by the voice library of
        whoever added it (``namer``): its names are made its own (Library.settle_names), the voice
        on the microphone called by its recorder's name where nothing else names it, and that
        voice library names it no more. Done once its first jobs are over (``keep_pictures``,
        after one that failed or was cancelled too), at once where it is added with none, and
        before anything somebody does with it through the team (server.py): its adder's voice
        library names it in the jobs of their own adding it alone. Whether anything changed."""
        entry = self.library.get(session_id)
        record = sharing.team_record(entry.sidecar) if entry is not None else None
        if record is None or not record.get("namesFrom"):
            return False
        namer, by = self.namer(entry), record.get("addedBy") or {}
        mine = namer.config.your_name if namer is not self else None
        return self.library.settle_names(session_id, recorder=mine or by.get("name") or by.get("username"))

    def keep_pictures(self, session_id: str) -> int:
        """Works out where the session's pictured voices are in their tiles, where that isn't
        kept yet (``work_out_portraits``: their pictures in the meeting, whether or not the voice
        library is on), and sees to the voice library's pictures, while it is switched on:

        - each person of it that a voice of this session has its own tile for (``_keeper``) gets
          that square of the tile at the moment the session page shows (``people.PICTURE_PX`` a
          side at most), unless they have one from a later session (by date, then by session id,
          so that two of one date fall the same way each time), or somebody asked to keep none;
        - a person whose picture came from this session, which no longer gives them that one
          (the voice was named otherwise, the tile turned out to be a room, the video went), has
          it taken back, and the latest of the other sessions that gave them one gives it again
          (``people.picture_sources``: those sessions are remembered, so the library isn't gone
          through for it).

        Done on the worker once the session's jobs are over (``queue_pictures``), and by
        ``keep_all_pictures``. Returns how many pictures were kept. The names it goes by are the
        ones the meeting's owner gave (Entry.who's ``own``): a name given by somebody the meeting
        is shared with neither gives anybody of the owner's voice library a picture nor takes one
        away, now or later (sharing.py).

        A meeting recorded or uploaded into a team's library has its names made its own here,
        once none of its jobs that may change its voices is queued or running (its first ones):
        the voice library of whoever added it, which named it till then (``namer``), names it no
        more, and nothing of that library stays with it (Library.settle_names)."""
        with self._pictures_lock:
            if not self.jobs.active_for(session_id, self.PICTURES_WAIT_FOR):
                self.settle_names(session_id)
            entry = self.library.get(session_id)
            if entry is None:
                return 0
            resolved = entry.who(own=True)
            tiles = self.work_out_portraits(entry, resolved)
            if not self.config.voice_library:
                return 0
            entry = self.library.require(session_id)
            gives = self._gives(entry, resolved, tiles)
            count = 0
            for person_id, (tile, about) in gives.items():
                self.people.note_source(person_id, about)
                count += self._keep_one(entry, person_id, tile, about)
            for person in self.people.all():
                if person["id"] in gives:
                    continue
                self.people.drop_source(person["id"], entry.id)
                kept = person.get("picture") if isinstance(person.get("picture"), dict) else None
                if kept is not None and kept.get("session") == entry.id:
                    self.people.take_back_picture(person["id"])
                    count += self._picture_again(person["id"])
            return count

    def _gives(self, entry, resolved: dict, tiles: dict) -> dict[str, tuple[dict, dict]]:
        """The pictures a session gives the voice library's people: person id -> (the voice's
        tile, where the picture is from), the first voice's for a person of several voices."""
        out: dict[str, tuple[dict, dict]] = {}
        for voice, tile in tiles.items():
            person = self._keeper(resolved[voice], tile)
            if person is not None and person["id"] not in out:
                out[person["id"]] = (tile, {"session": entry.id, "date": int(entry.session.get("createdAt") or 0),
                                            **{k: tile[k] for k in ("recording", "t", "box")}})
        return out

    def _keep_one(self, entry, person_id: str, tile: dict, about: dict) -> int:
        """Cuts and keeps one person's picture from a session, where it is to be theirs."""
        person = self.people.get(person_id)
        if person.get("noPicture") or self.people.has_picture_from(person_id, about):
            return 0
        if self.people.has_later_picture(person_id, about):
            return 0  # one from a later meeting: not cut for nothing
        picture = self._picture(entry.screen_file(tile["recording"]), tile)
        return int(picture is not None and self.people.keep_picture(person_id, picture, about))

    def _picture_again(self, person_id: str) -> int:
        """A person's picture from the latest other session that still gives them one, after
        the one they had was taken back; the sessions that don't any more are forgotten."""
        for source in self.people.picture_sources(person_id):
            entry = self.library.get(source["session"])
            if entry is not None:
                resolved = entry.who(own=True)
                found = self._gives(entry, resolved, self.work_out_portraits(entry, resolved)).get(person_id)
                if found is not None and self._keep_one(self.library.require(entry.id), person_id, *found):
                    return 1
            self.people.drop_source(person_id, source["session"])
        return 0

    @staticmethod
    def _picture(path: Path | None, tile: dict) -> bytes | None:
        """The square of a tile at a moment, as a JPEG of ``people.PICTURE_PX`` a side at most."""
        from PIL import Image

        cut = screenread.crop(path, tile["t"], tuple(tile["box"])) if path is not None else None
        if cut is None:
            return None
        with Image.open(io.BytesIO(cut)) as image:
            if image.width > people.PICTURE_PX:
                image = image.convert("RGB").resize((people.PICTURE_PX, round(image.height * people.PICTURE_PX / image.width)), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            image.convert("RGB").save(out, format="JPEG", quality=85)
        return out.getvalue()

    def keep_all_pictures(self) -> dict:
        """Goes once through every session of the library for pictures of the voice library's
        people (``keep_pictures``): how many pictures were kept, how many people have one now, of
        how many sessions, and how many couldn't be read and were skipped. Newest sessions first,
        so that each person's picture is cut once, from their latest meeting (an earlier one
        gives none over it). One at a time: ``Busy`` while another is going through."""
        if not self._going_through.acquire(blocking=False):
            raise Busy("the sessions are being gone through for pictures already")
        try:
            count = sessions = skipped = 0
            for entry in sorted(self.library.entries(), key=lambda e: (e.session.get("createdAt", 0), e.id), reverse=True):
                try:
                    count += self.keep_pictures(entry.id)
                except Exception:  # noqa: BLE001 - the other sessions are gone through all the same
                    log.exception("The pictures of the people of session %s could not be kept", entry.id)
                    skipped += 1
                    continue
                sessions += 1
            with_one = sum(1 for p in self.people.all() if self.people.picture_file(p["id"]) is not None)
            return {"kept": count, "people": with_one, "sessions": sessions, "skipped": skipped}
        finally:
            self._going_through.release()

    def correct_speakers(self, session_id: str, rec_id: str, lines: list[int], starts: list[int], to: dict | None,
                         ends: list[int] | None = None) -> list[dict]:
        """Says who said lines of a recording's transcript, or gives them back
        (``Library.set_line_speakers``). A corrected line is speech of the voice it now has, as
        any other is: what the screen and the microphone show is measured against the turns as
        they now are, here and now (``apply_speakers``), and matching against the voice library
        is queued again. Nothing else is: the summary stays as it was and says the transcript
        has changed since, as it does when a line's words are corrected. The correction is kept
        whatever becomes of those: one that fails is logged, and found again the next time.
        Returns the jobs."""
        self.library.set_line_speakers(session_id, rec_id, lines, starts, to, ends)
        try:
            self.apply_speakers(session_id, rec_id)
            jobs = self.queue_voices(session_id, rec_id)
        except Exception:  # noqa: BLE001 - the correction is saved: it stands
            log.exception("Who is who in session %s couldn't be worked out again after a correction", session_id)
            jobs = []
        self.queue_pictures(session_id)  # whose tile a voice speaks at may have changed with the line
        self.queue_talkover(session_id)  # and who started while somebody else was speaking
        return jobs

    @staticmethod
    def remembered_from(entry, voice: int) -> tuple[dict, list] | None:
        """The recording a voice of a session is remembered from, with its speaker turns: the
        one it speaks most in by itself, of those whose audio is here. None if there is none.
        Only one, since a session's recordings may be one meeting heard twice (two channels of
        it), whose speech would then count twice."""
        best = None
        for rec in entry.session.get("recordings", []):
            turns = fmt.speaker_turns(rec)
            mine = sum(e - s for s, e in people.own_speech(turns, voice))
            if mine and entry.audio_file(rec) is not None and (best is None or mine > best[0]):
                best = (mine, rec, turns)
        return (best[1], best[2]) if best else None

    @staticmethod
    def heard_via(entry, rec: dict, voice: int) -> str:
        """How a voice of a recording reached the desktop (``heard.via``, people.VIA): "file" for
        an imported file; of a meeting recorded with the microphone of the person recording
        beside its sound, "mic" for a voice the microphone says is on it alone
        (naming.microphone_claims), or the channel the transcript was made of alone, and
        "meeting" for the rest; of anything else streamed, "meeting" for the Record page's sound
        of a meeting without the microphone (its source says so) and "mic" otherwise; "phone" for
        the phone app's recording. Kept for later: nothing is matched by it."""
        if isinstance(entry.sidecar.get("import"), dict):
            return "file"
        stream = entry.stream_info(rec["id"])
        if stream is None:
            return "phone"
        if entry.channel_roles(rec["id"]) is None:
            return "meeting" if "without the microphone" in str(stream.get("source") or "") else "mic"
        heard = (entry.desktop_transcript(rec["id"]) or {}).get("heard")
        if heard in ("meeting", "mic"):
            return heard
        found = naming.section(entry.sidecar)["evidence"].get(rec["id"], {}).get(naming.MICROPHONE)
        return "mic" if isinstance(found, dict) and str(voice) in naming.microphone_claims(found) else "meeting"

    def remember_voice(self, session_id: str, voice: int, name: str, person: str | None = None, confirmed: bool = False) -> dict:
        """Adds a voice of a session to the voice library under ``name`` (or as the person
        ``person``, by id): its print from the recording it speaks most in (``remembered_from``),
        kept as a print or, with less than ``people.MIN_SECONDS`` of its own speech there, as a
        sample, with the band it was heard in and how (``heard_via``), the measures of its sound
        and the speech it is made of, to be listened to (``clip_of``), in one of the person's
        profiles or a new one (people.People.remember; ``confirmed``: a person confirmed a name
        suggested for it across the band). An explicit act, on a name a person gave. Returns the
        person."""
        if not self.config.voice_library:
            raise BadInput("the voice library is switched off (Settings)")
        entry = self.library.require(session_id)
        found = self.remembered_from(entry, voice)
        if found is None:
            raise BadInput("this voice has no speech with its audio here")
        rec, turns = found
        samples, tracks = self.sound_of(entry, rec)
        sound = people.voice_sound(samples, turns, voice, self.embedder, least=people.SAMPLE_MIN_SECONDS, tracks=tracks)
        if sound.vector is None:
            raise BadInput(f"this voice has {people.whole(sound.seconds)} s of speech to itself; keeping even a sample of a voice takes {people.SAMPLE_MIN_SECONDS:.0f} s")
        heard = {**sound.heard, "via": self.heard_via(entry, rec, voice)} if sound.heard else None
        speech, clip = people.voice_speech(samples, turns, voice)[0], None
        try:
            clip = (self.clip_of(speech), len(speech) / people.RATE)
        except Exception:  # noqa: BLE001 - the voice is remembered all the same, and its speech cut later (queue_clips)
            log.exception("The speech of voice %s of session %s couldn't be kept to be listened to", voice, entry.id)
        found = self.people.remember(name, sound.vector, min(sound.seconds, people.MAX_SECONDS), self.embedder, session=entry.id, recording=rec["id"],
                                     voice=voice, title=entry.session.get("title", ""), date=entry.session.get("createdAt", 0), person=person,
                                     heard=heard, quality=sound.quality, confirmed=confirmed, clip=clip)
        if any(item["session"] == entry.id and item["recording"] == rec["id"] for item in self.people.uncut()):
            self.queue_clips()  # (its speech couldn't be made or written now: cut from its meeting later)
        return found

    # -- the speech of the voice library's prints and samples (people.CLIPS) --------------------

    @staticmethod
    def clip_of(speech: np.ndarray) -> bytes:
        """Speech (16 kHz mono) as a clip of the voice library, AAC in MP4 (audio.m4a_bytes):
        scaled down only where it goes past full scale (two voices of a mix at once), which as
        AAC would be cut off."""
        speech = np.asarray(speech, np.float32)
        peak = float(np.abs(speech).max()) if len(speech) else 0.0
        return audio.m4a_bytes(speech / peak if peak > 1.0 else speech)

    def queue_clips(self) -> None:
        """Has the speech of the voice library's prints and samples that keep none (a version
        from before clips kept them, or theirs couldn't be made) cut from their meetings, on the
        worker between jobs (``_cut_due_clips``): once, one recording at a time, without a job
        of its own. Done as the App starts (and a person's space opens) where any keeps none, and
        when the library folder changes, and where remembering a voice couldn't keep its speech.
        Asked for while a pass goes on, it tries every recording again."""
        with self._clips_lock:
            self._clips_due, self._clips_asked = True, self._clips_asked + 1
        self.jobs.nudge()

    def _cut_due_clips(self) -> bool:
        """On the worker, between jobs (``queue_clips``): the speech of the prints and samples of
        one recording that keep none, cut from it (``cut_clips_of``), each recording once; those
        whose meeting is gone are passed over. Returns whether a recording was decoded; once none
        is left to try, it is done. The voice library of the App of a server people sign in to is
        nobody's (each space has its own), and is left as it is."""
        if not self._clips_due:
            return False
        if self._root is None and self.signed_in:
            self._clips_due = False
            return False
        with self._clips_lock:
            if self._clips_pass != self._clips_asked:  # (asked again: from the start)
                self._clips_pass, self._clips_tried = self._clips_asked, set()
        groups: dict[tuple, list[dict]] = {}
        for item in self.people.uncut():
            groups.setdefault((item["session"], item["recording"]), []).append(item)
        for key, items in groups.items():
            if key in self._clips_tried:
                continue
            self._clips_tried.add(key)
            try:
                if self.cut_clips_of(*key, items):
                    return True
            except Exception:  # noqa: BLE001 - the others are cut all the same
                log.exception("The speech of the voice library's prints of session %s couldn't be cut", key[0])
                for item in items:
                    self.clip_trouble[item["entry"]] = "its speech couldn't be cut"
                return True
        with self._clips_lock:
            if self._clips_pass == self._clips_asked:  # (else asked again meanwhile: the next call starts over)
                self._clips_due, self._clips_tried = False, set()
        return False

    def cut_clips_of(self, session_id, rec_id, items: list[dict]) -> bool:
        """Cuts the speech the prints and samples (or parts of them) ``items`` (People.uncut) of
        a recording are made of from it, as its transcript is now, and keeps it as theirs
        (People.keep_clip, "later"): of each, its voices' longest stretches alone, as remembering
        cut them (people.voice_speech), from the recording's sound as its transcript was made of
        it (``samples_of``). Where that gives the voices other seconds of their own than it says
        it was made of (its transcript was corrected since), the clip says so
        (``transcriptChanged``). Nothing is cut where the meeting is gone, its recording or its
        audio isn't here, or the voices have no speech of their own there now (``clip_trouble``
        says which of those, for the page). Returns whether the recording was decoded."""
        entry = self.library.get(session_id) if isinstance(session_id, str) else None
        if entry is None:
            return False  # (the page says its meeting has been deleted)
        rec = entry.recording(rec_id) if isinstance(rec_id, str) else None
        why = "its recording is no longer in its meeting" if rec is None else "its recording's audio isn't here" if entry.audio_file(rec) is None else None
        decoded, samples = why is None, None
        if decoded:
            try:
                samples = self.samples_of(entry, rec)
            except Exception as e:  # noqa: BLE001 - said for the page; the others are cut all the same
                log.warning("The speech of the voice library's prints of %s/%s can't be cut: its audio can't be read (%s)", entry.folder.name, rec["file"], e)
                why = "its recording's audio can't be read"
        if why is not None:
            for item in items:
                self.clip_trouble[item["entry"]] = why
            return decoded
        turns = fmt.speaker_turns(rec)
        for item in items:
            cut = [people.voice_speech(samples, turns, voice) for voice in item["voices"]]
            speech = np.concatenate([speech for speech, _ in cut]) if cut else np.zeros(0, np.float32)
            if not len(speech):
                self.clip_trouble[item["entry"]] = "its voice has no speech of its own in its meeting now"
                continue
            own = sum(people.kept_seconds(min(seconds, people.MAX_SECONDS)) for _, seconds in cut)
            changed = abs(own - item["seconds"]) > 0.05 * len(cut)
            try:
                self.people.keep_clip(item["person"], item["entry"], item["voices"], self.clip_of(speech), len(speech) / people.RATE,
                                      transcript_changed=changed)
                self.clip_trouble.pop(item["entry"], None)
            except Exception:  # noqa: BLE001 - the others are cut all the same
                log.exception("The speech of a print of session %s couldn't be kept", entry.id)
                self.clip_trouble[item["entry"]] = "its speech couldn't be kept"
        return True

    # -- other meetings a person of the voice library is named in, to keep instead -------------

    @staticmethod
    def named_as(found: dict, person: dict) -> str | None:
        """How a resolved voice (Entry.who) is named as a person of the voice library, under the
        name they have now: "you", a name a person gave, linked to them (not an agent's), or
        "voiceprint", where matching against the library named it; None for anything else (a
        name of the screen's or the phone's alone, an agent's, another person's)."""
        if found.get("person") != person["id"] or not naming.same_name(found.get("name"), person["name"]):
            return None
        if found.get("source") == naming.YOU:
            return None if found.get("by") == naming.AGENT else naming.YOU
        return naming.VOICEPRINT if naming.VOICEPRINT in str(found.get("source") or "").split("+") else None

    def voices_elsewhere(self, person_id: str) -> list[dict]:
        """The voices a person of the voice library is named as (``named_as``) in the meetings of
        this library that none of their prints or samples come from, the latest meeting first,
        each with what remembering it would keep (``remembered_from``): ``{"session", "title",
        "date", "voice", "recording", "seconds", "by", "band"}``, ``seconds`` its own speech there
        as a print or sample would keep it and ``band`` the band matching measured it in there
        (None where it didn't). A voice with less than ``people.SAMPLE_MIN_SECONDS`` of its own,
        which couldn't be kept, isn't listed. NotKnown if there is no such person."""
        person = self.people.get(person_id)
        kept = {x.get("session") for kind in ("prints", "samples") for x in person.get(kind) or []}
        out = []
        for entry in self.library.entries():
            if entry.id in kept:
                continue
            for voice, found in entry.who(own=True).items():
                by = self.named_as(found, person)
                source = self.remembered_from(entry, voice) if by is not None else None
                if source is None:
                    continue
                seconds = people.kept_seconds(min(people.own_seconds(source[1], voice), people.MAX_SECONDS))
                if seconds < people.SAMPLE_MIN_SECONDS:
                    continue
                matched = (naming.section(entry.sidecar)["evidence"].get(source[0]["id"]) or {}).get(naming.VOICEPRINT)
                heard = (matched.get("voices") or {}).get(str(voice)) if isinstance(matched, dict) and isinstance(matched.get("voices"), dict) else None
                band = heard.get("band") if isinstance(heard, dict) and heard.get("band") in naming.BANDS else None
                out.append({"session": entry.id, "title": entry.session.get("title", ""), "date": entry.session.get("createdAt", 0), "voice": voice,
                            "recording": source[0]["id"], "seconds": seconds, "by": by, "band": band})
        return sorted(out, key=lambda m: (-(m["date"] or 0), m["session"], m["voice"]))

    def _named_voice(self, person_id: str, session_id: str, voice: int) -> tuple[dict, object]:
        """The person, and the session in which a voice is named as them (``named_as``):
        NotKnown for no such person, NotFound for no such session or a voice not named so."""
        person = self.people.get(person_id)
        entry = self.library.require(session_id)
        found = entry.who(own=True).get(voice)
        if found is None or self.named_as(found, person) is None:
            raise NotFound(f"no voice of that meeting is named as {person['name']}")
        return person, entry

    def voice_clip_in(self, person_id: str, session_id: str, voice: int) -> bytes:
        """The speech remembering a voice named as a person in a meeting would keep of it
        (``remember_voice``: its own longest stretches, up to people.MAX_SECONDS, from the
        recording it speaks most in), cut now as a clip (``clip_of``) for listening to before it
        is kept: nothing of it is kept. NotKnown, or NotFound (``_named_voice``, and where it has
        no speech with its audio here)."""
        _, entry = self._named_voice(person_id, session_id, voice)
        source = self.remembered_from(entry, voice)
        with self._cutting:
            speech = people.voice_speech(self.samples_of(entry, source[0]), source[1], voice)[0] if source is not None else np.zeros(0, np.float32)
        if not len(speech):
            raise NotFound("this voice has no speech of its own with its audio here")
        return self.clip_of(speech)

    def keep_voice(self, person_id: str, session_id: str, voice: int, replace: str | None = None) -> dict:
        """Keeps a voice named as a person of the voice library in a meeting (``_named_voice``)
        as theirs, as Settings' Keep this too does: remembered for them (``remember_voice``),
        and what follows as when a voice is named and remembered (``recognition_changed``, the
        meeting's voices matched again with it, its pictures seen to). With ``replace``, one of
        their prints or samples (of another meeting), as Keep this instead: that one is deleted
        afterwards, with its speech, and what follows that (``voice_taken_from``). In that order,
        so that a failure leaves what was kept: one that fails to be remembered deletes nothing.
        Once it is remembered, a failure in what follows is logged and the one it replaces is
        deleted all the same, as asked. Returns the person."""
        person, entry = self._named_voice(person_id, session_id, voice)
        if replace is not None:
            if self.people.way_of(person_id, entry=replace) is None:
                raise people.NotKnown("no such print")
            if any(x.get("id") == replace and x.get("session") == session_id for kind in ("prints", "samples") for x in person.get(kind) or []):
                raise BadInput("that one is of this meeting: keeping this voice takes its place already")
        before = self.recognized(person_id)
        self.remember_voice(session_id, voice, person["name"], person=person_id)
        try:
            self.recognition_changed(person_id, before, but=session_id)
            for rec in self.library.require(session_id).session.get("recordings", []):
                if fmt.speaker_turns(rec):  # (other voices of it may be the same person: matched again with it)
                    self.jobs.submit(session_id, rec["id"], VOICES, kind=VOICES)
            self.queue_pictures(session_id)
        except Exception:  # noqa: BLE001 - it is kept: what was asked for is done all the same
            log.exception("What follows keeping a voice of session %s as a person's couldn't all be done", session_id)
        if replace is not None:
            way = self.people.way_of(person_id, entry=replace)
            self.people.delete_print(person_id, replace)
            self.voice_taken_from(person_id, way)
        return self.people.get(person_id)

    def recognized(self, person_id: str) -> bool:
        """Whether a person of the voice library is recognized in other recordings now
        (people.People.standing). NotKnown if there is no such person."""
        self.people.get(person_id)
        return self.people.standing(self.embedder)[person_id]["recognized"]

    def recognition_changed(self, person_id: str, before: bool, but: str | None = None) -> None:
        """A person's prints or samples have changed, and ``before`` says whether they were
        recognized until then. Now recognized, the sessions their samples came from are matched
        again (``match_where_sampled``; ``but``, the caller's own, it sees to); no longer
        recognized, the names their voice gave in the sessions go (``forget_matches_of``)."""
        now = self.recognized(person_id)
        if now and not before:
            self.match_where_sampled(person_id, but=but)
        elif before and not now:
            self.forget_matches_of(person_id)

    def voice_taken_from(self, person_id: str, way: tuple[str, str] | None = None) -> None:
        """Some of a person's prints or samples were deleted: one, or a way their voice is known
        (a profile), of the way ``way`` (its id and band: People.way_of). What matching found of
        them against that way was found with what is gone, and a voice it named may be named by
        nothing that is left, so it goes from every session as when they are no longer recognized
        (``forget_matches_of``). Where they still are, the recordings it went from are matched
        again, by what is left of their voice, and until then what matching found there of
        anybody else only suggests (``_drop_matches_of``, ``hold``): it was set beside a voice of
        theirs that is no longer as it was, and with theirs gone from it, somebody too close to
        them to be named would be named. Where they are recognized no longer, every match of
        theirs goes, and the rest stands, as a match made without them would."""
        still = self.recognized(person_id)
        changed = self._drop_matches_of(person_id, way=way if still else None, hold=still)
        if still:
            for session_id, rec_id in changed:
                self.queue_voices(session_id, rec_id)

    def forget_matches_of(self, person_id: str) -> int:
        """Drops what matching found of a person from every session's evidence, as deleting them
        does (Library.forget_person), while they stay in the voice library: the names their voice
        gave go, a name a person gave stays, and their voice names nobody until they are
        recognized again. Their pictures are seen to again where that changed a name. Returns
        how many sessions changed."""
        return len({session_id for session_id, _ in self._drop_matches_of(person_id)})

    def _drop_matches_of(self, person_id: str, way: tuple[str, str] | None = None, hold: bool = False) -> list[tuple[str, str]]:
        """``forget_matches_of``'s work: the (session, recording) pairs whose evidence changed.
        With ``way`` (a way's id and band), only the matches made against that way go: those that
        say so (``profile``), and of those kept before matches said which, those against its band
        (``against``) or that say none. ``hold``: the voices of a recording that changed keep what
        matching found of the others, as suggestions only, until it is matched again (``"again"``,
        and no ``pieces``, which a version from before ``again`` reads the same way:
        naming.voiceprint_claims)."""

        def theirs(m) -> bool:
            if not (isinstance(m, dict) and m.get("person") == person_id):
                return False
            if way is None:
                return True
            return m["profile"] == way[0] if "profile" in m else m.get("against") in (way[1], None)

        out: list[tuple[str, str]] = []
        for entry in self.library.entries():
            changed = False
            for rec_id, sources in naming.section(entry.sidecar)["evidence"].items():
                found = sources.get(naming.VOICEPRINT)
                voices = found.get("voices") if isinstance(found, dict) else None
                if not isinstance(voices, dict) or not any(isinstance(v, dict) and isinstance(v.get("matches"), list)
                                                           and any(theirs(m) for m in v["matches"]) for v in voices.values()):
                    continue
                found = copy.deepcopy(found)
                looked = found.pop("turns", None)
                for v in found["voices"].values():
                    if isinstance(v, dict) and isinstance(v.get("matches"), list):
                        v["matches"] = [m for m in v["matches"] if not theirs(m)]
                        for m in v["matches"] if hold else ():
                            if isinstance(m, dict):
                                m.pop("pieces", None)
                if hold:
                    found["again"] = True
                self.library.set_evidence(entry.id, rec_id, naming.VOICEPRINT, found, turns=looked)
                out.append((entry.id, rec_id))
                changed = True
            if changed:
                self.queue_pictures(entry.id)
        return out

    def match_where_sampled(self, person_id: str, but: str | None = None) -> list[dict]:
        """Queues matching again in the sessions a person's samples of this model came from (but
        ``but``, which the caller sees to): done when their samples have just come to enough for
        them to be recognized. They were named there by hand already; their other voices there
        can now be recognized. No other session is matched again. Returns the jobs."""
        try:
            sessions = self.people.sampled_in(person_id, self.embedder) - {but}
        except people.NotKnown:
            return []
        jobs = []
        for session_id in sorted(sessions):
            entry = self.library.get(session_id)
            for rec in entry.session.get("recordings", []) if entry is not None else []:
                jobs += self.queue_voices(session_id, rec["id"])
        return jobs

    # -- the slides (slides.py, slidetext.py) ------------------------------------------------

    def queue_slides(self, session_id: str, again: bool = False, rec_id: str | None = None) -> list[dict]:
        """Queues the finding of the slides in every recording of a session (with ``rec_id``, in
        that one only) that has a picture kept (or the pictures a stream sent, of which a copy
        is made first) and whose slides haven't been looked for (``again``: or have, and are then
        found afresh). An imported video's are looked for without asking, and so are those of a
        meeting recorded from a browser; the recordings that were in the library before are
        looked at when asked."""
        entry = self.library.get(session_id)
        if entry is None:
            return []
        return [self.jobs.submit(session_id, rec["id"], SLIDES, kind=SLIDES) for rec in entry.session.get("recordings", [])
                if (rec_id is None or rec["id"] == rec_id) and self._has_picture(entry, rec["id"])
                and (again or entry.slides(rec["id"]) is None)]

    def find_slides(self, job: dict, progress, cancelled) -> dict:
        """Finds the slides shown in a recording's kept picture (``finder``, slides.find), cuts
        out a picture of each (screenread.crop), reads the words on each that isn't a slide
        shown again (``read_slide``, slidetext.read), and keeps them all in place of any found
        before (Library.set_slides). Until then the new pictures are files nothing refers to:
        a job that is cancelled or fails deletes them and leaves the slides found before as
        they were. Where the words can't be read (the reader's models won't load), the slides
        are kept without them, and the job says so.

        A recording that starts meanwhile has the machine, as for the recap: its live text waits
        while a job runs, so the job stops where it is, keeps nothing of what it did, and is
        queued again (the queue starts no job of its owner's while their recording is streaming
        in). For somebody else's recording it starts again at once beside it, apart, as the same
        job (``_make_way``); then it stops only for its owner's."""

        def stop() -> bool:
            return cancelled() or self._recording_stops()

        try:
            return self._find_slides(job, progress, stop)
        except Exception as e:
            if type(e).__name__ != "Cancelled" or cancelled() or not self._recording_stops():
                raise
        self._make_way()
        self.jobs.submit(job["sessionId"], job["recordingId"], SLIDES, kind=SLIDES)
        return {"device": "cpu", "info": "Put off while a recording is being made: it is queued again."}

    def _find_slides(self, job: dict, progress, cancelled) -> dict:
        from PIL import Image

        entry, rec = self._recording(job)
        entry, path, made = self.picture_of(entry, rec, progress, cancelled, share=0.2)
        finding, cutting = 0.75, 0.8  # where each step's share of the progress ends; the reading has the rest

        progress(made, "Finding the slides")
        try:
            found = (self.finder or slides.find)(path, entry.screen_info(rec["id"]) or {}, cancelled=cancelled,
                                                 progress=lambda f, phase=None: progress(made + (finding - made) * f, phase))
        except Exception as e:
            if type(e).__name__ == "Cancelled":
                raise
            log.warning("The slides of %s/%s couldn't be looked for: %s", entry.folder.name, rec["file"], e)
            raise RuntimeError(_UNREADABLE.format(_first_line(e))) from e
        found = found if isinstance(found, dict) else {}
        shown = self._slides_shown(found)
        folder = entry.folder / SLIDES_DIR
        number = Path(rec["file"]).stem.rsplit("-", 1)[-1]
        batch = secrets.token_hex(4)
        made_files: list[Path] = []
        try:
            if shown:
                folder.mkdir(exist_ok=True)  # (not its parents: a session deleted meanwhile isn't made again)
            items: list[dict] = []
            kept: dict[int, dict] = {}  # the finder's numbering -> the slide kept for it
            for k, slide in enumerate(shown):
                if cancelled():
                    raise screen.Cancelled()
                progress(finding + (cutting - finding) * k / len(shown), "Finding the slides")
                try:
                    picture = screenread.crop(path, slide["shot"], slide["box"], quality=88)
                except Exception as e:  # noqa: BLE001 - said as the finder's failure is
                    raise RuntimeError(_UNREADABLE.format(_first_line(e))) from e
                if picture is None:
                    continue  # past the end of the copy, or a box too small to be a slide
                name = f"slide-{number}-{batch}-{k}.jpg"
                (folder / name).write_bytes(picture)
                made_files.append(folder / name)
                with Image.open(io.BytesIO(picture)) as image:
                    width, height = image.size
                sid, n = str(slide["t"]), 1
                while any(item["id"] == sid for item in items):
                    sid, n = f"{slide['t']}-{n}", n + 1
                # Shown again: the first showing's, where the finder pointed at one that was itself shown again.
                first = kept.get(slide["again"]) if slide["again"] is not None else None
                kept[slide["n"]] = item = {"id": sid, "t": slide["t"], "end": slide["end"], "shot": slide["shot"], "box": slide["box"],
                                           "file": name, "width": width, "height": height,
                                           "again": (first["again"] or first["id"]) if first else None, "text": ""}
                items.append(item)
            if shown and not items:
                # Slides were found, and not one of them could be cut out of the copy: it can't be
                # read where the finder saw them. What was found before stays.
                raise RuntimeError("The pictures of the slides couldn't be cut out of the kept copy of this recording's picture. "
                                   "The slides found before, if any, are as they were.")
            failed = self._read_slides(items, folder, lambda f: progress(cutting + (1 - cutting) * f, "Reading the slides"), cancelled)
            if cancelled():
                raise screen.Cancelled()
            self.library.set_slides(entry.id, rec["id"], {
                "at": found.get("at") if isinstance(found.get("at"), int) else fmt.now_ms(), "method": str(found.get("method") or ""),
                "frames": found.get("frames"), "stepMs": found.get("stepMs"), "reader": None if failed or not items else self.reader.name,
                "textError": failed, "items": items})
        except BaseException:
            for made_file in made_files:
                made_file.unlink(missing_ok=True)
            raise
        if not items:
            return {"device": "cpu", "info": "No slides were found in the picture."}
        repeats = sum(1 for item in items if item["again"] is not None)
        said = f"{len(items)} slides found" + (f", {repeats} of them shown again." if repeats else ".")
        if failed:
            return {"device": "cpu", "info": f"{said} Their words couldn't be read: {failed}"}
        worded = sum(1 for item in items if item["again"] is None and item["text"])
        return {"device": "cpu", "info": f"{said} Words were read on {worded} of {len(items) - repeats}."}

    @staticmethod
    def _slides_shown(found: dict) -> list[dict]:
        """The slides a finder found (slides.find) that are well formed, each with its number in
        the finder's list (``n``), whole milliseconds, its box or None (the whole picture), and
        ``again`` the number of an earlier one or None."""
        def count(value):
            return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= fmt.MAX_MS else None

        shown = []
        listed = found.get("slides")
        for k, slide in enumerate(listed if isinstance(listed, list) else []):
            if not isinstance(slide, dict) or count(slide.get("t")) is None:
                continue
            t = slide["t"]
            end = count(slide.get("end"))
            shot = count(slide.get("shot"))
            box = slide.get("box")
            box = [int(v) for v in box] if (isinstance(box, (list, tuple)) and len(box) == 4 and all(count(v) is not None for v in box)
                                            and box[2] > box[0] and box[3] > box[1]) else None
            again = slide.get("again")
            shown.append({"n": k, "t": t, "end": max(end if end is not None else t, t), "shot": shot if shot is not None else t, "box": box,
                          "again": again if count(again) is not None and again < k else None})
        return shown

    def _read_slides(self, items: list[dict], folder: Path, progress, cancelled) -> str | None:
        """Reads the words on each slide that isn't one shown again, and gives those shown again
        the words of the first showing. Stops at the first slide that can't be read: what went
        wrong (the reader's models wouldn't load, say), or None if nothing did."""
        from PIL import Image

        read = self.read_slide or slidetext.read
        # (Looked up when the job runs: a check may put a stand-in in place of either.)
        firsts = [item for item in items if item["again"] is None]
        failed = None
        for n, item in enumerate(firsts):
            if cancelled():
                raise screen.Cancelled()
            progress(n / len(firsts))
            with Image.open(folder / item["file"]) as image:
                picture = np.asarray(image.convert("RGB"))
            try:
                text = read(picture, self.reader)
            except Exception as e:  # noqa: BLE001 - the slides are kept without their words
                log.warning("The words on the slides of %s couldn't be read: %s", folder.parent.name, e)
                failed = _first_line(e)
                break
            lines = [line.strip() for line in str(text or "").splitlines()]
            item["text"] = "\n".join(line for line in lines if line)[:SLIDE_TEXT_CHARS]
        by_id = {item["id"]: item for item in firsts}
        for item in items:
            if item["again"] is not None:
                item["text"] = by_id[item["again"]]["text"]
        return failed

    # -- the recap (recap.py) ----------------------------------------------------------------

    def cannot_recap(self, entry) -> str | None:
        """Why a session's recap can't be written; None if it can."""
        if not self.summaries.ready:
            return f"{MODEL_NAME} isn't set up on this computer (Settings › Summaries)."
        if recap.too_little(entry.session, recap.unfinished(entry.sidecar)):
            return "This session has too little transcript to summarize."
        return None

    def queue_recap(self, session_id: str, again: bool = False) -> list[dict]:
        """Queues the writing of a session's recap: if it can be written and, unless ``again``
        (somebody asked), if that happens by itself (a setting) and the session has none, or
        one made from another transcript or other speakers. The job waits for every other
        job, so it reads what the transcriptions and the telling apart of voices leave."""
        entry = self.library.get(session_id)
        if entry is None or self.cannot_recap(entry) is not None:
            return []
        kept = recap.clean(entry.sidecar.get("recap"))
        if not again and (not self.config.auto_recap or (kept is not None and kept["basis"] == recap.basis(entry.session, recap.unfinished(entry.sidecar)))):
            return []
        return [self.jobs.submit(session_id, "", MODEL_ID, kind=RECAP)]

    def write_recap(self, job: dict, progress, cancelled) -> dict:
        """Has the summary model read a session's transcript and keeps the recap it writes,
        checked against the transcript (recap.py)."""
        entry = self.library.get(job["sessionId"])
        if entry is None:
            raise RuntimeError("The session no longer exists")
        why = self.cannot_recap(entry)
        if why is not None:
            raise RuntimeError(why)
        skip = recap.unfinished(entry.sidecar)

        def stop() -> bool:
            # A recording that starts meanwhile has the machine for its live text (the queue
            # starts no job of its owner's while it streams in): this stops between two replies
            # and is queued again. Beside somebody else's recording (apart), only its owner's stops it.
            return cancelled() or self._recording_stops()

        try:
            if stop():
                raise recap.Cancelled()
            progress(0.0, f"Loading {MODEL_NAME}")
            if self._apart:
                # The registry's loaded model is the live text's, and stays: the summary model
                # goes on another GPU with room for it, or this waits (Summaries.start's ``beside``).
                try:
                    self.summaries.start(fast=True, cancelled=cancelled, beside=self._live_place())
                except NoRoom as e:
                    raise PutOff(str(e), seconds=APART_RETRY_S) from None
            else:
                # The summary model and a speech model together nearly fill a 24 GB GPU: this one has it now.
                self.registry.unload()
                # The model is loaded before anything is asked of it, and refused if it then writes too
                # slowly to be of use (it isn't all on the GPU): reading a meeting with it would take
                # hours and look as if nothing were happening.
                # A cancel ends the loading, or a reply, there and then: neither is waited for.
                if self.summaries.wait_for_room:
                    # Where the server waits for room (gpus.py), the job is put off until a GPU has
                    # room for the model, saying so; a recording that starts meanwhile ends the wait
                    # (``stop``), and the job makes way, as between two replies.
                    self._until_room(job, MODEL_NAME, NEEDS_MIB, lambda wait: self.summaries.start(fast=True, cancelled=cancelled, room=wait),
                                     progress, stop, f"Loading {MODEL_NAME}", cancel=recap.Cancelled)
                else:
                    self.summaries.start(fast=True, cancelled=cancelled)
            started = time.monotonic()
            # (Where it has to start again part of the way through, it looks for room once.)
            room = gpus.RoomWait(MODEL_NAME, NEEDS_MIB) if self.summaries.wait_for_room else None
            found = recap.make(entry.session, lambda prompt, most, schema: self.summaries.reply_json(prompt, most, schema, cancelled=cancelled, room=room),
                               skip, progress, stop)
        except gpus.NoRoomYet as e:
            # The summary model stopped part of the way through, and no GPU has room for it now.
            raise PutOff(e.line, seconds=ROOM_RETRY_S, phase=e.line, quiet=True) from None
        except recap.Cancelled:
            if cancelled() or not self._recording_stops():
                raise
            self.summaries.release()
            self._make_way()
            self.jobs.submit(entry.id, "", MODEL_ID, kind=RECAP)
            return {"info": "Put off while a recording is being made: it is queued again."}
        self.library.set_recap(entry.id, recap.stored(found, entry.session, skip, time.monotonic() - started))
        actions = found["actions"]
        possible = sum(1 for item in actions if item["status"] != recap.CHECKED)
        return {"info": f"{len(found['topics'])} topics, {len(found['decisions'])} decisions, {len(actions) - possible} action items"
                        + (f" and {possible} possible ones" if possible else "") + f", {len(found['questions'])} open questions."}

    def recap_info(self, entry, jobs: list[dict]) -> dict:
        """A session's recap for its page (``recap.shown``), with what the page needs to offer
        one: whether the summary model is set up (``available``), whether a recap can be
        written and why not, whether that happens by itself, the job that is writing one,
        what went wrong the last time, and whether the transcript or its speakers have changed
        since this one was made (``stale``)."""
        mine = [job for job in jobs if job.get("kind") == RECAP]
        kept = recap.clean(entry.sidecar.get("recap"))
        why = self.cannot_recap(entry)
        last = mine[-1] if mine else None
        blank = {"title": None, "text": None, "model": None, "at": None, "seconds": None, "parts": None, "stretches": None,
                 "topics": [], "decisions": [], "actions": [], "questions": []}
        return {"available": self.summaries.ready, "possible": why is None, "why": why, "automatic": self.config.auto_recap,
                "job": next((job for job in reversed(mine) if job["status"] in ("queued", "running")), None),
                "error": last["error"] if last and last["status"] == "error" and last["error"] != "Cancelled" else None,
                "stale": kept is not None and kept["basis"] != recap.basis(entry.session, recap.unfinished(entry.sidecar)),
                "modelName": MODEL_NAME if kept is not None else None,
                **(recap.shown(entry.session, kept) if kept is not None else blank)}

    # -- transcription -----------------------------------------------------------------------

    def transcribe(self, job: dict, progress, cancelled) -> dict:
        """Transcribes one recording and stores the result."""
        entry = self.library.get(job["sessionId"])
        if entry is None:
            raise RuntimeError("The session no longer exists")
        rec = entry.recording(job["recordingId"])
        if rec is None:
            raise RuntimeError("The recording no longer exists")
        path = entry.audio_file(rec)
        if path is None:
            raise RuntimeError(f"{rec['file']} hasn't been uploaded yet")
        spec = self.registry.get(job["model"])
        if spec is None:
            raise RuntimeError(f"Unknown model {job['model']}")
        if not self.registry.fetches and not self.registry.there(spec):
            # Queued before it was taken off the models volume, say: it can't be fetched.
            raise RuntimeError(f"{spec.name} isn't on this server, which downloads no model")
        if not self.may_load(spec):
            raise RuntimeError(f"{spec.name} isn't on this server: an admin of the server can put it there")

        info = None
        engine = None
        # The summary model and a speech model together nearly fill a 24 GB GPU: transcribing comes first.
        self.summaries.release()
        # Beside somebody else's recording, the registry's loaded model is its live text's: this
        # job has an engine of its own, away from it, for as long as it runs (``_engine_apart``).
        # On a server people sign in to, the loading phase is shown every time, whether the
        # model is loaded already or not and whether the job runs apart or not: the person
        # would else see that their job loads a model of its own just while somebody records.
        apart, own = self._apart, []
        loading = f"Loading {spec.name}"
        if self.owner or not self.registry.is_loaded(spec.id):
            first_use = spec.repos and models_cache.status(spec.repos) != "ready"
            loading = f"Downloading {spec.name} (first use only)" if first_use else loading
            progress(0.0, loading)
        made_of = None  # what of a two-channel recording the models were given (track_for_models)
        try:
            try:
                if apart:
                    engine = self._engine_apart(spec, cancelled)
                    own.append(engine)
                else:
                    engine = self._registry_engine(job, spec, progress, cancelled, loading)
                with self._glossary(engine), self.file_for_models(entry, rec) as (given, made_of):
                    result = engine.transcribe_file(given, progress, cancelled)
            except PutOff:
                raise
            except Exception as e:
                on_gpu = (engine.device if apart and engine is not None else self.registry.device_for(spec)) == "cuda"
                if not (on_gpu and is_gpu_failure(e)) or cancelled() or spec.gpu_only:
                    raise
                log.warning("GPU failed for job %s (%s); retrying on the CPU", job["id"], e)
                if apart:
                    while own:
                        own.pop().unload()
                else:
                    self.registry.unload()
                try:
                    gpuhold.empty_cache()
                except Exception:
                    pass
                # The same words whether or not it ran apart: they would say that somebody was recording.
                # On a server people sign in to, so does the failure's own text: torch names the GPU
                # ("GPU 1 has ..."), and beside a recording a job has another GPU than usual.
                why = str(e).splitlines()[0]
                if self.owner:
                    why = re.sub(r"\bcuda:\d+", "cuda", re.sub(r"\bGPU \d+\b", "The GPU", why))
                info = f"Ran on the CPU because the GPU failed: {why[:160]}"
                if apart:
                    # On the CPU too, only where the live text isn't: else this is put off.
                    engine = self._engine_apart(spec, cancelled, device="cpu")
                    own.append(engine)
                else:
                    engine = self.registry.engine(spec.id, device="cpu")
                with self._glossary(engine), self.file_for_models(entry, rec) as (given, made_of):
                    result = engine.transcribe_file(given, progress, cancelled)
        finally:
            for each in own:
                each.unload()
        self.registry.touch()
        if result.device == "cuda":
            # Hand the batch buffers back to the driver; other programs may want the GPU too. On a
            # GPU the server holds, the hold takes them at once (gpuhold.empty_cache).
            gpuhold.empty_cache()
        # Finding no speech (quiet or muffled audio) mustn't cost the recording the transcript it
        # has: stored, an empty one would replace the phone's own here and, at its next sync, there.
        kept = not result.segments and bool((self.library.require(entry.id).recording(rec["id"]) or {}).get("transcript"))
        if not kept:
            extra = {}
            if spec.limitations:
                # Kept with the transcript, so what it says stays true of this transcript whatever
                # a later version says about the model.
                extra["limitations"] = list(spec.limitations)
            if result.engine_info:
                extra["engineInfo"] = result.engine_info
            # A model that doesn't tell speakers apart leaves that to the model that does, if it
            # was run on this recording for its turns, or to the screen, where a meeting's was
            # recorded and read: the lines are cut where the speaker changes.
            segments, line_voices, speakers_from = result.segments, result.line_voices, None
            made = self._made_speakers(entry, rec["id"], segments, made_of) if line_voices is None else None
            if made is not None:
                segments, line_voices, speakers_from = made
            self.library.set_transcript(
                entry.id,
                rec["id"],
                segments,
                model=spec.id,
                model_name=spec.name,
                line_voices=line_voices,
                speakers_from=speakers_from,
                **extra,
                audioFile=path.name,
                audioDurationMs=result.duration_ms,
                **({"heard": made_of} if made_of else {}),
                device=result.device,
                timings=result.timings,
                speechSeconds=result.speech_s,
                chunks=result.chunks,
                quality=result.quality,
            )
            if result.turns is not None and line_voices is not None:
                # An engine that hears who speaks when apart from the words it writes (the hybrid's
                # diarizer) keeps those turns where the model that tells voices apart keeps its own;
                # where it heard nobody, none, as its turns alone keep none (``find_speakers``).
                self.library.set_audio_turns(entry.id, rec["id"], self._heard_turns(spec, result, made_of) if result.turns else None)
            # Now find out who is who in it, where there is a way to.
            self.name_voices(entry.id, rec["id"])
        warnings = [w["message"] for w in result.quality.get("warnings", []) if w.get("message")]
        if not result.segments:
            warnings.insert(0, "No speech was found" + (", so the transcript this recording already had was kept." if kept else "."))
        if warnings:
            info = " ".join(([info] if info else []) + warnings)
        return {"device": result.device, "info": info}
