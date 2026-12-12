"""The GPU checks, run inside the server's pod by check-gpu.sh (python check_in_pod.py CLIP).

Says, a line each, "ok" or "FAIL" and what: PyTorch sees CUDA and the pod's GPUs; Parakeet,
loaded the way the server loads a model (on the GPU with the most free memory that has room for
it, gpus.py), transcribes the public-domain clip on that GPU; Qwen3-ASR does too, if the models
volume has it; and the summary model answers on a GPU, if the volume has it, which with two GPUs
is the one the speech model isn't on. Ends with one line of JSON: how many checks, how many failed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RESULTS: list[bool] = []
WORDS = "ask not what your country"


def check(ok: bool, what: str) -> None:
    RESULTS.append(ok)
    print(f"{'ok  ' if ok else 'FAIL'} {what}", flush=True)


def main(clip: str, models: Path, summaries_root: Path) -> int:
    import torch

    from audiocool_desktop import gpus, model_volume, summaries
    from audiocool_desktop.engines import Registry, default_specs

    count = torch.cuda.device_count() if torch.cuda.is_available() else 0
    names = [torch.cuda.get_device_name(i) for i in range(count)]
    check(count > 0, f"PyTorch {torch.__version__} (CUDA {torch.version.cuda}) sees {count} GPUs: {names}")
    listed = gpus.query() or []
    check(len(listed) == count, f"nvidia-smi in the pod lists the same {len(listed)}: "
                                + ", ".join(f"GPU {g.index} {g.free_mib // 1024} of {g.total_mib // 1024} GB free" for g in listed))
    if not count:
        return 1

    on_volume = {repo.repo for repo in model_volume.recorded(models)[1]}
    registry = Registry(default_specs())
    speech_gpu = None
    for model_id, repo in (("parakeet-tdt-0.6b-v3", "nvidia/parakeet-tdt-0.6b-v3"), ("qwen3-asr-1.7b", "Qwen/Qwen3-ASR-1.7B-hf")):
        if repo not in on_volume:
            print(f"     ({repo} isn't on the models volume)", flush=True)
            continue
        try:
            engine = registry.engine(model_id)
            text = " ".join(s["t"] for s in engine.transcribe_file(clip).segments)
            device = str(engine.torch_device)
            check(device.startswith("cuda") and WORDS in text.lower(),
                  f"{model_id} transcribes the public-domain clip on {device}: {text[:80]!r}")
            speech_gpu = device
        except Exception as e:  # a model that isn't on the volume, or doesn't load
            if model_id == "parakeet-tdt-0.6b-v3":
                check(False, f"{model_id}: {type(e).__name__}: {str(e)[:160]}")
            else:
                print(f"     ({model_id} not tried: {type(e).__name__}: {str(e)[:120]})", flush=True)

    model = summaries.Summaries(summaries_root)
    if model.ready:
        try:
            answer = model.reply("Answer with the one word: ready.", 8)
            gpu = f"cuda:{model.gpu.cuda}" if model.gpu else None
            check(bool(answer.strip()), f"the summary model answers on {gpu} ({model.last_seconds or 0:.1f} s): {answer.strip()[:40]!r}"
                  + (f"; the speech model is on {speech_gpu}" if speech_gpu else ""))
            if count > 1 and speech_gpu and gpu is not None:
                check(gpu != speech_gpu, "with two GPUs, the summary model and the speech model are on different ones")
        finally:
            model.close()
    else:
        print("     (no summary model in the pod: up.sh --gpu --summaries puts it there)", flush=True)

    failed = RESULTS.count(False)
    print(json.dumps({"checks": len(RESULTS), "failed": failed}))
    return 1 if failed else 0


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("clip", help="the public-domain clip (desktop/tests/data/jfk.m4a)")
    p.add_argument("--models", type=Path, default=Path("/models"), help="the models volume (the pod's)")
    p.add_argument("--summaries", type=Path, default=Path("/opt/audiocool/desktop/.cache/summaries"),
                   help="the summary model's folder (the pod's)")
    args = p.parse_args()
    sys.exit(main(args.clip, args.models, args.summaries))
