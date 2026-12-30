#!/usr/bin/env bash
# Builds what the optional hybrid engine needs: a meeting transcribed by Cohere Transcribe 2.0,
# with SE-DiCoW writing the stretches where people talk at once and Nemotron 3 Diarization saying
# who speaks when (docs/desktop/engines.md, "Set up the hybrid"). run.sh never runs this. Do it
# once, by hand:
#
#   tools/setup_hybrid.sh          into desktop/.cache/hybrid
#   tools/setup_hybrid.sh DIR      into another folder
#
# It makes three Python environments, each from a lock that gives every package's file with its
# SHA-256, because the three models need three different PyTorch and Transformers versions, none
# of them the desktop's:
#   DIR/nemo            Python 3.12 with PyTorch 2.14.1 and NeMo, for the diarizer: Pandemonium's
#                       environment (docker/requirements-pandemonium.lock; about 6 GB)
#   DIR/sedicow         Python 3.12 with the packages BUT run SE-DiCoW with
#                       (docker/requirements-sedicow.lock; about 3.4 GB)
#   DIR/TS-ASR-Whisper  their inference code, github.com/BUTSpeechFIT/TS-ASR-Whisper at one
#                       commit, with BUT's patch and decoding settings, put on that environment's path
#   DIR/cohere          Python 3.12 with Transformers 5.27.1 and the desktop's PyTorch, for
#                       Cohere Transcribe 2.0 (docker/requirements-cohere.lock; about 6.5 GB)
# and downloads the four models (11 GB, fixed revisions, checked by SHA-256) into the model cache
# the desktop uses. It needs curl, patch, a C++ compiler (one package of SE-DiCoW's, meeteval, is
# built from source), and uv or Python 3.12; the engine itself needs Linux and an NVIDIA
# GPU. Running it again changes only what is out of date.
#
# The models have licences of their own, which you take on by using them: Cohere Transcribe 2.0,
# SE-DiCoW and Qwen3-ForcedAligner are Apache-2.0, Nemotron 3 Diarization is under the OpenMDW
# License Agreement 1.1 (see NOTICE).
set -euo pipefail

case "${1:-}" in
  -h|--help) sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
esac

cd "$(dirname "${BASH_SOURCE[0]}")/.."
HERE="$PWD"
WORKER="$HERE/audiocool_desktop/engines/hybrid_worker.py"
NEMO_LOCK="$HERE/docker/requirements-pandemonium.lock"
SEDICOW_LOCK="$HERE/docker/requirements-sedicow.lock"
COHERE_LOCK="$HERE/docker/requirements-cohere.lock"
# TS-ASR-Whisper at the commit BUT's benchmark runs, and from github.com/BUTSpeechFIT/Pandemonium
# at the commit the Pandemonium engine pins, BUT's patch to it and their SE-DiCoW decoding settings.
TSASR_COMMIT="0966c5a964f5a6f83955bd26882bb9b8edbda695"
TSASR_URL="https://github.com/BUTSpeechFIT/TS-ASR-Whisper/archive/$TSASR_COMMIT.tar.gz"
TSASR_SHA256="612992842575a4681be4b64de4583c4365c291f1485efc9b662c992cc6d8025c"
BUT_BENCHMARK="https://raw.githubusercontent.com/BUTSpeechFIT/Pandemonium/1905ceb7fc0d6516278fcd30addba29bcaeb8083/benchmark/systems/dicow"
PATCH_SHA256="8a5f3cbd6f9f39666ec05b7da410bb4dfe520e40fef527688ba53e8ca0d23725"
DECODE_SHA256="bcd10c2fc87fd44922e67c135a4e616d2de539cf74c2d43765f4092e1514880e"
# Where the desktop keeps its models, unless you keep a Hugging Face cache elsewhere.
export HF_HOME="${HF_HOME:-$HERE/.cache/huggingface}"

for tool in curl patch; do
  command -v "$tool" >/dev/null 2>&1 || { echo "$tool is needed" >&2; exit 1; }
done
command -v "${CXX:-c++}" >/dev/null 2>&1 || { echo "a C++ compiler is needed (meeteval, one of SE-DiCoW's packages, is built from source)" >&2; exit 1; }
DIR="${1:-$HERE/.cache/hybrid}"
mkdir -p "$DIR"
DIR="$(cd "$DIR" && pwd)"

venv() {  # folder, Python version: makes the environment if it isn't there
  [ -x "$1/bin/python" ] && return
  if command -v uv >/dev/null 2>&1; then
    uv venv --seed --python "$2" "$1"
  else
    local base="${PYTHON:-$(command -v "python$2" || true)}"
    [ -n "$base" ] || { echo "Python $2 is needed (or uv, which fetches it)" >&2; exit 1; }
    "$base" -m venv "$1"
  fi
}

part() {  # lock, index, then package names (all if none): those of the lock's packages from that index
  # (A package the lock names by an archive's address, NeMo in Pandemonium's, comes with PyPI's.)
  awk -v want="$2" -v names=" ${*:3} " '
    function flush() { if (block != "" && (from == want || (from == "" && want == "https://pypi.org/simple")) && (names ~ /^ *$/ || index(names, " " name " "))) printf "%s", block; block = ""; from = "" }
    /^[A-Za-z0-9]/ { flush(); name = tolower($1); sub(/==.*/, "", name) }
    /^    # from / { from = $3 }
    block != "" || /^[A-Za-z0-9]/ { block = block $0 "\n" }
    END { flush() }' "$1"
}

install_lock() {  # Python, lock, PyTorch's index in it ("": none), the packages built from source need first
  local py="$1" lock="$2" index="$3" first="$4" work
  work="$(mktemp -d)"
  part "$lock" https://pypi.org/simple $first > "$work/first.txt"
  part "$lock" https://pypi.org/simple > "$work/pypi.txt"
  # Each file is the one the lock hashed (--require-hashes), from the index it was locked from, and
  # nothing comes with it that the lock doesn't name (--no-deps). What has no wheel is built with
  # the lock's own setuptools (and SE-DiCoW's Cython and numpy), installed first, not with
  # whatever is newest.
  local pip=("$py" -m pip install --quiet --disable-pip-version-check --no-deps --require-hashes)
  if command -v uv >/dev/null 2>&1; then pip=(uv pip install --quiet --python "$py" --no-config --no-deps --require-hashes); fi
  if [ -n "$index" ]; then
    part "$lock" "$index" > "$work/pytorch.txt"
    "${pip[@]}" --only-binary :all: --index-url "$index" -r "$work/pytorch.txt"
  fi
  if [ -n "$first" ]; then "${pip[@]}" --only-binary :all: --index-url https://pypi.org/simple -r "$work/first.txt"; fi
  "${pip[@]}" --no-build-isolation --index-url https://pypi.org/simple -r "$work/pypi.txt"
  rm -rf "$work"
}

up_to_date() {  # environment, what it was made from: whether it was made from exactly that
  [ "$(cat "$1/.audiocool-deps" 2>/dev/null || true)" = "$(cat "${@:2}" | sha256sum | cut -c1-16)" ]
}

made() { cat "${@:2}" | sha256sum | cut -c1-16 > "$1/.audiocool-deps"; }

fetch() {  # url, SHA-256, where to: a file checked against its SHA-256
  curl -fsSL --retry 4 -o "$3.part" "$1"
  [ "$(sha256sum "$3.part" | cut -d' ' -f1)" = "$2" ] || { rm -f "$3.part"; echo "$1 is not the file this was tested with (its SHA-256 differs)" >&2; exit 1; }
  mv "$3.part" "$3"
}

echo "1/5  The diarizer's environment (NeMo) in $DIR/nemo"
venv "$DIR/nemo" 3.12
if ! up_to_date "$DIR/nemo" "$NEMO_LOCK"; then
  echo "     Installing PyTorch and NeMo (a few GB of downloads the first time) ..."
  # All from PyPI, PyTorch too, and NeMo from GitHub's archive of its commit, built with the lock's setuptools.
  install_lock "$DIR/nemo/bin/python" "$NEMO_LOCK" "" "setuptools"
  made "$DIR/nemo" "$NEMO_LOCK"
fi

echo "2/5  SE-DiCoW's environment in $DIR/sedicow"
venv "$DIR/sedicow" 3.12
if ! up_to_date "$DIR/sedicow" "$SEDICOW_LOCK"; then
  echo "     Installing PyTorch and TS-ASR-Whisper's packages (a few GB of downloads the first time) ..."
  install_lock "$DIR/sedicow/bin/python" "$SEDICOW_LOCK" https://download.pytorch.org/whl/cu130 "setuptools wheel cython numpy"
  made "$DIR/sedicow" "$SEDICOW_LOCK"
fi

echo "3/5  SE-DiCoW's inference code in $DIR/TS-ASR-Whisper"
CODE="$DIR/TS-ASR-Whisper"
STAMP="$TSASR_COMMIT $PATCH_SHA256 $DECODE_SHA256"
if [ "$(cat "$CODE/.audiocool-code" 2>/dev/null || true)" != "$STAMP" ]; then
  work="$(mktemp -d "$DIR/.code.XXXXXX")"
  fetch "$TSASR_URL" "$TSASR_SHA256" "$work/code.tar.gz"
  fetch "$BUT_BENCHMARK/ts-asr-whisper.patch" "$PATCH_SHA256" "$work/ts-asr-whisper.patch"
  fetch "$BUT_BENCHMARK/bench_se_dicow.yaml" "$DECODE_SHA256" "$work/bench_se_dicow.yaml"
  tar -xzf "$work/code.tar.gz" -C "$work"
  patch -s -p1 -d "$work/TS-ASR-Whisper-$TSASR_COMMIT" < "$work/ts-asr-whisper.patch"
  cp "$work/bench_se_dicow.yaml" "$work/TS-ASR-Whisper-$TSASR_COMMIT/configs/decode/"
  echo "$STAMP" > "$work/TS-ASR-Whisper-$TSASR_COMMIT/.audiocool-code"
  rm -rf "$CODE"
  mv "$work/TS-ASR-Whisper-$TSASR_COMMIT" "$CODE"
  rm -rf "$work"
fi
# A .pth file puts its folder on the environment's path; the worker imports TS-ASR-Whisper from it.
SITE="$("$DIR/sedicow/bin/python" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
echo "$CODE/src" > "$SITE/audiocool-ts-asr-whisper.pth"

echo "4/5  Cohere Transcribe 2.0's environment in $DIR/cohere"
venv "$DIR/cohere" 3.12
if ! up_to_date "$DIR/cohere" "$COHERE_LOCK"; then
  echo "     Installing PyTorch and Transformers (a few GB of downloads the first time) ..."
  install_lock "$DIR/cohere/bin/python" "$COHERE_LOCK" https://download.pytorch.org/whl/cu128 ""
  made "$DIR/cohere" "$COHERE_LOCK"
fi

echo "5/5  The models, in $HF_HOME"
echo "     Cohere Transcribe 2.0 (Cohere), SE-DiCoW (BUT Speech@FIT), Qwen3-ForcedAligner (Qwen): Apache-2.0."
echo "     Nemotron 3 Diarization (NVIDIA): OpenMDW License Agreement 1.1."
"$DIR/nemo/bin/python" -I "$WORKER" --fetch diarizer
"$DIR/sedicow/bin/python" -I "$WORKER" --fetch se-dicow
"$DIR/cohere/bin/python" -I "$WORKER" --fetch cohere
"$DIR/cohere/bin/python" -I "$WORKER" --fetch aligner

cat <<DONE

Done. To put the hybrid among the models, tell AudioCool Desktop where these Pythons are, then start it again.
Either add this to config.json (~/.config/audiocool-desktop/, while the desktop isn't running):
    "nemotronPython": "$DIR/nemo/bin/python",
    "seDicowPython": "$DIR/sedicow/bin/python",
    "coherePython": "$DIR/cohere/bin/python"
or start the desktop with them for one run:
    AUDIOCOOL_NEMOTRON_PYTHON="$DIR/nemo/bin/python" AUDIOCOOL_SE_DICOW_PYTHON="$DIR/sedicow/bin/python" \\
      AUDIOCOOL_COHERE_PYTHON="$DIR/cohere/bin/python" ./run.sh
The diarizer's environment is Pandemonium's: a Python tools/setup_pandemonium.sh made serves as well.
DONE
