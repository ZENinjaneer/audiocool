#!/usr/bin/env bash
# Writes the lock of the optional Pandemonium engine's environment as the models volume holds it
# (python -m audiocool_desktop.model_volume, part "pandemonium"): exactly the pins of
# tools/pandemonium-requirements.txt, each with its SHA-256. Run it after that file changes:
#
#   desktop/docker/pandemonium-lock.sh
#
# The requirements name NeMo by its git repository at a commit, which setup_pandemonium.sh
# installs with git. The image has no git, so the lock names GitHub's archive of the same commit
# instead, checked by its SHA-256 like every other file (GitHub's archive of it came out the same,
# byte for byte, each time it was fetched; were it ever to change, the install would stop at the
# hash rather than take another). Every other package comes from PyPI, as setup_pandemonium.sh
# installs it.
# Nothing is resolved: the requirements are the whole environment already (uv pip compile
# --no-deps), and tests/test_locks.py checks that the lock has each of them at its version.
# Needs uv. Writes requirements-pandemonium.lock beside this script.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DESKTOP="$(dirname "$HERE")"
REQUIREMENTS="$DESKTOP/tools/pandemonium-requirements.txt"
OUT="$HERE/requirements-pandemonium.lock"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
# One requirement a line, comments taken off; NeMo's git URL as GitHub's archive of its commit.
sed -e 's/#.*//' -e 's/[[:space:]]*$//' -e '/^$/d' \
    -e 's|^nemo-toolkit @ git+https://github.com/\([^/]*\)/\([^/@]*\)\.git@\([0-9a-f]\{40\}\)$|nemo-toolkit @ https://github.com/\1/\2/archive/\3.tar.gz|' \
    "$REQUIREMENTS" > "$work/pandemonium.in"
grep -q '^nemo-toolkit @ https://github.com/.*/archive/[0-9a-f]\{40\}\.tar\.gz$' "$work/pandemonium.in" \
  || { echo "pandemonium-lock.sh: no nemo-toolkit @ git+https://github.com/...git@<commit> in $REQUIREMENTS" >&2; exit 1; }
if grep -v '^nemo-toolkit @ ' "$work/pandemonium.in" | grep -qv '^[A-Za-z0-9][A-Za-z0-9._-]*==[^ ]*$'; then
  echo "pandemonium-lock.sh: every requirement but NeMo must be name==version:" >&2
  grep -v '^nemo-toolkit @ ' "$work/pandemonium.in" | grep -v '^[A-Za-z0-9][A-Za-z0-9._-]*==[^ ]*$' >&2
  exit 1
fi
# --no-config: no uv.toml of the machine's adds an index. --no-deps: the pins as they are.
(cd "$work" && uv pip compile pandemonium.in --quiet --no-config --no-deps --python-version 3.12 \
  --python-platform x86_64-manylinux_2_28 --generate-hashes --no-header --no-annotate --emit-index-annotation \
  --index-url https://pypi.org/simple -o "$work/pandemonium.lock")
# The lock has as many packages as the requirements, and every one of them has a hash.
want="$(wc -l < "$work/pandemonium.in")"
got="$(grep -c '^[A-Za-z0-9]' "$work/pandemonium.lock")"
[ "$want" = "$got" ] || { echo "pandemonium-lock.sh: $want requirements, but $got packages in the lock" >&2; exit 1; }
awk '/^[A-Za-z0-9]/ { if (name != "" && !hashed) { print "pandemonium-lock.sh: " name " has no hash" > "/dev/stderr"; bad = 1 }
                      name = $1; hashed = 0 }
     /--hash=sha256:/ { hashed = 1 }
     END { if (name != "" && !hashed) { print "pandemonium-lock.sh: " name " has no hash" > "/dev/stderr"; bad = 1 }
           exit bad }' "$work/pandemonium.lock"
{
  echo "# The optional Pandemonium engine's packages, written by desktop/docker/pandemonium-lock.sh from"
  echo "# tools/pandemonium-requirements.txt: don't edit by hand. NeMo from GitHub's archive of its commit,"
  echo "# the rest from https://pypi.org/simple. The models volume's \"pandemonium\" part installs them"
  echo "# with pip install --require-hashes --no-deps, so each file is the one hashed here."
  cat "$work/pandemonium.lock"
} > "$OUT"
echo "wrote $OUT"
