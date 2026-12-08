"""Reading a meeting's screen: who the meeting app marked as speaking, and when.

A screen recording of a video call shows a tile for each participant, with a name written on
it, and the app marks the tile of whoever it takes to be speaking. Read off the kept copy of the
picture (``screen.py``), that is a timeline: for each name, the stretches its tile was marked.
The timeline is used in two ways:

- against the speaker turns a model found in the sound (``measure``): for every voice, how
  much of its speech fell while each name's tile was marked, which is evidence for who the
  voice is (``naming.py`` decides what to make of it);
- by itself, for a transcript that doesn't tell speakers apart (``speakers``): every word goes
  to the name whose tile was marked when it was said, and the lines are cut where the speaker
  changes.

A meeting recorded from a browser has the microphone of the person recording on a channel of its
own (channels.py). The moments that are the microphone's alone are that person speaking, whatever
tile the app has marked then: the screen gives their words to nobody else, and takes those
moments for evidence about nobody.

Three parts, each replaceable:

- a **detector** knows one app's layout: where the tiles are in a frame, which of them is marked
  as speaking, and where on a tile the name is written. ``GoogleMeet`` is the one there is;
  another app is another class in ``DETECTORS``.
- a **reader** reads text in a piece of the picture (``TextReader``): two small models run through
  Transformers, pinned by revision and checksum. Tests use a stand-in.
- ``read`` goes through the copy with both and makes the timeline.

What the screen can't tell is kept in the results and said on the page. One tile can be a room
with several people: several voices then point at one name. Some participants never speak (a
notetaker), and their tiles are never marked. Meeting apps mark the loudest source, which is not
always the person speaking, and they are slow to move the mark and slow to take it away. A tile
marked while the recording has no speech is somebody whose sound isn't in the recording.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from bisect import bisect_left
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Protocol

import numpy as np

from . import screen, turns
from .sessionfmt import now_ms

log = logging.getLogger(__name__)

#: The labels are read again every this many frames (ten seconds) until they have read the same
#: three times, then every three times as many.
READ_EVERY = 20
#: Time is measured on a grid this fine (ms) when speech is set against the marks.
GRID_MS = 100
#: A meeting app takes a moment to move its mark to a new speaker: against a voice's turns, this
#: much at the start of each stretch of speech isn't counted...
LAG_MS = 1000
#: ...and when words are given to the marked tile, a tile's first words may come this long
#: before its mark does.
LEAD_MS = 1500
#: A mark that drops out for no longer than this and comes back was there all along.
FLICKER_MS = 1000
#: A pause between two words from which a new speaker may have started there.
BREAK_MS = 200
#: How many moments are kept for each name a voice points at, for the page to show.
MOMENTS = 4
#: A detector has found a meeting when it sees tiles in this share of the frames it is tried on.
FOUND_SHARE = 0.3
PROBES = 24


class Cancelled(Exception):
    """The job was cancelled while reading."""


# ---------------------------------------------------------------------------------------------
# Detectors


@dataclass(frozen=True)
class Tile:
    """A participant's tile in one frame."""

    box: tuple[int, int, int, int]  # x0, y0, x1, y1 in the frame
    marked: bool  # the app marks it as speaking in this frame
    label: tuple[int, int, int, int]  # the part of the frame where the app writes the name


class Detector(Protocol):
    """One meeting app's layout."""

    name: str  # kept with what was read: "google-meet"
    title: str  # for people: "Google Meet"

    def tiles(self, frame: np.ndarray) -> list[Tile]:
        """The participant tiles in a frame (height x width x 3, RGB), in reading order; none
        if the frame doesn't show this app's layout."""


def _runs(mask: np.ndarray, least: int) -> list[tuple[int, int]]:
    """The stretches of ``mask`` that are true, at least ``least`` long, as (start, end)."""
    edges = np.flatnonzero(np.diff(np.concatenate(([False], mask, [False])).astype(np.int8)))
    return [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2]) if b - a >= least]


class GoogleMeet:
    """Google Meet's grid, in its dark theme: tiles of one size on a plain background, a few
    pixels apart. The tile of the active speaker has a light-blue outline, and each tile has
    the participant's name at its bottom left.

    Tiles are found by what separates them: lines of the background's colour, or of the
    outline's (an outline smears into the narrow gap beside it once the video is compressed, so
    the gap alone isn't reliable there). A frame is looked at through every fourth row and
    column, which is enough to find lines and four times quicker.
    """

    name = "google-meet"
    title = "Google Meet"
    #: How far a pixel may be from the background's colour (in any channel) and still be it.
    tolerance = 14
    #: A tile is at least this share of the frame's height and of its width.
    min_height, min_width = 0.10, 0.08
    #: Tiles of a grid are one size: those more than this far off the commonest size are something
    #: else (the chat panel's messages, a shared screen).
    size_slack = 0.12
    #: The outline is looked for this many pixels either side of a tile's edge, leaving out this
    #: much at each end of a side, where the corners are rounded.
    reach, corner = 5, 18
    #: An outline is there when three sides of four show it along this share of their length (a
    #: pop-up can cover one side).
    outlined = 0.8
    #: The name is in the bottom strip of a tile: this share of its height, within these pixels.
    label_share, label_min, label_max = 0.14, 40, 72

    def __init__(self) -> None:
        self._colour: np.ndarray | None = None  # the background found last, tried first on the next frame

    @staticmethod
    def _near(pixels: np.ndarray, colour: np.ndarray, slack: int) -> np.ndarray:
        """Where pixels are within ``slack`` of a colour in every channel. (Channel by channel:
        numpy is slow at taking a maximum over an axis of three.)"""
        low, high = np.clip(colour - slack, 0, 255).astype(np.uint8), np.clip(colour + slack, 0, 255).astype(np.uint8)
        r, g, b = pixels[..., 0], pixels[..., 1], pixels[..., 2]
        return (r >= low[0]) & (r <= high[0]) & (g >= low[1]) & (g <= high[1]) & (b >= low[2]) & (b <= high[2])

    def background(self, frame: np.ndarray) -> np.ndarray | None:
        """The colour between the tiles: the colour of the rows that are one colour all the way
        across (most of them the same)."""
        rows = frame[:, ::4]
        mean = rows.mean(axis=1)
        low, high = np.clip(mean - self.tolerance, 0, 255).astype(np.uint8)[:, None, :], np.clip(mean + self.tolerance, 0, 255).astype(np.uint8)[:, None, :]
        within = np.ones(rows.shape[:2], bool)
        for channel in range(3):
            within &= (rows[..., channel] >= low[..., channel]) & (rows[..., channel] <= high[..., channel])
        even = within.mean(axis=1) >= 0.985
        if even.sum() < 4:
            return None
        colours = mean[even]
        coarse = (colours // 8).astype(np.int32)
        kinds, counts = np.unique(coarse, axis=0, return_counts=True)
        return np.median(colours[(coarse == kinds[counts.argmax()]).all(axis=1)], axis=0)

    @staticmethod
    def outline(pixels: np.ndarray) -> np.ndarray:
        """Where pixels have the outline's colour: light, and bluer than they are red."""
        r, g, b = pixels[..., 0], pixels[..., 1], pixels[..., 2]
        # b - r >= 20 and g >= r - 5, in 8 bits: a sum that wraps round is ruled out by the test beside it.
        return (b >= 180) & (b >= g) & (r <= 235) & (b >= r + 20) & ((g >= 250) | (g + 5 >= r))

    def _between(self, pixels: np.ndarray, colour: np.ndarray) -> np.ndarray:
        """Where pixels are background or outline: what separates one tile from the next."""
        return self._near(pixels, colour, self.tolerance) | self.outline(pixels)

    def tiles(self, frame: np.ndarray) -> list[Tile]:
        height, width, _ = frame.shape
        # The background seldom changes: last frame's is kept if rows of this frame still have it.
        plain = self._near(frame[:, ::4], self._colour, self.tolerance) if self._colour is not None else None
        if plain is None or (plain.mean(axis=1) >= 0.985).sum() < 4:
            self._colour = self.background(frame)
            if self._colour is None:
                return []
            plain = self._near(frame[:, ::4], self._colour, self.tolerance)
        colour = self._colour
        boxes = []
        # Rows of tiles: stretches of the picture's rows that are mostly not background. Apart
        # from those, a stretch with enough in it for one tile is a row too: a grid's last row
        # may hold a single one. (Apart from those only: an outline smears into the gap under
        # it, which then looks as full as that, and would join two rows.)
        full = plain.mean(axis=1)
        bands = _runs(full < 0.5, int(height * self.min_height))
        bands += [(top, bottom) for top, bottom in _runs(full < 1 - self.min_width, int(height * self.min_height))
                  if not any(a < bottom and top < b for a, b in bands)]
        for top, bottom in sorted(bands):
            either = self._between(frame[top:bottom:4], colour)
            for left, right in _runs(either.mean(axis=0) < 0.6, int(width * self.min_width)):
                inside = np.flatnonzero(self._between(frame[top:bottom, left:right:4], colour).mean(axis=1) < 0.6)
                if len(inside):
                    boxes.append((left, top + int(inside[0]), right, top + int(inside[-1]) + 1))
        boxes = self._one_size(boxes)
        return [Tile(box, self._marked(frame, box), self._label(box)) for box in boxes]

    def _one_size(self, boxes: list[tuple[int, int, int, int]]) -> list[tuple[int, int, int, int]]:
        """The boxes that are the size most of them are (the largest such size, on a tie)."""
        def alike(a, b) -> bool:
            return all(abs((a[i + 2] - a[i]) - (b[i + 2] - b[i])) <= self.size_slack * (b[i + 2] - b[i]) for i in (0, 1))

        best: list = []
        for box in boxes:
            group = [other for other in boxes if alike(other, box)]
            area = (box[2] - box[0]) * (box[3] - box[1])
            if (len(group), area) > (len(best), (best[0][2] - best[0][0]) * (best[0][3] - best[0][1]) if best else 0):
                best = group
        return best

    def _marked(self, frame: np.ndarray, box: tuple[int, int, int, int]) -> bool:
        x0, y0, x1, y1 = box
        height, width, _ = frame.shape
        reach, corner = self.reach, min(self.corner, (x1 - x0) // 4, (y1 - y0) // 4)
        sides = (
            frame[max(y0 - reach, 0):y0 + reach, x0 + corner:x1 - corner],
            frame[y1 - reach:min(y1 + reach, height), x0 + corner:x1 - corner],
            frame[y0 + corner:y1 - corner, max(x0 - reach, 0):x0 + reach].transpose(1, 0, 2),
            frame[y0 + corner:y1 - corner, x1 - reach:min(x1 + reach, width)].transpose(1, 0, 2),
        )
        shown = sorted(float(self.outline(side).any(axis=0).mean()) if side.size else 0.0 for side in sides)
        return sum(shown[1:]) / 3 >= self.outlined

    def _label(self, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        x0, y0, x1, y1 = box
        strip = int(min(max((y1 - y0) * self.label_share, self.label_min), self.label_max, y1 - y0))
        return x0, y1 - strip, x0 + (x1 - x0) * 3 // 4, y1


#: The layouts that are known. A recording is read with the first that finds tiles in it.
DETECTORS: tuple[Detector, ...] = (GoogleMeet(),)


# ---------------------------------------------------------------------------------------------
# Readers


@dataclass(frozen=True)
class Line:
    """A line of text a reader found in a picture."""

    text: str
    score: float  # how sure the reader is, 0 to 1
    box: tuple[int, int, int, int]  # x0, y0, x1, y1 in the picture it was given


class TextReader(Protocol):
    name: str

    def read(self, picture: np.ndarray) -> list[Line]:
        """The lines of text in a small picture (height x width x 3, RGB)."""


#: The models the reader runs: repository, revision, then each file with its size and SHA-256.
#: Both are PaddleOCR models (Apache 2.0) in the form Transformers loads.
FIND = ("PaddlePaddle/PP-OCRv5_mobile_det_safetensors", "c5041d225cf951ff06900ab81a3c7d543c45e2ad", {
    "config.json": (423, "f4f66922bfb21ce8be118fee59f8f7b0fddbfed950041d45dd234f92c8862acd"),
    "model.safetensors": (14_330_820, "c49eea87d579f931c79bf29ac1ffb1b3166f86f6811b8e46b982bb66e3f0f287"),
})
RECOGNIZE = ("PaddlePaddle/PP-OCRv6_small_rec_safetensors", "fe049fb103f57443fe8840c54ed06b702f3c1de5", {
    "config.json": (1083, "8693fd8485e8543e13d0f6dde3891a3f4af9a47fc4e3a391fbed71f8015c899e"),
    "model.safetensors": (21_204_736, "f65a332afe5aa663f0b9d5706f4ae8457b5b4058a842d5c1eb22df505c27d642"),
    "preprocessor_config.json": (206_177, "2b24fa36f548893f26a931cf44f1a1a6b2b14ed7e2f8f8e28e6848801a8278db"),
})


def sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def pinned_files(model: tuple[str, str, dict]) -> Path:
    """The folder holding a model's files at its pinned revision, downloading what the cache
    lacks. Every file is checked against its size and SHA-256, every time."""
    from huggingface_hub import hf_hub_download

    repo, revision, files = model
    folder = None
    for name, (size, digest) in files.items():
        try:
            path = hf_hub_download(repo, name, revision=revision)
        except Exception as e:  # offline, disk full...
            raise RuntimeError(f"Couldn't download {name} from {repo}: {' '.join(str(e).split())[:200]}") from e
        if os.path.getsize(path) != size or sha256(path) != digest:
            raise RuntimeError(f"{name} of {repo} in the model cache is not the file this was tested with (its size or SHA-256 "
                               f"differs). Delete {os.path.realpath(path)} and try again.")
        folder = Path(path).parent
    return folder


class _FewThreads:
    """Runs what is inside on a few of the processor's cores. PyTorch takes a thread for every
    core, which for models this small costs more than it gains: on a 56-core machine with other
    work on it, reading one label took eight seconds that way and a tenth of one with four.
    (The setting is the whole process's, so it is put back afterwards.)"""

    def __init__(self, threads: int = 4) -> None:
        self.threads = threads

    def __enter__(self) -> None:
        import torch

        self.before = torch.get_num_threads()
        torch.set_num_threads(min(self.before, self.threads))

    def __exit__(self, *_) -> None:
        import torch

        torch.set_num_threads(self.before)


class PaddleReader:
    """Finds lines of text with PP-OCRv5's mobile detector and reads them with PP-OCRv6's small
    recognizer (14 and 21 MB; on the sample they were chosen on, the recognizer read 192 of 198
    name labels exactly, where TrOCR's base model, sixty times its size, read few).

    Both run on the processor: a recording's labels are a few hundred small pictures. The
    pictures are prepared here with Pillow, as the models' own code prepares them; Transformers'
    image processors for them need torchvision, which the desktop doesn't have.
    """

    name = "pp-ocrv5-det+pp-ocrv6-small-rec"
    #: A label is small on a 720p capture (letters seven pixels high): it is doubled before it is read.
    scale = 2
    #: The detector marks the core of a line; a pixel belongs to one from this probability up.
    core = 0.3
    #: The recognizer's input height, and the least width it is padded to.
    line_height, line_width = 48, 320

    def __init__(self) -> None:
        self._find = self._recognize = self._characters = None

    def load(self) -> None:
        if self._find is not None:
            return
        from transformers import PPOCRV5MobileDetForObjectDetection, PPOCRV6SmallRecForTextRecognition

        from .engines.base import quiet_transformers

        quiet_transformers()
        find, recognize = pinned_files(FIND), pinned_files(RECOGNIZE)
        self._characters = json.loads((recognize / "preprocessor_config.json").read_text(encoding="utf-8"))["character_list"]
        self._find = PPOCRV5MobileDetForObjectDetection.from_pretrained(find, local_files_only=True).eval()
        self._recognize = PPOCRV6SmallRecForTextRecognition.from_pretrained(recognize, local_files_only=True).eval()

    def read(self, picture: np.ndarray) -> list[Line]:
        import torch
        from PIL import Image

        self.load()
        height, width, _ = picture.shape
        big = np.asarray(Image.fromarray(picture).resize((width * self.scale, height * self.scale), Image.BICUBIC))
        # The detector takes BGR, normalized as ImageNet, in a picture whose sides are multiples of 32.
        padded = np.zeros(((big.shape[0] + 31) // 32 * 32, (big.shape[1] + 31) // 32 * 32, 3), np.float32)
        padded[:big.shape[0], :big.shape[1]] = big[:, :, ::-1] / 255.0
        padded = (padded - np.array([0.406, 0.456, 0.485], np.float32)) / np.array([0.225, 0.224, 0.229], np.float32)
        with torch.no_grad(), _FewThreads():
            found = self._find(pixel_values=torch.from_numpy(np.ascontiguousarray(padded.transpose(2, 0, 1)[None])))
        likely = found.last_hidden_state[0, 0].numpy()[:big.shape[0], :big.shape[1]] >= self.core
        boxes = self._lines(likely)
        if not boxes:
            return []
        # Each line, cut out with room around its core, at the recognizer's height.
        pieces = []
        for x0, y0, x1, y1 in boxes:
            pad_y, pad_x = int((y1 - y0) * 0.9) + 2, int((y1 - y0) * 0.8) + 2
            cut = big[max(y0 - pad_y, 0):y1 + pad_y, max(x0 - pad_x, 0):x1 + pad_x]
            wide = max(round(cut.shape[1] * self.line_height / cut.shape[0]), 8)
            pieces.append((np.asarray(Image.fromarray(cut).resize((wide, self.line_height), Image.BILINEAR), np.float32) / 255.0 - 0.5) / 0.5)
        batch = np.zeros((len(pieces), self.line_height, max(max(p.shape[1] for p in pieces), self.line_width), 3), np.float32)
        for i, piece in enumerate(pieces):
            batch[i, :, :piece.shape[1]] = piece
        with torch.no_grad(), _FewThreads():
            read = self._recognize(pixel_values=torch.from_numpy(np.ascontiguousarray(batch.transpose(0, 3, 1, 2))))
        lines = []
        for (x0, y0, x1, y1), logits in zip(boxes, read.last_hidden_state):
            sure, index = logits.max(dim=-1)
            # One character for each run of the same guess; 0 is "nothing here".
            keep = (index != 0) & (index != torch.cat([index.new_tensor([-1]), index[:-1]]))
            text = "".join(self._characters[i] for i in index[keep].tolist()).strip()
            if text:
                lines.append(Line(text, float(sure[keep].mean()), (x0 // self.scale, y0 // self.scale, -(-x1 // self.scale), -(-y1 // self.scale))))
        return lines

    @staticmethod
    def _lines(likely: np.ndarray) -> list[tuple[int, int, int, int]]:
        """The cores of the lines of text in the detector's map, as boxes: rows of it that hold
        text, each cut where a gap is wider than three times the line is high."""
        boxes = []
        for top, bottom in _runs(likely.any(axis=1), 2):
            across = np.flatnonzero(likely[top:bottom].any(axis=0))
            gap = 3 * (bottom - top) + 6
            start = previous = int(across[0])
            for x in across[1:].tolist() + [None]:
                if x is None or x - previous > gap:
                    boxes.append((start, top, previous + 1, bottom))
                    start = x
                previous = x
        return boxes


# ---------------------------------------------------------------------------------------------
# Reading a recording's screen


def choose_detector(path: str | Path, frames: int, detectors: Iterable[Detector] = DETECTORS) -> Detector | None:
    """The first detector that sees its layout in enough of a spread of the copy's frames."""
    step = max(frames // PROBES, 1)
    probes = [image for _, image in screen.frames(path, start=step // 2, step=step)]
    for detector in detectors:
        seen = sum(1 for image in probes if len(detector.tiles(image)) >= 1)
        if probes and seen >= FOUND_SHARE * len(probes):
            return detector
    return None


class _Slot:
    """A place on the screen where a tile was seen: the same box, give or take a few pixels."""

    def __init__(self, box: tuple[int, int, int, int]):
        self.box = box
        self.readings: list[tuple[int, list[Line]]] = []  # frame, the lines read in its label strip
        self.last, self.streak = -2, 0  # the frame it was last seen in, and for how many in a row
        self.due, self.steady, self.said = 0, 0, []  # when to read its label next; how often it has read the same

    def fits(self, box: tuple[int, int, int, int], slack: int = 8) -> bool:
        return all(abs(a - b) <= slack for a, b in zip(self.box, box))


def _edits(a: str, b: str) -> int:
    """How many letters have to be changed, added or dropped to make one text the other."""
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i] + [0] * len(b)
        for j, y in enumerate(b, 1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y))
        previous = current
    return previous[-1]


def _alike(a: str, b: str) -> bool:
    """Whether two readings are one label: the same but for a letter in seven, or one the start
    of the other read that well (a pop-up covering the label's end)."""
    short, long = sorted((a.casefold(), b.casefold()), key=len)
    if len(long) - len(short) <= 2 and _edits(short, long) <= max(1, len(long) // 7):
        return True
    return len(short) >= 5 and _edits(short, long[:len(short)]) <= max(1, len(short) // 7)


def _label_lines(readings: list[tuple[int, list[Line]]]) -> dict[int, Line]:
    """The reading of a slot's name at each frame it was read: the line that is where the
    name is. The name stays put while the picture behind it and pop-ups over it come and go,
    so of the places lines were found, it is the one found most often."""
    places: dict[tuple[int, int], int] = {}
    for _, lines in readings:
        for line in lines:
            place = (line.box[0] // 6, (line.box[1] + line.box[3]) // 12)
            places[place] = places.get(place, 0) + 1
    if not places:
        return {}
    # Neighbouring cells count together, so a line on a cell's edge isn't split in two.
    def weight(place: tuple[int, int]) -> int:
        return sum(places.get((place[0] + dx, place[1] + dy), 0) for dx in (-1, 0, 1) for dy in (-1, 0, 1))

    home = max(places, key=lambda p: (weight(p), places[p]))
    out = {}
    for frame, lines in readings:
        near = [line for line in lines if abs(line.box[0] // 6 - home[0]) <= 1 and abs((line.box[1] + line.box[3]) // 12 - home[1]) <= 1]
        if near:
            out[frame] = max(near, key=lambda line: line.score)
    return out


def _names(readings: list[list[tuple[int, list[Line]]]]) -> list[dict[int, str]]:
    """For each slot, the name on it at each frame it was read. Readings of one label are
    brought to one spelling, the one read most; a reading seen too seldom to be a name (text
    that passed in front) is left out."""
    read = [_label_lines(found) for found in readings]
    counts: dict[str, int] = {}
    scores: dict[str, float] = {}
    together: set[tuple[str, str]] = set()  # readings on two tiles at once: two people, however alike
    by_frame: dict[int, list[str]] = {}
    for lines in read:
        for frame, line in lines.items():
            counts[line.text] = counts.get(line.text, 0) + 1
            scores[line.text] = scores.get(line.text, 0.0) + line.score
            by_frame.setdefault(frame, []).append(line.text)
    for texts in by_frame.values():
        together.update((a, b) for a in texts for b in texts if a != b)
    # Commonest first: each reading joins the first name it is like, or is a new one.
    names: list[list[str]] = []
    for text in sorted(counts, key=lambda t: (-counts[t], -scores[t] / counts[t], t)):
        for group in names:
            if _alike(group[0], text) and not any((text, other) in together for other in group):
                group.append(text)
                break
        else:
            names.append([text])
    total = sum(counts.values())
    spelling = {}
    for group in names:
        seen = sum(counts[text] for text in group)
        if seen >= 2 and seen >= 0.02 * total:
            # The whole label, if it was read whole often enough: a covered label reads as its start.
            whole = max(group, key=len)
            best = whole if counts[whole] >= 0.25 * counts[group[0]] and len(whole) > len(group[0]) and _alike(whole, group[0]) else group[0]
            spelling.update({text: best for text in group})
    return [{frame: spelling[line.text] for frame, line in lines.items() if line.text in spelling} for lines in read]


@dataclass
class Watched:
    """What going through a recording's frames found: the places tiles were seen in (slots),
    and for each slot the frames it was there, the frames it was marked, and what was read of
    its label, at the frames it was read."""

    frames: int
    boxes: list[tuple[int, int, int, int]]
    present: list[np.ndarray]  # for each slot, one flag a frame
    marked: list[np.ndarray]
    readings: list[list[tuple[int, list[Line]]]]


def watch(pictures: Iterable[tuple[int, np.ndarray]], detector: Detector, reader: TextReader, frames: int | None = None,
          progress: Callable[..., None] = lambda fraction, phase=None: None, cancelled: Callable[[], bool] = lambda: False) -> Watched:
    """Goes through ``(frame number, picture)`` in order. Every frame: where the tiles are and
    which are marked. The label of a tile is read once it has been in place for two frames, then
    every ten seconds until it has read the same three times, and every thirty from then on."""
    slots: list[_Slot] = []
    present: list[list[int]] = []  # for each frame, the slots seen in it
    marked: list[list[int]] = []
    for k, image in pictures:
        if frames is not None and k >= frames:
            break
        if k % 20 == 0:
            if cancelled():
                raise Cancelled()
            progress(k / frames if frames else 0.0, "Reading the screen")
        while len(present) < k:  # a frame the copy lacks: nothing seen
            present.append([])
            marked.append([])
        here, lit = [], []
        for tile in detector.tiles(image):
            slot = next((slot for slot in slots if slot.fits(tile.box)), None)
            if slot is None:
                slot = _Slot(tile.box)
                slots.append(slot)
            here.append(slots.index(slot))
            if tile.marked:
                lit.append(here[-1])
            slot.streak = slot.streak + 1 if slot.last == k - 1 else 1
            slot.last = k
            if slot.streak >= 2 and k >= slot.due:
                x0, y0, x1, y1 = tile.label
                lines = reader.read(np.ascontiguousarray(image[y0:y1, x0:x1]))
                said = sorted(line.text for line in lines)
                slot.steady = slot.steady + 1 if slot.readings and said == slot.said else 0
                slot.said = said
                slot.readings.append((k, lines))
                slot.due = k + (READ_EVERY if slot.steady < 2 else 3 * READ_EVERY)
        present.append(here)
        marked.append(lit)
    count = len(present)

    def flags(per_frame: list[list[int]], index: int) -> np.ndarray:
        return np.fromiter((index in found for found in per_frame), bool, count)

    return Watched(count, [slot.box for slot in slots], [flags(present, i) for i in range(len(slots))],
                   [flags(marked, i) for i in range(len(slots))], [slot.readings for slot in slots])


def timeline(watched: Watched, step_ms: int) -> list[dict]:
    """The participants seen, each with the stretches their tile was marked as speaking::

        [{"name": "Ada Lovelace", "boxes": [[8, 84, 428, 374]], "seenMs": 1967000,
          "marked": [[1000, 4500, 0], [9000, 12500, 0]]}, ...]

    A participant is a name: the tile is theirs wherever it is on the screen (``boxes``, the
    places it was; a marked stretch says which, as its third number). A tile whose label could
    never be read is a participant too, with ``None`` for a name. The most marked come first.
    """
    count = watched.frames
    names = _names(watched.readings)
    people: dict[str, dict] = {}
    for index, box in enumerate(watched.boxes):
        there = np.flatnonzero(watched.present[index])
        if not len(there):
            continue
        # Whose tile this slot is, frame by frame: what was read of its label nearest in time.
        read_at = np.array(sorted(names[index]), int)
        if len(read_at):
            after = np.clip(np.searchsorted(read_at, there), 1, len(read_at) - 1) if len(read_at) > 1 else np.zeros(len(there), int)
            before = np.maximum(after - 1, 0)
            nearest = np.where(np.abs(read_at[before] - there) <= np.abs(read_at[after] - there), before, after)
            called = np.array([names[index][int(read_at[i])] for i in nearest])
        else:
            called = np.array([f"\0{index}"] * len(there))  # a tile of its own, without a name
        for name in sorted(set(called.tolist())):
            mine = there[called == name]
            person = people.setdefault(name, {"seen": 0, "lit": np.full(count, -1, int), "boxes": []})
            person["seen"] += len(mine)
            if list(box) not in person["boxes"]:
                person["boxes"].append(list(box))
            person["lit"][mine[watched.marked[index][mine]]] = person["boxes"].index(list(box))
    out = []
    for name, person in people.items():
        unnamed = name.startswith("\0")
        if unnamed and person["seen"] < 0.02 * count:
            continue  # a place seen for a moment (the tiles sliding as a panel opens): not a participant
        marked = []
        for start, end in _runs(person["lit"] >= 0, 1):
            cuts = [start] + [k for k in range(start + 1, end) if person["lit"][k] != person["lit"][k - 1]] + [end]
            marked += [[a * step_ms, b * step_ms, int(person["lit"][a])] for a, b in zip(cuts, cuts[1:])]
        out.append({"name": None if unnamed else name, "boxes": person["boxes"], "seenMs": person["seen"] * step_ms, "marked": marked})
    return sorted(out, key=lambda tile: (-sum(e - s for s, e, _ in tile["marked"]), tile["name"] or ""))


def _on_grid(stretches: Iterable[tuple[int, int]], cells: int) -> np.ndarray:
    """Stretches of time (start ms, end ms) as flags on the grid."""
    out = np.zeros(cells, bool)
    for start, end in stretches:
        out[min(start // GRID_MS, cells):min(-(-end // GRID_MS), cells)] = True
    return out


def _fit(flags: np.ndarray, cells: int) -> np.ndarray:
    out = np.zeros(cells, bool)
    out[:min(cells, len(flags))] = flags[:cells]
    return out


def measure(tiles: list[dict], turns: list[tuple[int, int, int]], nobody: Iterable[tuple[int, int]] = (), mine: np.ndarray | None = None) -> dict:
    """Sets a timeline (``timeline``) against a recording's speaker turns ``(start ms, end ms,
    voice)``. ``nobody`` are the stretches of speech that are no voice's (lines of the
    transcript nobody was heard saying): somebody is speaking then, so no voice has that time
    to itself and no tile marked then is marked in silence. ``mine`` flags the moments on the
    grid that are the microphone's alone, in a meeting recorded with the microphone of the
    person recording beside the meeting's sound (channels.py): that person is speaking then,
    whichever tile is marked, so those moments are evidence about nobody. Returns the part of
    ``names.evidence[<recording>].screen`` that is measured::

        {"tiles": [{"name": "Ada Lovelace", "box": [8, 84, 428, 374], "markedMs": 532000, "silentMs": 72000, "silent": [...]}, ...],
         "voices": {"1000": {"speechMs": 610000, "aloneMs": 467000, "markedMs": 461000,
                             "names": [{"name": "Ada Lovelace", "ms": 442000, "moments": [{"t": 61000, "box": [...]}]}],
                             "together": {"1001": 1200}}}}

    Of a voice, ``aloneMs`` is the speech it had to itself, a second into each stretch (the
    app's mark lags), the microphone's moments left out; ``markedMs`` how much of that some
    tile was marked; ``names`` how that divides among the names, with a few moments of each to
    show; ``together`` how long it spoke at the same time as each other voice. A tile's
    ``silentMs`` is the time it was marked while the recording has no speech at all, and
    ``silent`` a few moments of that to show.
    """
    nobody = [(start, end) for start, end in nobody if end > start]
    cells = max([-(-end // GRID_MS) for _, end, _ in turns] + [-(-end // GRID_MS) for tile in tiles for _, end, _ in tile["marked"]]
                + [-(-end // GRID_MS) for _, end in nobody] + [1])
    voices = sorted({voice for _, _, voice in turns})
    speaking = {voice: _on_grid(((s, e) for s, e, v in turns if v == voice), cells) for voice in voices}
    talkers = sum((speaking[voice].astype(np.int16) for voice in voices), _on_grid(nobody, cells).astype(np.int16))
    lit = [_on_grid(((s, e) for s, e, _ in tile["marked"]), cells) for tile in tiles]
    marked_at_once = sum((flags.astype(np.int16) for flags in lit), np.zeros(cells, np.int16))
    unscreened = _fit(mine, cells) if mine is not None else np.zeros(cells, bool)
    result: dict = {"tiles": [], "voices": {}}
    for voice in voices:
        alone = speaking[voice] & (talkers == 1)
        for start, _ in _runs(alone, 1):
            alone[start:start + LAG_MS // GRID_MS] = False
        alone &= ~unscreened
        entry: dict = {"speechMs": int(speaking[voice].sum()) * GRID_MS, "aloneMs": int(alone.sum()) * GRID_MS,
                       "markedMs": int((alone & (marked_at_once > 0)).sum()) * GRID_MS, "names": [],
                       "together": {str(other): int((speaking[voice] & speaking[other]).sum()) * GRID_MS for other in voices if other != voice}}
        for tile, flags in zip(tiles, lit):
            ms = int((alone & flags).sum()) * GRID_MS
            if ms and tile["name"]:
                # Moments to show: the voice speaks alone and only this tile is marked.
                entry["names"].append({"name": tile["name"], "ms": ms, "moments": _moments(tile, alone & flags & (marked_at_once == 1))})
        entry["names"].sort(key=lambda n: -n["ms"])
        del entry["names"][4:]
        result["voices"][str(voice)] = entry
    for tile, flags in zip(tiles, lit):
        most = max(range(len(tile["boxes"])), key=lambda b: sum(e - s for s, e, at in tile["marked"] if at == b)) if tile["marked"] else 0
        unheard = flags & (talkers == 0)
        result["tiles"].append({"name": tile["name"], "box": tile["boxes"][most], "markedMs": int(flags.sum()) * GRID_MS,
                                "silentMs": int(unheard.sum()) * GRID_MS,
                                # Moments of that to show: only this tile marked, and nobody heard, well inside such a stretch.
                                "silent": _moments(tile, unheard & (marked_at_once == 1), inside=LAG_MS // GRID_MS)})
    return result


def _moments(tile: dict, when: np.ndarray, inside: int = 0) -> list[dict]:
    """A few moments (``MOMENTS``) spread over the grid cells flagged in ``when``, each with
    where the tile was then: ``{"t": ms, "box": [...]}``. ``inside`` leaves out the cells within
    that many of the end of a flagged stretch."""
    if inside:
        keep = np.zeros(len(when), bool)
        for start, end in _runs(when, 2 * inside + 1):
            keep[start + inside:end - inside] = True
        when = keep
    good = np.flatnonzero(when)
    picks = sorted({int(good[i * (len(good) - 1) // max(MOMENTS - 1, 1)]) for i in range(min(MOMENTS, len(good)))})
    out = []
    for cell in picks:
        at = cell * GRID_MS
        out.append({"t": at, "box": next((tile["boxes"][b] for s, e, b in tile["marked"] if s <= at < e), tile["boxes"][0])})
    return out


def speakers(tiles: list[dict], segments: list[dict], mine: np.ndarray | None = None) -> tuple[list[dict], list[int]] | None:
    """Tells a transcript's speakers apart by the screen alone, for a transcript that doesn't:
    every word goes to the participant whose tile was marked when it was said, and a line is
    cut where the speaker changes. Returns the lines and, for each, the index into ``tiles``
    of who spoke it (-1: nobody's tile was marked), or None if no tile was ever marked.

    The marks are not taken at their word. A mark that drops out for a moment (``FLICKER_MS``)
    was there all along, and a brief mark inside a longer one of somebody else is noise. A
    mark comes late: the words a participant says in the ``LEAD_MS`` before their mark appears
    are theirs from the last pause on. Words said while no tile is marked go with the words
    beside them. A line without word timing goes whole to whoever was marked for most of it.

    ``mine`` flags the moments on the grid that are the microphone's alone, in a meeting
    recorded with the microphone of the person recording beside the meeting's sound
    (channels.py). A word said mostly in such moments is that person's, whichever tile is
    marked: its index is ``len(tiles)``, one past the tiles.
    """
    stretches = []  # (start, end, tile), the dropouts of each tile's mark bridged
    for index, tile in enumerate(tiles):
        joined: list[list[int]] = []
        for start, end, _ in sorted(tile["marked"]):
            if joined and start - joined[-1][1] <= FLICKER_MS:
                joined[-1][1] = max(joined[-1][1], end)
            else:
                joined.append([start, end])
        stretches += [(start, end, index) for start, end in joined]
    if not stretches:
        return None
    # Whose tile is marked at each moment: where marks overlap, the longest (a brief one inside it is noise).
    cells = max(-(-end // GRID_MS) for _, end, _ in stretches) + 1
    marked = np.full(cells, -1, int)
    for start, end, tile in sorted(stretches, key=lambda x: x[1] - x[0]):
        marked[start // GRID_MS:-(-end // GRID_MS)] = tile

    def marked_at(ms: int) -> int:
        return int(marked[ms // GRID_MS]) if 0 <= ms // GRID_MS < cells else -1

    # Every word with whose it is; a line without word timing counts as one word, and goes to
    # whoever was marked for most of it, the mark's lag allowed for.
    words, spans, timed = turns.words_of(segments)
    owners = []
    for number, start, end in words:
        if timed[number]:
            owners.append(marked_at((start + end) // 2))
        else:
            late = min(LAG_MS, (end - start) // 2)
            found = marked[(start + late) // GRID_MS:-(-(end + late) // GRID_MS)]
            found = found[found >= 0]
            owners.append(int(np.bincount(found).argmax()) if len(found) else -1)
    # A mark comes late: where one appears, the words just before it are that participant's
    # from the last pause on (the longest, of the pauses long enough for a change of speaker).
    begins = [word[1] for word in words]
    for start, _, tile in sorted(stretches):
        if marked_at(start - 1) == tile:
            continue
        early = [i for i in range(bisect_left(begins, start - LEAD_MS), bisect_left(begins, start)) if timed[words[i][0]] and owners[i] != tile]
        if not early:
            continue
        pauses = [(words[i][1] - words[i - 1][2] if i else BREAK_MS, i) for i in early]
        pause, at = max(pauses, key=lambda found: (min(found[0], 10 * BREAK_MS), found[1]))
        if pause >= BREAK_MS:
            for i in early:
                if i >= at:
                    owners[i] = tile
    # The words on the microphone alone are the person recording's, whoever's tile is marked.
    if mine is not None and mine.any():
        for i, (_, start, end) in enumerate(words):
            first, last = start // GRID_MS, max(-(-end // GRID_MS), start // GRID_MS + 1)
            if 2 * int(mine[min(first, len(mine)):min(last, len(mine))].sum()) > last - first:
                owners[i] = len(tiles)
    # Words said while nothing is marked go with the words beside them; then the lines are cut
    # where the speaker changes.
    return turns.cut(segments, words, spans, timed, owners)


def read(path: str | Path, info: dict, reader: TextReader, detectors: Iterable[Detector] = DETECTORS,
         progress: Callable[..., None] = lambda fraction, phase=None: None, cancelled: Callable[[], bool] = lambda: False) -> dict:
    """Reads the kept copy of a recording's picture. Returns what the sidecar keeps of it
    (``screen[<recording>].read``)::

        {"at": ..., "detector": "google-meet", "reader": ..., "frames": 3942, "readFrames": 3852, "stepMs": 500,
         "tiles": [...the timeline...]}

    ``readFrames`` is how many of the frames showed tiles. With no layout found: ``"detector":
    None`` and no tiles.
    """
    fps = int(info.get("fps") or screen.FPS)
    frames = int(info.get("frames") or 0)
    result: dict = {"at": now_ms(), "detector": None, "reader": reader.name, "frames": frames, "readFrames": 0, "stepMs": 1000 // fps, "tiles": []}
    progress(0.0, "Looking for a meeting on the screen")
    detector = choose_detector(path, frames, detectors) if frames else None
    if detector is None:
        return result
    watched = watch(screen.frames(path), detector, reader, frames, lambda f, phase=None: progress(0.05 + 0.9 * f, phase), cancelled)
    result.update(detector=detector.name, readFrames=int(np.any(watched.present, axis=0).sum()) if watched.present else 0,
                  tiles=timeline(watched, 1000 // fps))
    progress(1.0)
    return result


def crop(path: str | Path, ms: int, box: tuple[int, int, int, int] | None = None, quality: int = 80) -> bytes | None:
    """The picture ``ms`` into the recording, or the ``box`` of it, as a JPEG: the frames the
    page shows as evidence. None past the end of the copy."""
    import io

    from PIL import Image

    image = screen.frame_at(path, ms)
    if image is None:
        return None
    if box is not None:
        height, width, _ = image.shape
        x0, y0, x1, y1 = (max(min(int(v), limit), 0) for v, limit in zip(box, (width, height, width, height)))
        if x1 - x0 < 8 or y1 - y0 < 8:
            return None
        image = image[y0:y1, x0:x1]
    out = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(image)).save(out, format="JPEG", quality=quality)
    return out.getvalue()
