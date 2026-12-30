#!/usr/bin/env bash
# Builds what the optional Pandemonium engine needs: a meeting transcribed speaker by speaker
# (docs/desktop/engines.md, "Set up Pandemonium"). run.sh never runs this. Do it once, by hand:
#
#   tools/setup_pandemonium.sh          into desktop/.cache/pandemonium
#   tools/setup_pandemonium.sh DIR      into another folder
#
# It makes, with every version fixed:
#   DIR/venv         Python 3.12 with PyTorch 2.14.1 and NeMo at the commit Pandemonium's
#                    publishers validated (tools/pandemonium-requirements.txt; about 6 GB)
#   DIR/Pandemonium  their inference code, github.com/BUTSpeechFIT/Pandemonium at one commit,
#                    put on that environment's path
# and downloads the two models (3 GB, fixed revisions, checked by SHA-256) into the model cache
# the desktop uses. It needs git, and uv or Python 3.12; the engine itself needs Linux and an
# NVIDIA GPU. Running it again changes only what is out of date.
#
# The models have licences of their own, which you take on by using them: Pandemonium is
# CC-BY-4.0, Nemotron 3 Diarization is under the OpenMDW License Agreement 1.1 (see NOTICE).
set -euo pipefail

case "${1:-}" in
  -h|--help) sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
esac

cd "$(dirname "${BASH_SOURCE[0]}")/.."
HERE="$PWD"
PYTHON_VERSION="3.12"
CODE_REPO="https://github.com/BUTSpeechFIT/Pandemonium.git"
CODE_COMMIT="1905ceb7fc0d6516278fcd30addba29bcaeb8083"
REQUIREMENTS="$HERE/tools/pandemonium-requirements.txt"
WORKER="$HERE/audiocool_desktop/engines/pandemonium_worker.py"
# Where the desktop keeps its models, unless you keep a Hugging Face cache elsewhere.
export HF_HOME="${HF_HOME:-$HERE/.cache/huggingface}"

command -v git >/dev/null 2>&1 || { echo "git is needed (for NeMo and Pandemonium's code)" >&2; exit 1; }
DIR="${1:-$HERE/.cache/pandemonium}"
mkdir -p "$DIR"
DIR="$(cd "$DIR" && pwd)"
PY="$DIR/venv/bin/python"

echo "1/3  Python environment in $DIR/venv"
if [ ! -x "$PY" ]; then
  if command -v uv >/dev/null 2>&1; then
    uv venv --python "$PYTHON_VERSION" "$DIR/venv"
  else
    BASE="${PYTHON:-$(command -v "python$PYTHON_VERSION" || true)}"
    [ -n "$BASE" ] || { echo "Python $PYTHON_VERSION is needed (or uv, which fetches it)" >&2; exit 1; }
    "$BASE" -m venv "$DIR/venv"
  fi
fi
WANT="$(sha256sum "$REQUIREMENTS" | cut -c1-16)"
STAMP="$DIR/venv/.audiocool-deps"
if [ "$(cat "$STAMP" 2>/dev/null || true)" != "$WANT" ]; then
  echo "     Installing PyTorch and NeMo (a few GB of downloads the first time) ..."
  if command -v uv >/dev/null 2>&1; then
    uv pip install --python "$PY" -r "$REQUIREMENTS"
  else
    "$PY" -m pip install --upgrade pip
    "$PY" -m pip install -r "$REQUIREMENTS"
  fi
  echo "$WANT" > "$STAMP"
fi

echo "2/3  Pandemonium's inference code in $DIR/Pandemonium"
CODE="$DIR/Pandemonium"
if [ ! -e "$CODE/.git" ] || [ "$(git -C "$CODE" rev-parse HEAD 2>/dev/null || true)" != "$CODE_COMMIT" ]; then
  rm -rf "$CODE"
  git init -q "$CODE"
  git -C "$CODE" fetch -q --depth 1 "$CODE_REPO" "$CODE_COMMIT"
  git -C "$CODE" -c advice.detachedHead=false checkout -q FETCH_HEAD
fi
[ "$(git -C "$CODE" rev-parse HEAD)" = "$CODE_COMMIT" ] || { echo "$CODE is not at $CODE_COMMIT" >&2; exit 1; }
# A .pth file puts its folder on the environment's path: the worker imports pipeline and pandemonium from it.
SITE="$("$PY" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
echo "$CODE/demo" > "$SITE/audiocool-pandemonium.pth"

echo "3/3  The models, in $HF_HOME"
echo "     Pandemonium (BUT Speech@FIT): CC-BY-4.0. Nemotron 3 Diarization (NVIDIA): OpenMDW License Agreement 1.1."
"$PY" -I "$WORKER" --fetch

cat <<DONE

Done. To put Pandemonium among the models, tell AudioCool Desktop where this Python is, then start it again.
Either add this to config.json (~/.config/audiocool-desktop/, while the desktop isn't running):
    "pandemoniumPython": "$PY"
or start the desktop with it for one run:
    AUDIOCOOL_PANDEMONIUM_PYTHON="$PY" ./run.sh
DONE
