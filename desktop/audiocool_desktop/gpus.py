"""Which GPU a model goes on: the one with the most free memory that has room for it.

The app may share a computer's GPUs with other programs, other people's among them, that come and
go while it runs. So the GPU for a model is chosen each time the model is loaded, from what nvidia-smi
says each GPU has free at that moment, and not once when the app starts. The speech models are loaded
in this process, on the GPU chosen (PyTorch's "cuda:N"); Pandemonium and the summary model run as
programs of their own, which are given that GPU and no other (``environment``).

The GPUs to choose from are those this process may use: every one nvidia-smi lists, or the ones
CUDA_VISIBLE_DEVICES names, where it was set when the app started. The app has CUDA number the GPUs
as nvidia-smi does, in the order they sit on the PCI bus (``ORDER``, set in ``__init__.py``; CUDA's
own order puts the fastest first), so a number in CUDA_VISIBLE_DEVICES means the same GPU to both.

Where nvidia-smi isn't there or can't say, no GPU is chosen: a speech model goes on CUDA's first
GPU, and the programs see every GPU this process does.

Where no GPU has room for a model, the server looks again for a little while (WAIT_S) and then
loads it on the GPU with the most free memory anyway (``choose``). A server that shares its GPUs
with other programs can be set never to (WAIT_FOR_ROOM): what wants the model then looks again
until a GPU has room for it, and says so meanwhile (``RoomWait``): a job between times when it is
put off (App._until_room), the live text once a second. Each look is a try of its own, so that no
lock is held while it waits.

A server can also be set to keep one GPU's memory for itself (HOLD): it takes what comes free
there and gives it to its own models as they load (gpuhold.py). What it holds there counts as
room for its own models wherever room is looked for here, as the readers of nvidia-smi it is
given say (gpuhold.reading), and that GPU comes first for them for as long as it has room
(``best``): another GPU with more free memory is somebody else's to use.
"""

from __future__ import annotations

import contextlib
import logging
import math
import os
import random
import subprocess
import threading
import time
from dataclasses import dataclass, replace
from typing import Callable, Mapping, TypeVar

log = logging.getLogger(__name__)

#: How CUDA numbers the GPUs, in this process and the programs it starts: as nvidia-smi does.
ORDER = "PCI_BUS_ID"
#: Where no GPU has room for a model that is to be loaded, how long to keep looking for one before
#: the model goes on the GPU with the most free memory anyway: memory a program has just let go of
#: (one that has ended, say) can take a moment to come free.
WAIT_S = 20.0
#: How often to look again meanwhile.
EVERY_S = 1.0
#: The setting, in the server's environment, for a server whose GPUs other programs use too: "1"
#: (or "yes", "true", "on") and no model is ever loaded on a GPU that hasn't room for it. Loaded
#: there anyway, as it is after WAIT_S without the setting, a model can push another program's work
#: on that GPU out of memory, or run out itself, as two of the models together don't fit a 24 GB
#: GPU at their peaks. With it, a job whose model finds no GPU with room is put off and looks
#: again later, for as long as it takes, while the jobs after it go on, and says meanwhile what it
#: waits for; a cancel ends the wait. A model that no GPU here can hold isn't waited for (TooLarge). The live text of a recording waits to start for as long as the
#: recording goes on. What can't be cancelled (a reply for the phone, a round of live text whose
#: model was unloaded meanwhile) is refused after WAIT_S instead. Unset, everything is as it was.
WAIT_FOR_ROOM = "AUDIOCOOL_GPU_WAIT_FOR_ROOM"
#: The setting for a server that keeps one GPU's memory for itself, so that other programs find
#: that GPU full and its own models still find room there (gpuhold.py): "1" (or "yes", "true",
#: "on") for the GPU with the most free memory as the server starts, of those it may use, or one
#: of them named by its UUID or the start of one ("GPU-1a2b", as ``nvidia-smi -L`` lists them and
#: CUDA_VISIBLE_DEVICES takes them: ``named``). A number is yes or no and never a GPU's: "0" holds
#: nothing, as do "no", "false", "off", and the setting unset or empty, and everything is then as
#: it was. It doesn't depend on WAIT_FOR_ROOM, and the two can be set together.
HOLD = "AUDIOCOOL_GPU_HOLD"
#: Where room comes free on a GPU after a wait, the model is loaded only after a random while of
#: this many seconds and another look that finds the room still there: another program waiting
#: for the same memory, another copy of AudioCool say, sees it come free as well, and of two that
#: look once a second, the one that waits less has it. That narrows the race between them but
#: can't close it: what one has begun to load may not show in nvidia-smi yet when the other looks.
SETTLE_S = (0.5, 3.0)
#: What of a GPU's memory is never free, in MiB, even where no other program uses the GPU: what
#: the driver keeps for itself (nvidia-smi counts it as used: a few hundred MiB on today's cards),
#: and this server's own CUDA context (some 300 MiB, from the first time it uses the GPU). Where
#: the server waits for room, a model that needs more than a GPU's memory in all less this would
#: wait for good: the summary model's 14.8 GB on a T4 of 15 GB, Qwen3-ASR's 12 GB on a card of 12
#: GB. It is refused at once instead (TooLarge). The figure is a round one, on the side of waiting:
#: a model that might just fit is left to wait.
RESERVE_MIB = 512

T = TypeVar("T")


def waits_for_room(environ: Mapping[str, str] = os.environ) -> bool:
    """Whether the server is set never to load a model on a GPU without room for it (WAIT_FOR_ROOM)."""
    return environ.get(WAIT_FOR_ROOM, "").strip().lower() in ("1", "true", "yes", "on")


class NoRoom(RuntimeError):
    """No GPU has room for a model that isn't to be loaded without it (WAIT_FOR_ROOM), and the time
    to look for one is up (``until_room``)."""


class Cancelled(Exception):
    """What wanted a GPU with room for a model was cancelled while it waited for one (``until_room``)."""


class TooLarge(RuntimeError):
    """A model needs more of a GPU's memory than any GPU here can ever have free: its memory in
    all, less what is always in use (RESERVE_MIB)."""


class NoRoomYet(Exception):
    """No GPU has room for a model just now (``RoomWait.look``): look again in ``again_s``
    seconds. ``line`` says so, for people. ``settling``: a GPU has room again after a wait, and is
    looked at once more before it is taken (SETTLE_S)."""

    def __init__(self, line: str, again_s: float, settling: bool = False):
        super().__init__(line)
        self.line, self.again_s, self.settling = line, again_s, settling


@dataclass(frozen=True)
class Gpu:
    """A GPU this process may use, as nvidia-smi had it when asked."""

    #: nvidia-smi's number for it.
    index: int
    #: Its number among the GPUs this process may use: CUDA's here, as in PyTorch's "cuda:N".
    cuda: int
    uuid: str
    free_mib: int
    total_mib: int
    #: What this process holds of its memory: CUDA's own, and a model loaded on it here.
    mine_mib: int = 0
    #: Whether it is the GPU this server keeps for itself (HOLD), as the hold's reading says
    #: (gpuhold.Hold.counted): the server's own models go there first (``best``).
    kept: bool = False


def _never() -> bool:
    return False


def _ask(query: str) -> list[list[str]] | None:
    """nvidia-smi's answer to a query, as the fields of each line; None if it gives none."""
    try:
        out = subprocess.run(["nvidia-smi", query, "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return [[field.strip() for field in line.split(",")] for line in out.stdout.splitlines() if line.strip()]


def usable(gpus: list[Gpu], visible: str | None) -> list[Gpu]:
    """Of the GPUs nvidia-smi lists, those a process may use whose CUDA_VISIBLE_DEVICES is
    ``visible``, numbered as CUDA numbers them there: every one, by nvidia-smi's number, where it
    isn't set; else the ones it names, by number or by UUID (or the start of one), in its order,
    up to the first entry that names none of them, where CUDA stops too."""
    if visible is None:
        return sorted((replace(gpu, cuda=gpu.index) for gpu in gpus), key=lambda gpu: gpu.index)
    out: list[Gpu] = []
    for entry in visible.split(","):
        found = named(gpus, entry)
        if len(found) != 1 or any(gpu.index == found[0].index for gpu in out):
            break
        out.append(replace(found[0], cuda=len(out)))
    return out


def named(gpus: list[Gpu], entry: str) -> list[Gpu]:
    """The GPUs of ``gpus`` that ``entry`` names, as an entry of CUDA_VISIBLE_DEVICES does: by
    nvidia-smi's number, or by UUID or the start of one ("GPU-" and more). One, where it names one."""
    entry = entry.strip()
    return [gpu for gpu in gpus if (entry.isdigit() and gpu.index == int(entry)) or (entry.startswith("GPU-") and gpu.uuid.startswith(entry))]


def query(environ: Mapping[str, str] = os.environ, pid: int | None = None) -> list[Gpu] | None:
    """The GPUs this process may use (``usable``), each with the memory it has free now and what
    this process holds of it, as nvidia-smi says; None if it can't say."""
    rows = _ask("--query-gpu=index,uuid,memory.free,memory.total")
    if not rows:
        return None
    try:
        listed = [Gpu(int(index), int(index), uuid, int(free), int(total)) for index, uuid, free, total in rows]
    except ValueError:  # a field it doesn't know ("[N/A]"), or another number of them
        return None
    pid = os.getpid() if pid is None else pid
    mine: dict[str, int] = {}
    for row in _ask("--query-compute-apps=gpu_uuid,pid,used_memory") or []:
        try:
            if len(row) == 3 and int(row[1]) == pid:
                mine[row[0]] = mine.get(row[0], 0) + int(row[2])
        except ValueError:
            pass
    return [replace(gpu, mine_mib=mine.get(gpu.uuid, 0)) for gpu in usable(listed, environ.get("CUDA_VISIBLE_DEVICES"))]


def best(gpus: list[Gpu], need_mib: int, here: int | None = None, own: bool = False) -> Gpu | None:
    """The GPU for a model that takes ``need_mib`` of a GPU's memory: the one numbered ``here``
    (where the model is loaded already) as long as that still has room for it, else the one the
    server keeps for itself (``Gpu.kept``) where that has room, else the one with the most free
    memory that has room; None if none has. With ``own``, what this process holds of a GPU counts
    as free: the model loaded here is the one being placed."""
    def room(gpu: Gpu) -> int:
        return gpu.free_mib + (gpu.mine_mib if own else 0)

    fits = [gpu for gpu in gpus if room(gpu) >= need_mib]
    return (next((gpu for gpu in fits if gpu.cuda == here), None) or next((gpu for gpu in fits if gpu.kept), None)
            or max(fits, key=room, default=None))


def choose(read: Callable[[], list[Gpu] | None], need_mib: int, wait_s: float | None = None,
           cancelled: Callable[[], bool] = _never) -> Gpu | None:
    """The GPU to load a model on that takes ``need_mib`` of a GPU's memory, from what ``read``
    (``query``) says: the one with the most free memory that has room for it. Where none has,
    ``read`` is asked again every EVERY_S seconds for up to ``wait_s`` (WAIT_S), or until
    ``cancelled`` says so, and then it is the one with the most free memory. None where ``read``
    can't say, or there is no GPU to choose."""
    give_up = time.monotonic() + (WAIT_S if wait_s is None else wait_s)
    while True:
        gpus = read()
        if not gpus:
            return None
        found = best(gpus, need_mib)
        if found is not None:
            return found
        most = max(gpus, key=lambda gpu: gpu.free_mib)
        if time.monotonic() >= give_up or cancelled():
            log.warning("No GPU has the %.1f GB free that a model needs; GPU %d has the most (%.1f GB)",
                        need_mib / 1024, most.index, most.free_mib / 1024)
            return most
        time.sleep(EVERY_S)


class RoomWait:
    """A wait for a GPU with room for a model, where the server waits for room (WAIT_FOR_ROOM). It
    is made of looks (``look``), each in a try of its own (Registry.engine, Summaries.start),
    whoever makes them and however far apart: a job that is put off and tried again (App), the
    live text that looks again while its recording goes on (SharedLive). What has been seen is
    kept from one look to the next: whether it has begun to wait, the line that says so, when a
    look last found no room, and a GPU that has had room since. The jobs that wait for the same
    model share one (App._until_room)."""

    def __init__(self, what: str, need_mib: int, settle: Callable[[], float] | None = None):
        self.what, self.need_mib = what, need_mib
        self._settle = settle or (lambda: random.uniform(*SETTLE_S))
        #: When it began to wait: the first look that found no GPU with room (None: not waiting).
        self.began: float | None = None
        #: What it waits for, a line for people, and the most that one GPU has free, in GB.
        self.line = ""
        self.free_gb = 0.0
        #: When a look last found no GPU with room, or nvidia-smi couldn't say once the wait had
        #: begun (None: none has since a GPU had room, or none has looked).
        self.looked_at: float | None = None
        #: Told as a look gives the GPU for the model, before the model is loaded there: what was
        #: said while it waited is put back (the live text's line, a job's phase).
        self.found: Callable[[], None] | None = None
        self._until: float | None = None  # a GPU has had room since the wait: taken if it still has, after this
        self._blind = False  # nvidia-smi has failed to say since the wait began (the log says so once)

    def look(self, read: Callable[[], list[Gpu] | None]) -> Gpu | None:
        """The GPU with the most free memory that has room for the model, as ``read`` (``query``)
        says now; NoRoomYet where none has. None where it can't say, as without the setting, but
        only until the wait has begun: then a reading that fails is no room yet. Where a GPU has
        room again after a wait, it is given only once a look after a random while (SETTLE_S) finds
        it still has. TooLarge where no GPU can ever have that much free (RESERVE_MIB). The log says
        so as the wait begins and as it ends, and not at each look."""
        gpus = read()
        now = time.monotonic()
        if not gpus:
            if self.began is None:
                return self._give(None)
            if not self._blind:
                self._blind = True
                log.info("nvidia-smi doesn't say what the GPUs have free just now: %s goes on waiting for room", self.what)
            self._until, self.looked_at = None, now
            raise NoRoomYet(self.line, EVERY_S)
        self._blind = False
        largest = max(gpus, key=lambda gpu: gpu.total_mib)
        if self.need_mib > largest.total_mib - RESERVE_MIB:
            raise TooLarge(f"{self.what} needs {self.need_mib / 1024:.1f} GB of a GPU's memory free, more than any GPU here can have "
                           f"(the largest has {largest.total_mib / 1024:.1f} GB in all, about {RESERVE_MIB / 1024:.1f} GB of it never free)")
        found = best(gpus, self.need_mib)
        if found is None:
            most = max(gpus, key=lambda gpu: gpu.free_mib)
            # (What is free is rounded down: a GPU short of room never says it has what is needed.)
            self.free_gb = math.floor(most.free_mib / 1024 * 10) / 10
            self.line = f"Waiting for room on a GPU: {self.free_gb:.1f} of the {self.need_mib / 1024:.1f} GB it needs are free"
            self._until, self.looked_at = None, now
            if self.began is None:
                self.began = now
                log.info("No GPU has the %.1f GB free that %s needs (the most is %.1f GB, on GPU %d): it waits for one to have it",
                         self.need_mib / 1024, self.what, self.free_gb, most.index)
            raise NoRoomYet(self.line, EVERY_S)
        self.looked_at = None
        if self.began is not None:
            if self._until is None:
                self._until = now + max(0.0, self._settle())
            if now < self._until:
                raise NoRoomYet(self.line, self._until - now, settling=True)
            log.info("GPU %d has room for %s now (%.1f GB free), after %.0f s", found.index, self.what, found.free_mib / 1024,
                     now - self.began)
            self.began, self._until = None, None
        return self._give(found)

    def _give(self, gpu: Gpu | None) -> Gpu | None:
        """``gpu``, for the model to be loaded on (None: on CUDA's first, where nvidia-smi can't
        say), once ``found`` has been told."""
        if self.found is not None:
            self.found()
        return gpu

    def give_up(self) -> None:
        """What waited no longer does, without a GPU (it was cancelled, say): the log says so."""
        if self.began is not None:
            log.info("%s no longer waits for a GPU with room, after %.0f s", self.what[:1].upper() + self.what[1:],
                     time.monotonic() - self.began)
        self.began, self._until = None, None


def until_room(attempt: Callable[[], T], wait: RoomWait, cancelled: Callable[[], bool] = _never, wait_s: float | None = None,
               tell: Callable[[str], None] | None = None) -> T:
    """``attempt``, a try that looks once with ``wait`` (Registry.engine, say), again and again
    until it doesn't raise NoRoomYet, and what it gives then. Nothing is held between the tries:
    each takes and lets go of its own lock. ``tell`` is told each time what it waits for. A cancel
    ends it with Cancelled, and the end of ``wait_s`` (WAIT_S; ``math.inf``: no end) with NoRoom."""
    give_up = time.monotonic() + (WAIT_S if wait_s is None else wait_s)
    while True:
        try:
            return attempt()
        except NoRoomYet as e:
            if tell is not None:
                tell(e.line)
            if cancelled():
                wait.give_up()
                raise Cancelled(f"{wait.what} was cancelled while it waited for a GPU with room") from None
            if not e.settling and time.monotonic() >= give_up:
                wait.give_up()
                raise NoRoom(f"No GPU has the {wait.need_mib / 1024:.1f} GB free that {wait.what} needs just now "
                             f"(the most one has is {wait.free_gb:.1f} GB)") from None
            time.sleep(e.again_s)


#: The GPUs held as ``holding`` says, one entry for each recording that holds one.
_held: list[int | None] = []
_held_lock = threading.Lock()


@contextlib.contextmanager
def holding(cuda: int | None):
    """While a recording is transcribed on this process's GPU numbered ``cuda`` (as in "cuda:N";
    None where no GPU was chosen) by an engine whose models load there one after another, each once
    the one before has let go of it (the hybrid's): between two of them the GPU looks free when it
    isn't. What would start beside it keeps off it (``held``): the summary model, for a phone's
    reply (server.py)."""
    with _held_lock:
        _held.append(cuda)
    try:
        yield
    finally:
        with _held_lock:
            _held.remove(cuda)


def held() -> list[int | None]:
    """The GPUs held for recordings just now (``holding``), one entry for each."""
    with _held_lock:
        return list(_held)


def environment(cuda: int | None, environ: Mapping[str, str] = os.environ) -> dict[str, str]:
    """What to add to the environment of a program this process starts, for it to run on this
    process's GPU numbered ``cuda`` (as in "cuda:N") and see no other: that GPU as this process's
    CUDA_VISIBLE_DEVICES names it, or by nvidia-smi's number. Nothing where no GPU was chosen
    (None): the program then sees the GPUs this process does."""
    if cuda is None:
        return {}
    visible = environ.get("CUDA_VISIBLE_DEVICES")
    if visible is None:
        return {"CUDA_DEVICE_ORDER": ORDER, "CUDA_VISIBLE_DEVICES": str(cuda)}
    names = [entry.strip() for entry in visible.split(",")]
    return {"CUDA_DEVICE_ORDER": ORDER, "CUDA_VISIBLE_DEVICES": names[cuda]} if 0 <= cuda < len(names) else {}
