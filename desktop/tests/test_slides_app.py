"""Keeping, serving and searching the slides found in a recording's kept picture: the job that
finds them (with a stand-in for the finder and for the reader of their words), where they are
kept, what the session page gets, finding them again, and what becomes of them when the video,
the recording or the session goes. Every frame is drawn here (slide_standins.py)."""

from __future__ import annotations

import io
import json

import numpy as np
import pytest
from PIL import Image

from audiocool_desktop import library as library_module
from audiocool_desktop.library import SIDECAR, SLIDES_DIR
from conftest import wait_for
from slide_standins import SLIDE_BOX, StandInFinder, StandInWords, presentation, slide_frame

BLUE, GREEN, RED = (30, 60, 160), (40, 140, 60), (170, 50, 40)
#: Three slides of 10 s each, the first shown again at the end: 40 s in all.
SHOWN = [(10, BLUE, "Quarterly plan"), (10, GREEN, "Budget lines"), (10, RED, "Open risks"), (10, BLUE, "Quarterly plan")]
WORDS = {BLUE: "Quarterly plan\nWhat we ship", GREEN: "Budget lines\nTravel", RED: "Open risks\nHiring"}
FOUND = [{"t": 0, "end": 10_000, "shot": 5_000, "box": SLIDE_BOX, "again": None},
         {"t": 10_000, "end": 20_000, "shot": 15_000, "box": SLIDE_BOX, "again": None},
         {"t": 20_000, "end": 30_000, "shot": 25_000, "box": SLIDE_BOX, "again": None},
         {"t": 30_000, "end": 40_000, "shot": 35_000, "box": SLIDE_BOX, "again": 0}]


@pytest.fixture(scope="module")
def talk(tmp_path_factory):
    return presentation(tmp_path_factory.mktemp("talk") / "Planning review.mp4", SHOWN)


def with_slides(env, finder=None, words=None):
    env.app.finder = finder or StandInFinder(FOUND)
    env.app.read_slide = words or StandInWords(WORDS)
    return env.app.finder


def import_talk(env, talk, **more) -> tuple[str, str]:
    r = env.ui("POST", "/import/path", json={"path": str(talk), **more})
    assert r.status_code == 201, r.text
    env.wait_jobs()
    sid = r.json()["id"]
    return sid, env.ui("GET", f"/sessions/{sid}").json()["session"]["recordings"][0]["id"]


def colour_of(data: bytes) -> np.ndarray:
    picture = np.asarray(Image.open(io.BytesIO(data)).convert("RGB"))
    return np.median(picture.reshape(-1, 3), axis=0)


def slide_files(env, sid) -> list[str]:
    folder = env.app.library.get(sid).folder / SLIDES_DIR
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


# ---------------------------------------------------------------------------------------------
# Found and kept


def test_an_imported_video_has_its_slides_found_and_kept_without_being_asked(env, talk):
    finder = with_slides(env)
    sid, rid = import_talk(env, talk)
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert [(j["kind"], j["status"]) for j in d["jobs"]] == [("transcribe", "done"), ("screen", "done"), ("slides", "done")]
    assert d["jobs"][2]["info"] == "4 slides found, 1 of them shown again. Words were read on 3 of 3."
    # The finder was given the kept copy and what is kept of it.
    entry = env.app.library.get(sid)
    assert finder.calls == [(str(entry.folder / "screen-1.mp4"), entry.screen_info(rid))]
    shown = d["slides"][rid]
    assert shown["at"] > 0 and [item["id"] for item in shown["items"]] == ["0", "10000", "20000", "30000"]
    first, last = shown["items"][0], shown["items"][3]
    assert (first["t"], first["end"], first["again"], last["again"]) == (0, 10_000, None, "0")
    assert (first["width"], first["height"]) == (SLIDE_BOX[2] - SLIDE_BOX[0], SLIDE_BOX[3] - SLIDE_BOX[1])
    assert first["url"].startswith(f"/ui/api/sessions/{sid}/slides/{rid}/slide-1-") and first["url"].endswith(".jpg")
    assert first["thumb"] == first["url"] + "?w=320"
    # The words read on each, and those of the first showing for the slide shown again.
    assert [item["text"] for item in shown["items"]] == [WORDS[BLUE], WORDS[GREEN], WORDS[RED], WORDS[BLUE]]
    assert env.app.read_slide.calls == 3
    # The pictures are files of their own in the session's slides folder, one for each slide.
    assert len(slide_files(env, sid)) == 4
    # Kept in the sidecar, by recording, as plain data.
    kept = json.loads((entry.folder / SIDECAR).read_text())["slides"][rid]
    assert kept["method"] == "stand-in finder" and kept["reader"] == "stand-in reader" and kept["textError"] is None
    assert [item["box"] for item in kept["items"]] == [SLIDE_BOX] * 4 and [item["shot"] for item in kept["items"]] == [5000, 15000, 25000, 35000]


def test_each_slide_is_served_as_it_was_shown_and_small(env, talk):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    items = env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"]
    for item, (_, fill, _) in zip(items, SHOWN):
        r = env.client.get(item["url"])
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and "immutable" in r.headers["cache-control"]
        assert Image.open(io.BytesIO(r.content)).size == (480, 270)
        assert np.abs(colour_of(r.content) - fill).max() < 12  # the slide that was up at its shot
        small = env.client.get(item["thumb"])
        assert small.status_code == 200 and small.headers["content-type"] == "image/jpeg"
        assert Image.open(io.BytesIO(small.content)).size == (320, 180)
    # A width it is narrower than already gives it as it is; widths that aren't one are refused.
    assert Image.open(io.BytesIO(env.client.get(items[0]["url"] + "?w=1000").content)).size == (480, 270)
    for bad in ("0", "abc", "-5", "99999", "8"):
        assert env.client.get(items[0]["url"] + f"?w={bad}").status_code == 400, bad
    # Only the slides' own pictures are served, by name, for the recording they are of.
    name = items[0]["url"].rsplit("/", 1)[1]
    assert env.ui("GET", f"/sessions/{sid}/slides/{rid}/slide-1-00000000-0.jpg").status_code == 404
    assert env.ui("GET", f"/sessions/{sid}/slides/nope/{name}").status_code == 404
    assert env.ui("GET", f"/sessions/{sid}/slides/{rid}/..%2F{SIDECAR}").status_code == 404
    assert env.ui("GET", f"/sessions/{sid}/slides/{rid}/session.json").status_code == 404


def test_a_recording_never_looked_at_has_no_slides_and_one_without_any_has_none(env, talk, tmp_path):
    with_slides(env, StandInFinder([]))
    sid, rid = import_talk(env, talk)
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert d["slides"] == {rid: {"at": d["slides"][rid]["at"], "items": []}}
    assert d["jobs"][2]["info"] == "No slides were found in the picture." and slide_files(env, sid) == []
    # A session from the phone, with no picture: not in ``slides``, and nothing to find them in.
    env.sync_with_audio()
    assert env.ui("GET", "/sessions/a1b2c3d4e5f6").json()["slides"] == {}
    r = env.ui("POST", "/sessions/a1b2c3d4e5f6/slides")
    assert r.status_code == 400 and "picture kept" in r.json()["error"]


def test_a_meeting_recorded_from_a_browser_has_its_slides_found_in_the_copy_made_of_its_pictures(env):
    from test_meeting import end, kept, picture, send, sound, start

    finder = with_slides(env, StandInFinder([{"t": 0, "end": 4000, "shot": 1000, "box": SLIDE_BOX, "again": None},
                                             {"t": 4000, "end": 8000, "shot": 6000, "box": SLIDE_BOX, "again": None}]))
    s = start(env, title="Planning review")
    sid, rid = s["sessionId"], s["recordingId"]
    env.app.jobs.stop()
    send(env, s, sound((8, None, 300)), 0)
    for k in range(16):
        fill, words = (BLUE, "Quarterly plan") if k < 8 else (GREEN, "Budget lines")
        assert kept(env, s, k * 500, picture(slide_frame(fill, words)))["kept"]
    end(env, s)
    # Queued behind the reading of the screen, which makes the copy of the pictures first.
    assert [j["kind"] for j in env.app.jobs.for_session(sid)] == ["transcribe", "screen", "slides"]
    env.app.jobs.start()
    env.wait_jobs()
    folder = env.app.library.get(sid).folder
    assert [(j["kind"], j["status"]) for j in env.app.jobs.for_session(sid)] == [("transcribe", "done"), ("screen", "done"), ("slides", "done")]
    assert finder.calls[0][0] == str(folder / "screen-1.mp4") and not (folder / "screen-1.frames").exists()
    items = env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"]
    assert [item["text"] for item in items] == [WORDS[BLUE], WORDS[GREEN]]
    assert [np.abs(colour_of(env.client.get(item["url"]).content) - fill).max() < 12 for item, fill in zip(items, (BLUE, GREEN))] == [True, True]


def test_the_slides_job_makes_the_copy_itself_where_the_screen_job_didnt(env):
    from test_meeting import end, kept, picture, send, sound, start

    with_slides(env, StandInFinder([{"t": 0, "end": 2000, "shot": 1000, "box": None, "again": None}]))
    s = start(env)
    env.app.jobs.stop()
    send(env, s, sound((2, None, 300)), 0)
    for k in range(4):
        kept(env, s, k * 500, picture(slide_frame(RED, "Open risks")))
    end(env, s)
    for job in env.app.jobs.for_session(s["sessionId"]):
        if job["kind"] != "slides":
            env.app.jobs.cancel(job["id"])
    env.app.jobs.start()
    env.wait_jobs()
    items = env.ui("GET", f"/sessions/{s['sessionId']}").json()["slides"][s["recordingId"]]["items"]
    assert [(item["width"], item["height"]) for item in items] == [(640, 360)]  # no box: the whole picture
    assert (env.app.library.get(s["sessionId"]).folder / "screen-1.mp4").is_file()


def test_slides_follow_the_setting_that_keeps_the_picture(env, talk):
    finder = with_slides(env)
    env.ui("PUT", "/settings", json={"keepScreen": False})
    sid, _ = import_talk(env, talk)
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert [j["kind"] for j in d["jobs"]] == ["transcribe"] and d["slides"] == {} and finder.calls == []


# ---------------------------------------------------------------------------------------------
# Found again, and stopped halfway


def test_finding_again_replaces_what_was_found_and_its_pictures(env, talk):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    before = slide_files(env, sid)
    env.app.finder = StandInFinder(FOUND[1:3])
    r = env.ui("POST", f"/sessions/{sid}/slides")
    assert r.status_code == 200 and [(j["kind"], j["recordingId"]) for j in r.json()["jobs"]] == [("slides", rid)]
    env.wait_jobs()
    items = env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"]
    assert [item["id"] for item in items] == ["10000", "20000"] and [item["text"] for item in items] == [WORDS[GREEN], WORDS[RED]]
    after = slide_files(env, sid)
    assert len(after) == 2 and not set(after) & set(before)  # the old pictures are gone, and no name was used again
    assert all(env.client.get(item["url"]).status_code == 200 for item in items)
    # Found again with none: the folder goes too.
    env.app.finder = StandInFinder([])
    env.ui("POST", f"/sessions/{sid}/slides")
    env.wait_jobs()
    assert env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"] == []
    assert not (env.app.library.get(sid).folder / SLIDES_DIR).exists()


@pytest.mark.parametrize("when", ["finding", "reading"])
def test_a_job_cancelled_halfway_leaves_the_slides_found_before_whole(env, talk, when):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    before = env.ui("GET", f"/sessions/{sid}").json()["slides"]
    files = slide_files(env, sid)
    if when == "finding":
        env.app.finder = StandInFinder(FOUND[:2], wait=30)
    else:
        env.app.finder = StandInFinder(FOUND[:2])
        slow = StandInWords(WORDS)

        def reading(picture, reader):
            job = next(j for j in env.app.jobs.for_session(sid) if j["kind"] == "slides" and j["status"] == "running")
            env.app.jobs.cancel(job["id"])  # while the first new slide is being read: two new pictures are made by now
            assert len(slide_files(env, sid)) == len(files) + 2
            return slow(picture, reader)

        env.app.read_slide = reading
    job = env.ui("POST", f"/sessions/{sid}/slides").json()["jobs"][0]
    assert wait_for(lambda: env.app.jobs.get(job["id"])["status"] == "running")
    env.app.jobs.cancel(job["id"])
    env.wait_jobs()
    assert env.app.jobs.get(job["id"])["error"] == "Cancelled"
    assert env.ui("GET", f"/sessions/{sid}").json()["slides"] == before and slide_files(env, sid) == files


def pictures_of(env, sid) -> dict[str, bytes]:
    folder = env.app.library.get(sid).folder / SLIDES_DIR
    return {name: (folder / name).read_bytes() for name in slide_files(env, sid)}


def test_a_copy_that_cant_be_read_leaves_the_slides_found_before_exactly_as_they_were(env, talk):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    before, pictures = env.ui("GET", f"/sessions/{sid}").json()["slides"], pictures_of(env, sid)
    record = json.loads((env.app.library.get(sid).folder / SIDECAR).read_text())["slides"]
    # The finder can't open or decode the copy, and says so.
    env.app.finder = StandInFinder(fail=ValueError("invalid data found when processing input"))
    job = env.ui("POST", f"/sessions/{sid}/slides").json()["jobs"][0]
    env.wait_jobs()
    assert env.app.jobs.get(job["id"])["status"] == "error"
    assert env.app.jobs.get(job["id"])["error"] == (
        "The kept copy of this recording's picture couldn't be read (invalid data found when processing input): it may be damaged. "
        "The slides found in it before, if any, are as they were.")
    # The finder found slides, but the copy has since been cut short: not one picture can be cut out.
    copy = env.app.library.get(sid).screen_file(rid)
    copy.write_bytes(copy.read_bytes()[:2000])
    env.app.finder = StandInFinder(FOUND)
    job = env.ui("POST", f"/sessions/{sid}/slides").json()["jobs"][0]
    env.wait_jobs()
    assert env.app.jobs.get(job["id"])["status"] == "error" and "The slides found" in env.app.jobs.get(job["id"])["error"]
    for _ in range(2):
        assert env.ui("GET", f"/sessions/{sid}").json()["slides"] == before and pictures_of(env, sid) == pictures
        assert json.loads((env.app.library.get(sid).folder / SIDECAR).read_text())["slides"] == record
        env.app.library.refresh(force=True)


# ---------------------------------------------------------------------------------------------
# Their words


def test_slides_are_kept_without_their_words_where_those_cant_be_read(env, talk):
    with_slides(env, words=StandInWords(fail=RuntimeError("The reader's models couldn't be downloaded (no network)")))
    sid, rid = import_talk(env, talk)
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert d["jobs"][2]["status"] == "done"
    assert d["jobs"][2]["info"] == "4 slides found, 1 of them shown again. Their words couldn't be read: The reader's models couldn't be downloaded (no network)"
    assert [item["text"] for item in d["slides"][rid]["items"]] == [""] * 4 and len(slide_files(env, sid)) == 4
    kept = env.app.library.get(sid).slides(rid)
    assert kept["reader"] is None and kept["textError"].startswith("The reader's models")
    # Read again once the models can be had: the words come.
    env.app.read_slide = StandInWords(WORDS)
    env.ui("POST", f"/sessions/{sid}/slides")
    env.wait_jobs()
    assert [item["text"] for item in env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"]] == [WORDS[BLUE], WORDS[GREEN], WORDS[RED], WORDS[BLUE]]
    assert env.app.library.get(sid).slides(rid)["textError"] is None


def test_the_words_kept_are_tidied(env, talk):
    with_slides(env, StandInFinder(FOUND[:1]), words=lambda picture, reader: "  Quarterly plan  \n\n  What we ship\n" + "x" * 30_000)
    sid, rid = import_talk(env, talk)
    text = env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"][0]["text"]
    assert text.startswith("Quarterly plan\nWhat we ship\nxxx") and len(text) == library_module.SLIDE_TEXT_CHARS


def test_the_words_on_slides_are_found_by_the_search(env, talk):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    hits = [h for h in env.ui("GET", "/search", params={"q": "budget travel"}).json()["hits"] if h["kind"] == "slide"]
    assert [(h["sessionId"], h["recId"], h["atMs"], h["slide"], h["label"], h["text"], h["noteId"]) for h in hits] == [
        (sid, rid, 10_000, "10000", "00:10", "Budget lines · Travel", None)]
    assert hits[0]["matches"] == [[0, 6], [15, 21]]
    # Only the lines that matched, as for a photo's words; a slide shown again is found at each showing.
    hits = [h for h in env.ui("GET", "/search", params={"q": "ship"}).json()["hits"] if h["kind"] == "slide"]
    assert [(h["atMs"], h["text"]) for h in hits] == [(0, "What we ship"), (30_000, "What we ship")]
    # Found again with other words, the search follows.
    env.app.finder = StandInFinder(FOUND[2:3])
    env.ui("POST", f"/sessions/{sid}/slides")
    env.wait_jobs()
    assert [h["kind"] for h in env.ui("GET", "/search", params={"q": "budget"}).json()["hits"]] == []
    assert [h["atMs"] for h in env.ui("GET", "/search", params={"q": "hiring"}).json()["hits"]] == [20_000]


def test_agents_find_the_words_on_slides_and_see_the_job(env, talk):
    from test_mcp import tool

    with_slides(env)
    sid, rid = import_talk(env, talk)
    env.token = env.ui("POST", "/agents/token").json()["token"]
    hits = tool(env, "search", query="risks hiring")["hits"]
    assert [{k: h[k] for k in ("meeting", "kind", "time", "text")} for h in hits] == [{"meeting": sid, "kind": "slide", "time": "00:20", "text": "Open risks · Hiring"}]
    assert "Finding the slides" in [j["step"] for j in tool(env, "list_jobs")["jobs"]]


# ---------------------------------------------------------------------------------------------
# What becomes of them


def test_slides_outlive_the_video_they_were_found_in(env, talk):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    before = env.ui("GET", f"/sessions/{sid}").json()["slides"]
    d = env.ui("DELETE", f"/sessions/{sid}/screen/{rid}").json()
    assert not (env.app.library.get(sid).folder / "screen-1.mp4").exists() and d["who"]["screens"][rid]["kept"] is None
    assert d["slides"] == before and all(env.client.get(item["url"]).status_code == 200 for item in before[rid]["items"])
    # With nothing left to find them in, they can't be found again, and they stay.
    assert env.ui("POST", f"/sessions/{sid}/slides").status_code == 400
    assert env.ui("GET", f"/sessions/{sid}").json()["slides"] == before


def test_slides_outlive_a_copy_of_the_session_that_lacks_their_recording(env, talk):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    folder = env.app.library.get(sid).folder
    shown, pictures = env.ui("GET", f"/sessions/{sid}").json()["slides"], pictures_of(env, sid)
    full = json.loads((folder / "session.json").read_text())
    # A session.json without the recording comes in: the phone's own, which hasn't the recordings
    # made on the desktop, or an older copy. Neither the page nor the search shows its slides then.
    env.app.library.put_session(dict(full, recordings=[], updatedAt=full["updatedAt"] + 1), {})
    assert env.ui("GET", f"/sessions/{sid}").json()["slides"] == {}
    assert [h for h in env.ui("GET", "/search", params={"q": "budget"}).json()["hits"] if h["kind"] == "slide"] == []
    # They are still there, and a finding meanwhile (of any recording) leaves their pictures alone.
    env.app.library._remove_unused_slides(env.app.library.get(sid))
    assert pictures_of(env, sid) == pictures
    # The recording comes back with the next copy, and so do its slides, as its transcript does.
    env.app.library.put_session(dict(full, updatedAt=full["updatedAt"] + 2), {})
    assert env.ui("GET", f"/sessions/{sid}").json()["slides"] == shown and pictures_of(env, sid) == pictures
    assert env.app.library.get(sid).desktop_transcript(rid) is not None
    assert [h["atMs"] for h in env.ui("GET", "/search", params={"q": "budget"}).json()["hits"] if h["kind"] == "slide"] == [10_000]


def test_a_recording_taken_back_takes_its_slides_and_a_session_deleted_takes_everything(env, talk):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    folder = env.app.library.get(sid).folder
    assert len(slide_files(env, sid)) == 4
    # Taken back (as a stream's recording that never got its audio is): its slides go, pictures and all.
    assert env.app.library.discard_recording(sid, rid)
    assert "slides" not in env.app.library.get(sid).sidecar and slide_files(env, sid) == []
    assert env.ui("GET", f"/sessions/{sid}").json()["slides"] == {}
    # A session deleted goes with its slides' folder.
    sid2, _ = import_talk(env, presentation(env.tmp / "Another.mp4", SHOWN[:2]))
    folder2 = env.app.library.get(sid2).folder
    assert (folder2 / SLIDES_DIR).is_dir()
    assert env.ui("DELETE", f"/sessions/{sid2}").status_code == 200 and not folder2.exists()


def test_a_session_deleted_while_its_slides_are_found_isnt_made_again(env, talk):
    with_slides(env)
    sid, rid = import_talk(env, talk, transcribe=False)
    folder = env.app.library.get(sid).folder
    # Stopped by the page's Delete, while the finder looks.
    finder = StandInFinder(FOUND, wait=0.3)
    env.app.finder = finder
    env.ui("POST", f"/sessions/{sid}/slides")
    assert wait_for(lambda: finder.calls)
    assert env.ui("DELETE", f"/sessions/{sid}").status_code == 200
    env.wait_jobs()
    assert not folder.exists() and list(env.library.iterdir()) == []
    # Gone from under a finder that doesn't stop: its pictures have no folder to go to.
    sid, rid = import_talk(env, talk, transcribe=False)
    folder = env.app.library.get(sid).folder

    def finder(path, info, progress=None, cancelled=None):
        env.app.library.delete(sid)
        return StandInFinder(FOUND)(path, info)

    env.app.finder = finder
    job = env.ui("POST", f"/sessions/{sid}/slides").json()["jobs"][0]
    env.wait_jobs()
    assert env.app.jobs.get(job["id"])["status"] == "error" and not folder.exists() and list(env.library.iterdir()) == []


def test_a_recording_removed_while_its_slides_are_found_leaves_nothing(env, talk):
    with_slides(env, StandInFinder([]))
    sid, rid = import_talk(env, talk, transcribe=False)
    folder = env.app.library.get(sid).folder

    def finder(path, info, progress=None, cancelled=None):
        session = json.loads((folder / "session.json").read_text())
        found = StandInFinder(FOUND)(path, info)  # found, and meanwhile the phone takes the recording out
        session["recordings"], session["updatedAt"] = [], session["updatedAt"] + 1
        env.app.library.put_session(session, {})
        return found

    env.app.finder = finder
    job = env.ui("POST", f"/sessions/{sid}/slides").json()["jobs"][0]
    env.wait_jobs()
    assert env.app.jobs.get(job["id"])["status"] == "error"
    assert env.ui("GET", f"/sessions/{sid}").json()["slides"] == {} and slide_files(env, sid) == []


def test_a_damaged_slides_part_doesnt_stop_a_session_loading(env, talk):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    entry = env.app.library.get(sid)
    path = entry.folder / SIDECAR
    sidecar = json.loads(path.read_text())
    good = sidecar["slides"][rid]["items"]
    for damaged in ("nonsense", [1, 2], {rid: "x"}, {rid: {"items": "x"}}, {rid: {"items": [None, 5, {"t": "soon"}]}},
                    {rid: {"at": "never", "items": [{**good[0], "file": "../session.json"}, {**good[1], "id": 7}, {**good[2], "box": "x", "again": "nope"},
                                                    {**good[3], "again": good[3]["id"]}, {**good[0], "t": True}]}}):
        sidecar["slides"] = damaged
        path.write_text(json.dumps(sidecar))
        env.app.library.refresh(force=True)
        r = env.ui("GET", f"/sessions/{sid}")
        assert r.status_code == 200, damaged
        shown = r.json()["slides"]
        assert shown in ({}, {rid: {"at": 0, "items": []}}) or [item["id"] for item in shown[rid]["items"]] == [good[2]["id"], good[3]["id"]], damaged
    # What was kept of the well-formed ones is shown as it is: no box, and not shown again of itself.
    assert [(item["again"], item["text"]) for item in shown[rid]["items"]] == [(None, WORDS[RED]), (None, WORDS[BLUE])]
    assert env.ui("GET", "/sessions").status_code == 200 and env.ui("GET", "/search", params={"q": "risks"}).status_code == 200


def test_slides_whose_pictures_didnt_come_along_are_left_out(env, talk):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    items = env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"]
    (env.app.library.get(sid).folder / SLIDES_DIR / items[0]["url"].rsplit("/", 1)[1]).unlink()
    shown = env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"]
    # The slide shown again, whose first showing is gone, stands for itself.
    assert [(item["id"], item["again"]) for item in shown] == [("10000", None), ("20000", None), ("30000", None)]
    # The search finds only what the page shows: the first showing's words are the slide shown again's.
    hits = [h for h in env.ui("GET", "/search", params={"q": "ship"}).json()["hits"] if h["kind"] == "slide"]
    assert [h["atMs"] for h in hits] == [30_000]


# ---------------------------------------------------------------------------------------------
# What it doesn't do


def test_finding_slides_doesnt_have_the_recap_written_again(env, talk):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    asked = []
    real = env.app.queue_recap
    env.app.queue_recap = lambda session_id, again=False: asked.append(session_id) or real(session_id, again)
    env.ui("POST", f"/sessions/{sid}/slides")
    env.wait_jobs()
    assert asked == [] and env.app.jobs.for_session(sid)[-1]["kind"] == "slides"
    # (Any other job still has it queued.)
    env.ui("POST", f"/sessions/{sid}/who")
    env.wait_jobs()
    assert asked == [sid]


def test_the_slides_wait_for_every_other_job_and_the_recap(env):
    from audiocool_desktop.jobs import JobQueue

    ran = []
    queue = JobQueue(env.tmp / "order.db", runner=lambda job, progress, cancelled: ran.append(job["kind"]))
    for kind in ("slides", "recap", "screen", "transcribe"):
        queue.submit("s", "" if kind == "recap" else "r", kind, kind=kind)
    queue.start()
    assert queue.wait_idle(10)
    queue.close()
    assert ran == ["screen", "transcribe", "recap", "slides"]


def test_nothing_of_the_slides_goes_to_the_phone(env, talk):
    with_slides(env, StandInFinder([]))
    sid, rid = import_talk(env, talk)  # the slides looked for and none found
    assert slide_files(env, sid) == [] and env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"] == []
    entry = env.app.library.get(sid)
    session_json, notes = (entry.folder / "session.json").read_text(), (entry.folder / "notes.md").read_text()
    phone = env.client.get(f"/api/v1/sessions/{sid}", headers=env.auth).json()
    listed = env.client.get("/api/v1/sessions", headers=env.auth).json()
    exports = {ext: env.ui("GET", f"/sessions/{sid}/export.{ext}").text for ext in ("md", "txt", "srt")}
    env.app.finder = StandInFinder(FOUND)
    env.ui("POST", f"/sessions/{sid}/slides")
    env.wait_jobs()
    assert len(env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"]) == 4
    entry = env.app.library.get(sid)
    assert (entry.folder / "session.json").read_text() == session_json and (entry.folder / "notes.md").read_text() == notes
    assert "slides" not in json.loads(session_json)
    after = env.client.get(f"/api/v1/sessions/{sid}", headers=env.auth).json()
    assert after == phone and [j["model"] for j in after["jobs"]] == ["fake-best"]
    assert env.client.get("/api/v1/sessions", headers=env.auth).json() == listed
    assert {ext: env.ui("GET", f"/sessions/{sid}/export.{ext}").text for ext in ("md", "txt", "srt")} == exports


def test_the_job_is_named_on_the_jobs_page(env, talk):
    with_slides(env)
    sid, _ = import_talk(env, talk)
    jobs = [j for j in env.ui("GET", "/jobs").json()["jobs"] if j["kind"] == "slides"]
    assert [(j["sessionId"], j["modelName"], j["status"]) for j in jobs] == [(sid, "Finding the slides", "done")]


def test_clean_slides_keeps_what_is_well_formed():
    clean = library_module.clean_slides
    assert clean(None) is None and clean({"items": {}}) is None
    assert clean({"items": []}) == {"at": 0, "method": None, "frames": None, "stepMs": None, "reader": None, "textError": None, "items": []}
    item = {"id": "5", "t": 5, "end": 9, "file": "slide-1-0123abcd-0.jpg"}
    assert clean({"items": [item, {**item, "id": "6", "again": "5"}, {**item, "id": "7", "again": "6"}]})["items"][2]["again"] == "5"


# ---------------------------------------------------------------------------------------------
# Making way for a recording


def test_a_recording_that_starts_while_slides_are_found_has_the_machine(tmp_path):
    from conftest import Env
    from test_streams import end, look, start

    env = Env(tmp_path, shared_live=True)  # live text from the registry's model, which waits while a job runs
    try:
        with_slides(env)
        sid, rid = import_talk(env, presentation(tmp_path / "talk.mp4", SHOWN))
        before, pictures = env.ui("GET", f"/sessions/{sid}").json()["slides"], pictures_of(env, sid)
        env.app.finder = StandInFinder(FOUND, wait=30)  # a long finding
        job = env.ui("POST", f"/sessions/{sid}/slides").json()["jobs"][0]
        assert wait_for(lambda: env.app.jobs.get(job["id"])["status"] == "running")
        s = start(env, title="Next meeting")
        # The live text is ready at once, not when the finding would have ended.
        assert wait_for(lambda: look(env, s)["live"]["state"] == "ready", timeout=8)
        assert wait_for(lambda: env.app.jobs.get(job["id"])["status"] == "done")
        assert env.app.jobs.get(job["id"])["info"] == "Put off while a recording is being made: it is queued again."
        again = [j for j in env.app.jobs.for_session(sid) if j["kind"] == "slides" and j["status"] == "queued"]
        assert len(again) == 1 and env.ui("GET", f"/sessions/{sid}").json()["slides"] == before and pictures_of(env, sid) == pictures
        # Once the recording ends, the slides are found after all.
        env.app.finder = StandInFinder(FOUND[1:3])
        end(env, s)
        env.wait_jobs(60)
        assert env.app.jobs.get(again[0]["id"])["status"] == "done"
        assert [item["id"] for item in env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"]] == ["10000", "20000"]
    finally:
        env.close()


def test_the_reading_of_their_words_makes_way_too_and_keeps_nothing_of_its_own(env, talk, monkeypatch):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    before, pictures = env.ui("GET", f"/sessions/{sid}").json()["slides"], pictures_of(env, sid)
    recording = {"now": False}
    monkeypatch.setattr(type(env.app.streams), "busy", property(lambda self: recording["now"]))
    # (And whose it is, as the queue asks while it holds that person's jobs: the single-user app's.)
    monkeypatch.setattr(type(env.app.streams), "owners", lambda self: {""} if recording["now"] else set())

    def reading(picture, reader):
        recording["now"] = True  # a recording starts while the first new slide is read
        return "x"

    env.app.read_slide = reading
    job = env.ui("POST", f"/sessions/{sid}/slides").json()["jobs"][0]
    assert wait_for(lambda: env.app.jobs.get(job["id"])["status"] == "done")
    assert env.app.jobs.get(job["id"])["info"].startswith("Put off while a recording is being made")
    assert env.ui("GET", f"/sessions/{sid}").json()["slides"] == before and pictures_of(env, sid) == pictures
    queued = [j for j in env.app.jobs.for_session(sid) if j["kind"] == "slides" and j["status"] == "queued"]
    assert len(queued) == 1
    env.app.read_slide = StandInWords(WORDS)
    recording["now"] = False
    env.wait_jobs()
    assert env.app.jobs.get(queued[0]["id"])["status"] == "done" and len(slide_files(env, sid)) == 4 and pictures_of(env, sid) != pictures


# ---------------------------------------------------------------------------------------------
# Imported folders, and what is kept as it is


def test_an_imported_session_folder_brings_its_slides_with_their_pictures(env, talk, tmp_path):
    import shutil
    import zipfile

    with_slides(env)
    sid, rid = import_talk(env, talk)
    folder = env.app.library.get(sid).folder
    shown, pictures = env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"], pictures_of(env, sid)
    backup = tmp_path / "backup" / folder.name
    shutil.copytree(folder, backup)
    env.app.library.delete(sid)
    assert env.app.library.import_folder(backup) == "added"
    items = env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"]
    assert items == shown and pictures_of(env, sid) == pictures
    assert [h["atMs"] for h in env.ui("GET", "/search", params={"q": "budget"}).json()["hits"] if h["kind"] == "slide"] == [10_000]
    # A zip of the folder too.
    env.app.library.delete(sid)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in backup.rglob("*"):
            if p.is_file():
                z.write(p, p.relative_to(backup.parent))
    assert env.ui("POST", "/import/zip", content=buf.getvalue()).json()["added"] == 1
    assert env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"] == shown and pictures_of(env, sid) == pictures
    # A folder whose sidecar came without the pictures: the recording is as if never looked at,
    # and nothing is found where nothing can be seen.
    env.app.library.delete(sid)
    shutil.rmtree(backup / SLIDES_DIR)
    assert env.app.library.import_folder(backup) == "added"
    entry = env.app.library.get(sid)
    assert entry.slides(rid) is None and env.ui("GET", f"/sessions/{sid}").json()["slides"] == {}
    assert [h for h in env.ui("GET", "/search", params={"q": "budget"}).json()["hits"] if h["kind"] == "slide"] == []
    assert not (entry.folder / SLIDES_DIR).exists()


def test_what_the_sidecar_has_of_slides_is_kept_as_it_is(env, talk):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    path = env.app.library.get(sid).folder / SIDECAR
    sidecar = json.loads(path.read_text())
    record = sidecar["slides"][rid]
    # What a later version might write: a field of the record and of a slide this one doesn't
    # know, and a slide in a shape it doesn't take for one (with a picture of its own).
    record["layouts"] = [{"box": [1, 2, 3, 4]}]
    record["items"][1]["colour"] = "dark"
    folder = env.app.library.get(sid).folder / SLIDES_DIR
    (folder / "slide-1-0000abcd-9.jpg").write_bytes((folder / record["items"][0]["file"]).read_bytes())
    record["items"].append({**record["items"][0], "id": "later", "t": "soon", "file": "slide-1-0000abcd-9.jpg"})
    path.write_text(json.dumps(sidecar))
    env.app.library.refresh(force=True)
    assert env.ui("PATCH", f"/sessions/{sid}", json={"title": "Renamed"}).status_code == 200  # the sidecar is written again
    assert json.loads(path.read_text())["slides"][rid] == record
    shown = env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"]
    assert [item["id"] for item in shown] == ["0", "10000", "20000", "30000"]  # read as this version reads it
    # The pictures every slide refers to, those it doesn't take for one too, are left alone.
    env.app.library._remove_unused_slides(env.app.library.get(sid))
    assert len(slide_files(env, sid)) == 5


# ---------------------------------------------------------------------------------------------
# The routes, as the page uses them


def test_a_single_recordings_slides_can_be_found_again(env, talk):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    r = env.ui("POST", f"/sessions/{sid}/slides", params={"recording": rid})
    assert r.status_code == 200 and [(j["kind"], j["recordingId"]) for j in r.json()["jobs"]] == [("slides", rid)]
    env.wait_jobs()
    assert env.ui("POST", f"/sessions/{sid}/slides", params={"recording": "nope"}).status_code == 404
    env.ui("DELETE", f"/sessions/{sid}/screen/{rid}")
    r = env.ui("POST", f"/sessions/{sid}/slides", params={"recording": rid})
    assert r.status_code == 400 and "picture isn't kept" in r.json()["error"]


def test_small_pictures_are_made_cheaply_and_once(env, talk, monkeypatch):
    from PIL import JpegImagePlugin

    from audiocool_desktop import server

    with_slides(env)
    sid, rid = import_talk(env, talk)
    item = env.ui("GET", f"/sessions/{sid}").json()["slides"][rid]["items"][1]
    server._small_slide.cache_clear()
    made, drafted = [], []
    real_scale, real_draft = server.scaled_jpeg, JpegImagePlugin.JpegImageFile.draft
    monkeypatch.setattr(server, "scaled_jpeg", lambda data, width: made.append(width) or real_scale(data, width))
    monkeypatch.setattr(JpegImagePlugin.JpegImageFile, "draft", lambda self, mode, size: drafted.append(size) or real_draft(self, mode, size))
    for _ in range(3):
        r = env.client.get(item["thumb"])
        assert r.status_code == 200 and Image.open(io.BytesIO(r.content)).size == (320, 180)
        assert np.abs(colour_of(r.content) - GREEN).max() < 12
    # Made once for the three, from a picture the decoder reduced as it read it.
    assert made == [320] and drafted == [(320, 180)]


def test_a_moment_of_the_screen_can_be_had_small(env, talk):
    with_slides(env)
    sid, rid = import_talk(env, talk)
    whole = env.ui("GET", f"/sessions/{sid}/screen/{rid}/frame", params={"t": 15_000})
    small = env.ui("GET", f"/sessions/{sid}/screen/{rid}/frame", params={"t": 15_000, "w": 160})
    assert Image.open(io.BytesIO(whole.content)).size == (640, 360) and Image.open(io.BytesIO(small.content)).size == (160, 90)
    piece = env.ui("GET", f"/sessions/{sid}/screen/{rid}/frame", params={"t": 15_000, "box": "80,70,560,340", "w": 120})
    assert piece.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(piece.content)).size == (120, 68)
    assert np.abs(colour_of(piece.content) - GREEN).max() < 12
    wide = env.ui("GET", f"/sessions/{sid}/screen/{rid}/frame", params={"t": 15_000, "w": 4096})
    assert Image.open(io.BytesIO(wide.content)).size == (640, 360)  # never made larger
    for bad in ("8", "5000", "x", "-1"):
        assert env.ui("GET", f"/sessions/{sid}/screen/{rid}/frame", params={"t": 15_000, "w": bad}).status_code == 400, bad
