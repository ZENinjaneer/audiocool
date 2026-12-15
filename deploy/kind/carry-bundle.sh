#!/usr/bin/env bash
# Carries bundles of models into the kind cluster as into one without the internet: the chart is
# upgraded, if it must be, to take bundles and to wait for what they hold besides what its values
# name already (its models Job then has no way out but DNS); each bundle is copied into the Job's
# pod, its .sha256 after it, and the Job checks and unpacks it, and then waits for the next until
# the volume holds everything the values name. A bundle is made on a machine that has the
# internet (or a Hugging Face cache) beforehand, e.g.:
#
#   python -m audiocool_desktop.model_volume bundle --out parakeet.tar \
#       --speech nvidia/parakeet-tdt-0.6b-v3@541d1f99c6b0c3cd0b11a95167540bb8edefd82b
#
#   deploy/kind/carry-bundle.sh parakeet.tar [ANOTHER.tar ...]
#   deploy/kind/carry-bundle.sh --package     (AUDIOCOOL_KIND_PACKAGE) the package's bundles that
#                                             hold what the release's values name (up.sh runs it)
#
# What each bundle holds is read from its own manifest (its first member). A bundle may be in
# pieces, as a package has the large ones (B.000, B.001, ...: name B), which are copied in as one.
# REPO@REVISION arguments, as this script once took, name speech models besides.
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
[ $# -gt 0 ] || { echo "the bundles to carry in (or --package)" >&2; exit 2; }
require_cluster
bundles=() extra=()
values="$STATE/release-values.json"
trap 'rm -f "$values"' EXIT
(umask 077; h get values "$RELEASE" --namespace "$NAMESPACE" --all -o json > "$values")
if [ "$1" = --package ]; then
  [ -n "$PACKAGE" ] || { echo "--package needs AUDIOCOOL_KIND_PACKAGE, the package's folder" >&2; exit 2; }
  listed="$(python3 -I "$KIND_DIR/bundles.py" package "$values" "$PACKAGE")" || exit 1
  [ -z "$listed" ] || mapfile -t bundles <<<"$listed"
else
  for arg in "$@"; do
    case "$arg" in
      */*@*|*@*) if [ -e "$arg" ] || [ -e "$arg.000" ]; then bundles+=("$arg"); else extra+=("$arg"); fi ;;
      *) bundles+=("$arg") ;;
    esac
  done
fi
for bundle in "${bundles[@]}"; do
  python3 -I "$KIND_DIR/bundles.py" pieces "$bundle" >/dev/null || exit 1
  [ -f "$bundle.sha256" ] || { echo "$bundle.sha256 is needed" >&2; exit 1; }
done

sets=()
listed="$(python3 -I "$KIND_DIR/bundles.py" sets "$values" "${bundles[@]}" "${extra[@]}")" || exit 1
rm -f "$values"
[ -z "$listed" ] || mapfile -t sets <<<"$listed"
if [ ${#sets[@]} -gt 0 ]; then
  say "The chart, waiting for bundles"
  args=()
  for s in "${sets[@]}"; do args+=(--set "$s"); done
  h upgrade "$RELEASE" "$CHART_DIR" --namespace "$NAMESPACE" --reuse-values "${args[@]}" >/dev/null
fi
job="$(k -n "$NAMESPACE" get job -l app.kubernetes.io/component=models --sort-by=.metadata.creationTimestamp -o jsonpath='{.items[-1:].metadata.name}')"

# Whether the Job is done ("complete"), has failed ("failed"), or neither (nothing).
job_state() {
  local conditions
  conditions="$(k -n "$NAMESPACE" get job "$job" -o jsonpath='{range .status.conditions[?(@.status=="True")]}{.type}{" "}{end}')"
  case " $conditions " in *" Complete "*) echo complete ;; *" Failed "*) echo failed ;; esac
}
# The Job's pod that is running (waiting for a bundle), once there is one; nothing once the Job is done.
running_pod() {
  local t0=$SECONDS pod
  while [ $((SECONDS - t0)) -lt 600 ]; do
    [ -z "$(job_state)" ] || return 0
    pod="$(k -n "$NAMESPACE" get pod -l job-name="$job" --field-selector=status.phase=Running -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)"
    if [ -n "$pod" ] && [ "$(k -n "$NAMESPACE" get pod "$pod" -o jsonpath='{.status.containerStatuses[0].ready}')" = true ]; then
      printf '%s\n' "$pod"
      return 0
    fi
    sleep 2
  done
  echo "The models Job $job has no pod running after 10 minutes: kubectl -n $NAMESPACE describe job/$job" >&2
  return 1
}

say "Models Job $job"
for bundle in "${bundles[@]}"; do
  pod="$(running_pod)" || exit 1
  if [ -z "$pod" ]; then
    [ "$(job_state)" = complete ] && { echo "The volume holds everything the values name: $bundle and the rest aren't needed."; break; }
    echo "The models Job $job failed: kubectl -n $NAMESPACE logs job/$job" >&2; exit 1
  fi
  mapfile -t held < <(python3 -I "$KIND_DIR/bundles.py" holds "$bundle")
  mapfile -t files < <(python3 -I "$KIND_DIR/bundles.py" pieces "$bundle")
  say "Copying $bundle ($(du -chL "${files[@]}" | tail -1 | cut -f1): ${held[0]:+${held[0]} }${held[1]:-}) into $pod, the .sha256 last"
  # As one stream, the pieces one after another, into the file the Job waits for.
  cat "${files[@]}" | k -n "$NAMESPACE" exec -i "$pod" -c fill -- sh -c \
    'mkdir -p /models/.incoming && cat > /models/.incoming/audiocool-models.tar'
  k -n "$NAMESPACE" exec -i "$pod" -c fill -- sh -c 'cat > /models/.incoming/audiocool-models.tar.sha256' < "$bundle.sha256"
  # The Job takes it (and removes .incoming) once it is checked and unpacked, or ends. Only then
  # does the next go in: until it is gone, it may still be being read.
  while [ -z "$(job_state)" ]; do
    k -n "$NAMESPACE" exec "$pod" -c fill -- sh -c 'test ! -e /models/.incoming/audiocool-models.tar.sha256' 2>/dev/null && break
    # A pod that ended well took it, and the volume then holds all the values name: the Job is
    # marked complete only a moment after its pod has ended.
    case "$(k -n "$NAMESPACE" get pod "$pod" -o jsonpath='{.status.phase}' 2>/dev/null || true)" in
      Running) ;;
      Succeeded) break ;;
      *)
        k -n "$NAMESPACE" logs "$pod" -c fill --tail=5 >&2 || true
        echo "The models Job's pod $pod ended without taking $bundle: kubectl -n $NAMESPACE logs job/$job" >&2
        exit 1 ;;
    esac
    sleep 5
  done
  [ "$(job_state)" != failed ] || { k -n "$NAMESPACE" logs "job/$job" --tail=5 >&2; echo "The models Job $job failed on $bundle" >&2; exit 1; }
done
k -n "$NAMESPACE" wait --for=condition=complete "job/$job" --timeout=600s
k -n "$NAMESPACE" logs "job/$job" | tail -3
k -n "$NAMESPACE" rollout status deployment/"$RELEASE" --timeout=600s
