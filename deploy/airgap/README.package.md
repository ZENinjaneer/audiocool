# AudioCool for a network without the internet

Everything AudioCool's multi-user server needs to run where nothing can be downloaded: its two
container images and those of what runs beside it, its Helm chart, the manifests and tools that
its kind setup would otherwise fetch, the models, and the source. Made by `deploy/airgap/pack.py`
from commit `{{COMMIT}}` of https://github.com/ZENinjaneer/audiocool{{CHANGES}}, on {{DATE}}.

The chart and the kind setup are documented in the source, under `docs/deploy/`: `install.md`
and `values.md` for the chart, `kind.md` and `kind-reference.md` for the kind setup, `airgap.md`
for this package. `helm show readme charts/{{CHART_FILE}}` prints the chart's own short README.

## First: check it

From this folder, after carrying it:

```sh
sha256sum -c --quiet SHA256SUMS && echo "every file is as it was packed"
```

A bundle of models larger than 12 GB is in pieces (`NAME.tar.000`, `.001`, ...). The kind
scripts and the commands below take the pieces as they are; to have the one file instead,
`cat models/NAME.tar.??? > NAME.tar`, which `sha256sum -c models/NAME.tar.sha256` then checks
(run in the folder that has it).

## What is in it

| Folder | Size |
|---|---|
{{SIZES}}

In all {{TOTAL}}; the largest file is {{LARGEST}}.

### Images (`images/`)

One archive each, as `docker save` writes it, with its SHA-256 beside it. `images/images.tsv`
says of each: the reference the kind scripts and manifests pin it by, the name the archive loads
it under, its ID (the digest of its configuration, which names each layer by the digest of its
content), what uses it, and the digest it was pulled by from its registry. An archive doesn't keep
the digest an image was pulled by, so a manifest that names `image@sha256:...` finds nothing in a
cluster that can't pull: name the images as the archives hold them (the kind scripts do), and
check them by their IDs.

{{IMAGES}}

### The chart (`charts/`)

`charts/{{CHART_FILE}}`: the chart `audiocool` {{CHART_VERSION}} (app version {{APP_VERSION}}),
from `deploy/helm/audiocool`. It has no dependencies: it was linted and rendered from this file
alone with no network and no chart repository configured. oauth2-proxy is a Deployment of its own
templates, its image `{{PROXY}}` (in `images/`).

### Manifests (`manifests/`)

What `deploy/kind/up.sh` fetches, at the versions `deploy/kind/env.sh` pins, each checked against
the SHA-256 it pins (`manifests/manifests.tsv`):

{{MANIFESTS}}

### Tools (`tools/`)

For linux/amd64: `kind` {{KIND_VERSION}} (the release the node image is made for, checked against
`env.sh`'s pin and its release's checksum), `kubectl` {{KUBECTL_VERSION}} (the node image's
Kubernetes) and `helm` {{HELM_VERSION}}, each checked against the checksum its publisher gives
(`tools/checksums/`). Their licences are in `tools/licenses/` (each Apache-2.0, as those files
say).

### Models (`models/`)

This package holds a chosen few of the models AudioCool can use: the parts {{PARTS}} and the
speech model {{SPEECH}}. What that leaves out, and what the server does without it, is under
"What is left out", below.

Bundles, as `python -m audiocool_desktop.model_volume bundle` writes them: one per part of the
models volume and one per speech model, each with its `.sha256`. `models/models.tsv` says what
each holds; `models/image-models.json` is what the server's image says of every part and speech
model it knows, chosen or not. A volume is filled from several one after another; the
chart's models Job takes them in turn until the volume holds what the values name, and checks
every file of each against its pinned size and SHA-256 before it moves anything in. They were made
in `{{SERVER_CUDA}}` and checked there, unpacked as the models Job unpacks them: a part's environment of its own
(`pandemonium`'s, `hybrid`'s) is made with the image's own Python, so it goes with this image and
is refused by another.

{{MODELS}}

A site without GPUs needs only {{CPU_BUNDLES}}; the rest run on a GPU.

Every model in the package, and the code that a part fetches to run its models, with its
publisher and its licence as NOTICE and `docs/desktop/engines.md` (in the source) record them.
Using them means taking on their licences.

{{MODEL_LIST}}

Besides these, the server's images hold the Silero VAD model, which finds the speech in a
recording, inside the `silero-vad` Python package (https://github.com/snakers4/silero-vad; NOTICE
records it as MIT for the Android app's copy). `charts/values-package.yaml` holds the chart's
values for what the bundles hold, and has the server pair no phone (below).

### What is left out

The parts and speech models of the server's image that are not in this package, and what the
server does without each, as tried on a kind cluster made from this package alone, its node cut
off from the network (case (b), with and without a GPU):

{{LEFT_OUT}}

A bundle of any of them is made on a machine with the internet by `deploy/airgap/pack.py` (in
the source) with `--steps models` and the part or the speech model named, and is carried in as
the others are: the models Job takes it, and the server offers what it adds once it is there.

### Source (`source/`)

`source/{{SOURCE_FILE}}`: the repository at that commit. The kind scripts run from it. The
repository has no licence file of its own at this commit.

### Licences (`licenses/`)

The licence files of the images' projects, as their repositories have them at the versions
packaged (`licenses/SOURCES.txt` says where each came from).

## Case (a): a cluster with its own registry, ingress and identity provider

1. Put the server's image and oauth2-proxy's in the registry:

   ```sh
   docker load -i images/{{SERVER_CUDA_FILE}}       # or {{SERVER_CPU_FILE}} without GPUs
   docker load -i images/{{PROXY_FILE}}
   docker tag {{SERVER_CUDA}} registry.example.com/audiocool/audiocool-desktop:{{SHORT}}-cuda
   docker tag {{PROXY}} registry.example.com/audiocool/oauth2-proxy:{{SHORT}}
   docker push ...                                  # both
   ```

   (Or into each node's containerd: `ctr -n k8s.io images import images/FILE.tar`; the image is
   then there under the name `images.tsv` gives.) Where the nodes have NVIDIA GPUs and no device
   plugin, NVIDIA's manifest is in `manifests/` and its image in `images/`.

2. Install the chart from its archive, with values of your own (`docs/deploy/values.md` in the
   source says what each is; `helm show values charts/{{CHART_FILE}}` lists them):
   `image.repository` and `image.tag`, `oauth2Proxy.image.repository` and `.tag`, `host`,
   `auth.oidc.*`, and for the models `models.fill.source: bundle`, `models.parts` and
   `models.speech` as the bundles you carry in hold them, which `charts/values-package.yaml` sets
   (without GPUs, with `models.parts` empty and `summaries.enabled` false, as its comments say):

   ```sh
   helm install audiocool charts/{{CHART_FILE}} --namespace audiocool --create-namespace -f my-values.yaml -f charts/values-package.yaml
   ```

   `charts/values-package.yaml` also turns phone pairing off (`app.pairing: false`): nobody is
   offered a Pair page, a pairing code or anything of a phone, the server refuses the phone's API
   (`/api/v1`), and the proxy lets none of it through without a sign-in. Agents (`/mcp`) work as
   before. To pair phones, take that line out of it, or add `--set app.pairing=true`.

3. Carry the bundles into the models Job's pod, one after another, each followed by its `.sha256`,
   and the next only once the Job's log says it has unpacked the one before (`/models/.incoming`
   is gone):

   ```sh
   pod=$(kubectl -n audiocool get pod -l app.kubernetes.io/component=models --field-selector=status.phase=Running -o name)
   for b in {{BUNDLES}}; do                        # without GPUs: {{CPU_BUNDLES}}
     cat models/$b.tar models/$b.tar.??? 2>/dev/null | kubectl -n audiocool exec -i ${pod#pod/} -c fill -- sh -c 'mkdir -p /models/.incoming && cat > /models/.incoming/audiocool-models.tar'
     kubectl -n audiocool exec -i ${pod#pod/} -c fill -- sh -c 'cat > /models/.incoming/audiocool-models.tar.sha256' < models/$b.tar.sha256
     while kubectl -n audiocool exec ${pod#pod/} -c fill -- test -e /models/.incoming/audiocool-models.tar.sha256 2>/dev/null; do sleep 5; done
   done
   ```

   The Job ends once the volume holds everything the values name, and the server starts.

## Case (b): one machine with docker, with kind

The whole stand-in, as `deploy/kind/up.sh` makes it: a one-node kind cluster, ingress-nginx, a
Keycloak with a realm of invented people, oauth2-proxy and the server, and the GPUs where there
are some. It needs docker run by the account itself (rootless), python3, openssl and curl, and for
the GPUs the NVIDIA driver and the NVIDIA Container Toolkit; none of these is in the package.

```sh
export AUDIOCOOL_KIND_PACKAGE=$PWD                  # this folder: the scripts take everything from it
tar xzf source/{{SOURCE_FILE}} -C /somewhere && cd /somewhere/{{SOURCE_FOLDER}}
deploy/kind/host-setup.sh --check                   # what the machine has; then without --check, once
export AUDIOCOOL_IMAGE={{SERVER_CPU}}
deploy/kind/up.sh                                   # the cluster, everything in it, and the models
deploy/kind/check.sh
```

With GPUs:

```sh
export AUDIOCOOL_IMAGE={{SERVER_CUDA}}
deploy/kind/up.sh {{GPU_FLAGS}}
deploy/kind/check.sh                                # and deploy/kind/check-gpu.sh MEETING.wav
```

`up.sh --no-pairing` makes it as the install above has it, pairing no phone (`check.sh` then
checks that the phone's API lets nobody in and that no pairing code is given).

With `AUDIOCOOL_KIND_PACKAGE` set, `up.sh` and what it calls take kind, kubectl and helm from
`tools/`, the manifests from `manifests/`, and every image from `images/` (each checked by its ID
once it is loaded), and `up.sh` carries in the bundles that hold what the values name
(`carry-bundle.sh --package`). The models are the package's: its speech models, and of the
parts that `up.sh`'s options ask for, those it has; the parts it always asks for (`text-reader`,
`voiceprint`) are left out where the package hasn't them, and an option's part that the package
hasn't (`--hybrid`, say) stops it. `host-setup.sh` takes kind and the two images it tries docker with
from the package too. Nothing is pulled or downloaded. The chart is installed from the source's
`deploy/helm/audiocool`, which is the chart in `charts/`.

## What to know

- Loading the node's image (`kindest/node`) into docker gives it the name the archive holds; a
  docker that has an image of that name already has it moved to this one.
- While a bundle is unpacked the models volume needs room for that bundle twice over (the file
  and what comes out of it); `charts/values-package.yaml` sizes it so.
- The server's image and the bundles go together: a bundle of a part with an environment of its
  own (`pandemonium`, `hybrid`) is refused by another image than `{{SERVER_CUDA}}`.
