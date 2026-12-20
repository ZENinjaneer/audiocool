"""People's own spaces on a server people sign in to (spaces.py): each person's meetings, voice
library, settings, pairing code and agent token are theirs, and another person reaches none of
them by any route, nor learns that they are there. The provider's keys and tokens are
test_auth.py's stand-ins; the people are invented."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from audiocool_desktop import audio, auth
from audiocool_desktop import spaces as spaces_module
from audiocool_desktop.config import PersonConfig
from audiocool_desktop.jobs import JobQueue
from audiocool_desktop.library import SIDECAR
from audiocool_desktop.server import create_app, fixed_address, trusted_networks
from audiocool_desktop.spaces import SPACES, Spaces, copy_in, space_key
from conftest import T0, Env, aac_bytes, pcm, phone_session, tone
from test_auth import ADMINS, ISSUER, KEY, USERS, Provider, jwk, settings, token

ADA = {"sub": "0f8fad5b-d9cb-469f-a165-70867728950e", "preferred_username": "ada", "name": "Ada Example"}
BOB = {"sub": "7c9e6679-7425-40de-944b-e07fc1f90ae7", "preferred_username": "bob", "name": "Bob Example", "email": "bob@example.com"}
BOSS = {"sub": "16fd2706-8baf-433b-82eb-8c7fada847da", "preferred_username": "boss", "name": "Boss Example", "groups": [ADMINS]}
SID, NOBODYS = "a1b2c3d4e5f6", "ffffffffffff"
LOW, HIGH = 300.0, 600.0  # the pitch of one voice and of another (the stand-in voiceprints hear pitch)


class Server:
    """The app with sign-in on, reached from another machine through the proxy, and what each
    person does with it: the web UI with their provider token, the phone with their pairing
    code, an agent with their agent token."""

    def __init__(self, env: Env, **hosting):
        self.env = env
        self.provider = Provider()
        self.verifier = auth.Verifier(settings(), fetch=self.provider.fetch, clock=self.provider.clock)
        self.api = create_app(env.app, verifier=self.verifier, **hosting)
        self.client = TestClient(self.api, client=("10.1.2.3", 40000), base_url="http://audiocool.example.com")
        self.spaces = Spaces.of_app(env.app)

    def close(self):
        self.client.close()

    def ui(self, who: dict, method: str, path: str, **kw):
        headers = {"X-Forwarded-Access-Token": token(**who), **kw.pop("headers", {})}
        if method != "GET":
            headers["X-AudioCool"] = "1"
        return self.client.request(method, f"/ui/api{path}", headers=headers, **kw)

    def space(self, who: dict):
        return self.spaces.get(space_key(ISSUER, who["sub"]))

    def code(self, who: dict) -> str:
        return self.ui(who, "GET", "/pair").json()["token"]

    def phone(self, who: dict | str, method: str, path: str, **kw):
        code = who if isinstance(who, str) else self.code(who)
        return self.client.request(method, f"/api/v1{path}", headers={"Authorization": f"Bearer {code}", **kw.pop("headers", {})}, **kw)

    def sync(self, who: dict, sid: str = SID, title: str = "Mitochondria standup", seconds: float = 2.0, **more) -> dict:
        """What the phone does: sends a session, then its audio, and asks for it to be transcribed."""
        data = aac_bytes(self.env.tmp, seconds)
        session = phone_session(sid, title=title, **more)
        r = self.phone(who, "PUT", f"/sessions/{sid}", json={"session": session, "files": {"recording-1.m4a": len(data)}})
        assert r.status_code == 200 and r.json() == {"needed": ["recording-1.m4a"]}, r.text
        assert self.phone(who, "PUT", f"/sessions/{sid}/files/recording-1.m4a", content=data).status_code == 204
        assert self.phone(who, "POST", f"/sessions/{sid}/transcribe").status_code == 202
        return session

    def rpc(self, tok: str, method: str, params: dict | None = None):
        body = {"jsonrpc": "2.0", "id": 1, "method": method, **({"params": params} if params is not None else {})}
        return self.client.post("/mcp", headers={"Authorization": f"Bearer {tok}"}, json=body)

    def tool(self, tok: str, which: str, **arguments) -> dict:
        r = self.rpc(tok, "tools/call", {"name": which, "arguments": arguments})
        assert r.status_code == 200, r.text
        return r.json()["result"]


@pytest.fixture
def server(env):
    s = Server(env)
    yield s
    s.close()


def same(a, b, sid: str = SID, other: str = NOBODYS) -> bool:
    """Whether two answers are the same but for the session id asked about."""
    return a.status_code == b.status_code and a.content.replace(sid.encode(), other.encode()) == b.content


def found(answer: dict) -> dict:
    """What a search found, without the words it was asked for."""
    return {k: v for k, v in answer.items() if k != "query"}


# ---------------------------------------------------------------------------------------------
# Spaces


def test_everybody_who_signs_in_has_a_space_of_their_own(server, env):
    for who in (ADA, BOB):
        assert server.ui(who, "GET", "/sessions").json()["sessions"] == []
    ada, bob = server.space(ADA), server.space(BOB)
    assert ada.key == space_key(ISSUER, ADA["sub"]) != bob.key and ada.key.startswith("u") and len(ada.key) == 33
    assert ada.home == env.home / SPACES / ada.key and ada.library == env.library / SPACES / ada.key
    assert json.loads((ada.home / "space.json").read_text())["username"] == "ada"
    # The key is the issuer's and the subject's together: the same subject of another issuer is somebody else.
    assert space_key(ISSUER + "/other", ADA["sub"]) != ada.key
    elsewhere = auth.Identity(subject=ADA["sub"], username="ada", name=None, email=None, groups=(), admin=False,
                              issuer=ISSUER + "/other")
    assert server.spaces.of(elsewhere).key == space_key(ISSUER + "/other", ADA["sub"]) != ada.key
    assert server.spaces.of(server.spaces.get(ada.key).identity("phone")) is ada
    # The server's own library and voice library are nobody's and stay empty.
    assert env.app.library.entries() == [] and env.app.people.all() == []
    info = server.ui(ADA, "GET", "/info").json()
    assert {k: info["signedIn"][k] for k in ("username", "name", "admin")} == {"username": "ada", "name": "Ada Example", "admin": False}


def test_a_meeting_is_its_makers_and_its_sidecar_says_so(server, env):
    server.sync(ADA)
    env.wait_jobs()
    (mine,) = server.ui(ADA, "GET", "/sessions").json()["sessions"]
    assert mine["id"] == SID and mine["title"] == "Mitochondria standup"
    assert server.ui(BOB, "GET", "/sessions").json()["sessions"] == []
    entry = server.space(ADA).app.library.get(SID)
    assert entry.folder.parent == server.space(ADA).library
    assert json.loads((entry.folder / SIDECAR).read_text())["owner"] == {"issuer": ISSUER, "subject": ADA["sub"]}
    # The phone's copy (session.json) says nothing of it.
    assert "owner" not in json.loads((entry.folder / "session.json").read_text())
    assert server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]["recordings"][0]["transcript"]


def test_the_single_user_apps_sidecars_say_nothing_of_an_owner(env):
    env.sync_with_audio()
    env.wait_jobs()
    assert "owner" not in json.loads((env.app.library.get(SID).folder / SIDECAR).read_text())


def test_another_persons_meeting_is_not_there_for_anybody_else_by_any_route(server, env):
    server.sync(ADA, notes=[{"id": "n1", "text": "Key point about mitochondria", "createdAt": T0 + 1500, "recId": "r1", "offsetMs": 1200}])
    env.wait_jobs()
    ada = server.ui(ADA, "GET", f"/sessions/{SID}").json()
    rid = ada["session"]["recordings"][0]["id"]
    before = json.dumps(ada["session"], sort_keys=True)
    files = {p.name: p.read_bytes() for p in server.space(ADA).app.library.get(SID).folder.iterdir() if p.is_file()}

    # Every route that takes a session, asked by Bob about Ada's and about one nobody has: the
    # same answer, so that he learns nothing, not even that hers is there.
    routes = [
        ("GET", "/sessions/{sid}", {}), ("PATCH", "/sessions/{sid}", {"json": {"title": "Mine now"}}),
        ("PATCH", "/sessions/{sid}/recordings/{rid}/transcript/0", {"json": {"text": "changed"}}),
        ("PUT", "/sessions/{sid}/recordings/{rid}/speakers", {"json": {"lines": [0], "s": [0], "e": [1000], "name": "Bob"}}),
        ("PUT", "/sessions/{sid}/voices/1000", {"json": {"name": "Bob"}}), ("DELETE", "/sessions/{sid}/voices/1000", {}),
        ("POST", "/sessions/{sid}/voices/1000/suggestion", {"json": {"name": "Bob", "accept": True}}),
        ("POST", "/sessions/{sid}/who", {}), ("POST", "/sessions/{sid}/speakers", {}),
        ("GET", "/sessions/{sid}/screen/{rid}/frame?t=0", {}), ("DELETE", "/sessions/{sid}/screen/{rid}", {}),
        ("POST", "/sessions/{sid}/slides", {}), ("GET", "/sessions/{sid}/slides/{rid}/slide-1.jpg", {}),
        ("POST", "/sessions/{sid}/recap", {}), ("PUT", "/sessions/{sid}/recap/actions/a1", {"json": {"done": True}}),
        ("POST", "/sessions/{sid}/transcribe", {}), ("GET", "/sessions/{sid}/photo/photo-n1.jpg", {}),
        ("GET", "/sessions/{sid}/audio/{rid}", {}), ("GET", "/sessions/{sid}/export.md", {}), ("GET", "/sessions/{sid}/export.txt", {}),
        ("GET", "/sessions/{sid}/export.srt", {}),
        ("POST", "/streams", {"json": {"sampleRate": 16000, "channels": 1, "sessionId": "{sid}"}}),
        ("DELETE", "/sessions/{sid}", {}),
    ]
    for method, path, kw in routes:
        def ask(sid, method=method, path=path, kw=kw):
            given = json.loads(json.dumps(kw).replace("{sid}", sid))
            return server.ui(BOB, method, path.format(sid=sid, rid=rid), **given)
        theirs, nobodys = ask(SID), ask(NOBODYS)
        assert theirs.status_code in (400, 404), (method, path, theirs.status_code)
        assert same(theirs, nobodys), (method, path, theirs.text, nobodys.text)
    # The phone's routes, with Bob's pairing code.
    bob = server.code(BOB)
    for method, path, kw in [("GET", "/sessions/{sid}", {}), ("PUT", "/sessions/{sid}/files/recording-1.m4a", {"content": b"x" * 10}),
                             ("POST", "/sessions/{sid}/transcribe", {}),
                             ("POST", "/streams", {"json": {"sampleRate": 16000, "channels": 1, "sessionId": "{sid}"}})]:
        def ask(sid, method=method, path=path, kw=kw):
            given = {k: (json.loads(json.dumps(v).replace("{sid}", sid)) if k == "json" else v) for k, v in kw.items()}
            return server.phone(bob, method, path.format(sid=sid), **given)
        theirs, nobodys = ask(SID), ask(NOBODYS)
        assert theirs.status_code in (400, 404) and same(theirs, nobodys), (method, path, theirs.text)
    # Lists and the search: nothing of hers.
    assert server.ui(BOB, "GET", "/sessions").json()["sessions"] == []
    assert server.phone(bob, "GET", "/sessions").json() == {"sessions": []}
    assert found(server.ui(BOB, "GET", "/search?q=mitochondria").json()) == found(server.ui(BOB, "GET", "/search?q=zzzz").json())
    assert found(server.ui(ADA, "GET", "/search?q=mitochondria").json()) != found(server.ui(ADA, "GET", "/search?q=zzzz").json())
    assert server.ui(BOB, "GET", "/jobs").json() == {"jobs": []}
    assert server.ui(BOB, "GET", "/info").json()["activeJobs"] == 0
    # And hers is as it was, every file of it.
    assert json.dumps(server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"], sort_keys=True) == before
    assert {p.name: p.read_bytes() for p in server.space(ADA).app.library.get(SID).folder.iterdir() if p.is_file()} == files


def test_agents_see_their_owners_meetings_only(server, env):
    server.sync(ADA)
    env.wait_jobs()
    ada, bob = (server.ui(who, "POST", "/agents/token").json()["token"] for who in (ADA, BOB))
    assert ada != bob
    listed = server.tool(ada, "list_meetings")["structuredContent"]
    assert [m["id"] for m in listed["meetings"]] == [SID]
    assert server.tool(bob, "list_meetings")["structuredContent"]["meetings"] == []
    for which, arguments in [("get_meeting", {"meeting": "{sid}"}), ("get_transcript", {"meeting": "{sid}"}),
                             ("rename_meeting", {"meeting": "{sid}", "title": "Mine"}), ("transcribe", {"meeting": "{sid}"}),
                             ("summarize", {"meeting": "{sid}"}), ("tell_voices_apart", {"meeting": "{sid}"}),
                             ("name_speaker", {"meeting": "{sid}", "speaker": 1, "name": "Bob"}),
                             ("mark_action_item", {"meeting": "{sid}", "item": "a1"})]:
        theirs, nobodys = (server.tool(bob, which, **json.loads(json.dumps(arguments).replace("{sid}", sid))) for sid in (SID, NOBODYS))
        assert theirs["isError"] is True
        assert json.dumps(theirs).replace(SID, NOBODYS) == json.dumps(nobodys), which
    assert found(server.tool(bob, "search", query="mitochondria")["structuredContent"]) == found(server.tool(bob, "search", query="zzzz")["structuredContent"])
    assert found(server.tool(ada, "search", query="mitochondria")["structuredContent"]) != found(server.tool(ada, "search", query="zzzz")["structuredContent"])
    assert server.tool(bob, "list_jobs")["structuredContent"]["jobs"] == []
    assert server.tool(bob, "list_people")["structuredContent"] == {"voiceLibrary": [], "namesInMeetings": []}
    assert server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]["title"] == "Mitochondria standup"


def test_a_phones_put_with_somebody_elses_id_makes_a_meeting_of_its_own(server, env):
    server.sync(ADA)
    env.wait_jobs()
    ada_before = server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]
    # Bob's phone sends a session with the id of Ada's: it is his, new, and asks for its audio as
    # any new session would (it doesn't learn that hers has some).
    theirs = phone_session(SID, title="Bob's takeover", notes=[])
    data = aac_bytes(env.tmp, 1.0)
    r = server.phone(BOB, "PUT", f"/sessions/{SID}", json={"session": theirs, "files": {"recording-1.m4a": len(data)}})
    assert r.status_code == 200 and r.json() == {"needed": ["recording-1.m4a"]}
    assert server.phone(BOB, "PUT", f"/sessions/{SID}/files/recording-1.m4a", content=data).status_code == 204
    env.wait_jobs()
    assert server.ui(BOB, "GET", f"/sessions/{SID}").json()["session"]["title"] == "Bob's takeover"
    ada_after = server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"]
    assert ada_after == ada_before
    ada_folder, bob_folder = server.space(ADA).app.library.get(SID).folder, server.space(BOB).app.library.get(SID).folder
    assert ada_folder != bob_folder and ada_folder.parent != bob_folder.parent
    assert (ada_folder / "recording-1.m4a").stat().st_size != (bob_folder / "recording-1.m4a").stat().st_size
    # Each one's jobs went to their own: Bob deleting his leaves hers.
    assert server.ui(BOB, "DELETE", f"/sessions/{SID}").status_code == 200
    assert server.ui(ADA, "GET", f"/sessions/{SID}").json()["session"] == ada_before


def test_the_same_file_imported_by_two_people_is_a_meeting_for_each(server, env):
    data = aac_bytes(env.tmp, 2.0)
    first = server.ui(ADA, "POST", "/import/media?name=talk.m4a", content=data)
    again = server.ui(ADA, "POST", "/import/media?name=talk.m4a", content=data)
    assert first.status_code == 201 and again.status_code == 200 and again.json()["id"] == first.json()["id"]
    # Bob's import of the same file is his own: new, and not told of hers.
    bobs = server.ui(BOB, "POST", "/import/media?name=talk.m4a", content=data)
    assert bobs.status_code == 201 and bobs.json()["created"] is True
    env.wait_jobs()
    assert [s["id"] for s in server.ui(BOB, "GET", "/sessions").json()["sessions"]] == [bobs.json()["id"]]


def test_nobody_imports_from_the_servers_disk(server, env):
    server.sync(ADA)
    folder = server.space(ADA).app.library.get(SID).folder
    for who in (BOB, BOSS):
        for path in (folder, folder.parent, folder / "recording-1.m4a"):
            r = server.ui(who, "POST", "/import/path", json={"path": str(path)})
            assert r.status_code == 403
    assert server.ui(BOB, "GET", "/sessions").json()["sessions"] == []
    assert server.ui(BOSS, "GET", "/sessions").json()["sessions"] == []


def test_a_spaces_own_routes_are_signed_in_too(server):
    # They are only reached through the signed-in server's guard, which always says who it is;
    # reached any other way, nobody is taken for the space's owner or for a single-user app's.
    server.ui(ADA, "GET", "/sessions")
    inner = TestClient(create_app(server.space(ADA).app, space=server.space(ADA)))
    for path in ("/ui/api/info", "/ui/api/settings", "/ui/api/pair"):
        r = inner.get(path)
        assert r.status_code == 401 and r.json() == {"error": "sign in first"}, (path, r.text)


# ---------------------------------------------------------------------------------------------
# Jobs and streams


def test_nobody_sees_or_cancels_another_persons_jobs(server, env):
    server.sync(ADA)
    env.wait_jobs()
    env.app.jobs.stop()  # so that what is queued stays queued
    try:
        (job,) = server.ui(ADA, "POST", f"/sessions/{SID}/transcribe").json()["jobs"]
        assert server.ui(BOB, "GET", "/jobs").json() == {"jobs": []}
        theirs, nobodys = server.ui(BOB, "DELETE", f"/jobs/{job['id']}"), server.ui(BOB, "DELETE", "/jobs/000000000000")
        assert theirs.status_code == 404 and theirs.content.replace(job["id"].encode(), b"000000000000") == nobodys.content
        assert [j["id"] for j in server.ui(ADA, "GET", "/jobs").json()["jobs"] if j["status"] == "queued"] == [job["id"]]
        assert server.ui(ADA, "GET", "/info").json()["activeJobs"] == 1 and server.ui(BOB, "GET", "/info").json()["activeJobs"] == 0
        assert server.ui(ADA, "DELETE", f"/jobs/{job['id']}").status_code == 200
    finally:
        env.app.jobs.start()


def test_a_stream_is_its_makers(server, env):
    made = server.ui(ADA, "POST", "/streams", json={"sampleRate": 16000, "channels": 1, "title": "Ada's call"})
    assert made.status_code == 201
    stream, sid = made.json()["id"], made.json()["sessionId"]
    bob = server.code(BOB)
    asks = [("GET", "/streams/{id}", {}), ("PATCH", "/streams/{id}?offset=0", {"content": pcm(0.25, sr=16000)[: 8000]}),
            ("POST", "/streams/{id}/frames?at=0", {"content": b"x"}), ("POST", "/streams/{id}/finalize", {}),
            ("POST", "/streams/{id}/notes", {"json": {"text": "mine"}}), ("POST", "/streams/{id}/end", {})]
    for method, path, kw in asks:
        for theirs, nobodys in [(server.ui(BOB, method, path.format(id=stream), **kw), server.ui(BOB, method, path.format(id="0" * 16), **kw)),
                                (server.phone(bob, method, path.format(id=stream), **kw), server.phone(bob, method, path.format(id="0" * 16), **kw))]:
            assert theirs.status_code == 404 and theirs.content == nobodys.content, (method, path, theirs.text)
    r = server.ui(BOB, "POST", f"/streams/{stream}/capture", json={"recordingMs": 1000, "capturedMs": 1000, "missingMs": 0})
    assert r.status_code in (400, 404)
    assert server.ui(BOB, "GET", "/streams").json() == {"streams": []} and server.ui(BOB, "GET", "/info").json()["streams"] == 0
    assert [s["id"] for s in server.ui(ADA, "GET", "/streams").json()["streams"]] == [stream]
    # Hers goes on and ends as hers, in her library.
    assert server.ui(ADA, "PATCH", f"/streams/{stream}?offset=0", content=pcm(1.0, sr=16000)).status_code == 200
    ended = server.ui(ADA, "POST", f"/streams/{stream}/end")
    assert ended.status_code == 200 and ended.json()["sessionId"] == sid
    assert server.ui(BOB, "POST", f"/streams/{stream}/end").status_code == 404  # an end asked again is hers alone too
    assert server.ui(ADA, "POST", f"/streams/{stream}/end").json()["sessionId"] == sid
    env.wait_jobs()
    assert [s["id"] for s in server.ui(ADA, "GET", "/sessions").json()["sessions"]] == [sid]
    assert server.ui(BOB, "GET", "/sessions").json()["sessions"] == []


def test_each_person_streams_so_many_at_once_and_learns_nothing_of_the_others(server, env):
    start = lambda who: server.ui(who, "POST", "/streams", json={"sampleRate": 16000, "channels": 1})  # noqa: E731
    assert server.phone(ADA, "GET", "/ping").json()["streams"]["max"] == 2
    assert start(ADA).status_code == 201 and start(ADA).status_code == 201
    third = start(ADA)
    assert third.status_code == 400 and third.json() == {"error": "2 of your recordings are streaming already; end one of them first"}
    env.app.streams.max_streams = 3  # the server's limit, which Bob's second reaches
    assert start(BOB).status_code == 201
    full = start(BOB)
    assert full.status_code == 400 and full.json() == {"error": "this server can't take another recording just now; try again shortly"}
    # On the single-user app, the server's limit and its words as before.
    assert env.client.get("/api/v1/ping", headers=env.auth).json()["streams"]["max"] == 4


def test_the_queue_keeps_each_owners_jobs_apart(tmp_path):
    ran = []
    queue = JobQueue(tmp_path / "jobs.db", runner=lambda job, progress, cancelled: ran.append((job.get("owner"), job["sessionId"])))
    try:
        a = queue.submit(SID, "r1", "m", owner="ua")
        b = queue.submit(SID, "r1", "m", owner="ub")
        assert a["id"] != b["id"] and (a["owner"], b["owner"]) == ("ua", "ub")  # the same session id, two people's
        assert queue.submit(SID, "r1", "m", owner="ua")["id"] == a["id"]  # the identical one is only one's own
        mine, theirs = queue.scoped("ua"), queue.scoped("ub")
        assert [j["id"] for j in mine.for_session(SID)] == [a["id"]] and [j["id"] for j in mine.all()] == [a["id"]]
        assert mine.get(b["id"]) is None and not mine.cancel(b["id"]) and mine.active_count() == 1
        mine.forget_session(SID)
        assert mine.for_session(SID) == [] and [j["id"] for j in theirs.for_session(SID)] == [b["id"]]
        assert theirs.active_for(SID) and not mine.active_for(SID)
        queue.start()
        assert queue.wait_idle(10)
        assert ran == [("ub", SID)]
    finally:
        queue.close()


def test_a_queue_from_before_owners_is_the_single_user_apps(tmp_path):
    db = sqlite3.connect(tmp_path / "jobs.db")
    db.execute("CREATE TABLE jobs (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, session_id TEXT NOT NULL, "
               "recording_id TEXT NOT NULL, model TEXT NOT NULL, status TEXT NOT NULL, progress REAL NOT NULL DEFAULT 0, error TEXT, "
               "device TEXT, info TEXT, created_at INTEGER NOT NULL, started_at INTEGER, finished_at INTEGER)")
    db.execute("INSERT INTO jobs (id, session_id, recording_id, model, status, created_at) VALUES ('j1', ?, 'r1', 'm', 'done', 1)", (SID,))
    db.commit()
    db.close()
    queue = JobQueue(tmp_path / "jobs.db", runner=lambda *a: None)
    try:
        (job,) = queue.all()
        assert job["id"] == "j1" and "owner" not in job  # as the single-user app always showed it
        assert queue.scoped("ua").all() == []
    finally:
        queue.close()


# ---------------------------------------------------------------------------------------------
# Voice libraries


def recording(server: Server, who: dict, sid: str, parts: list[tuple[float, float]], title: str = "Standup") -> dict:
    """As test_people.py's: a session of tones one after another, ``(seconds, pitch)``, with a
    line and a voice for each, sent by the person's phone and given its speakers in their space."""
    env = server.env
    sound = np.concatenate([tone(seconds, pitch) for seconds, pitch in parts])
    path = env.tmp / f"{sid}-{who['preferred_username']}.m4a"
    audio.encode_aac(sound, path)
    data = path.read_bytes()
    total = int(sum(seconds for seconds, _ in parts) * 1000)
    session = phone_session(sid, title=title, recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": T0, "durationMs": total}], notes=[])
    assert server.phone(who, "PUT", f"/sessions/{sid}", json={"session": session, "files": {"recording-1.m4a": len(data)}}).status_code == 200
    assert server.phone(who, "PUT", f"/sessions/{sid}/files/recording-1.m4a", content=data).status_code == 204
    env.wait_jobs()
    lines, voices, at, known = [], [], 0, {}
    for seconds, pitch in parts:
        lines.append({"s": at, "e": at + int(seconds * 1000), "t": f"{int(pitch)} hertz"})
        voices.append(known.setdefault(pitch, len(known)))
        at += int(seconds * 1000)
    space = server.space(who).app
    space.library.set_transcript(sid, "r1", lines, model="talkers", model_name="Talkers", line_voices=voices)
    space.name_voices(sid, "r1")
    env.wait_jobs()
    return {pitch: 1000 + number for pitch, number in known.items()}


def test_voices_are_matched_against_their_owners_voice_library_only(server, env):
    first = recording(server, ADA, "a1a1a1a1a1a1", [(45, LOW), (5, HIGH)])
    r = server.ui(ADA, "PUT", f"/sessions/a1a1a1a1a1a1/voices/{first[LOW]}", json={"name": "Grace Hopper", "remember": True})
    assert r.status_code == 200
    (grace,) = server.ui(ADA, "GET", "/people").json()["people"]
    assert (server.space(ADA).home / "people.json").is_file() and not (env.home / "people.json").exists()
    # Bob records the same voice: his voice library is empty, so nothing is matched, nor is the
    # name Ada gave offered to him.
    second = recording(server, BOB, "b2b2b2b2b2b2", [(40, LOW), (5, HIGH)])
    bobs = server.ui(BOB, "GET", "/sessions/b2b2b2b2b2b2").json()
    assert [j["kind"] for j in bobs["jobs"] if j["kind"] == "voices"] == []
    assert bobs["who"]["voices"][str(second[LOW])]["name"] is None
    assert "Grace Hopper" not in bobs["who"]["people"] and bobs["who"]["library"] == []
    assert server.ui(BOB, "GET", "/people").json()["people"] == []
    for method, path, kw in [("GET", "/people/{p}/picture", {}), ("DELETE", "/people/{p}", {}), ("PATCH", "/people/{p}", {"json": {"name": "Bob"}}),
                             ("DELETE", "/people/{p}/picture", {}), ("DELETE", "/people/{p}/prints/x", {})]:
        theirs = server.ui(BOB, method, path.format(p=grace["id"]), **kw)
        nobodys = server.ui(BOB, method, path.format(p="p000000000000"), **kw)
        assert theirs.status_code == 404 and same(theirs, nobodys, grace["id"], "p000000000000"), (method, path, theirs.text)
    assert [p["id"] for p in server.ui(ADA, "GET", "/people").json()["people"]] == [grace["id"]]
    # Even when he asks for his voices to be matched again.
    jobs = server.ui(BOB, "POST", "/sessions/b2b2b2b2b2b2/who").json()["jobs"]
    env.wait_jobs()
    assert all(j["kind"] != "voices" for j in jobs)
    assert server.ui(BOB, "GET", "/sessions/b2b2b2b2b2b2").json()["who"]["voices"][str(second[LOW])]["name"] is None
    # Ada's next meeting with that voice is matched against hers, in her space.
    third = recording(server, ADA, "c3c3c3c3c3c3", [(40, LOW), (5, HIGH)], title="Retro")
    known = server.ui(ADA, "GET", "/sessions/c3c3c3c3c3c3").json()["who"]["voices"][str(third[LOW])]
    assert (known["name"], known["source"], known["person"]) == ("Grace Hopper", "voiceprint", grace["id"])
    # Nothing of Bob's went into her voice library.
    (still,) = server.ui(ADA, "GET", "/people").json()["people"]
    assert {p["session"] for p in still["prints"] + still.get("samples", [])} == {"a1a1a1a1a1a1"}


def test_remembering_a_voice_in_somebody_elses_meeting_is_refused_as_for_none(server, env):
    first = recording(server, ADA, "a1a1a1a1a1a1", [(45, LOW), (5, HIGH)])
    theirs = server.ui(BOB, "PUT", f"/sessions/a1a1a1a1a1a1/voices/{first[LOW]}", json={"name": "Bob", "remember": True})
    nobodys = server.ui(BOB, "PUT", f"/sessions/{NOBODYS}/voices/{first[LOW]}", json={"name": "Bob", "remember": True})
    assert theirs.status_code == 404 and same(theirs, nobodys, "a1a1a1a1a1a1")
    assert server.ui(BOB, "GET", "/people").json()["people"] == [] and server.ui(ADA, "GET", "/people").json()["people"] == []


# ---------------------------------------------------------------------------------------------
# Pairing codes, agent tokens, settings


def test_pairing_codes_are_each_persons_own_and_can_be_changed_by_them_or_an_admin(server, env):
    ada, bob = server.code(ADA), server.code(BOB)
    assert ada != bob and len(ada) == 16 and ada != env.config.token
    server.sync(ADA)
    assert [s["id"] for s in server.phone(ada, "GET", "/sessions").json()["sessions"]] == [SID]
    assert server.phone(bob, "GET", "/sessions").json() == {"sessions": []}
    # Typed by hand: case and separators don't matter, as on the single-user app.
    assert server.phone(f"{ada[:8].lower()}-{ada[8:]}", "GET", "/sessions").status_code == 200
    for wrong in ("", "nope", ada[:-1], env.config.token, ada + "X"):
        assert server.phone(wrong, "GET", "/ping").status_code == 401, wrong
    # A pairing code is for the phone's routes only, and only as the phone sends it.
    assert server.rpc(ada, "ping").status_code == 401
    assert server.client.get("/ui/api/sessions", headers={"Authorization": f"Bearer {ada}"}).status_code == 401
    r = server.client.get("/api/v1/sessions", headers={"Authorization": f"Bearer {ada}", "X-Forwarded-Access-Token": token(**BOB)})
    assert r.status_code == 401
    # Ada changes hers: the old one lets nobody in.
    new = server.ui(ADA, "POST", "/pair/reset").json()["token"]
    assert new != ada and server.phone(ada, "GET", "/ping").status_code == 401 and server.phone(new, "GET", "/ping").status_code == 200
    # An admin changes Bob's, seeing neither code; nobody else may.
    accounts = server.ui(BOSS, "GET", "/admin/accounts").json()["accounts"]
    assert {a["username"] for a in accounts} == {"ada", "bob", "boss"}
    assert bob not in json.dumps(accounts) and new not in json.dumps(accounts)
    key = server.space(BOB).key
    assert server.ui(ADA, "POST", f"/admin/accounts/{key}/pairing").status_code == 403
    assert server.ui(ADA, "GET", "/admin/accounts").status_code == 403
    assert server.phone(bob, "GET", "/ping").status_code == 200
    r = server.ui(BOSS, "POST", f"/admin/accounts/{key}/pairing")
    assert r.status_code == 200 and bob not in r.text
    assert server.phone(bob, "GET", "/ping").status_code == 401 and server.code(BOB) != bob
    assert server.ui(BOSS, "POST", "/admin/accounts/u0000/pairing").status_code == 404


def test_the_pair_page_gives_the_address_the_page_was_opened_by(server):
    info = server.ui(ADA, "GET", "/pair", headers={"X-Forwarded-Proto": "https"}).json()
    assert info["urls"] == ["https://audiocool.example.com"]
    assert f"token={info['token']}" in info["codes"][0]["content"] and "audiocool.example.com" in info["codes"][0]["content"]


def test_the_pair_page_gives_the_servers_fixed_address_where_it_has_one(env):
    server = Server(env, public_address="https://audiocool.example.org/")
    try:
        r = server.ui(ADA, "GET", "/pair", headers={"X-Forwarded-Host": "evil.example.net", "X-Forwarded-Proto": "http"})
        assert r.json()["urls"] == ["https://audiocool.example.org"]
    finally:
        server.close()
    assert fixed_address("https://audiocool.example.org:8443") == "https://audiocool.example.org:8443"
    assert fixed_address("") is None and fixed_address(None) is None
    for wrong in ("audiocool.example.org", "ftp://audiocool.example.org", "https://audiocool.example.org/ui", "https://a@audiocool.example.org"):
        with pytest.raises(ValueError):
            fixed_address(wrong)


def wrong_codes(server: Server, sender: str, times: int) -> float:
    """Sends wrong pairing codes as if from ``sender`` (through the proxy at the test client's
    address), and says how long the last one took."""
    took = 0.0
    for _ in range(times):
        began = time.monotonic()
        r = server.phone("WRONGWRONGWRONGW", "GET", "/ping", headers={"X-Forwarded-For": f"{sender}, 10.9.9.9"})
        assert r.status_code == 401
        took = time.monotonic() - began
    return took


def test_wrong_codes_are_throttled_by_where_they_really_come_from(env):
    # The test client is at 10.1.2.3, and an ingress at 10.9.9.9 is in front of the proxy: both trusted.
    server = Server(env, trusted_proxies="10.1.2.3, 10.9.0.0/16")
    try:
        assert wrong_codes(server, "203.0.113.7", 11) >= 0.9  # the 11th in a minute waits
        assert wrong_codes(server, "203.0.113.8", 1) < 0.5   # somebody else doesn't
        assert wrong_codes(server, "203.0.113.7", 1) >= 0.9
    finally:
        server.close()


def test_a_forwarded_address_is_believed_only_from_a_trusted_proxy(env):
    server = Server(env)  # nobody trusted: every request is the test client's, whatever it says
    try:
        wrong_codes(server, "203.0.113.7", 11)
        assert wrong_codes(server, "203.0.113.8", 1) >= 0.9
    finally:
        server.close()
    assert [str(n) for n in trusted_networks("127.0.0.1, 10.0.0.0/8 ::1")] == ["127.0.0.1/32", "10.0.0.0/8", "::1/128"]
    assert trusted_networks("") == ()
    with pytest.raises(ValueError):
        trusted_networks("10.0.0.0/8, proxy.example.com")


def test_a_bad_proxy_setting_stops_the_server(tmp_path, monkeypatch, capsys):
    from audiocool_desktop.__main__ import main

    keys = tmp_path / "jwks.json"
    keys.write_text(json.dumps({"keys": [jwk(KEY, "k1")]}))
    for name, value in {"AUDIOCOOL_OIDC_ISSUER": ISSUER, "AUDIOCOOL_OIDC_AUDIENCE": "audiocool", "AUDIOCOOL_OIDC_USERS_GROUP": USERS,
                        "AUDIOCOOL_OIDC_JWKS_FILE": str(keys)}.items():
        monkeypatch.setenv(name, value)
    for name, value in (("AUDIOCOOL_TRUSTED_PROXIES", "proxy.example.com"), ("AUDIOCOOL_PUBLIC_URL", "audiocool.example.com"),
                        ("AUDIOCOOL_SIGNOUT_URL", "javascript:alert(1)"), ("AUDIOCOOL_SIGNOUT_URL", "//elsewhere.example.com/"),
                        ("AUDIOCOOL_TOKENS_LAPSE_DAYS", "-1"), ("AUDIOCOOL_TOKENS_LAPSE_DAYS", "a month")):
        with monkeypatch.context() as m:
            m.setenv(name, value)
            assert main(["--home", str(tmp_path / "home"), "--port", "1"]) == 2
        err = capsys.readouterr().err
        assert f"{name}: " in err and "Port 1" not in err


def test_agent_tokens_are_each_persons_own_and_can_be_taken_back_by_them_or_an_admin(server):
    call = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    ada = server.ui(ADA, "POST", "/agents/token").json()["token"]
    assert server.ui(BOB, "GET", "/agents").json()["token"] is None
    assert server.rpc(ada, "ping").json() == {"jsonrpc": "2.0", "id": 1, "result": {}}
    assert server.phone(ada, "GET", "/ping").status_code == 401  # not a pairing code
    bob = server.ui(BOB, "POST", "/agents/token").json()["token"]
    accounts = {a["username"]: a for a in server.ui(BOSS, "GET", "/admin/accounts").json()["accounts"]}
    assert accounts["ada"]["agents"] is True and ada not in json.dumps(accounts)
    assert server.ui(BOB, "DELETE", f"/admin/accounts/{server.space(ADA).key}/agents").status_code == 403
    assert server.ui(BOSS, "DELETE", f"/admin/accounts/{server.space(ADA).key}/agents").status_code == 200
    assert server.rpc(ada, "ping").status_code == 401 and server.rpc(bob, "ping").status_code == 200
    assert server.ui(ADA, "GET", "/agents").json()["token"] is None
    assert server.ui(BOB, "DELETE", "/agents/token").json()["token"] is None
    assert server.rpc(bob, "ping").status_code == 401
    assert server.client.post("/mcp", headers={"Authorization": "Bearer "}, json=call).status_code == 401


def test_an_admins_own_pairing_code_and_agent_token_carry_no_admin_rights(server):
    # An admin is one only signed in through the browser: what a phone or an agent of theirs
    # does with their code or token, it does as a user, and the admin's routes don't take either.
    code, agent = server.code(BOSS), server.ui(BOSS, "POST", "/agents/token").json()["token"]
    space, adas = server.space(BOSS), server.code(ADA)
    assert not space.identity("phone").admin and not space.identity("agent").admin
    for tok in (code, agent):
        headers = {"Authorization": f"Bearer {tok}", "X-AudioCool": "1"}
        assert server.client.get("/ui/api/admin/accounts", headers=headers).status_code == 401
        assert server.client.post(f"/ui/api/admin/accounts/{server.space(ADA).key}/pairing", headers=headers).status_code == 401
        assert server.client.put("/ui/api/settings", headers=headers, json={"name": "Not the server's"}).status_code == 401
    assert server.ui(BOSS, "GET", "/admin/accounts").status_code == 200 and server.code(ADA) == adas


def test_settings_that_are_a_persons_are_their_own_and_the_servers_are_an_admins(server, env):
    r = server.ui(ADA, "PUT", "/settings", json={"yourName": "Ada Example", "defaultModel": "fake-fast", "voiceLibrary": False})
    assert r.status_code == 200 and r.json()["yourName"] == "Ada Example" and r.json()["defaultModel"] == "fake-fast"
    bob = server.ui(BOB, "GET", "/settings").json()
    assert (bob["yourName"], bob["defaultModel"], bob["voiceLibrary"]) == (None, "fake-best", True)
    assert env.config.your_name is None and env.config.default_model is None
    # Each one's default model is the one their phone is told of, and their jobs use.
    assert [m["id"] for m in server.phone(ADA, "GET", "/ping").json()["models"] if m["default"]] == ["fake-fast"]
    assert [m["id"] for m in server.phone(BOB, "GET", "/ping").json()["models"] if m["default"]] == ["fake-best"]
    server.sync(ADA)
    server.sync(BOB, sid="b0b0b0b0b0b0")
    env.wait_jobs()
    assert [j["model"] for j in server.ui(ADA, "GET", "/jobs").json()["jobs"] if j["kind"] == "transcribe"] == ["fake-fast"]
    assert [j["model"] for j in server.ui(BOB, "GET", "/jobs").json()["jobs"] if j["kind"] == "transcribe"] == ["fake-best"]
    # The server's name and its model for live text are an admin's to change; the library folder nobody's.
    for change in ({"name": "Mine"}, {"liveModel": "fake-fast"}):
        assert server.ui(ADA, "PUT", "/settings", json=change).status_code == 403
    assert server.ui(ADA, "PUT", "/settings", json={"name": env.config.name, "yourName": "Ada"}).status_code == 200  # unchanged: fine
    for who in (ADA, BOSS):
        assert server.ui(who, "PUT", "/settings", json={"library": str(env.tmp / "elsewhere")}).status_code == 403
    assert not (env.tmp / "elsewhere").exists()
    assert server.ui(BOSS, "PUT", "/settings", json={"name": "Team server"}).json()["name"] == "Team server"
    assert env.config.name == "Team server" and server.ui(ADA, "GET", "/settings").json()["name"] == "Team server"
    assert server.ui(BOSS, "GET", "/settings").json()["signedIn"]["admin"] is True
    # The summary model is the server's too.
    for method, path in (("POST", "/summaries/download"), ("POST", "/summaries/cancel"), ("DELETE", "/summaries")):
        assert server.ui(ADA, method, path).status_code == 403
    assert server.ui(BOSS, "POST", "/summaries/cancel").status_code == 200


def test_nothing_a_person_signed_in_is_answered_says_where_the_server_keeps_it(server, env):
    # Where people sign in, no answer names a folder of the server: not the library's, not a
    # session's, not in the words of an error or of a job that failed; and the library folder
    # can't be found by trying one. The single-user app's still say it (test_ui_api.py).
    server.sync(ADA)
    bad = phone_session("b0b0b0b0b0b0", title="Garbled")
    assert server.phone(ADA, "PUT", "/sessions/b0b0b0b0b0b0", json={"session": bad, "files": {"recording-1.m4a": 9}}).status_code == 200
    assert server.phone(ADA, "PUT", "/sessions/b0b0b0b0b0b0/files/recording-1.m4a", content=b"not sound").status_code == 204
    assert server.phone(ADA, "POST", "/sessions/b0b0b0b0b0b0/transcribe").status_code == 202
    env.wait_jobs()
    failed = [j for j in server.ui(ADA, "GET", "/jobs").json()["jobs"] if j["status"] == "error"]
    assert failed and all(j["error"] for j in failed)
    # (What the job's words say of the file without the server's folder, from the job itself.)
    told = {j["id"]: j["error"] for j in failed}
    kept = {j["id"]: j["error"] for j in env.app.jobs.all(limit=50) if j["id"] in told}
    assert any(str(env.tmp) in words for words in kept.values()), kept  # (so the words did name it)
    space = server.space(ADA)
    answers = {path: server.ui(ADA, "GET", path) for path in
               ("/info", "/sessions", f"/sessions/{SID}", "/sessions/b0b0b0b0b0b0", "/settings", "/jobs", "/people", "/sessions/0000aaaa0000")}
    assert answers[f"/sessions/{SID}"].json()["folder"] is None
    assert answers["/info"].json()["library"] is None and answers["/settings"].json()["library"] is None
    assert answers["/sessions"].json()["library"] is None and answers["/sessions/0000aaaa0000"].status_code == 404
    for path, answer in answers.items():
        assert str(env.tmp) not in answer.text and str(env.tmp.resolve()) not in answer.text, path
    assert all("…" in told[i] for i in told if str(env.tmp) in kept[i])
    # Neither the right folder nor a wrong one is anything but refused.
    for folder in (space.library, env.tmp / "elsewhere"):
        refused = server.ui(ADA, "PUT", "/settings", json={"library": str(folder)})
        assert refused.status_code == 403 and str(env.tmp) not in refused.text
    assert server.ui(BOSS, "GET", "/info").json()["library"] is None  # (an admin is told no more)
    assert server.ui(BOSS, "PUT", "/settings", json={"library": str(server.space(BOSS).library)}).status_code == 403


def test_a_persons_config_takes_only_their_own_settings(tmp_path, env):
    mine = PersonConfig(tmp_path / "home", tmp_path / "library", system=env.config)
    assert len(mine.token) == 16 and mine.library == tmp_path / "library" and mine.name == env.config.name
    mine.update(yourName="Ada", autoRecap=False)
    # The live model is the server's: there is one live engine, which everybody's recordings share.
    env.config.update(liveModel="some-live-model")
    assert mine.live_model == "some-live-model"
    with pytest.raises(ValueError):
        mine.update(liveModel="another")
    with pytest.raises(ValueError):
        mine.update(name="Not hers")
    with pytest.raises(ValueError):
        mine.update(library=str(tmp_path / "x"))
    # A short code left in the file (one typed in by hand, say) isn't taken.
    data = json.loads((tmp_path / "home" / "config.json").read_text())
    data["token"] = "ABCDEFGH"
    (tmp_path / "home" / "config.json").write_text(json.dumps(data))
    assert len(PersonConfig(tmp_path / "home", tmp_path / "library", system=env.config).token) == 16


# ---------------------------------------------------------------------------------------------
# Pictures


def test_pictures_of_a_meeting_are_its_makers_and_no_browser_keeps_them(server, env, tmp_path_factory):
    from slide_standins import StandInFinder, StandInWords, presentation
    from test_slides_app import FOUND, SHOWN, WORDS

    env.app.finder, env.app.read_slide = StandInFinder(FOUND), StandInWords(WORDS)
    talk = presentation(tmp_path_factory.mktemp("talk") / "Planning review.mp4", SHOWN)
    r = server.ui(ADA, "POST", "/import/media?name=Planning%20review.mp4", content=talk.read_bytes())
    assert r.status_code == 201
    env.wait_jobs()
    sid = r.json()["id"]
    d = server.ui(ADA, "GET", f"/sessions/{sid}").json()
    rid = d["session"]["recordings"][0]["id"]
    items = d["slides"][rid]["items"]
    assert items
    frame = f"/sessions/{sid}/screen/{rid}/frame?t=5000&w=88"
    for url in (items[0]["url"], items[0]["thumb"], "/ui/api" + frame):
        mine = server.client.get(url, headers={"X-Forwarded-Access-Token": token(**ADA)})
        assert mine.status_code == 200 and mine.headers["content-type"] == "image/jpeg"
        assert mine.headers["cache-control"] == "no-store"  # kept by no browser: asked for each time, by whoever is signed in then
        theirs = server.client.get(url, headers={"X-Forwarded-Access-Token": token(**BOB)})
        nobodys = server.client.get(url.replace(sid, NOBODYS), headers={"X-Forwarded-Access-Token": token(**BOB)})
        assert theirs.status_code == 404 and same(theirs, nobodys, sid)


# ---------------------------------------------------------------------------------------------
# Across restarts, and moving a single-user library in


def test_spaces_their_jobs_and_codes_outlast_a_restart(tmp_path):
    env = Env(tmp_path, start_worker=False)
    server = Server(env)
    env.app.jobs.start()
    try:
        server.sync(ADA)
        server.sync(BOB, sid="b0b0b0b0b0b0")
        env.wait_jobs()
        ada = server.code(ADA)
        env.app.jobs.stop()
        (job,) = server.ui(ADA, "POST", f"/sessions/{SID}/transcribe", json={"model": "fake-fast"}).json()["jobs"]
    finally:
        server.close()
        env.close()
    env.start_worker = False
    env.open()
    server = Server(env)
    env.app.jobs.start()
    try:
        assert [s["id"] for s in server.phone(ada, "GET", "/sessions").json()["sessions"]] == [SID]
        env.wait_jobs()
        (done,) = [j for j in server.ui(ADA, "GET", "/jobs").json()["jobs"] if j["id"] == job["id"]]
        assert done["status"] == "done", done
        assert [s["id"] for s in server.ui(BOB, "GET", "/sessions").json()["sessions"]] == ["b0b0b0b0b0b0"]
    finally:
        server.close()
        env.close()


def tree(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


def test_a_single_user_library_is_copied_into_a_persons_space(tmp_path):
    old = Env(tmp_path / "old")
    try:
        old.sync_with_audio(title="Mitochondria standup")
        old.ui("POST", f"/sessions/{SID}/transcribe")
        old.wait_jobs()
        old.app.people.remember("Grace Hopper", np.array([1, 0, 0], np.float32), 60.0, old.embedder, session=SID, recording="r1", voice=1000,
                                clip=(b"the speech of her print", 60.0))
        old.config.update(yourName="Ada Example", defaultModel="fake-fast")
        old.ui("POST", "/agents/token")
    finally:
        old.close()
    before = (tree(old.home), tree(old.library))
    new = Env(tmp_path / "new")
    try:
        report = copy_in(ISSUER, ADA["sub"], old.home, old.library, new.home, new.library)
        assert report["sessions"] == 1 and report["people"] is True and set(report["settings"]) == {"yourName", "defaultModel"}
        assert report["key"] == space_key(ISSUER, ADA["sub"])
        assert (tree(old.home), tree(old.library)) == before  # nothing changed where it came from
        server = Server(new)
        try:
            (mine,) = server.ui(ADA, "GET", "/sessions").json()["sessions"]
            assert mine["title"] == "Mitochondria standup" and mine["recordings"][0]["transcriptSource"] == "desktop"
            (grace,) = server.ui(ADA, "GET", "/people").json()["people"]
            assert grace["name"] == "Grace Hopper"
            # The speech of her print came with it, and plays from her space.
            (clip,) = grace["prints"][0]["clips"]
            assert server.client.get(clip["url"], headers={"X-Forwarded-Access-Token": token(**ADA)}).content == b"the speech of her print"
            mine = server.ui(ADA, "GET", "/settings").json()
            assert (mine["yourName"], mine["defaultModel"]) == ("Ada Example", "fake-fast")
            assert server.ui(ADA, "GET", "/agents").json()["token"] is None  # a new one is made: the old one isn't copied
            assert server.code(ADA) != old.config.token
            assert json.loads((server.space(ADA).app.library.get(SID).folder / SIDECAR).read_text())["owner"]["subject"] == ADA["sub"]
            assert server.ui(BOB, "GET", "/sessions").json()["sessions"] == [] and server.ui(BOB, "GET", "/people").json()["people"] == []
        finally:
            server.close()
        # Copied in again (the server stopped), nothing is copied twice, nor a voice library over one.
        again = copy_in(ISSUER, ADA["sub"], old.home, old.library, new.home, new.library)
        assert again["sessions"] == 0 and again["people"] is False and len(again["skipped"]) == 2
        with pytest.raises(ValueError):
            copy_in(ISSUER, ADA["sub"], old.library, old.library, new.home, new.library)  # not a settings folder
    finally:
        new.close()


def test_the_key_of_a_space_is_printed_for_whoever_copies_one_in(capsys):
    assert spaces_module.main(["key", "--issuer", ISSUER, "--subject", ADA["sub"]]) == 0
    assert capsys.readouterr().out.strip() == space_key(ISSUER, ADA["sub"])
