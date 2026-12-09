"""A session's recap: what the meeting was about, and what is to happen after it.

The summary model (summaries.py) reads the transcript and writes a title, a summary of a few
sentences, the topics in order, the decisions made, the action items and the questions left
open. A language model says well what a meeting was about and is not to be relied on for who
said what, or when. So nothing it writes about a moment or a person is kept on its word:

- An action item quotes the transcript, and the quote must be found there within ``NEAR_MS``
  of the time the model gave. The item's moment is where the quote was found, and the quote
  kept is the transcript's own words.
- Its owner must be the speaker of that quote, or be named in it as the one to do the thing.
  Whoever only asks in it ("can you send it?", "should I ask her?") hasn't taken it on.
- The words of a due date must be in the transcript beside the quote. The date itself is
  worked out here from the day of the recording, never by the model.
- A topic, a decision or a question keeps its time only if the transcript has that moment.

An item whose quote isn't there, or whose owner neither said it nor is named in it, is kept
as "possible" and without an owner, for a person to judge.

The model is held to a JSON schema while it writes (llama.cpp's constrained output), so a reply
always parses, and an owner can only be one of the session's speakers or "nobody". Somebody
who is named as the one to do a task without speaking under that name is written out
(``named``) and kept by that name. Of everything that sounds like a task the model also says
what it takes it for (``KINDS``): a question, a joke and what is already done are dropped, and
what was only said to be needed is kept as nobody's.

It reads a meeting twice (``make``): as a whole for what it was about, then stretch by stretch
for what was decided and who is to do what. A meeting too long for the model's context is
read in parts for the first as well; parts and stretches overlap by a minute, and what they
found is put together here.

The sidecar's ``recap``::

    {"version": 1, "model": "gemma-4-26b-a4b", "at": 1790000000000, "seconds": 41.5, "parts": 1, "stretches": 6,
     "basis": "5f0c…",                        what it was made from: the transcript and who spoke each line
     "turns": {"<recording id>": "9a41…"},    the speaker turns of each recording then
     "title": "Planning the spring release", "text": "Two to four sentences.",
     "topics":    [{"text": "The budget", "rec": "<recording id>", "ms": 754000}],
     "decisions": [{"text": "The release moves to the 14th.", "rec": "…", "ms": 1310000}],
     "questions": [{"text": "Who tells the printer?", "rec": "…", "ms": 1502000}],
     "actions":   [{"id": "a3f9c2d1", "task": "Send the draft", "owners": [{"voice": 1000}, {"name": "Edsger"}],
                    "due": {"said": "by Friday", "date": "2026-12-11"}, "rec": "…", "ms": 2664200,
                    "quote": "I'll send the draft by Friday", "how": "committed", "confidence": "high",
                    "status": "checked", "note": null, "done": 1790000300000}]}

An owner is kept by voice, so a voice that is given a name later is called it here too, without
the model; a voice that has no name when the model writes of it ("Speaker 2") is kept in its
texts as ``{{voice:1001}}`` for the same reason. ``rec`` and ``ms`` are null where the model's
time doesn't exist. ``status`` is "checked" or "possible"; ``note`` says why an item is only
possible. ``how`` is "committed" (the owner said so), "assigned" (somebody else did) or
"implied". ``done`` is when somebody marked the item as done (``marked``), and isn't there
until then: that is a person's word, not the model's, so it stays with the item when the recap
is written again (``carried``).

The recap is merged into session.json's ``summary`` in the phone's shape (``summary_for``): the
text, the topics as ``keyPoints`` and the action items as strings, with these lists beside them
for whoever can read them.
"""

from __future__ import annotations

import calendar
import copy
import hashlib
import json
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from typing import Any, Callable, Iterable

from . import media
from . import sessionfmt as fmt
from .summaries import CONTEXT, MODEL_ID, MODEL_NAME, Cancelled, CutShort

#: Kept with a recap; one of another version is not read.
VERSION = 1
#: What marks a ``summary`` in session.json as the desktop's own, merged in from the sidecar.
ORIGIN = "desktop"

#: A quote is looked for this far either side of the time the model gave for it.
NEAR_MS = 120_000
#: A decision this near to an action item, and about the same thing, is that action item.
SAME_MS = 30_000
#: The words of a due date are looked for this far either side of the quote.
DUE_NEAR_MS = 60_000
#: A quote has to be this many words to count as evidence...
QUOTE_MIN_WORDS = 3
#: ...and one that isn't in the transcript word for word (a filler dropped, a word changed) is
#: still found if it is this many words and this share of them are there, in order.
LOOSE_MIN_WORDS = 5
LOOSE_SHARE = 0.8
#: Lines of one speaker are shown to the model as one paragraph up to this long.
PARAGRAPH_MS = 30_000
PARAGRAPH_CHARS = 600
#: A session with fewer words than this isn't summarized.
MIN_WORDS = 50

#: The model's context is counted in tokens and a transcript in characters. Gemma's tokenizer
#: made a token of every 3.5 and 3.8 characters of two meetings' transcripts with their times
#: and names; this leans towards counting too many.
CHARS_PER_TOKEN = 3.2
#: Room kept in the context for the instructions, and the most tokens a reply may have: about
#: the whole, about a stretch, and the title and summary of a meeting read in parts.
PROMPT_TOKENS = 1400
OUTLINE_REPLY = 2048
DETAIL_REPLY = 3072
WHOLE_REPLY = 600
#: A stretch read for its decisions and action items is about this many tokens: eight to ten minutes.
DETAIL_TOKENS = 3000
#: What a part of a long meeting repeats of the part before it.
OVERLAP_MS = 60_000
#: A part is cut in two when its reply doesn't fit, down to this few paragraphs.
SMALLEST_PART = 6
#: However small the model's context, a part is at least this many tokens of transcript.
SMALLEST_TOKENS = 500

#: What the model takes something that sounds like a task to be. Only the first two are kept:
#: a task somebody has, and a need nobody took on, which is kept without an owner.
KINDS = ("task", "need", "question", "not serious", "already done")
HOWS = ("committed", "assigned", "implied")
CONFIDENCES = ("high", "medium", "low")
NOBODY = "nobody"
CHECKED, POSSIBLE = "checked", "possible"

#: Asks the model: the prompt, the most tokens its reply may have and the reply's JSON schema.
Ask = Callable[[str, int, dict], Any]


# ---------------------------------------------------------------------------------------------
# The transcript as the model is shown it, and as quotes are looked for in it


def _words(text: str) -> list[str]:
    """The words of a text as they are compared: letters and digits alone, in lower case
    ("I'll," is "ill", "end-of-day" is three words)."""
    return re.findall(r"[^\W_]+", text.casefold().replace("'", "").replace("’", ""))


@dataclass(frozen=True)
class Line:
    """A line of a recording's transcript."""

    rec: str  # the recording's id
    number: int  # the recording's place in the session, from 1
    start: int  # ms from the start of the recording
    end: int
    voice: int | None
    tokens: tuple[str, ...]  # the line's text, split at its spaces
    token_ms: tuple[int, ...]  # when each was said

    @property
    def text(self) -> str:
        return " ".join(self.tokens)


class Transcript:
    """A session's transcript: its lines in order, every word of them for finding quotes, and
    what each speaker is called."""

    def __init__(self, session: dict, skip: Iterable[str] = ()):
        recs = session.get("recordings", [])
        self.several = len(recs) > 1
        self.created = {rec["id"]: int(rec.get("createdAt") or 0) for rec in recs}
        self.rec_ids = [rec["id"] for rec in recs]
        self.lines: list[Line] = []
        skip = set(skip)
        for number, rec in enumerate(recs, start=1):
            if rec["id"] in skip:
                continue
            for seg, voice in zip(rec.get("transcript") or [], fmt.line_voices(rec)):
                tokens = seg.get("t", "").strip().split(" ") if seg.get("t", "").strip() else []
                starts = seg.get("w")
                if not isinstance(starts, list) or len(starts) != len(tokens):
                    # No word timing: the words are spread evenly over the line.
                    starts = [(seg["e"] - seg["s"]) * i // max(len(tokens), 1) for i in range(len(tokens))]
                kept = [(token, seg["s"] + offset) for token, offset in zip(tokens, starts) if token]
                if kept:
                    self.lines.append(Line(rec["id"], number, seg["s"], seg["e"], voice, tuple(t for t, _ in kept), tuple(ms for _, ms in kept)))
        # Every word, with the line and the token it is from, and where each line's words begin.
        self.words: list[str] = []
        self.word_at: list[tuple[int, int]] = []
        self.first_word: list[int] = []
        for i, line in enumerate(self.lines):
            self.first_word.append(len(self.words))
            for k, token in enumerate(line.tokens):
                for word in _words(token):
                    self.words.append(word)
                    self.word_at.append((i, k))
        self.first_word.append(len(self.words))
        # What each voice is called, and whose each name is: two voices with one name are one person.
        self.names = fmt.voice_names(session)
        heard = {line.voice for line in self.lines if line.voice is not None}
        self.people: dict[str, list[int]] = {}
        for voice, name in self.names.items():
            if voice in heard:
                same = next((known for known in self.people if _one(known) == _one(name)), name)
                self.people.setdefault(same, []).append(voice)

    def label(self, line: Line) -> str:
        """A line's time as the model reads it and gives it back: "03:12", or "#2 03:12" in a
        session of several recordings."""
        return f"#{line.number} {fmt.format_time(line.start)}" if self.several else fmt.format_time(line.start)

    def name_of(self, voice: int | None) -> str | None:
        return next((name for name, voices in self.people.items() if voice in voices), None)

    def day(self, rec: str, ms: int) -> date | None:
        """The day a moment of a recording was, where the recording says when it was made."""
        created = self.created.get(rec, 0)
        if created <= 0:
            return None
        try:
            return datetime.fromtimestamp((created + ms) / 1000).date()
        except (OverflowError, OSError, ValueError):
            return None


def _one(name: str) -> str:
    return " ".join(name.split()).casefold()


@dataclass
class Paragraph:
    """Lines one after the other by one speaker, shown to the model as one."""

    first: int  # the first of its lines, in the transcript's
    last: int
    text: str

    def cost(self) -> float:
        """About how many tokens it takes of the model's context."""
        return (len(self.text) + 1) / CHARS_PER_TOKEN


def paragraphs(tr: Transcript) -> list[Paragraph]:
    out: list[Paragraph] = []
    for i, line in enumerate(tr.lines):
        head = tr.lines[out[-1].first] if out else None
        if (head is not None and head.rec == line.rec and head.voice == line.voice and line.start - head.start < PARAGRAPH_MS
                and len(out[-1].text) + len(line.text) < PARAGRAPH_CHARS):
            out[-1].last = i
            out[-1].text += " " + line.text
            continue
        who = tr.name_of(line.voice)
        out.append(Paragraph(i, i, f"[{tr.label(line)}] {f'{who}: ' if who else ''}{line.text}"))
    return out


def split(paras: list[Paragraph], tr: Transcript, budget: float) -> list[tuple[int, int, int]]:
    """Cuts the paragraphs into parts of at most ``budget`` tokens, about equal in size:
    ``(first paragraph shown, first that is new, one past the last)`` for each. A part after
    the first starts with the last ``OVERLAP_MS`` of the one before it, so that what was being
    said at the cut is read whole by one of them."""
    total = sum(p.cost() for p in paras)
    if total <= budget:
        return [(0, 0, len(paras))]
    count = math.ceil(total / (budget * 0.9))
    aim = total / count
    parts: list[tuple[int, int, int]] = []
    start = 0
    while start < len(paras):
        shown = start
        if parts:
            cut = tr.lines[paras[start].first]
            while (shown > parts[-1][1] and tr.lines[paras[shown - 1].first].rec == cut.rec
                   and cut.start - tr.lines[paras[shown - 1].first].start <= OVERLAP_MS):
                shown -= 1
        used = sum(p.cost() for p in paras[shown:start])
        new, end = 0.0, start
        while end < len(paras) and (end == start or (used + new + paras[end].cost() <= budget and new < aim)):
            new += paras[end].cost()
            end += 1
        parts.append((shown, start, end))
        start = end
    return parts


# ---------------------------------------------------------------------------------------------
# What the model is asked


_MOMENT = {"type": "string", "pattern": "^(#[0-9]{1,2} )?([0-9]{1,2}:)?[0-9]{2}:[0-9]{2}$"}


def _text(longest: int) -> dict:
    return {"type": "string", "maxLength": longest}


def _object(**properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def _items(most: int, **properties: dict) -> dict:
    return {"type": "array", "maxItems": most, "items": _object(**properties)}


def outline_schema(title: bool) -> dict:
    """The shape of a reply about a meeting as a whole. A reply is written in the order of its
    schema: the subjects first, so that the summary comes after the model has gone through
    the meeting."""
    parts = {"topics": _items(15, time=_MOMENT, topic=_text(120)), "questions": _items(12, time=_MOMENT, question=_text(260)), "summary": _text(900)}
    if title:
        parts["title"] = _text(80)
    return _object(**parts)


def detail_schema(names: list[str]) -> dict:
    """The shape of a reply about a stretch of a meeting. An owner is one of the speakers or
    nobody. Of an action the quote comes first: what is made of it follows from the words."""
    return _object(
        decisions=_items(10, time=_MOMENT, decision=_text(260)),
        actions=_items(12, time=_MOMENT, quote=_text(200), kind={"type": "string", "enum": list(KINDS)}, task=_text(200),
                       owner={"type": "string", "enum": names + [NOBODY]}, named=_text(60),
                       due=_text(80), how={"type": "string", "enum": list(HOWS)}, confidence={"type": "string", "enum": list(CONFIDENCES)}))


WHOLE_SCHEMA = _object(summary=_text(1200), title=_text(80))


def _opening(what: str, day: date | None, speakers: bool) -> str:
    made = f", recorded on {day:%A}, {day.day} {day:%B %Y}" if day else ""
    said = ("the time it was said, in square brackets, and the name of the person speaking" if speakers
            else "the time it was said, in square brackets. It doesn't say who is speaking")
    return f"Below is {what} of a meeting{made}. Each paragraph starts with {said}."


def outline_prompt(text: str, speakers: bool, day: date | None, part: tuple[int, str, str] | None = None, before: str = "") -> str:
    """What the model is asked about a meeting as a whole, or about one part of a meeting too
    long to read at once: ``part`` is ``(which part, from when, to when)``, and ``before``
    says what the parts before it were about."""
    if part is None:
        opening = _opening("the transcript", day, speakers)
        topics = "the main subjects the meeting went through, in the order they came up: no more than one for every five minutes or so"
        questions = "the questions that were raised and were still open when the meeting ended: nobody answered them, or the matter was left undecided"
        closing = ('"summary": two to four sentences saying what the meeting was for and what came of it.\n'
                   '"title": a title for the meeting in two to seven words: its subject, not its date.')
    else:
        opening = _opening(f"part {part[0]} of the transcript", day, speakers) + f" This part runs from {part[1]} to {part[2]}."
        if before:
            opening += f"\n\nWhat the meeting was about before this part:\n{before}"
        topics = "the main subjects this part went through, in the order they came up: no more than one for every five minutes or so"
        questions = "the questions that were raised in this part and were still open at its end: nobody answered them, or the matter was left undecided"
        closing = '"summary": two or three sentences saying what this part of the meeting was about and what came of it.'
    return f"""{opening}

Read it and write these as JSON:

"topics": {topics}. "time" is the time of the paragraph where the subject starts, and "topic" names it in a few words.
"questions": {questions}. "time" is the time of the paragraph where the question came up, and "question" puts it in one sentence. Leave out questions that were answered, and questions asked for effect. If there are none, leave the list empty.
{closing}

Write only what the transcript says. Copy every time exactly as it is written at the start of a paragraph.

Transcript:

{text}
"""


def detail_prompt(text: str, names: list[str], day: date | None, span: tuple[str, str], about: str = "") -> str:
    """What the model is asked about a stretch of a meeting, from ``span[0]`` to ``span[1]``:
    what was decided in it and who is to do what. ``about`` says what the meeting as a whole
    was about."""
    if names:
        owner = (f'"owner": the person who is to do it, by the name their paragraphs start with: {", ".join(names)}. '
                 f'"{NOBODY}" if it was left open who does it, or if the one to do it is none of them.')
        person = ('- People say "I" and "we" of themselves: the owner of "I\'ll send it" is the person speaking in that paragraph. When they say "we", or '
                  'name somebody with themselves ("Alan and I"), the owner is still the person speaking, and "named" has the name.')
    else:
        owner = f'"owner": always "{NOBODY}", because the transcript doesn\'t say who is speaking.'
        person = '- The transcript doesn\'t say who "I" or "we" is: give a name in "named" only where the quote has one.'
    return f"""{_opening("a stretch of the transcript", day, bool(names))} This stretch runs from {span[0]} to {span[1]}.
{f"{chr(10)}What the whole meeting was about: {about}{chr(10)}" if about else ""}
Find what was decided in this stretch and what is to be done after the meeting, and write them as JSON:

"decisions": what the people settled. "time" is the time of the paragraph where it was settled, and "decision" says it in one sentence. A proposal or an opinion that nobody took up is not a decision, and neither is a task.
"actions": everything in this stretch that sounds like a task for after the meeting, each with what it really is. For each:
  "time": the time of the paragraph the quote is from.
  "quote": the words in which the task is taken on or given: at most 15 words about this one task, copied letter for letter from one paragraph.
  "kind": "task" if a particular person says they will do it, or is asked or told to; "need" if it is only said that it should or must be done, and nobody takes it; "question" if it is only asked or suggested; "not serious" if it is a joke or said in passing; "already done" if it is done already, or done during the meeting itself.
  "task": what is to be done, in a few words starting with a verb, so that it is understood without the transcript.
  {owner}
  "named": a person who is to do it and is called by name in the quote ("Grace, can you", "Alan and I will"): the name as it is written there. "" if the quote has no such name, or only the name of somebody the task is about or for.
  "due": the words that say by when, as they were said ("by Friday", "end of the day tomorrow"); "" if no time was said. Do not work out a date.
  "how": "committed" if the owner said themselves that they will do it, "assigned" if somebody else asked or told them to, "implied" if it only follows from what was said.
  "confidence": "high", "medium" or "low": how sure it is that somebody really took this on or was given it, and that the owner is right.

Rules:
- One sentence can hold tasks for different people: list each by itself, with its own words. List a task once: when somebody is asked to do something and agrees, quote the one who is to do it.
{person}
- Where nothing was decided, or nothing sounds like a task, leave that list empty.
- Copy every time exactly as it is written at the start of a paragraph.

An example, from another meeting. These paragraphs

[12:04] Ada Lovelace: Grace, can you send Alan the budget by Friday while Edsger and I finish the slides this week?
[12:11] Grace Hopper: Sure, I'll get it to him tomorrow morning.
[12:15] Ada Lovelace: Should we tell the printer? I don't know. We need a bigger room, too.

hold these:

{{"time": "12:11", "quote": "I'll get it to him tomorrow morning", "kind": "task", "task": "Send Alan the budget", "owner": "Grace Hopper", "named": "", "due": "tomorrow morning", "how": "committed", "confidence": "high"}}
{{"time": "12:04", "quote": "Edsger and I finish the slides this week", "kind": "task", "task": "Finish the slides", "owner": "Ada Lovelace", "named": "Edsger", "due": "this week", "how": "committed", "confidence": "high"}}
{{"time": "12:15", "quote": "Should we tell the printer", "kind": "question", "task": "Tell the printer", "owner": "nobody", "named": "", "due": "", "how": "implied", "confidence": "low"}}
{{"time": "12:15", "quote": "We need a bigger room", "kind": "need", "task": "Find a bigger room", "owner": "nobody", "named": "", "due": "", "how": "implied", "confidence": "medium"}}

Transcript:

{text}
"""


def whole_prompt(parts: list[dict]) -> str:
    """What the model is asked last about a meeting read in parts: its title and its summary,
    from what each part was about."""
    said = []
    for number, part in enumerate(parts, start=1):
        said.append(f"Part {number} ({part['from']} to {part['to']}): {part['summary']}")
        if part["topics"]:
            said.append("  Subjects: " + "; ".join(topic["text"] for topic in part["topics"]))
    return f"""These are notes on the parts of one long meeting, in order, made from its transcript.

Write as JSON:
"summary": three to five sentences saying what the whole meeting was for and what came of it. Write only what the notes say.
"title": a title for the meeting in two to seven words: its subject, not its date.

Notes:

{chr(10).join(said)}
"""


# ---------------------------------------------------------------------------------------------
# The checks


_TIME = re.compile(r"(?:#(\d{1,2}) )?(?:(\d{1,2}):)?(\d{1,3}):(\d{2})")


def moment(tr: Transcript, said: Any, first: int, last: int) -> int | None:
    """The line a time the model gave is in, among lines ``first`` to ``last`` (the part it
    read): the line that was being said then. None if the transcript has no such moment."""
    found = _TIME.fullmatch(said.strip()) if isinstance(said, str) else None
    if found is None:
        return None
    number, hours, minutes, seconds = (int(x) if x else None for x in found.groups())
    ms = ((hours or 0) * 3600 + minutes * 60 + seconds) * 1000
    lines = [i for i in range(first, last + 1) if number is None or tr.lines[i].number == number]
    if not lines or (number is None and len({tr.lines[i].number for i in lines}) > 1):
        return None  # no such recording here, or it doesn't say which
    # A time is written to the second: the line that starts in that second, or is being said then.
    if not tr.lines[lines[0]].start - 999 <= ms <= max(tr.lines[i].end for i in lines):
        return None
    starts = [i for i in lines if tr.lines[i].start // 1000 == ms // 1000]
    if starts:
        return starts[0]
    return max((i for i in lines if tr.lines[i].start <= ms), key=lambda i: tr.lines[i].start, default=lines[0])


@dataclass
class Found:
    """Where a quote is in the transcript."""

    first: int  # its first word, in the transcript's words
    last: int

    def ms(self, tr: Transcript) -> int:
        line, token = tr.word_at[self.first]
        return tr.lines[line].token_ms[token]

    def text(self, tr: Transcript) -> str:
        """The transcript's own words from the quote's first to its last."""
        (a, i), (b, k) = tr.word_at[self.first], tr.word_at[self.last]
        if a == b:
            said = " ".join(tr.lines[a].tokens[i:k + 1])
        else:
            said = " ".join([" ".join(tr.lines[a].tokens[i:])] + [tr.lines[n].text for n in range(a + 1, b)] + [" ".join(tr.lines[b].tokens[:k + 1])])
        return said.strip(" ,;:-")

    def voice(self, tr: Transcript) -> int | None:
        """Who says it: the voice of most of its words."""
        count: dict[int | None, int] = {}
        for at in range(self.first, self.last + 1):
            voice = tr.lines[tr.word_at[at][0]].voice
            count[voice] = count.get(voice, 0) + 1
        return max(count, key=lambda voice: count[voice])


def find(tr: Transcript, quote: Any, near: int | None, first: int, last: int) -> Found | None:
    """Looks for a quote among the lines within ``NEAR_MS`` of line ``near`` (and among lines
    ``first`` to ``last``): word for word, or failing that with ``LOOSE_SHARE`` of its words in
    order. The place nearest to ``near`` wins. None if it isn't there or ``near`` is no line."""
    wanted = _words(quote) if isinstance(quote, str) else []
    if near is None or len(wanted) < QUOTE_MIN_WORDS:
        return None
    at = tr.lines[near]
    lines = [i for i in range(first, last + 1) if tr.lines[i].rec == at.rec and abs(tr.lines[i].start - at.start) <= NEAR_MS]
    a, b = tr.first_word[lines[0]], tr.first_word[lines[-1] + 1]
    words, n = tr.words, len(wanted)
    aim = tr.first_word[near]
    exact = [i for i in range(a, b - n + 1) if words[i] == wanted[0] and words[i:i + n] == wanted]
    if exact:
        best = min(exact, key=lambda i: abs(i - aim))
        return Found(best, best + n - 1)
    if n < LOOSE_MIN_WORDS:
        return None
    needed, reach, have = math.ceil(LOOSE_SHARE * n), n + max(2, n // 3), set(wanted)
    best_at, best = None, (0, 0)
    for i in range(a, max(a, b - needed) + 1):
        if words[i] not in have:
            continue
        window = words[i:min(i + reach, b)]
        blocks = [m for m in SequenceMatcher(None, wanted, window, autojunk=False).get_matching_blocks() if m.size]
        matched = sum(m.size for m in blocks)
        if matched >= needed and (matched, -abs(i - aim)) > best:
            best, best_at = (matched, -abs(i - aim)), (i + blocks[0].b, i + blocks[-1].b + blocks[-1].size - 1)
    return Found(best_at[0], best_at[1]) if best_at else None


#: Words a model may put where a name was asked for.
_NOT_NAMES = {"i", "me", "we", "us", "you", "they", "them", "he", "she", "him", "her", "everyone", "everybody", "someone", "somebody", "anyone",
              "anybody", "nobody", "none", "all", "team", "speaker", "the", "a", "an", "and", "or", "of"}


def _name_words(name: str) -> list[str]:
    """The words of a name that are names. A voice that has no name yet ("Speaker 2") has none."""
    if _UNNAMED.fullmatch(name.strip().split(" (")[0]):
        return []
    return [word for word in _words(name) if word not in _NOT_NAMES and not word.isdigit() and len(word) > 1]


def _said_in(name: str, words: list[str]) -> bool:
    """Whether a person is named in ``words``: by any word of their name."""
    return any(word in words for word in _name_words(name))


def _called(spoken: str, names: Iterable[str]) -> str | None:
    """Whose name somebody said is, of the people ``names``: the one all of whose spoken words
    are words of their name ("Grace" is Grace Hopper). None if nobody's, or more than one's."""
    said = _name_words(spoken)
    theirs = {_one(name): name for name in names if said and set(said) <= set(_name_words(name))}
    return next(iter(theirs.values())) if len(theirs) == 1 else None


#: Words that ask for a thing to be done, and words in which the speaker takes one on.
_ASKING = ("can you", "could you", "would you", "will you", "do you want to", "you want to", "if you could", "need you to", "want you to",
           "should i", "shall i", "should we", "shall we", "do we want", "who is going to", "who will", "who wants to")
_TAKING = ("i will", "i'll", "i can", "i am going to", "i'm going to", "i'm gonna", "i am gonna", "i could", "i should", "i need to", "i have to",
           "i want to", "i would", "i'd", "let me", "we will", "we'll", "we can", "we are going to", "we're going to", "we need to", "we have to",
           "we should", "and i")


def _only_asks(quote: str) -> bool:
    """Whether a quote asks for something to be done and doesn't say the speaker will do it
    ("can you send it?", "should I ask her?"): whoever says that hasn't taken the task on."""
    said = " " + " ".join(re.findall(r"[a-z']+", quote.lower().replace("’", "'"))) + " "
    return any(f" {phrase} " in said for phrase in _ASKING) and not any(f" {phrase} " in said for phrase in _TAKING)


def _done_to(name: str, words: list[str]) -> bool:
    """Whether a name in a quote is of somebody a thing is done to or for ("talk to Grace"):
    not the one who does it."""
    theirs = _name_words(name)
    at = next((i for i, word in enumerate(words) if word in theirs), None)
    return at is not None and at > 0 and words[at - 1] in ("to", "with", "for", "from", "about", "at")


def check_action(tr: Transcript, raw: dict, first: int, last: int) -> dict | None:
    """One action item as the model wrote it, checked against lines ``first`` to ``last`` of
    the transcript (see the module's opening). None if it says nothing."""
    task = _line(raw.get("task"), 200, tr)
    if not task or raw.get("kind", "task") not in ("task", "need"):
        return None
    near = moment(tr, raw.get("time"), first, last)
    found = find(tr, raw.get("quote"), near, first, last)
    how = raw.get("how") if raw.get("how") in HOWS else "implied"
    confidence = raw.get("confidence") if raw.get("confidence") in CONFIDENCES else "low"
    claimed = raw.get("owner") if raw.get("owner") in tr.people else None
    named = _line(raw.get("named"), 60)
    if raw.get("kind") == "need":
        claimed, named, how = None, "", "implied"  # it was said that it must be done, and nobody took it
    item: dict[str, Any] = {"task": task, "owners": [], "due": None, "rec": None, "ms": None, "quote": _line(raw.get("quote"), 300),
                            "how": how, "confidence": confidence, "status": CHECKED, "note": None}
    if found is None:
        # Nothing to hold it to: it stays where the model put it, if that moment exists.
        if near is not None:
            item.update(rec=tr.lines[near].rec, ms=tr.lines[near].start)
        item.update(status=POSSIBLE, confidence="low",
                    note="The words quoted for this aren't in the transcript at that time." if item["quote"] else "Nothing in the transcript was quoted for this.")
        item["due"] = _due(tr, raw.get("due"), near, first, last)
        return item
    words = tr.words[found.first:found.last + 1]
    speaker = found.voice(tr)
    line = tr.word_at[found.first][0]
    item.update(rec=tr.lines[line].rec, ms=found.ms(tr), quote=found.text(tr))
    item["due"] = _due(tr, raw.get("due"), line, first, last)
    owners: list[dict] = []
    refused = None
    if claimed is not None:
        if speaker in tr.people[claimed] and not _only_asks(item["quote"]):
            owners.append({"voice": speaker})
        elif speaker not in tr.people[claimed] and _said_in(claimed, words) and not _done_to(claimed, words):
            owners.append({"voice": tr.people[claimed][0]})
            how = "assigned" if how == "committed" else how  # it isn't the owner who says so
        else:
            refused = claimed
    if named and _said_in(named, words) and not _done_to(named, words):
        # Somebody named in the quote: one of the speakers, if the name is one of theirs alone.
        theirs = _called(named, tr.people)
        if theirs is None:
            owners.append({"name": named})
        elif not any(owner["voice"] in tr.people[theirs] for owner in owners):
            owners.append({"voice": tr.people[theirs][0]})
    if refused is not None and not owners:
        why = "only asks in the words quoted, and doesn't take it on" if speaker in tr.people[refused] else "doesn't say the words quoted and isn't named in them as the one to do it"
        item.update(status=POSSIBLE, confidence="low", note=_line(f"{refused} {why}.", 300, tr))
    elif how == "implied" and confidence == "high":
        item["confidence"] = "medium"  # nobody said so outright
    item.update(owners=owners, how=how)
    return item


def _line(value: Any, longest: int, tr: Transcript | None = None) -> str:
    """A text of the model's on one line, without spaces around it. With ``tr``, a voice that
    has no name yet is kept in it by its voice (``{{voice:1001}}``, not "Speaker 2"), to be
    called whatever it goes by when the text is shown."""
    text = " ".join(value.split())[:longest].strip() if isinstance(value, str) else ""
    return _UNNAMED.sub(lambda m: next((f"{{{{voice:{voice}}}}}" for voice, name in tr.names.items()
                                        if _UNNAMED.fullmatch(name.split(" (")[0]) and name.split(" (")[0] == m.group(0)), m.group(0)), text) if tr else text


_UNNAMED = re.compile(r"Speaker \d+")
_VOICE = re.compile(r"\{\{voice:(\d+)\}\}")


def _due(tr: Transcript, said: Any, near: int | None, first: int, last: int) -> dict | None:
    """The time something is due as it was said, if those words are in the transcript within
    ``DUE_NEAR_MS`` of line ``near``, and the day that is, if they name one."""
    said = _line(said, 80)
    wanted = _words(said)
    if near is None or not wanted:
        return None
    at = tr.lines[near]
    lines = [i for i in range(first, last + 1) if tr.lines[i].rec == at.rec and abs(tr.lines[i].start - at.start) <= DUE_NEAR_MS]
    words = tr.words[tr.first_word[lines[0]]:tr.first_word[lines[-1] + 1]]
    # The model may put a "by" before the words that were said.
    for tried in (wanted, wanted[1:] if wanted[0] in ("by", "before", "until", "on", "due") else []):
        n = len(tried)
        if n and any(words[i:i + n] == tried for i in range(len(words) - n + 1)):
            day = tr.day(at.rec, at.start)
            when = due_date(said, day) if day else None
            return {"said": said, "date": when.isoformat() if when else None}
    return None


# ---------------------------------------------------------------------------------------------
# The day something is due


_DAYS = {name: i for i, names in enumerate([("monday", "mon"), ("tuesday", "tue", "tues"), ("wednesday", "wed"), ("thursday", "thu", "thur", "thurs"),
                                            ("friday", "fri"), ("saturday",), ("sunday",)]) for name in names}
_MONTHS = {name: i for i, names in enumerate([("january", "jan"), ("february", "feb"), ("march", "mar"), ("april", "apr"), ("may",), ("june", "jun"),
                                              ("july", "jul"), ("august", "aug"), ("september", "sep", "sept"), ("october", "oct"),
                                              ("november", "nov"), ("december", "dec")], start=1) for name in names}
_COUNTS = {"a": 1, "an": 1, "one": 1, "two": 2, "couple": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def due_date(said: str, on: date) -> date | None:
    """The day that words like "by Friday" mean when they are said on ``on``; None where they
    name no day, or none that is sure. A weekday is the next one after ``on`` ("next Friday":
    the one in the week after); a week is over on its Friday and "the beginning of next week"
    is its Monday; a month or a year is over on its last day."""
    text = " ".join(_words(said))
    padded = f" {text} "
    monday = on - timedelta(days=on.weekday())

    def has(*phrases: str) -> bool:
        return any(f" {phrase} " in padded for phrase in phrases)

    def end_of_month(year: int, month: int) -> date:
        return date(year, month, calendar.monthrange(year, month)[1])

    def coming(month: int, day: int, year: int | None = None) -> date | None:
        try:
            if year is not None:
                return date(year, month, day)
            return date(on.year, month, day) if date(on.year, month, day) >= on else date(on.year + 1, month, day)
        except ValueError:
            return None

    # A date: "December 12", "the 12th of December", "12/15".
    months = "|".join(_MONTHS)
    for pattern, order in ((rf"\b({months}) (\d{{1,2}})(?:st|nd|rd|th)?(?: (\d{{4}}))?\b", (1, 2, 3)), (rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({months})(?: (\d{{4}}))?\b", (2, 1, 3))):
        found = re.search(pattern, text)
        if found:
            month, day, year = (found.group(i) for i in order)
            return coming(_MONTHS[month], int(day), int(year) if year else None)
    found = re.search(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}))?(?![\d/])", said)
    if found and 1 <= int(found.group(1)) <= 12:
        return coming(int(found.group(1)), int(found.group(2)), int(found.group(3)) if found.group(3) else None)
    found = re.search(r"\bthe (\d{1,2})(?:st|nd|rd|th)\b", text)
    if found:
        day = int(found.group(1))
        for month_on in (0, 1):
            year, month = (on.year, on.month + month_on) if on.month + month_on <= 12 else (on.year + 1, 1)
            if 1 <= day <= calendar.monthrange(year, month)[1] and date(year, month, day) >= on:
                return date(year, month, day)
        return None
    if has("day after tomorrow"):
        return on + timedelta(days=2)
    if has("tomorrow"):
        return on + timedelta(days=1)
    weekday = next((_DAYS[word] for word in text.split() if word in _DAYS), None)
    if has("next week"):
        if weekday is not None:
            return monday + timedelta(days=7 + weekday)
        if has("beginning of next week", "start of next week", "early next week", "first thing next week"):
            return monday + timedelta(days=7)
        return monday + timedelta(days=9 if has("middle of next week", "mid next week") else 11)
    if weekday is not None:
        if re.search(rf"\bnext ({'|'.join(_DAYS)})\b", text):
            return monday + timedelta(days=7 + weekday)
        return on + timedelta(days=(weekday - on.weekday() - 1) % 7 + 1)
    if has("this week", "end of the week", "end of week", "rest of the week"):
        return max(on, monday + timedelta(days=4))
    found = re.search(rf"\b(?:in|within) (?:the next )?(?:a )?(\d{{1,3}}|{'|'.join(_COUNTS)})(?: of)? (day|week|month)s?\b", text) or \
        re.search(rf"\b(?:a )?(\d{{1,3}}|{'|'.join(_COUNTS)})(?: of)? (day|week|month)s? from (?:now|today)\b", text)
    if found:
        count = int(found.group(1)) if found.group(1).isdigit() else _COUNTS[found.group(1)]
        if found.group(2) == "month":
            year, month = divmod(on.year * 12 + on.month - 1 + count, 12)
            return date(year, month + 1, min(on.day, calendar.monthrange(year, month + 1)[1]))
        return on + timedelta(days=count * (7 if found.group(2) == "week" else 1))
    if has("today", "tonight", "this morning", "this afternoon", "this evening", "end of the day", "end of day", "eod", "close of business", "cob"):
        return on
    if has("next month"):
        return end_of_month(on.year + (on.month == 12), on.month % 12 + 1)
    if has("this month", "end of the month", "end of month", "month end"):
        return end_of_month(on.year, on.month)
    if has("this year", "end of the year", "end of year", "year end"):
        return date(on.year, 12, 31)
    return None


# ---------------------------------------------------------------------------------------------
# Reading a transcript


def make(session: dict, ask: Ask, skip: Iterable[str] = (), progress: Callable[[float, str | None], None] = lambda f, phase=None: None,
         cancelled: Callable[[], bool] = lambda: False, context: int = CONTEXT) -> dict:
    """Has the model read a session's transcript (without the recordings ``skip``) and returns
    its recap, checked: the title and text, the four lists, and in how many parts and
    stretches it was read. ``context`` is the model's, in tokens.

    The model reads the meeting twice. Once as a whole, or in as few parts as its context
    allows, for what the meeting was about: its subjects, the questions open at its end, a
    summary and a title. Then stretch by stretch (``DETAIL_TOKENS``), told what the whole was
    about, for what was decided and who is to do what: asked about a whole hour at once it
    names a few of these and passes over the rest."""
    tr = Transcript(session, skip)
    paras = paragraphs(tr)
    names = list(tr.people)
    day = tr.day(tr.lines[0].rec, 0) if tr.lines else None
    if not paras:
        raise RuntimeError("There is no transcript to read")
    coarse = split(paras, tr, max(context - PROMPT_TOKENS - OUTLINE_REPLY, SMALLEST_TOKENS))
    fine = split(paras, tr, max(min(DETAIL_TOKENS, context - PROMPT_TOKENS - DETAIL_REPLY), SMALLEST_TOKENS))
    steps = len(coarse) + (len(coarse) > 1) + len(fine)
    done = 0

    def step(phase: str) -> None:
        """One more reply is asked for: says which, and how far along that is. A reply counts
        a fifth done when it is asked for, so that the first is not at nothing while it is written."""
        nonlocal done
        if cancelled():
            raise Cancelled()
        progress(min((done + 0.2) / steps, 0.99), phase)
        done += 1

    def read(shown: int, new: int, end: int, one: Callable[[int, int, int, bool], None], depth: int = 0) -> None:
        """Has ``one`` read paragraphs ``shown`` to ``end`` (those from ``new`` on are new; it
        is told whether they are all it was first given), in two halves if its reply doesn't
        fit, each with less to say."""
        try:
            one(shown, new, end, depth == 0)
        except CutShort:
            if end - shown < 2 * SMALLEST_PART or depth >= 3:
                raise
            if cancelled():
                raise Cancelled()
            middle = (max(shown, new) + end) // 2
            back = middle
            while (back > new and tr.lines[paras[back - 1].first].rec == tr.lines[paras[middle].first].rec
                   and tr.lines[paras[middle].first].start - tr.lines[paras[back - 1].first].start <= OVERLAP_MS):
                back -= 1
            read(shown, new, middle, one, depth + 1)
            read(back, middle, end, one, depth + 1)

    def span(shown: int, end: int) -> tuple[int, int, str, str, str]:
        first, last = paras[shown].first, paras[end - 1].last
        return first, last, tr.label(tr.lines[first]), fmt.format_time(tr.lines[last].end), "\n".join(p.text for p in paras[shown:end])

    def as_read(text: str) -> str:
        """A text kept from an earlier reply, to be shown to the model again: the voices in it as the transcript calls them."""
        return _VOICE.sub(lambda m: tr.names.get(int(m.group(1)), "a speaker"), text)

    outlines: list[dict] = []

    def outline(shown: int, new: int, end: int, uncut: bool) -> None:
        first, last, start, stop, text = span(shown, end)
        alone = len(coarse) == 1 and uncut  # the whole meeting at once
        before = "\n".join(f"- {as_read(part['summary'])}" for part in outlines[-4:] if part["summary"])
        reply = ask(outline_prompt(text, bool(names), day, None if alone else (len(outlines) + 1, start, stop), before), OUTLINE_REPLY, outline_schema(alone))
        outlines.append(_outline(tr, reply, first, last, paras[new].first))

    for number, (shown, new, end) in enumerate(coarse, start=1):
        step("Reading the meeting" if len(coarse) == 1 else f"Reading the meeting, part {number} of {len(coarse)}")
        read(shown, new, end, outline)
    title, text = outlines[0]["title"], outlines[0]["summary"]
    if len(outlines) > 1:
        step("Summing up the meeting")
        try:
            reply = ask(as_read(whole_prompt(outlines)), WHOLE_REPLY, WHOLE_SCHEMA)
        except CutShort:
            reply = {}
        reply = reply if isinstance(reply, dict) else {}
        text = _line(reply.get("summary"), 1500, tr) or " ".join(part["summary"] for part in outlines if part["summary"])
        title = _title(reply.get("title"))

    details: list[dict] = []

    def detail(shown: int, new: int, end: int, uncut: bool) -> None:
        first, last, start, stop, said = span(shown, end)
        reply = ask(detail_prompt(said, names, day, (start, stop), as_read(text)), DETAIL_REPLY, detail_schema(names))
        details.append(_detail(tr, reply, first, last))

    for number, (shown, new, end) in enumerate(fine, start=1):
        step("Looking for decisions and action items" + (f", {number} of {len(fine)}" if len(fine) > 1 else ""))
        read(shown, new, end, detail)
    progress(1.0, None)
    return {"title": title, "text": text, **_together(tr, outlines, details), "parts": len(outlines), "stretches": len(details)}


def _title(value: Any) -> str:
    return _line(value, 80).strip(" .\"'")


def _listed(tr: Transcript, reply: Any, key: str, text_key: str, longest: int, first: int, last: int) -> list[dict]:
    """A list of the model's whose entries are a text at a time, each with the moment it
    keeps: the line that time is in, if lines ``first`` to ``last`` have it."""
    out = []
    for raw in reply.get(key) if isinstance(reply, dict) and isinstance(reply.get(key), list) else []:
        text = _line(raw.get(text_key), longest, tr) if isinstance(raw, dict) else ""
        if text:
            line = moment(tr, raw.get("time"), first, last)
            out.append({"text": text, "rec": tr.lines[line].rec if line is not None else None, "ms": tr.lines[line].start if line is not None else None})
    return out


def _outline(tr: Transcript, reply: Any, first: int, last: int, new: int) -> dict:
    """A reply about lines ``first`` to ``last`` as a whole, its times checked. ``new`` is the
    first line that the part before didn't have as well."""
    if not isinstance(reply, dict):
        raise RuntimeError(f"{MODEL_NAME}'s reply wasn't what was asked for")
    return {"title": _title(reply.get("title")), "summary": _line(reply.get("summary"), 1500, tr),
            "topics": _listed(tr, reply, "topics", "topic", 160, first, last), "questions": _listed(tr, reply, "questions", "question", 400, first, last),
            "from": tr.label(tr.lines[first]), "to": fmt.format_time(tr.lines[last].end), "new": (tr.lines[new].rec, tr.lines[new].start)}


def _detail(tr: Transcript, reply: Any, first: int, last: int) -> dict:
    """A reply about the stretch of lines ``first`` to ``last``, each thing in it checked."""
    if not isinstance(reply, dict):
        raise RuntimeError(f"{MODEL_NAME}'s reply wasn't what was asked for")
    actions = []
    for raw in reply.get("actions") if isinstance(reply.get("actions"), list) else []:
        item = check_action(tr, raw, first, last) if isinstance(raw, dict) else None
        if item is not None:
            actions.append(item)
    return {"decisions": _listed(tr, reply, "decisions", "decision", 400, first, last), "actions": actions}


def _alike(a: str, b: str) -> float:
    return SequenceMatcher(None, _words(a), _words(b), autojunk=False).ratio()


def _together(tr: Transcript, outlines: list[dict], details: list[dict]) -> dict:
    """What the parts and the stretches found as one recap's lists, each thing once and in the
    order of the meeting. Two of them both read the minute where one ends and the next begins."""
    order = {rec: i for i, rec in enumerate(tr.rec_ids)}

    def when(item: dict) -> tuple:
        return (order.get(item["rec"], len(order)), item["ms"]) if item["rec"] is not None else (len(order), 0)

    topics: list[dict] = []
    for number, part in enumerate(outlines):
        for topic in part["topics"]:
            # A subject from the minute a part shares with the part before is that part's to name, if it named one there.
            shared = number > 0 and topic["rec"] == part["new"][0] and topic["ms"] is not None and topic["ms"] < part["new"][1]
            if shared and any(t["rec"] == topic["rec"] and t["ms"] is not None and t["ms"] >= topic["ms"] - OVERLAP_MS for t in outlines[number - 1]["topics"]):
                continue
            if topics and (_alike(topics[-1]["text"], topic["text"]) > 0.8 or (topic["rec"] is not None and when(topic) == when(topics[-1]))):
                continue
            topics.append(topic)

    def once(found: list[dict], key: str) -> list[dict]:
        """Everything the parts listed under ``key``: what two of them say alike of about the same time, once."""
        kept: list[dict] = []
        for part in found:
            for item in part[key]:
                if not any(_alike(item["text"], other["text"]) > 0.8 and (item["rec"] is None or other["rec"] is None or (
                        item["rec"] == other["rec"] and abs(item["ms"] - other["ms"]) <= NEAR_MS)) for other in kept):
                    kept.append(item)
        return sorted(kept, key=when)

    actions: list[dict] = []
    for part in details:
        for item in part["actions"]:
            same = next((i for i, other in enumerate(actions) if _same_action(item, other)), None)
            if same is None:
                actions.append(item)
            elif (item["status"] == CHECKED, len(item["owners"])) > (actions[same]["status"] == CHECKED, len(actions[same]["owners"])):
                actions[same] = item
    actions.sort(key=when)
    ids: set[str] = set()
    for item in actions:
        seed = " ".join(_words(item["quote"] if item["status"] == CHECKED else item["task"]))
        name = "a" + hashlib.sha256(seed.encode()).hexdigest()[:8]
        while name in ids:
            name = "a" + hashlib.sha256(name.encode()).hexdigest()[:8]
        ids.add(name)
        item["id"] = name
    # What was "decided" where somebody took a task on is that task, and is listed as it alone.
    decisions = [d for d in once(details, "decisions") if not any(
        d["rec"] is not None and a["rec"] == d["rec"] and abs(a["ms"] - d["ms"]) <= SAME_MS and _alike(a["task"], d["text"]) > 0.25 for a in actions)]
    return {"topics": topics, "decisions": decisions, "questions": once(outlines, "questions"),
            "actions": [{"id": item["id"], **{k: v for k, v in item.items() if k != "id"}} for item in actions]}


def _same_action(a: dict, b: dict) -> bool:
    """Whether two action items are one: the same words quoted at the same moment (two
    stretches read the minute they share), or much the same task at about the same time
    (somebody is asked and agrees). An item whose quote wasn't found is near whatever is
    within the time its quote was looked for."""
    if a["rec"] != b["rec"] or a["rec"] is None:
        return a["rec"] is None and b["rec"] is None and _alike(a["task"], b["task"]) > 0.8
    both = a["status"] == CHECKED and b["status"] == CHECKED
    if both and abs(a["ms"] - b["ms"]) <= SAME_MS / 2 and _alike(a["quote"], b["quote"]) > 0.5:
        return True
    return abs(a["ms"] - b["ms"]) <= (SAME_MS if both else NEAR_MS) and _alike(a["task"], b["task"]) > 0.6


# ---------------------------------------------------------------------------------------------
# What a recap is made from, and whether it still holds


def unfinished(sidecar: dict) -> set[str]:
    """The recordings whose transcript is still the live text of a stream: not read yet."""
    return {rec_id for rec_id, t in (sidecar.get("transcripts") or {}).items() if isinstance(t, dict) and t.get("live")}


def basis(session: dict, skip: Iterable[str] = ()) -> str:
    """Stands for what a recap is made from: every line of the transcript with its times and
    who spoke it. (Not what the speakers are called: a recap keeps them by voice.)"""
    skip = set(skip)
    said = [[rec["id"], [[seg["s"], seg["e"], seg.get("t", ""), voice] for seg, voice in zip(rec.get("transcript") or [], fmt.line_voices(rec))]]
            for rec in session.get("recordings", []) if rec["id"] not in skip]
    return hashlib.sha256(json.dumps(said, ensure_ascii=False).encode()).hexdigest()[:16]


def turns_of(session: dict) -> dict[str, str]:
    """Stands for each recording's speaker turns, as the names found for its voices do
    (``library.turns_key``): a voice is the same voice for as long as this stays the same."""
    return {rec["id"]: hashlib.sha256(json.dumps(fmt.speaker_turns(rec)).encode()).hexdigest()[:16] for rec in session.get("recordings", [])}


def too_little(session: dict, skip: Iterable[str] = ()) -> bool:
    skip = set(skip)
    return sum(len(seg.get("t", "").split()) for rec in session.get("recordings", []) if rec["id"] not in skip
               for seg in rec.get("transcript") or []) < MIN_WORDS


def stored(found: dict, session: dict, skip: Iterable[str], seconds: float) -> dict:
    """What ``make`` found, as it is kept in the sidecar."""
    return {"version": VERSION, "model": MODEL_ID, "at": fmt.now_ms(), "seconds": round(seconds, 1), "parts": found["parts"],
            "stretches": found["stretches"], "basis": basis(session, skip), "turns": turns_of(session), "title": found["title"], "text": found["text"],
            "topics": found["topics"], "decisions": found["decisions"], "questions": found["questions"], "actions": found["actions"]}


def clean(raw: Any) -> dict | None:
    """A recap read from a sidecar, which may have been edited by hand: its well-formed parts,
    or None if it isn't one."""
    if not isinstance(raw, dict) or raw.get("version") != VERSION or not isinstance(raw.get("text"), str) or not isinstance(raw.get("basis"), str):
        return None

    def at(item: dict) -> dict:
        ok = isinstance(item.get("rec"), str) and isinstance(item.get("ms"), int) and not isinstance(item.get("ms"), bool) and 0 <= item["ms"] <= fmt.MAX_MS
        return {"rec": item["rec"] if ok else None, "ms": item["ms"] if ok else None}

    def listed(key: str) -> list[dict]:
        return [{"text": item["text"], **at(item)} for item in (raw.get(key) if isinstance(raw.get(key), list) else [])
                if isinstance(item, dict) and isinstance(item.get("text"), str) and item["text"].strip()]

    actions = []
    for item in _tasks(raw):
        owners = []
        for owner in item.get("owners") if isinstance(item.get("owners"), list) else []:
            if isinstance(owner, dict) and _whole(owner.get("voice"), fmt.VOICE_ID_MAX):
                owners.append({"voice": owner["voice"]})
            elif isinstance(owner, dict) and isinstance(owner.get("name"), str) and owner["name"].strip():
                owners.append({"name": owner["name"].strip()})
        due = item.get("due")
        due = {"said": due["said"], "date": due.get("date") if isinstance(due.get("date"), str) and _iso(due["date"]) else None} \
            if isinstance(due, dict) and isinstance(due.get("said"), str) and due["said"].strip() else None
        actions.append({"id": item["id"] if isinstance(item.get("id"), str) else f"a{len(actions)}", "task": item["task"].strip(), "owners": owners, "due": due,
                        **at(item), "quote": item["quote"] if isinstance(item.get("quote"), str) else "",
                        "how": item.get("how") if item.get("how") in HOWS else "implied",
                        "confidence": item.get("confidence") if item.get("confidence") in CONFIDENCES else "low",
                        "status": CHECKED if item.get("status") == CHECKED else POSSIBLE, "note": item["note"] if isinstance(item.get("note"), str) else None,
                        "done": item["done"] if _whole(item.get("done"), fmt.MAX_MS) and item["done"] > 0 else None})
    number = raw.get("seconds")
    return {"version": VERSION, "model": raw["model"] if isinstance(raw.get("model"), str) else MODEL_ID,
            "at": raw["at"] if _whole(raw.get("at"), fmt.MAX_MS) else 0,
            "seconds": float(number) if isinstance(number, (int, float)) and not isinstance(number, bool) else None,
            "parts": raw["parts"] if _whole(raw.get("parts"), 10_000) else 1, "stretches": raw["stretches"] if _whole(raw.get("stretches"), 10_000) else 1,
            "basis": raw["basis"],
            "turns": {k: v for k, v in raw["turns"].items() if isinstance(v, str)} if isinstance(raw.get("turns"), dict) else {},
            "title": raw["title"].strip() if isinstance(raw.get("title"), str) else "", "text": raw["text"].strip(),
            "topics": listed("topics"), "decisions": listed("decisions"), "questions": listed("questions"), "actions": actions}


def _whole(value: Any, most: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= most


def _tasks(raw: dict) -> list[dict]:
    """The action items of a recap as it is kept that are items at all: those ``clean`` keeps,
    in its order (one without an id of its own goes by its place among them)."""
    return [item for item in (raw.get("actions") if isinstance(raw.get("actions"), list) else [])
            if isinstance(item, dict) and isinstance(item.get("task"), str) and item["task"].strip()]


def marked(raw: Any, action: str, at: int | None) -> dict | None:
    """A sidecar's recap with one of its action items marked as done at ``at`` (ms), or, with
    None, as not done; None if it has no such item. One that is done already keeps the time it
    was first marked, and everything else is left as it is, to the letter."""
    kept = clean(raw)
    if kept is None:
        return None
    out = copy.deepcopy(raw)
    for item, seen in zip(_tasks(out), kept["actions"]):
        if seen["id"] == action:
            if at is None:
                item.pop("done", None)
            elif not seen["done"]:
                item["done"] = at
            return out
    return None


def carried(found: dict, before: Any) -> dict:
    """A recap that is to take another's place, with that one's marks: an action item that was
    marked as done is still done where the new recap has it again. It is the same item where it
    has the same id (the same words quoted) and much the same task, or is what two stretches'
    findings are taken for one by (``_same_action``). The id alone is not enough: items that
    quote the same words are numbered in the order they come, so one found earlier in the new
    recap takes the id another had. An item the new recap doesn't have takes its mark with it."""
    old, new = clean(before), clean(found)
    done = [item for item in old["actions"] if item["done"]] if old else []
    if not done or new is None:
        return found
    out = copy.deepcopy(found)
    for item, seen in zip(_tasks(out), new["actions"]):
        if seen["done"]:
            continue  # it says so itself
        was = (next((o for o in done if o["id"] == seen["id"] and _alike(o["task"], seen["task"]) > 0.6), None)
               or next((o for o in done if _same_action(seen, o)), None))
        if was is not None:
            item["done"] = was["done"]
    return out


def _iso(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


# ---------------------------------------------------------------------------------------------
# A recap as it is shown: with the names the voices go by now


def shown(session: dict, kept: dict) -> dict:
    """A recap (``clean``) for a page or an export: each moment with its recording and its time
    as it is written ("03:12"), each owner with the name the voice goes by now, and each action
    item as one line, as the phone lists them ("Ada Lovelace: send the draft (by Friday)"; one
    marked as done says so before it, as one that is only possible does).

    A voice is the person it was only while its recording has the speaker turns the recap was
    made from: after that the owner is left out, until the recap is made again."""
    names, turns = fmt.voice_names(session), turns_of(session)
    recs = {rec["id"]: rec for rec in session.get("recordings", [])}

    def said(text: str | None) -> str | None:
        """A text with the voices in it called what they go by now."""
        return _VOICE.sub(lambda m: names.get(int(m.group(1)), "a speaker"), text) if text else text

    def at(item: dict) -> dict:
        there = item["rec"] in recs
        return {"recordingId": item["rec"] if there else None, "ms": item["ms"] if there else None,
                "time": fmt.time_label(session, item["rec"], item["ms"]) if there else None}

    actions = []
    for item in kept["actions"]:
        owners = []
        for owner in item["owners"]:
            if "voice" in owner:
                if owner["voice"] in names and kept["turns"].get(item["rec"]) == turns.get(item["rec"]):
                    owners.append({"voice": owner["voice"], "name": names[owner["voice"]]})
            else:
                # Somebody named aloud is one of the speakers, once a voice goes by a name with that word in it and no other voice does.
                theirs = _called(owner["name"], names.values())
                voice = next((voice for voice, name in names.items() if name == theirs), None)
                owners.append({"voice": voice, "name": theirs if voice is not None else owner["name"]})
        owners = [o for i, o in enumerate(owners) if not any(_one(o["name"]) == _one(other["name"]) for other in owners[:i])]
        due = dict(item["due"]) if item["due"] else None
        line = _as_line(said(item["task"]), [o["name"] for o in owners] if item["status"] == CHECKED else [], due, recs.get(item["rec"]))
        text = line if item["status"] == CHECKED else f"Possibly: {line[0].lower() + line[1:] if _plain_word(line) else line}"
        actions.append({"id": item["id"], "task": said(item["task"]), "owners": owners if item["status"] == CHECKED else [], "due": due, **at(item),
                        "quote": item["quote"], "how": item["how"], "confidence": item["confidence"], "status": item["status"], "note": said(item["note"]),
                        "done": item["done"], "text": f"{fmt.DONE}{line}" if item["done"] else text})
    return {"title": said(kept["title"]), "text": said(kept["text"]), "model": kept["model"], "at": kept["at"], "seconds": kept["seconds"],
            "parts": kept["parts"], "stretches": kept["stretches"],
            "topics": [{"text": said(t["text"]), **at(t)} for t in kept["topics"]], "decisions": [{"text": said(d["text"]), **at(d)} for d in kept["decisions"]],
            "actions": actions, "questions": [{"text": said(q["text"]), **at(q)} for q in kept["questions"]]}


def _plain_word(text: str) -> bool:
    """Whether a text starts with an ordinary word in a capital letter ("Send", not "V1" or "API")."""
    first = text.split(" ", 1)[0] if text else ""
    return len(first) > 1 and first[0].isupper() and first[1:].islower()


def _as_line(task: str, owners: list[str], due: dict | None, rec: dict | None) -> str:
    """An action item in one line: "Ada Lovelace: send the draft (by Friday, Dec 11)"."""
    task = task.rstrip(".")
    line = f"{' and '.join(owners)}: {task[0].lower() + task[1:] if _plain_word(task) else task}" if owners else task
    if due:
        when = _iso(due["date"]) if due.get("date") else None
        day = ""
        if when is not None:
            made = datetime.fromtimestamp(int(rec.get("createdAt") or 0) / 1000).year if rec and int(rec.get("createdAt") or 0) > 0 else when.year
            day = f", {when.strftime('%b')} {when.day}" + (f", {when.year}" if when.year != made else "")
        line += f" ({due['said']}{day})"
    return line


def summary_for(session: dict, raw: Any) -> dict | None:
    """The sidecar's recap as session.json's ``summary``, in the phone's shape (SessionJson.kt):
    its text, the topics as ``keyPoints`` and the action items as strings: first those somebody
    has, then those that are nobody's, then, saying so, those that are only possible, and last,
    saying so too, those marked as done. The lists themselves are beside them (``topics``,
    ``decisions``, ``actions`` in the order of the strings, ``questions``), which the app skips.
    None if there is no recap."""
    kept = clean(raw)
    if kept is None:
        return None
    seen = shown(session, kept)
    actions = sorted(seen["actions"], key=lambda item: (bool(item["done"]), item["status"] != CHECKED, not item["owners"]))
    out = {"text": seen["text"], "keyPoints": [t["text"] for t in seen["topics"]], "actionItems": [item["text"] for item in actions]}
    if seen["title"]:
        out["title"] = seen["title"]
    # As the phone marks a summary the desktop's model wrote for it; ``origin`` says it is the desktop's own.
    out.update(basis=kept["basis"], model=f"{kept['model']}@desktop", createdAt=kept["at"], origin=ORIGIN,
               topics=seen["topics"], decisions=seen["decisions"], actions=actions, questions=seen["questions"])
    return out


def without(base: dict) -> None:
    """Takes the desktop's own summary out of a session, leaving what the phone's part of it is."""
    if isinstance(base.get("summary"), dict) and base["summary"].get("origin") == ORIGIN:
        del base["summary"]


def stand_in_title(title: str, sidecar: dict) -> bool:
    """Whether a session's title only stands in for one: the name of the file it was imported
    from, or the date and time (as the phone and the Record page call a new session)."""
    imported = sidecar.get("import")
    if isinstance(imported, dict) and isinstance(imported.get("name"), str) and media.title_of(imported["name"]) == title:
        return True
    words = re.findall(r"[^\W\d_]+", title.casefold())
    return title.strip() in ("", "Untitled") or (any(ch.isdigit() for ch in title) and all(
        word in _DAYS or word in _MONTHS or word in ("am", "pm", "at", "t", "z") for word in words))
