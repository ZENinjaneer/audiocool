"""Pairing with a phone switched off (``--no-pairing``, ``AUDIOCOOL_PAIRING=off``; the server's
``pairing``): the phone API is refused outright, whatever token a request carries, the code of a
phone paired before included; no pairing code is given or made, for the person or by an admin;
the page is told; agents and the web UI's own routes are as before. On the single-user app and on
a server people sign in to (test_spaces.py's, with test_auth.py's stand-in provider; the people
are invented). With pairing on, as it is unless asked, everything is as it was."""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from audiocool_desktop.__main__ import banner
from audiocool_desktop.server import PAIRING_OFF, create_app, pairing_setting
from conftest import phone_session
from test_auth import token
from test_spaces import ADA, BOSS, SID, Server

UI = {"X-AudioCool": "1"}
STREAM = {"format": "pcm_s16le", "sampleRate": 48_000, "channels": 1, "source": "Browser microphone"}
LIVE = "9c41d07be2a35f68"  # (a stream's id: none runs)
#: Every route of the phone API (desktop/README.md, "API (phone)") with what a phone sends it, and
#: a path under /api/ that is none of them.
PHONE_ROUTES = [
    ("GET", "/api/v1/ping", {}),
    ("GET", "/api/v1/sessions", {}),
    ("PUT", f"/api/v1/sessions/{SID}", {"json": {"session": phone_session(SID, title="Sent again"), "files": {}}}),
    ("PUT", f"/api/v1/sessions/{SID}/files/recording-1.m4a", {"content": bytes(64)}),
    ("POST", f"/api/v1/sessions/{SID}/transcribe", {"json": {}}),
    ("GET", f"/api/v1/sessions/{SID}", {}),
    ("POST", "/api/v1/reply", {"json": {"prompt": "Say hello", "maxTokens": 10}}),
    ("POST", "/api/v1/imports?name=standup.m4a", {"content": bytes(64)}),
    ("POST", "/api/v1/streams", {"json": STREAM}),
    ("GET", "/api/v1/streams", {}),
    ("GET", f"/api/v1/streams/{LIVE}", {}),
    ("PATCH", f"/api/v1/streams/{LIVE}?offset=0", {"content": bytes(960)}),
    ("POST", f"/api/v1/streams/{LIVE}/frames?at=0", {"content": b"\xff\xd8\xff\xe0"}),
    ("POST", f"/api/v1/streams/{LIVE}/finalize", {}),
    ("POST", f"/api/v1/streams/{LIVE}/notes", {"json": {"mark": True}}),
    ("POST", f"/api/v1/streams/{LIVE}/end", {}),
    ("GET", "/api/v2/anything", {}),
]


def refused(r) -> bool:
    return r.status_code == 403 and r.json() == {"error": PAIRING_OFF}


def test_the_setting_is_on_unless_it_says_off_and_nothing_else_is_taken():
    assert [pairing_setting(v) for v in (None, "", " on ", "ON", "yes", "1", "true")] == [True] * 7
    assert [pairing_setting(v) for v in ("off", " OFF ", "no", "0", "false", "False")] == [False] * 6
    for wrong in ("of", "disabled", "maybe", "2", "off please"):
        with pytest.raises(ValueError):
            pairing_setting(wrong)


def test_a_setting_that_is_neither_stops_the_server(tmp_path, monkeypatch, capsys):
    from audiocool_desktop.__main__ import main

    monkeypatch.setenv("AUDIOCOOL_PAIRING", "disabled")
    assert main(["--home", str(tmp_path / "home"), "--port", "1"]) == 2
    err = capsys.readouterr().err
    assert "AUDIOCOOL_PAIRING: 'disabled' is neither on nor off" in err and "Port 1" not in err
    assert not (tmp_path / "home").exists()  # (stopped before anything was made)


@pytest.mark.parametrize("args, setting, pairing", [([], None, True), (["--no-pairing"], None, False), ([], "off", False),
                                                    ([], "on", True), (["--no-pairing"], "on", False), ([], "", True)])
def test_the_server_is_started_with_pairing_as_it_is_asked(tmp_path, monkeypatch, capsys, args, setting, pairing):
    from audiocool_desktop import __main__, app as app_module, server as server_module

    class Stop(Exception):
        pass

    class Stand:
        """What the server's start asks of the App before the routes are made."""
        summaries = type("Summaries", (), {"status": staticmethod(lambda: {"state": "missing", "model": None})})()
        streams = type("Streams", (), {"live": None})()

        def close(self):
            pass

    given = {}

    def made(app, **kwargs):
        given.update(kwargs)
        raise Stop()

    monkeypatch.setattr(app_module, "App", lambda *a, **k: Stand())
    monkeypatch.setattr(server_module, "create_app", made)
    monkeypatch.delenv("AUDIOCOOL_PAIRING", raising=False)
    monkeypatch.setenv("AUDIOCOOL_HOST", "0.0.0.0")
    if setting is not None:
        monkeypatch.setenv("AUDIOCOOL_PAIRING", setting)
    with pytest.raises(Stop):
        __main__.main(["--home", str(tmp_path / "home"), "--port", "0", "--no-prefetch", *args])
    assert given["pairing"] is pairing
    printed = capsys.readouterr().out
    assert ("Pairing code:" in printed) is pairing and ("Phone URL" in printed) is pairing and ("Pair the phone" in printed) is pairing
    assert ("Pairing:                  off" in printed) is not pairing


def test_the_banner_prints_nothing_for_a_phone_with_pairing_off():
    usual = dict(version="1.1.0", port=8765, host="0.0.0.0", lan=["192.168.1.20"], token="ABCD2345", library="/library",
                 gpu=None, model="Fake best", summaries=None, live=None)
    off = banner(**usual, pairing=False)
    assert "Pairing:                  off: no phone is paired, and the phone API is refused" in off
    assert "Listening on:             http://0.0.0.0:8765\n" in off
    assert "ABCD2345" not in off and "phone" not in off.replace("no phone is paired, and the phone API is refused", "").lower()
    secure = banner(**usual, pairing=False, remote_ui=True, https=True, self_signed=True)
    assert "self-signed certificate" in secure and "phone" not in secure.replace("no phone is paired, and the phone API is refused", "").lower()
    # On, as it is unless asked, it is as it was.
    on = banner(**usual, https=True, self_signed=True)
    assert "Pairing code:             ABCD2345" in on and "Phone URL (same Wi-Fi):   https://192.168.1.20:8765" in on
    assert "Summaries for the phone:  off" in on and "the phone can't pair with this server" in on and "Pair the phone from the Pair page" in on


def test_the_phone_api_is_refused_outright_even_to_the_phone_paired_before(env):
    env.sync_with_audio()  # (sent while pairing was on)
    code, before = env.config.token, env.app.library.get(SID).session["title"]
    off = TestClient(create_app(env.app, pairing=False))
    try:
        began = time.monotonic()
        for method, path, sent in PHONE_ROUTES:
            for headers in ({"Authorization": f"Bearer {code}"}, {}, {"Authorization": "Bearer WRONGCODE"}):
                r = off.request(method, path, headers=headers, **sent)
                assert refused(r), (method, path, headers, r.status_code, r.text)
        # No code was looked at, so none was taken for a guess: nothing waited.
        assert time.monotonic() - began < 10
        # Nothing was done: the meeting is as the phone left it, and no stream was begun.
        assert [e.id for e in env.app.library.entries()] == [SID] and env.app.library.get(SID).session["title"] == before
        assert env.app.streams.all() == []
    finally:
        off.close()
    # With pairing on, the same phone gets in as before.
    assert env.client.get("/api/v1/ping", headers=env.auth).status_code == 200


def test_no_pairing_code_is_given_or_made_and_the_page_is_told(env):
    code = env.config.token
    off = TestClient(create_app(env.app, pairing=False))
    try:
        for method, path in (("GET", "/ui/api/pair"), ("POST", "/ui/api/pair/reset")):
            r = off.request(method, path, headers=UI)
            assert refused(r) and code not in r.text, path
        assert env.config.token == code  # (and no new one was made)
        info = off.get("/ui/api/info").json()
        assert info["pairing"] is False and code not in json.dumps(info)
        assert code not in off.get("/ui/api/settings").text
    finally:
        off.close()
    assert env.ui("GET", "/info").json()["pairing"] is True and env.ui("GET", "/pair").json()["token"] == code


def test_agents_and_the_record_page_are_as_before_with_pairing_off(env):
    off = TestClient(create_app(env.app, pairing=False))
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    try:
        # Before any token is made, an agent is told where one is made: the Agents section of Settings.
        r = off.post("/mcp", headers={"Authorization": "Bearer nothing-yet"}, json=ping)
        assert r.status_code == 404 and "Settings › Agents makes a token for them" in r.json()["error"]
        agent = off.post("/ui/api/agents/token", headers=UI).json()["token"]
        assert off.post("/mcp", headers={"Authorization": f"Bearer {agent}"}, json=ping).json() == {"jsonrpc": "2.0", "id": 1, "result": {}}
        assert refused(off.get("/api/v1/sessions", headers={"Authorization": f"Bearer {agent}"}))
        # The Record page records through the web UI's own routes, not the phone's.
        s = off.post("/ui/api/streams", headers=UI, json=STREAM).json()
        assert off.patch(f"/ui/api/streams/{s['id']}?offset=0", headers=UI, content=bytes(48_000)).json()["offset"] == 48_000
        done = off.post(f"/ui/api/streams/{s['id']}/end", headers=UI).json()
        assert off.get(f"/ui/api/sessions/{done['sessionId']}").status_code == 200
    finally:
        off.close()


def test_a_server_people_sign_in_to_refuses_every_phone_and_gives_no_code(env):
    # First with pairing on: Ada pairs her phone, which sends a meeting, and lets an agent in.
    on = Server(env)
    try:
        code = on.code(ADA)
        on.sync(ADA)
        agent = on.ui(ADA, "POST", "/agents/token").json()["token"]
        boss = on.code(BOSS)
    finally:
        on.close()
    server = Server(env, pairing=False)
    try:
        for method, path, sent in PHONE_ROUTES:
            # Her phone's code, her provider token as a program sends it and as the proxy passes a
            # browser's on, an admin's code, an agent's token, and nothing.
            for headers in ({"Authorization": f"Bearer {code}"}, {"Authorization": f"Bearer {token(**ADA)}"},
                            {"X-Forwarded-Access-Token": token(**ADA)}, {"Authorization": f"Bearer {boss}"},
                            {"Authorization": f"Bearer {agent}"}, {}):
                r = server.client.request(method, path, headers=headers, **sent)
                assert refused(r), (method, path, r.status_code, r.text)
        # No code is given or made: hers, or by an admin.
        for method, path in (("GET", "/pair"), ("POST", "/pair/reset")):
            r = server.ui(ADA, method, path)
            assert refused(r) and code not in r.text, path
        key = server.space(ADA).key
        assert refused(server.ui(BOSS, "POST", f"/admin/accounts/{key}/pairing"))
        assert server.ui(ADA, "POST", f"/admin/accounts/{key}/pairing").status_code == 403  # (nor by anybody else)
        assert server.space(ADA).config.token == code
        accounts = server.ui(BOSS, "GET", "/admin/accounts")
        assert accounts.status_code == 200 and code not in accounts.text
        assert server.ui(ADA, "GET", "/info").json()["pairing"] is False
        # Her agent, her page and the cluster's probes are as before.
        assert server.rpc(agent, "ping").json() == {"jsonrpc": "2.0", "id": 1, "result": {}}
        assert [s["id"] for s in server.ui(ADA, "GET", "/sessions").json()["sessions"]] == [SID]
        assert server.client.get("/healthz").status_code == 200
    finally:
        server.close()
    # With pairing on again, her phone's code gets in as before: it was never changed.
    again = Server(env)
    try:
        assert again.phone(code, "GET", "/ping").status_code == 200
        assert again.ui(ADA, "GET", "/info").json()["pairing"] is True
    finally:
        again.close()
