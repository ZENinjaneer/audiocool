"""Stage-1 review (sign-in, spaces): attacks on the separation of people's spaces.

The tests of a finding (R3, R6, R7) are written as the behaviour the finding asks for: they failed
on the tree as reviewed, and pass now that it is fixed. The others are attacks that are refused as
they should be. The people are test_spaces.py's invented ones."""

from __future__ import annotations

import json

from audiocool_desktop import jobs as jobs_module
from audiocool_desktop.spaces import copy_in, space_key
from conftest import aac_bytes, phone_session
from test_auth import ISSUER, token
from test_spaces import ADA, BOB, BOSS, NOBODYS, SID, found, same, server  # noqa: F401 (server is a fixture)

def test_the_servers_own_pairing_code_and_agent_token_let_nobody_in(server, env):
    # The single-user app's code and token are still in the server's config.json: signed in,
    # neither opens anything, from any address.
    root_code, root_agent = env.app.config.token, env.app.config.make_agent_token()
    server.sync(ADA)
    assert server.phone(root_code, "GET", "/sessions").status_code == 401
    assert server.phone(root_code, "GET", f"/sessions/{SID}").status_code == 401
    assert server.rpc(root_agent, "tools/list").status_code == 401


def test_each_code_opens_its_own_route_and_no_other(server, env):
    server.sync(ADA)
    code = server.code(ADA)
    agent = server.ui(ADA, "POST", "/agents/token").json()["token"]
    # A pairing code on /mcp, an agent token on /api: nothing.
    assert server.rpc(code, "tools/list").status_code == 401
    assert server.phone(agent, "GET", "/sessions").status_code == 401
    # Either on the web UI's API, in Authorization or in the proxy's header: nothing.
    for presented in (code, agent):
        for headers in ({"Authorization": f"Bearer {presented}"}, {"X-Forwarded-Access-Token": presented}):
            r = server.client.get("/ui/api/sessions", headers=headers)
            assert r.status_code == 401, (headers, r.text)
    # A code beside a provider's token of somebody else's: refused, not either one taken.
    r = server.client.get("/api/v1/sessions", headers={"Authorization": f"Bearer {code}", "X-Forwarded-Access-Token": token(**BOB)})
    assert r.status_code == 401
    # Bob's provider token on /api, in the proxy's header only (a cookie's): refused.
    assert server.client.get("/api/v1/sessions", headers={"X-Forwarded-Access-Token": token(**BOB)}).status_code == 401


def test_an_admin_sees_nothing_of_anybody_elses(server, env):
    server.sync(ADA, notes=[{"id": "n1", "text": "Key point about mitochondria", "createdAt": 1, "recId": "r1", "offsetMs": 1}])
    env.wait_jobs()
    assert server.ui(BOSS, "GET", "/sessions").json()["sessions"] == []
    assert same(server.ui(BOSS, "GET", f"/sessions/{SID}"), server.ui(BOSS, "GET", f"/sessions/{NOBODYS}"))
    assert found(server.ui(BOSS, "GET", "/search?q=mitochondria").json()) == found(server.ui(BOSS, "GET", "/search?q=zzzz").json())
    assert server.ui(BOSS, "GET", "/jobs").json() == {"jobs": []}
    assert server.ui(BOSS, "GET", "/people").json()["people"] == []
    agent = server.ui(BOSS, "POST", "/agents/token").json()["token"]
    assert server.tool(agent, "list_meetings")["structuredContent"]["meetings"] == []
    # What the admin's list says of a space: whose it is, and until when its code and token work
    # (the kind cluster run's finding 9), nothing of what is in it.
    accounts = server.ui(BOSS, "GET", "/admin/accounts").json()["accounts"]
    assert {k for a in accounts for k in a} <= {"key", "username", "name", "createdAt", "seenAt", "agents", "browserAt", "refusedAt", "lapsesAt", "lapsed"}
    assert "mitochondria" not in json.dumps(accounts).lower()


def test_admin_routes_refuse_people_and_codes(server, env):
    server.sync(ADA)
    key = space_key(ISSUER, ADA["sub"])
    bob_code = server.code(BOB)
    for method, path in (("GET", "/admin/accounts"), ("POST", f"/admin/accounts/{key}/pairing"), ("DELETE", f"/admin/accounts/{key}/agents")):
        assert server.ui(BOB, method, path).status_code == 403, path
        r = server.client.request(method, f"/ui/api{path}", headers={"Authorization": f"Bearer {bob_code}", "X-AudioCool": "1"})
        assert r.status_code == 401, path
    # Ada's code still works: Bob's tries changed nothing.
    assert server.phone(ADA, "GET", f"/sessions/{SID}").status_code == 200


def test_the_same_id_in_two_spaces_with_jobs_of_both(server, env):
    server.sync(ADA, title="Ada's")
    server.sync(BOB, title="Bob's")
    env.wait_jobs()
    env.app.jobs.stop()
    try:
        (ada_job,) = server.ui(ADA, "POST", f"/sessions/{SID}/transcribe").json()["jobs"]
        (bob_job,) = server.ui(BOB, "POST", f"/sessions/{SID}/transcribe").json()["jobs"]
        assert ada_job["id"] != bob_job["id"]  # the same session id and model is two jobs, one each
        mine = server.ui(BOB, "GET", f"/sessions/{SID}").json()
        assert mine["session"]["title"] == "Bob's"
        assert {j["id"] for j in mine["jobs"]} >= {bob_job["id"]} and ada_job["id"] not in json.dumps(mine)
        assert [j["id"] for j in server.phone(BOB, "GET", f"/sessions/{SID}").json()["jobs"] if j.get("status") == "queued"] in ([bob_job["id"]], [])
        assert ada_job["id"] not in json.dumps(server.phone(BOB, "GET", f"/sessions/{SID}").json())
        # Bob deletes his: Ada's job and session stay.
        assert server.ui(BOB, "DELETE", f"/sessions/{SID}").status_code == 200
        assert ada_job["id"] in {j["id"] for j in server.ui(ADA, "GET", "/jobs").json()["jobs"]}
        assert server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]["title"] == "Ada's"
    finally:
        env.app.jobs.start()


def test_the_summary_models_figures_say_nothing_of_another_persons_summaries(server, env):
    # R6. The summary model is one for everybody, and its status (Settings, the phone's ping)
    # says whether it is running now and how long its last answer took: Ada's recap or phone
    # summary, seen from Bob's page. Here the figure her reply would leave is set by hand.
    before = server.ui(BOB, "GET", "/summaries").json()
    env.app.summaries.last_seconds = 12.5  # what Summaries.reply leaves after Ada's phone asked it something
    after = server.ui(BOB, "GET", "/summaries").json()
    assert after == before, (before, after)


def test_another_persons_work_doesnt_take_away_my_finished_jobs(server, env, monkeypatch):
    # R7. The queue keeps the last KEEP_FINISHED finished jobs of everybody together: Bob's work
    # pushes Ada's records out (her session's last error, what the phone is told of its jobs).
    monkeypatch.setattr(jobs_module, "KEEP_FINISHED", 3)
    server.sync(ADA)
    env.wait_jobs()
    ada_before = [j["id"] for j in server.ui(ADA, "GET", "/jobs").json()["jobs"]]
    assert ada_before
    for n in range(4):
        sid = f"b0b0b0b0b0b{n}"
        server.sync(BOB, sid=sid, title=f"Bob {n}")
        env.wait_jobs()
    assert [j["id"] for j in server.ui(ADA, "GET", "/jobs").json()["jobs"]] == ada_before


def test_another_persons_open_stream_doesnt_hold_up_my_jobs(server, env):
    # R3. The queue holds every job while any stream is open (JobQueue's hold is
    # StreamManager.busy, everybody's): Ada's hour-long meeting, or a stream she keeps alive with
    # empty PATCHes, stops Bob's transcriptions for as long, and Bob can tell that somebody is
    # recording from his queued job not starting.
    made = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's call"})
    assert made.status_code == 201
    try:
        data = aac_bytes(env.tmp, 1.0)
        session = phone_session(SID, title="Bob's")
        assert server.phone(BOB, "PUT", f"/sessions/{SID}", json={"session": session, "files": {"recording-1.m4a": len(data)}}).status_code == 200
        assert server.phone(BOB, "PUT", f"/sessions/{SID}/files/recording-1.m4a", content=data).status_code == 204
        (job,) = server.phone(BOB, "POST", f"/sessions/{SID}/transcribe").json()["jobs"]
        import time
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            mine = {j["id"]: j for j in server.ui(BOB, "GET", "/jobs").json()["jobs"]}
            if mine[job["id"]]["status"] not in ("queued", "running"):
                break
            time.sleep(0.2)
        assert mine[job["id"]]["status"] == "done", mine[job["id"]]["status"]
    finally:
        server.ui(ADA, "POST", f"/streams/{made.json()['id']}/end")


def test_copy_in_takes_a_library_whose_folder_is_the_servers_own(tmp_path):
    # Moving in place: the single-user library and settings folder are also the signed-in
    # server's. The spaces folder inside it is passed over, and nothing of the source changes.
    from audiocool_desktop.config import Config

    home, library = tmp_path / "home", tmp_path / "lib"
    Config(home, library=library)
    folder = library / "2026-01-01_10-00_a1b2c3d4e5f6"
    folder.mkdir(parents=True)
    (folder / "session.json").write_text(json.dumps(phone_session(SID, title="Mine")))
    first = copy_in(ISSUER, ADA["sub"], home, library, home, library)
    again = copy_in(ISSUER, ADA["sub"], home, library, home, library)
    assert first["sessions"] == 1 and again["sessions"] == 0
    assert (folder / "session.json").is_file()
    assert not any(p.name.startswith(".") for p in (library / "spaces" / first["key"]).iterdir())
