"""Uses the pages for teams and sharing of a server people sign in to in a real browser, and
checks what each person sees and can do.

    flock /tmp/audiocool-browser-check.lock .venv/bin/python tools/sharing_check.py [--shots DIR] [--chrome PATH]

It records from the Record page (the browser's stand-in microphone), so run it with the browser
checks' lock held by it alone (``flock``, as above, not ``flock -s``); it takes no lock itself.
Needs PyJWT and cryptography (requirements.txt). Starts AudioCool Desktop twice on spare ports, each
with stand-ins for the models: once as the single-user app, and once with sign-in on (auth.py), with
a stand-in for the provider's keys and tokens (tests/test_auth.py), and with teams on (teams.py),
kept in tests/test_keycloak_teams.py's stand-in for Keycloak's admin API (FakeKeycloak, with the
permissions the chart gives the teams client). Everything else is the server's own: the teams'
routes and the login search, the groups the page is told, and the sharing. Everything is in a
temporary folder, and Chrome is headless and muted. Each person's provider token is sent as
oauth2-proxy would send it, made as they "sign in" with the groups the stand-in Keycloak has them in
then. The check goes through:

0. the single-user app: no Teams in the bar, nor anybody's account at its end, no second list in
   the Library, no "Who can see it" on the Record page, on a session's page no Share, nothing of
   whose it is, and every control to change it, and no Teams page or shared session's page at all;
1. Ada's Teams page: her team and its people; a person found by the login search and added; the
   server's refusal to let the last owner go, in its own words; somebody made an owner;
   somebody taken off; Enter in the search, which adds nobody from what an earlier search
   found and the one person found for what is typed, even before they have been found; a team
   made, and one whose name is taken refused;
2. her Settings and the menu of her account: the teams she is in, a link to the Teams page;
3. a recording on the Record page, with "Who can see it" (her team first, everybody with a login
   last) set to her team as viewers: what the stream is started with, the meeting in nobody's
   "Shared with you" while it records, the question again on the page it ends on, changed to
   editors, and the Record page back at only her;
4. her Share panel: who can see it, and Enter in the search, which adds nobody where more than
   one person is found or from what an earlier search found, and then Alan, as a viewer;
5. Grace, in the team, as an editor: the meeting under "Shared with you", with whose it is; its
   page, where she changes the title and a line's words, and can neither delete nor share it,
   nor transcribe it again, nor say who said a line (what goes by Ada's voice library is Ada's);
6. Alan, shared with as a viewer: its page, with nothing on it to change it;
7. Boss, an admin: the teams of the server; no admins group among whom he records for; Ada's
   meetings in his Settings (People), by date and length alone; one opened, with Share and Delete and
   nothing to change in it;
8. Ada's page of it again: who opened it as an admin, and when; her line's menu, which says who
   said a line;
9. Ada stops sharing it with the team: Grace's page, left open, says it isn't shared with her;
10. addresses under #/shared that name no meeting (".." in them, say): no page, and nothing
    asked for;
11. Ada's Library in select mode: two of hers ticked and shared with her team as editors, in one
    go, and what the bar says was done, the one not ticked as it was;
12. "Shared by you": hers that are shared, under her team and under each person, with what they
    can do, each opening its meeting;
13. Grace's "Shared with you" by the way each came (to her by name, through her team) and by who
    shared it, the address keeping the choice, a filter for each, and the title filter in it;
14. all of Ada's ticked at once, and no longer shared with her team: whom they are shared with,
    each with how many, and everybody else keeping them;
15. two moved into her team's library, one of them being recorded and refused, with why;
16. Alan, put on the team: its library, with who put the meeting there, and nothing to tick; its
    page at the team's address, which says what he may do (its title, and transcribing it again,
    but not who said a line, Share, Move or Delete);
17. Ada moves it back out, into her own Library, from its page: Alan's page, left open, says it
    isn't in the team's library any more;
18. one moved into the team from its own page, and back out from the team's list;
19. a recording straight into the team's library ("Where it goes"), never in her own;
20. an upload the same way (#/import?team=);
21. one deleted from the team's library, from its page, which then opens the team's list;
22. Boss, an admin not on the team: the team's library in his Settings (People), by date and
    length alone; its meeting opened as an admin, with Share and Move…, which Ada, on the team, is
    then shown;
23. a team suggested by the people named: three meetings from Ada's phone, two of them naming
    Grace and Alan (on her team) and one Grace alone; the two rows of her Library that say
    "Suggested: research", and the third that says nothing; a page of one of them, which says how
    many of the people named are on research, with Move to research and Not this one; Not this
    one on the other, which takes it away, and the server keeps it so;
24. moving from a suggestion: Move to research on a meeting's page, which opens it in the team's
    library, where nothing is suggested; and in her Library's select mode, Move to suggested
    teams with two ticked, one with a team suggested and one without: the bar says one was moved
    to research, and why the other wasn't.

The people, their meetings and their sound are invented or generated here.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import unquote

DESKTOP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DESKTOP))
sys.path.insert(0, str(DESKTOP / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from record_check import Chrome, free_port, make_wav  # noqa: E402
from signin_check import stereo_pcm  # noqa: E402

USERS, ADMINS = "/audiocool-users", "/audiocool-admins"
PARENT = "/audiocool-teams"
RESEARCH = f"{PARENT}/research"
ADA = {"sub": "2b1d7c43-61e4-4b7e-9a0e-5f0c3d7a9e11", "preferred_username": "ada", "name": "Ada Example"}
GRACE = {"sub": "8a4f5e2c-0d3b-4c6a-b1e9-7f2d6c5b4a32", "preferred_username": "grace", "name": "Grace Example"}
ALAN = {"sub": "c3e9a1f7-5b2d-4e8c-9d6a-1b7f0e4c2d53", "preferred_username": "alan", "name": "Alan Example"}
BOSS = {"sub": "e7d2b9c4-3a1f-4d5e-8c7b-6a0f9e2d1c74", "preferred_username": "boss", "name": "Boss Example"}
PEOPLE = (ADA, GRACE, ALAN, BOSS)
#: The cookie the proxy in front takes a token from where a request has none (as oauth2-proxy has its own).
COOKIE = "proxy_token"
#: Everybody with a login, as the pages name the users group.
EVERYONE = "Everyone with a login here"


async def body_of(receive) -> bytes:
    chunks = []
    while True:
        message = await receive()
        if message["type"] == "http.request":
            chunks.append(message.get("body", b""))
            if not message.get("more_body"):
                return b"".join(chunks)
        else:
            return b"".join(chunks)


def replay(body: bytes, receive):
    """A receive that gives ``body`` first, then whatever comes (a disconnect)."""
    given = False

    async def again():
        nonlocal given
        if not given:
            given = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()
    return again


class Proxy:
    """In front of the server, as oauth2-proxy is: a request that carries no token gets the one
    in its cookie (Chrome doesn't add a tab's extra headers to a worklet's own script,
    pcm-worklet.js, and the proxy would send the token with that too). And what each new stream
    is asked to be shared with and which team's library it is to go into are kept
    (``stream_sharing``, ``stream_team``), to see what the Record page sent, what each upload's
    address asked (``uploads``), and every request's method and path (``seen``), to see what a
    page asked for."""

    def __init__(self, inner):
        self.inner = inner
        self.stream_sharing: list = []
        self.stream_team: list = []
        self.uploads: list[str] = []
        self.seen: list[tuple[str, str]] = []

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            self.seen.append((scope["method"], scope["path"]))
            headers = dict(scope.get("headers") or [])
            if b"x-forwarded-access-token" not in headers:
                cookie = headers.get(b"cookie", b"").decode()
                held = next((c.split("=", 1)[1] for c in cookie.split("; ") if c.startswith(COOKIE + "=")), None)
                if held:
                    scope = dict(scope, headers=[*scope["headers"], (b"x-forwarded-access-token", held.encode())])
            if scope["path"] == "/ui/api/streams" and scope["method"] == "POST":
                body = await body_of(receive)
                try:
                    asked = json.loads(body or b"{}")
                except ValueError:
                    asked = None
                self.stream_sharing.append(asked.get("sharing") if isinstance(asked, dict) else None)
                self.stream_team.append(asked.get("team") if isinstance(asked, dict) else None)
                receive = replay(body, receive)
            if scope["path"].startswith("/ui/api/import/") and scope["method"] == "POST":
                self.uploads.append(scope.get("query_string", b"").decode())
        await self.inner(scope, receive, send)


# -- the check ----------------------------------------------------------------------------------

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
    from test_keycloak_teams import SECRET, FakeKeycloak

    from audiocool_desktop import auth, teams
    from audiocool_desktop.app import App
    from audiocool_desktop.config import Config
    from audiocool_desktop.engines import ModelSpec, Registry
    from audiocool_desktop.engines.fake import FakeEngine, FakeLive
    from audiocool_desktop.server import create_app
    from audiocool_desktop.spaces import space_key
    from audiocool_desktop.summaries import Summaries

    failures: list[str] = []

    def check(ok: bool, what: str) -> None:
        print(("  ok   " if ok else "  FAIL ") + what, flush=True)
        if not ok:
            failures.append(what)

    work = Path(tempfile.mkdtemp(prefix="audiocool-sharing-check-"))

    def server_of(name: str, verifier=None, wrap=None, teams_kept=None):
        """An App and its server on a spare port, with the stand-in models; its own summaries
        folder (never desktop/.cache), and no summary model."""
        engine = FakeEngine("fake-best", "Fake best")
        app = App(Config(work / name / "home", library=work / name / "library"),
                  Registry([ModelSpec("fake-best", "Fake best", "A stand-in", "cuda", lambda dev: engine)], cuda=False),
                  live=FakeLive(), summaries=Summaries(work / name / "summaries"), start_worker=False)
        port = free_port()
        api = create_app(app, port=port, verifier=verifier, teams=teams_kept)
        app.jobs.start()
        served = wrap(api) if wrap else api
        server = uvicorn.Server(uvicorn.Config(served, host="127.0.0.1", port=port, log_level="error"))
        threading.Thread(target=server.run, daemon=True).start()
        while not server.started:
            time.sleep(0.05)
        return app, server, f"http://127.0.0.1:{port}", served

    provider = Provider()
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    # The teams' Keycloak: the stand-in's groups, with this check's people in place of its own
    # (their ids the subjects of their tokens). Ada owns the team research, and Grace is on it.
    kc = FakeKeycloak()
    kc.users.clear()
    kc.member.clear()
    research = kc.add_group("research", kc.parent)
    research_owners = kc.add_group("owners", research)
    for who, groups in ((ADA, [kc.users_group, research, research_owners]), (GRACE, [kc.users_group, research]),
                        (ALAN, [kc.users_group]), (BOSS, [kc.users_group, kc.admins_group])):
        first, last = who["name"].split(" ", 1)
        kc.add_user(who["preferred_username"], groups, first, last, uid=who["sub"])
    calls = threading.Lock()  # (the server asks from several threads; the stand-in keeps plain dicts)

    def keycloak(*args):
        with calls:
            return kc.send(*args)
    secret = work / "teams-client-secret"
    secret.write_text(SECRET + "\n")
    kept = teams.Settings(keycloak="https://sso.example.com", realm="example", client_id="audiocool-teams",
                          client_secret_file=secret, users_group=USERS, admins_group=ADMINS)
    team_routes = teams.Teams(kept, teams.Keycloak(kept, send=keycloak))
    tokens: dict[str, str] = {}

    def sign_in(who: dict) -> str:
        """A new token of ``who``'s, naming the groups Keycloak has them in now, as a sign-in's does."""
        with calls:
            groups = kc.paths_of(who["sub"])
        tokens[who["sub"]] = token(exp=int(time.time()) + 3 * 3600, groups=groups, **who)
        return tokens[who["sub"]]
    for who in PEOPLE:
        sign_in(who)
    key_of = lambda sub: space_key(ISSUER, sub)  # noqa: E731
    solo_app, solo_server, solo, _ = server_of("solo")
    app, server, base, proxy = server_of("signed-in", verifier, Proxy, teams_kept=team_routes)
    make_wav(work / "mic.wav", 30)
    chrome = Chrome(work / "mic.wav", work / "profile", binary)
    def shot(tab, name: str) -> None:
        if shots:
            tab.js("document.querySelectorAll('.toast').forEach((t) => t.remove())")  # (what was said along the way)
            tab.shot(shots / name)
    tabs: dict[int, str] = {}

    def ask(who: dict | None, method: str, path: str, body: dict | None = None, data: bytes | None = None, at: str | None = None):
        """The server's answer to a request (of ``who``'s, signed in), as the page would make it (JSON)."""
        headers = {"X-AudioCool": "1", **({"Content-Type": "application/json"} if body is not None else {})}
        if who is not None:
            headers["X-Forwarded-Access-Token"] = tokens[who["sub"]]
        request = urllib.request.Request((at or base) + path, method=method, data=json.dumps(body).encode() if body is not None else data, headers=headers)
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read() or b"null")

    def status(who: dict, path: str) -> int:
        try:
            ask(who, "GET", path)
            return 200
        except urllib.error.HTTPError as e:
            return e.code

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
            shown = " ".join((tab.js("location.href + ' | ' + (document.body ? document.body.innerText : '')") or "").split())[:500]
        except RuntimeError:
            shown = "(nothing to read)"
        raise TimeoutError(f"waited {timeout:.0f} s for {what or expression}; page problems: {tab.problems}; the page shows: {shown}")

    def became(tab, expression: str, timeout: float) -> bool:
        try:
            wait(tab, expression, timeout=timeout)
            return True
        except TimeoutError:
            return False

    def open_tab(at: str, ready: str, who: dict | None = None, where: str | None = None):
        """A tab at ``at``; signed in as ``who`` (their token on every request, as the proxy adds it)."""
        tab, target = chrome.new_tab("about:blank")
        tabs[id(tab)] = target
        tab.size(1280, 860)
        tab.call("Network.enable")
        if who is not None:
            tab.call("Network.setExtraHTTPHeaders", headers={"X-Forwarded-Access-Token": sign_in(who)})
        tab.call("Page.navigate", url=f"{where or base}/{at}")
        wait(tab, ready, what=f"the page at {at}")
        tab.js("window.confirm = () => true")
        return tab

    def close(tab) -> None:
        chrome.close_tab(tabs.pop(id(tab)))

    def go(tab, hash_: str, ready: str) -> None:
        tab.js(f"location.hash = {hash_!r}")
        wait(tab, ready, what=f"the page at {hash_}")

    def choose(tab, selector: str, value: str) -> None:
        tab.js(f"(() => {{ const s = document.querySelector({selector!r}); s.value = {value!r}; s.dispatchEvent(new Event('change', {{bubbles: true}})); }})()")

    def type_in(tab, selector: str, text: str) -> None:
        tab.js(f"document.querySelector({selector!r}).focus()")
        tab.type(text)

    shown_js = "((s) => { const e = document.querySelector(s); return !!e && !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length); })"

    try:
        for who in PEOPLE:
            ask(who, "GET", "/ui/api/info")  # (each person's space, made as they first come)
        # Everything is the server's own: none of it may be missing.
        missing = [path for path in ("/ui/api/teams", "/ui/api/logins?q=ad", "/ui/api/shared") if status(ADA, path) != 200]
        if missing:
            print(f"The server has no {', '.join(missing)}: teams and sharing aren't all there.", file=sys.stderr)
            return 2
        print("Teams on (teams.py, on a stand-in for Keycloak's admin API), sharing on (sharing.py): no stand-ins for routes.", flush=True)
        ada_key = key_of(ADA["sub"])
        rid = kc.gid(RESEARCH)

        print("0. The single-user app", flush=True)
        stream = ask(None, "POST", "/ui/api/streams", {"format": "pcm_s16le", "sampleRate": 16_000, "channels": 2, "source": "sharing_check", "title": "Solo call"}, at=solo)
        ask(None, "PATCH", f"/ui/api/streams/{stream['id']}?offset=0", data=stereo_pcm(2.0), at=solo)
        ask(None, "POST", f"/ui/api/streams/{stream['id']}/end", at=solo)
        solo_app.jobs.wait_idle(60)
        tab = open_tab("#/library", "document.querySelector('#sessions .session-card') !== null", where=solo)
        check(not tab.js(f"{shown_js}('#teams-nav')") and tab.js("document.querySelector('#teams-nav').hidden") is True, "no Teams in the bar")
        check(not tab.js(f"{shown_js}('#account-btn')") and tab.js("document.querySelector('#account-box').hidden") is True, "nor anybody's account at its end")
        check(tab.js("document.querySelector('.lib-tabs')") is None, "the Library is one list, without Shared with you")
        shot(tab, "solo-library.png")
        go(tab, f"#/session/{stream['sessionId']}", "document.querySelector('#transcript .line') !== null")
        check(tab.js("document.querySelector('#share-btn')") is None and tab.js("document.querySelector('#session-access, #admin-trail, #ended .ended-share')") is None,
              "its page has no Share, nothing of whose it is, and no question of who can see it")
        check(tab.js("document.querySelector('#title').contentEditable") == "true" and tab.js("document.querySelectorAll('#transcript .edit-btn').length") > 0
              and tab.js("document.querySelector('#more')") is not None, "and every control to change it")
        tab.click("#more")
        check(tab.js("!!document.querySelector('#delete') && !!document.querySelector('#copy-folder') && !!document.querySelector('#transcribe')"),
              "its menu has Delete, the folder and Transcribe again")
        tab.js("document.body.click()")
        shot(tab, "solo-session.png")
        go(tab, "#/", "document.querySelector('#rec-main') !== null")
        check(tab.js("document.querySelector('#rec-who')") is None, "the Record page doesn't ask who can see it")
        go(tab, "#/settings", "document.querySelector('#your-name') !== null")
        check(tab.js("document.querySelector('#my-teams')") is None and tab.js("document.querySelector('#signed-in')") is None, "Settings says nothing of teams, nor of anybody signed in")
        # (Each from a page that isn't "Page not found", so that it is the new page that says it.)
        not_found = "document.querySelector('#view').textContent.includes('Page not found')"
        for hash_, said in (("#/teams", "#/teams is no page here, as before"), (f"#/shared/somebody/{stream['sessionId']}", "nor is a shared session's")):
            go(tab, "#/library", "document.querySelector('#sessions .session-card') !== null")
            tab.js(f"location.hash = {hash_!r}")
            check(became(tab, not_found, 10), said)
        check(not tab.problems, f"the pages' script raised nothing ({tab.problems})")
        close(tab)

        print("1. Ada's Teams page", flush=True)
        ada = open_tab("#/teams", "document.querySelector('[data-team-open]') !== null", ADA)
        check(ada.js(f"{shown_js}('#teams-nav')"), "Teams is in the bar")
        card = f"[data-team-card='{rid}']"
        head = ada.text(f"{card} .team-head")
        check("research" in head and "2 people" in head and "you are an owner" in head, f"her team, how many are in it, and that she owns it ({head!r})")
        ada.click(f"[data-team-open='{rid}']")
        wait(ada, f"document.querySelectorAll({card + ' .team-person'!r}).length === 2", what="its people")
        people = ada.text(f"{card} .team-people")
        check("Ada Example (you)" in people and "Owner" in people and "Grace Example" in people, f"its people, and who owns it ({people!r})")
        type_in(ada, f"[data-team-find='{rid}']", "ala")
        wait(ada, f"document.querySelector(\"[data-team-found='{rid}'] [data-team-add]\") !== null", what="the login search's answer")
        check("Alan Example" in ada.text(f"[data-team-found='{rid}']"), "the login search finds Alan")
        ada.click(f"[data-team-found='{rid}'] [data-team-add]")
        wait(ada, f"document.querySelectorAll({card + ' .team-person'!r}).length === 3", what="Alan in the team")

        def in_keycloak(who: dict) -> list[str]:
            with calls:
                return kc.paths_of(who["sub"])
        check(RESEARCH in in_keycloak(ALAN), f"Alan is in the team, in Keycloak ({in_keycloak(ALAN)})")
        ada.click(f"[data-team-leave='{ADA['sub']}']")
        said = wait(ada, f"(document.querySelector(\"[data-team-said='{rid}']\") || {{}}).textContent", what="the server's refusal")
        check("last owner" in said.lower() and "owner first" in said, f"the last owner can't leave, in the server's words ({said!r})")
        shot(ada, "teams-last-owner.png")
        ada.click(f"[data-team-owner='1'][data-user='{GRACE['sub']}']")
        wait(ada, f"(document.querySelector(\"[data-person='{GRACE['sub']}']\") || {{textContent: ''}}).textContent.includes('Owner')", what="Grace an owner")
        check(f"{RESEARCH}/owners" in in_keycloak(GRACE), "Grace is an owner, in Keycloak")
        check(ada.js(f"document.querySelector(\"[data-team-said='{rid}']\")") is None, "and the refusal's words go with the next change")
        ada.click(f"[data-team-drop='{ALAN['sub']}']")
        wait(ada, f"document.querySelectorAll({card + ' .team-person'!r}).length === 2", what="Alan taken off")
        check(not any(p.startswith(RESEARCH) for p in in_keycloak(ALAN)), f"Alan is off the team, in Keycloak ({in_keycloak(ALAN)})")
        # Enter adds the one person found for what the box says now, never one of a search before.
        find = f"[data-team-find='{rid}']"
        type_in(ada, find, "bo")
        wait(ada, f"(document.querySelector(\"[data-team-found='{rid}']\") || {{textContent: ''}}).textContent.includes('Boss Example')", what="Boss found")
        ada.js(f"document.querySelector({find!r}).select()")
        ada.type("bosx")
        ada.press_enter()  # (at once: what was found is Boss, for "bo")
        time.sleep(1.5)
        check(ada.js(f"document.querySelectorAll({card + ' .team-person'!r}).length") == 2 and not any(p.startswith(RESEARCH) for p in in_keycloak(BOSS)),
              f"Enter on 'bosx', with Boss still listed for 'bo', adds nobody ({in_keycloak(BOSS)})")
        ada.js(f"document.querySelector({find!r}).select()")
        ada.type("alan")
        ada.press_enter()  # (before Alan has been found: he is, and Enter adds him then)
        check(became(ada, f"document.querySelectorAll({card + ' .team-person'!r}).length === 3", 10) and RESEARCH in in_keycloak(ALAN)
              and not any(p.startswith(RESEARCH) for p in in_keycloak(BOSS)), f"Enter on 'alan', pressed before he was found, adds Alan and nobody else ({in_keycloak(ALAN)})")
        # (Off again, with anybody else an Enter put on, so that the rest goes as it would.)
        for who in (ALAN, BOSS):
            drop = f"[data-team-drop='{who['sub']}']"
            if ada.js(f"document.querySelector({drop!r}) !== null"):
                ada.click(drop)
                wait(ada, f"document.querySelector({drop!r}) === null", what=f"{who['name']} taken off again")
        ada.click("#team-make")
        wait(ada, "document.querySelector('#team-name') !== null", what="the form for a team")
        type_in(ada, "#team-name", "Research")
        ada.js("document.querySelector('#team-new').requestSubmit()")
        said = wait(ada, "(document.querySelector('#team-new-said') || {}).textContent", what="the refusal of a name taken")
        check("already" in said and ada.js("document.querySelector('#team-name').value") == "Research",
              f"a name that is taken is refused, in the server's words, and stays to be changed ({said!r})")
        ada.js("document.querySelector('#team-name').value = ''")
        type_in(ada, "#team-name", "design")
        ada.js("document.querySelector('#team-new').requestSubmit()")
        wait(ada, "[...document.querySelectorAll('[data-team-card] .team-head')].some((h) => h.textContent.includes('design'))", what="the new team")
        with calls:
            did = kc.gid(f"{PARENT}/design")
        check(did is not None and f"{PARENT}/design/owners" in in_keycloak(ADA), "made in Keycloak, with her as its owner")
        head = ada.text(f"[data-team-card='{did}'] .team-head")
        check("1 person" in head and "you are an owner" in head and "next sign-in" in head, f"the new team, hers, counting from her next sign-in ({head!r})")
        ada.js("window.scrollTo(0, 0)")
        shot(ada, "teams.png")

        print("2. Her Settings", flush=True)
        go(ada, "#/settings", "document.querySelector('#my-teams') !== null")
        link = ada.js("document.querySelector('#my-teams').getAttribute('href')")
        check(ada.text("#my-teams") == "in research" and link == "#/teams", f"the teams she is in, a link to them ({ada.text('#my-teams')!r} {link!r})")
        menu = ada.text("#account-teams")
        link = ada.js("document.querySelector('#account-teams').getAttribute('href')")
        check(menu == "Teams You are in research" and link == "#/teams", f"and in the menu of her account, the way to the Teams page ({menu!r} {link!r})")

        print("3. Recording, with who can see it", flush=True)
        go(ada, "#/", "document.querySelector('#rec-who') !== null && !document.querySelector('#rec-main').disabled")
        options = ada.js("[...document.querySelectorAll('#rec-who option')].map((o) => o.value + '=' + o.textContent)")
        check(options == ["=Only me", f"viewer {RESEARCH}=research can view it", f"editor {RESEARCH}=research can edit it",
                          f"viewer {USERS}={EVERYONE} can view it", f"editor {USERS}={EVERYONE} can edit it"],
              f"only her, her team as viewers or editors, the team first, and everybody with a login last ({options})")
        check(ada.js("document.querySelector('#rec-who').value") == "", "only her, to begin with")
        choose(ada, "#rec-who", f"viewer {RESEARCH}")
        check(ada.text("#rec-who-hint").startswith("Everybody in research can open it, play it and export it once the recording ends."),
              f"what that means, from when ({ada.text('#rec-who-hint')!r})")
        ada.js("document.querySelector('#rec-title').value = 'Planning call'")
        ada.js("document.querySelector('#rec-who').scrollIntoView({block: 'center'})")
        shot(ada, "record-who.png")
        # (Chrome doesn't add the extra headers to a worklet's own script, pcm-worklet.js: the proxy
        # would add her token to that request too, from its cookie, and so does the stand-in.)
        ada.call("Network.setCookie", name=COOKIE, value=tokens[ADA["sub"]], url=base)
        ada.click("#rec-main")
        wait(ada, "document.querySelector('#rec-main').textContent.includes('Stop and save') && document.querySelector('#rec-status .badge.rec') !== null", timeout=30, what="the recording")
        check(ada.text("#rec-who-now") == "research can view it", f"said while it records ({ada.text('#rec-who-now')!r})")
        # (Nothing is shared with Grace yet: until the recording ends, this meeting isn't either.)
        listed = ask(GRACE, "GET", "/ui/api/shared")["sessions"]
        check(listed == [], f"while it records it is in nobody's Shared with you, her team's included ({listed})")
        time.sleep(2.5)
        ada.click("#rec-main")
        wait(ada, "location.hash.startsWith('#/session/')", timeout=60, what="the session page after stopping")
        sid = unquote(ada.js("location.hash").split("/")[-1])
        check(proxy.stream_sharing[-1:] == [{"shares": [{"kind": "group", "path": RESEARCH, "name": "research", "role": "viewer"}]}],
              f"the stream was started shared with her team, as viewers ({proxy.stream_sharing[-1:]})")
        shares = ask(ADA, "GET", f"/ui/api/sessions/{sid}/sharing")["shares"]
        check([(x["kind"], x.get("path"), x["role"]) for x in shares] == [("group", RESEARCH, "viewer")], f"and it is ({shares})")
        wait(ada, "document.querySelector('#ended .ended-share') !== null", what="the question as it ended")
        check(ada.js("document.querySelector('#ended-who').value") == f"viewer {RESEARCH}" and ada.text("#ended-keep") == "Keep it",
              f"the question again, with what she chose ({ada.text('#ended .ended-share')!r})")
        shot(ada, "ended-question.png")
        choose(ada, "#ended-who", f"editor {RESEARCH}")
        check(ada.text("#ended-keep") == "Save", "changed, it is saved")
        ada.click("#ended-keep")
        wait(ada, "document.querySelector('#ended .ended-share') === null", what="the question answered")
        shares = ask(ADA, "GET", f"/ui/api/sessions/{sid}/sharing")["shares"]
        check([(x.get("path"), x["role"]) for x in shares] == [(RESEARCH, "editor")], f"her team can edit it now ({shares})")
        app.jobs.wait_idle(60)
        go(ada, "#/", "document.querySelector('#rec-who') !== null && !document.querySelector('#rec-main').disabled")
        check(ada.js("document.querySelector('#rec-who').value") == "" and ada.text("#rec-who-hint").startswith("Only you."),
              f"the next recording starts at only her again ({ada.js('document.querySelector(\"#rec-who\").value')!r})")
        go(ada, f"#/session/{sid}", "document.querySelector('#share-btn') !== null")

        print("4. Her Share panel", flush=True)
        wait(ada, "document.querySelector('#share-label') && document.querySelector('#share-label').textContent === 'Shared with 1'", what="the Share button")
        ada.click("#share-btn")
        wait(ada, "!document.querySelector('#share-pop').hidden && document.querySelector('#share-pop .share-row [data-share-role]') !== null", what="the panel")
        check("research" in ada.text("#share-pop .share-list") and ada.js("document.querySelector('[data-share-role=\"0\"]').value") == "editor", "her team, as editors")

        def by_name() -> list[str]:
            return sorted(x.get("username", "") for x in ask(ADA, "GET", f"/ui/api/sessions/{sid}/sharing")["shares"] if x["kind"] == "person")
        # Enter adds the one person found for what the box says now: nobody where more than one
        # is, nor from what a search before found.
        type_in(ada, "#share-find", "ex")
        wait(ada, "document.querySelectorAll('#share-found [data-share-add]').length >= 2", what="the search's answer")
        check("Alan Example" in ada.text("#share-found") and "Grace Example" in ada.text("#share-found"), "the login search finds Alan and Grace")
        ada.press_enter()
        time.sleep(1.0)
        check(by_name() == [], f"Enter with more than one found adds nobody ({by_name()})")
        ada.js("document.querySelector('#share-find').select()")
        ada.type("grx")
        ada.press_enter()  # (at once: what was found is for "ex")
        time.sleep(1.5)
        check(by_name() == [], f"Enter on 'grx', with what 'ex' found still listed, adds nobody ({by_name()})")
        ada.js("document.querySelector('#share-find').select()")
        ada.type("alan")
        ada.press_enter()  # (before Alan has been found: he is, and Enter adds him then)
        check(became(ada, "document.querySelectorAll('#share-pop .share-row [data-share-role]').length === 2", 10), "Enter on 'alan' puts Alan in the list")
        shares = ask(ADA, "GET", f"/ui/api/sessions/{sid}/sharing")["shares"]
        check(any(x["kind"] == "person" and x["subject"] == ALAN["sub"] and x["role"] == "viewer" for x in shares) and by_name() == ["alan"],
              f"Alan can view it, and nobody else by name ({shares})")
        if by_name() != ["alan"]:  # (whatever Enter did, it is her team's and Alan's from here, as the rest expects)
            ask(ADA, "PUT", f"/ui/api/sessions/{sid}/sharing", {"shares": [
                {"kind": "group", "path": RESEARCH, "name": "research", "role": "editor"},
                {"kind": "person", "subject": ALAN["sub"], "username": "alan", "name": "Alan Example", "role": "viewer"}]})
            go(ada, "#/library", "document.querySelector('#sessions .session-card') !== null")
            go(ada, f"#/session/{sid}", "document.querySelector('#share-btn') !== null")
            ada.click("#share-btn")
            wait(ada, "document.querySelectorAll('#share-pop .share-row [data-share-role]').length === 2", what="the panel")
        shot(ada, "share-panel.png")
        ada.js("document.body.click()")
        check(ada.text("#share-label") == "Shared with 2", f"the button says how many ({ada.text('#share-label')!r})")
        check(not ada.problems, f"her pages' script raised nothing ({ada.problems})")

        print("5. Grace, in the team", flush=True)
        grace = open_tab("#/library/shared", "document.querySelector('#sessions .session-card') !== null", GRACE)
        row = grace.text("#sessions .session-card")
        check("Planning call" in row and "Ada Example's · shared with research" in row and "Can edit" in row, f"under Shared with you, whose it is ({row!r})")
        check("Shared with you · 1" in grace.text(".lib-tabs"), "the list's tab says how many")
        shot(grace, "shared-with-you.png")
        grace.click("#sessions .session-card")
        wait(grace, "document.querySelector('#session-access') !== null && document.querySelector('#transcript .line') !== null", what="its page")
        check(grace.js("location.hash") == f"#/shared/{ada_key}/{sid}", f"at its shared address ({grace.js('location.hash')})")
        check(grace.text("#session-access") == "Ada Example's · shared with research · you can edit it", f"whose it is ({grace.text('#session-access')!r})")
        check(grace.js("document.querySelector('#share-btn')") is None, "no Share")
        # (What the "⋯" menu would have is on the page whether the menu is open or not.)
        gone = grace.js("""(() => ({ delete: !!document.querySelector('#delete'), folder: !!document.querySelector('#copy-folder'),
          transcribe: !!document.querySelector('#transcribe, [data-open-transcribe]'), voices: !!document.querySelector('[data-tell-voices], #read-screen') }))()""")
        check(gone == {"delete": False, "folder": False, "transcribe": False, "voices": False},
              f"no Delete, nor its folder, nor Transcribe again, nor telling its voices apart ({gone})")
        check(grace.js("document.querySelector('#title').contentEditable") == "true" and grace.js("document.querySelectorAll('#transcript .edit-btn').length") > 0,
              "its title and lines hers to change")
        # A line's menu (a right click on it): its words hers to correct, who said it Ada's to say.
        line_menu = """(() => { const l = document.querySelector('#transcript .line'), t = l.querySelector('.line-text') || l;
          t.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, view: window }));
          return [...document.querySelectorAll('.line-pop [data-line-act]')].map((b) => b.dataset.lineAct); })()"""
        acts = grace.js(line_menu)
        check(acts == ["edit"], f"a line's menu corrects its words, and doesn't say who said it ({acts})")
        shot(grace, "shared-editor-line.png")
        line = int(grace.js("document.querySelector('#transcript .line').dataset.i"))
        grace.js("document.querySelector('.line-pop [data-line-act=\"edit\"]').click()")
        wait(grace, "document.querySelector('#transcript .line .line-text[contenteditable=\"true\"]') !== null", what="the line to correct")
        grace.js("document.querySelector('#transcript .line .line-text[contenteditable=\"true\"]').textContent = 'Corrected by Grace.'")
        grace.press_enter()

        def words_of() -> str:
            return ask(ADA, "GET", f"/ui/api/sessions/{sid}")["session"]["recordings"][0]["transcript"][line]["t"]
        deadline = time.monotonic() + 10
        while words_of() != "Corrected by Grace." and time.monotonic() < deadline:
            time.sleep(0.2)
        check(words_of() == "Corrected by Grace.", f"her words for the line are Ada's meeting's ({words_of()!r})")
        grace.js("(() => { const t = document.querySelector('#title'); t.focus(); t.textContent = 'Planning call, with notes'; t.blur(); })()")
        deadline = time.monotonic() + 10
        while ask(ADA, "GET", f"/ui/api/sessions/{sid}")["session"]["title"] != "Planning call, with notes" and time.monotonic() < deadline:
            time.sleep(0.2)
        check(ask(ADA, "GET", f"/ui/api/sessions/{sid}")["session"]["title"] == "Planning call, with notes", "her new title is Ada's meeting's")
        audio = grace.js("document.querySelector('#audio').getAttribute('src') || ''")
        check(audio.startswith(f"/ui/api/shared/{ada_key}/{sid}/audio/"), f"its sound comes through the shared routes ({audio})")
        shot(grace, "shared-editor.png")

        print("6. Alan, a viewer", flush=True)
        alan = open_tab("#/library/shared", "document.querySelector('#sessions .session-card') !== null", ALAN)
        row = alan.text("#sessions .session-card")
        check("Ada Example's · shared with you" in row and "Can view" in row, f"shared with him, to view ({row!r})")
        alan.click("#sessions .session-card")
        wait(alan, "document.querySelector('#session-access') !== null && document.querySelector('#transcript .line') !== null", what="its page")
        check(alan.text("#session-access") == "Ada Example's · shared with you · you can view it", f"whose it is ({alan.text('#session-access')!r})")
        nothing = alan.js("""(() => ({ title: document.querySelector('#title').contentEditable, pencils: document.querySelectorAll('#transcript .edit-btn').length,
          names: document.querySelectorAll('[data-name-voice]').length, menu: !!document.querySelector('#more'), share: !!document.querySelector('#share-btn'),
          recap: document.querySelectorAll('[data-recap]').length, transcribe: !!document.querySelector('#transcribe, [data-open-transcribe]') }))()""")
        check(nothing == {"title": "false", "pencils": 0, "names": 0, "menu": False, "share": False, "recap": 0, "transcribe": False},
              f"nothing on the page changes it ({nothing})")
        check(alan.js("!!document.querySelector('a[href$=\"/export.md\"]')"), "and it can be exported")
        shot(alan, "shared-viewer.png")
        check(not alan.problems, f"his pages' script raised nothing ({alan.problems})")
        close(alan)

        print("7. Boss, an admin", flush=True)
        boss = open_tab("#/teams", "document.querySelector('[data-team-open]') !== null", BOSS)
        check("Other teams on this server" in boss.text("#teams-page") and "you see it as an admin" in boss.text(f"[data-team-card='{rid}']"),
              "the server's teams, which he sees as an admin")
        go(boss, "#/", "document.querySelector('#rec-who') !== null")
        options = boss.js("[...document.querySelectorAll('#rec-who option')].map((o) => o.value + '=' + o.textContent)")
        check(options == ["=Only me", f"viewer {USERS}={EVERYONE} can view it", f"editor {USERS}={EVERYONE} can edit it"],
              f"not the admins group among whom he records for ({options})")
        go(boss, "#/settings/people", f"document.querySelector(\"[data-meetings='{ada_key}']\") !== null")
        boss.click(f"[data-meetings='{ada_key}']")
        wait(boss, f"document.querySelector(\"[data-meetings-of='{ada_key}'] a\") !== null", what="her meetings")
        listed = boss.text(f"[data-meetings-of='{ada_key}']")
        check("Planning call" not in listed and re.search(r"\d+ s", listed) is not None, f"her meetings by date and length, without their titles ({listed!r})")
        shot(boss, "admin-meetings.png")
        boss.click(f"[data-meetings-of='{ada_key}'] a[href*='{sid}']")
        wait(boss, "document.querySelector('#session-access') !== null && document.querySelector('#transcript .line') !== null", what="her meeting's page")
        check(boss.text("#session-access") == "Ada Example's · opened as an admin: its owner is shown that you did", f"what he is shown ({boss.text('#session-access')!r})")
        check(boss.js("!!document.querySelector('#share-btn')") and boss.js("document.querySelector('#title').contentEditable") == "false"
              and boss.js("document.querySelectorAll('#transcript .edit-btn').length") == 0, "Share, and nothing to change in it")
        boss.click("#more")
        check(boss.js("!!document.querySelector('#delete')") and "owner's library" in boss.text("#delete"), "and Delete")
        boss.js("document.body.click()")
        shot(boss, "admin-open.png")
        check(not boss.problems, f"his pages' script raised nothing ({boss.problems})")
        close(boss)

        print("8. Ada's page again", flush=True)
        go(ada, "#/library", "document.querySelector('#sessions') !== null")
        go(ada, f"#/session/{sid}", "document.querySelector('#admin-trail') !== null")
        trail = ada.text("#admin-trail")
        check(trail.startswith("Opened by an admin: Boss Example,"), f"who opened it as an admin, and when ({trail!r})")
        ada.click("#trail-more")
        wait(ada, "!document.querySelector('#share-pop').hidden && document.querySelector('#share-trail') !== null", what="the panel with the openings")
        listed = ada.text("#share-trail")
        check("Boss Example" in listed and "one line for each admin and day" in listed, f"listed in the Share panel ({listed!r})")
        shot(ada, "admin-trail.png")
        ada.js("document.body.click()")
        acts = ada.js(line_menu)
        check(acts[:2] == ["edit", "who"], f"her line's menu corrects its words and says who said it ({acts})")
        ada.js("document.body.click()")
        ada.click("#trail-more")
        wait(ada, "!document.querySelector('#share-pop').hidden && document.querySelector('#share-trail') !== null", what="the panel again")

        print("9. Ada stops sharing it with her team", flush=True)
        index = ada.js("[...document.querySelectorAll('#share-pop .share-row')].findIndex((r) => r.textContent.includes('research'))")
        ada.click(f"[data-share-drop='{index}']")
        wait(ada, "document.querySelectorAll('#share-pop .share-row [data-share-role]').length === 1", what="her team off the list")
        check(became(grace, "document.querySelector('#not-shared') !== null", 15), "Grace's page, left open, says it isn't shared with her any more")
        check(grace.js("document.querySelector('#audio').paused") is not False and "Planning call" not in grace.text("#view"), "and shows nothing of it")
        shot(grace, "not-shared-any-more.png")
        check(not grace.problems, f"her pages' script raised nothing ({grace.problems})")
        close(grace)

        print("10. Addresses under #/shared that name no meeting", flush=True)
        for hash_ in ("#/shared/../settings", f"#/shared/%2E%2E/sessions%2F{sid}", f"#/shared/{ada_key}/..", f"#/shared/{ada_key}/{sid}/more", "#/shared/./teams"):
            go(ada, "#/library", "document.querySelector('#sessions .session-card') !== null")
            time.sleep(0.3)
            proxy.seen.clear()
            ada.js(f"location.hash = {hash_!r}")
            shown = became(ada, not_found, 10)
            time.sleep(0.5)
            # (Such an address made the page ask for the settings, a session of her own, or what is
            # under /ui/api/shared/ but no meeting's. The Library's lists and /ui/api/info, asked
            # meanwhile, don't count.)
            asked = sorted({path for method, path in proxy.seen
                            if path == "/ui/api/settings" or path.startswith(("/ui/api/sessions/", "/ui/api/shared/", "/ui/api/teams"))})
            check(shown and not asked, f"{hash_} is no page, and asks for nothing of the kind (asked {asked})")
        check(not ada.problems, f"Ada's pages' script raised nothing ({ada.problems})")

        # -- Selecting in the Library, the lists of what is shared, and the teams' libraries --
        def recorded_by(who: dict, title: str, end: bool = True) -> dict:
            """A meeting of ``who``'s: two seconds of sound streamed through the API, as the Record page streams it."""
            got = ask(who, "POST", "/ui/api/streams", {"format": "pcm_s16le", "sampleRate": 16_000, "channels": 2, "source": "sharing_check", "title": title})
            ask(who, "PATCH", f"/ui/api/streams/{got['id']}?offset=0", data=stereo_pcm(2.0))
            if end:
                ask(who, "POST", f"/ui/api/streams/{got['id']}/end")
            return got

        def bar_said(tab) -> tuple[str, list[str]]:
            """What the select bar says its last action came to, once it says it: (what was done, [each refused, and why])."""
            wait(tab, "document.querySelector('#pick-said .result.ok, #pick-said .result.err') !== null", timeout=30, what="what the bar says was done")
            return tab.text("#pick-said .result.ok"), tab.js("[...document.querySelectorAll('#pick-refused li')].map((li) => li.textContent.trim())")

        def press(tab, selector: str, words: str) -> None:
            """A click on the first of the buttons ``selector`` finds that says ``words``."""
            found = tab.js(f"[...document.querySelectorAll({selector!r})].findIndex((b) => b.textContent.includes({words!r}))")
            if found is None or found < 0:
                raise RuntimeError(f"no {selector} says {words!r}: {tab.js(f'[...document.querySelectorAll({selector!r})].map((b) => b.textContent.trim())')}")
            tab.js(f"document.querySelectorAll({selector!r})[{found}].click()")

        def tick(tab, ids) -> None:
            for each in ids:
                tab.click(f".pick-box[data-pick='{each}']")

        def team_sessions(who: dict, team: str) -> list[dict]:
            return next((t.get("sessions") or [] for t in ask(who, "GET", "/ui/api/team-libraries")["teams"] if t["id"] == team), [])

        def own_ids(who: dict) -> list[str]:
            return [s["id"] for s in ask(who, "GET", "/ui/api/sessions")["sessions"]]

        def shares_of(who: dict, session: str) -> list[tuple]:
            return sorted((x["kind"], x.get("path") or x.get("username"), x["role"]) for x in ask(who, "GET", f"/ui/api/sessions/{session}/sharing")["shares"])

        def texts(tab, selector: str) -> list[str]:
            return tab.js(f"[...document.querySelectorAll({selector!r})].map((e) => e.textContent.replace(/\\s+/g, ' ').trim())")

        print("11. Ada ticks two of hers in her Library and shares them with her team", flush=True)
        standup = recorded_by(ADA, "Standup")["sessionId"]
        retro = recorded_by(ADA, "Retro")["sessionId"]
        app.jobs.wait_idle(60)
        go(ada, "#/library", "document.querySelectorAll('#sessions .session-card').length === 3 && document.querySelector('#pick-on') !== null")
        check(became(ada, f"document.querySelector(\"[data-team-tab='{rid}']\") !== null", 10) and "research" in ada.text(f"[data-team-tab='{rid}']"),
              "her team's library is one of the Library's tabs")
        ada.click("#pick-on")
        wait(ada, "!document.querySelector('#pick-bar').hidden && document.querySelectorAll('#sessions .pick-box').length === 3", what="the boxes to tick")
        check(ada.text("#pick-count") == "Tick sessions, or all of them" and ada.js("document.querySelector('#bulk-share').disabled") is True,
              f"nothing ticked yet, and nothing to do ({ada.text('#pick-count')!r})")
        tick(ada, (standup, retro))
        check(ada.text("#pick-count") == "2 selected" and ada.js("document.querySelector('#pick-all').indeterminate") is True, f"two ticked ({ada.text('#pick-count')!r})")
        ada.click("#bulk-share")
        wait(ada, "!document.querySelector('#bulk-share-pop').hidden && document.querySelector('#bulk-find') !== null", what="Share with…")
        choose(ada, "#bulk-role", "editor")
        type_in(ada, "#bulk-find", "research")
        wait(ada, "document.querySelector('#bulk-found [data-bulk-add]') !== null", what="her team, found")
        shot(ada, "bulk-share.png")
        press(ada, "#bulk-found [data-bulk-add]", "research")
        done, refused = bar_said(ada)
        check(done == "research can edit 2 sessions now" and refused == [], f"the bar says what was done ({done!r}, {refused})")
        check(shares_of(ADA, standup) == shares_of(ADA, retro) == [("group", RESEARCH, "editor")], f"both are shared with her team, as editors ({shares_of(ADA, standup)})")
        check(shares_of(ADA, sid) == [("person", "alan", "viewer")], f"and the one not ticked is as it was ({shares_of(ADA, sid)})")
        shot(ada, "bulk-shared.png")

        print("12. Shared by you", flush=True)
        ada.click("#pick-done")
        go(ada, "#/library/by-you", "document.querySelector('[data-shared-by]') !== null")
        heads = texts(ada, "[data-shared-by]")
        check(heads == ["research · 2 sessions", "Alan Example · 1 session"], f"hers that are shared, by whom with, her team first ({heads})")
        rows = ada.js("[...document.querySelectorAll('#sessions .card.sessions')].map((c) => [...c.querySelectorAll('.session-card')].map((r) => r.querySelector('.session-title').textContent + ': ' + r.querySelector('.badge').textContent).sort())")
        check(rows == [["Retro: Can edit", "Standup: Can edit"], ["Planning call, with notes: Can view"]], f"each with what they can do ({rows})")
        check(ada.js("!!document.querySelector('.lib-tabs a.active[href=\"#/library/by-you\"]')"), "under its own tab")
        shot(ada, "shared-by-you.png")
        ada.click("[data-shared-by] + .card .session-card")
        wait(ada, "location.hash.startsWith('#/session/') && document.querySelector('#title') !== null", what="its page")
        check(ada.js("location.hash") in (f"#/session/{retro}", f"#/session/{standup}"), f"a row opens its meeting ({ada.js('location.hash')})")

        print("13. Grace's Shared with you, by team and by person", flush=True)
        ask(ADA, "PUT", f"/ui/api/sessions/{sid}/sharing", {"shares": [
            {"kind": "person", "subject": ALAN["sub"], "username": "alan", "name": "Alan Example", "role": "viewer"},
            {"kind": "person", "subject": GRACE["sub"], "username": "grace", "name": "Grace Example", "role": "viewer"}]})
        grace = open_tab("#/library/shared", "document.querySelectorAll('#sessions .session-card').length === 3 && !document.querySelector('#shared-choose').hidden", GRACE)
        choose(grace, "#shared-by", "team")
        heads = texts(grace, "[data-shared-group]")
        check(heads == ["With you directly", "research"], f"by the way each came to her: to her by name first, then through her team ({heads})")
        check(grace.js("location.hash") == "#/library/shared?by=team", f"the address says so ({grace.js('location.hash')})")
        ways = grace.js("[...document.querySelectorAll('#shared-only option')].map((o) => o.value + '=' + o.textContent)")
        check(ways == ["=Everybody's", "person ada=Ada Example (3)", "via person=With you directly (1)", f"via {RESEARCH}=research (2)"],
              f"a filter for each who shared them and each way they came ({ways})")
        shot(grace, "shared-by-team.png")
        choose(grace, "#shared-only", f"via {RESEARCH}")
        titles = sorted(texts(grace, "#sessions .session-title"))
        check(titles == ["Retro", "Standup"], f"her team's alone ({titles})")
        type_in(grace, "#lib-filter", "retro")
        titles = texts(grace, "#sessions .session-title")
        check(titles == ["Retro"], f"and the title filter among them ({titles})")
        grace.js("(() => { const f = document.querySelector('#lib-filter'); f.value = ''; f.dispatchEvent(new Event('input', {bubbles: true})); })()")
        choose(grace, "#shared-only", "")
        choose(grace, "#shared-by", "person")
        heads = texts(grace, "[data-shared-group]")
        check(heads == ["Ada Example"] and len(texts(grace, "#sessions .session-title")) == 3, f"by who shared them ({heads})")
        go(grace, "#/library", "document.querySelector('.lib-tabs a.active[href=\"#/library\"]') !== null")
        go(grace, "#/library/shared?by=team", "document.querySelectorAll('[data-shared-group]').length === 2")
        check(grace.js("document.querySelector('#shared-by').value") == "team", "the address brings the grouping back")

        print("14. Ada ticks all of hers and stops sharing them with her team", flush=True)
        go(ada, "#/library", "document.querySelectorAll('#sessions .session-card').length === 3 && document.querySelector('#pick-on') !== null")
        ada.click("#pick-on")
        wait(ada, "document.querySelectorAll('#sessions .pick-box').length === 3", what="the boxes to tick")
        ada.click("#pick-all")
        check(ada.text("#pick-count") == "3 selected" and ada.js("document.querySelector('#pick-all').checked") is True, f"all of them ticked at once ({ada.text('#pick-count')!r})")
        ada.click("#bulk-unshare")
        wait(ada, "!document.querySelector('#bulk-unshare-pop').hidden && document.querySelector('#bulk-unshare-pop [data-bulk-drop]') !== null", what="Stop sharing with…")
        listed = texts(ada, "#bulk-unshare-pop [data-bulk-drop]")
        check(listed == ["research 2 of the 3", "Alan Example 1 of the 3", "Grace Example 1 of the 3"], f"whom they are shared with, and how many of them each ({listed})")
        shot(ada, "bulk-unshare.png")
        press(ada, "#bulk-unshare-pop [data-bulk-drop]", "research")
        done, refused = bar_said(ada)
        check(done == "2 sessions aren’t shared with research any more" and refused == [], f"the bar says what was done ({done!r}, {refused})")
        check(shares_of(ADA, standup) == shares_of(ADA, retro) == [], "neither is shared with anybody now")
        check(shares_of(ADA, sid) == [("person", "alan", "viewer"), ("person", "grace", "viewer")], f"and the third keeps whom it had ({shares_of(ADA, sid)})")
        check(became(grace, "document.querySelectorAll('#sessions .session-card').length === 1", 15), "Grace's list, left open, keeps only the one shared with her by name")
        ada.click("#pick-done")

        print("15. Ada moves two into her team's library: the one being recorded is refused", flush=True)
        live = recorded_by(ADA, "Live call", end=False)
        ada.click("#pick-on")
        wait(ada, f"document.querySelector(\".pick-box[data-pick='{live['sessionId']}']\") !== null", timeout=15, what="the one being recorded, in her list")
        tick(ada, (standup, live["sessionId"]))
        ada.click("#bulk-move")
        wait(ada, "!document.querySelector('#bulk-move-pop').hidden && document.querySelector('#bulk-move-pop [data-bulk-move]') !== null", what="Move to…")
        places = texts(ada, "#bulk-move-pop [data-bulk-move] .share-name")
        check(places == ["research"], f"her teams, where hers may go ({places})")
        shot(ada, "bulk-move.png")
        press(ada, "#bulk-move-pop [data-bulk-move]", "research")
        done, refused = bar_said(ada)
        check(done == "1 session moved to research" and len(refused) == 1 and refused[0].startswith("“Live call”: ") and "record" in refused[0],
              f"one moved, and the one being recorded refused, with why ({done!r}, {refused})")
        shot(ada, "bulk-moved.png")
        listed = team_sessions(ADA, rid)
        check([s["title"] for s in listed] == ["Standup"] and (listed[0].get("addedBy") or {}).get("username") == "ada" if listed else False,
              f"it is in research's library, added by her ({[(s['title'], (s.get('addedBy') or {}).get('username')) for s in listed]})")
        standup, tkey = (listed[0]["id"], listed[0]["space"]) if listed else (standup, "")
        check(standup not in own_ids(ADA) and live["sessionId"] in own_ids(ADA), "and not in hers any more; the one being recorded still is")
        check(became(ada, f"document.querySelector(\".pick-box[data-pick='{standup}']\") === null", 10), "her list, without it")
        ask(ADA, "POST", f"/ui/api/streams/{live['id']}/end")
        app.jobs.wait_idle(60)
        ada.click("#pick-done")

        print("16. Alan, put on the team: its library, and the meeting in it", flush=True)
        ask(ADA, "POST", f"/ui/api/teams/{rid}/members", {"user": ALAN["sub"], "owner": False})
        alan = open_tab(f"#/library/team/{rid}", "document.querySelector('#sessions .session-card') !== null", ALAN)
        row = alan.text("#sessions .session-card")
        check("Standup" in row and "added by Ada Example" in row, f"the team's meeting, and who put it there ({row!r})")
        check(alan.js("document.querySelector('#pick-on')") is None, "nothing to tick: moving them and sharing them is for the team's owners")
        check(alan.text("#team-about").startswith("Everybody on research can open these and change what is in them"), f"what he may do ({alan.text('#team-about')!r})")
        check(alan.js(f"!!document.querySelector(\"[data-team-tab='{rid}'].active\")"), "under the team's tab")
        shot(alan, "team-library.png")
        shared = [s["title"] for s in ask(ALAN, "GET", "/ui/api/shared")["sessions"]]
        check("Standup" not in shared, f"nor is it under his Shared with you ({shared})")
        alan.click("#sessions .session-card")
        wait(alan, "document.querySelector('#session-access') !== null && document.querySelector('#transcript .line') !== null", what="its page")
        check(alan.js("location.hash") == f"#/shared/{tkey}/{standup}", f"at the team's address ({alan.js('location.hash')})")
        access = alan.text("#session-access")
        check(access.startswith("research's · in the team's library · you can edit it · added by Ada Example"), f"whose it is, and what he may do ({access!r})")
        there = alan.js("""(() => ({ share: !!document.querySelector('#share-btn'), move: !!document.querySelector('#move-btn'), delete: !!document.querySelector('#delete'),
          title: document.querySelector('#title').contentEditable }))()""")
        check(there == {"share": False, "move": False, "delete": False, "title": "true"}, f"its title his to change, and no Share, Move or Delete ({there})")
        alan.js("(() => { const t = document.querySelector('#title'); t.focus(); t.textContent = 'Standup, with notes'; t.blur(); })()")

        def team_title() -> str:
            return ask(ADA, "GET", f"/ui/api/shared/{tkey}/{standup}")["session"]["title"]
        deadline = time.monotonic() + 10
        while team_title() != "Standup, with notes" and time.monotonic() < deadline:
            time.sleep(0.2)
        check(team_title() == "Standup, with notes", "his new title is the team's meeting's")
        # Its jobs his to run again (they go by the team's voice library, nobody's), but who said a
        # line, which goes by a person's, nobody's to say in a team's meeting.
        acts = alan.js(line_menu)
        check(acts == ["edit"], f"a line's menu corrects its words, and doesn't say who said it ({acts})")
        alan.js("document.body.click()")
        alan.click("#more")
        wait(alan, "document.querySelector('#transcribe') !== null && !document.querySelector('#transcribe').disabled", what="Transcribe again, in the menu")
        shot(alan, "team-meeting-transcribe.png")
        proxy.seen.clear()
        alan.click("#transcribe")
        check(became(alan, "[...document.querySelectorAll('.toast')].some((t) => t.textContent.startsWith('Queued 1 recording'))", 10)
              and ("POST", f"/ui/api/shared/{tkey}/{standup}/transcribe") in proxy.seen, "he transcribes it again, through the team's routes")
        app.jobs.wait_idle(60)
        shot(alan, "team-meeting.png")

        print("17. Ada moves it back out, into her own Library, from its page", flush=True)
        go(ada, f"#/shared/{tkey}/{standup}", "document.querySelector('#move-btn') !== null && document.querySelector('#transcript .line') !== null")
        access = ada.text("#session-access")
        check(access.startswith("research's · in the team's library · you can edit it, move it, share it and delete it · added by Ada Example"),
              f"what she, one of its owners, may do ({access!r})")
        check(ada.text("#move-btn") == "Move…" and ada.js("!!document.querySelector('#share-btn')"), "Move…, and Share beyond the team")
        ada.click("#move-btn")
        wait(ada, "!document.querySelector('#move-pop').hidden && document.querySelector('#move-pop [data-move-to]') !== null", what="where it may go")
        places = texts(ada, "#move-pop [data-move-to] .share-name")
        check(places == ["My Library"], f"her own Library, the one other place of hers ({places})")
        shot(ada, "move-out.png")
        press(ada, "#move-pop [data-move-to]", "My Library")
        wait(ada, "location.hash.startsWith('#/session/') && document.querySelector('#transcript .line') !== null", timeout=20, what="its page in her Library")
        standup = unquote(ada.js("location.hash").split("/")[-1])
        check(standup in own_ids(ADA) and team_sessions(ADA, rid) == [], "hers again, and the team's library empty")
        check(ada.js("document.querySelector('#session-access')") is None and ada.js("document.querySelector('#move-btn').textContent.trim()") == "Move to a team…",
              "her own page again")
        check(became(alan, "document.querySelector('#not-shared') !== null", 15) and "isn't in research's library any more" in alan.text("#not-shared"),
              "Alan's page, left open, says it isn't in the team's library any more")
        shot(alan, "not-in-team-any-more.png")
        check(not alan.problems, f"his pages' script raised nothing ({alan.problems})")
        close(alan)

        print("18. Into the team from a meeting's page, and back out from the team's list", flush=True)
        go(ada, f"#/session/{retro}", "document.querySelector('#move-btn') !== null")
        check(ada.text("#move-btn") == "Move to a team…", f"her own meeting's page offers to move it to a team ({ada.text('#move-btn')!r})")
        ada.click("#move-btn")
        wait(ada, "!document.querySelector('#move-pop').hidden && document.querySelector('#move-pop [data-move-to]') !== null", what="her teams")
        press(ada, "#move-pop [data-move-to]", "research")
        wait(ada, f"location.hash.startsWith('#/shared/{tkey}/') && document.querySelector('#session-access') !== null", timeout=20, what="its page in the team's library")
        retro = unquote(ada.js("location.hash").split("/")[-1])
        check([s["title"] for s in team_sessions(ADA, rid)] == ["Retro"] and retro not in own_ids(ADA), "the team's now, and not hers")
        go(ada, f"#/library/team/{rid}", "document.querySelector('#pick-on') !== null && document.querySelector('#sessions .session-card') !== null")
        check(ada.text("#team-about").startswith("You are one of its owners"), f"what she may do there ({ada.text('#team-about')!r})")
        ada.click("#pick-on")
        wait(ada, "document.querySelectorAll('#sessions .pick-box').length === 1", what="the box to tick")
        tick(ada, (retro,))
        ada.click("#bulk-move")
        wait(ada, "!document.querySelector('#bulk-move-pop').hidden && document.querySelector('#bulk-move-pop [data-bulk-move]') !== null", what="Move to…")
        press(ada, "#bulk-move-pop [data-bulk-move]", "My Library")
        done, refused = bar_said(ada)
        check(done == "1 session moved to your Library" and refused == [], f"the bar says what was done ({done!r}, {refused})")
        check(became(ada, "document.querySelector('#team-none') !== null", 10), "the team's library is empty again, and says how to fill it")
        check("Retro" in [s["title"] for s in ask(ADA, "GET", "/ui/api/sessions")["sessions"]], "and the meeting is hers again")
        shot(ada, "team-library-empty.png")

        print("19. Recording straight into the team's library", flush=True)
        before = sorted(own_ids(ADA))
        go(ada, "#/", "document.querySelector('#rec-where') !== null && !document.querySelector('#rec-where-field').hidden && !document.querySelector('#rec-main').disabled")
        options = ada.js("[...document.querySelectorAll('#rec-where option')].map((o) => o.value + '=' + o.textContent)")
        check(options == ["=My Library", f"{rid}=research (team library)"], f"where it goes: her own Library or her team's ({options})")
        choose(ada, "#rec-where", rid)
        check(ada.js("document.querySelector('#rec-who').closest('label').hidden") is True and ada.text("#rec-where-hint").startswith("The team's from the start"),
              f"the team's from the start, and nobody to choose to share it with ({ada.text('#rec-where-hint')!r})")
        shot(ada, "record-where.png")
        ada.js("document.querySelector('#rec-title').value = 'Team call'")
        ada.click("#rec-main")
        wait(ada, "document.querySelector('#rec-main').textContent.includes('Stop and save') && document.querySelector('#rec-status .badge.rec') !== null", timeout=30, what="the recording")
        check(sorted(own_ids(ADA)) == before, "while it records, it isn't in her own Library")
        time.sleep(2.5)
        ada.click("#rec-main")
        wait(ada, f"location.hash.startsWith('#/shared/{tkey}/') && document.querySelector('#session-access') !== null", timeout=60, what="its page in the team's library")
        check(proxy.stream_team[-1:] == [rid] and proxy.stream_sharing[-1:] == [None], f"the stream was started into the team's library, shared with nobody else ({proxy.stream_team[-1:]}, {proxy.stream_sharing[-1:]})")
        check([s["title"] for s in team_sessions(ADA, rid)] == ["Team call"] and sorted(own_ids(ADA)) == before, "it is the team's, and never was hers")
        check(ada.js("document.querySelector('#ended .ended-share')") is None, "and nothing asks whom to share it with as it ends")
        app.jobs.wait_idle(60)
        go(ada, "#/", "document.querySelector('#rec-where') !== null && !document.querySelector('#rec-main').disabled")
        check(ada.js("document.querySelector('#rec-where').value") == "", "the next recording goes into her own Library again")

        print("20. Uploading straight into the team's library", flush=True)
        make_wav(work / "upload.wav", 3)
        go(ada, f"#/import?team={rid}", "document.querySelector('#up-where') !== null && !document.querySelector('#up-where-field').hidden")
        check(ada.js("document.querySelector('#up-where').value") == rid and ada.js("document.querySelector('#up-who-field').hidden") is True,
              "the team chosen, as the address says, and nobody to choose to share it with")
        node = ada.call("DOM.querySelector", nodeId=ada.call("DOM.getDocument")["root"]["nodeId"], selector="#file")["nodeId"]
        ada.call("DOM.setFileInputFiles", nodeId=node, files=[str(work / "upload.wav")])
        wait(ada, f"location.hash.startsWith('#/shared/{tkey}/') && document.querySelector('#session-access') !== null", timeout=60, what="its page in the team's library")
        check([q for q in proxy.uploads[-1:] if f"team={rid}" in q and "sharing=" not in q] != [], f"it was uploaded into the team's library ({proxy.uploads[-1:]})")
        titles = sorted(s["title"] for s in team_sessions(ADA, rid))
        check(len(titles) == 2 and "Team call" in titles and sorted(own_ids(ADA)) == before, f"it is the team's, and never was hers ({titles})")

        print("21. Ada deletes one from the team's library, from its page", flush=True)
        app.jobs.wait_idle(60)
        gone = next((s["id"] for s in team_sessions(ADA, rid) if s["title"] != "Team call"), "")
        go(ada, f"#/shared/{tkey}/{gone}", "document.querySelector('#more') !== null && document.querySelector('#transcript .line') !== null")
        ada.click("#more")
        wait(ada, "document.querySelector('#delete') !== null", what="Delete")
        check("team's library" in ada.text("#delete"), f"Delete says it takes it out of the team's library ({ada.text('#delete')!r})")
        ada.click("#delete")
        wait(ada, f"location.hash === '#/library/team/{rid}' && document.querySelector('#sessions .session-card') !== null", what="the team's list")
        check([s["title"] for s in team_sessions(ADA, rid)] == ["Team call"], "it has gone from the team's library, and her page is the team's list")

        print("22. Boss, an admin not on the team: its library in his Settings, and its meeting opened", flush=True)
        lib, of = f"[data-team-library='{tkey}']", f"[data-meetings-of='{tkey}']"
        boss = open_tab("#/settings/people", f"document.querySelector(\"{lib} [data-meetings]\") !== null", BOSS)
        said = boss.text(lib)
        check("research" in said and "1 meeting" in said, f"research's library among the team libraries, with how many meetings ({said!r})")
        boss.click(f"{lib} [data-meetings]")
        wait(boss, f"document.querySelector(\"{of} a\") !== null", what="its meetings")
        listed = boss.text(of)
        check("Team call" not in listed and "everybody on the team" in listed, f"by date and length, without titles, and who is shown his opening one ({listed!r})")
        shot(boss, "admin-team-libraries.png")
        boss.click(f"{of} a")
        wait(boss, "document.querySelector('#session-access') !== null && document.querySelector('#transcript .line') !== null", what="the team's meeting")
        access = boss.text("#session-access")
        check(access.startswith("research's · opened as an admin: everybody on the team is shown that you did · added by Ada Example, "), f"what he is shown ({access!r})")
        check(boss.js("!!document.querySelector('#share-btn')") and boss.js("!!document.querySelector('#move-btn')"), "Share and Move…, as the team's owners have them")
        shot(boss, "admin-team-meeting.png")
        check(not boss.problems, f"his pages' script raised nothing ({boss.problems})")
        close(boss)
        team_call = next((s["id"] for s in team_sessions(ADA, rid) if s["title"] == "Team call"), "")
        go(ada, f"#/shared/{tkey}/{team_call}", "document.querySelector('#admin-trail') !== null")
        check(ada.text("#admin-trail").startswith("Opened by an admin: Boss Example,"), f"and Ada, on the team, is shown that he did ({ada.text('#admin-trail')!r})")

        print("23. A team suggested by the people named in Ada's meetings", flush=True)
        import numpy as np

        from audiocool_desktop import audio
        audio.encode_aac((0.3 * np.sin(2 * np.pi * 440 * np.arange(2 * 44_100) / 44_100)).astype(np.float32), work / "phone.m4a")  # (two seconds of a tone)
        code = ask(ADA, "GET", "/ui/api/pair")["token"]

        def phone(method: str, path: str, body: dict | None = None, data: bytes | None = None):
            """The server's answer to a request of Ada's phone, by her pairing code."""
            headers = {"Authorization": f"Bearer {code}", **({"Content-Type": "application/json"} if body is not None else {})}
            request = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else data, headers=headers)
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read() or b"null")

        def from_phone(sid: str, title: str, names: list[str]) -> str:
            """A meeting of Ada's sent from her phone, as the app sends one: its voices called
            ``names`` (named on the phone), and its audio, with nothing asked of it after."""
            at, sound = int(time.time() * 1000), (work / "phone.m4a").read_bytes()
            session = {"version": 1, "id": sid, "title": title, "createdAt": at, "updatedAt": at, "notes": [],
                       "recordings": [{"id": "r1", "file": "recording-1.m4a", "createdAt": at, "durationMs": 2000}],
                       "voices": [{"id": 1000 + i, "name": name} for i, name in enumerate(names)]}
            phone("PUT", f"/api/v1/sessions/{sid}", {"session": session, "files": {"recording-1.m4a": len(sound)}})
            phone("PUT", f"/api/v1/sessions/{sid}/files/recording-1.m4a", data=sound)
            return sid

        def suggested(session: str):
            return ask(ADA, "GET", f"/ui/api/sessions/{session}")["teamSuggestion"]

        def hints() -> dict:
            """What each row of her Library (not ticking) says of a team suggested for it, by its session's id."""
            return dict(ada.js("[...document.querySelectorAll('#sessions a.session-card')].map((a) => [decodeURIComponent(a.getAttribute('href').split('/').pop()),"
                               " ((a.querySelector('.session-suggest') || {}).textContent || '').replace(/^[\\s·]+/, '').trim()])") or [])
        review = from_phone("5e5e5e5e5e01", "Research review", ["Ada Example", "Grace Example", "Alan Example"])
        crit = from_phone("5e5e5e5e5e02", "Design crit", ["Grace Example", "Alan Example"])
        one = from_phone("5e5e5e5e5e03", "One-to-one", ["Ada Example", "Grace Example"])
        app.jobs.wait_idle(60)
        got = [suggested(x) for x in (review, crit, one)]
        check([((g or {}).get("team") or {}).get("id") for g in got] == [rid, rid, None] and [(g or {}).get("named") for g in got[:2]] == [2, 2],
              f"research for the two naming Grace and Alan, besides her, and nothing for one naming Grace alone ({got})")
        go(ada, "#/library", f"document.querySelectorAll('#sessions .session-suggest').length === 2 && document.querySelector(\"a.session-card[href='#/session/{one}']\") !== null")
        rows = hints()
        check([rows.get(x) for x in (review, crit, one)] == ["Suggested: research", "Suggested: research", ""], f"her Library's rows say so, the third nothing ({rows})")
        shot(ada, "suggested-in-library.png")
        go(ada, f"#/session/{review}", "document.querySelector('#suggest-words') !== null")
        said = (ada.text("#suggest-words"), ada.text("#suggest-move"), ada.text("#suggest-not"))
        check(said == ("Both people named are on research.", "Move to research", "Not this one"), f"its page says how many of the people named are on research ({said})")
        shot(ada, "suggested-meeting.png")
        go(ada, f"#/session/{crit}", "document.querySelector('#suggest-not') !== null")
        ada.click("#suggest-not")
        check(became(ada, "document.querySelector('#suggest .team-suggest') === null", 10), "Not this one takes it away from the page")
        check(suggested(crit) is None and suggested(review) is not None, "the server keeps it so, for that meeting alone")
        go(ada, "#/library", f"document.querySelectorAll('#sessions .session-suggest').length === 1")
        go(ada, f"#/session/{crit}", "document.querySelector('#suggest') !== null && document.querySelector('#move-btn') !== null")
        check(not became(ada, "document.querySelector('#suggest .team-suggest') !== null", 3), "opened again, it suggests nothing")

        print("24. Moving from a suggestion: from a meeting's page, and from her Library's select mode", flush=True)
        go(ada, f"#/session/{review}", "document.querySelector('#suggest-move') !== null")
        ada.click("#suggest-move")
        wait(ada, f"location.hash.startsWith('#/shared/{tkey}/') && document.querySelector('#session-access') !== null", timeout=20, what="its page in the team's library")
        check("Research review" in [s["title"] for s in team_sessions(ADA, rid)] and review not in own_ids(ADA), "Move to research puts it in research's library")
        check(not became(ada, "document.querySelector('#suggest .team-suggest') !== null", 3), "where nothing suggests it go anywhere")
        planning = from_phone("5e5e5e5e5e04", "Planning with the team", ["Grace Example", "Alan Example", "Somebody Else"])
        app.jobs.wait_idle(60)
        go(ada, "#/library", f"document.querySelector(\"a.session-card[href='#/session/{planning}'] .session-suggest\") !== null")
        ada.click("#pick-on")
        wait(ada, f"document.querySelector(\".pick-box[data-pick='{planning}']\") !== null && document.querySelector('#bulk-suggested') !== null", what="the boxes to tick")
        tick(ada, (one,))
        check(ada.js("document.querySelector('#bulk-suggested').disabled") is True, "Move to suggested teams is no use with only one with no team suggested ticked")
        tick(ada, (planning,))
        check(ada.js("document.querySelector('#bulk-suggested').disabled") is False, "and is there to use once one with a team suggested is")
        shot(ada, "bulk-suggested.png")
        ada.click("#bulk-suggested")
        done, refused = bar_said(ada)
        check(done == "1 session moved to research" and refused == ["“One-to-one”: No team is suggested for it."],
              f"the bar says one was moved to research, and why the other wasn't ({done!r}, {refused})")
        check("Planning with the team" in [s["title"] for s in team_sessions(ADA, rid)] and planning not in own_ids(ADA) and one in own_ids(ADA),
              "it is in research's library, and the other is still hers")
        ada.click("#pick-done")
        check(not ada.problems, f"Ada's pages' script raised nothing ({ada.problems})")
        check(not grace.problems, f"Grace's pages' script raised nothing ({grace.problems})")
    finally:
        chrome.close()
        for each in (server, solo_server):
            each.should_exit = True
        app.close()
        solo_app.close()
        shutil.rmtree(work, ignore_errors=True)
    print()
    print("Something came out wrong: " + "; ".join(failures) if failures else "All of it came out right.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
