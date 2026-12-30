"""A server that keeps one GPU's memory for itself (gpus.HOLD), so that other programs find that GPU
full while its own models still find room there.

Without it the server shares its GPUs politely: a model is let go of when it has been idle, the
hybrid's parts are programs that end with each recording, and the memory is given back to the
driver after each job. Between two jobs the server then holds nothing, another person's program may
take the GPU, and the next job finds no room. With it, the server takes what comes free of one GPU's
memory, all but a little (LEAVE_MIB), and keeps it as placeholders: blocks of memory that PyTorch
allocates in this process and nothing uses (``Hold.grow``), each a block of its own (CHUNKS_MIB) so
that it can be given back by itself. A thread looks every EVERY_S seconds and takes what has come
free since: another program has ended, one of the server's own models has been let go of.

What the hold has counts as room for the server's own models wherever the server looks for room
(``reading``: the GPU's free memory, as nvidia-smi has it, and what the hold has), and the held GPU
comes first for them while it has room, whatever another has free (gpus.best). It is given to them
as they need it, in two ways:

- A model loaded in this process with PyTorch (Qwen3-ASR, Parakeet, the hybrid's aligner): as it
  loads, placeholders worth what it needs are dropped, and their memory stays in PyTorch's cache in
  this process, where the model's own allocations find it (``room_here``). It isn't given back to
  the driver, so no other program can take it meanwhile. Where the model wants a block larger than
  any that was dropped, PyTorch gives what it has cached back to the driver and asks again, as it
  does whenever an allocation doesn't fit its cache: the largest placeholders are 4 GB, larger than
  any block the speech models have asked for (CHUNKS_MIB).
- A program of the server's own (the hybrid's parts, Pandemonium, the summary model's server): the
  placeholders are dropped and their memory given back to the driver, until the driver has what
  the program needs and LEAVE_MIB more free (``room_out``). While it runs, what it doesn't use of
  that is free for any program to take. One that runs out of memory with what it was given (a
  longer meeting, more people in it than its figure is for) is run once more with all the hold has
  (``run_out``): what the server holds of a GPU is never what a job of its own fails for want of.
  Two of them at once (Pandemonium for a job, the summary model for a phone's reply) each have
  their own: while the first still loads, what is free is counted as the first's
  (``Hold.lend_out``, ``Hold.counted``).

While anything has been given room on the GPU, whether a model here (for as long as it is loaded)
or a program (for as long as it runs), the hold takes nothing more there: PyTorch serves a
placeholder from its cache before it asks the driver, so a placeholder taken then could be the
memory the model was given. Where PyTorch's cache has to be given back to the driver while a model
here has room in it (a program is given room beside it; a model of the server's on another GPU
was let go of, and PyTorch empties every GPU's cache at once), what was spare of the model's room
is taken from the driver again at once and put back in the cache (``Hold._give_again``). The
model's or the program's end gives its room back to the hold, which takes it again at once
(``Lend.end``), or as the thread next looks. Were two models here given room on the held GPU at
once (the server loads one at a time there), what the first let go of would stay in PyTorch's
cache, counted as nobody's, until the other was let go of too.

A model here has its figure's worth and what the hold leaves free, where on a GPU nobody else uses
it would have all of it. On a long meeting Qwen3-ASR then runs out of memory inside PyTorch, which
makes do before any batch is halved: by its source, a convolution whose workspace doesn't fit is
run another way (cuDNN's next plan), which is kept for convolutions of that shape for as long as
the process lives. Some words' times differed a little after it (docs/evaluation/gpu.md, "A GPU
held for the server").

Where PyTorch has no CUDA, nvidia-smi can't say which GPUs there are, or the setting names none of
the GPUs this server may use, the log says so once and nothing is held (``start``). Nothing here
ever stops the server from starting. The memory is let go of when the server stops (``stop``), and
by the driver if the server is killed.

PyTorch keeps a workspace for cuBLAS (8 MiB on an RTX A5000) for each thread that runs matrix
products at once: it takes it from its own allocator at the thread's first product and keeps it for
good. Taken while a model here has its room, it sits in a 4 GB block the model was given, and the
driver can't have that block back: a program of the server's can't be given it. Two such blocks
(the live text's thread and the job's) left the summary model's server short of its 14.8 GB on a
24 GB GPU. So before the hold takes anything it has PyTorch make them (``TorchMemory.settle``):
HANDLES threads at once each run a product, and the threads that come later are given those
handles and their workspaces. Where more threads than that run models at once, another is made as
before; the hold then takes the rest of its block again as placeholders (``Hold._take_cached``),
so it is room for a model here as before, and a program finds up to 4 GB less than the hold
counts for each such block.
"""

from __future__ import annotations

import contextlib
import logging
import os
import threading
import time
import weakref
from dataclasses import replace
from typing import Callable, Iterator, Mapping, Protocol, TypeVar

from . import gpus

log = logging.getLogger(__name__)

T = TypeVar("T")
MIB = 1 << 20
#: The sizes of the placeholders, in MiB, largest first: as many of the largest as fit, then of the
#: next. 4 GB blocks so that a model loaded here finds a block of its size in what it was given (a
#: block larger than any given has PyTorch give its cache back to the driver: see above). Qwen3-ASR
#: and the hybrid's aligner ask for blocks of up to 2.2 GB on a meeting of 49.5 minutes, in batches
#: of 24 chunks of 30 s: with 2 GB the largest, the driver had up to 4.5 GB and 8.7 GB free while
#: they ran; with 4 GB, never more than was left (docs/evaluation/gpu.md, "A GPU held for the
#: server").
#: The smaller ones take the GPU down to LEAVE_MIB free and let a lend be close to what is asked.
CHUNKS_MIB = (4096, 2048, 256, 64)
#: What the hold leaves free of its GPU, in MiB: for what this process takes outside PyTorch's cache
#: (a kernel loaded the first time it is used, a library's handles), and for nvidia-smi and the
#: driver. A program it gives room to is given this much more than it needs, for its CUDA context.
LEAVE_MIB = 512
#: How often the hold looks for memory that has come free, in seconds.
EVERY_S = 2.0
#: How many cuBLAS handles, each with its workspace, PyTorch is made to have on the held GPU before
#: anything is held (``TorchMemory.settle``): one for each thread that may run a model's matrix
#: products there at once. The server has three such threads (its jobs', the live text's and the
#: one that loads the live text's model); 8 of them take 180 MiB of an RTX A5000.
HANDLES = 8
#: The longest the making of them may take, in seconds, before the hold goes on without the rest.
SETTLE_S = 60.0
#: How long the server's start waits for the hold's first look (``start``), in seconds: the
#: workspaces are then made, and the GPU taken, before the server loads anything or answers.
FIRST_LOOK_S = SETTLE_S + 30.0
#: How long stopping waits for the hold's thread, and then for its lock, in seconds.
STOP_S = 10.0
#: How much what the hold has must change by, in MiB, before the log says so again.
SAY_MIB = 1024
#: The settings that hold the GPU with the most free memory, and those that hold none.
ON = ("1", "yes", "true", "on")
OFF = ("", "0", "no", "false", "off")


class Memory(Protocol):
    """A GPU's memory as the hold uses it: PyTorch's (``TorchMemory``), or a stand-in in tests.
    ``cuda`` is a GPU's number in this process, as in "cuda:N"; sizes are in bytes."""

    def free_total(self, cuda: int) -> tuple[int, int]:
        """What the driver says the GPU has free, and its memory in all."""

    def spare(self, cuda: int) -> int:
        """What this process's allocator keeps of the GPU that nothing uses: its cache."""

    def reserved_bytes(self, cuda: int) -> int:
        """What this process's allocator has of the GPU in all, in use or in its cache."""

    def take(self, cuda: int, nbytes: int) -> object:
        """A block of ``nbytes`` on the GPU (raises where there isn't room)."""

    def give(self, block: object) -> None:
        """Frees ``block``: into the allocator's cache, not to the driver."""

    def settle(self, cuda: int) -> None:
        """Has the allocator take now what it keeps of the GPU for good once models have run
        there, so that it isn't taken later from a block a model was given."""

    def empty_cache(self) -> None:
        """Gives what the allocator has cached and nothing uses back to the driver."""


class TorchMemory:
    """The GPU's memory through PyTorch: its caching allocator for the placeholders, and the
    driver's own count of what is free (``torch.cuda.mem_get_info``, cheap, unlike nvidia-smi)."""

    def __init__(self) -> None:
        import torch

        if not torch.cuda.is_available():
            raise RuntimeError("PyTorch has no CUDA here")
        self.torch = torch

    def free_total(self, cuda: int) -> tuple[int, int]:
        free, total = self.torch.cuda.mem_get_info(cuda)
        return int(free), int(total)

    def spare(self, cuda: int) -> int:
        return int(self.torch.cuda.memory_reserved(cuda) - self.torch.cuda.memory_allocated(cuda))

    def reserved_bytes(self, cuda: int) -> int:
        return int(self.torch.cuda.memory_reserved(cuda))

    def take(self, cuda: int, nbytes: int) -> object:
        return self.torch.empty(nbytes, dtype=self.torch.uint8, device=f"cuda:{cuda}")

    def give(self, block) -> None:
        # Its memory goes back to the cache now, whoever still has the tensor.
        block.untyped_storage().resize_(0)

    def empty_cache(self) -> None:
        self.torch.cuda.empty_cache()

    def settle(self, cuda: int) -> None:
        """HANDLES threads, all alive at once, each run a small matrix product on the GPU: PyTorch
        makes a cuBLAS handle for each, and each handle's workspace, in segments of their own. As
        the threads end their handles go back to PyTorch's pool, from which a thread that runs a
        product later is given one, with its workspace. One product at a time: PyTorch keeps the
        workspaces in a map it doesn't lock, and a thread's first product adds to it. It gives up
        after SETTLE_S in all, with what was made by then: a thread that hasn't had its turn by
        then (a product before it hangs) runs none, so that none is made later, when a model may
        have its room."""
        torch, done, go, turn = self.torch, threading.Semaphore(0), threading.Event(), threading.Lock()
        until = time.monotonic() + SETTLE_S

        def one() -> None:
            try:
                if turn.acquire(timeout=max(0.0, until - time.monotonic())):
                    try:
                        if not go.is_set() and time.monotonic() < until:
                            ones = torch.ones(16, 16, device=f"cuda:{cuda}")
                            (ones @ ones).sum().item()
                    finally:
                        turn.release()
            except Exception as e:  # noqa: BLE001 - then that thread makes none
                log.debug("No cuBLAS handle made ahead on cuda:%d (%s)", cuda, e)
            finally:
                done.release()
                go.wait(max(0.0, until - time.monotonic()))  # alive until every one has its handle

        threads = [threading.Thread(target=one, name=f"gpu-hold-settle-{n}", daemon=True) for n in range(HANDLES)]
        for thread in threads:
            thread.start()
        for _ in threads:
            done.acquire(timeout=max(0.0, until - time.monotonic()))
        go.set()
        for thread in threads:
            thread.join(timeout=max(0.0, until - time.monotonic()))


class Lend:
    """Room the hold has given on its GPU: to a model in this process (``out`` False) or to a
    program of the server's own (``out`` True). Until it ends, the hold takes nothing more there.
    ``gave_mib`` is what it dropped of its placeholders for it."""

    def __init__(self, hold: "Hold", what: str, mib: int, out: bool):
        self.hold, self.what, self.mib, self.out = hold, what, mib, out
        self.gave_mib = 0
        #: What the hold still had in placeholders once this was given: more that could be given.
        self.left_mib = 0
        #: Says whether what the room was given to still has it; the hold ends the lend once it
        #: doesn't (the model has been let go of, the program has ended). None: until ``end``.
        self.keep_while: Callable[[], bool] | None = None
        self.ended = False

    def keep(self, keep_while: Callable[[], bool]) -> None:
        """Has the lend go on for as long as ``keep_while`` says, and end at once if it says no now."""
        self.keep_while = keep_while
        if not _says_yes(keep_while):
            self.end()

    def end(self) -> None:
        """The room comes back to the hold, which takes it again at once. Ending it again does nothing."""
        self.hold._end(self)

    def __enter__(self) -> "Lend":
        return self

    def __exit__(self, *exc) -> None:
        self.end()


def _says_yes(keep_while: Callable[[], bool]) -> bool:
    try:
        return bool(keep_while())
    except Exception:  # noqa: BLE001 - what can't say has nothing to keep
        return False


class Hold:
    """One GPU's memory, held for this server: what nothing else uses of it, but LEAVE_MIB, in
    placeholders, given to the server's own models and programs as they start (``Lend``)."""

    def __init__(self, gpu: gpus.Gpu, memory: Memory, leave_mib: int = LEAVE_MIB, every_s: float = EVERY_S):
        self.gpu, self.memory, self.leave_mib, self.every_s = gpu, memory, leave_mib, every_s
        self._chunks: list[tuple[int, object]] = []  # (MiB, block)
        self._lends: list[Lend] = []
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stopped = threading.Event()
        #: Set once the thread has looked for the first time (``start``'s wait).
        self.looked = threading.Event()
        self._thread: threading.Thread | None = None
        self._said_mib = 0
        self._failed = False
        self._settled = False
        #: What PyTorch had of the GPU before the first placeholder, in MiB: neither the hold's nor
        #: a model's (what it keeps for good: ``TorchMemory.settle``).
        self._beside_mib = 0
        #: What this process had cached of the GPU after the last look (``grow``), in bytes.
        self._spare_after = 0
        #: The other GPUs this server has loaded a model of its own on, in this process
        #: (``loaded_elsewhere``), and what it had cached there, in bytes, after the cache was last
        #: emptied (``empty_cache``).
        self._others: set[int] = set()
        self._elsewhere_after = 0

    # -- what it has ------------------------------------------------------------------------

    @property
    def held_mib(self) -> int:
        """What the hold has in placeholders now, in MiB."""
        with self._lock:
            return sum(mib for mib, _ in self._chunks)

    def has(self, cuda: int | None) -> bool:
        """Whether this process's GPU numbered ``cuda`` (as in "cuda:N"; None: CUDA's first, where
        no GPU was chosen) is the one held."""
        return (0 if cuda is None else cuda) == self.gpu.cuda

    def lent(self) -> list[Lend]:
        """The lends that haven't ended."""
        with self._lock:
            self._refresh()
            return list(self._lends)

    def counted(self, found: list[gpus.Gpu]) -> list[gpus.Gpu]:
        """nvidia-smi's GPUs (``gpus.query``'s), with what the hold has on its GPU counted as free
        for this server's models: free memory, and what the hold has. What this process holds
        there (``mine_mib``, which nvidia-smi counts with the placeholders in it) is then what it
        holds besides, and at least what its models loaded there have been given (a container's
        nvidia-smi lists none of this process's memory). It is marked as the one held, which a
        model goes on before any other with room (gpus.best). The other GPUs are as nvidia-smi has
        them.

        What a model loaded here was given and PyTorch no longer has (its cache was given back to
        the driver, and couldn't all be put back: ``_give_again``) is free memory by nvidia-smi's
        count and still that model's: it isn't counted as room for anything else. Nor is what a
        program of the server's was given and may not have taken yet (it loads its models for a
        while): of what is free, as much as the programs that run were given (``_out_mib``).
        Nobody says what a program will still take, so that much is its own for as long as it runs."""
        with self._lock:
            self._refresh()
            held = sum(mib for mib, _ in self._chunks)
            here = sum(lend.mib for lend in self._lends if not lend.out)
            out = self._out_mib()
            theirs = self._theirs()
        return [replace(gpu, free_mib=max(0, gpu.free_mib - min(gpu.free_mib, out) + held - theirs),
                        mine_mib=max(gpu.mine_mib - held, here), kept=True)
                if gpu.uuid == self.gpu.uuid else gpu for gpu in found]

    def _out_mib(self) -> int:
        """What the programs that run with room from the hold were given in the driver, in MiB:
        each its share and LEAVE_MIB more, for its CUDA context. Called with the lock held."""
        return sum(lend.mib + self.leave_mib for lend in self._lends if lend.out)

    def describe(self) -> dict:
        """What is held, for /ui/api/info: the GPU (nvidia-smi's number and its UUID), what the hold
        has in MiB, what it leaves free, and how many lends of its room are under way."""
        with self._lock:
            self._refresh()
            return {"gpu": self.gpu.index, "uuid": self.gpu.uuid, "heldMib": self.held_mib, "leaveMib": self.leave_mib,
                    "lent": len(self._lends)}

    # -- taking memory ----------------------------------------------------------------------

    def start(self) -> None:
        """Starts the thread that takes what is free now, and what comes free later."""
        self._thread = threading.Thread(target=self._run, name="gpu-hold", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stopped.is_set():
            try:
                self.grow()
                self._failed = False
            except Exception as e:  # noqa: BLE001 - the hold mustn't take the server down
                if not self._failed:
                    log.warning("Couldn't take what is free of GPU %d (%s); trying again every %.0f s", self.gpu.index, e, self.every_s)
                    self._failed = True
            self.looked.set()
            self._wake.wait(self.every_s)
            self._wake.clear()

    def wake(self) -> None:
        """Has the thread look at once."""
        self._wake.set()

    def grow(self) -> int:
        """Takes what is free of the GPU but LEAVE_MIB, in placeholders, unless anything has been
        given room there and still has it; returns what it took, in MiB. What this process has
        cached and nothing uses (a model let go of without its cache emptied) is first given back to
        the driver, so that the placeholders come from the driver and leave the GPU as full as can be:
        where that has grown since the last look, as PyTorch empties the cache of every GPU at once,
        and what it can't give back (a free block beside one in use) would have it do so at every look.
        What it can't give back is taken where it is, last (``_take_cached``)."""
        with self._lock:
            self._refresh()
            if self._stopped.is_set() or self._lends:
                return 0
            if not self._settled:
                # Before the first placeholder: what PyTorch keeps for good, out of the models' way.
                # With the lock held, so that a model of the server's that is about to load waits
                # for it (``room_here`` asks the hold first): for SETTLE_S at the most.
                self._settled = True
                try:
                    self.memory.settle(self.gpu.cuda)
                except Exception as e:  # noqa: BLE001 - then it is made as the models run, as without
                    log.warning("GPU %d: PyTorch's workspaces couldn't be made ahead of the hold (%s)", self.gpu.index, e)
                if not self._chunks:
                    try:
                        self._beside_mib = self.memory.reserved_bytes(self.gpu.cuda) // MIB
                    except Exception as e:  # noqa: BLE001 - a reading is never what fails
                        log.debug("GPU %d: PyTorch doesn't say what it has of it (%s)", self.gpu.index, e)
            cached = self.memory.spare(self.gpu.cuda) >= self._spare_after + CHUNKS_MIB[-1] * MIB
            if cached:
                self.memory.empty_cache()
            free, _ = self.memory.free_total(self.gpu.cuda)
            took = 0
            for size in CHUNKS_MIB:
                while free - size * MIB >= self.leave_mib * MIB:
                    try:
                        block = self.memory.take(self.gpu.cuda, size * MIB)
                    except Exception as e:  # noqa: BLE001 - another program took it meanwhile, say
                        log.debug("GPU %d: no placeholder of %d MiB (%s)", self.gpu.index, size, e)
                        break
                    self._chunks.append((size, block))
                    took += size
                    free, _ = self.memory.free_total(self.gpu.cuda)
            if cached:
                took += self._take_cached()
            self._spare_after = self.memory.spare(self.gpu.cuda)
        self._say()
        return took

    def _take_cached(self) -> int:
        """Takes, in placeholders, what this process has cached of the GPU that the driver can't
        have back: the free part of a block of which something is still in use. A model loaded
        here can leave that behind in a block it was given: a workspace of PyTorch's for cuBLAS
        that wasn't made ahead (``TorchMemory.settle``), a few MiB that outlive the model, in a
        block of 4 GB. It is no other program's to take, but it wouldn't count as room for the
        server's own models either. Returns what it took, in MiB. A
        placeholder that PyTorch took from the driver instead (its cache had no free block of that
        size: what is cached is then as much as before) goes back there. Called with the lock held."""
        cuda, took = self.gpu.cuda, 0
        for size in CHUNKS_MIB:
            while (before := self.memory.spare(cuda)) >= size * MIB:
                try:
                    block = self.memory.take(cuda, size * MIB)
                except Exception as e:  # noqa: BLE001 - neither the cache nor the driver has a block of it
                    log.debug("GPU %d: no placeholder of %d MiB from the cache (%s)", self.gpu.index, size, e)
                    break
                if before - self.memory.spare(cuda) < size * MIB // 2:
                    self.memory.give(block)
                    self.memory.empty_cache()
                    break
                self._chunks.append((size, block))
                took += size
        return took

    def _drop(self, mib: int) -> int:
        """Drops placeholders worth at least ``mib`` (all there are, where they are worth less),
        into the allocator's cache: each time the smallest that covers what is left, else the
        largest. Returns what was dropped, in MiB. Called with the lock held."""
        dropped = 0
        while dropped < mib and self._chunks:
            left = mib - dropped
            covers = [c for c in self._chunks if c[0] >= left]
            chunk = min(covers, key=lambda c: c[0]) if covers else max(self._chunks, key=lambda c: c[0])
            self.memory.give(chunk[1])  # (first: one that can't be given stays the hold's)
            self._chunks.remove(chunk)
            dropped += chunk[0]
        return dropped

    # -- giving it ---------------------------------------------------------------------------

    def lend_here(self, what: str, mib: int) -> Lend:
        """Room for ``what``, a model about to be loaded in this process, of ``mib``: placeholders
        worth that are dropped into PyTorch's cache, where the model's allocations find them, and
        not given back to the driver. End the lend once the model has been let go of (``room_here``
        has it end then by itself)."""
        with self._lock:
            self._refresh()
            lend = Lend(self, what, mib, out=False)
            self._lends.append(lend)  # first: whatever fails after, the caller has a lend to end
            try:
                lend.gave_mib = self._drop(mib)
            except Exception as e:  # noqa: BLE001 - the model loads with what PyTorch finds
                log.warning("GPU %d: couldn't give %s its room from the hold (%s)", self.gpu.index, what, e)
            lend.left_mib = sum(size for size, _ in self._chunks)
        log.info("GPU %d: %.1f GB of what the hold had is for %s, in this process", self.gpu.index, lend.gave_mib / 1024, what)
        self._say()
        return lend

    def lend_out(self, what: str, mib: int, everything: bool = False) -> Lend:
        """Room for ``what``, a program about to start on the GPU, of ``mib``: placeholders are
        dropped and their memory given back to the driver until it has that and LEAVE_MIB more
        free, or the hold has nothing left. With ``everything``, all the hold has is given: for a
        program that ran out of memory with ``mib`` (``run_out``). End the lend once the program
        has ended.

        Where another program was given room before and still runs, what the driver has free may be
        that one's, which it hasn't taken yet (it loads its models for a while): this one's room
        comes on top of what is free, up to what the others were given."""
        want = (mib + self.leave_mib) * MIB
        free, beside, failed = 0, 0, False
        with self._lock:
            self._refresh()
            others = self._out_mib() * MIB
            lend = Lend(self, what, mib, out=True)
            self._lends.append(lend)  # first: whatever fails after, the caller has a lend to end
            try:
                if everything:
                    want = max(want, self.memory.free_total(self.gpu.cuda)[1])
                free, _ = self.memory.free_total(self.gpu.cuda)
                beside = min(free, others)
                want += beside
                if free < want:
                    lend.gave_mib += self._drop(-(-(want - free) // MIB))
                self.memory.empty_cache()
                free, _ = self.memory.free_total(self.gpu.cuda)
                while free < want and self._chunks:
                    # What was dropped stayed in the cache in part (a block of it in use beside it), or
                    # another program has taken some meanwhile: more, until the driver has it.
                    lend.gave_mib += self._drop(-(-(want - free) // MIB))
                    self.memory.empty_cache()
                    free, _ = self.memory.free_total(self.gpu.cuda)
                # Emptying the cache gave the driver what was spare of the room of a model loaded
                # here, too: that goes back into the cache, beside what the program was given.
                if self._give_again(want):
                    free, _ = self.memory.free_total(self.gpu.cuda)
            except Exception as e:  # noqa: BLE001 - the program isn't what fails: it starts with what the GPU has free
                failed = True
                log.warning("GPU %d: couldn't give %s its room from the hold (%s): it starts with what the GPU has free",
                            self.gpu.index, what, e)
            lend.left_mib = sum(size for size, _ in self._chunks)
        if failed:
            pass
        elif everything:
            log.info("GPU %d: all the hold had (%.1f GB) is free for %s, until it ends: %.1f GB are free there now", self.gpu.index,
                     lend.gave_mib / 1024, what, free / 1024**3)
        elif free < want:
            log.info("GPU %d has %.1f GB free for %s, short of the %.1f GB it needs and %.1f GB more, with nothing left in the hold",
                     self.gpu.index, (free - beside) / 1024**3, what, mib / 1024, self.leave_mib / 1024)
        else:
            log.info("GPU %d: %.1f GB of what the hold had is free for %s, until it ends", self.gpu.index, lend.gave_mib / 1024, what)
        self._say()
        return lend

    def _end(self, lend: Lend) -> None:
        with self._lock:
            if lend.ended:
                return
            lend.ended = True
            if lend in self._lends:
                self._lends.remove(lend)
        self.wake()

    def _refresh(self) -> None:
        """Ends the lends whose model or program no longer has its room. Called with the lock held."""
        for lend in list(self._lends):
            if lend.keep_while is not None and not _says_yes(lend.keep_while):
                lend.ended = True
                self._lends.remove(lend)

    def empty_cache(self) -> None:
        """What the server does where it would have PyTorch give its cache back to the driver
        (after a job, as a model is let go of): that, and the hold takes it at once. Not while a
        model here still has room it was given in the cache, as on the held GPU that would give
        the room away: PyTorch empties the cache of every GPU at once. Unless there is something
        to give back on another GPU, where a model of the server's own has been loaded in this
        process (``loaded_elsewhere``): that GPU is shared, and a job that waits for room there
        would wait for as long as the model here stays loaded. The cache is emptied then, and what
        was spare of this model's room is taken from the driver again at once and put back in the
        cache (``_give_again``)."""
        with self._lock:
            self._refresh()
            if any(not lend.out for lend in self._lends) and not self._cached_elsewhere():
                log.debug("PyTorch's cache is kept: a model on GPU %d has room in it", self.gpu.index)
                return
            before = self._free()
            self.memory.empty_cache()
            self._elsewhere_after = self._elsewhere()
            # What that gave the driver of a model's room here goes back, and no more: the driver
            # keeps what it had free before, which may be a program's share (``lend_out``).
            if before is not None:
                self._give_again(before)
        self.wake()

    def _free(self) -> int | None:
        """What the driver has free of the held GPU, in bytes; None where it can't say."""
        try:
            return self.memory.free_total(self.gpu.cuda)[0]
        except Exception as e:  # noqa: BLE001 - a reading is never what fails
            log.debug("GPU %d: the driver doesn't say what it has free (%s)", self.gpu.index, e)
            return None

    def loaded_elsewhere(self, cuda: int | None) -> None:
        """Notes that a model of the server's own is being loaded in this process on another GPU
        than the held one (numbered ``cuda``, as in "cuda:N"; None: CUDA's first): what it leaves
        cached there is given back to the driver as the server empties its cache (``empty_cache``)."""
        with self._lock:
            self._others.add(0 if cuda is None else cuda)

    def _elsewhere(self) -> int:
        """What this process has cached on the other GPUs it has loaded models on, in bytes; 0
        where PyTorch can't say."""
        try:
            return sum(self.memory.spare(cuda) for cuda in self._others)
        except Exception as e:  # noqa: BLE001 - then the cache here is kept, as with one GPU
            log.debug("PyTorch doesn't say what it has cached on the other GPUs (%s)", e)
            return 0

    def _theirs(self) -> int:
        """What the models loaded here were given of the held GPU that PyTorch no longer has, in
        MiB: its cache was given back to the driver since. Called with the lock held."""
        given = sum(lend.gave_mib for lend in self._lends if not lend.out)
        if not given:
            return 0
        held = sum(mib for mib, _ in self._chunks)
        try:
            return max(0, given - max(0, self.memory.reserved_bytes(self.gpu.cuda) // MIB - self._beside_mib - held))
        except Exception as e:  # noqa: BLE001 - a reading is never what fails
            log.debug("GPU %d: PyTorch doesn't say what it has of it (%s)", self.gpu.index, e)
            return 0

    def _give_again(self, keep_free: int) -> int:
        """After PyTorch's cache was given back to the driver while a model loaded here had room
        in it: takes what was spare of that room from the driver again and puts it back in the
        cache, where it is the model's as before and no other program's, for as long as the driver
        keeps ``keep_free`` bytes free besides. Returns what it put back, in MiB. Called with the
        lock held."""
        want, blocks, back = self._theirs(), [], 0
        try:
            for size in CHUNKS_MIB:
                while want - back >= size and self.memory.free_total(self.gpu.cuda)[0] - size * MIB >= keep_free:
                    blocks.append(self.memory.take(self.gpu.cuda, size * MIB))
                    back += size
        except Exception as e:  # noqa: BLE001 - another program took it meanwhile, say
            log.debug("GPU %d: no more of a model's room could be put back (%s)", self.gpu.index, e)
        # All of them first, and then back into the cache: one given back at once would be the next one taken.
        for block in blocks:
            self.memory.give(block)
        return back

    def _cached_elsewhere(self) -> bool:
        """Whether there is more cached on the other GPUs than was left there when the cache was
        last emptied (what stays is what PyTorch can't give back), by a placeholder's worth."""
        return self._elsewhere() >= self._elsewhere_after + CHUNKS_MIB[-1] * MIB

    def stop(self) -> None:
        """Lets go of everything the hold has, to the driver, and stops looking for more."""
        self._stopped.set()
        self._wake.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=STOP_S)
        if not self._lock.acquire(timeout=STOP_S):
            # Something of the GPU's hangs with the lock held: the driver frees it all as the process ends.
            log.warning("GPU %d: the hold couldn't be let go of in %.0f s; the driver frees it as the server ends",
                        self.gpu.index, STOP_S)
            return
        try:
            had = self.held_mib
            for _, block in self._chunks:
                self.memory.give(block)
            self._chunks.clear()
            self.memory.empty_cache()
        finally:
            self._lock.release()
        if had:
            log.info("Let go of the %.1f GB held of GPU %d", had / 1024, self.gpu.index)

    def _say(self) -> None:
        """The log says what the hold has, when that has changed by SAY_MIB or more since it last did."""
        held = self.held_mib
        if abs(held - self._said_mib) >= SAY_MIB or (held == 0) != (self._said_mib == 0):
            self._said_mib = held
            # (a reading that fails is never what fails: a lend that has been made is the caller's to end)
            free = self._free()
            log.info("Holding %.1f GB of GPU %d for this server; %s of it is free to other programs", held / 1024,
                     self.gpu.index, "the driver doesn't say what" if free is None else f"{free / 1024**3:.1f} GB")


# -- the server's hold -------------------------------------------------------------------------

_current: Hold | None = None


def current() -> Hold | None:
    """The server's hold, where it has one."""
    return _current


def install(hold: Hold | None) -> None:
    """Makes ``hold`` the server's (None: it has none). For ``start``, and for tests."""
    global _current
    _current = hold


def start(environ: Mapping[str, str] = os.environ, memory: Callable[[], Memory] | None = None,
          read: Callable[[], list[gpus.Gpu] | None] | None = None, run: bool = True) -> Hold | None:
    """The server's hold, as the setting (gpus.HOLD) says, started (with ``run``, its thread too);
    None where it says to hold nothing, or nothing can be held: then the log says why, once.
    ``memory`` (TorchMemory) and ``read`` (gpus.query) stand in for the GPU in tests."""
    value = environ.get(gpus.HOLD, "").strip()
    if value.lower() in OFF:
        return None
    try:
        return _start(value, memory, read, run)
    except Exception as e:  # noqa: BLE001 - never the server's start
        log.warning("%s=%s: nothing is held (%s)", gpus.HOLD, value, e)
        return None


def _start(value: str, memory: Callable[[], Memory] | None, read: Callable[[], list[gpus.Gpu] | None] | None,
           run: bool) -> Hold | None:
    found = (read or gpus.query)()
    if not found:
        log.warning("%s=%s: nothing is held, as nvidia-smi doesn't say which GPUs there are", gpus.HOLD, value)
        return None
    if value.lower() in ON:
        gpu = max(found, key=lambda g: g.free_mib)
    elif not value.startswith("GPU-"):
        log.warning("%s=%s: nothing is held, as that is neither yes or no nor a GPU's UUID (GPU-..., as nvidia-smi -L lists them)",
                    gpus.HOLD, value)
        return None
    else:
        named = gpus.named(found, value)
        if len(named) != 1:
            log.warning("%s=%s: nothing is held, as that names %s of the GPUs this server may use (%s)", gpus.HOLD, value,
                        "more than one" if named else "none", ", ".join(f"{g.index} {g.uuid}" for g in found))
            return None
        gpu = named[0]
    try:
        mem = (memory or TorchMemory)()
    except Exception as e:  # noqa: BLE001 - no CUDA, no PyTorch: the server runs without a hold
        log.warning("%s=%s: nothing is held, as PyTorch can't use the GPU (%s)", gpus.HOLD, value, e)
        return None
    hold = Hold(gpu, mem)
    log.info("This server holds GPU %d (%s) for itself (%s): it takes what comes free of its %.1f GB, all but %.1f GB, "
             "and gives it to its own models", gpu.index, gpu.uuid, gpus.HOLD, gpu.total_mib / 1024, hold.leave_mib / 1024)
    install(hold)
    if run:
        hold.start()
        # The first look is over before the server goes on: PyTorch's workspaces are made while
        # nothing else of the server's runs on a GPU, and the GPU is taken before the server
        # answers. Not for longer than FIRST_LOOK_S: the hold never keeps the server from starting.
        if not hold.looked.wait(FIRST_LOOK_S):
            log.warning("GPU %d: the hold's first look isn't over after %.0f s; the server starts meanwhile", gpu.index, FIRST_LOOK_S)
    return hold


def stop() -> None:
    """Lets go of what the server holds, if anything (as it stops)."""
    hold = _current
    install(None)
    if hold is not None:
        hold.stop()


def describe() -> dict | None:
    """What the server holds, for /ui/api/info (``Hold.describe``); None where it holds nothing."""
    hold = _current
    return hold.describe() if hold is not None else None


def reading(read: Callable[[], list[gpus.Gpu] | None]) -> Callable[[], list[gpus.Gpu] | None]:
    """``read`` (gpus.query, or a test's stand-in) with what the hold has counted as free on its GPU
    (``Hold.counted``), for every look for room: a model's place (gpus.best, choose, RoomWait), a
    part of the hybrid waiting for room, the summary model's start. Without a hold, what ``read``
    says, as it says it. A reader that counts already is given back as it is."""
    if getattr(read, "counts_the_hold", False):
        return read

    def counted() -> list[gpus.Gpu] | None:
        hold = _current
        if hold is None:
            return read()
        # What nvidia-smi has free and what the hold has are to be of one moment, or memory the
        # hold took or gave meanwhile is counted twice, or not at all: read again where it did.
        for _ in range(3):
            before = hold.held_mib
            found = read()
            if hold.held_mib == before:
                break
        return hold.counted(found) if found else found

    counted.counts_the_hold = True  # type: ignore[attr-defined]
    return counted


def _lends_for(device: str, gpu: int | None) -> Hold | None:
    """The hold, where it holds the GPU of an engine on ``device`` (its "cuda" and number)."""
    hold = _current
    return hold if hold is not None and device == "cuda" and hold.has(gpu) else None


@contextlib.contextmanager
def room_here(engine, mib: int, loaded: Callable[[object], bool] | None = None, what: str | None = None) -> Iterator[None]:
    """Around the loading of ``engine``'s models in this process, on the held GPU: room of ``mib``
    from the hold (``Hold.lend_here``), for as long as the engine has them loaded (``loaded``,
    else its own ``loaded``): the hold looks for that each time, and the end of the engine itself
    ends it too. A load that fails gives the room back. Nothing where nothing is held there, nor for
    an engine whose models run as programs of their own (``loads_here`` False), nor for one that
    is loaded already. ``what``: what the log calls it (the engine's name)."""
    hold = _lends_for(engine.device, engine.gpu)
    has = loaded or (lambda e: e.loaded)
    if hold is None and _current is not None and engine.device == "cuda" and getattr(engine, "loads_here", True):
        _current.loaded_elsewhere(engine.gpu)
    if hold is None or not getattr(engine, "loads_here", True) or has(engine):
        yield
        return
    lend = hold.lend_here(what or engine.name, mib)
    try:
        yield
    except BaseException:
        lend.end()
        raise
    ref = weakref.ref(engine)

    def still() -> bool:
        e = ref()
        return e is not None and has(e)

    lend.keep(still)


@contextlib.contextmanager
def room_out(device: str, gpu: int | None, what: str, mib: int) -> Iterator[Lend | None]:
    """Around a program of the server's own that runs on this process's GPU ``gpu`` (``device``
    "cuda"), from before it starts to after it has ended, however it ends: room of ``mib`` from the
    hold, in the driver (``Hold.lend_out``). Nothing where nothing is held there."""
    hold = _lends_for(device, gpu)
    if hold is None:
        yield None
        return
    with hold.lend_out(what, mib) as lend:
        yield lend


#: What a program says, in any case of letters, that ended for want of GPU memory: PyTorch's and
#: CUDA's words, which the server's programs pass on (hybrid_worker.out_of_memory); cuBLAS's and
#: cuDNN's, whose own memory is outside PyTorch's (CUBLAS_STATUS_ALLOC_FAILED); llama.cpp's.
SHORT_OF_MEMORY = ("out of memory", "alloc_failed", "failed to allocate", "unable to allocate")


def short_of_memory(e: BaseException | str) -> bool:
    """Whether a program (what it wrote), or what started it (its error), says that it ended for
    want of GPU memory (SHORT_OF_MEMORY)."""
    said = str(e).lower()
    return type(e).__name__ == "OutOfMemoryError" or any(words in said for words in SHORT_OF_MEMORY)


def run_out(device: str, gpu: int | None, what: str, mib: int, run: Callable[[], T]) -> T:
    """``run()``, which runs a program of the server's own to its end on this process's GPU ``gpu``
    (``device`` "cuda"), with room of ``mib`` from the hold around it (``room_out``). Where it
    fails for want of memory (``short_of_memory``) and the hold had more to give, it is run once
    more with everything the hold has: ``mib`` is what the program takes as a rule, and a longer
    meeting or more people in it take more, which the GPU would have had for it without a hold.
    However it ends, the hold takes the memory back. Where nothing is held there, ``run()`` alone."""
    hold = _lends_for(device, gpu)
    if hold is None:
        return run()
    with hold.lend_out(what, mib) as lend:
        try:
            return run()
        except Exception as e:  # noqa: BLE001 - only one that says it ran out of memory is tried again
            if not short_of_memory(e) or not lend.left_mib:
                raise
            log.warning("%s ran out of memory on GPU %d with the %.1f GB it was given (%s): once more, with the %.1f GB "
                        "this server still holds there", what, hold.gpu.index, mib / 1024, str(e)[:200], lend.left_mib / 1024)
    with hold.lend_out(what, mib, everything=True):
        return run()


def lend_out(gpu: int | None, what: str, mib: int, everything: bool = False) -> Lend | None:
    """Room in the driver for a program that runs on GPU ``gpu`` until the caller ends the lend
    (the summary model's server, from its start to its stop); None where nothing is held there.
    ``everything``: all the hold has, for one that ran out of memory with ``mib``
    (``Lend.left_mib`` says whether the hold had more to give)."""
    hold = _lends_for("cuda", gpu)
    return hold.lend_out(what, mib, everything) if hold is not None else None


def empty_cache() -> None:
    """``torch.cuda.empty_cache()``, as the server has it after a job and as it lets go of a model,
    so that other programs may use the GPU; with a hold, ``Hold.empty_cache``."""
    hold = _current
    if hold is None:
        import torch

        torch.cuda.empty_cache()
        return
    hold.empty_cache()
