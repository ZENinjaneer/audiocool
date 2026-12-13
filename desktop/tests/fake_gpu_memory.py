"""One GPU's memory as the driver and PyTorch's caching allocator have it, for the tests of the
server's hold (gpuhold.py), which uses it as its ``Memory``: no GPU is needed.

The driver has the GPU's memory in all, less what other programs have taken and what this process
has: its CUDA context and the allocator's segments. The allocator is PyTorch's in the ways the hold
depends on: a request is served from a free block of its cache first (the smallest that fits,
split where more than a MiB would be left over); else it asks the driver for a segment of its own;
where the driver hasn't room, it gives back every segment of which nothing is in use and asks
again; else it is out of memory. A block that is freed goes back to the cache, beside the free
blocks around it in its segment; ``empty_cache`` gives the segments of which nothing is in use back
to the driver. ``peak_free`` is the most the driver has had free since the test last looked
(``watch``), whenever the allocator or another program changed it."""

from __future__ import annotations

import threading

MIB = 1 << 20


class OutOfMemory(RuntimeError):
    def __init__(self, nbytes: int):
        super().__init__(f"CUDA out of memory. Tried to allocate {nbytes / MIB:.0f} MiB")


class Segment:
    def __init__(self, size: int):
        self.size = size
        #: Its blocks in order: [start, size, in use].
        self.blocks: list[list] = [[0, size, False]]

    @property
    def unused(self) -> bool:
        return len(self.blocks) == 1 and not self.blocks[0][2]


class Block:
    """A tensor's memory: a block of a segment."""

    def __init__(self, segment: Segment, start: int, size: int):
        self.segment, self.start, self.size = segment, start, size
        self.freed = False


def _rounded(nbytes: int) -> int:
    """A segment's size for a request, as PyTorch has it: 20 MiB for less than 10, else a multiple of 2 MiB."""
    return 20 * MIB if nbytes < 10 * MIB else -(-nbytes // (2 * MIB)) * 2 * MIB


class FakeGpuMemory:
    def __init__(self, total_mib: int = 24_564, others_mib: int = 0, context_mib: int = 300, cuda: int = 0):
        self.total, self.others, self.context, self.cuda = total_mib * MIB, others_mib * MIB, context_mib * MIB, cuda
        self.segments: list[Segment] = []
        self.lock = threading.RLock()
        self.empties = 0
        #: What this process has cached on another GPU, in bytes, and what of it stays there when
        #: the cache is emptied (a free piece beside one in use).
        self.elsewhere, self.elsewhere_stays = 0, 0
        #: Whether the allocator was made to take ahead what it keeps for good (``settle``).
        self.settled = False
        self.peak_free = self.driver_free()

    # -- what the driver has ------------------------------------------------------------------

    def driver_free(self) -> int:
        return self.total - self.others - self.context - sum(s.size for s in self.segments)

    def free_mib(self) -> int:
        return self.driver_free() // MIB

    def _changed(self) -> None:
        self.peak_free = max(self.peak_free, self.driver_free())

    def watch(self) -> None:
        """From now on, ``peak_free`` is the most the driver has free from now."""
        self.peak_free = self.driver_free()

    # -- another program ----------------------------------------------------------------------

    def other_takes(self, mib: int) -> bool:
        """Another program asks the driver for ``mib``: whether it had it."""
        with self.lock:
            if self.driver_free() < mib * MIB:
                return False
            self.others += mib * MIB
            return True

    def other_frees(self, mib: int) -> None:
        with self.lock:
            self.others -= mib * MIB
            self._changed()

    # -- this process's allocator -------------------------------------------------------------

    @property
    def reserved(self) -> int:
        return sum(s.size for s in self.segments)

    @property
    def allocated(self) -> int:
        return sum(b[1] for s in self.segments for b in s.blocks if b[2])

    def alloc(self, nbytes: int) -> Block:
        """A tensor of ``nbytes`` in this process, as PyTorch's allocator serves it."""
        with self.lock:
            nbytes = -(-nbytes // 512) * 512
            fits = [(b[1], s, b) for s in self.segments for b in s.blocks if not b[2] and b[1] >= nbytes]
            if fits:
                _, segment, block = min(fits, key=lambda f: f[0])
                return self._use(segment, block, nbytes)
            size = _rounded(nbytes)
            if self.driver_free() < size:
                self._release()
                if self.driver_free() < size:
                    raise OutOfMemory(nbytes)
            segment = Segment(size)
            self.segments.append(segment)
            return self._use(segment, segment.blocks[0], nbytes)

    def _use(self, segment: Segment, block: list, nbytes: int) -> Block:
        i = segment.blocks.index(block)
        if block[1] - nbytes > MIB:
            segment.blocks.insert(i + 1, [block[0] + nbytes, block[1] - nbytes, False])
            block[1] = nbytes
        block[2] = True
        return Block(segment, block[0], block[1])

    def free(self, tensor: Block) -> None:
        with self.lock:
            if tensor.freed:
                return
            tensor.freed = True
            blocks = tensor.segment.blocks
            i = next(i for i, b in enumerate(blocks) if b[0] == tensor.start)
            blocks[i][2] = False
            if i + 1 < len(blocks) and not blocks[i + 1][2]:
                blocks[i][1] += blocks.pop(i + 1)[1]
            if i > 0 and not blocks[i - 1][2]:
                blocks[i - 1][1] += blocks.pop(i)[1]

    def _release(self) -> None:
        self.segments = [s for s in self.segments if not s.unused]
        self._changed()

    # -- the hold's Memory --------------------------------------------------------------------

    def free_total(self, cuda: int) -> tuple[int, int]:
        assert cuda == self.cuda
        with self.lock:
            return self.driver_free(), self.total

    def spare(self, cuda: int) -> int:
        with self.lock:
            return self.elsewhere if cuda != self.cuda else self.reserved - self.allocated

    def reserved_bytes(self, cuda: int) -> int:
        with self.lock:
            return self.reserved

    def take(self, cuda: int, nbytes: int) -> Block:
        assert cuda == self.cuda
        return self.alloc(nbytes)

    def give(self, block: Block) -> None:
        self.free(block)

    def empty_cache(self) -> None:
        with self.lock:
            self.empties += 1
            self._release()
            self.elsewhere = min(self.elsewhere, self.elsewhere_stays)

    def settle(self, cuda: int) -> None:
        """PyTorch makes its cuBLAS handles and their workspaces now (the few MiB they take, in
        segments of their own, aren't counted here)."""
        assert cuda == self.cuda
        self.settled = True

    def workspace(self) -> Block | None:
        """A thread's first matrix product: PyTorch's workspace for cuBLAS, 8 MiB from its
        allocator that it keeps for good; nothing where one was made ahead (``settle``)."""
        return None if self.settled else self.alloc(8 * MIB)


class FakeModel:
    """A model loaded in this process on the fake GPU: its tensors, of the sizes given, in MiB."""

    def __init__(self, memory: FakeGpuMemory, sizes_mib: list[float]):
        self.memory, self.sizes = memory, sizes_mib
        self.tensors: list[Block] = []

    def load(self) -> None:
        self.tensors = [self.memory.alloc(int(mib * MIB)) for mib in self.sizes]

    def unload(self) -> None:
        for t in self.tensors:
            self.memory.free(t)
        self.tensors = []
