"""A server that many people sign in to and share (spaces.py): one person's recording holds up
their own jobs and nobody else's, and the jobs that go on beside it keep off the live text's model
and GPU; what each person sees of the queue and the models; finished jobs kept for each; the
glossary as each person's; the copy-in tool's issuer; models nobody but an admin has fetched;
codes and tokens that lapse; where Sign out goes; what a browser may keep; /mcp's own address.
The people are test_spaces.py's invented ones; the GPUs are stand-ins."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from audiocool_desktop import gpus, models_cache
from audiocool_desktop import spaces as spaces_module
from audiocool_desktop.app import App
from audiocool_desktop.config import PERSONAL, Config, PersonConfig
from audiocool_desktop.engines import ModelSpec, Registry
from audiocool_desktop.engines.fake import EnergyDetector, FakeEngine
from audiocool_desktop.jobs import JobQueue, PutOff
from audiocool_desktop.server import SIGNOUT_URL, create_app, signout_address
from audiocool_desktop.spaces import DAY_MS, canonical_issuer, copy_in, lapse_days, space_key
from audiocool_desktop.summaries import NoRoom, Summaries
from conftest import PEOPLE, Env, aac_bytes, pcm, phone_session, wait_for
from standins import FakeEmbedder, FakeReader
from test_auth import ADMINS, ISSUER, token
from test_spaces import ADA, BOB, BOSS, SID, Server, server  # noqa: F401 (server is a fixture)

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------------------------
# Stand-ins: engines made for each place they are asked for, and GPUs


class Made(FakeEngine):
    """A fake engine of a model, one for each time the model is made: it says where it was made
    (``torch_device``), how often it was unloaded and which glossary it heard each time."""

    def __init__(self, model_id: str, name: str, device: str, made: list):
        super().__init__(model_id, name, device)
        self.unloads, self.context, self.contexts = 0, None, []
        made.append(self)

    def unload(self) -> None:
        self.unloads += 1

    def transcribe_file(self, path, progress=lambda f, phase=None: None, cancelled=lambda: False):
        self.contexts.append(self.context)
        return super().transcribe_file(path, progress, cancelled)


class SharedEnv(Env):
    """The app as it is made to run: live text from the registry's own loaded model (App's
    default_live, with the stand-in speech detector), on stand-in GPUs (``free``: each one's
    free memory in MiB; None: nvidia-smi can't say), with engines made for each place."""

    def __init__(self, tmp_path: Path, free: list[int] | None = None, cuda: bool = True, repos: dict | None = None):
        self.free, self.made, self.repos = free, [], repos or {}
        super().__init__(tmp_path, cuda=cuda)

    def open(self) -> None:
        from test_summaries import fake_launcher

        self.config = Config(self.home, library=self.library)
        specs = [ModelSpec(mid, name, f"{name} for tests", "cuda", (lambda dev, mid=mid, name=name: Made(mid, name, dev, self.made)),
                           repos=self.repos.get(mid, ()))
                 for mid, name in (("fake-best", "Fake best"), ("fake-fast", "Fake fast"), ("fake-big", "Fake big"))]
        smi = None if self.free is None else (lambda: [gpus.Gpu(i, i, f"GPU-{i}", free, 24576) for i, free in enumerate(self.free)])
        self.registry = Registry(specs, cuda=self.cuda, nvidia_smi=smi)
        summaries = Summaries(self.tmp / "summaries", launcher=fake_launcher(self.tmp))
        self.reader, self.embedder = FakeReader(PEOPLE), FakeEmbedder()
        self.app = App(self.config, self.registry, summaries=summaries, live=True, reader=self.reader, embedder=self.embedder)
        self.live = self.app.streams.live
        self.app.streams.tick_s = 0.02
        self.client = TestClient(create_app(self.app))
        self.remote = TestClient(create_app(self.app), client=("192.168.1.77", 40000))


@pytest.fixture
def detector(monkeypatch):
    # The app's live text hears with Silero; the stand-in hears a tone as speech.
    monkeypatch.setattr("audiocool_desktop.engines.vad.StreamDetector", EnergyDetector)


def record(server: Server, who: dict) -> dict:
    """Starts a recording from the browser and has its live text loaded."""
    made = server.ui(who, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "A call"})
    assert made.status_code == 201, made.text
    stream = made.json()
    talk(server, who, stream, 1.0)
    assert wait_for(lambda: talk(server, who, stream, 0.0)["live"]["state"] == "ready"), talk(server, who, stream, 0.0)
    return stream


def talk(server: Server, who: dict, stream: dict, seconds: float, level: float = 0.3) -> dict:
    """Sends ``seconds`` of a tone (``level`` 0: of silence) into a stream (none: a keep-alive);
    its state comes back."""
    offset = server.ui(who, "PATCH", f"/streams/{stream['id']}").json()["offset"]
    r = server.ui(who, "PATCH", f"/streams/{stream['id']}", params={"offset": offset},
                  content=pcm(seconds, level, sr=16000) if seconds else b"")
    assert r.status_code == 200, r.text
    return r.json()


def phone_job(server: Server, who: dict, sid: str = SID) -> dict:
    """What the phone does, up to its job: the session, its audio and the ask to transcribe it."""
    data = aac_bytes(server.env.tmp, 1.0)
    assert server.phone(who, "PUT", f"/sessions/{sid}", json={"session": phone_session(sid, title="Mine"),
                                                              "files": {"recording-1.m4a": len(data)}}).status_code == 200
    assert server.phone(who, "PUT", f"/sessions/{sid}/files/recording-1.m4a", content=data).status_code == 204
    (job,) = server.phone(who, "POST", f"/sessions/{sid}/transcribe").json()["jobs"]
    return job


def status(server: Server, who: dict, job: dict) -> dict:
    return {j["id"]: j for j in server.ui(who, "GET", "/jobs").json()["jobs"]}[job["id"]]


@pytest.fixture
def shared(tmp_path, detector, request):
    free = getattr(request, "param", [20000, 10000])
    env = SharedEnv(tmp_path, free=free, cuda=free is not False)
    server = Server(env)
    yield server
    server.close()
    env.close()


# ---------------------------------------------------------------------------------------------
# R3: only the recorder's own jobs wait, and the others keep off the live text's model


def test_my_own_recording_holds_my_jobs_and_nobody_elses(server, env):
    made = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's call"})
    assert made.status_code == 201
    hers = phone_job(server, ADA, "adadadadadad")
    his = phone_job(server, BOB)
    assert wait_for(lambda: status(server, BOB, his)["status"] == "done")
    time.sleep(0.5)
    assert status(server, ADA, hers)["status"] == "queued"  # hers waits for her recording, as on the phone
    server.ui(ADA, "POST", f"/streams/{made.json()['id']}/end")
    env.wait_jobs()
    assert status(server, ADA, hers)["status"] == "done"


def test_beside_somebody_elses_recording_a_job_has_a_gpu_of_its_own(shared):
    env = shared.env
    stream = record(shared, ADA)
    live = env.registry.loaded
    assert (live.id, live.gpu) == ("fake-best", 0)  # the live text is the default model, on the GPU with the most free
    job = phone_job(shared, BOB)
    assert wait_for(lambda: status(shared, BOB, job)["status"] == "done", 15), status(shared, BOB, job)
    (his,) = [m for m in env.made if m.calls]
    assert his is not live and (his.gpu, his.unloads) == (1, 1)  # the other GPU, let go of when the job was done
    assert env.registry.loaded is live and live.unloads == 0  # the live text's model was never taken from it
    # The live text goes on as it was: a phrase, and the silence that ends it, make a line.
    talk(shared, ADA, stream, 1.0)
    talk(shared, ADA, stream, 1.5, level=0)
    assert wait_for(lambda: bool(env.app.streams.all()[0].lines))
    shared.ui(ADA, "POST", f"/streams/{stream['id']}/end")
    env.wait_jobs()


@pytest.mark.parametrize("shared", [[20000]], indirect=True)
def test_with_one_gpu_a_job_beside_a_recording_runs_on_the_processor(shared):
    env = shared.env
    stream = record(shared, ADA)
    live = env.registry.loaded
    job = phone_job(shared, BOB)
    assert wait_for(lambda: status(shared, BOB, job)["status"] == "done", 15)
    done = status(shared, BOB, job)
    assert env.app.jobs.get(job["id"])["device"] == "cpu"  # (the queue's own record)
    assert done["device"] is None and "record" not in (done["info"] or "").lower()  # he is told nothing of anybody's recording
    assert env.registry.loaded is live and live.unloads == 0
    shared.ui(ADA, "POST", f"/streams/{stream['id']}/end")
    env.wait_jobs()


@pytest.mark.parametrize("shared", [False], indirect=True)
def test_where_the_live_text_has_the_processor_a_transcription_beside_it_runs_there_too(shared):
    """Decision 1 on a server with no GPU (the owner, 2026-12-12): the job goes on, even if the
    live text lags. More in test_beside_the_live_text.py."""
    env = shared.env
    stream = record(shared, ADA)
    live = env.registry.loaded
    assert live.device == "cpu"
    job = phone_job(shared, BOB)
    assert wait_for(lambda: status(shared, BOB, job)["status"] == "done", 15), status(shared, BOB, job)
    assert [(m.device, m.unloads) for m in env.made if m.calls] == [("cpu", 1)]  # an engine of its own, let go of after
    assert env.registry.loaded is live and live.unloads == 0
    shared.ui(ADA, "POST", f"/streams/{stream['id']}/end")
    env.wait_jobs()


def test_the_live_text_waits_only_for_a_job_that_has_its_model(shared):
    env, app = shared.env, shared.env.app
    app._running_apart = False
    assert not app.streams.live._busy()
    app.jobs._running, app.jobs._running_kind = "x", "transcribe"  # a job is running: one that has the registry's model holds the live text up
    try:
        assert app.streams.live._busy()
        app._running_apart = True  # one that runs apart doesn't
        assert not app.streams.live._busy()
    finally:
        app.jobs._running, app.jobs._running_kind, app._running_apart = None, None, False


def test_a_job_runs_apart_only_beside_somebody_elses_recording(shared):
    app = shared.env.app
    stream = record(shared, ADA)
    ada, bob = space_key(ISSUER, ADA["sub"]), space_key(ISSUER, BOB["sub"])
    seen = {}

    def runs(job, progress, cancelled):
        seen[job["owner"]] = app._apart
        return {}

    app._do_job = runs
    app.run_job({"owner": bob}, None, None)
    app.run_job({"owner": ada}, None, None)
    assert seen == {bob: True, ada: False} and app._running_apart is False
    del app._do_job
    shared.ui(ADA, "POST", f"/streams/{stream['id']}/end")


def test_a_job_put_off_goes_back_as_it_was_and_the_others_go_on(tmp_path):
    tries: dict[str, int] = {}

    def runner(job, progress, cancelled):
        tries[job["id"]] = tries.get(job["id"], 0) + 1
        if job["sessionId"] == "first" and tries[job["id"]] == 1:
            raise PutOff("no room", seconds=0.3)
        return {}

    q = JobQueue(tmp_path / "jobs.db", runner)
    first = q.submit("first", "r1", "m")
    second = q.submit("second", "r1", "m")
    q.start()
    try:
        assert wait_for(lambda: q.get(second["id"])["status"] == "done")
        assert q.get(first["id"])["status"] in ("queued", "running", "done")
        assert wait_for(lambda: q.get(first["id"])["status"] == "done")
        assert tries == {first["id"]: 2, second["id"]: 1} and q.get(first["id"])["error"] is None
    finally:
        q.close()


def test_the_queue_holds_the_jobs_of_the_owners_it_is_told_of(tmp_path):
    held = {"ada"}
    q = JobQueue(tmp_path / "jobs.db", lambda job, progress, cancelled: {}, held=lambda: held)
    hers, his = q.submit("s", "r1", "m", owner="ada"), q.submit("s", "r1", "m", owner="bob")
    # Hers is held, and counts ahead of his all the same (it runs first once she stops recording),
    # so that his count says nothing of her starting or stopping.
    assert q.ahead("ada") == {hers["id"]: 0} and q.ahead("bob") == {his["id"]: 1}
    q.start()
    try:
        assert wait_for(lambda: q.get(his["id"])["status"] == "done")
        time.sleep(0.3)
        assert q.get(hers["id"])["status"] == "queued"
        held.clear()
        assert wait_for(lambda: q.get(hers["id"])["status"] == "done")
    finally:
        q.close()


def test_a_place_apart_doesnt_share_the_gpu_of_the_live_text():
    smi = [gpus.Gpu(0, 0, "GPU-0", 20000, 24576), gpus.Gpu(1, 1, "GPU-1", 9000, 24576)]
    registry = Registry([], cuda=True, nvidia_smi=lambda: smi)
    gpu_model = ModelSpec("g", "G", "", "cuda", lambda dev: None, gpu_mib=8000)
    big = ModelSpec("b", "B", "", "cuda", lambda dev: None, gpu_mib=16000)
    only_gpu = ModelSpec("p", "P", "", "cuda", lambda dev: None, gpu_mib=16000, gpu_only=True)
    cpu_model = ModelSpec("c", "C", "", "cpu", lambda dev: None)
    assert registry.place_apart(gpu_model, "cuda", 0) == "cuda:1"
    assert registry.place_apart(gpu_model, "cuda", 1) == "cuda:0"
    assert registry.place_apart(big, "cuda", 0) == "cpu"  # the other GPU hasn't room for it
    assert registry.place_apart(gpu_model, "cuda", None) == "cpu"  # which GPU is the live text's can't be told
    assert registry.place_apart(only_gpu, "cuda", 0) is None  # no GPU of its own, and it runs nowhere else
    assert registry.place_apart(cpu_model, "cuda", 0) == "cpu"
    assert registry.place_apart(cpu_model, "cpu") == "cpu"  # beside the live text, sharing the processor (decision 1)
    assert registry.place_apart(gpu_model, "cpu") == "cuda:0"


class Running:
    def poll(self):
        return None


def test_the_summary_model_beside_a_recording_keeps_off_its_gpu(tmp_path):
    smi = [gpus.Gpu(0, 0, "GPU-0", 20000, 24576), gpus.Gpu(1, 1, "GPU-1", 18000, 24576)]
    summaries = Summaries(tmp_path, launcher=lambda *a: None, nvidia_smi=lambda: smi)
    assert summaries._away_from(("cuda", 0)).index == 1 and summaries._away_from(("cuda", 1)).index == 0
    assert summaries._away_from(("cpu", None)) is None  # the live text is on the processor: as usual
    # Running already (a phone's reply started it): on the other GPU it stays; on the same one it can't.
    summaries._proc, summaries.gpu = Running(), smi[1]
    try:
        assert summaries._away_from(("cuda", 0)) is smi[1]
        with pytest.raises(NoRoom):
            summaries._away_from(("cuda", 1))
    finally:
        summaries._proc = None


def test_the_summary_model_with_no_other_gpu_says_so(tmp_path):
    one = [gpus.Gpu(0, 0, "GPU-0", 24000, 24576)]
    summaries = Summaries(tmp_path, launcher=lambda *a: None, nvidia_smi=lambda: one)
    for beside in (("cuda", 0), ("cuda", None)):
        with pytest.raises(NoRoom):
            summaries._away_from(beside)
    unknown = Summaries(tmp_path, launcher=lambda *a: None, nvidia_smi=lambda: None)
    with pytest.raises(NoRoom):
        unknown._away_from(("cuda", 0))


# ---------------------------------------------------------------------------------------------
# R6: a person's own jobs, how many are ahead, and the models' status for admins


def test_a_waiting_job_says_how_many_are_ahead_of_it_and_nothing_of_whose(server, env):
    env.app.jobs.stop()
    try:
        hers = phone_job(server, ADA, "adadadadadad")
        his = phone_job(server, BOB)
        mine = server.ui(BOB, "GET", "/jobs").json()["jobs"]
        assert [j["id"] for j in mine] == [his["id"]] and mine[0]["ahead"] == 1  # hers is first, and not shown
        assert hers["id"] not in json.dumps(mine)
        assert server.ui(ADA, "GET", "/jobs").json()["jobs"][0]["ahead"] == 0
    finally:
        env.app.jobs.start()
    env.wait_jobs()
    assert "ahead" not in server.ui(BOB, "GET", "/jobs").json()["jobs"][0]  # done: nothing is ahead of it


def test_the_single_user_jobs_list_is_as_it_was(env):
    env.app.jobs.stop()
    env.sync_with_audio()
    env.client.post("/api/v1/sessions/a1b2c3d4e5f6/transcribe", headers=env.auth, json={})
    (job,) = env.ui("GET", "/jobs").json()["jobs"]
    assert "ahead" not in job and "owner" not in job


def test_only_an_admin_sees_what_the_models_are_doing(server, env):
    env.app.summaries.last_seconds = 12.5
    for who, sees in ((BOB, False), (BOSS, True)):
        summaries = server.ui(who, "GET", "/summaries").json()
        assert ("lastSeconds" in summaries and "running" in summaries) is sees and summaries["state"]
        models = server.ui(who, "GET", "/info").json()["models"]
        assert all(("loaded" in m) is sees for m in models) and all("status" in m for m in models)
    assert server.ui(BOSS, "GET", "/summaries").json()["lastSeconds"] == 12.5
    # The single-user app has it all, as before.
    assert env.ui("GET", "/summaries").json()["lastSeconds"] == 12.5
    assert all("loaded" in m for m in env.ui("GET", "/info").json()["models"])


# ---------------------------------------------------------------------------------------------
# R7: finished jobs kept for each owner


def test_finished_jobs_are_kept_for_each_owner_apart(tmp_path, monkeypatch):
    from audiocool_desktop import jobs as jobs_module

    monkeypatch.setattr(jobs_module, "KEEP_FINISHED", 2)
    q = JobQueue(tmp_path / "jobs.db", lambda job, progress, cancelled: {})
    q.start()
    try:
        hers = [q.submit(f"a{n}", "r1", "m", owner="ada")["id"] for n in range(3)]
        assert q.wait_idle()
        for n in range(5):
            q.submit(f"b{n}", "r1", "m", owner="bob")
            assert q.wait_idle()
        q.submit("x", "r1", "m")
        assert q.wait_idle()
        assert [j["id"] for j in q.all(owner="ada")] == hers[:0:-1]  # her last two, whatever Bob did
        assert len(q.all(owner="bob")) == 2 and len(q.all(owner="")) == 1
    finally:
        q.close()


# ---------------------------------------------------------------------------------------------
# R8: the glossary is each person's


def test_a_persons_glossary_is_theirs_and_given_to_their_jobs_alone(tmp_path, detector):
    env = SharedEnv(tmp_path, free=None, cuda=False)
    env.config.update(glossary="The server's own words")
    server = Server(env)
    try:
        assert "glossary" in PERSONAL
        server.code(ADA), server.code(BOB)
        server.space(ADA).config.update(glossary="Ada's words, Kestrel")
        assert server.space(BOB).config.glossary is None and server.space(ADA).config.glossary == "Ada's words, Kestrel"
        for who, sid in ((ADA, "adadadadadad"), (BOB, SID)):
            phone_job(server, who, sid)
            env.wait_jobs()
        engine = env.registry.loaded
        assert engine.contexts == ["Ada's words, Kestrel", None] and engine.context is None  # and none left for the next
    finally:
        server.close()
        env.close()


def test_the_single_user_engine_keeps_the_glossary_it_was_made_with(tmp_path, detector):
    env = SharedEnv(tmp_path, free=None, cuda=False)
    try:
        env.sync_with_audio()
        env.client.post("/api/v1/sessions/a1b2c3d4e5f6/transcribe", headers=env.auth, json={"model": "fake-best"})
        env.wait_jobs()
        engine = env.registry.loaded
        engine.context = "made with it"
        env.client.post("/api/v1/sessions/a1b2c3d4e5f6/transcribe", headers=env.auth, json={"model": "fake-best"})
        env.wait_jobs()
        assert engine.contexts[-1] == "made with it" and engine.context == "made with it"
    finally:
        env.close()


def test_copy_in_carries_the_glossary_into_the_space(tmp_path):
    home, library = tmp_path / "single", tmp_path / "single-library"
    Config(home, library=library).update(glossary="Ada Lovelace, Kestrel", yourName="Ada")
    library.mkdir(parents=True, exist_ok=True)
    report = copy_in(ISSUER, ADA["sub"], home, library, tmp_path / "server", tmp_path / "server-library")
    assert "glossary" in report["settings"]
    config = PersonConfig(Path(report["home"]), Path(report["library"]), system=Config(tmp_path / "server"))
    assert config.glossary == "Ada Lovelace, Kestrel"


def test_a_person_sets_their_own_glossary_on_their_settings_page(server, env):
    assert server.ui(ADA, "GET", "/settings").json()["glossary"] is None
    saved = server.ui(ADA, "PUT", "/settings", json={"glossary": "  Kestrel, Zephyr "})
    assert saved.status_code == 200 and saved.json()["glossary"] == "Kestrel, Zephyr"
    assert server.space(ADA).config.glossary == "Kestrel, Zephyr" and env.app.config.glossary is None  # hers, not the server's
    assert server.ui(BOB, "GET", "/settings").json()["glossary"] is None  # and nobody else's
    assert server.ui(ADA, "PUT", "/settings", json={"glossary": 7}).status_code == 400
    assert server.ui(ADA, "PUT", "/settings", json={"glossary": "x" * 4001}).status_code == 400
    assert server.space(ADA).config.glossary == "Kestrel, Zephyr"
    assert server.ui(ADA, "PUT", "/settings", json={"glossary": None}).json()["glossary"] is None
    assert "glossary" not in json.loads((server.space(ADA).home / "config.json").read_text())


def test_the_single_user_settings_are_as_they_were_without_a_glossary(env):
    env.app.config.update(glossary="From config.json")
    assert "glossary" not in env.ui("GET", "/settings").json()
    env.ui("PUT", "/settings", json={"glossary": "Not taken"})
    assert env.app.config.glossary == "From config.json"


def test_the_page_is_told_the_key_of_the_persons_space(server):
    for path in ("/info", "/settings"):
        assert server.ui(ADA, "GET", path).json()["signedIn"]["key"] == space_key(ISSUER, ADA["sub"])
    assert server.ui(BOB, "GET", "/info").json()["signedIn"]["key"] == space_key(ISSUER, BOB["sub"])


# ---------------------------------------------------------------------------------------------
# R10: the copy-in tool


def test_an_issuer_with_or_without_its_slash_is_the_same_space(server, env, tmp_path):
    assert canonical_issuer(ISSUER + "/") == canonical_issuer(ISSUER) == ISSUER
    assert space_key(ISSUER + "/", ADA["sub"]) == space_key(ISSUER, ADA["sub"])
    single = tmp_path / "single"
    Config(single, library=tmp_path / "single-library")
    (tmp_path / "single-library").mkdir(exist_ok=True)
    for typed in (ISSUER + "/", ISSUER):
        report = copy_in(typed, ADA["sub"], single, tmp_path / "single-library", env.home, env.library)
        assert report["key"] == space_key(ISSUER, ADA["sub"])
    # And the space sign-in reaches is that one.
    server.code(ADA)
    assert server.space(ADA).key == report["key"]
    assert json.loads((env.home / "spaces" / report["key"] / "space.json").read_text())["issuer"] == ISSUER


def run_tool(*args: str, env: dict, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "audiocool_desktop.spaces", *args], capture_output=True, text=True, env=env, cwd=cwd, timeout=60)


def test_the_copy_in_tool_needs_nothing_but_the_folders_and_the_servers_issuer(tmp_path):
    single, single_library = tmp_path / "single", tmp_path / "single-library"
    Config(single, library=single_library).update(glossary="Kestrel")
    folder = single_library / "2026-01-01_10-00_a1b2c3d4e5f6"
    folder.mkdir(parents=True)
    (folder / "session.json").write_text(json.dumps(phone_session(SID, title="Mine")))
    home, library, empty, work = tmp_path / "home", tmp_path / "library", tmp_path / "nobodys-home", tmp_path / "work"
    for each in (empty, work):
        each.mkdir()
    # As in a pod: no home of its own to write to, no network, no models, only the folders.
    bare = {"PATH": "/usr/bin:/bin", "HOME": str(empty), "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1",
            "HF_HUB_OFFLINE": "1", "AUDIOCOOL_OIDC_ISSUER": ISSUER}
    folders = ["--from-home", str(single), "--from-library", str(single_library), "--home", str(home), "--library", str(library)]
    done = run_tool("copy-in", "--subject", ADA["sub"], *folders, env=bare, cwd=work)
    assert done.returncode == 0, done.stderr
    report = json.loads(done.stdout)
    assert report["key"] == space_key(ISSUER, ADA["sub"]) and report["sessions"] == 1 and not report["existed"]
    assert "Made the space" in done.stderr
    assert list(empty.iterdir()) == [] and list(work.iterdir()) == []  # nothing written anywhere else
    # Again, with the issuer typed with its slash: the same space, which it says is there.
    again = run_tool("copy-in", "--issuer", ISSUER + "/", "--subject", ADA["sub"], *folders, env=bare, cwd=work)
    assert again.returncode == 0, again.stderr
    assert json.loads(again.stdout)["existed"] and json.loads(again.stdout)["sessions"] == 0
    assert "was there already" in again.stderr
    # An issuer that isn't the server's is refused, and so is none at all.
    other = run_tool("copy-in", "--issuer", "https://sso.example.com/realms/other", "--subject", ADA["sub"], *folders, env=bare, cwd=work)
    assert other.returncode == 2 and "isn't the server's" in other.stderr
    none = run_tool("key", "--subject", ADA["sub"], env={k: v for k, v in bare.items() if k != "AUDIOCOOL_OIDC_ISSUER"}, cwd=work)
    assert none.returncode == 2 and "--issuer" in none.stderr
    key = run_tool("key", "--issuer", ISSUER + "/", "--subject", ADA["sub"], env=bare, cwd=work)
    assert key.stdout.strip() == report["key"]


# ---------------------------------------------------------------------------------------------
# R11: nobody but an admin has the server fetch a model


@pytest.fixture
def fetching(tmp_path, detector, monkeypatch):
    env = SharedEnv(tmp_path, free=None, cuda=False, repos={"fake-big": ("example/fake-big",), "fake-best": ("example/fake-best",)})
    monkeypatch.setattr(models_cache, "status", lambda repos: "missing" if "example/fake-big" in repos else "ready")
    server = Server(env)
    yield server
    server.close()
    env.close()


def test_a_person_chooses_among_the_models_the_server_has(fetching):
    server, env = fetching, fetching.env
    phone_job(server, BOB)
    env.wait_jobs()
    for asked in (server.ui(BOB, "POST", f"/sessions/{SID}/transcribe", json={"model": "fake-big"}),
                  server.ui(BOB, "POST", f"/sessions/{SID}/transcribe", json={"model": "fake-big", "hear": "both"}),
                  server.phone(BOB, "POST", f"/sessions/{SID}/transcribe", json={"model": "fake-big"}),
                  server.ui(BOB, "PUT", "/settings", json={"defaultModel": "fake-big"})):
        assert asked.status_code == 400 and "isn't on this server" in asked.json()["error"], asked.text
    assert server.ui(BOB, "POST", f"/sessions/{SID}/transcribe", json={"model": "fake-fast"}).status_code == 200
    assert server.ui(BOB, "PUT", "/settings", json={"defaultModel": "fake-fast"}).status_code == 200
    env.wait_jobs()
    assert not [m for m in env.made if m.id == "fake-big" and m.calls]


def test_a_job_doesnt_fetch_a_model_nobody_may_have_fetched(fetching):
    server, env = fetching, fetching.env
    server.code(BOB)
    server.space(BOB).config.update(defaultModel="fake-big")  # chosen before the model went, say
    server.space(BOB).app.registry.preferred_default = "fake-big"
    job = phone_job(server, BOB)
    env.wait_jobs()
    done = status(server, BOB, job)
    assert done["status"] == "error" and "isn't on this server" in done["error"]
    assert not [m for m in env.made if m.id == "fake-big" and m.calls]


def test_an_admin_may_have_a_model_fetched(fetching):
    server, env = fetching, fetching.env
    phone_job(server, BOSS)
    env.wait_jobs()
    (job,) = server.ui(BOSS, "POST", f"/sessions/{SID}/transcribe", json={"model": "fake-big"}).json()["jobs"]
    env.wait_jobs()
    assert status(server, BOSS, job)["status"] == "done"
    # It is the server's now (its job has fetched it): anybody may choose it.
    phone_job(server, BOB)
    env.wait_jobs()
    assert server.ui(BOB, "POST", f"/sessions/{SID}/transcribe", json={"model": "fake-big"}).status_code == 200


def test_the_single_user_app_fetches_what_it_is_asked_for(tmp_path, detector, monkeypatch):
    env = SharedEnv(tmp_path, free=None, cuda=False, repos={"fake-big": ("example/fake-big",)})
    monkeypatch.setattr(models_cache, "status", lambda repos: "missing")
    try:
        env.sync_with_audio()
        env.wait_jobs()
        r = env.client.post("/api/v1/sessions/a1b2c3d4e5f6/transcribe", headers=env.auth, json={"model": "fake-big"})
        assert r.status_code == 202
        env.wait_jobs()
        assert [m for m in env.made if m.id == "fake-big" and m.calls]
    finally:
        env.close()


# ---------------------------------------------------------------------------------------------
# Decision 6: codes and tokens lapse


def aged(server: Server, who: dict, days: float) -> None:
    """Has the person's last browser sign-in be ``days`` ago."""
    space = server.space(who)
    space.profile["browserAt"] = int(time.time() * 1000) - int(days * DAY_MS)


def test_a_code_and_a_token_lapse_after_days_without_a_browser_sign_in(server, env, caplog):
    caplog.set_level(logging.INFO, logger="audiocool_desktop.server")
    code = server.code(ADA)
    agent = server.ui(ADA, "POST", "/agents/token").json()["token"]
    assert server.phone(code, "GET", "/sessions").status_code == 200
    aged(server, ADA, 31)
    wrong = server.phone("ABCDEFGHJKMNPQRS", "GET", "/sessions")
    lapsed = server.phone(code, "GET", "/sessions")
    assert lapsed.status_code == 401 and lapsed.content == wrong.content and lapsed.headers.get("www-authenticate") == wrong.headers.get("www-authenticate")
    assert server.rpc(agent, "tools/list").status_code == 401
    assert "has lapsed" in caplog.text and "browser" in caplog.text
    # Signing in through the browser again makes them work again.
    assert server.ui(ADA, "GET", "/info").status_code == 200
    assert server.phone(code, "GET", "/sessions").status_code == 200 and server.rpc(agent, "tools/list").status_code == 200
    # Within the days, nothing lapses.
    aged(server, ADA, 29)
    assert server.phone(code, "GET", "/sessions").status_code == 200


def test_the_settings_page_says_when_they_lapse(server):
    before = int(time.time() * 1000)
    signed = server.ui(ADA, "GET", "/settings").json()["signedIn"]
    assert before + 30 * DAY_MS <= signed["codesLapseAt"] <= int(time.time() * 1000) + 30 * DAY_MS
    assert "codesLapseAt" in server.ui(ADA, "GET", "/info").json()["signedIn"]


def test_no_lapse_by_days_with_none_set(env, caplog):
    server = Server(env, tokens_lapse_days=0)
    try:
        code = server.code(ADA)
        aged(server, ADA, 400)
        assert server.phone(code, "GET", "/sessions").status_code == 200
        assert server.ui(ADA, "GET", "/settings").json()["signedIn"]["codesLapseAt"] is None
    finally:
        server.close()


def test_a_refused_browser_sign_in_stops_the_code_and_token_at_once(server, env):
    code = server.code(ADA)
    agent = server.ui(ADA, "POST", "/agents/token").json()["token"]
    # (Refused by a token of a second before the one that lets them in again: one of the same
    # second as the refused one doesn't end a refusal.)
    left = {**ADA, "groups": ["/other-team"], "iat": int(time.time()) - 1}
    assert server.ui(left, "GET", "/info").status_code == 403
    assert server.phone(code, "GET", "/sessions").status_code == 401 and server.rpc(agent, "tools/list").status_code == 401
    refused_at = json.loads((server.space(ADA).home / "space.json").read_text())["refusedAt"]
    assert refused_at  # written down at once
    # Somebody refused who never had a space gets none.
    stranger = {"sub": "4c1d0f7e-0000-4000-8000-000000000000", "preferred_username": "stranger", "groups": []}
    assert server.ui(stranger, "GET", "/info").status_code == 403
    assert server.spaces.get(space_key(ISSUER, stranger["sub"])) is None
    # Back in the group, a browser sign-in makes them work again.
    assert server.ui(ADA, "GET", "/info").status_code == 200
    assert server.phone(code, "GET", "/sessions").status_code == 200 and server.rpc(agent, "tools/list").status_code == 200


def test_only_a_browser_sign_in_keeps_codes_from_lapsing(server, env):
    from test_auth import settings

    code = server.code(ADA)
    server.verifier.settings = settings(clients=("audiocool", "audiocool-cli"))
    aged(server, ADA, 31)
    cli = {**ADA, "azp": "audiocool-cli"}
    assert server.client.get("/ui/api/info", headers={"Authorization": f"Bearer {token(**cli)}"}).status_code == 200
    assert server.phone(code, "GET", "/sessions").status_code == 401  # a script's token isn't a browser sign-in
    # Nor does a refusal of a script's token stop them.
    server.ui(ADA, "GET", "/info")
    assert server.client.get("/ui/api/info", headers={"Authorization": f"Bearer {token(**{**cli, 'groups': []})}"}).status_code == 403
    assert server.phone(code, "GET", "/sessions").status_code == 200


def test_signing_in_doesnt_write_to_disk_on_every_request(server, monkeypatch):
    server.code(ADA)
    writes = []
    real = spaces_module._write_profile
    monkeypatch.setattr(spaces_module, "_write_profile", lambda home, profile: (writes.append(home), real(home, profile)))
    for _ in range(20):
        assert server.ui(ADA, "GET", "/info").status_code == 200
    assert writes == []
    # But a sign-in that makes a lapsed code work again is written down at once.
    aged(server, ADA, 31)
    server.ui(ADA, "GET", "/info")
    assert len(writes) == 1
    assert json.loads((server.space(ADA).home / "space.json").read_text())["browserAt"] > int(time.time() * 1000) - 60_000


def test_the_owner_or_an_admin_can_still_take_them_back(server):
    code = server.code(ADA)
    key = space_key(ISSUER, ADA["sub"])
    assert server.ui(BOSS, "POST", f"/admin/accounts/{key}/pairing").status_code == 200
    assert server.phone(code, "GET", "/sessions").status_code == 401


def test_lapse_days_are_checked():
    assert lapse_days(None) == lapse_days("") == 30 and lapse_days("0") == 0 and lapse_days(" 7.5 ") == 7.5
    for bad in ("-1", "thirty", "nan", "inf"):
        with pytest.raises(ValueError):
            lapse_days(bad)


# ---------------------------------------------------------------------------------------------
# R1: where Sign out goes; R9: what a browser keeps; /mcp's own address


def test_sign_out_goes_where_the_deployment_says(env):
    plain = Server(env)
    try:
        assert plain.ui(ADA, "GET", "/info").json()["signedIn"]["signOutUrl"] == SIGNOUT_URL == "/oauth2/sign_out"
    finally:
        plain.close()
    there = "/oauth2/sign_out?rd=https%3A%2F%2Fsso.example.com%2Frealms%2Fexample%2Fprotocol%2Fopenid-connect%2Flogout"
    server = Server(env, signout=there)
    try:
        for path in ("/info", "/settings"):
            assert server.ui(ADA, "GET", path).json()["signedIn"]["signOutUrl"] == there
    finally:
        server.close()
    assert env.ui("GET", "/info").json()["signedIn"] is None  # nothing of it on the single-user app


def test_a_sign_out_address_is_checked():
    assert signout_address(None) == signout_address(" ") == SIGNOUT_URL
    good = ("/oauth2/sign_out?rd=%2F", "https://sso.example.com/realms/example/protocol/openid-connect/logout?client_id=audiocool")
    for each in good:
        assert signout_address(each) == each
    for bad in ("javascript:alert(1)", "//elsewhere.example.com/", "oauth2/sign_out", "/a b", "/\\\\elsewhere.example.com",
                "https://user:pw@sso.example.com/", "ftp://sso.example.com/", "/oauth2/\nsign_out"):
        with pytest.raises(ValueError):
            signout_address(bad)


def test_signed_in_a_browser_keeps_nothing_of_anybodys(server, env):
    server.sync(ADA, notes=[{"id": "n1", "text": "A note", "createdAt": 1, "recId": "r1", "offsetMs": 1}])
    env.wait_jobs()
    rid = server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]["recordings"][0]["id"]
    for path in (f"/ui/api/sessions/{SID}/audio/{rid}", f"/ui/api/sessions/{SID}/export.md", f"/ui/api/sessions/{SID}", "/"):
        r = server.client.get(path, headers={"X-Forwarded-Access-Token": token(**ADA)})
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store", (path, r.headers.get("cache-control"))


def test_the_single_user_apps_caching_is_as_it_was(env):
    env.sync_with_audio()
    audio = env.client.get(f"/ui/api/sessions/{SID}/audio/r1")
    assert audio.status_code == 200 and audio.headers["cache-control"] == "no-cache"
    assert env.client.get("/").headers["cache-control"] == "no-cache"
    assert env.client.get(f"/ui/api/sessions/{SID}").headers["cache-control"] == "no-store"


def test_the_public_address_is_the_servers_own_for_mcp(env):
    server = Server(env, public_address="https://audiocool.example.com")
    try:
        agent = server.ui(ADA, "POST", "/agents/token").json()["token"]
        call = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        mine = server.client.post("/mcp", json=call, headers={"Authorization": f"Bearer {agent}", "Origin": "https://audiocool.example.com"})
        assert mine.status_code == 200, mine.text
        other = server.client.post("/mcp", json=call, headers={"Authorization": f"Bearer {agent}", "Origin": "https://elsewhere.example.com"})
        assert other.status_code == 403
    finally:
        server.close()


# ---------------------------------------------------------------------------------------------
# The server's own library, signed in


def test_signed_in_the_servers_own_jobs_wait(server, env):
    env.sync_with_audio()  # into the server's own library, as before sign-in was turned on
    env.wait_jobs()
    root_job = env.app.jobs.submit("a1b2c3d4e5f6", "r1", "fake-fast")  # one left queued from then
    his = phone_job(server, BOB)
    assert wait_for(lambda: status(server, BOB, his)["status"] == "done")
    time.sleep(0.3)
    assert env.app.jobs.get(root_job["id"])["status"] == "queued"  # nobody's: it isn't done for nobody
    env.app.jobs.cancel(root_job["id"])


def test_a_signed_in_server_picks_up_no_streams_of_its_own_library(tmp_path, monkeypatch):
    from audiocool_desktop.streams import StreamManager

    picked = []
    monkeypatch.setattr(StreamManager, "recover", lambda self, space=None: picked.append(space))
    for recover in (True, False):
        app = App(Config(tmp_path / f"home-{recover}", library=tmp_path / f"library-{recover}"), Registry([]), start_worker=False,
                  live=None, recover_streams=recover, summaries=Summaries(tmp_path / f"summaries-{recover}", launcher=lambda *a: None))
        app.close()
    assert picked == [None]  # the single-user app's, and not the other
