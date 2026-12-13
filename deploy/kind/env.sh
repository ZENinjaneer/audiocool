# Sourced by the scripts here: the names of everything they make, and the guard that keeps every
# kubectl and helm command on this cluster and nowhere else.
#
# Everything made is called audiocool-...: the cluster, its docker network, its containers. The
# kubeconfig is a file of its own ($KUBECONFIG, never ~/.kube/config), so the credentials of other
# clusters on this machine are neither read nor written.

set -euo pipefail

KIND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$KIND_DIR/../.." && pwd)"
CHART_DIR="$REPO_DIR/deploy/helm/audiocool"

CLUSTER="${AUDIOCOOL_KIND_CLUSTER:-audiocool-kind}"
CONTEXT="kind-$CLUSTER"
# What the scripts keep between runs: the kubeconfig, the test realm's passwords and secrets.
STATE="${AUDIOCOOL_KIND_STATE:-${XDG_STATE_HOME:-$HOME/.local/state}/audiocool-kind}"
export KUBECONFIG="${KUBECONFIG_AUDIOCOOL:-$STATE/kubeconfig}"
# kind's own network is called "kind" and may be somebody else's: this cluster has its own.
export KIND_EXPERIMENTAL_DOCKER_NETWORK="${AUDIOCOOL_KIND_NETWORK:-audiocool-kind}"
# This account's own docker (rootless, host-setup.sh), never a daemon of root's or anybody else's.
export DOCKER_HOST="${DOCKER_HOST:-unix://${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/docker.sock}"

# kind, pinned: the release the node image below was made for, checked by SHA-256. host-setup.sh
# fetches it into the state folder; KIND names another.
KIND_VERSION=v0.33.0
KIND_URL="https://github.com/kubernetes-sigs/kind/releases/download/$KIND_VERSION/kind-linux-amd64"
KIND_SHA256="aee6151561422756b764a4ae28e7f44cda5af5a9eead3cc9985112b1de8d8e0d"
if [ -z "${KIND:-}" ]; then
  if [ -x "$STATE/bin/kind" ]; then KIND="$STATE/bin/kind"; else KIND=kind; fi
fi

# The node image, pinned (kind v0.33.0's image for Kubernetes 1.35).
NODE_IMAGE="kindest/node:v1.35.8@sha256:07b2536e30b803ed61d1677a79df6115f798ce64c80f9e22f6ed45afd09323c0"

# The GPUs (up.sh --gpu): NVIDIA's device plugin, its manifest checked by SHA-256 and its image
# pinned by digest; the RuntimeClass that gives a pod its GPUs. The NVIDIA Container Toolkit in
# the node is the host's own (its binaries are mounted in), so its version is the host's.
DEVICE_PLUGIN_URL="https://raw.githubusercontent.com/NVIDIA/k8s-device-plugin/v0.20.2/deployments/static/nvidia-device-plugin.yml"
DEVICE_PLUGIN_SHA256="f59a63d1936eef7005e9982d6cf3539a2005680dd8a782b807b7a6ab3b5d0fff"
DEVICE_PLUGIN_IMAGE="nvcr.io/nvidia/k8s-device-plugin:v0.20.2@sha256:7673383d44a84bece724d9ca8feeadf4eee69cd46475fdff614cbbca6732d463"
GPU_RUNTIME_CLASS=nvidia
# Which of the machine's GPUs the node gets (up.sh --gpu): "all", or a list of indices as
# nvidia-smi numbers them or of their UUIDs, separated by commas or spaces
# (AUDIOCOOL_KIND_GPUS=0, or 0,1, or GPU-...). On a machine whose other GPUs are in other people's
# use, the node and the device plugin then know of only these.
GPUS="${AUDIOCOOL_KIND_GPUS:-all}"
# Where host-setup.sh keeps the NVIDIA runtime it makes this account's docker's default, with its
# settings and its CDI spec. Outside every cluster's state folder: docker runs every container
# with it, so if it went, no container would start.
DOCKER_GPU_DIR="${AUDIOCOOL_DOCKER_GPU_DIR:-$HOME/.config/docker/audiocool-gpu}"
# What host-setup.sh tries docker with: hello-world, and for the GPUs the Python image the
# server's image is built on (desktop/Dockerfile), both by digest.
HELLO_IMAGE="hello-world@sha256:5e22040d441e5fb3aed38368acbe8486b575d7018df38dbdfbc7311fbb2ef3a9"
GPU_TEST_IMAGE="python:3.12.14-slim-trixie@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f"
# ingress-nginx's manifest for kind, at its last release, checked by SHA-256.
INGRESS_URL="https://raw.githubusercontent.com/kubernetes/ingress-nginx/controller-v1.15.1/deploy/static/provider/kind/deploy.yaml"
INGRESS_SHA256="2a3ae008c8786431115502644e77ab398fdebfb721a5d1195ed3089cde3299df"
KEYCLOAK_IMAGE="quay.io/keycloak/keycloak:26.8.2"

IMAGE="${AUDIOCOOL_IMAGE:-audiocool-desktop:1.1.0-cpu}"
NAMESPACE=audiocool
RELEASE=audiocool

# The invented names it is opened by, and the ports on 127.0.0.1 they are published on.
APP_HOST=audiocool.audiocool.test
KEYCLOAK_HOST=keycloak.audiocool.test
APP_PORT="${AUDIOCOOL_KIND_APP_PORT:-28480}"
KEYCLOAK_PORT="${AUDIOCOOL_KIND_KEYCLOAK_PORT:-28481}"
REALM=demo
ISSUER="http://$KEYCLOAK_HOST:$KEYCLOAK_PORT/realms/$REALM"
# Who may sign in to the realm besides the checks' invented people: logins.json (admin, with the
# password "password"), or a file of the same shape of one's own (fill-realm.py says what's in it).
LOGINS="${AUDIOCOOL_KIND_LOGINS:-$KIND_DIR/logins.json}"

say() { printf '\n== %s\n' "$*"; }

# Whether kind has this cluster (its list read whole first: grep -q ending a pipe early would
# make the pipe fail under pipefail).
cluster_exists() {
  local clusters
  clusters="$("$KIND" get clusters 2>/dev/null || true)"
  grep -qx "$CLUSTER" <<<"$clusters"
}

# Stops unless kubectl and helm would talk to this kind cluster: the kubeconfig is this one's own
# file, its current context is this cluster's, and that cluster's API is on this machine.
require_cluster() {
  if [ "$KUBECONFIG" = "$HOME/.kube/config" ] || [ ! -f "$KUBECONFIG" ]; then
    echo "KUBECONFIG is $KUBECONFIG: not this cluster's own file. Stopping." >&2
    exit 1
  fi
  local current server
  current="$(kubectl config current-context 2>/dev/null || true)"
  if [ "$current" != "$CONTEXT" ]; then
    echo "The current context is '$current', not $CONTEXT. Stopping." >&2
    exit 1
  fi
  server="$(kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}')"
  case "$server" in
    https://127.0.0.1:*) ;;
    *) echo "$CONTEXT's API is at $server, not on this machine. Stopping." >&2; exit 1 ;;
  esac
}

# The GPUs that $GPUS names, one a line: "all", or each index or UUID. Stops on anything else,
# and on a GPU named twice (the node would get two mounts of one path, and the pod ask for a GPU
# more than it has).
gpu_ids() {
  local id ids seen=" "
  read -r -a ids <<<"${GPUS//,/ }"
  [ ${#ids[@]} -gt 0 ] || { echo "AUDIOCOOL_KIND_GPUS names no GPU (all, or indices or UUIDs)" >&2; return 1; }
  for id in "${ids[@]}"; do
    case "$id" in
      all) [ ${#ids[@]} = 1 ] || { echo "AUDIOCOOL_KIND_GPUS: 'all' or a list of GPUs, not both" >&2; return 1; } ;;
      *[!0-9]*) [[ "$id" =~ ^(GPU|MIG)-[0-9a-fA-F-]+$ ]] || { echo "AUDIOCOOL_KIND_GPUS: '$id' is neither an index nor a GPU's UUID" >&2; return 1; } ;;
    esac
    case "$seen" in *" $id "*) echo "AUDIOCOOL_KIND_GPUS names the GPU '$id' twice" >&2; return 1 ;; esac
    seen+="$id "
    printf '%s\n' "$id"
  done
}

# The GPUs the cluster's node was made with, one a line, sorted ("all", or indices or UUIDs):
# from the node's own mounts that ask NVIDIA's runtime for them, or where the node can't be looked
# at, from the config it was made from ($STATE/cluster.yaml). Nothing for a node made without them.
made_gpus() {
  local found
  found="$(docker inspect -f '{{range .Mounts}}{{println .Destination}}{{end}}' "$CLUSTER-control-plane" 2>/dev/null \
    | sed -n 's|^/var/run/nvidia-container-devices/||p' || true)"
  if [ -z "$found" ] && [ -f "$STATE/cluster.yaml" ]; then
    found="$(sed -n 's|.*containerPath: /var/run/nvidia-container-devices/\([^ ,}]*\).*|\1|p' "$STATE/cluster.yaml")"
  fi
  [ -z "$found" ] || sort -u <<<"$found"
}

# The file in AUDIOCOOL_KIND_NODE_DATA that names the cluster whose node keeps its images and
# volumes there: down.sh empties only a folder that names its own cluster.
NODE_DATA_OWNER=cluster-name

# The UUIDs of the GPUs that $GPUS names, one a line, from nvidia-smi's "index, uuid" lines on
# stdin (nvidia-smi --query-gpu=index,uuid --format=csv,noheader): what check-gpu.sh allows a pod.
chosen_uuids() {
  awk -F', *' -v chosen="$(gpu_ids | paste -sd,)" '
    BEGIN { n = split(chosen, c, ","); for (i = 1; i <= n; i++) want[c[i]] = 1 }
    ("all" in want || $1 in want || $2 in want) { print $2 }'
}

# The kind cluster's config, into $2: cluster.yaml with the ports, and with $1 = 1 the GPUs'
# mounts (gpu/mounts.yaml) for the node: a request for each GPU that $GPUS names, as NVIDIA's
# runtime reads one from a mount, and NVIDIA's tools. With AUDIOCOOL_KIND_NODE_DATA, a folder
# on a disk with room, the node's containerd (its images) and the volumes of the cluster's
# local-path provisioner (the models) are kept there rather than with docker's data; the folders
# are made if they aren't there.
cluster_config() {
  local gpu="$1" out="$2" mounts=() id
  sed -e "s/APP_PORT/$APP_PORT/" -e "s/KEYCLOAK_PORT/$KEYCLOAK_PORT/" "$KIND_DIR/cluster.yaml" > "$out"
  if [ "$gpu" = 1 ]; then
    local ids devices=""
    ids="$(gpu_ids)" || return 1
    for id in $ids; do
      devices+="      - {hostPath: /dev/null, containerPath: /var/run/nvidia-container-devices/$id}"$'\n'
    done
    sed -e "s|KIND_DIR|$KIND_DIR|" "$KIND_DIR/gpu/mounts.yaml" \
      | awk -v devices="$devices" '/# GPU_DEVICES/ { printf "%s", devices; next } { print }' > "$out.mounts"
    mounts+=("$out.mounts")
  fi
  if [ -n "${AUDIOCOOL_KIND_NODE_DATA:-}" ]; then
    case "$AUDIOCOOL_KIND_NODE_DATA" in /*) ;; *) echo "AUDIOCOOL_KIND_NODE_DATA must be an absolute path" >&2; return 1 ;; esac
    mkdir -p "$AUDIOCOOL_KIND_NODE_DATA/containerd" "$AUDIOCOOL_KIND_NODE_DATA/local-path"
    printf '%s\n' "$CLUSTER" > "$AUDIOCOOL_KIND_NODE_DATA/$NODE_DATA_OWNER"
    {
      [ "$gpu" = 1 ] || echo "    extraMounts:"
      echo "      # (AUDIOCOOL_KIND_NODE_DATA) The node's images and the cluster's volumes, on a disk with room."
      echo "      - {hostPath: $AUDIOCOOL_KIND_NODE_DATA/containerd, containerPath: /var/lib/containerd}"
      echo "      - {hostPath: $AUDIOCOOL_KIND_NODE_DATA/local-path, containerPath: /var/local-path-provisioner}"
    } > "$out.data"
    mounts+=("$out.data")
  fi
  if [ ${#mounts[@]} -gt 0 ]; then
    cat "${mounts[@]}" > "$out.mounts.all"
    awk -v mounts="$out.mounts.all" '/# GPU_MOUNTS/ { while ((getline line < mounts) > 0) print line; next } { print }' "$out" > "$out.part"
    mv "$out.part" "$out"
    rm -f "$out.mounts" "$out.data" "$out.mounts.all"
  fi
}

# NVIDIA's device plugin's manifest ($1, as released) into $2: its image by digest, run with the
# GPUs' RuntimeClass (which gives it their management library), asking for every GPU. Stops if
# the manifest isn't as expected.
pin_device_plugin() {
  sed -e "s|image: nvcr.io/nvidia/k8s-device-plugin:v[0-9.]*$|image: $DEVICE_PLUGIN_IMAGE|" \
      -e "s|^      priorityClassName: \"system-node-critical\"$|&\n      runtimeClassName: $GPU_RUNTIME_CLASS|" \
      -e "s|^        env: \[\]$|        env: [{name: NVIDIA_VISIBLE_DEVICES, value: all}]|" "$1" > "$2"
  local want
  for want in "image: $DEVICE_PLUGIN_IMAGE" "runtimeClassName: $GPU_RUNTIME_CLASS" "name: NVIDIA_VISIBLE_DEVICES, value: all"; do
    grep -qF "$want" "$2" || { echo "The device plugin's manifest isn't as expected (no '$want' after pinning)." >&2; return 1; }
  done
}

# Stops unless docker is this account's own rootless daemon, and kind the pinned release.
require_docker() {
  local options
  if ! options="$(docker info --format '{{json .SecurityOptions}}' 2>/dev/null)"; then
    echo "No docker at $DOCKER_HOST: run deploy/kind/host-setup.sh first (it says what is missing)." >&2
    exit 1
  fi
  case "$options" in
    *rootless*) ;;
    *) echo "The docker at $DOCKER_HOST isn't a rootless daemon of this account's. Stopping." >&2; exit 1 ;;
  esac
  case "$("$KIND" version 2>/dev/null)" in
    "kind $KIND_VERSION "*) ;;
    *) echo "$KIND is not kind $KIND_VERSION, which the node image is made for: deploy/kind/host-setup.sh fetches it." >&2; exit 1 ;;
  esac
}

# Waits, for up to $1 seconds (180 unless given), until the ingress hands the app's address on to
# the proxy: until /healthz, which the proxy lets through to the server unsigned-in, is answered
# by something other than no answer, 502, 503 or 504. The rollouts being over isn't enough:
# ingress-nginx learns of the proxy's pod a few seconds after it is ready, and answers 503 for
# every request until then (on a busy machine, the first check.sh run of the kind cluster run of
# stage1e, started the moment up.sh ended, got 503 for every request from outside).
wait_entrance() {
  local seconds="${1:-180}" code="" t0=$SECONDS
  while :; do
    code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 --resolve "$APP_HOST:$APP_PORT:127.0.0.1" \
      "http://$APP_HOST:$APP_PORT/healthz" 2>/dev/null || true)"
    case "$code" in ""|000|502|503|504) ;; *) return 0 ;; esac
    if [ $((SECONDS - t0)) -ge "$seconds" ]; then
      echo "The ingress still answers ${code:-nothing} for http://$APP_HOST:$APP_PORT/healthz after $seconds s: kubectl -n ingress-nginx logs deploy/ingress-nginx-controller" >&2
      return 1
    fi
    sleep 1
  done
}

# The models volume's parts for up.sh: the chart's two small ones, then the summary model's
# (--summaries), Pandemonium's (--pandemonium) and the hybrid engine's (--hybrid) when asked for.
model_parts() {  # summaries pandemonium hybrid (each 0 or 1; hybrid 0 if not given)
  local parts=text-reader,voiceprint
  [ "$1" = 0 ] || parts+=,summaries
  [ "$2" = 0 ] || parts+=,pandemonium
  [ "${3:-0}" = 0 ] || parts+=,hybrid
  printf '%s\n' "$parts"
}

k() { require_cluster; kubectl --context "$CONTEXT" "$@"; }
h() { require_cluster; helm --kube-context "$CONTEXT" "$@"; }
