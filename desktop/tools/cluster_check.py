"""A person's whole way through a deployed AudioCool, in a real browser: signing in at the
provider, recording, the transcript, signing out, and the next person on the same browser.

    .venv/bin/python tools/cluster_check.py                 the kind cluster (deploy/kind)
    .venv/bin/python tools/cluster_check.py --app URL --issuer URL --state DIR
    .venv/bin/python tools/cluster_check.py --stand-in      a stand-in started here (below)

Headless Chrome (muted), one profile for everything, as on a computer that people take turns at.
Its fake microphone plays a public-domain clip (``--clip``, desktop/tests/data/jfk.m4a) again and
again. The steps:

1. Nobody signed in: the public address sends the browser to the provider's sign-in page, and
   the page's API answers 401.
2. The first person (``--first``, ada) types a username and password at the provider and lands
   on AudioCool, signed in as themselves.
3. They record a short meeting on the Record page, and the transcript comes (with
   ``--expect``'s word in it). Their phone, with their own pairing code from their page, sends
   a second meeting with a photo, which their page shows (on a server with pairing off, as its
   page is told, the page gives no code, and no phone sends anything).
4. They sign out with the page's Sign out, in the menu of their account (their initials at the
   end of the top bar). Going Back shows nothing of theirs, and AudioCool can't be opened again
   without the password: it asks for it, and a wrong one gets nowhere.
5. The second person (``--second``, grace) signs in on the same browser and sees none of the
   first one's meetings, ids or pictures: not in their lists, search, jobs or people, not by
   id, not on the pages, and not from the browser's cache.
6. Somebody outside the users group (``--outsider``, mallory) gets their password right and is
   refused all the same: a page that says so, with nothing of the app's on it, and a way to sign
   out at the address the page's own Sign out goes to. They use it, and AudioCool asks for a
   password again.
7. The first person signs in after them on the same browser, and gets in: one refused sign-in
   doesn't keep everybody after it out.

Against a cluster: the address, the issuer and the people's passwords default to the kind
harness's (deploy/kind/env.sh; the passwords up.sh made, in its state folder, one file
``<name>-password`` each). Names ending in ``.test`` are sent to 127.0.0.1, by Chrome and by
this script, as the harness publishes them. An http address that isn't this computer's is
taken as a secure context (Chrome's ``--unsafely-treat-insecure-origin-as-secure``) so that the
page may have the microphone. The transcript comes from whatever model the cluster has: give
``--expect`` a word the clip has (the default, "country") or an empty one to take any text.

The stand-in (``--stand-in``) is for when there is no cluster. It runs, in this process and on
this computer only:
- AudioCool itself (this checkout), with sign-in on and the stand-in engines of the tests (no
  model: the transcript is the fake engine's, so ``--expect`` is its words);
- a provider of its own (a Keycloak-shaped issuer at http://keycloak.stand-in.test:<port>): its
  discovery document and key set (RS256), which the app fetches over HTTP as it would from
  Keycloak; a sign-in form with Keycloak's ids; a session cookie of its own, so that a second
  visit within the session needs no password; access tokens with Keycloak's claims
  (typ Bearer, azp, aud, groups as full paths); an end-session address that asks before it
  signs out, as Keycloak does without an id_token_hint;
- a reverse proxy in front of the app (http://audiocool.stand-in.test:<port>) that plays
  oauth2-proxy with the chart's switches: a page asked for without a session goes straight to
  the provider (--skip-provider-button), /ui/api/ answers 401 instead (--api-route), /api/,
  /mcp, /healthz and /readyz pass without its sign-in and without any X-Forwarded-Access-Token
  a client sent (--skip-auth-route, --skip-auth-strip-headers), a session cookie after the
  callback (with a CSRF cookie for its state), whoever signs in let through whatever their
  groups (the chart gives no --allowed-group: the app turns away whoever is in neither, and
  stops the codes of somebody who has left), the browser's own headers passed on as they came
  (``Accept`` and ``Sec-Fetch-Mode`` among them, by which the server tells a page's request from
  a script's), the access token forwarded as
  X-Forwarded-Access-Token and refreshed before it runs out while the provider's session lasts, and /oauth2/sign_out, which ends its
  own session and the provider's (--backend-logout-url, as the chart sets it) and goes to ``rd``
  if that is on a whitelisted host (the app's or the provider's).
  ``--stand-in-proxy-sign-out-only`` has it end only its own session, as the chart's
  ``oauth2Proxy.endProviderSession: false`` does;
- the server's settings as the chart renders them: where the page's Sign out goes
  (AUDIOCOOL_SIGNOUT_URL, ``<public address>/oauth2/sign_out?rd=%2F``) and the public address
  (AUDIOCOOL_PUBLIC_URL).

What the stand-in proves: that the page, the app's sign-in and its spaces hold up through a
browser's whole round of redirects, cookies and a shared profile, by the same steps as against
the cluster. What it doesn't: that oauth2-proxy, Keycloak, the ingress and the chart behave as
the stand-in does (they are imitated from their documentation and the chart's switches, not
run), anything about TLS, the image or the cluster's network, or a real model's transcript.
Only a run against the cluster shows those.

``--shots DIR`` saves a screenshot after each step. Needs Chrome or Chromium on the PATH, and the
app's own environment (PyJWT and cryptography for the stand-in).
"""

from __future__ import annotations

import argparse
import html
import http.client
import http.cookies
import http.server
import json
import os
import re
import secrets
import shutil
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
from pathlib import Path

import numpy as np

DESKTOP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DESKTOP))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from record_check import Chrome, Tab, free_port  # noqa: E402

REPO = DESKTOP.parent
#: The kind harness's own (deploy/kind/env.sh): its invented names, ports and realm.
KIND_APP = "http://audiocool.audiocool.test:28480"
KIND_ISSUER = "http://keycloak.audiocool.test:28481/realms/audiocool"
KIND_STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "audiocool-kind"
CLIP = DESKTOP / "tests" / "data" / "jfk.m4a"

def send_test_names_to_loopback() -> None:
    """Names under .test (which can never be a real host's) are this computer's, in this process."""
    if getattr(socket.getaddrinfo, "loopback_for_test_names", False):
        return
    original = socket.getaddrinfo

    def getaddrinfo(host, *args, **kwargs):
        if isinstance(host, str) and host.rstrip(".").endswith(".test"):
            host = "127.0.0.1"
        return original(host, *args, **kwargs)

    getaddrinfo.loopback_for_test_names = True
    socket.getaddrinfo = getaddrinfo


# -- the stand-in -------------------------------------------------------------------------------

USERS, ADMINS = "/audiocool-users", "/audiocool-admins"
#: The stand-in's people, as the kind harness's realm has them (deploy/kind/realm.json).
PEOPLE = {
    "ada": {"name": "Ada Example", "groups": [USERS, ADMINS]},
    "grace": {"name": "Grace Example", "groups": [USERS]},
    "mallory": {"name": "Mallory Example", "groups": ["/other-team"]},
}
CLIENT = "audiocool"
TOKEN_SECONDS = 300
HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "trailers",
              "transfer-encoding", "upgrade"}


def cookie_of(headers, name: str) -> str | None:
    jar = http.cookies.SimpleCookie()
    for value in headers.get_all("Cookie") or []:
        try:
            jar.load(value)
        except http.cookies.CookieError:
            continue
    return jar[name].value if name in jar else None


def page(title: str, body: str, status: int = 200) -> tuple[int, dict, bytes]:
    text = f"<!doctype html><html><head><meta charset=utf-8><title>{html.escape(title)}</title></head><body>{body}</body></html>"
    return status, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}, text.encode()


class Handler(http.server.BaseHTTPRequestHandler):
    """Hands each request to ``self.server.answer(handler)``, which gives (status, headers, body)."""

    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:  # quiet
        pass

    def body(self) -> bytes:
        if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
            out = b""
            while True:
                size = int(self.rfile.readline().split(b";")[0].strip() or b"0", 16)
                if size == 0:
                    while self.rfile.readline() not in (b"\r\n", b"\n", b""):
                        pass
                    return out
                out += self.rfile.read(size)
                self.rfile.readline()
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def handle_one(self) -> None:
        try:
            status, headers, body = self.server.answer(self)
        except Exception as e:  # noqa: BLE001 (a stand-in: say what went wrong, and go on)
            status, headers, body = page("Stand-in error", f"<p>{html.escape(repr(e))}</p>", 502)
        self.send_response(status)
        for name, value in headers.items():
            for one in value if isinstance(value, list) else [value]:
                self.send_header(name, one)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = handle_one


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, answer):
        super().__init__(("127.0.0.1", port), Handler)
        self.answer = answer
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def handle_error(self, request, client_address) -> None:
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):  # (a browser lets connections go as it likes)
            super().handle_error(request, client_address)


class StandInProvider:
    """A Keycloak-shaped provider: discovery, keys, a sign-in form, its own session, tokens."""

    def __init__(self, port: int, passwords: dict[str, str], redirect_uri: str, app_origin: str):
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa

        self.jwt = jwt
        self.origin = f"http://keycloak.stand-in.test:{port}"
        self.issuer = f"{self.origin}/realms/audiocool"
        self.passwords = passwords
        self.redirect_uri, self.app_origin = redirect_uri, app_origin
        self.subjects = {user: str(uuid.uuid4()) for user in PEOPLE}
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = secrets.token_hex(8)
        self.sessions: dict[str, str] = {}      # the provider's session (its cookie) -> who
        self.codes: dict[str, tuple[str, float]] = {}  # code -> (session, when)
        self.pending: dict[str, dict] = {}      # a sign-in form's own id -> the request it answers
        self.lock = threading.Lock()
        self.server = Server(port, self.answer)

    # What the proxy asks of it directly (a token request, in oauth2-proxy's case).
    def exchange(self, code: str) -> str | None:
        with self.lock:
            session, made = self.codes.pop(code, (None, 0.0))
        return session if session and time.time() - made < 60 and session in self.sessions else None

    def token(self, session: str) -> tuple[str, float] | None:
        """A fresh access token for the provider's ``session``; None once it has ended."""
        who = self.sessions.get(session)
        if who is None:
            return None
        now = int(time.time())
        person = PEOPLE[who]
        first, last = person["name"].split(" ", 1)
        claims = {"exp": now + TOKEN_SECONDS, "iat": now, "jti": secrets.token_hex(8), "iss": self.issuer,
                  "aud": [CLIENT, "account"], "sub": self.subjects[who], "typ": "Bearer", "azp": CLIENT, "sid": session,
                  "scope": "openid profile email groups", "email_verified": True, "name": person["name"],
                  "preferred_username": who, "given_name": first, "family_name": last, "email": f"{who}@audiocool.test",
                  "groups": person["groups"]}
        return self.jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": self.kid}), float(claims["exp"])

    def groups(self, session: str) -> list[str]:
        return PEOPLE[self.sessions[session]]["groups"] if session in self.sessions else []

    def end(self, session: str | None) -> None:
        with self.lock:
            self.sessions.pop(session or "", None)

    def form(self, request: dict, error: str = "") -> tuple[int, dict, bytes]:
        form_id = secrets.token_urlsafe(12)
        with self.lock:
            self.pending[form_id] = request
        action = f"{self.issuer}/login-actions/authenticate?session_code={form_id}"
        said = f'<div id="input-error" role="alert">{html.escape(error)}</div>' if error else ""
        return page("Sign in to audiocool", f"""<h1 id="kc-page-title">Sign in to your account</h1>{said}
<form id="kc-form-login" action="{html.escape(action)}" method="post">
<label for="username">Username or email</label> <input id="username" name="username" autofocus autocomplete="username">
<label for="password">Password</label> <input id="password" name="password" type="password" autocomplete="current-password">
<input type="hidden" id="id-hidden-input" name="credentialId" value="">
<button id="kc-login" name="login" type="submit">Sign In</button></form>""")

    def answer(self, h: Handler) -> tuple[int, dict, bytes]:
        url = urllib.parse.urlsplit(h.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        path = url.path.removeprefix("/realms/audiocool")
        body = h.body()
        if path == "/.well-known/openid-configuration":
            doc = {"issuer": self.issuer, "authorization_endpoint": f"{self.issuer}/protocol/openid-connect/auth",
                   "token_endpoint": f"{self.issuer}/protocol/openid-connect/token",
                   "jwks_uri": f"{self.issuer}/protocol/openid-connect/certs",
                   "end_session_endpoint": f"{self.issuer}/protocol/openid-connect/logout"}
            return 200, {"Content-Type": "application/json"}, json.dumps(doc).encode()
        if path == "/protocol/openid-connect/certs":
            public = self.jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
            keys = {"keys": [{**public, "kid": self.kid, "use": "sig", "alg": "RS256"}]}
            return 200, {"Content-Type": "application/json"}, json.dumps(keys).encode()
        if path == "/protocol/openid-connect/auth":
            if query.get("client_id") != CLIENT or query.get("redirect_uri") != self.redirect_uri or query.get("response_type") != "code":
                return page("Error", "<p>Invalid parameter: redirect_uri</p>", 400)
            session = cookie_of(h.headers, "KEYCLOAK_SESSION")
            if session in self.sessions:
                return self.back_with_code(session, query)
            return self.form(query)
        if path == "/login-actions/authenticate" and h.command == "POST":
            form = dict(urllib.parse.parse_qsl(body.decode()))
            with self.lock:
                request = self.pending.pop(query.get("session_code", ""), None)
            if request is None:
                return page("Page has expired", "<p>Page has expired.</p>", 400)
            user = form.get("username", "")
            if user not in self.passwords or not secrets.compare_digest(form.get("password", ""), self.passwords[user]):
                return self.form(request, "Invalid username or password.")
            session = secrets.token_urlsafe(24)
            with self.lock:
                self.sessions[session] = user
            return self.back_with_code(session, request)
        if path == "/protocol/openid-connect/logout":
            fields = dict(urllib.parse.parse_qsl(body.decode())) if h.command == "POST" else query
            back = fields.get("post_logout_redirect_uri", "")
            if back and not back.startswith(self.app_origin + "/"):
                return page("Error", "<p>Invalid redirect uri</p>", 400)
            if h.command == "GET":  # without an id_token_hint, Keycloak asks first
                hidden = "".join(f'<input type="hidden" name="{html.escape(k)}" value="{html.escape(v)}">' for k, v in fields.items())
                return page("Logging out", f"""<h1>Logging out</h1><p>Do you want to log out?</p>
<form id="kc-logout-form" method="post" action="{self.issuer}/protocol/openid-connect/logout">{hidden}
<button id="kc-logout" name="confirmLogout" type="submit">Logout</button></form>""")
            self.end(cookie_of(h.headers, "KEYCLOAK_SESSION"))
            gone = "KEYCLOAK_SESSION=; Path=/realms/audiocool/; Max-Age=0; HttpOnly; SameSite=Lax"
            if back:
                return 302, {"Location": back, "Set-Cookie": gone}, b""
            status, headers, text = page("Signing out", "<p>You are logged out.</p>")
            return status, {**headers, "Set-Cookie": gone}, text
        return page("Not found", "<p>Page not found</p>", 404)

    def back_with_code(self, session: str, request: dict) -> tuple[int, dict, bytes]:
        code = secrets.token_urlsafe(24)
        with self.lock:
            self.codes[code] = (session, time.time())
        back = request["redirect_uri"] + "?" + urllib.parse.urlencode({"state": request.get("state", ""), "code": code})
        return 302, {"Location": back, "Set-Cookie": f"KEYCLOAK_SESSION={session}; Path=/realms/audiocool/; HttpOnly; SameSite=Lax"}, b""


class StandInProxy:
    """oauth2-proxy as the chart sets it up, in front of the app at ``upstream`` (a port on 127.0.0.1)."""

    API_ROUTES = re.compile(r"^/ui/api/|^/mcp$|^/api/")
    SKIP_AUTH = re.compile(r"^/(healthz|readyz)$|^/api/|^/mcp$")
    COOKIE, CSRF = "_oauth2_proxy", "_oauth2_proxy_csrf"

    def __init__(self, port: int, upstream: int, backend_logout: bool):
        self.port, self.upstream, self.backend_logout = port, upstream, backend_logout
        self.host = f"audiocool.stand-in.test:{port}"
        self.origin = f"http://{self.host}"
        self.provider: StandInProvider | None = None
        self.sessions: dict[str, dict] = {}   # its cookie -> {"provider": session, "token", "expires"}
        self.lock = threading.Lock()
        self.server = Server(port, self.answer)

    def allowed(self, rd: str) -> bool:
        """--whitelist-domain: a path on this site, or the app's or the provider's host."""
        if rd.startswith("/") and not rd.startswith("//"):
            return True
        parts = urllib.parse.urlsplit(rd)
        return parts.scheme in ("http", "https") and parts.netloc in (self.host, urllib.parse.urlsplit(self.provider.origin).netloc)

    def session_of(self, h: Handler) -> dict | None:
        value = cookie_of(h.headers, self.COOKIE)
        with self.lock:
            found = self.sessions.get(value or "")
        if found is None:
            return None
        if found["expires"] - time.time() < 60:  # --cookie-refresh: a new token while the provider's session lasts
            fresh = self.provider.token(found["provider"])
            if fresh is None:
                with self.lock:
                    self.sessions.pop(value, None)
                return None
            found["token"], found["expires"] = fresh
        return found

    def answer(self, h: Handler) -> tuple[int, dict, bytes]:
        url = urllib.parse.urlsplit(h.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        if url.path == "/oauth2/start":
            return self.start(query.get("rd", "/"))
        if url.path == "/oauth2/callback":
            h.body()
            state = query.get("state", "")
            nonce, _, rd = state.partition(":")
            if not nonce or cookie_of(h.headers, self.CSRF) != nonce:
                return page("Forbidden", "<p>Unable to find a valid CSRF token. Please try again.</p>", 403)
            session = self.provider.exchange(query.get("code", ""))
            if session is None:
                return page("Internal Server Error", "<p>Error redeeming code</p>", 500)
            token, expires = self.provider.token(session)
            value = secrets.token_urlsafe(32)
            with self.lock:
                self.sessions[value] = {"provider": session, "token": token, "expires": expires}
            rd = urllib.parse.unquote(rd) or "/"
            return 302, {"Location": rd if self.allowed(rd) else "/",
                         "Set-Cookie": [f"{self.COOKIE}={value}; Path=/; HttpOnly; SameSite=Lax",
                                        f"{self.CSRF}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"]}, b""
        if url.path == "/oauth2/sign_out":
            h.body()
            value = cookie_of(h.headers, self.COOKIE)
            with self.lock:
                ended = self.sessions.pop(value or "", None)
            if ended and self.backend_logout:
                self.provider.end(ended["provider"])
            rd = query.get("rd", "")
            return 302, {"Location": rd if rd and self.allowed(rd) else "/",
                         "Set-Cookie": f"{self.COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"}, b""
        if self.SKIP_AUTH.search(url.path):
            return self.forward(h, None)
        session = self.session_of(h)
        if session is None:
            h.body()
            if self.API_ROUTES.search(url.path):
                return 401, {"Content-Type": "text/plain; charset=utf-8"}, b"Unauthorized"
            return self.start(h.path)
        return self.forward(h, session["token"])

    def start(self, rd: str) -> tuple[int, dict, bytes]:
        nonce = secrets.token_urlsafe(16)
        auth = self.provider.issuer + "/protocol/openid-connect/auth?" + urllib.parse.urlencode({
            "client_id": CLIENT, "redirect_uri": self.origin + "/oauth2/callback", "response_type": "code",
            "scope": "openid profile email groups", "state": f"{nonce}:{urllib.parse.quote(rd, safe='')}"})
        return 302, {"Location": auth, "Set-Cookie": f"{self.CSRF}={nonce}; Path=/; Max-Age=900; HttpOnly; SameSite=Lax"}, b""

    def forward(self, h: Handler, token: str | None) -> tuple[int, dict, bytes]:
        body = h.body()
        headers = {}
        for name, value in h.headers.items():
            lower = name.lower()
            if lower in HOP_BY_HOP or lower in ("host", "content-length", "x-forwarded-access-token", "x-forwarded-for",
                                                "x-forwarded-proto", "x-forwarded-host", "x-forwarded-user", "x-forwarded-email"):
                continue
            headers[name] = value
        headers.update({"Host": self.host, "X-Forwarded-For": h.client_address[0], "X-Forwarded-Proto": "http",
                        "X-Forwarded-Host": self.host})
        if token is not None:
            headers["X-Forwarded-Access-Token"] = token
        if body or h.command in ("POST", "PUT", "PATCH"):
            headers["Content-Length"] = str(len(body))
        connection = http.client.HTTPConnection("127.0.0.1", self.upstream, timeout=120)
        try:
            connection.request(h.command, h.path, body=body or None, headers=headers)
            answer = connection.getresponse()
            data = answer.read()
            out: dict[str, list[str]] = {}
            for name, value in answer.getheaders():
                if name.lower() not in HOP_BY_HOP and name.lower() != "content-length":
                    out.setdefault(name, []).append(value)
            return answer.status, out, data
        finally:
            connection.close()


def start_stand_in(work: Path, backend_logout: bool) -> tuple[str, str, dict[str, str], callable]:
    """AudioCool with sign-in on, behind the stand-in proxy and provider: (address, issuer,
    passwords, stop)."""
    import uvicorn

    from audiocool_desktop import auth
    from audiocool_desktop.app import App
    from audiocool_desktop.config import Config
    from audiocool_desktop.engines import ModelSpec, Registry
    from audiocool_desktop.engines.fake import FakeEngine, FakeLive
    from audiocool_desktop.server import create_app
    from audiocool_desktop.summaries import Summaries

    send_test_names_to_loopback()  # (the app fetches the provider's keys by its name)
    passwords = {user: secrets.token_hex(12) for user in PEOPLE}
    app_port, proxy_port, provider_port = free_port(), free_port(), free_port()
    proxy = StandInProxy(proxy_port, app_port, backend_logout)
    provider = StandInProvider(provider_port, passwords, proxy.origin + "/oauth2/callback", proxy.origin)
    proxy.provider = provider
    settings = auth.Settings(issuer=provider.issuer, audience=CLIENT, users_group=USERS, admins_group=ADMINS, insecure_http=True)
    config = Config(work / "home", library=work / "library")
    config.update(name="Studio PC")  # (what the pages, and their screenshots, call the server: not this computer's own name)
    engine = FakeEngine("fake-best", "Fake best", delay_s=1.0)
    app = App(config, Registry([ModelSpec("fake-best", "Fake best", "A stand-in", "cuda", lambda dev: engine)], cuda=False), live=FakeLive(),
              summaries=Summaries(work / "summaries"), start_worker=False)  # its own: never desktop/.cache, where a real summary model may be
    api = create_app(app, port=app_port, verifier=auth.Verifier(settings), public_address=proxy.origin,
                     signout=proxy.origin + "/oauth2/sign_out?rd=%2F")  # (as the chart renders them)
    app.jobs.start()  # (once the server is made, as tools/signin_check.py does)
    server = uvicorn.Server(uvicorn.Config(api, host="127.0.0.1", port=app_port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)

    def stop() -> None:
        server.should_exit = True
        for s in (proxy.server, provider.server):
            s.shutdown()
            s.server_close()
        app.close()

    return proxy.origin, provider.issuer, passwords, stop


# -- the browser's side ---------------------------------------------------------------------------


def make_clip_wav(clip: Path, path: Path, seconds: float = 240.0) -> float:
    """The clip again and again with a second of silence after each, in a 48 kHz stereo WAV for
    Chrome's fake microphone (which plays it once from when it is opened); returns one round's length (s)."""
    from audiocool_desktop import audio

    rate = 48_000
    once = audio.decode(clip, sample_rate=rate)
    period = np.concatenate([once, np.zeros(rate, np.float32)])
    whole = np.tile(period, int(np.ceil(seconds * rate / len(period))))
    samples = (np.clip(np.stack([whole, whole], axis=1), -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return len(period) / rate


def a_photo(path: Path, word: str) -> None:
    """A made-up photo (shapes and the run's word), as a phone would send with a note."""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (640, 480), (40, 90, 160))
    draw = ImageDraw.Draw(image)
    draw.ellipse((60, 60, 300, 300), fill=(240, 200, 60))
    draw.rectangle((340, 200, 600, 420), fill=(200, 60, 80))
    draw.text((40, 430), word, fill=(255, 255, 255))
    image.save(path, "JPEG", quality=85)


def request(url: str, method: str = "GET", body: bytes | None = None, headers: dict | None = None) -> tuple[int, dict, bytes]:
    """One request with no cookies and no redirect followed."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = urllib.request.build_opener(NoRedirect)
    req = urllib.request.Request(url, data=body, method=method, headers={"User-Agent": "audiocool-cluster-check", **(headers or {})})
    try:
        with opener.open(req, timeout=60) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


class Run:
    """The steps, on one tab of one browser."""

    def __init__(self, tab: Tab, app: str, issuer: str, shots: Path | None):
        self.tab, self.app, self.issuer, self.shots = tab, app.rstrip("/"), issuer.rstrip("/"), shots
        self.failures: list[str] = []
        self.step = 0

    def check(self, ok: bool, what: str) -> bool:
        print(f"  {'ok  ' if ok else 'FAIL'} {what}", flush=True)
        if not ok:
            self.failures.append(what)
        return ok

    def shot(self, name: str) -> None:
        if self.shots:
            self.step += 1
            try:
                self.tab.shot(self.shots / f"{self.step:02d}-{name}.png")
            except RuntimeError:
                pass

    def js(self, expression: str):
        """The page's answer, or None while it is between pages."""
        try:
            return self.tab.js(expression)
        except (RuntimeError, TimeoutError):
            return None

    def until(self, expression: str, timeout: float = 30.0, what: str = "") -> object:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = self.js(expression)
            if value:
                return value
            time.sleep(0.2)
        raise TimeoutError(f"waited {timeout:.0f} s for {what or expression} (at {self.js('location.href')})")

    def go(self, url: str) -> None:
        """Goes to ``url``; for another document than this one, waits for it to be there."""
        here = self.js("location.href") or ""
        same_document = "#" in url and here.split("#")[0] == url.split("#")[0]  # (only the fragment changes)
        self.js("window.clusterCheckLeaving = true")
        self.tab.call("Page.navigate", url=url)
        if same_document:
            time.sleep(0.3)
        else:
            self.until("document.readyState !== 'loading' && !window.clusterCheckLeaving", what=url)

    def settled(self, timeout: float = 30.0) -> str:
        """Waits for the page to be done loading (through any redirects): 'form', 'app', or 'other'."""
        return self.until("document.readyState === 'complete' && (document.querySelector('#kc-form-login') ? 'form'"
                          " : document.querySelector('nav a[data-nav], .nav a[data-nav]') ? 'app' : document.body ? 'other' : '')",
                          timeout, "a page")

    def api(self, path: str) -> dict:
        """What the page's own fetch of ``path`` gets: {"status", "body"} (its text)."""
        return self.js(f"fetch({path!r}, {{headers: {{'X-AudioCool': '1'}}}}).then(async (r) => ({{status: r.status, body: await r.text()}}))"
                       ".catch((e) => ({status: 0, body: String(e)}))") or {"status": 0, "body": ""}

    def sign_in(self, user: str, password: str) -> str:
        """Opens AudioCool, signs in at the provider's form if it asks; where it ended ('app', 'form', 'other')."""
        self.go(self.app + "/")
        where = self.settled()
        if where != "form":
            return where
        self.js("document.querySelector('#username').value = ''; document.querySelector('#password').value = ''")
        self.tab.click("#username")
        self.tab.type(user)
        self.tab.click("#password")
        self.tab.type(password)
        self.click_away("#kc-login")
        return self.settled()

    def click_away(self, selector: str) -> None:
        """Clicks what leaves this page, and waits for another to be there."""
        self.js("window.clusterCheckLeaving = true")
        self.tab.click(selector)
        self.until("document.readyState !== 'loading' && !window.clusterCheckLeaving", what=f"the page after {selector}")

    def end_provider_session(self) -> None:
        """Signs out at the provider and the proxy straight away (to go on after a sign-out that didn't)."""
        self.go(self.issuer + "/protocol/openid-connect/logout")
        if self.until("document.readyState === 'complete' && (document.querySelector('#kc-logout') ? 'ask' : 'done')", what="the provider's sign-out") == "ask":
            self.click_away("#kc-logout")
            self.until("document.readyState === 'complete' && !document.querySelector('#kc-logout')", what="signed out at the provider")
        self.go(self.app + "/oauth2/sign_out")
        self.settled()

    def who(self) -> dict | None:
        answer = self.api("/ui/api/info")
        try:
            return json.loads(answer["body"]).get("signedIn") if answer["status"] == 200 else None
        except ValueError:
            return None


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--stand-in", action="store_true", help="run against a stand-in started here, not a cluster")
    p.add_argument("--stand-in-proxy-sign-out-only", action="store_true",
                   help="the stand-in proxy ends only its own session on sign-out, not the provider's (the chart's oauth2Proxy.endProviderSession: false)")
    p.add_argument("--app", default=KIND_APP, help=f"the public address (default the kind harness's, {KIND_APP})")
    p.add_argument("--issuer", default=KIND_ISSUER, help=f"the provider's issuer (default {KIND_ISSUER})")
    p.add_argument("--state", type=Path, default=KIND_STATE, help="the folder with each person's <name>-password (default the kind harness's)")
    p.add_argument("--first", default="ada", help="who records (in the users group; default ada)")
    p.add_argument("--second", default="grace", help="who comes next on the same browser (default grace)")
    p.add_argument("--outsider", default="mallory", help="somebody in neither group (default mallory)")
    p.add_argument("--clip", type=Path, default=CLIP, help="what the fake microphone plays, again and again (default the public-domain jfk.m4a)")
    p.add_argument("--seconds", type=float, default=None, help="how long the meeting is recorded (default two rounds of the clip and 2 s)")
    p.add_argument("--expect", default=None, help="a word the transcript must have (default 'country'; the stand-in's fake engine says 'fake-best')")
    p.add_argument("--transcript-timeout", type=float, default=900.0, help="how long to wait for the transcript (s, default 900)")
    p.add_argument("--shots", help="folder for a screenshot after each step")
    p.add_argument("--chrome", default=None, help="the browser to drive (default: google-chrome, chromium or chromium-browser on the PATH)")
    args = p.parse_args()
    binary = args.chrome or next((b for b in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser") if shutil.which(b)), None)
    if binary is None:
        print("No Chrome or Chromium on the PATH.", file=sys.stderr)
        return 2
    shots = Path(args.shots) if args.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)

    send_test_names_to_loopback()
    work = Path(tempfile.mkdtemp(prefix="audiocool-cluster-check-"))
    stop = lambda: None  # noqa: E731
    if args.stand_in:
        app, issuer, passwords, stop = start_stand_in(work, backend_logout=not args.stand_in_proxy_sign_out_only)
        expect = "fake-best" if args.expect is None else args.expect
        print(f"The stand-in: AudioCool at {app}, its provider at {issuer} (this computer only)", flush=True)
    else:
        app, issuer, expect = args.app.rstrip("/"), args.issuer.rstrip("/"), "country" if args.expect is None else args.expect
        try:
            passwords = {u: (args.state / f"{u}-password").read_text().strip() for u in (args.first, args.second, args.outsider)}
        except OSError as e:
            print(f"No password for one of the people in {args.state} ({e}); the kind harness's up.sh writes them.", file=sys.stderr)
            return 2
        print(f"AudioCool at {app}, its provider at {issuer}", flush=True)
    first, second, outsider = args.first, args.second, args.outsider

    period = make_clip_wav(args.clip, work / "microphone.wav")
    seconds = args.seconds or 2 * period + 2
    origin = urllib.parse.urlsplit(app)
    switches = ["--host-resolver-rules=MAP *.test 127.0.0.1"]
    if origin.scheme == "http" and origin.hostname not in ("localhost", "127.0.0.1"):
        switches.append(f"--unsafely-treat-insecure-origin-as-secure={origin.scheme}://{origin.netloc}")
    chrome = Chrome(work / "microphone.wav", work / "profile", binary, switches=tuple(switches))
    tab = chrome.first
    tab.size(1280, 900)
    run = Run(tab, app, issuer, shots)
    check = run.check
    word = f"clusterword{secrets.token_hex(3)}"
    signout_href = None  # where the page's own Sign out goes (step 4)
    title = f"Cluster check {word}"
    try:
        print("1. Nobody signed in", flush=True)
        status, headers, _ = request(app + "/")
        location = headers.get("Location") or headers.get("location") or ""
        check(status in (302, 303) and (location.startswith(issuer) or "/oauth2/" in location),
              f"the public address sends one to sign in ({status} -> {location.split('?')[0]})")
        status, _, _ = request(app + "/ui/api/sessions")
        check(status == 401, f"the page's API answers 401 ({status})")
        run.go(app + "/")
        check(run.settled() == "form" and run.js("location.href").startswith(issuer),
              f"the browser lands on the provider's sign-in page ({run.js('location.origin')})")
        run.shot("sign-in-page")

        print(f"2. {first} signs in", flush=True)
        where = run.sign_in(first, passwords[first])
        me = run.who() if where == "app" else None
        check(where == "app" and run.js("location.origin") == f"{origin.scheme}://{origin.netloc}" and bool(me) and me.get("username") == first,
              f"with a username and password at the provider, {first} lands on AudioCool, signed in as {first} ({where}, {me})")
        run.shot(f"{first}-signed-in")
        if where != "app":
            raise RuntimeError(f"{first} couldn't sign in: nothing else can be checked")
        first_name = (me or {}).get("name") or ""

        print(f"3. {first} records a meeting, and the transcript comes", flush=True)
        run.go(app + "/#/")
        run.until("!!document.querySelector('#rec-main')", what="the Record page")
        tab.click("#rec-title")
        tab.type(title)
        tab.click("#rec-main")
        run.until("!!document.querySelector('.rec-status .badge.rec')", what="the recording to start")
        began = time.monotonic()
        check(True, f"recording from the fake microphone (the clip, {period:.0f} s a round) for {seconds:.0f} s")
        time.sleep(max(seconds - 1, 1))
        run.shot(f"{first}-recording")
        while time.monotonic() - began < seconds:
            time.sleep(0.2)
        tab.click("#rec-main")
        run.until("location.hash.startsWith('#/session/')", timeout=60, what="the session page after stopping")
        sid = run.js("location.hash").split("/")[-1]
        deadline = time.monotonic() + args.transcript_timeout
        session, text, model, ended = {}, "", None, []
        while time.monotonic() < deadline:  # (the live text is there first: the job's transcript replaces it, by the job's model)
            answer = run.api("/ui/api/jobs")
            ended = [j for j in (json.loads(answer["body"]).get("jobs", []) if answer["status"] == 200 else [])
                     if j.get("sessionId") == sid and j.get("status") in ("done", "error")]
            if ended:
                answer = run.api(f"/ui/api/sessions/{sid}")
                session = json.loads(answer["body"]).get("session") or {} if answer["status"] == 200 else {}
                recordings = session.get("recordings") or []
                model = next((rec.get("transcriptModel") for rec in recordings if rec.get("transcriptModel")), None)
                text = " ".join(seg.get("t", "") for rec in recordings for seg in rec.get("transcript") or [])
                if any(j["status"] == "error" for j in ended) or any(j.get("model") == model for j in ended):
                    break
            time.sleep(2)
        if any(j["status"] == "error" for j in ended):
            check(False, f"the transcription job failed ({[j.get('error') for j in ended if j['status'] == 'error']})")
        check(session.get("title") == title, f"the meeting has the title typed ({session.get('title')!r})")
        recordings = session.get("recordings") or []
        length = recordings[0].get("durationMs", 0) / 1000 if recordings else 0
        check(len(recordings) == 1 and abs(length - seconds) < 3, f"one recording, as long as it ran ({length:.1f} s of {seconds:.0f} s)")
        check(bool(model and text) and expect.lower() in text.lower(), f"the transcript came, by {model}, with {expect!r} in it ({text[:90]!r})")
        run.shot(f"{first}-transcript")
        recording_ids = [rec.get("id") for rec in recordings if rec.get("id")]

        about = run.api("/ui/api/info")
        pairing = not (about["status"] == 200 and json.loads(about["body"]).get("pairing") is False)
        pair = run.api("/ui/api/pair")
        code = json.loads(pair["body"]).get("token") if pair["status"] == 200 else None
        if pairing:
            check(bool(code), f"{first}'s page gives {first}'s own pairing code ({pair['status']})")
        else:
            check(pair["status"] == 403 and not code, f"pairing off: {first}'s page gives no pairing code ({pair['status']})")
        phone_sid, photo = f"cluster-{secrets.token_hex(6)}", "photo-n1.jpg"
        if code:
            now = int(time.time() * 1000)
            meeting = {"id": phone_sid, "version": 1, "title": f"Phone meeting {word}", "createdAt": now, "updatedAt": now, "recordings": [],
                       "notes": [{"id": "n1", "text": f"A photo of {word}", "createdAt": now, "photo": photo}]}
            a_photo(work / photo, word)
            bearer = {"Authorization": f"Bearer {code}"}
            put, _, _ = request(f"{app}/api/v1/sessions/{phone_sid}", "PUT", json.dumps({"session": meeting, "files": {}}).encode(),
                                {**bearer, "Content-Type": "application/json"})
            sent, _, _ = request(f"{app}/api/v1/sessions/{phone_sid}/files/{photo}", "PUT", (work / photo).read_bytes(),
                                 {**bearer, "Content-Type": "application/octet-stream"})
            check(put == 200 and sent == 204, f"{first}'s phone, with that code, sends a meeting with a photo ({put}, {sent})")
            run.go(f"{app}/#/session/{phone_sid}")
            shown = run.until("(() => { const i = [...document.images].find((i) => i.src.includes('/photo/')); return i && i.complete && i.naturalWidth > 0 ? i.naturalWidth : 0; })()",
                              what="the photo on the meeting's page")
            check(shown == 640, f"{first}'s page shows the photo ({shown} px wide)")
            run.shot(f"{first}-photo")
        run.go(f"{app}/#/library")
        run.until(f"document.body.innerText.includes({title!r})", what="the library")
        jobs = run.api("/ui/api/jobs")
        job_ids = [j["id"] for j in json.loads(jobs["body"]).get("jobs", [])] if jobs["status"] == 200 else []
        theirs = [sid, phone_sid, *job_ids]  # ids
        theirs_words = [word, title, *([first_name] if first_name else [])]  # and what the pages would show of them

        print(f"4. {first} signs out", flush=True)
        run.until("!!document.querySelector('#account-btn') && !document.querySelector('#account-box').hidden", what="the menu of their account, in the top bar")
        tab.click("#account-btn")
        run.until("!document.querySelector('#account-pop').hidden && !!document.querySelector('#sign-out')", what="Sign out, in the menu of their account")
        signout_href = run.js("document.querySelector('#sign-out').dataset.href")
        run.click_away("#sign-out")
        where = run.settled()
        if where == "other" and run.js("!!document.querySelector('#kc-logout')"):  # the provider asks first
            run.click_away("#kc-logout")
            where = run.settled()
        print(f"       Sign out ended at {run.js('location.origin + location.pathname')} ({where})", flush=True)
        run.shot(f"{first}-signed-out")
        tab.js("history.back()")
        time.sleep(3.0)
        shown_back = run.js("document.body ? document.body.innerText : ''") or ""
        leaked = [w for w in theirs_words + theirs if w in shown_back]
        check(not leaked, f"going Back after signing out shows nothing of theirs (at {run.js('location.origin + location.pathname + location.hash')}"
                          f"{': ' + str(leaked) if leaked else ''})")
        run.shot("back-after-sign-out")
        # Opened again: the provider has to ask for the password (sign_in types a wrong one
        # into its form if it does), and stay at its form.
        where = run.sign_in(first, "wrong-" + passwords[first])
        again = run.who() if where == "app" else None
        signed_out = check(where == "form", f"AudioCool can't be opened again without the password: the provider asks, and a wrong one gets nowhere"
                                            f" ({'signed in again as ' + str((again or {}).get('username')) if where == 'app' else where})")
        run.shot("after-sign-out")
        if not signed_out:
            print("       (the provider's session outlived Sign out; ending it at the provider to go on)", flush=True)
            run.end_provider_session()

        print(f"5. {second} signs in on the same browser", flush=True)
        where = run.sign_in(second, passwords[second])
        me = run.who() if where == "app" else None
        check(where == "app" and bool(me) and me.get("username") == second, f"{second} signs in and is {second} ({where}, {me})")
        if where == "app":
            for path in ("/ui/api/sessions", "/ui/api/jobs", "/ui/api/people", "/ui/api/info", "/ui/api/settings"):
                answer = run.api(path)
                leaked = [t for t in theirs + [word] if t in answer["body"]]
                check(answer["status"] == 200 and not leaked, f"{path}: nothing of {first}'s ({answer['status']}{', ' + str(leaked) if leaked else ''})")
            answer = run.api(f"/ui/api/search?q={word}")  # (its answer says what was asked: the word itself doesn't count)
            found = json.loads(answer["body"]) if answer["status"] == 200 else {}
            leaked = [t for t in theirs + [title] if t in answer["body"]]
            check(answer["status"] == 200 and found.get("total") == 0 and not leaked,
                  f"a search for {first}'s word finds nothing ({answer['status']}, total {found.get('total')}{', ' + str(leaked) if leaked else ''})")
            for path in [f"/ui/api/sessions/{sid}", f"/ui/api/sessions/{phone_sid}", f"/ui/api/sessions/{phone_sid}/photo/{photo}",
                         *[f"/ui/api/sessions/{sid}/audio/{rid}" for rid in recording_ids]]:
                answer = run.api(path)
                check(answer["status"] == 404, f"{path}, by id: {answer['status']}")
            for hash_ in ("#/library", "#/jobs", f"#/session/{sid}", f"#/session/{phone_sid}"):
                run.go(f"{app}/{hash_}")
                time.sleep(1.5)
                shown = (run.js("document.documentElement.outerHTML") or "")
                images = run.js("[...document.images].filter((i) => i.src.includes('/photo/') && i.naturalWidth > 0).length")
                asked = hash_.rsplit("/", 1)[-1]  # (an id typed in may be said back: that one doesn't count)
                leaked = [t for t in theirs + theirs_words if t in shown and t != asked]
                check(not leaked and not images, f"the page at {hash_}: nothing of {first}'s{' (' + str(leaked) + ')' if leaked else ''}")
            run.shot(f"{second}-library")
            for path in [f"/ui/api/sessions/{phone_sid}/photo/{photo}", *[f"/ui/api/sessions/{sid}/audio/{rid}" for rid in recording_ids]]:
                cached = run.js(f"fetch({path!r}, {{cache: 'only-if-cached', mode: 'same-origin'}}).then((r) => r.status).catch(() => 0)")
                check(cached != 200, f"the browser's cache gives nothing of {first}'s for {path.split('/')[-2]}/{path.split('/')[-1]} ({cached or 'nothing kept'})")
            run.end_provider_session()

        print(f"6. {outsider}, in neither group", flush=True)
        where = run.sign_in(outsider, passwords[outsider])
        on_app = run.js("location.origin") == f"{origin.scheme}://{origin.netloc}"
        if on_app:
            # The refusal is a page of its own: its words, nothing of the app's, and a way out
            # at the address the page's own Sign out goes to (the deployment's).
            shown = run.js("document.body ? document.body.innerText : ''") or ""
            out = run.js("(() => { const a = document.querySelector('a#sign-out'); return a ? a.getAttribute('href') : null; })()")
            bare = run.js("document.scripts.length === 0 && document.images.length === 0 && !document.querySelector('link[rel=stylesheet], iframe')")
            run.shot(f"{outsider}-refused")
            # What the page's API answers them, opened in the browser: the refusal's page lets
            # nothing be fetched from it (its Content-Security-Policy), so it is gone to.
            run.go(app + "/ui/api/info")
            answer = {"status": run.js("performance.getEntriesByType('navigation')[0].responseStatus") or 0}
            run.go(app + "/")
            run.settled()
        else:
            run.go(app + "/ui/api/info")
            time.sleep(1)
            answer = {"status": 401 if run.settled() == "form" else 0}
        check(where != "app" and answer["status"] in (401, 403),
              f"{outsider} gets the password right and is refused all the same ({where}; the page's API {answer['status']})")
        if on_app:
            check("isn't allowed to use this AudioCool" in shown and bool(out) and out == signout_href and bare,
                  f"the page says so and gives a way to sign out, where the page's own Sign out goes ({out!r}"
                  f"{'' if out == signout_href else ', not ' + repr(signout_href)}{'' if bare else '; with something of the app on it'})")
        else:
            run.shot(f"{outsider}-refused")
        if on_app and run.js("!!document.querySelector('a#sign-out')"):
            run.click_away("a#sign-out")
            where = run.settled()
            if where == "other" and run.js("!!document.querySelector('#kc-logout')"):  # the provider asks first
                run.click_away("#kc-logout")
                where = run.settled()
            asked = check(where == "form" and (run.js("location.href") or "").startswith(issuer),
                          f"with it, {outsider}'s sessions end: AudioCool asks for a password again ({where} at {run.js('location.origin + location.pathname')})")
            run.shot(f"{outsider}-signed-out")
        else:
            asked = False
        if not asked:
            print(f"       (ending {outsider}'s sessions at the provider and the proxy to go on)", flush=True)
            run.end_provider_session()

        print(f"7. {first} signs in after {outsider} on the same browser", flush=True)
        where = run.sign_in(first, passwords[first])
        me = run.who() if where == "app" else None
        check(where == "app" and bool(me) and me.get("username") == first,
              f"{first} signs in and is {first}: the refused sign-in before keeps nobody out ({where}, {(me or {}).get('username')})")
        run.shot(f"{first}-after-{outsider}")
        run.end_provider_session()
    except Exception as e:  # noqa: BLE001
        check(False, f"the check couldn't go on: {e}")
    finally:
        chrome.close()
        stop()
        shutil.rmtree(work, ignore_errors=True)
    print()
    print("Something came out wrong: " + "; ".join(run.failures) if run.failures else "All of it came out right.")
    return 1 if run.failures else 0


if __name__ == "__main__":
    sys.exit(main())
