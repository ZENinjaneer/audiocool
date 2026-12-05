"""Sessions an older desktop wrote must stay readable, and what the desktop owns must survive.

Desktop 1.1.0's line editor changed a line's text and kept its word offsets, so libraries hold
lines whose ``w`` no longer matches their words. New input like that is still rejected (see
test_timing_roundtrip.py); data already on disk is repaired by dropping only that timing.
"""

from __future__ import annotations

import copy
import json

import pytest

from conftest import phone_session
from audiocool_desktop import sessionfmt as fmt
from audiocool_desktop.library import Library, SIDECAR


def legacy_segments():
    return [
        # "Hello world." edited to three words by the old editor, with its two offsets kept.
        {"s": 1000, "e": 2000, "t": "Hello big world.", "w": [0, 500], "we": [400, 1000]},
        {"s": 3000, "e": 4200, "t": "Another sentence.", "w": [100, 600], "we": [500, 1100]},
    ]


def repaired_segments():
    return [
        {"s": 1000, "e": 2000, "t": "Hello big world."},
        {"s": 3000, "e": 4200, "t": "Another sentence.", "w": [100, 600], "we": [500, 1100]},
    ]


def test_repair_drops_only_the_timing_that_no_longer_fits():
    with pytest.raises(fmt.BadInput):
        fmt.validate_transcript(legacy_segments())
    assert fmt.validate_transcript(legacy_segments(), repair_timing=True) == repaired_segments()


def test_session_with_legacy_word_offsets_on_disk_stays_in_the_library(env):
    session = phone_session()
    assert env.put_session(session).status_code == 200
    folder = env.app.library.require(session["id"]).folder
    on_disk = json.loads((folder / "session.json").read_text())
    on_disk["recordings"][0]["transcript"] = legacy_segments()
    (folder / "session.json").write_text(json.dumps(on_disk))

    entry = Library(env.app.library.root).require(session["id"])  # NotFound: the session vanished
    assert entry.recording("r1")["transcript"] == repaired_segments()


def test_desktop_transcript_with_one_legacy_line_is_kept(env):
    session = phone_session()
    assert env.put_session(session).status_code == 200
    lib = env.app.library
    lib.set_transcript(session["id"], "r1", repaired_segments(), "desktop-model", "Desktop model")
    folder = lib.require(session["id"]).folder
    sidecar = json.loads((folder / SIDECAR).read_text())
    sidecar["transcripts"]["r1"]["segments"] = legacy_segments()
    (folder / SIDECAR).write_text(json.dumps(sidecar))

    entry = Library(lib.root).require(session["id"])
    assert entry.desktop_transcript("r1")["model"] == "desktop-model"
    assert entry.recording("r1")["transcript"] == repaired_segments()


def test_upload_into_a_folder_the_library_skipped_keeps_what_the_desktop_owns(env):
    session = phone_session()
    assert env.put_session(session).status_code == 200
    lib = env.app.library
    lib.set_transcript(session["id"], "r1", repaired_segments(), "desktop-model", "Desktop model")
    folder = lib.require(session["id"]).folder
    # Valid JSON that is no longer a valid session, as a stricter validator makes of old data.
    on_disk = json.loads((folder / "session.json").read_text())
    on_disk["recordings"][0]["file"] = "not-a-recording.txt"
    (folder / "session.json").write_text(json.dumps(on_disk))

    fresh = Library(lib.root)
    assert fresh.get(session["id"]) is None  # skipped as unreadable
    fresh.put_session(fmt.validate_session(copy.deepcopy(session)), {})  # the phone sends it again
    entry = fresh.require(session["id"])
    assert entry.folder == folder
    assert entry.desktop_transcript("r1")["model"] == "desktop-model"
    assert json.loads((folder / SIDECAR).read_text())["transcripts"]["r1"]["model"] == "desktop-model"
