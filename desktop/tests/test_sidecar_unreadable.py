"""A sidecar that can't be read is not an empty one, and must never be written over.

Taken for empty, it was cached that way, and the next write of the session replaced the file:
the desktop's transcripts, corrections and title edit were gone. Now a read that fails with an
I/O error (a library on a network or synced folder) leaves the session out until the file can
be read again, and a file whose content is damaged is set aside under a name that keeps it
before a new one is started.
"""

from __future__ import annotations

import copy
import json

import pytest

from conftest import phone_session
from audiocool_desktop import library
from audiocool_desktop import sessionfmt as fmt
from audiocool_desktop.library import Library, SIDECAR

SEGMENTS = [{"s": 0, "e": 900, "t": "Made on the desktop."}]


def owned_session(env):
    """A session with a desktop transcript and a title edit in its sidecar; with its folder."""
    session = phone_session()
    assert env.put_session(session).status_code == 200
    lib = env.app.library
    lib.set_transcript(session["id"], "r1", SEGMENTS, "desktop-model", "Desktop model")
    lib.rename(session["id"], "Renamed on the desktop")
    return session, lib.require(session["id"]).folder


def skipped_by_the_library(folder):
    """Makes ``folder``'s session.json valid JSON that is no valid session, so loading skips it."""
    on_disk = json.loads((folder / "session.json").read_text())
    on_disk["recordings"][0]["file"] = "not-a-recording.txt"
    (folder / "session.json").write_text(json.dumps(on_disk))


def unreadable_sidecars(monkeypatch) -> list:
    """Makes reading any sidecar fail, as on a network folder that has dropped out. Clearing the
    returned list brings them back."""
    down = [True]
    real = library._read_json

    def read(path):
        if down and path.name == SIDECAR:
            raise PermissionError(13, "Permission denied", str(path))
        return real(path)

    monkeypatch.setattr(library, "_read_json", read)
    return down


def set_aside(folder) -> list[bytes]:
    """The content of every sidecar that was moved out of the way in ``folder``."""
    return sorted(p.read_bytes() for p in folder.iterdir() if p.name.startswith(SIDECAR) and p.name != SIDECAR)


def upload(lib, session, env):
    lib.put_session(fmt.validate_session(copy.deepcopy(session)), {})


def restore_backup(lib, session, env):
    backup = env.tmp / "backup" / fmt.folder_name(session)
    backup.mkdir(parents=True, exist_ok=True)
    (backup / "session.json").write_text(json.dumps(session))
    assert lib.import_folder(backup) == "added"


def test_a_sidecar_that_failed_to_read_once_survives_the_next_write(env, monkeypatch):
    session, folder = owned_session(env)
    down = unreadable_sidecars(monkeypatch)
    lib = Library(env.app.library.root)  # e.g. the server starting while the folder can't be read
    down.clear()
    lib.refresh(force=True)

    upload(lib, session, env)  # the phone's next sync
    entry = lib.require(session["id"])
    assert entry.transcript_models() == {"r1": "desktop-model"}
    assert entry.session["title"] == "Renamed on the desktop"
    on_disk = json.loads((folder / SIDECAR).read_text())
    assert on_disk["transcripts"]["r1"]["segments"] == SEGMENTS
    assert on_disk["title"]["value"] == "Renamed on the desktop"


def test_while_its_sidecar_cant_be_read_a_session_is_left_out_and_nothing_is_written(env, monkeypatch):
    session, folder = owned_session(env)
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    unreadable_sidecars(monkeypatch)

    lib = Library(env.app.library.root)
    assert lib.get(session["id"]) is None and lib.entries() == []
    for write in (upload, restore_backup):
        with pytest.raises(OSError):
            write(lib, session, env)
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


def test_a_damaged_sidecar_is_set_aside_before_a_new_one_is_started(env):
    session, folder = owned_session(env)
    cut_short = (folder / SIDECAR).read_bytes()[:-40]  # as an interrupted copy leaves it
    (folder / SIDECAR).write_bytes(cut_short)

    lib = Library(env.app.library.root)
    assert lib.require(session["id"]).transcript_models() == {}  # the session is still there
    assert set_aside(folder) == [cut_short]
    upload(lib, session, env)
    assert json.loads((folder / SIDECAR).read_text())["transcripts"] == {}
    assert set_aside(folder) == [cut_short]

    # The next damaged one (JSON, but no sidecar) doesn't take the first one's place.
    (folder / SIDECAR).write_text("[]")
    assert Library(lib.root).require(session["id"]).transcript_models() == {}
    assert set_aside(folder) == sorted([cut_short, b"[]"])


def test_an_import_leaves_a_damaged_sidecar_in_the_folder_it_reads_from(env):
    session = phone_session("eeeeeeeeeeee")
    backup = env.tmp / "backup" / fmt.folder_name(session)
    backup.mkdir(parents=True)
    (backup / "session.json").write_text(json.dumps(session))
    (backup / SIDECAR).write_text('{"transcripts": {"r1"')
    assert env.app.library.import_folder(backup) == "added"
    assert env.app.library.require(session["id"]).transcript_models() == {}
    assert sorted(p.name for p in backup.iterdir()) == [SIDECAR, "session.json"]


@pytest.mark.parametrize("write", [upload, restore_backup])
def test_a_write_into_a_skipped_folder_never_replaces_a_sidecar_it_couldnt_read(env, monkeypatch, write):
    session, folder = owned_session(env)
    skipped_by_the_library(folder)
    before = (folder / SIDECAR).read_bytes()
    lib = Library(env.app.library.root)
    assert lib.get(session["id"]) is None  # skipped as unreadable

    # An I/O error: the write is refused and can be tried again.
    down = unreadable_sidecars(monkeypatch)
    with pytest.raises(OSError):
        write(lib, session, env)
    assert (folder / SIDECAR).read_bytes() == before and set_aside(folder) == []
    assert not list(folder.glob(".*"))  # nothing half-written left behind
    down.clear()

    # Damaged content: the write goes ahead, with the damaged file kept beside the new one.
    (folder / SIDECAR).write_bytes(before[:-40])
    write(lib, session, env)
    assert lib.require(session["id"]).folder == folder
    assert set_aside(folder) == [before[:-40]]
    assert json.loads((folder / SIDECAR).read_text())["transcripts"] == {}
