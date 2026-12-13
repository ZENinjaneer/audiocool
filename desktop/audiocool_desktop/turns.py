"""Speaker turns that didn't come with the transcript, put onto its lines.

A model such as Qwen3-ASR writes the words and doesn't say who spoke them. Who spoke when can
come from elsewhere: from a model that tells voices apart, run on the same audio for its turns
alone (``by_voice``), or from the marks on a recorded meeting's screen (``screenread.speakers``).
Either way every word of the transcript goes to whoever was speaking when it was said, and a line
is cut where that changes, so that a line is one speaker's, as the lines of a speaker-by-speaker
model are.
"""

from __future__ import annotations

from bisect import bisect_left
from typing import Any, Sequence

#: A word that no turn covers goes to the voice of a turn that ends or starts this near it (ms).
NEAR_MS = 1000
#: Turns of one voice closer together than this are kept as one turn.
JOIN_MS = 300
#: A line nobody was heard saying is the voice's whose lines are on both sides of it, this near.
BESIDE_MS = 2000


def words_of(segments: list[dict]) -> tuple[list[list], list[tuple[int, int]], list[bool]]:
    """Every word of a transcript with its times, ``[line number, start ms, end ms]``; for each
    line, where its words are in that list; and whether the line has word timing. A line
    without it counts as one word, from its start to its end."""
    words: list[list] = []
    spans: list[tuple[int, int]] = []
    timed: list[bool] = []
    for number, seg in enumerate(segments):
        texts = seg["t"].strip().split(" ") if seg["t"].strip() else []
        first = len(words)
        timed.append(bool(texts) and seg.get("w") is not None and len(seg["w"]) == len(texts))
        if timed[-1]:
            starts = [seg["s"] + offset for offset in seg["w"]]
            ends = [seg["s"] + offset for offset in seg["we"]] if seg.get("we") is not None else starts[1:] + [seg["e"]]
            words += [[number, a, max(b, a)] for a, b in zip(starts, ends)]
        else:
            words.append([number, seg["s"], seg["e"]])
        spans.append((first, len(words)))
    return words, spans, timed


def cut(segments: list[dict], words: list[list], spans: list[tuple[int, int]], timed: list[bool], owners: list[int]) -> tuple[list[dict], list[int]]:
    """The lines again, cut where the owner of their words changes, and the owner of each.
    ``owners`` has one number for each word (-1: nobody). A word that is nobody's goes with the
    words before it in its line, or after; a whole line that is nobody's goes to the owner of
    the lines beside it, where that is one owner (``settle``), and is otherwise left nobody's."""
    owners = list(owners)
    for first, last in spans:
        for i in range(first + 1, last):
            if owners[i] == -1:
                owners[i] = owners[i - 1]
        for i in range(last - 2, first - 1, -1):
            if owners[i] == -1:
                owners[i] = owners[i + 1]
    lines, who = [], []
    for number, (seg, (first, last)) in enumerate(zip(segments, spans)):
        if not timed[number]:
            lines.append(dict(seg))
            who.append(owners[first])
            continue
        texts = seg["t"].strip().split(" ")
        cuts = [first] + [i for i in range(first + 1, last) if owners[i] != owners[i - 1]] + [last]
        for a, b in zip(cuts, cuts[1:]):
            start = seg["s"] if a == first else words[a][1]
            end = seg["e"] if b == last else max(words[b - 1][2], start)
            piece = {k: v for k, v in seg.items() if k not in ("w", "we")}
            piece.update(s=start, e=end, t=" ".join(texts[a - first:b - first]), w=[min(words[i][1], end) - start for i in range(a, b)])
            if seg.get("we") is not None:
                piece["we"] = [min(max(words[i][2], words[i][1]), end) - start for i in range(a, b)]
            lines.append(piece)
            who.append(owners[a])
    return lines, settle(lines, who)


def settle(lines: list[dict], who: list[int]) -> list[int]:
    """Whose each line is, the lines that are nobody's (-1) looked at once more. A model that
    writes words hears some that a model that tells voices apart doesn't: a word under the
    breath, a noise taken for one. Such a line between two lines of one voice, each within
    ``BESIDE_MS`` of it, is that voice's. Any other stays nobody's: it is not a speaker."""
    out = list(who)
    i = 0
    while i < len(who):
        if who[i] != -1:
            i += 1
            continue
        last = i
        while last + 1 < len(who) and who[last + 1] == -1:
            last += 1
        # Lines i to last are nobody's. They are the voice's that has the line before them and
        # the line after, if every one of them is that near to both.
        if (i > 0 and last + 1 < len(who) and who[i - 1] == who[last + 1]
                and all(lines[k]["s"] - lines[i - 1]["e"] <= BESIDE_MS and lines[last + 1]["s"] - lines[k]["e"] <= BESIDE_MS for k in range(i, last + 1))):
            out[i:last + 1] = [who[i - 1]] * (last + 1 - i)
        i = last + 1
    return out


def by_voice(turns: list, segments: list[dict]) -> tuple[list[dict], list[int]] | None:
    """Puts a model's speaker turns ``[start ms, end ms, voice]`` onto another model's
    transcript: every word goes to the voice that was speaking for most of it (where voices
    talk at once, to the one that went on speaking), or failing that to the voice of the turn
    nearest in time, within a second. Returns the lines, cut where the voice changes, and the
    voice of each (-1: nobody was heard then, nor on both sides of it); None if there are no turns."""
    turns = sorted((int(s), int(e), int(v)) for s, e, v in turns if e > s)
    if not turns:
        return None
    starts = [t[0] for t in turns]
    reach, furthest = [], 0  # the latest end among the turns up to each one: where looking back can stop
    for _, end, _ in turns:
        furthest = max(furthest, end)
        reach.append(furthest)
    words, spans, timed = words_of(segments)
    owners, before = [], -1
    for _, start, end in words:
        share: dict[int, int] = {}
        nearest, gap = -1, NEAR_MS + 1
        i = bisect_left(starts, end)  # turns from here on start after the word
        if i < len(turns) and turns[i][0] - end < gap:
            nearest, gap = turns[i][2], turns[i][0] - end
        for k in range(i - 1, -1, -1):
            if reach[k] <= start - NEAR_MS:
                break
            s, e, voice = turns[k]
            both = min(e, end) - max(s, start)
            if both > 0 or (end == start and s <= start < e):
                share[voice] = share.get(voice, 0) + max(both, 1)
            elif e <= start and start - e < gap:
                nearest, gap = voice, start - e
        if share:
            most = max(share.values())
            owner = before if share.get(before) == most else max(share, key=lambda v: (share[v], -v))
        else:
            owner = nearest
        owners.append(owner)
        before = owner if owner != -1 else before
    return cut(segments, words, spans, timed, owners)


def heard_lines(turns: list, segments: list[dict]) -> list[int] | None:
    """For a transcript whose lines a model's turns were put onto (``by_voice``): the voice of
    the turns each line had, -1 where nobody was heard, worked out again as it was then. None
    where it can't be: no turns, or turns that no longer fit the lines (``by_voice`` would cut
    them otherwise), as in a sidecar edited by hand."""
    try:
        made = by_voice(turns or [], segments)
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    return made[1] if made is not None and len(made[0]) == len(segments) else None


def heard_as(who: list[int], of: Sequence) -> dict[int, Any]:
    """Who each voice a model heard is, where its turns were put onto a transcript's lines
    (``who``, as ``heard_lines`` has it): what ``of`` has for the first line it was found in, a
    voice or a person, leaving out the lines ``of`` has None for. A voice heard in no line is
    nobody of the transcript's."""
    out: dict[int, Any] = {}
    for number, mine in zip(who, of):
        if number >= 0 and mine is not None:
            out.setdefault(number, mine)
    return out


def without(stretch: tuple[int, int], holes: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """A stretch of time with ``holes`` taken out of it: the pieces left, in order."""
    out, (start, end) = [], stretch
    for a, b in sorted(holes):
        if b <= start or a >= end:
            continue
        if a > start:
            out.append((start, a))
        start = max(start, b)
    if end > start:
        out.append((start, end))
    return out


def from_lines(segments: list[dict], line_voices: list[int]) -> list[list[int]]:
    """The speaker turns in a speaker-by-speaker transcript, ``[start ms, end ms, voice]``: word
    by word where its lines have word timing, so that a pause inside a line is nobody's, with a
    voice's words that follow closely on each other joined into one turn."""
    found: list[list[int]] = []
    words, _, _ = words_of(segments)
    for number, start, end in words:
        found.append([start, max(end, start + 1), line_voices[number]])
    found.sort()
    last: dict[int, list[int]] = {}
    out: list[list[int]] = []
    for start, end, voice in found:
        turn = last.get(voice)
        if turn is not None and start - turn[1] <= JOIN_MS:
            turn[1] = max(turn[1], end)
        else:
            last[voice] = [start, end, voice]
            out.append(last[voice])
    return sorted(out)
