"""Where somebody starts while somebody else is speaking (talkover.py): the places and what came of
them, on turns and words written out by hand; what they are found in, whichever way a recording's
speakers were told apart; how they are counted for each person (stats.py); and through the app: a
meeting transcribed speaker by speaker, its places kept in the sidecar with how loud, counted on
the Stats tab and marked in the transcript with both people's words, and found again when a
person says who said a line or names two voices as one person; and that what is counted is what
is marked, and is worked out no more often than it has to be."""

from __future__ import annotations

import json

import numpy as np

from audiocool_desktop import audio, stats, talkover
from audiocool_desktop import sessionfmt as fmt
from audiocool_desktop import turns as turns_mod
from audiocool_desktop.engines.base import Result
from audiocool_desktop.engines.fake import FakeEngine
from audiocool_desktop.library import SIDECAR, clean_sidecar
from conftest import PEOPLE, T0, Env, phone_session
from standins import TalkersEngine

ADA, GRACE = PEOPLE[:2]
A, B = 1000, 1001


def said(voice, start, text, every=300, lasts=250):
    """Words of one voice, ``(start, end, voice, text)``, one every ``every`` ms from ``start``."""
    return [(start + i * every, start + i * every + lasts, voice, word) for i, word in enumerate(text.split())]


def turns_of(words):
    return [(s, e, v) for s, e, v, _ in words]


def found(*words):
    every = [w for ws in words for w in ws]
    return talkover.find(turns_of(every), every)


ON = "so what we need to do now is move the budget to the next quarter and then see where we are"  # 21 words, 6.25 s
STOPS = "so what we need to do now is move the budget"  # 11 words, 3.25 s
IN = "no wait I think we agreed on the other plan last week"  # 12 words, 3.55 s


def test_somebody_starting_while_somebody_else_speaks_is_a_place_with_what_came_of_it():
    # Grace comes in 2.4 s into what Ada is saying. Ada stops 0.9 s later and Grace goes on: she took it.
    ada, grace = said(A, 0, STOPS), said(B, 2400, IN)
    (event,) = found(ada, grace)
    assert event == {"s": 2400, "e": 3250, "by": B, "over": A, "aEnd": 3250, "bEnd": 2400 + 11 * 300 + 250, "outcome": "took",
                     "usualDb": None, "otherDb": None}
    # Ada goes on and Grace stops after three words: she tried.
    (event,) = found(said(A, 0, ON), said(B, 2400, "no wait I"))
    assert (event["outcome"], event["e"], event["bEnd"]) == ("tried", 3250, 3250)
    # Both go on: neither stopped.
    (event,) = found(said(A, 0, ON), said(B, 2400, IN))
    assert event["outcome"] == "both" and event["e"] == 2400 + 11 * 300 + 250


def test_what_is_not_a_place():
    ada = said(A, 0, ON)
    # "Yeah", "mm-hmm", "right": somebody saying "go on" doesn't ask for the floor.
    assert found(ada, said(B, 2400, "yeah")) == [] and found(ada, said(B, 2400, "mm-hmm right")) == [] and found(ada, said(B, 2400, "all right")) == []
    assert len(found(ada, said(B, 2400, "yeah but no"))) == 1
    # Two people who start within 0.3 s of each other started together.
    assert found(said(A, 1000, ON), said(B, 1200, IN)) == [] and len(found(said(A, 1000, ON), said(B, 1400, IN))) == 1
    # Coming in on the last word of what somebody says (they go on less than 0.2 s) is not coming in over them.
    assert found(said(A, 0, "we are done here"), said(B, 1100, IN)) == []
    assert len(found(said(A, 0, "we are done here now"), said(B, 1100, IN))) == 1
    # A turn with no words (a laugh, a cough, or words the transcript lacks) can't be told.
    assert talkover.find(turns_of(ada) + [(2400, 4000, B)], ada) == []
    # A pause of up to a second is a speaker's own: Grace coming in on one comes in while Ada is
    # speaking. After a longer one, Ada is the one who comes in.
    assert [(e["by"], e["over"]) for e in found(said(A, 0, "one two three") + said(A, 1600, "four five six seven"), said(B, 1000, IN))] == [(B, A)]
    assert [(e["by"], e["over"]) for e in found(said(A, 0, "one two three") + said(A, 2400, "four five six seven"), said(B, 1100, IN))] == [(A, B)]


def test_how_loud_the_one_who_came_in_was_against_their_usual_and_against_the_other():
    # Two seconds of silence, Ada alone at -30 dB, Grace coming in for a second with the sound
    # 6.25 times as strong, Grace alone at -30 dB, silence: Grace added 5.25 times Ada's power,
    # which is 7.2 dB over her own usual level and Ada's.
    level = np.full(140, -90.0)
    level[20:120] = -30.0
    level[50:60] = -30.0 + 10 * np.log10(6.25)
    turns = [(2000, 6000, A), (5000, 12000, B)]
    words = said(A, 2000, "w " * 13, every=300) + said(B, 5000, "w " * 23, every=300)
    (event,) = talkover.find(turns, words, level)
    assert event["outcome"] == "took" and event["usualDb"] == event["otherDb"] == 7.2 and talkover.louder(event) is True
    # Where the sound didn't rise when she came in, her share of it can't be told from Ada's.
    flat = level.copy()
    flat[50:60] = -30.0
    (event,) = talkover.find(turns, words, flat)
    assert event["usualDb"] is None and event["otherDb"] is None and talkover.louder(event) is None
    # Nor where they spoke at once for less than 0.3 s.
    (event,) = talkover.find([(2000, 5200, A), (5000, 12000, B)], words, level)
    assert event["usualDb"] is None


def line(start, text, every=300, lasts=250):
    words = text.split()
    return {"s": start, "e": start + (len(words) - 1) * every + lasts, "t": text, "w": [i * every for i in range(len(words))],
            "we": [i * every + lasts for i in range(len(words))]}


def recording(lines, voices, **more):
    return {"id": "r1", "file": "recording-1.m4a", "transcript": lines, "speakers": [[seg["s"], seg["e"], v] for seg, v in zip(lines, voices) if v is not None],
            **more}


def test_what_the_places_are_found_in_whichever_way_the_speakers_were_told_apart():
    lines = [line(0, STOPS), line(2400, IN)]
    # A transcript made speaker by speaker: its words are the turns, Ada's and Grace's overlapping.
    rec = recording(lines, [A, B])
    turns, words = talkover.inputs(rec, {"model": "talkers"})
    assert turns == [(s, e, v) for s, e, v, _ in words] and words[:2] == [(0, 250, A, "so"), (300, 550, A, "what")] and words[11] == (2400, 2650, B, "no")
    assert [e["outcome"] for e in talkover.find(turns, words)] == ["took"]
    # With the turns its model heard in the sound (the hybrid's diarizer): those, numbered as it
    # numbers its lines, by their first line, and a voice with turns and no line after them.
    heard = {"model": "hybrid", "turns": [[0, 3300, 0], [2300, 6000, 1], [7000, 8000, 2]]}
    turns, _ = talkover.inputs(rec, {"model": "hybrid"}, heard)
    assert turns == [(0, 3300, A), (2300, 6000, B)]  # voice 2 has no line: nobody's
    # Turns another model heard are not this transcript's.
    assert talkover.inputs(rec, {"model": "talkers"}, heard)[0] == talkover.inputs(rec, {"model": "talkers"})[0]
    # A transcript with one voice to a word, its speakers made from a model's turns (its lines cut
    # where the voice changes, the voices numbered as they come: App._made_speakers): the turns,
    # where two people speak at once, have both, as the lines can't.
    heard = [[0, 4000, 5], [2400, 4200, 6]]
    cut, who = turns_mod.by_voice(heard, [line(0, "so what we need to do now"), line(2400, "no wait I think we agreed")])
    assert [seg["t"] for seg in cut] == ["so what we need to do now", "no wait I think we", "agreed"] and who == [5, 5, 6]
    one_stream = recording(cut, [A, A, B])
    turns, _ = talkover.inputs(one_stream, {"model": "qwen", "speakersFrom": "talkers"}, {"model": "talkers", "turns": heard})
    assert turns == [(0, 4000, A), (2400, 4200, B)]
    # Turns that no longer fit the lines are not used (they would cut them again).
    assert talkover.inputs(one_stream, {"model": "qwen", "speakersFrom": "talkers"}, {"model": "talkers", "turns": [[0, 2600, 5], [2600, 9000, 6]]})[0] == [
        (s, e, v) for s, e, v, _ in talkover.inputs(one_stream)[1]]
    # The phone's own turns follow the sound, not the lines: they are the time.
    phone = {"id": "r1", "transcript": [line(0, STOPS), line(2400, IN)], "speakers": [[0, 3000, A], [2400, 6000, B], [7000, 8000, 1002]]}
    assert talkover.inputs(phone)[0] == [(0, 3000, A), (2400, 6000, B)]  # (1002 has no line)
    # Nothing to find: no transcript, no voices, a stream's live text.
    assert talkover.inputs({"id": "r1"}) is None and talkover.inputs({"id": "r1", "transcript": lines}) is None
    assert talkover.inputs(rec, {"model": "live", "live": True}) is None


def test_a_line_a_person_gave_to_somebody_else_is_their_time_not_the_voice_the_machine_heard():
    lines = [line(0, STOPS), line(2400, IN)]
    # The machine heard one voice, and had both lines as Ada's; a person said the second is Grace's.
    rec = recording(lines, [A, B])
    turns, _ = talkover.inputs(rec, {"model": "hybrid"}, {"model": "hybrid", "turns": [[0, 6000, 0]]}, corrected={1: A})
    grace = [(s, e, v) for s, e, v in turns if v == B]
    assert (0, 2400, A) in turns and (5950, 6000, A) in turns and grace[0] == (2400, 2650, B) and len(grace) == 12
    # Her line's time is no longer Ada's, but for the words of Ada's own line in it.
    assert [(s, e) for s, e, v in turns if v == A and s < 5950 and e > 2400] == [(2400, 2650), (2700, 2950), (3000, 3250)]
    heard = {"model": "hybrid", "turns": [[0, 3300, 0], [2300, 6000, 1]]}
    assert talkover.inputs(rec, {"model": "hybrid"}, heard)[0] == [(0, 3300, A), (2300, 6000, B)]


def test_a_line_given_to_somebody_else_leaves_the_other_lines_of_its_old_voice_their_time():
    # As above: the machine had both lines as Ada's, and a person said the second is Grace's. Ada's
    # own line goes on to 3.25 s, Grace's starts at 2.4 s: Grace came in on Ada and took it.
    rec = recording([line(0, STOPS), line(2400, IN)], [A, B])
    turns, words = talkover.inputs(rec, {"model": "hybrid"}, {"model": "hybrid", "turns": [[0, 6000, 0]]}, corrected={1: A})
    assert [(e["by"], e["over"], e["outcome"]) for e in talkover.find(turns, words)] == [(B, A, "took")]


def test_two_lines_given_each_others_voice_keep_the_words_they_were_given():
    # Ada says lines 0 and 2 (0 to 3.85 s, 5.5 to 8.95 s) and Grace line 1 (5 to 7.85 s): Ada came in
    # on Grace at 5.5 s. The machine, and its diarizer, had lines 1 and 2 the other way round, and a
    # person gives each the other's voice, in either order.
    lines = [line(0, " ".join(["word"] * 13)), line(5000, " ".join(["word"] * 10)), line(5500, " ".join(["word"] * 12))]
    rec = recording(lines, [A, B, A])
    assert [(e["by"], e["over"]) for e in talkover.find(*talkover.inputs(rec, {"model": "talkers"}))] == [(A, B)]
    heard = {"model": "hybrid", "turns": [[0, 3850, 0], [5000, 7850, 0], [5500, 8950, 1]]}
    for corrected in ({1: A, 2: B}, {2: B, 1: A}):
        turns, words = talkover.inputs(rec, {"model": "hybrid"}, heard, corrected=corrected)
        assert all(any(s <= w[0] and w[1] <= e and v == B for s, e, v in turns) for w in words if w[2] == B)
        assert [(e["by"], e["over"]) for e in talkover.find(turns, words)] == [(A, B)]


ADA_TALKS = " ".join(["word"] * 33)  # 0 to 9.85 s
GRACE_NEXT = "right so the next thing on the list is the budget for the spring"  # 10.5 to 14.65 s


def test_a_voice_heard_with_no_line_is_nobody_and_comes_in_on_nobody():
    # Ada finishes at 9.85 s and Grace starts at 10.5 s. The diarizer heard a third voice too, from
    # 8 s to 12 s, numbered after those with lines (engines/hybrid.py): a laugh, a cough, words no
    # model wrote. It isn't Ada's speech, and nobody started while anybody else was speaking.
    rec = recording([line(0, ADA_TALKS), line(10_500, GRACE_NEXT)], [A, B])
    heard = {"model": "hybrid", "turns": [[0, 9850, 0], [8000, 12_000, 2], [10_500, 14_650, 1]]}
    turns, words = talkover.inputs(rec, {"model": "hybrid"}, heard)
    assert turns == [(0, 9850, A), (10_500, 14_650, B)] and talkover.find(turns, words) == []


def test_somebody_who_speaks_only_over_somebody_else_keeps_their_turns():
    # Ada speaks from 0 to 11.95 s; Grace's one line, "no wait that is not what we agreed", is over
    # her, and the diarizer heard her there. Her turn is hers, however much of it Ada's words fill.
    rec = recording([line(0, " ".join(["word"] * 40)), line(4000, "no wait that is not what we agreed")], [A, B])
    heard = {"model": "hybrid", "turns": [[0, 11_950, 0], [3950, 6450, 1]]}
    turns, words = talkover.inputs(rec, {"model": "hybrid"}, heard)
    assert turns == [(0, 11_950, A), (3950, 6450, B)]
    assert [(e["by"], e["over"]) for e in talkover.find(turns, words)] == [(B, A)]


def test_one_person_heard_as_two_voices_is_one_person_speaking_on():
    # Ada speaks from 0 to 20 s, heard as one voice until 6 s and as another after; Grace comes in at
    # 5 s and speaks until 12 s.
    rec = recording([line(0, " ".join(["word"] * 20)), line(5000, " ".join(["word"] * 24)), line(6000, " ".join(["word"] * 47))], [A, B, 1002])
    # As two people: Grace took it from the first, and the second came in on her.
    events = talkover.find(*talkover.inputs(rec, {"model": "talkers"}))
    assert [(e["by"], e["over"], e["outcome"]) for e in events] == [(B, A, "took"), (1002, B, "both")]
    # As one: Grace came in on Ada, and both went on.
    turns, words = talkover.inputs(rec, {"model": "talkers"}, same={1002: A})
    assert {v for *_, v in turns} == {v for _, _, v, _ in words} == {A, B}
    assert [(e["by"], e["over"], e["outcome"]) for e in talkover.find(turns, words)] == [(B, A, "both")]


def test_the_key_stands_for_the_turns_the_words_and_the_sound():
    turns, words = talkover.inputs(recording([line(0, ON), line(2400, IN)], [A, B]), {"model": "talkers"})
    key = talkover.key(turns, words, "recording-1.m4a:1000")
    assert key == talkover.key(list(turns), list(words), "recording-1.m4a:1000") and len(key) == 16
    assert key != talkover.key(turns, words, None) and key != talkover.key(turns, words, "recording-1.m4a:1001")
    assert key != talkover.key(turns, [w if i != 22 else (*w[:3], "yeah") for i, w in enumerate(words)], "recording-1.m4a:1000")
    # And for which voices were taken for one person's.
    assert key == talkover.key(turns, words, "recording-1.m4a:1000", {}) == talkover.key(turns, words, "recording-1.m4a:1000", {A: A})
    assert key != talkover.key(turns, words, "recording-1.m4a:1000", {1002: A})


def test_in_the_transcript_a_place_has_both_peoples_words():
    lines = [line(0, ON), line(2400, IN)]
    events = talkover.find(*talkover.inputs(recording(lines, [A, B]), {"model": "talkers"}))
    (mark,) = talkover.marks(lines, [A, B], events)
    # Ada's words for up to three seconds before Grace came in and after, Grace's from then.
    assert (mark["line"], mark["overLine"]) == (1, 0)
    assert mark["overBefore"] == "so what we need to do now is" and mark["overAfter"] == "move the budget to the next quarter and then see"
    assert mark["byWords"] == "no wait I think we agreed on the other plan"
    # A place whose words are gone from the transcript (a line given to somebody else meanwhile) isn't shown.
    assert talkover.marks(lines, [A, A], events) == []


def test_what_is_kept_is_checked_where_it_is_read():
    good = {"s": 1, "e": 2, "by": B, "over": A, "aEnd": 2, "bEnd": 9, "outcome": "took", "usualDb": 1.5, "otherDb": None}
    assert talkover.clean([good, {**good, "outcome": "won"}, {**good, "s": -1}, {**good, "by": "1001"}, {**good, "usualDb": float("nan")}, 3]) == [good]
    assert talkover.clean(None) == [] and talkover.clean({"s": 1}) == []
    kept = clean_sidecar({"talkover": {"r1": {"key": "k", "events": [good]}, "r2": "no"}})
    assert kept["talkover"] == {"r1": {"key": "k", "events": [good]}}
    assert "talkover" not in clean_sidecar({"talkover": ["no"]})


def session(voices, names=None, rooms=None):
    return {"id": "s1", "title": "Weekly", "createdAt": 0, "notes": [], "voices": [
        {"id": v, **({"name": names[v]} if names and v in names else {}), **({"room": rooms[v]} if rooms and v in rooms else {})} for v in voices],
        "recordings": [{"id": "r1", "file": "recording-1.m4a", "durationMs": 60_000, "transcript": [line(0, ON), line(10_000, IN), line(20_000, ON)],
                        "speakers": [[0, 6250, A], [10_000, 13_550, B], [20_000, 26_250, 1002]]}]}


def event(by, over, outcome="took", usual=None):
    return {"s": 1000, "e": 2000, "by": by, "over": over, "aEnd": 2000, "bEnd": 5000, "outcome": outcome, "usualDb": usual, "otherDb": None}


def test_each_person_is_counted_for_starting_while_somebody_else_spoke_and_for_being_started_over():
    places = [event(B, A, "took", 7.0), event(B, A, "tried", 2.0), event(B, A, "both"), event(A, B, "took", 6.0), event(B, 1002, "took")]
    found = stats.session_statistics(session([A, B, 1002], {A: ADA, B: GRACE, 1002: ADA}), talk_over={"r1": places})
    rows = {row["name"]: row for row in found["rows"]}
    # Ada's two voices are one person: Grace starting over either is starting over Ada.
    assert rows[GRACE]["talkOver"] == {"started": 4, "took": 2, "stopped": 1, "louder": 1, "measured": 2, "overThem": 1}
    assert rows[ADA]["talkOver"] == {"started": 1, "took": 1, "stopped": 0, "louder": 1, "measured": 1, "overThem": 4}
    assert found["talkOver"] == {"places": 5, "measured": 3, "louderDb": 6.0}
    # One person heard as two voices, one starting over the other, is that person speaking on.
    found = stats.session_statistics(session([A, B, 1002], {A: ADA, B: GRACE, 1002: ADA}), talk_over={"r1": [event(1002, A)]})
    assert found["talkOver"]["places"] == 0 and all(row["talkOver"]["started"] == 0 for row in found["rows"])
    # A room's figures are its people's.
    found = stats.session_statistics(session([A, B, 1002], {A: ADA, B: GRACE}, rooms={A: "Room 4", B: "Room 4"}), talk_over={"r1": places})
    (room,) = [row for row in found["rows"] if row["kind"] == "room"]
    # (Speaker 3 is nobody's name now: Grace starting over them is not starting over Ada.)
    assert room["talkOver"]["started"] == 4 + 1 and room["talkOver"]["overThem"] == 3 + 1
    # Without the places, no figures are made up.
    assert "talkOver" not in stats.session_statistics(session([A, B, 1002]))
    assert all("talkOver" not in row for row in stats.session_statistics(session([A, B, 1002]))["rows"])


SR = 44_100


def meeting_audio(path):
    """Fourteen seconds: two of silence, Ada alone, both for a second with the sound 6.25 times as
    strong, Grace alone, two of silence (a tone for each, as the tests' voices are)."""
    def tone(seconds, amplitude, freq):
        t = np.arange(int(SR * seconds)) / SR
        return (amplitude * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    samples = np.concatenate([np.zeros(2 * SR, np.float32), tone(3, 0.1, 300), tone(1, 0.25, 300), tone(6, 0.1, 300), np.zeros(2 * SR, np.float32)])
    audio.encode_aac(samples, path)
    return path.read_bytes()


def on_disk(env, sid):
    folder = env.app.library.get(sid).folder
    return json.loads((folder / "session.json").read_text()), json.loads((folder / SIDECAR).read_text())


def test_a_meeting_has_its_places_kept_counted_and_marked_and_found_again_when_a_line_is_given_to_somebody(tmp_path):
    # The model that tells voices apart hears Ada from 2 s to 6 s and Grace from 5 s to 12 s.
    talkers = TalkersEngine("talkers", "Talkers", [(2000, 6000, 0), (5000, 12000, 1)])
    env = Env(tmp_path, engines=[talkers])
    try:
        sid = "a1b2c3d4e5f6"
        data = meeting_audio(tmp_path / "meeting.m4a")
        assert env.put_session(phone_session(sid, recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 14_000}], notes=[]),
                               {"recording-1.m4a": len(data)}).status_code == 200
        assert env.upload(sid, "recording-1.m4a", data).status_code == 204
        assert env.ui("POST", f"/sessions/{sid}/transcribe", json={"model": "talkers", "recordingIds": None}).status_code == 200
        env.wait_jobs(60)
        env.app.library.name_voice(sid, A, ADA)
        env.app.library.name_voice(sid, B, GRACE)
        session, sidecar = on_disk(env, sid)
        # Kept in the sidecar, with how loud: Grace came in at 5 s, Ada stopped at 6 s, Grace went on.
        kept = sidecar["talkover"]["r1"]
        assert kept["levels"] is True and isinstance(kept["key"], str) and isinstance(kept["at"], int)
        (place,) = kept["events"]
        assert {k: place[k] for k in ("s", "e", "by", "over", "aEnd", "bEnd", "outcome")} == {
            "s": 5000, "e": 6000, "by": B, "over": A, "aEnd": 6000, "bEnd": 12000, "outcome": "took"}
        assert 6.0 <= place["usualDb"] <= 8.5 and "talkover" not in session  # the phone's file has none of it
        d = env.ui("GET", f"/sessions/{sid}").json()
        # On the Stats tab: Grace started while Ada was speaking, Ada stopped, and Grace was louder than her usual.
        rows = {row["name"]: row for row in d["statistics"]["rows"]}
        assert rows[GRACE]["talkOver"] == {"started": 1, "took": 1, "stopped": 0, "louder": 1, "measured": 1, "overThem": 0}
        assert rows[ADA]["talkOver"] == {"started": 0, "took": 0, "stopped": 0, "louder": 0, "measured": 0, "overThem": 1}
        assert d["statistics"]["talkOver"] == {"places": 1, "measured": 1, "louderDb": 6.0, "pending": False}
        # In the transcript: a mark at Grace's line, with what both were saying then.
        (mark,) = d["talkover"]["r1"]
        assert (mark["line"], mark["overLine"], mark["by"], mark["over"], mark["louder"]) == (1, 0, B, A, True)
        assert (mark["overBefore"], mark["overAfter"], mark["byWords"]) == ("voice 0 speaking", "", "voice 1 speaking")
        # A person says Grace's line was Ada's: nobody came in over anybody, and that is found again.
        r = env.ui("PUT", f"/sessions/{sid}/recordings/r1/speakers", json={"lines": [1], "s": [5000], "e": [12000], "voice": A})
        assert r.status_code == 200, r.text
        env.wait_jobs(60)
        assert on_disk(env, sid)[1]["talkover"]["r1"]["events"] == []
        d = env.ui("GET", f"/sessions/{sid}").json()
        assert d["talkover"]["r1"] == [] and d["statistics"]["talkOver"]["places"] == 0
    finally:
        env.close()


def test_in_turns_where_nobody_speaks_at_once_only_somebody_coming_in_during_a_pause_is_found(tmp_path):
    # The phone's transcript and its turns, one voice at a time: Grace asks "which fence" in a
    # pause of Ada's, and Ada goes on.
    env = Env(tmp_path)
    try:
        sid = "a1b2c3d4e5f6"
        lines = [line(0, "so the beds go along the fence this year and the herbs"), line(3500, "which fence"), line(4200, ON)]
        rec = {"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 12_000, "transcript": lines,
               "speakers": [[0, 3250, 0], [3500, 4050, 1], [4200, 10_450, 0]]}
        assert env.put_session(phone_session(sid, recordings=[rec], notes=[]) | {"voices": [{"id": 0, "name": ADA}, {"id": 1, "name": GRACE}]}).status_code == 200
        d = env.ui("GET", f"/sessions/{sid}").json()
        (mark,) = d["talkover"]["r1"]
        assert (mark["by"], mark["over"], mark["outcome"], mark["byWords"]) == (1, 0, "tried", "which fence")
        # The page says that's all that can be found in such turns: nobody speaks at once in them.
        assert d["statistics"]["totals"]["overlapMs"] == 0 and d["statistics"]["talkOver"]["places"] == 1
        # Grace's words are a "yeah": nothing.
        env.put_session(phone_session(sid, recordings=[rec | {"transcript": [lines[0], line(3500, "yeah right"), lines[2]]}], notes=[], updated=T0 + 1)
                        | {"voices": [{"id": 0, "name": ADA}, {"id": 1, "name": GRACE}]})
        assert env.ui("GET", f"/sessions/{sid}").json()["talkover"]["r1"] == []
    finally:
        env.close()


def test_a_recording_whose_marks_cant_be_made_leaves_the_page_as_it_was(tmp_path, monkeypatch):
    env = Env(tmp_path)
    try:
        sid = "a1b2c3d4e5f6"
        rec = {"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 12_000, "transcript": [line(0, ON), line(2400, IN)],
               "speakers": [[0, 6250, 0], [2400, 5950, 1]]}
        env.put_session(phone_session(sid, recordings=[rec], notes=[]) | {"voices": [{"id": 0, "name": ADA}, {"id": 1, "name": GRACE}]})

        def broken(*_):
            raise ValueError("a bug")
        monkeypatch.setattr(talkover, "marks", broken)
        r = env.ui("GET", f"/sessions/{sid}")
        assert r.status_code == 200 and r.json()["talkover"] == {} and r.json()["session"]["recordings"][0]["transcript"]
    finally:
        env.close()


def test_until_the_worker_has_found_them_with_the_level_they_are_found_without_it(tmp_path):
    env = Env(tmp_path, start_worker=False)
    try:
        sid = "a1b2c3d4e5f6"
        data = meeting_audio(tmp_path / "meeting.m4a")
        env.put_session(phone_session(sid, recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 14_000}], notes=[]),
                        {"recording-1.m4a": len(data)})
        env.upload(sid, "recording-1.m4a", data)
        lib = env.app.library
        lib.set_transcript(sid, "r1", [line(2000, "w " * 13), line(5000, "w " * 23)], "talkers", "Talkers", line_voices=[0, 1])
        events, fresh = lib.get(sid).talkover_events("r1")
        assert not fresh and len(events) == 1 and events[0]["usualDb"] is None
        # The page asks for them; the worker, between jobs, finds them with the level and keeps them.
        assert env.ui("GET", f"/sessions/{sid}").json()["statistics"]["talkOver"]["pending"] is True and sid in env.app._talkover_due
        assert env.app.see_to_talkover(sid) == 1
        events, fresh = lib.get(sid).talkover_events("r1")
        assert fresh and events[0]["usualDb"] is not None and env.app.see_to_talkover(sid) == 0  # nothing new to find
        # A line's words corrected: what Grace said is found again.
        lib.edit_transcript_line(sid, "r1", 1, "yeah")
        assert lib.get(sid).talkover_events("r1") == ([], False)
        assert env.app.see_to_talkover(sid) == 1 and lib.get(sid).talkover_events("r1") == ([], True)
        # A recording with no speakers told apart any more has none kept.
        lib.set_transcript(sid, "r1", [line(2000, "w w w")], "fake-best", "Fake best")
        assert env.app.see_to_talkover(sid) == 0 and "talkover" not in on_disk(env, sid)[1]
        assert fmt.line_voices(lib.get(sid).recording("r1")) == [None]
    finally:
        env.close()


def test_a_person_naming_two_voices_as_one_has_the_places_found_again(tmp_path):
    env = Env(tmp_path, start_worker=False)
    try:
        sid = "a1b2c3d4e5f6"
        lines = [line(0, " ".join(["word"] * 20)), line(5000, " ".join(["word"] * 24)), line(6000, " ".join(["word"] * 47))]
        rec = {"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 21_000, "transcript": lines,
               "speakers": [[seg["s"], seg["e"], v] for seg, v in zip(lines, [0, 1, 2])]}
        env.put_session(phone_session(sid, recordings=[rec], notes=[]) | {"voices": [{"id": 0, "name": ADA}, {"id": 1, "name": GRACE}, {"id": 2}]})
        assert env.app.see_to_talkover(sid) == 1
        d = env.ui("GET", f"/sessions/{sid}").json()
        assert [(m["by"], m["over"]) for m in d["talkover"]["r1"]] == [(1, 0), (2, 1)] and d["statistics"]["talkOver"]["places"] == 2
        # Somebody says the third voice is Ada's too: what was kept is not what the recording is now.
        env.app.library.name_voice(sid, 2, ADA)
        events, fresh = env.app.library.get(sid).talkover_events("r1")
        assert not fresh and [(e["by"], e["over"], e["outcome"]) for e in events] == [(1, 0, "both")]
        assert env.app.see_to_talkover(sid) == 1 and env.app.library.get(sid).talkover_events("r1")[1] is True
        d = env.ui("GET", f"/sessions/{sid}").json()
        rows = {row["name"]: row["talkOver"] for row in d["statistics"]["rows"]}
        assert d["statistics"]["talkOver"]["places"] == 1 and [(m["by"], m["over"]) for m in d["talkover"]["r1"]] == [(1, 0)]
        assert (rows[GRACE]["started"], rows[GRACE]["took"], rows[ADA]["started"], rows[ADA]["overThem"]) == (1, 0, 0, 1)
    finally:
        env.close()


def test_every_place_counted_is_marked_in_the_transcript(tmp_path):
    # Ada speaks from 0 to 9.85 s. The diarizer hears Grace from 5 s (a laugh, a breath), but her
    # words begin at 8.5 s: there are none of hers where she came in to show. talkover.find has the
    # place (the figures in docs/evaluation/talking-at-once.md are its), and the page neither counts
    # nor marks it.
    lines = [line(0, ADA_TALKS), line(8500, "no wait that is not what we agreed at all we said the spring and not the summer for the beds")]
    heard = [[0, 9850, 0], [5000, 15_600, 1]]
    assert len(talkover.find(*talkover.inputs(recording(lines, [A, B]), {"model": "hybrid"}, {"model": "hybrid", "turns": heard}))) == 1
    env = Env(tmp_path, start_worker=False)
    try:
        sid = "a1b2c3d4e5f6"
        env.put_session(phone_session(sid, recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 16_000}], notes=[]))
        lib = env.app.library
        lib.set_transcript(sid, "r1", lines, "hybrid", "Hybrid", line_voices=[0, 1])
        lib.set_audio_turns(sid, "r1", {"model": "hybrid", "modelName": "Hybrid", "turns": heard})
        lib.name_voice(sid, A, ADA)
        lib.name_voice(sid, B, GRACE)
        d = env.ui("GET", f"/sessions/{sid}").json()
        assert d["talkover"]["r1"] == [] and d["statistics"]["talkOver"]["places"] == 0
        assert all(row["talkOver"]["started"] == row["talkOver"]["overThem"] == 0 for row in d["statistics"]["rows"])
    finally:
        env.close()


class HybridLike(FakeEngine):
    """Writes speaker by speaker and keeps its diarizer's own turns (Result.turns), numbered as its
    lines, with a voice that has turns and no lines after them, as engines/hybrid.py does."""

    speakers = True

    def __init__(self, lines, line_voices, turns):
        super().__init__("hybrid", "Hybrid stand-in")
        self.lines, self.line_voices, self.turns = lines, line_voices, turns

    def transcribe_file(self, path, progress=lambda f, phase=None: None, cancelled=lambda: False):
        return Result(segments=[dict(seg) for seg in self.lines], duration_ms=audio.probe_duration_ms(path), device=self.device,
                      line_voices=list(self.line_voices), turns=[list(t) for t in self.turns], overlaps=[])


def test_through_the_app_a_voice_heard_with_no_line_makes_no_place(tmp_path):
    engine = HybridLike([line(0, ADA_TALKS), line(10_500, GRACE_NEXT)], [0, 1], [[0, 9850, 0], [8000, 12_000, 2], [10_500, 14_650, 1]])
    env = Env(tmp_path, engines=[engine])
    try:
        sid = "a1b2c3d4e5f6"
        data = meeting_audio(tmp_path / "meeting.m4a")
        env.put_session(phone_session(sid, recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 14_000}], notes=[]),
                        {"recording-1.m4a": len(data)})
        env.upload(sid, "recording-1.m4a", data)
        assert env.ui("POST", f"/sessions/{sid}/transcribe", json={"model": "hybrid", "recordingIds": None}).status_code == 200
        env.wait_jobs(60)
        env.app.library.name_voice(sid, A, ADA)
        env.app.library.name_voice(sid, B, GRACE)
        assert env.app.library.get(sid).audio_turns("r1")["turns"][1] == [8000, 12_000, 2]
        d = env.ui("GET", f"/sessions/{sid}").json()
        assert d["statistics"]["talkOver"]["places"] == 0 and d["talkover"]["r1"] == []
    finally:
        env.close()


def one_place(sid, updated=T0):
    """A phone's session in which Grace comes in on Ada once."""
    rec = {"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": 12_000, "transcript": [line(0, ON), line(2400, IN)],
           "speakers": [[0, 6250, 0], [2400, 5950, 1]]}
    return phone_session(sid, recordings=[rec], notes=[], updated=updated) | {"voices": [{"id": 0, "name": ADA}, {"id": 1, "name": GRACE}]}


def test_notes_and_exports_are_written_without_finding_the_places(tmp_path, monkeypatch):
    env = Env(tmp_path, start_worker=False)
    try:
        sid = "a1b2c3d4e5f6"
        env.put_session(one_place(sid))
        found = []
        inputs = talkover.inputs
        monkeypatch.setattr(talkover, "inputs", lambda *a, **k: found.append(a) or inputs(*a, **k))
        # notes.md is written again for a new title, and the exports are made, with who spoke how
        # much and without the places, which they don't show.
        env.app.library.rename(sid, "Weekly")
        assert "Weekly" in (env.app.library.get(sid).folder / "notes.md").read_text()
        for ext in ("md", "txt"):
            r = env.ui("GET", f"/sessions/{sid}/export.{ext}")
            assert r.status_code == 200 and ADA in r.text
        assert found == []
        assert env.ui("GET", f"/sessions/{sid}").json()["statistics"]["talkOver"]["places"] == 1 and found
    finally:
        env.close()


def test_a_page_read_again_doesnt_mark_the_places_again(tmp_path, monkeypatch):
    env = Env(tmp_path, start_worker=False)
    try:
        sid = "a1b2c3d4e5f6"
        env.put_session(one_place(sid))
        marked = []
        marks = talkover.marks
        monkeypatch.setattr(talkover, "marks", lambda *a, **k: marked.append(a) or marks(*a, **k))
        first, again = (env.ui("GET", f"/sessions/{sid}").json() for _ in range(2))
        assert first["talkover"] == again["talkover"] and len(first["talkover"]["r1"]) == 1 and len(marked) == 1
    finally:
        env.close()


def test_between_jobs_the_worker_finds_the_places_of_one_session_and_the_rest_while_it_has_no_job(tmp_path, monkeypatch):
    # Four sessions are due, as after an agent has read four meetings, and a transcription is queued.
    env = Env(tmp_path, start_worker=False)
    try:
        due = [f"a1b2c3d4e5f{i}" for i in range(4)]
        for sid in due:
            env.put_session(one_place(sid))
            env.app.queue_talkover(sid)
        env.sync_with_audio("b1b2c3d4e5f6")
        assert env.ui("POST", "/sessions/b1b2c3d4e5f6/transcribe", json={"model": "fake-best", "recordingIds": None}).status_code == 200
        done = []
        see_to = env.app.see_to_talkover
        monkeypatch.setattr(env.app, "see_to_talkover", lambda sid: done.append(sid) or see_to(sid))
        engine = env.engines[0]
        transcribe = engine.transcribe_file
        monkeypatch.setattr(engine, "transcribe_file", lambda *a, **k: done.append("job") or transcribe(*a, **k))
        # One session between one job and the next...
        assert env.app._see_to_due_talkover() is True and done == [due[0]]
        # ...so that the job waits for one more at most, and the rest are seen to while there is
        # none, one after another without waiting.
        env.app.jobs.start()
        assert env.app.jobs.wait_idle(4)
        assert done[:3] == [due[0], due[1], "job"] and set(done[3:]) == {due[2], due[3], "b1b2c3d4e5f6"}
        assert env.app._talkover_due == {} and all("talkover" in on_disk(env, sid)[1] for sid in due)
    finally:
        env.close()
