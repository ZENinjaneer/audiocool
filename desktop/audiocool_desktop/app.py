"""Wires the parts together: settings, library, models and the job queue."""

from __future__ import annotations

import logging
from pathlib import Path

from . import DESKTOP_DIR, audio, models_cache
from .config import Config
from .engines import Registry, is_gpu_failure
from .engines.live import LiveEngine, default_live
from .jobs import JobQueue
from .library import Library
from .streams import StreamManager
from .summaries import Summaries

log = logging.getLogger(__name__)

#: Free GPU memory after this long without a transcription.
UNLOAD_AFTER_S = 600


class App:
    def __init__(self, config: Config, registry: Registry, start_worker: bool = True, summaries: Summaries | None = None,
                 live: LiveEngine | bool | None = True):
        """``live`` is the engine that gives recordings text while they stream in: True for the
        usual one (the registry's own model: the default one, or the settings' "liveModel"),
        None for none, or a stand-in."""
        self.config = config
        self.registry = registry
        # Gemma 4 26B for the phone's summaries, once it's downloaded (see summaries.py).
        self.summaries = summaries or Summaries(DESKTOP_DIR / ".cache" / "summaries")
        if config.default_model and registry.get(config.default_model):
            registry.preferred_default = config.default_model
        self.library = Library(config.library, probe_duration=audio.probe_duration_ms)
        self.jobs = JobQueue(
            config.home / "jobs.db",
            runner=self.run_job,
            idle_callback=lambda: registry.unload_if_idle(UNLOAD_AFTER_S),
            hold=lambda: self.streams.busy,
        )
        # Recordings that arrive as streams, heard by the live engine for text meanwhile. A
        # stream that ends queues its recording for the default model, like an import. The live
        # text comes from the registry's one loaded model too, once a job that is running has
        # finished with it. The summary model makes way as it does for a transcription.
        if live is True:
            live = default_live(registry, wanted=lambda: config.live_model, busy=lambda: self.jobs.busy)
        self.streams = StreamManager(
            self.library,
            queue=lambda session_id, rec_id: self.jobs.submit(session_id, rec_id, registry.default_id),
            live=live or None,
            before_live=self.summaries.release,
        )
        self.streams.recover()
        if start_worker:
            self.jobs.start()

    def close(self) -> None:
        self.streams.close()
        self.jobs.close()
        self.registry.unload()
        self.summaries.close()

    def set_library(self, path: Path) -> None:
        self.streams.end_all()  # they belong to the library that is being left
        self.config.update(library=str(path))
        self.library.set_root(self.config.library)
        self.streams.recover()

    def run_job(self, job: dict, progress, cancelled) -> dict:
        """Transcribes one recording and stores the result (called on the worker thread)."""
        entry = self.library.get(job["sessionId"])
        if entry is None:
            raise RuntimeError("The session no longer exists")
        rec = entry.recording(job["recordingId"])
        if rec is None:
            raise RuntimeError("The recording no longer exists")
        path = entry.audio_file(rec)
        if path is None:
            raise RuntimeError(f"{rec['file']} hasn't been uploaded yet")
        spec = self.registry.get(job["model"])
        if spec is None:
            raise RuntimeError(f"Unknown model {job['model']}")

        info = None
        engine = None
        # The summary model and a speech model together nearly fill a 24 GB GPU: transcribing comes first.
        self.summaries.release()
        if not self.registry.is_loaded(spec.id):
            first_use = spec.repos and models_cache.status(spec.repos) != "ready"
            progress(0.0, f"Downloading {spec.name} (first use only)" if first_use else f"Loading {spec.name}")
        try:
            engine = self.registry.engine(spec.id)
            result = engine.transcribe_file(path, progress, cancelled)
        except Exception as e:
            on_gpu = self.registry.device_for(spec) == "cuda"
            if not (on_gpu and is_gpu_failure(e)) or cancelled() or spec.gpu_only:
                raise
            log.warning("GPU failed for job %s (%s); retrying on the CPU", job["id"], e)
            self.registry.unload()
            try:
                import torch

                torch.cuda.empty_cache()
            except Exception:
                pass
            info = f"Ran on the CPU because the GPU failed: {str(e).splitlines()[0][:160]}"
            engine = self.registry.engine(spec.id, device="cpu")
            result = engine.transcribe_file(path, progress, cancelled)
        self.registry.touch()
        if result.device == "cuda":
            # Hand the batch buffers back to the driver; other programs may want the GPU too.
            import torch

            torch.cuda.empty_cache()
        # Finding no speech (quiet or muffled audio) mustn't cost the recording the transcript it
        # has: stored, an empty one would replace the phone's own here and, at its next sync, there.
        kept = not result.segments and bool((self.library.require(entry.id).recording(rec["id"]) or {}).get("transcript"))
        if not kept:
            extra = {}
            if spec.limitations:
                # Kept with the transcript, so what it says stays true of this transcript whatever
                # a later version says about the model.
                extra["limitations"] = list(spec.limitations)
            if result.engine_info:
                extra["engineInfo"] = result.engine_info
            self.library.set_transcript(
                entry.id,
                rec["id"],
                result.segments,
                model=spec.id,
                model_name=spec.name,
                line_voices=result.line_voices,
                **extra,
                audioFile=path.name,
                audioDurationMs=result.duration_ms,
                device=result.device,
                timings=result.timings,
                speechSeconds=result.speech_s,
                chunks=result.chunks,
                quality=result.quality,
            )
        warnings = [w["message"] for w in result.quality.get("warnings", []) if w.get("message")]
        if not result.segments:
            warnings.insert(0, "No speech was found" + (", so the transcript this recording already had was kept." if kept else "."))
        if warnings:
            info = " ".join(([info] if info else []) + warnings)
        return {"device": result.device, "info": info}
