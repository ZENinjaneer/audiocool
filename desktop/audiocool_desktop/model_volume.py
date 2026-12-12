"""Fills a folder with the models the server uses, for a server that is not to download them.

On a computer of its own the server downloads each model the first time it is needed. In a
cluster it doesn't: its models are on a volume that was filled once, by this, and it runs with
``HF_HUB_OFFLINE=1`` and no way out to the internet. The folder holds the Hugging Face cache
(``huggingface/``, the server's ``$HF_HOME``) and the summary model with llama.cpp
(``summaries/``, the server's ``desktop/.cache/summaries``), laid out as the server would have
laid them out itself, and ``audiocool-models.json``, which says what is there and every file's
size and SHA-256.

Two kinds of model go in:

- **Parts the server pins itself**: the text reader, the voiceprint model, the summary model and
  llama.cpp. Each file is fetched at the revision the server pins and checked against the size
  and SHA-256 it checks them against (``screenread``, ``people``, ``summaries``).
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
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import logging
import os
import re
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("audiocool_desktop.model_volume")

MANIFEST = "audiocool-models.json"
HF = "huggingface"  # the server's $HF_HOME, under the folder
SUMMARIES = "summaries"  # the server's desktop/.cache/summaries, under the folder
COMMIT = re.compile(r"[0-9a-f]{40}")
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*")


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

    @property
    def size(self) -> int:
        from . import summaries

        return sum(r.size for r in self.repos) + (summaries.LLAMA.size + summaries.MODEL.size if self.summaries else 0)


def parts() -> dict[str, Part]:
    """The parts the server pins itself, from the pins it checks their files against. (The
    voice-activity model needs nothing here: it is inside the silero-vad package.)"""
    from . import people, screenread

    voice_repo, voice_rev, voice_file, voice_size, voice_sha = people.MODEL
    return {p.name: p for p in (
        Part("text-reader", "PaddleOCR's text finder and reader: names and slides on a meeting's screen",
             tuple(HubRepo(repo, rev, dict(files)) for repo, rev, files in (screenread.FIND, screenread.RECOGNIZE))),
        Part("voiceprint", "The phone's voiceprint model: the voice library",
             (HubRepo(voice_repo, voice_rev, {voice_file: (voice_size, voice_sha)}),)),
        Part("summaries", "Gemma 4 26B and llama.cpp's CUDA build: summaries and recaps (needs a GPU)", summaries=True),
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


def write_manifest(root: Path, chosen: list[Part], speech: list[HubRepo]) -> None:
    """Adds what was filled in to what the folder's manifest says is there."""
    data = read_manifest(root)
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for part in chosen:
        data["parts"][part.name] = {"bytes": part.size, "at": at, "repos": {r.repo: r.revision for r in part.repos}}
    for repo in speech:
        data["speech"][repo.repo] = {"revision": repo.revision, "at": at, "bytes": repo.size,
                                     "files": {name: [size, digest] for name, (size, digest) in sorted(repo.files.items())}}
    path = root / MANIFEST
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)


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
    for part in chosen:
        log.info("%s: %s (%.2f GB)", part.name, part.what, part.size / 1e9)
        for repo in part.repos:
            fetch_pinned(root, repo, cache)
        if part.summaries:
            fetch_summaries(root)
    done = []
    for repo in speech:
        log.info("speech model %s at %s", repo.repo, repo.revision)
        done.append(fetch_speech(root, repo, cache))
    wrong = problems(root, chosen, done)
    if wrong:
        raise RuntimeError("; ".join(wrong))
    write_manifest(root, chosen, done)
    return done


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
            for name in (MANIFEST, HF, SUMMARIES):
                if (root / name).exists():
                    tar.add(root / name, arcname=name, filter=_no_locks)
        digest = sha256(part)
        part.replace(out)
    out.with_name(out.name + ".sha256").write_text(f"{digest}  {out.name}\n")
    return out


def _no_locks(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
    """Leaves out what only a download in progress needs: the cache's locks and part files."""
    if ".locks" in Path(info.name).parts or info.name.endswith((".incomplete", ".part", ".chunks", ".lock")):
        return None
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
                if top not in (MANIFEST, HF, SUMMARIES):
                    raise SystemExit(f"{member.name} has no place in a bundle of models")
            tar.extractall(staging, filter="data")
        chosen, speech = recorded(staging)
        if not chosen and not speech:
            raise SystemExit("the bundle's manifest names nothing")
        wrong = problems(staging, chosen, speech)
        if wrong:
            raise SystemExit("the bundle doesn't check out: " + "; ".join(wrong[:5]))
        merge(staging / HF, into / HF)
        merge(staging / SUMMARIES, into / SUMMARIES)
        write_manifest(into, chosen, speech)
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
    doesn't list: a quick look, which reads no model file."""
    data = read_manifest(root)
    out = [part.name for part in chosen if part.name not in data["parts"]]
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
