"""The summary model: Google's Gemma 4 26B, run by llama.cpp on this computer.

For the phone, which decides what to summarize, writes the prompts and reads the replies. When it's
paired with this computer and can reach it, it sends those prompts here instead of running its own
much smaller model, and gets the replies back. And for the desktop's own recap of a session
(recap.py), whose replies are held to a JSON schema. llama.cpp's server runs them as a child process
on a local port: started by the first request and stopped after a while without one, to give the GPU
memory back. Each time it starts, it goes on the GPU with the most free memory that has room for
all of it (gpus.py), and it is all on that GPU or it doesn't start. Where the server is set to wait
for room (gpus.WAIT_FOR_ROOM), it is never started on a GPU without: a recap is put off until one
has room, and a reply for the phone is refused after a little while (NoRoom). On a GPU the server
keeps for itself (gpuhold.py), it is given its room from what the server holds as it starts, and
the hold takes it back once it has stopped.

Turned on from Settings, which downloads llama.cpp (its CUDA 12.8 build, 171 MB) and the model
(Google's quantization-aware 4-bit build, 14.4 GB) into desktop/.cache/summaries. The CUDA libraries
come from the PyTorch install that the speech models already use.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import json
import logging
import os
import platform
import queue
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, TypeVar

from . import gpuhold, gpus

log = logging.getLogger(__name__)

T = TypeVar("T")


@dataclass(frozen=True)
class Download:
    url: str
    size: int
    sha256: str
    name: str  # its file name in the summaries folder


LLAMA_BUILD = "b11364"
LLAMA = Download(
    f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_BUILD}/llama-{LLAMA_BUILD}-bin-ubuntu-cuda-12.8-x64.tar.gz",
    171_329_376,
    "0b815d920e70390fa97454df6406f10654a04c6e8209e723f9decb558e123831",
    f"llama-{LLAMA_BUILD}.tar.gz",
)
MODEL = Download(
    "https://huggingface.co/google/gemma-4-26B-A4B-it-qat-q4_0-gguf/resolve/d1c082be9cf3c8a514acf63b8761f4b41935842e/gemma-4-26B_q4_0-it.gguf",
    14_439_363_584,
    "3eca3b8f6d7baf218a7dd6bba5fb59a56ee25fe2d567b6f5f589b4f697eca51d",
    "gemma-4-26B_q4_0-it.gguf",
)
#: What the phone records as having written a summary (it adds "@desktop").
MODEL_ID = "gemma-4-26b-a4b"
MODEL_NAME = "Gemma 4 26B"

#: Long enough for a meeting of an hour and a half to be read at once (recap.py; the phone's
#: longest prompt, a session's chapter summaries, is a quarter of this). The model's own limit
#: is far higher, and its memory grows little with this: 14,610 MiB on the GPU at 8,192 tokens,
#: 15,114 MiB at 32,768 and 15,786 MiB at 65,536 (measured on an RTX A5000).
CONTEXT = 32768
#: About what the model takes of the GPU's memory with that context, in MiB (from those figures).
NEEDS_MIB = round(14_450 + 0.0205 * CONTEXT)
#: With all of it on the GPU the model writes about a hundred tokens a second. Where a part of it
#: doesn't fit there, llama.cpp left to itself keeps the rest on the CPU, and it writes half a token
#: a second (and reads four). It is told to be all on the GPU or not start (_launch_llama); slower
#: than this all the same, a recap is refused, not waited for.
MIN_SPEED = 5.0
#: Stop the server after this long without a request.
IDLE_S = 300.0
#: Loading 14 GB from disk onto the GPU; the first time can be slow.
START_TIMEOUT_S = 300.0
MAX_PROMPT_CHARS = 60_000
MAX_TOKENS = 2048

#: Starts a server for [model] on [port], its output going to [log]. Tests swap in a stand-in.
Launcher = Callable[[Path, int, Path], subprocess.Popen]


class Cancelled(Exception):
    pass


def _never() -> bool:
    return False


class CutShort(RuntimeError):
    """A reply that was to be JSON ran out of tokens before it was whole."""


class TooSlow(RuntimeError):
    """The model writes too slowly to be of use: it isn't all on the GPU."""


class NoRoom(RuntimeError):
    """The model can't be started away from the GPU it is to keep off (``Summaries.start``'s
    ``beside``) just now: no other GPU has room for it, or which GPU is which can't be told. Or,
    where the server waits for room, no GPU has room for it, and what asked couldn't wait for one
    (a reply for the phone)."""


def gpu_free_mib() -> int | None:
    """The most memory free on one GPU this may use (the model goes on one), as nvidia-smi has
    it; None if it can't say."""
    return max((gpu.free_mib for gpu in gpuhold.reading(gpus.query)() or []), default=None)


def fetch(
    item: Download, dest: Path, cancelled: Callable[[], bool], on_bytes: Callable[[int], None], workers: int = 16, chunk: int = 32 << 20
) -> None:
    """Downloads [item] to [dest] in parallel byte ranges (some connections are throttled one by
    one), resuming what an earlier try got, and checks its SHA-256."""
    count = (item.size + chunk - 1) // chunk
    part = dest.with_name(dest.name + ".part")
    done_list = dest.with_name(dest.name + ".chunks")
    done = {int(x) for x in done_list.read_text().split()} if done_list.exists() and part.exists() else set()
    if not part.exists() or part.stat().st_size != item.size:
        done = set()
        with open(part, "wb") as f:
            f.truncate(item.size)
    on_bytes(sum(min(item.size, (i + 1) * chunk) - i * chunk for i in done))
    lock = threading.Lock()
    resolved: list = [None, 0.0]

    def url() -> str:
        # Hugging Face and GitHub redirect to signed addresses that expire; look again every 20 minutes.
        with lock:
            if resolved[0] is None or time.monotonic() - resolved[1] > 1200:
                req = urllib.request.Request(item.url, method="HEAD", headers={"User-Agent": "AudioCool-Desktop"})
                resolved[0] = urllib.request.urlopen(req, timeout=60).geturl()
                resolved[1] = time.monotonic()
            return resolved[0]

    todo: queue.Queue[int] = queue.Queue()
    for i in range(count):
        if i not in done:
            todo.put(i)
    errors: list[Exception] = []

    def work() -> None:
        while not cancelled() and not errors:
            try:
                i = todo.get_nowait()
            except queue.Empty:
                return
            start, end = i * chunk, min(item.size, (i + 1) * chunk) - 1
            for attempt in range(12):
                if cancelled():
                    return
                got = 0
                try:
                    req = urllib.request.Request(url(), headers={"Range": f"bytes={start}-{end}", "User-Agent": "AudioCool-Desktop"})
                    with urllib.request.urlopen(req, timeout=60) as r, open(part, "r+b") as f:
                        if r.status != 206:
                            raise OSError(f"the server ignored the byte range (HTTP {r.status})")
                        f.seek(start)
                        while not cancelled():
                            b = r.read(1 << 20)
                            if not b:
                                break
                            f.write(b)
                            got += len(b)
                            on_bytes(len(b))
                    if got == end - start + 1:
                        with lock:
                            with open(done_list, "a") as d:
                                d.write(f"{i}\n")
                        break
                    if cancelled():
                        return
                    raise OSError("the connection closed early")
                except Exception as e:  # noqa: BLE001 - retried, then reported
                    on_bytes(-got)
                    if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 410):
                        with lock:
                            resolved[0] = None  # the signed address expired
                    if attempt == 11:
                        errors.append(e)
                        return
                    time.sleep(min(30.0, 2.0**attempt))

    threads = [threading.Thread(target=work, daemon=True) for _ in range(min(workers, max(1, todo.qsize())))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if cancelled():
        raise Cancelled()
    if errors:
        raise errors[0]
    if sha256(part) != item.sha256:
        part.unlink(missing_ok=True)
        done_list.unlink(missing_ok=True)
        raise OSError(f"{item.name} was damaged on the way; try again")
    part.replace(dest)
    done_list.unlink(missing_ok=True)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(8 << 20):
            h.update(b)
    return h.hexdigest()


def cuda_libraries() -> list[str]:
    """Where PyTorch's CUDA runtime and cuBLAS are, which llama.cpp's CUDA build needs."""
    spec = importlib.util.find_spec("nvidia")
    if spec is None or not spec.submodule_search_locations:
        return []
    dirs = []
    for base in spec.submodule_search_locations:
        for sub in ("cuda_runtime/lib", "cublas/lib"):
            if (Path(base) / sub).is_dir():
                dirs.append(str(Path(base) / sub))
    return dirs


#: On Linux llama-server is started by a Python of its own, which asks the kernel to end it when
#: the thread that started it ends (with the whole app, however that goes), so that it can't keep
#: its GPU memory, and then becomes llama-server, which keeps that wish. Its arguments: the app's
#: process id, then llama-server's command line.
#:
#: Not a ``preexec_fn`` of the app's: that runs Python in the app's forked copy before it becomes
#: llama-server, and by then the app has dozens of threads (the web server's, PyTorch's, CUDA's).
#: The copy can wait for ever on a lock that one of them held at the moment of the fork, and the
#: job that asked for the model waits with it; this happened. Without a ``preexec_fn`` nothing
#: runs in the copy before it starts this.
_DIE_WITH_PARENT = """\
import ctypes, os, signal, sys
ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
if os.getppid() != int(sys.argv[1]):
    sys.exit("the app ended before llama-server started")
os.execv(sys.argv[2], sys.argv[2:])
"""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Summaries:
    """The model's files, its server, and the replies; thread-safe."""

    def __init__(self, root: Path, launcher: Launcher | None = None, idle_s: float = IDLE_S,
                 nvidia_smi: Callable[[], list[gpus.Gpu] | None] | None = None, wait_for_room: bool | None = None):
        """``launcher`` and ``nvidia_smi`` (what each GPU has free: ``gpus.query``) stand in for
        llama-server and the hardware in tests. Given ``launcher`` and not ``nvidia_smi``, no GPU
        is chosen: the server sees the GPUs this process does. ``wait_for_room`` is the server's
        setting (gpus.WAIT_FOR_ROOM, which is read where it isn't given). Where the server holds
        a GPU, what nvidia-smi says is read with what the hold has counted as free there
        (gpuhold.reading)."""
        self.root = Path(root)
        self.idle_s = idle_s
        self._launcher = launcher or self._launch_llama
        self._nvidia_smi = nvidia_smi or (gpus.query if launcher is None else lambda: None)
        #: Whether the model is never started on a GPU that hasn't room for it: a start looks for a
        #: GPU with room instead, once a try (``_choose``), with nothing held between the tries.
        self.wait_for_room = gpus.waits_for_room() if wait_for_room is None else wait_for_room
        #: The GPU the server was last started on: the one with the most free memory that had room
        #: for the model then; None where none was chosen.
        self.gpu: gpus.Gpu | None = None
        # The server listens on this computer only, but so can anybody else who is logged in to it:
        # it answers nobody who doesn't have this key, made for each run.
        self._key = secrets.token_hex(16)
        self._lock = threading.Lock()  # one reply at a time, and the server's start and stop
        self._state_lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        #: The room the server's hold gave the running server, on a GPU it holds (gpuhold.lend_out).
        self._lend: gpuhold.Lend | None = None
        self._port = 0
        self._busy = False
        self._last_used = 0.0
        self._downloading: threading.Thread | None = None
        self._cancel = threading.Event()
        self._got = 0
        self._error: str | None = None
        self._stopper: threading.Thread | None = None
        self._closed = threading.Event()
        #: Whether the server may keep what it worked out of one prompt for the next that begins
        #: the same (llama-server's prompt cache, on unless a request says otherwise). On a server
        #: people sign in to it doesn't (spaces.Spaces): a reply that came back faster because its
        #: prompt began as the one before would tell whoever asked how somebody else's began.
        self.keep_prompts = True
        self.last_seconds: float | None = None
        #: How many tokens a second the model wrote when it was last measured (as it starts, and with each reply).
        self.speed: float | None = None
        # Servers are started from one long-lived thread: a child set to end with its parent ends with
        # the thread that started it, and request threads come and go.
        self._launches: queue.Queue = queue.Queue()
        threading.Thread(target=self._launch_loop, name="summaries-launcher", daemon=True).start()

    def _launch_loop(self) -> None:
        while True:
            launch, done = self._launches.get()
            try:
                done.put(launch())
            except BaseException as e:  # noqa: BLE001 - handed to the caller
                done.put(e)

    def _launch(self, port: int, logfile: Path) -> subprocess.Popen:
        done: queue.Queue = queue.Queue()
        self._launches.put((lambda: self._launcher(self.model_path, port, logfile), done))
        result = done.get()
        if isinstance(result, BaseException):
            raise result
        return result

    # ---- Files ----

    @property
    def model_path(self) -> Path:
        return self.root / MODEL.name

    @property
    def server_path(self) -> Path:
        return self.root / f"llama-{LLAMA_BUILD}" / "llama-server"

    @staticmethod
    def supported() -> bool:
        return platform.system() == "Linux" and platform.machine() in ("x86_64", "AMD64")

    @property
    def ready(self) -> bool:
        return self.server_path.is_file() and self.model_path.is_file() and self.model_path.stat().st_size == MODEL.size

    def status(self) -> dict:
        with self._state_lock:
            downloading = self._downloading is not None and self._downloading.is_alive()
            total = LLAMA.size + MODEL.size
            if not self.supported():
                state = "unsupported"
            elif downloading:
                state = "downloading"
            elif self.ready:
                state = "ready"
            elif self._error:
                state = "error"
            else:
                state = "missing"
            return {
                "state": state,
                "progress": min(1.0, self._got / total) if downloading else (1.0 if state == "ready" else 0.0),
                "error": self._error if state == "error" else None,
                "model": MODEL_NAME,
                "id": MODEL_ID,
                "downloadBytes": total,
                "running": self._proc is not None and self._proc.poll() is None,
                "lastSeconds": self.last_seconds,
                "tokensPerSecond": self.speed,
            }

    def download(self) -> None:
        """Fetches whatever's missing, in the background; status() follows it."""
        with self._state_lock:
            if (self._downloading and self._downloading.is_alive()) or self.ready or not self.supported():
                return
            self._cancel.clear()
            self._error = None
            self._got = 0
            self._downloading = threading.Thread(target=self._download, name="summaries-download", daemon=True)
            self._downloading.start()

    def cancel(self) -> None:
        self._cancel.set()

    def _count(self, n: int) -> None:
        with self._state_lock:
            self._got += n

    def _download(self) -> None:
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            if not self.server_path.is_file():
                archive = self.root / LLAMA.name
                if not archive.is_file():
                    fetch(LLAMA, archive, self._cancel.is_set, self._count, workers=8)
                else:
                    self._count(LLAMA.size)
                with tarfile.open(archive) as tar:
                    tar.extractall(self.root, filter="data")
                archive.unlink(missing_ok=True)
                if not self.server_path.is_file():
                    raise OSError("llama.cpp's archive didn't have llama-server in it")
            else:
                self._count(LLAMA.size)
            if not self.model_path.is_file():
                log.info("Downloading %s (%.1f GB)…", MODEL_NAME, MODEL.size / 1e9)
                fetch(MODEL, self.model_path, self._cancel.is_set, self._count, workers=32)
            log.info("%s is ready for the phone's summaries", MODEL_NAME)
        except Cancelled:
            log.info("Stopped downloading %s", MODEL_NAME)
        except Exception as e:  # noqa: BLE001 - shown in Settings
            log.warning("Couldn't download %s: %s", MODEL_NAME, e)
            with self._state_lock:
                self._error = str(e).splitlines()[0][:200] or e.__class__.__name__

    def delete(self) -> None:
        self.cancel()
        if self._downloading:
            self._downloading.join(timeout=30)
        with self._lock:
            self._stop()
        shutil.rmtree(self.root, ignore_errors=True)
        with self._state_lock:
            self._error = None

    # ---- The server ----

    @property
    def _nvidia_smi(self) -> Callable[[], list[gpus.Gpu] | None]:
        """What each GPU has free, with what the server's hold has counted as free on its GPU."""
        return gpuhold.reading(self._read_gpus)

    @_nvidia_smi.setter
    def _nvidia_smi(self, read: Callable[[], list[gpus.Gpu] | None]) -> None:
        self._read_gpus = read

    def _end_lend(self) -> None:
        """The hold takes back the room it gave the server, once that has stopped."""
        lend, self._lend = self._lend, None
        if lend is not None:
            lend.end()

    def _launch_llama(self, model: Path, port: int, logfile: Path) -> subprocess.Popen:
        env = dict(os.environ)
        env["LD_LIBRARY_PATH"] = os.pathsep.join([str(self.server_path.parent), *cuda_libraries(), env.get("LD_LIBRARY_PATH", "")]).rstrip(os.pathsep)
        env["LLAMA_API_KEY"] = self._key  # in its environment, not on its command line, which others can read
        # On the GPU chosen for it (_ensure_running), and it sees no other.
        env.update(gpus.environment(self.gpu.cuda if self.gpu else None))
        cmd = [
            str(self.server_path), "-m", str(model), "--host", "127.0.0.1", "--port", str(port),
            "-c", str(CONTEXT), "-np", "1", "--jinja", "--reasoning", "off", "--no-webui",
            # All of the model on the GPU, or it doesn't start. Left to itself, llama.cpp fits the
            # model to the memory the GPU has free as it starts by keeping a part of it on the CPU,
            # which its log mentions only in passing, and the model then writes far too slowly.
            "--fit", "off", "-ngl", "all",
            # As the phone's model is set: a summary should say what's there, the same way each time.
            "--temp", "0.3", "--top-k", "40", "--top-p", "0.95", "--seed", "1",
        ]  # fmt: skip
        if platform.system() == "Linux":
            cmd = [sys.executable, "-I", "-S", "-c", _DIE_WITH_PARENT, str(os.getpid()), *cmd]
        out = open(logfile, "ab")
        try:
            return subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env, start_new_session=True)
        finally:
            out.close()

    def _get(self, path: str, timeout: float = 5.0) -> tuple[int, dict]:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self._port}{path}", timeout=timeout) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, {}

    @property
    def _pid_file(self) -> Path:
        return self.root / "llama-server.pid"

    def _stop_stale(self) -> None:
        """Stops a server left running by an earlier run that didn't get to (killed, say): it would
        still hold its GPU memory."""
        try:
            pid = int(self._pid_file.read_text())
            cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
        except (OSError, ValueError):
            return
        if str(self.model_path).encode() in cmdline:
            log.info("Stopping a summary server left from before (pid %d)", pid)
            os.kill(pid, signal.SIGTERM)
            for _ in range(50):
                if not Path(f"/proc/{pid}").exists():
                    break
                time.sleep(0.1)
        self._pid_file.unlink(missing_ok=True)

    def _away_from(self, beside: tuple[str, int | None] | list[tuple[str, int | None]]) -> gpus.Gpu | None:
        """The GPU to start on that isn't the one an engine in use is on (``beside``: its device
        and GPU, or a list of those of several), with room for the model; None to start as usual
        (none of them is on a GPU). Raises NoRoom where there is none, or the GPUs can't be told
        apart, or the model is running already on such a GPU (or on one that can't be told from
        it)."""
        away = [gpu for device, gpu in ([beside] if isinstance(beside, tuple) else beside) if device == "cuda"]
        if not away:
            return None
        running = self._proc is not None and self._proc.poll() is None
        if running:
            if None in away or self.gpu is None or self.gpu.cuda in away:
                raise NoRoom(f"{MODEL_NAME} is running on the GPU it is to keep off")
            return self.gpu
        found = self._nvidia_smi()
        if None in away or not found:
            raise NoRoom(f"{MODEL_NAME} can't be kept off the GPU in use: which GPU is which can't be told")
        chosen = gpus.best([g for g in found if g.cuda not in away], NEEDS_MIB)
        if chosen is None:
            raise NoRoom(f"No other GPU has the {NEEDS_MIB / 1024:.1f} GB {MODEL_NAME} needs just now")
        return chosen

    def _choose(self, cancelled: Callable[[], bool], room: gpus.RoomWait | None) -> gpus.Gpu | None:
        """The GPU to start on: the one with the most free memory that has room for the model.
        Where none has, it waits a little for one to have it (the memory of a model that has just
        been stopped, say), and then takes the GPU with the most, where it won't start if there's
        no room after all. Where the server waits for room (``wait_for_room``), it never takes one
        without: one look (``room``'s, gpus.RoomWait), and gpus.NoRoomYet where none has room now."""
        if self.wait_for_room:
            return (room or gpus.RoomWait(MODEL_NAME, NEEDS_MIB)).look(self._nvidia_smi)
        return gpus.choose(self._nvidia_smi, NEEDS_MIB, cancelled=cancelled)

    def _until_room(self, attempt: Callable[[gpus.RoomWait], T], cancelled: Callable[[], bool]) -> T:
        """Where the server waits for room: ``attempt`` with a gpus.RoomWait of its own, tried
        again while no GPU has room (gpus.until_room), for WAIT_S, with the lock let go of between
        the tries; then NoRoom (for the phone: try again shortly)."""
        wait = gpus.RoomWait(MODEL_NAME, NEEDS_MIB)
        try:
            return gpus.until_room(lambda: attempt(wait), wait, cancelled)
        except gpus.Cancelled:
            raise Cancelled() from None
        except gpus.NoRoom as e:
            raise NoRoom(str(e)) from None

    def _ensure_running(self, cancelled: Callable[[], bool] = _never, gpu: gpus.Gpu | None = None,
                        room: gpus.RoomWait | None = None) -> None:
        """Starts the server if it isn't running, on the GPU chosen for it (``gpu``, where that
        has been chosen already, else ``_choose``'s), and waits until it answers. A cancel
        meanwhile stops it again and raises Cancelled."""
        if self._proc is not None and self._proc.poll() is None:
            return
        self._stop()
        self.root.mkdir(parents=True, exist_ok=True)
        self._stop_stale()
        logfile = self.root / "llama-server.log"
        if logfile.exists() and logfile.stat().st_size > 5_000_000:
            logfile.unlink()
        self.gpu = gpu or self._choose(cancelled, room)
        if cancelled():
            raise Cancelled()
        self._port = free_port()
        log.info("Starting %s%s", MODEL_NAME, f" on GPU {self.gpu.index}, which has {self.gpu.free_mib / 1024:.1f} GB free" if self.gpu else "")
        started = time.monotonic()
        everything = False
        while True:
            before = logfile.stat().st_size if logfile.exists() else 0
            # On a GPU the server holds, the hold gives it its room first: until it has stopped, or
            # has ended by itself.
            self._lend = gpuhold.lend_out(self.gpu.cuda if self.gpu else None, MODEL_NAME, NEEDS_MIB, everything)
            try:
                self._proc = self._launch(self._port, logfile)
            except BaseException:
                self._end_lend()
                raise
            if self._lend is not None:
                self._lend.keep(lambda proc=self._proc: proc.poll() is None)
            self._pid_file.write_text(str(self._proc.pid))
            said = self._until_up(logfile, before, started, cancelled)
            if said is None:
                break
            # It ended as it started. Where it ran out of memory with its room from the hold and
            # the hold had more, once more with all of that: the hold is never what it fails for.
            again = not everything and self._lend is not None and self._lend.left_mib > 0 and gpuhold.short_of_memory(said)
            self._proc = None
            self._end_lend()
            if not again:
                raise RuntimeError(self._wont_start(said))
            log.warning("%s ran out of memory as it loaded, with the %.1f GB it was given of the GPU this server holds: once more, "
                        "with all it holds there", MODEL_NAME, NEEDS_MIB / 1024)
            everything = True
        log.info("%s is up (%.1f s)", MODEL_NAME, time.monotonic() - started)
        self.speed = self._measure()
        if self.speed is not None and self.speed < MIN_SPEED:
            log.warning("%s writes %.1f tokens a second: it isn't all on the GPU", MODEL_NAME, self.speed)
        if self._stopper is None or not self._stopper.is_alive():
            self._stopper = threading.Thread(target=self._stop_when_idle, name="summaries-idle", daemon=True)
            self._stopper.start()

    def _until_up(self, logfile: Path, before: int, started: float, cancelled: Callable[[], bool]) -> str | None:
        """Waits until the server that was just started answers (None), or has ended: then what it
        wrote to its log meanwhile. A cancel stops it (Cancelled), as does taking too long."""
        while True:
            if self._proc.poll() is not None:
                return logfile.read_bytes()[before:].decode(errors="replace") if logfile.exists() else ""
            if cancelled():
                self._stop()
                raise Cancelled()
            try:
                status, _ = self._get("/health", timeout=2)
                if status == 200:
                    return None
            except OSError:
                pass  # not listening yet
            if time.monotonic() - started > START_TIMEOUT_S:
                self._stop()
                raise RuntimeError(f"{MODEL_NAME} took too long to start")
            time.sleep(0.25)

    def _wont_start(self, said: str) -> str:
        """Why the server ended as it started, from what it wrote then: that the GPU hadn't room for
        the model, where it ran out of memory, else its last line."""
        lines = [line.strip() for line in said.splitlines() if line.strip()]
        if any(words in line for line in lines for words in ("out of memory", "failed to allocate", "unable to allocate")):
            had = f", and GPU {self.gpu.index} had {self.gpu.free_mib / 1024:.1f} GB free as it started" if self.gpu else ""
            return (f"{MODEL_NAME} wouldn't start: the GPU ran out of memory as it loaded. It needs about {NEEDS_MIB / 1024:.1f} GB "
                    f"of a GPU's memory{had}. Ask again when a GPU has that free.")
        return f"{MODEL_NAME} wouldn't start" + (f": {lines[-1]}" if lines else "")

    def _stop(self) -> None:
        proc, self._proc = self._proc, None
        try:
            if proc is None or proc.poll() is not None:
                return
            self._pid_file.unlink(missing_ok=True)
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
            log.info("Stopped %s", MODEL_NAME)
        finally:
            self._end_lend()

    def _stop_when_idle(self) -> None:
        while not self._closed.wait(min(15.0, self.idle_s / 4)):
            if self._proc is None:
                return
            if not self._busy and time.monotonic() - self._last_used > self.idle_s and self._lock.acquire(blocking=False):
                try:
                    self._stop()
                finally:
                    self._lock.release()
                return

    def _measure(self) -> float | None:
        """How many tokens a second the model writes, from a few words asked of it as it starts;
        None if the server doesn't say."""
        body = json.dumps({"prompt": "One, two, three,", "n_predict": 6, "temperature": 0, "cache_prompt": False}).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self._port}/completion", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return _speed(json.loads(r.read()))
        except (OSError, ValueError):
            return None

    def _refuse_if_slow(self) -> None:
        """Stops a server that writes too slowly to be of use, giving back what it took of the
        GPU, and says why: called with the lock held."""
        if self.speed is None or self.speed >= MIN_SPEED:
            return
        speed = self.speed
        self._stop()
        free = gpu_free_mib()
        room = (f" It needs {NEEDS_MIB / 1024:.1f} GB of a GPU's memory, and no GPU has that free (the most is {free / 1024:.1f} GB): ask again when one has."
                if free is not None and free < NEEDS_MIB else " It doesn't seem to be running on the GPU.")
        raise TooSlow(f"{MODEL_NAME} is writing {speed:.1f} tokens a second, far too slow to be of use: with all of it on the GPU it writes about a hundred.{room}")

    def start(self, fast: bool = False, cancelled: Callable[[], bool] = _never,
              beside: tuple[str, int | None] | list[tuple[str, int | None]] | None = None, room: gpus.RoomWait | None = None) -> None:
        """Starts the model's server if it isn't running, which takes a while. With [fast], a
        model that then writes too slowly to be of use (it isn't all on the GPU) is stopped
        again, and TooSlow says so. Once [cancelled] says so the server is stopped and
        Cancelled raised, without waiting for it to be up. [beside] is an engine in use that
        the model is to keep off, as (device, GPU), or a list of those: a recording's live text,
        on a server people sign in to; a recording the hybrid engine is transcribing
        (gpus.holding). It then starts on another GPU with room, or NoRoom says it can't now.
        Where the server waits for room, with [room] (gpus.RoomWait) this looks once for a GPU
        with room for it, and gpus.NoRoomYet says when to look again (a recap is put off
        meanwhile, App); without, it looks again for WAIT_S, and NoRoom then."""
        if not self.ready:
            raise RuntimeError(f"{MODEL_NAME} isn't downloaded")
        if self.wait_for_room and room is None:
            return self._until_room(lambda wait: self.start(fast, cancelled, beside, wait), cancelled)
        with self._lock:
            self._busy = True
            try:
                self._ensure_running(cancelled, self._away_from(beside) if beside is not None else None, room)
                if fast:
                    self._refuse_if_slow()
            finally:
                self._busy = False
                self._last_used = time.monotonic()

    def release(self) -> None:
        """Gives the GPU memory back now, unless a reply is being written."""
        if self._lock.acquire(blocking=False):
            try:
                self._stop()
            finally:
                self._lock.release()

    def close(self) -> None:
        self._closed.set()
        self.cancel()
        if self._lock.acquire(timeout=2):
            try:
                self._stop()
            finally:
                self._lock.release()
        elif self._proc is not None:
            # Mid-reply: don't wait for it to finish.
            self._proc.terminate()
            self._pid_file.unlink(missing_ok=True)

    # ---- Replies ----

    def reply(self, prompt: str, max_tokens: int, beside: tuple[str, int | None] | list[tuple[str, int | None]] | None = None) -> str:
        """What the model says to [prompt] (as the phone's model would be asked it), in at most
        [max_tokens] tokens. Starts the server if it isn't running: away from [beside] where
        that is given, as ``start`` has it (NoRoom where it can't be now). Where the server
        waits for room, NoRoom also where no GPU has room for it within WAIT_S: a reply can't be
        cancelled, so it doesn't wait longer than that."""
        return self._complete(prompt, max_tokens, beside=beside)[0]

    def reply_json(self, prompt: str, max_tokens: int, schema: dict, temperature: float = 0.3, cancelled: Callable[[], bool] = _never,
                   room: gpus.RoomWait | None = None):
        """The model's reply to [prompt] as JSON of the shape [schema] (a JSON schema) describes.
        llama.cpp holds the model to that shape token by token, so what comes back always parses,
        unless [max_tokens] ended it first, or the prompt left it no room: that raises CutShort.
        A model too slow to be of use is not waited for: TooSlow (see start). Once [cancelled]
        says so, the reply isn't waited for either: Cancelled. A server that has to be started
        again for it looks for a GPU with room as ``start`` does, with [room]."""
        text, why = self._complete(prompt, max_tokens, schema, temperature, fast=True, cancelled=cancelled, room=room)
        if why == "length":
            raise CutShort(f"{MODEL_NAME}'s reply was longer than {max_tokens} tokens")
        try:
            return json.loads(text)
        except ValueError:
            raise CutShort(f"{MODEL_NAME}'s reply wasn't the JSON asked for") from None

    def _complete(self, prompt: str, max_tokens: int, schema: dict | None = None, temperature: float = 0.3, fast: bool = False,
                  cancelled: Callable[[], bool] = _never, beside: tuple[str, int | None] | list[tuple[str, int | None]] | None = None,
                  room: gpus.RoomWait | None = None) -> tuple[str, str | None]:
        """The model's reply and why it ended ("stop", or "length" when it ran out of tokens)."""
        if not self.ready:
            raise RuntimeError(f"{MODEL_NAME} isn't downloaded")
        if self.wait_for_room and room is None:
            return self._until_room(lambda wait: self._complete(prompt, max_tokens, schema, temperature, fast, cancelled, beside, wait),
                                    cancelled)
        with self._lock:
            self._busy = True
            try:
                self._ensure_running(cancelled, self._away_from(beside) if beside is not None else None, room)
                if fast:
                    self._refuse_if_slow()
                started = time.monotonic()
                asked = {
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": max_tokens,
                    "temperature": temperature, "top_k": 40, "top_p": 0.95, "seed": 1,
                    "stream": False,
                    **({} if self.keep_prompts else {"cache_prompt": False}),
                }  # fmt: skip
                if schema is not None:
                    asked["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": schema}}
                body = json.dumps(asked).encode()
                req = urllib.request.Request(
                    f"http://127.0.0.1:{self._port}/v1/chat/completions", data=body, method="POST",
                    headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"},
                )
                try:
                    with self._cancellable(cancelled), urllib.request.urlopen(req, timeout=900) as r:
                        answer = json.loads(r.read())
                except urllib.error.HTTPError as e:
                    detail = e.read().decode(errors="replace")[:300]
                    if e.code == 400 and "context" in detail:
                        raise CutShort(f"the prompt is too long for {MODEL_NAME}: {detail}") from None
                    raise RuntimeError(f"{MODEL_NAME} couldn't answer (HTTP {e.code}): {detail}") from None
                except OSError:
                    # The server may have died (out of memory, say): the next request starts it again.
                    self._stop()
                    raise
                self.last_seconds = round(time.monotonic() - started, 2)
                self.speed = _speed(answer) or self.speed
                choice = answer["choices"][0]
                return choice["message"].get("content") or "", choice.get("finish_reason")
            finally:
                self._busy = False
                self._last_used = time.monotonic()

    @contextlib.contextmanager
    def _cancellable(self, cancelled: Callable[[], bool]):
        """Around a reply: a cancel ends it now, and not once the model has written it, by
        stopping the server (the next request starts it again); the reply then raises Cancelled.
        Called with the lock held, the server running."""
        if cancelled is _never:
            yield
            return
        proc, done = self._proc, threading.Event()

        def watch() -> None:
            while not done.wait(0.25):
                if cancelled():
                    proc.terminate()
                    try:
                        proc.wait(5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    return

        watcher = threading.Thread(target=watch, name="summaries-cancel", daemon=True)
        watcher.start()
        try:
            yield
        except Exception:
            if not cancelled():
                raise
            self._stop()
            raise Cancelled() from None
        finally:
            done.set()
            watcher.join()


def _speed(answer: dict) -> float | None:
    """How many tokens a second the model wrote of a reply, as llama.cpp's server says with it;
    None if it doesn't, or the reply is too short to tell."""
    timings = answer.get("timings") if isinstance(answer, dict) else None
    speed, count = (timings.get("predicted_per_second"), timings.get("predicted_n")) if isinstance(timings, dict) else (None, None)
    if isinstance(speed, (int, float)) and not isinstance(speed, bool) and speed > 0 and isinstance(count, int) and count >= 4:
        return float(speed)
    return None
