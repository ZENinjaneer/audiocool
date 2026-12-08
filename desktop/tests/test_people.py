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
    # Another recording is another print; the person is matched by all of them, weighted by their seconds.
    lib.remember(ADA, vector(0, 0, 1), 160.0, embedder, session="s2", recording="r1", voice=1000)
    assert len(lib.all()) == 1 and len(lib.all()[0]["prints"]) == 2 and lib.all()[0]["seconds"] == 320.0
    lib.remember(GRACE, vector(0, -1, 0), 30.0, embedder, session="s2", recording="r1", voice=1001)
    found = lib.match(vector(1, 3, 0), embedder)
    assert [(m["name"], m["prints"], m["seconds"]) for m in found] == [(ADA, 2, 320.0), (GRACE, 1, 30.0)]
    stored = people.unit(people.unit(vector(40, 120, 0)) * 160 + vector(0, 0, 1) * 160)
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


def test_a_voice_is_set_against_a_stored_print_piece_by_piece_as_well(tmp_path):
    embedder = FakeEmbedder()
    lib = People(tmp_path / "people.json")
    lib.remember(ADA, people.unit(embedder.embed(tone(10, LOW, 16_000))), 45.0, embedder, session="a1b2c3d4e5f6", recording="r1", voice=1000)
    # Voice 1 has a minute to itself: ten seconds at Ada's pitch, then ten that are more another
    # pitch than hers, three times over. Voice 2 is at her pitch for forty seconds.
    mixed = tone(10, LOW, 16_000) + 1.52 * tone(10, OTHER, 16_000)
    sound = np.concatenate([tone(10, LOW, 16_000), mixed] * 3 + [tone(40, LOW, 16_000)])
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
    first = recording(env, "a1b2c3d4e5f6", [(45, LOW), (5, 0), (45, HIGH), (5, 0), (20, OTHER)])
    assert env.ui("GET", "/people").json() == {"people": [], "enabled": True, "model": "3dspeaker-eres2net-en-voxceleb-16k", "minSeconds": 30}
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
    # A voice with too little to say can be named, not remembered.
    r = env.ui("PUT", f"/sessions/a1b2c3d4e5f6/voices/{first[OTHER]}", json={"name": "Alan Turing", "remember": True})
    assert r.status_code == 400 and r.json()["error"] == "this voice has 20 s of speech to itself; remembering a voice takes at least 30 s"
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
