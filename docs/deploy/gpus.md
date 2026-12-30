# GPUs in the cluster

How to give the chart's server a GPU, or two, and how to size its memory with and without one, for
whoever installs the chart on nodes with NVIDIA GPUs. The summary model, Pandemonium and the hybrid
engine run on a GPU only; without one, the server transcribes with Parakeet.

## Values for a GPU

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

- `gpu.enabled` needs the cuda image: the render stops with a tag that has `-cpu` in it.
- **The node's driver**: 570 or later (CUDA 12.8) for the image's PyTorch, which runs on Ampere
  cards such as the RTX A5000 (sm_86); 580 or later for Pandemonium's and the hybrid's own
  environments ([models.md](models.md#the-engines-environments)).
- `nodeSelector` and `tolerations` apply to the models Job and the copy-in Job as well.
- `summaries.enabled` (the summary model doesn't run on a CPU) mounts llama.cpp and the model
  read-only from the models volume, which must then allow running a program from it.

## Two GPUs

**Two GPUs go to the one server pod** (`gpu.count: 2`): a second pod would be a second server, its
queue and volumes its own. The server puts each model on the GPU with the most free memory that
has room (`desktop/audiocool_desktop/gpus.py`), so the speech and summary models are on different
GPUs.

## GPUs that other programs use too

Where the pod's GPUs are shared (the device plugin's time-slicing, or programs outside the
cluster), a model loaded without room can push their work out of memory:

| Value | Sets | What it does |
|---|---|---|
| `gpu.waitForRoom: true` | `AUDIOCOOL_GPU_WAIT_FOR_ROOM` | A job that wants a GPU waits, saying so on the Jobs page, until one has room. |
| `gpu.hold: true` | `AUDIOCOOL_GPU_HOLD` | The server keeps all but half a gigabyte of one GPU for its own models; other programs find it full. |
| `gpu.hold: GPU-1a2b` | `AUDIOCOOL_GPU_HOLD` | The same, for the GPU with that UUID or its start (`nvidia-smi -L`, small letters). |

<details><summary>More of each</summary>

- Without `gpu.waitForRoom`, where no GPU has room, the model goes on the one with the most free
  memory after 20 seconds. With it, the server never loads a model on a GPU without room for it.
- The hold lasts as long as the pod runs, and gives the GPU it keeps to the server's own models and
  programs as they start, so it is for a GPU that is the server's to take. A number names no GPU.
  With `gpu.count: 2` the other GPU is shared as before.
- The two can be set together, and what the hold has counts as room for what waits. Where nothing
  can be held (no CUDA, no nvidia-smi, a GPU the pod doesn't have), the log says so and the server
  runs without.
- What a person sees while a job waits, and the rest of each, is in
  [Waiting for room](../desktop/gpu.md#waiting-for-room) and
  [Holding a GPU](../desktop/gpu.md#holding-a-gpu); how they were tried is in
  [the record](../evaluation/gpu.md#a-gpu-held-for-the-server).

</details>

## The server's memory

- **With the hybrid, give the server 24Gi** (`app.resources.limits.memory`, default 8Gi): its
  workers run in the server's container, and the page cache of what they read counts too
  ([the record](../evaluation/gpu.md#speaker-by-speaker-and-summaries-in-a-cluster)).
- **Without a GPU**, size it for two speech models at once: the live text of a recording and a job
  beside it each load one. Qwen3-ASR 1.7B and its aligner add about 9 GB. Set `app.threads` to the
  pod's CPUs, or PyTorch starts a thread for every core of the node.
- A pod that goes over its limit is stopped, and everybody's recordings and jobs with it.

<details><summary>Why those sizes</summary>

24Gi holds the page cache and the processes' own memory as measured on a kind cluster, with some
room. With less, the container fills its limit with page cache and stays at it while the hybrid
runs, the kernel taking page cache back as more is read (not measured with the hybrid; on a kind
cluster, see [Restarts and memory](kind-reference.md#restarts-and-memory) for what that can do);
the processes' own memory needs about 4 GiB, which the default 8Gi holds. The kind cluster's GPU
values give the server 48Gi.

Without a GPU, while somebody records, the live text has the server's loaded model on the
processor, and a job of somebody else's that runs beside it loads a second model, its own, for as
long as it runs; nothing checks first whether it fits. What that took with Parakeet for both is in
[the record](../evaluation/deployment.md#the-chart-on-a-kind-cluster) (the figure counts the model
files the kernel keeps in memory as well). A larger model a person may choose adds its own weights:
Qwen3-ASR 1.7B and its aligner are 2.3 billion weights of four bytes each on the processor.
`app.threads` sets `OMP_NUM_THREADS`; PyTorch otherwise starts a thread for every core of the node,
whatever the pod's limit.

</details>

## See also

- [The models volume](models.md): `summaries`, `pandemonium`, `hybrid`
- [The chart's values](values.md#gpu-and-summaries): `gpu.*`, `summaries.*`
- [GPUs on a server](../desktop/gpu.md): sharing a GPU, waiting for room, holding one
- [The server on a GPU, in a cluster](../evaluation/gpu.md#the-server-on-a-gpu-in-a-cluster), in
  the record
