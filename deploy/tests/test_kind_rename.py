"""The kind realm's name, and renaming the realm of an instance people keep (rename-realm.sh,
login.py rename): what up.sh would refuse asked of it (up.sh --check) before anything is
stopped, the realm renamed in Keycloak with everything in it kept, every space moved to the new
issuer in a pod of the server's image with the server and the proxy stopped, the proxy kept
stopped for its cookie refresh, and the instance brought back by up.sh; a rename whose end
wasn't heard of asked of Keycloak before anything is started again. Against a docker, kind,
kubectl, sleep and up.sh of the tests' own, and test_kind_kept.py's Keycloak admin API; up.sh
--check itself against test_kind_kept.py's and test_kind_gpus_kept.py's fakes. Nothing here
needs a cluster.

    desktop/.venv/bin/python -m pytest -p no:cacheprovider deploy/tests/test_kind_rename.py
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

import test_kind_gpus_kept as gpus_kept
import test_kind_kept as kind_kept
from test_kind_kept import FakeKeycloak

yaml = pytest.importorskip("yaml")

DEPLOY = Path(__file__).resolve().parents[1]
KIND = DEPLOY / "kind"
CHART = DEPLOY / "helm" / "audiocool"
SECRETS = ("client-secret", "cookie-secret", "ada-password", "grace-password", "mallory-password", "teams-client-secret")

# The fakes write down what they were asked (calls.log), and answer from files beside them:
# "proxy-args" (the proxy's container's args, as JSON), "phase-<pod>" and "log-<pod>" (how the
# move's pod ends and what it says), "up-fails" (up.sh fails), "up-check-fails" (up.sh --check
# refuses). kubectl apply keeps what it is given in applied-<n>.yaml; docker inspect of the node
# names the kept folder of the file "keep".
FAKE = r'''
import json, sys
from pathlib import Path
here = Path(__file__).resolve().parent
tool, args = Path(sys.argv[0]).name, sys.argv[1:]
line = " ".join(args)
def log(text):
    with open(here / "calls.log", "a") as f:
        f.write(text + "\n")
def read(name, default=""):
    path = here / name
    return path.read_text() if path.exists() else default
if tool == "sleep":
    log("sleep " + line)
    edit = here / "edit-during-sleep"
    if edit.exists() and float(args[0]) > 2:
        # (The checkout changed while it waits: the script's file is another from here on.)
        script = Path(edit.read_text().strip())
        script.write_text("# " + "an edit made while it ran " * 8 + "\n" + script.read_text())
elif tool == "kind":
    log("kind " + line)
    if args[:2] == ["get", "clusters"]: print("audiocool-kind")
    elif args[:1] == ["version"]: print("kind v0.33.0 go1.25 linux/amd64")
elif tool == "docker":
    if args[:1] == ["info"]:
        # (This account's rootless daemon, with no runtime of NVIDIA's: it gives containers no GPUs.)
        if "SecurityOptions" in line: print('["name=rootless"]')
    elif args[:1] == ["inspect"] and "-f" in args:
        print(read("keep").strip())
    elif args[:1] == ["inspect"]:
        print("running")
    elif args[:2] == ["image", "inspect"]:
        if (here / "no-image").exists(): sys.exit(1)
        print("sha256:0")
elif tool == "kubectl":
    if "current-context" in line: print("kind-audiocool-kind"); sys.exit(0)
    if "config view" in line: print("https://127.0.0.1:6443"); sys.exit(0)
    rest = args[2:] if args[:1] == ["--context"] else args
    while rest[:1] == ["-n"]: rest = rest[2:]
    words = " ".join(rest)
    if rest[:1] == ["apply"]:
        made = sys.stdin.read()
        n = len(list(here.glob("applied-*.yaml")))
        (here / f"applied-{n}.yaml").write_text(made)
        name = [l.split(":", 1)[1].strip() for l in made.splitlines() if l.startswith("  name:")][:1]
        log("kubectl apply " + (name[0] if name else "?") + (" --dry-run" if '"--dry-run"' in made else ""))
    elif rest[:3] == ["create", "secret", "generic"]:
        log("kubectl " + words)
        print("kind: Secret\nmetadata:\n  name: " + rest[3] + "\n# " + words)
    elif rest[:2] == ["get", "deploy"] and "containers[0].args" in words:
        print(read("proxy-args", '["--http-address=0.0.0.0:4180", "--cookie-refresh=4m", "--cookie-expire=12h"]'))
    elif rest[:2] == ["get", "deploy"] and "spec.replicas" in words:
        print("1")
    elif rest[:2] == ["get", "pod"] and "status.phase" in words:
        print(read("phase-" + rest[2], "Succeeded").strip())
    elif rest[:2] == ["get", "pod"]:
        pass
    elif rest[:1] == ["logs"]:
        print(read("log-" + rest[1], "the move's own words: keys and counts"))
    else:
        log("kubectl " + words)
'''

# up.sh: its arguments in the log, and the old issuer that rename-realm.sh gives a check of it.
UP = r'''#!/bin/bash
echo "up.sh${*:+ $*}${AUDIOCOOL_KIND_RENAMING_FROM:+ (renaming from $AUDIOCOOL_KIND_RENAMING_FROM)}" >> "$FAKE_BIN/calls.log"
if [ "${1:-}" = --check ]; then
  [ ! -f "$FAKE_BIN/up-check-fails" ] || { echo "up.sh would refuse these arguments: a made-up reason" >&2; exit 1; }
else
  [ ! -f "$FAKE_BIN/up-fails" ]
fi
'''


@pytest.fixture
def kc():
    fake = FakeKeycloak("the-admins-password")
    fake.realm["realm"] = "demo"
    yield fake
    fake.server.shutdown()


class Kept:
    """A copy of deploy/kind with up.sh a fake (``real_up``: up.sh's own, for what its check
    refuses), the fakes on PATH, a state folder with the kept instance's secrets and a kept folder
    made under the realm demo of ``kc``'s port."""

    def __init__(self, tmp: Path, kc: FakeKeycloak, real_up: bool = False):
        self.tmp, self.kc = tmp, kc
        self.port = kc.url.rsplit(":", 1)[1]
        self.kind = tmp / "repo" / "deploy" / "kind"
        shutil.copytree(KIND, self.kind)
        if real_up:
            shutil.copytree(DEPLOY / "keycloak", tmp / "repo" / "deploy" / "keycloak")   # (the theme it checks)
        else:
            (self.kind / "up.sh").write_text(UP)
        self.bin = tmp / "bin"
        self.bin.mkdir()
        for tool in ("docker", "kind", "kubectl", "helm", "sleep"):
            (self.bin / tool).write_text(f"#!{sys.executable}\n{FAKE}")
            (self.bin / tool).chmod(0o755)
        self.state = tmp / "state"
        self.state.mkdir()
        (self.state / "kubeconfig").write_text("")
        (self.state / "keycloak-admin").write_text("the-admins-password")
        for name in SECRETS:
            (self.state / name).write_text("s" * 32)
        self.keep = tmp / "keep"
        self.keep.mkdir()
        (self.keep / "cluster-name").write_text("audiocool-kind\n")
        self.old = f"http://keycloak.audiocool.test:{self.port}/realms/demo"
        self.new = f"http://keycloak.audiocool.test:{self.port}/realms/audiocool"
        (self.keep / "issuer").write_text(self.old + "\n")
        (self.bin / "keep").write_text(str(self.keep))
        # Keycloak's asks in the same log as the tools', so that their order can be seen.
        log, asked = self.bin / "calls.log", kc.asked

        class Asked(list):
            def append(self, item):
                super().append(item)
                asked.append(item)
                if not item.startswith(("GET", "POST /realms/master")):
                    with open(log, "a") as f:
                        f.write(f"keycloak {item}\n")

        kc.asked = Asked()

    def env(self, **env: str) -> dict[str, str]:
        base = {k: v for k, v in os.environ.items() if not k.startswith(("AUDIOCOOL_", "KUBECONFIG", "DOCKER_", "KIND"))}
        return {**base, "PATH": f"{self.bin}:{os.environ['PATH']}", "FAKE_BIN": str(self.bin), "KIND": str(self.bin / "kind"),
                "AUDIOCOOL_KIND_STATE": str(self.state), "AUDIOCOOL_KIND_KEYCLOAK_PORT": self.port,
                "AUDIOCOOL_IMAGE": "audiocool-desktop:test-cpu", **env}

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(self.kind / "rename-realm.sh"), *args], env=self.env(**env), capture_output=True, text=True, timeout=120)

    def start(self, *args: str, **env: str) -> subprocess.Popen:
        """rename-realm.sh started, to be stopped while it runs."""
        return subprocess.Popen(["bash", str(self.kind / "rename-realm.sh"), *args], env=self.env(**env),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def calls(self) -> list[str]:
        path = self.bin / "calls.log"
        return path.read_text().splitlines() if path.exists() else []

    def applied(self, name: str) -> list[dict]:
        found = [yaml.safe_load(p.read_text()) for p in sorted(self.bin.glob("applied-*.yaml"))]
        return [d for d in found if d and d.get("kind") == "Pod" and d["metadata"]["name"] == name]

    def renames(self) -> list[str]:
        return [a for a in self.kc.asked if a == "PUT /admin/realms/demo"]


@pytest.fixture
def kept(tmp_path, kc):
    return Kept(tmp_path, kc)


def at(calls: list[str], prefix: str, exact: bool = False) -> int:
    found = [i for i, c in enumerate(calls) if (c == prefix if exact else c.startswith(prefix))]
    assert found, (prefix, calls)
    return found[0]


def ups(calls: list[str]) -> list[str]:
    """The runs of up.sh among ``calls``, its checks left out."""
    return [c for c in calls if c.split(" ", 1)[0] == "up.sh" and not c.startswith("up.sh --check")]


# ---------------------------------------------------------------------------------------------
# The realm's name


def test_the_realm_is_called_audiocool_in_everything_that_makes_or_names_it():
    realm = json.loads((KIND / "realm.json").read_text())
    assert realm["realm"] == "audiocool"
    env = (KIND / "env.sh").read_text()
    assert re.search(r"^REALM=audiocool$", env, re.M) and 'ISSUER="http://$KEYCLOAK_HOST:$KEYCLOAK_PORT/realms/$REALM"' in env
    # Keycloak's import file is named by the realm; the chart is given its issuer and keys by it.
    up = (KIND / "up.sh").read_text()
    assert '--from-file="$REALM-realm.json"="$STATE/realm.json"' in up and not re.search(r"\bdemo\b", up)
    values = yaml.safe_load((KIND / "values.yaml").read_text())
    assert values["auth"]["oidc"]["issuerUrl"].endswith("/realms/audiocool")
    assert "/realms/audiocool/protocol/openid-connect/certs" in values["auth"]["oidc"]["jwksUrl"]
    assert 'p.add_argument("--realm", default="audiocool")' in (KIND / "login.py").read_text()
    # The old name is said only where the rename is.
    for path in [*KIND.iterdir(), *CHART.rglob("*")]:
        if path.is_file() and path.suffix in (".sh", ".py", ".yaml", ".json", ".md", ".tpl", ".txt"):
            text = path.read_text()
            assert "realms/demo" not in text and "demo-realm" not in text, path
            if path.parent == KIND and path.name not in ("env.sh", "rename-realm.sh", "login.py", "login.sh"):
                assert not re.search(r"\bdemo\b", text), path


def test_the_realm_file_given_straight_after_the_rename_is_the_one_up_sh_gives():
    # (A Keycloak that starts between the rename and up.sh imports what up.sh would have given it:
    # a change to how up.sh fills the realm's file, or names it, is one to rename-realm.sh's too.)
    def lines(script: str) -> list[str]:
        text = (KIND / script).read_text()
        return [line.strip() for line in text.splitlines()
                if not line.lstrip().startswith("#") and ("fill-realm.py" in line or "secret generic keycloak-realm" in line)]

    assert len(lines("up.sh")) == 2 and lines("rename-realm.sh") == lines("up.sh")


# ---------------------------------------------------------------------------------------------
# login.py rename, against Keycloak's admin API


def rename(kc: FakeKeycloak, tmp: Path, *args: str) -> subprocess.CompletedProcess:
    (tmp / "state").mkdir(exist_ok=True)
    (tmp / "state" / "keycloak-admin").write_text("the-admins-password")
    return subprocess.run([sys.executable, "-I", "-B", str(KIND / "login.py"), "--state", str(tmp / "state"), "--keycloak", kc.url,
                           "rename", "--from", "demo", *args], capture_output=True, text=True, timeout=60)


def test_rename_gives_the_realm_its_new_name_and_keeps_everything_in_it(tmp_path, kc):
    uid = kc.add("kim")
    before = {k: v for k, v in kc.realm.items() if k != "realm"}
    done = rename(kc, tmp_path)
    assert done.returncode == 0, done.stderr
    # Only the name is sent: Keycloak keeps the rest of the realm as it is.
    assert kc.realm_puts == [{"realm": "audiocool"}]
    assert kc.realm["realm"] == "audiocool" and {k: v for k, v in kc.realm.items() if k != "realm"} == before
    assert list(kc.users) == [uid] and kc.member[uid] == {"g-users"}
    assert "Renamed the realm demo to audiocool" in done.stdout and kc.realm["id"] in done.stdout
    # Again, as a run of rename-realm.sh that stopped after it: nothing more is done.
    again = rename(kc, tmp_path)
    assert again.returncode == 0 and "already" in again.stdout and len(kc.realm_puts) == 1


def test_rename_check_says_what_it_would_do_by_its_exit_status_and_changes_nothing(tmp_path, kc):
    done = rename(kc, tmp_path, "--check")
    assert done.returncode == 0 and "is to be renamed audiocool" in done.stdout and kc.realm_puts == []
    assert rename(kc, tmp_path).returncode == 0
    assert rename(kc, tmp_path, "--check").returncode == 3 and len(kc.realm_puts) == 1


@pytest.mark.parametrize("there", ["both", "neither"])
def test_rename_refuses_a_keycloak_with_both_realms_or_neither(tmp_path, kc, there):
    if there == "both":
        kc.realm["realm"] = "audiocool"
        kc.other_realms["demo"] = {"id": "r-other", "realm": "demo"}
    else:
        kc.realm["realm"] = "elsewhere"
    for args in ((), ("--check",)):
        done = rename(kc, tmp_path, *args)
        assert done.returncode == 1 and ("too: nothing renamed" if there == "both" else "neither") in done.stderr
    assert kc.realm_puts == []


def test_rename_says_so_when_keycloak_doesnt_keep_it(tmp_path, kc):
    kc.keeps_realm_puts = False
    done = rename(kc, tmp_path)
    assert done.returncode == 1 and "doesn't have it so" in done.stderr


def test_rename_takes_only_a_realms_name(tmp_path, kc):
    (tmp_path / "keycloak-admin").write_text("the-admins-password")
    done = subprocess.run([sys.executable, "-I", "-B", str(KIND / "login.py"), "--state", str(tmp_path), "--keycloak", kc.url,
                           "rename", "--from", "de/mo"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 1 and "isn't a realm's name" in done.stderr and kc.realm_puts == []


# ---------------------------------------------------------------------------------------------
# rename-realm.sh


def test_check_says_what_it_would_do_and_changes_nothing(kept):
    done = kept.run("--check")
    assert done.returncode == 0, done.stderr
    calls = kept.calls()
    assert not [c for c in calls if " scale " in c or "create secret" in c] and ups(calls) == [], calls
    # up.sh was asked what it would refuse, told of the old issuer the kept folder is under still.
    assert f"up.sh --check (renaming from {kept.old})" in calls
    assert kept.renames() == [] and kept.kc.realm["realm"] == "demo"
    assert (kept.keep / "issuer").read_text() == kept.old + "\n"
    # The move was made as a dry run only, in its pod, and what it said is passed on.
    assert [c for c in calls if c.startswith("kubectl apply")] == ["kubectl apply audiocool-reissue-dry-run --dry-run"]
    assert "the move's own words" in done.stdout and "is to be renamed audiocool" in done.stdout
    assert "for 240 s at least" in done.stdout


def test_a_run_renames_the_realm_moves_every_space_and_brings_the_instance_back_in_that_order(kept):
    done = kept.run("--gpu")
    assert done.returncode == 0, done.stderr + done.stdout
    calls = kept.calls()
    # up.sh's check of the arguments given; the image into the node; the dry run; the proxy, then
    # the server stopped; the realm renamed and its file named anew at once; the move; the wait
    # for the proxy's cookies; up.sh with the arguments given.
    order = [at(calls, f"up.sh --check --gpu (renaming from {kept.old})", exact=True),
             at(calls, "kind load docker-image"),
             at(calls, "kubectl apply audiocool-reissue-dry-run"),
             at(calls, "kubectl scale deploy audiocool-oauth2-proxy --replicas=0"),
             at(calls, "kubectl scale deploy audiocool --replicas=0"),
             at(calls, "keycloak PUT /admin/realms/demo"),
             at(calls, "kubectl create secret generic keycloak-realm --from-file=audiocool-realm.json="),
             at(calls, "kubectl apply audiocool-reissue", exact=True),
             next(i for i, c in enumerate(calls) if c.startswith("sleep ") and int(c.split()[1]) > 2),
             at(calls, "up.sh --gpu", exact=True)]
    assert order == sorted(order), calls
    assert ups(calls) == ["up.sh --gpu"]
    assert [c for c in calls if c.startswith("kubectl apply audiocool-reissue")] == [
        "kubectl apply audiocool-reissue-dry-run --dry-run", "kubectl apply audiocool-reissue"]
    assert kept.renames() == ["PUT /admin/realms/demo"] and kept.kc.realm["realm"] == "audiocool"
    assert (kept.keep / "issuer").read_text() == kept.new + "\n"
    assert not (kept.state / "rename-realm.stopped").exists()
    # Nothing scaled back by hand: up.sh's chart has the replicas.
    assert not [c for c in calls if "--replicas=1" in c]
    # The proxy waited its cookie refresh (4 minutes) and a little more.
    (wait,) = [int(c.split()[1]) for c in calls if c.startswith("sleep ") and int(c.split()[1]) > 2]
    assert 240 < wait <= 255
    assert "Renamed: the realm is audiocool" in done.stdout


def test_the_moves_pod_is_the_servers_image_and_volumes_as_the_restricted_standard_has_it(kept):
    assert kept.run().returncode == 0
    (pod,) = kept.applied("audiocool-reissue")
    (dry,) = kept.applied("audiocool-reissue-dry-run")
    spec = pod["spec"]
    assert pod["metadata"]["namespace"] == "audiocool" and spec["restartPolicy"] == "Never"
    assert spec["automountServiceAccountToken"] is False and spec["enableServiceLinks"] is False
    assert spec["securityContext"] == {"runAsNonRoot": True, "runAsUser": 10001, "runAsGroup": 10001, "seccompProfile": {"type": "RuntimeDefault"}}
    (c,) = spec["containers"]
    assert c["image"] == "audiocool-desktop:test-cpu" and c["imagePullPolicy"] == "Never"
    assert c["securityContext"] == {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}}
    assert c["command"] == ["python", "-m", "audiocool_desktop.spaces", "reissue"]
    assert c["args"] == ["--from", kept.old, "--to", kept.new, "--home", "/settings", "--library", "/library"]
    assert dry["spec"]["containers"][0]["args"] == c["args"] + ["--dry-run"]
    assert {v["name"]: v["persistentVolumeClaim"]["claimName"] for v in spec["volumes"]} == {
        "settings": "audiocool-kept-settings", "library": "audiocool-kept-library"}


def test_without_an_image_named_up_sh_s_own_is_taken(kept):
    assert kept.run("--gpu", AUDIOCOOL_IMAGE="").returncode == 0
    assert kept.applied("audiocool-reissue")[0]["spec"]["containers"][0]["image"] == "audiocool-desktop:1.1.0-cuda"
    assert "kind load docker-image audiocool-desktop:1.1.0-cuda --name audiocool-kind" in kept.calls()


def test_a_move_that_fails_after_the_rename_leaves_the_instance_stopped_and_the_next_run_finishes_it(kept):
    (kept.bin / "phase-audiocool-reissue").write_text("Failed")
    (kept.bin / "log-audiocool-reissue").write_text("Can't move the spaces: a made-up reason")
    done = kept.run()
    assert done.returncode != 0
    assert "Can't move the spaces: a made-up reason" in done.stdout and "stay stopped" in done.stderr
    assert kept.kc.realm["realm"] == "audiocool" and (kept.keep / "issuer").read_text() == kept.old + "\n"
    assert not [c for c in kept.calls() if "--replicas=1" in c] and ups(kept.calls()) == []
    # Put right, it is run again: the realm isn't renamed twice, and the rest is done.
    (kept.bin / "phase-audiocool-reissue").unlink()
    again = kept.run()
    assert again.returncode == 0, again.stderr
    assert kept.renames() == ["PUT /admin/realms/demo"] and (kept.keep / "issuer").read_text() == kept.new + "\n"
    assert kept.calls()[-1] == "up.sh"


def test_a_failure_before_the_rename_starts_the_proxy_and_the_server_again(kept):
    kept.kc.keeps_realm_puts = False  # (Keycloak says yes, and doesn't rename it)
    done = kept.run()
    assert done.returncode != 0 and "Nothing was renamed or moved" in done.stderr
    calls = kept.calls()
    assert at(calls, "kubectl scale deploy audiocool --replicas=0") < at(calls, "kubectl scale deploy audiocool --replicas=1")
    assert at(calls, "kubectl scale deploy audiocool-oauth2-proxy --replicas=0") < at(calls, "kubectl scale deploy audiocool-oauth2-proxy --replicas=1")
    assert kept.applied("audiocool-reissue") == [] and (kept.keep / "issuer").read_text() == kept.old + "\n"


def test_a_dry_run_that_is_refused_stops_it_before_anything_is_stopped(kept):
    (kept.bin / "phase-audiocool-reissue-dry-run").write_text("Failed")
    (kept.bin / "log-audiocool-reissue-dry-run").write_text("Can't move the spaces: a space is at the new key already")
    done = kept.run()
    assert done.returncode != 0 and "a space is at the new key already" in done.stdout
    assert not [c for c in kept.calls() if " scale " in c] and kept.renames() == []


def test_up_failing_at_the_end_is_finished_by_the_next_run(kept):
    (kept.bin / "up-fails").write_text("")
    done = kept.run()
    assert done.returncode != 0 and "up.sh didn't bring the instance back" in done.stderr
    assert (kept.keep / "issuer").read_text() == kept.new + "\n" and (kept.state / "rename-realm.stopped").exists()
    # The next run, under the new issuer now: what is left of the wait, and up.sh.
    (kept.bin / "up-fails").unlink()
    (kept.state / "rename-realm.stopped").write_text(f"{int(time.time()) - 100}\n")
    assert "up.sh is left" in kept.run("--check").stdout or "what is left is up.sh" in kept.run("--check").stdout
    again = kept.run()
    assert again.returncode == 0, again.stderr
    waits = [int(c.split()[1]) for c in kept.calls() if c.startswith("sleep ")]
    assert 140 <= waits[-1] <= 155 and kept.calls()[-1] == "up.sh" and not (kept.state / "rename-realm.stopped").exists()
    assert kept.renames() == ["PUT /admin/realms/demo"]
    # (What up.sh would refuse was asked of it again first, under the new issuer.)
    assert "up.sh --check" in kept.calls()


@pytest.mark.parametrize("given, wait", [('["--cookie-refresh=90s"]', 105), ('["--cookie-refresh=1m30s"]', 105),
                                         ('["--cookie-refresh=1h"]', 3615), ('["--http-address=0.0.0.0:4180"]', None)])
def test_the_wait_is_the_proxys_own_cookie_refresh(kept, given, wait):
    (kept.bin / "proxy-args").write_text(given)
    done = kept.run()
    assert done.returncode == 0, done.stderr
    waits = [int(c.split()[1]) for c in kept.calls() if c.startswith("sleep ") and int(c.split()[1]) > 2]
    if wait is None:
        assert waits == [] and "renews no cookie" in done.stderr
    else:
        assert len(waits) == 1 and wait - 15 < waits[0] <= wait


def test_only_a_kept_instance_of_the_same_keycloak_is_renamed(kept):
    # Already under the new issuer: nothing to do.
    (kept.keep / "issuer").write_text(kept.new + "\n")
    done = kept.run()
    assert done.returncode == 0 and "nothing to rename" in done.stdout and kept.calls() == []
    # Another Keycloak's port.
    (kept.keep / "issuer").write_text("http://keycloak.audiocool.test:1/realms/demo\n")
    done = kept.run()
    assert done.returncode == 1 and "isn't a realm of" in done.stderr
    # A test cluster, made without a kept folder.
    (kept.bin / "keep").write_text("")
    done = kept.run()
    assert done.returncode == 1 and "isn't an instance people keep" in done.stderr
    assert kept.renames() == [] and not [c for c in kept.calls() if " scale " in c]


def test_a_checkout_changed_while_it_runs_doesnt_change_the_run(kept):
    # bash reads a script as it goes: the file changed during the wait for the proxy's cookies
    # had a run go on from the middle of a line of it, which ended it before up.sh ran.
    (kept.bin / "edit-during-sleep").write_text(str(kept.kind / "rename-realm.sh"))
    done = kept.run()
    assert done.returncode == 0, done.stderr
    assert "command not found" not in done.stderr and kept.calls()[-1] == "up.sh"
    assert "an edit made while it ran" in (kept.kind / "rename-realm.sh").read_text()


def test_check_asks_up_sh_of_the_arguments_given_and_changes_nothing(kept):
    done = kept.run("--check", "--gpu", "-f", "values-of-its-own.yaml", AUDIOCOOL_IMAGE="")
    assert done.returncode == 0, done.stderr
    calls = kept.calls()
    assert f"up.sh --check --gpu -f values-of-its-own.yaml (renaming from {kept.old})" in calls
    # The dry run is made in the image those arguments give up.sh; nothing is stopped.
    assert kept.applied("audiocool-reissue-dry-run")[0]["spec"]["containers"][0]["image"] == "audiocool-desktop:1.1.0-cuda"
    assert not [c for c in calls if " scale " in c] and ups(calls) == [] and kept.renames() == []


def test_what_up_sh_would_refuse_stops_it_before_anything_is_stopped(kept):
    # (Sign-up domains up.sh can't take, say, or --gpu where docker gives containers no GPUs:
    # up.sh refused them only at the end, after the rename, and the instance stayed down until
    # they were put right.)
    (kept.bin / "up-check-fails").write_text("")
    for args in (("--gpu",), ("--check", "--gpu")):
        done = kept.run(*args)
        assert done.returncode == 1 and "up.sh would refuse these arguments: a made-up reason" in done.stderr
    calls = kept.calls()
    assert calls.count(f"up.sh --check --gpu (renaming from {kept.old})") == 2
    assert not [c for c in calls if " scale " in c or c.startswith(("kind load", "kubectl apply", "kubectl create"))], calls
    assert kept.renames() == [] and kept.kc.realm["realm"] == "demo" and (kept.keep / "issuer").read_text() == kept.old + "\n"
    assert not (kept.state / "rename-realm.stopped").exists()


@pytest.mark.parametrize("args, env, says", [
    (("--gpu",), {}, "doesn't give containers GPUs"),
    ((), {"AUDIOCOOL_KIND_SIGNUP_DOMAINS": "example.com,*.example.org"}, "'*.example.org' isn't a domain")], ids=["gpu", "domains"])
def test_what_up_sh_itself_refuses_stops_it_before_anything_is_stopped(tmp_path, kc, args, env, says):
    # The review's two cases, with up.sh's own check: --gpu where docker gives containers no GPUs,
    # and sign-up domains that login.sh signup can't take.
    kept = Kept(tmp_path, kc, real_up=True)
    done = kept.run(*args, **env)
    assert done.returncode == 1 and says in done.stderr, done.stderr
    assert not [c for c in kept.calls() if " scale " in c or c.startswith(("kind load", "kubectl apply", "kubectl create"))], kept.calls()
    assert kept.renames() == [] and kept.kc.realm["realm"] == "demo" and (kept.keep / "issuer").read_text() == kept.old + "\n"


def test_a_rename_whose_answer_is_lost_leaves_the_instance_stopped_and_the_next_run_finishes_it(kept):
    # Keycloak renames the realm, and its answer is lost (or comes later than login.py waits):
    # taken for a rename not made, the proxy and the server were started again under the old
    # issuer, which nobody could sign in to any more, with "Nothing was renamed".
    kept.kc.drops_answer_to = {"PUT /admin/realms/demo"}
    done = kept.run()
    assert done.returncode != 0 and kept.kc.realm["realm"] == "audiocool"
    assert "The realm is renamed, and the proxy and the server stay stopped" in done.stderr
    assert "Nothing was renamed" not in done.stderr
    calls = kept.calls()
    assert not [c for c in calls if "--replicas=1" in c] and ups(calls) == [] and kept.applied("audiocool-reissue") == []
    assert (kept.keep / "issuer").read_text() == kept.old + "\n" and (kept.state / "rename-realm.stopped").exists()
    # Run again, it finds the realm renamed, doesn't rename it twice, and does the rest.
    kept.kc.drops_answer_to = set()
    again = kept.run()
    assert again.returncode == 0, again.stderr
    assert kept.renames() == ["PUT /admin/realms/demo"] and (kept.keep / "issuer").read_text() == kept.new + "\n"
    assert ups(kept.calls()) == ["up.sh"] and not (kept.state / "rename-realm.stopped").exists()


def test_a_keycloak_that_cant_be_asked_after_the_rename_leaves_the_instance_stopped(kept):
    # Keycloak renamed the realm and was gone before it answered: whether it did can't be told,
    # so nothing is started again; once Keycloak answers, the next run asks it and finishes.
    kept.kc.gone_after = "PUT /admin/realms/demo"
    done = kept.run()
    assert done.returncode != 0 and "couldn't be asked whether the realm demo was renamed" in done.stderr
    assert "Nothing was renamed" not in done.stderr
    assert not [c for c in kept.calls() if "--replicas=1" in c] and ups(kept.calls()) == []
    kept.kc.gone_after, kept.kc.gone = None, False
    again = kept.run()
    assert again.returncode == 0, again.stderr
    assert kept.renames() == ["PUT /admin/realms/demo"] and kept.kc.realm["realm"] == "audiocool"
    assert (kept.keep / "issuer").read_text() == kept.new + "\n" and ups(kept.calls()) == ["up.sh"]


@pytest.mark.parametrize("stop, status", [(signal.SIGINT, 130), (signal.SIGTERM, 143)], ids=["INT", "TERM"])
def test_a_run_stopped_while_keycloak_renames_the_realm_leaves_the_instance_stopped(kept, stop, status):
    # (Stopped while login.py waited for Keycloak's answer to the rename, the run took the realm
    # for not renamed, and started the proxy and the server again under the old issuer.)
    kept.kc.holds_answer_to = {"PUT /admin/realms/demo"}
    run = kept.start()
    deadline = time.monotonic() + 60
    while "keycloak PUT /admin/realms/demo" not in kept.calls():
        assert run.poll() is None and time.monotonic() < deadline, run.communicate()
        time.sleep(0.05)
    run.send_signal(stop)
    kept.kc.release.set()
    _, err = run.communicate(timeout=120)
    assert run.returncode == status and kept.kc.realm["realm"] == "audiocool"
    assert "stay stopped" in err and "Nothing was renamed" not in err
    assert not [c for c in kept.calls() if "--replicas=1" in c] and ups(kept.calls()) == []
    again = kept.run()
    assert again.returncode == 0, again.stderr
    assert kept.renames() == ["PUT /admin/realms/demo"] and (kept.keep / "issuer").read_text() == kept.new + "\n"


# ---------------------------------------------------------------------------------------------
# up.sh --check, which rename-realm.sh runs before it stops anything, against test_kind_kept.py's
# fakes (a docker that gives containers no GPUs) and test_kind_gpus_kept.py's (one that does)

# What up.sh makes or changes a cluster with.
MADE = ("kind create", "helm", "kubectl --context", "docker exec", "docker run")


def test_up_check_makes_nothing_and_says_so(tmp_path):
    keep = tmp_path / "keep"   # (a kept instance's first run: its folder isn't there yet)
    bin_ = kind_kept.fakes(tmp_path)
    done = kind_kept.run("up.sh", tmp_path, bin_, "--check", AUDIOCOOL_KIND_KEEP=str(keep), AUDIOCOOL_IMAGE="audiocool-desktop:x-cpu",
                         AUDIOCOOL_KIND_SIGNUP_DOMAINS="example.com, example.org")
    assert done.returncode == 0 and "nothing was changed" in done.stdout, done.stderr
    assert not keep.exists() and [p.name for p in (tmp_path / "state").iterdir()] == ["kubeconfig"]
    assert not [c for c in kind_kept.calls(bin_) if c.startswith(MADE)]


@pytest.mark.parametrize("args", [("--check",), ()], ids=["check", "run"])
def test_sign_up_domains_it_cant_take_stop_up_sh_before_it_makes_anything(tmp_path, args):
    # (login.sh signup refused them only once Keycloak was up: a cluster left half made, or an
    # instance that rename-realm.sh had stopped left down until they were put right.)
    bin_ = kind_kept.fakes(tmp_path)
    done = kind_kept.run("up.sh", tmp_path, bin_, *args, AUDIOCOOL_IMAGE="audiocool-desktop:x-cpu",
                         AUDIOCOOL_KIND_SIGNUP_DOMAINS="example.com,*.example.org")
    assert done.returncode == 1 and "'*.example.org' isn't a domain" in done.stderr and "AUDIOCOOL_KIND_SIGNUP_DOMAINS" in done.stderr
    assert not [c for c in kind_kept.calls(bin_) if c.startswith(MADE)]
    assert [p.name for p in (tmp_path / "state").iterdir()] == ["kubeconfig"]


def test_up_check_takes_the_kept_folder_under_the_old_realm_only_from_rename_realm(tmp_path):
    keep = tmp_path / "keep"
    keep.mkdir()
    (keep / "cluster-name").write_text("audiocool-kind\n")
    old = "http://keycloak.audiocool.test:28481/realms/demo"
    (keep / "issuer").write_text(old + "\n")
    bin_ = kind_kept.fakes(tmp_path)
    kind_kept.secrets_in(tmp_path / "state")
    state = sorted(p.name for p in (tmp_path / "state").iterdir())

    def up(*args: str, **env: str) -> subprocess.CompletedProcess:
        return kind_kept.run("up.sh", tmp_path, bin_, *args, AUDIOCOOL_KIND_KEEP=str(keep), AUDIOCOOL_IMAGE="audiocool-desktop:x-cpu", **env)

    refused = up("--check")
    assert refused.returncode == 1 and "rename-realm.sh" in refused.stderr
    done = up("--check", AUDIOCOOL_KIND_RENAMING_FROM=old)
    assert done.returncode == 0 and "nothing was changed" in done.stdout, done.stderr
    # up.sh itself is still refused it: the folder is under the old realm until the move.
    refused = up(AUDIOCOOL_KIND_RENAMING_FROM=old)
    assert refused.returncode == 1 and "rename-realm.sh" in refused.stderr
    assert (keep / "issuer").read_text() == old + "\n" and sorted(p.name for p in keep.iterdir()) == ["cluster-name", "issuer"]
    assert sorted(p.name for p in (tmp_path / "state").iterdir()) == state
    assert not [c for c in kind_kept.calls(bin_) if c.startswith(MADE)]


NVIDIA_TOOLKIT = ("/usr/bin/nvidia-container-runtime", "/usr/bin/nvidia-cdi-hook", "/usr/bin/nvidia-ctk")


@pytest.mark.skipif(not all(os.access(f, os.X_OK) for f in NVIDIA_TOOLKIT), reason="up.sh --gpu looks for the NVIDIA Container Toolkit's files")
def test_up_check_with_gpu_says_what_up_sh_would_refuse_of_the_gpus_and_makes_nothing(tmp_path):
    bin_ = gpus_kept.fakes(tmp_path, clusters=("audiocool-kind",), nodes=("audiocool-kind",))
    gpus_kept.made_with(tmp_path, bin_, "0")
    spec = tmp_path / "docker-gpu" / "cdi" / "nvidia.yaml"   # (the one docker gives containers their GPUs from)
    spec.parent.mkdir(parents=True)
    spec.write_text("as host-setup.sh made it\n")

    def up(gpus: str) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(KIND / "up.sh"), "--check", "--gpu"], capture_output=True, text=True, timeout=120,
                              env=gpus_kept.env_for(tmp_path, bin_, AUDIOCOOL_IMAGE="audiocool-desktop:x-cuda", AUDIOCOOL_KIND_GPUS=gpus))

    refused = up("3")
    assert refused.returncode == 1 and "was made with the GPUs 0, not 3" in refused.stderr
    done = up("0")
    assert done.returncode == 0 and "nothing was changed" in done.stdout, done.stderr
    # The spec was made again only to see that it can be, beside the one docker reads, and deleted.
    made = [c for c in gpus_kept.calls(bin_) if c.startswith("nvidia-ctk")]
    assert made and all(c.endswith(f"--output={tmp_path}/docker-gpu/nvidia.check.yaml") for c in made), made
    assert spec.read_text() == "as host-setup.sh made it\n" and [p.name for p in spec.parent.parent.iterdir()] == ["cdi"]
    assert not [c for c in gpus_kept.calls(bin_) if c.startswith(MADE)]
    assert sorted(p.name for p in (tmp_path / "state").iterdir()) == ["cluster.yaml", "kubeconfig"]
