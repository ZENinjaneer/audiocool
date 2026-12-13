"""A server whose GPUs other programs use too, set never to load a model on a GPU that hasn't room
for it (gpus.WAIT_FOR_ROOM): what wants a model waits for a GPU to have room instead, says so where
people look, and a cancel ends the wait. A job that waits is put off and tried again, so the jobs
after it go on; a recording goes on while its live text waits. Nothing holds a lock while it
waits. Without the setting everything is as it was. With stand-ins for nvidia-smi's readings, the
models and llama.cpp's server: no GPU is needed.

The tests marked "Review N" are for the findings of a review of the first version of this, and
those marked "Second review N" for those of a second look; each fails without its fix."""

from __future__ import annotations

import logging
import math
import sys
import threading
import time

import pytest

from audiocool_desktop import app as app_module
from audiocool_desktop import gpus
from audiocool_desktop import summaries as sm
from audiocool_desktop.app import APART_RETRY_S
from audiocool_desktop.engines import Cancelled, ModelSpec, Registry, pandemonium_spec
from audiocool_desktop.engines.fake import FakeEngine
from audiocool_desktop.engines.live import SharedLive
from audiocool_desktop.gpus import Gpu, RoomWait
from audiocool_desktop.jobs import PutOff
from audiocool_desktop.summaries import NoRoom, Summaries
from conftest import Env, wait_for
from test_recap import DETAIL, OUTLINE, SID, meeting, office, script  # noqa: F401 (office is a fixture)
from test_streams import end, look, send, start, stereo
from test_summaries import fake_launcher, make_ready, requests

GB = 1024
#: What another program leaves free of the GPU: 9.1 GB, short of the 12 GB of a speech model at its
#: peak and the 14.8 GB of the summary model.
SHORT = 9_400
ROOM = 20_000
WAITING = "Waiting for room on a GPU: 9.1 of the 12.0 GB it needs are free"
RECAP_WAITING = "Waiting for room on a GPU: 9.1 of the 14.8 GB it needs are free"
#: Another session, sent by the phone.
OTHER = "b2c3d4e5f6a1"


def one(free: int, mine: int = 0) -> list[Gpu]:
    """The one GPU of a server on a machine it shares: nvidia-smi's GPU 1, its own "cuda:0", with
    ``free`` MiB free and ``mine`` held by the server itself."""
    return [Gpu(1, 0, "GPU-b1111111-1111-4111-8111-111111111111", free, 24_564, mine)]


class Readings:
    """nvidia-smi as a test has it: ``now`` is what it lists (None: it can't say), as the test
    changes it, after what ``first`` has for the first looks, one each; ``looks`` is how often it
    was asked."""

    def __init__(self, now: list[Gpu] | None, first: tuple = ()):
        self.now, self.looks, self._first = now, 0, list(first)

    def __call__(self) -> list[Gpu] | None:
        self.looks += 1
        return self._first.pop(0) if self._first else self.now


class Timed(list):
    """A log of OnGpu's that keeps when each entry was made, too (``at``)."""

    def __init__(self):
        super().__init__()
        self.at: list[float] = []

    def append(self, entry) -> None:
        self.at.append(time.monotonic())
        super().append(entry)


class OnGpu(FakeEngine):
    """A stand-in speech model that writes down where it is loaded and let go of."""

    def __init__(self, device: str, log: list, model_id: str = "best", name: str = "Best"):
        super().__init__(model_id, name, device)
        self.log, self.up = log, False

    @property
    def loaded(self) -> bool:
        return self.up

    def load(self) -> None:
        self.up = True
        self.log.append(("loaded", self.torch_device))

    def unload(self) -> None:
        if self.up:
            self.log.append(("unloaded", self.torch_device))
        self.up = False


class SlowToLoad(OnGpu):
    """One whose loading goes on until ``go`` is set."""

    def __init__(self, device: str, log: list, go: threading.Event, model_id: str, name: str):
        super().__init__(device, log, model_id, name)
        self.go = go

    def load(self) -> None:
        self.go.wait(10)
        super().load()


class Held(OnGpu):
    """One whose transcriptions go on until ``go`` is set."""

    def __init__(self, device: str, log: list, go: threading.Event, model_id: str, name: str):
        super().__init__(device, log, model_id, name)
        self.go = go

    def transcribe_file(self, path, progress=lambda f, phase=None: None, cancelled=lambda: False):
        self.go.wait(10)
        return super().transcribe_file(path, progress, cancelled)


def registry(read, log: list, wait: bool = True) -> Registry:
    return Registry([ModelSpec("best", "Best", "for tests", "cuda", lambda dev: OnGpu(dev, log), gpu_mib=12 * GB)],
                    cuda=True, nvidia_smi=read, wait_for_room=wait)


def wanted(reg: Registry, model: str = "best", cancelled=lambda: False, tell=None, settle=None):
    """The model, as a job or the live text has it where the server waits for room: a look at a
    time (Registry.engine with a gpus.RoomWait), until a GPU has room for it, however long that
    takes (gpus.until_room), or a cancel."""
    spec = reg.specs[model]
    wait = RoomWait(spec.name, spec.gpu_mib, settle)
    return gpus.until_room(lambda: reg.engine(model, starting=True, cancelled=cancelled, room=wait), wait, cancelled, math.inf, tell)


def in_thread(do):
    """Runs ``do`` on a thread of its own; ``out`` has what it returned ("value") or raised ("error")."""
    out: dict = {}

    def run() -> None:
        try:
            out["value"] = do()
        except BaseException as e:  # noqa: BLE001 - for the test to look at
            out["error"] = e

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, out


def said(seen: list) -> list:
    """What a job's progress said, each time it changed."""
    return [entry for i, entry in enumerate(seen) if i == 0 or seen[i - 1] != entry]


def live_loads(before: set) -> list[threading.Thread]:
    """The threads loading the live text that have begun since ``before``."""
    return [t for t in threading.enumerate() if t.name == "live-text-load" and t not in before]


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    """nvidia-smi is asked again a hundred times a second, the wait without the setting is short,
    and so are the while a model waits before it takes room that has come free and the while a
    job that waits for room is put off for."""
    monkeypatch.setattr(gpus, "EVERY_S", 0.01)
    monkeypatch.setattr(gpus, "WAIT_S", 0.1)
    monkeypatch.setattr(gpus, "SETTLE_S", (0.01, 0.02))
    monkeypatch.setattr(app_module, "ROOM_RETRY_S", 0.2)


def waits(env: Env, read, log: list) -> None:
    """Has ``env``'s server wait for room, on the GPUs ``read`` says there are, with its speech
    models stand-ins that write down where they are loaded (``log``), 12 GB each at their peak."""
    for spec in env.registry.specs.values():
        spec.gpu_mib = 12 * GB
        spec.factory = lambda dev, spec=spec: OnGpu(dev, log, spec.id, spec.name)
    env.registry._nvidia_smi = env.app.summaries._nvidia_smi = read
    env.registry.wait_for_room = env.app.summaries.wait_for_room = True


def job_of(env: Env, kind: str = "transcribe", sid: str = SID) -> dict:
    """The session's last job of that kind, as the Jobs page has it."""
    ids = [j["id"] for j in env.app.jobs.for_session(sid) if j["kind"] == kind]
    return {j["id"]: j for j in env.ui("GET", "/jobs").json()["jobs"]}[ids[-1]]


def transcribe(env: Env, sid: str = SID) -> None:
    assert env.client.post(f"/api/v1/sessions/{sid}/transcribe", headers=env.auth, json={}).status_code == 202


# ---------------------------------------------------------------------------------------------
# The setting


def test_the_setting_is_off_unless_the_server_is_told_so(tmp_path, monkeypatch):
    for on in ("1", "yes", "true", "on", " Yes "):
        assert gpus.waits_for_room({gpus.WAIT_FOR_ROOM: on})
    for off in ("", "0", "no", "false", "off", "soon"):
        assert not gpus.waits_for_room({gpus.WAIT_FOR_ROOM: off})
    assert not gpus.waits_for_room({}) and gpus.WAIT_FOR_ROOM == "AUDIOCOOL_GPU_WAIT_FOR_ROOM"
    # The server's models and summary model take it from the environment as they are made.
    assert not Registry([], cuda=True).wait_for_room and not Summaries(tmp_path, launcher=fake_launcher(tmp_path)).wait_for_room
    monkeypatch.setenv(gpus.WAIT_FOR_ROOM, "1")
    assert Registry([], cuda=True).wait_for_room and Summaries(tmp_path, launcher=fake_launcher(tmp_path)).wait_for_room


def test_without_the_setting_a_model_goes_on_the_freest_gpu_after_the_wait_as_it_did(tmp_path):
    log, read = [], Readings(one(SHORT))
    assert registry(read, log, wait=False).engine("best", starting=True, cancelled=lambda: False).torch_device == "cuda:0"
    assert log == [("loaded", "cuda:0")] and read.looks > 1  # it looked for a while, then loaded it all the same
    launched = []
    launch = fake_launcher(tmp_path)
    s = Summaries(tmp_path / "summaries", launcher=lambda *args: launched.append(s.gpu) or launch(*args), nvidia_smi=lambda: one(SHORT),
                  wait_for_room=False)
    make_ready(s)
    try:
        s.start(fast=True, cancelled=lambda: False)
        assert [gpu.index for gpu in launched] == [1] and s.status()["running"]
    finally:
        s.close()


def test_without_the_setting_the_live_text_looks_for_room_for_all_of_the_wait_as_it_did(tmp_path, monkeypatch):
    """Review 5. As before the setting, the live text's model looks for a GPU with room for all of
    WAIT_S, and then goes on the one with the most free memory, whether or not its recording has
    ended meanwhile: the end of the recording doesn't have it loaded there and then."""
    monkeypatch.setattr(gpus, "WAIT_S", 1.5)
    env = Env(tmp_path, cuda=True, shared_live=True)
    try:
        log, read = Timed(), Readings(one(SHORT))
        waits(env, read, log)
        env.registry.wait_for_room = env.app.summaries.wait_for_room = False
        env.app.jobs.stop()  # (only the live text loads the model here)
        began = time.monotonic()
        s = start(env)
        assert wait_for(lambda: read.looks >= 3)
        end(env, s)
        assert wait_for(lambda: log, timeout=5)
        assert log[0] == ("loaded", "cuda:0") and log.at[0] - began >= 1.4
    finally:
        env.close()


# ---------------------------------------------------------------------------------------------
# A speech model, and Pandemonium


def test_with_the_setting_no_model_is_loaded_without_room_and_one_is_as_soon_as_there_is(caplog):
    caplog.set_level(logging.INFO, logger="audiocool_desktop.gpus")
    log, told, read = [], [], Readings(one(SHORT))
    reg = registry(read, log)
    thread, out = in_thread(lambda: wanted(reg, tell=told.append))
    assert wait_for(lambda: read.looks >= 30)
    assert thread.is_alive() and log == [] and told[0] == WAITING and set(told) == {WAITING}
    # Another program lets go of its memory: the model is loaded on that GPU, once a look a moment
    # later (SETTLE_S) finds that it still has room. That is two looks at what nvidia-smi says from
    # now on (``after``), however many the waiting thread made at the old readings meanwhile.
    reg._nvidia_smi = after = Readings(one(ROOM))
    thread.join(5)
    assert log == [("loaded", "cuda:0")] and out["value"].torch_device == "cuda:0" and after.looks == 2
    # The log says so as the wait begins and as it ends, and not at each of the looks between.
    lines = [r.getMessage() for r in caplog.records if r.name == "audiocool_desktop.gpus"]
    assert lines[0] == "No GPU has the 12.0 GB free that Best needs (the most is 9.1 GB, on GPU 1): it waits for one to have it"
    assert lines[1].startswith("GPU 1 has room for Best now (19.5 GB free), after ") and len(lines) == 2


def test_a_cancel_ends_the_wait_and_nothing_is_loaded(caplog):
    caplog.set_level(logging.INFO, logger="audiocool_desktop.gpus")
    log, read, stop = [], Readings(one(SHORT)), threading.Event()
    reg = registry(read, log)
    thread, out = in_thread(lambda: wanted(reg, cancelled=stop.is_set))
    assert wait_for(lambda: read.looks >= 3)
    stop.set()
    thread.join(5)
    assert isinstance(out.get("error"), gpus.Cancelled) and log == [] and reg.loaded is None
    lines = [r.getMessage() for r in caplog.records if r.name == "audiocool_desktop.gpus"]
    assert len(lines) == 2 and lines[-1].startswith("Best no longer waits for a GPU with room, after ")


def test_a_part_loaded_on_the_gpu_its_model_was_given_waits_for_room_there_alone():
    """Registry.wait_on, for a model whose parts are loaded one after another on the GPU it was
    given (the hybrid's): room on another GPU is no use to it, so it waits, saying so, until its
    own has room, for as long as it takes, or a cancel. Where nvidia-smi can't say what is free it
    goes ahead, as a model's placing does; a part larger than that GPU can ever have free fails at
    once. (A review of the hybrid engine, 1.)"""
    read = Readings([Gpu(0, 0, "GPU-a0", SHORT, 24_564), Gpu(1, 1, "GPU-b1", ROOM, 24_564)])
    reg, lines = registry(read, []), []
    thread, out = in_thread(lambda: reg.wait_on(0, "SE-DiCoW", 12 * GB, lines.append))
    assert wait_for(lambda: read.looks >= 3) and thread.is_alive() and set(lines) == {WAITING}
    read.now = [Gpu(0, 0, "GPU-a0", ROOM, 24_564), Gpu(1, 1, "GPU-b1", SHORT, 24_564)]
    thread.join(5)
    assert out == {"value": None}
    stop = threading.Event()
    read.now = one(SHORT)
    thread, out = in_thread(lambda: reg.wait_on(0, "SE-DiCoW", 12 * GB, cancelled=stop.is_set))
    assert wait_for(lambda: read.looks >= 3)
    stop.set()
    thread.join(5)
    assert isinstance(out.get("error"), Cancelled)
    read.now = None
    assert reg.wait_on(0, "SE-DiCoW", 12 * GB) is None
    read.now = one(ROOM)
    with pytest.raises(gpus.TooLarge):
        reg.wait_on(0, "SE-DiCoW", 24 * GB)


def test_what_cant_be_cancelled_is_refused_after_the_usual_wait_not_loaded():
    """A round of live text, say: it has nothing that would end a wait, so it doesn't wait for long."""
    log, read = [], Readings(one(SHORT))
    with pytest.raises(gpus.NoRoom) as refused:
        registry(read, log).engine("best", starting=True)
    assert str(refused.value) == "No GPU has the 12.0 GB free that Best needs just now (the most one has is 9.1 GB)"
    assert log == [] and read.looks > 1


def test_where_nvidia_smi_cant_say_it_is_as_without_the_setting(tmp_path):
    for nothing in (None, []):
        log, read = [], Readings(nothing)
        assert registry(read, log).engine("best", starting=True, cancelled=lambda: False).torch_device == "cuda"  # CUDA's first, at once
        assert read.looks == 1
        s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path), nvidia_smi=lambda: nothing, wait_for_room=True)
        make_ready(s)
        try:
            s.start(fast=True, cancelled=lambda: False)
            assert s.gpu is None and s.status()["running"]  # it sees the GPUs the server does
        finally:
            s.close()


def test_a_reading_that_fails_once_a_wait_has_begun_is_no_room_yet(tmp_path):
    """Review 2. Once a model waits for room, nvidia-smi that can't say doesn't have it loaded at a
    guess, on CUDA's first GPU, wherever the room may be: it waits on, until a reading says that a
    GPU has room. The summary model the same."""
    log, read = [], Readings(one(ROOM), first=(one(SHORT), None, [], None))
    assert wanted(registry(read, log)).torch_device == "cuda:0" and log == [("loaded", "cuda:0")] and read.looks >= 6
    read = Readings(one(ROOM), first=(one(SHORT), None))
    s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path), nvidia_smi=read, wait_for_room=True)
    make_ready(s)
    try:
        wait = RoomWait(sm.MODEL_NAME, sm.NEEDS_MIB)
        gpus.until_room(lambda: s.start(fast=True, room=wait), wait, wait_s=math.inf)
        assert s.gpu is not None and s.gpu.index == 1 and s.status()["running"]
    finally:
        s.close()


def test_a_model_that_no_gpu_can_ever_have_room_for_is_refused_at_once(tmp_path):
    """Review 1, and second review 2. It would wait for good: it is refused, saying why. Some of a
    GPU's memory is never free (gpus.RESERVE_MIB), so Qwen3-ASR's 12 GB on a card of 12 GB never
    fits, nor the summary model's 14.8 GB on a T4's 15 GB; on a card of 16 GB the summary model
    waits for room as usual. A job for a model that needs more than its GPU has fails at once,
    saying so."""
    card = [Gpu(1, 0, "GPU-b1111111-1111-4111-8111-111111111111", 11_900, 12 * GB)]
    log, read = [], Readings(card)
    with pytest.raises(gpus.TooLarge) as refused:
        wanted(registry(read, log))
    assert str(refused.value) == ("Best needs 12.0 GB of a GPU's memory free, more than any GPU here can have "
                                  "(the largest has 12.0 GB in all, about 0.5 GB of it never free)")
    assert log == [] and read.looks == 1
    t4 = [Gpu(1, 0, "GPU-b1111111-1111-4111-8111-111111111111", 15_000, 15_360)]
    s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path), nvidia_smi=lambda: t4, wait_for_room=True)
    make_ready(s)
    try:
        assert sm.NEEDS_MIB == 15_122
        with pytest.raises(gpus.TooLarge) as refused:
            s.reply("Summarize: the room is booked.", 40)
        assert str(refused.value) == ("Gemma 4 26B needs 14.8 GB of a GPU's memory free, more than any GPU here can have "
                                      "(the largest has 15.0 GB in all, about 0.5 GB of it never free)")
        sixteen = [Gpu(1, 0, "GPU-b1111111-1111-4111-8111-111111111111", 12_000, 16_376)]
        s._nvidia_smi = lambda: sixteen
        with pytest.raises(NoRoom):  # it may have room some day: the phone is told to try again shortly
            s.reply("Summarize: the room is booked.", 40)
        assert not s.status()["running"]
    finally:
        s.close()
    env = Env(tmp_path / "env", cuda=True)
    try:
        waits(env, Readings(one(ROOM)), log)
        for spec in env.registry.specs.values():
            spec.gpu_mib = 30 * GB
        env.sync_with_audio()
        transcribe(env)
        env.wait_jobs(timeout=5)
        assert (job_of(env)["status"], job_of(env)["error"]) == (
            "error", "Fake best needs 30.0 GB of a GPU's memory free, more than any GPU here can have "
                     "(the largest has 24.0 GB in all, about 0.5 GB of it never free)")
        assert log == []
    finally:
        env.close()


def test_a_model_left_loaded_stays_while_its_gpu_has_room_and_is_let_go_of_once_it_hasnt():
    log, read = [], Readings(one(ROOM))
    reg = registry(read, log)
    first = reg.engine("best", starting=True, cancelled=lambda: False)
    # Another program takes some of the GPU: counting the 5 GB the model holds there, a job still fits.
    read.now = one(8_000, mine=5_000)
    assert reg.engine("best", starting=True, cancelled=lambda: False) is first and log == [("loaded", "cuda:0")]
    # Where nvidia-smi can't say, it stays where it is, as without the setting.
    read.now = None
    assert reg.engine("best", starting=True, cancelled=lambda: False) is first and log == [("loaded", "cuda:0")]
    # It takes most of it: even counting what the model holds, a job would overfill it. The model
    # is let go of, and what wants it waits, as for a model that isn't loaded, until there is room.
    read.now, read.looks = one(4_000, mine=5_000), 0
    thread, out = in_thread(lambda: wanted(reg))
    assert wait_for(lambda: read.looks >= 20)
    assert thread.is_alive() and log == [("loaded", "cuda:0"), ("unloaded", "cuda:0")]
    read.now = one(ROOM)
    thread.join(5)
    assert out["value"] is not first and out["value"].torch_device == "cuda:0"
    assert log == [("loaded", "cuda:0"), ("unloaded", "cuda:0"), ("loaded", "cuda:0")]
    # With two GPUs, where the other has room, it goes there at once.
    read.now = [*one(4_000, mine=5_000), Gpu(2, 1, "GPU-c2222222-2222-4222-8222-222222222222", ROOM, 24_564)]
    assert reg.engine("best", starting=True, cancelled=lambda: False).torch_device == "cuda:1"
    assert log[-2:] == [("unloaded", "cuda:0"), ("loaded", "cuda:1")]


def test_in_a_container_a_model_doesnt_wait_for_the_memory_it_holds_itself():
    """There nvidia-smi lists none of the server's processes (mine_mib is 0), so what a loaded model
    holds looks like another program's. Short of room where it is, it is let go of, and loaded
    again once its memory has come back, rather than waiting for room that it holds itself."""
    log: list = []

    def read() -> list[Gpu]:
        holding = bool(log) and log[-1][0] == "loaded"
        return one(15_000 - (5_000 if holding else 0))  # (the model holds 5 GB while it is loaded)

    reg = registry(read, log)
    first = reg.engine("best", starting=True, cancelled=lambda: False)
    thread, out = in_thread(lambda: wanted(reg))
    thread.join(5)
    assert not thread.is_alive() and out["value"] is not first
    assert log == [("loaded", "cuda:0"), ("unloaded", "cuda:0"), ("loaded", "cuda:0")]


def test_pandemonium_waits_for_room_each_time_it_is_asked_for():
    """It loads nothing in the server: each recording it is given is placed as it starts."""
    read = Readings(one(ROOM))
    reg = Registry([pandemonium_spec(sys.executable)], cuda=True, nvidia_smi=read, wait_for_room=True)
    model = reg.speaker_model
    assert reg.engine(model, starting=True, cancelled=lambda: False).torch_device == "cuda:0"
    read.now, read.looks = one(SHORT), 0
    thread, out = in_thread(lambda: wanted(reg, model))
    assert wait_for(lambda: read.looks >= 20) and thread.is_alive()
    read.now = one(ROOM)
    thread.join(5)
    assert out["value"].torch_device == "cuda:0"


def test_nothing_waits_on_the_registry_while_a_model_waits_for_room():
    """Review 3. Each look is a try of its own (gpus.until_room), which takes the registry's lock
    and lets go of it: whatever asks the registry meanwhile has its answer at once. Between jobs
    the worker asks whether the loaded model has been idle long enough to let go of, say, and
    another that wants the model looks for itself."""
    log, read, stop = [], Readings(one(SHORT)), threading.Event()
    reg = registry(read, log)
    thread, out = in_thread(lambda: wanted(reg, cancelled=stop.is_set))
    assert wait_for(lambda: read.looks >= 3)
    for ask in (lambda: reg.unload_if_idle(0), lambda: reg.engine("best", starting=True, room=RoomWait("Best", 12 * GB))):
        asked, answer = in_thread(ask)
        asked.join(2)
        assert not asked.is_alive() and thread.is_alive()
    assert isinstance(answer.get("error"), gpus.NoRoomYet) and answer["error"].line == WAITING
    stop.set()
    thread.join(5)


def test_two_servers_that_wait_on_one_gpu_dont_both_load_when_room_comes_free():
    """Review 6. Two copies of the app wait for room on the same GPU, and room for one model comes
    free. Each sees it, waits a while of its own (at random, SETTLE_S) and looks again before it
    loads: the one that waited less has the room, and the other finds it gone and waits on. (A
    model takes its memory as it loads, a moment after it has begun: here 0.2 s.)"""
    logs, room, stop = {"a": Timed(), "b": Timed()}, threading.Event(), threading.Event()

    def read() -> list[Gpu]:
        now = time.monotonic()
        taken = sum(1 for log in logs.values() for at in log.at if now - at >= 0.2)
        return one((ROOM if room.is_set() else SHORT) - 12 * GB * taken)

    servers = {name: in_thread(lambda name=name, settle=settle: wanted(registry(read, logs[name]), cancelled=stop.is_set, settle=lambda: settle))
               for name, settle in (("a", 0.05), ("b", 1.0))}
    time.sleep(0.1)  # both wait
    room.set()
    servers["a"][0].join(5)
    assert servers["a"][1]["value"].torch_device == "cuda:0"
    time.sleep(1.3)  # b has looked again, after its own while
    assert logs == {"a": [("loaded", "cuda:0")], "b": []} and servers["b"][0].is_alive()
    stop.set()
    servers["b"][0].join(5)
    assert isinstance(servers["b"][1].get("error"), gpus.Cancelled)


# ---------------------------------------------------------------------------------------------
# Jobs: what a person sees


def test_a_transcription_that_waits_for_room_says_so_and_a_cancel_ends_it(tmp_path):
    env = Env(tmp_path, cuda=True)
    try:
        log, read = [], Readings(one(SHORT))
        waits(env, read, log)
        env.sync_with_audio()
        transcribe(env)
        assert wait_for(lambda: job_of(env)["phase"] == WAITING), job_of(env)
        job = job_of(env)
        # (Running as it looks, or queued again between its tries.)
        assert job["status"] in ("running", "queued") and job["progress"] == 0.0 and log == []
        # Cancelled from the Jobs page, it ends at once, and nothing was loaded.
        assert env.ui("DELETE", f"/jobs/{job['id']}").status_code == 200
        env.wait_jobs(timeout=5)
        assert (job_of(env)["status"], job_of(env)["error"]) == ("error", "Cancelled") and log == []
        # Asked again, it waits again; once there is room it is loaded there and done.
        transcribe(env)
        assert wait_for(lambda: job_of(env)["phase"] == WAITING)
        read.now = one(ROOM)
        env.wait_jobs()
        assert (job_of(env)["status"], job_of(env)["device"]) == ("done", "cuda") and log == [("loaded", "cuda:0")]
    finally:
        env.close()


def test_a_speech_job_that_waits_lets_go_of_the_summary_model(tmp_path):
    """The phone's reply that was being written as the job began kept the summary model: the job
    asks for it to be let go of again while it waits, rather than wait for it to be idle."""
    env = Env(tmp_path, cuda=True)
    try:
        log, read = [], Readings(one(SHORT))
        waits(env, read, log)
        released = []
        env.app.summaries.release = lambda: released.append(1)
        env.sync_with_audio()
        transcribe(env)
        assert wait_for(lambda: len(released) >= 3)  # once as it began, and again as it waits
        read.now = one(ROOM)
        env.wait_jobs()
        assert job_of(env)["status"] == "done"
    finally:
        env.close()


def test_a_job_that_waits_for_room_doesnt_hold_up_the_jobs_after_it(tmp_path, monkeypatch):
    """Review 1. A recap waits for the 14.8 GB of the summary model where 12.6 GB is free: it is put
    off, and tried again now and then, not all the time, saying meanwhile what it waits for; and
    another session's transcription, which needs no GPU, is done meanwhile."""
    monkeypatch.setattr(app_module, "ROOM_RETRY_S", 0.4)
    env = Env(tmp_path)
    try:
        make_ready(env.app.summaries)
        env.sync_with_audio(seconds=50)
        read = Readings(one(12_950))
        waits(env, read, [])
        recap_job(env)  # (with the worker stopped)
        runner, tries = env.app.jobs.runner, []
        env.app.jobs.runner = lambda job, progress, cancelled: tries.append(job["kind"]) or runner(job, progress, cancelled)
        env.app.jobs.start()
        assert wait_for(lambda: tries and job_of(env, "recap")["status"] == "queued")
        assert job_of(env, "recap")["phase"] == "Waiting for room on a GPU: 12.6 of the 14.8 GB it needs are free"
        env.sync_with_audio(sid=OTHER)
        transcribe(env, OTHER)
        assert wait_for(lambda: job_of(env, sid=OTHER)["status"] == "done", timeout=5), job_of(env, sid=OTHER)
        assert job_of(env, "recap")["status"] in ("queued", "running")
        before = tries.count("recap")
        time.sleep(1.2)
        assert 1 <= tries.count("recap") - before <= 4
        # Once there is room, it is written.
        read.now = one(ROOM)
        env.wait_jobs()
        assert job_of(env, "recap")["status"] == "done" and job_of(env, "recap")["phase"] is None
    finally:
        env.close()


def test_jobs_that_wait_for_room_hold_the_worker_only_for_a_look_however_many_wait(tmp_path, caplog):
    """Second review 1. Six of one person's transcriptions wait for room, and a seventh, with a
    model that runs on the processor, is queued after them: it is done at once, since each that
    waits holds the worker only for a look, and is then put off. Of the six, one looks at a time
    (the others are put off on its look), and the log says once that each has begun, not at each
    try. Once there is room they are all done."""
    caplog.set_level(logging.INFO, logger="audiocool_desktop.jobs")
    env = Env(tmp_path, cuda=True)
    try:
        log, read = [], Readings(one(SHORT))
        waits(env, read, log)
        env.registry.specs["fake-fast"].device = "cpu"
        waiting = [f"a1b2c3d4e5{n:02x}" for n in range(6)]
        for sid in waiting:
            env.sync_with_audio(sid=sid)
            transcribe(env, sid)
        assert wait_for(lambda: all(job_of(env, sid=sid)["phase"] == WAITING for sid in waiting))
        env.sync_with_audio(sid=OTHER)
        assert env.client.post(f"/api/v1/sessions/{OTHER}/transcribe", headers=env.auth, json={"model": "fake-fast"}).status_code == 202
        assert wait_for(lambda: job_of(env, sid=OTHER)["status"] == "done", timeout=5), job_of(env, sid=OTHER)
        assert all(job_of(env, sid=sid)["status"] in ("queued", "running") for sid in waiting)
        # One looks at a time, about once each while they are put off for (ROOM_RETRY_S, 0.2 s
        # here), not six times as often.
        looks = read.looks
        time.sleep(1.0)
        assert read.looks - looks <= 10
        read.now = one(ROOM)
        env.wait_jobs()
        assert all(job_of(env, sid=sid)["status"] == "done" for sid in waiting) and log[-1] == ("loaded", "cuda:0")
        begun = [r.getMessage() for r in caplog.records if r.name == "audiocool_desktop.jobs" and r.levelno == logging.INFO
                 and r.getMessage().startswith("Job ") and "(transcribe): " in r.getMessage()]
        assert len(begun) == 7, begun
    finally:
        env.close()


def test_jobs_that_wait_for_room_look_again_as_a_recording_ends(tmp_path, monkeypatch):
    """Second review 1. A recording that ends lets go of its live text's model, which may leave
    room: a job that waits for room looks again then, at once, rather than when it is next due
    or on the last look of another."""
    monkeypatch.setattr(app_module, "ROOM_RETRY_S", 30.0)
    env = Env(tmp_path, cuda=True)
    try:
        log, read = [], Readings(one(SHORT))
        waits(env, read, log)
        env.sync_with_audio()
        transcribe(env)
        assert wait_for(lambda: job_of(env)["phase"] == WAITING and job_of(env)["status"] == "queued")
        s = start(env)
        read.now = one(ROOM)  # (as the recording's live text lets go of its model, say)
        end(env, s)
        assert wait_for(lambda: job_of(env)["status"] == "done", timeout=5), job_of(env)
    finally:
        env.close()


# ---------------------------------------------------------------------------------------------
# The summary model


def recap_job(env: Env) -> dict:
    """A recap of the session queued, with its transcript in place and the worker stopped, and
    what the stand-in for llama.cpp answers."""
    env.app.jobs.stop()
    transcript = meeting()["recordings"][0]
    env.app.library.set_transcript(SID, "r1", transcript["transcript"], "fake-best", "Fake best",
                                   line_voices=[turn[2] - 1000 for turn in transcript["speakers"]])
    (job,) = env.app.queue_recap(SID)
    script(env, OUTLINE, DETAIL)
    return job


def test_the_recap_waits_for_room_for_the_summary_model_and_says_so(office):
    env, read, launched = office, Readings(one(SHORT)), []
    waits(env, read, [])
    launch = env.app.summaries._launcher
    env.app.summaries._launcher = lambda *args: launched.append(env.app.summaries.gpu) or launch(*args)
    job, seen = recap_job(env), []

    def progress(fraction, phase=None):
        seen.append((round(fraction, 2), phase))

    # No GPU has room: having looked once, it is put off, saying what it waits for.
    with pytest.raises(PutOff) as put_off:
        env.app.write_recap(job, progress, lambda: False)
    assert (str(put_off.value), put_off.value.phase, put_off.value.seconds) == (RECAP_WAITING, RECAP_WAITING, app_module.ROOM_RETRY_S)
    assert said(seen) == [(0.0, "Loading Gemma 4 26B"), (0.0, RECAP_WAITING)] and read.looks == 1
    assert launched == [] and requests(env.tmp) == []
    # Tried again once there is room, when it is due, it is put off for a moment and looks again
    # before it takes the room (SETTLE_S); then it says that it loads the model, and what it reads.
    read.now = one(ROOM)
    seen.clear()
    time.sleep(put_off.value.seconds)
    with pytest.raises(PutOff) as settling:
        env.app.write_recap(job, progress, lambda: False)
    assert 0 < settling.value.seconds <= 0.02 and launched == []
    time.sleep(settling.value.seconds)
    assert env.app.write_recap(job, progress, lambda: False) == {"info": "4 topics, 1 decisions, 4 action items, 1 open questions."}
    assert [gpu.index for gpu in launched] == [1]
    assert said(seen) == [(0.0, "Loading Gemma 4 26B"), (0.0, RECAP_WAITING), (0.0, "Loading Gemma 4 26B"), (0.1, "Reading the meeting"),
                          (0.6, "Looking for decisions and action items"), (1.0, None)]


def test_a_recap_that_waits_for_room_is_held_while_a_recording_goes_on_and_a_cancel_ends_it(office):
    """It waits as any job does: put off between its looks, saying so, and held while a recording
    goes on, as every job is, for the recording's live text has the machine. Cancelled from the
    Jobs page, it ends at once, and the summary model was never started."""
    env, read, launched = office, Readings(one(SHORT)), []
    waits(env, read, [])
    env.app.summaries._launcher = lambda *args: launched.append(1)
    recap_job(env)
    env.app.jobs.start()
    assert wait_for(lambda: job_of(env, "recap")["phase"] == RECAP_WAITING)
    stream = start(env)
    time.sleep(0.1)  # (a look under way as the recording began is over)
    looks = read.looks
    time.sleep(0.6)  # (three times the while it is put off for)
    assert read.looks == looks and job_of(env, "recap")["status"] == "queued" and job_of(env, "recap")["phase"] == RECAP_WAITING
    assert env.ui("DELETE", f"/jobs/{job_of(env, 'recap')['id']}").status_code == 200
    assert (job_of(env, "recap")["status"], job_of(env, "recap")["error"]) == ("error", "Cancelled") and launched == []
    env.app.jobs.stop()
    end(env, stream)


def test_the_phones_reply_is_refused_without_room_not_written_on_a_gpu_that_hasnt_it(tmp_path):
    env = Env(tmp_path)
    try:
        make_ready(env.app.summaries)
        read = Readings(one(SHORT))
        env.app.summaries._nvidia_smi, env.app.summaries.wait_for_room = read, True
        r = env.client.post("/api/v1/reply", headers=env.auth, json={"prompt": "Summarize: the room is booked.", "maxTokens": 40})
        assert r.status_code == 503 and r.json()["error"] == "Gemma 4 26B has no room just now: try again shortly"
        assert not env.app.summaries.status()["running"] and requests(env.tmp) == [] and read.looks > 1
        read.now = one(ROOM)
        r = env.client.post("/api/v1/reply", headers=env.auth, json={"prompt": "Summarize: the room is booked.", "maxTokens": 40})
        assert r.status_code == 200 and r.json()["text"].startswith("Reply to: ")
    finally:
        env.close()


def test_beside_somebody_elses_recording_the_recap_is_still_put_off_or_goes_on_another_gpu(office):
    """The recap that runs apart, beside a recording whose live text has GPU 0: it never waits
    there, with the setting or without. No other GPU has room: it is put off (PutOff), and tried
    again after APART_RETRY_S, as before. Another has: it starts there at once."""
    env = office
    gpus_now = Readings([Gpu(0, 0, "GPU-a0", ROOM, 24_564)])
    waits(env, gpus_now, [])
    job, launched = recap_job(env), []
    launch = env.app.summaries._launcher
    env.app.summaries._launcher = lambda *args: launched.append(env.app.summaries.gpu) or launch(*args)
    env.app._running_apart, env.app._live_place = True, lambda: ("cuda", 0)
    try:
        with pytest.raises(PutOff) as put_off:
            env.app.write_recap(job, lambda fraction, phase=None: None, lambda: False)
        assert put_off.value.seconds == APART_RETRY_S and launched == [] and gpus_now.looks == 1
        assert str(put_off.value) == "No other GPU has the 14.8 GB Gemma 4 26B needs just now"
        gpus_now.now = [*gpus_now.now, Gpu(1, 1, "GPU-a1", ROOM, 24_564)]
        assert env.app.write_recap(job, lambda fraction, phase=None: None, lambda: False)["info"].startswith("4 topics")
        assert [gpu.index for gpu in launched] == [1]
    finally:
        env.app._running_apart = False
        del env.app._live_place


def test_with_no_room_the_summary_model_isnt_started_and_says_how_much_it_needs(tmp_path):
    s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path), nvidia_smi=lambda: one(SHORT), wait_for_room=True)
    make_ready(s)
    try:
        with pytest.raises(NoRoom) as refused:
            s.reply("Summarize: the room is booked.", 40)
        assert str(refused.value) == "No GPU has the 14.8 GB free that Gemma 4 26B needs just now (the most one has is 9.1 GB)"
        with pytest.raises(sm.Cancelled):
            s.start(fast=True, cancelled=lambda: True)
        assert not s.status()["running"]
    finally:
        s.close()


def test_the_phones_reply_isnt_held_behind_a_recap_that_waits_for_room(tmp_path):
    """A recap's start that waits for room doesn't keep the summary model's lock between its looks:
    a reply for the phone looks for room itself, for the while it can wait, and is refused."""
    read = Readings(one(SHORT))
    s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path), nvidia_smi=read, wait_for_room=True)
    make_ready(s)
    stopped = threading.Event()
    wait = RoomWait(sm.MODEL_NAME, sm.NEEDS_MIB)
    try:
        recap_start, recap_out = in_thread(lambda: gpus.until_room(lambda: s.start(fast=True, cancelled=stopped.is_set, room=wait), wait,
                                                                   stopped.is_set, math.inf))
        assert wait_for(lambda: read.looks >= 3)
        reply, out = in_thread(lambda: s.reply("Summarize: the room is booked.", 40))
        reply.join(5)
        assert isinstance(out.get("error"), NoRoom) and recap_start.is_alive()
        stopped.set()
        recap_start.join(5)
        assert isinstance(recap_out.get("error"), gpus.Cancelled) and not s.status()["running"]
    finally:
        stopped.set()
        s.close()


def test_the_summary_model_can_be_deleted_while_a_recap_waits_for_room(tmp_path):
    """Review 7. Nothing holds the summary model's lock while its start waits for a GPU with room:
    deleting it is done at once, and the start that waited ends, the model gone."""
    read = Readings(one(SHORT))
    s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path), nvidia_smi=read, wait_for_room=True)
    make_ready(s)
    stopped = threading.Event()
    wait = RoomWait(sm.MODEL_NAME, sm.NEEDS_MIB)
    try:
        starting, out = in_thread(lambda: gpus.until_room(lambda: s.start(fast=True, cancelled=stopped.is_set, room=wait), wait,
                                                          stopped.is_set, math.inf))
        assert wait_for(lambda: read.looks >= 3)
        deleting = in_thread(s.delete)[0]
        deleting.join(5)
        assert not deleting.is_alive() and not s.ready
        starting.join(5)
        assert not starting.is_alive() and str(out.get("error")) == "Gemma 4 26B isn't downloaded" and not s.status()["running"]
    finally:
        stopped.set()
        s.close()


# ---------------------------------------------------------------------------------------------
# A recording, whose live text waits


def test_a_recording_goes_on_while_its_live_text_waits_for_room(tmp_path):
    env = Env(tmp_path, cuda=True, shared_live=True)
    try:
        log, read = [], Readings(one(SHORT))
        waits(env, read, log)
        s = start(env)
        assert wait_for(lambda: look(env, s)["live"].get("waiting") == WAITING), look(env, s)["live"]
        assert look(env, s)["live"] == {"state": "loading", "model": "Fake best", "error": None, "waiting": WAITING}
        # Its sound is all taken and kept meanwhile.
        sound = stereo(2.0)
        assert send(env, s, sound)["offset"] == len(sound)
        assert wait_for(lambda: look(env, s)["durable"] > 0)
        # It ends: it is a recording of its own, its transcription is queued, and the live text no longer waits.
        done = end(env, s)
        assert done["durationMs"] >= 1900 and not done["discarded"] and done["jobs"]
        assert wait_for(lambda: env.app.streams._live_state == "idle") and env.app.streams._live_waiting is None
        assert env.app.library.get(done["sessionId"]).recording(done["recordingId"])["file"].endswith(".m4a")
        # The transcription waits for room in its turn, saying so, and not behind the live text.
        assert wait_for(lambda: job_of(env, sid=done["sessionId"])["phase"] == WAITING)
        read.now = one(ROOM)
        env.wait_jobs()
        assert job_of(env, sid=done["sessionId"])["status"] == "done" and log == [("loaded", "cuda:0")]
    finally:
        env.close()


def test_the_live_text_starts_as_soon_as_a_gpu_has_room(tmp_path):
    env = Env(tmp_path, cuda=True, shared_live=True)
    try:
        log, read = [], Readings(one(SHORT))
        waits(env, read, log)
        s = start(env)
        assert wait_for(lambda: "waiting" in look(env, s)["live"])
        read.now = one(ROOM)
        assert wait_for(lambda: look(env, s)["live"] == {"state": "ready", "model": "Fake best", "error": None})
        assert log == [("loaded", "cuda:0")]
        send(env, s, stereo(2.0) + stereo(1.0, 0))
        assert wait_for(lambda: len(look(env, s)["lines"]) == 1)  # the live text is written as usual
        env.app.jobs.stop()
        end(env, s)
    finally:
        env.close()


def test_a_recording_that_starts_as_the_wait_ends_still_has_its_live_text(tmp_path):
    """The last recording ends while the live text waits, and another begins before the wait has
    ended: the new one's live text is loaded all the same."""
    env = Env(tmp_path, cuda=True, shared_live=True)
    try:
        log, read = [], Readings(one(ROOM))
        waits(env, read, log)
        loads, load = [], env.live.load

        def first_one_ends(cancelled, waiting):
            loads.append(1)
            if len(loads) == 1:
                raise Cancelled()  # it saw no recording left, a moment before this one began
            return load(cancelled=cancelled, waiting=waiting)

        env.live.load = first_one_ends
        s = start(env)
        assert wait_for(lambda: look(env, s)["live"]["state"] == "ready"), look(env, s)["live"]
        assert len(loads) == 2 and log == [("loaded", "cuda:0")]
        env.app.jobs.stop()
        end(env, s)
    finally:
        env.close()


def test_once_a_gpu_has_room_the_record_page_says_the_live_text_is_starting(tmp_path):
    """Second review 3. While the live text's model loads on the GPU that has room for it, which
    takes a while, the Record page says that the live text is starting, not that it waits for room."""
    env, go = Env(tmp_path, cuda=True, shared_live=True), threading.Event()
    try:
        log, read = [], Readings(one(SHORT))
        waits(env, read, log)
        for spec in env.registry.specs.values():
            spec.factory = lambda dev, spec=spec: SlowToLoad(dev, log, go, spec.id, spec.name)
        s = start(env)
        assert wait_for(lambda: look(env, s)["live"].get("waiting") == WAITING)
        read.now = one(ROOM)
        assert wait_for(lambda: "waiting" not in look(env, s)["live"], timeout=5), look(env, s)["live"]
        assert look(env, s)["live"] == {"state": "loading", "model": "Fake best", "error": None} and log == []  # (it loads)
        go.set()
        assert wait_for(lambda: look(env, s)["live"]["state"] == "ready") and log == [("loaded", "cuda:0")]
        env.app.jobs.stop()
        end(env, s)
    finally:
        go.set()
        env.close()


def test_a_job_that_waits_for_room_doesnt_hold_up_a_recordings_live_text(tmp_path):
    """Review 4. A transcription that waits for room holds the worker only while it looks, so the
    live text of a recording that starts meanwhile looks for room for itself at once, and the
    Record page says that the live text waits for room, not that it is starting. The job is held
    while the recording goes on, saying still what it waits for; as the recording ends, so does
    the live text's wait."""
    env = Env(tmp_path, cuda=True, shared_live=True)
    try:
        log, read = [], Readings(one(SHORT))
        waits(env, read, log)
        env.sync_with_audio()
        transcribe(env)
        assert wait_for(lambda: job_of(env)["phase"] == WAITING)
        before = set(threading.enumerate())
        s = start(env)
        assert wait_for(lambda: look(env, s)["live"].get("waiting") == WAITING), look(env, s)["live"]
        assert wait_for(lambda: job_of(env)["status"] == "queued") and job_of(env)["phase"] == WAITING
        end(env, s)
        for thread in live_loads(before):
            thread.join(3)
            assert not thread.is_alive()
        assert env.app.streams._live_state == "idle" and env.app.streams._live_waiting is None
        read.now = one(ROOM)
        env.wait_jobs()
        assert job_of(env)["status"] == "done" and log == [("loaded", "cuda:0")]
    finally:
        env.close()


def test_live_text_that_waits_for_a_job_to_finish_ends_with_its_recording(tmp_path):
    """Review 4. Where the server waits for room, the live text that waits for the job running now
    to be done gives up as its recording ends, rather than load once the job is done, for nobody."""
    env, go = Env(tmp_path, cuda=True, shared_live=True), threading.Event()
    try:
        log, read = [], Readings(one(ROOM))
        waits(env, read, log)
        for spec in env.registry.specs.values():
            spec.factory = lambda dev, spec=spec: Held(dev, log, go, spec.id, spec.name)
        env.sync_with_audio()
        transcribe(env)
        assert wait_for(lambda: log == [("loaded", "cuda:0")])  # the job has the model, and goes on
        before = set(threading.enumerate())
        s = start(env)
        assert wait_for(lambda: live_loads(before)) and look(env, s)["live"]["state"] == "loading"
        end(env, s)
        for thread in live_loads(before):
            thread.join(3)
            assert not thread.is_alive()
        assert env.app.streams._live_state == "idle"
        go.set()
        env.wait_jobs()
        assert log == [("loaded", "cuda:0")]  # nothing was loaded for the live text
    finally:
        go.set()
        env.close()


def test_live_text_that_waits_for_a_job_says_what_the_job_waits_for_and_a_cancel_ends_its_wait():
    """Review 4. Until the job running now, which waits for room, makes way for the recording, the
    live text that waits for it says what the job waits for rather than that it is starting, and
    the end of its recordings ends its wait."""
    log, told, stop = [], [], threading.Event()
    live = SharedLive(registry(Readings(one(ROOM)), log), wanted=lambda: "best", detector=lambda: None, busy=lambda: True,
                      room_line=lambda: WAITING)
    thread, out = in_thread(lambda: live.load(cancelled=stop.is_set, waiting=told.append))
    assert wait_for(lambda: told) and told[0] == WAITING and thread.is_alive()
    stop.set()
    thread.join(2)
    assert isinstance(out.get("error"), Cancelled) and log == []


def test_a_job_isnt_stuck_behind_live_text_for_a_recording_that_began_as_another_ended(tmp_path, monkeypatch):
    """Review 3. A recording ends while its live text waits for room, its transcription starts, and
    another recording begins at once, within the second between two looks. The first one's live
    text ends with it, and the second's waits on its own account; the transcription doesn't wait
    on the live text, but makes way, queued, and is cancelled at once."""
    monkeypatch.setattr(gpus, "EVERY_S", 0.5)
    env = Env(tmp_path, cuda=True, shared_live=True)
    try:
        log, read = [], Readings(one(SHORT))
        waits(env, read, log)
        loads, load = [], env.live.load
        env.live.load = lambda cancelled, waiting: loads.append(1) or load(cancelled=cancelled, waiting=waiting)
        first = start(env)
        assert wait_for(lambda: look(env, first)["live"].get("waiting") == WAITING)
        send(env, first, stereo(1.0))
        done = end(env, first)
        second = start(env)
        assert wait_for(lambda: len(loads) == 2, timeout=5), loads
        assert wait_for(lambda: look(env, second)["live"].get("waiting") == WAITING)
        assert wait_for(lambda: job_of(env, sid=done["sessionId"])["status"] == "queued", timeout=5)
        job = job_of(env, sid=done["sessionId"])
        assert env.ui("DELETE", f"/jobs/{job['id']}").status_code == 200
        assert wait_for(lambda: job_of(env, sid=done["sessionId"])["error"] == "Cancelled", timeout=3)
        assert log == []
        env.app.jobs.stop()
        end(env, second)
    finally:
        env.close()
