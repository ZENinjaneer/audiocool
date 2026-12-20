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
    Code, the token at work, and taken back;
16. slides, in a talk drawn here (DECK: invented words on plain shapes) and found by a stand-in for
    the finder (tests/slide_standins.py): their marks on the seek bar, the slide of the moment
    pointed at, a click on a mark and between marks, the current slide over the panel's tabs as
    the audio plays and where nothing is shared, the one before and after, the slide enlarged and
    its keys (the page's own kept from it, a field typed in, the page drawn again or left under
    it), its words, folding it away (and finding it folded after a reload; nothing fetched while
    folded; folded at first on a narrow window), the keyboard, dark and narrow windows, a hit of
    the search on a slide, recordings without slides, finding the slides of a recording from the
    page, and a session of two recordings (the box's shape, a recording's own job);
17. each speaker's picture, as the server gives it: cut from their own tile (who has one and who
    hasn't, pinned against the server's rule, one address, the names lining up), or remembered by
    the voice library and shown in a meeting without a video; the person's picture in Settings,
    forgotten there and allowed again; a picture that can't be had, and a deleted video;
18. a line's controls and who said a line: the pointer moved step by step from a line that ends
    in the middle of a row to its pencil, with the page's rules of before (the pencil goes) and
    now (it stays); the line's menu; a line given to another of the meeting's speakers, a line
    and the rest of its turn to a new speaker, a name typed in, a person of the voice library;
    given back, one line and the rest of a turn; a reload; the keyboard, a right click, the
    playback moving on; the warning before the voices are told apart again; a narrow window,
    with the mouse and with a finger;
19. samples of a voice: one too short to be recognized by remembered from where it is named, and
    what the field says before and after a name is typed; one too short to keep at all; the person
    in Settings, not recognized yet; a second sample from another meeting taking her over the
    line, and the meeting of the first matched again, her other voice there named by her voice; a
    later meeting naming her by her voice; a sample deleted in Settings, and the names her voice
    gave going with it; Settings rounding down; a name typed in another case, compared as the
    server compares names.

``--shots`` saves screenshots along the way. Needs Chrome or Chromium on the PATH; nothing else
beyond the app's own environment. The browser is driven as in record_check.py.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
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
#: How long the pointer rests on a speaker's picture before it is shown larger (FACE_REST_MS in app.js), in seconds.
FACE_REST_S = 0.3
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


#: A talk with slides, drawn here (invented words, plain shapes): each slide's stretch in seconds
#: into the recording, its title and its lines. None is a stretch with nothing shared; a slide
#: shown again is named by the number of the one it repeats.
DECK_SIZE = (1280, 720)
DECK = [
    (0, 8, None),
    (8, 40, ("Planting the herb garden", ["Basil, thyme and rosemary", "Raised beds by the fence", "Water at dawn"])),
    (40, 70, ("Soil and compost", ["Two parts loam to one of compost", "Turn the heap every fortnight"])),
    (70, 85, ("The watering rota", ["Monday: Ada", "Wednesday: Grace", "Friday: whoever is nearest"])),
    (85, 100, None),
    (100, 120, ("Budget for seedlings", ["Trays and labels", "A second hose"])),
    (120, 135, 1),
    (135, 150, ("Questions", [])),
]
DECK_COLOURS = [(28, 58, 112), (24, 96, 80), (112, 48, 40), (70, 40, 110), (40, 40, 48)]


def deck_frame(slide: tuple[str, list[str]] | None, number: int = 0) -> np.ndarray:
    """A frame of a screen recording of a talk: a slide filling the picture (a title, a coloured
    band, its lines and a block), or, where nothing is shared, a camera's view of an empty room."""
    from PIL import Image, ImageDraw, ImageFont

    width, height = DECK_SIZE
    if slide is None:
        image = Image.new("RGB", DECK_SIZE, (52, 54, 60))
        draw = ImageDraw.Draw(image)
        draw.ellipse((width // 2 - 90, height // 2 - 140, width // 2 + 90, height // 2 + 40), fill=(92, 96, 106))
        draw.rectangle((width // 2 - 170, height // 2 + 60, width // 2 + 170, height // 2 + 260), fill=(92, 96, 106))
        return np.array(image)
    title, lines = slide
    colour = DECK_COLOURS[number % len(DECK_COLOURS)]
    image = Image.new("RGB", DECK_SIZE, (246, 244, 238))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, width, 150), fill=colour)
    draw.text((70, 48), title, fill=(255, 255, 255), font=ImageFont.load_default(size=56))
    body = ImageFont.load_default(size=36)
    for i, line in enumerate(lines):
        draw.ellipse((78, 222 + 72 * i, 96, 240 + 72 * i), fill=colour)
        draw.text((120, 210 + 72 * i), line, fill=(40, 40, 44), font=body)
    draw.rounded_rectangle((width - 380, 220, width - 80, 560), radius=24, fill=tuple(min(255, c + 110) for c in colour))
    draw.text((70, height - 60), f"{number + 1}", fill=(120, 120, 120), font=ImageFont.load_default(size=24))
    return np.array(image)


def deck_numbers() -> list[int | None]:
    """The number of the slide each stretch of DECK shows (the first showing of each counts), or None."""
    numbers: list[int | None] = []
    for _, _, slide in DECK:
        numbers.append(None if slide is None else numbers[slide] if isinstance(slide, int) else sum(1 for _, _, x in DECK[:len(numbers)] if isinstance(x, tuple)))
    return numbers


def deck_video(path: Path, fps: int = 2, pitch: int = 300) -> Path:
    """The talk as a screen recording, a tone for each stretch (from ``pitch`` up: another
    pitch makes another file of the same talk, which an import doesn't take for the first)."""
    from standins import write_meeting

    frames, sound = [], []
    for (start, end, slide), number in zip(DECK, deck_numbers()):
        shown = DECK[slide][2] if isinstance(slide, int) else slide
        frames += [deck_frame(shown, number or 0)] * ((end - start) * fps)
        sound.append(tone(end - start, pitch + 40 * len(sound)))
    return write_meeting(path, frames, fps, np.concatenate(sound))


def deck_found() -> list[dict]:
    """What the finder of slides would find in the talk (slides.find's shape): each slide's stretch,
    the moment of its picture, the whole picture as its box, and the first showing of one shown again."""
    found, first = [], {}
    for k, (start, end, slide) in enumerate(DECK):
        if slide is None:
            continue
        first[k] = len(found)
        found.append({"t": start * 1000, "end": end * 1000, "shot": start * 1000 + 2000, "box": None, "again": first[slide] if isinstance(slide, int) else None})
    return found


def deck_words(picture: np.ndarray, reader=None) -> str:
    """The words "read" on a slide of the talk: its title and lines, told by the colour of its band
    (the last slide's are none, as for a slide whose words couldn't be read)."""
    band = picture[20, 20].astype(int)
    number = min(range(len(DECK_COLOURS)), key=lambda n: int(np.abs(np.array(DECK_COLOURS[n]) - band).sum()))
    slides_shown = [slide for _, _, slide in DECK if isinstance(slide, tuple)]
    if number >= len(slides_shown) - 1:
        return ""
    title, lines = slides_shown[number]
    return "\n".join([title, *lines])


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
    from audiocool_desktop import naming
    from audiocool_desktop import slides as slides_module
    from audiocool_desktop.app import App
    from audiocool_desktop.config import Config
    from audiocool_desktop.engines import ModelSpec, Registry
    from audiocool_desktop.engines.fake import FakeLive
    from audiocool_desktop.server import create_app
    from audiocool_desktop.summaries import Summaries
    from slide_standins import StandInFinder
    from standins import FILLS, FakeEmbedder, FakeReader, TalkersEngine, WordsEngine, meeting_frame, write_meeting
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

    class Finder(StandInFinder):
        """The stand-in that finds the slides: the drawn talk's in a picture of its size, none in
        any other; it waits while a check holds it (``gate``), and stops when it is cancelled."""

        gate = None

        def __call__(self, path, info, progress=lambda f, phase=None: None, cancelled=lambda: False):
            while self.gate is not None and not self.gate.wait(0.05):
                if cancelled():
                    raise slides_module.Cancelled()
            self.found = deck_found() if info.get("width") == DECK_SIZE[0] else []
            return super().__call__(path, info, progress, cancelled)

    finder = Finder()
    app = App(config, Registry(specs, cuda=False), live=FakeLive(), reader=FakeReader(PEOPLE), embedder=FakeEmbedder(), summaries=summaries,
              finder=finder, read_slide=deck_words)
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

    # A talk with slides (part 16): its slides are found by themselves after the import. A second
    # copy of it whose slides haven't been looked for (that job was stopped), and a session of two
    # recordings, the second with slides.
    talk = deck_video(work / "Garden talk.mp4")
    talk_id = ui("POST", "/import/path", json={"path": str(talk)})["id"]
    assert app.jobs.wait_idle(180), "the talk's jobs didn't finish"
    talk_rec = app.library.get(talk_id).session["recordings"][0]["id"]
    assert len((app.library.get(talk_id).slides(talk_rec) or {"items": []})["items"]) == len(deck_found()), "the talk's slides weren't found"
    finder.gate = threading.Event()
    try:
        retake = deck_video(work / "Garden talk, second take.mp4", pitch=320)
        untried = ui("POST", "/import/path", json={"path": str(retake)})["id"]
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline and not any(j["kind"] == "slides" and j["status"] == "running" for j in ui("GET", f"/sessions/{untried}")["jobs"]):
            time.sleep(0.1)
        for j in ui("GET", f"/sessions/{untried}")["jobs"]:
            if j["kind"] == "slides" and j["status"] in ("queued", "running"):
                ui("DELETE", f"/jobs/{j['id']}")
    finally:
        finder.gate.set()
    assert app.jobs.wait_idle(60)
    finder.gate = None
    assert app.library.get(untried).slides(app.library.get(untried).session["recordings"][0]["id"]) is None, "the second take's slides were looked for"
    two = "f1b2c3d4e5f6"
    pieces = {}
    for n, seconds in ((1, 20), (2, 30)):
        audio.encode_aac(tone(seconds, 330 * n, 44_100), work / f"two-{n}.m4a")
        pieces[f"recording-{n}.m4a"] = (work / f"two-{n}.m4a").read_bytes()
    auth = {"Authorization": f"Bearer {config.token}"}
    assert client.put(f"/api/v1/sessions/{two}", headers=auth, json={"session": {
        "version": 1, "id": two, "title": "Two parts", "createdAt": 1790000000000, "updatedAt": 1790000000000, "notes": [],
        "recordings": [{"id": f"r{n}", "file": f"recording-{n}.m4a", "createdAt": 1790000000000 + n * 60_000, "durationMs": s * 1000} for n, s in ((1, 20), (2, 30))]},
        "files": {name: len(data) for name, data in pieces.items()}}).status_code == 200
    for name, data in pieces.items():
        assert client.put(f"/api/v1/sessions/{two}/files/{name}", headers=auth, content=data).status_code == 204
    # (Its second recording's slides as a job would keep them: their pictures in the session's
    # slides folder, their record in the sidecar. The first is squarer than the rest, which are up
    # longer, as a recording's first shared picture can be; the second has more words than its box holds.)
    from PIL import Image

    entry = app.library.get(two)
    (entry.folder / "slides").mkdir(exist_ok=True)
    second = []
    for k, (start, end, slide) in enumerate(DECK[1:4]):
        name, size = f"slide-2-0a1b2c3d-{k}.jpg", (480, 360) if k == 0 else (640, 360)
        Image.fromarray(deck_frame(slide, k)).resize(size).save(entry.folder / "slides" / name, quality=88)
        words = "\n".join([slide[0], *[f"Row {n} of the planting plan" for n in range(1, 41)]]) if k == 1 else slide[0]
        second.append({"id": str(k * 10_000), "t": k * 10_000, "end": (k + 1) * 10_000, "shot": k * 10_000 + 1000, "box": None, "file": name,
                       "width": size[0], "height": size[1], "again": None, "text": words})
    app.library.set_slides(two, "r2", {"at": int(time.time() * 1000), "method": "drawn", "frames": 60, "stepMs": 500, "items": second})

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

    def eventually(expression: str, timeout: float = 5.0) -> bool:
        """Whether a script's condition comes true within ``timeout`` seconds: for a check that
        waits (where ``tab.wait`` is a step, and fails the run)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if tab.js(expression):
                    return True
            except RuntimeError:
                pass  # (an element it reads isn't there: not yet)
            time.sleep(0.1)
        return False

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

    def open_person(row: str) -> None:
        """A person's line in Settings' voice library, opened (by a click on it) on the rest of what is kept of them."""
        if not tab.js(f"document.querySelector({row!r}).open"):
            tab.click(f"{row} summary")
            tab.wait(f"document.querySelector({row!r}).open", what=f"{row} open")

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
        open_page("#/settings/summaries", "#auto-recap")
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
            names = {"transcribe": "Transcribing", "screen": "Reading the screen", "voices": "Matching voices", "speakers": "Telling voices apart", "recap": "Writing the summary",
                     "slides": "Finding the slides"}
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
        open_page("#/settings/phone", "#agents h2")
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

        print("16. Slides: on the seek bar, over the panel's tabs, enlarged, their words, found from the page")
        talk_detail = ui("GET", f"/sessions/{talk_id}")
        items = talk_detail["slides"][talk_rec]["items"]
        found = deck_found()
        check([(x["t"], x["end"]) for x in items] == [(f["t"], f["end"]) for f in found] and items[4]["again"] == items[0]["id"] and items[0]["text"].startswith("Planting"),
              f"the server has the talk's slides as the stand-in found them ({len(items)}), the one shown again pointing at the first")
        audio_el = "document.getElementById('audio')"
        playing = f"!{audio_el}.paused"

        def at_moment(ms: int) -> str:
            return (f"(() => {{ const r = document.querySelector('#seek').getBoundingClientRect(), d = {audio_el}.duration * 1000;"
                    f" return {{x: r.x + r.width * {ms} / d, y: r.y + r.height / 2}}; }})()")

        def mark(k: int) -> str:
            return (f"(() => {{ const m = document.querySelector('#seek .seek-slide[data-slide=\"{k}\"]'), r = document.querySelector('#seek').getBoundingClientRect();"
                    " if (!m) return null; const b = m.getBoundingClientRect(); return {x: b.x + b.width / 2, y: r.y + r.height / 2}; })()")

        def hover(where: str) -> None:
            point = tab.wait(where, what=f"a place to point at ({where[:50]})")
            tab.call("Input.dispatchMouseEvent", type="mouseMoved", x=point["x"], y=point["y"])

        def away() -> None:
            """The pointer off the seek bar (and off anything else that shows something on hover)."""
            tab.call("Input.dispatchMouseEvent", type="mouseMoved", x=2, y=2)

        def go_to(seconds: float) -> None:
            """Puts the playback at a moment, paused, as the seek bar's keys would."""
            # (Done when the seek has been handled: the page's own handler of it comes before this one.)
            tab.js(f"(() => {{ const a = {audio_el}; window.seekDone = false; a.addEventListener('seeked', () => {{ window.seekDone = true; }}, {{once: true}}); a.pause(); a.currentTime = {seconds}; }})()")
            tab.wait(f"window.seekDone && Math.abs({now} - {seconds}) < 0.05", what=f"the playback at {seconds} s")

        count = "document.querySelector('#slide-count').textContent"
        picture = "document.querySelector('#slide-img').getAttribute('src')"
        open_page(f"#/session/{talk_id}", "#slide-now:not([hidden]) #slide-img[src]")
        tab.wait(f"{audio_el}.duration > 0 && document.querySelectorAll('#seek .seek-slide').length > 0", what="the seek bar with the slides' marks")
        lefts = tab.js("[...document.querySelectorAll('#seek .seek-slide')].map(m => parseFloat(m.style.left))")
        length = tab.js(f"{audio_el}.duration") * 1000
        check(len(lefts) == len(items) and all(abs(left - x["t"] / length * 100) < 0.2 for left, x in zip(lefts, items)),
              f"a mark on the seek bar where each slide comes up ({len(lefts)} marks)")
        check(tab.js("document.querySelectorAll('#seek .seek-marker, #seek .seek-flag').length") == 0 and tab.js("getComputedStyle(document.querySelector('#seek .seek-slide')).backgroundColor")
              != tab.js("getComputedStyle(document.querySelector('#seek .seek-fill')).backgroundColor"), "drawn otherwise than the notes' markers and the review's flags (a line across the track)")
        side_top = tab.js("document.querySelector('#slide-now').getBoundingClientRect().top - document.querySelector('#side').getBoundingClientRect().top")
        check(side_top < 4 and tab.js("document.querySelector('#slide-now').compareDocumentPosition(document.querySelector('#side-tabs')) & Node.DOCUMENT_POSITION_FOLLOWING") > 0,
              "the current slide is at the top of the panel, over its tabs")
        # (The colours of the panel, the slide's box and the marks on the bar, to tell the dark theme by.)
        themed = ("['#side', '#slide-pic', '#seek .seek-slide', '#slide-count'].map(s => { const c = getComputedStyle(document.querySelector(s));"
                  " return [c.backgroundColor, c.borderTopColor, c.color].join(' '); })")
        light = tab.js(themed)

        # Pointing at the bar: the slide up at that moment, whichever it is, without aiming at a mark.
        go_to(50)
        hover(at_moment(55_000))
        tab.wait("!document.querySelector('#seek .seek-hover').hidden && !document.querySelector('#seek .seek-pic').hidden", what="the slide over the time")
        tip = tab.text("#seek .seek-hover")
        check(tab.js("document.querySelector('#seek .seek-pic').getAttribute('src')") == items[1]["thumb"] and tip.startswith("00:5") and "Slide 2" in tip,
              f"pointing at the bar shows the small picture of the slide up then, with the time ({tip!r})")
        tab.wait("document.querySelector('#seek .seek-pic').complete && document.querySelector('#seek .seek-pic').naturalWidth > 0", what="the small picture to load")
        inside = tab.js("(() => { const r = document.querySelector('#seek .seek-hover').getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && r.top >= 0; })()")
        check(inside and tab.js("document.querySelector('#seek .seek-pic').naturalWidth") <= 400, "a small one (the thumb), inside the window")
        thumbs = "performance.getEntriesByType('resource').filter(e => e.name.includes('/slides/') && e.name.includes('?w=')).sort((a, b) => a.startTime - b.startTime)"
        tab.wait(f"{thumbs}.length >= {len(items)}", what="the other slides' small pictures")
        fetched = tab.js(f"{thumbs}.map(e => [new URL(e.name).pathname + new URL(e.name).search, e.startTime, e.responseEnd])")
        # (Pointed at slide 2: it alone, then four at once, the nearest, which start together; the last when one of them is done.)
        names, first = list(dict.fromkeys(f[0] for f in fetched)), fetched[0]
        rest = [f for f in fetched if f[0] != first[0]]
        batch = [f for f in rest if f[0] != items[5]["thumb"]]
        last = next((f for f in rest if f[0] == items[5]["thumb"]), None)
        check(first[0] == items[1]["thumb"] and set(names) == {x["thumb"] for x in items} and all(f[1] >= first[2] - 1 for f in rest)
              and last is not None and last[1] >= min(f[2] for f in batch) - 1,
              "the small pictures are fetched once the bar is pointed at: the one pointed at first and alone, then the others, a few at a time")
        shot("16-hover")
        hover(at_moment(92_000))
        tab.wait("document.querySelector('#seek .seek-pic').hidden", what="no picture where nothing is shared")
        check(tab.text("#seek .seek-hover").startswith("01:3"), "where nothing was shared it shows the time alone")
        hover(at_moment(items[2]["t"] + 300))
        tab.wait("!!document.querySelector('#seek .seek-slide.near')", what="the mark pointed at to stand out")
        check(tab.js("document.querySelector('#seek .seek-slide.near').dataset.slide") == "2" and tab.text("#seek .seek-hover").startswith("01:10"),
              "on a slide's mark, the mark stands out and the time is the slide's start")

        # A click on a mark plays from its slide; a click elsewhere seeks to where it is.
        click_at(tab, mark(3))
        tab.wait(f"{playing} && {now} >= {items[3]['t'] / 1000 - 0.05}", what="the audio to play from the slide's start")
        check(abs(tab.js(now) - items[3]["t"] / 1000) < 2, f"a click on a slide's mark plays from that slide's start ({tab.js(now):.1f} s)")
        tab.js(f"{audio_el}.pause()")
        click_at(tab, at_moment(58_000))
        tab.wait(f"Math.abs({now} - 58) < 1", what="the click between the marks to seek")
        check(abs(tab.js(now) - 58) < 0.8, f"a click between the marks seeks to that moment, as before ({tab.js(now):.1f} s)")
        tab.js(f"{audio_el}.pause()")
        away()

        # Playing: the picture changes as a slide comes up, and nothing else on the page is drawn again or moves.
        go_to(items[1]["t"] / 1000 + 5)
        check(tab.js(count) == "Slide 2 of 6" and tab.js(picture) == items[1]["url"], f"the slide on screen at the playback is the one shown ({tab.js(count)})")
        tab.js("document.querySelector('#seek').dataset.kept = 'yes'; document.querySelector('#slide-img').dataset.kept = 'yes'")
        place = "(() => { const p = document.querySelector('#slide-pic').getBoundingClientRect(), t = document.querySelector('#side-tabs').getBoundingClientRect(); return [p.top, p.height, t.top].map(Math.round); })()"
        before = tab.js(place)
        go_to(items[2]["t"] / 1000 - 1.2)
        tab.js(f"{audio_el}.play()")
        tab.wait(f"document.querySelector('#slide-count').textContent === 'Slide 3 of 6' && {picture} === {items[2]['url']!r}", timeout=6, what="the next slide as the audio plays on")
        check(tab.js(now) >= items[2]["t"] / 1000 - 0.1 and tab.js(playing), f"as the audio plays, the picture changes when the next slide comes up ({tab.js(now):.1f} s)")
        check(tab.js("document.querySelector('#seek').dataset.kept === 'yes' && document.querySelector('#slide-img').dataset.kept === 'yes'") and tab.js(place) == before,
              "with the player and the picture's box left as they were: only the picture is swapped")
        tab.js(f"{audio_el}.pause()")
        go_to(92)
        check(tab.js("document.querySelector('#slide-pic').classList.contains('off')") and tab.text("#slide-off") == "Nothing shared now" and tab.js(count) == "Slide 3 of 6"
              and tab.js(picture) == items[2]["url"] and tab.js(place) == before,
              "where nothing is shared, the last slide stays in its place, faded, saying so")
        go_to(2)
        check(tab.text("#slide-off") == "First slide at 00:08" and tab.js(count) == "6 slides" and tab.js(picture) == items[0]["url"] and tab.js("document.querySelector('#slide-prev').disabled"),
              f"before the first slide, the first, faded, with when it comes up ({tab.text('#slide-off')!r})")

        # The one before and after: the audio goes to its start.
        go_to(50)
        tab.click("#slide-next")
        tab.wait(f"Math.abs({now} - {items[2]['t'] / 1000}) < 0.05", what="the slide after")
        check(tab.js(count) == "Slide 3 of 6", "the arrow after the count seeks to the next slide's start")
        tab.click("#slide-prev")
        tab.wait(f"Math.abs({now} - {items[1]['t'] / 1000}) < 0.05", what="the slide before")
        check(tab.js(count) == "Slide 2 of 6", "and the one before it to the slide before")
        go_to(92)
        tab.click("#slide-prev")
        tab.wait(f"Math.abs({now} - {items[2]['t'] / 1000}) < 0.05", what="the faded slide's start")
        check(tab.js(count) == "Slide 3 of 6" and tab.js("!document.querySelector('#slide-pic').classList.contains('off')"), "where nothing is shared, the one before is the faded one")
        go_to(50)
        away()
        tab.wait("document.querySelector('#slide-img').complete", what="the picture")
        shot("16-wide")

        # Enlarged: the arrow keys go through the slides, Escape closes it, and the slide can be played from.
        tab.click("#slide-pic")
        tab.wait("!!document.querySelector('.slide-view img')", what="the slide enlarged")
        view_says = "document.querySelector('.slide-view strong').textContent"
        big = tab.js("(() => { const r = document.querySelector('.slide-view img').getBoundingClientRect(); return [r.width, r.height]; })()")
        check(tab.js("document.querySelector('.slide-view img').getAttribute('src')") == items[1]["url"] and tab.js(view_says) == "Slide 2 of 6" and big[0] > 1000 and big[0] / big[1] > 1.7,
              f"a click on the picture enlarges it over the page ({big[0]:.0f} x {big[1]:.0f})")
        check(tab.js("document.querySelector('.slide-view').getAttribute('role')") == "dialog" and "Soil and compost" in tab.js("document.querySelector('.slide-view img').alt"),
              f"as a dialog, the picture described by its words ({tab.js('document.querySelector(\".slide-view img\").alt')!r})")
        at = tab.js(now)
        key(tab, "ArrowRight", "ArrowRight", 39)
        tab.wait(f"{view_says} === 'Slide 3 of 6'", what="the next slide enlarged")
        key(tab, "ArrowRight", "ArrowRight", 39)
        tab.wait(f"{view_says} === 'Slide 4 of 6'", what="the one after")
        key(tab, "ArrowLeft", "ArrowLeft", 37)
        tab.wait(f"{view_says} === 'Slide 3 of 6'", what="back one")
        check(abs(tab.js(now) - at) < 0.01 and tab.js(f"{audio_el}.paused"), "the arrow keys go through the slides there, and leave the audio where it was")
        away()
        tab.wait("document.querySelector('.slide-view img').complete", what="the enlarged picture")
        shot("16-enlarged")
        tab.click(".slide-view [data-words]")
        tab.wait("!!document.querySelector('.slide-view .slide-view-words')", what="the words in the enlarged slide")
        check(tab.text(".slide-view .slide-view-words") == " ".join(items[2]["text"].split()) and "Ada" in tab.text(".slide-view .slide-view-words"), "its words can be shown under it")
        fits = tab.js("(() => { const c = document.querySelector('.slide-view-card').getBoundingClientRect(); return c.top >= 0 && c.bottom <= innerHeight; })()")
        check(fits, "with the picture made smaller to make room for them, all in the window")
        shot("16-enlarged-words")
        key(tab, "Escape", "Escape", 27)
        tab.wait("!document.querySelector('.slide-view')", what="Escape to close it")
        check(tab.js("document.activeElement === document.querySelector('#slide-pic')"), "Escape closes it, and the keyboard is back on the picture")
        key(tab, "Enter", "Enter", 13, "\r")
        tab.wait("!!document.querySelector('.slide-view')", what="Enter on the picture to enlarge it")
        tab.click(".slide-view [data-go='1']")
        tab.wait(f"{view_says} === 'Slide 3 of 6'", what="the arrow button")
        tab.click(".slide-view [data-play]")
        tab.wait(f"!document.querySelector('.slide-view') && {playing} && {now} >= {items[2]['t'] / 1000 - 0.05}", what="the audio to play from the enlarged slide")
        check(abs(tab.js(now) - items[2]["t"] / 1000) < 2 and tab.js(count) == "Slide 3 of 6", f"Play from this slide closes it and plays from that slide's start ({tab.js(now):.1f} s)")
        tab.js(f"{audio_el}.pause()")
        tab.click("#slide-pic")
        tab.wait("!!document.querySelector('.slide-view')", what="the slide enlarged again")
        tab.call("Input.dispatchMouseEvent", type="mousePressed", x=8, y=8, button="left", clickCount=1)
        tab.call("Input.dispatchMouseEvent", type="mouseReleased", x=8, y=8, button="left", clickCount=1)
        tab.wait("!document.querySelector('.slide-view')", what="a click beside the slide to close it")
        check(tab.js("document.activeElement === document.querySelector('#slide-pic')"), "a click beside it closes it too, the keyboard back on the picture")

        # The keys in the enlarged slide are its own: the page's (the transcript's, the player's,
        # the search's "/") don't reach the page under it, and a key with Ctrl is left alone.
        go_to(45)
        tab.js("window.keysSeen = []; window.addEventListener('keydown', (e) => setTimeout(() => window.keysSeen.push([e.key, e.defaultPrevented])), true)")
        tab.js("(() => { const f = document.querySelector('#follow'); if (!f.checked) f.click(); })()")
        tab.js(f"{audio_el}.play()")
        tab.wait(playing, what="the audio to play")
        tab.click("#slide-pic")
        tab.wait(f"{view_says} === 'Slide 2 of 6'", what="the slide enlarged while the audio plays")
        for name, code, virtual in (("PageDown", "PageDown", 34), ("ArrowDown", "ArrowDown", 40), ("End", "End", 35)):
            key(tab, name, code, virtual)
        tab.wait("window.keysSeen.length >= 3", what="the keys to be handled")
        check(tab.js("document.querySelector('#follow').checked") and tab.js(playing) and tab.js("!!document.querySelector('.slide-view')")
              and tab.js("window.keysSeen.every(([k, prevented]) => !prevented)"),
              f"Page Down, the arrow down and End in it leave the transcript following the playback, and do what the browser does with them ({tab.js('window.keysSeen')})")
        for kind in ("keyDown", "keyUp"):
            tab.call("Input.dispatchKeyEvent", type=kind, key="ArrowLeft", code="ArrowLeft", windowsVirtualKeyCode=37, modifiers=2)
        tab.wait("window.keysSeen.length >= 4", what="Ctrl and the arrow")
        check(tab.js(view_says) == "Slide 2 of 6" and tab.js("window.keysSeen[3]") == ["ArrowLeft", False], "Ctrl and an arrow are left to the browser: the slide stays")
        tab.js(f"{audio_el}.pause()")
        key(tab, "/", "Slash", 191, "/")
        tab.wait("window.keysSeen.length >= 5", what="the slash")
        check(tab.js("document.activeElement !== document.querySelector('#search-input') && !!document.querySelector('.slide-view')"), "“/” doesn't take the keyboard to the search box from behind it")
        # Typing in a field (the search box, gone to by hand) is typing: its arrows don't go through the slides.
        tab.js("document.querySelector('#search-input').focus()")
        key(tab, "ArrowLeft", "ArrowLeft", 37)
        tab.wait("window.keysSeen.length >= 6", what="the arrow in the search box")
        check(tab.js(view_says) == "Slide 2 of 6", "an arrow typed in a field doesn't change the slide")
        tab.type("rosem")
        tab.wait("location.hash.startsWith('#/search')", what="the search page")
        tab.wait("!!document.querySelector('.hit')", what="its hits")
        check(tab.js("!document.querySelector('.slide-view') && document.activeElement === document.querySelector('#search-input')"),
              "leaving the page closes it, and the keyboard stays where it went (in the search box)")

        # Drawn again under it (the session renamed): the slide is found again, the keyboard comes back to the new picture.
        open_page(f"#/session/{talk_id}", "#slide-now:not([hidden]) #slide-img[src]")
        go_to(50)
        tab.click("#slide-pic")
        tab.wait(f"{view_says} === 'Slide 2 of 6'", what="the slide enlarged")
        tab.js("document.querySelector('#slide-now').dataset.old = '1'")
        ui("PATCH", f"/sessions/{talk_id}", json={"title": "Garden talk, renamed"})
        tab.wait("!document.querySelector('#slide-now').dataset.old", timeout=15, what="the page to be drawn again under the enlarged slide")
        key(tab, "ArrowRight", "ArrowRight", 39)
        tab.wait(f"{view_says} === 'Slide 3 of 6'", what="the next slide after the redraw")
        said = tab.js("(document.querySelector('.slide-view [aria-live=\"polite\"]') || {textContent: ''}).textContent")
        check(said.startswith("Slide 3 of 6: The watering rota"), f"each step is said to a screen reader ({said[:40]!r})")
        key(tab, "Escape", "Escape", 27)
        tab.wait("!document.querySelector('.slide-view')", what="Escape")
        check(tab.js("document.activeElement === document.querySelector('#slide-pic') && document.activeElement.isConnected"),
              "after the page was drawn again under it, Escape puts the keyboard on the picture as it is drawn now")
        ui("PATCH", f"/sessions/{talk_id}", json={"title": "Garden talk"})
        tab.wait("document.querySelector('#title').textContent === 'Garden talk'", what="the title back")

        # The words on the slide, one click off the picture, in a box that keeps its size.
        go_to(50)
        check(tab.js("document.querySelector('#slide-words').hidden") and tab.text("#slide-words-btn") == "Text", "the words on the slide are out of the way, behind “Text”")
        tab.click("#slide-words-btn")
        tab.wait("!document.querySelector('#slide-words').hidden", what="the slide's words")
        words_box = "Math.round(document.querySelector('#slide-words').getBoundingClientRect().height)"
        tall = tab.js(words_box)
        check(tab.js("document.querySelector('#slide-words').textContent") == items[1]["text"] and tab.js("document.querySelector('#slide-words-btn').getAttribute('aria-expanded')") == "true",
              "“Text” shows the words read on it")
        go_to(items[5]["t"] / 1000 + 2)
        check(tab.text("#slide-words") == "No words were read on this slide." and tab.js(words_box) == tall, "a slide without words says so, in a box of the same size")
        tab.click("#slide-words-btn")
        check(tab.js("document.querySelector('#slide-words').hidden"), "and a second click puts them away")

        # Folded away, it stays folded: after a reload too.
        tab.click("#slide-fold")
        tab.wait("document.querySelector('#slide-pic').hidden", what="the picture folded away")
        folded_height = tab.js("document.querySelector('#slide-now').getBoundingClientRect().height")
        check(folded_height < 50 and tab.js(count).startswith("Slide") and tab.js("localStorage.getItem('ac-slide-folded')") == "1",
              f"the picture folds away, to a line with the count ({folded_height:.0f} px)")
        open_page(f"#/session/{talk_id}", "#slide-now:not([hidden])")
        check(tab.js("document.querySelector('#slide-pic').hidden && document.querySelector('#slide-now').classList.contains('folded')"), "and stays folded when the page is opened again")
        tab.click("#slide-fold")
        tab.wait("!document.querySelector('#slide-pic').hidden", what="the picture back")
        check(tab.js("localStorage.getItem('ac-slide-folded')") == "0", "until it is shown again")

        # The words go with the picture: folded away, "Text" says they are put away too, and a click on it shows both.
        go_to(50)
        tab.click("#slide-words-btn")
        tab.wait("!document.querySelector('#slide-words').hidden", what="the words")
        tab.click("#slide-fold")
        tab.wait("document.querySelector('#slide-pic').hidden", what="the picture folded away")
        check(tab.js("document.querySelector('#slide-words-btn').getAttribute('aria-expanded')") == "false" and tab.js("document.querySelector('#slide-words').hidden"),
              "folded with its words open, “Text” says they are put away")
        tab.click("#slide-words-btn")
        tab.wait("!document.querySelector('#slide-pic').hidden", what="“Text” to show the picture")
        check(tab.js("!document.querySelector('#slide-words').hidden && document.querySelector('#slide-words-btn').getAttribute('aria-expanded') === 'true'"),
              "and a click on it then shows the picture and its words")
        tab.click("#slide-words-btn")
        # Folded away, the slides' pictures aren't fetched as the audio goes from one to the next; shown again, the one up is.
        tab.click("#slide-fold")
        tab.wait("document.querySelector('#slide-pic').hidden", what="the picture folded away")
        whole = "performance.getEntriesByType('resource').filter(e => e.name.includes('/slides/') && !e.name.includes('?w=')).length"
        fetched_before = tab.js(whole)
        for seconds in (10, 45, 75, 105, 125, 140):
            go_to(seconds)
        check(tab.js(whole) == fetched_before and tab.js(count) == "Slide 6 of 6", f"folded, six slides go by without a picture fetched ({tab.js(whole) - fetched_before})")
        tab.click("#slide-fold")
        check(tab.js(f"!document.querySelector('#slide-pic').hidden && {picture} === {items[5]['url']!r}"), "shown again, the picture is that of the slide up")

        # The keyboard: the panel's slide controls have their names, and the Tab key reaches them.
        go_to(50)
        names = tab.js("['#slide-prev', '#slide-next', '#slide-fold'].map(s => document.querySelector(s).getAttribute('aria-label'))")
        pic_name = tab.js("[document.querySelector('#slide-pic').getAttribute('aria-label'), document.querySelector('#slide-img').alt, document.querySelector('#slide-pic').title]")
        check(all(names) and names[0] == "The slide before" and pic_name[0] is None and pic_name[1].startswith("Slide 2 of 6: Soil and compost. Two parts") and pic_name[2] == "Enlarge the slide",
              f"each control of it is named for the keyboard and a screen reader, the picture by its words ({names}, {pic_name[1][:50]!r})")
        order = []
        open_page(f"#/session/{talk_id}", "#slide-now:not([hidden])")  # (the Tab key goes on from the last control clicked, otherwise)
        go_to(50)  # (where there is a slide before: at the start "the slide before" is disabled, and passed over)
        for _ in range(40):
            key(tab, "Tab", "Tab", 9)
            order.append(tab.js("(() => { const e = document.activeElement; return e.id || (e.closest('#transcript') ? 'transcript' : ''); })()"))
        reached = all(x in order for x in ("play", "slide-prev", "slide-next", "slide-pic"))
        check(reached and order.index("play") < order.index("slide-prev") < order.index("slide-next") < order.index("slide-pic") and ("transcript" not in order or order.index("slide-pic") < order.index("transcript")),
              "the Tab key reaches them after the player and before the transcript's lines")

        # Dark, and a narrow window, where the slide is over the transcript and over the panel's tabs alike.
        tab.js("localStorage.setItem('ac-theme', 'dark')")
        open_page(f"#/session/{talk_id}", "#slide-now:not([hidden]) #slide-img[src]")
        go_to(50)
        tab.wait("document.querySelector('#slide-img').complete", what="the picture")
        away()
        shot("16-dark")
        dark = tab.js(themed)
        check(all(a != b for a, b in zip(dark, light)), f"the dark theme: the panel, the slide's box and its marks in the dark colours ({dark})")
        tab.js("localStorage.setItem('ac-theme', 'light')")
        # Until somebody chooses, folded on a narrow window (where it would leave little of the
        # transcript in view) and shown on a wide one; a choice made is kept on both.
        tab.js("localStorage.removeItem('ac-slide-folded')")
        open_page(f"#/session/{talk_id}", "#slide-now:not([hidden])", 390, 844, True)
        check(tab.js("document.querySelector('#slide-now').classList.contains('folded') && document.querySelector('#slide-pic').hidden && !document.querySelector('#slide-img').getAttribute('src')"),
              "where nobody has chosen, the slide starts folded on a narrow window, its picture not fetched")
        first_line = tab.js("Math.round(document.querySelector('#transcript .line').getBoundingClientRect().top)")
        check(first_line < 500, f"which leaves the transcript in view ({first_line} px down an 844 px window)")
        shot("16-narrow-folded")
        open_page(f"#/session/{talk_id}", "#slide-now:not([hidden]) #slide-img[src]")
        check(tab.js("!document.querySelector('#slide-pic').hidden") and tab.js("localStorage.getItem('ac-slide-folded')") is None, "and shown on a wide one")
        tab.js("localStorage.setItem('ac-slide-folded', '0')")
        open_page(f"#/session/{talk_id}", "#slide-now:not([hidden]) #slide-img[src]", 390, 844, True)
        go_to(50)
        above = tab.js("(() => { const s = document.querySelector('#slide-now').getBoundingClientRect(), t = document.querySelector('#transcript').getBoundingClientRect(); return s.height > 100 && s.bottom <= t.top && s.width > 300; })()")
        check(above and tab.js("document.documentElement.scrollWidth") == 390 and tab.js("getComputedStyle(document.querySelector('#tab-panels')).display") == "none",
              "on a narrow window the slide stands over the transcript, as wide as the window lets it")
        tab.wait("document.querySelector('#slide-img').complete", what="the picture")
        away()
        shot("16-narrow")
        tab.click('#view-tabs .tab[data-side="details"]')
        check(tab.js("!!document.querySelector('#slide-now').offsetParent && !!document.querySelector('#tab-details').offsetParent && !document.querySelector('#transcript').offsetParent"),
              "and over the panel's tab where that takes the transcript's place")
        check("6 slides shared on the screen" in tab.text("#d-slides") and tab.text("#d-slides [data-find-slides]") == "Find the slides again", f"whose Details say what was found ({tab.text('#d-slides')[:60]!r})")

        # Found by the search: "On a slide", opening the session at the slide.
        open_page("#/search?q=rosemary", ".hit")
        hits = tab.js("[...document.querySelectorAll('.hit')].map(h => [h.querySelector('.kind').className, h.querySelector('.kind').title, h.getAttribute('href'), h.querySelector('.kind').getAttribute('role'), h.querySelector('.kind').getAttribute('aria-label')])")
        check(len(hits) == 2 and all(k == "kind slide" and t == "On a slide" and role == "img" and label == t for k, t, _, role, label in hits) and tab.js("!!document.querySelector('.hit .kind.slide svg path')"),
              f"words on a slide are found, a hit at each showing, “On a slide” with its icon ({[h[1] for h in hits]})")
        shot("16-search")
        tab.click(".hit:last-child")
        tab.wait(f"location.hash.startsWith('#/session/{talk_id}') && {playing} && {now} >= {items[4]['t'] / 1000 - 0.05}", what="the session, playing from the slide")
        check(abs(tab.js(now) - items[4]["t"] / 1000) < 2 and tab.js(count) == "Slide 5 of 6" and tab.js(picture) == items[4]["url"],
              f"a click on the hit opens the session playing from that slide, which is the one shown ({tab.js(now):.1f} s, {tab.js(count)})")
        tab.js(f"{audio_el}.pause()")

        # Recordings without slides show none of this.
        open_page(f"#/session/{sid}", "#transcript .line")
        check(tab.js("document.querySelector('#slide-now').hidden && document.querySelectorAll('#seek .seek-slide').length === 0"), "a meeting in which nothing was shared shows no slides")
        tab.click('#side-tabs .tab[data-side="details"]')
        check("Nothing shared was found" in tab.text("#d-slides"), f"its Details say that nothing shared was found ({tab.text('#d-slides')[:70]!r})")
        open_page("#/session/a1b2c3d4e5f6", "#transcript .line")
        check(tab.js("document.querySelector('#slide-now').hidden && !document.querySelector('#d-slides') && !document.querySelector('[data-find-slides]')"),
              "one without a picture shows none of it, and offers no finding of slides")

        # A recording whose slides haven't been looked for: they are found from the page, and appear when the job is done.
        open_page(f"#/session/{untried}", "#transcript .line")
        check(tab.js("document.querySelector('#slide-now').hidden") and tab.js("document.querySelectorAll('#seek .seek-slide').length") == 0, "a talk whose slides haven't been looked for shows none")
        tab.click('#side-tabs .tab[data-side="details"]')
        check("looked for in this recording’s picture yet" in tab.text("#d-slides") and tab.text("#d-slides [data-find-slides]") == "Find the slides", f"its Details say so ({tab.text('#d-slides')[:70]!r})")
        tab.js("window.stillHere = true")
        tab.click("#more")
        check(tab.text(".menu-pop [data-find-slides]").startswith("Find the slides"), "the page's menu offers to find them")
        finder.gate = threading.Event()
        try:
            tab.click(".menu-pop [data-find-slides]")
            tab.wait("(document.querySelector('#banner .job-banner') || {textContent: ''}).textContent.includes('Finding the slides')", what="the job over the transcript")
            check(tab.js("document.querySelector('#d-slides [data-find-slides]').disabled") and "being looked for" in tab.text("#d-slides"),
                  "while they are being found the page says so, over the transcript and in Details, and the button waits")
            shot("16-finding")
        finally:
            finder.gate.set()
        tab.wait("!document.querySelector('#slide-now').hidden && document.querySelectorAll('#seek .seek-slide').length === 6", timeout=30, what="the slides to appear")
        check(tab.js("window.stillHere === true") and (tab.js(count).endswith("of 6") or tab.js(count) == "6 slides"), "when the job is done the slides appear, without the page being loaded again")
        finder.gate = None
        tab.wait("!document.querySelector('#banner .job-banner')", what="the job's banner to go")
        check("Find the slides again" in tab.text("#d-slides"), "and Details offer to find them again")

        # Several recordings: slides are a recording's, as its transcript is.
        open_page(f"#/session/{two}", "#player #seek")
        check(tab.js("document.querySelector('#slide-now').hidden && document.querySelectorAll('#seek .seek-slide').length === 0"), "the first recording of a session, without slides, shows none")
        tab.click('.rec-tab[data-rec="1"]')
        tab.wait("!document.querySelector('#slide-now').hidden && document.querySelectorAll('#seek .seek-slide').length === 3", what="the second recording's slides")
        check(tab.js(count) == "Slide 1 of 3" and tab.js(picture).split("/")[-1] == second[0]["file"], "its second recording shows its own")
        tab.click('.rec-tab[data-rec="0"]')
        tab.wait("document.querySelector('#slide-now').hidden", what="the first recording again")
        check(tab.js("document.querySelectorAll('#seek .seek-slide').length") == 0, "and going back to the first puts them away")
        # The box has the shape most of the time is spent on, not the first slide's (which is squarer here).
        tab.click('.rec-tab[data-rec="1"]')
        tab.wait("!document.querySelector('#slide-now').hidden", what="the second recording's slides")
        shape = tab.js("(() => { const r = document.querySelector('#slide-pic').getBoundingClientRect(); return r.width / r.height; })()")
        check(abs(shape - 16 / 9) < 0.03, f"the picture's box has the shape of most of the slides, weighed by how long each was up ({shape:.3f})")
        # A recording with slides and no picture kept: its Details say what was found, with nothing to find them again with.
        tab.click('#side-tabs .tab[data-side="details"]')
        check("3 slides shared on the screen" in tab.text("#d-slides") and tab.js("!document.querySelector('#d-slides [data-find-slides]') && !document.querySelector('#d-screen')"),
              f"a recording with slides but no picture kept has them in its Details, with no way to find them again ({tab.text('#d-slides')[:50]!r})")
        # Words longer than their box are scrolled with the keyboard, in the enlarged slide.
        tab.click("#slide-pic")
        tab.wait("!!document.querySelector('.slide-view')", what="the slide enlarged")
        key(tab, "ArrowRight", "ArrowRight", 39)
        tab.wait(f"{view_says} === 'Slide 2 of 3'", what="the slide with many words")
        tab.click(".slide-view [data-words]")
        tab.wait("!!document.querySelector('.slide-view .slide-view-words')", what="its words")
        tab.js("document.querySelector('.slide-view .slide-view-words').focus()")
        key(tab, "PageDown", "PageDown", 34)
        check(eventually("document.querySelector('.slide-view .slide-view-words').scrollTop > 0"), "Page Down scrolls the words of the enlarged slide")
        key(tab, "Escape", "Escape", 27)
        tab.wait("!document.querySelector('.slide-view')", what="Escape")
        # A recording's own "Find the slides again" is for it alone, and its job is said in its own Details only.
        kept = dict(app.library.get(talk_id).sidecar["screen"][talk_rec])
        shutil.copy(app.library.get(talk_id).folder / kept["file"], app.library.get(two).folder / "screen-1.mp4")
        app.library.set_screen_kept(two, "r1", {**{k: v for k, v in kept.items() if k != "read"}, "file": "screen-1.mp4"})
        open_page(f"#/session/{two}", "#player #seek")
        tab.click('#side-tabs .tab[data-side="details"]')
        tab.wait("!!document.querySelector('#d-slides [data-find-slides]')", what="the first recording's way to find its slides")
        finder.gate = threading.Event()
        try:
            tab.click("#d-slides [data-find-slides]")
            tab.wait("(document.querySelector('#banner .job-banner') || {textContent: ''}).textContent.includes('Finding the slides')", what="the job")
            asked = tab.js("performance.getEntriesByType('resource').filter(e => e.initiatorType === 'fetch' && e.name.includes('/slides')).map(e => new URL(e.name).pathname + new URL(e.name).search)")
            jobs = [(j["recordingId"], j["status"]) for j in ui("GET", f"/sessions/{two}")["jobs"] if j["kind"] == "slides"]
            check(asked == [f"/ui/api/sessions/{two}/slides?recording=r1"] and [r for r, st in jobs if st in ("queued", "running")] == ["r1"] and "being looked for" in tab.text("#d-slides"),
                  f"a recording's own button asks for its slides alone, and its Details say they are being found ({asked}, {jobs})")
            tab.click('.rec-tab[data-rec="1"]')
            tab.wait("!!document.querySelector('#d-slides')", what="the second recording's Details")
            check("being looked for" not in tab.text("#d-slides") and "3 slides shared" in tab.text("#d-slides"),
                  f"while another recording's job says nothing in its Details ({tab.text('#d-slides')[:50]!r})")
        finally:
            finder.gate.set()
        assert app.jobs.wait_idle(60), "the first recording's slides weren't found"
        finder.gate = None

        print("17. Each speaker's picture, cut from their own tile")
        # The drawn meeting: Grace has a tile of her own; the two voices at Ada's tile are a room
        # (one of them named Ada in part 4, the other Barbara Liskov).
        d = detail()
        grace = next(int(v) for v, name in d["voiceNames"].items() if name == GRACE)
        claim = next(c for c in d["who"]["voices"][str(grace)]["evidence"] if c["source"] == "screen")
        moment = claim["moments"][len(claim["moments"]) // 2]
        x0, y0, x1, y1 = moment["box"]
        side = max(8, int(min(x1 - x0, y1 - y0) * 0.72 + 0.5))
        left = min(max(int(x0 + (x1 - x0 - side) / 2 + 0.5), x0), x1 - side)
        top = min(max(int(y0 + (y1 - y0) * 0.45 - side / 2 + 0.5), y0), y1 - side)
        expected = f"/ui/api/sessions/{sid}/screen/{claim['recording']}/frame?t={moment['t']}&box={left},{top},{left + side},{top + side}&w=88"

        def sized(url: str | None, w: int = 80) -> str | None:
            """A picture's address as the page asks for it: the server's, ``w`` pixels wide (twice the 40 shown)."""
            if url is None:
                return None
            return re.sub(r"([?&]w=)\d+", rf"\g<1>{w}", url) if re.search(r"[?&]w=\d+", url) else f"{url}{'&' if '?' in url else '?'}w={w}"

        asked = sized(expected)
        open_page(f"#/session/{sid}", "#transcript .line")
        tab.js(f"document.querySelector('#transcript .who[data-name-voice=\"{grace}\"]').scrollIntoView({{block: 'center'}})")
        faces = "[...document.querySelectorAll('#transcript .turn')].map(t => [(t.querySelector('.who') || {textContent: ''}).textContent, (t.querySelector('img.face') || {getAttribute: () => null}).getAttribute('src')])"
        turns = tab.js(faces)
        check([src for name, src in turns if name == GRACE] and all(src == asked for name, src in turns if name == GRACE),
              f"a voice named from its own tile has its picture at each of its turns, one address for them all ({expected.split('?')[1]})")
        check(all(src is None for name, src in turns if name != GRACE), f"the room's voices, and the words nobody was heard saying, have none ({[n for n, s in turns if s]})")
        # (Who has one is the server's word: the page draws what it sends, and the rule above is
        # the one the server follows, so the address is pinned on both.)
        sent = {v: w.get("picture") for v, w in d["who"]["voices"].items()}
        check(sent[str(grace)] == {"url": expected, "from": "screen"} and all(p is None for v, p in sent.items() if v != str(grace)),
              f"the server gives her that picture, from this meeting's screen, and nobody else one ({ {v: (p or {}).get('from') for v, p in sent.items()} })")
        by_voice = ("[...document.querySelectorAll('#transcript .turn')].map(t => { const w = t.querySelector('.who'), i = t.querySelector('img.face');"
                    " return [w ? w.dataset.nameVoice : null, i ? i.getAttribute('src') : null, i ? i.closest('.face-btn').getAttribute('aria-label') : null]; })")
        drawn = tab.js(by_voice)
        check(all(src == sized((sent.get(v) or {}).get("url")) for v, src, _ in drawn if v is not None) and all(title == f"{GRACE}’s picture, from this meeting’s screen" for v, src, title in drawn if src),
              "every turn has the picture the server gives its voice, and none other, with where it is from on hover")
        # The room a voice is in isn't said beside its name in the transcript (it read as if it were
        # the speaker), but in the Speakers tab, where who is who is sorted out.
        room = d["who"]["rooms"][0]
        in_room = [str(v) for v in room["voices"] if (d["voiceNames"].get(str(v)) or "").split(" (")[0] != room["name"]]
        check(tab.js("document.querySelectorAll('#transcript .turn-head .room-tag').length") == 0 and tab.js("document.querySelectorAll('#transcript .turn .who').length") > 0,
              "a turn's head in the transcript has the speaker's name alone, without the room their voice is in")
        tab.click('#side-tabs .tab[data-side="speakers"]')
        tags = tab.js("Object.fromEntries([...document.querySelectorAll('#tab-speakers .voice')].map(r => [r.dataset.voice, (r.querySelector('.voice-head .room-tag') || {textContent: null}).textContent]))")
        check(in_room and all(tags.get(v) == f"in the room at {room['name']}’s tile" for v in in_room) and all(t is None for v, t in tags.items() if v not in in_room),
              f"the Speakers tab says which room each of its voices is in, as where it is and not as its name ({ {v: t for v, t in tags.items() if t} })")
        cut = tab.js("[...document.querySelectorAll('#tab-speakers .voice-head')].filter(h => h.querySelector('.room-tag')).map(h => h.querySelector('.who')).filter(w => w.scrollWidth > w.clientWidth + 1).map(w => w.textContent)")
        check(cut == [], f"with the name whole beside it: the room's words are shortened first ({cut})")
        face = f"document.querySelector('#transcript .who[data-name-voice=\"{grace}\"]').closest('.turn').querySelector('img.face')"
        tab.wait(f"{face}.complete && {face}.naturalWidth > 0", what="the picture to load")
        middle = tab.js(f"(() => {{ const i = {face}, c = document.createElement('canvas'); c.width = i.naturalWidth; c.height = i.naturalHeight; const g = c.getContext('2d'); g.drawImage(i, 0, 0);"
                        " return [i.naturalWidth, i.naturalHeight, ...g.getImageData(i.naturalWidth >> 1, i.naturalHeight >> 1, 1, 1).data.slice(0, 3)]; })()")
        head = [c + 40 for c in FILLS[PEOPLE.index(GRACE)]]
        check(middle[0] == middle[1] and middle[0] in (side, min(side, 80)) and all(abs(a - b) < 30 for a, b in zip(middle[2:], head)),
              f"cut square from the middle of her tile, where the drawn head is ({middle[0]} px, {middle[2:]} against {head})")
        place = tab.js(f"(() => {{ const f = {face}.getBoundingClientRect(), t = {face}.closest('.turn-head').querySelector('.t').getBoundingClientRect(); return [f.width, f.height, f.left - t.right, getComputedStyle({face}).borderRadius]; }})()")
        check(place[0] == place[1] == 40 and place[2] >= 1 and place[3] == "10px", f"a small tile, softly squared, in the margin at the left of the turn, clear of the time ({place})")
        lefts = tab.js("[...new Set([...document.querySelectorAll('#transcript .turn .who')].map(e => Math.round(e.getBoundingClientRect().left)))]")
        paras = tab.js("[...new Set([...document.querySelectorAll('#transcript .turn .para')].map(e => Math.round(e.getBoundingClientRect().left)))]")
        check(len(lefts) == 1 and len(paras) == 1, f"the names, and the words, of turns with a picture and without line up ({lefts}, {paras})")
        tab.js("document.querySelectorAll('#transcript .turn').forEach(t => t.scrollIntoView({block: 'nearest'}))")
        tab.wait(f"document.querySelectorAll('#transcript img.face').length > 0 && [...document.querySelectorAll('#transcript img.face')].every(i => i.complete)", what="the pictures")
        loads = tab.js(f"performance.getEntriesByType('resource').filter(e => e.name.endsWith({asked!r})).length")
        check(loads == 1, f"it is fetched once ({loads} time{'s' if loads != 1 else ''})")
        tab.js(f"{face}.scrollIntoView({{block: 'center'}})")
        away()
        shot("17-faces")
        tab.click('#side-tabs .tab[data-side="speakers"]')
        rows = tab.js("[...document.querySelectorAll('#tab-speakers .voice')].map(r => [(r.querySelector('.who') || {}).textContent, (r.querySelector('img.face') || {getAttribute: () => null}).getAttribute('src'), !!r.querySelector('.face-slot')])")
        check([r for r in rows if r[0] == GRACE] == [[GRACE, asked, True]] and all(r[1] is None and r[2] for r in rows if r[0] != GRACE),
              f"in the Speakers tab, the same picture beside her name, and a place of its size for the others' colours ({[r[0] for r in rows if r[1]]})")
        lefts = tab.js("[...new Set([...document.querySelectorAll('#tab-speakers .voice .who')].map(e => Math.round(e.getBoundingClientRect().left)))]")
        check(len(lefts) == 1 and tab.js(PAST_THE_EDGE) == [], f"where the names line up ({lefts})")
        speakers_left = lefts[0]
        shot("17-faces-speakers")
        tab.js("localStorage.setItem('ac-theme', 'dark')")
        open_page(f"#/session/{sid}", "#transcript .line")
        tab.js(f"{face}.scrollIntoView({{block: 'center'}})")
        tab.wait(f"{face}.complete", what="the picture")
        shot("17-faces-dark")
        tab.js("localStorage.setItem('ac-theme', 'light')")
        open_page(f"#/session/{sid}", "#transcript .line", 390, 844, True)
        tab.js(f"{face}.scrollIntoView({{block: 'center'}})")
        tab.wait(f"{face}.complete", what="the picture")
        narrow = tab.js(f"(() => {{ const f = {face}.getBoundingClientRect(), w = {face}.closest('.turn').querySelector('.who').getBoundingClientRect(); return [f.width, f.left >= 0, f.right <= w.left]; }})()")
        check(narrow == [32, True, True] and tab.js("document.documentElement.scrollWidth") == 390, f"on a narrow window too, a little smaller, in the margin ({narrow})")
        shot("17-faces-narrow")

        # The larger picture: shown over the page when the pointer rests on the small one, when
        # the keyboard gets to it, or on a tap; asked for then only, no larger than it is; nothing moves.
        open_page(f"#/session/{sid}", "#transcript .line")
        btn = f"document.querySelector('#transcript .who[data-name-voice=\"{grace}\"]').closest('.turn').querySelector('.face-btn')"
        tab.js(f"{btn}.scrollIntoView({{block: 'center'}})")
        check(eventually(f"{btn}.querySelector('img').complete"), "the picture beside her turn has loaded")
        away()
        shot("pictures-large")
        big = "document.querySelector('.face-big img')"
        layout = "[...document.querySelectorAll('#transcript .turn, #tab-panels')].map(e => { const r = e.getBoundingClientRect(); return [Math.round(r.top), Math.round(r.left), Math.round(r.height)]; })"
        still = tab.js(layout)
        check(tab.js(f"performance.getEntriesByType('resource').filter(e => e.name.includes('w={480}')).length") == 0, "the larger picture isn't fetched until it is wanted")
        hover(f"(() => {{ const r = {btn}.getBoundingClientRect(); return {{x: r.x + r.width / 2, y: r.y + r.height / 2}}; }})()")
        shown = eventually(f"!!{big} && {big}.complete && {big}.naturalWidth > 0")
        size = tab.js(f"{big} ? [{big}.getBoundingClientRect().width, {big}.naturalWidth, new URL({big}.src).searchParams.get('w')] : null") if shown else None
        check(bool(size) and size[0] == min(240, size[1]) and size[0] > 40 and size[2] == "480",
              f"the pointer resting on it shows it larger over the page, asked for then, no larger than it is ({size})")
        check(tab.js(layout) == still and tab.js("(() => { const b = document.querySelector('.face-big').getBoundingClientRect(); return b.left >= 0 && b.right <= innerWidth && b.top >= 0 && b.bottom <= innerHeight; })()"),
              "nothing on the page moves for it, and it is inside the window")
        check(GRACE in tab.text(".face-big") and "from this meeting’s screen" in tab.text(".face-big"), f"with her name and where it is from under it ({tab.text('.face-big')!r})")
        shot("pictures-hover")
        away()
        check(eventually("!document.querySelector('.face-big')"), "and the pointer leaving takes it away")
        # The keyboard (the Speakers tab, where the Tab key stops at it), and a tap.
        tab.click('#side-tabs .tab[data-side="speakers"]')
        before_hers = tab.js(f"(() => {{ const all = [...document.querySelectorAll('#tab-speakers button')], i = all.indexOf(document.querySelector('#tab-speakers .voice[data-voice=\"{grace}\"] .face-btn')); return i > 0 ? i : -1; }})()")
        tab.js(f"[...document.querySelectorAll('#tab-speakers button')][{before_hers} - 1].focus()")
        key(tab, "Tab", "Tab", 9)
        check(tab.js(f"document.activeElement === document.querySelector('#tab-speakers .voice[data-voice=\"{grace}\"] .face-btn')") and eventually(f"!!{big}"),
              "the Tab key stops at her picture in the Speakers tab, and shows it larger")
        key(tab, "Escape", "Escape", 27)
        check(eventually("!document.querySelector('.face-big')"), "Escape takes it away")
        tab.js(f"document.activeElement.blur()")
        tap = f"{btn}.dispatchEvent(new PointerEvent('click', {{bubbles: true, cancelable: true, pointerType: 'touch'}}))"
        tab.js(tap)
        check(eventually(f"!!{big}"), "a tap on it shows it larger")
        tab.js(tap)
        check(eventually("!document.querySelector('.face-big')"), "and a second tap takes it away")

        # A click with the mouse shows it, and a second takes it away; the pointer leaving takes it
        # away though the click left the keyboard's place on the picture: only the keyboard's own
        # coming to it holds it open.
        centre = f"(() => {{ const r = {btn}.getBoundingClientRect(); return {{x: r.x + r.width / 2, y: r.y + r.height / 2}}; }})()"
        away()
        click_at(tab, centre)
        check(eventually(f"!!{big}"), "a click with the mouse shows it larger")
        click_at(tab, centre)
        gone = eventually("!document.querySelector('.face-big')")
        time.sleep(FACE_REST_S * 2)  # (and the pointer resting there doesn't bring it back by itself)
        check(gone and tab.js("!document.querySelector('.face-big')"), "and a second click takes it away")
        click_at(tab, centre)
        check(eventually(f"!!{big}") and tab.js(f"document.activeElement === {btn}"), "a third shows it again, the keyboard's place now on the picture")
        away()
        check(eventually("!document.querySelector('.face-big')"), "the pointer leaving takes it away all the same")
        tab.click('#side-tabs .tab[data-side="speakers"]')
        tab.js(f"[...document.querySelectorAll('#tab-speakers button')][{before_hers} - 1].focus()")
        key(tab, "Tab", "Tab", 9)
        theirs_btn = f"document.querySelector('#tab-speakers .voice[data-voice=\"{grace}\"] .face-btn')"
        check(eventually(f"!!{big}"), "the keyboard coming to it shows it")
        hover(f"(() => {{ const r = {theirs_btn}.getBoundingClientRect(); return {{x: r.x + r.width / 2, y: r.y + r.height / 2}}; }})()")
        away()
        time.sleep(FACE_REST_S * 2)
        check(tab.js(f"!!document.querySelector('.face-big') && document.activeElement === {theirs_btn}"), "and holds it open while the keyboard is there, the pointer coming and going")
        # The page drawn again under it (a job ends, a rename): with the keyboard's place gone, it goes.
        ui("PATCH", f"/sessions/{sid}", json={"title": "Weekly sync, renamed"})
        tab.wait("document.querySelector('#title').textContent === 'Weekly sync, renamed'", what="the page drawn again")
        check(eventually("!document.querySelector('.face-big')"), "drawn again under it, with nothing to hold it, it goes")
        # Shown by a tap (nothing holds it: no pointer resting, no keyboard): drawn again under it, it goes.
        tab.js(tap)
        check(eventually(f"!!{big}"), "a tap shows it")
        ui("PATCH", f"/sessions/{sid}", json={"title": "Weekly sync, tapped"})
        tab.wait("document.querySelector('#title').textContent === 'Weekly sync, tapped'", what="the page drawn again")
        check(eventually("!document.querySelector('.face-big')"), "and the page drawn again under it takes it away, not leaving it over nothing")
        # Drawn again while the pointer rests on it: shown again for the same picture, and it still follows the page.
        hover(centre)
        check(eventually(f"!!{big}"), "the pointer resting on it again shows it")
        ui("PATCH", f"/sessions/{sid}", json={"title": "Weekly sync"})
        tab.wait("document.querySelector('#title').textContent === 'Weekly sync'", what="the page drawn again")
        tab.js("document.querySelector('#transcript').scrollBy(0, 4)")
        time.sleep(0.3)
        follows = tab.js(f"(() => {{ const b = document.querySelector('.face-big'), r = {btn}.getBoundingClientRect(); if (!b) return null; const c = b.getBoundingClientRect(); return Math.abs(c.left - (r.right + 10)) < 2; }})()")
        check(follows is True, f"drawn again while the pointer is on it, it is shown again beside the new picture, and follows it ({follows})")
        away()
        check(eventually("!document.querySelector('.face-big')"), "until the pointer leaves")
        # Escape: one press, one thing, the topmost: the larger picture over the name field.
        tab.click(f'#transcript .who[data-name-voice="{grace}"]')
        tab.wait("!!document.querySelector('#transcript .name-pop')", what="the name field")
        hover(centre)
        check(eventually(f"!!{big}"), "the larger picture over the name field")
        key(tab, "Escape", "Escape", 27)
        check(eventually("!document.querySelector('.face-big')") and tab.js("!!document.querySelector('#transcript .name-pop')"), "Escape takes the larger picture away, and leaves the name field open")
        away()
        key(tab, "Escape", "Escape", 27)
        check(eventually("!document.querySelector('#transcript .name-pop')"), "a second Escape closes the name field")
        # The wider margin is for a session where some voice has a picture; elsewhere it is as it was.
        margin = "getComputedStyle(document.querySelector('#transcript .turn')).paddingLeft"
        with_faces = tab.js(margin)
        open_page(f"#/session/{talk_id}", "#transcript .line")
        check(with_faces == "104px" and tab.js(margin) == "84px", f"the margin is wider only where a voice has a picture ({with_faces} there, {tab.js(margin)} without)")
        # A voice in a meeting with a screen video but nothing for it on the screen, and an audio-only meeting: none.
        open_page(f"#/session/{talk_id}", "#transcript .line")
        check(tab.js("!document.querySelector('img.face') && !document.querySelector('.face-slot')"), "voices the screen says nothing about have no picture, and the Speakers tab is as it was")
        open_page("#/session/c1b2c3d4e5f6", "#transcript .line")
        check(tab.js("!document.querySelector('img.face')"), "nor do the voices of a meeting without a screen video")

        # Remembered: a person of the voice library has their latest picture kept with their voice,
        # and it is shown wherever they are named, in a meeting without a video too.
        def kept(name: str, timeout: float = 30.0) -> dict | None:
            """The person of that name as the library has them once the session's jobs are done
            (a picture is kept after them, a moment after naming), and their picture has come, or
            the time is up."""
            deadline = time.monotonic() + timeout
            while True:
                app.jobs.wait_idle(max(0.1, deadline - time.monotonic()))
                found = next((p for p in ui("GET", "/people")["people"] if p["name"] == name), None)
                if (found and found["picture"]) or time.monotonic() > deadline:
                    return found
                time.sleep(0.2)

        ui("PUT", f"/sessions/{sid}/voices/{grace}", json={"name": GRACE, "remember": True})
        person = kept(GRACE)
        check(bool(person and person["picture"] and person["keepPicture"]), f"naming her with “Remember this voice” keeps her in the voice library, with her picture ({person and person['picture']})")
        audio_only = "c1b2c3d4e5f6"
        heard = sorted(ui("GET", f"/sessions/{audio_only}")["voiceNames"], key=int)
        hers = heard[1]
        ui("PUT", f"/sessions/{audio_only}/voices/{hers}", json={"name": GRACE, "remember": False})
        sent = {v: w.get("picture") for v, w in ui("GET", f"/sessions/{audio_only}")["who"]["voices"].items()}
        remembered = sent[hers]
        check(bool(remembered) and remembered["from"] == "library" and remembered["url"].startswith(f"/ui/api/people/{person['id']}/picture") and all(p is None for v, p in sent.items() if v != hers),
              f"in a meeting without a video, the voice named {GRACE} has her remembered picture, and nobody else has one ({remembered})")
        open_page(f"#/session/{audio_only}", "#transcript .line")
        drawn = tab.js(by_voice)
        check([src for v, src, _ in drawn if v == hers] and all(src == sized(remembered["url"]) and title == f"{GRACE}’s picture, remembered from another meeting" for v, src, title in drawn if v == hers)
              and all(src is None for v, src, _ in drawn if v != hers),
              "the page shows it at each of her turns, as a picture of the meeting's own is shown, saying on hover that it is remembered")
        theirs = f"document.querySelector('#transcript .who[data-name-voice=\"{hers}\"]').closest('.turn').querySelector('img.face')"
        tab.js(f"{theirs}?.scrollIntoView({{block: 'center'}})")
        check(eventually(f"{theirs}.complete && {theirs}.naturalWidth > 0"), "and it loads")
        tab.click('#side-tabs .tab[data-side="speakers"]')
        check(tab.js(f"(document.querySelector('#tab-speakers .voice[data-voice=\"{hers}\"] img.face') || {{getAttribute: () => null}}).getAttribute('src')") == sized(remembered["url"])
              and tab.js("document.querySelectorAll('#tab-speakers img.face').length") == 1, "and beside her name in the Speakers tab, nobody else's")
        tab.js(f"{theirs}?.scrollIntoView({{block: 'center'}})")
        away()
        shot("pictures-session")
        open_page(f"#/session/{audio_only}", "#transcript .line", 390, 844, True)
        tab.js(f"{theirs}?.scrollIntoView({{block: 'center'}})")
        check(eventually(f"{theirs}.complete && {theirs}.naturalWidth > 0") and tab.js("document.documentElement.scrollWidth") == 390, "on a narrow window too")
        shot("pictures-narrow")
        # Settings: the person's picture beside their name, and the way to forget it.
        row = f".person[data-person=\"{person['id']}\"]"
        open_page("#/settings/voices", f"#who {row}")
        check(eventually(f"(() => {{ const i = document.querySelector('{row} img.person-face'); return !!i && i.complete && i.naturalWidth > 0; }})()")
              and tab.js(f"document.querySelector('{row} img.person-face').getAttribute('src')") == person["picture"]["url"]
              and "Picture from Weekly sync" in tab.text(f"{row} .person-picture") and tab.text(f"{row} [data-forget-picture]") == "Forget the picture" and "none is kept again until you allow it" in tab.text(f"{row} .person-picture"),
              f"Settings shows her picture beside her name, where it is from, and a way to forget it ({tab.text(row + ' .person-picture')[:70]!r})")
        open_person(row)
        tab.js(f"document.querySelector('{row}').scrollIntoView({{block: 'center'}})")
        shot("pictures-settings")
        tab.js("localStorage.setItem('ac-theme', 'dark')")
        open_page("#/settings/voices", f"#who {row}")
        eventually(f"document.querySelector('{row} img.person-face').complete")
        open_person(row)
        tab.js(f"document.querySelector('{row}').scrollIntoView({{block: 'center'}})")
        shot("pictures-settings-dark")
        tab.js("localStorage.setItem('ac-theme', 'light')")
        open_page("#/settings/voices", f"#who {row}")
        tab.js("window.confirm = () => true")
        open_person(row)
        tab.click(f"{row} [data-forget-picture]")
        check(eventually(f"!!document.querySelector('{row} .person-face.none') && !!document.querySelector('{row} [data-allow-picture]')"),
              f"forgetting it leaves her row without one, and a way to allow one again ({tab.text(row + ' .person-picture')!r})")
        person = next(p for p in ui("GET", "/people")["people"] if p["id"] == person["id"])
        check(person["picture"] is None and person["keepPicture"] is False, "the library has forgotten it, and keeps none")
        open_page(f"#/session/{audio_only}", "#transcript .line")
        check(tab.js("!document.querySelector('img.face')") and ui("GET", f"/sessions/{audio_only}")["who"]["voices"][hers]["picture"] is None,
              "opened again, the meeting without a video shows it no more")
        ui("PUT", f"/sessions/{sid}/voices/{grace}", json={"name": GRACE, "remember": False})
        check(kept(GRACE, timeout=3)["picture"] is None, "and naming her again in a meeting with her tile keeps none")
        open_page("#/settings/voices", f"#who {row}")
        open_person(row)
        tab.click(f"{row} [data-allow-picture]")
        # (A server may look for one again by itself as it is allowed: the row says none is kept yet, or shows it.)
        check(eventually(f"!document.querySelector('{row} [data-allow-picture]') && /No picture yet|Picture from/.test(document.querySelector('{row} .person-picture').textContent)"),
              "allowing one again takes away the way to allow it, and says that none is kept yet (or shows the one found)")
        ui("PUT", f"/sessions/{sid}/voices/{grace}", json={"name": GRACE, "remember": False})
        person = kept(GRACE)
        check(bool(person["picture"]) and person["keepPicture"] is True, "named again in a meeting with her tile, she has a picture again")
        open_page(f"#/session/{audio_only}", "#transcript .line")
        again = ui("GET", f"/sessions/{audio_only}")["who"]["voices"][hers]["picture"]
        check(bool(again) and again["from"] == "library" and tab.js(f"(document.querySelector('#transcript .who[data-name-voice=\"{hers}\"]').closest('.turn').querySelector('img.face') || {{}}).src || ''").endswith(sized(again["url"])),
              "and the meeting without a video shows it again")
        # A picture that can't be had while the video is kept (its moment past the video's end,
        # where the frame route has nothing) hides itself; the name stands where it was.
        screen_found = copy.deepcopy(naming.section(app.library.get(sid).sidecar)["evidence"][rid][naming.SCREEN])
        looked_at = screen_found.pop("turns", None)
        for named in screen_found["voices"][str(grace)]["names"]:
            for at in named.get("moments") or []:
                at["t"] = 3_600_000
        app.library.set_evidence(sid, rid, naming.SCREEN, screen_found, turns=looked_at)
        open_page(f"#/session/{sid}", "#transcript .line")
        tab.js(f"document.querySelector('#transcript .who[data-name-voice=\"{grace}\"]').scrollIntoView({{block: 'center'}})")
        drawn = tab.js("[...document.querySelectorAll('#transcript img.face')].map(i => i.getAttribute('src'))")
        check(len(drawn) == 1 and "t=3600000" in drawn[0], f"a picture whose moment is past the video's end is still asked for, the video being kept ({len(drawn)})")
        check(eventually("[...document.querySelectorAll('#transcript img.face')].every(i => i.hidden)", 10)
              and tab.js(f"!!document.querySelector('#transcript .who[data-name-voice=\"{grace}\"]').offsetParent")
              and len(set(tab.js("[...document.querySelectorAll('#transcript .turn .who')].map(e => Math.round(e.getBoundingClientRect().left))"))) == 1,
              "a picture that can't be had hides itself, and the name stands where it was")
        tab.click('#side-tabs .tab[data-side="speakers"]')
        # (Hidden where it was drawn, or, once the tab is drawn again, not drawn at all: the rows as they are without pictures.)
        check(eventually("[...document.querySelectorAll('#tab-speakers img.face')].every(i => i.hidden)", 10)
              and tab.js(f"!!document.querySelector('#tab-speakers .voice[data-voice=\"{grace}\"] .swatch').offsetParent"),
              "in the Speakers tab too, where her colour shows in its place")
        # Drawn again (a rename), the rows keep their places: they are laid out by what the server sent, not by what loaded.
        ui("PATCH", f"/sessions/{sid}", json={"title": "Weekly sync, again"})
        tab.wait("document.querySelector('#title').textContent === 'Weekly sync, again'", what="the page drawn again")
        rows_now = tab.js("[[...document.querySelectorAll('#tab-speakers .voice')].length, document.querySelectorAll('#tab-speakers .voice .face-slot').length,"
                          " [...new Set([...document.querySelectorAll('#tab-speakers .voice .who')].map(e => Math.round(e.getBoundingClientRect().left)))]]")
        check(rows_now[0] == rows_now[1] and rows_now[2] == [speakers_left], f"drawn again with the picture failed, the Speakers tab's rows don't move ({rows_now}, {speakers_left} before)")
        ui("PATCH", f"/sessions/{sid}", json={"title": "Weekly sync"})
        # The kept video deleted: nothing is cut from it. She, being remembered, has her library picture, or
        # none where the library gave it back with the video it came from; the others none.
        app.library.get(sid).screen_file(rid).unlink()
        open_page(f"#/session/{sid}", "#transcript .line")
        sent = {v: w.get("picture") for v, w in detail()["who"]["voices"].items()}
        drawn = tab.js(by_voice)
        check((sent[str(grace)] is None or sent[str(grace)].get("from") == "library") and all(p is None for v, p in sent.items() if v != str(grace))
              and all(src == sized((sent.get(v) or {}).get("url")) for v, src, _ in drawn if v is not None) and "/screen/" not in "".join(src or "" for _, src, _ in drawn),
              f"where the kept video has been deleted, nothing is cut from it: she has her remembered picture or none, the others none ({sent[str(grace)]})")

        print("18. A line's controls, and who said a line")
        # A meeting of its own: a minute of sound, its words by one model and its voices by the
        # other, so three voices, the first with three short lines one after another in a row.
        audio.encode_aac(tone(60, 440, 44_100), work / "Line speakers.m4a")
        mine = ui("POST", "/import/path", json={"path": str(work / "Line speakers.m4a")})["id"]
        assert app.jobs.wait_idle(60), "the meeting's jobs didn't finish"
        mine_rec = app.library.get(mine).session["recordings"][0]["id"]
        alan = app.people.remember(ALAN, app.embedder.embed(tone(3, 500, 16_000)), 40, app.embedder, session="elsewhere", recording="r1", voice=0)

        def said() -> list:
            return ui("GET", f"/sessions/{mine}")["speakers"][mine_rec]

        machine = said()
        check(machine[:3] == [1000, 1000, 1000] and len(set(v for v in machine if v is not None)) == 3, f"the meeting has three voices, the first with three lines ({machine})")

        def pencil_path(i: int, steps: int = 14) -> list:
            """Points from the middle of the last row of line ``i`` to the middle of its pencil."""
            return tab.js(f"(() => {{ const l = document.querySelector('#transcript .line[data-i=\"{i}\"]'); l.scrollIntoView({{block: 'center'}});"
                          " const rows = l.querySelector('.line-text').getClientRects(), last = rows[rows.length - 1], b = l.querySelector('.edit-btn').getBoundingClientRect();"
                          " const x0 = last.left + Math.min(last.width / 2, 40), y0 = last.top + last.height / 2, x1 = b.left + b.width / 2, y1 = b.top + b.height / 2;"
                          f" return Array.from({{length: {steps} + 1}}, (_, k) => ({{x: x0 + (x1 - x0) * k / {steps}, y: y0 + (y1 - y0) * k / {steps}}})); }})()")

        def walk(path: list, i: int) -> list:
            """Moves the pointer along ``path`` a step at a time, as a hand does, and says at each
            step which line is under it, whether line ``i``'s pencil is shown and takes clicks,
            and whether the pointer is on it."""
            seen = []
            for p in path:
                tab.call("Input.dispatchMouseEvent", type="mouseMoved", x=p["x"], y=p["y"], button="none")
                time.sleep(0.025)
                seen.append(tab.js(f"(() => {{ const at = document.elementFromPoint({p['x']}, {p['y']}), l = at && at.closest('#transcript .line'), b = document.querySelector('#transcript .line[data-i=\"{i}\"] > .edit-btn');"
                                   " const s = getComputedStyle(b); return [l ? Number(l.dataset.i) : null, s.opacity === '1' && s.pointerEvents !== 'none', !!at && (at === b || b.contains(at))]; })()"))
            return seen

        def press(p: dict) -> None:
            for kind in ("mousePressed", "mouseReleased"):
                tab.call("Input.dispatchMouseEvent", type=kind, x=p["x"], y=p["y"], button="left", clickCount=1)

        def open_menu(i: int) -> None:
            """Line ``i``'s menu, opened with its pencil, reached by the pointer from its words."""
            away()
            # (Once what was said of the last change has gone, a toast standing over the foot of the
            # transcript, and the matching of voices a change queues is done and the page drawn
            # again for it: drawn again, the page may scroll to the line being played.)
            assert app.jobs.wait_idle(30), "the voices weren't matched"
            time.sleep(1.5)
            tab.wait("!document.querySelector('.toast')", what="the toasts to go")
            path = pencil_path(i, 6)
            went = walk(path, i)
            press(path[-1])
            in_hand = "(document.querySelector('#transcript .line.hand') || {dataset: {}}).dataset.i"
            if not eventually(f"!!document.querySelector('.line-pop') && {in_hand} === '{i}'"):
                raise TimeoutError(f"line {i}'s menu didn't open: the way there {went}, in hand {tab.js(in_hand)}")

        # As it was: the pencil shown only while its line is hovered. (The page's rules of before, put back over its own.)
        old = (".line.hand .edit-btn { opacity: 0 !important; pointer-events: none !important; }"
               " .line:hover .edit-btn, .line .edit-btn:focus-visible { opacity: 1 !important; pointer-events: auto !important; }")
        open_page(f"#/session/{mine}", "#transcript .line")
        away()
        tab.js(f"(() => {{ const s = document.createElement('style'); s.id = 'old-pencil'; s.textContent = {old!r}; document.head.appendChild(s); }})()")
        path = pencil_path(0)
        rows = tab.js("(() => { const a = document.querySelector('#transcript .line[data-i=\"0\"] .line-text').getClientRects(), b = document.querySelector('#transcript .line[data-i=\"1\"] .line-text').getClientRects();"
                      " const end = a[a.length - 1], para = document.querySelector('#transcript .line[data-i=\"0\"]').closest('.para').getBoundingClientRect();"
                      " return [Math.abs(b[0].top - end.top) < 2, Math.round(para.right - end.right)]; })()")
        check(rows[0] and rows[1] > 200, f"the first line ends in the middle of a row, the next one going on in it ({rows[1]} px short of the row's end)")
        before = walk(path, 0)
        press(path[-1])
        time.sleep(0.3)
        # (The lines that end in that row have their pencils in one place: the one shown is the hovered line's.)
        wrong = tab.js("(() => { const l = document.querySelector('#transcript .line.hand'), p = document.querySelector('.line-pop'); return p && l ? Number(l.dataset.i) : null; })()")
        check(any(at not in (0, None) for at, _, _ in before) and not all(shown for _, shown, _ in before) and not before[-1][2] and wrong not in (None, 0),
              f"before: on the way to the pencil the pointer crosses the next line and the pencil goes; there, the next line's is hit ({[s[:2] for s in before]}, line {wrong})")
        key(tab, "Escape", "Escape", 27)
        tab.js("document.getElementById('old-pencil').remove()")
        # Now: the pencil stays with its line while the pointer heads for it, and is there to click.
        away()
        path = pencil_path(0)  # (where it is now: the menu may have scrolled the transcript)
        after = walk(path, 0)
        check(any(at not in (0, None) for at, _, _ in after) and all(shown for _, shown, _ in after) and after[-1][2]
              and tab.js("document.querySelector('#transcript .line.hand').dataset.i") == "0",
              f"now: across the next line to the margin, step by step, the first line keeps its pencil, and the pointer ends on it ({[s[:2] for s in after]})")
        shot("line-controls")
        press(path[-1])
        tab.wait("!!document.querySelector('.line-pop [data-line-act=\"who\"]')", what="the line's menu")
        items = tab.js("[...document.querySelectorAll('.line-pop > button')].map(b => b.textContent.trim())")
        check(items == ["Correct the wordsOr double-click the line", "Somebody else said thisNow Speaker 1"], f"its pencil opens the line's menu: its words, and who said it ({items})")
        key(tab, "Escape", "Escape", 27)
        # A pointer that stays on the line it crossed gives that line the pencil.
        away()
        walk(path[:1], 0)
        walk([path[len(path) // 2]], 0)
        check(eventually("document.querySelector('#transcript .line.hand').dataset.i !== '0'", 2), "a pointer that stays on the line it crossed gives that line the pencil")
        open_menu(0)
        tab.click('.line-pop [data-line-act="who"]')
        tab.wait("!!document.querySelector('.who-pop')", what="who said it")
        choices = tab.js("[...document.querySelectorAll('.who-pop .pick-list button')].map(b => [b.textContent.trim(), b.disabled])")
        check(choices[:3] == [["Speaker 1now", True], ["Speaker 2", False], ["Speaker 3", False]] and [f"{ALAN}voice library", False] in choices[3:]
              and tab.js("!!document.querySelector('.who-pop .pick-name input') && !!document.querySelector('.who-pop [data-to-new]')"),
              f"who said it: the meeting's speakers (the one it is now can't be picked), the voice library, a name, a new speaker ({choices})")
        check(tab.js("[...document.querySelectorAll('.who-pop .scope button')].map(b => b.textContent.trim())") == ["This line", "To the turn’s end (3)"],
              "for the line, or to the end of its turn")
        pop = tab.js("(() => { const r = document.querySelector('.who-pop').getBoundingClientRect(), t = document.querySelector('#transcript').getBoundingClientRect(); return [r.left >= t.left, r.right <= t.right + 0.5, r.bottom <= innerHeight - 60]; })()")
        check(pop == [True, True, True], f"inside the transcript, clear of the player ({pop})")
        shot("line-speaker-menu")
        # The first line alone, to the second speaker.
        tab.click('.who-pop [data-to-voice="1001"]')
        tab.wait("(document.querySelector('#transcript .line[data-i=\"0\"]').closest('.turn').querySelector('.who') || {}).textContent === 'Speaker 2'", what="the line in Speaker 2's turn")
        check(said()[:3] == [1001, 1000, 1000] and said()[3:] == machine[3:], f"one line given to another of the meeting's speakers: that line alone ({said()[:4]})")
        check(tab.js("!!document.querySelector('#transcript .line[data-i=\"0\"]').closest('.turn').querySelector('.said-tag')") and tab.js("!document.querySelector('.line-pop')"),
              "its turn says, quietly, that it was corrected, and the menu is put away")
        # The second line and the rest of its turn, to a new speaker.
        open_menu(1)
        tab.click('.line-pop [data-line-act="who"]')
        tab.click('.who-pop [data-line-scope="rest"]')
        check(tab.js("document.querySelector('.who-pop [data-line-scope=\"rest\"]').getAttribute('aria-checked')") == "true", "to the end of the turn, picked")
        tab.click(".who-pop [data-to-new]")
        tab.wait("Object.values(document.querySelectorAll('#transcript .who')).some(e => e.textContent === 'Speaker 4')", what="a new speaker")
        d = ui("GET", f"/sessions/{mine}")
        check(said()[1:3] == [1003, 1003] and d["voiceNames"]["1003"] == "Speaker 4" and said()[3:] == machine[3:], f"the line and the rest of its turn to a new speaker, nobody else's ({said()[:4]})")
        # A name typed in (to the first line of the third voice), and a person of the voice library (the second's).
        third = machine.index(machine[-1])
        second = next(i for i, v in enumerate(machine) if v not in (None, machine[0]))
        open_menu(third)
        tab.click('.line-pop [data-line-act="who"]')
        tab.js("document.querySelector('.who-pop .pick-name input').focus()")
        tab.type("Edsger Dijkstra")
        tab.press_enter()
        tab.wait("[...document.querySelectorAll('#transcript .who')].some(e => e.textContent === 'Edsger Dijkstra')", what="the name typed")
        open_menu(second)
        tab.click('.line-pop [data-line-act="who"]')
        tab.click(f'.who-pop [data-to-person="{alan["id"]}"]')
        tab.wait(f"[...document.querySelectorAll('#transcript .who')].some(e => e.textContent === {ALAN!r})", what="the person of the voice library")
        d = ui("GET", f"/sessions/{mine}")
        check(d["voiceNames"][str(said()[third])] == "Edsger Dijkstra" and d["voiceNames"][str(said()[second])] == ALAN
              and d["who"]["voices"][str(said()[second])]["person"] == alan["id"] and said()[third + 1:] == machine[third + 1:],
              f"a name typed in and a person of the voice library, each a speaker of their own, for those lines alone ({said()})")
        assert app.jobs.wait_idle(30), "the voices weren't matched"
        tab.js("document.activeElement.blur()")
        away()
        tab.wait("!document.querySelector('.toast') && !document.querySelector('#banner .job-banner')", what="the page at rest")
        tab.js("document.querySelector('#transcript .line[data-i=\"0\"]').scrollIntoView({block: 'start'})")
        shot("line-speaker-changed")
        # Given back.
        open_menu(0)
        check(tab.text('.line-pop [data-line-act="back"]').startswith("Give it back to Speaker 1"), "a corrected line's menu offers it back to whom the machine had")
        tab.click('.line-pop [data-line-act="back"]')
        tab.wait("(document.querySelector('#transcript .line[data-i=\"0\"]').closest('.turn').querySelector('.who') || {}).textContent === 'Speaker 1'", what="the line given back")
        check(said()[0] == 1000, "given back, the line is the machine's again")
        # After a reload, as it was left; the rest of a turn given back at once.
        open_page(f"#/session/{mine}", "#transcript .line")
        check(tab.js("[...document.querySelectorAll('#transcript .line.said')].map(l => Number(l.dataset.i))") == [i for i, v in enumerate(said()) if v != machine[i]],
              "after a reload the lines given to somebody else are as they were left")
        open_menu(1)
        check(tab.text('.line-pop [data-line-act="back-rest"]') == "Give back the rest of the turn too2 lines you gave", "and the rest of a turn can be given back at once")
        tab.click('.line-pop [data-line-act="back-rest"]')
        tab.wait("!document.querySelector('#transcript .line[data-i=\"1\"]').classList.contains('said')", what="the turn given back")
        check(said()[:3] == machine[:3] and "1003" not in ui("GET", f"/sessions/{mine}")["voiceNames"], "the new speaker goes with its last line")
        # The keyboard: a line's pencil, its menu, the arrows, Escape.
        tab.js("document.querySelector('#transcript .line[data-i=\"2\"] > .edit-btn').focus()")
        check(tab.js("document.querySelector('#transcript .line.hand').dataset.i") == "2", "the keyboard at a line's pencil shows it")
        key(tab, "Enter", "Enter", 13, "\r")
        tab.wait("!!(document.activeElement && document.activeElement.closest('.line-pop'))", what="the menu, with the keyboard in it")
        key(tab, "ArrowDown", "ArrowDown", 40)
        check(tab.js("document.activeElement.dataset.lineAct") == "who", "the arrows go from one choice to the next")
        key(tab, "Escape", "Escape", 27)
        check(tab.js("!document.querySelector('.line-pop') && document.activeElement === document.querySelector('#transcript .line[data-i=\"2\"] > .edit-btn')"),
              "Escape puts it away, back at the line's pencil")
        # A menu opened with the mouse: Space there chooses, and the audio is left alone.
        open_menu(2)
        at = tab.js(now)
        key(tab, "ArrowRight", "ArrowRight", 39)
        check(tab.js(now) == at and tab.js("!!document.querySelector('.line-pop')"), "the arrow keys in it don't move the playback")
        key(tab, " ", "Space", 32, " ")
        check(eventually("document.querySelector('#transcript .line[data-i=\"2\"] .line-text').isContentEditable", 3) and tab.js("document.getElementById('audio').paused"),
              "in a menu opened with the mouse, Space chooses what is picked (correcting the words), and doesn't play")
        key(tab, "Escape", "Escape", 27)
        # A right click anywhere on a line's words opens its menu there.
        point = tab.js(line_point(4))
        for kind in ("mousePressed", "mouseReleased"):
            tab.call("Input.dispatchMouseEvent", type=kind, x=point["x"], y=point["y"], button="right", clickCount=1)
        check(eventually("!!document.querySelector('.line-pop') && document.querySelector('#transcript .line.hand').dataset.i === '4'", 3), "a right click on a line opens its menu")
        key(tab, "Escape", "Escape", 27)
        # Playing: the pencil stays with the line it is at while the line being played moves on.
        click_at(tab, line_point(0))
        tab.wait("!document.getElementById('audio').paused", what="the playback")
        tab.js("document.getElementById('audio').currentTime = 9.6")
        tab.wait("(document.querySelector('#transcript .line.active') || {dataset: {}}).dataset.i === '1'", timeout=15, what="the playback to reach the next line")
        check(tab.js("document.querySelector('#transcript .line.hand').dataset.i") == "0", "while the audio plays, the pencil stays where it is")
        tab.js("document.getElementById('audio').pause()")
        # Telling the voices apart again says first what becomes of the lines given to somebody else.
        tab.js("window.asked = null; window.confirm = (m) => { window.asked = m; return false; }")
        tab.click('#side-tabs .tab[data-side="speakers"]')
        jobs = len(ui("GET", f"/sessions/{mine}")["jobs"])
        tab.click("#tab-speakers [data-tell-voices]")
        check("numbers them afresh" in (tab.js("window.asked") or "") and len(ui("GET", f"/sessions/{mine}")["jobs"]) == jobs,
              f"telling the voices apart again asks first, and saying no does nothing ({(tab.js('window.asked') or '')[:60]!r})")
        # The transcript changed under an open menu (its first line cut in two, as the voices told
        # apart afresh can): the change is refused, and the page shows the transcript as it is now.
        open_menu(0)
        tab.click('.line-pop [data-line-act="who"]')
        record = app.library.get(mine).desktop_transcript(mine_rec)
        lines_before = len(record["segments"])
        first, half = record["segments"][0], len(record["segments"][0]["t"].split()) // 2
        words, at = first["t"].split(), first["w"][half]
        cut = [{"s": first["s"], "e": first["s"] + first["we"][half - 1], "t": " ".join(words[:half]), "w": first["w"][:half], "we": first["we"][:half]},
               {"s": first["s"] + at, "e": first["e"], "t": " ".join(words[half:]), "w": [x - at for x in first["w"][half:]], "we": [x - at for x in first["we"][half:]]}]
        from audiocool_desktop import sessionfmt
        own = sessionfmt.own_turns({"transcript": record["segments"], "speakers": record["speakers"]})  # (the machine's, as numbered)
        assert app.library.set_speakers(mine, mine_rec, cut + record["segments"][1:], [own[0]] * 2 + own[1:], record["speakersFrom"], record["createdAt"])
        tab.click('.who-pop [data-to-voice="1001"]')
        check(eventually(f"document.querySelectorAll('#transcript .line').length === {lines_before + 1} && !document.querySelector('.line-pop')", 5)
              and said()[0] == said()[1] == own[0], "a line cut in two since the page had it is not given away: the page says so and shows it as it is now")
        # The dark theme.
        tab.js("localStorage.setItem('ac-theme', 'dark')")
        open_page(f"#/session/{mine}", "#transcript .line")
        open_menu(0)
        tab.click('.line-pop [data-line-act="who"]')
        colours = tab.js("[getComputedStyle(document.querySelector('.who-pop')).backgroundColor, getComputedStyle(document.querySelector('.who-pop .pick-list button')).color]")
        check(colours[0] != "rgb(255, 255, 255)" and colours[1] != "rgb(0, 0, 0)", f"its menu in the dark colours ({colours})")
        shot("line-dark")
        tab.js("localStorage.setItem('ac-theme', 'light')")
        # A narrow window: with the mouse, and with a finger.
        open_page(f"#/session/{mine}", "#transcript .line", 390, 844, True)
        path = pencil_path(0)
        after = walk(path, 0)
        check(all(shown for _, shown, _ in after) and after[-1][2], f"on a narrow window the pencil is in reach too ({[s[:2] for s in after]})")
        away()
        tab.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=1)

        def tap(p: dict) -> None:
            tab.wait("!document.querySelector('.toast')", what="the toasts to go")  # (the playback stopped at once says to press play)
            for kind in ("touchStart", "touchEnd"):
                tab.call("Input.dispatchTouchEvent", type=kind, touchPoints=[{"x": p["x"], "y": p["y"]}] if kind == "touchStart" else [])

        middle = "(() => {{ const e = document.querySelector({!r}); e.scrollIntoView({{block: 'nearest'}}); const r = e.getBoundingClientRect(); return {{x: r.x + r.width / 2, y: r.y + r.height / 2, right: r.right}}; }})()"
        try:
            tap(tab.js(line_point(4)))
            tab.wait("(document.querySelector('#transcript .line.hand') || {dataset: {}}).dataset.i === '4' && !document.getElementById('audio').paused", what="the line tapped")
            tab.js("document.getElementById('audio').pause()")
            b = tab.js(middle.format('#transcript .line[data-i="4"] > .edit-btn'))
            check(tab.js("getComputedStyle(document.querySelector('#transcript .line[data-i=\"4\"] > .edit-btn')).opacity") == "1" and b["right"] <= 390,
                  "a tap on a line plays from it and shows its pencil, inside the window")
            tap(b)
            tab.wait("!!document.querySelector('.line-pop')", what="the menu, tapped open")
            tap(tab.js(middle.format('.line-pop [data-line-act="who"]')))
            tab.wait("!!document.querySelector('.who-pop')", what="who said it, on a narrow window")
            time.sleep(0.3)
            box = tab.js("(() => { const r = document.querySelector('.who-pop').getBoundingClientRect(), p = document.querySelector('#player').getBoundingClientRect();"
                         " return [Math.round(r.left), Math.round(r.right), Math.round(r.top), Math.round(r.bottom), Math.round(p.top)]; })()")
            check(box[0] >= 0 and box[1] <= 390 and box[2] >= 0 and box[3] <= box[4] and tab.js("document.documentElement.scrollWidth") == 390,
                  f"its menu fits the window, all of it clear of the player ({box})")
            shot("line-narrow")
        finally:
            tab.call("Emulation.setTouchEmulationEnabled", enabled=False)

        print("19. Samples of a voice: too little to be recognized by, kept, and added up")
        # Meetings of their own, a voice at a pitch nobody else in the check has: 18 s of it in the
        # first (with 35 s more heard as another voice, a voice of 40 s and one of 4 s), 14 s in the
        # second, 40 s in the third.
        kate = "Katherine Johnson"

        def tones_meeting(meeting: str, title: str, parts: list[tuple[float, float]]) -> dict[float, str]:
            """A phone's session of tones one after another, ``(seconds, pitch)`` (0 is silence),
            with a transcript line and a voice for each tone, as test_people.py makes them: each
            voice's number, by its pitch."""
            sound = np.concatenate([tone(s, p or 1.0, 44_100) * (1.0 if p else 0.0) for s, p in parts])
            audio.encode_aac(sound, work / f"{meeting}.m4a")
            data = (work / f"{meeting}.m4a").read_bytes()
            session = {"version": 1, "id": meeting, "title": title, "createdAt": 1790000000000, "updatedAt": 1790000000000, "notes": [],
                       "recordings": [{"id": "r1", "file": "recording-1.m4a", "createdAt": 1790000000000, "durationMs": int(sum(s for s, _ in parts) * 1000)}]}
            assert client.put(f"/api/v1/sessions/{meeting}", headers=auth, json={"session": session, "files": {"recording-1.m4a": len(data)}}).status_code == 200
            assert client.put(f"/api/v1/sessions/{meeting}/files/recording-1.m4a", headers=auth, content=data).status_code == 204
            lines, voices, at, known = [], [], 0, {}
            for s, p in parts:
                if p:
                    lines.append({"s": at, "e": at + int(s * 1000), "t": f"{int(p)} hertz"})
                    voices.append(known.setdefault(p, len(known)))
                at += int(s * 1000)
            app.library.set_transcript(meeting, "r1", lines, model="talkers", model_name=TALKERS, line_voices=voices)
            app.name_voices(meeting, "r1")
            assert app.jobs.wait_idle(60), f"the jobs of {title} didn't finish"
            return {p: str(1000 + n) for p, n in known.items()}

        def name_here(voice: str) -> None:
            """Opens the name field under a voice's name in the transcript."""
            tab.click(f"#transcript .turn .who[data-name-voice=\"{voice}\"]")
            tab.wait("!!document.querySelector('#transcript .name-pop input[name=name]')", what="the name field")

        hint = "#transcript .name-pop .remember-hint"
        box_on = "!document.querySelector('#transcript .name-pop input[name=remember]').disabled"
        first = tones_meeting("e1b2c3d4e5f6", "Sample one", [(18, 1500), (2, 0), (40, 1900), (2, 0), (4, 2300), (2, 0), (35, 1550)])
        open_page("#/session/e1b2c3d4e5f6", "#transcript .line")
        name_here(first[1500])
        check(tab.js(box_on) and tab.text(hint).startswith("Kept as a sample: 18 s of the 30 s needed to be recognized in other recordings."),
              f"a voice of 18 s alone can be remembered, as a sample, and the field says how much it has of how much is needed ({tab.text(hint)[:90]!r})")
        tab.type(kate)
        check(tab.text(hint).startswith(f"Kept as a sample: 18 s of the 30 s needed before {kate} is recognized in other recordings. Samples from other meetings add up."),
              f"with a name typed, it says it for that person ({tab.text(hint)[:110]!r})")
        tab.click("#transcript .name-pop input[name=remember]")
        shot("19-sample-first")
        tab.click("#transcript .name-pop button[type=submit]")
        tab.wait(f"[...document.querySelectorAll('#transcript .turn .who')].some(e => e.textContent === {kate!r})", what="the name to show in the transcript")
        check(eventually(f"[...document.querySelectorAll('.toast')].some(t => t.textContent.includes(\"A sample of {kate}'s voice is kept: 18 s of 30 s\"))"),
              "saved, it says that a sample is kept, and how much there is now")
        assert app.jobs.wait_idle(60)
        her = next((p for p in ui("GET", "/people")["people"] if p["name"] == kate), None)
        check(bool(her) and her["prints"] == [] and [round(x["seconds"]) for x in her["samples"]] == [18] and her["recognized"] is False,
              f"the voice library has her, by a sample of 18 s, not recognized ({her and (her['recognized'], her['voiceSeconds'])})")
        name_here(first[2300])
        check(not tab.js(box_on) and tab.text(hint) == "Keeping a voice takes 5 s of it speaking alone; this one has 4 s.",
              f"a voice of 4 s can't be remembered, and the field says what it takes ({tab.text(hint)!r})")
        check(ui("GET", "/sessions/e1b2c3d4e5f6")["voiceNames"][first[1550]] == "Speaker 4", "her other voice there, heard apart, has no name yet")
        key(tab, "Escape", "Escape", 27)
        name_here(first[1900])
        tab.type(kate)
        check(tab.text(hint).startswith(f"{kate} will be recognized in other recordings from now on."), f"a voice of 40 s would have her recognized from now on ({tab.text(hint)[:70]!r})")
        key(tab, "Escape", "Escape", 27)
        # Settings: she is there, not recognized yet, with how much there is of how much is needed.
        row = f"#who .person[data-person=\"{her['id']}\"]"
        open_page("#/settings/voices", row)
        tab.js(f"document.querySelector('{row}').scrollIntoView({{block: 'center'}})")
        check(tab.text(f"{row} .badge") == "not recognized yet" and tab.text(f"{row} .person-count").startswith("1 sample, 18 s of speech"),
              f"Settings' line for her says she isn't recognized yet, and how much is kept of her ({tab.text(row + ' summary')!r})")
        open_person(row)
        check(tab.text(f"{row} .person-standing") == "Not recognized in other recordings yet: 18 s of their speech counts, of the 30 s needed (each meeting once, by the most one recording of it gave). Samples from other meetings add up."
              and tab.text(f"{row} .person-voice .kept-what").startswith("Sample one") and tab.text(f"{row} .person-voice .kept-what").endswith(", a sample")
              and tab.text(f"{row} .person-voice .kept-act") == "delete",
              f"opened, how much there is of how much is needed, and the sample with a way to delete it ({tab.text(row)[:200]!r})")
        shot("19-settings-sample")
        # A second sample, from another meeting, typed otherwise: the field adds it to hers and says she will be recognized.
        second = tones_meeting("e2b2c3d4e5f6", "Sample two", [(14, 1500), (2, 0), (40, 1900)])
        open_page("#/session/e2b2c3d4e5f6", "#transcript .line")
        name_here(second[1500])
        tab.type("katherine  johnson")
        check(tab.text(hint).startswith(f"Kept as a sample of 14 s: with what the voice library has of {kate} already, that is 32 s of the 30 s needed, so {kate} will be recognized in other recordings from now on."),
              f"a second sample, from another meeting, is added to hers, and the field says she will be recognized ({tab.text(hint)[:140]!r})")
        tab.click("#transcript .name-pop input[name=remember]")
        tab.click("#transcript .name-pop button[type=submit]")
        tab.wait(f"[...document.querySelectorAll('#transcript .turn .who')].some(e => e.textContent === {kate!r})", what="her name, spelled as she is known")
        check(eventually(f"[...document.querySelectorAll('.toast')].some(t => t.textContent.includes(\"{kate}'s voice will be recognized from now on\"))"),
              "saved, it says she will be recognized from now on")
        assert app.jobs.wait_idle(60)
        her = next(p for p in ui("GET", "/people")["people"] if p["id"] == her["id"])
        check(her["recognized"] is True and her["voiceSeconds"] == 32.0 and len(her["samples"]) == 2, f"the library has her recognized, by two samples of 32 s together ({her['voiceSeconds']})")
        open_page("#/settings/voices", row)
        check(tab.js(f"!document.querySelector('{row} .person-standing') && !document.querySelector('{row} .badge')")
              and tab.text(f"{row} .person-count").startswith("2 samples, 32 s of speech") and tab.text(f"{row} .person-voice .kept-what").startswith("Sample one"),
              f"in Settings she is recognized now: no word of what is needed ({tab.text(row)[:120]!r})")
        # The meeting her first sample came from was matched again by itself: her other voice there is named by her voice.
        open_page("#/session/e1b2c3d4e5f6", "#transcript .line")
        found = ui("GET", "/sessions/e1b2c3d4e5f6")["who"]["voices"][first[1550]]
        check((found["name"], found["source"]) == (kate, "voiceprint")
              and tab.js(f"document.querySelector('#transcript .turn .who[data-name-voice=\"{first[1550]}\"]').textContent") == kate,
              f"the meeting her first sample came from is matched again, and her other voice there is named by her voice ({found['name']}, {found['source']})")
        # A third meeting, where she speaks 40 s: matched by itself, and named by her voice.
        third = tones_meeting("e3b2c3d4e5f6", "Sample three", [(40, 1500), (2, 0), (30, 1900)])
        open_page("#/session/e3b2c3d4e5f6", "#transcript .line")
        found = ui("GET", "/sessions/e3b2c3d4e5f6")["who"]["voices"][third[1500]]
        check((found["name"], found["source"], found["person"]) == (kate, "voiceprint", her["id"])
              and tab.js(f"document.querySelector('#transcript .turn .who[data-name-voice=\"{third[1500]}\"]').textContent") == kate
              and ui("GET", "/sessions/e3b2c3d4e5f6")["voiceNames"][third[1900]] == "Speaker 2",
              f"a later meeting names her by her voice, and nobody else ({found['name']}, {found['source']})")
        shot("19-recognized")
        # A sample deleted in Settings: she isn't recognized any more, and Settings says so.
        open_page("#/settings/voices", row)
        tab.js("window.confirm = () => true")
        open_person(row)
        tab.click(f"{row} [data-delete-print]")
        check(eventually(f"!!document.querySelector('{row} .person-standing') && document.querySelector('{row} .person-count').textContent.trim().startsWith('1 sample, 14 s of speech')")
              and tab.js(f"document.querySelector('{row}').open") is True,
              f"a sample deleted in Settings, she is not recognized again, with one sample left, and her line stays open ({tab.text(row)[:120]!r})")
        her = next(p for p in ui("GET", "/people")["people"] if p["id"] == her["id"])
        check(her["recognized"] is False and [round(x["seconds"]) for x in her["samples"]] == [14], "and so the library has it")
        names = {m: ui("GET", f"/sessions/{m}")["voiceNames"] for m in ("e1b2c3d4e5f6", "e3b2c3d4e5f6")}
        check(names["e3b2c3d4e5f6"][third[1500]] == "Speaker 1" and names["e1b2c3d4e5f6"][first[1550]] == "Speaker 4" and names["e1b2c3d4e5f6"][first[1500]] == kate,
              f"the names her voice gave go with it; the one given by hand stays ({names})")
        open_page("#/session/e3b2c3d4e5f6", "#transcript .line")
        check(tab.js(f"document.querySelector('#transcript .turn .who[data-name-voice=\"{third[1500]}\"]').textContent") == "Speaker 1",
              "and the later meeting shows her voice unnamed again")
        # Settings rounds down, as the line of what is needed does: two samples of 14.8 s, from two
        # meetings, are 14 s each and 29 s together, and not recognized.
        gauss = "Carl Friedrich Gauss"
        for n in (1, 2):
            app.people.remember(gauss, app.embedder.embed(tone(3, 2700, 16_000)), 14.8, app.embedder, session=f"gauss-{n}", recording="r1", voice=1000,
                                title=f"Gauss {n}", date=1790000000000)
        gid = next(p["id"] for p in ui("GET", "/people")["people"] if p["name"] == gauss)
        grow = f"#who .person[data-person=\"{gid}\"]"
        open_page("#/settings/voices", grow)
        check(tab.text(f"{grow} .person-count") == "2 samples, 29 s of speech" and tab.text(f"{grow} .person-voice .kept-what").startswith("Gauss 1")
              and tab.text(f"{grow} .person-voice").count(", 14 s, a sample") == 2
              and tab.text(f"{grow} .person-standing").startswith("Not recognized in other recordings yet: 29 s of their speech counts, of the 30 s needed"),
              f"Settings rounds down: 14 s each, 29 s together, of the 30 needed ({tab.text(grow)[:150]!r})")
        # Names are compared as the server compares them: "GAUß" is Gauss, whom the field then names as the library spells him.
        open_page("#/session/e2b2c3d4e5f6", "#transcript .line")
        name_here(second[1900])
        tab.type("CARL FRIEDRICH GAUß")
        check(tab.text(hint).startswith(f"{gauss} will be recognized in other recordings from now on."),
              f"a name typed with another case and ß for ss is the person of the library the server takes it for ({tab.text(hint)[:70]!r})")
        key(tab, "Escape", "Escape", 27)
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
