"""The server's hold of a GPU (audiocool_desktop/gpuhold.py) on a real GPU, with PyTorch's own
allocator: that it takes the GPU's free memory, gives room to a model in this process without the
driver ever having more free, and lends room to a program of its own and takes it back after.

    CUDA_VISIBLE_DEVICES=0 .venv/bin/python tools/gpu_hold_check.py               leave 512 MiB free
    CUDA_VISIBLE_DEVICES=0 .venv/bin/python tools/gpu_hold_check.py --leave 8000  take only part of a shared GPU

1. The hold takes what is free but ``--leave`` MiB; the driver's free memory before and after.
   Another program, which is not the server's, then asks for a gigabyte more than is left: it
   must run out of memory.
2. Room for a model here: tensors of mixed sizes, some larger than the hold's smaller blocks, in
   all ``--here`` MiB. The driver's free memory is sampled after each and every 100 ms, and
   PyTorch's count of allocations it had to retry (giving its cache back to the driver first) is
   read before and after: the driver must never have had more free than after step 1.
3. Room for a program: a child that takes ``--child`` MiB with PyTorch, holds it a second, and
   ends. It must have had it; the hold must not take memory back while it runs, and must have taken
   it back within ``--within`` seconds of its end. A table of what the driver had free, every 100 ms.
4. A program that needs more than its share: a child that takes a gigabyte more than the driver
   has free once it was lent its room. It must run out of memory, be run once more with all the
   hold has (``gpuhold.run_out``) and have it then; and the hold must take it all back after.
5. A program beside a model in this process (a job's, while the live text's model is loaded):
   the child must have its room, and the model must still have, in PyTorch's cache, the room it
   wasn't using, which giving the child its room had PyTorch give back to the driver.
6. Two threads' first matrix products while a model has room: PyTorch's workspaces for cuBLAS,
   which it keeps for good, must not sit in a block the model was given (the hold has PyTorch
   make them before it takes anything), so that the hold has every block again after and a
   program can be given all but what the hold leaves.
7. Two programs given room at once (one for a job, the summary model for a phone's reply): the
   second is given its room on top of the first's, which the first hasn't taken yet; both children
   must have theirs, and the hold must take it all back after.

It ends with status 1 and a line saying what failed, if anything did. It takes the GPU's memory for
as long as it runs: on a GPU others use, give ``--leave`` what they may need meanwhile.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from audiocool_desktop import gpuhold, gpus  # noqa: E402

MIB = 1 << 20
CHILD = """import sys, time, torch
try:
    x = torch.empty(int(sys.argv[1]) << 20, dtype=torch.uint8, device="cuda")
except torch.OutOfMemoryError:
    print("ERROR: The GPU ran out of memory", flush=True)
    sys.exit(1)
x.fill_(1)
torch.cuda.synchronize()
print("took", sys.argv[1], flush=True)
time.sleep(1.0)
"""


class Sampler:
    """The driver's free memory every 100 ms, on a thread of its own, with what the hold has."""

    def __init__(self, torch, hold: gpuhold.Hold):
        self.torch, self.hold, self.rows, self._stop = torch, hold, [], threading.Event()
        self.began = time.monotonic()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def sample(self, what: str = "") -> int:
        free = self.torch.cuda.mem_get_info(0)[0] // MIB
        self.rows.append((time.monotonic() - self.began, free, self.hold.held_mib, len(self.hold.lent()), what))
        return free

    def _run(self) -> None:
        while not self._stop.wait(0.1):
            self.sample()

    def stop(self) -> None:
        self._stop.set()
        self.thread.join()

    def table(self) -> str:
        lines = ["     s   free MiB   held MiB  lent  "]
        lines += [f"{t:6.1f} {free:10d} {held:10d} {lent:5d}  {what}" for t, free, held, lent, what in self.rows]
        return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--leave", type=int, default=gpuhold.LEAVE_MIB, help="MiB the hold leaves free (default %(default)s)")
    p.add_argument("--here", type=int, default=3000, help="MiB of tensors for a model in this process (default %(default)s)")
    p.add_argument("--child", type=int, default=3000, help="MiB the child takes (default %(default)s)")
    p.add_argument("--within", type=float, default=5.0, help="seconds the hold has to take memory back (default %(default)s)")
    args = p.parse_args()
    visible = os.environ.get("CUDA_VISIBLE_DEVICES", "")
    if not visible.strip() or "," in visible:
        print("FAILED: set CUDA_VISIBLE_DEVICES to one GPU (its number or UUID)")
        return 1
    import torch

    if not torch.cuda.is_available():
        print("FAILED: PyTorch has no CUDA here")
        return 1
    found = gpus.query()
    gpu = found[0] if found else gpus.Gpu(-1, 0, "unknown (no nvidia-smi)", 0, torch.cuda.mem_get_info(0)[1] // MIB)
    failures: list[str] = []

    def check(ok: bool, line: str) -> None:
        print(("ok      " if ok else "FAILED  ") + line)
        if not ok:
            failures.append(line)

    torch.cuda.init()
    before = torch.cuda.mem_get_info(0)[0] // MIB
    hold = gpuhold.Hold(gpu, gpuhold.TorchMemory(), leave_mib=args.leave)
    gpuhold.install(hold)
    hold.grow()
    after = torch.cuda.mem_get_info(0)[0] // MIB
    print(f"GPU {gpu.index} ({gpu.uuid}): {before} MiB free before the hold, {after} after; it holds {hold.held_mib} MiB")
    check(args.leave <= after < args.leave + gpuhold.CHUNKS_MIB[-1] + 64,
          f"the hold took the free memory down to {after} MiB, about the {args.leave} it leaves")
    other = subprocess.run([sys.executable, "-c", CHILD, str(after + 1024)], capture_output=True, text=True, timeout=300)
    check(other.returncode == 1 and "ran out of memory" in other.stdout,
          f"another program that asked for {after + 1024} MiB of the GPU ran out of memory" +
          ("" if other.returncode == 1 else f" (status {other.returncode}: {(other.stdout.strip() or other.stderr.strip())[-200:]})"))
    hold.start()
    sampler = Sampler(torch, hold)
    try:
        # 2. A model in this process.
        sizes = [1536, 700, 300, 300, 64, 8, 1]
        while sum(sizes) < args.here:
            sizes += [1200, 300, 2]
        retries = torch.cuda.memory_stats(0).get("num_alloc_retries", 0)
        tensors = []
        with hold.lend_here("the check's model", sum(sizes) + 64):
            first = len(sampler.rows)
            base = sampler.sample("model: lent its room")
            for mib in sizes:
                tensors.append(torch.empty(mib * MIB, dtype=torch.uint8, device="cuda:0"))
                sampler.sample(f"model: a tensor of {mib} MiB")
            highest = max(free for _, free, _, _, _ in sampler.rows[first:])
            retried = torch.cuda.memory_stats(0).get("num_alloc_retries", 0) - retries
            # (A few MiB either way are the driver's own; giving the cache back would be hundreds.)
            check(highest <= base + 32 and retried == 0,
                  f"a model of {sum(sizes)} MiB in this process: the driver had at most {highest} MiB free meanwhile, "
                  f"{base} as it began; PyTorch retried {retried} allocations, giving its cache back for them")
            del tensors
        gpuhold.empty_cache()
        back = time.monotonic()
        while time.monotonic() - back < args.within and torch.cuda.mem_get_info(0)[0] // MIB > after + 64:
            time.sleep(0.1)
        check(torch.cuda.mem_get_info(0)[0] // MIB <= after + 64, "the model let go of, the hold took its memory back")

        # 3. A program of the server's own.
        with hold.lend_out("the check's child", args.child):
            first = len(sampler.rows)
            lent = sampler.sample("child: lent, about to start")
            check(lent >= args.child + args.leave, f"lent the child {lent} MiB free (it needs {args.child} and {args.leave} more)")
            child = subprocess.run([sys.executable, "-c", CHILD, str(args.child)], capture_output=True, text=True, timeout=300)
            sampler.sample(f"child: ended with status {child.returncode}")
            check(child.returncode == 0 and "took" in child.stdout,
                  f"the child took {args.child} MiB" + ("" if child.returncode == 0 else f": {child.stderr.strip()[-300:]}"))
            during = [held for _, _, held, _, _ in sampler.rows[first:]]
            check(max(during) <= min(during), "the hold took nothing back while the child ran")
        ended = time.monotonic()
        while time.monotonic() - ended < args.within and torch.cuda.mem_get_info(0)[0] // MIB > after + 64:
            time.sleep(0.1)
        regrabbed = sampler.sample("child: ended, its room back")
        check(regrabbed <= after + 64, f"the hold took the child's room back within {args.within:.0f} s ({regrabbed} MiB free)")

        # 4. A program that needs more than its share.
        runs: list[tuple[int, int]] = []

        def larger() -> None:
            free = torch.cuda.mem_get_info(0)[0] // MIB
            want = free + 1024 if not runs else runs[0][1]
            sampler.sample(f"larger child: run {len(runs) + 1}, to take {want} MiB of {free} free")
            runs.append((free, want))
            child = subprocess.run([sys.executable, "-c", CHILD, str(want)], capture_output=True, text=True, timeout=300)
            if child.returncode != 0:
                raise RuntimeError(f"the check's child failed: {(child.stdout.strip() or child.stderr.strip())[-300:]}")

        held = hold.held_mib
        try:
            gpuhold.run_out("cuda", 0, "the check's larger child", 1000, larger)
            ended = "well"
        except RuntimeError as e:
            ended = str(e)
        check(len(runs) == 2 and ended == "well" and runs[1][0] >= runs[1][1],
              f"a child that wanted {runs[0][1]} MiB with {runs[0][0]} free ran out of memory, and was run once more with all the "
              f"hold had ({runs[-1][0]} MiB free): it ended {ended}")
        ended_at = time.monotonic()
        while time.monotonic() - ended_at < args.within and hold.held_mib < held:
            time.sleep(0.1)
        again = sampler.sample("larger child: ended, everything back")
        check(hold.held_mib >= held and again <= after + 64, f"the hold took everything back after ({hold.held_mib} MiB held, {again} free)")

        # 5. A program beside a model in this process.
        def cached() -> int:
            return (torch.cuda.memory_reserved(0) - torch.cuda.memory_allocated(0)) // MIB

        with hold.lend_here("the check's model", args.here + 64):
            tensors = [torch.empty(mib * MIB, dtype=torch.uint8, device="cuda:0") for mib in (700, 300)]
            spare = cached()
            sampler.sample(f"model beside a child: loaded, {spare} MiB of its room spare")
            with hold.lend_out("the check's child", args.child):
                lent = sampler.sample("model beside a child: the child lent its room")
                kept = cached()
                child = subprocess.run([sys.executable, "-c", CHILD, str(args.child)], capture_output=True, text=True, timeout=300)
                check(child.returncode == 0 and lent >= args.child + args.leave and kept >= spare - gpuhold.CHUNKS_MIB[-1],
                      f"beside a model here with {spare} MiB of its room spare, the child was lent {lent} MiB free and took "
                      f"{args.child}; the model then had {kept} MiB spare in PyTorch's cache")
            del tensors
        gpuhold.empty_cache()
        ended_at = time.monotonic()
        while time.monotonic() - ended_at < args.within and torch.cuda.mem_get_info(0)[0] // MIB > after + 64:
            time.sleep(0.1)
        last = sampler.sample("model beside a child: both gone")
        check(last <= after + 64 and not hold.lent(), f"both gone, the hold took it all back ({hold.held_mib} MiB held, {last} free)")

        # 6. Threads' first matrix products while a model has room.
        def product() -> None:
            ones = torch.ones(64, 64, device="cuda:0")
            (ones @ ones).sum().item()
            both.wait(30)

        both = threading.Barrier(2)
        with hold.lend_here("the check's model", args.here + 64):
            threads = [threading.Thread(target=product) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        gpuhold.empty_cache()
        ended_at = time.monotonic()
        while time.monotonic() - ended_at < args.within and torch.cuda.mem_get_info(0)[0] // MIB > after + 64:
            time.sleep(0.1)
        sizes = {mib * MIB for mib in gpuhold.CHUNKS_MIB}
        pinned = [seg["total_size"] // MIB for seg in torch.cuda.memory_snapshot()
                  if seg["total_size"] >= gpuhold.CHUNKS_MIB[-1] * MIB
                  and any(b["state"] == "active_allocated" and b["size"] not in sizes for b in seg["blocks"])]
        check(not pinned and hold.held_mib >= held,
              f"two threads' first matrix products while a model had room left nothing of PyTorch's in the model's blocks "
              f"({hold.held_mib} MiB held; blocks the driver can't have back, in MiB: {pinned})")
        with hold.lend_out("the check's child", held - 1024):
            most = sampler.sample("a program given nearly all the hold has")
            check(most >= held - 1024 + args.leave, f"a program that needs {held - 1024} MiB is then given it ({most} MiB free)")
        ended_at = time.monotonic()
        while time.monotonic() - ended_at < args.within and hold.held_mib < held:
            time.sleep(0.1)

        # 7. Two programs given room at once.
        with hold.lend_out("the check's first child", args.child):
            one = sampler.sample("two children: the first lent its room")
            with hold.lend_out("the check's second child", args.child):
                two = sampler.sample("two children: the second lent its room, the first not started")
                children = [subprocess.Popen([sys.executable, "-c", CHILD, str(args.child)], stdout=subprocess.PIPE,
                                             stderr=subprocess.PIPE, text=True) for _ in range(2)]
                said = [child.communicate(timeout=300) for child in children]
                check(two >= 2 * (args.child + args.leave) and all(child.returncode == 0 for child in children),
                      f"two children given room at once: {one} MiB free for the first, {two} with the second's on top (each needs "
                      f"{args.child} and {args.leave} more); they ended with status {[child.returncode for child in children]}" +
                      "".join(f": {(out.strip() or err.strip())[-200:]}" for child, (out, err) in zip(children, said) if child.returncode))
        ended_at = time.monotonic()
        while time.monotonic() - ended_at < args.within and hold.held_mib < held:
            time.sleep(0.1)
        both_gone = sampler.sample("two children: both ended")
        check(hold.held_mib >= held and both_gone <= after + 64 and not hold.lent(),
              f"both ended, the hold took it all back ({hold.held_mib} MiB held, {both_gone} free)")
    finally:
        sampler.stop()
        gpuhold.stop()
    print()
    print(sampler.table())
    print()
    if failures:
        print(f"FAILED: {failures[0]}" + (f" (and {len(failures) - 1} more)" if len(failures) > 1 else ""))
        return 1
    print("All good")
    return 0


if __name__ == "__main__":
    sys.exit(main())
