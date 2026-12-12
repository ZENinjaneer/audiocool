"""The second server-side review of stage 1e, and what was done about its findings. Each test is
the behaviour a finding asks for, and failed on the tree as it was reviewed: a job's progress is
shown as it comes until the job makes way for somebody else's recording, so that a GPU failure's
retry on the processor shows from its start, on the single-user app as on main (R1); a job's
phases beside somebody else's recording are those it has with nobody recording (R3); and a GPU
failure's words don't name the GPU on a server people sign in to (R8a). The people are
test_spaces.py's invented ones; the engines and GPUs are stand-ins."""

from __future__ import annotations

import pytest

from audiocool_desktop.engines import ModelSpec, Registry
from audiocool_desktop.engines.fake import FakeEngine
from conftest import Env, wait_for
from test_jobs import transcribe
from test_review_isolation import cpu_shared  # noqa: F401 (a fixture)
from test_sharing_the_server import Made, detector, phone_job, record, shared, status  # noqa: F401 (fixtures)
from test_spaces import ADA, BOB

OUT_OF_MEMORY = ("CUDA out of memory. Tried to allocate 2.00 GiB. GPU 1 has a total capacity of 23.68 GiB of which 1.12 GiB "
                 "is free. Of the allocated memory 20.1 GiB is allocated by PyTorch (device cuda:1)")


def _shown(env) -> list:
    """Every (job id, fraction, phase) the queue is told of (what the Jobs page then shows)."""
    seen: list = []
    plain = env.app.jobs.runner

    def runner(job, progress, cancelled):
        def told(fraction, phase=None):
            seen.append((job["id"], fraction, phase))
            progress(fraction, phase)

        return plain(job, told, cancelled)

    env.app.jobs.runner = runner
    return seen


# ---------------------------------------------------------------------------------------------
# R1: the single-user app shows a GPU failure's retry on the processor from its start, as on main


class HalfThenFails(FakeEngine):
    """On the GPU, gets half way and runs out of memory; on the processor, runs through."""

    def transcribe_file(self, path, progress=lambda f, phase=None: None, cancelled=lambda: False):
        if self.device == "cuda":
            progress(0.0, "Reading the audio")
            progress(0.6, "Transcribing")
            raise RuntimeError(OUT_OF_MEMORY)
        progress(0.0, "Reading the audio")
        progress(0.3, "Transcribing")
        return super().transcribe_file(path, progress, cancelled)


def test_single_user_a_retry_on_the_processor_after_a_gpu_failure_shows_its_progress_from_the_start(tmp_path):
    """On main the retry on the processor is shown from its start: its phase "Reading the audio"
    at 0, then on. The reviewed tree hid every fraction below the most shown, and its phase with
    it, for every job; only a job that has made way is to be shown so."""
    env = Env(tmp_path, cuda=True)
    try:
        made = []

        def factory(dev):
            made.append(HalfThenFails("flaky", "Flaky", dev))
            return made[-1]

        env.app.registry = env.registry = Registry([ModelSpec("flaky", "Flaky", "test", "cuda", factory)], cuda=True)
        env.app.jobs.runner = env.app.run_job
        seen = _shown(env)
        env.sync_with_audio()
        transcribe(env, {"model": "flaky"})
        env.wait_jobs()
        job = env.app.jobs.for_session("a1b2c3d4e5f6")[0]
        assert job["status"] == "done" and job["device"] == "cpu", job
        assert [e.device for e in made] == ["cuda", "cpu"]
        after = seen[[i for i, (_, f, _) in enumerate(seen) if f == 0.6][0] + 1:]
        assert [(f, p) for _, f, p in after][:2] == [(0.0, "Reading the audio"), (0.3, "Transcribing")], seen
        # And the single-user app's words of the failure are torch's own, as on main.
        assert job["info"] == f"Ran on the CPU because the GPU failed: {OUT_OF_MEMORY[:160]}"
    finally:
        env.close()


# ---------------------------------------------------------------------------------------------
# R3: a job's phases don't say that somebody else is recording


def _phases_of(seen: list, job_id: str) -> list:
    return [p for j, _, p in seen if j == job_id and p]


def _phases_alone_and_beside(server) -> tuple[list, list]:
    """The phases of a job of Bob's with nobody recording (the model already loaded by a job
    before it), and of one beside Ada's recording."""
    env = server.env
    server.code(ADA), server.code(BOB)
    phone_job(server, BOB, "b0b0b0b0b0b1")  # his first job loads the model
    env.wait_jobs()
    seen = _shown(env)
    alone = phone_job(server, BOB, "b0b0b0b0b0b2")
    env.wait_jobs()
    stream = record(server, ADA)
    try:
        beside = phone_job(server, BOB, "b0b0b0b0b0b3")
        assert wait_for(lambda: status(server, BOB, beside)["status"] == "done", 15), status(server, BOB, beside)
        return _phases_of(seen, alone["id"]), _phases_of(seen, beside["id"])
    finally:
        server.ui(ADA, "POST", f"/streams/{stream['id']}/end")
        env.wait_jobs()


def test_with_no_gpu_a_jobs_phases_beside_a_recording_are_those_it_has_with_nobody_recording(cpu_shared):
    """Beside somebody else's recording a job runs on a model of its own (App._engine_apart),
    which showed "Loading <model>" where the same job with nobody recording, its model loaded
    already, showed none. Signed in, the loading phase is shown every time."""
    alone, beside = _phases_alone_and_beside(cpu_shared)
    assert alone == beside == ["Loading Fake best"], (alone, beside)


@pytest.mark.parametrize("shared", [[20000, 20000]], indirect=True)
def test_with_two_gpus_a_jobs_phases_beside_a_recording_are_those_it_has_with_nobody_recording(shared):
    alone, beside = _phases_alone_and_beside(shared)
    assert alone == beside == ["Loading Fake best"], (alone, beside)


def test_the_single_user_app_shows_loading_only_where_the_model_isnt_loaded(env):
    """As on main: the second job of a loaded model has no loading phase."""
    seen = _shown(env)
    env.sync_with_audio()
    transcribe(env)
    env.wait_jobs()
    transcribe(env)
    env.wait_jobs()
    first, second = (j["id"] for j in sorted(env.app.jobs.for_session("a1b2c3d4e5f6"), key=lambda j: j["createdAt"]))
    assert _phases_of(seen, first)[0] == f"Loading {env.registry.get(env.registry.default_id).name}", _phases_of(seen, first)
    assert not [p for p in _phases_of(seen, second) if p.startswith("Loading")]


# ---------------------------------------------------------------------------------------------
# R8a: a GPU failure's words don't name the GPU, on a server people sign in to


@pytest.mark.parametrize("shared", [[20000, 20000]], indirect=True)
def test_signed_in_a_gpu_failure_doesnt_say_which_gpu(shared, monkeypatch):
    """Beside somebody else's recording a job has a GPU of its own, another than the one its
    owner's jobs usually have; torch's words of a failure name it ("GPU 1 has ...")."""
    plain = Made.transcribe_file

    def fails_on_the_gpu(self, path, progress=lambda f, phase=None: None, cancelled=lambda: False):
        if self.device == "cuda" and not self.calls and not self.contexts:
            self.contexts.append("failed")
            raise RuntimeError(OUT_OF_MEMORY)
        return plain(self, path, progress, cancelled)

    monkeypatch.setattr(Made, "transcribe_file", fails_on_the_gpu)
    server, env = shared, shared.env
    server.code(ADA), server.code(BOB)
    stream = record(server, ADA)
    try:
        job = phone_job(server, BOB)
        assert wait_for(lambda: status(server, BOB, job)["status"] == "done", 15), status(server, BOB, job)
        info = status(server, BOB, job)["info"]
        assert info.startswith("Ran on the CPU because the GPU failed: CUDA out of memory"), info
        assert "GPU 1" not in info and "cuda:1" not in info and "The GPU has a total capacity" in info, info
    finally:
        server.ui(ADA, "POST", f"/streams/{stream['id']}/end")
        env.wait_jobs()
