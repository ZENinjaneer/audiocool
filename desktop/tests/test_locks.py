"""The image's lock files (docker/lock.sh writes them): each package hash-pinned and from the one
index it is tied to, at the versions requirements.txt and run.sh name, and no release that its
publisher has withdrawn."""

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
