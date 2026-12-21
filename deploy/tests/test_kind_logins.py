"""The kind cluster's logins: who may sign in to its test realm besides the checks' invented
people, from deploy/kind/logins.json (admin, with the password "password") or a file of one's own,
as fill-realm.py puts them into the realm, and as check.py signs them in. Run from the
repository's root with the desktop's environment:

    desktop/.venv/bin/python -m pytest -p no:cacheprovider deploy/tests/test_kind_logins.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

KIND = Path(__file__).resolve().parents[1] / "kind"
# up.sh and check.sh run these with the machine's own python3, which may be older than this one.
PYTHONS = [sys.executable] + [p for p in {shutil.which("python3"), "/usr/bin/python3"} if p and Path(p).exists()]


def fill(tmp_path: Path, logins: Path | None, python: str = sys.executable) -> subprocess.CompletedProcess:
    state = tmp_path / "state"
    state.mkdir(exist_ok=True)
    for name in ("ada-password", "grace-password", "mallory-password", "client-secret", "teams-client-secret"):
        (state / name).write_text(name[0] * 32)
    return subprocess.run([python, "-I", str(KIND / "fill-realm.py"), str(state), "28480", *([str(logins)] if logins else [])],
                          input=(KIND / "realm.json").read_text(), capture_output=True, text=True, timeout=60)


def users(done: subprocess.CompletedProcess) -> dict[str, dict]:
    """The realm's people (the service account of AudioCool's teams client is none)."""
    assert done.returncode == 0, done.stderr
    return {u["username"]: u for u in json.loads(done.stdout)["users"] if "serviceAccountClientId" not in u}


def logins_file(tmp_path: Path, *logins: dict) -> Path:
    path = tmp_path / "mine" / "logins.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"logins": list(logins)}))
    return path


@pytest.mark.parametrize("python", PYTHONS)
def test_the_default_login_is_admin_with_the_password_password_and_an_admin(tmp_path, python):
    found = users(fill(tmp_path, KIND / "logins.json", python))
    assert set(found) == {"ada", "grace", "mallory", "admin"}
    admin = found["admin"]
    assert admin["credentials"] == [{"type": "password", "value": "password", "temporary": False}]
    assert admin["groups"] == ["/audiocool-users", "/audiocool-admins"]
    # Keycloak would stop a person at an "update your account" page for any of these missing.
    assert admin["enabled"] and admin["emailVerified"]
    assert (admin["firstName"], admin["lastName"], admin["email"]) == ("Admin", "Example", "admin@audiocool.test")


def test_a_logins_id_is_made_from_its_username_and_is_the_same_on_every_run(tmp_path):
    # Keycloak imports the realm afresh each time it starts, and a person's meetings are kept
    # under their id: a new id at each start would leave them with none of theirs.
    first = users(fill(tmp_path, KIND / "logins.json"))
    again = users(fill(tmp_path, KIND / "logins.json"))
    assert first["admin"]["id"] == again["admin"]["id"]
    uuid.UUID(first["admin"]["id"])
    assert first["admin"]["id"] not in {first[u]["id"] for u in ("ada", "grace", "mallory")}
    other = users(fill(tmp_path, logins_file(tmp_path, {"username": "kim", "password": "x"})))
    assert other["kim"]["id"] != first["admin"]["id"]


def test_a_file_of_ones_own_takes_the_place_of_the_default_and_a_password_can_be_a_file(tmp_path):
    path = logins_file(tmp_path, {"username": "kim", "passwordFile": "kim-password"},
                       {"username": "lee", "password": 'with "quotes" and \\', "admin": True, "name": "Lee  Q. Example", "email": "lee@example.test"})
    (path.parent / "kim-password").write_text("s3cret\n")
    found = users(fill(tmp_path, path))
    assert set(found) == {"ada", "grace", "mallory", "kim", "lee"}
    assert found["kim"]["credentials"][0]["value"] == "s3cret"
    assert found["kim"]["groups"] == ["/audiocool-users"]
    assert found["lee"]["credentials"][0]["value"] == 'with "quotes" and \\'
    assert found["lee"]["groups"] == ["/audiocool-users", "/audiocool-admins"]
    assert (found["lee"]["firstName"], found["lee"]["lastName"], found["lee"]["email"]) == ("Lee", "Q. Example", "lee@example.test")
    # The checks' people keep the state folder's passwords.
    assert found["ada"]["credentials"][0]["value"] == "a" * 32


def test_no_logins_file_leaves_the_realm_with_the_checks_people_alone(tmp_path):
    assert set(users(fill(tmp_path, None))) == {"ada", "grace", "mallory"}
    assert set(users(fill(tmp_path, logins_file(tmp_path)))) == {"ada", "grace", "mallory"}


@pytest.mark.parametrize("login, says", [
    ({"username": "ada", "password": "x"}, "one of the checks' people"),
    ({"username": "Admin", "password": "x"}, "lower-case"),
    ({"username": "a b", "password": "x"}, "lower-case"),
    ({"username": "kim"}, "a password or a passwordFile"),
    ({"username": "kim", "password": "x", "passwordFile": "f"}, "a password or a passwordFile"),
    ({"username": "kim", "password": ""}, "empty"),
    ({"username": "kim", "password": "two\nlines"}, "more than one line"),
    ({"username": "kim", "passwordFile": "not-there"}, "can't be read"),
    ({"username": "kim", "password": "x", "passwd": "y"}, "passwd"),
    ({"username": "kim", "password": "x", "admin": "yes"}, "true or false"),
    ({"username": "kim", "password": "x", "name": "Kim"}, "a first name and a last name"),
    ({"username": "kim", "password": "x", "email": "ada@audiocool.test"}, "somebody else's"),
    ({"username": "kim", "password": "x", "email": "kim"}, "isn't an address"),
])
def test_a_login_the_realm_cant_have_is_refused_saying_why(tmp_path, login, says):
    done = fill(tmp_path, logins_file(tmp_path, login))
    assert done.returncode == 1 and says in done.stderr and not done.stdout, (done.returncode, done.stderr)


def test_the_same_username_twice_or_a_file_that_isnt_one_is_refused(tmp_path):
    done = fill(tmp_path, logins_file(tmp_path, {"username": "kim", "password": "x"}, {"username": "kim", "password": "y"}))
    assert done.returncode == 1 and "twice" in done.stderr
    bad = tmp_path / "bad.json"
    for text in ("[]", "{not json", '{"logins": {}}'):
        bad.write_text(text)
        done = fill(tmp_path, bad)
        assert done.returncode == 1 and "isn't a logins file" in done.stderr and not done.stdout


@pytest.mark.parametrize("python", PYTHONS)
def test_check_py_reads_the_logins_as_fill_realm_does(tmp_path, python):
    # check.py signs each login in (check.sh gives it env.sh's LOGINS); it reads them with
    # fill-realm.py's own reader, loaded by its path as python -I wants.
    path = logins_file(tmp_path, {"username": "kim", "passwordFile": "pw"}, {"username": "lee", "password": "x", "admin": True})
    (path.parent / "pw").write_text("s3cret")
    code = ("import importlib.util, sys; from pathlib import Path\n"
            f"spec = importlib.util.spec_from_file_location('check', {str(KIND / 'check.py')!r})\n"
            "check = importlib.util.module_from_spec(spec); spec.loader.exec_module(check)\n"
            "print([(l.username, l.password, l.admin) for l in check.read_logins(Path(sys.argv[1]))])")
    done = subprocess.run([python, "-I", "-B", "-c", code, str(path)], capture_output=True, text=True, timeout=60)  # (-B: no __pycache__ left in deploy/kind)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[('kim', 's3cret', False), ('lee', 'x', True)]"


def test_up_sh_fills_the_realm_with_the_logins_and_starts_keycloak_again_when_the_realm_changes(tmp_path):
    env, up = (KIND / "env.sh").read_text(), (KIND / "up.sh").read_text()
    check_sh, keycloak = (KIND / "check.sh").read_text(), (KIND / "keycloak.yaml").read_text()
    assert 'LOGINS="${AUDIOCOOL_KIND_LOGINS:-$KIND_DIR/logins.json}"' in env
    # (none in a kept instance, whose LOGINS is empty: test_kind_kept.py)
    assert '"$KIND_DIR/fill-realm.py" "$STATE" "$APP_PORT" ${LOGINS:+"$LOGINS"} < "$KIND_DIR/realm.json"' in up
    assert '${LOGINS:+--logins "$LOGINS"}' in check_sh
    # The realm's sum on Keycloak's pod: a new sum, a new pod, which imports the realm as it starts.
    assert 'realm_sum="$(sha256sum "$STATE/realm.json" | cut -c1-16)"' in up and 'keycloak_manifest "$realm_sum"' in up
    assert '-e "s|REALM_SUM|$1|"' in env
    # (and the theme's beside it: test_keycloak_theme.py)
    assert 'annotations: {audiocool.test/realm: "REALM_SUM", audiocool.test/theme: "THEME_SUM"}' in keycloak
    # (quoted: a sum of digits alone would be a number, which no annotation may be)
    sums = set()
    for logins in (KIND / "logins.json", logins_file(tmp_path, {"username": "kim", "password": "x"})):
        done = fill(tmp_path, logins)
        assert done.returncode == 0, done.stderr
        sums.add(subprocess.run(["sha256sum"], input=done.stdout, capture_output=True, text=True).stdout[:16])
    assert len(sums) == 2
