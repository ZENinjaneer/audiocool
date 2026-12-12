"""Tests from the review of the stage-1d fix round (the chart, the proxy, the kind harness).
Each is the behaviour a finding asked for, and failed on the tree as reviewed."""

from __future__ import annotations

import importlib.util
import os
import stat
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHART = ROOT / "deploy" / "helm" / "audiocool"


def _copy_in():
    spec = importlib.util.spec_from_file_location("copy_in_tool", CHART / "files" / "copy-in.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _library(tmp_path: Path) -> tuple[Path, Path]:
    home, library = tmp_path / "home", tmp_path / "library"
    (library / "s1").mkdir(parents=True)
    home.mkdir()
    (home / "config.json").write_text('{"yourName": "A"}')
    (library / "s1" / "session.json").write_text("{}")
    (library / "s1" / "notes.md").write_text("what was said")
    for p in (home, library, library / "s1"):
        p.chmod(0o700)
    return home, library


# D5's fix packs under umask 077 and chmods the tar at the end, but the tar is written into
# "<out>.part" opened with tarfile.open(..., "w"), which keeps the mode of a file already there:
# one left by an earlier pack (before the fix, or cut short) or made by somebody else in a shared
# folder. The whole library is then written into a file everybody can read, and stays so if the
# pack fails before its last chmod.
def test_d5_the_library_is_never_written_into_a_file_others_can_read(tmp_path, monkeypatch):
    tool = _copy_in()
    home, library = _library(tmp_path)
    out = tmp_path / "copy-in.tar"
    stale = out.with_name(out.name + ".part")
    stale.write_bytes(b"")
    stale.chmod(0o644)
    seen = {}
    real = tool._pack_into

    def watched(part, *args):
        written = real(part, *args)
        seen["mode"] = stat.S_IMODE(Path(part).stat().st_mode)
        return written

    monkeypatch.setattr(tool, "_pack_into", watched)
    old = os.umask(0o022)
    try:
        tool.pack(home, library, out)
    finally:
        os.umask(old)
    assert seen["mode"] & 0o077 == 0, f"the library was written into a file of mode {seen['mode']:o}"


# The second review of stage 1e (C2): D5's fix made the tar a new file, but the .sha256 beside
# it was written, and chmod-ed, through a link left in a folder others can write to, so the file
# the link pointed at (the operator's own) was written over and made 0600.
def test_the_sha256_beside_the_tar_isnt_written_through_a_link(tmp_path):
    tool = _copy_in()
    home, library = _library(tmp_path)
    shared = tmp_path / "shared"
    shared.mkdir()
    victim = tmp_path / "victim.txt"
    victim.write_text("the operator's own file\n")
    victim.chmod(0o644)
    (shared / "copy-in.tar.sha256").symlink_to(victim)
    (shared / "copy-in.tar").symlink_to(tmp_path / "victim-tar")
    old = os.umask(0o022)
    try:
        tool.pack(home, library, shared / "copy-in.tar")
    finally:
        os.umask(old)
    assert victim.read_text() == "the operator's own file\n" and stat.S_IMODE(victim.stat().st_mode) == 0o644
    assert not (tmp_path / "victim-tar").exists()
    for each in ("copy-in.tar", "copy-in.tar.sha256"):
        made = shared / each
        assert not made.is_symlink() and stat.S_IMODE(made.stat().st_mode) == 0o600, each
    assert (shared / "copy-in.tar.sha256").read_text() == f"{tool.sha256(shared / 'copy-in.tar')}  copy-in.tar\n"
