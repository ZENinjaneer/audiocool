"""What carry-bundle.sh needs to know of bundles of models (python -m audiocool_desktop.model_volume
bundle's tars) without unpacking them, and of the release it carries them into:

    python3 -I bundles.py holds BUNDLE          what it holds: its parts, then its speech models, a line each
    python3 -I bundles.py sets VALUES BUNDLE... the helm --set arguments that make the release wait for
                                                these too, one a line (none if it does already)
    python3 -I bundles.py package VALUES DIR    the bundles of the package in DIR (its models/models.tsv)
                                                that hold what the release's values name, a line each
    python3 -I bundles.py pieces BUNDLE         the files it is, in order (itself, or its pieces)
    python3 -I bundles.py select DIR PARTS ALWAYS
                                                the chart's values (JSON) for the package in DIR: of the
                                                parts asked for (PARTS, comma-separated), those it holds,
                                                and its speech models; a part asked for that it hasn't
                                                stops it, unless it is one of those up.sh always asks for
                                                (ALWAYS), which is left out and said so
    python3 -I bundles.py parts VALUES          the helm --set argument of those values' parts (select's)

A bundle is a file, or pieces of one (BUNDLE.000, BUNDLE.001, ...), and its manifest is its first
member, so only the start of it is read. VALUES is ``helm get values --all -o json`` of the
release. The standard library only: it runs with the machine's python3, outside the image.
"""

from __future__ import annotations

import json
import sys
import tarfile
from pathlib import Path

MANIFEST = "audiocool-models.json"


def first_file(bundle: Path) -> Path:
    """The bundle's file, or its first piece."""
    if bundle.is_file():
        return bundle
    first = bundle.with_name(bundle.name + ".000")
    if first.is_file():
        return first
    raise SystemExit(f"{bundle}: there is no such bundle (nor its pieces, {bundle.name}.000 ...)")


def pieces(bundle: Path) -> list[Path]:
    """The files the bundle is, in order: itself, or its pieces."""
    if bundle.is_file():
        return [bundle]
    found = sorted(bundle.parent.glob(bundle.name + ".[0-9][0-9][0-9]"))
    if not found or found[0].name != bundle.name + ".000":
        raise SystemExit(f"{bundle}: there is no such bundle (nor its pieces, {bundle.name}.000 ...)")
    for n, path in enumerate(found):
        if path.name != f"{bundle.name}.{n:03d}":
            raise SystemExit(f"{bundle}: piece {n:03d} is missing")
    return found


def holds(bundle: Path) -> tuple[list[str], list[str]]:
    """The parts and the speech models (REPO@REVISION) the bundle's manifest names."""
    with tarfile.open(first_file(bundle), mode="r|") as tar:
        member = next(iter(tar), None)
        if member is None or member.name != MANIFEST or not member.isreg():
            raise SystemExit(f"{bundle}: its first member isn't {MANIFEST}: is it a bundle of models?")
        data = json.loads(tar.extractfile(member).read())
    parts = list(data.get("parts", {}))
    speech = [f"{repo}@{entry['revision']}" for repo, entry in data.get("speech", {}).items()]
    if not parts and not speech:
        raise SystemExit(f"{bundle}: its manifest names nothing")
    return parts, speech


def models_values(values: dict) -> tuple[str, list[str], list[str]]:
    """The release's models.fill.source, models.parts and models.speech (as REPO@REVISION)."""
    models = values.get("models") or {}
    speech = [f"{s['repo']}@{s['revision']}" for s in models.get("speech") or []]
    return (models.get("fill") or {}).get("source", "huggingface"), list(models.get("parts") or []), speech


def sets(values: dict, bundles: list[Path], extra_speech: list[str] = ()) -> list[str]:
    """helm --set arguments that have the release's models Job take bundles and wait for what
    these hold besides what it names already; none if it does all that already."""
    source, parts, speech = models_values(values)
    want_parts, want_speech = list(parts), list(speech)
    for bundle in bundles:
        more_parts, more_speech = holds(bundle)
        want_parts += [p for p in more_parts if p not in want_parts]
        want_speech += [s for s in more_speech if s not in want_speech]
    want_speech += [s for s in extra_speech if s not in want_speech]
    # A speech model at another revision than the release names takes its place.
    by_repo: dict[str, str] = {}
    for spec in want_speech:
        by_repo[spec.split("@")[0]] = spec
    want_speech = list(by_repo.values())
    if source == "bundle" and want_parts == parts and want_speech == speech:
        return []
    out = ["models.fill.source=bundle", parts_set(want_parts)]
    for i, spec in enumerate(want_speech):
        repo, revision = spec.split("@")
        out += [f"models.speech[{i}].repo={repo}", f"models.speech[{i}].revision={revision}"]
    return out


def parts_set(parts: list[str]) -> str:
    """The helm --set argument that makes models.parts these. None is null: helm reads ``{}`` as a
    list of one empty name, and --set-json goes before every --set, whichever comes first."""
    return "models.parts={" + ",".join(parts) + "}" if parts else "models.parts=null"


def table(folder: Path) -> list[dict]:
    """The rows of the package's models/models.tsv."""
    path = folder / "models" / "models.tsv"
    if not path.is_file():
        raise SystemExit(f"{folder} has no models/models.tsv: is it the package's folder?")
    head, *lines = path.read_text().splitlines()
    keys = head.lstrip("# ").split("\t")
    return [dict(zip(keys, line.split("\t"))) for line in lines if line and not line.startswith("#")]


def select(folder: Path, asked: list[str], always: list[str]) -> tuple[dict, list[str]]:
    """The chart's values for the package's models: of the parts asked for, those its bundles hold,
    and every speech model they hold; with what was left out. A part asked for that the package
    hasn't stops it, unless it is one that is always asked for."""
    rows = table(folder)
    held = [x for r in rows for x in r.get("parts", "").split(",") if x and x != "-"]
    speech = [x for r in rows for x in r.get("speech", "").split(",") if x and x != "-"]
    missing = [p for p in asked if p not in held and p not in always]
    if missing:
        raise SystemExit(f"the package has no bundle of {', '.join(missing)} (models/models.tsv holds "
                         f"{', '.join(held + speech) or 'nothing'})")
    sizes = [int(r["bytes"]) for r in rows if r.get("bytes", "").isdigit()]
    values = {"models": {"parts": [p for p in asked if p in held],
                         "speech": [{"repo": x.split("@")[0], "revision": x.split("@")[1]} for x in speech]}}
    if not speech:
        values["models"]["allowNoSpeech"] = True
    if sizes:
        # What the bundles unpack into, and room for the largest while it is unpacked.
        values["persistence"] = {"models": {"size": f"{-(-(sum(sizes) + max(sizes)) // 2**30) + 2}Gi"}}
    return values, [p for p in asked if p not in held]


def package(values: dict, folder: Path) -> list[Path]:
    """The bundles of the package (its models/models.tsv) that hold the parts and speech models the
    release names, in the table's order. Stops on one that none holds."""
    _, parts, speech = models_values(values)
    rows = table(folder)
    chosen: list[Path] = []
    for want, column in [(p, "parts") for p in parts] + [(s, "speech") for s in speech]:
        row = next((r for r in rows if want in r.get(column, "").split(",")), None)
        if row is None:
            raise SystemExit(f"the package has no bundle with {want} (models/models.tsv)")
        path = folder / "models" / row["file"]
        if path not in chosen:
            chosen.append(path)
    order = [folder / "models" / r["file"] for r in rows]
    return sorted(chosen, key=order.index)


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "holds":
        parts, speech = holds(Path(argv[1]))
        print(",".join(parts))
        print(" ".join(speech))
        return 0
    if len(argv) >= 2 and argv[0] == "sets":
        values = json.loads(Path(argv[1]).read_text())
        bundles = [Path(a) for a in argv[2:] if "@" not in a or Path(a).exists()]
        extra = [a for a in argv[2:] if "@" in a and not Path(a).exists()]
        print("\n".join(sets(values, bundles, extra)))
        return 0
    if len(argv) == 3 and argv[0] == "package":
        for path in package(json.loads(Path(argv[1]).read_text()), Path(argv[2])):
            print(path)
        return 0
    if len(argv) == 4 and argv[0] == "select":
        values, left = select(Path(argv[1]), [x for x in argv[2].split(",") if x], [x for x in argv[3].split(",") if x])
        if left:
            print(f"The package has no {', '.join(left)}: the server goes without", file=sys.stderr)
        print(json.dumps(values))
        return 0
    if len(argv) == 2 and argv[0] == "parts":
        print(parts_set(json.loads(Path(argv[1]).read_text())["models"]["parts"]))
        return 0
    if len(argv) >= 2 and argv[0] == "pieces":
        for path in pieces(Path(argv[1])):
            print(path)
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
