#!/usr/bin/env bash
# Writes the locks of the hybrid engine's two environments of its own (docs/desktop/engines.md, "Set
# up the hybrid"): exactly the pins of tools/sedicow-requirements.txt and
# tools/cohere-requirements.txt, each with its SHA-256. Run it after either file changes:
#
#   desktop/docker/hybrid-lock.sh
#
# Its third environment, NeMo's for the diarizer, is Pandemonium's: requirements-pandemonium.lock,
# which docker/pandemonium-lock.sh writes.
#
# Nothing is resolved: the requirements are the whole environment already (uv pip compile
# --no-deps), and tests/test_locks.py checks that each lock has every one of them at its version.
# Each package comes from one index only, as in docker/lock.sh: PyTorch's builds (torch, the
# torchaudio and triton that go with it) from PyTorch's own index, everything else from PyPI.
# Needs uv. Writes requirements-sedicow.lock and requirements-cohere.lock beside this script.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DESKTOP="$(dirname "$HERE")"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

lock() {  # name, Python version, PyTorch's index, what comes from it
  local name="$1" python="$2" index="$3" from_pytorch="$4"
  local requirements="$DESKTOP/tools/$name-requirements.txt" out="$HERE/requirements-$name.lock"
  mkdir "$work/$name"
  # One requirement a line, comments taken off; each one name==version.
  sed -e 's/#.*//' -e 's/[[:space:]]*$//' -e '/^$/d' "$requirements" > "$work/$name/requirements.in"
  if grep -qv '^[A-Za-z0-9][A-Za-z0-9._-]*==[^ ]*$' "$work/$name/requirements.in"; then
    echo "hybrid-lock.sh: every requirement in $requirements must be name==version:" >&2
    grep -v '^[A-Za-z0-9][A-Za-z0-9._-]*==[^ ]*$' "$work/$name/requirements.in" >&2
    exit 1
  fi
  for pkg in $from_pytorch; do
    grep -qi "^$pkg==" "$work/$name/requirements.in" || { echo "hybrid-lock.sh: $requirements has no $pkg" >&2; exit 1; }
  done
  {
    echo '[project]'
    echo "name = \"audiocool-hybrid-$name\""
    echo 'version = "0"'
    echo "requires-python = \"==$python.*\""
    echo 'dependencies = ['
    sed 's/.*/  "&",/' "$work/$name/requirements.in"
    echo ']'
    echo
    echo '[[tool.uv.index]]'
    echo 'name = "pytorch"'
    echo "url = \"$index\""
    echo 'explicit = true'
    echo
    echo '[tool.uv.sources]'
    for pkg in $from_pytorch; do echo "$pkg = { index = \"pytorch\" }"; done
  } > "$work/$name/pyproject.toml"
  # --no-config: no uv.toml of the machine's adds an index. --no-deps: the pins as they are.
  (cd "$work/$name" && uv pip compile pyproject.toml --quiet --no-config --no-deps --python-version "$python" \
    --python-platform x86_64-manylinux_2_28 --generate-hashes --no-header --no-annotate --emit-index-annotation \
    --index-url https://pypi.org/simple -o "$work/$name.lock")
  # As many packages as requirements, every one hashed and from the index it is tied to.
  local want got
  want="$(wc -l < "$work/$name/requirements.in")"
  got="$(grep -c '^[A-Za-z0-9]' "$work/$name.lock")"
  [ "$want" = "$got" ] || { echo "hybrid-lock.sh: $want requirements in $requirements, but $got packages in the lock" >&2; exit 1; }
  awk -v index_="$index" -v from_pytorch=" $from_pytorch " '
    /^[A-Za-z0-9]/ { if (name != "" && !(hashed && seen)) { print "hybrid-lock.sh: " name " has no hash or no index" > "/dev/stderr"; bad = 1 }
                     name = tolower($1); sub(/==.*/, "", name); hashed = 0; seen = 0 }
    /--hash=sha256:/ { hashed = 1 }
    /^    # from / {
      seen = 1
      want = index(from_pytorch, " " name " ") ? index_ : "https://pypi.org/simple"
      if ($3 != want) { print "hybrid-lock.sh: " name " came from " $3 ", not " want > "/dev/stderr"; bad = 1 }
    }
    END { if (name != "" && !(hashed && seen)) { print "hybrid-lock.sh: " name " has no hash or no index" > "/dev/stderr"; bad = 1 }
          exit bad }' "$work/$name.lock"
  {
    echo "# The hybrid engine's $name environment, written by desktop/docker/hybrid-lock.sh from"
    echo "# tools/$name-requirements.txt: don't edit by hand. Python $python. $from_pytorch from"
    echo "# $index, the rest from https://pypi.org/simple (each says where from)."
    echo "# Installed with pip install --require-hashes --no-deps, so each file is the one hashed here."
    cat "$work/$name.lock"
  } > "$out"
  echo "wrote $out"
}

lock sedicow 3.12 https://download.pytorch.org/whl/cu130 "torch torchaudio triton"
lock cohere 3.12 https://download.pytorch.org/whl/cu128 "torch triton"
