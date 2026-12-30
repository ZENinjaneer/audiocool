# A package for a network without the internet

`deploy/airgap/pack.py` writes a folder holding everything AudioCool's multi-user server needs
where nothing can be downloaded. You make it on a machine with docker and the internet, carry it
across, and install from it with the `README.md` it carries.

```mermaid
flowchart TD
  P["pack.py, on a machine with the internet"] --> F["The package folder"]
  F --> C["Carried across, checked by SHA256SUMS"]
  C --> A["(a) A cluster with its own registry"]
  C --> K["(b) One machine with kind"]
```

It takes what is in the checkout it is run from: the pins of `deploy/kind/env.sh`, the images
that ingress-nginx's manifest and the chart name, the server's two images built from this
checkout, and the parts and speech models you name. Which models go in is always said, and nothing
else is in the package.

## What you need

- docker and the internet, for the images, tools, manifests and licences; git, for the source.
- The server's two images, built from this checkout's `desktop/`.
- For the models: a models volume that the chart's models Job has filled (read only; a kind
  cluster's is a folder under its node's `local-path-provisioner`), a Hugging Face cache for a
  speech model the volume hasn't, or `--download` for what neither has.
- Room: the cuda image is 8 GB, and the bundles of every part and speech model about 64 GB,
  written once and unpacked once more to be checked.

## Steps

1. **Build the server's two images:**

   ```sh
   docker build -f desktop/Dockerfile --build-arg FLAVOUR=cpu  -t audiocool-desktop:TAG-cpu  desktop
   docker build -f desktop/Dockerfile --build-arg FLAVOUR=cuda -t audiocool-desktop:TAG-cuda desktop
   ```

2. **Make the package**, naming the parts and speech models that go in:

   ```sh
   python3 -I deploy/airgap/pack.py --out /big/disk/package \
       --server-cpu audiocool-desktop:TAG-cpu --server-cuda audiocool-desktop:TAG-cuda \
       --models-from /a/filled/models/volume --hf-cache ~/.cache/huggingface/hub \
       --parts summaries,pandemonium --speech nvidia/parakeet-tdt-0.6b-v3@541d1f99c6b0c3cd0b11a95167540bb8edefd82b
   ```

3. **Check that the scan found nothing** ([below](#the-scan)). If it ends "The scan found N things
   that may be private (see the report): the package is not ready", it is not.

4. **Carry the folder across** and check it there against its `SHA256SUMS`, as its README says.

## What is in it

<details><summary>Every folder and file</summary>

| Folder or file | What |
|---|---|
| `images/` | each container image as an archive of its own (`docker save`), with its SHA-256; `images.tsv` says of each the reference it is pinned by, the name it loads as, its ID, what uses it, and the digest it was pulled by |
| `charts/` | the chart, packaged (`helm package`): it has no dependencies, and was linted and rendered with no network; `values-package.yaml`, the chart's values for what the bundles hold, with phone pairing off (`app.pairing: false`) |
| `manifests/` | what `deploy/kind/up.sh` fetches (ingress-nginx's and NVIDIA's device plugin's), at the versions `env.sh` pins, each checked against its pinned SHA-256 (`manifests.tsv`) |
| `tools/` | kind, kubectl and helm for linux/amd64, each checked against the checksum its publisher gives (kind against `env.sh`'s pin too), with their licences |
| `models/` | bundles of models, one per part of the models volume and one per speech model, each with its `.sha256`; one larger than 12 GB in pieces (`NAME.tar.000`, ...); `models.tsv` and `image-models.json` |
| `source/` | the repository at the commit (`git archive`), or with `--with-changes` the checkout's files as they are |
| `licenses/` | the licence files of the images' projects, at the versions packaged, where they could be fetched |
| `README.md` | what each thing is, its version, where it came from and its licence as the repository's docs record it, and how to install it |
| `SHA256SUMS` | over all of it |

</details>

## Options

<details><summary>Every option</summary>

| Option | What |
|---|---|
| `--out DIR` | the package's folder, made if it isn't there; it must be outside the checkout (needed) |
| `--server-cpu IMAGE`, `--server-cuda IMAGE` | the server's two images; the images step needs both, the models step the cuda one, in which the bundles are made |
| `--parts PART,...` | the models step needs it: the parts of the models volume that go in, `text-reader`, `voiceprint`, `summaries`, `pandemonium`, `hybrid`, or `none` |
| `--speech REPO@REVISION` | the models step needs at least one: a speech model that goes in, again for each, which one of the image's engines must load (Qwen3-ASR goes with its aligner) |
| `--models-from VOLUME` | a filled models volume to make the bundles from, read only |
| `--hf-cache HUB` | a Hugging Face cache's `hub` folder, for speech models the volume hasn't |
| `--download` | download what neither the volume nor the cache has |
| `--steps STEP,...` | only these steps (all by default) |
| `--bundles NAME,...` | only these bundles, for the models step; bundles made before stay if still chosen |
| `--with-changes` | package the checkout's files as they are, changes and all; the README says so |
| `--gentle` | make the bundles at the lowest disk and processor priority |
| `--scan-report FILE` | where the scan writes what it found and what it kept, outside the package |
| `--private WORD` | another word the scan looks for, again for each |

</details>

## The packer's steps

`source`, `tools`, `manifests`, `chart`, `images`, `models`, `finish`, in that order; `--steps`
runs only some, and a step run again replaces what it wrote. The images step needs the manifests
step's files, and the chart step uses the tools step's helm where there is one. **A model left out
now** is bundled later with `--steps models` and that part or speech model named, and carried in as
the others are.

<details><summary>The models step and the finish step</summary>

The models step makes each bundle in the cuda image (`deploy/airgap/bundle_models.py`) with no
network, from the volume (`--models-from`) or, for a speech model it hasn't, the cache
(`--hf-cache`), and unpacks it again as the models Job would, every file checked, before it
counts. It leaves nothing else in `models/`. A bundle of a part with an environment of its own
(`pandemonium`, `hybrid`) is made with the image's own Python, so another image refuses it.

The finish step writes `charts/values-package.yaml` and the README from what is there, including
its account of what is left out and what the server does without it, scans the package, and
writes `SHA256SUMS`.

</details>

## The scan

The finish step scans every text file of the package, and the names and small text files in its
archives, for this machine's and this account's names and paths and for anything shaped like a key,
and fails if it finds any; `--scan-report FILE` writes what it found and kept there. It keeps what
is public or others', and the report gives the reason: the repository's own files as the commit has
them, and in others' packages (the images' layers, the Python environments) their test keys and
records of hashes, and the machine's name where it is a plain word and isn't written as a host.

## Installing it

The package's own `README.md`, made from
[`deploy/airgap/README.package.md`](../../deploy/airgap/README.package.md) with its images,
bundles, sizes, models and licences filled in, says how to check it and install it either way:

- **(a) a cluster with its own registry, ingress and identity provider:** the server's and the
  proxy's images into the registry, the chart installed from `charts/` with values of your own
  and `charts/values-package.yaml`, and the bundles carried into the models Job one by one
  ([models.md](models.md)).
- **(b) one machine with docker, with kind:** below.

### On one machine with kind

From the package's `source/`, unpacked, follow [kind.md](kind.md) with this set first:

```sh
export AUDIOCOOL_KIND_PACKAGE=/the/package      # the folder pack.py wrote
deploy/kind/up.sh
```

The kind scripts then reach out for nothing: kind, kubectl, helm, the manifests, every image and
the models come from the package, and `up.sh` runs its server image (the cuda one with `--gpu`)
and carries its bundles in with `carry-bundle.sh --package`. An option whose part the package
hasn't (`--hybrid`, say) stops `up.sh`.

<details><summary>How the package is used</summary>

`AUDIOCOOL_KIND_PACKAGE` names a package's folder (one with `images/images.tsv`). The tools come
from its `tools/`, the manifests from its `manifests/` (checked against the same pins), and every
image from its `images/`, loaded by the name its archive holds and checked by its ID. The models
are its bundles: its speech models, and of the parts that `up.sh`'s options ask for, those it has;
`text-reader` and `voiceprint` are left out where it hasn't them. `host-setup.sh` takes kind and
the two images it tries docker with from the package too, and `up.sh --check` loads the package's
images into docker.

</details>

## See also

- [Tests of the chart and the deployment scripts](tests.md): `deploy/tests/test_airgap.py` tests
  the packer and the kind scripts' package mode without docker or a cluster
- [The models volume](models.md), and bundles without the internet
- The record: [a package tried on a kind cluster cut off from the
  network](../evaluation/deployment.md#a-package-for-a-network-without-the-internet)
