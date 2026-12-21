"""Moving every space of one issuer to another (spaces.reissue): a Keycloak realm renamed keeps
its people's subjects and gives them another issuer, and each person's space, keyed by the
issuer and the subject, moves to its new key with the server stopped. Two people's spaces are
filled through the server as it runs under the old issuer (meetings, one shared with the other
and one with a group, voice libraries with pictures and clips, a pairing code, an agent token, an
admin's opening of a meeting, a job still queued), and the server is then started again under
the new issuer: each has exactly what they had, the shares work both ways, the code and the token
let their phone and their agent in, and nothing is left at the old keys. A second run changes
nothing, a run stopped at any point is finished by the next, a target that has a folder is
refused, and a dry run changes nothing and names nobody. The provider is test_auth.py's
stand-in; the people and groups are invented."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from audiocool_desktop import auth
from audiocool_desktop import spaces as spaces_module
from audiocool_desktop.library import SIDECAR
from audiocool_desktop.server import create_app
from audiocool_desktop.spaces import JOURNAL, SPACES, Refused, Spaces, Stuck, reissue, space_key
from conftest import T0, Env
from test_auth import ISSUER, JWKS, Provider, settings, token
from test_sharing import RESEARCH, group, member, person
from test_spaces import ADA, BOB, BOSS, SID, Server

OLD = ISSUER  # https://sso.example.com/realms/example
NEW = "https://sso.example.com/realms/audiocool"
ADAS_TOO, BOBS = "a2a2a2a2a2a2", "b0b0b0b0b0b0"
PEOPLE_NAMES = ("Grace Example", "Carol Example")


class Signed(Server):
    """test_spaces.Server under the issuer ``issuer``: its tokens name it, and the server takes
    them (the keys from the stand-in's key set; another issuer's discovery document it hasn't)."""

    def __init__(self, env: Env, issuer: str = OLD):
        self.env, self.issuer = env, issuer
        self.provider = Provider()
        given = {} if issuer == ISSUER else {"issuer": issuer, "jwks_url": JWKS}
        self.verifier = auth.Verifier(settings(**given), fetch=self.provider.fetch, clock=self.provider.clock)
        self.api = create_app(env.app, verifier=self.verifier)
        self.client = TestClient(self.api, client=("10.1.2.3", 40000), base_url="http://audiocool.example.com")
        self.spaces = Spaces.of_app(env.app)

    def ui(self, who: dict, method: str, path: str, **kw):
        headers = {"X-Forwarded-Access-Token": token(iss=self.issuer, **who), **kw.pop("headers", {})}
        if method != "GET":
            headers["X-AudioCool"] = "1"
        return self.client.request(method, f"/ui/api{path}", headers=headers, **kw)

    def space(self, who: dict):
        return self.spaces.get(space_key(self.issuer, who["sub"]))


def seen(server: Signed, issuer: str) -> dict:
    """What each of the two people is shown of their own (and of what is shared with them), and
    what their phone's code and agent token reach: the same before and after the move, but for
    the spaces' keys, which are given back as the person they are."""
    keys = {space_key(issuer, who["sub"]): name for name, who in (("ada", ADA), ("bob", BOB))}

    def unkeyed(value):
        text = json.dumps(value, sort_keys=True)
        for key, name in keys.items():
            text = text.replace(key, f"<{name}>")
        return json.loads(text)

    out = {}
    for name, who in (("ada", member(ADA, RESEARCH)), ("bob", member(BOB, RESEARCH))):
        mine = {}
        sessions = server.ui(who, "GET", "/sessions").json()["sessions"]
        mine["sessions"] = sorted((s["id"], s["title"]) for s in sessions)
        mine["pages"] = {}
        for s in sessions:
            page = server.ui(who, "GET", f"/sessions/{s['id']}").json()
            mine["pages"][s["id"]] = {"title": page["session"]["title"], "access": page["access"],
                                      "adminOpens": [(o["subject"], o["username"]) for o in page.get("adminOpens", [])],
                                      "sharing": server.ui(who, "GET", f"/sessions/{s['id']}/sharing").json()["shares"],
                                      "transcribed": [r.get("transcriptSource") for r in page["session"]["recordings"]]}
        shared = server.ui(who, "GET", "/shared").json()["sessions"]
        mine["shared"] = sorted((s["space"], s["id"], s["role"], s["via"]) for s in shared)
        mine["shared pages"] = {f"{s['space']}/{s['id']}": server.ui(who, "GET", f"/shared/{s['space']}/{s['id']}").json()["access"]
                                for s in shared}
        people = server.ui(who, "GET", "/people").json()["people"]
        mine["people"] = []
        for p in people:
            picture = server.client.get(p["picture"]["url"], headers={"X-Forwarded-Access-Token": token(iss=issuer, **who)}).content \
                if p.get("picture") else None
            clips = [server.client.get(c["url"], headers={"X-Forwarded-Access-Token": token(iss=issuer, **who)}).content
                     for pr in p["prints"] for c in pr.get("clips", [])]
            mine["people"].append((p["name"], len(p["prints"]), hashlib.sha256(picture).hexdigest() if picture else None,
                                   [hashlib.sha256(c).hexdigest() for c in clips]))
        mine["settings"] = {k: v for k, v in server.ui(who, "GET", "/settings").json().items() if k in ("yourName", "glossary")}
        mine["jobs"] = sorted((j["id"], j["sessionId"], j["status"]) for j in server.ui(who, "GET", "/jobs").json()["jobs"])
        code, agent = server.code(who), server.ui(who, "GET", "/agents").json()["token"]
        mine["code"], mine["agent"] = code, agent
        mine["phone"] = sorted(s["id"] for s in server.phone(code, "GET", "/sessions").json()["sessions"])
        mine["mcp"] = sorted(m["id"] for m in server.tool(agent, "list_meetings")["structuredContent"]["meetings"])
        out[name] = mine
    return unkeyed(out)


def tree(*folders: Path) -> dict:
    """Every file under the folders and a hash of it, but the job queue's database, whose bytes
    SQLite may lay out otherwise for the same rows (``jobs``)."""
    found = {}
    for folder in folders:
        for p in sorted(folder.rglob("*")):
            if p.is_file() and not p.name.startswith("jobs.db"):
                found[str(p.relative_to(folder.parent))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return found


def jobs(home: Path) -> list[tuple]:
    con = sqlite3.connect(str(home / "jobs.db"))
    try:
        return con.execute("SELECT id, session_id, owner, status FROM jobs ORDER BY seq").fetchall()
    finally:
        con.close()


@pytest.fixture(scope="module")
def filled(tmp_path_factory):
    """A server's folders with two people's spaces under the old issuer, filled through it, and
    what each person was shown then (``seen``); the server stopped."""
    root = tmp_path_factory.mktemp("before")
    env = Env(root)
    server = Signed(env, OLD)
    try:
        ada, bob, ada_in_research = ADA, BOB, member(ADA, RESEARCH)
        server.sync(ada, SID, title="Mitochondria standup")
        server.sync(ada, ADAS_TOO, title="Ribosome review")
        server.sync(bob, BOBS, title="Krebs cycle")
        env.wait_jobs()
        # Ada shares one meeting with Bob and another with a group of hers; Bob shares his with her.
        server.ui(ada, "PUT", f"/sessions/{SID}/sharing", json={"shares": [person(BOB)]}).raise_for_status()
        server.ui(ada_in_research, "PUT", f"/sessions/{ADAS_TOO}/sharing", json={"shares": [group(RESEARCH)]}).raise_for_status()
        server.ui(bob, "PUT", f"/sessions/{BOBS}/sharing", json={"shares": [person(ADA, role="editor")]}).raise_for_status()
        # An admin opens Ada's meeting, which isn't theirs or shared with them: it is written down.
        assert server.ui(BOSS, "GET", f"/shared/{space_key(OLD, ADA['sub'])}/{SID}").status_code == 200
        # Voice libraries, each with a picture and the speech of a print.
        for who, name, sid, vector in ((ada, PEOPLE_NAMES[0], SID, [1, 0, 0]), (bob, PEOPLE_NAMES[1], BOBS, [0, 1, 0])):
            space = server.space(who)
            space.app.people.remember(name, np.array(vector, np.float32), 60.0, env.embedder, session=sid, recording="r1",
                                      voice=1000, clip=(f"the speech of {name}'s print".encode(), 60.0))
            pid = space.app.people.named(name)["id"]
            assert space.app.people.keep_picture(pid, f"a picture of {name}".encode(), {"session": sid, "date": T0, "recording": "r1"})
            # A pairing code and an agent token of their own, and a setting.
            server.code(who)
            server.ui(who, "POST", "/agents/token").raise_for_status()
            server.ui(who, "PUT", "/settings", json={"yourName": who["name"]}).raise_for_status()
        # A job still queued when the server stops: it is Ada's after the move, and runs.
        env.app.jobs.stop()
        queued = server.ui(ada, "POST", f"/sessions/{SID}/transcribe", json={"model": "fake-fast"}).json()["jobs"]
        assert [j["status"] for j in queued] == ["queued"]
        before = seen(server, OLD)
    finally:
        server.close()
        env.close()
    return root, before


def copied(filled, tmp_path: Path) -> Path:
    """A copy of the filled server's folders, of a test's own."""
    root, _ = filled
    for name in ("home", "library"):
        shutil.copytree(root / name, tmp_path / name, symlinks=True)
    return tmp_path


def started(root: Path, issuer: str, worker: bool = False) -> tuple[Env, Signed]:
    env = Env(root, start_worker=worker)
    return env, Signed(env, issuer)


# ---------------------------------------------------------------------------------------------
# The move


def test_each_person_has_exactly_what_they_had_under_the_new_issuer(filled, tmp_path):
    root = copied(filled, tmp_path)
    home, library = root / "home", root / "library"
    old_keys = {space_key(OLD, who["sub"]) for who in (ADA, BOB)}
    new_keys = {space_key(NEW, who["sub"]) for who in (ADA, BOB)}
    boss_space = space_key(OLD, BOSS["sub"])  # (the admin signed in once: their space moves too)
    report = reissue(OLD, NEW, home, library)
    assert {(s["from"], s["to"]) for s in report["spaces"]} == {(space_key(OLD, w["sub"]), space_key(NEW, w["sub"])) for w in (ADA, BOB, BOSS)}
    assert report["jobsMoved"] >= 4 and report["others"] == 0 and not report["resumed"]
    for each in report["spaces"]:
        assert each["after"] == each["before"], each
    ada_counts = next(s for s in report["spaces"] if s["from"] == space_key(OLD, ADA["sub"]))["after"]
    assert {k: ada_counts[k] for k in ("sessions", "people", "pictures", "clips", "shares")} == \
        {"sessions": 2, "people": 1, "pictures": 1, "clips": 1, "shares": 2}
    # Nothing is left at the old keys, in either folder or the queue, and no record of the move.
    for key in old_keys | {boss_space}:
        assert not (home / SPACES / key).exists() and not (library / SPACES / key).exists()
    assert {owner for _, _, owner, _ in jobs(home)} <= new_keys | {space_key(NEW, BOSS["sub"])}
    assert not (home / SPACES / JOURNAL).exists()
    for who in (ADA, BOB):
        key = space_key(NEW, who["sub"])
        assert json.loads((home / SPACES / key / "space.json").read_text())["issuer"] == NEW
        for sidecar in (library / SPACES / key).glob(f"*/{SIDECAR}"):
            assert json.loads(sidecar.read_text())["owner"] == {"issuer": NEW, "subject": who["sub"]}

    # Started again under the new issuer: what each is shown is what they were shown before, but
    # for the keys of the spaces; their code and token work as they did.
    env, server = started(root, NEW)
    try:
        assert seen(server, NEW) == filled[1]
        # A token of the old issuer isn't taken any more, and gets nobody a space.
        old = server.client.get("/ui/api/sessions", headers={"X-Forwarded-Access-Token": token(**ADA)})
        assert old.status_code == 401
        # The job left queued runs, as Ada's.
        (queued,) = [job for job, _, status in filled[1]["ada"]["jobs"] if status == "queued"]
        env.app.jobs.start()
        env.wait_jobs()
        assert {j["id"]: j["status"] for j in server.ui(ADA, "GET", "/jobs").json()["jobs"]}[queued] == "done"
    finally:
        server.close()
        env.close()
    assert not any((home / SPACES / key).exists() for key in old_keys)


def test_a_second_run_changes_nothing(filled, tmp_path, capsys):
    root = copied(filled, tmp_path)
    home, library = root / "home", root / "library"
    reissue(OLD, NEW, home, library)
    after, rows = tree(home, library), jobs(home)
    again = reissue(OLD, NEW, home, library)
    assert again["spaces"] == [] and again["others"] == 3 and again["jobsMoved"] == 0
    assert spaces_module.main(["reissue", "--from", OLD + "/", "--to", NEW, "--home", str(home), "--library", str(library)]) == 0
    assert "nothing to move" in capsys.readouterr().out
    assert tree(home, library) == after and jobs(home) == rows


def test_the_move_says_in_words_what_each_space_had_before_and_after(filled, tmp_path, capsys):
    root = copied(filled, tmp_path)
    argv = ["reissue", "--from", OLD, "--to", NEW, "--home", str(root / "home"), "--library", str(root / "library")]
    assert spaces_module.main(argv) == 0
    out = capsys.readouterr()
    assert out.out.startswith(f"Moved 3 space(s) from {OLD} to {NEW}, and ") and out.err == ""
    line = next(x for x in out.out.splitlines() if x.startswith(f"  {space_key(OLD, ADA['sub'])} -> {space_key(NEW, ADA['sub'])}: "))
    before, after = re.fullmatch(r"  \S+ -> \S+: before (.+); after (.+)", line).groups()
    assert before == after and re.fullmatch(r"2 sessions, \d+ files, 1 people, 1 pictures, 1 clips, 2 shares, \d+ jobs", before), line
    assert out.out.rstrip().endswith("Left as they are: 0 other space(s).")


def test_a_dry_run_changes_nothing_and_says_it_by_keys_and_counts_only(filled, tmp_path, capsys):
    root = copied(filled, tmp_path)
    home, library = root / "home", root / "library"
    before, rows = tree(home, library), jobs(home)
    argv = ["reissue", "--dry-run", "--from", OLD, "--to", NEW, "--home", str(home), "--library", str(library)]
    assert spaces_module.main(argv) == 0
    words = capsys.readouterr()
    assert spaces_module.main([*argv, "--json"]) == 0
    out = capsys.readouterr()
    assert tree(home, library) == before and jobs(home) == rows and not (home / SPACES / JOURNAL).exists()
    report = json.loads(out.out)
    assert report["dryRun"] is True and len(report["spaces"]) == 3 and all("after" not in s for s in report["spaces"])
    # In words, on one stream (a pod's log reads stdout and stderr as one, in no fixed order).
    assert f"{space_key(OLD, ADA['sub'])} -> {space_key(NEW, ADA['sub'])}: 2 sessions" in words.out and words.err == ""
    assert "{" not in words.out and out.err == ""
    # Nobody is named: no person, no subject, no meeting's title, no voice's name.
    said = out.out + words.out
    for words in (*(w[k] for w in (ADA, BOB, BOSS) for k in ("sub", "preferred_username", "name")), *PEOPLE_NAMES,
                  "Mitochondria", "Ribosome", "Krebs"):
        assert not re.search(rf"\b{re.escape(words)}\b", said), words


def test_a_target_that_has_a_folder_is_refused_with_nothing_changed(filled, tmp_path, capsys):
    root = copied(filled, tmp_path)
    home, library = root / "home", root / "library"
    # Bob signed in under the new issuer before the move: a space of his is there at the new key.
    env, server = started(root, NEW)
    try:
        assert server.ui(BOB, "GET", "/sessions").json()["sessions"] == []
    finally:
        server.close()
        env.close()
    before, rows = tree(home, library), jobs(home)
    with pytest.raises(Refused, match=space_key(NEW, BOB["sub"])):
        reissue(OLD, NEW, home, library)
    argv = ["reissue", "--from", OLD, "--to", NEW, "--home", str(home), "--library", str(library)]
    assert spaces_module.main(argv) == 2 and "Nothing was moved" in capsys.readouterr().err
    assert spaces_module.main([*argv, "--dry-run"]) == 2
    assert tree(home, library) == before and jobs(home) == rows and not (home / SPACES / JOURNAL).exists()


def test_a_server_that_has_the_folders_open_is_refused(filled, tmp_path):
    root = copied(filled, tmp_path)
    home, library = root / "home", root / "library"
    env, server = started(root, OLD)
    try:
        before = tree(home, library)
        with pytest.raises(Refused, match="seems to have its job queue open"):
            reissue(OLD, NEW, home, library)
        assert tree(home, library) == before
        # A dry run reads it all the same.
        assert len(reissue(OLD, NEW, home, library, dry_run=True)["spaces"]) == 3
    finally:
        server.close()
        env.close()
    assert len(reissue(OLD, NEW, home, library)["spaces"]) == 3  # stopped, it goes


def test_the_issuers_are_given_and_are_two(tmp_path):
    (tmp_path / "home" / SPACES).mkdir(parents=True)
    for old, new in (("", NEW), (OLD, ""), (OLD, OLD + "/")):
        with pytest.raises(Refused):
            reissue(old, new, tmp_path / "home", tmp_path / "library")
    with pytest.raises(Refused, match="no spaces/ folder"):
        reissue(OLD, NEW, tmp_path / "library", tmp_path / "library")


# ---------------------------------------------------------------------------------------------
# A move stopped half-way


class Killed(BaseException):
    """The process killed at this point (nothing after it is done, and no handler runs)."""


def stopping_at(monkeypatch, at: int | None) -> list[str]:
    """Each step of a move that changes something on disk (the record written, a folder renamed,
    a file written in place of itself, the queue's jobs changed, the record taken away), named in
    the list returned as it begins; the move is killed as step ``at`` begins (counted from 0), or
    never with None."""
    steps: list[str] = []

    def step(name):
        if at is not None and len(steps) == at:
            raise Killed(name)
        steps.append(name)

    write, rename, unlink, move_jobs = spaces_module.atomic_write_text, Path.rename, Path.unlink, spaces_module._move_jobs

    def written(path, *a, **kw):
        step(f"write {Path(path).name}")
        return write(path, *a, **kw)

    def renamed(self, target):
        step(f"rename {self.parent.parent.name}")
        return rename(self, target)

    def unlinked(self, *a, **kw):
        step(f"unlink {self.name}")
        return unlink(self, *a, **kw)

    def jobs_moved(*a, **kw):
        step("jobs")
        return move_jobs(*a, **kw)

    monkeypatch.setattr(spaces_module, "atomic_write_text", written)
    monkeypatch.setattr(Path, "rename", renamed)
    monkeypatch.setattr(Path, "unlink", unlinked)
    monkeypatch.setattr(spaces_module, "_move_jobs", jobs_moved)
    return steps


def test_a_move_stopped_at_any_point_is_finished_by_the_next(filled, tmp_path, monkeypatch):
    # The move made in one go, step by step: what each stopped one is to end as.
    clean = copied(filled, tmp_path / "clean")
    with monkeypatch.context() as m:
        steps = stopping_at(m, None)
        reissue(OLD, NEW, clean / "home", clean / "library")
    assert steps[0] == f"write {JOURNAL}" and steps[-1] == f"unlink {JOURNAL}" and "jobs" in steps
    assert sum(s == "rename library" for s in steps) == sum(s == "rename home" for s in steps) == 3
    want, want_jobs = tree(clean / "home", clean / "library"), jobs(clean / "home")

    for at in range(len(steps)):
        root = copied(filled, tmp_path / f"stopped-at-{at}")
        home, library = root / "home", root / "library"
        with monkeypatch.context() as m:
            stopping_at(m, at)
            with pytest.raises(Killed):
                reissue(OLD, NEW, home, library)
        if at > 0:
            # Begun: until it has ended, its dry run says so.
            assert (home / SPACES / JOURNAL).exists(), steps[at]
            assert reissue(OLD, NEW, home, library, dry_run=True)["resumed"] is True
            # Nor does a move to or from another issuer go on over it.
            with pytest.raises(Refused, match="hasn't ended"):
                reissue(OLD, NEW + "-other", home, library)
            if at > steps.index("rename library") + 1:
                # A sidecar being written when it was stopped leaves a file of its write.
                session = next(p for p in sorted((library / SPACES).glob("u*/*")) if (p / SIDECAR).exists())
                (session / f".{SIDECAR}.0badc0de.tmp").write_text("{")
        report = reissue(OLD, NEW, home, library)
        assert report["resumed"] is (at > 0) and len(report["spaces"]) == 3, steps[at]
        assert not (home / SPACES / JOURNAL).exists()
        got = {k: v for k, v in tree(home, library).items() if not k.endswith(".0badc0de.tmp")}
        assert got == want and jobs(home) == want_jobs, steps[at]
    # And one of them, started: everybody has what they had.
    env, server = started(tmp_path / f"stopped-at-{len(steps) // 2}", NEW)
    try:
        assert seen(server, NEW) == filled[1]
    finally:
        server.close()
        env.close()


def test_no_server_opens_the_spaces_while_a_move_is_unfinished(filled, tmp_path, monkeypatch):
    root = copied(filled, tmp_path)
    home, library = root / "home", root / "library"
    with monkeypatch.context() as m:
        stopping_at(m, 5)
        with pytest.raises(Killed):
            reissue(OLD, NEW, home, library)
    env = Env(root, start_worker=False)
    try:
        for issuer in (OLD, NEW):
            with pytest.raises(RuntimeError, match="was begun and hasn't ended: run it again"):
                Signed(env, issuer)
    finally:
        env.close()
    reissue(OLD, NEW, home, library)
    env, server = started(root, NEW)
    try:
        assert seen(server, NEW) == filled[1]
    finally:
        server.close()
        env.close()


def test_a_move_finds_what_has_changed_under_it_and_stops(filled, tmp_path, monkeypatch):
    root = copied(filled, tmp_path)
    home, library = root / "home", root / "library"
    with monkeypatch.context() as m:
        stopping_at(m, 2)  # (once the record is written, and the first space's library folder renamed)
        with pytest.raises(Killed):
            reissue(OLD, NEW, home, library)
    # Something made the old key's library folder again meanwhile (a server that ran, say).
    moved = json.loads((home / SPACES / JOURNAL).read_text())["spaces"][0]
    assert (library / SPACES / moved["to"]).is_dir()
    (library / SPACES / moved["from"]).mkdir()
    with pytest.raises(Stuck, match="both"):
        reissue(OLD, NEW, home, library)
    argv = ["reissue", "--from", OLD, "--to", NEW, "--home", str(home), "--library", str(library)]
    assert spaces_module.main(argv) == 3
    assert (home / SPACES / JOURNAL).exists() and (library / SPACES / moved["to"]).is_dir()
    # Once somebody has looked (an empty folder, nothing in it), the move goes on.
    (library / SPACES / moved["from"]).rmdir()
    assert len(reissue(OLD, NEW, home, library)["spaces"]) == 3
    assert not (home / SPACES / JOURNAL).exists()
