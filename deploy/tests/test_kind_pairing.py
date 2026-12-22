"""Pairing with a phone off on the kind cluster: up.sh --no-pairing sets the chart's app.pairing
false (as a values file of one's own can), check.sh tells check.py how the server was set, and
check.py checks the phone's API as the server has it: where pairing is off, that it lets nobody
in and that no pairing code is given. check.py's parts here run against a stand-in for the proxy
and the server, answering as they do with pairing on and off (local.py runs the rest against the
real server: check.py --local desktop --pairing off)."""

from __future__ import annotations

import http.server
import json
import sys
import threading
from pathlib import Path

import pytest

from test_kind_scripts import KIND, load_check

DESKTOP = Path(__file__).resolve().parents[2] / "desktop"
WORDS = "pairing with a phone is off on this server"


class Stand:
    """The proxy and the server, as check.py's checks of pairing meet them. ``pairing``: the
    server's setting, which its page is told (``says``: what /ui/api/info says of it, None for a
    server from before it could); with it off, the proxy answers the phone's API 401 itself for
    whoever hasn't signed in, else the server answers it, asking for the code. ``gives``: a code
    given even so (a server that would be wrong)."""

    def __init__(self, pairing: bool, says: bool | None = None, gives: bool = False, through: bool = False):
        self.pairing, self.says, self.gives, self.through = pairing, pairing if says is None else says, gives, through
        stand = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                status, body = stand.route(self.path.split("?")[0], self.headers.get("Authorization"))
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_port}"

    def route(self, path: str, authorization: str | None):
        if path == "/api/v1/ping":
            if self.pairing or self.through:  # (the proxy lets it through; the server asks for the code)
                return 401, {"error": "expected Authorization: Bearer <pairing code>"}
            return 401, {}  # (oauth2-proxy's answer on an API route, nobody signed in)
        if authorization != "Bearer token-of-ada" and authorization != "Bearer token-of-grace":
            return 401, {}
        if path == "/ui/api/info":
            return 200, {"signedIn": {"username": "ada"}, **({} if self.says is None else {"pairing": self.says})}
        if path == "/ui/api/sessions":
            return 200, {"sessions": [{"id": "m1"}, {"id": "m2"}] if authorization == "Bearer token-of-ada" else []}
        if path == "/ui/api/pair":
            if self.pairing or self.gives:
                return 200, {"token": "ABCDEFGHJKLMNPQR", "codes": ["ABCDEFGHJKLMNPQR"]}
            return 403, {"error": WORDS}
        return 404, {}

    def close(self):
        self.http.shutdown()


@pytest.fixture
def check(monkeypatch):
    module = load_check(monkeypatch)
    module.RESULTS.clear()
    return module


def results(check) -> list[bool]:
    return [ok for ok, _ in check.RESULTS]


def browser(check, token: str):
    """A Browser that sends ``token`` as a signed-in browser's (the stand-in takes it as one)."""

    class Signed(check.Browser):
        def one(self, url, data=None, headers=None, body=None, method=None):
            return super().one(url, data=data, headers={"Authorization": f"Bearer {token}", **(headers or {})}, body=body, method=method)

    return Signed()


def test_check_py_has_the_servers_words_for_pairing_off(check):
    assert check.PAIRING_OFF == WORDS
    sys.path.insert(0, str(DESKTOP))
    try:
        server = pytest.importorskip("audiocool_desktop.server")
        assert server.PAIRING_OFF == WORDS
    finally:
        sys.path.remove(str(DESKTOP))


@pytest.mark.parametrize("pairing", [True, False])
def test_check_py_wants_the_phones_api_answered_as_pairing_is(check, pairing):
    stand = Stand(pairing)
    try:
        check.phone_unsigned(stand.url, pairing)
        # The other way round fails: with pairing on, an API the proxy keeps to itself; with it
        # off, one the proxy lets through to the server.
        check.phone_unsigned(stand.url, not pairing)
    finally:
        stand.close()
    assert results(check) == [True, False]


def test_check_py_with_pairing_off_fails_where_the_proxy_lets_the_phones_api_through(check):
    stand = Stand(False, through=True)
    try:
        check.phone_unsigned(stand.url, False)
    finally:
        stand.close()
    assert results(check) == [False]


@pytest.mark.parametrize("pairing, told, says, ok, taken", [
    (True, "on", None, True, True), (False, "off", None, True, False),
    (False, "on", None, False, True), (True, "off", None, False, False),
    # A server from before pairing could be off says nothing of it, and pairs phones.
    (True, "on", "nothing", True, True), (True, "off", "nothing", False, False),
])
def test_check_py_takes_the_charts_word_on_pairing_and_checks_the_server_against_it(check, pairing, told, says, ok, taken):
    stand = Stand(pairing)
    if says == "nothing":
        stand.says = None
    try:
        got = check.pairs_phones(stand.url, browser(check, "token-of-ada"), told)
    finally:
        stand.close()
    assert got is taken and results(check) == [ok]


@pytest.mark.parametrize("pairing", [True, False])
def test_check_py_without_the_charts_word_takes_the_servers(check, pairing):
    stand = Stand(pairing)
    try:
        got = check.pairs_phones(stand.url, browser(check, "token-of-ada"), None)
    finally:
        stand.close()
    assert got is pairing and results(check) == []


@pytest.mark.parametrize("pairing, gives, ok", [(True, False, True), (False, False, True), (False, True, False)])
def test_check_py_after_a_copy_in_wants_no_code_given_where_pairing_is_off(check, pairing, gives, ok):
    stand = Stand(pairing, gives=gives)
    try:
        check.copied(stand.url, lambda user: f"token-of-{user}", ["m1", "m2"])
    finally:
        stand.close()
    # (ada has both meetings and grace neither; then the code, for each of them)
    assert results(check) == [True, ok, True, ok]


def test_up_sh_turns_pairing_off_with_its_option_and_check_sh_passes_the_servers_setting_on():
    up = (KIND / "up.sh").read_text()
    assert "    --no-pairing) pairing=0 ;;\n" in up
    assert "if [ $pairing = 0 ]; then\n" in up and "  values+=(--set app.pairing=false)\n" in up
    # (Without the option, nothing of it is set: a values file of one's own says it, as a kept instance's.)
    assert up.count("--set app.pairing") == 1
    check_sh = (KIND / "check.sh").read_text()
    assert """env[?(@.name=="AUDIOCOOL_PAIRING")].value""" in check_sh
    assert '--pairing "$([ "$pairing" = off ] && echo off || echo on)"' in check_sh


def test_local_py_starts_the_server_with_pairing_off_as_the_chart_does(check):
    local = (KIND / "local.py").read_text()
    assert '**({} if pairing else {"AUDIOCOOL_PAIRING": "off"})' in local
    # (The proxy then lets none of the phone's API through without the person's token: it sends it.)
    assert 'passed = (pairing and path.startswith("/api/")) or path == "/mcp"' in local
