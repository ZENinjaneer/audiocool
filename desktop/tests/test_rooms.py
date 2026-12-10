"""A tile with several people: the screen says which tile is active, the sound tells the voices
at it apart, and a remembered voice or a person names them. Also the words of one model on the
voices of another, and the people a recording didn't hear. Drawn meetings and stand-ins throughout."""

from __future__ import annotations

import json

import numpy as np
import pytest

from audiocool_desktop import audio, naming, screenread, turns
from audiocool_desktop import sessionfmt as fmt
from audiocool_desktop.library import Library
from conftest import PEOPLE, T0, Env, aac_bytes, pcm, phone_session, tone
from standins import TalkersEngine, WordsEngine, meeting_frame, write_meeting

ADA, GRACE, ALAN, BOT = PEOPLE[:4]
BARBARA = "Barbara Liskov"


def marks(**voices):
    """Screen evidence: ``v1=("Ada Lovelace", 0.95, 60)`` says 95% of the 60 s voice 1 spoke alone was at that name's tile."""
    return {"voices": {key[1:]: {"speechMs": seconds * 1000, "aloneMs": seconds * 1000, "markedMs": seconds * 1000,
                                 "names": [{"name": who, "ms": int(share * seconds * 1000)}], "together": dict(together[0]) if together else {}}
                       for key, (who, share, seconds, *together) in voices.items()}}


def prints(**voices):
    """Voiceprint evidence, each ten-second piece of a voice as alike as the whole: ``v2=(100, ("Grace Hopper", 0.82))``."""
    return {"voices": {key[1:]: {"seconds": seconds, "matches": [{"person": f"p-{who}", "name": who, "score": score, "pieces": [score] * 6} for who, score in matches]}
                       for key, (seconds, *matches) in voices.items()}}


def resolved(names, voices=(1, 2, 3)):
    return naming.resolve({"names": names}, list(voices))


def meeting(tmp_path, schedule, sound, name="Weekly sync.mp4", people=PEOPLE[:4]):
    """A recorded meeting: ``[(seconds, whose tile is marked), ...]`` at four frames a second, with ``sound``."""
    frames = []
    for seconds, who in schedule:
        frames += [meeting_frame(people, who)] * int(seconds * 4)
    return write_meeting(tmp_path / name, frames, 4, sound)


def studio(tmp_path, heard, spoken=None) -> Env:
    """An app whose default model writes words and doesn't tell speakers apart, with a second
    model set up that does (it hears ``heard``): as Qwen3-ASR with the optional speaker engine."""
    return Env(tmp_path, engines=[WordsEngine("fake-best", "Fake best", spoken), WordsEngine("fake-fast", "Fake fast", spoken), TalkersEngine("talkers", "Talkers", heard)])


def imported(env, path, **more):
    r = env.ui("POST", "/import/path", json={"path": str(path), **more})
    assert r.status_code == 201, r.text
    env.wait_jobs()
    sid = r.json()["id"]
    return sid, env.ui("GET", f"/sessions/{sid}").json()


# ---------------------------------------------------------------------------------------------
# The resolver: a tile with several voices


def test_a_tile_where_two_or_three_voices_have_real_speech_is_a_room():
    two = naming.screen_claims(marks(v1=(ADA, 0.95, 300, {"2": 9000}), v2=(ADA, 0.9, 100, {"1": 9000}), v3=(GRACE, 0.9, 80)))
    assert [(v, c[0]["strong"], c[0].get("room")) for v, c in sorted(two.items())] == [("1", False, [1, 2]), ("2", False, [1, 2]), ("3", True, None)]
    assert two["1"][0]["note"] == f"One of 2 voices at this tile: a room, with more than one person under one name. The screen can't say which of them is {ADA}, if any."
    found = resolved({"evidence": {"r1": {"screen": marks(v1=(ADA, 0.95, 120), v2=(ADA, 0.9, 100), v3=(ADA, 0.85, 40))}}})
    # Three voices in turn at one tile: nobody is given its name, and each is asked about once.
    assert [(found[v]["name"], found[v]["source"], found[v]["conflict"]) for v in (1, 2, 3)] == [(None, None, False)] * 3
    assert all(found[v]["room"] == {"name": ADA, "voices": [1, 2, 3], "recording": "r1", "person": None} for v in (1, 2, 3))
    assert all([(c["name"], c["room"], c["strong"]) for c in found[v]["suggestions"]] == [(ADA, [1, 2, 3], False)] for v in (1, 2, 3))
    assert naming.rooms(found) == [{"name": ADA, "voices": [1, 2, 3], "recording": "r1", "person": None, "asked": True, "sameSpeaker": True}]
    # Voices that talk over each other are not one person heard as several.
    over = resolved({"evidence": {"r1": {"screen": marks(v1=(ADA, 0.95, 120, {"2": 8000}), v2=(ADA, 0.9, 100, {"1": 8000}))}}}, (1, 2))
    assert naming.rooms(over)[0]["sameSpeaker"] is False


def test_the_person_on_the_tile_is_whoever_you_say_and_then_nobody_else_is_asked():
    evidence = {"r1": {"screen": marks(v1=(ADA, 0.95, 120), v2=(ADA, 0.9, 100), v3=(ADA, 0.85, 40))}}
    found = resolved({"given": {"2": {"name": ADA, "at": 1, "from": "screen"}}, "evidence": evidence})
    assert (found[2]["name"], found[2]["source"]) == (ADA, "you") and [c["room"] for c in found[2]["evidence"]] == [[1, 2, 3]]
    assert [found[v]["suggestions"] for v in (1, 3)] == [[], []] and [found[v]["name"] for v in (1, 3)] == [None, None]
    assert naming.rooms(found) == [{"name": ADA, "voices": [1, 2, 3], "recording": "r1", "person": 2, "asked": False, "sameSpeaker": False}]
    # "None of them": the tile's name is refused for each. It is a room all the same.
    none = resolved({"rejected": {"1": [ADA], "2": [ADA], "3": [ADA]}, "evidence": evidence})
    assert [none[v]["suggestions"] for v in (1, 2, 3)] == [[], [], []]
    assert naming.rooms(none) == [{"name": ADA, "voices": [1, 2, 3], "recording": "r1", "person": None, "asked": False, "sameSpeaker": False}]
    # One of them given somebody else's name: the others are still asked.
    other = resolved({"given": {"1": {"name": GRACE, "at": 1}}, "evidence": evidence})
    assert (other[1]["name"], other[1]["suggestions"], other[1]["conflict"]) == (GRACE, [], False)
    assert naming.rooms(other)[0]["asked"] is True and naming.rooms(other)[0]["person"] is None


def test_a_remembered_voice_names_somebody_in_a_room_on_its_own_strength():
    screen = marks(v1=(ADA, 0.95, 120), v2=(ADA, 0.9, 100), v3=(ADA, 0.85, 40))
    # Voice 2 sounds like Grace, who is not the name on the tile: the screen doesn't contradict
    # that, since in a room it names nobody. Voice 3 sounds like Ada herself.
    found = resolved({"evidence": {"r1": {"screen": screen, "voiceprint": prints(v2=(100, (GRACE, 0.82)), v3=(40, (ADA, 0.7)))}}})
    assert (found[2]["name"], found[2]["source"], found[2]["conflict"], found[2]["suggestions"]) == (GRACE, "voiceprint", False, [])
    assert (found[3]["name"], found[3]["source"]) == (ADA, "voiceprint") and [c["source"] for c in found[3]["evidence"]] == ["voiceprint", "screen"]
    # Ada being found, voice 1 is not asked about: it is somebody else at her tile.
    assert (found[1]["name"], found[1]["suggestions"]) == (None, [])
    assert naming.rooms(found) == [{"name": ADA, "voices": [1, 2, 3], "recording": "r1", "person": 3, "asked": False, "sameSpeaker": False}]
    # A print that is only a suggestion stays one, and the room still asks.
    weak = resolved({"evidence": {"r1": {"screen": screen, "voiceprint": prints(v2=(100, (GRACE, 0.5)))}}})
    assert weak[2]["name"] is None and [(c["source"], c.get("room")) for c in weak[2]["suggestions"]] == [("voiceprint", None), ("screen", [1, 2, 3])]


def test_a_stray_short_voice_at_a_tile_does_not_make_it_a_room():
    found = naming.screen_claims(marks(v1=(ADA, 0.95, 300), v2=(ADA, 1.0, 9), v3=(ADA, 0.4, 200), v4=(ADA, 0.6, 12)))
    # Voice 2 has 9 s there (a few words while Ada's tile was still marked), voice 3 is mostly
    # elsewhere, and voice 4 has 7 s there of its 12: none of them is a second person at the tile.
    assert (found["1"][0]["strong"], found["1"][0].get("room")) == (True, None) and "2" not in found and "3" not in found
    assert (found["4"][0]["strong"], found["4"][0].get("room")) == (False, None)
    who = resolved({"evidence": {"r1": {"screen": marks(v1=(ADA, 0.95, 300), v2=(ADA, 1.0, 9), v4=(ADA, 0.6, 12))}}}, (1, 2, 4))
    assert (who[1]["name"], who[1]["source"], who[1]["room"]) == (ADA, "screen", None) and naming.rooms(who) == []
    assert who[2]["suggestions"] == [] and [(c["name"], c["strong"]) for c in who[4]["suggestions"]] == [(ADA, False)]  # a suggestion like any other
    # With 10 s of its own speech there, which is as little as the screen judges a voice on, it is a second voice of the tile's.
    edge = naming.screen_claims(marks(v1=(ADA, 0.95, 300), v2=(ADA, 1.0, 10)))
    assert edge["1"][0]["room"] == edge["2"][0]["room"] == [1, 2] and not edge["1"][0]["strong"]
    # A voice with too little there to count, at a tile that is a room, is told so.
    small = naming.screen_claims(marks(v1=(ADA, 0.95, 300), v2=(ADA, 0.9, 100), v4=(ADA, 0.6, 12)))
    assert small["1"][0]["room"] == [1, 2] and "room" not in small["4"][0] and "too little speech there" in small["4"][0]["note"]


def test_voices_at_a_tile_are_labelled_with_it():
    session = {"voices": [{"id": 1000, "room": ADA}, {"id": 1001, "name": GRACE, "room": ADA}, {"id": 1002}, {"id": 1003, "room": "  "}, {"id": 5, "room": 7}]}
    assert fmt.voice_names(session) == {5: "Speaker 1", 1000: f"Speaker 2 ({ADA}'s tile)", 1001: GRACE, 1002: "Speaker 4", 1003: "Speaker 5"}


# ---------------------------------------------------------------------------------------------
# The words of one model on the voices of another


def line(start_ms, count, every=1000, lasts=800):
    return {"s": start_ms, "e": start_ms + (count - 1) * every + lasts, "t": " ".join(f"w{start_ms // 1000 + i}" for i in range(count)),
            "w": [i * every for i in range(count)], "we": [i * every + lasts for i in range(count)]}


def test_each_word_goes_to_the_voice_that_was_speaking_then():
    heard = [[0, 4500, 0], [4500, 9000, 1], [9200, 9600, 0], [12_000, 14_000, 2]]
    lines, who = turns.by_voice(heard, [line(0, 10), line(10_000, 5), {"s": 20_000, "e": 22_000, "t": "no word timing"}, line(40_000, 2)])
    # Cut where the voice changes: w4 (4.0 to 4.8 s) is mostly voice 0's, w9 falls on its second turn.
    assert [(seg["t"], voice) for seg, voice in zip(lines, who)] == [
        ("w0 w1 w2 w3 w4", 0), ("w5 w6 w7 w8", 1), ("w9", 0), ("w10", 0), ("w11 w12 w13 w14", 2), ("no word timing", -1), ("w40 w41", -1)]
    # (w10 comes 0.4 s after voice 0 stops and w11 0.2 s before voice 2 starts: each goes to the
    # voice nearest in time. Nobody is heard within a second of the last two lines.)
    assert (lines[1]["s"], lines[1]["e"], lines[1]["w"], lines[1]["we"]) == (5000, 8800, [0, 1000, 2000, 3000], [800, 1800, 2800, 3800])
    assert fmt.validate_transcript(lines) == lines and turns.by_voice(heard, lines) == (lines, who)  # and again, nothing moves
    # Where two voices talk at once, a word goes to the one who was speaking already.
    lines, who = turns.by_voice([[0, 6000, 0], [2000, 3000, 1], [5000, 9800, 1]], [line(0, 10)])
    assert [(seg["t"], voice) for seg, voice in zip(lines, who)] == [("w0 w1 w2 w3 w4 w5", 0), ("w6 w7 w8 w9", 1)]
    assert turns.by_voice([], [line(0, 3)]) is None and turns.by_voice([[5, 5, 0]], [line(0, 3)]) is None


def test_a_line_nobody_was_heard_saying_is_the_voice_s_beside_it_or_nobodys():
    def at(*spans):
        return [{"s": start, "e": end, "t": "word"} for start, end in spans]

    # Between two lines of one voice, each within two seconds of it: that voice's.
    assert turns.settle(at((0, 5_000), (6_000, 6_800), (8_000, 12_000)), [0, -1, 0]) == [0, 0, 0]
    assert turns.settle(at((0, 5_000), (7_000, 7_800), (9_800, 12_000)), [0, -1, 0]) == [0, 0, 0]  # at two seconds exactly
    # So are several such lines in a row, when each of them is that near to both.
    assert turns.settle(at((0, 5_000), (5_500, 6_000), (6_200, 6_900), (7_400, 12_000)), [0, -1, -1, 0]) == [0, 0, 0, 0]
    assert turns.settle(at((0, 5_000), (5_500, 6_000), (8_000, 8_500), (9_000, 12_000)), [0, -1, -1, 0]) == [0, -1, -1, 0]
    # A different voice on each side, a side further off than two seconds, or no line on a side: nobody's.
    assert turns.settle(at((0, 5_000), (6_000, 6_800), (8_000, 12_000)), [0, -1, 1]) == [0, -1, 1]
    assert turns.settle(at((0, 5_000), (7_001, 7_800), (8_000, 12_000)), [0, -1, 0]) == [0, -1, 0]
    assert turns.settle(at((0, 5_000), (6_000, 6_800), (8_801, 12_000)), [0, -1, 0]) == [0, -1, 0]
    assert turns.settle(at((0, 800), (2_000, 5_000)), [-1, 0]) == [-1, 0] and turns.settle(at((0, 5_000), (6_000, 6_800)), [0, -1]) == [0, -1]
    assert turns.settle([], []) == []
    # It is done where words are put to voices: w6 is said between two turns of voice 0, and w20 after voice 0 and before voice 1.
    said = [line(0, 5), line(6_100, 1), line(8_000, 5), line(20_000, 1), line(22_000, 3)]
    lines, who = turns.by_voice([[0, 4_900, 0], [8_000, 12_900, 0], [22_000, 25_000, 1]], said)
    assert lines == said and who == [0, 0, 0, -1, 1]
    # In a session a line that is nobody's has no turn of its own, and so no voice.
    rec = {"transcript": said, "speakers": [[seg["s"], seg["e"], 1000 + voice] for seg, voice in zip(said, who) if voice >= 0]}
    assert len(rec["speakers"]) == 4 and fmt.own_turns(rec) == fmt.line_voices(rec) == [1000, 1000, 1000, None, 1001]
    # Turns that follow the audio and not the lines (the phone's own) are not the lines' turns.
    phone = {"transcript": said, "speakers": [[0, 13_000, 0], [19_000, 26_000, 1]]}
    assert fmt.own_turns(phone) is None and fmt.line_voices(phone) == [0, 0, 0, 1, 1] and fmt.own_turns({"transcript": said}) is None


def test_a_speaker_by_speaker_transcript_gives_its_turns_word_by_word():
    segments = [{"s": 0, "e": 3000, "t": "a b c", "w": [0, 1000, 2500], "we": [800, 1800, 2900]}, {"s": 1100, "e": 1500, "t": "yeah"},
                {"s": 3100, "e": 4000, "t": "d", "w": [0], "we": [900]}]
    # Words of a voice that follow closely are one turn; a pause in a line is nobody's.
    assert turns.from_lines(segments, [0, 1, 0]) == [[0, 1800, 0], [1100, 1500, 1], [2500, 4000, 0]]
    assert turns.from_lines([], []) == []


@pytest.fixture
def room(tmp_path):
    """A meeting of 94 s. Ada's tile is marked to 48 s, while two people there speak in turn
    (24 s each); Grace's from 50 to 90 s, where one person speaks."""
    env = studio(tmp_path, heard=[(0, 24_000, 0), (24_000, 48_000, 1), (50_000, 90_000, 2)], spoken=[(0, 48_000), (50_000, 90_000)])
    sound = np.concatenate([tone(24, 300, 16_000), tone(24, 600, 16_000), np.zeros(32_000, np.float32), tone(40, 900, 16_000), np.zeros(64_000, np.float32)])
    env.video = meeting(tmp_path, [(48, ADA), (2, None), (40, GRACE), (4, None)], sound)
    yield env
    env.close()


def test_a_meeting_with_a_room_gets_the_words_of_one_model_and_the_voices_of_the_other(room):
    sid, d = imported(room, room.video)
    # Four jobs by themselves: the words, the screen, the slides, and the model that tells voices apart for its turns alone.
    assert [(j["kind"], j["model"], j["status"]) for j in d["jobs"]] == [("transcribe", "fake-best", "done"), ("screen", "screen", "done"),
                                                                          ("slides", "slides", "done"), ("speakers", "talkers", "done")]
    assert d["jobs"][3]["info"] == "3 voices heard. The transcript's lines were given to the voices Talkers heard. 3 of 3 voices point at a name."
    rec, info = d["session"]["recordings"][0], d["summary"]["recordings"][0]
    rid = rec["id"]
    # The transcript is still the first model's, word for word; its lines are cut where the voice changes.
    assert (info["model"], info["modelName"], info["speakersFrom"], info["speakersName"]) == ("fake-best", "Fake best", "talkers", "Talkers")
    assert " ".join(seg["t"] for seg in rec["transcript"]) == " ".join(f"w{i}" for i in list(range(48)) + list(range(50, 90)))
    assert [(seg["t"].split()[0], seg["t"].split()[-1], voice) for seg, voice in zip(rec["transcript"], d["speakers"][rid])] == [
        ("w0", "w9", 1000), ("w10", "w19", 1000), ("w20", "w23", 1000), ("w24", "w29", 1001), ("w30", "w39", 1001), ("w40", "w47", 1001),
        ("w50", "w59", 1002), ("w60", "w69", 1002), ("w70", "w79", 1002), ("w80", "w89", 1002)]
    assert rec["speakersFrom"] == "talkers" and d["who"]["turns"] == {rid: {"model": "talkers", "modelName": "Talkers", "voices": 3, "at": d["who"]["turns"][rid]["at"]}}
    # Ada's tile is a room: two voices, neither given her name by the screen. Grace's has one, and it is hers.
    assert d["who"]["rooms"] == [{"name": ADA, "voices": [1000, 1001], "recording": rid, "person": None, "asked": True, "sameSpeaker": True}]
    assert d["voiceNames"] == {"1000": f"Speaker 1 ({ADA}'s tile)", "1001": f"Speaker 2 ({ADA}'s tile)", "1002": GRACE}
    assert d["session"]["voices"] == [{"id": 1000, "room": ADA}, {"id": 1001, "room": ADA}, {"id": 1002, "name": GRACE, "nameSource": "screen"}]
    who = d["who"]["voices"]
    assert [(who[v]["name"], who[v]["source"]) for v in ("1000", "1001", "1002")] == [(None, None), (None, None), (GRACE, "screen")]
    assert [[(c["name"], c["room"]) for c in who[v]["suggestions"]] for v in ("1000", "1001")] == [[(ADA, [1000, 1001])]] * 2
    md = room.ui("GET", f"/sessions/{sid}/export.md").text
    assert f"- [00:00] **Speaker 1 ({ADA}'s tile):** w0 w1" in md and f"- [00:24] **Speaker 2 ({ADA}'s tile):** w24 w25 w26 w27 w28 w29\n" in md and f"- [00:50] **{GRACE}:** w50" in md
    # The phone gets the lines, the turns and the voices in its shapes, with whose tile a voice is at.
    phone = room.client.get(f"/api/v1/sessions/{sid}", headers=room.auth).json()
    assert phone["session"]["voices"][0] == {"id": 1000, "room": ADA} and phone["session"]["recordings"][0]["speakersFrom"] == "talkers"
    assert [j["model"] for j in phone["jobs"]] == ["fake-best"] and phone["transcriptModels"] == {rid: "fake-best"}

    # You say which of them is Ada: a name you gave. Nobody else there is asked about again.
    d = room.ui("POST", f"/sessions/{sid}/voices/1001/suggestion", json={"name": ADA, "accept": True}).json()
    assert d["voiceNames"] == {"1000": f"Speaker 1 ({ADA}'s tile)", "1001": ADA, "1002": GRACE}
    assert (d["who"]["voices"]["1001"]["source"], d["who"]["voices"]["1001"]["from"], d["who"]["voices"]["1000"]["suggestions"]) == ("you", "screen", [])
    assert d["who"]["rooms"] == [{"name": ADA, "voices": [1000, 1001], "recording": rid, "person": 1001, "asked": False, "sameSpeaker": False}]
    # The other voice there can still be said to be Ada too (one person heard as two)...
    again = room.ui("POST", f"/sessions/{sid}/voices/1000/suggestion", json={"name": ADA, "accept": True}).json()
    assert again["voiceNames"]["1000"] == ADA and room.ui("DELETE", f"/sessions/{sid}/voices/1000").status_code == 200
    assert room.ui("POST", f"/sessions/{sid}/voices/1002/suggestion", json={"name": ADA, "accept": True}).status_code == 400  # not somebody at another tile
    # ...or named like any voice.
    d = room.ui("PUT", f"/sessions/{sid}/voices/1000", json={"name": BARBARA}).json()
    assert d["session"]["voices"] == [{"id": 1000, "name": BARBARA, "room": ADA}, {"id": 1001, "name": ADA, "room": ADA}, {"id": 1002, "name": GRACE, "nameSource": "screen"}]


def test_the_combined_transcript_survives_a_rereading_a_phone_upload_and_another_words_model(room):
    sid, _ = imported(room, room.video)
    room.ui("POST", f"/sessions/{sid}/voices/1001/suggestion", json={"name": ADA, "accept": True})
    before = room.ui("GET", f"/sessions/{sid}").json()
    lines, voices, heard = before["session"]["recordings"][0]["transcript"], before["session"]["voices"], len(room.engines[2].calls)

    def same(now):
        return (now["session"]["recordings"][0]["transcript"], now["session"]["voices"], now["speakers"], now["who"]["rooms"]) == (
            lines, voices, before["speakers"], before["who"]["rooms"]) and now["session"]["recordings"][0]["speakersFrom"] == "talkers"

    # The screen read again: the same lines, voices and names; the voices are not listened for again.
    assert [j["kind"] for j in room.ui("POST", f"/sessions/{sid}/who").json()["jobs"]] == ["screen"]
    room.wait_jobs()
    assert same(room.ui("GET", f"/sessions/{sid}").json()) and len(room.engines[2].calls) == heard
    # The phone sends the session as it knows it (it knows nothing of all this).
    base = Library._base(room.app.library.get(sid))
    assert "voices" not in base and not {"speakers", "speakersFrom", "transcript"} & set(base["recordings"][0])
    assert room.put_session(dict(base, updatedAt=base["updatedAt"] + 1000)).status_code == 200
    assert same(room.ui("GET", f"/sessions/{sid}").json())
    # After a restart.
    room.close()
    room.open()
    assert same(room.ui("GET", f"/sessions/{sid}").json())
    # Transcribed again with another model that writes words: its lines go to the same voices,
    # as the transcript is stored, and the names with them. The voices are not listened for again.
    room.ui("POST", f"/sessions/{sid}/transcribe", json={"model": "fake-fast", "recordingIds": None})
    room.wait_jobs()
    d = room.ui("GET", f"/sessions/{sid}").json()
    assert [j["kind"] for j in d["jobs"]][-1] == "transcribe" and len(room.engines[2].calls) == heard
    assert d["summary"]["recordings"][0]["model"] == "fake-fast" and same(d)
    # "Tell the voices apart" again does listen again, and comes to the same.
    jobs = room.ui("POST", f"/sessions/{sid}/speakers").json()["jobs"]
    assert [(j["kind"], j["model"]) for j in jobs] == [("speakers", "talkers")]
    room.wait_jobs()
    assert len(room.engines[2].calls) == heard + 1 and same(room.ui("GET", f"/sessions/{sid}").json())
    # The model that tells voices apart, used as the transcriber: its own lines and its own voices, left as they are.
    room.ui("POST", f"/sessions/{sid}/transcribe", json={"model": "talkers", "recordingIds": None})
    room.wait_jobs()
    d = room.ui("GET", f"/sessions/{sid}").json()
    assert [seg["t"] for seg in d["session"]["recordings"][0]["transcript"]] == ["voice 0 speaking", "voice 1 speaking", "voice 2 speaking"]
    assert "speakersFrom" not in d["session"]["recordings"][0] and d["voiceNames"] == {"1000": f"Speaker 1 ({ADA}'s tile)", "1001": ADA, "1002": GRACE}


def test_without_a_model_that_tells_voices_apart_a_room_is_one_speaker(tmp_path):
    env = Env(tmp_path, engines=[WordsEngine("fake-best", "Fake best", [(0, 48_000), (50_000, 90_000)])])
    try:
        sound = np.concatenate([tone(24, 300, 16_000), tone(24, 600, 16_000), np.zeros(32_000, np.float32), tone(40, 900, 16_000), np.zeros(64_000, np.float32)])
        sid, d = imported(env, meeting(tmp_path, [(48, ADA), (2, None), (40, GRACE), (4, None)], sound))
        assert [j["kind"] for j in d["jobs"]] == ["transcribe", "screen", "slides"] and d["who"]["speakerModel"] is None and d["who"]["turns"] == {}
        # The two people at Ada's tile are one voice, called Ada: the page says what the screen can't tell.
        assert d["summary"]["recordings"][0]["speakersFrom"] == "screen" and d["voiceNames"] == {"1000": ADA, "1001": GRACE} and d["who"]["rooms"] == []
        assert env.ui("POST", f"/sessions/{sid}/speakers").status_code == 400
        assert env.ui("GET", "/info").json()["speakerModel"] is None
    finally:
        env.close()


def test_a_remembered_voice_and_the_tiles_person_in_one_room(tmp_path):
    """Two people at Ada's tile for 80 s, 40 s each. One is Barbara, whose voice was remembered
    from another recording; the other is Ada."""
    env = studio(tmp_path, heard=[(0, 40_000, 0), (40_000, 80_000, 1)])
    try:
        # Barbara is remembered from a recording of her alone (a tone of her own pitch).
        audio.encode_aac(tone(45, 600), tmp_path / "barbara.m4a")
        data = (tmp_path / "barbara.m4a").read_bytes()
        env.put_session(phone_session("b1b2c3d4e5f6", recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 45_000}], notes=[]),
                        {"recording-1.m4a": len(data)})
        env.upload("b1b2c3d4e5f6", "recording-1.m4a", data)
        env.app.library.set_transcript("b1b2c3d4e5f6", "r1", [{"s": 0, "e": 45_000, "t": "barbara"}], model="talkers", model_name="Talkers", line_voices=[0])
        assert env.ui("PUT", "/sessions/b1b2c3d4e5f6/voices/1000", json={"name": BARBARA, "remember": True}).status_code == 200
        env.wait_jobs()
        # The meeting: Ada's tile marked throughout, Ada's voice first, then Barbara's.
        sound = np.concatenate([tone(40, 300, 16_000), tone(40, 600, 16_000), np.zeros(32_000, np.float32)])
        sid, d = imported(env, meeting(tmp_path, [(80, ADA), (2, None)], sound))
        assert [j["kind"] for j in d["jobs"]] == ["transcribe", "screen", "slides", "speakers", "voices"]
        rid = d["session"]["recordings"][0]["id"]
        who = d["who"]["voices"]
        # Barbara is named by her print, inside the room: the screen, which names nobody there, doesn't stand in the way.
        assert (who["1001"]["name"], who["1001"]["source"], who["1001"]["conflict"], who["1001"]["suggestions"]) == (BARBARA, "voiceprint", False, [])
        assert d["who"]["rooms"] == [{"name": ADA, "voices": [1000, 1001], "recording": rid, "person": None, "asked": True, "sameSpeaker": True}]
        assert d["voiceNames"] == {"1000": f"Speaker 1 ({ADA}'s tile)", "1001": BARBARA}
        # The page still asks who Ada is, of the one voice left to ask about; you say.
        assert [[c.get("room") for c in who[v]["suggestions"]] for v in ("1000", "1001")] == [[[1000, 1001]], []]
        d = env.ui("POST", f"/sessions/{sid}/voices/1000/suggestion", json={"name": ADA, "accept": True}).json()
        assert d["voiceNames"] == {"1000": ADA, "1001": BARBARA} and d["who"]["rooms"][0]["person"] == 1000
        # Each voice of a room is remembered like any other.
        assert env.ui("PUT", f"/sessions/{sid}/voices/1000", json={"name": ADA, "remember": True}).status_code == 200
        assert sorted(p["name"] for p in env.ui("GET", "/people").json()["people"]) == [ADA, BARBARA]
    finally:
        env.close()


def test_a_stray_voice_does_not_stop_the_tiles_name_being_applied(tmp_path):
    # Ada speaks for 42 s; somebody says a few words (8 s) while her tile is still marked.
    env = studio(tmp_path, heard=[(0, 42_000, 0), (42_000, 50_000, 1), (52_000, 92_000, 2)])
    try:
        sound = np.concatenate([tone(50, 300, 16_000), np.zeros(32_000, np.float32), tone(40, 900, 16_000), np.zeros(32_000, np.float32)])
        sid, d = imported(env, meeting(tmp_path, [(50, ADA), (2, None), (40, GRACE), (2, None)], sound))
        assert d["who"]["rooms"] == [] and d["voiceNames"] == {"1000": ADA, "1001": "Speaker 2", "1002": GRACE}
        assert d["who"]["voices"]["1000"]["source"] == "screen" and d["who"]["voices"]["1001"]["suggestions"] == []
        assert d["session"]["voices"] == [{"id": 1000, "name": ADA, "nameSource": "screen"}, {"id": 1001}, {"id": 1002, "name": GRACE, "nameSource": "screen"}]
    finally:
        env.close()


def test_the_model_that_tells_voices_apart_failing_leaves_the_screens_speakers(tmp_path):
    env = studio(tmp_path, heard=[(0, 40_000, 0)], spoken=[(0, 40_000)])
    env.engines[2].fail = "The GPU ran out of memory"
    try:
        sound = np.concatenate([tone(40, 300, 16_000), np.zeros(64_000, np.float32)])
        sid, d = imported(env, meeting(tmp_path, [(40, ADA), (4, None)], sound))
        assert [(j["kind"], j["status"], j["error"]) for j in d["jobs"]][-1] == ("speakers", "error", "The GPU ran out of memory")
        assert d["summary"]["recordings"][0]["speakersFrom"] == "screen" and d["voiceNames"] == {"1000": ADA} and d["summary"]["lastError"] is None
        assert d["who"]["speakerModel"] == {"id": "talkers", "name": "Talkers"} and env.ui("GET", "/info").json()["speakerModel"] == "talkers"
        # An audio file without a picture has its voices told apart as well; when that fails, it
        # is left with its words as they were.
        (tmp_path / "talk.m4a").write_bytes(aac_bytes(tmp_path, 2.0))
        _, d = imported(env, tmp_path / "talk.m4a")
        assert [(j["kind"], j["status"]) for j in d["jobs"]] == [("transcribe", "done"), ("speakers", "error")]
        assert d["speakers"] == {} and d["voiceNames"] == {} and d["summary"]["lastError"] is None and d["who"]["tellVoices"]["done"] is False
        assert [seg["t"] for seg in d["session"]["recordings"][0]["transcript"]] == ["w0 w1"]
    finally:
        env.close()


# ---------------------------------------------------------------------------------------------
# People the recording didn't hear


def test_somebody_marked_as_speaking_with_no_sound_in_the_recording_is_pointed_out(tmp_path):
    """Ada speaks for 40 s. Then Alan's tile is marked for 30 s and Grace's for 4 s, with nothing
    to hear: their microphones aren't in the recording. The notetaker is never marked."""
    env = Env(tmp_path, engines=[WordsEngine("fake-best", "Fake best", [(0, 40_000)])])
    try:
        sound = np.concatenate([tone(40, 300, 16_000), np.zeros(16_000 * 48, np.float32)])
        sid, d = imported(env, meeting(tmp_path, [(40, ADA), (5, None), (30, ALAN), (5, None), (4, GRACE), (4, None)], sound))
        rid = d["session"]["recordings"][0]["id"]
        (gone,) = d["who"]["screens"][rid]["missed"]
        assert (gone["name"], gone["markedMs"], gone["silentMs"]) == (ALAN, 30_000, 30_000)
        # A few moments of it, to show: his tile, marked, well inside the stretch.
        assert 1 <= len(gone["moments"]) <= 4 and all(46_000 <= m["t"] < 74_000 for m in gone["moments"])
        r = env.ui("GET", f"/sessions/{sid}/screen/{rid}/frame", params={"t": gone["moments"][0]["t"], "box": ",".join(map(str, gone["moments"][0]["box"]))})
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
        # Neither the one marked for a moment nor the one never marked is "missing"; and Ada was heard.
        tiles = {t["name"]: (t["markedMs"], t["silentMs"]) for t in d["who"]["screens"][rid]["read"]["tiles"]}
        assert tiles == {ADA: (40_000, 800), ALAN: (30_000, 30_000), GRACE: (4_000, 4_000), BOT: (0, 0)}  # (800 ms between Ada's lines)
        assert d["voiceNames"] == {"1000": ADA}
    finally:
        env.close()


def test_who_the_recording_did_not_hear():
    def tile(name, marked, unheard, **more):
        return {"name": name, "markedMs": marked * 1000, "silentMs": unheard * 1000, **more}

    found = {"tiles": [tile(ADA, 600, 80), tile(ALAN, 224, 216, silent=[{"t": 5000, "box": [1, 2, 3, 4]}] * 6), tile(GRACE, 19, 19), tile(BOT, 0, 0),
                       tile(None, 40, 30), tile("Edsger Dijkstra", 100, 49)]}
    # Marked for 20 s or more with nothing to hear, and for at least half of the time it was marked.
    assert naming.missed(found) == [{"name": ALAN, "markedMs": 224_000, "silentMs": 216_000, "moments": [{"t": 5000, "box": [1, 2, 3, 4]}] * 4},
                                    {"name": None, "markedMs": 40_000, "silentMs": 30_000, "moments": []}]
    assert naming.missed({}) == [] and naming.missed({"tiles": "x"}) == []


def test_moments_of_a_marked_tile_with_nothing_to_hear():
    tiles = [{"name": ALAN, "boxes": [[8, 30, 212, 180]], "seenMs": 90_000, "marked": [[10_000, 40_000, 0]]},
             {"name": ADA, "boxes": [[218, 30, 422, 180]], "seenMs": 90_000, "marked": [[50_000, 80_000, 0]]}]
    found = screenread.measure(tiles, [(20_000, 25_000, 7), (50_000, 80_000, 8)])
    alan, ada = found["tiles"]
    assert (alan["markedMs"], alan["silentMs"]) == (30_000, 25_000) and (ada["silentMs"], ada["silent"]) == (0, [])
    # From the stretches with nobody speaking, a second in from each end.
    assert alan["silent"] and all(11_000 <= m["t"] < 19_000 or 26_000 <= m["t"] < 39_000 for m in alan["silent"]) and alan["silent"][0]["box"] == [8, 30, 212, 180]


def test_turns_kept_in_a_sidecar_are_checked(tmp_path):
    from audiocool_desktop.library import clean_sidecar

    kept = clean_sidecar({"turns": {"r1": {"model": "talkers", "turns": [[0, 1000, 0], [1000, 2000, 1]]}, "r2": {"model": "talkers", "turns": "all of them"},
                                    "r3": {"turns": [[0, 1, 0]]}, "r4": []}})
    assert kept["turns"] == {"r1": {"model": "talkers", "turns": [[0, 1000, 0], [1000, 2000, 1]]}}
    assert "turns" not in clean_sidecar({"turns": {"r2": {"model": "m", "turns": []}}})
    assert json.loads(json.dumps(kept)) == kept


# ---------------------------------------------------------------------------------------------
# Without a picture: a meeting recorded in a room, or anything else that is only sound

#: Somebody speaks to 10 s and from 13 to 23 s, with a word in between that the model that tells
#: voices apart doesn't hear; somebody else speaks from 50 to 70 s; and from 30 to 36 s there are
#: words while it hears nobody.
SPOKEN = [(0, 10_000), (11_000, 12_000), (13_000, 23_000), (30_000, 36_000), (50_000, 70_000)]
HEARD = [(0, 9_900, 0), (13_000, 23_000, 0), (50_000, 70_000, 1)]


def sound_file(tmp_path, seconds, name="Planning.m4a"):
    audio.encode_aac(tone(seconds, 300), tmp_path / name)
    return tmp_path / name


def test_a_recording_without_a_picture_has_its_voices_told_apart_by_itself(tmp_path):
    env = studio(tmp_path, heard=HEARD, spoken=SPOKEN)
    try:
        sid, d = imported(env, sound_file(tmp_path, 72))
        # After the words, by itself: the model that tells voices apart, for its turns alone.
        assert [(j["kind"], j["model"], j["status"]) for j in d["jobs"]] == [("transcribe", "fake-best", "done"), ("speakers", "talkers", "done")]
        assert d["jobs"][1]["info"] == "2 voices heard. The transcript's lines were given to the voices Talkers heard."
        rec, info = d["session"]["recordings"][0], d["summary"]["recordings"][0]
        rid = rec["id"]
        assert (info["model"], info["speakersFrom"], info["speakersName"]) == ("fake-best", "talkers", "Talkers") and d["who"]["screens"] == {}
        # The words are the first model's, all of them.
        assert " ".join(seg["t"] for seg in rec["transcript"]) == " ".join(f"w{i}" for a, b in SPOKEN for i in range(a // 1000, b // 1000))
        # The word nobody was heard saying between two lines of one voice is that voice's. The words
        # with a different voice on each side are nobody's: no speaker beside them, no voice made for them.
        assert [(seg["t"].split()[0], seg["t"].split()[-1], voice) for seg, voice in zip(rec["transcript"], d["speakers"][rid])] == [
            ("w0", "w9", 1000), ("w11", "w11", 1000), ("w13", "w22", 1000), ("w30", "w35", None), ("w50", "w59", 1001), ("w60", "w69", 1001)]
        assert d["voiceNames"] == {"1000": "Speaker 1", "1001": "Speaker 2"} and d["session"]["voices"] == [{"id": 1000}, {"id": 1001}]
        assert rec["speakers"] == [[0, 9_800, 1000], [11_000, 11_800, 1000], [13_000, 22_800, 1000], [50_000, 59_800, 1001], [60_000, 69_800, 1001]]
        md = env.ui("GET", f"/sessions/{sid}/export.md").text
        assert "- [00:00] **Speaker 1:** w0 w1" in md and "\n- [00:30] w30 w31 w32 w33 w34 w35\n" in md and "- [00:50] **Speaker 2:** w50" in md
        # In the figures those words are "not attributed", with no voice to show for them.
        assert {(row["kind"], tuple(row["voices"])): row["words"] for row in d["statistics"]["rows"]} == {("person", (1000,)): 21, ("person", (1001,)): 20, ("unattributed", ()): 6}
        # The page is told that the voices can be told apart here, and that they have been.
        assert d["who"]["tellVoices"] == {"possible": True, "done": True, "automatic": True, "recordings": {rid: {"possible": True, "done": True, "why": None}}}
        # The phone is told of the transcription alone, and gets the lines, the turns and the voices in its shapes.
        phone = env.client.get(f"/api/v1/sessions/{sid}", headers=env.auth).json()
        assert [j["model"] for j in phone["jobs"]] == ["fake-best"] and phone["transcriptModels"] == {rid: "fake-best"}
        assert phone["session"]["recordings"][0]["speakers"] == rec["speakers"] and phone["session"]["voices"] == [{"id": 1000}, {"id": 1001}]

        # There is no screen to name them: you do (or a remembered voice does).
        d = env.ui("PUT", f"/sessions/{sid}/voices/1001", json={"name": GRACE}).json()
        assert d["voiceNames"] == {"1000": "Speaker 1", "1001": GRACE}
        # Another model's words go to the same voices, without their being listened for again...
        heard = len(env.engines[2].calls)
        env.ui("POST", f"/sessions/{sid}/transcribe", json={"model": "fake-fast", "recordingIds": None})
        env.wait_jobs()
        d = env.ui("GET", f"/sessions/{sid}").json()
        assert [j["kind"] for j in d["jobs"]] == ["transcribe", "speakers", "transcribe"] and len(env.engines[2].calls) == heard
        assert d["summary"]["recordings"][0]["model"] == "fake-fast" and d["voiceNames"] == {"1000": "Speaker 1", "1001": GRACE}
        assert d["speakers"][rid] == [1000, 1000, 1000, None, 1001, 1001]
        # ...and asking does listen again, and comes to the same.
        assert [(j["kind"], j["model"]) for j in env.ui("POST", f"/sessions/{sid}/speakers").json()["jobs"]] == [("speakers", "talkers")]
        env.wait_jobs()
        d = env.ui("GET", f"/sessions/{sid}").json()
        assert len(env.engines[2].calls) == heard + 1 and d["speakers"][rid] == [1000, 1000, 1000, None, 1001, 1001] and d["voiceNames"]["1001"] == GRACE
    finally:
        env.close()


def test_what_the_phone_sent_and_what_was_recorded_here_have_their_voices_told_apart_too(tmp_path):
    env = studio(tmp_path, heard=HEARD)
    try:
        # A recording the phone sent, transcribed at the phone's request. The phone's API is as it was.
        env.sync_with_audio("a1b2c3d4e5f6", seconds=24.0)
        r = env.client.post("/api/v1/sessions/a1b2c3d4e5f6/transcribe", headers=env.auth, json={})
        assert r.status_code == 202 and [j["model"] for j in r.json()["jobs"]] == ["fake-best"]
        env.wait_jobs()
        d = env.ui("GET", "/sessions/a1b2c3d4e5f6").json()
        assert [(j["kind"], j["status"]) for j in d["jobs"]] == [("transcribe", "done"), ("speakers", "done")]
        assert d["summary"]["recordings"][0]["speakersFrom"] == "talkers" and d["voiceNames"] == {"1000": "Speaker 1"} and d["who"]["tellVoices"]["done"] is True
        phone = env.client.get("/api/v1/sessions/a1b2c3d4e5f6", headers=env.auth).json()
        assert [(j["model"], j["status"]) for j in phone["jobs"]] == [("fake-best", "done")] and phone["session"]["voices"] == [{"id": 1000}]

        # A recording made on the Record page. While it is being made there is nothing to tell apart.
        s = env.ui("POST", "/streams", json={"format": "pcm_s16le", "sampleRate": 48_000, "channels": 2, "source": "Browser microphone", "title": "Standup"}).json()
        assert env.ui("PATCH", f"/streams/{s['id']}?offset=0", content=pcm(3.0, 0.3, (440.0, 1000.0))).status_code == 200
        live = env.ui("GET", f"/sessions/{s['sessionId']}").json()["who"]["tellVoices"]
        assert (live["possible"], live["done"]) == (False, False) and [found["why"] for found in live["recordings"].values()] == ["This recording is still being made."]
        r = env.ui("POST", f"/sessions/{s['sessionId']}/speakers")
        assert r.status_code == 400 and r.json()["error"] == "This recording is still being made."
        # When it is stopped it is transcribed, and then its voices are told apart.
        assert env.ui("POST", f"/streams/{s['id']}/end").status_code == 200
        env.wait_jobs()
        d = env.ui("GET", f"/sessions/{s['sessionId']}").json()
        assert [(j["kind"], j["status"]) for j in d["jobs"]] == [("transcribe", "done"), ("speakers", "done")]
        assert d["summary"]["recordings"][0]["speakersFrom"] == "talkers" and d["voiceNames"] == {"1000": "Speaker 1"} and d["who"]["tellVoices"]["done"] is True
    finally:
        env.close()


def test_telling_voices_apart_by_itself_can_be_switched_off_and_is_refused_where_there_is_nothing_to_do(tmp_path):
    env = studio(tmp_path, heard=HEARD, spoken=SPOKEN)
    try:
        assert env.ui("GET", "/settings").json()["autoTellVoices"] is True
        assert env.ui("PUT", "/settings", json={"autoTellVoices": 0}).status_code == 400
        assert env.ui("PUT", "/settings", json={"autoTellVoices": False}).json()["autoTellVoices"] is False
        # Not transcribed yet: there are no words to give to voices.
        sid, d = imported(env, sound_file(tmp_path, 72), transcribe=False)
        rid = d["session"]["recordings"][0]["id"]
        why = "This recording has no transcript made on this computer yet."
        assert d["jobs"] == [] and d["who"]["tellVoices"] == {"possible": False, "done": False, "automatic": False, "recordings": {rid: {"possible": False, "done": False, "why": why}}}
        r = env.ui("POST", f"/sessions/{sid}/speakers")
        assert r.status_code == 400 and r.json()["error"] == why
        # Transcribed, with the switch off: the words alone, and the page can offer the rest.
        env.ui("POST", f"/sessions/{sid}/transcribe", json={"recordingIds": None})
        env.wait_jobs()
        d = env.ui("GET", f"/sessions/{sid}").json()
        assert [j["kind"] for j in d["jobs"]] == ["transcribe"] and d["speakers"] == {} and d["voiceNames"] == {}
        assert d["who"]["tellVoices"] == {"possible": True, "done": False, "automatic": False, "recordings": {rid: {"possible": True, "done": False, "why": None}}}
        # Asked for, it is done.
        assert [j["kind"] for j in env.ui("POST", f"/sessions/{sid}/speakers").json()["jobs"]] == ["speakers"]
        env.wait_jobs()
        d = env.ui("GET", f"/sessions/{sid}").json()
        assert d["who"]["tellVoices"]["done"] is True and d["voiceNames"] == {"1000": "Speaker 1", "1001": "Speaker 2"}
        # A transcript the model that tells voices apart wrote itself has its own speakers: there is nothing to do.
        env.ui("POST", f"/sessions/{sid}/transcribe", json={"model": "talkers", "recordingIds": None})
        env.wait_jobs()
        d = env.ui("GET", f"/sessions/{sid}").json()
        assert d["who"]["tellVoices"]["possible"] is False and d["who"]["tellVoices"]["recordings"][rid]["why"] == "Talkers told the speakers apart itself when it wrote this transcript."
        assert env.ui("POST", f"/sessions/{sid}/speakers").status_code == 400
    finally:
        env.close()
