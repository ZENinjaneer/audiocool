"""The speech of the voice library's prints and samples, kept with them to be listened to
(people.CLIPS): kept as a voice is remembered, exactly what its print is made of, in the band it
was heard in; cut later from its meeting for one kept before there were clips; deleted with what
it is of, and where no record names it; played, and swapped for the person's voice in another
meeting, from Settings › Voices. Nothing of it goes into the library of sessions, to the phone or
to an agent, nor from one person's space to another's on a server people sign in to. The
voiceprint model is a stand-in (standins.py): a voice is a tone."""

from __future__ import annotations

import json
import stat
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from audiocool_desktop import people
from audiocool_desktop.jobs import VOICES
from audiocool_desktop.people import NotKnown, People
from conftest import Env
from standins import FakeEmbedder
from test_audio import dominant_hz
from test_mcp import tool
from test_spaces import ADA as ADA_SIGNS_IN, BOB, Server, same, server  # noqa: F401 (server is a fixture)
from test_spaces import recording as recorded_by
from test_voice_profiles import heard, recording, vector

ADA, GRACE, ALAN = "Ada Lovelace", "Grace Hopper", "Alan Turing"
LOW, HIGH, OTHER = 300.0, 600.0, 1100.0  # the pitch of Ada's voice, of Grace's, and of Alan's


def clips(home) -> set[str]:
    """The files of the voice library's clips beside its people.json in ``home``."""
    folder = home / people.CLIPS
    return {p.name for p in folder.iterdir()} if folder.is_dir() else set()


def record(lib: People, person: str) -> dict:
    """A person's record as people.json has it."""
    return next(p for p in json.loads(lib.path.read_text())["people"] if p["id"] == person)


def decoded(env, data: bytes) -> np.ndarray:
    """A clip as 16 kHz mono, as the voiceprint model hears sound."""
    from audiocool_desktop import audio

    path = env.tmp / "clip.m4a"
    path.write_bytes(data)
    return audio.decode(path)


def without_clips(home) -> None:
    """people.json as a version from before clips writes it: without them (what it doesn't know
    of a print it doesn't keep), its clips left in their folder."""
    path = home / "people.json"
    kept = json.loads(path.read_text())
    for p in kept["people"]:
        for x in p.get("prints", []) + p.get("samples", []):
            x.pop("clip", None)
            for part in x.get("parts", []):
                part.pop("clip", None)
    path.write_text(json.dumps(kept))


def the(person: dict, sid: str) -> dict:
    """A person's print or sample of a session, as /ui/api/people shows it."""
    return next(x for x in person["prints"] + person.get("samples", []) if x["session"] == sid)


# ---------------------------------------------------------------------------------------------
# The library itself


def test_a_clip_keeps_what_its_voices_band_is_told_by(tmp_path):
    """At the clips' bit rate (audio.CLIP_BITRATE), what the band is measured on comes through
    AAC as it went in: sound across the band (white noise), a telephone's (a tone alone, nothing
    above 4 kHz) and a meeting's (a tone with one at 5 kHz)."""
    from audiocool_desktop import audio

    t = np.arange(people.RATE * 20) / people.RATE
    for made in ((0.1 * np.random.default_rng(1).standard_normal(len(t))).astype(np.float32), (0.3 * np.sin(2 * np.pi * 300 * t)).astype(np.float32),
                 (0.3 * np.sin(2 * np.pi * 300 * t) + 0.03 * np.sin(2 * np.pi * 5000 * t)).astype(np.float32)):
        path = tmp_path / "clip.m4a"
        path.write_bytes(audio.m4a_bytes(made))
        heard = audio.decode(path)
        assert abs(len(heard) - len(made)) <= people.RATE // 100 and len(path.read_bytes()) < 6_500 * 20  # (about 6 kB a second)
        assert people.heard_in(heard)["band"] == people.heard_in(made)["band"]
        if people.band_db(made) > -60:
            assert people.band_db(heard) == pytest.approx(people.band_db(made), abs=0.3)
        else:
            assert people.band_db(heard) < people.NARROW_DB - 40


def test_a_voices_speech_is_kept_with_its_print_or_sample_and_goes_with_it(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    ada = lib.remember(ADA, vector(1, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, clip=(b"Ada in s1", 60.0))
    (kept,) = record(lib, ada["id"])["prints"]
    assert people.CLIP_NAME.fullmatch(kept["clip"]["file"]) and isinstance(kept["clip"]["at"], int)
    assert {k: kept["clip"][k] for k in ("seconds", "made")} == {"seconds": 60.0, "made": "remembered"}
    path = tmp_path / people.CLIPS / kept["clip"]["file"]
    assert path.read_bytes() == b"Ada in s1"
    # It is the speech of the person it identifies: the owner's eyes only, as people.json is.
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    # Shown by what there is of it to play, not by its record.
    (shown,) = lib.all()[0]["prints"]
    assert "clip" not in shown and shown["clips"] == [{"part": 0, "file": kept["clip"]["file"], "seconds": 60.0, "made": "remembered", "at": kept["clip"]["at"]}]
    assert lib.clip_file(ada["id"], kept["id"]) == path and lib.clip_file(ada["id"], kept["id"], 1) is None
    with pytest.raises(NotKnown):
        lib.clip_file(ada["id"], "e000000000000")
    # A sample keeps its own.
    lib.remember(ADA, vector(1, 0.1), 10.0, embedder, session="s2", recording="r1", voice=1000, clip=(b"Ada in s2", 10.0))
    (sample,) = record(lib, ada["id"])["samples"]
    assert (tmp_path / people.CLIPS / sample["clip"]["file"]).read_bytes() == b"Ada in s2" and sample["clip"]["seconds"] == 10.0
    # The same voice remembered again makes its print again, and its speech: the clip it had goes.
    lib.remember(ADA, vector(1, 0), 50.0, embedder, session="s1", recording="r1", voice=1000, clip=(b"Ada in s1 again", 50.0))
    (again,) = record(lib, ada["id"])["prints"]
    assert again["clip"]["seconds"] == 50.0 and kept["clip"]["file"] not in clips(tmp_path) and len(clips(tmp_path)) == 2
    # Another voice of the recording joins the print as a part, with its own speech; each part
    # keeps its own, and one remembered again keeps the other's.
    lib.remember(ADA, vector(1, 0.05), 40.0, embedder, session="s1", recording="r1", voice=1001, clip=(b"Ada as 1001", 40.0))
    lib.remember(ADA, vector(1, 0), 45.0, embedder, session="s1", recording="r1", voice=1000, clip=(b"Ada in s1 once more", 45.0))
    (both,) = record(lib, ada["id"])["prints"]
    assert "clip" not in both and {p["voices"][0]: (tmp_path / people.CLIPS / p["clip"]["file"]).read_bytes() for p in both["parts"]} == {
        1000: b"Ada in s1 once more", 1001: b"Ada as 1001"}
    assert [(c["part"], c["seconds"]) for c in lib.all()[0]["prints"][0]["clips"]] == [(0, 40.0), (1, 45.0)]
    assert lib.clip_file(ada["id"], both["id"], 1).read_bytes() == b"Ada in s1 once more" and len(clips(tmp_path)) == 3
    # Deleting a print deletes its speech, every part's.
    lib.delete_print(ada["id"], both["id"])
    assert clips(tmp_path) == {sample["clip"]["file"]}
    # Forgetting a way she sounds deletes the speech of its prints and samples, and of no other.
    lib.remember(ADA, vector(1, 0), 40.0, embedder, session="s3", recording="r1", voice=1000, heard=heard("narrow", -55.0), clip=(b"Ada on the phone", 40.0))
    phone = the(lib.get(ada["id"]), "s3")["clip"]["file"]
    assert phone in clips(tmp_path)
    narrow = next(f for f in lib.profiles(embedder)[ada["id"]] if f["band"] == "narrow")
    lib.forget_profile(ada["id"], narrow["id"])
    assert clips(tmp_path) == {sample["clip"]["file"]}
    # Deleting a person deletes all of theirs, and nobody else's.
    grace = lib.remember(GRACE, vector(0, 1), 60.0, embedder, session="s1", recording="r1", voice=1002, clip=(b"Grace", 60.0))
    lib.delete(ada["id"])
    assert clips(tmp_path) == {record(lib, grace["id"])["prints"][0]["clip"]["file"]}


def test_a_clip_no_record_names_is_deleted_as_the_library_is_read_and_one_kept_before_is_cut_again(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    ada = lib.remember(ADA, vector(1, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, clip=(b"Ada", 60.0))
    (kept,) = record(lib, ada["id"])["prints"]
    folder = tmp_path / people.CLIPS
    (folder / "c0123456789ab-01234567.m4a").write_bytes(b"nobody's")  # (its record was set aside, damaged, say)
    (folder / ".c0123456789ab-89abcdef.m4a.part").write_bytes(b"half")  # (a write cut short)
    (folder / "notes.txt").write_text("not the voice library's")
    assert People(tmp_path / "people.json").all()[0]["prints"][0]["clips"][0]["file"] == kept["clip"]["file"]
    assert clips(tmp_path) == {kept["clip"]["file"], "notes.txt"}
    # A version from before clips writes people.json without them: the clip it leaves is deleted
    # as the file is read next, and the print is one to cut its speech for again.
    without_clips(tmp_path)
    older = People(tmp_path / "people.json")
    assert older.uncut() == [{"person": ada["id"], "entry": kept["id"], "voices": [1000], "seconds": 60.0, "session": "s1", "recording": "r1"}]
    assert clips(tmp_path) == {"notes.txt"} and older.all()[0]["prints"][0]["clips"] == []
    # Cut later, it is kept as the print's ("later"). Not twice, nor for a voice or a person it isn't of.
    assert older.keep_clip(ada["id"], kept["id"], [1000], b"Ada, later", 59.5)
    assert not older.keep_clip(ada["id"], kept["id"], [1000], b"Ada, later again", 59.5)
    assert not older.keep_clip(ada["id"], kept["id"], [1001], b"another voice", 10.0)
    assert not older.keep_clip("p000000000000", kept["id"], [1000], b"nobody", 10.0)
    (shown,) = older.all()[0]["prints"][0]["clips"]
    assert (shown["made"], shown["seconds"]) == ("later", 59.5) and "transcriptChanged" not in shown and older.uncut() == []
    assert older.clip_file(ada["id"], kept["id"]).read_bytes() == b"Ada, later" and len(clips(tmp_path)) == 2
    # One cut from a transcript that has changed since says so.
    without_clips(tmp_path)
    changed = People(tmp_path / "people.json")
    assert changed.keep_clip(ada["id"], kept["id"], [1000], b"Ada, from another transcript", 41.0, transcript_changed=True)
    assert changed.all()[0]["prints"][0]["clips"][0]["transcriptChanged"] is True
    assert record(changed, ada["id"])["prints"][0]["clip"]["transcriptChanged"] is True


def test_no_clip_is_left_where_its_print_could_not_be_kept(tmp_path, monkeypatch):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    ada = lib.remember(ADA, vector(1, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, clip=(b"Ada", 60.0))
    before = clips(tmp_path)

    def full(*_):
        raise OSError("No space left on device")

    monkeypatch.setattr(lib, "_save", full)
    with pytest.raises(OSError):
        lib.remember(ADA, vector(1, 0), 50.0, embedder, session="s1", recording="r1", voice=1000, clip=(b"Ada again", 50.0))
    with pytest.raises(OSError):
        lib.remember(GRACE, vector(0, 1), 50.0, embedder, session="s1", recording="r1", voice=1001, clip=(b"Grace", 50.0))
    without = lib.get(ada["id"])["prints"][0]["id"]
    monkeypatch.undo()
    # What was kept is as it was, with its clip; the new ones' are gone.
    assert clips(tmp_path) == before and lib.names() == [ADA] and lib.all()[0]["prints"][0]["clips"][0]["seconds"] == 60.0
    # Nor is a clip cut later left where it couldn't be kept.
    without_clips(tmp_path)
    older = People(tmp_path / "people.json")
    monkeypatch.setattr(older, "_save", full)
    with pytest.raises(OSError):
        older.keep_clip(ada["id"], without, [1000], b"Ada, later", 60.0)
    monkeypatch.undo()
    assert clips(tmp_path) == set() and older.uncut()[0]["entry"] == without


def test_a_voice_whose_speech_cant_be_written_is_remembered_without_it(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    lib.remember(ADA, vector(1, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, clip=(b"Ada", 60.0))
    folder = tmp_path / people.CLIPS
    folder.chmod(0o500)  # (a folder the server can't write in, as a full disk would be)
    try:
        grace = lib.remember(GRACE, vector(0, 1), 60.0, embedder, session="s2", recording="r1", voice=1000, clip=(b"Grace", 60.0))
    finally:
        folder.chmod(0o700)
    assert lib.names() == [ADA, GRACE] and "clip" not in record(lib, grace["id"])["prints"][0]
    assert [x["person"] for x in lib.uncut()] == [grace["id"]] and len(clips(tmp_path)) == 1  # (to be cut later from its meeting)


def test_the_speech_stays_while_a_people_json_that_couldnt_be_read_is_set_aside(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    ada = lib.remember(ADA, vector(1, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, clip=(b"Ada", 60.0))
    (kept,) = record(lib, ada["id"])["prints"]
    good = lib.path.read_text()
    lib.path.write_text("{ damaged")
    # Read, it is set aside and a new one started; the speech it names stays.
    assert People(tmp_path / "people.json").names() == [] and clips(tmp_path) == {kept["clip"]["file"]}
    (aside,) = tmp_path.glob("people.json.bad-*")
    # So it does as the new one is read again, while the one set aside is there.
    People(tmp_path / "people.json").remember(GRACE, vector(0, 1), 60.0, embedder, session="s2", recording="r1", voice=1000, clip=(b"Grace", 60.0))
    assert People(tmp_path / "people.json").names() == [GRACE] and kept["clip"]["file"] in clips(tmp_path) and len(clips(tmp_path)) == 2
    # Mended by hand and put back, it has its speech still (and the new one's goes, as nothing names it).
    aside.write_text(good)
    aside.replace(tmp_path / "people.json")
    again = People(tmp_path / "people.json")
    assert again.names() == [ADA] and again.clip_file(ada["id"], kept["id"]).read_bytes() == b"Ada" and len(clips(tmp_path)) == 1


# ---------------------------------------------------------------------------------------------
# Through the app


def test_remembering_a_voice_keeps_the_speech_its_print_is_made_of_in_the_band_it_was_heard_in(env):
    standup = recording(env, "a1b2c3d4e5f6", [(45, LOW), (20, HIGH)], wide=True)
    call = recording(env, "b1b2c3d4e5f6", [(40, HIGH), (12, OTHER)], wide=False, title="Call")
    assert env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{standup[LOW]}", json={"name": ADA, "remember": True}).status_code == 200
    assert env.ui("PUT", f"/sessions/b1b2c3d4e5f6/voices/{call[HIGH]}", json={"name": GRACE, "remember": True}).status_code == 200
    env.wait_jobs()
    ada, grace = env.ui("GET", "/people").json()["people"]
    for person, sid, seconds, pitch, band in ((ada, "a1b2c3d4e5f6", 45.0, LOW, "wide"), (grace, "b1b2c3d4e5f6", 40.0, HIGH, "narrow")):
        kept = the(person, sid)
        (clip,) = kept["clips"]
        assert (clip["seconds"], clip["made"], kept["meeting"], kept["heard"]["band"]) == (seconds, "remembered", True, band) and "clipTrouble" not in kept
        assert clip["url"].startswith(f"/ui/api/people/{person['id']}/prints/{kept['id']}/clip?v=")
        r = env.client.get(clip["url"])
        assert r.status_code == 200 and r.headers["content-type"] == "audio/mp4" and r.headers["cache-control"] == "private, no-store"
        # Its voice's speech, as long as the print says, and of the band its print was heard in.
        sound = decoded(env, r.content)
        assert len(sound) / people.RATE == pytest.approx(seconds, abs=0.1) and dominant_hz(sound) == pytest.approx(pitch, abs=5)
        assert people.heard_in(sound)["band"] == band
    # Nothing of it is in the library of sessions, nor said to the phone or to an agent.
    kept = clips(env.home)
    assert len(kept) == 2 and not (env.library / people.CLIPS).exists()
    stems = [name.split(".")[0] for name in kept]
    in_sessions = " ".join(p.read_text() for p in env.library.rglob("*.json"))
    assert "people-clips" not in in_sessions and not any(s in in_sessions for s in stems)
    phone = env.client.get("/api/v1/sessions/a1b2c3d4e5f6", headers=env.auth)
    assert phone.status_code == 200 and "clip" not in phone.text
    env.token = env.ui("POST", "/agents/token").json()["token"]
    told = json.dumps(tool(env, "list_people"))
    assert "clip" not in told and not any(s in told for s in stems)


def test_a_print_kept_before_there_were_clips_has_its_speech_cut_later_from_its_meeting(env):
    standup = recording(env, "a1b2c3d4e5f6", [(45, LOW), (20, HIGH)], wide=True)
    retro = recording(env, "b1b2c3d4e5f6", [(40, HIGH), (10, OTHER)], wide=True, title="Retro")
    gone = recording(env, "c1b2c3d4e5f6", [(35, OTHER), (6, HIGH)], wide=True, title="Gone")
    for sid, voice, name in (("a1b2c3d4e5f6", standup[LOW], ADA), ("b1b2c3d4e5f6", retro[HIGH], GRACE), ("c1b2c3d4e5f6", gone[OTHER], ALAN)):
        assert env.ui("PUT", f"/sessions/{sid}/voices/{voice}", json={"name": name, "remember": True}).status_code == 200
    env.wait_jobs()
    first = clips(env.home)
    assert len(first) == 3
    # The library as a version from before clips left it; since then, Retro's transcript was
    # corrected (Grace's last ten seconds were somebody else's), and Gone was deleted.
    without_clips(env.home)
    env.app.library.set_transcript("b1b2c3d4e5f6", "r1", [{"s": 0, "e": 30_000, "t": "600 hertz"}, {"s": 30_000, "e": 50_000, "t": "1100 hertz"}],
                                   model="talkers", model_name="Talkers", line_voices=[0, 1])
    assert env.ui("DELETE", "/sessions/c1b2c3d4e5f6").status_code == 200
    env.close()
    env.open()
    env.wait_jobs()  # (the speech is cut on the worker, between jobs, by itself)
    ada, alan, grace = sorted(env.ui("GET", "/people").json()["people"], key=lambda p: p["name"])
    (cut,) = the(ada, "a1b2c3d4e5f6")["clips"]
    assert (cut["made"], cut["seconds"]) == ("later", 45.0) and "transcriptChanged" not in cut
    # Cut from the transcript as it is now: Grace's own speech there isn't what her print was made of, and it says so.
    kept = the(grace, "b1b2c3d4e5f6")
    (cut,) = kept["clips"]
    assert (kept["seconds"], cut["made"], cut["seconds"], cut["transcriptChanged"]) == (40.0, "later", 30.0, True)
    assert len(decoded(env, env.client.get(cut["url"]).content)) / people.RATE == pytest.approx(30.0, abs=0.1)
    # Alan's meeting is gone: nothing to cut, and the page says why.
    kept = the(alan, "c1b2c3d4e5f6")
    assert (kept["clips"], kept["meeting"]) == ([], False) and "clipTrouble" not in kept
    # The clips the older version left were deleted as the library was read.
    now = clips(env.home)
    assert len(now) == 2 and not now & first
    # Gone through again, nothing changes.
    env.app.queue_clips()
    env.wait_jobs()
    assert clips(env.home) == now and [x["entry"] for x in env.app.people.uncut()] == [kept["id"]]


def test_the_speech_of_older_prints_is_cut_a_recording_at_a_time_and_each_once(tmp_path):
    env = Env(tmp_path)
    try:
        sids = ("a1b2c3d4e5f6", "b1b2c3d4e5f6", "c1b2c3d4e5f6")
        for sid, pitch, name in zip(sids, (LOW, HIGH, OTHER), (ADA, GRACE, ALAN)):
            voices = recording(env, sid, [(40, pitch)], wide=True)
            assert env.ui("PUT", f"/sessions/{sid}/voices/{voices[pitch]}", json={"name": name, "remember": True}).status_code == 200
        env.wait_jobs()
        without_clips(env.home)
        (env.app.library.get("c1b2c3d4e5f6").folder / "recording-1.m4a").unlink()  # (Alan's meeting is there; its audio isn't)
    finally:
        env.close()
    quiet = Env(tmp_path, start_worker=False)
    try:
        app = quiet.app
        assert app._clips_due and [x["session"] for x in app.people.uncut()] == list(sids)
        assert app._cut_due_clips() and [x["session"] for x in app.people.uncut()] == list(sids[1:])
        assert app._cut_due_clips() and [x["session"] for x in app.people.uncut()] == [sids[2]]
        assert not app._cut_due_clips() and not app._clips_due  # (all tried: done)
        alan = next(p for p in quiet.ui("GET", "/people").json()["people"] if p["name"] == ALAN)
        assert alan["prints"][0]["clips"] == [] and alan["prints"][0]["clipTrouble"] == "its recording's audio isn't here"
        # Asked for again, each is tried again once.
        app.queue_clips()
        assert not app._cut_due_clips() and not app._clips_due
    finally:
        quiet.close()


def test_the_speech_asked_for_again_while_a_pass_goes_on_is_tried_again(tmp_path):
    env = Env(tmp_path)
    try:
        sids = ("a1b2c3d4e5f6", "b1b2c3d4e5f6")
        for sid, pitch, name in zip(sids, (LOW, HIGH), (ADA, GRACE)):
            voices = recording(env, sid, [(40, pitch)], wide=True)
            assert env.ui("PUT", f"/sessions/{sid}/voices/{voices[pitch]}", json={"name": name, "remember": True}).status_code == 200
        env.wait_jobs()
        without_clips(env.home)
        sound = env.app.library.get(sids[0]).folder / "recording-1.m4a"
        sound.rename(sound.with_name("away.m4a"))  # (the audio of Ada's meeting isn't there for now)
    finally:
        env.close()
    quiet = Env(tmp_path, start_worker=False)
    try:
        app = quiet.app
        assert app._cut_due_clips() and [x["session"] for x in app.people.uncut()] == [sids[0]]  # (Ada's tried, Grace's cut)
        sound.with_name("away.m4a").rename(sound)
        app.queue_clips()  # (it is back, and asked for while the pass goes on: Ada's is tried again)
        assert app._cut_due_clips() and not app.people.uncut()
        assert not app._cut_due_clips() and not app._clips_due
    finally:
        quiet.close()


def test_the_speech_of_older_prints_waits_while_a_job_could_start(tmp_path):
    env = Env(tmp_path)
    try:
        voices = recording(env, "a1b2c3d4e5f6", [(40, LOW)], wide=True)
        assert env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{voices[LOW]}", json={"name": ADA, "remember": True}).status_code == 200
        env.wait_jobs()
        without_clips(env.home)
    finally:
        env.close()
    quiet = Env(tmp_path, start_worker=False)
    try:
        app = quiet.app
        job = app.jobs.submit("a1b2c3d4e5f6", "r1", VOICES, kind=VOICES)
        app._between_jobs()
        assert len(app.people.uncut()) == 1 and app._clips_due  # (a job could start: it goes first)
        app.jobs.cancel(job["id"])
        app._between_jobs()
        assert not app.people.uncut()
    finally:
        quiet.close()


def test_a_voice_whose_speech_couldnt_be_made_as_it_was_remembered_has_it_cut_later(env, monkeypatch):
    standup = recording(env, "a1b2c3d4e5f6", [(45, LOW), (20, HIGH)], wide=True)
    real, calls = env.app.clip_of, []

    def once(speech):
        calls.append(len(speech))
        if len(calls) == 1:
            raise RuntimeError("the encoder failed")
        return real(speech)

    monkeypatch.setattr(env.app, "clip_of", once)
    assert env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{standup[LOW]}", json={"name": ADA, "remember": True}).status_code == 200
    env.wait_jobs()  # (cut on the worker, between jobs, by itself)
    (ada,) = env.ui("GET", "/people").json()["people"]
    (clip,) = the(ada, "a1b2c3d4e5f6")["clips"]
    assert (clip["made"], clip["seconds"], len(calls)) == ("later", 45.0, 2)


def test_a_persons_voice_in_another_meeting_is_listened_to_and_kept_too_or_instead(env):
    standup = recording(env, "a1b2c3d4e5f6", [(45, LOW), (20, HIGH)], wide=True)
    env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{standup[LOW]}", json={"name": ADA, "remember": True})
    env.wait_jobs()
    planning = recording(env, "b1b2c3d4e5f6", [(40, LOW), (6, HIGH)], wide=True, title="Planning")  # Ada, by the voice library
    review = recording(env, "c1b2c3d4e5f6", [(35, LOW), (6, HIGH)], wide=True, title="Review")
    env.ui("PUT", f"/sessions/c1b2c3d4e5f6/voices/{review[LOW]}", json={"name": ADA})  # Ada, by a person (the library named her there too)
    (ada,) = env.ui("GET", "/people").json()["people"]
    pid, standups = ada["id"], the(ada, "a1b2c3d4e5f6")
    meetings = env.ui("GET", f"/people/{pid}/meetings").json()["meetings"]
    assert [{k: m[k] for k in ("session", "title", "voice", "recording", "seconds", "by", "band")} for m in meetings] == [
        {"session": "b1b2c3d4e5f6", "title": "Planning", "voice": planning[LOW], "recording": "r1", "seconds": 40.0, "by": "voiceprint", "band": "wide"},
        {"session": "c1b2c3d4e5f6", "title": "Review", "voice": review[LOW], "recording": "r1", "seconds": 35.0, "by": "you", "band": "wide"}]
    # What keeping one would keep, to listen to first: cut as remembering would cut it, and kept nowhere.
    assert meetings[0]["sound"] == f"/ui/api/people/{pid}/meetings/b1b2c3d4e5f6/voices/{planning[LOW]}/sound"
    r = env.client.get(meetings[0]["sound"])
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mp4" and r.headers["cache-control"] == "private, no-store"
    sound = decoded(env, r.content)
    assert len(sound) / people.RATE == pytest.approx(40.0, abs=0.1) and dominant_hz(sound) == pytest.approx(LOW, abs=5)
    assert len(clips(env.home)) == 1
    # Only a voice named as her: not another of the meeting, nor anybody's of a meeting that isn't there.
    for path in (f"/people/{pid}/meetings/b1b2c3d4e5f6/voices/{planning[HIGH]}/sound", f"/people/p000000000000/meetings/b1b2c3d4e5f6/voices/{planning[LOW]}/sound",
                 f"/people/{pid}/meetings/ffffffffffff/voices/{planning[LOW]}/sound", f"/people/{pid}/meetings/b1b2c3d4e5f6/voices/x/sound"):
        assert env.ui("GET", path).status_code == 404, path
        assert env.ui("POST", path.removesuffix("/sound")).status_code == 404, path
    assert env.ui("GET", "/people/p000000000000/meetings").status_code == 404
    # Kept too: another print of hers, with its speech.
    (ada,) = env.ui("POST", f"/people/{pid}/meetings/b1b2c3d4e5f6/voices/{planning[LOW]}").json()["people"]
    env.wait_jobs()
    (clip,) = the(ada, "b1b2c3d4e5f6")["clips"]
    assert sorted(x["session"] for x in ada["prints"]) == ["a1b2c3d4e5f6", "b1b2c3d4e5f6"] and (clip["made"], clip["seconds"]) == ("remembered", 40.0)
    assert [m["session"] for m in env.ui("GET", f"/people/{pid}/meetings").json()["meetings"]] == ["c1b2c3d4e5f6"]
    # What isn't hers to replace, or isn't a print or sample, replaces nothing, and nothing is kept.
    path = f"/people/{pid}/meetings/c1b2c3d4e5f6/voices/{review[LOW]}"
    assert env.ui("POST", path, json={"replace": "e000000000000"}).status_code == 404
    assert env.ui("POST", path, json={"replace": 7}).status_code == 400
    r = env.ui("POST", f"/people/{pid}/meetings/b1b2c3d4e5f6/voices/{planning[LOW]}", json={"replace": the(ada, "b1b2c3d4e5f6")["id"]})
    assert r.status_code == 400 and r.json()["error"] == "that one is of this meeting: keeping this voice takes its place already"
    assert len(env.ui("GET", "/people").json()["people"][0]["prints"]) == 2 and len(clips(env.home)) == 2
    # Kept instead of Standup's: that one goes, with its speech, and Standup is a meeting to keep from again.
    (ada,) = env.ui("POST", path, json={"replace": standups["id"]}).json()["people"]
    env.wait_jobs()
    assert sorted(x["session"] for x in ada["prints"]) == ["b1b2c3d4e5f6", "c1b2c3d4e5f6"] and the(ada, "c1b2c3d4e5f6")["clips"][0]["seconds"] == 35.0
    assert env.client.get(standups["clips"][0]["url"]).status_code == 404 and len(clips(env.home)) == 2
    assert [m["session"] for m in env.ui("GET", f"/people/{pid}/meetings").json()["meetings"]] == ["a1b2c3d4e5f6"]


def test_a_voice_that_fails_to_be_kept_instead_leaves_what_was_kept(env, monkeypatch):
    standup = recording(env, "a1b2c3d4e5f6", [(45, LOW), (20, HIGH)], wide=True)
    env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{standup[LOW]}", json={"name": ADA, "remember": True})
    env.wait_jobs()
    planning = recording(env, "b1b2c3d4e5f6", [(40, LOW), (6, HIGH)], wide=True, title="Planning")
    (ada,) = env.ui("GET", "/people").json()["people"]
    old = the(ada, "a1b2c3d4e5f6")

    def broken(*_, **__):
        raise OSError("No space left on device")

    # It fails to be remembered: the one it was to replace stays, with its speech.
    monkeypatch.setattr(env.app.people, "remember", broken)
    with pytest.raises(OSError):
        env.app.keep_voice(ada["id"], "b1b2c3d4e5f6", planning[LOW], replace=old["id"])
    monkeypatch.undo()
    (ada,) = env.ui("GET", "/people").json()["people"]
    assert [x["id"] for x in ada["prints"]] == [old["id"]] and env.client.get(old["clips"][0]["url"]).status_code == 200
    # It is remembered, and the one it was to replace fails to be deleted: both are kept.
    monkeypatch.setattr(env.app.people, "delete_print", broken)
    with pytest.raises(OSError):
        env.app.keep_voice(ada["id"], "b1b2c3d4e5f6", planning[LOW], replace=old["id"])
    monkeypatch.undo()
    env.wait_jobs()
    (ada,) = env.ui("GET", "/people").json()["people"]
    assert sorted(x["session"] for x in ada["prints"]) == ["a1b2c3d4e5f6", "b1b2c3d4e5f6"] and all(x["clips"] for x in ada["prints"])


def test_keeping_a_voice_instead_deletes_the_one_it_replaces_though_what_follows_fails(env, monkeypatch):
    standup = recording(env, "a1b2c3d4e5f6", [(45, LOW), (20, HIGH)], wide=True)
    env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{standup[LOW]}", json={"name": ADA, "remember": True})
    env.wait_jobs()
    planning = recording(env, "b1b2c3d4e5f6", [(40, LOW), (6, HIGH)], wide=True, title="Planning")
    (ada,) = env.ui("GET", "/people").json()["people"]
    old = the(ada, "a1b2c3d4e5f6")
    assert env.ui("GET", "/sessions/a1b2c3d4e5f6").json()["who"]["keptFrom"] == 1 and env.ui("GET", "/sessions/b1b2c3d4e5f6").json()["who"]["keptFrom"] == 0

    def broken(*_, **__):
        raise RuntimeError("matching again failed")

    # Remembered, and what follows fails (matching the meetings again): the swap is done all the same.
    monkeypatch.setattr(env.app, "recognition_changed", broken)
    r = env.ui("POST", f"/people/{ada['id']}/meetings/b1b2c3d4e5f6/voices/{planning[LOW]}", json={"replace": old["id"]})
    monkeypatch.undo()
    env.wait_jobs()
    assert r.status_code == 200 and [x["session"] for x in r.json()["people"][0]["prints"]] == ["b1b2c3d4e5f6"]
    assert env.client.get(old["clips"][0]["url"]).status_code == 404
    assert env.ui("GET", "/sessions/a1b2c3d4e5f6").json()["who"]["keptFrom"] == 0 and env.ui("GET", "/sessions/b1b2c3d4e5f6").json()["who"]["keptFrom"] == 1
    # A body that isn't an object is no keeping of any kind.
    for body in (["x"], "x", 7):
        assert env.ui("POST", f"/people/{ada['id']}/meetings/a1b2c3d4e5f6/voices/{standup[LOW]}", json=body).status_code == 400
    assert [x["session"] for x in env.ui("GET", "/people").json()["people"][0]["prints"]] == ["b1b2c3d4e5f6"]


def test_a_voices_speech_is_cut_to_be_listened_to_one_at_a_time(env, monkeypatch):
    standup = recording(env, "a1b2c3d4e5f6", [(45, LOW), (20, HIGH)], wide=True)
    env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{standup[LOW]}", json={"name": ADA, "remember": True})
    env.wait_jobs()
    planning = recording(env, "b1b2c3d4e5f6", [(40, LOW), (6, HIGH)], wide=True, title="Planning")
    (ada,) = env.ui("GET", "/people").json()["people"]
    real, now, most, lock = env.app.samples_of, [0], [0], threading.Lock()

    def counted(*args, **kw):
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
        try:
            time.sleep(0.3)
            return real(*args, **kw)
        finally:
            with lock:
                now[0] -= 1

    monkeypatch.setattr(env.app, "samples_of", counted)
    with ThreadPoolExecutor(3) as pool:
        got = list(pool.map(lambda _: env.app.voice_clip_in(ada["id"], "b1b2c3d4e5f6", planning[LOW]), range(3)))
    assert most[0] == 1 and all(got)  # (a long meeting's sound is hundreds of MB as it is cut)


def test_a_prints_clip_is_had_by_its_address_only_and_none_is_a_404(env):
    standup = recording(env, "a1b2c3d4e5f6", [(45, LOW), (45, HIGH)], wide=True)
    for voice in (standup[LOW], standup[HIGH]):  # (two voices of one recording, both hers: one print of two parts)
        env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{voice}", json={"name": ADA, "remember": True})
    env.wait_jobs()
    (ada,) = env.ui("GET", "/people").json()["people"]
    (kept,) = ada["prints"]
    first, second = kept["clips"]
    assert second["url"] == first["url"].split("?")[0] + "?v=" + second["url"].split("?v=")[1] and second["url"].endswith("&part=1")
    assert [dominant_hz(decoded(env, env.client.get(c["url"]).content)) for c in (first, second)] == [pytest.approx(LOW, abs=5), pytest.approx(HIGH, abs=5)]
    base = f"/people/{ada['id']}/prints/{kept['id']}/clip"
    for path in (f"/people/p000000000000/prints/{kept['id']}/clip", f"/people/{ada['id']}/prints/e000000000000/clip", f"{base}?part=2", f"{base}?part=-1"):
        assert env.ui("GET", path).status_code == 404, path
    # A clip that isn't there (deleted by hand, say) is said to be none.
    for name in clips(env.home):
        (env.home / people.CLIPS / name).unlink()
    r = env.ui("GET", base)
    assert r.status_code == 404 and r.json()["error"] == "no speech of it is kept to play"
    assert env.ui("GET", "/people").json()["people"][0]["prints"][0]["clips"] == []


# ---------------------------------------------------------------------------------------------
# On a server people sign in to


def test_a_persons_clips_are_theirs_alone_on_a_server_people_sign_in_to(server, env):
    first = recorded_by(server, ADA_SIGNS_IN, "a1a1a1a1a1a1", [(45, LOW), (5, HIGH)])
    assert server.ui(ADA_SIGNS_IN, "PUT", f"/sessions/a1a1a1a1a1a1/voices/{first[LOW]}", json={"name": GRACE, "remember": True}).status_code == 200
    env.wait_jobs()
    retro = recorded_by(server, ADA_SIGNS_IN, "b2b2b2b2b2b2", [(40, LOW), (5, HIGH)], title="Retro")  # Grace, by Ada's voice library
    (grace,) = server.ui(ADA_SIGNS_IN, "GET", "/people").json()["people"]
    (clip,) = grace["prints"][0]["clips"]
    assert server.ui(ADA_SIGNS_IN, "GET", clip["url"].removeprefix("/ui/api")).status_code == 200
    (other,) = server.ui(ADA_SIGNS_IN, "GET", f"/people/{grace['id']}/meetings").json()["meetings"]
    assert (other["session"], other["voice"]) == ("b2b2b2b2b2b2", retro[LOW])
    assert server.ui(ADA_SIGNS_IN, "GET", other["sound"].removeprefix("/ui/api")).status_code == 200
    # Her clips are in her space, beside her people.json; none is the server's own, or Bob's.
    assert len(clips(server.space(ADA_SIGNS_IN).home)) == 1 and clips(env.home) == set()
    # Bob reaches none of it, and learns nothing of it: what he is told is what he is told of nobody's.
    assert server.ui(BOB, "GET", "/people").json()["people"] == []
    for method, path in [("GET", clip["url"].removeprefix("/ui/api")), ("GET", f"/people/{grace['id']}/meetings"),
                         ("GET", other["sound"].removeprefix("/ui/api")), ("POST", other["sound"].removeprefix("/ui/api").removesuffix("/sound"))]:
        theirs = server.ui(BOB, method, path)
        nobodys = server.ui(BOB, method, path.replace(grace["id"], "p000000000000"))
        assert theirs.status_code == 404 and same(theirs, nobodys, grace["id"], "p000000000000"), (method, path, theirs.text)
    assert clips(server.space(BOB).home) == set()
    (still,) = server.ui(ADA_SIGNS_IN, "GET", "/people").json()["people"]
    assert [x["session"] for x in still["prints"]] == ["a1a1a1a1a1a1"]
