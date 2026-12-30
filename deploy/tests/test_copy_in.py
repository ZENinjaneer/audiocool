"""The chart's copy-in script (helm/audiocool/files/copy-in.py): what it packs, what it refuses,
and that what it receives ends up in the person's space, copied in by the server's own
``python -m audiocool_desktop.spaces copy-in``. The library is made up here."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import tarfile
import threading
import time
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[1]
DESKTOP = DEPLOY.parent / "desktop"
ISSUER = "https://sso.example.com/realms/audiocool"
SUBJECT = "0f8fad5b-d9cb-469f-a165-70867728950e"

spec = importlib.util.spec_from_file_location("copy_in", DEPLOY / "helm" / "audiocool" / "files" / "copy-in.py")
copy_in = importlib.util.module_from_spec(spec)
spec.loader.exec_module(copy_in)


def single_user(tmp: Path) -> tuple[Path, Path]:
    """A single-user app's settings folder and library: two sessions, a folder that isn't one,
    a link, a voice library with a picture, and the codes that let a phone and an agent in."""
    home, library = tmp / "home", tmp / "library"
    (home / "people-pictures").mkdir(parents=True)
    (home / "config.json").write_text(json.dumps({"token": "PAIRING-CODE", "agentToken": "AGENT-TOKEN",
                                                  "library": "/somewhere/on/that/computer", "yourName": "Ada Example"}))
    (home / "people.json").write_text(json.dumps({"version": 1, "people": [{"id": "p1", "name": "Grace Example"}]}))
    (home / "people-pictures" / "p1.jpg").write_bytes(b"\xff\xd8not a real picture")
    (home / "people-clips").mkdir()
    (home / "people-clips" / "c1.m4a").write_bytes(b"not a real clip")
    for sid in ("s-one", "s-two"):
        folder = library / f"2026-01-01 {sid}"
        folder.mkdir(parents=True)
        (folder / "session.json").write_text(json.dumps({"id": sid, "title": f"Invented {sid}"}))
        (folder / "transcript.txt").write_text("made up\n")
    (library / "not-a-session").mkdir()
    (library / "not-a-session" / "notes.txt").write_text("x")
    (library / "2026-01-01 s-one" / "elsewhere").symlink_to("/etc/passwd")
    return home, library


def test_pack_leaves_out_the_codes_links_and_other_folders(tmp_path):
    home, library = single_user(tmp_path)
    out = tmp_path / "out" / "copy-in.tar"
    out.parent.mkdir()
    report = copy_in.pack(home, library, out)
    assert report["sessions"] == 2
    with tarfile.open(out) as tar:
        names = set(tar.getnames())
        settings = json.load(tar.extractfile("home/config.json"))
        assert not any(m.issym() or m.islnk() for m in tar.getmembers())
    assert settings == {"yourName": "Ada Example"}
    assert {"home/people.json", "home/people-pictures/p1.jpg", "home/people-clips/c1.m4a", "library/2026-01-01 s-one/session.json",
            "library/2026-01-01 s-two/transcript.txt"} <= names
    assert not any("not-a-session" in n or n.endswith("elsewhere") for n in names)
    assert all(n.split("/")[0] in ("home", "library") for n in names)
    digest, name = (out.parent / "copy-in.tar.sha256").read_text().split()
    assert name == "copy-in.tar" and digest == copy_in.sha256(out)


def bad_tar(path: Path, member: tarfile.TarInfo, data: bytes = b"") -> None:
    with tarfile.open(path, "w") as tar:
        tar.addfile(member, io.BytesIO(data) if member.isfile() else None)


@pytest.mark.parametrize("member", [
    ("evil", tarfile.REGTYPE, ""), ("library/x/../../../outside", tarfile.REGTYPE, ""),
    ("library/link", tarfile.SYMTYPE, "/etc/passwd"), ("home/hard", tarfile.LNKTYPE, "home/config.json"),
    ("library/fifo", tarfile.FIFOTYPE, ""),
])
def test_unpack_refuses_what_a_library_doesnt_hold(tmp_path, member):
    name, kind, target = member
    info = tarfile.TarInfo(name)
    info.type, info.linkname = kind, target
    bad_tar(tmp_path / "t.tar", info)
    with pytest.raises((ValueError, tarfile.TarError)):
        copy_in.unpack(tmp_path / "t.tar", tmp_path / "staging")
    assert not (tmp_path / "outside").exists()


def receive_in_thread(tmp_path: Path, **kw):
    incoming, staging = tmp_path / "incoming", tmp_path / "incoming" / "staging"
    incoming.mkdir(exist_ok=True)
    result: dict = {}
    args = dict(incoming=incoming, staging=staging, wait_s=60, issuer=ISSUER, subject=SUBJECT,
                home=tmp_path / "server-settings", library=tmp_path / "server-library")
    args.update(kw)
    thread = threading.Thread(target=lambda: result.setdefault("code", copy_in.receive(**args)), daemon=True)
    thread.start()
    return incoming, thread, result


def wait_until(what, seconds=30):
    until = time.time() + seconds
    while not what():
        assert time.time() < until, "timed out"
        time.sleep(0.1)


def test_receive_checks_waits_for_go_and_copies_into_the_space(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PYTHONPATH", str(DESKTOP))
    monkeypatch.setattr(copy_in, "POLL", 0.05)
    home, library = single_user(tmp_path)
    packed = tmp_path / "packed" / "copy-in.tar"
    packed.parent.mkdir()
    copy_in.pack(home, library, packed)
    incoming, thread, result = receive_in_thread(tmp_path)

    # A copy cut short is deleted, and the Job waits for another.
    (incoming / "copy-in.tar").write_bytes(packed.read_bytes()[:1000])
    (incoming / "copy-in.tar.sha256").write_text((packed.parent / "copy-in.tar.sha256").read_text())
    wait_until(lambda: not (incoming / "copy-in.tar.sha256").exists())
    assert not (incoming / "copy-in.tar").exists() and thread.is_alive()

    (incoming / "copy-in.tar").write_bytes(packed.read_bytes())
    (incoming / "copy-in.tar.sha256").write_text((packed.parent / "copy-in.tar.sha256").read_text())
    wait_until(lambda: (incoming / "staging" / "library").is_dir() and not (incoming / "copy-in.tar").exists())
    time.sleep(0.3)
    # Nothing goes into the server's folders until it is told that the server has stopped.
    assert thread.is_alive() and not (tmp_path / "server-library").exists()
    (incoming / "go").write_text("stopped\n")
    thread.join(60)
    assert result["code"] == 0
    assert not (incoming / "staging").exists() and not (incoming / "go").exists()

    sys.path.insert(0, str(DESKTOP))
    try:
        from audiocool_desktop import spaces
    finally:
        sys.path.remove(str(DESKTOP))
    key = spaces.space_key(ISSUER, SUBJECT)
    space_home, space_library = tmp_path / "server-settings" / spaces.SPACES / key, tmp_path / "server-library" / spaces.SPACES / key
    assert sorted(p.name for p in space_library.iterdir()) == ["2026-01-01 s-one", "2026-01-01 s-two"]
    assert not (space_library / "2026-01-01 s-one" / "elsewhere").exists()
    settings = json.loads((space_home / "config.json").read_text())
    assert "token" not in settings and "agentToken" not in settings
    assert (space_home / "people-pictures" / "p1.jpg").is_file()
    assert "Grace Example" in (space_home / "people.json").read_text()


def test_the_word_is_taken_as_touch_gives_it(tmp_path, monkeypatch):
    """docs/deploy/operations.md, copy-in.sh and the Job's own log line give the word that the
    server has stopped with ``touch /incoming/go``, which makes an empty file."""
    monkeypatch.setattr(copy_in, "POLL", 0.05)
    home, library = single_user(tmp_path)
    packed = tmp_path / "packed" / "copy-in.tar"
    packed.parent.mkdir()
    copy_in.pack(home, library, packed)
    incoming, thread, result = receive_in_thread(
        tmp_path, wait_s=10,
        spaces=["sh", "-c", f"case $1 in copy-in) touch '{tmp_path / 'ran'}';; *) echo null;; esac", "spaces"])
    (incoming / "copy-in.tar").write_bytes(packed.read_bytes())
    (incoming / "copy-in.tar.sha256").write_text((packed.parent / "copy-in.tar.sha256").read_text())
    wait_until(lambda: (incoming / "staging" / "library").is_dir() and not (incoming / "copy-in.tar").exists())
    (incoming / "go").touch()
    thread.join(5)
    assert result.get("code") == 0 and (tmp_path / "ran").exists()
    assert not (incoming / "go").exists()


def test_receive_gives_up_in_time_and_copies_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(copy_in, "POLL", 0.05)
    code = copy_in.main(["receive", "--incoming", str(tmp_path / "in"), "--staging", str(tmp_path / "in" / "s"),
                         "--wait", "0.3", "--issuer", ISSUER, "--subject", SUBJECT,
                         "--home", str(tmp_path / "h"), "--library", str(tmp_path / "l")])
    assert code == 2 and "in time" in capsys.readouterr().err
    assert not (tmp_path / "h").exists() and not (tmp_path / "l").exists()


def test_receive_without_go_copies_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(copy_in, "POLL", 0.05)
    home, library = single_user(tmp_path)
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    copy_in.pack(home, library, incoming / "copy-in.tar")
    with pytest.raises(TimeoutError):
        copy_in.receive(incoming, incoming / "staging", 1.0, ISSUER, SUBJECT, tmp_path / "h", tmp_path / "l",
                        spaces=["sh", "-c", f"case $1 in copy-in) touch '{tmp_path / 'ran'}';; *) echo null;; esac", "spaces"])
    assert not (tmp_path / "ran").exists() and not (tmp_path / "l").exists()
    assert not (incoming / "copy-in.tar").exists(), "the tar is deleted once unpacked"


def test_pack_refuses_what_isnt_a_single_user_app(tmp_path):
    with pytest.raises(ValueError, match="config.json"):
        copy_in.pack(tmp_path, tmp_path, tmp_path / "t.tar")
    assert copy_in.main(["pack", "--from-home", str(tmp_path), "--from-library", str(tmp_path),
                         "--out", str(tmp_path / "t.tar")]) == 2
    assert not os.path.exists(tmp_path / "t.tar")


def test_receive_refuses_a_space_copied_in_for_somebody_else_before_the_server_is_stopped(tmp_path, monkeypatch, capsys):
    """A space an earlier copy-in made for one username, that nobody has signed in to yet, is
    refused for another at once, as one signed in to is: before the operator stops the server."""
    monkeypatch.setenv("PYTHONPATH", str(DESKTOP))
    monkeypatch.setattr(copy_in, "POLL", 0.05)
    home, library = single_user(tmp_path)
    sys.path.insert(0, str(DESKTOP))
    try:
        from audiocool_desktop import spaces
    finally:
        sys.path.remove(str(DESKTOP))
    spaces.copy_in(ISSUER, SUBJECT, home, library, tmp_path / "server-settings", tmp_path / "server-library", username="ada")
    assert spaces.whose(ISSUER, SUBJECT, tmp_path / "server-settings")["copiedFor"] == "ada"
    packed = tmp_path / "packed" / "copy-in.tar"
    packed.parent.mkdir()
    copy_in.pack(home, library, packed)
    incoming, thread, result = receive_in_thread(tmp_path, username="grace")
    (incoming / "copy-in.tar").write_bytes(packed.read_bytes())
    (incoming / "copy-in.tar.sha256").write_text((packed.parent / "copy-in.tar.sha256").read_text())
    thread.join(60)
    assert result["code"] == 2 and not (incoming / "staging").exists()
    assert "the space of that subject is ada's, not grace's" in capsys.readouterr().err
