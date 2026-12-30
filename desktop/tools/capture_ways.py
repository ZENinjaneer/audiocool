"""Reads one microphone several ways side by side in a headless browser, as the Record page has
read it and reads it now, and prints every few seconds how much sound each got against the time
that passed. Its figures are the ones docs/evaluation/recording.md ("Every sample from the Record
page") gives for the Record page's capture.

    <python> tools/capture_ways.py [--seconds 75] [--late-timers] [--browser chrome|firefox]

The ways, each on a copy of the same track and each with the page's own static/pcm-worklet.js or
static/pcm-reader.js:

- ``old``: the capture node as the page had it, with an output, into a gain of zero, into the
  loudspeakers: an audio graph whose output is silent;
- ``graph``: the capture node without outputs, connected to nothing after it (the page's graph now);
- ``track``: the track read straight in a worker (MediaStreamTrackProcessor, where the browser
  has it: Chrome and Edge), as the page reads the microphone alone now.

Each column is the sound received so far (s) since that way was started, beside the time since
then: a way that keeps up has as much sound as time.

In Chrome the microphone is Chrome's fake one, playing a generated tone (a file in a temporary
folder). ``--late-timers`` starts Chrome's page processes through timer_slack.py, so that their
timers wake up to 15.6 ms late, as Windows' do by default, while the fake microphone, in
another process, keeps time. In Firefox (``--browser firefox``) the microphone is Firefox's own
fake one, and there are no late timers. The browser is muted either way (Chrome's
--mute-audio, Firefox's volume at zero). Linux, for the late timers; the rest anywhere.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
STATIC = TOOLS.parent / "audiocool_desktop" / "static"
sys.path.insert(0, str(TOOLS))

from record_check import Chrome, free_port, late_timers, make_tone_wav, slack_of  # noqa: E402

#: The page: starts the ways and posts what each has got every few seconds to /result.
PAGE = """<!doctype html><meta charset="utf-8"><title>capture ways</title><script>
'use strict';
const q = new URLSearchParams(location.search), SECONDS = Number(q.get('s')), EVERY = Number(q.get('every'));
const say = (what) => fetch('/result', { method: 'POST', body: JSON.stringify(what) });
const t0 = performance.now(), since = () => (performance.now() - t0) / 1000;
function counter(port) {
  const got = { frames: 0, rate: 0, holes: 0, filled: 0, startedS: since() };
  port.onmessage = (e) => {
    const m = e.data;
    if (m.type === 'format') got.rate = m.sampleRate;
    else if (m.type === 'audio') {
      got.frames += m.frames;
      for (const [, frames, fill] of m.holes || []) { got.holes += 1; if (fill) got.filled += frames; }
    }
  };
  return got;
}
async function graph(media, outputs) {
  const ctx = new AudioContext({ latencyHint: 'interactive' });
  await ctx.audioWorklet.addModule('/static/pcm-worklet.js');
  const node = new AudioWorkletNode(ctx, 'pcm-capture', outputs
    ? { numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1] } : { numberOfInputs: 1, numberOfOutputs: 0 });
  const got = counter(node.port);
  const source = ctx.createMediaStreamSource(media);
  if (outputs) source.connect(node).connect(new GainNode(ctx, { gain: 0 })).connect(ctx.destination);
  else source.connect(node);
  if (ctx.state !== 'running') await ctx.resume();
  return got;
}
function track(media) {
  const processor = new MediaStreamTrackProcessor({ track: media.getAudioTracks()[0], maxBufferSize: 200 });
  const worker = new Worker('/static/pcm-reader.js');
  const got = counter(worker);
  worker.postMessage({ type: 'start', readable: processor.readable }, [processor.readable]);
  return got;
}
(async () => {
  try {
    const media = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 2 } });
    const copy = () => new MediaStream([media.getAudioTracks()[0].clone()]);
    const ways = {};
    for (const way of q.get('ways').split(',')) {
      if (way === 'old') ways.old = await graph(copy(), true);
      else if (way === 'graph') ways.graph = await graph(copy(), false);
      else if (way === 'track' && window.MediaStreamTrackProcessor) ways.track = track(copy());
    }
    const browser = { userAgent: navigator.userAgent, trackProcessor: !!window.MediaStreamTrackProcessor };
    for (let i = 1; i * EVERY <= SECONDS; i++) {
      await new Promise((r) => setTimeout(r, i * EVERY * 1000 - (performance.now() - t0)));
      const row = { wallS: since() };
      for (const [k, w] of Object.entries(ways)) row[k] = { soundS: w.rate ? w.frames / w.rate : 0, forS: since() - w.startedS, holes: w.holes, filledS: w.rate ? w.filled / w.rate : 0 };
      await say({ browser, row, last: (i + 1) * EVERY > SECONDS });
    }
  } catch (e) {
    await say({ error: String((e && e.stack) || e), last: true });
  }
})();
</script>"""


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seconds", type=float, default=75)
    p.add_argument("--every", type=float, default=5)
    p.add_argument("--late-timers", action="store_true", help="Chrome's page processes with timers that wake up to 15.6 ms late (Linux)")
    p.add_argument("--browser", choices=("chrome", "firefox"), default="chrome")
    p.add_argument("--ways", default="old,graph,track")
    p.add_argument("--binary", help="the browser to run (default: google-chrome or chromium; firefox)")
    args = p.parse_args()
    results: queue.Queue = queue.Queue()

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a) -> None:
            pass

        def do_GET(self) -> None:
            if self.path.startswith("/ways.html"):
                body = PAGE.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                super().do_GET()

        def do_POST(self) -> None:
            results.put(json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)))))
            self.send_response(204)
            self.end_headers()

    port = free_port()
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Handler, directory=str(STATIC.parent)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://localhost:{port}/ways.html?s={args.seconds}&every={args.every}&ways={args.ways}"
    work = Path(tempfile.mkdtemp(prefix="audiocool-capture-ways-"))
    browser = None
    profiles: list[Path] = []
    try:
        if args.browser == "chrome":
            binary = args.binary or next((b for b in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser") if shutil.which(b)), None)
            if binary is None:
                print("No Chrome or Chromium on the PATH.", file=sys.stderr)
                return 2
            wav = work / "tone.wav"
            make_tone_wav(wav, args.seconds + 60)
            late = late_timers(work / "timer-slack.log") if args.late_timers else ()
            browser = Chrome(wav, work / "chrome", binary, switches=late)
            browser.first.call("Page.navigate", url=url)
            time.sleep(1.0)
            if late:
                print(f"page processes' timer slack: {sorted(set(slack_of(work / 'timer-slack.log')))} ns")
        else:
            # (A Firefox from a snap reaches only its own folder under ~/snap.)
            snap = Path.home() / "snap" / "firefox" / "common"
            profile = Path(tempfile.mkdtemp(prefix="audiocool-capture-ways-", dir=snap if snap.is_dir() else None))
            profiles.append(profile)
            (profile / "user.js").write_text("".join(f'user_pref("{k}", {json.dumps(v)});\n' for k, v in {
                "media.navigator.streams.fake": True, "media.navigator.permission.disabled": True, "media.volume_scale": "0.0",
                "media.autoplay.default": 0, "browser.shell.checkDefaultBrowser": False,
                "datareporting.policy.dataSubmissionEnabled": False, "toolkit.telemetry.reportingpolicy.firstRun": False}.items()))
            browser = subprocess.Popen([args.binary or "firefox", "--headless", "--no-remote", "--profile", str(profile), url],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        printed = False
        while True:
            got = results.get(timeout=args.seconds + 120)
            if "error" in got:
                print("the page failed:", got["error"])
                return 1
            if not printed:
                print(f"{got['browser']['userAgent']}\n(trackProcessor: {got['browser']['trackProcessor']})")
                print("  wall s  " + "  ".join(f"{k + ': sound s / for s':>26}" for k in got["row"] if k != "wallS"))
                printed = True
            row = got["row"]
            print(f"  {row['wallS']:6.2f}  " + "  ".join(
                f"{v['soundS']:9.2f} / {v['forS']:6.2f}" + (f" ({v['holes']} gaps, {v['filledS']:.2f} s filled)" if k == "track" else "")
                for k, v in row.items() if k != "wallS"), flush=True)
            if got.get("last"):
                break
    finally:
        if isinstance(browser, Chrome):
            browser.close()
        elif browser is not None:
            browser.terminate()
            try:
                browser.wait(10)
            except subprocess.TimeoutExpired:
                browser.kill()
        httpd.shutdown()
        for folder in (work, *profiles):
            shutil.rmtree(folder, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
