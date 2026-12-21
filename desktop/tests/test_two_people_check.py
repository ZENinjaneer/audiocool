"""tools/two_people_check.py: how it judges what it sees, and that its stand-in has the server's
own rules decide what runs beside a recording (live text from the registry's loaded model, and
the stand-in GPUs as nvidia-smi would list them), so that its run means something. Plain
requests with a cookie jar, no browser."""

from __future__ import annotations

import json
import socket
import sys
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import two_people_check as check  # noqa: E402
from conftest import pcm, wait_for  # noqa: E402
from test_cluster_check import Browser  # noqa: E402

# -- judging -------------------------------------------------------------------------------------


def test_the_cluster_addresses_come_from_the_ports_given_else_the_harness_environment():
    assert check.cluster_addresses({}) == ("http://audiocool.audiocool.test:28480", "http://keycloak.audiocool.test:28481/realms/audiocool")
    env = {"AUDIOCOOL_KIND_APP_PORT": "28490", "AUDIOCOOL_KIND_KEYCLOAK_PORT": "28491"}
    assert check.cluster_addresses(env) == ("http://audiocool.audiocool.test:28490", "http://keycloak.audiocool.test:28491/realms/audiocool")
    assert check.cluster_addresses(env, 1, 2) == ("http://audiocool.audiocool.test:1", "http://keycloak.audiocool.test:2/realms/audiocool")


def test_the_passwords_folder_is_the_one_given_else_the_harness_state():
    assert check.state_folder({"AUDIOCOOL_KIND_STATE": "/x/state"}, Path("/given")) == Path("/given")
    assert check.state_folder({"AUDIOCOOL_KIND_STATE": "/x/state"}) == Path("/x/state")
    assert check.state_folder({}) == check.KIND_STATE


def test_differences_name_where_two_answers_differ_but_for_what_is_left_aside():
    before = {"a": 1, "models": [{"id": "m", "status": None}], "signedIn": {"codesLapseAt": 5, "name": "G"}}
    assert check.differences(before, json.loads(json.dumps(before))) == []
    after = {"a": 2, "models": [{"id": "m", "status": None, "loaded": True}], "signedIn": {"codesLapseAt": 9, "name": "G"}, "new": 0}
    assert check.differences(before, after) == ["a", "models[0].loaded", "new"]  # (codesLapseAt moves on of itself)
    assert check.differences(before, after, ignore=frozenset())[-2:] == ["new", "signedIn.codesLapseAt"]
    assert check.differences([1, 2], [1]) == ["the whole answer"]
    assert check.differences("text", "other text") == ["the whole answer"]


def test_marks_are_found_but_for_what_was_asked():
    marks = {"a1b2c3d4e5f6", "recword", "Ada Example", ""}
    assert check.marks_in("nothing here", marks) == []
    assert check.marks_in('{"q": "recword", "id": "a1b2c3d4e5f6"}', marks, but={"recword"}) == ["a1b2c3d4e5f6"]


def test_the_live_state_says_somebody_records_only_where_it_starts_otherwise_than_alone():
    assert check.live_state_verdict("loading", "loading")[0] is True
    ok, words = check.live_state_verdict("loading", "ready")
    assert ok is False and "'ready'" in words and "'loading'" in words
    assert check.live_state_verdict("ready", "ready")[0] is None  # (a model that loads at once tells nothing)
    assert check.live_state_verdict(None, "ready")[0] is None


def test_the_jobs_pages_line_under_a_waiting_job_is_read_as_a_number():
    assert check.ahead_shown("next") == 0
    assert check.ahead_shown(" 3 ahead\n") == 3
    assert check.ahead_shown("Queued") is None and check.ahead_shown("") is None


def test_jobs_beside_a_recording_went_on_only_if_all_were_done():
    done = {"j1": {"status": "done"}, "j2": {"status": "done"}}
    assert check.beside_verdict(done, 4.0) == (True, "all 2 done while the other recorded")
    ok, words = check.beside_verdict({"j1": {"status": "done"}, "j2": {"status": "queued", "ahead": 1, "started": False}}, 60)
    assert not ok and "1 of 2 not done after 60 s" in words and "queued throughout (1 ahead)" in words
    assert "decision 1" in words  # (none started: everybody's jobs wait, and the check says so)
    ok, words = check.beside_verdict({"j1": {"status": "running"}, "j2": {"status": "error", "error": "boom"}}, 60)
    assert not ok and "still running" in words and "failed (boom)" in words and "decision 1" not in words
    ok, words = check.beside_verdict({"j1": {"status": "queued", "started": True}}, 9)
    assert "put off" in words and "decision 1" not in words  # (it was let start, and stopped again)
    # With no speech model every transcription fails: one that failed was let run.
    assert check.beside_verdict({"j1": {"status": "error", "error": "no model"}}, 9, failing=True)[0] is True
    assert check.beside_verdict({"j1": {"status": "queued"}}, 9, failing=True)[0] is False
    assert check.beside_verdict({}, 9)[0] is False


def test_a_job_that_went_back_to_the_queue_after_it_ran_is_seen():
    # (The second review: the check kept only each job's last state, so running, queued,
    # running, done passed.)
    assert check.went_back(["queued", "running", "queued", "running", "done"])
    assert not check.went_back(["queued", "running", "done"]) and not check.went_back(["queued"]) and not check.went_back([])
    assert check.progress_went_back([0.0, 0.5, 0.2]) and not check.progress_went_back([0.0, 0.5, 0.5, 1.0])


def test_how_many_are_ahead_is_judged_against_what_there_is():
    # (The second review: any number passed, "next" every time included.)
    assert check.ahead_verdict([(1, 1, 3), (2, 1, 2)])[0] is True
    ok, words = check.ahead_verdict([(0, 1, 3)])
    assert not ok and "0 ahead, with 1 of the person's own ahead of it" in words
    assert check.ahead_verdict([(4, 1, 3)])[0] is False
    assert check.ahead_verdict([(9, 1, None)])[0] is True  # (on a cluster, nobody else's are known)
    assert check.ahead_verdict([])[0] is False


def test_a_jobs_phases_beside_a_recording_are_judged_against_those_alone():
    # (The second review: phases were never compared, and "Loading" beside a recording alone said so.)
    assert check.phases_verdict({"j": ["Loading Fake best"]}, ["Loading Fake best"], exact=True)[0] is True
    ok, words = check.phases_verdict({"j": ["Loading Fake best", "Transcribing"]}, ["Transcribing"], exact=True)
    assert not ok and "with nobody recording ['Transcribing']" in words
    assert check.phases_verdict({"j": ["Transcribing"]}, ["Loading Fake best", "Transcribing"], exact=False)[0] is True
    assert check.phases_verdict({"j": ["Loading Fake best"]}, ["Transcribing"], exact=False)[0] is False
    assert check.phases_verdict({}, [], exact=True)[0] is False


def test_what_looking_cant_tell_of_the_phases_is_named_and_not_held_against_the_jobs():
    # (On a GPU, a job with nobody recording is over in about 2 s: its loading phase, its model
    # loaded already, lasts a few milliseconds, where beside a recording it loads a model of its
    # own on the processor under the same words for seconds. The first runs on a GPU cluster
    # failed on that, and on "Timing the words", unseen in looks every half second.)
    alone = ["Finding speech", "Transcribing", "Timing the words"]
    beside = {"a": {"phases": ["Loading M", "Reading the audio", "Finding speech", "Transcribing", "Timing the words"],
                    "looks": {"Loading M": 30, "Reading the audio": 1, "Finding speech": 2, "Transcribing": 40, "Timing the words": 9}},
              "b": {"phases": ["Loading M", "Transcribing", "Waiting for a GPU"],
                    "looks": {"Loading M": 25, "Transcribing": 30, "Waiting for a GPU": 6}}}
    untold = check.untold_phases(beside, alone, {"M"})
    assert set(untold) == {"Loading M", "Reading the audio"}
    assert "loading phase" in untold["Loading M"] and "one look" in untold["Reading the audio"]
    # A phase seen in several looks beside the recording and never with nobody recording is still held against them.
    ok, words = check.phases_verdict({j: s["phases"] for j, s in beside.items()}, alone, exact=False, untold=untold)
    assert not ok and "['Waiting for a GPU']" in words
    del beside["b"]
    ok, words = check.phases_verdict({j: s["phases"] for j, s in beside.items()}, alone, exact=False, untold=untold)
    assert ok and "but for ['Loading M', 'Reading the audio'], which looking can't tell" in words
    # Another model's loading phase is not theirs; and the server's own record (the stand-in) leaves nothing untold.
    assert "Loading M" not in check.untold_phases(beside, alone, {"Other"})
    assert check.phases_verdict({"a": ["Loading M", "Transcribing"]}, ["Transcribing"], exact=True, untold={"Loading M"})[0] is False


def test_live_text_that_left_part_of_the_recording_without_lines_is_seen():
    # (The second review: the live text was only checked to be there; a stall or lost lines passed.)
    lines = [{"s": s, "e": s + 9000} for s in range(0, 60000, 12000)]
    assert check.live_gaps_verdict(lines, 62000, 12000, 3000)[0] is True
    gap = [line for line in lines if not 12000 <= line["s"] < 48000]
    ok, words = check.live_gaps_verdict(gap, 62000, 12000, 3000)
    assert not ok and "without a line" in words
    ok, words = check.live_gaps_verdict(lines[:2], 120000, 12000, 3000)
    assert not ok and "nothing after" in words
    # However far it lagged, by the server's word: lagging is let be (decision 1), losing isn't.
    assert check.live_gaps_verdict(lines[:2], 120000, 12000, 80000)[0] is True
    assert check.live_gaps_verdict([], 1000, 12000, 0)[0] is False


def test_whether_there_is_a_real_speech_model_is_told_by_the_first_transcript():
    assert check.speech_verdict("auto", "done", None, "ask what your country can do", "country")[0] is True
    assert check.speech_verdict("auto", "error", "Fake isn't on this server", "", "country")[0] is False
    assert check.speech_verdict("auto", "done", None, "", "country")[0] is False
    assert check.speech_verdict("auto", "done", None, "ask what your county can do", "country")[0] is None  # (a model that misheard: a failure)
    assert check.speech_verdict("auto", "running", None, "", "country")[0] is None  # (a job that didn't end tells nothing)
    assert check.speech_verdict("no", "done", None, "country", "country")[0] is False
    assert check.speech_verdict("yes", "error", "error", "", "country")[0] is True


def test_how_long_a_job_took_is_the_servers_word_else_what_was_seen():
    clock = check.JobClock()
    clock.saw([{"id": "j", "status": "queued"}], now=1.0)
    clock.saw([{"id": "j", "status": "running"}], now=2.0)
    clock.saw([{"id": "j", "status": "running"}], now=3.0)
    clock.saw([{"id": "j", "status": "done"}], now=4.5)
    assert clock.took({"id": "j", "startedAt": None, "finishedAt": None}) == 2.5 and clock.started("j") == 2.0
    assert clock.took({"id": "j", "startedAt": 1000, "finishedAt": 1800}) == 0.8
    assert clock.took({"id": "never seen running"}) is None


def test_each_upload_is_a_file_of_its_own(tmp_path):
    clip = (0.3 * np.sin(np.arange(16000) / 5)).astype(np.float32)
    paths = check.distinct_wavs(clip, 16000, tmp_path, ["a.wav", "b.wav", "c.wav"])
    assert len({p.read_bytes() for p in paths}) == 3  # (a library takes a file it has for the one it has)
    for p in paths:
        with wave.open(str(p)) as w:
            assert (w.getnchannels(), w.getframerate()) == (1, 16000) and 16000 < w.getnframes() < 32000


def test_a_summary_of_measurements():
    assert check.summary([]) == "nothing measured"
    assert check.summary([1.0, 3.0, 2.0]) == "median 2.0 s, most 3.0 s (of 3)"


# -- the stand-in --------------------------------------------------------------------------------


def call(b: Browser, url: str, method: str = "GET", body: bytes | None = None, json_body=None) -> tuple[int, dict | None]:
    """A request of the page's (with its header), through the browser's cookies."""
    headers = {"X-AudioCool": "1"}
    if json_body is not None:
        body, headers["Content-Type"] = json.dumps(json_body).encode(), "application/json"
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with b.opener.open(req, timeout=30) as r:
            status, text = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        status, text = e.code, e.read().decode()
    try:
        return status, json.loads(text)
    except ValueError:
        return status, None


@pytest.fixture
def stand_in(tmp_path, request):
    resolve = socket.getaddrinfo  # (the stand-in sends *.test to this computer: put back after)
    app, issuer, passwords, stop, records = check.start_stand_in(tmp_path, gpus=request.param, job_seconds=0.2, load_seconds=0.3)
    people = {}
    for who in ("ada", "grace"):
        people[who] = Browser()
        status, _, url = people[who].sign_in(app, who, passwords[who])
        assert status == 200 and url == app + "/"
    yield app, people, records
    stop()
    socket.getaddrinfo = resolve


def upload(b: Browser, app: str, name: str, tmp_path: Path) -> dict:
    path = check.distinct_wavs((0.3 * np.sin(np.arange(16000) / 5)).astype(np.float32), 16000, tmp_path, [name])[0]
    status, answer = call(b, f"{app}/ui/api/import/media?name={name}", "POST", path.read_bytes())
    assert status == 201, answer
    (job,) = answer["jobs"]
    return job


def job_of(b: Browser, app: str, job: dict) -> dict:
    return {j["id"]: j for j in call(b, app + "/ui/api/jobs")[1]["jobs"]}[job["id"]]


@pytest.mark.parametrize("stand_in", [2], indirect=True)
def test_with_two_stand_in_gpus_a_job_beside_a_recording_runs_and_the_recorders_own_waits(stand_in, tmp_path):
    app, people, records = stand_in
    ada, grace = people["ada"], people["grace"]
    status, stream = call(ada, app + "/ui/api/streams", "POST", json_body={"sampleRate": 16000, "channels": 1})
    assert status == 201 and stream["live"]["state"] == "loading"  # (the stand-in's model takes a while to load, as a real one does)
    call(ada, f"{app}/ui/api/streams/{stream['id']}?offset=0", "PATCH", pcm(1.0, 0.3, sr=16000))
    assert wait_for(lambda: call(ada, f"{app}/ui/api/streams/{stream['id']}")[1]["live"]["state"] == "ready", 10)
    info = call(ada, app + "/ui/api/info")[1]  # (ada is an admin: she sees what the models are doing)
    assert (info["liveModel"], info["liveDevice"], info["cuda"]) == ("Fake best", "cuda", True)
    hers, his = upload(ada, app, "ada.wav", tmp_path), upload(grace, app, "grace.wav", tmp_path)
    assert wait_for(lambda: job_of(grace, app, his)["status"] == "done", 15), job_of(grace, app, his)
    ran = {j["id"]: j for j in records()}  # (the server's own record: a person may not be told where a job ran)
    assert ran[his["id"]]["device"] == "cuda" and ran[his["id"]]["owner"] != ran[hers["id"]]["owner"]  # (on the other stand-in GPU)
    time.sleep(0.5)
    assert job_of(ada, app, hers)["status"] == "queued"
    call(ada, f"{app}/ui/api/streams/{stream['id']}/end", "POST")
    assert wait_for(lambda: job_of(ada, app, hers)["status"] == "done", 15)


@pytest.mark.parametrize("stand_in", [0], indirect=True)
def test_with_no_gpu_the_stand_ins_live_text_has_the_processor(stand_in):
    app, people, _ = stand_in
    ada = people["ada"]
    status, stream = call(ada, app + "/ui/api/streams", "POST", json_body={"sampleRate": 16000, "channels": 1})
    assert status == 201
    info = call(ada, app + "/ui/api/info")[1]
    assert (info["liveDevice"], info["cuda"]) == ("cpu", False)
    call(ada, f"{app}/ui/api/streams/{stream['id']}/end", "POST")
