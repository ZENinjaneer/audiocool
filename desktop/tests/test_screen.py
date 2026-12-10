"""Reading a meeting's screen: finding the tiles and the one marked, whose tile is whose, how a
voice's speech falls against the marks, speakers told apart by the marks alone, and the whole
way from an imported video to named speakers. Every frame is drawn here (standins.py)."""

from __future__ import annotations

import io
import json

import av
import numpy as np
import pytest
from PIL import Image

from audiocool_desktop import naming, screen, screenread
from audiocool_desktop.library import Library
from conftest import PEOPLE, tone
from standins import FILLS, FakeReader, meeting_frame, tile_boxes, write_meeting

ADA, GRACE, ALAN, BOT = PEOPLE[:4]


def near(box, other, slack=4):
    return all(abs(a - b) <= slack for a, b in zip(box, other))


def frames_of(schedule, names=PEOPLE[:4], step_ms=500, **drawing):
    """Frames every ``step_ms`` from ``[(seconds, who is marked), ...]``, one stretch after another."""
    out = []
    for seconds, who in schedule:
        out += [meeting_frame(names, who, **drawing)] * int(seconds * 1000 // step_ms)
    return out


def watched(schedule, **drawing):
    reader = FakeReader(PEOPLE)
    seen = screenread.watch(enumerate(frames_of(schedule, **drawing)), screenread.GoogleMeet(), reader)
    return screenread.timeline(seen, 500), reader


# ---------------------------------------------------------------------------------------------
# The detector


def test_the_tiles_of_a_meeting_are_found_with_the_one_marked():
    detector = screenread.GoogleMeet()
    tiles = detector.tiles(meeting_frame(PEOPLE, GRACE))
    assert len(tiles) == 6 and all(near(tile.box, box) for tile, box in zip(tiles, tile_boxes(6)))  # in reading order
    assert [tile.marked for tile in tiles] == [False, True, False, False, False, False]
    # The name is looked for in the bottom strip of each tile, from its left.
    for tile in tiles:
        x0, y0, x1, y1 = tile.label
        assert x0 == tile.box[0] and y1 == tile.box[3] and tile.box[1] < y0 < y1 and x1 < tile.box[2]
    assert [tile.marked for tile in detector.tiles(meeting_frame(PEOPLE))] == [False] * 6
    # Two marked at once (two people talking) are both seen.
    assert [tile.marked for tile in detector.tiles(meeting_frame(PEOPLE, [ADA, "Barbara Liskov"]))] == [True, False, False, False, False, True]


def test_a_lone_tile_in_the_last_row_a_side_panel_and_a_bigger_picture():
    detector = screenread.GoogleMeet()
    four = detector.tiles(meeting_frame(PEOPLE[:4], BOT))
    assert len(four) == 4 and near(four[3].box, tile_boxes(4)[3]) and four[3].marked
    # A panel opens at the right: the tiles are narrower, and what the panel shows is no tile.
    panel = meeting_frame(PEOPLE, ADA, right=150)
    panel[60:300, 500:630] = FILLS[0]  # a block of messages in the panel
    found = detector.tiles(panel)
    assert len(found) == 6 and all(near(tile.box, box) for tile, box in zip(found, tile_boxes(6, right=150))) and found[0].marked
    # Twice the size (a 720p capture), two columns.
    big = detector.tiles(meeting_frame(PEOPLE[:4], GRACE, size=(1280, 720), columns=2))
    assert len(big) == 4 and all(near(tile.box, box) for tile, box in zip(big, tile_boxes(4, (1280, 720), 2))) and big[1].marked
    # One participant only.
    assert len(detector.tiles(meeting_frame([ADA], ADA, columns=1))) == 1


def test_a_picture_that_is_no_meeting_has_no_tiles():
    detector = screenread.GoogleMeet()
    noise = np.random.default_rng(0).integers(0, 255, (360, 640, 3), dtype=np.uint8)
    assert detector.tiles(noise) == []
    page = np.full((360, 640, 3), 250, np.uint8)  # a page of text: light, with dark lines
    page[40:320:12, 60:580] = 30
    assert detector.tiles(page) == []
    assert detector.tiles(np.zeros((360, 640, 3), np.uint8)) == []
    # Back on a meeting, the same detector finds it again (it remembers the background between frames).
    assert len(detector.tiles(meeting_frame(PEOPLE))) == 6


def test_the_stand_in_reads_the_names_it_knows():
    reader = FakeReader(PEOPLE)
    for tile, name in zip(screenread.GoogleMeet().tiles(meeting_frame(PEOPLE)), PEOPLE):
        x0, y0, x1, y1 = tile.label
        lines = reader.read(meeting_frame(PEOPLE)[y0:y1, x0:x1])
        assert [line.text for line in lines] == [name] and lines[0].score > 0.9 and lines[0].box[0] < 14


# ---------------------------------------------------------------------------------------------
# From frames to a timeline


def test_watching_gives_each_name_the_stretches_its_tile_was_marked():
    tiles, reader = watched([(20, ADA), (5, None), (20, GRACE), (10, ADA), (5, None)])
    assert [(t["name"], t["marked"], t["seenMs"]) for t in tiles] == [
        (ADA, [[0, 20000, 0], [45000, 55000, 0]], 60000),
        (GRACE, [[25000, 45000, 0]], 60000),
        (ALAN, [], 60000),  # never spoke, as far as the screen shows: a participant all the same
        (BOT, [], 60000),
    ]
    assert near(tiles[0]["boxes"][0], tile_boxes(4)[0]) and len(tiles[0]["boxes"]) == 1
    # The labels don't change, so they are read a few times, not at every frame: each tile once
    # it has been there for two frames, twice more ten seconds apart, then every thirty.
    assert reader.calls == 4 * 4


def test_a_covered_label_and_tiles_that_move_are_the_same_people():
    # A pop-up covers the end of Grace's name for 20 s; then a side panel opens and every tile moves.
    schedule = [(10, GRACE), (20, GRACE), (15, ADA), (15, GRACE)]
    frames = (frames_of(schedule[:1]) + frames_of(schedule[1:2], cover=GRACE) + frames_of(schedule[2:3]) + frames_of(schedule[3:], right=150))
    reader = FakeReader(PEOPLE)
    tiles = screenread.timeline(screenread.watch(enumerate(frames), screenread.GoogleMeet(), reader), 500)
    assert [t["name"] for t in tiles] == [GRACE, ADA, ALAN, BOT]
    grace = tiles[0]
    assert [stretch[:2] for stretch in grace["marked"]] == [[0, 30000], [45000, 60000]]
    assert len(grace["boxes"]) == 2 and [stretch[2] for stretch in grace["marked"]] == [0, 1]  # where the tile was, each time
    assert near(grace["boxes"][0], tile_boxes(4)[1]) and near(grace["boxes"][1], tile_boxes(4, right=150)[1])


def test_two_people_swapping_tiles_are_followed_by_their_names():
    """Meeting apps reorder the grid; who a tile is, is what its label says at the time."""
    swapped = [GRACE, ADA, ALAN, BOT]
    frames = frames_of([(30, ADA)]) + frames_of([(30, ADA)], names=swapped)
    tiles = screenread.timeline(screenread.watch(enumerate(frames), screenread.GoogleMeet(), FakeReader(PEOPLE)), 500)
    ada = next(t for t in tiles if t["name"] == ADA)
    # Marked throughout, first at the left tile and then at the second. The label is read every
    # ten seconds, so the change is placed within five of when it happened.
    assert ada["marked"][0][0] == 0 and ada["marked"][-1][1] == 60000 and sum(e - s for s, e, _ in ada["marked"]) >= 50000
    assert len(ada["boxes"]) == 2 and next(t for t in tiles if t["name"] == GRACE)["marked"] != []


def test_readings_of_one_label_are_brought_to_one_spelling():
    Line = screenread.Line

    def read(*texts, at=(4, 20, 60, 30)):
        return [(k, [Line(text, 0.9, at)]) for k, text in enumerate(texts)]

    # A misread letter now and then, and the label's end covered: one name, as it is mostly read.
    names = screenread._names([read("Grace Hopper", "Grace Hopper", "Grace Hoppor", "Grace Ho", "Grace Hopper"), read("Alan Turing", "Alan Turing")])
    assert set(names[0].values()) == {"Grace Hopper"} and set(names[1].values()) == {"Alan Turing"}
    # Text that passes in front of a tile elsewhere than its label is not its name.
    with_tooltip = [(k, [Line("Grace Hopper", 0.9, (4, 20, 60, 30))] + ([Line("Turn on captions", 0.95, (90, 8, 170, 18))] if k % 2 else [])) for k in range(6)]
    assert set(screenread._names([with_tooltip])[0].values()) == {"Grace Hopper"}
    # Two people with nearly one name, on two tiles at once, stay two.
    two = screenread._names([read("Ann Lee", "Ann Lee", "Ann Lee"), read("Anna Lee", "Anna Lee", "Anna Lee")])
    assert set(two[0].values()) == {"Ann Lee"} and set(two[1].values()) == {"Anna Lee"}
    # Something read once in a long meeting is nobody's name.
    once = screenread._names([read(*["Grace Hopper"] * 60, "Turn on captions")])[0]
    assert set(once.values()) == {"Grace Hopper"} and 60 not in once


# ---------------------------------------------------------------------------------------------
# Speech against the marks


def test_a_voices_speech_is_measured_against_the_marks():
    tiles, _ = watched([(40, ADA), (40, GRACE), (20, ADA), (20, ALAN)])
    # Voice 7 is Ada (and speaks on a second after her mark has moved); voice 8 is Grace, who
    # also says a few words while Ada has the floor. Nobody in the recording speaks while Alan's tile is marked.
    turns = [(0, 41000, 7), (41000, 80000, 8), (80000, 100000, 7), (10000, 12000, 8)]
    found = screenread.measure(tiles, turns)
    ada, grace = found["voices"]["7"], found["voices"]["8"]
    # The speech a voice has to itself, a second into each stretch (the mark lags), while a tile is marked.
    assert (ada["speechMs"], ada["aloneMs"], ada["markedMs"]) == (61000, 56000, 56000)
    assert [(n["name"], n["ms"]) for n in ada["names"]] == [(ADA, 55000), (GRACE, 1000)]
    assert [(n["name"], n["ms"]) for n in grace["names"]] == [(GRACE, 38000)] and grace["speechMs"] == 41000
    assert ada["together"] == {"8": 2000} and grace["together"] == {"7": 2000}
    # Moments to show: a few, spread out, each with the tile's place at that moment.
    moments = ada["names"][0]["moments"]
    assert len(moments) == 4 and moments[0]["t"] < 5000 and moments[-1]["t"] > 95000 and all(near(m["box"], tile_boxes(4)[0]) for m in moments)
    assert all(not 10000 <= m["t"] < 12000 for m in moments)  # never while somebody else was speaking too
    by_name = {t["name"]: t for t in found["tiles"]}
    assert (by_name[ADA]["markedMs"], by_name[ADA]["silentMs"]) == (60000, 0)
    assert (by_name[ALAN]["markedMs"], by_name[ALAN]["silentMs"]) == (20000, 20000)  # marked, and not a word in the recording
    assert (by_name[BOT]["markedMs"], by_name[BOT]["silentMs"]) == (0, 0)
    # What the resolver makes of it.
    claims = naming.screen_claims(found)
    assert [(v, c[0]["name"], c[0]["strong"], c[0]["confidence"]) for v, c in sorted(claims.items())] == [("7", ADA, True, 0.982), ("8", GRACE, True, 1.0)]
    # Without speaker turns there is nothing to measure against: every mark is "silent".
    bare = screenread.measure(tiles, [])
    assert bare["voices"] == {} and [(t["name"], t["markedMs"], t["silentMs"]) for t in bare["tiles"]] == [(ADA, 60000, 60000), (GRACE, 40000, 40000), (ALAN, 20000, 20000), (BOT, 0, 0)]


def words(start_ms, texts, every=400, lasts=300):
    """A transcript line of words said one after another."""
    return {"s": start_ms, "e": start_ms + (len(texts) - 1) * every + lasts, "t": " ".join(texts),
            "w": [i * every for i in range(len(texts))], "we": [i * every + lasts for i in range(len(texts))]}


def test_words_go_to_whoever_the_screen_marked_and_lines_are_cut_where_that_changes():
    tiles = [{"name": ADA, "boxes": [[0, 0, 9, 9]], "marked": [[1000, 8000, 0]]}, {"name": GRACE, "boxes": [[9, 0, 18, 9]], "marked": [[9500, 16000, 0]]}]
    # One line in which Ada speaks to 7.9 s and Grace answers from 8.4 s; the app marks Grace only at 9.5 s.
    line = words(0, [f"a{i}" for i in range(20)])
    line["w"] += [8400 + i * 400 for i in range(10)]
    line["we"] += [8400 + i * 400 + 300 for i in range(10)]
    line["t"] += " " + " ".join(f"g{i}" for i in range(10))
    line["e"] = 12300
    lines, who = screenread.speakers(tiles, [line, {"s": 13000, "e": 15000, "t": "untimed words"}, words(30000, ["later", "on"])])
    assert who == [0, 1, 1, -1]  # Ada, Grace, Grace (a line without word timing, whole), nobody marked
    assert lines[0]["t"] == " ".join(f"a{i}" for i in range(20)) and (lines[0]["s"], lines[0]["e"]) == (0, 7900)
    # Grace's first words came before her mark did: they are hers from the pause on.
    assert lines[1]["t"] == " ".join(f"g{i}" for i in range(10)) and (lines[1]["s"], lines[1]["e"]) == (8400, 12300)
    assert lines[1]["w"] == [i * 400 for i in range(10)] and lines[1]["we"][0] == 300 and lines[0]["w"][:3] == [0, 400, 800]
    assert lines[2] == {"s": 13000, "e": 15000, "t": "untimed words"} and lines[3]["t"] == "later on"
    # Every word is still there, in order, and the lines are still a valid transcript.
    from audiocool_desktop import sessionfmt as fmt
    assert fmt.validate_transcript(lines) == lines
    assert " ".join(seg["t"] for seg in lines) == f"{line['t']} untimed words later on"
    # Done again on its own result (the screen read anew, say), nothing moves.
    assert screenread.speakers(tiles, lines) == (lines, who)


def test_marks_that_flicker_or_come_for_a_moment_dont_cut_a_line():
    line = words(0, [f"w{i}" for i in range(40)])  # one person talking for 16 s
    steady = [{"name": ADA, "boxes": [[0, 0, 9, 9]], "marked": [[500, 6000, 0], [6800, 16000, 0]]},  # the mark drops out for 0.8 s
              {"name": GRACE, "boxes": [[9, 0, 18, 9]], "marked": [[9000, 9500, 0]]}]  # a cough at another tile
    lines, who = screenread.speakers(steady, [line])
    assert who == [0] and lines == [line]
    # A real change of speaker, there and back, cuts it in three.
    turns = [{"name": ADA, "boxes": [[0, 0, 9, 9]], "marked": [[500, 6000, 0], [11000, 16000, 0]]}, {"name": GRACE, "boxes": [[9, 0, 18, 9]], "marked": [[6000, 11000, 0]]}]
    lines, who = screenread.speakers(turns, [line])
    assert who == [0, 1, 0] and [len(seg["w"]) for seg in lines] == [15, 13, 12]
    assert screenread.speakers(turns, lines) == (lines, who)
    # A screen on which nothing was ever marked tells nothing.
    assert screenread.speakers([{"name": ADA, "boxes": [[0, 0, 9, 9]], "marked": []}], [line]) is None


# ---------------------------------------------------------------------------------------------
# The kept copy of a video's picture


@pytest.fixture(scope="module")
def meeting(tmp_path_factory):
    """A recorded meeting of 70 s: Ada talks to 32 s, Grace from 34 to 66, each a tone of her own."""
    schedule = [(32, ADA), (2, None), (32, GRACE), (4, None)]
    frames = frames_of(schedule, step_ms=250)
    sound = np.concatenate([tone(32, 300, 16_000), np.zeros(32_000, np.float32), tone(32, 600, 16_000), np.zeros(64_000, np.float32)])
    return write_meeting(tmp_path_factory.mktemp("meeting") / "Weekly sync.mp4", frames, 4, sound)


def test_the_picture_of_a_video_is_kept_at_two_frames_a_second(meeting, tmp_path):
    info = screen.keep(meeting, tmp_path / "screen-1.mp4")
    assert {k: info[k] for k in ("file", "fps", "width", "height", "frames")} == {"file": "screen-1.mp4", "fps": 2, "width": 640, "height": 360, "frames": 140}
    assert info["bytes"] == (tmp_path / "screen-1.mp4").stat().st_size < meeting.stat().st_size
    assert info["source"] == {"codec": "h264", "width": 640, "height": 360, "fps": 4.0}
    assert [p.name for p in tmp_path.iterdir()] == ["screen-1.mp4"]  # nothing left beside it
    with av.open(str(tmp_path / "screen-1.mp4")) as copy:
        assert [s.type for s in copy.streams] == ["video"]  # no sound in it
    # Frame k is the picture k / 2 seconds in: Ada marked up to 32 s, then nobody, then Grace.
    detector = screenread.GoogleMeet()
    seen = {k: [tile.marked for tile in detector.tiles(picture)] for k, picture in screen.frames(tmp_path / "screen-1.mp4")}
    assert sorted(seen) == list(range(140))
    assert seen[0] == seen[63] == [True, False, False, False] and seen[64] == seen[67] == [False] * 4 and seen[68] == seen[131] == [False, True, False, False]
    assert [k for k, _ in screen.frames(tmp_path / "screen-1.mp4", start=100, step=10)] == [100, 110, 120, 130]
    picture = screen.frame_at(tmp_path / "screen-1.mp4", 40_250)
    assert picture.shape == (360, 640, 3) and np.abs(picture.astype(int) - meeting_frame(PEOPLE[:4], GRACE)).mean() < 6
    assert screen.frame_at(tmp_path / "screen-1.mp4", 70_000) is None
    assert screen.name_for("recording-3.m4a") == "screen-3.mp4" and screen.FILE_NAME.fullmatch("screen-12.mp4")


def test_a_file_without_a_picture_keeps_none(tmp_path):
    from audiocool_desktop import audio

    audio.encode_aac(tone(2.0), tmp_path / "sound.m4a")
    assert screen.keep(tmp_path / "sound.m4a", tmp_path / "screen-1.mp4") is None
    (tmp_path / "junk.mp4").write_bytes(b"not a video at all" * 100)
    assert screen.keep(tmp_path / "junk.mp4", tmp_path / "screen-1.mp4") is None
    assert sorted(p.name for p in tmp_path.iterdir()) == ["junk.mp4", "sound.m4a"]


def test_a_wide_picture_is_scaled_down_and_a_capture_that_stood_still_keeps_its_times(tmp_path):
    frames = [np.full((120, 2400, 3), 40 + 20 * i, np.uint8) for i in range(4)]
    write_meeting(tmp_path / "wide.mp4", frames, 2, tone(2, 300, 16_000))
    info = screen.keep(tmp_path / "wide.mp4", tmp_path / "screen-1.mp4")
    assert (info["width"], info["height"], info["frames"]) == (1920, 96, 4)
    # A recorder that writes no frame while nothing moves: three frames, then nothing for 3 s, then two more.
    shades = [np.full((120, 160, 3), shade, np.uint8) for shade in (40, 80, 120, 160, 200)]
    write_meeting(tmp_path / "still.mp4", shades, 2, tone(6, 300, 16_000), at=[0, 1, 2, 9, 10])
    info = screen.keep(tmp_path / "still.mp4", tmp_path / "screen-2.mp4")
    seen = [round(float(picture.mean()) / 40) * 40 for _, picture in screen.frames(tmp_path / "screen-2.mp4")]
    assert info["frames"] == 11 and seen == [40, 80, 120, 120, 120, 120, 120, 120, 120, 160, 200]  # the gap shows what was last on the screen


# ---------------------------------------------------------------------------------------------
# From an imported video to named speakers


def import_meeting(env, meeting, **more):
    r = env.ui("POST", "/import/path", json={"path": str(meeting), **more})
    assert r.status_code == 201, r.text
    env.wait_jobs()
    return r.json()["id"]


def test_an_imported_meeting_ends_up_with_named_speakers_without_being_asked(env, meeting):
    sid = import_meeting(env, meeting)
    d = env.ui("GET", f"/sessions/{sid}").json()
    # Three jobs ran by themselves: the default model's transcription, the reading of the screen, and
    # the finding of the slides (test_slides_app.py).
    assert [(j["kind"], j["status"]) for j in d["jobs"]] == [("transcribe", "done"), ("screen", "done"), ("slides", "done")]
    assert d["jobs"][1]["info"] == "4 tiles on the screen, 4 with a name read. The transcript's speakers were told apart by the screen. 2 of 2 voices point at a name."
    rec = d["session"]["recordings"][0]
    rid = rec["id"]
    # The model doesn't tell speakers apart: the screen did, and says so.
    assert rec["speakersFrom"] == "screen" and d["summary"]["recordings"][0]["speakersFrom"] == "screen"
    assert [t["t"] for t in rec["transcript"]] == ["First half by fake-best.", "Second half by fake-best."]
    assert [turn[2] for turn in rec["speakers"]] == [1000, 1001] and d["speakers"] == {rid: [1000, 1001]}
    # And the names on the tiles were applied, marked as the screen's.
    assert d["voiceNames"] == {"1000": ADA, "1001": GRACE}
    assert d["session"]["voices"] == [{"id": 1000, "name": ADA, "nameSource": "screen"}, {"id": 1001, "name": GRACE, "nameSource": "screen"}]
    who = d["who"]["voices"]
    assert [(who[v]["name"], who[v]["source"], who[v]["suggestions"]) for v in ("1000", "1001")] == [(ADA, "screen", []), (GRACE, "screen", [])]
    assert who["1000"]["confidence"] > 0.95 and "tile was marked as speaking" in who["1000"]["why"]
    md = env.ui("GET", f"/sessions/{sid}/export.md").text
    assert f"_Speaker names not confirmed by a person: {ADA} (from the screen), {GRACE} (from the screen)._" in md
    assert f"- [00:00] **{ADA}:** First half by fake-best.\n- [00:35] **{GRACE}:** Second half by fake-best.\n" in md
    # What is known of the screen: the copy kept, and every tile with how long it was marked.
    shown = d["who"]["screens"][rid]
    entry = env.app.library.get(sid)
    assert shown["kept"] == {"fps": 2, "width": 640, "height": 360, "frames": 140, "bytes": (entry.folder / "screen-1.mp4").stat().st_size}
    assert shown["read"]["detector"] == "google-meet" and shown["read"]["frames"] == shown["read"]["readFrames"] == 140
    assert [(t["name"], t["markedMs"], t["silentMs"]) for t in shown["read"]["tiles"]] == [(ADA, 32000, 0), (GRACE, 32000, 0), (ALAN, 0, 0), (BOT, 0, 0)]
    # The phone hears of the transcription only, and gets the names in its own shapes.
    body = env.client.get(f"/api/v1/sessions/{sid}", headers=env.auth).json()
    assert [j["model"] for j in body["jobs"]] == ["fake-best"] and body["session"]["voices"][0]["name"] == ADA
    # The moments shown as evidence are pieces of the picture: the tile, cut out.
    moment = who["1001"]["evidence"][0]["moments"][0]
    r = env.ui("GET", f"/sessions/{sid}/screen/{rid}/frame", params={"t": moment["t"], "box": ",".join(map(str, moment["box"]))})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    piece = Image.open(io.BytesIO(r.content))
    assert near((0, 0) + piece.size, (0, 0, 204, 150), 8)
    whole = Image.open(io.BytesIO(env.ui("GET", f"/sessions/{sid}/screen/{rid}/frame", params={"t": 1000}).content))
    assert whole.size == (640, 360)
    for bad in ({"t": 70_000}, {"t": 1000, "box": "1,2,3"}, {"t": 1000, "box": "0,0,4,4"}, {"t": -5}):
        assert env.ui("GET", f"/sessions/{sid}/screen/{rid}/frame", params=bad).status_code in (400, 404), bad
    assert env.ui("GET", f"/sessions/{sid}/screen/nope/frame").status_code == 404


def test_names_from_the_screen_outlive_another_transcription_and_yours_outlive_them(env, meeting):
    sid = import_meeting(env, meeting)
    rid = env.app.library.get(sid).session["recordings"][0]["id"]
    # You correct one of them. It is yours now, and unmarked.
    assert env.ui("PUT", f"/sessions/{sid}/voices/1001", json={"name": "Grace Brewster Hopper"}).status_code == 200
    reads = env.reader.calls
    # Transcribed again with another model: the screen was read already, so the speakers are told
    # apart as the transcript is stored, with no further job, and the names are as they were.
    env.ui("POST", f"/sessions/{sid}/transcribe", json={"model": "fake-fast", "recordingIds": None})
    env.wait_jobs()
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert [j["kind"] for j in d["jobs"]] == ["transcribe", "screen", "slides", "transcribe"] and env.reader.calls == reads
    assert d["session"]["recordings"][0]["transcript"][0]["t"] == "First half by fake-fast."
    assert d["session"]["voices"] == [{"id": 1000, "name": ADA, "nameSource": "screen"}, {"id": 1001, "name": "Grace Brewster Hopper"}]
    # The screen still says Grace Hopper, which is not what you called her: shown, not applied.
    assert [(s["name"], s["conflict"]) for s in d["who"]["voices"]["1001"]["suggestions"]] == [(GRACE, True)]
    # "Read the screen again" reads it afresh.
    jobs = env.ui("POST", f"/sessions/{sid}/who").json()["jobs"]
    assert [j["kind"] for j in jobs] == ["screen"]
    env.wait_jobs()
    assert env.reader.calls > reads and env.ui("GET", f"/sessions/{sid}").json()["voiceNames"] == {"1000": ADA, "1001": "Grace Brewster Hopper"}
    # The picture can be deleted: what was read from it stays, the frames go.
    folder = env.app.library.get(sid).folder
    d = env.ui("DELETE", f"/sessions/{sid}/screen/{rid}").json()
    assert not (folder / "screen-1.mp4").exists() and d["who"]["screens"][rid]["kept"] is None and d["who"]["screens"][rid]["read"]["detector"] == "google-meet"
    assert d["voiceNames"]["1000"] == ADA
    assert env.ui("GET", f"/sessions/{sid}/screen/{rid}/frame", params={"t": 1000}).status_code == 404
    assert env.ui("DELETE", f"/sessions/{sid}/screen/{rid}").status_code == 404
    assert env.ui("POST", f"/sessions/{sid}/who").json() == {"jobs": []}
    # The phone's part of the session has none of it.
    base = Library._base(env.app.library.get(sid))
    assert "voices" not in base and not {"speakers", "speakersFrom", "transcript"} & set(base["recordings"][0])


def test_voices_a_model_heard_are_named_by_the_screen_and_a_room_is_not(env, meeting):
    sid = import_meeting(env, meeting, transcribe=False)  # the screen is read all the same
    d = env.ui("GET", f"/sessions/{sid}").json()
    rid = d["session"]["recordings"][0]["id"]
    assert [(j["kind"], j["status"]) for j in d["jobs"]] == [("screen", "done"), ("slides", "done")] and d["voiceNames"] == {}
    assert d["jobs"][0]["info"] == "4 tiles on the screen, 4 with a name read."
    # A model that tells voices apart: two people in turn. Its turns are kept; the screen names them.
    lines = [{"s": 0, "e": 32000, "t": "first"}, {"s": 34000, "e": 66000, "t": "second"}]
    env.app.library.set_transcript(sid, rid, lines, model="talkers", model_name="Talkers", line_voices=[0, 1])
    env.app.name_voices(sid, rid)
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert "speakersFrom" not in d["session"]["recordings"][0]
    assert d["voiceNames"] == {"1000": ADA, "1001": GRACE} and d["who"]["voices"]["1000"]["source"] == "screen"
    # Three voices, two of them at Grace's tile: a room (tests/test_rooms.py). Neither is given her name.
    lines = [{"s": 0, "e": 32000, "t": "first"}, {"s": 34000, "e": 50000, "t": "second"}, {"s": 50000, "e": 66000, "t": "third"}]
    env.app.library.set_transcript(sid, rid, lines, model="talkers", model_name="Talkers", line_voices=[0, 1, 2])
    env.app.name_voices(sid, rid)
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert d["voiceNames"] == {"1000": ADA, "1001": f"Speaker 2 ({GRACE}'s tile)", "1002": f"Speaker 3 ({GRACE}'s tile)"}
    assert d["who"]["rooms"] == [{"name": GRACE, "voices": [1001, 1002], "recording": rid, "person": None, "asked": True, "sameSpeaker": True}]
    # You may say both are her: one person the model heard as two. They are one in the exports then.
    for voice in ("1001", "1002"):
        d = env.ui("POST", f"/sessions/{sid}/voices/{voice}/suggestion", json={"name": GRACE, "accept": True}).json()
    assert d["voiceNames"] == {"1000": ADA, "1001": GRACE, "1002": GRACE}
    assert f"**{GRACE}:** second\n- [00:50] third\n" in env.ui("GET", f"/sessions/{sid}/export.md").text


def test_keeping_the_picture_can_be_switched_off(env, meeting):
    assert env.ui("GET", "/settings").json()["keepScreen"] is True
    assert env.ui("PUT", "/settings", json={"keepScreen": False}).json()["keepScreen"] is False
    assert env.ui("PUT", "/settings", json={"keepScreen": "no"}).status_code == 400
    sid = import_meeting(env, meeting)
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert [j["kind"] for j in d["jobs"]] == ["transcribe"] and d["who"]["screens"] == {} and d["voiceNames"] == {}
    entry = env.app.library.get(sid)
    assert sorted(p.name for p in entry.folder.iterdir()) == ["audiocool-desktop.json", "notes.md", "recording-1.m4a", "session.json"]
    assert "screen" not in entry.sidecar


def test_a_video_that_shows_no_meeting(env, tmp_path):
    rng = np.random.default_rng(1)
    frames = [rng.integers(0, 255, (120, 160, 3), dtype=np.uint8) for _ in range(40)]
    sid = import_meeting(env, write_meeting(tmp_path / "holiday.mp4", frames, 4, tone(10, 300, 16_000)))
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert d["jobs"][1]["info"] == "No meeting was found on the screen: it shows no layout this can read."
    rid = d["session"]["recordings"][0]["id"]
    assert d["who"]["screens"][rid]["read"]["detector"] is None and d["voiceNames"] == {} and "speakers" not in d["session"]["recordings"][0]


# ---------------------------------------------------------------------------------------------
# The real reader's parts that need no model


def test_the_readers_models_are_pinned_and_its_line_finder_cuts_lines():
    for repo, revision, files in (screenread.FIND, screenread.RECOGNIZE):
        assert repo.startswith("PaddlePaddle/") and len(revision) == 40
        assert all(size > 0 and len(digest) == 64 for size, digest in files.values()) and "model.safetensors" in files
    likely = np.zeros((40, 300), bool)
    likely[10:16, 20:120] = True  # a line...
    likely[10:16, 180:260] = True  # ...and, far to its right, another
    likely[28:33, 20:90] = True
    likely[28:33, 96:140] = True  # two words of one line
    assert screenread.PaddleReader._lines(likely) == [(20, 10, 120, 16), (180, 10, 260, 16), (20, 28, 140, 33)]
    assert screenread.PaddleReader._lines(np.zeros((40, 300), bool)) == []


def test_a_stored_timeline_is_plain_data(env, meeting):
    sid = import_meeting(env, meeting, transcribe=False)
    entry = env.app.library.get(sid)
    read = entry.screen_read(entry.session["recordings"][0]["id"])
    assert json.loads(json.dumps(read)) == read and read["stepMs"] == 500 and read["reader"] == "stand-in reader"
    assert [t["name"] for t in read["tiles"]] == [ADA, GRACE, ALAN, BOT]
