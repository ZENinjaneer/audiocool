# GPUs on a server

This page is for whoever runs AudioCool Desktop on a computer whose GPUs other programs use too:
how much memory each model needs, which GPU it goes on, waiting for room, and holding a GPU.

```mermaid
flowchart TD
    load["A model is to be loaded"] --> room["Has a GPU room for it?"]
    room -->|"yes"| most["It goes on the one with the most free memory"]
    room -->|"no"| set["Is waiting for room set?"]
    set -->|"no"| anyway["Up to 20 s, then the GPU with the most free memory"]
    set -->|"yes"| large["Could any GPU here hold it?"]
    large -->|"no"| fail["The job fails at once and says why"]
    large -->|"yes"| wait["It waits, and looks again"]
    wait --> room
```

The GPU is chosen each time a model is loaded, by what nvidia-smi says then. A GPU the server
[holds](#holding-a-gpu) comes first while it has room.

## How much memory the models need

A model's budget is about what it takes at its peak, and what CUDA takes for itself. About half a
gigabyte of each GPU is counted as never free, so a GPU holds a model only where its memory in
all, less that, is at least the budget.

| Model | Room it looks for on a GPU |
|---|---|
| Qwen3-ASR 1.7B | 12 GB |
| Parakeet TDT 0.6B v3 | 7 GB |
| Parakeet TDT 0.6B v3 (CPU) | none |
| Pandemonium | 12 GB, what an hour of meeting takes |
| The hybrid | about 12 GB at most: its parts take turns, each with its own room (below) |
| The summary model, Gemma 4 26B | 14.8 GB, all of it on one GPU ([recap.md](recap.md)) |

<details><summary>The hybrid's parts</summary>

The hybrid's parts take turns on the GPU, and on a server set to wait for room each waits for its
own room before it is loaded ([engines.md](engines.md#on-a-gpu-it-shares)):

| Part | Room it waits for |
|---|---|
| SE-DiCoW | about 7.5 GB |
| Cohere Transcribe | about 7.5 GB |
| the aligner | 12 GB (Qwen3-ASR's) |
| the diarizer | 1.5 GB and 1 MB for each second of the recording (5 GB for an hour) |
| Pandemonium, where the hybrid runs it | 12 GB |

</details>

What a model does when its GPU runs out of memory is on [models.md](models.md).

## Which GPU a model goes on

On a server whose GPUs other people's jobs use too, don't tie the server to one GPU. Let it see
them all, or name the ones it may use, by nvidia-smi's numbers or UUIDs:

```sh
CUDA_VISIBLE_DEVICES=4,5,6,7 ./run.sh
```

- The server sets `CUDA_DEVICE_ORDER=PCI_BUS_ID`, so that CUDA numbers the GPUs as nvidia-smi
  does.
- A speech model is loaded in the server itself; Pandemonium, the hybrid's workers and the summary
  model run as programs of their own that see their GPU and no other.
- A speech model left loaded stays on its GPU for the next job, or the next live text, while that
  GPU has room for it; else it is loaded again on another GPU that has room.
- CUDA keeps a few hundred MB for the server on each GPU a speech model has been loaded on, until
  the server stops.
- Jobs run one at a time, however many GPUs there are.

## Waiting for room

Set `AUDIOCOOL_GPU_WAIT_FOR_ROOM=1` (or `yes`, `true`, `on`; the chart's `gpu.waitForRoom`) on a
server whose GPUs other programs use too. Then no model is ever loaded on a GPU without room for
it, where it could push another program's work out of memory. What wants a model waits:

- **A job** is put off for ten seconds and queued again while no GPU has room, so the jobs after
  it, and live text, go on. The Jobs page, the meeting's page and the recap's tab say "Waiting for
  room on a GPU: 9.1 of the 12.0 GB it needs are free". Cancelling the job ends the wait.
- **A model no GPU here can ever hold** doesn't wait: the job fails at once, as Qwen3-ASR does on
  a 12 GB card ("Qwen3-ASR 1.7B needs 12.0 GB of a GPU's memory free, more than any GPU here can
  have (the largest has 12.0 GB in all, about 0.5 GB of it never free)") and a recap on a T4
  (15 GB). Without the setting it is loaded after the 20 seconds and may run, with less to spare.
- **A recording never waits**; its live text does. The Record page says *Live text waits for room
  on a GPU*, *the recording goes on* (the stream's `live.waiting`), then *Live text is starting…*.
  With no room by the end, there is no live text, and the transcription waits in the queue.
- **A reply for the phone** looks for 20 seconds and is then refused: `503` "Gemma 4 26B has no
  room just now: try again shortly". The phone then uses its own summary model, where it has one.

<details><summary>The finer points</summary>

- Before a speech job looks, the summary model is stopped unless it is writing a reply for the
  phone.
- A job beside somebody else's recording, on a server people sign in to, doesn't wait: it has
  another GPU with room, else the processor, or is put off and tried again shortly.
- Where nvidia-smi can't say (it isn't there, or lists no GPU), nothing waits; once something has
  begun to wait, a reading that fails counts as no room yet.
- A look can't see what a model is still to take: a speech model's memory peaks only as it
  transcribes, well after it is loaded. Two servers waiting on one GPU can still both take the
  room at once; a short random pause before each load narrows that race.
- The log says when a model begins to wait (how much it needs, and the most one GPU has free) and
  when it stops.

The rules in full are in `desktop/audiocool_desktop/gpus.py`.

</details>

## Holding a GPU

Between two jobs the server holds nothing of its GPUs, so another program may take one and the
next job finds no room. Set `AUDIOCOOL_GPU_HOLD=1` (the chart's `gpu.hold`) and the server keeps
one GPU's memory for itself. It is off unless set.

> [!WARNING]
> Hold only a GPU that is the server's to take: other programs find that GPU full for as long as
> the server runs, whether or not it has anything to do.

| Value | What is held |
|---|---|
| `1`, `yes`, `true`, `on` | the GPU with the most free memory as the server starts, of those it may use |
| a UUID or the start of one, `AUDIOCOOL_GPU_HOLD=GPU-1a2b` | that GPU, as `nvidia-smi -L` lists them and `CUDA_VISIBLE_DEVICES` takes them |
| `0`, `no`, `false`, `off`, empty or unset | nothing |

A number is yes or no, never a GPU's. The server takes all that is free of that GPU but half a
gigabyte, then every two seconds what has come free, and gives its own models and programs their
room from it. It doesn't need `AUDIOCOOL_GPU_WAIT_FOR_ROOM`; where both are set, what the hold has
counts as room for whatever waits.

<details><summary>Its limits</summary>

- It holds one GPU. A model that doesn't fit there goes on another GPU with room, shared as
  before.
- A model in the server has its budget's worth of the GPU and no more; where a batch wants more,
  it is halved, as whenever the GPU runs out of memory.
- A program of the server's that runs out of memory with its share is run once more with all the
  hold has. Against another program that takes memory as it comes free, the job then fails for
  want of memory.
- As it starts, the server waits for PyTorch's workspaces before it holds anything: a few seconds,
  a minute and a half at the most.
- The memory is let go of when the server stops, and by the driver if it is killed.
- Where PyTorch has no CUDA, nvidia-smi can't say which GPUs there are, or the setting names none
  of the GPUs the server may use, the log says so once and nothing is held; the server starts.

How the hold gives and takes back memory is in `desktop/audiocool_desktop/gpuhold.py`.

</details>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/gpu-times-dark.svg">
  <img src="../figures/gpu-times-light.svg" alt="The hybrid engine took 253 to 263 s over a 49.5-minute meeting in eleven runs with the GPU held, and 257 to 264 s in six runs without; three more held runs took 393 to 403 s, which was not explained.">
</picture>

Over a 49.5-minute meeting the hybrid took 253 to 263 s in eleven runs with the GPU held and 257 to
264 s in six without; three more held runs took 393 to 403 s, not explained
([the record](../evaluation/gpu.md#a-gpu-held-for-the-server)).

### Check that it worked

The log says which GPU is held as the server starts, and each change of a gigabyte or more.
`/ui/api/info` has it as `gpuHold`: the GPU's number and UUID and what it leaves free, and, for an
admin where people sign in, what is held in MiB and how many models and programs have room from it
just now; null where nothing is held. The phone's API doesn't say.

## See also

- [The speech models](models.md) and [Speaker by speaker](engines.md): what each does when memory
  runs short.
- [Settings reference](settings.md): every environment variable.
- [GPUs in the cluster](../deploy/gpus.md): in Kubernetes.
- The record: [GPUs in a cluster](../evaluation/gpu.md).
