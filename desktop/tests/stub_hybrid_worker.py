"""Runs the real hybrid_worker.py with stand-ins for what it imports once it runs a part, for
test_hybrid.py: a "torch" that says it has a GPU, model files that are small dummies, and a part
that never ends. Cohere's part never ends loading its model ("transformers"); SE-DiCoW's gets as
far as decoding, with the recording's speaker turns written in its folder ("lhotse"), and never
ends that. Nothing is downloaded or run on a GPU. (After the stand-in of a review of the engine.)

    STUB_DUMMIES=DIR python -I stub_hybrid_worker.py --part cohere --audio ... --chunks ... --out ...
"""

import os
import sys
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "audiocool_desktop" / "engines"))
import hybrid_worker as w  # noqa: E402  (the standard library only, at import)

dummies = os.environ["STUB_DUMMIES"]

torch = types.ModuleType("torch")
torch.OutOfMemoryError = type("OutOfMemoryError", (RuntimeError,), {})
torch.bfloat16 = "bfloat16"
torch.__version__ = "0+stub"
torch.cuda = types.SimpleNamespace(
    is_available=lambda: True, get_device_name=lambda *a: "Stub GPU", mem_get_info=lambda *a: (8 << 30, 24 << 30),
    reset_peak_memory_stats=lambda *a: None, max_memory_allocated=lambda *a: 0, max_memory_reserved=lambda *a: 0,
    empty_cache=lambda: None)
sys.modules["torch"] = torch


def files(part):
    out = {}
    for key in w.PARTS[part]:
        path = os.path.join(dummies, key.replace("/", "__"))
        open(path, "a").close()
        out[key] = path
    return out


w.model_files = files


def forever(*args, **kwargs):
    w.say(0.5, "stub: never done")
    while True:
        time.sleep(0.1)


transformers = types.ModuleType("transformers")
transformers.AutoProcessor = types.SimpleNamespace(from_pretrained=forever)
transformers.AutoModelForSpeechSeq2Seq = types.SimpleNamespace(from_pretrained=forever)
utils = types.ModuleType("transformers.utils")
utils.logging = types.SimpleNamespace(disable_progress_bar=lambda: None)
transformers.utils = utils
sys.modules.update({"transformers": transformers, "transformers.utils": utils, "transformers.utils.logging": utils.logging})

# SE-DiCoW's part: the recording and its turns made into a cutset, which is written to its folder, as
# lhotse would; then the decoding never ends.
lhotse = types.ModuleType("lhotse")
lhotse.Recording = types.SimpleNamespace(from_file=lambda path, recording_id: types.SimpleNamespace(duration=w.wav_seconds(path)))
lhotse.SupervisionSegment = lambda **kwargs: types.SimpleNamespace(**kwargs)
lhotse.MonoCut = lambda **kwargs: kwargs
lhotse.CutSet = types.SimpleNamespace(from_cuts=lambda cuts: types.SimpleNamespace(
    to_file=lambda path: Path(path).write_text(repr(cuts))))
sys.modules["lhotse"] = lhotse
w.ts_asr_whisper = lambda: Path(dummies) / "TS-ASR-Whisper"
w.decode = forever

sys.exit(w.main(sys.argv[1:]))
