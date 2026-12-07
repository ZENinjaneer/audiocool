#!/usr/bin/env python3
"""Transcribes a meeting speaker by speaker: BUT's Pandemonium, fed by NVIDIA's Nemotron 3 Diarization.

A standalone script. AudioCool Desktop runs it with the Python of another environment (the one
tools/setup_pandemonium.sh builds), because Pandemonium needs NeMo at a development commit and a
newer PyTorch than the desktop's own. It imports nothing from audiocool_desktop.

    python -I pandemonium_worker.py --audio meeting.wav --out result.json
    python -I pandemonium_worker.py --fetch      # download the model files (3 GB) and check them

``meeting.wav`` is 16 kHz mono, 32-bit float or 16-bit. ``result.json`` gets

    {"version": 1,
     "speakers": [0, 1, 2],                               the speakers found, as they first spoke
     "words": [["hello", 12.32, 12.56, 0], ...],          text, start and end in seconds, speaker
     "activity": [[11.9, 14.2, 0], ...],                  when the diarizer heard each speaker
     "meta": {"device": "cuda", "loadSeconds": 21.0, ...}}

Progress goes to stdout as lines ``progress <0..1> <what it is doing>``; everything the libraries
print goes to stderr. A failure ends with a line ``ERROR: <what went wrong>`` on stderr and exit
status 1.

The models are run by their publisher's own inference code (``pipeline.py`` and ``pandemonium/``
from github.com/BUTSpeechFIT/Pandemonium, which the setup script puts on this environment's
path), the way the evaluation behind the README's figures ran them: the diarizer's offline
setting, Pandemonium conditioned on its soft probabilities, bf16 on the GPU. Two things differ
from that code's defaults. The model files are fetched at fixed revisions and checked by SHA-256
every time, not taken from whatever the repositories hold today; and checkpoints are unpickled
with ``weights_only=True``, as data and not as pickled code.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
import time
import traceback
from pathlib import Path

VERSION = 1
SAMPLE_RATE = 16_000
#: Less than this isn't a recording, and the models aren't made for it.
MIN_SECONDS = 0.5

#: What to load: repository, revision, file name, size in bytes, SHA-256.
FILES = {
    "asr": ("BUT-FIT/Pandemonium", "92909594c6e3d47e1a98c261eaaf045b907bb1b1", "cp_wer=0.1597-epoch=16.ckpt",
            2_834_004_673, "301ce9062571e3c4ae6724e13e0508ac5bf2aad4070d2dca5fbd40a71db43ccf"),
    "tokenizer": ("BUT-FIT/Pandemonium", "92909594c6e3d47e1a98c261eaaf045b907bb1b1", "tokenizer.model",
                  360_916, "eacec2b0a77f336d4a2ca4a25a7047575d3c2b74de47e997f4c205126ed3135e"),
    "diarizer": ("nvidia/Nemotron-3-Diarization", "52a432672732425e4c19765b9fec9b5810e6f4ba", "Nemotron-3-Diarization.nemo",
                 198_676_480, "867c53f552998f772e5b5e5c082962ae85ee7ca5669c2bc17d7f615133d4e96d"),
}
SETUP = "tools/setup_pandemonium.sh builds the environment it needs"


class Problem(Exception):
    """Something the user can act on; its message is the job's error in the web UI."""


_replies = None


def claim_stdout() -> None:
    """Keeps a copy of stdout for the progress lines and points fd 1 (where libraries print) at
    stderr, so nothing a library says can be taken for one."""
    global _replies
    _replies = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
    os.dup2(2, 1)
    sys.stdout = sys.stderr


def say(fraction: float, phase: str) -> None:
    out = _replies or sys.stdout
    out.write(f"progress {fraction:.2f} {phase}\n")
    out.flush()


def read_wav(path: str):
    """A 16 kHz mono wav (32-bit float or 16-bit PCM) as float32 samples."""
    import numpy as np

    name = Path(path).name
    with open(path, "rb") as f:
        head = f.read(12)
        if len(head) < 12 or head[:4] != b"RIFF" or head[8:] != b"WAVE":
            raise Problem(f"{name} is not a wav file")
        fmt = None
        while True:
            chunk = f.read(8)
            if len(chunk) < 8:
                raise Problem(f"{name} has no audio in it")
            kind, size = chunk[:4], struct.unpack("<I", chunk[4:])[0]
            if kind == b"data":
                break
            body = f.read(size + (size & 1))  # chunks are padded to an even length
            if kind == b"fmt " and len(body) >= 16:
                fmt = struct.unpack("<HHIIHH", body[:16])
        if fmt is None:
            raise Problem(f"{name} doesn't say what format its audio is in")
        tag, channels, rate, _, _, bits = fmt
        if channels != 1 or rate != SAMPLE_RATE or (tag, bits) not in ((3, 32), (1, 16)):
            raise Problem(f"{name} must be 16 kHz mono, 32-bit float or 16-bit (it is {rate} Hz, {channels} channel(s), {bits}-bit)")
        samples = np.fromfile(f, dtype="<f4" if tag == 3 else "<i2", count=size // (bits // 8))
    if tag == 1:
        samples = samples.astype(np.float32) / 32768.0
    return np.ascontiguousarray(samples, dtype=np.float32)


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(8 << 20):
            h.update(block)
    return h.hexdigest()


def model_files(announce: bool = True) -> dict[str, str]:
    """Where each model file is on disk, downloading what the cache lacks; every file is checked."""
    try:
        from huggingface_hub import hf_hub_download, try_to_load_from_cache
    except ImportError as e:
        raise Problem(f"The Python Pandemonium is set to run with has no huggingface_hub ({e}). {SETUP}.") from e
    missing = [key for key, (repo, revision, name, _, _) in FILES.items()
               if not isinstance(try_to_load_from_cache(repo, name, revision=revision), str)]
    if missing and announce:
        say(0.02, "Downloading Pandemonium (first use only)")
    paths = {}
    for key, (repo, revision, name, size, digest) in FILES.items():
        try:
            path = hf_hub_download(repo, name, revision=revision)
        except Exception as e:  # offline, disk full...
            raise Problem(f"Couldn't download {name} from {repo}: {' '.join(str(e).split())[:200]}") from e
        if os.path.getsize(path) != size or sha256(path) != digest:
            raise Problem(f"{name} in the model cache is not the file this was tested with (its size or SHA-256 differs). "
                          f"Delete {os.path.realpath(path)} and try again.")
        paths[key] = path
    return paths


def safe_unpickling(torch) -> None:
    """Checkpoints are loaded as data only. Lightning keeps a model's settings in OmegaConf
    containers, so those plain types (and nothing else) are allowed on top of tensors."""
    import collections
    import typing

    from omegaconf import DictConfig, ListConfig
    from omegaconf.base import ContainerMetadata, Metadata
    from omegaconf.nodes import AnyNode

    torch.serialization.add_safe_globals(
        [collections.defaultdict, dict, int, list, typing.Any, ContainerMetadata, Metadata, DictConfig, ListConfig, AnyNode])
    load = torch.load

    def load_data_only(*args, **kwargs):
        kwargs["weights_only"] = True
        return load(*args, **kwargs)

    torch.load = load_data_only


def load_pipeline(files: dict[str, str], device: str):
    """The publisher's pipeline, with both models on ``device``, made from the files given."""
    os.environ["PANDEMONIUM_OFFLOAD"] = "0"  # read when pipeline is imported: the models stay on the GPU
    try:
        import pandemonium.model as model
        import pipeline
        from nemo.collections.asr.models import SortformerEncLabelModel
    except ImportError as e:
        raise Problem(f"The Python Pandemonium is set to run with can't import NeMo or Pandemonium's inference code ({e}). {SETUP}.") from e

    # DemoPipeline asks the Hub for each repository's newest files. It is given the checked ones.
    def diarizer(cls, name, map_location=None, **_):
        return cls.restore_from(restore_path=files["diarizer"], map_location=map_location)

    from_checkpoint = model.Pandemonium.from_pretrained.__func__

    def recognizer(cls, device="cuda", checkpoint_path=None):
        return from_checkpoint(cls, device=device, checkpoint_path=files["asr"])

    SortformerEncLabelModel.from_pretrained = classmethod(diarizer)
    model.Pandemonium.from_pretrained = classmethod(recognizer)
    model._tokenizer_path = lambda: files["tokenizer"]
    return pipeline.DemoPipeline(device)


def write_result(out_path: str, speakers: list, words: list, activity: list, meta: dict) -> None:
    tmp = f"{out_path}.part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": VERSION, "speakers": speakers, "words": words, "activity": activity, "meta": meta}, f,
                  ensure_ascii=False, allow_nan=False)
    os.replace(tmp, out_path)
    say(1.0, "Done")


def transcribe(audio_path: str, out_path: str) -> None:
    started = time.monotonic()
    samples = read_wav(audio_path)
    seconds = len(samples) / SAMPLE_RATE
    meta: dict = {"audioSeconds": round(seconds, 2)}
    if seconds < MIN_SECONDS:
        return write_result(out_path, [], [], [], meta)
    say(0.03, "Loading Pandemonium")
    try:
        import torch
    except ImportError as e:
        raise Problem(f"The Python Pandemonium is set to run with has no PyTorch ({e}). {SETUP}.") from e
    if not torch.cuda.is_available():
        raise Problem("Pandemonium needs an NVIDIA GPU, and the PyTorch in its environment finds none.")
    files = model_files()
    free, total = (x / 2**30 for x in torch.cuda.mem_get_info())
    meta.update(device="cuda", gpu=torch.cuda.get_device_name(), torch=torch.__version__,
                models={repo: revision for repo, revision, *_ in FILES.values()})
    try:
        safe_unpickling(torch)
        pipe = load_pipeline(files, "cuda")
        meta["loadSeconds"] = round(time.monotonic() - started, 2)
        torch.cuda.reset_peak_memory_stats()
        say(0.35, "Finding who speaks when")
        t = time.monotonic()
        diar = pipe.diarize(samples)
        meta["diarizationSeconds"] = round(time.monotonic() - t, 2)
        say(0.50, f"Transcribing {diar.num_speakers} speaker{'' if diar.num_speakers == 1 else 's'}")
        t = time.monotonic()
        per_speaker = pipe.transcribe(samples, diar, soft=True)
        meta["transcriptionSeconds"] = round(time.monotonic() - t, 2)
    except torch.OutOfMemoryError as e:
        # Measured for 54 minutes with five speakers: 12.3 GB in use on the card at the peak, of which
        # PyTorch counted 10.8 GB allocated and 12.0 GB reserved. The model's card: 12 GB for an hour with eight.
        raise Problem(f"The GPU ran out of memory ({free:.1f} of its {total:.1f} GB were free). Pandemonium takes a whole "
                      "recording at once: an hour needs about 12 GB, a longer one more.") from e
    meta["peakGpuGb"] = round(torch.cuda.max_memory_allocated() / 2**30, 2)
    meta["peakGpuReservedGb"] = round(torch.cuda.max_memory_reserved() / 2**30, 2)
    words = sorted(([w.text.strip(), round(float(w.start), 3), round(float(w.end), 3), speaker]
                    for speaker, row in enumerate(per_speaker) for w in row if w.text.strip()), key=lambda w: (w[1], w[3]))
    activity = [[round(float(a), 3), round(float(b), 3), int(speaker)] for a, b, speaker in diar.segments]
    meta["seconds"] = round(time.monotonic() - started, 2)
    write_result(out_path, list(range(diar.num_speakers)), words, activity, meta)


def fetch() -> None:
    """For the setup script: checks that this environment can run the models, then gets their files."""
    try:
        import torch
        import pandemonium  # noqa: F401
        import pipeline  # noqa: F401
        from nemo.collections.asr.models import SortformerEncLabelModel  # noqa: F401
    except ImportError as e:
        raise Problem(f"This Python can't import PyTorch, NeMo or Pandemonium's inference code ({e}). {SETUP}.") from e
    for key, path in model_files(announce=False).items():
        print(f"{FILES[key][2]}: {os.path.getsize(path):,} bytes, checked", file=sys.stderr)
    gpu = torch.cuda.get_device_name() if torch.cuda.is_available() else "no GPU found (Pandemonium needs one)"
    print(f"PyTorch {torch.__version__}; {gpu}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Transcribe a 16 kHz mono wav speaker by speaker (Pandemonium + Nemotron 3 Diarization).")
    p.add_argument("--audio", help="the recording: 16 kHz mono wav")
    p.add_argument("--out", help="where to write the result (JSON)")
    p.add_argument("--fetch", action="store_true", help="download the model files and check them, then stop")
    args = p.parse_args(argv)
    if not args.fetch and not (args.audio and args.out):
        p.error("give --audio and --out, or --fetch")
    claim_stdout()
    try:
        if args.fetch:
            fetch()
        else:
            transcribe(args.audio, args.out)
    except Problem as e:
        if e.__cause__ is not None:
            traceback.print_exception(e.__cause__)
        print(f"ERROR: {e}", file=sys.stderr, flush=True)
        return 1
    except Exception as e:  # noqa: BLE001 - whatever it is, the desktop shows its first line
        traceback.print_exc()
        text = " ".join(str(e).split())[:300]
        print(f"ERROR: {type(e).__name__}{': ' + text if text else ''}", file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
