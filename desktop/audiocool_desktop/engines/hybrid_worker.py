#!/usr/bin/env python3
"""The hybrid engine's three models, each run in an environment of its own (engines/hybrid.py).

A standalone script. AudioCool Desktop runs it once for each part of a recording's transcription,
each time with the Python of that part's environment (tools/setup_hybrid.sh builds them), because
the three models need three different versions of PyTorch and Transformers, none of them the
desktop's. It imports nothing from audiocool_desktop, and nothing but the standard library until
it runs a part.

    python -I hybrid_worker.py --part diarize --audio meeting.wav --out diarizer.json --probs diarizer.npy
    python -I hybrid_worker.py --part se-dicow --audio meeting.wav --turns diarizer.json --out se-dicow.json
    python -I hybrid_worker.py --part cohere --audio meeting.wav --chunks chunks.json --out cohere.json
    python -I hybrid_worker.py --fetch diarizer|se-dicow|cohere|aligner     download a part's files, check them

``meeting.wav`` is 16 kHz mono, 32-bit float or 16-bit. What each part writes:

    diarize   {"version": 1, "speakers": 3, "frameSeconds": 0.01,      NVIDIA's Nemotron 3 Diarization:
               "turns": [[11.9, 14.2, 0], ...], "meta": {...}}       who speaks when (start s, end s, speaker),
              and in --probs, each speaker's probability of speaking in every frame (speakers x frames,
              float32, numpy's .npy). Speakers are numbered 0, 1, 2... and are the same in both.
    se-dicow  {"version": 1, "segments": [[0, 12.3, 15.1, "so i think"], ...], "meta": {...}}
              BUT's SE-DiCoW: what each of the diarizer's speakers said, as segments (speaker, start s,
              end s, text) in the order it writes them, each speaker's words decoded apart from the
              others' (all of the speakers at once, side by side).
    cohere    {"version": 1, "texts": ["So I think.", ...], "meta": {...}}
              Cohere Transcribe 2.0: the text of each chunk ``chunks.json`` names ({"chunks": [[first
              sample, end sample], ...], "batches": [[chunk index, ...], ...]}), batch by batch.

Progress goes to stdout as lines ``progress <0..1> <what it is doing>``; everything the libraries
print goes to stderr. A failure ends with a line ``ERROR: <what went wrong>`` on stderr and exit
status 1; a part that is stopped (SIGTERM) removes what it made and ends with status 143.

A part, which is given the meeting's audio, reaches nothing on the network: it loads its models
from the files ``--fetch`` put in the model cache (the setup script runs it), and every library
in it is told it is offline before it is imported.

Each model runs the way the evaluation ran it (wave 5's benchmark;
docs/evaluation/speech-recognition.md, "Meetings, on the desktop"): the diarizer with the offline
setting of Pandemonium's demo pipeline, SE-DiCoW through its publisher's own code (TS-ASR-Whisper
with BUT's patch and decoding settings, which the setup script puts on its environment's path),
Cohere as its card's quick start has it (English, verbatim, greedy), all in bf16 on the GPU. What
differs is where the files come from: each model file is fetched at a fixed revision and checked by
SHA-256 every time, and the models are loaded from those checked files and nothing else; and
checkpoints are unpickled with ``weights_only=True``, as data and not as pickled code.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import struct
import sys
import tempfile
import time
import traceback
from pathlib import Path

VERSION = 1
SAMPLE_RATE = 16_000
#: Less than this isn't a recording, and the models aren't made for it.
MIN_SECONDS = 0.5

_DIARIZER = ("nvidia/Nemotron-3-Diarization", "52a432672732425e4c19765b9fec9b5810e6f4ba")
_SE_DICOW = ("BUT-FIT/SE-DiCoW", "470fce9ffff844dd53a27751cdf6c6df9efecb39")
_COHERE = ("CohereLabs/cohere-transcribe-2.0", "e317dfd3fbb332e2478a9d8f6672a5a73731ce6b")
_ALIGNER = ("Qwen/Qwen3-ForcedAligner-0.6B-hf", "c07281df297b9905d24a508279258cccf987a064")

#: What to load: repository, revision, file name, size in bytes, SHA-256.
FILES = {
    "diarizer": (*_DIARIZER, "Nemotron-3-Diarization.nemo", 198_676_480, "867c53f552998f772e5b5e5c082962ae85ee7ca5669c2bc17d7f615133d4e96d"),
    "se-dicow/config.json": (*_SE_DICOW, "config.json", 1_996, "e709395dbcb706e605b010b051246a97eb6ddbdf9fbabe42856d25cd64ea76a5"),
    "se-dicow/generation_config.json": (*_SE_DICOW, "generation_config.json", 3_733, "5f16cf3f2d75b6b24946f6855455af784574c8a6098326742653ce4ea7648b47"),
    "se-dicow/preprocessor_config.json": (*_SE_DICOW, "preprocessor_config.json", 357, "654cf18d3e163b948ceaf9766da56ce0b52de265d58673cf61c9376f126bd499"),
    "se-dicow/tokenizer.json": (*_SE_DICOW, "tokenizer.json", 3_930_645, "5c1bf30c9e716e1477bedef846b01be0013daecb89e9e3ef7ab89b23c178df1b"),
    "se-dicow/tokenizer_config.json": (*_SE_DICOW, "tokenizer_config.json", 282_873, "3c75940dfce3a294fca7041a5faff011677f1b68fa85e47511bb8cf6dccaded6"),
    "se-dicow/vocab.json": (*_SE_DICOW, "vocab.json", 835_528, "6788c80b082e9b0d1393147d3a3e62ba19285ac0c82ace8e5ef00f37ead58971"),
    "se-dicow/merges.txt": (*_SE_DICOW, "merges.txt", 493_869, "2df2990a395e35e8dfbc7511e08c12d56018d8d04691e0133e5d63b21e154dc6"),
    "se-dicow/added_tokens.json": (*_SE_DICOW, "added_tokens.json", 34_648, "3c51f66c4c21f9e126970078f11ae77a78c74aee8df606ee9daba86e467108e0"),
    "se-dicow/special_tokens_map.json": (*_SE_DICOW, "special_tokens_map.json", 2_186, "baea4ea09372eb4fca86b4e4346139fd73cb807d5087e9de0948e971739c3e74"),
    "se-dicow/normalizer.json": (*_SE_DICOW, "normalizer.json", 52_666, "bf1c507dc8724ca9cf9903640dacfb69dae2f00edee4f21ceba106a7392f26dd"),
    "se-dicow/model.safetensors": (*_SE_DICOW, "model.safetensors", 4_407_276_024, "7e42482cf705a422b022a6c0df84f02be60da5a2fbf454ca517001359a1b9b20"),
    "cohere/config.json": (*_COHERE, "config.json", 1_938, "ef82fbeab78cb16d616784ca68a0b718c1fefde75bb22de1703fb7a9fa006a68"),
    "cohere/generation_config.json": (*_COHERE, "generation_config.json", 250, "66f1c7bee7c16a0ec29b660a9c178693aa3aebc527b5b49491eae5485f947bf4"),
    "cohere/processor_config.json": (*_COHERE, "processor_config.json", 1_187, "c6b8badb39b4621af0348edf9c2fca088ff178d8b6e664933c5023ced493b773"),
    "cohere/special_tokens_map.json": (*_COHERE, "special_tokens_map.json", 4_086, "d385b32b139031cd70ae6d5010b6ad47803e4e5e672418a8e2a10353eddb09bf"),
    "cohere/tokenizer.json": (*_COHERE, "tokenizer.json", 1_816_684, "e1d0e811976d86979b8d4320d26b52c626b45588b1d9bb39846613bdb054fee5"),
    "cohere/tokenizer_config.json": (*_COHERE, "tokenizer_config.json", 4_238, "9acb489676f6933e83f121cb0974d1f055b283dca5b7bf7c99cc647c7942abc3"),
    "cohere/chat_template.jinja": (*_COHERE, "chat_template.jinja", 1_921, "54a355aeca36937a3152140f93316847497717c68bdcbd534ec0db154812746c"),
    "cohere/model.safetensors": (*_COHERE, "model.safetensors", 4_294_823_566, "fa297096a0ca09110b7d21c89a8987ed5e8bfbd377809221dd45f0da11319e30"),
    "aligner/config.json": (*_ALIGNER, "config.json", 248_029, "82ac390b36a8f80c5a0c4e202367debd149e5d8c30abe4cf5eed439101b1c5ce"),
    "aligner/processor_config.json": (*_ALIGNER, "processor_config.json", 487, "bc0b230081b44e629dd5b9045b78495615c1831b4b9f4cffe97bd37e82a6156a"),
    "aligner/tokenizer.json": (*_ALIGNER, "tokenizer.json", 11_429_842, "cadfb9cbd9ff8f4e309075ec6a71b063295ff796afb4b5dbc0fd2873fbb301f2"),
    "aligner/tokenizer_config.json": (*_ALIGNER, "tokenizer_config.json", 998, "945e980986de2ca7768f3326bfdbb4fbea3406f972b8ae0be233089f2b253c11"),
    "aligner/chat_template.jinja": (*_ALIGNER, "chat_template.jinja", 551, "59b5ae119bda7c00089bba5f49af775791ea67c7aeb7d2b828cddda9463121bf"),
    "aligner/model.safetensors": (*_ALIGNER, "model.safetensors", 1_835_545_960, "00568245ceca5af1991d28562a75fe1ddc9bfeb041c27fda66947ea05c47fb86"),
}
#: The files each part loads. The aligner is the desktop's own (engines/hybrid.py loads it in its
#: process); it is here so that the setup script fetches it with the rest.
PARTS = {part: tuple(key for key in FILES if key == part or key.startswith(part + "/"))
         for part in ("diarizer", "se-dicow", "cohere", "aligner")}

#: SE-DiCoW's inference code: github.com/BUTSpeechFIT/TS-ASR-Whisper at the commit BUT's benchmark
#: runs (an archive of it: URL, size, SHA-256), with two files from github.com/BUTSpeechFIT/Pandemonium
#: at the commit the Pandemonium engine pins: BUT's patch to it, and their SE-DiCoW decoding settings
#: (copied into its configs/decode/). Its src/ goes on the environment's path (tools/setup_hybrid.sh).
TS_ASR_WHISPER = ("https://github.com/BUTSpeechFIT/TS-ASR-Whisper/archive/0966c5a964f5a6f83955bd26882bb9b8edbda695.tar.gz",
                  7_765_127, "612992842575a4681be4b64de4583c4365c291f1485efc9b662c992cc6d8025c")
TS_ASR_WHISPER_FROM_BUT = {
    "benchmark/systems/dicow/ts-asr-whisper.patch": "8a5f3cbd6f9f39666ec05b7da410bb4dfe520e40fef527688ba53e8ca0d23725",
    "benchmark/systems/dicow/bench_se_dicow.yaml": "bcd10c2fc87fd44922e67c135a4e616d2de539cf74c2d43765f4092e1514880e",
}
#: BUT's decoding settings for SE-DiCoW (configs/decode/bench_se_dicow.yaml), with the number of
#: speakers decoded at once the evaluation used.
DECODE = "bench_se_dicow"
SE_DICOW_BATCH = 16

#: The diarizer's offline setting, as Pandemonium's demo pipeline sets it: chunk length, right
#: context, FIFO length, speaker-cache update period and speaker-cache length, in 80 ms frames.
DIARIZER_SETTING = (340, 40, 40, 300, 264)
#: A speaker the diarizer's probabilities never take to this is no speaker.
SPEAKER_MIN = 0.5

#: Cohere Transcribe 2.0's settings, as its card's quick start has them: English, and verbatim
#: (what Cohere evaluated with). It decodes greedily.
COHERE_LANGUAGE = "en"
COHERE_MODE = "verbatim"

SETUP = "tools/setup_hybrid.sh builds the environments it needs"
FETCH = "tools/setup_hybrid.sh downloads the models"
NAMES = {"diarizer": "Nemotron 3 Diarization", "se-dicow": "SE-DiCoW", "cohere": "Cohere Transcribe 2.0",
         "aligner": "Qwen3-ForcedAligner"}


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


def wav_format(f, name: str) -> tuple[tuple, int]:
    """The fmt fields of an open wav file and the size of its audio, leaving it at the audio."""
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
    return fmt, size


def wav_seconds(path: str) -> float:
    with open(path, "rb") as f:
        fmt, size = wav_format(f, Path(path).name)
    return size // (fmt[5] // 8) / SAMPLE_RATE


def read_wav(path: str):
    """A 16 kHz mono wav (32-bit float or 16-bit PCM) as float32 samples."""
    import numpy as np

    with open(path, "rb") as f:
        (tag, _, _, _, _, bits), size = wav_format(f, Path(path).name)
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


def model_files(part: str) -> dict[str, str]:
    """Where each of a part's model files is on disk (by key), every one checked by its size and
    SHA-256. What the cache lacks is downloaded, unless huggingface_hub is offline (as a part always
    is: ``main``): then it is a Problem that says how to get it."""
    try:
        from huggingface_hub import constants, hf_hub_download, try_to_load_from_cache
    except ImportError as e:
        raise Problem(f"The Python {NAMES[part]} is set to run with has no huggingface_hub ({e}). {SETUP}.") from e
    keys = PARTS[part]
    missing = [key for key in keys if not isinstance(try_to_load_from_cache(FILES[key][0], FILES[key][2], revision=FILES[key][1]), str)]
    if missing and constants.HF_HUB_OFFLINE:
        names = ", ".join(FILES[key][2] for key in missing)
        raise Problem(f"{NAMES[part]} isn't downloaded: the model cache ({constants.HF_HUB_CACHE}) lacks {names} of "
                      f"{FILES[missing[0]][0]} at the revision it was tested with. {FETCH}.")
    paths = {}
    for key in keys:
        repo, revision, name, size, digest = FILES[key]
        try:
            path = hf_hub_download(repo, name, revision=revision)
        except Exception as e:  # offline, disk full...
            raise Problem(f"Couldn't download {name} from {repo}: {' '.join(str(e).split())[:200]}") from e
        if os.path.getsize(path) != size or sha256(path) != digest:
            raise Problem(f"{name} of {repo} in the model cache is not the file this was tested with (its size or SHA-256 "
                          f"differs). Delete {os.path.realpath(path)} and try again.")
        paths[key] = path
    return paths


def linked(paths: dict[str, str], folder: Path) -> Path:
    """A folder of links to the checked files, by their names: a model is loaded from it, so that
    nothing but those files is read."""
    folder.mkdir(parents=True)
    for key, path in paths.items():
        (folder / key.split("/", 1)[1]).symlink_to(os.path.realpath(path))
    return folder


def need_torch(part: str):
    try:
        import torch
    except ImportError as e:
        raise Problem(f"The Python {NAMES[part]} is set to run with has no PyTorch ({e}). {SETUP}.") from e
    if not torch.cuda.is_available():
        raise Problem(f"{NAMES[part]} needs an NVIDIA GPU, and the PyTorch in its environment finds none.")
    return torch


def data_only(torch) -> None:
    """Checkpoints are loaded as data, not as pickled code."""
    load = torch.load

    def load_data_only(*args, **kwargs):
        kwargs["weights_only"] = True
        return load(*args, **kwargs)

    torch.load = load_data_only


def run_meta(torch, part: str) -> dict:
    return {"device": "cuda", "gpu": torch.cuda.get_device_name(), "torch": torch.__version__,
            "models": {FILES[k][0]: FILES[k][1] for k in PARTS[part]}}


def peak(torch, meta: dict) -> None:
    meta["peakGpuGb"] = round(torch.cuda.max_memory_allocated() / 2**30, 2)
    meta["peakGpuReservedGb"] = round(torch.cuda.max_memory_reserved() / 2**30, 2)


def out_of_memory(torch, part: str, e: BaseException, free_total: tuple[float, float], what: str) -> Problem:
    free, total = free_total
    return Problem(f"The GPU ran out of memory in {NAMES[part]} ({free:.1f} of its {total:.1f} GB were free). {what}")


def write_json(path: str, data: dict) -> None:
    tmp = f"{path}.part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": VERSION, **data}, f, ensure_ascii=False, allow_nan=False)
    os.replace(tmp, path)


# -- the diarizer --------------------------------------------------------------------------------

def parse_segment(seg) -> tuple[float, float, int]:
    """One of NeMo's diarization segments, "start end speaker_N" (or its parts), as numbers."""
    if isinstance(seg, str):
        start, end, speaker = seg.split()
    else:
        start, end, speaker = seg[:3]
    return float(start), float(end), int(str(speaker).rsplit("_", 1)[-1])


def diarize(audio_path: str, out_path: str, probs_path: str) -> None:
    started = time.monotonic()
    samples = read_wav(audio_path)
    meta: dict = {"audioSeconds": round(len(samples) / SAMPLE_RATE, 2)}
    import numpy as np

    if len(samples) < MIN_SECONDS * SAMPLE_RATE:
        np.save(probs_path, np.zeros((0, 0), dtype=np.float32))
        write_json(out_path, {"speakers": 0, "frameSeconds": 0.0, "turns": [], "meta": meta})
        return say(1.0, "Done")
    say(0.03, "Loading Nemotron 3 Diarization")
    torch = need_torch("diarizer")
    files = model_files("diarizer")
    try:
        from nemo.collections.asr.models import SortformerEncLabelModel
    except ImportError as e:
        raise Problem(f"The Python Nemotron 3 Diarization is set to run with can't import NeMo ({e}). {SETUP}.") from e
    meta.update(run_meta(torch, "diarizer"))
    free_total = tuple(x / 2**30 for x in torch.cuda.mem_get_info())
    data_only(torch)
    try:
        model = SortformerEncLabelModel.restore_from(restore_path=files["diarizer"], map_location="cuda").eval()
        sm = model.sortformer_modules
        sm.chunk_len, sm.chunk_right_context, sm.fifo_len, sm.spkcache_update_period, sm.spkcache_len = DIARIZER_SETTING
        model._check_streaming_parameters()
        meta["loadSeconds"] = round(time.monotonic() - started, 2)
        torch.cuda.reset_peak_memory_stats()
        say(0.3, "Finding who speaks when")
        t = time.monotonic()
        with torch.inference_mode():
            segments, probs = model.diarize(audio=[samples], sample_rate=SAMPLE_RATE, batch_size=1,
                                            include_tensor_outputs=True, verbose=False)
        meta["diarizationSeconds"] = round(time.monotonic() - t, 2)
    except torch.OutOfMemoryError as e:
        raise out_of_memory(torch, "diarizer", e, free_total, "It needs about 4 GB for an hour, more for a longer recording.") from e
    peak(torch, meta)
    probs = probs[0]
    probs = (probs[0] if probs.dim() == 3 else probs).float().cpu().numpy().T
    keep = [g for g in range(probs.shape[0]) if probs[g].max() >= SPEAKER_MIN]
    row = {g: i for i, g in enumerate(keep)}
    turns = sorted((s, e, row[k]) for s, e, k in map(parse_segment, segments[0]) if k in row)
    np.save(probs_path, np.ascontiguousarray(probs[keep], dtype=np.float32))
    meta["seconds"] = round(time.monotonic() - started, 2)
    write_json(out_path, {"speakers": len(keep), "frameSeconds": len(samples) / SAMPLE_RATE / probs.shape[1],
                          "turns": [[round(s, 3), round(e, 3), k] for s, e, k in turns], "meta": meta})
    say(1.0, "Done")


# -- SE-DiCoW ------------------------------------------------------------------------------------

class _Decoded(Exception):
    """Raised from inside TS-ASR-Whisper's evaluation once the segments are written, so that it
    stops before it scores them against a reference (there is none)."""


def ts_asr_whisper() -> Path:
    """Where TS-ASR-Whisper is (its src/ is on the path, put there by the setup script). Its
    modules have short names (data, models, utils...), so its folders go first on the path."""
    for entry in list(sys.path):
        src = Path(entry)
        if src.name == "src" and (src / "train.py").is_file() and (src.parent / "configs" / "decode" / f"{DECODE}.yaml").is_file():
            root = src.parent
            sys.path[:0] = [str(src), str(root)]
            return root
    raise Problem(f"The Python SE-DiCoW is set to run with doesn't have TS-ASR-Whisper on its path. {SETUP}.")


def read_turns(path: str) -> list[tuple[float, float, int]]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    turns = raw.get("turns") if isinstance(raw, dict) else None
    if not isinstance(turns, list):
        raise Problem(f"{Path(path).name} has no turns")
    out = []
    for t in turns:
        if not (isinstance(t, list) and len(t) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in t)):
            raise Problem(f"a turn in {Path(path).name} isn't [start, end, speaker]")
        out.append((float(t[0]), float(t[1]), int(t[2])))
    return out


def _quoted(path: Path) -> str:
    """A path as a quoted value in a Hydra override, whatever characters it has."""
    return "'" + str(path).replace("\\", "\\\\").replace("'", "\\'") + "'"


def decode(root: Path, model: Path, work: Path, references: Path, diarized: Path, batch: int = SE_DICOW_BATCH) -> dict:
    """SE-DiCoW's segments for each recording of a cutset (by recording id), each as TS-ASR-Whisper
    writes it: a dict with speaker_id, start_time, end_time and text, in the order it writes them.

    This is BUT's benchmark command (TS-ASR-Whisper's src/main.py with their decoding settings),
    run in this process so that the segments can be taken as they are written, before they are
    normalized for scoring: ``diarized`` is the cutset whose speaker turns SE-DiCoW is conditioned
    on, ``references`` the one it would be scored against (and would train on, but nothing is
    trained). Whatever it writes goes under ``work``."""
    # What TS-ASR-Whisper's configuration reads from the environment: where its code is, where an
    # experiment writes, and no training data or logging service (and no Hub: ``main``).
    os.environ.update(SRC_ROOT=str(root), EXPERIMENT_PATH=str(work / "experiment"), MANIFEST_DIR=str(work / "none"),
                      PRETRAINED_CTC_MODELS_PATH="", PRETRAINED_MODEL_PATH="", MUSAN_ROOT="", WANDB_MODE="disabled",
                      WANDB_DIR=str(work))
    try:
        from hydra import compose, initialize_config_dir
        from omegaconf import OmegaConf

        import main as tsasr_main  # registers the configuration's resolver and schema, as its command does
        import utils.evaluation as evaluation
        from utils.training_args import instantiate_arg_classes, process_config
    except ImportError as e:
        raise Problem(f"The Python SE-DiCoW is set to run with can't import TS-ASR-Whisper ({e}). {SETUP}.") from e
    found: dict = {}

    def keep(processed_sessions, *args, **kwargs):
        found.update(processed_sessions)
        raise _Decoded()

    evaluation.save_session_outputs = keep
    overrides = [f"+decode={DECODE}", "experiment=audiocool", f"model.whisper_model={_quoted(model)}",
                 f"data.train_cutsets=[{_quoted(references)}]", f"data.eval_cutsets=[{_quoted(references)}]",
                 f"data.eval_diar_cutsets=[{_quoted(diarized)}]", f"data.dev_cutsets=[{_quoted(references)}]",
                 f"data.dev_diar_cutsets=[{_quoted(diarized)}]", f"training.per_device_eval_batch_size={batch}"]
    with initialize_config_dir(config_dir=str(root / "configs"), version_base=None):
        cfg = compose(config_name="base", overrides=overrides)
    cfg = instantiate_arg_classes(OmegaConf.to_container(cfg, resolve=True))
    process_config(cfg)
    try:
        tsasr_main.train(cfg)
    except _Decoded:
        pass
    return found


def se_dicow(audio_path: str, turns_path: str, out_path: str) -> None:
    started = time.monotonic()
    turns = read_turns(turns_path)
    duration = wav_seconds(audio_path)
    meta: dict = {"audioSeconds": round(duration, 2)}
    if duration < MIN_SECONDS or not turns:
        write_json(out_path, {"segments": [], "meta": meta})
        return say(1.0, "Done")
    say(0.03, "Loading SE-DiCoW")
    torch = need_torch("se-dicow")
    root = ts_asr_whisper()
    files = model_files("se-dicow")
    try:
        import lhotse
    except ImportError as e:
        raise Problem(f"The Python SE-DiCoW is set to run with can't import lhotse ({e}). {SETUP}.") from e
    meta.update(run_meta(torch, "se-dicow"))
    free_total = tuple(x / 2**30 for x in torch.cuda.mem_get_info())
    with tempfile.TemporaryDirectory(prefix="audiocool-se-dicow-") as tmp:
        work = Path(tmp)
        # The recording with the diarizer's turns, as BUT's benchmark gives a recording to SE-DiCoW.
        # A turn's text is a placeholder: SE-DiCoW is told only who speaks when.
        recording = lhotse.Recording.from_file(audio_path, recording_id="recording")
        supervisions = [lhotse.SupervisionSegment(id=f"recording_pred_{j}", recording_id="recording", start=start,
                                                  duration=min(end - start, recording.duration - start), channel=0,
                                                  text="x", speaker=str(speaker), language="en")
                        for j, (start, end, speaker) in enumerate(turns) if min(end - start, recording.duration - start) > 0]
        if not supervisions:
            write_json(out_path, {"segments": [], "meta": meta})
            return say(1.0, "Done")
        cuts = work / "diarized.jsonl.gz"
        lhotse.CutSet.from_cuts([lhotse.MonoCut(id="recording", start=0.0, duration=recording.duration, channel=0,
                                                recording=recording, supervisions=supervisions)]).to_file(cuts)
        speakers = len({s.speaker for s in supervisions})
        say(0.15, "Transcribing 1 speaker" if speakers == 1 else f"Transcribing {speakers} speakers at once")
        torch.cuda.reset_peak_memory_stats()
        t = time.monotonic()
        try:
            # Its own turns are what it would be scored against: there is no other reference.
            found = decode(root, linked(files, work / "model"), work, cuts, cuts)
        except torch.OutOfMemoryError as e:
            raise out_of_memory(torch, "se-dicow", e, free_total, "It transcribes every speaker at once: a meeting of "
                                "four or five people needs about 7 GB, of more people more.") from e
        meta["transcriptionSeconds"] = round(time.monotonic() - t, 2)
    if set(found) - {"recording"}:
        raise Problem("SE-DiCoW wrote another recording's words than it was given")
    peak(torch, meta)
    segments = [[int(s["speaker_id"]), float(s["start_time"]), float(s["end_time"]), str(s["text"])] for s in found.get("recording", [])]
    meta["seconds"] = round(time.monotonic() - started, 2)
    write_json(out_path, {"segments": segments, "meta": meta})
    say(1.0, "Done")


# -- Cohere Transcribe 2.0 -----------------------------------------------------------------------

def read_chunks(path: str, samples: int) -> tuple[list[tuple[int, int]], list[list[int]]]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    chunks, batches = raw.get("chunks"), raw.get("batches")
    if not (isinstance(chunks, list) and all(isinstance(c, list) and len(c) == 2 and all(isinstance(x, int) for x in c)
                                             and 0 <= c[0] < c[1] <= samples for c in chunks)):
        raise Problem(f"{Path(path).name} doesn't give the chunks as [first sample, end sample]")
    if not (isinstance(batches, list) and sorted(i for b in batches for i in b) == list(range(len(chunks)))):
        raise Problem(f"{Path(path).name} doesn't put every chunk in one batch")
    return [(a, b) for a, b in chunks], batches


def is_oom(exc: BaseException) -> bool:
    return type(exc).__name__ == "OutOfMemoryError" or "out of memory" in str(exc).lower()


def cohere(audio_path: str, chunks_path: str, out_path: str) -> None:
    started = time.monotonic()
    samples = read_wav(audio_path)
    chunks, batches = read_chunks(chunks_path, len(samples))
    meta: dict = {"audioSeconds": round(len(samples) / SAMPLE_RATE, 2), "chunks": len(chunks)}
    if not chunks:
        write_json(out_path, {"texts": [], "meta": meta})
        return say(1.0, "Done")
    say(0.03, "Loading Cohere Transcribe 2.0")
    torch = need_torch("cohere")
    files = model_files("cohere")
    try:
        from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor
        from transformers.utils import logging as hf_logging
    except ImportError as e:
        raise Problem(f"The Python Cohere Transcribe 2.0 is set to run with can't import Transformers ({e}). {SETUP}.") from e
    hf_logging.disable_progress_bar()
    meta.update(run_meta(torch, "cohere"))
    free_total = tuple(x / 2**30 for x in torch.cuda.mem_get_info())
    pieces = [samples[a:b] for a, b in chunks]
    texts = [""] * len(pieces)
    cap: int | None = None  # as the desktop's OomSplitter: halved when the GPU runs out of memory, then kept
    with tempfile.TemporaryDirectory(prefix="audiocool-cohere-") as tmp:
        folder = str(linked(files, Path(tmp) / "model"))
        try:
            processor = AutoProcessor.from_pretrained(folder)
            # No kernels from the Hub in place of its layers (Transformers' default where the kernels
            # package is there, as it is in this environment): only the checked files are run.
            model = AutoModelForSpeechSeq2Seq.from_pretrained(folder, dtype=torch.bfloat16, use_kernels=False).to("cuda").eval()
        except torch.OutOfMemoryError as e:
            raise out_of_memory(torch, "cohere", e, free_total, "It needs about 7 GB.") from e
        meta["loadSeconds"] = round(time.monotonic() - started, 2)
        torch.cuda.reset_peak_memory_stats()

        def transcribe(index: list[int]) -> list[str]:
            inputs = processor.apply_transcription_request([pieces[i] for i in index], language=COHERE_LANGUAGE,
                                                           transcript_mode=COHERE_MODE)
            inputs = inputs.to("cuda", dtype=model.dtype)
            with torch.inference_mode():
                out = model.generate(**inputs)
            got = processor.decode(out, skip_special_tokens=True, audio_chunk_index=inputs["audio_chunk_index"])
            if len(got) != len(index):
                raise RuntimeError(f"{len(got)} texts for {len(index)} chunks")
            return [t.strip() for t in got]

        total, done = sum(b - a for a, b in chunks), 0
        t = time.monotonic()
        say(0.1, "Transcribing")
        for batch in batches:
            i = 0
            while i < len(batch):
                size = len(batch) - i if cap is None else min(cap, len(batch) - i)
                try:
                    for k, text in zip(batch[i:i + size], transcribe(batch[i:i + size])):
                        texts[k] = text
                    i += size
                except Exception as e:
                    if not is_oom(e) or size == 1:
                        if is_oom(e):
                            raise out_of_memory(torch, "cohere", e, free_total, "It needs about 7 GB.") from e
                        raise
                    torch.cuda.empty_cache()
                    cap = max(1, size // 2)
            done += sum(chunks[k][1] - chunks[k][0] for k in batch)
            say(0.1 + 0.88 * done / total, "Transcribing")
        meta["transcriptionSeconds"] = round(time.monotonic() - t, 2)
        meta["batchCap"] = cap
    peak(torch, meta)
    meta["seconds"] = round(time.monotonic() - started, 2)
    write_json(out_path, {"texts": texts, "meta": meta})
    say(1.0, "Done")


# -- setup ---------------------------------------------------------------------------------------

def fetch(part: str) -> None:
    """For the setup script: checks that this environment can run its part, then gets its files."""
    checks = {"diarizer": "from nemo.collections.asr.models import SortformerEncLabelModel",
              "se-dicow": "import lhotse, hydra, transformers",
              "cohere": "from transformers import AutoModelForSpeechSeq2Seq",
              "aligner": "import huggingface_hub"}
    try:
        exec(checks[part], {})
        if part == "se-dicow":
            ts_asr_whisper()
            import train  # noqa: F401
    except ImportError as e:
        raise Problem(f"This Python can't import what {NAMES[part]} needs ({e}). {SETUP}.") from e
    for key, path in model_files(part).items():
        print(f"{FILES[key][0]} {FILES[key][2]}: {os.path.getsize(path):,} bytes, checked", file=sys.stderr)
    if part != "aligner":
        import torch

        gpu = torch.cuda.get_device_name() if torch.cuda.is_available() else f"no GPU found ({NAMES[part]} needs one)"
        print(f"PyTorch {torch.__version__}; {gpu}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    # Stopped (its job cancelled, or making way for a recording), a part ends as an error would, so
    # that its temporary folder goes on the way out (SE-DiCoW's holds the meeting's speaker turns):
    # where Python ends of SIGTERM itself, no ``finally`` and no ``with``'s exit is run.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    p = argparse.ArgumentParser(description="One part of the hybrid engine's transcription of a 16 kHz mono wav.")
    p.add_argument("--part", choices=("diarize", "se-dicow", "cohere"))
    p.add_argument("--audio", help="the recording: 16 kHz mono wav")
    p.add_argument("--out", help="where to write the result (JSON)")
    p.add_argument("--probs", help="diarize: where to write the speakers' probabilities (.npy)")
    p.add_argument("--turns", help="se-dicow: the diarizer's result (JSON)")
    p.add_argument("--chunks", help="cohere: the chunks and batches (JSON)")
    p.add_argument("--fetch", choices=tuple(PARTS), help="download a part's model files and check them, then stop")
    args = p.parse_args(argv)
    need = {"diarize": ("probs",), "se-dicow": ("turns",), "cohere": ("chunks",)}
    if not args.fetch and not (args.part and args.audio and args.out and all(getattr(args, k) for k in need[args.part])):
        p.error("give --part with --audio, --out and what the part needs, or --fetch")
    if not args.fetch:
        # A part loads only what is in the model cache, and nothing it imports may fetch more from
        # the Hugging Face Hub: set before anything imports huggingface_hub, which reads it once,
        # as it is imported (and Transformers asks it).
        os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    claim_stdout()
    try:
        if args.fetch:
            fetch(args.fetch)
        elif args.part == "diarize":
            diarize(args.audio, args.out, args.probs)
        elif args.part == "se-dicow":
            se_dicow(args.audio, args.turns, args.out)
        else:
            cohere(args.audio, args.chunks, args.out)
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
