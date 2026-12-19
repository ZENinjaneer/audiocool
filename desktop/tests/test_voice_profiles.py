"""The ways a person sounds (people.py, profiles): each print and sample kept with how its voice
was heard and how good its sound was, a person's grouped by the band they were heard in and then
by sound, each way matched by itself; and how naming.py trusts a match by them: within a band by
that band's values, across it only ever as a suggestion, and never by a way of sounding heard in
one meeting only (nor, where the guard near the line between the bands is set, by a band measured
there; it is off as the desktop ships). Older libraries and older versions go on as they were.
The voiceprint model is a stand-in (standins.py): a voice is a tone, and the stand-in hears
nothing above 3.2 kHz, so sound above 4 kHz makes a voice of the wide band (a meeting's) without
changing its print, and a voice without any is of a telephone's band."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tarfile

import numpy as np
import pytest

from audiocool_desktop import audio, naming, people
from audiocool_desktop.people import NotKnown, People
from conftest import ROOT, T0, phone_session, tone
from standins import FakeEmbedder
from test_loss_promise import NODE, run_page

ADA, GRACE = "Ada Lovelace", "Grace Hopper"
LOW, HIGH = 300.0, 600.0  # the pitch of Grace's voice and of somebody else's
WIDE = {"v": 1, "band": "wide", "hfDb": -18.0, "via": "meeting"}
NARROW = {"v": 1, "band": "narrow", "hfDb": -55.0, "via": "meeting"}
#: A window near the line between the bands, for the guard there (naming.PRINT_NEAR_DB), which is
#: off as the desktop ships: the study's misread prints, from -46.6 to -38.4 dB, with room to spare.
WINDOW = (-48.0, -37.0)


def vector(*values):
    return np.array(values, np.float32)


def heard(band: str, db: float) -> dict:
    return {"v": 1, "band": band, "hfDb": db, "via": "meeting"}


def two_channels(pcm: np.ndarray, path) -> None:
    """Float samples of two channels, (2, samples) at 44.1 kHz, as AAC in MP4."""
    import av
    from fractions import Fraction

    with av.open(str(path), "w", format="ipod") as out:
        stream = out.add_stream("aac", rate=44_100)
        stream.layout = "stereo"
        frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(pcm.astype(np.float32)), format="fltp", layout="stereo")
        frame.sample_rate, frame.pts, frame.time_base = 44_100, 0, Fraction(1, 44_100)
        for packet in list(stream.encode(frame)) + list(stream.encode(None)):
            out.mux(packet)


def recording(env, sid: str, parts: list[tuple[float, float]], wide: bool, title: str = "Standup", room: bool = False) -> dict:
    """A session whose recording is tones one after another, ``(seconds, pitch)``, with a voice for
    each pitch; heard in the wide band (``wide``: something above 4 kHz all along, as a meeting's
    sound has) or a telephone's (nothing there). ``room``: of two channels, the voices on the first
    and a room's sound on the second, noise across the band 17 dB below them (a microphone beside
    a meeting's sound, with headphones on)."""
    sound = np.concatenate([tone(seconds, pitch) for seconds, pitch in parts])
    if wide:
        sound = sound + 0.1 * tone(len(sound) / 44_100 + 1, 5_000.0)[:len(sound)]
    path = env.tmp / f"{sid}.m4a"
    if room:
        two_channels(np.stack([sound, np.random.default_rng(7).normal(0.0, 0.03, len(sound)).astype(np.float32)]), path)
    else:
        audio.encode_aac(sound, path)
    data = path.read_bytes()
    total = int(sum(seconds for seconds, _ in parts) * 1000)
    session = phone_session(sid, title=title, recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": total}], notes=[])
    assert env.put_session(session, {"recording-1.m4a": len(data)}).status_code == 200
    assert env.upload(sid, "recording-1.m4a", data).status_code == 204
    lines, voices, at, known = [], [], 0, {}
    for seconds, pitch in parts:
        lines.append({"s": at, "e": at + int(seconds * 1000), "t": f"{int(pitch)} hertz"})
        voices.append(known.setdefault(pitch, len(known)))
        at += int(seconds * 1000)
    env.app.library.set_transcript(sid, "r1", lines, model="talkers", model_name="Talkers", line_voices=voices)
    env.app.name_voices(sid, "r1")
    env.wait_jobs()
    return {pitch: 1000 + number for pitch, number in known.items()}


def who(env, sid: str) -> dict:
    return env.ui("GET", f"/sessions/{sid}").json()["who"]


def library(env) -> list[dict]:
    return json.loads((env.home / "people.json").read_text())["people"]


# ---------------------------------------------------------------------------------------------
# How a voice was heard


def test_a_voice_is_kept_with_the_band_it_was_heard_in_and_how_good_its_sound_was(tmp_path, monkeypatch):
    embedder = FakeEmbedder()
    # The band, measured on the voice's own speech: a telephone's carries nothing above 4 kHz.
    line, meeting = tone(40, 440.0, 16_000), tone(40, 440.0, 16_000) + 0.1 * tone(40, 5_000.0, 16_000)
    assert people.heard_in(line)["band"] == "narrow" and people.heard_in(line)["hfDb"] < -48
    assert people.heard_in(meeting) == {"v": 1, "band": "wide", "hfDb": -20.0}
    assert people.heard_in(line[:100]) is None  # too little to say
    sound = people.voice_sound(meeting, [(0, 40_000, 1)], 1, embedder)
    assert sound.band == "wide" and len(sound.pieces) == 4 and sound.seconds == 40.0
    assert sound.quality["v"] == 1 and sound.quality["pieces"] == 4 and sound.quality["agreement"] > 0.99 and "stnrDb" in sound.quality
    assert np.allclose(sound.vector, people.voice_print(meeting, [(0, 40_000, 1)], 1, embedder)[0])
    assert people.voice_sound(meeting, [(0, 20_000, 1)], 1, embedder).pieces == []  # less than the least: nothing measured
    # Kept with the print, versioned; what isn't one of its fields, or of their kinds, is left out.
    lib = People(tmp_path / "people.json")
    lib.remember(ADA, sound.vector, 40.0, embedder, session="s1", recording="r1", voice=1000,
                 heard={**sound.heard, "via": "mic", "extra": 1}, quality={**sound.quality, "norm": "loud"})
    (kept,) = json.loads((tmp_path / "people.json").read_text())["people"][0]["prints"]
    assert kept["heard"] == {"v": 1, "band": "wide", "hfDb": -20.0, "via": "mic"}
    assert kept["quality"] == {k: v for k, v in sound.quality.items() if k != "norm"}
    # A print without them (an older version's) counts as the wide band, and isn't near the line
    # even where the guard there is set (it is off as the desktop ships).
    assert people.entry_band({"heard": {"v": 2, "band": "narrow", "more": True}}) == "narrow"  # a later version's, read by what it says
    assert people.entry_band({"heard": {"band": "narrow"}}) == "wide"  # without a version, not taken
    monkeypatch.setattr(naming, "PRINT_NEAR_DB", WINDOW)
    assert people.entry_band({}) == "wide" and not people.entry_near({})
    assert people.entry_near({"heard": heard("narrow", -41.0)}) and not people.entry_near({"heard": heard("narrow", -55.0)})


def test_a_voice_says_how_its_recording_reached_the_desktop():
    from audiocool_desktop.app import App

    class Entry:
        def __init__(self, sidecar=None, stream=None, roles=None, heard=None):
            self.sidecar, self.stream, self.roles, self.heard = sidecar or {}, stream, roles, heard

        def stream_info(self, rec_id):
            return self.stream

        def channel_roles(self, rec_id):
            return self.roles

        def desktop_transcript(self, rec_id):
            return {"heard": self.heard} if self.heard else None

    via = lambda entry: App.heard_via(entry, {"id": "r1"}, 1000)  # noqa: E731
    assert via(Entry()) == "phone"
    assert via(Entry({"import": {"file": "standup.mp4"}})) == "file"
    assert via(Entry(stream={"source": "Browser: a meeting on screen (a tab), without the microphone"})) == "meeting"
    assert via(Entry(stream={"source": "Microphone: Built-in"})) == "mic"
    both = {"stream": {"source": "Browser: a meeting on screen (a tab) and the microphone: Built-in"}, "roles": ["recorder", "meeting"]}
    assert via(Entry(**both)) == "meeting" and via(Entry(**both, heard="mic")) == "mic"


def test_two_voices_of_one_recording_keep_how_each_was_heard(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    lib.remember(ADA, vector(1, 0, 0), 20.0, embedder, session="s1", recording="r1", voice=1000, heard=heard("narrow", -50.0))
    lib.remember(ADA, vector(1, 0.1, 0), 40.0, embedder, session="s1", recording="r1", voice=1001, heard=heard("narrow", -56.0))
    (made,) = lib.get(lib.named(ADA)["id"])["prints"]
    assert [p["heard"]["hfDb"] for p in made["parts"]] == [-50.0, -56.0]
    assert made["heard"] == {"v": 1, "band": "narrow", "hfDb": -54.0, "via": "meeting"}  # by their seconds


def test_a_voices_band_is_measured_stretch_by_stretch_not_across_the_joins_between_them():
    """A print is made of a voice's stretches run together, and each join is a step in the sound,
    with energy above 4 kHz of its own: measured over the joins, a telephone's voice reads nearer
    a meeting's sound the more its speech is cut up. Each stretch is measured on its own."""
    t = np.arange(16_000 * 60) / 16_000
    line = (0.3 * np.sin(2 * np.pi * 437.0 * t)).astype(np.float32)  # nothing above 4 kHz at all
    cut = [line[i:i + 600] for i in range(0, len(line) - 600, 1200)]  # stretches of 37 ms, somebody else between
    assert people.band_db(np.concatenate(cut)) > people.NARROW_DB  # run together: a meeting's sound, by the steps alone
    assert people.heard_in(cut)["band"] == "narrow" and people.band_db(cut) == pytest.approx(people.band_db(line), abs=0.5)
    # A stretch shorter than the measure's window is left out.
    assert people.band_db([line[:100]]) is None and people.band_db([line[:100], line[:8000]]) == people.band_db([line[:8000]])
    # A voice's band, as it is kept with its print and with what matching finds: of its stretches.
    sound, turns = np.zeros_like(line), []
    for i, at in enumerate(range(0, len(line), 8_000)):  # half a second each, two voices by turns
        voice, pitch = (1, 437.0) if i % 2 == 0 else (2, 1_000.0)
        sound[at:at + 8_000] = 0.3 * np.sin(2 * np.pi * pitch * t[at:at + 8_000])
        turns.append((at // 16, (at + 8_000) // 16, voice))
    heard = people.voice_sound(sound, turns, 1, FakeEmbedder()).heard
    assert people.band_db(people.voice_speech(sound, turns, 1)[0]) > -70  # (run together)
    assert heard["band"] == "narrow" and heard["hfDb"] < -100


def test_a_voice_on_one_channel_of_two_is_heard_in_the_band_of_that_channel(env):
    """A recording of two channels that the models hear mixed, a phone line's voice on one and a
    room's sound on the other: a meeting recorded with headphones on, its microphone beside its
    sound, or a call kept with each side on a channel. The voice's print is made of the mix, as
    the models hear it, and its band is measured on the channel that carries it: mixed, the room's
    sound above 4 kHz would read it as a meeting's. The same voice on one channel reads the same."""
    from audiocool_desktop import sessionfmt

    # Stretch by stretch, of the channel with the most of its energy.
    t = np.arange(16_000 * 2) / 16_000
    line, room = 0.3 * np.sin(2 * np.pi * 437.0 * t), np.random.default_rng(3).normal(0.0, 0.03, len(t))
    assert people.heard_in([line + room])["band"] == "wide"
    assert people.heard_in([np.stack([line, room])]) == people.heard_in([line]) and people.heard_in([np.stack([room, line])])["band"] == "narrow"
    # Matched, with somebody in the library.
    env.app.people.remember(ADA, vector(*([1.0] * 32)), 45.0, env.app.embedder, session="s0", recording="r1", voice=1000, heard=WIDE)
    two = recording(env, "a1b2c3d4e5f6", [(45, LOW), (6, HIGH)], wide=False, room=True)
    one = recording(env, "b2b2b2b2b2b2", [(45, LOW), (6, HIGH)], wide=False)
    for sid, voices in (("a1b2c3d4e5f6", two), ("b2b2b2b2b2b2", one)):
        kept = env.app.library.get(sid).sidecar["names"]["evidence"]["r1"]["voiceprint"]["voices"]
        assert (kept[str(voices[LOW])]["band"], kept[str(voices[HIGH])]["band"]) == ("narrow", "narrow"), sid
    # Mixed, as its print is made, the voice reads as a meeting's.
    entry = env.app.library.get("a1b2c3d4e5f6")
    rec = entry.recording("r1")
    samples, tracks = env.app.sound_of(entry, rec)
    assert tracks.shape == (2, len(samples)) and np.array_equal(samples, audio.decode(entry.audio_file(rec)))
    assert people.heard_in(people.voice_stretches(samples, sessionfmt.speaker_turns(rec), two[LOW]))["band"] == "wide"
    assert env.app.sound_of(env.app.library.get("b2b2b2b2b2b2"), env.app.library.get("b2b2b2b2b2b2").recording("r1"))[1] is None
    # Remembered, it is kept as heard on a phone line, its print that of the mix.
    assert env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{two[LOW]}", json={"name": GRACE, "remember": True}).status_code == 200
    (kept,) = next(p for p in library(env) if p["name"] == GRACE)["prints"]
    assert kept["heard"]["band"] == "narrow" and kept["heard"]["hfDb"] < people.NARROW_DB - 20
    made = people.voice_print(samples, sessionfmt.speaker_turns(rec), two[LOW], env.app.embedder)[0]
    assert np.allclose(people.decode(kept["vector"]), made, atol=1e-6)


def test_a_recording_of_two_channels_is_decoded_once_for_the_mix_and_the_channels(env, monkeypatch):
    """The mix the print is made of and the channels the band is measured on come of one pass
    through the file (audio.decode_apart), the mix as audio.decode gives it; where the channels
    can't be had apart, the mix is all there is, as before channels were measured."""
    recording(env, "a1b2c3d4e5f6", [(8, LOW), (6, HIGH)], wide=False, room=True)
    entry = env.app.library.get("a1b2c3d4e5f6")
    rec = entry.recording("r1")
    path, opened, real = str(entry.audio_file(rec)), [], audio.av.open
    mix = audio.decode(path)

    def counted(file, *args, **kwargs):
        opened.append(str(file))
        return real(file, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(audio.av, "open", counted)
        samples, tracks = env.app.sound_of(entry, rec)
    assert opened == [path] and np.array_equal(samples, mix) and tracks.shape == (2, len(mix))

    def fails(*args, **kwargs):
        raise ValueError("no channels apart")

    monkeypatch.setattr(audio, "decode_apart", fails)
    samples, tracks = env.app.sound_of(entry, rec)
    assert np.array_equal(samples, mix) and tracks is None


def test_a_recording_of_eight_channels_is_matched_and_its_voices_remembered(env):
    """A file of eight channels or more (7.1, a multitrack recorder's), whose frames PyAV turns
    into arrays only as one plane, the channels interleaved: a voice on the first channel of
    eight, the others silent, is heard in the band of that channel, matched by its print of the
    mix and remembered, as one of a file of two would be."""
    import wave

    embedder = env.app.embedder
    env.app.people.remember(ADA, people.unit(embedder.embed(tone(10, LOW, 16_000))), 45.0, embedder, session="s0", recording="r1",
                            voice=1000, heard=NARROW)
    sound = np.concatenate([tone(35, LOW, 16_000), tone(6, HIGH, 16_000)])
    pcm = np.zeros((len(sound), 8), "<i2")
    pcm[:, 0] = np.round(sound * 32_767)
    with wave.open(str(env.tmp / "eight.wav"), "wb") as out:
        out.setnchannels(8)
        out.setsampwidth(2)
        out.setframerate(16_000)
        out.writeframes(pcm.tobytes())
    data = (env.tmp / "eight.wav").read_bytes()
    session = phone_session("a1b2c3d4e5f6", recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 41_000}], notes=[])
    assert env.put_session(session, {"recording-1.m4a": len(data)}).status_code == 200
    assert env.upload("a1b2c3d4e5f6", "recording-1.m4a", data).status_code == 204
    env.app.library.set_transcript("a1b2c3d4e5f6", "r1", [{"s": 0, "e": 35_000, "t": "low"}, {"s": 35_000, "e": 41_000, "t": "high"}],
                                   model="talkers", model_name="Talkers", line_voices=[0, 1])
    env.app.name_voices("a1b2c3d4e5f6", "r1")
    env.wait_jobs()
    kept = env.app.library.get("a1b2c3d4e5f6").sidecar["names"]["evidence"]["r1"]["voiceprint"]["voices"]
    assert (kept["1000"]["band"], kept["1001"]["band"]) == ("narrow", "narrow")
    named = who(env, "a1b2c3d4e5f6")["voices"]["1000"]
    assert (named["name"], named["source"]) == (ADA, "voiceprint")
    r = env.ui("PUT", "/sessions/a1b2c3d4e5f6/voices/1001", json={"name": GRACE, "remember": True})
    assert r.status_code == 200, r.text
    (sample,) = next(p for p in library(env) if p["name"] == GRACE)["samples"]
    assert sample["heard"]["band"] == "narrow"


# ---------------------------------------------------------------------------------------------
# Profiles


def test_a_persons_prints_are_grouped_by_the_band_they_were_heard_in_and_then_by_sound(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    ada = lib.remember(ADA, vector(1, 0, 0, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, title="Standup", date=T0, heard=WIDE)
    first = ada["prints"][0]
    assert people.PROFILE_ID.fullmatch(first["profile"]) and first["newProfile"] == {"why": "first"}
    # Another meeting that sounds alike joins it.
    lib.remember(ADA, vector(1, 0.3, 0, 0), 60.0, embedder, session="s2", recording="r1", voice=1000, heard=WIDE)
    second = lib.get(ada["id"])["prints"][1]
    assert second["profile"] == first["profile"] and "newProfile" not in second
    # A voice less alike than JOIN to every profile of its band sounded different: a profile of its own.
    lib.remember(ADA, vector(0, 0, 1, 0), 45.0, embedder, session="s3", recording="r1", voice=1001, title="Retro", date=T0 + 1, heard=WIDE)
    third = lib.get(ada["id"])["prints"][2]
    assert third["profile"] != first["profile"] and third["newProfile"] == {"why": "sound", "alike": 0.0}
    # A voice heard through a telephone's band starts the person's profile there.
    lib.remember(ADA, vector(0.6, 0.2, 0, 0.8), 50.0, embedder, session="s4", recording="r1", voice=1000, title="Dial-in", date=T0 + 2, heard=NARROW)
    fourth = lib.get(ada["id"])["prints"][3]
    assert fourth["newProfile"]["why"] == "band" and fourth["newProfile"]["alike"] == pytest.approx(0.61, abs=0.01)
    # A sample is too little to say a voice sounds different: it joins the nearest of its band.
    lib.remember(ADA, vector(0, 0.2, 1, 0), 12.0, embedder, session="s5", recording="r1", voice=1000, heard=WIDE)
    (sample,) = lib.get(ada["id"])["samples"]
    assert sample["profile"] == third["profile"] and "newProfile" not in sample
    ways = lib.profiles(embedder)[ada["id"]]
    assert [(w["band"], (w.get("started") or {}).get("why"), w["prints"], w["samples"], w["recognized"]) for w in ways] == [
        ("wide", None, 2, 0, True), ("wide", "sound", 1, 1, True), ("narrow", "band", 1, 0, True)]
    assert [s["session"] for s in ways[1]["sessions"]] == ["s3", "s5"] and ways[1]["sessions"][0]["title"] == "Retro"
    # What a session's voices started, for its page.
    assert lib.started_in("s4") == [{"person": ada["id"], "name": ADA, "profile": fourth["profile"], "band": "narrow", "why": "band",
                                     "voices": [1000], "recording": "r1", "alike": fourth["newProfile"]["alike"]}]
    assert lib.started_in("s2") == [] and lib.started_in("s1") == []  # (the first of all is no news)
    # The same voice remembered again stays in its profile, and still says why it was made.
    lib.remember(ADA, vector(0, 0.1, 1, 0), 45.0, embedder, session="s3", recording="r1", voice=1001, heard=WIDE)
    again = next(x for x in lib.get(ada["id"])["prints"] if x["session"] == "s3")
    assert again["profile"] == third["profile"] and again["newProfile"] == third["newProfile"]
    # Read again from the file, the profiles are the same.
    assert People(tmp_path / "people.json").profiles(embedder) == lib.profiles(embedder)


def test_ways_started_in_the_same_millisecond_are_listed_in_the_order_they_were_started(tmp_path, monkeypatch):
    """The oldest way of sounding first, and of those whose first print was kept in the same
    millisecond, the one kept first: not by their ids, which are random (here each one made comes
    before the one made before it)."""
    ids = iter(range(0xFFFFFF, 0, -1))
    monkeypatch.setattr(people, "now_ms", lambda: T0)
    monkeypatch.setattr(people.secrets, "token_hex", lambda n=16: format(next(ids), "x").zfill(2 * n)[-2 * n:])
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    ada = lib.remember(ADA, vector(1, 0, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, heard=WIDE)
    lib.remember(ADA, vector(0, 1, 0), 60.0, embedder, session="s2", recording="r1", voice=1000, heard=WIDE)
    lib.remember(ADA, vector(0, 0, 1), 60.0, embedder, session="s3", recording="r1", voice=1000, heard=NARROW)
    ways = lib.profiles(embedder)[ada["id"]]
    assert [(w["band"], (w.get("started") or {}).get("why"), [s["session"] for s in w["sessions"]]) for w in ways] == [
        ("wide", None, ["s1"]), ("wide", "sound", ["s2"]), ("narrow", "band", ["s3"])]


def test_a_profile_is_forgotten_with_everything_kept_of_it(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    ada = lib.remember(ADA, vector(1, 0, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, heard=WIDE)
    lib.remember(ADA, vector(0, 1, 0), 50.0, embedder, session="s2", recording="r1", voice=1000, heard=NARROW)
    lib.remember(ADA, vector(0, 1, 0.1), 10.0, embedder, session="s3", recording="r1", voice=1000, heard=NARROW)
    narrow = next(w for w in lib.profiles(embedder)[ada["id"]] if w["band"] == "narrow")
    assert len(narrow["entries"]) == 2
    assert lib.forget_profile(ada["id"], narrow["id"]) == 2
    after = lib.get(ada["id"])
    assert [x["session"] for x in after["prints"]] == ["s1"] and "samples" not in after
    assert [w["band"] for w in lib.profiles(embedder)[ada["id"]]] == ["wide"]
    with pytest.raises(NotKnown):
        lib.forget_profile(ada["id"], narrow["id"])


def test_a_way_heard_in_one_meeting_stays_so_whichever_of_its_entries_goes(tmp_path):
    """Why a way of sounding was started is kept on the entry that started it, but that it was
    started by a voice that sounded different is in its id, which all of its entries carry: so it
    names nobody until another meeting backs it, whether that entry is deleted, kept again in the
    other band, or kept again by an older version, which knows nothing of profiles."""
    embedder = FakeEmbedder()

    def made(folder):
        lib = People(tmp_path / folder / "people.json")
        ada = lib.remember(ADA, vector(1, 0, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, heard=WIDE)
        lib.remember(ADA, vector(0, 0, 1), 60.0, embedder, session="s2", recording="r1", voice=1000, heard=WIDE)  # sounded different
        lib.remember(ADA, vector(0, 0.1, 1), 60.0, embedder, session="s2", recording="r2", voice=1003, heard=WIDE)  # the same meeting's other recording
        starter, other = (x for x in lib.get(ada["id"])["prints"] if x["session"] == "s2")
        assert starter["profile"] == other["profile"] and starter["profile"].startswith("s") and people.PROFILE_ID.fullmatch(starter["profile"])
        assert lib.match(vector(0, 0, 1), embedder, band="wide")[0]["once"] is True
        return lib, ada["id"], starter, other["profile"]

    def still_once(lib, person, way):
        assert lib.match(vector(0, 0, 1), embedder, band="wide")[0]["once"] is True
        assert next(w for w in lib.profiles(embedder)[person] if w["id"] == way)["started"]["why"] == "sound"  # as Settings says it

    # The entry that started it deleted.
    lib, person, starter, way = made("deleted")
    lib.delete_print(person, starter["id"])
    still_once(lib, person, way)
    # Kept again in the other band.
    lib, person, starter, way = made("other band")
    lib.remember(ADA, vector(0, 0, 1), 60.0, embedder, session="s2", recording="r1", voice=1000, heard=NARROW)
    still_once(lib, person, way)
    # Kept again by an older version, which writes a print of its own without a profile (it then
    # belongs to the first way of its band).
    lib, person, starter, way = made("older")
    data = json.loads(lib.path.read_text())
    for x in data["people"][0]["prints"]:
        if x["id"] == starter["id"]:
            for key in ("profile", "newProfile", "heard", "quality"):
                x.pop(key, None)
    lib.path.write_text(json.dumps(data))
    lib = People(lib.path)
    still_once(lib, person, way)
    # Another meeting's voice that sounds like it backs it.
    lib.remember(ADA, vector(0, 0.15, 1), 60.0, embedder, session="s3", recording="r1", voice=1000, heard=WIDE)
    assert "once" not in lib.match(vector(0, 0, 1), embedder, band="wide")[0]


def test_a_sample_backs_a_way_heard_in_one_meeting_only_if_it_sounds_like_it(tmp_path):
    """A sample joins the nearest way of its band however unlike it is (too little speech to say
    it sounds different), so it backs a way heard in one meeting only when it is as alike to it as
    a print would have to be to join it."""
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    lib.remember(ADA, vector(1, 0, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, heard=WIDE)
    lib.remember(ADA, vector(0, 0, 1), 60.0, embedder, session="s2", recording="r1", voice=1000, heard=WIDE)  # sounded different
    lib.remember(ADA, vector(0, 1, 0.2), 8.0, embedder, session="s3", recording="r1", voice=1000, heard=WIDE)  # 0.2 alike to it, 0 to the other
    (sample,) = lib.get(lib.named(ADA)["id"])["samples"]
    assert sample["profile"].startswith("s")  # it joined the way...
    assert lib.match(vector(0, 0, 1), embedder, band="wide")[0]["once"] is True  # ...and doesn't back it
    lib.remember(ADA, vector(0, 0.1, 1), 8.0, embedder, session="s4", recording="r1", voice=1000, heard=WIDE)  # this one does
    assert "once" not in lib.match(vector(0, 0, 1), embedder, band="wide")[0]


def test_two_samples_of_one_other_meeting_dont_back_a_way_heard_once_by_being_alike(tmp_path):
    """A meeting recorded in two parts gives a person a sample of each recording, alike to each
    other however unlike the way they joined: what backs a way heard in one meeting is a sample
    alike to what other meetings gave it, not to its own meeting's other sample."""
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    lib.remember(ADA, vector(1, 0, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, heard=WIDE)
    lib.remember(ADA, vector(0, 0, 1), 30.0, embedder, session="s2", recording="r1", voice=1000, heard=WIDE)  # sounded different
    for rec, voice in (("r1", 1000), ("r2", 1003)):  # 0.37 alike to it, 0.79 to it and the other taken together
        lib.remember(ADA, vector(0, 1, 0.4), 25.0, embedder, session="s3", recording=rec, voice=voice, heard=WIDE)
    ways = lib.profiles(embedder)[lib.named(ADA)["id"]]
    assert sorted((w["id"][0], w["samples"]) for w in ways) == [("f", 0), ("s", 2)]
    assert lib.match(vector(0, 0, 1), embedder, band="wide")[0]["once"] is True
    lib.remember(ADA, vector(0, 0.2, 1), 10.0, embedder, session="s4", recording="r1", voice=1000, heard=WIDE)  # another meeting's, like it
    assert "once" not in lib.match(vector(0, 0, 1), embedder, band="wide")[0]


def test_a_person_is_matched_by_the_profile_the_voice_is_most_like(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    lib.remember(ADA, vector(1, 0, 0), 100.0, embedder, session="s1", recording="r1", voice=1000, heard=WIDE)
    lib.remember(ADA, vector(0, 1, 0), 30.0, embedder, session="s2", recording="r1", voice=1000, heard=WIDE)
    lib.remember(ADA, vector(0, 0, 1), 40.0, embedder, session="s3", recording="r1", voice=1000, heard=NARROW)
    lib.remember(GRACE, vector(0.6, 0.8, 0), 60.0, embedder, session="s1", recording="r1", voice=1001, heard=WIDE)
    # Like the way she sounded in the second meeting: as alike as that profile, not as an average
    # of everything kept of her would be (0.29).
    (best, grace) = lib.match(vector(0, 1, 0.1), embedder, band="wide")
    assert (best["name"], best["score"], best["against"], best["prints"], best["seconds"]) == (ADA, pytest.approx(0.995, abs=0.001), "wide", 1, 30.0)
    assert best["once"] is True  # a way of sounding heard in one meeting only
    assert grace["score"] == pytest.approx(0.796, abs=0.001) and "once" not in grace
    # A voice of a band is set against the profiles of that band where the person has one...
    (ada_line, grace_line) = lib.match(vector(0, 0.1, 1), embedder, band="narrow")
    assert (ada_line["against"], ada_line["score"]) == ("narrow", pytest.approx(0.995, abs=0.001)) and "once" not in ada_line
    # ...and else against those of the other band (Grace was never heard on a phone line).
    assert grace_line["against"] == "wide" and grace_line["score"] == pytest.approx(0.079, abs=0.001)
    assert lib.match(vector(0, 0.1, 1), embedder, band="wide")[0]["score"] == pytest.approx(0.1, abs=0.01)
    # Without a band (an older version's evidence, or the agents'), the most alike of all.
    assert lib.match(vector(0, 0.1, 1), embedder)[0]["against"] == "narrow"


def test_across_the_band_a_voice_is_only_ever_suggested():
    def claim(band, against, score, runner=0.1, pieces=(0.9, 0.9, 0.9), **marks):
        best = {"person": "p1", "name": GRACE, "score": score, "pieces": list(pieces), **({"against": against} if against else {}), **marks}
        voice = {"seconds": 60.0, "matches": [best, {"person": "p2", "name": ADA, "score": runner}], **({"band": band} if band else {})}
        found = naming.voiceprint_claims({"voices": {"1000": voice}}).get("1000")
        return found[0] if found else None

    # Within a band, by its values: a meeting's today's; a phone line's stricter.
    assert claim("wide", "wide", 0.72)["strong"] and claim("narrow", "narrow", 0.80)["strong"]
    narrow = claim("narrow", "narrow", 0.75)
    assert not narrow["strong"] and "across" not in narrow
    # Across it, never applied however alike: only suggested, and only within the values across the band.
    across = claim("narrow", "wide", 0.95)
    assert not across["strong"] and (across["across"], across["band"], across["against"]) == (True, "narrow", "wide")
    assert across["why"].startswith("Sounds like Grace Hopper's voice as it is known in a meeting: 0.95 alike")
    assert across["note"] == "This voice came through a phone line, and Grace Hopper is known only in a meeting: a voice heard another way is only suggested."
    assert claim("narrow", "wide", 0.54) is None  # below the values across the band: nothing to say
    assert claim("narrow", "wide", 0.70, runner=0.65) is None  # too close to somebody else
    assert claim("narrow", "wide", 0.70, pieces=(0.9, 0.5, 0.5)) is None  # not hers piece by piece
    assert claim("wide", "narrow", 0.60, runner=0.30)["across"] and claim("wide", "narrow", 0.60, runner=0.40) is None
    # Never below the least a suggestion takes, whatever the values across the band.
    with pytest.MonkeyPatch.context() as mp:
        mp.setitem(naming.PRINT_ACROSS, ("wide", "narrow"), (0.45, 0.25, 0.40))
        assert claim("wide", "narrow", 0.48, runner=0.1) is None
    # Evidence kept before bands were measured is judged as it always was.
    assert claim(None, None, 0.72)["strong"] and claim("narrow", None, 0.72)["strong"] and claim(None, "wide", 0.72)["strong"]


def test_within_the_band_nobody_is_named_while_somebody_known_only_in_the_other_is_like_the_voice_too(tmp_path):
    """Ada is known in a meeting and on a phone line, Grace only in a meeting. Grace's voice on a
    phone line is set against Ada's way there and Grace's in a meeting, which is scored across the
    band and lower by nature: the lead over that says little, and Grace is like enough to be
    suggested across the band, so Ada isn't named."""
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    lib.remember(ADA, vector(1, 0, 0, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, heard=WIDE)
    lib.remember(ADA, vector(0, 1, 0, 0), 60.0, embedder, session="s2", recording="r1", voice=1000, heard=NARROW)
    lib.remember(GRACE, vector(0, 0, 1, 0), 60.0, embedder, session="s1", recording="r1", voice=1001, heard=WIDE)
    voice = people.unit(vector(0, 0.79, 0.613, 0))
    found = lib.match(voice, embedder, [voice] * 3, band="narrow")
    assert [(m["name"], m["against"]) for m in found] == [(ADA, "narrow"), (GRACE, "wide")]
    (claim,) = naming.voiceprint_claims({"voices": {"1000": {"seconds": 60.0, "band": "narrow", "matches": found}}})["1000"]
    assert (claim["name"], claim["strong"]) == (ADA, False)
    assert claim["note"].startswith("It is like Grace Hopper's voice as it is known in a meeting too (0.61)")
    # Nobody known only in the other band like enough to be suggested there: named, as before.
    alone = [found[0], {**found[1], "score": 0.5}]
    assert naming.voiceprint_claims({"voices": {"1000": {"seconds": 60.0, "band": "narrow", "matches": alone}}})["1000"][0]["strong"]
    # The lead is over the next person known in the voice's band.
    close = [found[0], {**found[1], "score": 0.5}, {"person": "p3", "name": "Hedy Lamarr", "score": found[0]["score"] - 0.05, "against": "narrow"}]
    (claim,) = naming.voiceprint_claims({"voices": {"1000": {"seconds": 60.0, "band": "narrow", "matches": close}}})["1000"]
    assert not claim["strong"] and claim["note"] == "Too close to Hedy Lamarr to tell them apart by voice."


def test_a_way_of_sounding_heard_once_names_nobody_and_where_the_guard_is_set_nor_does_a_band_near_the_line(monkeypatch):
    def claim(voice_marks=None, match_marks=None, band="wide", against="wide", score=0.9):
        best = {"person": "p1", "name": GRACE, "score": score, "pieces": [0.9, 0.9, 0.9], "against": against, **(match_marks or {})}
        voice = {"seconds": 60.0, "band": band, "matches": [best], **(voice_marks or {})}
        found = naming.voiceprint_claims({"voices": {"1000": voice}}).get("1000")
        return found[0] if found else None

    assert claim()["strong"]
    once = claim(match_marks={"once": True})
    assert not once["strong"] and once["note"].startswith("It is like the way Grace Hopper sounded in one other meeting")
    # The guard near the line, set (it is off as the desktop ships).
    monkeypatch.setattr(naming, "PRINT_NEAR_DB", WINDOW)
    near = claim({"near": True})
    assert not near["strong"] and near["note"].startswith("This voice's sound is near the line between a phone line's and a meeting's")
    assert not claim(match_marks={"near": True})["strong"]
    # Across a line measured near, a suggestion takes what a name within either band would.
    assert claim({"near": True}, band="narrow", score=0.7) is None and claim(band="narrow", score=0.7)["across"]
    assert claim({"near": True}, band="narrow", score=0.8)["across"]


def test_a_way_of_sounding_is_once_until_another_meeting_and_where_the_guard_is_set_near_until_heard_clear_of_the_line(tmp_path, monkeypatch):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    lib.remember(GRACE, vector(1, 0, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, heard=heard("narrow", -41.0))
    assert "near" not in lib.match(vector(1, 0, 0), embedder, band="narrow")[0]  # (the guard is off)
    with monkeypatch.context() as m:
        m.setattr(naming, "PRINT_NEAR_DB", WINDOW)
        assert lib.match(vector(1, 0, 0), embedder, band="narrow")[0]["near"] is True
        lib.remember(GRACE, vector(1, 0.1, 0), 60.0, embedder, session="s2", recording="r1", voice=1000, heard=heard("narrow", -55.0))
        assert "near" not in lib.match(vector(1, 0, 0), embedder, band="narrow")[0]
    # A way of sounding heard in one meeting is matched, and names nobody until another meeting's voice joins it.
    lib.remember(GRACE, vector(0, 0, 1), 60.0, embedder, session="s3", recording="r1", voice=1000, heard=NARROW)
    assert lib.match(vector(0, 0, 1), embedder, band="narrow")[0]["once"] is True
    lib.remember(GRACE, vector(0, 0.1, 1), 8.0, embedder, session="s4", recording="r1", voice=1000, heard=NARROW)  # a sample will do
    assert "once" not in lib.match(vector(0, 0, 1), embedder, band="narrow")[0]


def test_the_guard_near_the_line_is_off_and_one_switch_for_voices_and_profiles(tmp_path, monkeypatch):
    """naming.PRINT_NEAR_DB: off (None), as the desktop ships, each band is taken as measured, for
    voices and profiles alike, and evidence kept with the mark (by a build that had the guard on)
    is judged as if it had none; set to a window, a voice or a profile measured in it names nobody
    by its print, and across the band is suggested only on what a name within either band needs."""
    def claim(voice_marks=None, match_marks=None, band="narrow", against="narrow", score=0.9):
        best = {"person": "p1", "name": GRACE, "score": score, "pieces": [0.9, 0.9, 0.9], "against": against, **(match_marks or {})}
        voice = {"seconds": 60.0, "band": band, "matches": [best], **(voice_marks or {})}
        found = naming.voiceprint_claims({"voices": {"1000": voice}}).get("1000")
        return found[0] if found else None

    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    lib.remember(GRACE, vector(1, 0, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, heard=heard("narrow", -41.0))
    assert naming.PRINT_NEAR_DB is None
    assert not people.near_line(-41.0) and not people.entry_near({"heard": heard("narrow", -41.0)})
    assert "near" not in lib.match(vector(1, 0, 0), embedder, band="narrow")[0]
    assert claim({"near": True})["strong"] and claim(match_marks={"near": True})["strong"]
    assert claim({"near": True}, against="wide", score=0.7)["across"]  # by the values across the band alone
    assert not claim({"near": True}, against="wide")["strong"]  # (and across it, still never a name)
    monkeypatch.setattr(naming, "PRINT_NEAR_DB", WINDOW)
    assert people.near_line(-41.0) and people.near_line(-48.0) and not people.near_line(-37.0) and not people.near_line(-55.0)
    assert people.entry_near({"heard": heard("narrow", -41.0)})
    assert lib.match(vector(1, 0, 0), embedder, band="narrow")[0]["near"] is True
    assert not claim({"near": True})["strong"] and not claim(match_marks={"near": True})["strong"]
    assert claim({"near": True}, against="wide", score=0.7) is None


# ---------------------------------------------------------------------------------------------
# Through the web UI's API


def test_a_confirmed_suggestion_starts_the_persons_profile_on_a_phone_line(env):
    first = recording(env, "a1b2c3d4e5f6", [(45, LOW), (5, HIGH)], wide=True)
    assert env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{first[LOW]}", json={"name": GRACE, "remember": True}).status_code == 200
    (grace,) = library(env)
    assert grace["prints"][0]["heard"]["band"] == "wide" and grace["prints"][0]["heard"]["via"] == "phone"
    assert grace["prints"][0]["quality"]["pieces"] == 5  # 45 s: four of 10 s and the rest
    # Heard through a telephone's band, her voice is just as alike: but she was never heard that
    # way, so it is only asked about.
    second = recording(env, "b2b2b2b2b2b2", [(45, LOW), (5, HIGH)], wide=False, title="Dial-in")
    found = who(env, "b2b2b2b2b2b2")["voices"][str(second[LOW])]
    assert found["name"] is None and found["profile"] is None
    (asked,) = found["suggestions"]
    assert (asked["name"], asked["source"], asked["across"], asked["band"], asked["against"]) == (GRACE, "voiceprint", True, "narrow", "wide")
    # Yes, and remember: it is her, and how she sounds on a phone line from now on.
    r = env.ui("POST", f"/sessions/b2b2b2b2b2b2/voices/{second[LOW]}/suggestion", json={"name": GRACE, "accept": True, "remember": True})
    assert r.status_code == 200, r.text
    named = r.json()["who"]["voices"][str(second[LOW])]
    assert (named["name"], named["source"], named["person"]) == (GRACE, "you", grace["id"])
    # Given by a person, on what the voiceprint suggested.
    assert named["from"] == "voiceprint"
    assert env.app.library.get("b2b2b2b2b2b2").sidecar["names"]["given"][str(second[LOW])]["from"] == "voiceprint"
    assert named["profile"] == {"person": grace["id"], "name": GRACE, "profile": named["profile"]["profile"], "band": "narrow", "why": "band",
                                "alike": pytest.approx(1.0, abs=0.01), "confirmed": True}
    (grace,) = library(env)
    assert [x["heard"]["band"] for x in grace["prints"]] == ["wide", "narrow"] and grace["prints"][1]["newProfile"]["confirmed"] is True
    shown = env.ui("GET", "/people").json()["people"][0]["profiles"]
    assert [(w["band"], [s["session"] for s in w["sessions"]]) for w in shown] == [("wide", ["a1b2c3d4e5f6"]), ("narrow", ["b2b2b2b2b2b2"])]
    # The next time she is on a phone line, her voice names her.
    env.wait_jobs()
    third = recording(env, "c3c3c3c3c3c3", [(45, LOW), (5, HIGH)], wide=False, title="Dial-in again")
    again = who(env, "c3c3c3c3c3c3")["voices"][str(third[LOW])]
    assert (again["name"], again["source"], again["person"]) == (GRACE, "voiceprint", grace["id"])
    # Forgotten, that way of sounding goes, and so does the name it gave; she stays, recognized in
    # a meeting, and the dial-in is matched again by that: there she is only asked about again.
    narrow = next(w for w in shown if w["band"] == "narrow")
    r = env.ui("DELETE", f"/people/{grace['id']}/profiles/{narrow['id']}")
    assert r.status_code == 200 and [w["band"] for w in r.json()["people"][0]["profiles"]] == ["wide"]
    assert r.json()["people"][0]["recognized"]
    env.wait_jobs()
    after = who(env, "c3c3c3c3c3c3")["voices"][str(third[LOW])]
    assert after["name"] is None and [(c["name"], c.get("across")) for c in after["suggestions"]] == [(GRACE, True)]
    assert who(env, "b2b2b2b2b2b2")["voices"][str(second[LOW])]["name"] == GRACE  # (the name she was given stays)
    assert env.ui("DELETE", f"/people/{grace['id']}/profiles/{narrow['id']}").status_code == 404


def test_a_name_confirmed_across_the_band_is_kept_as_a_way_that_names_from_then_on(tmp_path):
    """Yes to a name suggested across the band says the person is recognized that way from then
    on. Where they have a way of that band that isn't recognized yet (a sample of it alone), the
    voice joins it if it is as alike to it as a print must be to join a way, and else starts the
    band's way of its own beside it: never a way heard in one meeting, which names nobody until
    another meeting backs it. A voice that sounded different by itself still starts one of those."""
    embedder = FakeEmbedder()

    def made(folder):
        lib = People(tmp_path / folder / "people.json")
        ada = lib.remember(ADA, vector(1, 0, 0, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, heard=WIDE)
        lib.remember(ADA, vector(0, 1, 0, 0), 12.0, embedder, session="s2", recording="r1", voice=1000, heard=NARROW)  # a sample on a phone line
        return lib, ada["id"]

    def way_of(lib, person, session):
        x = next(x for kind in ("prints", "samples") for x in lib.get(person).get(kind) or [] if x["session"] == session)
        return x["profile"], x.get("newProfile")

    # Unlike her sample, confirmed: the band's way of its own, which names her from then on.
    lib, person = made("unlike")
    lib.remember(ADA, vector(0, 0, 1, 0), 45.0, embedder, session="s3", recording="r1", voice=1000, heard=NARROW, confirmed=True)
    way, started = way_of(lib, person, "s3")
    assert way.startswith("f") and people.PROFILE_ID.fullmatch(way) and way != way_of(lib, person, "s2")[0]
    assert started == {"why": "band", "alike": 0.0, "confirmed": True}
    (found,) = lib.match(vector(0, 0, 1, 0), embedder, band="narrow")
    assert found["against"] == "narrow" and "once" not in found
    # (The two ways of the phone line may be of the same millisecond here, and then the print's is
    # listed first: the ways are compared, not their order.)
    assert sorted((w["band"], w["recognized"]) for w in lib.profiles(embedder)[person]) == [("narrow", False), ("narrow", True), ("wide", True)]
    # The same voice not confirmed sounded different: a way heard in one meeting, naming nobody yet.
    lib, person = made("unconfirmed")
    lib.remember(ADA, vector(0, 0, 1, 0), 45.0, embedder, session="s3", recording="r1", voice=1000, heard=NARROW)
    way, started = way_of(lib, person, "s3")
    assert way.startswith("s") and started["why"] == "sound" and lib.match(vector(0, 0, 1, 0), embedder, band="narrow")[0]["once"] is True
    # Like her sample, confirmed: it joins it, which now names her.
    lib, person = made("alike")
    lib.remember(ADA, vector(0, 1, 0.1, 0), 45.0, embedder, session="s3", recording="r1", voice=1000, heard=NARROW, confirmed=True)
    assert way_of(lib, person, "s3") == (way_of(lib, person, "s2")[0], None)
    (found,) = lib.match(vector(0, 1, 0, 0), embedder, band="narrow")
    assert found["against"] == "narrow" and found["samples"] == 1 and "once" not in found


def test_yes_across_the_band_names_her_there_from_then_on_though_a_sample_of_that_band_is_unlike_her(env):
    """Grace is known in a meeting, and a few seconds of a voice named Grace on a phone line were
    kept as a sample: a way of that band, not recognized. Asked about a voice of hers on a phone
    line, Yes keeps it so that she is recognized that way from then on, as the page says, unlike the
    sample as it is: the band's way of its own, not one heard in one meeting."""
    first = recording(env, "a1b2c3d4e5f6", [(45, LOW), (5, HIGH)], wide=True)
    assert env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{first[LOW]}", json={"name": GRACE, "remember": True}).status_code == 200
    call = recording(env, "b2b2b2b2b2b2", [(8, 800.0), (6, HIGH)], wide=False, title="A call")
    assert env.ui("PUT", f"/sessions/b2b2b2b2b2b2/voices/{call[800.0]}", json={"name": GRACE, "remember": True}).status_code == 200
    second = recording(env, "c3c3c3c3c3c3", [(45, LOW), (5, HIGH)], wide=False, title="Dial-in")
    (asked,) = who(env, "c3c3c3c3c3c3")["voices"][str(second[LOW])]["suggestions"]
    assert (asked["name"], asked["across"], asked["band"]) == (GRACE, True, "narrow")
    r = env.ui("POST", f"/sessions/c3c3c3c3c3c3/voices/{second[LOW]}/suggestion", json={"name": GRACE, "accept": True, "remember": True})
    assert r.status_code == 200, r.text
    started = r.json()["who"]["voices"][str(second[LOW])]["profile"]
    assert (started["name"], started["band"], started["why"], started["confirmed"]) == (GRACE, "narrow", "band", True)
    shown = env.ui("GET", "/people").json()["people"][0]["profiles"]
    assert [(w["band"], w["recognized"], [s["session"] for s in w["sessions"]]) for w in shown] == [
        ("wide", True, ["a1b2c3d4e5f6"]), ("narrow", False, ["b2b2b2b2b2b2"]), ("narrow", True, ["c3c3c3c3c3c3"])]
    # The next time she is on a phone line, her voice names her.
    env.wait_jobs()
    third = recording(env, "d4d4d4d4d4d4", [(45, LOW), (5, HIGH)], wide=False, title="Dial-in again")
    again = who(env, "d4d4d4d4d4d4")["voices"][str(third[LOW])]
    assert (again["name"], again["source"]) == (GRACE, "voiceprint")


def test_deleting_a_print_takes_back_the_names_it_gave_and_what_is_left_is_matched_again(env):
    first = recording(env, "a1b2c3d4e5f6", [(45, LOW), (5, HIGH)], wide=True)
    assert env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{first[LOW]}", json={"name": GRACE, "remember": True}).status_code == 200
    second = recording(env, "b2b2b2b2b2b2", [(45, LOW), (5, HIGH)], wide=False, title="Dial-in")
    r = env.ui("POST", f"/sessions/b2b2b2b2b2b2/voices/{second[LOW]}/suggestion", json={"name": GRACE, "accept": True, "remember": True})
    assert r.status_code == 200, r.text
    env.wait_jobs()
    third = recording(env, "c3c3c3c3c3c3", [(45, LOW), (5, HIGH)], wide=False, title="Dial-in again")
    assert who(env, "c3c3c3c3c3c3")["voices"][str(third[LOW])]["source"] == "voiceprint"
    (grace,) = library(env)
    line = next(x for x in grace["prints"] if x["heard"]["band"] == "narrow")
    assert env.ui("DELETE", f"/people/{grace['id']}/prints/{line['id']}").status_code == 200
    env.wait_jobs()
    after = who(env, "c3c3c3c3c3c3")["voices"][str(third[LOW])]
    assert after["name"] is None and [(c["name"], c.get("across")) for c in after["suggestions"]] == [(GRACE, True)]


def test_after_a_print_is_deleted_the_others_matched_beside_it_only_suggest_until_matched_again(env, monkeypatch):
    """A voice 0.80 like Grace and 0.72 like Ada is too close between them to name either. One of
    Grace's prints deleted, what matching found of her there goes, and Ada would lead alone: until
    the recording is matched again (it is queued, and jobs wait their turn), what is left only
    suggests. Matched again, by what is left of Grace's voice, the rule names whoever it names."""
    from audiocool_desktop import sessionfmt
    from audiocool_desktop.library import turns_key

    voices = recording(env, "a1b2c3d4e5f6", [(45, LOW), (5, HIGH)], wide=True)
    entry = env.app.library.get("a1b2c3d4e5f6")
    rec = entry.recording("r1")
    lib, embedder = env.app.people, env.app.embedder
    made = people.voice_print(env.app.samples_of(entry, rec), sessionfmt.speaker_turns(rec), voices[LOW], embedder)[0]
    grace = lib.remember(GRACE, made, 45.0, embedder, session="s8", recording="r1", voice=1000, heard=WIDE)
    lib.remember(GRACE, made + 0.1 * np.eye(32, dtype=np.float32)[31], 45.0, embedder, session="s9", recording="r1", voice=1000, heard=WIDE)
    ada = lib.remember(ADA, np.eye(32, dtype=np.float32)[1], 45.0, embedder, session="s7", recording="r1", voice=1000, heard=WIDE)
    found = {"at": T0, "model": embedder.model, "minSeconds": 30, "voices": {str(voices[LOW]): {"seconds": 45.0, "band": "wide", "matches": [
        {"person": grace["id"], "name": GRACE, "score": 0.80, "pieces": [0.80] * 4, "seconds": 90.0, "prints": 2, "against": "wide"},
        {"person": ada["id"], "name": ADA, "score": 0.72, "pieces": [0.72] * 4, "seconds": 45.0, "prints": 1, "against": "wide"}]}}}
    env.app.library.set_evidence("a1b2c3d4e5f6", "r1", naming.VOICEPRINT, found, turns=turns_key(rec))
    before = who(env, "a1b2c3d4e5f6")["voices"][str(voices[LOW])]
    assert before["name"] is None and [(c["name"], c["strong"]) for c in before["suggestions"]] == [(GRACE, False)]
    queued, match_again = [], env.app.queue_voices
    with monkeypatch.context() as held:  # the job waiting its turn
        held.setattr(env.app, "queue_voices", lambda *where: queued.append(where))
        second = next(x for x in lib.get(grace["id"])["prints"] if x["session"] == "s9")
        assert env.ui("DELETE", f"/people/{grace['id']}/prints/{second['id']}").status_code == 200
        assert queued == [("a1b2c3d4e5f6", "r1")] and lib.standing(embedder)[grace["id"]]["recognized"]
        waiting = who(env, "a1b2c3d4e5f6")["voices"][str(voices[LOW])]
        assert waiting["name"] is None and [(c["name"], c["strong"]) for c in waiting["suggestions"]] == [(ADA, False)]
        assert "until they are matched again" in waiting["suggestions"][0]["note"]
    match_again("a1b2c3d4e5f6", "r1")
    env.wait_jobs()
    assert "again" not in env.app.library.get("a1b2c3d4e5f6").sidecar["names"]["evidence"]["r1"]["voiceprint"]
    named = who(env, "a1b2c3d4e5f6")["voices"][str(voices[LOW])]
    assert (named["name"], named["source"], named["person"]) == (GRACE, "voiceprint", grace["id"])


def test_a_deletion_matches_again_only_where_the_way_it_was_of_was_matched(env, monkeypatch):
    """What matching found of a person goes, and is looked for again, only where it was found by
    the way of sounding a deleted print or sample was of: by the way, where the match says which
    (``profile``), and by its band where it doesn't (kept before matches said). Grace is the
    runner-up of two meetings' voices by the way of her meetings; her phone line's sample deleted,
    neither changes, and with her other way of meetings forgotten, only the one whose match
    doesn't say its way is matched again."""
    from audiocool_desktop.library import turns_key

    lib, embedder, axis = env.app.people, env.app.embedder, np.eye(32, dtype=np.float32)
    grace = lib.remember(GRACE, axis[3], 45.0, embedder, session="s1", recording="r1", voice=1000, heard=WIDE)
    lib.remember(GRACE, axis[20], 45.0, embedder, session="s2", recording="r1", voice=1000, heard=WIDE)  # sounded different
    lib.remember(GRACE, axis[25], 10.0, embedder, session="s3", recording="r1", voice=1000, heard=NARROW)
    ada = lib.remember(ADA, axis[6], 45.0, embedder, session="s0", recording="r1", voice=1000, heard=WIDE)
    ways = lib.profiles(embedder)[grace["id"]]
    meetings = next(w for w in ways if w["band"] == "wide" and "started" not in w)
    sounded = next(w for w in ways if w.get("started", {}).get("why") == "sound")

    def evidence(sid):
        return env.app.library.get(sid).sidecar["names"]["evidence"]["r1"]["voiceprint"]

    for sid, way in (("a1b2c3d4e5f6", {"profile": meetings["id"]}), ("b2b2b2b2b2b2", {})):
        voices = recording(env, sid, [(45, LOW), (5, HIGH)], wide=True)
        found = {"at": T0, "model": embedder.model, "minSeconds": 30, "voices": {str(voices[LOW]): {"seconds": 45.0, "band": "wide", "matches": [
            {"person": ada["id"], "name": ADA, "score": 0.9, "pieces": [0.9] * 4, "seconds": 45.0, "prints": 1, "against": "wide"},
            {"person": grace["id"], "name": GRACE, "score": 0.4, "pieces": [0.4] * 4, "seconds": 45.0, "prints": 1, "against": "wide", **way}]}}}
        env.app.library.set_evidence(sid, "r1", naming.VOICEPRINT, found, turns=turns_key(env.app.library.get(sid).recording("r1")))
    kept = {sid: evidence(sid) for sid in ("a1b2c3d4e5f6", "b2b2b2b2b2b2")}
    queued = []
    monkeypatch.setattr(env.app, "queue_voices", lambda *where: queued.append(where))
    (sample,) = lib.get(grace["id"])["samples"]
    assert env.ui("DELETE", f"/people/{grace['id']}/prints/{sample['id']}").status_code == 200
    assert queued == [] and {sid: evidence(sid) for sid in kept} == kept
    assert env.ui("DELETE", f"/people/{grace['id']}/profiles/{sounded['id']}").status_code == 200
    assert queued == [("b2b2b2b2b2b2", "r1")] and evidence("a1b2c3d4e5f6") == kept["a1b2c3d4e5f6"]
    assert [m["name"] for m in evidence("b2b2b2b2b2b2")["voices"]["1000"]["matches"]] == [ADA]


def test_a_meetings_evidence_kept_with_the_near_mark_names_as_if_it_had_none_while_the_guard_is_off(env, monkeypatch):
    """A build that had the guard near the line on kept ``"near"`` in a meeting's evidence, on the
    voice and on its match. Off, as the desktop ships, the voice is named by the band it was heard
    in all the same; with a window set again, it is only suggested."""
    from audiocool_desktop.library import turns_key

    voices = recording(env, "b2b2b2b2b2b2", [(45, LOW), (5, HIGH)], wide=False, title="Dial-in")
    grace = env.app.people.remember(GRACE, vector(*([1.0] * 32)), 45.0, env.app.embedder, session="s0", recording="r1", voice=1000,
                                    heard=heard("narrow", -41.0))
    found = {"at": T0, "model": env.app.embedder.model, "minSeconds": 30, "voices": {str(voices[LOW]): {
        "seconds": 45.0, "band": "narrow", "near": True,
        "matches": [{"person": grace["id"], "name": GRACE, "score": 0.95, "pieces": [0.95] * 5, "seconds": 45.0, "prints": 1, "against": "narrow", "near": True}]}}}
    lib = env.app.library
    lib.set_evidence("b2b2b2b2b2b2", "r1", naming.VOICEPRINT, found, turns=turns_key(lib.get("b2b2b2b2b2b2").recording("r1")))
    named = who(env, "b2b2b2b2b2b2")["voices"][str(voices[LOW])]
    assert (named["name"], named["source"], named["person"]) == (GRACE, "voiceprint", grace["id"]) and named["suggestions"] == []
    monkeypatch.setattr(naming, "PRINT_NEAR_DB", WINDOW)
    asked = who(env, "b2b2b2b2b2b2")["voices"][str(voices[LOW])]
    assert asked["name"] is None and [(c["name"], c["strong"]) for c in asked["suggestions"]] == [(GRACE, False)]


def test_remembering_a_voice_with_a_suggestion_is_for_the_meetings_owner_and_a_name_accepted(env):
    first = recording(env, "a1b2c3d4e5f6", [(45, LOW), (5, HIGH)], wide=True)
    r = env.ui("POST", f"/sessions/a1b2c3d4e5f6/voices/{first[LOW]}/suggestion", json={"name": GRACE, "accept": False, "remember": True})
    assert r.status_code == 400
    r = env.ui("POST", f"/sessions/a1b2c3d4e5f6/voices/{first[LOW]}/suggestion", json={"name": GRACE, "accept": True, "remember": "yes"})
    assert r.status_code == 400
    assert not (env.home / "people.json").exists()


def test_what_remembering_a_short_voice_would_do_is_said_of_the_band_it_was_heard_in(env):
    """Samples add up within a way of sounding, and ways are by band: 25 s of Grace kept from a
    meeting and 8 s of her on a phone line are two ways, neither recognized. What the page says
    remembering the second would do is said of the band it was heard in, which is measured for a
    voice too short to be matched as well, and while nobody is recognized; and where it wasn't
    measured, of the band where that is worse."""
    from audiocool_desktop.library import turns_key

    first = recording(env, "a1b2c3d4e5f6", [(25, LOW), (6, HIGH)], wide=True)
    assert env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{first[LOW]}", json={"name": GRACE, "remember": True}).status_code == 200
    (grace,) = library(env)
    second = recording(env, "b2b2b2b2b2b2", [(8, LOW), (6, HIGH)], wide=False, title="Dial-in")
    kept = env.app.library.get("b2b2b2b2b2b2").sidecar["names"]["evidence"]["r1"]["voiceprint"]["voices"]
    assert kept[str(second[LOW])] == {"seconds": 8.0, "band": "narrow"}  # nobody to match it against; its band all the same
    keep = who(env, "b2b2b2b2b2b2")["voices"][str(second[LOW])]["keep"]
    assert keep["after"][grace["id"]] == {"seconds": 25.0, "recognized": False}
    # Where matching kept no band (a version from before bands matched the session), as it would
    # stand her in the band where that is worse: remembering measures it all the same.
    older = {"at": T0, "model": env.app.embedder.model, "minSeconds": 30, "voices": {str(second[LOW]): {"seconds": 8.0}, str(second[HIGH]): {"seconds": 6.0}}}
    rec = env.app.library.get("b2b2b2b2b2b2").recording("r1")
    env.app.library.set_evidence("b2b2b2b2b2b2", "r1", naming.VOICEPRINT, older, turns=turns_key(rec))
    assert who(env, "b2b2b2b2b2b2")["voices"][str(second[LOW])]["keep"]["after"][grace["id"]] == {"seconds": 25.0, "recognized": False}
    assert env.ui("PUT", f"/sessions/b2b2b2b2b2b2/voices/{second[LOW]}", json={"name": GRACE, "remember": True}).status_code == 200
    shown = env.ui("GET", "/people").json()["people"][0]
    assert not shown["recognized"] and [(w["band"], w["seconds"]) for w in shown["profiles"]] == [("wide", 25.0), ("narrow", 8.0)]
    # Of a band nobody measured (matched by a version from before bands), for somebody known in
    # both: as it would stand them where that is worse.
    lib = env.app.people
    assert lib.after(grace["id"], "s9", "r1", 1000, 6.0, env.app.embedder, band="wide") == {"seconds": 31.0, "recognized": True}
    assert lib.after(grace["id"], "s9", "r1", 1000, 6.0, env.app.embedder) == {"seconds": 25.0, "recognized": False}


def test_a_damaged_voice_in_what_matching_kept_doesnt_stop_the_session_page(env):
    from audiocool_desktop.library import turns_key

    first = recording(env, "a1b2c3d4e5f6", [(45, LOW), (6, HIGH)], wide=True)
    rec = env.app.library.get("a1b2c3d4e5f6").recording("r1")
    env.app.library.set_evidence("a1b2c3d4e5f6", "r1", naming.VOICEPRINT, {"voices": {str(first[LOW]): [1]}}, turns=turns_key(rec))
    assert env.ui("GET", "/sessions/a1b2c3d4e5f6").status_code == 200


def test_a_voice_named_somebody_else_no_longer_says_whose_way_of_sounding_it_started(env):
    first = recording(env, "a1b2c3d4e5f6", [(45, LOW), (5, HIGH)], wide=True)
    assert env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{first[LOW]}", json={"name": GRACE, "remember": True}).status_code == 200
    second = recording(env, "b2b2b2b2b2b2", [(45, LOW), (5, HIGH)], wide=False, title="Dial-in")
    r = env.ui("POST", f"/sessions/b2b2b2b2b2b2/voices/{second[LOW]}/suggestion", json={"name": GRACE, "accept": True, "remember": True})
    assert r.json()["who"]["voices"][str(second[LOW])]["profile"]["name"] == GRACE
    # It wasn't Grace after all.
    r = env.ui("PUT", f"/sessions/b2b2b2b2b2b2/voices/{second[LOW]}", json={"name": "Hedy Lamarr"})
    assert r.status_code == 200 and r.json()["who"]["voices"][str(second[LOW])]["profile"] is None


# ---------------------------------------------------------------------------------------------
# Older libraries, older versions


def test_a_library_from_before_profiles_is_one_profile_for_each_band(tmp_path):
    from test_people import TODAY

    (tmp_path / "people.json").write_text(json.dumps(TODAY))
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    ways = lib.profiles(embedder)
    # Each person one profile, of the wide band, with their prints of every model in it.
    assert [(w["band"], w["entries"], w["recognized"]) for w in ways["p0000000000a1"]] == [("wide", ["a1", "a2"], True)]
    assert [(w["band"], w["entries"]) for w in ways["p0000000000b2"]] == [("wide", ["b1"])]
    # Matched as before.
    assert [(m["name"], m["score"], m["against"]) for m in lib.match(vector(1, 0, 0), embedder, band="wide")] == [(ADA, 1.0, "wide"), (GRACE, 0.0, "wide")]
    # A voice on a phone line remembered for Ada starts her profile there; nothing she had changes.
    lib.remember(ADA, vector(0.2, 0, 1), 40.0, embedder, session="s9", recording="r1", voice=1000, heard=NARROW)
    after = json.loads((tmp_path / "people.json").read_text())["people"][0]
    assert after["prints"][:2] == TODAY["people"][0]["prints"] and after["prints"][2]["newProfile"]["why"] == "band"


#: The published version before profiles (its people.py and naming.py are those of every version
#: since samples): the older version a library with profiles may meet.
BEFORE_PROFILES = "8287607"

#: What the older version is made to do with the library (in a process of its own, with its own
#: audiocool_desktop): say what it sees and what it matches, then remember a voice of another
#: recording for Ada, and rename Grace (each writes the file whole).
OLDER = """
import json, sys
sys.path.insert(0, sys.argv[1])
import numpy as np, audiocool_desktop
assert audiocool_desktop.__file__.startswith(sys.argv[1]), audiocool_desktop.__file__
from audiocool_desktop.people import People

class Embedder:
    model, sha256 = "stand-in-voiceprints", "0" * 64

lib, e = People(sys.argv[2]), Embedder()
seen = {"people": [(p["name"], len(p["prints"])) for p in lib.all()], "has": lib.has_prints(e),
        "match": [(m["name"], m["prints"], round(m["score"], 3)) for m in lib.match(np.array([0, 0, 1], np.float32), e)]}
lib.remember("Ada Lovelace", np.array([1, 0.2, 0], np.float32), 45.0, e, session="s9", recording="r1", voice=1000)
lib.rename(lib.named("Grace Hopper")["id"], "Grace Brewster Hopper")
print(json.dumps(seen))
"""


def test_an_older_version_matches_by_a_library_with_profiles_and_keeps_what_it_doesnt_know(tmp_path):
    """The published version's own people.py (from git, at BEFORE_PROFILES, without the network)
    reading, matching by and writing a library this version made; then this version reading it."""
    try:
        archive = subprocess.run(["git", "-C", str(ROOT.parent), "archive", BEFORE_PROFILES, "desktop/audiocool_desktop"], capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        archive = None
    if archive is None or archive.returncode != 0:
        pytest.skip(f"the published version (git {BEFORE_PROFILES}) isn't here")
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(tmp_path / "older", filter="data")
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    lib.remember(ADA, vector(1, 0, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, heard=WIDE)
    lib.remember(ADA, vector(0, 0, 1), 60.0, embedder, session="s2", recording="r1", voice=1000, heard=NARROW)  # on a phone line
    lib.remember(GRACE, vector(0, 1, 0), 60.0, embedder, session="s1", recording="r1", voice=1001, heard=WIDE)
    lib.remember(GRACE, vector(0.1, 0, 1), 60.0, embedder, session="s3", recording="r1", voice=1001, heard=WIDE)  # sounded different
    before = json.loads((tmp_path / "people.json").read_text())["people"]
    run = subprocess.run([sys.executable, "-c", OLDER, str(tmp_path / "older" / "desktop"), str(tmp_path / "people.json")],
                         capture_output=True, text=True, cwd=tmp_path, timeout=120)
    assert run.returncode == 0, run.stderr[-2000:]
    seen = json.loads(run.stdout.strip().splitlines()[-1])
    # It sees everybody's prints, the telephone's among them, and matches by all of them together, as it always did.
    assert seen["people"] == [[ADA, 2], [GRACE, 2]] and seen["has"] is True
    assert seen["match"] == [[ADA, 2, 0.707], [GRACE, 2, 0.704]]
    # What it wrote keeps what it didn't know of the prints it didn't touch; its own print has none of it.
    again = People(tmp_path / "people.json")
    ada, grace = again.named(ADA), again.named("Grace Brewster Hopper")
    assert ada["prints"][:2] == before[0]["prints"] and grace["prints"] == before[1]["prints"]
    made = ada["prints"][2]
    assert "heard" not in made and "profile" not in made
    # Read again by this version, that print is of the wide band's first profile, and Ada has her two ways still.
    ways = again.profiles(embedder)[ada["id"]]
    assert [(w["band"], len(w["entries"])) for w in ways] == [("wide", 2), ("narrow", 1)]
    assert [(w["band"], (w.get("started") or {}).get("why")) for w in again.profiles(embedder)[grace["id"]]] == [("wide", None), ("wide", "sound")]


# ---------------------------------------------------------------------------------------------
# The page


@pytest.mark.skipif(NODE is None, reason="needs Node to run the page's script")
def test_a_name_suggested_across_the_band_is_offered_with_its_band_and_kept_on_yes_by_the_owner_alone():
    from test_sharing_pages import EDITOR, NAME_FORM
    from test_loss_promise import STATIC, declaration

    across = {"name": None, "source": None, "via": None, "remembered": False,
              "suggestions": [{"name": GRACE, "source": "voiceprint", "across": True, "band": "narrow", "against": "wide"}]}
    within = {**across, "suggestions": [{"name": GRACE, "source": "voiceprint"}]}

    def form(access, voice, can=True):
        code = "\n".join(declaration((STATIC / "app.js").read_text(), n) for n in NAME_FORM)
        program = f"""'use strict';
const icon = () => raw('');
const INFO = {{ signedIn: {{ username: 'ada' }} }}, access = {json.dumps(access)}, voice = {json.dumps(voice)};
const data = {{ who: {{ voiceLibrary: true }} }};
const may = () => sessionRights(access, INFO.signedIn);
const whoOf = () => voice, plainName = () => 'Speaker 2', sampleButton = () => '';
const rememberPlan = () => ({{ can: {json.dumps(can)}, hint: '' }});
{code}
process.stdout.write(JSON.stringify(out(nameForm(1, true))));
"""
        return json.loads(subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True).stdout)

    owner = form(None, across)
    assert "Suggested (on a phone line):" in owner and "data-remember" in owner
    assert "data-remember" not in form(None, within) and "Suggested:" in form(None, within)
    assert "data-remember" not in form(None, across, can=False)  # (where the voice can't be kept, Yes only names it)
    editor = form(EDITOR, across)
    assert "data-accept" not in editor and "data-remember" not in editor and "on a phone line" not in editor


@pytest.mark.skipif(NODE is None, reason="needs Node to run the page's script")
def test_the_page_says_plainly_when_a_voice_sounded_different():
    said = run_page("app.js", ["const BAND_ON", "const BAND_HEARD", "function soundedDifferent("], [
        ["soundedDifferent", {"person": "p1", "name": GRACE, "profile": "f1", "band": "narrow", "why": "band"}],
        ["soundedDifferent", {"person": "p1", "name": GRACE, "profile": "f1", "band": "wide", "why": "sound", "alike": 0.4}],
        ["soundedDifferent", None]])
    assert said == ["Grace Hopper sounded different here (a phone line): kept as another way Grace Hopper sounds.",
                    "Grace Hopper sounded different here: kept as another way Grace Hopper sounds in a meeting.", ""]
