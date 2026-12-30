"""Finding the slides in a meeting's screen video (slides.py): where the shared content is, each
slide with the stretch it was up and the moment its picture is taken from, slides shown again,
and what is passed over. Every meeting is drawn here (drawn_meetings.py) and encoded as a kept
copy is, so the finder sees real compression."""

from __future__ import annotations

import json

import av
import numpy as np
import pytest
import teams_frames

from audiocool_desktop import audio, screen, slides
from conftest import tone
from drawn_meetings import Meeting, deck_slide, write

SIZE = (480, 270)


def near(box, other, slack=4):
    return all(abs(a - b) <= slack for a, b in zip(box, other))


def overlap(entry, shown) -> int:
    return max(min(entry["end"], shown.end) - max(entry["t"], shown.t), 0)


def found_for(result, shown):
    """The entry that covers most of a slide's stretch."""
    best = max(result["slides"], key=lambda e: overlap(e, shown), default=None)
    assert best is not None and overlap(best, shown) > 0, f"slide {shown.slide} at {shown.t} ms not found"
    return best


def picture(path, entry) -> np.ndarray:
    x0, y0, x1, y1 = entry["box"]
    return screen.frame_at(path, entry["shot"])[y0:y1, x0:x1].astype(np.int16)


def recorded(tmp_path_factory, name: str, meeting: Meeting):
    path = tmp_path_factory.mktemp("slides") / f"{name}.mp4"
    info = write(meeting.frames, path)
    return path, info, meeting


@pytest.fixture(scope="module")
def presentation(tmp_path_factory):
    """A meeting with a strip of tiles over a deck: a slide up from the very start, a pointer
    over one, one that builds line by line, a pop-up over one, an earlier slide shown again, a
    video playing in one, a quick flip through three, and a layout change (the tiles move to a
    column) while one slide is up."""
    m = Meeting(size=SIZE)
    m.show(0, 8)
    m.show(1, 12, pointer=True)
    m.show(2, 16, lines=[(0, 1), (4, 2), (8, 3), (12, 5)])
    m.show(3, 12, popup=(4, 8))
    m.show(1, 6)
    m.show(4, 10, video=True)
    for flipped in (6, 7, 8):
        m.show(flipped, 1.5, counts=False)
    m.show(5, 8)
    m.show(5, 8, layout="column")
    m.show(9, 6, layout="column")
    path, info, m = recorded(tmp_path_factory, "presentation", m)
    return path, info, m, slides.find(path, info)


def test_each_slide_is_found_with_its_times_and_the_box_of_the_slide_alone(presentation):
    path, info, m, result = presentation
    assert result["method"] == slides.METHOD and result["frames"] == info["frames"] and result["stepMs"] == 500
    json.dumps(result)  # plain data
    by_slide = {}
    for shown in m.truth:
        entry = found_for(result, shown)
        by_slide.setdefault(shown.slide, []).append(entry)
        if shown.slide != 5:  # (shown in two layouts: see below)
            assert abs(entry["t"] - shown.t) <= 1000 and abs(entry["end"] - shown.end) <= 1500, (shown, entry)
            assert near(entry["box"], shown.box), (shown, entry)
        assert entry["t"] <= entry["shot"] < entry["end"]
    # The slides in order, none overlapping, nothing found that wasn't shown: the flipped-through
    # ones are passed over, and the layout change doesn't make a slide of its own.
    entries = result["slides"]
    assert all(a["end"] <= b["t"] for a, b in zip(entries, entries[1:]))
    assert len(entries) == len({id(e) for found in by_slide.values() for e in found})
    flipped = (m.truth[6].end, m.truth[7].t)
    assert not any(e["t"] >= flipped[0] and e["end"] <= flipped[1] for e in entries)
    # Every box leaves out the toolbar and the tiles.
    for entry in entries:
        assert all(isinstance(v, int) for v in entry["box"])
        assert entry["box"][1] >= SIZE[1] // 15


def test_a_slide_shown_again_points_at_its_first_showing(presentation):
    _, _, m, result = presentation
    first, again = found_for(result, m.truth[1]), found_for(result, m.truth[4])
    assert first is not again and first["again"] is None
    assert again["again"] == result["slides"].index(first)
    assert sum(e["again"] is not None for e in result["slides"]) == 1


def test_a_slide_that_builds_is_one_slide_and_its_picture_is_the_whole_of_it(presentation):
    path, _, m, result = presentation
    shown = m.truth[2]
    entry = found_for(result, shown)
    assert abs(entry["t"] - shown.t) <= 1000 and abs(entry["end"] - shown.end) <= 1500
    assert entry["shot"] >= shown.t + 12_000  # after the last line came
    seen = picture(path, entry)
    height, width, _ = seen.shape
    whole, partial = deck_slide(2, width, height, lines=None), deck_slide(2, width, height, lines=3)
    assert np.abs(seen - whole).mean() < 0.5 * np.abs(seen - partial).mean()


def test_a_pointer_a_pop_up_and_a_video_dont_make_new_slides_or_spoil_the_picture(presentation):
    path, _, m, result = presentation
    # The pointer is over slide 1 in the second four seconds of every twelve: not in its picture.
    pointer = found_for(result, m.truth[1])
    assert ((pointer["shot"] - m.truth[1].t) // 500 // 8) % 3 != 1
    # The pop-up is up from four to eight seconds into slide 3: its picture is from outside that.
    popup = found_for(result, m.truth[3])
    assert not m.truth[3].t + 4000 <= popup["shot"] < m.truth[3].t + 8000
    for shown in m.truth[1], m.truth[3], m.truth[5]:  # one entry each
        assert sum(overlap(e, shown) > 0 for e in result["slides"]) == 1
    seen = picture(path, popup)
    height, width, _ = seen.shape
    assert np.abs(seen - deck_slide(3, width, height)).mean() < 6


def test_a_layout_change_under_one_slide_moves_the_box_and_isnt_a_new_slide(presentation):
    _, _, m, result = presentation
    strip, column = m.truth[6], m.truth[7]
    assert strip.slide == column.slide == 5 and strip.box != column.box
    there = [e for e in result["slides"] if overlap(e, strip) or overlap(e, column)]
    if len(there) == 1:
        assert abs(there[0]["t"] - strip.t) <= 1000 and abs(there[0]["end"] - column.end) <= 1500
    else:
        assert len(there) == 2 and there[1]["again"] == result["slides"].index(there[0])
    assert near(there[-1]["box"], column.box)
    assert near(found_for(result, m.truth[8])["box"], column.box)


def test_nothing_shared_in_a_grid_of_tiles_and_slides_only_while_something_is(tmp_path_factory):
    m = Meeting(size=SIZE, tiles=("camera", "room", "avatar", "logo", "camera", "avatar"))
    m.show(None, 20)
    m.show(0, 10)
    m.show(1, 10)
    m.show(None, 15)
    path, info, m = recorded(tmp_path_factory, "grid", m)
    result = slides.find(path, info)
    assert len(result["slides"]) == 2
    for shown, entry in zip(m.truth, result["slides"]):
        assert abs(entry["t"] - shown.t) <= 1000 and abs(entry["end"] - shown.end) <= 1500 and near(entry["box"], shown.box)
    # The grid alone, a camera on a still room and a still logo among the tiles: nothing.
    grid_only = Meeting(size=SIZE, tiles=("camera", "room", "avatar", "logo", "camera", "avatar")).show(None, 30)
    path, info, _ = recorded(tmp_path_factory, "grid-only", grid_only)
    assert slides.find(path, info)["slides"] == []


def test_a_still_gallery_of_tiles_after_the_sharing_stopped_is_no_slide(tmp_path_factory):
    # Teams, drawn (teams_frames.py): slides beside the strip of tiles, then the sharing stops and
    # the gallery shows everyone's tile, cameras off. The gallery changes (somebody joins, then
    # somebody speaks) and holds still each time, as a slide would; Meet's detector doesn't see
    # it, Teams' does, and so it is no slide.
    names = ["Lovelace, Ada", "Hopper, Grace", "Turing, Alan", "Dijkstra, Edsger", "Liskov, Barbara", "Knuth, Donald"]
    strip = teams_frames.strip_boxes(4)
    x0, y0, x1, y1 = area = (90, strip[0][3] + 20, teams_frames.SIZE[0] - 90, teams_frames.SIZE[1] - 20)
    frames = []
    for slide in range(2):
        frame = teams_frames.strip_frame(names[:4], slide=False)
        frame[y0:y1, x0:x1] = deck_slide(slide, x1 - x0, y1 - y0)
        frames += [frame] * 16
    for count, speaking in ((4, None), (6, None), (6, names[2])):
        frames += [teams_frames.gallery_frame(names[:count], speaking)] * 16
    path = tmp_path_factory.mktemp("slides") / "teams-gallery.mp4"
    result = slides.find(path, write(frames, path))
    assert [(e["t"], e["end"]) for e in result["slides"]] == [(0, 8000), (8000, 16000)]
    assert all(near(e["box"], area) for e in result["slides"])


@pytest.mark.parametrize("picked", [True, False])
def test_an_editor_shared_before_the_slideshow_makes_no_slide_of_a_part_of_it(tmp_path_factory, picked):
    # The deck is shared in its editor for a few seconds, then the slideshow starts. In the
    # editor a comment comes up in its pane, and (``picked``) the next slide is picked: what
    # changed then is the slide in the middle of the window, which the slideshow then shows
    # larger. No picture is made of that part of the editor; nor, when nothing but the comment
    # changed, of the editor in the slideshow's box (the slideshow wasn't there from the start).
    m = Meeting(size=SIZE)
    if picked:
        m.show(0, 4, editor=1.0)
        m.show(1, 4, editor=0.0)
    else:
        m.show(0, 7, editor=2.0)
    for slide in range(3):
        m.show(slide, 8)
    path, info, m = recorded(tmp_path_factory, "editor", m)
    result = slides.find(path, info)
    assert len(result["slides"]) == 3
    for shown, entry in zip(m.truth, result["slides"]):
        assert abs(entry["t"] - shown.t) <= 1000 and near(entry["box"], shown.box)


def test_dark_slides_beside_dark_bars_get_one_steady_box_around_the_slide(tmp_path_factory):
    m = Meeting(size=SIZE, bars=(24, 24, 26))  # grey bars as dark as the slides, which are blue
    for slide in range(4):
        m.show(slide, 6)
    path, info, m = recorded(tmp_path_factory, "dim", m)
    result = slides.find(path, info)
    assert len(result["slides"]) == 4
    assert len({tuple(e["box"]) for e in result["slides"]}) == 1 and near(result["slides"][0]["box"], m.truth[0].box)


def test_a_scrolled_page_gives_a_picture_only_where_it_rests_and_not_many(tmp_path_factory):
    m = Meeting(size=SIZE)
    m.show(0, 5)
    m.show(1, 39, scroll=(40, 3, 10))  # scrolls for three seconds, rests for ten, three times over
    path, info, m = recorded(tmp_path_factory, "scroll", m)
    result = slides.find(path, info)
    rests = [(5000 + 13_000 * i + 3000, 5000 + 13_000 * (i + 1)) for i in range(3)]
    paged = [e for e in result["slides"] if e["t"] >= 5000]
    assert 1 <= len(paged) <= 2  # no more than one picture each thirty seconds of a page that keeps moving
    for entry in paged:
        assert any(a <= entry["shot"] < b for a, b in rests)


def test_a_recording_of_a_deck_alone_is_all_shared_unless_told_otherwise(tmp_path_factory):
    m = Meeting(size=SIZE, app=False)
    for slide in range(3):
        m.show(slide, 8, video=slide == 1)  # (a video playing in a slide is no camera of a meeting)
    path, info, m = recorded(tmp_path_factory, "deck", m)
    result = slides.find(path, info)
    assert [e["box"] for e in result["slides"]] == [[0, 0, SIZE[0], SIZE[1]]] * 3
    assert [round(e["t"] / 1000) for e in result["slides"]] == [0, 8, 16]
    assert slides.find(path, info, no_meeting="none")["slides"] == []
    with pytest.raises(ValueError):
        slides.find(path, info, no_meeting="maybe")
    # One slide and nothing else, all the way through: one slide.
    held = Meeting(size=SIZE, app=False).show(4, 10)
    path, info, _ = recorded(tmp_path_factory, "held-deck", held)
    assert [(e["t"], e["end"]) for e in slides.find(path, info)["slides"]] == [(0, 10_000)]


def test_one_slide_held_all_through_a_meeting_isnt_found(tmp_path_factory):
    # What is shared is told by its changing; a slide that never changes, with the tiles beside
    # it, looks like any other still part of the window. (docs/desktop/slides.md says so.)
    path, info, _ = recorded(tmp_path_factory, "held", Meeting(size=SIZE).show(0, 30))
    assert slides.find(path, info)["slides"] == []


def test_short_and_odd_copies_progress_and_cancelling(tmp_path_factory, tmp_path):
    one = Meeting(size=SIZE).show(0, 0.5)
    path, info, _ = recorded(tmp_path_factory, "one", one)
    assert info["frames"] == 1 and slides.find(path, info)["slides"] == []
    # A few seconds, at an odd size (the copy's writer makes the sides even).
    few = Meeting(size=(321, 181), app=False).show(0, 4).show(1, 4)
    path, info, _ = recorded(tmp_path_factory, "few", few)
    assert (info["width"], info["height"]) == (320, 180)
    seen = []
    result = slides.find(path, {"fps": 2}, progress=lambda fraction, phase=None: seen.append(fraction))
    assert [e["t"] for e in result["slides"]] == [0, 4000] and result["frames"] == 16
    assert seen[0] == 0.0 and seen[-1] == 1.0 and seen == sorted(seen)
    with pytest.raises(slides.Cancelled):
        slides.find(path, info, cancelled=lambda: True)
    # A file with sound and no picture: no slides, and no error.
    sound = tmp_path / "screen-2.mp4"
    audio.encode_aac(tone(1.0), sound)
    assert slides.find(sound, {"fps": 2})["slides"] == []


def test_a_copy_that_cant_be_read_is_an_error_not_a_copy_without_slides(tmp_path_factory, tmp_path):
    # Not a video at all, or a copy cut off halfway (a disk error, a sync tool's partial copy):
    # the finder says so, rather than that the recording has no slides, so that slides found
    # before are kept.
    junk = tmp_path / "screen-1.mp4"
    junk.write_bytes(b"not a video" * 100)
    with pytest.raises(slides.Unreadable, match="screen-1.mp4"):
        slides.find(junk, {"fps": 2, "frames": 10})
    path, info, _ = recorded(tmp_path_factory, "whole", Meeting(size=SIZE, app=False).show(0, 4).show(1, 4))
    cut = tmp_path / "screen-3.mp4"
    cut.write_bytes(path.read_bytes()[:path.stat().st_size // 2])
    with pytest.raises(slides.Unreadable):
        slides.find(cut, info)
    assert len(slides.find(path, info)["slides"]) == 2


def test_a_copy_that_stops_decoding_partway_is_an_error(tmp_path_factory, monkeypatch):
    path, info, _ = recorded(tmp_path_factory, "partway", Meeting(size=SIZE, app=False).show(0, 4).show(1, 4))
    decode = av.container.InputContainer.decode

    def failing(self, *streams, **kwargs):
        for n, frame in enumerate(decode(self, *streams, **kwargs)):
            if n == 10:
                raise av.error.InvalidDataError(1094995529, "Invalid data found when processing input")
            yield frame

    monkeypatch.setattr(av.container.InputContainer, "decode", failing)
    with pytest.raises(slides.Unreadable, match="partway"):
        slides.find(path, info)
