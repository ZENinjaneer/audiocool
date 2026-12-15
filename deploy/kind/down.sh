#!/usr/bin/env bash
# Takes away what up.sh made: the kind cluster (its node container and the volumes in it) and its
# docker network. Nothing else on this machine's docker is touched. The state folder (the test
# realm's passwords, the kubeconfig) goes too, unless --keep-state. What host-setup.sh made stays:
# kind itself, and the GPUs' settings that this account's docker runs with (env.sh's
# DOCKER_GPU_DIR, outside the state folder).
#
# A kept instance's (AUDIOCOOL_KIND_KEEP, or the folder its node was made with) folders and its
# state folder are never touched here, --keep-state or not: up.sh makes the same instance again
# from them. To be rid of such an instance on purpose, down.sh, then delete both by hand (the
# chart README, "An instance people keep", says how).
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

# (Before the cluster goes: its node, or the config it was made from, says which folder it kept.)
kept="${AUDIOCOOL_KIND_KEEP:-$(made_keep)}"

if cluster_exists; then
  say "Deleting the kind cluster $CLUSTER"
  "$KIND" delete cluster --name "$CLUSTER" --kubeconfig "$KUBECONFIG"
else
  echo "No kind cluster called $CLUSTER."
fi
# The network kind made for it, by its name only, once nothing uses it.
if docker network inspect "$KIND_EXPERIMENTAL_DOCKER_NETWORK" >/dev/null 2>&1; then
  if [ "$(docker network inspect "$KIND_EXPERIMENTAL_DOCKER_NETWORK" -f '{{len .Containers}}')" = 0 ]; then
    docker network rm "$KIND_EXPERIMENTAL_DOCKER_NETWORK" >/dev/null && echo "Removed the docker network $KIND_EXPERIMENTAL_DOCKER_NETWORK."
  else
    echo "The docker network $KIND_EXPERIMENTAL_DOCKER_NETWORK still has containers; left alone."
  fi
fi
# The node's images and the cluster's volumes, if they were kept on another disk
# (AUDIOCOOL_KIND_NODE_DATA): emptied, so that the next cluster starts from the node image as a
# new one does. Their files belong to the node's and the pods' users, which only a container of
# this docker can remove (its root is this account; the others are this account's subordinate ids).
# Only a folder that up.sh made for this cluster (it names it there), and only once kind runs and
# has no such cluster and docker has no such node: the variable may be left over in the shell
# from another cluster, whose node is still running on it.
if [ -n "${AUDIOCOOL_KIND_NODE_DATA:-}" ] && [ -d "$AUDIOCOOL_KIND_NODE_DATA" ]; then
  owner="$(cat "$AUDIOCOOL_KIND_NODE_DATA/$NODE_DATA_OWNER" 2>/dev/null || true)"
  if ! "$KIND" get clusters >/dev/null 2>&1; then
    echo "kind ($KIND) can't be run, so whether a cluster still uses $AUDIOCOOL_KIND_NODE_DATA can't be told: left as it is." >&2
  elif cluster_exists || docker inspect "$CLUSTER-control-plane" >/dev/null 2>&1; then
    echo "The cluster $CLUSTER or its node is still there: $AUDIOCOOL_KIND_NODE_DATA left as it is." >&2
  elif [ "$owner" != "$CLUSTER" ]; then
    echo "$AUDIOCOOL_KIND_NODE_DATA is not $CLUSTER's (its $NODE_DATA_OWNER says '${owner:-nothing}'): left as it is." >&2
  else
    docker run --rm --name "$CLUSTER-clear" --entrypoint /bin/rm -v "$AUDIOCOOL_KIND_NODE_DATA:/data" "$NODE_IMAGE" -rf /data/containerd /data/local-path
    rm -f "$AUDIOCOOL_KIND_NODE_DATA/$NODE_DATA_OWNER"
    echo "Emptied $AUDIOCOOL_KIND_NODE_DATA (the node's images and the cluster's volumes)."
  fi
fi
if [ -n "$kept" ]; then
  echo "A kept instance: its folders in $kept and its state folder $STATE are left as they are (up.sh makes it again from them)."
elif [ "${1:-}" != "--keep-state" ] && [ -d "$STATE" ]; then
  rm -f "$STATE"/{kubeconfig,cluster.yaml,ingress-nginx.yaml,Corefile,realm.json,*-password,client-secret,cookie-secret,keycloak-admin}
  rm -f "$STATE"/nvidia-device-plugin.yml "$STATE"/nvidia-device-plugin.pinned.yml
  rm -rf "$STATE/copy-in"
  rmdir "$STATE" 2>/dev/null || true
fi
