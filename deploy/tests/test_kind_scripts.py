"""The kind scripts' parts that run without docker or a cluster: the cluster's config with and
without the GPUs, the pinning of NVIDIA's device plugin (on its released manifest,
data/nvidia-device-plugin.yml, which is checked against the SHA-256 env.sh pins), what
host-setup.sh --check says of the account's subordinate ids and free space, and what copy-in.sh
leaves behind when the Job refuses or fails (against a kubectl and a helm of the tests' own)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

KIND = Path(__file__).resolve().parents[1] / "kind"
DATA = Path(__file__).resolve().parent / "data"


def bash(script: str, tmp: Path, **env: str) -> subprocess.CompletedProcess:
    """Runs ``script`` after sourcing env.sh, with the state folder in ``tmp`` and no kind,
    docker or kubeconfig of anybody's reachable."""
    full = {**{k: v for k, v in os.environ.items() if not k.startswith(("AUDIOCOOL_", "KUBECONFIG", "DOCKER_"))},
            "AUDIOCOOL_KIND_STATE": str(tmp / "state"), "KIND": "/bin/false", **env}
    return subprocess.run(["bash", "-c", f'source "{KIND}/env.sh"\n{script}'], env=full, capture_output=True, text=True, timeout=60)


def env_value(name: str, tmp: Path) -> str:
    return bash(f'printf %s "${name}"', tmp).stdout


def test_cluster_config_without_gpus(tmp_path):
    done = bash('cluster_config 0 "$AUDIOCOOL_KIND_STATE.yaml"', tmp_path, AUDIOCOOL_KIND_APP_PORT="31001")
    assert done.returncode == 0, done.stderr
    config = yaml.safe_load((tmp_path / "state.yaml").read_text())
    node = config["nodes"][0]
    ports = {m["hostPort"]: m for m in node["extraPortMappings"]}
    assert 31001 in ports and all(m["listenAddress"] == "127.0.0.1" for m in ports.values())
    assert not node.get("extraMounts")


def test_cluster_config_with_gpus(tmp_path):
    done = bash('cluster_config 1 "$AUDIOCOOL_KIND_STATE.yaml"', tmp_path)
    assert done.returncode == 0, done.stderr
    node = yaml.safe_load((tmp_path / "state.yaml").read_text())["nodes"][0]
    mounts = {m["containerPath"]: m for m in node["extraMounts"]}
    # kind's node asks for every GPU as NVIDIA's runtime reads a request from a mount.
    assert device_requests(node) == ["all"]
    assert mounts["/var/run/nvidia-container-devices/all"]["hostPath"] == "/dev/null"
    # The node's CDI spec is made in the node (up.sh), not mounted from the host: the host's runtime
    # puts some of the driver's files elsewhere in the node than they are on the host.
    assert "/etc/cdi/nvidia.yaml" not in mounts and not any("CDI" in m["hostPath"] for m in node["extraMounts"])
    assert mounts["/etc/nvidia-container-runtime/config.toml"]["hostPath"] == str(KIND / "gpu" / "node-runtime.toml")
    for tool in ("nvidia-container-runtime", "nvidia-ctk", "nvidia-cdi-hook"):
        assert mounts[f"/usr/bin/{tool}"]["readOnly"] is True
    assert ports_ok(node)
    assert not (tmp_path / "state.yaml.mounts").exists()


def ports_ok(node: dict) -> bool:
    return all(m["listenAddress"] == "127.0.0.1" for m in node["extraPortMappings"])


def device_requests(node: dict) -> list[str]:
    """The GPUs the node asks the host's NVIDIA runtime for, in order: a mount each."""
    prefix = "/var/run/nvidia-container-devices/"
    return [m["containerPath"][len(prefix):] for m in node.get("extraMounts", []) if m["containerPath"].startswith(prefix)]


@pytest.mark.parametrize("gpus, wanted", [
    ("0", ["0"]),
    ("0,3", ["0", "3"]),
    (" 1  2 ", ["1", "2"]),
    ("GPU-1c2acf28-2a2c-6378-86f5-4fe85a08a70a,7", ["GPU-1c2acf28-2a2c-6378-86f5-4fe85a08a70a", "7"]),
    ("all", ["all"]),
])
def test_cluster_config_with_chosen_gpus(tmp_path, gpus, wanted):
    # On a machine whose other GPUs are in other people's use, the node asks for only these: one
    # mount each, the rest of the GPUs' mounts as without a choice.
    done = bash('cluster_config 1 "$AUDIOCOOL_KIND_STATE.yaml"', tmp_path, AUDIOCOOL_KIND_GPUS=gpus)
    assert done.returncode == 0, done.stderr
    node = yaml.safe_load((tmp_path / "state.yaml").read_text())["nodes"][0]
    assert device_requests(node) == wanted
    assert all(m["hostPath"] == "/dev/null" for m in node["extraMounts"] if m["containerPath"].startswith("/var/run/nvidia-container-devices/"))
    paths = [m["containerPath"] for m in node["extraMounts"]]
    assert len(paths) == len(set(paths))
    assert {"/etc/nvidia-container-runtime/config.toml", "/usr/bin/nvidia-ctk"} <= set(paths)
    assert ports_ok(node)


@pytest.mark.parametrize("gpus", ["", "  ", "all,0", "0;rm -rf /", "../all", "GPU-zz", "-1"])
def test_cluster_config_refuses_gpus_it_cant_name(tmp_path, gpus):
    done = bash('cluster_config 1 "$AUDIOCOOL_KIND_STATE.yaml" && echo made', tmp_path, AUDIOCOOL_KIND_GPUS=gpus)
    if gpus == "":
        # Set but empty is unset: every GPU, as before there was a choice.
        assert done.returncode == 0, done.stderr
        node = yaml.safe_load((tmp_path / "state.yaml").read_text())["nodes"][0]
        assert device_requests(node) == ["all"]
        return
    assert done.returncode != 0 and "made" not in done.stdout
    assert "AUDIOCOOL_KIND_GPUS" in done.stderr


def test_chosen_uuids(tmp_path):
    # What check-gpu.sh allows the server's pod: the host's UUIDs of the GPUs chosen, by index or UUID.
    smi = "0, GPU-aaaa-0000\n1, GPU-bbbb-1111\n2, GPU-cccc-2222\n"
    def uuids(gpus: str | None) -> list[str]:
        env = {"AUDIOCOOL_KIND_GPUS": gpus} if gpus is not None else {}
        return bash(f"chosen_uuids <<'EOF'\n{smi}EOF", tmp_path, **env).stdout.split()
    assert uuids("0") == ["GPU-aaaa-0000"]
    assert uuids("2,GPU-bbbb-1111") == ["GPU-bbbb-1111", "GPU-cccc-2222"]
    assert uuids("7") == []
    assert uuids(None) == ["GPU-aaaa-0000", "GPU-bbbb-1111", "GPU-cccc-2222"]


def test_gpu_ids_one_a_line(tmp_path):
    assert bash("gpu_ids", tmp_path, AUDIOCOOL_KIND_GPUS="0, 1").stdout == "0\n1\n"
    assert bash("gpu_ids", tmp_path).stdout == "all\n"


@pytest.mark.parametrize("gpu", ["0", "1"])
def test_cluster_config_keeps_the_nodes_data_on_another_disk(tmp_path, gpu):
    # AUDIOCOOL_KIND_NODE_DATA: the node's images and the cluster's volumes in a folder on a disk
    # with room, rather than with docker's data; with the GPUs' mounts or without.
    data = tmp_path / "big disk" / "node"
    done = bash(f'cluster_config {gpu} "$AUDIOCOOL_KIND_STATE.yaml"', tmp_path, AUDIOCOOL_KIND_NODE_DATA=str(data), AUDIOCOOL_KIND_GPUS="0")
    assert done.returncode == 0, done.stderr
    node = yaml.safe_load((tmp_path / "state.yaml").read_text())["nodes"][0]
    mounts = {m["containerPath"]: m["hostPath"] for m in node["extraMounts"]}
    assert mounts["/var/lib/containerd"] == str(data / "containerd")
    assert mounts["/var/local-path-provisioner"] == str(data / "local-path")
    assert (data / "containerd").is_dir() and (data / "local-path").is_dir()
    assert device_requests(node) == (["0"] if gpu == "1" else [])
    assert ports_ok(node)


def test_cluster_config_wants_the_nodes_data_folder_absolute(tmp_path):
    done = bash('cluster_config 0 "$AUDIOCOOL_KIND_STATE.yaml"', tmp_path, AUDIOCOOL_KIND_NODE_DATA="node-data")
    assert done.returncode != 0 and "absolute" in done.stderr


def test_up_asks_for_the_chosen_gpus_and_a_spec_of_only_them():
    # up.sh --gpu with AUDIOCOOL_KIND_GPUS: the node's CDI spec is made in the node, of only those
    # GPUs (nvidia-ctk's --device-id), before the device plugin, and the server's pod asks for as
    # many as there are.
    up = (KIND / "up.sh").read_text()
    assert 'generate+=(--device-id="$id")' in up
    made = 'docker exec "$node" nvidia-ctk --quiet cdi generate "${generate[@]}" --output=/etc/cdi/nvidia.yaml'
    assert made in up and up.index('"$KIND" create cluster') < up.index(made) < up.index("NVIDIA's device plugin")
    assert "--set gpu.count=${#generate[@]}" in up


def test_up_refreshes_docker_s_cdi_spec_in_one_step():
    # The spec docker reads is made again for the driver as it is now, outside the folder docker
    # reads every spec of (nvidia-ctk ends what it writes in .yaml, so a second spec there would
    # name every GPU twice), and then renamed over it, never written in place.
    up = (KIND / "up.sh").read_text()
    assert '--output="$DOCKER_GPU_DIR/nvidia.new.yaml"' in up
    assert 'mv "$DOCKER_GPU_DIR/nvidia.new.yaml" "$DOCKER_GPU_DIR/cdi/nvidia.yaml"' in up
    assert not any("cdi generate" in line and "$DOCKER_GPU_DIR/cdi/" in line for line in up.splitlines())


def test_up_seeds_the_nodes_containerd_folder_once():
    # A folder mounted at the node's /var/lib/containerd hides the images kind's node image brings
    # there: up.sh copies them in from the node image (by its digest) while the folder is empty.
    up = (KIND / "up.sh").read_text()
    assert '[ -z "$(ls -A "$AUDIOCOOL_KIND_NODE_DATA/containerd")" ]' in up
    assert '-v "$AUDIOCOOL_KIND_NODE_DATA/containerd:/seed" "$NODE_IMAGE" -a /var/lib/containerd/. /seed/' in up
    assert up.index("/seed/") < up.index('"$KIND" create cluster')


def test_down_empties_the_nodes_data_folder_once_the_cluster_is_gone():
    # (When it does and doesn't is run in test_kind_gpus_kept.py.)
    down = (KIND / "down.sh").read_text()
    clear = '-v "$AUDIOCOOL_KIND_NODE_DATA:/data" "$NODE_IMAGE" -rf /data/containerd /data/local-path'
    assert down.index('"$KIND" delete cluster') < down.index(clear)


def test_docker_s_gpu_runtime_is_kept_outside_every_state_folder(tmp_path):
    # docker starts every container with the runtime host-setup.sh writes: down.sh, which empties
    # the state folder, must not be able to take it away.
    folder = env_value("DOCKER_GPU_DIR", tmp_path)
    assert folder and not folder.startswith(str(tmp_path))
    setup = (KIND / "host-setup.sh").read_text()
    assert '"$DOCKER_GPU_DIR/nvidia-container-runtime"' in setup and "$STATE/gpu" not in setup


def test_the_released_device_plugin_is_the_one_pinned(tmp_path):
    assert hashlib.sha256((DATA / "nvidia-device-plugin.yml").read_bytes()).hexdigest() == env_value("DEVICE_PLUGIN_SHA256", tmp_path)


def test_pin_device_plugin(tmp_path):
    done = bash(f'pin_device_plugin "{DATA / "nvidia-device-plugin.yml"}" "{tmp_path / "pinned.yml"}"', tmp_path)
    assert done.returncode == 0, done.stderr
    spec = yaml.safe_load((tmp_path / "pinned.yml").read_text())["spec"]["template"]["spec"]
    image = env_value("DEVICE_PLUGIN_IMAGE", tmp_path)
    assert "@sha256:" in image
    assert spec["runtimeClassName"] == "nvidia" and spec["priorityClassName"] == "system-node-critical"
    (container,) = spec["containers"]
    assert container["image"] == image
    assert container["env"] == [{"name": "NVIDIA_VISIBLE_DEVICES", "value": "all"}]
    assert container["securityContext"]["allowPrivilegeEscalation"] is False


def test_pin_device_plugin_stops_on_a_manifest_it_doesnt_know(tmp_path):
    changed = tmp_path / "changed.yml"
    changed.write_text((DATA / "nvidia-device-plugin.yml").read_text().replace("env: []", "env:\n        - {name: X, value: y}"))
    done = bash(f'pin_device_plugin "{changed}" "{tmp_path / "pinned.yml"}" && echo pinned', tmp_path)
    assert done.returncode != 0 and "pinned" not in done.stdout
    assert "isn't as expected" in done.stderr


def check_py(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["python3", "-I", str(KIND / "check.py"), *args], capture_output=True, text=True, timeout=60)


def test_check_py_makes_up_a_library_that_copy_in_packs(tmp_path):
    made = check_py("--make-library", str(tmp_path / "made"))
    assert made.returncode == 0, made.stderr
    ids = made.stdout.split()
    assert len(ids) == 2
    for sid in ids:
        (folder,) = (tmp_path / "made" / "library").glob(f"*_{sid}")
        assert (folder / "session.json").is_file()
    # With the machine's own Python, as copy-in.sh packs it.
    packed = subprocess.run(["python3", "-I", str(KIND.parent / "helm" / "audiocool" / "files" / "copy-in.py"), "pack",
                             "--from-home", str(tmp_path / "made" / "home"), "--from-library", str(tmp_path / "made" / "library"),
                             "--out", str(tmp_path / "copy-in.tar")], capture_output=True, text=True, timeout=60)
    assert packed.returncode == 0, packed.stderr
    assert b"made-up-pairing-code" not in (tmp_path / "copy-in.tar").read_bytes()


def test_check_py_wants_a_clip_or_its_cluster(tmp_path):
    assert "--clip is needed" in check_py("--app", "http://x").stderr
    assert "--state, --app and --issuer are needed" in check_py("--clip", "x").stderr


def test_check_py_wants_a_meeting_that_is_there(tmp_path):
    assert "--meeting " + str(tmp_path / "none.wav") + ": there is no such file" in check_py("--meeting", str(tmp_path / "none.wav")).stderr
    (tmp_path / "meeting.wav").write_bytes(b"RIFF")
    assert "--state, --app and --issuer are needed" in check_py("--meeting", str(tmp_path / "meeting.wav")).stderr


class Server:
    """The routes check.py's --meeting uses, as the server answers them: a meeting sent is
    transcribed, and then (``automatic``) its voices are told apart by the model that does that
    (``speaker``: Pandemonium, or the hybrid engine), three of them; each look at the meeting
    moves its jobs on a step. The hybrid engine transcribes it too when asked: lines of three
    voices, two of them at the same time (``together``). Where it is everybody's default
    (``default``), it is the model the meeting is transcribed with, and its lines are each one
    voice's from the start: asked to tell them apart then, the server has nothing to queue."""

    def __init__(self, offered: bool = True, automatic: bool = True, speaker: str = "pandemonium", together: bool = True,
                 default: str = "qwen3-asr"):
        import http.server
        import threading

        self.offered, self.automatic, self.calls, self.jobs, self.sessions = offered, automatic, [], [], set()
        self.speaker, self.together, self.lines, self.default = speaker, together, [], default
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self, status, body):
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def handle_any(self):
                size = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(size) if size else b""
                server.calls.append((self.command, self.path.split("?")[0], len(body), self.headers.get("Authorization")))
                if self.headers.get("Authorization") != "Bearer token-of-ada":
                    return self.answer(401, {})
                self.answer(*server.route(self.command, self.path.split("?")[0]))

            do_GET = do_POST = do_DELETE = handle_any

        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_port}"

    def route(self, method: str, path: str):
        models = [{"id": "qwen3-asr", "device": "cuda"}] + ([{"id": self.speaker, "device": "cuda"}] if self.offered else [])
        if path == "/ui/api/info":
            return 200, {"models": models, "speakerModel": self.speaker if self.offered else None}
        if path == "/ui/api/import/media" and method == "POST":
            self.sessions.add("s1")
            self.jobs = [{"id": "j1", "kind": "transcribe", "model": self.default, "status": "queued"}]
            return 201, {"id": "s1", "created": True, "jobs": self.jobs}
        if path == "/ui/api/sessions/s1/speakers" and method == "POST":
            if self.default == self.speaker:
                return 400, {"error": "its transcript is the hybrid engine's own: its lines are each one voice's"}
            self.jobs.append({"id": "j2", "kind": "speakers", "model": self.speaker, "status": "queued"})
            return 200, {"jobs": self.jobs[-1:]}
        if path == "/ui/api/sessions/s1/transcribe" and method == "POST":
            self.jobs.append({"id": "j3", "kind": "transcribe", "model": "hybrid", "status": "queued"})
            return 200, {"jobs": self.jobs[-1:]}
        if path == "/ui/api/sessions/s1" and method == "DELETE":
            self.sessions.discard("s1")
            return 200, {"deleted": "s1"}
        if path == "/ui/api/sessions/s1" and "s1" in self.sessions:
            for job in self.jobs:
                if job["status"] != "done":
                    job["status"] = {"queued": "running", "running": "done"}[job["status"]]
                    if job["status"] == "done" and job["kind"] == "speakers":
                        job["info"] = "3 voices heard."
                    if (job["status"] == "done" and job["kind"] == "transcribe" and job["id"] == "j1" and self.automatic
                            and job["model"] != self.speaker):
                        self.jobs.append({"id": "j2", "kind": "speakers", "model": self.speaker, "status": "queued"})
                    if job["status"] == "done" and job["model"] == "hybrid":
                        # Its own lines: the second and third at once where two people talk together.
                        self.lines = [{"s": 0, "e": 2000, "t": "so i think", "w": [0, 400, 800]},
                                      {"s": 2100, "e": 4000, "t": "yes", "w": [0]},
                                      {"s": 3000 if self.together else 4100, "e": 5000, "t": "no wait", "w": [0, 300]},
                                      {"s": 6000, "e": 7000, "t": "okay", "w": [0]}]
                    break
            told = any(j["status"] == "done" and (j["kind"] == "speakers" or j["model"] == self.speaker) for j in self.jobs)
            return 200, {"jobs": self.jobs,
                         "session": {"recordings": [{"id": "r1", "transcript": self.lines or [{"s": 0, "e": 1000, "t": "hello"}] * 5}]},
                         "speakers": {"r1": [0, 1, 2, 0] if self.lines else [0, 1, 2, 1, 0]} if told else {},
                         "who": {"turns": {"r1": {"model": self.speaker, "voices": 3}} if told else {},
                                 "voices": {"0": {"speechMs": 61000}, "1": {"speechMs": 37000}, "2": {"speechMs": 30000}} if told else {}}}
        return 404, {}


def load_check(monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location("audiocool_kind_check", KIND / "check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.time, "sleep", lambda seconds: None)
    return module


@pytest.mark.parametrize("automatic", [True, False])
def test_check_py_meeting_has_pandemonium_tell_the_voices_apart(tmp_path, monkeypatch, capsys, automatic):
    check = load_check(monkeypatch)
    server = Server(automatic=automatic)
    tokens = iter(["lapsed-token"] + ["token-of-ada"] * 10)  # the first has lapsed: another is fetched
    (tmp_path / "meeting.wav").write_bytes(b"RIFF" + bytes(1000))
    check.told_apart(server.url, lambda: next(tokens), tmp_path / "meeting.wav", 4)
    out = capsys.readouterr().out
    assert [ok for ok, _ in check.RESULTS] == [True] * 4, out
    assert "Pandemonium tells 3 voices apart in meeting.wav, of the 4 people who speak in it" in out
    assert "speakers job, pandemonium: done" in out and "61.0 s, 37.0 s, 30.0 s" in out
    asked = ("POST", "/ui/api/sessions/s1/speakers") in [c[:2] for c in server.calls]
    assert asked is not automatic
    assert ("POST", "/ui/api/import/media", 1004) in [c[:3] for c in server.calls]
    assert server.sessions == set()  # all went well: the meeting is deleted


@pytest.mark.parametrize("together", [True, False])
def test_check_py_meeting_has_the_hybrid_engine_tell_voices_apart_and_transcribe_it(tmp_path, monkeypatch, capsys, together):
    check = load_check(monkeypatch)
    server = Server(speaker="hybrid", together=together)
    (tmp_path / "meeting.wav").write_bytes(b"RIFF" + bytes(1000))
    check.told_apart(server.url, lambda: "token-of-ada", tmp_path / "meeting.wav", 4, "hybrid")
    out = capsys.readouterr().out
    assert [ok for ok, _ in check.RESULTS] == [True] * 6 + ([] if together else [False]) + ([True] if together else []), out
    assert "the server offers the hybrid engine as the model that tells voices apart, on the GPU" in out
    assert "The hybrid engine tells 3 voices apart in meeting.wav, of the 4 people who speak in it" in out
    assert "the meeting is transcribed again, by the hybrid engine" in out
    assert "its transcript has 4 lines, each one voice's, of 3 voices, 4 of them with their words' times" in out
    assert ("lines of two voices go on at the same time (1 pairs)" in out) is together
    assert ("POST", "/ui/api/sessions/s1/transcribe") in [c[:2] for c in server.calls]
    # All went well: the meeting is deleted; else it is left for a look.
    assert (server.sessions == set()) is together


def test_check_py_meeting_transcribed_by_the_hybrid_as_everybodys_default_is_told_apart_already(tmp_path, monkeypatch, capsys):
    check = load_check(monkeypatch)
    # A minute goes by at each look at the clock: a check that waited for its half hour would be
    # done with waiting in moments, and fail below for having asked.
    clock = iter(range(0, 10**9, 60))
    monkeypatch.setattr(check.time, "monotonic", lambda: next(clock))
    server = Server(speaker="hybrid", default="hybrid")
    (tmp_path / "meeting.wav").write_bytes(b"RIFF" + bytes(1000))
    check.told_apart(server.url, lambda: "token-of-ada", tmp_path / "meeting.wav", 4, "hybrid")
    out = capsys.readouterr().out
    assert [ok for ok, _ in check.RESULTS] == [True] * 7, out
    assert "and it is transcribed (201: hybrid)" in out and "transcribe job, hybrid: done" in out
    assert "The hybrid engine tells 3 voices apart in meeting.wav, of the 4 people who speak in it" in out
    # Nothing was asked for that the server had no job for, and the meeting is gone.
    assert ("POST", "/ui/api/sessions/s1/speakers") not in [c[:2] for c in server.calls]
    assert server.sessions == set()


def test_check_py_takes_the_engine_that_tells_voices_apart():
    assert "--speaker-model" in check_py("--help").stdout
    assert "invalid choice: 'parakeet'" in check_py("--meeting", "x.wav", "--speaker-model", "parakeet").stderr


def test_check_py_meeting_without_pandemonium_sends_nothing(tmp_path, monkeypatch, capsys):
    check = load_check(monkeypatch)
    server = Server(offered=False)
    (tmp_path / "meeting.wav").write_bytes(b"RIFF")
    check.told_apart(server.url, lambda: "token-of-ada", tmp_path / "meeting.wav", None)
    assert [ok for ok, _ in check.RESULTS] == [True, False]
    assert "FAIL the server offers Pandemonium" in capsys.readouterr().out
    assert [c[:2] for c in server.calls] == [("GET", "/ui/api/info")]


#: A PyTorch of the tests' own, which sees one GPU.
TORCH = '__version__ = "2.13.0+cu130"\nclass version:\n    cuda = "13.0"\nclass cuda:\n' \
        '    is_available = staticmethod(lambda: True)\n    device_count = staticmethod(lambda: 1)\n'
#: What check-gpu.sh has each of the hybrid engine's environments run, as it is in the script.
HYBRID_CODE = {var: code for var, code in re.findall(r'environment "[^"]*" (AUDIOCOOL_\w+_PYTHON) \\\n\s+"([^"]*)"',
                                                     (KIND / "check-gpu.sh").read_text())}


def environment_check(tmp: Path, var: str, code: str, packages: dict[str, str], paths: tuple[str, ...] = (),
                      has: str | None = None) -> list[str]:
    """What check-gpu.sh's environment() says of the pod's Python of ``var``, which has only these
    packages (name: its __init__.py) and folders on its path beside the standard library, and what
    it gives. kubectl stands in, and so does that Python; the server's Deployment names it as the
    variable ``has`` (``var`` unless another is given)."""
    for name, source in packages.items():
        (tmp / "env" / name).mkdir(parents=True)
        (tmp / "env" / name / "__init__.py").write_text(source)
    python = tmp / "python"
    path = ":".join([str(tmp / "env"), *paths])
    python.write_text(f"""#!/bin/sh
[ "$1" = -I ] && [ "$2" = -c ] || exit 9
exec "{sys.executable}" -I -S -c 'import sys; sys.path[:0] = sys.argv[1].split(":"); code = sys.argv[2]; del sys.argv[1:3]; exec(compile(code, "<string>", "exec"))' "{path}" "$3"
""")
    python.chmod(0o755)
    script = (KIND / "check-gpu.sh").read_text()
    function = script[script.index("\nenvironment() {") + 1:script.index("\n}\n", script.index("\nenvironment() {")) + 3]
    done = subprocess.run(["bash", "-c", f"""set -euo pipefail
NAMESPACE=audiocool RELEASE=audiocool pod=audiocool-0 failed=0
ok() {{ echo "ok   $*"; }}
bad() {{ echo "FAIL $*"; failed=1; }}
k() {{  # "get deploy" names the Python of $2's variable, "exec" runs the rest
  if [ "$3" = get ]; then case "$*" in *'"{has or var}"'*) echo "{python}" ;; esac; return; fi
  while [ "$1" != -- ]; do shift; done; shift; "$@"
}}
{function}
environment "the environment" "$1" "$2" && echo "gave 0" || echo "gave $?"
echo "failed=$failed"
""", "check", var, code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.splitlines()


def test_check_gpu_counts_an_environment_only_when_its_code_runs_to_its_end(tmp_path):
    # (The review of wave 6: an environment whose PyTorch saw the GPU passed with an import that
    # failed after it, and SE-DiCoW's passed with TS-ASR-Whisper missing from its path, which it
    # printed as False.)
    nemo, sedicow = HYBRID_CODE["AUDIOCOOL_NEMOTRON_PYTHON"], HYBRID_CODE["AUDIOCOOL_SE_DICOW_PYTHON"]
    said = environment_check(tmp_path / "1", "AUDIOCOOL_NEMOTRON_PYTHON", nemo, {"torch": TORCH})
    assert said[0].startswith("FAIL the environment in the pod") and "No module named 'nemo'" in "\n".join(said)
    assert said[-2:] == ["gave 0", "failed=1"]
    packages = {"torch": TORCH, "lhotse": "", "meeteval": "", "transformers": '__version__ = "4.55.0"'}
    said = environment_check(tmp_path / "2", "AUDIOCOOL_SE_DICOW_PYTHON", sedicow, packages)
    assert said[0].startswith("FAIL") and "TS-ASR-Whisper is not on its path" in "\n".join(said) and said[-1] == "failed=1"
    src = str(tmp_path / "TS-ASR-Whisper-0966c5a964f5a6f83955bd26882bb9b8edbda695" / "src")
    said = environment_check(tmp_path / "3", "AUDIOCOOL_SE_DICOW_PYTHON", sedicow, packages, (src,))
    assert said == [f"ok   the environment in the pod ({tmp_path / '3' / 'python'}): PyTorch 2.13.0+cu130 CUDA 13.0 True 1 "
                    f"Transformers 4.55.0 TS-ASR-Whisper {src}", "gave 0", "failed=0"]
    # What it printed counts only with an exit status of 0.
    said = environment_check(tmp_path / "4", "AUDIOCOOL_COHERE_PYTHON", "print('environment ok'); raise SystemExit(3)", {"torch": TORCH})
    assert said[0].startswith("FAIL the environment in the pod") and "exit status 3" in said[0] and said[-1] == "failed=1"
    # A server without that environment: nothing to check, and the engine isn't there.
    assert environment_check(tmp_path / "5", "AUDIOCOOL_NEMOTRON_PYTHON", nemo, {"torch": TORCH},
                             has="AUDIOCOOL_PANDEMONIUM_PYTHON") == ["gave 1", "failed=0"]


def check_ids(tmp: Path, subuid: str, subgid: str, *more: str) -> str:
    (tmp / "subuid").write_text(subuid)
    (tmp / "subgid").write_text(subgid)
    done = subprocess.run(["bash", str(KIND / "host-setup.sh"), "--check", "--no-gpu", *more], capture_output=True, text=True, timeout=120,
                          env={**os.environ, "AUDIOCOOL_KIND_STATE": str(tmp / "state"), "KIND": "/bin/false",
                               "AUDIOCOOL_SUBUID": str(tmp / "subuid"), "AUDIOCOOL_SUBGID": str(tmp / "subgid")})
    assert done.returncode in (0, 1), done.stderr
    assert not (tmp / "state").exists(), "--check changes nothing"
    return done.stdout


ME = subprocess.run(["id", "-un"], capture_output=True, text=True).stdout.strip()


def test_host_setup_says_which_line_to_add(tmp_path):
    out = check_ids(tmp_path, "someone:100000:65536\nother:165536:724564\n", "someone:100000:65536\n")
    assert f"{tmp_path / 'subuid'} has no line for {ME}. As root: echo '{ME}:900000:90100'" in out
    assert f"{tmp_path / 'subgid'} has no line for {ME}. As root: echo '{ME}:200000:90100'" in out
    assert "nothing was set up" in out


def test_host_setup_refuses_too_few_or_overlapping_ids(tmp_path):
    out = check_ids(tmp_path, f"someone:100000:65536\n{ME}:150000:65536\n", f"{ME}:300000:1000\n")
    assert f"{ME}'s ids overlap those of someone" in out
    assert f"gives {ME} 1000 ids from 300000" in out


def test_host_setup_takes_a_good_range(tmp_path):
    out = check_ids(tmp_path, f"someone:100000:65536\n{ME}:900000:90100\n", f"{ME}:900000:90100\n")
    assert f"ok   {tmp_path / 'subuid'}: {ME} has ids 900000 to 990099" in out
    assert f"ok   {tmp_path / 'subgid'}: {ME} has ids 900000 to 990099" in out


GOOD_IDS = (f"someone:100000:65536\n{ME}:900000:90100\n", f"{ME}:900000:90100\n")


def test_host_setup_wants_100_gb_free_unless_told_otherwise(tmp_path):
    out = check_ids(tmp_path, *GOOD_IDS, "--free-gb", "99999999")
    assert f"GB free under {Path.home()}: the images, the node and the models want 99999999 GB" in out
    assert "--free-gb N wants N" in out and "nothing was set up" in out
    out = check_ids(tmp_path, *GOOD_IDS, "--free-gb", "0")
    assert re.search(rf"^ok   [0-9]+ GB free under {re.escape(str(Path.home()))} \(wanted: 0\)$", out, re.M)
    out = check_ids(tmp_path, *GOOD_IDS)  # (ok or not, as this machine has room)
    assert "(wanted: 100)" in out or "the models want 100 GB" in out


def test_host_setup_wants_a_number_of_gb(tmp_path):
    done = subprocess.run(["bash", str(KIND / "host-setup.sh"), "--check", "--free-gb", "lots"], capture_output=True, text=True, timeout=60,
                          env={**os.environ, "AUDIOCOOL_KIND_STATE": str(tmp_path / "state"), "KIND": "/bin/false"})
    assert done.returncode == 2 and "--free-gb wants a number of GB" in done.stderr


def entrance(tmp: Path, codes: list[str], seconds: int) -> tuple[subprocess.CompletedProcess, list[str]]:
    """Runs wait_entrance against a curl of the test's own that answers ``codes`` in turn (the
    last one from then on), and gives what it was asked."""
    bin_ = tmp / "bin"
    bin_.mkdir()
    (bin_ / "codes").write_text("\n".join(codes) + "\n")
    (bin_ / "curl").write_text(f"""#!{sys.executable}
import sys
from pathlib import Path
here = Path(__file__).resolve().parent
with open(here / "calls.log", "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
codes = (here / "codes").read_text().split()
asked = len((here / "calls.log").read_text().splitlines())
print(codes[min(asked, len(codes)) - 1], end="")
""")
    (bin_ / "curl").chmod(0o755)
    done = bash(f"wait_entrance {seconds}", tmp, PATH=f"{bin_}:{os.environ['PATH']}")
    return done, (bin_ / "calls.log").read_text().splitlines()


def test_up_waits_until_the_ingress_hands_requests_on():
    # (The kind cluster run of stage1e: up.sh ended with the rollouts over, and check.sh, started
    # at once, got 503 from ingress-nginx for every request from outside.)
    up = (KIND / "up.sh").read_text()
    assert up.index("wait_entrance") > up.index("rollout status deployment/\"$RELEASE\"-oauth2-proxy") and up.index("wait_entrance") < up.index('say "Up:')


def test_wait_entrance_waits_out_the_ingress_answering_503(tmp_path):
    done, calls = entrance(tmp_path, ["000", "503", "503", "502", "200"], 60)
    assert done.returncode == 0, done.stderr
    assert len(calls) == 5
    assert all("--resolve audiocool.audiocool.test:28480:127.0.0.1 http://audiocool.audiocool.test:28480/healthz" in c for c in calls)


def test_wait_entrance_takes_any_answer_of_the_proxy_or_server(tmp_path):
    done, calls = entrance(tmp_path, ["302"], 60)
    assert done.returncode == 0 and len(calls) == 1


def test_wait_entrance_gives_up_and_says_where_to_look(tmp_path):
    done, calls = entrance(tmp_path, ["503"], 2)
    assert done.returncode == 1 and 2 <= len(calls) <= 4
    assert "still answers 503" in done.stderr and "ingress-nginx" in done.stderr


def test_up_sh_s_options_name_the_models_volume_s_parts(tmp_path):
    done = bash("model_parts 0 0; model_parts 1 0; model_parts 0 1; model_parts 1 1; model_parts 1 0 1; model_parts 0 0 1; "
                "model_parts 1 1 1", tmp_path)
    assert done.stdout.split() == ["text-reader,voiceprint", "text-reader,voiceprint,summaries",
                                   "text-reader,voiceprint,pandemonium", "text-reader,voiceprint,summaries,pandemonium",
                                   "text-reader,voiceprint,summaries,hybrid", "text-reader,voiceprint,hybrid",
                                   "text-reader,voiceprint,summaries,pandemonium,hybrid"]
    # What up.sh starts from is what its values files name.
    for values in ("values.yaml", "values-gpu.yaml"):
        assert yaml.safe_load((KIND / values).read_text())["models"]["parts"] == ["text-reader", "voiceprint"]
    up = (KIND / "up.sh").read_text()
    assert '--set "models.parts={$(model_parts $summaries $pandemonium $hybrid)}"' in up


@pytest.mark.parametrize("option", ["--pandemonium", "--summaries", "--hybrid"])
def test_up_sh_wants_the_gpus_for_what_runs_on_one(tmp_path, option):
    full = {**{k: v for k, v in os.environ.items() if not k.startswith(("AUDIOCOOL_", "KUBECONFIG", "DOCKER_"))},
            "AUDIOCOOL_KIND_STATE": str(tmp_path / "state"), "KIND": "/bin/false", "PATH": f"{tmp_path}:{os.environ['PATH']}"}
    for tool in ("kubectl", "helm", "docker", "kind"):  # anything up.sh started would leave a mark
        (tmp_path / tool).write_text(f"#!/bin/sh\ntouch {tmp_path}/started\nexit 9\n")
        (tmp_path / tool).chmod(0o755)
    done = subprocess.run(["bash", str(KIND / "up.sh"), option], env=full, capture_output=True, text=True, timeout=60)
    assert done.returncode == 1 and f"{option} needs --gpu" in done.stderr
    assert not (tmp_path / "started").exists() and not (tmp_path / "state").exists()


def test_every_up_sh_option_named_is_one_it_takes():
    # (The kind cluster run of stage1e: values.yaml said "up.sh --speech carries Parakeet in", an
    # option up.sh doesn't have and would hand on to helm. carry-bundle.sh is the way.)
    up = (KIND / "up.sh").read_text()
    taken = set(re.findall(r"^\s*(--[a-z-]+)\)", up, re.M))
    assert taken == {"--check", "--gpu", "--summaries", "--pandemonium", "--hybrid", "--no-pairing"}
    root = KIND.parents[1]
    named = {}
    for path in [*KIND.rglob("*"), root / "deploy" / "helm" / "audiocool" / "README.md", root / "docs" / "EVALUATION.md"]:
        if path.is_file() and path.suffix in {".sh", ".yaml", ".toml", ".py", ".md", ".json"}:
            for line in path.read_text(errors="replace").splitlines():
                for options in re.findall(r"(?<![\w-])up\.sh((?:\s+--[a-z-]+)+)", line):
                    for option in options.split():
                        named.setdefault(option, path.relative_to(root).as_posix())
    assert "--gpu" in named
    assert {o: p for o, p in named.items() if o not in taken} == {}


# copy-in.sh against a cluster that is only a kubectl and a helm of the test's own (FAKE, on the
# PATH before the real ones): they answer as the cluster would and write down what they were
# asked, in the order asked. The state they keep (copyIn.enabled in the release, the Jobs) is in
# cluster.json.
FAKE = r'''
import json, sys
from pathlib import Path
here = Path(__file__).resolve().parent
state_file = here / "cluster.json"
state = json.loads(state_file.read_text())
args = sys.argv[1:]
tool = Path(sys.argv[0]).name
with open(here / "calls.log", "a") as log:
    log.write(tool + " " + " ".join(args) + "\n")
def save():
    state_file.write_text(json.dumps(state))
out = ""
if tool == "kubectl" and args[:2] == ["config", "current-context"]:
    out = "kind-audiocool-kind"
elif tool == "kubectl" and args[:2] == ["config", "view"]:
    out = "https://127.0.0.1:6443"
elif tool == "helm" and "upgrade" in args:
    if "copyIn.enabled=true" in args:
        state["enabled"] = True
        state["jobs"] = {"audiocool-copy-in-0a1b2c3d": state.get("new_job", "running")}
    elif "copyIn.enabled=false" in args:
        state["enabled"] = False
        state["jobs"] = {}
    save()
elif tool == "helm" and "values" in args:
    out = json.dumps({"copyIn": {"enabled": state["enabled"]}})
elif tool == "kubectl":
    verb = args[4]
    if verb == "get" and args[5] == "job":
        out = "\n".join("job.batch/" + j for j in state["jobs"])
    elif verb == "get" and args[5].startswith("job.batch/") and "jsonpath={.metadata.uid}" in args:
        out = "0a1b2c3d-uid"
    elif verb == "get" and args[5].startswith("job.batch/") and any('@.type=="Complete"' in a for a in args):
        out = "True" if state["jobs"].get(args[5].removeprefix("job.batch/")) == "complete" else ""
    elif verb == "get" and args[5].startswith("job.batch/"):
        name = args[5].removeprefix("job.batch/")
        if name in state["jobs"]:
            out = name + " " + {"running": "", "failed": "FailureTarget Failed ", "complete": "SuccessCriteriaMet Complete "}[state["jobs"][name]]
    elif verb == "get" and args[5] == "pod":
        assert args[6:8] == ["-l", "batch.kubernetes.io/controller-uid=0a1b2c3d-uid"], args
        out = "audiocool-copy-in-0a1b2c3d-x1y2z" if "running" in state["jobs"].values() else ""
    elif verb == "get" and args[5] == "deploy":
        out = "1"
    elif verb == "logs":
        out = state["log"]
    elif verb == "exec":
        # Told to copy: the Job completes, fails, or goes on copying (``after_go``).
        state["jobs"] = {name: state["after_go"] for name in state["jobs"]}
        save()
print(out)
'''


def copy_in(tmp: Path, *, log: str, jobs: dict | None = None, enabled: bool = False, completes: bool = True,
            username: str = "grace", new_job: str = "running", stop_at: str = "", after_go: str | None = None) -> tuple[subprocess.CompletedProcess, list[str]]:
    """Runs copy-in.sh for ada's subject on the made-up library, against the fake cluster; with
    ``stop_at``, it is sent SIGTERM once it has asked the fake cluster for that. Told to copy,
    the Job completes (``after_go``: "complete"), fails ("failed"), or is still copying when
    the script's wait for it (a second here) runs out ("running"; ``completes`` False)."""
    bin_ = tmp / "bin"
    bin_.mkdir()
    for tool in ("kubectl", "helm"):
        (bin_ / tool).write_text(f"#!{sys.executable}\n{FAKE}")
        (bin_ / tool).chmod(0o755)
    after_go = after_go or ("complete" if completes else "running")
    (bin_ / "cluster.json").write_text(json.dumps({"enabled": enabled, "jobs": jobs or {}, "log": log, "after_go": after_go,
                                                          "new_job": new_job}))
    (tmp / "state").mkdir()
    (tmp / "state" / "kubeconfig").write_text("")
    made = check_py("--make-library", str(tmp / "made"))
    assert made.returncode == 0, made.stderr
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(("AUDIOCOOL_", "KUBECONFIG", "DOCKER_"))},
           "AUDIOCOOL_KIND_STATE": str(tmp / "state"), "KIND": "/bin/false", "PATH": f"{bin_}:{os.environ['PATH']}",
           "AUDIOCOOL_COPY_IN_WAIT_S": "1"}
    run = subprocess.Popen(["bash", str(KIND / "copy-in.sh"), "--subject", "0f8fad5b-d9cb-469f-a165-70867728950e", "--username", username,
                            "--from-home", str(tmp / "made" / "home"), "--from-library", str(tmp / "made" / "library")],
                           env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if stop_at:
        for _ in range(1200):
            if stop_at in ((bin_ / "calls.log").read_text() if (bin_ / "calls.log").exists() else "") or run.poll() is not None:
                break
            time.sleep(0.05)
        run.terminate()
    out, err = run.communicate(timeout=120)
    done = subprocess.CompletedProcess(run.args, run.returncode, out, err)
    calls = [c for c in (bin_ / "calls.log").read_text().splitlines() if " config " not in c]
    return done, calls


def upgrades(calls: list[str]) -> list[str]:
    return ["on" if "copyIn.enabled=true" in c else "off" for c in calls if c.startswith("helm ") and " upgrade " in c]


REFUSED = ("waiting for the library, copied in (the tar, then its .sha256): /incoming/copy-in.tar.sha256\n"
           "the space is ada's (Ada Example): made 2026-12-11 19:48 UTC\n"
           "Can't copy it in: the space of that subject is ada's, not grace's: check copyIn.subject\n")
UNPACKED = "the library checked and unpacked: 2 sessions\n"


def test_copy_in_refused_leaves_nothing_behind(tmp_path):
    done, calls = copy_in(tmp_path, log=REFUSED)
    assert done.returncode == 1
    assert "Can't copy it in" in done.stderr
    # The Job is taken out of the release again, and the packed library (every meeting) deleted.
    assert upgrades(calls) == ["on", "off"]
    assert not (tmp_path / "state" / "copy-in").exists()
    assert "out of the release again" in done.stderr
    # The server was never stopped, nor the Job told to copy.
    assert not any(" scale " in c or " exec " in c for c in calls)
    assert json.loads((tmp_path / "bin" / "cluster.json").read_text())["enabled"] is False
    # ... and the release keeps nothing of whose library it was.
    (off,) = [c for c in calls if c.startswith("helm ") and "copyIn.enabled=false" in c]
    assert "copyIn.subject= " in off and off.endswith("copyIn.username=")


def test_copy_in_takes_out_what_an_earlier_try_left_before_another(tmp_path):
    # A refused Job left in the release (as stage1d's copy-in.sh left it), then the mistake put right.
    done, calls = copy_in(tmp_path, log=UNPACKED, jobs={"audiocool-copy-in-0a1b2c3d": "failed"}, enabled=True, username="ada")
    assert done.returncode == 0, done.stderr
    assert upgrades(calls) == ["off", "on", "off"]
    first_on = next(i for i, c in enumerate(calls) if "copyIn.enabled=true" in c)
    # ... and waits for its Job and pod to go first: the same values give the same name.
    assert any("wait --for=delete job,pod -l app.kubernetes.io/component=copy-in" in c for c in calls[:first_on])
    assert [c.split(" scale ")[1] for c in calls if " scale " in c] == ["deploy audiocool --replicas=0", "deploy audiocool --replicas=1"]
    assert not (tmp_path / "state" / "copy-in").exists()


def test_copy_in_takes_out_values_that_still_ask_for_a_job(tmp_path):
    # The Job has gone (its time after finishing ran out), but the release still asks for it.
    done, calls = copy_in(tmp_path, log=UNPACKED, enabled=True, username="ada")
    assert done.returncode == 0, done.stderr
    assert upgrades(calls) == ["off", "on", "off"]


def test_copy_in_leaves_a_running_job_alone(tmp_path):
    done, calls = copy_in(tmp_path, log=UNPACKED, jobs={"audiocool-copy-in-0a1b2c3d": "running"}, enabled=True, username="ada")
    assert done.returncode == 1
    assert "audiocool-copy-in-0a1b2c3d is still running" in done.stderr and "copyIn.enabled=false" in done.stderr
    assert upgrades(calls) == []
    assert not any(" scale " in c for c in calls)


def test_copy_in_leaves_a_job_that_is_copying_to_finish(tmp_path):
    # Told to copy, the Job hasn't completed in time: taking it out would stop the copy half-way.
    done, calls = copy_in(tmp_path, log=UNPACKED, completes=False, username="ada")
    assert done.returncode == 1
    assert upgrades(calls) == ["on"]
    assert "still copying, and is left in the release, with the server stopped" in done.stderr
    assert json.loads((tmp_path / "bin" / "cluster.json").read_text())["jobs"] == {"audiocool-copy-in-0a1b2c3d": "running"}
    # The server stays stopped while the Job copies into the space (the second review of stage 1e,
    # C1: it was started again under the copy), and the script says how to start it; the packed
    # library is deleted.
    assert [c.split(" scale ")[1] for c in calls if " scale " in c] == ["deploy audiocool --replicas=0"]
    assert "kubectl -n audiocool scale deploy audiocool --replicas=1" in done.stderr
    assert not (tmp_path / "state" / "copy-in").exists()


def test_copy_in_doesnt_wait_out_its_time_on_a_job_that_failed_copying(tmp_path):
    # A Job that failed during the copy has ended: the server is started again at once, not after
    # the whole wait, and the Job is taken out of the release.
    started = time.monotonic()
    done, calls = copy_in(tmp_path, log=UNPACKED, after_go="failed", username="ada")
    assert done.returncode == 1
    assert "The copy-in Job didn't complete." in done.stderr
    assert [c.split(" scale ")[1] for c in calls if " scale " in c] == ["deploy audiocool --replicas=0", "deploy audiocool --replicas=1"]
    assert upgrades(calls) == ["on", "off"]
    assert time.monotonic() - started < 60


def test_copy_in_takes_the_job_out_when_it_has_copied(tmp_path):
    done, calls = copy_in(tmp_path, log=UNPACKED, username="ada")
    assert done.returncode == 0, done.stderr
    assert upgrades(calls) == ["on", "off"]
    assert "Copied in; the Job is out of the release again." in done.stdout
    assert not (tmp_path / "state" / "copy-in").exists()


def test_copy_in_says_at_once_when_the_job_ends_before_its_pod_runs(tmp_path):
    # A Job that ended before its pod ran (it couldn't start, or ended at once) is not waited for.
    done, calls = copy_in(tmp_path, log="", new_job="failed", username="ada")
    assert done.returncode == 1
    assert "The copy-in Job ended before its pod ran." in done.stderr
    assert upgrades(calls) == ["on", "off"]
    assert not any(" cp " in c or " scale " in c for c in calls)
    assert not (tmp_path / "state" / "copy-in").exists()


def test_copy_in_stopped_by_a_signal_leaves_nothing_behind(tmp_path):
    # Stopped while it waits for the Job to check the library, it cleans up as on any failure.
    done, calls = copy_in(tmp_path, log="waiting for the library\n", username="ada", stop_at=" logs ")
    assert done.returncode == 143
    assert upgrades(calls) == ["on", "off"]
    assert not any(" scale " in c for c in calls)
    assert not (tmp_path / "state" / "copy-in").exists()
