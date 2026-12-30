"""Fills a folder with the models the server uses, for a server that is not to download them.

On a computer of its own the server downloads each model the first time it is needed. In a
cluster it doesn't: its models are on a volume that was filled once, by this, and it runs with
``HF_HUB_OFFLINE=1`` and no way out to the internet. The folder holds the Hugging Face cache
(``huggingface/``, the server's ``$HF_HOME``), the summary model with llama.cpp
(``summaries/``, the server's ``desktop/.cache/summaries``) and the environments of the optional
engines that run in environments of their own: Pandemonium's (``pandemonium/``, whose Python
``$AUDIOCOOL_PANDEMONIUM_PYTHON`` names) and the hybrid engine's three (``nemo/``, ``sedicow/``
and ``cohere/``: ``$AUDIOCOOL_NEMOTRON_PYTHON``, ``$AUDIOCOOL_SE_DICOW_PYTHON`` and
``$AUDIOCOOL_COHERE_PYTHON``), laid out as the server would have laid them out itself, and
``audiocool-models.json``, which says what is there and every file's size and SHA-256.

Two kinds of model go in:

- **Parts the server pins itself**: the text reader, the voiceprint model, the summary model and
  llama.cpp, Pandemonium's two models with its environment, and the hybrid engine's four with
  its three. Each file is fetched at the revision the server pins and checked against the size
  and SHA-256 it checks them against (``screenread``, ``people``, ``summaries``,
  ``engines/pandemonium_worker``, ``engines/hybrid_worker``); each environment's packages are the
  ones its lock in ``docker/`` pins, each by its SHA-256.
- **Speech models, named when the folder is filled**: ``--speech REPO@REVISION``, a Hugging Face
  repository at a commit. The server loads a speech model by its name at whatever revision its
  cache calls "main", and doesn't pin one, so which models and revisions go in is the filler's
  choice. Of each, the files Transformers loads (``models_cache.ALLOW``) are fetched, and each
  is checked against what the commit says it is: its SHA-256 for a file kept in LFS, its git
  object id for any other. The cache is then told that the revision is "main".

    python -m audiocool_desktop.model_volume list
    python -m audiocool_desktop.model_volume fetch  --into DIR [PART ...] [--speech REPO@REVISION ...] [--from-cache HUB]
    python -m audiocool_desktop.model_volume verify --into DIR
    python -m audiocool_desktop.model_volume wait   --into DIR [PART ...] [--speech REPO@REVISION ...] [--timeout SECONDS]
    python -m audiocool_desktop.model_volume bundle --out FILE.tar [PART ...] [--speech REPO@REVISION ...] [--from-cache HUB]
    python -m audiocool_desktop.model_volume unpack SOURCE --into DIR [--sha256 HEX] [--wait SECONDS]

``--from-cache`` copies from another Hugging Face cache (a ``hub`` folder) what it holds at those
revisions, checked the same way, before downloading anything. ``bundle`` is for a cluster that
can't reach the internet: it fills a folder on a machine that can and writes it as one tar with a
``FILE.tar.sha256`` beside it; ``unpack`` checks the tar, unpacks it beside the folder's contents,
checks every file again and only then moves them in. Its SOURCE is a file (one copied into the
volume, say, which ``--wait`` waits for) or an http(s) address inside the cluster's network.
``$HF_ENDPOINT`` points the downloads at a mirror of Hugging Face instead of huggingface.co.

An environment is made with the Python this one was made from (in the image, the python:3.12
base's ``/usr/local/bin/python3.12``, which the models Job and the server's pod both have) and
its packages are installed by pip from PyPI, PyTorch's index and GitHub, so a volume or a bundle
with the ``pandemonium`` or ``hybrid`` part is filled in the image itself (``docker run ...
python -m audiocool_desktop.model_volume ...``): one made with another Python is refused.
"""

from __future__ import annotations

import argparse
import csv
import fnmatch
import hashlib
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .summaries import Download

log = logging.getLogger("audiocool_desktop.model_volume")

MANIFEST = "audiocool-models.json"
HF = "huggingface"  # the server's $HF_HOME, under the folder
SUMMARIES = "summaries"  # the server's desktop/.cache/summaries, under the folder
PANDEMONIUM = "pandemonium"  # the optional Pandemonium engine's environment, under the folder
COMMIT = re.compile(r"[0-9a-f]{40}")
PYPI = "https://pypi.org/simple"  # where a lock's packages come from, unless it says another index
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*")

#: The packages of Pandemonium's environment, each pinned with its SHA-256: the pins of
#: tools/pandemonium-requirements.txt (what tools/setup_pandemonium.sh installs), written by
#: docker/pandemonium-lock.sh. The image has it in the same place beside the package.
LOCK = Path(__file__).resolve().parent.parent / "docker" / "requirements-pandemonium.lock"
#: Pandemonium's inference code (``demo/pipeline.py`` and ``demo/pandemonium/``, which the worker
#: imports), at the commit tools/setup_pandemonium.sh fetches with git: here as GitHub's archive
#: of that commit, as the image has no git.
CODE_COMMIT = "1905ceb7fc0d6516278fcd30addba29bcaeb8083"
CODE = Download(f"https://github.com/BUTSpeechFIT/Pandemonium/archive/{CODE_COMMIT}.tar.gz", 11_059_641,
                "0ae0934ddff9a5a0cd029458eb512932455a2a791eecb882dd77e761d382283c", f"Pandemonium-{CODE_COMMIT}.tar.gz")
#: What the archive unpacks into, in the environment's folder.
CODE_DIR = f"Pandemonium-{CODE_COMMIT}"
#: Every file of the environment with its size and SHA-256, written once it is made: what
#: ``verify`` checks it against.
LISTING = "audiocool-environment.json"
#: The file that puts Pandemonium's code on the environment's path, as setup_pandemonium.sh does.
PTH = "audiocool-pandemonium.pth"
#: About what the environment takes on the volume (its packages, the code and the listing: 6.9 GB
#: as the image's Python makes it), and what its making takes besides while it goes on: pip's
#: downloads (3.3 GB) and builds, in TMP_DIR.
ENVIRONMENT_BYTES = 6_900_000_000
INSTALL_BYTES = 4_500_000_000
#: pip's temporary files while the environment is made, under the folder: a few GB, which the
#: temporary folder of the models Job's pod may not have room for.
TMP_DIR = ".tmp-pandemonium"

#: The hybrid engine's three environments (docs/desktop/engines.md, "Set up the hybrid"), each in
#: the folder of its name: NeMo's, for Nemotron 3 Diarization, made from Pandemonium's lock but
#: without Pandemonium's code, which it doesn't run; SE-DiCoW's, with BUT's inference code for it;
#: and Cohere Transcribe 2.0's. docker/hybrid-lock.sh writes the last two's locks.
NEMO, SEDICOW, COHERE = "nemo", "sedicow", "cohere"
SEDICOW_LOCK = LOCK.parent / "requirements-sedicow.lock"
COHERE_LOCK = LOCK.parent / "requirements-cohere.lock"
#: The files BUT's patch to TS-ASR-Whisper changes, each with its SHA-256 once it is applied: what
#: ``patch -p1`` makes of them, so that the code on the volume is the code tools/setup_hybrid.sh
#: puts together.
TS_ASR_WHISPER_PATCHED = (
    ("src/data/local_datasets.py", "c69f290b6c01b375f381d3c2943a3dab646e87ab88de907689ce2d539fb68c92"),
    ("src/train.py", "81329b870b63cb268fc525817f4734c9c545c139f73f527a65f172e7fbd4460d"),
    ("src/utils/evaluation.py", "bb3b05dc1b237eebb36d26921071b1f7ecf24baf4a5be02c73c3f9c35043b59f"),
    ("src/utils/training_args.py", "abd350775b4bbb1bf61c8530465e18808940965e072682b91cd7ee953457fe29"),
    ("src/utils/wer.py", "65da2468c5081ef51dd43bb7de6b8d8f6005471c4b268236e091a48deff70211"),
)
#: About what each takes on the volume (as measured: 6.88, 5.78 and 7.06 GB), and what its making
#: takes besides (as for Pandemonium's).
NEMO_BYTES, SEDICOW_BYTES, COHERE_BYTES = 6_900_000_000, 5_800_000_000, 7_100_000_000


@dataclass(frozen=True)
class Member:
    """A file in a pinned archive, checked by its SHA-256 once it is taken out."""

    archive: Download
    name: str  # its path in the archive
    sha256: str


@dataclass(frozen=True)
class Code:
    """Code an environment runs that comes as no package: GitHub's archive of a commit (the image
    has no git), checked by its size and SHA-256, unpacked into the environment's folder, compiled
    there, and put on the environment's path by a .pth file, as the engine's setup script would.
    Patches to it are applied as ``patch -p1`` would apply them (``apply_patch``), and each file
    they change must then have the SHA-256 ``patched`` gives it; other files are copied into it."""

    archive: Download
    folder: str  # what the archive unpacks into, in the environment's folder
    path: str  # the folder in that which goes on the environment's path ("" for that one itself)
    pth: str  # the .pth file in the environment's site-packages that puts it there
    patches: tuple[Member, ...] = ()
    #: Each file the patches change, by its path in the code, with its SHA-256 once they are applied.
    patched: tuple[tuple[str, str], ...] = ()
    #: Files copied into it: each from its archive, to its path in the code.
    adds: tuple[tuple[Member, str], ...] = ()

    def members(self) -> tuple[Member, ...]:
        return self.patches + tuple(member for member, _ in self.adds)


@dataclass(frozen=True)
class Environment:
    """A Python environment of an engine's own on the volume, for packages that the server's own
    can't hold beside its own (another PyTorch, NeMo): made with the image's Python from a lock in
    the image, every package checked by pip against its SHA-256 (``fetch_environment``)."""

    name: str  # its folder, under the volume's
    what: str  # what it is called, in what is said of it
    lock: Path
    code: tuple[Code, ...] = ()
    #: About what it takes on the volume, and what its making takes besides while it goes on
    #: (pip's downloads and builds, in ``tmp``).
    bytes: int = 0
    install_bytes: int = 0
    #: The lock's packages that the ones that come as source are built with, installed before
    #: them, each as it was built (a wheel): the rest are then built in the environment itself,
    #: with these, so that nothing unpinned is fetched to build them. Empty: every package comes
    #: built.
    first: tuple[str, ...] = ()

    @property
    def tmp(self) -> str:
        """pip's temporary files while it is made, under the volume's folder (for Pandemonium's, TMP_DIR)."""
        return f".tmp-{self.name}"


def environments() -> dict[str, Environment]:
    """The environments that parts of the volume carry, by name, each in the folder of its name:
    made from the pins in the image when asked for (so tests can put stand-ins in their place)."""
    from .engines.hybrid_worker import TS_ASR_WHISPER, TS_ASR_WHISPER_FROM_BUT  # (the standard library only)

    url, size, digest = TS_ASR_WHISPER
    commit = url.rsplit("/", 1)[1].removesuffix(".tar.gz")
    but = {Path(name).name: Member(CODE, f"{CODE_DIR}/{name}", sha) for name, sha in TS_ASR_WHISPER_FROM_BUT.items()}
    patch = but.pop("ts-asr-whisper.patch")
    ts_asr_whisper = Code(Download(url, size, digest, f"TS-ASR-Whisper-{commit}.tar.gz"), f"TS-ASR-Whisper-{commit}", "src",
                          "audiocool-ts-asr-whisper.pth", patches=(patch,), patched=TS_ASR_WHISPER_PATCHED,
                          adds=tuple((item, f"configs/decode/{name}") for name, item in but.items()))
    return {e.name: e for e in (
        Environment(PANDEMONIUM, "Pandemonium's environment", LOCK, (Code(CODE, CODE_DIR, "demo", PTH),),
                    ENVIRONMENT_BYTES, INSTALL_BYTES, first=("setuptools",)),
        Environment(NEMO, "NeMo's environment (Nemotron 3 Diarization's)", LOCK, (), NEMO_BYTES, INSTALL_BYTES,
                    first=("setuptools",)),
        Environment(SEDICOW, "SE-DiCoW's environment", SEDICOW_LOCK, (ts_asr_whisper,), SEDICOW_BYTES, INSTALL_BYTES,
                    first=("setuptools", "wheel", "cython", "numpy")),
        Environment(COHERE, "Cohere Transcribe 2.0's environment", COHERE_LOCK, (), COHERE_BYTES, INSTALL_BYTES),
    )}


@dataclass(frozen=True)
class HubRepo:
    """Files of one Hugging Face repository at one commit."""

    repo: str
    revision: str
    #: name -> (size, SHA-256). Empty for a speech model until its files are known.
    files: dict[str, tuple[int, str]] = field(default_factory=dict)
    #: A speech model: the server loads it by name, so its cache says the revision is "main".
    speech: bool = False

    @property
    def size(self) -> int:
        return sum(size for size, _ in self.files.values())


@dataclass(frozen=True)
class Part:
    name: str
    what: str
    repos: tuple[HubRepo, ...] = ()
    summaries: bool = False  # llama.cpp and the summary model
    #: The environments of its own that it carries (``environments``), by name: Pandemonium's, its
    #: models being its repos.
    environments: tuple[str, ...] = ()

    @property
    def size(self) -> int:
        """Its size on the volume: to the byte but for its environments, which are about that."""
        from . import summaries

        known = environments()
        return (sum(r.size for r in self.repos) + (summaries.LLAMA.size + summaries.MODEL.size if self.summaries else 0)
                + sum(known[name].bytes for name in self.environments))

    @property
    def install_bytes(self) -> int:
        """What the making of its environments takes besides, at most, while it goes on."""
        known = environments()
        return max((known[name].install_bytes for name in self.environments), default=0)


def parts() -> dict[str, Part]:
    """The parts the server pins itself, from the pins it checks their files against. (The
    voice-activity model needs nothing here: it is inside the silero-vad package.)"""
    from . import people, screenread
    from .engines import hybrid_worker, pandemonium_worker  # (the workers import no more than the standard library)

    voice_repo, voice_rev, voice_file, voice_size, voice_sha = people.MODEL

    def repos(files: dict) -> tuple[HubRepo, ...]:
        by_repo: dict[tuple[str, str], dict[str, tuple[int, str]]] = {}
        for repo, rev, name, size, digest in files.values():
            by_repo.setdefault((repo, rev), {})[name] = (size, digest)
        return tuple(HubRepo(repo, rev, files) for (repo, rev), files in by_repo.items())

    return {p.name: p for p in (
        Part("text-reader", "PaddleOCR's text finder and reader: names and slides on a meeting's screen",
             tuple(HubRepo(repo, rev, dict(files)) for repo, rev, files in (screenread.FIND, screenread.RECOGNIZE))),
        Part("voiceprint", "The phone's voiceprint model: the voice library",
             (HubRepo(voice_repo, voice_rev, {voice_file: (voice_size, voice_sha)}),)),
        Part("summaries", "Gemma 4 26B and llama.cpp's CUDA build: summaries and recaps (needs a GPU)", summaries=True),
        Part("pandemonium", "Pandemonium and Nemotron 3 Diarization with their own environment (PyTorch 2.14, NeMo): "
             "meetings speaker by speaker (needs a GPU)", repos(pandemonium_worker.FILES), environments=(PANDEMONIUM,)),
        Part("hybrid", "Cohere Transcribe 2.0, SE-DiCoW, Nemotron 3 Diarization and the Qwen3 aligner with three "
             "environments of their own: meetings speaker by speaker, where people talk at once too (needs a GPU)",
             repos(hybrid_worker.FILES), environments=(NEMO, SEDICOW, COHERE)),
    )}


def choose(names: list[str]) -> list[Part]:
    known = parts()
    out = []
    for name in names:
        if name not in known:
            raise SystemExit(f"no part called {name!r}: there are {', '.join(known)} (speech models go in with --speech)")
        if known[name] not in out:
            out.append(known[name])
    return out


def speech_repo(given: str) -> HubRepo:
    """A speech model from ``REPO@REVISION``, the revision a commit's full id."""
    repo, _, revision = given.partition("@")
    if not REPO.fullmatch(repo) or ".." in repo:
        raise SystemExit(f"{given!r}: the repository must be written owner/name")
    if not COMMIT.fullmatch(revision):
        raise SystemExit(f"{given!r}: the revision must be a commit's 40 hex digits (a branch or tag can move)")
    return HubRepo(repo, revision, speech=True)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(8 << 20):
            h.update(block)
    return h.hexdigest()


def git_blob_id(path: Path) -> str:
    """The id git gives the file's content: what a commit says of a file not kept in LFS."""
    h = hashlib.sha1(f"blob {path.stat().st_size}\0".encode())
    with open(path, "rb") as f:
        while block := f.read(8 << 20):
            h.update(block)
    return h.hexdigest()


def hub_dir(root: Path, repo: str) -> Path:
    """A repository's folder in the Hugging Face cache under root."""
    return root / HF / "hub" / ("models--" + repo.replace("/", "--"))


def hub_file(root: Path, repo: HubRepo, name: str) -> Path:
    return hub_dir(root, repo.repo) / "snapshots" / repo.revision / name


def checked(path: Path, size: int, digest: str) -> str | None:
    """What is wrong with the file at path, or None if it is the one pinned."""
    if not path.is_file():
        return f"{path} is missing"
    if path.stat().st_size != size:
        return f"{path} has {path.stat().st_size} bytes, not {size}"
    if sha256(path) != digest:
        return f"{path} is not the file pinned (its SHA-256 differs)"
    return None


def wanted(name: str) -> bool:
    """Whether Transformers loads a file of this name (what the server downloads of a speech model)."""
    from .models_cache import ALLOW

    return any(fnmatch.fnmatch(name, pattern) for pattern in ALLOW)


def llama_archive(root: Path) -> Path:
    """llama.cpp's archive as it was downloaded: kept, so that what was unpacked from it can be checked."""
    from . import summaries

    return root / SUMMARIES / summaries.LLAMA.name


# ---- The manifest ----


def read_manifest(root: Path) -> dict:
    try:
        data = json.loads((root / MANIFEST).read_text())
    except (OSError, ValueError):
        return {"format": 1, "parts": {}, "speech": {}}
    if not isinstance(data, dict):
        return {"format": 1, "parts": {}, "speech": {}}
    data.setdefault("parts", {})
    data.setdefault("speech", {})
    return data


def write_manifest(root: Path, chosen: list[Part], speech: list[HubRepo], made: dict[str, dict[str, dict]] | None = None) -> None:
    """Adds what was filled in to what the folder's manifest says is there. ``made``: what is
    recorded of each part's environments (``environment_record``), by part and environment. The
    environment named as its part is recorded as its "environment", as on a volume filled before
    a part could carry more than one; any other under "environments"."""
    data = read_manifest(root)
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for part in chosen:
        entry = {"bytes": part.size, "at": at, "repos": {r.repo: r.revision for r in part.repos}}
        records = {name: record for name, record in ((made or {}).get(part.name) or {}).items() if name in part.environments}
        if records:
            entry["bytes"] = sum(r.size for r in part.repos) + sum(int(record.get("bytes") or 0) for record in records.values())
            for name, record in records.items():
                if name == part.name:
                    entry["environment"] = record
                else:
                    entry.setdefault("environments", {})[name] = record
        data["parts"][part.name] = entry
    for repo in speech:
        data["speech"][repo.repo] = {"revision": repo.revision, "at": at, "bytes": repo.size,
                                     "files": {name: [size, digest] for name, (size, digest) in sorted(repo.files.items())}}
    save_manifest(root, data)


def save_manifest(root: Path, data: dict) -> None:
    path = root / MANIFEST
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)


def forget(root: Path, name: str) -> None:
    """Takes a part out of the folder's manifest, before what it is on the volume is replaced:
    until it is whole again, nothing waits for it in vain or takes it for there."""
    data = read_manifest(root)
    if data["parts"].pop(name, None) is not None:
        save_manifest(root, data)


def entry_environment(entry: dict | None, part: str, name: str | None = None) -> dict | None:
    """What a manifest's entry of a part records of one of its environments (``name``; by default
    the one named as the part), if anything (``write_manifest`` says where)."""
    if not isinstance(entry, dict):
        return None
    name = name or part
    others = entry.get("environments")
    made = entry.get("environment") if name == part else others.get(name) if isinstance(others, dict) else None
    return made if isinstance(made, dict) else None


def recorded_environment(root: Path, name: str = PANDEMONIUM, environment: str | None = None) -> dict | None:
    """What the folder's manifest records of a part's environment (``environment``; by default
    the one named as the part), if anything."""
    return entry_environment(read_manifest(root)["parts"].get(name), name, environment)


def made_environment(root: Path, name: str) -> dict | None:
    """What the folder's manifest records of an environment, under whichever part carries it (more
    than one can: NeMo's is Pandemonium's and the hybrid's), one of this image's first; failing
    that, what its own listing says, if the folder has one (``listed_environment``)."""
    environment = environments().get(name)
    records = [made for part, entry in read_manifest(root)["parts"].items()
               if (made := entry_environment(entry, part, name)) is not None]
    current = [made for made in records if environment is not None and environment_current(made, environment)]
    return (current or records or [listed_environment(root / name)])[0]


def listed_environment(folder: Path) -> dict | None:
    """What a manifest would record of the environment in the folder, from its own listing: for one
    whose parts the manifest no longer lists (taken out while another part that carries it was
    filled), which is used again if it is this image's and every file is as listed."""
    path = folder / LISTING
    try:
        listing = json.loads(path.read_text())
        files = dict(listing["files"])
        made = {key: listing[key] for key in ("python", "home", "lock", "code") if key in listing}
        if "archives" in listing:
            made["archives"] = listing["archives"]
        return made | {"listing": sha256(path), "files": len(files), "bytes": sum(int(v[0]) for v in files.values())}
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        return None


def carriers(root: Path, name: str) -> list[str]:
    """The parts that carry an environment: those the server knows of that do, and any the
    folder's manifest records it under."""
    out = [part.name for part in parts().values() if name in part.environments]
    for part, entry in read_manifest(root)["parts"].items():
        if part not in out and entry_environment(entry, part, name) is not None:
            out.append(part)
    return out


def recorded(root: Path) -> tuple[list[Part], list[HubRepo]]:
    """What the folder's manifest says is in it: its parts, and its speech models with their files."""
    data = read_manifest(root)
    known = parts()
    chosen = [known[name] for name in data["parts"] if name in known]
    speech = []
    for repo, entry in data["speech"].items():
        try:
            files = {str(name): (int(v[0]), str(v[1])) for name, v in entry["files"].items()}
            speech.append(HubRepo(speech_repo(f"{repo}@{entry['revision']}").repo, entry["revision"], files, speech=True))
        except (KeyError, TypeError, ValueError, IndexError, AttributeError, SystemExit):
            raise SystemExit(f"{root / MANIFEST}: the entry for {repo!r} can't be read") from None
    return chosen, speech


# ---- Checking ----


def problems(root: Path, chosen: list[Part], speech: list[HubRepo] = ()) -> list[str]:
    """Everything wrong under root with the chosen parts and speech models (with their files
    known); empty when every file is the one pinned."""
    from . import summaries

    out = []
    seen: set[str] = set()  # the environments checked
    for repo in [r for part in chosen for r in part.repos] + list(speech):
        if repo.speech and not repo.files:
            out.append(f"{repo.repo}: no files recorded for it")
        for name, (size, digest) in repo.files.items():
            if (wrong := checked(hub_file(root, repo, name), size, digest)) is not None:
                out.append(wrong)
        if repo.speech:
            ref = hub_dir(root, repo.repo) / "refs" / "main"
            if not ref.is_file() or ref.read_text().strip() != repo.revision:
                out.append(f"{ref} doesn't name revision {repo.revision}")
    for part in chosen:
        if part.summaries:
            if (wrong := checked(root / SUMMARIES / summaries.MODEL.name, summaries.MODEL.size, summaries.MODEL.sha256)) is not None:
                out.append(wrong)
            archive = llama_archive(root)
            if (wrong := checked(archive, summaries.LLAMA.size, summaries.LLAMA.sha256)) is not None:
                out.append(wrong)
            else:
                out += unpacked_problems(archive, root / SUMMARIES)
        for name in part.environments:
            environment = environments()[name]
            listing = (recorded_environment(root, part.name, name) or {}).get("listing")
            if name in seen:
                # One folder, whichever parts carry it: its files checked once, and its listing the
                # one that each part's entry names.
                path = root / environment.name / LISTING
                if listing is not None and path.is_file() and sha256(path) != listing:
                    out.append(f"{path} is not the listing the manifest names under {part.name}")
                continue
            seen.add(name)
            out += environment_problems(root / environment.name, listing, environment)
    return out


def unpacked_problems(archive: Path, into: Path) -> list[str]:
    """Whether each regular file of a checked archive is there, unchanged, where it was unpacked."""
    out = []
    with tarfile.open(archive) as tar:
        for member in tar:
            if not member.isfile():
                continue
            path = into / member.name
            if not path.is_file() or path.stat().st_size != member.size:
                out.append(f"{path} is missing or not the size it is in {archive.name}")
                continue
            h = hashlib.sha256()
            source = tar.extractfile(member)
            while block := source.read(8 << 20):
                h.update(block)
            if sha256(path) != h.hexdigest():
                out.append(f"{path} differs from its copy in {archive.name}")
    return out


# ---- Fetching ----


def place(path: Path, source: Path) -> None:
    """Copies a file into the cache, so that a reader never finds half of it there."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    shutil.copyfile(source, part)
    part.replace(path)


def from_cache(cache: Path | None, repo: HubRepo, name: str) -> Path | None:
    """The file in another Hugging Face cache, if that has it at the revision."""
    if cache is None:
        return None
    path = cache / ("models--" + repo.repo.replace("/", "--")) / "snapshots" / repo.revision / name
    return path if path.is_file() else None


def fetch_pinned(root: Path, repo: HubRepo, cache: Path | None) -> None:
    """A repository whose every file's size and SHA-256 are known."""
    from huggingface_hub import hf_hub_download

    for name, (size, digest) in repo.files.items():
        path = hub_file(root, repo, name)
        if checked(path, size, digest) is None:
            continue
        there = from_cache(cache, repo, name)
        if there is not None and checked(there, size, digest) is None:
            log.info("Copying %s of %s at %s from %s (%.1f MB)", name, repo.repo, repo.revision[:8], cache, size / 1e6)
            place(path, there)
            continue
        log.info("Fetching %s from %s at %s (%.1f MB)", name, repo.repo, repo.revision[:8], size / 1e6)
        got = Path(hf_hub_download(repo.repo, name, revision=repo.revision, cache_dir=str(root / HF / "hub")))
        if (wrong := checked(got, size, digest)) is not None:
            got.unlink(missing_ok=True)
            raise RuntimeError(f"{name} of {repo.repo}: {wrong}")


def commit_files(repo: HubRepo, cache: Path | None) -> dict[str, tuple[int, str, str]]:
    """What the commit says of each file the server would load: name -> (size, kind, id), the
    kind "sha256" (a file in LFS) or "git" (a git object id). From the Hub, or where the Hub
    can't be asked, from another cache, whose blobs are named by those very ids."""
    try:
        from huggingface_hub import HfApi

        info = HfApi().model_info(repo.repo, revision=repo.revision, files_metadata=True)
        out = {}
        for sibling in info.siblings or []:
            if not wanted(sibling.rfilename):
                continue
            if sibling.lfs is not None:
                out[sibling.rfilename] = (sibling.lfs.size, "sha256", sibling.lfs.sha256)
            else:
                out[sibling.rfilename] = (sibling.size, "git", sibling.blob_id)
        if not out:
            raise SystemExit(f"{repo.repo} at {repo.revision} has no file the server would load")
        return out
    except SystemExit:
        raise
    except Exception as e:  # offline, a mirror that doesn't answer this...
        snapshot = cache / ("models--" + repo.repo.replace("/", "--")) / "snapshots" / repo.revision if cache else None
        if snapshot is None or not snapshot.is_dir():
            raise RuntimeError(f"Couldn't learn the files of {repo.repo} at {repo.revision}: {' '.join(str(e).split())[:200]}") from e
        log.info("The Hub can't be asked about %s (%s); taking its files from %s", repo.repo, type(e).__name__, cache)
        out = {}
        for path in sorted(snapshot.rglob("*")):
            name = path.relative_to(snapshot).as_posix()
            if path.is_file() and wanted(name):
                blob = Path(os.readlink(path)).name if path.is_symlink() else ""
                kind = "sha256" if re.fullmatch(r"[0-9a-f]{64}", blob) else "git" if COMMIT.fullmatch(blob) else None
                if kind is None:
                    raise RuntimeError(f"{path} isn't a link to a blob named by its content: it can't be checked")
                out[name] = (path.stat().st_size, kind, blob)
        return out


def matches(path: Path, size: int, kind: str, ident: str) -> bool:
    return path.is_file() and path.stat().st_size == size and (sha256(path) if kind == "sha256" else git_blob_id(path)) == ident


def fetch_speech(root: Path, repo: HubRepo, cache: Path | None) -> HubRepo:
    """A speech model at its commit, each file checked against what the commit says it is;
    returns it with its files' sizes and SHA-256 (for the manifest, and later checks)."""
    from huggingface_hub import hf_hub_download

    files = {}
    for name, (size, kind, ident) in commit_files(repo, cache).items():
        path = hub_file(root, repo, name)
        if not matches(path, size, kind, ident):
            there = from_cache(cache, repo, name)
            if there is not None and matches(there, size, kind, ident):
                log.info("Copying %s of %s at %s from %s (%.1f MB)", name, repo.repo, repo.revision[:8], cache, size / 1e6)
                place(path, there)
            else:
                log.info("Fetching %s from %s at %s (%.1f MB)", name, repo.repo, repo.revision[:8], size / 1e6)
                got = Path(hf_hub_download(repo.repo, name, revision=repo.revision, cache_dir=str(root / HF / "hub")))
                if not matches(got, size, kind, ident):
                    got.unlink(missing_ok=True)
                    raise RuntimeError(f"{name} of {repo.repo} at {repo.revision} is not the file the commit says (damaged on the way?)")
        files[name] = (size, sha256(path))
    ref = hub_dir(root, repo.repo) / "refs" / "main"
    ref.parent.mkdir(parents=True, exist_ok=True)
    ref.write_text(repo.revision)
    return HubRepo(repo.repo, repo.revision, files, speech=True)


def mirrored(url: str) -> str:
    """A huggingface.co address at the mirror $HF_ENDPOINT names, if it names one."""
    endpoint = os.environ.get("HF_ENDPOINT", "").rstrip("/")
    prefix = "https://huggingface.co"
    return endpoint + url[len(prefix):] if endpoint and url.startswith(prefix) else url


def fetch_summaries(root: Path) -> None:
    from dataclasses import replace

    from . import summaries

    folder = root / SUMMARIES
    folder.mkdir(parents=True, exist_ok=True)
    archive = llama_archive(root)
    if checked(archive, summaries.LLAMA.size, summaries.LLAMA.sha256) is not None:
        log.info("Fetching llama.cpp %s (%.0f MB)", summaries.LLAMA_BUILD, summaries.LLAMA.size / 1e6)
        summaries.fetch(summaries.LLAMA, archive, lambda: False, lambda _: None, workers=8)
    if unpacked_problems(archive, folder):
        with tarfile.open(archive) as tar:
            tar.extractall(folder, filter="data")
    model = folder / summaries.MODEL.name
    if checked(model, summaries.MODEL.size, summaries.MODEL.sha256) is not None:
        log.info("Fetching %s (%.1f GB)", summaries.MODEL_NAME, summaries.MODEL.size / 1e9)
        summaries.fetch(replace(summaries.MODEL, url=mirrored(summaries.MODEL.url)), model, lambda: False, lambda _: None, workers=16)


def fetch(root: Path, chosen: list[Part], speech: list[HubRepo] = (), cache: Path | None = None) -> list[HubRepo]:
    """Fills root with the chosen parts and speech models, checks all of it, and writes the manifest."""
    if not chosen and not speech:
        raise SystemExit("nothing to fill in: name parts, or speech models with --speech")
    root.mkdir(parents=True, exist_ok=True)
    # What the manifest records of each environment, read before any is made again (which takes
    # the parts that carry it out of the manifest meanwhile); each is made once, for all of them.
    before = {name: made_environment(root, name) for part in chosen for name in part.environments}
    now: dict[str, dict] = {}
    made: dict[str, dict[str, dict]] = {}
    for part in chosen:
        log.info("%s: %s (%.2f GB)", part.name, part.what, part.size / 1e9)
        for repo in part.repos:
            fetch_pinned(root, repo, cache)
        if part.summaries:
            fetch_summaries(root)
        for name in part.environments:
            if name not in now:
                now[name] = fetch_environment(root, environments()[name], part.name, before[name])
            made.setdefault(part.name, {})[name] = now[name]
    done = []
    for repo in speech:
        log.info("speech model %s at %s", repo.repo, repo.revision)
        done.append(fetch_speech(root, repo, cache))
    wrong = problems(root, chosen, done)
    if wrong:
        raise RuntimeError("; ".join(wrong))
    write_manifest(root, chosen, done, made)
    return done


# ---- Environments of their own ----
#
# Pandemonium needs NeMo at a development commit and a newer PyTorch than the server's, so it runs
# in an environment of its own (docs/desktop/engines.md, "Set up Pandemonium"), which the volume
# carries: made
# by the Python the server's own environment was made from, so that it runs wherever this image
# does, with the lock's packages, each checked by pip against its SHA-256, and Pandemonium's code.
# The hybrid engine's three models each have one made the same way (``environments``): NeMo's
# for its diarizer, SE-DiCoW's with BUT's inference code, and Cohere Transcribe 2.0's.


def base_python() -> Path:
    """The Python this one's environment was made from: in the image, the python:3.12 base's
    /usr/local/bin/python3.12, which the models Job and the server's pod both have."""
    return Path(sys.base_prefix) / "bin" / f"python{sys.version_info[0]}.{sys.version_info[1]}"


def environment_python(root: Path, name: str = PANDEMONIUM) -> Path:
    """The Python of an environment on the folder (by default Pandemonium's): what the server is
    told to run its engine with ($AUDIOCOOL_PANDEMONIUM_PYTHON is the chart's
    /models/pandemonium/venv/bin/python)."""
    return root / name / "venv" / "bin" / "python"


def pandemonium_environment() -> Environment:
    return environments()[PANDEMONIUM]


def archives(environment: Environment) -> list[str]:
    """The SHA-256 of each archive of code that goes in the environment, and of each patch and
    file that goes with it: what its record says it was made with, beside its lock."""
    return [code.archive.sha256 for code in environment.code] + [m.sha256 for code in environment.code for m in code.members()]


def site_packages(folder: Path) -> Path:
    return folder / "venv" / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "site-packages"


def package_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def lock_entries(lock: Path | None = None) -> dict[str, dict]:
    """The lock's packages: name -> {"version", "index"} for one from an index (PyPI unless the
    lock says another, as PyTorch's own), {"url", "sha256"} for one from an archive (NeMo), each
    with the lines that pin it."""
    out: dict[str, dict] = {}
    name = None
    for line in (lock or LOCK).read_text().splitlines():
        if m := re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)", line):
            name = package_name(m.group(1))
            out[name] = {"version": m.group(2), "index": PYPI, "lines": [line]}
        elif m := re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*) @ (https://\S+)", line):
            name = package_name(m.group(1))
            out[name] = {"url": m.group(2), "lines": [line]}
        elif name and line.startswith(" "):
            out[name]["lines"].append(line)
            if (m := re.match(r"^\s+--hash=sha256:([0-9a-f]{64})", line)) and "url" in out[name]:
                out[name]["sha256"] = m.group(1)
            elif (m := re.match(r"^\s+# from (https://\S+)", line)) and "version" in out[name]:
                out[name]["index"] = m.group(1).rstrip("/")
        elif not line.startswith("#") and line.strip():
            name = None
    return out


def installed(folder: Path) -> dict[str, tuple[str, Path]]:
    """The packages installed in the environment: name -> (version, its .dist-info folder)."""
    out = {}
    for info in sorted(site_packages(folder).glob("*.dist-info")):
        name = version = None
        try:
            for line in (info / "METADATA").read_text(encoding="utf-8", errors="replace").splitlines():
                if not line.strip():
                    break
                if line.startswith("Name: "):
                    name = line[6:].strip()
                elif line.startswith("Version: "):
                    version = line[9:].strip()
        except OSError:
            pass
        out[package_name(name or info.name.split("-")[0])] = (version or "?", info)
    return out


def install_problems(folder: Path, lock: Path | None = None) -> list[str]:
    """Whether the environment has exactly the lock's packages at its versions (NeMo from the very
    archive it names), and every file each of them installed, as its RECORD has it."""
    want, have = lock_entries(lock), installed(folder)
    out = [f"{name} isn't installed" for name in sorted(set(want) - set(have))]
    out += [f"{name} {have[name][0]} is installed, and the lock doesn't name it" for name in sorted(set(have) - set(want))]
    for name in sorted(set(want) & set(have)):
        version, info = have[name]
        if "version" in want[name] and version != want[name]["version"]:
            out.append(f"{name} {version} is installed, not {want[name]['version']}")
        elif "url" in want[name]:
            try:
                origin = json.loads((info / "direct_url.json").read_text())
                ok = origin.get("url") == want[name]["url"] and (origin.get("archive_info") or {}).get("hashes", {}).get("sha256") == want[name].get("sha256")
            except (OSError, ValueError, AttributeError):
                ok = False
            if not ok:
                out.append(f"{name} isn't installed from {want[name]['url']} as the lock has it")
        try:
            record = [row[0] for row in csv.reader((info / "RECORD").read_text(encoding="utf-8").splitlines()) if row]
        except (OSError, csv.Error):
            out.append(f"{name} has no RECORD of its files")
            continue
        site = site_packages(folder)
        lacking = [rel for rel in record if not (site / rel).exists()]
        if lacking:
            out.append(f"{len(lacking)} of the files {name} installed are missing, e.g. {lacking[0]}")
    return out


def listing_of(folder: Path) -> tuple[dict[str, list], dict[str, str]]:
    """Every file under the folder with its size and SHA-256, and every link with what it points
    to, by their paths in it (the listing itself left out)."""
    files, links = {}, {}
    for here, dirs, names in os.walk(folder):
        for name in sorted(names + [d for d in dirs if os.path.islink(os.path.join(here, d))]):
            path = Path(here) / name
            rel = path.relative_to(folder).as_posix()
            if rel == LISTING:
                continue
            if path.is_symlink():
                links[rel] = os.readlink(path)
            elif path.is_file():
                files[rel] = [path.stat().st_size, sha256(path)]
            else:
                raise RuntimeError(f"{path} is neither a file nor a link")
    return files, links


def environment_record(folder: Path, environment: Environment | None = None) -> dict:
    """Writes the environment's listing (every file's size and SHA-256, and what it was made with
    and from) and returns what the manifest records of it: the same, but for the files, whose
    listing is named by its SHA-256."""
    environment = environment or pandemonium_environment()
    files, links = listing_of(folder)
    code = [c.folder for c in environment.code]
    listing = {"format": 1, "python": platform.python_version(), "home": str(base_python().parent), "lock": sha256(environment.lock),
               "code": CODE_COMMIT if environment.name == PANDEMONIUM else code, "archives": archives(environment),
               "packages": {name: version for name, (version, _) in installed(folder).items()}, "files": files, "links": links}
    path = folder / LISTING
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(listing, separators=(",", ":"), sort_keys=True) + "\n")
    tmp.replace(path)
    return {"python": listing["python"], "home": listing["home"], "lock": listing["lock"], "code": listing["code"],
            "archives": listing["archives"], "listing": sha256(path), "files": len(files), "bytes": sum(size for size, _ in files.values())}


def environment_problems(folder: Path, listing_sha256: str | None = None, environment: Environment | None = None) -> list[str]:
    """Everything wrong with the environment in the folder (by default Pandemonium's): made with
    another Python than this one's, or from another lock or code than the image's; a file
    missing, changed or added since it was made (its listing says what it held then, and
    ``listing_sha256``, the manifest's, which listing that is). Empty when it is as it was made."""
    environment = environment or pandemonium_environment()
    path = folder / LISTING
    try:
        listing = json.loads(path.read_text())
        files, links = dict(listing["files"]), dict(listing["links"])
    except (OSError, ValueError, KeyError, TypeError):
        return [f"{path} isn't there or can't be read: {environment.what} isn't there, or was never made whole"]
    if listing_sha256 is not None and sha256(path) != listing_sha256:
        return [f"{path} is not the listing the manifest names"]
    out = []
    python, home = platform.python_version(), str(base_python().parent)
    if (listing.get("python"), listing.get("home")) != (python, home):
        out.append(f"{folder} was made with Python {listing.get('python')} in {listing.get('home')}, not with this one "
                   f"({python} in {home}): it is made where it is to run, in the image (fill it again)")
    if listing.get("lock") != sha256(environment.lock):
        out.append(f"{folder} was made from another lock than this image's {environment.lock.name} (fill it again)")
    if not made_with_its_code(listing, environment):
        out.append(f"{folder} was made with other code than this image pins (fill it again)")
    wrong, total = [], 0
    for rel, entry in files.items():
        if rel.startswith("/") or ".." in Path(rel).parts:
            return [f"{path} names a file outside the environment ({rel})"]
        try:
            size, digest = int(entry[0]), str(entry[1])
        except (TypeError, ValueError, IndexError):
            return [f"{path} can't be read ({rel})"]
        total += 1
        if (problem := checked(folder / rel, size, digest)) is not None:
            wrong.append(problem)
    for rel, target in links.items():
        link = folder / rel
        if rel.startswith("/") or ".." in Path(rel).parts or not link.is_symlink() or os.readlink(link) != target:
            wrong.append(f"{link} isn't the link to {target} it was")
    if wrong:
        out.append(f"{len(wrong)} of the {total + len(links)} files and links of {folder} are missing or changed, e.g. {wrong[0]}")
    added = []
    for here, dirs, names in os.walk(folder):
        for name in names + [d for d in dirs if os.path.islink(os.path.join(here, d))]:
            rel = (Path(here) / name).relative_to(folder).as_posix()
            if rel != LISTING and rel not in files and rel not in links:
                added.append(rel)
    if added:
        out.append(f"{len(added)} files are in {folder} that weren't when it was made, e.g. {sorted(added)[0]}")
    return out


def environment_current(made: dict | None, environment: Environment | None = None) -> bool:
    """Whether what a manifest records of an environment (by default Pandemonium's) is of this
    image's: its Python, its lock and its code (``made_with_its_code``). (An upgrade to another
    image makes it again; until then, it is not there.)"""
    environment = environment or pandemonium_environment()
    return (isinstance(made, dict) and made.get("python") == platform.python_version()
            and made.get("home") == str(base_python().parent) and made.get("lock") == sha256(environment.lock)
            and made_with_its_code(made, environment))


def made_with_its_code(made: dict, environment: Environment) -> bool:
    """Whether an environment's record (or its listing) says it was made with the code this image
    pins: the SHA-256 of each archive and patch (``archives``). One made before those were recorded
    was Pandemonium's, the only environment then, and names the commit of its code ("code"): it is
    this image's if that commit is the one the image pins."""
    if "archives" in made:
        return made["archives"] == archives(environment)
    return environment.name == PANDEMONIUM and made.get("code") == CODE_COMMIT


def run(command: list, env: dict) -> None:
    log.info("Running %s", " ".join(str(c) for c in command[:6]) + (" ..." if len(command) > 6 else ""))
    done = subprocess.run([str(c) for c in command], env=env, stdin=subprocess.DEVNULL)
    if done.returncode != 0:
        raise RuntimeError(f"{' '.join(str(c) for c in command[:4])} ... ended with status {done.returncode}")


def download(item: Download, dest: Path) -> None:
    """A file of known size and SHA-256, in one request (Pandemonium's code, from GitHub, which
    serves an archive of a commit whole); refused unless it is that very file."""
    part = dest.with_name(dest.name + ".part")
    request = urllib.request.Request(item.url, headers={"User-Agent": "AudioCool-Desktop"})
    with urllib.request.urlopen(request, timeout=60) as r, open(part, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    if (wrong := checked(part, item.size, item.sha256)) is not None:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{item.url}: {wrong}")
    part.replace(dest)


def install_steps(entries: dict[str, dict], first: tuple[str, ...] = ()) -> list[tuple[str, list[str], list[str]]]:
    """How pip installs a lock's packages, in order: (index, the packages, pip's options). Those
    from an index of their own (PyTorch's builds) first, from it, as they were built; then the
    ones the rest are built with (``first``), as they were built; then the rest, from PyPI (or the
    archive each names), those that come as source built in the environment with what is there
    already, not in an environment of pip's own. With nothing first, everything must come built."""
    built = ["--only-binary", ":all:"]
    steps: list[tuple[str, list[str], list[str]]] = []
    for index in dict.fromkeys(entry["index"] for entry in entries.values() if entry.get("index", PYPI) != PYPI):
        steps.append((index, [name for name, entry in entries.items() if entry.get("index") == index], built))
    taken = {name for _, names, _ in steps for name in names}
    early = [name for name in first if name in entries and name not in taken]
    if early:
        steps.append((PYPI, early, built))
        taken |= set(early)
    rest = [name for name in entries if name not in taken]
    if rest:
        steps.append((PYPI, rest, ["--no-build-isolation", "--prefer-binary"] if first else built))
    return steps


def _lines(data: bytes) -> list[bytes]:
    """The lines of a file, each with its end."""
    return re.findall(rb"[^\n]*\n|[^\n]+$", data)


def apply_patch(folder: Path, patch: bytes) -> list[str]:
    """Applies a unified diff (git's, ``patch -p1``'s) to the files under folder, every hunk exactly
    where it says, and only where each of its lines of context and every line it takes out are
    what the file has there: no fuzz, no offset. Changes files only; refuses a diff that adds,
    removes or renames one, or one it can't apply exactly, before anything is written. Returns the
    files it changed, by their paths in the folder."""
    lines, i, changed = _lines(patch), 0, {}
    while i < len(lines):
        if not lines[i].startswith(b"--- "):
            i += 1  # diff --git, index ...: said again by what follows
            continue
        if i + 1 >= len(lines) or not lines[i + 1].startswith(b"+++ "):
            raise ValueError(f"line {i + 1} of the patch starts a file's changes and isn't followed by its +++ line")
        old, new = (lines[i][4:].rstrip(b"\r\n").split(b"\t")[0].decode(), lines[i + 1][4:].rstrip(b"\r\n").split(b"\t")[0].decode())
        if "/dev/null" in (old, new) or old.partition("/")[2] != new.partition("/")[2]:
            raise ValueError(f"the patch adds, removes or renames a file ({old} -> {new})")
        rel = new.partition("/")[2]
        if not rel or rel.startswith("/") or ".." in Path(rel).parts:
            raise ValueError(f"the patch names a file outside the folder ({new})")
        text = changed.get(rel)
        if text is None:
            path = folder / rel
            if not path.is_file():
                raise ValueError(f"the patch changes {rel}, which isn't there")
            text = _lines(path.read_bytes())
        i, shift = i + 2, 0
        while i < len(lines) and lines[i].startswith(b"@@ "):
            m = re.match(rb"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", lines[i])
            if not m:
                raise ValueError(f"line {i + 1} of the patch is no hunk's header")
            start, taken, count = int(m[1]), int(m[2] if m[2] is not None else 1), int(m[4] if m[4] is not None else 1)
            i += 1
            before, after = [], []
            while (len(before) < taken or len(after) < count) and i < len(lines):
                tag, body = lines[i][:1], lines[i][1:]
                if tag == b" " or lines[i] == b"\n":
                    body = body if tag == b" " else b"\n"
                    before.append(body)
                    after.append(body)
                elif tag == b"-":
                    before.append(body)
                elif tag == b"+":
                    after.append(body)
                else:
                    raise ValueError(f"line {i + 1} of the patch is neither context, taken out nor put in")
                i += 1
            if (len(before), len(after)) != (taken, count):
                raise ValueError(f"a hunk of {rel}'s is shorter than its header says")
            at = (start - 1 if taken else start) + shift
            if text[at:at + taken] != before:
                raise ValueError(f"a hunk of {rel}'s doesn't match the file at line {start}: it isn't the code the patch was made for")
            text[at:at + taken] = after
            shift += count - taken
        changed[rel] = text
    for rel, text in changed.items():
        path = folder / rel
        tmp = path.with_name(path.name + ".patched")
        tmp.write_bytes(b"".join(text))
        shutil.copymode(path, tmp)
        tmp.replace(path)
    return sorted(changed)


def member(archive: Path, item: Member) -> bytes:
    """A file of a checked archive, refused unless it is the one pinned."""
    with tarfile.open(archive) as tar:
        try:
            source = tar.extractfile(item.name)
        except KeyError:
            source = None
        if source is None:
            raise RuntimeError(f"{item.archive.name} has no file {item.name}")
        data = source.read()
    if hashlib.sha256(data).hexdigest() != item.sha256:
        raise RuntimeError(f"{item.name} in {item.archive.name} is not the file pinned (its SHA-256 differs)")
    return data


def put_together(folder: Path, code: Code, archives_: dict[str, Path]) -> None:
    """The code unpacked in the folder, with its patches applied and its other files added, each
    patched file checked against the SHA-256 it is to have."""
    changed: set[str] = set()
    for patch in code.patches:
        changed |= set(apply_patch(folder, member(archives_[patch.archive.url], patch)))
    want = dict(code.patched)
    if changed != set(want):
        raise RuntimeError(f"the patches to {code.folder} changed {sorted(changed)}, not {sorted(want)}")
    for rel, digest in want.items():
        if sha256(folder / rel) != digest:
            raise RuntimeError(f"{rel} in {code.folder} isn't, once patched, the file pinned (its SHA-256 differs)")
    for item, to in code.adds:
        if to.startswith("/") or ".." in Path(to).parts:
            raise RuntimeError(f"{to} is outside {code.folder}")
        (folder / to).parent.mkdir(parents=True, exist_ok=True)
        (folder / to).write_bytes(member(archives_[item.archive.url], item))


def fetch_environment(root: Path, environment: Environment | None = None, part: str | None = None,
                      made: dict | None | object = ...) -> dict:
    """Makes an environment (by default Pandemonium's) in its folder under root, unless it is there
    already as this image's lock and code have it; returns what the manifest is to record of it.
    ``part`` is the part it is made for (by default the part of its name), and ``made`` what the
    manifest recorded of it before anything was made (by default, what it records now:
    ``made_environment``).

    A new one is made from nothing, never over another: every part that carries it is taken out
    of the manifest first, so that the server waits for it rather than finding half of one. It is
    made with the base Python (``base_python``) and pip (from the Python's own copy of it:
    ``python -m venv``), which installs the lock's packages with ``--require-hashes --no-deps``
    in the order ``install_steps`` gives: PyTorch's builds from PyTorch's index where the lock has
    them from there; setuptools and the like (``Environment.first``) before the packages that
    come as source (NeMo's archive among them), which are built in the environment itself with
    them, so that nothing unpinned is fetched to build them; with nothing first, every package
    must come built. pip is taken out again afterwards, unless the lock has it (SE-DiCoW's has,
    as the environment it was measured in had). Its code (Pandemonium's, say) goes beside
    it, patched where it is to be (``put_together``), compiled, and put on its path by a .pth file
    as the engine's setup script does, and every file is listed with its SHA-256. pip's temporary
    files go in root/.tmp-<its name> (a few GB, gone when it is done)."""
    environment = environment or pandemonium_environment()
    part = part or environment.name
    folder, work = root / environment.name, root / environment.tmp
    if made is ...:
        made = made_environment(root, environment.name)
    elif made is None:
        made = listed_environment(folder)
    if environment_current(made, environment) and folder.is_dir() and not environment_problems(folder, made.get("listing"), environment):
        log.info("%s is there, as this image's lock has it", environment.what)
        return made
    python = base_python()
    if not python.is_file():
        raise RuntimeError(f"{python} isn't there: {environment.what} is made with the Python this one was made from "
                           "(in the image, /usr/local/bin/python3.12)")
    free = shutil.disk_usage(root).free
    if free < environment.bytes + environment.install_bytes:
        raise RuntimeError(f"{root} has {free / 1e9:.1f} GB free, and {environment.what} needs about "
                           f"{(environment.bytes + environment.install_bytes) / 1e9:.0f} GB while it is made "
                           f"(then {environment.bytes / 1e9:.1f} GB)")
    for carrier in dict.fromkeys([part, *carriers(root, environment.name)]):
        forget(root, carrier)
    for old in (folder, work):
        if old.is_symlink() or old.is_file():
            old.unlink()
        elif old.exists():
            shutil.rmtree(old)
    work.mkdir(parents=True)
    # pip and the builds read no configuration of the machine's, and no setting of the server's.
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("PIP_") and k not in ("PYTHONPATH", "PYTHONHOME", "PYTHONDONTWRITEBYTECODE", "PYTHONSTARTUP")}
    env.update(TMPDIR=str(work), PIP_CONFIG_FILE=os.devnull, PIP_NO_INPUT="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    python_there = environment_python(root, environment.name)
    try:
        entries = lock_entries(environment.lock)
        if not entries:
            raise RuntimeError(f"{environment.lock} names no package")
        # Each archive once (patches to the code may come in another's), checked before anything is installed.
        archives_ = {}
        for code in environment.code:
            for item in (code.archive, *(member.archive for member in code.members())):
                if item.url not in archives_:
                    log.info("%s: code, %s (%.0f MB)", environment.what, item.name, item.size / 1e6)
                    archives_[item.url] = work / item.name
                    download(item, archives_[item.url])
        log.info("%s: Python %s with the %d packages of %s (a few GB to download)",
                 environment.what, platform.python_version(), len(entries), environment.lock.name)
        # --copies: its Python is a file of its own, so that a bundle of the volume holds no link
        # out of it; the interpreter's library and standard modules stay the image's.
        run([python, "-m", "venv", "--copies", folder / "venv"], env)
        pip = [python_there, "-m", "pip", "install", "--quiet", "--no-deps", "--require-hashes", "--no-cache-dir",
               "--progress-bar", "off"]
        for n, (index, names, options) in enumerate(install_steps(entries, environment.first)):
            if len(names) == len(entries):
                requirements = environment.lock  # all of it at once, as it is
            else:
                requirements = work / f"step-{n}.lock"
                requirements.write_text("".join("\n".join(entries[name]["lines"]) + "\n" for name in names))
            run(pip + ["--index-url", index, *options, "-r", requirements], env)
        if "pip" not in entries:  # (SE-DiCoW's lock has pip, as the environment it was measured in did)
            run([python_there, "-m", "pip", "uninstall", "--quiet", "--yes", "pip"], env)
        site = site_packages(folder)
        for code in environment.code:
            with tarfile.open(archives_[code.archive.url]) as tar:
                tar.extractall(folder, filter="data")
            put_together(folder / code.folder, code, archives_)
            # Its modules compiled now, as pip compiled the packages': the server runs them from the
            # volume read-only, where Python can't write them, and on a volume that isn't, ``verify``
            # would find them added. (Checked against their source's hash, whatever its file's date.)
            run([python_there, "-I", "-m", "compileall", "-q", "--invalidation-mode", "checked-hash", folder / code.folder], env)
            (site / code.pth).write_text(os.path.relpath(folder / code.folder / code.path, site) + "\n")
        wrong = install_problems(folder, environment.lock)
        if wrong:
            raise RuntimeError(f"{environment.what} isn't as its lock has it: " + "; ".join(wrong[:5]))
        log.info("Listing every file of the environment with its SHA-256")
        made = environment_record(folder, environment)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    log.info("%s: %d files, %.1f GB", environment.what, made["files"], made["bytes"] / 1e9)
    return made


# ---- Bundles ----


def bundle(out: Path, chosen: list[Part], speech: list[HubRepo] = (), work: Path | None = None, cache: Path | None = None) -> Path:
    """Fills a folder with the chosen parts and speech models and writes it as one tar, with its
    SHA-256 beside it."""
    with tempfile.TemporaryDirectory(prefix="audiocool-models-", dir=work) as tmp:
        root = Path(tmp)
        fetch(root, chosen, speech, cache)
        part = out.with_name(out.name + ".part")
        out.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(part, "w") as tar:
            for name in (MANIFEST, HF, SUMMARIES, *environments()):
                if (root / name).exists():
                    # An environment goes as it is, every file of it listed (a package may well
                    # have a file called .lock); the cache's leftovers of downloads don't.
                    tar.add(root / name, arcname=name, filter=_nobodys if name in environments() else _no_locks)
        digest = sha256(part)
        part.replace(out)
    out.with_name(out.name + ".sha256").write_text(f"{digest}  {out.name}\n")
    return out


def _no_locks(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
    """Leaves out what only a download in progress needs: the cache's locks and part files."""
    if ".locks" in Path(info.name).parts or info.name.endswith((".incomplete", ".part", ".chunks", ".lock")):
        return None
    return _nobodys(info)


def _nobodys(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def receive(source: str, into: Path, wait_s: float = 0.0) -> tuple[Path, str | None]:
    """The bundle as a local file, and the SHA-256 it should have if one came with it. An http(s)
    source is downloaded into the folder first; a file is waited for, with its .sha256, which
    is copied in after it (so that a half-copied bundle is never taken for a whole one)."""
    if source.startswith(("http://", "https://")):
        incoming = into / ".incoming"
        incoming.mkdir(parents=True, exist_ok=True)
        path = incoming / "bundle.tar"
        log.info("Downloading %s", source)
        request = urllib.request.Request(source, headers={"User-Agent": "AudioCool-Desktop"})
        with urllib.request.urlopen(request, timeout=60) as r, open(path, "wb") as f:
            shutil.copyfileobj(r, f, 8 << 20)
        return path, None
    path = Path(source)
    stamp = path.with_name(path.name + ".sha256")
    deadline = time.monotonic() + wait_s
    if wait_s:
        path.parent.mkdir(parents=True, exist_ok=True)
        log.info("Waiting for %s and then %s (kubectl cp them in, in that order)", path, stamp.name)
    while not (path.is_file() and stamp.is_file()):
        if time.monotonic() >= deadline:
            if path.is_file() and not wait_s:
                return path, None
            raise SystemExit(f"{path} and {stamp.name} aren't there")
        time.sleep(2)
    return path, stamp.read_text().split()[0].lower()


def merge(src: Path, dest: Path) -> None:
    """Moves every file and link under src to the same place under dest, over what is there, and
    leaves the rest of dest alone: the cache's blobs are shared by its repositories, and a bundle
    of some models mustn't take away the files of others."""
    if not src.is_dir():
        return
    for folder, dirs, files in os.walk(src):
        here = Path(folder)
        there = dest / here.relative_to(src)
        there.mkdir(parents=True, exist_ok=True)
        for name in files + [d for d in dirs if (here / d).is_symlink()]:
            target = there / name
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            os.replace(here / name, target)


def unpack(source: str, into: Path, digest: str | None = None, wait_s: float = 0.0) -> tuple[list[Part], list[HubRepo]]:
    """Unpacks a bundle into the folder, checking it first as a whole and then file by file, and
    returns what it held. Nothing in the folder is replaced until all of it checks out."""
    into.mkdir(parents=True, exist_ok=True)
    path, stamped = receive(source, into, wait_s)
    want = (digest or stamped or "").lower()
    if want:
        log.info("Checking %s", path.name)
        if sha256(path) != want:
            raise SystemExit(f"{path} is not the bundle its SHA-256 says (damaged on the way?)")
    staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=into))
    try:
        with tarfile.open(path) as tar:
            for member in tar:
                top = Path(member.name).parts[0] if Path(member.name).parts else ""
                if top not in (MANIFEST, HF, SUMMARIES, *environments()):
                    raise SystemExit(f"{member.name} has no place in a bundle of models")
            tar.extractall(staging, filter="data")
        chosen, speech = recorded(staging)
        if not chosen and not speech:
            raise SystemExit("the bundle's manifest names nothing")
        wrong = problems(staging, chosen, speech)
        if wrong:
            raise SystemExit("the bundle doesn't check out: " + "; ".join(wrong[:5]))
        made = {part.name: {name: recorded_environment(staging, part.name, name) for name in part.environments}
                for part in chosen if part.environments}
        for name in dict.fromkeys(name for records in made.values() for name in records):
            # An environment takes the place of the one there whole (files of an older one would
            # be left among its packages otherwise), and the manifest stops listing the parts that
            # carry it meanwhile.
            for carrier in carriers(into, name):
                forget(into, carrier)
            old = into / f".{name}-old"
            shutil.rmtree(old, ignore_errors=True)
            if (into / name).exists():
                os.replace(into / name, old)
            os.replace(staging / name, into / name)
            shutil.rmtree(old, ignore_errors=True)
        merge(staging / HF, into / HF)
        merge(staging / SUMMARIES, into / SUMMARIES)
        write_manifest(into, chosen, speech, made)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    wrong = problems(into, chosen, speech)
    if wrong:
        raise SystemExit("after unpacking: " + "; ".join(wrong[:5]))
    if path.parent.name == ".incoming":
        shutil.rmtree(path.parent, ignore_errors=True)
    return chosen, speech


def lacking(root: Path, chosen: list[Part], speech: list[HubRepo]) -> list[str]:
    """What of the chosen parts and speech models (at their revisions) the folder's manifest
    doesn't list: a quick look, which reads no model file. A part counts only at the revisions
    this image pins for it, and its environments only if they were made for this image (its
    Python, its lock and its code): the models Job of an upgrade to an image that pins others
    fetches them, or makes them again, and until then the server waits."""
    data = read_manifest(root)
    out = []
    for part in chosen:
        entry = data["parts"].get(part.name)
        if (not isinstance(entry, dict) or entry.get("repos") != {r.repo: r.revision for r in part.repos}
                or not all(environment_current(entry_environment(entry, part.name, name), environments()[name])
                           for name in part.environments)):
            out.append(part.name)
    for repo in speech:
        if (data["speech"].get(repo.repo) or {}).get("revision") != repo.revision:
            out.append(f"{repo.repo}@{repo.revision[:8]}")
    return out


def wait_for(root: Path, chosen: list[Part], speech: list[HubRepo], timeout_s: float, every_s: float = 5.0) -> list[str]:
    """Waits until the folder's manifest lists everything chosen (the models Job has filled it);
    returns what it still lacks when the time is up, or nothing."""
    deadline = time.monotonic() + timeout_s
    while (missing := lacking(root, chosen, speech)) and time.monotonic() < deadline:
        time.sleep(every_s)
    return missing


def described(chosen: list[Part], speech: list[HubRepo]) -> str:
    return ", ".join([p.name for p in chosen] + [f"{r.repo}@{r.revision[:8]}" for r in speech]) or "nothing"


# ---- Command line ----


def offline() -> bool:
    """Whether huggingface_hub was started with HF_HUB_OFFLINE, which stops every download."""
    from huggingface_hub import constants

    return bool(constants.HF_HUB_OFFLINE)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m audiocool_desktop.model_volume", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="the parts the server pins, and their sizes")
    filling = argparse.ArgumentParser(add_help=False)
    filling.add_argument("parts", nargs="*", help="parts the server pins: " + ", ".join(parts()))
    filling.add_argument("--speech", action="append", default=[], metavar="REPO@REVISION",
                         help="a speech model at a commit (repeatable)")
    filling.add_argument("--from-cache", type=Path, metavar="HUB",
                         help="copy what this Hugging Face cache (its hub folder) holds instead of downloading it")
    c = sub.add_parser("fetch", help="fill a folder, checking every file", parents=[filling])
    c.add_argument("--into", required=True, type=Path, help="the folder (the models volume)")
    c = sub.add_parser("verify", help="check every file the folder's manifest lists")
    c.add_argument("--into", required=True, type=Path)
    c = sub.add_parser("wait", help="wait until the folder's manifest lists these (reads no model file)", parents=[filling])
    c.add_argument("--into", required=True, type=Path)
    c.add_argument("--timeout", type=float, default=0.0, metavar="SECONDS")
    c = sub.add_parser("bundle", help="fill one tar to carry to a cluster without the internet", parents=[filling])
    c.add_argument("--out", required=True, type=Path)
    c.add_argument("--work", type=Path, help="where to fill it first (default: the temporary folder)")
    c = sub.add_parser("unpack", help="unpack a bundle into a folder and check it")
    c.add_argument("source", help="the bundle: a file, or an http(s) address")
    c.add_argument("--into", required=True, type=Path)
    c.add_argument("--sha256", help="the bundle's SHA-256 (default: from SOURCE.sha256 beside a file)")
    c.add_argument("--wait", type=float, default=0.0, metavar="SECONDS", help="wait this long for the file and its .sha256 to arrive")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "huggingface_hub", "urllib3", "filelock"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    if args.command == "list":
        for part in parts().values():
            print(f"{part.name:12} {part.size / 1e9:6.2f} GB  {part.what}")
        return 0
    if args.command in ("fetch", "bundle"):
        chosen, speech = choose(args.parts), [speech_repo(s) for s in args.speech]
        if offline() and not args.from_cache:
            # The image sets HF_HUB_OFFLINE=1 for the server; huggingface_hub reads it on import.
            print(f"{args.command} downloads, and HF_HUB_OFFLINE is set: run it with HF_HUB_OFFLINE=0",
                  file=sys.stderr)
            return 2
        if args.command == "fetch":
            done = fetch(args.into, chosen, speech, args.from_cache)
            total = sum(p.size for p in chosen) + sum(r.size for r in done)
            print(f"filled {args.into} with {described(chosen, done)} ({total / 1e9:.2f} GB)")
        else:
            out = bundle(args.out, chosen, speech, args.work, args.from_cache)
            print(f"wrote {out} ({out.stat().st_size} bytes) and {out.name}.sha256")
        return 0
    if args.command == "wait":
        chosen, speech = choose(args.parts), [speech_repo(s) for s in args.speech]
        missing = wait_for(args.into, chosen, speech, args.timeout)
        if missing:
            print(f"{args.into} doesn't have {', '.join(missing)}: has the models Job filled it?", file=sys.stderr)
            return 1
        print(f"{args.into} has {described(chosen, speech)}")
        return 0
    if args.command == "verify":
        chosen, speech = recorded(args.into)
        if not chosen and not speech:
            print(f"{args.into} has no {MANIFEST} naming anything: nothing was filled in", file=sys.stderr)
            return 1
        wrong = problems(args.into, chosen, speech)
        for line in wrong:
            print(line, file=sys.stderr)
        if not wrong:
            print(f"{args.into}: {described(chosen, speech)}, every file as pinned")
        return 1 if wrong else 0
    chosen, speech = unpack(args.source, args.into, args.sha256, args.wait)
    print(f"unpacked {described(chosen, speech)} into {args.into}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
