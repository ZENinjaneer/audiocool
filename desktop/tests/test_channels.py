"""The two channels of a meeting recorded from a browser, in step (channels.py): the microphone
has the meeting's sound too, through the loudspeakers, and not at the moment the meeting's own
channel has it. How far apart they are is found from the sound; a model is given one track in
which every voice is once; and what is found is kept with the recording for the page.

The voices are noise with a syllable's beat, each its own; the room is a weaker copy of the
meeting's sound on the microphone, with two reflections, ``AHEAD`` ms before the meeting's
channel has it.
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import pytest

from audiocool_desktop import audio, channels
from audiocool_desktop.channels import GRID_MS
from conftest import Env
from standins import TalkersEngine, WordsEngine
from test_meeting import RATE, ROLES, end, send, start
from test_streams import folder_of, on_disk

#: How much sooner the microphone has the meeting's sound than the meeting's own channel (ms).
AHEAD = 480
#: How loud the meeting's sound is on the microphone, against its own channel.
ECHO = 0.3


def voice(seconds: float, seed: int, level: float = 0.2) -> np.ndarray:
    """Somebody speaking for ``seconds``: noise of their own, rising and falling four times a second."""
    n = int(seconds * RATE)
    beat = 0.55 + 0.45 * np.sin(2 * np.pi * 4 * np.arange(n) / RATE + seed)
    return (level * np.random.default_rng(seed).standard_normal(n) * beat).astype(np.float32)


def later(x: np.ndarray, ms: float) -> np.ndarray:
    shift = int(round(ms * RATE / 1000))
    out = np.zeros_like(x)
    out[shift:] = x[:len(x) - shift]
    return out


def meeting(seconds: float, others: list[tuple[float, int]], mine: list[tuple[float, float, int, float]], echo: bool = True) -> np.ndarray:
    """Two channels, (samples, 2), the microphone's first. ``others``: when somebody in the
    meeting starts (s, on the loudspeakers) and who; ``mine``: when the person recording speaks
    (start s, how long, who, how loud). Without ``echo``, headphones: the microphone has only them."""
    n = int(seconds * RATE)
    said = np.zeros(n, np.float32)  # what the meeting app plays
    for at, seed in others:
        part = voice(10.0, seed)
        said[int(at * RATE):int(at * RATE) + len(part)] += part[:n - int(at * RATE)]
    floor = np.random.default_rng(99).standard_normal((n, 2)).astype(np.float32) * np.float32(0.0005)
    mic = floor[:, 0].copy()
    if echo:
        mic += ECHO * said + 0.4 * ECHO * later(said, 20) + 0.2 * ECHO * later(said, 45)
    for at, seconds_, seed, level in mine:
        part = voice(seconds_, seed, level)
        mic[int(at * RATE):int(at * RATE) + len(part)] += part
    return np.stack([mic, later(said, AHEAD) + floor[:, 1]], axis=1)


#: Somebody speaks for ten seconds; the person recording answers 150 ms after they stop; somebody
#: else speaks and is talked over, loudly, from 7 s in; the person recording speaks alone; and on
#: from there the meeting goes on as it began, so that how far apart the channels are can be found
#: in each stretch.
OTHERS = [(1.0, 1), (17.0, 2), (40.0, 3), (52.0, 4)]
MINE = [(11.15, 4.85, 7, 0.25), (24.0, 2.0, 8, 0.3), (30.0, 8.0, 9, 0.25)]


def write(path, pcm: np.ndarray) -> None:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes((np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes())


@pytest.fixture
def short_stretches(monkeypatch):
    """Stretches of six seconds, one after another: a recording of a minute has several."""
    monkeypatch.setattr(channels, "LAG_WINDOW_S", 6)
    monkeypatch.setattr(channels, "LAG_EVERY_S", 6)


def test_how_far_apart_the_channels_are_is_found_from_the_sound(tmp_path, short_stretches):
    path = tmp_path / "two.wav"
    write(path, meeting(64, OTHERS, MINE))
    assert abs(channels.lag_ms(path, ROLES) - AHEAD) <= 2
    # Named the other way round, the channels give the same answer.
    swapped = tmp_path / "swapped.wav"
    write(swapped, meeting(64, OTHERS, MINE)[:, ::-1])
    assert abs(channels.lag_ms(swapped, ROLES[::-1]) - AHEAD) <= 2


def test_a_few_stretches_that_fit_elsewhere_dont_hide_the_lag(tmp_path, short_stretches):
    # A sound that reached both channels at once (a notification, say) in two of the stretches.
    pcm = meeting(64, OTHERS, MINE)
    for at in (2.0, 44.0):
        burst = np.random.default_rng(int(at)).standard_normal(RATE).astype(np.float32) * np.float32(0.6)
        pcm[int(at * RATE):int(at * RATE) + RATE] += burst[:, None]
    path = tmp_path / "two.wav"
    write(path, pcm)
    assert abs(channels.lag_ms(path, ROLES) - AHEAD) <= 2


def test_with_headphones_on_there_is_nothing_to_tell_by(tmp_path, short_stretches):
    path = tmp_path / "two.wav"
    write(path, meeting(64, OTHERS, MINE, echo=False))
    assert channels.lag_ms(path, ROLES) is None


def test_two_voices_that_begin_and_end_sharply_are_not_taken_for_an_echo(tmp_path):
    # Headphones, and tones switched on and off at once: somebody in the meeting stops at 11 s,
    # you start at 11.9 s. The two sharp edges fit each other 900 ms apart, as an echo's would,
    # but the microphone has nothing of the meeting's sound then.
    t = np.arange(44 * RATE) / RATE
    meeting_ = 0.25 * np.sin(2 * np.pi * 300 * t) * (t < 11)
    mine = 0.4 * np.sin(2 * np.pi * 440 * t) * ((t >= 11.9) & (t < 30))
    path = tmp_path / "two.wav"
    write(path, np.stack([mine, meeting_], axis=1).astype(np.float32))
    assert channels.lag_ms(path, ROLES) is None


def cells(seconds_from: float, seconds_to: float) -> slice:
    return slice(int(round(seconds_from * 1000 / GRID_MS)), int(round(seconds_to * 1000 / GRID_MS)))


def test_the_microphone_is_the_person_recording_where_it_is_much_louder_than_the_echo(tmp_path):
    path = tmp_path / "two.wav"
    write(path, meeting(64, OTHERS, MINE))
    kept = channels.own_voice(channels.levels(path), ROLES, AHEAD)
    shift = AHEAD / 1000  # on the meeting channel's timeline
    # Nobody's voice but the echo while the others speak, and nothing in the silences.
    assert not kept[cells(1 + shift, 11 + shift)].any() and not kept[cells(17 + shift, 23.8 + shift)].any()
    assert not kept[cells(0, 0.9)].any() and not kept[cells(26.2 + shift, 29.9 + shift)].any()
    # The answer that comes at once, 150 ms after the voice it answers, keeps its start.
    assert kept[cells(11.2 + shift, 15.9 + shift)].all()
    # Talking over somebody, much louder than their echo, is kept all through.
    assert kept[cells(24.1 + shift, 25.9 + shift)].all()
    assert kept[cells(30.1 + shift, 37.9 + shift)].all() and not kept[cells(38.3 + shift, 39.9 + shift)].any()


def test_a_model_is_given_every_voice_once(tmp_path):
    pcm = np.clip(meeting(64, OTHERS, MINE), -1, 1)
    path = tmp_path / "two.wav"
    write(path, pcm)
    track = channels.heard(path, ROLES, AHEAD)
    assert track.dtype == np.float32 and abs(len(track) - len(pcm)) <= RATE // 100
    at = lambda s: slice(int(s * RATE), int((s + 1) * RATE))  # noqa: E731 - a second from s
    shift = AHEAD / 1000
    # While somebody in the meeting speaks: their voice from the meeting's channel, and no echo of it.
    for s in (3, 8, 19):
        assert np.abs(track[at(s + shift)] - pcm[at(s + shift)][:, 1]).max() < 0.01
    # The person recording, moved into step, where they speak.
    for s in (12, 32, 36):
        mine = later(pcm[:, 0], AHEAD)[at(s + shift)]
        assert np.abs(track[at(s + shift)] - mine).max() < 0.01


# ---- Through the app ------------------------------------------------------------------------


class Ears(WordsEngine):
    """A model that writes a word a second, and keeps what it was given to hear."""

    def __init__(self):
        super().__init__("fake-best", "Fake best")
        self.given: list[tuple[str, np.ndarray]] = []

    def transcribe_file(self, path, progress=lambda f, phase=None: None, cancelled=lambda: False):
        self.given.append((str(path), audio.decode(path)))
        return super().transcribe_file(path, progress, cancelled)


def recorded(tmp_path, pcm: np.ndarray, *more):
    """A meeting sent as the Record page sends it, transcribed: the app, the model, and the
    session's and recording's ids. ``more`` are further models (one that tells voices apart)."""
    ears = Ears()
    env = Env(tmp_path, engines=[ears, WordsEngine("fake-fast", "Fake fast"), *more])
    s = start(env)
    send(env, s, (np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes(), 0)
    end(env, s)
    env.wait_jobs(60)
    return env, ears, s["sessionId"], s["recordingId"]


def test_a_meeting_with_its_echo_is_transcribed_from_one_track_and_its_lag_kept(tmp_path, short_stretches):
    pcm = meeting(64, OTHERS, MINE)
    env, ears, sid, rid = recorded(tmp_path, pcm)
    try:
        (given, heard), = ears.given
        assert given.endswith(".wav")  # not the recording: a track made of it
        # The echo is not in it. The microphone had the first voice from 1 s, the meeting's
        # channel only from 1.48 s: in between there is nothing to hear but the echo, ...
        level = lambda x, a, b: 20 * np.log10(np.sqrt(np.mean(np.square(x[int(a * RATE):int(b * RATE)]))) + 1e-9)  # noqa: E731
        assert level(pcm[:, 0], 1.1, 1.4) > -40
        # ...and the track has nothing there, while it has the voice once the meeting does.
        assert level(heard, 1.1, 1.4) < -55 and level(heard, 2, 9) > -30
        # How far apart the channels are is kept with the recording, and the page is told.
        lag = on_disk(env, sid)[1]["streams"][rid]["lag"]
        assert abs(lag["ms"] - AHEAD) <= 25 and lag["bytes"] > 0
        info = next(r for r in env.ui("GET", f"/sessions/{sid}").json()["summary"]["recordings"] if r["id"] == rid)
        assert info["channelRoles"] == ROLES and info["channelLag"] == {"ms": lag["ms"]}
    finally:
        env.close()


def test_with_headphones_on_a_model_is_given_the_recording_as_it_is(tmp_path, short_stretches):
    env, ears, sid, rid = recorded(tmp_path, meeting(64, OTHERS, MINE, echo=False))
    try:
        (given, _), = ears.given
        assert given == str(folder_of(env, sid) / on_disk(env, sid)[0]["recordings"][0]["file"])
        assert on_disk(env, sid)[1]["streams"][rid]["lag"]["ms"] is None
        info = next(r for r in env.ui("GET", f"/sessions/{sid}").json()["summary"]["recordings"] if r["id"] == rid)
        assert info["channelLag"] == {"ms": None}
    finally:
        env.close()


def level(x: np.ndarray, start: float, end: float) -> float:
    """How loud a track is between two moments (dBFS)."""
    return float(20 * np.log10(np.sqrt(np.mean(np.square(x[int(start * RATE):int(end * RATE)]))) + 1e-9))


def info_of(env, sid: str, rid: str) -> dict:
    return next(r for r in env.ui("GET", f"/sessions/{sid}").json()["summary"]["recordings"] if r["id"] == rid)


def test_what_the_models_hear_is_chosen_when_transcribing_again(tmp_path, short_stretches):
    env, ears, sid, rid = recorded(tmp_path, meeting(64, OTHERS, MINE))
    shift = AHEAD / 1000
    try:
        assert (info_of(env, sid, rid)["hear"], info_of(env, sid, rid)["heard"]) == ("both", "both")
        again = lambda hear: env.ui("POST", f"/sessions/{sid}/transcribe", json={"model": "fake-best", "recordingIds": None, "hear": hear})  # noqa: E731
        assert again("meeting").status_code == 200
        env.wait_jobs(60)
        given, track = ears.given[-1]
        # The meeting's sound alone: the others, and not the person recording on their own.
        assert given.endswith(".wav") and level(track, 2 + shift, 9 + shift) > -30 and level(track, 31 + shift, 37 + shift) < -50
        assert (info_of(env, sid, rid)["hear"], info_of(env, sid, rid)["heard"]) == ("meeting", "meeting")
        assert on_disk(env, sid)[1]["transcripts"][rid]["heard"] == "meeting"
        assert again("mic").status_code == 200
        env.wait_jobs(60)
        given, track = ears.given[-1]
        # The microphone alone, in step: the person recording, and the others as their echo,
        # which comes when the meeting's channel has them and not the half second before.
        assert level(track, 31 + shift, 37 + shift) > -30 and level(track, 2 + shift, 9 + shift) > -40 and level(track, 1.1, 1.4) < -50
        assert (info_of(env, sid, rid)["hear"], info_of(env, sid, rid)["heard"]) == ("mic", "mic")
        assert again("everything").status_code == 400 and info_of(env, sid, rid)["hear"] == "mic"
    finally:
        env.close()


def test_the_voices_are_told_apart_again_in_the_sound_the_transcript_is_made_of(tmp_path, short_stretches):
    talkers = TalkersEngine("talkers", "Talkers", [(1500, 11500, 0), (11600, 16400, 1), (17500, 27500, 0)])
    env, ears, sid, rid = recorded(tmp_path, meeting(64, OTHERS, MINE), talkers)
    try:
        assert len(talkers.calls) == 1 and on_disk(env, sid)[1]["turns"][rid]["heard"] == "both"
        assert env.ui("POST", f"/sessions/{sid}/transcribe", json={"model": "fake-best", "recordingIds": None, "hear": "meeting"}).status_code == 200
        env.wait_jobs(60)
        sidecar = on_disk(env, sid)[1]
        assert len(talkers.calls) == 2 and sidecar["turns"][rid]["heard"] == "meeting" and sidecar["transcripts"][rid]["speakersFrom"] == "talkers"
        # Transcribed again from the same sound, the voices aren't looked for once more.
        assert env.ui("POST", f"/sessions/{sid}/transcribe", json={"model": "fake-best", "recordingIds": None, "hear": "meeting"}).status_code == 200
        env.wait_jobs(60)
        assert len(talkers.calls) == 2 and on_disk(env, sid)[1]["transcripts"][rid]["speakersFrom"] == "talkers"
    finally:
        env.close()


def test_with_voices_not_told_apart_by_themselves_a_new_choice_keeps_the_speakers_it_has(tmp_path, short_stretches):
    talkers = TalkersEngine("talkers", "Talkers", [(1500, 11500, 0), (11600, 16400, 1), (17500, 27500, 0)])
    env, ears, sid, rid = recorded(tmp_path, meeting(64, OTHERS, MINE), talkers)
    try:
        env.app.config.update(autoTellVoices=False)
        assert env.ui("POST", f"/sessions/{sid}/transcribe", json={"model": "fake-best", "recordingIds": None, "hear": "meeting"}).status_code == 200
        env.wait_jobs(60)
        session, sidecar = on_disk(env, sid)
        # The turns found in both channels keep the meeting channel's time: the new transcript
        # has its speakers from them, and they aren't looked for again by themselves.
        assert len(talkers.calls) == 1 and sidecar["transcripts"][rid]["heard"] == "meeting" and sidecar["turns"][rid]["heard"] == "both"
        assert sidecar["transcripts"][rid]["speakersFrom"] == "talkers" and session["recordings"][0]["speakers"]
        # Asked for, they are found again in the transcript's sound.
        assert env.ui("POST", f"/sessions/{sid}/speakers").status_code == 200
        env.wait_jobs(60)
        assert len(talkers.calls) == 2 and on_disk(env, sid)[1]["turns"][rid]["heard"] == "meeting"
    finally:
        env.close()


def test_a_transcript_made_before_there_was_a_choice_takes_the_turns_found_since(tmp_path, short_stretches, monkeypatch):
    # Recorded and transcribed as before: nothing measured of the channels, so made of the
    # recording as it is, and its turns too.
    talkers = TalkersEngine("talkers", "Talkers", [(1500, 11500, 0), (11600, 16400, 1)])
    monkeypatch.setattr(channels, "lag_ms", lambda path, roles, db=None: None)
    env, ears, sid, rid = recorded(tmp_path, meeting(64, OTHERS, MINE), talkers)
    try:
        assert "heard" not in on_disk(env, sid)[1]["transcripts"][rid] and "heard" not in on_disk(env, sid)[1]["turns"][rid]
        monkeypatch.undo()
        env.app.library.update_stream(sid, rid, lag=None)  # measured afresh from here on
        talkers.heard = [(1500, 11500, 0), (11600, 16400, 1), (17500, 27500, 2)]
        assert env.ui("POST", f"/sessions/{sid}/speakers").status_code == 200
        env.wait_jobs(60)
        session, sidecar = on_disk(env, sid)
        # Told apart now in both channels in step, and the transcript has them all the same.
        assert sidecar["turns"][rid]["heard"] == "both" and sidecar["streams"][rid]["lag"]["ms"] is not None
        assert len({turn[2] for turn in session["recordings"][0]["speakers"]}) == 3
        # And they aren't asked for again and again.
        assert env.app.queue_speakers(sid, rid) == [] and len(talkers.calls) == 2
    finally:
        env.close()


def test_a_voice_is_remembered_from_the_sound_its_transcript_was_made_of(tmp_path, short_stretches):
    env, ears, sid, rid = recorded(tmp_path, meeting(64, OTHERS, MINE))
    shift = AHEAD / 1000
    try:
        # Another choice is waiting to be transcribed: what the voices are matched in is still
        # the sound the transcript and its turns were made of, both channels in step.
        env.app.library.update_stream(sid, rid, hear="meeting")
        entry = env.app.library.get(sid)
        samples = env.app.samples_of(entry, entry.recording(rid))
        assert level(samples, 31 + shift, 37 + shift) > -30  # the person recording, who isn't in the meeting's sound
    finally:
        env.close()


def test_a_choice_is_kept_only_with_a_request_that_holds(tmp_path, short_stretches):
    env, ears, sid, rid = recorded(tmp_path, meeting(64, OTHERS, MINE))
    try:
        r = env.ui("POST", f"/sessions/{sid}/transcribe", json={"model": "no-such-model", "recordingIds": None, "hear": "meeting"})
        assert r.status_code == 400 and info_of(env, sid, rid)["hear"] == "both" and len(ears.given) == 1
    finally:
        env.close()


def test_the_microphone_is_put_in_step_only_for_a_transcript_made_so(tmp_path, short_stretches, monkeypatch):
    env, ears, sid, rid = recorded(tmp_path, meeting(64, OTHERS, MINE))
    try:
        entry = env.app.library.get(sid)
        rec = entry.recording(rid)
        roles, db, lag = env.app.channels_of(entry, rec)
        in_step, as_recorded = channels.moments(db, roles, lag), channels.moments(db, roles, None)
        assert lag is not None and not np.array_equal(in_step.mine, as_recorded.mine)
        assert np.array_equal(env.app.moments_of(entry, rec).mine, in_step.mine)
        # A transcript made before there was a choice keeps the time the channels were recorded on.
        monkeypatch.setattr(type(entry), "desktop_transcript", lambda self, rec_id: {"model": "fake-best"})
        assert np.array_equal(env.app.moments_of(entry, rec).mine, as_recorded.mine)
    finally:
        env.close()


def test_a_copy_left_by_an_app_stopped_mid_job_goes_when_the_next_starts(tmp_path):
    import os
    import tempfile
    import time

    from audiocool_desktop import app as app_module

    folder = Path(tempfile.gettempdir())
    old, new = folder / f"{app_module.TRACK_PREFIX}test-old.wav", folder / f"{app_module.TRACK_PREFIX}test-new.wav"
    old.write_bytes(b"RIFF"), new.write_bytes(b"RIFF")
    then = time.time() - app_module.STALE_TRACK_S - 60
    os.utime(old, (then, then))
    env = Env(tmp_path)
    try:
        assert not old.exists() and new.exists()  # one still being read by another app is left alone
    finally:
        env.close()
        new.unlink(missing_ok=True)
        old.unlink(missing_ok=True)


# ---- What the session page starts on --------------------------------------------------------
# Both channels where the microphone has nothing of the meeting (headphones), and the meeting's
# sound alone where it has (loudspeakers), or where that isn't known. The page's part of it is
# checked in tools/meeting_check.py.


def test_how_much_of_the_meeting_is_on_the_microphone(tmp_path):
    def share(pcm: np.ndarray) -> float:
        path = tmp_path / "two.wav"
        write(path, pcm)
        return channels.copied(channels.levels(path), ROLES)

    loudspeakers, headphones = meeting(64, OTHERS, MINE), meeting(64, OTHERS, MINE, echo=False)
    echo = loudspeakers[:, 0] - headphones[:, 0]  # (the same voices and room: only the echo differs)
    # Through the loudspeakers the microphone has the meeting all the time the meeting is heard;
    # with headphones only where the person recording talks over somebody or answers at once.
    assert share(loudspeakers) >= 0.9 and share(headphones) < 0.2
    # A microphone that was silent has nothing of it.
    silent = loudspeakers.copy()
    silent[:, 0] = 0
    assert share(silent) == 0
    # What echo cancellation leaves: under the room's own noise it is nothing to tell by; above
    # it, the meeting is on the microphone, however much fainter than in the meeting's channel.
    for left, more in ((0.01, False), (0.1, True)):
        pcm = headphones.copy()
        pcm[:, 0] += left * echo
        assert (share(pcm) >= channels.ECHO_HEARD) is more, left


def test_whether_the_microphone_has_the_meeting():
    assert channels.mic_has_meeting(480, None) is True  # a lag is found only in a copy of the meeting
    assert channels.mic_has_meeting(-200, 0.1) is True
    assert channels.mic_has_meeting(None, 0.9) is True  # a copy that couldn't be placed
    assert channels.mic_has_meeting(None, 0.1) is False
    assert channels.mic_has_meeting(None, None) is None  # measured before the share was kept


def test_the_page_is_told_the_microphone_has_the_meeting_on_loudspeakers(tmp_path, short_stretches):
    env, _, sid, rid = recorded(tmp_path, meeting(64, OTHERS, MINE))
    try:
        kept = on_disk(env, sid)[1]["streams"][rid]["lag"]
        assert kept["copied"] >= 0.9 and kept["ms"] is not None
        info = info_of(env, sid, rid)
        assert info["micHasMeeting"] is True and info["channelLag"] == {"ms": kept["ms"]}
    finally:
        env.close()


def test_the_page_is_told_the_microphone_has_only_the_person_recording_with_headphones(tmp_path, short_stretches):
    env, _, sid, rid = recorded(tmp_path, meeting(64, OTHERS, MINE, echo=False))
    try:
        kept = on_disk(env, sid)[1]["streams"][rid]["lag"]
        assert kept["copied"] < 0.2 and kept["ms"] is None
        assert info_of(env, sid, rid)["micHasMeeting"] is False
    finally:
        env.close()


def test_an_echo_that_cant_be_placed_still_has_the_meeting_on_the_microphone(tmp_path, short_stretches, monkeypatch):
    monkeypatch.setattr(channels, "lag_ms", lambda path, roles, db=None: None)
    env, _, sid, rid = recorded(tmp_path, meeting(64, OTHERS, MINE))
    try:
        assert on_disk(env, sid)[1]["streams"][rid]["lag"]["ms"] is None
        assert info_of(env, sid, rid)["micHasMeeting"] is True
    finally:
        env.close()


def test_a_recording_measured_before_the_share_was_kept_isnt_known_until_its_next_job(tmp_path, short_stretches):
    env, _, sid, rid = recorded(tmp_path, meeting(64, OTHERS, MINE, echo=False))
    try:
        lag = on_disk(env, sid)[1]["streams"][rid]["lag"]
        env.app.library.update_stream(sid, rid, lag={"ms": lag["ms"], "bytes": lag["bytes"]})  # as an older app kept it
        assert info_of(env, sid, rid)["micHasMeeting"] is None and info_of(env, sid, rid)["channelLag"] == {"ms": None}
        entry = env.app.library.get(sid)
        env.app.channels_of(entry, entry.recording(rid))  # as each of its jobs does
        again = on_disk(env, sid)[1]["streams"][rid]["lag"]
        assert again["ms"] is None and again["bytes"] == lag["bytes"] and again["copied"] == lag["copied"]
        assert info_of(env, sid, rid)["micHasMeeting"] is False
    finally:
        env.close()


def test_a_share_that_cant_be_measured_is_left_unknown_and_takes_nothing_with_it(tmp_path, short_stretches, monkeypatch):
    def broken(db, roles):
        raise ValueError("can't be measured")

    monkeypatch.setattr(channels, "copied", broken)
    env, _, sid, rid = recorded(tmp_path, meeting(64, OTHERS, MINE, echo=False))
    try:
        kept = on_disk(env, sid)[1]["streams"][rid]["lag"]
        assert "copied" not in kept and kept["ms"] is None and kept["bytes"] > 0  # the lag is kept all the same
        assert info_of(env, sid, rid)["micHasMeeting"] is None  # so the page starts on the meeting's sound alone
        entry = env.app.library.get(sid)
        rec = entry.recording(rid)
        # The channels are still there for everything else: telling the person recording by the
        # microphone, and the moments that are theirs. Again on a later job, which tries the share again.
        for _ in range(2):
            found = env.app.channels_of(entry, rec)
            assert found is not None and found[2] is None and env.app.moments_of(entry, rec).mine.any()
    finally:
        env.close()
