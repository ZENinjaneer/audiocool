# The kind scripts: reference

Every script under `deploy/kind/`, its options, the environment it reads and the files it keeps.
Making a cluster: [Try AudioCool on one machine with kind](kind.md); keeping one: [A kind instance
people keep](kept-instance.md).

Every script sources `deploy/kind/env.sh`, which names all they make and stops any `kubectl` or
`helm` command unless the kubeconfig, its context and its API (on 127.0.0.1) are the cluster's own.

## The scripts

| Script | Options | What it does |
|---|---|---|
| `host-setup.sh` | `--check`, `--no-gpu`, `--free-gb N` | once per machine: the account's rootless docker, its GPUs, kind ([below](#host-setupsh)) |
| `up.sh` | [below](#upsh) | makes or updates the cluster and everything in it |
| `check.sh` | none | the checks from outside and inside ([Check that it worked](kind.md#check-that-it-worked)); runs `check-gpu.sh` too where the server asks for GPUs |
| `check-gpu.sh` | `[MEETING.wav [N]]` | the GPUs, from inside the server's pod ([GPUs](#gpus)) |
| `carry-bundle.sh` | `BUNDLE...`, or `--package` | bundles of models carried into the models Job ([below](#carrying-bundles-in)) |
| `copy-in.sh` | `--subject SUB --username NAME --from-home DIR --from-library DIR` | a single-user library moved into one person's space with the chart's copy-in Job ([below](#copy-insh)) |
| `check-copy-in.sh` | none | checks `copy-in.sh` with a made-up library ([below](#copy-insh)) |
| `login.sh` | a command ([logins and passwords](kept-instance.md#logins-and-passwords)) | the realm's logins, as Keycloak's administrator |
| `rename-realm.sh` | `[--check] [up.sh's arguments]` | a kept instance's realm renamed, every space moved ([renaming the realm](kept-instance.md#renaming-the-realm)) |
| `down.sh` | `--keep-state` | deletes the cluster, its docker network and the state folder's files (not with `--keep-state`, and never a kept instance's) |

<details><summary>The Python beside them</summary>

They run with the machine's `python3 -I`: `check.py` (the sign-in checks; `--make-library DIR`
makes up a library; `--local`, [tests.md](tests.md), needs PyJWT and cryptography), `login.py`
(`login.sh`'s), `fill-realm.py` (the secrets and logins into `realm.json`), `bundles.py` (what a
bundle holds); `gpu/check_in_pod.py` runs in the server's pod for `check-gpu.sh`.

</details>

## host-setup.sh

It checks what only an administrator can give ([kind.md](kind.md#what-you-need)) and stops,
saying what to ask for, if anything is missing (`--check` stops there anyway). Then it fetches kind
v0.33.0 by SHA-256, turns on lingering if it may, sets up the account's rootless docker with the
GPUs (not with `--no-gpu`) and tries it. It wants 100 GB free under the home folder
(`--free-gb N`), and never runs `sudo`.

<details><summary>What it writes</summary>

| Path | What |
|---|---|
| `$STATE/bin/kind` | kind, pinned; `down.sh` leaves it |
| `~/.config/systemd/user/docker.service.d/audiocool.conf` | rootlesskit's network and port driver for the account's docker (`dockerd-rootless-setuptool.sh install`) |
| `~/.local/share/docker` | docker's data |
| `~/.config/docker/audiocool-gpu/` (`AUDIOCOOL_DOCKER_GPU_DIR`), named by `~/.config/docker/daemon.json` | the NVIDIA Container Runtime as docker's default runtime, with settings of its own (`gpu/host-runtime.toml`, CDI mode), and a CDI spec of the machine's GPUs; `/etc/nvidia-container-runtime` is not changed |

It tries hello-world, a container asking for the GPUs as kind's node does, one with
`--device nvidia.com/gpu=all`, and one that doesn't ask and must get none.

</details>

## up.sh

| Option | What it adds | To fetch |
|---|---|---|
| none | the `cpu` image, the models' small parts (`text-reader`, `voiceprint`), no speech model | |
| `--gpu` | the `cuda` image, the machine's GPUs, and the speech models of `values-gpu.yaml` (Parakeet TDT 0.6B v3, Qwen3-ASR 1.7B and its aligner), downloaded by the models Job | image 8.0 GB |
| `--summaries` | the summary model, on a second GPU (needs `--gpu`) | 14.8 GB |
| `--pandemonium` | the Pandemonium engine, its environment made on the volume by the models Job (needs `--gpu`) | 9.9 GB |
| `--hybrid` | the hybrid engine, its three environments made by the models Job (needs `--gpu`) | 30.6 GB |
| `--no-pairing` | the chart's `app.pairing: false`: no Pair page or pairing code, the phone's API refused by the server and not let through the proxy without a sign-in | |
| `--check` | only what it checks before it makes anything, for the other arguments given; changes nothing of the cluster, the kept folder or the state folder | |

The engine options go together (`up.sh --gpu --summaries --pandemonium`). Every other argument
goes to `helm`: `-f my-values.yaml` (which may say `app.pairing: false`, so that every run keeps
it), `--set ...`. A run first checks all it would refuse (as `--check` does; `up.sh`'s first lines
list it), makes what isn't there, puts right what is, waits for the models Job (15 minutes, 2 hours
with `--gpu`), and ends once the entrance answers `/healthz`.

**A new image on a cluster that is up** (even under the same tag) is the same command again; the
models Job runs again with it:

```sh
docker build -f desktop/Dockerfile --build-arg FLAVOUR=cuda -t audiocool-desktop:<tag>-cuda desktop
AUDIOCOOL_IMAGE=audiocool-desktop:<tag>-cuda deploy/kind/up.sh --gpu
```

## Environment

The realm is `audiocool`, its issuer `http://keycloak.audiocool.test:28481/realms/audiocool`.

<details><summary>Every variable, and the names they make</summary>

| Variable | Default | What |
|---|---|---|
| `AUDIOCOOL_KIND_CLUSTER` | `audiocool-kind` | the cluster's name; its node is `<name>-control-plane`, its context `kind-<name>` |
| `AUDIOCOOL_KIND_STATE` | `$XDG_STATE_HOME/audiocool-kind`, else `~/.local/state/audiocool-kind` | the state folder |
| `KUBECONFIG_AUDIOCOOL` | `$AUDIOCOOL_KIND_STATE/kubeconfig` (`~/.local/state/audiocool-kind/kubeconfig`) | the kubeconfig; never `~/.kube/config` |
| `AUDIOCOOL_KIND_NETWORK` | `audiocool-kind` | the cluster's docker network (kind's own, `kind`, may be somebody else's) |
| `AUDIOCOOL_KIND_APP_PORT` | `28480` | AudioCool's port on 127.0.0.1 |
| `AUDIOCOOL_KIND_KEYCLOAK_PORT` | `28481` | Keycloak's port on 127.0.0.1; part of the issuer |
| `AUDIOCOOL_IMAGE` | `audiocool-desktop:1.1.0-cpu`, with `--gpu` `audiocool-desktop:1.1.0-cuda`; with a package, its server images | the server's image (`up.sh`, `check.sh`, `rename-realm.sh`) |
| `AUDIOCOOL_KIND_GPUS` | `all` | the node's GPUs: indices as `nvidia-smi` numbers them, or UUIDs (`GPU-…`, `MIG-…`), separated by commas or spaces |
| `AUDIOCOOL_DOCKER_GPU_DIR` | `~/.config/docker/audiocool-gpu` | where `host-setup.sh` keeps docker's NVIDIA runtime, its settings and its CDI spec |
| `AUDIOCOOL_KIND_NODE_DATA` | unset | an absolute path on a disk with room ([below](#room-on-another-disk)) |
| `AUDIOCOOL_KIND_KEEP` | unset | an instance people keep ([kept-instance.md](kept-instance.md)) |
| `AUDIOCOOL_KIND_LOGINS` | `deploy/kind/logins.json` | the realm's logins file ([Logins](#logins)) |
| `AUDIOCOOL_KIND_SIGNUP_DOMAINS` | unset: `audiocool.test` on a test cluster, a kept instance's own | the domains that may sign up, comma-separated, put in place on the run |
| `AUDIOCOOL_KIND_PACKAGE` | unset | a package's folder: everything from it, nothing fetched ([airgap.md](airgap.md#on-one-machine-with-kind)) |
| `AUDIOCOOL_COPY_IN_WAIT_S` | `1800` | how long `copy-in.sh` waits for the copy into the space, in seconds |
| `DOCKER_HOST` | `unix://$XDG_RUNTIME_DIR/docker.sock` | must be a rootless docker of the account's own |
| `KIND` | `$STATE/bin/kind` if it is there, else `kind` | the kind binary; it must be v0.33.0 |
| `PACKAGE_LOAD_WAIT` | `60` | seconds to wait for the node to list an image loaded from a package |

`rename-realm.sh` sets `AUDIOCOOL_KIND_RENAMING_FROM` for its `up.sh --check`, and the tests set
`AUDIOCOOL_SUBUID` and `AUDIOCOOL_SUBGID` in place of `/etc/subuid` and `/etc/subgid`.

The names are `audiocool.audiocool.test` and `keycloak.audiocool.test`, the namespaces
`audiocool`, `keycloak` and `ingress-nginx`. It is plain HTTP throughout, so
`deploy/kind/values.yaml` sets `https: false` and `auth.oidc.insecureHttp`; a cluster people use
sets neither. `env.sh` pins kind v0.33.0, its node image, ingress-nginx, NVIDIA's device plugin and
Keycloak.

</details>

## The state folder

`~/.local/state/audiocool-kind/` (`AUDIOCOOL_KIND_STATE`), mode 700, holds the kubeconfig and
each password and secret in a file of its own: they reach the cluster from their files, never as a
program's argument, which every account on the machine can read while it runs.

<details><summary>Its files</summary>

| File | Made by | What |
|---|---|---|
| `kubeconfig` | `up.sh` | the cluster's kubeconfig (or `$KUBECONFIG_AUDIOCOOL`) |
| `bin/kind` | `host-setup.sh` | kind, pinned; `down.sh` leaves it |
| `ada-password`, `grace-password`, `mallory-password` | `up.sh`, once | the test people's passwords |
| `client-secret`, `cookie-secret`, `teams-client-secret` | `up.sh`, once | the proxy's client secret at Keycloak and its cookie secret; AudioCool's teams client's secret |
| `keycloak-admin` | `up.sh`, once | the password of Keycloak's administrator, `admin` |
| `realm.json`, `cluster.yaml`, `Corefile` | `up.sh` | the realm as Keycloak imports it; kind's config the cluster was made from; CoreDNS's |
| `ingress-nginx.yaml`, `nvidia-device-plugin.yml`, `nvidia-device-plugin.pinned.yml`, `package-values.json` | `up.sh` | the manifests, as fetched and checked; the chart's values for a package's bundles |
| `logins/NAME.password` | `login.sh add`, `reset` | a one-time password, readable by its owner only |
| `copy-in/`, `release-values.json`, `rename-realm.stopped` | `copy-in.sh`, `carry-bundle.sh`, `rename-realm.sh` | only while they run |

</details>

## Logins

Besides ada, grace and mallory, the realm has the logins of `deploy/kind/logins.json`: `admin`,
with the password `password`, an admin of AudioCool. `AUDIOCOOL_KIND_LOGINS=FILE` gives it those
of a file of the same shape (`{"logins": [...]}`) instead; `check.sh` signs each in.

```json
{"logins": [{"username": "kim", "passwordFile": "kim.password", "admin": true}]}
```

<details><summary>The file's fields</summary>

Each login has `password` or `passwordFile` (a path from the file's folder; the password and at
most a newline), `"admin": true` for an admin, and optionally `name` and `email` (else `<Username>
Example` and `<username>@audiocool.test`); `deploy/kind/fill-realm.py` says the rest. `check.sh`
checks that each is an admin or not as the file says. Keycloak imports the realm only as it
starts, so `up.sh` starts it again when the realm has changed; a login's id is made from its
username, so what a person keeps stays theirs.

</details>

## GPUs

`up.sh` gives GPUs only to a cluster it makes, so a CPU cluster that is up is taken away first.

```sh
docker build -f desktop/Dockerfile --build-arg FLAVOUR=cuda -t audiocool-desktop:1.1.0-cuda desktop
deploy/kind/down.sh                      # the CPU cluster away (up.sh makes new passwords)
deploy/kind/up.sh --gpu --summaries      # or --gpu --pandemonium, or --gpu --hybrid
deploy/kind/check.sh                     # runs check-gpu.sh too
deploy/kind/check-gpu.sh MEETING.wav 4   # with Pandemonium or the hybrid: a recording of 4 people
```

`deploy/kind/values-gpu.yaml` asks for two. A GPU is used only while the server has a model
loaded; between runs this frees it, and `--replicas=1` (or `up.sh`) brings it back:

```sh
kubectl --context kind-$AUDIOCOOL_KIND_CLUSTER -n audiocool scale deployment/audiocool --replicas=0
```

**On a machine whose GPUs other people use,** give the node only the free ones, and look first
(`nvidia-smi`): the cluster doesn't know who else uses a GPU. A cluster keeps the GPUs it was made
with.

```sh
AUDIOCOOL_KIND_GPUS=0 deploy/kind/up.sh --gpu        # or 0,3, or GPU-<uuid>; unset is all
```

<details><summary>How the GPUs are given, and what is refused</summary>

`host-setup.sh` gives the account's docker the GPUs (`host-setup.sh --no-gpu` takes them out
again; restarting docker for it restarts its nodes, which come back by themselves). Docker's
settings are outside every state folder, and `down.sh` never touches them. `up.sh --gpu` gives
them to the node as NVIDIA's own kind recipe does: the RuntimeClass `nvidia`, and NVIDIA's device
plugin offering them as `nvidia.com/gpu` (`deploy/kind/gpu/`).

With `AUDIOCOOL_KIND_GPUS` the node offers those alone, and the server's pod asks for as many
(`gpu.count`), which `check-gpu.sh` checks. (The node, a privileged container, still has every
GPU's device file; its pods only their own.) A GPU free when the cluster was made may not be
later. A GPU named twice, by index and UUID, is refused. A later `up.sh --gpu` without the
variable takes the node's own GPUs; one with another choice, or on a cluster made without GPUs,
is refused (`down.sh` first).

</details>

**After the NVIDIA driver is updated,** a GPU node does not start, and its pods get no GPU, until
both CDI specs are made again: docker's (`~/.config/docker/audiocool-gpu/cdi/nvidia.yaml`) and the
node's (`/etc/cdi/nvidia.yaml`) name the driver's files by version. `up.sh --gpu` makes both, but
it starts no stopped node, so:

1. `deploy/kind/up.sh --gpu`: docker's spec again; it stops if the node isn't running.
2. `docker start audiocool-kind-control-plane` (`<cluster>-control-plane`).
3. `deploy/kind/up.sh --gpu`: the node's spec again, and the rest put right.

<details><summary>What check-gpu.sh checks, and when the node can't start</summary>

| `check-gpu.sh`, in the server's pod | It checks |
|---|---|
| always | the node offers the GPUs; the pod asks for them with the RuntimeClass `nvidia` and has them; PyTorch sees CUDA; a speech model transcribes the public-domain clip on a GPU |
| the volume has the summary model, Pandemonium or the hybrid | the summary model answers on the other GPU; Pandemonium's environment, and each of the hybrid's three (NeMo; TS-ASR-Whisper on the path and meeteval; Transformers 5.27), sees CUDA |
| `check-gpu.sh MEETING.wav [N]` | in a recording of N people that may be used (an excerpt of the AMI corpus, CC BY 4.0; not in the repository), the engine that tells voices apart (the hybrid where there is one, else Pandemonium) finds more than one, and the hybrid writes lines of more than one voice with their words' times, two voices at once where people talk at once; skipped without a recording |

With the checkout `up.sh` ran from gone, docker makes an empty folder in the place of
`deploy/kind/gpu/node-runtime.toml`, which is mounted into the node, and the node can't start
until the file is back.

</details>

## Room on another disk

With `AUDIOCOOL_KIND_NODE_DATA=/a/folder/on/a/big/disk`, the node's images (the cuda image twice
over) and the cluster's volumes (the models) are kept there, not with docker's data. Measured once,
with the GPU cluster and the speech models: 28 GB there (17 GB of images, 11 GB of volumes), and
about 8 GB of the home folder to build the cuda image.

`down.sh` empties it only when its `cluster-name` names this cluster, kind runs and no node of the
cluster is left.

## A second cluster beside the first

It needs its own name, state folder (and so kubeconfig), network and ports:

```sh
export AUDIOCOOL_KIND_CLUSTER=audiocool-gpu AUDIOCOOL_KIND_STATE=~/.local/state/audiocool-gpu \
       AUDIOCOOL_KIND_NETWORK=audiocool-gpu AUDIOCOOL_KIND_APP_PORT=28490 AUDIOCOOL_KIND_KEYCLOAK_PORT=28491
deploy/kind/up.sh --gpu
deploy/kind/check.sh
desktop/.venv/bin/python desktop/tools/cluster_check.py --app http://audiocool.audiocool.test:28490 \
    --issuer http://keycloak.audiocool.test:28491/realms/audiocool --state ~/.local/state/audiocool-gpu
```

`two_people_check.py` reads the same three variables, or takes `--app-port`, `--keycloak-port`
and `--state`.

## Restarts and memory

Every kind cluster of the account runs in its one docker, so whatever stops docker stops them all,
and memory pressure can make systemd-oomd do so.

<details><summary>What stops them, and bringing them back</summary>

Where systemd-oomd watches the account's services (Ubuntu's default for `user@.service`:
`ManagedOOMMemoryPressure=kill` above 50 %), memory pressure can make it kill the whole docker
service, every node with it; a pod at its memory limit (its page cache counts) makes that
pressure, and so does a machine short of memory. Don't leave a server at its limit here
([models.md](models.md) gives the hybrid's; the record has [the
case](../evaluation/gpu.md#speaker-by-speaker-and-summaries-in-a-cluster)); `journalctl --user -u
docker` then says "systemd-oomd killed ... process(es) in this unit". After that, a reboot or
docker stopped, docker starts again by itself, and so do most nodes; one that doesn't stays
stopped until `docker start <cluster>-control-plane`. The pods come back, and `up.sh` run again
puts right what didn't, among it a server pod left `Failed` (`UnexpectedAdmissionError`, where
the kubelet came back before the GPUs were offered).

</details>

## copy-in.sh

By hand, as `check-copy-in.sh` does it (ada's subject is fixed in `deploy/kind/realm.json`):

```sh
made=$(mktemp -d)
python3 -I deploy/kind/check.py --make-library "$made"     # two meetings with nothing in them, a pairing code, an agent token
deploy/kind/copy-in.sh --subject 0f8fad5b-d9cb-469f-a165-70867728950e --username ada \
    --from-home "$made/home" --from-library "$made/library"
rm -r "$made"
```

The server is stopped only for the copy into the space, and started again once the Job has ended.
When the Job refuses the space, see [operations.md](operations.md).

<details><summary>After a failure, and what check-copy-in.sh checks</summary>

The library is packed, copied into the Job's pod and checked while the server runs, and the Job
says whose the space is before it copies anything. On a failure the script takes the Job out of
the release and deletes the packed library, unless a Job told to copy hasn't ended (the wait, 30
minutes or `AUDIOCOOL_COPY_IN_WAIT_S`, ran out): then the Job is left to finish, the server stays
stopped, and the script says how to start it again.

`check-copy-in.sh` moves a made-up library into ada's space; then ada has its meetings and grace
hasn't, neither has its pairing code, and the Job and the packed library are gone.

</details>

## Carrying bundles in

```sh
deploy/kind/carry-bundle.sh parakeet.tar [ANOTHER.tar ...]
```

It sets the chart to take bundles if it must (`models.fill.source: bundle`) and carries each into
the models Job, which checks and unpacks it. Each needs its `.sha256` beside it; one in pieces
(`B.000`, `B.001`, ...) is named `B`; `REPO@REVISION` arguments name speech models besides.
`--package` carries the package's bundles that hold what the release's values name. A bundle is
made as in [kind.md](kind.md#steps), step 5 ([models.md](models.md)).

## See also

- [Try AudioCool on one machine with kind](kind.md)
- [A kind instance people keep](kept-instance.md)
- [A package for a network without the internet](airgap.md)
- [Tests of the chart and the deployment scripts](tests.md)
- [GPUs in the cluster](gpus.md) and [The chart's values](values.md)
- The record: [GPUs in a cluster](../evaluation/gpu.md#the-server-on-a-gpu-in-a-cluster)
