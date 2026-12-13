"""Which GPU each model goes on (gpus.py): the one with the most free memory that has room for it,
chosen each time a model is loaded, from what nvidia-smi says then. With stand-ins for nvidia-smi,
the GPUs and the models: no GPU is needed."""

from __future__ import annotations

import os
import subprocess
import sys
import time
import types
from dataclasses import replace

import numpy as np
import pytest

from audiocool_desktop import gpus
from audiocool_desktop import summaries as sm
from audiocool_desktop.engines import ModelSpec, Registry
from audiocool_desktop.engines.base import SR
from audiocool_desktop.engines.fake import EnergyDetector, FakeEngine
from audiocool_desktop.engines.live import default_live
from audiocool_desktop.gpus import Gpu
from audiocool_desktop.summaries import Summaries
from conftest import ROOT, Env
from test_summaries import fake_launcher, make_ready

#: Eight GPUs of 24 GB as nvidia-smi lists them, most of them partly taken by other programs.
LISTED = """\
0, GPU-a0000000-0000-4000-8000-000000000000, 23800, 24564
1, GPU-a1111111-1111-4111-8111-111111111111, 10200, 24564
2, GPU-a2222222-2222-4222-8222-222222222222, 9900, 24564
3, GPU-a3333333-3333-4333-8333-333333333333, 21500, 24564
4, GPU-a4444444-4444-4444-8444-444444444444, 9900, 24564
5, GPU-a5555555-5555-4555-8555-555555555555, 1700, 24564
6, GPU-a6666666-6666-4666-8666-666666666666, 10400, 24564
7, GPU-a7777777-7777-4777-8777-777777777777, 2000, 24564
"""
#: What each program holds of them: this one (4242) a little of GPU 0 and a model on GPU 3.
HELD = """\
GPU-a0000000-0000-4000-8000-000000000000, 4242, 300
GPU-a1111111-1111-4111-8111-111111111111, 5151, 14000
GPU-a3333333-3333-4333-8333-333333333333, 4242, 4500
GPU-a5555555-5555-4555-8555-555555555555, 6161, 22000
"""


def eight(**changed: tuple[int, int]) -> list[Gpu]:
    """The eight GPUs as this process sees them with nothing of its own on them, with ``changed``
    ones (``gpu3=(free, mine)``) holding other figures."""
    out = []
    for line in LISTED.splitlines():
        index, uuid, free, total = (field.strip() for field in line.split(","))
        gpu = Gpu(int(index), int(index), uuid, int(free), int(total))
        if f"gpu{index}" in changed:
            gpu = replace(gpu, free_mib=changed[f"gpu{index}"][0], mine_mib=changed[f"gpu{index}"][1])
        out.append(gpu)
    return out


@pytest.fixture
def smi(tmp_path, monkeypatch):
    """Puts a stand-in for nvidia-smi first on the PATH: ``smi(gpus, held, status)`` has it answer
    its two questions with those lines (and that exit status) and write down what it was asked."""
    tool = tmp_path / "bin" / "nvidia-smi"
    tool.parent.mkdir()
    monkeypatch.setenv("PATH", f"{tool.parent}{os.pathsep}{os.environ['PATH']}")

    def answer(listed: str, held: str = "", status: int = 0) -> None:
        (tmp_path / "gpus.csv").write_text(listed)
        (tmp_path / "held.csv").write_text(held)
        tool.write_text(f'#!/bin/sh\necho "$@" >> "{tmp_path}/asked"\ncase "$1" in\n'
                        f'  --query-gpu=*) cat "{tmp_path}/gpus.csv" ;;\n  --query-compute-apps=*) cat "{tmp_path}/held.csv" ;;\nesac\nexit {status}\n')
        tool.chmod(0o755)

    return answer


# ---------------------------------------------------------------------------------------------
# The GPUs, as nvidia-smi has them


def test_the_gpus_are_as_nvidia_smi_lists_them_numbered_as_cuda_numbers_them(smi, tmp_path):
    smi(LISTED, HELD)
    found = gpus.query({}, pid=4242)
    assert [(gpu.index, gpu.cuda, gpu.free_mib, gpu.total_mib, gpu.mine_mib) for gpu in found] == [
        (0, 0, 23800, 24564, 300), (1, 1, 10200, 24564, 0), (2, 2, 9900, 24564, 0), (3, 3, 21500, 24564, 4500),
        (4, 4, 9900, 24564, 0), (5, 5, 1700, 24564, 0), (6, 6, 10400, 24564, 0), (7, 7, 2000, 24564, 0)]
    assert found[3].uuid == "GPU-a3333333-3333-4333-8333-333333333333"
    assert (tmp_path / "asked").read_text().splitlines() == [
        "--query-gpu=index,uuid,memory.free,memory.total --format=csv,noheader,nounits",
        "--query-compute-apps=gpu_uuid,pid,used_memory --format=csv,noheader,nounits"]

    # Where CUDA_VISIBLE_DEVICES is set, this process may use the GPUs it names, numbered in its order.
    def visible(value: str) -> list[tuple[int, int]]:
        return [(gpu.index, gpu.cuda) for gpu in gpus.query({"CUDA_VISIBLE_DEVICES": value}, pid=4242)]

    assert visible("5,2") == visible(" 5 , 2 ") == [(5, 0), (2, 1)]
    assert visible("GPU-a3333333") == [(3, 0)]  # by its UUID, or the start of one
    # CUDA takes the GPUs it names up to the first it can't use (NVIDIA's own example), and none for "" or "-1".
    assert visible("0,2,-1,1") == visible("0,2,9,1") == [(0, 0), (2, 1)]
    assert visible("") == visible("-1") == []


def test_where_nvidia_smi_cant_say_nothing_is_known(smi, tmp_path, monkeypatch):
    smi("No devices were found\n", status=6)
    assert gpus.query({}) is None
    smi("0, GPU-a0000000-0000-4000-8000-000000000000, [N/A], 24564\n")
    assert gpus.query({}) is None
    # Without what each program holds, this one holds nothing, as far as anybody knows.
    smi(LISTED, "GPU-a3333333-3333-4333-8333-333333333333, 4242, [N/A]\n")
    assert [gpu.mine_mib for gpu in gpus.query({}, pid=4242)] == [0] * 8
    monkeypatch.setenv("PATH", str(tmp_path / "nowhere"))
    assert gpus.query({}) is None


# ---------------------------------------------------------------------------------------------
# The choice


def test_a_model_goes_on_the_gpu_with_the_most_free_memory_that_has_room_for_it():
    found = eight(gpu3=(21500, 4500))
    assert gpus.best(found, 12 * 1024).index == 0
    # Where it is loaded already, it stays as long as that GPU has room for it...
    assert gpus.best(found, 12 * 1024, here=3).index == 3
    # ...and goes elsewhere once it hasn't.
    assert gpus.best(found, 12 * 1024, here=1).index == 0
    assert gpus.best(found, 24 * 1024) is None
    # What this process holds of a GPU counts as free for the model it holds there.
    assert gpus.best(found, 25_000, here=3) is None and gpus.best(found, 25_000, here=3, own=True).index == 3
    # The GPU the server keeps for itself comes before one with more free memory, while it has
    # room; a model loaded elsewhere stays where it is, and one that doesn't fit there goes elsewhere.
    kept = [replace(gpu, kept=gpu.index == 3) for gpu in found]
    assert gpus.best(kept, 12 * 1024).index == 3 and gpus.best(kept, 12 * 1024, here=0).index == 0
    assert gpus.best(kept, 22 * 1024).index == 0


def test_with_no_room_anywhere_it_looks_again_for_a_while_then_takes_the_most_free(monkeypatch):
    monkeypatch.setattr(gpus, "EVERY_S", 0.01)
    full = eight(gpu0=(9_000, 0), gpu3=(12_000, 0))
    answers, asked = [full, full, eight()], []

    def read():
        asked.append(1)
        return answers[min(len(asked), len(answers)) - 1]

    # A model of 15 GB: the memory comes free on the third look.
    assert gpus.choose(read, 15_000).index == 0 and len(asked) == 3
    # It doesn't: after the wait, the GPU with the most free memory.
    began = time.monotonic()
    assert gpus.choose(lambda: full, 15_000, wait_s=0.1).index == 3 and time.monotonic() - began < 5
    # A cancel ends the wait there and then.
    asked.clear()
    assert gpus.choose(lambda: asked.append(1) or full, 15_000, cancelled=lambda: True).index == 3 and len(asked) == 1
    # Where nvidia-smi can't say, or there is no GPU to choose, none is chosen.
    assert gpus.choose(lambda: None, 15_000) is None and gpus.choose(lambda: [], 15_000) is None


def test_a_program_started_on_a_gpu_sees_that_one_alone():
    assert gpus.environment(3, {}) == {"CUDA_DEVICE_ORDER": "PCI_BUS_ID", "CUDA_VISIBLE_DEVICES": "3"}
    # Where this process may use some GPUs only, its GPU N is the Nth of them, named as they are named there.
    assert gpus.environment(1, {"CUDA_VISIBLE_DEVICES": "5, 2"}) == {"CUDA_DEVICE_ORDER": "PCI_BUS_ID", "CUDA_VISIBLE_DEVICES": "2"}
    assert gpus.environment(0, {"CUDA_VISIBLE_DEVICES": "GPU-a3333333"})["CUDA_VISIBLE_DEVICES"] == "GPU-a3333333"
    # With no GPU chosen, it sees what this process sees.
    assert gpus.environment(None, {"CUDA_VISIBLE_DEVICES": "5,2"}) == {}


def test_cuda_numbers_the_gpus_as_nvidia_smi_does():
    """Whatever CUDA_DEVICE_ORDER was, the app has CUDA number the GPUs by the PCI bus, as nvidia-smi does."""
    out = subprocess.run([sys.executable, "-c", "import os, audiocool_desktop; print(os.environ['CUDA_DEVICE_ORDER'])"],
                         cwd=ROOT, env={**os.environ, "CUDA_DEVICE_ORDER": "FASTEST_FIRST"}, capture_output=True, text=True, timeout=120)
    assert out.stdout.strip() == "PCI_BUS_ID", out.stderr


# ---------------------------------------------------------------------------------------------
# The speech models, in this process


class Placed(FakeEngine):
    """A stand-in model that writes down where it is made for and where it is let go of."""

    def __init__(self, device: str, log: list):
        super().__init__("best", "Best", device)
        self.log = log
        log.append(("made", device))

    def unload(self) -> None:
        self.log.append(("unloaded", self.torch_device))


def registry(read, log: list) -> Registry:
    return Registry([ModelSpec("best", "Best", "for tests", "cuda", lambda dev: Placed(dev, log), gpu_mib=12 * 1024),
                     ModelSpec("small", "Small", "for tests", "cpu", lambda dev: FakeEngine("small", "Small", dev))],
                    cuda=True, nvidia_smi=read)


def test_a_speech_model_is_loaded_on_the_gpu_chosen_for_it_and_is_said_to_run_on_the_gpu():
    log, now, asked = [], [eight()], []

    def read():
        asked.append(1)
        return now[0]

    reg = registry(read, log)
    engine = reg.engine("best")
    assert log == [("made", "cuda:0")] and (engine.device, engine.gpu, engine.torch_device) == ("cuda", 0, "cuda:0")
    assert reg.is_loaded("best") and [m["device"] for m in reg.describe()] == ["cuda", "cpu"]
    # Its number is CUDA's in this process: where it may use GPUs 5 and 3 alone, GPU 3 is its "cuda:1".
    reg.unload()
    now[0] = gpus.usable(eight(), "5,3")
    assert reg.engine("best").torch_device == "cuda:1"
    # A model for the CPU, or the CPU after a GPU failure, asks nothing of nvidia-smi.
    asked.clear()
    assert reg.engine("small").torch_device == "cpu" and reg.engine("best", device="cpu").torch_device == "cpu" and asked == []
    # Where nothing says which GPUs there are, the model is made for "cuda", whichever CUDA starts with.
    now[0] = None
    assert reg.engine("best").torch_device == "cuda" and log[-1] == ("made", "cuda")


def test_a_model_left_loaded_moves_before_a_job_only_once_its_gpu_has_no_room_for_it():
    log, now, asked = [], [eight()], []

    def read():
        asked.append(1)
        return now[0]

    reg = registry(read, log)
    first = reg.engine("best", starting=True)
    assert log == [("made", "cuda:0")]
    # Another program takes most of GPU 0. Counting the 5 GB this model holds there, it has room still: it stays.
    now[0] = eight(gpu0=(9_000, 5_000))
    assert reg.engine("best", starting=True) is first and log == [("made", "cuda:0")]
    # Within a job, or between two steps of live text, nvidia-smi isn't asked.
    asked.clear()
    assert reg.engine("best") is first and asked == []
    # Once it hasn't room there, the next job has it on the GPU with the most free memory that has.
    now[0] = eight(gpu0=(2_000, 5_000))
    moved = reg.engine("best", starting=True)
    assert log == [("made", "cuda:0"), ("unloaded", "cuda:0"), ("made", "cuda:3")] and moved.torch_device == "cuda:3"
    # Where no other GPU has room either (6 GB free on each), it stays where it is.
    now[0] = [replace(gpu, free_mib=1_000 if gpu.index == 3 else 6_000) for gpu in eight(gpu3=(1_000, 5_000))]
    assert reg.engine("best", starting=True) is moved and log[-1] == ("made", "cuda:3")


def transcribe(env, sid: str = "a1b2c3d4e5f6") -> dict:
    r = env.client.post(f"/api/v1/sessions/{sid}/transcribe", headers=env.auth, json={"model": "best"})
    assert r.status_code == 202, r.text
    env.wait_jobs()
    return env.app.jobs.for_session(sid)[-1]


def test_a_job_moves_the_model_off_a_gpu_that_has_filled_up_since_the_last(tmp_path):
    env = Env(tmp_path, cuda=True)
    try:
        log, now = [], [eight()]
        env.app.registry = env.registry = registry(lambda: now[0], log)
        env.sync_with_audio()
        job = transcribe(env)
        assert (job["status"], job["device"]) == ("done", "cuda") and log == [("made", "cuda:0")]
        now[0] = eight(gpu0=(1_000, 5_000))  # somebody else's job lands on GPU 0
        assert transcribe(env)["status"] == "done"
        assert log == [("made", "cuda:0"), ("unloaded", "cuda:0"), ("made", "cuda:3")]
    finally:
        env.close()


def test_live_text_for_a_recording_that_starts_is_written_on_a_gpu_with_room():
    log, now = [], [eight()]
    reg = registry(lambda: now[0], log)
    reg.engine("best", starting=True)  # left loaded on GPU 0 by a job
    now[0] = eight(gpu0=(1_000, 5_000))
    live = default_live(reg, detector=EnergyDetector)
    live.load()
    assert live.loaded and log[-2:] == [("unloaded", "cuda:0"), ("made", "cuda:3")]


class Stop(Exception):
    pass


def stand_in_transformers(monkeypatch, made: list) -> None:
    """In place of Hugging Face Transformers: models that write down what they are loaded as and
    where they are put, and processors with just enough in them for the engines to load."""

    class Model:
        config = types.SimpleNamespace(encoder_config=types.SimpleNamespace(subsampling_factor=8))

        @classmethod
        def from_pretrained(cls, repo, dtype=None):
            model = cls()
            model.repo, model.dtype, model.device = repo, dtype, None
            made.append(model)
            return model

        def to(self, device):
            self.device = device
            return self

        def eval(self):
            return self

    class Tokenizer:
        pad_token_id, all_special_ids = 0, [0]

        def __len__(self):
            return 3

        def convert_ids_to_tokens(self, ids):
            return ["<blank>", "▁a", "b"][: len(ids)]

    class Processor:
        @classmethod
        def from_pretrained(cls, repo):
            return types.SimpleNamespace(tokenizer=Tokenizer(), blank_token_id=0,
                                         feature_extractor=types.SimpleNamespace(hop_length=160, sampling_rate=SR))

    module = types.ModuleType("transformers")
    module.AutoProcessor = Processor
    module.ParakeetForTDT = module.Qwen3ASRForConditionalGeneration = module.AutoModelForTokenClassification = Model
    monkeypatch.setitem(sys.modules, "transformers", module)


def test_the_speech_models_and_what_they_are_given_go_on_the_gpu_chosen_for_them(monkeypatch):
    import torch

    from audiocool_desktop.engines import parakeet, qwen3

    made, put = [], []
    stand_in_transformers(monkeypatch, made)
    monkeypatch.setattr(qwen3, "quiet_transformers", lambda: None)
    monkeypatch.setattr(parakeet, "quiet_transformers", lambda: None)

    class Inputs(dict):
        def to(self, *where):
            put.append(where)
            raise Stop()

    # Qwen3-ASR and its aligner, both on GPU 2 of this process, and what each is given.
    engine = qwen3.Qwen3Engine("qwen3-asr-1.7b", "Qwen3-ASR 1.7B", "cuda:2")
    engine.load()
    assert [(m.repo, m.device, m.dtype) for m in made] == [("Qwen/Qwen3-ASR-1.7B-hf", "cuda:2", torch.bfloat16),
                                                           ("Qwen/Qwen3-ForcedAligner-0.6B-hf", "cuda:2", torch.bfloat16)]
    engine.processor = types.SimpleNamespace(apply_transcription_request=lambda **asked: Inputs())
    engine.aligner_processor = types.SimpleNamespace(prepare_forced_aligner_inputs=lambda **asked: (Inputs(), [[]]))
    with pytest.raises(Stop):
        engine._generate([np.zeros(SR, np.float32)], "")
    with pytest.raises(Stop):
        engine._align_batch([np.zeros(SR, np.float32)], ["hello"])
    assert put == [("cuda:2", torch.bfloat16)] * 2 and engine.device == "cuda"  # as the job and the transcript say

    # Parakeet, on GPU 1, and the audio it is given.
    made.clear()
    engine = parakeet.ParakeetEngine("parakeet-tdt-0.6b-v3", "Parakeet TDT 0.6B v3", "cuda:1")
    engine.load()
    assert [(m.device, m.dtype) for m in made] == [("cuda:1", torch.bfloat16)]
    seen = []

    def features(extractor, chunks, device):
        seen.append(device)
        raise Stop()

    monkeypatch.setattr(parakeet, "features", features)
    with pytest.raises(Stop):
        engine.recognize([np.zeros(SR, np.float32)], [0.0], lambda *args: None, lambda: False)
    assert seen == ["cuda:1"]


# ---------------------------------------------------------------------------------------------
# The summary model, a program of its own


def test_the_summary_model_starts_on_a_gpu_with_room_and_waits_a_little_for_one(tmp_path, monkeypatch):
    monkeypatch.setattr(gpus, "EVERY_S", 0.01)
    full = [replace(gpu, free_mib=min(gpu.free_mib, 12_000)) for gpu in eight()]
    answers, asked, launched = [full, full, eight()], [], []

    def read():
        asked.append(1)
        return answers[min(len(asked), len(answers)) - 1]

    launch = fake_launcher(tmp_path)
    s = Summaries(tmp_path / "summaries", launcher=lambda *args: launched.append(s.gpu) or launch(*args), nvidia_smi=read)
    make_ready(s)
    try:
        # No GPU has the 14.8 GB it needs, until the third look: then GPU 0 has.
        s.start(fast=True)
        assert [gpu.index for gpu in launched] == [0] and len(asked) == 3 and s.status()["running"]
    finally:
        s.close()


def test_with_no_gpu_that_has_room_the_summary_model_doesnt_start_and_says_why(tmp_path, monkeypatch):
    monkeypatch.setattr(gpus, "WAIT_S", 0.05)
    monkeypatch.setattr(gpus, "EVERY_S", 0.01)
    full = [replace(gpu, free_mib=min(gpu.free_mib, 12_000)) for gpu in eight()]
    # It is started on the GPU with the most free memory, where it runs out (the stand-in says so as llama.cpp does).
    s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path, "die"), nvidia_smi=lambda: full)
    make_ready(s)
    try:
        with pytest.raises(RuntimeError) as failed:
            s.start(fast=True)
        assert str(failed.value) == ("Gemma 4 26B wouldn't start: the GPU ran out of memory as it loaded. It needs about 14.8 GB "
                                     "of a GPU's memory, and GPU 0 had 11.7 GB free as it started. Ask again when a GPU has that free.")
        assert not s.status()["running"]
        # A cancel while it waits for a GPU with room starts nothing.
        launched = []
        s._launcher = lambda *args: launched.append(1)
        with pytest.raises(sm.Cancelled):
            s.start(fast=True, cancelled=lambda: True)
        assert launched == []
    finally:
        s.close()


def test_the_summary_models_server_sees_the_gpu_chosen_alone_and_has_to_be_all_on_it(tmp_path, monkeypatch):
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "2,3")
    s = Summaries(tmp_path / "summaries")
    s.server_path.parent.mkdir(parents=True)
    # In place of llama-server: a script that writes down the GPUs it may use and what it was started with.
    s.server_path.write_text('#!/bin/sh\nhere=$(dirname "$0")\necho "$CUDA_VISIBLE_DEVICES $CUDA_DEVICE_ORDER" > "$here/gpu"\necho "$@" > "$here/args"\n')
    s.server_path.chmod(0o755)
    try:
        s.gpu = Gpu(3, 1, "GPU-a3333333-3333-4333-8333-333333333333", 21_500, 24_564)
        s._launch_llama(s.model_path, 4321, tmp_path / "log").wait(10)
        assert (s.server_path.parent / "gpu").read_text().split() == ["3", "PCI_BUS_ID"]
        # Every layer of the model on that GPU, or no start: nothing put on the CPU to make it fit.
        assert " --fit off -ngl all " in (s.server_path.parent / "args").read_text()
        # With no GPU chosen, it may use those this process may.
        s.gpu = None
        s._launch_llama(s.model_path, 4321, tmp_path / "log").wait(10)
        assert (s.server_path.parent / "gpu").read_text().split() == ["2,3", "PCI_BUS_ID"]
    finally:
        s.close()
