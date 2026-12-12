"""What one person of a server people sign in to can't learn of what somebody else does there
(COMPLETENESS item 5's three side channels): that somebody is recording, from the live text's
state or the name of its model, or that somebody was, from where and how fast a job of one's own
ran. The single-user app shows all of it, as before. The people are test_spaces.py's invented
ones; the engines and GPUs are test_sharing_the_server.py's stand-ins."""

from __future__ import annotations

import json
import time

from audiocool_desktop.jobs import UNSHOWN
from conftest import wait_for
from test_sharing_the_server import SharedEnv, detector, phone_job, record, shared, status, talk  # noqa: F401 (fixtures)
from test_spaces import ADA, BOB, BOSS, SID


def held_ticks(server) -> None:
    """Stops the streams' own rounds (their thread waits an hour from its next one on), so that
    a stream isn't heard until the test has a round made (StreamManager.tick)."""
    manager = server.env.app.streams
    manager.tick_s = 3600
    time.sleep(0.3)  # (the round under way, and the one its wait was in, end)


def start(server, who: dict) -> dict:
    made = server.ui(who, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "A call"})
    assert made.status_code == 201, made.text
    return made.json()


def test_a_stream_is_ready_when_it_is_heard_not_when_somebody_elses_has_the_model_loaded(shared):
    env = shared.env
    ada = record(shared, ADA)  # her live text is loaded and ready
    held_ticks(shared)
    bob = start(shared, BOB)
    assert bob["live"]["state"] == "loading"  # was "ready" at once: somebody else's recording had the model loaded
    assert talk(shared, BOB, bob, 0.0)["live"]["state"] == "loading"
    env.app.streams.tick()  # the round that starts hearing his stream
    assert talk(shared, BOB, bob, 0.0)["live"]["state"] == "ready"
    for who, stream in ((ADA, ada), (BOB, bob)):
        shared.ui(who, "POST", f"/streams/{stream['id']}/end")
    env.app.streams.tick_s = 0.02
    env.wait_jobs()


def test_on_the_single_user_app_a_second_stream_is_ready_at_once_as_before(tmp_path, detector):  # noqa: F811
    env = SharedEnv(tmp_path, free=[20000])
    try:
        body = {"sampleRate": 16000, "channels": 1, "title": "A call"}
        first = env.client.post("/ui/api/streams", headers={"X-AudioCool": "1"}, json=body).json()
        assert wait_for(lambda: env.client.get(f"/ui/api/streams/{first['id']}").json()["live"]["state"] == "ready")
        env.app.streams.tick_s = 3600
        time.sleep(0.3)
        second = env.client.post("/ui/api/streams", headers={"X-AudioCool": "1"}, json=body).json()
        assert second["live"]["state"] == "ready"
        for stream in (first, second):
            env.client.post(f"/ui/api/streams/{stream['id']}/end", headers={"X-AudioCool": "1"})
        env.app.streams.tick_s = 0.02
        env.wait_jobs()
    finally:
        env.close()


def test_the_live_model_named_is_the_one_the_settings_choose_not_the_one_somebody_elses_recording_has(shared):
    env = shared.env
    ada = record(shared, ADA)  # heard by the default model, which stays in use until her recording ends
    assert shared.ui(BOSS, "PUT", "/settings", json={"liveModel": "fake-fast"}).status_code == 200
    info = shared.ui(BOB, "GET", "/info").json()
    assert (info["liveModel"], info["liveDevice"]) == ("Fake fast", "cuda")  # was "Fake best", hers
    bob = start(shared, BOB)
    assert bob["live"]["model"] == "Fake fast"
    assert env.app.streams.live.name == "Fake best"  # (what is in use)
    for who, stream in ((ADA, ada), (BOB, bob)):
        shared.ui(who, "POST", f"/streams/{stream['id']}/end")
    env.wait_jobs()
    # Nobody recording, in use and chosen are the same.
    assert shared.ui(BOB, "GET", "/info").json()["liveModel"] == env.app.streams.live.name == "Fake fast"


def never_shown(answer, path: str = "") -> list[str]:
    """Where in an answer a job's or a transcript's device, or a job's times, are given."""
    found = []
    if isinstance(answer, dict):
        for key, value in answer.items():
            if key in UNSHOWN and value is not None and (key == "device" or "status" in answer):
                found.append(f"{path}.{key}")
            found += never_shown(value, f"{path}.{key}")
    elif isinstance(answer, list):
        for i, value in enumerate(answer):
            found += never_shown(value, f"{path}[{i}]")
    return found


def test_a_person_isnt_told_where_or_how_fast_their_own_jobs_ran(shared):
    env = shared.env
    job = phone_job(shared, BOB)
    assert wait_for(lambda: status(shared, BOB, job)["status"] == "done", 15)
    mine = env.app.jobs.get(job["id"])
    assert mine["device"] == "cuda" and mine["startedAt"] and mine["finishedAt"]  # the queue's own record has them
    for path in ("/jobs", "/sessions", f"/sessions/{SID}"):
        answer = shared.ui(BOB, "GET", path).json()
        assert answer and not never_shown(answer), (path, never_shown(answer))
    (seen,) = [j for j in shared.ui(BOB, "GET", "/jobs").json()["jobs"] if j["id"] == job["id"]]
    assert {k: seen[k] for k in UNSHOWN} == dict.fromkeys(UNSHOWN)  # there, and None: the same fields as ever
    (rec,) = shared.ui(BOB, "GET", f"/sessions/{SID}").json()["summary"]["recordings"]
    assert rec["device"] is None and rec["transcriptSource"] == "desktop"
    # An agent of his is told no more (list_jobs: how long a job took).
    agent = shared.ui(BOB, "POST", "/agents/token").json()["token"]
    listed = shared.rpc(agent, "tools/call", {"name": "list_jobs", "arguments": {}}).json()["result"]
    jobs = (listed.get("structuredContent") or json.loads(listed["content"][0]["text"]))["jobs"]
    assert jobs and all(j["took"] is None for j in jobs)


def test_the_single_user_app_still_says_where_and_how_fast_a_job_ran(env):
    env.sync_with_audio()
    (job,) = env.client.post(f"/api/v1/sessions/{SID}/transcribe", headers=env.auth).json()["jobs"]
    env.wait_jobs()
    (seen,) = [j for j in env.client.get("/ui/api/jobs").json()["jobs"] if j["id"] == job["id"]]
    assert seen["device"] and seen["startedAt"] and seen["finishedAt"]
    (rec,) = env.client.get(f"/ui/api/sessions/{SID}").json()["summary"]["recordings"]
    assert rec["device"]
