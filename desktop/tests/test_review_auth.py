"""The review of stage 1c through the lens of getting in, staying in, and rights. Each finding's
test is the behaviour the finding asked for, and failed on the tree as it was reviewed; the
attacks that were refused as they should be are kept beside them. The people are
test_spaces.py's invented ones."""

from __future__ import annotations

import http.cookiejar
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from audiocool_desktop.spaces import DAY_MS, space_key
from test_auth import ISSUER, settings, token
from test_spaces import ADA, BOB, BOSS, Server, server  # noqa: F401 (server is a fixture)

TOOLS = Path(__file__).resolve().parent.parent / "tools"


def both_clients(server: Server) -> None:
    """The deployment takes the CLI client's tokens too (AUDIOCOOL_OIDC_CLIENTS)."""
    server.verifier.settings = settings(clients=("audiocool", "audiocool-cli"))


def cli(server: Server, who: dict, method: str, path: str, **kw):
    """A script with a token of the CLI client (device flow), through the proxy
    (--skip-jwt-bearer-tokens): Authorization: Bearer on the page's API."""
    headers = {"Authorization": f"Bearer {token(**{**who, 'azp': 'audiocool-cli'})}", **kw.pop("headers", {})}
    if method != "GET":
        headers["X-AudioCool"] = "1"
    return server.client.request(method, f"/ui/api{path}", headers=headers, **kw)


def ago(days: float) -> int:
    return int(time.time() * 1000) - int(days * DAY_MS)


# ---------------------------------------------------------------------------------------------
# A2. A script's sign-in keeps codes from lapsing where the space has no browserAt


def test_a_space_a_script_made_lapses_without_a_browser_sign_in(server):
    """Decision 6: the code stops once the person hasn't signed in *through the browser* for
    30 days. A space first made by a CLI token has no browserAt, so last_browser() falls back to
    seenAt, which every CLI request moves on: the script's sign-in renews the code for ever."""
    both_clients(server)
    assert cli(server, ADA, "GET", "/info").status_code == 200  # the space is made by the script
    code = cli(server, ADA, "GET", "/pair").json()["token"]
    space = server.space(ADA)
    assert "browserAt" not in space.profile
    space.profile.update(createdAt=ago(400), seenAt=ago(400))  # nobody has used a browser, ever
    assert server.phone(code, "GET", "/sessions").status_code == 401  # lapsed, as it should be
    # The same person's script signs in again (no browser): the code works again.
    assert cli(server, ADA, "GET", "/info").status_code == 200
    assert server.phone(code, "GET", "/sessions").status_code == 401, "a CLI token renewed the pairing code"


def test_a_script_sign_in_doesnt_undo_a_refused_browser_sign_in(server):
    """A refusal (refusedAt) is undone by a later last_browser(). With no browserAt, that is
    seenAt, which a script's token moves past refusedAt."""
    both_clients(server)
    assert cli(server, ADA, "GET", "/info").status_code == 200
    code = cli(server, ADA, "GET", "/pair").json()["token"]
    left = {**ADA, "groups": ["/other-team"]}
    assert server.ui(left, "GET", "/info").status_code == 403  # a browser sign-in, refused
    assert server.phone(code, "GET", "/sessions").status_code == 401
    time.sleep(0.01)
    assert cli(server, ADA, "GET", "/info").status_code == 200  # a script's token, not a browser
    assert server.phone(code, "GET", "/sessions").status_code == 401, "a CLI token undid the refusal"


# ---------------------------------------------------------------------------------------------
# A5. A token issued before the refusal undoes it


def test_a_token_from_before_the_refusal_doesnt_undo_it(server):
    """The person leaves the users group. One browser of theirs refreshes its token and is
    refused (refusedAt). Another browser of theirs (or a tab of another profile) still holds the
    token it was given a minute before they left, which names the users group and is good for
    a few minutes more: its next request is a browser sign-in, moves browserAt past refusedAt,
    and the code works again. If that browser is closed before its own refresh, nothing refuses
    them again, and the code works for the full lapse days."""
    code = server.code(ADA)
    issued_before = int(time.time()) - 60
    left = {**ADA, "groups": ["/other-team"]}
    assert server.ui(left, "GET", "/info").status_code == 403
    assert server.phone(code, "GET", "/sessions").status_code == 401
    time.sleep(0.01)
    stale = {**ADA, "iat": issued_before, "exp": issued_before + 300}
    assert server.ui(stale, "GET", "/info").status_code == 200  # (the app can't know the groups have changed)
    assert server.phone(code, "GET", "/sessions").status_code == 401, "a token issued before the refusal undid it"


# ---------------------------------------------------------------------------------------------
# Attacks that are refused as they should be (these pass)


def test_a_lapsed_code_and_token_answer_as_wrong_ones_do(server):
    code = server.code(ADA)
    agent = server.ui(ADA, "POST", "/agents/token").json()["token"]
    server.space(ADA).profile["browserAt"] = ago(31)
    for path in ("/sessions", "/ping"):
        wrong, lapsed = server.phone("ABCDEFGHJKMNPQRS", "GET", path), server.phone(code, "GET", path)
        assert (lapsed.status_code, lapsed.content, dict(lapsed.headers)) == (wrong.status_code, wrong.content, dict(wrong.headers))
    wrong, lapsed = server.rpc("x" * len(agent), "tools/list"), server.rpc(agent, "tools/list")
    assert (lapsed.status_code, lapsed.content, dict(lapsed.headers)) == (wrong.status_code, wrong.content, dict(wrong.headers))


def test_one_persons_sign_in_renews_nobody_elses_codes(server):
    code = server.code(ADA)
    server.space(ADA).profile["browserAt"] = ago(31)
    for who in (BOB, BOSS):
        assert server.ui(who, "GET", "/info").status_code == 200
    assert server.phone(code, "GET", "/sessions").status_code == 401
    # Nor does Bob's refusal stop Ada's.
    server.ui(ADA, "GET", "/info")
    assert server.ui({**BOB, "groups": []}, "GET", "/info").status_code == 403
    assert server.phone(code, "GET", "/sessions").status_code == 200


def test_a_code_or_agent_request_doesnt_renew_or_refuse(server):
    code = server.code(ADA)
    agent = server.ui(ADA, "POST", "/agents/token").json()["token"]
    server.space(ADA).profile["browserAt"] = ago(29.99)
    before = dict(server.space(ADA).profile)
    for _ in range(3):
        server.phone(code, "GET", "/sessions"), server.rpc(agent, "tools/list")
    assert server.space(ADA).profile["browserAt"] == before["browserAt"]


def test_admin_rights_come_only_from_the_browser(server):
    """A CLI token of an admin, a pairing code and an agent token, on every admin-only route."""
    both_clients(server)
    boss_cli = {"Authorization": f"Bearer {token(**{**BOSS, 'groups': [BOSS['groups'][0], '/audiocool-users'], 'azp': 'audiocool-cli'})}",
                "X-AudioCool": "1"}
    key = space_key(ISSUER, ADA["sub"])
    server.code(ADA)
    for method, path in (("GET", "/ui/api/admin/accounts"), ("POST", f"/ui/api/admin/accounts/{key}/pairing"),
                         ("DELETE", f"/ui/api/admin/accounts/{key}/agents"), ("POST", "/ui/api/summaries/download"),
                         ("POST", "/ui/api/summaries/cancel"), ("DELETE", "/ui/api/summaries")):
        assert server.client.request(method, path, headers=boss_cli).status_code == 403, (method, path)
    # The admin-only parts of the answers aren't given to an admin's script either.
    info = server.client.get("/ui/api/info", headers=boss_cli).json()
    assert info["signedIn"]["admin"] is False and all("loaded" not in m for m in info["models"])
    assert "lastSeconds" not in server.client.get("/ui/api/summaries", headers=boss_cli).json()
    # Through the browser, the same person is an admin.
    assert server.ui(BOSS, "GET", "/admin/accounts").status_code == 200


def test_a_forged_proxy_header_beside_a_code_or_on_the_probes_gets_nothing(server):
    code = server.code(ADA)
    boss = token(**BOSS)
    r = server.client.get("/api/v1/sessions", headers={"Authorization": f"Bearer {code}", "X-Forwarded-Access-Token": boss})
    assert r.status_code == 401
    r = server.client.get("/ui/api/admin/accounts", headers={"Authorization": f"Bearer {code}"})
    assert r.status_code == 401
    for path in ("/healthz", "/readyz"):
        r = server.client.get(path, headers={"X-Forwarded-Access-Token": boss})
        assert r.status_code in (200, 503) and set(r.json()) <= {"ok", "error"}
    # A path that starts as the phone's and routes elsewhere: classified by the same string.
    r = server.client.get("/api/../ui/api/admin/accounts", headers={"Authorization": f"Bearer {code}"})
    assert r.status_code in (401, 404)  # (httpx removes the dot segments before sending: then it is /ui/api with a code)


# ---------------------------------------------------------------------------------------------
# A1. Behind the chart's proxy, leaving the users group never stops a code at once


class Browser:
    """A browser without JavaScript: a cookie jar, and redirects followed by hand."""

    def __init__(self):
        self.jar = http.cookiejar.CookieJar()

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None

        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), NoRedirect)

    def go(self, url: str, data: bytes | None = None) -> tuple[int, str, bytes]:
        for _ in range(10):
            req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET")
            try:
                with self.opener.open(req, timeout=30) as r:
                    return r.status, url, r.read()
            except urllib.error.HTTPError as e:
                if e.code in (301, 302, 303, 307):
                    url, data = urllib.parse.urljoin(url, e.headers["Location"]), None
                    continue
                return e.code, url, e.read()
        raise AssertionError("too many redirects")

    def sign_in(self, origin: str, user: str, password: str) -> int:
        status, url, body = self.go(origin + "/")
        action = re.search(rb'action="([^"]+)"', body)
        assert action, body[:300]
        form = urllib.parse.urlencode({"username": user, "password": password}).encode()
        status, url, body = self.go(urllib.parse.urljoin(url, action.group(1).decode().replace("&amp;", "&")), form)
        return status


@pytest.fixture
def stand_in(tmp_path):
    sys.path.insert(0, str(TOOLS))
    import cluster_check

    saved = json.loads(json.dumps(cluster_check.PEOPLE))
    origin, issuer, passwords, stop = cluster_check.start_stand_in(tmp_path, backend_logout=True)
    yield cluster_check, origin, passwords
    stop()
    cluster_check.PEOPLE.clear()
    cluster_check.PEOPLE.update(saved)


def test_behind_the_charts_proxy_leaving_the_users_group_stops_the_code_at_once(stand_in):
    """Decision 6: the code stops at once when a browser sign-in shows the person has left the
    users group. The chart gives oauth2-proxy --allowed-group, which turns such a sign-in away
    (403 at its callback, and at every request of a session it holds) before it reaches the app,
    so spaces.refused never runs and the code works on for up to 30 days. The stand-in proxy is
    cluster_check's, which plays the chart's switches."""
    cluster_check, origin, passwords = stand_in
    grace = Browser()
    assert grace.sign_in(origin, "grace", passwords["grace"]) == 200
    status, _, body = grace.go(origin + "/ui/api/pair")
    assert status == 200, body[:300]
    code = json.loads(body)["token"]

    def phone() -> int:
        req = urllib.request.Request(origin + "/api/v1/sessions", headers={"Authorization": f"Bearer {code}"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    assert phone() == 200
    # Grace leaves the users group. She signs out and in again in her browser, as decision 6 has it.
    cluster_check.PEOPLE["grace"]["groups"] = ["/other-team"]
    grace.go(origin + "/oauth2/sign_out?rd=%2F")
    again = Browser()
    assert again.sign_in(origin, "grace", passwords["grace"]) == 403  # the proxy's own refusal
    assert phone() == 401, "Grace's pairing code still works after a browser sign-in that showed she has left"


# ---------------------------------------------------------------------------------------------
# Raw paths under uvicorn (these pass): nothing a path does moves a code onto the page's API,
# or the proxy's header onto the phone's


def test_raw_paths_under_uvicorn_keep_each_way_in_to_its_routes(server, env):
    import socket
    import threading

    import uvicorn

    code = server.code(ADA)
    browser = token(**BOSS)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    run = uvicorn.Server(uvicorn.Config(server.api, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=run.run, daemon=True).start()
    while not run.started:
        time.sleep(0.02)

    def raw(path: str, headers: dict) -> int:
        with socket.create_connection(("127.0.0.1", port), timeout=10) as s:
            head = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
            s.sendall(f"GET {path} HTTP/1.1\r\nHost: audiocool.example.com\r\nConnection: close\r\n{head}\r\n".encode())
            data = b""
            while chunk := s.recv(65536):
                data += chunk
        return int(data.split(b" ", 2)[1])

    try:
        with_code = {"Authorization": f"Bearer {code}"}
        for path in ("/api/../ui/api/admin/accounts", "/api/%2e%2e/ui/api/pair", "/api/v1/../../ui/api/pair",
                     "/api/v1/%2F..%2F..%2Fui/api/pair", "/mcp/../ui/api/pair"):
            assert raw(path, with_code) in (401, 404), path
        only_proxy = {"X-Forwarded-Access-Token": browser}
        for path in ("/ui/api/../api/v1/sessions", "/ui/../api/v1/sessions", "/%61pi/v1/sessions", "//api/v1/sessions",
                     "/ui/api/../mcp"):
            assert raw(path, only_proxy) in (401, 404), path
        # A code on the page's own routes, and the admin's, whatever the path's spelling.
        for path in ("/ui/api/pair", "//ui/api/admin/accounts", "/ui/api/admin/accounts/"):
            assert raw(path, with_code) == 401, path
    finally:
        run.should_exit = True


def test_a_token_issued_after_the_refusal_ends_it(server):
    """The other side of A5: once they are back in the group, a token issued since lets the
    code work again at once, however the server's own clock has moved."""
    code = server.code(ADA)
    then = int(time.time()) - 30
    assert server.ui({**ADA, "groups": ["/other-team"], "iat": then}, "GET", "/info").status_code == 403
    assert server.phone(code, "GET", "/sessions").status_code == 401
    assert server.ui({**ADA, "iat": then + 1}, "GET", "/info").status_code == 200
    assert server.phone(code, "GET", "/sessions").status_code == 200
    assert "refusedAt" not in server.space(ADA).profile


def test_a_token_of_the_same_second_as_the_refused_one_doesnt_end_it(server):
    """A5 to the second: a token's time of issue is in whole seconds. On the kind cluster
    (stage1e), grace signed in, left the users group and was refused within one second, and
    the browser she had signed in with first, whose token named the group and was of that same
    second, made her code work again at once until the proxy renewed its token four minutes
    later. A token of the same second as the refused one can't be told from an older one."""
    code = server.code(ADA)
    then = int(time.time()) - 30
    assert server.ui({**ADA, "groups": ["/other-team"], "iat": then}, "GET", "/info").status_code == 403
    assert server.phone(code, "GET", "/sessions").status_code == 401
    assert server.ui({**ADA, "iat": then, "exp": then + 300}, "GET", "/info").status_code == 200
    assert server.phone(code, "GET", "/sessions").status_code == 401, "a token of the refused one's second ended the refusal"
    assert server.ui({**ADA, "iat": then + 1}, "GET", "/info").status_code == 200
    assert server.phone(code, "GET", "/sessions").status_code == 200


def test_a_refused_token_with_no_time_of_issue_known_is_ended_by_any_good_sign_in(server):
    code = server.code(ADA)
    space = server.space(ADA)
    assert space.refuse() is True and "refusedIssued" not in space.profile
    assert server.phone(code, "GET", "/sessions").status_code == 401
    assert server.ui(ADA, "GET", "/info").status_code == 200
    assert server.phone(code, "GET", "/sessions").status_code == 200
