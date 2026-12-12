"""Decision 1 on a server with no GPU: while one person records, only that person's own jobs wait.
Everybody else's go on, on the processor beside the live text, even if the live text lags; one
that is running when the recording starts goes on where it is. With a GPU, and on the
single-user app, things are as they were. The people are test_spaces.py's invented ones; the
engines and GPUs are stand-ins (test_sharing_the_server.py's)."""

from __future__ import annotations

import threading
import time

import pytest

from audiocool_desktop import app as app_module
from audiocool_desktop.engines import ModelSpec, Registry, share_threads
from conftest import wait_for
from test_sharing_the_server import SharedEnv, detector, phone_job, record, shared, status, talk  # noqa: F401 (fixtures)
from test_spaces import ADA, BOB, Server


@pytest.fixture
def no_gpu(tmp_path, detector, monkeypatch):  # noqa: F811 (the fixture of the same name)
    """A server people sign in to, with no GPU: the live text is on the processor."""
    shares: list = []
    monkeypatch.setattr(app_module, "share_threads", lambda share: shares.append(share) or (lambda: shares.append("back")))
    env = SharedEnv(tmp_path, free=None, cuda=False)
    s = Server(env)
    s.shares = shares
    yield s
    s.close()
    env.close()


def watch(server: Server, who: dict, job: dict) -> tuple[list[str], threading.Event]:
    """Every status the job is seen in, from now until the event is set."""
    seen: list[str] = []
    stop = threading.Event()

    def look():
        while not stop.is_set():
            seen.append(status(server, who, job)["status"])
            time.sleep(0.01)

    threading.Thread(target=look, daemon=True).start()
    return seen, stop


def lines_of(server: Server, who: dict, stream: dict) -> int:
    """Has a phrase and the silence that ends it heard, and says how many lines the live text has."""
    talk(server, who, stream, 1.0)
    talk(server, who, stream, 1.5, level=0)
    assert wait_for(lambda: len(talk(server, who, stream, 0.0)["lines"]) > 0), talk(server, who, stream, 0.0)
    return len(talk(server, who, stream, 0.0)["lines"])


def test_with_no_gpu_another_persons_job_runs_and_finishes_while_somebody_records(no_gpu):
    server, env = no_gpu, no_gpu.env
    stream = record(server, ADA)
    live = env.registry.loaded
    assert live.device == "cpu"
    job = phone_job(server, BOB)
    # Bob's job runs during Ada's recording, and is done before she stops.
    assert wait_for(lambda: status(server, BOB, job)["status"] == "done", 15), status(server, BOB, job)
    done = status(server, BOB, job)
    assert env.app.jobs.get(job["id"])["device"] == "cpu"  # (the queue's own record: he isn't told where it ran)
    assert done["device"] is None and "record" not in (done["info"] or "").lower()  # nothing of anybody's recording
    (his,) = [m for m in env.made if m.calls]
    # An engine of its own on the processor, let go of when it was done; the live text's was never taken from it.
    assert his is not live and (his.device, his.unloads) == ("cpu", 1)
    assert env.registry.loaded is live and live.unloads == 0
    assert server.shares == [app_module.APART_CPU_SHARE, "back"]  # a share of the processor's threads, given back
    # The live text went on, and goes on.
    assert lines_of(server, ADA, stream) >= 1
    assert talk(server, ADA, stream, 0.0)["live"]["state"] == "ready"
    server.ui(ADA, "POST", f"/streams/{stream['id']}/end")
    env.wait_jobs()


def test_with_no_gpu_the_recorders_own_job_waits_until_the_end_and_the_others_dont(no_gpu):
    server, env = no_gpu, no_gpu.env
    stream = record(server, ADA)
    hers = phone_job(server, ADA, "adadadadadad")
    his = phone_job(server, BOB)
    assert wait_for(lambda: status(server, BOB, his)["status"] == "done", 15), status(server, BOB, his)
    time.sleep(0.5)
    mine = status(server, ADA, hers)
    # Hers waits for her recording, as on the phone, and she sees it with nothing ahead of it now.
    assert mine["status"] == "queued" and mine["ahead"] == 0
    assert talk(server, ADA, stream, 0.0)["live"]["state"] == "ready"
    server.ui(ADA, "POST", f"/streams/{stream['id']}/end")
    env.wait_jobs()
    assert status(server, ADA, hers)["status"] == "done"


def test_with_no_gpu_another_persons_running_job_goes_on_when_somebody_starts_recording(no_gpu):
    server, env = no_gpu, no_gpu.env
    server.code(ADA), server.code(BOB)
    phone_job(server, BOB, "b0b0b0b0b0b1")  # Bob's first job loads the engine
    env.wait_jobs()
    engine = env.registry.loaded
    engine.gate = threading.Event()  # his next one runs for as long as the test says (a long meeting)
    try:
        his = phone_job(server, BOB)
        assert wait_for(lambda: status(server, BOB, his)["status"] == "running")
        seen, stop = watch(server, BOB, his)
        mine = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's call"}).json()
        talk(server, ADA, mine, 1.0)
        # Ada's live text is ready while his job still runs: it has an engine of its own now, and
        # his job goes on with the one it had.
        assert wait_for(lambda: talk(server, ADA, mine, 0.0)["live"]["state"] == "ready", timeout=4), talk(server, ADA, mine, 0.0)
        assert status(server, BOB, his)["status"] == "running"
        assert env.registry.loaded is not engine and env.registry.loaded.device == "cpu"
        assert lines_of(server, ADA, mine) >= 1  # and makes lines meanwhile
        engine.gate.set()
        assert wait_for(lambda: status(server, BOB, his)["status"] == "done")  # during her recording
        stop.set()
        # It was never sent back to the queue, nor started again: one run, on its engine, let go of after.
        assert "queued" not in seen and set(seen) <= {"running", "done"}, seen
        assert len(engine.calls) == 2 and engine.unloads == 1
        assert server.shares == [app_module.APART_CPU_SHARE, "back"]
        assert talk(server, ADA, mine, 0.0)["live"]["state"] == "ready"
    finally:
        engine.gate.set()
        server.ui(ADA, "POST", f"/streams/{mine['id']}/end") if "mine" in locals() else None
        env.wait_jobs()


def test_with_no_gpu_the_recorders_own_running_job_goes_on_and_her_next_waits(no_gpu):
    """As before: one of the recorder's own that is running finishes, and her live text waits for
    it; her next waits for the end of her recording."""
    server, env = no_gpu, no_gpu.env
    server.code(ADA)
    phone_job(server, ADA, "adadadadad00")
    env.wait_jobs()
    engine = env.registry.loaded
    engine.gate = threading.Event()
    try:
        running = phone_job(server, ADA, "adadadadad01")
        assert wait_for(lambda: status(server, ADA, running)["status"] == "running")
        own = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's call"}).json()
        talk(server, ADA, own, 1.0)
        nxt = phone_job(server, ADA, "adadadadad02")
        time.sleep(0.5)
        assert status(server, ADA, running)["status"] == "running" and talk(server, ADA, own, 0.0)["live"]["state"] == "loading"
        engine.gate.set()
        assert wait_for(lambda: status(server, ADA, running)["status"] == "done")
        assert wait_for(lambda: talk(server, ADA, own, 0.0)["live"]["state"] == "ready")
        assert env.registry.loaded is engine and server.shares == []  # the same engine: nothing ran beside the live text
        time.sleep(0.3)
        assert status(server, ADA, nxt)["status"] == "queued"
        server.ui(ADA, "POST", f"/streams/{own['id']}/end")
        env.wait_jobs()
        assert status(server, ADA, nxt)["status"] == "done"
    finally:
        engine.gate.set()
        env.wait_jobs()


def test_with_no_gpu_slides_or_a_recap_of_somebody_elses_go_on_beside_a_recording(no_gpu):
    """A job that makes way for a recording by stopping where it is (slides, a recap) goes on
    beside somebody else's on the processor, and still stops for its owner's own."""
    server, env = no_gpu, no_gpu.env
    server.code(ADA), server.code(BOB)
    bob = server.space(BOB).app
    assert bob._recording_stops() is False  # nobody records
    stream = record(server, ADA)
    try:
        assert bob._recording_stops() is False and env.app._running_apart is True  # beside hers, apart from now on
        assert env.registry.loaded.device == "cpu" and server.shares == [app_module.APART_CPU_SHARE]
        env.app._running_apart = False
        assert server.space(ADA).app._recording_stops() is True  # her own stops for her recording
    finally:
        env.app._running_apart = False
        server.ui(ADA, "POST", f"/streams/{stream['id']}/end")
        env.wait_jobs()


# ---------------------------------------------------------------------------------------------
# With a GPU, as before (and test_review_isolation.py's I4 test: a running job of somebody else's
# makes way and starts again on another GPU)


@pytest.mark.parametrize("shared", [[20000]], indirect=True)
def test_with_a_gpu_a_job_on_the_processor_beside_the_live_text_has_all_its_threads(shared, monkeypatch):
    server, env = shared, shared.env
    shares: list = []
    monkeypatch.setattr(app_module, "share_threads", lambda share: shares.append(share) or (lambda: None))
    stream = record(server, ADA)
    job = phone_job(server, BOB)
    assert wait_for(lambda: status(server, BOB, job)["status"] == "done", 15)
    assert env.app.jobs.get(job["id"])["device"] == "cpu" and shares == []  # the live text is on the GPU: nothing to share
    server.ui(ADA, "POST", f"/streams/{stream['id']}/end")
    env.wait_jobs()


# ---------------------------------------------------------------------------------------------
# The single-user app, as before


def test_the_single_user_app_with_no_gpu_holds_every_job_while_it_records(tmp_path, detector, monkeypatch):  # noqa: F811
    shares: list = []
    monkeypatch.setattr(app_module, "share_threads", lambda share: shares.append(share) or (lambda: None))
    env = SharedEnv(tmp_path, free=None, cuda=False)
    try:
        env.sync_with_audio()
        env.client.post("/api/v1/sessions/a1b2c3d4e5f6/transcribe", headers=env.auth, json={})
        env.wait_jobs()
        running = env.registry.loaded
        running.gate = threading.Event()
        env.client.post("/api/v1/sessions/a1b2c3d4e5f6/transcribe", headers=env.auth, json={})
        assert wait_for(lambda: env.app.jobs.busy)
        made = env.ui("POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "A call"})
        assert made.status_code == 201
        stream = made.json()

        def look(seconds=0.0):
            offset = env.ui("PATCH", f"/streams/{stream['id']}").json()["offset"]
            from conftest import pcm
            return env.ui("PATCH", f"/streams/{stream['id']}", params={"offset": offset},
                          content=pcm(seconds, 0.3, sr=16000) if seconds else b"").json()

        look(1.0)
        queued = env.client.post("/api/v1/sessions/a1b2c3d4e5f6/transcribe", headers=env.auth, json={"model": "fake-fast"}).json()["jobs"]
        time.sleep(0.5)
        # The job that is running finishes first, and the live text waits for it; the next waits for the recording.
        assert look()["live"]["state"] == "loading"
        assert [j["status"] for j in env.app.jobs.all() if j["status"] in ("queued", "running")] == ["running", "queued"]
        running.gate.set()
        assert wait_for(lambda: look()["live"]["state"] == "ready")
        time.sleep(0.3)
        assert env.app.jobs.get(queued[0]["id"])["status"] == "queued" and shares == []
        env.ui("POST", f"/streams/{stream['id']}/end")
        env.wait_jobs()
        assert env.app.jobs.get(queued[0]["id"])["status"] == "done"
    finally:
        for m in env.made:
            if m.gate is not None:
                m.gate.set()
        env.close()


# ---------------------------------------------------------------------------------------------
# The pieces


def test_a_place_apart_on_a_server_whose_live_text_has_the_processor_is_the_processor():
    none = Registry([], cuda=False)
    cpu_model = ModelSpec("c", "C", "", "cpu", lambda dev: None)
    gpu_model = ModelSpec("g", "G", "", "cuda", lambda dev: None, gpu_mib=8000)
    only_gpu = ModelSpec("p", "P", "", "cuda", lambda dev: None, gpu_mib=8000, gpu_only=True)
    assert none.place_apart(cpu_model, "cpu") == "cpu"
    assert none.place_apart(gpu_model, "cpu") == "cpu"  # no GPU: it runs on the processor, as it does anyway
    from audiocool_desktop import gpus

    full = Registry([], cuda=True, nvidia_smi=lambda: [gpus.Gpu(0, 0, "GPU-0", 2000, 24576)])
    assert full.place_apart(gpu_model, "cpu") == "cpu"  # a GPU with no room for it
    assert full.place_apart(only_gpu, "cpu") is None  # it runs nowhere else


def test_the_registry_hands_over_its_engine_only_where_it_has_it():
    made = []
    spec = ModelSpec("c", "C", "", "cpu", lambda dev: made.append(object()) or __import__("audiocool_desktop.engines.fake", fromlist=["FakeEngine"]).FakeEngine("c", "C", dev))
    registry = Registry([spec], cuda=False)
    first = registry.engine("c")
    assert registry.hand_over(object()) is False and registry.loaded is first
    assert registry.hand_over(first) is True and registry.loaded is None
    second = registry.engine("c")
    assert second is not first and len(made) == 2


def test_a_share_of_the_threads_is_the_calling_threads_own():
    torch = pytest.importorskip("torch")
    whole = torch.get_num_threads()
    if whole < 2:
        pytest.skip("one thread: nothing to share")
    out: dict = {}

    def job():
        torch.get_num_threads()  # the worker has used PyTorch before
        back = share_threads(0.5)
        out["job"] = torch.get_num_threads()
        fresh = threading.Thread(target=lambda: out.__setitem__("new", torch.get_num_threads()))
        fresh.start()
        fresh.join()
        back()
        out["after"] = torch.get_num_threads()

    worker = threading.Thread(target=job)
    worker.start()
    worker.join()
    # The job's thread has half; this thread and one that starts meanwhile (the live text's, say) have them all.
    assert out == {"job": whole // 2, "new": whole, "after": whole} and torch.get_num_threads() == whole
