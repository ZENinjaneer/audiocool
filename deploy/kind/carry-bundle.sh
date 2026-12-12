#!/usr/bin/env bash
# Carries a bundle of models into the kind cluster as into one without the internet: the chart
# is upgraded to wait for a bundle (its models Job then has no way out but DNS), the bundle and
# its .sha256 are copied into the Job's pod, and the Job checks and unpacks it. The bundle is made
# on a machine that has the internet (or a Hugging Face cache) beforehand, e.g.:
#
#   python -m audiocool_desktop.model_volume bundle --out parakeet.tar \
#       --speech nvidia/parakeet-tdt-0.6b-v3@541d1f99c6b0c3cd0b11a95167540bb8edefd82b
#
#   deploy/kind/carry-bundle.sh parakeet.tar REPO@REVISION [REPO@REVISION ...]
#
# The REPO@REVISION are the speech models the bundle holds, which become the chart's models.speech.
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
bundle="${1:?the bundle, and the speech models it holds}"
shift
[ -f "$bundle" ] && [ -f "$bundle.sha256" ] || { echo "$bundle and $bundle.sha256 are needed" >&2; exit 1; }
require_cluster

sets=(--set models.fill.source=bundle)
i=0
for spec in "$@"; do
  sets+=(--set "models.speech[$i].repo=${spec%@*}" --set "models.speech[$i].revision=${spec#*@}")
  i=$((i + 1))
done

say "The chart, waiting for a bundle"
h upgrade "$RELEASE" "$CHART_DIR" --namespace "$NAMESPACE" --reuse-values "${sets[@]}" >/dev/null
job="$(k -n "$NAMESPACE" get job -l app.kubernetes.io/component=models --sort-by=.metadata.creationTimestamp -o jsonpath='{.items[-1:].metadata.name}')"
k -n "$NAMESPACE" wait --for=condition=Ready pod -l job-name="$job" --timeout=300s >/dev/null
pod="$(k -n "$NAMESPACE" get pod -l job-name="$job" -o jsonpath='{.items[0].metadata.name}')"

say "Copying $(du -h "$bundle" | cut -f1) into $pod (the .sha256 last)"
k -n "$NAMESPACE" cp "$bundle" "$pod:/models/.incoming/audiocool-models.tar" -c fill
k -n "$NAMESPACE" cp "$bundle.sha256" "$pod:/models/.incoming/audiocool-models.tar.sha256" -c fill
k -n "$NAMESPACE" wait --for=condition=complete "job/$job" --timeout=1800s
k -n "$NAMESPACE" logs "job/$job" | tail -3
k -n "$NAMESPACE" rollout status deployment/"$RELEASE" --timeout=600s
