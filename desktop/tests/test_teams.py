"""Microsoft Teams' layout on a meeting's screen: its tiles and the one marked as speaking, in a
strip over what is shared, in a column beside it and in the gallery; which layout a recording
shows (Teams, Google Meet, or no meeting at all); names written "Last, First" or cut short; and
an imported Teams meeting that ends up with named speakers. Every frame is drawn here
(teams_frames.py, standins.py)."""

from __future__ import annotations

import numpy as np
import pytest

from audiocool_desktop import naming, screen, screenread
from conftest import PEOPLE, tone
from standins import FakeReader, meeting_frame, write_meeting
from teams_frames import calendar_frame, column_boxes, column_frame, gallery_boxes, gallery_frame, slides_frame, strip_boxes, strip_frame
from test_screen import import_meeting, near

ADA, GRACE, ALAN, BOT = PEOPLE[:4]
#: The labels Teams writes on their tiles: "Last, First", and cut short where the tile is narrow.
LABELS = {ADA: "Lovelace, Ada", GRACE: "Hopper, Gr...", ALAN: "Turing, A...", BOT: "Bot, Notetaker"}
WHOLE = {GRACE: "Hopper, Grace"}  # what Grace's label reads when her microphone's icon is gone


# ---------------------------------------------------------------------------------------------
# The detector


def test_the_tiles_of_a_strip_over_a_shared_slide_are_found_with_the_one_marked():
    teams = screenread.Teams()
    labels = list(LABELS.values())
    tiles = teams.tiles(strip_frame(labels, LABELS[ALAN], cameras={LABELS[GRACE]: 1}))
    # Four tiles and the tile of the person recording, past the strip's arrow; not the toolbar's
    # buttons, nor the boxes side by side on the slide.
    assert len(tiles) == 5 and all(near(tile.box, box) for tile, box in zip(tiles, strip_boxes(4)))
    assert [tile.marked for tile in tiles] == [False, False, True, False, False]
    # The name is looked for in the bottom strip of each tile, from its left.
    for tile in tiles:
        x0, y0, x1, y1 = tile.label
        assert x0 == tile.box[0] and y1 == tile.box[3] and tile.box[1] < y0 < y1 - 16 and x1 < tile.box[2]
    # Nobody marked, and the person recording marked.
    assert [tile.marked for tile in teams.tiles(strip_frame(labels))] == [False] * 5
    assert [tile.marked for tile in teams.tiles(strip_frame(labels, you_speaking=True))] == [False] * 4 + [True]
    # The stand-in reader reads the labels in the strips it is given, whole and cut short.
    reader = FakeReader(labels)
    frame = strip_frame(labels)
    read = [[line.text for line in reader.read(frame[t.label[1]:t.label[3], t.label[0]:t.label[2]])] for t in teams.tiles(frame)]
    assert read == [[label] for label in labels] + [[]]


def test_the_tiles_of_a_column_beside_what_is_shared_and_of_the_gallery():
    teams = screenread.Teams()
    names = [f"Person {i}" for i in range(9)]
    column = teams.tiles(column_frame(names, names[2]))
    # Nine in two columns, then the person recording's tile as wide as two, under them.
    assert len(column) == 10 and all(near(tile.box, box) for tile, box in zip(column, column_boxes(9)))
    assert [tile.marked for tile in column] == [False, False, True] + [False] * 7
    gallery = teams.tiles(gallery_frame(list(LABELS.values()) + ["Dijkstra, Edsger"], LABELS[GRACE]))
    assert len(gallery) == 5 and all(near(tile.box, box) for tile, box in zip(gallery, gallery_boxes(5)))
    assert [tile.marked for tile in gallery] == [False, True, False, False, False]


def test_teams_and_google_meet_are_told_apart_and_a_slide_is_neither():
    teams, meet = screenread.Teams(), screenread.GoogleMeet()
    # Google Meet's grid has no border round its tiles and a light-blue outline: not Teams.
    assert teams.tiles(meeting_frame(PEOPLE, ADA)) == [] and teams.tiles(meeting_frame(PEOPLE)) == []
    assert len(meet.tiles(meeting_frame(PEOPLE, ADA))) == 6
    # A slide alone, boxes side by side and all, is no meeting for either.
    for page in range(3):
        assert teams.tiles(slides_frame(page=page)) == [] and meet.tiles(slides_frame(page=page)) == []
    noise = np.random.default_rng(0).integers(0, 255, (600, 960, 3), dtype=np.uint8)
    assert teams.tiles(noise) == [] and teams.tiles(np.zeros((600, 960, 3), np.uint8)) == []


def test_a_frame_with_more_boxes_than_a_meeting_has_tiles_is_given_up_on_early():
    """A dark calendar's bordered cells look like a gallery's tiles. Past what Teams ever shows,
    the frame is no meeting, and the boxes aren't laid out and looked at one by one (which, for
    hundreds of them, takes the better part of a second)."""

    class Counted(screenread.Teams):
        laid = 0

        def _laid_out(self, boxes, width):
            Counted.laid += 1
            return super()._laid_out(boxes, width)

    teams = Counted()
    assert teams.tiles(calendar_frame(14, 10)) == [] and teams.tiles(calendar_frame(24, 16)) == []
    assert Counted.laid == 0
    # A month of seven by five is not past it: the limit is what a meeting could show.
    assert len(teams.tiles(calendar_frame(7, 5))) == 35 and Counted.laid == 1


@pytest.mark.parametrize("kind", ["teams", "gallery", "meet", "slides"])
def test_a_recording_is_read_with_the_layout_it_shows(tmp_path, kind):
    labels = list(LABELS.values())
    draw = {"teams": lambda i: strip_frame(labels, labels[i % 4] if i % 3 else None),
            "gallery": lambda i: gallery_frame(labels, labels[i % 4]),
            "meet": lambda i: meeting_frame(PEOPLE, PEOPLE[i % 6], size=(960, 600)),
            "slides": lambda i: slides_frame(page=i)}[kind]
    path = write_meeting(tmp_path / "call.mp4", [draw(i) for i in range(24)], 2, tone(12, 300, 16_000))
    chosen = screenread.choose_detector(path, 24)
    assert (chosen.name if chosen else None) == {"teams": "microsoft-teams", "gallery": "microsoft-teams", "meet": "google-meet", "slides": None}[kind]


def test_a_recording_read_before_doesnt_change_how_the_next_is_read(tmp_path):
    """Google Meet's detector remembers the background from frame to frame. Looking for Meet in
    a Teams recording, then reading a Meet one, the panel's grey of the one isn't the other's."""
    labels = list(LABELS.values())
    for kind, frame in (("strip", strip_frame), ("gallery", gallery_frame)):
        teams = write_meeting(tmp_path / f"{kind}.mp4", [frame(labels, labels[i % 4]) for i in range(24)], 2, tone(12, 300, 16_000))
        assert screenread.choose_detector(teams, 24).name == "microsoft-teams"
    meet = write_meeting(tmp_path / "meet.mp4", [meeting_frame(PEOPLE[:4], ADA)] * 60, 2, tone(30, 300, 16_000))
    info = screen.keep(meet, tmp_path / "screen-1.mp4")
    read = screenread.read(tmp_path / "screen-1.mp4", info, FakeReader(PEOPLE))
    assert read["detector"] == "google-meet" and {t["name"] for t in read["tiles"]} == set(PEOPLE[:4])


def test_of_two_layouts_seen_the_one_seen_most_is_chosen(tmp_path):
    """A detector can see its layout now and then in another app's (Teams' in a frame or two of
    a Meet grid, where a light-blue outline on a dark picture blurs to lavender): enough of them,
    and it would win by coming first."""

    class Sees:
        def __init__(self, name, every):
            self.name, self.title, self.every, self.calls = name, name, every, 0

        def tiles(self, frame):
            self.calls += 1
            return [screenread.Tile((0, 0, 9, 9), False, (0, 0, 9, 9))] if self.calls % self.every == 0 else []

    path = write_meeting(tmp_path / "call.mp4", [slides_frame(page=i) for i in range(24)], 2, tone(12, 300, 16_000))
    assert screenread.choose_detector(path, 24, [Sees("now and then", 2), Sees("always", 1)]).name == "always"
    assert screenread.choose_detector(path, 24, [Sees("always", 1), Sees("also always", 1)]).name == "always"  # a tie: the first
    assert screenread.choose_detector(path, 24, [Sees("seldom", 4)]) is None


# ---------------------------------------------------------------------------------------------
# Names as Teams writes them


def test_labels_written_last_first_or_cut_short_are_one_name_each():
    Line = screenread.Line

    def read(*texts, at=(4, 20, 60, 30)):
        return [(k, [Line(text, 0.9, at)]) for k, text in enumerate(texts)]

    assert [screenread.spelled(label) for label in ("Hopper, Grace", "Hopper, Gr...", "Turing, ..", "Turing, A…", "Grace Hopper", "Ada")] == [
        "Grace Hopper", "Gr… Hopper", "… Turing", "A… Turing", "Grace Hopper", "Ada"]
    # Grace's label is cut short most of the time and whole now and then: she is one person, by
    # her whole name. Alan's is never whole: what was read of it, marked as cut.
    names = screenread._names([read(*["Hopper, Gr..."] * 12, "Hopper, Grace", "Hopper, Gr..", "Hopper, Grace"),
                               read(*["Turing, A..."] * 6, "Turing, ..", "Turing, A..."), read("Lovelace, Ada", "Lovelace, Ada")])
    assert [set(found.values()) for found in names] == [{"Grace Hopper"}, {"A… Turing"}, {"Ada Lovelace"}]
    # Two people of one surname, on two tiles at once, stay two, whole or cut.
    two = screenread._names([read("Lee, Ann", "Lee, A...", "Lee, Ann"), read("Lee, Bo", "Lee, B...", "Lee, Bo")])
    assert [set(found.values()) for found in two] == [{"Ann Lee"}, {"Bo Lee"}]
    # The icon beside the name, read as a character, is no name: the tile of the person
    # recording, which has only icons, is a tile without one.
    lone = screenread._names([[(k, [Line("三", 0.9, (16, 7, 49, 16))]) for k in range(8)]])
    assert lone == [{}]


def test_an_initial_is_no_cut_and_a_tag_stays_after_the_name():
    Line = screenread.Line

    def read(*texts, at=(4, 20, 60, 30)):
        return [(k, [Line(text, 0.9, at)]) for k, text in enumerate(texts)]

    # One dot after a letter is an initial, in Meet's names as in Teams': only two dots or more,
    # or an ellipsis, say a label was cut short.
    assert [screenread.spelled(label) for label in ("Ada L.", "Lovelace, A.", "Lovelace, A..", "Ada Lovelace (she/her)")] == [
        "Ada L.", "A. Lovelace", "A… Lovelace", "Ada Lovelace (she/her)"]
    # A tag after the name ("External", "Guest") stays after it, and isn't the first name.
    assert [screenread.spelled(label) for label in ("Hopper, Grace (External)", "Hopper, Grace [Guest]", "Hopper, Gr... (External)")] == [
        "Grace Hopper (External)", "Grace Hopper [Guest]", "Gr… Hopper (External)"]
    names = screenread._names([read(*["Ada L."] * 5), read(*["Hopper, Grace (External)"] * 5)])
    assert [set(found.values()) for found in names] == [{"Ada L."}, {"Grace Hopper (External)"}]
    # Teams' label cut short is sometimes read with one dot: that reading is no whole name, so
    # the name stays cut.
    names = screenread._names([read(*["Turing, A..."] * 6, "Turing, A.", "Turing, A.", "Turing, A.")])
    assert set(names[0].values()) == {"A… Turing"}


def test_a_name_the_screen_showed_cut_short_is_the_whole_one_it_fits():
    assert naming.fits("Gr… Hopper", "Grace Hopper") and naming.fits("… Turing", "alan turing") and naming.fits("A… Turing", "Alan Turing")
    assert not naming.fits("Gr… Hopper", "Ada Lovelace") and not naming.fits("… Turing", "Alan Mathison Turing") and not naming.fits("Grace Hopper", "Grace Hopper")
    screen = {"voices": {"1000": {"speechMs": 60000, "aloneMs": 50000, "markedMs": 50000,
                                  "names": [{"name": "Gr… Hopper", "ms": 48000, "moments": []}], "together": {}}}}
    prints = {"voices": {"1001": {"seconds": 40.0, "matches": [{"name": "Grace Hopper", "score": 0.8, "pieces": [0.7] * 4}]}}}
    sidecar = {"names": {"evidence": {"r1": {"screen": screen}, "r2": {"voiceprint": prints}}}}
    claim = naming.claims(sidecar)["1000"][0]
    assert (claim["name"], claim["shown"]) == ("Grace Hopper", "Gr… Hopper") and "cut short" in claim["why"]
    # Two whole names it could be: neither is chosen.
    prints["voices"]["1002"] = {"seconds": 40.0, "matches": [{"name": "Greta Hopper", "score": 0.8, "pieces": [0.7] * 4}]}
    assert naming.claims(sidecar)["1000"][0]["name"] == "Gr… Hopper"
    # A name a person gave counts as one known.
    del prints["voices"]["1001"], prints["voices"]["1002"]
    sidecar["names"]["given"] = {"1005": {"name": "Grace Hopper", "at": 1}}
    assert naming.claims(sidecar)["1000"][0]["name"] == "Grace Hopper"


# ---------------------------------------------------------------------------------------------
# From an imported Teams meeting to named speakers


def teams_frames(schedule, step_ms=250):
    """Frames of a Teams strip from ``[(seconds, who is marked), ...]``. A participant who
    speaks has their microphone on, so the icon is gone and Grace's label has room to be whole."""
    out = []
    for seconds, who in schedule:
        labels = [WHOLE.get(name, LABELS[name]) if name == who else LABELS[name] for name in (ADA, GRACE, ALAN, BOT)]
        out += [strip_frame(labels, WHOLE.get(who, LABELS.get(who)))] * int(seconds * 1000 // step_ms)
    return out


@pytest.fixture(scope="module")
def teams_meeting(tmp_path_factory):
    """A Teams meeting of 70 s with a slide shared: Ada talks to 32 s, Grace from 34 to 66."""
    frames = teams_frames([(32, ADA), (2, None), (32, GRACE), (4, None)])
    sound = np.concatenate([tone(32, 300, 16_000), np.zeros(32_000, np.float32), tone(32, 600, 16_000), np.zeros(64_000, np.float32)])
    return write_meeting(tmp_path_factory.mktemp("teams") / "Planning.mp4", frames, 4, sound)


def test_an_imported_teams_meeting_ends_up_with_named_speakers(env, teams_meeting):
    env.reader.shapes.update(FakeReader(list(LABELS.values()) + list(WHOLE.values())).shapes)
    sid = import_meeting(env, teams_meeting)
    d = env.ui("GET", f"/sessions/{sid}").json()
    # The transcription, the reading of the screen, and the finding of the slides (test_slides_app.py).
    assert [(j["kind"], j["status"]) for j in d["jobs"]] == [("transcribe", "done"), ("screen", "done"), ("slides", "done")]
    assert d["jobs"][1]["info"] == "5 tiles on the screen, 4 with a name read. The transcript's speakers were told apart by the screen. 2 of 2 voices point at a name."
    rec = d["session"]["recordings"][0]
    rid = rec["id"]
    assert rec["speakersFrom"] == "screen" and [turn[2] for turn in rec["speakers"]] == [1000, 1001]
    # The labels' "Last, First" is the names' "First Last", and Grace's label, cut short but for
    # while she spoke, is her whole name.
    assert d["voiceNames"] == {"1000": ADA, "1001": GRACE}
    assert d["session"]["voices"] == [{"id": 1000, "name": ADA, "nameSource": "screen"}, {"id": 1001, "name": GRACE, "nameSource": "screen"}]
    read = d["who"]["screens"][rid]["read"]
    assert read["detector"] == "microsoft-teams" and read["frames"] == read["readFrames"] == 140
    # Every tile, with how long it was marked: Alan's name only ever cut short, and the tile of
    # the person recording, with no name on it.
    assert [(t["name"], t["markedMs"]) for t in read["tiles"]] == [(ADA, 32000), (GRACE, 32000), (None, 0), ("A… Turing", 0), (BOT, 0)]
    # The tile of each, as the later pictures of the speakers will take it: its box, where it was marked.
    stored = env.app.library.get(sid).screen_read(rid)["tiles"]
    ada = next(t for t in stored if t["name"] == ADA)
    assert near(ada["boxes"][0], strip_boxes(4)[0]) and [m[:2] for m in ada["marked"]] == [[0, 32000]]
