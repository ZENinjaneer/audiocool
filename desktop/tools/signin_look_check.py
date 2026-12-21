"""Opens Keycloak's sign-in pages in a real browser and checks that they are in AudioCool's look
(the login theme deploy/keycloak/themes/audiocool): dark when nobody has chosen, and light when
the app's theme button chose it.

    .venv/bin/python tools/signin_look_check.py [--keycloak URL] [--realm NAME] [--start URL]
        [--shots DIR] [--chrome PATH] [--no-sign-up] [--refused-email ADDRESS]
        [--first-sign-in NAME --password-file FILE]... [--disabled NAME --disabled-password-file FILE]

By default the kind cluster's Keycloak (deploy/kind/env.sh: http://keycloak.audiocool.test:28481,
the realm audiocool); names ending in ``.test`` are sent to 127.0.0.1, as the kind harness publishes
them. Headless Chrome (muted), with a profile of its own made here and thrown away after. Each
page is looked at twice: as it comes, with nothing chosen and the system set to light (as
Chrome's DevTools emulate ``prefers-color-scheme``), when it is to be dark all the same; and with
light chosen (``ac-theme`` in the browser's localStorage, as the app's theme button keeps it) and
the system set to dark, when it is to be light. The theme's own script is run again for the
second (the page isn't loaded again, which some pages can't be). On the first page the choice to
follow the system (``system``) is tried too, with the system light and then dark. On each look
the check finds:

- the tab's title and the name above the form say AudioCool, beside the app's icon, and nothing a
  person sees or hears (the page's text, its title, labels, alternative texts, the words on its
  buttons) says "demo", or names the realm otherwise than as AudioCool;
- the page's language is English (``lang="en"``), and its script complained of nothing;
- the theme's own stylesheet (login/audiocool/css/audiocool.css) and script (js/theme.js) are
  loaded, the page is marked dark or light (``data-theme``) and PatternFly's dark class is on or
  off with it, and keycloak.v2's own choice from the system's setting isn't on the page;
- the page is in the app's colours: the page itself, the form's card, the text, the main button
  and its words, a link and an error, each the colour that desktop/audiocool_desktop/static/app.css
  gives the variable for it, dark and light (read from app.css here, not from the theme), in the
  app's fonts; each text against what is behind it at WCAG AA's 4.5:1 at least, and a field's
  edge against the card at 3:1;
- every request the page made went to Keycloak's own address, and none of them was for a font.

On the sign-in page the keyboard is taken through the form too: the field it is in has the ring
round it, and the button it comes to has the outline, both in the app's accent.

The pages, each reached as a person reaches it, with the browser's cookies cleared before each:

1. sign in: ``--start``, by default the sign-in of the realm's account console (which every realm
   has, so no client of AudioCool's is needed); on a cluster the app's own address does as well,
   whose proxy sends a browser that isn't signed in there;
2. sign in with a wrong password: a made-up name and password (nothing is changed);
3. sign up: the sign-up link of the sign-in page (``--no-sign-up`` where the realm takes none);
4. sign up refused (with ``--refused-email``, an address the realm turns away): the form sent with
   it, and the page saying why. Were it taken, a login would be made, which the check says;
5. the expired page: the sign-in form's address with a step of the sign-in that isn't the one
   it is at, as an old page sent again would have it;
6. a first sign-in (with ``--first-sign-in``, a login with a one-time password in
   ``--password-file``, as deploy/kind/login.sh add writes it; given again, another): the page
   that asks for a new password, or for a login that hasn't given its name and email yet, the
   page that asks for those, which comes first. The page is looked at and nothing is sent from
   it, so the one-time password still works after;
7. a login that is switched off (with ``--disabled`` and ``--disabled-password-file``);
8. the sign-out confirmation: the realm's sign-out address, with nobody's sign-in to end;
9. signed out: the page the confirmation's Sign out brings.

``--shots`` keeps a picture of every page in each, NN-PAGE-light.png and NN-PAGE-dark.png.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import secrets
import shutil
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

DESKTOP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from record_check import Chrome, Tab, make_wav  # noqa: E402

APP_CSS = DESKTOP / "audiocool_desktop" / "static" / "app.css"
#: The kind harness's Keycloak and realm (deploy/kind/env.sh).
KIND_KEYCLOAK, KIND_REALM = "http://keycloak.audiocool.test:28481", "audiocool"
#: The theme's own stylesheet, as Keycloak serves it (/resources/<version>/login/audiocool/...).
STYLESHEET = "/login/audiocool/css/audiocool.css"
APP_NAME = "AudioCool"
#: Where a page says what went wrong: under a field, or in a notice above the form.
SAID = "[id^='input-error-'] .kc-feedback-text, .pf-v5-c-alert .kc-feedback-text"


# ---- The app's colours, from app.css ----------------------------------------------------------


def _block(css: str, start: int) -> str:
    """The text inside the braces that open at or after ``start``."""
    open_at = css.index("{", start)
    depth = 0
    for i in range(open_at, len(css)):
        if css[i] == "{":
            depth += 1
        elif css[i] == "}":
            depth -= 1
            if depth == 0:
                return css[open_at + 1:i]
    raise ValueError("a block that doesn't end")


def _variables(block: str) -> dict[str, str]:
    block = re.sub(r"/\*.*?\*/", "", block, flags=re.S)
    return {name: " ".join(value.split()) for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;{}]+);", block)}


def app_variables(css: str) -> dict[str, dict[str, str]]:
    """The app's variables (app.css): ``light`` its first :root, ``dark`` that of its
    :root[data-theme="dark"] (the app's dark, chosen or by default), the light ones it doesn't
    change included."""
    light = _variables(_block(css, css.index(":root")))
    dark = dict(light, **_variables(_block(css, css.index(':root[data-theme="dark"]'))))
    return {"light": light, "dark": dark}


def rgb(colour: str) -> tuple[float, float, float, float]:
    """A colour as the browser computes it (``rgb(...)``, ``rgba(...)``, ``color(srgb ...)``) or
    as CSS writes it (``#rrggbb``): red, green, blue (0-255) and alpha (0-1)."""
    colour = colour.strip()
    if colour.startswith("#"):
        h = colour[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0
    found = re.fullmatch(r"rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?\s*\)", colour)
    if found:
        alpha = found.group(4) or "1"
        return (float(found.group(1)), float(found.group(2)), float(found.group(3)),
                float(alpha[:-1]) / 100 if alpha.endswith("%") else float(alpha))
    found = re.fullmatch(r"color\(srgb\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)(?:\s*/\s*([\d.]+))?\s*\)", colour)
    if found:
        return (float(found.group(1)) * 255, float(found.group(2)) * 255, float(found.group(3)) * 255, float(found.group(4) or 1))
    raise ValueError(f"not a colour this reads: {colour!r}")


def same_colour(a: str, b: str) -> bool:
    x, y = rgb(a), rgb(b)
    return all(abs(p - q) <= 1.0 for p, q in zip(x[:3], y[:3])) and abs(x[3] - y[3]) < 0.01


def ring(shadow: str) -> tuple[float, float]:
    """The ring a computed ``box-shadow`` draws round a field: its colour's alpha (0-1) and its
    spread in px; ``0, 0`` for ``none``. Only the first shadow is read. A shadow caught while
    its transition runs reads as a weaker or narrower ring than the one it comes to."""
    shadow = (shadow or "").strip()
    if not shadow or shadow == "none":
        return 0.0, 0.0
    lengths = re.findall(r"(-?[\d.]+)px", shadow)
    spread = float(lengths[3]) if len(lengths) >= 4 else 0.0
    alpha = 0.0 if shadow.startswith("transparent") else 1.0
    colour = re.match(r"[a-z-]+\([^)]*\)", shadow)
    if colour:
        found = (re.search(r"/\s*([\d.]+)(%?)\s*\)$", colour.group(0))
                 or re.fullmatch(r"rgba\([^,]+,[^,]+,[^,]+,\s*([\d.]+)(%?)\s*\)", colour.group(0)))
        if found:
            alpha = float(found.group(1)) / (100 if found.group(2) else 1)
    return alpha, spread


def over(colour: str, behind: str) -> tuple[float, float, float]:
    """``colour`` as it looks over ``behind`` (an opaque colour)."""
    r, g, b, a = rgb(colour)
    br, bg, bb, _ = rgb(behind)
    return r * a + br * (1 - a), g * a + bg * (1 - a), b * a + bb * (1 - a)


def contrast(fg: str, bg: str) -> float:
    """WCAG's contrast ratio of ``fg`` over ``bg`` (bg opaque)."""
    def luminance(c: tuple[float, float, float]) -> float:
        lin = [v / 255 / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    top, low = sorted((luminance(over(fg, bg)), luminance(rgb(bg)[:3])), reverse=True)
    return (top + 0.05) / (low + 0.05)


def fonts(value: str) -> list[str]:
    return [f.strip().strip("'\"").lower() for f in value.split(",") if f.strip()]


def realm_named(text: str, realm: str) -> list[str]:
    """Where ``text`` says "demo", or the realm's name otherwise than as AudioCool (a realm called
    audiocool may be shown under the app's name, never as its own), case aside. A name that is part
    of a domain or an address isn't the realm's (the sign-up form's words name the domains it takes,
    and a test cluster's, audiocool.test, has the realm's name in it)."""
    found = []
    for name in {"demo", realm.lower()}:
        for m in re.finditer(r"(?<![\w@.-])" + re.escape(name) + r"(?![\w-]|\.\w)", text, flags=re.I):
            if m.group(0) != APP_NAME or name == "demo":
                found.append(text[max(0, m.start() - 30):m.end() + 30].replace("\n", " "))
    return found


# ---- The browser ------------------------------------------------------------------------------


class WatchedTab(Tab):
    """A tab that writes down every request its pages make (the DevTools protocol's Network
    events): its address, its kind (Document, Stylesheet, Font, ...) and how it ended."""

    def __init__(self, ws_url: str):
        self.requests: dict[str, dict] = {}
        super().__init__(ws_url)
        self.call("Network.enable")

    def call(self, method: str, **params):
        self.next_id += 1
        self.ws.send(json.dumps({"id": self.next_id, "method": method, "params": params}))
        while True:
            message = json.loads(self.ws.recv(timeout=60))
            if message.get("id") == self.next_id:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message.get("result", {})
            event, p = message.get("method"), message.get("params", {})
            if event == "Network.requestWillBeSent":
                self.requests[p["requestId"]] = {"url": p["request"]["url"], "type": p.get("type", ""), "status": None}
            elif event == "Network.responseReceived" and p.get("requestId") in self.requests:
                self.requests[p["requestId"]]["status"] = p["response"].get("status")
            elif event == "Network.loadingFailed" and p.get("requestId") in self.requests:
                self.requests[p["requestId"]]["status"] = "failed: " + p.get("errorText", "")
            elif event == "Runtime.exceptionThrown":
                details = p["exceptionDetails"]
                self.problems.append(details.get("exception", {}).get("description") or details.get("text", "exception"))
            elif event == "Runtime.consoleAPICalled" and p["type"] == "error":
                self.problems.append(" ".join(str(a.get("value", a.get("description", ""))) for a in p["args"]))

    def full_shot(self, path: Path) -> None:
        """The whole page, not only what the window shows."""
        size = self.call("Page.getLayoutMetrics")["cssContentSize"]
        clip = {"x": 0, "y": 0, "width": size["width"], "height": size["height"], "scale": 1}
        path.write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png", clip=clip, captureBeyondViewport=True)["data"]))


def new_tab(chrome: Chrome) -> WatchedTab:
    request = urllib.request.Request(f"http://127.0.0.1:{chrome.port}/json/new?about:blank", method="PUT")
    page = json.load(urllib.request.urlopen(request))
    return WatchedTab(page["webSocketDebuggerUrl"])


#: What the page shows of itself, for the checks (one call): its words, the colours of its parts
#: as the browser computes them, and which part the keyboard is on.
LOOK_JS = r"""
(() => {
  const one = (s) => document.querySelector(s);
  const style = (e, pseudo) => e ? getComputedStyle(e, pseudo || null) : null;
  const colour = (s, p, pseudo) => { const e = one(s); return e ? style(e, pseudo)[p] : null; };
  const perceived = [document.title, document.body.innerText];
  for (const e of document.querySelectorAll('[alt], [title], [aria-label], [placeholder]'))
    for (const a of ['alt', 'title', 'aria-label', 'placeholder']) if (e.hasAttribute(a)) perceived.push(e.getAttribute(a));
  for (const e of document.querySelectorAll('input[type=submit], input[type=button]')) perceived.push(e.value);
  const button = one('#kc-login, #kc-logout, #kc-submit, #kc-form-buttons [type=submit]');
  const link = one('#kc-registration a, #kc-form-options a, #loginRestartLink, #kc-info-message a, #backToApplication');
  const field = one('.pf-v5-c-form-control:not(.pf-m-readonly)');
  const error = one('[id^="input-error"] .kc-feedback-text, .pf-v5-c-alert.pf-m-danger .pf-v5-c-alert__title');
  const hint = one('.ac-hint');
  const label = one('.pf-v5-c-form__label-text, .pf-v5-c-form__label');
  const brand = one('#kc-header-wrapper');
  const sheets = [...document.styleSheets].map((s) => { let rules = -1; try { rules = s.cssRules.length; } catch (e) {} return {href: s.href || '', rules}; });
  return {
    title: document.title, lang: document.documentElement.lang, dark: document.documentElement.classList.contains('pf-v5-theme-dark'),
    theme: document.documentElement.getAttribute('data-theme'),
    themeScript: [...document.scripts].some((s) => (s.src || '').split('?')[0].endsWith('/js/theme.js')),
    systemsChoice: [...document.scripts].some((s) => !s.src && s.textContent.includes('DARK_MODE_CLASS')),
    perceived: perceived.join('\n'), brand: brand ? brand.innerText.trim() : null,
    brandIcon: brand ? style(brand, '::before').backgroundImage : null,
    heading: (one('#kc-page-title') || {innerText: ''}).innerText.trim(),
    sheets,
    page: colour('body', 'backgroundColor'), card: colour('.pf-v5-c-login__main', 'backgroundColor'),
    text: colour('#kc-page-title', 'color'), brandText: brand ? style(brand).color : null,
    label: label ? style(label).color : null,
    button: button ? style(button).backgroundColor : null, buttonText: button ? style(button).color : null,
    link: link ? style(link).color : null, linkWhere: link ? (link.id || link.closest('[id]').id) : null,
    error: error ? style(error).color : null, errorText: error ? error.innerText.trim() : null,
    hint: hint ? style(hint).color : null, hintText: hint ? hint.innerText.trim() : null,
    fieldEdge: field ? style(field, '::before').borderTopColor : null, fieldBack: field ? style(field).backgroundColor : null,
    fieldText: field && field.querySelector('input') ? style(field.querySelector('input')).color : null,
    fonts: {body: style(document.body).fontFamily, heading: colour('#kc-page-title', 'fontFamily'),
            input: colour('input:not([type=hidden])', 'fontFamily'), button: button ? style(button).fontFamily : null},
  };
})()
"""


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--keycloak", default=KIND_KEYCLOAK, help=f"Keycloak's address (default: the kind cluster's, {KIND_KEYCLOAK})")
    p.add_argument("--realm", default=KIND_REALM, help=f"the realm (default: {KIND_REALM})")
    p.add_argument("--start", help="where a browser that isn't signed in is sent to the sign-in page (default: the realm's account console's sign-in)")
    p.add_argument("--shots", help="folder for pictures of the pages, light and dark")
    p.add_argument("--chrome", default=None, help="the browser to drive (default: google-chrome, chromium or chromium-browser on the PATH)")
    p.add_argument("--no-sign-up", action="store_true", help="the realm takes no sign-ups: don't look for its sign-up page")
    p.add_argument("--refused-email", help="an address the realm's sign-up turns away, to see the page that says so")
    p.add_argument("--first-sign-in", metavar="NAME", action="append",
                   help="a login with a one-time password, to see the page that asks for a new one (again for another)")
    p.add_argument("--password-file", type=Path, action="append",
                   help="the one-time password of each --first-sign-in, in the same order (login.sh add writes one)")
    p.add_argument("--disabled", metavar="NAME", help="a login that is switched off (login.sh off)")
    p.add_argument("--disabled-password-file", type=Path, help="the password of --disabled")
    args = p.parse_args()
    if len(args.first_sign_in or []) != len(args.password_file or []) or bool(args.disabled) != bool(args.disabled_password_file):
        p.error("each --first-sign-in goes with a --password-file, and --disabled with --disabled-password-file")
    binary = args.chrome or next((b for b in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser") if shutil.which(b)), None)
    if binary is None:
        print("No Chrome or Chromium on the PATH.", file=sys.stderr)
        return 2
    shots = Path(args.shots) if args.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    keycloak = args.keycloak.rstrip("/")
    origin = urllib.parse.urlsplit(keycloak)
    issuer = f"{keycloak}/realms/{urllib.parse.quote(args.realm)}"
    want = app_variables(APP_CSS.read_text(encoding="utf-8"))
    app_fonts = fonts(want["light"]["--font"])
    # (Read here, and only ever typed into the page: never printed.)
    first_passwords = [path.read_text(encoding="utf-8").removesuffix("\n") for path in args.password_file or []]
    disabled_password = args.disabled_password_file.read_text(encoding="utf-8").removesuffix("\n") if args.disabled_password_file else ""

    failures: list[str] = []

    def check(ok: bool, what: str) -> bool:
        print(("  ok   " if ok else "  FAIL ") + what, flush=True)
        if not ok:
            failures.append(what)
        return ok

    def start_url() -> str:
        if args.start:
            return args.start
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        return f"{issuer}/protocol/openid-connect/auth?" + urllib.parse.urlencode({
            "client_id": "account-console", "redirect_uri": f"{issuer}/account/", "response_type": "code", "scope": "openid",
            "state": secrets.token_urlsafe(12), "nonce": secrets.token_urlsafe(12),
            "code_challenge": challenge, "code_challenge_method": "S256"})

    work = Path(tempfile.mkdtemp(prefix="audiocool-signin-look-"))
    make_wav(work / "mic.wav", 0.5)
    switches = ("--host-resolver-rules=MAP *.test 127.0.0.1",) if any(
        (urllib.parse.urlsplit(u).hostname or "").endswith(".test") for u in (keycloak, args.start or "")) else ()
    chrome = Chrome(work / "mic.wav", work / "profile", binary, switches=switches)
    tab = new_tab(chrome)
    tab.size(1280, 860)

    def settled(expression: str, what: str, timeout: float = 30.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                value = tab.js(f"document.readyState === 'complete' && ({expression})")
            except (RuntimeError, TimeoutError):
                value = None
            if value:
                return value
            time.sleep(0.2)
        raise TimeoutError(f"waited {timeout:.0f} s for {what} (at {tab.js('location.href')})")

    def go(url: str, expression: str, what: str) -> None:
        tab.js("window.lookCheckLeaving = true")
        tab.call("Page.navigate", url=url)
        settled(f"!window.lookCheckLeaving && ({expression})", what)

    def send(selector: str, expression: str, what: str) -> None:
        """Clicks what sends the page's form, and waits for the page it brings."""
        tab.js("window.lookCheckLeaving = true")
        tab.click(selector)
        settled(f"!window.lookCheckLeaving && ({expression})", what)

    def fill(selector: str, text: str) -> None:
        tab.js(f"document.querySelector({selector!r}).value = ''")
        tab.click(selector)
        tab.type(text)

    def fresh() -> None:
        """A browser as if nobody had used it: no cookies, nothing of the last page's requests, the
        system set to light (which the pages are to pay no heed to unless asked)."""
        tab.call("Network.clearBrowserCookies")
        tab.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "light"}])
        tab.requests.clear()
        tab.problems.clear()

    def choose(choice: str | None) -> None:
        """The app's theme button's choice (None: nothing chosen) kept in the page's localStorage,
        and the theme's own script run again to take it, as a page loaded with it would (fetched
        again, at an address of its own, so that the browser's cache answers nothing of it)."""
        ran = tab.js(f"(() => {{ const c = {json.dumps(choice)}; if (c === null) localStorage.removeItem('ac-theme');"
                     " else localStorage.setItem('ac-theme', c);"
                     " const s = [...document.scripts].find((e) => (e.src || '').split('?')[0].endsWith('/js/theme.js'));"
                     " if (!s) return -1; const again = document.createElement('script');"
                     " again.onload = again.onerror = () => { window.lookCheckThemeRan = (window.lookCheckThemeRan || 0) + 1; };"
                     " again.src = s.src.split('?')[0] + '?look-check-again=' + Date.now(); document.head.appendChild(again);"
                     " return window.lookCheckThemeRan || 0; })()")
        if ran >= 0:  # (its request ended, before the page's requests are looked at)
            settled(f"(window.lookCheckThemeRan || 0) > {ran}", "the theme's script run again")

    def shown(dark: bool, what: str) -> None:
        settled(f"document.documentElement.classList.contains('pf-v5-theme-dark') === {'true' if dark else 'false'}"
                f" && document.documentElement.getAttribute('data-theme') === {'dark' if dark else 'light'!r}", what)

    def scheme(dark: bool) -> None:
        """Dark: the page as it came, with nothing chosen and the system light. Light: light chosen,
        with the system dark."""
        if dark:
            tab.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "light"}])
            if tab.js("localStorage.getItem('ac-theme')") is not None:
                choose(None)
            shown(True, "the page dark, with nothing chosen and the system light")
        else:
            tab.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "dark"}])
            choose("light")
            shown(False, "the page light, with light chosen and the system dark")

    def follows_the_system(name: str) -> None:
        """The choice to follow the system: light with the system light, dark with it dark, as it
        changes, and then nothing chosen again (dark)."""
        tab.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "light"}])
        choose("system")
        try:
            shown(False, "the page light, following the system's light")
            check(True, f"{name}: with the system's own setting chosen, the page is light with the system light")
        except TimeoutError as e:
            check(False, f"{name}: with the system's own setting chosen, the page is light with the system light ({e})")
        tab.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "dark"}])
        try:
            shown(True, "the page dark, following the system's dark")
            check(True, f"{name}: ... and dark once the system is dark")
        except TimeoutError as e:
            check(False, f"{name}: ... and dark once the system is dark ({e})")
        tab.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "light"}])
        choose(None)
        shown(True, "the page dark again, with nothing chosen")

    pages = 0

    def look(name: str, *, focus: bool = False) -> None:
        """The checks of one page, light and then dark, and its pictures."""
        nonlocal pages
        pages += 1
        for dark in (True, False):
            mode = "dark" if dark else "light"
            scheme(dark)
            time.sleep(0.15)  # (the transitions of the fields' edges)
            seen = tab.js(LOOK_JS)
            colours = want[mode]
            where = f"{name} ({mode})"
            print(f"{where}: {tab.js('location.pathname')}", flush=True)
            check(APP_NAME in seen["title"], f"{where}: the tab's title says {APP_NAME} ({seen['title']!r})")
            check(seen["brand"] == APP_NAME and "img/icon.svg" in (seen["brandIcon"] or ""),
                  f"{where}: the name above the form is {APP_NAME}, beside the app's icon ({seen['brand']!r})")
            check(bool(seen["heading"]), f"{where}: the page has its heading ({seen['heading']!r})")
            named = realm_named(seen["perceived"], args.realm)
            check(not named, f"{where}: nothing a person sees names the realm or says demo" + (f" (it does: {named})" if named else ""))
            check(seen["lang"] == "en", f"{where}: the page's language is English (lang={seen['lang']!r})")
            check(seen["dark"] == dark, f"{where}: PatternFly's colours are the {mode} ones (pf-v5-theme-dark {'on' if dark else 'off'})")
            check(seen["themeScript"] and seen["theme"] == mode, f"{where}: the theme's script marked the page {mode} (data-theme={seen['theme']!r})")
            check(not seen["systemsChoice"], f"{where}: keycloak.v2's own choice from the system's setting isn't on the page")
            ours = [s for s in seen["sheets"] if s["href"].split("?")[0].endswith(STYLESHEET)]
            check(bool(ours) and ours[0]["rules"] > 0, f"{where}: the theme's stylesheet is loaded ({ours[0]['href'] if ours else 'none'})")
            for part, value, variable in (("the page", seen["page"], "--bg"), ("the card", seen["card"], "--bg-elev"),
                                          ("the heading", seen["text"], "--text"), ("the name above the form", seen["brandText"], "--text"),
                                          ("the main button", seen["button"], "--accent"), ("the main button's words", seen["buttonText"], "--on-accent"),
                                          ("a link" + (f" ({seen['linkWhere']})" if seen["linkWhere"] else ""), seen["link"], "--accent-text"),
                                          ("the error", seen["error"], "--err"), ("the hint", seen["hint"], "--muted")):
                if value is None:
                    continue
                check(same_colour(value, colours[variable]), f"{where}: {part} is the app's {variable} {colours[variable]} ({value})")
            card = seen["card"] or colours["--bg-elev"]
            for part, value, least in (("the heading", seen["text"], 4.5), ("a label", seen["label"], 4.5), ("a link", seen["link"], 4.5),
                                       ("the error", seen["error"], 4.5), ("the hint", seen["hint"], 4.5), ("a field's edge", seen["fieldEdge"], 3.0)):
                if value is not None:
                    ratio = contrast(value, card)
                    check(ratio >= least, f"{where}: {part} against the card {ratio:.1f}:1 (at least {least}:1)")
            if seen["button"] and seen["buttonText"]:
                ratio = contrast(seen["buttonText"], seen["button"])
                check(ratio >= 4.5, f"{where}: the main button's words against it {ratio:.1f}:1 (at least 4.5:1)")
            if seen["fieldText"] and seen["fieldBack"]:
                back = "rgb(%d, %d, %d)" % tuple(round(v) for v in over(seen["fieldBack"], card))
                ratio = contrast(seen["fieldText"], back)
                check(ratio >= 4.5, f"{where}: what is typed against its field {ratio:.1f}:1 (at least 4.5:1)")
            for part, value in seen["fonts"].items():
                if value is not None:
                    check(fonts(value) == app_fonts, f"{where}: the {part}'s font is the app's ({value})")
            if shots:
                tab.full_shot(shots / f"{pages:02d}-{name}-{mode}.png")
            if focus:
                keyboard(where, colours)
        # Nothing chosen again, for the next page, which is to come dark of itself.
        tab.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "light"}])
        choose(None)
        shown(True, f"{name} dark again, with nothing chosen")
        if pages == 1:
            follows_the_system(name)
        others = sorted({r["url"] for r in tab.requests.values() if r["type"] != "Document" and not r["url"].startswith("data:")
                         and urllib.parse.urlsplit(r["url"])[:2] != origin[:2]})
        check(not others, f"{name}: every request of the page went to Keycloak's own address" + (f" (not: {others})" if others else ""))
        loaded_fonts = sorted({r["url"] for r in tab.requests.values() if r["type"] == "Font"})
        check(not loaded_fonts, f"{name}: no font was loaded" + (f" ({loaded_fonts})" if loaded_fonts else ""))
        failed = sorted({f"{r['url']} ({r['status']})" for r in tab.requests.values()
                         if r["type"] in ("Stylesheet", "Script", "Image") and r["status"] not in (200, 304)})
        check(not failed, f"{name}: every stylesheet, script and picture of the page came" + (f" (not: {failed})" if failed else ""))
        check(not tab.problems, f"{name}: the page's script complained of nothing" + (f" ({tab.problems})" if tab.problems else ""))

    def keyboard(where: str, colours: dict) -> None:
        """The keyboard through the sign-in form from the top of the page, as a person who
        clicked beside the name and pressed Tab: the ring round the field it is in, and the
        outline on the button it comes to."""
        tab.js("document.activeElement && document.activeElement.blur()")
        # A click on the name (nothing there takes focus) is where Tab starts from.
        x, y = tab.js("(() => { const r = document.querySelector('#kc-header-wrapper').getBoundingClientRect();"
                      " return [r.left + r.width / 2, r.top + r.height / 2]; })()")
        for kind in ("mousePressed", "mouseReleased"):
            tab.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)
        came_to_field = False
        for _ in range(12):
            for kind in ("keyDown", "keyUp"):
                tab.call("Input.dispatchKeyEvent", type=kind, key="Tab", code="Tab", windowsVirtualKeyCode=9)
            at = tab.js("(() => { const e = document.activeElement; return e ? (e.id || e.tagName) : ''; })()")
            if at == "username":
                came_to_field = True
                # The ring grows in over a moment (a transition): read it once it has stopped changing.
                deadline, shadow = time.monotonic() + 2, None
                while True:
                    time.sleep(0.1)
                    before, shadow = shadow, tab.js("getComputedStyle(document.activeElement.closest('.pf-v5-c-form-control')).boxShadow")
                    if shadow == before or time.monotonic() > deadline:
                        break
                alpha, spread = ring(shadow)
                edge = tab.js("getComputedStyle(document.activeElement.closest('.pf-v5-c-form-control'), '::before').borderTopColor")
                check(alpha > 0.1 and spread >= 2 and same_colour(edge, colours["--accent"]),
                      f"{where}: the field the keyboard is in has the accent's edge and a ring ({edge}; {shadow})")
            if at == "kc-login":
                check(came_to_field, f"{where}: the keyboard came to the username field before the button")
                outline = tab.js("(() => { const s = getComputedStyle(document.activeElement); return [s.outlineStyle, s.outlineWidth, s.outlineColor]; })()")
                check(outline[0] == "solid" and float(outline[1].rstrip("px") or 0) >= 2 and same_colour(outline[2], colours["--accent"]),
                      f"{where}: the button the keyboard is on has the app's outline ({' '.join(outline)})")
                break
        else:
            check(False, f"{where}: the keyboard came to the Sign in button")
        tab.js("document.activeElement && document.activeElement.blur()")

    try:
        # 1. Sign in.
        print("Sign in", flush=True)
        fresh()
        go(start_url(), "!!document.querySelector('#kc-form-login')", "the sign-in page")
        signin_at = tab.js("location.href")
        look("sign-in", focus=True)

        # 2. A wrong password.
        print("A wrong password", flush=True)
        fill("#username", "look-check-" + secrets.token_hex(4))
        fill("#password", secrets.token_urlsafe(12))
        send("#kc-login", "!!document.querySelector('#kc-form-login')", "the sign-in page saying the password was wrong")
        check(bool(tab.text(SAID)), f"wrong password: the page says so ({tab.text(SAID)!r})")
        look("wrong-password")

        # 3. Sign up, and 4. turned away.
        fresh()
        go(start_url(), "!!document.querySelector('#kc-form-login')", "the sign-in page")
        has_sign_up = tab.js("!!document.querySelector('#kc-registration a')")
        if args.no_sign_up:
            print("Sign up: not looked for (--no-sign-up)", flush=True)
        elif check(has_sign_up, "the sign-in page has a way to sign up"):
            print("Sign up", flush=True)
            send("#kc-registration a", "!!document.querySelector('#kc-register-form')", "the sign-up page")
            look("sign-up")
            if args.refused_email:
                print("Sign up, turned away", flush=True)
                username = "look-check-" + secrets.token_hex(4)
                password = secrets.token_urlsafe(16)
                for field in tab.js("[...document.querySelectorAll('#kc-register-form input')]"
                                    ".filter((e) => ['text', 'email', 'password'].includes(e.type) && e.id).map((e) => e.id)"):
                    fill(f"#{field}", {"email": args.refused_email, "username": username, "firstName": "Look", "lastName": "Check",
                                       "password": password, "password-confirm": password}.get(field, "look-check"))
                send("#kc-form-buttons [type=submit]", "true", "the page after signing up")
                kept_out = tab.js("!!document.querySelector('#kc-register-form')")
                check(kept_out, f"sign up refused: the realm didn't take {args.refused_email}"
                      + ("" if kept_out else f" (it made the login {username}: switch it off, or delete it)"))
                if kept_out:
                    said = tab.text("#input-error-email .kc-feedback-text") or tab.text(SAID)
                    check(bool(said), f"sign up refused: the page says why ({said!r})")
                    look("sign-up-refused")

        # 5. The expired page.
        print("The expired page", flush=True)
        fresh()
        go(start_url(), "!!document.querySelector('#kc-form-login')", "the sign-in page")
        action = tab.js("document.querySelector('#kc-form-login').action")
        stale = re.sub(r"execution=[^&]*", "execution=00000000-0000-0000-0000-000000000000", action)
        go(stale, "!!document.querySelector('#loginRestartLink')", "the page saying the page has expired")
        look("expired")

        # 6. A first sign-in: the page that asks for a new password (or, for a login that has
        # never given its name and email, the one that asks for those first).
        for name, password in zip(args.first_sign_in or [], first_passwords):
            print(f"A first sign-in ({name})", flush=True)
            fresh()
            go(start_url(), "!!document.querySelector('#kc-form-login')", "the sign-in page")
            fill("#username", name)
            fill("#password", password)
            send("#kc-login", "true", "the page after the one-time password")
            if tab.js("!!document.querySelector('#password-new')"):
                check(True, f"first sign-in: {name} is asked for a new password")
                look("new-password")
            elif tab.js("!!document.querySelector('#kc-update-profile-form')"):
                check(True, f"first sign-in: {name} is asked for their name and email (the new password comes after)")
                look("first-profile")
            else:
                check(False, f"first sign-in: {name} is asked for a new password, or their name and email ({tab.text(SAID)!r})")

        # 7. A login switched off.
        if args.disabled:
            print("A login switched off", flush=True)
            fresh()
            go(start_url(), "!!document.querySelector('#kc-form-login')", "the sign-in page")
            fill("#username", args.disabled)
            fill("#password", disabled_password)
            send("#kc-login", "true", "the sign-in page saying the login is off")
            check(bool(tab.text(SAID)), f"switched off: the page says {args.disabled} can't sign in ({tab.text(SAID)!r})")
            look("switched-off")

        # 8. The sign-out confirmation.
        print("The sign-out confirmation", flush=True)
        fresh()
        go(f"{issuer}/protocol/openid-connect/logout", "!!document.querySelector('#kc-logout')", "the sign-out confirmation")
        look("sign-out")

        # 9. Signed out: the page its Sign out brings, with no application to go back to.
        print("Signed out", flush=True)
        send("#kc-logout", "!!document.querySelector('#kc-info-message')", "the page saying the sign-out is done")
        look("signed-out")
    finally:
        chrome.close()
        shutil.rmtree(work, ignore_errors=True)

    print(f"{pages} pages looked at, light and dark" + (f"; pictures in {shots}" if shots else ""))
    print("Something came out wrong: " + "; ".join(failures) if failures else "All of it came out right.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
