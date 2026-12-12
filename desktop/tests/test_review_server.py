"""The server-side review of the stage-1d fix round (I1 to I7, A1, A2, A5, F1 to F6), and what
was done about each of its findings. Each test is the behaviour a finding asks for: a job that
makes way for somebody else's recording starts again as the same job, apart, and its owner is
shown nothing of it (S1, S3, S7, S8, S10); somebody else's screen reading doesn't hold up a
recording's live text (S4); the owners' turns don't go by the clock (S6); a copy-in for one
username isn't another's to sign in to (S9). The people are test_spaces.py's invented ones; the
GPUs are stand-ins."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

from audiocool_desktop import app as app_module
from audiocool_desktop.app import App
from audiocool_desktop.jobs import RECAP, SCREEN, SLIDES, SPEAKERS, TRANSCRIBE, VOICES, JobQueue
from conftest import wait_for
from test_review_isolation import cpu_shared  # noqa: F401 (a fixture)
from test_sharing_the_server import Made, detector, phone_job, record, shared, status, talk  # noqa: F401 (fixtures)
from test_spaces import ADA, BOB, SID, Server, server  # noqa: F401 (server is a fixture)
from test_summaries import make_ready


def _gated_from_now_on(monkeypatch) -> threading.Event:
    """Every engine made from now on runs until the event is set (or it is cancelled)."""
    gate = threading.Event()
    plain = Made.__init__

    def made(self, *a, **kw):
        plain(self, *a, **kw)
        self.gate = gate

    monkeypatch.setattr(Made, "__init__", made)
    return gate


# ---------------------------------------------------------------------------------------------
# S1 (I4): a job that made way for a recording ends as "Cancelled" if the recording ends
# before the job has looked again at why it stopped


@pytest.mark.parametrize("shared", [[20000, 20000]], indirect=True)
def test_a_job_that_makes_way_isnt_cancelled_when_the_recording_ends_meanwhile(shared):
    """With a GPU, where a running job makes way. (With none, it goes on where it is:
    test_beside_the_live_text.py.)"""
    server, env = shared, shared.env
    server.code(ADA), server.code(BOB)
    phone_job(server, BOB, "b0b0b0b0b0b1")  # his first job loads the engine
    env.wait_jobs()
    engine = env.registry.loaded
    engine.gate = threading.Event()
    hers: list[str] = []
    plain = engine.transcribe_file

    def transcribe_file(path, progress=lambda f, phase=None: None, cancelled=lambda: False):
        def watching() -> bool:
            if cancelled():
                # The engine has seen the word to stop (her recording has started). Her recording
                # then ends (a short one, or her browser closes) before the job's own handler
                # looks again at whether anybody is recording.
                if wait_for(lambda: bool(hers), timeout=5):
                    env.app.streams.end(hers.pop())
                return True
            return False

        return plain(path, progress, watching)

    engine.transcribe_file = transcribe_file
    try:
        his = phone_job(server, BOB)
        assert wait_for(lambda: status(server, BOB, his)["status"] == "running")
        # Her recording starts; the engine sees the word to stop at its next look, and her
        # recording ends (watching, above) before the job's handler asks why it stopped.
        hers.append(server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's call"}).json()["id"])
        assert wait_for(lambda: not hers, timeout=10)
        engine.gate.set()
        env.wait_jobs()
        # Nobody cancelled Bob's job: it is to be done, not ended as "Cancelled".
        assert status(server, BOB, his)["status"] == "done", (status(server, BOB, his)["error"], env.app.jobs.all())
    finally:
        engine.gate.set()
        engine.transcribe_file = plain
        env.wait_jobs()


# ---------------------------------------------------------------------------------------------
# S3 (I4): on a server with a second GPU, a job that makes way for a recording whose live text
# is another model starts again on the processor, not on the free GPU


@pytest.mark.parametrize("shared", [[20000, 20000]], indirect=True)
def test_a_job_that_makes_way_goes_to_the_other_gpu_where_there_is_one(shared, monkeypatch):
    server, env = shared, shared.env
    env.config.update(liveModel="fake-fast")  # the live text is another model than Bob's job's
    server.code(ADA), server.code(BOB)
    phone_job(server, BOB, "b0b0b0b0b0b1")
    env.wait_jobs()
    first = env.registry.loaded
    assert (first.id, first.device) == ("fake-best", "cuda")
    first.gate = threading.Event()
    later = _gated_from_now_on(monkeypatch)
    try:
        his = phone_job(server, BOB)
        assert wait_for(lambda: status(server, BOB, his)["status"] == "running")
        stream = record(server, ADA)
        assert env.registry.loaded.id == "fake-fast"
        assert wait_for(lambda: any(m.calls and m is not first for m in env.made), timeout=10)
        (again,) = [m for m in env.made if m.calls and m is not first]
        live_gpu = env.registry.loaded.gpu
        later.set()
        env.wait_jobs()
        # The second GPU was free all along: the job is to go there, not to the processor.
        assert (again.device, again.gpu) == ("cuda", 1 - live_gpu), (again.device, again.gpu, live_gpu)
        server.ui(ADA, "POST", f"/streams/{stream['id']}/end")
    finally:
        later.set()
        first.gate.set()
        env.wait_jobs()


# ---------------------------------------------------------------------------------------------
# S4 (I4 not whole): a running job of somebody else's that doesn't use the speech engine (the
# reading of a screen) still holds up my live text for as long as it runs


def test_another_persons_screen_reading_doesnt_hold_up_my_live_text(cpu_shared, monkeypatch):
    server, env = cpu_shared, cpu_shared.env
    server.code(ADA), server.code(BOB)
    job = phone_job(server, BOB)
    env.wait_jobs()
    gate, reading = threading.Event(), threading.Event()

    def read_screen(self, job, progress, cancelled):  # a long video's screen, read on the processor
        reading.set()
        while not gate.wait(0.02):
            if cancelled():
                raise RuntimeError("Cancelled")
        return {"device": "cpu", "info": "read"}

    monkeypatch.setattr(app_module.App, "read_screen", read_screen)
    try:
        full = env.app.jobs.get(job["id"])
        server.space(BOB).app.jobs.submit(full["sessionId"], full["recordingId"], SCREEN, kind=SCREEN)
        assert reading.wait(5)
        mine = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's call"}).json()
        talk(server, ADA, mine, 1.0)
        # The screen reader doesn't touch the speech model her live text needs.
        ready = wait_for(lambda: talk(server, ADA, mine, 0.0)["live"]["state"] == "ready", timeout=4)
        assert ready, talk(server, ADA, mine, 0.0)["live"]
    finally:
        gate.set()
        server.ui(ADA, "POST", f"/streams/{mine['id']}/end") if "mine" in locals() else None
        env.wait_jobs()


def test_what_a_recordings_live_text_waits_for():
    """Signed in, the live text waits only for a job that has the registry's engine (or the GPU,
    for the summary model), and none that runs apart; on the single-user app, for any job, as
    it always has."""
    def waits(signed_in: bool, kind: str | None, apart: bool = False) -> bool:
        jobs = SimpleNamespace(busy=kind is not None, running_kind=kind)
        return App._live_waits(SimpleNamespace(jobs=jobs, signed_in=signed_in, _running_apart=apart))

    assert [waits(True, kind) for kind in (TRANSCRIBE, SPEAKERS, RECAP)] == [True, True, True]
    assert [waits(True, kind) for kind in (SCREEN, VOICES, "slides", None)] == [False, False, False, False]
    assert not waits(True, TRANSCRIBE, apart=True)
    assert [waits(False, kind) for kind in (TRANSCRIBE, SPEAKERS, RECAP, SCREEN, VOICES, "slides")] == [True] * 6
    assert not waits(False, None)


# ---------------------------------------------------------------------------------------------
# S6 (I2): the owners' turns are by the wall clock: set back, it puts one person behind everybody


def test_a_clock_set_back_doesnt_put_one_persons_jobs_behind_everybody_elses(tmp_path):
    q = JobQueue(tmp_path / "jobs.db", runner=lambda job, progress, cancelled: {})  # the worker isn't started: taken by hand
    try:
        now = int(time.time() * 1000)
        with q._lock:
            # Ada's last job started an hour before the clock was set back by two hours (an NTP
            # step, a VM restored from a snapshot): its started_at is an hour ahead of the clock
            # now. Bob's last job started a minute ago, by the clock as it is now.
            for job_id, owner, at in (("a0", "ada", now + 3_600_000), ("b0", "bob", now - 60_000)):
                q._db.execute("INSERT INTO jobs (id, session_id, recording_id, model, kind, owner, status, progress, created_at, started_at, finished_at) "
                              "VALUES (?, ?, 'r1', 'm', 'transcribe', ?, 'done', 1, ?, ?, ?)", (job_id, job_id, owner, at, at, at))
        mine = q.submit("a1", "r1", "fake-best", owner="ada")
        for n in range(5):
            q.submit(f"b{n + 1}", "r1", "fake-best", owner="bob")
        said = q.ahead("ada")[mine["id"]]
        taken = []
        while (job := q._next()) is not None:  # as the worker takes them, one after another
            taken.append(job["id"])
            q._finish(job["id"], "done", None)
            q._running = None
        # Taking turns, her one job is first or second, as "ahead" told her; by the clock as it
        # was set back, every one of Bob's goes first (each one's start is still before hers).
        assert taken.index(mine["id"]) <= 1, (said, taken.index(mine["id"]))
    finally:
        q.close()


# ---------------------------------------------------------------------------------------------
# S7 (I4): a job that makes way starts again, and nothing its owner is shown (its status, start,
# progress or phase) tells the moment somebody else started recording, on a server with GPUs too


def _watch(server: Server, who: dict, job: dict) -> tuple[list, threading.Event]:
    """What ``who`` is shown of a job, as their Jobs page polls it, until the event is set."""
    seen, stop = [], threading.Event()

    def look():
        while not stop.is_set():
            shown = status(server, who, job)
            seen.append((shown["status"], shown["progress"], shown["phase"], shown["startedAt"]))
            time.sleep(0.01)

    threading.Thread(target=look, daemon=True).start()
    return seen, stop


@pytest.mark.parametrize("shared", [[20000, 20000]], indirect=True)
def test_a_job_that_makes_way_doesnt_tell_its_owner_when_somebody_else_started_recording(shared):
    server, env = shared, shared.env
    server.code(ADA), server.code(BOB)
    phone_job(server, BOB, "b0b0b0b0b0b1")
    env.wait_jobs()
    first = env.registry.loaded
    first.gate = threading.Event()
    plain = first.transcribe_file

    def halfway(path, progress=lambda f, phase=None: None, cancelled=lambda: False):
        progress(0.5, "Transcribing")  # half done when the recording starts
        return plain(path, progress, cancelled)

    first.transcribe_file = halfway
    try:
        his = phone_job(server, BOB)
        assert wait_for(lambda: status(server, BOB, his)["progress"] == 0.5)
        started = env.app.jobs.get(his["id"])["startedAt"]  # (the queue's own record)
        seen, stop = _watch(server, BOB, his)
        time.sleep(0.2)
        stream = record(server, ADA)
        assert wait_for(lambda: any(m.calls and m is not first for m in env.made), timeout=10)
        env.wait_jobs()
        stop.set()
        server.ui(ADA, "POST", f"/streams/{stream['id']}/end")
        # It was done again, from the start, on the other GPU...
        (again,) = [m for m in env.made if m.calls and m is not first]
        assert (again.device, again.gpu) == ("cuda", 1)
        # ...and to Bob it ran once: never queued again, its start where it was, its progress
        # never back below where it had got, nor its phase back to loading.
        running = [each for each in seen if each[0] == "running"]
        assert running and all(each[0] in ("running", "done") for each in seen), sorted(set(each[0] for each in seen))
        assert all(progress >= 0.5 and phase == "Transcribing" for _, progress, phase, _ in running), sorted(set(running))
        assert all(at is None for *_, at in seen)  # (nor is he told when it started: jobs.UNSHOWN)
        assert env.app.jobs.get(his["id"])["startedAt"] == started
        assert status(server, BOB, his)["status"] == "done"
    finally:
        first.gate.set()
        first.transcribe_file = plain
        env.wait_jobs()


@pytest.mark.parametrize("shared", [[20000, 20000]], indirect=True)
def test_slides_that_make_way_start_again_as_the_same_job(shared, monkeypatch):
    """Finding slides (and writing a recap) makes way by stopping where it is: it too starts again
    at once, apart, as the same job, rather than going back to the queue."""
    server, env = shared, shared.env
    server.code(ADA), server.code(BOB)
    job = phone_job(server, BOB)
    env.wait_jobs()
    gate, runs = threading.Event(), []

    class Cancelled(Exception):
        pass

    def find_slides(self, job, progress, cancelled):
        runs.append(self._apart)
        while not gate.wait(0.02):
            if cancelled():
                raise Cancelled()
        return {"device": "cpu", "info": "found"}

    monkeypatch.setattr(App, "_find_slides", find_slides)
    full = env.app.jobs.get(job["id"])
    slides = server.space(BOB).app.jobs.submit(full["sessionId"], full["recordingId"], SLIDES, kind=SLIDES)
    try:
        assert wait_for(lambda: runs == [False])
        started = env.app.jobs.get(slides["id"])["startedAt"]  # (the queue's own record)
        seen, stop = _watch(server, BOB, slides)
        time.sleep(0.01)
        stream = record(server, ADA)
        assert wait_for(lambda: runs == [False, True], timeout=10)  # stopped, and begun again apart
        gate.set()
        assert wait_for(lambda: status(server, BOB, slides)["status"] == "done")
        stop.set()
        assert all(each[0] in ("running", "done") for each in seen), sorted(set(each[0] for each in seen))
        # The one job, done: none queued again in its place.
        assert [j["id"] for j in env.app.jobs.all() if j["kind"] == SLIDES] == [slides["id"]]
        assert status(server, BOB, slides)["info"] == "found"
        assert env.app.jobs.get(slides["id"])["startedAt"] == started  # it kept its start, and its turn
        server.ui(ADA, "POST", f"/streams/{stream['id']}/end")
    finally:
        gate.set()
        env.wait_jobs()


# ---------------------------------------------------------------------------------------------
# S8 (I4, with COMPLETENESS item 5): each recording of somebody else's doesn't start another
# person's running job again from nothing: with no GPU it goes on where it is (decision 1), and
# with one it starts again apart once, and then runs on beside every recording after


def test_with_no_gpu_a_job_isnt_started_again_for_each_recording(cpu_shared):
    server, env = cpu_shared, cpu_shared.env
    server.code(ADA), server.code(BOB)
    phone_job(server, BOB, "b0b0b0b0b0b1")
    env.wait_jobs()
    engine = env.registry.loaded
    engine.gate = threading.Event()
    his_file = lambda: [c for m in env.made for c in m.calls if SID in c]  # noqa: E731 (Ada's own jobs use the engine too)
    try:
        his = phone_job(server, BOB)
        assert wait_for(lambda: status(server, BOB, his)["status"] == "running" and his_file())
        seen, stop = _watch(server, BOB, his)
        for _ in range(3):  # three short recordings of Ada's, one after another, while his job runs
            stream = record(server, ADA)
            server.ui(ADA, "POST", f"/streams/{stream['id']}/end")
        engine.gate.set()
        env.wait_jobs()
        stop.set()
        # His one job was begun once, and went on through all three.
        assert len(his_file()) == 1, his_file()
        assert all(each[0] in ("running", "done") for each in seen) and status(server, BOB, his)["status"] == "done"
    finally:
        engine.gate.set()
        env.wait_jobs()


@pytest.mark.parametrize("shared", [[20000, 20000]], indirect=True)
def test_with_a_gpu_a_job_makes_way_once_and_not_for_each_recording(shared, monkeypatch):
    server, env = shared, shared.env
    server.code(ADA), server.code(BOB)
    phone_job(server, BOB, "b0b0b0b0b0b1")
    env.wait_jobs()
    first = env.registry.loaded
    first.gate = threading.Event()
    later = _gated_from_now_on(monkeypatch)
    his_file = lambda: [(m, c) for m in env.made for c in m.calls if SID in c]  # noqa: E731
    try:
        his = phone_job(server, BOB)
        assert wait_for(lambda: status(server, BOB, his)["status"] == "running" and his_file())
        for _ in range(3):
            stream = record(server, ADA)
            assert wait_for(lambda: len(his_file()) >= 2, timeout=10)
            server.ui(ADA, "POST", f"/streams/{stream['id']}/end")
        first.gate.set()  # (her own jobs, after his, have the live text's engine)
        later.set()
        env.wait_jobs()
        # Begun on the GPU it shared with the live text, and once more on the other GPU, where it
        # went on beside her later recordings.
        assert [(m.device, m.gpu) for m, _ in his_file()] == [("cuda", 0), ("cuda", 1)], his_file()
        assert status(server, BOB, his)["status"] == "done"
    finally:
        later.set()
        first.gate.set()
        env.wait_jobs()


# ---------------------------------------------------------------------------------------------
# S9 (I7 not whole): with the username given, a copy-in into the subject of a colleague who
# hasn't signed in yet goes ahead, and the colleague then signs in to the owner's library


def test_a_copy_in_with_the_wrong_subject_doesnt_give_a_colleague_who_hasnt_signed_in_yet_the_library(server, tmp_path):
    from audiocool_desktop.spaces import copy_in
    from test_auth import ISSUER, token

    home, library = server.env.home, server.env.library
    from_home, from_library = tmp_path / "old-home", tmp_path / "old-library"
    from_home.mkdir(), from_library.mkdir()
    (from_home / "config.json").write_text('{"yourName": "Ada Example"}\n')
    # The operator means Ada, and gives Bob's subject by mistake; Bob hasn't signed in yet.
    try:
        copy_in(ISSUER, BOB["sub"], from_home, from_library, home, library, username=ADA["preferred_username"])
    except ValueError:
        return  # refused, or held back until the space is signed in to as the username given
    # It went in. When Bob signs in, the space is his, and what came in is shown to him as his.
    seen = server.ui(BOB, "GET", "/settings")
    assert seen.json().get("yourName") != "Ada Example", "Bob has Ada's library and settings"
    # He is kept out, and told to ask an admin; the page says the same, with a way to sign out.
    assert seen.status_code == 403 and "admin" in seen.json()["error"]
    page = server.client.get("/", headers={"X-Forwarded-Access-Token": token(**BOB), "Accept": "text/html", "Sec-Fetch-Mode": "navigate"})
    assert page.status_code == 403 and "admin" in page.text and "Ada Example" not in page.text
    # Another copy-in into it for yet another username is refused too, with nothing copied.
    with pytest.raises(ValueError, match="ada's"):
        copy_in(ISSUER, BOB["sub"], from_home, from_library, home, library, username="carol")


def test_a_copy_in_for_the_person_who_then_signs_in_is_theirs(server, tmp_path):
    from audiocool_desktop.spaces import copy_in
    from test_auth import ISSUER

    from_home, from_library = tmp_path / "old-home", tmp_path / "old-library"
    from_home.mkdir(), from_library.mkdir()
    (from_home / "config.json").write_text('{"yourName": "Bob Example"}\n')
    copy_in(ISSUER, BOB["sub"], from_home, from_library, server.env.home, server.env.library, username=BOB["preferred_username"])
    seen = server.ui(BOB, "GET", "/settings")
    assert seen.status_code == 200 and seen.json()["yourName"] == "Bob Example"
    assert server.space(BOB).profile["username"] == "bob"


# ---------------------------------------------------------------------------------------------
# S10 (I4): a GPU failure while somebody else records ends the job as failed: the word to make
# way stands in for a cancel, so neither the retry on the processor nor the making way happens


@pytest.mark.parametrize("shared", [[20000, 20000]], indirect=True)
def test_a_gpu_failure_while_somebody_else_records_doesnt_fail_the_job(shared):
    server, env = shared, shared.env
    server.code(ADA), server.code(BOB)
    phone_job(server, BOB, "b0b0b0b0b0b1")
    env.wait_jobs()
    engine = env.registry.loaded
    plain = engine.transcribe_file
    going, failed = threading.Event(), []

    def transcribe_file(path, progress=lambda f, phase=None: None, cancelled=lambda: False):
        if failed:
            return plain(path, progress, cancelled)
        going.set()
        # A batch is under way on the GPU when Ada starts to record; it runs out of memory (the
        # GPU is shared with other work) before the engine looks again at whether to stop.
        assert wait_for(lambda: bool(env.app.streams.owners()), timeout=10)
        failed.append(path)
        raise RuntimeError("CUDA out of memory. Tried to allocate 2.00 GiB")

    engine.transcribe_file = transcribe_file
    try:
        his = phone_job(server, BOB)
        assert going.wait(10)
        stream = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's call"}).json()
        assert wait_for(lambda: status(server, BOB, his)["status"] != "running" or failed, timeout=10)
        env.wait_jobs()
        server.ui(ADA, "POST", f"/streams/{stream['id']}/end")
        env.wait_jobs()
        done = status(server, BOB, his)
        # As when nobody records: tried again (on the processor, or apart), not failed.
        assert done["status"] == "done", (done["status"], done["error"])
    finally:
        engine.transcribe_file = plain
        env.wait_jobs()
