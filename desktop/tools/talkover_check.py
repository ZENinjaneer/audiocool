"""Checks, in a real browser, where a session's page shows somebody starting while somebody else
is speaking (talkover.py): the figures on the Stats tab and the marks in the transcript.

    .venv/bin/python tools/talkover_check.py [--shots DIR]

Starts AudioCool Desktop on a spare port with stand-ins for the models (a library in a temporary
folder) and has it transcribe an invented meeting, speaker by speaker, as the hybrid does: three
people planning a garden, one of whom comes in louder while another is speaking and takes over,
one who tries and stops, two who go on together, and a "yeah" that isn't counted. Its sound is a
tone for each person, louder where the one who takes over comes in. Then, in headless Chrome
(muted):

1. the Stats tab: a row for each person with the server's figures, and what they mean;
2. the transcript: a mark before each line somebody came in with, and none for the "yeah";
3. a mark's card: both people's words then, where the other came in, what came of it and how
   loud, playing from just before; put away by Escape and by a click elsewhere;
4. a person says who said a line: the places are found again, and the page shows them so;
5. a narrow window: the table and the card fit;
6. the dark theme;
7. a meeting from the phone whose speaker turns never overlap: the one place that can be found
   there (somebody coming in during a pause), and the Stats tab saying that is all it can find.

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

from record_check import Chrome, free_port, make_wav  # noqa: E402

ADA, GRACE, ALAN = "Ada Lovelace", "Grace Hopper", "Alan Turing"
RATE = 16_000
#: The meeting, invented: who says what, from when to when (s), and how loud (a tone's amplitude
#: for each person, louder where it says so).
SAID = [
    (0, 0.5, 7.0, "so the plan for the spring is to put the raised beds along the fence and the herbs by the kitchen door"),
    (1, 6.0, 12.5, "wait the fence side floods every april we tried that two years ago and lost the lot"),
    (2, 9.0, 9.4, "yeah"),
    (0, 13.0, 20.0, "fair enough then what about the patch behind the shed it stays dry and gets the light until the afternoon"),
    (2, 16.0, 17.2, "the shed is coming"),
    (1, 21.0, 30.0, "the shed can stay for now I would rather we started small with two beds and a few pots and see how the summer goes"),
    (2, 25.0, 31.0, "two beds is too few we have seedlings for four at least and the trays are full already"),
    (0, 32.0, 40.0, "let us say three beds then and we look at it again in june when we know how much water they need"),
    (1, 40.5, 44.0, "three it is then"),
]
LOUD = {1: (6.0, 7.0, 0.25)}  # Grace comes in at 6 s at more than twice her usual amplitude
LEVEL = {0: 0.1, 1: 0.1, 2: 0.08}
PITCH = {0: 300, 1: 520, 2: 760}
LENGTH_S = 46


def meeting_sound() -> np.ndarray:
    """The meeting's sound: a tone for each person while they speak, the tones adding up where
    two speak at once."""
    t = np.arange(LENGTH_S * RATE) / RATE
    out = np.zeros_like(t)
    for voice, start, end, _ in SAID:
        on = (t >= start) & (t < end)
        amplitude = np.full_like(t, LEVEL[voice])
        if voice in LOUD:
            a, b, louder = LOUD[voice]
            amplitude[(t >= a) & (t < b)] = louder
        out += on * amplitude * np.sin(2 * np.pi * PITCH[voice] * t)
    return out.astype(np.float32)


def lines() -> list[tuple[dict, int]]:
    """The transcript a model that writes speaker by speaker makes of it: a line for each turn,
    its words spread over it, with their times; two people's lines overlapping where both spoke."""
    out = []
    for voice, start, end, text in sorted(SAID, key=lambda x: x[1]):
        words = text.split()
        step = (end - start) * 1000 / len(words)
        s, e = int(start * 1000), int(end * 1000)
        out.append(({"s": s, "e": e, "t": text, "w": [int(i * step) for i in range(len(words))],
                     "we": [min(int(i * step + step * 0.8), e - s) for i in range(len(words))]}, voice))
    return out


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
    from audiocool_desktop.engines.base import Result
    from audiocool_desktop.engines.fake import FakeEngine, FakeLive
    from audiocool_desktop.server import create_app
    from audiocool_desktop.summaries import Summaries
    from standins import FakeEmbedder, FakeReader
    from test_summaries import fake_launcher

    class SpeakerBySpeaker(FakeEngine):
        """A stand-in for a model that writes a transcript speaker by speaker (the hybrid's way):
        the meeting's lines, each one voice's, with word timing."""

        speakers = True

        def transcribe_file(self, path, progress=lambda f, phase=None: None, cancelled=lambda: False):
            made = lines()
            return Result(segments=[seg for seg, _ in made], duration_ms=audio.probe_duration_ms(path), device=self.device,
                          line_voices=[voice for _, voice in made])

    work = Path(tempfile.mkdtemp(prefix="audiocool-talkover-check-"))
    port = free_port()
    engine = SpeakerBySpeaker("by-speaker", "Speaker by speaker")
    specs = [ModelSpec(engine.id, engine.name, "A stand-in", "cuda", lambda dev: engine, speakers=True)]
    config = Config(work / "home", library=work / "library")
    summaries = Summaries(work / "summaries", launcher=fake_launcher(work))
    app = App(config, Registry(specs, cuda=False), live=FakeLive(), reader=FakeReader([ADA, GRACE, ALAN]), embedder=FakeEmbedder(), summaries=summaries)
    server = uvicorn.Server(uvicorn.Config(create_app(app, port=port), host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    client = TestClient(create_app(app))

    def ui(method: str, path: str, **kw):
        r = client.request(method, f"/ui/api{path}", headers={"X-AudioCool": "1"}, **kw)
        assert r.status_code < 300, f"{method} {path}: {r.status_code} {r.text}"
        return r.json()

    sid = "a1b2c3d4e5f6"
    path = work / "meeting.m4a"
    audio.encode_aac(meeting_sound(), path, sample_rate=RATE)
    data = path.read_bytes()
    session = {"version": 1, "id": sid, "title": "Planning the garden", "createdAt": 1790000000000, "updatedAt": 1790000000000, "notes": [],
               "recordings": [{"id": "r1", "file": "recording-1.m4a", "createdAt": 1790000000000, "durationMs": LENGTH_S * 1000}]}
    auth = {"Authorization": f"Bearer {config.token}"}
    assert client.put(f"/api/v1/sessions/{sid}", headers=auth, json={"session": session, "files": {"recording-1.m4a": len(data)}}).status_code == 200
    assert client.put(f"/api/v1/sessions/{sid}/files/recording-1.m4a", headers=auth, content=data).status_code == 204
    ui("POST", f"/sessions/{sid}/transcribe", json={"model": engine.id, "recordingIds": None})
    assert app.jobs.wait_idle(60), "the meeting's jobs didn't finish"
    for voice, name in ((1000, ADA), (1001, GRACE), (1002, ALAN)):
        app.library.name_voice(sid, voice, name)

    wav = work / "microphone.wav"
    make_wav(wav, 2)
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

    def open_page(width: int = 1440, height: int = 900, mobile: bool = False, session_id: str = sid) -> None:
        tab.size(width, height, mobile)
        tab.call("Page.navigate", url="about:blank")
        tab.wait("location.href === 'about:blank'", what="the empty page")
        tab.call("Page.navigate", url=f"{base}/#/session/{session_id}")
        tab.wait("!!document.querySelector('#transcript .line')", what="the transcript")
        time.sleep(0.4)

    def detail() -> dict:
        return ui("GET", f"/sessions/{sid}")

    def key(name: str, code: str, virtual: int) -> None:
        for kind in ("keyDown", "keyUp"):
            tab.call("Input.dispatchKeyEvent", type=kind, key=name, code=code, windowsVirtualKeyCode=virtual)

    try:
        d = detail()
        marks = d["talkover"]["r1"]
        by_name = {row["name"]: row["talkOver"] for row in d["statistics"]["rows"]}
        print(f"The server: {len(marks)} places; " + "; ".join(f"{n}: {o}" for n, o in by_name.items()))
        check([(m["by"], m["over"], m["outcome"]) for m in marks] == [(1001, 1000, "took"), (1002, 1000, "tried"), (1002, 1001, "both")],
              "the server found Grace taking over from Ada, Alan trying and stopping, and Alan and Grace going on together (and no place for the \"yeah\")")
        check(marks[0]["louder"] is True and all(m["louder"] is not True for m in marks[1:]), f"only Grace came in louder than her usual ({[m['usualDb'] for m in marks]} dB)")

        print("1. The Stats tab")
        open_page()
        tab.click('#side-tabs .tab[data-side="stats"]')
        tab.wait("!!document.querySelector('#over-stats .over-table')", what="the table of who started while someone else spoke")
        rows = tab.js("[...document.querySelectorAll('#over-stats tbody tr')].map(r => [r.querySelector('th').textContent.trim(), ...[...r.querySelectorAll('td')].map(c => c.textContent.trim())])")
        expected = [[row["name"], str(o["started"]), str(o["took"]), str(o["stopped"]), f"{o['louder']} of {o['measured']}" if o["measured"] else "–", str(o["overThem"])]
                    for row in d["statistics"]["rows"] if (o := row.get("talkOver"))]
        check(rows == expected, f"a row for each person with the server's figures ({rows})")
        heads = tab.js("[...document.querySelectorAll('#over-stats thead th')].map(c => c.textContent.trim())")
        check(heads == ["Who", "Came in", "Other stopped", "They stopped", "Louder", "Came in on them"], f"its columns ({heads})")
        foot = tab.text("#over-stats .stat-foot")
        check("6 dB" in foot and "six times in ten" in foot and "yeah" in foot, "what the figures mean is said under them, with how far the level can be trusted")
        check(not any(word in tab.text("#tab-stats").lower() for word in ("rude", "aggressive", "dominant", "interrupt")), "no word that judges")
        check(tab.js("document.querySelector('#over-stats').scrollWidth <= document.querySelector('#over-stats').clientWidth + 1"), "the table fits the panel")
        tab.js("document.querySelector('#over-stats').scrollIntoView({block: 'center'})")
        time.sleep(0.2)
        shot("1-stats")

        print("2. The transcript")
        found = tab.js("[...document.querySelectorAll('#transcript .over-mark')].map(b => [b.textContent.trim(), b.nextElementSibling && b.nextElementSibling.dataset.i])")
        check(found == [[f"while {ADA} spoke", str(marks[0]["line"])], [f"while {ADA} spoke", str(marks[1]["line"])], [f"while {GRACE} spoke", str(marks[2]["line"])]],
              f"a mark before each line somebody came in with, saying whom they came in on ({found})")
        yeah = next(i for i, (seg, _) in enumerate(lines()) if seg["t"] == "yeah")
        check(tab.js(f"!document.querySelector('#transcript .line[data-i=\"{yeah}\"]').previousElementSibling?.classList.contains('over-mark')"), "none for the \"yeah\"")
        tab.js("document.querySelector('#transcript .over-mark').scrollIntoView({block: 'center'})")
        shot("2-transcript")

        print("3. A mark's card")
        tab.click("#transcript .over-mark[data-over='0']")
        tab.wait("!!document.querySelector('.over-pop')", what="the card")
        card = tab.js("[...document.querySelectorAll('.over-pop .over-said')].map(e => [e.querySelector('.over-who').textContent.trim(), e.querySelector('.over-words').textContent])")
        card = [[who, " ".join(words.split())] for who, words in card]
        m = marks[0]
        check(card == [[ADA, f"…{m['overBefore']} {m['overAfter']}…"], [GRACE, f"{m['byWords']}…"]], f"both people's words then ({card})")
        check(m["overBefore"].endswith("the herbs by") and m["overAfter"] == "the kitchen door", "Ada's words up to where Grace came in, and those she said after")
        check(tab.js("!!document.querySelector('.over-pop .over-said .came-in')"), "where Grace came in is marked in Ada's words")
        what = tab.text(".over-pop .over-what")
        check(what.startswith(f"{ADA} stopped") and f"{GRACE} went on" in what and "dB above their usual level" in what, f"what came of it, and how loud ({what!r})")
        check(tab.text(".over-pop .pop-head").endswith(f"{GRACE} started while {ADA} was speaking"), f"its heading ({tab.text('.over-pop .pop-head')!r})")
        inside = tab.js("(() => { const p = document.querySelector('.over-pop').getBoundingClientRect(), t = document.querySelector('#transcript').getBoundingClientRect(); return p.left >= t.left - 1 && p.right <= t.right + 1; })()")
        check(inside, "the card is within the transcript")
        check(tab.js("[...document.querySelectorAll('#transcript .over-mark')].map(b => b.getAttribute('aria-expanded'))") == ["true", "false", "false"],
              "its mark says it is open, and the others that they are not")
        shot("3-card")
        tab.click(".over-pop button[data-seek]")
        tab.wait("document.getElementById('audio').currentTime > 0", what="the playback")
        at = tab.js("document.getElementById('audio').currentTime")
        check(3.0 <= at <= 4.5, f"playing from just before Grace came in ({at:.1f} s; she came in at {m['s'] / 1000:.1f} s)")
        tab.js("document.getElementById('audio').pause()")
        check(tab.js("!!document.querySelector('.over-pop')"), "the card stays while it plays")
        tab.click("#transcript .over-mark[data-over='0']")
        check(tab.js("!document.querySelector('.over-pop') && !document.querySelector('.over-mark[aria-expanded=\"true\"]')"), "its mark clicked again puts it away")
        tab.click("#transcript .over-mark[data-over='1']")
        tab.wait("document.querySelector('.over-pop') && document.querySelector('.over-pop .pop-head').textContent.includes('Alan')", what="the second card")
        what = tab.text(".over-pop .over-what")
        check(what.startswith(f"{ALAN} stopped") and f"{ADA} went on" in what, f"one who tried and stopped ({what!r})")
        key("Escape", "Escape", 27)
        check(tab.js("!document.querySelector('.over-pop')"), "Escape puts it away")
        tab.click("#transcript .over-mark[data-over='2']")
        tab.wait("!!document.querySelector('.over-pop')", what="the third card")
        check(tab.text(".over-pop .over-what").startswith("Both went on"), f"two who went on together ({tab.text('.over-pop .over-what')!r})")
        tab.click("#title")
        check(tab.js("!document.querySelector('.over-pop')"), "a click elsewhere puts it away")
        check(not tab.problems, f"the page's script complained of nothing ({tab.problems})")

        print("4. A person says who said a line")
        grace_line = marks[0]["line"]
        seg = d["session"]["recordings"][0]["transcript"][grace_line]
        ui("PUT", f"/sessions/{sid}/recordings/r1/speakers", json={"lines": [grace_line], "s": [seg["s"]], "e": [seg["e"]], "voice": 1000})
        assert app.jobs.wait_idle(60)
        after = detail()
        check([(x["by"], x["over"]) for x in after["talkover"]["r1"]] == [(1002, 1000), (1002, 1001)] and not after["statistics"]["talkOver"]["pending"],
              "Grace's line given to Ada: Ada didn't come in over herself, and that is found again")
        open_page()
        check(tab.js("document.querySelectorAll('#transcript .over-mark').length") == 2, "the page shows the two places there now are")
        ui("PUT", f"/sessions/{sid}/recordings/r1/speakers", json={"lines": [grace_line], "s": [seg["s"]], "e": [seg["e"]], "back": True})
        assert app.jobs.wait_idle(60)
        check(len(detail()["talkover"]["r1"]) == 3, "given back, Grace's place is there again")

        print("5. A narrow window")
        open_page(390, 844, mobile=True)
        tab.click('#view-tabs .tab[data-side="stats"]')
        tab.wait("!!document.querySelector('#over-stats .over-table')", what="the table on a narrow window")
        check(tab.js("document.documentElement.scrollWidth <= innerWidth"), "nothing is wider than the window")
        check(tab.js("document.querySelector('#over-stats').scrollWidth <= document.querySelector('#over-stats').clientWidth + 1"), "the table fits")
        tab.js("document.querySelector('#over-stats').scrollIntoView({block: 'start'})")
        time.sleep(0.2)
        shot("5-narrow-stats")
        tab.click('#view-tabs .tab[data-pane="transcript"]')
        tab.click("#transcript .over-mark[data-over='0']")
        tab.wait("!!document.querySelector('.over-pop')", what="the card on a narrow window")
        fits = tab.js("(() => { const p = document.querySelector('.over-pop').getBoundingClientRect(); return p.left >= 0 && p.right <= innerWidth; })()")
        check(fits, "the card fits the window")
        shot("5-narrow-card")
        names = tab.js("[...document.querySelectorAll('#over-stats tbody th')].map(c => c.scrollWidth <= c.clientWidth + 1)")
        check(all(names), "the names in the table are whole, wrapped where they don't fit")
        print("6. Dark")
        tab.js("localStorage.setItem('ac-theme', 'dark')")
        open_page()
        tab.click("#transcript .over-mark[data-over='0']")
        tab.wait("!!document.querySelector('.over-pop')", what="the card, dark")
        dark = tab.js("[getComputedStyle(document.querySelector('.over-pop')).backgroundColor, getComputedStyle(document.querySelector('.over-mark')).color]")
        check(dark[0] != "rgb(255, 255, 255)", f"the card and the marks take the dark theme's colours ({dark})")
        shot("6-dark-card")
        tab.js("localStorage.removeItem('ac-theme')")

        print("7. Turns in which nobody speaks at once")
        # The phone's transcript and turns, one voice at a time: Grace asks something in a pause of Ada's.
        other = "b1b2c3d4e5f6"
        said = [(0, 0, 3.4, "so the beds go along the fence this year"), (1, 3.6, 4.2, "which fence"),
                (0, 4.3, 9.0, "the one by the road where the light is best")]
        phone = {"version": 1, "id": other, "title": "The fence", "createdAt": 1790000000000, "updatedAt": 1790000000000, "notes": [],
                 "voices": [{"id": 0, "name": ADA}, {"id": 1, "name": GRACE}],
                 "recordings": [{"id": "r1", "file": "recording-1.m4a", "createdAt": 1790000000000, "durationMs": 10_000,
                                 "transcript": [{"s": int(a * 1000), "e": int(b * 1000), "t": t} for _, a, b, t in said],
                                 "speakers": [[int(a * 1000), int(b * 1000), v] for v, a, b, _ in said]}]}
        assert client.put(f"/api/v1/sessions/{other}", headers=auth, json={"session": phone, "files": {}}).status_code == 200
        theirs = ui("GET", f"/sessions/{other}")
        check([(m["by"], m["over"], m["outcome"]) for m in theirs["talkover"]["r1"]] == [(1, 0, "tried")] and theirs["statistics"]["totals"]["overlapMs"] == 0,
              "the server found Grace's question in Ada's pause, in turns where nobody speaks at once")
        open_page(session_id=other)
        tab.click('#side-tabs .tab[data-side="stats"]')
        tab.wait("!!document.querySelector('#over-stats .over-table')", what="the table for the phone's meeting")
        foot = tab.text("#over-stats .stat-foot")
        check("Nobody speaks at once in the speaker turns of this session" in foot and "pause" in foot,
              f"the Stats tab says that only somebody coming in during a pause can be found there ({foot!r})")
        check(tab.js("document.querySelectorAll('#transcript .over-mark').length") == 1, "the transcript marks that place")
        tab.js("document.querySelector('#over-stats').scrollIntoView({block: 'center'})")
        time.sleep(0.2)
        shot("7-no-overlap-stats")
        open_page()
        tab.click('#side-tabs .tab[data-side="stats"]')
        tab.wait("!!document.querySelector('#over-stats .stat-foot')", what="the garden meeting's figures")
        check("Nobody speaks at once" not in tab.text("#over-stats .stat-foot"), "a meeting whose turns overlap doesn't say so")
        check(not tab.problems, f"the page's script complained of nothing ({tab.problems})")
        with open(work / "detail.json", "w") as f:
            json.dump(detail(), f, indent=1)
    finally:
        chrome.close()
        server.should_exit = True
        app.close()
    print(f"\n{len(failures)} failed" if failures else "\nAll passed")
    for what in failures:
        print(f"  FAIL {what}")
    shutil.rmtree(work, ignore_errors=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
