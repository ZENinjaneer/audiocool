"""Records through the Record page in a real browser, and checks what comes out.

    .venv/bin/python tools/record_check.py [--shots DIR] [--seconds 8]

Starts AudioCool Desktop on a spare port with the fake engines (no models, a library in a
temporary folder), opens its web UI in headless Chrome with a fake microphone that plays a
generated stereo WAV (a 440 Hz tone on the left, 1000 Hz on the right, in bursts), and uses the
page as a person would:

1. the page before a recording (the recorder alone) and while one runs (a strip, the words and
   the notes); a recording with a title, a typed note, a mark, a pause, and another page opened meanwhile;
   then the session it made is looked at: the recording's channels, rate and length, the notes
   and their moments, the live text and the transcript of the job that followed;
2. the sessions made last, listed under the recorder; a recording during which the server is
   killed and started again;
3. the page opened over plain HTTP at this machine's own address, where a browser refuses the
   microphone: it has to say so;
4. a recording whose tab is closed without stopping.

``--shots`` saves screenshots of the page along the way (light, dark and at phone width).
Needs Chrome or Chromium on the PATH; nothing else beyond the app's own environment.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

RATE = 48_000
LEFT_HZ, RIGHT_HZ = 440.0, 1000.0


def make_wav(path: Path, seconds: float) -> None:
    """Stereo, 16-bit: bursts of tone (2.2 s on, 1.1 s off) so that the fake live engine hears phrases."""
    t = np.arange(int(RATE * seconds)) / RATE
    on = (t % 3.3) < 2.2
    left = 0.4 * np.sin(2 * np.pi * LEFT_HZ * t) * on
    right = 0.25 * np.sin(2 * np.pi * RIGHT_HZ * t) * on
    samples = (np.stack([left, right], axis=1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.tobytes())


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("0.0.0.0", 0))
        return s.getsockname()[1]


class Tab:
    """One page of headless Chrome, driven over the DevTools protocol."""

    def __init__(self, ws_url: str):
        from websockets.sync.client import connect

        self.connection = connect(ws_url, max_size=None)
        self.ws = self.connection.__enter__()
        self.next_id = 0
        self.problems: list[str] = []  # what the page's script complained about
        for domain in ("Page", "Runtime", "Log"):
            self.call(f"{domain}.enable")

    def call(self, method: str, **params):
        self.next_id += 1
        self.ws.send(json.dumps({"id": self.next_id, "method": method, "params": params}))
        while True:
            message = json.loads(self.ws.recv(timeout=60))
            if message.get("id") == self.next_id:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message.get("result", {})
            if message.get("method") == "Runtime.exceptionThrown":
                details = message["params"]["exceptionDetails"]
                self.problems.append(details.get("exception", {}).get("description") or details.get("text", "exception"))
            elif message.get("method") == "Runtime.consoleAPICalled" and message["params"]["type"] == "error":
                self.problems.append(" ".join(str(a.get("value", a.get("description", ""))) for a in message["params"]["args"]))

    def js(self, expression: str):
        result = self.call("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in result:
            raise RuntimeError(f"{expression}: {result['exceptionDetails'].get('exception', {}).get('description')}")
        return result["result"].get("value")

    def wait(self, expression: str, timeout: float = 20.0, what: str | None = None):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = self.js(expression)
            if value:
                return value
            time.sleep(0.1)
        raise TimeoutError(f"waited {timeout:.0f} s for {what or expression}; page problems: {self.problems}")

    def size(self, width: int, height: int, mobile: bool = False) -> None:
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=mobile)

    def click(self, selector: str) -> None:
        """A real click in the middle of the element, as the mouse would make it."""
        box = self.wait(f"(() => {{ const e = document.querySelector({selector!r}); if (!e || e.disabled) return null; e.scrollIntoView({{block: 'center'}});"
                        " const r = e.getBoundingClientRect(); return r.width ? {x: r.x + r.width / 2, y: r.y + r.height / 2} : null; })()",
                        what=f"{selector} to be there and enabled")
        for kind in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", type=kind, x=box["x"], y=box["y"], button="left", clickCount=1)

    def type(self, text: str) -> None:
        self.call("Input.insertText", text=text)

    def press_enter(self) -> None:
        for kind in ("keyDown", "keyUp"):
            self.call("Input.dispatchKeyEvent", type=kind, key="Enter", code="Enter", windowsVirtualKeyCode=13, text="\r" if kind == "keyDown" else "")

    def shot(self, path: Path) -> None:
        path.write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))

    def text(self, selector: str) -> str:
        return " ".join((self.js(f"(document.querySelector({selector!r}) || {{textContent: ''}}).textContent") or "").split())


class Chrome:
    """Headless Chrome with a fake microphone that plays ``wav``. It is always muted: nothing a
    page plays reaches this computer's loudspeakers.

    ``prompts`` has it answer the browser's own questions about the microphone by itself. Left
    off, for a check that shares a tab (to which that switch gives a made-up screen instead),
    the microphone has to be allowed with ``allow_microphone``. ``switches`` are further ones."""

    def __init__(self, wav: Path, profile: Path, binary: str, prompts: bool = True, switches: tuple[str, ...] = ()):
        self.process = subprocess.Popen([
            binary, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={profile}",
            "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--hide-scrollbars", "--mute-audio",
            *(["--use-fake-ui-for-media-stream"] if prompts else []), "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={wav}%noloop",
            "--autoplay-policy=no-user-gesture-required", *switches, "about:blank",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        self.port = None
        for line in self.process.stderr:
            found = re.search(r"DevTools listening on ws://127\.0\.0\.1:(\d+)/", line)
            if found:
                self.port = int(found.group(1))
                break
        if self.port is None:
            raise RuntimeError("Chrome didn't start")
        threading.Thread(target=lambda: [None for _ in self.process.stderr], daemon=True).start()  # keep its pipe drained
        pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/list"))
        self.first = Tab(next(p["webSocketDebuggerUrl"] for p in pages if p["type"] == "page"))

    def new_tab(self, url: str) -> tuple[Tab, str]:
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/json/new?{url}", method="PUT")
        page = json.load(urllib.request.urlopen(request))
        return Tab(page["webSocketDebuggerUrl"]), page["id"]

    def close_tab(self, target_id: str) -> None:
        """Closes a tab the way its close button does."""
        urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/close/{target_id}").read()

    def allow_microphone(self, origin: str) -> None:
        """Lets the pages of ``origin`` have the microphone without the browser asking."""
        self.first.call("Browser.grantPermissions", permissions=["audioCapture"], origin=origin)

    def close(self) -> None:
        self.process.terminate()
        try:
            self.process.wait(5)
        except subprocess.TimeoutExpired:
            self.process.kill()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seconds", type=float, default=8.0, help="how long the first recording runs before its pause (default 8)")
    p.add_argument("--shots", help="folder for screenshots of the page along the way")
    p.add_argument("--chrome", default=None, help="the browser to drive (default: google-chrome, chromium or chromium-browser on the PATH)")
    args = p.parse_args()
    binary = args.chrome or next((b for b in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser") if shutil.which(b)), None)
    if binary is None:
        print("No Chrome or Chromium on the PATH.", file=sys.stderr)
        return 2
    shots = Path(args.shots) if args.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)

    import av
    import uvicorn

    from audiocool_desktop import netinfo
    from audiocool_desktop.app import App
    from audiocool_desktop.config import Config
    from audiocool_desktop.summaries import Summaries
    from audiocool_desktop.engines import ModelSpec, Registry
    from audiocool_desktop.engines.fake import FakeEngine, FakeLive
    from audiocool_desktop.server import create_app

    work = Path(tempfile.mkdtemp(prefix="audiocool-record-check-"))
    port = free_port()
    running: dict = {}

    def serve() -> None:
        """Starts the app and its server (again, after ``kill``), on the same port and folders."""
        config = Config(work / "home", library=work / "library")
        config.update(name="Studio PC")  # what the page calls this computer (and what the screenshots show)
        engine = FakeEngine("fake-best", "Fake best", delay_s=1.0)
        app = App(config, Registry([ModelSpec("fake-best", "Fake best", "A stand-in", "cuda", lambda dev: engine)], cuda=False), live=FakeLive(),
                  summaries=Summaries(work / "summaries"))  # its own: never desktop/.cache, where a real summary model may be
        server = uvicorn.Server(uvicorn.Config(create_app(app, port=port), host="0.0.0.0", port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        while not server.started:
            time.sleep(0.05)
        running.update(app=app, server=server, thread=thread)

    def kill() -> None:
        """Stops the server as a killed process stops: the streams' files are let go as they are."""
        app, server = running["app"], running["server"]
        server.should_exit = server.force_exit = True
        running["thread"].join(10)
        manager = app.streams
        manager._stop.set()
        if manager._thread is not None:
            manager._thread.join(5)
        for stream in manager.all():
            stream.writer.abandon()
        manager._streams.clear()
        app.close()

    def audio_of(entry, rec) -> tuple[np.ndarray, int]:
        with av.open(str(entry.folder / rec["file"])) as container:
            stream = container.streams.audio[0]
            return np.concatenate([f.to_ndarray() for f in container.decode(stream)], axis=1), stream.codec_context.sample_rate

    serve()
    wav = work / "microphone.wav"
    make_wav(wav, 600)
    chrome = Chrome(wav, work / "chrome", binary)
    tab = chrome.first
    failures: list[str] = []

    def check(ok: bool, what: str) -> None:
        print(f"  {'ok  ' if ok else 'FAIL'} {what}")
        if not ok:
            failures.append(what)

    def shot(name: str, page: Tab | None = None) -> None:
        if shots:
            (page or tab).shot(shots / f"{name}.png")

    try:
        tab.size(1280, 900)
        tab.call("Page.navigate", url=f"http://localhost:{port}/")
        tab.wait("!!document.querySelector('#rec-main')", what="the Record page")
        print("1. The page, and a recording made with it")
        check(tab.js("location.hash") in ("", "#/"), "the web UI opens on the Record page")
        check(tab.js("document.querySelector('.nav a.active').dataset.nav") == "record", "Record is the active page in the navigation")
        check(tab.js("[...document.querySelectorAll('.nav a')].map(a => a.dataset.nav).join()") == "record,library,jobs,import,pair,settings", "the Library and the other pages are in the navigation")
        check(tab.js("window.isSecureContext") is True, "localhost is a secure context, so the microphone is allowed")
        shown = "((sel) => { const e = document.querySelector(sel); return !!e && !!e.offsetParent; })"
        check(tab.js("document.querySelector('#rec-main').getBoundingClientRect().bottom") < 450 and not tab.js(f"{shown}('.rec-panes')") and not tab.js(f"{shown}('#rec-recent')"),
              "before a recording the page is the recorder alone: the button on the first screen, no empty panes under it")
        shot("1-ready")
        # The microphone can be opened without recording, and another one picked.
        tab.click("#rec-test")
        tab.wait("document.querySelector('.rec-status').textContent.includes('Microphone open')", what="the microphone to open for a test")
        tab.wait("document.querySelectorAll('#rec-mic option').length > 1 && document.querySelector('#rec-mic option:nth-child(2)').textContent.trim() !== ''", what="the microphones to be listed by name")
        names = tab.js("[...document.querySelectorAll('#rec-mic option')].map(o => o.textContent.trim())")
        check(len(names) >= 3, f"the picker lists the microphones ({names})")
        other = tab.js("document.querySelector('#rec-mic option:last-child').value")
        tab.js(f"(() => {{ const s = document.querySelector('#rec-mic'); s.value = {other!r}; s.dispatchEvent(new Event('change', {{bubbles: true}})); }})()")
        tab.wait(f"document.querySelector('#rec-granted').textContent.includes({names[-1]!r})", what="the other microphone to be opened")
        check(True, f"picking another microphone opens that one ({names[-1]})")
        check(tab.js("document.querySelector('#rec-clock').textContent") == "00:00", "testing the microphone records nothing")
        shot("1b-microphone-open")

        tab.click("#rec-title")
        tab.type("Design review")
        tab.click("#rec-main")
        tab.wait("!!document.querySelector('.rec-status .badge.rec')", what="recording to start")
        started = time.monotonic()
        granted = tab.text("#rec-granted")
        print(f"       the page says: {granted}")
        check("The browser gave:" in granted and "two channels" in granted, "the page shows what the browser granted")
        check(tab.text("#rec-main") == "Stop and save" and tab.js("document.querySelectorAll('#recorder button').length") == 2,
              "while it records the one button says what it does now, Stop and save, with Pause beside it")
        check(tab.js(f"{shown}('.rec-panes')") and not tab.js(f"{shown}('#rec-title')") and tab.text("#rec-summary") == "Design review",
              "the words and the notes take the page, and what was set up is a line under the recorder")
        tab.wait("document.querySelectorAll('#rec-lines .line').length > 0", what="live text to appear")
        time.sleep(1.2)
        tab.click("#rec-note")
        tab.type("Decide on the colour")
        typed_at = (time.monotonic() - started) * 1000
        time.sleep(1.5)  # the note is finished later than it was begun
        tab.type(" by Friday")
        tab.press_enter()
        tab.wait("document.querySelectorAll('#rec-notes .note-item').length === 1", what="the note to be listed")
        tab.click("#rec-mark")
        marked_at = (time.monotonic() - started) * 1000
        tab.wait("document.querySelectorAll('#rec-notes .note-item').length === 2", what="the mark to be listed")
        # (The fake microphone's tone comes in bursts, so the meters are watched for a while.)
        levels = tab.js("new Promise((done) => { const top = [0, 0]; const t0 = performance.now(); const look = () => {"
                        " document.querySelectorAll('.meter-fill').forEach((e, i) => { top[i] = Math.max(top[i], parseFloat(e.style.getPropertyValue('--level')) || 0); });"
                        " if (performance.now() - t0 > 3400) done(top); else setTimeout(look, 50); }; look(); })")
        check(tab.js("document.querySelectorAll('.meter-fill').length") == 2 and min(levels) > 50, f"a level meter for each channel, moving ({levels})")
        check(tab.js("document.querySelector('#rec-badge').hidden") is False, "the navigation shows that a recording is running")
        tab.wait("!!document.querySelector('#rec-tail .line.tail') || document.querySelectorAll('#rec-lines .line').length > 1", what="the phrase being said to show")
        tail_colour = tab.js("(() => { const t = document.querySelector('#rec-tail .line-text'), l = document.querySelector('#rec-lines .line-text');"
                             " return t && l ? [getComputedStyle(t).color, getComputedStyle(l).color] : null; })()")
        if tail_colour:
            check(tail_colour[0] != tail_colour[1], f"the phrase still being said is in a lighter colour than the settled lines ({tail_colour[0]} / {tail_colour[1]})")
        shot("2-recording")
        if shots:
            tab.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "dark"}])
            time.sleep(0.5)  # the colours fade from one scheme to the other
            shot("3-recording-dark")
            tab.size(390, 844, mobile=True)
            time.sleep(0.4)
            shot("4-recording-phone-dark")
            tab.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "light"}])
            time.sleep(0.5)
            shot("4-recording-phone")
            tab.size(1280, 900)
            time.sleep(0.4)
        # The recording goes on while another page is open.
        tab.js("location.hash = '#/library'")
        tab.wait("!!document.querySelector('.session-card .badge.rec')", what="the library to show the session as recording")
        shot("5-library-while-recording")
        tab.js("location.hash = '#/'")
        tab.wait("!!document.querySelector('#rec-pause')", what="the Record page to come back, still recording")
        time.sleep(max(args.seconds - (time.monotonic() - started) - 0.3, 0))
        tab.click("#rec-pause")
        tab.wait("document.querySelector('.rec-status').textContent.includes('Paused')", what="the pause")
        recorded = time.monotonic() - started
        clock = tab.text("#rec-clock")
        time.sleep(2.0)
        check(tab.text("#rec-clock") == clock, f"the clock stands still while paused ({clock})")
        shot("6-paused")
        tab.click("#rec-resume")
        tab.wait("!!document.querySelector('#rec-pause')", what="recording to resume")
        resumed = time.monotonic()
        time.sleep(2.0)
        lines_on_page = tab.js("document.querySelectorAll('#rec-lines .line').length")
        tab.click("#rec-main")
        recorded += time.monotonic() - resumed
        tab.wait("location.hash.startsWith('#/session/')", what="the session page after stopping")
        sid = tab.js("location.hash").split("/")[-1]
        tab.wait("!!document.querySelector('#title')", what="the session page to load")
        check(True, f"stopping opened the session page ({sid})")
        shot("7-session-after-stop")

        app = running["app"]
        app.jobs.wait_idle(30)
        tab.wait("document.querySelector('#model-label') && document.querySelector('#model-label').textContent.includes('Fake best')", what="the job's transcript on the session page")
        shot("8-session-transcribed")
        entry = app.library.get(sid)
        session = entry.session
        check(session["title"] == "Design review", f"the session has the title that was typed ({session['title']!r})")
        check(len(session["recordings"]) == 1 and session["recordings"][0]["file"] == "recording-1.m4a", "one recording, recording-1.m4a")
        rec = session["recordings"][0]
        files = sorted(f.name for f in entry.folder.iterdir())
        check(files == ["audiocool-desktop.json", "notes.md", "recording-1.m4a", "session.json"], f"the session folder holds {files}")
        samples, rate = audio_of(entry, rec)
        seconds = samples.shape[1] / rate
        print(f"       audio: {samples.shape[0]} channel(s), {rate} Hz, {seconds:.2f} s (recorded for about {recorded:.2f} s, pause left out); durationMs {rec['durationMs']}")
        # (Taking the screenshots holds headless Chrome's fake microphone up for a moment each time.)
        check(abs(seconds - recorded) < (3.0 if shots else 1.5), "the recording is as long as the time spent recording, the pause not counted")
        check(abs(rec["durationMs"] / 1000 - seconds) < 0.05, "the session gives the recording's length")
        check(samples.shape[0] == 2, "the recording has two channels")
        if samples.shape[0] == 2:
            def tone(ch: int) -> float:
                part = samples[ch, rate:rate * 3]
                return float(np.argmax(np.abs(np.fft.rfft(part))) * rate / len(part))
            check(abs(tone(0) - LEFT_HZ) < 5 and abs(tone(1) - RIGHT_HZ) < 5, f"left and right are the microphone's own ({tone(0):.0f} Hz, {tone(1):.0f} Hz)")
        notes = session["notes"]
        check(len(notes) == 2 and notes[0]["text"] == "Decide on the colour by Friday" and notes[1]["text"] == "★ Marked", f"the note and the mark are in the session ({[n['text'] for n in notes]})")
        if len(notes) == 2:
            check(all(n.get("recId") == rec["id"] for n in notes), "both are linked to the recording")
            print(f"       note at {notes[0]['offsetMs']} ms (typing began about {typed_at:.0f} ms in); mark at {notes[1]['offsetMs']} ms (clicked about {marked_at:.0f} ms in)")
            check(abs(notes[0]["offsetMs"] - typed_at) < 700, "the note is linked to when its typing began, not to when it was finished")
            check(abs(notes[1]["offsetMs"] - marked_at) < 700, "the mark is at the moment it was made")
        check(lines_on_page >= 2, f"live lines were on the page while recording ({lines_on_page})")
        transcript = [seg["t"] for seg in rec.get("transcript") or []]
        check(transcript == ["First half by fake-best.", "Second half by fake-best."] and rec.get("transcriptModel") == "fake-best",
              "the job queued at the end made the transcript, in place of the live text")
        check("- [00:0" in (entry.folder / "notes.md").read_text(), "notes.md lists the notes at their moments")

        print("2. A server that is killed and started again while recording")
        tab.js("location.hash = '#/'")
        tab.wait("!!document.querySelector('#rec-recent .session-card')", what="the sessions made last, under the recorder")
        check(tab.text("#rec-recent .session-title") == "Design review" and tab.js("document.querySelector('#rec-recent .session-card').getAttribute('href')") == f"#/session/{sid}",
              "back on the Record page, the session just made is listed under the recorder, a click away")
        tab.click("#rec-main")
        tab.wait("!!document.querySelector('.rec-status .badge.rec')", what="the second recording to start")
        started = time.monotonic()
        time.sleep(3.0)
        kill()
        tab.wait("!!document.querySelector('.rec-net')", timeout=15, what="the page to say that the server isn't answering")
        check(True, f"the page says so: {tab.text('.rec-net')!r}")
        shot("9-server-gone")
        time.sleep(1.5)
        serve()
        try:
            # (A request the dead server took with it gets no answer; the page gives it up after ten seconds.)
            tab.wait("!document.querySelector('.rec-net')", timeout=45, what="the page to reach the server again")
        except TimeoutError:
            print(f"       the page still says: {tab.text('.rec-net')!r}; {tab.text('#rec-problem')!r}")
            raise
        check(tab.js("!!document.querySelector('.rec-status .badge.rec')"), "it is still recording when the server is back")
        time.sleep(3.0)
        tab.click("#rec-main")
        recorded = time.monotonic() - started
        tab.wait("location.hash.startsWith('#/session/')", what="the session page after stopping")
        sid2 = tab.js("location.hash").split("/")[-1]
        app = running["app"]
        entry = app.library.get(sid2)
        recs = entry.session["recordings"]
        samples, rate = audio_of(entry, recs[0])
        seconds = samples.shape[1] / rate
        print(f"       audio: {seconds:.2f} s in {len(recs)} recording(s), for about {recorded:.2f} s of recording across the restart")
        check(len(recs) == 1 and recs[0]["file"] == "recording-1.m4a", "it is one recording, picked up where the disk said it stopped")
        check(abs(seconds - recorded) < 1.0, "none of it was lost: what the server missed was sent when it came back")

        lan = next((ip for ip in netinfo.lan_addresses() if not ip.startswith("127.")), None) or netinfo._route_source_ip()
        if lan and not lan.startswith("127."):
            print(f"3. Over plain HTTP at this machine's address ({lan}), where a browser refuses the microphone")
            other, target = chrome.new_tab(f"http://{lan}:{port}/")
            other.size(1280, 900)
            other.wait("!!document.querySelector('.rec-alert')", what="the page to say that it can't have the microphone")
            said = other.text(".rec-alert")
            check(other.js("window.isSecureContext") is False, "the page is not a secure context there")
            check("won't give this page the microphone" in said and "HTTPS" in said and "localhost" in said, "it says that the browser won't give it the microphone, and why")
            check("--https-self-signed" in said and f"ssh -L {port}:localhost:{port}" in said and lan in said, "it says what to do: HTTPS on the server, or an SSH tunnel, with this address in both")
            check(other.js("!document.querySelector('#rec-main')") and other.js("document.querySelector('#rec-note').disabled"), "there is no record button to fail silently")
            shot("10-plain-http", other)
            other.js("location.hash = '#/library'")
            other.wait("document.querySelectorAll('.session-card').length >= 2", what="the library there")
            check(True, "the library and the other pages work there as they are")
            check(not other.problems, f"that page's script raised nothing ({other.problems})")
            chrome.close_tab(target)
        else:
            print("3. (skipped: this machine has no address but localhost)")

        print("4. A tab that is closed in the middle of a recording")
        tab.js("location.hash = '#/'")
        tab.click("#rec-main")
        tab.wait("!!document.querySelector('.rec-status .badge.rec')", what="the third recording to start")
        check(not tab.problems, f"the page's script raised nothing in all of this ({tab.problems})")
        time.sleep(2.5)
        stream = app.streams.all()[0]
        pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{chrome.port}/json/list"))
        chrome.close_tab(next(p["id"] for p in pages if p["type"] == "page" and f"localhost:{port}" in p["url"]))
        deadline = time.monotonic() + 10
        while app.streams.busy and time.monotonic() < deadline:
            time.sleep(0.1)
        check(not app.streams.busy, "closing the tab ended the stream at once (not ten minutes later)")
        entry = app.library.get(stream.session_id)
        rec = entry.session["recordings"][0]
        check(rec["file"] == "recording-1.m4a" and 1500 <= rec["durationMs"] <= 4000, f"what was recorded until then is saved ({rec['durationMs']} ms)")
    finally:
        chrome.close()
        try:
            kill()
        except Exception:  # noqa: BLE001 - it is going away anyway
            pass
        shutil.rmtree(work, ignore_errors=True)
    print(f"\n{'FAILED: ' + '; '.join(failures) if failures else 'All of it came out right.'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
