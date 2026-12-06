"""Importing audio and video files as sessions: how each kind of file is stored, the session it
makes, and the routes (phone API and web UI). Every file here is made in the test."""

from __future__ import annotations

import errno
import io
import json
import os
import re
import threading
import wave
import zipfile
from pathlib import Path

import av
import numpy as np
import pytest
from av.stream import Disposition

from audiocool_desktop import audio, media, server
from audiocool_desktop.library import SIDECAR
from audiocool_desktop.sessionfmt import BadInput
from conftest import T0, aac_bytes, phone_session, tone
from test_audio import dominant_hz

RATE = 48_000


def tones(seconds: float, freqs=(440.0, 660.0), sr: int = RATE) -> np.ndarray:
    """A different tone in each channel, so the channels can be told apart afterwards."""
    return np.stack([tone(seconds, f, sr) for f in freqs])


def write_wav(path, samples: np.ndarray, sr: int = RATE):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(samples.shape[0])
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((samples.T * 32767).astype("<i2").tobytes())
    return path


def write_media(path, samples: np.ndarray | None, sr: int = RATE, codec: str = "aac", fmt: str | None = None,
                video: bool = False, cover: bool = False, created: str | None = None, delay: float = 0.0):
    """A small file made with PyAV: ``samples`` (channels x n) in ``codec``, with a video track or
    cover art if asked, the audio starting ``delay`` seconds in. No samples makes a file without audio."""
    with av.open(str(path), "w", format=fmt) as out:
        if created:
            out.metadata["creation_time"] = created
        picture = None
        if video or cover:
            picture = out.add_stream("mjpeg" if cover else "mpeg4", rate=5)
            picture.width, picture.height, picture.pix_fmt = 32, 32, "yuvj420p" if cover else "yuv420p"
            if cover:
                picture.disposition = Disposition.attached_pic
        if samples is not None:
            layout = "stereo" if samples.shape[0] == 2 else "mono"
            sound = out.add_stream(codec, rate=sr)
            sound.layout = layout
            for i in range(0, samples.shape[1], 4096):
                frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(samples[:, i:i + 4096]), format="fltp", layout=layout)
                frame.sample_rate, frame.pts = sr, i + int(delay * sr)
                for packet in sound.encode(frame):
                    out.mux(packet)
            for packet in sound.encode(None):
                out.mux(packet)
        if picture is not None:
            seconds = samples.shape[1] / sr if samples is not None else 1.0
            for i in range(1 if cover else int(5 * seconds)):
                image = np.full((32, 32, 3), 40 * i % 255, np.uint8)
                for packet in picture.encode(av.VideoFrame.from_ndarray(image, format="rgb24")):
                    out.mux(packet)
            for packet in picture.encode(None):
                out.mux(packet)
    return path


def decoded(path) -> tuple[np.ndarray, int]:
    """A stored recording's audio as (channels, samples), and its sample rate."""
    with av.open(str(path)) as c:
        stream = c.streams.audio[0]
        assert stream.codec_context.name == "aac"
        return np.concatenate([f.to_ndarray() for f in c.decode(stream)], axis=1), stream.codec_context.sample_rate


def packets(path) -> list[bytes]:
    """A file's audio packets: what the encoder made, whatever container they are in."""
    with av.open(str(path)) as c:
        return [bytes(p) for p in c.demux(c.streams.audio[0]) if p.size]


def send(env, data: bytes, name: str, **params):
    """Uploads a file through the phone API."""
    return env.client.post("/api/v1/imports", params={"name": name, **params}, headers=env.auth, content=data)


def imported(env, response):
    assert response.status_code == 201, response.text
    return env.app.library.require(response.json()["id"])


def assert_no_leftovers(env) -> None:
    assert not [p for p in env.library.rglob("*") if p.name.startswith(".")]


# --- how each kind of file is stored -----------------------------------------------------------


def test_stereo_m4a_is_stored_byte_for_byte(env):
    src = write_media(env.tmp / "Standup 30 Nov.m4a", tones(2.0), created="2026-11-30T15:04:05.000000Z")
    data = src.read_bytes()
    r = send(env, data, "Standup 30 Nov.m4a", transcribe=0)
    body = r.json()
    entry = imported(env, r)
    assert body == {"id": entry.id, "title": "Standup 30 Nov", "created": True, "jobs": []}
    assert re.fullmatch(r"[0-9a-f]{12}", entry.id)  # like the phone's ids
    stored = entry.folder / "recording-1.m4a"
    assert stored.read_bytes() == data
    x, sr = decoded(stored)
    assert x.shape[0] == 2 and sr == RATE
    assert abs(dominant_hz(x[0], sr) - 440) < 3 and abs(dominant_hz(x[1], sr) - 660) < 3
    # Recognition is as before: the speech models get one channel, the mix of both.
    mono = audio.decode(stored)
    spectrum = np.abs(np.fft.rfft(mono[4000:20_000]))  # one second, so a bin is 1 Hz
    assert mono.ndim == 1 and abs(len(mono) / 16_000 - 2.0) < 0.05
    assert sorted(np.argsort(spectrum)[-2:].tolist()) == [440, 660]

    # The session is what the phone would have sent: its fields and no others, one recording, no notes.
    created = 1796051045000  # the container's creation time
    session = json.loads((entry.folder / "session.json").read_text())
    (rec,) = session["recordings"]
    assert list(session) == list(phone_session()) and set(rec) == set(phone_session()["recordings"][0])
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}_" + entry.id, entry.folder.name)
    assert (session["title"], session["createdAt"], session["notes"]) == ("Standup 30 Nov", created, [])
    assert session["updatedAt"] >= created
    assert (rec["file"], rec["createdAt"]) == ("recording-1.m4a", created) and abs(rec["durationMs"] - 2000) <= 30

    # What the desktop knows about the import is in the sidecar.
    sidecar = json.loads((entry.folder / SIDECAR).read_text())
    imp = sidecar["import"]
    assert imp.pop("importedAt") >= created
    assert imp == {
        "name": "Standup 30 Nov.m4a", "sha256": media.sha256(src), "size": len(data), "stored": "copied",
        "channels": 2, "sampleRate": RATE,
        "source": {"container": "mov,mp4,m4a,3gp,3g2,mj2", "codec": "aac", "channels": 2, "sampleRate": RATE},
    }
    assert sidecar["audio"] == {"recording-1.m4a": {"size": len(data), "durationMs": rec["durationMs"]}}
    assert_no_leftovers(env)


def test_stereo_wav_is_encoded_and_keeps_its_channels_and_length(env):
    src = write_wav(env.tmp / "interview.wav", tones(3.0))
    entry = imported(env, send(env, src.read_bytes(), "interview.wav", transcribe=0))
    stored = entry.folder / "recording-1.m4a"
    with av.open(str(stored)) as c:
        assert c.format.name == "mov,mp4,m4a,3gp,3g2,mj2" and c.metadata["major_brand"] == "M4A "
    x, sr = decoded(stored)
    assert x.shape[0] == 2 and sr == RATE
    assert abs(x.shape[1] / sr - 3.0) < 0.03
    assert abs(dominant_hz(x[0], sr) - 440) < 3 and abs(dominant_hz(x[1], sr) - 660) < 3  # left is still left
    assert abs(entry.session["recordings"][0]["durationMs"] - 3000) <= 30
    imp = entry.sidecar["import"]
    assert (imp["stored"], imp["channels"], imp["sampleRate"]) == ("encoded", 2, RATE)
    assert imp["source"] == {"container": "wav", "codec": "pcm_s16le", "channels": 2, "sampleRate": RATE}
    assert_no_leftovers(env)


@pytest.mark.parametrize("ext", ["mkv", "mp4", "ts"])
def test_video_with_an_aac_track_is_copied_without_encoding_again(env, ext):
    src = write_media(env.tmp / f"screen.{ext}", tones(2.0), video=True)
    entry = imported(env, send(env, src.read_bytes(), f"screen.{ext}", transcribe=0))
    stored = entry.folder / "recording-1.m4a"
    # The same AAC frames, bit for bit (a transport stream wraps each in a 7-byte ADTS header).
    assert packets(stored) == [p[7:] if ext == "ts" else p for p in packets(src)]
    with av.open(str(stored)) as c:
        assert [s.type for s in c.streams] == ["audio"]  # the picture stays behind
    x, sr = decoded(stored)
    assert x.shape[0] == 2 and abs(dominant_hz(x[0], sr) - 440) < 3 and abs(dominant_hz(x[1], sr) - 660) < 3
    assert entry.sidecar["import"]["stored"] == "remuxed" and entry.sidecar["import"]["channels"] == 2
    assert abs(entry.session["recordings"][0]["durationMs"] - 2000) <= 60


def test_an_audio_track_that_starts_late_is_copied_to_start_at_zero(env):
    src = write_media(env.tmp / "late.mkv", tones(2.0), video=True, delay=3.0)
    entry, _ = env.app.library.import_media(src)
    stored = entry.folder / "recording-1.m4a"
    assert packets(stored) == packets(src) and entry.sidecar["import"]["stored"] == "remuxed"
    assert abs(entry.session["recordings"][0]["durationMs"] - 2000) <= 60
    assert abs(len(audio.decode(stored)) / 16_000 - 2.0) < 0.06  # no three seconds of nothing in front


def test_bare_adts_file_is_kept_as_it_is(env):
    data = aac_bytes(env.tmp, 2.0, "aac")
    entry = imported(env, send(env, data, "memo.aac", transcribe=0))
    assert [r["file"] for r in entry.session["recordings"]] == ["recording-1.aac"]
    assert (entry.folder / "recording-1.aac").read_bytes() == data
    assert entry.sidecar["import"]["stored"] == "copied" and entry.sidecar["import"]["channels"] == 1


@pytest.mark.parametrize("ext,codec,rate", [("mp3", "mp3", 44_100), ("flac", "flac", RATE), ("ogg", "libopus", RATE), ("webm", "libopus", RATE)])
def test_other_formats_are_encoded_with_their_channels(env, ext, codec, rate):
    src = write_media(env.tmp / f"clip.{ext}", tones(2.0, sr=rate), sr=rate, codec=codec)
    entry, created = env.app.library.import_media(src)
    x, sr = decoded(entry.folder / "recording-1.m4a")
    assert created and x.shape[0] == 2 and sr == rate
    assert abs(dominant_hz(x[0], sr) - 440) < 3 and abs(dominant_hz(x[1], sr) - 660) < 3
    assert entry.sidecar["import"]["stored"] == "encoded"
    assert abs(entry.session["recordings"][0]["durationMs"] - 2000) <= 60


def test_more_than_two_channels_are_mixed_down_to_stereo(env):
    src = write_wav(env.tmp / "surround.wav", tones(2.0, (300, 400, 500, 600, 700, 800)))
    entry, _ = env.app.library.import_media(src)
    x, sr = decoded(entry.folder / "recording-1.m4a")
    assert x.shape[0] == 2
    assert abs(dominant_hz(x[0], sr) - 300) < 3 and abs(dominant_hz(x[1], sr) - 400) < 3  # front left and right lead
    imp = entry.sidecar["import"]
    assert imp["channels"] == 2 and imp["source"]["channels"] == 6


@pytest.mark.parametrize("rate,channels,kept", [(96_000, 2, 48_000), (37_800, 2, 44_100), (8_000, 1, 8_000)])
def test_encoding_uses_a_sample_rate_aac_has(tmp_path, rate, channels, kept):
    src = write_wav(tmp_path / "in.wav", tones(2.0, (440.0, 660.0)[:channels], sr=rate), rate)
    name, how = media.store(src, tmp_path, media.probe(src))
    info = media.probe(tmp_path / name)
    assert (name, how) == ("recording-1.m4a", "encoded")
    assert (info.codec, info.channels, info.sample_rate) == ("aac", channels, kept)
    assert abs(info.duration_ms - 2000) <= 30


def test_what_probing_decides(tmp_path):
    plain = media.probe(write_media(tmp_path / "a.m4a", tones(1.0), created="2026-11-30T15:04:05.000000Z"))
    assert (plain.codec, plain.channels, plain.sample_rate, plain.duration_ms) == ("aac", 2, RATE, 1000)
    assert plain.created_ms == 1796051045000 and plain.mp4 and plain.audio_only
    assert media.plan(plain) == ("copied", "recording-1.m4a")
    # Cover art is a picture, not a video: the file is still only audio.
    cover = media.probe(write_media(tmp_path / "cover.m4a", tones(1.0), fmt="mp4", cover=True))
    assert cover.audio_only and media.plan(cover) == ("copied", "recording-1.m4a")
    # QuickTime is the same family as MP4, but a .mov isn't an .m4a.
    mov = media.probe(write_media(tmp_path / "a.mov", tones(1.0)))
    assert not mov.mp4 and media.plan(mov) == ("remuxed", "recording-1.m4a")
    assert media.plan(media.probe(write_media(tmp_path / "v.mp4", tones(1.0), video=True))) == ("remuxed", "recording-1.m4a")
    # A clock that was never set is not a date.
    for nonsense in ("1970-01-01T00:00:10.000000Z", "2200-01-01T00:00:00.000000Z", "yesterday"):
        assert media.probe(write_media(tmp_path / "odd.mka", tones(1.0), created=nonsense)).created_ms is None
    with pytest.raises(BadInput, match="no audio"):
        media.probe(write_media(tmp_path / "silent.mp4", None, video=True))
    (tmp_path / "junk.m4a").write_bytes(os.urandom(4000))
    with pytest.raises(BadInput, match="isn't an audio or video file"):
        media.probe(tmp_path / "junk.m4a")


def test_titles_come_from_file_names():
    assert media.title_of("Standup 30 Nov.m4a") == "Standup 30 Nov"
    assert media.title_of("talk.final.MP3") == "talk.final"
    assert media.title_of("Meeting with J. Smith") == "Meeting with J. Smith"  # not an extension
    assert media.title_of("  spaced   out .wav") == "spaced out"
    assert media.title_of(".m4a") == "Untitled"
    assert media.file_name("C:\\Users\\k\\Recordings\\a b.m4a") == "a b.m4a"
    assert media.file_name("../../etc/pass\x00wd.wav") == "passwd.wav"


def test_audio_that_cant_be_copied_as_it_is_gets_encoded(env, monkeypatch):
    def refuse(src, dst):
        raise av.error.InvalidDataError(1, "timestamps an MP4 can't hold")

    monkeypatch.setattr(media, "_copy_stream", refuse)
    src = write_media(env.tmp / "clip.mkv", tones(2.0), video=True)
    entry, _ = env.app.library.import_media(src)
    x, sr = decoded(entry.folder / "recording-1.m4a")
    assert x.shape[0] == 2 and abs(x.shape[1] / sr - 2.0) < 0.06
    assert entry.sidecar["import"]["stored"] == "encoded"


def test_an_upload_that_is_on_another_disk_is_copied_not_moved(tmp_path, monkeypatch):
    src = write_media(tmp_path / "upload.part", tones(1.0), fmt="ipod")
    data, rename = src.read_bytes(), os.replace

    def across_disks(a, b):
        if Path(a) == src:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        rename(a, b)

    monkeypatch.setattr(media.os, "replace", across_disks)
    (tmp_path / "session").mkdir()
    assert media.store(src, tmp_path / "session", media.probe(src), move=True) == ("recording-1.m4a", "copied")
    assert (tmp_path / "session" / "recording-1.m4a").read_bytes() == data
    assert [p.name for p in (tmp_path / "session").iterdir()] == ["recording-1.m4a"]


# --- the session an import makes ---------------------------------------------------------------


def test_the_same_file_twice_is_one_session(env):
    src = write_wav(env.tmp / "a.wav", tones(2.0))
    first = send(env, src.read_bytes(), "a.wav", transcribe=0)
    assert first.status_code == 201
    again = send(env, src.read_bytes(), "renamed.wav")  # the bytes decide, not the name
    assert again.status_code == 200
    assert again.json() == {"id": first.json()["id"], "title": "a", "created": False, "jobs": []}
    # ...by any way in.
    r = env.ui("POST", "/import/path", json={"path": str(src)})
    assert r.status_code == 200 and r.json()["id"] == first.json()["id"]
    r = env.ui("POST", "/import/media", params={"name": "a.wav"}, content=src.read_bytes())
    assert r.status_code == 200 and r.json()["created"] is False
    assert [s["id"] for s in env.ui("GET", "/sessions").json()["sessions"]] == [first.json()["id"]]
    assert len([p for p in env.library.iterdir() if p.is_dir()]) == 1
    assert env.app.jobs.all() == []  # the session is left as it was
    # A session that was deleted can be imported again.
    env.ui("DELETE", f"/sessions/{first.json()['id']}")
    assert send(env, src.read_bytes(), "a.wav", transcribe=0).status_code == 201
    assert_no_leftovers(env)


def test_a_damaged_import_record_doesnt_get_in_the_way(env):
    env.sync_with_audio()
    folder = next(env.library.glob("*_a1b2c3d4e5f6"))
    (folder / SIDECAR).write_text(json.dumps({"import": "not what the desktop wrote"}))
    env.app.library.refresh(force=True)
    assert send(env, aac_bytes(env.tmp, 3.0), "other.m4a", transcribe=0).status_code == 201
    assert len(env.ui("GET", "/sessions").json()["sessions"]) == 2


def test_the_same_file_sent_twice_at_once_is_still_one_session(env):
    src = write_wav(env.tmp / "a.wav", tones(2.0))
    results = []
    threads = [threading.Thread(target=lambda: results.append(env.app.library.import_media(src))) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert len(results) == 4 and len({entry.id for entry, _ in results}) == 1
    assert sorted(created for _, created in results) == [False, False, False, True]
    assert len([p for p in env.library.iterdir() if p.is_dir()]) == 1


def test_the_date_is_the_medias_own_else_the_files(env):
    lib = env.app.library
    # No date in a wav: the file's modification time.
    src = write_wav(env.tmp / "undated.wav", tones(2.0))
    os.utime(src, (T0 / 1000, T0 / 1000))
    entry, _ = lib.import_media(src)
    assert entry.session["createdAt"] == T0 == entry.session["recordings"][0]["createdAt"]
    assert entry.folder.name.endswith(f"_{entry.id}") and src.exists()
    # An upload has no modification time, so the sender says (the web UI does); else it is now.
    data = write_wav(env.tmp / "other.wav", tones(2.0, (500.0, 700.0))).read_bytes()
    entry = imported(env, send(env, data, "other.wav", modified=T0 + 5000, transcribe=0))
    assert entry.session["createdAt"] == T0 + 5000
    # The container's creation time comes first.
    dated = write_media(env.tmp / "dated.m4a", tones(2.0), created="2026-11-30T15:04:05.000000Z").read_bytes()
    entry = imported(env, send(env, dated, "dated.m4a", modified=T0, transcribe=0))
    assert entry.session["createdAt"] == 1796051045000
    for bad in ("soon", "-5", "9" * 20):
        assert send(env, dated, "dated.m4a", modified=bad).status_code == 400


def test_a_file_without_audio_is_bad_input(env):
    silent = write_media(env.tmp / "silent.mp4", None, video=True).read_bytes()
    r = send(env, silent, "silent.mp4")
    assert r.status_code == 400 and r.json() == {"error": "that file has no audio"}
    r = env.ui("POST", "/import/media", params={"name": "silent.mp4"}, content=silent)
    assert r.status_code == 400 and "no audio" in r.json()["error"]
    r = env.ui("POST", "/import/path", json={"path": str(env.tmp / "silent.mp4")})
    assert r.status_code == 400 and "no audio" in r.json()["error"]
    # Not media at all, nothing at all, and no name.
    assert send(env, b"these are not the bytes of a recording", "notes.txt").status_code == 400
    assert send(env, b"", "empty.m4a").status_code == 400
    r = env.client.post("/api/v1/imports", headers=env.auth, content=silent)
    assert r.status_code == 400 and "name" in r.json()["error"]
    assert send(env, silent, "silent.mp4", transcribe="maybe").status_code == 400
    assert env.ui("GET", "/sessions").json()["sessions"] == []
    assert list(env.library.iterdir()) == []  # no folder, no partial file


def test_a_list_of_other_files_is_not_media(env):
    """FFmpeg also reads playlists and concat scripts, which name files for it to open."""
    env.sync_with_audio()
    folder = next(env.library.glob("*_a1b2c3d4e5f6"))
    script = f"ffconcat version 1.0\nfile '{folder.name}/recording-1.m4a'\n".encode()
    r = send(env, script, "meeting.m4a")  # arrives in the library folder, where that path leads to audio
    assert r.status_code == 400 and "list of other files" in r.json()["error"]
    playlist = env.tmp / "meeting.m3u8"
    playlist.write_text(f"#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:2.0,\n{folder}/recording-1.m4a\n#EXT-X-ENDLIST\n")
    r = env.ui("POST", "/import/path", json={"path": str(playlist)})
    assert r.status_code == 400 and "list of other files" in r.json()["error"]
    assert [e.id for e in env.app.library.entries()] == ["a1b2c3d4e5f6"]
    assert_no_leftovers(env)


def test_a_failed_conversion_leaves_nothing_behind(env):
    empty = write_wav(env.tmp / "empty.wav", tones(0.0))  # a header and no samples
    r = send(env, empty.read_bytes(), "empty.wav")
    assert r.status_code == 400 and "empty" in r.json()["error"]
    assert list(env.library.iterdir()) == []


# --- the routes --------------------------------------------------------------------------------


def test_the_api_route_needs_the_pairing_code(env):
    data = aac_bytes(env.tmp, 2.0)
    for headers in ({}, {"Authorization": "Bearer WRONG123"}):
        r = env.client.post("/api/v1/imports", params={"name": "a.m4a"}, headers=headers, content=data)
        assert r.status_code == 401 and r.json() == {"error": "missing or wrong pairing code"}
    assert list(env.library.iterdir()) == []
    # With the code, from another device on the LAN.
    r = env.remote.post("/api/v1/imports", params={"name": "a.m4a", "transcribe": 0}, headers=env.auth, content=data)
    assert r.status_code == 201


def test_the_web_ui_routes_refuse_other_machines(env):
    data = aac_bytes(env.tmp, 2.0)
    (env.tmp / "a.m4a").write_bytes(data)
    r = env.remote.post("/ui/api/import/media", params={"name": "a.m4a"}, headers={"X-AudioCool": "1", **env.auth}, content=data)
    assert r.status_code == 403 and "only opens on this computer" in r.text
    r = env.remote.post("/ui/api/import/path", headers={"X-AudioCool": "1", **env.auth}, json={"path": str(env.tmp / "a.m4a")})
    assert r.status_code == 403
    # ...and a page on another site, which can't send the header.
    r = env.client.post("/ui/api/import/media", params={"name": "a.m4a"}, content=data)
    assert r.status_code == 403 and r.json() == {"error": "missing X-AudioCool header"}
    assert list(env.library.iterdir()) == []
    assert env.ui("POST", "/import/media", params={"name": "a.m4a", "transcribe": 0}, content=data).status_code == 201


def test_an_import_is_transcribed_unless_told_not_to(env):
    r = send(env, aac_bytes(env.tmp, 2.0), "talk.m4a")
    entry = imported(env, r)
    (job,) = r.json()["jobs"]
    (rec,) = entry.session["recordings"]
    assert set(job) == {"id", "recordingId", "model", "status"}
    assert (job["recordingId"], job["model"]) == (rec["id"], "fake-best") and job["status"] in ("queued", "running")
    env.wait_jobs()
    assert env.engines[0].calls == [str(entry.folder / "recording-1.m4a")]
    body = env.client.get(f"/api/v1/sessions/{entry.id}", headers=env.auth).json()
    assert body["transcriptModels"] == {rec["id"]: "fake-best"}
    assert [j["status"] for j in body["jobs"]] == ["done"]
    # Told not to: nothing is queued, by upload or by path.
    r = send(env, aac_bytes(env.tmp, 3.0), "quiet.m4a", transcribe=0)
    assert imported(env, r) and r.json()["jobs"] == []
    (env.tmp / "also quiet.m4a").write_bytes(aac_bytes(env.tmp, 4.0))
    r = env.ui("POST", "/import/path", json={"path": str(env.tmp / "also quiet.m4a"), "transcribe": False})
    assert imported(env, r) and r.json()["jobs"] == []
    assert env.ui("POST", "/import/path", json={"path": str(env.tmp / "also quiet.m4a"), "transcribe": "no"}).status_code == 400
    env.wait_jobs()
    assert len(env.engines[0].calls) == 1 and len(env.app.jobs.all()) == 1


def test_an_imported_session_is_a_session_like_any_other(env):
    data = aac_bytes(env.tmp, 2.0)
    r = env.ui("POST", "/import/media", params={"name": "Team sync.m4a", "modified": T0}, content=data)
    entry = imported(env, r)
    sid, rid = entry.id, entry.session["recordings"][0]["id"]
    env.wait_jobs()
    # The library list...
    (s,) = env.ui("GET", "/sessions").json()["sessions"]
    assert (s["id"], s["title"], s["createdAt"], s["durationMs"], s["noteCount"]) == (sid, "Team sync", T0, 2000, 0)
    assert s["recordings"][0]["hasAudio"] is True and s["recordings"][0]["transcriptSource"] == "desktop"
    # ...the phone's list and its view of the session...
    (p,) = env.client.get("/api/v1/sessions", headers=env.auth).json()["sessions"]
    assert p == {"id": sid, "title": "Team sync", "createdAt": T0, "updatedAt": p["updatedAt"],
                 "recordings": [{"id": rid, "durationMs": 2000, "transcribed": True, "model": "fake-best"}]}
    session = env.client.get(f"/api/v1/sessions/{sid}", headers=env.auth).json()["session"]
    assert session["recordings"][0]["transcript"][0]["t"] == "First half by fake-best."
    # ...the exports, search and playback.
    md = env.ui("GET", f"/sessions/{sid}/export.md")
    assert md.status_code == 200 and "Team%20sync.md" in md.headers["content-disposition"]
    assert md.text.startswith("# Team sync\n") and "- [00:00] First half by fake-best." in md.text
    assert "Audio: recording-1.m4a (00:02)" in md.text
    assert "[00:01] Second half by fake-best." in env.ui("GET", f"/sessions/{sid}/export.txt").text
    assert env.ui("GET", f"/sessions/{sid}/export.srt").text.startswith("1\n00:00:00,000 --> 00:00:01,000\nFirst half")
    assert (entry.folder / "notes.md").read_text() == md.text
    assert [h["kind"] for h in env.ui("GET", "/search", params={"q": "team sync"}).json()["hits"]] == ["title"]
    audio = env.ui("GET", f"/sessions/{sid}/audio/{rid}")
    assert audio.status_code == 200 and audio.content == data and audio.headers["content-type"] == "audio/mp4"
    # Renaming it in the web UI works as for a phone session, and what the import recorded stays.
    env.ui("PATCH", f"/sessions/{sid}", json={"title": "Weekly team sync"})
    entry = env.app.library.require(sid)
    assert entry.session["title"] == "Weekly team sync" and entry.sidecar["import"]["name"] == "Team sync.m4a"


def test_import_by_path_takes_media_files_folders_and_zips(env):
    src = write_wav(env.tmp / "Field notes.wav", tones(2.0))
    r = env.ui("POST", "/import/path", json={"path": str(src)})
    entry = imported(env, r)
    assert r.json()["title"] == "Field notes" and len(r.json()["jobs"]) == 1
    assert entry.sidecar["import"]["name"] == "Field notes.wav" and src.exists()
    env.wait_jobs()
    # A backup folder still imports as before, and so does a zip of one.
    folder = env.tmp / "Phone Backup" / "2026-09-21_10-00_cccccccccccc"
    folder.mkdir(parents=True)
    (folder / "session.json").write_text(json.dumps(phone_session("cccccccccccc", title="From backup")))
    (folder / "recording-1.m4a").write_bytes(aac_bytes(env.tmp, 2.0))
    assert env.ui("POST", "/import/path", json={"path": str(env.tmp / "Phone Backup")}).json()["added"] == 1
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Backup/2026-09-21_10-00_dddddddddddd/session.json", json.dumps(phone_session("dddddddddddd", title="Zipped")))
    (env.tmp / "backup.ZIP").write_bytes(buf.getvalue())
    r = env.ui("POST", "/import/path", json={"path": str(env.tmp / "backup.ZIP")})
    assert r.status_code == 200 and r.json()["added"] == 1
    titles = {s["title"] for s in env.ui("GET", "/sessions").json()["sessions"]}
    assert titles == {"Field notes", "From backup", "Zipped"}
    # Neither media nor a backup.
    (env.tmp / "notes.txt").write_text("not a recording")
    assert env.ui("POST", "/import/path", json={"path": str(env.tmp / "notes.txt")}).status_code == 400
    assert env.ui("POST", "/import/path", json={"path": str(env.tmp / "missing.wav")}).status_code == 400


def test_uploads_have_a_size_limit(env, monkeypatch):
    data = aac_bytes(env.tmp, 2.0)
    monkeypatch.setattr(server, "IMPORT_LIMIT", len(data) - 1)
    r = send(env, data, "big.m4a")
    assert r.status_code == 400 and "larger than an upload may be" in r.json()["error"]
    # ...also when the request doesn't say how long it is.
    r = env.client.post("/api/v1/imports", params={"name": "big.m4a"}, headers=env.auth, content=iter([data[:1000], data[1000:]]))
    assert r.status_code == 400 and "larger than an upload may be" in r.json()["error"]
    assert list(env.library.iterdir()) == []
    monkeypatch.setattr(server, "IMPORT_LIMIT", len(data))
    assert send(env, data, "big.m4a", transcribe=0).status_code == 201
    assert_no_leftovers(env)
