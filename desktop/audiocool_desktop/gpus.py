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
"""

from __future__ import annotations

import logging
import os
import subprocess
import time
from dataclasses import dataclass, replace
from typing import Callable, Mapping

log = logging.getLogger(__name__)

#: How CUDA numbers the GPUs, in this process and the programs it starts: as nvidia-smi does.
ORDER = "PCI_BUS_ID"
#: Where no GPU has room for a model that is to be loaded, how long to keep looking for one before
#: the model goes on the GPU with the most free memory anyway: memory a program has just let go of
#: (one that has ended, say) can take a moment to come free.
WAIT_S = 20.0
#: How often to look again meanwhile.
EVERY_S = 1.0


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
        entry = entry.strip()
        named = [gpu for gpu in gpus if (entry.isdigit() and gpu.index == int(entry)) or (entry.startswith("GPU-") and gpu.uuid.startswith(entry))]
        if len(named) != 1 or any(gpu.index == named[0].index for gpu in out):
            break
        out.append(replace(named[0], cuda=len(out)))
    return out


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
    (where the model is loaded already) as long as that still has room for it, else the one with
    the most free memory that has room; None if none has. With ``own``, what this process holds
    of a GPU counts as free: the model loaded here is the one being placed."""
    def room(gpu: Gpu) -> int:
        return gpu.free_mib + (gpu.mine_mib if own else 0)

    fits = [gpu for gpu in gpus if room(gpu) >= need_mib]
    return next((gpu for gpu in fits if gpu.cuda == here), None) or max(fits, key=room, default=None)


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
