"""How often the live text's notice that most of the sound isn't speech comes on, in meetings with
and without music laid under them.

    CUDA_VISIBLE_DEVICES= .venv/bin/python tools/not_speech_check.py --audio AUDIO --ref REF --music MUSIC [--out OUT.jsonl]

Speech: meetings of the AMI corpus (CC BY 4.0), as 16 kHz mono float32 arrays, one file a
meeting and microphone (``AUDIO/<meeting>.<mic>.npy``: ``Array1-01`` for the distant
microphone, ``Mix-Headset`` for the mix of the headsets), with AMI's manual word times as JSON
(``REF/<meeting>.json``, ``{"words": [[speaker, start_s, end_s, text, flag], ...]}``), which say
where there is speech. Music: MUSAN's music (openslr.org/17, CC BY 4.0, each track under its
own licence, listed in its folder's ``LICENSE``), 16 kHz mono WAV files in ``MUSIC``. For each
meeting, the tracks in an order of its own are brought to one level, as a player that levels
its tracks would, laid end to end and scaled so that the meeting's speech (its level over the
reference's words) is a number of dB above the music ("10", "5", "0", "-5"), or left out
("clean"). The meetings are at the level they were recorded at, or with ``--speech-db`` brought
to one level of speech first, since the notice's floor is a level.

Each mix is heard as the live text hears a stream (engines/live.py): a PhraseSession with the
Silero detector a stream has, fed a quarter of a second at a time and taking each in at once, as
the streams' thread does four times a second. After each it notes whether the notice is on
(``PhraseSession.not_speech``). No recognizer runs. For each mix it writes, as a line of JSON:
how much of the time the notice was on, when it first came on and how many times, and how much
of the reference's speech time the live text's phrases kept. The summary groups them by
microphone and music. Runs on the CPU only, one process a mix (``--workers``); ``--floor``,
``--stretch``, ``--on``, ``--off``, ``--margin``, ``--speech-for-floor`` and ``--lowest`` try
other settings than the app's, and ``--fixed`` the fixed floor alone.
"""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing
import random
import statistics
import sys
import wave
import zlib
from pathlib import Path

import numpy as np

DESKTOP = Path(__file__).resolve().parent.parent
#: The meetings of AMI's test partition.
MEETINGS = [f"{series}{part}" for series in ("ES2004", "IS1009", "TS3003", "EN2002") for part in "abcd"]
SR, WINDOW = 16_000, 512
#: Audio fed at once, as a sender's pieces arrive and the streams' thread takes them in.
PIECE = SR // 4


def meeting(audio: Path, ref: Path, mid: str, mic: str) -> tuple[np.ndarray, np.ndarray]:
    """A meeting's audio, and for each window of it whether a reference word is said in it."""
    x = np.load(audio / f"{mid}.{mic}.npy").astype(np.float32).reshape(-1)
    n = len(x) // WINDOW
    said = np.zeros(n, bool)
    for _, start, end, *_ in json.loads((ref / f"{mid}.json").read_text())["words"]:
        said[int(start * SR) // WINDOW:int(end * SR) // WINDOW + 1] = True
    return x[:n * WINDOW], said[:n]


def music_bed(music: Path, n: int, seed: int) -> tuple[np.ndarray, list[str]]:
    """``n`` samples of music: the tracks in an order of the seed's, each brought to one level."""
    names = sorted(music.glob("*.wav"))
    random.Random(seed).shuffle(names)
    parts, have, used = [], 0, []
    for path in names:
        with wave.open(str(path)) as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (SR, 1, 2):
                raise SystemExit(f"{path}: not 16 kHz mono 16-bit")
            y = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        parts.append(y / (np.sqrt(np.mean(y.astype(np.float64) ** 2)) + 1e-9))
        used.append(path.stem)
        have += len(y)
        if have >= n:
            break
    if have < n:  # (not enough music for the meeting: round again)
        reps = -(-n // have)
        return np.tile(np.concatenate(parts), reps)[:n], used
    return np.concatenate(parts)[:n], used


def mix(args, mid: str, mic: str, snr: str) -> tuple[np.ndarray, np.ndarray, list[str]]:
    x, said = meeting(args.audio, args.ref, mid, mic)
    speech_rms = float(np.sqrt(np.mean(x.reshape(-1, WINDOW)[said].astype(np.float64) ** 2)))
    if args.speech_db is not None:  # the meeting louder or quieter, its speech at that level
        x = np.clip(x * (10 ** (args.speech_db / 20) / speech_rms), -1, 1).astype(np.float32)
        speech_rms = 10 ** (args.speech_db / 20)
    if snr == "clean":
        return x, said, []
    bed, used = music_bed(args.music, len(x), zlib.crc32(f"{mid}.{mic}".encode()))
    return np.clip(x + bed * (speech_rms / 10 ** (float(snr) / 20)), -1, 1).astype(np.float32), said, used


def one(job) -> dict:
    args, mid, mic, snr = job
    sys.path.insert(0, str(DESKTOP))
    import torch

    torch.set_num_threads(1)
    from audiocool_desktop.engines import live, vad

    x, said, used = mix(args, mid, mic, snr)
    session = live.PhraseSession(vad.StreamDetector())
    session.not_speech = live.NotSpeech(args.stretch, args.floor, args.on, args.off, args.margin,
                                        math.inf if args.fixed else args.speech_for_floor, args.lowest)
    phrases, shown = [], []
    for i in range(0, len(x), PIECE):
        session.feed(x[i:i + PIECE])
        phrases += [(p.start, p.end) for p in session.take_in() if p.final]
        shown.append(session.not_speech.on)
    session.finalize()
    phrases += [(p.start, p.end) for p in session.take_in() if p.final]
    kept = np.zeros(len(said), bool)
    for a, b in phrases:
        kept[a // WINDOW:-(-b // WINDOW)] = True
    on = np.array(shown, bool)
    starts = np.flatnonzero(on & ~np.concatenate([[False], on[:-1]]))
    piece_s = PIECE / SR
    return {
        "meeting": mid, "mic": mic, "music": snr, "speechDb": args.speech_db, "seconds": round(len(x) / SR, 1), "tracks": used,
        "settings": {"stretchS": args.stretch, "floorDb": args.floor, "on": args.on, "off": args.off, "fixed": args.fixed,
                     "marginDb": args.margin, "speechForFloorS": args.speech_for_floor, "lowestDb": args.lowest},
        "onShare": round(float(on.mean()), 4),
        # Of the time after the first whole stretch, when the notice can be on at all.
        "onShareAfterStretch": round(float(on[int(args.stretch / piece_s):].mean()), 4) if len(on) > args.stretch / piece_s else None,
        "firstOnS": round(float(starts[0] + 1) * piece_s, 2) if len(starts) else None,
        "timesOn": int(len(starts)),
        "speechShare": round(float(said.mean()), 4),
        "speechKept": round(float((kept & said).sum() / max(said.sum(), 1)), 4),
    }


def summary(rows: list[dict]) -> None:
    print(f"{'mic':12} {'music':>6} {'mixes':>5} {'hours':>5} {'on, of the time':>15} {'after 1st stretch':>17} {'mixes with it':>13} "
          f"{'first on, median':>16} {'times on, median':>16} {'speech kept':>11}")
    order = {"clean": 0, "10": 1, "5": 2, "0": 3, "-5": 4}
    for mic in sorted({r["mic"] for r in rows}, reverse=True):
        for snr in sorted({r["music"] for r in rows if r["mic"] == mic}, key=lambda s: order.get(s, 9)):
            group = [r for r in rows if r["mic"] == mic and r["music"] == snr]
            seconds = sum(r["seconds"] for r in group)
            on = sum(r["onShare"] * r["seconds"] for r in group) / seconds
            after = [(r["onShareAfterStretch"], r["seconds"] - r["settings"]["stretchS"]) for r in group if r["onShareAfterStretch"] is not None]
            after_share = sum(a * s for a, s in after) / max(sum(s for _, s in after), 1)
            firsts = [r["firstOnS"] for r in group if r["firstOnS"] is not None]
            kept = sum(r["speechKept"] * r["speechShare"] * r["seconds"] for r in group) / sum(r["speechShare"] * r["seconds"] for r in group)
            print(f"{mic:12} {snr:>6} {len(group):5} {seconds / 3600:5.1f} {100 * on:14.1f}% {100 * after_share:16.1f}% "
                  f"{len(firsts):6}/{len(group):<6} {(f'{statistics.median(firsts):.0f} s' if firsts else '-'):>16} "
                  f"{statistics.median(r['timesOn'] for r in group):16.0f} {100 * kept:10.1f}%")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--audio", type=Path, required=True, help="AMI's audio: <meeting>.<mic>.npy, 16 kHz float32")
    ap.add_argument("--ref", type=Path, required=True, help="AMI's word times: <meeting>.json")
    ap.add_argument("--music", type=Path, required=True, help="MUSAN's music: 16 kHz mono WAV files")
    ap.add_argument("--meetings", default=",".join(MEETINGS))
    ap.add_argument("--mics", default="Mix-Headset,Array1-01")
    ap.add_argument("--music-db", default="clean,10,5,0,-5", help="the speech's level over the music's, in dB; clean: no music")
    ap.add_argument("--speech-db", type=float, help="brings each meeting's speech to this level (dB of full scale) first; else as recorded")
    ap.add_argument("--out", type=Path, help="appends each mix's result here, a line of JSON each")
    ap.add_argument("--workers", type=int, default=8)
    sys.path.insert(0, str(DESKTOP))
    from audiocool_desktop.engines import live

    ap.add_argument("--stretch", type=float, default=live.NOT_SPEECH_S)
    ap.add_argument("--floor", type=float, default=live.SOUND_FLOOR_DB)
    ap.add_argument("--on", type=float, default=live.NOT_SPEECH_ON)
    ap.add_argument("--off", type=float, default=live.NOT_SPEECH_OFF)
    ap.add_argument("--margin", type=float, default=live.SPEECH_MARGIN_DB)
    ap.add_argument("--speech-for-floor", type=float, default=live.SPEECH_FOR_FLOOR_S)
    ap.add_argument("--lowest", type=float, default=live.SOUND_FLOOR_LOWEST_DB)
    ap.add_argument("--fixed", action="store_true", help="keeps the fixed floor throughout, as before the floor went by the speech")
    args = ap.parse_args()
    jobs = [(args, mid, mic, snr) for mid in args.meetings.split(",") for mic in args.mics.split(",")
            for snr in args.music_db.split(",") if (args.audio / f"{mid}.{mic}.npy").exists()]
    if not jobs:
        raise SystemExit("no meetings found in --audio")
    rows = []
    with multiprocessing.get_context("spawn").Pool(min(args.workers, len(jobs))) as pool:
        for row in pool.imap_unordered(one, jobs):
            rows.append(row)
            print(f"{row['meeting']} {row['mic']} {row['music']}: on {100 * row['onShare']:.1f}% of the time, "
                  f"first at {row['firstOnS']} s, {row['timesOn']} times; speech kept {100 * row['speechKept']:.1f}%", flush=True)
            if args.out:
                with args.out.open("a") as f:
                    f.write(json.dumps(row) + "\n")
    summary(rows)


if __name__ == "__main__":
    main()
