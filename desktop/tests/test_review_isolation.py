"""The isolation review of stage 1c: can one signed-in person reach, or learn of, another's
things through the shared queue, the shared live text and the shared summary model?

Each test is the behaviour a finding of the review asked for, and failed on the tree as it was
reviewed. The people are test_spaces.py's invented ones."""

from __future__ import annotations

import json
import threading
import time

import pytest

from audiocool_desktop import spaces as spaces_module
from audiocool_desktop.jobs import RECAP, SLIDES, TRANSCRIBE, JobQueue
from audiocool_desktop.summaries import Summaries
from conftest import wait_for
from test_sharing_the_server import SharedEnv, detector, phone_job, record, shared, status, talk  # noqa: F401 (fixtures)
from test_auth import ISSUER
from test_spaces import ADA, BOB, SID, Server, server  # noqa: F401 (server is a fixture)
from test_summaries import fake_launcher, make_ready, requests


# ---------------------------------------------------------------------------------------------
# I1: "N ahead" moves when somebody else starts or stops recording


def test_how_many_are_ahead_of_me_says_nothing_of_another_persons_recording(server, env):
    env.app.jobs.stop()  # nothing runs: the count is what the queue holds
    try:
        phone_job(server, ADA, "adadadadad01")
        phone_job(server, ADA, "adadadadad02")
        mine = phone_job(server, BOB)
        before = status(server, BOB, mine)["ahead"]
        assert before == 1  # Ada's first is ahead of his; they take turns, so her second comes after it
        made = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's call"})
        assert made.status_code == 201
        during = status(server, BOB, mine)["ahead"]
        server.ui(ADA, "POST", f"/streams/{made.json()['id']}/end")
        # Bob sees his count fall from 2 to 0 with nothing done, and rise again when she stops:
        # somebody with two queued jobs has started recording, and when they stopped.
        assert during == before, (before, during)
    finally:
        env.app.jobs.start()


# ---------------------------------------------------------------------------------------------
# I2: one person's jobs keep another's waiting: by their number, and a recap for good


def _queue(tmp_path, runner) -> JobQueue:
    q = JobQueue(tmp_path / "jobs.db", runner=runner, idle_every_s=1e9)
    return q


def test_one_persons_many_jobs_dont_keep_another_waiting_behind_all_of_them(tmp_path):
    order: list[str] = []

    def runner(job, progress, cancelled):
        order.append(job["owner"])
        return {}

    q = _queue(tmp_path, runner)
    try:
        for n in range(30):  # Bob's script: thirty one-second files, each a job
            q.submit(f"b{n:011d}", "r1", "fake-best", owner="bob")
        q.submit("a00000000001", "r1", "fake-best", owner="ada")
        q.start()
        assert q.wait_idle(10)
        # Ada's one job, queued a moment after Bob's thirty, comes after all of them.
        assert order.index("ada") <= 2, order.index("ada")
    finally:
        q.close()


def test_another_persons_work_doesnt_keep_my_recap_from_running(tmp_path):
    done: list[str] = []
    bobs = [0]

    def runner(job, progress, cancelled):
        done.append(f"{job['owner']}:{job['kind']}")
        if job["owner"] == "bob" and bobs[0] < 40:
            # Bob keeps one job queued at all times (a phone syncing, a script importing).
            bobs[0] += 1
            q.submit(f"b{bobs[0]:011d}", "r1", "fake-best", owner="bob")
        time.sleep(0.01)
        return {}

    q = _queue(tmp_path, runner)
    try:
        q.submit("a00000000001", "", "gemma", kind=RECAP, owner="ada")
        q.submit("b00000000000", "r1", "fake-best", kind=TRANSCRIBE, owner="bob")
        q.start()
        assert q.wait_idle(20)
        # Ada's recap, queued first, runs only once Bob stops: after his forty-first job.
        assert done.index("ada:recap") <= 2, done.index("ada:recap")
    finally:
        q.close()


# ---------------------------------------------------------------------------------------------
# I3: after the live text has failed once, it no longer waits for a job that has its engine


@pytest.fixture
def cpu_shared(tmp_path, detector):  # noqa: F811 (the fixture of the same name)
    env = SharedEnv(tmp_path, free=None, cuda=False)
    s = Server(env)
    yield s
    s.close()
    env.close()


def test_a_recording_never_hears_another_persons_glossary(cpu_shared):
    server, env = cpu_shared, cpu_shared.env
    live = env.app.streams.live
    # Ada records; a round of her live text fails once (any exception: a GPU running out of
    # memory, say). The live text is "failed" for everybody, and her stream then ends.
    made = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's call"})
    stream = made.json()
    talk(server, ADA, stream, 1.0)
    assert wait_for(lambda: talk(server, ADA, stream, 0.0)["live"]["state"] == "ready")
    engine = env.registry.loaded
    engine.fail = "CUDA out of memory (stand-in)"
    talk(server, ADA, stream, 1.0)
    talk(server, ADA, stream, 1.5, level=0)
    assert wait_for(lambda: talk(server, ADA, stream, 0.0)["live"]["state"] == "failed")
    engine.fail = None
    server.ui(ADA, "POST", f"/streams/{stream['id']}/end")
    env.wait_jobs()
    assert live._model is None  # let go of with the last stream, failed or not: the next recording loads it afresh

    # Bob's transcription runs on the registry's engine (nobody is recording), with his glossary.
    server.space(BOB) or server.code(BOB)
    server.space(BOB).config.update(glossary="Bob's project Kestrel, Dr Quill")
    heard: list[str | None] = []
    plain = engine.recognize

    def recognize(chunks, offsets_s, progress, cancelled):  # what the live text is recognized with
        heard.append(engine.context)
        return plain(chunks, offsets_s, progress, cancelled)

    engine.recognize = recognize
    engine.gate = threading.Event()
    try:
        his = phone_job(server, BOB)
        assert wait_for(lambda: status(server, BOB, his)["status"] == "running")
        assert wait_for(lambda: engine.context == "Bob's project Kestrel, Dr Quill")
        # Ada records again while his job has the engine. Her live text never runs on it while his
        # job does, with his glossary: with no GPU his job goes on with that engine as its own,
        # and her live text loads another (with a GPU, his job would make way).
        again = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's next call"}).json()
        talk(server, ADA, again, 1.0)
        talk(server, ADA, again, 1.5, level=0)
        assert wait_for(lambda: talk(server, ADA, again, 0.0)["live"]["state"] == "ready")
        assert status(server, BOB, his)["status"] == "running"
        hers = env.registry.loaded
        assert hers is not engine
        hers.recognize = lambda chunks, offsets_s, progress, cancelled: heard.append(hers.context) or type(hers).recognize(hers, chunks, offsets_s, progress, cancelled)
        talk(server, ADA, again, 1.0)
        talk(server, ADA, again, 1.5, level=0)
        assert wait_for(lambda: heard)
        assert "Bob's project Kestrel, Dr Quill" not in heard, heard
    finally:
        engine.gate.set()
        engine.recognize = plain
        server.ui(ADA, "POST", f"/streams/{again['id']}/end") if "again" in locals() else None
        env.wait_jobs()


# ---------------------------------------------------------------------------------------------
# I4: another person's running job holds up my live text for as long as it runs


def test_another_persons_long_job_doesnt_hold_up_my_live_text(cpu_shared):
    server, env = cpu_shared, cpu_shared.env
    server.code(ADA), server.code(BOB)
    phone_job(server, BOB, "b0b0b0b0b0b1")  # Bob's first job loads the engine
    env.wait_jobs()
    engine = env.registry.loaded
    engine.gate = threading.Event()  # his next one runs for as long as the test says (a long meeting)
    try:
        his = phone_job(server, BOB)
        assert wait_for(lambda: status(server, BOB, his)["status"] == "running")
        mine = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's call"}).json()
        talk(server, ADA, mine, 1.0)
        # Ada has no job of her own, and her live text sits at "loading" while Bob's job runs:
        # her page tells her somebody else's job is running, and when it ends.
        ready = wait_for(lambda: talk(server, ADA, mine, 0.0)["live"]["state"] == "ready", timeout=4)
        assert ready, talk(server, ADA, mine, 0.0)["live"]
    finally:
        engine.gate.set()
        server.ui(ADA, "POST", f"/streams/{mine['id']}/end") if "mine" in locals() else None
        env.wait_jobs()


def test_put_off_jobs_count_ahead_too_and_the_parked_ones_dont(tmp_path):
    """What waits for now runs before mine as soon as it may, so it counts; what waits for good
    (the server's own library's, on a server people sign in to) never runs, so it doesn't."""
    q = JobQueue(tmp_path / "jobs.db", runner=lambda job, progress, cancelled: {}, parked=lambda: {""}, held=lambda: {""})
    try:
        q.submit("s0", "r1", "fake-best", owner="")
        theirs = q.submit("s1", "r1", "fake-best", owner="ada")
        mine = q.submit("s2", "r1", "fake-best", owner="bob")
        assert q.ahead("bob")[mine["id"]] == 1
        q._put_off[theirs["id"]] = time.monotonic() + 60
        assert q.ahead("bob")[mine["id"]] == 1
    finally:
        q.close()


def test_owners_take_turns_and_each_ones_recap_and_slides_come_after_their_own_jobs(tmp_path):
    q = JobQueue(tmp_path / "jobs.db", runner=lambda job, progress, cancelled: {})
    try:
        q.submit("a1", "", "gemma", kind=RECAP, owner="ada")
        q.submit("a1", "r1", "slides", kind=SLIDES, owner="ada")
        q.submit("a1", "r1", "fake-best", owner="ada")
        for n in range(3):
            q.submit(f"b{n}", "r1", "fake-best", owner="bob")
        with q._lock:
            order = [(r["owner"], r["kind"]) for r in q._in_order()]
        assert order == [("ada", TRANSCRIBE), ("bob", TRANSCRIBE), ("ada", RECAP), ("bob", TRANSCRIBE), ("ada", SLIDES), ("bob", TRANSCRIBE)]
        # Whoever's job started last waits for the others' next one.
        with q._lock:
            q._db.execute("UPDATE jobs SET started_at=1 WHERE owner='bob' AND session_id='b0'")
            q._db.execute("INSERT INTO jobs (id, session_id, recording_id, model, kind, owner, status, progress, created_at, started_at, finished_at) "
                          "VALUES ('old', 'a0', 'r1', 'm', 'transcribe', 'ada', 'done', 1, 0, 2, 3)")
            assert [r["owner"] for r in q._in_order()][:2] == ["bob", "ada"]
    finally:
        q.close()


def test_the_single_user_queue_keeps_its_order(tmp_path):
    q = JobQueue(tmp_path / "jobs.db", runner=lambda job, progress, cancelled: {})
    try:
        q.submit("s1", "", "gemma", kind=RECAP)
        q.submit("s1", "r1", "slides", kind=SLIDES)
        q.submit("s1", "r1", "fake-best")
        q.submit("s2", "r1", "fake-best")
        with q._lock:
            assert [(r["session_id"], r["kind"]) for r in q._in_order()] == [("s1", TRANSCRIBE), ("s2", TRANSCRIBE), ("s1", RECAP), ("s1", SLIDES)]
    finally:
        q.close()


# ---------------------------------------------------------------------------------------------
# I3, the other half: no round of live text overlaps a job that has the engine


def test_no_live_round_is_heard_while_a_job_has_the_engine(tmp_path):
    from audiocool_desktop.engines.live import SharedLive

    class Registry:
        def touch(self):
            pass

    busy = [True]
    live = SharedLive(Registry(), wanted=lambda: None, detector=lambda: None, busy=lambda: busy[0])
    heard = []
    live._recognize = lambda chunks, offsets: heard.append(chunks) or []

    class Session:
        def take_in(self):
            heard.append("taken")
            return []

    live.step([Session()])
    assert heard == []  # nothing taken from the sessions, nothing recognized: it waits for the next round
    busy[0] = False
    live.step([Session()])
    assert heard == ["taken"]


# ---------------------------------------------------------------------------------------------
# I4: a running job of somebody else's makes way for a recording, and starts again beside it


def test_a_running_job_makes_way_for_somebody_elses_recording_and_starts_again_after_it(shared):
    """With a GPU. (With none, it goes on where it is: test_beside_the_live_text.py.)"""
    server, env = shared, shared.env
    server.code(ADA), server.code(BOB)
    phone_job(server, BOB, "b0b0b0b0b0b1")
    env.wait_jobs()
    engine = env.registry.loaded
    assert (engine.device, engine.gpu) == ("cuda", 0)
    engine.gate = threading.Event()
    try:
        his = phone_job(server, BOB)
        assert wait_for(lambda: status(server, BOB, his)["status"] == "running")
        mine = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's call"}).json()
        talk(server, ADA, mine, 1.0)
        assert wait_for(lambda: talk(server, ADA, mine, 0.0)["live"]["state"] == "ready", timeout=4)
        # It stopped on the live text's engine, which stays the live text's, and was done again,
        # from the start, with an engine of its own on the other GPU, during her recording.
        assert wait_for(lambda: status(server, BOB, his)["status"] == "done", 15)
        assert status(server, BOB, his)["error"] is None
        assert env.registry.loaded is engine and engine.unloads == 0
        assert [(m.gpu, m.unloads) for m in env.made if m is not engine and m.calls] == [(1, 1)]
        server.ui(ADA, "POST", f"/streams/{mine['id']}/end")
    finally:
        engine.gate.set()
        env.wait_jobs()


def test_a_running_job_goes_on_for_its_owners_own_recording(cpu_shared):
    """Decision 1: the recorder's own jobs wait; one of theirs that is running finishes, as on
    the single-user app, and their live text waits for it."""
    server, env = cpu_shared, cpu_shared.env
    server.code(BOB)
    phone_job(server, BOB, "b0b0b0b0b0b1")
    env.wait_jobs()
    engine = env.registry.loaded
    engine.gate = threading.Event()
    try:
        his = phone_job(server, BOB)
        assert wait_for(lambda: status(server, BOB, his)["status"] == "running")
        own = server.ui(BOB, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Bob's call"}).json()
        talk(server, BOB, own, 1.0)
        time.sleep(0.5)
        assert status(server, BOB, his)["status"] == "running"
        assert talk(server, BOB, own, 0.0)["live"]["state"] == "loading"
        engine.gate.set()
        assert wait_for(lambda: status(server, BOB, his)["status"] == "done")
        assert wait_for(lambda: talk(server, BOB, own, 0.0)["live"]["state"] == "ready")
        server.ui(BOB, "POST", f"/streams/{own['id']}/end")
    finally:
        engine.gate.set()
        env.wait_jobs()


# ---------------------------------------------------------------------------------------------
# I5: a phone's summary request keeps off the live text's GPU while somebody records


@pytest.mark.parametrize("shared", [[20000]], indirect=True)
def test_a_phones_summary_request_keeps_off_the_live_texts_gpu(shared):
    server, env = shared, shared.env
    make_ready(env.app.summaries)
    env.app.summaries._nvidia_smi = env.registry._nvidia_smi
    record(server, ADA)
    started = []
    plain = env.app.summaries._launcher
    env.app.summaries._launcher = lambda *a: started.append(a) or plain(*a)
    r = server.phone(BOB, "POST", "/reply", json={"prompt": "Say hello", "maxTokens": 8})
    # One GPU, and it is the live text's: the model isn't started on it; the phone asks again later.
    assert r.status_code == 503 and "try again shortly" in r.json()["error"], r.text
    assert started == []


@pytest.mark.parametrize("shared", [[20000, 20000]], indirect=True)
def test_a_phones_summary_request_beside_a_recording_goes_on_another_gpu(shared):
    server, env = shared, shared.env
    make_ready(env.app.summaries)
    env.app.summaries._nvidia_smi = env.registry._nvidia_smi
    record(server, ADA)
    device, live_gpu = env.app._live_place()
    assert device == "cuda" and live_gpu is not None
    r = server.phone(BOB, "POST", "/reply", json={"prompt": "Say hello", "maxTokens": 8})
    assert r.status_code == 200, r.text
    assert env.app.summaries.gpu is not None and env.app.summaries.gpu.cuda != live_gpu


# ---------------------------------------------------------------------------------------------
# I6: the summary model's prompt cache tells nobody how somebody else's prompt began


def test_on_a_server_people_sign_in_to_no_prompt_is_kept_for_the_next(server, env):
    assert env.app.summaries.keep_prompts is False


def test_a_request_says_not_to_keep_its_prompt_where_that_is_asked(tmp_path):
    for keep in (True, False):
        folder = tmp_path / str(keep)
        s = Summaries(folder / "summaries", launcher=fake_launcher(folder))
        make_ready(s)
        s.keep_prompts = keep
        try:
            s.reply("Say hello", 8)
        finally:
            s.close()
        asked = [r for r in requests(folder) if "messages" in r]
        assert asked and all(("cache_prompt" in r) != keep for r in asked), asked
        assert keep or all(r["cache_prompt"] is False for r in asked)


# ---------------------------------------------------------------------------------------------
# I7: the copy-in tool says whose a space is before it copies, and refuses another person's


def test_copy_in_refuses_a_space_somebody_else_has_signed_in_to(tmp_path):
    from test_review_regression import single_user

    old_home, old_library, folder = single_user(tmp_path)
    home, library = tmp_path / "home", tmp_path / "library"
    key = spaces_module.space_key(ISSUER, ADA["sub"])
    (home / spaces_module.SPACES / key).mkdir(parents=True)
    (home / spaces_module.SPACES / key / "space.json").write_text(json.dumps(
        {"version": 1, "issuer": ISSUER, "subject": ADA["sub"], "username": "colleague", "createdAt": 1, "seenAt": 2, "browserAt": 2}))
    assert spaces_module.whose(ISSUER, ADA["sub"], home)["username"] == "colleague"
    with pytest.raises(ValueError, match="colleague's, not ada's"):
        spaces_module.copy_in(ISSUER, ADA["sub"], old_home, old_library, home, library, username="ada")
    assert not (library / spaces_module.SPACES / key).exists()
    assert spaces_module.main(["copy-in", "--issuer", ISSUER, "--subject", ADA["sub"], "--username", "ada", "--from-home", str(old_home),
                               "--from-library", str(old_library), "--home", str(home), "--library", str(library)]) == 2
    # Their own name, or a space nobody has signed in to yet, is copied into.
    assert spaces_module.copy_in(ISSUER, ADA["sub"], old_home, old_library, home, library, username="colleague")["sessions"] == 1
    assert spaces_module.whose(ISSUER, BOB["sub"], home) is None
    assert spaces_module.copy_in(ISSUER, BOB["sub"], old_home, old_library, home, library, username="bob")["sessions"] == 1
