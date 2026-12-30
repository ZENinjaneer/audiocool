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
# AudioCool's look for Keycloak's sign-in pages, the login theme "audiocool" (its settings, words,
# stylesheet and icon), which up.sh gives Keycloak's pod (theme_configmap, keycloak_manifest).
THEME_DIR="$REPO_DIR/deploy/keycloak/themes/audiocool"

IMAGE="${AUDIOCOOL_IMAGE:-audiocool-desktop:1.1.0-cpu}"
NAMESPACE=audiocool
RELEASE=audiocool

# The invented names it is opened by, and the ports on 127.0.0.1 they are published on.
APP_HOST=audiocool.audiocool.test
KEYCLOAK_HOST=keycloak.audiocool.test
APP_PORT="${AUDIOCOOL_KIND_APP_PORT:-28480}"
KEYCLOAK_PORT="${AUDIOCOOL_KIND_KEYCLOAK_PORT:-28481}"
# The realm was called demo before; a kept instance made then is renamed by rename-realm.sh,
# which moves every person's space to the issuer of the new name.
REALM=audiocool
ISSUER="http://$KEYCLOAK_HOST:$KEYCLOAK_PORT/realms/$REALM"
# Who may sign in to the realm besides the checks' invented people: logins.json (admin, with the
# password "password"), or a file of the same shape of one's own (fill-realm.py says what's in it).
LOGINS="${AUDIOCOOL_KIND_LOGINS:-$KIND_DIR/logins.json}"
# Sign-up (values.yaml's signup.*; login.sh signup and domains): the domains whose addresses may
# sign up on the sign-in page, separated by commas, each sign-up then waiting for an admin of
# AudioCool to let them in. A test cluster's realm takes the kind realm's own invented domain
# unless this names others; a kept instance's keeps the domains it has (none at first: nobody
# signs up there until login.sh domains add names one) unless this names some, which up.sh then
# puts in their place.
SIGNUP_DOMAINS="${AUDIOCOOL_KIND_SIGNUP_DOMAINS:-}"
TEST_SIGNUP_DOMAINS=audiocool.test
# Stops unless SIGNUP_DOMAINS names only domains login.sh signup takes (login.py's own check, which
# asks Keycloak nothing). up.sh runs it before it makes anything: refused at signup, the domains
# would leave a cluster half made, or an instance that rename-realm.sh stopped still stopped.
signup_domains_ok() {
  [ -n "$SIGNUP_DOMAINS" ] || return 0
  python3 -I "$KIND_DIR/login.py" --state "$STATE" --keycloak "http://$KEYCLOAK_HOST:$KEYCLOAK_PORT" --realm "$REALM" \
    signup --domains "$SIGNUP_DOMAINS" --check \
    || { echo "AUDIOCOOL_KIND_SIGNUP_DOMAINS ($SIGNUP_DOMAINS) names what sign-up can't take: domains such as example.com, separated by commas." >&2; return 1; }
}
# An instance people keep, rather than a test cluster: AUDIOCOOL_KIND_KEEP=/a/folder, chosen when
# the cluster is made. The library, the settings, the models and Keycloak's own data (its file
# database, every login and password in it) are then folders there (KEPT, below), which the
# node mounts and PersistentVolumes of fixed names point at, so that the cluster made again from
# the same folder, and the same state folder, is the same instance: every meeting, every setting
# and every login, under the same issuer and the same subjects. The realm is imported into
# Keycloak's database once, and what is changed in it afterwards stays. Such a cluster has no
# logins file (no login with a known password): login.sh makes each login, with a one-time
# password. down.sh leaves the folder and the state folder as they are.
KEEP="${AUDIOCOOL_KIND_KEEP:-}"
KEEP_MOUNT=/audiocool-kept
# The kept folders: each one's PersistentVolume is audiocool-kept-<name>, bound to the claim
# named here in its namespace, of the owner (uid:gid) and mode it is made with in the node, if it
# isn't there (the server's pods run as 10001, the chart's podSecurityContext; Keycloak as 1000,
# keycloak.yaml). The sizes are what the claims ask for; a hostPath volume isn't held to them.
KEPT="library settings models keycloak"
kept_claim() {  # NAME: "namespace claim size owner mode"
  case "$1" in
    library) echo "$NAMESPACE $RELEASE-kept-library 200Gi 10001:10001 0750" ;;
    settings) echo "$NAMESPACE $RELEASE-kept-settings 1Gi 10001:10001 0750" ;;
    models) echo "$NAMESPACE $RELEASE-kept-models 200Gi 10001:10001 0750" ;;
    keycloak) echo "keycloak keycloak-data 1Gi 1000:0 0700" ;;
    *) return 1 ;;
  esac
}
# The secrets of the state folder an instance needs to come back as itself: the proxy's client
# secret (which Keycloak's database holds too) and cookie secret, Keycloak's admin password (its
# database's), and the checks' people's passwords.
KEPT_SECRETS="client-secret cookie-secret keycloak-admin ada-password grace-password mallory-password"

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
  if [ -n "$KEEP" ]; then
    kept_folder_ok || return 1
    (umask 077; mkdir -p "$KEEP")
    {
      [ ${#mounts[@]} -gt 0 ] || echo "    extraMounts:"
      echo "      # (AUDIOCOOL_KIND_KEEP) The kept folders: the library, the settings, the models, Keycloak's data."
      echo "      - {hostPath: $KEEP, containerPath: $KEEP_MOUNT}"
    } > "$out.keep"
    mounts+=("$out.keep")
  fi
  if [ ${#mounts[@]} -gt 0 ]; then
    cat "${mounts[@]}" > "$out.mounts.all"
    awk -v mounts="$out.mounts.all" '/# GPU_MOUNTS/ { while ((getline line < mounts) > 0) print line; next } { print }' "$out" > "$out.part"
    mv "$out.part" "$out"
    rm -f "$out.mounts" "$out.data" "$out.keep" "$out.mounts.all"
  fi
}

# ---- An instance people keep (AUDIOCOOL_KIND_KEEP) ----

# The kept folder the cluster's node was made with, if any: from the node's own mounts, or where
# the node can't be looked at, from the config it was made from ($STATE/cluster.yaml).
made_keep() {
  local found
  found="$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "'"$KEEP_MOUNT"'"}}{{println .Source}}{{end}}{{end}}' \
    "$CLUSTER-control-plane" 2>/dev/null | grep '^/' || true)"
  if [ -z "$found" ] && [ -f "$STATE/cluster.yaml" ]; then
    found="$(sed -n "s|.*{hostPath: \(/[^,]*\), containerPath: $KEEP_MOUNT}.*|\1|p" "$STATE/cluster.yaml")"
  fi
  head -1 <<<"$found"
}

# Settles KEEP for a script about to work on the cluster: AUDIOCOOL_KIND_KEEP, or the folder the
# cluster was made with, so that a run that doesn't name it can't install the chart onto new,
# empty volumes. A node's mounts can't be changed, so another folder than its own, or one for a
# cluster made without, is refused. A kept instance has no logins file (LOGINS is emptied): every
# login is made by login.sh, with a one-time password.
resolve_keep() {
  local made node=0
  made="$(made_keep)"
  docker inspect "$CLUSTER-control-plane" >/dev/null 2>&1 && node=1
  if [ -z "$KEEP" ]; then
    KEEP="$made"
  elif [ -n "$made" ] && [ "$made" != "$KEEP" ]; then
    echo "The cluster $CLUSTER was made with the kept folder $made, not $KEEP: a node's mounts can't be changed. Leave AUDIOCOOL_KIND_KEEP unset (or the same)." >&2
    return 1
  elif [ -z "$made" ] && [ $node = 1 ]; then
    echo "The cluster $CLUSTER was made without a kept folder, and a node's mounts can't be changed: down.sh, then up.sh with AUDIOCOOL_KIND_KEEP (a test cluster's volumes don't move into it)." >&2
    return 1
  fi
  if [ -n "$KEEP" ]; then
    if [ -n "${AUDIOCOOL_KIND_LOGINS:-}" ]; then
      echo "A kept instance (AUDIOCOOL_KIND_KEEP) takes no logins file, whose passwords are known: make each login with deploy/kind/login.sh add NAME [--admin]." >&2
      return 1
    fi
    LOGINS=""
  fi
}

# Stops unless the kept folder may be this cluster's: a plain absolute path, and not a folder
# another cluster uses or was made from (two Keycloaks on one database, or two servers on one
# library, would spoil both), nor one made under another issuer (each person's space is keyed by
# the issuer and their subject: under another, nobody would find theirs) than ISSUER or the one
# given ($1: up.sh --check, run by rename-realm.sh before the move, names the realm's old issuer,
# which the folder is under until then). Once a cluster has been made from it, the state folder's
# secrets must be there too: Keycloak's database holds the proxy's client secret and the admin's
# password, and new ones wouldn't match it.
kept_folder_ok() {
  local owner issuer name missing="" renaming_from="${1:-}"
  [[ "$KEEP" =~ ^/[A-Za-z0-9._/-]+$ ]] || { echo "AUDIOCOOL_KIND_KEEP must be an absolute path of letters, digits and ._-/ ($KEEP)" >&2; return 1; }
  # (down.sh empties the node's own data, its images and a test cluster's volumes: never the kept folder's place.)
  if [ -n "${AUDIOCOOL_KIND_NODE_DATA:-}" ]; then
    case "$KEEP/" in "${AUDIOCOOL_KIND_NODE_DATA%/}"/*)
      echo "AUDIOCOOL_KIND_KEEP ($KEEP) is inside AUDIOCOOL_KIND_NODE_DATA, which down.sh empties: give it a folder of its own." >&2
      return 1 ;;
    esac
  fi
  owner="$(cat "$KEEP/$NODE_DATA_OWNER" 2>/dev/null || true)"
  if [ -n "$owner" ] && [ "$owner" != "$CLUSTER" ]; then
    echo "$KEEP is the kept folder of the cluster $owner (its $NODE_DATA_OWNER), not of $CLUSTER: left alone." >&2
    return 1
  fi
  issuer="$(cat "$KEEP/issuer" 2>/dev/null || true)"
  if [ -n "$issuer" ] && [ "$issuer" != "$ISSUER" ] && [ "$issuer" != "$renaming_from" ]; then
    if [ "${issuer%/realms/*}" = "${ISSUER%/realms/*}" ]; then
      # (Only the realm's name differs: one made when the realm was called something else.)
      echo "$KEEP was made under the realm ${issuer##*/realms/} ($issuer), and the realm is called $REALM now: every person's space is keyed by the issuer. deploy/kind/rename-realm.sh renames the kept instance's realm and moves every space to the new issuer (docs/deploy/operations.md, \"Rename the realm\")." >&2
    else
      echo "$KEEP was made under the issuer $issuer, not $ISSUER: every person's space is keyed by it. Use the Keycloak port it was made with." >&2
    fi
    return 1
  fi
  if [ -n "$issuer" ]; then
    for name in $KEPT_SECRETS; do [ -s "$STATE/$name" ] || missing+=" $name"; done
    if [ -n "$missing" ]; then
      echo "$KEEP has been a cluster's, but the state folder $STATE lacks$missing: put back the state folder it was made with (Keycloak's database holds the same secrets). Stopping before anything is made." >&2
      return 1
    fi
  fi
}

# Writes down whose the kept folder is and under which issuer (kept_folder_ok checks both).
claim_kept() {
  printf '%s\n' "$CLUSTER" > "$KEEP/$NODE_DATA_OWNER"
  printf '%s\n' "$ISSUER" > "$KEEP/issuer"
}

# The PersistentVolumes of the kept folders, each bound to its claim alone, and the claims, on
# stdout. Retained: a claim deleted leaves its folder as it is. type Directory: a folder that
# isn't there is an error the pod reports, never an empty one made in its place.
kept_volumes() {
  local name ns claim size _
  for name in $KEPT; do
    read -r ns claim size _ <<<"$(kept_claim "$name")"
    cat <<EOF
---
apiVersion: v1
kind: PersistentVolume
metadata:
  name: audiocool-kept-$name
  labels: {audiocool.test/kept: "$name"}
spec:
  capacity: {storage: $size}
  accessModes: [ReadWriteOnce]
  persistentVolumeReclaimPolicy: Retain
  storageClassName: audiocool-kept
  claimRef: {namespace: $ns, name: $claim}
  hostPath: {path: $KEEP_MOUNT/$name, type: Directory}
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: $claim
  namespace: $ns
  labels: {audiocool.test/kept: "$name"}
spec:
  accessModes: [ReadWriteOnce]
  storageClassName: audiocool-kept
  volumeName: audiocool-kept-$name
  resources: {requests: {storage: $size}}
EOF
  done
}

# The theme's files (THEME_DIR), by their paths in its folder, one a line, in a fixed order. A
# ConfigMap's keys can't hold a "/": each file is kept under its path with "__" for every "/"
# (theme_configmap) and mounted at its path again (keycloak_manifest), so a name is letters,
# digits, ".", "-" and "_", starting with a letter or digit, and no path has "__" in it, which
# keeps every path's key its own. Stops, naming the file, at one that isn't so, and where the
# folder has no login theme.
theme_files() {
  if [ ! -f "$THEME_DIR/login/theme.properties" ]; then
    echo "No login theme at $THEME_DIR (login/theme.properties)." >&2
    return 1
  fi
  local f
  (cd "$THEME_DIR" && find . -type f | sed 's|^\./||' | LC_ALL=C sort) | while IFS= read -r f; do
    if ! [[ "$f" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)*$ ]] || [[ "$f" == *__* ]]; then
      echo "The theme's file $THEME_DIR/$f can't go in Keycloak's ConfigMap: a name is letters, digits, '.', '-' and '_', starting with a letter or digit, and no '__'." >&2
      return 1
    fi
    echo "$f"
  done
}

# The theme's sum (16 hex digits), of its files' paths and contents. In the pod's annotations, it
# starts Keycloak again when the theme has changed and leaves it be when it hasn't: Keycloak reads
# a theme once, as a kept instance's (in production mode) caches what it read for good.
theme_sum() {
  local files
  files="$(theme_files)" || return 1
  # (Unquoted: theme_files lets no space, quote or wildcard into a path.)
  (cd "$THEME_DIR" && sha256sum $files) | sha256sum | cut -c1-16
}

# The ConfigMap of the theme's files, keycloak-theme in the namespace keycloak, on stdout for
# kubectl apply: each file under its path with "__" for every "/" (theme_files).
theme_configmap() {
  local files f args=()
  files="$(theme_files)" || return 1
  for f in $files; do args+=("--from-file=${f//\//__}=$THEME_DIR/$f"); done
  k -n keycloak create configmap keycloak-theme "${args[@]}" --dry-run=client -o yaml
}

# Keycloak's Deployment (keycloak.yaml) as up.sh applies it, on stdout: $1 the realm's sum. A test
# cluster's runs in development mode with its data in the pod; a kept instance's runs in
# production mode (plain http inside the cluster, as the test realm is), its file database on
# the kept folder's volume. Either way with the theme (theme_configmap) in its themes folder,
# each file at its path, and the theme's sum.
keycloak_manifest() {
  local mode=start-dev data="emptyDir: {}" kept_args="" files f items="" sum
  if [ -n "$KEEP" ]; then
    mode=start data="persistentVolumeClaim: {claimName: keycloak-data}"
    kept_args='            - --http-enabled=true\n            - --db=dev-file\n            - --cache=local'
  fi
  files="$(theme_files)" || return 1
  sum="$(theme_sum)" || return 1
  for f in $files; do items="$items${items:+\n}              - {key: ${f//\//__}, path: $f}"; done
  sed -e "s|KEYCLOAK_IMAGE|$KEYCLOAK_IMAGE|" -e "s|ISSUER_BASE|http://$KEYCLOAK_HOST:$KEYCLOAK_PORT|" \
      -e "s|KEYCLOAK_PORT|$KEYCLOAK_PORT|" -e "s|REALM_SUM|$1|" -e "s|THEME_SUM|$sum|" -e "s|KEYCLOAK_MODE|$mode|" \
      -e "s|KEYCLOAK_DATA|$data|" -e "s|^ *# KEYCLOAK_KEPT_ARGS\$|$kept_args|" -e "s|^ *# KEYCLOAK_THEME_ITEMS\$|$items|" \
      -e '/^$/d' "$KIND_DIR/keycloak.yaml"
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

# ---- A package for a network without the internet (deploy/airgap) ----
#
# With AUDIOCOOL_KIND_PACKAGE naming a package's folder, the scripts reach out for nothing: kind,
# kubectl and helm are its tools/, the manifests up.sh would fetch are its manifests/ (checked
# against the same pins), every image comes from its images/, and the models from its models/
# (carry-bundle.sh). An image saved by docker loses the digest it was pulled by, so each image
# is run by the name its archive holds (or by its ID where it holds none), and what is loaded is
# checked against the ID images/images.tsv records for it: the digest of the image's
# configuration, which names each of its layers by the digest of its content.
PACKAGE="${AUDIOCOOL_KIND_PACKAGE:-}"
if [ -n "$PACKAGE" ]; then
  PACKAGE="$(cd "$PACKAGE" 2>/dev/null && pwd)" || { echo "AUDIOCOOL_KIND_PACKAGE=$AUDIOCOOL_KIND_PACKAGE: no such folder" >&2; exit 1; }
  [ -f "$PACKAGE/images/images.tsv" ] || { echo "AUDIOCOOL_KIND_PACKAGE=$PACKAGE has no images/images.tsv: is it the package's folder?" >&2; exit 1; }
  export PATH="$PACKAGE/tools:$PATH"
  case "$KIND" in kind|"$STATE/bin/kind") KIND="$PACKAGE/tools/kind" ;; esac
fi

# The row of images.tsv (file, pinned, name, id, use, ...) whose column $1 is $2, its fields
# separated by spaces.
package_row() {
  awk -F'\t' -v col="$1" -v want="$2" '!/^#/ && $col == want { print $1, $2, $3, $4, $5; found = 1; exit } END { exit !found }' \
    "$PACKAGE/images/images.tsv"
}

# The name an image that env.sh or a manifest pins ($1) is run by from the package: the name its
# archive holds, or its ID where it holds none.
package_image() {
  local file pinned name id use
  read -r file pinned name id use < <(package_row 2 "$1") || { echo "The package has no image for $1 (images/images.tsv)" >&2; return 1; }
  if [ "$name" != - ]; then printf '%s\n' "$name"; else printf '%s\n' "$id"; fi
}

# The package's server image without a GPU ($1 = cpu) or with one (cuda).
package_server_image() {
  local file pinned name id use
  read -r file pinned name id use < <(package_row 5 "server-$1") || { echo "The package has no server image for $1" >&2; return 1; }
  printf '%s\n' "$name"
}

if [ -n "$PACKAGE" ]; then
  NODE_IMAGE="$(package_image "$NODE_IMAGE")"
  DEVICE_PLUGIN_IMAGE="$(package_image "$DEVICE_PLUGIN_IMAGE")"
  HELLO_IMAGE="$(package_image "$HELLO_IMAGE")"
  GPU_TEST_IMAGE="$(package_image "$GPU_TEST_IMAGE")"
  KEYCLOAK_IMAGE="$(package_image "$KEYCLOAK_IMAGE")"
  [ -n "${AUDIOCOOL_IMAGE:-}" ] || IMAGE="$(package_server_image cpu)"
  PACKAGE_CUDA_IMAGE="$(package_server_image cuda)"
fi

# A manifest that up.sh fetches ($1, its address) into $2: from the package where there is one
# (manifests/manifests.tsv says which file is which), from the internet where there isn't.
fetch_manifest() {
  if [ -z "$PACKAGE" ]; then
    curl -fsSL --max-time 60 -o "$2" "$1"
    return
  fi
  local file
  file="$(awk -F'\t' -v url="$1" '!/^#/ && $2 == url { print $1; exit }' "$PACKAGE/manifests/manifests.tsv" 2>/dev/null)"
  [ -n "$file" ] && [ -f "$PACKAGE/manifests/$file" ] || { echo "The package has no copy of $1 (manifests/manifests.tsv)" >&2; return 1; }
  cp "$PACKAGE/manifests/$file" "$2"
}

# With a package, a manifest as released ($1) made to name its images as the package's archives
# hold them (in place), each of which must be one of the package's; then its path, to apply.
# Without one, just its path.
package_manifest() {
  [ -n "$PACKAGE" ] || { printf '%s\n' "$1"; return; }
  local file pinned name id use rest args=() ref missing=""
  while IFS=$'\t' read -r file pinned name id use rest; do
    case "$file" in '#'*|"") continue ;; esac
    [ "$name" != - ] || continue
    args+=(-e "s|^\([[:space:]-]*image:[[:space:]]*\)\"\{0,1\}${pinned//./\\.}\"\{0,1\}[[:space:]]*\$|\1$name|")
  done < "$PACKAGE/images/images.tsv"
  sed "${args[@]}" "$1" > "$1.package" && mv "$1.package" "$1"
  for ref in $(sed -n 's|^[[:space:]-]*image:[[:space:]]*"\{0,1\}\([^"[:space:]]*\)"\{0,1\}[[:space:]]*$|\1|p' "$1" | sort -u); do
    package_row 3 "$ref" >/dev/null || missing+=" $ref"
  done
  [ -z "$missing" ] || { echo "$1 names images the package hasn't:$missing" >&2; return 1; }
  printf '%s\n' "$1"
}

# docker on this machine gets an image of the package's ($1, a name or an ID as env.sh gives it)
# from its archive, unless it has that very image under that name already; stops unless it then
# has it. An image the package hasn't (one built here, say) is left to docker as it is.
package_docker_load() {
  local file pinned name id use
  read -r file pinned name id use < <(package_row 3 "$1" || package_row 4 "$1") || return 0
  if [ "$(docker image inspect -f '{{.Id}}' "$1" 2>/dev/null)" != "$id" ]; then
    say "Image $1 from the package (images/$file)"
    docker load -i "$PACKAGE/images/$file" >/dev/null
  fi
  [ "$(docker image inspect -f '{{.Id}}' "$1" 2>/dev/null)" = "$id" ] \
    || { echo "docker's $1 isn't the package's ($id) after loading images/$file" >&2; return 1; }
}

# The ID the cluster's node has for an image ($1, by name), if it has it.
node_image_id() {
  docker exec "$CLUSTER-control-plane" crictl inspecti -o json "$1" 2>/dev/null \
    | sed -n 's|^ *"id": *"\(sha256:[0-9a-f]\{64\}\)".*|\1|p' | head -1
}

# The cluster's node gets each of the package's images that $1 uses (node: the cluster's; node-gpu:
# with the GPUs) from its archive, unless it has that very image already; stops unless it then has it.
package_node_images() {
  local file pinned name id use rest
  while IFS=$'\t' read -r file pinned name id use rest; do
    case "$file" in '#'*|"") continue ;; esac
    [ "$use" = "$1" ] || continue
    if [ "$(node_image_id "$name")" != "$id" ]; then
      echo "$name from the package (images/$file)"
      "$KIND" load image-archive "$PACKAGE/images/$file" --name "$CLUSTER"
    fi
    # The runtime's image list catches up with an import a moment after it (up to a minute here).
    local tries=0
    until [ "$(node_image_id "$name")" = "$id" ]; do
      tries=$((tries + 1))
      [ $tries -lt "${PACKAGE_LOAD_WAIT:-60}" ] || { echo "The node's $name isn't the package's ($id) after loading images/$file" >&2; return 1; }
      sleep 1
    done
  done < "$PACKAGE/images/images.tsv"
}
