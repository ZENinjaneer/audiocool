"""The person recording a meeting from a browser, told apart by the microphone (channels.py): a
meeting app never sends anybody their own voice, so that person's voice is on the microphone and
not in the meeting's sound. It is named for them: "Your name" in Settings, or "You". The
meetings are drawn (standins.py) and sent as a browser sends them (test_meeting.py), and a voice
is a tone, on the microphone's channel, the meeting's, or both at levels of its own.
"""

from __future__ import annotations

from fractions import Fraction

import av
import numpy as np
import pytest

from audiocool_desktop import channels, naming, screenread
from audiocool_desktop.channels import MARGIN_DB, Moments
from conftest import PEOPLE, Env
from standins import TalkersEngine, WordsEngine
from test_meeting import RATE, end, record, send, start
from test_streams import folder_of, on_disk, phone_view

ADA, GRACE, ALAN = PEOPLE[:3]
#: The person recording, in these tests.
SAM = "Sam Osei"
#: Each voice's pitch: the person recording's, and the others'.
SAM_HZ, ADA_HZ, GRACE_HZ, ALAN_HZ = 200, 300, 600, 450


def sound(*stretches, rate: int = RATE) -> bytes:
    """Two channels of 16-bit PCM, the microphone's first: ``(seconds, on the microphone, in the
    meeting)`` one after another. Each channel has a pitch, ``(pitch, level)``, or None for silence."""
    out = []
    for seconds, *heard in stretches:
        t = np.arange(int(rate * seconds)) / rate
        tracks = []
        for voice in heard:
            pitch, level = voice if isinstance(voice, tuple) else (voice, 0.3)
            tracks.append(level * np.sin(2 * np.pi * pitch * t) if pitch else np.zeros(len(t)))
        out.append(np.stack(tracks, axis=1))
    return (np.concatenate(out) * 32767).astype("<i2").tobytes()


def words_env(tmp_path, heard=None) -> Env:
    """An app whose model writes a word a second and doesn't say who spoke it, as Qwen3-ASR; with
    ``heard``, also a model that tells voices apart, which hears those turns."""
    engines = [WordsEngine("fake-best", "Fake best"), WordsEngine("fake-fast", "Fake fast")]
    return Env(tmp_path, engines=engines + ([TalkersEngine("talkers", "Talkers", heard)] if heard else []))


def detail(env, sid: str) -> dict:
    return env.ui("GET", f"/sessions/{sid}").json()


def named(d: dict) -> dict[str, tuple[str, str]]:
    """The voices of a session's detail that have a name, with its source."""
    return {v: (w["name"], w["source"]) for v, w in d["who"]["voices"].items() if w["name"]}


def words_of(d: dict, rid: str) -> dict[int, list[str]]:
    """Each voice's words, by its id, in a session's detail."""
    out: dict[int, list[str]] = {}
    for line, voice in zip(d["session"]["recordings"][0]["transcript"], d["speakers"][rid]):
        out.setdefault(voice, []).extend(line["t"].split())
    return out


# ---------------------------------------------------------------------------------------------
# The rule: which moments are the microphone's


def moments_of(mic_db: float | None, meeting_db: float | None, mic_noise: float = channels.SILENT_DB) -> tuple[bool, bool]:
    """Whether a moment at these levels is heard, and the microphone's, in a recording that is
    otherwise silent but for a steady ``mic_noise`` on the microphone."""
    quiet = [mic_noise] * 80, [channels.SILENT_DB] * 80
    mic = np.array(quiet[0] + [mic_noise if mic_db is None else mic_db] * 20)
    meeting = np.array(quiet[1] + [channels.SILENT_DB if meeting_db is None else meeting_db] * 20)
    found = channels.moments(np.stack([mic, meeting]), ["recorder", "meeting"])
    return bool(found.heard[-1]), bool(found.mine[-1])


@pytest.mark.parametrize("what, mic, meeting, heard, mine", [
    ("the person recording speaks", -20, None, True, True),
    ("into a quiet microphone", -55, None, True, True),
    ("with a faint sound in the meeting", -20, -45, True, True),
    ("somebody in the meeting, heard through headphones", None, -20, True, False),
    ("the meeting's sound echoed from the loudspeakers into the microphone", -40, -20, True, False),
    ("a loud echo, without echo cancellation", -26, -20, True, False),
    ("somebody in the room, who is in the meeting on a laptop of their own", -22, -20, True, False),
    ("the person recording talks over somebody in the meeting", -15, -20, True, False),
    ("their own voice coming back through somebody's laptop in the room", -20, -32, True, False),
    ("silence", None, None, False, False),
])
def test_a_moment_is_the_microphones_when_it_is_much_louder_there_than_in_the_meeting(what, mic, meeting, heard, mine):
    assert moments_of(mic, meeting) == (heard, mine), what


def test_each_channel_is_measured_from_its_own_background():
    # A fan behind the microphone is its background: a pause is silence, speech over it is heard.
    assert moments_of(None, None, mic_noise=-50) == (False, False)
    assert moments_of(-30, None, mic_noise=-50) == (True, True)
    assert moments_of(-45, None, mic_noise=-50) == (False, False)
    # Exactly the margin is enough; a decibel less isn't.
    assert moments_of(-70 + MARGIN_DB + 12, -70 + 12) == (True, True)
    assert moments_of(-70 + MARGIN_DB + 11, -70 + 12) == (True, False)


def test_the_levels_of_a_recordings_two_channels(tmp_path):
    # Half a second of you, then a second of somebody else, as AAC in MP4 as a stream ends up.
    path = tmp_path / "two.m4a"
    pcm = np.frombuffer(sound((0.5, SAM_HZ, None), (1.0, None, (ADA_HZ, 0.03)), rate=48_000), "<i2").reshape(-1, 2).T / 32767
    with av.open(str(path), "w", format="ipod") as out:
        stream = out.add_stream("aac", rate=48_000)
        stream.layout = "stereo"
        frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(pcm.astype(np.float32)), format="fltp", layout="stereo")
        frame.sample_rate, frame.pts, frame.time_base = 48_000, 0, Fraction(1, 48_000)
        for packet in list(stream.encode(frame)) + list(stream.encode(None)):
            out.mux(packet)
    db = channels.levels(path)
    assert db.shape == (2, 15)
    # A tone at 0.3 of full scale is 13.5 dB below it, one at 0.03 33.5 dB; the other channel is silent meanwhile.
    assert np.all(np.abs(db[0, 1:4] + 13.5) < 1) and np.all(db[1, 1:4] < -60)
    assert np.all(np.abs(db[1, 6:14] + 33.5) < 1) and np.all(db[0, 6:14] < -60)


# ---------------------------------------------------------------------------------------------
# The claim, and how it stands with the other sources


def mic(name=None, **voices):
    """Microphone evidence: ``v1=(0.97, 60)`` says 97% of the 60 s voice 1 said alone was on the microphone."""
    return {"roles": ["recorder", "meeting"], **({"name": name} if name else {}),
            "voices": {key[1:]: {"aloneMs": seconds * 1000, "heardMs": seconds * 1000, "micMs": int(share * seconds * 1000)}
                       for key, (share, seconds) in voices.items()}}


def tile(**voices):
    """Screen evidence: ``v1=("Ada Lovelace", 0.95, 60)``, as test_rooms.py makes it."""
    return {"voices": {key[1:]: {"speechMs": seconds * 1000, "aloneMs": seconds * 1000, "markedMs": seconds * 1000,
                                 "names": [{"name": who, "ms": int(share * seconds * 1000)}], "together": {}}
                       for key, (who, share, seconds) in voices.items()}}


def resolved(evidence, voices=(1, 2), **names):
    return naming.resolve({"names": {"evidence": {"r1": evidence}, **names}}, list(voices))


def test_the_voice_on_the_microphone_is_the_person_recording():
    found = resolved({"microphone": mic(v1=(0.97, 60), v2=(0.02, 300))})
    assert (found[1]["name"], found[1]["source"], found[1]["confidence"]) == ("You", "microphone", 0.97)
    assert found[1]["why"] == ("97% of what this voice said alone (58 s of 1 min 00 s) was on the microphone of the person recording, "
                               "and not in the meeting's sound. No name is set for that person (Settings, Your name), so the voice is called You.")
    assert found[2]["name"] is None and found[2]["suggestions"] == []
    # With a name set, it is called by it.
    named = resolved({"microphone": mic(SAM, v1=(0.97, 60))})
    assert (named[1]["name"], named[1]["source"]) == (SAM, "microphone") and "No name is set" not in named[1]["why"]
    assert naming.applied({"names": {"evidence": {"r1": {"microphone": mic(SAM, v1=(0.97, 60))}}}}, [1]) == {1: (SAM, "microphone")}


def test_too_little_on_the_microphone_or_too_much_in_the_meeting_only_suggests():
    found = resolved({"microphone": mic(v1=(1.0, 2), v2=(1.0, 6))})
    assert found[1]["suggestions"] == [] and found[1]["name"] is None
    assert found[2]["name"] is None and [(c["name"], c["strong"], c["note"]) for c in found[2]["suggestions"]] == [
        ("You", False, "Too little of what it said is on the microphone to be sure.")]
    mixed = resolved({"microphone": mic(v1=(0.6, 120), v2=(0.4, 120))})
    assert mixed[1]["name"] is None and mixed[1]["suggestions"][0]["note"].startswith("Much of what it said is in the meeting's sound as well")
    assert mixed[2]["suggestions"] == []  # less than half: the microphone says nothing about it


def test_two_voices_on_the_microphone_are_only_suggested():
    # Somebody at the microphone with the person recording, or one person heard as two voices.
    found = resolved({"microphone": mic(v1=(0.98, 300), v2=(0.95, 40))})
    assert [found[v]["name"] for v in (1, 2)] == [None, None]
    assert all(c["note"].startswith("Another voice is on the microphone alone as well") for v in (1, 2) for c in found[v]["suggestions"])
    # A voice with only a few seconds there doesn't make it a room.
    few = resolved({"microphone": mic(v1=(0.98, 300), v2=(0.9, 8))})
    assert (few[1]["name"], few[2]["name"]) == ("You", None)


def test_the_microphone_is_the_strongest_source():
    # Clear, it is applied though the screen names somebody else, who is shown as disagreeing.
    found = resolved({"microphone": mic(SAM, v1=(0.95, 300)), "screen": tile(v1=(ADA, 0.9, 60))})
    assert (found[1]["name"], found[1]["source"], found[1]["conflict"]) == (SAM, "microphone", True)
    assert [(c["source"], c["name"], c["conflict"]) for c in found[1]["suggestions"]] == [("screen", ADA, True)]
    # Not clear, it holds the screen back from naming the voice somebody else: nobody is named.
    held = resolved({"microphone": mic(SAM, v1=(0.6, 300)), "screen": tile(v1=(ADA, 0.9, 60))})
    assert held[1]["name"] is None and held[1]["conflict"] and sorted(c["source"] for c in held[1]["suggestions"]) == ["microphone", "screen"]
    # Sources that say the same are named with it.
    prints = {"voices": {"1": {"seconds": 120, "matches": [{"person": "p-sam", "name": SAM, "score": 0.85, "pieces": [0.85] * 6}]}}}
    both = resolved({"microphone": mic(SAM, v1=(0.95, 300)), "voiceprint": prints})
    assert (both[1]["name"], both[1]["source"], both[1]["person"]) == (SAM, "microphone+voiceprint", "p-sam")
    assert naming.is_machine("microphone+voiceprint+screen")
    # A person's word stands above it, and "Not You" is heard.
    given = resolved({"microphone": mic(v1=(0.95, 300))}, given={"1": {"name": GRACE, "at": 1}})
    assert (given[1]["name"], given[1]["source"], [c["name"] for c in given[1]["suggestions"]]) == (GRACE, "you", ["You"])
    refused = resolved({"microphone": mic(v1=(0.95, 300))}, rejected={"1": ["You"]})
    assert refused[1]["name"] is None and refused[1]["suggestions"] == []


# ---------------------------------------------------------------------------------------------
# The screen leaves the microphone's moments alone


def test_the_screen_counts_the_microphones_moments_for_nobody():
    tiles = [{"name": ADA, "boxes": [[0, 0, 10, 10]], "marked": [[0, 60_000, 0]]}]
    turns = [(0, 30_000, 1), (30_000, 60_000, 2)]
    mine = np.zeros(600, bool)
    mine[300:600] = True  # voice 2 is on the microphone alone, while Ada's tile is still marked
    plain = screenread.measure(tiles, turns)
    assert plain["voices"]["2"]["markedMs"] == 29_000 and "2" in naming.screen_claims(plain)
    left = screenread.measure(tiles, turns, mine=mine)
    assert left["voices"]["2"]["aloneMs"] == left["voices"]["2"]["markedMs"] == 0 and "2" not in naming.screen_claims(left)
    assert left["voices"]["1"] == plain["voices"]["1"] and left["tiles"] == plain["tiles"]


def test_the_screen_gives_the_microphones_words_to_the_person_recording():
    tiles = [{"name": ADA, "boxes": [[0, 0, 10, 10]], "marked": [[0, 20_000, 0]]}]
    segments = [{"s": s, "e": s + 9_800, "t": " ".join(f"w{k}" for k in range(s // 1000, s // 1000 + 10)),
                 "w": [k * 1000 for k in range(10)], "we": [k * 1000 + 800 for k in range(10)]} for s in (0, 10_000)]
    mine = np.zeros(200, bool)
    mine[120:170] = True  # 12 s to 17 s
    lines, who = screenread.speakers(tiles, segments, mine)
    assert [(line["t"], voice) for line, voice in zip(lines, who)] == [
        ("w0 w1 w2 w3 w4 w5 w6 w7 w8 w9", 0), ("w10 w11", 0), ("w12 w13 w14 w15 w16", 1), ("w17 w18 w19", 0)]
    assert [voice for voice in screenread.speakers(tiles, segments)[1]] == [0, 0]


# ---------------------------------------------------------------------------------------------
# A meeting recorded from a browser, end to end


def test_the_words_on_the_microphone_are_the_person_recordings_not_the_marked_participants(tmp_path):
    env = words_env(tmp_path)
    try:
        # Ada speaks in the meeting; then the person recording, while the meeting app keeps
        # Ada's tile marked; then Grace.
        s = start(env, title="Weekly sync")
        sid, rid = s["sessionId"], s["recordingId"]
        record(env, s, [(55, ADA), (37, GRACE)],
               sound((34, None, ADA_HZ), (1, None, None), (20, SAM_HZ, None), (1, None, None), (34, None, GRACE_HZ), (2, None, None)))
        end(env, s)
        env.wait_jobs()
        d = detail(env, sid)
        # Three speakers: what was said on the microphone alone is a speaker of its own, not Ada's.
        said = words_of(d, rid)
        assert said == {1000: [f"w{k}" for k in range(35)], 1001: [f"w{k}" for k in range(35, 55)], 1002: [f"w{k}" for k in range(55, 92)]}
        assert d["voiceNames"] == {"1000": ADA, "1001": "You", "1002": GRACE}
        assert [(j["kind"], j["status"]) for j in d["jobs"]] == [("transcribe", "done"), ("screen", "done"), ("slides", "done")]
        assert d["jobs"][1]["info"] == ("4 tiles on the screen, 4 with a name read. The transcript's speakers were told apart by the screen. "
                                        "The voice on the microphone alone is the person recording. 2 of 3 voices point at a name.")
        who = d["who"]["voices"]
        assert [(who[v]["source"], who[v]["conflict"]) for v in ("1000", "1001", "1002")] == [("screen", False), ("microphone", False), ("screen", False)]
        assert who["1001"]["why"].startswith("100% of what this voice said alone (19 s of 19 s) was on the microphone of the person recording")
        assert who["1001"]["suggestions"] == [] and [c["source"] for c in who["1001"]["evidence"]] == ["microphone"]
        # The screen took nothing from the time the microphone had: Ada's tile was marked all
        # through it, and it is evidence about nobody.
        measured = on_disk(env, sid)[1]["names"]["evidence"][rid]
        assert measured["screen"]["voices"]["1001"]["markedMs"] == 0 and measured["screen"]["voices"]["1001"]["names"] == []
        assert measured["microphone"]["roles"] == ["recorder", "meeting"] and "name" not in measured["microphone"]
        # All of what the person recording said is the microphone's; of the others', a tenth of a
        # second at most (Grace's first line starts as they stop, and the encoder delays the sound by 64 ms).
        on_mic = {v: (m["heardMs"], m["micMs"]) for v, m in measured["microphone"]["voices"].items()}
        assert on_mic["1001"][0] == on_mic["1001"][1] >= 19_000
        assert all(heard >= 33_000 and mic <= 100 for v, (heard, mic) in on_mic.items() if v != "1001")
        # The phone gets the name with its source, which it ignores. Ada's tile, marked while the
        # person recording spoke, isn't taken for somebody the recording didn't hear.
        voices = phone_view(env, sid)["session"]["voices"]
        assert {"id": 1001, "name": "You", "nameSource": "microphone"} in voices
        assert d["who"]["screens"][rid]["missed"] == []
        # The exports say which names no person has confirmed, and where they came from.
        assert (f"_Speaker names not confirmed by a person: {ADA} (from the screen), You (from the microphone), {GRACE} (from the screen)._"
                in (folder_of(env, sid) / "notes.md").read_text())

        # A name set in Settings is used from then on, here too; taken back, it is "You" again.
        r = env.ui("PUT", "/settings", json={"yourName": f"  {SAM} "})
        assert r.status_code == 200 and (r.json()["yourName"], r.json()["recorderLabel"]) == (SAM, "You")
        assert (env.ui("GET", "/info").json()["yourName"], env.ui("GET", "/info").json()["recorderLabel"]) == (SAM, "You")
        d = detail(env, sid)
        assert d["voiceNames"] == {"1000": ADA, "1001": SAM, "1002": GRACE}
        assert "No name is set" not in d["who"]["voices"]["1001"]["why"]
        assert {"id": 1001, "name": SAM, "nameSource": "microphone"} in on_disk(env, sid)[0]["voices"]
        assert f"{SAM} (from the microphone)" in (folder_of(env, sid) / "notes.md").read_text()
        assert env.ui("PUT", "/settings", json={"yourName": None}).json()["yourName"] is None
        assert detail(env, sid)["voiceNames"]["1001"] == "You" and env.ui("GET", "/info").json()["yourName"] is None
    finally:
        env.close()


def test_a_name_set_before_recording_is_the_voices_and_a_name_given_by_hand_stays(tmp_path):
    env = words_env(tmp_path, heard=[(1000, 13000, 0), (14000, 26000, 1)])
    try:
        assert env.ui("PUT", "/settings", json={"yourName": SAM}).json()["yourName"] == SAM
        s = start(env)
        sid = s["sessionId"]
        send(env, s, sound((1, None, None), (12, SAM_HZ, None), (1, None, None), (12, None, ADA_HZ), (1, None, None)), 0)
        end(env, s)
        env.wait_jobs()
        assert named(detail(env, sid)) == {"1000": (SAM, "microphone")}
        # Named by hand, it keeps that name whatever is set in Settings afterwards.
        assert env.ui("PUT", f"/sessions/{sid}/voices/1000", json={"name": "Samuel Osei"}).status_code == 200
        env.ui("PUT", "/settings", json={"yourName": "S. Osei"})
        d = detail(env, sid)
        assert named(d) == {"1000": ("Samuel Osei", "you")}
        assert [(c["source"], c["name"]) for c in d["who"]["voices"]["1000"]["suggestions"]] == [("microphone", "S. Osei")]
    finally:
        env.close()


def test_what_you_said_of_the_microphones_names_holds_under_a_new_name(tmp_path):
    # The person recording says a few words only (the microphone suggests); later somebody else
    # speaks into their microphone at length, while they listen (the microphone is sure).
    heard = [(1000, 7000, 0), (8000, 20000, 1), (21000, 33000, 2)]
    env = words_env(tmp_path, heard)
    try:
        s = start(env)
        sid = s["sessionId"]
        send(env, s, sound((1, None, None), (6, SAM_HZ, None), (1, None, None), (12, None, ADA_HZ), (1, None, None), (12, ALAN_HZ, None), (1, None, None)), 0)
        end(env, s)
        env.wait_jobs()
        d = detail(env, sid)
        assert named(d) == {"1002": ("You", "microphone")}
        assert [(c["name"], c["strong"]) for c in d["who"]["voices"]["1000"]["suggestions"]] == [("You", False)]
        # You say which is you.
        for voice, accept in (("1000", True), ("1002", False)):
            r = env.ui("POST", f"/sessions/{sid}/voices/{voice}/suggestion", json={"name": "You", "accept": accept})
            assert r.status_code == 200, r.text
        assert named(detail(env, sid)) == {"1000": ("You", "you")}
        # Your name set afterwards is the name of the voice you said is you, and the other is still not you.
        env.ui("PUT", "/settings", json={"yourName": SAM})
        d = detail(env, sid)
        assert named(d) == {"1000": (SAM, "you")} and d["who"]["voices"]["1002"]["suggestions"] == []
        names = on_disk(env, sid)[1]["names"]
        assert names["given"]["1000"]["from"] == "microphone" and names["rejected"] == {"1002": ["You", SAM]}
        # And so on, name after name.
        env.ui("PUT", "/settings", json={"yourName": "S. Osei"})
        assert named(detail(env, sid)) == {"1000": ("S. Osei", "you")}
        assert on_disk(env, sid)[1]["names"]["rejected"] == {"1002": ["You", SAM, "S. Osei"]}
    finally:
        env.close()


@pytest.mark.parametrize("bad", [5, ["Sam"], {"name": "Sam"}])
def test_what_your_name_can_be(env, bad):
    r = env.ui("PUT", "/settings", json={"yourName": bad})
    assert r.status_code == 400 and "yourName" in r.json()["error"]
    assert env.ui("GET", "/settings").json()["yourName"] is None
    assert env.ui("PUT", "/settings", json={"yourName": "   "}).json()["yourName"] is None
    assert env.ui("PUT", "/settings", json={"yourName": "Sam   Osei" + "x" * 200}).json()["yourName"] == ("Sam Osei" + "x" * 200)[:naming.NAME_MAX]


def test_a_voice_on_both_channels_is_not_taken_for_the_person_recording(tmp_path):
    # Four voices, told apart by a model that does: Ada in the meeting, heard through headphones;
    # the person recording; Grace, in the room with them and in the meeting on a laptop of her
    # own; Alan in the meeting, echoed into the microphone by the loudspeakers.
    heard = [(1000, 13000, 0), (14000, 26000, 1), (27000, 39000, 2), (40000, 52000, 3)]
    env = words_env(tmp_path, heard)
    try:
        s = start(env)
        sid, rid = s["sessionId"], s["recordingId"]
        send(env, s, sound((1, None, None), (12, None, ADA_HZ), (1, None, None), (12, SAM_HZ, None), (1, None, None),
                           (12, (GRACE_HZ, 0.15), GRACE_HZ), (1, None, None), (12, (ALAN_HZ, 0.03), ALAN_HZ), (1, None, None)), 0)
        end(env, s)
        env.wait_jobs()
        d = detail(env, sid)
        assert [(j["kind"], j["status"]) for j in d["jobs"]] == [("transcribe", "done"), ("speakers", "done")]
        assert d["jobs"][1]["info"] == "4 voices heard. The transcript's lines were given to the voices Talkers heard. The voice on the microphone alone is the person recording."
        assert named(d) == {"1001": ("You", "microphone")}
        assert all(d["who"]["voices"][v]["suggestions"] == [] for v in ("1000", "1002", "1003"))
        measured = on_disk(env, sid)[1]["names"]["evidence"][rid]["microphone"]["voices"]
        on_mic = {v: (m["heardMs"], m["micMs"]) for v, m in measured.items()}
        assert all(heard >= 11_500 for heard, _ in on_mic.values()) and on_mic["1001"][1] == on_mic["1001"][0]
        assert [on_mic[v][1] for v in ("1000", "1002", "1003")] == [0, 0, 0]
    finally:
        env.close()


def test_a_recording_that_says_nothing_of_its_channels_has_no_person_recording(tmp_path):
    heard = [(1000, 13000, 0), (14000, 26000, 1)]
    env = words_env(tmp_path, heard)
    try:
        s = start(env, channelRoles=None)
        send(env, s, sound((1, None, None), (12, None, ADA_HZ), (1, None, None), (12, SAM_HZ, None), (1, None, None)), 0)
        end(env, s)
        env.wait_jobs()
        d = detail(env, s["sessionId"])
        assert len(d["who"]["voices"]) == 2 and named(d) == {} and "names" not in on_disk(env, s["sessionId"])[1]
    finally:
        env.close()


def test_moments_of_a_recording_still_being_made_are_not_measured(tmp_path):
    env = words_env(tmp_path)
    try:
        s = start(env)
        send(env, s, sound((1, None, None), (2, SAM_HZ, None), (1, None, None)), 0)
        entry = env.app.library.get(s["sessionId"])
        assert env.app.moments_of(entry, entry.recording(s["recordingId"])) is None
        end(env, s)
        env.wait_jobs()
        entry = env.app.library.get(s["sessionId"])
        found = env.app.moments_of(entry, entry.recording(s["recordingId"]))
        assert isinstance(found, Moments) and 40 <= len(found.mine) <= 42
        assert found.mine[11:30].all() and not found.mine[:10].any() and not found.mine[31:].any()
    finally:
        env.close()
