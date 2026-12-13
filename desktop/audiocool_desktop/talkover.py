"""Where somebody starts to speak while somebody else is speaking: the facts of it, for a reader
to judge.

People in a meeting talk at once all the time, and most of it is nothing: "mm-hmm" and "yeah"
while somebody speaks, two people starting together after a silence, somebody coming in on the
last word of a sentence that is ending. What is left is somebody starting while somebody else is
in the middle of speaking. Sometimes that is called for and sometimes it isn't; which, the words
say, and only a person can tell. So this finds the places and says what happened there in figures,
and the page shows both people's words at each, without a word about whether it was right.

From a recording's speaker turns (who speaks when, two voices at once where both do), the words
with their speakers, and, where there is one, the sound's level:

- **A voice's speech** is its turns with gaps of up to ``Rules.join_ms`` closed, as stretches.
- **An event**: voice B starts a stretch while voice A is speaking, A having started at least
  ``Rules.near_ms`` before (two people who start within that of each other started together:
  neither came in over the other), and A goes on speaking at least ``Rules.after_ms`` past B's
  start (B came in mid-sentence, not on its last word). Where several are speaking, A is the one
  who has been speaking longest. Left out: a stretch of B's whose every word is a backchannel
  ("yeah", "mm-hmm", "right": ``BACKCHANNEL``), which says "go on" and doesn't ask for the floor,
  and a stretch with no words of B's at all (a laugh, a cough, or words the transcript lacks: what
  it was can't be told).
- **What came of it** (``outcome``): ``"took"`` where A stopped within ``Rules.stop_ms`` of B's
  start and B went on at least ``Rules.on_ms`` after; ``"tried"`` where B stopped within
  ``Rules.stop_ms`` and A went on at least ``Rules.on_ms`` after; ``"both"`` where neither: both
  went on, or both stopped.
- **How loud** (``usualDb``, ``otherDb``), where the level of the sound is given: B's level while
  both spoke, against B's own usual level when speaking alone, and against A's level in the
  moments just before B started, in dB. One microphone hears the two together, so B's own level is
  estimated: the power of the sound while both speak, less A's power just before, which takes A to
  have gone on as loud as before. Where A got louder too, that shows as B's. B's usual level is
  measured at the same microphone, so it allows for where B sits; the comparison with A doesn't,
  and somebody nearer the microphone sounds louder than somebody further away who speaks as
  loud. Where the overlap is too short to measure, or the sound didn't rise when B came in (B's
  share can't be told from A's), there is no figure.

``find`` does it; ``Rules`` holds the thresholds, which were chosen on the development meetings of
two open corpora, AMI's and ICSI's (docs/EVALUATION.md, "Talking at once"). ``inputs`` takes what
``find`` needs from a recording of a session, whichever way its speakers were told apart; the
desktop keeps what ``find`` found in the session's sidecar (``key`` says which inputs it was found
in), and ``marks`` puts it in the transcript with both people's words. A place it can't put there,
where one of the two has no words near the moment, is neither counted nor marked
(Entry.talkover_events).
"""

from __future__ import annotations

import hashlib
import json
import re
from bisect import bisect_left, bisect_right
from dataclasses import asdict, dataclass
from typing import Any, Callable, Iterable, Mapping, Sequence

import numpy as np

from . import sessionfmt as fmt
from . import turns as turnsmod

#: The version of the definitions: what was found by another is found again.
VERSION = 1
#: The level of the sound is measured on a grid this fine (ms): channels.levels' own.
GRID_MS = 100
#: Words that say "go on" and don't take the floor. A stretch of speech made of these alone is
#: a backchannel. Chosen from the words of the backchannels marked in AMI's development meetings
#: (its dialogue acts' "bck"), with the spellings speech models write them in.
BACKCHANNEL = frozenset({
    "yeah", "yes", "yep", "yup", "yea", "ya", "mm", "mmm", "mhm", "mm-hmm", "mmhmm", "mhmm", "hmm", "hm", "uh-huh", "uh-hu", "uhhuh",
    "uh", "um", "er", "erm", "eh", "ah", "oh", "okay", "ok", "kay", "'kay", "alright", "right", "sure",
})
#: Two words that are one backchannel.
BACKCHANNEL_PAIRS = frozenset({("all", "right"), ("of", "course"), ("i", "see"), ("mm", "hmm"), ("uh", "huh")})
#: B's words are those that lie within a stretch of B's speech, or this near its ends (ms): the
#: words' times and the turns' come from different models and are a little apart.
WORDS_NEAR_MS = 250
#: For the level, a voice speaks where its turns are, gaps of up to this (ms) closed: its pauses
#: are not its level (turns.JOIN_MS).
LEVEL_JOIN_MS = 300


@dataclass(frozen=True)
class Rules:
    """The thresholds of the module's definitions (ms, dB)."""

    join_ms: int = 1000
    near_ms: int = 300
    after_ms: int = 200
    stop_ms: int = 2000
    on_ms: int = 1000
    #: The level is measured where both spoke for at least this long...
    measure_ms: int = 300
    #: ...against A's level over the moments, up to this long, just before B started, in which A
    #: spoke alone...
    before_ms: int = 3000
    #: ...and B's figure is given only where the sound rose by at least this much when B came in.
    rise_db: float = 0.5
    #: B is louder than usual where B's level while both spoke is this far above it: on AMI's
    #: headsets, about what a person's level when speaking alone stays under nine times in ten.
    louder_db: float = 6.0


RULES = Rules()


def stretches(turns: Iterable[Sequence], join_ms: int = RULES.join_ms) -> dict[int, list[tuple[int, int]]]:
    """Each voice's speech, ``{voice: [(start ms, end ms), ...]}`` in order: its turns, those no
    more than ``join_ms`` apart joined."""
    by_voice: dict[int, list[tuple[int, int]]] = {}
    for start, end, voice in turns:
        if end > start:
            by_voice.setdefault(int(voice), []).append((int(start), int(end)))
    out: dict[int, list[tuple[int, int]]] = {}
    for voice, spans in by_voice.items():
        merged: list[list[int]] = []
        for start, end in sorted(spans):
            if merged and start <= merged[-1][1] + join_ms:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        out[voice] = [(start, end) for start, end in merged]
    return out


def _token(word: str) -> str:
    return re.sub(r"[^\w'\-]", "", word.casefold()).strip("-")


def is_backchannel(texts: Sequence[str]) -> bool:
    """Whether words are a backchannel alone: every one of them is (``BACKCHANNEL``), or a pair
    of them is one (``BACKCHANNEL_PAIRS``). No words are none."""
    tokens = [t for t in (_token(w) for text in texts for w in text.split()) if t]
    if not tokens:
        return False
    i = 0
    while i < len(tokens):
        if i + 1 < len(tokens) and (tokens[i], tokens[i + 1]) in BACKCHANNEL_PAIRS:
            i += 2
        elif tokens[i] in BACKCHANNEL:
            i += 1
        else:
            return False
    return True


class _Levels:
    """The sound's level on the grid, as power, with what each voice spoke alone."""

    def __init__(self, db: np.ndarray, speech: dict[int, list[tuple[int, int]]], rules: Rules):
        self.power = np.power(10.0, np.asarray(db, dtype=np.float64) / 10)
        cells = len(self.power)
        self.rules = rules
        self.speaking: dict[int, np.ndarray] = {}
        count = np.zeros(cells, np.int32)
        for voice, spans in speech.items():
            # A cell is a voice's where at least half of it is the voice's speech.
            mine = np.zeros(cells + 1, np.float64)
            for start, end in spans:
                a, b = start / GRID_MS, end / GRID_MS
                first, last = int(a), int(b)
                if first >= cells:
                    continue
                if first == last:
                    mine[first] += b - a
                    continue
                mine[first] += first + 1 - a
                mine[first + 1:min(last, cells)] += 1
                if last < cells:
                    mine[last] += b - last
            self.speaking[voice] = mine[:cells] >= 0.5
            count += self.speaking[voice]
        self.alone = {voice: flags & (count == 1) for voice, flags in self.speaking.items()}
        # The sound's background, as channels.background has it: what nobody's speech is above.
        self.noise = float(np.quantile(self.power, 0.05)) if cells else 0.0
        self.usual = {voice: self._usual(voice) for voice in self.alone}

    def _usual(self, voice: int) -> float | None:
        """A voice's usual power when it speaks alone: the median of the power of its stretches
        alone (of three cells or more), the background taken off."""
        runs, start = [], None
        for k, flag in enumerate(np.append(self.alone[voice], False)):
            if flag and start is None:
                start = k
            elif not flag and start is not None:
                if k - start >= 3:
                    runs.append(float(self.power[start:k].mean()))
                start = None
        if not runs:
            return None
        own = float(np.median(runs)) - self.noise
        return own if own > 0 else None

    def figures(self, by: int, over: int, start: int, end: int) -> tuple[float | None, float | None]:
        """B's level while both spoke, ``(start, end)``, against B's usual level and against A's
        just before, in dB; None for each that can't be told."""
        rules = self.rules
        cells = len(self.power)
        first, last = -(-start // GRID_MS), min(end // GRID_MS, cells)
        if (last - first) * GRID_MS < rules.measure_ms:
            return None, None
        both = np.arange(first, last)
        both = both[self.speaking[by][both] & self.speaking[over][both]]
        if len(both) * GRID_MS < rules.measure_ms:
            return None, None
        back = max(start // GRID_MS - rules.before_ms // GRID_MS, 0)
        before = np.arange(back, min(start // GRID_MS, cells))
        before = before[self.alone[over][before]] if len(before) else before
        if len(before) < 2:
            return None, None
        other = float(self.power[before].mean())
        mixed = float(self.power[both].mean())
        if mixed < other * 10 ** (rules.rise_db / 10):
            return None, None
        own = mixed - other  # what B adds to the sound, A taken to go on as before
        usual = self.usual.get(by)
        return (float(round(10 * np.log10(own / usual), 1)) if usual else None,
                float(round(10 * np.log10(own / max(other - self.noise, 1e-12)), 1)))


def find(turns: Iterable[Sequence], words: Iterable[Sequence], level: np.ndarray | None = None, rules: Rules = RULES,
         backchannel: Callable[[list[Sequence]], bool] | None = None) -> list[dict]:
    """The events of a recording, in order of their start::

        [{"s": 61200, "e": 62400, "by": 1001, "over": 1000, "aEnd": 62400, "bEnd": 70100,
          "outcome": "took", "usualDb": 4.2, "otherDb": -1.5}, ...]

    ``s`` is where B (``by``) started while A (``over``) was speaking, ``e`` where the first of
    them stopped; ``aEnd`` and ``bEnd`` where each stopped speaking, a pause of up to
    ``Rules.join_ms`` not taken for an end. ``usualDb`` and ``otherDb`` are B's level while both
    spoke against B's usual level and against A's just before (None where it can't be told, and
    always without ``level``).

    ``turns`` are ``(start ms, end ms, voice)``, two voices' overlapping where both spoke;
    ``words`` are ``(start ms, end ms, voice, text, ...)``; ``level`` is the sound's level in dB
    for each ``GRID_MS`` of it (channels.levels, one channel). ``backchannel`` says whether a
    stretch's words (as given) are a backchannel; by default, ``is_backchannel`` of their text.
    """
    turns = list(turns)
    speech = stretches(turns, rules.join_ms)
    starts = {voice: [s for s, _ in spans] for voice, spans in speech.items()}
    said: dict[int, list[Sequence]] = {}
    for word in sorted(words, key=lambda w: (w[0], w[1])):
        said.setdefault(int(word[2]), []).append(word)
    said_starts = {voice: [w[0] for w in ws] for voice, ws in said.items()}
    levels = _Levels(level, stretches(turns, LEVEL_JOIN_MS), rules) if level is not None and len(level) else None
    test = backchannel or (lambda ws: is_backchannel([w[3] for w in ws]))
    found = []
    for by, spans in speech.items():
        for j, (start, end) in enumerate(spans):
            over = None
            for voice, theirs in speech.items():
                if voice == by:
                    continue
                i = bisect_right(starts[voice], start) - 1
                if i < 0:
                    continue
                a_start, a_end = theirs[i]
                if a_start <= start - rules.near_ms and a_end >= start + rules.after_ms and (over is None or a_start < over[1]):
                    over = (voice, a_start, a_end)
            if over is None:
                continue
            # B's words: those within the stretch, or near its ends.
            mine, at = said.get(by, []), said_starts.get(by, [])
            near = [w for w in mine[bisect_left(at, start - WORDS_NEAR_MS):bisect_left(at, end + WORDS_NEAR_MS)]]
            if not near or test(near):
                continue
            voice, a_start, a_end = over
            if a_end - start <= rules.stop_ms and end - a_end >= rules.on_ms:
                outcome = "took"
            elif end - start <= rules.stop_ms and a_end - end >= rules.on_ms:
                outcome = "tried"
            else:
                outcome = "both"
            usual_db, other_db = levels.figures(by, voice, start, min(a_end, end)) if levels is not None else (None, None)
            found.append({"s": start, "e": min(a_end, end), "by": by, "over": voice, "aEnd": a_end, "bEnd": end,
                          "outcome": outcome, "usualDb": usual_db, "otherDb": other_db})
    found.sort(key=lambda event: (event["s"], event["by"]))
    return found


OUTCOMES = ("took", "tried", "both")


def louder(event: Mapping, rules: Rules = RULES) -> bool | None:
    """Whether B was louder than B's usual while both spoke (``Rules.louder_db`` or more above
    it); None where that couldn't be told."""
    usual = event.get("usualDb")
    return None if usual is None else bool(usual >= rules.louder_db)


def _heard_as(lines: list[dict], machine: list[int | None], owned: dict | None, heard: dict | None) -> dict[int, int] | None:
    """Which of a transcript's voices each voice a model heard is (``heard``: the sidecar's,
    Entry.audio_turns), as the voices were numbered when the transcript was made; ``machine`` is
    the machine's voice for each line. None where the turns are not the transcript's (``owned``),
    or don't fit it any more. A voice heard that has no line has no voice here.

    - The model the transcript's speakers were made from (``speakersFrom``): its turns put onto
      the lines again say which voice each line had (turns.heard_lines and turns.heard_as, as
      stats.py has them).
    - The transcript's own model, where the speakers are its own (the hybrid, which keeps its
      diarizer's turns): it numbers the voices of its turns as those of its lines, 0, 1, 2... in
      the order of their first line (Result.line_voices), and a voice with turns and no lines
      after them (engines/hybrid.py ``voice_numbers``); the desktop gave the lines' voices their
      ids in that order (Library._new_voice_ids)."""
    if not isinstance(heard, dict) or not isinstance(owned, dict) or not isinstance(heard.get("model"), str):
        return None
    if owned.get("speakersFrom") is not None:
        if heard["model"] != owned["speakersFrom"]:
            return None
        who = turnsmod.heard_lines(heard.get("turns"), lines)
        return None if who is None else turnsmod.heard_as(who, machine)
    if heard["model"] == owned.get("model"):
        order: list[int] = []
        for voice in machine:
            if voice is not None and voice not in order:
                order.append(voice)
        return dict(enumerate(order))
    return None


def inputs(rec: dict, owned: dict | None = None, heard: dict | None = None, corrected: Mapping[int, int | None] | None = None,
           same: Mapping[int, int] | None = None) -> tuple[list[tuple[int, int, int]], list[tuple[int, int, int, str]]] | None:
    """What a recording's events are found in: its speaker turns ``(start ms, end ms, voice)``
    and its words ``(start ms, end ms, voice, text)``, with the session's voices. None for a
    recording with no transcript, or none whose lines have a voice, or whose transcript is the
    live text of a stream.

    The words are those of the transcript's lines that have a voice, a line without word timing
    being one word. The turns, where two people speak at once, have both:

    - the turns a model that tells voices apart heard in the sound (``heard``: the sidecar's,
      Entry.audio_turns), where they are the transcript's (``owned``, the desktop's transcript:
      its own model's, or the model's its speakers were made from), each voice heard being the
      transcript's voice it was numbered as (``_heard_as``). A line a person said somebody else
      said (``corrected``: its number, with the voice the machine had for it) is not the time of
      the voice the machine had: every such line's time is taken out of that voice's turns
      first, and then every such line's words are turns of the voice it has now, and the words
      of the machine's voice's own lines that lie in that time are its turns again;
    - else, for a transcript the desktop made speaker by speaker, its words, each a turn;
    - else the recording's own turns (the phone's, which follow the sound).

    A voice with no line in the transcript is in no turn: somebody heard and never written down
    (a laugh, a cough, words no model wrote) neither speaks over anybody nor is spoken over.
    ``same`` gives a voice the voice it is to be taken for, the voices of one person as one
    (Entry.talkover_inputs): one person heard as two voices speaks on, and doesn't come in on
    themselves or stop for themselves."""
    lines = rec.get("transcript") or []
    if not lines or (owned or {}).get("live"):
        return None
    voice_of = fmt.line_voices(rec)
    if not any(voice is not None for voice in voice_of):
        return None
    corrected = {number: was for number, was in (corrected or {}).items() if 0 <= number < len(lines)}
    found, spans, timed = turnsmod.words_of(lines)
    words: list[tuple[int, int, int, str]] = []
    line_of: list[int] = []
    for number, ((first, last), is_timed) in enumerate(zip(spans, timed)):
        voice = voice_of[number]
        if voice is None:
            continue
        texts = lines[number]["t"].strip().split(" ") if is_timed else [lines[number]["t"].strip()]
        for (_, start, end), text in zip(found[first:last], texts):
            if text:
                words.append((int(start), int(max(end, start + 1)), voice, text))
                line_of.append(number)
    # The machine's voice for each line: the line's own, but where a person said otherwise.
    machine = [corrected[number] if number in corrected else voice for number, voice in enumerate(voice_of)]
    voice_for = _heard_as(lines, machine, owned, heard)
    model_turns = fmt.speaker_turns({"speakers": heard.get("turns")}) if voice_for else []
    one = same or {}
    if model_turns:
        holes: dict[int, list[tuple[int, int]]] = {}
        for number, was in corrected.items():
            now = voice_of[number]
            if was is not None and (now is None or one.get(now, now) != one.get(was, was)):
                holes.setdefault(was, []).append((lines[number]["s"], lines[number]["e"]))
        # First every corrected line's time out of the voice the machine had for it (where the
        # line is somebody else's now: as stats.py has it)...
        turns = [(a, b, voice) for start, end, number in model_turns if (voice := voice_for.get(number)) is not None
                 for a, b in turnsmod.without((start, end), holes.get(voice, []))]
        # ...then the words of each such line as the voice's it has now, and those of the
        # machine's voice's own lines in that time as still its.
        turns += [(w[0], w[1], w[2]) for w, number in zip(words, line_of)
                  if number in corrected or any(a < w[1] and w[0] < b for a, b in holes.get(w[2], ()))]
        turns.sort()
    elif fmt.own_turns(rec) is not None:
        turns = [(start, end, voice) for start, end, voice, _ in words]
    else:
        turns = [(start, end, voice) for start, end, voice in fmt.speaker_turns(rec) if end > start]
    lined = {voice for voice in voice_of if voice is not None}
    turns = [turn for turn in turns if turn[2] in lined]
    if one:
        turns = [(start, end, one.get(voice, voice)) for start, end, voice in turns]
        words = [(start, end, one.get(voice, voice), text) for start, end, voice, text in words]
    return turns, words


def key(turns: Sequence, words: Sequence, sound: str | None, same: Mapping[int, int] | None = None) -> str:
    """Stands for what a recording's events were found in: its turns and words (``inputs``), the
    sound whose level was measured (None: none was), which voices were taken for one (``same``)
    and the definitions. Events found in other inputs than a recording's own by now are found
    again."""
    taken = sorted([int(voice), int(as_voice)] for voice, as_voice in (same or {}).items() if voice != as_voice)
    blob = json.dumps([VERSION, asdict(RULES), [list(t) for t in turns], [list(w) for w in words], sound, *([taken] if taken else [])],
                      separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def mono(db: np.ndarray) -> np.ndarray:
    """One track of the level of a sound from each of its channels' (channels.levels): the
    channels' power together, in dB."""
    db = np.asarray(db, dtype=np.float64)
    if db.ndim == 1:
        return db
    return 10 * np.log10(np.maximum(np.mean(np.power(10.0, db / 10), axis=0), 1e-30))


def clean(raw: Any) -> list[dict]:
    """The events of a record kept in a sidecar, those that are well formed (it may be edited by
    hand, or be a newer version's)."""
    out = []
    for event in raw if isinstance(raw, list) else []:
        if not isinstance(event, dict) or event.get("outcome") not in OUTCOMES:
            continue
        if not all(type(event.get(k)) is int and event[k] >= 0 for k in ("s", "e", "aEnd", "bEnd", "by", "over")):
            continue
        if not all(event.get(k) is None or (isinstance(event[k], (int, float)) and not isinstance(event[k], bool) and np.isfinite(event[k]))
                   for k in ("usualDb", "otherDb")):
            continue
        out.append({k: event.get(k) for k in ("s", "e", "by", "over", "aEnd", "bEnd", "outcome", "usualDb", "otherDb")})
    return out


#: In the transcript, an event shows the words of the person who was speaking from up to this
#: long (ms) before the other came in to as long after, and the other's from then as long.
SAID_MS = 3000
#: At most this many words of each, on each side.
SAID_WORDS = 16


def marks(lines: list[dict], voice_of: Sequence[int | None], events: Iterable[Mapping]) -> list[dict]:
    """Where events are in a transcript, with what both people said then::

        [{**event, "line": 14, "overLine": 12, "overBefore": "so what we need to do is", "overAfter": "move the",
          "byWords": "no wait I think we agreed"}, ...]

    ``line`` is the line in which B came in, ``overLine`` A's line then; ``overBefore`` and
    ``overAfter`` are A's words before and after the moment B came in (within ``SAID_MS``), and
    ``byWords`` B's from then on. An event none of whose words are in the transcript any more is
    left out."""
    found, spans, timed = turnsmod.words_of(lines)
    said: dict[int, list[tuple[int, int, str, int]]] = {}
    for number, ((first, last), is_timed) in enumerate(zip(spans, timed)):
        voice = voice_of[number] if number < len(voice_of) else None
        if voice is None:
            continue
        texts = lines[number]["t"].strip().split(" ") if is_timed else [lines[number]["t"].strip()]
        for (_, start, end), text in zip(found[first:last], texts):
            if text:
                said.setdefault(voice, []).append((start, end, text, number))
    for words in said.values():
        words.sort()
    starts = {voice: [w[0] for w in words] for voice, words in said.items()}
    out = []
    for event in events:
        mine, theirs = said.get(event["by"]), said.get(event["over"])
        if not mine or not theirs:
            continue
        at = event["s"]
        first = bisect_left(starts[event["by"]], at - WORDS_NEAR_MS)
        by_words = [w for w in mine[first:first + SAID_WORDS] if w[0] < at + SAID_MS]
        if not by_words:
            continue
        a_starts = starts[event["over"]]
        before = theirs[bisect_left(a_starts, at - SAID_MS):bisect_left(a_starts, at)][-SAID_WORDS:]
        after = [w for w in theirs[bisect_left(a_starts, at):][:SAID_WORDS] if w[0] < min(event["aEnd"], at + SAID_MS)]
        if not before and not after:
            continue
        out.append({**event, "line": by_words[0][3], "overLine": (before or after)[-1 if before else 0][3],
                    "overBefore": " ".join(w[2] for w in before), "overAfter": " ".join(w[2] for w in after),
                    "byWords": " ".join(w[2] for w in by_words)})
    return out
