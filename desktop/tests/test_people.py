"""The voice library: remembering a voice when asked, where its print is kept, and knowing it
again in another recording. The voiceprint model is a stand-in (standins.py): a voice is a tone."""

from __future__ import annotations

import json
import re
import stat

import numpy as np
import pytest

from audiocool_desktop import audio, naming, people
from audiocool_desktop.people import NotKnown, People
from audiocool_desktop.sessionfmt import BadInput
from conftest import ROOT, T0, phone_session, tone
from standins import FakeEmbedder

ADA, GRACE = "Ada Lovelace", "Grace Hopper"
LOW, HIGH, OTHER = 300.0, 600.0, 1100.0  # the pitch of Ada's voice, of Grace's, and of somebody else's


def recording(env, sid: str, parts: list[tuple[float, float]], title: str = "Standup"):
    """A session whose recording is tones one after another, ``(seconds, pitch)``, with a transcript
    that has a line and a voice for each tone (a pitch of 0 is silence, and nobody's)."""
    sound = np.concatenate([tone(seconds, pitch or 1.0) * (1.0 if pitch else 0.0) for seconds, pitch in parts])
    path = env.tmp / f"{sid}.m4a"
    audio.encode_aac(sound, path)
    data = path.read_bytes()
    total = int(sum(seconds for seconds, _ in parts) * 1000)
    session = phone_session(sid, title=title, recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": total}], notes=[])
    assert env.put_session(session, {"recording-1.m4a": len(data)}).status_code == 200
    assert env.upload(sid, "recording-1.m4a", data).status_code == 204
    lines, voices, at, known = [], [], 0, {}
    for seconds, pitch in parts:
        if pitch:
            lines.append({"s": at, "e": at + int(seconds * 1000), "t": f"{int(pitch)} hertz"})
            voices.append(known.setdefault(pitch, len(known)))
        at += int(seconds * 1000)
    env.app.library.set_transcript(sid, "r1", lines, model="talkers", model_name="Talkers", line_voices=voices)
    env.app.name_voices(sid, "r1")
    env.wait_jobs()
    return {pitch: 1000 + number for pitch, number in known.items()}


def detail(env, sid):
    return env.ui("GET", f"/sessions/{sid}").json()


def vector(*values):
    return np.array(values, np.float32)


# ---------------------------------------------------------------------------------------------
# The library itself


def test_the_voice_library_keeps_a_print_for_each_recording_a_person_was_remembered_from(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    assert lib.all() == [] and lib.names() == [] and not lib.has_prints(embedder) and not (tmp_path / "people.json").exists()
    ada = lib.remember(" Ada  Lovelace ", vector(3, 4, 0), 60.0, embedder, session="s1", recording="r1", voice=1000, title="Standup", date=T0)
    assert re.fullmatch(r"p[0-9a-f]{12}", ada["id"]) and ada["name"] == ADA
    on_disk = json.loads((tmp_path / "people.json").read_text())
    (kept,) = on_disk["people"][0]["prints"]
    assert on_disk["version"] == 1 and on_disk["people"][0]["name"] == ADA
    assert {k: kept[k] for k in ("model", "modelSha256", "seconds", "session", "recording", "voices", "title", "date")} == {
        "model": "stand-in-voiceprints", "modelSha256": "0" * 64, "seconds": 60.0, "session": "s1", "recording": "r1", "voices": [1000], "title": "Standup", "date": T0}
    assert np.allclose(people.decode(kept["vector"]), [0.6, 0.8, 0.0])  # kept as a unit vector, as the app writes one
    assert stat.S_IMODE((tmp_path / "people.json").stat().st_mode) == 0o600  # it identifies people: the owner's eyes only
    # Shown without the numbers.
    (shown,) = lib.all()
    assert shown["seconds"] == 60.0 and "vector" not in shown["prints"][0] and shown["prints"][0]["title"] == "Standup"
    # The same voice remembered again replaces its print; another voice of the same recording is averaged in.
    lib.remember(ADA, vector(1, 0, 0), 40.0, embedder, session="s1", recording="r1", voice=1000)
    assert [x["seconds"] for x in lib.all()[0]["prints"]] == [40.0]
    lib.remember("ada lovelace", vector(0, 1, 0), 120.0, embedder, session="s1", recording="r1", voice=1001)
    (merged,) = lib.get(ada["id"])["prints"]
    assert (merged["seconds"], merged["voices"]) == (160.0, [1000, 1001])
    assert np.allclose(people.decode(merged["vector"]), people.unit(vector(40, 120, 0)))
    # Another recording is another print; the person is matched by all of them, weighted by their
    # seconds (they sound alike: test_voice_profiles.py has what becomes of a voice that doesn't).
    lib.remember(ADA, vector(1, 3, 1), 160.0, embedder, session="s2", recording="r1", voice=1000)
    assert len(lib.all()) == 1 and len(lib.all()[0]["prints"]) == 2 and lib.all()[0]["seconds"] == 320.0
    lib.remember(GRACE, vector(0, -1, 0), 30.0, embedder, session="s2", recording="r1", voice=1001)
    found = lib.match(vector(1, 3, 0), embedder)
    assert [(m["name"], m["prints"], m["seconds"]) for m in found] == [(ADA, 2, 320.0), (GRACE, 1, 30.0)]
    stored = people.unit(people.unit(vector(40, 120, 0)) * 160 + people.unit(vector(1, 3, 1)) * 160)
    assert found[0]["score"] == pytest.approx(float(stored @ people.unit(vector(1, 3, 0))), abs=1e-4) and found[1]["score"] < 0
    assert lib.names() == [ADA, GRACE] and lib.named("GRACE hopper")["name"] == GRACE and lib.named("Alan Turing") is None
    # Read again from the file, it is all there.
    again = People(tmp_path / "people.json")
    assert again.all() == lib.all() and again.has_prints(embedder)


def test_people_are_renamed_and_deleted_with_their_prints(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    ada = lib.remember(ADA, vector(1, 0), 60.0, embedder, session="s1", recording="r1", voice=1000)
    grace = lib.remember(GRACE, vector(0, 1), 60.0, embedder, session="s1", recording="r1", voice=1001)
    assert lib.rename(ada["id"], " Augusta Ada King ")["name"] == "Augusta Ada King" and lib.names() == ["Augusta Ada King", GRACE]
    assert lib.rename(ada["id"], "AUGUSTA ADA KING")["name"] == "AUGUSTA ADA KING"  # her own name, typed otherwise
    with pytest.raises(BadInput, match="somebody else in the voice library is called Grace Hopper"):
        lib.rename(ada["id"], "grace hopper")
    with pytest.raises(BadInput):
        lib.rename(ada["id"], "  ")
    with pytest.raises(NotKnown):
        lib.rename("p000000000000", "Nobody")
    # A print by itself, then the person.
    lib.remember(GRACE, vector(1, 1), 45.0, embedder, session="s2", recording="r1", voice=1000)
    first = lib.get(grace["id"])["prints"][0]["id"]
    lib.delete_print(grace["id"], first)
    assert [x["session"] for x in lib.all()[1]["prints"]] == ["s2"]
    with pytest.raises(NotKnown):
        lib.delete_print(grace["id"], first)
    lib.delete(grace["id"])
    assert lib.names() == ["AUGUSTA ADA KING"] and "Grace" not in (tmp_path / "people.json").read_text()
    with pytest.raises(NotKnown):
        lib.delete(grace["id"])


def test_prints_of_another_model_are_not_compared_and_a_damaged_file_is_kept(tmp_path):
    lib, embedder, other = People(tmp_path / "people.json"), FakeEmbedder(), FakeEmbedder()
    other.model = "another-model"
    lib.remember(ADA, vector(1, 0), 60.0, embedder, session="s1", recording="r1", voice=1000)
    assert lib.match(vector(1, 0), other) == [] and not lib.has_prints(other)
    assert lib.match(vector(1, 0, 0), embedder) == []  # nor a print of another length
    lib.remember(ADA, vector(0, 1), 60.0, other, session="s1", recording="r1", voice=1000)  # beside the first: one for each model
    assert [x["model"] for x in lib.all()[0]["prints"]] == ["stand-in-voiceprints", "another-model"]
    assert lib.match(vector(1, 0), embedder)[0]["score"] == 1.0
    # A file that can't be read is never replaced by an empty one: it is set aside.
    (tmp_path / "people.json").write_text("{ this is not json")
    fresh = People(tmp_path / "people.json")
    assert fresh.all() == []
    aside = [p.name for p in tmp_path.iterdir()]
    assert len(aside) == 1 and aside[0].startswith("people.json.bad-")
    # Entries that aren't people, or prints that aren't prints, are left out.
    (tmp_path / "people.json").write_text(json.dumps({"people": [{"id": "p1", "name": ADA, "prints": [{"vector": "!!"}, {"vector": people.encode(vector(1, 0))}]},
                                                                  {"id": "p2"}, "x", {"id": 3, "name": GRACE}]}))
    assert [(p["name"], len(p["prints"])) for p in People(tmp_path / "people.json").all()] == [(ADA, 1)]


def test_a_voices_print_is_made_of_the_speech_it_has_to_itself(tmp_path):
    turns = [(0, 10_000, 1), (8_000, 12_000, 2), (20_000, 60_000, 1), (30_000, 31_000, 2), (59_000, 70_000, 1), (100_000, 100_200, 1)]
    assert people.own_speech(turns, 1) == [(0, 8_000), (20_000, 30_000), (31_000, 70_000), (100_000, 100_200)]
    assert people.own_speech(turns, 2) == [(10_000, 12_000)] and people.own_speech(turns, 3) == []
    embedder = FakeEmbedder()
    sound = np.concatenate([tone(100.2, LOW, 16_000)])
    sound[8 * 16_000:12 * 16_000] = tone(4, HIGH, 16_000)
    print_, seconds = people.voice_print(sound, turns, 1, embedder)
    # 57 s of its own (the stretch of a fifth of a second is too short to count), in pieces of ten seconds.
    assert seconds == 57.0 and embedder.calls == 6 and np.linalg.norm(print_) == pytest.approx(1.0, abs=1e-5)
    assert float(print_ @ people.unit(embedder.embed(tone(5, LOW, 16_000)))) > 0.99
    assert float(print_ @ people.unit(embedder.embed(tone(5, HIGH, 16_000)))) < 0.1
    # Too little speech of its own: no print, and how much there was.
    assert people.voice_print(sound, turns, 2, embedder) == (None, 2.0)
    assert people.voice_print(sound, [(0, 29_900, 1)], 1, embedder)[0] is None and people.voice_print(sound, [(0, 30_000, 1)], 1, embedder)[0] is not None
    # However much there is, two minutes of it are used (its longest stretches), and that is what is said to be in it.
    embedder.calls = 0
    _, used = people.voice_print(tone(900, LOW, 16_000), [(0, 100_000, 1), (200_000, 500_000, 1), (600_000, 650_000, 1)], 1, embedder)
    assert embedder.calls == 12 and used == 120.0
    assert np.array_equal(people.decode(people.encode(print_)), print_) and people.decode("not a print") is None and people.decode("") is None


def wide(sound: np.ndarray) -> np.ndarray:
    """Sound (16 kHz) with something above 4 kHz in it, as a meeting's has and a telephone line's
    hasn't: the wide band (people.heard_in). The stand-in voiceprints hear nothing above 3.2 kHz."""
    return sound + 0.1 * tone(len(sound) / 16_000 + 1, 5_000.0, 16_000)[:len(sound)]


def test_a_voice_is_set_against_a_stored_print_piece_by_piece_as_well(tmp_path):
    embedder = FakeEmbedder()
    lib = People(tmp_path / "people.json")
    lib.remember(ADA, people.unit(embedder.embed(tone(10, LOW, 16_000))), 45.0, embedder, session="a1b2c3d4e5f6", recording="r1", voice=1000)
    # Voice 1 has a minute to itself: ten seconds at Ada's pitch, then ten that are more another
    # pitch than hers, three times over. Voice 2 is at her pitch for forty seconds. Both are heard
    # in the wide band, as Ada was (her print, of an older version's, wasn't measured).
    mixed = tone(10, LOW, 16_000) + 1.52 * tone(10, OTHER, 16_000)
    sound = wide(np.concatenate([tone(10, LOW, 16_000), mixed] * 3 + [tone(40, LOW, 16_000)]))
    found = people.matches(sound, [(0, 60_000, 1), (60_000, 100_000, 2)], lib, embedder)
    one, two = found["voices"]["1"]["matches"][0], found["voices"]["2"]["matches"][0]
    # Taken together voice 1 is well over 0.70 like Ada. Piece by piece, half of it is not 0.60 like her.
    assert 0.85 < one["score"] < 0.9 and [piece >= 0.6 for piece in one["pieces"]] == [True, False] * 3 and 0.5 < one["pieces"][1] < 0.6
    assert two["score"] > 0.99 and len(two["pieces"]) == 4 and min(two["pieces"]) > 0.99
    claims = naming.voiceprint_claims(found)
    assert (claims["1"][0]["name"], claims["1"][0]["strong"], claims["2"][0]["strong"]) == (ADA, False, True)
    assert claims["1"][0]["note"] == "Piece by piece it is less sure: 3 of 6 ten-second pieces of this voice are 0.60 or more alike on their own, and most would have to be."
    assert "vector" not in json.dumps(found)  # scores are kept, never a print


def test_the_voiceprint_model_is_the_one_the_phone_pins():
    kotlin = ROOT.parent / "app" / "src" / "main" / "java" / "com" / "kjwindham" / "audiocool" / "speakers" / "VoiceModel.kt"
    if not kotlin.is_file():
        pytest.skip("the app's source isn't here")
    source = kotlin.read_text(encoding="utf-8")
    repo, revision, name, size, digest = people.MODEL
    assert f"https://huggingface.co/{repo}/resolve/{revision}" in source
    assert f'const val VOICEPRINTS = "{name}"' in source
    assert f'ModelFile(VOICEPRINTS, {size:_}, "{digest}")' in source
    assert people.SherpaEmbedder.sha256 == digest and people.MIN_SECONDS == naming.PRINT_MIN_SECONDS == 30


# ---------------------------------------------------------------------------------------------
# Through the web UI's API


def test_a_voice_is_remembered_only_when_asked_and_known_again_in_another_recording(env):
    first = recording(env, "a1b2c3d4e5f6", [(45, LOW), (5, 0), (45, HIGH), (5, 0), (4, OTHER)])
    assert env.ui("GET", "/people").json() == {"people": [], "enabled": True, "model": "3dspeaker-eres2net-en-voxceleb-16k", "minSeconds": 30,
                                               "sampleSeconds": 5}
    # Naming a voice doesn't remember it...
    assert env.ui("PUT", "/sessions/a1b2c3d4e5f6/voices/1001", json={"name": GRACE}).status_code == 200
    assert env.ui("GET", "/people").json()["people"] == [] and not (env.home / "people.json").exists()
    # ...asking does.
    d = env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{first[LOW]}", json={"name": ADA, "remember": True}).json()
    (ada,) = env.ui("GET", "/people").json()["people"]
    assert ada["name"] == ADA and ada["seconds"] == 45.0
    assert {k: ada["prints"][0][k] for k in ("session", "recording", "voices", "title", "date", "seconds")} == {
        "session": "a1b2c3d4e5f6", "recording": "r1", "voices": [1000], "title": "Standup", "date": T0, "seconds": 45.0}
    who = d["who"]["voices"]["1000"]
    assert (who["name"], who["source"], who["person"], who["remembered"]) == (ADA, "you", ada["id"], True)
    assert d["who"]["voices"]["1001"]["remembered"] is False and d["who"]["voiceLibrary"] is True and d["who"]["rememberSeconds"] == 30
    # The print is with the settings, and nowhere among the sessions.
    assert (env.home / "people.json").is_file()
    assert not any("vector" in p.read_text() for p in env.library.rglob("*.json"))
    # A voice with too little to say even for a sample can be named, not remembered.
    r = env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{first[OTHER]}", json={"name": "Alan Turing", "remember": True})
    assert r.status_code == 400 and r.json()["error"] == "this voice has 4 s of speech to itself; keeping even a sample of a voice takes 5 s"
    assert detail(env, "a1b2c3d4e5f6")["voiceNames"]["1002"] == "Speaker 3" and len(env.ui("GET", "/people").json()["people"]) == 1
    env.wait_jobs()

    # Another recording, the same two people the other way round and a stranger. It is matched by itself.
    second = recording(env, "b1b2c3d4e5f6", [(40, HIGH), (40, LOW), (40, OTHER)], title="Retro")
    d = detail(env, "b1b2c3d4e5f6")
    assert [(j["kind"], j["status"], j["info"]) for j in d["jobs"]] == [("voices", "done", "1 of 3 voices matched a remembered person.")]
    who = d["who"]["voices"]
    known = who[str(second[LOW])]
    assert (known["name"], known["source"], known["person"]) == (ADA, "voiceprint", ada["id"]) and known["confidence"] > 0.95
    assert known["why"].startswith(f"Sounds like {ADA}'s stored voice: ") and "over 40 s of speech" in known["why"]
    assert [who[str(second[p])]["name"] for p in (HIGH, OTHER)] == [None, None] and who[str(second[HIGH])]["suggestions"] == []
    assert d["session"]["voices"] == [{"id": 1000}, {"id": 1001, "name": ADA, "nameSource": "voiceprint"}, {"id": 1002}]
    assert "_Speaker names not confirmed by a person: Ada Lovelace (by voice)._" in env.ui("GET", "/sessions/b1b2c3d4e5f6/export.md").text
    # What is kept of the matching is scores, never a print.
    found = env.app.library.get("b1b2c3d4e5f6").sidecar["names"]["evidence"]["r1"]["voiceprint"]
    assert found["voices"]["1001"]["matches"][0]["name"] == ADA and found["voices"]["1001"]["seconds"] == 40.0 and "vector" not in json.dumps(found)

    # Grace is remembered too, from the first recording: "Read again" matches the second anew.
    env.ui("PUT", "/sessions/a1b2c3d4e5f6/voices/1001", json={"name": GRACE, "remember": True})
    jobs = env.ui("POST", "/sessions/b1b2c3d4e5f6/who").json()["jobs"]
    assert [j["kind"] for j in jobs] == ["voices"]
    env.wait_jobs()
    assert detail(env, "b1b2c3d4e5f6")["voiceNames"] == {"1000": GRACE, "1001": ADA, "1002": "Speaker 3"}


def test_renaming_or_deleting_a_person_reaches_the_sessions(env):
    recording(env, "a1b2c3d4e5f6", [(45, LOW), (45, HIGH)])
    env.ui("PUT", "/sessions/a1b2c3d4e5f6/voices/1000", json={"name": ADA, "remember": True})
    env.ui("PUT", "/sessions/a1b2c3d4e5f6/voices/1001", json={"name": GRACE, "remember": True})
    env.wait_jobs()
    recording(env, "b1b2c3d4e5f6", [(40, LOW), (40, HIGH)])
    recording(env, "c1b2c3d4e5f6", [(40, HIGH)])
    env.ui("PUT", "/sessions/c1b2c3d4e5f6/voices/1000", json={"name": "grace hopper"})  # picked, not remembered: still her
    assert detail(env, "c1b2c3d4e5f6")["voiceNames"] == {"1000": GRACE}  # spelled as she is known
    ada, grace = env.ui("GET", "/people").json()["people"]
    # Renamed: the voices given her, and the ones matching found, are called the new name.
    r = env.ui("PATCH", f"/people/{grace['id']}", json={"name": "Grace Brewster Hopper"})
    assert r.status_code == 200 and [p["name"] for p in r.json()["people"]] == [ADA, "Grace Brewster Hopper"]
    assert detail(env, "a1b2c3d4e5f6")["voiceNames"] == {"1000": ADA, "1001": "Grace Brewster Hopper"}
    assert detail(env, "b1b2c3d4e5f6")["voiceNames"] == {"1000": ADA, "1001": "Grace Brewster Hopper"}
    assert detail(env, "c1b2c3d4e5f6")["voiceNames"] == {"1000": "Grace Brewster Hopper"}
    assert env.ui("PATCH", f"/people/{grace['id']}", json={"name": ADA}).status_code == 400
    assert env.ui("PATCH", f"/people/{grace['id']}", json={}).status_code == 400
    assert env.ui("PATCH", "/people/p000000000000", json={"name": "Nobody"}).status_code == 404
    # Deleted, with her prints: names you gave stay, as plain names; names only matching gave go.
    assert [p["name"] for p in env.ui("DELETE", f"/people/{grace['id']}").json()["people"]] == [ADA]
    assert "Grace" not in (env.home / "people.json").read_text()
    d = detail(env, "a1b2c3d4e5f6")
    assert d["voiceNames"] == {"1000": ADA, "1001": "Grace Brewster Hopper"} and d["who"]["voices"]["1001"]["person"] is None
    assert detail(env, "b1b2c3d4e5f6")["voiceNames"] == {"1000": ADA, "1001": "Speaker 2"}
    assert env.ui("DELETE", f"/people/{grace['id']}").status_code == 404
    # One print of a person's.
    r = env.ui("DELETE", f"/people/{ada['id']}/prints/{ada['prints'][0]['id']}")
    assert r.status_code == 200 and r.json()["people"][0]["prints"] == []
    assert env.ui("DELETE", f"/people/{ada['id']}/prints/nope").status_code == 404


def test_the_voice_library_can_be_switched_off(env):
    recording(env, "a1b2c3d4e5f6", [(45, LOW), (45, HIGH)])
    env.ui("PUT", "/sessions/a1b2c3d4e5f6/voices/1000", json={"name": ADA, "remember": True})
    env.wait_jobs()
    assert env.ui("GET", "/settings").json()["voiceLibrary"] is True
    assert env.ui("PUT", "/settings", json={"voiceLibrary": False}).json()["voiceLibrary"] is False
    assert env.ui("PUT", "/settings", json={"voiceLibrary": 0}).status_code == 400
    assert env.ui("GET", "/people").json()["enabled"] is False and len(env.ui("GET", "/people").json()["people"]) == 1  # kept until deleted
    # Nothing is matched, and nothing can be remembered.
    recording(env, "b1b2c3d4e5f6", [(40, LOW), (40, HIGH)])
    d = detail(env, "b1b2c3d4e5f6")
    assert d["jobs"] == [] and d["voiceNames"] == {"1000": "Speaker 1", "1001": "Speaker 2"} and d["who"]["voiceLibrary"] is False
    r = env.ui("PUT", "/sessions/b1b2c3d4e5f6/voices/1001", json={"name": GRACE, "remember": True})
    assert r.status_code == 400 and "switched off" in r.json()["error"]
    assert env.ui("PUT", "/sessions/b1b2c3d4e5f6/voices/1001", json={"name": GRACE}).status_code == 200  # naming still works
    # The setting outlives a restart.
    env.close()
    env.open()
    assert env.ui("GET", "/settings").json()["voiceLibrary"] is False
    env.ui("PUT", "/settings", json={"voiceLibrary": True})
    assert [j["kind"] for j in env.ui("POST", "/sessions/b1b2c3d4e5f6/who").json()["jobs"]] == ["voices"]
    env.wait_jobs()
    assert detail(env, "b1b2c3d4e5f6")["voiceNames"] == {"1000": ADA, "1001": GRACE}


def test_the_screen_and_a_print_together(env):
    """One meeting's voice, named by its print and by the screen: together when they agree,
    neither when they don't."""
    recording(env, "a1b2c3d4e5f6", [(45, LOW)])
    env.ui("PUT", "/sessions/a1b2c3d4e5f6/voices/1000", json={"name": ADA, "remember": True})
    env.wait_jobs()
    recording(env, "b1b2c3d4e5f6", [(40, LOW)])
    lib = env.app.library

    def screen_says(who):
        from audiocool_desktop.library import turns_key

        found = {"detector": "google-meet", "tiles": [], "voices": {"1000": {"speechMs": 40000, "aloneMs": 39000, "markedMs": 39000, "names": [{"name": who, "ms": 38000}]}}}
        lib.set_evidence("b1b2c3d4e5f6", "r1", naming.SCREEN, found, turns=turns_key(lib.get("b1b2c3d4e5f6").recording("r1")))
        return detail(env, "b1b2c3d4e5f6")

    d = screen_says(ADA)
    who = d["who"]["voices"]["1000"]
    assert (who["name"], who["source"]) == (ADA, "voiceprint+screen") and d["session"]["voices"] == [{"id": 1000, "name": ADA, "nameSource": "voiceprint+screen"}]
    assert "(by voice and from the screen)" in env.ui("GET", "/sessions/b1b2c3d4e5f6/export.md").text
    d = screen_says(GRACE)
    who = d["who"]["voices"]["1000"]
    assert who["name"] is None and who["conflict"] and d["session"]["voices"] == [{"id": 1000}]
    assert [(s["source"], s["name"]) for s in who["suggestions"]] == [("voiceprint", ADA), ("screen", GRACE)]


# ---------------------------------------------------------------------------------------------
# Samples: voices with less than thirty seconds of their own, which add up


def test_a_short_voice_is_kept_as_a_sample_and_matched_nowhere_until_samples_add_up(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    ada = lib.remember(ADA, vector(1, 0, 0), 18.46, embedder, session="s1", recording="r1", voice=1002, title="Standup", date=T0)
    # Kept beside the prints, of the same shape, its seconds rounded down; the person has no print.
    record = json.loads((tmp_path / "people.json").read_text())["people"][0]
    assert record["prints"] == [] and [x["seconds"] for x in record["samples"]] == [18.4]
    assert {k: record["samples"][0][k] for k in ("model", "modelSha256", "session", "recording", "voices", "title", "date")} == {
        "model": "stand-in-voiceprints", "modelSha256": "0" * 64, "session": "s1", "recording": "r1", "voices": [1002], "title": "Standup", "date": T0}
    # A person of the library by name, shown with the sample (never its numbers), and not recognized.
    (shown,) = lib.all()
    assert shown["prints"] == [] and shown["seconds"] == 18.4 and "vector" not in shown["samples"][0] and shown["samples"][0]["voices"] == [1002]
    assert lib.names() == [ADA] and lib.named("ada lovelace")["id"] == ada["id"] and lib.only_named(ADA)["id"] == ada["id"]
    assert lib.standing(embedder) == {ada["id"]: {"seconds": 18.4, "recognized": False}}
    assert lib.match(vector(1, 0, 0), embedder) == [] and not lib.has_prints(embedder)
    # A second sample, from another recording, takes her over the line: matched from now on.
    lib.remember(ADA, vector(1, 0, 0), 12.0, embedder, session="s2", recording="r1", voice=1000)
    assert lib.standing(embedder) == {ada["id"]: {"seconds": 30.4, "recognized": True}} and lib.has_prints(embedder)
    (found,) = lib.match(vector(1, 0, 0), embedder)
    assert (found["name"], found["score"], found["seconds"], found["prints"], found["samples"]) == (ADA, 1.0, 30.4, 0, 2)
    # Read again from the file, it is all there.
    assert People(tmp_path / "people.json").all() == lib.all()


def test_samples_add_up_with_prints_and_each_other_weighted_by_their_seconds(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    lib.remember(ADA, vector(1, 0, 0), 60.0, embedder, session="s1", recording="r1", voice=1000)
    lib.remember(ADA, vector(0, 1, 0), 20.0, embedder, session="s2", recording="r1", voice=1000)
    lib.remember(GRACE, vector(0, 0, 1), 18.0, embedder, session="s3", recording="r1", voice=1000)
    lib.remember(GRACE, vector(0, 1, 1), 12.0, embedder, session="s4", recording="r1", voice=1001)
    probe = people.unit(vector(1, 2, 3))
    found = {m["name"]: m for m in lib.match(probe, embedder)}
    # Each second of speech counts the same, whether a print or a sample holds it.
    assert found[ADA]["score"] == pytest.approx(float(people.unit(vector(60, 20, 0)) @ probe), abs=1e-4)
    assert found[GRACE]["score"] == pytest.approx(float(people.unit(vector(0, 0, 18) + people.unit(vector(0, 1, 1)) * 12) @ probe), abs=1e-4)
    assert (found[ADA]["seconds"], found[ADA]["prints"], found[ADA]["samples"]) == (80.0, 1, 1) and found[GRACE]["seconds"] == 30.0
    # A person with prints alone is matched as before, with no word of samples.
    lib.remember("Alan Turing", vector(1, 1, 0), 40.0, embedder, session="s5", recording="r1", voice=1000)
    assert "samples" not in next(m for m in lib.match(probe, embedder) if m["name"] == "Alan Turing")


def test_less_than_the_least_is_not_kept_even_as_a_sample(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    assert people.SAMPLE_MIN_SECONDS == 5
    with pytest.raises(BadInput, match="this voice has 4 s of speech to itself; keeping even a sample of a voice takes 5 s"):
        lib.remember(ADA, vector(1, 0), 4.99, embedder, session="s1", recording="r1", voice=1000)
    assert lib.all() == [] and not (tmp_path / "people.json").exists()
    lib.remember(ADA, vector(1, 0), 5.0, embedder, session="s1", recording="r1", voice=1000)
    assert [x["seconds"] for x in lib.all()[0]["samples"]] == [5.0]
    # A print of a voice to be kept as a sample is made from five seconds of its own speech, one
    # piece of its own length (eight seconds are one piece too)...
    sound = tone(40, LOW, 16_000)
    assert people.voice_print(sound, [(0, 4_900, 1)], 1, embedder, least=people.SAMPLE_MIN_SECONDS) == (None, 4.9)
    for ms in (5_000, 8_000):
        embedder.calls = 0
        made, seconds = people.voice_print(sound, [(0, ms, 1)], 1, embedder, least=people.SAMPLE_MIN_SECONDS)
        assert made is not None and seconds == ms / 1000 and embedder.calls == 1
        assert float(made @ people.unit(embedder.embed(tone(5, LOW, 16_000)))) > 0.99
    # ...while a voice is matched, as before, only on thirty.
    assert people.voice_print(sound, [(0, 29_900, 1)], 1, embedder)[0] is None and people.voice_pieces(sound, [(0, 20_000, 1)], 1, embedder) == ([], 20.0)


def test_the_same_voice_of_the_same_recording_counts_once(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    ada = lib.remember(ADA, vector(1, 0), 18.0, embedder, session="s1", recording="r1", voice=1000)
    lib.remember(ADA, vector(1, 0), 18.0, embedder, session="s1", recording="r1", voice=1000)
    lib.remember(ADA, vector(1, 0), 17.0, embedder, session="s1", recording="r1", voice=1000)  # (its turns corrected since)
    assert [x["seconds"] for x in lib.get(ada["id"])["samples"]] == [17.0] and not lib.standing(embedder)[ada["id"]]["recognized"]
    # Where she would stand: the same voice again replaces its 17 s; another voice of the recording adds to them.
    assert lib.after(ada["id"], "s1", "r1", 1000, 20.0, embedder) == {"seconds": 20.0, "recognized": False}
    assert lib.after(ada["id"], "s1", "r1", 1001, 15.0, embedder) == {"seconds": 32.0, "recognized": True}
    # Another voice of the same recording is averaged in; together they are a print once they come to thirty seconds.
    lib.remember(ADA, vector(0, 1), 15.0, embedder, session="s1", recording="r1", voice=1001)
    who = lib.get(ada["id"])
    assert "samples" not in who and [(x["seconds"], x["voices"]) for x in who["prints"]] == [(32.0, [1000, 1001])]
    assert np.allclose(people.decode(who["prints"][0]["vector"]), people.unit(vector(17, 15)))
    # A print remembered again from too little (a correction took speech from it) is a sample again;
    # what the other voice gave stays in it.
    lib.remember(ADA, vector(1, 0), 12.0, embedder, session="s1", recording="r1", voice=1000)
    lib.remember(ADA, vector(1, 0), 6.0, embedder, session="s1", recording="r1", voice=1001)
    who = lib.get(ada["id"])
    assert who["prints"] == [] and [(x["seconds"], x["voices"]) for x in who["samples"]] == [(18.0, [1000, 1001])]


def test_remembering_one_voice_again_keeps_what_the_other_voice_of_its_recording_gave(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    ada = lib.remember(ADA, vector(1, 0), 20.0, embedder, session="s1", recording="r1", voice=1000)
    lib.remember(ADA, vector(0, 1), 15.0, embedder, session="s1", recording="r1", voice=1001)
    # Each voice's part is kept with the print (never shown), and the print is made of them.
    (made,) = lib.get(ada["id"])["prints"]
    assert [(p["voices"], p["seconds"]) for p in made["parts"]] == [([1000], 20.0), ([1001], 15.0)] and "parts" not in lib.all()[0]["prints"][0]
    lib.remember(ADA, vector(1, 0), 20.0, embedder, session="s1", recording="r1", voice=1000)
    (made,) = lib.get(ada["id"])["prints"]
    assert (made["seconds"], made["voices"], lib.standing(embedder)[ada["id"]]["recognized"]) == (35.0, [1000, 1001], True)
    assert [(p["voices"], p["seconds"]) for p in made["parts"]] == [([1001], 15.0), ([1000], 20.0)]
    assert np.allclose(people.decode(made["vector"]), people.unit(vector(20, 15)))
    # A print two voices gave before parts were kept can't be taken apart: one of its voices
    # remembered again replaces it whole, as it always did (less is counted, never more).
    legacy = {**made, "voices": [1000, 1001], "seconds": 35.0}
    legacy.pop("parts")
    lib.get(ada["id"])["prints"] = [legacy]
    lib.remember(ADA, vector(1, 0), 20.0, embedder, session="s1", recording="r1", voice=1000)
    assert [(x["seconds"], x["voices"]) for x in lib.get(ada["id"])["samples"]] == [(20.0, [1000])]


def test_a_meeting_counts_once_however_many_recordings_of_it_gave_samples(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    # One meeting heard twice (two channels): her voice has another number in each recording.
    ada = lib.remember(ADA, vector(1, 0), 16.0, embedder, session="s1", recording="r1", voice=1000)
    lib.remember(ADA, vector(1, 0), 16.0, embedder, session="s1", recording="r2", voice=1003)
    assert lib.standing(embedder)[ada["id"]] == {"seconds": 16.0, "recognized": False} and lib.match(vector(1, 0), embedder) == []
    assert lib.after(ada["id"], "s1", "r3", 1006, 20.0, embedder) == {"seconds": 20.0, "recognized": False}
    # Another meeting adds to it: the most of each.
    lib.remember(ADA, vector(1, 0), 14.0, embedder, session="s2", recording="r1", voice=1000)
    assert lib.standing(embedder)[ada["id"]] == {"seconds": 30.0, "recognized": True}
    # (The stored voice is still all of them, weighted by their seconds.)
    assert lib.match(vector(1, 0), embedder)[0]["seconds"] == 46.0


def test_two_recordings_of_one_session_remembered_through_the_page_count_once(env):
    from audiocool_desktop import audio
    from conftest import phone_session

    sound = np.concatenate([tone(16, LOW), np.zeros(2 * 44_100, np.float32), tone(40, HIGH)])
    audio.encode_aac(sound, env.tmp / "twice.m4a")
    data = (env.tmp / "twice.m4a").read_bytes()
    recs = [{"id": rid, "file": f"recording-{n}.m4a", "createdAt": T0, "durationMs": 58_000} for n, rid in ((1, "r1"), (2, "r2"))]
    assert env.put_session(phone_session("f1b2c3d4e5f6", recordings=recs, notes=[]), {"recording-1.m4a": len(data), "recording-2.m4a": len(data)}).status_code == 200
    for name in ("recording-1.m4a", "recording-2.m4a"):
        assert env.upload("f1b2c3d4e5f6", name, data).status_code == 204
    for rid in ("r1", "r2"):
        env.app.library.set_transcript("f1b2c3d4e5f6", rid, [{"s": 0, "e": 16_000, "t": "a"}, {"s": 18_000, "e": 58_000, "t": "b"}],
                                       model="talkers", model_name="Talkers", line_voices=[0, 1])
        env.app.name_voices("f1b2c3d4e5f6", rid)
    env.wait_jobs()
    who = detail(env, "f1b2c3d4e5f6")["who"]["voices"]
    hers = sorted(int(v) for v, w in who.items() if w["keep"]["seconds"] == 16.0)
    assert len(hers) == 2
    env.ui("PUT", f"/sessions/f1b2c3d4e5f6/voices/{hers[0]}", json={"name": ADA, "remember": True})
    (ada,) = env.ui("GET", "/people").json()["people"]
    # The page is told that her voice in the other recording would bring her to 16 s, not 32.
    assert detail(env, "f1b2c3d4e5f6")["who"]["voices"][str(hers[1])]["keep"]["after"] == {ada["id"]: {"seconds": 16.0, "recognized": False}}
    env.ui("PUT", f"/sessions/f1b2c3d4e5f6/voices/{hers[1]}", json={"name": ADA, "remember": True})
    env.wait_jobs()
    (ada,) = env.ui("GET", "/people").json()["people"]
    assert (len(ada["samples"]), ada["seconds"], ada["voiceSeconds"], ada["recognized"]) == (2, 32.0, 16.0, False)


def test_a_voice_is_matched_only_on_thirty_seconds_of_its_own_whoever_the_library_recognizes(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    lib.remember(ADA, people.unit(embedder.embed(tone(10, LOW, 16_000))), 18.0, embedder, session="s1", recording="r1", voice=1000)
    lib.remember(ADA, people.unit(embedder.embed(tone(10, LOW, 16_000))), 14.0, embedder, session="s2", recording="r1", voice=1000)
    assert lib.has_prints(embedder)
    # Her own pitch in both voices: the one of 29.9 s alone is measured and not judged, the one of 30 s is.
    # (Each has its band measured, for what remembering it would do: a tone has nothing above 4 kHz.)
    sound = np.concatenate([tone(29.9, LOW, 16_000), np.zeros(16_000, np.float32), tone(30, LOW, 16_000)])
    found = people.matches(sound, [(0, 29_900, 1), (30_900, 60_900, 2)], lib, embedder)
    assert found["minSeconds"] == 30 and found["voices"]["1"] == {"seconds": 29.9, "band": "narrow"}
    assert found["voices"]["2"]["seconds"] == 30.0 and found["voices"]["2"]["matches"][0]["name"] == ADA


def test_samples_count_for_their_own_model_only(tmp_path):
    lib, embedder, other = People(tmp_path / "people.json"), FakeEmbedder(), FakeEmbedder()
    other.model = "another-model"
    ada = lib.remember(ADA, vector(1, 0), 18.0, other, session="s1", recording="r1", voice=1000)
    lib.remember(ADA, vector(1, 0), 14.0, embedder, session="s2", recording="r1", voice=1000)
    assert lib.standing(embedder)[ada["id"]] == {"seconds": 14.0, "recognized": False} and lib.match(vector(1, 0), embedder) == []
    assert lib.standing(other)[ada["id"]] == {"seconds": 18.0, "recognized": False} and lib.sampled_in(ada["id"], embedder) == {"s2"}
    assert lib.after(ada["id"], "s1", "r1", 1000, 16.0, embedder, band="wide") == {"seconds": 30.0, "recognized": True}  # (another model's sample isn't replaced)


def test_prints_of_another_length_than_the_embedders_dont_have_a_person_recognized(tmp_path):
    class Sized(FakeEmbedder):
        dim = 32

    lib, embedder = People(tmp_path / "people.json"), Sized()
    ada = lib.remember(ADA, vector(1, 0, 0), 18.0, embedder, session="s1", recording="r1", voice=1000)
    lib.remember(ADA, vector(1, 0, 0), 14.0, embedder, session="s2", recording="r1", voice=1000)
    assert lib.standing(embedder)[ada["id"]] == {"seconds": 0.0, "recognized": False} and not lib.has_prints(embedder)
    lib.remember(GRACE, np.ones(32, np.float32), 30.0, embedder, session="s1", recording="r1", voice=1001)
    assert lib.standing(embedder)[lib.named(GRACE)["id"]]["recognized"] and people.SherpaEmbedder.dim == 192


def test_damaged_seconds_of_a_sample_count_for_nothing(tmp_path):
    embedder = FakeEmbedder()
    base = {"model": embedder.model, "modelSha256": embedder.sha256, "recording": "r1", "voices": [1000], "addedAt": 0, "vector": people.encode(vector(1, 0))}
    damaged = [{**base, "id": f"x{i}", "session": f"s{i}", "seconds": seconds} for i, seconds in enumerate([1e9, -80, "n/a", "18", True, None, float("nan"), 30.0, 4.0])]
    good = {**base, "id": "ok", "session": "s9", "seconds": 18.0}
    print_without_seconds = {k: v for k, v in {**base, "id": "old", "session": "s10", "vector": people.encode(vector(0, 1))}.items() if k != "seconds"}
    (tmp_path / "people.json").write_text(json.dumps({"version": 1, "people": [
        {"id": "p1", "name": ADA, "prints": [], "samples": [*damaged, good]},
        {"id": "p2", "name": GRACE, "prints": [print_without_seconds], "samples": [{**base, "id": "neg", "session": "s11", "seconds": -80}]}]}))
    lib = People(tmp_path / "people.json")
    # None of them can have her recognized, or raise where she is shown; the good one counts.
    assert lib.standing(embedder) == {"p1": {"seconds": 18.0, "recognized": False}, "p2": {"seconds": 1.0, "recognized": True}}
    (ada, grace) = lib.all()
    assert [x["id"] for x in ada["samples"]] == ["ok"] and ada["seconds"] == 18.0 and grace["samples"] == []
    # Grace's old print without seconds is matched as it always was, not turned round by the negative sample.
    assert lib.match(vector(0, 1), embedder)[0]["score"] == 1.0
    # They stay in the file, as they were.
    lib.rename("p1", "Ada King")
    assert len(json.loads((tmp_path / "people.json").read_text())["people"][0]["samples"]) == 10


def test_a_sample_is_deleted_as_a_print_is(tmp_path):
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    lib.remember(ADA, vector(1, 0), 18.0, embedder, session="s1", recording="r1", voice=1000)
    ada = lib.remember(ADA, vector(1, 0), 14.0, embedder, session="s2", recording="r1", voice=1000)
    assert lib.standing(embedder)[ada["id"]]["recognized"]
    first, second = (x["id"] for x in lib.get(ada["id"])["samples"])
    lib.delete_print(ada["id"], first)
    assert [x["session"] for x in lib.all()[0]["samples"]] == ["s2"] and lib.standing(embedder)[ada["id"]] == {"seconds": 14.0, "recognized": False}
    assert lib.match(vector(1, 0), embedder) == []
    with pytest.raises(NotKnown):
        lib.delete_print(ada["id"], first)
    lib.delete_print(ada["id"], second)
    # The person stays, as one whose prints are all deleted does; the file has no empty list of samples.
    assert lib.names() == [ADA] and "samples" not in json.loads((tmp_path / "people.json").read_text())["people"][0]


#: A people.json as the app wrote it before samples, by hand where it may be: a print without
#: its seconds, one of another model, a key this version doesn't know.
TODAY = {"version": 1, "people": [
    {"id": "p0000000000a1", "name": ADA, "createdAt": T0, "updatedAt": T0, "noPicture": True, "somethingNew": {"kept": True},
     "prints": [{"id": "a1", "model": "stand-in-voiceprints", "modelSha256": "0" * 64, "vector": people.encode(vector(1, 0, 0)), "seconds": 45.0,
                 "session": "s1", "recording": "r1", "voices": [1000], "title": "Standup", "date": T0, "addedAt": T0},
                {"id": "a2", "model": "another-model", "modelSha256": "1" * 64, "vector": people.encode(vector(0, 1, 0)), "seconds": 90.0,
                 "session": "s2", "recording": "r1", "voices": [1000], "title": "Retro", "date": T0, "addedAt": T0}]},
    {"id": "p0000000000b2", "name": GRACE, "createdAt": T0, "updatedAt": T0,
     "prints": [{"id": "b1", "model": "stand-in-voiceprints", "modelSha256": "0" * 64, "vector": people.encode(vector(0, 0, 1)),
                 "session": "s1", "recording": "r1", "voices": [1001], "addedAt": T0}]}]}


def test_the_people_already_in_the_library_go_on_as_they_were(tmp_path):
    (tmp_path / "people.json").write_text(json.dumps(TODAY))
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    # Each is recognized by their prints (Grace's has no seconds, and counts as before), and matched as before.
    assert lib.standing(embedder) == {"p0000000000a1": {"seconds": 45.0, "recognized": True}, "p0000000000b2": {"seconds": 1.0, "recognized": True}}
    assert [(m["name"], m["score"], m["seconds"], m["prints"], "samples" in m) for m in lib.match(vector(1, 0, 0), embedder)] == [
        (ADA, 1.0, 45.0, 1, False), (GRACE, 0.0, 1.0, 1, False)]
    assert [(p["name"], len(p["prints"]), p["samples"], p["seconds"]) for p in lib.all()] == [(ADA, 2, [], 135.0), (GRACE, 1, [], 0.0)]
    # A thirty-second voice remembered for one of them changes nothing else of the file.
    lib.remember(GRACE, vector(0, 0, 1), 30.0, embedder, session="s3", recording="r1", voice=1000)
    after = json.loads((tmp_path / "people.json").read_text())
    assert after["version"] == 1 and after["people"][0] == TODAY["people"][0]
    assert {k: v for k, v in after["people"][1].items() if k not in ("prints", "updatedAt")} == {k: v for k, v in TODAY["people"][1].items() if k not in ("prints", "updatedAt")}
    assert after["people"][1]["prints"][0] == TODAY["people"][1]["prints"][0] and after["people"][1]["prints"][1]["seconds"] == 30.0
    assert not any("samples" in p for p in after["people"])


#: The last commit before samples, whose people.py is the older version a library may meet.
BEFORE_SAMPLES = "3755514"

#: What the older version is made to do with the library (run in a process of its own, with its
#: own audiocool_desktop): say what it sees, then remember Grace's voice of a recording one of
#: her samples is from, as a print, and rename Ada (each writes the file whole).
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
        "match": [(m["name"], m["prints"]) for m in lib.match(np.array([1, 1, 1], np.float32), e)]}
grace = lib.named("Grace Hopper")
lib.remember("Grace Hopper", np.array([0, 0, 1], np.float32), 40.0, e, session="s1", recording="r1", voice=1002)
lib.rename(lib.named("Ada Lovelace")["id"], "Ada King")
print(json.dumps(seen))
"""


def test_an_older_version_reads_a_library_with_samples_without_harm(tmp_path):
    """The previous version's own people.py (from git, at BEFORE_SAMPLES, without the network),
    reading, matching by and writing a library with samples; then this version reading it again."""
    import io
    import subprocess
    import sys
    import tarfile

    try:
        archive = subprocess.run(["git", "-C", str(ROOT.parent), "archive", BEFORE_SAMPLES, "desktop/audiocool_desktop"], capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        archive = None
    if archive is None or archive.returncode != 0:
        pytest.skip(f"the previous version (git {BEFORE_SAMPLES}) isn't here")
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(tmp_path / "older", filter="data")
    lib, embedder = People(tmp_path / "people.json"), FakeEmbedder()
    lib.remember(ADA, vector(1, 0, 0), 60.0, embedder, session="s1", recording="r1", voice=1000)
    lib.remember(ADA, vector(0, 1, 0), 20.0, embedder, session="s2", recording="r1", voice=1000)
    lib.remember(GRACE, vector(0, 0, 1), 18.0, embedder, session="s1", recording="r1", voice=1001)
    lib.remember(GRACE, vector(0, 0, 1), 15.0, embedder, session="s2", recording="r1", voice=1001)  # recognized here, by samples alone
    assert lib.standing(embedder)[lib.named(GRACE)["id"]] == {"seconds": 33.0, "recognized": True}
    run = subprocess.run([sys.executable, "-c", OLDER, str(tmp_path / "older" / "desktop"), str(tmp_path / "people.json")],
                         capture_output=True, text=True, cwd=tmp_path, timeout=120)
    assert run.returncode == 0, run.stderr[-2000:]
    seen = json.loads(run.stdout.strip().splitlines()[-1])
    # Everybody is there by name; Grace, with samples alone, has no prints, so the older version
    # matches nobody on less than thirty seconds: Ada by her print alone, Grace not at all.
    assert seen == {"people": [[ADA, 1], [GRACE, 0]], "has": True, "match": [[ADA, 1]]}
    # What it wrote keeps the samples. Its print of Grace's, of a recording a sample of hers is
    # from, stands for that recording: the sample beside it no longer counts, as it may hold the same speech.
    again = People(tmp_path / "people.json")
    ada, grace = again.named("Ada King"), again.named(GRACE)
    assert [x["seconds"] for x in ada["samples"]] == [20.0] and [x["seconds"] for x in grace["samples"]] == [18.0, 15.0]
    assert again.standing(embedder)[grace["id"]] == {"seconds": 55.0, "recognized": True}
    assert next(m for m in again.match(vector(0, 0, 1), embedder) if m["name"] == GRACE)["samples"] == 1


def test_a_voice_of_thirty_seconds_is_remembered_as_before(env):
    recording(env, "a1b2c3d4e5f6", [(30, LOW), (12, HIGH)])
    env.ui("PUT", "/sessions/a1b2c3d4e5f6/voices/1000", json={"name": ADA, "remember": True})
    (record,) = json.loads((env.home / "people.json").read_text())["people"]
    assert set(record) == {"id", "name", "createdAt", "updatedAt", "prints"} and record["prints"][0]["seconds"] == 30.0
    (ada,) = env.ui("GET", "/people").json()["people"]
    assert (ada["recognized"], ada["voiceSeconds"], ada["samples"], len(ada["prints"])) == (True, 30.0, [], 1)
    env.wait_jobs()


def test_samples_from_two_meetings_add_up_to_a_person_recognized_in_a_third(env):
    first = recording(env, "a1b2c3d4e5f6", [(18, LOW), (2, 0), (40, HIGH)])
    who = detail(env, "a1b2c3d4e5f6")["who"]
    # What the page is told: what remembering each voice would keep, the least and the most.
    assert (who["rememberSeconds"], who["sampleSeconds"]) == (30, 5) and who["library"] == []
    assert who["voices"][str(first[LOW])]["keep"] == {"seconds": 18.0, "after": {}} and who["voices"][str(first[HIGH])]["keep"]["seconds"] == 40.0
    d = env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{first[LOW]}", json={"name": ADA, "remember": True}).json()
    env.wait_jobs()
    (ada,) = env.ui("GET", "/people").json()["people"]
    assert (ada["recognized"], ada["voiceSeconds"], ada["prints"], [x["seconds"] for x in ada["samples"]]) == (False, 18.0, [], [18.0])
    mine = d["who"]["voices"][str(first[LOW])]
    assert (mine["name"], mine["person"], mine["remembered"], mine["keep"]["after"]) == (ADA, ada["id"], True, {ada["id"]: {"seconds": 18.0, "recognized": False}})
    assert d["who"]["library"] == [{"id": ada["id"], "name": ADA, "seconds": 18.0, "recognized": False}] and ADA in d["who"]["people"]
    # Not recognized: a meeting where she speaks long enough to be matched isn't matched against
    # her. Its voices' bands are measured all the same (for what remembering one would do): one job.
    recording(env, "b1b2c3d4e5f6", [(40, LOW)], title="Retro")
    env.wait_jobs()
    d = detail(env, "b1b2c3d4e5f6")
    assert [j["kind"] for j in d["jobs"]] == ["voices"] and d["voiceNames"] == {"1000": "Speaker 1"}
    assert (d["who"]["voices"]["1000"]["name"], d["who"]["voices"]["1000"]["source"]) == (None, None)
    # A second sample, from another meeting, takes her over the line.
    second = recording(env, "c1b2c3d4e5f6", [(14, LOW), (2, 0), (40, HIGH)], title="Planning")
    env.ui("PUT", f"/sessions/c1b2c3d4e5f6/voices/{second[LOW]}", json={"name": "ada lovelace", "remember": True})
    env.wait_jobs()
    (ada,) = env.ui("GET", "/people").json()["people"]
    assert (ada["recognized"], ada["voiceSeconds"], len(ada["samples"])) == (True, 32.0, 2)
    # Matched again, the meeting where she spoke for forty seconds names her by her voice.
    env.ui("POST", "/sessions/b1b2c3d4e5f6/who")
    env.wait_jobs()
    known = detail(env, "b1b2c3d4e5f6")["who"]["voices"]["1000"]
    assert (known["name"], known["source"], known["person"]) == (ADA, "voiceprint", ada["id"]) and known["confidence"] > 0.95
    # Only the meetings her samples came from were matched again by themselves, not the one where she spoke for forty seconds.
    assert [j["kind"] for j in detail(env, "b1b2c3d4e5f6")["jobs"]] == ["voices", "voices"]  # (its bands measured, and "Read again")
    # One sample deleted, she isn't recognized any more.
    r = env.ui("DELETE", f"/people/{ada['id']}/prints/{ada['samples'][0]['id']}")
    assert r.status_code == 200 and r.json()["people"][0]["recognized"] is False and len(r.json()["people"][0]["samples"]) == 1


def test_samples_coming_to_enough_have_the_meetings_they_came_from_matched_again(env):
    def matched(sid):
        return sum(1 for j in detail(env, sid)["jobs"] if j["kind"] == "voices")

    # In the first meeting Ada says 18 s as one voice, and 35 s more that were heard as another
    # (a pitch of hers a little higher: to the stand-in, the same voice).
    first = recording(env, "a1b2c3d4e5f6", [(18, LOW), (2, 0), (35, LOW + 50), (2, 0), (40, HIGH)])
    env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{first[LOW]}", json={"name": ADA, "remember": True})
    env.wait_jobs()
    assert detail(env, "a1b2c3d4e5f6")["voiceNames"][str(first[LOW + 50])] == "Speaker 2"
    recording(env, "b1b2c3d4e5f6", [(40, LOW)], title="Retro")  # where she speaks, but no sample of hers is from
    env.wait_jobs()
    # (Its voices' bands were measured when it came: she is in the library, not recognized.)
    before = {sid: matched(sid) for sid in ("a1b2c3d4e5f6", "b1b2c3d4e5f6")}
    # A sample from another meeting takes her over the line: the first meeting is matched again by
    # itself, and her other voice there is named by her voice. The other meeting isn't.
    second = recording(env, "c1b2c3d4e5f6", [(14, LOW), (2, 0), (40, HIGH)], title="Planning")
    env.ui("PUT", f"/sessions/c1b2c3d4e5f6/voices/{second[LOW]}", json={"name": ADA, "remember": True})
    env.wait_jobs()
    assert matched("a1b2c3d4e5f6") == before["a1b2c3d4e5f6"] + 1 and matched("b1b2c3d4e5f6") == before["b1b2c3d4e5f6"] == 1
    other = detail(env, "a1b2c3d4e5f6")["who"]["voices"][str(first[LOW + 50])]
    assert (other["name"], other["source"]) == (ADA, "voiceprint")
    assert detail(env, "b1b2c3d4e5f6")["voiceNames"] == {"1000": "Speaker 1"}
    # Recognized already, a further sample has nothing matched again but its own meeting.
    third = recording(env, "d1b2c3d4e5f6", [(12, LOW), (2, 0), (40, HIGH)], title="Review")
    env.ui("PUT", f"/sessions/d1b2c3d4e5f6/voices/{third[LOW]}", json={"name": ADA, "remember": True})
    env.wait_jobs()
    # (The second meeting's two: its bands measured when it came, and matched with her sample.)
    assert (matched("a1b2c3d4e5f6"), matched("c1b2c3d4e5f6")) == (before["a1b2c3d4e5f6"] + 1, 2)


def test_names_a_persons_voice_gave_go_when_they_are_recognized_no_longer(env):
    first = recording(env, "a1b2c3d4e5f6", [(18, LOW), (2, 0), (40, HIGH)])
    env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{first[LOW]}", json={"name": ADA, "remember": True})
    second = recording(env, "c1b2c3d4e5f6", [(14, LOW), (2, 0), (40, HIGH)], title="Planning")
    env.ui("PUT", f"/sessions/c1b2c3d4e5f6/voices/{second[LOW]}", json={"name": ADA, "remember": True})
    env.wait_jobs()
    # Recognized: a later meeting names her by her voice; in another she is named by hand.
    recording(env, "b1b2c3d4e5f6", [(40, LOW)], title="Retro")
    recording(env, "d1b2c3d4e5f6", [(40, LOW)], title="Review")
    env.ui("PUT", "/sessions/d1b2c3d4e5f6/voices/1000", json={"name": ADA})
    env.wait_jobs()
    (ada,) = env.ui("GET", "/people").json()["people"]
    assert [detail(env, sid)["who"]["voices"]["1000"]["source"] for sid in ("b1b2c3d4e5f6", "d1b2c3d4e5f6")] == ["voiceprint", "you"]
    # The sample that held her over the line deleted: the name her voice gave goes; those given by hand stay.
    r = env.ui("DELETE", f"/people/{ada['id']}/prints/{ada['samples'][1]['id']}")
    assert r.json()["people"][0]["recognized"] is False
    env.wait_jobs()
    assert detail(env, "b1b2c3d4e5f6")["voiceNames"] == {"1000": "Speaker 1"} and detail(env, "b1b2c3d4e5f6")["session"]["voices"] == [{"id": 1000}]
    for sid, voice in (("a1b2c3d4e5f6", str(first[LOW])), ("d1b2c3d4e5f6", "1000")):
        w = detail(env, sid)["who"]["voices"][voice]
        assert (w["name"], w["source"], w["person"]) == (ADA, "you", ada["id"])
    # "Read again" there has nobody recognized to match against, and nothing found before names
    # anybody: it only measures the voices' bands again, and names nobody.
    assert [j["kind"] for j in env.ui("POST", "/sessions/b1b2c3d4e5f6/who").json()["jobs"]] == ["voices"]
    env.wait_jobs()
    assert detail(env, "b1b2c3d4e5f6")["voiceNames"] == {"1000": "Speaker 1"}
    # Recognized again by a print of 31 s alone (her other sample deleted too), which is then
    # remembered again from less speech (its transcript done again): a sample, and the name goes again.
    env.ui("DELETE", f"/people/{ada['id']}/prints/{ada['samples'][0]['id']}")
    long = recording(env, "e1b2c3d4e5f6", [(31, LOW), (2, 0), (40, HIGH)], title="Long")
    env.ui("PUT", f"/sessions/e1b2c3d4e5f6/voices/{long[LOW]}", json={"name": ADA, "remember": True})
    env.ui("POST", "/sessions/b1b2c3d4e5f6/who")
    env.wait_jobs()
    assert detail(env, "b1b2c3d4e5f6")["who"]["voices"]["1000"]["source"] == "voiceprint"
    env.app.library.set_transcript("e1b2c3d4e5f6", "r1", [{"s": 0, "e": 20_000, "t": "a"}, {"s": 33_000, "e": 73_000, "t": "b"}],
                                   model="talkers", model_name="Talkers", line_voices=[0, 1])
    env.wait_jobs()
    env.ui("PUT", f"/sessions/e1b2c3d4e5f6/voices/{long[LOW]}", json={"name": ADA, "remember": True})
    env.wait_jobs()
    (ada,) = env.ui("GET", "/people").json()["people"]
    assert (ada["prints"], [x["seconds"] for x in ada["samples"]], ada["recognized"]) == ([], [20.0], False)
    assert detail(env, "b1b2c3d4e5f6")["voiceNames"] == {"1000": "Speaker 1"}


def test_a_sample_whose_meeting_was_deleted_is_passed_over_when_its_person_is_matched_again(env):
    first = recording(env, "a1b2c3d4e5f6", [(18, LOW), (2, 0), (40, HIGH)])
    env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{first[LOW]}", json={"name": ADA, "remember": True})
    env.wait_jobs()
    assert env.ui("DELETE", "/sessions/a1b2c3d4e5f6").status_code == 200
    second = recording(env, "c1b2c3d4e5f6", [(14, LOW), (2, 0), (40, HIGH)], title="Planning")
    r = env.ui("PUT", f"/sessions/c1b2c3d4e5f6/voices/{second[LOW]}", json={"name": ADA, "remember": True})
    env.wait_jobs()
    (ada,) = env.ui("GET", "/people").json()["people"]
    assert r.status_code == 200 and ada["recognized"] and env.app.match_where_sampled(ada["id"], but="c1b2c3d4e5f6") == []


def test_read_again_takes_back_a_name_matching_gave_somebody_who_isnt_recognized(env):
    from audiocool_desktop.library import turns_key

    voices = recording(env, "b1b2c3d4e5f6", [(40, LOW)], title="Retro")
    grace = env.app.people.remember(GRACE, vector(*([1.0] * 32)), 12.0, env.app.embedder, session="s0", recording="r1", voice=1000)
    # What matching found when she was recognized (another version, a file put back), kept in the meeting.
    found = {"at": T0, "model": env.app.embedder.model, "minSeconds": 30, "voices": {str(voices[LOW]): {"seconds": 40.0, "matches": [
        {"person": grace["id"], "name": GRACE, "score": 0.99, "pieces": [0.99] * 4, "seconds": 40.0, "prints": 1}]}}}
    lib = env.app.library
    lib.set_evidence("b1b2c3d4e5f6", "r1", naming.VOICEPRINT, found, turns=turns_key(lib.get("b1b2c3d4e5f6").recording("r1")))
    assert detail(env, "b1b2c3d4e5f6")["voiceNames"] == {"1000": GRACE} and not env.app.people.has_prints(env.app.embedder)
    assert [j["kind"] for j in env.ui("POST", "/sessions/b1b2c3d4e5f6/who").json()["jobs"]] == ["voices"]
    env.wait_jobs()
    assert detail(env, "b1b2c3d4e5f6")["voiceNames"] == {"1000": "Speaker 1"}
