"""Fills in the test realm (realm.json, on standard input) with the passwords and the client
secret up.sh keeps in its state folder, and the app's port, and writes it to standard output.

    python3 -I fill-realm.py STATE APP_PORT < realm.json > STATE/realm.json

The secrets are read from their files here, so that none of them is ever a program's argument
(which every account on the machine can read while the program runs). Only Python's standard
library.
"""

from __future__ import annotations

import sys
from pathlib import Path

#: What in realm.json stands for each secret, and the file of the state folder that holds it.
MARKS = {"__ADA_PASSWORD__": "ada-password", "__GRACE_PASSWORD__": "grace-password",
         "__MALLORY_PASSWORD__": "mallory-password", "__CLIENT_SECRET__": "client-secret"}


def fill(realm: str, state: Path, app_port: str) -> str:
    for mark, name in MARKS.items():
        value = (state / name).read_text(encoding="utf-8").strip()
        if not value or any(c in value for c in '"\\'):
            raise ValueError(f"{state / name} isn't a secret up.sh made")
        realm = realm.replace(mark, value)
    if not app_port.isdigit():
        raise ValueError(f"{app_port!r} isn't a port")
    return realm.replace("__APP_PORT__", app_port)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    sys.stdout.write(fill(sys.stdin.read(), Path(argv[0]), argv[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
