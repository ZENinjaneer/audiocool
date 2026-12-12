"""Somebody the server refuses (in neither group, or no longer in the users group), and what an
admin is told of it: the page a browser is shown, with a way to sign out (the kind cluster
run's finding 8); everything else answered as before; and, in the admin's list of people, when a refusal stopped
somebody's pairing code and agent token and when they lapse (finding 9). The people are
test_spaces.py's invented ones."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import time

import pytest

from audiocool_desktop import auth
from audiocool_desktop import spaces as spaces_module
from audiocool_desktop.server import wants_page
from audiocool_desktop.spaces import DAY_MS
from test_auth import ISSUER, token
from test_spaces import ADA, BOSS, Server, server  # noqa: F401 (server is a fixture)

#: What Chrome sends for a page it navigates to (and Firefox and Safari much the same).
NAVIGATION = {"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document",
              "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8"}
LEFT = {**ADA, "groups": ["/other-team"]}  # Ada, once she has left the users group
SIGNOUT = "https://audiocool.example.com/oauth2/sign_out?rd=%2F&from=refused"


def as_browser(server: Server, who: dict, path: str, method: str = "GET", **headers):
    return server.client.request(method, path, headers={"X-Forwarded-Access-Token": token(**who), **headers})


@pytest.fixture
def chart(env):
    """The server as the chart sets it up: Sign out goes to the proxy's, which ends the provider's session too."""
    s = Server(env, signout=SIGNOUT)
    yield s
    s.close()


def test_a_browser_shown_the_refusal_gets_a_page_with_a_way_to_sign_out(chart):
    for path in ("/", "/record", "/library"):
        r = as_browser(chart, LEFT, path, **NAVIGATION)
        assert r.status_code == 403 and r.headers["content-type"] == "text/html; charset=utf-8", path
        page = r.text
        assert "your account isn&#x27;t allowed to use this AudioCool" in page
        # The way out is the address the page's own Sign out goes to.
        assert re.findall(r'<a [^>]*href="([^"]*)"', page) == [SIGNOUT.replace("&", "&amp;")]
        assert "<script" not in page and "/static/" not in page and "src=" not in page
        assert r.headers["cache-control"] == "no-store" and r.headers["x-frame-options"] == "DENY"
        policy = r.headers["content-security-policy"]
        assert "default-src 'none'" in policy and "frame-ancestors 'none'" in policy and "script-src" not in policy
        # The page's one style is let in by its hash, and nothing else is.
        (style,) = re.findall(r"<style>(.*?)</style>", page, re.S)
        assert f"style-src 'sha256-{base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()}'" in policy


def test_an_accept_header_that_prefers_html_is_a_page_too_where_no_fetch_mode_is_sent(chart):
    # (A browser sends Sec-Fetch-Mode only to a secure context: on plain http to another host, none.)
    r = as_browser(chart, LEFT, "/", Accept=NAVIGATION["Accept"])
    assert r.status_code == 403 and 'id="sign-out"' in r.text


def test_the_default_way_out_is_the_proxys_sign_out(server):
    r = as_browser(server, LEFT, "/", **NAVIGATION)
    assert re.findall(r'<a [^>]*href="([^"]*)"', r.text) == ["/oauth2/sign_out"]


def test_everything_else_keeps_its_answer(chart):
    """The page's API, the phone's, /mcp and the static files, and whatever isn't a page's own
    request: the answers are what they were, whatever a browser says it wants."""
    cases = [("GET", "/ui/api/info"), ("GET", "/ui/api/sessions"), ("POST", "/ui/api/agents/token"), ("GET", "/static/app.js"),
             ("GET", "/static/app.css"), ("POST", "/")]
    for method, path in cases:
        plain = as_browser(chart, LEFT, path, method)
        browsing = as_browser(chart, LEFT, path, method, **NAVIGATION)
        assert (browsing.status_code, browsing.headers["content-type"], browsing.content) == \
               (plain.status_code, plain.headers["content-type"], plain.content) and plain.status_code == 403, (method, path)
    assert as_browser(chart, LEFT, "/ui/api/info", **NAVIGATION).json() == {"error": auth.NotAllowed.public}
    assert as_browser(chart, LEFT, "/static/app.js", **NAVIGATION).text == f"AudioCool: {auth.NotAllowed.public}\n"
    # A script's fetch of the page (it may ask for html), curl's, and a request with no Accept: a line of text.
    for headers in ({"Sec-Fetch-Mode": "cors", "Accept": "text/html"}, {"Accept": "*/*"}, {}):
        r = as_browser(chart, LEFT, "/", **headers)
        assert r.status_code == 403 and r.text == f"AudioCool: {auth.NotAllowed.public}\n", headers
    # The phone's API and /mcp, with a provider's token of somebody refused: JSON, as before.
    bearer = {"Authorization": f"Bearer {token(**LEFT)}", **NAVIGATION}
    for method, path in (("GET", "/api/v1/sessions"), ("POST", "/mcp")):
        r = chart.client.request(method, path, headers=bearer)
        assert r.status_code == 403 and r.json() == {"error": auth.NotAllowed.public}, path
    # Nobody signed in is told to sign in, as before (the proxy sends them to the provider first).
    r = chart.client.get("/", headers=NAVIGATION)
    assert r.status_code == 401 and r.text == "AudioCool: sign in first\n"


def test_the_page_doesnt_keep_the_refusal_from_stopping_the_codes(chart):
    code = chart.code(ADA)
    assert as_browser(chart, LEFT, "/", **NAVIGATION).status_code == 403
    assert chart.phone(code, "GET", "/sessions").status_code == 401


def test_what_is_a_page_request():
    assert wants_page({"sec-fetch-mode": "navigate"}) and not wants_page({"sec-fetch-mode": "cors", "accept": "text/html"})
    assert not wants_page({"sec-fetch-mode": "no-cors", "accept": "text/html"})
    assert wants_page({"accept": "text/html"}) and wants_page({"accept": "text/html,application/xhtml+xml,*/*;q=0.8"})
    assert wants_page({"accept": "application/xhtml+xml"})
    for accept in ("*/*", "", "application/json", "image/avif,image/webp,*/*;q=0.8", "application/json, text/html;q=0.5",
                   "text/html;q=0", "text/css,*/*;q=0.1"):
        assert not wants_page({"accept": accept}), accept
    assert not wants_page({})


# ---------------------------------------------------------------------------------------------
# Finding 9: the admin's list of people


def accounts(server: Server) -> dict:
    return {a["username"]: a for a in server.ui(BOSS, "GET", "/admin/accounts").json()["accounts"]}


def test_the_admins_list_says_when_a_refusal_stopped_a_persons_codes_and_when_they_lapse(server):
    before = int(time.time() * 1000)
    server.code(ADA)
    ada = accounts(server)["ada"]
    assert ada["refusedAt"] is None and before <= ada["browserAt"] <= int(time.time() * 1000)
    assert ada["lapsesAt"] == ada["browserAt"] + 30 * DAY_MS
    # She has left the users group (a token of a second before the one that lets her in again:
    # one of the same second doesn't end a refusal).
    assert server.ui({**LEFT, "iat": int(time.time()) - 1}, "GET", "/info").status_code == 403
    ada = accounts(server)["ada"]
    assert isinstance(ada["refusedAt"], int) and ada["refusedAt"] >= ada["browserAt"]
    assert accounts(server)["boss"]["refusedAt"] is None
    # Let in again, the refusal is over.
    assert server.ui(ADA, "GET", "/info").status_code == 200
    assert accounts(server)["ada"]["refusedAt"] is None


def test_the_admins_list_says_by_the_servers_clock_whether_the_codes_have_lapsed(env):
    """The page used to judge "stopped" against ``lapsesAt`` by the admin's browser's clock; the
    server says it by its own clock and its own rule (the second review of stage 1e, R8c)."""
    server = Server(env, tokens_lapse_days=30)
    try:
        server.code(ADA)
        assert accounts(server)["ada"]["lapsed"] is False
    finally:
        server.close()
    server = Server(env, tokens_lapse_days=1e-6)  # about a tenth of a second
    try:
        time.sleep(0.2)
        ada = accounts(server)["ada"]
        assert ada["lapsed"] is True and ada["lapsesAt"] < int(time.time() * 1000)
    finally:
        server.close()


def test_without_the_days_rule_nothing_lapses_by_days(env):
    server = Server(env, tokens_lapse_days=0)
    try:
        server.code(ADA)
        assert accounts(server)["ada"]["lapsesAt"] is None
    finally:
        server.close()


def test_the_copy_in_tool_says_so_of_a_refused_space_too(server, env):
    server.code(ADA)
    assert server.ui({**LEFT, "iat": int(time.time()) - 1}, "GET", "/info").status_code == 403
    found = spaces_module.whose(ISSUER, ADA["sub"], env.home)
    assert isinstance(found["refusedAt"], int) and "a browser sign-in was refused" in spaces_module.described(found)
    assert server.ui(ADA, "GET", "/info").status_code == 200
    profile = json.loads((server.space(ADA).home / "space.json").read_text())
    assert "refusedAt" not in profile and "refused" not in spaces_module.described(spaces_module.whose(ISSUER, ADA["sub"], env.home))
