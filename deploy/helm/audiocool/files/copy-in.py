"""Moves one person's single-user library into their space on the server in the cluster.

Two halves, the first run where the single-user app's folders are, the second by the chart's
copy-in Job (templates/copy-in-job.yaml), in the server's image:

    python copy-in.py pack --from-home ~/.config/audiocool-desktop --from-library "~/AudioCool Library" --out copy-in.tar
    python copy-in.py receive --incoming /incoming --staging /staging --wait 86400 \\
        --issuer ISSUER --subject SUB --username NAME --home /settings --library /library

``pack`` writes a tar of what the space takes (each session folder of the library; config.json,
people.json, people-pictures/ and people-clips/ of the settings folder) and its .sha256 beside it. The pairing
code and the agent token are left out of config.json: the phone is paired again with the
person's own, and nothing of the single-user app's lets anybody in. Links are left out. Both
files are readable by their owner alone, as the folders they come from are meant to be.

``receive`` waits for the tar and then its .sha256 to be copied into ``--incoming``, checks the
tar's SHA-256, unpacks it into ``--staging`` (a folder the server can't see) and deletes it. It
says whose the space of ``--subject`` is, if there is one yet (``spaces whose``), and refuses
there and then when somebody other than ``--username`` has signed in to it: a subject given by
mistake doesn't put the library in a colleague's space. Then it waits for the word that the
server has stopped (a file called ``go`` in ``--incoming``), as the copy into a space is made
with the server stopped, and only then copies it in (``python -m audiocool_desktop.spaces
copy-in``), which leaves what the space has alone. The library is in the Job's pod only:
nothing reaches that pod, and it goes when the Job does.

Only Python's standard library here, so that ``pack`` runs anywhere.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import subprocess
import sys
import os
import tarfile
import time
from pathlib import Path

TAR = "copy-in.tar"
GO = "go"
#: Seconds between looks for what it waits for.
POLL = 2.0
#: Of the single-user app's settings folder, what a space takes.
HOME_FILES = ("config.json", "people.json")
HOME_FOLDERS = ("people-pictures", "people-clips")
#: Settings that are nobody's to carry: the codes that let a phone and an agent in, and where the
#: single-user app keeps its library (a path on that computer).
LEFT_OUT = ("token", "agentToken", "library")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _no_links(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
    return None if info.issym() or info.islnk() else info


def pack(from_home: Path, from_library: Path, out: Path) -> dict:
    """Writes ``out`` and ``out``.sha256; returns what went in."""
    from_home, from_library = from_home.expanduser(), from_library.expanduser()
    if not (from_home / "config.json").is_file():
        raise ValueError(f"{from_home} has no config.json: is it the single-user app's settings folder?")
    if not from_library.is_dir():
        raise ValueError(f"{from_library} is not a folder")
    settings = json.loads((from_home / "config.json").read_text(encoding="utf-8"))
    for name in LEFT_OUT:
        settings.pop(name, None)
    sessions = sorted(p for p in from_library.iterdir()
                      if p.is_dir() and not p.is_symlink() and not p.name.startswith(".") and (p / "session.json").is_file())
    part = out.with_name(out.name + ".part")
    # The tar holds every meeting and the voice library: for its owner's eyes only, whatever the
    # umask would give it (0644 under the usual 022, which anybody on the machine could read).
    mask = os.umask(0o077)
    try:
        written = _pack_into(part, settings, from_home, sessions)
        part.replace(out)  # (a link of that name is replaced, not followed)
        with os.fdopen(_new_file(out.with_name(out.name + ".sha256")), "w", encoding="utf-8") as file:
            file.write(f"{sha256(out)}  {out.name}\n")
    finally:
        os.umask(mask)
    return {"tar": str(out), "sessions": written, "settings": sorted(settings)}


def _new_file(path: Path) -> int:
    """A new file at ``path``, open for writing, made 0600 by this account. A file of that name
    already there (an earlier pack's, cut short, or anybody's in a folder others can write to,
    or a link) keeps its mode and owner when written over, and a link would be followed to
    whatever it points at: so it goes first, and the new one is made only if nothing has taken
    its place meanwhile."""
    path.unlink(missing_ok=True)
    return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)


def _pack_into(part: Path, settings: dict, from_home: Path, sessions: list[Path]) -> int:
    # The tar is a new file (``_new_file``), or none at all.
    fd = _new_file(part)
    with os.fdopen(fd, "wb") as file, tarfile.open(fileobj=file, mode="w") as tar:
        data = (json.dumps(settings, indent=2) + "\n").encode()
        info = tarfile.TarInfo("home/config.json")
        info.size, info.mode, info.mtime = len(data), 0o600, int(time.time())
        tar.addfile(info, io.BytesIO(data))
        for name in HOME_FILES[1:]:
            if (from_home / name).is_file() and not (from_home / name).is_symlink():
                tar.add(from_home / name, arcname=f"home/{name}", filter=_no_links)
        for name in HOME_FOLDERS:
            if (from_home / name).is_dir() and not (from_home / name).is_symlink():
                tar.add(from_home / name, arcname=f"home/{name}", filter=_no_links)
        for folder in sessions:
            tar.add(folder, arcname=f"library/{folder.name}", filter=_no_links)
    return len(sessions)


def _wait_for(path: Path, until: float, what: str, filled: bool = True) -> None:
    """Waits for the file. With ``filled`` it has to hold something: a file being copied in is
    there, empty, before its contents are. The word that the server has stopped is given with
    ``touch``, so it is taken empty."""
    told = False
    while not (path.is_file() and (not filled or path.stat().st_size > 0)):
        if time.time() > until:
            raise TimeoutError(f"no {what} ({path}) in time")
        if not told:
            print(f"waiting for {what}: {path}", flush=True)
            told = True
        time.sleep(POLL)


def unpack(tar_path: Path, staging: Path) -> None:
    """Unpacks the tar into ``staging``: only home/ and library/, no links, nothing outside."""
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    with tarfile.open(tar_path) as tar:
        for member in tar.getmembers():
            top = member.name.split("/", 1)[0]
            if top not in ("home", "library") or member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
                raise ValueError(f"the tar holds {member.name!r}, which a library copied in doesn't")
        tar.extractall(staging, filter="data")
    (staging / "home").mkdir(exist_ok=True)
    (staging / "library").mkdir(exist_ok=True)


def receive(incoming: Path, staging: Path, wait_s: float, issuer: str, subject: str, home: Path, library: Path,
            spaces: list[str] | None = None, username: str | None = None) -> int:
    until = time.time() + wait_s
    command = spaces or [sys.executable, "-m", "audiocool_desktop.spaces"]
    tar_path, stamp = incoming / TAR, incoming / (TAR + ".sha256")
    while True:
        _wait_for(stamp, until, "the library, copied in (the tar, then its .sha256)")
        want = (stamp.read_text(encoding="utf-8").split() or [""])[0].lower()
        if tar_path.is_file() and sha256(tar_path) == want:
            break
        # A copy cut short, or the wrong file: both go, and the Job waits for them again.
        tar_path.unlink(missing_ok=True)
        stamp.unlink(missing_ok=True)
        print(f"{TAR} doesn't match its .sha256: both deleted; copy both in again", file=sys.stderr, flush=True)
    try:
        unpack(tar_path, staging)
    finally:
        tar_path.unlink(missing_ok=True)
    stamp.unlink(missing_ok=True)
    sessions = sum(1 for p in (staging / "library").iterdir() if p.is_dir())
    # Whose the space is, before anything is copied: the operator checks it, and a space that
    # somebody other than the person named has signed in to is refused now.
    found = subprocess.run([*command, "whose", "--issuer", issuer, "--subject", subject, "--home", str(home)],
                           capture_output=True, text=True)
    sys.stderr.write(found.stderr)
    if found.returncode != 0:
        shutil.rmtree(staging, ignore_errors=True)
        return found.returncode
    profile = json.loads(found.stdout or "null") or {}
    # Whose it is: who has signed in to it, else whom an earlier copy-in made it for.
    owner = profile.get("username") or profile.get("copiedFor")
    if username and owner and owner != username:
        shutil.rmtree(staging, ignore_errors=True)
        print(f"Can't copy it in: the space of that subject is {owner}'s, not {username}'s: "
              "check copyIn.subject", file=sys.stderr, flush=True)
        return 2
    print(f"checked and unpacked: {sessions} sessions, for {subject}"
          f"{' (' + username + ')' if username else ''}. If that is whose they are, stop the server now, and say so with: "
          f"touch {incoming / GO}", flush=True)
    _wait_for(incoming / GO, until, "the word that the server has stopped", filled=False)
    done = subprocess.run([*command, "copy-in", "--issuer", issuer, "--subject", subject,
                           *(["--username", username] if username else []),
                           "--from-home", str(staging / "home"), "--from-library", str(staging / "library"),
                           "--home", str(home), "--library", str(library)])
    shutil.rmtree(staging, ignore_errors=True)
    (incoming / GO).unlink(missing_ok=True)
    print("copied in: start the server again" if done.returncode == 0 else "nothing more was copied: see above", flush=True)
    return done.returncode


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="copy-in.py", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("pack", help="a tar of a single-user library, to copy into the Job's pod")
    a.add_argument("--from-home", required=True, type=Path, help="the single-user app's settings folder")
    a.add_argument("--from-library", required=True, type=Path, help="the single-user app's library folder")
    a.add_argument("--out", type=Path, default=Path(TAR))
    b = sub.add_parser("receive", help="(in the copy-in Job) wait for the tar, check it, then copy it into the space")
    b.add_argument("--incoming", required=True, type=Path)
    b.add_argument("--staging", required=True, type=Path)
    b.add_argument("--wait", type=float, default=86400.0, metavar="SECONDS")
    b.add_argument("--issuer", required=True)
    b.add_argument("--subject", required=True)
    b.add_argument("--username", help="whose the space is to be: one somebody else has signed in to is refused")
    b.add_argument("--home", required=True, type=Path)
    b.add_argument("--library", required=True, type=Path)
    args = p.parse_args(argv)
    try:
        if args.command == "pack":
            print(json.dumps(pack(args.from_home, args.from_library, args.out)))
            return 0
        return receive(args.incoming, args.staging, args.wait, args.issuer, args.subject, args.home, args.library,
                       username=args.username)
    except (ValueError, TimeoutError, OSError, tarfile.TarError) as e:
        print(f"Can't copy it in: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
