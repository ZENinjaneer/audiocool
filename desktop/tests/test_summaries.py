"""Summaries for the phone: the model's download, its server's life, and the phone's API."""

from __future__ import annotations

import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import textwrap
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from audiocool_desktop import summaries as sm
from audiocool_desktop.summaries import Download, Summaries, fetch

FAKE = Path(__file__).parent / "fake_llama.py"


def fake_launcher(tmp: Path, mode: str = "ok"):
    def launch(model: Path, port: int, logfile: Path) -> subprocess.Popen:
        out = open(logfile, "ab")
        try:
            # The model's path on its command line, as llama-server's has it.
            return subprocess.Popen([sys.executable, str(FAKE), str(port), mode, str(tmp / "requests.jsonl"), str(model)], stdout=out, stderr=subprocess.STDOUT)
        finally:
            out.close()

    return launch


def make_ready(s: Summaries) -> None:
    """The files in place, as after a download (the model as an empty file of the right size)."""
    s.server_path.parent.mkdir(parents=True, exist_ok=True)
    s.server_path.write_text("")
    with open(s.model_path, "wb") as f:
        f.truncate(sm.MODEL.size)


def requests(tmp: Path) -> list[dict]:
    p = tmp / "requests.jsonl"
    return [json.loads(line) for line in p.read_text().splitlines()] if p.exists() else []


def test_a_reply_starts_the_server_once_and_it_stops_when_idle(tmp_path):
    s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path), idle_s=1.0)
    make_ready(s)
    try:
        assert s.status()["state"] == "ready"
        assert not s.status()["running"]
        assert s.reply("Summarize this part of the talk: sleep comes in cycles.", 140) == "Reply to: Summarize this part of the tal"
        first = s._proc
        assert s.status()["running"]
        assert s.reply("Another prompt", 50) == "Reply to: Another prompt"
        assert s._proc is first  # still the same server
        sent = requests(tmp_path)
        assert [r["max_tokens"] for r in sent] == [140, 50]
        assert sent[0]["messages"] == [{"role": "user", "content": "Summarize this part of the talk: sleep comes in cycles."}]
        assert sent[0]["temperature"] == 0.3
        # Unused for a while, it's stopped (giving the GPU memory back), and started again when needed.
        deadline = time.monotonic() + 10
        while s.status()["running"] and time.monotonic() < deadline:
            time.sleep(0.1)
        assert not s.status()["running"]
        assert first.poll() is not None
        assert s.reply("After a rest", 10) == "Reply to: After a rest"
    finally:
        s.close()
    assert s._proc is None


def test_a_server_that_wont_start_says_why(tmp_path):
    s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path, mode="die"))
    make_ready(s)
    with pytest.raises(RuntimeError, match="out of memory"):
        s.reply("Hello", 10)
    s.close()


def test_without_the_model_there_is_no_reply(tmp_path):
    s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path))
    assert s.status()["state"] == "missing"
    with pytest.raises(RuntimeError, match="isn't downloaded"):
        s.reply("Hello", 10)


def test_release_stops_an_idle_server(tmp_path):
    s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path))
    make_ready(s)
    s.reply("Hello", 10)
    assert s.status()["running"]
    s.release()
    assert not s.status()["running"]
    s.close()


# ---- Downloading ----


class Files(BaseHTTPRequestHandler):
    """Serves byte ranges of DATA; HEAD answers too, as on Hugging Face after its redirect."""

    data = b""
    gets = 0
    fail_after: int | None = None  # bytes into the file at which one request breaks off

    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.data)))
        self.end_headers()

    def do_GET(self):
        type(self).gets += 1
        start, end = map(int, re.match(r"bytes=(\d+)-(\d+)", self.headers["Range"]).groups())
        part = self.data[start : end + 1]
        self.send_response(206)
        self.send_header("Content-Length", str(len(part)))
        self.send_header("Content-Range", f"bytes {start}-{end}/{len(self.data)}")
        self.end_headers()
        cut = type(self).fail_after
        if cut is not None and start <= cut <= end:
            type(self).fail_after = None
            self.wfile.write(part[: cut - start])
            self.wfile.flush()
            self.connection.close()
            return
        self.wfile.write(part)


@pytest.fixture
def files():
    Files.data = bytes(range(256)) * 4096 + b"tail"  # a bit over 1 MB
    Files.gets = 0
    Files.fail_after = None
    server = ThreadingHTTPServer(("127.0.0.1", 0), Files)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/model.gguf"
    server.shutdown()


def item(url: str, sha: str | None = None) -> Download:
    return Download(url, len(Files.data), sha or hashlib.sha256(Files.data).hexdigest(), "model.gguf")


def test_a_download_comes_in_parallel_pieces_and_is_checked(tmp_path, files, monkeypatch):
    monkeypatch.setattr(sm.time, "sleep", lambda s: None)
    got = []
    dest = tmp_path / "model.gguf"
    Files.fail_after = 300_000  # one piece breaks off and is fetched again
    fetch(item(files), dest, lambda: False, got.append, workers=4, chunk=128 << 10)
    assert dest.read_bytes() == Files.data
    assert sum(got) == len(Files.data)
    assert Files.gets == 10  # nine pieces, one twice
    assert not (tmp_path / "model.gguf.part").exists() and not (tmp_path / "model.gguf.chunks").exists()


def test_a_download_carries_on_where_it_stopped(tmp_path, files):
    dest = tmp_path / "model.gguf"
    stop = threading.Event()
    seen = []

    def count(n):
        seen.append(n)
        if sum(seen) > 400_000:
            stop.set()

    with pytest.raises(sm.Cancelled):
        fetch(item(files), dest, stop.is_set, count, workers=1, chunk=128 << 10)
    done_before = len((tmp_path / "model.gguf.chunks").read_text().split())
    assert done_before >= 3
    Files.gets = 0
    got = []
    fetch(item(files), dest, lambda: False, got.append, workers=2, chunk=128 << 10)
    assert dest.read_bytes() == Files.data
    assert Files.gets == 9 - done_before  # only what was missing
    assert got[0] == done_before * (128 << 10)  # counted as done from the start


def test_a_damaged_download_is_thrown_away(tmp_path, files):
    dest = tmp_path / "model.gguf"
    with pytest.raises(OSError, match="damaged"):
        fetch(item(files, sha="0" * 64), dest, lambda: False, lambda n: None, workers=2, chunk=128 << 10)
    assert not dest.exists() and not (tmp_path / "model.gguf.part").exists()


# ---- The phone's API ----


def test_ping_says_whether_the_desktop_can_summarize(env):
    r = env.remote.get("/api/v1/ping", headers=env.auth)
    assert r.json()["summaries"] is None
    make_ready(env.app.summaries)
    r = env.remote.get("/api/v1/ping", headers=env.auth)
    assert r.json()["summaries"] == {"id": "gemma-4-26b-a4b", "name": "Gemma 4 26B"}


def test_the_phone_gets_replies_to_its_prompts(env):
    r = env.remote.post("/api/v1/reply", json={"prompt": "Summarize: sleep", "maxTokens": 140}, headers=env.auth)
    assert r.status_code == 503
    assert "isn't set up" in r.json()["error"]
    make_ready(env.app.summaries)
    r = env.remote.post("/api/v1/reply", json={"prompt": "Summarize: sleep", "maxTokens": 140}, headers=env.auth)
    assert r.status_code == 200, r.text
    assert r.json() == {"text": "Reply to: Summarize: sleep", "model": "gemma-4-26b-a4b"}
    # Checked: the pairing code, and what's asked.
    assert env.remote.post("/api/v1/reply", json={"prompt": "x", "maxTokens": 10}).status_code == 401
    assert env.remote.post("/api/v1/reply", json={"prompt": "", "maxTokens": 10}, headers=env.auth).status_code == 400
    assert env.remote.post("/api/v1/reply", json={"prompt": "x", "maxTokens": 99999}, headers=env.auth).status_code == 400
    assert env.remote.post("/api/v1/reply", json={"prompt": "x" * 70_000}, headers=env.auth).status_code == 400


def test_settings_show_the_models_download(env):
    st = env.client.get("/ui/api/summaries").json()
    assert st["state"] == "missing" and st["model"] == "Gemma 4 26B"
    assert st["downloadBytes"] == sm.LLAMA.size + sm.MODEL.size
    make_ready(env.app.summaries)
    assert env.client.get("/ui/api/summaries").json()["state"] == "ready"
    st = env.client.delete("/ui/api/summaries", headers={"X-AudioCool": "1"}).json()
    assert st["state"] == "missing"
    assert not env.app.summaries.root.exists()
    # Only from this computer.
    assert env.remote.get("/ui/api/summaries").status_code == 403


def test_transcribing_frees_the_gpu_from_an_idle_summary_model(env):
    make_ready(env.app.summaries)
    env.app.summaries.reply("Hello", 10)
    assert env.app.summaries.status()["running"]
    env.sync_with_audio()
    assert env.client.post("/api/v1/sessions/a1b2c3d4e5f6/transcribe", headers=env.auth, json={}).status_code == 202
    env.wait_jobs()
    assert not env.app.summaries.status()["running"]


def test_a_server_left_from_before_is_stopped_first(tmp_path):
    s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path))
    make_ready(s)
    s.reply("Hello", 10)
    old = s._proc
    # As if the desktop app had been killed: the next one finds the server still running.
    s._proc = None
    again = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path))
    assert again.reply("Hello again", 10) == "Reply to: Hello again"
    assert old.wait(timeout=10) is not None
    again.close()


# ---- Starting the server, its end with the app's, and a cancel ----

DESKTOP = Path(__file__).resolve().parent.parent


def keeping(launcher, launched: list):
    """``launcher``, keeping each server it starts in ``launched``."""
    def launch(model: Path, port: int, logfile: Path) -> subprocess.Popen:
        launched.append(launcher(model, port, logfile))
        return launched[-1]

    return launch


@pytest.mark.skipif(sys.platform != "linux", reason="llama-server is started this way on Linux")
def test_starting_the_server_runs_no_python_in_a_copy_of_the_app(tmp_path):
    # When the app starts llama-server it has dozens of threads (the web server's, PyTorch's,
    # CUDA's). Python run in its forked copy, before that becomes llama-server, can wait for
    # ever on a lock one of them held at the moment of the fork, and the recap that wanted the
    # model with it. Here such a copy would run a hook that wants a lock this test holds.
    s = Summaries(tmp_path / "summaries")
    s.server_path.parent.mkdir(parents=True)
    s.server_path.write_text("#!/bin/sh\nexit 0\n")
    s.server_path.chmod(0o755)
    held, armed = threading.Lock(), threading.Event()

    def in_the_copy() -> None:
        if armed.is_set():
            held.acquire(timeout=20)

    os.register_at_fork(after_in_child=in_the_copy)
    started: list[subprocess.Popen] = []
    launching = threading.Thread(target=lambda: started.append(s._launch_llama(s.model_path, 4321, tmp_path / "log")), daemon=True)
    held.acquire()
    armed.set()
    try:
        launching.start()
        launching.join(5)
        assert started, "the app's copy never became llama-server"
    finally:
        armed.clear()
        held.release()
        launching.join(30)
        for proc in started:
            proc.wait(10)
        s.close()


@pytest.mark.skipif(sys.platform != "linux", reason="a process is ended with its parent on Linux")
def test_the_server_ends_with_the_app(tmp_path):
    # An app that started llama-server is killed outright: llama-server goes too, and with it
    # what it holds of the GPU.
    root = tmp_path / "summaries"
    s = Summaries(root)
    s.server_path.parent.mkdir(parents=True)
    # In place of llama-server: a Python that writes down who it is, what it was started with and
    # what ends it with its parent, then waits.
    s.server_path.write_text(f"#!{sys.executable} -I\n" + textwrap.dedent('''\
        import ctypes, json, os, sys, time
        ending = ctypes.c_int()
        ctypes.CDLL(None).prctl(2, ctypes.byref(ending))  # PR_GET_PDEATHSIG
        with open(os.path.join(os.path.dirname(sys.argv[0]), "seen.json"), "w") as f:
            json.dump({"pid": os.getpid(), "args": sys.argv[1:], "ending": ending.value}, f)
        time.sleep(60)
    '''))
    s.server_path.chmod(0o755)
    seen = s.server_path.parent / "seen.json"
    app = textwrap.dedent('''\
        import sys, time
        from pathlib import Path
        from audiocool_desktop.summaries import Summaries
        s = Summaries(Path(sys.argv[1]))
        print(s._launch(4321, Path(sys.argv[1]) / "llama-server.log").pid, flush=True)
        time.sleep(60)
    ''')
    running = subprocess.Popen([sys.executable, "-c", app, str(root)], stdout=subprocess.PIPE, text=True, cwd=DESKTOP,
                               env={**os.environ, "PYTHONPATH": str(DESKTOP)})
    pid = None
    try:
        pid = int(running.stdout.readline())
        deadline = time.monotonic() + 20
        while not seen.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        time.sleep(0.2)  # written whole
        said = json.loads(seen.read_text())
        # It is the process the app started, become llama-server, with its arguments as they were.
        assert said["pid"] == pid and said["args"][:2] == ["-m", str(s.model_path)] and said["ending"] == signal.SIGTERM
        running.kill()
        running.wait(10)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and _alive(pid):
            time.sleep(0.05)
        assert not _alive(pid)
    finally:
        if running.poll() is None:
            running.kill()
            running.wait(10)
        if pid is not None and _alive(pid):
            os.kill(pid, signal.SIGKILL)


def _alive(pid: int) -> bool:
    """Whether a process is there and not just waiting to be reaped."""
    try:
        status = Path(f"/proc/{pid}/status").read_text()
    except OSError:
        return False
    return "\nState:\tZ" not in status


def test_a_cancel_stops_the_server_while_it_loads(tmp_path):
    launched: list[subprocess.Popen] = []
    s = Summaries(tmp_path / "summaries", launcher=keeping(fake_launcher(tmp_path, mode="loading"), launched))
    make_ready(s)
    cancel = threading.Event()
    threading.Timer(0.5, cancel.set).start()
    began = time.monotonic()
    try:
        with pytest.raises(sm.Cancelled):
            s.start(fast=True, cancelled=cancel.is_set)
        # Not after the start's long wait: at once, and the server is stopped.
        assert time.monotonic() - began < 5
        assert launched[0].poll() is not None and not s.status()["running"]
    finally:
        s.close()


def test_a_cancel_ends_a_reply_at_once(tmp_path):
    launched: list[subprocess.Popen] = []
    s = Summaries(tmp_path / "summaries", launcher=keeping(fake_launcher(tmp_path, mode="stall"), launched))
    make_ready(s)
    try:
        s.start()
        cancel = threading.Event()
        threading.Timer(1.0, cancel.set).start()
        began = time.monotonic()
        with pytest.raises(sm.Cancelled):
            s.reply_json("Summarize the meeting.", 100, {"type": "object"}, cancelled=cancel.is_set)
        # The model would have taken a minute over it: the server is stopped instead.
        assert time.monotonic() - began < 8 and len(requests(tmp_path)) == 1
        assert launched[0].poll() is not None and not s.status()["running"]
        # The next request starts it again.
        s._launcher = keeping(fake_launcher(tmp_path), launched)
        assert s.reply("Hello", 10) == "Reply to: Hello" and len(launched) == 2
    finally:
        s.close()


def test_a_reply_that_could_be_cancelled_and_is_not_comes_as_ever(tmp_path):
    launched: list[subprocess.Popen] = []
    s = Summaries(tmp_path / "summaries", launcher=keeping(fake_launcher(tmp_path), launched))
    make_ready(s)
    (tmp_path / "replies.jsonl").write_text(json.dumps({"content": {"title": "Launch plans"}}) + "\n")
    try:
        assert s.reply_json("Name the meeting.", 50, {"type": "object"}, cancelled=lambda: False) == {"title": "Launch plans"}
        assert len(launched) == 1 and s.status()["running"]
    finally:
        s.close()
