#!/usr/bin/env bash
# Checks the kind cluster made by up.sh: sign-in from outside and people kept apart through the
# whole stack (check.py), the pods and the restricted standard, the models volume, the server's
# health, its network closed to the outside, the NetworkPolicy, and the server's models loading
# with no network. On a cluster whose server asks for GPUs (up.sh --gpu), check-gpu.sh as well.
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
require_cluster
resolve_keep || exit 1   # (a kept instance has no logins file)
failed=0
ok() { echo "ok   $*"; }
bad() { echo "FAIL $*"; failed=1; }
in_server() { k -n "$NAMESPACE" exec deploy/"$RELEASE" -c server -- "$@"; }

say "Sign-in, from outside (http://$APP_HOST:$APP_PORT)"
# Pairing with a phone as the chart was told (app.pairing: up.sh --no-pairing, or a values file),
# from the server's settings: check.py checks the phone's API as the server should have it.
pairing="$(k -n "$NAMESPACE" get deploy "$RELEASE" -o jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="AUDIOCOOL_PAIRING")].value}')"
python3 -I "$KIND_DIR/check.py" --state "$STATE" --app "http://$APP_HOST:$APP_PORT" --issuer "$ISSUER" \
  ${LOGINS:+--logins "$LOGINS"} --clip "$REPO_DIR/desktop/tests/data/jfk.m4a" --pairing "$([ "$pairing" = off ] && echo off || echo on)" || failed=1

say "Pods"
[ "$(k get namespace "$NAMESPACE" -o jsonpath='{.metadata.labels.pod-security\.kubernetes\.io/enforce}')" = restricted ] \
  && ok "namespace $NAMESPACE enforces the restricted pod security standard" || bad "namespace not restricted"
for d in "$RELEASE" "$RELEASE-oauth2-proxy"; do
  ready="$(k -n "$NAMESPACE" get deployment "$d" -o jsonpath='{.status.readyReplicas}')"
  [ "$ready" = 1 ] && ok "$d is ready (its probes pass)" || bad "$d is not ready"
done
[ "$(k -n "$NAMESPACE" get deployment "$RELEASE" -o jsonpath='{.spec.strategy.type}')" = Recreate ] && ok "the server is replaced, not rolled" || bad "strategy"

say "Health"
for path in /healthz /readyz; do
  code="$(in_server python -c 'import sys, urllib.request as u; print(u.urlopen("http://127.0.0.1:8765" + sys.argv[1], timeout=10).status)' "$path" 2>&1)"
  [ "$code" = 200 ] && ok "the server answers $path inside the pod (200)" || bad "$path: $code"
done
code="$(in_server python -c '
import urllib.request as u, urllib.error as e
try:
    print(u.urlopen("http://127.0.0.1:8765/ui/api/info", timeout=10).status)
except e.HTTPError as x:
    print(x.code)' 2>&1)"
[ "$code" = 401 ] && ok "inside the pod too, from its own loopback, the page's API wants a sign-in (401)" || bad "loopback: $code"
out="$(k -n "$NAMESPACE" get deploy "$RELEASE" -o jsonpath='{.spec.template.spec.containers[0].env[*].name}')"
case " $out " in *" AUDIOCOOL_OIDC_ISSUER "*" AUDIOCOOL_OIDC_INSECURE_HTTP "*) ok "sign-in is on in the server ($out)" ;; *) bad "sign-in settings: $out" ;; esac
case " $out " in *" AUDIOCOOL_TEAMS_CLIENT_ID "*) ok "teams are on in the server" ;; *) bad "teams settings: $out" ;; esac
out="$(in_server stat -L -c %a /etc/audiocool/teams/client-secret 2>&1)"
[ "$out" = 440 ] && ok "the teams client's secret is a file that only the server's user and group read ($out)" || bad "the teams client's secret: $out"
# What a request let in by a person's agent token takes for their groups (teams.current_groups),
# through the teams client with the server's own settings: Keycloak's groups for people in the
# users group, none for mallory (who isn't) or for an id Keycloak hasn't. The people's ids are
# realm.json's (the client may not search the realm's logins).
ids="$(python3 -I -c 'import json, sys
people = {u["username"]: u["id"] for u in json.load(open(sys.argv[1]))["users"] if "id" in u}
print(" ".join(name + "=" + people[name] for name in ("ada", "grace", "mallory")))' "$KIND_DIR/realm.json")"
out="$(in_server python -c '
import os, sys
from audiocool_desktop import auth, teams
t = teams.Teams(teams.Settings.from_env(os.environ, auth.Settings.from_env(os.environ)))
said = []
for pair in sys.argv[1:]:
    name, uid = pair.split("=", 1)
    said.append(name + " " + str(teams.current_groups(t, uid)))
print("; ".join(said))' $ids nobody=00000000-0000-4000-8000-000000000000 2>&1 | tail -1)"
case "$out" in
  "ada ['/audiocool-admins', '/audiocool-users']; grace ["*"'/audiocool-users']; mallory None; nobody None")
    ok "an agent's owner's groups are Keycloak's now, read by the teams client ($out)" ;;
  *) bad "teams.current_groups: $out" ;;
esac

say "Models"
for job in $(k -n "$NAMESPACE" get job -l app.kubernetes.io/component=models -o jsonpath='{.items[*].metadata.name}'); do
  [ "$(k -n "$NAMESPACE" get job "$job" -o jsonpath='{.status.succeeded}')" = 1 ] && ok "Job $job filled the volume" || bad "Job $job didn't succeed"
done
out="$(in_server python -m audiocool_desktop.model_volume verify --into /models 2>&1)" && ok "every file on the volume is as pinned: $out" || bad "verify: $out"
out="$(in_server sh -c 'touch /models/x 2>&1; touch /opt/x 2>&1' 2>/dev/null || true)"
case "$out" in *"Read-only file system"*"Read-only file system"*) ok "the server can't write to its models or its root file system" ;; *) bad "writable: $out" ;; esac

say "The server's network, to the outside"
out="$(in_server python -c '
import socket
socket.getaddrinfo("huggingface.co", 443)
try:
    socket.create_connection(("huggingface.co", 443), timeout=5); print("connected")
except OSError as e:
    print("refused:", type(e).__name__, e)
' 2>&1)"
case "$out" in refused:*) ok "DNS answers, but huggingface.co can't be reached ($out)" ;; *) bad "huggingface.co: $out" ;; esac
out="$(in_server python -c '
import urllib.request as u
print(u.urlopen("http://keycloak.keycloak.svc.cluster.local:'"$KEYCLOAK_PORT"'/realms/'"$REALM"'/protocol/openid-connect/certs", timeout=10).status)' 2>&1)"
[ "$out" = 200 ] && ok "it reaches what egressTo names: the provider's keys (200)" || bad "keys: $out"

say "NetworkPolicy: a pod elsewhere in the cluster"
k create namespace audiocool-probe --dry-run=client -o yaml | k apply -f - >/dev/null
k -n audiocool-probe delete pod probe --ignore-not-found >/dev/null
k apply -f - >/dev/null <<EOF
apiVersion: v1
kind: Pod
metadata: {name: probe, namespace: audiocool-probe}
spec:
  restartPolicy: Never
  automountServiceAccountToken: false
  securityContext: {runAsNonRoot: true, runAsUser: 10001, seccompProfile: {type: RuntimeDefault}}
  containers:
    - name: probe
      image: $IMAGE
      imagePullPolicy: Never
      securityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}, readOnlyRootFilesystem: true}
      command:
        - python
        - -c
        - |
          import socket
          for host, port in (("$RELEASE.$NAMESPACE.svc.cluster.local", 8765), ("$RELEASE-oauth2-proxy.$NAMESPACE.svc.cluster.local", 80)):
              try:
                  socket.create_connection((host, port), timeout=5)
                  print(host, "reached")
              except OSError as e:
                  print(host, "blocked:", type(e).__name__)
EOF
k -n audiocool-probe wait --for=jsonpath='{.status.phase}'=Succeeded pod/probe --timeout=120s >/dev/null || true
out="$(k -n audiocool-probe logs probe)"
k -n audiocool-probe delete pod probe --wait=false >/dev/null
echo "$out" | grep -q "reached" && bad "another namespace reached AudioCool: $out" || ok "another namespace reaches neither the server nor the proxy: $(echo $out)"

say "The server's models, loaded with no network"
# Each of the small parts that the volume holds (a package may have neither).
out="$(in_server python -c '
import json, numpy as np
from audiocool_desktop import people, screenread
held = json.load(open("/models/audiocool-models.json")).get("parts", {})
said = []
if "text-reader" in held:
    r = screenread.PaddleReader(); r.load(); said.append("text reader loaded offline")
if "voiceprint" in held:
    e = people.SherpaEmbedder(); e.load()
    said.append("voiceprint model loaded offline, " + ("print made" if e.embed((np.random.default_rng(0).standard_normal(48000) * 0.1).astype("float32")) is not None else "no print"))
print("; ".join(said) or "none on the volume")
' 2>&1 | tail -1)"
case "$out" in
  "none on the volume") echo "(neither the text reader nor the voiceprint model is on the volume: not loaded)" ;;
  *"no print"*|*Error*|*Traceback*) bad "small models: $out" ;;
  *"loaded offline"*) ok "$out" ;;
  *) bad "small models: $out" ;;
esac
if in_server python -m audiocool_desktop.model_volume wait --into /models --speech nvidia/parakeet-tdt-0.6b-v3@541d1f99c6b0c3cd0b11a95167540bb8edefd82b >/dev/null 2>&1; then
  pod="$(k -n "$NAMESPACE" get pod -l app.kubernetes.io/component=server -o jsonpath='{.items[0].metadata.name}')"
  k -n "$NAMESPACE" cp "$REPO_DIR/desktop/tests/data/jfk.m4a" "$pod:/tmp/jfk.m4a" -c server
  out="$(in_server python -c '
from audiocool_desktop.engines.parakeet import ParakeetEngine
e = ParakeetEngine("parakeet-tdt-0.6b-v3-cpu", "Parakeet (CPU)", "cpu"); e.load()
print("PARAKEET:", " ".join(s["t"] for s in e.transcribe_file("/tmp/jfk.m4a").segments))
' 2>&1 | grep '^PARAKEET:')"
  case "$out" in *"ask not what your country"*) ok "Parakeet loads from the volume offline and transcribes the public-domain clip: $out" ;; *) bad "Parakeet: $out" ;; esac
else
  echo "(no Parakeet on the volume: carry-bundle.sh carries it in)"
fi

gpus="$(k -n "$NAMESPACE" get deploy "$RELEASE" -o jsonpath='{.spec.template.spec.containers[0].resources.limits.nvidia\.com/gpu}')"
if [ -n "$gpus" ] && [ "$gpus" != 0 ]; then
  "$KIND_DIR/check-gpu.sh" || failed=1
else
  echo "(the server asks for no GPU: check-gpu.sh is for a cluster made by up.sh --gpu)"
fi

say "$( [ $failed = 0 ] && echo "All checks passed" || echo "Some checks FAILED")"
exit $failed
