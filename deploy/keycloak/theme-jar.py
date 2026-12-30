"""Makes a JAR of AudioCool's login theme (deploy/keycloak/themes/audiocool) for a Keycloak of a
site's own, which takes a theme as a JAR in its providers folder as well as a folder in its themes
folder:

    python3 -I deploy/keycloak/theme-jar.py [--out FILE]        (by default audiocool-theme.jar)

and then, in Keycloak's image or its machine (Keycloak 26):

    cp audiocool-theme.jar /opt/keycloak/providers/
    /opt/keycloak/bin/kc.sh build       (for a Keycloak started --optimized; a plain start does
                                         it as it starts)

The JAR holds the theme's folder under theme/audiocool/, and META-INF/keycloak-themes.json naming
the theme and its kinds (login), as Keycloak's guide to themes has a theme's archive. The same
folder makes the same JAR, byte for byte: its entries in a fixed order, stored as they are (no
compression, whose output may differ between one zlib and another), each dated 1980-01-01, zip's
earliest date, and readable by all; so a JAR can be checked against the source it was made from by
its SHA-256, which is printed. Python's own library only, no Java. docs/deploy/access.md ("Sign-in
pages in AudioCool's look") says how to set a realm to the theme.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

#: The theme's folder: its name is the theme's.
THEME = Path(__file__).resolve().parent / "themes" / "audiocool"
#: Zip's earliest date, given every entry so that the JAR depends on the files alone.
EPOCH = (1980, 1, 1, 0, 0, 0)


def entries(theme: Path) -> list[tuple[str, bytes]]:
    """The JAR's entries, each a name and its contents, in the order they go in: the manifest,
    the list of themes Keycloak reads, then every file of the theme's folder by its path."""
    kinds = sorted(p.parent.name for p in theme.glob("*/theme.properties"))
    if not kinds:
        raise SystemExit(f"No theme at {theme}: no folder of it has a theme.properties.")
    listing = {"themes": [{"name": theme.name, "types": kinds}]}
    files = sorted((p.relative_to(theme).as_posix(), p) for p in theme.rglob("*") if p.is_file())
    return ([("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\r\nCreated-By: deploy/keycloak/theme-jar.py\r\n\r\n"),
             ("META-INF/keycloak-themes.json", (json.dumps(listing, indent=2) + "\n").encode())]
            + [(f"theme/{theme.name}/{path}", p.read_bytes()) for path, p in files])


def write(out: Path, theme: Path = THEME) -> str:
    """Writes the JAR of ``theme`` to ``out``; returns its SHA-256."""
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as jar:
        for name, data in entries(theme):
            info = zipfile.ZipInfo(name, date_time=EPOCH)
            info.create_system = 3  # (Unix, whose permissions these are: rw-r--r--)
            info.external_attr = 0o100644 << 16
            jar.writestr(info, data)
    return hashlib.sha256(out.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="A JAR of AudioCool's login theme, for a Keycloak's providers folder.")
    p.add_argument("--out", type=Path, default=Path("audiocool-theme.jar"), help="where the JAR goes (default: audiocool-theme.jar)")
    args = p.parse_args(argv)
    sha256 = write(args.out)
    print(f"{args.out}: the login theme {THEME.name}, SHA-256 {sha256}")
    print(f"Put it in Keycloak's /opt/keycloak/providers/ (then kc.sh build, for a Keycloak started --optimized),"
          f" and set the realm's login theme to {THEME.name}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
