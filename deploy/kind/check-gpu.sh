#!/usr/bin/env bash
# Checks the GPUs of a cluster made by up.sh --gpu, from inside the server's pod: the node offers
# them, the pod has them, PyTorch sees CUDA, a speech model transcribes the public-domain clip on
# a GPU, and the summary model answers on the other GPU if the models volume has it
# (up.sh --gpu --summaries). gpu/check_in_pod.py is what runs in the pod. Where the volume has
# the Pandemonium engine (up.sh --gpu --pandemonium), its environment's PyTorch sees CUDA in the
# pod; where it has the hybrid engine (up.sh --gpu --hybrid), each of its three environments'
# does, with what its model needs (NeMo; TS-ASR-Whisper and meeteval; Transformers 5.27). Given a
# meeting, the engine the server offers for telling voices apart (the hybrid where it is there,
# else Pandemonium) tells them apart, and the hybrid writes a transcript of its own, speaker by
# speaker (check.py --meeting):
#
#   deploy/kind/check-gpu.sh [MEETING.wav [N]]
#
# MEETING.wav is a recording of several people that may be used (an excerpt of the AMI corpus,
# CC BY 4.0, say), and N how many speak in it. It is not in the repository: without one, that
# check is skipped.
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
meeting="${1:-}" people="${2:-}"
[ -z "$meeting" ] || [ -f "$meeting" ] || { echo "$meeting: there is no such file" >&2; exit 2; }
require_cluster
failed=0
ok() { echo "ok   $*"; }
bad() { echo "FAIL $*"; failed=1; }

say "The node and the pod"
node="$CLUSTER-control-plane"
offered="$(k get node "$node" -o jsonpath='{.status.allocatable.nvidia\.com/gpu}')"
[ -n "$offered" ] && [ "$offered" != 0 ] && ok "the node offers $offered GPUs (NVIDIA's device plugin)" || bad "the node offers no GPU"
asked="$(k -n "$NAMESPACE" get deploy "$RELEASE" -o jsonpath='{.spec.template.spec.containers[0].resources.limits.nvidia\.com/gpu}')"
class="$(k -n "$NAMESPACE" get deploy "$RELEASE" -o jsonpath='{.spec.template.spec.runtimeClassName}')"
[ "$asked" = "$offered" ] && [ "$class" = "$GPU_RUNTIME_CLASS" ] && ok "the server's pod asks for $asked GPUs, runtime class $class" \
  || bad "the server's pod asks for '$asked' GPUs with runtime class '$class'"
pod="$(k -n "$NAMESPACE" get pod -l app.kubernetes.io/component=server -o jsonpath='{.items[0].metadata.name}')"
out="$(k -n "$NAMESPACE" exec "$pod" -c server -- nvidia-smi -L 2>&1 || true)"
[ "$(grep -c '^GPU ' <<<"$out")" = "$asked" ] && ok "nvidia-smi in the pod: $(paste -sd ';' <<<"$out")" || bad "nvidia-smi in the pod: $out"
if [ "$GPUS" != all ]; then
  # Given only some of the machine's GPUs (AUDIOCOOL_KIND_GPUS): the node offers those, and the
  # pod's are among them, by UUID (the pod numbers its own from 0).
  chosen="$(gpu_ids)"
  allowed="$(nvidia-smi --query-gpu=index,uuid --format=csv,noheader | chosen_uuids)"
  [ "$(grep -c . <<<"$allowed")" = "$(grep -c . <<<"$chosen")" ] && [ "$offered" = "$(grep -c . <<<"$chosen")" ] \
    && ok "the node offers only the GPUs it was given ($(paste -sd, <<<"$chosen"))" \
    || bad "the node offers $offered GPUs, given $(paste -sd, <<<"$chosen") (on this machine: $(paste -sd, <<<"$allowed"))"
  others="$(grep -o 'UUID: [^)]*' <<<"$out" | cut -d' ' -f2 | grep -vxF -f <(printf '%s\n' "$allowed") || true)"
  [ -z "$others" ] && grep -q 'UUID: ' <<<"$out" && ok "and the pod's GPUs are among them" || bad "the pod has GPUs it wasn't given: ${others:-none listed}"
fi
[ "$(k get namespace "$NAMESPACE" -o jsonpath='{.metadata.labels.pod-security\.kubernetes\.io/enforce}')" = restricted ] \
  && ok "and the pod still meets the restricted pod security standard" || bad "the namespace isn't restricted"

say "CUDA, speech and summaries in the pod"
k -n "$NAMESPACE" cp "$KIND_DIR/gpu/check_in_pod.py" "$pod:/tmp/check_in_pod.py" -c server
k -n "$NAMESPACE" cp "$REPO_DIR/desktop/tests/data/jfk.m4a" "$pod:/tmp/jfk.m4a" -c server
out="$(k -n "$NAMESPACE" exec "$pod" -c server -- python /tmp/check_in_pod.py /tmp/jfk.m4a 2>&1 || true)"
grep -E '^(ok|FAIL|     |\{)' <<<"$out" || true
case "$(tail -1 <<<"$out")" in *'"failed": 0'*) ;; *) failed=1; tail -5 <<<"$out" ;; esac

# An environment of an engine's own, in the pod: its PyTorch sees CUDA, and it has what its model
# needs (the Python code given, which prints after the PyTorch line and asserts what it can't
# print). Only a run to its end counts, with an exit status of 0: a failed import or assertion
# ends it before its last line, where what it printed could still look right. Gives 1 only where
# the server has no such environment.
environment() {  # what, the env variable naming its Python, Python code
  local python out status
  python="$(k -n "$NAMESPACE" get deploy "$RELEASE" -o jsonpath="{.spec.template.spec.containers[0].env[?(@.name==\"$2\")].value}")"
  [ -n "$python" ] || return 1
  out="$(k -n "$NAMESPACE" exec "$pod" -c server -- "$python" -I -c \
    "import torch; print('PyTorch', torch.__version__, 'CUDA', torch.version.cuda, torch.cuda.is_available(), torch.cuda.device_count(), end=' '); $3; print('environment ok')" 2>&1)" \
    && status=0 || status=$?
  case "$status:$out" in
    0:*" True "[1-9]*"environment ok"*) ok "$1 in the pod ($python): ${out/$'\n'environment ok/}" ;;
    *) bad "$1 in the pod ($python), exit status $status: $out" ;;
  esac
}

say "Speaker by speaker (Pandemonium)"
speaker=""
if environment "Pandemonium's environment" AUDIOCOOL_PANDEMONIUM_PYTHON "print()"; then
  speaker=pandemonium
else
  echo "skip the volume has no Pandemonium (up.sh --gpu --pandemonium)"
fi

say "Speaker by speaker, where people talk at once too (the hybrid engine)"
if environment "NeMo's environment (Nemotron 3 Diarization)" AUDIOCOOL_NEMOTRON_PYTHON \
     "import nemo; print('NeMo', nemo.__version__)"; then
  environment "SE-DiCoW's environment" AUDIOCOOL_SE_DICOW_PYTHON \
    "import sys, lhotse, meeteval, transformers; src = [p for p in sys.path if p.endswith('/src') and '/TS-ASR-Whisper-' in p]; assert src, 'TS-ASR-Whisper is not on its path'; print('Transformers', transformers.__version__, 'TS-ASR-Whisper', src[0])" \
    || bad "the hybrid engine has no SE-DiCoW environment"
  environment "Cohere Transcribe 2.0's environment" AUDIOCOOL_COHERE_PYTHON \
    "import transformers; print('Transformers', transformers.__version__)" \
    || bad "the hybrid engine has no Cohere Transcribe 2.0 environment"
  speaker=hybrid  # the model that tells voices apart where both are there
else
  echo "skip the volume has no hybrid engine (up.sh --gpu --hybrid)"
fi

if [ -n "$speaker" ]; then
  if [ -z "$meeting" ]; then
    echo "skip $speaker on a meeting: none given (check-gpu.sh MEETING.wav, a recording of several people that may be used)"
  else
    python3 -I "$KIND_DIR/check.py" --state "$STATE" --app "http://$APP_HOST:$APP_PORT" --issuer "$ISSUER" \
      --meeting "$meeting" ${people:+--speakers "$people"} --speaker-model "$speaker" || failed=1
  fi
fi

say "$( [ $failed = 0 ] && echo "All GPU checks passed" || echo "Some GPU checks FAILED")"
exit $failed
