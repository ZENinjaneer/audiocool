"""Uses the voice library's ways of sounding (people.py, profiles) in a real browser, on a server
people sign in to, and checks what a meeting's owner and an editor of it see.

    flock -s /tmp/audiocool-browser-check.lock .venv/bin/python tools/voice_profiles_check.py [--shots DIR] [--chrome PATH]

It doesn't record, so run it with the browser checks' lock shared (``flock -s``, as above); it
takes no lock itself. Needs PyJWT and cryptography (requirements.txt). Starts AudioCool Desktop
on a spare port with sign-in on (auth.py), with a stand-in for the provider's keys and tokens
(tests/test_auth.py), and stand-ins for the models: a fake engine, and the tests' stand-in for the
voiceprint model (tests/standins.py: a voice is a tone, and the stand-in hears nothing above
3.2 kHz, so sound above 4 kHz makes a recording a meeting's without changing its voices). Its own
summaries folder, no summary model; everything in a temporary folder, and Chrome headless and
muted. Ada's meetings come as the phone sends them, each a recording of tones, with a transcript
whose lines say which voice speaks them. The check goes through:

1. a meeting heard through a meeting's sound, its voice named Hedy Lamarr and remembered;
2. Grace, an editor of a second meeting, a dial-in in which Hedy's voice came through a phone
   line: no question, no name suggested, nothing to remember, and nothing of the voice library,
   on her page (the field for a voice's name too) or from the server, which refuses her a
   suggestion's name taken and remembered;
3. Ada's page of it: the question "Is Speaker 1 Hedy Lamarr, on a phone line?", Yes, and then
   the voice's tag "sounded different" and its sentence; the voice library has Hedy's way on a
   phone line, confirmed;
4. a third meeting, where her voice sounded different in a meeting's sound, named and
   remembered in the page's own field: what the page says, and the tag;
5. Ada's Settings, Voices: Hedy's line in the voice library, which opens on her three ways, with
   the meeting each came from, and stays open as the list is drawn again; one way forgotten;
6. Grace's page again: the name Ada gave the voice, and still nothing of the voice library;
7. Ada's Settings again, after two more meetings in which the voice library recognized Hedy:
   each of Hedy's voiceprints with its Play, which loads and plays the speech it was made of (as
   long as it says), pauses when pressed as a hand presses it, and how its sound was; the other
   meetings her voice is named in, counted on a line of their own as they come (nothing under it
   moves) and shown when asked, each to listen to, one kept too (it joins the way she sounds in
   Standup, whose Play then plays the two one after another) and one kept instead of Standup's
   (which goes, with its speech).

The people, their meetings and their sound are invented or generated here.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

DESKTOP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DESKTOP))
sys.path.insert(0, str(DESKTOP / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from record_check import Chrome, free_port, make_wav  # noqa: E402

ADA = {"sub": "6d1f2a4b-8c3e-4f5a-9b7d-0e1c2d3f4a51", "preferred_username": "ada", "name": "Ada Example"}
GRACE = {"sub": "9e8d7c6b-5a4f-4e3d-8c2b-1a0f9e8d7c62", "preferred_username": "grace", "name": "Grace Example"}
HEDY = "Hedy Lamarr"
LOW, HIGH, OTHER = 300.0, 600.0, 1100.0  # Hedy's voice, somebody else's, and Hedy sounding different


def slow_click(tab, selector: str, hold: float) -> None:
    """A click in the middle of the element, as a hand makes it: the button held down for
    ``hold`` seconds before it is let go (Tab.click lets go at once)."""
    box = tab.wait(f"(() => {{ const e = document.querySelector({selector!r}); if (!e) return null; e.scrollIntoView({{block: 'center'}});"
                   " const r = e.getBoundingClientRect(); return r.width ? {x: r.x + r.width / 2, y: r.y + r.height / 2} : null; })()",
                   what=f"{selector} to be there")
    tab.call("Input.dispatchMouseEvent", type="mousePressed", x=box["x"], y=box["y"], button="left", clickCount=1)
    time.sleep(hold)
    tab.call("Input.dispatchMouseEvent", type="mouseReleased", x=box["x"], y=box["y"], button="left", clickCount=1)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--shots", help="folder for screenshots of the pages along the way")
    p.add_argument("--chrome", default=None, help="the browser to drive (default: google-chrome, chromium or chromium-browser on the PATH)")
    args = p.parse_args()
    binary = args.chrome or next((b for b in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser") if shutil.which(b)), None)
    if binary is None:
        print("No Chrome or Chromium on the PATH.", file=sys.stderr)
        return 2
    shots = Path(args.shots) if args.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)

    import numpy as np
    import uvicorn
    from conftest import T0, phone_session, tone
    from standins import FakeEmbedder
    from test_auth import ISSUER, USERS, Provider, settings, token

    from audiocool_desktop import audio, auth
    from audiocool_desktop.app import App
    from audiocool_desktop.config import Config
    from audiocool_desktop.engines import ModelSpec, Registry
    from audiocool_desktop.engines.fake import FakeEngine, FakeLive
    from audiocool_desktop.server import create_app
    from audiocool_desktop.spaces import Spaces, space_key
    from audiocool_desktop.summaries import Summaries

    failures: list[str] = []

    def check(ok: bool, what: str) -> None:
        print(("  ok   " if ok else "  FAIL ") + what, flush=True)
        if not ok:
            failures.append(what)

    work = Path(tempfile.mkdtemp(prefix="audiocool-voice-profiles-check-"))
    engine = FakeEngine("fake-best", "Fake best")
    app = App(Config(work / "home", library=work / "library"),
              Registry([ModelSpec("fake-best", "Fake best", "A stand-in", "cuda", lambda dev: engine)], cuda=False),
              live=FakeLive(), summaries=Summaries(work / "summaries"), start_worker=False, embedder=FakeEmbedder())
    provider = Provider()
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    port = free_port()
    api = create_app(app, port=port, verifier=verifier)
    app.jobs.start()
    server = uvicorn.Server(uvicorn.Config(api, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    base = f"http://127.0.0.1:{port}"
    tokens = {who["sub"]: token(exp=int(time.time()) + 3 * 3600, groups=[USERS], **who) for who in (ADA, GRACE)}
    make_wav(work / "mic.wav", 2)
    chrome = Chrome(work / "mic.wav", work / "profile", binary, prompts=False)
    tabs: dict[int, str] = {}

    def ask(who: dict, method: str, path: str, body: dict | None = None):
        """The server's answer to a request of ``who``'s (signed in), as the page would make it."""
        headers = {"X-AudioCool": "1", "X-Forwarded-Access-Token": tokens[who["sub"]], **({"Content-Type": "application/json"} if body is not None else {})}
        request = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None, headers=headers)
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read() or b"null")

    def phone(code: str, method: str, path: str, data: bytes) -> int:
        request = urllib.request.Request(base + "/api/v1" + path, method=method, data=data,
                                         headers={"Authorization": f"Bearer {code}", "Content-Type": "application/json" if path.count("/") == 2 else "application/octet-stream"})
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status

    def meeting(code: str, space, sid: str, title: str, parts: list[tuple[float, float]], wide: bool, at: int) -> None:
        """A meeting of Ada's as the phone sends it: a recording of tones one after another,
        ``(seconds, pitch)``, heard through a meeting's sound (``wide``: something above 4 kHz all
        along) or a phone line (nothing there), and a transcript of a line for each, its voice by
        its pitch; then its voices matched."""
        sound = np.concatenate([tone(seconds, pitch) for seconds, pitch in parts])
        if wide:
            sound = sound + 0.1 * tone(len(sound) / 44_100 + 1, 5_000.0)[:len(sound)]
        path = work / f"{sid}.m4a"
        audio.encode_aac(sound, path)
        data = path.read_bytes()
        total = int(sum(seconds for seconds, _ in parts) * 1000)
        session = phone_session(sid, title=title, recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": at, "durationMs": total}], notes=[], updated=at)
        session["createdAt"] = at
        phone(code, "PUT", f"/sessions/{sid}", json.dumps({"session": session, "files": {"recording-1.m4a": len(data)}}).encode())
        phone(code, "PUT", f"/sessions/{sid}/files/recording-1.m4a", data)
        lines, voices, start, known = [], [], 0, {}
        for seconds, pitch in parts:
            lines.append({"s": start, "e": start + int(seconds * 1000), "t": f"A line at {int(pitch)} hertz."})
            voices.append(known.setdefault(pitch, len(known)))
            start += int(seconds * 1000)
        space.app.library.set_transcript(sid, "r1", lines, model="talkers", model_name="Talkers", line_voices=voices)
        space.app.name_voices(sid, "r1")
        app.jobs.wait_idle(60)

    def wait(tab, expression: str, timeout: float = 20.0, what: str | None = None):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                value = tab.js(expression)
            except RuntimeError as e:
                if "navigated" not in str(e) and "context" not in str(e).lower():
                    raise
                value = None
            if value:
                return value
            time.sleep(0.1)
        try:
            shown = " ".join((tab.js("location.href + ' | ' + (document.body ? document.body.innerText : '')") or "").split())[:600]
        except RuntimeError:
            shown = "(nothing to read)"
        raise TimeoutError(f"waited {timeout:.0f} s for {what or expression}; page problems: {tab.problems}; the page shows: {shown}")

    def open_tab(at: str, ready: str, who: dict):
        """A tab at ``at``, signed in as ``who`` (their token on every request, as the proxy adds it)."""
        tab, target = chrome.new_tab("about:blank")
        tabs[id(tab)] = target
        tab.size(1280, 900)
        tab.call("Network.enable")
        tab.call("Network.setExtraHTTPHeaders", headers={"X-Forwarded-Access-Token": tokens[who["sub"]]})
        tab.call("Page.navigate", url=f"{base}/{at}")
        wait(tab, ready, what=f"the page at {at}")
        tab.js("window.confirm = () => true")
        return tab

    def go(tab, hash_: str, ready: str) -> None:
        tab.js(f"location.hash = {hash_!r}")
        wait(tab, ready, what=f"the page at {hash_}")

    def speakers(tab) -> None:
        """The session page's Speakers tab, open."""
        wait(tab, "document.querySelector('button.tab[data-side=\"speakers\"]') !== null", what="the Speakers tab")
        tab.js("document.querySelector('button.tab[data-side=\"speakers\"]').click()")
        wait(tab, "!document.querySelector('#tab-speakers').hidden && document.querySelector('#tab-speakers .voice') !== null", what="the Speakers card")

    def shot(tab, name: str) -> None:
        if shots:
            # (Once the page has seen the jobs end that remembering a voice queues, matching the
            # voices again: their banner would stand in the picture.)
            try:
                wait(tab, "document.querySelector('#banner .job-banner') === null", timeout=15)
            except TimeoutError:
                pass
            tab.js("document.querySelectorAll('.toast').forEach((t) => t.remove())")  # (what was said along the way)
            tab.shot(shots / name)

    def toasts(tab) -> str:
        return tab.js("[...document.querySelectorAll('.toast')].map((t) => t.textContent).join(' | ')") or ""

    def hedy() -> dict:
        return next(p for p in ask(ADA, "GET", "/ui/api/people")["people"] if p["name"] == HEDY)

    # Everything on a session's page of the question, of a name suggested, of remembering and of
    # ways of sounding: the question, its dot on the Speakers tab and the "?" in the transcript;
    # Yes and the Suggested buttons, what remembers, the tag and the sentence; the band named.
    nothing_of_it = """(() => ({ asks: document.querySelectorAll('#tab-speakers .confirm').length, dot: document.querySelectorAll('.tab .ask-dot').length,
      mark: document.querySelectorAll('#transcript button.ask').length, accept: document.querySelectorAll('[data-accept]').length,
      remember: document.querySelectorAll('[data-remember], input[name="remember"]').length, guess: document.querySelectorAll('.guess').length,
      tag: document.querySelectorAll('.room-tag.sounded').length, sentence: document.querySelectorAll('.sounded-different').length,
      band: document.body.innerText.includes('on a phone line') }))()"""
    none = {"asks": 0, "dot": 0, "mark": 0, "accept": 0, "remember": 0, "guess": 0, "tag": 0, "sentence": 0, "band": False}

    try:
        for who in (ADA, GRACE):
            ask(who, "GET", "/ui/api/info")  # (each person's space, made as they first come)
        spaces = Spaces.of_app(app)
        ada_key = space_key(ISSUER, ADA["sub"])
        space = spaces.get(ada_key)
        code = ask(ADA, "GET", "/ui/api/pair")["token"]

        print("1. A meeting by a meeting's sound, its voice named and remembered", flush=True)
        meeting(code, space, "a1a1a1a1a1a1", "Standup", [(45, LOW), (5, HIGH)], wide=True, at=T0)
        ask(ADA, "PUT", "/ui/api/sessions/a1a1a1a1a1a1/voices/1000", {"name": HEDY, "remember": True})
        app.jobs.wait_idle(60)
        ways = hedy()["profiles"]
        check([w["band"] for w in ways] == ["wide"], f"Hedy is known one way, in a meeting ({[w['band'] for w in ways]})")

        print("2. Grace, an editor of a dial-in shared with her", flush=True)
        meeting(code, space, "b2b2b2b2b2b2", "Dial-in", [(45, LOW), (5, HIGH)], wide=False, at=T0 + 86_400_000)
        evidence = ask(ADA, "GET", "/ui/api/sessions/b2b2b2b2b2b2")["who"]["voices"]["1000"]
        check(evidence["name"] is None and [(c["name"], c.get("across"), c.get("band")) for c in evidence["suggestions"]] == [(HEDY, True, "narrow")],
              f"to Ada, the voice is only suggested to be Hedy's, across the band ({evidence['name']!r}, {evidence['suggestions']})")
        ask(ADA, "PUT", "/ui/api/sessions/b2b2b2b2b2b2/sharing", {"shares": [
            {"kind": "person", "subject": GRACE["sub"], "username": "grace", "name": GRACE["name"], "role": "editor"}]})
        grace = open_tab(f"#/shared/{ada_key}/b2b2b2b2b2b2", "document.querySelector('#transcript .line') !== null", GRACE)
        speakers(grace)
        seen = grace.js(nothing_of_it)
        check(seen == none, f"no question, no name suggested, nothing to remember, nothing of the voice library ({seen})")
        # The field for the voice's name, under its name in the transcript (where the names
        # suggested are offered) and in the Speakers tab: hers to name it for the meeting alone.
        for where, form in (("#transcript", "#transcript .name-pop form.voice-form"), ("#tab-speakers", "#tab-speakers form.voice-form")):
            grace.click(f"{where} [data-name-voice='1000']")
            wait(grace, f"document.querySelector({form!r}) !== null", what=f"the field for the voice's name in {where}")
            seen = grace.js(nothing_of_it)
            check(seen == none and "for this meeting alone" in grace.text(form), f"and in the field for its name in {where} the same ({seen})")
            if where == "#transcript":
                shot(grace, "editor-dial-in.png")
            grace.click(f"{form} [data-cancel]")
            wait(grace, f"document.querySelector({form!r}) === null", what="the field put away")
        theirs = ask(GRACE, "GET", f"/ui/api/shared/{ada_key}/b2b2b2b2b2b2")["who"]["voices"]["1000"]
        check(theirs["suggestions"] == [] and theirs.get("profile") is None and theirs.get("keep") is None,
              f"nor does the server tell her any of it ({theirs['suggestions']}, {theirs.get('profile')}, {theirs.get('keep')})")
        try:
            ask(GRACE, "POST", f"/ui/api/shared/{ada_key}/b2b2b2b2b2b2/voices/1000/suggestion", {"name": HEDY, "accept": True, "remember": True})
            refused = 200
        except urllib.error.HTTPError as e:
            refused = e.code
        check(refused == 403 and hedy()["profiles"] == ways, f"nor take the name and remember it, asked of the server itself ({refused})")

        print("3. Ada's page of it: the question, and Yes", flush=True)
        ada = open_tab("#/session/b2b2b2b2b2b2", "document.querySelector('#transcript .line') !== null", ADA)
        speakers(ada)
        wait(ada, "document.querySelector('#tab-speakers .confirm') !== null", what="the question")
        seen = ada.js(nothing_of_it)
        check(seen["asks"] == 1 and seen["dot"] >= 1 and seen["mark"] >= 1 and seen["remember"] == 1 and seen["tag"] == 0,
              f"to her: the question, its dot (on each strip of tabs), the \"?\" in the transcript, and a Yes that remembers; no tag yet ({seen})")
        unnamed = ada.text("#tab-speakers .voice[data-voice='1000'] .voice-head .who")
        asked, why = ada.text("#tab-speakers .confirm .confirm-q"), ada.text("#tab-speakers .confirm .confirm-why")
        check(asked == f"Is {unnamed} {HEDY}, on a phone line?", f"the question ({asked!r})")
        check("this voice came through a phone line, so it is only asked" in why and "Yes also keeps this voice in the voice library" in why,
              f"why it only asks, and what Yes does ({why!r})")
        ada.js("document.querySelector('#tab-speakers .confirm').scrollIntoView({block: 'center'})")
        shot(ada, "owner-question.png")
        ada.click("#tab-speakers .confirm [data-accept][data-remember]")
        wait(ada, "document.querySelector('#tab-speakers .voice[data-voice=\"1000\"] .room-tag.sounded') !== null", timeout=30, what="the tag")
        said = toasts(ada)
        check(f"{HEDY} sounded different here (a phone line)" in said, f"what it says on Yes ({said!r})")
        app.jobs.wait_idle(60)
        if ada.js("document.querySelector('#tab-speakers .voice[data-voice=\"1000\"] .sounded-different') === null"):
            ada.click("[data-expand='v1000']")
        sentence = wait(ada, "(document.querySelector('#tab-speakers .voice[data-voice=\"1000\"] .sounded-different') || {}).textContent", what="the sentence")
        check(sentence == f"{HEDY} sounded different here (a phone line): kept as another way {HEDY} sounds.", f"the sentence ({sentence!r})")
        check(ada.text("#tab-speakers .voice[data-voice='1000'] .voice-head").startswith(HEDY), "the voice is hers")
        shot(ada, "owner-sounded-different.png")
        ways = hedy()["profiles"]
        check([(w["band"], (w.get("started") or {}).get("why"), (w.get("started") or {}).get("confirmed")) for w in ways]
              == [("wide", None, None), ("narrow", "band", True)], f"her way on a phone line, confirmed ({ways})")

        print("4. A meeting where she sounded different, named in the page's field", flush=True)
        meeting(code, space, "c3c3c3c3c3c3", "Retro", [(45, OTHER), (5, HIGH)], wide=True, at=T0 + 2 * 86_400_000)
        go(ada, "#/session/c3c3c3c3c3c3", "document.querySelector('#transcript .line') !== null")
        speakers(ada)
        ada.click("#tab-speakers [data-name-voice='1000']")
        form = "#tab-speakers form.voice-form"
        wait(ada, f"document.querySelector({form + ' input[name=remember]'!r}) !== null", what="the field for the voice's name")
        ada.js(f"(() => {{ const f = document.querySelector({form!r}); f.elements.name.value = {HEDY!r};"
               " f.elements.name.dispatchEvent(new Event('input', {bubbles: true})); })()")
        wait(ada, f"!document.querySelector({form + ' input[name=remember]'!r}).disabled", what="Remember this voice, to tick")
        ada.js(f"(() => {{ const f = document.querySelector({form!r}); f.elements.remember.checked = true; f.requestSubmit(); }})()")
        wait(ada, "document.querySelector('#tab-speakers .voice[data-voice=\"1000\"] .room-tag.sounded') !== null", timeout=30, what="the tag")
        said = toasts(ada)
        check(f"{HEDY} sounded different here: kept as another way {HEDY} sounds in a meeting." in said, f"what it says ({said!r})")
        ways = hedy()["profiles"]
        check([(w["band"], (w.get("started") or {}).get("why")) for w in ways] == [("wide", None), ("narrow", "band"), ("wide", "sound")],
              f"a second way in a meeting's sound ({[(w['band'], w.get('started')) for w in ways]})")
        app.jobs.wait_idle(60)
        shot(ada, "owner-sounded-different-in-a-meeting.png")

        print("5. Ada's Settings", flush=True)
        go(ada, "#/settings/voices", "document.querySelector('#who .person-profiles') !== null && !document.querySelector('.settings-section[data-section=\"voices\"]').hidden")
        row = f"#who details.person[data-person='{hedy()['id']}']"
        count = ada.text(f"{row} .person-count")
        check(count.startswith("3 voiceprints, ") and count.endswith(" of speech, known 3 ways") and ada.js(f"document.querySelector({row!r}).open") is False,
              f"her line in the voice library, closed: what is kept of her, and that she is known 3 ways ({count!r})")
        ada.click(f"{row} summary")
        wait(ada, f"document.querySelector({row!r}).open", what="her line open")
        line = ada.text(f"{row} .person-profiles")
        check("in a meeting: Standup (" in line and "on a phone line: Dial-in (" in line and "in a meeting, sounding different: Retro (" in line
              and line.count("forget") == 3, f"opened, her three ways, with their meetings ({line!r})")
        # Drawn again (a switch of the page's changed), her line stays open.
        kept_screen = ask(ADA, "GET", "/ui/api/settings")["keepScreen"]
        for flipped in (not kept_screen, kept_screen):  # (and the switch back as it was)
            ada.click("#keep-screen")
            deadline = time.monotonic() + 10
            while ask(ADA, "GET", "/ui/api/settings")["keepScreen"] != flipped and time.monotonic() < deadline:
                time.sleep(0.1)
            time.sleep(0.6)  # (the list drawn again after the switch is saved)
            check(ada.js(f"document.querySelector({row!r}).open") is True and ada.js("document.querySelector('#keep-screen').checked") is flipped,
                  f"the switch saved ({'on' if flipped else 'off'}), the list drawn again, and her line stays open")
        ada.js(f"document.querySelector({row + ' .person-profiles'!r}).scrollIntoView({{block: 'center'}})")
        shot(ada, "settings-ways.png")
        ada.click(f"{row} [data-forget-profile][data-band='on a phone line']")
        wait(ada, f"(document.querySelector({row + ' .person-count'!r}) || {{textContent: ''}}).textContent.trim().endsWith('known 2 ways')", what="the way forgotten")
        line = ada.text(f"{row} .person-profiles")
        check("on a phone line" not in line and "Standup" in line and "Retro" in line and ada.js(f"document.querySelector({row!r}).open") is True,
              f"forgotten, the others kept, and her line still open ({line!r})")
        ways = hedy()["profiles"]
        check([w["band"] for w in ways] == ["wide", "wide"] and hedy()["recognized"], f"in the voice library too, and she is still recognized ({ways})")
        shot(ada, "settings-way-forgotten.png")
        check(not ada.problems, f"Ada's pages' script raised nothing ({ada.problems})")

        print("6. Grace's page again", flush=True)
        grace.js("window.beforeReload = true; location.reload()")
        wait(grace, "!window.beforeReload && document.querySelector('#transcript .line') !== null", what="her page again")
        speakers(grace)
        seen = grace.js(nothing_of_it)
        check(seen == none, f"still nothing of the voice library ({seen})")
        head = grace.text("#tab-speakers .voice[data-voice='1000'] .voice-head")
        check(head.startswith(HEDY), f"the name Ada gave ({head!r})")
        shot(grace, "editor-after.png")
        check(not grace.problems, f"Grace's pages' script raised nothing ({grace.problems})")

        print("7. Ada's Settings: listening to what is kept of Hedy, and keeping another meeting's too or instead", flush=True)
        meeting(code, space, "d4d4d4d4d4d4", "Planning", [(40, LOW), (5, HIGH)], wide=True, at=T0 + 3 * 86_400_000)
        meeting(code, space, "e5e5e5e5e5e5", "Review", [(35, LOW), (5, HIGH)], wide=True, at=T0 + 4 * 86_400_000)
        for sid in ("d4d4d4d4d4d4", "e5e5e5e5e5e5"):
            named = ask(ADA, "GET", f"/ui/api/sessions/{sid}")["who"]["voices"]["1000"]
            check((named["name"], named["source"]) == (HEDY, "voiceprint"), f"in {sid}, the voice library recognized her ({named['name']!r}, {named['source']!r})")
        her = hedy()
        standup = next(x for x in her["prints"] if x["session"] == "a1a1a1a1a1a1")
        ada.js("window.beforeReload = true; location.reload()")
        wait(ada, "!window.beforeReload && document.querySelector('#who details.person') !== null", what="Settings again")
        ada.js("window.confirm = () => true")
        row = f"#who details.person[data-person='{her['id']}']"
        # The other meetings come a moment after her line opens (here, 0.8 s later): nothing
        # under them moves as they come, where a pointer may be about to click.
        ada.js("window.__fetch = window.fetch; window.fetch = (u, o) => String(u).includes('/meetings')"
               " ? new Promise((r) => setTimeout(r, 800)).then(() => window.__fetch(u, o)) : window.__fetch(u, o)")
        ada.click(f"{row} summary")
        rename = f"document.querySelector({row + ' [data-rename]'!r}).getBoundingClientRect().top"
        before = ada.js(rename)
        wait(ada, f"!!document.querySelector({row + ' [data-show-others]'!r})", what="the other meetings her voice is named in, counted")
        after, line = ada.js(rename), ada.text(f"{row} .person-others")
        ada.js("window.fetch = window.__fetch")
        count = len(ask(ADA, "GET", f"/ui/api/people/{her['id']}/meetings")["meetings"])
        check(count >= 2 and abs(after - before) < 1 and line == f"{count} other meetings · Show them",
              f"the other meetings come as a line of their own, and nothing under it moves ({line!r}; Rename at {before} and {after})")
        ada.click(f"{row} [data-show-others]")
        wait(ada, f"document.querySelectorAll({row + ' [data-others] li'!r}).length >= 2", what="the other meetings her voice is named in")
        kept = ada.text(f"{row} .person-voice")
        plays = ada.js(f"document.querySelectorAll({row + ' .person-voice [data-play]'!r}).length")
        check(plays == len(her["prints"]) == 2 and kept.count("full sound, ") == 2 and kept.count(" dB signal to noise, pieces ") == 2,
              f"each of her voiceprints with its Play and how its sound was ({plays}, {kept!r})")
        others = ada.text(f"{row} .person-others")
        check("Planning (" in others and "Review (" in others and "40 s" in others and "35 s" in others and others.count("recognized") >= 2
              and others.count("keep this too") >= 2, f"the other meetings her voice is named in, recognized there ({others!r})")
        player = "document.querySelector('#voice-player')"
        playing = f"(() => {{ const p = {player}; return !p.paused && p.readyState >= 2 && p.currentTime > 0.3; }})()"
        heard = f"(() => {{ const p = {player}; return {{ src: p.currentSrc, duration: p.duration }}; }})()"
        button = f"{row} .person-voice [data-play*='/prints/{standup['id']}/clip']"
        ada.click(button)
        wait(ada, playing, what="Standup's speech playing")
        now = ada.js(heard)
        check(f"/prints/{standup['id']}/clip" in now["src"] and abs(now["duration"] - standup["clips"][0]["seconds"]) < 0.5,
              f"Standup's Play loads its speech and plays it, as long as it says ({now}, {standup['clips'][0]['seconds']} s)")
        time.sleep(1.2)
        on = ada.js(f"(() => {{ const b = document.querySelector({button!r}); return {{ on: b.classList.contains('on'), pressed: b.getAttribute('aria-pressed'), time: b.textContent }}; }})()")
        check(on["on"] and on["pressed"] == "true" and on["time"] not in ("0:00", "0:45"), f"its button shows it playing, and how far in ({on})")
        ada.js(f"document.querySelector({row + ' .person-voice'!r}).scrollIntoView({{block: 'start'}})")
        shot(ada, "settings-playing.png")
        # Pressed as a hand presses it, for longer than the player takes from one of its times
        # to the next (a quarter of a second), it is a click all the same: it pauses.
        slow_click(ada, button, 0.6)
        try:
            wait(ada, f"{player}.paused", timeout=5, what="paused")
            check(True, "pressed for 0.6 s as it plays, its button pauses it")
        except TimeoutError:
            check(False, "pressed for 0.6 s as it plays, its button pauses it")
            ada.click(button)
            wait(ada, f"{player}.paused", what="paused")
        planning = f"{row} .person-others [data-play*='/meetings/d4d4d4d4d4d4/']"
        ada.click(planning)
        wait(ada, playing, what="Planning's speech playing")
        now = ada.js(heard)
        check("/meetings/d4d4d4d4d4d4/voices/1000/sound" in now["src"] and abs(now["duration"] - 40.0) < 0.5, f"Planning's Play plays what keeping it would keep ({now})")
        ada.click(planning)
        ada.click(f"{row} [data-keep-too='d4d4d4d4d4d4']")
        wait(ada, f"document.querySelector({row + ' .person-voice'!r}).textContent.includes('Planning')", what="Planning kept")
        her = hedy()
        planned = next((x for x in her["prints"] if x["session"] == "d4d4d4d4d4d4"), None)
        check(planned is not None and planned["clips"] and planned["profile"] == standup["profile"] and len(her["prints"]) == 3,
              f"Planning kept too, with its speech, in the way she sounds in Standup ({[(x['session'], x['profile'], len(x['clips'])) for x in her['prints']]})")
        wait(ada, f"document.querySelector({row + ' [data-others] li'!r}) !== null && document.querySelector({row + ' [data-keep-too=d4d4d4d4d4d4]'!r}) === null",
             what="Planning out of the other meetings")
        # The way's Play: its voiceprints' speech one after another (the first run to its end).
        ada.js(f"window.played = []; {player}.addEventListener('playing', () => {{ const s = {player}.currentSrc; if (window.played[window.played.length - 1] !== s) window.played.push(s); }})")
        way = f"{row} .person-profiles li:first-child [data-play]"
        check(ada.js(f"document.querySelector({way!r}).dataset.play.split(' ').length") == 2, "the way she sounds in Standup has two to play")
        ada.click(way)
        wait(ada, playing, what="the way's speech playing")
        ada.js(f"{player}.currentTime = {player}.duration - 0.3")
        wait(ada, "window.played.length >= 2", timeout=15, what="the way's second voiceprint playing")
        played = ada.js("window.played")
        check(f"/prints/{standup['id']}/clip" in played[0] and f"/prints/{planned['id']}/clip" in played[1], f"Standup's, then Planning's ({played})")
        ada.click(way)
        wait(ada, f"{player}.paused", what="paused")
        # Review kept instead of Standup: Standup's goes, with its speech.
        ada.js(f"(() => {{ const s = document.querySelector({row + ' [data-keep-instead=e5e5e5e5e5e5]'!r}); s.value = {standup['id']!r};"
               " s.dispatchEvent(new Event('change', {bubbles: true})); })()")
        wait(ada, f"document.querySelector({row + ' .person-voice'!r}).textContent.includes('Review')", what="Review kept")
        her = hedy()
        check(sorted(x["session"] for x in her["prints"]) == ["c3c3c3c3c3c3", "d4d4d4d4d4d4", "e5e5e5e5e5e5"] and all(x["clips"] for x in her["prints"]),
              f"Review kept instead of Standup, each with its speech ({sorted(x['session'] for x in her['prints'])})")
        try:
            gone = urllib.request.urlopen(urllib.request.Request(base + standup["clips"][0]["url"], headers={"X-Forwarded-Access-Token": tokens[ADA["sub"]]}), timeout=30).status
        except urllib.error.HTTPError as e:
            gone = e.code
        check(gone == 404, f"Standup's speech is gone with it ({gone})")
        wait(ada, f"document.querySelector({row + ' [data-keep-too=a1a1a1a1a1a1]'!r}) !== null", what="Standup among the other meetings")
        ada.js(f"document.querySelector({row + ' .person-voice'!r}).scrollIntoView({{block: 'start'}})")
        shot(ada, "settings-kept-instead.png")
        if shots:
            ada.size(390, 844)
            ada.js(f"document.querySelector({row + ' .person-voice'!r}).scrollIntoView({{block: 'start'}})")
            shot(ada, "settings-kept-instead-narrow.png")
            ada.size(1280, 900)
        check(not ada.problems, f"Ada's pages' script raised nothing ({ada.problems})")
    except urllib.error.HTTPError as e:
        check(False, f"{e.code} from {e.url}: {e.read().decode(errors='replace')[:300]}")
    finally:
        chrome.close()
        server.should_exit = True
        app.close()
        shutil.rmtree(work, ignore_errors=True)
    print()
    print("Something came out wrong: " + "; ".join(failures) if failures else "All of it came out right.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
