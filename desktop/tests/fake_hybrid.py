"""Stands in for hybrid_worker.py in tests: the same command line, canned results, no models.

    fake_hybrid.py --part diarize --audio meeting.wav --out diarizer.json --probs diarizer.npy
    fake_hybrid.py --part se-dicow --audio meeting.wav --turns diarizer.json --out se-dicow.json
    fake_hybrid.py --part cohere --audio meeting.wav --chunks chunks.json --out cohere.json

The meeting it hears: two speakers, the second saying "yeah" (1.2-1.5 s) while the first goes on
(0.4-2.7 s), then the second (3.4-4.6 s), then the first again (6.4-6.7 s). Its frames are 10 ms.
SE-DiCoW writes both speakers' words, lower case; Cohere writes each chunk's words of COHERE_WORDS
(those that start in it), with capitals and punctuation, and doesn't hear the "yeah".

$FAKE_HYBRID picks what it does: "ok" (the default); "<part>:oom", "<part>:fail" or "<part>:bad" makes
that part run out of GPU memory, fail without saying why, or write what can't be read; "<part>:hang"
makes it wait until it is stopped; "<part>:stubborn" makes a file in a temporary folder of its own
and waits, deaf to SIGTERM, until it is killed. $FAKE_HYBRID_LOG names a file to which every run
adds a line: the part, its process id, the length of the audio in samples and its temporary folder
(where tempfile puts what it makes).
"""

import argparse
import json
import os
import signal
import sys
import tempfile
import time

import numpy as np

p = argparse.ArgumentParser()
p.add_argument("--part", required=True)
p.add_argument("--audio", required=True)
p.add_argument("--out", required=True)
p.add_argument("--probs")
p.add_argument("--turns")
p.add_argument("--chunks")
args = p.parse_args()
MODE = os.environ.get("FAKE_HYBRID", "ok")
mine = MODE.split(":")[1] if MODE.startswith(args.part + ":") else "ok"
samples = (os.path.getsize(args.audio) - 44) // 4
if os.environ.get("FAKE_HYBRID_LOG"):
    with open(os.environ["FAKE_HYBRID_LOG"], "a") as f:
        f.write(f"{args.part} {os.getpid()} {samples} {tempfile.gettempdir()}\n")

print(f"progress 0.05 Loading {args.part}", flush=True)
if mine == "oom":
    print("Traceback (most recent call last):\n  ...\ntorch.OutOfMemoryError: CUDA out of memory.", file=sys.stderr)
    print("ERROR: The GPU ran out of memory in SE-DiCoW (2.0 of its 24.0 GB were free). It transcribes a whole recording at "
          "once: an hour needs about 14 GB, a longer one more.", file=sys.stderr, flush=True)
    sys.exit(1)
if mine == "fail":
    print("Segmentation fault", file=sys.stderr, flush=True)
    sys.exit(139)
if mine == "hang":
    while True:
        time.sleep(0.1)
if mine == "stubborn":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    with open(os.path.join(tempfile.mkdtemp(prefix="fake-hybrid-"), "turns.json"), "w") as f:
        f.write("the meeting's turns")
    print("progress 0.10 stubborn", flush=True)
    while True:
        time.sleep(0.1)

FRAMES = samples // 160
TURNS = [[0.4, 2.7, 0], [1.2, 1.5, 1], [3.4, 4.6, 1], [6.4, 6.7, 0]]
SEGMENTS = [[0, 0.4, 2.64, "so the kestrel launch moved to friday"], [1, 1.2, 1.44, "yeah"],
            [1, 3.44, 4.56, "friday works for me"], [0, 6.4, 6.64, "good"]]
#: Cohere's words and where they are (the stand-in aligner of test_hybrid.py has the same times).
COHERE_WORDS = [("So", 0.40, 0.56), ("the", 0.64, 0.72), ("kestrel", 0.80, 1.20), ("launch", 1.28, 1.60), ("moved", 1.68, 1.92),
                ("to", 2.00, 2.08), ("Friday.", 2.16, 2.64), ("Friday", 3.44, 3.84), ("works", 3.92, 4.16), ("for", 4.24, 4.32),
                ("me.", 4.40, 4.56), ("Good.", 6.40, 6.64)]

if args.part == "diarize":
    probs = np.zeros((2, FRAMES), dtype=np.float32)
    for a, b, k in TURNS:
        probs[k, int(a * 100):int(b * 100)] = 0.9
    np.save(args.probs, probs)
    result = {"version": 1, "speakers": 2, "frameSeconds": 0.01, "turns": TURNS, "meta": {"device": "cuda", "gpu": "Fake GPU",
              "torch": "0", "peakGpuGb": 1.0, "seconds": 0.1}}
elif args.part == "se-dicow":
    turns = json.load(open(args.turns))["turns"]
    assert turns == TURNS, turns
    result = {"version": 1, "segments": SEGMENTS, "meta": {"device": "cuda", "peakGpuGb": 7.0, "seconds": 0.2}}
else:
    chunks = json.load(open(args.chunks))
    assert sorted(i for b in chunks["batches"] for i in b) == list(range(len(chunks["chunks"])))
    result = {"version": 1, "texts": [" ".join(t for t, start, _ in COHERE_WORDS if a <= start * 16000 < b) for a, b in chunks["chunks"]],
              "meta": {"device": "cuda", "peakGpuGb": 6.0, "seconds": 0.3}}
if mine == "bad":
    result = {"version": 1, "turns": "nonsense", "segments": [["x"]], "texts": None}
print(f"progress 0.90 {args.part}", flush=True)
with open(args.out, "w") as f:
    json.dump(result, f)
print("progress 1.00 Done", flush=True)
