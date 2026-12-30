# AudioCool in Kubernetes

This chart runs AudioCool Desktop's server (`desktop/` in this repository) for several people:
one pod, behind [oauth2-proxy](https://oauth2-proxy.github.io/oauth2-proxy/) and a sign-in
provider such as Keycloak, with its models on a volume filled once by a Job.

> **How people are kept apart.** The proxy has people sign in at the provider; the server
> verifies each sign-in itself (`auth.oidc`), lets in only people in the groups, and gives each
> person a space of their own:
> their meetings, voice library, settings, phone pairing code and agent token. A phone and an
> agent get in by their owner's own code or token, which the server checks. Others see a meeting
> only where its owner shares it with them or with a group of theirs. An admin, signed in through
> the browser, sees whose each space is, and may open a meeting in one, which its owner is shown
> (desktop/README.md, "Sharing a meeting"). `deploy/kind/check.sh` checks the spaces through the
> whole stack.

## What it makes

| | |
|---|---|
| Deployment `<release>-audiocool` | the server: one pod, **replaced, not rolled** (`Recreate`), as its volumes are mounted by one pod at a time and its job queue is one SQLite file |
| Deployment `<release>-audiocool-oauth2-proxy` | the sign-in: the browser's through the provider, and the provider's access token passed on to the server with every request |
| Job `<release>-audiocool-models-<hash>` | fills the models volume with what `models.parts` and `models.speech` name, every file checked; named by a hash of its pod and its settings, so other models or another image are another Job (a Job's pod can't be changed) |
| PersistentVolumeClaims `-library`, `-settings`, `-models` | kept when the release is uninstalled (`helm.sh/resource-policy: keep`) |
| Services, and as options an Ingress or a Gateway API HTTPRoute, and NetworkPolicies | |
| Job `<release>-audiocool-copy-in-<hash>` (off unless `copyIn.enabled`) | moves one person's single-user library into their space (below, "Moving a library in") |

Every pod meets the **restricted** pod security standard: not root (user 10001), seccomp
`RuntimeDefault`, every capability dropped, no privilege escalation, a read-only root file
system. The server writes only to its volumes and an `emptyDir` at `/tmp`. Images are pinned by
tag and pulled `IfNotPresent`.

## Before installing

1. **The image.** Build it from the repository and push it to your registry (the chart pushes
   nothing, and nobody's registry is named in it):

   ```sh
   docker build -f desktop/Dockerfile --build-arg FLAVOUR=cpu  -t <registry>/audiocool-desktop:1.1.0-cpu  desktop
   docker build -f desktop/Dockerfile --build-arg FLAVOUR=cuda -t <registry>/audiocool-desktop:1.1.0-cuda desktop
   ```

   `cpu` (1.9 GB) is for nodes without a GPU; `cuda` (PyTorch's CUDA 12.8 build; the driver
   comes from the node) for NVIDIA GPUs. Every Python package is pinned with its SHA-256
   (`desktop/docker/requirements-*.lock`, written by `desktop/docker/lock.sh`).

2. **A client at the provider** for oauth2-proxy, confidential, with the standard flow, its
   redirect URI `https://<host>/oauth2/callback`. Its access tokens must carry:
   - `aud` holding the value of `auth.oidc.audience` (in Keycloak, an *Audience* mapper,
     *Add to access token* on);
   - the groups, in the claim `auth.oidc.groupsClaim` (in Keycloak, a *Group Membership*
     mapper with *Full group path* on and *Add to access token* on, in a client scope called
     `groups` given to the client: the proxy asks for the scopes in `oauth2Proxy.scope`);
   - `sub` (Keycloak's `basic` scope).

   Keep the access token's lifespan above `oauth2Proxy.cookieRefresh` (4 minutes; Keycloak's
   default lifespan is 5), or the token the proxy passes on runs out between renewals.

   Keycloak ends a sign-in after 30 minutes with no AudioCool page open (or the computer
   asleep), and after 10 hours in any case, unless the realm says otherwise (*Realm settings*,
   *Sessions*). Its *Remember me* (*Realm settings*, *Login*) puts a box on the sign-in page,
   and a sign-in with it ticked lasts for the realm's *Remember Me* idle and maximum times
   instead. The kind cluster's realm has the box, ticked lasting through 12 hours away and a week
   at most ([An instance people keep](#an-instance-people-keep)).

   The server takes only tokens issued to the clients in `auth.oidc.clients` (their `azp`),
   which is the proxy's `oauth2Proxy.clientId` unless set.

3. **Two groups** at the provider: the people who may use it (`auth.oidc.usersGroup`) and those
   who manage it (`auth.oidc.adminsGroup`), as Keycloak's full paths with the leading slash
   (`/audiocool-users`): that is how the token writes them, and the chart refuses a bare name.

4. **A Secret for the proxy**, named by `oauth2Proxy.existingSecret`. The proxy reads both
   values from the Secret mounted as files (`--client-secret-file`, `--cookie-secret-file`), so
   they are on no command line and in no environment:

   ```sh
   umask 077; mkdir proxy-secret
   printf %s '<the client secret>' > proxy-secret/client-secret     # (with an editor, to keep it out of the shell's history)
   openssl rand -base64 32 | tr -- '+/' '-_' | tr -d '\n' > proxy-secret/cookie-secret
   kubectl -n audiocool create secret generic audiocool-oauth2-proxy \
     --from-file=client-secret=proxy-secret/client-secret --from-file=cookie-secret=proxy-secret/cookie-secret
   rm -r proxy-secret
   ```

   From files, the secrets are on no command line while the Secret is made either: on a machine
   shared with other accounts, anybody can read a running program's arguments.

## Installing

The least a values file names (the names here are examples: the chart refuses `example.com`):

```yaml
image:
  repository: registry.example.com/audiocool/audiocool-desktop
  tag: 1.1.0-cpu
host: audiocool.example.com
auth:
  oidc:
    issuerUrl: https://sso.example.com/realms/example
    usersGroup: /audiocool-users
    adminsGroup: /audiocool-admins
oauth2Proxy:
  existingSecret: audiocool-oauth2-proxy
models:
  speech:
    - repo: nvidia/parakeet-tdt-0.6b-v3
      revision: 541d1f99c6b0c3cd0b11a95167540bb8edefd82b
ingress:
  enabled: true
  className: nginx
  annotations:
    nginx.ingress.kubernetes.io/proxy-body-size: "0"   # a meeting's recording is uploaded whole
  tls:
    - secretName: audiocool-tls
```

```sh
helm install audiocool deploy/helm/audiocool --namespace audiocool --create-namespace -f my-values.yaml
kubectl -n audiocool logs -f job/<the models Job>     # the server starts when it has finished
```

A value the chart needs that is missing, still an example, or at odds with another stops the
render with a message saying which; `values.schema.json` checks their types and forms. The
forms of the server's settings below are the ones the server takes at start, so that the chart
never renders a pod that stops with exit 2 (`deploy/tests/test_chart_settings.py` compares the
two).

**Sign-in is not optional.** Without `auth.oidc.issuerUrl` the chart refuses to render, as a
server without sign-in is one person's: whoever reaches it has everything in it. For one person
who wants it in a cluster anyway, `allowNoSignIn: true` renders it, and then only as something
reached by `kubectl port-forward`: the chart still refuses an Ingress, a route, or a Service
other than `ClusterIP` with it, no proxy is made, and the server keeps its web UI to its own
loopback (the chart never renders `--remote-ui`, and refuses it in `app.extraArgs`, as it
refuses `AUDIOCOOL_REMOTE_UI`, `AUDIOCOOL_HOST` and `AUDIOCOOL_OIDC_*` in `app.extraEnv`). Its
probes are then TCP ones, as the server's HTTP answers only its loopback.

**Pairing with a phone** is on unless `app.pairing: false`, which a deployment where nobody uses
the phone app sets ([The way in](#the-way-in) says what it does there).

With sign-in on, the chart also sets:

| Server setting | From | Default |
|---|---|---|
| `AUDIOCOOL_PUBLIC_URL` | `app.publicUrl`, `scheme://name[:port]` with no path | the base of `oauth2Proxy.redirectUrl`, or `https://<host>` |
| `AUDIOCOOL_TRUSTED_PROXIES` | `app.trustedProxies`, IPv4 or IPv6 addresses or networks, rendered comma-separated | unset; set it to the cluster's pod network |
| `AUDIOCOOL_TOKENS_LAPSE_DAYS` | `app.tokensLapseDays`, 1 to 99999 | `30`: a person's pairing code and agent tokens stop working after this many days without a browser sign-in (the server's `0`, no lapse, isn't offered) |
| `AUDIOCOOL_SIGNOUT_URL` | `app.signOutUrl`, an http(s) address or a path on the server | with the proxy, `<public URL>/oauth2/sign_out?rd=%2F`: the page's Sign out |
| `AUDIOCOOL_OIDC_JWKS_FILE` | `auth.oidc.jwksFile` | unset: the keys are fetched from the provider |

## The models

The server never downloads a model in the cluster: it runs with `HF_HUB_OFFLINE=1` and its
models volume mounted read-only. The Job fills that volume once
(`python -m audiocool_desktop.model_volume`, in the same image), and the server's pod waits
until the volume's manifest lists everything the values name, at those revisions.

| Part | What | Size |
|---|---|---|
| `text-reader` | PaddleOCR's finder and reader: names and slides on a meeting's screen | 36 MB |
| `voiceprint` | the phone's voiceprint model: the voice library | 26 MB |
| `summaries` | Gemma 4 26B (14.4 GB) and llama.cpp's CUDA build (171 MB, and 213 MB unpacked): GPU only | 14.8 GB |
| `pandemonium` | the optional Pandemonium engine: its two models (3.0 GB) and the environment it runs in (6.9 GB), which the Job makes (below): GPU only | 9.9 GB, and 4.5 GB more while it is made |
| `hybrid` | the optional hybrid engine: Cohere Transcribe 2.0 (4.3 GB), SE-DiCoW (4.4 GB), Nemotron 3 Diarization (0.2 GB) and the Qwen3 aligner (1.8 GB, at the hybrid's own revision: Qwen3-ASR still wants it in `models.speech`, where it is stored once at the same revision), and the three environments they run in (about 20 GB), which the Job makes (below): GPU only, and nothing of Parakeet's or Pandemonium's | 30.6 GB, and 4.5 GB more while each environment is made |
| `models.speech` | Hugging Face repositories at commits, e.g. Parakeet TDT 0.6B v3, the server's model without a GPU | Parakeet 2.5 GB; Qwen3-ASR 1.7B with its aligner 5.9 GB |

The first five are pinned by the server itself (revision and SHA-256), and each file is checked
against those pins. The speech models are named by the values, as `repo` and `revision` (a
commit's 40 hex digits), because which ones and at which revisions is the deployment's choice;
the server knows them by name (desktop/README.md, "Models"), so they must be ones it knows. Of
each, the files Transformers loads are fetched, each checked against what the commit says of it
(its SHA-256 for a file in LFS, its git object id otherwise), and the server is told that
revision is the one to load. The render stops when `models.speech` is empty, as the server
would then install and start and fail at its first transcription; `models.allowNoSpeech: true`
lets a volume be filled without one (the kind cluster's first install, which carries a speech
model in later). The silence detector needs nothing: it is inside the image's
`silero-vad` package. The voice-activity, text-reader and voiceprint models run on the CPU.

`models.verifyOnStart: true` reads every file again each time the server starts (an init
container): about a second a gigabyte.

The server's pod waits for the Job to have filled the volume (its first init container) for
`models.waitSeconds`, an hour, and then starts waiting again; the Deployment is given that and
ten minutes more to start before Kubernetes counts it as stalled (`progressDeadlineSeconds`,
otherwise ten minutes in all: filling the volume with the hybrid engine's part takes longer,
12 minutes on a kind cluster, and `kubectl rollout status` would give up on it). A fill that
takes longer, on a slow line, wants more.

The server counts a part only at the revisions its image pins, and an environment only if it was
made for its image, so **an image with other pins needs the Job to run again**, and it does when
the image's tag changes (the Job is named by its pod). An image built again under the same tag
changes neither pod: the Job doesn't run again, and the server, once it starts again with the new
build, waits for it for good. Give each build its own tag, or put something that changes with
each build (its digest) in both `models.fill.podAnnotations` and `app.podAnnotations`, which runs
the Job again and replaces the server's pod. kind's `up.sh` puts the image's ID in both.

Size the volume for what goes in it, and for a bundle (below), twice that while it is unpacked.

### Speaker by speaker (Pandemonium)

The optional Pandemonium engine (desktop/README.md, "Speaker by speaker") tells apart the voices
of a meeting. It runs on a GPU only, in an environment of its own: another PyTorch (2.14, built
for CUDA 13, which wants a node driver of 580 or later) and NeMo, which the image's environment
can't hold. With `pandemonium` in `models.parts` (and `gpu.enabled`: the render stops without
it), the Job makes that environment on the models volume with the image's own Python. It
installs the packages of the image's `docker/requirements-pandemonium.lock` with pip
`--require-hashes --no-deps`, NeMo as GitHub's archive of its commit and Pandemonium's code
likewise, each file checked by its SHA-256; lists every file of the environment with its
SHA-256; and fetches the engine's two models as it does the others. Of all this the image holds
the lock alone, and a C compiler: the cuda image has Debian's gcc and the C library's headers
(212 MB), as Triton, under the engine's PyTorch, builds its CUDA driver module and NeMo's own
Triton kernels with one the first time they are used; without it Pandemonium can't run on a GPU.
What they compile goes in the pod's `/tmp` (`~/.triton`, `/tmp/torchinductor_*`, a few tens of
MB), so the root file system stays read-only. The server is told where the environment's Python
is (`AUDIOCOOL_PANDEMONIUM_PYTHON=/models/pandemonium/venv/bin/python`) and mounts nothing more:
it runs the engine from the read-only volume, offline, as it runs everything else, and offers it
as the model that tells voices apart.

The Job then goes to PyPI (pypi.org, files.pythonhosted.org) and GitHub (github.com,
codeload.github.com) as well as Hugging Face: `models.fill.hfEndpoint` stands in for Hugging
Face only. Made in the image with the Job's limits (2 GiB of memory and a read-only
root), the environment took under four minutes, 3.3 GB of downloads and 6.9 GB of the volume;
pip's temporary files go on the volume, not in the pod's `/tmp`. An image with another Python or
another lock has the Job make it again from nothing (the part leaves the manifest first, so the
server waits rather than start with half of one), and the same image leaves the one there alone.
`verify`, and `models.verifyOnStart`, read every file of it again: about 35 seconds.

### Speaker by speaker, where people talk at once (the hybrid engine)

The optional hybrid engine (desktop/README.md, "Speaker by speaker") transcribes a meeting with
three models together: Nemotron 3 Diarization says who speaks when, SE-DiCoW writes the
stretches where people talk at once, and Cohere Transcribe 2.0 writes everything else; the
Qwen3 aligner, in the server's own environment, times the words. Each of the three runs in an
environment of its own, as each wants another PyTorch and Transformers than the image's. With
`hybrid` in `models.parts` (and `gpu.enabled`: the render stops without it), the Job makes them
on the models volume with the image's own Python, as it makes Pandemonium's, each from a lock in
the image, every package checked by pip against its SHA-256:

- `nemo/` (`docker/requirements-pandemonium.lock`, PyTorch 2.14 and NeMo): Pandemonium's
  packages, without Pandemonium's code, which the diarizer doesn't run;
- `sedicow/` (`docker/requirements-sedicow.lock`, PyTorch 2.13 for CUDA 13, Transformers 4.55):
  PyTorch's builds from PyTorch's index, then setuptools, wheel, Cython and numpy, with which
  the three packages that come as source are built in the environment (meeteval is C++: the
  cuda image has Debian's g++ for it). SE-DiCoW's inference code, BUT Speech@FIT's TS-ASR-Whisper
  as GitHub's archive of one commit, goes beside it with their patch and decoding settings, taken
  from the Pandemonium archive the volume pins already: the patch is applied by the Job itself (the
  image has no `patch`), hunk by hunk where it says and nowhere else, and each file it changes
  must then have the SHA-256 `patch -p1` gives it;
- `cohere/` (`docker/requirements-cohere.lock`, PyTorch 2.8 for CUDA 12.8, Transformers 5.27):
  every package as it was built.

The server is told where the three Pythons are (`AUDIOCOOL_NEMOTRON_PYTHON`,
`AUDIOCOOL_SE_DICOW_PYTHON`, `AUDIOCOOL_COHERE_PYTHON`: `/models/<nemo, sedicow, cohere>/venv/bin/python`)
and mounts nothing more; it offers the hybrid once all three are there, as the model that tells
voices apart and one to transcribe with. The part's models are fetched and checked as the
others are; none of them is Parakeet, and nothing of Pandemonium's is on the volume unless
`pandemonium` is named too, which then has an environment of its own. With both parts, the
hybrid runs Pandemonium as well, for who spoke Cohere's words (desktop/README.md, "The hybrid",
rule 5), and its name ends "+ Pandemonium"; Pandemonium is then on offer by itself too. Each environment is made
once, and made again from nothing only when the image's Python, its lock or its code differ
(the part leaves the manifest first, so the server waits); `verify` reads every file of the
three again. The Job goes to PyPI, PyTorch's index (download.pytorch.org) and GitHub as well as
Hugging Face. On a kind cluster (`up.sh --gpu --hybrid`) it took 12 minutes for the part (its
10.8 GB of models, then about three minutes for each environment), longer than Kubernetes gives
a Deployment to make progress by default, which is what `models.waitSeconds` (above) is for.

The three workers and the aligner run in the server's container, so its memory limit
(`app.resources.limits.memory`) has to hold them as well as the server, and the page cache of the
files they read (the models and the environments' libraries) counts towards it too. On the kind
cluster, with a limit of 48Gi, the container reached 19.1 GiB (`memory.peak`) while Qwen3-ASR and
then the hybrid transcribed a 2-minute AMI excerpt: at that peak 16.6 GiB was page cache and 2.5
GiB the processes' own (anonymous) memory, which was 3.1 GiB at its highest (sampled every half
second). In the 4.4 minutes the server worked on AMI's longest meeting (49.5 minutes long) before
that run was cut short, its processes' own memory reached 4.0 GiB; the rest wasn't measured
(`docs/EVALUATION.md`, "Speaker by speaker and summaries, in a cluster"). To hold all of it as
measured, give the server 24Gi: the page cache's 16.6 GiB and the processes' 4.0 GiB, with some
room. With less, the container fills its limit with page cache and stays at it while the hybrid
runs, the kernel taking page cache back as more is read (not measured with the hybrid; on a kind
cluster, see "Trying it on this machine" for what that can do); the processes' own memory needs
about 4 GiB, which the default 8Gi holds. The kind cluster's GPU values give the server 48Gi.

Unless something else is named, the server transcribes with the first of its speech models that
is there, never with a model that tells voices apart, so with the hybrid on the volume people's
recordings are still written by the speech model and only their voices told apart by the hybrid,
until each of them chooses the hybrid in Settings. `models.default: hybrid` makes it everybody's
default from the start (the server is told so in `AUDIOCOOL_DEFAULT_MODEL`): their recordings,
uploads and phones get it until they choose another in Settings, where the choice is their own.
The render stops if `models.default` names `hybrid` or `pandemonium` without that part in
`models.parts`; another model the server doesn't have gives way to its own choice.

### No internet

Where the cluster can reach Hugging Face through a mirror, `models.fill.hfEndpoint` names it.
Where it can reach nothing, carry the models in as a **bundle**, made on a machine that can:

```sh
cd desktop
python -m audiocool_desktop.model_volume bundle --out audiocool-models.tar text-reader voiceprint \
    --speech nvidia/parakeet-tdt-0.6b-v3@541d1f99c6b0c3cd0b11a95167540bb8edefd82b
# writes audiocool-models.tar and audiocool-models.tar.sha256
# --from-cache ~/.cache/huggingface/hub copies what a Hugging Face cache holds instead of downloading it
```

Then either put the bundle where the cluster can fetch it over http(s) and set
`models.fill.source: bundle`, `models.fill.bundle.url` and `models.fill.bundle.sha256`; or set
only `models.fill.source: bundle`, and the Job waits for it to be copied into its pod, the
`.sha256` last:

```sh
pod=$(kubectl -n audiocool get pod -l job-name=<the models Job> -o name | head -1)
kubectl -n audiocool cp audiocool-models.tar      ${pod#pod/}:/models/.incoming/audiocool-models.tar
kubectl -n audiocool cp audiocool-models.tar.sha256 ${pod#pod/}:/models/.incoming/audiocool-models.tar.sha256
```

The Job checks the bundle's SHA-256, unpacks it beside what the volume has, checks every file,
moves them in, and then checks that the volume holds what the values name. A bundle that doesn't
check out changes nothing. Until the volume holds all of it, the Job waits for the next bundle,
copied in the same way once the one before is unpacked (`/models/.incoming` is gone then): the
models can come as several bundles of some parts each, carried in one after another
(`deploy/kind/carry-bundle.sh` does that on the kind cluster). A volume that holds it all already
needs none. The image itself has no model in it, so it is all the cluster needs from outside
besides the bundles.

`deploy/airgap/pack.py` writes a package of everything for a network without the internet: the
images, this chart packaged, the manifests and tools of the kind setup, a bundle per part of the
models volume and per speech model, and the source, with a README of its own that says how to use
it (`deploy/airgap/README.md`).

A bundle with `pandemonium` in it is made in the image the cluster runs, as the environment in
it is made with that image's Python; one made with another Python is refused before anything in
the volume changes. It is about 10 GB, and wants that much room again where it is made (here a
folder `bundle` that the image's user, 10001, can write to):

```sh
docker run --rm -e HF_HUB_OFFLINE=0 -v "$PWD/bundle:/out" audiocool-desktop:1.1.0-cuda python -m audiocool_desktop.model_volume \
    bundle --out /out/audiocool-models.tar --work /out text-reader voiceprint pandemonium \
    --speech Qwen/Qwen3-ASR-1.7B-hf@bcd2b5b7f32b480ab5790554cfa8347f246a14f3 \
    --speech Qwen/Qwen3-ForcedAligner-0.6B-hf@c07281df297b9905d24a508279258cccf987a064
```

## GPUs

```yaml
image:
  tag: 1.1.0-cuda
gpu:
  enabled: true            # asks for gpu.resourceName (nvidia.com/gpu) × gpu.count
  count: 1                 # or 2: see below
  runtimeClassName: nvidia # if the cluster's GPU nodes need one
nodeSelector: {nvidia.com/gpu.present: "true"}
tolerations: [{key: nvidia.com/gpu, operator: Exists, effect: NoSchedule}]
models:
  parts: [text-reader, voiceprint, summaries]
  speech:
    - {repo: Qwen/Qwen3-ASR-1.7B-hf, revision: bcd2b5b7f32b480ab5790554cfa8347f246a14f3}
    - {repo: Qwen/Qwen3-ForcedAligner-0.6B-hf, revision: c07281df297b9905d24a508279258cccf987a064}
    - {repo: nvidia/parakeet-tdt-0.6b-v3, revision: 541d1f99c6b0c3cd0b11a95167540bb8edefd82b}
summaries:
  enabled: true            # the summary model, on the same GPU (14.8 GB of its memory)
```

With `summaries.enabled` the server's summaries folder is the pod's own, with llama.cpp and the
model mounted into it read-only from the models volume (which must then allow running a program
from it). Without a GPU, leave summaries off: the summary model doesn't run on a CPU.

**Two GPUs go to the one server pod** (`gpu.count: 2`), not a pod each: the server is one pod
(its job queue is one SQLite file and its volumes are mounted by one pod at a time), and it
places each model it loads on the GPU with the most free memory at the time (`gpus.py`), the
speech model and the summary model each in turn, so that with both loaded they are on
different GPUs. A second server pod would be a second server, with its own queue and volumes,
which the app doesn't share. The CUDA image's PyTorch (2.8, built for CUDA 12.8) runs on Ampere
cards such as the RTX A5000 (sm_86) and needs a node driver new enough for CUDA 12.8 (570 or
later).

**GPUs that other programs use too** (`gpu.waitForRoom: true`): where the pod's GPUs are shared (the
device plugin's time-slicing, or programs on the node outside the cluster), a model loaded on a GPU
without room for it can push their work there out of memory, and the server does that unless told
not to: where no GPU has room, it waits up to 20 seconds for one to have it, then loads the model on
the one with the most free memory anyway. With `gpu.waitForRoom` (which sets
`AUDIOCOOL_GPU_WAIT_FOR_ROOM` in the server's container) it never loads a model on a GPU that hasn't
room for it. A job that wants one waits until a GPU has room, as long as that takes, put off and
tried again meanwhile so that the jobs after it go on, and its step on the Jobs page says so
("Waiting for room on a GPU: 9.1 of the 12.0 GB it needs are free"); cancelling the job ends the
wait. A job for a model whose budget no GPU here can hold (Qwen3-ASR's 12 GB on a 12 GB card, some
of whose memory is never free) fails at once, saying so, where without the setting the model would
be loaded after 20 seconds. A recording goes on while its live text waits, and the Record page says
so. A reply for the phone is refused after 20 seconds (503, "try again shortly"), and the phone uses
its own model. Where room comes free, what waited looks again after a random half second to three
seconds before it loads, so that two servers waiting on one GPU don't both take it: that narrows the
race between separate programs but can't close it, the less so as a model's memory peaks well after
it has been loaded. What a person sees is in the desktop's README ("Waiting for room instead", under
Hosting it on a server).

**A GPU kept for the server** (`gpu.hold`, which sets `AUDIOCOOL_GPU_HOLD` in the server's
container): between two jobs the server otherwise holds nothing of its GPUs, and another program on
a shared GPU may take what the next job needs. With `gpu.hold: true` the server keeps one GPU's
memory for itself: as it starts it takes all that is free of the GPU with the most free memory, but
half a gigabyte, and every two seconds what has come free since, puts its own models there before
any other GPU while it has room for them, and gives the memory to its own models as they load and to
its own programs (the hybrid's parts, Pandemonium, the summary model) as they start, taking it back
as they end. Other programs on that GPU find it full for as long as the pod runs, so it is for a GPU
that is the server's to take. To hold another GPU than the one with the most free memory, give its
UUID or the start of one (`gpu.hold: GPU-1a2b`, as `nvidia-smi -L` lists them); a number names none.
It holds one GPU: with `gpu.count: 2` the other is shared as before. While a model has room from the
hold, or a program of the server's runs, the hold takes nothing more, and what such a program
doesn't use of its share is free to others while it runs; one that runs out of memory with its share
is run once more with all the hold has. Where nothing can be held (no CUDA, no nvidia-smi, a GPU the
pod doesn't have), the log says so and the server runs without. It goes with `gpu.waitForRoom`: what
the hold has counts as room for what waits. The rest is in the desktop's README ("Holding a GPU",
under Hosting it on a server).

Without a GPU, set `app.threads` to the CPUs the pod is given: PyTorch otherwise starts a thread
for every core of the node, whatever the pod's limit.

Without a GPU, size the server's memory (`app.resources.limits.memory`) for two speech models at
once. While somebody records, the live text has the server's loaded model on the processor, and
a job of somebody else's that runs beside it loads a second model, its own, for as long as it
runs; nothing checks first whether it fits. With Parakeet for both, the server's container
reached 1.0 GiB at most in one run of two people at once on the kind cluster and 2.5 GiB in
another (`docs/EVALUATION.md`, stage 1e; the figure counts the model files the kernel keeps in
memory as well). A larger model a person may choose adds its own weights: Qwen3-ASR 1.7B and its
aligner, 2.3 billion weights of four bytes each on the processor, are about 9 GB more. A pod that
goes over its limit is stopped, and everybody's recordings and jobs with it.

## The way in

- **Ingress** (`ingress.enabled`), or a **Gateway API HTTPRoute** (`httpRoute.enabled`, with
  `httpRoute.parentRefs` naming the platform's gateway), or neither (point your own at the
  Service `<release>-audiocool-oauth2-proxy`, port `service.port`). Not both.
- The proxy has people sign in at the provider, whatever their groups, and the server turns away
  whoever is in neither, on every request. The proxy is given no `--allowed-group` on purpose: a
  browser sign-in of somebody who has left the users group then reaches the server, which stops
  their phone's code and agents' token at once (`app.tokensLapseDays`); turned away at the
  proxy, it never would, and they would work on until the days run out. The proxy passes the
  server the access token (`X-Forwarded-Access-Token`), never the ID token (`--pass-authorization-header` is left off,
  and the chart refuses it in `oauth2Proxy.extraArgs`). Requests to the paths in
  `oauth2Proxy.apiRoutes` (`/ui/api/`, `/api/`, `/mcp`) get 401 rather than a sign-in page. A
  program with a provider token in `Authorization: Bearer` gets through, and the server checks
  it again. The paths in `oauth2Proxy.skipAuthRoutes` pass with no sign-in at the proxy: the
  server's `/healthz` and `/readyz`, the phone's API (`/api/`, unless pairing is off: below) and
  the agents' endpoint (`/mcp`), where the server takes each person's own pairing code or agent
  token in `Authorization: Bearer` and checks it itself (or a provider token, which it
  verifies). On those the proxy drops any `X-Forwarded-Access-Token` a client sent
  (`--skip-auth-strip-headers=true`, which the chart sets and won't let `extraArgs` undo).
  Every other path needs the proxy's sign-in.
- **Pairing off** (`app.pairing: false`), for a deployment where nobody uses the phone app: the
  server is told so (`AUDIOCOOL_PAIRING=off`) and pairs no phone. Nobody is offered a Pair page,
  a pairing code or anything of a phone, admins included, and the server answers every path of
  the phone's API 403 ("pairing with a phone is off on this server"), whatever token it carries,
  the code of a phone paired before included (the desktop's README, "Without phones"). The proxy
  then lets none of `/api/` through without a sign-in: the chart leaves `^/api/` out of
  `oauth2Proxy.skipAuthRoutes`, whatever they are set to, and refuses any other route there that
  would let a path of the phone's API through (read as the proxy reads one, `METHOD=` and
  `METHOD!=` too). `/api/` stays among `apiRoutes`, so it is answered 401 rather than sent to sign
  in, and the health checks and `/mcp` pass as before. The chart refuses `--no-pairing` in
  `app.extraArgs` and `AUDIOCOOL_PAIRING` in `app.extraEnv`: the proxy's routes follow
  `app.pairing` alone. Agents are as before, and only their tokens lapse
  (`app.tokensLapseDays`).
- **A sign-in page left open** still signs the person in for `oauth2Proxy.cookieCsrfExpire` (a
  day) after it was opened, and two begun at once (two tabs) both do: the proxy gives each
  sign-in a cookie of its own, named by its state (`--cookie-csrf-per-request`, ten at most,
  the oldest going first). With oauth2-proxy's default, one cookie kept for 15 minutes, a page
  left open overnight, or the first of two, was answered 403 once the password was given.
- The proxy believes no `X-Forwarded-*` header unless `oauth2Proxy.trustedProxyIps` names whose
  (the ingress controller's pods): with `--reverse-proxy` on and none named, oauth2-proxy
  believes anybody's, and matches `skipAuthRoutes` against a caller's own `X-Forwarded-Uri`, so
  that `X-Forwarded-Uri: /api/x` would take any path past its sign-in (the server would still ask
  for a token). Every address the proxy sends people to is set, so nothing needs them: leave
  `trustedProxyIps` empty. A controller named there passes on a client's own `X-Forwarded-Uri`
  unless it sets that header itself, and ingress-nginx passes it on (its `proxy-set-headers`
  ConfigMap can set it to `$request_uri`; that hasn't been tried here). So the chart takes
  `trustedProxyIps` only with `oauth2Proxy.trustedProxySetsForwardedUri: true`, your word that
  each controller named sets it, and never a network of every address (`/0`).
- `oauth2Proxy.extraArgs` comes after the chart's own flags, and oauth2-proxy takes the last of a
  flag given twice, so the chart refuses there the flags that decide who gets past the proxy and
  what it believes, which are its own: `--allowed-group`, `--allowed-role` and the old Keycloak
  provider's `--keycloak-group` (the server checks the groups, so that it sees a person who has
  left the users group and stops their codes), `--provider` and `--oidc-issuer-url`,
  `--email-domain`, `--reverse-proxy`, `--trusted-proxy-ip`, `--trusted-ip`, `--skip-auth-route`,
  `--skip-auth-regex`, `--upstream`, `--config` and `--alpha-config`, with the secrets' and the
  tokens' flags. A `--whitelist-domain` there is taken (the kind cluster needs one for its port),
  and adds to where the proxy may send a browser after sign-in and sign-out: the sign-out's `rd`
  below can then send the person's ID token to that domain too, so name only AudioCool's own host.
- Every value the chart renders into a container is quoted or held to a pattern by the schema
  (the images' repositories and tags among them), so that none can end its line and add a key
  of its own, such as an environment the guards above don't see.
- `app.publicUrl` is the address the Pair page shows the phone (`AUDIOCOOL_PUBLIC_URL`; by
  default the base of `oauth2Proxy.redirectUrl`, or `https://<host>`). `app.trustedProxies`
  names the addresses whose `X-Forwarded-For` the server believes (`AUDIOCOOL_TRUSTED_PROXIES`):
  the proxy's pods, whose addresses change, so in practice the cluster's pod network, which
  with `networkPolicy` on reaches the server only from the proxy.
- **Sign out** ends the provider's session too, not just the proxy's cookie. The page's Sign out
  goes to the proxy's `/oauth2/sign_out`, which clears its cookie and, from the proxy itself,
  calls the provider's end-session endpoint with the person's ID token
  (`--backend-logout-url`, by default
  `<issuer>/protocol/openid-connect/logout?id_token_hint={id_token}`, Keycloak's; set
  `oauth2Proxy.endSessionUrl` for another provider, or `oauth2Proxy.endProviderSession: false`
  to leave the provider's session alone). Going back to AudioCool then asks for the password
  again. The browser is sent back to `/` on AudioCool's own host, so no other host is added to
  the proxy's allowed redirects. A copy of the proxy's cookie taken before signing out works
  until the proxy next renews its token (`oauth2Proxy.cookieRefresh`), when the provider refuses.
  oauth2-proxy puts the person's ID token in place of `{id_token}` in the `rd` it sends the
  browser to, as well as in the end-session address, and takes as `rd` a path on AudioCool's own
  host, or an address on that host with `http://` or `https://`: so a link to
  `/oauth2/sign_out?rd=/%7Bid_token%7D` that somebody is given signs them out and lands their
  browser on `/<their ID token>`, which their history and the proxy's and ingress's request logs
  then hold, until it expires; and one with `rd=http://<host>/%7Bid_token%7D` sends the token
  there unencrypted, on port 80, unless the browser already has the host's HSTS. So send HSTS
  from the ingress (ingress-nginx does when it ends TLS). The chart can't stop either; the token
  can't be sent to another host (unless a `--whitelist-domain` in `oauth2Proxy.extraArgs` names
  one), and the server refuses an ID token in place of an access token, so it opens nothing here.
- With sign-in on, the kubelet checks the server at `/healthz` (started, alive) and `/readyz`
  (ready), which need no token; `app.probePath` sets one path for all three, for an image whose
  server has neither.
- The server fetches the provider's keys over https only; the chart refuses an http
  `auth.oidc.jwksUrl` or `auth.oidc.issuerUrl` unless `auth.oidc.insecureHttp` is set, which is
  for a test cluster's provider (the kind cluster's). `auth.oidc.jwksFile` instead names a
  ConfigMap holding the provider's JWK Set (`key`, by default `jwks.json`), for a server that
  fetches nothing; the keys are then changed by changing the ConfigMap and restarting the
  server. Not both.
- `https: false` only for a test cluster: browsers give the Record page the microphone only over
  HTTPS, and the session cookie is then sent over plain HTTP.
- `auth.oidc.caBundle` names a ConfigMap with the provider's CA, for a provider whose certificate
  a private CA signed; both the proxy and the server trust it.
- The proxy waits up to an hour for the server, for uploads; an Ingress or gateway in front needs
  a body size and timeout to match (`nginx.ingress.kubernetes.io/proxy-body-size: "0"`, and
  `proxy-read-timeout`).

## Sign-in pages in AudioCool's look

Keycloak's pages on the way in (signing in, the new password of a first sign-in, signing up where
the realm takes sign-ups, the pages that say what went wrong, signing out) can be in AudioCool's
look rather than Keycloak's: the login theme `audiocool`, in `deploy/keycloak/themes/audiocool`.
It is Keycloak 26's own `keycloak.v2` pages in the app's name, icon, colours and type, dark as
the app is unless the person chose light or their system's setting with the app's theme button
(which the pages read where Keycloak is at the app's own address, behind a front that serves
both; elsewhere they are dark), with the app's words for signing in, up and out. It shows AudioCool where Keycloak would show the realm's name, loads
no font and nothing from another address (so it needs no internet), and has no page template of
its own, so the pages' fields and buttons are Keycloak's as they are. The kind cluster's Keycloak
has it ([An instance people keep](#an-instance-people-keep)). For a Keycloak of your own:

1. **Put it in Keycloak**, as a folder or as a JAR:
   - the folder, copied to `/opt/keycloak/themes/audiocool` (in an image of your own:
     `COPY deploy/keycloak/themes/audiocool /opt/keycloak/themes/audiocool`);
   - or a JAR, the way Keycloak's guide to themes has a theme kept in production:
     `python3 -I deploy/keycloak/theme-jar.py` makes `audiocool-theme.jar` (Python's own library,
     no Java; the same folder makes the same JAR byte for byte, and it prints its SHA-256), which
     goes in `/opt/keycloak/providers/`, followed by `kc.sh build` for a Keycloak started
     `--optimized` (a plain `kc.sh start` builds it in as it starts). The Keycloak Operator takes
     an image of your own made so (`spec.image`).

   Keycloak reads a theme as it starts, and in production mode keeps what it read, so start it
   again after putting the theme in or changing it. Browsers keep a theme's files up to 30 days,
   at an address Keycloak makes anew each time it is built (a new image, `kc.sh build`, or a
   plain start that builds): after a plain restart of a Keycloak built before, browsers may go on
   showing the old look until then.
2. **Set the realm to it**: *Realm settings*, *Themes*, *Login theme* `audiocool` (`kcadm.sh
   update realms/<realm> -s loginTheme=audiocool`). In a realm other applications share, set it on
   the proxy's client instead (*Clients*, the client, *Login settings*, *Login theme*), and only
   AudioCool's sign-in has the look. A realm or client set to a theme its Keycloak hasn't got gets
   Keycloak's own pages, so put the theme in first.
3. **Name the realm AudioCool** (*Realm settings*, *General*, *Display name*), as the kind realm
   has it: the theme's pages say AudioCool whatever the realm is called, but in a language other
   than English (where the realm has more than one) their words are Keycloak's own, which name the
   realm by its display name, and so do Keycloak's emails and its account console.
4. **A hint under the email field** of the sign-up form, such as which addresses the realm takes:
   the email attribute's `inputHelperTextAfter` annotation in the realm's user profile (*Realm
   settings*, *User profile*, `email`, *Annotations*), whose value is the words, or `${key}` with
   the key's words in the realm's *Localization*. The theme puts it under the field in the app's
   look; its words are the deployment's, and the theme has none of them. A refusal (an address
   the realm doesn't take, by the email's validators) is shown under the field in the app's
   error colour.

The theme's own words are in `login/messages/messages_en.properties`; a realm's *Localization*
texts take their place, key by key. `desktop/tools/signin_look_check.py --keycloak <address>
--realm <realm>` opens the pages in Chrome and checks them, light and dark: the name, the
colours against `app.css`, contrast, the keyboard's focus, and that nothing is fetched from
another address.

## NetworkPolicies

`networkPolicy.enabled` makes three:

- the **server** is reached only by the proxy's pods (or, without the proxy, by what
  `networkPolicy.ingressFrom` names), and reaches only DNS and what `networkPolicy.egressTo`
  names: the provider's keys, which the server fetches to verify tokens (`auth.oidc.jwksUrl`
  points it at an address inside the cluster). It needs no internet;
- the **proxy** is reached by what `networkPolicy.ingressFrom` names (the ingress controller's or
  gateway's namespace); it reaches the provider and the server;
- the **models Job** is reached by nothing; it may go anywhere to download, and nowhere but DNS
  when it waits for a bundle copied in.

With them on and sign-in on, the chart refuses an empty `networkPolicy.egressTo` unless
`auth.oidc.jwksFile` is set: the server would otherwise have no way to the provider's keys and
would turn everybody away. With teams on (below), it refuses an empty one whatever the keys: the
server calls Keycloak's admin API. The copy-in Job, when there is one, gets a policy of its own
that lets nothing in or out (`kubectl cp` and `exec` go through the kubelet, not the pod's network).

## Teams

With `teams.enabled`, people make teams of their own inside AudioCool and run them themselves
(`desktop/README.md`, "Teams", says what each may do, and the routes). A team is a group at
Keycloak directly under `teams.parentGroup` (`/audiocool-teams`), such as
`/audiocool-teams/research`, and its owners are the members of its subgroup `owners`. So an admin
sees and changes every team, its members and its owners in Keycloak's console like any group, and
people's tokens name their teams as they name their other groups. The server makes the changes
through Keycloak's admin API, as a client of its own, and decides each from what Keycloak has at
that moment: whether the person asking owns the team or is an admin, whether the person put on it
is switched on and directly in the users group (any other id is "no such login"), and whether the
group named is a team at all. It changes nothing that isn't under the parent. One person makes at
most `teams.maxPerPerson` teams (20; admins any number): each team keeps, as attributes of its
group, who made it and its name's key, and two names are one name when they are the same under
Unicode's compatibility forms and case folding ("Research", "RESEARCH" and "ｒｅｓｅａｒｃｈ").
What was shared with a team is dropped when the team is deleted, and again before a team of that
name is made, so a new team never has an old one's meetings.

A change of who is on a team counts at once on the Teams page. Sharing goes by the groups in a
person's token, which the proxy renews every `oauth2Proxy.cookieRefresh` (4 minutes) at their
next request, and Keycloak writes the groups afresh each time: so for what is shared with a team,
a change counts within about that long. A request let in by a person's agent token names no
groups: for it the server reads that person's groups from Keycloak through the same client, each
reading kept for a minute at most, and where it can't (Keycloak not answering, the login switched
off or not directly in the users group) the person counts as in no group.

**At Keycloak** (26.8; the kind cluster's realm, `deploy/kind/realm.json`, has all of it):

1. The parent group, `/audiocool-teams`, made by an admin.
2. A client for the server alone (`teams.clientId`, `audiocool-teams`): *Client authentication*
   on, *Service accounts roles* on, every flow off, and the client scope `kc-admin-api` among its
   default scopes (Keycloak 26.8 takes a token on its admin API only for that audience), with
   `basic`. Its secret goes in a Secret (`teams.existingSecret`, under `teams.secretKey`), which
   the server reads as a file each time it signs in, so a new secret is taken up without a restart:

   ```sh
   umask 077; printf %s '<the client secret>' > teams-secret     # (with an editor, to keep it out of the shell's history)
   kubectl -n audiocool create secret generic audiocool-teams --from-file=client-secret=teams-secret
   rm teams-secret
   ```

3. **No role** for its service account, not one of `realm-management`'s. What it may do comes
   from the realm's fine-grained admin permissions, version 2 (*Realm settings*, *Admin
   permissions* on; then *Permissions*), each of type Groups and decided *Unanimous*, with two
   user policies that name the client's service account (`service-account-audiocool-teams`): one
   positive (`AudioCool's teams client`), one negative (`never AudioCool's teams client`). An
   allow applies the positive one. **A deny applies both**: the positive one fails for everybody
   but the service account, and the negative one for the service account, so it lets nobody in.
   Never give a deny the negative policy alone. A negative policy permits everybody it doesn't
   name, so such a "deny" gives its scopes to every login of the realm, and any login can use
   Keycloak's admin API: the realm's admin console signs anybody in, and its token is one for the
   API. (An earlier kind realm had such denies: every login could move the users group under the
   admins group. `deploy/kind/check.py` now tries it as grace and mallory.)

   | | Groups | Scopes | Policies | For |
   |---|---|---|---|---|
   | allow | the users group | view, view-members, manage-membership-of-members | the client's | the login search reads the users group's members, and only its own people's memberships can change: nobody else can be put on a team |
   | allow | the parent | view, view-members, manage | the client's | teams are made under it |
   | allow | all groups | view, view-members, manage-membership, manage | the client's | every team is made later, so no permission can name it: seeing the teams, who is on them, changing their members and owners, making each team's `owners` group, an admin's deleting a team; and reading the groups of anybody in one: the asker's before each change, a person's for their agent's requests |
   | deny | the users group, the admins group | manage, manage-membership | both | nobody put in or taken out of them, and neither changed |
   | deny | the parent | manage-membership | both | nobody put in the parent itself |
   | deny | every group that carries a role, and each other that matters | manage, manage-membership | both | the same for it (the kind realm denies `other-team`) |

4. Nothing of AudioCool's signs in at the realm's own command-line client, `admin-cli`, which
   takes any login's password for a token of the admin API: turn its *Direct access grants* off
   (the kind realm has it so, and `login.sh teams` sets it in a kept realm). That is a second
   wall only; the admin console's sign-in stays, and what keeps people out is that no permission
   permits them.

**Why that wide, and what the secret can do.** Keycloak 26.8's permissions name groups by id, or
all of them, and the scopes that let a group be seen, changed or its members changed (view,
manage, manage-membership) don't reach its subgroups: with only the parent named, the client
makes a team and then can't see it, list its members, give it an owners group or put anybody on
it (tried on Keycloak 26.8.2). The server can't write a permission for each new team either,
which takes manage-realm. So the third permission names every group, and the server's own rule
is what keeps the client to the parent: checked before every change, it looks the group up at
Keycloak, and changes only a team (a group directly under the parent), the team's `owners` group,
and, when somebody is taken off a team, any group under that team they were in.

So keep the client's secret as an admin's password is kept. With it, somebody could, at every
group that isn't denied (a review of teams did each with the secret, on Keycloak 26.8.2):

- put the users group's people in it or take them out, a group that carries a realm role or a
  client's role included, so giving them that role (not `realm-management`'s roles: Keycloak
  hands those on only through an admin who has them);
- rename it, move it or delete it, a group that carries `realm-admin` included; move the parent
  itself; and make new groups at the top of the realm;
- read every group's members, their usernames, names and email addresses with them.

They couldn't make, change or delete a login, set a password, map a role to a group, or put
anybody outside the users group in a group: no permission on users or roles is given. That is
still narrower than `realm-management`'s `manage-users`, which would let the client do all of
that to every login. So **deny the client every group that carries a role** (a realm role or any
client's), as the users and admins groups are denied, and every other group that matters: a deny
of manage and manage-membership on it, with both policies. The server looks at the realm's groups,
at every depth, as it starts (up to 5000), and says in its log which groups outside the parent
carry a role and aren't denied (`Teams: the group ... carries roles (...)`), or that none do.

A specific permission covers only the scopes it names, and its decision comes before the
all-groups one: so a deny names the scopes it takes away, and the scopes it doesn't name still
come from the all-groups permission.

The server reaches Keycloak at the issuer's address, or at `teams.keycloakUrl` (Keycloak's address
before `/realms`: its Service inside the cluster, say), over https unless `auth.oidc.insecureHttp`.
With `networkPolicy.enabled`, `networkPolicy.egressTo` has to let it there. A Keycloak that is slow
or gone holds up teams only: their requests wait on it in four threads of their own at most, and
for five seconds after it couldn't be reached they are told at once that it doesn't answer.

| Server setting | From |
|---|---|
| `AUDIOCOOL_TEAMS_CLIENT_ID` | `teams.clientId` |
| `AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE` | `/etc/audiocool/teams/client-secret`: `teams.existingSecret`'s key `teams.secretKey`, readable by the pod's group only |
| `AUDIOCOOL_TEAMS_PARENT_GROUP` | `teams.parentGroup` |
| `AUDIOCOOL_TEAMS_CREATORS` | `teams.creators`: `users` (anybody in the users group makes a team and is its first owner) or `admins` |
| `AUDIOCOOL_TEAMS_MAX_PER_PERSON` | `teams.maxPerPerson`: the most teams one person makes, 1 to 10000 (20); admins make any number |
| `AUDIOCOOL_TEAMS_KEYCLOAK_URL` | `teams.keycloakUrl`, when set |

The chart refuses teams without sign-in or without the Secret, a parent group that is the users
or admins group or above or under either, an issuer that isn't a Keycloak realm's unless
`teams.keycloakUrl` is set, a `teams.keycloakUrl` with the realm in it, and `AUDIOCOOL_TEAMS_*` in
`app.extraEnv`.

## Sign-up

With `signup.enabled` (and `teams.enabled`, and the proxy), people sign up for AudioCool
themselves on Keycloak's sign-in page (*Register*), with a username and a password of their own
and an address at the deployment's own domains, and each waits until an admin of AudioCool lets
them in. Keycloak sends no mail here, so nothing proves that an address is the person's: the rule
on the domain keeps out an address that plainly isn't the deployment's, and it is an admin who
lets each person in, never their address.

Until then the person's browser gets a page of AudioCool's (403) that says they have signed up and
wait for an admin, with *Check again* and *Sign out*, and nothing of anybody's; turned away, the
page says so. Their requests get 403 with the same words, and nothing is made for them: no space,
no pairing code. *Check again* is a new sign-in at the provider (the proxy's `/oauth2/start`),
which asks for no password while their session there lasts and gives a token that names their
groups as they are then: let in, they are in at once.

An admin sees who waits in Settings, *People* (each person's name, address and when they signed
up), with *Let in* and *Turn away*, and those turned away (when, and by whom); and, beside the menu
of their account at the end of the top bar, how many wait (admins only; read from Keycloak at most
every 30 seconds). *Let in* puts the person in `auth.oidc.usersGroup` through the teams client and
takes them out of `signup.group`. *Turn away* changes nothing at Keycloak: the server keeps it in
its settings folder (`signups.json`, by the login's id), the person stays in the waiting group and
is told they were turned away, and an admin can still let them in. To be rid of a login, an admin
deletes it in Keycloak's console. Somebody who used AudioCool and has left the users group since
is no sign-up: they are refused as before, whatever groups they are in, and aren't listed, since
putting them back is an admin's choice at Keycloak. Nor are a login switched off, a client's
service account (`service-account-*`), or anybody in the users or admins group.

**At Keycloak** (26.8; the kind realm has the group, the default group and the permissions, and
`deploy/kind/login.sh signup` sets the rest, in a test cluster's realm and a kept one's alike):

1. The waiting group (`signup.group`, `/audiocool-signups`), at the top of the realm, with no
   role, and the realm's **default group** (*Realm settings*, *User registration*, *Default
   groups*): Keycloak puts every login made after that in it. That is each sign-up, and also a
   login an admin makes (take it out again; `login.sh add` does) and the service account of a
   client made later (take it out; the server never counts a `service-account-*` login).
2. *Realm settings*, *Login*: *User registration* on.
3. *Realm settings*, *User profile*, the attribute `email`:
   - a validator **pattern**, with the pattern `^[^@\s]+@(example\.com|example\.org)$` (the
     domains, their dots escaped) and as its error message the words a refused address is shown,
     such as `This AudioCool takes addresses at example.com or example.org only.` (Keycloak lowers
     an address before it checks it);
   - the annotation `inputHelperTextAfter`, such as `Use your address at example.com or
     example.org.`, which the sign-up form shows under the address field (Keycloak puts nothing of
     the pattern in the form itself);
   - *Who can edit*: the user only, not admin.
4. *Authentication*, *Required actions*: *Update Email* enabled (not a default action).

Why 3's *Who can edit* and 4: with the pattern alone, Keycloak 26.8 checks every login's address
against it, at sign-in and at each change through the admin API, so a login whose address is at
another domain is stopped at sign-in ("Account is not fully set up") and can't be switched off or
on (each tried on Keycloak 26.8.2). It skips the check where the address can't be changed and
wasn't: with *Update Email* enabled the profile pages show the address read-only (it changes only
on Update Email's own page, held to the rule), and without admin in *Who can edit* the admin API
can't change it. So logins at other domains keep their addresses and sign in as before. The costs:
an admin can't set or change anybody's address in Keycloak's console (the person changes their
own), and a login made without an address, as `login.sh add` makes them, has to give one at the
deployment's domains at its first sign-in.

5. The teams client's permissions ("Teams", above), changed and added to:

   | | Groups | Scopes | Policies | For |
   |---|---|---|---|---|
   | deny | the users group | manage (no longer manage-membership) | both | the group itself is never renamed, moved or deleted |
   | allow | the users group | manage-membership | the client's | *Let in* puts a person in it |
   | allow | the waiting group | view, view-members, manage-membership, manage-membership-of-members | the client's | the list of who waits; taking somebody let in out of it; and changing the groups of its people, which with the row above is what lets the client put a person waiting in the users group, and nobody else |
   | deny | the waiting group | manage | both | the group itself is never renamed, moved or deleted |

**What the secret can do besides** what "Teams" says (each tried with the client's token on
Keycloak 26.8.2): take anybody out of the users group (Keycloak's manage-membership on a group
goes both ways), which shuts them out of AudioCool until an admin puts them back; put anybody
waiting in the users group, as *Let in* does; put anybody waiting in a group that isn't denied,
as it could the users group's people before; and put the users group's people in the waiting
group, which gives them nothing (the server goes by the users group). The server only ever does
the second: *Let
in* puts a person waiting in the users group and takes them out of the waiting group, and only
somebody directly in the users group goes on a team. Deny the client every group that carries a
role, as for teams.

**The proxy.** A sign-up's address is unverified, which oauth2-proxy turns away by default: with
`signup.enabled` the chart gives it `--insecure-oidc-allow-unverified-email=true` (unless
`oauth2Proxy.extraArgs` has it already). Nothing here goes by address: the proxy takes any
(`--email-domain=*`), and the server checks the groups and keys each space by the subject.

The domains are Keycloak's alone: changed in the user profile (3) they count at once, and the
server needn't start again. With none, turn *User registration* off. In the kind cluster,
`deploy/kind/login.sh domains` says them, and `login.sh domains add|remove|set DOMAIN...` changes
them, registration with them.

| Server setting | From |
|---|---|
| `AUDIOCOOL_SIGNUP_GROUP` | `signup.group`, with `signup.enabled` |

The chart refuses sign-up without teams or without the proxy, a waiting group that isn't a full
path or that is the users group, the admins group or the teams' parent or above or under one,
and `AUDIOCOOL_SIGNUP_*` in `app.extraEnv`. The server refuses to start with
`AUDIOCOOL_SIGNUP_GROUP` and without sign-in or the teams client.

## Moving a library in

One person's library from the single-user app (its sessions, voice library and own settings) is
moved into their space by the copy-in Job, in the server's image. It needs the person's subject
at the provider (`sub`: in Keycloak, the user's ID), their username there, and the chart's own
issuer, and it takes
nothing that lets anybody in: the single-user app's pairing code and agent token are left out,
and the person pairs their phone again with the code their space has. The server runs while the
library is copied into the Job's pod and checked; it is stopped only while the copy into the
space is made, which takes seconds to minutes for the size of the library.

1. Where the single-user app's folders are (only Python's standard library is needed):

   ```sh
   python3 deploy/helm/audiocool/files/copy-in.py pack \
       --from-home ~/.config/audiocool-desktop --from-library "$HOME/AudioCool Library" --out copy-in.tar
   # writes copy-in.tar and copy-in.tar.sha256, readable by you alone
   ```

2. Start the Job, for that person:

   ```sh
   helm upgrade audiocool deploy/helm/audiocool -n audiocool --reuse-values \
       --set copyIn.enabled=true --set-string copyIn.subject=<their sub> --set-string copyIn.username=<their username>
   kubectl -n audiocool wait --for=condition=Ready pod --timeout=300s \
       -l app.kubernetes.io/component=copy-in,app.kubernetes.io/instance=audiocool
   pod=$(kubectl -n audiocool get pod -l app.kubernetes.io/component=copy-in,app.kubernetes.io/instance=audiocool \
       --field-selector=status.phase=Running -o name)
   kubectl -n audiocool cp copy-in.tar        ${pod#pod/}:/incoming/copy-in.tar        -c copy-in
   kubectl -n audiocool cp copy-in.tar.sha256 ${pod#pod/}:/incoming/copy-in.tar.sha256 -c copy-in
   kubectl -n audiocool logs -f ${pod#pod/}     # until "checked and unpacked"
   ```

   The Job checks the tar's SHA-256 (a copy cut short is deleted, and it waits for another),
   unpacks it into its own `emptyDir` (`copyIn.sizeLimit`), taking only folders and files (no
   links), and deletes the tar. Then it says whose the space of that subject is ("the space is
   <username>'s", or that there is none yet), before anything is copied: check that it is the
   person's you meant. A space that somebody other than `copyIn.username` has signed in to is
   refused there and then, and the Job ends having copied nothing.

3. Stop the server, tell the Job, start the server again:

   ```sh
   kubectl -n audiocool scale deploy/audiocool --replicas=0
   kubectl -n audiocool wait --for=delete pod -l app.kubernetes.io/component=server --timeout=300s
   kubectl -n audiocool exec ${pod#pod/} -c copy-in -- touch /incoming/go
   kubectl -n audiocool logs -f ${pod#pod/} -c copy-in    # until the Job ends: what it copied, or why it failed
   kubectl -n audiocool get job -l app.kubernetes.io/component=copy-in    # Complete, or Failed
   kubectl -n audiocool scale deploy/audiocool --replicas=1
   helm upgrade audiocool deploy/helm/audiocool -n audiocool --reuse-values --set copyIn.enabled=false
   rm copy-in.tar copy-in.tar.sha256     # the whole library, every meeting of it
   ```

A session the space has already (by its id or its folder's name) is left as it is, and so is a
voice library that has somebody in it, and so is each setting the space has (one the person has
set since they signed in); the Job's log says what was copied and what was left. A copy that was
stopped half-way (the pod killed, the volume full) leaves a hidden folder, which the next run
deletes before it copies that session again.
The Job waits up to `copyIn.waitSeconds` (a day) for the tar and the word, in all, and ends
without changing anything if they don't come.

(The log is followed to the Job's end rather than waited on with `kubectl wait
--for=condition=Complete`, which on a Job that failed waits out its whole timeout, with the
server stopped.) Start the server again only once the Job has ended: the copy into the space
reads the space's settings and voice library and writes them over at its end.

**If the Job refuses, or fails.** A Job that refused the space (the wrong subject or username)
or ran out of time has ended, and one still waiting for a tar or the word can be given up; none
of them has copied anything into the space. One that failed during the copy has copied some
sessions (its log says which); the next run leaves those as they are and copies the rest. Take
it out of the release before anything else, start the server again if it was stopped, and wait
for the Job's pod to go:

```sh
helm upgrade audiocool deploy/helm/audiocool -n audiocool --reuse-values --set copyIn.enabled=false
kubectl -n audiocool scale deploy/audiocool --replicas=1
kubectl -n audiocool wait --for=delete pod -l app.kubernetes.io/component=copy-in --timeout=300s
```

Then put right what the Job's log said and start again at step 2 (the `copy-in.tar` made in step
1 serves again; delete it, and its `.sha256`, once you are done or give up: it is the whole
library). Taking the Job out first matters: the Job is named by a hash of everything in its pod
(the subject, the username, the image and the rest) and of its script, so a Job with a value put
right is a new one that Helm puts in the place of the old, but the same values again give the
same Job, which Helm leaves as it is: ended, with no pod to copy into. A Job that was told to
copy and is still running is copying: leave it to end (its log says what it copied) before taking
it out, and change nothing of the release meanwhile, since either stops the copy half-way (which
the next run tidies, as above).

**A library copied in for a subject nobody has.** Where the Job said "there is none yet" and the
subject was a mistake that belongs to nobody, the library is in a space nobody can reach (it
waits for that username's sign-in). The corrected try copies it again into the right space; the
first one is removed by hand, with the server stopped: its folder is named by the key that
`python -m audiocool_desktop.spaces key --issuer <the chart's issuer> --subject <the wrong sub>`
prints, under `spaces/` in the settings volume and in the library volume (`spaces whose` says
whose a space is first, changing nothing: a space somebody has signed in to is theirs).

`deploy/kind/copy-in.sh` does all of this on the kind cluster: it takes an ended Job an earlier
try left out of the release first, and whenever it fails it takes its own Job out again and
deletes the packed library. It leaves a Job that is copying to end, with the server stopped, and
says how to start the server once the Job has ended.
`deploy/kind/check-copy-in.sh` checks it.

## Renaming the realm

Each person's space is keyed by the issuer and their subject (`auth.oidc.issuerUrl`, and their
token's `sub`). A realm renamed in Keycloak keeps every person's subject: Keycloak keeps the
users' ids, passwords and groups, the groups' ids and paths, the clients and their secrets, and
the teams client's permissions. But its issuer is another (`.../realms/<new name>`), and Keycloak
refuses the tokens it gave under the old name, the refresh tokens too. Given the new issuer as it
is, the server would make everybody a new, empty space. So every space of the old issuer is
moved to its key under the new one first, with the server stopped, by `python -m
audiocool_desktop.spaces reissue` in the server's image (of this version or a later one).
Everybody signs in once more afterwards and finds all of theirs: their meetings, what is shared
with them (by name or through a team) and what they share, the admins' openings of their
meetings, their voice library, their settings, and their phone's pairing code and their agents'
token as they were.

The move changes, in the settings volume, each space's folder under `spaces/` (renamed to its new
key, its `space.json` rewritten) and the job queue's owners in `jobs.db`; in the library volume,
each space's folder under `spaces/` (renamed) and each meeting's `audiocool-desktop.json` (which
says whose it is). Nothing else of a meeting is touched and nothing is deleted. Make a safety
copy of those first. While it runs it keeps a record (`spaces/.reissue.json` in the settings
volume): stopped half-way, it is run again with the same `--from` and `--to` and finishes, and
until then the server doesn't open the spaces. Run again after it has ended, it moves nothing.
It refuses, changing nothing, a move to a key that has a folder already (somebody who signed in
under the new issuer before the move, say), and a run while the job queue's database looks open
(a server still running). It says what it did, or would do, by the spaces' keys and counts only:
no name and no title. The same steps the other way round (`--from` the new issuer, `--to` the
old, and the realm's name put back) undo it.

1. The move as a dry run, while everything runs: a pod of the server's image (`image.repository`
   and `image.tag`) with its two volumes, the chart's claims `<release>-settings` and
   `<release>-library` or the `existingClaim`s. It meets the restricted pod security standard,
   and goes beside the server's pod, as volumes one node at a time can mount need:

   ```yaml
   # reissue.yaml
   apiVersion: v1
   kind: Pod
   metadata:
     name: audiocool-reissue
     labels: {app.kubernetes.io/component: reissue}
   spec:
     restartPolicy: Never
     automountServiceAccountToken: false
     enableServiceLinks: false
     securityContext: {runAsNonRoot: true, runAsUser: 10001, runAsGroup: 10001, seccompProfile: {type: RuntimeDefault}}
     affinity:
       podAffinity:
         preferredDuringSchedulingIgnoredDuringExecution:
           - weight: 100
             podAffinityTerm:
               topologyKey: kubernetes.io/hostname
               labelSelector:
                 matchLabels: {app.kubernetes.io/name: audiocool, app.kubernetes.io/instance: audiocool, app.kubernetes.io/component: server}
     containers:
       - name: reissue
         image: registry.example.com/audiocool/audiocool-desktop:<tag>
         command: [python, -m, audiocool_desktop.spaces, reissue]
         args: [--from, "https://sso.example.com/realms/<old name>", --to, "https://sso.example.com/realms/<new name>",
                --home, /settings, --library, /library, --dry-run]
         securityContext: {allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities: {drop: [ALL]}}
         volumeMounts:
           - {name: settings, mountPath: /settings}
           - {name: library, mountPath: /library}
     volumes:
       - {name: settings, persistentVolumeClaim: {claimName: audiocool-settings}}
       - {name: library, persistentVolumeClaim: {claimName: audiocool-library}}
   ```

   ```sh
   kubectl -n audiocool apply -f reissue.yaml
   kubectl -n audiocool wait --for=jsonpath='{.status.phase}'=Succeeded pod/audiocool-reissue --timeout=300s
   kubectl -n audiocool logs audiocool-reissue      # each space's key now and to come, with what is in it
   kubectl -n audiocool delete pod audiocool-reissue
   ```

2. Stop the proxy, so that nobody signs in or is let through from then on, then the server:

   ```sh
   kubectl -n audiocool scale deploy/audiocool-oauth2-proxy --replicas=0
   kubectl -n audiocool scale deploy/audiocool --replicas=0
   kubectl -n audiocool wait --for=delete pod -l app.kubernetes.io/component=oauth2-proxy --timeout=300s
   kubectl -n audiocool wait --for=delete pod -l app.kubernetes.io/component=server --timeout=300s
   ```

3. Rename the realm in Keycloak: its admin console's Realm settings, Name; or its admin API,
   `PUT /admin/realms/<old name>` with `{"realm": "<new name>"}`. A Keycloak that imports the realm
   from a file as it starts needs that file to name the new realm before it next starts: under the
   old name it would import the realm afresh beside the renamed one, with the same ids, which
   Keycloak refuses, and stop.

4. The move: the same pod without `--dry-run` (`kubectl logs` then says each space's counts before
   and after, which are the same). A pod that failed says why in its log; put it right and run it
   again, which goes on from where it stopped.

5. The release under the new issuer, once the proxy has been stopped for its cookie refresh
   (`oauth2Proxy.cookieRefresh`, 4 minutes). A browser's cookie from before is then renewed at
   its first use, which Keycloak refuses, and the person is sent to sign in; brought back sooner,
   the proxy would pass on that cookie's token of the old issuer, which the server answers with
   "sign in again" until the cookie is that old. Give the new issuer, and the new realm's name in
   every other value that has it (`auth.oidc.jwksUrl`, `app.signOutUrl`,
   `oauth2Proxy.endSessionUrl`, where they are set): the upgrade starts the proxy and the server
   again, one pod each, as the chart has them.

   ```sh
   helm upgrade audiocool deploy/helm/audiocool -n audiocool --reuse-values \
       --set auth.oidc.issuerUrl=https://sso.example.com/realms/<new name>
   ```

What a browser kept of a person's meetings (the notices they put away, how they hear a
recording) is kept under their space's key, and so is gone once after the move. An AudioCool
page left open through it says the person is signed out, with *Sign in again*, which goes to the
new realm's sign-in page. A sign-in page left open from before the rename leads nowhere (Keycloak
has no realm of that name any more): opening AudioCool again gives the new one.
`deploy/kind/rename-realm.sh` does all of this on a kept kind instance, its own Keycloak's realm
included ("An instance people keep", below).

## Trying it on this machine

`deploy/kind/` makes a one-node kind cluster with ingress-nginx, a Keycloak with a realm of
invented people (two who may use AudioCool, one of them an admin, and one who may not), a login
to try it with yourself (`admin`, with the password `password`) and a command-line client,
installs this chart against them, and checks it from outside with
real requests: each of the two sends a meeting from their phone's own code and sees only their
own, in lists, search and by id, by page, phone code, agent token and command-line token; the
admin gets the admin settings through the browser and not by a command-line token; the third
gets nothing; and after Sign out, going back asks for the password again.

It runs on the account's own **rootless docker**, never root's. `deploy/kind/host-setup.sh`
sets that up once, without sudo: it first checks what only an administrator can give (the
account's lines in `/etc/subuid` and `/etc/subgid`, cgroup controllers delegated to it, the
kernel modules kind needs, the NVIDIA Container Toolkit) and stops, saying exactly what to ask
for, if anything is missing (`--check` only checks). Then it fetches kind (the release the node
image is made for, by its SHA-256), sets up rootless docker with its data under the home folder,
gives it the GPUs (a CDI spec of them and the NVIDIA runtime with settings of the account's
own: a container gets a GPU only by asking), and tries it with hello-world and a container that
lists the GPUs. It wants 100 GB free under the home folder for docker's data, room for both
images and the models with the GPUs'; with fewer of them, `--free-gb N` wants N instead.

Every kind cluster of the account runs in that one docker, so whatever stops it stops them all.
Where systemd-oomd watches the account's services for memory pressure (Ubuntu's default for
`user@.service`: `ManagedOOMMemoryPressure=kill` above 50 %), it can kill the whole docker
service, every cluster's node with it: a pod that sits at its memory limit (its page cache counts
towards it) can make that pressure, and so does a machine short of memory. Don't leave a server at
its limit here (the hybrid's, above, fills a limit under 24Gi). It happened once on the machine
this was tried on (`journalctl --user -u docker`: "systemd-oomd killed ... process(es) in this
unit"), while a test cluster's server, at 4.2 of its 8 GiB, transcribed a long meeting and the
machine was short of memory. docker starts again by itself, and so do most nodes; one that doesn't
stays stopped until `docker start <cluster>-control-plane`. A GPU cluster's node mounts
`deploy/kind/gpu/node-runtime.toml` from the checkout `up.sh` made it from: with that checkout
gone, docker makes an empty folder in the file's place and the node can't start until the file is
put back there.

```sh
deploy/kind/host-setup.sh           # once
docker build -f desktop/Dockerfile --build-arg FLAVOUR=cpu -t audiocool-desktop:1.1.0-cpu desktop
deploy/kind/up.sh                   # about 5 minutes the first time
deploy/kind/check.sh                # sign-in, sign-out, pods, models, the network closed
deploy/kind/check-copy-in.sh        # a made-up library moved into a person's space
deploy/kind/carry-bundle.sh F R@C   # carry a bundle in, as without the internet
deploy/kind/down.sh                 # takes the cluster and its network away
```

With the GPUs (the `cuda` image, 8.0 GB; `--summaries` adds the summary model, 14.8 GB to fetch,
which wants a second GPU; `--pandemonium` the Pandemonium engine, 9.9 GB, its environment made
by the models Job; `--hybrid` the hybrid engine, 30.6 GB, its three environments made by the
models Job):

```sh
docker build -f desktop/Dockerfile --build-arg FLAVOUR=cuda -t audiocool-desktop:1.1.0-cuda desktop
deploy/kind/up.sh --gpu --summaries
deploy/kind/check.sh                # and then check-gpu.sh, as the server asks for GPUs: the pod has its GPUs; speech and summaries run on them
deploy/kind/up.sh --gpu --pandemonium
deploy/kind/check-gpu.sh MEETING.wav 4   # and Pandemonium tells apart the voices of a recording of several people (4 of them)
deploy/kind/up.sh --gpu --hybrid
deploy/kind/check-gpu.sh MEETING.wav 4   # the hybrid's three environments, and it tells the voices apart and transcribes the meeting
```

The recording for `check-gpu.sh` is one that may be used, such as an excerpt of the AMI corpus
(CC BY 4.0); it is not in the repository, and without one that check is skipped.

`up.sh --no-pairing` installs it with pairing off (`app.pairing: false`, in [The way
in](#the-way-in)), and `check.sh` checks it so, as the server's settings say: the server's page is
told so, nobody is given a pairing code or makes one (an admin neither), the proxy answers the
phone's API 401 for whoever hasn't signed in, and the server answers it 403 for whatever passes the
proxy (a command-line token, a signed-in browser); ada and grace make their meetings with their
pages' import instead of their phones. A values file of one's own given to `up.sh` (`-f`) can say
`app.pairing: false` instead, and an [instance people keep](#an-instance-people-keep) keeps it off
that way, through every run.

`host-setup.sh` makes the NVIDIA Container Runtime this account's docker's default runtime, with
settings of the account's own and a CDI spec of the machine's GPUs, in
`~/.config/docker/audiocool-gpu/` (`AUDIOCOOL_DOCKER_GPU_DIR`), beside the `daemon.json` that
names it. That folder is outside every cluster's state folder on purpose: docker starts every
container with that runtime, so if the folder went, no container would start. `down.sh` never
touches it. To take the GPUs out of docker again: `host-setup.sh --no-gpu`.

`up.sh --gpu` gives kind's node the GPUs as NVIDIA's own kind recipe does: the node asks for them
by a mount, the host's NVIDIA Container Runtime is mounted into it and made a runtime of its
containerd (the RuntimeClass `nvidia`), and NVIDIA's device plugin, its manifest checked by
SHA-256 and its image pinned by digest, offers them to the cluster as `nvidia.com/gpu`. The node's
CDI spec, from which its runtime gives pods their GPUs, is made in the node (the host's runtime
puts some of the driver's files elsewhere in the node than on the host), and each run of `up.sh`
makes both specs again, so that they match the driver as it is then.
`deploy/kind/values-gpu.yaml` asks for two GPUs, with the speech models at pinned revisions.

**On a machine whose GPUs other people use,** give the node only the free ones, by nvidia-smi's
index or by UUID:

```sh
AUDIOCOOL_KIND_GPUS=0 deploy/kind/up.sh --gpu        # or 0,3, or GPU-<uuid>; unset is all
```

The node then asks for those GPUs alone, its CDI spec names only them, the device plugin offers
only them, and the server's pod asks for as many as there are (`gpu.count`); `check-gpu.sh` checks
that the pod's GPUs are among them. (The node, a privileged container, still has every GPU's
device file; its pods have only their own.) A GPU named twice, by its index and its UUID too, is
refused. The cluster keeps the GPUs it was made with: a later `up.sh --gpu` without
`AUDIOCOOL_KIND_GPUS` takes the node's own (from its mounts), and one with another choice is
refused, as a node's GPUs can't be changed (`down.sh` first, then `up.sh --gpu` with the new
choice). A GPU given to the cluster is used only while the server has a model loaded; between
runs, `kubectl --context kind-$AUDIOCOOL_KIND_CLUSTER -n audiocool scale deployment/audiocool
--replicas=0` frees it, and `--replicas=1` brings the server back (so does `up.sh`). Look at the
GPU first (`nvidia-smi`): the cluster doesn't know who else is using it.

**A new image on a cluster that is up** is the same command again: `up.sh` upgrades the release,
and the models Job runs again with the new image, checking the volume it filled before (a build
under the same tag too: `up.sh` puts the image's ID on the Job's pod and the server's):

```sh
docker build -f desktop/Dockerfile --build-arg FLAVOUR=cuda -t audiocool-desktop:<tag>-cuda desktop
AUDIOCOOL_IMAGE=audiocool-desktop:<tag>-cuda deploy/kind/up.sh --gpu
```

**Where there is little room under the home folder** (docker's data is there): with
`AUDIOCOOL_KIND_NODE_DATA=/a/folder/on/a/big/disk`, the node's images (its containerd, which holds
the cuda image twice over, packed and unpacked) and the cluster's volumes (the models) are kept
there instead. `up.sh` fills the images folder from the node image the first time, as docker would
a volume of its own, and writes the cluster's name into the folder (`cluster-name`). `down.sh`
empties both once the cluster is gone (their files belong to the node's users, so it does that
with a container), and only a folder that names its own cluster, only when kind runs and docker
has no node of that cluster left: the variable may be left over in a shell from another cluster,
whose node is still running on it. On the machine this was tried on, the GPU cluster with the
speech models took 28 GB there (17 GB of images, 11 GB of volumes), and building the cuda image
about 8 GB of the home folder.

**A second cluster beside the first,** e.g. a GPU one beside a CPU one, needs its own name, state
folder, docker network and ports:

```sh
export AUDIOCOOL_KIND_CLUSTER=audiocool-gpu AUDIOCOOL_KIND_STATE=~/.local/state/audiocool-gpu \
       AUDIOCOOL_KIND_NETWORK=audiocool-gpu AUDIOCOOL_KIND_APP_PORT=28490 AUDIOCOOL_KIND_KEYCLOAK_PORT=28491
deploy/kind/up.sh --gpu
deploy/kind/check.sh                # and then check-gpu.sh, as the server asks for GPUs
desktop/.venv/bin/python desktop/tools/cluster_check.py --app http://audiocool.audiocool.test:28490 \
    --issuer http://keycloak.audiocool.test:28491/realms/audiocool --state ~/.local/state/audiocool-gpu
```

(The kubeconfig follows the state folder.) Restarting docker to give it the GPUs restarts the
nodes of the clusters it already runs; they come back by themselves, and `check.sh` says when.

`check.py --local desktop` runs the checks of people kept apart, and of a library moved in,
against a server started on the machine with no container at all: sign-in on, a provider's keys
made up for it in a file, and tokens made as the realm and the proxy would hand them on (it needs
PyJWT and cryptography, which the server has). With `--pairing off` the server is started with
pairing off, and the checks are those of a cluster with pairing off.

Everything it makes is named `audiocool-…`; it uses a kubeconfig of its own
(`~/.local/state/audiocool-kind/kubeconfig`, or `$KUBECONFIG_AUDIOCOOL`) and stops before any
change if the current context isn't its cluster. It publishes two ports on 127.0.0.1 only (28480
for AudioCool, 28481 for Keycloak) under invented names: point `audiocool.audiocool.test` and
`keycloak.audiocool.test` at 127.0.0.1 to open it in a browser. It is plain HTTP throughout, so
its values (`deploy/kind/values.yaml`) set `https: false` and `auth.oidc.insecureHttp`; a
cluster people use sets neither.

**Signing in yourself.** Besides the checks' people, whose passwords `up.sh` makes, the realm has
the logins of `deploy/kind/logins.json`: one, `admin` with the password `password`, an admin of
AudioCool, for trying the cluster out on a development machine. That password is no secret:
anybody who can reach the cluster's two ports can sign in with it, and on a machine other people
have accounts on, all of them can reach 127.0.0.1. `AUDIOCOOL_KIND_LOGINS=FILE` gives the realm
the logins of a file of the same shape instead (`{"logins": [...]}`), each with its password in
the file or in a file of its own (`"passwordFile"`, from the file's folder), and `"admin": true`
for an admin; `deploy/kind/fill-realm.py` says what else a login may have. Keycloak imports the
realm only as it starts, so `up.sh` starts it again when the realm has changed, and a login's id
in the realm is made from its username, so that what a person keeps in AudioCool stays theirs
across those starts. `check.sh` signs each login in, and checks that it is an admin or not as the
file says. (Keycloak's own administrator, of its admin console, is another account: its password
is the state folder's `keycloak-admin`.)

### An instance people keep

By default the kind cluster is a test harness: Keycloak runs in development mode with its data in
its pod and imports the realm each time it starts, so a login made later, or a password a person
changes, is gone at its next start; the volumes are the local-path provisioner's, in folders named
after each claim's uid, so a cluster made again starts with new, empty ones; and `down.sh` takes
the state folder away. `AUDIOCOOL_KIND_KEEP=/a/folder`, given when the cluster is made, makes it
an instance people keep instead:

```sh
export AUDIOCOOL_KIND_KEEP=/big/disk/audiocool-keep AUDIOCOOL_KIND_STATE=~/audiocool-state
deploy/kind/up.sh --gpu ...                    # the same arguments as ever
deploy/kind/login.sh add kim --admin           # a login, with a one-time password in a file
deploy/kind/login.sh list                      # every login: its id (subject), on or off, admin
deploy/kind/login.sh off ada grace mallory     # the checks' people, once the checks are done
```

- **The folder** holds `library/`, `settings/`, `models/` and `keycloak/`, and the node mounts it.
  Each is a PersistentVolume of a fixed name (`audiocool-kept-<name>`, retained, the folder in the
  node by its own path), bound to a claim `up.sh` makes and gives the chart (`existingClaim`), so a
  cluster made again from the folder has the same files. `up.sh` makes each folder, owned by the
  user that writes it, only where it isn't there. The folder is the account's alone (mode 700);
  the files in it belong to the pods' users, which are this account's subordinate ids. It is a
  folder of its own: one inside `AUDIOCOOL_KIND_NODE_DATA`, which `down.sh` empties, is refused.
- **Keycloak** runs in production mode (still plain http inside the cluster) with its file
  database (`dev-file`, H2) on the `keycloak/` volume, one pod at a time. The realm is imported
  only into a database that hasn't got it: Keycloak leaves a realm that exists as it is, so the
  logins made and the passwords changed since stay, through a restart of its pod, `up.sh` run
  again, the node restarted, and the cluster made again. A change to `realm.json` later reaches
  only a new database. A database file isn't a database server: it serves one Keycloak, for a
  team on one machine.
- **The same instance again.** Spaces are keyed by the issuer and each person's subject, so the
  folder records the issuer (`issuer`) and the cluster (`cluster-name`) it was made for, and
  `up.sh` refuses it under another issuer (another Keycloak port or realm) or for another cluster.
  The realm was called `demo` before it was called `audiocool`: `up.sh` refuses an instance made
  then, and says to rename its realm (below).
  The subjects are Keycloak's ids, in its database. **The state folder is part of the instance**:
  the proxy's client secret and cookie secret and Keycloak's admin password are there, and
  Keycloak's database holds the same; `up.sh` refuses a folder that has been a cluster's when the
  state folder lacks them, before it makes new ones. Keep the folder and the state folder together,
  and back them up together.
- **A run that doesn't name the folder** takes the node's own (from its mounts), so it can't
  install the chart onto new, empty volumes; another folder, or a kept folder for a cluster made
  without one, is refused, as a node's mounts can't be changed.
- **No known password.** A kept instance takes no logins file: not `logins.json`'s `admin` with
  the password `password`, nor a file of one's own. Each login is made by `login.sh add NAME
  [--admin]`, in the realm's users group (and its admins group with `--admin`), with a one-time
  password written to a new file only its owner can read (`$STATE/logins/NAME.password`, or
  `--out FILE`) and nowhere else: never an argument, never printed. At the first sign-in Keycloak
  has the person set a password of their own and give their name and email. That email is not
  verified (the realm has no mail server), so the proxy is told to take an unverified one
  (`--insecure-oidc-allow-unverified-email`): nothing goes by email here, as the proxy lets any
  address in and the server checks the groups and keys each space by the subject, but an email
  a person gives is only their word. `login.sh reset NAME`
  gives a new one-time password; `login.sh off NAME...` switches logins off (they can't sign in, and
  their sessions at Keycloak end) and `on` back on. A login switched off keeps its space, and its
  phone's pairing code and agent token lapse in time (`app.tokensLapseDays`) or at once where an
  admin resets them in the admin settings. The checks' invented people (ada, grace and mallory,
  their passwords in the state folder) are in the realm so that `check.sh` and
  `check-copy-in.sh` can run: switch them off (`login.sh off ada grace mallory`) once the checks
  are done, and on again for the next checks.
- **Wrong passwords.** A kept instance's realm has Keycloak's brute-force detection on, at
  Keycloak's default thresholds and only ever for a while: `up.sh` turns it on through the admin
  API on every run (`login.sh guard`), so a database made before has it as well as a new one, and
  no later run turns it off. A login whose password is got wrong again and again (30 times, or
  faster than once a second) is locked out: Keycloak refuses it, its right password too, with
  the same "Invalid username or password" as for a wrong one, until the wait has passed (a
  minute at first, growing with more wrong passwords to 15 minutes at most); then the right
  password lets the person in. `login.sh list` shows a login that is locked out, and `login.sh
  unlock NAME` lets it in again at once. No password policy is set.
- **Staying signed in.** The realm's sign-in page has Keycloak's *Remember me* box: `up.sh`
  sets it through the admin API on every run, of a test cluster as of a kept instance
  (`login.sh remember`), and not in `realm.json`, whose new sum would start a kept instance's
  Keycloak again for a setting its import doesn't reach. Ticked, a sign-in lasts through 12
  hours away and a week at most; unticked, as Keycloak's defaults have it, through 30 minutes
  with no AudioCool page open (or the computer asleep) and 10 hours at most.
- **Renaming the realm.** `deploy/kind/rename-realm.sh --check`, with the arguments `up.sh` is
  run with, says, with everything running and changing nothing, what renaming the realm of an
  instance made under another name would do: the realm's name now and to come at Keycloak, each
  space's key now and to come with what is in it (counts only), and whether `up.sh` would take
  those arguments. `deploy/kind/rename-realm.sh` with the arguments `up.sh` is run with
  (`--gpu ...`) does it, the way "Renaming the realm" above says: `up.sh --check` with those
  arguments first, which stops it before anything is stopped where `up.sh` would refuse them
  (docker's GPUs for `--gpu`, the sign-up domains, the kept folder, the image and the rest that
  `up.sh` checks before it makes anything), as `up.sh` is its last step; the move made as a dry
  run in a pod of the server's image (`AUDIOCOOL_IMAGE`, the one `up.sh` is to run, loaded into
  the node first), the proxy and the server stopped, the realm renamed through Keycloak's admin API
  (`login.sh rename --from OLD`) and its file in the Secret `keycloak-realm` given the new name at
  once, every space moved in that pod, the folder's `issuer` written anew, the proxy kept stopped
  for its cookie refresh, and `up.sh` run last, which brings Keycloak, the proxy and the server
  back under the new issuer. It changes the folder's `settings/` (the spaces' folders and
  `space.json`, `jobs.db`), `library/spaces/` (the spaces' folders and each meeting's
  `audiocool-desktop.json`), `keycloak/` (the realm's name) and `issuer`, and the state folder's
  `realm.json`: back those up first, with the state folder. A run stopped part of the way is run
  again with the same arguments and goes on from there; until the realm is renamed, a run that
  fails starts the proxy and the server again as they were, and after it they stay stopped until
  a run gets to the end. A rename whose end the run didn't hear of (Keycloak's answer lost or
  later than `login.py` waits, or the run stopped meanwhile) is asked of Keycloak before anything
  is started again: renamed, or with Keycloak not answering, they stay stopped.
- **Sign-up.** `up.sh` puts sign-up's settings into the realm on every run (`login.sh signup`;
  "Sign-up", above): a test cluster's realm takes sign-ups at the kind realm's invented domain
  `audiocool.test`, a kept instance's at the domains it has, none at first, so that nobody signs
  up there until `login.sh domains add DOMAIN` names one (`AUDIOCOOL_KIND_SIGNUP_DOMAINS=a,b` puts
  others in their place on a run). `login.sh domains` changes them while it runs, and AudioCool
  needn't start again. Who signs up waits until an admin lets them in, in Settings, *People*;
  `login.sh list` says who signed up and isn't let in.
- **AudioCool's look.** The realm's sign-in pages are in AudioCool's look ([Sign-in pages in
  AudioCool's look](#sign-in-pages-in-audiocools-look)), on a test cluster as on a kept
  instance: `up.sh` makes a ConfigMap of the theme's folder, which Keycloak's pod mounts in its
  themes folder, and sets the realm's login theme and display name through the admin API on every
  run (`login.sh look`), as a database made before them needs; `realm.json` has them too, for a
  realm imported new. The theme's sum is in the pod's annotations beside the realm's, so a changed
  theme starts Keycloak again, and only a changed one. The first run with the theme starts it
  once, for the theme's mount and `realm.json`'s new sum together; people's sign-ins outlive that
  in a kept instance, whose Keycloak keeps them in its database (on a test cluster, as ever, a new
  Keycloak pod starts with the realm as `realm.json` has it).
- **`down.sh`** deletes the cluster and its network and leaves the folder and the state folder as
  they are; `up.sh` with the same two makes the same instance again (with the GPUs it is given
  then, which is also how it gets more of them). To delete such an instance on purpose, after
  `down.sh`: the folder's files belong to the pods' users, so delete it with a container of this
  docker, `docker run --rm -v /big/disk/audiocool-keep:/k --entrypoint /bin/rm <the node image>
  -rf /k/library /k/settings /k/models /k/keycloak`, then `rm -r` the folder and the state folder.
- **After a reboot, or docker stopped:** docker starts the node again by itself, or `docker start
  <cluster>-control-plane` does; the pods come back with it, and `up.sh` run again puts anything
  right that didn't, a server pod left `Failed` beside the new one among them (the kubelet can
  come back before the GPUs are offered again, which leaves the pod that ran before
  `UnexpectedAdmissionError`).

### The whole way, in order

From a machine whose administrator has added the account's lines to `/etc/subuid` and
`/etc/subgid` (`host-setup.sh --check` prints them, with a range of ids nobody else has) to two
people signed in, recording, and kept apart. Every step runs from the repository's root, as the
account that is to have the cluster, and stops, saying why, if something is missing.

Steps 3 to 6 and step 8 have run on a kind cluster on CPU, with candidates of this chart, the
last time with the chart and scripts as they are here (`docs/EVALUATION.md`, ["The chart, on a kind
cluster"](../../../docs/evaluation/deployment.md#the-chart-on-a-kind-cluster)), and passed once the faults
the runs found were fixed: among them, `check.sh` run the moment `up.sh` ended got 503 from the
ingress for everything, which `up.sh` now waits out. `copy-in.sh` ran as `check-copy-in.sh` runs
it, and was refused as it should be, leaving nothing behind, so that the next try went through.
Of step 1 only `--check` has run, and the GPUs' part of the setup by hand, on a machine whose
rootless docker was there already; both images of step 2 have been built. Step 7 has run on one
GPU, with a candidate before the last (`up.sh --gpu`, `check-gpu.sh`, `check.sh` and
`cluster_check.py`; ["The server on a GPU, in a
cluster"](../../../docs/evaluation/gpu.md#the-server-on-a-gpu-in-a-cluster)); with the next only
the image and the upgrade to it ran, and with the chart as it is here the image and `up.sh
--gpu`'s refusal of another choice of GPUs, as no GPU of the machine was free. Step 8 has not run
with the GPUs, nor `--summaries` at all.

1. **The machine.** `--check` changes nothing: it says what is there and what is missing,
   among it the free space it wants under the home folder for docker's data. Then the setup
   itself: this account's rootless docker with its GPUs, and kind (`--no-gpu` leaves the GPUs
   out, and step 7 with them).

   ```sh
   deploy/kind/host-setup.sh --check
   deploy/kind/host-setup.sh
   ```

   If it says lingering is off and it can't turn it on, the administrator's
   `loginctl enable-linger <account>` keeps the docker, and the cluster, running when the
   account logs out.

2. **The two images**, built by this account's docker (the scripts use the same socket). The
   `cuda` one is for step 7 only.

   ```sh
   export DOCKER_HOST=unix://$XDG_RUNTIME_DIR/docker.sock
   docker build -f desktop/Dockerfile --build-arg FLAVOUR=cpu  -t audiocool-desktop:1.1.0-cpu  desktop
   docker build -f desktop/Dockerfile --build-arg FLAVOUR=cuda -t audiocool-desktop:1.1.0-cuda desktop
   ```

3. **The cluster, and its checks.** `up.sh` makes the cluster with ingress-nginx, Keycloak and
   its realm of invented people, the proxy and the chart, with new passwords for the people (one
   file each in the state folder, `~/.local/state/audiocool-kind/<name>-password`) and the
   logins of `deploy/kind/logins.json` (`admin`, with the password `password`). Its first
   volume has no speech model (`models.allowNoSpeech` in `deploy/kind/values.yaml`), which
   `check.sh` says.

   ```sh
   deploy/kind/up.sh
   deploy/kind/check.sh
   ```

4. **A speech model carried in**, as into a cluster without the internet, and the checks again,
   which now have Parakeet transcribe the public-domain clip in the pod with no network. The
   bundle is made with the desktop's own environment (2.5 GB to fetch; `--from-cache` takes it
   from a Hugging Face cache instead).

   ```sh
   (cd desktop && .venv/bin/python -m audiocool_desktop.model_volume bundle --out ~/parakeet.tar \
       --speech nvidia/parakeet-tdt-0.6b-v3@541d1f99c6b0c3cd0b11a95167540bb8edefd82b)
   deploy/kind/carry-bundle.sh ~/parakeet.tar nvidia/parakeet-tdt-0.6b-v3@541d1f99c6b0c3cd0b11a95167540bb8edefd82b
   deploy/kind/check.sh
   ```

5. **A person's whole way through it in a browser** (headless Chrome, muted): ada signs in at
   Keycloak, records, gets the transcript, sends a meeting from her phone's code and signs out;
   grace, on the same browser, sees nothing of hers; mallory is refused, on a page with a way to
   sign out, and ada signs in again after her. Its addresses and the
   passwords are the kind cluster's by default (`--state DIR` if the state folder is
   elsewhere), and `--shots DIR` keeps a screenshot of each step.

   ```sh
   (cd desktop && .venv/bin/python tools/cluster_check.py)
   ```

6. **A library moved in.** `copy-in.sh` moves a single-user library into one person's space
   with the chart's copy-in Job, as [Moving a library in](#moving-a-library-in) does by hand;
   here a made-up one, into ada's space (her subject is fixed in `deploy/kind/realm.json`). The
   Job says whose the space is before it copies anything. What to do when it refuses is in
   [Moving a library in](#moving-a-library-in). `check-copy-in.sh` then does the same with a
   library of its own, and checks what ada and grace have afterwards.

   ```sh
   made=$(mktemp -d)
   python3 -I deploy/kind/check.py --make-library "$made"     # two meetings with nothing in them, a pairing code, an agent token
   deploy/kind/copy-in.sh --subject 0f8fad5b-d9cb-469f-a165-70867728950e --username ada \
       --from-home "$made/home" --from-library "$made/library"
   rm -r "$made"
   deploy/kind/check-copy-in.sh
   ```

   A real person's library goes into a cluster people use, not into this one: its people's
   passwords are files on this machine, and it is plain HTTP.

7. **The GPUs.** `up.sh` gives GPUs only to a cluster it makes, so the CPU cluster goes first
   (`down.sh` takes its state folder too, and `up.sh` makes new passwords). `--gpu` installs the
   `cuda` image with the machine's GPUs for the one server pod (two, or those named below) and
   the speech models of `deploy/kind/values-gpu.yaml`, downloaded by the models Job;
   `--summaries` adds the summary model on the second GPU (14.8 GB more to fetch), and
   `--pandemonium` the Pandemonium engine (9.9 GB, its environment made by the Job), and
   `--hybrid` the hybrid engine (30.6 GB, its three environments made by the Job). `check-gpu.sh` checks, from inside the
   server's pod, that the node offers the GPUs, the pod has them, PyTorch sees CUDA, a speech
   model transcribes the clip on a GPU and the summary model answers on the other; with
   Pandemonium, that its environment's PyTorch sees CUDA too, and, given a recording of several
   people (`check-gpu.sh MEETING.wav [N]`), that it tells more than one voice apart in it, as the
   app runs it after a transcription. With the hybrid engine it checks each of its three
   environments the same way, with what its model needs (NeMo; TS-ASR-Whisper on the path and
   meeteval; Transformers 5.27), and, given a recording, that the hybrid tells its voices apart
   and then transcribes it itself: lines of more than one voice, with their words' times, and
   lines of two voices at the same time where people talk at once.

   On a machine whose GPUs other people use, give the node only the free ones, by nvidia-smi's
   index or UUID (`AUDIOCOOL_KIND_GPUS=0`, `0,3` or `GPU-<uuid>`; unset is all), and look again
   before each run that loads a model: the cluster doesn't know who else is using a GPU, and a
   GPU that was free when the cluster was made may not be later. Then the server's pod asks for
   as many GPUs as the node has, and `check-gpu.sh` checks that it got only those. Later runs of
   `up.sh --gpu` keep the GPUs the cluster was made with.

   ```sh
   deploy/kind/down.sh
   deploy/kind/up.sh --gpu --summaries
   deploy/kind/check.sh                # and then check-gpu.sh, as the server asks for GPUs
   (cd desktop && .venv/bin/python tools/cluster_check.py)
   ```

8. **Two people at once.** `desktop/tools/two_people_check.py`: two people signed in at the
   same time, one recording while the other's work goes on, each seeing only their own. With the
   speech model of step 4 it checks the clip's words in the live text and every transcript too.
   It has run once on the CPU cluster, with Parakeet carried in as in step 4: 67 checks, none
   failed.

   ```sh
   (cd desktop && .venv/bin/python tools/two_people_check.py)
   ```

   It goes to the kind cluster's ports and state folder (`AUDIOCOOL_KIND_APP_PORT`,
   `AUDIOCOOL_KIND_KEYCLOAK_PORT` and `AUDIOCOOL_KIND_STATE`, or `--app-port`, `--keycloak-port`
   and `--state`); `--stand-in` runs it against a stand-in server started on this machine
   instead, with no cluster.

`deploy/kind/down.sh` takes it all away again (`--keep-state` keeps the state folder, and with it
the people's passwords).

## Tests of the chart

```sh
helm unittest deploy/helm/audiocool        # the helm-unittest plugin
helm lint deploy/helm/audiocool -f deploy/helm/audiocool/ci/full-values.yaml
helm template t deploy/helm/audiocool -f deploy/helm/audiocool/ci/full-values.yaml >/dev/null
```

(Helm 4's `lint` reports a template's `fail` only as a line of its log, not as a failure: the
`template` line is the one that fails.)

The scripts' parts that need no docker (the copy-in script, the copy-in and models Jobs' names,
what `copy-in.sh` leaves behind when the Job refuses or fails, the kind cluster's config with the
GPUs, the GPUs chosen for the node (`AUDIOCOOL_KIND_GPUS`) and kept by a cluster, the node's
folders on another disk and when `down.sh` empties them, the pinning of the device plugin, what
`host-setup.sh --check` says of the subordinate ids and the free space) have tests of their own, as has the schema's agreement with the server's
checks of its settings, run with the desktop's Python:

```sh
desktop/.venv/bin/python -m pytest -p no:cacheprovider deploy/tests -q
```

Tried on a kind cluster, with candidates before this chart (["The whole way, in
order"](#the-whole-way-in-order) says which steps): on CPU, `up.sh`, `check.sh`, `carry-bundle.sh`,
`cluster_check.py`, Sign out ending Keycloak's session, the copy-in Job (`check-copy-in.sh`), and
two people at once (`two_people_check.py`); on one GPU, the `cuda` image, `up.sh --gpu`,
`check-gpu.sh`, `check.sh` and `cluster_check.py`. Not tried on a cluster yet: `host-setup.sh`
setting a machine up as a whole, two GPUs for one pod, the summary model and its mounts, two
people at once on a GPU, a Gateway API route, and a cluster that really has no internet (the kind
cluster stands in for one by closing the NetworkPolicies), nor pairing off (`up.sh --no-pairing`). Without a cluster, `check.py --local` has run the checks of people kept apart
and of a library moved in, with pairing on and off, and `gpu/check_in_pod.py` has run on the host's GPUs.
