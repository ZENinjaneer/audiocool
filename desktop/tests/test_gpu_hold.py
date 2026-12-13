"""A server that keeps one GPU's memory for itself (gpus.HOLD, gpuhold.py): other programs find
that GPU full, and the server's own models and programs are given room from what it holds as they
start, and give it back as they end. With a stand-in for the GPU's memory that behaves as the
driver and PyTorch's caching allocator do (fake_gpu_memory.py), stand-ins for nvidia-smi's readings
and small Python programs for the hybrid's parts, Pandemonium and llama.cpp's server: no GPU is
needed. Without the setting nothing changes at all."""

from __future__ import annotations

import logging
import math
import sys
import threading
import time
import types

import pytest

from audiocool_desktop import gpuhold, gpus
from audiocool_desktop import summaries as sm
from audiocool_desktop.engines import Cancelled, Engine, ModelSpec, Registry
from audiocool_desktop.engines.hybrid import HybridEngine
from audiocool_desktop.engines.pandemonium import PandemoniumEngine
from audiocool_desktop.gpus import Gpu, NoRoomYet, RoomWait
from audiocool_desktop.summaries import Summaries
from conftest import Env, wait_for
from fake_gpu_memory import MIB, FakeGpuMemory, FakeModel
from test_spaces import ADA, BOSS, server  # noqa: F401 (server is a fixture)
from test_summaries import fake_launcher, make_ready

GB = 1024
TOTAL = 24_564
LEAVE = gpuhold.LEAVE_MIB
#: The most the driver has free once the hold has taken what it can: what it leaves, and less than
#: its smallest placeholder more.
FULL = LEAVE + gpuhold.CHUNKS_MIB[-1]
HELD_UUID = "GPU-b1111111-1111-4111-8111-111111111111"
OTHER_UUID = "GPU-c3333333-3333-4333-8333-333333333333"
#: The GPU held: nvidia-smi's GPU 1, the server's "cuda:0".
HELD = Gpu(1, 0, HELD_UUID, 20_000, TOTAL)


def readings(memory: FakeGpuMemory, other_free: int = 9_000, mine: bool = False):
    """nvidia-smi as it would read the fake GPU (the held one) and another GPU that has
    ``other_free`` MiB free. ``mine``: it lists this process's memory on the held GPU, as on a
    machine of its own; else none, as in a container."""

    def read() -> list[Gpu]:
        own = (memory.context + memory.reserved) // MIB if mine else 0
        return [Gpu(1, 0, HELD_UUID, memory.free_mib(), TOTAL, own), Gpu(3, 1, OTHER_UUID, other_free, TOTAL)]

    read.looks = 0
    return read


@pytest.fixture
def hold_of():
    """Makes a hold of the fake GPU the server's (gpuhold.install), its thread started with
    ``run``, and lets go of it after the test."""
    made: list[gpuhold.Hold] = []

    def make(memory: FakeGpuMemory, run: bool = False, every_s: float = 0.02) -> gpuhold.Hold:
        hold = gpuhold.Hold(HELD, memory, every_s=every_s)
        gpuhold.install(hold)
        made.append(hold)
        if run:
            hold.start()
        return hold

    yield make
    gpuhold.install(None)
    for hold in made:
        hold.stop()


class InGpu(Engine):
    """A stand-in speech model loaded in this process with "PyTorch" (the fake GPU's allocator):
    tensors of the sizes given, in MiB. As Qwen3-ASR's, its unload empties the cache."""

    def __init__(self, device: str, memory: FakeGpuMemory, sizes: list[float], fail: str | None = None):
        super().__init__("best", "Best", device)
        self.model, self.fail, self.up = FakeModel(memory, sizes), fail, False

    @property
    def loaded(self) -> bool:
        return self.up

    def load(self) -> None:
        if self.fail:
            raise RuntimeError(self.fail)
        self.model.load()
        self.up = True

    def unload(self) -> None:
        self.model.unload()
        self.up = False
        gpuhold.empty_cache()


#: A model's tensors: some larger than the smaller placeholders, none larger than the largest.
SIZES = [1536, 700, 300, 300, 64, 8, 1, 0.5, 1200, 900]


def registry(read, memory: FakeGpuMemory, sizes=SIZES, wait: bool = False, fail: str | None = None) -> Registry:
    return Registry([ModelSpec("best", "Best", "for tests", "cuda", lambda dev: InGpu(dev, memory, sizes, fail), gpu_mib=8 * GB)],
                    cuda=True, nvidia_smi=read, wait_for_room=wait)


# ---------------------------------------------------------------------------------------------
# The setting


def test_without_the_setting_nothing_changes_at_all(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG, logger="audiocool_desktop.gpuhold")
    asked = []
    for environ in ({}, {gpus.HOLD: ""}, {gpus.HOLD: " "}, {gpus.HOLD: "no"}, {gpus.HOLD: "false"}, {gpus.HOLD: "Off"}, {gpus.HOLD: "0"}):
        assert gpuhold.start(environ, memory=lambda: asked.append("memory"), read=lambda: asked.append("nvidia-smi")) is None
    assert asked == [] and caplog.records == [] and gpuhold.current() is None and gpuhold.describe() is None
    # What nvidia-smi says is what every look for room is given, the very same list.
    found = [Gpu(1, 0, HELD_UUID, 9_000, TOTAL, 300)]
    assert gpuhold.reading(lambda: found)() is found
    reg = Registry([], cuda=True, nvidia_smi=lambda: found)
    assert reg._nvidia_smi() is found
    s = Summaries(tmp_path, launcher=fake_launcher(tmp_path), nvidia_smi=lambda: found)
    assert s._nvidia_smi() is found
    s.close()
    # Nothing is lent, and PyTorch's cache is emptied as it was.
    memory = FakeGpuMemory()
    engine = InGpu("cuda:0", memory, [100])
    with gpuhold.room_here(engine, 6 * GB):
        engine.load()
    with gpuhold.room_out("cuda", 0, "SE-DiCoW", 7_680) as lend:
        assert lend is None
    assert gpuhold.lend_out(0, "the summary model", 15_000) is None
    emptied = []
    import torch

    monkeypatch.setattr(torch.cuda, "empty_cache", lambda: emptied.append(1))
    gpuhold.empty_cache()
    assert emptied == [1]
    # And the web UI says that nothing is held.
    env = Env(tmp_path / "app")
    try:
        assert env.ui("GET", "/info").json()["gpuHold"] is None
    finally:
        env.close()
    assert HELD_UUID and gpus.HOLD == "AUDIOCOOL_GPU_HOLD"


FOUND = [Gpu(0, 0, "GPU-aaaa1111-0000-4000-8000-000000000000", 3_000, TOTAL),
         Gpu(1, 1, "GPU-aaaa2222-0000-4000-8000-000000000000", 20_000, TOTAL),
         Gpu(3, 2, "GPU-bbbb3333-0000-4000-8000-000000000000", 10_000, TOTAL)]


@pytest.mark.parametrize("value, index", [
    ("1", 1), ("yes", 1), ("TRUE", 1), ("on", 1),  # the GPU with the most free memory
    ("GPU-bbbb3333-0000-4000-8000-000000000000", 3), ("GPU-bbbb", 3), (" GPU-aaaa1 ", 0),  # its UUID, or the start of one
])
def test_the_setting_names_the_gpu_to_hold(value, index, caplog):
    caplog.set_level(logging.INFO, logger="audiocool_desktop.gpuhold")
    try:
        hold = gpuhold.start({gpus.HOLD: value}, memory=FakeGpuMemory, read=lambda: FOUND, run=False)
        assert hold is not None and hold.gpu.index == index and gpuhold.current() is hold
        # The server's start-up log says which GPU it holds.
        line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("This server holds GPU"))
        assert f"GPU {index} ({hold.gpu.uuid})" in line and gpus.HOLD in line
    finally:
        gpuhold.stop()
    assert gpuhold.current() is None


@pytest.mark.parametrize("value, why", [
    ("GPU-ffff", "names none of the GPUs"), ("GPU-aaaa", "names more than one of the GPUs"),
    # A number is yes or no, and never a GPU's: 1 is yes and 0 is no, so 3 isn't GPU 3 either.
    ("3", "neither yes or no nor a GPU's UUID"), ("7", "neither yes or no nor a GPU's UUID"), ("soon", "neither yes or no nor a GPU's UUID"),
])
def test_a_setting_that_names_no_gpu_holds_none_and_says_so(value, why, caplog):
    caplog.set_level(logging.INFO, logger="audiocool_desktop.gpuhold")
    assert gpuhold.start({gpus.HOLD: value}, memory=FakeGpuMemory, read=lambda: FOUND, run=False) is None
    assert gpuhold.current() is None
    warned = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warned) == 1 and why in warned[0] and "nothing is held" in warned[0]


def test_without_nvidia_smi_or_cuda_nothing_is_held_and_the_log_says_why_once(caplog, monkeypatch):
    caplog.set_level(logging.INFO, logger="audiocool_desktop.gpuhold")
    assert gpuhold.start({gpus.HOLD: "yes"}, memory=FakeGpuMemory, read=lambda: None) is None
    # A PyTorch that has no CUDA: the real allocator says so. It is given a stand-in for PyTorch,
    # as the computer the tests run on may have GPUs, and the real one would take one of them.
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: False)))
    try:
        assert gpuhold.start({gpus.HOLD: "yes"}, read=lambda: FOUND) is None
    finally:
        gpuhold.stop()

    def broken():
        raise OSError("libcuda.so: cannot open shared object file")

    assert gpuhold.start({gpus.HOLD: "yes"}, memory=broken, read=lambda: FOUND) is None
    assert gpuhold.current() is None
    warned = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warned) == 3
    assert "nvidia-smi doesn't say" in warned[0] and "PyTorch can't use the GPU" in warned[1] and "libcuda" in warned[2]


# ---------------------------------------------------------------------------------------------
# Taking what is free


def test_the_hold_takes_the_free_memory_down_to_what_it_leaves(hold_of):
    memory = FakeGpuMemory(others_mib=4_000)
    hold = hold_of(memory)
    took = hold.grow()
    assert LEAVE <= memory.free_mib() < FULL
    assert took == hold.held_mib == memory.reserved // MIB > 19_000
    # Each placeholder is a block of its own (a segment), so that it can be given back by itself.
    assert len(memory.segments) == len(hold._chunks) and 2_048 in {size for size, _ in hold._chunks} <= set(gpuhold.CHUNKS_MIB)
    # Another program finds the GPU full.
    assert not memory.other_takes(GB)
    # Looking again takes nothing more.
    assert hold.grow() == 0


def test_the_hold_grows_when_another_programs_memory_comes_free(hold_of, caplog):
    caplog.set_level(logging.INFO, logger="audiocool_desktop.gpuhold")
    memory = FakeGpuMemory(others_mib=10_000)
    hold = hold_of(memory, run=True)
    assert wait_for(lambda: memory.free_mib() < FULL)
    before = hold.held_mib
    memory.other_frees(6_000)
    assert wait_for(lambda: hold.held_mib >= before + 6_000 - gpuhold.CHUNKS_MIB[-1] and memory.free_mib() < FULL, timeout=3)
    # The log says what it holds as that changes by much, not at each look.
    said = [r.getMessage() for r in caplog.records if r.getMessage().startswith("Holding")]
    assert len(said) == 2 and "GPU 1" in said[-1]


def test_what_this_process_has_cached_is_taken_too(hold_of):
    """A model let go of without PyTorch's cache emptied leaves its memory in the cache, where the
    driver doesn't count it free: the hold takes that too."""
    memory = FakeGpuMemory()
    left = FakeModel(memory, [3_000, 2_000])
    left.load()
    left.unload()
    assert memory.reserved // MIB >= 5_000 and memory.allocated == 0
    hold = hold_of(memory)
    hold.grow()
    assert memory.free_mib() < FULL and memory.spare(0) < gpuhold.CHUNKS_MIB[-1] * MIB


def test_what_a_model_leaves_in_use_in_a_block_it_was_given_doesnt_cost_the_hold_the_block(hold_of):
    """A library's workspace of a few MiB that wasn't made ahead outlives the model that needed
    it, in a block the model was given: the driver can't have that block back, and the hold takes
    the rest of it."""
    memory = FakeGpuMemory(others_mib=500)
    hold = hold_of(memory)
    hold.grow()
    full = hold.held_mib
    with hold.lend_here("Best", 8 * GB):
        workspace = memory.alloc(8 * MIB)
        weights = [memory.alloc(1_500 * MIB) for _ in range(4)]
        for tensor in weights:
            memory.free(tensor)
    hold.empty_cache()
    hold.grow()
    # All but what the workspace has, and less than the smallest placeholder beside it.
    assert full - 8 - gpuhold.CHUNKS_MIB[-1] <= hold.held_mib <= full - 8
    assert memory.spare(0) < gpuhold.CHUNKS_MIB[-1] * MIB and memory.free_mib() < FULL
    # It is looked for once, and not at every look after.
    empties = memory.empties
    for _ in range(3):
        assert hold.grow() == 0
    assert memory.empties == empties
    # A model here is given it again, the driver none the wiser...
    memory.watch()
    with hold.lend_here("Best", 8 * GB):
        again = [memory.alloc(1_500 * MIB) for _ in range(4)]
        assert memory.peak_free // MIB < FULL
        for tensor in again:
            memory.free(tensor)
    # ...and a program is given what the driver can have back, which is the rest.
    hold.empty_cache()
    hold.grow()
    with hold.lend_out("Pandemonium", 12 * GB):
        assert memory.free_mib() >= 12 * GB + LEAVE
    hold.grow()
    assert workspace and full - 8 - gpuhold.CHUNKS_MIB[-1] <= hold.held_mib <= full - 8


def test_pytorchs_workspaces_are_made_before_the_hold_takes_anything_so_none_sits_in_a_models_block(hold_of):
    """PyTorch keeps a workspace of a few MiB for each thread that runs a model's matrix products,
    from the thread's first one on. Made as the hold starts, none is taken later from a block a
    model was given, which the driver couldn't then have back: two such blocks (the live text's
    thread and the job's) left the summary model short of its room on a 24 GB GPU."""
    memory = FakeGpuMemory(others_mib=500)
    hold = hold_of(memory)
    assert not memory.settled
    hold.grow()
    assert memory.settled
    full = hold.held_mib
    for _ in range(2):  # the live text's model, then a job's: each on a thread of its own
        with hold.lend_here("Best", 8 * GB):
            kept = memory.workspace()
            weights = [memory.alloc(1_500 * MIB) for _ in range(4)]
            for tensor in weights:
                memory.free(tensor)
        hold.empty_cache()
        hold.grow()
        assert kept is None and hold.held_mib == full and memory.allocated == full * MIB
    with hold.lend_out("the summary model", sm.NEEDS_MIB):
        assert memory.free_mib() >= sm.NEEDS_MIB + LEAVE
    # Made once, as the hold takes its first placeholder, and not at each look.
    memory.settled = False
    hold.grow()
    assert not memory.settled


def test_workspaces_that_cant_be_made_ahead_dont_keep_the_hold_from_taking_the_gpu(hold_of, caplog):
    class Unsettled(FakeGpuMemory):
        def settle(self, cuda: int) -> None:
            raise RuntimeError("no cuBLAS here")

    memory = Unsettled(others_mib=500)
    hold = hold_of(memory)
    with caplog.at_level(logging.WARNING, logger="audiocool_desktop.gpuhold"):
        assert hold.grow() > 19_000 and LEAVE <= memory.free_mib() < FULL
    assert "couldn't be made ahead" in caplog.text


def test_the_workspaces_are_made_by_threads_alive_at_once_each_with_a_product_of_its_own():
    """PyTorch gives a thread a cuBLAS handle of its own only while every other is some living
    thread's: so the threads that make them stay until each has run its product. The products
    run one at a time, as PyTorch doesn't lock where it keeps the workspaces. One that fails
    doesn't hold the others up."""

    class Ones:
        def __init__(self, torch):
            self.torch = torch

        def __matmul__(self, other):
            torch = self.torch
            with torch.lock:
                torch.inside += 1
                torch.most = max(torch.most, torch.inside)
            time.sleep(0.005)
            with torch.lock:
                torch.inside -= 1
                torch.products.append(threading.current_thread().name)
                torch.alive.append(sum(t.name.startswith("gpu-hold-settle-") for t in threading.enumerate()))
                if torch.fail and len(torch.products) == 3:
                    raise RuntimeError("CUDA error")
            return self

        def sum(self):
            return self

        def item(self) -> float:
            return 256.0

    class Torch:
        def __init__(self, fail: bool = False):
            self.lock, self.products, self.alive, self.devices, self.fail = threading.Lock(), [], [], set(), fail
            self.inside = self.most = 0

        def ones(self, *shape, device):
            self.devices.add(device)
            return Ones(self)

    for fail in (False, True):
        memory = object.__new__(gpuhold.TorchMemory)
        memory.torch = Torch(fail)
        memory.settle(2)
        assert len(set(memory.torch.products)) == gpuhold.HANDLES and memory.torch.devices == {"cuda:2"}
        assert max(memory.torch.alive) == gpuhold.HANDLES and memory.torch.most == 1
        assert wait_for(lambda: not any(t.name.startswith("gpu-hold-settle-") for t in threading.enumerate()))


def test_a_product_that_hangs_ends_the_making_of_workspaces_and_none_is_made_once_it_is_over(monkeypatch):
    """The making gives up after SETTLE_S. The threads that hadn't had their turn by then run no
    product afterwards: a workspace made then could sit in a block a model has been given."""
    monkeypatch.setattr(gpuhold, "SETTLE_S", 0.3)
    hang, products = threading.Event(), []

    class Ones:
        def __matmul__(self, other):
            products.append(threading.current_thread().name)
            hang.wait(10)
            return self

        def sum(self):
            return self

        def item(self) -> float:
            return 256.0

    memory = object.__new__(gpuhold.TorchMemory)
    memory.torch = types.SimpleNamespace(ones=lambda *shape, device: Ones())
    began = time.monotonic()
    try:
        memory.settle(0)
        assert time.monotonic() - began < 5 and len(products) == 1
    finally:
        hang.set()
    assert wait_for(lambda: not any(t.name.startswith("gpu-hold-settle-") for t in threading.enumerate()))
    assert len(products) == 1


def test_the_servers_start_waits_for_the_holds_first_look_but_not_for_good(monkeypatch, caplog):
    """As the server starts, the hold's first look is over before anything else of the server's
    runs: the workspaces are made with no model about, and the GPU is taken before the server
    answers. A first look that takes too long doesn't keep the server from starting."""

    class Slow(FakeGpuMemory):
        def __init__(self) -> None:
            super().__init__(cuda=1)  # FOUND's GPU with the most free memory is the process's second

        def settle(self, cuda: int) -> None:
            time.sleep(0.3)
            super().settle(cuda)

    try:
        hold = gpuhold.start({gpus.HOLD: "yes"}, memory=Slow, read=lambda: FOUND)
        assert hold is not None and hold.memory.settled and hold.held_mib > 20_000  # at once: no waiting here
    finally:
        gpuhold.stop()
    monkeypatch.setattr(gpuhold, "FIRST_LOOK_S", 0.05)
    with caplog.at_level(logging.WARNING, logger="audiocool_desktop.gpuhold"):
        try:
            began = time.monotonic()
            hold = gpuhold.start({gpus.HOLD: "yes"}, memory=Slow, read=lambda: FOUND)
            # (what it holds isn't asked here: that waits for the look, which has the hold's lock)
            assert hold is not None and time.monotonic() - began < 0.25 and not hold.looked.is_set()
            assert "first look isn't over" in caplog.text
            assert wait_for(lambda: hold.held_mib > 20_000)  # and it takes the GPU all the same
        finally:
            gpuhold.stop()


def test_what_is_cached_in_pieces_smaller_than_a_placeholder_isnt_made_up_from_what_the_hold_leaves_free(hold_of):
    """PyTorch serves a placeholder from the driver where its cache has no free block of that
    size: such a one is given back, so the driver keeps what the hold leaves free."""
    memory = FakeGpuMemory()
    memory.free(memory.alloc(240 * MIB))
    pieces = [memory.alloc(40 * MIB) for _ in range(6)]  # that block, in six
    for piece in pieces[::2]:
        memory.free(piece)
    assert len(memory.segments) == 1 and memory.spare(0) == 120 * MIB
    hold = hold_of(memory)
    hold.grow()
    assert LEAVE <= memory.free_mib() < FULL and memory.spare(0) == 120 * MIB
    assert memory.reserved // MIB == hold.held_mib + 240
    held = hold.held_mib
    assert hold.grow() == 0 and hold.held_mib == held and LEAVE <= memory.free_mib() < FULL


# ---------------------------------------------------------------------------------------------
# Placement


def test_where_room_is_looked_for_the_hold_counts_as_room_and_other_gpus_are_as_they_were(hold_of, monkeypatch, tmp_path):
    memory = FakeGpuMemory(others_mib=2_000)
    hold = hold_of(memory)
    hold.grow()
    read = readings(memory, mine=True)
    raw = read()
    counted = gpuhold.reading(read)()
    assert raw[0].free_mib < FULL and counted[0].free_mib == raw[0].free_mib + hold.held_mib > 21_000
    # What this process holds there besides the placeholders: its CUDA context.
    assert counted[0].mine_mib == raw[0].mine_mib - hold.held_mib == memory.context // MIB
    assert counted[1] == raw[1]
    # Without it, no GPU has room for a 12 GB model; with it, the held one has.
    assert gpus.best(raw, 12 * GB) is None and gpus.best(counted, 12 * GB).index == 1
    # So a model goes there at once, without the wait for room (WAIT_S) that it would otherwise have.
    monkeypatch.setattr(gpus, "WAIT_S", 5.0)
    began = time.monotonic()
    engine = registry(read, memory).engine("best", starting=True)
    assert engine.torch_device == "cuda:0" and engine.loaded and time.monotonic() - began < 2
    # The summary model's start looks the same way (gpus.choose, for it).
    s = Summaries(tmp_path, launcher=fake_launcher(tmp_path), nvidia_smi=read, wait_for_room=False)
    try:
        assert s._choose(lambda: False, None).index == 1
    finally:
        s.close()


def test_the_held_gpu_comes_first_for_the_servers_models_while_it_has_room(hold_of, tmp_path):
    """Another GPU with more free memory than the held one has in all is somebody else's to use:
    the server's models go on the GPU it holds, until that has no room for one."""
    memory = FakeGpuMemory(others_mib=2_000)
    hold = hold_of(memory)
    hold.grow()
    read = readings(memory, other_free=24_000)
    counted = gpuhold.reading(read)()
    assert counted[0].free_mib < counted[1].free_mib and counted[0].kept and not counted[1].kept
    reg = registry(read, memory)
    engine = reg.engine("best", starting=True)
    assert engine.torch_device == "cuda:0" and [lend.mib for lend in hold.lent()] == [8 * GB]
    # So does the summary model's server, where the held GPU has room for it beside that model...
    s = Summaries(tmp_path, launcher=fake_launcher(tmp_path), nvidia_smi=read, wait_for_room=False)
    try:
        assert gpuhold.reading(read)()[0].free_mib < 15_000 < 21_000 < hold.held_mib + 8 * GB
        assert s._choose(lambda: False, None).index == 3
        reg.unload()
        assert s._choose(lambda: False, None).index == 1
    finally:
        s.close()
    # ...and a model that needs more than the held GPU has goes on the other, as without a hold.
    assert gpus.best(gpuhold.reading(read)(), 23 * GB).index == 3


def test_a_reading_while_the_hold_takes_or_gives_memory_is_made_again(hold_of):
    """nvidia-smi takes a moment: memory the hold takes meanwhile would be counted as free and as
    held, both."""
    memory = FakeGpuMemory(others_mib=2_000)
    hold = hold_of(memory)
    looks = []

    def read() -> list[Gpu]:
        found = [Gpu(1, 0, HELD_UUID, memory.free_mib(), TOTAL)]
        if not looks:
            hold.grow()  # as its thread would, between nvidia-smi's answer and the count
        looks.append(found[0].free_mib)
        return found

    counted = gpuhold.reading(read)()
    assert len(looks) == 2 and looks[0] > 20_000 > FULL > looks[1]
    assert counted[0].free_mib == looks[1] + hold.held_mib < TOTAL


def test_a_model_loaded_on_the_held_gpu_counts_its_own_room_in_a_container(hold_of):
    """In a container nvidia-smi lists none of this process's memory: what the model loaded on
    the held GPU was given is what this process holds there, for a job that takes it up again
    (Registry._move: it stays where it is)."""
    memory = FakeGpuMemory()
    hold = hold_of(memory)
    hold.grow()
    read = readings(memory, other_free=20_000)
    reg = registry(read, memory)
    engine = reg.engine("best", starting=True)
    assert engine.gpu == 0
    counted = reg._nvidia_smi()
    assert counted[0].mine_mib == 8 * GB
    assert reg._move(engine, reg.specs["best"]) is None
    assert reg.engine("best", starting=True) is engine


# ---------------------------------------------------------------------------------------------
# Room for a model in this process


def test_a_model_loaded_here_has_its_room_and_the_driver_never_sees_it(hold_of):
    memory = FakeGpuMemory(others_mib=1_000)
    hold = hold_of(memory)
    hold.grow()
    reg = registry(readings(memory), memory)
    memory.watch()
    engine = reg.engine("best", starting=True)
    assert engine.loaded and engine.torch_device == "cuda:0"
    # Its tensors came from what the hold dropped into the cache: the driver had no more free
    # meanwhile than before, and another program found nothing to take.
    assert memory.peak_free // MIB < FULL and not memory.other_takes(GB)
    assert [lend.mib for lend in hold.lent()] == [8 * GB]
    # While it is loaded, what it lets go of between batches stays its own: the hold takes none of
    # it, nor what another program lets go of meanwhile (it would come from the model's cache).
    activations = [memory.alloc(1_000 * MIB), memory.alloc(800 * MIB)]
    for a in activations:
        memory.free(a)
    memory.other_frees(500)
    assert hold.grow() == 0
    assert memory.spare(0) >= 1_800 * MIB
    memory.watch()
    again = [memory.alloc(1_000 * MIB), memory.alloc(800 * MIB)]
    assert memory.peak_free // MIB <= LEAVE + 500 + gpuhold.CHUNKS_MIB[-1] and all(again)
    for a in again:
        memory.free(a)
    # Let go of, the model's memory is the hold's again: the lend ends, and the hold takes it all.
    reg.unload()
    assert hold.lent() == []
    hold.grow()
    assert memory.free_mib() < FULL and memory.allocated // MIB == hold.held_mib


def test_a_model_that_fails_to_load_gives_its_room_back(hold_of):
    memory = FakeGpuMemory()
    hold = hold_of(memory)
    hold.grow()
    held = hold.held_mib
    reg = registry(readings(memory), memory, fail="no such file")
    with pytest.raises(RuntimeError, match="no such file"):
        reg.engine("best", starting=True)
    assert hold.lent() == []
    hold.grow()
    assert hold.held_mib == held and memory.free_mib() < FULL


def test_the_room_of_an_engine_that_is_dropped_without_unloading_comes_back(hold_of):
    memory = FakeGpuMemory()
    hold = hold_of(memory)
    hold.grow()
    engine = InGpu("cuda:0", memory, [500])
    with gpuhold.room_here(engine, 2 * GB):
        engine.load()
    assert len(hold.lent()) == 1
    engine.model.unload()
    del engine
    assert hold.lent() == []


def test_a_model_on_another_gpu_is_given_nothing(hold_of):
    memory = FakeGpuMemory()
    hold = hold_of(memory)
    hold.grow()
    for device in ("cuda:1", "cpu"):
        engine = InGpu(device, memory, [])
        with gpuhold.room_here(engine, 2 * GB):
            engine.load()
    assert hold.lent() == []
    with gpuhold.room_out("cuda", 1, "SE-DiCoW", 7_680) as lend:
        assert lend is None
    # (A model on "cuda", where no GPU was chosen, is on CUDA's first: the held one here.)
    engine = InGpu("cuda", memory, [10])
    with gpuhold.room_here(engine, GB):
        engine.load()
    assert len(hold.lent()) == 1


def test_emptying_the_cache_keeps_what_a_model_here_was_given_and_the_rest_is_taken_at_once(hold_of):
    memory = FakeGpuMemory()
    hold = hold_of(memory, run=True, every_s=60)  # (it looks again only when woken)
    assert wait_for(lambda: memory.free_mib() < FULL)
    engine = InGpu("cuda:0", memory, [500])
    with gpuhold.room_here(engine, 4 * GB):
        engine.load()
    empties = memory.empties
    gpuhold.empty_cache()  # (after a job, say: the server has no model of its own on another GPU)
    assert memory.empties == empties and memory.spare(0) >= 3_000 * MIB
    engine.unload()  # (which empties it)
    assert memory.empties == empties + 1
    assert wait_for(lambda: memory.free_mib() < FULL and not hold.lent(), timeout=2)


def test_a_model_of_the_servers_let_go_of_on_another_gpu_has_its_cache_given_back_and_the_model_here_keeps_its_room(hold_of):
    """PyTorch empties every GPU's cache at once. The other GPU is shared: what the server leaves
    cached there, a job of its own would wait for, for as long as a model stays loaded here. So the
    cache is emptied, and what was spare of the room of the model here is put back at once."""
    memory = FakeGpuMemory(others_mib=1_000)
    hold = hold_of(memory)
    hold.grow()
    read = readings(memory)
    reg = registry(read, memory)
    reg.engine("best", starting=True)
    spare = memory.spare(0)
    assert spare >= 2 * GB * MIB and [lend.mib for lend in hold.lent()] == [8 * GB]
    # A job's own engine on the other GPU ("cuda:1"), loaded and let go of: 3 GB cached there.
    apart = InGpu("cuda:1", memory, [100])
    with gpuhold.room_here(apart, 12 * GB):
        pass
    assert len(hold.lent()) == 1
    memory.elsewhere = 3_000 * MIB
    empties = memory.empties
    gpuhold.empty_cache()
    assert memory.empties == empties + 1 and memory.elsewhere == 0
    # The model here has its spare room in the cache again, and the driver is as full as it was.
    assert memory.spare(0) >= spare - gpuhold.CHUNKS_MIB[-1] * MIB and memory.free_mib() < FULL
    # Nothing is counted as room twice: what the hold has, and what the driver has free.
    assert gpuhold.reading(read)()[0].free_mib <= memory.free_mib() + hold.held_mib
    # With nothing more cached there, the cache is kept, as with one GPU.
    gpuhold.empty_cache()
    assert memory.empties == empties + 1
    # What can't be given back there (a piece beside one in use) doesn't have it emptied each time.
    memory.elsewhere = memory.elsewhere_stays = 500 * MIB
    gpuhold.empty_cache()
    gpuhold.empty_cache()
    assert memory.empties == empties + 2


def test_a_program_given_room_beside_a_model_here_leaves_the_model_its_room(hold_of):
    """Giving a program its room empties PyTorch's cache, the spare room of a model loaded here
    with it: that is put back, beside what the program was given."""
    memory = FakeGpuMemory(others_mib=1_000)
    hold = hold_of(memory)
    hold.grow()
    read = readings(memory)
    # (The registry is kept: a model whose engine is gone has no room to keep. A model that uses
    # little of its room, so that whole blocks of it are spare, whatever the placeholders' sizes.)
    reg = registry(read, memory, sizes=[100])
    reg.engine("best", starting=True)
    spare = memory.spare(0)
    assert spare >= 7 * GB * MIB
    with hold.lend_out("the summary model", 6 * GB):
        assert memory.free_mib() >= 6 * GB + LEAVE
        assert memory.spare(0) >= spare - gpuhold.CHUNKS_MIB[-1] * MIB
        # What the driver has free is the program's, and isn't the model's room counted again.
        assert gpuhold.reading(read)()[0].free_mib <= memory.free_mib() + hold.held_mib
    # Where the hold hasn't what the program needs, the program comes first: it is given what was
    # spare of the model's room too, which then doesn't count as room for anything else.
    with hold.lend_out("Pandemonium", 15 * GB):
        assert hold.held_mib == 0 and memory.free_mib() > 14 * GB
        counted = gpuhold.reading(read)()[0]
        assert counted.free_mib < memory.free_mib()
    assert reg.loaded is not None and len(hold.lent()) == 1


def test_a_lend_that_fails_as_it_is_made_is_still_ended_and_the_program_runs(hold_of, caplog):
    """An error from the GPU as placeholders are given up isn't the program's failure, and the
    lend isn't left behind: the hold would never take memory again."""
    memory = FakeGpuMemory()
    hold = hold_of(memory)
    hold.grow()
    held = hold.held_mib

    def broken(*_):
        raise RuntimeError("CUDA error: unspecified launch failure")

    real = memory.empty_cache
    memory.empty_cache = broken
    ran = []
    assert gpuhold.run_out("cuda", 0, "SE-DiCoW", 7_680, lambda: ran.append(1) or "done") == "done"
    assert ran == [1] and hold.lent() == []
    assert any("couldn't give SE-DiCoW its room" in r.getMessage() for r in caplog.records)
    memory.empty_cache = real
    hold.grow()
    assert hold.held_mib == held
    # A model here, likewise: it loads with what PyTorch finds, and its lend ends with it.
    real, memory.give = memory.give, broken
    engine = InGpu("cuda:0", memory, [100])
    with gpuhold.room_here(engine, 4 * GB):
        engine.load()
    assert engine.loaded and [lend.gave_mib for lend in hold.lent()] == [0] and hold.held_mib == held
    memory.give = real
    engine.unload()
    assert hold.lent() == []
    hold.grow()
    assert memory.free_mib() < FULL


def test_a_reading_that_fails_once_a_lend_is_made_doesnt_leave_the_lend_behind(hold_of):
    """What the driver has free is read for the log once a lend has been made. That reading
    failing isn't the program's failure or the model's, and the lend is still theirs to end: one
    left behind would keep the hold from ever taking memory again."""
    memory = FakeGpuMemory()
    hold = hold_of(memory)
    hold.grow()
    held = hold.held_mib

    def broken(cuda):
        raise RuntimeError("CUDA error: an illegal memory access was encountered")

    real, memory.free_total = memory.free_total, broken
    ran = []
    assert gpuhold.run_out("cuda", 0, "Pandemonium", 7_680, lambda: ran.append(1) or "done") == "done"
    assert ran == [1] and hold.lent() == []
    engine = InGpu("cuda:0", memory, [100])
    with gpuhold.room_here(engine, 4 * GB):
        engine.load()
    assert engine.loaded and len(hold.lent()) == 1
    engine.unload()
    assert hold.lent() == []
    memory.free_total = real
    hold.grow()
    assert hold.held_mib == held and memory.free_mib() < FULL


def test_what_counts_as_running_out_of_memory():
    for said in ("CUDA out of memory. Tried to allocate 2.00 GiB", "ERROR: The GPU ran out of memory in SE-DiCoW (0.1 of its 24.0 GB were free).",
                 "RuntimeError: CUDA error: CUBLAS_STATUS_ALLOC_FAILED when calling `cublasCreate(handle)`",
                 "cuDNN error: CUDNN_STATUS_ALLOC_FAILED", "ggml_backend_cuda_buffer_type_alloc_buffer: failed to allocate 14000.00 MiB"):
        assert gpuhold.short_of_memory(said) and gpuhold.short_of_memory(RuntimeError(f"Hybrid failed: {said}")), said
    for said in ("exit status 3", "Pandemonium failed: it heard nobody speak", "CUDA error: device-side assert triggered", ""):
        assert not gpuhold.short_of_memory(said) and not gpuhold.short_of_memory(RuntimeError(said)), said


# ---------------------------------------------------------------------------------------------
# Room for a program of the server's own


@pytest.fixture
def part(tmp_path, monkeypatch):
    """A stand-in for a part's worker: it runs for PART_S seconds, then ends with PART_EXIT."""
    script = tmp_path / "part.py"
    script.write_text("import os, sys, time\ntime.sleep(float(os.environ['PART_S']))\nsys.exit(int(os.environ['PART_EXIT']))\n")
    monkeypatch.setenv("PART_S", "0.6")
    monkeypatch.setenv("PART_EXIT", "0")
    return script


def run_beside(do, memory: FakeGpuMemory, hold: gpuhold.Hold, need_mib: int):
    """Runs ``do`` (a part that starts a program) on a thread, and while the program runs: whether
    the hold had lent room, what the driver had free, and what the hold took meanwhile. Then how
    ``do`` ended."""
    out: dict = {}

    def run() -> None:
        try:
            do()
            out["ended"] = "well"
        except BaseException as e:  # noqa: BLE001 - for the test to look at
            out["ended"] = e

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    assert wait_for(lambda: hold.lent() or "ended" in out, timeout=5)
    out["lent"] = [(lend.what, lend.mib, lend.out) for lend in hold.lent()]
    out["free"] = memory.free_mib()
    out["took"] = hold.grow()
    thread.join(10)
    return out


@pytest.mark.parametrize("ending", ["well", "failing", "cancelled"])
def test_a_part_of_the_hybrid_is_lent_its_room_in_the_driver_and_the_hold_takes_it_back_after(hold_of, part, tmp_path, monkeypatch,
                                                                                              ending):
    memory = FakeGpuMemory(others_mib=3_000)
    hold = hold_of(memory)
    hold.grow()
    held = hold.held_mib
    if ending == "failing":
        monkeypatch.setenv("PART_EXIT", "3")
    began = time.monotonic()
    engine = HybridEngine(sys.executable, sys.executable, sys.executable, part, device="cuda:0")
    cancelled = (lambda: time.monotonic() - began > 0.3) if ending == "cancelled" else (lambda: False)
    out = run_beside(lambda: engine._run("se-dicow", [], tmp_path / "se-dicow.log", lambda f, phase=None: None, cancelled, math.inf, 7_680),
                     memory, hold, 7_680)
    assert out["lent"] == [("SE-DiCoW", 7_680, True)]
    assert out["free"] >= 7_680 + LEAVE and out["took"] == 0
    if ending == "well":
        assert out["ended"] == "well"
    else:
        assert isinstance(out["ended"], Cancelled if ending == "cancelled" else RuntimeError)
    assert hold.lent() == []
    hold.grow()
    assert hold.held_mib == held and memory.free_mib() < FULL


def test_a_program_that_runs_out_of_memory_with_its_share_is_run_once_more_with_all_the_hold_has(hold_of, caplog):
    """What a program is given is what it takes as a rule. A longer meeting takes more, which the
    GPU would have had for it without a hold: so the hold gives everything, once."""
    caplog.set_level(logging.INFO, logger="audiocool_desktop.gpuhold")
    memory = FakeGpuMemory(others_mib=1_000)
    hold = hold_of(memory)
    hold.grow()
    held = hold.held_mib
    free: list[int] = []

    def program(fail: list[str]):
        def run() -> str:
            free.append(memory.free_mib())
            assert hold.grow() == 0  # nothing is taken back while it runs
            if len(free) <= len(fail):
                raise RuntimeError(fail[len(free) - 1])
            return "done"
        return run

    short = "Hybrid failed: The GPU ran out of memory in SE-DiCoW (0.1 of its 24.0 GB were free). It transcribes every speaker at once."
    assert gpuhold.run_out("cuda", 0, "SE-DiCoW", 7_680, program([short])) == "done"
    # The first time it had its share and what the hold leaves; the second, all but other programs'.
    assert 7_680 + LEAVE <= free[0] < 7_680 + LEAVE + 2_048 and free[1] == TOTAL - 1_000 - memory.context // MIB
    assert any("ran out of memory on GPU 1" in r.getMessage() and r.levelno == logging.WARNING for r in caplog.records)
    assert hold.lent() == []
    hold.grow()
    assert hold.held_mib == held
    # It is run again once, and not for another failure: those are the job's.
    free.clear()
    with pytest.raises(RuntimeError, match="out of memory"):
        gpuhold.run_out("cuda", 0, "SE-DiCoW", 7_680, program([short, short]))
    assert len(free) == 2
    free.clear()
    with pytest.raises(RuntimeError, match="exit status 3"):
        gpuhold.run_out("cuda", 0, "SE-DiCoW", 7_680, program(["Hybrid failed: exit status 3"]))
    assert len(free) == 1 and hold.lent() == []
    # Nor where the hold had nothing more to give, or holds another GPU, or there is none.
    free.clear()
    with pytest.raises(RuntimeError, match="out of memory"):
        gpuhold.run_out("cuda", 0, "Pandemonium", 30_000, program([short]))
    assert len(free) == 1
    hold.grow()
    for device, gpu, installed in (("cuda", 1, hold), ("cpu", 0, hold), ("cuda", 0, None)):
        gpuhold.install(installed)
        free.clear()
        with pytest.raises(RuntimeError, match="out of memory"):
            gpuhold.run_out(device, gpu, "SE-DiCoW", 7_680, program([short]))
        assert len(free) == 1
    gpuhold.install(hold)
    hold.grow()
    assert hold.held_mib == held and memory.free_mib() < FULL


def test_two_programs_given_room_at_once_each_have_their_own(hold_of):
    """A program loads its models for a while before it takes its memory. One given room
    meanwhile (the summary model for a phone's reply, beside Pandemonium for a job) isn't given
    what is free as the first's: its own comes on top, and both then find theirs."""
    memory = FakeGpuMemory()
    hold = hold_of(memory)
    hold.grow()
    held = hold.held_mib
    with hold.lend_out("Pandemonium", 7_680):
        first = memory.free_mib()
        assert first >= 7_680 + LEAVE
        # What is free now is Pandemonium's, not room for another of the server's models.
        counted = hold.counted([Gpu(1, 0, HELD_UUID, first, TOTAL)])[0].free_mib
        assert hold.held_mib <= counted < hold.held_mib + gpuhold.CHUNKS_MIB[0]
        with hold.lend_out("Gemma 4 26B", 14_000) as second:
            assert memory.free_mib() >= 7_680 + 14_000 + 2 * LEAVE and second.gave_mib >= 14_000
            assert memory.other_takes(14_000) and memory.other_takes(7_680)  # each takes its own, the later one first
            assert hold.grow() == 0
            memory.other_frees(14_000)
        memory.other_frees(7_680)
    hold.grow()
    assert hold.held_mib == held and hold.lent() == []
    # Where the hold hasn't both, the second has what is left, and the first still its own.
    with hold.lend_out("Pandemonium", 12_288):
        with hold.lend_out("Gemma 4 26B", 14_000) as second:
            assert hold.held_mib == 0 and second.left_mib == 0
            assert memory.other_takes(12_288) and not memory.other_takes(14_000)
            memory.other_frees(12_288)
    hold.grow()
    assert hold.held_mib == held


@pytest.mark.parametrize("engine_of", ["hybrid", "pandemonium"])
def test_a_part_whose_worker_runs_out_of_memory_is_run_again_by_its_engine(hold_of, tmp_path, engine_of):
    """The engines' workers say so in their last line (ERROR: ...), which their engines pass on."""
    script = tmp_path / "short.py"
    script.write_text("import pathlib, sys\n"
                      f"runs = pathlib.Path({str(tmp_path / 'runs')!r})\n"
                      "n = int(runs.read_text()) + 1 if runs.exists() else 1\n"
                      "runs.write_text(str(n))\n"
                      "if n == 1:\n"
                      "    print('ERROR: The GPU ran out of memory (0.2 of its 24.0 GB were free).', file=sys.stderr)\n"
                      "    sys.exit(1)\n")
    memory = FakeGpuMemory()
    hold = hold_of(memory)
    hold.grow()
    held = hold.held_mib
    quiet = lambda f, phase=None: None  # noqa: E731
    if engine_of == "hybrid":
        engine = HybridEngine(sys.executable, sys.executable, sys.executable, script, device="cuda:0")
        engine._run("se-dicow", [], tmp_path / "se-dicow.log", quiet, lambda: False, math.inf, 7_680)
    else:
        engine = PandemoniumEngine(sys.executable, script, device="cuda:0")
        engine._run(tmp_path / "a.wav", tmp_path / "out.json", tmp_path / "w.log", quiet, lambda: False)
    assert (tmp_path / "runs").read_text() == "2" and hold.lent() == []
    hold.grow()
    assert hold.held_mib == held


def test_pandemonium_is_lent_its_room_while_its_worker_runs(hold_of, part, tmp_path):
    memory = FakeGpuMemory()
    hold = hold_of(memory)
    hold.grow()
    engine = PandemoniumEngine(sys.executable, part, device="cuda:0")
    out = run_beside(lambda: engine._run(tmp_path / "a.wav", tmp_path / "out.json", tmp_path / "w.log", lambda f, phase=None: None,
                                         lambda: False), memory, hold, engine_mib := 12 * GB)
    assert out["ended"] == "well" and out["lent"] == [(engine.name, engine_mib, True)] and out["free"] >= engine_mib + LEAVE
    assert out["took"] == 0 and hold.lent() == []
    hold.grow()
    assert memory.free_mib() < FULL


def test_the_lend_gives_back_more_where_what_was_dropped_stays_in_the_cache(hold_of):
    """Placeholders that PyTorch served from one segment of its cache (what a model here had let go
    of) go back to the driver only together: one dropped beside another still held stays in the
    cache when it is emptied, and more are dropped until the driver has what the program needs."""
    memory = FakeGpuMemory(others_mib=TOTAL - 300 - 4_096 - 550)
    left = memory.alloc(4_096 * MIB)
    memory.free(left)
    hold = hold_of(memory)
    hold._chunks = [(1_024, memory.take(0, 1_024 * MIB)) for _ in range(4)]
    assert len(memory.segments) == 1 and memory.free_mib() == 550
    with hold.lend_out("SE-DiCoW", 1_000) as lend:
        assert memory.free_mib() >= 1_000 + LEAVE and lend.gave_mib == 4_096 and memory.empties == 4


def test_the_summary_models_server_is_lent_its_room_while_it_runs(hold_of, tmp_path):
    memory = FakeGpuMemory()
    hold = hold_of(memory)
    hold.grow()
    s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path), nvidia_smi=readings(memory, other_free=1_000),
                  wait_for_room=False)
    make_ready(s)
    try:
        s.start(fast=True, cancelled=lambda: False)
        assert s.gpu.index == 1 and s.status()["running"]
        assert [(lend.what, lend.out) for lend in hold.lent()] == [(sm.MODEL_NAME, True)]
        assert memory.free_mib() >= sm.NEEDS_MIB + LEAVE and hold.grow() == 0
        s.release()  # stopped: the hold takes its room back
        assert hold.lent() == []
        hold.grow()
        assert memory.free_mib() < FULL
        # A server that ends by itself gives its room back too.
        s.start(fast=True, cancelled=lambda: False)
        assert hold.lent()
        s._proc.kill()
        s._proc.wait(5)
        assert hold.lent() == []
    finally:
        s.close()
    assert hold.lent() == []


def test_the_summary_models_server_that_runs_out_of_memory_with_its_room_is_started_once_more_with_all_the_hold_has(hold_of, tmp_path):
    memory = FakeGpuMemory()
    hold = hold_of(memory)
    hold.grow()
    free: list[int] = []
    dies = [1]

    def launcher(model, port, logfile):
        free.append(memory.free_mib())
        return fake_launcher(tmp_path, mode="die" if len(free) <= dies[0] else "ok")(model, port, logfile)

    s = Summaries(tmp_path / "summaries", launcher=launcher, nvidia_smi=readings(memory, other_free=1_000), wait_for_room=False)
    make_ready(s)
    try:
        s.start(fast=True, cancelled=lambda: False)
        # Its room and what the hold leaves the first time; all but this process's own the second.
        assert len(free) == 2 and sm.NEEDS_MIB + LEAVE <= free[0] < sm.NEEDS_MIB + LEAVE + 2 * GB
        assert free[1] == TOTAL - memory.context // MIB and hold.held_mib == 0
        assert s.status()["running"] and [(lend.what, lend.out) for lend in hold.lent()] == [(sm.MODEL_NAME, True)]
        s.release()
        assert hold.lent() == []
        # It is started again once: one that still runs out of memory says so, as without a hold.
        free.clear()
        dies[0] = 2
        hold.grow()
        with pytest.raises(RuntimeError, match="out of memory"):
            s.start(fast=True, cancelled=lambda: False)
        assert len(free) == 2 and hold.lent() == []
    finally:
        s.close()
    # Without a hold on its GPU it is started once, as it was.
    gpuhold.install(None)
    free.clear()
    dies[0] = 1
    s = Summaries(tmp_path / "summaries", launcher=launcher, nvidia_smi=readings(memory, other_free=1_000), wait_for_room=False)
    try:
        with pytest.raises(RuntimeError, match="out of memory"):
            s.start(fast=True, cancelled=lambda: False)
        assert len(free) == 1
    finally:
        s.close()
        gpuhold.install(hold)


# ---------------------------------------------------------------------------------------------
# With the wait for room


def test_with_the_wait_for_room_too_the_hold_is_room_and_nothing_waits(hold_of):
    memory = FakeGpuMemory(others_mib=1_000)
    hold = hold_of(memory)
    hold.grow()
    read = readings(memory, other_free=1_000)
    # Without the hold's count, the wait would begin: no GPU has 6 GB free.
    with pytest.raises(NoRoomYet):
        RoomWait("Best", 6 * GB).look(read)
    reg = registry(read, memory, wait=True)
    wait = RoomWait("Best", 6 * GB)
    engine = gpus.until_room(lambda: reg.engine("best", starting=True, room=wait), wait, lambda: False, 1.0)
    assert engine.loaded and engine.gpu == 0 and wait.began is None
    reg.unload()
    hold.grow()
    # A part of the hybrid waiting for room on the held GPU finds it at once, and is lent it.
    began = time.monotonic()
    reg.wait_on(0, "SE-DiCoW", 7_680, cancelled=lambda: time.monotonic() - began > 2)
    assert time.monotonic() - began < 1
    # And what no GPU can hold is still refused at once.
    with pytest.raises(gpus.TooLarge):
        reg.wait_on(0, "a model too large", TOTAL)


# ---------------------------------------------------------------------------------------------
# Saying what is held


def test_the_web_ui_says_what_is_held_and_the_phones_api_doesnt(hold_of, tmp_path):
    memory = FakeGpuMemory()
    hold = hold_of(memory)
    hold.grow()
    env = Env(tmp_path)
    try:
        info = env.ui("GET", "/info").json()["gpuHold"]
        assert info == {"gpu": 1, "uuid": HELD_UUID, "heldMib": hold.held_mib, "leaveMib": LEAVE, "lent": 0}
        assert info["heldMib"] > 20_000
        assert "gpuHold" not in env.client.get("/api/v1/ping", headers={"Authorization": f"Bearer {env.config.token}"}).json()
    finally:
        env.close()


def test_signed_in_what_the_hold_has_just_now_is_an_admins_to_see(hold_of, server):  # noqa: F811
    """What is held and how many models and programs have room from it changes as somebody else's
    job or recording starts: as with which model is loaded, only an admin is told."""
    memory = FakeGpuMemory()
    hold = hold_of(memory)
    hold.grow()
    assert server.ui(ADA, "GET", "/info").json()["gpuHold"] == {"gpu": 1, "uuid": HELD_UUID, "leaveMib": LEAVE}
    assert server.ui(BOSS, "GET", "/info").json()["gpuHold"] == {"gpu": 1, "uuid": HELD_UUID, "heldMib": hold.held_mib, "leaveMib": LEAVE,
                                                                 "lent": 0}


def test_stopping_lets_go_of_everything(hold_of, caplog):
    caplog.set_level(logging.INFO, logger="audiocool_desktop.gpuhold")
    memory = FakeGpuMemory()
    hold = hold_of(memory, run=True)
    assert wait_for(lambda: memory.free_mib() < FULL)
    gpuhold.stop()
    assert gpuhold.current() is None and hold.held_mib == 0 and memory.reserved == 0
    assert any(r.getMessage().startswith("Let go of the") for r in caplog.records)
    assert hold.grow() == 0


def test_stopping_doesnt_wait_for_good_for_something_of_the_gpus_that_hangs(hold_of, monkeypatch, caplog):
    """A call into the GPU that never comes back has the hold's lock for good. The server still
    stops: the driver frees the memory as the process ends."""
    monkeypatch.setattr(gpuhold, "STOP_S", 0.2)
    memory = FakeGpuMemory()
    hold = hold_of(memory)
    hold.grow()
    hung, let_go = threading.Event(), threading.Event()

    def hangs() -> None:
        with hold._lock:
            hung.set()
            let_go.wait(10)

    threading.Thread(target=hangs, daemon=True).start()
    assert hung.wait(2)
    try:
        with caplog.at_level(logging.WARNING, logger="audiocool_desktop.gpuhold"):
            stopping = threading.Thread(target=hold.stop, daemon=True)
            stopping.start()
            stopping.join(3)
            assert not stopping.is_alive() and "couldn't be let go of" in caplog.text
    finally:
        let_go.set()


def test_what_stays_cached_beside_a_block_in_use_doesnt_have_the_cache_emptied_at_every_look(hold_of):
    """PyTorch empties the cache of every GPU at once, a job's on another GPU too: the hold has it
    done only where what is cached on its GPU has grown since it last looked, not at every look
    where what is cached can't be given back, nor taken, as here: two blocks of 50 MiB, each beside
    one in use, smaller than any placeholder."""
    memory = FakeGpuMemory()
    first, second = memory.alloc(100 * MIB), memory.alloc(100 * MIB)
    memory.free(first)
    memory.free(second)
    kept = [memory.alloc(50 * MIB)]
    filler = memory.alloc(50 * MIB)
    kept.append(memory.alloc(50 * MIB))
    memory.free(filler)
    assert len(memory.segments) == 2 and memory.spare(0) == 100 * MIB
    hold = hold_of(memory)
    hold.grow()
    empties = memory.empties
    for _ in range(3):
        hold.grow()
    assert memory.empties == empties
    for block in kept:  # now the segments can go back, and the next look has the cache emptied
        memory.free(block)
    hold.grow()
    assert memory.empties == empties + 1 and memory.reserved // MIB == hold.held_mib and memory.free_mib() < FULL
