#!/usr/bin/env bash
# Gives the realm of an instance people keep (AUDIOCOOL_KIND_KEEP), made when the realm had
# another name (demo, before), the realm's name now ($REALM, env.sh), and moves every person's
# space to the issuer of that name. Each space is keyed by the issuer and the person's subject;
# the subjects stay as they are, and so each person finds all of theirs (meetings, what is shared
# with them and by them, their voice library, settings, pairing code and agent token) where they
# sign in next. Everybody signs in once more.
#
#   deploy/kind/rename-realm.sh --check [up.sh's arguments]   what it would do, by keys and counts
#                                                   only, with everything running, and whether
#                                                   up.sh would take those arguments; it changes
#                                                   nothing
#   deploy/kind/rename-realm.sh [up.sh's arguments]   does it, and ends with up.sh and those
#                                                   arguments (--gpu ..., as the instance is run)
#
# In order: up.sh --check with those arguments says whether up.sh would refuse them (docker's GPUs,
# the sign-up domains, the kept folder and the rest it checks before it makes anything), as the
# last step is up.sh, and refused then it would leave the instance stopped. The server's image
# (AUDIOCOOL_IMAGE, the one up.sh is to run, which has the move: python -m
# audiocool_desktop.spaces reissue) is loaded into the node, and the move is made as a
# dry run in a pod of that image with the kept library and settings, while everything runs. Then
# the proxy and the server are stopped, Keycloak's realm is renamed (login.py rename: everything in
# it is kept, the logins' ids, passwords and groups among it), the realm's file that Keycloak
# imports as it starts (the Secret keycloak-realm) gets the new name at once, the move is made in
# a pod of the image with those volumes, and the kept folder's issuer file is written anew. The
# proxy stays stopped until its cookie refresh (its --cookie-refresh, 4 minutes as the chart has
# it) has passed since it stopped: a browser's cookie from before is then renewed at its first
# use, which the renamed realm refuses, and the person is sent to sign in, rather than passed on
# with a token of the old issuer, which the server answers "sign in again" until the cookie ages.
# Last, up.sh brings Keycloak, the proxy and the server back under the new issuer.
#
# What it changes, of which to make a safety copy first: in the kept folder, settings/ (each
# space's folder renamed to its new key and its space.json rewritten, the job queue's owners in
# jobs.db, and while the move runs its record, spaces/.reissue.json), library/spaces/ (each space's
# folder renamed, each meeting's audiocool-desktop.json rewritten; nothing else of a meeting is
# touched), keycloak/ (Keycloak's database: the realm's name) and the file issuer; in the state
# folder, realm.json and, until it ends, rename-realm.stopped. Nothing is deleted, and models/ is
# left as it is.
#
# Stopped at any point, it is run again with the same arguments and goes on from where it was:
# until the realm is renamed, a failure starts the proxy and the server again as they were; after
# that, they stay stopped (under neither issuer would anybody find their space) until a run gets
# to the end. A rename sent to Keycloak whose end wasn't heard of (its answer lost or late, the
# look at the realm after it failed, or the run stopped meanwhile) is asked of Keycloak before
# anything is started again: renamed, or not to be told, they stay stopped. The move keeps a
# record of its own, which keeps the server from opening the spaces until it has ended.
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

# All of it is read before any of it runs (a group, ended by exit): it runs for minutes, and bash
# reads a script as it goes, so a checkout changed meanwhile would otherwise be read from the middle.
{
check=0 up_args=()
for arg in "$@"; do
  case "$arg" in
    --check) check=1 ;;
    *) up_args+=("$arg") ;;
  esac
done
# The image as up.sh chooses it from the same arguments: the cuda one with --gpu, unless named.
for arg in "${up_args[@]}"; do
  if [ "$arg" = --gpu ] && [ -z "${AUDIOCOOL_IMAGE:-}" ]; then IMAGE="${PACKAGE_CUDA_IMAGE:-audiocool-desktop:1.1.0-cuda}"; fi
done
require_cluster
resolve_keep || exit 1
if [ -z "$KEEP" ]; then
  echo "The cluster $CLUSTER isn't an instance people keep: its Keycloak imports realm.json each time it starts, and up.sh brings it up under the realm $REALM (what was kept under the old realm's issuer stays behind; down.sh and up.sh make the cluster afresh)." >&2
  exit 1
fi

proxy="$RELEASE-oauth2-proxy"
stopped_file="$STATE/rename-realm.stopped"
login() { python3 -I "$KIND_DIR/login.py" --state "$STATE" --keycloak "http://$KEYCLOAK_HOST:$KEYCLOAK_PORT" --realm "$REALM" "$@"; }

# The issuers: the kept folder's, and the one up.sh gives the instance now. Only the realm's name
# differs; another Keycloak host or port is no rename of the realm.
old="$(cat "$KEEP/issuer" 2>/dev/null || true)"
[ -n "$old" ] || { echo "$KEEP has no issuer file: no cluster has been made from it yet (up.sh makes it under $ISSUER)." >&2; exit 1; }
issuer_form='^https?://[A-Za-z0-9.-]+(:[0-9]+)?/realms/[A-Za-z0-9][A-Za-z0-9._-]*$'
[[ "$old" =~ $issuer_form ]] || { echo "$KEEP/issuer doesn't hold an issuer of a Keycloak realm: $old" >&2; exit 1; }
if [ "${old%/realms/*}" != "${ISSUER%/realms/*}" ]; then
  echo "$KEEP was made under $old, which isn't a realm of $ISSUER's Keycloak (${ISSUER%/realms/*}): use the Keycloak port it was made with." >&2
  exit 1
fi
old_realm="${old##*/realms/}"

# How long the proxy renews its cookies after (its --cookie-refresh, as a Go duration), in seconds:
# 0 where it renews none.
cookie_refresh_s() {
  k -n "$NAMESPACE" get deploy "$proxy" -o jsonpath='{.spec.template.spec.containers[0].args}' | python3 -I -c '
import json, math, re, sys
text = sys.stdin.read().strip()
args = json.loads(text) if text else []
given = [a.split("=", 1)[1] for a in args if a.startswith("--cookie-refresh=")]
unit = {"h": 3600, "m": 60, "s": 1, "ms": 1e-3, "us": 1e-6, "µs": 1e-6, "ns": 1e-9}
parts = re.findall(r"([0-9.]+)(h|ms|m|s|us|µs|ns)", given[-1]) if given else []
print(math.ceil(sum(float(n) * unit[u] for n, u in parts)))'
}

# The move's pod, on stdout: $1 its name, the rest the move's arguments. The server's image and
# its kept volumes, run as the server's pods are (the restricted pod security standard), with no
# token of the cluster's; the move reaches nothing over the network.
move_pod_manifest() {
  local name="$1"
  shift
  cat <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: $name
  namespace: $NAMESPACE
  labels: {app.kubernetes.io/name: audiocool, app.kubernetes.io/instance: $RELEASE, app.kubernetes.io/component: reissue}
spec:
  restartPolicy: Never
  automountServiceAccountToken: false
  enableServiceLinks: false
  securityContext:
    runAsNonRoot: true
    runAsUser: 10001
    runAsGroup: 10001
    seccompProfile: {type: RuntimeDefault}
  containers:
    - name: reissue
      image: $IMAGE
      imagePullPolicy: Never
      command: [python, -m, audiocool_desktop.spaces, reissue]
      args:
$(for arg in "$@"; do printf '        - "%s"\n' "$arg"; done)
      securityContext:
        allowPrivilegeEscalation: false
        readOnlyRootFilesystem: true
        capabilities: {drop: [ALL]}
      volumeMounts:
        - {name: settings, mountPath: /settings}
        - {name: library, mountPath: /library}
  volumes:
    - name: settings
      persistentVolumeClaim: {claimName: $RELEASE-kept-settings}
    - name: library
      persistentVolumeClaim: {claimName: $RELEASE-kept-library}
EOF
}

# Runs the move in its pod ($1 the pod's name, the rest the move's arguments), says what it said
# (keys and counts only), and fails as it failed. A pod an earlier try left is deleted first.
move() {
  local name="$1" phase="" waiting=""
  shift
  k -n "$NAMESPACE" delete pod "$name" --ignore-not-found --wait=true >/dev/null
  move_pod_manifest "$name" --from "$old" --to "$ISSUER" --home /settings --library /library "$@" | k apply -f - >/dev/null
  for _ in $(seq 300); do
    phase="$(k -n "$NAMESPACE" get pod "$name" -o jsonpath='{.status.phase}')"
    waiting="$(k -n "$NAMESPACE" get pod "$name" -o jsonpath='{.status.containerStatuses[0].state.waiting.reason}')"
    case "$phase/$waiting" in
      Succeeded/*|Failed/*) break ;;
      */ErrImageNeverPull|*/ErrImagePull|*/ImagePullBackOff|*/CreateContainerError|*/CreateContainerConfigError)
        echo "The move's pod $name can't start ($waiting): is $IMAGE in the node?" >&2; phase=Failed; break ;;
    esac
    sleep 2
  done
  k -n "$NAMESPACE" logs "$name" -c reissue 2>/dev/null || true
  k -n "$NAMESPACE" delete pod "$name" --ignore-not-found --wait=true >/dev/null || true
  case "$phase" in
    Succeeded) return 0 ;;
    Failed) echo "The move's pod $name failed: it says why above." >&2 ;;
    *) echo "The move's pod $name didn't end in ten minutes." >&2 ;;
  esac
  return 1
}

# Waits until the proxy has been stopped for its cookie refresh, and a little more ($1: when it
# stopped, in seconds since 1970).
wait_out_cookies() {
  local refresh left
  refresh="$(cookie_refresh_s)"
  if [ "$refresh" = 0 ]; then
    echo "(The proxy renews no cookie (--cookie-refresh=0): a browser holding a cookie from before is answered \"sign in again\" by the server until the cookie expires or the person signs out.)" >&2
    return 0
  fi
  left=$(($1 + refresh + 15 - $(date +%s)))
  if [ "$left" -gt 0 ]; then
    say "The proxy stays stopped ${left} s more: its cookie refresh (${refresh} s) is to have passed since it stopped"
    sleep "$left"
  fi
}

# A run that got past the move (the issuer file is written) and was stopped before up.sh had
# brought the instance back: the wait for the cookies and up.sh are what is left.
if [ "$old" = "$ISSUER" ]; then
  if [ ! -f "$stopped_file" ]; then
    echo "$KEEP is under $ISSUER already: there is nothing to rename."
    exit 0
  fi
  say "What up.sh would refuse, checked (up.sh --check${up_args[*]:+ ${up_args[*]}})"
  "$KIND_DIR/up.sh" --check "${up_args[@]}"
  if [ $check = 1 ]; then
    echo "The realm is renamed and every space moved; what is left is up.sh, which rename-realm.sh with up.sh's arguments runs."
    exit 0
  fi
  wait_out_cookies "$(cat "$stopped_file")"
  say "up.sh, under $ISSUER"
  "$KIND_DIR/up.sh" "${up_args[@]}"
  rm -f "$stopped_file"
  echo "Renamed: the realm is $REALM, and every space is under $ISSUER."
  exit 0
fi

say "Renaming the realm $old_realm of $CLUSTER to $REALM: $old -> $ISSUER"
renamed=0
status=0
login rename --from "$old_realm" --check || status=$?
case $status in
  0) ;;
  3) renamed=1 ;;   # (by an earlier run that stopped after it)
  *) exit 1 ;;
esac

[ -z "$PACKAGE" ] || package_docker_load "$IMAGE" || exit 1
docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "Build $IMAGE first (see the top of up.sh): it is the image the move runs in, and up.sh's." >&2; exit 1; }
# What up.sh, the last step, would refuse these arguments on, asked of it before anything is
# stopped: refused after the rename, it would leave the instance stopped until it was put right.
# The kept folder is under the realm's old issuer until the move, which the check is told.
say "What up.sh would refuse, checked (up.sh --check${up_args[*]:+ ${up_args[*]}})"
AUDIOCOOL_KIND_RENAMING_FROM="$old" "$KIND_DIR/up.sh" --check "${up_args[@]}"
say "Image $IMAGE into the node"
"$KIND" load docker-image "$IMAGE" --name "$CLUSTER"

say "The move as a dry run, with everything running (nothing is changed)"
move audiocool-reissue-dry-run --dry-run
if [ $check = 1 ]; then
  refresh="$(cookie_refresh_s)"
  echo "Without --check, the proxy and the server are stopped for it, and the proxy stays stopped for ${refresh} s at least (its cookie refresh), until up.sh (with the arguments rename-realm.sh is given) brings them back."
  exit 0
fi

# Whatever happens: until the realm is renamed, the proxy and the server are started again as
# they were. After that, they stay stopped, and the next run goes on from there. A rename that
# was sent and not heard of to the end (renaming: its answer lost or later than login.py waits,
# the look at the realm after it failed, or the run stopped meanwhile) may have been made all the
# same: Keycloak is asked first, and they are started again only if it still has the realm under
# its old name, as under the new one nobody would be let in.
server_replicas="" proxy_replicas="" stopped=0 renaming=0 done=0
finish() {
  local status=$? said=0
  set +e
  [ $status != 0 ] || return 0
  if [ $renaming = 1 ] && [ "$renamed" = 0 ]; then
    login rename --from "$old_realm" --check >/dev/null || said=$?
    case $said in
      0) ;;
      3) renamed=1 ;;
      *) renamed=unknown ;;
    esac
  fi
  if [ $done = 1 ]; then
    echo "The realm is renamed and every space moved, but up.sh didn't bring the instance back: run rename-realm.sh again with the same arguments (it waits out what is left of the cookie refresh and runs up.sh)." >&2
  elif [ "$renamed" = 1 ]; then
    echo "The realm is renamed, and the proxy and the server stay stopped: put right what it says above, and run rename-realm.sh again with the same arguments, which goes on from where it was." >&2
  elif [ "$renamed" = unknown ]; then
    echo "Keycloak couldn't be asked whether the realm $old_realm was renamed (above), so the proxy and the server stay stopped: once Keycloak answers, run rename-realm.sh again with the same arguments, which asks it first and goes on from where it was." >&2
  elif [ $stopped = 1 ]; then
    k -n "$NAMESPACE" scale deploy "$RELEASE" --replicas="${server_replicas:-1}" >/dev/null
    k -n "$NAMESPACE" scale deploy "$proxy" --replicas="${proxy_replicas:-1}" >/dev/null
    echo "Nothing was renamed or moved: the server and the proxy are started again as they were." >&2
  fi
  exit $status
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

say "The proxy and the server, stopped"
proxy_replicas="$(k -n "$NAMESPACE" get deploy "$proxy" -o jsonpath='{.spec.replicas}')"
server_replicas="$(k -n "$NAMESPACE" get deploy "$RELEASE" -o jsonpath='{.spec.replicas}')"
[ "${proxy_replicas:-0}" != 0 ] || proxy_replicas=1
[ "${server_replicas:-0}" != 0 ] || server_replicas=1
stopped=1
# The proxy first: nobody signs in or is let through from then on.
k -n "$NAMESPACE" scale deploy "$proxy" --replicas=0 >/dev/null
k -n "$NAMESPACE" scale deploy "$RELEASE" --replicas=0 >/dev/null
# (A server pod left Failed is never deleted by the scale: copy-in.sh says why.)
k -n "$NAMESPACE" delete pod -l app.kubernetes.io/component=server --field-selector=status.phase=Failed --ignore-not-found >/dev/null
for component in oauth2-proxy server; do
  k -n "$NAMESPACE" wait --for=delete pod -l "app.kubernetes.io/component=$component" --timeout=300s >/dev/null \
    || [ -z "$(k -n "$NAMESPACE" get pod -l "app.kubernetes.io/component=$component" -o name)" ] \
    || { echo "The $component's pod didn't stop in five minutes: kubectl -n $NAMESPACE get pods" >&2; exit 1; }
done
date +%s > "$stopped_file"

if [ $renamed = 0 ]; then
  say "Keycloak's realm $old_realm, renamed $REALM"
  renaming=1
  login rename --from "$old_realm"
  renamed=1
fi
# Keycloak imports the realm's file only as it starts, and only into a database without that
# realm: under the old name, the next start would import the old realm afresh beside the renamed
# one, which Keycloak refuses (their ids are the same), and stop. So the file has the new name
# from now on. up.sh puts it there again, as it does on every run.
(umask 077; python3 -I "$KIND_DIR/fill-realm.py" "$STATE" "$APP_PORT" ${LOGINS:+"$LOGINS"} < "$KIND_DIR/realm.json" > "$STATE/realm.json")
k -n keycloak create secret generic keycloak-realm --from-file="$REALM-realm.json"="$STATE/realm.json" --dry-run=client -o yaml | k apply -f - >/dev/null

say "Every space of $old moved to $ISSUER (keys and counts only)"
move audiocool-reissue
printf '%s\n' "$ISSUER" > "$KEEP/issuer"
done=1

wait_out_cookies "$(cat "$stopped_file")"
say "up.sh, under $ISSUER"
"$KIND_DIR/up.sh" "${up_args[@]}"
rm -f "$stopped_file"
status=0
login rename --from "$old_realm" --check >/dev/null || status=$?
[ $status = 3 ] || { echo "Keycloak doesn't have the realm as renamed: deploy/kind/login.sh rename --from $old_realm --check says why." >&2; exit 1; }
echo "Renamed: the realm is $REALM, and every space is under $ISSUER. Everybody signs in once more; their pairing codes and agent tokens are as they were."
exit 0
}
