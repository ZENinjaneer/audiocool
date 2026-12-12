"""Saying who really said a line of a transcript: to one of the meeting's voices, a person of the
voice library, a name typed in or a new speaker; a line or the rest of its turn; given back. What
the phone, the figures and the names then get, and what outlasts the screen read again, voices
matched again, voices told apart afresh and a transcript made again. Stand-ins throughout."""

from __future__ import annotations

import copy
import json

import pytest

from audiocool_desktop import naming
from audiocool_desktop import sessionfmt as fmt
from audiocool_desktop.library import SIDECAR, Library, turns_key
from conftest import PEOPLE, T0, Env, phone_session, tone
from test_rooms import HEARD, SPOKEN, imported, meeting, room, sound_file, studio  # noqa: F401 - room is a fixture

ADA, GRACE = PEOPLE[:2]
#: The lines of the meeting of test_rooms.HEARD and SPOKEN, and who the model that tells voices
#: apart has for each: w0-w9 w11 w13-w22 (voice 1000), w30-w35 (nobody), w50-w59 w60-w69 (voice 1001).
MACHINE = [1000, 1000, 1000, None, 1001, 1001]


@pytest.fixture
def two(tmp_path):
    """A recording of two voices with no picture, its words by one model and its voices by another."""
    env = studio(tmp_path, heard=HEARD, spoken=SPOKEN)
    sid, d = imported(env, sound_file(tmp_path, 72))
    env.sid, env.rid = sid, d["session"]["recordings"][0]["id"]
    assert d["speakers"][env.rid] == MACHINE
    yield env
    env.close()


def say(env, lines, sid=None, rid=None, **to):
    """Says who said lines (by number) of a recording, as the page does; the page's answer."""
    sid, rid = sid or env.sid, rid or env.rid
    transcript = env.ui("GET", f"/sessions/{sid}").json()["session"]["recordings"][0]["transcript"]
    return env.ui("PUT", f"/sessions/{sid}/recordings/{rid}/speakers", json={"lines": lines, "s": [transcript[i]["s"] for i in lines],
                                                                            "e": [transcript[i]["e"] for i in lines], **to})


def sidecar(env, sid=None) -> dict:
    return json.loads((env.app.library.get(sid or env.sid).folder / SIDECAR).read_text())


def phone(env, sid=None) -> dict:
    return env.client.get(f"/api/v1/sessions/{sid or env.sid}", headers=env.auth).json()["session"]


def test_one_line_to_another_voice_of_the_meeting(two):
    r = say(two, [2], voice=1001)
    assert r.status_code == 200, r.text
    d = r.json()
    # That line alone: nothing goes looking for others like it.
    assert d["speakers"][two.rid] == [1000, 1000, 1001, None, 1001, 1001]
    assert d["corrected"] == {two.rid: {"2": 1000}} and d["summary"]["recordings"][0]["speakersCorrected"] == 1
    # The machine's turns are kept as they were; what the person said is kept beside them.
    record = sidecar(two)["transcripts"][two.rid]
    assert [turn[2] for turn in record["speakers"]] == [1000, 1000, 1000, 1001, 1001]
    assert [(c["s"], c["t"], c["voice"]) for c in record["corrections"]["lines"]] == [(13_000, " ".join(f"w{i}" for i in range(13, 23)), 1001)]
    # The phone gets valid turns, one for each line that is somebody's, and the voices they name.
    session = phone(two)
    assert session["recordings"][0]["speakers"] == [[0, 9_800, 1000], [11_000, 11_800, 1000], [13_000, 22_800, 1001], [50_000, 59_800, 1001], [60_000, 69_800, 1001]]
    assert session["voices"] == [{"id": 1000}, {"id": 1001}]
    # The figures follow: the line's words and time are the other voice's now.
    words = {tuple(row["voices"]): row["words"] for row in d["statistics"]["rows"]}
    assert words == {(1000,): 11, (1001,): 30, (): 6}
    # (The model that told the voices apart heard the first voice then: that time is not the first voice's now.)
    speech = {tuple(row["voices"]): row["speechMs"] for row in d["statistics"]["rows"]}
    assert speech[(1000,)] < 12_000 and speech[(1001,)] >= 29_000
    assert d["who"]["voices"]["1001"]["speechMs"] == 3 * 9_800 and d["who"]["voices"]["1000"]["speechMs"] == 9_800 + 800
    md = two.ui("GET", f"/sessions/{two.sid}/export.md").text
    assert "- [00:13] **Speaker 2:** w13" in md
    # The phone, sending back what it has, changes none of it.
    base = Library._base(two.app.library.get(two.sid))
    assert "voices" not in base and "speakers" not in base["recordings"][0]
    assert two.put_session(dict(base, updatedAt=base["updatedAt"] + 1000)).status_code == 200
    again = two.put_session(dict(session, updatedAt=base["updatedAt"] + 2000))
    assert again.status_code == 200 and two.ui("GET", f"/sessions/{two.sid}").json()["speakers"][two.rid] == [1000, 1000, 1001, None, 1001, 1001]
    # And after a restart.
    two.close()
    two.open()
    assert two.ui("GET", f"/sessions/{two.sid}").json()["speakers"][two.rid] == [1000, 1000, 1001, None, 1001, 1001]


def test_a_line_and_the_rest_of_its_turn_to_a_new_speaker_and_back(two):
    d = say(two, [1, 2], new=True).json()
    # A voice of its own, numbered after the others; the first line of the turn is as it was.
    assert d["speakers"][two.rid] == [1000, 1002, 1002, None, 1001, 1001]
    assert d["voiceNames"] == {"1000": "Speaker 1", "1001": "Speaker 2", "1002": "Speaker 3"}
    assert sidecar(two)["transcripts"][two.rid]["corrections"]["voices"] == [1002]
    session = phone(two)
    assert session["voices"] == [{"id": 1000}, {"id": 1001}, {"id": 1002}]
    assert [turn[2] for turn in session["recordings"][0]["speakers"]] == [1000, 1002, 1002, 1001, 1001]
    # It can be named like any voice.
    d = two.ui("PUT", f"/sessions/{two.sid}/voices/1002", json={"name": GRACE}).json()
    assert d["voiceNames"]["1002"] == GRACE
    # Given back, one line at a time: the machine's voice again; the voice the correction made
    # goes with its last line, and the name given to it with it.
    d = say(two, [1], back=True).json()
    assert d["speakers"][two.rid] == [1000, 1000, 1002, None, 1001, 1001] and d["corrected"] == {two.rid: {"2": 1000}}
    d = say(two, [2], back=True).json()
    assert d["speakers"][two.rid] == MACHINE and d["corrected"] == {} and d["voiceNames"] == {"1000": "Speaker 1", "1001": "Speaker 2"}
    assert phone(two)["voices"] == [{"id": 1000}, {"id": 1001}] and "1002" not in sidecar(two).get("names", {}).get("given", {})
    assert [turn[2] for turn in phone(two)["recordings"][0]["speakers"]] == [1000, 1000, 1000, 1001, 1001]
    # The line nobody was heard saying, given to a new speaker nobody has named: theirs in the
    # figures, not "not attributed", for a person said so. (The new speaker's number is not the
    # one given back: a number a correction made is never made again.)
    d = say(two, [3], new=True).json()
    rows = {(row["kind"], tuple(row["voices"])): row["words"] for row in d["statistics"]["rows"]}
    assert rows == {("person", (1000,)): 21, ("person", (1001,)): 20, ("person", (1003,)): 6}


def test_a_line_nobody_was_heard_saying_can_be_somebodys_and_a_typed_name_is_one_voice(two):
    # The line nobody was heard saying, said to be Grace's: nobody is called that, so a voice is
    # made with her name, a name a person gave.
    d = say(two, [3], name=GRACE).json()
    assert d["speakers"][two.rid] == [1000, 1000, 1000, 1002, 1001, 1001] and d["voiceNames"]["1002"] == GRACE
    assert d["who"]["voices"]["1002"]["source"] == "you" and d["corrected"] == {two.rid: {"3": None}}
    # Her name typed again, however it is written, is the same voice.
    d = say(two, [0], name="  grace   HOPPER ").json()
    assert d["speakers"][two.rid] == [1002, 1000, 1000, 1002, 1001, 1001] and len(d["voiceNames"]) == 3
    # A name a voice already goes by is that voice.
    two.ui("PUT", f"/sessions/{two.sid}/voices/1001", json={"name": ADA})
    d = say(two, [1], name=ADA).json()
    assert d["speakers"][two.rid] == [1002, 1001, 1000, 1002, 1001, 1001] and len(d["voiceNames"]) == 3
    # The words nobody had are hers in the figures, with no "not attributed" left.
    assert {tuple(row["voices"]): row["words"] for row in d["statistics"]["rows"]} == {(1002,): 16, (1001,): 21, (1000,): 10}


def test_a_person_of_the_voice_library(two):
    person = two.app.people.remember(ADA, two.embedder.embed(tone(3, 300, 16_000)), 40, two.embedder, session="x", recording="r1", voice=0)
    d = say(two, [4], person=person["id"]).json()
    assert d["speakers"][two.rid] == [1000, 1000, 1000, None, 1002, 1001] and d["voiceNames"]["1002"] == ADA
    who = d["who"]["voices"]["1002"]
    assert (who["source"], who["person"], who["remembered"]) == ("you", person["id"], True)
    assert {"id": person["id"], "name": ADA, "seconds": 40.0, "recognized": True} in d["who"]["library"]
    # So renaming the person renames the voice, as with a voice named after them.
    assert two.ui("PATCH", f"/people/{person['id']}", json={"name": "Ada King"}).status_code == 200
    assert two.ui("GET", f"/sessions/{two.sid}").json()["voiceNames"]["1002"] == "Ada King"
    # A name typed that is somebody's of the voice library is that person; again, the voice is the same one.
    d = say(two, [5], name="ada king").json()
    assert d["speakers"][two.rid] == [1000, 1000, 1000, None, 1002, 1002]
    assert say(two, [5], person="nobody-of-that-id").status_code == 404


def test_what_is_refused(two):
    transcript = two.ui("GET", f"/sessions/{two.sid}").json()["session"]["recordings"][0]["transcript"]
    path = f"/sessions/{two.sid}/recordings/{two.rid}/speakers"
    line = {"lines": [2], "s": [transcript[2]["s"]], "e": [transcript[2]["e"]]}
    # A transcript that changed since the page had it: 409, for the page to show it afresh.
    r = two.ui("PUT", path, json={**line, "s": [transcript[2]["s"] + 1], "voice": 1001})
    assert r.status_code == 409 and "changed" in r.json()["error"]
    assert two.ui("PUT", path, json={**line, "e": [transcript[2]["e"] - 1], "voice": 1001}).status_code == 409
    assert two.ui("PUT", path, json={"lines": [99], "s": [0], "e": [0], "voice": 1001}).status_code == 409
    assert two.ui("PUT", path, json={"lines": [], "s": [], "e": [], "voice": 1001}).status_code == 400
    assert two.ui("PUT", path, json={"lines": [2], "s": [transcript[2]["s"]], "voice": 1001}).status_code == 400  # (no ends)
    assert two.ui("PUT", path, json={**line, "voice": 4242}).status_code == 404
    assert two.ui("PUT", path, json=line).status_code == 400
    assert two.ui("PUT", path, json={**line, "name": "  "}).status_code == 400
    assert two.ui("PUT", f"/sessions/{two.sid}/recordings/nope/speakers", json={"lines": [0], "s": [0], "e": [0], "new": True}).status_code == 404
    assert two.remote.put(f"/ui/api{path}", headers={"X-AudioCool": "1"}, json={**line, "new": True}).status_code == 403
    assert two.ui("GET", f"/sessions/{two.sid}").json()["speakers"][two.rid] == MACHINE


def test_a_transcript_made_on_the_phone(env):
    # Without speakers: the desktop makes a copy of it, as it does when a line's words are
    # corrected, and its lines' speakers are the desktop's from then on.
    lines = [{"s": 0, "e": 900, "t": "first words"}, {"s": 1000, "e": 1900, "t": "second words"}]
    env.put_session(phone_session(recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 2000,
                                               "transcript": lines, "transcriptModel": "parakeet-unified-en-0.6b"}]))
    d = env.ui("GET", "/sessions/a1b2c3d4e5f6").json()
    assert d["summary"]["recordings"][0]["cannotCorrectSpeakers"] is None
    d = say(env, [1], sid="a1b2c3d4e5f6", rid="r1", name=ADA).json()
    assert d["speakers"]["r1"] == [None, 1000] and d["voiceNames"] == {"1000": ADA}
    info = d["summary"]["recordings"][0]
    assert (info["transcriptSource"], info["modelName"], info["edited"]) == ("phone-edited", "Parakeet 0.6B (phone)", False)
    session = phone(env, "a1b2c3d4e5f6")
    assert session["recordings"][0]["speakers"] == [[1000, 1900, 1000]] and session["voices"] == [{"id": 1000, "name": ADA}]
    assert session["recordings"][0]["transcript"] == lines
    # Given back, the phone's lines have no speaker again.
    d = say(env, [1], sid="a1b2c3d4e5f6", rid="r1", back=True).json()
    assert "r1" not in d["speakers"] and "speakers" not in phone(env, "a1b2c3d4e5f6")["recordings"][0] and "voices" not in phone(env, "a1b2c3d4e5f6")

    # With the phone's own speakers, which follow its reading of the audio: the desktop leaves them be, and says why.
    env.put_session(phone_session("b1b1b1b1b1b1", recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 2000,
                                                               "transcript": lines, "speakers": [[0, 1500, 0], [1500, 2000, 1]]}]) | {"voices": [{"id": 0}, {"id": 1, "name": GRACE}]})
    d = env.ui("GET", "/sessions/b1b1b1b1b1b1").json()
    why = d["summary"]["recordings"][0]["cannotCorrectSpeakers"]
    assert why.startswith("Who said each line of this recording was worked out on the phone")
    r = say(env, [1], sid="b1b1b1b1b1b1", rid="r1", voice=1)
    assert r.status_code == 400 and r.json()["error"] == why
    assert phone(env, "b1b1b1b1b1b1")["recordings"][0]["speakers"] == [[0, 1500, 0], [1500, 2000, 1]]


def test_corrections_outlast_the_screen_read_again_voices_matched_again_and_names_given(room):
    sid, d = imported(room, room.video)
    rid = d["session"]["recordings"][0]["id"]
    room.sid, room.rid = sid, rid
    machine = d["speakers"][rid]
    assert machine == [1000, 1000, 1000, 1001, 1001, 1001, 1002, 1002, 1002, 1002]
    # Two lines of the second voice at Ada's tile said to be the first one's.
    before = naming.section(sidecar(room, sid))["evidence"][rid][naming.SCREEN]["voices"]["1000"]["names"][0]["ms"]
    say(room, [3], voice=1000)
    d = say(room, [5], voice=1000).json()
    expected = [1000, 1000, 1000, 1000, 1001, 1000, 1002, 1002, 1002, 1002]
    assert d["speakers"][rid] == expected
    # The screen's evidence was measured against the turns as they are now, at once: the first
    # voice spoke longer while Ada's tile was marked. Grace's voice is hers still.
    evidence = naming.section(sidecar(room, sid))["evidence"][rid]
    assert evidence[naming.SCREEN]["turns"] == turns_key(room.app.library.get(sid).recording(rid))
    assert evidence[naming.SCREEN]["voices"]["1000"]["names"][0]["ms"] > before + 8_000
    assert d["voiceNames"]["1002"] == GRACE and d["who"]["voices"]["1002"]["source"] == "screen"
    # Reading the screen again: the machine's speakers are made again, the person's lines stay.
    assert [j["kind"] for j in room.ui("POST", f"/sessions/{sid}/who").json()["jobs"]] == ["screen"]
    room.wait_jobs()
    d = room.ui("GET", f"/sessions/{sid}").json()
    assert d["speakers"][rid] == expected and d["voiceNames"]["1002"] == GRACE and set(d["corrected"][rid]) == {"3", "5"}
    # Naming a voice, and remembering it, which matches the voices again: the lines stay.
    d = room.ui("PUT", f"/sessions/{sid}/voices/1002", json={"name": GRACE, "remember": True}).json()
    room.wait_jobs()
    d = room.ui("GET", f"/sessions/{sid}").json()
    assert d["speakers"][rid] == expected and [j["kind"] for j in d["jobs"]][-1] == "voices" and d["jobs"][-1]["status"] == "done"
    evidence = naming.section(sidecar(room, sid))["evidence"][rid]
    assert evidence[naming.VOICEPRINT]["turns"] == turns_key(room.app.library.get(sid).recording(rid))
    # The voices told apart again by the same model: the same voices, so the same lines.
    room.ui("POST", f"/sessions/{sid}/speakers")
    room.wait_jobs()
    d = room.ui("GET", f"/sessions/{sid}").json()
    assert d["speakers"][rid] == expected and d["voiceNames"]["1002"] == GRACE


def test_a_correction_queues_matching_and_nothing_else(two, monkeypatch):
    person = two.app.people.remember(ADA, two.embedder.embed(tone(3, 300, 16_000)), 40, two.embedder, session="x", recording="r1", voice=0)
    assert person
    recaps = []
    monkeypatch.setattr(two.app, "queue_recap", lambda sid, again=False: recaps.append(sid) or [])
    before = len(two.app.jobs.for_session(two.sid))
    say(two, [2], voice=1001)
    two.wait_jobs()
    jobs = two.app.jobs.for_session(two.sid)[before:]
    # Matching against the voice library, on the turns as they now are, and no summary.
    assert [(j["kind"], j["status"]) for j in jobs] == [("voices", "done")] and recaps == []
    found = naming.section(sidecar(two))["evidence"][two.rid][naming.VOICEPRINT]
    assert found["turns"] == turns_key(two.app.library.get(two.sid).recording(two.rid))
    # (A job that changes the transcript or its speakers still has the summary written again.)
    two.ui("POST", f"/sessions/{two.sid}/speakers")
    two.wait_jobs()
    assert recaps == [two.sid]


def test_the_words_of_a_corrected_line_corrected_too(two):
    say(two, [4], voice=1000)
    r = two.ui("PATCH", f"/sessions/{two.sid}/recordings/{two.rid}/transcript/4", json={"text": "fifty and on", "s": 50_000})
    assert r.status_code == 200
    d = two.ui("GET", f"/sessions/{two.sid}").json()
    assert d["speakers"][two.rid] == [1000, 1000, 1000, None, 1000, 1001] and d["corrected"] == {two.rid: {"4": 1001}}
    # And it holds when the speakers are made again from the same turns.
    two.ui("POST", f"/sessions/{two.sid}/who")
    two.wait_jobs()
    assert two.ui("GET", f"/sessions/{two.sid}").json()["speakers"][two.rid] == [1000, 1000, 1000, None, 1000, 1001]


def test_voices_told_apart_afresh(two):
    # Voice 1000 is named Ada. A line of 1001's is said to be hers, another a new speaker's, and
    # one of hers 1001's (unnamed); the line nobody was heard saying, 1001's too.
    two.ui("PUT", f"/sessions/{two.sid}/voices/1000", json={"name": ADA})
    say(two, [4], voice=1000)
    say(two, [5], new=True)
    say(two, [0, 3], voice=1001)
    d = two.ui("GET", f"/sessions/{two.sid}").json()
    assert d["speakers"][two.rid] == [1001, 1000, 1000, 1001, 1000, 1002]
    # The page is told what there is to lose, before the voices are told apart again.
    assert d["summary"]["recordings"][0]["speakersCorrected"] == 4
    # Told apart afresh, the model hears it otherwise: the first ten seconds are one voice, the
    # rest of the first speaker's words another's with the second speaker's, which it hears
    # changing hands at 55 s.
    two.engines[2].heard = [(0, 9_900, 0), (13_000, 23_000, 1), (50_000, 55_000, 1), (55_000, 70_000, 2)]
    two.ui("POST", f"/sessions/{two.sid}/speakers")
    two.wait_jobs()
    d = two.ui("GET", f"/sessions/{two.sid}").json()
    lines = d["session"]["recordings"][0]["transcript"]
    # Line w50-w59 is cut at 55 s; both of its pieces are what was said of it: Ada's, who is now
    # a voice of her own (the voices she had are gone, and so is her name with them; a person
    # gave it, so it stays with her lines). The new speaker's line is still the new speaker's.
    # The lines given to the unnamed voice 1001, which is gone, are the machine's again.
    said = [(seg["t"].split()[0], d["voiceNames"].get(str(v)) if v is not None else None) for seg, v in zip(lines, d["speakers"][two.rid])]
    machine = {v for v in d["speakers"][two.rid]}
    assert [t for t, _ in said] == ["w0", "w11", "w13", "w30", "w50", "w55", "w60"]
    assert [who for _, who in said[4:6]] == [ADA, ADA] and said[6][1].startswith("Speaker") and said[3][1] is None
    record = sidecar(two)["transcripts"][two.rid]
    assert sorted(record["corrections"]["voices"]) == sorted({c["voice"] for c in record["corrections"]["lines"]}) and len(record["corrections"]["voices"]) == 2
    assert {(c["t"].split()[0], c["voice"] in record["corrections"]["voices"]) for c in record["corrections"]["lines"]} == {("w50", True), ("w55", True), ("w60", True)}
    assert d["corrected"][two.rid].keys() == {"4", "5", "6"}
    # The phone gets turns whose voices are all among its voices.
    session = phone(two)
    assert {turn[2] for turn in session["recordings"][0]["speakers"]} <= {v["id"] for v in session["voices"]} and machine - {None} <= {v["id"] for v in session["voices"]}


def test_transcribed_again(two):
    say(two, [2], voice=1001)
    say(two, [4], new=True)
    # Another model that writes the same lines: the person's lines are its lines too, and stay.
    two.ui("POST", f"/sessions/{two.sid}/transcribe", json={"model": "fake-fast", "recordingIds": None})
    two.wait_jobs()
    d = two.ui("GET", f"/sessions/{two.sid}").json()
    assert d["summary"]["recordings"][0]["model"] == "fake-fast" and d["speakers"][two.rid] == [1000, 1000, 1001, None, 1002, 1001]
    # One whose lines come out otherwise at the end: a line of other times or words is another
    # line (w49-w58 is not w50-w59, nor is w59-w68), and the voice a correction made goes with
    # the last of its lines. The line that comes out the same stays as it was said.
    two.engines[1].spoken = [(0, 10_000), (11_000, 12_000), (13_000, 23_000), (30_000, 36_000), (49_000, 70_000)]
    two.ui("POST", f"/sessions/{two.sid}/transcribe", json={"model": "fake-fast", "recordingIds": None})
    two.wait_jobs()
    d = two.ui("GET", f"/sessions/{two.sid}").json()
    lines = d["session"]["recordings"][0]["transcript"]
    assert [lines[int(i)]["t"] for i in d["corrected"][two.rid]] == [" ".join(f"w{i}" for i in range(13, 23))]
    assert d["speakers"][two.rid][int(next(iter(d["corrected"][two.rid])))] == 1001
    assert 1002 not in d["speakers"][two.rid] and "1002" not in d["voiceNames"]


def test_a_damaged_record_of_corrections_is_cleaned(two):
    say(two, [2], voice=1001)
    path = two.app.library.get(two.sid).folder / SIDECAR
    raw = json.loads(path.read_text())
    first = two.ui("GET", f"/sessions/{two.sid}").json()["session"]["recordings"][0]["transcript"][0]
    # Lines that aren't corrections, one to a voice that is nowhere, and voices made that are no voices or nobody's.
    raw["transcripts"][two.rid]["corrections"]["lines"] += [{"s": "x"}, {"s": 0, "e": 10, "t": "w0", "voice": -1}, "nonsense",
                                                            {"s": first["s"], "e": first["e"], "t": first["t"], "voice": 5555, "at": 1}]
    raw["transcripts"][two.rid]["corrections"]["voices"] = [True, 1002, "1003"]
    path.write_text(json.dumps(raw))
    two.app.library.refresh(force=True)
    d = two.ui("GET", f"/sessions/{two.sid}").json()
    # The line given to a voice that is nowhere has the machine's; the page doesn't call it corrected.
    assert d["speakers"][two.rid] == [1000, 1000, 1001, None, 1001, 1001] and d["corrected"] == {two.rid: {"2": 1000}}
    # What the phone is sent, as it is sent and after a write: those turns, and those voices.
    for _ in range(2):
        session = phone(two)
        assert session["recordings"][0]["speakers"] == [[0, 9_800, 1000], [11_000, 11_800, 1000], [13_000, 22_800, 1001], [50_000, 59_800, 1001], [60_000, 69_800, 1001]]
        assert session["voices"] == [{"id": 1000}, {"id": 1001}]
        two.ui("PATCH", f"/sessions/{two.sid}", json={"title": "Renamed"})


# ---------------------------------------------------------------------------------------------
# The library itself: lines that overlap, voices that go, a phone's copy, numbers made once


SID = "a1b2c3d4e5f6"
SPANS = [(0, 900), (1000, 1900), (2000, 2900), (3000, 3900), (4000, 4900)]


def library(tmp_path, spans=SPANS, voices=(0, 0, 1, 1, None), words=None, recs=("r1",), probe=None) -> Library:
    """A library with a session of ``recs``, each transcribed on the desktop with ``spans`` as its
    lines and their speakers told apart afterwards (``voices``, as the model numbers them)."""
    lib = Library(tmp_path / "library", probe_duration=probe)
    lib.put_session(phone_session(SID, recordings=[{"id": r, "file": f"recording-{n + 1}.m4a", "createdAt": T0, "durationMs": 100_000}
                                                   for n, r in enumerate(recs)], notes=[]), {})
    for r in recs:
        lib.set_transcript(SID, r, [{"s": s, "e": e, "t": words[k] if words else f"w{s // 1000}"} for k, (s, e) in enumerate(spans)],
                           "m", "M", line_voices=list(voices), speakers_from="talkers", audioDurationMs=100_000)
    return lib


def give(lib, rid, lines, to):
    rec = lib.get(SID).recording(rid)
    return lib.set_line_speakers(SID, rid, lines, [rec["transcript"][i]["s"] for i in lines], to, [rec["transcript"][i]["e"] for i in lines])


def who(lib, rid="r1") -> list:
    return fmt.line_voices(lib.get(SID).recording(rid))


def on_disk(lib) -> tuple[dict, dict]:
    folder = lib.get(SID).folder
    return json.loads((folder / "session.json").read_text()), json.loads((folder / SIDECAR).read_text())


def valid(session: dict) -> bool:
    """What the phone's decoder and the desktop's readers need: each voice once, and every turn's voice among them."""
    ids = [v["id"] for v in session.get("voices", [])]
    return len(ids) == len(set(ids)) and all(rec.get("speakers") != [] and all(t[2] in ids and t[1] >= t[0] for t in rec.get("speakers") or [])
                                             for rec in session["recordings"])


@pytest.mark.parametrize("steps", [
    [([0], {"voice": 1001}), ([0], {"new": True}), ([0], None)],
    [([2, 3, 4], {"name": "Zed Quill"}), ([3], None), ([2, 4], None)],
    [([4], {"new": True}), ([4], None)],
    [([1], {"voice": 1000})],  # the machine's own voice: given back, so nothing
])
def test_given_back_the_session_is_as_it_was(tmp_path, steps):
    lib = library(tmp_path)
    before, _ = on_disk(lib)
    for lines, to in steps[:-1]:
        give(lib, "r1", lines, to)
        assert valid(on_disk(lib)[0])
    give(lib, "r1", *steps[-1])
    after, side = on_disk(lib)
    assert after == before and "corrections" not in side["transcripts"]["r1"]


def test_lines_that_overlap_in_time_are_other_lines(tmp_path):
    # Two people at once, in a transcript made speaker by speaker: a long line of one voice and a
    # short one of another within its times, whose word is among its words.
    lib = library(tmp_path, spans=[(0, 5000), (2000, 2500), (6000, 7000)], voices=(0, 1, 0), words=["so yeah I think okay we go", "okay", "fine"])
    before, _ = on_disk(lib)
    give(lib, "r1", [0], {"new": True})
    assert who(lib) == [1002, 1001, 1000] and lib.get(SID).corrected_lines("r1") == {0: 1000}
    # The short line's words corrected into words of the long one: still another line.
    lib.edit_transcript_line(SID, "r1", 1, "okay we", 2000)
    assert who(lib) == [1002, 1001, 1000] and lib.get(SID).corrected_lines("r1") == {0: 1000}
    lib.edit_transcript_line(SID, "r1", 1, "okay", 2000)
    give(lib, "r1", [0], None)
    after, side = on_disk(lib)
    assert after["recordings"] == before["recordings"] and after["voices"] == before["voices"] and "corrections" not in side["transcripts"]["r1"]


def test_lines_cut_where_the_speaker_changes_keep_what_was_said_of_them(tmp_path):
    lib = library(tmp_path, spans=[(0, 5000), (2000, 2500), (6000, 7000)], voices=(0, 1, 0), words=["so yeah I think okay we go", "okay", "fine"])
    give(lib, "r1", [0], {"new": True})
    record = lib.get(SID).desktop_transcript("r1")
    # The speakers made again, the long line cut in two; the short one, which overlaps it, as it was.
    cut = [{"s": 0, "e": 2900, "t": "so yeah I think"}, {"s": 2000, "e": 2500, "t": "okay"}, {"s": 3000, "e": 5000, "t": "okay we go"}, {"s": 6000, "e": 7000, "t": "fine"}]
    assert lib.set_speakers(SID, "r1", cut, [0, 1, 2, 0], "talkers", record["createdAt"])
    assert who(lib) == [1002, 1001, 1002, 1000] and set(lib.get(SID).corrected_lines("r1")) == {0, 2}


def test_a_voice_of_a_recording_that_goes(tmp_path):
    lib = library(tmp_path, recs=("r1", "r2"), probe=lambda path: 40_000)
    give(lib, "r1", [4], {"new": True})
    made = who(lib, "r1")[4]
    # Lines of the second recording given to a voice of the first, and to the voice a correction made there.
    give(lib, "r2", [0], {"voice": 1000})
    give(lib, "r2", [1], {"voice": made})
    assert who(lib, "r2")[:2] == [1000, made] and valid(on_disk(lib)[0])
    # The first recording's audio replaced by other audio (of another length): its transcript goes,
    # and its voices with it. The lines given to them have the machine's voices again.
    (tmp_path / "new.m4a").write_bytes(b"other audio")
    lib.commit_audio(SID, "recording-1.m4a", tmp_path / "new.m4a")
    session, _ = on_disk(lib)
    assert "transcript" not in session["recordings"][0] and valid(session)
    assert who(lib, "r2")[:2] == [1002, 1002] and lib.get(SID).corrected_lines("r2") == {}
    # The phone drops the first recording altogether: the same.
    lib2 = library(tmp_path / "again", recs=("r1", "r2"))
    give(lib2, "r2", [0], {"voice": 1000})
    base = Library._base(lib2.get(SID))
    base["recordings"] = [r for r in base["recordings"] if r["id"] != "r1"]
    lib2.put_session(dict(base, updatedAt=base["updatedAt"] + 1000), {})
    session, _ = on_disk(lib2)
    assert valid(session) and lib2.get(SID).corrected_lines("r2") == {}


def test_a_phone_transcript_corrected_and_given_back_is_the_phones_again(tmp_path):
    lib = Library(tmp_path / "library")
    lines = [{"s": s, "e": e, "t": f"w{s // 1000}"} for s, e in SPANS]
    lib.put_session(phone_session(SID, recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 5000, "transcript": lines}], notes=[]), {})
    before, _ = on_disk(lib)
    give(lib, "r1", [1], {"name": "Zed Quill"})
    assert on_disk(lib)[1]["transcripts"]["r1"]["origin"] == "phone" and who(lib)[1] is not None
    give(lib, "r1", [1], None)
    after, side = on_disk(lib)
    # The copy made to hold it goes with the last correction: the transcript is the phone's again.
    assert after == before and side.get("transcripts") == {}
    # So the speakers the phone tells apart later are the recording's.
    turns = [[0, 2000, 0], [2000, 5000, 1]]
    lib.put_session(phone_session(SID, recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 5000, "transcript": lines,
                                                    "speakers": turns}], notes=[], updated=T0 + 5000) | {"voices": [{"id": 0}, {"id": 1}]}, {})
    assert on_disk(lib)[0]["recordings"][0]["speakers"] == turns


def test_a_number_a_correction_made_is_never_made_again(tmp_path):
    lib = library(tmp_path)
    give(lib, "r1", [4], {"new": True})
    assert who(lib)[4] == 1002
    # What matching found of the new speaker: the voice library's Ada.
    found = {"voices": {"1002": {"seconds": 60, "matches": [{"name": ADA, "person": "p1", "score": 0.9, "pieces": [0.9] * 6}]}}}
    lib.set_evidence(SID, "r1", naming.VOICEPRINT, found, turns=turns_key(lib.get(SID).recording("r1")))
    assert fmt.voice_names(lib.get(SID).session)[1002] == ADA
    give(lib, "r1", [4], None)
    give(lib, "r1", [0], {"new": True})
    # Somebody else, a new speaker: another number, and nobody's name.
    voice = who(lib)[0]
    assert voice == 1003 and fmt.voice_names(lib.get(SID).session)[voice] == "Speaker 3"
    # Nor does a voice the machine finds take it.
    record = lib.get(SID).desktop_transcript("r1")
    assert lib.set_speakers(SID, "r1", record["segments"], [0, 1, 2, 3, None], "talkers", record["createdAt"])
    assert {v["id"] for v in lib.get(SID).session["voices"]} == {1000, 1001, 1004, 1005, 1003}


def test_a_typed_name_survives_a_version_from_before_corrections(tmp_path):
    from audiocool_desktop import library as library_module

    lib = library(tmp_path)
    give(lib, "r1", [4], {"name": "Zed Quill"})
    session, side = on_disk(lib)
    assert side["names"]["given"]["1002"]["name"] == "Zed Quill" and side["transcripts"]["r1"]["corrections"]["lines"][0]["name"] == "Zed Quill"
    # What the version before this one does when it writes: its session has the machine's voices
    # alone (it knows nothing of corrections), so it drops the names of every other voice.
    plain = copy.deepcopy(side)
    del plain["transcripts"]["r1"]["corrections"]
    older = library_module.merge(Library._base(lib.get(SID)), plain)
    library_module._tidy_names(older, side)
    assert "1002" not in side.get("names", {}).get("given", {})
    (lib.get(SID).folder / SIDECAR).write_text(json.dumps(side))
    lib.refresh(force=True)
    # Read by this version again, the voice has its name.
    assert fmt.voice_names(lib.get(SID).session)[1002] == "Zed Quill" and valid(lib.get(SID).session)


def test_a_typed_name_is_the_name_whatever_the_machines_call_voices(room):
    sid, d = imported(room, room.video)
    rid = d["session"]["recordings"][0]["id"]
    room.sid, room.rid = sid, rid
    assert d["voiceNames"]["1002"] == GRACE and d["who"]["voices"]["1002"]["source"] == "screen"
    # Grace's name typed for a line of the room's: only the screen calls a voice that, so the
    # line goes to a voice of its own with the name a person gave.
    d = say(room, [0], name=GRACE).json()
    voice = d["speakers"][rid][0]
    assert voice not in (1000, 1001, 1002) and d["voiceNames"][str(voice)] == GRACE and d["who"]["voices"][str(voice)]["source"] == "you"
    # Told apart afresh, Grace's speech heard as two voices: the line is still hers.
    room.engines[2].heard = [(0, 24_000, 0), (24_000, 48_000, 1), (50_000, 70_000, 2), (70_000, 90_000, 3)]
    room.ui("POST", f"/sessions/{sid}/speakers")
    room.wait_jobs()
    d = room.ui("GET", f"/sessions/{sid}").json()
    assert d["voiceNames"][str(d["speakers"][rid][0])] == GRACE and "0" in d["corrected"][rid]


def test_a_line_cut_in_two_since_the_page_had_it_is_not_corrected(two):
    page = two.ui("GET", f"/sessions/{two.sid}").json()["session"]["recordings"][0]["transcript"]
    # Told apart afresh meanwhile, the line w50-w59 is cut at 55 s: its first piece keeps its start.
    two.engines[2].heard = [(0, 9_900, 0), (13_000, 23_000, 0), (50_000, 55_000, 1), (55_000, 70_000, 2)]
    two.ui("POST", f"/sessions/{two.sid}/speakers")
    two.wait_jobs()
    before = phone(two)
    r = two.ui("PUT", f"/sessions/{two.sid}/recordings/{two.rid}/speakers", json={"lines": [4], "s": [page[4]["s"]], "e": [page[4]["e"]], "new": True})
    assert r.status_code == 409 and phone(two) == before


def test_a_correction_stands_if_who_is_who_cant_be_worked_out_again(two, monkeypatch):
    def broken(*args):
        raise RuntimeError("the screen's evidence couldn't be measured")

    monkeypatch.setattr(two.app, "apply_speakers", broken)
    r = say(two, [2], voice=1001)
    assert r.status_code == 200 and r.json()["speakers"][two.rid][2] == 1001
