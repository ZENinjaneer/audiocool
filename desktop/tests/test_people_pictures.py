"""People's pictures: which voices of a meeting have a picture of their own (cut from their own
tile in the meeting's screen video), and the latest picture of a person of the voice library,
kept beside their voiceprints and shown wherever they are named. Drawn meetings and stand-ins
throughout (standins.py, test_screen.py, test_rooms.py)."""

from __future__ import annotations

import io
import json
import math
import os
import stat

import numpy as np
import pytest
from PIL import Image

from audiocool_desktop import people
from conftest import PEOPLE, T0, phone_session, tone
from slide_standins import StandInFinder
from standins import FILLS, FakeEmbedder, tile_boxes
from test_rooms import imported, room  # noqa: F401 - room is a fixture
from test_screen import frames_of, write_meeting

ADA, GRACE, ALAN, BOT = PEOPLE[:4]


# ---------------------------------------------------------------------------------------------
# The page's rule, as the page had it (static/app.js, findFaces and faceAddress before it moved
# to the server), written out again here to hold the server to it.


def _js_round(x):
    return math.floor(x + 0.5)


def _good(m):
    return (isinstance(m, dict) and isinstance(m.get("t"), (int, float)) and m["t"] >= 0 and isinstance(m.get("box"), list)
            and len(m["box"]) == 4 and all(isinstance(x, (int, float)) and x >= 0 for x in m["box"])
            and m["box"][2] - m["box"][0] >= 16 and m["box"][3] - m["box"][1] >= 16)


def page_rule(d, sid):
    """voice -> the address the page would have fetched for its picture."""
    one = lambda name: " ".join(str(name).split()).lower()  # noqa: E731
    rooms, found, by_name = d["who"]["rooms"], {}, {}
    for v in sorted(int(k) for k in d["voiceNames"]):
        w = d["who"]["voices"].get(str(v)) or {}
        if not w.get("name") or any(v in r["voices"] for r in rooms):
            continue
        claim = next((c for c in w.get("evidence") or [] if c["source"] == "screen" and not c.get("room") and not c.get("note")
                      and isinstance(c.get("moments"), list) and any(_good(m) for m in c["moments"])
                      and not any(r["recording"] == c["recording"] and one(r["name"]) == one(c["name"]) for r in rooms)), None)
        scr = claim and d["who"]["screens"].get(claim["recording"])
        if not scr or not scr["kept"]:
            continue
        moments = [m for m in claim["moments"] if _good(m)]
        m = moments[len(moments) // 2]
        if one(w["name"]) not in by_name:
            x0, y0, x1, y1 = (_js_round(x) for x in m["box"])
            w_, h_ = x1 - x0, y1 - y0
            side = max(8, _js_round(min(w_, h_) * 0.72))
            left = min(max(_js_round(x0 + (w_ - side) / 2), x0), x1 - side)
            top = min(max(_js_round(y0 + h_ * 0.45 - side / 2), y0), y1 - side)
            by_name[one(w["name"])] = (f"/ui/api/sessions/{sid}/screen/{claim['recording']}/frame?t={_js_round(m['t'])}"
                                      f"&box={left},{top},{left + side},{top + side}&w=88")
        found[v] = by_name[one(w["name"])]
    return found


def pictures(d, source=None):
    return {int(v): w["picture"]["url"] for v, w in d["who"]["voices"].items()
            if w.get("picture") and (source is None or w["picture"]["from"] == source)}


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    """A meeting of 70 s: Ada talks to 32 s, Grace from 34 to 66, each a tone of her own."""
    schedule = [(32, ADA), (2, None), (32, GRACE), (4, None)]
    sound = np.concatenate([tone(32, 300, 16_000), np.zeros(32_000, np.float32), tone(32, 600, 16_000), np.zeros(64_000, np.float32)])
    return write_meeting(tmp_path_factory.mktemp("meeting") / "Weekly sync.mp4", frames_of(schedule, step_ms=250), 4, sound)


def import_video(env, path, when: int | None = None):
    """Imports a meeting's video, dated ``when`` (ms) by its file's time; its slides aren't looked for."""
    env.app.finder = StandInFinder([])
    if when is not None:
        os.utime(path, (when / 1000, when / 1000))
    sid, d = imported(env, path)
    return sid, d


def remembered(env, *names):
    """People of the voice library, by name (prints of no use: these tests are about pictures)."""
    embedder = FakeEmbedder()
    return [env.app.people.remember(name, np.ones(32, np.float32), 60.0, embedder, session="s0", recording="r0", voice=1) for name in names]


# ---------------------------------------------------------------------------------------------
# Where in the tile the person is (portraits.py), on tiles drawn here

SKIN, SHIRT = (225, 180, 140), (40, 60, 170)


def figure(image, k, x, y, scale=1.0):
    """A person drawn at (x, y), the top of their head, ``scale`` times the size of a small one in
    a room, who moves a little from frame to frame (``k``)."""
    from PIL import ImageDraw

    draw = ImageDraw.Draw(image)
    dx, dy = round(4 * scale * math.sin(k * 1.3)), round(2 * scale * math.cos(k * 0.7))
    r = 8 * scale
    draw.ellipse((x - r + dx, y + dy, x + r + dx, y + 2 * r + dy), fill=SKIN)
    draw.rectangle((x - 1.8 * r + dx // 2, y + 2.2 * r + dy, x + 1.8 * r + dx // 2, y + 5 * r), fill=SHIRT)


def tile_video(path, draw, seconds=20, size=(320, 200)):
    """A kept copy (two frames a second) of one tile, ``size``, drawn by ``draw(image, k)``."""
    frames = []
    for k in range(seconds * 2):
        image = Image.new("RGB", size, (150, 140, 120))
        draw(image, k)
        frames.append(np.array(image))
    return write_meeting(path, frames, 2, tone(seconds, 300, 16_000))


def still_room(image, k):
    """A still room: a table and a cupboard."""
    from PIL import ImageDraw

    draw = ImageDraw.Draw(image)
    draw.rectangle((60, 110, 300, 170), fill=(130, 70, 40))
    draw.rectangle((250, 20, 300, 100), fill=(200, 200, 190))


TILE, MOMENTS = [0, 0, 320, 200], [3000, 8000, 13000]


def test_a_small_figure_moving_in_a_corner_of_a_still_room_is_where_the_picture_is(tmp_path):
    from audiocool_desktop import naming, portraits

    path = tile_video(tmp_path / "room.mp4", lambda image, k: (still_room(image, k), figure(image, k, 50, 20, scale=1.6)))
    found = portraits.portrait(path, TILE, MOMENTS)
    x0, y0, x1, y1 = found["box"]
    plain = naming.face_box(TILE)
    assert found["how"] == "moving" and x1 - x0 == y1 - y0 < (plain[2] - plain[0]) / 1.5
    # The head (its top at 50, 20) is in the square, at its top; the table isn't in the picture.
    assert x0 < 50 < x1 and y0 <= 20 < y0 + (y1 - y0) / 3 and y1 < 110


def test_a_figure_filling_the_tile_comes_out_about_as_before(tmp_path):
    from audiocool_desktop import naming, portraits

    path = tile_video(tmp_path / "webcam.mp4", lambda image, k: figure(image, k, 160, 30, scale=4.5))
    found, plain = portraits.portrait(path, TILE, MOMENTS), naming.face_box(TILE)
    # The same square, across as before, and no higher; its top at the top of the head.
    assert found["box"][2] - found["box"][0] == plain[2] - plain[0] and found["box"][0] == plain[0]
    assert plain[1] <= found["box"][1] <= 30


def test_a_still_picture_or_a_tile_that_changes_all_over_keeps_the_middle(tmp_path):
    from audiocool_desktop import naming, portraits

    def photo(image, k):
        figure(image, 0, 160, 50, scale=3)  # a profile photo: the same every frame

    rng = np.random.default_rng(0)

    def swimming(image, k):
        image.paste(Image.fromarray(rng.integers(0, 255, (200, 320, 3), dtype=np.uint8)))

    for name, draw in (("photo", photo), ("swimming", swimming)):
        found = portraits.portrait(tile_video(tmp_path / f"{name}.mp4", draw), TILE, MOMENTS)
        assert found == {"box": naming.face_box(TILE), "how": "middle"}, name


@pytest.fixture(scope="module")
def room_video(tmp_path_factory):
    """The test meeting, with Ada's tile a camera on a room: a small figure moving at its top left."""
    from standins import meeting_frame

    schedule = [(32, ADA), (2, None), (32, GRACE), (4, None)]
    frames = []
    for seconds, who in schedule:
        for _ in range(seconds * 4):
            image = Image.fromarray(meeting_frame(PEOPLE[:4], who))
            figure(image, len(frames) // 2, 40, 40, scale=1.4)
            frames.append(np.array(image))
    sound = np.concatenate([tone(32, 300, 16_000), np.zeros(32_000, np.float32), tone(32, 600, 16_000), np.zeros(64_000, np.float32)])
    return write_meeting(tmp_path_factory.mktemp("room") / "Room sync.mp4", frames, 4, sound)


def box_of(url):
    return [int(v) for v in url.split("box=")[1].split("&")[0].split(",")]


def test_the_square_worked_out_is_kept_and_shown_without_looking_at_the_video_again(env, room_video, monkeypatch):
    from audiocool_desktop import portraits, screen

    sid, d = import_video(env, room_video)
    first = pictures(d)
    plain = page_rule(d, sid)
    # Ada's is on the figure at the top left of her tile; Grace's, a still tile, is as before.
    assert first[1001] == plain[1001] and first[1000] != plain[1000]
    x0, y0, x1, y1 = box_of(first[1000])
    tile = tile_boxes(4)[0]
    assert x1 - x0 == y1 - y0 < (box_of(plain[1000])[2] - box_of(plain[1000])[0]) and x0 < tile[0] + 40 < x1 and y0 <= tile[1] + 40 < y1
    # Kept in the session's sidecar, by recording, with what it was worked out from.
    entry = env.app.library.get(sid)
    rid = d["session"]["recordings"][0]["id"]
    kept = json.loads((entry.folder / "audiocool-desktop.json").read_text())["portraits"][rid]
    assert {c["how"] for c in kept} == {"moving", "middle"} and all(c["tile"] and c["moments"] for c in kept)
    # The page asks again: the same addresses, and nothing is decoded for it.
    looked = []
    monkeypatch.setattr(screen, "frames", lambda *a, **k: looked.append(a) or iter(()))
    monkeypatch.setattr(portraits, "portrait", lambda *a, **k: looked.append(a) or pytest.fail("worked out again"))
    assert pictures(env.ui("GET", f"/sessions/{sid}").json()) == first and looked == []
    # A sidecar from before (an older version wrote it, or the cut wasn't worked out yet): the
    # middle of the tile, still without decoding anything.
    path = entry.folder / "audiocool-desktop.json"
    sidecar = json.loads(path.read_text())
    del sidecar["portraits"]
    path.write_text(json.dumps(sidecar))
    env.app.library.refresh(force=True)
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert pictures(d) == page_rule(d, sid) == plain and looked == []
    # The next time the pictures are kept, it is worked out again.
    monkeypatch.undo()
    env.ui("POST", "/people/pictures")
    assert pictures(env.ui("GET", f"/sessions/{sid}").json()) == first


def test_the_library_remembers_the_square_on_the_person(env, room_video):
    remembered(env, ADA)
    sid, d = import_video(env, room_video)
    record = json.loads((env.home / "people.json").read_text())["people"][0]["picture"]
    assert record["box"] == box_of(pictures(d)[1000])
    face = np.asarray(Image.open(io.BytesIO(env.client.get(env.ui("GET", "/people").json()["people"][0]["picture"]["url"]).content)).convert("RGB"))
    # The figure, not the tile's backdrop: its skin and shirt are much of the picture.
    near = lambda colour: (np.abs(face.astype(int) - colour).sum(axis=2) < 90).mean()  # noqa: E731
    assert near(SKIN) + near(SHIRT) > 0.25 and near(FILLS[0]) < 0.75


# ---------------------------------------------------------------------------------------------
# One rule decides a voice's picture in a meeting


def test_the_voices_with_their_own_tile_have_its_picture_as_the_page_had_it(env, video):
    sid, d = import_video(env, video)
    assert d["voiceNames"] == {"1000": ADA, "1001": GRACE}
    shown = pictures(d)
    assert shown == page_rule(d, sid) and sorted(shown) == [1000, 1001]
    assert {w["picture"]["from"] for w in d["who"]["voices"].values()} == {"screen"}
    # The address is the square in the middle of the tile, as a JPEG 88 pixels a side.
    r = env.client.get(shown[1001])
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    face = Image.open(io.BytesIO(r.content))
    assert face.size == (88, 88)
    assert np.abs(np.median(np.asarray(face.convert("RGB")).reshape(-1, 3), axis=0) - FILLS[1]).max() < 50  # Grace's tile, not the background
    box = [int(v) for v in shown[1001].split("box=")[1].split("&")[0].split(",")]
    x0, y0, x1, y1 = tile_boxes(4)[1]
    assert box[2] - box[0] == box[3] - box[1] == round(min(x1 - x0, y1 - y0) * 0.72) and x0 <= box[0] and box[2] <= x1


def test_a_voice_named_otherwise_or_without_its_tile_or_video_has_none(env, video):
    sid, d = import_video(env, video)
    rid = d["session"]["recordings"][0]["id"]
    # Named by you as somebody else than the tile says: the tile is no longer its picture.
    d = env.ui("PUT", f"/sessions/{sid}/voices/1001", json={"name": "Somebody Else"}).json()
    assert pictures(d) == page_rule(d, sid) and sorted(pictures(d)) == [1000]
    # The video deleted: no tile to cut it from.
    d = env.ui("DELETE", f"/sessions/{sid}/screen/{rid}").json()
    assert pictures(d) == page_rule(d, sid) == {}
    # A meeting from the phone, without a screen: nobody has one.
    env.sync_with_audio()
    d = env.ui("GET", "/sessions/a1b2c3d4e5f6").json()
    assert pictures(d) == {} and all(w["picture"] is None for w in d["who"]["voices"].values())


def test_the_voices_of_a_room_have_none_of_their_own(room):
    room.app.finder = StandInFinder([])
    sid, d = imported(room, room.video)
    assert [r["name"] for r in d["who"]["rooms"]] == [ADA]
    in_room = d["who"]["rooms"][0]["voices"]
    shown = pictures(d)
    assert shown == page_rule(d, sid) and shown and not set(shown) & set(in_room)


# ---------------------------------------------------------------------------------------------
# The voice library keeps a person's latest picture


def test_a_person_of_the_voice_library_gets_their_picture_from_their_own_tile(env, video):
    ada, = remembered(env, ADA)
    sid, d = import_video(env, video, when=T0)
    rid = d["session"]["recordings"][0]["id"]
    # Ada's voice is named by the screen, and that is a person of the library: her picture is kept.
    listed = {p["name"]: p for p in env.ui("GET", "/people").json()["people"]}
    kept = listed[ADA]["picture"]
    assert kept["url"].startswith(f"/ui/api/people/{ada['id']}/picture?v=") and kept["session"] == sid and listed[ADA]["keepPicture"] is True
    r = env.client.get(kept["url"])
    # The browser asks again each time (a picture forgotten is gone from it too).
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.headers["cache-control"] == "private, no-cache"
    face = Image.open(io.BytesIO(r.content))
    assert face.width == face.height <= people.PICTURE_PX
    assert np.abs(np.median(np.asarray(face.convert("RGB")).reshape(-1, 3), axis=0) - FILLS[0]).max() < 50
    # Kept beside people.json, the owner's eyes only, with where it came from.
    record = json.loads((env.home / "people.json").read_text())["people"][0]["picture"]
    assert {k: record[k] for k in ("session", "recording")} == {"session": sid, "recording": rid}
    path = env.home / people.PICTURES / record["file"]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    # In the meeting itself her own tile stays her picture; Grace, not in the library, keeps none there.
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert d["who"]["voices"]["1000"]["picture"]["from"] == "screen" and listed[ADA]["picture"] is not None
    assert GRACE not in listed


def test_remembering_a_voice_with_its_own_tile_keeps_its_picture(env, video):
    sid, d = import_video(env, video)
    assert env.ui("GET", "/people").json()["people"] == []  # nobody in the library yet: nothing kept
    d = env.ui("PUT", f"/sessions/{sid}/voices/1001", json={"name": GRACE, "remember": True}).json()
    env.wait_jobs()  # (seen to on the worker, a moment after the name)
    grace = env.ui("GET", "/people").json()["people"][0]
    assert grace["name"] == GRACE and grace["picture"]["session"] == sid
    # Here, her own tile; in a meeting without video, the library's.
    assert d["who"]["voices"]["1001"]["picture"]["from"] == "screen"
    env.put_session({**phone_session(sid="b1b2c3d4e5f6", title="Call"), "voices": [{"id": 0, "name": GRACE}]})
    shown = env.ui("GET", "/sessions/b1b2c3d4e5f6").json()["who"]["voices"]["0"]["picture"]
    assert shown == {"url": grace["picture"]["url"], "from": "library"}


def test_a_person_kept_by_a_sample_alone_has_their_picture_kept_as_anybody_does(env, tmp_path):
    # Grace speaks for twenty seconds: too little to be recognized by, enough for a sample.
    sound = np.concatenate([tone(32, 300, 16_000), np.zeros(32_000, np.float32), tone(20, 600, 16_000), np.zeros(64_000, np.float32)])
    short = write_meeting(tmp_path / "Short sync.mp4", frames_of([(32, ADA), (2, None), (20, GRACE), (4, None)], step_ms=250), 4, sound)
    sid, d = import_video(env, short)
    env.ui("PUT", f"/sessions/{sid}/voices/1001", json={"name": GRACE, "remember": True})
    env.wait_jobs()
    (grace,) = env.ui("GET", "/people").json()["people"]
    assert grace["prints"] == [] and len(grace["samples"]) == 1 and grace["recognized"] is False
    assert grace["picture"]["session"] == sid and grace["picture"]["url"].startswith(f"/ui/api/people/{grace['id']}/picture")
    # Offered where names are offered, and shown in a meeting without video where she is named.
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert GRACE in d["who"]["people"] and [p["name"] for p in d["who"]["library"]] == [GRACE]
    env.put_session({**phone_session(sid="b1b2c3d4e5f6", title="Call"), "voices": [{"id": 0, "name": GRACE}]})
    assert env.ui("GET", "/sessions/b1b2c3d4e5f6").json()["who"]["voices"]["0"]["picture"] == {"url": grace["picture"]["url"], "from": "library"}


def test_another_meeting_without_video_shows_the_librarys_picture_of_that_person_only(env, video):
    ada, = remembered(env, ADA, )
    remembered(env, ALAN)  # in the library, with no picture
    import_video(env, video)
    voices = [{"id": 0, "name": ADA}, {"id": 1, "name": ALAN}, {"id": 2, "name": GRACE}, {"id": 3}]
    env.put_session({**phone_session(sid="b1b2c3d4e5f6", title="Call"), "voices": voices})
    d = env.ui("GET", "/sessions/b1b2c3d4e5f6").json()
    url = env.ui("GET", "/people").json()["people"][0]["picture"]["url"]
    assert {v: w["picture"] for v, w in d["who"]["voices"].items()} == {"0": {"url": url, "from": "library"}, "1": None, "2": None, "3": None}


def test_a_later_meetings_picture_replaces_it_and_an_earlier_ones_doesnt(env, video, tmp_path):
    remembered(env, ADA)
    first, _ = import_video(env, video, when=T0)
    url = env.ui("GET", "/people").json()["people"][0]["picture"]["url"]
    # An earlier meeting (another file, the same people): what is kept stays.
    older, _ = import_video(env, another(tmp_path / "Earlier.mp4", 310), when=T0 - 86_400_000)
    kept = env.ui("GET", "/people").json()["people"][0]["picture"]
    assert kept["url"] == url and kept["session"] == first
    # A later one: its picture is Ada's now, at a new address, and the old file is gone.
    newer, _ = import_video(env, another(tmp_path / "Later.mp4", 320), when=T0 + 86_400_000)
    kept = env.ui("GET", "/people").json()["people"][0]["picture"]
    assert kept["session"] == newer and kept["url"] != url
    assert len(list((env.home / people.PICTURES).iterdir())) == 1
    # Going through every session again, oldest first, leaves the latest.
    assert env.ui("POST", "/people/pictures").json()["people"] == 1
    assert env.ui("GET", "/people").json()["people"][0]["picture"]["session"] == newer


def another(path, pitch):
    """The test meeting again, as another file (Ada's tone at another pitch)."""
    sound = np.concatenate([tone(32, pitch, 16_000), np.zeros(32_000, np.float32), tone(32, 600, 16_000), np.zeros(64_000, np.float32)])
    return write_meeting(path, frames_of([(32, ADA), (2, None), (32, GRACE), (4, None)], step_ms=250), 4, sound)


def test_a_picture_forgotten_isnt_kept_again_until_allowed(env, video):
    ada, = remembered(env, ADA)
    sid, _ = import_video(env, video)
    assert env.ui("GET", "/people").json()["people"][0]["picture"] is not None
    listed = env.ui("DELETE", f"/people/{ada['id']}/picture").json()["people"][0]
    assert listed["picture"] is None and listed["keepPicture"] is False and list((env.home / people.PICTURES).iterdir()) == []
    assert env.ui("GET", f"/people/{ada['id']}/picture").status_code == 404
    # Gone through again, or named again: none is kept.
    assert env.ui("POST", "/people/pictures").json()["kept"] == 0
    env.ui("PUT", f"/sessions/{sid}/voices/1000", json={"name": ADA})
    env.wait_jobs()
    assert env.ui("GET", "/people").json()["people"][0]["picture"] is None
    # Allowed again: it comes back from the session that last gave one, by itself.
    assert env.ui("PATCH", f"/people/{ada['id']}", json={"keepPicture": "yes"}).status_code == 400
    assert env.ui("PATCH", f"/people/{ada['id']}", json={"keepPicture": True}).json()["people"][0]["keepPicture"] is True
    env.wait_jobs()
    assert env.ui("GET", "/people").json()["people"][0]["picture"]["session"] == sid
    assert env.ui("POST", "/people/pictures").json() == {"kept": 0, "people": 1, "sessions": 1, "skipped": 0}


def test_a_person_renamed_keeps_their_picture_and_one_deleted_takes_it(env, video):
    ada, = remembered(env, ADA)
    import_video(env, video)
    url = env.ui("GET", "/people").json()["people"][0]["picture"]["url"]
    listed = env.ui("PATCH", f"/people/{ada['id']}", json={"name": "Augusta Ada King"}).json()["people"][0]
    assert listed["name"] == "Augusta Ada King" and listed["picture"]["url"] == url
    assert env.ui("DELETE", f"/people/{ada['id']}").json()["people"] == []
    assert list((env.home / people.PICTURES).iterdir()) == [] and env.client.get(url).status_code == 404
    assert env.ui("GET", "/people/pnope/picture").status_code == 404


def test_with_the_voice_library_switched_off_no_picture_is_kept_or_shown(env, video):
    remembered(env, ADA)
    env.ui("PUT", "/settings", json={"voiceLibrary": False})
    sid, d = import_video(env, video)
    assert env.ui("GET", "/people").json()["people"][0]["picture"] is None
    assert env.ui("POST", "/people/pictures").json()["kept"] == 0
    env.put_session({**phone_session(sid="b1b2c3d4e5f6", title="Call"), "voices": [{"id": 0, "name": ADA}]})
    assert env.ui("GET", "/sessions/b1b2c3d4e5f6").json()["who"]["voices"]["0"]["picture"] is None
    # The meeting's own tiles are its own, and still shown.
    assert sorted(pictures(d, "screen")) == [1000, 1001]
    env.ui("PUT", "/settings", json={"voiceLibrary": True})
    assert env.ui("POST", "/people/pictures").json()["kept"] == 1


def test_a_name_two_people_of_the_library_have_links_neither(env, video):
    remembered(env, ADA)
    path = env.home / "people.json"
    on_disk = json.loads(path.read_text())
    twin = {**on_disk["people"][0], "id": "p0123456789ab"}
    on_disk["people"].append(twin)  # written by hand, or by another version: two people of one name
    path.write_text(json.dumps(on_disk))
    env.app.people = people.People(path)
    sid, _ = import_video(env, video)
    assert [p["picture"] for p in env.ui("GET", "/people").json()["people"]] == [None, None]
    # Linked by id (a name you give, of a person of the library), it counts.
    assert env.app.people.only_named(ADA) is None
    env.app.library.name_voice(sid, 1000, ADA, "p0123456789ab")
    assert env.ui("POST", "/people/pictures").json()["kept"] == 1
    assert {p["id"]: p["picture"] is not None for p in env.ui("GET", "/people").json()["people"]} == {"p0123456789ab": True, on_disk["people"][0]["id"]: False}


def test_going_through_every_session_skips_one_it_cant_read(env, video, monkeypatch):
    remembered(env, ADA)
    sid, _ = import_video(env, video)
    env.put_session(phone_session(sid="b1b2c3d4e5f6", title="Call"))
    real = env.app.keep_pictures
    monkeypatch.setattr(env.app, "keep_pictures", lambda s: (_ for _ in ()).throw(OSError("unreadable")) if s == "b1b2c3d4e5f6" else real(s))
    env.app.people.forget_picture(env.app.people.all()[0]["id"])
    env.app.people.allow_picture(env.app.people.all()[0]["id"])
    assert env.ui("POST", "/people/pictures").json() == {"kept": 1, "people": 1, "sessions": 1, "skipped": 1}


def test_nothing_of_a_persons_picture_goes_to_the_phone_or_the_session(env, video):
    remembered(env, ADA)
    sid, _ = import_video(env, video)
    entry = env.app.library.get(sid)
    assert env.ui("GET", "/people").json()["people"][0]["picture"] is not None
    for name in ("session.json", "audiocool-desktop.json", "notes.md"):
        assert "people-pictures" not in (entry.folder / name).read_text() and "/picture" not in (entry.folder / name).read_text()
    body = json.dumps(env.client.get(f"/api/v1/sessions/{sid}", headers=env.auth).json())
    assert "picture" not in body and "people-pictures" not in body
    for ext in ("md", "txt"):
        assert "picture" not in env.ui("GET", f"/sessions/{sid}/export.{ext}").text
    assert not any(p.name == people.PICTURES for p in entry.folder.rglob("*"))


# ---------------------------------------------------------------------------------------------
# A wrong face kept is worse than none


def library_picture(env, name):
    return next(p["picture"] for p in env.ui("GET", "/people").json()["people"] if p["name"] == name)


def jpeg(colour=(200, 120, 90)):
    out = io.BytesIO()
    Image.new("RGB", (64, 64), colour).save(out, format="JPEG")
    return out.getvalue()


def test_a_rooms_tile_never_becomes_a_persons_picture_midway_through_the_jobs(room):
    """Until the model that tells voices apart has run, the two people at Ada's tile are one voice
    with her name, as if it were her own tile: nothing is kept before the session's jobs are over."""
    remembered(room, ADA)
    room.app.finder = StandInFinder([])
    sid, d = imported(room, room.video)
    assert [r["name"] for r in d["who"]["rooms"]] == [ADA]
    assert library_picture(room, ADA) is None
    # One of the room's voices said to be Ada: still no picture of her own here, and none kept...
    in_room = d["who"]["rooms"][0]["voices"]
    d = room.ui("POST", f"/sessions/{sid}/voices/{in_room[0]}/suggestion", json={"name": ADA, "accept": True}).json()
    room.wait_jobs()
    assert d["who"]["voices"][str(in_room[0])]["picture"] is None and library_picture(room, ADA) is None
    # ...but the library's, where she has one from elsewhere: a room's voice that stands for a
    # person of the library shows that person's picture.
    ada = room.app.people.all()[0]
    room.app.people.keep_picture(ada["id"], jpeg(), {"session": "elsewhere", "date": 1, "recording": "r", "t": 0, "box": [0, 0, 64, 64]})
    d = room.ui("GET", f"/sessions/{sid}").json()
    assert d["who"]["voices"][str(in_room[0])]["picture"] == {"url": library_picture(room, ADA)["url"], "from": "library"}
    assert d["who"]["voices"][str(in_room[1])]["picture"] is None


def test_a_picture_whose_reason_is_gone_is_taken_back_and_an_earlier_meetings_given_again(env, video, tmp_path):
    remembered(env, ADA)
    earlier, _ = import_video(env, another(tmp_path / "Earlier.mp4", 310), when=T0 - 86_400_000)
    later, _ = import_video(env, video, when=T0)
    assert library_picture(env, ADA)["session"] == later
    # Ada's voice in the later meeting is said to be somebody else: the picture from it goes, and
    # the earlier meeting's, which still gives one, is hers again.
    d = env.ui("PUT", f"/sessions/{later}/voices/1000", json={"name": "Somebody Else"}).json()
    env.wait_jobs()
    assert d["who"]["voices"]["1000"]["picture"] is None and library_picture(env, ADA)["session"] == earlier
    # Her name taken back there too, and rejected: no meeting gives her one, and none is kept.
    env.ui("POST", f"/sessions/{earlier}/voices/1000/suggestion", json={"name": ADA, "accept": False})
    env.wait_jobs()
    assert library_picture(env, ADA) is None and list((env.home / people.PICTURES).iterdir()) == []


def test_a_picture_is_kept_on_a_link_or_a_whole_label_and_never_on_a_completed_one(env):
    from audiocool_desktop import naming

    ada, grace = remembered(env, ADA, GRACE)
    whole = {"label": ADA, "whole": True}
    # The tile's own label, read whole, the voice's name, one person of the library: 7 Dec's shape.
    assert env.app._keeper({"name": ADA, "source": "screen", "person": None}, whole)["id"] == ada["id"]
    # A label the screen cut short and that was filled out: never, link or not by an agent.
    cut = {"label": ADA, "whole": False}
    assert env.app._keeper({"name": ADA, "source": "phone", "person": None}, cut) is None
    assert env.app._keeper({"name": ADA, "source": "you", "person": ada["id"], "by": naming.AGENT}, cut) is None
    # A link a person made (or a voiceprint), under the name the person has: yes, whatever the label.
    assert env.app._keeper({"name": ADA, "source": "you", "person": ada["id"]}, cut)["id"] == ada["id"]
    assert env.app._keeper({"name": ADA, "source": "voiceprint", "person": ada["id"]}, cut)["id"] == ada["id"]
    # The label is another name than the voice's: not on the name alone.
    assert env.app._keeper({"name": ADA, "source": "phone", "person": None}, {"label": GRACE, "whole": True}) is None
    # own_tiles says which labels were read whole.
    claim = {"source": "screen", "name": ADA, "recording": "r1", "moments": [{"t": 1000, "box": [0, 0, 200, 150]}]}
    for extra, read_whole in (({}, True), ({"shown": "Ada Lov…"}, False)):
        found = naming.own_tiles({1000: {"name": ADA, "evidence": [{**claim, **extra}], "room": None, "suggestions": []}}, {"r1"})
        assert found[1000]["whole"] is read_whole and found[1000]["label"] == ADA


def test_an_agents_name_is_kept_as_given_by_an_agent(env, video):
    from audiocool_desktop import naming

    sid, _ = import_video(env, video)
    remembered(env, ALAN)
    env.token = env.ui("POST", "/agents/token").json()["token"]
    from test_mcp import tool

    tool(env, "name_speaker", meeting=sid, speaker=1000, name=ALAN)
    given = json.loads((env.app.library.get(sid).folder / "audiocool-desktop.json").read_text())["names"]["given"]["1000"]
    assert given["by"] == naming.AGENT and given["name"] == ALAN
    env.wait_jobs()
    assert library_picture(env, ALAN) is None  # (and the tile says Ada: no picture of its own either)


def test_a_link_made_before_the_person_was_renamed_is_no_link(env, video):
    ada, grace = remembered(env, ADA, GRACE)
    sid, _ = import_video(env, video)
    graces = json.loads((env.home / "people.json").read_text())["people"][1]["picture"]
    # Ada's voice, Ada's name, Grace's id (a sidecar from before Grace was renamed would have it).
    env.app.library.name_voice(sid, 1000, ADA, grace["id"])
    env.app.people.forget_picture(grace["id"])
    env.app.people.allow_picture(grace["id"])
    env.app.keep_pictures(sid)
    kept = {p["name"]: p.get("picture") for p in json.loads((env.home / "people.json").read_text())["people"]}
    # Grace's is her own tile's again (voice 1001's), not Ada's; Ada's is still Ada's.
    assert (kept[GRACE]["t"], kept[GRACE]["box"]) == (graces["t"], graces["box"]) and kept[ADA]["box"] != graces["box"]
    # And the meeting shows Ada's voice with Ada's picture, not Grace's.
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert d["who"]["voices"]["1000"]["picture"]["from"] == "screen"
    env.ui("DELETE", f"/sessions/{sid}/screen/{d['session']['recordings'][0]['id']}")
    d = env.ui("GET", f"/sessions/{sid}").json()
    assert d["who"]["voices"]["1000"]["picture"]["url"] == library_picture(env, ADA)["url"]


def test_two_people_on_one_camera_keep_the_middle_cut(tmp_path):
    from audiocool_desktop import naming, portraits

    def draw(image, k):
        still_room(image, k)
        figure(image, k, 70, 25, scale=1.3)  # the person on the tile, talking
        figure(image, 3 * k + 1, 220, 25, scale=1.8)  # somebody beside them, who moves more
    found = portraits.portrait(tile_video(tmp_path / "two.mp4", draw), TILE, MOMENTS)
    assert found == {"box": naming.face_box(TILE), "how": "middle"}


def test_two_meetings_of_one_date_give_the_picture_the_same_way_each_time(env, video, tmp_path):
    remembered(env, ADA)
    one, _ = import_video(env, video, when=T0)
    two, _ = import_video(env, another(tmp_path / "Same day.mp4", 330), when=T0)
    winner = max(one, two)  # of one date, the session whose id sorts last
    assert library_picture(env, ADA)["session"] == winner
    for sid in (one, two, one):
        env.app.keep_pictures(sid)
        assert library_picture(env, ADA)["session"] == winner


def test_going_through_every_session_cuts_each_person_once_and_one_at_a_time(env, video, tmp_path, monkeypatch):
    sid_a, _ = import_video(env, video, when=T0)
    sid_b, _ = import_video(env, another(tmp_path / "Later.mp4", 320), when=T0 + 86_400_000)
    remembered(env, ADA, GRACE)
    cut = []
    real = env.app._picture
    monkeypatch.setattr(env.app, "_picture", lambda path, tile: cut.append(tile["t"]) or real(path, tile))
    assert env.ui("POST", "/people/pictures").json() == {"kept": 2, "people": 2, "sessions": 2, "skipped": 0}
    assert len(cut) == 2 and {library_picture(env, ADA)["session"], library_picture(env, GRACE)["session"]} == {sid_b}
    # A second call while one goes through is refused, not run beside it.
    with env.app._going_through:
        r = env.ui("POST", "/people/pictures")
    assert r.status_code == 409 and "already" in r.json()["error"]


def test_a_damaged_people_json_takes_the_faces_it_named_with_it(env, video):
    remembered(env, ADA)
    import_video(env, video)
    pictures_folder = env.home / people.PICTURES
    assert len(list(pictures_folder.iterdir())) == 1
    (env.home / "people.json").write_text("{ not json")
    env.app.people = people.People(env.home / "people.json")
    assert env.ui("GET", "/people").json()["people"] == []
    # The prints are kept aside (they can't be made again); the faces, which can, are deleted.
    assert list(pictures_folder.iterdir()) == [] and any(p.name.startswith("people.json.bad-") for p in env.home.iterdir())


def test_naming_a_voice_leaves_the_picture_to_the_worker(env, video, monkeypatch):
    sid, _ = import_video(env, video)
    remembered(env, ADA)
    env.app.jobs.stop()  # the worker, which sees to the pictures, stopped: the request does none of it
    cutting = []
    monkeypatch.setattr(env.app, "work_out_portraits", lambda *a: cutting.append(a) or {})
    assert env.ui("PUT", f"/sessions/{sid}/voices/1000", json={"name": ADA}).status_code == 200
    assert cutting == [] and library_picture(env, ADA) is None and sid in env.app._pictures_due
    monkeypatch.undo()
    env.app.jobs.start()
    env.wait_jobs()
    assert library_picture(env, ADA)["session"] == sid and not env.app._pictures_due


def test_a_deleted_session_leaves_the_picture_the_library_took_from_it(env, video):
    remembered(env, ADA)
    sid, _ = import_video(env, video)
    url = library_picture(env, ADA)["url"]
    assert env.ui("DELETE", f"/sessions/{sid}").status_code == 200
    assert library_picture(env, ADA)["url"] == url and env.client.get(url).status_code == 200
