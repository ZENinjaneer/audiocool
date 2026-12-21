"""The kind cluster as an instance people keep (AUDIOCOOL_KIND_KEEP): its library, settings,
models and Keycloak's data in folders that outlive the cluster, no login with a known password,
and login.sh's logins with one-time passwords. Against a docker, kind, kubectl and helm of the
tests' own, and a Keycloak admin API of the tests' own; nothing here needs a cluster.

    desktop/.venv/bin/python -m pytest -p no:cacheprovider deploy/tests/test_kind_kept.py
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import shutil

import pytest

yaml = pytest.importorskip("yaml")

KIND = Path(__file__).resolve().parents[1] / "kind"
# login.sh runs login.py with the machine's own python3, which may be older than this one.
PYTHONS = [sys.executable] + [p for p in {shutil.which("python3"), "/usr/bin/python3"} if p and Path(p).exists()]
SECRETS = ("client-secret", "cookie-secret", "keycloak-admin", "ada-password", "grace-password", "mallory-password")

# The fakes write down what they were asked (calls.log). docker inspect of a node in the file
# "nodes" answers with the mounts in the file "mounts" (a source and destination a line); kind
# lists the clusters of the file "clusters"; kubectl apply stops up.sh (exit 7) once it gets as
# far as the cluster's first object, unless the file "apply-ok" is there.
FAKE = r'''
import sys
from pathlib import Path
here = Path(__file__).resolve().parent
tool, args = Path(sys.argv[0]).name, sys.argv[1:]
with open(here / "calls.log", "a") as log:
    log.write(tool + " " + " ".join(args) + "\n")
line = " ".join(args)
def listed(name):
    path = here / name
    return path.read_text().split() if path.exists() else []
if tool == "kind":
    if args[:1] == ["version"]: print("kind v0.33.0 go1.25 linux/amd64")
    elif args[:2] == ["get", "clusters"]: print("\n".join(listed("clusters")))
elif tool == "docker":
    if "SecurityOptions" in line: print('["name=rootless"]')
    elif args[:1] == ["image"]:
        if (here / "no-image").exists(): sys.exit(1)   # (the image isn't built)
        print("sha256:0")
    elif args[:1] == ["inspect"]:
        if not any(a.removesuffix("-control-plane") in listed("nodes") for a in args if a.endswith("-control-plane")):
            sys.exit(1)
        if "/audiocool-kept" in line:
            for pair in (here / "mounts").read_text().splitlines() if (here / "mounts").exists() else []:
                source, dest = pair.split()
                if dest == "/audiocool-kept": print(source)
        else:
            print("running")
elif tool == "curl":
    sys.exit(9)   # (nothing from the internet)
elif tool == "kubectl":
    if "current-context" in line: print("kind-audiocool-kind")
    elif "config view" in line: print("https://127.0.0.1:6443")
    elif args[:1] == ["--context"] and "apply" in args and not (here / "apply-ok").exists():
        sys.exit(7)
'''


def fakes(tmp: Path, clusters: tuple[str, ...] = (), nodes: tuple[str, ...] = (), mounts: str = "") -> Path:
    bin_ = tmp / "bin"
    bin_.mkdir()
    for tool in ("docker", "kind", "kubectl", "helm", "nvidia-smi", "nvidia-ctk", "curl"):
        (bin_ / tool).write_text(f"#!{sys.executable}\n{FAKE}")
        (bin_ / tool).chmod(0o755)
    (bin_ / "clusters").write_text("\n".join(clusters))
    (bin_ / "nodes").write_text("\n".join(nodes))
    (bin_ / "mounts").write_text(mounts)
    (tmp / "state").mkdir(exist_ok=True)
    (tmp / "state" / "kubeconfig").write_text("")
    return bin_


def env_for(tmp: Path, bin_: Path | None = None, **more: str) -> dict:
    return {**{k: v for k, v in os.environ.items() if not k.startswith(("AUDIOCOOL_", "KUBECONFIG", "DOCKER_", "KIND"))},
            "AUDIOCOOL_KIND_STATE": str(tmp / "state"), "AUDIOCOOL_DOCKER_GPU_DIR": str(tmp / "docker-gpu"),
            "KIND": str(bin_ / "kind") if bin_ else "/bin/false",
            **({"PATH": f"{bin_}:{os.environ['PATH']}"} if bin_ else {}), **more}


def bash(script: str, tmp: Path, bin_: Path | None = None, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "-c", f'source "{KIND}/env.sh"\n{script}'], env=env_for(tmp, bin_, **env),
                          capture_output=True, text=True, timeout=60)


def run(script: str, tmp: Path, bin_: Path, *args: str, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(KIND / script), *args], env=env_for(tmp, bin_, **env), capture_output=True, text=True, timeout=120)


def calls(bin_: Path) -> list[str]:
    return (bin_ / "calls.log").read_text().splitlines() if (bin_ / "calls.log").exists() else []


def secrets_in(state: Path) -> None:
    state.mkdir(exist_ok=True)
    for name in SECRETS:
        (state / name).write_text("s" * 32)


# ---------------------------------------------------------------------------------------------
# The node's mount and the kept folder's checks


@pytest.mark.parametrize("gpu, node_data", [("0", False), ("1", False), ("0", True), ("1", True)])
def test_the_node_mounts_the_kept_folder(tmp_path, gpu, node_data):
    keep = tmp_path / "keep"
    more = {"AUDIOCOOL_KIND_NODE_DATA": str(tmp_path / "node")} if node_data else {}
    (tmp_path / "state").mkdir()
    done = bash(f'cluster_config {gpu} "$STATE/cluster.yaml"', tmp_path, AUDIOCOOL_KIND_KEEP=str(keep), AUDIOCOOL_KIND_GPUS="0", **more)
    assert done.returncode == 0, done.stderr
    node = yaml.safe_load((tmp_path / "state" / "cluster.yaml").read_text())["nodes"][0]
    mounts = {m["containerPath"]: m["hostPath"] for m in node["extraMounts"]}
    assert mounts["/audiocool-kept"] == str(keep)
    assert ("/var/lib/containerd" in mounts) == node_data and ("/var/run/nvidia-container-devices/0" in mounts) == (gpu == "1")
    # Made, and only its owner's: it holds everybody's meetings.
    assert keep.is_dir() and stat.S_IMODE(keep.stat().st_mode) == 0o700
    # made_keep reads it back from the config the node was made from.
    assert bash("made_keep", tmp_path).stdout.strip() == str(keep)


def test_a_test_cluster_mounts_no_kept_folder(tmp_path):
    (tmp_path / "state").mkdir()
    done = bash('cluster_config 0 "$STATE/cluster.yaml"', tmp_path)
    assert done.returncode == 0, done.stderr
    assert not yaml.safe_load((tmp_path / "state" / "cluster.yaml").read_text())["nodes"][0].get("extraMounts")
    assert bash("made_keep", tmp_path).stdout.strip() == ""


@pytest.mark.parametrize("keep", ["keep", "/a folder/with a space", "/a/b}c"])
def test_the_kept_folder_is_a_plain_absolute_path(tmp_path, keep):
    done = bash('cluster_config 0 "$AUDIOCOOL_KIND_STATE.yaml"', tmp_path, AUDIOCOOL_KIND_KEEP=keep)
    assert done.returncode != 0 and "absolute path" in done.stderr


def test_a_kept_folder_inside_the_nodes_own_data_is_refused(tmp_path):
    # down.sh empties AUDIOCOOL_KIND_NODE_DATA (the node's images, a test cluster's volumes): a
    # kept folder in there would go with them.
    data = tmp_path / "node-data"
    for keep in (data, data / "keep", data / "local-path" / "keep"):
        done = bash("kept_folder_ok", tmp_path, AUDIOCOOL_KIND_KEEP=str(keep), AUDIOCOOL_KIND_NODE_DATA=str(data))
        assert done.returncode == 1 and "which down.sh empties" in done.stderr, keep
    beside = bash("kept_folder_ok", tmp_path, AUDIOCOOL_KIND_KEEP=str(tmp_path / "keep"), AUDIOCOOL_KIND_NODE_DATA=str(data))
    assert beside.returncode == 0, beside.stderr


def test_a_kept_folder_another_cluster_has_is_refused(tmp_path):
    keep = tmp_path / "keep"
    keep.mkdir()
    (keep / "cluster-name").write_text("audiocool-other\n")
    done = bash("kept_folder_ok", tmp_path, AUDIOCOOL_KIND_KEEP=str(keep))
    assert done.returncode == 1 and "of the cluster audiocool-other" in done.stderr


def test_a_kept_folder_made_under_another_issuer_is_refused(tmp_path):
    # Each person's space is keyed by the issuer: another Keycloak port would leave everybody
    # without theirs.
    keep = tmp_path / "keep"
    keep.mkdir()
    secrets_in(tmp_path / "state")
    assert bash("claim_kept", tmp_path, AUDIOCOOL_KIND_KEEP=str(keep)).returncode == 0
    assert (keep / "issuer").read_text() == "http://keycloak.audiocool.test:28481/realms/audiocool\n"
    assert (keep / "cluster-name").read_text() == "audiocool-kind\n"
    assert bash("kept_folder_ok", tmp_path, AUDIOCOOL_KIND_KEEP=str(keep)).returncode == 0
    done = bash("kept_folder_ok", tmp_path, AUDIOCOOL_KIND_KEEP=str(keep), AUDIOCOOL_KIND_KEYCLOAK_PORT="28999")
    assert done.returncode == 1 and "issuer" in done.stderr and "rename-realm.sh" not in done.stderr


def test_a_kept_folder_made_when_the_realm_had_another_name_is_sent_to_rename_realm(tmp_path):
    # The realm was called demo before: a kept instance made then is refused by up.sh, which
    # points at rename-realm.sh, and not at a port or realm it can't be given.
    keep = tmp_path / "keep"
    keep.mkdir()
    secrets_in(tmp_path / "state")
    (keep / "cluster-name").write_text("audiocool-kind\n")
    (keep / "issuer").write_text("http://keycloak.audiocool.test:28481/realms/demo\n")
    done = bash("kept_folder_ok", tmp_path, AUDIOCOOL_KIND_KEEP=str(keep))
    assert done.returncode == 1
    assert "made under the realm demo" in done.stderr and "called audiocool now" in done.stderr and "rename-realm.sh" in done.stderr


@pytest.mark.parametrize("lost", SECRETS)
def test_a_kept_folder_without_the_state_it_was_made_with_is_refused(tmp_path, lost):
    keep = tmp_path / "keep"
    keep.mkdir()
    secrets_in(tmp_path / "state")
    bash("claim_kept", tmp_path, AUDIOCOOL_KIND_KEEP=str(keep))
    (tmp_path / "state" / lost).unlink()
    done = bash("kept_folder_ok", tmp_path, AUDIOCOOL_KIND_KEEP=str(keep))
    assert done.returncode == 1 and lost in done.stderr and "put back the state folder" in done.stderr


def test_a_new_kept_folder_needs_no_state_yet(tmp_path):
    keep = tmp_path / "keep"
    keep.mkdir()
    assert bash("kept_folder_ok", tmp_path, AUDIOCOOL_KIND_KEEP=str(keep)).returncode == 0


# ---------------------------------------------------------------------------------------------
# The volumes, the chart's claims and Keycloak's database


def test_each_kept_folder_is_a_volume_of_its_own_bound_to_its_claim(tmp_path):
    done = bash("kept_volumes", tmp_path, AUDIOCOOL_KIND_KEEP="/data/keep")
    assert done.returncode == 0, done.stderr
    objects = [o for o in yaml.safe_load_all(done.stdout) if o]
    volumes = {o["metadata"]["name"]: o for o in objects if o["kind"] == "PersistentVolume"}
    claims = {(o["metadata"]["namespace"], o["metadata"]["name"]): o for o in objects if o["kind"] == "PersistentVolumeClaim"}
    assert set(volumes) == {f"audiocool-kept-{n}" for n in ("library", "settings", "models", "keycloak")}
    assert set(claims) == {("audiocool", "audiocool-kept-library"), ("audiocool", "audiocool-kept-settings"),
                           ("audiocool", "audiocool-kept-models"), ("keycloak", "keycloak-data")}
    for name, pv in volumes.items():
        spec = pv["spec"]
        # The same folder in the node, whatever cluster is made on it: nothing named by a claim's uid.
        assert spec["hostPath"] == {"path": "/audiocool-kept/" + name.removeprefix("audiocool-kept-"), "type": "Directory"}
        assert spec["persistentVolumeReclaimPolicy"] == "Retain"
        ref = spec["claimRef"]
        claim = claims[(ref["namespace"], ref["name"])]["spec"]
        assert claim["volumeName"] == name and claim["storageClassName"] == spec["storageClassName"] == "audiocool-kept"
        assert claim["resources"]["requests"]["storage"] == spec["capacity"]["storage"]


def test_up_gives_the_chart_the_kept_claims_and_makes_the_folders_as_their_users():
    up = (KIND / "up.sh").read_text()
    assert 'values+=(--set "persistence.$name.existingClaim=$RELEASE-kept-$name")' in up
    # The person gives their email at the first sign-in, unverified (no mail server): the proxy
    # takes it, and goes by groups and the subject alone, as ever.
    keep = up[up.index('if [ -n "$KEEP" ]; then\n  for name in library'):]
    assert keep.index('values+=(--set "oauth2Proxy.extraArgs[1]=--insecure-oidc-allow-unverified-email")') < keep.index("\nfi\n")
    assert "kept_volumes | k apply -f -" in up
    # Made in the node only where they aren't there: one that is, is left as it is.
    assert '[ -d "$1" ] || install -d -o "${2%:*}" -g "${2#*:}" -m "$3" "$1"' in up
    # Once the cluster is there, before Keycloak, whose claim one is, and before the chart.
    assert up.index('"$KIND" create cluster') < up.index("kept_volumes | k apply") < up.index('keycloak_manifest "$realm_sum"') < up.index('h upgrade --install')


def keycloak(tmp: Path, **env: str) -> dict:
    done = bash("keycloak_manifest 0123abcd", tmp, **env)
    assert done.returncode == 0, done.stderr
    (deployment, service) = [o for o in yaml.safe_load_all(done.stdout) if o]
    return deployment


def test_a_test_clusters_keycloak_keeps_its_data_in_the_pod(tmp_path):
    d = keycloak(tmp_path)
    pod = d["spec"]["template"]["spec"]
    assert pod["containers"][0]["args"][0] == "start-dev"
    assert {"name": "data", "emptyDir": {}} in pod["volumes"]
    theme = bash("theme_sum", tmp_path).stdout.strip()
    assert d["spec"]["template"]["metadata"]["annotations"] == {"audiocool.test/realm": "0123abcd", "audiocool.test/theme": theme}


def test_a_kept_instances_keycloak_keeps_its_database_on_the_kept_volume(tmp_path):
    d = keycloak(tmp_path, AUDIOCOOL_KIND_KEEP="/data/keep")
    pod = d["spec"]["template"]["spec"]
    container = pod["containers"][0]
    args = container["args"]
    assert args[0] == "start" and "--db=dev-file" in args and "--http-enabled=true" in args
    # The realm is imported only into a database that hasn't got it (Keycloak's own rule).
    assert "--import-realm" in args and not any(a.startswith("--import-realm=") or "OVERWRITE" in a for a in args)
    assert {"name": "data", "persistentVolumeClaim": {"claimName": "keycloak-data"}} in pod["volumes"]
    assert {"name": "data", "mountPath": "/opt/keycloak/data/h2"} in container["volumeMounts"]
    # One Keycloak at a time on its file database.
    assert d["spec"]["strategy"] == {"type": "Recreate"}
    # Keycloak's user (1000) owns the folder up.sh makes for it.
    assert pod["securityContext"]["runAsUser"] == 1000
    assert bash('kept_claim keycloak', tmp_path).stdout.split()[3] == "1000:0"


# ---------------------------------------------------------------------------------------------
# up.sh and down.sh in a kept instance


def test_a_kept_instance_takes_no_logins_file(tmp_path):
    # Not logins.json's admin (password "password"), nor a file of one's own: no known password.
    bin_ = fakes(tmp_path)
    done = run("up.sh", tmp_path, bin_, AUDIOCOOL_KIND_KEEP=str(tmp_path / "keep"), AUDIOCOOL_KIND_LOGINS=str(KIND / "logins.json"),
               AUDIOCOOL_IMAGE="audiocool-desktop:x-cpu")
    assert done.returncode == 1 and "takes no logins file" in done.stderr and "login.sh" in done.stderr
    assert not (tmp_path / "state" / "client-secret").exists()
    done = bash('resolve_keep && printf "[%s]" "$LOGINS"', tmp_path, bin_, AUDIOCOOL_KIND_KEEP=str(tmp_path / "keep"))
    assert done.returncode == 0 and done.stdout == "[]", done.stderr


def test_up_refuses_a_kept_folder_without_its_state_before_making_any_secret(tmp_path):
    keep = tmp_path / "keep"
    keep.mkdir()
    secrets_in(tmp_path / "state")
    bash("claim_kept", tmp_path, AUDIOCOOL_KIND_KEEP=str(keep))
    for name in SECRETS:
        (tmp_path / "state" / name).unlink()
    bin_ = fakes(tmp_path)
    done = run("up.sh", tmp_path, bin_, AUDIOCOOL_KIND_KEEP=str(keep), AUDIOCOOL_IMAGE="audiocool-desktop:x-cpu")
    assert done.returncode == 1 and "put back the state folder" in done.stderr
    assert not any((tmp_path / "state" / name).exists() for name in SECRETS)
    assert not any(c.startswith("kind create") for c in calls(bin_))


def test_up_makes_a_new_kept_cluster_with_the_folder_mounted_and_claimed(tmp_path):
    keep = tmp_path / "keep"
    bin_ = fakes(tmp_path)
    run("up.sh", tmp_path, bin_, AUDIOCOOL_KIND_KEEP=str(keep), AUDIOCOOL_IMAGE="audiocool-desktop:x-cpu")
    assert any(c.startswith("kind create cluster") for c in calls(bin_)), calls(bin_)
    assert "{hostPath: %s, containerPath: /audiocool-kept}" % keep in (tmp_path / "state" / "cluster.yaml").read_text()
    assert (keep / "cluster-name").read_text() == "audiocool-kind\n" and (keep / "issuer").exists()


def test_a_first_run_that_stops_early_leaves_the_kept_folder_for_the_next(tmp_path):
    # up.sh stops before it has made the state folder's secrets where the image isn't built. A
    # folder written down as the cluster's by then was refused by every later run, for want of the
    # secrets it "was made with".
    keep = tmp_path / "keep"
    bin_ = fakes(tmp_path)
    (bin_ / "no-image").write_text("")
    done = run("up.sh", tmp_path, bin_, AUDIOCOOL_KIND_KEEP=str(keep), AUDIOCOOL_IMAGE="audiocool-desktop:x-cpu")
    assert done.returncode == 1 and "Build audiocool-desktop:x-cpu first" in done.stderr
    assert not (keep / "issuer").exists() and not (keep / "cluster-name").exists()
    (bin_ / "no-image").unlink()
    done = run("up.sh", tmp_path, bin_, AUDIOCOOL_KIND_KEEP=str(keep), AUDIOCOOL_IMAGE="audiocool-desktop:x-cpu")
    assert "put back the state folder" not in done.stderr, done.stderr
    assert any(c.startswith("kind create cluster") for c in calls(bin_)), calls(bin_)
    assert (keep / "issuer").exists() and (keep / "cluster-name").read_text() == "audiocool-kind\n"


def test_up_again_without_naming_the_folder_keeps_the_nodes_own(tmp_path):
    # A run that doesn't name it would otherwise install the chart onto new, empty volumes.
    keep = tmp_path / "keep"
    keep.mkdir()
    secrets_in(tmp_path / "state")
    bash("claim_kept", tmp_path, AUDIOCOOL_KIND_KEEP=str(keep))
    bin_ = fakes(tmp_path, clusters=("audiocool-kind",), nodes=("audiocool-kind",), mounts=f"{keep} /audiocool-kept\n")
    done = bash('resolve_keep && printf "[%s]" "$KEEP"', tmp_path, bin_)
    assert done.returncode == 0 and done.stdout == f"[{keep}]", done.stderr
    run("up.sh", tmp_path, bin_, AUDIOCOOL_IMAGE="audiocool-desktop:x-cpu")
    assert any("install -d" in c and "/audiocool-kept/library" in c for c in calls(bin_)), calls(bin_)


def test_up_again_with_another_folder_or_onto_a_test_cluster_is_refused(tmp_path):
    keep = tmp_path / "keep"
    bin_ = fakes(tmp_path, clusters=("audiocool-kind",), nodes=("audiocool-kind",), mounts=f"{keep} /audiocool-kept\n")
    done = run("up.sh", tmp_path, bin_, AUDIOCOOL_KIND_KEEP=str(tmp_path / "other"), AUDIOCOOL_IMAGE="audiocool-desktop:x-cpu")
    assert done.returncode == 1 and "was made with the kept folder" in done.stderr
    (bin_ / "mounts").write_text("")
    done = run("up.sh", tmp_path, bin_, AUDIOCOOL_KIND_KEEP=str(keep), AUDIOCOOL_IMAGE="audiocool-desktop:x-cpu")
    assert done.returncode == 1 and "made without a kept folder" in done.stderr
    assert not any(c.startswith(("kind create", "helm")) for c in calls(bin_))


def test_down_leaves_a_kept_instances_folder_and_state_as_they_are(tmp_path):
    keep = tmp_path / "keep"
    (keep / "library").mkdir(parents=True)
    secrets_in(tmp_path / "state")
    bash("claim_kept", tmp_path, AUDIOCOOL_KIND_KEEP=str(keep))
    bin_ = fakes(tmp_path, clusters=("audiocool-kind",), nodes=("audiocool-kind",), mounts=f"{keep} /audiocool-kept\n")
    for more in ({}, {"AUDIOCOOL_KIND_KEEP": str(keep)}):  # (named or not: the node says)
        done = run("down.sh", tmp_path, bin_, **more)
        assert done.returncode == 0, done.stderr
        assert "are left as they are" in done.stdout
        assert all((tmp_path / "state" / name).exists() for name in SECRETS)
        assert (keep / "library").is_dir() and (keep / "issuer").exists()
        assert not any(str(keep) in c for c in calls(bin_) if c.startswith("docker run"))
    # With the node gone, the config it was made from still says which folder it kept.
    (bin_ / "nodes").write_text("")
    (tmp_path / "state" / "cluster.yaml").write_text(f"      - {{hostPath: {keep}, containerPath: /audiocool-kept}}\n")
    done = run("down.sh", tmp_path, bin_)
    assert "are left as they are" in done.stdout and (tmp_path / "state" / "keycloak-admin").exists()


def test_down_still_empties_a_test_clusters_state(tmp_path):
    secrets_in(tmp_path / "state")
    bin_ = fakes(tmp_path)
    done = run("down.sh", tmp_path, bin_)
    assert done.returncode == 0, done.stderr
    assert not (tmp_path / "state").exists()


def test_check_sh_signs_in_the_logins_file_only_where_there_is_one():
    check = (KIND / "check.sh").read_text()
    assert '${LOGINS:+--logins "$LOGINS"}' in check
    assert check.index("resolve_keep") < check.index('python3 -I "$KIND_DIR/check.py"')


# ---------------------------------------------------------------------------------------------
# login.py, against a Keycloak admin API of the tests' own


class FakeKeycloak:
    """Enough of Keycloak's admin API for login.py: the master realm's admin token, and the users
    and groups of one realm. What it was asked is in ``asked``; the passwords it was given in
    ``passwords`` (username: (value, temporary)). For ``teams``, its clients (``clients``, by id),
    their default client scopes, and the policies and permissions of the realm's fine-grained
    admin permissions (``authz``, by id), which come with the client admin-permissions once the
    realm's adminPermissionsEnabled is on; a client signs in with the client-credentials grant
    (``teams-t0ken``), and that token reads the parent group only where a permission lets the
    client's service account see it (``refuses_teams_token``: never). Like every realm, it has
    Keycloak's own command-line client, admin-cli, which takes passwords. The realm is found by
    its name (``realm["realm"]``), which a PUT of the realm changes, as Keycloak's rename does;
    ``other_realms`` are more realms by name, only to be looked at. For ``signup``: the
    realm's default groups (``default_groups``, by id), which every login made after them is put
    in, a client's service account too (it is a login of ``users`` then, ``sa-<client's id>``);
    its required actions (``required``, update-email among them, off); its declarative user
    profile (``profile``), and its attributes, which a PUT of the realm merges as Keycloak does.
    A request named in ``drops_answer_to`` ("PUT /admin/realms/demo") is done and its answer
    lost: the connection is closed before it, as a Keycloak slower than the client waits, or a
    network that drops it, leaves it. After ``gone_after`` is done the same way, Keycloak is
    gone (``gone``): nothing more is done or answered. One named in ``holds_answer_to`` is done
    and answered once ``release`` is set."""

    def __init__(self, admin_password: str):
        self.admin_password = admin_password
        # (The waiting group as login.sh signup makes it, which up.sh runs before teams.)
        self.groups = {"/audiocool-users": "g-users", "/audiocool-admins": "g-admins", "/other-team": "g-other",
                       "/audiocool-signups": "g-signups"}
        self.default_groups: list[str] = []
        self.required = {"UPDATE_EMAIL": {"alias": "UPDATE_EMAIL", "name": "Update Email", "providerId": "UPDATE_EMAIL",
                                          "enabled": False, "defaultAction": False, "priority": 70, "config": {}}}
        self.profile = {"attributes": [
            {"name": "username", "validations": {"length": {"min": 3, "max": 255}}, "permissions": {"view": ["admin", "user"], "edit": ["admin", "user"]}},
            {"name": "email", "validations": {"email": {}, "length": {"max": 255}}, "permissions": {"view": ["admin", "user"], "edit": ["admin", "user"]}},
            {"name": "firstName", "permissions": {"view": ["admin", "user"], "edit": ["admin", "user"]}}], "groups": []}
        self.users: dict[str, dict] = {}
        self.member: dict[str, set[str]] = {}
        self.passwords: dict[str, tuple[str, bool]] = {}
        self.asked: list[str] = []
        self.logged_out: list[str] = []
        # The realm as Keycloak keeps it (its brute-force settings at Keycloak's defaults, off; its
        # sign-ins' lifespans at its defaults, and no Remember me), and the ids of the logins
        # locked out by wrong passwords.
        self.realm = {"id": "r-0d1e", "realm": "audiocool", "bruteForceProtected": False, "permanentLockout": False, "failureFactor": 30,
                      "waitIncrementSeconds": 60, "maxFailureWaitSeconds": 900, "maxDeltaTimeSeconds": 43200,
                      "quickLoginCheckMilliSeconds": 1000, "minimumQuickLoginWaitSeconds": 60, "passwordPolicy": None,
                      "rememberMe": False, "ssoSessionIdleTimeout": 1800, "ssoSessionMaxLifespan": 36000,
                      "ssoSessionIdleTimeoutRememberMe": 0, "ssoSessionMaxLifespanRememberMe": 0}
        self.other_realms: dict[str, dict] = {}
        self.realm_puts: list[dict] = []
        self.keeps_realm_puts = True
        # The login themes Keycloak has (its server info): its own, and AudioCool's, mounted.
        self.login_themes = ["base", "keycloak", "keycloak.v2", "audiocool"]
        self.locked: set[str] = set()
        self.clients: dict[str, dict] = {"c-admin-cli": {
            "id": "c-admin-cli", "clientId": "admin-cli", "name": "${client_admin-cli}", "publicClient": True, "fullScopeAllowed": False,
            "standardFlowEnabled": False, "implicitFlowEnabled": False, "directAccessGrantsEnabled": True, "serviceAccountsEnabled": False}}
        self.client_scopes = [{"id": f"s-{name}", "name": name} for name in ("basic", "kc-admin-api", "profile", "email")]
        self.default_scopes: dict[str, set[str]] = {}
        self.authz: dict[str, dict] = {}
        self.refuses_teams_token = False
        self.drops_answer_to: set[str] = set()
        self.gone_after: str | None = None
        self.gone = False
        self.holds_answer_to: set[str] = set()
        self.release = threading.Event()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, status: int, body=None):
                asked = f"{self.command} {urlparse(self.path).path}"
                if asked in fake.holds_answer_to:
                    fake.release.wait(60)
                if asked in fake.drops_answer_to or asked == fake.gone_after:
                    fake.gone = fake.gone or asked == fake.gone_after
                    self.close_connection = True
                    return
                data = b"" if body is None else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def body(self) -> bytes:
                return self.rfile.read(int(self.headers.get("Content-Length") or 0))

            def handle_one(self, method: str):
                url = urlparse(self.path)
                fake.asked.append(f"{method} {url.path}")
                if fake.gone:
                    self.close_connection = True
                    return
                if url.path == "/realms/master/protocol/openid-connect/token":
                    form = parse_qs(self.body().decode())
                    ok = form.get("password") == [fake.admin_password] and form.get("username") == ["admin"]
                    return self.reply(200, {"access_token": "t0ken"}) if ok else self.reply(401, {"error": "invalid_grant"})
                name = fake.realm["realm"]
                if url.path == f"/realms/{name}/protocol/openid-connect/token":
                    form = parse_qs(self.body().decode())
                    client = fake.client_named(form.get("client_id", [""])[0])
                    ok = (form.get("grant_type") == ["client_credentials"] and client is not None
                          and client.get("serviceAccountsEnabled") and form.get("client_secret") == [client.get("secret")])
                    return self.reply(200, {"access_token": "teams-t0ken"}) if ok else self.reply(401, {"error": "unauthorized_client"})
                if self.headers.get("Authorization") == "Bearer teams-t0ken":
                    parent = fake.groups.get("/audiocool-teams")
                    if (url.path == f"/admin/realms/{name}/group-by-path/audiocool-teams" and method == "GET" and parent
                            and fake.may_view(parent) and not fake.refuses_teams_token):
                        return self.reply(200, {"id": parent, "name": "audiocool-teams", "path": "/audiocool-teams"})
                    return self.reply(403, {"error": "unknown_error"})
                if self.headers.get("Authorization") != "Bearer t0ken":
                    return self.reply(401)
                if url.path == "/admin/serverinfo" and method == "GET":
                    return self.reply(200, {"themes": {"login": [{"name": n, "locales": ["en"]} for n in fake.login_themes]}})
                at = url.path.removeprefix("/admin/realms/").split("/")[0]
                if at in fake.other_realms and url.path == f"/admin/realms/{at}" and method == "GET":
                    return self.reply(200, fake.other_realms[at])
                if at != name:
                    return self.reply(404, {"error": "Realm not found."})
                parts = url.path.removeprefix(f"/admin/realms/{name}").strip("/").split("/")
                query = parse_qs(url.query)
                if parts == [""] and method == "GET":
                    return self.reply(200, fake.realm)
                if parts == [""] and method == "PUT":
                    rep = json.loads(self.body())
                    fake.realm_puts.append(rep)
                    if fake.keeps_realm_puts:
                        # (Keycloak keeps the attributes a PUT doesn't name.)
                        attributes = {**fake.realm.get("attributes", {}), **rep.get("attributes", {})}
                        fake.realm.update(rep)
                        if attributes:
                            fake.realm["attributes"] = attributes
                    if fake.realm.get("adminPermissionsEnabled") and fake.client_named("admin-permissions") is None:
                        fake.clients["c-admin-permissions"] = {"id": "c-admin-permissions", "clientId": "admin-permissions"}
                    return self.reply(204)
                if parts[0] == "group-by-path" and method == "GET":
                    path = "/" + unquote("/".join(parts[1:]))
                    if path in fake.groups:
                        return self.reply(200, {"id": fake.groups[path], "name": path.rsplit("/", 1)[1], "path": path})
                    return self.reply(404, {"error": "Group path does not exist"})
                if parts == ["groups"] and method == "POST":
                    name = json.loads(self.body())["name"]
                    if "/" + name in fake.groups:
                        return self.reply(409, {"errorMessage": "Top level group named '%s' already exists." % name})
                    fake.groups["/" + name] = f"g-{name}"
                    return self.reply(201)
                if parts == ["client-scopes"] and method == "GET":
                    return self.reply(200, fake.client_scopes)
                if parts == ["default-groups"] and method == "GET":
                    return self.reply(200, [{"id": g, "path": p} for p, g in fake.groups.items() if g in fake.default_groups])
                if parts[0] == "default-groups" and len(parts) == 2 and method == "PUT":
                    fake.default_groups.append(parts[1])
                    return self.reply(204)
                if parts[:2] == ["authentication", "required-actions"] and len(parts) == 3:
                    if parts[2] not in fake.required:
                        return self.reply(404, {"error": "Failed to find required action"})
                    if method == "PUT":
                        fake.required[parts[2]].update(json.loads(self.body()))
                        return self.reply(204)
                    return self.reply(200, fake.required[parts[2]])
                if parts == ["users", "profile"]:
                    if method == "PUT":
                        fake.profile = json.loads(self.body())
                    return self.reply(200, fake.profile)
                if parts[0] == "groups" and len(parts) == 3 and parts[2] == "members" and method == "GET":
                    return self.reply(200, [u for uid, u in fake.users.items() if parts[1] in fake.member.get(uid, set())])
                if parts == ["clients"] and method == "GET":
                    if "clientId" not in query:
                        return self.reply(200, list(fake.clients.values()))
                    return self.reply(200, [c for c in fake.clients.values() if c["clientId"] == query.get("clientId", [""])[0]])
                if parts == ["clients"] and method == "POST":
                    rep = json.loads(self.body())
                    if fake.client_named(rep["clientId"]) is not None:
                        return self.reply(409, {"errorMessage": "Client audiocool-teams already exists"})
                    # Made with none of the scopes it names: login.py is to give it those itself.
                    cid = f"c-{rep['clientId']}"
                    fake.clients[cid] = dict(rep, id=cid)
                    fake.default_scopes[cid] = set()
                    if rep.get("serviceAccountsEnabled"):
                        # Its service account is a login made now, and so in the realm's default groups.
                        fake.users[f"sa-{cid}"] = {"id": f"sa-{cid}", "username": f"service-account-{rep['clientId']}", "enabled": True,
                                                   "requiredActions": []}
                        fake.member[f"sa-{cid}"] = set(fake.default_groups)
                    return self.reply(201)
                if parts[0] == "clients" and len(parts) >= 2 and parts[1] in fake.clients:
                    cid, rest = parts[1], parts[2:]
                    if rest == [] and method == "PUT":
                        fake.clients[cid] = dict(json.loads(self.body()), id=cid)
                        return self.reply(204)
                    if rest == ["default-client-scopes"] and method == "GET":
                        return self.reply(200, [s for s in fake.client_scopes if s["id"] in fake.default_scopes.get(cid, set())])
                    if rest[:1] == ["default-client-scopes"] and len(rest) == 2 and method == "PUT":
                        fake.default_scopes.setdefault(cid, set()).add(rest[1])
                        return self.reply(204)
                    if rest == ["service-account-user"] and fake.clients[cid].get("serviceAccountsEnabled"):
                        return self.reply(200, {"id": f"sa-{cid}", "username": f"service-account-{fake.clients[cid]['clientId']}"})
                    if rest[:2] == ["authz", "resource-server"] and cid == "c-admin-permissions":
                        rest = rest[2:]
                        if rest in (["policy"], ["permission"]) and method == "GET":
                            return self.reply(200, [p for p in fake.authz.values() if rest == ["policy"] or p["type"] == "scope"])
                        if rest in (["policy", "user"], ["permission", "scope"]) and method == "POST":
                            rep = json.loads(self.body())
                            if any(p["name"] == rep["name"] for p in fake.authz.values()):
                                return self.reply(409, {"error": "Policy with name [%s] already exists" % rep["name"]})
                            pid = f"p-{len(fake.authz)}"
                            fake.authz[pid] = dict(rep, id=pid, type=rest[1])
                            return self.reply(201, fake.authz[pid])
                        if len(rest) == 3 and rest[:2] in (["policy", "user"], ["permission", "scope"]) and rest[2] in fake.authz and method == "PUT":
                            fake.authz[rest[2]] = dict(json.loads(self.body()), id=rest[2], type=rest[1])
                            return self.reply(201)
                if parts[:3] == ["attack-detection", "brute-force", "users"] and len(parts) == 4:
                    if method == "DELETE":
                        fake.locked.discard(parts[3])
                        return self.reply(204)
                    return self.reply(200, {"disabled": parts[3] in fake.locked, "numFailures": 0})
                if parts == ["users"] and method == "GET":
                    found = list(fake.users.values())
                    if "username" in query:
                        found = [u for u in found if u["username"] == query["username"][0]]
                    return self.reply(200, found)
                if parts == ["users"] and method == "POST":
                    rep = json.loads(self.body())
                    if any(u["username"] == rep["username"] for u in fake.users.values()):
                        return self.reply(409, {"errorMessage": "User exists with same username"})
                    uid = str(uuid.uuid4())
                    fake.users[uid] = {"id": uid, "username": rep["username"], "enabled": rep.get("enabled", False),
                                       "requiredActions": rep.get("requiredActions", [])}
                    fake.member[uid] = set(fake.default_groups)
                    return self.reply(201)
                if parts == ["groups"]:
                    name = query["search"][0]
                    return self.reply(200, [{"id": gid, "path": path} for path, gid in fake.groups.items() if path == "/" + name])
                if len(parts) >= 2 and parts[0] == "users" and parts[1] in fake.users:
                    user = fake.users[parts[1]]
                    if parts[2:] == [] and method == "PUT":
                        user.update(json.loads(self.body()))
                        return self.reply(204)
                    if parts[2:] == [] and method == "DELETE":
                        del fake.users[parts[1]]
                        return self.reply(204)
                    if parts[2:3] == ["groups"] and method == "PUT":
                        fake.member[parts[1]].add(parts[3])
                        return self.reply(204)
                    if parts[2:3] == ["groups"] and len(parts) == 4 and method == "DELETE":
                        fake.member[parts[1]].discard(parts[3])
                        return self.reply(204)
                    if parts[2:] == ["groups"]:
                        return self.reply(200, [{"id": g, "path": p} for p, g in fake.groups.items() if g in fake.member[parts[1]]])
                    if parts[2:] == ["reset-password"]:
                        rep = json.loads(self.body())
                        fake.passwords[user["username"]] = (rep["value"], rep["temporary"])
                        if rep["temporary"]:
                            user["requiredActions"] = sorted(set(user["requiredActions"]) | {"UPDATE_PASSWORD"})
                        return self.reply(204)
                    if parts[2:] == ["logout"]:
                        fake.logged_out.append(user["username"])
                        return self.reply(204)
                return self.reply(404, {"error": "not found"})

            def do_GET(self):
                self.handle_one("GET")

            def do_POST(self):
                self.handle_one("POST")

            def do_PUT(self):
                self.handle_one("PUT")

            def do_DELETE(self):
                self.handle_one("DELETE")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def add(self, username: str, enabled: bool = True) -> str:
        uid = str(uuid.uuid4())
        self.users[uid] = {"id": uid, "username": username, "enabled": enabled, "requiredActions": []}
        self.member[uid] = {"g-users"}
        return uid

    def client_named(self, client_id: str) -> dict | None:
        return next((c for c in self.clients.values() if c["clientId"] == client_id), None)

    def named(self, name: str) -> dict:
        (found,) = [p for p in self.authz.values() if p["name"] == name]
        return found

    def permits(self, permission: dict, user: str) -> bool:
        """As Keycloak decides a permission for a user (by id): by its policies, every one of them
        where it is unanimous, one where it is affirmative. A user policy permits the users it names
        if it is positive, and everybody else if it is negative."""
        policies = {p["name"]: p for p in self.authz.values() if p["type"] == "user"}
        votes = [(user in policies[name].get("users", [])) == (policies[name].get("logic", "POSITIVE") == "POSITIVE")
                 for name in permission.get("policies", [])]
        return bool(votes) and (all(votes) if permission.get("decisionStrategy", "UNANIMOUS") == "UNANIMOUS" else any(votes))

    def may_view(self, gid: str) -> bool:
        """As Keycloak decides it for the teams client's service account: a permission with view
        on the group (or on every group) that permits that account."""
        return any(p["type"] == "scope" and "view" in p.get("scopes", []) and gid in (p.get("resources") or [gid])
                   and self.permits(p, ACCOUNT) for p in self.authz.values())


#: The teams client's service account, by its id in FakeKeycloak; a person of the realm, by a
#: made-up one.
ACCOUNT, PERSON = "sa-c-audiocool-teams", "0f8fad5b-d9cb-469f-a165-70867728950e"
#: realm.json's denies, each with the group it is on (in FakeKeycloak; the parent: None).
DENIES = {"teams: never the users group": "g-users", "teams: never the admins group": "g-admins",
          "teams: never the parent's own members": None, "teams: never other-team (a group that matters)": "g-other",
          "sign-up: never the waiting group itself": "g-signups"}


@pytest.fixture
def kc(tmp_path):
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "keycloak-admin").write_text("the-admins-password")
    fake = FakeKeycloak("the-admins-password")
    yield fake
    fake.server.shutdown()


def login(tmp: Path, kc: FakeKeycloak, *args: str, python: str = sys.executable) -> subprocess.CompletedProcess:
    return subprocess.run([python, "-I", "-B", str(KIND / "login.py"), "--state", str(tmp / "state"), "--keycloak", kc.url, *args],
                          capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("python", PYTHONS)
def test_add_makes_a_login_in_the_users_group_with_a_one_time_password_only_in_a_file(tmp_path, kc, python):
    done = login(tmp_path, kc, "add", "kim", python=python)
    assert done.returncode == 0, done.stderr
    (user,) = kc.users.values()
    assert user["username"] == "kim" and user["enabled"]
    assert kc.member[user["id"]] == {"g-users"}
    password, temporary = kc.passwords["kim"]
    # To be changed at the first sign-in, where Keycloak asks for the name and email too.
    assert temporary and {"UPDATE_PASSWORD", "UPDATE_PROFILE"} <= set(user["requiredActions"])
    path = tmp_path / "state" / "logins" / "kim.password"
    assert path.read_text() == password + "\n" and len(password) >= 20
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    # Said nowhere but the file: not on the screen, and the id (the subject) is.
    assert password not in done.stdout + done.stderr and user["id"] in done.stdout


def test_add_an_admin_into_both_groups_with_the_password_where_asked(tmp_path, kc):
    out = tmp_path / "elsewhere" / "lee.password"
    done = login(tmp_path, kc, "add", "lee", "--admin", "--out", str(out))
    assert done.returncode == 0, done.stderr
    (user,) = kc.users.values()
    assert kc.member[user["id"]] == {"g-users", "g-admins"}
    assert out.read_text().strip() == kc.passwords["lee"][0] and stat.S_IMODE(out.stat().st_mode) == 0o600
    assert not (tmp_path / "state" / "logins").exists()


def test_add_doesnt_touch_a_login_that_is_there(tmp_path, kc):
    kc.add("kim")
    done = login(tmp_path, kc, "add", "kim")
    assert done.returncode == 1 and "has a login kim already" in done.stderr
    assert "kim" not in kc.passwords and not (tmp_path / "state" / "logins" / "kim.password").exists()


def test_a_password_file_that_is_there_becomes_only_its_owners(tmp_path, kc):
    out = tmp_path / "pw"
    out.write_text("old")
    out.chmod(0o644)
    assert login(tmp_path, kc, "add", "kim", "--out", str(out)).returncode == 0
    assert stat.S_IMODE(out.stat().st_mode) == 0o600 and out.read_text().strip() == kc.passwords["kim"][0]


def test_reset_gives_a_new_one_time_password(tmp_path, kc):
    kc.add("kim")
    first = login(tmp_path, kc, "reset", "kim")
    assert first.returncode == 0, first.stderr
    one = kc.passwords["kim"]
    assert login(tmp_path, kc, "reset", "kim").returncode == 0
    two = kc.passwords["kim"]
    assert one[1] and two[1] and one[0] != two[0]
    assert (tmp_path / "state" / "logins" / "kim.password").read_text().strip() == two[0]
    assert two[0] not in first.stdout + first.stderr
    assert login(tmp_path, kc, "reset", "nobody").returncode == 1


@pytest.mark.parametrize("python", PYTHONS)
def test_off_and_on_switch_logins_and_off_ends_their_sessions(tmp_path, kc, python):
    ids = {name: kc.add(name) for name in ("ada", "grace", "mallory")}
    done = login(tmp_path, kc, "off", "ada", "grace", "mallory", python=python)
    assert done.returncode == 0, done.stderr
    assert not any(kc.users[i]["enabled"] for i in ids.values())
    assert sorted(kc.logged_out) == ["ada", "grace", "mallory"]
    assert login(tmp_path, kc, "on", "grace").returncode == 0
    assert kc.users[ids["grace"]]["enabled"] and not kc.users[ids["ada"]]["enabled"]
    listed = login(tmp_path, kc, "list", python=python)
    assert listed.returncode == 0
    lines = {line.split()[0]: line for line in listed.stdout.splitlines()}
    assert ids["ada"] in lines["ada"] and "off" in lines["ada"] and " on," in lines["grace"]


def test_logins_need_keycloaks_admin_password_from_the_state_folder(tmp_path, kc):
    (tmp_path / "state" / "keycloak-admin").write_text("wrong")
    done = login(tmp_path, kc, "add", "kim")
    assert done.returncode == 1 and "administrator couldn't sign in" in done.stderr and not kc.users
    (tmp_path / "state" / "keycloak-admin").unlink()
    assert login(tmp_path, kc, "list").returncode == 1


@pytest.mark.parametrize("name", ["Kim", "a b", "", "kim!"])
def test_a_username_keycloak_wouldnt_keep_is_refused(tmp_path, kc, name):
    done = login(tmp_path, kc, "add", name)
    assert done.returncode == 2 and "lower-case" in done.stderr and not kc.users


def test_no_password_is_an_argument_of_anything_login_sh_runs():
    # login.sh hands login.py the state folder; login.py reads the admin's password from it and
    # sends passwords in request bodies only.
    sh, py = (KIND / "login.sh").read_text(), (KIND / "login.py").read_text()
    assert 'login.py" --state "$STATE"' in sh and "password" not in sh.split("exec python3", 1)[1].split("\n")[0]
    assert "subprocess" not in py and "print(password" not in py


def test_the_ingress_takes_the_proxys_session_cookie_whatever_the_persons_name():
    # A login made by login.sh, with the name and email given at its first sign-in, got 502 at
    # the callback on a kind cluster: its session cookie was more than ingress-nginx's 4k.
    values = yaml.safe_load((KIND / "values.yaml").read_text())
    size = values["ingress"]["annotations"]["nginx.ingress.kubernetes.io/proxy-buffer-size"]
    assert size.endswith("k") and int(size[:-1]) >= 16


def test_copy_in_doesnt_wait_for_a_server_pod_that_failed():
    # After the node restarted, the server's pod from before it was left Failed beside its
    # successor, and copy-in.sh waited out its 300 s for it to be deleted (check-copy-in.sh failed).
    copy_in = (KIND / "copy-in.sh").read_text()
    gone = 'k -n "$NAMESPACE" delete pod -l app.kubernetes.io/component=server --field-selector=status.phase=Failed --ignore-not-found'
    wait = 'k -n "$NAMESPACE" wait --for=delete pod -l app.kubernetes.io/component=server'
    assert copy_in.index('scale deploy "$RELEASE" --replicas=0') < copy_in.index(gone) < copy_in.index(wait)


# ---------------------------------------------------------------------------------------------
# Wrong passwords: a kept instance's realm locks a login out for a while


@pytest.mark.parametrize("python", PYTHONS)
def test_guard_turns_on_keycloaks_own_lockout_temporary_at_its_default_thresholds(tmp_path, kc, python):
    done = login(tmp_path, kc, "guard", python=python)
    assert done.returncode == 0, done.stderr
    # Only the switch, and temporary: Keycloak's thresholds as they are, and no password policy.
    assert kc.realm_puts == [{"bruteForceProtected": True, "permanentLockout": False}]
    assert kc.realm["bruteForceProtected"] is True and kc.realm["permanentLockout"] is False
    assert kc.realm["passwordPolicy"] is None
    assert "failureFactor 30" in done.stdout and "maxFailureWaitSeconds 900" in done.stdout
    # Again, as each up.sh run does: it stays on, and the same.
    assert login(tmp_path, kc, "guard", python=python).returncode == 0
    assert kc.realm["bruteForceProtected"] is True and len(kc.realm_puts) == 2


def test_guard_says_so_when_keycloak_doesnt_keep_it(tmp_path, kc):
    kc.keeps_realm_puts = False
    done = login(tmp_path, kc, "guard")
    assert done.returncode == 1 and "didn't keep its brute-force detection" in done.stderr


def test_unlock_lets_a_locked_out_login_in_again_and_list_shows_it(tmp_path, kc):
    uid = kc.add("kim")
    kc.locked.add(uid)
    listed = login(tmp_path, kc, "list")
    assert "locked out for now" in listed.stdout
    done = login(tmp_path, kc, "unlock", "kim")
    assert done.returncode == 0 and "kim: unlocked" in done.stdout and uid not in kc.locked
    assert "locked out" not in login(tmp_path, kc, "list").stdout
    assert "was not locked out" in login(tmp_path, kc, "unlock", "kim").stdout
    assert login(tmp_path, kc, "unlock", "nobody").returncode == 1


def test_up_turns_the_lockout_on_in_a_kept_instance_on_every_run_and_not_in_a_test_cluster():
    up = (KIND / "up.sh").read_text()
    call = '"$KIND_DIR/login.py" --state "$STATE" --keycloak "http://$KEYCLOAK_HOST:$KEYCLOAK_PORT" --realm "$REALM" guard'
    assert up.count(call) == 1
    at = up.index(call)
    # After Keycloak is up (a new database has its realm imported by then; one made before is
    # reached the same way), inside the kept instance's block, and stopping up.sh if it can't.
    assert up.index("k -n keycloak rollout status deployment/keycloak") < at < up.index('h upgrade --install')
    block = up[up.rindex('if [ -n "$KEEP" ]; then', 0, at):]
    assert block.index(call) < block.index("\nfi\n") and "exit 1" in block[:block.index("\nfi\n")]
    # realm.json, which a test cluster imports at every start, stays as it was: no lockout there.
    assert "bruteForce" not in (KIND / "realm.json").read_text()


# ---------------------------------------------------------------------------------------------
# Staying signed in: a Remember me box on the realm's sign-in page


@pytest.mark.parametrize("python", PYTHONS)
def test_remember_puts_a_remember_me_box_on_the_sign_in_page_and_leaves_the_unticked_sign_in_as_it_was(tmp_path, kc, python):
    done = login(tmp_path, kc, "remember", python=python)
    assert done.returncode == 0, done.stderr
    # The box, and how long a sign-in with it ticked lasts: through 12 hours away, a week at most.
    assert kc.realm_puts == [{"rememberMe": True, "ssoSessionIdleTimeoutRememberMe": 43200, "ssoSessionMaxLifespanRememberMe": 604800}]
    # Unticked, as Keycloak's defaults have it: half an hour away, 10 hours at most.
    assert kc.realm["ssoSessionIdleTimeout"] == 1800 and kc.realm["ssoSessionMaxLifespan"] == 36000
    assert ("Ticked, a sign-in lasts through 12 hours away and 7 days at most; "
            "unticked, through 30 minutes away and 10 hours at most.") in done.stdout
    # Again, as each up.sh run does: the same.
    assert login(tmp_path, kc, "remember", python=python).returncode == 0
    assert kc.realm["rememberMe"] is True and len(kc.realm_puts) == 2 and kc.realm_puts[0] == kc.realm_puts[1]


def test_remember_says_so_when_keycloak_doesnt_keep_it(tmp_path, kc):
    kc.keeps_realm_puts = False
    done = login(tmp_path, kc, "remember")
    assert done.returncode == 1 and "didn't keep its Remember me" in done.stderr


def test_up_sets_remember_me_on_every_run_of_a_test_cluster_as_of_a_kept_instance():
    up = (KIND / "up.sh").read_text()
    call = '"$KIND_DIR/login.py" --state "$STATE" --keycloak "http://$KEYCLOAK_HOST:$KEYCLOAK_PORT" --realm "$REALM" remember'
    assert up.count(call) == 1
    at = up.index(call)
    # After Keycloak is up, before the kept instance's block (so on every run of either), with a
    # few tries for Keycloak's port, and stopping up.sh if it can't.
    assert up.index("k -n keycloak rollout status deployment/keycloak") < at < up.index('if [ -n "$KEEP" ]; then', at) < up.index('h upgrade --install')
    loop = up[up.rindex("for try in", 0, at):up.index("done\n", at)]
    assert "exit 1" in loop and "&& break" in loop
    # Through the admin API and not realm.json, whose new sum would start a kept instance's
    # Keycloak again (keycloak.yaml) for a setting its import doesn't reach.
    assert "rememberMe" not in (KIND / "realm.json").read_text()


# ---------------------------------------------------------------------------------------------
# AudioCool's look on the realm's sign-in pages: its login theme and its name


LOOK = {"loginTheme": "audiocool", "displayName": "AudioCool", "displayNameHtml": "AudioCool"}


@pytest.mark.parametrize("python", PYTHONS)
def test_look_gives_the_realms_sign_in_pages_audiocools_theme_and_name(tmp_path, kc, python):
    done = login(tmp_path, kc, "look", python=python)
    assert done.returncode == 0, done.stderr
    assert kc.realm_puts == [LOOK]
    assert "in AudioCool's look (the login theme audiocool)" in done.stdout
    # Again, as each up.sh run does: the same.
    assert login(tmp_path, kc, "look", python=python).returncode == 0
    assert len(kc.realm_puts) == 2 and kc.realm_puts[0] == kc.realm_puts[1]


def test_look_sets_nothing_where_keycloak_hasnt_the_theme(tmp_path, kc):
    # A realm set to a theme its Keycloak can't find would show Keycloak's own pages instead.
    kc.login_themes = ["base", "keycloak", "keycloak.v2"]
    done = login(tmp_path, kc, "look")
    assert done.returncode == 1 and "has no login theme audiocool (it has base, keycloak, keycloak.v2)" in done.stderr
    assert "mounted in its pod" in done.stderr
    assert kc.realm_puts == []


def test_look_says_so_when_keycloak_doesnt_keep_it(tmp_path, kc):
    kc.keeps_realm_puts = False
    done = login(tmp_path, kc, "look")
    assert done.returncode == 1 and "didn't keep AudioCool's look" in done.stderr


def test_up_gives_the_realm_audiocools_look_on_every_run_and_a_new_realm_has_it_from_realm_json():
    up = (KIND / "up.sh").read_text()
    call = '"$KIND_DIR/login.py" --state "$STATE" --keycloak "http://$KEYCLOAK_HOST:$KEYCLOAK_PORT" --realm "$REALM" look'
    assert up.count(call) == 1
    at = up.index(call)
    # Once Keycloak answers (Remember me's tries have reached it), before the kept instance's
    # block (so on every run of either), stopping up.sh if it can't.
    assert up.index('--realm "$REALM" remember') < at < up.index('if [ -n "$KEEP" ]; then', at) < up.index('h upgrade --install')
    assert "exit 1" in up[at:up.index("\n", up.index("\n", at) + 1)]
    # A realm imported from realm.json (a test cluster's, at every start; a new kept instance's)
    # has the look from the start, the same as login.py gives a realm made before it.
    realm = json.loads((KIND / "realm.json").read_text())
    assert {k: realm.get(k) for k in LOOK} == LOOK


# ---------------------------------------------------------------------------------------------
# Teams in a kept instance: a realm made before them gets them through the admin API


def teams_state(tmp: Path) -> str:
    """The state folder as up.sh leaves it for ``teams``: the realm as realm.json has it (the
    secret's mark unfilled: ``teams`` takes the secret from its own file) and the client's secret."""
    shutil.copy(KIND / "realm.json", tmp / "state" / "realm.json")
    (tmp / "state" / "teams-client-secret").write_text("the-teams-clients-secret")
    return "the-teams-clients-secret"


@pytest.mark.parametrize("python", PYTHONS)
def test_teams_gives_a_realm_made_before_them_what_realm_json_has(tmp_path, kc, python):
    secret = teams_state(tmp_path)
    done = login(tmp_path, kc, "teams", python=python)
    assert done.returncode == 0, done.stderr
    assert kc.realm["adminPermissionsEnabled"] is True
    parent = kc.groups["/audiocool-teams"]
    # The client as realm.json has it, with the state folder's secret and the scopes its tokens
    # need, which Keycloak's admin API didn't give it as it was made.
    client = kc.client_named("audiocool-teams")
    assert client["secret"] == secret and client["serviceAccountsEnabled"] and not client["standardFlowEnabled"]
    assert not client["directAccessGrantsEnabled"] and not client["publicClient"]
    assert {"s-basic", "s-kc-admin-api"} <= kc.default_scopes[client["id"]]
    # The policies name the client's service account by its id here, and the permissions the
    # groups by theirs: the parent, every group, and the denies on the users and admins groups.
    assert kc.named("AudioCool's teams client")["users"] == [ACCOUNT]
    never = kc.named("never AudioCool's teams client")
    assert never["users"] == [ACCOUNT] and never["logic"] == "NEGATIVE"
    assert kc.named("teams: the parent of teams")["resources"] == [parent]
    assert sorted(kc.named("teams: the parent of teams")["scopes"]) == ["manage", "view", "view-members"]
    assert kc.named("teams: the users group's people")["resources"] == ["g-users"]
    every = kc.named("teams: every group")
    assert "resources" not in every and every["resourceType"] == "Groups" and every["policies"] == ["AudioCool's teams client"]
    # Each deny applies both policies, unanimously: the client's own permits it and the negative
    # one denies it, and anybody else fails the client's own. So it lets nobody in.
    for name, group in DENIES.items():
        deny = kc.named(name)
        assert deny["resources"] == [group or parent] and deny["decisionStrategy"] == "UNANIMOUS", name
        assert deny["policies"] == ["AudioCool's teams client", "never AudioCool's teams client"], name
        assert not kc.permits(deny, ACCOUNT) and not kc.permits(deny, PERSON), name
    # What grants anything grants it to the client alone.
    for grant in (p for p in kc.authz.values() if p["type"] == "scope" and p["name"] not in DENIES):
        assert kc.permits(grant, ACCOUNT) and not kc.permits(grant, PERSON), grant["name"]
    # Sign-up's: the users group's members changed (Let in), the people waiting seen and their
    # memberships changed, and the users group and the waiting group themselves never.
    who_is_in = kc.named("sign-up: who is in the users group")
    assert who_is_in["resources"] == ["g-users"] and who_is_in["scopes"] == ["manage-membership"]
    waiting = kc.named("sign-up: the people waiting")
    assert waiting["resources"] == ["g-signups"]
    assert sorted(waiting["scopes"]) == ["manage-membership", "manage-membership-of-members", "view", "view-members"]
    assert kc.named("teams: never the users group")["scopes"] == ["manage"]
    assert kc.named("sign-up: never the waiting group itself")["scopes"] == ["manage"]
    assert len(kc.authz) == 12
    # The realm's own command-line client takes no password any more, and no other way in.
    cli = kc.client_named("admin-cli")
    assert not any(cli[k] for k in ("directAccessGrantsEnabled", "standardFlowEnabled", "implicitFlowEnabled", "serviceAccountsEnabled"))
    assert cli["publicClient"] and cli["name"] == "${client_admin-cli}" and cli["fullScopeAllowed"] is False
    # It ends as AudioCool begins: the client's own token reads the parent group.
    assert kc.asked[-1] == "GET /admin/realms/audiocool/group-by-path/audiocool-teams"
    assert "Made: the fine-grained admin permissions, the group /audiocool-teams, the client audiocool-teams" in done.stdout
    assert secret not in done.stdout + done.stderr and "t0ken" not in done.stdout + done.stderr
    # Again, as each up.sh run does: nothing more is made, and what is there is set as before.
    ids = {p["name"]: p["id"] for p in kc.authz.values()}
    again = login(tmp_path, kc, "teams", python=python)
    assert again.returncode == 0, again.stderr
    assert {p["name"]: p["id"] for p in kc.authz.values()} == ids and len(kc.clients) == 3
    assert "Made: nothing. Set again as realm.json has them: 13." in again.stdout
    assert kc.named("teams: the parent of teams")["resources"] == [parent]


def test_teams_puts_back_the_state_folders_secret_and_what_was_changed(tmp_path, kc):
    teams_state(tmp_path)
    assert login(tmp_path, kc, "teams").returncode == 0
    client = kc.client_named("audiocool-teams")
    client["secret"] = "changed-in-the-console"
    kc.named("teams: never the admins group")["resources"] = []
    assert login(tmp_path, kc, "teams").returncode == 0
    assert kc.client_named("audiocool-teams")["secret"] == "the-teams-clients-secret"
    assert kc.named("teams: never the admins group")["resources"] == ["g-admins"]


def test_teams_mends_a_kept_realms_denies_that_let_everybody_else_in(tmp_path, kc):
    # A realm given its teams by an earlier realm.json: each deny applied the negative policy
    # alone, which permits everybody it doesn't name, so the denies gave every login of the realm
    # manage and manage-membership on the groups they were to keep; and admin-cli took any
    # login's password, for a token of the admin API.
    teams_state(tmp_path)
    assert login(tmp_path, kc, "teams").returncode == 0
    for name in DENIES:
        kc.named(name)["policies"] = ["never AudioCool's teams client"]
    kc.client_named("admin-cli")["directAccessGrantsEnabled"] = True
    assert all(kc.permits(kc.named(name), PERSON) for name in DENIES)
    done = login(tmp_path, kc, "teams")
    assert done.returncode == 0, done.stderr
    for name in DENIES:
        deny = kc.named(name)
        assert deny["policies"] == ["AudioCool's teams client", "never AudioCool's teams client"], name
        assert not kc.permits(deny, PERSON) and not kc.permits(deny, ACCOUNT), name
    assert kc.client_named("admin-cli")["directAccessGrantsEnabled"] is False
    assert "Made: admin-cli without passwords." in done.stdout
    # The rest of admin-cli is as Keycloak had it.
    assert kc.client_named("admin-cli")["publicClient"] is True and kc.client_named("admin-cli")["fullScopeAllowed"] is False


def test_realm_json_lets_nobody_through_its_permissions_but_the_teams_client():
    # Each permission of realm.json, decided as Keycloak decides it, for the teams client's service
    # account and for anybody else: no permission lets anybody else in, and no deny the account.
    realm = json.loads((KIND / "realm.json").read_text())
    (holder,) = [c for c in realm["clients"] if c["clientId"] == "admin-permissions"]
    policies = holder["authorizationSettings"]["policies"]
    users = {p["name"]: p for p in policies if p["type"] == "user"}
    assert {name: json.loads(p["config"]["users"]) for name, p in users.items()} == {
        "AudioCool's teams client": ["service-account-audiocool-teams"], "never AudioCool's teams client": ["service-account-audiocool-teams"]}

    def permits(permission: dict, username: str) -> bool:
        votes = [(username in json.loads(users[name]["config"]["users"])) == (users[name]["logic"] == "POSITIVE")
                 for name in json.loads(permission["config"]["applyPolicies"])]
        return bool(votes) and (all(votes) if permission["decisionStrategy"] == "UNANIMOUS" else any(votes))

    scoped = [p for p in policies if p["type"] == "scope"]
    assert {p["name"] for p in scoped if "never AudioCool's teams client" in p["config"]["applyPolicies"]} == set(DENIES)
    for permission in scoped:
        assert not permits(permission, "grace") and not permits(permission, "ada"), permission["name"]
        assert permits(permission, "service-account-audiocool-teams") == (permission["name"] not in DENIES), permission["name"]
    # And the realm's own command-line client, which nothing of AudioCool's uses, takes no password.
    (cli,) = [c for c in realm["clients"] if c["clientId"] == "admin-cli"]
    assert cli["publicClient"] and not any(cli[k] for k in ("directAccessGrantsEnabled", "standardFlowEnabled", "implicitFlowEnabled",
                                                            "serviceAccountsEnabled"))


def test_teams_leaves_out_a_permission_whose_groups_the_realm_hasnt(tmp_path, kc):
    # other-team is the checks' group outside the parent; a kept realm may not have it. The deny
    # on it is left out rather than made on no group, which Keycloak takes as every group.
    del kc.groups["/other-team"]
    teams_state(tmp_path)
    done = login(tmp_path, kc, "teams")
    assert done.returncode == 0, done.stderr
    assert not [p for p in kc.authz.values() if "other-team" in p["name"]] and len(kc.authz) == 11
    assert "Left out, as the realm has none of their groups: 'teams: never other-team (a group that matters)'" in done.stdout


def test_teams_fails_saying_why_when_the_clients_token_cant_read_the_parent(tmp_path, kc):
    teams_state(tmp_path)
    kc.refuses_teams_token = True
    done = login(tmp_path, kc, "teams")
    assert done.returncode == 1 and "audiocool-teams's token can't read /audiocool-teams" in done.stderr
    (tmp_path / "state" / "teams-client-secret").unlink()
    done = login(tmp_path, kc, "teams")
    assert done.returncode == 1 and "teams-client-secret can't be read" in done.stderr


def test_up_gives_a_kept_instances_realm_its_teams_on_every_run():
    up = (KIND / "up.sh").read_text()
    call = '"$KIND_DIR/login.py" --state "$STATE" --keycloak "http://$KEYCLOAK_HOST:$KEYCLOAK_PORT" --realm "$REALM" teams'
    assert up.count(call) == 1
    at = up.index(call)
    # After guard (which waits for Keycloak's port to answer), before the chart, whose teams.*
    # want it; inside the kept instance's block (a new database has it from realm.json), and
    # stopping up.sh if it can't.
    assert up.index('--realm "$REALM" guard') < at < up.index('h upgrade --install')
    block = up[up.rindex('if [ -n "$KEEP" ]; then', 0, at):]
    end = block.index("\nfi\n")
    assert block.index(call) < end and "exit 1" in block[block.index(call):end]
    assert "teams" in (KIND / "login.sh").read_text().split("source", 1)[0]


def test_up_clears_server_pods_left_failed():
    # After a node restart (or docker kill), the server's old pod is left Failed beside its
    # successor until somebody deletes it; up.sh run again is to put that right.
    up = (KIND / "up.sh").read_text()
    gone = 'k -n "$NAMESPACE" delete pod -l app.kubernetes.io/component=server --field-selector=status.phase=Failed --ignore-not-found'
    assert gone in up and up.index('h upgrade --install') < up.index(gone) < up.index('rollout status deployment/"$RELEASE" ')
    assert not re.search(r"delete pod -l app.kubernetes.io/component=server(?! --field-selector=status.phase=Failed)", up)


# ---------------------------------------------------------------------------------------------
# Sign-up: people sign up themselves with an address at the realm's domains, and wait in
# /audiocool-signups until an admin of AudioCool lets them in


def email_of(kc: FakeKeycloak) -> dict:
    (email,) = [a for a in kc.profile["attributes"] if a["name"] == "email"]
    return email


@pytest.mark.parametrize("python", PYTHONS)
def test_signup_gives_a_realm_made_before_it_the_waiting_group_and_the_address_rule(tmp_path, kc, python):
    del kc.groups["/audiocool-signups"]
    kc.realm["attributes"] = {"another": "as it was"}
    kim = kc.add("kim")
    done = login(tmp_path, kc, "signup", "--domains", "Audiocool.test, example.test", python=python)
    assert done.returncode == 0, done.stderr
    # The waiting group, made, and the realm's default group: whoever signs up is put there.
    waiting = kc.groups["/audiocool-signups"]
    assert kc.default_groups == [waiting]
    # Keycloak's update-email action on, as it was otherwise.
    assert kc.required["UPDATE_EMAIL"]["enabled"] is True and kc.required["UPDATE_EMAIL"]["defaultAction"] is False
    # The rule on the address, its message naming the domains; the words under the sign-up form's
    # address field; and the address editable by the person, not through the admin API.
    email = email_of(kc)
    assert email["validations"]["pattern"]["error-message"] == "This AudioCool takes addresses at audiocool.test or example.test only."
    assert email["annotations"] == {"inputHelperTextAfter": "Use your address at audiocool.test or example.test."}
    assert email["permissions"] == {"view": ["admin", "user"], "edit": ["user"]}
    # The rest of the profile as it was.
    assert email["validations"]["email"] == {} and email["validations"]["length"] == {"max": 255}
    assert [a["name"] for a in kc.profile["attributes"]] == ["username", "email", "firstName"]
    assert kc.profile["attributes"][0]["permissions"]["edit"] == ["admin", "user"]
    # Registration on, and the domains in the realm's attribute, beside the attributes it had.
    assert kc.realm["registrationAllowed"] is True
    assert kc.realm["attributes"] == {"another": "as it was", "audiocool.signupDomains": "audiocool.test example.test"}
    # A login made before is where it was.
    assert kc.member[kim] == {"g-users"}
    assert "takes sign-ups with an address at audiocool.test or example.test" in done.stdout
    assert ("Made: the group /audiocool-signups, /audiocool-signups the realm's default group, the update-email action on."
            in done.stdout)
    assert "t0ken" not in done.stdout + done.stderr and "the-admins-password" not in done.stdout + done.stderr
    # Again, as each up.sh run does: nothing more is made, and the rule is the same.
    again = login(tmp_path, kc, "signup", "--domains", "audiocool.test,example.test", python=python)
    assert again.returncode == 0, again.stderr
    assert "Made: nothing." in again.stdout and kc.default_groups == [waiting] and email_of(kc) == email


def test_the_address_rule_takes_an_address_at_the_domains_given_and_nowhere_else(tmp_path, kc):
    assert login(tmp_path, kc, "signup", "--domains", "audiocool.test,example.test").returncode == 0
    # Keycloak's pattern validator matches the whole address (Java's Matcher.matches), which
    # Python's fullmatch does for a pattern of this kind; Keycloak lowers the address first.
    rule = re.compile(email_of(kc)["validations"]["pattern"]["pattern"])
    for address in ("pat@audiocool.test", "quinn.o-neil@example.test", "a+b@audiocool.test"):
        assert rule.fullmatch(address), address
    for address in ("pat@other.test", "pat@audiocoolxtest", "pat@sub.audiocool.test", "pat@audiocool.test.other",
                    "pat@example.test@other.test", "@audiocool.test", "pat audiocool.test", "pat@audiocool.test\n",
                    "pat @audiocool.test", "pat@exampleatest"):
        assert not rule.fullmatch(address), address


def test_signup_without_domains_keeps_the_realms_own_and_with_none_nobody_signs_up(tmp_path, kc):
    # A kept instance's run of up.sh names no domains: those it has stay.
    assert login(tmp_path, kc, "signup", "--domains", "example.test").returncode == 0
    done = login(tmp_path, kc, "signup")
    assert done.returncode == 0, done.stderr
    assert kc.realm["attributes"]["audiocool.signupDomains"] == "example.test" and kc.realm["registrationAllowed"] is True
    assert "with an address at example.test" in done.stdout
    # A realm that takes no domain: no registration, no rule, no words under the field, and the
    # waiting group and default group there all the same (a domain added later needs nothing more).
    del kc.realm["attributes"]
    done = login(tmp_path, kc, "signup")
    assert done.returncode == 0, done.stderr
    assert kc.realm["registrationAllowed"] is False and kc.realm["attributes"]["audiocool.signupDomains"] == ""
    assert "pattern" not in email_of(kc)["validations"] and "inputHelperTextAfter" not in email_of(kc)["annotations"]
    assert kc.default_groups == ["g-signups"]
    assert "takes sign-ups from nobody: it takes no domain (login.sh domains add DOMAIN)" in done.stdout


@pytest.mark.parametrize("python", PYTHONS)
def test_domains_are_said_added_removed_and_set_in_the_running_realm(tmp_path, kc, python):
    assert login(tmp_path, kc, "signup", "--domains", "audiocool.test", python=python).returncode == 0

    def rule() -> tuple:
        email = email_of(kc)
        return (kc.realm["attributes"]["audiocool.signupDomains"], kc.realm["registrationAllowed"],
                email["validations"].get("pattern", {}).get("error-message"), email["annotations"].get("inputHelperTextAfter"))

    said = login(tmp_path, kc, "domains", python=python)
    assert said.returncode == 0 and "The realm audiocool takes sign-ups with an address at audiocool.test." in said.stdout
    done = login(tmp_path, kc, "domains", "add", "Example.test", "audiocool.test", python=python)
    assert done.returncode == 0, done.stderr
    assert rule() == ("audiocool.test example.test", True, "This AudioCool takes addresses at audiocool.test or example.test only.",
                      "Use your address at audiocool.test or example.test.")
    assert "at audiocool.test or example.test from now on" in done.stdout
    assert login(tmp_path, kc, "domains", "remove", "audiocool.test", python=python).returncode == 0
    assert rule() == ("example.test", True, "This AudioCool takes addresses at example.test only.", "Use your address at example.test.")
    assert login(tmp_path, kc, "domains", "set", "a.example,b.example", "c.example", python=python).returncode == 0
    assert rule()[0] == "a.example b.example c.example"
    assert rule()[2] == "This AudioCool takes addresses at a.example, b.example or c.example only."
    done = login(tmp_path, kc, "domains", "remove", "a.example", "b.example", "c.example", python=python)
    assert done.returncode == 0, done.stderr
    assert rule() == ("", False, None, None) and "nobody can sign up" in done.stdout
    assert "at no domain: nobody can sign up" in login(tmp_path, kc, "domains", python=python).stdout
    # The address stays the person's own to change, with or without a domain.
    assert email_of(kc)["permissions"]["edit"] == ["user"]


@pytest.mark.parametrize("given", ["*.example.com", "example", "a-.example", "a_b.example", "example.com/x", "pat@example.com",
                                   "example..com", "exa mple.com"])
def test_a_domain_that_isnt_one_is_refused_and_nothing_changes(tmp_path, kc, given):
    assert login(tmp_path, kc, "signup", "--domains", "audiocool.test").returncode == 0
    puts = len(kc.realm_puts)
    done = login(tmp_path, kc, "domains", "set", given)
    assert done.returncode == 1 and "isn't a domain" in done.stderr
    done = login(tmp_path, kc, "signup", "--domains", given)
    assert done.returncode == 1 and "isn't a domain" in done.stderr
    assert len(kc.realm_puts) == puts and kc.realm["attributes"]["audiocool.signupDomains"] == "audiocool.test"


def test_domains_wants_signup_first_and_says_what_to_change(tmp_path, kc):
    del kc.groups["/audiocool-signups"]
    done = login(tmp_path, kc, "domains", "add", "example.test")
    assert done.returncode == 1 and "has no sign-up yet: login.sh signup puts it in" in done.stderr
    assert login(tmp_path, kc, "domains", "add").returncode == 1
    done = login(tmp_path, kc, "domains", "example.test")
    assert done.returncode == 2 and "choose from add, remove, set" in done.stderr
    assert not kc.realm_puts


def test_signup_says_so_when_keycloak_doesnt_keep_it(tmp_path, kc):
    kc.keeps_realm_puts = False
    done = login(tmp_path, kc, "signup", "--domains", "example.test")
    assert done.returncode == 1 and "didn't keep its sign-up domains as given (example.test)" in done.stderr


def test_a_login_made_by_add_isnt_left_waiting(tmp_path, kc):
    # The realm's default group puts a login made through the admin API in the waiting group too.
    assert login(tmp_path, kc, "signup", "--domains", "audiocool.test").returncode == 0
    assert login(tmp_path, kc, "add", "kim").returncode == 0
    assert login(tmp_path, kc, "add", "lee", "--admin").returncode == 0
    assert kc.member[kc.users[next(u for u, r in kc.users.items() if r["username"] == "kim")]["id"]] == {"g-users"}
    assert kc.member[next(u for u, r in kc.users.items() if r["username"] == "lee")] == {"g-users", "g-admins"}


def test_teams_takes_its_clients_service_account_out_of_the_waiting_group(tmp_path, kc):
    # up.sh runs signup before teams: the client made then has a service account, a login made
    # after the default group was.
    teams_state(tmp_path)
    assert login(tmp_path, kc, "signup", "--domains", "audiocool.test").returncode == 0
    done = login(tmp_path, kc, "teams")
    assert done.returncode == 0, done.stderr
    assert "g-signups" not in kc.member[ACCOUNT]


def test_signup_takes_service_accounts_out_of_the_waiting_group_and_leaves_the_people(tmp_path, kc):
    assert login(tmp_path, kc, "signup", "--domains", "audiocool.test").returncode == 0
    # A client made later in Keycloak's console, with a service account; and a person who signed up.
    kc.clients["c-reports"] = {"id": "c-reports", "clientId": "reports", "serviceAccountsEnabled": True}
    kc.users["sa-c-reports"] = {"id": "sa-c-reports", "username": "service-account-reports", "enabled": True, "requiredActions": []}
    kc.member["sa-c-reports"] = {"g-signups"}
    pat = kc.add("pat")
    kc.member[pat] = {"g-signups"}
    done = login(tmp_path, kc, "signup")
    assert done.returncode == 0, done.stderr
    assert kc.member["sa-c-reports"] == set() and kc.member[pat] == {"g-signups"}
    assert "Service accounts taken out of /audiocool-signups: service-account-reports." in done.stdout
    assert "Service accounts" not in login(tmp_path, kc, "signup").stdout


def test_list_says_who_signed_up_and_isnt_let_in(tmp_path, kc):
    pat = kc.add("pat")
    kc.member[pat] = {"g-signups"}
    kc.add("kim")
    listed = login(tmp_path, kc, "list").stdout
    assert f"pat  {pat}  on, signed up, not let in (waiting, or turned away in AudioCool)" in listed
    assert "kim  " in listed and "kim  " + next(u for u, r in kc.users.items() if r["username"] == "kim") + "  on, user" in listed


def test_realm_json_fits_keycloaks_columns():
    # Keycloak keeps a policy's name and description in columns of 255 characters: a longer one
    # stops its start, as the realm is imported ("Value too long for column").
    realm = json.loads((KIND / "realm.json").read_text())
    for client in realm["clients"]:
        for policy in (client.get("authorizationSettings") or {}).get("policies", []):
            for key in ("name", "description"):
                assert len(policy.get(key) or "") <= 255, (policy["name"], key)
    for group in realm["groups"]:
        assert len(group["name"]) <= 255


def test_realm_json_puts_whoever_signs_up_in_the_waiting_group_and_imports_its_service_accounts():
    realm = json.loads((KIND / "realm.json").read_text())
    groups = {g["name"]: g["id"] for g in realm["groups"]}
    assert realm["defaultGroups"] == ["/audiocool-signups"] and "audiocool-signups" in groups
    # The permissions on the waiting group name it by realm.json's id.
    (holder,) = [c for c in realm["clients"] if c["clientId"] == "admin-permissions"]
    waiting = [p for p in holder["authorizationSettings"]["policies"]
               if groups["audiocool-signups"] in json.loads(p.get("config", {}).get("resources", "[]"))]
    assert {p["name"] for p in waiting} == {"sign-up: the people waiting", "sign-up: never the waiting group itself"}
    # A login imported with the realm gets no default group, a service account Keycloak makes for
    # a client does: each client's is imported, so that none waits to be let in.
    accounts = {u["serviceAccountClientId"] for u in realm["users"] if u.get("serviceAccountClientId")}
    assert accounts == {c["clientId"] for c in realm["clients"] if c.get("serviceAccountsEnabled")
                        or c.get("authorizationServicesEnabled")}
    # And the realm.json's sign-up is through login.py, on every run: no registration of its own,
    # whose domains would be nobody's.
    assert "registrationAllowed" not in realm


@pytest.mark.parametrize("keep, given, wanted", [
    ("", "", ["--domains", "audiocool.test"]),
    ("", "example.test", ["--domains", "example.test"]),
    ("/a/kept/folder", "", []),
    ("/a/kept/folder", "a.example,b.example", ["--domains", "a.example,b.example"]),
])
def test_up_sets_sign_up_on_every_run_a_test_clusters_at_the_kind_realms_domain(tmp_path, keep, given, wanted):
    up = (KIND / "up.sh").read_text()
    call = '"$KIND_DIR/login.py" --state "$STATE" --keycloak "http://$KEYCLOAK_HOST:$KEYCLOAK_PORT" --realm "$REALM" signup'
    assert up.count(call) == 1
    at = up.index(call)
    # After Remember me (Keycloak's port answers by then), before the kept instance's block, so on
    # every run of either, and so before teams, whose permissions name the waiting group.
    assert up.index('--realm "$REALM" remember') < at < up.index('if [ -n "$KEEP" ]; then', at) < up.index('--realm "$REALM" teams')
    start, end = up.rindex('signup_domains="$SIGNUP_DOMAINS"', 0, at), up.index("exit 1; }\n", at) + len("exit 1; }\n")
    # Run as up.sh runs it, with a python3 that writes down what it was given.
    bin_ = fakes(tmp_path)
    (bin_ / "python3").write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{tmp_path}/args"\nexit "${{FAIL:-0}}"\n')
    (bin_ / "python3").chmod(0o755)
    script = f'KEEP="{keep}"\n{up[start:end]}\necho done\n'
    done = bash(script, tmp_path, bin_, AUDIOCOOL_KIND_SIGNUP_DOMAINS=given)
    assert done.returncode == 0 and done.stdout.strip().endswith("done"), done.stderr
    args = (tmp_path / "args").read_text().splitlines()
    assert args[0] == "-I" and Path(args[1]).resolve() == (KIND / "login.py").resolve() and args[args.index("signup") - 2] == "--realm"
    assert args[args.index("signup") + 1:] == wanted
    # And it stops up.sh if it can't.
    done = bash(script, tmp_path, bin_, AUDIOCOOL_KIND_SIGNUP_DOMAINS=given, FAIL="1")
    assert done.returncode == 1 and "deploy/kind/login.sh signup says why" in done.stderr
    assert "signup" in (KIND / "login.sh").read_text().split("source", 1)[0]
