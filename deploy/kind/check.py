"""The sign-in checks of the kind cluster, from outside it, with real requests (check.sh runs it).

Opens AudioCool as a browser would, at its published port on 127.0.0.1, by its invented name:
without signing in, as each of the test realm's people, and with a forged session cookie. Then
it checks that people are kept apart through the whole stack: ada and grace each send a meeting
from their phone's own code, and each sees only their own, by page, phone code, agent token and
command-line token; admin rights come with the browser's sign-in only; mallory gets nothing.
Two sign-in pages begun at once both sign ada in, each with a cookie of its own kept a day, and
the sign-in page's Remember me keeps her sign-in a week (sign_in_pages()). Then teams, the realm's groups that AudioCool changes through Keycloak's admin API (teams()),
and a meeting shared by its owner, with a person and with a team, and opened by an admin
(shared()), and Keycloak's admin API as the realm's people can reach it, which changes none of the
groups that matter for them (guarded()). Last, ada signs out, and her browser is asked for a
password again (Keycloak's session ended with the proxy's), and grace, signing in next on it, has
her own space. Only Python's standard library; the names *.audiocool.test are sent to 127.0.0.1
here.

With pairing off (up.sh --no-pairing, or app.pairing false in a values file; check.sh passes
--pairing as the server's settings have it, and without it the server's word is taken), nobody
is given a pairing code or makes one, an admin neither, and the phone's API lets nobody in: the
proxy answers it 401 for whoever hasn't signed in, and the server answers 403 with its words for
whatever passes the proxy (a command-line token, a signed-in browser). Ada and grace then make
their meetings with their pages' import instead of their phones.

    python3 -I check.py --state DIR --app http://audiocool.audiocool.test:28480 \\
        --issuer http://keycloak...:28481/realms/audiocool --clip desktop/tests/data/jfk.m4a
    python3 -I check.py ... --copied ID [--copied ID ...]     (after check-copy-in.sh)
    python3 -I check.py ... --meeting MEETING.wav [--speakers N]   (check-gpu.sh MEETING.wav)

--meeting checks only the engine that tells voices apart (up.sh --gpu --pandemonium, or --hybrid;
--speaker-model says which, Pandemonium by default): that the server offers it as the model that
tells voices apart, and that it tells apart more than one voice in a recording of several people,
sent as ada's command-line token would send it (an open recording, such as an excerpt of the AMI
corpus: never kept in the repository). The hybrid engine then transcribes it too, speaker by
speaker, where people talk at once as well.

Without a cluster, --local DESKTOP starts that folder's server on this machine with sign-in on,
keys of its own and tokens made here as the proxy and the realm would hand them on, and runs
the checks that need neither Keycloak nor the proxy (local.py), so that the checks themselves
are known to work:

    PYTHONPATH=<PyJWT and cryptography> desktop/.venv/bin/python deploy/kind/check.py \\
        --local desktop --clip desktop/tests/data/jfk.m4a [--pairing off]
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import http.cookiejar
import json
import re
import secrets
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

_getaddrinfo = socket.getaddrinfo


def _local(host, *args, **kwargs):
    if isinstance(host, str) and host.endswith(".audiocool.test"):
        host = "127.0.0.1"
    return _getaddrinfo(host, *args, **kwargs)


socket.getaddrinfo = _local


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Browser:
    """Cookies, and redirects followed one at a time so that each can be looked at."""

    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), NoRedirect)
        self.trail: list[str] = []

    def one(self, url: str, data: dict | None = None, headers: dict | None = None, body: bytes | None = None,
            method: str | None = None):
        """One request: a form (data), or a body as it is; no redirect followed."""
        if data is not None:
            body = urllib.parse.urlencode(data).encode()
        req = urllib.request.Request(url, data=body, method=method, headers={"User-Agent": "audiocool-kind-check", **(headers or {})})
        try:
            r = self.opener.open(req, timeout=30)
            return r.status, dict(r.headers), r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read().decode("utf-8", "replace")

    def go(self, url: str, data: dict | None = None, hops: int = 15):
        """Follows redirects from url; the last answer (status, headers, body) and where it was."""
        for _ in range(hops):
            status, headers, body = self.one(url, data)
            self.trail.append(f"{status} {url.split('?')[0]}")
            location = headers.get("Location") or headers.get("location")
            if status in (301, 302, 303, 307, 308) and location:
                url, data = urllib.parse.urljoin(url, location), None
                continue
            return status, headers, body, url
        raise RuntimeError("too many redirects: " + " -> ".join(self.trail))


def sign_in(app: str, user: str, password: str):
    """Opens the app, signs in at Keycloak's form, and returns where that ended."""
    b = Browser()
    status, _, body, url = b.go(app + "/")
    form = re.search(r'<form[^>]+id="kc-form-login"[^>]+action="([^"]+)"', body)
    if status != 200 or form is None:
        raise RuntimeError(f"no sign-in form for {user} (got {status} at {url}): " + " -> ".join(b.trail))
    status, headers, body, url = b.go(html.unescape(form.group(1)), {"username": user, "password": password, "credentialId": ""})
    return b, status, body, url


def read_logins(path: Path) -> list:
    """The logins of a logins file, as fill-realm.py reads them for the realm (by its path:
    python -I puts no folder on the path)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("audiocool_kind_fill_realm", Path(__file__).with_name("fill-realm.py"))
    fill_realm = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = fill_realm  # (its dataclass looks itself up there as it is made)
    spec.loader.exec_module(fill_realm)
    return fill_realm.read_logins(path)


RESULTS: list[tuple[bool, str]] = []
#: What the server answers on the phone's API where pairing is off (server.py's PAIRING_OFF).
PAIRING_OFF = "pairing with a phone is off on this server"


def check(ok: bool, what: str) -> None:
    RESULTS.append((ok, what))
    print(f"{'ok  ' if ok else 'FAIL'} {what}", flush=True)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--clip", type=Path, help="a public-domain recording (desktop/tests/data/jfk.m4a): needed but for --copied and --make-library")
    p.add_argument("--state", type=Path, help="(the cluster) the folder of the test realm's passwords")
    p.add_argument("--app", help="(the cluster) where AudioCool is, e.g. http://audiocool.audiocool.test:28480")
    p.add_argument("--issuer", help="(the cluster) the test realm's issuer")
    p.add_argument("--logins", type=Path, help="(the cluster) the logins file up.sh gave the realm (env.sh's LOGINS): each signs in too")
    p.add_argument("--copied", metavar="ID", action="append",
                   help="(the cluster) only check that ada has the meeting of this id, copied in, and grace hasn't")
    p.add_argument("--local", type=Path, metavar="DESKTOP",
                   help="no cluster: start the server of this desktop/ folder here, with sign-in on and keys of its own, "
                        "and check what needs neither Keycloak nor the proxy (local.py)")
    p.add_argument("--make-library", type=Path, metavar="DIR",
                   help="only make up a single-user library in DIR (home/ and library/) and print its meetings' ids")
    p.add_argument("--meeting", type=Path, metavar="WAV",
                   help="(the cluster, up.sh --gpu --pandemonium) only check that Pandemonium tells apart the voices of this "
                        "recording of several people (an open one, e.g. an excerpt of the AMI corpus)")
    p.add_argument("--speakers", type=int, metavar="N", help="with --meeting: how many people speak in it, to say beside what was found")
    p.add_argument("--speaker-model", default="pandemonium", choices=sorted(SPEAKER_MODELS),
                   help="with --meeting: the engine expected to tell the voices apart (default: pandemonium)")
    p.add_argument("--pairing", choices=("on", "off"),
                   help="whether the server was told to pair phones (check.sh: as its AUDIOCOOL_PAIRING has it; with --local, "
                        "the server started here is told so); without it, the cluster's server's word is taken")
    args = p.parse_args()
    if args.make_library:
        print(" ".join(made_up_library(args.make_library)))
        return 0
    if args.meeting and not args.meeting.is_file():
        p.error(f"--meeting {args.meeting}: there is no such file")
    if not args.copied and not args.clip and not args.meeting:
        p.error("--clip is needed")
    if args.local:
        # local.py, by its path (python -I puts no folder on the path): it needs PyJWT and
        # cryptography, for tokens of its own, which the cluster's checks don't.
        import importlib.util

        spec = importlib.util.spec_from_file_location("audiocool_kind_local", Path(__file__).with_name("local.py"))
        local = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(local)
        return local.run_local(args.local, args.clip.read_bytes(), sys.modules[__name__], pairing=args.pairing != "off")
    if not (args.state and args.app and args.issuer):
        p.error("--state, --app and --issuer are needed (or --local)")
    app, issuer = args.app.rstrip("/"), args.issuer.rstrip("/")
    password = {u: (args.state / f"{u}-password").read_text().strip() for u in ("ada", "grace", "mallory")}
    if args.copied:
        copied(app, lambda user: cli_token(issuer, user, password[user]), args.copied)
        return summary()
    if args.meeting:
        told_apart(app, lambda: cli_token(issuer, "ada", password["ada"]), args.meeting, args.speakers, args.speaker_model)
        return summary()

    # Nobody signed in.
    b = Browser()
    status, headers, _ = b.one(app + "/")
    location = headers.get("Location", "")
    check(status in (302, 303) and (location.startswith(issuer + "/protocol/openid-connect/auth") or "/oauth2/" in location),
          f"without signing in, / sends one to sign in ({status} -> {location.split('?')[0]})")
    status, _, body, url = b.go(app + "/")
    check(status == 200 and 'id="kc-form-login"' in body and url.startswith(issuer),
          f"... and that is Keycloak's sign-in page ({' -> '.join(b.trail)})")
    status, _, _ = Browser().one(app + "/ui/api/sessions")
    check(status == 401, f"without signing in, the page's API answers 401, not a page ({status})")
    status, _, _ = Browser().one(app + "/static/app.js")
    check(status in (302, 303, 401, 403), f"without signing in, the page's script is not handed out ({status})")
    # (The phone's API without a code is checked once the server has said whether it pairs phones: phone_unsigned.)
    status, headers, body = Browser().one(app + "/mcp", body=b"{}", headers={"Content-Type": "application/json"}, method="POST")
    check(status == 401 and "Location" not in headers, f"without a token, /mcp passes the proxy and the server answers 401 ({status})")
    for path in ("/healthz", "/readyz"):
        status, headers, body = Browser().one(app + path)
        check(status == 200 and '"ok":true' in body.replace(" ", ""), f"{path} passes the proxy unsigned-in and the server is {path[1:]} ({status} {body.strip()})")
    forged = Browser()
    forged.jar.set_cookie(http.cookiejar.Cookie(0, "_oauth2_proxy", "forged|123|abc", None, False, urllib.parse.urlsplit(app).hostname, False, False,
                                                "/", True, False, None, False, None, None, {}))
    status, headers, _ = forged.one(app + "/")
    check(status in (302, 303), f"a forged session cookie is sent to sign in ({status})")
    status, _, _ = Browser().one(app + "/", headers={"Authorization": "Bearer not.a.token"})
    check(status in (302, 303, 401, 403), f"a made-up bearer token gets nothing ({status})")

    # The people of the test realm.
    browsers: dict[str, Browser] = {}
    for user, allowed in (("ada", True), ("grace", True), ("mallory", False)):
        b, status, body, url = sign_in(app, user, password[user])
        browsers[user] = b
        if allowed:
            check(status == 200 and "<title>AudioCool Desktop</title>" in body and url.startswith(app),
                  f"{user} (in /audiocool-users) signs in and gets the app's page ({' -> '.join(b.trail)})")
            status, _, _ = b.one(app + "/ui/api/info", headers={"X-AudioCool": "1"})
            check(status == 200, f"{user}'s page can use its API ({status})")
        else:
            check(status == 403 and "<title>AudioCool Desktop</title>" not in body,
                  f"{user} (not in the groups) is refused after signing in ({' -> '.join(b.trail)})")
            status, _, _ = b.one(app + "/ui/api/info", headers={"X-AudioCool": "1"})
            check(status in (401, 403), f"... and {user}'s session gets nothing from the API ({status})")
    pairing = pairs_phones(app, browsers["ada"], args.pairing)
    phone_unsigned(app, pairing)

    # The logins of the logins file: each signs in through the browser as itself, an admin or not
    # as the file says.
    for login in read_logins(args.logins) if args.logins else []:
        b, status, body, url = sign_in(app, login.username, login.password)
        check(status == 200 and "<title>AudioCool Desktop</title>" in body and url.startswith(app),
              f"{login.username} (a login of {args.logins.name}) signs in and gets the app's page ({' -> '.join(b.trail)})")
        status, _, body = b.one(app + "/ui/api/info", headers={"X-AudioCool": "1"})
        signed = (json.loads(body).get("signedIn") or {}) if status == 200 else {}
        check(signed.get("username") == login.username and (signed.get("admin") is True) == login.admin,
              f"... as {login.username}, {'an admin' if login.admin else 'not an admin'}"
              f" ({status}: {signed.get('username')!r}, admin {signed.get('admin')!r})")

    # A wrong password stays at Keycloak.
    b, status, body, url = sign_in(app, "grace", "wrong-" + password["grace"])
    check(url.startswith(issuer) and "<title>AudioCool Desktop</title>" not in body, f"a wrong password stays at Keycloak ({status})")
    sign_in_pages(app, password, browsers["ada"])

    sid, word = kept_apart(app, browsers, lambda user: cli_token(issuer, user, password[user]), args.clip.read_bytes(), pairing)
    teams(app, issuer, browsers, lambda user: cli_token(issuer, user, password[user]), args.state / "teams-client-secret")
    shared(app, browsers, lambda user: cli_token(issuer, user, password[user]), args.clip.read_bytes())
    guarded(issuer, password, (args.state / "keycloak-admin").read_text().strip())
    signed_out(app, issuer, browsers["ada"], password, sid, word)
    return summary()


def pairs_phones(app: str, b: Browser, told: str | None) -> bool:
    """Whether the server pairs phones, as its page is told (``pairing`` of /ui/api/info, through
    ``b``, signed in; a server that says nothing of it pairs them), and that it is as the chart
    was told (``told``: --pairing, on or off) where that is given."""
    status, _, body = b.one(app + "/ui/api/info", headers={"X-AudioCool": "1"})
    said = (json.loads(body).get("pairing") is not False) if status == 200 else None
    if told is None:
        return said is not False
    check(said is (told == "on"), f"the server {'pairs phones' if told == 'on' else 'pairs no phone'}, as the chart was told "
                                  f"(pairing {told}; its page is told {'nothing' if said is None else 'pairing ' + ('on' if said else 'off')})")
    return told == "on"


def phone_unsigned(app: str, pairing: bool) -> None:
    """The phone's API with no code and no sign-in. Where phones pair, it passes the proxy and the
    server answers 401, saying what it wants; where pairing is off, the proxy answers 401 itself,
    as for any API route nobody signed in to, and the server never sees it."""
    status, headers, body = Browser().one(app + "/api/v1/ping")
    if pairing:
        check(status == 401 and "Location" not in headers and "Authorization: Bearer" in body,
              f"without a code, the phone's API passes the proxy and the server answers 401 ({status} {body.strip()[:80]})")
    else:
        check(status == 401 and "Location" not in headers and "Authorization: Bearer" not in body and PAIRING_OFF not in body,
              f"pairing off: without a sign-in, the phone's API doesn't pass the proxy, which answers 401 itself ({status} {body.strip()[:80]})")


def csrf_cookies(b: Browser) -> list:
    """The proxy's cookies of the sign-ins b has begun (one for each, by the chart's
    --cookie-csrf-per-request)."""
    return [c for c in b.jar if c.name.startswith("_oauth2_proxy") and "csrf" in c.name]


def sign_in_pages(app: str, password: dict[str, str], unticked: Browser) -> None:
    """A sign-in page left open, or two begun at once (two tabs): each sign-in has a cookie of
    its own at the proxy, kept a day (the chart's oauth2Proxy.cookieCsrfExpire), so the older of
    two pages still signs ada in, and the newer one too. With the proxy's default, one cookie for
    15 minutes, the page begun second put out the first, and a page left open overnight was
    answered 403. Then the realm's Remember me (login.sh remember): ticked, Keycloak's cookie of
    the sign-in lasts the week a sign-in may; without it (``unticked``, ada's first sign-in) it
    goes when the browser closes."""
    b = Browser()
    status, _, first, _ = b.go(app + "/")
    kept = csrf_cookies(b)
    hours = [round(((c.expires or 0) - time.time()) / 3600, 1) for c in kept]
    check(len(kept) == 1 and hours[0] > 23,
          f"a sign-in page's cookie at the proxy is kept a day ({[c.name for c in kept]}, {hours} hours left)")
    status, _, _, second = b.go(app + "/")
    check(len(csrf_cookies(b)) == 2, f"... and a second sign-in page, begun beside it, has a cookie of its own ({len(csrf_cookies(b))} cookies)")
    form = re.search(r'<form[^>]+id="kc-form-login"[^>]+action="([^"]+)"', first)
    if form is None:
        check(False, f"... the first sign-in page has Keycloak's form ({status} -> {' -> '.join(b.trail)})")
        return
    status, _, body, url = b.go(html.unescape(form.group(1)), {"username": "ada", "password": password["ada"], "credentialId": ""})
    check(status == 200 and "<title>AudioCool Desktop</title>" in body and url.startswith(app),
          f"ada signs in at the first of the two and gets the app's page, not 403 ({' -> '.join(b.trail[-4:])})")
    # The second page, as Keycloak's own script has a tab do once another has signed in: its
    # address again, which Keycloak, signed in by then, answers straight back to the proxy.
    status, _, body, url = b.go(second)
    check(status == 200 and "<title>AudioCool Desktop</title>" in body and url.startswith(app),
          f"... and the second, opened again once she is signed in, goes straight to the app's page ({' -> '.join(b.trail[-3:])})")

    b = Browser()
    status, _, page, _ = b.go(app + "/")
    form = re.search(r'<form[^>]+id="kc-form-login"[^>]+action="([^"]+)"', page)
    check(form is not None and re.search(r'<input[^>]+name="rememberMe"[^>]+type="checkbox"|<input[^>]+type="checkbox"[^>]+name="rememberMe"', page) is not None,
          "the sign-in page has a Remember me box")
    # AudioCool's look (login.sh look; desktop/tools/signin_look_check.py looks at it in a browser).
    title = re.search(r"<title>([^<]*)</title>", page)
    title = html.unescape(title.group(1)).strip() if title else ""
    brand = re.search(r'<div id="kc-header-wrapper"[^>]*>(.*?)</div>', page, re.S)
    brand = html.unescape(re.sub(r"<[^>]+>", "", brand.group(1))).strip() if brand else ""
    check(title == "Sign in to AudioCool" and brand == "AudioCool" and "/login/audiocool/css/audiocool.css" in page,
          f"the sign-in page is in AudioCool's look: its title {title!r}, AudioCool above the form ({brand!r}), the theme's stylesheet")
    if form is None:
        return
    status, _, body, url = b.go(html.unescape(form.group(1)), {"username": "ada", "password": password["ada"], "credentialId": "", "rememberMe": "on"})
    identity = [c for c in b.jar if c.name == "KEYCLOAK_IDENTITY"]
    days = [round(((c.expires or 0) - time.time()) / 86400, 2) for c in identity]
    check(status == 200 and "<title>AudioCool Desktop</title>" in body and len(identity) == 1 and 6.9 < days[0] <= 7.01,
          f"ada signs in with it ticked, and Keycloak's cookie of her sign-in lasts a week ({days} days)")
    identity = [c for c in unticked.jar if c.name == "KEYCLOAK_IDENTITY"]
    check(len(identity) == 1 and identity[0].expires is None,
          f"... and without it, Keycloak's cookie of her sign-in goes when the browser closes ({[c.expires for c in identity]})")


def summary() -> int:
    failed = [what for ok, what in RESULTS if not ok]
    print(json.dumps({"checks": len(RESULTS), "failed": len(failed)}))
    return 1 if failed else 0


def signed_out(app: str, issuer: str, b: Browser, password: dict[str, str], sid: dict[str, str], word: dict[str, str]) -> None:
    """Sign out ends the session at Keycloak too (oauth2-proxy's --backend-logout-url): after ada
    signs out, the next visit on her browser, which still holds Keycloak's cookies, is asked for
    a password again rather than signed straight back in as her; and grace, signing in next on
    that browser, gets her own space and not ada's. (Her space is told by the meetings' words and
    not their ids: kept_apart had her phone send a meeting of her own under the id of ada's.)"""
    signout = app + "/oauth2/sign_out?rd=%2F"
    status, _, body = b.one(app + "/ui/api/info", headers={"X-AudioCool": "1"})
    given = (json.loads(body).get("signedIn") or {}).get("signOutUrl") if status == 200 else None
    if given is not None:  # (a server that says where the page's Sign out goes: AUDIOCOOL_SIGNOUT_URL)
        check(given == signout, f"the page's Sign out goes to the proxy's sign-out ({given})")
    b.trail.clear()
    status, _, body, url = b.go(signout)
    check(status == 200 and 'id="kc-form-login"' in body and url.startswith(issuer) and "<title>AudioCool Desktop</title>" not in body,
          f"after Sign out, going back to the app asks for the password again ({' -> '.join(b.trail)})")
    status, _, _ = b.one(app + "/ui/api/info", headers={"X-AudioCool": "1"})
    check(status == 401, f"... and ada's browser gets nothing from the API ({status})")
    form = re.search(r'<form[^>]+id="kc-form-login"[^>]+action="([^"]+)"', body)
    if form is None or not sid:
        return
    b.go(html.unescape(form.group(1)), {"username": "grace", "password": password["grace"], "credentialId": ""})
    status, _, body = b.one(app + "/ui/api/sessions", headers={"X-AudioCool": "1"})
    check(status == 200 and sid["grace"] in body and word["grace"] in body and word["ada"] not in body,
          f"grace, signing in next on that browser, has her own meetings and not ada's ({status})")


def copied(app: str, cli: Callable[[str], str | None], ids: list[str]) -> None:
    """After a single-user library is copied into ada's space (check-copy-in.sh): ada has its
    meetings, grace has none of them, and neither has its pairing code as their phone's code (on
    a server that pairs no phone, as it says, neither is given a code at all)."""
    for user, has in (("ada", True), ("grace", False)):
        auth = {"Authorization": f"Bearer {cli(user) or 'x'}"}
        status, _, body = Browser().one(app + "/ui/api/sessions", headers=auth)
        there = [i for i in ids if i in body]
        check(status == 200 and (there == ids if has else not there),
              f"{user} {'has' if has else 'has none of'} the meetings copied into ada's space ({status}, {len(there)} of {len(ids)})")
        status, _, body = Browser().one(app + "/ui/api/info", headers=auth)
        off = status == 200 and json.loads(body).get("pairing") is False
        status, _, body = Browser().one(app + "/ui/api/pair", headers={**auth, "X-AudioCool": "1"})
        if off:
            check(status == 403 and PAIRING_OFF in body and MADE_UP_CODE not in body and '"token"' not in body,
                  f"pairing off: {user} is given no pairing code, the single-user app's or another ({status})")
        else:
            check(status == 200 and MADE_UP_CODE not in body, f"{user}'s phone code isn't the single-user app's ({status})")


#: The pairing code of the made-up single-user app, which is never to be copied in.
MADE_UP_CODE = "made-up-pairing-code-0000"


def made_up_library(folder: Path) -> list[str]:
    """A single-user app's settings folder (folder/home) and library (folder/library), made up:
    two meetings with nothing in them, and a pairing code and agent token that are left behind
    when it is copied in. Returns the meetings' ids."""
    home, library = folder / "home", folder / "library"
    home.mkdir(parents=True)
    (home / "config.json").write_text(json.dumps({"token": MADE_UP_CODE, "agentToken": "made-up-agent-token"}) + "\n")
    ids = []
    for n in (1, 2):
        sid = secrets.token_hex(6)
        now = int(time.time() * 1000)
        meeting = library / f"2026-01-0{n}_10-00_{sid}"
        meeting.mkdir(parents=True)
        (meeting / "session.json").write_text(json.dumps({"version": 1, "id": sid, "title": f"Copied in {n}", "createdAt": now,
                                                          "updatedAt": now, "recordings": [], "notes": [
                                                              {"id": "n1", "text": "an invented note", "createdAt": now}]}))
        ids.append(sid)
    return ids


#: The engines that tell voices apart, by their ids, with their names as the checks say them.
SPEAKER_MODELS = {"pandemonium": "Pandemonium", "hybrid": "The hybrid engine"}


def told_apart(app: str, cli: Callable[[], str | None], meeting: Path, people: int | None, model: str = "pandemonium",
               minutes: int = 30) -> None:
    """The engine that tells voices apart on the cluster (``model``: Pandemonium, up.sh --gpu
    --pandemonium, or the hybrid engine, --hybrid): on offer as the model that tells voices
    apart, on the GPU, and run as the app runs it on a meeting sent to it, after the
    transcription (or asked for, where that is switched off): more than one voice found in a
    recording of several people. The hybrid engine then transcribes the meeting itself
    (``transcribed_apart``). ada's command-line token sends the meeting and reads what came of
    it; the meeting is deleted again when all went well."""
    name = SPEAKER_MODELS[model]
    token = [cli()]
    check(token[0] is not None, "ada gets a command-line token from the test realm's command-line client")
    if token[0] is None:
        return

    def call(path: str, method: str = "GET", body: bytes | None = None) -> tuple[int, dict]:
        for again in (False, True):
            if again:
                token[0] = cli() or token[0]  # it lapsed while the jobs ran
            headers = {"Authorization": f"Bearer {token[0]}", "X-AudioCool": "1"}
            if body is not None:
                headers["Content-Type"] = "application/octet-stream"
            status, _, answer = Browser().one(app + path, headers=headers, body=body, method=method)
            if status != 401:
                break
        try:
            return status, json.loads(answer)
        except ValueError:
            return status, {"text": answer[:200]}

    status, info = call("/ui/api/info")
    offered = {m.get("id"): m for m in info.get("models", [])}
    engine = offered.get(model) or {}
    check(info.get("speakerModel") == model and engine.get("device") == "cuda",
          f"the server offers {name if model == 'pandemonium' else name[0].lower() + name[1:]} as the model that tells voices "
          f"apart, on the GPU ({status}: models {sorted(offered)}, speakerModel {info.get('speakerModel')!r}, "
          f"device {engine.get('device')!r})")
    if not engine:
        return

    path = f"/ui/api/import/media?name={urllib.parse.quote(meeting.name)}&transcribe=1"
    status, made = call(path, "POST", meeting.read_bytes())
    if status == 200 and made.get("created") is False:  # left by a run that failed: sent again from nothing
        call(f"/ui/api/sessions/{made.get('id')}", "DELETE")
        status, made = call(path, "POST", meeting.read_bytes())
    sid = made.get("id")
    check(status == 201 and bool(sid), f"ada's token sends {meeting.name} ({meeting.stat().st_size / 1e6:.1f} MB), "
                                       f"and it is transcribed ({status}: {made.get('jobs') and made['jobs'][0].get('model')})")
    if not sid:
        return

    # Each job's time is seen from here (a person isn't shown when their jobs ran): to a second.
    seen: dict[str, dict] = {}
    asked = False
    deadline = time.monotonic() + minutes * 60
    while time.monotonic() < deadline:
        status, detail = call(f"/ui/api/sessions/{sid}")
        jobs = detail.get("jobs", []) if status == 200 else []
        now = time.monotonic()
        for job in jobs:
            one = seen.setdefault(job["id"], {"kind": job["kind"], "model": job["model"], "seen": now})
            if job["status"] == "running":
                one.setdefault("running", now)
            elif job["status"] != "queued" and "ended" not in one:
                one.update(ended=now, status=job["status"], info=job.get("info"), error=job.get("error"))
        speakers = [j for j in jobs if j["kind"] == "speakers"]
        if speakers and all(j["status"] not in ("queued", "running") for j in speakers):
            break
        if (jobs and not speakers and all(j["status"] not in ("queued", "running") for j in jobs)
                and any(j["kind"] == "transcribe" and j["model"] == model for j in jobs)):
            # Transcribed by the model that tells voices apart (everybody's default, models.default):
            # its lines are each one voice's already, and there is nothing to ask for.
            break
        if jobs and not speakers and not asked and all(j["status"] not in ("queued", "running") for j in jobs):
            # Transcribed, and not told apart by itself (switched off in Settings): asked for, as the page's button does.
            call(f"/ui/api/sessions/{sid}/speakers", "POST", b"")
            asked = True
        time.sleep(1)
    for one in seen.values():
        took = one["ended"] - one.get("running", one["seen"]) if "ended" in one else None
        print(f"     ({one['kind']} job, {one['model']}: {one.get('status', 'not finished')}"
              + (f" in about {took:.0f} s" if took is not None else "")
              + (f"; {one['info']}" if one.get("info") else "") + (f"; {one['error']}" if one.get("error") else "") + ")", flush=True)

    status, detail = call(f"/ui/api/sessions/{sid}")
    who = detail.get("who") or {}
    heard = next(iter((who.get("turns") or {}).values()), {}) or {}
    voices = heard.get("voices") or 0
    lines = next(iter((detail.get("speakers") or {}).values()), []) or []
    check(heard.get("model") == model and voices > 1 and len({v for v in lines if v is not None}) > 1,
          f"{name} tells {voices} voices apart in {meeting.name}"
          + (f", of the {people} people who speak in it" if people else "")
          + f", and the transcript's lines go to {len({v for v in lines if v is not None})} of them")
    speech = sorted(((v.get("speechMs") or 0) / 1000 for v in (who.get("voices") or {}).values()), reverse=True)
    print("     (each voice's speech: " + ", ".join(f"{s:.1f} s" for s in speech) + ")", flush=True)
    if model == "hybrid":
        transcribed_apart(call, sid, meeting, minutes)
    if all(ok for ok, _ in RESULTS):
        call(f"/ui/api/sessions/{sid}", "DELETE")
    else:
        print(f"     (ada's meeting {sid} is left for a look)", flush=True)


def transcribed_apart(call: Callable[..., tuple[int, dict]], sid: str, meeting: Path, minutes: int) -> None:
    """The hybrid engine's own transcript of the meeting, asked for as the page asks: its lines
    speaker by speaker, of more than one voice, and, where people talk at once, lines of two
    voices at the same time (SE-DiCoW's), each line with its words' times."""
    status, asked = call(f"/ui/api/sessions/{sid}/transcribe", "POST", json.dumps({"model": "hybrid"}).encode())
    jobs = asked.get("jobs") or []
    check(status == 200 and [j.get("model") for j in jobs] == ["hybrid"],
          f"the meeting is transcribed again, by the hybrid engine ({status}: {[j.get('model') for j in jobs] or asked})")
    if not jobs:
        return
    started, job = time.monotonic(), {}
    deadline = started + minutes * 60
    while time.monotonic() < deadline:
        status, detail = call(f"/ui/api/sessions/{sid}")
        job = next((j for j in (detail.get("jobs") or []) if j.get("id") == jobs[0].get("id")), {})
        if job.get("status") not in ("queued", "running", None):
            break
        time.sleep(1)
    print(f"     (transcribe job, hybrid: {job.get('status', 'not finished')} after about {time.monotonic() - started:.0f} s"
          + (f"; {job['info']}" if job.get("info") else "") + (f"; {job['error']}" if job.get("error") else "") + ")", flush=True)
    recording = next(iter((detail.get("session") or {}).get("recordings") or []), {})
    lines = recording.get("transcript") or []
    voices = next(iter((detail.get("speakers") or {}).values()), []) or []
    said = [(line, voice) for line, voice in zip(lines, voices) if voice is not None]
    timed = sum(1 for line in lines if line.get("w"))
    together = sum(1 for i, (a, va) in enumerate(said) for b, vb in said[i + 1:]
                   if va != vb and a["s"] < b["e"] and b["s"] < a["e"])
    check(job.get("status") == "done" and len(said) == len(lines) > 0 and len({v for _, v in said}) > 1 and timed > 0,
          f"its transcript has {len(lines)} lines, each one voice's, of {len({v for _, v in said})} voices, "
          f"{timed} of them with their words' times")
    check(together > 0, f"and where people talk at once, lines of two voices go on at the same time ({together} pairs)")


#: The realm's groups and people by name, with the ids realm.json gives them.
REALM = json.loads(Path(__file__).with_name("realm.json").read_text())
GROUP = {g["name"]: g["id"] for g in REALM["groups"]}
PERSON = {u["username"]: u["id"] for u in REALM["users"] if "id" in u}


def claims_of(token: str | None) -> dict:
    """What a token says (its payload, unchecked: only to see which groups it names)."""
    try:
        payload = token.split(".")[1]  # type: ignore[union-attr]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (AttributeError, IndexError, ValueError):
        return {}


def teams(app: str, issuer: str, browsers: dict[str, "Browser"], cli: Callable[[str], str | None], secret_file: Path) -> None:
    """Teams, kept as the realm's groups under /audiocool-teams and changed by AudioCool through
    Keycloak's admin API (teams.py), through the whole stack: ada makes a team and puts grace on
    it; grace sees it, and her next token names it; ada makes grace an owner; nobody takes off its
    last owner; a member who is no owner changes nobody; no group outside the parent is changed
    from AudioCool; mallory gets nothing; an admin deletes the team. Then Keycloak itself, asked
    with the teams client's own secret, refuses that client the admins group, the parent's own
    members, other-team, and anybody outside the users group, into it too (only somebody waiting
    in /audiocool-signups goes into it, an admin's Let in)."""
    ui = {"X-AudioCool": "1", "Content-Type": "application/json"}
    ada, grace, mallory = PERSON["ada"], PERSON["grace"], PERSON["mallory"]

    def call(user: str, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode() if body is not None else (b"" if method != "GET" else None)
        status, _, text = browsers[user].one(app + path, headers=ui, method=method, body=data)
        try:
            return status, (json.loads(text) if text.strip() else {})
        except ValueError:
            return status, {"error": text.strip()[:120]}

    def roles(team: dict) -> list[str]:
        return sorted(f"{m['username']}{' (owner)' if m.get('owner') else ''}" for m in team.get("members", []))

    name = f"check {secrets.token_hex(3)}"
    path = f"/audiocool-teams/{name}"
    status, made = call("ada", "/ui/api/teams", "POST", {"name": name})
    check(status == 201 and made.get("path") == path and roles(made) == ["ada (owner)"],
          f"ada makes the team {path}, its first owner ({status} {made.get('error', '')})")
    if status != 201:
        return
    team = made["id"]
    # The same name, however it is written, is the same team's: in capitals, and in the
    # full-width letters of East Asian type, which Unicode's compatibility form makes the same.
    wide = "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in name)
    for same in (name.upper(), wide):
        status, said = call("grace", "/ui/api/teams", "POST", {"name": same})
        check(status == 409, f"grace can't make a team called {same!r}: it is the same name ({status} {said.get('error', '')})")
    status, found = call("ada", "/ui/api/logins?q=gra")
    check(status == 200 and [p["username"] for p in found.get("people", [])] == ["grace"], f"ada's login search finds grace ({status})")
    status, found = call("ada", "/ui/api/logins?q=mallory")
    check(status == 200 and found.get("people") == [], f"... and not mallory, who isn't in the users group ({status})")
    status, found = call("ada", "/ui/api/logins?q=" + urllib.parse.quote("@audiocool.test"))
    check(status == 200 and found.get("people") == [], f"... nor anybody by a part of their address ({status} {len(found.get('people', []))})")
    status, found = call("ada", "/ui/api/logins?q=" + urllib.parse.quote("Grace@audiocool.test"))
    check(status == 200 and [p["username"] for p in found.get("people", [])] == ["grace"], f"... but grace by her whole address ({status})")
    status, answer = call("ada", f"/ui/api/teams/{team}/members", "POST", {"user": grace})
    check(status == 200 and roles(answer) == ["ada (owner)", "grace"], f"ada puts grace on the team ({status}: {roles(answer)})")

    # Grace sees it: at once by Keycloak's word, and in her next token (as the proxy's refresh gets one).
    status, listed = call("grace", "/ui/api/teams")
    mine = [t for t in listed.get("teams", []) if t.get("id") == team]
    check(status == 200 and len(mine) == 1 and mine[0]["member"] and not mine[0]["owner"] and mine[0]["members"] == 2,
          f"grace's page lists the team, she a member and no owner ({status})")
    check(path in claims_of(cli("grace")).get("groups", []), "grace's next token names the team among her groups")
    status, said = call("grace", f"/ui/api/teams/{team}/members", "POST", {"user": grace, "owner": True})
    check(status == 403, f"grace, no owner, can't make herself one ({status} {said.get('error', '')})")
    status, said = call("grace", f"/ui/api/teams/{team}/members/{ada}", "DELETE")
    check(status == 403, f"... nor take ada off the team ({status})")

    # The last owner.
    status, said = call("ada", f"/ui/api/teams/{team}/members/{ada}", "DELETE")
    check(status == 409 and "last owner" in said.get("error", ""), f"ada, its last owner, can't leave it ({status} {said.get('error', '')})")
    status, said = call("ada", f"/ui/api/teams/{team}/members", "POST", {"user": ada, "owner": False})
    check(status == 409, f"... nor stop being an owner ({status})")
    status, answer = call("ada", f"/ui/api/teams/{team}/members", "POST", {"user": grace, "owner": True})
    check(status == 200 and [o["username"] for o in answer.get("owners", [])] == ["ada", "grace"], f"ada makes grace an owner ({status})")
    status, answer = call("grace", f"/ui/api/teams/{team}/members", "POST", {"user": ada, "owner": False})
    check(status == 200 and roles(answer) == ["ada", "grace (owner)"], f"grace, an owner now, makes ada a member only ({status}: {roles(answer)})")
    status, said = call("grace", f"/ui/api/teams/{team}/members/{grace}", "DELETE")
    check(status == 409, f"grace, its last owner now, can't leave it ({status})")

    # Mallory, and people and groups outside what AudioCool may change.
    status, _, body = browsers["mallory"].one(app + "/ui/api/teams", headers=ui)
    check(status in (401, 403) and name not in body, f"mallory's browser gets nothing of teams ({status})")
    mallory_cli = cli("mallory") or "x"
    for method, where in (("GET", "/ui/api/logins?q=a"), ("POST", "/ui/api/teams"), ("POST", f"/ui/api/teams/{team}/members")):
        status, _, body = Browser().one(app + where, headers={**ui, "Authorization": f"Bearer {mallory_cli}"}, method=method,
                                        body=json.dumps({"name": "mallory's", "user": mallory}).encode() if method == "POST" else None)
        check(status in (401, 403) and "grace" not in body, f"mallory's token gets nothing at {method} {where.split('?')[0]} ({status})")
    status, said = call("grace", f"/ui/api/teams/{team}/members", "POST", {"user": mallory})
    check(status == 404 and said.get("error") == "no such login",
          f"grace can't put mallory on the team, and isn't told she is a login: she isn't in the users group ({status} {said.get('error', '')})")
    for group in ("audiocool-admins", "audiocool-users", "audiocool-teams", "other-team", "audiocool-signups"):
        status, _ = call("ada", f"/ui/api/teams/{GROUP[group]}/members", "POST", {"user": grace, "owner": True})
        gone, _ = call("ada", f"/ui/api/teams/{GROUP[group]}/members/{ada}", "DELETE")
        check(status == 404 and gone == 404, f"ada, an admin, can change nobody in /{group} from AudioCool ({status}, {gone})")

    # Keycloak's own refusals, to the teams client with its secret (read from the state folder).
    base = issuer.rsplit("/realms/", 1)[0]
    realm = issuer.rsplit("/realms/", 1)[1]
    status, _, body = Browser().one(issuer + "/protocol/openid-connect/token", {
        "grant_type": "client_credentials", "client_id": "audiocool-teams", "client_secret": secret_file.read_text().strip()})
    token = json.loads(body).get("access_token") if status == 200 else None
    check(token is not None, f"the teams client signs in at Keycloak with its secret ({status})")
    if token:
        def admin_api(method: str, where: str, body: dict | None = None) -> tuple[int, str]:
            status, _, text = Browser().one(f"{base}/admin/realms/{realm}{where}", method=method,
                                            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                                            body=json.dumps(body).encode() if body is not None else (b"" if method != "GET" else None))
            return status, text
        # (Not grace into /audiocool-users or /audiocool-signups: the client may change who is in
        # each, for an admin's Let in, and so put the users group's people in either, which gives
        # them nothing they hadn't. Mallory, in neither, it may not.)
        for group in ("audiocool-admins", "audiocool-teams", "other-team"):
            status, _ = admin_api("PUT", f"/users/{grace}/groups/{GROUP[group]}")
            check(status == 403, f"Keycloak refuses the teams client grace into /{group} ({status})")
        for group in ("audiocool-users", "audiocool-signups"):
            status, _ = admin_api("PUT", f"/users/{mallory}/groups/{GROUP[group]}")
            check(status == 403, f"... and mallory, who hasn't signed up, into /{group} ({status})")
        status, _ = admin_api("DELETE", f"/users/{ada}/groups/{GROUP['audiocool-admins']}")
        check(status == 403, f"... and ada out of /audiocool-admins ({status})")
        status, _ = admin_api("PUT", f"/users/{mallory}/groups/{team}")
        check(status == 403, f"... and mallory, who isn't in the users group, onto the team ({status})")
        status, _ = admin_api("POST", f"/groups/{GROUP['audiocool-users']}/children", {"name": f"check {secrets.token_hex(3)}"})
        check(status == 403, f"... and a group of its own under /audiocool-users ({status})")
        status, text = admin_api("GET", f"/groups/{team}")
        kept = (json.loads(text).get("attributes") or {}) if status == 200 else {}
        check(kept.get("audiocool.createdBy") == [ada] and re.fullmatch(r"[0-9a-f]{64}", (kept.get("audiocool.nameKey") or [""])[0]),
              f"the team's group keeps who made it, ada, and its name's key ({status})")
        status, text = admin_api("GET", f"/users/{grace}/groups")
        paths = sorted(g.get("path") for g in json.loads(text)) if status == 200 else []
        # Teams of others under the parent are let be: another check (the pages', from a browser)
        # may have put grace on one of its own meanwhile. The parent itself and every group outside
        # it count.
        others = [p for p in paths if p.startswith("/audiocool-teams/") and p.split("/")[2] != name]
        mine = [p for p in paths if p not in others]
        check(mine == sorted(["/audiocool-users", path, f"{path}/owners"]),
              f"grace is in the users group and the team only ({mine}{f'; teams of others let be: {others}' if others else ''})")

    # Only an admin deletes a team.
    status, said = call("grace", f"/ui/api/teams/{team}", "DELETE")
    check(status == 403, f"grace, an owner, can't delete the team ({status} {said.get('error', '')})")
    status, _ = call("ada", f"/ui/api/teams/{team}", "DELETE")
    gone, _ = call("grace", f"/ui/api/teams/{team}")
    check(status == 204 and gone == 404, f"ada, an admin, deletes it, and grace has it no more ({status}, {gone})")


#: The realm's groups that matter, the parent of teams and the waiting group of sign-ups
#: (realm.json), each with the group the checks try to move it under: nobody of the realm changes
#: them through Keycloak's admin API but Keycloak's own administrator, AudioCool's teams client
#: included (teams()).
GUARDED = {"audiocool-users": "audiocool-admins", "audiocool-admins": "audiocool-users",
           "other-team": "audiocool-admins", "audiocool-teams": "audiocool-users", "audiocool-signups": "audiocool-users"}


def console_token(issuer: str, user: str, password: str) -> tuple[str | None, str]:
    """A person's token for Keycloak's admin API, as the realm's admin console gets one for anybody
    who signs in at it (the authorization code flow with PKCE, at Keycloak's own client of the
    console): the token, or None, and how it went."""
    base, realm = issuer.rsplit("/realms/", 1)
    redirect = f"{base}/admin/{realm}/console/"
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    b = Browser()
    status, _, body = b.one(issuer + "/protocol/openid-connect/auth?" + urllib.parse.urlencode({
        "client_id": "security-admin-console", "redirect_uri": redirect, "response_type": "code", "scope": "openid",
        "state": secrets.token_hex(8), "code_challenge": challenge, "code_challenge_method": "S256"}))
    form = re.search(r'<form[^>]+id="kc-form-login"[^>]+action="([^"]+)"', body)
    if status != 200 or form is None:
        return None, f"no sign-in form: {status}"
    status, headers, _ = b.one(html.unescape(form.group(1)), {"username": user, "password": password, "credentialId": ""})
    location = headers.get("Location") or headers.get("location") or ""
    code = urllib.parse.parse_qs(urllib.parse.urlsplit(location).query).get("code", [""])[0]
    if status not in (302, 303) or not location.startswith(redirect) or not code:
        return None, f"no code: {status}"
    status, _, body = b.one(issuer + "/protocol/openid-connect/token", {
        "grant_type": "authorization_code", "client_id": "security-admin-console", "code": code, "redirect_uri": redirect,
        "code_verifier": verifier})
    return (json.loads(body).get("access_token") if status == 200 else None), str(status)


def guarded(issuer: str, password: dict[str, str], admin_password: str) -> None:
    """Keycloak's admin API, as the realm's people can reach it. The realm's command-line client
    (admin-cli) takes nobody's password. Any login may sign in at the realm's admin console, whose
    token is one for the admin API; with it neither grace nor mallory reads who is in the users
    group, or changes a group of GUARDED: none made under one, none renamed or moved, nobody put
    in or taken out. A permission of the realm that denied with a negative policy alone would let
    them (it permits everybody that policy doesn't name). Keycloak's own administrator still does
    each. What a refusal missed is put back as it was, and the check's own login and groups go."""
    base, realm = issuer.rsplit("/realms/", 1)
    run = secrets.token_hex(3)

    def api(token: str, method: str, where: str, body: dict | None = None) -> tuple[int, str, str]:
        """The answer's status and text, and the id of what it made (201's Location)."""
        status, headers, text = Browser().one(f"{base}/admin/realms/{realm}{where}", method=method,
                                              headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                                              body=json.dumps(body).encode() if body is not None else (b"" if method in ("POST", "PUT") else None))
        made = (headers.get("Location") or headers.get("location") or "").rstrip("/").rsplit("/", 1)[-1] if status == 201 else ""
        return status, text, made

    tokens = []
    for user in ("grace", "mallory"):
        status, _, body = Browser().one(issuer + "/protocol/openid-connect/token", {
            "grant_type": "password", "client_id": "admin-cli", "username": user, "password": password[user]})
        given = json.loads(body).get("access_token") if status == 200 else None
        check(given is None, f"the realm's admin-cli takes no password: {user}'s gets no token for Keycloak's admin API ({status})")
        if given:
            tokens.append((f"{user}'s admin-cli token", user, given))
    status, _, body = Browser().one(base + "/realms/master/protocol/openid-connect/token", {
        "grant_type": "password", "client_id": "admin-cli", "username": "admin", "password": admin_password})
    root = json.loads(body).get("access_token") if status == 200 else None
    check(root is not None, f"Keycloak's own administrator signs in at the master realm ({status})")
    if root is None:
        return
    ids = {}
    for name in GUARDED:
        status, text, _ = api(root, "GET", f"/group-by-path/{name}")
        ids[name] = json.loads(text).get("id") if status == 200 else None

    def person(username: str) -> str | None:
        status, text, _ = api(root, "GET", "/users?" + urllib.parse.urlencode({"username": username, "exact": "true"}))
        found = [u["id"] for u in (json.loads(text) if status == 200 else []) if u.get("username") == username]
        return found[0] if found else None

    me = {user: person(user) for user in ("ada", "grace", "mallory")}
    # A login of the check's own, switched off and without a password, to put in groups and take out
    # (made in the waiting group, the realm's default group; off, AudioCool's admins aren't asked
    # to let it in).
    status, _, nobody = api(root, "POST", "/users", {"username": f"check-{run}", "enabled": False})
    check(all(ids.values()) and all(me.values()) and status == 201 and nobody,
          f"the realm has the groups {', '.join('/' + n for n in GUARDED)}, its people, and a login of the check's own ({status})")
    if not (all(ids.values()) and all(me.values()) and nobody):
        return
    undo: list[tuple] = []
    try:
        for user in ("grace", "mallory"):
            token, how = console_token(issuer, user, password[user])
            check(token is not None, f"{user} signs in at the realm's admin console, and so has a token for Keycloak's admin API ({how})")
            if token:
                tokens.append((f"{user}'s console token", user, token))
        for n, (who, user, token) in enumerate(tokens):
            status, _, _ = api(token, "GET", f"/groups/{ids['audiocool-users']}/members")
            check(status == 403, f"Keycloak's admin API doesn't tell {who} who is in /audiocool-users ({status})")
            for name, under in GUARDED.items():
                group, said = ids[name], []
                status, _, child = api(token, "POST", f"/groups/{group}/children", {"name": f"check {run} {n}"})
                said.append(status)
                if child:
                    undo.append(("DELETE", f"/groups/{child}"))
                said.append(api(token, "PUT", f"/groups/{group}", {"name": name})[0])
                status, _, _ = api(token, "POST", f"/groups/{ids[under]}/children", {"id": group, "name": name})
                said.append(status)
                if status in (201, 204):
                    undo.append(("POST", "/groups", {"id": group, "name": name}))  # back at the top
                status, _, _ = api(token, "PUT", f"/users/{nobody}/groups/{group}")
                said.append(status)
                if status == 204:
                    undo.append(("DELETE", f"/users/{nobody}/groups/{group}"))
                check(said == [403] * 4, f"Keycloak refuses {who} /{name}: a group made under it, its name set, it moved "
                                         f"under /{under}, a login put in ({', '.join(map(str, said))})")
            status, _, _ = api(token, "PUT", f"/users/{me[user]}/groups/{ids['audiocool-admins']}")
            if status == 204:
                undo.append(("DELETE", f"/users/{me[user]}/groups/{ids['audiocool-admins']}"))
            out, _, _ = api(token, "DELETE", f"/users/{me['ada']}/groups/{ids['audiocool-admins']}")
            if out == 204:
                undo.append(("PUT", f"/users/{me['ada']}/groups/{ids['audiocool-admins']}"))
            check(status == 403 and out == 403, f"... and {user} into /audiocool-admins, and ada out of it ({status}, {out})")
    finally:
        for step in reversed(undo):
            api(root, *step)
    if undo:
        print(f"     (what was changed that shouldn't have been is put back: {len(undo)} changes)", flush=True)

    # Keycloak's own administrator: a group made under each, its name set, the one made moved
    # under another, the check's login put in and taken out, the group made deleted.
    try:
        for name, under in GUARDED.items():
            group, said = ids[name], []
            status, _, child = api(root, "POST", f"/groups/{group}/children", {"name": f"check {run}"})
            said.append(status)
            said.append(api(root, "PUT", f"/groups/{group}", {"name": name})[0])
            said.append(api(root, "POST", f"/groups/{ids[under]}/children", {"id": child, "name": f"check {run}"})[0] if child else 0)
            said.append(api(root, "PUT", f"/users/{nobody}/groups/{group}")[0])
            said.append(api(root, "DELETE", f"/users/{nobody}/groups/{group}")[0])
            said.append(api(root, "DELETE", f"/groups/{child}")[0] if child else 0)
            check(said == [201, 204, 204, 204, 204, 204], f"Keycloak's own administrator still changes /{name}: a group made under it, "
                                                          f"its name set, that group moved under /{under}, a login put in and taken out "
                                                          f"({', '.join(map(str, said))})")
        # As they were: each at the top, by its name, the same group.
        same = {name: api(root, "GET", f"/group-by-path/{name}") for name in GUARDED}
        same = [n for n, (status, text, _) in same.items() if status != 200 or json.loads(text).get("id") != ids[n]]
        check(not same, f"the groups are as they were, each at the top of the realm by its name ({same or 'all'})")
    finally:
        api(root, "DELETE", f"/users/{nobody}")


#: How long the check waits for the server to transcribe the clip it imports, on the CPU.
TRANSCRIBED_WITHIN = 300
#: How long it waits for an agent to see what is shared with its owner's team: the server keeps
#: an answer of Keycloak's about a person's groups for a minute (teams.GROUPS_FRESH), and the
#: run's earlier checks of grace's agent (kept_apart) asked for hers a few seconds before.
GROUPS_WITHIN = 90


def shared(app: str, browsers: dict[str, "Browser"], cli: Callable[[str], str | None], clip: bytes) -> None:
    """Sharing a meeting (sharing.py), through the whole stack. Ada imports the public-domain clip,
    which the server transcribes, and shares the meeting with grace by name as a viewer: grace
    lists it, reads it, its sound and its words, and changes nothing. Then as an editor: grace
    changes its title, and neither deletes it nor changes whom it is shared with. Then with a team
    the check makes instead, by a token of ada's that names it: grace sees it through the team
    with a token that names it, and her agent token sees it by her groups at Keycloak (within the
    minute the server keeps them). Taken back, it is not there for grace (404). Mallory gets
    nothing of it anywhere. Ada, an admin, opens a meeting of grace's: grace's answer shows it
    (adminOpens), and ada's doesn't. How much each person spoke is in ada's answers alone, the
    admin's: not in grace's, neither for ada's meeting nor for her own. Everything the check makes
    is deleted at the end."""
    run = secrets.token_hex(3)
    ui = {"X-AudioCool": "1"}

    def answer(status: int, text: str) -> tuple[int, dict]:
        try:
            return status, (json.loads(text) if text.strip() else {})
        except ValueError:
            return status, {"error": text.strip()[:120]}

    def page(user: str, path: str, method: str = "GET", body: dict | None = None, raw: bytes | None = None,
             headers: dict | None = None) -> tuple[int, dict]:
        """As ``user``'s browser (their session at the proxy)."""
        headers = {**ui, **(headers or {})}
        if body is not None:
            raw, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        status, _, text = browsers[user].one(app + path, headers=headers, method=method,
                                             body=raw if raw is not None else (b"" if method != "GET" else None))
        return answer(status, text)

    def bearer(token: str | None, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
        """With ``token`` (a command-line token, as a script holds one)."""
        headers = {**ui, "Authorization": f"Bearer {token or 'x'}"}
        raw = None
        if body is not None:
            raw, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        status, _, text = Browser().one(app + path, headers=headers, method=method,
                                        body=raw if raw is not None else (b"" if method != "GET" else None))
        return answer(status, text)

    def mcp(token: str, tool: str, arguments: dict) -> dict:
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
        status, _, text = Browser().one(app + "/mcp", method="POST", body=json.dumps(message).encode(), headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        return answer(status, text)[1].get("result", {}) if status == 200 else {}

    def share(token_or_user: str, sid: str, shares: list[dict], by_token: bool = False) -> tuple[int, dict]:
        where = f"/ui/api/sessions/{sid}/sharing"
        return (bearer(token_or_user, where, "PUT", {"shares": shares}) if by_token
                else page(token_or_user, where, "PUT", {"shares": shares}))

    def words(meeting: dict) -> str:
        return " ".join(line.get("t", "") for r in (meeting.get("session") or {}).get("recordings", [])
                        for line in (r.get("transcript") or []) if isinstance(line, dict))

    made: dict[str, str] = {}  # what to delete at the end: ada's meeting, grace's, the team
    try:
        # Ada's meeting: the clip imported (a file the library has already gives that meeting).
        status, imported = page("ada", f"/ui/api/import/media?name=kind-share-{run}.m4a&transcribe=1", "POST", raw=clip,
                                headers={"Content-Type": "application/octet-stream"})
        sid = imported.get("id")
        check(status in (200, 201) and bool(sid), f"ada imports the public-domain clip as a meeting of hers ({status} {imported.get('error', '')})")
        if not sid:
            return
        made["ada"] = sid
        deadline = time.monotonic() + TRANSCRIBED_WITHIN
        while True:
            status, mine = page("ada", f"/ui/api/sessions/{sid}")
            if words(mine).strip() or time.monotonic() > deadline or status != 200:
                break
            time.sleep(3)
        access = mine.get("access") or {}
        space = access.get("space")
        check(status == 200 and access.get("role") == "owner" and access.get("mayManage") is True and bool(space),
              f"... it is hers to manage, in her space ({status}: {access.get('role')})")
        heard = words(mine)
        check("country" in heard.lower(), f"... and the server transcribed it ({heard[:60]!r})")
        if not space:
            return
        there = f"/ui/api/shared/{space}/{sid}"
        grace, ada = PERSON["grace"], PERSON["ada"]

        # Not shared yet: grace can't tell it is there.
        status, _ = page("grace", there)
        listed, found = page("grace", "/ui/api/shared")
        check(status == 404 and listed == 200 and sid not in json.dumps(found), f"before it is shared, grace neither lists nor opens it ({listed}, {status})")

        # With grace by name, as a viewer.
        status, said = share("ada", sid, [{"kind": "person", "subject": grace, "role": "viewer"}])
        kept = said.get("shares", [])
        check(status == 200 and [(s.get("subject"), s.get("role"), s.get("username"), s.get("by")) for s in kept] == [(grace, "viewer", "grace", ada)],
              f"ada shares it with grace, as a viewer ({status} {said.get('error', '')})")
        status, found = page("grace", "/ui/api/shared")
        listed = [m for m in found.get("sessions", []) if m.get("id") == sid]
        check(status == 200 and len(listed) == 1 and listed[0].get("space") == space and listed[0].get("role") == "viewer"
              and listed[0].get("via") == "person" and (listed[0].get("owner") or {}).get("username") == "ada",
              f"grace lists it among the meetings shared with her: ada's, as a viewer ({status})")
        status, hers = page("grace", there)
        seen = hers.get("access") or {}
        check(status == 200 and seen.get("role") == "viewer" and seen.get("mayEdit") is False and seen.get("mayManage") is False
              and "country" in words(hers).lower() and "adminOpens" not in hers and hers.get("folder") is None,
              f"grace reads it and its words, as a viewer, without what is its owner's alone ({status}: {seen.get('role')})")
        check(status == 200 and "statistics" not in hers and "talkover" not in hers,
              f"... nor how much each person spoke, which is for admins ({status}: {sorted(k for k in ('statistics', 'talkover') if k in hers)})")
        recording = (((hers.get("session") or {}).get("recordings") or [{}])[0]).get("id", "r1")
        status, _, sound = browsers["grace"].one(app + f"{there}/audio/{recording}", headers=ui)
        check(status in (200, 206) and len(sound) > 1000, f"... and its sound ({status}, {len(sound)} characters)")
        status, hits = page("grace", "/ui/api/search?q=country")
        ours = [h for h in hits.get("hits", []) if isinstance(h, dict) and (h.get("shared") or {}).get("space") == space
                and h.get("sessionId") == sid]
        check(status == 200 and bool(ours) and (ours[0].get("shared") or {}).get("role") == "viewer",
              f"... and her search finds its words, marked as shared with her ({status}, {len(ours)} hits)")
        for method, rest, body in (("PATCH", "", {"title": f"Grace's {run}"}), ("DELETE", "", None),
                                   ("PUT", "/sharing", {"shares": []}), ("GET", "/sharing", None)):
            status, said = page("grace", there + rest, method, body)
            check(status == 403, f"grace, a viewer, can't {method} {rest or 'the meeting'} ({status} {said.get('error', '')})")
        status, _ = page("grace", f"/ui/api/sessions/{sid}")
        check(status == 404, f"it isn't in grace's own space ({status})")

        # As an editor.
        status, said = share("ada", sid, [{"kind": "person", "subject": grace, "role": "editor"}])
        check(status == 200 and [s.get("role") for s in said.get("shares", [])] == ["editor"], f"ada makes grace an editor of it ({status})")
        status, hers = page("grace", there, "PATCH", {"title": f"Grace's title {run}"})
        _, mine = page("ada", f"/ui/api/sessions/{sid}")
        check(status == 200 and (hers.get("access") or {}).get("mayEdit") is True
              and (mine.get("session") or {}).get("title") == f"Grace's title {run}",
              f"grace, an editor, changes its title, and ada's meeting has it ({status})")
        for method, rest, body in (("DELETE", "", None), ("PUT", "/sharing", {"shares": []})):
            status, said = page("grace", there + rest, method, body)
            check(status == 403, f"... and can't {method} {rest or 'it'} ({status} {said.get('error', '')})")
        _, still = page("ada", f"/ui/api/sessions/{sid}/sharing")
        check([s.get("subject") for s in still.get("shares", [])] == [grace], "... which is still shared with her alone")

        # Mallory, while it is shared, gets nothing of it.
        mallory_cli = cli("mallory")
        for path in ("/ui/api/shared", there, f"{there}/audio/r1", "/ui/api/search?q=country"):
            status, said = bearer(mallory_cli, path)
            check(status in (401, 403) and sid not in json.dumps(said), f"mallory's token gets nothing at {path.split('?')[0]} ({status})")
        status, _, body = browsers["mallory"].one(app + there, headers=ui)
        check(status in (401, 403) and "country" not in body, f"mallory's browser gets nothing of it ({status})")

        # With a team instead, which the check makes, by a token of ada's that names it (her
        # browser's names the groups she was in as it was signed in, until the proxy renews it).
        name = f"check {run}"
        status, team = page("ada", "/ui/api/teams", "POST", {"name": name})
        if status == 201:
            made["team"] = team["id"]
        status, put = page("ada", f"/ui/api/teams/{team.get('id')}/members", "POST", {"user": grace})
        path = team.get("path", "")
        check(status == 200 and path == f"/audiocool-teams/{name}", f"ada makes the team {path} and puts grace on it ({status})")
        ada_cli = cli("ada")
        check(path in claims_of(ada_cli).get("groups", []), "ada's next token names the team")
        status, said = share(ada_cli or "x", sid, [{"kind": "group", "path": path, "role": "viewer"}], by_token=True)
        check(status == 200 and [(s.get("kind"), s.get("path"), s.get("name")) for s in said.get("shares", [])] == [("group", path, name)],
              f"ada shares it with the team instead, as a viewer ({status} {said.get('error', '')})")
        status, said = page("grace", "/ui/api/teams")  # (a team she is on, by Keycloak's word now)
        grace_cli = cli("grace")
        check(path in claims_of(grace_cli).get("groups", []), "grace's next token names the team")
        status, found = bearer(grace_cli, "/ui/api/shared")
        listed = [m for m in found.get("sessions", []) if m.get("id") == sid]
        check(status == 200 and len(listed) == 1 and listed[0].get("via") == path and listed[0].get("role") == "viewer",
              f"with that token grace lists it, shared with her through the team ({status}: via {listed[0].get('via') if listed else None})")
        status, hers = bearer(grace_cli, there)
        check(status == 200 and (hers.get("access") or {}).get("via") == path, f"... and reads it ({status})")
        status, said = bearer(grace_cli, there, "PATCH", {"title": f"Grace's again {run}"})
        check(status == 403, f"... and, a viewer again, can't change it ({status})")

        # Grace's agent token, which names no groups: the server asks Keycloak for hers
        # (teams.current_groups), an answer at most a minute old.
        status, agent = page("grace", "/ui/api/agents/token", "POST")
        token = agent.get("token")
        check(status == 200 and bool(token), f"grace has an agent token ({status})")
        meeting, waited, listed = f"{space}/{sid}", time.monotonic(), []
        while token:
            # By a word of its title (the run's), as the list gives 20 at a time and earlier runs'
            # meetings stay.
            asked = mcp(token, "list_meetings", {"query": run, "limit": 200})
            listed = [m for m in (asked.get("structuredContent") or {}).get("meetings", []) if m.get("id") == meeting]
            if listed or time.monotonic() - waited > GROUPS_WITHIN:
                break
            time.sleep(5)
        opened = mcp(token, "get_meeting", {"meeting": meeting}) if token else {}
        check(bool(listed) and (listed[0].get("shared") or {}).get("role") == "viewer" and opened.get("isError") is False,
              f"grace's agent token lists and opens it, by her groups at Keycloak (within {time.monotonic() - waited:.0f} s)")

        # Taken back.
        status, said = share("ada", sid, [])
        check(status == 200 and said.get("shares") == [], f"ada takes it back ({status})")
        status, _ = bearer(grace_cli, there)
        _, found = bearer(grace_cli, "/ui/api/shared")
        check(status == 404 and sid not in json.dumps(found), f"grace gets 404 for it, and lists it no more ({status})")
        gone = mcp(token, "get_meeting", {"meeting": meeting}) if token else {}
        check(not token or gone.get("isError") is True, "... nor does her agent token have it")

        # Ada, an admin, opens a meeting of grace's: the trail is grace's to see.
        status, imported = page("grace", f"/ui/api/import/media?name=kind-grace-{run}.m4a&transcribe=0", "POST", raw=clip,
                                headers={"Content-Type": "application/octet-stream"})
        own = imported.get("id")
        if own:
            made["grace"] = own
        _, accounts = page("ada", "/ui/api/admin/accounts")
        # grace's space is the one her meeting went to: a cluster whose realm was renamed keeps the
        # spaces made under the old name beside it (up.sh says so), the same username on each.
        key, status, listed = None, None, {}
        for candidate in [a.get("key") for a in accounts.get("accounts", []) if a.get("username") == "grace"]:
            status, listed = page("ada", f"/ui/api/admin/accounts/{candidate}/sessions")
            if any(s.get("id") == own for s in listed.get("sessions", [])):
                key = candidate
                break
        entry = next((s for s in listed.get("sessions", []) if s.get("id") == own), {})
        check(bool(own) and status == 200 and entry.get("space") == key and "title" not in entry,
              f"ada, an admin, finds grace's meeting among hers, without its title ({status})")
        status, hers = page("ada", f"/ui/api/shared/{key}/{own}")
        seen = hers.get("access") or {}
        check(status == 200 and seen.get("role") == "admin" and seen.get("mayEdit") is False and "adminOpens" not in hers,
              f"ada opens it as an admin, and her answer has no adminOpens ({status}: {seen.get('role')})")
        check(status == 200 and "statistics" in hers and "talkover" in hers, f"... and has how much each person spoke ({status})")
        status, said = page("ada", f"/ui/api/shared/{key}/{own}", "PATCH", {"title": f"Ada's {run}"})
        check(status == 403, f"... and can't change what is in it ({status})")
        status, mine = page("grace", f"/ui/api/sessions/{own}")
        opens = mine.get("adminOpens") or []
        check(status == 200 and any(o.get("subject") == ada and o.get("username") == "ada" for o in opens),
              f"grace's answer for it says ada opened it ({status}: {[o.get('username') for o in opens]})")
        check(status == 200 and "statistics" not in mine and "talkover" not in mine,
              f"... and not how much each person spoke in her own meeting: she is no admin ({status})")
    finally:
        for who, what in (("ada", made.get("ada")), ("grace", made.get("grace"))):
            if what:
                status, _ = page(who, f"/ui/api/sessions/{what}", "DELETE")
                check(status in (200, 204), f"{who}'s meeting {what} is deleted ({status})")
        if made.get("team"):
            status, _ = page("ada", f"/ui/api/teams/{made['team']}", "DELETE")
            check(status == 204, f"the team is deleted ({status})")


def cli_token(issuer: str, user: str, password: str) -> str | None:
    """A person's access token from the test realm's command-line client (a password grant,
    which only the test realm allows), as a script would hold one."""
    status, _, body = Browser().one(issuer + "/protocol/openid-connect/token", {
        "grant_type": "password", "client_id": "audiocool-cli", "username": user, "password": password, "scope": "openid"})
    return json.loads(body).get("access_token") if status == 200 else None


def kept_apart(app: str, browsers: dict[str, "Browser"], cli: Callable[[str], str | None], clip: bytes,
               pairing: bool = True) -> tuple[dict[str, str], dict[str, str]]:
    """With sign-in on, each person's meetings are theirs: made by their phone's own code, seen
    in their lists, search and by id, and by nobody else's page, code, agent token or
    command-line token; admin rights come with the browser's sign-in only.

    With pairing off (``pairing`` False), nobody is given a pairing code or makes one, nor an
    admin for them; the meetings are imported through each person's page instead; and the
    phone's API lets nobody in: whatever passes the proxy, the server answers 403 with its words
    (PAIRING_OFF), and what doesn't (no sign-in, an agent token, a made-up code) the proxy
    answers 401 (where there is no proxy, local.py, the server answers that 403 too)."""
    run = secrets.token_hex(4)
    ui = {"X-AudioCool": "1"}

    def page(user: str, path: str, method: str = "GET"):
        status, _, body = browsers[user].one(app + path, headers=ui, method=method, body=b"" if method != "GET" else None)
        return status, body

    def bearer(token: str, path: str, method: str = "GET", body: bytes | None = None, extra: dict | None = None):
        headers = {"Authorization": f"Bearer {token}", **(extra or {})}
        if body is not None:
            headers.setdefault("Content-Type", "application/json")
        status, _, answer = Browser().one(app + path, headers=headers, body=body, method=method)
        return status, answer

    def mcp(token: str, tool: str, arguments: dict):
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
        return bearer(token, "/mcp", "POST", json.dumps(message).encode(), {"Accept": "application/json, text/event-stream"})

    # Each person's own pairing code (where phones pair) and agent token, from their own page.
    code, agent = {}, {}
    for user in ("ada", "grace"):
        status, body = page(user, "/ui/api/pair")
        code[user] = json.loads(body).get("token") if status == 200 else None
        if not pairing:
            again, made = page(user, "/ui/api/pair/reset", "POST")
            check(status == 403 and PAIRING_OFF in body and again == 403 and PAIRING_OFF in made and '"token"' not in body + made,
                  f"pairing off: {user}'s page is given no pairing code, nor makes one ({status}, {again})")
        status, body = page(user, "/ui/api/agents/token", "POST")
        agent[user] = json.loads(body).get("token") if status == 200 else None
    if pairing:
        check(all(code.values()) and code["ada"] != code["grace"], "ada and grace each have a pairing code of their own")
    check(all(agent.values()) and agent["ada"] != agent["grace"], "ada and grace each have an agent token of their own")
    if not ((all(code.values()) or not pairing) and all(agent.values())):
        return {}, {}

    # Each makes a meeting with their phone's code: the session, then the public-domain clip. With
    # pairing off, with their page's import: the clip made a file of their own by a free box after
    # its last (the same sound, but no file the library has had, which would give the meeting it
    # made then: shared() imports the clip as it is).
    sid, word, rec = {}, {}, {}
    for user in ("ada", "grace"):
        sid[user], word[user], rec[user] = f"kind-{user}-{run}", f"{user}word{run}", "r1"
        if not pairing:
            tag = f"kind {user} {run}".encode()
            name = urllib.parse.quote(f"Meeting {word[user]}.m4a")
            status, _, body = browsers[user].one(app + f"/ui/api/import/media?name={name}&transcribe=0", method="POST",
                                                 headers={**ui, "Content-Type": "application/octet-stream"},
                                                 body=clip + (8 + len(tag)).to_bytes(4, "big") + b"free" + tag)
            sid[user] = (json.loads(body).get("id") if status == 201 else None) or ""
            _, there = page(user, f"/ui/api/sessions/{sid[user]}") if sid[user] else (None, "{}")
            rec[user] = ((json.loads(there).get("session") or {}).get("recordings") or [{}])[0].get("id") or ""
            check(bool(sid[user] and rec[user]), f"pairing off: {user}'s page imports a meeting (public-domain clip) ({status})")
            continue
        now = int(time.time() * 1000)
        session = {"id": sid[user], "version": 1, "title": f"Meeting {word[user]}", "createdAt": now, "updatedAt": now,
                   "recordings": [{"id": "r1", "file": "recording-1.m4a", "durationMs": 11000, "createdAt": now}],
                   "notes": [{"id": "n1", "text": f"A note of {user}'s about {word[user]}", "createdAt": now}]}
        status, body = bearer(code[user], f"/api/v1/sessions/{sid[user]}", "PUT", json.dumps({"session": session, "files": {}}).encode())
        made = status == 200
        status, _ = bearer(code[user], f"/api/v1/sessions/{sid[user]}/files/recording-1.m4a", "PUT", clip, {"Content-Type": "application/octet-stream"})
        check(made and status == 204, f"{user}'s phone, with {user}'s code, sends a meeting and its recording (public-domain clip) ({status})")
    if not all(sid.values()):
        return {}, {}
    other = {"ada": "grace", "grace": "ada"}

    def refused(status: int, body: str) -> bool:
        """Pairing off: the phone's API answered 401 (the proxy, for what isn't signed in) or 403
        with the server's words, and nothing of either meeting in it."""
        return (status == 401 or (status == 403 and PAIRING_OFF in body)) and not any(s in body for s in sid.values())

    for user in ("ada", "grace"):
        them = other[user]
        status, body = page(user, "/ui/api/sessions")
        check(status == 200 and sid[user] in body and sid[them] not in body, f"{user}'s page lists {user}'s meeting and not {them}'s ({status})")
        status, body = page(user, f"/ui/api/search?q={word[user]}")
        mine = status == 200 and json.loads(body).get("total", 0) > 0
        status, body = page(user, f"/ui/api/search?q={word[them]}")
        check(mine and status == 200 and json.loads(body).get("total") == 0 and sid[them] not in body,
              f"{user}'s search finds {user}'s words and not {them}'s")
        status, _ = page(user, f"/ui/api/sessions/{sid[user]}")
        theirs, _ = page(user, f"/ui/api/sessions/{sid[them]}")
        audio, _ = page(user, f"/ui/api/sessions/{sid[them]}/audio/{rec[them]}")
        check(status == 200 and theirs == 404 and audio == 404, f"by id, {user}'s page opens {user}'s meeting, not {them}'s nor its sound ({status}, {theirs}, {audio})")
        if not pairing:
            # What passes the proxy on the phone's API (a command-line token, the signed-in
            # browser) is the server's to refuse.
            status, body = bearer(cli(user) or "x", "/api/v1/sessions")
            check(status == 403 and refused(status, body), f"pairing off: {user}'s command-line token is refused on the phone's API, by the server ({status})")
            status, _, body = browsers[user].one(app + "/api/v1/sessions", headers=ui)
            check(status == 403 and refused(status, body), f"pairing off: so is {user}'s browser, signed in ({status})")
            status, _, body = browsers[user].one(app + f"/api/v1/sessions/{sid[user]}/files/recording-1.m4a", headers={**ui, "Content-Type": "application/octet-stream"},
                                                 body=b"x", method="PUT")
            check(status == 403 and refused(status, body), f"pairing off: nor can it put a file into {user}'s meeting by the phone's API ({status})")
        else:
            status, body = bearer(code[user], "/api/v1/sessions")
            check(status == 200 and sid[user] in body and sid[them] not in body, f"{user}'s code lists {user}'s meeting and not {them}'s on the phone's API ({status})")
            status, _ = bearer(code[user], f"/api/v1/sessions/{sid[them]}")
            check(status == 404, f"{user}'s code can't open {them}'s meeting ({status})")
            status, _ = bearer(code[user], f"/api/v1/sessions/{sid[them]}/files/recording-1.m4a", "PUT", b"x", {"Content-Type": "application/octet-stream"})
            check(status == 404, f"{user}'s code can't put a file into {them}'s meeting ({status})")
        def result(status: int, body: str) -> dict:
            return json.loads(body).get("result", {}) if status == 200 else {}
        ids = [m["id"] for m in result(*mcp(agent[user], "list_meetings", {})).get("structuredContent", {}).get("meetings", [])]
        opened = result(*mcp(agent[user], "get_meeting", {"meeting": sid[user]}))
        theirs = result(*mcp(agent[user], "get_meeting", {"meeting": sid[them]}))
        found = result(*mcp(agent[user], "search", {"query": word[user]})).get("structuredContent", {}).get("total")
        not_found = result(*mcp(agent[user], "search", {"query": word[them]})).get("structuredContent", {}).get("total")
        check(sid[user] in ids and sid[them] not in ids and opened.get("isError") is False and theirs.get("isError") is True
              and found and not_found == 0,
              f"{user}'s agent token lists, opens and finds {user}'s meetings only (listed {len(ids)}, found {found} of "
              f"{user}'s words and {not_found} of {them}'s; {them}'s meeting: {(theirs.get('content') or [{}])[0].get('text', '')[:40]!r})")

    # Codes and tokens used where they don't belong.
    ada_cli = cli("ada")
    if pairing:
        status, _ = bearer(code["grace"], "/mcp", "POST", b'{"jsonrpc":"2.0","id":1,"method":"ping"}')
        check(status == 401, f"grace's pairing code is no agent token ({status})")
    status, body = bearer(agent["grace"], "/api/v1/sessions")
    check(status == 401 if pairing else refused(status, body), f"grace's agent token is no pairing code ({status})")
    status, body = bearer("ABCDEFGHJKLMNPQR", "/api/v1/sessions")
    check(status == 401 if pairing else refused(status, body), f"a made-up code gets nothing ({status})")
    if pairing:
        status, _, body = browsers["ada"].one(app + "/ui/api/sessions", headers={**ui, "Authorization": f"Bearer {code['grace']}"})
        check(status in (401, 403) or (status == 200 and sid["grace"] not in body),
              f"ada's page can't use grace's code ({status})")
        status, body = bearer(code["grace"], "/api/v1/sessions", extra={"X-Forwarded-Access-Token": ada_cli or "x"})
        check(sid["ada"] not in body, f"grace's code with ada's token beside it gets nothing of ada's ({status})")
    # A phone's meeting sent with the id of ada's: with grace's code, grace's own; with pairing
    # off, refused, a made-up code's and a command-line token's alike.
    taken = json.dumps({"session": {"id": sid["ada"], "title": f"Taken {run}", "recordings": []}, "files": {}}).encode()
    for sender in ([code["grace"]] if pairing else ["ABCDEFGHJKLMNPQR", cli("grace") or "x"]):
        status, body = bearer(sender, f"/api/v1/sessions/{sid['ada']}", "PUT", taken)
        _, mine = page("ada", f"/ui/api/sessions/{sid['ada']}")
        check(f"Meeting {word['ada']}" in mine and f"Taken {run}" not in mine and (pairing or refused(status, body)),
              f"a meeting grace's phone sends with the id of ada's is grace's own; ada's is as it was ({status})" if pairing
              else f"pairing off: a phone's meeting sent with the id of ada's is refused, {'a made-up code' if sender == 'ABCDEFGHJKLMNPQR' else 'by a command-line token'}; ada's is as it was ({status})")

    # Admin rights: through the browser only.
    status, body = page("ada", "/ui/api/admin/accounts")
    check(status == 200 and len(json.loads(body).get("accounts", [])) >= 2, f"ada (an admin), signed in through the browser, gets the admin settings ({status})")
    if not pairing:
        keys = [a.get("key") for a in (json.loads(body).get("accounts", []) if status == 200 else []) if a.get("username") == "grace"]
        status, body = page("ada", f"/ui/api/admin/accounts/{keys[0]}/pairing", "POST") if keys else (None, "")
        check(status == 403 and PAIRING_OFF in body and '"token"' not in body, f"pairing off: ada, an admin, makes grace no new pairing code ({status})")
    _, body = page("ada", "/ui/api/info")
    check((json.loads(body).get("signedIn") or {}).get("admin") is True, "... and her page says she is an admin")
    status, _ = page("grace", "/ui/api/admin/accounts")
    check(status == 403, f"grace (not an admin) doesn't get them ({status})")
    check(ada_cli is not None, "ada gets a command-line token from the test realm's command-line client")
    if ada_cli:
        status, body = bearer(ada_cli, "/ui/api/sessions")
        check(status == 200 and sid["ada"] in body and sid["grace"] not in body, f"ada's command-line token has her own meetings ({status})")
        status, _ = bearer(ada_cli, "/ui/api/admin/accounts")
        check(status == 403, f"ada's command-line token doesn't get the admin settings ({status})")

    # Mallory, who is in neither group.
    mallory_cli = cli("mallory")
    for path in ("/ui/api/sessions", "/api/v1/sessions", "/ui/api/admin/accounts"):
        status, body = bearer(mallory_cli or "x", path)
        check(status in (401, 403) and sid["ada"] not in body and sid["grace"] not in body, f"mallory's token gets nothing at {path} ({status})")
    status, _, body = browsers["mallory"].one(app + "/ui/api/sessions", headers=ui)
    check(status in (401, 403), f"mallory's browser gets nothing ({status})")
    print("     (mallory's token: " + ("the realm gives her one; AudioCool refuses it)" if mallory_cli else "the realm gave none)"), flush=True)
    return sid, word


if __name__ == "__main__":
    sys.exit(main())
