"""The speech models on offer, and the one currently loaded.

Engines import torch/transformers only when first used, so the server starts quickly and the
tests can run with a fake engine.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .. import gpus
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


def default_specs(language: str | None = "English", glossary: Callable[[], str | None] | None = None,
                  pandemonium_python: str | None = None) -> list[ModelSpec]:
    """``glossary`` returns the user's names and terms (Settings); read when an engine is created.
    ``pandemonium_python`` is the Python of the environment that runs Pandemonium ("pandemoniumPython"
    in config.json): that engine is on offer only when it is set and the file is there."""
    from .parakeet import ParakeetEngine
    from .qwen3 import Qwen3Engine

    optional = []
    if pandemonium_python:
        if Path(pandemonium_python).is_file():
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
            # 11.5 GB at its peak with its aligner, in batches of 24 × 30 s (README.md, "Measured speed
            # and accuracy"), and what CUDA takes for itself.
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


class Registry:
    def __init__(self, specs: list[ModelSpec], default_id: str | None = None, cuda: bool | None = None,
                 nvidia_smi: Callable[[], list[gpus.Gpu] | None] | None = None):
        """``cuda`` (whether PyTorch has a GPU) and ``nvidia_smi`` (what each GPU has free:
        ``gpus.query``) stand in for the hardware in tests. Given ``cuda`` and not ``nvidia_smi``,
        no GPU is chosen: a model that runs on the GPU is made for "cuda"."""
        self.specs = {s.id: s for s in specs}
        self.order = [s.id for s in specs]
        self._cuda = cuda
        self._nvidia_smi = nvidia_smi or (gpus.query if cuda is None else lambda: None)
        self._gpu_name: str | None = None
        self.preferred_default = default_id
        self._engine: Engine | None = None
        self._lock = threading.RLock()
        self._last_used = time.monotonic()

    # -- hardware ---------------------------------------------------------------------------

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
        return self.specs.get(model_id) if model_id else None

    @property
    def default_id(self) -> str:
        if self.preferred_default in self.specs:
            return self.preferred_default
        want = "cuda" if self.cuda_available else "cpu"
        for mid in self.order:
            if self.specs[mid].device == want:
                return mid
        return self.order[0]

    @property
    def speaker_model(self) -> str | None:
        """The model that tells speakers apart by their voices, if one is set up."""
        return next((mid for mid in self.order if self.specs[mid].speakers), None)

    def models(self) -> list[dict]:
        """The list the phone sees in /api/v1/ping."""
        default = self.default_id
        return [{"id": mid, "name": self.specs[mid].name, "default": mid == default} for mid in self.order]

    def describe(self) -> list[dict]:
        default = self.default_id
        loaded = self._engine
        out = []
        for mid in self.order:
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
               cancelled: Callable[[], bool] = _never) -> Engine:
        """A loaded engine for the model. Only one stays loaded, to keep GPU memory free.

        A model that runs on the GPU is loaded on the GPU chosen for it as it loads (``_place``):
        Pandemonium, which loads nothing here, each time it is asked for. ``starting`` says that a
        job or a recording is about to use it: a model still loaded from before then goes to
        another GPU if its own no longer has room for it (``_move``). ``device`` "cpu" has it run
        on the CPU, whatever its model says; ``cancelled`` ends a wait for a GPU with room."""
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
                self._engine = spec.factory(moving or (self._place(spec, cancelled) if dev == "cuda" else dev))
            if not self._engine.loaded:
                log.info("Loading %s on %s", spec.name, self._engine.torch_device)
                t = time.monotonic()
                self._engine.load()
                log.info("Loaded %s in %.1f s", spec.name, time.monotonic() - t)
            self._last_used = time.monotonic()
            return self._engine

    def _place(self, spec: ModelSpec, cancelled: Callable[[], bool]) -> str:
        """The device for a model that is to be loaded on a GPU: "cuda:N" for the GPU with the most
        free memory that has room for it (``gpus.choose``), or "cuda" where nothing says which
        GPUs there are."""
        gpu = gpus.choose(self._nvidia_smi, spec.gpu_mib, cancelled=cancelled)
        if gpu is None:
            return "cuda"
        log.info("%s goes on GPU %d, which has %.1f of its %.1f GB free", spec.name, gpu.index, gpu.free_mib / 1024, gpu.total_mib / 1024)
        return f"cuda:{gpu.cuda}"

    def _move(self, engine: Engine, spec: ModelSpec) -> str | None:
        """Where a model that is still loaded on a GPU goes before it is used again: nowhere (None)
        while its GPU still has room for it, counting what it holds there, or no other GPU has;
        else "cuda:N", the GPU with the most free memory that has."""
        if engine.gpu is None:
            return None
        gpu = gpus.best(self._nvidia_smi() or [], spec.gpu_mib, here=engine.gpu, own=True)
        if gpu is None or gpu.cuda == engine.gpu:
            return None
        log.info("%s goes to GPU %d, which has %.1f GB free: the one it was on no longer has room for it",
                 spec.name, gpu.index, gpu.free_mib / 1024)
        return f"cuda:{gpu.cuda}"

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
