"""Sends a recording through the streams API at the speed it was recorded, and measures how far
the live text runs behind the audio.

    .venv/bin/python tools/live_lag.py tests/data/jfk.m4a                        # a server of its own, real models
    .venv/bin/python tools/live_lag.py meeting.m4a --url http://localhost:8765 --token ABCD2345

Without ``--url`` it starts AudioCool Desktop on a spare port with a library in a temporary
folder and the real engines (the live model is downloaded on first use). With ``--url`` it uses
a server that is running, through the phone API, which is the way to measure a real one (its
GPU, its network). The recording made is left in that server's library.

It waits for the live model to be loaded, then sends the audio a quarter of a second at a time,
on the clock. For every answer it notes how far behind the server says its text is (``lagMs``),
when each phrase first showed as text, and when each line was settled.
"""

from __future__ import annotations

import argparse
import json
import shutil
import socket
import statistics
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import av
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def pcm_of(path: Path) -> tuple[bytes, int, int]:
    """A file's audio as 16-bit PCM at its own rate, with one or two channels."""
    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        rate = stream.codec_context.sample_rate
        channels = min(stream.codec_context.layout.nb_channels, 2)
        resampler = av.AudioResampler(format="s16", layout="stereo" if channels == 2 else "mono", rate=rate)
        parts = [out.to_ndarray().tobytes() for frame in container.decode(stream) for out in resampler.resample(frame)]
        parts += [out.to_ndarray().tobytes() for out in resampler.resample(None)]
    return b"".join(parts), rate, channels


class Api:
    def __init__(self, url: str, token: str):
        self.url, self.token = url.rstrip("/"), token

    def call(self, method: str, path: str, body=None, data: bytes | None = None):
        headers = {"Authorization": f"Bearer {self.token}"}
        if body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        request = urllib.request.Request(self.url + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=120) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("audio", help="an audio file to send as if it were being recorded")
    p.add_argument("--url", help="a running server (default: start one here)")
    p.add_argument("--token", help="its pairing code")
    p.add_argument("--piece", type=float, default=0.25, help="seconds of audio in each request (default 0.25)")
    args = p.parse_args()
    if bool(args.url) != bool(args.token):
        p.error("--url and --token go together")

    sound, rate, channels = pcm_of(Path(args.audio))
    frame = 2 * channels
    seconds = len(sound) / frame / rate
    print(f"{Path(args.audio).name}: {seconds:.1f} s, {rate} Hz, {channels} channel(s)")

    work = app = server = None
    if args.url:
        api = Api(args.url, args.token)
    else:
        import uvicorn

        from audiocool_desktop.app import App
        from audiocool_desktop.config import Config
        from audiocool_desktop.engines import Registry, default_specs
        from audiocool_desktop.server import create_app

        work = Path(tempfile.mkdtemp(prefix="audiocool-live-lag-"))
        config = Config(work / "home", library=work / "library")
        app = App(config, Registry(default_specs()))
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_app(app, port=port), host="127.0.0.1", port=port, log_level="warning"))
        threading.Thread(target=server.run, daemon=True).start()
        while not server.started:
            time.sleep(0.05)
        api = Api(f"http://127.0.0.1:{port}", config.token)

    try:
        status, s = api.call("POST", "/api/v1/streams", {"format": "pcm_s16le", "sampleRate": rate, "channels": channels,
                                                         "source": "live_lag.py", "title": f"Live lag: {Path(args.audio).name}"})
        if status != 201:
            print(f"couldn't start a stream: {status} {s}", file=sys.stderr)
            return 1
        url = f"/api/v1/streams/{s['id']}"
        asked = time.monotonic()
        while s["live"]["state"] == "loading":
            time.sleep(0.5)
            _, s = api.call("PATCH", url)
        if s["live"]["state"] != "ready":
            print(f"no live text on this server: {s['live']}", file=sys.stderr)
            api.call("POST", f"{url}/end")
            return 1
        print(f"live model: {s['live']['model']}, ready {time.monotonic() - asked:.1f} s after the stream was started")
        time.sleep(0.6)  # the server starts hearing the stream on its next round

        piece = int(rate * args.piece) * frame
        lags: list[int] = []
        lines: list[dict] = []
        settled_after: list[float] = []  # for each line: when it was settled, after its last word was said
        first_text_after: list[float] = []  # for each phrase: when its first words showed, after it began
        phrases_seen: set[int] = set()
        slow = 0
        began = time.monotonic()

        def take(answer: dict) -> None:
            now = (time.monotonic() - began) * 1000
            if answer["lagMs"] is not None:
                lags.append(answer["lagMs"])
            for line in answer["lines"]:
                lines.append(line)
                settled_after.append((now - line["e"]) / 1000)
                print(f"  {now / 1000:6.2f} s  settled [{line['s'] / 1000:.2f}-{line['e'] / 1000:.2f}] {line['t']}")
            if answer["buffer"] and answer["bufferStart"] not in phrases_seen:
                phrases_seen.add(answer["bufferStart"])
                first_text_after.append((now - answer["bufferStart"]) / 1000)
                print(f"  {now / 1000:6.2f} s  first text of the phrase from {answer['bufferStart'] / 1000:.2f}: {answer['buffer']}")

        for i in range(0, len(sound), piece):
            due = began + (i + len(sound[i:i + piece])) / frame / rate  # a piece can be sent once it has been "recorded"
            time.sleep(max(due - time.monotonic(), 0))
            sent = time.monotonic()
            status, answer = api.call("PATCH", f"{url}?offset={i}&lines={len(lines)}", data=sound[i:i + piece])
            if status != 200:
                print(f"append refused: {status} {answer}", file=sys.stderr)
                return 1
            slow += time.monotonic() - sent > args.piece
            take(answer)
        # The recording has ended in the middle of whatever was being said: settle it, as a pause does.
        _, answer = api.call("POST", f"{url}/finalize?lines={len(lines)}")
        take(answer)
        _, done = api.call("POST", f"{url}/end")
        print(f"ended: {done['durationMs'] / 1000:.2f} s recorded, job {[j['status'] for j in done['jobs']]}")

        def spread(values: list[float]) -> str:
            if not values:
                return "none"
            ordered = sorted(values)
            return f"median {statistics.median(ordered):.2f}, 90th percentile {ordered[int(0.9 * (len(ordered) - 1))]:.2f}, worst {ordered[-1]:.2f}"

        print("\nHow far the live text ran behind the audio (seconds)")
        print(f"  as the server reports it with each answer (lagMs): {spread([v / 1000 for v in lags])}")
        print(f"  a phrase's first words on screen, after the phrase began: {spread(first_text_after)}")
        print(f"  a line settled, after its last word was said: {spread(settled_after)}")
        print(f"  requests that took longer than the audio they carried: {slow} of {-(-len(sound) // piece)}")
        print("\nLive text:  " + " ".join(line["t"] for line in lines))
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            _, body = api.call("GET", f"/api/v1/sessions/{done['sessionId']}")
            if not any(j["status"] in ("queued", "running") for j in body["jobs"]):
                break
            time.sleep(1)
        rec = next(r for r in body["session"]["recordings"] if r["id"] == done["recordingId"])
        failed = [j["error"] for j in body["jobs"] if j["status"] == "error"]
        print(f"Transcript ({rec.get('transcriptModel')}{', job failed: ' + failed[0] if failed else ''}):  " + " ".join(seg["t"] for seg in rec.get("transcript") or []))
    finally:
        if server is not None:
            server.should_exit = True
            time.sleep(0.3)
            app.close()
            shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
