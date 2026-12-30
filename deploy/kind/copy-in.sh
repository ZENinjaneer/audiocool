#!/usr/bin/env bash
# Moves one person's single-user library into their space on the kind cluster, the way
# docs/deploy/operations.md ("Move one person's library in") says to do it on any cluster, with the
# chart's copy-in Job:
#
#   deploy/kind/copy-in.sh --subject SUB --username NAME --from-home DIR --from-library DIR
#
# SUB is the person's subject at the test realm (realm.json gives each person a fixed id) and NAME
# their username there (a space somebody else has signed in to is refused); the folders are the
# single-user app's settings folder and library. The server runs while the
# library is packed, copied into the Job's pod and checked there; it is stopped only for the copy
# into the space, and started again once the Job has ended, whatever happens. Last, the Job is
# taken out of the release.
#
# When it fails (the Job refuses the space, the library doesn't match its SHA-256, a wait runs
# out, or it is interrupted), it leaves nothing behind for the next try to trip over: the Job is
# taken out of the release, and the packed library (every meeting of it) is deleted from the state
# folder. The one exception is a Job told to copy that hasn't ended (the wait for it, 30 minutes or
# AUDIOCOOL_COPY_IN_WAIT_S seconds, ran out, or the script was stopped): it is left to finish, the
# server stays stopped, as the copy into the space is made only with the server stopped, and the
# script says how to start it once the Job has ended. A Job an earlier try left in the release is
# taken out before a new one is made, unless it is still running.
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

subject="" username="" from_home="" from_library=""
while [ $# -gt 0 ]; do
  case "$1" in
    --subject) subject="$2"; shift 2 ;;
    --username) username="$2"; shift 2 ;;
    --from-home) from_home="$2"; shift 2 ;;
    --from-library) from_library="$2"; shift 2 ;;
    *) echo "unknown argument $1" >&2; exit 2 ;;
  esac
done
[ -n "$subject" ] && [ -n "$username" ] && [ -n "$from_home" ] && [ -n "$from_library" ] || { echo "--subject, --username, --from-home and --from-library are needed" >&2; exit 2; }
require_cluster

# The release's copy-in Job, its pod, and how to take it out of the release.
COPY_IN="app.kubernetes.io/component=copy-in,app.kubernetes.io/instance=$RELEASE"
# Taken out, the release keeps nothing of whose library it was (the subject and the username are
# emptied), and it is gone once its Job and its pod are (a pod Helm's delete leaves for a moment
# would otherwise be counted as the next try's).
take_out() {
  h upgrade "$RELEASE" "$CHART_DIR" -n "$NAMESPACE" --reuse-values --set copyIn.enabled=false \
    --set-string copyIn.subject= --set-string copyIn.username= >/dev/null &&
    k -n "$NAMESPACE" wait --for=delete job,pod -l "$COPY_IN" --timeout=120s >/dev/null
}
# The Job's state: "running", "ended" (it completed or failed, or is about to), or "gone".
job_state() {
  local conditions
  conditions="$(k -n "$NAMESPACE" get "$1" --ignore-not-found -o jsonpath='{.metadata.name} {range .status.conditions[?(@.status=="True")]}{.type} {end}')"
  case "$conditions" in
    "") echo gone ;;
    *" Complete "*|*" Failed "*|*" FailureTarget "*|*" SuccessCriteriaMet "*) echo ended ;;
    *) echo running ;;
  esac
}

# What an earlier try left: a Job that was refused or failed, or values that still ask for one.
# The same values again would give a Job of the same name, which Helm leaves as it is (ended), so
# that is taken out of the release first. A Job that is still running is somebody's copy, and is
# left alone.
left_jobs="$(k -n "$NAMESPACE" get job -l "$COPY_IN" -o name)"
for left in $left_jobs; do
  if [ "$(job_state "$left")" = running ]; then
    echo "The copy-in Job ${left#job.batch/} is still running: see its log (kubectl -n $NAMESPACE logs $left)." >&2
    echo "If it is somebody's copy, wait for it to end. If it is a try that was given up (it is still waiting for the library or the word), take it out:" >&2
    echo "  helm upgrade $RELEASE $CHART_DIR -n $NAMESPACE --reuse-values --set copyIn.enabled=false" >&2
    exit 1
  fi
done
asked="$(h get values "$RELEASE" -n "$NAMESPACE" -o json | python3 -I -c 'import json, sys; print(bool(((json.load(sys.stdin) or {}).get("copyIn") or {}).get("enabled")))')"
if [ -n "$left_jobs" ] || [ "$asked" = True ]; then
  say "Taking out the copy-in Job an earlier try left ($(echo ${left_jobs:-none} | sed 's|job.batch/||g'))"
  take_out
fi

work="$STATE/copy-in"
# How long the copy into the space is waited for, in seconds.
copy_wait_s="${AUDIOCOOL_COPY_IN_WAIT_S:-1800}"
job="" told=0 stopped=0 replicas=""
start_again() { k -n "$NAMESPACE" scale deploy "$RELEASE" --replicas="${replicas:-1}" >/dev/null; }
# Whatever happens: the packed library is deleted, and the server started again if it was stopped,
# unless the Job, told to copy, hasn't ended: the copy into the space is made with the server
# stopped (it reads the space's settings and voices and writes them over at its end). After a
# failure the Job is taken out of the release too, unless it is still copying (then taking it out
# would stop a copy half-way).
finish() {
  local status=$?
  set +e
  rm -rf "$work"
  local copying=0
  if [ $told = 1 ] && [ -n "$job" ] && [ "$(job_state "$job")" = running ]; then copying=1; fi
  [ $stopped = 0 ] || [ $copying = 1 ] || start_again
  [ $status != 0 ] || return 0
  if [ $copying = 1 ]; then
    echo "The copy-in Job ${job#job.batch/} is still copying, and is left in the release, with the server stopped. Once the Job has ended, see its log, start the server again and take the Job out:" >&2
    echo "  kubectl -n $NAMESPACE logs -f $job -c copy-in" >&2
    echo "  kubectl -n $NAMESPACE scale deploy $RELEASE --replicas=${replicas:-1}" >&2
    echo "  helm upgrade $RELEASE $CHART_DIR -n $NAMESPACE --reuse-values --set copyIn.enabled=false" >&2
  elif take_out; then
    echo "The copy-in Job is out of the release again, and the packed library deleted: put right what it says above, and try again." >&2
  else
    echo "The copy-in Job couldn't be taken out of the release: helm upgrade $RELEASE $CHART_DIR -n $NAMESPACE --reuse-values --set copyIn.enabled=false" >&2
  fi
  exit $status
}
trap finish EXIT
# Stopped by a signal, it puts things right as on any other failure.
trap 'exit 130' INT
trap 'exit 143' TERM

rm -rf "$work"
mkdir -p "$work"
say "Packing $from_library and $from_home (the pairing code and agent token are left out)"
python3 -I "$CHART_DIR/files/copy-in.py" pack --from-home "$from_home" --from-library "$from_library" --out "$work/copy-in.tar"

say "The copy-in Job, for $subject ($username)"
h upgrade "$RELEASE" "$CHART_DIR" -n "$NAMESPACE" --reuse-values --set copyIn.enabled=true --set-string copyIn.subject="$subject" \
  --set-string copyIn.username="$username" >/dev/null
# The release has one copy-in Job (its name is a hash of its pod: copy-in-job.yaml).
job="$(k -n "$NAMESPACE" get job -l "$COPY_IN" -o name)"
[ "$(wc -w <<<"$job")" = 1 ] || { echo "Expected one copy-in Job in the release, found: ${job:-none}" >&2; exit 1; }
# Its pod, by the Job's uid (not its name, which an earlier Job of the same values had too), once
# it runs. A Job that ends first (it couldn't start, or was refused at once) is said so at once.
of_job="batch.kubernetes.io/controller-uid=$(k -n "$NAMESPACE" get "$job" -o jsonpath='{.metadata.uid}')"
pod=""
for _ in $(seq 150); do
  pod="$(k -n "$NAMESPACE" get pod -l "$of_job" -o jsonpath='{range .items[?(@.status.phase=="Running")]}{.metadata.name}{end}')"
  [ -z "$pod" ] || break
  [ "$(job_state "$job")" = running ] || {
    k -n "$NAMESPACE" logs "$job" -c copy-in >&2 || true; echo "The copy-in Job ended before its pod ran." >&2; exit 1; }
  sleep 2
done
[ -n "$pod" ] || { echo "The copy-in Job's pod didn't start in five minutes: kubectl -n $NAMESPACE describe $job" >&2; exit 1; }

say "Into the Job's pod $pod (the tar, then its .sha256), while the server runs"
k -n "$NAMESPACE" cp "$work/copy-in.tar" "$pod:/incoming/copy-in.tar" -c copy-in
k -n "$NAMESPACE" cp "$work/copy-in.tar.sha256" "$pod:/incoming/copy-in.tar.sha256" -c copy-in
for _ in $(seq 150); do
  log="$(k -n "$NAMESPACE" logs "$pod" -c copy-in 2>&1 || true)"
  case "$log" in *"checked and unpacked"*) break ;; *"doesn't match"*|*"Can't copy it in"*) echo "$log" >&2; exit 1 ;; esac
  [ "$(job_state "$job")" = running ] || { echo "$log" >&2; echo "The copy-in Job ended before it had checked the library." >&2; exit 1; }
  sleep 2
done
case "$log" in *"checked and unpacked"*) echo "$log" | tail -2 ;; *) echo "The Job didn't check the library in time: $log" >&2; exit 1 ;; esac

say "The server, stopped for the copy into the space"
replicas="$(k -n "$NAMESPACE" get deploy "$RELEASE" -o jsonpath='{.spec.replicas}')"
stopped=1
k -n "$NAMESPACE" scale deploy "$RELEASE" --replicas=0 >/dev/null
# A server pod that failed is never deleted by the scale: after the node restarts, the pod that ran
# before is left Failed (UnexpectedAdmissionError, when the kubelet came back before the GPUs were
# offered again) beside the one that took its place. It runs nothing, and would be waited for here
# until the wait ran out.
k -n "$NAMESPACE" delete pod -l app.kubernetes.io/component=server --field-selector=status.phase=Failed --ignore-not-found >/dev/null
k -n "$NAMESPACE" wait --for=delete pod -l app.kubernetes.io/component=server --timeout=300s
told=1
k -n "$NAMESPACE" exec "$pod" -c copy-in -- touch /incoming/go
# Until it has ended, completed or failed (a wait for Complete alone would wait out its time on
# a Job that failed, with the server stopped).
deadline=$((SECONDS + copy_wait_s))
while [ "$(job_state "$job")" = running ] && [ $SECONDS -lt $deadline ]; do sleep 2; done
[ "$(k -n "$NAMESPACE" get "$job" -o jsonpath='{.status.conditions[?(@.type=="Complete")].status}')" = True ] || {
  k -n "$NAMESPACE" logs "$pod" -c copy-in >&2; echo "The copy-in Job didn't complete." >&2; exit 1; }
k -n "$NAMESPACE" logs "$pod" -c copy-in | tail -12

say "The server, started again"
start_again
stopped=0
k -n "$NAMESPACE" rollout status deploy/"$RELEASE" --timeout=600s
take_out
echo "Copied in; the Job is out of the release again."
