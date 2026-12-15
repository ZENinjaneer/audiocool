#!/usr/bin/env bash
# Once on this machine, before up.sh: this account's own rootless docker, its GPUs, and kind.
#
#   deploy/kind/host-setup.sh            check, then set up and try it
#   deploy/kind/host-setup.sh --check    only say what is there and what is missing
#   deploy/kind/host-setup.sh --no-gpu   leave the GPUs out
#   deploy/kind/host-setup.sh --free-gb N   want N GB free under the home folder, not 100
#
# It first checks what only an administrator can give (the account's ranges in /etc/subuid and
# /etc/subgid, cgroup controllers delegated to the account, the kernel modules kind needs) and
# stops, saying exactly what is missing, if anything is. It never runs sudo. Then:
#   - kind, the release env.sh pins, checked by SHA-256, into the state folder;
#   - rootless docker for this account (dockerd-rootless-setuptool.sh install), with rootlesskit's
#     gvisor-tap-vsock network as other accounts here run it, its data under this account's home
#     (~/.local/share/docker), its socket in $XDG_RUNTIME_DIR: nobody else's docker is touched;
#   - the GPUs for that docker: a CDI spec of them (nvidia-ctk cdi generate), and the NVIDIA
#     Container Runtime as its default runtime, with settings of this account's own
#     (gpu/host-runtime.toml): /etc/nvidia-container-runtime is not changed;
#   - and then tries it: docker run hello-world, and a container that lists the GPUs.
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

# What docker's data wants under the home folder: room for both images, the node and the models
# with the GPUs' (the cuda image and the summary model are most of it). A cluster without them
# needs much less, and --free-gb says how much to want instead.
only_check=0 gpu=1 free_wanted=100
while [ $# -gt 0 ]; do
  case "$1" in
    --check) only_check=1; shift ;;
    --no-gpu) gpu=0; shift ;;
    --free-gb)
      case "${2:-}" in ""|*[!0-9]*) echo "--free-gb wants a number of GB" >&2; exit 2 ;; *) free_wanted="$2"; shift 2 ;; esac ;;
    *) echo "unknown argument $1" >&2; exit 2 ;;
  esac
done

me="$(id -un)" uid="$(id -u)"
missing=() warnings=()
need() { missing+=("$1"); }
ok() { echo "ok   $*"; }

say "What this machine has (nothing is changed yet)"
[ "$uid" != 0 ] || { echo "Run it as the account that is to have the cluster, not as root." >&2; exit 1; }

# Subordinate ids: rootless docker maps a container's users onto them, and kind's node needs 65536.
range_of() {  # the account's line of /etc/subuid or /etc/subgid: start and count
  awk -F: -v me="$me" -v uid="$uid" '($1 == me || $1 == uid) { print $2, $3; exit }' "$1" 2>/dev/null
}
free_start() {  # the next free start, past every range, in steps of 100000 as the others are
  awk -F: 'BEGIN { end = 100000 } { if ($2 + $3 > end) end = $2 + $3 } END { print int((end + 99999) / 100000) * 100000 }' "$1"
}
# (AUDIOCOOL_SUBUID and AUDIOCOOL_SUBGID stand in for the two files in the tests.)
for file in "${AUDIOCOOL_SUBUID:-/etc/subuid}" "${AUDIOCOOL_SUBGID:-/etc/subgid}"; do
  read -r start count <<<"$(range_of "$file")" || true
  if [ -z "${start:-}" ]; then
    need "$file has no line for $me. As root: echo '$me:$(free_start "$file"):90100' >> $file   (65536 ids at least; none of anybody else's)"
  elif [ "$count" -lt 65536 ]; then
    need "$file gives $me $count ids from $start: kind's node needs 65536 at least"
  else
    overlap="$(awk -F: -v me="$me" -v uid="$uid" -v s="$start" -v c="$count" '($1 != me && $1 != uid && $2 < s + c && s < $2 + $3) { print $1 }' "$file")"
    [ -z "$overlap" ] && ok "$file: $me has ids $start to $((start + count - 1))" || need "$file: $me's ids overlap those of $overlap"
  fi
  unset start count
done
for tool in newuidmap newgidmap; do
  path="$(command -v "$tool" || true)"
  [ -n "$path" ] && [ -u "$path" ] && ok "$tool is setuid" || need "$tool missing or not setuid (the uidmap package)"
done

# systemd for the account: rootless docker runs as its user service.
if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -d "$XDG_RUNTIME_DIR" ] && systemctl --user show-environment >/dev/null 2>&1; then
  ok "systemd --user runs for $me ($XDG_RUNTIME_DIR)"
else
  need "no systemd --user session for $me (log in over ssh or a console, not su; XDG_RUNTIME_DIR must be set)"
fi
if [ "$(loginctl show-user "$me" -p Linger --value 2>/dev/null)" = yes ]; then
  ok "lingering is on: docker keeps running when $me logs out"
else
  warnings+=("lingering is off: this account's docker (and the cluster) stop when its last session ends. host-setup tries 'loginctl enable-linger'; if that is refused, as root: loginctl enable-linger $me")
fi

# cgroup v2 with controllers delegated to the account, which kind's node needs for its pods' limits.
if [ "$(stat -fc %T /sys/fs/cgroup)" = cgroup2fs ]; then
  ok "cgroup v2"
  delegated="$(cat "/sys/fs/cgroup/user.slice/user-$uid.slice/user@$uid.service/cgroup.controllers" 2>/dev/null || true)"
  undelegated=""
  for c in cpu cpuset io memory pids; do
    case " $delegated " in *" $c "*) ;; *) undelegated="$undelegated $c" ;; esac
  done
  if [ -z "$undelegated" ]; then
    ok "cgroup controllers delegated to $me: $delegated"
  else
    need "the cgroup controllers$undelegated aren't delegated to $me's systemd. As root: mkdir -p /etc/systemd/system/user@.service.d && printf '[Service]\\nDelegate=cpu cpuset io memory pids\\n' > /etc/systemd/system/user@.service.d/delegate.conf && systemctl daemon-reload (then log in again)"
  fi
else
  need "cgroup v1: kind with rootless docker needs cgroup v2"
fi

# Kernel: user namespaces, and the iptables modules kind's node can't load itself when rootless.
[ "$(cat /proc/sys/user/max_user_namespaces 2>/dev/null || echo 0)" -gt 0 ] && ok "user namespaces" || need "user namespaces are off (user.max_user_namespaces)"
[ ! -e /proc/sys/kernel/unprivileged_userns_clone ] || [ "$(cat /proc/sys/kernel/unprivileged_userns_clone)" = 1 ] || need "kernel.unprivileged_userns_clone is 0"
for m in ip_tables ip6_tables iptable_nat ip6table_nat; do
  grep -q "^$m " /proc/modules && ok "module $m" || need "the kernel module $m isn't loaded. As root: modprobe $m && echo $m >> /etc/modules-load.d/iptables.conf"
done

# Programs.
for tool in dockerd-rootless-setuptool.sh rootlesskit dockerd docker kubectl helm curl openssl sha256sum awk python3; do
  command -v "$tool" >/dev/null && ok "$tool" || need "$tool is not installed"
done
case "$(rootlesskit --help 2>&1 || true)" in
  *gvisor-tap-vsock*) ok "rootlesskit has gvisor-tap-vsock" ;;
  *) need "rootlesskit without gvisor-tap-vsock (rootlesskit 2.3 or later)" ;;
esac

# Where docker's data goes: this account's home, on a local file system with room.
data="$HOME/.local/share/docker"
fs="$(stat -fc %T "$HOME")"
case "$fs" in nfs*|cifs|smb*|fuse*) need "$HOME is on $fs: docker's data needs a local file system (overlay)" ;; *) ok "docker's data will be in $data ($fs)" ;; esac
free_gb="$(df -BG --output=avail "$HOME" | tail -1 | tr -dc 0-9)"
[ "$free_gb" -ge "$free_wanted" ] && ok "$free_gb GB free under $HOME (wanted: $free_wanted)" \
  || need "only $free_gb GB free under $HOME: the images, the node and the models want $free_wanted GB (with fewer of them, --free-gb N wants N)"

if [ $gpu = 1 ]; then
  if nvidia-smi -L >/dev/null 2>&1; then
    ok "GPUs: $(nvidia-smi --query-gpu=name,driver_version --format=csv,noheader | sort | uniq -c | sed 's/^ *//' | paste -sd ';')"
  else
    need "nvidia-smi lists no GPU (or use --no-gpu)"
  fi
  for f in /usr/bin/nvidia-container-runtime /usr/bin/nvidia-ctk /usr/bin/nvidia-cdi-hook; do
    [ -x "$f" ] && ok "$f" || need "$f is missing: the NVIDIA Container Toolkit (nvidia-container-toolkit-base)"
  done
  for dev in /dev/nvidiactl /dev/nvidia-uvm; do
    [ -r "$dev" ] && [ -w "$dev" ] && ok "$dev is open to $me" || need "$dev isn't readable and writable by $me"
  done
fi

if [ ${#warnings[@]} -gt 0 ]; then
  printf 'note %s\n' "${warnings[@]}"
fi
if [ ${#missing[@]} -gt 0 ]; then
  say "Missing (for an administrator, or to install), so nothing was set up"
  printf -- '- %s\n' "${missing[@]}"
  exit 1
fi
[ $only_check = 0 ] || { say "Everything is there: deploy/kind/host-setup.sh (without --check) sets it up"; exit 0; }

say "kind $KIND_VERSION"
mkdir -p "$STATE/bin"
chmod 700 "$STATE"
if ! "$STATE/bin/kind" version 2>/dev/null | grep -q "^kind $KIND_VERSION "; then
  # (From the package's tools/ where there is one, AUDIOCOOL_KIND_PACKAGE: the same file.)
  if [ -n "$PACKAGE" ]; then cp "$PACKAGE/tools/kind" "$STATE/bin/kind.part"
  else curl -fsSL --max-time 300 -o "$STATE/bin/kind.part" "$KIND_URL"; fi
  echo "$KIND_SHA256  $STATE/bin/kind.part" | sha256sum -c --quiet
  chmod 755 "$STATE/bin/kind.part"
  mv "$STATE/bin/kind.part" "$STATE/bin/kind"
fi
ok "$("$STATE/bin/kind" version) in $STATE/bin (env.sh uses it)"

if [ "$(loginctl show-user "$me" -p Linger --value 2>/dev/null)" != yes ]; then
  loginctl enable-linger "$me" 2>/dev/null && ok "lingering turned on" || echo "note lingering is still off (as root: loginctl enable-linger $me)"
fi

say "Rootless docker for $me"
unit="$HOME/.config/systemd/user/docker.service"
if [ ! -f "$unit" ]; then
  DOCKERD_ROOTLESS_ROOTLESSKIT_NET=gvisor-tap-vsock dockerd-rootless-setuptool.sh install
fi
# rootlesskit's network as the other accounts here run it (gvisor-tap-vsock, the builtin port driver).
mkdir -p "$unit.d"
cat > "$unit.d/audiocool.conf" <<'EOF'
# (deploy/kind/host-setup.sh) rootlesskit's network, as other accounts on this machine have it.
[Service]
Environment=DOCKERD_ROOTLESS_ROOTLESSKIT_NET=gvisor-tap-vsock
Environment=DOCKERD_ROOTLESS_ROOTLESSKIT_PORT_DRIVER=builtin
EOF

daemon_json="$HOME/.config/docker/daemon.json"
mkdir -p "$(dirname "$daemon_json")"
if [ $gpu = 1 ]; then
  say "The GPUs, for this account's docker"
  # In a folder of its own (env.sh's DOCKER_GPU_DIR), not a cluster's state folder: docker starts
  # every container with this runtime, so nothing that takes a cluster away may take it too.
  mkdir -p "$DOCKER_GPU_DIR/cdi"
  nvidia-ctk --quiet cdi generate --output="$DOCKER_GPU_DIR/cdi/nvidia.yaml"
  ok "CDI spec: $(nvidia-ctk --quiet cdi list --spec-dir "$DOCKER_GPU_DIR/cdi" 2>/dev/null | paste -sd ' ')"
  sed "s|CDI_DIR|$DOCKER_GPU_DIR/cdi|" "$KIND_DIR/gpu/host-runtime.toml" > "$DOCKER_GPU_DIR/config.toml"
  cat > "$DOCKER_GPU_DIR/nvidia-container-runtime" <<EOF
#!/bin/sh
# (deploy/kind/host-setup.sh) The NVIDIA Container Runtime, with this account's settings.
NVIDIA_CTK_CONFIG_FILE_PATH='$DOCKER_GPU_DIR/config.toml' exec /usr/bin/nvidia-container-runtime "\$@"
EOF
  chmod 755 "$DOCKER_GPU_DIR/nvidia-container-runtime"
fi
# daemon.json: what is there is kept; the runtime, CDI and the default runtime are set (or, with
# --no-gpu, the runtime this script set is taken out again).
python3 - "$daemon_json" "$gpu" "$DOCKER_GPU_DIR" <<'EOF'
import json, sys
from pathlib import Path
path, gpu, folder = Path(sys.argv[1]), sys.argv[2] == "1", sys.argv[3]
config = json.loads(path.read_text()) if path.is_file() and path.read_text().strip() else {}
if gpu:
    config.setdefault("runtimes", {})["nvidia"] = {"path": f"{folder}/nvidia-container-runtime"}
    config["default-runtime"] = "nvidia"
    config.setdefault("features", {})["cdi"] = True
    config["cdi-spec-dirs"] = [f"{folder}/cdi"]
elif config.get("runtimes", {}).get("nvidia", {}).get("path") == f"{folder}/nvidia-container-runtime":
    config["runtimes"].pop("nvidia")
    if config.get("default-runtime") == "nvidia":
        config.pop("default-runtime")
path.write_text(json.dumps(config, indent=2) + "\n")
EOF
ok "$daemon_json: $(python3 -c 'import json,sys; print(", ".join(sorted(json.load(open(sys.argv[1])))))' "$daemon_json")"

systemctl --user daemon-reload
systemctl --user enable docker >/dev/null 2>&1 || true
systemctl --user restart docker
for _ in $(seq 60); do docker info >/dev/null 2>&1 && break; sleep 1; done
require_docker
ok "docker $(docker version --format '{{.Server.Version}}') at $DOCKER_HOST, rootless, data in $(docker info --format '{{.DockerRootDir}}'), default runtime $(docker info --format '{{.DefaultRuntime}}')"
case "$(docker info --format '{{.DockerRootDir}}')" in "$HOME"/*) ;; *) echo "docker's data isn't under $HOME" >&2; exit 1 ;; esac

say "Trying it"
# (With a package, the two images it tries docker with from its archives: nothing is pulled.)
[ -z "$PACKAGE" ] || { package_docker_load "$HELLO_IMAGE" && { [ $gpu = 0 ] || package_docker_load "$GPU_TEST_IMAGE"; }; } || exit 1
out="$(docker run --rm "$HELLO_IMAGE" 2>&1)" && case "$out" in *"Hello from Docker!"*) ok "docker run hello-world" ;; *) echo "hello-world: $out" >&2; exit 1 ;; esac
if [ $gpu = 1 ]; then
  want="$(nvidia-smi -L | wc -l)"
  # As kind's node asks for them (gpu/mounts.yaml): privileged, the GPUs by a mount.
  out="$(docker run --rm --privileged -v /dev/null:/var/run/nvidia-container-devices/all "$GPU_TEST_IMAGE" nvidia-smi -L 2>&1)"
  [ "$(grep -c '^GPU ' <<<"$out")" = "$want" ] && ok "a container asking as kind's node does sees the $want GPUs" || { echo "GPUs by a mount: $out" >&2; exit 1; }
  out="$(docker run --rm --device nvidia.com/gpu=all "$GPU_TEST_IMAGE" nvidia-smi -L 2>&1)"
  [ "$(grep -c '^GPU ' <<<"$out")" = "$want" ] && ok "docker run --device nvidia.com/gpu=all sees the $want GPUs" || { echo "GPUs by CDI: $out" >&2; exit 1; }
  out="$(docker run --rm -e NVIDIA_VISIBLE_DEVICES=all "$GPU_TEST_IMAGE" sh -c 'ls /dev/nvidia0 2>/dev/null || echo none' 2>&1)"
  [ "$out" = none ] && ok "a container that doesn't ask gets no GPU" || { echo "a container got a GPU without asking: $out" >&2; exit 1; }
fi

say "Done. Next:"
cat <<EOF
  docker build -f desktop/Dockerfile --build-arg FLAVOUR=cpu  -t audiocool-desktop:1.1.0-cpu  desktop
  docker build -f desktop/Dockerfile --build-arg FLAVOUR=cuda -t audiocool-desktop:1.1.0-cuda desktop
  deploy/kind/up.sh --gpu        # or without --gpu, with the cpu image
  deploy/kind/check.sh
EOF
