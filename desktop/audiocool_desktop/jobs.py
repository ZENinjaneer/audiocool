"""Jobs: a queue in SQLite (so it survives restarts) and one background worker.

Jobs run one at a time, oldest first, except that a session's recap waits until nothing else
is queued, and finding a recording's slides waits even for that: nothing waits for the slides. A job that was running when the server stopped is queued again on the next start.
Statuses are those of the API: queued, running, done, error (a cancelled job ends as an error
with the message "Cancelled").

Most jobs transcribe a recording with a model. The others work out who is who in one
(``kind``): reading the screen of an imported video, having the model that tells voices apart
find the speaker turns for another model's transcript, and matching the voices against the
voice library. One more kind reads a session's transcript when all that is done and writes its
recap (recap.py): a job of the session, with no recording. Another finds the slides shown in a
recording's kept picture (``slides``). The phone is only ever told about the transcriptions.

On a server that people sign in to (spaces.py), each job is somebody's: ``owner`` is the key of
the space whose session it is ("" on the single-user app, whose jobs are nobody's in
particular). The queue is one for everybody, so that jobs still run one at a time; the owners
take turns in it (``JobQueue._in_order``), so that one person's many jobs don't keep another's
waiting behind all of them, and each person's own come oldest first, their recaps and slides
after their other jobs. With one owner, as on the single-user app, that is the order above.
What one person is shown and may cancel is their own (``JobQueue.scoped``), and a session is
known by its owner and its id together, since two people's sessions may have one id. While a
person's recording streams in, their own jobs wait and everybody else's go on (``held``); the
finished jobs kept are kept for each owner apart, so that one person's work never pushes out
another's records.
"""

from __future__ import annotations

import logging
import secrets
import sqlite3
import threading
import time
import traceback
from pathlib import Path
from typing import Callable, Collection

from .sessionfmt import now_ms

log = logging.getLogger(__name__)

ACTIVE = ("queued", "running")
KEEP_FINISHED = 500
#: What a job does. Reading a screen, matching voices and finding slides have their kind for a
#: model; finding the speaker turns has the model that finds them.
TRANSCRIBE, SCREEN, VOICES, SPEAKERS, RECAP, SLIDES = "transcribe", "screen", "voices", "speakers", "recap", "slides"
KINDS = (TRANSCRIBE, SCREEN, VOICES, SPEAKERS, RECAP, SLIDES)

Runner = Callable[[dict, Callable[[float], None], Callable[[], bool]], dict | None]


class PutOff(Exception):
    """Raised by a job that can't be done just now, for want of something another job or a
    recording has (a GPU with room, say): the job goes back to the queue as it was, the jobs
    after it go on, and it is tried again after ``seconds``. ``phase``, where given, is what the
    job says while it is queued again ("Waiting for room on a GPU: ..."). ``quiet``: the log
    doesn't say so, nor that the job starts again, each time (a job that is put off again and
    again, whose wait is logged as it begins and ends)."""

    def __init__(self, why: str, seconds: float = 5.0, phase: str | None = None, quiet: bool = False):
        super().__init__(why)
        self.seconds, self.phase, self.quiet = seconds, phase, quiet


class JobQueue:
    def __init__(self, db_path: Path, runner: Runner, idle_callback: Callable[[], None] | None = None, idle_every_s: float = 30.0,
                 hold: Callable[[], bool] | None = None, between: Callable[[], None] | None = None,
                 waiting: Callable[[], bool] | None = None, held: Callable[[], Collection[str]] | None = None,
                 parked: Callable[[], Collection[str]] | None = None):
        """``between`` is done on the worker between jobs and when there are none, unless held:
        small work that waits for a session's jobs to be over (App.keep_pictures). ``waiting``
        says whether it has any left, which ``wait_idle`` waits for too. ``held`` names the
        owners whose jobs are not started for now (a job of anybody else's is); ``hold`` holds
        everybody's, and ``between`` with them. ``parked`` names owners among the held whose
        jobs wait for good (the server's own library, on a server people sign in to): nobody
        counts them ahead of their own (``ahead``), and the worker doesn't look for them."""
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.runner = runner
        self.idle_callback = idle_callback
        self.idle_every_s = idle_every_s
        self.between, self.waiting = between, waiting
        #: While this says so, no job is started (one that is running goes on): a recording is
        #: streaming in, and its live text has the machine, as on the phone while it records.
        self.hold = hold
        #: The owners whose jobs wait: those who have a recording streaming in (App), as
        #: ``hold`` for everybody. A job of the single-user app is owner "".
        self.held = held
        self.parked = parked
        self._db = sqlite3.connect(str(self.db_path), check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._progress: dict[str, float] = {}
        self._phase: dict[str, str] = {}  # what a running job is doing, e.g. "Loading the model"
        self._cancel: set[str] = set()
        # Jobs put off quietly (PutOff's ``quiet``): the log doesn't say each time they start again.
        self._quiet: set[str] = set()
        self._running: str | None = None
        self._running_kind: str | None = None  # the kind of the job running now (``running_kind``)
        # The owners' turns (``_in_order``): the order in which each owner's last job started in
        # this process, by a count of starts rather than by the clock, which may be set back.
        self._starts = 0
        self._turns: dict[str, tuple[int, str]] = {}  # owner -> (the count at their last start, that job's id)
        self._put_off: dict[str, float] = {}  # job id -> not to be started again before this (monotonic)
        self._idle = threading.Event()
        self._idle.set()
        self._init_db()

    def _init_db(self) -> None:
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS jobs (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT UNIQUE NOT NULL,
                    session_id TEXT NOT NULL,
                    recording_id TEXT NOT NULL,
                    model TEXT NOT NULL,
                    status TEXT NOT NULL,
                    progress REAL NOT NULL DEFAULT 0,
                    error TEXT,
                    device TEXT,
                    info TEXT,
                    created_at INTEGER NOT NULL,
                    started_at INTEGER,
                    finished_at INTEGER
                )"""
            )
            self._db.execute("CREATE INDEX IF NOT EXISTS jobs_session ON jobs(session_id)")
            # Queues made before there were other kinds of job hold transcriptions only, and those
            # made before there were owners, the single-user app's jobs.
            columns = {row["name"] for row in self._db.execute("PRAGMA table_info(jobs)")}
            if "kind" not in columns:
                self._db.execute(f"ALTER TABLE jobs ADD COLUMN kind TEXT NOT NULL DEFAULT '{TRANSCRIBE}'")
            if "owner" not in columns:
                self._db.execute("ALTER TABLE jobs ADD COLUMN owner TEXT NOT NULL DEFAULT ''")
            # Whatever was running when the server stopped starts over.
            n = self._db.execute(
                "UPDATE jobs SET status='queued', progress=0, started_at=NULL WHERE status='running'"
            ).rowcount
            if n:
                log.info("Re-queued %d job(s) interrupted by a restart", n)

    # -- rows -------------------------------------------------------------------------------

    def _row(self, r: sqlite3.Row) -> dict:
        progress = self._progress.get(r["id"], r["progress"]) if r["status"] == "running" else r["progress"]
        # A job of somebody's space says whose; the single-user app's look as they always did.
        owner = {"owner": r["owner"]} if r["owner"] else {}
        return {
            "id": r["id"],
            "sessionId": r["session_id"],
            "recordingId": r["recording_id"],
            "kind": r["kind"],
            "model": r["model"],
            "status": r["status"],
            "progress": round(float(progress), 4),
            "error": r["error"],
            "device": r["device"],
            "info": r["info"],
            # (A job that was put off saying what it waits for says so while it is queued again.)
            "phase": self._phase.get(r["id"]) if r["status"] in ("running", "queued") else None,
            "createdAt": r["created_at"],
            "startedAt": r["started_at"],
            "finishedAt": r["finished_at"],
            **owner,
        }

    # ``owner`` in what follows: that space's jobs only (None: anybody's, as on the single-user app).

    def get(self, job_id: str, owner: str | None = None) -> dict | None:
        with self._lock:
            r = self._db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            return self._row(r) if r and (owner is None or r["owner"] == owner) else None

    def for_session(self, session_id: str, owner: str | None = None) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM jobs WHERE session_id=? ORDER BY seq", (session_id,)).fetchall()
            return [self._row(r) for r in rows if owner is None or r["owner"] == owner]

    def all(self, limit: int = 300, owner: str | None = None) -> list[dict]:
        """Active jobs first (in run order), then the most recent finished ones."""
        mine, args = _owned(owner)
        with self._lock:
            active = self._db.execute(
                f"SELECT * FROM jobs WHERE status IN ('queued','running'){mine} ORDER BY (status='running') DESC, seq", args
            ).fetchall()
            done = self._db.execute(
                f"SELECT * FROM jobs WHERE status NOT IN ('queued','running'){mine} ORDER BY finished_at DESC, seq DESC LIMIT ?",
                (*args, limit),
            ).fetchall()
            return [self._row(r) for r in active] + [self._row(r) for r in done]

    @property
    def busy(self) -> bool:
        """Whether a job is running at this moment."""
        return self._running is not None

    @property
    def running_kind(self) -> str | None:
        """The kind of the job running at this moment (None while none is)."""
        return self._running_kind if self._running is not None else None

    def active_count(self, owner: str | None = None) -> int:
        mine, args = _owned(owner)
        with self._lock:
            return self._db.execute(f"SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running'){mine}", args).fetchone()[0]

    def scoped(self, owner: str) -> OwnJobs:
        """The queue as one space sees it (``OwnJobs``)."""
        return OwnJobs(self, owner)

    # -- changes ----------------------------------------------------------------------------

    def submit(self, session_id: str, recording_id: str, model: str, kind: str = TRANSCRIBE, owner: str = "") -> dict:
        """Queues a job, or returns the identical one already queued. One that is running is
        the identical one only for a transcription: the other kinds look at what the recording
        holds when they start, which may have changed since. ``owner`` is the space the
        session is in; only a job of the same owner is ever the identical one."""
        if kind not in KINDS:
            raise ValueError(f"unknown kind of job {kind!r}")
        with self._lock:
            r = self._db.execute(
                "SELECT * FROM jobs WHERE session_id=? AND recording_id=? AND model=? AND kind=? AND owner=? AND status IN ('queued','running') ORDER BY seq DESC LIMIT 1"
                if kind != TRANSCRIBE else
                "SELECT * FROM jobs WHERE session_id=? AND recording_id=? AND model=? AND kind=? AND owner=? AND status IN ('queued','running') ORDER BY seq LIMIT 1",
                (session_id, recording_id, model, kind, owner),
            ).fetchone()
            if r is not None and (kind == TRANSCRIBE or r["status"] == "queued"):
                return self._row(r)
            job_id = secrets.token_hex(6)
            self._db.execute(
                "INSERT INTO jobs (id, session_id, recording_id, model, kind, owner, status, progress, created_at) VALUES (?,?,?,?,?,?, 'queued', 0, ?)",
                (job_id, session_id, recording_id, model, kind, owner, now_ms()),
            )
            self._prune()
        self._wake.set()
        return self.get(job_id)

    def cancel(self, job_id: str, owner: str | None = None) -> bool:
        with self._lock:
            job = self.get(job_id, owner)
            if job is None or job["status"] not in ACTIVE:
                return False
            if job["status"] == "queued":
                self._finish(job_id, "error", "Cancelled")
            else:
                self._cancel.add(job_id)
            return True

    def forget_session(self, session_id: str, owner: str | None = None) -> None:
        mine, args = _owned(owner)
        with self._lock:
            for job in self.for_session(session_id, owner):
                if job["status"] == "running":
                    self._cancel.add(job["id"])
            self._db.execute(f"DELETE FROM jobs WHERE session_id=? AND status != 'running'{mine}", (session_id, *args))

    def move_session(self, session_id: str, owner: str, to: str) -> int:
        """A session moved from the space ``owner`` to the space ``to`` (spaces.py) takes its
        finished jobs with it, as ``to``'s: the page there says what was done to it and its last
        error. One queued or running of ``owner``'s for it (asked for between the move's look and
        the move) is cancelled: the session is no longer where it would run. How many moved."""
        with self._lock:
            for job in self.for_session(session_id, owner):
                if job["status"] in ACTIVE:
                    self.cancel(job["id"], owner)
            return self._db.execute("UPDATE jobs SET owner=? WHERE session_id=? AND owner=? AND status NOT IN ('queued','running')",
                                    (to, session_id, owner)).rowcount

    def _finish(self, job_id: str, status: str, error: str | None, device: str | None = None, info: str | None = None) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE jobs SET status=?, error=?, progress=?, finished_at=?, device=COALESCE(?, device), info=COALESCE(?, info) WHERE id=?",
                (status, error, 1.0 if status == "done" else self._progress.get(job_id, 0.0), now_ms(), device, info, job_id),
            )
            self._progress.pop(job_id, None)
            self._phase.pop(job_id, None)
            self._cancel.discard(job_id)
            self._quiet.discard(job_id)

    def _prune(self) -> None:
        """Keeps the last KEEP_FINISHED finished jobs of each owner: one person's work doesn't
        push another's records out (what a session's last error was, what the phone is told)."""
        self._db.execute(
            "DELETE FROM jobs WHERE seq IN (SELECT seq FROM (SELECT seq, ROW_NUMBER() OVER (PARTITION BY owner ORDER BY seq DESC) AS n "
            "FROM jobs WHERE status NOT IN ('queued','running')) WHERE n > ?)",
            (KEEP_FINISHED,),
        )

    # -- worker -----------------------------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="transcription-worker", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        """Stops the worker; a job it interrupts is queued again for the next start."""
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout)
            self._thread = None

    def close(self) -> None:
        self.stop()
        with self._lock:
            self._db.close()

    def wait_idle(self, timeout: float = 30.0) -> bool:
        """For tests: waits until nothing is queued or running."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.active_count() == 0 and self._idle.is_set() and not (self.waiting is not None and self.waiting()):
                return True
            time.sleep(0.02)
        return False

    def active_for(self, session_id: str, kinds: tuple[str, ...] | None = None, owner: str | None = None) -> bool:
        """Whether a session has a job queued or running (of one of ``kinds``, if given)."""
        with self._lock:
            rows = self._db.execute("SELECT kind, owner FROM jobs WHERE session_id=? AND status IN ('queued','running')", (session_id,)).fetchall()
        return any((kinds is None or r["kind"] in kinds) and (owner is None or r["owner"] == owner) for r in rows)

    def nudge(self) -> None:
        """Has the worker look for work now (``between``'s, say)."""
        self._wake.set()

    def ready(self) -> bool:
        """Whether a queued job could start now (its owner's aren't held, nor is it put off), as
        the worker's next look would find it: what work between jobs that can wait gives way to."""
        held, now = self._held(), time.monotonic()
        with self._lock:
            return any(not self._waits(r, held, now) for r in self._db.execute("SELECT id, owner FROM jobs WHERE status='queued'").fetchall())

    def retry_put_off(self) -> None:
        """Has the jobs that were put off (PutOff) tried again now: what they waited for may be
        free (a recording has ended, say)."""
        with self._lock:
            self._put_off.clear()
        self._wake.set()

    def _in_order(self) -> list[sqlite3.Row]:
        """The queued jobs in the order they are to run.

        Each owner's own, oldest first, except that a recap is made from what the other jobs
        leave, and with a model of its own: it runs when no other job of its owner's is waiting,
        its session's or another's. The slides change nothing the others read, and take a while
        on the processor: they come after all of that owner's others.

        The owners take turns: first the one whose last job started longest ago (or never),
        then the next, one job each, and round again. A job that starts puts its owner at the
        back, so this is the order the worker takes them in as things stand. So somebody who
        queues one job after another person's thirty waits for one of them, not thirty, and a
        recap waits for its own owner's jobs, not for somebody else's that keep coming."""
        rows = self._db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY (kind=?), (kind=?), seq", (SLIDES, RECAP)).fetchall()
        theirs: dict[str, list[sqlite3.Row]] = {}
        for r in rows:
            theirs.setdefault(r["owner"], []).append(r)
        if len(theirs) < 2:
            return rows
        # Who started last goes last: by the count of starts for those who have started a job
        # since the server started, and before them by the clock for the others, so that a
        # clock set back (or forward) doesn't put one person behind everybody else for as long
        # as it is out.
        last = {r[0]: (0, r[1] or 0) for r in self._db.execute("SELECT owner, MAX(started_at) FROM jobs WHERE started_at IS NOT NULL GROUP BY owner")}
        last.update({owner: (1, count) for owner, (count, _) in self._turns.items()})
        turns = sorted(theirs, key=lambda owner: (last.get(owner, (0, 0)), min(r["seq"] for r in theirs[owner])))
        out = []
        for n in range(max(len(jobs) for jobs in theirs.values())):
            out += [theirs[owner][n] for owner in turns if n < len(theirs[owner])]
        return out

    def _waits(self, row: sqlite3.Row, held: Collection[str], now: float) -> bool:
        """Whether a queued job isn't to start now: its owner's are held, or it was put off."""
        return row["owner"] in held or self._put_off.get(row["id"], 0.0) > now

    def _held(self) -> Collection[str]:
        return self.held() if self.held is not None else ()

    def _parked(self) -> Collection[str]:
        return self.parked() if self.parked is not None else ()

    def ahead(self, owner: str) -> dict[str, int]:
        """For each of ``owner``'s queued jobs, how many jobs of anybody's are to be done before
        it as things stand: the one running, and those that come before it in the queue
        (``_in_order``). A job that waits for now (its owner is recording, or it was put off)
        counts as well, as it runs before this one as soon as it may: so the number changes
        when jobs are added before this one or are done, and not when somebody else starts or
        stops recording. Jobs that wait for good (``parked``) don't count. A number, and
        nothing of whose they are."""
        parked = self._parked()
        with self._lock:
            count = 1 if self._running is not None else 0
            out = {}
            for r in self._in_order():
                if r["owner"] == owner:
                    out[r["id"]] = count
                if r["owner"] not in parked:
                    count += 1
            return out

    def _next(self) -> dict | None:
        held, now = self._held(), time.monotonic()
        with self._lock:
            self._put_off = {job_id: until for job_id, until in self._put_off.items() if until > now}
            r = next((r for r in self._in_order() if not self._waits(r, held, now)), None)
            if r is None:
                return None
            self._put_off.pop(r["id"], None)
            self._db.execute("UPDATE jobs SET status='running', progress=0, started_at=?, error=NULL WHERE id=?", (now_ms(), r["id"]))
            self._starts += 1
            self._turns[r["owner"]] = (self._starts, r["id"])
            self._running, self._running_kind = r["id"], r["kind"]
            self._progress[r["id"]] = 0.0
            self._idle.clear()
            return self.get(r["id"])

    def _loop(self) -> None:
        last_idle_check = time.monotonic()
        while not self._stop.is_set():
            held = self.hold is not None and self.hold()
            # (Held owners' jobs are looked for again soon; those parked for good aren't.)
            waiting = bool(self._put_off) or bool(set(self._held()) - set(self._parked()))
            if not held and self.between is not None:
                try:
                    self.between()
                except Exception:  # noqa: BLE001 - the queue goes on
                    log.exception("Work between jobs failed")
            job = None if held else self._next()
            if job is None:
                self._idle.set()
                self._wake.wait(timeout=0.25 if held or waiting else 5.0)  # held: look again soon, a job may be waiting
                self._wake.clear()
                if self.idle_callback and time.monotonic() - last_idle_check > self.idle_every_s:
                    last_idle_check = time.monotonic()
                    try:
                        self.idle_callback()
                    except Exception:
                        log.exception("Idle callback failed")
                continue
            self._run(job)

    def _run(self, job: dict) -> None:
        job_id = job["id"]
        last_write = [0.0]

        def progress(fraction: float, phase: str | None = None) -> None:
            fraction = min(max(float(fraction), 0.0), 1.0)
            self._progress[job_id] = fraction
            if phase:
                self._phase[job_id] = phase
            now = time.monotonic()
            if now - last_write[0] > 2.0:
                last_write[0] = now
                with self._lock:
                    self._db.execute("UPDATE jobs SET progress=? WHERE id=?", (fraction, job_id))

        def cancelled() -> bool:
            return job_id in self._cancel or self._stop.is_set()

        log.log(logging.DEBUG if job_id in self._quiet else logging.INFO, "Job %s (%s): %s/%s with %s", job_id, job["kind"], job["sessionId"],
                job["recordingId"], job["model"])
        t0 = time.monotonic()
        try:
            outcome = self.runner(job, progress, cancelled) or {}
        except PutOff as e:
            # Not now: back in the queue as it was, after the jobs that can go on meanwhile.
            log.log(logging.DEBUG if e.quiet else logging.INFO, "Job %s put off for %.0f s: %s", job_id, e.seconds, e)
            with self._lock:
                self._db.execute("UPDATE jobs SET status='queued', progress=0, started_at=NULL WHERE id=? AND status='running'", (job_id,))
                self._progress.pop(job_id, None)
                if e.phase:
                    self._phase[job_id] = e.phase
                else:
                    self._phase.pop(job_id, None)
                if e.quiet:
                    self._quiet.add(job_id)
                else:
                    self._quiet.discard(job_id)
                # Its start doesn't count for its owner's turn, as its started_at doesn't.
                if self._turns.get(job.get("owner", ""), (0, None))[1] == job_id:
                    del self._turns[job.get("owner", "")]
                if job_id in self._cancel:
                    self._finish(job_id, "error", "Cancelled")
                else:
                    self._put_off[job_id] = time.monotonic() + e.seconds
        except Exception as e:  # noqa: BLE001 - any failure ends the job, not the worker
            if self._stop.is_set() and job_id not in self._cancel:
                # Shutting down: leave it to be re-queued on the next start.
                log.info("Job %s interrupted by shutdown", job_id)
                with self._lock:
                    self._db.execute("UPDATE jobs SET status='queued', progress=0, started_at=NULL WHERE id=?", (job_id,))
                    self._progress.pop(job_id, None)
                    self._phase.pop(job_id, None)
            else:
                name = type(e).__name__
                message = "Cancelled" if name == "Cancelled" else (str(e) or name)
                if name != "Cancelled":
                    log.error("Job %s failed: %s\n%s", job_id, message, traceback.format_exc())
                self._finish(job_id, "error", message)
        else:
            log.info("Job %s done in %.1f s", job_id, time.monotonic() - t0)
            self._finish(job_id, "done", None, device=outcome.get("device"), info=outcome.get("info"))
        finally:
            self._running, self._running_kind = None, None


def _owned(owner: str | None) -> tuple[str, tuple]:
    """The SQL that keeps a query to one owner's jobs, and its argument (none for None)."""
    return ("", ()) if owner is None else (" AND owner=?", (owner,))


#: What a space is not shown of its own jobs (OwnJobs): where one ran ("cuda" or "cpu") and when
#: it started and finished, and so how fast it went. Beside somebody else's recording a job runs
#: on a model of its own, on the processor where there is no other GPU (App._engine_apart), and
#: so where and how fast it ran would say that somebody was recording. Kept, as None.
UNSHOWN = ("device", "startedAt", "finishedAt")


def _shown(job: dict | None) -> dict | None:
    return None if job is None else {**job, **dict.fromkeys(UNSHOWN)}


class OwnJobs:
    """The queue as one person's space sees it (spaces.py): the calls of ``JobQueue`` that the
    app and the server make, for that space's jobs alone. Another space's job isn't there for
    it: not listed, not counted, not cancelled, its id unknown, and of its own it isn't told
    where or how fast they ran (UNSHOWN). Whether a job is running, and waiting for the queue
    to be idle, are everybody's: there is one worker."""

    def __init__(self, queue: JobQueue, owner: str):
        if not owner:
            raise ValueError("a space's jobs need its key")
        self.queue, self.owner = queue, owner

    @property
    def busy(self) -> bool:
        return self.queue.busy

    def get(self, job_id: str) -> dict | None:
        return _shown(self.queue.get(job_id, self.owner))

    def for_session(self, session_id: str) -> list[dict]:
        return [_shown(j) for j in self.queue.for_session(session_id, self.owner)]

    def all(self, limit: int = 300) -> list[dict]:
        """The space's jobs, each queued one with how many jobs are ahead of it in all
        (``JobQueue.ahead``): the person sees how long theirs may take, not whose are first."""
        with self.queue._lock:  # one moment's view: a job that starts in between isn't left without its number
            jobs = self.queue.all(limit, self.owner)
            ahead = self.queue.ahead(self.owner) if any(j["status"] == "queued" for j in jobs) else {}
        return [_shown({**j, "ahead": ahead[j["id"]]} if j["id"] in ahead else j) for j in jobs]

    def active_count(self) -> int:
        return self.queue.active_count(self.owner)

    def submit(self, session_id: str, recording_id: str, model: str, kind: str = TRANSCRIBE) -> dict:
        return _shown(self.queue.submit(session_id, recording_id, model, kind, owner=self.owner))

    def cancel(self, job_id: str) -> bool:
        return self.queue.cancel(job_id, self.owner)

    def forget_session(self, session_id: str) -> None:
        self.queue.forget_session(session_id, self.owner)

    def move_session(self, session_id: str, to: str) -> int:
        return self.queue.move_session(session_id, self.owner, to)

    def active_for(self, session_id: str, kinds: tuple[str, ...] | None = None) -> bool:
        return self.queue.active_for(session_id, kinds, self.owner)

    def nudge(self) -> None:
        self.queue.nudge()

    def retry_put_off(self) -> None:
        self.queue.retry_put_off()

    def wait_idle(self, timeout: float = 30.0) -> bool:
        return self.queue.wait_idle(timeout)
