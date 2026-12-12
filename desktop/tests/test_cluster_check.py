"""The stand-in that tools/cluster_check.py drives when there is no cluster: that it does what
oauth2-proxy (as the chart sets it up) and Keycloak do on the way through, so that its run means
something. Plain requests with a cookie jar, no browser."""

from __future__ import annotations

import html
import http.cookiejar
import json
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import cluster_check  # noqa: E402


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Browser:
    """A cookie jar, and redirects followed one at a time."""

    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), NoRedirect)

    def one(self, url: str, data: dict | None = None, headers: dict | None = None, method: str | None = None):
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
        try:
            with self.opener.open(req, timeout=30) as r:
                return r.status, dict(r.headers), r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read().decode()

    def go(self, url: str, data: dict | None = None, headers: dict | None = None):
        for _ in range(12):
            status, answer, body = self.one(url, data, headers)
            if status in (302, 303) and answer.get("Location"):
                url, data = urllib.parse.urljoin(url, answer["Location"]), None
                continue
            return status, body, url
        raise AssertionError("too many redirects")

    def sign_in(self, app: str, user: str, password: str):
        status, body, url = self.go(app + "/")
        action = re.search(r'id="kc-form-login" action="([^"]+)"', body)
        assert status == 200 and action, (status, url)
        return self.go(html.unescape(action.group(1)), {"username": user, "password": password, "credentialId": ""})


@pytest.fixture(scope="module")
def stand_in(tmp_path_factory):
    resolve = socket.getaddrinfo  # (the stand-in sends *.test to this computer: put back after)
    app, issuer, passwords, stop = cluster_check.start_stand_in(tmp_path_factory.mktemp("stand-in"), backend_logout=False)
    yield app, issuer, passwords
    stop()
    socket.getaddrinfo = resolve


def info(b: Browser, app: str) -> dict:
    status, _, body = b.one(app + "/ui/api/info")
    return {"status": status, **(json.loads(body) if status == 200 else {})}


def test_nobody_signed_in_is_sent_to_the_provider_and_the_api_answers_401(stand_in):
    app, issuer, _ = stand_in
    b = Browser()
    status, headers, _ = b.one(app + "/")
    assert status == 302 and headers["Location"].startswith(issuer + "/protocol/openid-connect/auth?")
    assert b.one(app + "/ui/api/sessions")[0] == 401
    # The skipped routes reach the app, which answers for itself.
    assert b.one(app + "/healthz")[0] == 200
    status, _, body = b.one(app + "/api/v1/ping")
    assert status == 401 and "Bearer" in body


def test_a_password_signs_in_and_the_provider_keeps_its_own_session(stand_in):
    app, issuer, passwords = stand_in
    b = Browser()
    status, body, url = b.sign_in(app, "grace", "wrong")
    assert status == 200 and url.startswith(issuer) and "Invalid username or password." in body
    status, body, url = b.sign_in(app, "grace", passwords["grace"])
    assert status == 200 and url == app + "/" and "<title>AudioCool Desktop</title>" in body
    me = info(b, app)["signedIn"]
    assert me["username"] == "grace" and me["admin"] is False
    # The proxy's sign-out alone leaves the provider's session: the next visit is signed in again
    # without a password, as with oauth2-proxy and Keycloak.
    b.go(app + "/oauth2/sign_out")
    assert info(b, app)["status"] == 200
    # Ending it at the provider (which asks first) does end it.
    status, body, _ = b.go(issuer + "/protocol/openid-connect/logout")
    assert status == 200 and 'id="kc-logout"' in body
    b.go(issuer + "/protocol/openid-connect/logout", {"confirmLogout": ""})
    b.go(app + "/oauth2/sign_out")
    status, body, url = b.go(app + "/")
    assert url.startswith(issuer) and 'id="kc-form-login"' in body


def test_sign_out_goes_to_rd_only_on_a_whitelisted_host(stand_in):
    app, issuer, passwords = stand_in
    b = Browser()
    b.sign_in(app, "grace", passwords["grace"])
    end = issuer + "/protocol/openid-connect/logout?" + urllib.parse.urlencode({"post_logout_redirect_uri": app + "/", "client_id": "audiocool"})
    status, headers, _ = b.one(app + "/oauth2/sign_out?" + urllib.parse.urlencode({"rd": end}))
    assert status == 302 and headers["Location"] == end
    status, headers, _ = b.one(app + "/oauth2/sign_out?rd=https%3A%2F%2Felsewhere.example.com%2F")
    assert status == 302 and headers["Location"] == "/"


def test_the_token_comes_from_the_proxy_and_a_clients_own_is_dropped(stand_in):
    app, _, passwords = stand_in
    b = Browser()
    b.sign_in(app, "ada", passwords["ada"])
    assert info(b, app)["signedIn"]["admin"] is True  # through the browser's sign-in
    # A token a client sends itself is replaced on a signed-in route and dropped on a skipped
    # one: the phone's API sees none and asks for its own code.
    assert info(b, app)["signedIn"]["username"] == "ada"
    forged = {"X-Forwarded-Access-Token": "not.a.token"}
    assert b.one(app + "/ui/api/info", headers=forged)[0] == 200
    status, _, body = Browser().one(app + "/api/v1/ping", headers=forged)
    assert status == 401 and "Bearer" in body


def test_somebody_outside_the_groups_is_refused_by_the_server_past_the_proxy(stand_in):
    """The chart's proxy has no --allowed-group: the server turns away whoever is in neither
    group, which it has to see to stop the codes of somebody who has left (spaces.py)."""
    app, _, passwords = stand_in
    b = Browser()
    status, body, url = b.sign_in(app, "mallory", passwords["mallory"])
    assert status == 403 and url.startswith(app) and "AudioCool Desktop" not in body
    assert info(b, app)["status"] == 403


def test_signing_out_as_the_chart_has_it_ends_the_providers_session_too(tmp_path):
    resolve = socket.getaddrinfo
    app, issuer, passwords, stop = cluster_check.start_stand_in(tmp_path, backend_logout=True)
    try:
        b = Browser()
        b.sign_in(app, "grace", passwords["grace"])
        # The server is told where Sign out goes as the chart tells it, and the page goes there.
        assert info(b, app)["signedIn"]["signOutUrl"] == app + "/oauth2/sign_out?rd=%2F"
        b.go(app + "/oauth2/sign_out?rd=%2F")
        status, body, url = b.go(app + "/")
        assert url.startswith(issuer) and 'id="kc-form-login"' in body  # the password again
    finally:
        stop()
        socket.getaddrinfo = resolve


def test_somebody_refused_has_a_way_out_and_the_next_person_on_the_browser_gets_in(tmp_path):
    """(the kind cluster run's finding 8) As a browser asks for a page, the refusal is a page with a way to sign
    out at the address the page's own Sign out goes to; with the chart's sign-out, that ends the
    refused person's sessions at the proxy and the provider, and the next person signs in."""
    resolve = socket.getaddrinfo
    app, issuer, passwords, stop = cluster_check.start_stand_in(tmp_path, backend_logout=True)
    try:
        b = Browser()
        page = {"Sec-Fetch-Mode": "navigate", "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
        status, body, url = b.go(app + "/", headers=page)
        action = re.search(r'id="kc-form-login" action="([^"]+)"', body)
        status, body, url = b.go(html.unescape(action.group(1)), {"username": "mallory", "password": passwords["mallory"]}, headers=page)
        assert status == 403 and url == app + "/" and "isn&#x27;t allowed to use this AudioCool" in body and "<script" not in body
        (out,) = re.findall(r'<a id="sign-out" href="([^"]+)"', body)
        assert html.unescape(out) == app + "/oauth2/sign_out?rd=%2F"  # where the page's own Sign out goes
        status, body, url = b.go(html.unescape(out), headers=page)
        assert url.startswith(issuer) and 'id="kc-form-login"' in body  # the password again: her sessions have ended
        status, body, url = b.sign_in(app, "grace", passwords["grace"])
        assert status == 200 and url == app + "/" and info(b, app)["signedIn"]["username"] == "grace"
    finally:
        stop()
        socket.getaddrinfo = resolve


def test_the_checks_browser_is_muted_and_asks_no_keyring(tmp_path, monkeypatch):
    """The Chrome every browser check drives (record_check.Chrome): muted, and with its cookies'
    key kept in its own profile, so that its first page doesn't wait for a desktop keyring over
    D-Bus (on a GPU cluster's first runs: 18 to 25 s before the first request, of the 30 s a step has)."""
    import record_check

    started = []

    class Started(Exception):
        pass

    def popen(args, **kwargs):
        started.append(args)
        raise Started

    monkeypatch.setattr(record_check.subprocess, "Popen", popen)
    with pytest.raises(Started):
        record_check.Chrome(tmp_path / "microphone.wav", tmp_path / "profile", "google-chrome", switches=("--a-switch",))
    (args,) = started
    assert {"--mute-audio", "--password-store=basic", "--a-switch"} <= set(args)
