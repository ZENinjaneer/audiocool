# A package for a network without the internet

`pack.py` writes a folder holding everything the multi-user server needs where nothing can be
downloaded: each container image as an archive of its own, the chart packaged with nothing to
fetch, the manifests and tools that `deploy/kind/up.sh` would fetch, the models as bundles, the
source, `SHA256SUMS` over all of it, and a `README.md` (from `README.package.md`) that says what
each thing is, its version, where it came from and its licence as the repository's docs record
it, and how to use it: on a cluster with its own registry, ingress and identity provider, or on
one machine with docker, with kind (`AUDIOCOOL_KIND_PACKAGE`, `deploy/kind/env.sh`).

It takes what is in the checkout it is run from: the pins of `deploy/kind/env.sh`, the images that
ingress-nginx's manifest and the chart name, and of the parts the server's image pins and the
speech models its engines load, those named (`--parts`, `--speech`: which models go in is always
said, and nothing else is in the package). The server's two images are built first, from this
checkout's `desktop/`:

```sh
docker build -f desktop/Dockerfile --build-arg FLAVOUR=cpu  -t audiocool-desktop:TAG-cpu  desktop
docker build -f desktop/Dockerfile --build-arg FLAVOUR=cuda -t audiocool-desktop:TAG-cuda desktop
python3 -I deploy/airgap/pack.py --out /big/disk/package \
    --server-cpu audiocool-desktop:TAG-cpu --server-cuda audiocool-desktop:TAG-cuda \
    --models-from /a/filled/models/volume --hf-cache ~/.cache/huggingface/hub \
    --parts summaries,pandemonium --speech nvidia/parakeet-tdt-0.6b-v3@541d1f99c6b0c3cd0b11a95167540bb8edefd82b
```

- The models are bundled in the cuda image (`bundle_models.py`) with no network: from a models
  volume that the chart's models Job has filled (`--models-from`, read only; a kind cluster's is
  a folder under its node's `local-path-provisioner`), and for a speech model it hasn't, from a
  Hugging Face cache (`--hf-cache`). Each bundle is unpacked again in the image as the models Job
  would unpack it, every file checked, before it counts. `--download` fetches what neither has.
- `--parts` takes the parts of the models volume (`text-reader`, `voiceprint`, `summaries`,
  `pandemonium`, `hybrid`; `none` for none), and `--speech`, again for each, a speech model as
  `REPO@REVISION`, which one of the image's engines must load (Qwen3-ASR goes with its aligner).
  The models step leaves nothing else in `models/`; the last step writes from what is there
  `charts/values-package.yaml` (the chart's values for what the bundles hold) and the README's
  account of what is left out.
- `--steps` runs some of the steps (source, tools, manifests, chart, images, models, finish);
  `--bundles` some of the bundles. `--with-changes` packages a checkout whose changes aren't
  committed, and the README says so.
- The last step scans the package for this machine's and this account's names and paths and for
  anything shaped like a key, and fails if it finds any (`--scan-report` says what and where).
  What is public or others' it keeps, and the report gives the reason: the repository's own files
  as the commit has them (the repository is public), and in others'
  packages (the images' layers, the Python environments) their test keys and records of hashes,
  and the machine's name where it is a plain word and isn't written as a host.
- It wants room: the cuda image is 8 GB, and the bundles of every part and speech model about
  64 GB, written once and unpacked once more to be checked.

`deploy/tests/test_airgap.py` tests the packer and the kind scripts' package mode without docker
or a cluster.
