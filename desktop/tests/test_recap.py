"""A session's recap: what the summary model is asked, the checks on what it answers (a quote
that isn't in the transcript, an owner who didn't say it, a time that doesn't exist), a long
meeting read in parts, the recap as the phone's summary and in the exports, an action item
marked as done, the web UI's API, and the job's place after transcription. The meetings are invented and a stand-in answers for
the model."""

from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timedelta

import pytest

from audiocool_desktop import audio, recap
from audiocool_desktop import summaries as sm
from audiocool_desktop.engines.base import Result
from audiocool_desktop.engines.fake import FakeEngine
from audiocool_desktop.jobs import RECAP
from audiocool_desktop.summaries import CutShort, Summaries
from conftest import PEOPLE, T0, Env, aac_bytes, phone_session, wait_for
from test_summaries import fake_launcher, make_ready, requests

ADA, GRACE, ALAN = PEOPLE[:3]
#: The day of the tests' recordings, here.
DAY = datetime.fromtimestamp(T0 / 1000).date()

#: An invented meeting: when each line starts (ms), who says it, and what.
MEETING = [
    (0, ADA, "Welcome everyone. Today we need to settle the launch date and the budget for the spring release."),
    (9_000, GRACE, "The printer needs the files two weeks ahead, so I would say we launch on the fourteenth."),
    (17_000, ADA, "Fine, the fourteenth it is. Grace, can you send Alan the budget by Friday?"),
    (24_000, GRACE, "Sure, I'll send the budget tomorrow morning."),
    (29_000, ALAN, "I will draft the announcement by the end of next week, and Edsger and I will test the installer."),
    (38_000, ADA, "Should we invite the press? I don't know yet."),
    (43_000, ALAN, "We need a bigger room for the launch, too."),
]

#: What the stand-in says of it as a whole: the last subject is at a time the meeting doesn't have.
OUTLINE = {
    "topics": [{"time": "00:00", "topic": "The launch date"}, {"time": "00:17", "topic": "The budget"}, {"time": "00:38", "topic": "The press and the room"},
               {"time": "59:00", "topic": "The party afterwards"}],
    "questions": [{"time": "00:38", "question": "Should the press be invited?"}],
    "summary": "The meeting settled the date of the spring release and who sends the budget. The press and the room were left open.",
    "title": "Planning the spring release",
}


def action(time, quote, task, owner="nobody", named="", due="", how="committed", confidence="high", kind="task"):
    return {"time": time, "quote": quote, "kind": kind, "task": task, "owner": owner, "named": named, "due": due, "how": how, "confidence": confidence}


#: And of its one stretch: four things to do, one of them twice and once more as a "decision",
#: and a question that is no task.
DETAIL = {
    "decisions": [{"time": "00:17", "decision": "The release is launched on the fourteenth."}, {"time": "00:24", "decision": "Grace will send Alan the budget tomorrow."}],
    "actions": [
        action("00:24", "I'll send the budget tomorrow morning", "Send Alan the budget", GRACE, due="tomorrow morning"),
        action("00:17", "Grace, can you send Alan the budget by Friday", "Send Alan the budget", ADA, due="by Friday", how="assigned"),
        action("00:29", "I will draft the announcement by the end of next week", "Draft the announcement", ALAN, due="by the end of next week"),
        action("00:29", "Edsger and I will test the installer", "Test the installer", ALAN, named="Edsger"),
        action("00:38", "Should we invite the press", "Invite the press", ADA, how="implied", confidence="low", kind="question"),
        action("00:43", "We need a bigger room for the launch", "Find a bigger room", ALAN, how="implied", kind="need"),
    ],
}


def meeting(lines=MEETING, names=True, created=T0, title="Recording") -> dict:
    """A session of one recording whose transcript is ``lines``, a turn for each line and a
    word every half second. The voices are numbered from 1000 in the order they first speak."""
    voices: dict[str, int] = {}
    transcript, turns = [], []
    for start, who, text in lines:
        count = len(text.split(" "))
        transcript.append({"s": start, "e": start + 500 * count, "t": text, "w": [500 * i for i in range(count)]})
        turns.append([start, start + 500 * count, voices.setdefault(who, 1000 + len(voices))])
    rec = {"id": "r1", "file": "recording-1.m4a", "createdAt": created, "durationMs": lines[-1][0] + 10_000, "transcript": transcript, "speakers": turns}
    return {"version": 1, "id": "a1b2c3d4e5f6", "title": title, "createdAt": created, "updatedAt": created, "recordings": [rec], "notes": [],
            "voices": [{"id": voice, **({"name": who} if names else {})} for who, voice in voices.items()]}


class Model:
    """Stands in for the summary model: answers the whole with ``outlines``, each stretch with
    ``details`` and the title of a meeting read in parts with ``whole``, in the order asked.
    Each may be a function of the prompt. It keeps what it was asked."""

    def __init__(self, outlines=(OUTLINE,), details=(DETAIL,), whole=None):
        self.outlines, self.details, self.whole = list(outlines), list(details), whole
        self.asked: list[tuple[str, int, dict]] = []

    def __call__(self, prompt: str, max_tokens: int, schema: dict):
        self.asked.append((prompt, max_tokens, schema))
        kind = "outline" if "topics" in schema["properties"] else "detail" if "actions" in schema["properties"] else "whole"
        said = self.whole if kind == "whole" else (self.outlines if kind == "outline" else self.details).pop(0)
        if isinstance(said, Exception):
            raise said
        return said(prompt) if callable(said) else said

    def kinds(self) -> list[str]:
        return ["outline" if "topics" in s["properties"] else "detail" if "actions" in s["properties"] else "whole" for _, _, s in self.asked]


# ---------------------------------------------------------------------------------------------
# What is asked, and what comes of the answers


def test_a_small_meeting_gets_its_recap_and_every_item_is_held_to_the_transcript():
    model = Model()
    found = recap.make(meeting(), model)
    assert (found["title"], found["text"], found["parts"], found["stretches"]) == ("Planning the spring release", OUTLINE["summary"], 1, 1)
    # The subjects in order, each at the line its time is. The time the meeting doesn't have is not kept.
    assert found["topics"] == [{"text": "The launch date", "rec": "r1", "ms": 0}, {"text": "The budget", "rec": "r1", "ms": 17_000},
                               {"text": "The press and the room", "rec": "r1", "ms": 38_000}, {"text": "The party afterwards", "rec": None, "ms": None}]
    # (What was "decided" where somebody took a task on is that task, and is listed as it alone.)
    assert found["decisions"] == [{"text": "The release is launched on the fourteenth.", "rec": "r1", "ms": 17_000}]
    assert found["questions"] == [{"text": "Should the press be invited?", "rec": "r1", "ms": 38_000}]
    send, draft, test, room = found["actions"]
    # Each is where its quote is said, in the transcript's own words, and its owner is the voice that says it.
    assert send == {"id": send["id"], "task": "Send Alan the budget", "owners": [{"voice": 1001}], "due": {"said": "tomorrow morning", "date": str(DAY + timedelta(days=1))},
                    "rec": "r1", "ms": 24_500, "quote": "I'll send the budget tomorrow morning.", "how": "committed", "confidence": "high", "status": "checked", "note": None}
    # (Asked by Ada and taken on by Grace: listed once, by the words of the one who is to do it.)
    assert [item["task"] for item in found["actions"]] == ["Send Alan the budget", "Draft the announcement", "Test the installer", "Find a bigger room"]
    monday = DAY - timedelta(days=DAY.weekday())
    assert (draft["owners"], draft["ms"], draft["quote"], draft["due"]) == ([{"voice": 1002}], 29_000, "I will draft the announcement by the end of next week",
                                                                          {"said": "by the end of next week", "date": str(monday + timedelta(days=11))})
    # Somebody named with the speaker is an owner too, by the name that was said.
    assert (test["owners"], test["ms"], test["due"], test["how"]) == ([{"voice": 1002}, {"name": "Edsger"}], 35_000, None, "committed")
    # What was only said to be needed is nobody's, and a question is no task at all.
    assert (room["owners"], room["how"], room["confidence"], room["status"], room["quote"]) == ([], "implied", "medium", "checked", "We need a bigger room for the launch")
    assert len({item["id"] for item in found["actions"]}) == 4 and all(re.fullmatch(r"a[0-9a-f]{8}", item["id"]) for item in found["actions"])
    # The model was asked twice: about the whole, then about its one stretch, told what the whole was about.
    (whole, whole_tokens, whole_schema), (stretch, stretch_tokens, stretch_schema) = model.asked
    assert model.kinds() == ["outline", "detail"] and (whole_tokens, stretch_tokens) == (recap.OUTLINE_REPLY, recap.DETAIL_REPLY)
    for prompt in (whole, stretch):
        assert f"recorded on {DAY:%A}, {DAY.day} {DAY:%B %Y}" in prompt
        assert "[00:24] Grace Hopper: Sure, I'll send the budget tomorrow morning." in prompt
    assert f"What the whole meeting was about: {OUTLINE['summary']}" in stretch and "from 00:00 to 00:47" in stretch
    # An owner can only be one of the speakers, or nobody, and a reply is of the shape asked for.
    asked = stretch_schema["properties"]["actions"]["items"]
    assert asked["properties"]["owner"]["enum"] == [ADA, GRACE, ALAN, "nobody"] and f"{ADA}, {GRACE}, {ALAN}" in stretch
    assert list(asked["properties"]) == ["time", "quote", "kind", "task", "owner", "named", "due", "how", "confidence"] == asked["required"]
    assert list(whole_schema["properties"]) == ["topics", "questions", "summary", "title"] and whole_schema["additionalProperties"] is False


def checked(raw: dict, session: dict | None = None) -> dict:
    tr = recap.Transcript(session or meeting())
    return recap.check_action(tr, raw, 0, len(tr.lines) - 1)


def test_a_quote_that_is_not_in_the_transcript_leaves_an_item_possible_and_without_an_owner():
    item = checked(action("00:29", "I will book the venue on Monday", "Book the venue", ALAN, due="on Monday"))
    assert (item["status"], item["owners"], item["confidence"], item["due"]) == ("possible", [], "low", None)
    assert item["note"] == "The words quoted for this aren't in the transcript at that time." and (item["rec"], item["ms"]) == ("r1", 29_000)
    # Nor is a quote that is said, but more than two minutes from the time given for it.
    late = meeting(MEETING + [(400_000, GRACE, "Before we go, I'll also send the minutes to everyone tonight.")])
    assert checked(action("00:24", "I'll also send the minutes to everyone tonight", "Send the minutes", GRACE), late)["status"] == "possible"
    there = checked(action("06:40", "I'll also send the minutes to everyone tonight", "Send the minutes", GRACE, due="tonight"), late)
    assert (there["status"], there["owners"], there["ms"], there["due"]) == ("checked", [{"voice": 1001}], 401_500, {"said": "tonight", "date": str(DAY)})
    # Two words are no evidence of anything.
    assert checked(action("00:24", "Sure, I'll", "Send the budget", GRACE))["status"] == "possible"
    # A quote with a word dropped or changed is still found, and what is kept is what was said.
    loose = checked(action("00:29", "I will draft announcement by the end of the next week", "Draft the announcement", ALAN))
    assert (loose["status"], loose["quote"], loose["owners"]) == ("checked", "I will draft the announcement by the end of next week", [{"voice": 1002}])
    # The time may be a little off: the quote is looked for around it, and the item is where the quote is.
    assert checked(action("00:17", "I'll send the budget tomorrow morning", "Send the budget", GRACE))["ms"] == 24_500


def test_an_owner_who_did_not_say_the_words_and_is_not_named_in_them_is_not_the_owner():
    item = checked(action("00:43", "We need a bigger room for the launch", "Find a bigger room", ADA))
    assert (item["status"], item["owners"], item["confidence"]) == ("possible", [], "low")
    assert item["note"] == f"{ADA} doesn't say the words quoted and isn't named in them as the one to do it." and item["quote"] == "We need a bigger room for the launch"
    # Named in them, she is: somebody else gave her the task, whatever the model says of how.
    named = checked(action("00:17", "Grace, can you send Alan the budget by Friday", "Send Alan the budget", GRACE, due="by Friday"))
    assert (named["status"], named["owners"], named["how"]) == ("checked", [{"voice": 1001}], "assigned")
    assert named["due"] == {"said": "by Friday", "date": str(DAY + timedelta(days=(4 - DAY.weekday() - 1) % 7 + 1))}
    # Whoever asks for a thing to be done has not taken it on by asking.
    asker = checked(action("00:17", "Grace, can you send Alan the budget by Friday", "Send Alan the budget", ADA, how="assigned"))
    assert (asker["status"], asker["owners"], asker["note"]) == ("possible", [], f"{ADA} only asks in the words quoted, and doesn't take it on.")
    # A name the model gives must be in the quote, as somebody who does the thing: not somebody it is done to.
    assert checked(action("00:24", "I'll send the budget tomorrow morning", "Send the budget", GRACE, named="Edsger"))["owners"] == [{"voice": 1001}]
    talk = meeting(MEETING + [(50_000, GRACE, "I'll talk to Edsger about the room, and Alan and I will measure it.")])
    assert checked(action("00:50", "I'll talk to Edsger about the room", "Ask about the room", GRACE, named="Edsger"), talk)["owners"] == [{"voice": 1001}]
    # Somebody named who is one of the speakers is kept by voice, like the rest.
    assert checked(action("00:50", "Alan and I will measure it", "Measure the room", GRACE, named="Alan"), talk)["owners"] == [{"voice": 1001}, {"voice": 1002}]
    # A line nobody was heard saying has no owner to give.
    nobodys = meeting()
    nobodys["recordings"][0]["speakers"] = [turn for turn in nobodys["recordings"][0]["speakers"] if turn[0] != 24_000]
    assert checked(action("00:24", "I'll send the budget tomorrow morning", "Send the budget", GRACE), nobodys)["status"] == "possible"
    # What only follows from what was said is never sure.
    assert checked(action("00:43", "We need a bigger room for the launch", "Find a bigger room", ALAN, how="implied"))["confidence"] == "medium"


def test_a_time_that_does_not_exist_is_not_kept():
    tr = recap.Transcript(meeting())
    last = len(tr.lines) - 1
    # A time is the line being said then: one that starts in that second, or is still going.
    assert [recap.moment(tr, said, 0, last) for said in ("00:00", "00:17", "00:20", "00:47")] == [0, 2, 2, 6]
    assert [recap.moment(tr, said, 0, last) for said in ("00:48", "12:00", "1:00:00", "#2 00:17", "soon", "", None, 17)] == [None] * 8
    # Nor is one outside the part the model was shown.
    assert recap.moment(tr, "00:00", 2, last) is None and recap.moment(tr, "00:43", 0, 3) is None
    found = recap.make(meeting(), Model(
        outlines=[{**OUTLINE, "questions": [{"time": "07:30", "question": "Who pays for the room?"}]}],
        details=[{"decisions": [{"time": "00:99", "decision": "The room is paid for by the publisher."}, {"time": "00:17", "decision": "The release is launched on the fourteenth."}],
                  "actions": [action("12:00", "I'll send the budget tomorrow morning", "Send the budget", GRACE)]}]))
    assert found["questions"] == [{"text": "Who pays for the room?", "rec": None, "ms": None}]
    assert found["decisions"] == [{"text": "The release is launched on the fourteenth.", "rec": "r1", "ms": 17_000},
                                  {"text": "The room is paid for by the publisher.", "rec": None, "ms": None}]
    (item,) = found["actions"]
    assert (item["status"], item["owners"], item["rec"], item["ms"]) == ("possible", [], None, None)
    # In a session of several recordings a time says which: "#2 00:05".
    two = meeting()
    second = meeting([(5_000, ADA, "One more thing. I'll book the room for the launch on Monday.")])["recordings"][0]
    two["recordings"].append({**second, "id": "r2", "file": "recording-2.m4a"})
    tr = recap.Transcript(two)
    assert [tr.label(line) for line in tr.lines][-2:] == ["#1 00:43", "#2 00:05"]
    assert recap.moment(tr, "#2 00:05", 0, len(tr.lines) - 1) == 7 and recap.moment(tr, "00:05", 0, len(tr.lines) - 1) is None
    item = recap.check_action(tr, action("#2 00:05", "I'll book the room for the launch on Monday", "Book the room", ADA, due="on Monday"), 0, 7)
    assert (item["rec"], item["ms"], item["owners"], item["due"]["date"]) == ("r2", 6_500, [{"voice": 1000}], str(DAY + timedelta(days=(0 - DAY.weekday() - 1) % 7 + 1)))


def test_a_due_date_is_the_words_that_were_said_and_the_day_is_worked_out_here():
    # Words that are not in the transcript beside the quote are not a due date.
    assert checked(action("00:24", "I'll send the budget tomorrow morning", "Send the budget", GRACE, due="by Thursday"))["due"] is None
    # Words that are, and name no day, are kept as they were said.
    soon = meeting(MEETING + [(50_000, GRACE, "I'll order the cake as soon as the date is printed.")])
    assert checked(action("00:50", "I'll order the cake", "Order the cake", GRACE, due="as soon as the date is printed"), soon)["due"] == {"said": "as soon as the date is printed", "date": None}
    # A recording that doesn't say when it was made gives no day.
    undated = checked(action("00:24", "I'll send the budget tomorrow morning", "Send the budget", GRACE, due="tomorrow morning"), meeting(created=0))
    assert undated["due"] == {"said": "tomorrow morning", "date": None}
    monday = date(2026, 11, 23)
    days = {"by the end of the day tomorrow": "2026-11-24", "by Friday": "2026-11-27", "next Friday": "2026-12-04", "Monday": "2026-11-30",
            "the beginning of next week": "2026-11-30", "next week": "2026-12-04", "Tuesday next week": "2026-12-01", "by the end of the week": "2026-11-27",
            "in two weeks": "2026-12-07", "in a couple of days": "2026-11-25", "a week from now": "2026-11-30", "today": "2026-11-23", "tonight": "2026-11-23",
            "end of the month": "2026-11-30", "next month": "2026-12-31", "December 12": "2026-12-12", "the 12th of December": "2026-12-12",
            "by January 5th": "2027-01-05", "12/15": "2026-12-15", "the 1st": "2026-12-01", "the day after tomorrow": "2026-11-25", "by the end of the year": "2026-12-31"}
    assert {said: str(recap.due_date(said, monday)) for said in days} == days
    # Where the words name no day, or none that is sure, there is none.
    assert [recap.due_date(said, monday) for said in ("soon", "after this", "the first half of the year", "in a few weeks", "when it is ready", "")] == [None] * 6
    assert recap.due_date("Friday", date(2026, 11, 27)) == date(2026, 12, 4) and recap.due_date("this week", date(2026, 11, 28)) == date(2026, 11, 28)


def test_voices_without_names_are_owners_all_the_same_and_are_called_by_name_once_they_have_one():
    session = meeting(names=False)
    model = Model(outlines=[{**OUTLINE, "summary": "Speaker 2 will send the budget and Speaker 3 drafts the announcement."}],
                  details=[{"decisions": [], "actions": [action("00:24", "I'll send the budget tomorrow morning", "Send Speaker 3 the budget", "Speaker 2"),
                                                         action("00:17", "Grace, can you send Alan the budget by Friday", "Print the figures", "nobody", named="Grace", how="assigned")]}])
    found = recap.make(session, model)
    assert model.asked[1][2]["properties"]["actions"]["items"]["properties"]["owner"]["enum"] == ["Speaker 1", "Speaker 2", "Speaker 3", "nobody"]
    assert "[00:24] Speaker 2: Sure, I'll send the budget tomorrow morning." in model.asked[1][0]
    assert "What the whole meeting was about: Speaker 2 will send the budget and Speaker 3 drafts the announcement." in model.asked[1][0]
    by_name, by_voice = found["actions"]
    # One is the voice that says it; the other is somebody called Grace, whoever that is.
    assert (by_voice["owners"], by_name["owners"], by_name["status"]) == ([{"voice": 1001}], [{"name": "Grace"}], "checked")
    kept = recap.stored(found, session, (), 1.5)
    # The voices in what the model wrote are kept as voices, and called what they go by when it is shown.
    assert kept["text"] == "{{voice:1001}} will send the budget and {{voice:1002}} drafts the announcement." and kept["actions"][1]["task"] == "Send {{voice:1002}} the budget"
    seen = recap.shown(session, recap.clean(kept))
    assert seen["text"] == "Speaker 2 will send the budget and Speaker 3 drafts the announcement."
    assert [item["text"] for item in seen["actions"]] == ["Grace: print the figures", "Speaker 2: send Speaker 3 the budget"]
    # Named since, with no word from the model: the voice by its name, and "Grace" is now somebody here.
    session["voices"] = [{"id": 1000, "name": ADA}, {"id": 1001, "name": GRACE}, {"id": 1002, "name": ALAN}]
    seen = recap.shown(session, recap.clean(kept))
    assert seen["text"] == f"{GRACE} will send the budget and {ALAN} drafts the announcement."
    assert [(item["text"], item["owners"]) for item in seen["actions"]] == [(f"{GRACE}: print the figures", [{"voice": 1001, "name": GRACE}]),
                                                                            (f"{GRACE}: send {ALAN} the budget", [{"voice": 1001, "name": GRACE}])]
    # A voice is the person it was while the recording has the turns the recap was made from. With other turns, nobody is named.
    session["recordings"][0]["speakers"][3][2] = 1002
    assert [item["owners"] for item in recap.shown(session, recap.clean(kept))["actions"]] == [[{"voice": 1001, "name": GRACE}], []]
    assert recap.basis(session) != kept["basis"]


def test_a_transcript_that_does_not_say_who_speaks_is_read_too():
    session = meeting()
    del session["recordings"][0]["speakers"], session["voices"]
    model = Model(details=[{"decisions": [], "actions": [action("00:24", "I'll send the budget tomorrow morning", "Send the budget", "nobody"),
                                                         action("00:17", "Grace, can you send Alan the budget by Friday", "Print the figures", "nobody", named="Grace")]}])
    found = recap.make(session, model)
    assert model.asked[1][2]["properties"]["actions"]["items"]["properties"]["owner"]["enum"] == ["nobody"]
    # (Lines that follow on each other are one paragraph, up to half a minute, under the time of the first.)
    assert "[00:00] Welcome everyone." in model.asked[1][0] and "Sure, I'll send the budget tomorrow morning. I will draft" in model.asked[1][0]
    assert "[00:38] Should we invite the press?" in model.asked[1][0] and "It doesn't say who is speaking" in model.asked[0][0]
    assert [(item["status"], item["owners"]) for item in found["actions"]] == [("checked", [{"name": "Grace"}]), ("checked", [])]


# ---------------------------------------------------------------------------------------------
# A long meeting


def long_meeting(minutes: int = 60) -> dict:
    """An invented meeting of ``minutes``: a line every ten seconds by three people in turn. Every
    fifth says what its speaker will send; the rest is about figures that need nothing done."""
    lines = []
    for i in range(minutes * 6):
        said = (f"I will send report number {i} to the board before we meet again." if i % 5 == 0
                else f"Then we looked at the figures for region {i}, and nothing in them needs anybody to do anything at all.")
        lines.append((i * 10_000, PEOPLE[i % 3], said))
    return meeting(lines)


def shown_lines(prompt: str) -> list[tuple[str, str, str]]:
    """The paragraphs of the transcript in a prompt: their time, speaker and text."""
    return re.findall(r"^\[(\d\d:\d\d)\] ([^:]+): (.*)$", prompt.split("Transcript:\n", 1)[1], re.M)


def about_the_part(prompt: str) -> dict:
    lines = shown_lines(prompt)
    return {"topics": [{"time": lines[0][0], "topic": f"The figures from {lines[0][0]}"}], "questions": [{"time": lines[-1][0], "question": f"What about after {lines[-1][0]}?"}],
            "summary": f"From {lines[0][0]} to {lines[-1][0]} the figures were gone through."}


def about_the_stretch(prompt: str) -> dict:
    lines = shown_lines(prompt)
    promised = [(time, who, text) for time, who, text in lines if text.startswith("I will send report")]
    return {"decisions": [{"time": lines[-1][0], "decision": f"The figures up to {lines[-1][0]} stand as they are."}],
            "actions": [action(time, text.rstrip("."), f"Send report {text.split()[5]} to the board", who) for time, who, text in promised]}


def test_a_long_meeting_is_read_in_parts_and_each_thing_is_found_once():
    session = long_meeting(60)
    model = Model(outlines=[about_the_part] * 4, details=[about_the_stretch] * 5, whole={"summary": "An hour of figures, and the board gets its reports.", "title": "The regions' figures"})
    seen = []
    found = recap.make(session, model, context=8192, progress=lambda fraction, phase=None: seen.append((round(fraction, 2), phase)))
    # With 8,192 tokens of context an hour is read as a whole in four parts, then summed up, then stretch by stretch.
    assert (found["parts"], found["stretches"]) == (4, 5) and model.kinds() == ["outline"] * 4 + ["whole"] + ["detail"] * 5
    assert (found["title"], found["text"]) == ("The regions' figures", "An hour of figures, and the board gets its reports.")
    # (Each reply asked for is a step, a fifth done when it is asked for.)
    assert seen[0] == (0.02, "Reading the meeting, part 1 of 4") and seen[4] == (0.42, "Summing up the meeting")
    assert seen[5][1] == "Looking for decisions and action items, 1 of 5" and seen[-1] == (1.0, None) and [f for f, _ in seen] == sorted(f for f, _ in seen)
    # Each part and each stretch fits the context, and between them they show every line.
    for kind, parts in (("outline", model.asked[:4]), ("detail", model.asked[5:])):
        assert all(len(prompt) / recap.CHARS_PER_TOKEN + tokens <= 8192 for prompt, tokens, _ in parts)
        times = [[time for time, _, _ in shown_lines(prompt)] for prompt, _, _ in parts]
        assert {time for part in times for time in part} == {f"{i // 6:02d}:{i % 6}0" for i in range(360)}
        # A part starts with the last minute of the part before it, and says where it is and what came before.
        for before, after in zip(times, times[1:]):
            assert after[0] in before and after[5] == before[-1]
        assert all(f"from {part[0]} to " in prompt for part, (prompt, _, _) in zip(times, parts))
    assert "part 2 of the transcript" in model.asked[1][0] and "- From 00:00 to" in model.asked[1][0] and "What the meeting was about before" not in model.asked[0][0]
    assert all("What the whole meeting was about: An hour of figures, and the board gets its reports." in prompt for prompt, _, _ in model.asked[5:])
    assert "Part 3 (" in model.asked[4][0] and model.asked[4][1] == recap.WHOLE_REPLY
    # Every promise is there once, in order, with the voice that made it: those of the shared minutes too.
    assert [item["task"] for item in found["actions"]] == [f"Send report {i} to the board" for i in range(0, 360, 5)]
    assert all((item["status"], item["ms"], item["owners"]) == ("checked", i * 10_000, [{"voice": 1000 + i % 3}]) for i, item in zip(range(0, 360, 5), found["actions"]))
    # A subject is the part's that named it first; the open questions and decisions come once each, in order.
    assert [topic["ms"] for topic in found["topics"]] == sorted(topic["ms"] for topic in found["topics"]) and len(found["topics"]) == 4
    assert len(found["questions"]) == 4 and len(found["decisions"]) == 5 and found["decisions"][-1] == {"text": "The figures up to 59:50 stand as they are.", "rec": "r1", "ms": 3_590_000}


def test_a_reply_that_does_not_fit_has_its_part_read_in_two():
    session = long_meeting(10)
    model = Model(outlines=[CutShort("too long"), about_the_part, about_the_part], details=[about_the_stretch], whole={"summary": "Ten minutes of figures.", "title": "Figures"})
    found = recap.make(session, model)
    assert model.kinds() == ["outline", "outline", "outline", "whole", "detail"] and (found["parts"], found["stretches"], found["title"]) == (2, 1, "Figures")
    first, second = ([time for time, _, _ in shown_lines(prompt)] for prompt, _, _ in model.asked[1:3])
    assert first[0] == "00:00" and second[-1] == "09:50" and second[0] in first and second[5] == first[-1]
    assert [topic["text"] for topic in found["topics"]] == ["The figures from 00:00", f"The figures from {second[0]}"]
    # A stretch too small to cut in two fails, saying why, and so does a model that keeps saying no.
    with pytest.raises(CutShort):
        recap.make(meeting(), Model(outlines=[CutShort("still too long")]))
    with pytest.raises(CutShort):
        recap.make(long_meeting(30), Model(outlines=[CutShort("no")] * 20))
    # Asked to stop, it stops before the next reply.
    asked = Model()
    with pytest.raises(recap.Cancelled):
        recap.make(meeting(), asked, cancelled=lambda: len(asked.asked) == 1)
    assert asked.kinds() == ["outline"]


# ---------------------------------------------------------------------------------------------
# Through the app: the job, the phone's shape, the exports and the page's API


class Minutes(FakeEngine):
    """A model that "hears" the invented meeting, whatever the audio: its lines, and who speaks each."""

    def __init__(self, model_id: str = "fake-best", name: str = "Fake best", lines=MEETING):
        super().__init__(model_id, name)
        self.said = meeting(lines)["recordings"][0]

    def transcribe_file(self, path, progress=lambda f, phase=None: None, cancelled=lambda: False) -> Result:
        self.calls.append(str(path))
        if self.gate is not None:
            self.gate.wait(10)
        return Result(segments=self.said["transcript"], duration_ms=audio.probe_duration_ms(path), device=self.device,
                      line_voices=[turn[2] - 1000 for turn in self.said["speakers"]])


def script(env: Env, *replies, named: tuple = ()) -> None:
    """What the stand-in for llama.cpp's server answers next, in order. The voices of a recording
    just transcribed have no names, so it knows the people as "Speaker 1" to "Speaker 3":
    all but those ``named`` since."""
    with open(env.tmp / "replies.jsonl", "a") as f:
        for reply in replies:
            said = json.dumps({"content": reply})
            for number, who in enumerate((ADA, GRACE, ALAN), start=1):
                said = said if who in named else said.replace(who, f"Speaker {number}")
            f.write(said + "\n")


@pytest.fixture
def office(tmp_path):
    """An app whose default model hears the invented meeting, with the summary model set up
    (a stand-in for its server) and a session sent by the phone, its audio here."""
    env = Env(tmp_path, engines=[Minutes(), Minutes("fake-fast", "Fake fast", MEETING[:-1] + [(43_000, ALAN, "We need a much bigger room for the launch.")])])
    make_ready(env.app.summaries)
    env.sync_with_audio(seconds=50, title="Tue Sep 22, 3:05 PM")
    yield env
    env.close()


SID = "a1b2c3d4e5f6"


def recap_of(env: Env) -> dict:
    return env.ui("GET", f"/sessions/{SID}").json()["recap"]


def transcribed(env: Env, model: str | None = None) -> None:
    assert env.client.post(f"/api/v1/sessions/{SID}/transcribe", headers=env.auth, json={"model": model}).status_code == 202
    env.wait_jobs()


def test_the_recap_is_written_by_itself_after_the_transcript_and_again_when_that_is_replaced(office):
    env = office
    assert recap_of(env) == {"available": True, "possible": False, "why": "This session has too little transcript to summarize.", "automatic": True, "job": None,
                             "error": None, "stale": False, "modelName": None, "title": None, "text": None, "model": None, "at": None, "seconds": None,
                             "parts": None, "stretches": None, "topics": [], "decisions": [], "actions": [], "questions": []}
    script(env, OUTLINE, DETAIL)
    transcribed(env)
    jobs = env.ui("GET", f"/sessions/{SID}").json()["jobs"]
    assert [(job["kind"], job["status"], job["recordingId"], job["model"]) for job in jobs] == [("transcribe", "done", "r1", "fake-best"), ("recap", "done", "", "gemma-4-26b-a4b")]
    assert jobs[1]["startedAt"] >= jobs[0]["finishedAt"] and jobs[1]["info"] == "4 topics, 1 decisions, 4 action items, 1 open questions."
    assert [job["modelName"] for job in env.ui("GET", "/jobs").json()["jobs"]] == ["Writing the recap", "Fake best"]
    made = recap_of(env)
    assert (made["available"], made["possible"], made["stale"], made["job"], made["error"]) == (True, True, False, None, None)
    assert (made["title"], made["text"], made["model"], made["modelName"], made["parts"], made["stretches"]) == (
        "Planning the spring release", OUTLINE["summary"], "gemma-4-26b-a4b", "Gemma 4 26B", 1, 1)
    assert made["topics"][1] == {"text": "The budget", "recordingId": "r1", "ms": 17_000, "time": "00:17"} and made["topics"][3]["time"] is None
    assert made["decisions"] == [{"text": "The release is launched on the fourteenth.", "recordingId": "r1", "ms": 17_000, "time": "00:17"}]
    assert made["questions"] == [{"text": "Should the press be invited?", "recordingId": "r1", "ms": 38_000, "time": "00:38"}]
    send = made["actions"][0]
    # The voices have no names yet: an owner is a voice, called what the page calls it.
    assert send == {"id": send["id"], "task": "Send Alan the budget", "owners": [{"voice": 1001, "name": "Speaker 2"}],
                    "due": {"said": "tomorrow morning", "date": str(DAY + timedelta(days=1))}, "recordingId": "r1", "ms": 24_500, "time": "00:24",
                    "quote": "I'll send the budget tomorrow morning.", "how": "committed", "confidence": "high", "status": "checked", "note": None,
                    "done": None, "text": f"Speaker 2: send Alan the budget (tomorrow morning, {DAY + timedelta(days=1):%b} {(DAY + timedelta(days=1)).day})"}
    # The model's server was asked with a key, for JSON of a shape: about the whole, then the stretch.
    asked = requests(env.tmp)
    assert len(asked) == 2 and all(r["authorization"].startswith("Bearer ") and r["response_format"]["type"] == "json_schema" for r in asked)
    assert [r["max_tokens"] for r in asked] == [recap.OUTLINE_REPLY, recap.DETAIL_REPLY] and "[00:24] Speaker 2: Sure, I'll send the budget" in asked[1]["messages"][0]["content"]
    # The session is called after its date, so the recap's title is its title until somebody gives it one.
    assert env.ui("GET", f"/sessions/{SID}").json()["session"]["title"] == "Planning the spring release"
    # A voice gets a name: the recap says it, and the model is not asked again.
    assert env.ui("PUT", f"/sessions/{SID}/voices/1001", json={"name": GRACE}).status_code == 200
    assert recap_of(env)["actions"][0]["owners"] == [{"voice": 1001, "name": GRACE}] and not recap_of(env)["stale"] and len(requests(env.tmp)) == 2
    env.wait_jobs()
    assert [job["kind"] for job in env.app.jobs.for_session(SID)] == ["transcribe", "recap"]
    # A line corrected by hand leaves it standing, marked as made from another transcript.
    assert env.ui("PATCH", f"/sessions/{SID}/recordings/r1/transcript/6", json={"text": "We need a bigger room for the launch."}).status_code == 200
    assert recap_of(env)["stale"] is True and recap_of(env)["text"] == OUTLINE["summary"] and env.app.jobs.active_count() == 0
    # Transcribed again, by a model that hears it differently, it is written again from that.
    script(env, {**OUTLINE, "title": "The spring release", "summary": "Much the same meeting."}, {"decisions": [], "actions": DETAIL["actions"][:1]}, named=(GRACE,))
    transcribed(env, "fake-fast")
    again = recap_of(env)
    assert (again["text"], again["stale"], len(again["actions"]), len(requests(env.tmp))) == ("Much the same meeting.", False, 1, 4)
    assert "We need a much bigger room" in requests(env.tmp)[3]["messages"][0]["content"] and f"[00:24] {GRACE}: Sure" in requests(env.tmp)[3]["messages"][0]["content"]
    # (The voices are the same voices, so the name went with them; the title follows the recap.)
    assert again["actions"][0]["owners"] == [{"voice": 1001, "name": GRACE}]
    assert env.ui("GET", f"/sessions/{SID}").json()["session"]["title"] == "The spring release"


def test_the_recap_waits_for_every_other_job(tmp_path):
    env = Env(tmp_path, engines=[Minutes(), FakeEngine("fake-fast", "Fake fast")], start_worker=False)
    try:
        make_ready(env.app.summaries)
        script(env, OUTLINE, DETAIL)
        # A session the phone transcribed itself, whose recap is asked for first of all.
        session = phone_session(recordings=[{**meeting([(0, ADA, "The phone heard this, and it is not what is summarized. " * 8)])["recordings"][0], "durationMs": 50_000}])
        data = aac_bytes(tmp_path, 50)
        assert env.put_session(session, {"recording-1.m4a": len(data)}).status_code == 200 and env.upload(SID, "recording-1.m4a", data).status_code == 204
        other = phone_session("b2b2b2b2b2b2")
        assert env.put_session(other, {"recording-1.m4a": len(data)}).status_code == 200 and env.upload("b2b2b2b2b2b2", "recording-1.m4a", data).status_code == 204
        (asked,) = env.ui("POST", f"/sessions/{SID}/recap").json()["jobs"]
        assert (asked["kind"], asked["status"], asked["recordingId"]) == (RECAP, "queued", "")
        # Asked for again while it waits, it is the same job.
        assert env.ui("POST", f"/sessions/{SID}/recap").json()["jobs"][0]["id"] == asked["id"]
        assert recap_of(env)["job"]["id"] == asked["id"]
        # Then two transcriptions are queued: its own session's, with the other model, and another session's.
        for sid in ("b2b2b2b2b2b2", SID):
            assert env.client.post(f"/api/v1/sessions/{sid}/transcribe", headers=env.auth, json={"model": "fake-fast" if sid != SID else None}).status_code == 202
        env.app.jobs.start()
        env.wait_jobs()
        ran = sorted(env.app.jobs.all(), key=lambda job: (job["startedAt"], job["finishedAt"]))
        assert [(job["kind"], job["sessionId"]) for job in ran] == [("transcribe", "b2b2b2b2b2b2"), ("transcribe", SID), ("recap", SID)]
        assert ran[2]["id"] == asked["id"] and ran[2]["startedAt"] >= ran[1]["finishedAt"]
        # So it read the transcript that the transcription left, not the one that was there when it was asked for.
        (whole, stretch) = (r["messages"][0]["content"] for r in requests(env.tmp))
        assert "Sure, I'll send the budget tomorrow morning." in whole and "The phone heard this" not in whole + stretch
        assert recap_of(env)["text"] == OUTLINE["summary"]
        # The phone is told of transcriptions only.
        assert [job["model"] for job in env.client.get(f"/api/v1/sessions/{SID}", headers=env.auth).json()["jobs"]] == ["fake-best"]
    finally:
        env.close()


def test_a_recap_is_not_written_by_itself_without_the_model_or_when_that_is_switched_off(tmp_path):
    env = Env(tmp_path, engines=[Minutes(), FakeEngine("fake-fast", "Fake fast")])
    try:
        env.sync_with_audio(seconds=50)
        transcribed(env)
        assert [job["kind"] for job in env.app.jobs.for_session(SID)] == ["transcribe"]
        made = recap_of(env)
        assert (made["available"], made["possible"], made["why"]) == (False, False, "Gemma 4 26B isn't set up on this computer (Settings › Summaries for the phone).")
        r = env.ui("POST", f"/sessions/{SID}/recap")
        assert r.status_code == 400 and r.json() == {"error": made["why"]}
        assert env.ui("POST", "/sessions/nope/recap").status_code == 404 and env.remote.post(f"/ui/api/sessions/{SID}/recap", headers={"X-AudioCool": "1"}).status_code == 403
        # Set up, and switched off in the settings: only on request.
        make_ready(env.app.summaries)
        assert env.ui("GET", "/settings").json()["autoRecap"] is True
        assert env.ui("PUT", "/settings", json={"autoRecap": False}).json()["autoRecap"] is False and env.ui("PUT", "/settings", json={"autoRecap": "no"}).status_code == 400
        transcribed(env, "fake-best")
        assert [job["kind"] for job in env.app.jobs.for_session(SID)] == ["transcribe", "transcribe"] and recap_of(env)["automatic"] is False
        script(env, OUTLINE, DETAIL)
        assert env.ui("POST", f"/sessions/{SID}/recap").status_code == 200
        env.wait_jobs()
        assert recap_of(env)["title"] == "Planning the spring release"
        # The session has a title of its own ("Bio 101"), which stays.
        assert env.ui("GET", f"/sessions/{SID}").json()["session"]["title"] == "Bio 101"
        # A reply that isn't what was asked for fails the job, and the recap there is stays.
        script(env, "not JSON at all")
        assert env.ui("POST", f"/sessions/{SID}/recap").status_code == 200
        env.wait_jobs()
        failed = recap_of(env)
        assert failed["error"] == "Gemma 4 26B's reply wasn't the JSON asked for" and failed["title"] == "Planning the spring release" and failed["job"] is None
    finally:
        env.close()


def test_a_recording_that_starts_puts_the_recap_off(office):
    env = office
    env.app.jobs.stop()
    transcript = meeting()["recordings"][0]
    env.app.library.set_transcript(SID, "r1", transcript["transcript"], "fake-best", "Fake best", line_voices=[turn[2] - 1000 for turn in transcript["speakers"]])
    (job,) = env.app.queue_recap(SID)
    script(env, OUTLINE, DETAIL)
    stream = env.ui("POST", "/streams", json={"sampleRate": 48_000, "channels": 1, "format": "pcm_s16le"}).json()
    # The live text has the machine: the job stops before its first reply and is queued again.
    out = env.app.write_recap(job, lambda fraction, phase=None: None, lambda: False)
    assert out == {"info": "Put off while a recording is being made: it is queued again."} and requests(env.tmp) == []
    assert not env.app.summaries.status()["running"] and recap_of(env)["text"] is None
    assert [j["status"] for j in env.app.jobs.for_session(SID) if j["kind"] == RECAP] == ["queued"]
    assert env.ui("POST", f"/streams/{stream['id']}/end").status_code == 200
    env.app.jobs.start()
    env.wait_jobs()
    assert recap_of(env)["text"] == OUTLINE["summary"]


def test_a_recap_is_refused_at_once_and_says_why_when_the_model_is_not_all_on_the_gpu(office, monkeypatch):
    env = office
    monkeypatch.setattr(sm, "gpu_free_mib", lambda: 9_900)
    env.app.summaries._launcher = fake_launcher(env.tmp, "slow")  # it starts, and writes half a token a second
    script(env, OUTLINE, DETAIL)
    transcribed(env)
    jobs = env.app.jobs.for_session(SID)
    assert [(job["kind"], job["status"]) for job in jobs] == [("transcribe", "done"), ("recap", "error")]
    assert jobs[1]["error"] == ("Gemma 4 26B is writing 0.5 tokens a second, far too slow to be of use: with all of it on the GPU it writes about a hundred. "
                                "It needs 14.8 GB of a GPU's memory, and no GPU has that free (the most is 9.7 GB): ask again when one has.")
    # Nothing was asked of it, it is stopped again (what it took of the GPU is free), and the page is told why.
    made = recap_of(env)
    assert requests(env.tmp) == [] and not env.app.summaries.status()["running"] and (made["error"], made["text"], made["job"]) == (jobs[1]["error"], None, None)
    assert env.ui("GET", "/summaries").json()["tokensPerSecond"] == 0.5
    # With the GPU free again it is written, on request.
    env.app.summaries._launcher = fake_launcher(env.tmp)
    assert env.ui("POST", f"/sessions/{SID}/recap").status_code == 200
    env.wait_jobs()
    assert recap_of(env)["text"] == OUTLINE["summary"] and recap_of(env)["error"] is None and env.ui("GET", "/summaries").json()["tokensPerSecond"] == 100.0


def test_a_recap_cancelled_while_the_model_writes_ends_there_and_then(office):
    env = office
    env.app.summaries._launcher = fake_launcher(env.tmp, "stall")  # it takes a minute over each reply
    script(env, OUTLINE, DETAIL)
    assert env.client.post(f"/api/v1/sessions/{SID}/transcribe", headers=env.auth, json={}).status_code == 202
    assert wait_for(lambda: requests(env.tmp), timeout=20)  # the recap's first reply is being written
    (job,) = [j for j in env.app.jobs.for_session(SID) if j["kind"] == RECAP]
    assert job["status"] == "running"
    began = time.monotonic()
    assert env.ui("DELETE", f"/jobs/{job['id']}").status_code == 200
    env.wait_jobs(timeout=15)
    # Cancelled from the page, it ends at once and not once the model is done; the model is stopped.
    assert time.monotonic() - began < 8
    (job,) = [j for j in env.app.jobs.for_session(SID) if j["kind"] == RECAP]
    assert (job["status"], job["error"]) == ("error", "Cancelled")
    assert not env.app.summaries.status()["running"] and recap_of(env)["text"] is None


def test_the_job_says_what_it_is_doing_from_the_start(office):
    env = office
    env.app.jobs.stop()
    transcript = meeting()["recordings"][0]
    env.app.library.set_transcript(SID, "r1", transcript["transcript"], "fake-best", "Fake best", line_voices=[turn[2] - 1000 for turn in transcript["speakers"]])
    (job,) = env.app.queue_recap(SID)
    script(env, OUTLINE, DETAIL)
    seen = []
    out = env.app.write_recap(job, lambda fraction, phase=None: seen.append((round(fraction, 2), phase)), lambda: False)
    # The model is loaded first, under that name; then each pass says which it is, and is somewhere above nothing from its start.
    assert seen == [(0.0, "Loading Gemma 4 26B"), (0.1, "Reading the meeting"), (0.6, "Looking for decisions and action items"), (1.0, None)]
    assert out == {"info": "4 topics, 1 decisions, 4 action items, 1 open questions."}


def test_the_recap_is_the_sessions_summary_in_the_phones_shape(office):
    env = office
    script(env, OUTLINE, {**DETAIL, "actions": DETAIL["actions"] + [action("00:38", "I will invite the press myself", "Invite the press", ADA)]})
    transcribed(env)
    for voice, name in ((1000, ADA), (1001, GRACE), (1002, ALAN)):
        env.app.library.name_voice(SID, voice, name)
    tomorrow, friday = DAY + timedelta(days=1), DAY - timedelta(days=DAY.weekday()) + timedelta(days=11)
    lines = [f"{GRACE}: send Alan the budget (tomorrow morning, {tomorrow:%b} {tomorrow.day})",
             f"{ALAN}: draft the announcement (by the end of next week, {friday:%b} {friday.day})", f"{ALAN} and Edsger: test the installer",
             "Find a bigger room", "Possibly: invite the press"]
    # What the phone gets, and what is in session.json: the summary as its own app writes one.
    summary = env.client.get(f"/api/v1/sessions/{SID}", headers=env.auth).json()["session"]["summary"]
    assert summary == json.loads((env.app.library.require(SID).folder / "session.json").read_text())["summary"]
    assert {key: summary[key] for key in ("text", "keyPoints", "actionItems", "title", "model", "origin")} == {
        "text": OUTLINE["summary"], "keyPoints": ["The launch date", "The budget", "The press and the room", "The party afterwards"], "actionItems": lines,
        "title": "Planning the spring release", "model": "gemma-4-26b-a4b@desktop", "origin": "desktop"}
    kept = env.app.library.require(SID).sidecar["recap"]
    assert (summary["basis"], summary["createdAt"]) == (kept["basis"], kept["at"]) and isinstance(summary["createdAt"], int) and all(isinstance(line, str) for line in lines)
    # Beside those, the lists themselves, the action items in the order of the strings.
    assert [item["text"] for item in summary["actions"]] == lines and summary["actions"][4]["status"] == "possible" and summary["actions"][4]["owners"] == []
    assert summary["actions"][2]["owners"] == [{"voice": 1002, "name": ALAN}, {"voice": None, "name": "Edsger"}]
    assert summary["topics"][0] == {"text": "The launch date", "recordingId": "r1", "ms": 0, "time": "00:00"} and len(summary["decisions"]) == len(summary["questions"]) == 1
    # In the sidecar an owner is a voice: a voice called something else is called that everywhere, at once.
    assert kept["actions"][0]["owners"] == [{"voice": 1001}] and kept["version"] == 1 and kept["model"] == "gemma-4-26b-a4b"
    env.app.library.name_voice(SID, 1001, "Barbara Liskov")
    assert env.client.get(f"/api/v1/sessions/{SID}", headers=env.auth).json()["session"]["summary"]["actionItems"][0].startswith("Barbara Liskov: send Alan the budget")
    # The phone sends the session again, with a summary of its own and the title it has: the desktop's recap stays, and so does its title.
    mine = {"text": "The phone's own summary.", "keyPoints": ["A point"], "actionItems": ["An item"], "basis": "abc", "model": "gemma-4-e2b", "createdAt": T0}
    assert env.put_session({**phone_session(title="Tue Sep 22, 3:05 PM", updated=T0 + 1), "summary": mine}).status_code == 200
    session = env.ui("GET", f"/sessions/{SID}").json()["session"]
    assert (session["summary"]["text"], session["title"]) == (OUTLINE["summary"], "Planning the spring release")
    # Renamed on the phone, it has the phone's title; without the recap, the phone's summary.
    assert env.put_session({**phone_session(title="Release planning", updated=T0 + 2), "summary": mine}).status_code == 200
    assert env.ui("GET", f"/sessions/{SID}").json()["session"]["title"] == "Release planning"
    env.app.library.set_recap(SID, None)
    assert "summary" not in env.ui("GET", f"/sessions/{SID}").json()["session"] and recap_of(env)["text"] is None
    assert env.put_session({**phone_session(title="Release planning", updated=T0 + 3), "summary": mine}).status_code == 200
    assert env.ui("GET", f"/sessions/{SID}").json()["session"]["summary"] == mine
    # A sidecar's recap that somebody damaged is no recap, and nothing breaks.
    for damaged in ({"version": 1}, "a recap", {**kept, "version": 99}):
        with pytest.raises(recap.fmt.BadInput):
            env.app.library.set_recap(SID, damaged)
    assert recap.clean({**kept, "actions": [{"task": "Send it", "owners": [{"voice": "x"}, 7], "ms": "soon", "rec": "r1", "due": {"said": "", "date": "x"}}, "junk"],
                        "topics": [{"text": ""}, {"text": "Kept", "rec": "r1", "ms": -5}]})["actions"] == [
        {"id": "a0", "task": "Send it", "owners": [], "due": None, "rec": None, "ms": None, "quote": "", "how": "implied", "confidence": "low", "status": "possible", "note": None,
         "done": None}]


def test_whose_title_a_session_has(office):
    env = office
    assert recap.stand_in_title("Recording", {"import": {"name": "Recording.m4a"}}) and recap.stand_in_title("2026-12-07 16-19-35", {})
    assert recap.stand_in_title("Tue Sep 22, 3:05 PM", {}) and recap.stand_in_title("Untitled", {}) and recap.stand_in_title("Sep 22, 2026 at 3 PM", {})
    assert not recap.stand_in_title("Recording", {}) and not recap.stand_in_title("Bio 101", {}) and not recap.stand_in_title("Q3 review", {"import": {"name": "Recording.m4a"}})
    script(env, OUTLINE, DETAIL, {**OUTLINE, "title": "Another title"}, DETAIL)
    transcribed(env)
    assert env.ui("GET", f"/sessions/{SID}").json()["session"]["title"] == "Planning the spring release"
    # Renamed here, the session keeps that name whatever a later recap is called.
    assert env.ui("PATCH", f"/sessions/{SID}", json={"title": "Launch meeting"}).status_code == 200
    assert env.ui("POST", f"/sessions/{SID}/recap").status_code == 200
    env.wait_jobs()
    assert recap_of(env)["title"] == "Another title" and env.ui("GET", f"/sessions/{SID}").json()["session"]["title"] == "Launch meeting"
    # And the phone, which still calls it after its date, doesn't undo that.
    assert env.put_session(phone_session(title="Tue Sep 22, 3:05 PM", updated=T0 + 5)).status_code == 200
    assert env.ui("GET", f"/sessions/{SID}").json()["session"]["title"] == "Launch meeting"


def test_the_exports_start_with_the_summary(office):
    env = office
    script(env, OUTLINE, {**DETAIL, "actions": DETAIL["actions"] + [action("00:38", "I will invite the press myself", "Invite the press", ADA)]})
    transcribed(env)
    for voice, name in ((1000, ADA), (1001, GRACE), (1002, ALAN)):
        env.app.library.name_voice(SID, voice, name)
    tomorrow, friday = DAY + timedelta(days=1), DAY - timedelta(days=DAY.weekday()) + timedelta(days=11)
    md = env.ui("GET", f"/sessions/{SID}/export.md").text
    top = md.split("## Speakers")[0].splitlines()
    assert top[0] == "# Planning the spring release" and top[2:] == [
        "", "## Summary", "", OUTLINE["summary"], "",
        "Topics:", "- [00:00] The launch date", "- [00:17] The budget", "- [00:38] The press and the room", "- The party afterwards", "",
        "Decisions:", "- [00:17] The release is launched on the fourteenth.", "",
        "Action items:",
        f"- [ ] {GRACE}: send Alan the budget (tomorrow morning, {tomorrow:%b} {tomorrow.day})", "  [00:24] “I'll send the budget tomorrow morning.”",
        f"- [ ] {ALAN}: draft the announcement (by the end of next week, {friday:%b} {friday.day})", "  [00:29] “I will draft the announcement by the end of next week”",
        f"- [ ] {ALAN} and Edsger: test the installer", "  [00:35] “Edsger and I will test the installer.”",
        "- [ ] Find a bigger room", "  [00:43] “We need a bigger room for the launch”",
        "- [ ] Possibly: invite the press", "  [00:38] “I will invite the press myself”", "",
        "Open questions:", "- [00:38] Should the press be invited?", ""]
    # What follows the summary has headings of its own, and notes.md in the session's folder is the same.
    assert "## Speakers\n\n| Speaker |" in md and "\n## Notes\n\n- [00:01] Key point about mitochondria" in md and md.index("## Summary") < md.index("## Speakers") < md.index("## Notes") < md.index("## Transcript")
    assert (env.app.library.require(SID).folder / "notes.md").read_text() == md
    txt = env.ui("GET", f"/sessions/{SID}/export.txt").text.splitlines()
    assert txt[0] == "Planning the spring release" and txt[2:6] == ["", "SUMMARY", "", OUTLINE["summary"]]
    assert f"- {GRACE}: send Alan the budget (tomorrow morning, {tomorrow:%b} {tomorrow.day})" in txt and "  [00:24] “I'll send the budget tomorrow morning.”" in txt
    assert txt.index("SUMMARY") < txt.index("Open questions:") < txt.index("SPEAKERS") < txt.index("NOTES") < txt.index("TRANSCRIPT")
    # A session with the phone's own summary shows that, as the app's notes.md lists it; one with none is as it was.
    mine = {"text": "The phone's own summary.", "keyPoints": ["A point"], "actionItems": ["An item"], "basis": "abc", "model": "gemma-4-e2b", "createdAt": T0}
    assert env.put_session({**phone_session("c3c3c3c3c3c3"), "summary": mine}).status_code == 200
    assert env.ui("GET", "/sessions/c3c3c3c3c3c3/export.md").text.splitlines()[2:13] == [
        "", "## Summary", "", "The phone's own summary.", "", "Key points:", "- A point", "", "Action items:", "- [ ] An item", ""]
    assert env.put_session(phone_session("d4d4d4d4d4d4")).status_code == 200
    plain = env.ui("GET", "/sessions/d4d4d4d4d4d4/export.md").text
    assert "Summary" not in plain and "## Notes" not in plain and "SUMMARY" not in env.ui("GET", "/sessions/d4d4d4d4d4d4/export.txt").text


def test_an_action_item_is_marked_as_done_and_stays_done_when_the_recap_is_written_again(office):
    env = office
    script(env, OUTLINE, DETAIL)
    transcribed(env)
    for voice, name in ((1000, ADA), (1001, GRACE), (1002, ALAN)):
        env.app.library.name_voice(SID, voice, name)
    tomorrow, friday = DAY + timedelta(days=1), DAY - timedelta(days=DAY.weekday()) + timedelta(days=11)
    send = f"{GRACE}: send Alan the budget (tomorrow morning, {tomorrow:%b} {tomorrow.day})"
    draft = f"{ALAN}: draft the announcement (by the end of next week, {friday:%b} {friday.day})"
    first = recap_of(env)["actions"][0]
    assert first["text"] == send and first["done"] is None
    # Ticked on the page: the item says when, in the answer and in the sidecar, where the mark is kept.
    before = recap.fmt.now_ms()
    marked = env.ui("PUT", f"/sessions/{SID}/recap/actions/{first['id']}", json={"done": True})
    assert marked.status_code == 200
    done = marked.json()["recap"]["actions"][0]
    assert done["id"] == first["id"] and before <= done["done"] <= recap.fmt.now_ms() and done["text"] == f"Done: {send}"
    assert [a.get("done") for a in env.app.library.require(SID).sidecar["recap"]["actions"]] == [done["done"], None, None, None]
    # The phone lists it last, saying so, in strings as before; an export ticks its box.
    summary = env.client.get(f"/api/v1/sessions/{SID}", headers=env.auth).json()["session"]["summary"]
    assert summary["actionItems"] == [draft, f"{ALAN} and Edsger: test the installer", "Find a bigger room", f"Done: {send}"]
    assert [a["done"] for a in summary["actions"]] == [None, None, None, done["done"]]
    assert summary == json.loads((env.app.library.require(SID).folder / "session.json").read_text())["summary"]
    md = env.ui("GET", f"/sessions/{SID}/export.md").text
    assert f"- [x] {send}\n  [00:24]" in md and f"- [ ] {draft}\n" in md and "Done:" not in md
    assert f"- {send} (done)" in env.ui("GET", f"/sessions/{SID}/export.txt").text.splitlines()
    # Ticked again, it keeps the time it was first done at.
    assert env.ui("PUT", f"/sessions/{SID}/recap/actions/{first['id']}", json={"done": True}).json()["recap"]["actions"][0]["done"] == done["done"]
    # What isn't an item of this recap, or isn't a yes or a no, is refused.
    assert env.ui("PUT", f"/sessions/{SID}/recap/actions/nope", json={"done": True}).status_code == 404
    for body in ({"done": "yes"}, {}, [True]):
        assert env.ui("PUT", f"/sessions/{SID}/recap/actions/{first['id']}", json=body).status_code == 400
    # The summary is written again, and in other words: the item it finds again at that moment is still done.
    reworded = {**DETAIL, "actions": [action("00:24", "Sure, I'll send the budget tomorrow", "Send the budget to Alan", GRACE, due="tomorrow morning")] + DETAIL["actions"][2:]}
    script(env, OUTLINE, reworded, named=(ADA, GRACE, ALAN))
    assert env.ui("POST", f"/sessions/{SID}/recap").status_code == 200
    env.wait_jobs()
    written = recap_of(env)["actions"]
    assert written[0]["id"] != first["id"] and written[0]["task"] == "Send the budget to Alan" and written[0]["done"] == done["done"]
    assert [a["done"] for a in written[1:]] == [None] * (len(written) - 1) and len(written) == 4
    # Taken back, it is to do again, and listed where it was.
    undone = env.ui("PUT", f"/sessions/{SID}/recap/actions/{written[0]['id']}", json={"done": False}).json()
    assert undone["recap"]["actions"][0]["done"] is None and "done" not in env.app.library.require(SID).sidecar["recap"]["actions"][0]
    assert undone["session"]["summary"]["actionItems"][0].startswith(f"{GRACE}: send the budget to Alan")
    # A session without a recap has no item to mark.
    assert env.put_session(phone_session("c3c3c3c3c3c3")).status_code == 200
    assert env.ui("PUT", "/sessions/c3c3c3c3c3c3/recap/actions/a0", json={"done": True}).status_code == 404


def test_a_mark_is_a_time_and_goes_with_its_item():
    base = {"version": 1, "basis": "x", "text": "A meeting.", "actions": [
        {"id": "a1", "task": "Send the draft", "rec": "r1", "ms": 5_000, "quote": "I will send the draft", "status": "checked"},
        {"id": "a2", "task": "Book the room", "rec": "r1", "ms": 90_000, "quote": "I will book the room", "status": "checked"}]}
    assert recap.marked(base, "a9", 7) is None and recap.marked("junk", "a1", 7) is None
    one = recap.marked(base, "a1", 1_790_000_000_000)
    assert [a.get("done") for a in one["actions"]] == [1_790_000_000_000, None] and "done" not in base["actions"][0]
    assert recap.marked(one, "a1", 5)["actions"][0]["done"] == 1_790_000_000_000 and "done" not in recap.marked(one, "a1", None)["actions"][0]
    # Only a time is a mark: anything else in its place is none.
    for junk in (True, "yes", -5, 0, 1.5):
        assert recap.clean({**base, "actions": [{**base["actions"][0], "done": junk}]})["actions"][0]["done"] is None
    # A new recap takes the mark where it has the item again (by its id, or as the same thing said at the same moment), and not otherwise.
    new = {**base, "actions": [{"id": "b7", "task": "Send the draft out", "rec": "r1", "ms": 6_000, "quote": "I will send the draft out", "status": "checked"},
                               {"id": "a2", "task": "Book the room", "rec": "r1", "ms": 90_000, "quote": "I will book the room", "status": "checked"}]}
    both = recap.marked(recap.marked(base, "a1", 11), "a2", 22)
    assert [a.get("done") for a in recap.carried(new, both)["actions"]] == [11, 22] and "done" not in new["actions"][0]
    gone = {**base, "actions": [{"id": "c3", "task": "Order the cake", "rec": "r1", "ms": 300_000, "quote": "I will order the cake", "status": "checked"}]}
    assert "done" not in recap.carried(gone, both)["actions"][0] and recap.carried(new, base) is new
    # Items that quote the same words are numbered in their order: one found earlier in the new
    # recap takes the id another had, and not its mark.
    said = "I will see to it"
    one_of_two = {**base, "actions": [{"id": "d1", "task": "Send the budget", "rec": "r1", "ms": 200_000, "quote": said, "status": "checked"},
                                      {"id": "d2", "task": "Book the room", "rec": "r1", "ms": 400_000, "quote": said, "status": "checked"}]}
    three = {**base, "actions": [{"id": "d1", "task": "Order the cake", "rec": "r1", "ms": 50_000, "quote": said, "status": "checked"},
                                 {"id": "d2", "task": "Send the budget", "rec": "r1", "ms": 200_000, "quote": said, "status": "checked"},
                                 {"id": "d3", "task": "Book the room", "rec": "r1", "ms": 400_000, "quote": said, "status": "checked"}]}
    assert [a.get("done") for a in recap.carried(three, recap.marked(one_of_two, "d1", 33))["actions"]] == [None, 33, None]


# ---------------------------------------------------------------------------------------------
# The model's server


def test_a_reply_can_be_held_to_a_schema(tmp_path):
    s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path))
    make_ready(s)
    schema = {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]}
    try:
        with open(tmp_path / "replies.jsonl", "w") as f:
            f.write(json.dumps({"content": {"title": "Planning"}}) + "\n" + json.dumps({"content": '{"title": "Plan', "finish": "length"}) + "\n")
        assert s.reply_json("What is it called?", 50, schema) == {"title": "Planning"}
        (asked,) = requests(tmp_path)
        assert asked["response_format"] == {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": schema}}
        assert asked["authorization"] == f"Bearer {s._key}" and len(s._key) == 32 and asked["max_tokens"] == 50
        # A reply that ran out of tokens is no JSON: said so, for whoever asked to ask for less.
        with pytest.raises(CutShort, match="longer than 50 tokens"):
            s.reply_json("What is it called?", 50, schema)
        # The phone's replies are as they were: text, with no shape asked for.
        assert s.reply("Summarize: sleep", 10) == "Reply to: Summarize: sleep" and "response_format" not in requests(tmp_path)[2]
    finally:
        s.close()


def test_a_model_that_writes_far_too_slowly_is_stopped_and_not_waited_for(tmp_path, monkeypatch):
    monkeypatch.setattr(sm, "gpu_free_mib", lambda: 9_900)
    s = Summaries(tmp_path / "summaries", launcher=fake_launcher(tmp_path, mode="slow"))
    make_ready(s)
    try:
        # How fast it writes is measured as it starts. The phone's replies are left as slow as they are.
        assert s.reply("Summarize: sleep", 10) == "Reply to: Summarize: sleep" and s.status()["tokensPerSecond"] == 0.5 and s.status()["running"]
        # A reply for a recap is refused, with what the GPU has and what the model needs, and the server stopped.
        with pytest.raises(sm.TooSlow) as refused:
            s.reply_json("What is it called?", 50, {"type": "object"})
        assert str(refused.value) == ("Gemma 4 26B is writing 0.5 tokens a second, far too slow to be of use: with all of it on the GPU it writes about a hundred. "
                                      "It needs 14.8 GB of a GPU's memory, and no GPU has that free (the most is 9.7 GB): ask again when one has.")
        assert not s.status()["running"] and len(requests(tmp_path)) == 1
        # So is starting it for one. Where the GPU has the room, or nothing says how much it has, that isn't blamed.
        for free, said in ((9_900, "no GPU has that free \\(the most is 9.7 GB\\)"), (20_000, "It doesn't seem to be running on the GPU."), (None, "It doesn't seem to be running on the GPU.")):
            monkeypatch.setattr(sm, "gpu_free_mib", lambda free=free: free)
            with pytest.raises(sm.TooSlow, match=said):
                s.start(fast=True)
            assert not s.status()["running"]
    finally:
        s.close()
    # One that writes as it should is started and left running.
    fast = Summaries(tmp_path / "fast", launcher=fake_launcher(tmp_path))
    make_ready(fast)
    try:
        fast.start(fast=True)
        assert fast.status()["running"] and fast.status()["tokensPerSecond"] == 100.0 and sm.NEEDS_MIB == 15_122
    finally:
        fast.close()


def test_the_gpus_free_memory_is_asked_of_nvidia_smi(tmp_path, monkeypatch):
    # In place of nvidia-smi: a script that answers for four GPUs, of which this process may use two.
    tool = tmp_path / "bin" / "nvidia-smi"
    tool.parent.mkdir()
    tool.write_text('#!/bin/sh\ncase "$1" in --query-gpu=*)\n'
                    'echo "0, GPU-a0, 9888, 24564"; echo "1, GPU-a1, 24100, 24564"; echo "2, GPU-a2, 23000, 24564"; echo "3, GPU-a3, 12000, 24564";;\nesac\n')
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tool.parent))
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0,3")
    # The model goes on one GPU: what counts is the most that one of them has free.
    assert sm.gpu_free_mib() == 12000
    # Where it isn't there, or doesn't answer with numbers, nothing is known.
    tool.write_text("#!/bin/sh\necho No devices were found\nexit 6\n")
    assert sm.gpu_free_mib() is None
    tool.unlink()
    assert sm.gpu_free_mib() is None


def test_the_models_server_is_started_with_room_for_a_meeting_and_a_key_of_its_own(tmp_path):
    s = Summaries(tmp_path / "summaries")
    s.server_path.parent.mkdir(parents=True)
    # In place of llama-server: a script that writes down what it was started with.
    s.server_path.write_text('#!/bin/sh\nhere=$(dirname "$0")\necho "$LLAMA_API_KEY" > "$here/key"\necho "$@" > "$here/args"\n')
    s.server_path.chmod(0o755)
    try:
        s._launch_llama(s.model_path, 4321, tmp_path / "log").wait(10)
        args = (s.server_path.parent / "args").read_text()
        assert f"-c {sm.CONTEXT} " in args and sm.CONTEXT == 32768 and "--host 127.0.0.1 --port 4321" in args
        # The key is in its environment, not among its arguments, which anybody on the computer can read.
        assert (s.server_path.parent / "key").read_text().strip() == s._key and s._key not in args
    finally:
        s.close()
