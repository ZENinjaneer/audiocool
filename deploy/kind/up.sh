#!/usr/bin/env bash
# Makes a one-node kind cluster on this machine and installs AudioCool in it, as a cluster with
# real sign-in would have it: ingress-nginx, a Keycloak with a realm of invented people,
# oauth2-proxy, NetworkPolicies, the restricted pod security standard enforced on its namespace,
# and the models volume filled by the chart's Job.
#
#   deploy/kind/host-setup.sh          once: this account's rootless docker, its GPUs, kind
#   deploy/kind/up.sh                  cluster, image, Keycloak, chart (the models' small parts)
#   deploy/kind/up.sh --gpu            the same with the machine's GPUs, the cuda image and the
#                                      speech models (values-gpu.yaml)
#   deploy/kind/up.sh --gpu --summaries   and the summary model on the second GPU
#   deploy/kind/up.sh --gpu --pandemonium   and the Pandemonium engine (meetings speaker by
#                                      speaker), its environment made on the volume by the models
#                                      Job (with --summaries too, both)
#   deploy/kind/up.sh --gpu --hybrid   and the hybrid engine (Cohere Transcribe 2.0, SE-DiCoW and
#                                      Nemotron 3 Diarization: meetings speaker by speaker, where
#                                      people talk at once too), its three environments made on
#                                      the volume by the models Job (with the others too, all)
#   deploy/kind/up.sh --no-pairing     no phone paired: the chart's app.pairing false (no Pair
#                                      page or pairing code, the phone's API refused and not let
#                                      through the proxy without a sign-in); a values file of one's
#                                      own (-f) can say app.pairing: false instead, as a kept
#                                      instance's does, so that every run keeps it
#   AUDIOCOOL_KIND_GPUS=0 deploy/kind/up.sh --gpu   only GPU 0 (indices or UUIDs, comma-separated),
#                                      on a machine whose other GPUs are in use; a cluster keeps
#                                      the GPUs it was made with (later runs need not name them)
#   AUDIOCOOL_KIND_NODE_DATA=/big/disk/folder deploy/kind/up.sh ...   the node's images and the
#                                      cluster's volumes there, not with docker's data
#   AUDIOCOOL_KIND_KEEP=/a/folder deploy/kind/up.sh ...   an instance people keep: the library, the
#                                      settings, the models and Keycloak's data (every login) in
#                                      folders there, which the cluster made again from them (and
#                                      the same state folder) comes back with; no logins file
#   deploy/kind/login.sh add NAME [--admin]   a login for a person, with a one-time password
#                                      (and off, on, reset, list)
#   deploy/kind/check.sh               the checks, from outside, with real requests
#   deploy/kind/check-gpu.sh           (--gpu) the GPUs inside the server's pod, and the engines
#                                      that tell voices apart on a meeting
#   deploy/kind/copy-in.sh             a single-user library moved into a person's space (the copy-in Job)
#   deploy/kind/check-copy-in.sh       checks that, with a made-up library
#   deploy/kind/carry-bundle.sh F      a bundle of models carried in, as to a cluster without the internet
#   deploy/kind/down.sh                takes it all away (but a kept instance's folders and state)
#   AUDIOCOOL_KIND_PACKAGE=/the/package deploy/kind/up.sh ...   all of it from a package made by
#                                      deploy/airgap/pack.py (its tools, manifests, images and
#                                      model bundles), on a machine without the internet
#   deploy/kind/up.sh --check ...      only what it checks before it makes anything, for the other
#                                      arguments given (the tools and docker, the kept folder, the
#                                      image, the sign-up domains, the theme, and with --gpu the
#                                      GPUs and docker's runtime for them); it changes nothing of
#                                      the cluster, the kept folder or the state folder (with a
#                                      package, docker loads its images, as a run does).
#                                      rename-realm.sh runs it before it stops anything
#
# Needs docker (this account's rootless daemon), kind, kubectl, helm and openssl, and the image
# built first:
#   docker build -f desktop/Dockerfile --build-arg FLAVOUR=cpu  -t audiocool-desktop:1.1.0-cpu  desktop
#   docker build -f desktop/Dockerfile --build-arg FLAVOUR=cuda -t audiocool-desktop:1.1.0-cuda desktop   (--gpu)
# (another tag: AUDIOCOOL_IMAGE=audiocool-desktop:<tag>, for this script and check.sh alike).
# Pushes no image anywhere; pulls only public ones (with a package, none). Ports are published on 127.0.0.1 only. Other
# arguments go to helm (--set ...).
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

gpu=0 summaries=0 pandemonium=0 hybrid=0 pairing=1 check=0 helm_args=()
for arg in "$@"; do
  case "$arg" in
    --check) check=1 ;;
    --gpu) gpu=1 ;;
    --summaries) summaries=1 ;;
    --pandemonium) pandemonium=1 ;;
    --hybrid) hybrid=1 ;;
    --no-pairing) pairing=0 ;;
    *) helm_args+=("$arg") ;;
  esac
done
[ $summaries = 0 ] || [ $gpu = 1 ] || { echo "--summaries needs --gpu: the summary model runs on a GPU" >&2; exit 1; }
[ $pandemonium = 0 ] || [ $gpu = 1 ] || { echo "--pandemonium needs --gpu: the Pandemonium engine runs on a GPU" >&2; exit 1; }
[ $hybrid = 0 ] || [ $gpu = 1 ] || { echo "--hybrid needs --gpu: the hybrid engine runs on a GPU" >&2; exit 1; }
if [ $gpu = 1 ] && [ -z "${AUDIOCOOL_IMAGE:-}" ]; then IMAGE="${PACKAGE_CUDA_IMAGE:-audiocool-desktop:1.1.0-cuda}"; fi

[ "$KUBECONFIG" != "$HOME/.kube/config" ] || { echo "KUBECONFIG must be this cluster's own file" >&2; exit 1; }
if [ $check = 0 ]; then
  mkdir -p "$STATE"
  chmod 700 "$STATE"
fi
require_docker
# A kept instance (AUDIOCOOL_KIND_KEEP, or the folder the cluster was made with): its folder checked
# before any secret is made, as new ones wouldn't match what its Keycloak holds. A check that
# rename-realm.sh runs before it renames the realm finds the folder still under the realm's old
# name, which it gives as AUDIOCOOL_KIND_RENAMING_FROM; only a check takes that issuer.
resolve_keep || exit 1
if [ -n "$KEEP" ]; then
  renaming_from=""
  [ $check = 0 ] || renaming_from="${AUDIOCOOL_KIND_RENAMING_FROM:-}"
  kept_folder_ok "$renaming_from" || exit 1
  if [ $check = 0 ]; then
    (umask 077; mkdir -p "$KEEP")
    echo "A kept instance: its folders in $KEEP, its secrets in $STATE (keep both)."
  fi
fi
# What a later step would refuse, checked before anything is made: the sign-up domains given
# (login.sh signup, after Keycloak is up) and the theme's files (Keycloak's ConfigMap of them).
signup_domains_ok || exit 1
theme_files >/dev/null || exit 1
# (With a package, AUDIOCOOL_KIND_PACKAGE: the node's image and the server's from its archives.)
[ -z "$PACKAGE" ] || { package_docker_load "$NODE_IMAGE" && package_docker_load "$IMAGE"; } || exit 1
docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "Build $IMAGE first (see the top of this script)." >&2; exit 1; }
if [ $gpu = 1 ]; then
  [ "$(docker info --format '{{.DefaultRuntime}}')" = nvidia ] || { echo "This account's docker doesn't give containers GPUs yet: run deploy/kind/host-setup.sh." >&2; exit 1; }
  for f in /usr/bin/nvidia-container-runtime /usr/bin/nvidia-cdi-hook /usr/bin/nvidia-ctk; do
    [ -x "$f" ] || { echo "$f is missing: the NVIDIA Container Toolkit isn't installed on this machine." >&2; exit 1; }
  done
  # The CDI spec this account's docker gives containers their GPUs from (host-setup.sh's), made
  # again so that it matches the driver as it is now (one made for a driver since replaced names
  # libraries that aren't there), and put in place in one step, as docker may be reading it. It is
  # made outside the spec folder: docker reads every .yaml there, and nvidia-ctk gives the file it
  # writes a .yaml ending if it hasn't one. A check makes it there too, and deletes it: whether it
  # can be made, which is whether the driver answers.
  if [ -f "$DOCKER_GPU_DIR/cdi/nvidia.yaml" ] && [ $check = 1 ]; then
    nvidia-ctk --quiet cdi generate --output="$DOCKER_GPU_DIR/nvidia.check.yaml" >/dev/null 2>&1 \
      || { rm -f "$DOCKER_GPU_DIR/nvidia.check.yaml"; echo "nvidia-ctk cdi generate failed: is the NVIDIA driver loaded (nvidia-smi)?" >&2; exit 1; }
    rm -f "$DOCKER_GPU_DIR/nvidia.check.yaml"
  elif [ -f "$DOCKER_GPU_DIR/cdi/nvidia.yaml" ]; then
    nvidia-ctk --quiet cdi generate --output="$DOCKER_GPU_DIR/nvidia.new.yaml" >/dev/null 2>&1 \
      && mv "$DOCKER_GPU_DIR/nvidia.new.yaml" "$DOCKER_GPU_DIR/cdi/nvidia.yaml" \
      || { rm -f "$DOCKER_GPU_DIR/nvidia.new.yaml"; echo "nvidia-ctk cdi generate failed: is the NVIDIA driver loaded (nvidia-smi)?" >&2; exit 1; }
  fi
  # The node's GPUs: AUDIOCOOL_KIND_GPUS, or all. Each must be one of this machine's, or the host's
  # runtime would refuse to start the node, and none named twice (by its index and its UUID).
  gpu_list="$(gpu_ids)" || exit 1
  # A cluster that is up keeps the GPUs it was made with: its node's mounts can't be changed, and
  # the node's CDI spec and the pod's gpu.count are made again from the choice on every run, so a
  # run without the choice would give the node's pods every GPU of the machine. With
  # AUDIOCOOL_KIND_GPUS unset, the cluster's own; with another choice, a refusal.
  if cluster_exists; then
    made="$(made_gpus | paste -sd,)"
    [ -n "$made" ] || { echo "The cluster $CLUSTER has no GPUs of its node's own: was it made without --gpu? (down.sh, then up.sh --gpu)" >&2; exit 1; }
    if [ -z "${AUDIOCOOL_KIND_GPUS:-}" ]; then
      GPUS="$made"
      gpu_list="$(gpu_ids)" || exit 1
    elif [ "$(sort -u <<<"$gpu_list" | paste -sd,)" != "$made" ]; then
      echo "The cluster $CLUSTER was made with the GPUs $made, not $GPUS: a node's GPUs can't be changed. Leave AUDIOCOOL_KIND_GPUS unset (or the same), or run down.sh first and then up.sh --gpu with the new choice." >&2
      exit 1
    fi
  fi
  generate=()
  if [ "$gpu_list" != all ]; then
    uuids=" "
    for id in $gpu_list; do
      uuid="$(nvidia-smi -i "$id" --query-gpu=uuid --format=csv,noheader 2>/dev/null)" \
        || { echo "AUDIOCOOL_KIND_GPUS: this machine has no GPU '$id' (nvidia-smi -L lists them)" >&2; exit 1; }
      case "$uuids" in *" $uuid "*) echo "AUDIOCOOL_KIND_GPUS names the GPU $uuid twice ('$id' is it too)" >&2; exit 1 ;; esac
      uuids+="$uuid "
      generate+=(--device-id="$id")
    done
    # The server's pod asks for every GPU the node has (values-gpu.yaml asks for two).
    helm_args=(--set gpu.count=${#generate[@]} "${helm_args[@]}")
    echo "The node gets the GPUs $(paste -sd, <<<"$gpu_list") of: $(nvidia-smi -L | paste -sd ';')"
  fi
fi
if [ $check = 1 ]; then
  echo "up.sh --check: nothing that up.sh checks before it makes anything refuses these arguments; nothing was changed."
  exit 0
fi

# Secrets of the test realm, made once and kept in the state folder, each a file with no newline
# at its end. They go into the cluster from those files, never as a program's arguments, which
# every account on this machine can read (/proc/<pid>/cmdline) while it runs; printf is the
# shell's own, so the value given to it is in no process's arguments either.
keep_secret() {  # NAME, then the command that makes a new one
  local name="$1" value; shift
  if [ -s "$STATE/$name" ]; then value="$(cat "$STATE/$name")"; else value="$("$@")"; fi
  (umask 077; printf %s "$value" > "$STATE/$name")   # (one an earlier run made may end in a newline)
}
for name in ada-password grace-password mallory-password client-secret keycloak-admin teams-client-secret; do keep_secret "$name" openssl rand -hex 16; done
keep_secret cookie-secret sh -c "openssl rand -base64 32 | tr -- '+/' '-_'"
# The kept folder is written down as this cluster's only now that the state folder has its
# secrets: a folder claimed is refused without them (kept_folder_ok), so a first run that stopped
# above (the image not built, say) would have left a folder that every later run turned away.
if [ -n "$KEEP" ]; then claim_kept; fi

say "Cluster $CLUSTER"
if ! cluster_exists; then
  cluster_config "$gpu" "$STATE/cluster.yaml"
  if [ -n "${AUDIOCOOL_KIND_NODE_DATA:-}" ] && [ -z "$(ls -A "$AUDIOCOOL_KIND_NODE_DATA/containerd")" ]; then
    # kind's node image brings its own images (Kubernetes', kindnet's) in /var/lib/containerd, which
    # docker copies into a node's volume of its own. A folder mounted there instead gets the same
    # copy, once, so that the node starts as it would have.
    docker run --rm --name "$CLUSTER-seed" --entrypoint /bin/cp -v "$AUDIOCOOL_KIND_NODE_DATA/containerd:/seed" "$NODE_IMAGE" -a /var/lib/containerd/. /seed/
  fi
  "$KIND" create cluster --name "$CLUSTER" --image "$NODE_IMAGE" --config "$STATE/cluster.yaml" --kubeconfig "$KUBECONFIG" --wait 120s
fi
kubectl config use-context "$CONTEXT" >/dev/null
require_cluster
if [ -n "${AUDIOCOOL_KIND_NODE_DATA:-}" ] && [ ! -f "$AUDIOCOOL_KIND_NODE_DATA/$NODE_DATA_OWNER" ]; then
  # A cluster made before the folder named its cluster (down.sh empties only one that does): named
  # now, if this cluster's node keeps its images there.
  sources="$(docker inspect -f '{{range .Mounts}}{{println .Source}}{{end}}' "$CLUSTER-control-plane" 2>/dev/null || true)"
  if grep -qx "$AUDIOCOOL_KIND_NODE_DATA/containerd" <<<"$sources"; then
    printf '%s\n' "$CLUSTER" > "$AUDIOCOOL_KIND_NODE_DATA/$NODE_DATA_OWNER"
  fi
fi

if [ -n "$KEEP" ]; then
  say "The kept folders in $KEEP, as volumes"
  # Each made in the node, owned by the user that writes it, where it isn't there yet; one that is
  # is left as it is.
  for name in $KEPT; do
    read -r _ _ _ owner mode <<<"$(kept_claim "$name")"
    docker exec "$CLUSTER-control-plane" sh -c '[ -d "$1" ] || install -d -o "${2%:*}" -g "${2#*:}" -m "$3" "$1"' _ "$KEEP_MOUNT/$name" "$owner" "$mode"
  done
  for ns in keycloak "$NAMESPACE"; do k create namespace "$ns" --dry-run=client -o yaml | k apply -f - >/dev/null; done
  kept_volumes | k apply -f -
fi

if [ $gpu = 1 ]; then
  node="$CLUSTER-control-plane"
  say "GPUs in the node $node"
  docker exec "$node" nvidia-smi -L || { echo "The node has no GPUs: was the cluster made without --gpu? (down.sh, then up.sh --gpu)" >&2; exit 1; }
  # The node's CDI spec, made in the node, so that it names the driver's files where they are
  # there (the host's runtime puts some of them elsewhere than on the host, e.g. Vulkan's
  # nvidia_icd.json in /etc rather than /usr/share), of only the node's GPUs (nvidia-ctk's
  # --device-id): the node's runtime gives its pods their GPUs from it, so the device plugin offers
  # no other. (A node is a privileged container, so it has every GPU's device file; its pods have
  # only those of their own GPUs.) Made again on each run, to match the driver as it is now.
  docker exec "$node" mkdir -p /etc/cdi
  docker exec "$node" nvidia-ctk --quiet cdi generate "${generate[@]}" --output=/etc/cdi/nvidia.yaml >/dev/null \
    || { echo "nvidia-ctk cdi generate failed in the node for the GPUs $GPUS" >&2; exit 1; }
  echo "The node's CDI spec: $(docker exec "$node" nvidia-ctk --quiet cdi list --spec-dir /etc/cdi 2>/dev/null | paste -sd ' ')"
  # The node's containerd gets a runtime "nvidia" (the host's NVIDIA Container Runtime, mounted in,
  # in CDI mode: gpu/node-runtime.toml), as NVIDIA's own kind recipe (nvkind) does it.
  if ! docker exec "$node" grep -rqs nvidia-container-runtime /etc/containerd; then
    docker exec "$node" nvidia-ctk runtime configure --runtime=containerd
    docker exec "$node" systemctl restart containerd
    k wait --for=condition=Ready "node/$node" --timeout=180s
  fi
  k apply -f "$KIND_DIR/gpu/runtimeclass.yaml" >/dev/null
  say "NVIDIA's device plugin"
  fetch_manifest "$DEVICE_PLUGIN_URL" "$STATE/nvidia-device-plugin.yml"
  echo "$DEVICE_PLUGIN_SHA256  $STATE/nvidia-device-plugin.yml" | sha256sum -c --quiet
  pin_device_plugin "$STATE/nvidia-device-plugin.yml" "$STATE/nvidia-device-plugin.pinned.yml"
  [ -z "$PACKAGE" ] || package_node_images node-gpu
  k apply -f "$STATE/nvidia-device-plugin.pinned.yml" >/dev/null
  k -n kube-system rollout status daemonset/nvidia-device-plugin-daemonset --timeout=300s
  for _ in $(seq 60); do
    gpus="$(k get node "$node" -o jsonpath='{.status.allocatable.nvidia\.com/gpu}')"
    [ -n "$gpus" ] && [ "$gpus" != 0 ] && break
    sleep 2
  done
  echo "The node offers $gpus GPUs (nvidia.com/gpu)."
  [ -n "$gpus" ] && [ "$gpus" != 0 ] || { echo "The device plugin offers no GPU: kubectl -n kube-system logs ds/nvidia-device-plugin-daemonset" >&2; exit 1; }
fi

say "Image $IMAGE into the node"
"$KIND" load docker-image "$IMAGE" --name "$CLUSTER"   # (does nothing when the node has that very image)
# With a package, the images of the cluster's own (ingress-nginx's, Keycloak's, oauth2-proxy's) from
# its archives, so that nothing is pulled.
[ -z "$PACKAGE" ] || package_node_images node

say "ingress-nginx"
fetch_manifest "$INGRESS_URL" "$STATE/ingress-nginx.yaml"
echo "$INGRESS_SHA256  $STATE/ingress-nginx.yaml" | sha256sum -c --quiet
k apply -f "$(package_manifest "$STATE/ingress-nginx.yaml")" >/dev/null
k -n ingress-nginx rollout status deployment/ingress-nginx-controller --timeout=300s

say "CoreDNS: $KEYCLOAK_HOST is Keycloak's Service inside the cluster too"
if ! k -n kube-system get configmap coredns -o jsonpath='{.data.Corefile}' | grep -q "$KEYCLOAK_HOST"; then
  k -n kube-system get configmap coredns -o jsonpath='{.data.Corefile}' \
    | sed "s|^\(\s*\)ready$|\1ready\n\1rewrite name $KEYCLOAK_HOST keycloak.keycloak.svc.cluster.local|" > "$STATE/Corefile"
  k -n kube-system create configmap coredns --from-file=Corefile="$STATE/Corefile" --dry-run=client -o yaml | k apply -f - >/dev/null
  k -n kube-system rollout restart deployment/coredns >/dev/null
  k -n kube-system rollout status deployment/coredns --timeout=120s
fi

say "Keycloak, realm $REALM"
k create namespace keycloak --dry-run=client -o yaml | k apply -f - >/dev/null
# The realm's passwords and client secret are read from their files by the script, not given to it,
# and so are the logins' ($LOGINS, env.sh; none in a kept instance).
(umask 077; python3 -I "$KIND_DIR/fill-realm.py" "$STATE" "$APP_PORT" ${LOGINS:+"$LOGINS"} < "$KIND_DIR/realm.json" > "$STATE/realm.json")
k -n keycloak create secret generic keycloak-realm --from-file="$REALM-realm.json"="$STATE/realm.json" --dry-run=client -o yaml | k apply -f - >/dev/null
k -n keycloak create secret generic keycloak-admin --from-file=password="$STATE/keycloak-admin" --dry-run=client -o yaml | k apply -f - >/dev/null
# Keycloak imports the realm only as it starts: the realm's sum in its pod's annotations starts it
# again when the realm has changed (other logins, say), and leaves it be when it hasn't. (A kept
# instance's Keycloak imports it only into a database without it: keycloak.yaml.) AudioCool's
# login theme goes in a ConfigMap of its files, which keycloak_manifest mounts in Keycloak's
# themes folder; the theme's sum in the annotations starts Keycloak again when it has changed.
realm_sum="$(sha256sum "$STATE/realm.json" | cut -c1-16)"
theme_configmap | k apply -f - >/dev/null
keycloak_manifest "$realm_sum" | k apply -f - >/dev/null
k -n keycloak rollout status deployment/keycloak --timeout=600s
# A Remember me box on the realm's sign-in page: ticked, a sign-in lasts through 12 hours away
# and 7 days at most (unticked, Keycloak's 30 minutes and 10 hours). Set on every run, of a test
# cluster as of a kept instance, through the admin API: a kept instance's database made before it
# needs it too, and realm.json stays as it was, so that its sum doesn't start a kept instance's
# Keycloak again for something its import wouldn't reach. A few tries, as Keycloak's published
# port may answer a moment after its pod is ready.
for try in $(seq 30); do
  python3 -I "$KIND_DIR/login.py" --state "$STATE" --keycloak "http://$KEYCLOAK_HOST:$KEYCLOAK_PORT" --realm "$REALM" remember && break
  [ "$try" -lt 30 ] || { echo "The realm's Remember me couldn't be set: deploy/kind/login.sh remember says why." >&2; exit 1; }
  sleep 2
done
# Sign-up (values.yaml's signup.*): people sign up on the sign-in page with an address at one of
# the realm's domains, and wait in /audiocool-signups until an admin of AudioCool lets them in.
# Set on every run through the admin API, as Remember me is, and before teams below, whose
# permissions name the waiting group: a test cluster's realm with the kind realm's domain, a kept
# instance's with its own unless AUDIOCOOL_KIND_SIGNUP_DOMAINS names some (env.sh). login.sh
# domains changes them while it runs. (Keycloak's port answers by now: Remember me was set.)
signup_domains="$SIGNUP_DOMAINS"
[ -n "$signup_domains" ] || [ -n "$KEEP" ] || signup_domains="$TEST_SIGNUP_DOMAINS"
python3 -I "$KIND_DIR/login.py" --state "$STATE" --keycloak "http://$KEYCLOAK_HOST:$KEYCLOAK_PORT" --realm "$REALM" signup \
  ${signup_domains:+--domains "$signup_domains"} \
  || { echo "The realm's sign-up couldn't be set: deploy/kind/login.sh signup says why." >&2; exit 1; }

# AudioCool's look on the realm's sign-in pages: its login theme, and AudioCool where Keycloak
# shows the realm's name. realm.json has them for a realm imported from it; a kept instance's
# database made before them needs them set, so on every run, through the admin API, as Remember
# me is. Stops if Keycloak hasn't the theme (the ConfigMap above, mounted by keycloak.yaml).
python3 -I "$KIND_DIR/login.py" --state "$STATE" --keycloak "http://$KEYCLOAK_HOST:$KEYCLOAK_PORT" --realm "$REALM" look \
  || { echo "The realm's sign-in pages couldn't be given AudioCool's look: deploy/kind/login.sh look says why." >&2; exit 1; }
if [ -n "$KEEP" ]; then
  # A kept instance is reached over a network: its realm locks a login out for a while after
  # repeated wrong passwords (Keycloak's brute-force detection, at its default thresholds, never
  # for good). Set on every run, through the admin API, as a database made before (which
  # realm.json doesn't reach) needs it as much as a new one; a few tries, as Keycloak's published
  # port may answer a moment after its pod is ready.
  for try in $(seq 30); do
    python3 -I "$KIND_DIR/login.py" --state "$STATE" --keycloak "http://$KEYCLOAK_HOST:$KEYCLOAK_PORT" --realm "$REALM" guard && break
    [ "$try" -lt 30 ] || { echo "The realm's brute-force detection couldn't be turned on: deploy/kind/login.sh guard says why." >&2; exit 1; }
    sleep 2
  done
  # Teams (values.yaml's teams.*) as realm.json has them, which a database made before them hasn't:
  # the parent group, AudioCool's client for Keycloak's admin API, and what its service account may do.
  python3 -I "$KIND_DIR/login.py" --state "$STATE" --keycloak "http://$KEYCLOAK_HOST:$KEYCLOAK_PORT" --realm "$REALM" teams \
    || { echo "The realm's teams couldn't be set up: deploy/kind/login.sh teams says why." >&2; exit 1; }
fi

say "Namespace $NAMESPACE (restricted pod security, enforced)"
k create namespace "$NAMESPACE" --dry-run=client -o yaml | k apply -f - >/dev/null
k label namespace "$NAMESPACE" --overwrite pod-security.kubernetes.io/enforce=restricted \
  pod-security.kubernetes.io/enforce-version=latest pod-security.kubernetes.io/warn=restricted >/dev/null
k -n "$NAMESPACE" create secret generic audiocool-oauth2-proxy --from-file=client-secret="$STATE/client-secret" \
  --from-file=cookie-secret="$STATE/cookie-secret" --dry-run=client -o yaml | k apply -f - >/dev/null
# The secret of AudioCool's own client at Keycloak, which keeps the teams (the realm's audiocool-teams).
k -n "$NAMESPACE" create secret generic audiocool-teams --from-file=client-secret="$STATE/teams-client-secret" \
  --dry-run=client -o yaml | k apply -f - >/dev/null

values=(-f "$KIND_DIR/values.yaml")
wait_models=900s
if [ -n "$KEEP" ]; then
  for name in library settings models; do values+=(--set "persistence.$name.existingClaim=$RELEASE-kept-$name"); done
  # A login made by login.sh has no email until the person gives one at their first sign-in, which
  # Keycloak can't verify without a mail server, and oauth2-proxy turns away an unverified email
  # by default. Nothing here goes by email: the proxy lets any address in (--email-domain=*), the
  # server checks the groups and keys each space by the subject.
  values+=(--set "oauth2Proxy.extraArgs[1]=--insecure-oidc-allow-unverified-email")
fi
if [ $gpu = 1 ]; then
  values+=(-f "$KIND_DIR/values-gpu.yaml")
  wait_models=7200s
fi
if [ $summaries = 1 ]; then
  values+=(--set summaries.enabled=true)
fi
if [ $summaries = 1 ] || [ $pandemonium = 1 ] || [ $hybrid = 1 ]; then
  values+=(--set "models.parts={$(model_parts $summaries $pandemonium $hybrid)}")
fi
if [ $pairing = 0 ]; then
  # No phone paired (the chart's app.pairing). Without the option, app.pairing is what the values
  # files given say, and the chart's true where none does.
  values+=(--set app.pairing=false)
fi
# The image's ID on the server's pod and on the models Job's. Each build is loaded into the node
# under its tag, often the same one, which leaves both pods as they were: the server would go on
# with the image it started with, and the Job, named by its pod, wouldn't run again for models the
# new build pins at other revisions, which the server waits for (model_volume.lacking) once it
# starts again.
image_id="$(docker image inspect "$IMAGE" --format '{{.Id}}')"
values+=(--set-string "app.podAnnotations.audiocool\.test/image=$image_id"
         --set-string "models.fill.podAnnotations.audiocool\.test/image=$image_id")

# With a package, the models come from its bundles (carry-bundle.sh, below), not the internet:
# its speech models, and of the parts asked for, those it has (bundles.py select).
if [ -n "$PACKAGE" ]; then
  python3 -I "$KIND_DIR/bundles.py" select "$PACKAGE" "$(model_parts $summaries $pandemonium $hybrid)" "$(model_parts 0 0 0)" \
    >"$STATE/package-values.json" || exit 1
  # The parts again as --set, which outranks every values file: the options' models.parts above.
  values+=(-f "$STATE/package-values.json" --set models.fill.source=bundle
           --set "$(python3 -I "$KIND_DIR/bundles.py" parts "$STATE/package-values.json")")
fi
say "AudioCool (chart $CHART_DIR)"
h upgrade --install "$RELEASE" "$CHART_DIR" --namespace "$NAMESPACE" "${values[@]}" \
  --set image.repository="${IMAGE%:*}" --set image.tag="${IMAGE##*:}" \
  --set auth.oidc.issuerUrl="$ISSUER" \
  --set auth.oidc.jwksUrl="http://keycloak.keycloak.svc.cluster.local:$KEYCLOAK_PORT/realms/$REALM/protocol/openid-connect/certs" \
  --set teams.keycloakUrl="http://keycloak.keycloak.svc.cluster.local:$KEYCLOAK_PORT" \
  --set oauth2Proxy.redirectUrl="http://$APP_HOST:$APP_PORT/oauth2/callback" \
  --set "oauth2Proxy.extraArgs[0]=--whitelist-domain=$APP_HOST:$APP_PORT" \
  "${helm_args[@]}"
# A server pod left Failed beside the one that took its place (after the node restarted, the pod
# that ran before is UnexpectedAdmissionError when the kubelet came back before the GPUs were
# offered again) runs nothing and stays until it is deleted: deleted here, so that this run puts
# that right too.
k -n "$NAMESPACE" delete pod -l app.kubernetes.io/component=server --field-selector=status.phase=Failed --ignore-not-found
job="$(k -n "$NAMESPACE" get job -l app.kubernetes.io/component=models --sort-by=.metadata.creationTimestamp -o jsonpath='{.items[-1:].metadata.name}')"
say "Models Job $job"
if [ -n "$PACKAGE" ]; then
  # The package's bundles that hold what the values name, carried in one after another.
  "$KIND_DIR/carry-bundle.sh" --package
else
  k -n "$NAMESPACE" wait --for=condition=complete "job/$job" --timeout="$wait_models"
fi
k -n "$NAMESPACE" rollout status deployment/"$RELEASE" --timeout=600s
k -n "$NAMESPACE" rollout status deployment/"$RELEASE"-oauth2-proxy --timeout=300s
wait_entrance
say "Up: http://$APP_HOST:$APP_PORT/ (resolve both names to 127.0.0.1); deploy/kind/check.sh checks it"
if [ -n "$KEEP" ]; then echo "Make a login for each person: deploy/kind/login.sh add NAME [--admin] (a one-time password, in a file only you can read)."
elif [ "$LOGINS" = "$KIND_DIR/logins.json" ]; then echo "Sign in as admin, with the password \"password\" (deploy/kind/logins.json)."
else echo "Sign in with a login of $LOGINS."; fi
