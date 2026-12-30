"""up.sh and down.sh run against a docker, kind, kubectl, helm and nvidia-smi of the tests' own,
for what the second review of stage 1e found in the GPUs' part of the harness: a cluster keeps
the GPUs it was made with when up.sh is run again without naming them, or with another choice
(G1); a GPU named twice is refused (G3); and down.sh empties a node's data folder on another disk
only when it is its own cluster's and that cluster and its node are gone (G2)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

KIND = Path(__file__).resolve().parents[1] / "kind"

# The fakes write down what they were asked (calls.log) and answer as this machine would with
# eight GPUs, GPU-0000000N being GPU N. What kind has, and whether docker has a cluster's node,
# are the files "clusters" and "nodes" beside them (a name a line).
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
    elif "DefaultRuntime" in line: print("nvidia")
    elif args[:1] == ["inspect"]:
        if not any(a.removesuffix("-control-plane") in listed("nodes") for a in args if a.endswith("-control-plane")):
            sys.exit(1)
        print("running")
    elif args[:1] == ["exec"] and "nvidia-smi -L" in line:
        print("\n".join(f"GPU {i}: NVIDIA RTX A5000 (UUID: GPU-{i:08d})" for i in range(8)))
elif tool == "kubectl":
    if "current-context" in line: print("kind-audiocool-kind")
    elif "config view" in line: print("https://127.0.0.1:6443")
    elif args[:1] == ["--context"] and "apply" in args:
        sys.exit(7)   # stops up.sh once the node's CDI spec is made
elif tool == "nvidia-smi":
    if "-i" in args:
        wanted = args[args.index("-i") + 1]
        index = int(wanted.removeprefix("GPU-")) if wanted.removeprefix("GPU-").isdigit() else -1
        if not 0 <= index < 8: sys.exit(6)
        print(f"GPU-{index:08d}" if "--query-gpu=uuid" in args else index)
    elif "-L" in args:
        print("\n".join(f"GPU {i}: NVIDIA RTX A5000 (UUID: GPU-{i:08d})" for i in range(8)))
'''


def fakes(tmp: Path, clusters: tuple[str, ...] = (), nodes: tuple[str, ...] = ()) -> Path:
    bin_ = tmp / "bin"
    bin_.mkdir()
    for tool in ("docker", "kind", "kubectl", "nvidia-smi", "helm", "nvidia-ctk"):
        (bin_ / tool).write_text(f"#!{sys.executable}\n{FAKE}")
        (bin_ / tool).chmod(0o755)
    (bin_ / "clusters").write_text("\n".join(clusters))
    (bin_ / "nodes").write_text("\n".join(nodes))
    (tmp / "state").mkdir()
    (tmp / "state" / "kubeconfig").write_text("")
    return bin_


def env_for(tmp: Path, bin_: Path, **more: str) -> dict:
    return {**{k: v for k, v in os.environ.items() if not k.startswith(("AUDIOCOOL_", "KUBECONFIG", "DOCKER_", "KIND"))},
            "AUDIOCOOL_KIND_STATE": str(tmp / "state"), "AUDIOCOOL_DOCKER_GPU_DIR": str(tmp / "docker-gpu"),
            "KIND": str(bin_ / "kind"), "PATH": f"{bin_}:{os.environ['PATH']}", **more}


def calls(bin_: Path) -> list[str]:
    return (bin_ / "calls.log").read_text().splitlines() if (bin_ / "calls.log").exists() else []


def made_with(tmp: Path, bin_: Path, gpus: str) -> None:
    """The cluster's config as up.sh --gpu writes it when it makes the cluster, with ``gpus``."""
    done = subprocess.run(["bash", "-c", f'source "{KIND}/env.sh"; cluster_config 1 "$STATE/cluster.yaml"'],
                          env=env_for(tmp, bin_, AUDIOCOOL_KIND_GPUS=gpus), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr


def up_gpu(tmp: Path, bin_: Path, **more: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(KIND / "up.sh"), "--gpu"], env=env_for(tmp, bin_, AUDIOCOOL_IMAGE="audiocool-desktop:x-cuda", **more),
                          capture_output=True, text=True, timeout=120)


def node_specs(bin_: Path) -> list[str]:
    return [c for c in calls(bin_) if c.startswith("docker exec") and "cdi generate" in c]


# ---------------------------------------------------------------------------------------------
# G1: a cluster keeps the GPUs it was made with


def test_up_again_without_naming_the_gpus_keeps_those_the_cluster_was_made_with(tmp_path):
    # Made with GPU 0 alone; up.sh --gpu run again, as docs/deploy/kind-reference.md ("GPUs") has it
    # for bringing the server back, without AUDIOCOOL_KIND_GPUS. It made the node's CDI spec of
    # every GPU of the machine, and the pod asked for values-gpu.yaml's two.
    bin_ = fakes(tmp_path, clusters=("audiocool-kind",), nodes=("audiocool-kind",))
    made_with(tmp_path, bin_, "0")
    up_gpu(tmp_path, bin_)
    (spec,) = node_specs(bin_)
    assert "--device-id=0 " in spec + " " and spec.count("--device-id") == 1, spec


def test_up_again_with_another_choice_is_refused(tmp_path):
    bin_ = fakes(tmp_path, clusters=("audiocool-kind",), nodes=("audiocool-kind",))
    made_with(tmp_path, bin_, "0")
    done = up_gpu(tmp_path, bin_, AUDIOCOOL_KIND_GPUS="3")
    assert done.returncode == 1
    assert "was made with the GPUs 0, not 3" in done.stderr and "down.sh" in done.stderr
    assert not node_specs(bin_)


def test_up_again_with_the_same_choice_goes_on(tmp_path):
    bin_ = fakes(tmp_path, clusters=("audiocool-kind",), nodes=("audiocool-kind",))
    made_with(tmp_path, bin_, "GPU-00000001,0")
    up_gpu(tmp_path, bin_, AUDIOCOOL_KIND_GPUS="0 GPU-00000001")
    (spec,) = node_specs(bin_)
    assert "--device-id=0" in spec and "--device-id=GPU-00000001" in spec


def test_a_new_cluster_takes_the_choice_given(tmp_path):
    bin_ = fakes(tmp_path)
    done = up_gpu(tmp_path, bin_, AUDIOCOOL_KIND_GPUS="5")
    assert "kind create cluster" in " ".join(calls(bin_)), done.stderr
    assert yaml.safe_load((tmp_path / "state" / "cluster.yaml").read_text())  # made
    assert "/var/run/nvidia-container-devices/5" in (tmp_path / "state" / "cluster.yaml").read_text()


# ---------------------------------------------------------------------------------------------
# G3: a GPU named twice


@pytest.mark.parametrize("gpus", ["0,0", "0 0", "GPU-1c2acf28,7,GPU-1c2acf28"])
def test_a_gpu_named_twice_is_refused(tmp_path, gpus):
    done = subprocess.run(["bash", "-c", f'source "{KIND}/env.sh"; cluster_config 1 "$STATE.yaml" && echo made'],
                          env={**{k: v for k, v in os.environ.items() if not k.startswith(("AUDIOCOOL_", "KUBECONFIG", "DOCKER_"))},
                               "AUDIOCOOL_KIND_STATE": str(tmp_path / "state"), "KIND": "/bin/false", "AUDIOCOOL_KIND_GPUS": gpus},
                          capture_output=True, text=True, timeout=60)
    assert done.returncode != 0 and "made" not in done.stdout
    assert "twice" in done.stderr


def test_a_gpu_named_by_its_index_and_its_uuid_is_refused(tmp_path):
    bin_ = fakes(tmp_path)
    done = up_gpu(tmp_path, bin_, AUDIOCOOL_KIND_GPUS="0,GPU-00000000")
    assert done.returncode == 1 and "names the GPU GPU-00000000 twice" in done.stderr
    assert not any("kind create cluster" in c for c in calls(bin_))


# ---------------------------------------------------------------------------------------------
# G2: down.sh empties only its own cluster's folder, once that cluster is gone


def down(tmp: Path, bin_: Path, data: Path, **more: str) -> tuple[subprocess.CompletedProcess, list[str]]:
    done = subprocess.run(["bash", str(KIND / "down.sh"), "--keep-state"], env=env_for(tmp, bin_, AUDIOCOOL_KIND_NODE_DATA=str(data), **more),
                          capture_output=True, text=True, timeout=60)
    return done, [c for c in calls(bin_) if c.startswith("docker run") and "/data/containerd" in c]


def node_data(tmp: Path, owner: str | None) -> Path:
    data = tmp / "node-data"
    (data / "containerd").mkdir(parents=True)
    (data / "local-path").mkdir()
    if owner is not None:
        (data / "cluster-name").write_text(owner + "\n")
    return data


def test_down_doesnt_empty_the_data_when_kind_cant_be_run(tmp_path):
    # kind can't be run (a wrong KIND, say): cluster_exists says no, and down.sh emptied the
    # running node's images and volumes.
    bin_ = fakes(tmp_path, nodes=("audiocool-kind",))
    data = node_data(tmp_path, "audiocool-kind")
    done, cleared = down(tmp_path, bin_, data, KIND="/nonexistent/kind")
    assert not cleared, done.stdout + done.stderr
    assert "can't be run" in done.stderr


def test_down_of_another_cluster_doesnt_empty_this_ones_data(tmp_path):
    # The shell still has the GPU cluster's AUDIOCOOL_KIND_NODE_DATA (env-gpu.sh exports it) when
    # down.sh is run for another cluster: the GPU cluster's folder was emptied under its node.
    bin_ = fakes(tmp_path, clusters=("audiocool-gpu",), nodes=("audiocool-gpu",))
    data = node_data(tmp_path, "audiocool-gpu")
    done, cleared = down(tmp_path, bin_, data, AUDIOCOOL_KIND_CLUSTER="audiocool-other")
    assert not cleared, done.stdout + done.stderr
    assert "is not audiocool-other's" in done.stderr


def test_down_doesnt_empty_the_data_of_a_node_that_is_still_there(tmp_path):
    # kind no longer lists the cluster, but docker still has its node container.
    bin_ = fakes(tmp_path, nodes=("audiocool-kind",))
    data = node_data(tmp_path, "audiocool-kind")
    done, cleared = down(tmp_path, bin_, data)
    assert not cleared, done.stdout + done.stderr
    assert "still there" in done.stderr


def test_down_doesnt_empty_a_folder_that_names_no_cluster(tmp_path):
    bin_ = fakes(tmp_path)
    data = node_data(tmp_path, None)
    done, cleared = down(tmp_path, bin_, data)
    assert not cleared and "says 'nothing'" in done.stderr


def test_down_empties_its_own_clusters_folder_once_the_cluster_is_gone(tmp_path):
    bin_ = fakes(tmp_path)
    data = node_data(tmp_path, "audiocool-kind")
    done, cleared = down(tmp_path, bin_, data)
    assert done.returncode == 0, done.stderr
    (clear,) = cleared
    assert f"-v {data}:/data" in clear and clear.endswith("-rf /data/containerd /data/local-path")
    assert not (data / "cluster-name").exists()


def test_the_folder_names_the_cluster_it_was_made_for(tmp_path):
    data = tmp_path / "disk" / "node"
    done = subprocess.run(["bash", "-c", f'source "{KIND}/env.sh"; cluster_config 1 "$STATE.yaml"'],
                          env={**{k: v for k, v in os.environ.items() if not k.startswith(("AUDIOCOOL_", "KUBECONFIG", "DOCKER_"))},
                               "AUDIOCOOL_KIND_STATE": str(tmp_path / "state"), "KIND": "/bin/false", "AUDIOCOOL_KIND_GPUS": "0",
                               "AUDIOCOOL_KIND_CLUSTER": "audiocool-gpu", "AUDIOCOOL_KIND_NODE_DATA": str(data)},
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert (data / "cluster-name").read_text() == "audiocool-gpu\n"
