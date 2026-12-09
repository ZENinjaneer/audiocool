"""Stands in for pandemonium_worker.py in tests: the same command line, a canned result, no models.

    fake_pandemonium.py --audio meeting.wav --out result.json

$FAKE_PANDEMONIUM picks what it does: "ok" (the default) writes a short three-way meeting, "silent"
finds nobody, "fail" ends the way the real worker reports a problem, "crash" dies without a word of
explanation, "garbage" writes a result that isn't one, and "slow" waits until it is stopped. When
$FAKE_PANDEMONIUM_LOG names a file, every run adds a line to it: its process id, the length of the
audio it was given, and the GPU it was given, as $CUDA_VISIBLE_DEVICES and $CUDA_DEVICE_ORDER
("-" where one isn't set).
"""

import json
import os
import struct
import sys
import time

MODE = os.environ.get("FAKE_PANDEMONIUM", "ok")
args = dict(zip(sys.argv[1::2], sys.argv[2::2]))

with open(args["--audio"], "rb") as f:
    head = f.read(44)
tag, channels, rate, bits = struct.unpack("<HHI6xH", head[20:36])
assert (head[:4], head[8:16], tag, channels, rate, bits) == (b"RIFF", b"WAVEfmt ", 3, 1, 16000, 32), "not the wav the engine writes"
seconds = struct.unpack("<I", head[40:44])[0] / 4 / rate
if os.environ.get("FAKE_PANDEMONIUM_LOG"):
    with open(os.environ["FAKE_PANDEMONIUM_LOG"], "a") as f:
        f.write(f"{os.getpid()} {seconds:.2f} {os.environ.get('CUDA_VISIBLE_DEVICES', '-')} {os.environ.get('CUDA_DEVICE_ORDER', '-')}\n")

print("progress 0.05 Loading Pandemonium", flush=True)
print("a library's chatter, which is not progress", flush=True)
if MODE == "slow":
    time.sleep(60)
if MODE == "fail":
    print("Traceback (most recent call last):\n  ...\ntorch.OutOfMemoryError: CUDA out of memory. Tried to allocate 2.00 GiB", file=sys.stderr)
    print("ERROR: The GPU ran out of memory (2.0 of its 24.0 GB were free). Pandemonium takes a whole recording at once: "
          "an hour needs about 12 GB, a longer one more.", file=sys.stderr)
    sys.exit(1)
if MODE == "crash":
    print("Segmentation fault", file=sys.stderr)
    sys.exit(139)
print("progress 0.50 Transcribing 3 speakers", flush=True)

# Speaker 0 is heard (a cough, say) but says nothing; 1 talks; 2 says "yeah" while 1 is talking,
# then answers, hesitating. Times are on Pandemonium's 80 ms grid.
WORDS = [
    ["so", 0.40, 0.56, 1], ["the", 0.64, 0.72, 1], ["kestrel", 0.80, 1.20, 1], ["yeah", 1.20, 1.44, 2], ["launch", 1.28, 1.60, 1],
    ["moved", 1.68, 1.92, 1], ["to", 2.00, 2.08, 1], ["friday", 2.16, 2.64, 1],
    ["um", 3.20, 3.36, 2], ["friday", 3.44, 3.84, 2], ["works", 3.92, 4.16, 2], ["for", 4.24, 4.32, 2], ["me", 4.40, 4.56, 2],
    ["good", 6.40, 6.64, 1],
]
ACTIVITY = [[0.0, 0.3, 0], [0.3, 2.7, 1], [1.1, 1.5, 2], [3.1, 4.7, 2], [6.3, 6.7, 1]]
result = {
    "version": 1, "speakers": [0, 1, 2], "words": WORDS, "activity": ACTIVITY,
    "meta": {"device": "cuda", "gpu": "Stand-in GPU", "torch": "0.0", "audioSeconds": seconds, "loadSeconds": 0.01, "diarizationSeconds": 0.02,
             "transcriptionSeconds": 0.03, "peakGpuGb": 1.5, "peakGpuReservedGb": 2.0, "models": {"example/model": "0" * 40}},
}
if MODE == "silent":
    result.update(speakers=[], words=[], activity=[])
if MODE == "garbage":
    result["words"] = [["kestrel", "soon", 1.0, 0]]
with open(args["--out"], "w") as f:
    json.dump(result, f)
print("progress 1.00 Done", flush=True)
