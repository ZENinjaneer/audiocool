"""The image's lock files (docker/lock.sh writes them): each package hash-pinned and from the one
index it is tied to, at the versions requirements.txt and run.sh name, and no release that its
publisher has withdrawn. The same of the lock of Pandemonium's environment, which the models
volume installs (docker/pandemonium-lock.sh writes it from tools/pandemonium-requirements.txt),
and of the hybrid engine's two (docker/hybrid-lock.sh writes them from tools/sedicow- and
tools/cohere-requirements.txt), which tools/setup_hybrid.sh installs as the volume does, with
Pandemonium's for the hybrid's diarizer."""

from __future__ import annotations

import importlib.metadata
import re
import subprocess
from pathlib import Path

import pytest

DESKTOP = Path(__file__).resolve().parent.parent
PYPI = "https://pypi.org/simple"
PYTORCH = {"cpu": "https://download.pytorch.org/whl/cpu", "cuda": "https://download.pytorch.org/whl/cu128"}
#: What comes from PyTorch's index in each flavour; everything else comes from PyPI.
FROM_PYTORCH = {"cpu": {"torch"}, "cuda": {"torch", "triton"}}
#: Releases withdrawn (yanked) from PyPI that a pin could still name. PyAV: "Memory corruption
#: (double free) when decoding audio with custom channel layouts" (test_audio.py has the case).
WITHDRAWN = {"av": {"18.1.0", "19.0.0", "19.0.1"}}


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def read_lock(flavour: str) -> dict[str, dict]:
    """name -> {"version", "hashes", "index"} as the lock file has them."""
    out: dict[str, dict] = {}
    name = None
    for line in (DESKTOP / "docker" / f"requirements-{flavour}.lock").read_text().splitlines():
        if m := re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)", line):
            name = norm(m.group(1))
            out[name] = {"version": m.group(2), "hashes": [], "index": None}
        elif name and (m := re.match(r"^\s+--hash=sha256:([0-9a-f]{64})", line)):
            out[name]["hashes"].append(m.group(1))
        elif name and (m := re.match(r"^\s+# from (\S+)$", line)):
            out[name]["index"] = m.group(1)
    return out


def pins() -> dict[str, str]:
    """requirements.txt's pins above its tests: name (extras left off) -> version."""
    text = (DESKTOP / "requirements.txt").read_text().split("# Tests")[0]
    found = {}
    for line in text.splitlines():
        if m := re.match(r"^([A-Za-z0-9._-]+)(\[[^]]*\])?==([^\s#]+)", line):
            found[norm(m.group(1))] = m.group(3)
    return found


@pytest.mark.parametrize("flavour", ["cpu", "cuda"])
def test_every_package_is_hashed_and_from_its_own_index(flavour):
    lock = read_lock(flavour)
    assert len(lock) > 50
    for name, entry in lock.items():
        assert entry["hashes"], f"{name} has no hash"
        want = PYTORCH[flavour] if name in FROM_PYTORCH[flavour] else PYPI
        assert entry["index"] == want, f"{name} is from {entry['index']}, not {want}"


@pytest.mark.parametrize("flavour", ["cpu", "cuda"])
def test_the_lock_has_what_requirements_and_run_sh_name(flavour):
    lock = read_lock(flavour)
    for name, version in pins().items():
        assert name in lock, f"{name} isn't in the {flavour} lock"
        assert lock[name]["version"] == version, f"{name}: requirements.txt says {version}, the lock {lock[name]['version']}"
    assert {"pyjwt", "cryptography"} <= set(pins()), "sign-in's packages are in requirements.txt"
    torch = re.search(r'^TORCH_VERSION="([^"]+)"$', (DESKTOP / "run.sh").read_text(), re.M).group(1)
    assert lock["torch"]["version"] == f"{torch}+{'cpu' if flavour == 'cpu' else 'cu128'}"


@pytest.mark.parametrize("flavour", ["cpu", "cuda"])
def test_the_dockerfile_installs_from_the_indexes_the_lock_names(flavour):
    dockerfile = (DESKTOP / "Dockerfile").read_text()
    assert f"{flavour}) index={PYTORCH[flavour]} ;;" in dockerfile
    assert f"--index-url {PYPI}" in dockerfile and "--require-hashes --no-deps" in dockerfile


def test_no_withdrawn_release_is_pinned_or_installed():
    locks = {flavour: read_lock(flavour) for flavour in ("cpu", "cuda")}
    for name, bad in WITHDRAWN.items():
        assert pins().get(name) not in bad, f"requirements.txt pins a withdrawn {name}"
        for flavour, lock in locks.items():
            assert lock[name]["version"] not in bad, f"the {flavour} lock has a withdrawn {name}"
        assert importlib.metadata.version(name) not in bad, f"this environment has a withdrawn {name}"


PANDEMONIUM_LOCK = DESKTOP / "docker" / "requirements-pandemonium.lock"


def read_pandemonium_lock() -> dict[str, dict]:
    """name -> {"version" or "url", "hashes", "index"} as the lock of Pandemonium's environment has them."""
    out: dict[str, dict] = {}
    name = None
    for line in PANDEMONIUM_LOCK.read_text().splitlines():
        if m := re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(==| @ )(\S+)", line):
            name = norm(m.group(1))
            out[name] = {"version" if m.group(2) == "==" else "url": m.group(3), "hashes": [], "index": None}
        elif name and (m := re.match(r"^\s+--hash=sha256:([0-9a-f]{64})", line)):
            out[name]["hashes"].append(m.group(1))
        elif name and (m := re.match(r"^\s+# from (\S+)$", line)):
            out[name]["index"] = m.group(1)
    return out


def pandemonium_pins() -> dict[str, str]:
    """tools/pandemonium-requirements.txt: name -> version, or the address NeMo is installed from."""
    found = {}
    for line in (DESKTOP / "tools" / "pandemonium-requirements.txt").read_text().splitlines():
        if m := re.match(r"^([A-Za-z0-9._-]+)(\[[^]]*\])?(==| @ )(\S+)$", line.split(" #")[0].strip()):
            found[norm(m.group(1))] = m.group(4)
    return found


def test_the_pandemonium_lock_has_what_its_requirements_name_each_hashed():
    lock, pins = read_pandemonium_lock(), pandemonium_pins()
    assert len(pins) > 150 and set(lock) == set(pins)
    commit = re.fullmatch(r"git\+https://github\.com/NVIDIA/NeMo\.git@([0-9a-f]{40})", pins.pop("nemo-toolkit")).group(1)
    # NeMo is GitHub's archive of the same commit, checked by one SHA-256 (an archive GitHub makes
    # again on each request has come out the same, byte for byte).
    nemo = lock.pop("nemo-toolkit")
    assert nemo["url"] == f"https://github.com/NVIDIA/NeMo/archive/{commit}.tar.gz" and len(nemo["hashes"]) == 1
    for name, version in pins.items():
        assert lock[name].get("version") == version, f"{name}: the requirements say {version}, the lock {lock[name]}"
        assert lock[name]["hashes"], f"{name} has no hash"
        assert lock[name]["index"] == PYPI, f"{name} is from {lock[name]['index']}, not {PYPI}"
    assert {"torch", "setuptools", "sentencepiece"} <= set(lock)
    for name, bad in WITHDRAWN.items():
        assert lock.get(name, {}).get("version") not in bad, f"the Pandemonium lock has a withdrawn {name}"


def test_the_image_carries_the_pandemonium_lock_where_the_volume_reads_it():
    from audiocool_desktop import model_volume

    assert model_volume.LOCK == PANDEMONIUM_LOCK
    # In the image the package sits in /opt/audiocool/desktop, and the locks of the environments
    # the volume makes beside it as here (Pandemonium's, and the hybrid engine's two of its own).
    dockerfile = (DESKTOP / "Dockerfile").read_text()
    assert "COPY audiocool_desktop /opt/audiocool/desktop/audiocool_desktop" in dockerfile
    copy = re.search(r"^COPY (docker/requirements-pandemonium\.lock .*?) (\S+)$", dockerfile.replace("\\\n", " "), re.M)
    assert copy and copy.group(2) == "/opt/audiocool/desktop/docker/"
    locks = {Path(e.lock).name for e in model_volume.environments().values()}
    assert locks == {"requirements-pandemonium.lock", "requirements-sedicow.lock", "requirements-cohere.lock"}
    assert set(copy.group(1).split()) == {f"docker/{name}" for name in locks}
    assert {f"!docker/{name}" for name in locks} <= set((DESKTOP / ".dockerignore").read_text().splitlines())


def test_the_volume_installs_the_code_at_the_commit_setup_pandemonium_sh_names():
    from audiocool_desktop import model_volume

    commit = re.search(r'^CODE_COMMIT="([0-9a-f]{40})"$', (DESKTOP / "tools" / "setup_pandemonium.sh").read_text(), re.M).group(1)
    assert model_volume.CODE_COMMIT == commit
    assert model_volume.CODE.url == f"https://github.com/BUTSpeechFIT/Pandemonium/archive/{commit}.tar.gz"
    assert re.fullmatch(r"[0-9a-f]{64}", model_volume.CODE.sha256) and model_volume.CODE.size > 1_000_000


def test_the_cuda_image_has_a_c_compiler_for_pandemonium_and_the_cpu_image_none():
    # Triton, under Pandemonium's PyTorch, builds its CUDA driver module and NeMo's Triton kernels
    # with a C compiler when they are first used; without one the engine fails on a GPU. A C++
    # one builds SE-DiCoW's meeteval where the models Job makes the hybrid engine's environment.
    dockerfile = (DESKTOP / "Dockerfile").read_text()
    run = re.search(r'^RUN if \[ "\$FLAVOUR" = cuda \]; then \\\n(.*?)^    fi$', dockerfile, re.S | re.M).group(1)
    assert "--no-install-recommends gcc=4:14.2.0-1 g++=4:14.2.0-1 libc6-dev=2.41-12+deb13u6" in run
    assert "rm -rf /var/lib/apt/lists/*" in run
    # After the packages' layer, so that changing it never builds that layer (7.7 GB) again.
    assert dockerfile.index("COPY --from=packages /opt/venv /opt/venv") < dockerfile.index('RUN if [ "$FLAVOUR" = cuda ]')


#: The hybrid engine's environments that have locks of their own (its diarizer's is Pandemonium's):
#: their Python, and the PyTorch index and the packages that come from it.
HYBRID = {"sedicow": ("3.12", "https://download.pytorch.org/whl/cu130", {"torch", "torchaudio", "triton"}),
          "cohere": ("3.12", "https://download.pytorch.org/whl/cu128", {"torch", "triton"})}


def hybrid_pins(env: str) -> dict[str, str]:
    """tools/<env>-requirements.txt: name -> version."""
    found = {}
    for line in (DESKTOP / "tools" / f"{env}-requirements.txt").read_text().splitlines():
        if m := re.match(r"^([A-Za-z0-9._-]+)==(\S+)$", line.split(" #")[0].strip()):
            found[norm(m.group(1))] = m.group(2)
    return found


@pytest.mark.parametrize("env", sorted(HYBRID))
def test_the_hybrid_locks_have_what_their_requirements_name_each_hashed_and_from_its_index(env):
    python, index, from_pytorch = HYBRID[env]
    lock, pins = read_lock(env), hybrid_pins(env)
    assert len(pins) > 50 and set(lock) == set(pins)
    for name, version in pins.items():
        assert lock[name]["version"] == version, f"{name}: the requirements say {version}, the lock {lock[name]['version']}"
        assert lock[name]["hashes"], f"{name} has no hash"
        want = index if name in from_pytorch else PYPI
        assert lock[name]["index"] == want, f"{name} is from {lock[name]['index']}, not {want}"
    assert from_pytorch <= set(lock) and {"transformers", "huggingface-hub"} <= set(lock)
    for name, bad in WITHDRAWN.items():
        assert lock.get(name, {}).get("version") not in bad, f"the {env} lock has a withdrawn {name}"
    # Locked for the Python the setup script makes the environment with, and the image has.
    head = (DESKTOP / "docker" / f"requirements-{env}.lock").read_text().split("\n\n")[0]
    assert f"Python {python}." in " ".join(head.replace("#", " ").split())
    assert f'lock {env} {python} {index} "{" ".join(sorted(from_pytorch))}"' in (DESKTOP / "docker" / "hybrid-lock.sh").read_text()
    assert f'venv "$DIR/{env}" {python}' in (DESKTOP / "tools" / "setup_hybrid.sh").read_text()


def setup_hybrid_part(lock: Path, index: str, *names: str) -> list[str]:
    """The packages tools/setup_hybrid.sh's own ``part`` takes of ``lock`` for ``index`` (and of
    those, ``names``), by their names as ``norm`` has them."""
    script = (DESKTOP / "tools" / "setup_hybrid.sh").read_text()
    part = re.search(r"^part\(\) \{.*?^\}$", script, re.S | re.M).group(0)
    out = subprocess.run(["bash", "-c", f'{part}\npart "$@"', "part", str(lock), index, *names],
                         capture_output=True, text=True, timeout=60, check=True)
    return [norm(m.group(1)) for line in out.stdout.splitlines() if (m := re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)", line))]


def test_setup_hybrid_sh_installs_each_environment_from_its_lock_with_hashes():
    """The hybrid's diarizer's environment is installed from Pandemonium's lock, as the models
    volume installs it: every file hashed, PyTorch from PyPI, NeMo from GitHub's archive of its
    commit, built with the lock's setuptools. (A review of the hybrid engine, 3: it was installed
    from Pandemonium's requirements, without hashes.)"""
    script = (DESKTOP / "tools" / "setup_hybrid.sh").read_text()
    assert 'NEMO_LOCK="$HERE/docker/requirements-pandemonium.lock"' in script and "requirements.txt" not in script
    assert 'install_lock "$DIR/nemo/bin/python" "$NEMO_LOCK" "" "setuptools"' in script
    assert "--require-hashes" in script and "--no-deps" in script
    assert sorted(setup_hybrid_part(PANDEMONIUM_LOCK, PYPI)) == sorted(read_pandemonium_lock())  # NeMo's archive too
    assert setup_hybrid_part(PANDEMONIUM_LOCK, PYPI, "setuptools") == ["setuptools"]
    for env, (_, index, from_pytorch) in HYBRID.items():
        lock = DESKTOP / "docker" / f"requirements-{env}.lock"
        assert set(setup_hybrid_part(lock, index)) == from_pytorch
        assert set(setup_hybrid_part(lock, PYPI)) == set(read_lock(env)) - from_pytorch
