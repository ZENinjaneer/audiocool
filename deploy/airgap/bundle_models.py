"""Writes a bundle of models (``python -m audiocool_desktop.model_volume bundle``'s kind of tar)
from a models volume that is filled already, rather than from the internet: run in the server's
image, which checks what it holds as the models Job would, by pack.py.

    python -P bundle_models.py --from VOLUME --out FILE.tar [PART ...] [--speech REPO@REVISION ...] [--check DIR]
    python -P bundle_models.py --from-cache HUB --out FILE.tar [PART ...] [--speech REPO@REVISION ...] [--check DIR]

VOLUME is a folder as the models Job fills it (``audiocool-models.json`` and what it lists), read
only. The tar holds the parts and speech models named and nothing else of the volume: of each
Hugging Face repository, the files of its revision that the part pins or the manifest lists for
the speech model (and the cache's blobs they link to); the summary model's folder for
``summaries``; each environment's folder for a part that carries one. Its manifest is written by
the image's own code, from what the volume's manifest records of those (``write_manifest``), so
that ``unpack`` checks every file against the same sizes and SHA-256 that the volume was filled
with. FILE.tar.sha256 is written beside it, as ``bundle`` writes it.

``--check DIR`` then unpacks the bundle into DIR (an empty folder, removed again afterwards) with
``unpack``, and asks ``lacking`` whether everything named is there for this image, as the models
Job does after a bundle is carried in: a bundle of an environment made for another image's
Python or lock is refused there and then, not in the cluster.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

from audiocool_desktop import model_volume as mv


class Hashing(io.RawIOBase):
    """A file written once, from start to end, whose SHA-256 is worked out as it is written."""

    def __init__(self, path: Path):
        self.file = open(path, "wb")
        self.hash = hashlib.sha256()

    def writable(self) -> bool:
        return True

    def write(self, data) -> int:
        self.hash.update(data)
        return self.file.write(data)

    def close(self) -> None:
        if not self.file.closed:
            self.file.close()
        super().close()


def snapshot_members(volume: Path, repo: str, revision: str, names: list[str]) -> list[str]:
    """The paths under VOLUME of one repository's files at a revision: each file of the snapshot,
    and where it is a link (as the cache keeps a download), every link on the way to the file it
    ends at: the repository's blob, which may itself link to the cache's store of content shared
    by every repository (``hub/blobs``). None may lead out of the cache."""
    hub = (volume / mv.HF / "hub").resolve()
    top = mv.hub_dir(volume, repo)
    out = []
    for name in names:
        path = top / "snapshots" / revision / name
        if not path.is_symlink() and not path.is_file():
            raise SystemExit(f"{repo} at {revision}: {name} isn't in {volume}")
        chain = [path]
        while path.is_symlink():
            path = Path(os.path.normpath(path.parent / os.readlink(path)))
            if not path.resolve().is_relative_to(hub) or len(chain) > 8:
                raise SystemExit(f"{chain[0]} leads out of the cache or round in a circle ({path})")
            chain.append(path)
        if not path.is_file():
            raise SystemExit(f"{chain[0]} leads to {path}, which isn't a file")
        out += [str(link.relative_to(volume)) for link in reversed(chain)]
    return out


def speech_from(volume: Path, given: str) -> mv.HubRepo:
    """A speech model as the volume's manifest records it, with its files: the revision must be
    the one named."""
    wanted = mv.speech_repo(given)
    _, recorded = mv.recorded(volume)
    for repo in recorded:
        if repo.repo == wanted.repo:
            if repo.revision != wanted.revision:
                raise SystemExit(f"{volume} has {repo.repo} at {repo.revision}, not at {wanted.revision}")
            return repo
    raise SystemExit(f"{volume}'s manifest has no speech model {wanted.repo}")


def write(volume: Path, out: Path, chosen: list[mv.Part], speech: list[mv.HubRepo]) -> str:
    """Writes the bundle; returns its SHA-256."""
    data = mv.read_manifest(volume)
    made: dict[str, dict[str, dict]] = {}
    for part in chosen:
        if part.name not in data["parts"]:
            raise SystemExit(f"{volume}'s manifest has no part {part.name}")
        entry = data["parts"][part.name]
        if entry.get("repos") != {r.repo: r.revision for r in part.repos}:
            raise SystemExit(f"{volume} has {part.name} at other revisions than this image pins: {entry.get('repos')}")
        for name in part.environments:
            record = mv.entry_environment(entry, part.name, name)
            if record is None:
                raise SystemExit(f"{volume}'s manifest records no environment {name} for {part.name}")
            made.setdefault(part.name, {})[name] = record
    members: list[str] = []
    for part in chosen:
        for repo in part.repos:
            members += snapshot_members(volume, repo.repo, repo.revision, sorted(repo.files))
    for repo in speech:
        members += snapshot_members(volume, repo.repo, repo.revision, sorted(repo.files))
    with tempfile.TemporaryDirectory(prefix="audiocool-bundle-") as tmp:
        # The bundle's manifest, by the image's own code: these parts and speech models only.
        mv.write_manifest(Path(tmp), chosen, speech, made)
        part_file = out.with_name(out.name + ".part")
        out.parent.mkdir(parents=True, exist_ok=True)
        sink = Hashing(part_file)
        with tarfile.open(fileobj=sink, mode="w|") as tar:
            tar.add(Path(tmp) / mv.MANIFEST, arcname=mv.MANIFEST, filter=mv._nobodys)
            folders = set()
            for member in dict.fromkeys(members):
                for parent in reversed(Path(member).parents[:-1]):
                    if parent not in folders:
                        folders.add(parent)
                        tar.add(volume / parent, arcname=str(parent), recursive=False, filter=mv._nobodys)
                tar.add(volume / member, arcname=member, recursive=False, filter=mv._nobodys)
            for repo in speech:
                # The cache's "main" is the revision, as fetch_speech leaves it.
                ref = (mv.hub_dir(Path("."), repo.repo) / "refs" / "main").as_posix()
                info = tarfile.TarInfo(ref)
                body = repo.revision.encode()
                info.size, info.mode, info.mtime = len(body), 0o644, int(os.stat(volume / mv.MANIFEST).st_mtime)
                tar.addfile(info, io.BytesIO(body))
            if any(part.summaries for part in chosen):
                tar.add(volume / mv.SUMMARIES, arcname=mv.SUMMARIES, filter=mv._no_locks)
            for name in dict.fromkeys(name for part in chosen for name in part.environments):
                tar.add(volume / name, arcname=name, filter=mv._nobodys)
        sink.close()
        digest = sink.hash.hexdigest()
        part_file.replace(out)
    out.with_name(out.name + ".sha256").write_text(f"{digest}  {out.name}\n")
    return digest


def check(out: Path, into: Path, chosen: list[mv.Part], speech: list[mv.HubRepo]) -> None:
    """Unpacks the bundle into an empty folder as the models Job would, and asks whether it then
    has everything named, for this image."""
    if into.exists() and any(into.iterdir()):
        raise SystemExit(f"{into} isn't empty")
    try:
        got_parts, got_speech = mv.unpack(str(out), into)
        if {p.name for p in got_parts} != {p.name for p in chosen} or {r.repo for r in got_speech} != {r.repo for r in speech}:
            raise SystemExit(f"{out.name} holds {mv.described(got_parts, got_speech)}, not {mv.described(chosen, speech)}")
        missing = mv.lacking(into, chosen, speech)
        if missing:
            raise SystemExit(f"{out.name}, unpacked, lacks {', '.join(missing)} for this image")
    finally:
        shutil.rmtree(into, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("parts", nargs="*", help="parts the server pins: " + ", ".join(mv.parts()))
    p.add_argument("--speech", action="append", default=[], metavar="REPO@REVISION")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--from", dest="volume", type=Path, help="a filled models volume (read only)")
    source.add_argument("--from-cache", type=Path, metavar="HUB",
                        help="a Hugging Face cache (its hub folder): model_volume bundle --from-cache, for speech models and "
                             "parts with no environment")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--check", type=Path, metavar="DIR", help="unpack it here afterwards, as the models Job would")
    args = p.parse_args(argv)
    chosen = mv.choose(args.parts)
    if not chosen and not args.speech:
        raise SystemExit("nothing to bundle: name parts, or speech models with --speech")
    if args.volume is not None:
        if not (args.volume / mv.MANIFEST).is_file():
            raise SystemExit(f"{args.volume} has no {mv.MANIFEST}")
        speech = [speech_from(args.volume, s) for s in args.speech]
        digest = write(args.volume, args.out, chosen, speech)
    else:
        if any(part.summaries or part.environments for part in chosen):
            raise SystemExit("a cache holds no summary model and no environment: take those --from a filled volume")
        # (Run with no network: what the cache has at those revisions is checked against its
        # content-named blobs, and nothing is downloaded.)
        speech = [mv.speech_repo(s) for s in args.speech]
        mv.bundle(args.out, chosen, speech, args.out.parent, args.from_cache)
        digest = args.out.with_name(args.out.name + ".sha256").read_text().split()[0]
    print(f"wrote {args.out} ({args.out.stat().st_size} bytes, sha256 {digest}): {mv.described(chosen, speech)}", flush=True)
    if args.check:
        check(args.out, args.check, chosen, speech)
        print(f"checked {args.out.name}: unpacked as the models Job would, it has {mv.described(chosen, speech)} for this image",
              flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
