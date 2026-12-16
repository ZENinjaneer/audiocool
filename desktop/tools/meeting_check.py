"""Records a meeting through the Record page in a real browser, and checks what comes out.

    .venv/bin/python tools/meeting_check.py [--shots DIR]

Starts AudioCool Desktop on a spare port with stand-ins for the models (a library in a temporary
folder) and headless Chrome with two tabs: the Record page, and a "meeting", a page that shows
a drawn video call (tests/standins.py: a tile for each participant with the name on it, the
speaker's outlined). Chrome is told to share that tab without showing its dialog, so the picture
that is recorded is a real capture of a tab. The microphone is Chrome's fake one, playing a
generated WAV in which "you" speak for a while. Then the page is used as a person would:

1. the choice between the microphone and a meeting on screen, and what the page says to choose;
2. a share that comes back without sound: the page says so and offers what can be done;
   cancelling; recording the microphone alone, with the picture;
3. choosing again, and a meeting recorded with its sound: somebody speaks in the meeting, then
   you, then somebody else, with a pause in between. The recording is looked at: who is on
   which channel and when, the picture kept and what was read off it, each mark at its moment
   on the recording's clock, and who is who: your voice, told by the microphone, named "You" on
   the session page, and by your name once one is set in Settings; and what is heard of it on the
   session page: both channels, the meeting or the microphone alone, or as recorded;
4. the tab that is shared is closed in the middle of a recording;
5. the server is killed and started again in the middle of a recording;
6. the meeting's sound alone: the microphone isn't asked for, and the recording is one channel;
7. the microphone alone, with the picture: the share's sound isn't asked for or recorded;
8. what the session page's player starts on for a meeting on two channels (``check_playback``):
   the meeting's sound alone where the microphone has it too, or where that isn't known, both
   where the microphone has only you, what the page says of it, and a choice kept for its
   recording alone;
9. a window shared without sound, then with all the computer's sound (``check_window``): what
   the page says of the sound and of what else is in it, and the notice that most of the sound
   hasn't sounded like speech, shown while the server's live text says so and gone after, and
   with the page not in front, in a silent notification (a stand-in for the browser's) and the
   tab's title; and then a share whose sound is nothing at all, which the page has to say after
   ten seconds, and the title and a notification after thirty.

What it can't do: play sound. Chrome runs muted here, so that nothing comes out of this
computer's loudspeakers, and a muted Chrome hands a page that shares a tab silence in place of
the tab's sound. The check therefore puts a tone made inside the Record page's own audio
graph where the shared sound would be (it wraps the browser's getDisplayMedia), and makes the
share come without sound the same way. A shared window is the tab said to be one, and its
sound the same tone: Chrome on Linux gives a window no sound. The browser's own dialog, its
"Stop sharing" bar, real tab or system sound and echo cancellation against real loudspeakers
are not exercised, nor is the real speech detector on real music (the server's is a stand-in
here; tools/not_speech_check.py measures the real one).

``--shots`` saves screenshots of the page along the way. Needs Chrome or Chromium on the PATH;
nothing else beyond the app's own environment. The browser is driven as in record_check.py.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import shutil
import socketserver
import sys
import tempfile
import threading
import time
import urllib.request
import wave
from pathlib import Path

import numpy as np

DESKTOP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DESKTOP))
sys.path.insert(0, str(DESKTOP / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from record_check import Chrome, Tab, free_port  # noqa: E402

PEOPLE = ["Ada Lovelace", "Grace Hopper", "Alan Turing", "Notetaker Bot"]
ADA, GRACE, ALAN, BOT = PEOPLE
RATE = 48_000
#: The pitch of each voice: yours at the microphone, and two people in the meeting.
YOU_HZ, ADA_HZ, GRACE_HZ = 440.0, 300.0, 600.0
#: When you speak, in seconds after the microphone is opened (the fake microphone plays its file from then).
YOU_FROM, YOU_TO = 15.0, 33.0
#: The size the meeting is drawn at. The tab that shows it is a little larger.
PICTURE = (960, 540)
TITLE = "Drawn meeting"

#: Put into the Record page before its script runs. A muted Chrome gives a page that shares a
#: tab no sound, so the share's sound is made here: a tone, silent until the check has somebody
#: speak (``__meeting.say(pitch)``). With ``__meeting.sound = false`` the share has no sound at
#: all, as a tab shared without its audio hasn't. With ``__meeting.surface`` ('window', 'monitor')
#: the picture's track says it is that, not the tab it is: Chrome on Linux can share a window or
#: the screen, but with no sound, and a window shared with all the computer's sound is a
#: Windows computer's.
WRAP = """(() => {
  const real = navigator.mediaDevices.getDisplayMedia.bind(navigator.mediaDevices);
  const voice = {};
  window.__meeting = { sound: true, asked: [], say(hz) { if (voice.gain) { if (hz) voice.tone.frequency.value = hz; voice.gain.gain.value = hz ? 0.25 : 0; } } };
  navigator.mediaDevices.getDisplayMedia = async (options) => {
    window.__meeting.asked.push(options);
    const media = await real(options);
    window.__meeting.came = { tracks: media.getTracks().map((t) => t.kind), sound: media.getAudioTracks().map((t) => t.getSettings()) };
    const picture = media.getVideoTracks()[0], surface = window.__meeting.surface;
    if (surface && picture) { const settings = picture.getSettings.bind(picture); picture.getSettings = () => ({ ...settings(), displaySurface: surface }); }
    media.getAudioTracks().forEach((t) => { t.stop(); media.removeTrack(t); });
    if (window.__meeting.sound) {
      const ctx = new AudioContext();
      voice.tone = new OscillatorNode(ctx, { frequency: 300 });
      voice.gain = new GainNode(ctx, { gain: 0 });
      const out = new MediaStreamAudioDestinationNode(ctx);
      voice.tone.connect(voice.gain).connect(out);
      voice.tone.start();
      media.addTrack(out.stream.getAudioTracks()[0]);
    }
    return media;
  };
})();"""

#: Put into the page too: a stand-in for the browser's notifications, which keeps what the page
#: asks of it (``__notified``: whether it was asked, and in a click; the notifications made, and
#: whether each was closed). Its permission is 'default' until the page asks, and then granted.
#: With ``__notified.away`` the page doesn't have the focus, as when the meeting's window is in
#: front instead.
NOTIFY = """(() => {
  const seen = window.__notified = { asked: [], made: [], away: false };
  class Notification {
    constructor(title, options = {}) { this.entry = { title, ...options, closed: false }; seen.made.push(this.entry); }
    close() { this.entry.closed = true; }
  }
  Notification.permission = 'default';
  Notification.requestPermission = () => {
    seen.asked.push({ inClick: navigator.userActivation.isActive, shares: window.__meeting ? window.__meeting.asked.length : null });
    Notification.permission = 'granted';
    return Promise.resolve('granted');
  };
  window.Notification = Notification;
  const focus = Document.prototype.hasFocus;
  Document.prototype.hasFocus = function () { return seen.away ? false : focus.call(this); };
})();"""

#: Put into the page too: keeps the audio graph the session page plays a two-channel recording
#: through (``__hearing``), and measures how loud the sound on each channel's way is, as it plays
#: (``__hearing.levels(ms)``: the first channel's, the second's).
HEAR = """(() => {
  const seen = window.__hearing = { ctx: null, gains: [], delays: [] };
  const P = AudioContext.prototype, source = P.createMediaElementSource, gain = P.createGain, delay = P.createDelay;
  P.createMediaElementSource = function (element) { seen.ctx = this; return source.call(this, element); };
  P.createGain = function (...a) { const n = gain.apply(this, a); if (this === seen.ctx) seen.gains.push(n); return n; };
  P.createDelay = function (...a) { const n = delay.apply(this, a); if (this === seen.ctx) seen.delays.push(n); return n; };
  seen.levels = (ms) => new Promise((done) => {
    const taps = seen.delays.map((d) => { const a = seen.ctx.createAnalyser(); a.fftSize = 2048; d.connect(a); return a; });
    const sums = taps.map(() => 0), buf = new Float32Array(2048);
    let n = 0;
    const every = setInterval(() => { taps.forEach((a, i) => { a.getFloatTimeDomainData(buf); sums[i] += buf.reduce((t, v) => t + v * v, 0) / buf.length; }); n += 1; }, 40);
    setTimeout(() => { clearInterval(every); taps.forEach((a, i) => seen.delays[i].disconnect(a)); done(sums.map((t) => Math.sqrt(t / Math.max(n, 1)))); }, ms);
  });
})();"""

MEETING_PAGE = f"""<!doctype html><html><head><meta charset="utf-8"><title>{TITLE}</title>
<style>html, body {{ margin: 0; background: rgb(18, 18, 18); overflow: hidden; }} img {{ display: block; image-rendering: pixelated; }}</style></head>
<body><img id="picture" src="nobody.png">
<script>
const drawn = {{}};
for (const who of ['nobody', 'ada', 'grace']) {{ drawn[who] = new Image(); drawn[who].src = who + '.png'; }}
// (Done once the new picture has been drawn, or after a second: a tab in the background draws nothing.)
window.show = (who) => {{
  const picture = document.getElementById('picture');
  picture.src = drawn[who].src;
  const painted = picture.decode().catch(() => {{}}).then(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
  return Promise.race([painted, new Promise((done) => setTimeout(done, 1000))]).then(() => true);
}};
</script></body></html>"""


def make_wav(path: Path, seconds: float) -> None:
    """The microphone: silence, but for the stretch in which "you" speak, the same on both of its channels."""
    t = np.arange(int(RATE * seconds)) / RATE
    said = 0.4 * np.sin(2 * np.pi * YOU_HZ * t) * ((t >= YOU_FROM) & (t < YOU_TO))
    samples = (np.stack([said, said], axis=1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.tobytes())


def check_playback(app, tab, origin: str, check, shot) -> None:
    """8. What a meeting recorded on two channels starts on in the session page's player, and a
    choice kept for its recording alone. The recordings are streamed into the app as the Record
    page streams them, with the voices of tests/test_channels.py: one whose microphone has the
    meeting's sound too (loudspeakers in the room), one whose microphone has only the person
    recording (headphones), and that one again as an app measured it before it kept how much of
    the meeting is on the microphone."""
    from test_channels import MINE, OTHERS, RATE as STREAM_RATE, meeting as two_channels

    roles = ["recorder", "meeting"]

    def stream(title: str, pcm: np.ndarray) -> tuple[str, str]:
        s = app.streams.create(STREAM_RATE, 2, "Generated meeting", None, title, roles)
        data, step, offset = (np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes(), STREAM_RATE * 4 * 10, 0
        for i in range(0, len(data), step):
            s.append(offset, data[i:i + step])
            offset += len(data[i:i + step])
        app.streams.end(s.id)
        return s.session_id, s.rec_id

    loudspeakers = stream("On loudspeakers", two_channels(64, OTHERS, MINE))
    headphones = stream("With headphones", two_channels(64, OTHERS, MINE, echo=False))
    older = stream("Measured before", two_channels(64, OTHERS, MINE, echo=False))
    app.jobs.wait_idle(120)
    lag = app.library.get(older[0]).sidecar["streams"][older[1]]["lag"]
    app.library.update_stream(*older, lag={"ms": lag["ms"], "bytes": lag["bytes"]})  # as an older app kept it

    def info(where: tuple[str, str]) -> dict:
        with urllib.request.urlopen(f"{origin}/ui/api/sessions/{where[0]}", timeout=30) as answer:
            return next(r for r in json.loads(answer.read())["summary"]["recordings"] if r["id"] == where[1])

    told = {name: info(where)["micHasMeeting"] for name, where in (("loudspeakers", loudspeakers), ("headphones", headphones), ("older", older))}
    check(told == {"loudspeakers": True, "headphones": False, "older": None},
          f"the server says whose microphone has the meeting too, and where that isn't known ({told})")
    picked = "(() => { const s = document.querySelector('#hear'); return s && [s.value, s.querySelector('optgroup').label, s.title]; })()"

    def open_session(where: tuple[str, str], reload: bool = False) -> list:
        tab.js(f"location.hash = '#/session/{where[0]}'")
        if reload:
            tab.js("window.__left = true; location.reload()")
        # (The player is drawn as soon as the audio element is given the recording.)
        tab.wait(f"!window.__left && (document.querySelector('#audio')?.dataset.src || '').endsWith('/{where[1]}') && !!document.querySelector('#hear')",
                 what="the session's choice of what to hear")
        return tab.js(picked)

    def choose(value: str) -> None:
        tab.js(f"(() => {{ const s = document.querySelector('#hear'); s.value = {value!r}; s.dispatchEvent(new Event('change')); }})()")

    tab.js("localStorage.removeItem('ac-hear-by')")
    # A page of its own, so that the audio graph it builds is the one looked at below.
    value, heading, title = open_session(loudspeakers, reload=True)
    check(value == "meeting" and "picked it up too" in heading and "would echo" in title,
          f"on loudspeakers it starts on the meeting's sound alone, and says why ({value}; {heading!r}; {title!r})")
    # Played, the microphone's way is closed and the meeting's open.
    tab.js("document.querySelector('#audio').currentTime = 5")
    tab.click("#play")
    tab.wait("!document.querySelector('#audio').paused && window.__hearing.ctx && window.__hearing.ctx.state === 'running'", what="the recording playing")
    gains = tab.js("window.__hearing.gains.map((g) => Math.round(g.gain.value * 100) / 100)")
    tab.click("#play")
    check(gains == [0, 1], f"and plays it so: the microphone's way closed, the meeting's open ({gains})")
    shot("8-loudspeakers")
    value, heading, title = open_session(headphones)
    check(value == "both" and "only you" in heading and "heard once" in title, f"with headphones it starts on both, and says why ({value}; {heading!r}; {title!r})")
    value, heading, title = open_session(older)
    check(value == "meeting" and "not known" in heading and "isn't known" in title,
          f"measured before that was kept, it starts on the meeting's sound alone, and says so ({value}; {heading!r}; {title!r})")
    # A choice is kept for its recording, and for no other.
    open_session(loudspeakers)
    choose("both")
    check(tab.js(picked)[1:] == ["Chosen. Your microphone picked up the meeting too: it echoes",
                                 "Both, as chosen for this recording. Your microphone also picked up the meeting, so what it picked up is heard twice."],
          f"both, chosen on loudspeakers, is said to have what the microphone picked up twice ({tab.js(picked)})")
    check(open_session(loudspeakers, reload=True)[0] == "both", "the choice is kept for that recording")
    value, heading, _ = open_session(headphones)
    check(value == "both" and "only you" in heading, f"another recording starts where it would have ({value})")
    choose("meeting")
    check(open_session(older)[0] == "meeting" and open_session(loudspeakers)[0] == "both" and open_session(headphones)[0] == "meeting",
          "each recording keeps its own choice, and one not chosen for starts on its own")
    kept = tab.js("JSON.parse(localStorage.getItem('ac-hear-by'))")
    check(kept == {f"{loudspeakers[0]}/{loudspeakers[1]}": "both", f"{headphones[0]}/{headphones[1]}": "meeting"}, f"kept by recording in this browser ({kept})")
    # A measurement that arrives while the recording plays (as its next job adds it) doesn't
    # change what is heard under the person listening; the next visit to its page starts by it.
    first = open_session(older)
    tab.js("document.querySelector('#audio').currentTime = 5")
    tab.click("#play")
    tab.wait("!document.querySelector('#audio').paused && window.__hearing.ctx && window.__hearing.ctx.state === 'running'", what="the recording playing")
    entry = app.library.get(older[0])
    app.channels_of(entry, entry.recording(older[1]))
    tab.wait(f"document.querySelector('#hear optgroup').label !== {first[1]!r}", timeout=20, what="the page told of the measurement")
    value, heading, title = tab.js(picked)
    gains = tab.js("window.__hearing.gains.map((g) => Math.round(g.gain.value * 100) / 100)")
    tab.click("#play")
    check(first[0] == "meeting" and value == "meeting" and gains == [0, 1] and "until opened again" in heading and "the next time it starts on both" in title,
          f"measured while it plays, it goes on with the meeting's sound alone, and says it starts on both next time ({value}, {gains}; {heading!r})")
    open_session(headphones)
    value, heading, _ = open_session(older)
    check(value == "both" and "only you" in heading, f"and the next visit to its page starts on both ({value}; {heading!r})")
    check(not tab.problems, f"the page's script raised nothing ({tab.problems})")


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:  # noqa: D401 - (the check prints what matters)
        pass


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def check_window(app, tab, check, shot, say, record_button, wait_recording, stop_and_open) -> None:
    """A window shared without sound, and then with all the computer's sound, recorded alone (the
    page's stand-in says the tab it shares is a window). The page has to say what the sound is
    and what else is in it, and the session the same. Then the server's live text hears the meeting as music (a
    stand-in detector that takes nothing for speech, and a stretch of 3 s): the page has to show
    the notice that most of the sound hasn't sounded like speech while that holds, and not once
    it has gone; with the page not in front, a silent notification and the tab's title say it too.
    Then nobody speaks, and the share's sound is nothing at all: the page has to say so after ten
    seconds, the title and a notification after thirty, and none of them once there is sound again."""
    from audiocool_desktop.engines import live
    from test_live import NeverSpeech

    tab.js("location.hash = '#/'")
    tab.wait("!!document.querySelector('#rec-main') && !document.querySelector('#rec-main').disabled", what="the Record page again")
    # The meeting's sound alone, so that only the meeting's tone is heard, whatever the fake microphone plays.
    tab.click("#rec-src-meeting")
    tab.wait("document.querySelector('#rec-src-meeting').checked", what="the meeting's sound switched on again")
    tab.click("#rec-src-mic")
    tab.wait("!document.querySelector('#rec-src-mic').checked", what="the microphone switched off")
    tab.js("__meeting.sound = false; __meeting.surface = 'window'")
    record_button()
    tab.wait("!!document.querySelector('.rec-ask')", what="the page to say that the window has no sound")
    said = tab.text(".rec-ask")
    check("You shared a window, and it has no sound" in said and "No browser gives one window's sound by itself" in said and "all the computer's sound" in said,
          f"a window without sound: the page says no browser gives one window's sound, and what Chrome and Edge give on Windows ({said[:160]!r}...)")
    shot("9-window-no-sound")
    tab.js("__meeting.sound = true")
    detector, stretch = app.streams.live._detector, live.NOT_SPEECH_S
    app.streams.live._detector, live.NOT_SPEECH_S = NeverSpeech, 3.0
    try:
        tab.click("#ask-again")
        wait_recording("a window's recording, with all the computer's sound")
        tab.call("Page.bringToFront")
        say(ADA)
        granted = tab.text("#rec-granted")
        print(f"       the page says: {granted}")
        check("a window with all the computer's sound" in granted and "Everything this computer plays is recorded with the meeting" in granted
              and "music, videos, notification sounds" in granted and "browser tab instead" in granted,
              "the page says the window came with all the computer's sound, and that everything the computer plays is recorded")
        check("Everything this computer plays" in tab.js("[...document.querySelectorAll('#rec-granted .rec-kept')].map((e) => e.textContent).join()"),
              "and says it as a warning")
        asked = tab.js("__notified.asked")
        check(len(asked) == 1 and asked[0]["inClick"], f"the browser was asked once for notifications, in a click that started a recording ({asked})")
        tab.js("__notified.away = true")  # (the meeting's window in front, not the page)
        title = tab.js("document.title")
        tab.wait("!!document.querySelector('#rec-sound .rec-not-speech')", timeout=20, what="the notice that most of the sound hasn't sounded like speech")
        notice = tab.text("#rec-sound")
        print(f"       the notice: {notice}")
        check(notice.startswith("For the last 3 seconds, most of the sound hasn't sounded like speech.") and "the transcript can miss words said over it" in notice
              and "everything this computer plays is recorded" in notice, "while the meeting's sound isn't taken for speech, the page says so, and what to check")
        shot("9-not-speech")
        made = tab.js("__notified.made")
        check(len(made) == 1 and made[0]["silent"] is True and made[0]["tag"] == "audiocool-not-speech"
              and made[0]["title"] == "AudioCool: most of the sound isn't speech" and made[0]["body"].startswith("For the last 3 seconds, most of the sound")
              and not made[0]["closed"], f"with the page not in front, one silent notification says so ({made})")
        check(tab.js("document.title") == "⚠ Not speech · " + title, f"and the tab's title starts with a warning ({tab.js('document.title')!r})")
        say(None)
        tab.wait("!document.querySelector('#rec-sound .rec-not-speech')", timeout=20, what="the notice to go once the sound has stopped")
        check(True, "once there is no such sound for a while, the notice goes")
        made = tab.js("__notified.made")
        check(len(made) == 1 and made[0]["closed"] and tab.js("document.title") == title,
              f"and with it the notification and the title's warning ({made}, {tab.js('document.title')!r})")
        # Nobody speaks now, and the share's sound is nothing at all (every sample zero): what a
        # window brings whose meeting plays through a device that isn't the computer's default output.
        silent = "(document.querySelector('#rec-loss') || {textContent: ''}).textContent.includes('completely silent')"
        tab.wait(silent, timeout=25, what="the page to say that the meeting's sound is silent")
        said = " ".join(tab.text("#rec-loss").split())
        print(f"       the page says: {said}")
        check(said.startswith("The meeting's sound has been completely silent for 1") and "If the others are talking, they aren't being recorded." in said
              and "default output device plays" in said and "share the meeting's browser tab instead" in said,
              "after ten seconds of a meeting's sound that is nothing at all, the page says so, and what to check")
        check(tab.js("document.title") == title and len(tab.js("__notified.made")) == 1, "the tab's title and the notifications don't say it yet")
        shot("9-silent")
        tab.wait("document.title.startsWith('⚠ No sound · ')", timeout=40, what="the tab's title to say that the meeting's sound is silent")
        made = tab.js("__notified.made")
        check(tab.js("document.title") == "⚠ No sound · " + title and len(made) == 2 and made[1]["silent"] is True and made[1]["tag"] == "audiocool-silent"
              and made[1]["title"] == "AudioCool: the meeting's sound is silent" and made[1]["body"].startswith("The meeting's sound has been completely silent for 3")
              and "default output device" in made[1]["body"] and not made[1]["closed"],
              f"after thirty seconds the tab's title starts with a warning, and one silent notification says it ({made[1:]})")
        say(ADA)
        tab.wait("!" + silent, timeout=10, what="the notice to go once the meeting has sound again")
        tab.wait(f"document.title.split('⚠ Not speech · ').join('') === {title!r}", timeout=10, what="the title's warning to go")
        check(tab.js("__notified.made")[1]["closed"], "once the meeting has sound again, the notice, the title's warning and the notification go")
        tab.js("__notified.away = false")
        sid = stop_and_open()
    finally:
        app.streams.live._detector, live.NOT_SPEECH_S = detector, stretch
        tab.js("__meeting.surface = null")
    app.jobs.wait_idle(60)
    entry = app.library.get(sid)
    rec = entry.session["recordings"][0]
    source = entry.sidecar["streams"][rec["id"]]["source"]
    check(source == "Browser: a meeting on screen (a window with all the computer's sound), without the microphone", f"the session says what it was recorded from ({source!r})")
    check(not tab.problems, f"the page's script raised nothing ({tab.problems})")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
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
    from PIL import Image

    from audiocool_desktop import screen, screenread
    from audiocool_desktop.app import App
    from audiocool_desktop.config import Config
    from audiocool_desktop.summaries import Summaries
    from audiocool_desktop.engines import ModelSpec, Registry
    from audiocool_desktop.engines.fake import FakeLive
    from audiocool_desktop.server import create_app
    from standins import FakeEmbedder, FakeReader, WordsEngine, meeting_frame

    work = Path(tempfile.mkdtemp(prefix="audiocool-meeting-check-"))
    port = free_port()
    running: dict = {}

    def serve() -> None:
        """Starts the app and its server (again, after ``kill``), on the same port and folders."""
        config = Config(work / "home", library=work / "library")
        config.update(name="Studio PC")
        # A model that writes a word a second and doesn't say who spoke it, as Qwen3-ASR doesn't.
        engine = WordsEngine("fake-best", "Fake best")
        app = App(config, Registry([ModelSpec("fake-best", "Fake best", "A stand-in", "cuda", lambda dev: engine)], cuda=False),
                  live=FakeLive(), reader=FakeReader(PEOPLE), embedder=FakeEmbedder(),
                  summaries=Summaries(work / "summaries"))  # its own: never desktop/.cache, where a real summary model may be
        server = uvicorn.Server(uvicorn.Config(create_app(app, port=port), host="127.0.0.1", port=port, log_level="error"))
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
            if stream.pictures is not None:
                stream.pictures.abandon()
        manager._streams.clear()
        app.close()

    # The meeting: its pictures drawn here, served to the tab that shows them.
    site = work / "meeting"
    site.mkdir()
    for name, who in (("nobody", None), ("ada", ADA), ("grace", GRACE)):
        Image.fromarray(meeting_frame(PEOPLE, who, size=PICTURE, columns=2)).save(site / f"{name}.png")
    (site / "index.html").write_text(MEETING_PAGE)
    meeting_port = free_port()
    pages = _Server(("127.0.0.1", meeting_port), functools.partial(_Quiet, directory=str(site)))
    threading.Thread(target=pages.serve_forever, daemon=True).start()

    serve()
    wav = work / "microphone.wav"
    make_wav(wav, 120)
    # The screen is larger than the tab, so that the tab is captured at its own size; the window
    # leaves room under the picture for the bar Chrome puts on a tab that is being shared.
    chrome = Chrome(wav, work / "chrome", binary, prompts=False,
                    switches=(f"--auto-select-tab-capture-source-by-title={TITLE}", "--screen-info={1920x1080}", f"--window-size={PICTURE[0]},{PICTURE[1] + 180}"))
    origin = f"http://localhost:{port}"

    def ui_get(path: str) -> dict:
        with urllib.request.urlopen(f"{origin}/ui/api{path}", timeout=30) as answer:
            return json.loads(answer.read())

    def ui_put(path: str, body: dict) -> dict:
        request = urllib.request.Request(f"{origin}/ui/api{path}", data=json.dumps(body).encode(), method="PUT",
                                         headers={"X-AudioCool": "1", "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=30) as answer:
            return json.loads(answer.read())

    chrome.allow_microphone(origin)
    tab = chrome.first
    tab.call("Page.addScriptToEvaluateOnNewDocument", source=WRAP)
    tab.call("Page.addScriptToEvaluateOnNewDocument", source=HEAR)
    tab.call("Page.addScriptToEvaluateOnNewDocument", source=NOTIFY)
    failures: list[str] = []
    meeting: dict = {}

    def check(ok: bool, what: str) -> None:
        print(f"  {'ok  ' if ok else 'FAIL'} {what}")
        if not ok:
            failures.append(what)

    def shot(name: str) -> None:
        if shots:
            tab.shot(shots / f"{name}.png")

    def open_meeting() -> None:
        """Opens the tab that shows the meeting (there is one at a time: Chrome shares it by its title)."""
        other, target = chrome.new_tab(f"http://localhost:{meeting_port}/index.html")
        other.wait(f"document.title === {TITLE!r} && document.images[0].complete", what="the drawn meeting")
        meeting.update(tab=other, target=target)

    def say(who: str | None) -> None:
        """Somebody in the meeting speaks (or nobody does): their tile is marked, and their voice is
        the meeting's sound. The mark is waited for until it has been drawn, so that a tab put in
        the background straight after has it in what is shared."""
        meeting["tab"].js(f"show({ {None: 'nobody', ADA: 'ada', GRACE: 'grace'}[who]!r})")
        tab.js(f"__meeting.say({ {None: 0, ADA: ADA_HZ, GRACE: GRACE_HZ}[who] })")

    def audio_of(entry, rec) -> tuple[np.ndarray, int]:
        with av.open(str(entry.folder / rec["file"])) as container:
            stream = container.streams.audio[0]
            return np.concatenate([f.to_ndarray() for f in container.decode(stream)], axis=1), stream.codec_context.sample_rate

    def heard(samples: np.ndarray, rate: int, channel: int, start: float, end: float) -> tuple[float, float]:
        """How loud a channel is between two moments (RMS), and its loudest pitch."""
        part = samples[channel, int(start * rate):int(end * rate)]
        if not len(part):
            return 0.0, 0.0
        return float(np.sqrt(np.mean(part ** 2))), float(np.argmax(np.abs(np.fft.rfft(part))) * rate / len(part))

    def record_button() -> None:
        tab.click("#rec-main")

    def wait_recording(what: str) -> float:
        tab.wait("!!document.querySelector('.rec-status .badge.rec')", what=what)
        return time.monotonic()

    def stop_and_open() -> str:
        tab.click("#rec-main")
        tab.wait("location.hash.startsWith('#/session/')", timeout=40, what="the session page after stopping")
        return tab.js("location.hash").split("/")[-1]

    def reload(ready: str, what: str) -> None:
        """Opens the page again and waits until the new one is `ready` (a script). The mark set
        before the reload is gone only from the new page, so the one about to go can't answer."""
        tab.js("window.__left = true; location.reload()")
        tab.wait(f"!window.__left && ({ready})", what=what)

    shown = "((sel) => { const e = document.querySelector(sel); return !!e && !!e.offsetParent; })"
    playing = "((sel) => { const v = document.querySelector(sel); return !!v && !!v.srcObject && v.videoWidth > 0; })"
    try:
        tab.size(1280, 900)
        tab.call("Page.navigate", url=f"{origin}/")
        tab.wait("!!document.querySelector('#rec-main')", what="the Record page")
        open_meeting()

        print("1. The choice, and what the page says to choose")
        modes = tab.js("[...document.querySelectorAll('.rec-mode')].map((b) => [b.textContent.trim(), b.getAttribute('aria-pressed')])")
        check(modes == [["The microphone", "true"], ["A meeting on screen", "false"]], f"the page offers the microphone or a meeting on screen, the microphone to begin with ({modes})")
        check(not tab.js(f"{shown}('.rec-choose')"), "nothing is said about sharing while the microphone is what is recorded")
        tab.click(".rec-mode[data-mode='meeting']")
        tab.wait(f"{shown}('.rec-choose')", what="what to choose in the browser's dialog")
        said = tab.text("#rec-how")
        check(all(part in said for part in ("A browser tab", "Also share tab audio", "Only that tab's sound is recorded", "the entire screen", "Also share system audio",
                                            "A window or the screen brings everything the computer plays")),
              "before the browser asks, the page says what to choose for the sound to come along: a tab with its audio, or on Windows the whole screen with the system's, "
              "and that a window or the screen brings everything the computer plays")
        check("headphones" in said and "echo cancellation" in said and tab.js("document.querySelector('#rec-phones').checked") is False,
              "it asks about headphones, and says that without them the browser's echo cancellation is used")
        check(tab.text(".rec-you") == "You" and tab.js("!!document.querySelector('#rec-how a[href=\"#/settings\"]')"),
              "it says that your voice is called You in the transcript until your name is set in Settings")
        check(tab.js("[...document.querySelectorAll('#rec-meters .meter-name')].map((e) => e.textContent).join()") == "You,Meeting", "the two levels are called You and Meeting")
        shot("1-meeting-chosen")
        reload("!!document.querySelector('.rec-mode')", what="the page again")
        check(tab.js("document.querySelector('.rec-mode[data-mode=meeting]').getAttribute('aria-pressed')") == "true", "the choice is remembered when the page is opened again")

        print("2. A share that comes back without sound")
        tab.js("__meeting.sound = false")
        record_button()
        tab.wait("!!document.querySelector('.rec-ask')", what="the page to say that the share has no sound")
        asked = tab.js("__meeting.asked[0]")
        check(asked["audio"] == {"echoCancellation": False, "noiseSuppression": False, "autoGainControl": False, "suppressLocalAudioPlayback": False}
              and asked["systemAudio"] == "include" and asked["selfBrowserSurface"] == "exclude",
              f"the browser was asked for the share's sound as it is, the system's included, and not for this tab ({json.dumps(asked)})")
        came = tab.js("__meeting.came")
        print(f"       Chrome shared: {came['tracks']}; its sound track: {json.dumps(came['sound'])}")
        check(came["tracks"].count("video") == 1, "Chrome shared the meeting's tab without showing its dialog")
        said = tab.text(".rec-ask")
        check("You shared a browser tab, and it has no sound" in said and "Also share tab audio" in said, f"the page says what was shared and that it has no sound ({said[:80]!r}...)")
        check([b.strip() for b in tab.js("[...document.querySelectorAll('.rec-ask button')].map((b) => b.textContent)")] == ["Choose again", "Record the microphone alone, with this picture", "Cancel"],
              "it offers to choose again, to go on with the microphone alone, or to leave it")
        tab.wait(f"{playing}('#rec-ask-view')", what="a view of what was shared")
        check(True, "it shows what was shared")
        check(tab.js("document.querySelector('#rec-main').disabled") is True and tab.js("document.querySelector('#rec-clock').textContent") == "00:00", "nothing is recorded while it asks")
        shot("2-no-sound")
        tab.click("#ask-cancel")
        tab.wait("!document.querySelector('.rec-ask') && document.querySelector('.rec-status').textContent.includes('Not recording')", what="the question to go away")
        check(running["app"].library.entries() == [], "cancelling leaves nothing behind")
        record_button()
        tab.wait("!!document.querySelector('.rec-ask')", what="the question again")
        tab.click("#ask-mic")
        started = wait_recording("the recording of the microphone alone")
        tab.wait(f"{playing}('#rec-view')", what="the view of what is shared, beside the levels")
        granted = tab.text("#rec-granted")
        print(f"       the page says: {granted}")
        check("without sound" in granted and "The recording is the microphone alone." in granted, "the page says that this recording is the microphone alone")
        check(tab.js("[...document.querySelectorAll('#rec-meters .meter-name')].map((e) => e.textContent).join()") == "L,R", "its levels are the microphone's two channels")
        time.sleep(4.0)
        sid = stop_and_open()
        app = running["app"]
        app.jobs.wait_idle(30)
        entry = app.library.get(sid)
        rec = entry.session["recordings"][0]
        samples, rate = audio_of(entry, rec)
        about = entry.sidecar["streams"][rec["id"]]
        check(samples.shape[0] == 2 and "channelRoles" not in about and entry.channel_roles(rec["id"]) is None, "it is a recording of the microphone's channels, which are not said to be anybody's")
        check("without its sound" in about["source"], f"the session says what it was recorded from ({about['source']!r})")
        kept = entry.screen_info(rec["id"])
        check(kept is not None and abs(kept["frames"] - 2 * rec["durationMs"] / 1000) <= 3, f"the picture was kept with it ({kept and kept['frames']} frames for {rec['durationMs']} ms)")

        print("3. A meeting recorded with its sound")
        tab.js("location.hash = '#/'")
        tab.wait("!!document.querySelector('#rec-main') && !document.querySelector('#rec-main').disabled", what="the Record page again")
        tab.click("#rec-title")
        tab.type("Weekly sync")
        record_button()
        tab.wait("!!document.querySelector('.rec-ask')", what="the question once more")
        tab.js("__meeting.sound = true")
        tab.click("#ask-again")
        started = wait_recording("the meeting's recording, after choosing again")
        opened = started  # (the microphone was opened a moment before: its file plays from then)
        say(ADA)
        ada_from = time.monotonic() - started
        # Chrome goes to the tab that is shared, as it does for a person: the Record page is in
        # the background for most of this, where a page isn't drawn and its timers run seldom.
        check(tab.js("document.visibilityState") == "hidden" and meeting["tab"].js("document.visibilityState") == "visible",
              "Chrome shows the tab that is shared, and the Record page records on in the background")
        tab.call("Page.bringToFront")  # ...and is looked at now and then, as now
        tab.wait(f"{playing}('#rec-view')", what="the view of what is shared")
        view = tab.js("(() => { const v = document.querySelector('#rec-view'); const r = v.getBoundingClientRect(); return [v.videoWidth, v.videoHeight, Math.round(r.width), Math.round(r.height)]; })()")
        check(view[0] == PICTURE[0] and view[1] >= PICTURE[1] and 0 < view[2] <= 160, f"a small view of what is being captured is on the page ({view[0]} x {view[1]}, shown {view[2]} x {view[3]})")
        check(tab.js("[...document.querySelectorAll('#rec-meters .meter-name')].map((e) => e.textContent).join()") == "You,Meeting", "a level for each channel, called You and Meeting")
        granted = tab.text("#rec-granted")
        print(f"       the page says: {granted}")
        check("a browser tab" in granted and "with its sound" in granted and "You are on the first channel, the meeting on the second." in granted, "the page says what was shared and what the two channels are")
        check("echo cancellation" in granted, "and what was done about the meeting's sound reaching the microphone")
        check(tab.text("#rec-main") == "Stop and save" and tab.js("document.querySelectorAll('#recorder button').length") == 2 and tab.text("#rec-summary") == "Weekly sync",
              "the recorder is the strip it is for any recording: Stop and save, Pause, the title")
        levels = "new Promise((done) => { const top = [0, 0]; const t0 = performance.now(); const look = () => {" \
                 " document.querySelectorAll('.meter-fill').forEach((e, i) => { top[i] = Math.max(top[i], parseFloat(e.style.getPropertyValue('--level')) || 0); });" \
                 " if (performance.now() - t0 > 1500) done(top); else setTimeout(look, 50); }; look(); })"
        ada_levels = tab.js(levels)
        check(ada_levels[1] > 50 and ada_levels[0] < 20, f"while somebody in the meeting speaks, the meeting's level moves and yours doesn't ({ada_levels})")
        tab.wait("document.querySelectorAll('#rec-lines .line').length > 0 || !!document.querySelector('#rec-tail .line')", what="live text of the meeting")
        tab.click("#rec-note")
        tab.type("Ada has the numbers")
        tab.press_enter()
        tab.wait("document.querySelectorAll('#rec-notes .note-item').length === 1", what="the note")
        shot("3-recording-a-meeting")
        meeting["tab"].call("Page.bringToFront")  # back in the meeting
        time.sleep(max(11.0 - (time.monotonic() - started), 0))
        say(None)
        ada_to = time.monotonic() - started
        time.sleep(1.0)
        tab.call("Page.bringToFront")
        # A pause: nothing is recorded, and no picture is taken. The clock of the recording stands still.
        tab.click("#rec-pause")
        tab.wait("document.querySelector('.rec-status').textContent.includes('Paused')", what="the pause")
        paused_at = time.monotonic()
        time.sleep(0.5)
        stream = running["app"].streams.all()[0]
        frames_then, clock = stream.pictures.count, tab.text("#rec-clock")
        time.sleep(2.0)
        check(stream.pictures.count == frames_then and tab.text("#rec-clock") == clock, f"while paused the clock stands still and no picture is sent ({clock}, {frames_then} so far)")
        check(tab.js(f"{playing}('#rec-view')"), "the view still shows what is shared")
        tab.click("#rec-resume")
        tab.wait("!!document.querySelector('#rec-pause')", what="recording to resume")
        pause = time.monotonic() - paused_at
        # You speak (the microphone's file has you speak from 15 s to 33 s after it was opened).
        time.sleep(max(YOU_FROM + 3.0 - (time.monotonic() - opened), 0))
        you_levels = tab.js(levels)
        check(you_levels[0] > 50 and you_levels[1] < 20, f"while you speak, your level moves and the meeting's doesn't ({you_levels})")
        clock = tab.text("#rec-clock")
        check(abs(int(clock[:2]) * 60 + int(clock[3:]) - (time.monotonic() - started - pause)) < 2, f"the clock shows the time recorded, the pause left out ({clock})")
        meeting["tab"].call("Page.bringToFront")  # and the rest of it with the meeting in front
        time.sleep(max(YOU_TO + 1.5 - (time.monotonic() - opened), 0))
        check("completely silent" not in tab.text("#rec-loss"),
              "a tab that has had sound isn't said to be silent while nobody in the meeting speaks (nothing has come from it since the pause)")
        say(GRACE)
        grace_from = time.monotonic() - started - pause
        time.sleep(11.0)
        say(None)
        grace_to = time.monotonic() - started - pause
        time.sleep(1.5)
        check(tab.js("document.visibilityState") == "hidden", "the Record page was in the background for the rest of it")
        recorded = time.monotonic() - started - pause
        sid = stop_and_open()
        tab.wait("!!document.querySelector('#title')", what="the session page to load")
        app = running["app"]
        app.jobs.wait_idle(60)
        entry = app.library.get(sid)
        rec = entry.session["recordings"][0]
        rid = rec["id"]
        you_from, you_to = YOU_FROM - pause, YOU_TO - pause  # on the recording's clock, give or take the moment between opening and starting
        print(f"       on the recording's clock: Ada {ada_from:.1f}-{ada_to:.1f} s, you about {you_from:.1f}-{you_to:.1f} s, Grace {grace_from:.1f}-{grace_to:.1f} s; {recorded:.1f} s recorded, a pause of {pause:.1f} s left out")
        files = sorted(f.name for f in entry.folder.iterdir())
        check(files == ["audiocool-desktop.json", "notes.md", "recording-1.m4a", "screen-1.mp4", "session.json"], f"the session folder holds {files}")
        check(entry.session["title"] == "Weekly sync" and [n["text"] for n in entry.session["notes"]] == ["Ada has the numbers"], "the session has its title and the note")
        samples, rate = audio_of(entry, rec)
        seconds = samples.shape[1] / rate
        print(f"       audio: {samples.shape[0]} channel(s), {rate} Hz, {seconds:.2f} s")
        check(samples.shape[0] == 2 and abs(seconds - recorded) < 1.5, "two channels, as long as the time spent recording, the pause not counted")
        about = entry.sidecar["streams"][rid]
        check(about.get("channelRoles") == ["recorder", "meeting"] and entry.channel_roles(rid) == ["recorder", "meeting"], f"the recording says what its channels are ({about.get('channelRoles')})")
        check("a browser tab with its sound" in about["source"], f"and what it was recorded from ({about['source']!r})")
        for name, channel, start, end, pitch in (("Ada", 1, ada_from + 1, ada_to - 1, ADA_HZ), ("you", 0, you_from + 1.5, you_to - 1.5, YOU_HZ), ("Grace", 1, grace_from + 1, grace_to - 1, GRACE_HZ)):
            level, hz = heard(samples, rate, channel, start, end)
            other, _ = heard(samples, rate, 1 - channel, start, end)
            check(level > 0.05 and abs(hz - pitch) < 8 and other < 0.01,
                  f"{name}: on the {'microphone' if channel == 0 else 'meeting'}'s channel and not on the other ({hz:.0f} Hz at {level:.3f}; the other channel {other:.4f})")
        kept = entry.screen_info(rid)
        print(f"       picture: {kept and {k: kept[k] for k in ('width', 'height', 'frames', 'bytes')}}, made of {kept and kept['source']}")
        check(kept is not None and kept["width"] == PICTURE[0] and kept["height"] >= PICTURE[1] and abs(kept["frames"] - 2 * seconds) <= 3,
              "the picture was kept at the tab's own size, two frames a second, to the end of the recording")
        jobs = [(j["kind"], j["status"]) for j in app.jobs.for_session(sid) if j["kind"] in ("transcribe", "screen")]
        check(jobs == [("transcribe", "done"), ("screen", "done")], f"the recording was transcribed and its screen read without asking ({jobs})")
        read = entry.screen_read(rid) or {}
        check(read.get("detector") == "google-meet" and [t["name"] for t in read.get("tiles", [])][:2] in ([ADA, GRACE], [GRACE, ADA]) and sorted(t["name"] for t in read["tiles"]) == sorted(PEOPLE),
              f"the meeting was found on the screen and all four names read off its tiles ({[t['name'] for t in read.get('tiles', [])]})")
        for name, start, end in ((ADA, ada_from, ada_to), (GRACE, grace_from, grace_to)):
            marked = next((t["marked"] for t in read.get("tiles", []) if t["name"] == name), [])
            first, last = (marked[0][0] / 1000, marked[-1][1] / 1000) if marked else (-1, -1)
            check(bool(marked) and abs(first - start) < 1.5 and abs(last - end) < 1.5,
                  f"{name}'s tile is marked from {first:.1f} s to {last:.1f} s of the recording: when she spoke, the pause not having moved it")
        detector = screenread.GoogleMeet()
        picture = screen.frame_at(entry.folder / kept["file"], int((grace_from + 3) * 1000))
        check(picture is not None and [tile.marked for tile in detector.tiles(picture)] == [False, True, False, False], "a frame out of the copy shows the meeting as it was then")
        # Who is who: the voice on the microphone alone is yours, and so are the words said on it.
        detail = ui_get(f"/sessions/{sid}")
        voices = detail["who"]["voices"]
        print(f"       voices: {[(v, w['name'], w['source']) for v, w in voices.items()]}")
        yours = [v for v, w in voices.items() if w["source"] == "microphone"]
        check(len(yours) == 1 and voices[yours[0]]["name"] == "You" and "on the microphone of the person recording" in voices[yours[0]]["why"],
              "one voice is named You, from the microphone, and says why")
        # Each word, with when it was said and whose it is.
        said = [((line["s"] + at) / 1000, voice) for line, voice in zip(detail["session"]["recordings"][0]["transcript"], detail["speakers"][rid])
                for at in line.get("w") or [0]]
        mine = [voice for at, voice in said if you_from + 1.5 <= at <= you_to - 1.5]
        theirs = [voice for at, voice in said if ada_from + 1 <= at <= ada_to - 1 or grace_from + 1 <= at <= grace_to - 1]
        check(bool(yours) and len(mine) >= 10 and set(mine) == {int(yours[0])} and int(yours[0]) not in theirs,
              f"what you said is that voice's, and nothing Ada or Grace said is ({len(mine)} words of yours, {len(theirs)} of theirs)")
        tab.wait("document.querySelector('#model-label') && document.querySelector('#model-label').textContent.includes('Fake best')", what="the transcript on the session page")
        heads = "[...document.querySelectorAll('.turn-head .who')].map((b) => b.textContent.trim())"
        tab.wait(f"{heads}.includes('You')", what="your voice named in the transcript")
        print(f"       the transcript's speakers, turn by turn: {tab.js(heads)}")
        check(True, "the transcript on the page names your voice You")
        shot("4-session")
        # What is heard of it: both channels together, one of them in both ears, or as recorded.
        tab.wait("!!document.querySelector('#hear')", what="the choice of what to hear")
        offered = tab.js("[...document.querySelectorAll('#hear option')].map((o) => [o.value, o.textContent])")
        about = next(r for r in ui_get(f"/sessions/{sid}")["summary"]["recordings"] if r["id"] == rid)
        lag, has = about["channelLag"], about["micHasMeeting"]
        check(offered == [["both", "Both, in step"], ["meeting", "The meeting"], ["mic", "The microphone"], ["recorded", "As recorded"]]
              and tab.js("document.querySelector('#hear').value") == "both" and lag == {"ms": None} and has is False,
              f"the player offers both channels, each alone, or as recorded; both to begin with, as the microphone has only you ({lag}, {has})")

        def hear(choice: str, at: float) -> list[float]:
            """Chooses what to hear, plays a second from ``at`` s, and says how loud each channel's way was."""
            tab.js(f"(() => {{ const s = document.querySelector('#hear'); s.value = {choice!r}; s.dispatchEvent(new Event('change')); }})()")
            tab.js(f"document.querySelector('#audio').currentTime = {at}")
            if tab.js("document.querySelector('#audio').paused"):
                tab.click("#play")
            tab.wait("!document.querySelector('#audio').paused && window.__hearing.ctx && window.__hearing.ctx.state === 'running'", what="the recording playing")
            return [round(v, 4) for v in tab.js("window.__hearing.levels(900)")]

        ada_mid, you_mid = (ada_from + ada_to) / 2 - 0.5, (you_from + you_to) / 2 - 0.5
        meeting_only, mic_only = hear("meeting", ada_mid), hear("mic", you_mid)
        both = hear("both", ada_mid)
        gains = tab.js("window.__hearing.gains.map((g) => Math.round(g.gain.value * 100) / 100)")
        recorded_way = hear("recorded", ada_mid)
        tab.click("#play")
        print(f"       each channel's way (microphone, meeting): the meeting {meeting_only}, the microphone {mic_only}, both {both} at {gains}, as recorded {recorded_way}")
        check(meeting_only[1] > 0.05 and meeting_only[0] < 0.002 and mic_only[0] > 0.05 and mic_only[1] < 0.002,
              "the meeting alone is the meeting's channel while Ada speaks, the microphone alone yours while you do")
        check(both[1] > 0.03 and gains == [0.7, 0.7] and max(recorded_way) < 0.002,
              "both are heard together, and as recorded the two go by the browser's own way, one in each ear")
        reload("!!document.querySelector('#hear')", what="the session page again")
        check(tab.js("document.querySelector('#hear').value") == "recorded", "the choice is kept for that recording")
        tab.js("(() => { const s = document.querySelector('#hear'); s.value = 'both'; s.dispatchEvent(new Event('change')); })()")
        # A name set in Settings is used from then on, here too.
        ui_put("/settings", {"yourName": "Sam Osei"})
        reload(f"{heads}.includes('Sam Osei') && !{heads}.includes('You')", what="your voice under the name set")
        check(True, "once your name is set, the session's transcript calls your voice by it")
        tab.js("location.hash = '#/'")
        tab.wait("!!document.querySelector('.rec-mode')", what="the Record page")
        reload("!!document.querySelector('.rec-you')", what="the Record page again")
        check(tab.text(".rec-you") == "Sam Osei", "and the Record page says your voice is called by it")
        ui_put("/settings", {"yourName": None})
        check(not tab.problems, f"the page's script raised nothing in all of this ({tab.problems})")

        print("4. The tab that is shared is closed in the middle of a recording")
        tab.js("location.hash = '#/'")
        tab.wait("!!document.querySelector('#rec-main') && !document.querySelector('#rec-main').disabled", what="the Record page again")
        record_button()
        started = wait_recording("another recording")
        say(ADA)
        time.sleep(4.0)
        chrome.close_tab(meeting["target"])
        tab.wait("location.hash.startsWith('#/session/')", timeout=40, what="the recording to be stopped and saved, and its session opened")
        ended = time.monotonic() - started
        sid = tab.js("location.hash").split("/")[-1]
        app.jobs.wait_idle(60)
        entry = app.library.get(sid)
        rec = entry.session["recordings"][0]
        check(not app.streams.busy and rec["file"] == "recording-1.m4a" and abs(rec["durationMs"] / 1000 - ended) < 2.0,
              f"closing the shared tab stopped the recording and saved it ({rec['durationMs']} ms, {ended:.1f} s after it began)")
        kept = entry.screen_info(rec["id"])
        check(kept is not None and kept["frames"] >= 6, f"with its picture ({kept and kept['frames']} frames)")
        check(tab.js("document.querySelector('.rec-status') === null || true") and not tab.problems, f"and the page raised nothing ({tab.problems})")

        print("5. The server is killed and started again in the middle of a recording")
        open_meeting()
        tab.js("location.hash = '#/'")
        tab.wait("!!document.querySelector('#rec-main') && !document.querySelector('#rec-main').disabled", what="the Record page again")
        record_button()
        started = wait_recording("a third recording")
        for who in (ADA, None, GRACE):
            say(who)
            time.sleep(1.2)
        kill()
        for who in (ADA, None, GRACE, None):  # the meeting goes on while the server is away
            say(who)
            time.sleep(1.0)
        serve()
        tab.wait("!document.querySelector('.rec-net')", timeout=45, what="the page to reach the server again")
        for who in (ADA, None, GRACE):
            say(who)
            time.sleep(1.2)
        recorded = time.monotonic() - started
        sid = stop_and_open()
        app = running["app"]
        app.jobs.wait_idle(60)
        entry = app.library.get(sid)
        rec = entry.session["recordings"][0]
        kept = entry.screen_info(rec["id"])
        print(f"       {rec['durationMs']} ms recorded over {recorded:.1f} s; picture: {kept and kept['frames']} frames made of {kept and kept['source']['pictures']} pictures")
        check(abs(rec["durationMs"] / 1000 - recorded) < 1.5, "the recording is whole across the restart")
        check(kept is not None and abs(kept["frames"] - 2 * rec["durationMs"] / 1000) <= 3, "and so is its picture, to the end")
        # The marks changed every second or so, also while the server was away: the pictures of
        # that time were held in the tab and sent afterwards, so the copy has those changes too.
        detector = screenread.GoogleMeet()
        marks = []
        for _, image in screen.frames(entry.folder / kept["file"]):
            marked = [tile.marked for tile in detector.tiles(image)]
            marks.append("ada" if marked[:1] == [True] else "grace" if marked[1:2] == [True] else "-")
        changes = sum(1 for a, b in zip(marks, marks[1:]) if a != b)
        print(f"       who is marked, frame by frame: {' '.join(marks)}")
        check(changes >= 8, f"the picture shows what happened while the server was away ({changes} changes of who is marked, of 9)")
        check(not tab.problems, f"the page's script raised nothing ({tab.problems})")

        print("6. The meeting's sound alone")
        tab.js("location.hash = '#/'")
        tab.wait("!!document.querySelector('#rec-main') && !document.querySelector('#rec-main').disabled", what="the Record page again")
        switches = "[...document.querySelectorAll('.rec-source input')].map((i) => [i.id, i.checked, i.disabled])"
        check(tab.js(switches) == [["rec-src-mic", True, False], ["rec-src-meeting", True, False]],
              f"a meeting has a switch for your microphone and one for the meeting's sound, both on to begin with ({tab.js(switches)})")
        tab.click("#rec-src-mic")
        tab.wait("!document.querySelector('#rec-src-mic').checked", what="the microphone switched off")
        check(tab.js(switches) == [["rec-src-mic", False, False], ["rec-src-meeting", True, True]], "the meeting's sound, left on alone, can't be switched off")
        check(tab.js(f"{shown}('.rec-alone')") and not tab.js("!!document.querySelector('#rec-phones')") and not tab.js("!!document.querySelector('.rec-you')"),
              "the page says your microphone isn't opened, and asks nothing about headphones")
        check(tab.js("[...document.querySelectorAll('#rec-meters .meter-name')].map((e) => e.textContent).join()") == "Meeting", "one level, the meeting's")
        # The page's own asking for a microphone, counted from here on.
        tab.js("(() => { const real = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices); window.__mics = 0;"
               " navigator.mediaDevices.getUserMedia = (wanted) => { window.__mics += 1; return real(wanted); }; })()")
        record_button()
        started = wait_recording("a recording of the meeting alone")
        say(ADA)
        time.sleep(3.0)
        say(None)
        time.sleep(1.0)
        granted = tab.text("#rec-granted")
        check("the meeting's sound alone" in granted and "and the microphone" not in granted, f"the page says the recording is the meeting's sound alone ({granted[:120]!r}...)")
        check(tab.js("[...document.querySelectorAll('#rec-meters .meter-name')].map((e) => e.textContent).join()") == "Meeting", "and shows its one level while it records")
        recorded = time.monotonic() - started
        sid = stop_and_open()
        app = running["app"]
        app.jobs.wait_idle(60)
        entry = app.library.get(sid)
        rec = entry.session["recordings"][0]
        about = entry.sidecar["streams"][rec["id"]]
        samples, rate = audio_of(entry, rec)
        level, hz = heard(samples, rate, 0, 0.5, 2.5)
        print(f"       {samples.shape[0]} channel(s), {samples.shape[1] / rate:.1f} s of {recorded:.1f} s; Ada {hz:.0f} Hz at {level:.3f}; from {about['source']!r}")
        check(tab.js("window.__mics") == 0, "the microphone was never asked for")
        check(samples.shape[0] == 1 and "channelRoles" not in about and entry.channel_roles(rec["id"]) is None and "without the microphone" in about["source"],
              "the recording is one channel, said to be the meeting without the microphone")
        check(level > 0.05 and abs(hz - ADA_HZ) < 8, "and it is the meeting's sound: Ada, while she spoke")
        kept = entry.screen_info(rec["id"])
        check(kept is not None and kept["frames"] >= 6, f"with its picture ({kept and kept['frames']} frames)")
        tab.wait("!!document.querySelector('#player .play-btn')", what="the session page's player")
        check(not tab.js("!!document.querySelector('#hear')"), "its player has no channels to choose between")
        check(not tab.problems, f"the page's script raised nothing ({tab.problems})")

        print("7. The microphone alone, with the picture")
        tab.js("location.hash = '#/'")
        tab.wait("!!document.querySelector('#rec-main') && !document.querySelector('#rec-main').disabled", what="the Record page again")
        tab.click("#rec-src-mic")
        tab.wait("document.querySelector('#rec-src-mic').checked", what="the microphone switched on again")
        tab.click("#rec-src-meeting")
        tab.wait("!document.querySelector('#rec-src-meeting').checked", what="the meeting's sound switched off")
        check(tab.js(switches) == [["rec-src-mic", True, True], ["rec-src-meeting", False, False]], "the microphone, left on alone, can't be switched off")
        check(tab.js(f"{shown}('.rec-mic-only')") and not tab.js("!!document.querySelector('#rec-phones')"), "the page says the meeting's sound isn't recorded, and asks nothing about headphones")
        check(tab.js("[...document.querySelectorAll('#rec-meters .meter-name')].map((e) => e.textContent).join()") == "L,R", "its levels are the microphone's two channels")
        tab.js("window.__mics = 0")
        record_button()
        started = wait_recording("a recording of the microphone alone")
        say(ADA)
        time.sleep(3.0)
        say(None)
        time.sleep(1.0)
        granted = tab.text("#rec-granted")
        check("its sound not recorded" in granted and "The recording is the microphone alone." in granted, f"the page says the share's sound isn't recorded ({granted[:120]!r}...)")
        check(tab.js("window.__meeting.asked[window.__meeting.asked.length - 1].audio") is False, "the browser was asked for the picture without sound")
        sid = stop_and_open()
        app = running["app"]
        app.jobs.wait_idle(60)
        entry = app.library.get(sid)
        rec = entry.session["recordings"][0]
        about = entry.sidecar["streams"][rec["id"]]
        samples, rate = audio_of(entry, rec)
        ada = max(heard(samples, rate, ch, 0.5, 2.5)[0] for ch in range(samples.shape[0]))
        print(f"       {samples.shape[0]} channel(s); while Ada spoke {ada:.4f}; from {about['source']!r}")
        check(tab.js("window.__mics") == 1 and samples.shape[0] == 2 and "channelRoles" not in about and "its sound not recorded" in about["source"],
              "the recording is the microphone's two channels, said to be without the meeting's sound")
        check(ada < 0.01, "and nothing of the meeting is in it")
        kept = entry.screen_info(rec["id"])
        check(kept is not None and kept["frames"] >= 6, f"with its picture ({kept and kept['frames']} frames)")
        check(not tab.problems, f"the page's script raised nothing ({tab.problems})")

        print("8. What a meeting on two channels starts on, and a choice kept for its recording")
        check_playback(running["app"], tab, origin, check, shot)

        print("9. A window, with all the computer's sound, and sound that isn't speech")
        check_window(running["app"], tab, check, shot, say, record_button, wait_recording, stop_and_open)
    finally:
        chrome.close()
        pages.shutdown()
        try:
            kill()
        except Exception:  # noqa: BLE001 - it is going away anyway
            pass
        shutil.rmtree(work, ignore_errors=True)
    print(f"\n{'FAILED: ' + '; '.join(failures) if failures else 'All of it came out right.'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
