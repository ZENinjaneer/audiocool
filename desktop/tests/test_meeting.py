"""A meeting recorded from a browser: a stream of two channels that says what they are (the
microphone of whoever records, and the meeting's sound) and brings the screen with it as single
pictures. The pictures are kept as they arrive and made into the reduced copy an imported video
gets; the screen is then read as an imported video's is. Every picture is drawn here
(standins.py), and the sound is tones: one pitch for each person.
"""

from __future__ import annotations

import io
import json

import numpy as np
import pytest
from PIL import Image

from audiocool_desktop import screen, screenread, streams
from conftest import PEOPLE, Env
from standins import meeting_frame
from test_streams import folder_of, kill, on_disk

ADA, GRACE, ALAN, BOT = PEOPLE[:4]
RATE = 16_000
ROLES = ["recorder", "meeting"]


def sound(*stretches, rate: int = RATE) -> bytes:
    """Two channels of 16-bit PCM, the microphone's first: ``(seconds, pitch on the microphone,
    pitch in the meeting)`` one after another, a pitch of None being silence."""
    out = []
    for seconds, mine, theirs in stretches:
        t = np.arange(int(rate * seconds)) / rate
        out.append(np.stack([0.3 * np.sin(2 * np.pi * f * t) if f else np.zeros(len(t)) for f in (mine, theirs)], axis=1))
    return (np.concatenate(out) * 32767).astype("<i2").tobytes()


def picture(image: np.ndarray, form: str = "JPEG", quality: int = 90) -> bytes:
    """A picture as a browser sends it: a frame of the screen, encoded."""
    out = io.BytesIO()
    Image.fromarray(image).save(out, form, quality=quality)
    return out.getvalue()


def shade(value: int, size=(160, 120)) -> bytes:
    """A plain grey picture, told from another by how light it is."""
    return picture(np.full((size[1], size[0], 3), value, np.uint8))


def shades(path) -> list[int]:
    """How light each frame of a kept copy is, to the nearest shade the tests draw."""
    return [round(float(image.mean()) / 20) * 20 for _, image in screen.frames(path)]


def start(env, **body) -> dict:
    r = env.client.post("/api/v1/streams", headers=env.auth,
                        json={"format": "pcm_s16le", "sampleRate": RATE, "channels": 2, "channelRoles": ROLES, "source": "Test meeting", **body})
    assert r.status_code == 201, r.text
    return r.json()


def send(env, stream: dict, data: bytes, offset: int) -> int:
    """Appends ``data`` a second at a time; returns the offset after it."""
    step = RATE * 4
    for i in range(0, len(data), step):
        r = env.client.patch(f"/api/v1/streams/{stream['id']}", headers=env.auth, params={"offset": offset}, content=data[i:i + step])
        assert r.status_code == 200, r.text
        offset += len(data[i:i + step])
    return offset


def frame(env, stream: dict, at: int, data: bytes):
    return env.client.post(f"/api/v1/streams/{stream['id']}/frames", headers=env.auth, params={"at": at}, content=data)


def kept(env, stream: dict, at: int, data: bytes) -> dict:
    r = frame(env, stream, at, data)
    assert r.status_code == 200, r.text
    return r.json()


def end(env, stream: dict) -> dict:
    r = env.client.post(f"/api/v1/streams/{stream['id']}/end", headers=env.auth)
    assert r.status_code == 200, r.text
    return r.json()


def record(env, stream: dict, schedule, pcm: bytes, form: str = "JPEG") -> None:
    """Sends a meeting as a browser does: the audio a second at a time, and with each second
    its two pictures. ``schedule`` is ``[(seconds, whose tile is marked), ...]``."""
    marked = [who for seconds, who in schedule for _ in range(int(seconds * 2))]
    drawn = {who: picture(meeting_frame(PEOPLE[:4], who), form) for who in set(marked)}
    offset = 0
    for second in range(len(pcm) // (RATE * 4)):
        offset = send(env, stream, pcm[second * RATE * 4:(second + 1) * RATE * 4], offset)
        for half in (0, 1):
            k = second * 2 + half
            if k < len(marked):
                assert kept(env, stream, k * 500, drawn[marked[k]])["kept"]


# --- the pictures, and the copy made of them ---------------------------------------------------


def test_a_meeting_sent_with_its_pictures_is_read_like_an_imported_video(env):
    # 80 s: Ada talks to 38 s and Grace from 40 to 78, both in the meeting. Nobody at the microphone.
    schedule = [(38, ADA), (2, None), (38, GRACE), (2, None)]
    s = start(env, title="Weekly sync")
    assert s["channelRoles"] == ROLES and s["picture"] == {"fps": 2, "maxBytes": 2 * 1024 * 1024, "maxWidth": 1920, "frames": 0}
    sid, rid = s["sessionId"], s["recordingId"]
    env.app.jobs.stop()  # to look at what the stream leaves before the jobs take it up
    record(env, s, schedule, sound((38, None, 300), (2, None, None), (38, None, 600), (2, None, None)))
    folder = folder_of(env, sid)
    # The pictures are on the disk as they arrive, beside the audio, and the stream says how many.
    assert (folder / "screen-1.frames").stat().st_size > 160 * 5000
    state = env.client.get(f"/api/v1/streams/{s['id']}", headers=env.auth).json()
    assert state["picture"]["frames"] == 160
    assert env.client.get("/api/v1/streams", headers=env.auth).json()["streams"][0]["frames"] == 160
    done = end(env, s)
    assert done["frames"] == 160 and 80_000 <= done["durationMs"] <= 80_100
    # One job is the phone's business, the transcription. The reading of the screen is queued behind it,
    # and the finding of the slides behind that: the reading of the screen makes the copy they are found in.
    assert [j["model"] for j in done["jobs"]] == ["fake-best"]
    assert [(j["kind"], j["status"]) for j in env.app.jobs.for_session(sid)] == [("transcribe", "queued"), ("screen", "queued"), ("slides", "queued")]
    assert sorted(p.name for p in folder.iterdir()) == ["audiocool-desktop.json", "notes.md", "recording-1.m4a", "screen-1.frames", "session.json"]
    env.app.jobs.start()
    env.wait_jobs()
    # The job made the copy an imported video gets, and the pictures it was made of are gone.
    assert sorted(p.name for p in folder.iterdir()) == ["audiocool-desktop.json", "notes.md", "recording-1.m4a", "screen-1.mp4", "session.json"]
    d = env.ui("GET", f"/sessions/{sid}").json()
    shown = d["who"]["screens"][rid]
    assert shown["kept"] == {"fps": 2, "width": 640, "height": 360, "frames": 160, "bytes": (folder / "screen-1.mp4").stat().st_size}
    assert on_disk(env, sid)[1]["screen"][rid]["source"] == {"codec": "jpeg", "width": 640, "height": 360, "fps": None, "pictures": 160}
    # Frame k is the picture k / 2 seconds in, as in a copy made of a video.
    detector = screenread.GoogleMeet()
    seen = {k: [tile.marked for tile in detector.tiles(image)] for k, image in screen.frames(folder / "screen-1.mp4")}
    assert sorted(seen) == list(range(160))
    assert seen[0] == seen[75] == [True, False, False, False] and seen[76] == seen[79] == seen[156] == [False] * 4 and seen[80] == seen[155] == [False, True, False, False]
    # It was read as an imported video's is, and the names on the tiles went to the speakers.
    assert [(j["kind"], j["status"]) for j in d["jobs"]] == [("transcribe", "done"), ("screen", "done"), ("slides", "done")]
    assert d["jobs"][1]["info"] == "4 tiles on the screen, 4 with a name read. The transcript's speakers were told apart by the screen. 2 of 2 voices point at a name."
    assert shown["read"]["detector"] == "google-meet" and shown["read"]["frames"] == shown["read"]["readFrames"] == 160
    assert [(t["name"], t["markedMs"], t["silentMs"]) for t in shown["read"]["tiles"]] == [(ADA, 38000, 0), (GRACE, 38000, 0), (ALAN, 0, 0), (BOT, 0, 0)]
    assert d["session"]["recordings"][0]["speakersFrom"] == "screen" and d["voiceNames"] == {"1000": ADA, "1001": GRACE}
    assert d["session"]["title"] == "Weekly sync"
    # The moments shown as evidence are cut out of that copy.
    moment = d["who"]["voices"]["1001"]["evidence"][0]["moments"][0]
    r = env.ui("GET", f"/sessions/{sid}/screen/{rid}/frame", params={"t": moment["t"], "box": ",".join(map(str, moment["box"]))})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"


@pytest.mark.parametrize("form", ["WEBP", "PNG"])
def test_pictures_can_be_webp_or_png_too(env, form):
    s = start(env)
    record(env, s, [(3, ADA), (3, GRACE)], sound((6, None, 300)), form)
    done = end(env, s)
    env.wait_jobs()
    folder = folder_of(env, done["sessionId"])
    info = on_disk(env, done["sessionId"])[1]["screen"][done["recordingId"]]
    assert (info["frames"], info["source"]["codec"], info["source"]["pictures"]) == (12, form.lower(), 12)
    detector = screenread.GoogleMeet()
    assert [[tile.marked for tile in detector.tiles(image)].index(True) for _, image in screen.frames(folder / "screen-1.mp4")] == [0] * 6 + [1] * 6


def test_one_picture_for_each_half_second_and_a_gap_shows_the_one_before(env):
    s = start(env)
    offset = send(env, s, sound((6, 300, None)), 0)
    assert kept(env, s, 0, shade(40)) == {"kept": True, "frames": 1, "at": 0}
    # A second picture of the same half second isn't kept, nor is one from before the last.
    assert kept(env, s, 499, shade(240)) == {"kept": False, "frames": 1, "at": 499}
    assert kept(env, s, 500, shade(80)) == {"kept": True, "frames": 2, "at": 500}
    assert kept(env, s, 20, shade(240))["kept"] is False
    # The answer to one got lost and it is sent again: it is there already.
    assert kept(env, s, 500, shade(80)) == {"kept": False, "frames": 2, "at": 500}
    # Nothing moved on the screen for a while (or the recording was paused: its clock stood still).
    assert kept(env, s, 2700, shade(120))["frames"] == 3
    assert kept(env, s, 3499, shade(160))["frames"] == 4
    assert offset == len(sound((6, 300, None)))
    done = end(env, s)
    env.wait_jobs()
    # Each picture is at the step its moment falls in, and the steps between show what was there.
    assert shades(folder_of(env, done["sessionId"]) / "screen-1.mp4") == [40, 80, 80, 80, 80, 120, 160]
    d = env.ui("GET", f"/sessions/{done['sessionId']}").json()
    assert d["jobs"][1]["info"] == "No meeting was found on the screen: it shows no layout this can read."


def test_what_the_frames_route_refuses(env):
    s = start(env)
    send(env, s, sound((3, 300, None)), 0)
    good = shade(40)
    for params, body, message in [
        ({}, good, "at is required"),
        ({"at": "soon"}, good, "whole number"),
        ({"at": -5}, good, "whole number"),
        ({"at": 0}, b"", "no body"),
        ({"at": 0}, b"not a picture at all" * 20, "JPEG, WebP or PNG"),
        ({"at": 0}, good[:200], "JPEG, WebP or PNG"),
        ({"at": 0}, picture(np.zeros((8, 4200, 3), np.uint8)), "4096 pixels"),
        ({"at": 0}, bytes(screen.MAX_PICTURE_BYTES + 1), "too large"),
    ]:
        r = env.client.post(f"/api/v1/streams/{s['id']}/frames", headers=env.auth, params=params, content=body)
        assert r.status_code == 400 and message in r.json()["error"], (params, r.text)
    # A picture can't be from later than the audio that has arrived (give or take two seconds):
    # the answer says how far that has got, and the picture is welcome once it has got there.
    r = frame(env, s, 3000 + streams.PICTURE_AHEAD_MS + 1, good)
    assert r.status_code == 409 and r.json()["durationMs"] == 3000 and "audio" in r.json()["error"]
    assert kept(env, s, 3000 + streams.PICTURE_AHEAD_MS, good)["kept"]
    assert env.client.get(f"/api/v1/streams/{s['id']}", headers=env.auth).json()["picture"]["frames"] == 1
    # No pairing code, no picture; and none for a stream that isn't there or has ended.
    assert env.client.post(f"/api/v1/streams/{s['id']}/frames?at=0", content=good).status_code == 401
    assert env.remote.post(f"/api/v1/streams/{s['id']}/frames?at=0", content=good).status_code == 401
    assert frame(env, {"id": "nosuchstream"}, 0, good).status_code == 404
    end(env, s)
    assert frame(env, s, 2000, good).status_code == 404


def test_a_stream_that_only_ever_got_a_picture_leaves_nothing(env):
    s = start(env)
    assert kept(env, s, 0, shade(40))["kept"]
    done = end(env, s)
    assert done["discarded"] and done["frames"] == 0 and done["jobs"] == []
    assert env.app.library.entries() == [] and list(env.library.iterdir()) == []
    # With a note made meanwhile the session stays, without the pictures of a recording that isn't one.
    s = start(env)
    kept(env, s, 0, shade(40))
    env.client.post(f"/api/v1/streams/{s['id']}/notes", headers=env.auth, json={"text": "nobody came"})
    assert end(env, s)["discarded"]
    assert sorted(p.name for p in folder_of(env, s["sessionId"]).iterdir()) == ["audiocool-desktop.json", "notes.md", "session.json"]


def test_pictures_are_not_kept_when_keeping_the_picture_is_switched_off(env):
    assert env.ui("PUT", "/settings", json={"keepScreen": False}).json()["keepScreen"] is False
    s = start(env)
    assert s["picture"] is None  # a sender needn't send any
    send(env, s, sound((2, 300, None)), 0)
    assert kept(env, s, 0, shade(40)) == {"kept": False, "frames": 0, "at": 0}
    done = end(env, s)
    env.wait_jobs()
    assert done["frames"] == 0 and [j["kind"] for j in env.app.jobs.for_session(done["sessionId"])] == ["transcribe"]
    assert sorted(p.name for p in folder_of(env, done["sessionId"]).iterdir()) == ["audiocool-desktop.json", "notes.md", "recording-1.m4a", "session.json"]


def test_the_web_ui_has_the_frames_route_too(env):
    r = env.ui("POST", "/streams", json={"format": "pcm_s16le", "sampleRate": RATE, "channels": 2, "channelRoles": ROLES, "source": "Browser: a meeting on screen"})
    assert r.status_code == 201
    s = r.json()
    assert env.ui("PATCH", f"/streams/{s['id']}?offset=0", content=sound((2, 300, None))).status_code == 200
    assert env.client.post(f"/ui/api/streams/{s['id']}/frames?at=0", content=shade(40)).status_code == 403  # a change needs the UI's header
    assert env.remote.post(f"/ui/api/streams/{s['id']}/frames?at=0", content=shade(40), headers={"X-AudioCool": "1"}).status_code == 403
    r = env.ui("POST", f"/streams/{s['id']}/frames?at=0", content=shade(40))
    assert r.status_code == 200 and r.json() == {"kept": True, "frames": 1, "at": 0}
    assert env.ui("POST", f"/streams/{s['id']}/frames?at=9000", content=shade(40)).status_code == 409
    # The session's page is told of the stream while it runs: what its channels are, and its pictures.
    live = env.ui("GET", f"/sessions/{s['sessionId']}").json()["summary"]["streams"][0]
    assert (live["channelRoles"], live["frames"], live["source"]) == (ROLES, 1, "Browser: a meeting on screen")
    done = env.ui("POST", f"/streams/{s['id']}/end").json()
    assert done["frames"] == 1
    env.wait_jobs()
    assert (folder_of(env, done["sessionId"]) / "screen-1.mp4").is_file()


# --- a server that stops in the middle ---------------------------------------------------------


def test_a_killed_servers_stream_keeps_its_pictures(env):
    s = start(env)
    sid = s["sessionId"]
    pcm = sound((8, 300, None))
    half = len(pcm) // 2
    send(env, s, pcm[:half], 0)
    for k in range(6):
        assert kept(env, s, k * 500, shade(20 + 20 * k))["kept"]
    pictures = folder_of(env, sid) / "screen-1.frames"
    whole = pictures.stat().st_size
    kill(env, reopen=False)
    with open(pictures, "ab") as f:
        f.write(pictures.read_bytes()[:300])  # ...killed in the middle of writing down a seventh
    env.open()
    # The stream is there again with the six it had answered for; the half of one is cut off.
    state = env.client.get(f"/api/v1/streams/{s['id']}", headers=env.auth).json()
    assert state["picture"]["frames"] == 6 and state["channelRoles"] == ROLES and pictures.stat().st_size == whole
    # Its sender, who knows nothing of it, sends on: a picture it had sent isn't taken twice...
    assert kept(env, s, 2500, shade(240)) == {"kept": False, "frames": 6, "at": 2500}
    # ...and the audio is taken up where the disk says (test_streams.py), with the pictures that follow.
    r = env.client.patch(f"/api/v1/streams/{s['id']}", headers=env.auth, params={"offset": half}, content=pcm[half:half + RATE * 4])
    assert r.status_code == 409
    send(env, s, pcm[r.json()["offset"]:], r.json()["offset"])
    for k in range(6, 12):
        assert kept(env, s, k * 500, shade(20 + 20 * k))["kept"]
    done = end(env, s)
    assert done["frames"] == 12
    env.wait_jobs()
    folder = folder_of(env, sid)
    assert shades(folder / "screen-1.mp4") == [20 + 20 * k for k in range(12)] and not pictures.exists()
    assert on_disk(env, sid)[1]["streams"][done["recordingId"]]["channelRoles"] == ROLES


def test_a_server_stopped_in_good_order_and_one_whose_sender_never_returns(env):
    import os
    import time

    s = start(env)
    send(env, s, sound((2, 300, None)), 0)
    kept(env, s, 0, shade(40))
    env.close()
    env.open()
    assert kept(env, s, 500, shade(80)) == {"kept": True, "frames": 2, "at": 500}
    # Killed now, and nobody comes back for an hour: the recording is finished at the next start
    # from what is on the disk, pictures and all.
    aac = folder_of(env, s["sessionId"]) / "recording-1.aac"
    kill(env, reopen=False)
    long_ago = time.time() - 3600
    os.utime(aac, (long_ago, long_ago))
    env.open()
    assert not env.app.streams.busy
    env.wait_jobs()
    folder = folder_of(env, s["sessionId"])
    assert shades(folder / "screen-1.mp4") == [40, 80] and not (folder / "screen-1.frames").exists()
    assert [(j["kind"], j["status"]) for j in env.app.jobs.for_session(s["sessionId"])] == [("transcribe", "done"), ("screen", "done"), ("slides", "done")]


def test_a_job_stopped_while_the_copy_is_made_starts_over(env):
    s = start(env)
    send(env, s, sound((3, 300, None)), 0)
    for k in range(6):
        kept(env, s, k * 500, shade(40 + 20 * k))
    env.app.jobs.stop()
    done = end(env, s)
    entry = env.app.library.get(done["sessionId"])
    rec = entry.session["recordings"][0]
    # Cancelled half way: no copy, nothing noted, and the pictures still there to make it of.
    with pytest.raises(screen.Cancelled):
        env.app.keep_picture(entry, rec, lambda f, phase=None: None, lambda: True)
    assert sorted(p.name for p in entry.folder.iterdir()) == ["audiocool-desktop.json", "notes.md", "recording-1.m4a", "screen-1.frames", "session.json"]
    assert "screen" not in env.app.library.get(done["sessionId"]).sidecar
    env.app.jobs.start()
    env.wait_jobs()
    assert shades(entry.folder / "screen-1.mp4") == [40 + 20 * k for k in range(6)]
    # "Work out who is who again" reads the copy again; there is nothing left to make it of.
    assert [j["kind"] for j in env.ui("POST", f"/sessions/{done['sessionId']}/who").json()["jobs"]] == ["screen"]
    env.wait_jobs()
    assert [j["status"] for j in env.app.jobs.for_session(done["sessionId"])] == ["done", "done", "done", "done"]


def test_a_session_deleted_while_its_pictures_arrive(env):
    s = start(env)
    send(env, s, sound((1, 300, None)), 0)
    kept(env, s, 0, shade(40))
    assert env.ui("DELETE", f"/sessions/{s['sessionId']}").status_code == 200
    assert frame(env, s, 500, shade(80)).status_code == 404 and list(env.library.iterdir()) == []


# --- what the channels are ---------------------------------------------------------------------


def test_what_the_channels_are_stays_with_the_recording(env):
    s = start(env, channelRoles=["meeting", "recorder"])  # the other way round is as good
    sid, rid = s["sessionId"], s["recordingId"]
    assert s["channelRoles"] == ["meeting", "recorder"]
    assert on_disk(env, sid)[1]["streams"][rid]["channelRoles"] == ["meeting", "recorder"]
    assert env.client.get("/api/v1/streams", headers=env.auth).json()["streams"][0]["channelRoles"] == ["meeting", "recorder"]
    send(env, s, sound((2, 300, 600)), 0)
    end(env, s)
    env.wait_jobs()
    # It is the desktop's own knowledge: in its sidecar, and told to the page; the phone's shapes don't change.
    assert on_disk(env, sid)[1]["streams"][rid]["channelRoles"] == ["meeting", "recorder"]
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert d["summary"]["recordings"][0]["channelRoles"] == ["meeting", "recorder"]
    assert env.app.library.get(sid).channel_roles(rid) == ["meeting", "recorder"]
    body = env.client.get(f"/api/v1/sessions/{sid}", headers=env.auth).json()
    assert set(body["session"]["recordings"][0]) == {"id", "file", "createdAt", "durationMs", "transcript", "transcriptModel"}
    # A stream that says nothing about its channels is a recording of whatever they are.
    plain = start(env, channelRoles=None)
    assert plain["channelRoles"] is None and "channelRoles" not in on_disk(env, plain["sessionId"])[1]["streams"][plain["recordingId"]]
    send(env, plain, sound((1, 300, 600)), 0)
    end(env, plain)
    assert env.ui("GET", f"/sessions/{plain['sessionId']}").json()["summary"]["recordings"][0]["channelRoles"] is None
    for roles, channels in ((["recorder", "meeting"], 1), (["recorder"], 2), (["recorder", "recorder"], 2), (["me", "them"], 2), ("recorder,meeting", 2), ([1, 2], 2)):
        r = env.client.post("/api/v1/streams", headers=env.auth, json={"sampleRate": RATE, "channels": channels, "channelRoles": roles})
        assert r.status_code == 400 and "channelRoles" in r.json()["error"], (roles, r.text)
