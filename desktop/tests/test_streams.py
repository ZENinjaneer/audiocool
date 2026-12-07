"""Streams: a recording that arrives in pieces, through the phone API and the web UI's.

The audio is PCM made here (a tone in each channel); live text comes from the fake engine, for
which a tone is a phrase and the silence after it ends one.
"""

from __future__ import annotations

import json
import os
import re
import time

import numpy as np
import pytest

from audiocool_desktop import media, streams
from conftest import T0, Env, pcm, wait_for
from test_adts import decoded, loudest_hz

RATE = 48_000


def stereo(seconds: float, level: float = 0.3) -> bytes:
    return pcm(seconds, level, (440.0, 1000.0))


def start(env, **body) -> dict:
    r = env.client.post("/api/v1/streams", headers=env.auth,
                        json={"format": "pcm_s16le", "sampleRate": RATE, "channels": 2, "source": "Test microphone", **body})
    assert r.status_code == 201, r.text
    return r.json()


def patch(env, stream: dict, offset: int | None, data: bytes = b"", lines: int | None = None):
    params = {k: v for k, v in (("offset", offset), ("lines", lines)) if v is not None}
    return env.client.patch(f"/api/v1/streams/{stream['id']}", headers=env.auth, params=params, content=data)


def look(env, stream: dict, lines: int | None = None) -> dict:
    """A keep-alive: no audio, and the stream's state comes back."""
    r = patch(env, stream, None, lines=lines)
    assert r.status_code == 200, r.text
    return r.json()


def send(env, stream: dict, data: bytes, offset: int | None = None, piece: int = RATE) -> dict:
    """Appends ``data`` a quarter of a second (of stereo) at a time, as a recorder does; returns the last answer."""
    offset = look(env, stream)["offset"] if offset is None else offset
    answer = None
    for i in range(0, len(data), piece):
        r = patch(env, stream, offset, data[i:i + piece])
        assert r.status_code == 200, r.text
        answer = r.json()
        offset += len(data[i:i + piece])
        assert answer["offset"] == offset
    return answer


def end(env, stream: dict) -> dict:
    r = env.client.post(f"/api/v1/streams/{stream['id']}/end", headers=env.auth)
    assert r.status_code == 200, r.text
    return r.json()


def hearing(env, stream: dict) -> None:
    """Waits until the live engine is loaded and listening to the stream."""
    assert wait_for(lambda: env.app.streams.get(stream["id"]).session is not None), look(env, stream)["live"]


def folder_of(env, sid: str):
    return next(env.library.glob(f"*_{sid}"))


def on_disk(env, sid: str) -> tuple[dict, dict]:
    folder = folder_of(env, sid)
    return json.loads((folder / "session.json").read_text()), json.loads((folder / "audiocool-desktop.json").read_text())


def phone_view(env, sid: str) -> dict:
    return env.client.get(f"/api/v1/sessions/{sid}", headers=env.auth).json()


def kill(env, reopen: bool = True) -> None:
    """Stops the server as a killed process stops: the streams' files are let go as they are,
    nothing is finished and nothing is written down. Then, unless told not to, starts it again."""
    manager = env.app.streams
    manager._stop.set()
    if manager._thread is not None:
        manager._thread.join(5)
    for stream in manager.all():
        stream.writer.abandon()
    manager._streams.clear()
    env.close()
    if reopen:
        env.open()


# --- the life of a stream ----------------------------------------------------------------------


def test_a_stream_becomes_an_ordinary_recording_in_an_ordinary_session(env):
    s = start(env)
    assert re.fullmatch(r"[0-9a-f]{16}", s["id"]) and s["offset"] == 0 and s["durable"] == 0
    sid, rid = s["sessionId"], s["recordingId"]
    # From its first moment it is a session in the library, as the phone's is while it records.
    folder = folder_of(env, sid)
    session, sidecar = on_disk(env, sid)
    assert re.fullmatch(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun) [A-Z][a-z]{2} \d{1,2}, \d{1,2}:\d{2} (AM|PM)", session["title"])
    assert session["recordings"] == [{"id": rid, "file": "recording-1.aac", "createdAt": session["createdAt"], "durationMs": 0}]
    assert session["notes"] == [] and re.fullmatch(r"[0-9a-f]{12}", sid) and re.fullmatch(r"[0-9a-f]{12}", rid)
    assert sidecar["streams"][rid]["state"] == "live" and sidecar["streams"][rid]["source"] == "Test microphone"
    sound = stereo(1.0) + stereo(0.5, 0) + stereo(1.5)
    assert send(env, s, sound)["offset"] == len(sound)
    assert (folder / "recording-1.aac").stat().st_size > 10_000  # the audio is on disk as it arrives
    done = end(env, s)
    assert (done["id"], done["sessionId"], done["recordingId"], done["closed"], done["discarded"]) == (s["id"], sid, rid, "ended", False)
    assert 3000 <= done["durationMs"] <= 3070
    (job,) = done["jobs"]
    assert set(job) == {"id", "recordingId", "model", "status"} and (job["recordingId"], job["model"]) == (rid, "fake-best")
    # The .aac has become an .m4a, with both channels, each still its own.
    assert sorted(p.name for p in folder.iterdir()) == ["audiocool-desktop.json", "notes.md", "recording-1.m4a", "session.json"]
    info = media.probe(folder / "recording-1.m4a")
    assert info.mp4 and (info.codec, info.channels, info.sample_rate) == ("aac", 2, RATE)
    assert info.duration_ms == pytest.approx(done["durationMs"], abs=1)
    samples, rate = decoded(folder / "recording-1.m4a")
    assert loudest_hz(samples[0, RATE // 4:RATE * 3 // 4], rate) == pytest.approx(440, abs=4)
    assert loudest_hz(samples[1, RATE // 4:RATE * 3 // 4], rate) == pytest.approx(1000, abs=4)
    # The job that was queued with the default model makes the transcript.
    env.wait_jobs()
    body = phone_view(env, sid)
    rec = body["session"]["recordings"][0]
    assert (rec["file"], rec["durationMs"]) == ("recording-1.m4a", done["durationMs"])
    assert [seg["t"] for seg in rec["transcript"]] == ["First half by fake-best.", "Second half by fake-best."]
    assert body["transcriptModels"] == {rid: "fake-best"} and [j["status"] for j in body["jobs"]] == ["done"]
    assert on_disk(env, sid)[1]["streams"][rid]["state"] == "ended"
    # The stream is over: nothing more can be sent, and asking again to end it gets the same answer.
    assert patch(env, s, len(sound), stereo(0.25)).status_code == 404
    assert patch(env, s, None).status_code == 404
    assert end(env, s) == done


def test_a_piece_at_the_wrong_offset_is_refused_with_the_right_one(env):
    s = start(env, channels=1)
    piece = pcm(0.25)
    assert patch(env, s, 0, piece).json()["offset"] == len(piece)
    # The answer got lost and the sender tries again: it is told where the stream is, and nothing is written twice.
    r = patch(env, s, 0, piece)
    assert r.status_code == 409
    assert r.json()["offset"] == len(piece) and "durable" in r.json() and "wrong offset" in r.json()["error"]
    # It carries on from there.
    assert patch(env, s, len(piece), piece).json()["offset"] == 2 * len(piece)
    # A piece from further on than the stream has got is refused the same way.
    r = patch(env, s, 10 * len(piece), piece)
    assert r.status_code == 409 and r.json()["offset"] == 2 * len(piece)
    # No body is a keep-alive: with no offset it only asks; with one, it checks it.
    assert look(env, s)["offset"] == 2 * len(piece)
    assert patch(env, s, 2 * len(piece)).status_code == 200
    assert patch(env, s, 0).status_code == 409
    assert 500 <= end(env, s)["durationMs"] <= 570  # two pieces, not three


def test_what_a_stream_refuses(env):
    for body, message in [
        ({"format": "opus"}, "pcm_s16le"),
        ({"sampleRate": 4000}, "sampleRate"),
        ({"sampleRate": "48000"}, "sampleRate"),
        ({"channels": 3}, "channels"),
        ({"channels": True}, "channels"),
        ({"source": 5}, "source"),
        ({"sessionId": "../x"}, "session id"),
        ({"title": 7}, "title"),
    ]:
        r = env.client.post("/api/v1/streams", headers=env.auth, json={"format": "pcm_s16le", "sampleRate": RATE, "channels": 2, **body})
        assert r.status_code == 400 and message in r.json()["error"], (body, r.text)
    assert env.client.post("/api/v1/streams", headers=env.auth, json=[1]).status_code == 400
    assert env.client.post("/api/v1/streams", headers=env.auth, json={"sampleRate": RATE, "channels": 1, "sessionId": "nosuchsession"}).status_code == 404
    assert env.app.library.entries() == []  # nothing was made of any of them
    s = start(env)
    assert patch(env, s, None, stereo(0.25)).status_code == 400  # audio, but not where it goes
    assert patch(env, s, 0, stereo(0.25)[:-1]).status_code == 400  # part of a sample
    for query in ("offset=-1", "offset=1.5", "offset=abc", "offset=0&lines=x"):
        assert env.client.patch(f"/api/v1/streams/{s['id']}?{query}", headers=env.auth, content=stereo(0.25)).status_code == 400, query
    too_long = bytes((streams.MAX_APPEND_S + 1) * RATE * 4)
    assert patch(env, s, 0, too_long).status_code == 400
    assert look(env, s)["offset"] == 0
    for method, path in (("GET", ""), ("PATCH", "?offset=0"), ("POST", "/finalize"), ("POST", "/end"), ("POST", "/notes")):
        r = env.client.request(method, f"/api/v1/streams/nosuchstream{path}", headers=env.auth, json={"text": "x"})
        assert r.status_code == 404 and "error" in r.json(), (method, path)


@pytest.mark.parametrize("method,path", [
    ("POST", "/api/v1/streams"), ("GET", "/api/v1/streams"), ("GET", "/api/v1/streams/{id}"), ("PATCH", "/api/v1/streams/{id}?offset=0"),
    ("POST", "/api/v1/streams/{id}/finalize"), ("POST", "/api/v1/streams/{id}/end"), ("POST", "/api/v1/streams/{id}/notes"),
])
def test_every_stream_route_needs_the_pairing_code(env, method, path):
    s = start(env)
    for client, headers in ((env.client, {}), (env.client, {"Authorization": "Bearer WRONG123"}), (env.remote, {})):
        r = client.request(method, path.format(id=s["id"]), headers=headers, json={"sampleRate": RATE, "channels": 1, "text": "x"})
        assert r.status_code == 401 and r.json() == {"error": "missing or wrong pairing code"}
    # ...and with it, another device on the network can stream.
    r = env.remote.post("/api/v1/streams", headers=env.auth, json={"sampleRate": RATE, "channels": 1})
    assert r.status_code == 201


def test_mono_at_the_phones_rate_and_a_rate_aac_has_not(env):
    for rate, stored in ((44_100, 44_100), (96_000, 48_000)):
        s = start(env, sampleRate=rate, channels=1)
        send(env, s, pcm(1.0, sr=rate), piece=rate // 2)
        done = end(env, s)
        info = media.probe(folder_of(env, done["sessionId"]) / "recording-1.m4a")
        assert (info.channels, info.sample_rate) == (1, stored) and 1000 <= done["durationMs"] <= 1080


def test_a_stream_can_join_a_session(env):
    phone = env.sync_with_audio()
    s = start(env, sessionId=phone["id"], channels=1)
    assert s["sessionId"] == phone["id"]
    session, _ = on_disk(env, phone["id"])
    assert [r["file"] for r in session["recordings"]] == ["recording-1.m4a", "recording-2.aac"]
    send(env, s, pcm(1.0))
    done = end(env, s)
    session, _ = on_disk(env, phone["id"])
    assert [r["file"] for r in session["recordings"]] == ["recording-1.m4a", "recording-2.m4a"]
    assert session["recordings"][1]["id"] == done["recordingId"] and session["recordings"][1]["durationMs"] == done["durationMs"]
    assert session["title"] == "Bio 101" and session["notes"] == phone["notes"] and session["updatedAt"] > T0
    assert (folder_of(env, phone["id"]) / "recording-1.m4a").exists()
    # Only the new recording was queued.
    env.wait_jobs()
    assert phone_view(env, phone["id"])["transcriptModels"] == {done["recordingId"]: "fake-best"}


def test_a_stream_that_never_got_audio_leaves_nothing(env):
    done = end(env, start(env))
    assert done["discarded"] and done["sessionId"] is None and done["recordingId"] is None and done["jobs"] == []
    assert env.app.library.entries() == [] and list(env.library.iterdir()) == []
    # With a note made meanwhile, the session stays for the note's sake.
    s = start(env)
    note = env.client.post(f"/api/v1/streams/{s['id']}/notes", headers=env.auth, json={"text": "the room was empty"}).json()["note"]
    done = end(env, s)
    assert done["discarded"] and done["sessionId"] == s["sessionId"] and done["jobs"] == []
    session, _ = on_disk(env, s["sessionId"])
    assert session["recordings"] == [] and session["notes"] == [{"id": note["id"], "text": "the room was empty", "createdAt": note["createdAt"]}]
    assert not list(folder_of(env, s["sessionId"]).glob("recording-*"))


def test_only_so_many_streams_at_once(env):
    env.app.streams.max_streams = 2
    first, second = start(env), start(env)
    r = env.client.post("/api/v1/streams", headers=env.auth, json={"sampleRate": RATE, "channels": 1})
    assert r.status_code == 400 and "streaming already" in r.json()["error"]
    listed = env.client.get("/api/v1/streams", headers=env.auth).json()["streams"]
    assert [x["id"] for x in listed] == [first["id"], second["id"]]
    assert listed[0]["source"] == "Test microphone" and (listed[0]["sampleRate"], listed[0]["channels"]) == (RATE, 2)
    end(env, first)
    assert env.client.post("/api/v1/streams", headers=env.auth, json={"sampleRate": RATE, "channels": 1}).status_code == 201


# --- live text ---------------------------------------------------------------------------------


def test_live_text_gives_settled_lines_and_a_tail(env, monkeypatch):
    monkeypatch.setattr(streams, "SAVE_LINES_EVERY_S", 0.05)
    s = start(env)
    sid, rid = s["sessionId"], s["recordingId"]
    hearing(env, s)
    state = look(env, s)
    assert state["live"] == {"state": "ready", "model": "Fake live", "error": None}
    assert state["lines"] == [] and state["buffer"] == "" and state["bufferStart"] is None
    # Someone speaks: the open phrase is recognized again as it grows.
    send(env, s, stereo(1.5))
    assert wait_for(lambda: look(env, s)["buffer"].startswith("One"))
    first = look(env, s)
    assert first["lines"] == [] and first["bufferStart"] < 300 and first["lagMs"] is not None
    send(env, s, stereo(1.5))
    assert wait_for(lambda: len(look(env, s)["buffer"].split()) > len(first["buffer"].split()))
    # They pause: the phrase is settled as a line, and the tail is empty again.
    send(env, s, stereo(1.0, 0))
    assert wait_for(lambda: len(look(env, s)["lines"]) == 1)
    state = look(env, s)
    (line,) = state["lines"]
    assert set(line) == {"id", "s", "e", "t"} and line["id"] == 0 and line["t"].startswith("One two") and line["t"].endswith(".")
    assert line["s"] < 300 and 2500 <= line["e"] <= 3300 and state["buffer"] == "" and state["lagMs"] < 500
    # The next phrase is open when the sender pauses the recording: finalize settles it at once.
    send(env, s, stereo(1.5))
    r = env.client.post(f"/api/v1/streams/{s['id']}/finalize?lines=1", headers=env.auth)
    assert r.status_code == 200
    assert [x["id"] for x in r.json()["lines"]] == [1] and r.json()["buffer"] == ""  # only the line the sender didn't have
    assert 3800 <= r.json()["lines"][0]["s"] <= 4300
    assert [x["id"] for x in look(env, s)["lines"]] == [0, 1] and look(env, s, lines=2)["lines"] == []
    # Another viewer of the session sees the lines, marked as live text.
    assert wait_for(lambda: len(env.ui("GET", f"/sessions/{sid}").json()["session"]["recordings"][0].get("transcript") or []) == 2)
    detail = env.ui("GET", f"/sessions/{sid}").json()
    info = detail["summary"]["recordings"][0]
    assert (info["transcriptSource"], info["modelName"], info["hasAudio"]) == ("live", "Live text (Fake live)", True)
    assert [x["id"] for x in detail["summary"]["streams"]] == [s["id"]] and detail["summary"]["streams"][0]["durationMs"] == 5500
    assert [seg["t"] for seg in detail["session"]["recordings"][0]["transcript"]] == [x["t"] for x in look(env, s)["lines"]]
    # To the phone it is not a transcript the desktop has made: that is still to come.
    body = phone_view(env, sid)
    assert body["transcriptModels"] == {} and len(body["session"]["recordings"][0]["transcript"]) == 2
    listed = env.client.get("/api/v1/sessions", headers=env.auth).json()["sessions"][0]["recordings"][0]
    assert (listed["transcribed"], listed["model"]) == (False, None)
    # When the stream ends, the job's transcript replaces the live text.
    end(env, s)
    assert env.ui("GET", f"/sessions/{sid}").json()["summary"]["streams"] == []
    env.wait_jobs()
    detail = env.ui("GET", f"/sessions/{sid}").json()
    assert detail["summary"]["recordings"][0]["transcriptSource"] == "desktop"
    assert [seg["t"] for seg in detail["session"]["recordings"][0]["transcript"]] == ["First half by fake-best.", "Second half by fake-best."]
    assert phone_view(env, sid)["transcriptModels"] == {rid: "fake-best"}
    assert "live" not in on_disk(env, sid)[1]["transcripts"][rid]


def test_the_phrase_open_when_a_stream_ends_is_kept(env):
    s = start(env)
    hearing(env, s)
    send(env, s, stereo(2.0))
    env.engines[0].gate = None
    env.app.jobs.stop()  # keep the job from replacing the live text, to look at it
    done = end(env, s)
    session, sidecar = on_disk(env, done["sessionId"])
    (line,) = session["recordings"][0]["transcript"]
    assert line["t"].startswith("One two") and session["recordings"][0]["transcriptModel"] == "fake-live"
    live = sidecar["transcripts"][done["recordingId"]]
    assert live["live"] is True and live["modelName"] == "Live text (Fake live)"


def test_the_recording_goes_on_when_live_text_fails(env):
    s = start(env)
    hearing(env, s)
    env.live.engine.fail = "model exploded"
    send(env, s, stereo(2.0))
    assert wait_for(lambda: look(env, s)["live"]["state"] == "failed")
    state = look(env, s)
    assert state["live"]["error"] == "model exploded" and state["lines"] == [] and state["lagMs"] is None
    assert send(env, s, stereo(1.0))["offset"] == len(stereo(3.0))
    done = end(env, s)
    assert 3000 <= done["durationMs"] <= 3070 and len(done["jobs"]) == 1
    env.wait_jobs()
    assert phone_view(env, done["sessionId"])["transcriptModels"] == {done["recordingId"]: "fake-best"}


def test_a_live_engine_that_cannot_load_is_tried_again_for_the_next_recording(env):
    env.live.fail_load = "no model on this computer"
    s = start(env)
    assert wait_for(lambda: look(env, s)["live"]["state"] == "failed")
    assert look(env, s)["live"]["error"] == "no model on this computer"
    send(env, s, stereo(1.0))
    assert 1000 <= end(env, s)["durationMs"] <= 1070
    env.live.fail_load = None
    again = start(env)
    hearing(env, again)
    assert look(env, again)["live"]["state"] == "ready"


def test_the_live_engine_is_loaded_for_streams_and_let_go_after(env):
    assert not env.live.loaded and env.live.loads == 0
    s = start(env)
    hearing(env, s)
    assert env.live.loaded
    second = start(env)
    end(env, s)
    assert env.live.loaded  # another recording still needs it
    end(env, second)
    assert wait_for(lambda: not env.live.loaded)
    assert env.live.loads == 1


def test_without_a_live_engine_streams_are_only_recorded(env):
    env.app.streams.live = None
    env.app.streams._live_state = "off"
    s = start(env)
    state = send(env, s, stereo(1.0))
    assert state["live"] == {"state": "off", "model": None, "error": None} and state["lines"] == [] and state["lagMs"] is None
    assert 1000 <= end(env, s)["durationMs"] <= 1070


def test_live_text_is_written_by_the_default_model_and_shares_it_with_the_job(tmp_path):
    env = Env(tmp_path, shared_live=True)  # live text as the app has it: from the registry's own model
    try:
        best = env.engines[0]
        assert env.ui("GET", "/info").json()["liveModel"] == "Fake best"  # the default model, the best there is
        s = start(env)
        hearing(env, s)
        assert look(env, s)["live"] == {"state": "ready", "model": "Fake best", "error": None}
        send(env, s, stereo(2.0) + stereo(1.0, 0))
        assert wait_for(lambda: len(look(env, s)["lines"]) == 1)
        assert env.registry.is_loaded("fake-best") and env.registry.engine("fake-best") is best
        env.app.jobs.stop()  # look at the live text before the job replaces it
        done = end(env, s)
        live = on_disk(env, done["sessionId"])[1]["transcripts"][done["recordingId"]]
        assert (live["model"], live["modelName"], live["live"]) == ("live-fake-best", "Live text (Fake best)", True)
        assert env.registry.is_loaded("fake-best")  # kept for the job, which is the same model
        env.app.jobs.start()
        env.wait_jobs()
        assert phone_view(env, done["sessionId"])["transcriptModels"] == {done["recordingId"]: "fake-best"}
        # Another model can be set for live text; the next recording has it.
        r = env.ui("PUT", "/settings", json={"liveModel": "fake-fast"})
        assert r.status_code == 200 and r.json()["liveModel"] == "fake-fast" and r.json()["liveModels"] == ["fake-best", "fake-fast"]
        assert env.ui("GET", "/info").json()["liveModel"] == "Fake fast"
        again = start(env)
        hearing(env, again)
        assert look(env, again)["live"]["model"] == "Fake fast"
        send(env, again, stereo(1.0))
        assert end(env, again)["jobs"][0]["model"] == "fake-best"  # the transcript that is kept is still the default model's
        env.wait_jobs()
        assert env.ui("PUT", "/settings", json={"liveModel": "no-such-model"}).status_code == 400
        assert env.ui("PUT", "/settings", json={"liveModel": None}).json()["liveModel"] is None  # back to the default model
        assert env.ui("GET", "/info").json()["liveModel"] == "Fake best"
        assert "liveModel" not in json.loads((env.home / "config.json").read_text())
    finally:
        env.close()


# --- notes and marks ---------------------------------------------------------------------------


def test_notes_and_marks_made_during_a_stream(env):
    s = start(env)
    sid, rid = s["sessionId"], s["recordingId"]
    send(env, s, stereo(2.0))
    notes = f"/api/v1/streams/{s['id']}/notes"
    r = env.client.post(notes, headers=env.auth, json={"text": "  Budget is due on Friday\n", "offsetMs": 1200})
    assert r.status_code == 201
    note = r.json()["note"]
    assert set(note) == {"id", "text", "createdAt", "recId", "offsetMs"} and re.fullmatch(r"[0-9a-f]{12}", note["id"])
    assert (note["text"], note["recId"], note["offsetMs"]) == ("Budget is due on Friday", rid, 1200)
    mark = env.client.post(notes, headers=env.auth, json={"mark": True, "offsetMs": 1800}).json()["note"]
    assert (mark["text"], mark["recId"], mark["offsetMs"]) == ("★ Marked", rid, 1800)
    # With no moment given, it is where the stream has got to.
    now = env.client.post(notes, headers=env.auth, json={"text": "said just now"}).json()["note"]
    assert now["offsetMs"] == 2000
    for body in ({}, {"text": "   "}, {"text": 5}, {"text": "x", "offsetMs": -1}, {"text": "x", "offsetMs": "soon"}, {"mark": "yes"}, ["x"]):
        assert env.client.post(notes, headers=env.auth, json=body).status_code == 400, body
    # They are in the session as the phone stores its notes, and in notes.md.
    session, _ = on_disk(env, sid)
    assert session["notes"] == [note, mark, now] and session["updatedAt"] >= now["createdAt"]
    md = (folder_of(env, sid) / "notes.md").read_text()
    assert "- [00:01] Budget is due on Friday" in md and "- [00:01] ★ Marked" in md and "- [00:02] said just now" in md
    assert phone_view(env, sid)["session"]["notes"] == [note, mark, now]
    assert env.ui("GET", "/sessions").json()["sessions"][0]["noteCount"] == 3
    done = end(env, s)
    env.wait_jobs()
    session, _ = on_disk(env, sid)
    assert session["notes"] == [note, mark, now] and session["recordings"][0]["id"] == rid == done["recordingId"]
    assert env.client.post(notes, headers=env.auth, json={"text": "too late"}).status_code == 404


# --- no sender, and a server that stops --------------------------------------------------------


def test_a_stream_with_no_sender_closes_itself(env):
    s = start(env)
    send(env, s, stereo(1.0))
    env.app.streams.idle_close_s = 0.3
    assert wait_for(lambda: not env.app.streams.busy, timeout=5)
    assert patch(env, s, None).status_code == 404
    session, sidecar = on_disk(env, s["sessionId"])
    assert session["recordings"][0]["file"] == "recording-1.m4a" and 1000 <= session["recordings"][0]["durationMs"] <= 1070
    assert sidecar["streams"][s["recordingId"]]["closed"] == "idle"
    env.wait_jobs()
    assert phone_view(env, s["sessionId"])["transcriptModels"] == {s["recordingId"]: "fake-best"}
    # A keep-alive now and then is all it takes to stay open (a recording that is paused).
    paused = start(env)
    for _ in range(8):
        time.sleep(0.1)
        assert patch(env, paused, None).status_code == 200
    assert env.app.streams.busy


def test_a_killed_servers_stream_is_picked_up_where_the_disk_says(env):
    s = start(env, channels=1)
    sid, rid = s["sessionId"], s["recordingId"]
    sound = pcm(6.0)
    half = len(sound) // 2
    sent = send(env, s, sound[:half], piece=RATE // 2)
    assert sent["offset"] == half
    aac = folder_of(env, sid) / "recording-1.aac"
    kill(env, reopen=False)
    with open(aac, "ab") as f:
        f.write(b"\xff\xf1\x4c\x80\x2e\x7f\xfc\x21\x00")  # ...in the middle of writing a frame
    env.open()
    # The stream is there again, waiting for its sender, and jobs wait with it.
    assert [x["id"] for x in env.client.get("/api/v1/streams", headers=env.auth).json()["streams"]] == [s["id"]]
    # The sender knows nothing of it and sends its next piece. It is told how much survived:
    # all but the last moment, which the encoder still held.
    r = patch(env, s, half, sound[half:half + RATE])
    assert r.status_code == 409
    resume = r.json()["offset"]
    assert half - 3 * 1024 * 2 <= resume <= half and resume % 2 == 0 and r.json()["durable"] == resume
    # It sends again from there (a sender keeps what the server hasn't called durable).
    assert send(env, s, sound[resume:], offset=resume, piece=RATE // 2)["offset"] == len(sound)
    done = end(env, s)
    assert (done["sessionId"], done["recordingId"]) == (sid, rid)
    assert 6000 <= done["durationMs"] <= 6100  # all six seconds, and the two frames the new encoder starts with
    session, sidecar = on_disk(env, sid)
    assert [r["file"] for r in session["recordings"]] == ["recording-1.m4a"] and not aac.exists()
    assert sidecar["streams"][rid]["state"] == "ended"
    # One recording, with the tone all the way through: no gap and no burst where it was picked up.
    samples, rate = decoded(folder_of(env, sid) / "recording-1.m4a")
    window = rate // 50
    levels = [float(np.sqrt(np.mean(samples[0, i:i + window] ** 2))) for i in range(rate // 2, len(samples[0]) - rate // 2, window)]
    assert min(levels) > 0.15 and max(levels) < 0.26
    env.wait_jobs()
    assert phone_view(env, sid)["transcriptModels"] == {rid: "fake-best"}


def test_a_stream_whose_sender_never_comes_back_is_finished_at_the_next_start(env, monkeypatch):
    monkeypatch.setattr(streams, "SAVE_LINES_EVERY_S", 0.05)
    s = start(env)
    sid, rid = s["sessionId"], s["recordingId"]
    hearing(env, s)
    send(env, s, stereo(2.0) + stereo(1.0, 0))
    assert wait_for(lambda: len(on_disk(env, sid)[0]["recordings"][0].get("transcript") or []) == 1)  # a live line was saved
    aac = folder_of(env, sid) / "recording-1.aac"
    kill(env, reopen=False)
    size = aac.stat().st_size
    with open(aac, "ab") as f:
        f.write(b"\xff\xf1\x4c")
    long_ago = time.time() - 3600
    os.utime(aac, (long_ago, long_ago))
    env.open()
    # Nobody has sent anything for an hour: the recording is finished from what is on the disk.
    assert not env.app.streams.busy and patch(env, s, None).status_code == 404
    session, sidecar = on_disk(env, sid)
    rec = session["recordings"][0]
    assert rec["file"] == "recording-1.m4a" and 2900 <= rec["durationMs"] <= 3070 and not aac.exists()
    assert sidecar["streams"][rid]["state"] == "ended" and sidecar["streams"][rid]["closed"] == "idle"
    info = media.probe(folder_of(env, sid) / "recording-1.m4a")
    assert info.channels == 2 and info.duration_ms == pytest.approx(rec["durationMs"], abs=1) and size > 10_000
    # Its live line is still there until the job, queued at the start, has run.
    assert env.app.jobs.for_session(sid)[0]["recordingId"] == rid
    env.wait_jobs()
    body = phone_view(env, sid)
    assert body["transcriptModels"] == {rid: "fake-best"} and [j["status"] for j in body["jobs"]] == ["done"]


def test_a_server_stopped_in_good_order_resumes_at_the_exact_offset(env):
    s = start(env, channels=1)
    sound = pcm(3.0)
    part = len(sound) // 3
    send(env, s, sound[:part], piece=RATE // 2)
    env.close()
    env.open()
    assert look(env, s)["offset"] == part  # nothing to send again
    send(env, s, sound[part:], offset=part, piece=RATE // 2)
    done = end(env, s)
    assert 3000 <= done["durationMs"] <= 3110
    assert [r["file"] for r in on_disk(env, done["sessionId"])[0]["recordings"]] == ["recording-1.m4a"]


def test_jobs_wait_while_a_recording_streams_in(env):
    env.sync_with_audio()
    s = start(env)
    job = env.client.post("/api/v1/sessions/a1b2c3d4e5f6/transcribe", headers=env.auth, json={}).json()["jobs"][0]
    send(env, s, stereo(1.0))
    time.sleep(0.6)
    assert env.app.jobs.get(job["id"])["status"] == "queued"  # held back, as on the phone while it records
    end(env, s)
    env.wait_jobs()
    assert env.app.jobs.get(job["id"])["status"] == "done"
    assert phone_view(env, s["sessionId"])["transcriptModels"] == {s["recordingId"]: "fake-best"}


def test_deleting_a_session_lets_go_of_its_stream(env):
    s = start(env)
    send(env, s, stereo(0.5))
    assert env.ui("DELETE", f"/sessions/{s['sessionId']}").status_code == 200
    assert patch(env, s, None).status_code == 404 and not env.app.streams.busy
    assert list(env.library.iterdir()) == []


# --- the web UI's routes, and the phone's as they were -----------------------------------------


def test_the_web_ui_has_the_same_routes(env):
    body = {"format": "pcm_s16le", "sampleRate": RATE, "channels": 2, "source": "Browser microphone", "title": "Standup, Tuesday"}
    assert env.client.post("/ui/api/streams", json=body).status_code == 403  # a change needs the UI's header
    assert env.remote.post("/ui/api/streams", json=body, headers={"X-AudioCool": "1"}).status_code == 403  # and this computer
    r = env.ui("POST", "/streams", json=body)
    assert r.status_code == 201
    s = r.json()
    assert on_disk(env, s["sessionId"])[0]["title"] == "Standup, Tuesday"
    sound = stereo(1.0)
    r = env.ui("PATCH", f"/streams/{s['id']}?offset=0", content=sound)
    assert r.status_code == 200 and r.json()["offset"] == len(sound)
    assert env.ui("PATCH", f"/streams/{s['id']}?offset=0", content=sound).status_code == 409
    assert env.ui("GET", f"/streams/{s['id']}").json()["offset"] == len(sound)
    assert [x["id"] for x in env.ui("GET", "/streams").json()["streams"]] == [s["id"]]
    info = env.ui("GET", "/info").json()
    assert (info["streams"], info["liveModel"], info["remoteUi"], info["https"]) == (1, "Fake live", False, False)
    assert env.ui("POST", f"/streams/{s['id']}/notes", json={"mark": True}).status_code == 201
    assert env.ui("POST", f"/streams/{s['id']}/finalize").status_code == 200
    done = env.ui("POST", f"/streams/{s['id']}/end").json()
    assert done["sessionId"] == s["sessionId"] and 1000 <= done["durationMs"] <= 1070
    assert env.ui("GET", "/info").json()["streams"] == 0
    # The stream made through the web UI is the same stream to the phone API.
    assert env.client.post(f"/api/v1/streams/{s['id']}/end", headers=env.auth).json() == done


def test_the_phone_api_only_gains(env):
    ping = env.client.get("/api/v1/ping", headers=env.auth).json()
    assert set(ping) == {"app", "version", "name", "models", "summaries", "streams"}
    assert ping["version"] == "1.0" and ping["streams"] == {"formats": ["pcm_s16le"], "max": 4}
    s = start(env)
    send(env, s, stereo(1.0))
    # The phone's own calls work as they did while a stream runs...
    phone = env.sync_with_audio()
    r = env.client.post(f"/api/v1/sessions/{phone['id']}/transcribe", headers=env.auth, json={})
    assert r.status_code == 202 and set(r.json()["jobs"][0]) == {"id", "recordingId", "model", "status"}
    end(env, s)
    env.wait_jobs()
    # ...and a session a stream made reads like any other.
    listed = {x["id"]: x for x in env.client.get("/api/v1/sessions", headers=env.auth).json()["sessions"]}
    assert set(listed) == {phone["id"], s["sessionId"]}
    mine = listed[s["sessionId"]]
    assert set(mine) == {"id", "title", "createdAt", "updatedAt", "recordings"}
    assert mine["recordings"] == [{"id": s["recordingId"], "durationMs": mine["recordings"][0]["durationMs"], "transcribed": True, "model": "fake-best"}]
    body = phone_view(env, s["sessionId"])
    assert set(body) == {"session", "transcriptModels", "jobs"}
    assert set(body["session"]) == {"version", "id", "title", "createdAt", "updatedAt", "recordings", "notes"}
    assert set(body["session"]["recordings"][0]) == {"id", "file", "createdAt", "durationMs", "transcript", "transcriptModel"}
    assert set(body["jobs"][0]) == {"id", "recordingId", "model", "status", "progress", "error"}
    assert phone_view(env, phone["id"])["transcriptModels"] == {"r1": "fake-best"}
