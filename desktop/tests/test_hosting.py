"""Hosting it on a server: the web UI for other machines (off unless asked for), and HTTPS."""

from __future__ import annotations

import shutil
import socket
import ssl
import stat
import threading
import time

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from audiocool_desktop import tls
from audiocool_desktop.__main__ import banner, main
from audiocool_desktop.server import create_app, host_name
from conftest import wait_for

OTHER = ("192.168.1.77", 40000)  # a laptop on the same network
UI = {"X-AudioCool": "1"}
STREAM = {"format": "pcm_s16le", "sampleRate": 48_000, "channels": 1, "source": "Browser microphone"}


def test_other_machines_are_refused_unless_the_switch_is_on(env):
    for path in ("/", "/static/app.js", "/static/record.js", "/static/pcm-worklet.js", "/ui/api/sessions", "/ui/api/info", "/ui/api/streams"):
        r = env.remote.get(path)
        assert r.status_code == 403 and "only opens on this computer" in r.text, path
        assert 'docs/desktop/hosting.md, "Serve the web UI to other machines"' in r.text  # and it says where to read on
    assert env.remote.post("/ui/api/streams", headers=UI, json=STREAM).status_code == 403
    assert env.app.library.entries() == []


def test_with_the_switch_the_web_ui_is_served_to_other_machines(env):
    remote = TestClient(create_app(env.app, remote_ui=True), client=OTHER, base_url="http://192.168.1.20:8765")
    try:
        for path in ("/", "/static/app.js", "/static/record.js", "/static/pcm-worklet.js", "/ui/api/sessions", "/ui/api/streams"):
            assert remote.get(path).status_code == 200, path
        assert "<title>AudioCool Desktop</title>" in remote.get("/").text
        info = remote.get("/ui/api/info").json()
        assert info["remoteUi"] is True and info["https"] is False
        # It can record from there: the whole life of a stream, through the web UI's routes.
        s = remote.post("/ui/api/streams", headers=UI, json=STREAM).json()
        assert remote.patch(f"/ui/api/streams/{s['id']}?offset=0", headers=UI, content=bytes(48_000)).json()["offset"] == 48_000
        assert remote.post(f"/ui/api/streams/{s['id']}/notes", headers=UI, json={"mark": True}).status_code == 201
        done = remote.post(f"/ui/api/streams/{s['id']}/end", headers=UI).json()
        assert done["sessionId"] == s["sessionId"] and remote.get(f"/ui/api/sessions/{s['sessionId']}").status_code == 200
        # What protects the UI's own machine still holds: a change needs the header no other site can send.
        assert remote.post("/ui/api/streams", json=STREAM).status_code == 403
        assert remote.delete(f"/ui/api/sessions/{s['sessionId']}").status_code == 403
        # And the phone API is as it was: the pairing code, switch or no switch.
        assert remote.get("/api/v1/sessions").status_code == 401
        assert remote.get("/api/v1/sessions", headers=env.auth).status_code == 200
    finally:
        remote.close()


def test_the_host_must_still_be_this_server(env):
    """A page on another site, whose name was made to resolve to this server, can't read the
    library through a visitor's browser: it names itself in the Host header."""
    app = create_app(env.app, remote_ui=True, hosts=["recorder.example"])
    names = {
        "192.168.1.20:8765": 200, "10.1.2.3": 200, "[fd00::20]:8765": 200,  # any address is the server's own
        f"{socket.gethostname()}:8765": 200, "localhost:8765": 200,
        "recorder.example:8765": 200, "RECORDER.example": 200,  # a name it was told it goes by
        "evil.example:8765": 403, "recorder.example.evil.example": 403, "": 403,
    }
    for host, status in names.items():
        client = TestClient(app, client=OTHER, base_url="http://192.168.1.20:8765", headers={"Host": host})
        r = client.get("/ui/api/sessions")
        assert r.status_code == status, host
        if status == 403:
            assert "--allow-host" in r.text
        client.close()
    assert host_name("[::1]:8765") == "::1" and host_name("Example.org:80") == "example.org" and host_name("::1") == "::1"
    # Without the switch a known name changes nothing.
    plain = TestClient(create_app(env.app, hosts=["recorder.example"]), client=OTHER, headers={"Host": "recorder.example"})
    assert plain.get("/").status_code == 403
    plain.close()


def test_the_banner_says_what_the_switch_exposes():
    usual = dict(version="1.1.0", port=8765, host="0.0.0.0", lan=["192.168.1.20"], token="ABCD2345", library="/library",
                 gpu=None, model="Fake best", summaries=None, live="Fake live (CPU)")
    plain = banner(**usual)
    assert "http://localhost:8765/" in plain and "Phone URL (same Wi-Fi):   http://192.168.1.20:8765" in plain
    assert "Live text (recording):    Fake live (CPU)" in plain
    assert "NO LOGIN" not in plain and "other machines" not in plain and "https" not in plain
    remote = banner(**usual, remote_ui=True)
    assert "Web UI (other machines):  http://192.168.1.20:8765/" in remote
    assert "the web UI has NO LOGIN" in remote
    assert "Anyone who can reach port 8765 on this machine can read, play, change and" in remote
    assert "delete every recording and transcript in the library" in remote
    assert "refuse the microphone" in remote  # plain HTTP: the Record page won't record from elsewhere
    secure = banner(**usual, remote_ui=True, https=True, self_signed=True)
    assert "https://192.168.1.20:8765/" in secure and "http://" not in secure
    assert "NO LOGIN" in secure and "refuse the microphone" not in secure
    assert "self-signed certificate" in secure and "phone can't pair" in secure


def test_the_pair_page_gives_the_scheme_the_server_speaks(env):
    client = TestClient(create_app(env.app, https=True))
    try:
        body = client.get("/ui/api/pair").json()
        assert body["urls"] == ["https://192.168.1.20:8765"] and "url=https%3A%2F%2F192.168.1.20%3A8765" in body["codes"][0]["content"]
        assert client.get("/ui/api/info").json()["https"] is True
    finally:
        client.close()
    assert env.ui("GET", "/pair").json()["urls"] == ["http://192.168.1.20:8765"]


def test_https_options_that_do_not_fit_are_refused(tmp_path, capsys):
    cert = tmp_path / "cert.pem"
    cert.write_text("not really a certificate")
    for args in (["--https-cert", str(cert)], ["--https-key", str(cert)], ["--https-cert", str(cert), "--https-key", str(cert), "--https-self-signed"],
                 ["--https-cert", str(tmp_path / "missing.pem"), "--https-key", str(cert)]):
        with pytest.raises(SystemExit) as stop:
            main(["--home", str(tmp_path / "home"), *args])
        assert stop.value.code == 2
    assert "go together" in capsys.readouterr().err
    assert not (tmp_path / "home").exists()  # refused before anything was started


needs_openssl = pytest.mark.skipif(shutil.which("openssl") is None, reason="the openssl command isn't installed")


@needs_openssl
def test_a_self_signed_certificate_is_made_once_and_kept(tmp_path):
    folder = tmp_path / "home" / "tls"
    names = ["recorder", "recorder.example", "localhost", "127.0.0.1", "192.168.1.20"]
    cert, key = tls.self_signed(folder, names)
    assert cert == folder / "cert.pem" and key == folder / "key.pem"
    assert stat.S_IMODE(key.stat().st_mode) == 0o600 and stat.S_IMODE(folder.stat().st_mode) == 0o700
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)  # they belong together
    made = (cert.read_bytes(), key.read_bytes())
    assert tls.self_signed(folder, names) == (cert, key) and (cert.read_bytes(), key.read_bytes()) == made
    # The machine has a new address: a certificate that answers for it is made.
    tls.self_signed(folder, names + ["10.0.0.7"])
    assert cert.read_bytes() != made[0]
    assert (folder / "names.txt").read_text().strip().endswith("IP:10.0.0.7")
    assert tls.subject_names(["a.example", "10.0.0.7", "a.example", " ", "fd00::1"]) == "DNS:a.example,IP:10.0.0.7,IP:fd00::1"


def test_no_openssl_is_said_plainly(tmp_path, monkeypatch):
    monkeypatch.setattr(tls.shutil, "which", lambda name: None)
    with pytest.raises(tls.TlsError, match="openssl command isn't installed.*--https-cert"):
        tls.self_signed(tmp_path / "tls", ["localhost"])
    assert not (tmp_path / "tls").exists()


@needs_openssl
def test_the_server_speaks_https_with_that_certificate(env, tmp_path):
    cert, key = tls.self_signed(tmp_path / "tls", ["localhost", "127.0.0.1"])
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = uvicorn.Config(create_app(env.app, port=port, https=True), host="127.0.0.1", port=port, log_level="warning",
                            ssl_certfile=str(cert), ssl_keyfile=str(key))
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        assert wait_for(lambda: server.started, timeout=10)
        # A client that trusts exactly this certificate gets the web UI and the phone API over TLS.
        with httpx.Client(verify=ssl.create_default_context(cafile=str(cert)), base_url=f"https://localhost:{port}") as client:
            page = client.get("/")
            assert page.status_code == 200 and "AudioCool Desktop" in page.text
            assert client.get("/api/v1/ping", headers=env.auth).json()["app"] == "audiocool-desktop"
            s = client.post("/ui/api/streams", headers=UI, json=STREAM).json()
            assert client.patch(f"/ui/api/streams/{s['id']}?offset=0", headers=UI, content=bytes(96_000)).json()["offset"] == 96_000
            assert client.post(f"/ui/api/streams/{s['id']}/end", headers=UI).json()["durationMs"] >= 1000
        # One that doesn't know the certificate won't talk to it, and plain HTTP gets nowhere.
        with pytest.raises(httpx.ConnectError):
            httpx.get(f"https://localhost:{port}/", timeout=5)
        with pytest.raises(httpx.HTTPError):
            httpx.get(f"http://localhost:{port}/", timeout=5)
    finally:
        server.should_exit = True
        thread.join(10)
        time.sleep(0.05)
