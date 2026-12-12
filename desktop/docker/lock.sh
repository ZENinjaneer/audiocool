#!/usr/bin/env bash
# Writes the image's lock files, every package at an exact version with its SHA-256, from
# requirements.txt (less its tests) and PyTorch at run.sh's version. Run it after
# requirements.txt or TORCH_VERSION in run.sh changes:
#
#   desktop/docker/lock.sh [constraints.txt]
#
# The constraints, if given, hold the versions of a tested environment (uv pip freeze of
# desktop/.venv, less torch, or the package lines of the lock files as they are), so that the
# image gets what the tests ran with, not whatever is newest. Needs uv. Writes
# requirements-cpu.lock and requirements-cuda.lock beside this script.
#
# Each package comes from one index only: PyTorch (and the triton it is built with) from
# PyTorch's own, everything else from PyPI. PyTorch's index mirrors some of PyPI's packages
# (numpy, pillow, sympy and more, at versions of its choosing), so a lock that looked at both for
# every package would take a name from whichever offered the best version, and a package put up
# under the same name on the other index could be locked in its place. The resolution is written
# as a small pyproject.toml whose tool.uv.sources tie those to an explicit index, which no other
# package may use. tests/test_locks.py checks what the lock files say of it.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DESKTOP="$(dirname "$HERE")"
TORCH_VERSION="$(sed -n 's/^TORCH_VERSION="\(.*\)"$/\1/p' "$DESKTOP/run.sh")"
[ -n "$TORCH_VERSION" ] || { echo "no TORCH_VERSION in run.sh" >&2; exit 1; }
CONSTRAINTS=()
if [ $# -ge 1 ]; then CONSTRAINTS=(-c "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"); fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
# requirements.txt up to its tests, one requirement a line with its comment taken off.
sed -e '/^# Tests/,$d' -e 's/#.*//' -e 's/[[:space:]]*$//' -e '/^$/d' "$DESKTOP/requirements.txt" > "$work/app.in"
for needed in pyjwt cryptography; do
  grep -qi "^$needed==" "$work/app.in" || { echo "requirements.txt lists no $needed (sign-in needs it)" >&2; exit 1; }
done

for flavour in cpu cuda; do
  # What comes from PyTorch's index: torch, and for CUDA the triton it is built with, whose
  # files there differ from PyPI's triton of the same version. (The NVIDIA libraries it mirrors
  # are the very files PyPI has, so they come from PyPI.) uv ties only direct dependencies to an
  # index, so triton is named as one; torch requires it at one version anyway.
  case "$flavour" in
    cpu) index="https://download.pytorch.org/whl/cpu"; torch="torch==$TORCH_VERSION+cpu"; from_pytorch="torch" ;;
    cuda) index="https://download.pytorch.org/whl/cu128"; torch="torch==$TORCH_VERSION+cu128"; from_pytorch="torch triton" ;;
  esac
  mkdir "$work/$flavour"
  {
    echo '[project]'
    echo "name = \"audiocool-desktop-image-$flavour\""
    echo 'version = "0"'
    echo 'requires-python = "==3.12.*"'
    echo 'dependencies = ['
    { cat "$work/app.in"; echo "$torch"; for name in $from_pytorch; do [ "$name" = torch ] || echo "$name"; done; } | sed 's/.*/  "&",/'
    echo ']'
    echo
    echo '[[tool.uv.index]]'
    echo 'name = "pytorch"'
    echo "url = \"$index\""
    echo 'explicit = true'
    echo
    echo '[tool.uv.sources]'
    for name in $from_pytorch; do echo "$name = { index = \"pytorch\" }"; done
  } > "$work/$flavour/pyproject.toml"
  # --no-config: no uv.toml of the machine's adds an index. PyPI is the only index that isn't
  # explicit, so the default strategy (first index) has just the one to look at for every
  # package but torch.
  (cd "$work/$flavour" && uv pip compile pyproject.toml "${CONSTRAINTS[@]}" --quiet --no-config \
    --python-version 3.12 --python-platform x86_64-manylinux_2_28 --generate-hashes --no-header \
    --no-annotate --emit-index-annotation --index-url https://pypi.org/simple -o "$work/$flavour.lock")
  # Each package must have come from the index it was tied to, and every one must say which.
  awk -v index_="$index" -v from_pytorch=" $from_pytorch " '
    /^[A-Za-z0-9]/ { if (name != "" && !seen) { print "lock.sh: " name " has no index" > "/dev/stderr"; bad = 1 }
                     name = $1; sub(/==.*/, "", name); seen = 0 }
    /^    # from / {
      seen = 1
      want = index(from_pytorch, " " name " ") ? index_ : "https://pypi.org/simple"
      if ($3 != want) { print "lock.sh: " name " came from " $3 ", not " want > "/dev/stderr"; bad = 1 }
    }
    END { if (name != "" && !seen) { print "lock.sh: " name " has no index" > "/dev/stderr"; bad = 1 }
          exit bad }' "$work/$flavour.lock"
  {
    echo "# The image's packages ($flavour), written by desktop/docker/lock.sh: don't edit by hand."
    echo "# $from_pytorch from $index, the rest from https://pypi.org/simple (each says where from)."
    echo "# Installed with pip install --require-hashes --no-deps, so each file is the one hashed here"
    echo "# whichever index serves it."
    cat "$work/$flavour.lock"
  } > "$HERE/requirements-$flavour.lock"
done
echo "wrote $HERE/requirements-cpu.lock and $HERE/requirements-cuda.lock"
