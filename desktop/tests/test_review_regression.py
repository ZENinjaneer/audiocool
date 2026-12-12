"""The regression review of stage 1c (single-user mode, and the correctness of what changed).

The tests of a finding are the behaviour it asked for, and failed on the tree as it was
reviewed; the others pin what was checked and found right. The people are test_spaces.py's
invented ones."""

from __future__ import annotations

import json
import shutil
import time

import pytest

from audiocool_desktop import spaces as spaces_module
from audiocool_desktop.config import Config
from audiocool_desktop.jobs import KEEP_FINISHED, JobQueue
from audiocool_desktop.spaces import DAY_MS, SPACES, copy_in, space_key
from conftest import Env, phone_session
from test_auth import ISSUER, settings, token
from test_spaces import ADA, SID, Server, server  # noqa: F401 (server is a fixture)

# ---------------------------------------------------------------------------------------------
# The copy-in tool


def single_user(tmp_path, glossary: str | None = None):
    """A single-user app's settings folder and library with one session in it (no audio needed:
    the tool copies folders)."""
    home, library = tmp_path / "old-home", tmp_path / "old-library"
    config = Config(home, library=library)
    if glossary:
        config.update(glossary=glossary, defaultModel="fake-fast")
    folder = library / f"2026-12-01_Standup_{SID}"
    folder.mkdir(parents=True)
    (folder / "session.json").write_text(json.dumps(phone_session(SID, title="Standup", recordings=[])))
    (folder / "notes.md").write_text("# Standup\n")
    return home, library, folder


def test_a_copy_in_run_again_after_an_interrupted_one_copies_the_session_it_was_in_the_middle_of(tmp_path):
    old_home, old_library, folder = single_user(tmp_path)
    home, library = tmp_path / "home", tmp_path / "library"
    key = space_key(ISSUER, ADA["sub"])
    # The first run was stopped (the pod killed, say) while it copied the session: its .part
    # folder already has the session.json (copytree copies it first; any order does here).
    part = library / SPACES / key / f".{folder.name}.0a1b2c3d.part"
    part.mkdir(parents=True)
    shutil.copy2(folder / "session.json", part / "session.json")
    report = copy_in(ISSUER, ADA["sub"], old_home, old_library, home, library)
    # Run again, it copies the session: the half-made copy is no session of the space's (the
    # library doesn't read dot-folders), so the session isn't the space's yet.
    assert report["sessions"] == 1, report
    assert (library / SPACES / key / folder.name / "notes.md").is_file()


def test_a_copy_in_onto_a_space_in_use_leaves_the_persons_own_settings_as_they_set_them(tmp_path):
    old_home, old_library, _ = single_user(tmp_path, glossary="Old project words")
    home, library = tmp_path / "home", tmp_path / "library"
    key = space_key(ISSUER, ADA["sub"])
    # Ada has signed in and set her own glossary and default model in her space since.
    space_home = home / SPACES / key
    space_home.mkdir(parents=True)
    (space_home / "space.json").write_text(json.dumps({"version": 1, "issuer": ISSUER, "subject": ADA["sub"], "username": "ada",
                                                       "createdAt": 1, "seenAt": 2, "browserAt": 2}))
    (space_home / "config.json").write_text(json.dumps({"token": "ABCDEFGHJKMNPQRS", "glossary": "Her own words", "defaultModel": "fake-best"}))
    report = copy_in(ISSUER, ADA["sub"], old_home, old_library, home, library)
    assert report["existed"] is True
    mine = json.loads((space_home / "config.json").read_text())
    # The tool says "only what it didn't have was copied in": her settings are hers still.
    assert (mine["glossary"], mine["defaultModel"]) == ("Her own words", "fake-best"), mine


def test_a_copy_in_run_twice_copies_nothing_twice(tmp_path):
    old_home, old_library, folder = single_user(tmp_path)
    home, library = tmp_path / "home", tmp_path / "library"
    first = copy_in(ISSUER, ADA["sub"], old_home, old_library, home, library)
    again = copy_in(ISSUER, ADA["sub"], old_home, old_library, home, library)
    assert (first["sessions"], again["sessions"], again["skipped"]) == (1, 0, [folder.name])
    assert [p.name for p in (library / SPACES / first["key"]).iterdir()] == [folder.name]


# ---------------------------------------------------------------------------------------------
# Decision 6: codes and tokens lapse


def test_a_person_who_never_signs_in_through_the_browser_has_their_code_lapse_all_the_same(server):  # noqa: F811
    """Decision 6: a code stops once its owner hasn't signed in through the browser for 30 days.
    Somebody who only ever uses a script's token (another client of the provider's, which the
    server takes: AUDIOCOOL_OIDC_CLIENTS) can fetch their pairing code with it; their space then
    has no browserAt, and Space.last_browser falls back to seenAt, which every request with the
    script's token moves on. So the code never lapses as long as the script runs once a month."""
    server.verifier.settings = settings(clients=("audiocool", "audiocool-cli"))
    script = {"Authorization": f"Bearer {token(**{**ADA, 'azp': 'audiocool-cli'})}"}
    code = server.client.get("/ui/api/pair", headers=script).json()["token"]
    space = server.space(ADA)
    assert "browserAt" not in space.profile
    # 31 days on, with no browser sign-in ever, the script asks something today.
    month_ago = int(time.time() * 1000) - 31 * DAY_MS
    space.profile.update(createdAt=month_ago, seenAt=month_ago)
    assert server.client.get("/ui/api/info", headers=script).status_code == 200
    assert server.phone(code, "GET", "/sessions").status_code == 401


def test_a_clock_set_back_after_a_refusal_doesnt_keep_the_code_stopped_after_a_good_browser_sign_in(server, monkeypatch):  # noqa: F811
    """A refusal is kept as refusedAt (the wall clock), and the code counts as stopped while
    refusedAt >= browserAt. If the clock is set back (an NTP step, a VM restored) after the
    refusal, the person's next good browser sign-in writes a browserAt before refusedAt, and their
    code stays stopped until the clock passes the refusal again."""
    clock = [int(time.time() * 1000)]
    monkeypatch.setattr(spaces_module, "now_ms", lambda: clock[0])
    code = server.code(ADA)
    then = int(time.time()) - 5
    assert server.ui({**ADA, "groups": ["/other-team"], "iat": then}, "GET", "/info").status_code == 403
    assert server.phone(code, "GET", "/sessions").status_code == 401
    clock[0] -= 3600_000  # the clock is set back an hour
    assert server.ui(ADA, "GET", "/info").status_code == 200  # back in the group, signed in through the browser
    assert server.phone(code, "GET", "/sessions").status_code == 200


def test_a_code_works_to_the_moment_the_page_says_it_lapses_and_not_after(server, monkeypatch):  # noqa: F811
    clock = [int(time.time() * 1000)]
    monkeypatch.setattr(spaces_module, "now_ms", lambda: clock[0])
    code = server.code(ADA)
    at = server.ui(ADA, "GET", "/settings").json()["signedIn"]["codesLapseAt"]
    clock[0] = at
    assert server.phone(code, "GET", "/sessions").status_code == 200  # exactly 30 days: still works
    clock[0] = at + 1
    assert server.phone(code, "GET", "/sessions").status_code == 401


# ---------------------------------------------------------------------------------------------
# Single-user mode: the queue as it was


def test_the_single_user_queue_prunes_as_it_did(tmp_path):
    """KEEP_FINISHED finished jobs in all, as before owners: the per-owner pruning is the same
    for the single-user app's jobs, which are all owner ""."""
    queue = JobQueue(tmp_path / "jobs.db", runner=lambda job, progress, cancelled: {})
    with queue._lock:
        for i in range(KEEP_FINISHED + 20):
            queue._db.execute("INSERT INTO jobs (id, session_id, recording_id, model, kind, owner, status, progress, created_at, finished_at) "
                              "VALUES (?,?,?,?,?,?, 'done', 1, ?, ?)", (f"j{i}", "s", "r", "m", "transcribe", "", i, i))
    queue.submit("s", "r2", "m")
    assert queue.active_count() == 1 and len(queue.all(limit=10_000)) == KEEP_FINISHED + 1
    assert not any(j["id"] in ("j0", "j19") for j in queue.all(limit=10_000)) and queue.get("j20") is not None


def test_a_single_user_recording_holds_every_job_and_the_pictures_as_it_did(tmp_path):
    env = Env(tmp_path)
    try:
        s = env.ui("POST", "/streams", json={"format": "pcm_s16le", "sampleRate": 48000, "channels": 1, "source": "Browser microphone"}).json()
        env.sync_with_audio()
        assert env.client.post(f"/api/v1/sessions/{SID}/transcribe", headers=env.auth).status_code == 202
        time.sleep(1.0)
        assert [j["status"] for j in env.ui("GET", "/jobs").json()["jobs"]] == ["queued"]
        called = []
        env.app._keep_due_pictures = lambda: called.append(1)
        time.sleep(0.6)
        assert called == []  # ``between`` waits too
        del env.app._keep_due_pictures
        env.ui("POST", f"/streams/{s['id']}/end")
        env.wait_jobs()
        assert {j["status"] for j in env.ui("GET", "/jobs").json()["jobs"]} == {"done"}
    finally:
        env.close()


def test_a_copy_in_onto_a_space_in_use_copies_the_settings_it_hasnt_got(tmp_path):
    old_home, old_library, _ = single_user(tmp_path, glossary="Old project words")
    Config(old_home, library=old_library).update(yourName="Ada")
    home, library = tmp_path / "home", tmp_path / "library"
    key = space_key(ISSUER, ADA["sub"])
    space_home = home / SPACES / key
    space_home.mkdir(parents=True)
    (space_home / "config.json").write_text(json.dumps({"token": "ABCDEFGHJKMNPQRS", "glossary": "Her own words"}))
    report = copy_in(ISSUER, ADA["sub"], old_home, old_library, home, library)
    mine = json.loads((space_home / "config.json").read_text())
    assert (mine["glossary"], mine["defaultModel"], mine["yourName"]) == ("Her own words", "fake-fast", "Ada")
    assert "glossary" in report["kept"] and "defaultModel" in report["settings"]


def test_a_copy_in_leaves_alone_a_hidden_folder_that_isnt_its_own(tmp_path):
    old_home, old_library, folder = single_user(tmp_path)
    home, library = tmp_path / "home", tmp_path / "library"
    key = space_key(ISSUER, ADA["sub"])
    other = library / SPACES / key / ".kept-by-somebody"
    other.mkdir(parents=True)
    copy_in(ISSUER, ADA["sub"], old_home, old_library, home, library)
    assert other.is_dir() and (library / SPACES / key / folder.name / "notes.md").is_file()


# ---------------------------------------------------------------------------------------------
# Streams picked up at a restart


def test_a_stream_picked_up_has_its_library_and_queue_from_the_moment_it_is_listed(env, monkeypatch):
    """The thread that looks after the streams may be running while one is picked up (another
    space's were picked up first), and may end it as idle at once: through its library and
    queue, which it has to have by then."""
    from audiocool_desktop import streams
    from test_streams import kill, pcm, send, start

    listed = []

    class Watched(dict):
        def __setitem__(self, key, stream):
            listed.append((stream.library is not None, stream.queue is not None))
            super().__setitem__(key, stream)

    plain = streams.StreamManager.__init__

    def watched(self, *args, **kwargs):
        plain(self, *args, **kwargs)
        self._streams = Watched()

    s = start(env, channels=1)
    send(env, s, pcm(1.0))
    kill(env, reopen=False)
    monkeypatch.setattr(streams.StreamManager, "__init__", watched)
    env.open()
    assert listed == [(True, True)]
    assert [x["id"] for x in env.client.get("/api/v1/streams", headers=env.auth).json()["streams"]] == [s["id"]]
