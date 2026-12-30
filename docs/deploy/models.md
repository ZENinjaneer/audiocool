# The models volume

What goes on the chart's models volume, how its Job fills it, and how to fill it where the cluster
has no internet, for whoever installs the chart and chooses the models.

```mermaid
flowchart TD
  hf["Hugging Face"] --> job["Models Job"]
  bundle["or a bundle"] --> job
  pypi["PyPI, PyTorch, GitHub"] -->|"engines"| job
  job -->|"every file checked"| vol[("Models volume")]
  vol -->|"read-only"| server["Server, offline"]
```

The server never downloads a model: it runs with `HF_HUB_OFFLINE=1`, the volume read-only, and
waits until the volume's manifest lists everything the values name, at those revisions. The Job is
`python -m audiocool_desktop.model_volume`, in the same image. Which model does what:
[the speech models](../desktop/models.md), [speaker by speaker](../desktop/engines.md).

## What goes on it

`models.parts` names the parts; `models.speech` the speech models.

| Part | What | Size |
|---|---|---|
| `text-reader` | PaddleOCR's finder and reader: names and slides on a meeting's screen | 36 MB |
| `voiceprint` | the phone's voiceprint model: the voice library | 26 MB |
| `summaries` | Gemma 4 26B (14.4 GB) and llama.cpp's CUDA build (171 MB, 213 MB unpacked); GPU only | 14.8 GB |
| `pandemonium` | the Pandemonium engine: its two models (3.0 GB) and its environment (6.9 GB), made by the Job; GPU only | 9.9 GB, and 4.5 GB more while it is made |
| `hybrid` | the hybrid engine: Cohere Transcribe 2.0 (4.3 GB), SE-DiCoW (4.4 GB), Nemotron 3 Diarization (0.2 GB), the Qwen3 aligner (1.8 GB, at the hybrid's own revision) and three environments (about 20 GB), made by the Job; GPU only; nothing of Parakeet's or Pandemonium's | 30.6 GB, and 4.5 GB more while each environment is made |
| `models.speech` | Hugging Face repositories at commits, e.g. Parakeet TDT 0.6B v3, the server's model without a GPU | Parakeet 2.5 GB; Qwen3-ASR 1.7B with its aligner 5.9 GB |

- **The parts** are pinned by the server (revision and SHA-256);
  `python -m audiocool_desktop.model_volume list` prints them and their sizes.
- **The speech models** are `repo` and `revision` (a commit's 40 hex digits), known to the server
  by name. Qwen3-ASR needs `Qwen/Qwen3-ForcedAligner-0.6B-hf` in `models.speech` too (the hybrid
  part's copy is at its own revision).
- **Without a speech model** the render stops, unless `models.allowNoSpeech: true`.

**Size the volume** (`persistence.models.size`, 20Gi): add 15Gi for `summaries`, 15Gi for
`pandemonium` and 40Gi for `hybrid`; for a bundle (below), twice that while it is unpacked.

<details><summary>How the files are checked, and what needs no part</summary>

Of each speech model, the files Transformers loads are fetched, each checked against what the
commit says of it (its SHA-256 for a file in LFS, its git object id otherwise), and the server is
told to load that revision. The silence detector needs nothing: it is inside the image's
`silero-vad` package. The voice-activity, text-reader and voiceprint models run on the CPU.

</details>

## How the Job fills it

- The Job `<name>-models-<hash>` runs `model_volume fetch` (or `unpack`, for a bundle), then ends
  (its settings, `models.fill.*`: [values.md](values.md#models)).
- The server's pod waits for it (init container `wait-for-models`) for `models.waitSeconds`, an
  hour, then again. The Deployment's `progressDeadlineSeconds` is that and ten minutes more; a fill
  on a slow line wants more.
- `models.verifyOnStart: true` reads every file again each time the server starts: about a second a
  gigabyte.

### When the Job runs again

The Job is named by a hash of its pod and settings, so other models or another image tag make a new
Job, which fills the volume for that image's pins. **An image built again under the same tag**
changes neither pod, and the server waits for good. Give each build its own tag, or put its digest
in both `models.fill.podAnnotations` and `app.podAnnotations`, which runs the Job again and replaces
the server's pod (kind's `up.sh` puts the image's ID in both).

## The engines' environments

With `pandemonium` or `hybrid` in `models.parts` (and `gpu.enabled`, or the render stops) the Job
makes each engine's own PyTorch environment on the volume, from a lock in the image.

- **The Job reaches** PyPI (pypi.org, files.pythonhosted.org), PyTorch's index
  (download.pytorch.org) and GitHub (github.com, codeload.github.com) as well as Hugging Face;
  `models.fill.hfEndpoint` stands in for Hugging Face only.
- **With both parts** the hybrid runs Pandemonium too, for who spoke Cohere's words (its name ends
  "+ Pandemonium"), and Pandemonium is on offer by itself. Without `pandemonium`, nothing of it is
  on the volume.
- **A driver of 580 or later** on the node, and more memory for the server: [gpus.md](gpus.md).

<details><summary>Each environment, and how it is made</summary>

Pandemonium and the hybrid engine each want another PyTorch and Transformers than the image's, so
the Job makes their environments with the image's own Python.

| Environment | Part | Lock | What is in it |
|---|---|---|---|
| `pandemonium/` | `pandemonium` | `docker/requirements-pandemonium.lock` | PyTorch 2.14, built for CUDA 13; NeMo and Pandemonium's code, each as GitHub's archive of its commit |
| `nemo/` | `hybrid` | `docker/requirements-pandemonium.lock` | Pandemonium's packages (PyTorch 2.14 and NeMo), without Pandemonium's code, which the diarizer doesn't run |
| `sedicow/` | `hybrid` | `docker/requirements-sedicow.lock` | PyTorch 2.13 for CUDA 13 and Transformers 4.55, from PyTorch's index, then setuptools, wheel, Cython and numpy, with which the three packages that come as source are built (meeteval is C++: the cuda image has Debian's g++ for it) |
| `cohere/` | `hybrid` | `docker/requirements-cohere.lock` | PyTorch 2.8 for CUDA 12.8 and Transformers 5.27, every package as it was built |

- **Checked.** pip installs with `--require-hashes --no-deps`, each file checked by its SHA-256,
  and the Job lists every file of the environment with its SHA-256. SE-DiCoW's inference code, BUT
  Speech@FIT's TS-ASR-Whisper as GitHub's archive of one commit, goes beside `sedicow/` with their
  patch and decoding settings, taken from the Pandemonium archive the volume pins already. The Job
  applies the patch itself (the image has no `patch`), hunk by hunk where it says and nowhere
  else, and each file it changes must then have the SHA-256 `patch -p1` gives it. The engines'
  models are fetched and checked as the others are.
- **Made once.** An environment is made again from nothing only when the image's Python, its lock
  or its code differ; the part leaves the manifest first, so the server waits rather than start
  with half of one. `verify`, and `models.verifyOnStart`, read every file again: about 35 seconds
  for Pandemonium's.
- **Room.** pip's temporary files go on the volume, not in the pod's `/tmp`. Pandemonium's
  environment took 3.3 GB of downloads and 6.9 GB of the volume within the Job's limits (2 GiB of
  memory, a read-only root); the hybrid's part took 12 minutes on a kind cluster
  (`up.sh --gpu --hybrid`), which is what `models.waitSeconds` is for
  ([the record](../evaluation/gpu.md#speaker-by-speaker-and-summaries-in-a-cluster)). That is
  longer than Kubernetes's own ten minutes, after which `kubectl rollout status` would give up on
  the Deployment: hence its `progressDeadlineSeconds`.
- **Compiled at first use.** The cuda image has Debian's gcc and the C library's headers, as
  Triton, under Pandemonium's PyTorch, builds its CUDA driver module and NeMo's own Triton kernels
  with one the first time they are used: without it Pandemonium can't run on a GPU. What they
  compile goes in the pod's `/tmp` (`~/.triton`, `/tmp/torchinductor_*`, a few tens of MB), so the
  root file system stays read-only.
- **What the server is told.** Where each Python is:
  `AUDIOCOOL_PANDEMONIUM_PYTHON=/models/pandemonium/venv/bin/python`; `AUDIOCOOL_NEMOTRON_PYTHON`,
  `AUDIOCOOL_SE_DICOW_PYTHON`, `AUDIOCOOL_COHERE_PYTHON`:
  `/models/<nemo, sedicow, cohere>/venv/bin/python`. It mounts nothing more and runs the
  engines from the read-only volume, offline. It offers Pandemonium as the model that tells voices
  apart, and the hybrid once all three are there, as that and as one to transcribe with.

</details>

## The model people get by default

`models.default: hybrid` (`AUDIOCOOL_DEFAULT_MODEL`) makes the hybrid everybody's model from the
start, for recordings, uploads and phones, until they choose another in Settings. Without it the
server transcribes with the first of its speech models that is there, and the hybrid only tells
voices apart until each person chooses it. `hybrid` or `pandemonium` needs that part (or the render
stops); a model the server doesn't have gives way to its own choice.

## With no internet

Where the cluster reaches Hugging Face through a mirror, `models.fill.hfEndpoint` names it
(`models.fill.hfTokenSecret` names a Secret with an `HF_TOKEN` key, for a Hub that asks for one).
Where it reaches nothing, carry the models in as a **bundle**:

1. Make the bundle on a machine that can reach Hugging Face:

   ```sh
   cd desktop
   python -m audiocool_desktop.model_volume bundle --out audiocool-models.tar text-reader voiceprint \
       --speech nvidia/parakeet-tdt-0.6b-v3@541d1f99c6b0c3cd0b11a95167540bb8edefd82b
   # writes audiocool-models.tar and audiocool-models.tar.sha256
   # --from-cache ~/.cache/huggingface/hub copies what a Hugging Face cache holds instead of downloading it
   ```

   With `pandemonium` or `hybrid` in it, make it in the image the cluster runs (one made with
   another Python is refused, changing nothing). With `pandemonium` it is about 10 GB and wants that
   much room again, here a folder `bundle` that the image's user, 10001, can write to:

   ```sh
   docker run --rm -e HF_HUB_OFFLINE=0 -v "$PWD/bundle:/out" audiocool-desktop:1.1.0-cuda python -m audiocool_desktop.model_volume \
       bundle --out /out/audiocool-models.tar --work /out text-reader voiceprint pandemonium \
       --speech Qwen/Qwen3-ASR-1.7B-hf@bcd2b5b7f32b480ab5790554cfa8347f246a14f3 \
       --speech Qwen/Qwen3-ForcedAligner-0.6B-hf@c07281df297b9905d24a508279258cccf987a064
   ```

2. Either put it where the cluster can fetch it over http(s) and set `models.fill.source: bundle`,
   `models.fill.bundle.url` and `models.fill.bundle.sha256`; or set only
   `models.fill.source: bundle` and copy it into the Job's pod within
   `models.fill.bundle.waitSeconds` (a day), the `.sha256` last:

   ```sh
   pod=$(kubectl -n audiocool get pod -l job-name=<the models Job> -o name | head -1)
   kubectl -n audiocool cp audiocool-models.tar      ${pod#pod/}:/models/.incoming/audiocool-models.tar
   kubectl -n audiocool cp audiocool-models.tar.sha256 ${pod#pod/}:/models/.incoming/audiocool-models.tar.sha256
   ```

3. Follow the Job's log: it checks the bundle's SHA-256 and every file before moving them in; a
   bundle that doesn't check out changes nothing.

Besides the bundles the cluster needs only the image, which has no model in it;
`deploy/airgap/pack.py` writes a package of everything ([airgap.md](airgap.md)).

<details><summary>The models in several bundles</summary>

The Job unpacks a bundle beside what the volume has, checks every file, moves them in, and then
checks that the volume holds what the values name.
Until the volume holds all of it, the Job waits for the next bundle, copied in the same way once
the one before is unpacked (`/models/.incoming` is gone then): the models can come as several
bundles of some parts each, carried in one after another (`deploy/kind/carry-bundle.sh` does that
on the kind cluster). From an address, one bundle must hold all the volume lacks. A volume that
holds it all already needs none.

</details>

## See also

- [GPUs in the cluster](gpus.md), for the summary model and engines
- [The chart's values](values.md#models): `models.*`
- [A package for a network without the internet](airgap.md)
