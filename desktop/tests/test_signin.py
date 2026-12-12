"""The server with sign-in through a provider switched on (server.py's guard_signed_in): every
request needs a good token from the provider, from wherever it comes; nothing else lets it in.
Keys and tokens are the stand-ins of test_auth.py, so nothing goes over the network."""

from __future__ import annotations

import logging

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from audiocool_desktop import auth
from audiocool_desktop.__main__ import banner, main
from audiocool_desktop.server import create_app, identity_of
from test_auth import ADMINS, ISSUER, KEY, NEW_KEY, USERS, Provider, b64, settings, token

UI = {"X-AudioCool": "1"}
PAGES = ("/", "/static/app.js", "/ui/api/info", "/ui/api/sessions", "/ui/api/pair", "/ui/api/jobs")


class Signed:
    def __init__(self, env):
        self.provider = Provider()
        self.verifier = auth.Verifier(settings(), fetch=self.provider.fetch, clock=self.provider.clock)
        self.api = create_app(env.app, verifier=self.verifier)

        def whoami(request: Request):
            who = identity_of(request)
            return {"subject": who.subject, "username": who.username, "admin": who.admin}

        self.api.add_api_route("/ui/api/whoami", whoami)  # ahead of the routes that answer any path
        self.api.router.routes.insert(0, self.api.router.routes.pop())

        self.local = TestClient(self.api)  # this computer, as a proxy beside the server would be
        self.remote = TestClient(self.api, client=("10.1.2.3", 40000), base_url="http://audiocool.example.com")

    def close(self):
        self.local.close()
        self.remote.close()


@pytest.fixture
def signed(env):
    s = Signed(env)
    yield s
    s.close()


def proxied(tok: str | None = None, **extra) -> dict:
    """What oauth2-proxy sends on with --pass-access-token."""
    return {"X-Forwarded-Access-Token": tok or token(), **extra}


def test_nothing_is_served_without_a_token_even_to_this_computer(signed, env):
    for client in (signed.local, signed.remote):
        for path in PAGES:
            r = client.get(path)
            assert r.status_code == 401, path
            assert r.headers["www-authenticate"] == "Bearer"
        assert client.get("/").text == "AudioCool: sign in first\n"
        assert client.get("/ui/api/sessions").json() == {"error": "sign in first"}
        assert client.post("/ui/api/streams", headers=UI, json={}).status_code == 401
    assert env.app.library.entries() == []


def test_the_pairing_code_and_the_agent_token_let_nobody_in(signed, env):
    agent = env.app.config.make_agent_token()
    for client in (signed.local, signed.remote):
        assert client.get("/api/v1/ping", headers=env.auth).status_code == 401
        assert client.get("/api/v1/sessions", headers=env.auth).status_code == 401
        assert client.post("/mcp", headers={"Authorization": f"Bearer {agent}"}, json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401


def test_what_the_proxy_says_about_a_person_without_a_token_lets_nobody_in(signed):
    for headers in ({"X-Forwarded-User": "ada", "X-Forwarded-Groups": USERS}, {"X-Auth-Request-User": "ada"},
                    {"Authorization": "Basic YWRhOg=="}, {"X-Forwarded-Email": "ada@example.com"}):
        assert signed.local.get("/ui/api/sessions", headers=headers).status_code == 401


def test_a_good_token_from_the_proxy_opens_the_web_ui(signed):
    for client in (signed.local, signed.remote):
        for path in PAGES:
            assert client.get(path, headers=proxied()).status_code == 200, path
        r = client.get("/ui/api/whoami", headers=proxied())
        assert r.json() == {"subject": "0f8fad5b-d9cb-469f-a165-70867728950e", "username": "ada", "admin": False}
        assert r.headers["cache-control"] == "no-store" and r.headers["x-frame-options"] == "DENY"
    assert signed.remote.get("/ui/api/whoami", headers=proxied(token(groups=[ADMINS]))).json()["admin"] is True


def test_changes_from_the_web_ui_still_need_its_header(signed):
    r = signed.local.post("/ui/api/streams", headers=proxied(), json={})
    assert r.status_code == 403 and r.json() == {"error": "missing X-AudioCool header"}


def test_a_bad_token_is_refused_and_told_nothing(signed):
    for tok in (token(KEY, "k1", aud="account"), token(NEW_KEY, "k1"), token(iss=ISSUER + "x"), "garbage", token(typ="ID")):
        r = signed.remote.get("/ui/api/sessions", headers=proxied(tok))
        assert r.status_code == 401 and r.json() == {"error": auth.BadToken.public}
        assert r.headers["www-authenticate"] == 'Bearer error="invalid_token"'


def test_somebody_outside_the_users_group_is_forbidden(signed, caplog):
    caplog.set_level(logging.INFO, logger="audiocool_desktop.server")
    r = signed.remote.get("/ui/api/sessions", headers=proxied(token(groups=["/staff"])))
    assert r.status_code == 403 and r.json() == {"error": auth.NotAllowed.public}
    assert "ada" in caplog.text and "may not use" in caplog.text  # for the operator


def test_without_the_providers_keys_nobody_gets_in(env):
    provider = Provider()
    provider.down = True
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    with TestClient(create_app(env.app, verifier=verifier)) as client:
        r = client.get("/ui/api/sessions", headers=proxied())
        assert r.status_code == 503 and r.json() == {"error": auth.KeysUnavailable.public}
        assert client.get("/healthz").json() == {"ok": True}  # alive, but not ready
        r = client.get("/readyz")
        assert r.status_code == 503 and "refused" not in r.text and ISSUER not in r.text
        provider.down = False
        provider.now += auth.KeySet.RETRY_WAIT
        assert client.get("/readyz").json() == {"ok": True}
        assert client.get("/ui/api/sessions", headers=proxied()).status_code == 200


def test_the_probes_say_nothing_else(signed):
    assert signed.remote.get("/healthz").json() == {"ok": True}
    assert signed.remote.get("/readyz").json() == {"ok": True}
    for path in ("/healthz/", "/healthz/ui/api/sessions", "/readyzz", "/ui/api/healthz"):
        assert signed.remote.get(path).status_code == 401, path


def test_the_phone_and_agents_routes_take_a_bearer_token_only(signed, env):
    tok = token()
    bearer = {"Authorization": f"Bearer {tok}"}
    assert signed.remote.get("/api/v1/sessions", headers=bearer).status_code == 200
    r = signed.remote.post("/mcp", headers=bearer, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r.status_code == 200 and r.json()["result"] == {}
    # Through the proxy with --skip-jwt-bearer-tokens: the same token in both headers.
    assert signed.remote.get("/api/v1/sessions", headers={**bearer, "X-Forwarded-Access-Token": tok}).status_code == 200
    # But never a token the proxy added for a browser's cookie alone: a page on another site
    # could have the browser send that.
    for path in ("/api/v1/sessions", "/api/v1/ping"):
        r = signed.remote.get(path, headers=proxied(tok))
        assert r.status_code == 401 and "Authorization: Bearer" in r.json()["error"]
    assert signed.remote.post("/mcp", headers=proxied(tok), json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401


def test_agents_from_a_web_page_are_still_refused(signed):
    r = signed.remote.post("/mcp", headers={"Authorization": f"Bearer {token()}", "Origin": "https://evil.example.net"},
                           json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r.status_code == 403


def test_a_script_with_a_bearer_token_can_use_the_web_uis_api_too(signed):
    bearer = {"Authorization": f"Bearer {token()}"}
    assert signed.remote.get("/ui/api/sessions", headers=bearer).status_code == 200
    assert signed.remote.get("/ui/api/whoami", headers=bearer).json()["username"] == "ada"


def test_without_a_verifier_nothing_changes(env):
    # The single-user app: no probes, the pairing code for the phone, this computer for the web UI.
    assert env.client.get("/healthz").status_code == 404
    assert env.client.get("/api/v1/ping", headers=env.auth).status_code == 200
    assert env.client.get("/ui/api/sessions").status_code == 200
    assert env.remote.get("/ui/api/sessions").status_code == 403
    assert env.client.get("/ui/api/sessions", headers=proxied()).status_code == 200  # a token is no matter


def test_settings_that_are_there_but_wrong_stop_the_server(tmp_path, monkeypatch, capsys):
    for env in ({"AUDIOCOOL_OIDC_AUDIENCE": "audiocool"}, {"AUDIOCOOL_OIDC_ISUER": ISSUER},
                {"AUDIOCOOL_OIDC_ISSUER": "sso.example.com", "AUDIOCOOL_OIDC_AUDIENCE": "a", "AUDIOCOOL_OIDC_USERS_GROUP": USERS}):
        with monkeypatch.context() as m:
            for name, value in env.items():
                m.setenv(name, value)
            assert main(["--home", str(tmp_path / "home"), "--port", "1"]) == 2
        assert "Can't sign people in" in capsys.readouterr().err
    assert not (tmp_path / "home").exists()  # stopped before anything was started


def test_the_banner_with_sign_in():
    usual = dict(version="1.1.0", port=8765, host="0.0.0.0", lan=["192.168.1.20"], token="ABCD2345", library="/library",
                 gpu=None, model="Fake best", summaries=None, live=None)
    text = banner(**usual, remote_ui=True, signin=f"{ISSUER} (users {USERS})")
    assert f"Sign-in:                  {ISSUER} (users {USERS})" in text
    assert "ABCD2345" not in text and "not taken while sign-in is on" in text
    assert "NO LOGIN" not in text and "Pair the phone" not in text
    assert "ABCD2345" in banner(**usual)


# -- from the independent review ----------------------------------------------------------------


def test_the_server_answers_401_to_an_odd_alg(env, caplog):
    # (review F5) It answered 500, with a traceback of 40 lines in the log for each such request.
    caplog.set_level(logging.INFO, logger="audiocool_desktop.server")
    provider = Provider()
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    odd = f"{b64({'alg': ['RS256'], 'kid': 'k1'})}.{b64({'sub': 'x'})}.{b64(b'sig')}"
    with TestClient(create_app(env.app, verifier=verifier), raise_server_exceptions=False) as client:
        r = client.get("/ui/api/sessions", headers={"X-Forwarded-Access-Token": odd})
        assert r.status_code == 401 and r.json() == {"error": auth.BadToken.public}
    assert "Traceback" not in caplog.text


def test_a_surprise_while_checking_a_token_is_a_401_in_one_line(signed, monkeypatch, caplog):
    def boom(_headers):
        raise RuntimeError("a surprise\nover two lines")

    monkeypatch.setattr(signed.verifier, "identify", boom)
    r = signed.remote.get("/ui/api/sessions", headers=proxied())
    assert r.status_code == 401 and r.json() == {"error": auth.BadToken.public}
    lines = [rec for rec in caplog.records if "checking its token failed" in rec.getMessage()]
    assert len(lines) == 1 and lines[0].exc_info is None and "RuntimeError" in lines[0].getMessage()


def test_the_server_does_not_start_single_user_when_the_settings_are_empty(tmp_path, monkeypatch, capsys):
    # (review F1) Port 1 can't be had, so a server that went on past the settings stops at the
    # port ("Port 1 is already in use"), and one that refused the settings stops before it.
    for name in ("AUDIOCOOL_OIDC_ISSUER", "AUDIOCOOL_OIDC_AUDIENCE", "AUDIOCOOL_OIDC_USERS_GROUP"):
        monkeypatch.setenv(name, "")
    assert main(["--home", str(tmp_path / "home"), "--port", "1"]) == 2
    err = capsys.readouterr().err
    assert "Port 1 is already in use" not in err, "went on to start, as the single-user app with its pairing code"
    assert "Can't sign people in" in err


def test_a_refused_path_cannot_write_lines_of_its_own_into_the_log(env, caplog):
    caplog.set_level(logging.INFO, logger="audiocool_desktop.server")
    provider = Provider()
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    with TestClient(create_app(env.app, verifier=verifier)) as client:
        client.get("/x%0A12:00:00 INFO audiocool_desktop.server: admin signed in", headers={"X-Forwarded-Access-Token": "garbage"})
    assert not any("\n12:00:00 INFO" in r.getMessage() for r in caplog.records)


def test_with_sign_in_on_a_request_without_a_person_is_nobody_not_everybody(signed, env):
    # (review, for the next piece) identity_of never answers None with sign-in on: a route the
    # guard let by without a token (only the probes are) would be refused, not run as the owner.
    from audiocool_desktop.server import NotSignedIn

    def request_to(api) -> Request:
        return Request({"type": "http", "app": api, "headers": [], "method": "GET", "path": "/", "state": {}})

    with pytest.raises(NotSignedIn):
        identity_of(request_to(signed.api))
    assert identity_of(request_to(create_app(env.app))) is None  # the single-user app: nobody signs in


def test_a_route_asking_who_with_nobody_signed_in_answers_401(signed):
    from audiocool_desktop.server import NotSignedIn

    def raises(request: Request):
        raise NotSignedIn()

    signed.api.add_api_route("/ui/api/raises", raises)
    signed.api.router.routes.insert(0, signed.api.router.routes.pop())
    r = signed.remote.get("/ui/api/raises", headers=proxied())
    assert r.status_code == 401 and r.json() == {"error": "sign in first"}
