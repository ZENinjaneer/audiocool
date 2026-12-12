"""The image's lock files (docker/lock.sh writes them): each package hash-pinned and from the one
index it is tied to, at the versions requirements.txt and run.sh name, and no release that its
publisher has withdrawn. The same of the lock of Pandemonium's environment, which the models
volume installs (docker/pandemonium-lock.sh writes it from tools/pandemonium-requirements.txt)."""

from __future__ import annotations

import importlib.metadata
import re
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
    # In the image the package sits in /opt/audiocool/desktop, and the lock beside it as here.
    assert "COPY audiocool_desktop /opt/audiocool/desktop/audiocool_desktop" in (DESKTOP / "Dockerfile").read_text()
    assert ("COPY docker/requirements-pandemonium.lock /opt/audiocool/desktop/docker/requirements-pandemonium.lock"
            in (DESKTOP / "Dockerfile").read_text())
    assert "!docker/requirements-pandemonium.lock" in (DESKTOP / ".dockerignore").read_text().splitlines()


def test_the_volume_installs_the_code_at_the_commit_setup_pandemonium_sh_names():
    from audiocool_desktop import model_volume

    commit = re.search(r'^CODE_COMMIT="([0-9a-f]{40})"$', (DESKTOP / "tools" / "setup_pandemonium.sh").read_text(), re.M).group(1)
    assert model_volume.CODE_COMMIT == commit
    assert model_volume.CODE.url == f"https://github.com/BUTSpeechFIT/Pandemonium/archive/{commit}.tar.gz"
    assert re.fullmatch(r"[0-9a-f]{64}", model_volume.CODE.sha256) and model_volume.CODE.size > 1_000_000


def test_the_cuda_image_has_a_c_compiler_for_pandemonium_and_the_cpu_image_none():
    # Triton, under Pandemonium's PyTorch, builds its CUDA driver module and NeMo's Triton kernels
    # with a C compiler when they are first used; without one the engine fails on a GPU.
    dockerfile = (DESKTOP / "Dockerfile").read_text()
    run = re.search(r'^RUN if \[ "\$FLAVOUR" = cuda \]; then \\\n(.*?)^    fi$', dockerfile, re.S | re.M).group(1)
    assert "--no-install-recommends gcc=4:14.2.0-1 libc6-dev=2.41-12+deb13u6" in run
    assert "rm -rf /var/lib/apt/lists/*" in run
    # After the packages' layer, so that changing it never builds that layer (7.7 GB) again.
    assert dockerfile.index("COPY --from=packages /opt/venv /opt/venv") < dockerfile.index('RUN if [ "$FLAVOUR" = cuda ]')
