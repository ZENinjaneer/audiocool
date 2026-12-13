"""The hybrid engine's join: one transcript, speaker by speaker, from three models' outputs.

Cohere Transcribe 2.0 writes one stream of words, and writes it best; SE-DiCoW writes each
speaker's words separately, which keeps what is said while someone else is talking; Nemotron 3
Diarization says who speaks when, as each speaker's probability of speaking in every 10 ms frame.
The join takes SE-DiCoW's words where two or more people talk at once and Cohere's everywhere
else, by four rules. They are the rules the hybrid was measured with on AMI (wave 5's experiment
E1: 14.19% word error on the twelve held-out meetings), and this is that experiment's code with
only its inputs changed:

1. Overlap regions are the frames where two or more speakers' probabilities are at least 0.5, as
   stretches of time (not widened), with stretches less than 0.5 s apart made one.
2. Every SE-DiCoW segment that touches a region is kept whole: its words, their times and its speaker.
3. Cohere's words whose midpoint lies inside a kept segment's span are dropped. Every other one is
   kept, and given the speaker whose probability is highest on average over the word's frames.
4. All the words are put in the order they start. Nothing else changes: no case, punctuation or
   spelling.

And a fifth where Pandemonium has transcribed the recording too (``pandemonium_speakers``), from
wave 7's experiment E2, which measured it on the same meetings (17.50 % of words wrong or given to
the wrong speaker on the twelve held-out meetings, against 17.70 % with rule 3's speakers):

5. Each of Cohere's words is given the speaker Pandemonium hears saying it: of Pandemonium's words
   that meet the word's span widened by 0.5 s on each side, the nearest that is the same word gives
   its speaker; if none is, the speaker whose words cover the most of that window; if Pandemonium
   has no word there, rule 3's speaker stands. SE-DiCoW's words keep theirs, and no word, time or
   order changes.

SE-DiCoW writes a segment's words without times of their own, so they share its span in
proportion to their length in characters (as the evaluation's collector did). Speakers are the
diarizer's rows, numbered from 0, in both models' words.
"""

from __future__ import annotations

import bisect
import math
import re
from dataclasses import dataclass, field

import numpy as np

#: Rule 1: a speaker is speaking in a frame where their probability is at least this.
ACTIVE = 0.5
#: Rule 1: overlap regions less than this far apart (seconds) are one.
MERGE_GAP_S = 0.5
#: Rule 5: Pandemonium's words near one of Cohere's are those that meet its span widened by this
#: much (seconds) on each side (E2 chose it on the development meetings, from 0, 0.25 and 0.5).
PANDEMONIUM_WINDOW_S = 0.5
#: Rule 5: a few of Pandemonium's words end long after they start (up to 52 s in AMI's meetings, at
#: most three in one; pandemonium.MAX_WORD_S): when words near a time are looked for, each is taken
#: to end at most this long (seconds) after its start.
PANDEMONIUM_WORD_S = 3.0
_NOT_IN_WORD = re.compile(r"[^a-z0-9']")


@dataclass
class Joined:
    #: The transcript's words, (text, start s, end s, speaker), in the order they start.
    words: list[tuple[str, float, float, int]]
    #: Rule 1's overlap regions, (start s, end s).
    regions: list[tuple[float, float]]
    #: What each word is from, in the order of ``words``: "d" for SE-DiCoW, "c" for Cohere.
    sources: str = ""
    counts: dict = field(default_factory=dict)


def segment_words(start: float, end: float, text: str) -> list[tuple[str, float, float]]:
    """A segment's words, sharing its span in proportion to their length in characters (each
    counted with the space after it), times rounded to the millisecond."""
    tokens = str(text).split()
    if not tokens:
        return []
    total = sum(len(t) + 1 for t in tokens)
    pos, out = 0, []
    for t in tokens:
        w0 = start + (end - start) * pos / total
        pos += len(t) + 1
        out.append((t, round(w0, 3), round(start + (end - start) * pos / total, 3)))
    return out


def overlap_regions(probs: np.ndarray, frame_s: float) -> list[tuple[float, float]]:
    """Rule 1: where two or more speakers are speaking, (start s, end s), merged across gaps under
    MERGE_GAP_S. ``probs`` is speakers x frames, a frame ``frame_s`` long."""
    if probs.ndim != 2 or probs.shape[0] < 2:
        return []
    active = (probs >= ACTIVE).sum(axis=0) >= 2
    runs, i, n = [], 0, active.size
    while i < n:
        if active[i]:
            j = i
            while j < n and active[j]:
                j += 1
            runs.append([max(0.0, i * frame_s), j * frame_s])
            i = j
        else:
            i += 1
    merged: list[list[float]] = []
    for a, b in runs:
        if merged and a - merged[-1][1] < MERGE_GAP_S:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def region_speakers(probs: np.ndarray, frame_s: float, regions: list[tuple[float, float]]) -> list[list[int]]:
    """For each region, the speakers whose probability reaches ACTIVE somewhere in it."""
    out = []
    for a, b in regions:
        f0, f1 = int(round(a / frame_s)), max(int(round(b / frame_s)), int(round(a / frame_s)) + 1)
        out.append([int(k) for k in np.flatnonzero((probs[:, f0:f1] >= ACTIVE).any(axis=1))])
    return out


def _overlap_len(a: float, b: float, spans: list[tuple[float, float]]) -> float:
    return sum(max(0.0, min(b, y) - max(a, x)) for x, y in spans if x < b and y > a)


def _inside(t: float, spans: list[tuple[float, float]]) -> bool:
    return any(x <= t <= y for x, y in spans)


def _union(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def speaker_of(probs: np.ndarray, frame_s: float, start: float, end: float) -> int:
    """Rule 3: the speaker whose probability is highest on average over the frames from the
    word's start to its end (at least one frame)."""
    n = probs.shape[1]
    f0 = min(max(int(math.floor(start / frame_s)), 0), n - 1)
    f1 = min(max(int(math.ceil(end / frame_s)), f0 + 1), n)
    return int(np.argmax(probs[:, f0:f1].mean(axis=1)))


def join(probs: np.ndarray, frame_s: float, segments: list[tuple[int, float, float, str]],
         cohere: list[tuple[str, float, float]]) -> Joined:
    """The four rules. ``probs``: the diarizer's speakers x frames; ``segments``: SE-DiCoW's, each
    (speaker, start s, end s, text); ``cohere``: Cohere's words, (text, start s, end s)."""
    regions = overlap_regions(probs, frame_s)
    kept: list[tuple[float, float]] = []
    words: list[tuple[str, float, float, int]] = []
    segments_kept = 0
    for speaker, start, end, text in segments:
        spoken = segment_words(start, end, text)
        if not spoken:
            continue
        a, b = float(start), float(end)
        touches = _overlap_len(a, b, regions) > 0 if b - a > 0 else _inside(a, regions)
        if touches:
            kept.append((a, b))
            words += [(t, s, e, int(speaker)) for t, s, e in spoken]
            segments_kept += 1
    from_dicow = len(words)
    zone = _union(kept)
    dropped = given = 0
    for text, start, end in cohere:
        text, start, end = str(text), float(start), float(end)
        if not text.strip():
            continue
        given += 1
        if _inside((start + end) / 2, zone):
            dropped += 1
            continue
        if probs.shape[0] == 0:
            # The diarizer heard nobody, so there is nobody to give the word to but one speaker.
            words.append((text, start, end, 0))
        else:
            words.append((text, start, end, speaker_of(probs, frame_s, start, end)))
    tagged = sorted(zip(words, "d" * from_dicow + "c" * (len(words) - from_dicow)), key=lambda x: x[0][1])
    counts = {"seDicowSegments": len(segments), "seDicowSegmentsKept": segments_kept, "seDicowWordsKept": from_dicow,
              "cohereWords": given, "cohereWordsDropped": dropped, "cohereWordsKept": given - dropped,
              "overlapSeconds": round(sum(b - a for a, b in regions), 1), "keptSpanSeconds": round(sum(b - a for a, b in zone), 1)}
    return Joined(words=[w for w, _ in tagged], regions=regions, sources="".join(t for _, t in tagged), counts=counts)


def same_word(text: str) -> str:
    """Rule 5's comparison: lower case, letters, digits and apostrophes only, and "okay" read as
    "ok" (Pandemonium writes "ok" where Cohere and AMI's reference write "okay")."""
    word = _NOT_IN_WORD.sub("", str(text).lower())
    return "ok" if word == "okay" else word


def pandemonium_rows(probs: np.ndarray, frame_s: float, words: list[tuple[str, float, float, int]]) -> dict[int, int]:
    """Which of the diarizer's speakers each of Pandemonium's is: the one whose probability is
    highest on average over that speaker's words (each word's average over its frames, as rule 3
    takes it). Pandemonium runs the same diarizer with the same settings, and on every one of AMI's
    meetings each of its speakers came out as the diarizer's speaker of the same number; this keeps
    the two together where two runs number them differently."""
    n = probs.shape[1]
    totals: dict[int, np.ndarray] = {}
    for _, start, end, speaker in words:
        f0 = min(max(int(math.floor(start / frame_s)), 0), n - 1)
        f1 = min(max(int(math.ceil(end / frame_s)), f0 + 1), n)
        mean = probs[:, f0:f1].mean(axis=1)
        totals[speaker] = totals[speaker] + mean if speaker in totals else mean
    return {speaker: int(np.argmax(total)) for speaker, total in totals.items()}


def _heard(near: list[tuple[str, float, float, int]], starts: list[float], text: str, start: float, end: float) -> int | None:
    """Rule 5 for one of Cohere's words: the speaker Pandemonium hears saying it, or None."""
    a, b = start - PANDEMONIUM_WINDOW_S, end + PANDEMONIUM_WINDOW_S
    found = []
    i = bisect.bisect_left(starts, a - PANDEMONIUM_WORD_S)
    while i < len(near) and near[i][1] <= b:
        if near[i][2] >= a:  # meets the window (a word of no length inside it too)
            found.append(near[i])
        i += 1
    if not found:
        return None
    word = same_word(text)
    if word:
        same = [w for w in found if same_word(w[0]) == word]
        if same:
            middle = (start + end) / 2
            return min(same, key=lambda w: (abs((w[1] + w[2]) / 2 - middle), w[3]))[3]
    cover: dict[int, float] = {}
    for _, s, e, speaker in found:
        cover[speaker] = cover.get(speaker, 0.0) + max(min(e, b) - max(s, a), 1e-3)
    most = max(cover.values())
    return min(speaker for speaker, c in cover.items() if c == most)


def pandemonium_speakers(joined: Joined, probs: np.ndarray, frame_s: float,
                         words: list[tuple[str, float, float, int]]) -> Joined:
    """Rule 5: ``joined`` (``join``'s) with each of Cohere's words given the speaker Pandemonium
    hears saying it. ``words`` are Pandemonium's, (text, start s, end s, speaker), its speakers
    taken to be the diarizer's by ``pandemonium_rows``; blank ones are left out."""
    capped = [(str(t), float(s), min(float(e), float(s) + PANDEMONIUM_WORD_S), int(k)) for t, s, e, k in words if str(t).strip()]
    counts = {**joined.counts, "pandemoniumWords": len(capped), "cohereWordsAskedPandemonium": 0,
              "cohereWordsPandemoniumHeardNothing": 0, "cohereWordsGivenPandemoniumSpeaker": 0}
    if probs.ndim != 2 or probs.shape[0] == 0 or not capped:
        return Joined(words=list(joined.words), regions=joined.regions, sources=joined.sources, counts=counts)
    rows = pandemonium_rows(probs, frame_s, capped)
    near = sorted(((t, s, e, rows[k]) for t, s, e, k in capped), key=lambda w: w[1])
    starts = [w[1] for w in near]
    out = []
    for (text, start, end, speaker), source in zip(joined.words, joined.sources):
        if source == "c":
            counts["cohereWordsAskedPandemonium"] += 1
            heard = _heard(near, starts, text, start, end)
            if heard is None:
                counts["cohereWordsPandemoniumHeardNothing"] += 1
            elif heard != speaker:
                counts["cohereWordsGivenPandemoniumSpeaker"] += 1
                speaker = heard
        out.append((text, start, end, speaker))
    return Joined(words=out, regions=joined.regions, sources=joined.sources, counts=counts)


def line_words(segments: list[dict]) -> list[tuple[str, float, float]]:
    """The words of transcript lines with their times in seconds: each word's own where the line
    has them (``w``, and ``we`` for the ends), otherwise its share of the line in proportion to
    its length in characters. (The evaluation took Cohere's words from its lines this way.)"""
    words: list[tuple[str, float, float]] = []
    for seg in segments:
        tokens = seg["t"].split(" ")
        if "w" in seg and len(seg["w"]) == len(tokens):
            ends = seg.get("we") or seg["w"][1:] + [seg["e"] - seg["s"]]
            words.extend((t, (seg["s"] + a) / 1000, (seg["s"] + b) / 1000) for t, a, b in zip(tokens, seg["w"], ends))
        else:
            total, pos = sum(len(t) + 1 for t in tokens) or 1, 0
            for t in tokens:
                a = seg["s"] + (seg["e"] - seg["s"]) * pos / total
                pos += len(t) + 1
                words.append((t, a / 1000, (seg["s"] + (seg["e"] - seg["s"]) * pos / total) / 1000))
    return words
