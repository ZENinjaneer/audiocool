"""Uses a session's page in a real browser, and checks what it does.

    .venv/bin/python tools/session_check.py [--shots DIR]

Starts AudioCool Desktop on a spare port with stand-ins for the models (a library in a temporary
folder), imports a drawn meeting (tests/standins.py: two people at one tile who talk over each
other, a third person, words nobody was heard saying, and a participant marked on screen whom the
recording didn't hear), and goes through the session's page in headless Chrome as a person would:

1. the page as it opens: the transcript in reach, a speaker's name once a turn, the notices;
2. playing: the player, a click on a line, the line and the word being said, following;
3. the panel beside the transcript: its tabs, the statistics against the server's figures;
4. who is who: answering a room's question, naming a speaker where the name is, Escape;
5. correcting a line; putting a notice away (and finding it put away after a reload);
6. the page's menu: transcribing again, with a model's limitations said first;
7. the keyboard, a narrow window, a link to a note;
8. the model that tells voices apart: its button in the Speakers tab, while it works and after;
9. recordings without a picture: one with no speakers yet, which the button gives them; one whose
   speakers can't be told apart; one not transcribed yet, whose voices are told apart by
   themselves once it is;
10. an audio-only meeting of five voices;
11. the summary (tests/test_recap.py's meeting, a stand-in for the summary model's server): the
    tab that offers it, its wait behind other jobs, a failure and trying again, the summary with
    its topics, action items and owners, a moment and a quote played, an owner renamed, an action
    item marked as done and the mark taken back, a summary left behind by a change, the tab at phone width, its switch in Settings, its job on Jobs;
12. the Jobs page, a group for each meeting: the one at work first and open on its steps, the one
    waiting and its Cancel, a finished one as one row with its steps named in order, opened and
    closed with a click, and one that finishes while watched staying open;
13. a voice's sample where it is named: a few seconds of its longest turn, then of another, the
    playback back where it was afterwards and the transcript and the name field left in place;
14. a wide window that the meeting doesn't fit in: the page doesn't scroll, the conversation
    scrolls in its card, a link to a moment, following and scrolling by hand, Page Down;
15. Settings, letting agents in (MCP): the token, hidden until asked for, the command for Claude
    Code, the token at work, and taken back.

``--shots`` saves screenshots along the way. Needs Chrome or Chromium on the PATH; nothing else
beyond the app's own environment. The browser is driven as in record_check.py.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

DESKTOP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DESKTOP))
sys.path.insert(0, str(DESKTOP / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from record_check import Chrome, Tab, free_port, make_wav  # noqa: E402

PEOPLE = ["Ada Lovelace", "Grace Hopper", "Alan Turing", "Notetaker Bot"]
ADA, GRACE, ALAN, BOT = PEOPLE
LIMITATIONS = ("The text is lowercase, with no punctuation.", "Speaker labels are machine guesses.")
#: What the model that tells voices apart is called: a long name, as a real one's is, for the
#: narrow panel to cope with.
TALKERS = "Talkers + a second model for the voices"
#: The buttons and links of the panel's open tab that reach past its edges.
PAST_THE_EDGE = ("(() => { const p = document.querySelector('#tab-panels').getBoundingClientRect();"
                 " return [...document.querySelectorAll('#tab-panels button, #tab-panels a')].filter((b) => b.offsetParent)"
                 ".filter((b) => { const r = b.getBoundingClientRect(); return r.right > p.right + 0.5 || r.left < p.left - 0.5; }).map((b) => b.textContent.trim()); })()")


def tone(seconds: float, freq: float, rate: int = 16_000) -> np.ndarray:
    t = np.arange(int(rate * seconds)) / rate
    return (0.3 * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def key(tab: Tab, name: str, code: str, virtual: int, text: str = "") -> None:
    for kind in ("keyDown", "keyUp"):
        tab.call("Input.dispatchKeyEvent", type=kind, key=name, code=code, windowsVirtualKeyCode=virtual, **({"text": text} if text and kind == "keyDown" else {}))


def click_at(tab: Tab, where: str, count: int = 1) -> None:
    """A click (or a double click) at the point a script names: for a line of the transcript,
    which is a run of words and not a box."""
    point = tab.wait(where, what=f"a place to click ({where[:60]})")
    for n in range(1, count + 1):
        for kind in ("mousePressed", "mouseReleased"):
            tab.call("Input.dispatchMouseEvent", type=kind, x=point["x"], y=point["y"], button="left", clickCount=n)


def line_point(index: int) -> str:
    """Where the first words of a transcript line are, once it is in view."""
    return (f"(() => {{ const e = document.querySelector('#transcript .line[data-i=\"{index}\"] .line-text'); if (!e) return null; e.scrollIntoView({{block: 'center'}});"
            " const r = e.getClientRects()[0]; return {x: r.x + Math.min(30, r.width / 2), y: r.y + r.height / 2}; })()")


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

    import uvicorn
    from fastapi.testclient import TestClient

    from audiocool_desktop import audio
    from audiocool_desktop.app import App
    from audiocool_desktop.config import Config
    from audiocool_desktop.engines import ModelSpec, Registry
    from audiocool_desktop.engines.fake import FakeLive
    from audiocool_desktop.server import create_app
    from audiocool_desktop.summaries import Summaries
    from standins import FakeEmbedder, FakeReader, TalkersEngine, WordsEngine, meeting_frame, write_meeting
    from test_recap import DETAIL, OUTLINE, action, meeting
    from test_summaries import fake_launcher, make_ready

    work = Path(tempfile.mkdtemp(prefix="audiocool-session-check-"))
    port = free_port()
    # The meeting, as tests/test_stats.py draws it: 140 s.
    heard = [(0, 24_000, 0), (20_000, 44_000, 1), (50_000, 90_000, 2)]
    spoken = [(0, 44_000), (50_000, 90_000), (94_000, 100_000)]
    # (And a second model that tells voices apart, for an audio-only meeting of five: each speaks twice.)
    panel = [(k * 6_000, k * 6_000 + 5_400, k % 5) for k in range(10)]

    class Talkers(TalkersEngine):
        """The stand-in that tells voices apart, which waits while a check holds it (``gate``):
        the page is looked at while the model is at work."""

        def transcribe_file(self, path, progress=lambda f, phase=None: None, cancelled=lambda: False):
            if self.gate is not None:
                self.gate.wait(30)
            return super().transcribe_file(path, progress, cancelled)

    talkers = Talkers("talkers", TALKERS, heard)
    engines = [WordsEngine("fake-best", "Fake best", spoken), WordsEngine("fake-fast", "Fake fast", spoken), talkers, TalkersEngine("panel", "Panel", panel)]
    specs = [ModelSpec(e.id, e.name, f"{e.name}, a stand-in", "cuda", (lambda dev, e=e: e), speakers=getattr(e, "speakers", False),
                       limitations=LIMITATIONS if getattr(e, "speakers", False) else ()) for e in engines]
    config = Config(work / "home", library=work / "library")
    config.update(name="Studio PC")
    # The summary model's files are this check's own, in its folder (never desktop/.cache, where a
    # real download goes): not there until part 11 puts a stand-in for them, and run by a stand-in
    # for its server that first writes far too slowly.
    summaries = Summaries(work / "summaries", launcher=fake_launcher(work, "slow"))
    app = App(config, Registry(specs, cuda=False), live=FakeLive(), reader=FakeReader(PEOPLE), embedder=FakeEmbedder(), summaries=summaries)
    server = uvicorn.Server(uvicorn.Config(create_app(app, port=port), host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    client = TestClient(create_app(app))

    def ui(method: str, path: str, **kw):
        r = client.request(method, f"/ui/api{path}", headers={"X-AudioCool": "1"}, **kw)
        assert r.status_code < 300, f"{method} {path}: {r.status_code} {r.text}"
        return r.json()

    def from_phone(sid: str, title: str, seconds: float, transcript: list[dict] | None = None) -> None:
        path = work / f"{sid}.m4a"
        audio.encode_aac(tone(seconds, 440, 44_100), path)
        data = path.read_bytes()
        session = {"version": 1, "id": sid, "title": title, "createdAt": 1790000000000, "updatedAt": 1790000000000, "notes": [],
                   "recordings": [{"id": "r1", "file": "recording-1.m4a", "createdAt": 1790000000000, "durationMs": int(seconds * 1000),
                                   **({"transcript": transcript} if transcript else {})}]}
        auth = {"Authorization": f"Bearer {config.token}"}
        assert client.put(f"/api/v1/sessions/{sid}", headers=auth, json={"session": session, "files": {"recording-1.m4a": len(data)}}).status_code == 200
        assert client.put(f"/api/v1/sessions/{sid}/files/recording-1.m4a", headers=auth, content=data).status_code == 204

    frames = []
    for seconds, who in [(44, ADA), (6, None), (40, GRACE), (14, None), (30, ALAN), (6, None)]:
        frames += [meeting_frame(PEOPLE, who)] * (seconds * 4)
    sound = np.concatenate([tone(24, 300), tone(20, 600), np.zeros(6 * 16_000, np.float32), tone(40, 900), np.zeros(4 * 16_000, np.float32), tone(6, 1200), np.zeros(40 * 16_000, np.float32)])
    video = write_meeting(work / "Weekly sync.mp4", frames, 4, sound)
    sid = ui("POST", "/import/path", json={"path": str(video)})["id"]
    assert app.jobs.wait_idle(120), "the meeting's jobs didn't finish"
    rid = app.library.get(sid).session["recordings"][0]["id"]
    notes = [app.library.add_note(sid, "Ada's room starts", rid, 2_000), app.library.add_note(sid, "Grace takes over", rid, 52_000)]
    from_phone("a1b2c3d4e5f6", "Lecture", 30)
    # (Transcribed while the model that tells voices apart isn't run by itself afterwards: this one's speakers are for the page's button.)
    ui("PUT", "/settings", json={"autoTellVoices": False})
    ui("POST", "/sessions/a1b2c3d4e5f6/transcribe", json={"model": "fake-best", "recordingIds": None})
    assert app.jobs.wait_idle(60)
    ui("PUT", "/settings", json={"autoTellVoices": True})
    from_phone("d1b2c3d4e5f6", "Dictation", 8, [{"s": 0, "e": 3_000, "t": "Written on the phone."}, {"s": 4_000, "e": 7_000, "t": "And this too."}])
    from_phone("b1b2c3d4e5f6", "Not yet", 12)
    from_phone("c1b2c3d4e5f6", "Round table", 60)
    ui("POST", "/sessions/c1b2c3d4e5f6/transcribe", json={"model": "panel", "recordingIds": None})
    assert app.jobs.wait_idle(60)

    wav = work / "microphone.wav"
    make_wav(wav, 5)
    chrome = Chrome(wav, work / "chrome", binary)
    tab = chrome.first
    base = f"http://localhost:{port}"
    failures: list[str] = []

    def check(ok: bool, what: str) -> None:
        print(f"  {'ok  ' if ok else 'FAIL'} {what}")
        if not ok:
            failures.append(what)

    def shot(name: str) -> None:
        if shots:
            tab.shot(shots / f"{name}.png")

    def open_page(path: str, ready: str, width: int = 1440, height: int = 900, mobile: bool = False) -> None:
        tab.size(width, height, mobile)
        # (By way of an empty page, so that the app is loaded afresh and not merely told of a new address.)
        tab.call("Page.navigate", url="about:blank")
        tab.wait("location.href === 'about:blank'", what="the empty page")
        tab.call("Page.navigate", url=f"{base}/{path}")
        tab.wait(f"!!document.querySelector({ready!r})", what=f"{ready} on {path}")
        time.sleep(0.4)

    def detail() -> dict:
        return ui("GET", f"/sessions/{sid}")

    now = "document.getElementById('audio').currentTime"
    try:
        print("1. The page as it opens")
        open_page(f"#/session/{sid}", "#transcript .line")
        d = detail()
        check(tab.js("document.querySelector('#title').textContent") == "Weekly sync", "the session's title")
        first = tab.js("document.querySelector('#transcript .turn').getBoundingClientRect().top")
        check(first < 450, f"the transcript begins on the first screen ({first:.0f} px down a 900 px window)")
        turns = tab.js("[...document.querySelectorAll('#transcript .turn')].map(t => (t.querySelector('.who') || {textContent: ''}).textContent)")
        # (As the server has them: the words nobody was heard saying are a turn without a speaker, or a voice of their own.)
        said_by, expected = d["speakers"][rid], []
        for voice in said_by:
            name = "" if voice is None else d["voiceNames"][str(voice)].split(" (")[0]
            if not expected or expected[-1] != name:
                expected.append(name)
        check(turns == expected and turns[:3] == ["Speaker 1", "Speaker 2", GRACE] and len(turns) == 4 < len(said_by), f"a speaker's name stands once a turn, not on every line ({turns})")
        check(tab.js("document.querySelectorAll('#transcript .line').length") == len(d["session"]["recordings"][0]["transcript"]) == 11, "every line of the transcript is there")
        check(tab.js("getComputedStyle(document.querySelector('#player')).position") == "fixed" and tab.js("document.querySelector('#player').getBoundingClientRect().bottom") == 900,
              "the player is docked at the bottom of the window")
        said = tab.js("[...document.querySelectorAll('#notices .notice strong')].map(e => e.textContent)")
        check(said == [f"{ALAN} is not in this recording.", f"Speakers by {TALKERS}."], f"the notices are a line each ({said})")
        check(tab.js("document.querySelector('#notices').offsetHeight") < 110, "and take little room")
        check("Fake best" in tab.text("#model-label"), f"the model that made the transcript is said beside the date ({tab.text('#model-label')!r})")
        check(tab.js("document.documentElement.scrollWidth <= innerWidth"), "nothing is wider than the window")
        shot("1-opens")

        print("2. Playing")
        click_at(tab, line_point(6))  # Grace's first line, at 50 s
        tab.wait(f"{now} > 49.5 && !document.getElementById('audio').paused", what="the audio to play from the line that was clicked")
        check(49.5 < tab.js(now) < 53, f"a click on a line plays from it ({tab.js(now):.1f} s)")
        tab.wait("(document.querySelector('#transcript .line.active') || {dataset: {}}).dataset.i === '6'", what="the line being played to be marked")
        check(tab.js("!!document.querySelector('#transcript .line.active .w.now')"), "the word being said is marked in the line being played")
        tab.click("#play")
        tab.wait("document.getElementById('audio').paused && document.querySelector('#play').getAttribute('aria-label') === 'Play'", what="the pause")
        check(True, "the round button pauses and says what it will do next")
        before = tab.js(now)
        tab.click("#fwd")
        tab.wait(f"{now} > {before + 9}", what="ten seconds forward")
        check(abs(tab.js(now) - before - 10) < 0.5, "forward goes ten seconds on")
        check(tab.js("[...document.querySelectorAll('#player .seek-marker')].length") == 2, "the notes are marked on the seek bar")
        at = int(tab.js(now))
        check(tab.text("#time") == f"{at // 60:02d}:{at % 60:02d}" and tab.text("#player .time.total") == "02:20", f"the time shows where it is, and the length ({tab.text('#time')} of {tab.text('#player .time.total')})")
        # A moment far down the page, by a link: the line is brought into view.
        open_page(f"#/session/{sid}?t=95000", "#transcript .line.active")
        tab.js("document.getElementById('audio').pause()")
        time.sleep(0.6)
        seen = tab.js("(() => { const r = document.querySelector('#transcript .line.active').getBoundingClientRect(); return r.top > 60 && r.bottom < innerHeight - 70; })()")
        check(seen and tab.js("document.querySelector('#transcript .line.active').dataset.i") == "10", "a link to a moment opens the page on its line, in view")
        check(tab.js("document.querySelector('#follow').checked") is True, "following is on")

        print("3. The panel beside the transcript")
        open_page(f"#/session/{sid}", "#transcript .line")
        tabs = tab.js("[...document.querySelectorAll('#side-tabs .tab')].map(t => t.textContent.trim())")
        check(tabs == [f"Speakers{len(d['voiceNames'])}", "Stats", "Notes2", "Details"], f"its tabs ({tabs})")
        check(tab.js("!!document.querySelector('#side-tabs .ask-dot')"), "the Speakers tab says a name waits to be confirmed")
        for name in ("stats", "notes", "details", "speakers"):
            tab.click(f'#side-tabs .tab[data-side="{name}"]')
            open_now = tab.js("[...document.querySelectorAll('.tab-panel')].filter(p => !p.hidden).map(p => p.id)")
            check(open_now == [f"tab-{name}"], f"the {name} tab opens its part alone")
        tab.click('#side-tabs .tab[data-side="stats"]')
        rows = tab.js("[...document.querySelectorAll('#tab-stats .stat-name')].map(e => e.textContent.trim())")
        shown_as = next((row.get("shownAs") or [] for row in d["statistics"]["rows"] if row["kind"] == "unattributed"), [])
        check(rows == [f"{ADA}’s tilea roomtile marked 44 s", "Speaker 1", "Speaker 2", f"{GRACE}tile marked 40 s", f"{ALAN}not in the recording",
                       "Not attributed" + (f" ({', '.join(shown_as)} in the transcript)" if shown_as else "")],
              f"the statistics have a row for each, a room's people under it, with the time their tiles were marked ({rows})")
        figures = tab.js("[...document.querySelectorAll('#tab-stats .bar-row .fig')].map(e => e.textContent.trim())")
        stats = d["statistics"]
        people = [p for row in stats["rows"] for p in (row.get("people") or ([row] if row["kind"] in ("person", "unattributed") else []))]
        expected = []
        for person in people:
            expected += [f"{round(person['share'] * 100)}% · {round(person['speechMs'] / 1000)} s", f"{round(person['wordShare'] * 100)}% · {person['words']} words"]
        check(figures == expected, f"with the server's figures beside the bars ({figures})")
        widths = tab.js("[...document.querySelectorAll('#tab-stats .bar')].map(e => e.getBoundingClientRect().width)")
        check(len(widths) == 8 and max(widths) > 150 and all(w > 0 for w in widths), "and two bars for each person, the longest filling the width")
        shot("3-statistics")

        print("4. Who is who")
        tab.click('#side-tabs .tab[data-side="speakers"]')
        check(tab.text("#tab-speakers .confirm .confirm-q") == f"Which of them is {ADA}?", "the room's question stands at the top of the Speakers tab")
        tab.click('#tab-speakers .confirm [data-accept="1001"]')
        tab.wait(f"[...document.querySelectorAll('#transcript .turn .who')].map(e => e.textContent).includes({ADA!r})", what="the answer to show in the transcript")
        d = detail()
        check(d["voiceNames"]["1001"] == ADA and d["who"]["voices"]["1001"]["source"] == "you", "answering it names the voice, as a name you gave")
        check(tab.js("!document.querySelector('#tab-speakers .confirm')") and tab.js("!document.querySelector('#side-tabs .ask-dot')"), "and nothing waits any more")
        # Naming where the name is: the first turn's speaker, in the transcript.
        tab.click("#transcript .turn .who.unnamed")
        tab.wait("!!document.querySelector('#transcript .turn-head .name-pop input')", what="the name field under the name that was clicked")
        check(tab.js("document.activeElement === document.querySelector('#transcript .name-pop input[name=name]')"), "a click on a name in the transcript opens the field right there, ready to type in")
        check(tab.js("document.querySelector('#transcript .name-pop').getBoundingClientRect().bottom < innerHeight - 68"), "clear of the player")
        key(tab, "Escape", "Escape", 27)
        check(tab.js("!document.querySelector('.name-pop')"), "Escape puts it away")
        tab.click("#transcript .turn .who.unnamed")
        tab.wait("!!document.querySelector('#transcript .name-pop input')", what="the name field again")
        tab.type("Barbara Liskov")
        tab.press_enter()
        tab.wait("document.querySelector('#transcript .turn .who').textContent === 'Barbara Liskov'", what="the name to show in the transcript")
        d = detail()
        check(d["voiceNames"]["1000"] == "Barbara Liskov" and tab.js("!document.querySelector('.name-pop')"), "typing a name and Enter names the voice")
        scrolled = tab.js("[scrollY, document.querySelector('#transcript').scrollTop]")
        tab.click('#tab-speakers .voice[data-voice="1000"] [data-expand]')
        opened = tab.text('#tab-speakers .voice[data-voice="1000"] .voice-body')
        check("Named by you." in opened and "Spoke 24 s in 1 turn · 24 words · 60 words a minute" in opened, f"a speaker's row opens to where the name came from and their figures ({opened[:90]!r})")
        check(tab.js("[scrollY, document.querySelector('#transcript').scrollTop]") == scrolled, "without the page or the transcript moving")
        shot("4-who-is-who")

        print("5. Correcting a line, and putting a notice away")
        click_at(tab, line_point(1), count=2)
        tab.wait("document.querySelector('#transcript .line[data-i=\"1\"] .line-text').isContentEditable", what="the line to become editable")
        tab.js("document.execCommand('selectAll', false, null)")
        tab.type("ten eleven twelve")
        tab.press_enter()
        tab.wait("document.querySelector('#transcript .line[data-i=\"1\"] .line-text').textContent.trim() === 'ten eleven twelve'", what="the corrected line")
        time.sleep(0.5)
        check(detail()["session"]["recordings"][0]["transcript"][1]["t"] == "ten eleven twelve", "a double click on a line, a correction and Enter change the transcript")
        check("edited" in tab.text("#model-label"), "and the page says it was edited")
        tab.click("#notices .notice [data-detail]")
        check(tab.js("!document.querySelector('#tab-details').hidden") and ALAN in tab.text("#d-missed-0"), "a notice's link opens its detail in the Details tab")
        check(tab.js("document.querySelectorAll('#d-missed-0 .moment img').length") >= 1, "with the moments the screen shows")
        tab.click("#notices .notice .notice-x")
        check(tab.js("document.querySelectorAll('#notices .notice').length") == 1, "a notice can be put away")
        open_page(f"#/session/{sid}", "#transcript .line")
        check(tab.js("document.querySelectorAll('#notices .notice').length") == 1 and ALAN not in tab.text("#notices"), "and stays put away when the page is opened again")
        tab.click('#side-tabs .tab[data-side="details"]')
        check(ALAN in tab.text("#tab-details"), "while what it said stays under Details")

        print("6. The page's menu")
        tab.click("#more")
        check(tab.js("!document.querySelector('#more').parentElement.querySelector('.menu-pop').hidden") and tab.text(".menu-form h3") == "Transcribe again", "transcribing again is in the menu")
        tab.js("(() => { const s = document.querySelector('#model'); s.value = 'talkers'; s.dispatchEvent(new Event('change', {bubbles: true})); })()")
        check(LIMITATIONS[0] in tab.text("#model-note"), "picking a model that has limitations says what they are before it is used")
        check(tab.js("[...document.querySelectorAll('.session-head .menu-pop a[download]')].map(a => a.getAttribute('href').split('/').pop().split('?')[0])") == ["export.md", "export.txt", "export.srt"],
              "the exports are in theirs")
        key(tab, "Escape", "Escape", 27)
        tab.js("document.body.click()")

        print("7. The keyboard, a narrow window, a link to a note")
        open_page(f"#/session/{sid}", "#transcript .line")
        order = []
        for _ in range(40):
            key(tab, "Tab", "Tab", 9)
            order.append(tab.js("(() => { const e = document.activeElement; return e.id || (e.closest('#transcript') ? 'transcript' : e.closest('#side') ? 'side' : e.className || e.tagName); })()"))
        check("play" in order and "side" in order and ("transcript" not in order or order.index("play") < order.index("transcript")),
              "the Tab key reaches the player and the panel before the transcript's lines")
        tab.js("document.activeElement.blur()")
        key(tab, " ", "Space", 32, " ")
        tab.wait("!document.getElementById('audio').paused", what="Space to play")
        key(tab, " ", "Space", 32, " ")
        tab.wait("document.getElementById('audio').paused", what="Space to pause")
        check(True, "Space plays and pauses")
        open_page(f"#/session/{sid}", "#transcript .line", 390, 844, True)
        check(tab.js("document.documentElement.scrollWidth") == 390 == tab.js("innerWidth"), "at phone width the page is as wide as the window")
        check(tab.js("getComputedStyle(document.querySelector('#side')).display") == "none" and tab.js("!!document.querySelector('#transcript').offsetParent"), "it opens on the transcript")
        check(tab.js("getComputedStyle(document.querySelector('#model-by')).display") == "none", "the line under the title leaves the model out, dot and all")
        tab.click('#view-tabs .tab[data-side="speakers"]')
        check(tab.js("!!document.querySelector('#tab-speakers').offsetParent && !document.querySelector('#transcript').offsetParent"), "and the Speakers tab takes the transcript's place")
        check(tab.js(PAST_THE_EDGE) == [] and tab.js("document.documentElement.scrollWidth") == 390, f"with every button of it inside the window ({tab.js(PAST_THE_EDGE)})")
        tab.click('#view-tabs .tab[data-pane="transcript"]')
        check(tab.js("!!document.querySelector('#transcript').offsetParent"), "until Transcript is chosen again")
        shot("7-phone")
        open_page(f"#/session/{sid}?note={notes[1]['id']}&t=52000", "#transcript .line.active")
        tab.js("document.getElementById('audio').pause()")
        in_view = tab.js(f"(() => {{ const n = document.querySelector('.note-item[data-note=\"{notes[1]['id']}\"]').getBoundingClientRect(), p = document.querySelector('#tab-panels').getBoundingClientRect(); return n.top >= p.top && n.bottom <= p.bottom; }})()")
        check(tab.js("!document.querySelector('#tab-notes').hidden") and in_view and 48.5 < tab.js(now) < 53, f"a link to a note opens the Notes tab with the note in view, and plays from just before it ({tab.js(now):.1f} s)")

        print("8. The model that tells voices apart, from the Speakers tab")
        open_page(f"#/session/{sid}", "#transcript .line")
        again = "#tab-speakers .side-foot [data-tell-voices]"
        foot = tab.text("#tab-speakers .side-foot")
        check(f"The voices were told apart by {TALKERS}." in foot and tab.text(again) == "Tell them apart again", f"the Speakers tab says which model told the voices apart, and has a button to have it do so again ({foot[:70]!r})")
        check(tab.js(PAST_THE_EDGE) == [], f"no button of the panel runs past its edge, however long the model's name ({tab.js(PAST_THE_EDGE)})")
        talkers.gate, runs = threading.Event(), len(talkers.calls)
        try:
            tab.click(again)
            tab.wait(f"(() => {{ const b = document.querySelector({again!r}); return !!b && b.disabled && b.textContent.trim() === 'Telling the voices apart'; }})()", what="the button to say that the voices are being told apart")
            check(f"{TALKERS} is listening" in tab.text("#tab-speakers .side-foot"), "while the model is at work the button says so, and can't be pressed again")
            check(any(j["kind"] == "speakers" and j["status"] in ("queued", "running") for j in detail()["jobs"]), "the job it started is the one that finds the speaker turns")
        finally:
            talkers.gate.set()
        assert app.jobs.wait_idle(60), "the speakers job didn't finish"
        talkers.gate = None
        tab.wait(f"(() => {{ const b = document.querySelector({again!r}); return !!b && !b.disabled && b.textContent.trim() === 'Tell them apart again'; }})()", what="the button to come back")
        check(len(talkers.calls) == runs + 1 and tab.js("document.querySelectorAll('#transcript .line').length") == 11, "when the model is done the button is back, and the transcript is all there")
        time.sleep(0.6)

        print("9. Recordings without a picture: no speakers yet, speakers that can't be told apart, not transcribed yet")
        side_tabs = "[...document.querySelectorAll('#side-tabs .tab')].map(t => t.textContent.trim())"
        tell = "#tab-speakers .side-foot [data-tell-voices]"
        open_page("#/session/a1b2c3d4e5f6", "#transcript .line")
        check(tab.js("document.querySelectorAll('#transcript .turn.plain .para').length") >= 1 and tab.js("!document.querySelector('#transcript .who')"), "a transcript without speakers is paragraphs with their times")
        check(tab.js(side_tabs) == ["Speakers", "Details"] and "No speakers are told apart in this recording yet." in tab.text("#tab-speakers") and tab.text(tell) == "Tell the voices apart",
              f"its Speakers tab says that nobody is told apart yet, and offers the model that can ({tab.js(side_tabs)})")
        tab.click(tell)
        tab.wait("document.querySelectorAll('#transcript .turn .who').length >= 2", timeout=30, what="the speakers in the transcript")
        lecture = ui("GET", "/sessions/a1b2c3d4e5f6")
        names = sorted(set(lecture["voiceNames"].values()))
        check(sorted(set(tab.js("[...document.querySelectorAll('#transcript .turn .who')].map(e => e.textContent)"))) == names == ["Speaker 1", "Speaker 2"] and lecture["who"]["turns"],
              f"the button has the model tell the voices of a recording without a picture apart: its turns get their speakers ({names})")
        # (The speakers show as the job writes them, a moment before it is done: the button comes back then.)
        tab.wait(f"(document.querySelector({tell!r}) || {{textContent: ''}}).textContent.trim() === 'Tell them apart again'", what="the button to come back")
        check(tab.js(side_tabs) == ["Speakers2", "Stats", "Details"] and tab.text(tell) == "Tell them apart again",
              f"and the panel has them, with their statistics ({tab.js(side_tabs)}, {tab.text(tell)!r})")
        open_page("#/session/d1b2c3d4e5f6", "#transcript .line")
        check(tab.js(side_tabs) == ["Details"], f"a recording whose speakers can't be told apart (the phone's own transcript), and that has no notes, has its details only ({tab.js(side_tabs)})")
        tab.click('#side-tabs .tab[data-side="details"]')
        check(f"{TALKERS} hasn't told this recording's speakers apart." in tab.text("#d-transcript") and "no transcript made on this computer" in tab.text("#d-transcript"), "and Details says why not")
        open_page("#/session/b1b2c3d4e5f6", "#transcribe")
        check(tab.js("!!document.querySelector('#transcript #transcribe') && !!document.querySelector('#transcript #model')"), "a recording not transcribed yet has the model picker and Transcribe where the transcript will be")
        tab.click("#transcribe")
        tab.wait("document.querySelectorAll('#transcript .line').length > 0", timeout=30, what="the transcript after Transcribe")
        check(True, "and Transcribe makes the transcript")
        tab.wait("document.querySelectorAll('#transcript .turn .who').length > 0 && !document.querySelector('#banner .job-banner')", timeout=30, what="the speakers, told apart by themselves after the transcription")
        check(tab.js(side_tabs)[:2] == ["Speakers1", "Stats"] and f"The voices were told apart by {TALKERS}." in tab.text("#tab-speakers .side-foot"), "after which its voices are told apart by themselves, and the page shows who spoke")

        print("10. An audio-only meeting of five voices, transcribed speaker by speaker")
        open_page("#/session/c1b2c3d4e5f6", "#transcript .line")
        five = ui("GET", "/sessions/c1b2c3d4e5f6")
        turns = tab.js("[...document.querySelectorAll('#transcript .turn .who')].map(e => e.textContent)")
        check(turns == [f"Speaker {k % 5 + 1}" for k in range(10)], f"each of its ten turns is headed by its speaker ({turns[:5]}...)")
        check(tab.js("[...document.querySelectorAll('#side-tabs .tab')].map(t => t.textContent.trim())") == ["Speakers5", "Stats", "Details"] and tab.js("!document.querySelector('#tab-speakers .confirm')"),
              "the panel lists five speakers, with nothing to confirm")
        check(tab.js("[...document.querySelectorAll('#notices .notice strong')].map(e => e.textContent)") == ["Limitations of Panel."], "the one notice is the model's limitations, in a line")
        shares = tab.js("[...document.querySelectorAll('#tab-speakers .voice .share')].map(e => e.textContent)")
        check(shares == ["20%"] * 5 and tab.js("document.querySelectorAll('#tab-speakers .share-bar span').length") == 5, f"each with their share of the speaking, and the bar over them in five parts ({shares})")
        tab.click('#side-tabs .tab[data-side="stats"]')
        figures = tab.js("[...document.querySelectorAll('#tab-stats .bar-row .fig')].map(e => e.textContent.trim())")
        people = five["statistics"]["rows"]
        check(len(people) == 5 and figures == [x for p in people for x in (f"{round(p['share'] * 100)}% · {round(p['speechMs'] / 1000)} s", f"{round(p['wordShare'] * 100)}% · {p['words']} words")],
              f"the Stats tab has the server's figures for the five ({figures[:2]}...)")
        totals = tab.js("[...document.querySelectorAll('#tab-stats .totals dt')].map(e => e.textContent + ' ' + e.nextElementSibling.textContent)")
        check(totals == ["Length 1 min 00 s", "Speech 54 s", "Silence 6 s", "At once 0 s"], f"and the session's totals ({totals})")
        tab.click("#transcript .turn .who")
        tab.wait("!!document.querySelector('#transcript .name-pop input')", what="the name field")
        tab.type("Ada Lovelace")
        tab.press_enter()
        tab.wait("document.querySelector('#transcript .turn .who').textContent === 'Ada Lovelace'", what="the name in the transcript")
        named = tab.js("[...document.querySelectorAll('#transcript .turn .who')].map(e => e.textContent)")
        check(named[0] == named[5] == ADA and named[1] == "Speaker 2", "naming a speaker in the transcript names every turn of theirs")
        shot("9-five-voices")

        print("11. The summary")
        # The summary model set up, in this check's folder (its server a stand-in that first writes
        # far too slowly: a model not all on the GPU), and not run by itself; a meeting of three
        # unnamed voices.
        ui("PUT", "/settings", json={"autoRecap": False})
        make_ready(app.summaries)
        assert str(app.summaries.model_path).startswith(str(work)), "the summary model's stand-in belongs in the check's own folder"
        mid = "e1b2c3d4e5f6"
        from_phone(mid, "Tue Sep 22, 3:05 PM", 55)
        heard_said = meeting(names=False)["recordings"][0]
        app.library.set_transcript(mid, "r1", heard_said["transcript"], "fake-best", "Fake best", line_voices=[turn[2] - 1000 for turn in heard_said["speakers"]])
        selected = "document.querySelector('#side-tabs .tab[aria-selected=\"true\"]').dataset.side"
        open_page(f"#/session/{mid}", "#transcript .line")
        check(tab.js(side_tabs)[0] == "Summary" and tab.js(selected) == "speakers",
              f"a session the summary model could summarize has a Summary tab first, and opens on its speakers while it has no summary ({tab.js(side_tabs)})")
        tab.click('#side-tabs .tab[data-side="summary"]')
        check("No summary of this session yet." in tab.text("#tab-summary") and tab.js("!!document.querySelector('#tab-summary [data-recap]')"), "the tab offers to write one")
        # Asked for while another session's job holds the queue, it waits its turn.
        talkers.gate = threading.Event()
        try:
            ui("POST", "/sessions/a1b2c3d4e5f6/speakers")
            tab.click("#tab-summary [data-recap]")
            tab.wait("(document.querySelector('#tab-summary .recap-job') || {textContent: ''}).textContent.includes('Waiting to be written')", what="the summary to wait its turn")
            check("after the other jobs of this session" in tab.text("#tab-summary .recap-job"), "asked for, it waits for the other jobs, and the tab says so")
        finally:
            talkers.gate.set()
        tab.wait("!!document.querySelector('#tab-summary .recap-state.err')", timeout=60, what="the summary to fail")
        talkers.gate = None
        check("far too slow" in tab.text("#tab-summary .recap-state.err") and tab.js("!!document.querySelector('#tab-summary .recap-state.err [data-recap]')"),
              f"a summary that couldn't be written says why, with a way to try again ({tab.text('#tab-summary .recap-state.err')[:90]!r})")
        # With the model all on the GPU, the stand-in answers as test_recap.py's model does (the people
        # are "Speaker 1" to "Speaker 3", as the transcript has them), and with one item more that
        # the transcript doesn't bear out.
        app.summaries._launcher = fake_launcher(work)
        with open(work / "replies.jsonl", "a") as f:
            for reply in (OUTLINE, {**DETAIL, "actions": DETAIL["actions"] + [action("00:43", "I will bring the cake on Monday", "Bring a cake", ALAN)]}):
                said = json.dumps({"content": reply})
                for number, who in enumerate((ADA, GRACE, ALAN), start=1):
                    said = said.replace(who, f"Speaker {number}")
                f.write(said + "\n")
        tab.click("#tab-summary .recap-state.err [data-recap]")
        tab.wait("!!document.querySelector('#tab-summary .recap-text')", timeout=60, what="the summary")
        made = ui("GET", f"/sessions/{mid}")["recap"]
        check(tab.text("#tab-summary .recap-text") == OUTLINE["summary"] and tab.text("#title") == OUTLINE["title"],
              f"the summary is written, and names the session that was named after its date ({tab.text('#title')!r})")
        check(tab.js("!document.querySelector('#banner .job-banner')"), "and the failure before it is no longer reported over the transcript")
        topics = tab.js("[...document.querySelectorAll('#tab-summary .recap-list')][0].querySelectorAll('.recap-item').length")
        times = tab.js("[...[...document.querySelectorAll('#tab-summary .recap-list')][0].querySelectorAll('.recap-item .chip')].map(e => e.textContent)")
        check(topics == len(made["topics"]) == 4 and times == ["00:00", "00:17", "00:38", "—"] and tab.js("[...document.querySelectorAll('#tab-summary .recap-list')][0].querySelectorAll('button').length") == 3,
              f"the topics have their times, and a time the meeting doesn't have is none, with nothing to click ({times})")
        strip = "document.querySelector('#side-tabs')"
        check(tab.js("!document.querySelector('#tab-summary .action') && document.querySelectorAll('#tab-actions .action').length") == len(made["actions"])
              and tab.js(side_tabs)[:2] == ["Summary", f"Actions{len(made['actions'])}"],
              f"the action items aren't in the summary but in a tab of their own beside it, with how many ({tab.js(side_tabs)})")
        fits = tab.js(f"[{strip}.scrollWidth, {strip}.clientWidth, {strip}.classList.contains('more'), document.querySelector('#side').offsetWidth]")
        check(fits[0] <= fits[1] and not fits[2], f"and the five tabs fit in the panel (strip {fits[0]} of {fits[1]} px, panel {fits[3]} px, faded: {fits[2]})")
        tab.click('#side-tabs .tab[data-side="actions"]')
        tasks = tab.js("[...document.querySelectorAll('#tab-actions .action .action-task')].map(e => e.textContent)")
        owned = [a["task"] for a in made["actions"] if a["status"] == "checked" and a["owners"]]
        nobody = [a["task"] for a in made["actions"] if a["status"] == "checked" and not a["owners"]]
        maybe = [a["task"] for a in made["actions"] if a["status"] != "checked"]
        check(tasks == owned + nobody + maybe and nobody == ["Find a bigger room"] and maybe == ["Bring a cake"],
              f"the action items: those somebody is to do, then those nobody took on, then those the transcript doesn't bear out ({tasks})")
        subs = tab.js("[...document.querySelectorAll('#tab-actions .recap-sub')].map(e => e.textContent)")
        check(subs == ["With an owner · 3", "Needed, nobody took it on · 1", "Possibly · 1"] and tab.js("document.querySelectorAll('#tab-actions .action.possible').length") == 1
              and tab.text("#tab-actions .action.possible .action-note") == (next(a for a in made["actions"] if a["status"] != "checked")["note"] or ""),
              f"each under its heading, the doubtful one set apart with the reason ({subs})")
        owners = tab.js("[...document.querySelectorAll('#tab-actions .action')].map(a => [...a.querySelectorAll('.owner')].map(o => o.textContent))")
        check(owners[:3] == [[o["name"] for o in a["owners"]] for a in made["actions"] if a["status"] == "checked" and a["owners"]] and ["Speaker 2"] in owners,
              f"each with its owners as the server names them ({owners[:3]})")
        rail = tab.js("document.querySelector('#transcript .who[data-name-voice=\"1001\"]').closest('.turn').getAttribute('style')")
        swatch = tab.js("[...document.querySelectorAll('#tab-actions .owner')].find(o => o.textContent === 'Speaker 2').getAttribute('style').split(';')[0]")
        check(rail.split(";")[0] == swatch, f"an owner has their colour in the transcript ({swatch})")
        check(tab.js("[...document.querySelectorAll('#tab-actions .owner')].some(o => o.textContent === 'Edsger' && o.querySelector('.swatch.hollow'))"),
              "somebody named aloud who isn't one of the voices is an owner without a colour")
        due = tab.js("[...document.querySelectorAll('#tab-actions .action')].find(a => a.textContent.includes('Send Alan the budget')).querySelector('.due').textContent")
        check(due.startswith("tomorrow morning, "), f"with the date as it was said, and the day it is ({due!r})")
        check(tab.js(PAST_THE_EDGE) == [], f"nothing in the tab runs past its edge ({tab.js(PAST_THE_EDGE)})")
        shot("11-actions")
        # A topic plays from where it starts and takes the transcript there; a quote plays its words.
        tab.click('#side-tabs .tab[data-side="summary"]')
        shot("11-summary")
        tab.click('#tab-summary .recap-item[data-seek="17000"]')
        tab.wait(f"{now} > 16.5 && !document.getElementById('audio').paused", what="the audio to play from the topic")
        tab.wait("(document.querySelector('#transcript .line.active') || {dataset: {}}).dataset.i === '2'", what="the topic's line to be the one played")
        time.sleep(0.8)
        check(16.5 < tab.js(now) < 20 and tab.js("(() => { const r = document.querySelector('#transcript .line.active').getBoundingClientRect(); return r.top > 60 && r.bottom < innerHeight - 70; })()"),
              f"a click on a topic plays from it, with its line in view ({tab.js(now):.1f} s)")
        tab.js("document.getElementById('audio').pause()")
        tab.click('#side-tabs .tab[data-side="actions"]')
        quote = "[...document.querySelectorAll('#tab-actions .action')].find(a => a.textContent.includes('Send Alan the budget')).querySelector('button.quote')"
        tab.js(f"{quote}.click()")
        tab.wait(f"{now} > 24 && !document.getElementById('audio').paused", what="the audio to play from the quote")
        check(24 < tab.js(now) < 27, f"a click on an action item's quote plays the words it rests on ({tab.js(now):.1f} s)")
        tab.js("document.getElementById('audio').pause()")
        # The owner is a voice: naming the voice names the owner, without a reload.
        tab.click('#transcript .who[data-name-voice="1001"]')
        tab.wait("!!document.querySelector('#transcript .name-pop input')", what="the name field")
        tab.type(GRACE)
        tab.press_enter()
        tab.wait(f"[...document.querySelectorAll('#tab-actions .owner')].some(o => o.textContent === {GRACE!r})", what="the owner to be called by the new name")
        check(tab.js("![...document.querySelectorAll('#tab-actions .owner')].some(o => o.textContent === 'Speaker 2')") and tab.js(selected) == "actions",
              "naming a speaker in the transcript names them in the action items, with the Actions tab still open")
        # Ticked, an item is done: it goes to the foot of the list and off the tab's count, and the server keeps the mark.
        tick = "[...document.querySelectorAll('#tab-actions .action')].find(a => a.textContent.includes('Send Alan the budget')).querySelector('.tick')"
        count = "(document.querySelector('#side-tabs .tab[data-side=\"actions\"] .count') || {textContent: ''}).textContent"
        tab.js(f"{tick}.click()")
        tab.wait("document.querySelectorAll('#tab-actions .action.done').length === 1", what="the action item to be done")
        subs = tab.js("[...document.querySelectorAll('#tab-actions .recap-sub')].map(e => e.textContent)")
        last = tab.js("[...document.querySelectorAll('#tab-actions .action .action-task')].pop().textContent")
        check(subs == ["With an owner · 2", "Needed, nobody took it on · 1", "Possibly · 1", "Done · 1"] and last == "Send Alan the budget"
              and tab.js(count) == str(len(made["actions"]) - 1) and tab.js(f"{tick}.getAttribute('aria-checked')") == "true" and tab.js(selected) == "actions",
              f"a tick marks an action item as done: it goes under Done at the foot, and the tab counts what is left ({subs}, {tab.js(count)} left)")
        check(tab.js(PAST_THE_EDGE) == [], f"with nothing past the tab's edge ({tab.js(PAST_THE_EDGE)})")
        shot("11-actions-done")
        kept = [a for a in ui("GET", f"/sessions/{mid}")["recap"]["actions"] if a["done"]]
        check([a["task"] for a in kept] == ["Send Alan the budget"], "the server keeps the mark with the item")
        tab.js(f"{tick}.click()")
        tab.wait("document.querySelectorAll('#tab-actions .action.done').length === 0", what="the mark to be taken back")
        check(tab.js("[...document.querySelectorAll('#tab-actions .recap-sub')].map(e => e.textContent)") == ["With an owner · 3", "Needed, nobody took it on · 1", "Possibly · 1"]
              and tab.js(count) == str(len(made["actions"])), "and a second click takes it back")
        # A line corrected afterwards leaves the summary standing, said to be from before the change.
        fix = heard_said["transcript"][6]
        ui("PATCH", f"/sessions/{mid}/recordings/r1/transcript/6", json={"text": "We need a much bigger room for the launch.", "s": fix["s"]})
        tab.wait("(document.querySelector('#tab-summary .recap-state') || {textContent: ''}).textContent.includes('Written before')", timeout=15, what="the summary to be said to be from before the change")
        check(tab.js("!!document.querySelector('#tab-summary .recap-state [data-recap]') && !document.querySelector('#tab-summary .side-foot [data-recap]')"),
              "a summary left behind by a change says so, with one button to write it again")
        open_page(f"#/session/{mid}", "#transcript .line")
        check(tab.js(selected) == "summary", "a session with a summary opens on it")
        open_page(f"#/session/{mid}", "#transcript .line", 1100, 800)
        check(tab.js(f"{strip}.scrollWidth > {strip}.clientWidth && {strip}.classList.contains('more')"), "in a window where the tabs don't all fit, the strip fades where more are")
        tab.js(f"{strip}.scrollLeft = {strip}.scrollWidth")
        tab.click('#side-tabs .tab[data-side="details"]')
        check(tab.js(f"(() => {{ const t = document.querySelector('#side-tabs .tab[data-side=\"details\"]').getBoundingClientRect(), r = {strip}.getBoundingClientRect(); return t.left >= r.left && t.right <= r.right; }})()")
              and tab.js(f"!{strip}.classList.contains('more')"), "and scrolled to its end the last tab is whole, the fade gone")
        open_page(f"#/session/{mid}", "#transcript .line", 390, 844, True)
        check(tab.js("[...document.querySelectorAll('#view-tabs .tab')].map(t => t.textContent.trim())")[:2] == ["Transcript", "Summary"] and tab.js("!!document.querySelector('#transcript').offsetParent"),
              "at phone width it opens on the transcript, with the summary the next tab")
        tab.click('#view-tabs .tab[data-side="summary"]')
        check(tab.js("!!document.querySelector('#tab-summary .recap-text').offsetParent") and tab.js(PAST_THE_EDGE) == [] and tab.js("document.documentElement.scrollWidth") == 390,
              f"where the Summary tab takes the transcript's place, inside the window ({tab.js(PAST_THE_EDGE)})")
        shot("11-summary-phone")
        tab.click('#tab-summary .recap-item[data-seek="38000"]')
        tab.wait(f"{now} > 37.5", what="the audio to play from the topic")
        check(tab.js("!!document.querySelector('#transcript').offsetParent && !document.querySelector('#tab-summary').offsetParent"),
              "and a topic clicked there shows the transcript at it")
        tab.js("document.getElementById('audio').pause()")
        open_page("#/settings", "#auto-recap")
        check(tab.js("document.querySelector('#auto-recap').checked") is False, "Settings has the switch for summaries written by themselves, as it is set")
        tab.click("#auto-recap")
        deadline = time.monotonic() + 5
        while ui("GET", "/settings")["autoRecap"] is not True and time.monotonic() < deadline:
            time.sleep(0.1)
        check(ui("GET", "/settings")["autoRecap"] is True, "and switches it")
        open_page("#/jobs", ".job-group")
        group = f".job-group[data-group=\"{mid}\"]"
        check(tab.text(f"{group} .badge") == "Done" and tab.text(f"{group} .steps-line") == "Writing the summary ×2",
              f"the Jobs page has the summary's jobs as the steps of its meeting, done, the failure tried again ({tab.text(group + ' .steps-line')!r})")
        tab.click(f"{group} .disclose")
        steps = tab.js(f"[...document.querySelectorAll('{group} .job.step')].map(r => r.querySelector('.step-name').textContent + ' / ' + r.querySelector('.step-state').textContent.trim())")
        check(steps == ["Writing the summary / Failed", "Writing the summary / Done"] and "recording 0" not in tab.text(".jobs"), f"opened, its steps say what they did, in order ({steps})")

        print("12. The Jobs page: a meeting's work as one group")
        # Another meeting's job is at work (held by the stand-in that tells voices apart), and one
        # waits behind it. (No summary is written by itself after them: the stand-in has no more answers.)
        ui("PUT", "/settings", json={"autoRecap": False})
        talkers.gate = threading.Event()
        try:
            ui("POST", "/sessions/a1b2c3d4e5f6/speakers")
            deadline = time.monotonic() + 10
            while not any(j["kind"] == "speakers" and j["status"] == "running" for j in ui("GET", "/sessions/a1b2c3d4e5f6")["jobs"]) and time.monotonic() < deadline:
                time.sleep(0.1)
            ui("POST", "/sessions/c1b2c3d4e5f6/transcribe", json={"model": "fake-fast", "recordingIds": None})
            jobs = ui("GET", "/jobs")["jobs"]
            open_page("#/jobs", ".job-group")
            groups = tab.js("[...document.querySelectorAll('.job-group')].map(g => g.dataset.group)")
            check(sorted(groups) == sorted({j["sessionId"] for j in jobs}) and tab.js("document.querySelectorAll('.jobs > .job:not(.job-head)').length") == 0,
                  f"a group for each meeting with jobs, and no job outside one ({len(groups)} groups for {len(jobs)} jobs)")
            busy, waiting = '.job-group[data-group="a1b2c3d4e5f6"]', '.job-group[data-group="c1b2c3d4e5f6"]'
            check(groups[:2] == ["a1b2c3d4e5f6", "c1b2c3d4e5f6"] and tab.text(f"{busy} .badge").startswith("Running") and tab.text(f"{waiting} .badge") == "Queued",
                  f"the meeting at work comes first, then the one waiting ({groups[:2]})")
            check(tab.js(f"document.querySelector('{busy}').classList.contains('open') && !!document.querySelector('{busy} .job.step .step-state.run')")
                  and tab.js(f"[...document.querySelectorAll('{busy} .job.step .step-name')].pop().textContent") == "Telling voices apart",
                  "it is open on its steps, the one at work last and marked as running")
            sync = ui("GET", f"/sessions/{sid}")["jobs"]
            ran = sorted(sync, key=lambda j: (j["startedAt"] or float("inf"), j["createdAt"]))
            names = {"transcribe": "Transcribing", "screen": "Reading the screen", "voices": "Matching voices", "speakers": "Telling voices apart", "recap": "Writing the summary"}
            # (A step done several times in a row is named once, with how many times.)
            runs = []
            for j in ran:
                if runs and runs[-1][0] == (j["kind"], j["recordingId"]):
                    runs[-1][1] += 1
                else:
                    runs.append([(j["kind"], j["recordingId"]), 1])
            line = tab.text(f'.job-group[data-group="{sid}"] .steps-line')
            check(tab.js(f"!document.querySelector('.job-group[data-group=\"{sid}\"]').classList.contains('open')") and line == "›".join(names[k] + (f" ×{n}" if n > 1 else "") for (k, _), n in runs),
                  f"a meeting whose work is done is one row, its steps named in the order they ran ({line!r})")
            tab.click(f'.job-group[data-group="{sid}"] .disclose')
            rows = tab.js(f"document.querySelectorAll('.job-group[data-group=\"{sid}\"] .job.step').length")
            check(rows == len(sync), f"a click opens it on a row for each step ({rows} of {len(sync)})")
            tab.click(f'.job-group[data-group="{sid}"] .group-row .c-model')
            check(tab.js(f"!document.querySelector('.job-group[data-group=\"{sid}\"]').classList.contains('open')"), "and a click anywhere on its row but the link closes it")
            tab.click(f"{waiting} .group-row [data-cancel]")
            tab.wait(f"!document.querySelector('{waiting} [data-cancel]')", what="the waiting meeting's job to be cancelled")
            check(not any(j["status"] in ("queued", "running") for j in ui("GET", "/sessions/c1b2c3d4e5f6")["jobs"]), "the waiting meeting's Cancel cancels its waiting steps")
        finally:
            talkers.gate.set()
        assert app.jobs.wait_idle(60), "the held job didn't finish"
        talkers.gate = None
        tab.wait(f"(document.querySelector('{busy} .badge') || {{textContent: ''}}).textContent === 'Done'", what="the meeting's work to be done")
        check(tab.js(f"document.querySelector('{busy}').classList.contains('open')"), "a meeting that finishes while it is watched stays open")
        shot("12-jobs")
        open_page("#/jobs", ".job-group", 390, 844, True)
        check(tab.js("document.documentElement.scrollWidth") == 390, "at phone width the Jobs page is as wide as the window")

        print("13. A voice's sample, where it is named")
        # The meeting of five voices that each speak twice: the first voice's turns, as the page finds them.
        open_page("#/session/c1b2c3d4e5f6", "#transcript .line")
        tab.js("document.getElementById('audio').pause()")
        five = ui("GET", "/sessions/c1b2c3d4e5f6")
        lines, said_by = five["session"]["recordings"][0]["transcript"], five["speakers"][five["session"]["recordings"][0]["id"]]
        voice = int(tab.js("document.querySelector('#transcript .turn .who').dataset.nameVoice"))
        turns = []
        for i, v in enumerate(said_by):
            if v == voice:
                if turns and turns[-1][2] == i - 1:
                    turns[-1] = (turns[-1][0], lines[i]["e"], i)
                else:
                    turns.append((lines[i]["s"], lines[i]["e"], i))
        turns = sorted((t for t in turns if t[1] - t[0] >= 1500), key=lambda t: t[0] - t[1])
        tab.click(f'#transcript .turn .who[data-name-voice="{voice}"]')
        hear = "#transcript .name-pop [data-sample]"
        tab.wait(f"!!document.querySelector('{hear}')", what="the sample button in the name field")
        check(tab.text(hear) == "Hear them" and len(turns) == 2, f"the name field under a name offers a few seconds of the voice ({tab.text(hear)!r}, {len(turns)} turns)")
        y, before = tab.js("[scrollY, document.querySelector('#transcript').scrollTop]"), tab.js(now)
        tab.js(f"document.querySelector('{hear}').click()")
        tab.wait(f"!document.getElementById('audio').paused && {now} * 1000 >= {turns[0][0] - 150}", what="the sample to play")
        at = tab.js(now) * 1000
        check(turns[0][0] - 150 <= at < turns[0][0] + 2000 and tab.text(hear) == "Stop", f"it plays the voice's longest turn ({at / 1000:.1f} s; the turn starts at {turns[0][0] / 1000:.1f} s), and the button stops it")
        tab.wait("document.getElementById('audio').paused", timeout=12, what="the sample to end")
        check(abs(tab.js(now) - before) < 0.3 and all(abs(a - b) < 2 for a, b in zip(tab.js("[scrollY, document.querySelector('#transcript').scrollTop]"), y)) and tab.js(f"!!document.querySelector('{hear}')"),
              f"when it ends the playback is back where it was ({tab.js(now):.1f} s), and the transcript and the name field haven't moved")
        check(tab.text(hear) == "Hear another", "the button then offers another moment of the voice")
        tab.js(f"document.querySelector('{hear}').click()")
        tab.wait(f"!document.getElementById('audio').paused && {now} * 1000 >= {turns[1][0] - 150}", what="another sample to play")
        check(turns[1][0] - 150 <= tab.js(now) * 1000 < turns[1][0] + 2000, f"which plays its other turn ({tab.js(now):.1f} s)")
        tab.js(f"document.querySelector('{hear}').click()")
        tab.wait("document.getElementById('audio').paused", what="the sample to stop")
        check(abs(tab.js(now) - before) < 0.3, "and Stop stops it, back where the playback was")
        key(tab, "Escape", "Escape", 27)
        tab.click('#side-tabs .tab[data-side="speakers"]')
        tab.click(f'#tab-speakers .voice[data-voice="{voice}"] [data-expand]')
        check(tab.js(f"!!document.querySelector('#tab-speakers .voice[data-voice=\"{voice}\"] .voice-body [data-sample]')"), "a speaker's row in the Speakers tab has it too")

        print("14. A wide window: the page fits it, and the conversation scrolls in its card")
        # A window short enough that the meeting's eleven lines don't fit in it.
        card = "document.querySelector('#transcript')"
        open_page(f"#/session/{sid}", "#transcript .line", 1440, 640)
        tab.js("document.getElementById('audio').pause()")
        check(tab.js("document.documentElement.scrollHeight <= innerHeight + 1"), f"the page itself doesn't scroll ({tab.js('document.documentElement.scrollHeight')} px in a {tab.js('innerHeight')} px window)")
        check(tab.js(f"{card}.scrollHeight > {card}.clientHeight + 40 && /auto|scroll/.test(getComputedStyle({card}).overflowY)"), "the conversation scrolls in its own card")
        seen = "(sel) => { const r = document.querySelector(sel).getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight && r.height > 0; }"
        check(tab.js(f"(() => {{ const seen = {seen}; return ['#title', '#side-tabs', '#tab-panels', '#player'].every(seen) && (!document.querySelector('#notices .notice') || seen('#notices')); }})()"),
              "the title, the notices, the panel and the player are all in the window")
        open_page(f"#/session/{sid}?t=95000", "#transcript .line.active", 1440, 640)
        tab.js("document.getElementById('audio').pause()")
        time.sleep(0.8)
        inside = f"(() => {{ const l = document.querySelector('#transcript .line.active').getBoundingClientRect(), c = {card}.getBoundingClientRect(); return l.top >= c.top && l.bottom <= c.bottom; }})()"
        check(tab.js(inside) and tab.js(f"{card}.scrollTop") > 0 and tab.js("scrollY") == 0, "a link to a moment scrolls the card, not the page, to its line")
        # Following the playback, then scrolling by hand.
        click_at(tab, line_point(0))
        tab.wait("!document.getElementById('audio').paused", what="the audio to play")
        tab.wait(f"{card}.scrollTop < 5", timeout=5, what="the card to follow the line played")
        box = tab.js(f"(() => {{ const r = {card}.getBoundingClientRect(); return {{x: r.x + r.width / 2, y: r.y + r.height / 2}}; }})()")
        tab.call("Input.dispatchMouseEvent", type="mouseWheel", x=box["x"], y=box["y"], deltaX=0, deltaY=600)
        tab.wait("!document.querySelector('#follow').checked", what="the following to stop")
        tab.wait("!document.querySelector('#now-pill').hidden", what="the way back to the line played")
        check(True, "scrolling the card by hand while it plays stops the following, and offers the way back")
        tab.click("#now-pill")
        tab.wait(f"document.querySelector('#follow').checked && {inside}", what="the line played to be in view again")
        check(True, "which brings the line played back into view")
        tab.js("document.getElementById('audio').pause()")
        # Page Down from the top: a page of the card, or what is left of it; Home: its start.
        tab.wait(f"(() => {{ const c = {card}, at = c.scrollTop; return new Promise((done) => setTimeout(() => done(c.scrollTop === at), 400)); }})()", what="the card to come to rest")
        tab.js(f"{card}.scrollTo({{top: 0}})")
        tab.js("document.activeElement && document.activeElement.blur()")
        key(tab, "PageDown", "PageDown", 34)
        tab.wait(f"{card}.scrollTop > 0 && {card}.scrollTop >= Math.min({card}.clientHeight * 0.8, {card}.scrollHeight - {card}.clientHeight) - 2", timeout=5, what="Page Down to scroll the card")
        key(tab, "Home", "Home", 36)
        tab.wait(f"{card}.scrollTop === 0", timeout=5, what="Home to take the card to its start")
        check(tab.js("scrollY") == 0, "Page Down and Home scroll the conversation, not the page")
        shot("14-fits-the-window")

        print("15. Settings: letting agents in (MCP)")
        open_page("#/settings", "#agents h2")
        tab.wait("!!document.querySelector('#agent-on')", what="the button that lets agents in")
        check(ui("GET", "/agents")["token"] is None and client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 404,
              "agents aren't let in until somebody says so")
        tab.click("#agent-on")
        tab.wait("!!document.querySelector('#agent-token')", what="the token")
        token = ui("GET", "/agents")["token"]
        check(token not in tab.text("#agents") and "•" in tab.text("#agent-token"), "letting them in makes a token, hidden until it is asked for, in the command too")
        tab.click("#agent-show")
        tab.wait(f"document.querySelector('#agent-token').textContent === {token!r}", what="the token to show")
        command = tab.text("#agent-command")
        check(command == f'claude mcp add --transport http audiocool {base}/mcp --header "Authorization: Bearer {token}"', f"the command for Claude Code has this server's address and the token ({command[:58]}…)")
        listed = client.post("/mcp", headers={"Authorization": f"Bearer {token}"}, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        check(listed.status_code == 200 and len(listed.json()["result"]["tools"]) == 13, "and the token lets an agent in")
        tab.js("window.confirm = () => true")
        tab.click("#agent-off")
        tab.wait("!!document.querySelector('#agent-on')", what="agents to be shut out")
        check(ui("GET", "/agents")["token"] is None and client.post("/mcp", headers={"Authorization": f"Bearer {token}"}, json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 404,
              "and letting no agent in takes the token back")
        shot("15-agents")
        check(not tab.problems, f"the page's script raised nothing in all of this ({tab.problems})")
    finally:
        chrome.close()
        server.should_exit = True
        thread.join(10)
        app.close()
        shutil.rmtree(work, ignore_errors=True)
    print(f"\n{'FAILED: ' + '; '.join(failures) if failures else 'All of it came out right.'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
