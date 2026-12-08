"""Who spoke how much: each person's time, words and turns, and a session's totals. The
arithmetic on sessions written out by hand, then a drawn meeting through the app: two people in a
room who talk over each other, words nobody was heard saying, and somebody the screen marked whom
the recording didn't hear."""

from __future__ import annotations

import numpy as np
import pytest

from audiocool_desktop import sessionfmt as fmt
from audiocool_desktop import stats
from conftest import PEOPLE, tone
from test_rooms import imported, line, meeting, studio

ADA, GRACE, ALAN, BOT = PEOPLE[:4]


def session(lines, voices, names=None, rooms=None, source=None, duration=120_000, **more):
    """A session of one recording whose lines are spoken by ``voices`` (a voice id for each):
    a transcript the desktop made, with a speaker turn for every line."""
    ids = sorted(set(voices))
    rec = {"id": "r1", "file": "recording-1.m4a", "durationMs": duration, "transcript": lines, "speakers": [[seg["s"], seg["e"], v] for seg, v in zip(lines, voices)]}
    if source:
        rec["speakersFrom"] = source
    return {"id": "s1", "title": "Weekly sync", "createdAt": 0, "recordings": [rec], "notes": [],
            "voices": [{"id": v, **({"name": names[v]} if names and v in names else {}), **({"room": rooms[v]} if rooms and v in rooms else {})} for v in ids], **more}


def rows(found):
    """The rows of a session's figures by what they are called (a room's people among them)."""
    return {row["name"] or row["kind"]: row for top in found["rows"] for row in [top] + top.get("people", [])}


def test_each_person_has_their_time_words_turns_and_shares():
    # Ada speaks for 20 s, Grace for 10 s, Ada again for 5 s after a pause: a word a second, each 0.8 s long.
    lines = [line(0, 10), line(10_000, 10), line(20_000, 10), line(40_000, 5)]
    found = stats.session_statistics(session(lines, [1000, 1000, 1001, 1000], names={1000: ADA, 1001: GRACE}))
    ada, grace = rows(found)[ADA], rows(found)[GRACE]
    # (Words under 0.3 s apart are one stretch: ten words are 9.8 s of speech, twenty 19.8 s.)
    assert (ada["speechMs"], ada["words"], ada["turns"], ada["longestTurnMs"], ada["wordsPerMinute"]) == (19_800 + 4_800, 25, 2, 19_800, round(25 * 60_000 / 24_600, 1))
    assert (grace["speechMs"], grace["words"], grace["turns"], grace["longestTurnMs"], grace["wordsPerMinute"]) == (9_800, 10, 1, 9_800, 61.2)
    assert (ada["share"], grace["share"], ada["wordShare"], grace["wordShare"]) == (round(24_600 / 34_400, 4), round(9_800 / 34_400, 4), round(25 / 35, 4), round(10 / 35, 4))
    assert [row["name"] for row in found["rows"]] == [ADA, GRACE] and all(row["kind"] == "person" and row["named"] and row["markedMs"] is None for row in found["rows"])
    assert found["totals"] == {"lengthMs": 120_000, "speechMs": 34_400, "silenceMs": 85_600, "overlapMs": 0, "spokenMs": 34_400, "words": 35}
    assert found["onScreen"] is False
    # A line without word timing counts whole, pauses and all.
    whole = stats.session_statistics(session([{"s": 0, "e": 12_000, "t": "a line somebody corrected by hand"}, line(20_000, 2)], [1000, 1001]))
    assert (rows(whole)["Speaker 1"]["speechMs"], rows(whole)["Speaker 1"]["words"], rows(whole)["Speaker 2"]["speechMs"]) == (12_000, 6, 1_800)


def test_a_pause_inside_a_turn_is_the_speakers_whatever_model_timed_the_words():
    # Ada says sixty words in half a minute, two a second. One model's words end when the next
    # begins; the speaker-by-speaker one's are cut short, 0.12 s each with gaps between them.
    full = [line(0, 20, every=500, lasts=500), line(10_000, 20, every=500, lasts=500), line(20_000, 20, every=500, lasts=500)]
    clipped = [line(0, 20, every=500, lasts=120), line(10_000, 20, every=500, lasts=120), line(20_000, 20, every=500, lasts=120)]
    one = rows(stats.session_statistics(session(full, [1000] * 3, names={1000: ADA}, duration=30_000)))[ADA]
    other = rows(stats.session_statistics(session(clipped, [1000] * 3, names={1000: ADA}, duration=30_000)))[ADA]
    # She spoke for half a minute at 120 words a minute either way: the gaps between words are hers.
    # (Counting the clipped words alone would make it 7.2 s at 500 words a minute.)
    assert (one["speechMs"], one["wordsPerMinute"], one["turns"], one["longestTurnMs"]) == (30_000, 120.0, 1, 30_000)
    assert (other["speechMs"], other["wordsPerMinute"], other["turns"], other["longestTurnMs"]) == (29_620, 121.5, 1, 29_620)
    # The same where one model wrote the words and the other's turns say who spoke: its turns are
    # as clipped as its words.
    heard = {"r1": {"model": "talkers", "turns": [[at, at + 120, 0] for at in range(0, 30_000, 500)]}}
    both = stats.session_statistics(session(full, [1000] * 3, names={1000: ADA}, source="talkers", duration=30_000), heard=heard)
    assert (rows(both)[ADA]["speechMs"], rows(both)[ADA]["wordsPerMinute"], both["totals"]["speechMs"], both["totals"]["silenceMs"]) == (30_000, 120.0, 30_000, 0)
    # A silence of more than a second is nobody's, though she goes on after it: one turn, less speech.
    paused = [line(0, 4, every=500, lasts=120), line(3_000, 4, every=500, lasts=120)]
    found = stats.session_statistics(session(paused, [1000, 1000], duration=5_000))
    assert (found["rows"][0]["speechMs"], found["rows"][0]["turns"], found["rows"][0]["longestTurnMs"], found["totals"]["silenceMs"]) == (3_240, 1, 3_240, 1_760)
    # And a pause somebody else speaks in is not hers: nobody talks over anybody here.
    filled = [{"s": 0, "e": 1_000, "t": "so that is"}, {"s": 1_200, "e": 1_500, "t": "yes"}, {"s": 1_800, "e": 3_000, "t": "what we decided"}]
    found = stats.session_statistics(session(filled, [1000, 1001, 1000], duration=3_000))
    assert [(row["speechMs"], row["turns"]) for row in found["rows"]] == [(2_200, 2), (300, 1)] and found["totals"]["overlapMs"] == 0 and found["totals"]["speechMs"] == 2_500


def test_time_two_people_speak_at_once_counts_for_each_of_them():
    # The model that tells voices apart heard them talk over each other from 20 to 24 s; the
    # transcript, one stream of words, gives those words to whoever was speaking already.
    lines = [line(0, 10), line(10_000, 10), line(20_000, 4), line(24_000, 6), line(30_000, 10)]
    heard = {"r1": {"model": "talkers", "turns": [[0, 24_000, 0], [20_000, 40_000, 1]]}}
    found = stats.session_statistics(session(lines, [1000, 1000, 1000, 1001, 1001], source="talkers", duration=40_000), heard=heard)
    one, two = rows(found)["Speaker 1"], rows(found)["Speaker 2"]
    assert (one["speechMs"], one["words"], two["speechMs"], two["words"]) == (24_000, 24, 20_000, 16)
    assert found["totals"] == {"lengthMs": 40_000, "speechMs": 40_000, "silenceMs": 0, "overlapMs": 4_000, "spokenMs": 44_000, "words": 40}
    # The shares are of all the speaking, which is more than the time there was speech, and still come to a whole.
    assert (one["share"], two["share"]) == (round(24 / 44, 4), round(20 / 44, 4)) and one["share"] + two["share"] == 1
    # Words a minute are for the time the person spoke, the time under the other's words included.
    assert (one["wordsPerMinute"], two["wordsPerMinute"]) == (60.0, 48.0)
    # Without the turns heard in the sound there is only the transcript to go by: nobody overlaps.
    alone = stats.session_statistics(session(lines, [1000, 1000, 1000, 1001, 1001], source="talkers", duration=40_000))
    assert (rows(alone)["Speaker 1"]["speechMs"], rows(alone)["Speaker 2"]["speechMs"], alone["totals"]["overlapMs"]) == (23_800, 15_800, 0)
    # A speaker-by-speaker transcript has lines that overlap by themselves.
    crossed = stats.session_statistics(session([{"s": 0, "e": 10_000, "t": "a long remark"}, {"s": 4_000, "e": 6_000, "t": "yes yes"}], [1000, 1001], duration=10_000))
    assert crossed["totals"]["overlapMs"] == 2_000 and crossed["totals"]["speechMs"] == 10_000 and crossed["totals"]["spokenMs"] == 12_000


def test_words_nobody_was_heard_saying_are_not_attributed():
    # Words from 30 to 36 s, while the model that tells voices apart heard nobody: the transcript
    # keeps them as a voice of their own ("Speaker 2"), which is nobody anyone knows.
    lines = [line(0, 10), line(10_000, 10), line(30_000, 6)]
    heard = {"r1": {"model": "talkers", "turns": [[0, 20_000, 0]]}}
    found = stats.session_statistics(session(lines, [1000, 1000, 1001], source="talkers", duration=40_000), heard=heard)
    assert [row["kind"] for row in found["rows"]] == ["person", "unattributed"]
    nobody = found["rows"][1]
    assert (nobody["name"], nobody["voices"], nobody["shownAs"], nobody["speechMs"], nobody["words"], nobody["turns"], nobody["longestTurnMs"]) == (None, [1001], ["Speaker 2"], 5_800, 6, None, None)
    assert round(found["rows"][0]["share"] + nobody["share"], 4) == 1 and round(found["rows"][0]["wordShare"] + nobody["wordShare"], 4) == 1
    assert found["totals"]["speechMs"] == 25_800 and found["totals"]["spokenMs"] == 25_800 and found["totals"]["words"] == 26
    # Once somebody says who that is, it is a person like any other.
    named = stats.session_statistics(session(lines, [1000, 1000, 1001], names={1001: GRACE}, source="talkers", duration=40_000), heard=heard)
    assert [(row["kind"], row["name"], row["speechMs"], row["words"], row["turns"]) for row in named["rows"]] == [("person", "Speaker 1", 20_000, 20, 1), ("person", GRACE, 5_800, 6, 1)]
    # The same where the screen told the speakers apart: words said while no tile was marked.
    tiles = [{"name": ADA, "boxes": [[0, 0, 10, 10]], "seenMs": 40_000, "marked": [[0, 20_000, 0]]}]
    by_screen = stats.session_statistics(session(lines, [1000, 1000, 1001], names={1000: ADA}, source="screen", duration=40_000), screens={"r1": {"tiles": tiles, "measured": None}})
    assert [(row["kind"], row["name"], row["words"]) for row in by_screen["rows"]] == [("person", ADA, 20), ("unattributed", None, 6)]
    assert by_screen["rows"][0]["markedMs"] == 20_000 and by_screen["onScreen"] is True
    # A voice the model heard that has no line of the transcript (it only ever spoke under somebody
    # else's words) is speech all the same, and nobody's.
    under = {"r1": {"model": "talkers", "turns": [[0, 20_000, 0], [5_000, 7_000, 1]]}}
    found = stats.session_statistics(session(lines[:2], [1000, 1000], source="talkers", duration=20_000), heard=under)
    assert [(row["kind"], row["speechMs"], row["words"]) for row in found["rows"]] == [("person", 20_000, 20), ("unattributed", 2_000, 0)]
    assert found["totals"]["overlapMs"] == 2_000 and found["totals"]["spokenMs"] == 22_000 and found["rows"][1]["voices"] == []


def test_voices_with_one_name_are_one_person():
    lines = [line(0, 10), line(10_000, 10), line(20_000, 10)]
    heard = {"r1": {"model": "talkers", "turns": [[0, 10_500, 0], [10_000, 20_000, 1], [20_000, 30_000, 2]]}}
    found = stats.session_statistics(session(lines, [1000, 1001, 1002], names={1000: ADA, 1001: "ada  lovelace", 1002: GRACE}, source="talkers", duration=30_000), heard=heard)
    ada = rows(found)[ADA]
    # One person heard as two voices: a moment both "spoke" is one moment of hers, and her two lines are one turn.
    assert (ada["voices"], ada["speechMs"], ada["words"], ada["turns"], ada["longestTurnMs"]) == ([1000, 1001], 20_000, 20, 1, 19_800)
    assert found["totals"]["overlapMs"] == 0 and [row["name"] for row in found["rows"]] == [ADA, GRACE]


def test_a_room_is_a_row_with_its_people_under_it():
    lines = [line(0, 10), line(10_000, 10), line(20_000, 10), line(30_000, 5)]
    tiles = [{"name": ADA, "boxes": [[0, 0, 10, 10]], "seenMs": 40_000, "marked": [[0, 20_000, 0]]}, {"name": GRACE, "boxes": [[20, 0, 30, 10]], "seenMs": 40_000, "marked": [[20_000, 36_000, 0]]}]
    screens = {"r1": {"tiles": tiles, "measured": None}}
    found = stats.session_statistics(session(lines, [1000, 1001, 1002, 1002], names={1001: "Barbara Liskov", 1002: GRACE}, rooms={1000: ADA, 1001: ADA}), screens=screens)
    room, grace = found["rows"]
    assert (room["kind"], room["name"], room["voices"], [p["name"] for p in room["people"]]) == ("room", ADA, [1000, 1001], ["Barbara Liskov", "Speaker 1"])
    # The room is the sum of its people; the time its tile was marked is the room's, not theirs.
    assert (room["speechMs"], room["words"], room["turns"], room["longestTurnMs"], room["wordsPerMinute"], room["markedMs"]) == (19_600, 20, 2, 9_800, 61.2, 20_000)
    assert [(p["speechMs"], p["words"], p["markedMs"], p["room"]) for p in room["people"]] == [(9_800, 10, None, ADA)] * 2
    assert round(room["share"], 4) == round(sum(p["share"] for p in room["people"]), 4) and (grace["name"], grace["markedMs"]) == (GRACE, 16_000)
    # Once its voices are said to be one person, there is no room to list: she has the tile's time herself.
    one = stats.session_statistics(session(lines, [1000, 1001, 1002, 1002], names={1000: ADA, 1001: ADA, 1002: GRACE}, rooms={1000: ADA, 1001: ADA}), screens=screens)
    assert [(row["kind"], row["name"], row["markedMs"]) for row in one["rows"]] == [("person", ADA, 20_000), ("person", GRACE, 16_000)]


def test_whom_the_screen_marked_and_the_recording_did_not_hear_has_a_row():
    lines = [line(0, 10), line(10_000, 10)]
    measured = {"tiles": [{"name": ADA, "markedMs": 20_000, "silentMs": 400}, {"name": ALAN, "markedMs": 31_000, "silentMs": 30_000, "silent": []},
                          {"name": GRACE, "markedMs": 4_000, "silentMs": 4_000}, {"name": BOT, "markedMs": 0, "silentMs": 0}],
                "voices": {"1000": {"speechMs": 19_600, "aloneMs": 17_600, "markedMs": 17_600, "names": [{"name": ADA, "ms": 17_600}], "together": {}}}}
    screens = {"r1": {"tiles": [], "measured": measured}}
    found = stats.session_statistics(session(lines, [1000, 1000]), screens=screens)
    # Alan's tile was marked for half a minute of silence; Grace's for a moment, the notetaker's never.
    assert [(row["kind"], row["name"]) for row in found["rows"]] == [("person", "Speaker 1"), ("missed", ALAN)]
    alan = found["rows"][1]
    assert (alan["speechMs"], alan["share"], alan["words"], alan["wordsPerMinute"], alan["turns"], alan["markedMs"], alan["silentMs"]) == (0, 0.0, 0, None, None, 31_000, 30_000)
    # A voice without a name has the time of the tile the screen's evidence puts it at.
    assert found["rows"][0]["markedMs"] == 20_000 and found["onScreen"] is True
    # Somebody heard for a moment, and named, has their tile's time on their own row: no second row for them.
    lines.append(line(60_000, 3))
    heard_a_little = stats.session_statistics(session(lines, [1000, 1000, 1001], names={1001: ALAN}), screens=screens)
    assert [(row["kind"], row["name"], row["markedMs"]) for row in heard_a_little["rows"]] == [("person", "Speaker 1", 20_000), ("person", ALAN, 31_000)]


def test_turns_that_follow_the_audio_are_the_time():
    # The phone's own "who said what": turns that follow the audio, not the lines.
    lines = [{"s": 0, "e": 9_000, "t": "one two three four"}, {"s": 9_000, "e": 15_000, "t": "five six"}, {"s": 40_000, "e": 44_000, "t": "seven eight nine"}]
    phone = {"id": "s1", "title": "Bio 101", "createdAt": 0, "notes": [], "voices": [{"id": 0, "name": ADA}, {"id": 1}],
             "recordings": [{"id": "r1", "file": "recording-1.m4a", "durationMs": 50_000, "transcript": lines, "speakers": [[0, 8_000, 0], [8_500, 14_000, 1], [14_000, 16_000, 1], [20_000, 21_000, 0]]}]}
    found = stats.session_statistics(phone)
    ada, other, nobody = found["rows"]
    # Each line goes to whoever speaks for most of it; the time is the turns'. The line no turn covers is nobody's.
    assert (ada["name"], ada["speechMs"], ada["words"], ada["turns"], ada["longestTurnMs"]) == (ADA, 9_000, 4, 2, 8_000)
    assert (other["name"], other["speechMs"], other["words"], other["turns"], other["longestTurnMs"]) == ("Speaker 2", 7_500, 2, 1, 7_500)
    assert (nobody["kind"], nobody["speechMs"], nobody["words"], nobody["voices"], nobody["shownAs"]) == ("unattributed", 4_000, 3, [], [])
    assert found["totals"] == {"lengthMs": 50_000, "speechMs": 20_500, "silenceMs": 29_500, "overlapMs": 0, "spokenMs": 20_500, "words": 9}


def test_a_session_without_speakers_has_totals_and_no_rows():
    plain = {"id": "s1", "title": "Lecture", "createdAt": 0, "notes": [], "recordings": [
        {"id": "r1", "file": "recording-1.m4a", "durationMs": 30_000, "transcript": [line(0, 10), line(12_000, 5)]}, {"id": "r2", "file": "recording-2.m4a", "durationMs": 10_000}]}
    found = stats.session_statistics(plain)
    assert found == {"rows": [], "totals": {"lengthMs": 40_000, "speechMs": 14_600, "silenceMs": 25_400, "overlapMs": 0, "spokenMs": 14_600, "words": 15}, "onScreen": False}
    assert stats.session_statistics({"id": "s1"}) == {"rows": [], "totals": {"lengthMs": 0, "speechMs": 0, "silenceMs": 0, "overlapMs": 0, "spokenMs": 0, "words": 0}, "onScreen": False}
    assert fmt.statistics_markdown(found) == [] and fmt.statistics_text(found) == [] and fmt.statistics_markdown(None) == []


def test_recordings_add_up_and_a_recording_nobody_is_told_apart_in_is_nobodys():
    first = session([line(0, 10), line(10_000, 10)], [1000, 1001], names={1000: ADA}, duration=30_000)
    first["recordings"].append({"id": "r2", "file": "recording-2.m4a", "durationMs": 20_000, "transcript": [line(0, 5), line(8_000, 5)], "speakers": [[0, 4_800, 1000], [8_000, 12_800, 1000]]})
    first["recordings"].append({"id": "r3", "file": "recording-3.m4a", "durationMs": 10_000, "transcript": [line(0, 4)]})
    found = stats.session_statistics(first, durations={"r1": 31_000})
    ada = rows(found)[ADA]
    # Her turn in the first recording and her two lines in the second (one turn: nobody spoke between them).
    assert (ada["speechMs"], ada["words"], ada["turns"], ada["longestTurnMs"]) == (9_800 + 9_600, 20, 2, 9_800)
    assert (rows(found)["unattributed"]["speechMs"], rows(found)["unattributed"]["words"]) == (3_800, 4)
    assert found["totals"] == {"lengthMs": 61_000, "speechMs": 19_600 + 9_600 + 3_800, "silenceMs": 61_000 - 33_000, "overlapMs": 0, "spokenMs": 33_000, "words": 34}


def test_what_a_damaged_sidecar_says_is_left_out_of_the_figures():
    lines = [line(0, 10), line(10_000, 10)]
    s = session(lines, [1000, 1001], source="talkers")
    good = stats.session_statistics(s)
    for heard, screens in (({"r1": {"model": "talkers", "turns": "all of them"}}, None), ({"r1": {"model": "talkers", "turns": [[0, "soon", 0]]}}, None), ({"r1": "x"}, {"r1": "y"}),
                           (None, {"r1": {"tiles": [{"name": ADA}, "z"], "measured": {"tiles": "none", "voices": []}}})):
        found = stats.session_statistics(s, heard=heard, screens=screens)
        assert found["rows"] == good["rows"] and found["totals"] == good["totals"]
    by_screen = dict(s, recordings=[dict(s["recordings"][0], speakersFrom="screen")])
    assert stats.session_statistics(by_screen, screens={"r1": {"tiles": [{"name": ADA}], "measured": None}})["rows"] == good["rows"]


def test_the_figures_as_a_table():
    lines = [line(0, 10), line(10_000, 10), line(20_000, 10), line(30_000, 5), line(50_000, 6)]
    measured = {"tiles": [{"name": ADA, "markedMs": 20_000, "silentMs": 0}, {"name": "A|B", "markedMs": 75_000, "silentMs": 70_000}, {"name": None, "markedMs": 30_000, "silentMs": 30_000}]}
    heard = {"r1": {"model": "talkers", "turns": [[0, 10_000, 0], [8_000, 20_000, 1], [20_000, 36_000, 2]]}}
    s = session(lines, [1000, 1001, 1002, 1002, 1003], names={1001: "Barbara Liskov", 1002: GRACE}, rooms={1000: ADA, 1001: ADA}, source="talkers", duration=3_725_000)
    found = stats.session_statistics(s, heard=heard, screens={"r1": {"tiles": [], "measured": measured}})
    assert fmt.statistics_markdown(found) == [
        "| Speaker | Speaking | Share | Words | Share | Words a minute | Turns | Longest turn | On screen |",
        "|:--|--:|--:|--:|--:|--:|--:|--:|--:|",
        "| Ada Lovelace's tile (a room) | 00:22 | 50% | 20 | 49% | 55 | 2 | 00:10 | 00:20 |",
        "| ↳ Barbara Liskov | 00:12 | 27% | 10 | 24% | 50 | 1 | 00:10 | – |",
        "| ↳ Speaker 1 | 00:10 | 23% | 10 | 24% | 60 | 1 | 00:10 | – |",
        "| Grace Hopper | 00:16 | 37% | 15 | 37% | 56 | 1 | 00:15 | – |",
        "| A\\|B (not in the recording) | – | – | – | – | – | – | – | 01:15 |",
        "| A participant whose name could not be read (not in the recording) | – | – | – | – | – | – | – | 00:30 |",
        "| Not attributed (Speaker 4 in the transcript) | 00:06 | 13% | 6 | 15% | 62 | – | – | – |",
        "",
        "_Length 1:02:05 · speech 00:42 · silence 1:01:23 · more than one person speaking 00:02_",
        "_Where people speak at once the time counts for each of them, so the shares are of all the speaking._",
        "",
    ]
    assert fmt.statistics_text(found) == [
        "Speaker                                                            Speaking  Share  Words  Share  Words a minute  Turns  Longest turn  On screen",
        "Ada Lovelace's tile (a room)                                          00:22    50%     20    49%              55      2         00:10      00:20",
        "↳ Barbara Liskov                                                      00:12    27%     10    24%              50      1         00:10          –",
        "↳ Speaker 1                                                           00:10    23%     10    24%              60      1         00:10          –",
        "Grace Hopper                                                          00:16    37%     15    37%              56      1         00:15          –",
        "A|B (not in the recording)                                                –      –      –      –               –      –             –      01:15",
        "A participant whose name could not be read (not in the recording)         –      –      –      –               –      –             –      00:30",
        "Not attributed (Speaker 4 in the transcript)                          00:06    13%      6    15%              62      –             –          –",
        "",
        "Length 1:02:05 · speech 00:42 · silence 1:01:23 · more than one person speaking 00:02",
        "Where people speak at once the time counts for each of them, so the shares are of all the speaking.",
    ]
    # Without a screen there is no column for it, and without overlap no word about it.
    quiet = stats.session_statistics(session(lines[:2], [1000, 1001], names={1000: ADA}, duration=20_000))
    assert fmt.statistics_markdown(quiet) == [
        "| Speaker | Speaking | Share | Words | Share | Words a minute | Turns | Longest turn |", "|:--|--:|--:|--:|--:|--:|--:|--:|",
        "| Ada Lovelace | 00:10 | 50% | 10 | 50% | 61 | 1 | 00:10 |", "| Speaker 2 | 00:10 | 50% | 10 | 50% | 61 | 1 | 00:10 |", "",
        "_Length 00:20 · speech 00:20 · silence 00:00 · more than one person speaking 00:00_", ""]
    # The table is at the top of the Markdown and of the plain text.
    md = fmt.session_markdown(s, statistics=found).split("\n")
    assert md[0] == "# Weekly sync" and md[2] == "" and md[3:16] == fmt.statistics_markdown(found) and md[16] == "" and md[17].startswith("Audio: ")
    txt = fmt.session_text(s, statistics=found).split("\n")
    assert txt[0] == "Weekly sync" and txt[2:5] == ["", "SPEAKERS", ""] and txt[5:16] == fmt.statistics_text(found) and txt[16:19] == ["", "TRANSCRIPT", ""]
    assert "Speaking" not in fmt.session_markdown(s) and "SPEAKERS" not in fmt.session_text(s)


# ---------------------------------------------------------------------------------------------
# A drawn meeting, through the app


@pytest.fixture
def meeting_room(tmp_path):
    """A recorded call of 140 s. Two people share Ada's tile, marked to 44 s: one speaks from 0
    to 24 s, the other from 20 to 44 s, over the first for four seconds. Grace speaks from 50
    to 90 s. From 94 to 100 s there are words while the model that tells voices apart hears
    nobody. Alan's tile is marked from 104 to 134 s with nothing to hear; the notetaker's never."""
    env = studio(tmp_path, heard=[(0, 24_000, 0), (20_000, 44_000, 1), (50_000, 90_000, 2)], spoken=[(0, 44_000), (50_000, 90_000), (94_000, 100_000)])
    sound = np.concatenate([tone(24, 300, 16_000), tone(20, 600, 16_000), np.zeros(6 * 16_000, np.float32), tone(40, 900, 16_000), np.zeros(4 * 16_000, np.float32),
                            tone(6, 1200, 16_000), np.zeros(40 * 16_000, np.float32)])
    env.video = meeting(tmp_path, [(44, ADA), (6, None), (40, GRACE), (14, None), (30, ALAN), (6, None)], sound)
    yield env
    env.close()


def test_a_meeting_in_figures(meeting_room):
    sid, d = imported(meeting_room, meeting_room.video)
    assert d["voiceNames"] == {"1000": f"Speaker 1 ({ADA}'s tile)", "1001": f"Speaker 2 ({ADA}'s tile)", "1002": GRACE}  # no voice for the words nobody was heard saying
    found = d["statistics"]
    room, grace, alan, nobody = found["rows"]
    assert [(row["kind"], row["name"]) for row in found["rows"]] == [("room", ADA), ("person", GRACE), ("missed", ALAN), ("unattributed", None)]
    # The two at Ada's tile: each has the four seconds they both spoke, and the words went to the one speaking first.
    assert [(p["name"], p["voices"], p["speechMs"], p["words"], p["wordsPerMinute"], p["turns"], p["longestTurnMs"], p["markedMs"], p["named"]) for p in room["people"]] == [
        ("Speaker 1", [1000], 24_000, 24, 60.0, 1, 23_800, None, False), ("Speaker 2", [1001], 24_000, 20, 50.0, 1, 19_800, None, False)]
    assert (room["voices"], room["speechMs"], room["words"], room["wordsPerMinute"], room["turns"], room["longestTurnMs"], room["markedMs"]) == ([1000, 1001], 48_000, 44, 55.0, 2, 23_800, 44_000)
    assert (grace["voices"], grace["speechMs"], grace["words"], grace["wordsPerMinute"], grace["turns"], grace["longestTurnMs"], grace["markedMs"], grace["named"]) == (
        [1002], 40_000, 40, 60.0, 1, 39_800, 40_000, True)
    assert (alan["voices"], alan["speechMs"], alan["words"], alan["markedMs"], alan["silentMs"]) == ([], 0, 0, 30_000, 30_000)
    assert (nobody["voices"], nobody["shownAs"], nobody["speechMs"], nobody["words"]) == ([], [], 5_800, 6)
    # The shares come to a whole, of the speaking and of the words.
    assert [row["share"] for row in found["rows"]] == [round(48_000 / 93_800, 4), round(40_000 / 93_800, 4), 0.0, round(5_800 / 93_800, 4)]
    assert [row["wordShare"] for row in found["rows"]] == [round(44 / 90, 4), round(40 / 90, 4), 0.0, round(6 / 90, 4)]
    assert abs(sum(row["share"] for row in found["rows"]) - 1) < 0.001 and [p["share"] for p in room["people"]] == [round(24_000 / 93_800, 4)] * 2
    length = d["summary"]["durationMs"]
    assert abs(length - 140_000) < 500
    assert found["totals"] == {"lengthMs": length, "speechMs": 89_800, "silenceMs": length - 89_800, "overlapMs": 4_000, "spokenMs": 93_800, "words": 90}
    assert found["onScreen"] is True

    # The exports begin with the table, and so does the notes.md kept beside the session, which is
    # the Markdown export. The phone is told nothing of it: session.json has none of it.
    md = meeting_room.ui("GET", f"/sessions/{sid}/export.md").text.split("\n")
    assert md[3:12] == [
        "| Speaker | Speaking | Share | Words | Share | Words a minute | Turns | Longest turn | On screen |",
        "|:--|--:|--:|--:|--:|--:|--:|--:|--:|",
        f"| {ADA}'s tile (a room) | 00:48 | 51% | 44 | 49% | 55 | 2 | 00:24 | 00:44 |",
        "| ↳ Speaker 1 | 00:24 | 26% | 24 | 27% | 60 | 1 | 00:24 | – |",
        "| ↳ Speaker 2 | 00:24 | 26% | 20 | 22% | 50 | 1 | 00:20 | – |",
        f"| {GRACE} | 00:40 | 43% | 40 | 44% | 60 | 1 | 00:40 | 00:40 |",
        f"| {ALAN} (not in the recording) | – | – | – | – | – | – | – | 00:30 |",
        "| Not attributed | 00:06 | 6% | 6 | 7% | 62 | – | – | – |",
        ""]
    assert md[12] == "_Length 02:20 · speech 01:30 · silence 00:50 · more than one person speaking 00:04_" and md[13].startswith("_Where people speak at once")
    assert any(row.startswith(f"- [00:00] **Speaker 1 ({ADA}'s tile):** w0 w1") for row in md) and "## Transcript" in md
    txt = meeting_room.ui("GET", f"/sessions/{sid}/export.txt").text.split("\n")
    assert txt[2:5] == ["", "SPEAKERS", ""] and txt[5].split() == "Speaker Speaking Share Words Share Words a minute Turns Longest turn On screen".split()
    assert txt[6].split() == f"{ADA}'s tile (a room) 00:48 51% 44 49% 55 2 00:24 00:44".split() and txt[11].startswith("Not attributed ") and "Speaker" not in txt[11]
    assert txt[13] == "Length 02:20 · speech 01:30 · silence 00:50 · more than one person speaking 00:04"
    phone = meeting_room.client.get(f"/api/v1/sessions/{sid}", headers=meeting_room.auth).json()
    assert "statistics" not in phone and "statistics" not in phone["session"]
    entry = meeting_room.app.library.get(sid)
    assert (entry.folder / "notes.md").read_text().split("\n") == md and "statistics" not in (entry.folder / "session.json").read_text()

    # A list of sessions says who was in it, and that a name waits for an answer (the room's question).
    listed = next(x for x in meeting_room.ui("GET", "/sessions").json()["sessions"] if x["id"] == sid)
    assert listed["people"] == {"names": [GRACE], "count": 3, "toConfirm": 1} and d["summary"]["people"] == listed["people"]

    # Say which of the two is Ada, then that the other voice is her as well: one person, heard
    # as two voices. A moment "both" spoke is one moment of hers, and the room is no room.
    meeting_room.ui("POST", f"/sessions/{sid}/voices/1001/suggestion", json={"name": ADA, "accept": True})
    d = meeting_room.ui("POST", f"/sessions/{sid}/voices/1000/suggestion", json={"name": ADA, "accept": True}).json()
    ada, grace = d["statistics"]["rows"][:2]
    assert (ada["kind"], ada["name"], ada["voices"], ada["speechMs"], ada["words"], ada["turns"], ada["longestTurnMs"], ada["markedMs"]) == ("person", ADA, [1000, 1001], 44_000, 44, 1, 43_800, 44_000)
    assert d["statistics"]["totals"]["overlapMs"] == 0 and d["statistics"]["totals"]["spokenMs"] == 89_800 and [row["kind"] for row in d["statistics"]["rows"]] == ["person", "person", "missed", "unattributed"]
    # The words nobody was heard saying are no voice, so there is nobody there to name.
    assert meeting_room.ui("PUT", f"/sessions/{sid}/voices/1003", json={"name": "Barbara Liskov"}).status_code == 404
    assert d["summary"]["people"] == {"names": [ADA, GRACE], "count": 2, "toConfirm": 0}


def test_a_session_whose_speakers_are_not_told_apart_has_no_table(env):
    env.sync_with_audio()
    env.ui("POST", "/sessions/a1b2c3d4e5f6/transcribe", json={"model": "fake-best", "recordingIds": None})
    env.wait_jobs()
    d = env.ui("GET", "/sessions/a1b2c3d4e5f6").json()
    assert d["statistics"]["rows"] == [] and d["statistics"]["totals"]["lengthMs"] == d["summary"]["durationMs"] and d["statistics"]["totals"]["words"] == 8
    assert d["summary"]["people"] == {"names": [], "count": 0, "toConfirm": 0}
    md = env.ui("GET", "/sessions/a1b2c3d4e5f6/export.md").text
    assert "Speaking" not in md and md.split("\n")[2:4] == ["", "- [00:01] Key point about mitochondria"]
    assert "SPEAKERS" not in env.ui("GET", "/sessions/a1b2c3d4e5f6/export.txt").text


def test_a_session_is_saved_and_shown_when_its_figures_cannot_be_worked_out(env, monkeypatch):
    real = stats.session_statistics

    def broken(session, **more):
        if session:
            raise RuntimeError("a mistake in the arithmetic")
        return real(session, **more)

    monkeypatch.setattr(stats, "session_statistics", broken)
    env.sync_with_audio()
    env.ui("POST", "/sessions/a1b2c3d4e5f6/transcribe", json={"model": "fake-best", "recordingIds": None})
    env.wait_jobs()
    # The figures are an extra: the transcript is stored, the page gets the session, the exports are made.
    d = env.ui("GET", "/sessions/a1b2c3d4e5f6").json()
    assert [seg["t"] for seg in d["session"]["recordings"][0]["transcript"]] == ["First half by fake-best.", "Second half by fake-best."]
    assert d["statistics"] == {"rows": [], "totals": {"lengthMs": 0, "speechMs": 0, "silenceMs": 0, "overlapMs": 0, "spokenMs": 0, "words": 0}, "onScreen": False}
    assert "First half by fake-best." in env.ui("GET", "/sessions/a1b2c3d4e5f6/export.md").text
