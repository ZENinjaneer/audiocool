"""Uses the web UI of a server people sign in to in a real browser, and checks what each sees.

    .venv/bin/python tools/signin_check.py [--shots DIR] [--chrome PATH]

Needs PyJWT and cryptography (requirements.txt). Starts AudioCool Desktop on a spare port with
sign-in on (auth.py), stand-ins for the models, and a stand-in for the provider's keys and tokens
(tests/test_auth.py). Everything is in a temporary folder. In headless Chrome (muted), each
person's provider token is sent as oauth2-proxy would send it, and taking the token away stands
for the proxy's cookie having gone. All the people take turns on one browser profile, as on a
computer people share. The check goes through:

1. a user's Settings: who is signed in, in the menu of their account (their initials at the end
   of the top bar, opened and closed with the keyboard too) and at the top of Settings, with
   Sign out; Settings' sections, People not among them; the server's name and live model not
   theirs to change; no library folder, nor anything in the page saying which folder of the
   server anything is in; no summary model to download, no list of people, and
   nothing of whether the summary model is at work or how long it took; saving their own name
   with another section's Save, which goes to their own settings and not the server's; letting
   their agents in; the top bar at 821 to 907 px wide, on one row with their initials in it;
   Settings left before it has loaded, the page gone to keeping its address; the menu of their
   account drawn again while the keyboard is in it, which keeps the keyboard's place;
2. a user's Import page, without import by a path on the server or the backup folder, nor a
   folder of the server;
3. an admin's Settings: People among its sections, the people on the server, without anybody's
   pairing code, and until when
   each one's pairing code and agent token work, in words; the server's name theirs to change;
   the summary model's figures; a new pairing code for a person, and the person's agent token
   taken back;
4. what the browser keeps of a person: what is heard of a recording and the notices put away
   are kept under her own mark, and what an earlier page left under the plain names goes;
5. somebody else signing in on that browser while her page is open: the page is loaded again
   for him, shows nothing of hers (the menu of the account is his), and what she kept goes;
6. his Jobs: his own, and how many are ahead of one that waits (hers among them, unnamed);
7. his Settings: until when his pairing code and his agent token work, in words, and that
   signing in through the browser puts that off; the glossary among his own settings;
8. signing out, with Sign out in the menu of his account on his meeting's page (which has no
   folder of the server, nor one to copy): the page goes to
   the sign-out address the server gives, having taken what it kept (storage, the Cache API,
   IndexedDB), the theme apart; the Back button doesn't bring his page back;
9. a page left for another and brought back by Back, from the browser's back/forward cache or
   not, is loaded again;
10. a page left open when its person has been signed out elsewhere: it shows nothing of theirs,
    the menu of their account gone from the top bar too;
11. somebody who has left the users group: the browser is shown a page that says they aren't
    allowed in, with nothing of the app's on it and a way to sign out at the address the page's
    own Sign out goes to, which goes there; the admin's list says their pairing code and agent
    token stopped working when that sign-in was refused.

The people, their meetings and their sound are invented or generated here.

What the page reads is the server's own: ``signedIn.signOutUrl``, ``signedIn.codesLapseAt``
and ``signedIn.key`` (/ui/api/info and /ui/api/settings), ``ahead`` on a waiting job
(/ui/api/jobs) and ``glossary`` (/ui/api/settings). The server is given the sign-out address the
chart gives it (deploy/helm/audiocool), and only the proxy's sign-out page is a stand-in here.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

DESKTOP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DESKTOP))
sys.path.insert(0, str(DESKTOP / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from record_check import Chrome, free_port, make_wav  # noqa: E402

ADA = {"sub": "0f8fad5b-d9cb-469f-a165-70867728950e", "preferred_username": "ada", "name": "Ada Example"}
BOB = {"sub": "7c9e6679-7425-40de-944b-e07fc1f90ae7", "preferred_username": "bob", "name": "Bob Example"}
BOSS = {"sub": "16fd2706-8baf-433b-82eb-8c7fada847da", "preferred_username": "boss", "name": "Boss Example", "groups": ["/audiocool-admins"]}
LIMITATION = "A stand-in's limitation, for a notice to put away."
#: How many days the pairing codes and agent tokens work after a browser sign-in (the default).
LAPSE_DAYS = 30
#: Where the page's Sign out goes, as the chart sets it: the proxy's sign-out, which ends the
#: provider's session too (--backend-logout-url) and then sends the browser back to the page.
SIGNOUT_URL = "/oauth2/sign_out?rd=%2F"
#: The menu of a person's account (their initials at the end of the top bar, on every page), and
#: Sign out in it.
ACCOUNT, SIGN_OUT = "#account-btn", "#sign-out"


def person_mark(text: str) -> str:
    """What the page keeps a person's things under (static/app.js, personMark): two FNV-1a
    hashes of 32 bits each, over the text's code points."""
    a, b = 0x811C9DC5, 0x050C5D1F
    for ch in text:
        c = ord(ch)
        a = ((a ^ c) * 0x01000193) & 0xFFFFFFFF
        b = ((b ^ c) * 0x01000193) & 0xFFFFFFFF
    return f"{a:08x}{b:08x}"


class StandIns:
    """Wraps the server: stands in for oauth2-proxy's sign-out page (``/oauth2/sign_out``, where
    the proxy takes its cookie, ends the provider's session and sends the browser on to ``rd``),
    and for a page somewhere else, to leave a page for and come back from."""

    def __init__(self, inner):
        self.inner = inner
        self.signed_out: list[str] = []  # the sign-out addresses the browser came to

    async def __call__(self, scope, receive, send):
        path = scope.get("path")
        if scope["type"] != "http" or path not in ("/oauth2/sign_out", "/elsewhere"):
            return await self.inner(scope, receive, send)
        if path == "/oauth2/sign_out":
            self.signed_out.append(path + ("?" + scope["query_string"].decode() if scope["query_string"] else ""))
            page = b"<!doctype html><title>Signed out</title><p id='standin-signed-out'>Signed out (the stand-in for the proxy's page).</p>"
        else:
            page = b"<!doctype html><title>Elsewhere</title><p id='standin-elsewhere'>Somewhere else.</p>"
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/html; charset=utf-8"), (b"content-length", str(len(page)).encode())]})
        await send({"type": "http.response.body", "body": page})


def stereo_pcm(seconds: float, rate: int = 16_000) -> bytes:
    """Two channels of 16-bit PCM, interleaved: a tone on each, the microphone's and the meeting's."""
    t = np.arange(int(seconds * rate)) / rate
    both = np.stack([0.3 * np.sin(2 * np.pi * 440 * t), 0.3 * np.sin(2 * np.pi * 660 * t)], axis=1)
    return (both * 32767).astype("<i2").tobytes()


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

    import uvicorn
    from test_auth import ISSUER, Provider, settings, token
    from test_summaries import make_ready

    from audiocool_desktop import auth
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

    class Held(FakeEngine):
        """The stand-in speech model, which waits while the check holds it (``hold``, 30 s at
        most): a job of one person's runs while another's waits."""

        hold: threading.Event | None = None

        def transcribe_file(self, path, progress=lambda f, phase=None: None, cancelled=lambda: False):
            if self.hold is not None:
                self.hold.wait(30)
            return super().transcribe_file(path, progress, cancelled)

    work = Path(tempfile.mkdtemp(prefix="audiocool-signin-check-"))
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    config = Config(work / "home", library=work / "library")
    engine = Held("fake-best", "Fake best")
    # Its own summaries folder, never desktop/.cache, where a real summary model may be. Its files
    # are stand-ins (an empty file of the model's size), so that Settings says the model is ready.
    summaries = Summaries(work / "summaries")
    make_ready(summaries)
    app = App(config, Registry([ModelSpec("fake-best", "Fake best", "A stand-in", "cuda", lambda dev: engine, limitations=(LIMITATION,))], cuda=False),
              live=FakeLive(), summaries=summaries, start_worker=False)
    provider = Provider()
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    api = create_app(app, port=port, verifier=verifier, signout=SIGNOUT_URL, tokens_lapse_days=LAPSE_DAYS)
    spaces = Spaces.of_app(app)
    app.jobs.start()
    stand = StandIns(api)
    server = uvicorn.Server(uvicorn.Config(stand, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    make_wav(work / "mic.wav", 1.0)
    chrome = Chrome(work / "mic.wav", work / "profile", binary)
    shot = (lambda tab, name: tab.shot(shots / name)) if shots else (lambda tab, name: None)
    # Each person's token, as the proxy would pass it on: good for this check's whole run.
    tokens = {who["sub"]: token(exp=int(time.time()) + 3 * 3600, **who) for who in (ADA, BOB, BOSS)}

    def ask(who: dict, method: str, path: str, body: dict | None = None, data: bytes | None = None):
        """The server's answer to a request of ``who``'s, as the page would make it (JSON)."""
        request = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else data,
                                         headers={"X-Forwarded-Access-Token": tokens[who["sub"]], "X-AudioCool": "1",
                                                  **({"Content-Type": "application/json"} if body is not None else {})})
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read() or b"null")

    def record(who: dict, title: str) -> tuple[str, str]:
        """A meeting of ``who``'s, recorded as the Record page records one (two channels, the
        microphone and the meeting's sound), ended: its session and recording ids."""
        stream = ask(who, "POST", "/ui/api/streams", {"format": "pcm_s16le", "sampleRate": 16_000, "channels": 2, "source": "signin_check",
                                                       "title": title, "channelRoles": ["recorder", "meeting"]})
        ask(who, "PATCH", f"/ui/api/streams/{stream['id']}?offset=0", data=stereo_pcm(2.0))
        ask(who, "POST", f"/ui/api/streams/{stream['id']}/end")
        return stream["sessionId"], stream["recordingId"]

    tabs: dict[str, str] = {}  # tab -> its target id, to close it

    def wait(tab, expression: str, timeout: float = 20.0, what: str | None = None):
        """Tab.wait, through a page being loaded again (which the browser may be in the middle
        of when asked), and saying what the page shows if it doesn't come to pass."""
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
            shown = " ".join((tab.js("location.href + ' | ' + (document.body ? document.body.innerText : '')") or "").split())[:400]
        except RuntimeError:
            shown = "(nothing to read)"
        raise TimeoutError(f"waited {timeout:.0f} s for {what or expression}; page problems: {tab.problems}; the page shows: {shown}")

    def signed_in_as(who: dict, at: str = "#/settings", ready: str = "document.querySelector('#your-name') !== null"):
        """A tab whose every request carries ``who``'s token, as the proxy would add it."""
        tab, target = chrome.new_tab("about:blank")
        tabs[id(tab)] = target
        tab.call("Network.enable")
        tab.call("Network.setExtraHTTPHeaders", headers={"X-Forwarded-Access-Token": tokens[who["sub"]]})
        tab.call("Page.navigate", url=f"{base}/{at}")
        wait(tab, ready, what=f"the page at {at}")
        tab.js("window.confirm = () => true")
        return tab

    def close(tab) -> None:
        chrome.close_tab(tabs.pop(id(tab)))

    def kept(tab) -> dict:
        """What this site keeps in the browser's localStorage."""
        return json.loads(tab.js("JSON.stringify(Object.fromEntries(Object.keys(localStorage).map((k) => [k, localStorage.getItem(k)])))"))

    def became(tab, expression: str, timeout: float) -> bool:
        """Whether ``expression`` comes true on the page within ``timeout`` seconds."""
        try:
            wait(tab, expression, timeout=timeout)
            return True
        except TimeoutError:
            return False

    def no_folder(tab, where: str) -> None:
        """That nothing in the page says where the server keeps anything (the check's folders)."""
        page = tab.js("document.documentElement.outerHTML") or ""
        check(str(work) not in page and str(work.resolve()) not in page, f"{where}: nothing says which folder of the server anything is in")

    def mark_of(who: dict) -> str:
        me = ask(who, "GET", "/ui/api/info")["signedIn"]
        return person_mark(me.get("key") or me["username"])

    try:
        # Each person's meeting, recorded and transcribed (without a summary: the model is a stand-in).
        for who in (ADA, BOB):
            ask(who, "PUT", "/ui/api/settings", {"autoRecap": False})
        ada_sid, ada_rid = record(ADA, "Ada's planning call")
        assert app.jobs.wait_idle(60), "her meeting's jobs didn't finish"
        # What a reply of the summary model's leaves for its status (Settings), as after somebody's summary.
        summaries.last_seconds = 12.5

        print("1. A user's Settings", flush=True)
        ada = signed_in_as(ADA)
        wait(ada, "document.querySelector('#agents h2') !== null", what="the agents' section")
        who = ada.text("#signed-in")
        check(who.startswith("AE Ada Example ada · You are in no team yet") and who.endswith("Sign out") and "Admin" not in who,
              f"who is signed in, at the top of Settings, and Sign out ({who!r})")
        label = ada.js(f"document.querySelector({ACCOUNT!r}).getAttribute('aria-label')")
        check(label == "Your account: Ada Example (ada)" and ada.text(ACCOUNT) == "AE" and not ada.js("document.querySelector('#account-box').hidden"),
              f"and at the end of the top bar, her initials ({label!r})")
        ada.click(ACCOUNT)
        wait(ada, "!document.querySelector('#account-pop').hidden", what="the menu of her account")
        menu = ada.text("#account-pop")
        check(menu == "AE Ada Example ada Teams You are in no team yet Settings Sign out" and ada.js(f"document.querySelector({ACCOUNT!r}).getAttribute('aria-expanded')") == "true",
              f"which opens on who she is, her teams, Settings and Sign out ({menu!r})")
        shot(ada, "user-account-menu.png")
        key_event = "(k) => document.dispatchEvent(new KeyboardEvent('keydown', {key: k, bubbles: true}))"
        ada.js(f"({key_event})('Escape')")
        check(ada.js("document.querySelector('#account-pop').hidden") is True, "Escape closes it")
        ada.js(f"document.querySelector({ACCOUNT!r}).focus()")
        ada.call("Input.dispatchKeyEvent", type="keyDown", key="ArrowDown", code="ArrowDown", windowsVirtualKeyCode=40)
        ada.call("Input.dispatchKeyEvent", type="keyUp", key="ArrowDown", code="ArrowDown", windowsVirtualKeyCode=40)
        first = ada.js("!document.querySelector('#account-pop').hidden && document.activeElement.id")
        ada.call("Input.dispatchKeyEvent", type="keyDown", key="End", code="End", windowsVirtualKeyCode=35)
        last = ada.js("document.activeElement.id")
        ada.call("Input.dispatchKeyEvent", type="keyDown", key="Escape", code="Escape", windowsVirtualKeyCode=27)
        back = ada.js("document.querySelector('#account-pop').hidden && document.activeElement.id")
        check((first, last, back) == ("account-teams", "sign-out", "account-btn"), f"and the keyboard goes into it, through it and back out of it ({first!r}, {last!r}, {back!r})")
        sections = ada.js("[...document.querySelectorAll('#settings-nav a')].map((a) => a.textContent + ' ' + a.getAttribute('href'))")
        check(sections == ["You #/settings", "Transcription #/settings/transcription", "Voices #/settings/voices", "Summaries #/settings/summaries",
                           "Phone and agents #/settings/phone", "This server #/settings/about"], f"Settings' sections, each at an address of its own, People not hers ({sections})")
        check(ada.js("document.querySelector('#name').disabled") is True, "the server's name is not hers to change")
        check(ada.js("document.querySelector('#live-model').disabled") is True, "nor the live text's model")
        check(ada.js("document.querySelector('#library') === null") is True, "no library folder")
        no_folder(ada, "her Settings")
        check(ada.js("document.querySelector('#accounts')") is None, "no list of the people on the server")
        wait(ada, "document.querySelector('#summaries .badge.ok') !== null", what="the summaries' section")
        check(ada.js("document.querySelector('#sum-download')") is None, "no summary model to download")
        summary_row = ada.text("#summaries .row")
        check("ready" in summary_row and "12.5" not in summary_row and "last reply" not in summary_row and "running" not in summary_row,
              f"that the summary model is ready, and nothing of how long its last reply took or whether it is at work ({summary_row!r})")
        shot(ada, "user-settings.png")
        # Her name typed under You and saved with the Save of another section: a Save sends what
        # changed in every section, so that nothing left in one not shown is lost.
        ada.js("document.querySelector('#your-name').value = 'Ada'")
        ada.js("location.hash = '#/settings/transcription'")
        wait(ada, "!document.querySelector('.settings-section[data-section=\"transcription\"]').hidden", what="Transcription")
        ada.js("document.querySelector('#transcription-form').requestSubmit()")
        wait(ada, "document.querySelector('#you-saved').textContent === 'Saved'", what="saved")
        toasts = ada.js("[...document.querySelectorAll('#toasts .toast')].map((t) => t.textContent).join(' | ')")
        key = space_key(ISSUER, ADA["sub"])
        check(spaces.get(key).config.your_name == "Ada" and not config.your_name and "Settings saved: You" in toasts,
              f"her name, typed under You and saved with Transcription's Save, went to her own settings, not the server's ({toasts!r})")
        ada.js("location.hash = '#/settings/phone'")
        wait(ada, "!document.querySelector('.settings-section[data-section=\"phone\"]').hidden", what="Phone and agents")
        ada.click("#agent-on")
        wait(ada, "document.querySelector('#agent-new') !== null", what="agents let in")
        check(spaces.get(key).config.agent_token is not None, "her agents are let in")
        # The top bar between the narrow one and a wide one: all of it on one row, her initials in
        # the window, and nothing to scroll sideways.
        fitting = []
        for width in (821, 860, 907):
            ada.size(width, 900)
            time.sleep(0.3)
            fitting.append(ada.js("(() => { const tops = [...document.querySelector('.topbar-inner').children].filter((c) => !c.hidden && c.getBoundingClientRect().width)"
                                  ".map((c) => c.getBoundingClientRect().top); return document.documentElement.scrollWidth <= innerWidth"
                                  " && document.querySelector('#account-box').getBoundingClientRect().right <= innerWidth && Math.max(...tops) - Math.min(...tops) < 10; })()"))
        ada.call("Emulation.clearDeviceMetricsOverride")
        check(fitting == [True, True, True], f"the top bar fits the window at 821, 860 and 907 px, her initials in it ({fitting})")
        # Settings left before it has loaded: the page gone to keeps its address, and is what is shown.
        ada.js("window.__fetch = window.fetch; window.fetch = async (u, o) => { if (String(u).endsWith('/ui/api/settings') && !(o && o.method && o.method !== 'GET'))"
               " await new Promise((ok) => setTimeout(ok, 1500)); return window.__fetch(u, o); }")
        ada.js("location.hash = '#/library'")
        wait(ada, "(document.querySelector('#view h1') || {}).textContent === 'Library'", what="the library")
        ada.js("location.hash = '#/settings'")
        time.sleep(0.3)
        ada.js("location.hash = '#/library'")
        time.sleep(2.5)
        state = ada.js("`${location.hash} ${!!document.querySelector('#settings-page')} ${(document.querySelector('#view h1') || {}).textContent}`")
        check(state == "#/library false Library", f"Settings left before it has loaded: the library keeps its address ({state!r})")
        # The menu of her account drawn again while the keyboard is in it (/info says she is in a
        # team now, as when an owner puts her on one): the keyboard stays where it was.
        ada.js("window.fetch = async (u, o) => { const r = await window.__fetch(u, o); if (!String(u).endsWith('/ui/api/info') || !window.__team) return r;"
               " const j = await r.clone().json(); if (j.signedIn) j.signedIn.groups = [...(j.signedIn.groups || []), {path: '/audiocool-teams/research', name: 'research', team: true, owner: false}];"
               " return new Response(JSON.stringify(j), {status: r.status, headers: r.headers}); }")
        ada.js(f"document.querySelector({ACCOUNT!r}).focus()")
        for _ in range(2):
            ada.call("Input.dispatchKeyEvent", type="keyDown", key="ArrowDown", code="ArrowDown", windowsVirtualKeyCode=40)
            ada.call("Input.dispatchKeyEvent", type="keyUp", key="ArrowDown", code="ArrowDown", windowsVirtualKeyCode=40)
        before = ada.js("document.activeElement.id")
        ada.js("window.__team = true")
        redrawn = became(ada, "(document.querySelector('#account-teams') || {textContent: ''}).textContent.includes('in research')", 12)
        after = ada.js("!document.querySelector('#account-pop').hidden && document.activeElement.id")
        ada.call("Input.dispatchKeyEvent", type="keyDown", key="Escape", code="Escape", windowsVirtualKeyCode=27)
        back = ada.js("document.querySelector('#account-pop').hidden && document.activeElement.id")
        ada.js("window.fetch = window.__fetch; window.__team = false")
        check(redrawn and (before, after, back) == ("account-settings", "account-settings", "account-btn"),
              f"the menu of her account, drawn again with a new team while the keyboard is in it, keeps its place ({before!r}, {after!r}, {back!r})")

        print("2. A user's Import page", flush=True)
        ada.call("Page.navigate", url=f"{base}/#/import")
        wait(ada, "location.hash === '#/import' && document.querySelector('.page-head h1') !== null", what="the Import page")
        hidden = ada.js("[...document.querySelectorAll('section[hidden]')].length")
        check(hidden == 2, f"no import by a path on the server, nor the backup folder ({hidden} hidden)")
        no_folder(ada, "her Import page")
        shot(ada, "user-import.png")

        print("3. An admin's Settings", flush=True)
        boss = signed_in_as(BOSS, "#/settings/people", "document.querySelector('#accounts') !== null")
        wait(boss, "document.querySelector('#accounts [data-pairing]') !== null", what="the people on the server")
        on = boss.js("[...document.querySelectorAll('#settings-nav a')].map((a) => a.dataset.section + (a.getAttribute('aria-current') ? ' (shown)' : ''))")
        check(on == ["you", "transcription", "voices", "summaries", "phone", "people (shown)", "about"], f"People is among the admin's sections, and shown at its address ({on})")
        check("Admin" in boss.text("#signed-in") and "Admin" in boss.text("#account-pop"), "and both of where it says who is signed in say he is an admin")
        listed = boss.text("#accounts")
        check("Ada Example" in listed and "Boss Example" in listed, "the people on the server")
        check(spaces.get(key).config.token not in listed, "without anybody's pairing code")
        codes = boss.text(f"#accounts [data-codes='{key}']")
        check(codes.startswith("Their pairing code and agent token work until") and "sign-in through the browser puts that off" in codes,
              f"until when her pairing code and agent token work, in words ({codes!r})")
        check(boss.js("document.querySelector('#name').disabled") is False, "the server's name is the admin's to change")
        wait(boss, "document.querySelector('#summaries .badge.ok') !== null", what="the summaries' section")
        check("last reply took 12.5 s" in boss.text("#summaries .row"), "the summary model's figures are the admin's to see")
        shot(boss, "admin-settings.png")
        before = spaces.get(key).config.token
        boss.click(f"#accounts [data-pairing='{key}']")
        deadline = time.time() + 5
        while spaces.get(key).config.token == before and time.time() < deadline:
            time.sleep(0.1)
        check(spaces.get(key).config.token != before, "a new pairing code for her")
        wait(boss, f"document.querySelector(\"#accounts [data-agents='{key}']\") !== null", what="the list again")
        boss.click(f"#accounts [data-agents='{key}']")
        wait(boss, f"document.querySelector(\"#accounts [data-agents='{key}']\") === null", what="her agent token taken back")
        check(spaces.get(key).config.agent_token is None, "her agent token taken back")
        shot(boss, "admin-after.png")
        close(boss)

        print("4. What the browser keeps of her", flush=True)
        ada_mark = mark_of(ADA)
        # As a page from before people signed in here would have left them, under the plain names.
        ada.js("localStorage.setItem('ac-hear-by', JSON.stringify({'a1b2c3d4e5f6/r1': 'mic'})); localStorage.setItem('ac-notices', JSON.stringify(['lost:a1b2c3d4e5f6:r1'])); localStorage.setItem('ac-theme', 'dark')")
        ada.js(f"location.hash = '#/session/{ada_sid}'")
        wait(ada, f"location.hash === '#/session/{ada_sid}'", what="her meeting's address")
        ada.call("Page.reload")  # (the page opened again, with them there)
        wait(ada, "document.querySelector('#hear') !== null && document.querySelector('#notices .notice-x') !== null", what="her meeting's page, with what to hear and a notice")
        ada.js("(() => { const s = document.querySelector('#hear'); s.value = 'mic'; s.dispatchEvent(new Event('change', {bubbles: true})); })()")
        notices = ada.js("[...document.querySelectorAll('#notices .notice')].map((n) => n.dataset.notice)")
        for _ in notices:
            ada.click("#notices .notice .notice-x")
        wait(ada, "document.querySelectorAll('#notices .notice').length === 0", what="the notices put away")
        now = kept(ada)
        check("ac-hear-by" not in now and "ac-notices" not in now, f"what was kept under the plain names is gone ({sorted(now)})")
        hers = json.loads(now.get(f"ac-hear-by@{ada_mark}") or "{}")
        check(hers.get(f"{ada_sid}/{ada_rid}") == "mic" and len(hers) == 1, f"what she hears of her recording is kept under her own mark ({hers})")
        put = json.loads(now.get(f"ac-notices@{ada_mark}") or "[]")
        check("limits:fake-best" in put and sorted(put) == sorted(notices), f"and so are the notices she put away ({put})")
        ada.js("window.leftOpen = true")
        ada.call("Page.reload")
        wait(ada, "!window.leftOpen && document.querySelector('#hear') !== null && document.querySelector('#notices') !== null", what="her meeting's page again")
        time.sleep(0.5)  # (its notices are drawn once its transcript is)
        check(ada.js("document.querySelector('#hear').value") == "mic" and ada.js("document.querySelectorAll('#notices .notice').length") == 0,
              "her page has them again when it is opened again")
        shot(ada, "kept-for-her.png")

        print("5. Somebody else signs in on this browser while her page is open", flush=True)
        ada.js("window.leftOpen = true")
        ada.call("Network.setExtraHTTPHeaders", headers={"X-Forwarded-Access-Token": tokens[BOB["sub"]]})
        check(became(ada, "!window.leftOpen && document.querySelector('.card.empty h2') !== null", 20), "the page is loaded again, for him")
        shown = ada.text("#view")
        check("Session not found" in shown and "planning call" not in shown, f"it shows nothing of hers: her meeting isn't his ({shown[:80]!r})")
        his = f"Your account: {BOB['name']} ({BOB['preferred_username']})"
        check(became(ada, f"document.querySelector({ACCOUNT!r}).getAttribute('aria-label') === {his!r}", 10)
              and ada.text(ACCOUNT) == "BE" and ADA["name"] not in ada.text("#account-pop") and BOB["name"] in ada.text("#account-pop"),
              f"the menu of the account at the end of the bar is his ({ada.text(ACCOUNT)!r}, {ada.text('#account-pop')[:40]!r})")
        gone = became(ada, f"!Object.keys(localStorage).some((k) => k.endsWith('@{ada_mark}'))", 10)
        now = kept(ada)
        check(gone and "ac-theme" in now, f"what she kept is gone from the browser, the theme apart ({sorted(now)})")
        close(ada)
        bob = signed_in_as(BOB, "#/library", "document.querySelector('.page-head h1') !== null")
        check(ada_sid not in json.dumps(kept(bob)) and "planning call" not in bob.text("#view"), "in a tab of his own, nothing of hers either")

        print("6. His Jobs", flush=True)
        engine.hold = threading.Event()
        ask(ADA, "POST", f"/ui/api/sessions/{ada_sid}/transcribe", {"model": "fake-best", "recordingIds": None})
        deadline = time.time() + 10
        while not any(j["status"] == "running" for j in app.jobs.all()) and time.time() < deadline:
            time.sleep(0.05)
        bob_sid, bob_rid = record(BOB, "Bob's design review")
        bob.call("Page.navigate", url=f"{base}/#/jobs")
        wait(bob, "document.querySelector('.job-group') !== null", what="his jobs")
        listed = ask(BOB, "GET", "/ui/api/jobs")["jobs"]
        waiting = [j.get("ahead") for j in listed if j["status"] == "queued"]
        ahead = min(waiting) if waiting and all(isinstance(n, int) for n in waiting) else None
        check({j["sessionId"] for j in listed} == {bob_sid}, "his jobs are his own")
        badge = bob.text(".job-group .group-row > div")
        check(isinstance(ahead, int) and ahead >= 1 and f"{ahead} ahead" in badge, f"his waiting job says how many are ahead of it, hers among them ({badge!r}, ahead {ahead})")
        shown = bob.text("#view")
        check("planning call" not in shown and "Ada" not in shown, "without saying whose")
        check("your own jobs" in bob.text(".page-head .sub"), "the page says the jobs are his own")
        shot(bob, "his-jobs.png")
        engine.hold.set()
        engine.hold = None
        assert app.jobs.wait_idle(60), "the jobs didn't finish"
        wait(bob, "document.querySelector('.job-group .badge.ok') !== null", what="his job done")

        print("7. His Settings: when his codes lapse, and his glossary", flush=True)
        bob.call("Page.navigate", url=f"{base}/#/settings/phone")
        wait(bob, "document.querySelector('#agents h2') !== null && document.querySelector('#your-name') !== null", what="his Settings")
        wait(bob, "!document.querySelector('.settings-section[data-section=\"phone\"]').hidden", what="Phone and agents")
        bob.click("#agent-on")
        became(bob, "document.querySelector('#agent-lapse') !== null && document.querySelector('#phone-lapse') !== null", 10)
        phone, agents = bob.text("#phone-lapse"), bob.text("#agent-lapse")
        check(phone.startswith("Your pairing code works until") and "sign in here through the browser" in phone, f"until when his pairing code works, and what puts it off ({phone!r})")
        check(agents.startswith("The token works until") and "sign in here through the browser" in agents, f"and his agent token ({agents!r})")
        until = ask(BOB, "GET", "/ui/api/settings")["signedIn"]["codesLapseAt"]
        days = -(-(until / 1000 - datetime.now(timezone.utc).timestamp()) // 86400)
        check(f"{int(days)} days from now" in phone, f"in days from now ({int(days)})")
        check("Pair page" in bob.text("#phone") and "Let no agent in" in bob.text("#agents"), "and how to stop either sooner")
        check(became(bob, "document.querySelector('#glossary') !== null", 5) and bob.js("document.querySelector('#glossary').closest('section') === document.querySelector('#your-name').closest('section')"),
              "the glossary is with his own settings")
        check("nobody else on this server sees them" in (bob.js("document.querySelector('#glossary')?.closest('.field').textContent") or ""), "and says it is his alone")
        bob.js("location.hash = '#/settings'")
        wait(bob, "!document.querySelector('.settings-section[data-section=\"you\"]').hidden", what="You")
        given = (ask(BOB, "GET", "/ui/api/info")["signedIn"] or {}).get("signOutUrl")
        check(bob.js("document.querySelector('#settings-sign-out').dataset.href") == given, "Sign out at the top of Settings goes where the server says")
        if bob.js("document.querySelector('#glossary') !== null"):
            bob.js("document.querySelector('#glossary').value = 'Kestrel, Zephyr'")
            bob.js("document.querySelector('#you-form').requestSubmit()")
            wait(bob, "document.querySelector('#you-saved').textContent === 'Saved'", what="saved")
        check(ask(BOB, "GET", "/ui/api/settings").get("glossary") == "Kestrel, Zephyr", "his glossary is saved among his settings")
        check(ask(ADA, "GET", "/ui/api/settings").get("glossary") in (None, ""), "and isn't hers")
        bob.call("Page.navigate", url=f"{base}/#/pair")
        wait(bob, "document.querySelector('#code') !== null", what="the Pair page")
        check(bob.text("#pair-lapse").startswith("This code works until"), "the Pair page says until when too")
        shot(bob, "his-pair.png")

        print("8. He signs out", flush=True)
        bob.call("Page.navigate", url=f"{base}/#/session/{bob_sid}")
        wait(bob, "document.querySelector('#hear') !== null", what="his meeting's page")
        check(bob.js("document.querySelector('#copy-folder') === null") is True, "his meeting's page has no folder to copy")
        no_folder(bob, "his meeting's page")
        bob.js("(() => { const s = document.querySelector('#hear'); s.value = 'recorded'; s.dispatchEvent(new Event('change', {bubbles: true})); })()")
        bob_mark = mark_of(BOB)
        check(f"{bob_sid}/{bob_rid}" in (kept(bob).get(f"ac-hear-by@{bob_mark}") or ""), "what he hears of his recording is kept, under his mark")
        # What a page could keep elsewhere: none of it is the page's today, all of it must go.
        bob.js("sessionStorage.setItem('ac-check', '1')")
        bob.js("caches.open('ac-check').then((c) => c.put('/ac-check', new Response('x'))).then(() => true)")
        bob.js("new Promise((ok) => { const r = indexedDB.open('ac-check', 1); r.onsuccess = () => { r.result.close(); ok(true); }; r.onerror = () => ok(false); })")
        bob.click(ACCOUNT)
        wait(bob, f"!document.querySelector('#account-pop').hidden && document.querySelector({SIGN_OUT!r}) !== null", what="Sign out, in the menu of his account")
        expected = bob.js(f"document.querySelector({SIGN_OUT!r}).dataset.href")
        given = (ask(BOB, "GET", "/ui/api/info")["signedIn"] or {}).get("signOutUrl")
        check(expected == given, f"Sign out goes where the server says ({expected!r})")
        bob.js("addEventListener('pageshow', (e) => { if (e.persisted) window.name = 'brought back from the cache'; })")
        # A theme chosen, as the theme button keeps it (it is kept only once chosen), which signing
        # out leaves. (Set here: a click on the button would close the account menu.)
        bob.js("localStorage.setItem('ac-theme', 'light')")
        bob.click(SIGN_OUT)
        wait(bob, "document.querySelector('#standin-signed-out') !== null", what="the sign-out page")
        check(bob.js("location.pathname + location.search") == expected and stand.signed_out[-1:] == [expected], "the browser went to sign out there")
        # (Signed out: the proxy has no cookie of his to pass a token on for.)
        bob.call("Network.setExtraHTTPHeaders", headers={})
        left = kept(bob)
        check(list(left) == ["ac-theme"], f"nothing is left in localStorage but the theme ({sorted(left)})")
        check(bob.js("sessionStorage.length") == 0, "nor in sessionStorage")
        check(bob.js("caches.keys().then((k) => k.length)") == 0, "nor in the Cache API")
        check(bob.js("indexedDB.databases().then((d) => d.length)") == 0, "nor in IndexedDB")
        bob.js("history.back()")
        wait(bob, "location.pathname === '/'", what="the page before")
        time.sleep(1.5)
        shown = bob.js("document.body ? document.body.innerText : ''") or ""
        cached = bob.js("window.name") == "brought back from the cache"
        check("Bob" not in shown and "design review" not in shown and bob.js("document.querySelector('#hear, #transcript')") is None,
              f"the Back button doesn't bring his page back ({'brought back from the back/forward cache' if cached else 'loaded afresh: this time the browser had not kept it in its back/forward cache'}: {shown[:60]!r})")
        shot(bob, "after-back.png")
        close(bob)

        print("9. A page brought back from the back/forward cache", flush=True)
        ada = signed_in_as(ADA)
        ada.js("window.leftOpen = true; window.name = ''; addEventListener('pageshow', (e) => { if (e.persisted) window.name = 'brought back from the cache'; })")
        ada.call("Page.navigate", url=f"{base}/elsewhere")
        wait(ada, "document.querySelector('#standin-elsewhere') !== null", what="the page elsewhere")
        ada.js("history.back()")
        again = became(ada, "location.pathname === '/' && !window.leftOpen && document.querySelector('#your-name') !== null", 10)
        cached = ada.js("window.name") == "brought back from the cache"
        check(again, f"left for another page and brought back by Back, it is loaded again ({'brought back from the back/forward cache' if cached else 'this time the browser had not kept it there'})")
        # (And as the browser says it brings one back, whether or not it kept this one.)
        ada.js("window.leftOpen = true; dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))")
        check(became(ada, "!window.leftOpen && document.querySelector('#your-name') !== null", 10), "a page the browser says it brings back is loaded again, not shown as it was")

        print("10. A page left open when its person was signed out elsewhere", flush=True)
        ada.call("Page.navigate", url=f"{base}/#/session/{ada_sid}")
        wait(ada, "document.querySelector('#hear') !== null", what="her meeting's page")
        ada.call("Network.setExtraHTTPHeaders", headers={})
        check(became(ada, "document.querySelector('#signed-out') !== null", 20), "the page says she is signed out")
        shown = ada.text("#view")
        check("planning call" not in shown and ada.js("document.querySelector('#audio').getAttribute('src')") is None, f"it shows nothing of hers ({shown[:60]!r})")
        check(ada.js("document.querySelector('#account-box').hidden") is True and ada.text("#account-box") == ""
              and ada.js(f"document.querySelector({ACCOUNT!r}).getAttribute('aria-label')") is None,
              f"nor does the top bar: the menu of her account has gone with her ({ada.text('#account-box')[:40]!r})")
        shot(ada, "signed-out-elsewhere.png")
        close(ada)

        print("11. Somebody who has left the users group", flush=True)
        left = {**ADA, "groups": ["/other-team"]}
        tokens[ADA["sub"]] = token(exp=int(time.time()) + 3 * 3600, **left)  # what the provider gives her now
        ada, ada_target = chrome.new_tab("about:blank")
        tabs[id(ada)] = ada_target
        ada.call("Network.enable")
        ada.call("Network.setExtraHTTPHeaders", headers={"X-Forwarded-Access-Token": tokens[ADA["sub"]]})
        ada.call("Page.navigate", url=f"{base}/")
        wait(ada, "document.readyState === 'complete' && document.querySelector('a#sign-out') !== null", what="the refusal's page")
        shown = ada.text("body")
        out = ada.js("document.querySelector('a#sign-out').getAttribute('href')")
        bare = ada.js("document.scripts.length === 0 && document.images.length === 0 && !document.querySelector('link, iframe, #view')")
        check("isn't allowed to use this AudioCool" in shown and out == SIGNOUT_URL and bare,
              f"she is shown a page that says she isn't allowed in, with nothing of the app's, and a way to sign out ({out!r}, {shown[:70]!r})")
        shot(ada, "refused.png")
        ada.click("a#sign-out")
        check(became(ada, "document.querySelector('#standin-signed-out') !== null", 10) and stand.signed_out[-1] == SIGNOUT_URL,
              f"the way out goes to the sign-out address ({stand.signed_out[-1:]})")
        close(ada)
        boss = signed_in_as(BOSS, "#/settings/people", "document.querySelector('#accounts') !== null")
        wait(boss, f"document.querySelector(\"#accounts [data-codes='{key}']\") !== null", what="the people on the server")
        codes = boss.text(f"#accounts [data-codes='{key}']")
        check(codes.startswith("Their pairing code and agent token stopped working on") and "refused" in codes and "users group" in codes,
              f"the admin's list says her code and token stopped when her sign-in was refused ({codes!r})")
        shot(boss, "admin-refused.png")
        close(boss)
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
