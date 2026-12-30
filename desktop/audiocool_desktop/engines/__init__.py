"""The speech models on offer, and the one currently loaded.

Engines import torch/transformers only when first used, so the server starts quickly and the
tests can run with a fake engine.
"""

from __future__ import annotations

import logging
import math
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .. import gpuhold, gpus
from .base import Cancelled, Engine, Result, _never, is_gpu_failure  # noqa: F401  (re-exported)

log = logging.getLogger(__name__)


@dataclass
class ModelSpec:
    id: str
    name: str
    description: str
    #: "cuda": runs on the GPU when there is one (else on the CPU); "cpu": always on the CPU.
    device: str
    factory: Callable[[str], Engine]
    repos: tuple[str, ...] = field(default_factory=tuple)
    #: What to know before relying on this model's transcripts, where there is something to say:
    #: shown where the model is chosen and kept with every transcript it makes.
    limitations: tuple[str, ...] = field(default_factory=tuple)
    #: True for a model that can't run on the CPU: a GPU failure then ends the job, with its reason.
    gpu_only: bool = False
    #: True for a model that tells speakers apart by their voices. Besides transcribing with it,
    #: its speaker turns can be had by themselves, for another model's transcript.
    speakers: bool = False
    #: About the most it takes of a GPU's memory, in MiB: it goes on the GPU with the most free
    #: memory that has this much free (gpus.py).
    gpu_mib: int = 0
    #: For a model that tells speakers apart and finds their turns alone with less of the GPU than
    #: it needs to transcribe (the hybrid's diarizer, without its other two models): what that
    #: takes, in MiB, for a recording of so many seconds. A job that finds the turns alone looks
    #: for that much (App.find_speakers). None: gpu_mib.
    turns_gpu_mib: Callable[[float], int] | None = None


def share_threads(share: float) -> Callable[[], None]:
    """Has PyTorch's work on the calling thread use ``share`` of the threads it has now, and
    returns what puts that back. For a job that runs on the processor beside the live text,
    which keeps all of its own: with both models on all of the processor's threads, the live
    text fell further behind, and the job was no faster for it. PyTorch's number of threads is
    each thread's own, but a
    thread that hasn't used PyTorch yet takes the number set last, by whichever thread: so that
    is set back at once, from a thread of its own, and the live text's next thread has all of
    them. Nothing where PyTorch isn't loaded (no model that uses it is)."""
    torch = sys.modules.get("torch")
    if torch is None:
        return lambda: None
    before = torch.get_num_threads()
    torch.set_num_threads(max(1, int(before * share)))
    _set_threads_for_new(torch, before)
    log.info("A job beside the live text has %d of the processor's %d threads", torch.get_num_threads(), before)

    def back() -> None:
        torch.set_num_threads(before)

    return back


def _set_threads_for_new(torch, count: int) -> None:
    """Sets the number of threads that a thread that hasn't used PyTorch yet takes, and leaves
    the calling thread's as it is."""
    setter = threading.Thread(target=torch.set_num_threads, args=(count,), name="torch-threads", daemon=True)
    setter.start()
    setter.join()


def pandemonium_spec(python: str | Path, worker: str | Path | None = None) -> ModelSpec:
    """The optional speaker-by-speaker engine, run by ``python`` (its own environment's)."""
    from . import pandemonium

    return ModelSpec(
        id=pandemonium.MODEL_ID,
        name=pandemonium.MODEL_NAME,
        description=pandemonium.DESCRIPTION,
        device="cuda",
        factory=lambda dev: pandemonium.PandemoniumEngine(python, worker or pandemonium.WORKER, device=dev),
        limitations=pandemonium.LIMITATIONS,
        gpu_only=True,
        speakers=True,
        gpu_mib=pandemonium.GPU_MIB,
    )


def hybrid_spec(nemotron_python: str | Path, se_dicow_python: str | Path, cohere_python: str | Path,
                worker: str | Path | None = None, pandemonium_python: str | Path | None = None,
                pandemonium_worker: str | Path | None = None) -> ModelSpec:
    """The optional hybrid engine, its three parts run by the Pythons of their own environments;
    with ``pandemonium_python``, Pandemonium's, it has Pandemonium say who spoke Cohere's words too
    (its name then says so)."""
    from . import hybrid, pandemonium

    name = f"{hybrid.MODEL_NAME} + Pandemonium" if pandemonium_python else hybrid.MODEL_NAME
    return ModelSpec(
        id=hybrid.MODEL_ID,
        name=name,
        description=hybrid.DESCRIPTION,
        device="cuda",
        factory=lambda dev: hybrid.HybridEngine(nemotron_python, se_dicow_python, cohere_python, worker or hybrid.WORKER,
                                                name=name, device=dev, pandemonium_python=pandemonium_python,
                                                pandemonium_worker=pandemonium_worker or pandemonium.WORKER),
        limitations=hybrid.LIMITATIONS,
        gpu_only=True,
        speakers=True,
        gpu_mib=hybrid.GPU_MIB,
        turns_gpu_mib=hybrid.diarizer_mib,
    )


def default_specs(language: str | None = "English", glossary: Callable[[], str | None] | None = None,
                  pandemonium_python: str | None = None,
                  hybrid_pythons: tuple[str | None, str | None, str | None] | None = None) -> list[ModelSpec]:
    """``glossary`` returns the user's names and terms (Settings); read when an engine is created.
    ``pandemonium_python`` is the Python of the environment that runs Pandemonium ("pandemoniumPython"
    in config.json): that engine is on offer only when it is set and the file is there.
    ``hybrid_pythons`` are the three of the hybrid engine ("nemotronPython", "seDicowPython" and
    "coherePython"): it is on offer only when all three are set and there. It comes before
    Pandemonium, so that where both are, it is the model that tells voices apart; and where both
    are, the hybrid runs Pandemonium too, to say who spoke Cohere's words (engines/hybrid.py)."""
    from .parakeet import ParakeetEngine
    from .qwen3 import Qwen3Engine

    optional = []
    pandemonium_there = bool(pandemonium_python) and Path(pandemonium_python).is_file()
    if hybrid_pythons and any(hybrid_pythons):
        missing = [f"{key} ({value})" if value else f"{key} (not set)"
                   for key, value in zip(("nemotronPython", "seDicowPython", "coherePython"), hybrid_pythons)
                   if not value or not Path(value).is_file()]
        if missing:
            log.warning("The hybrid engine is not on offer: it needs all three of its Pythons, and these aren't there: %s",
                        ", ".join(missing))
        else:
            optional.append(hybrid_spec(*hybrid_pythons, pandemonium_python=pandemonium_python if pandemonium_there else None))
    if pandemonium_python:
        if pandemonium_there:
            optional.append(pandemonium_spec(pandemonium_python))
        else:
            log.warning("pandemoniumPython is set to %s, which isn't there: Pandemonium is not on offer", pandemonium_python)
    parakeet = "nvidia/parakeet-tdt-0.6b-v3"
    return [
        ModelSpec(
            id="qwen3-asr-1.7b",
            name="Qwen3-ASR 1.7B",
            description="Qwen3-ASR 1.7B with the Qwen3 forced aligner for word timing. Compare models on difficult audio.",
            device="cuda",
            factory=lambda dev: Qwen3Engine("qwen3-asr-1.7b", "Qwen3-ASR 1.7B", dev, language=language,
                                            context=glossary() if glossary else None),
            repos=("Qwen/Qwen3-ASR-1.7B-hf", "Qwen/Qwen3-ForcedAligner-0.6B-hf"),
            # 11.5 GB at its peak with its aligner, in batches of 24 × 30 s (docs/desktop/models.md,
            # "Measured speed and accuracy"), and what CUDA takes for itself.
            gpu_mib=12 * 1024,
        ),
        ModelSpec(
            id="parakeet-tdt-0.6b-v3",
            name="Parakeet TDT 0.6B v3",
            description="Fast transcription with NVIDIA Parakeet TDT 0.6B v3 and native word timing.",
            device="cuda",
            factory=lambda dev: ParakeetEngine("parakeet-tdt-0.6b-v3", "Parakeet TDT 0.6B v3", dev, repo=parakeet),
            repos=(parakeet,),
            gpu_mib=7 * 1024,  # 6.1 GB at its peak (the same), and what CUDA takes for itself
        ),
        ModelSpec(
            id="parakeet-tdt-0.6b-v3-cpu",
            name="Parakeet TDT 0.6B v3 (CPU)",
            description="Runs on the processor and leaves the GPU alone. Slower, same accuracy as Parakeet.",
            device="cpu",
            factory=lambda dev: ParakeetEngine("parakeet-tdt-0.6b-v3-cpu", "Parakeet TDT 0.6B v3 (CPU)", "cpu", repo=parakeet),
            repos=(parakeet,),
        ),
    ] + optional


#: What ``Registry._move`` says of a loaded model to be let go of and placed again (``_place``).
_PLACE_AGAIN = "place again"


class Registry:
    def __init__(self, specs: list[ModelSpec], default_id: str | None = None, cuda: bool | None = None,
                 nvidia_smi: Callable[[], list[gpus.Gpu] | None] | None = None, wait_for_room: bool | None = None,
                 there: Callable[[ModelSpec], bool] | None = None):
        """``cuda`` (whether PyTorch has a GPU) and ``nvidia_smi`` (what each GPU has free:
        ``gpus.query``) stand in for the hardware in tests. Given ``cuda`` and not ``nvidia_smi``,
        no GPU is chosen: a model that runs on the GPU is made for "cuda". ``wait_for_room`` is
        the server's setting (gpus.WAIT_FOR_ROOM, which is read where it isn't given). ``there``
        says whether a model is there to run (models_cache.Installed, which the server gives it):
        only those are offered (``offered``). None: every model is. Where the server holds a GPU
        (gpuhold.py), what nvidia-smi says is read with what the hold has counted as free there
        (``_nvidia_smi``)."""
        self.specs = {s.id: s for s in specs}
        self.order = [s.id for s in specs]
        self.there = there
        self._cuda = cuda
        self._nvidia_smi = nvidia_smi or (gpus.query if cuda is None else lambda: None)
        #: Whether a model is never loaded on a GPU that hasn't room for it, nor used where it is
        #: loaded once its GPU has none (it is let go of then): what wants it waits for a GPU to
        #: have room (``engine``).
        self.wait_for_room = gpus.waits_for_room() if wait_for_room is None else wait_for_room
        self._gpu_name: str | None = None
        self.preferred_default = default_id
        self._engine: Engine | None = None
        self._lock = threading.RLock()
        self._last_used = time.monotonic()

    # -- hardware ---------------------------------------------------------------------------

    @property
    def _nvidia_smi(self) -> Callable[[], list[gpus.Gpu] | None]:
        """What each GPU has free (``gpus.query``, or what stands in for it), with the room the
        server's hold has counted as free on its GPU (gpuhold.reading): as nvidia-smi says
        where nothing is held."""
        return gpuhold.reading(self._read_gpus)

    @_nvidia_smi.setter
    def _nvidia_smi(self, read: Callable[[], list[gpus.Gpu] | None]) -> None:
        self._read_gpus = read

    @property
    def cuda_available(self) -> bool:
        if self._cuda is None:
            try:
                import torch

                self._cuda = bool(torch.cuda.is_available())
                if self._cuda:
                    self._gpu_name = torch.cuda.get_device_name(0)
            except Exception as e:  # no torch, broken driver...
                log.warning("CUDA not available: %s", e)
                self._cuda = False
        return self._cuda

    @property
    def gpu_name(self) -> str | None:
        return self._gpu_name if self.cuda_available else None

    def device_for(self, spec: ModelSpec) -> str:
        if spec.gpu_only:
            return "cuda"  # it runs on a GPU or not at all, whatever this process can see
        return "cuda" if spec.device == "cuda" and self.cuda_available else "cpu"

    # -- catalogue --------------------------------------------------------------------------

    def get(self, model_id: str | None) -> ModelSpec | None:
        """Any model the server knows, offered or not: a job may name one that isn't offered (on
        a server that fetches models, one it fetches first: App.may_load says who may)."""
        return self.specs.get(model_id) if model_id else None

    @property
    def fetches(self) -> bool:
        """Whether the server downloads a model that isn't there yet (``there``): it does with a
        cache of its own, unless it is offline; on a models volume it doesn't."""
        return self.there is None or bool(getattr(self.there, "fetches", False))

    def _choose(self, ids: list[str]) -> str:
        """Of these models, the one the settings choose, else the first that runs on the GPU where
        there is one, on the CPU where there isn't, else the first. A model that tells speakers
        apart (Pandemonium) is the default only where the settings choose it, or nothing else is
        among them."""
        if self.preferred_default in ids:
            return self.preferred_default
        plain = [mid for mid in ids if not self.specs[mid].speakers] or ids
        want = "cuda" if self.cuda_available else "cpu"
        return next((mid for mid in plain if self.specs[mid].device == want), plain[0])

    @property
    def default_id(self) -> str:
        """The model a job or a recording has unless another is named (``_choose``). On a server
        that doesn't fetch models, one that is there to run, while any is: it can't fetch one that
        isn't. A server that does fetch them fetches its default as it starts."""
        if not self.fetches:
            there = [mid for mid in self.order if self.there(self.specs[mid])]
            if there:
                return self._choose(there)
        return self._choose(self.order)

    def offered_with(self, default: str) -> list[str]:
        """The models on offer, in order, where ``default`` is the default model: those there to
        run (``there``), and the default where the server fetches it."""
        if self.there is None:
            return list(self.order)
        keep = default if self.fetches else None
        return [mid for mid in self.order if mid == keep or self.there(self.specs[mid])]

    @property
    def offered(self) -> list[str]:
        """The models on offer: in /api/v1/ping, the web UI's model pickers and Settings. Only
        those there to run, not one the server would have to download first nor one that isn't on
        its models volume, and on a server that fetches models its default too
        (docs/desktop/models.md, "What is offered")."""
        return self.offered_with(self.default_id)

    @property
    def speaker_model(self) -> str | None:
        """The model that tells speakers apart by their voices, if one is set up."""
        return next((mid for mid in self.offered if self.specs[mid].speakers), None)

    def models(self, default: str | None = None) -> list[dict]:
        """The list the phone sees in /api/v1/ping: the models on offer. ``default``: the default
        model, where it isn't the server's (a person's own, on a server people sign in to)."""
        default = default or self.default_id
        return [{"id": mid, "name": self.specs[mid].name, "default": mid == default} for mid in self.offered_with(default)]

    def describe(self, default: str | None = None) -> list[dict]:
        """The models on offer, as the web UI shows them (``models`` says what ``default`` is)."""
        default = default or self.default_id
        loaded = self._engine
        out = []
        for mid in self.offered_with(default):
            spec = self.specs[mid]
            out.append({
                "id": mid,
                "name": spec.name,
                "description": spec.description,
                "default": mid == default,
                "device": self.device_for(spec),
                "loaded": loaded is not None and loaded.id == mid and loaded.loaded,
                "limitations": list(spec.limitations),
                "speakers": spec.speakers,
            })
        return out

    def name_of(self, model_id: str) -> str:
        spec = self.specs.get(model_id)
        return spec.name if spec else model_id

    # -- engines ----------------------------------------------------------------------------

    def engine(self, model_id: str, device: str | None = None, starting: bool = False,
               cancelled: Callable[[], bool] = _never, room: gpus.RoomWait | None = None,
               need_mib: int | None = None) -> Engine:
        """A loaded engine for the model. Only one stays loaded, to keep GPU memory free.

        A model that runs on the GPU is loaded on the GPU chosen for it as it loads (``_place``):
        Pandemonium, which loads nothing here, each time it is asked for. ``starting`` says that a
        job or a recording is about to use it: a model still loaded from before then goes to
        another GPU if its own no longer has room for it (``_move``). ``device`` "cpu" has it run
        on the CPU, whatever its model says; ``cancelled`` ends a wait for a GPU with room.

        Where the server waits for room (``wait_for_room``), a model isn't loaded on a GPU without
        room for it, nor used where it is loaded once its GPU has none: it is let go of, and placed
        again. With ``room`` (gpus.RoomWait) this looks once, and gpus.NoRoomYet says when to look
        again: so the lock is never held while anything waits, and a job is put off meanwhile
        (App._until_room). Without it, this looks again for WAIT_S (gpus.until_room) and then
        raises gpus.NoRoom: a round of live text, say, can't wait longer. A model that needs more
        than any GPU can ever have free raises gpus.TooLarge at once. ``need_mib``: what the job
        needs of the GPU, where that is less than the model's (``ModelSpec.turns_gpu_mib``)."""
        if self.wait_for_room and room is None:
            spec = self.specs[model_id]
            wait = gpus.RoomWait(spec.name, need_mib or spec.gpu_mib)
            try:
                return gpus.until_room(lambda: self.engine(model_id, device, starting, cancelled, wait), wait, cancelled)
            except gpus.Cancelled:
                raise Cancelled() from None
        with self._lock:
            spec = self.specs[model_id]
            dev = device or self.device_for(spec)
            current = self._engine
            same = current is not None and current.id == model_id and current.device == dev and (dev != "cuda" or current.loaded)
            moving = self._move(current, spec) if same and starting and dev == "cuda" else None
            if current is not None and (not same or moving):
                log.info("Unloading %s (%s)", current.name, current.torch_device)
                current.unload()
                self._engine = None
            if self._engine is None:
                to = None if moving == _PLACE_AGAIN else moving
                self._engine = spec.factory(to or (self._place(spec, cancelled, room, need_mib) if dev == "cuda" else dev))
            if not self._engine.loaded:
                log.info("Loading %s on %s", spec.name, self._engine.torch_device)
                t = time.monotonic()
                # On a GPU the server holds, the hold gives the model its room as it loads.
                with gpuhold.room_here(self._engine, need_mib or spec.gpu_mib):
                    self._engine.load()
                log.info("Loaded %s in %.1f s", spec.name, time.monotonic() - t)
            self._last_used = time.monotonic()
            return self._engine

    def _place(self, spec: ModelSpec, cancelled: Callable[[], bool], room: gpus.RoomWait | None = None,
               need_mib: int | None = None) -> str:
        """The device for a model that is to be loaded on a GPU: "cuda:N" for the GPU with the most
        free memory that has room for it (``gpus.choose``), or "cuda" where nothing says which
        GPUs there are. Where the server waits for room, one look (``room``'s): gpus.NoRoomYet
        where no GPU has room just now. ``need_mib``: as ``engine`` has it."""
        if self.wait_for_room:
            gpu = (room or gpus.RoomWait(spec.name, need_mib or spec.gpu_mib)).look(self._nvidia_smi)
        else:
            gpu = gpus.choose(self._nvidia_smi, need_mib or spec.gpu_mib, cancelled=cancelled)
        if gpu is None:
            return "cuda"
        log.info("%s goes on GPU %d, which has %.1f of its %.1f GB free", spec.name, gpu.index, gpu.free_mib / 1024, gpu.total_mib / 1024)
        return f"cuda:{gpu.cuda}"

    def wait_on(self, gpu: int | None, what: str, need_mib: int, tell: Callable[[str], None] | None = None,
                cancelled: Callable[[], bool] = _never, on_look: Callable[[], None] | None = None) -> None:
        """Where the server waits for room: returns once this process's GPU numbered ``gpu`` (as in
        "cuda:N"; CUDA's first where none was chosen) has ``need_mib`` free for ``what``, which is
        about to be loaded there. For a model whose parts are loaded one after another on the GPU
        chosen for it, each once the one before has let go of it (the hybrid's): another program
        may have taken the GPU meanwhile. It looks once a second, for as long as it takes, ``on_look``
        done before each look and ``tell`` told what it waits for; a cancel ends it (Cancelled).
        gpus.TooLarge where that GPU can never have so much free. Where nvidia-smi can't say, it
        goes ahead, as ``_place`` does."""
        wait = gpus.RoomWait(what, need_mib)
        here = 0 if gpu is None else gpu

        def look() -> None:
            if on_look is not None:
                on_look()
            wait.look(lambda: [g for g in self._nvidia_smi() or [] if g.cuda == here])

        try:
            gpus.until_room(look, wait, cancelled, math.inf, tell)
        except gpus.Cancelled:
            raise Cancelled() from None

    def _move(self, engine: Engine, spec: ModelSpec) -> str | None:
        """Where a model that is still loaded on a GPU goes before it is used again: nowhere (None)
        while its GPU still has room for it, counting what it holds there, or no other GPU has;
        else "cuda:N", the GPU with the most free memory that has.

        Where the server waits for room and no GPU has room for it, it isn't used where it is:
        _PLACE_AGAIN, and it is let go of and placed as a model that isn't loaded is (``_place``).
        So it doesn't hold its GPU's memory while it waits, and its own memory, once let go of, is
        counted as free: in a container nvidia-smi lists none of this process's (``mine_mib`` is
        0), and what it held there would otherwise look like another program's, for it to wait on
        for good."""
        if engine.gpu is None:
            return None
        found = self._nvidia_smi()
        gpu = gpus.best(found or [], spec.gpu_mib, here=engine.gpu, own=True)
        if gpu is None and self.wait_for_room and found:
            log.info("%s is let go of, as no GPU has room for it now, counting what it holds on GPU %d", spec.name,
                     next((g.index for g in found if g.cuda == engine.gpu), engine.gpu))
            return _PLACE_AGAIN
        if gpu is None or gpu.cuda == engine.gpu:
            return None
        log.info("%s goes to GPU %d, which has %.1f GB free: the one it was on no longer has room for it",
                 spec.name, gpu.index, gpu.free_mib / 1024)
        return f"cuda:{gpu.cuda}"

    @property
    def loaded(self) -> Engine | None:
        """The engine loaded now, if any."""
        return self._engine

    def place_apart(self, spec: ModelSpec, away: str | None, away_gpu: int | None = None, need_mib: int | None = None) -> str | None:
        """Where an engine of its own for ``spec`` can be loaded beside an engine that is in use
        on ``away`` ("cuda" or "cpu"; on the GPU numbered ``away_gpu``, where that is known):
        the live text's, which nothing else is to take a GPU's memory from. That is a GPU other
        than its one with room for the model (gpus.best), else the CPU, where the model can run
        there: beside the other engine too, where that is on the CPU (a server with no GPU, or
        none with room), which then shares the processor with it (``share_threads``). None
        where there is no such place now: a model that runs only on a GPU, with none free. A
        GPU that can't be told from the other engine's (nvidia-smi can't say which it is) is
        not taken. So a GPU without room is never given, whether the server waits for room or
        not, and nothing waits here: where there is no such place, the job is put off instead
        (App._engine_apart). ``need_mib``: as ``engine`` has it."""
        need = need_mib or spec.gpu_mib
        if self.device_for(spec) == "cuda":
            found = self._nvidia_smi() or []
            if away != "cuda":
                gpu = gpus.best(found, need)
                if gpu is not None:
                    return f"cuda:{gpu.cuda}"
                if not found:
                    return "cuda"  # no word of which GPUs there are: CUDA's first, as _place has it
            elif away_gpu is not None:
                gpu = gpus.best([g for g in found if g.cuda != away_gpu], need)
                if gpu is not None:
                    return f"cuda:{gpu.cuda}"
        if spec.gpu_only:
            return None
        return "cpu"

    def hand_over(self, engine: Engine) -> bool:
        """Lets go of the loaded engine, if it is ``engine``, without unloading it: a job that has
        it goes on with it as an engine of its own, and the next to ask for its model here gets
        another (the live text, beside that job). The job unloads it when it is done."""
        with self._lock:
            if self._engine is not engine:
                return False
            self._engine = None
            return True

    def is_loaded(self, model_id: str) -> bool:
        e = self._engine
        return e is not None and e.id == model_id and e.loaded and e.device == self.device_for(self.specs[model_id])

    def touch(self) -> None:
        self._last_used = time.monotonic()

    def unload(self) -> None:
        with self._lock:
            if self._engine is not None:
                log.info("Unloading %s", self._engine.name)
                self._engine.unload()
                self._engine = None

    def unload_if_idle(self, idle_s: float) -> None:
        with self._lock:
            if self._engine is not None and self._engine.loaded and time.monotonic() - self._last_used > idle_s:
                self.unload()
