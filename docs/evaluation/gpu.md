# GPUs in a cluster

The server on a GPU: in a kind cluster, the speech models on one GPU and Pandemonium with the
summary model sharing it; and a GPU held for the server against other programs. Part of [how
AudioCool was tested](../EVALUATION.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/checks-gpus-dark.svg">
  <img src="../figures/checks-gpus-light.svg" alt="On one GPU in a kind cluster, the server with Qwen3-ASR passed its 79 checks and a person's whole way three times, Pandemonium and the summary model passed, and the hybrid engine passed on a 120-second excerpt; on a 49.5-minute meeting the hybrid did not finish, the shared machine having stopped the cluster for want of memory.">
</picture>

- On one GPU of a kind cluster, the server with Qwen3-ASR passed its 79 checks, and a person's whole
  way, from another machine, three times ([The server on a GPU, in a
  cluster](#the-server-on-a-gpu-in-a-cluster)).
- Pandemonium and the summary model passed beside it on the same GPU; the hybrid engine passed on a
  120-second excerpt and did not finish a 49.5-minute meeting, the shared machine having stopped the
  cluster for want of memory ([Speaker by speaker and summaries, in a
  cluster](#speaker-by-speaker-and-summaries-in-a-cluster)).
- With one GPU and two people, the other person's jobs ran on the processor while one recorded, and
  the live text was a median of 1.0 to 1.3 s behind ([The server on a GPU, in a
  cluster](#the-server-on-a-gpu-in-a-cluster)).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/gpu-times-dark.svg">
  <img src="../figures/gpu-times-light.svg" alt="The hybrid engine took 253 to 263 s over a 49.5-minute meeting in eleven runs with the GPU held, and 257 to 264 s in six runs without; three more held runs took 393 to 403 s, which was not explained.">
</picture>

- Holding the GPU left 554 MiB of 23,264 free, and another program asking for 1,578 MiB ran out of
  memory while the server's own models got their room. The hybrid took 253 to 263 s over a
  49.5-minute meeting in eleven runs held and 257 to 264 s in six not; three more held runs took 393
  to 403 s, and why was not found ([A GPU held for the server](#a-gpu-held-for-the-server)).

> [!NOTE]
> [The server on a GPU, in a cluster](#the-server-on-a-gpu-in-a-cluster) says Qwen3-ASR was taken
> for the better of the two speech models, "which has not been measured on open data". It had been,
> on AMI: 19.35 % word error against Parakeet's 20.54 % on the 12 held-out meetings ([Meetings, on
> the desktop](speech-recognition.md#meetings-on-the-desktop)). The sections of `desktop/README.md`
> these entries name are now on [GPUs on a server](../desktop/gpu.md).

## The server on a GPU, in a cluster

**In short.** A kind node got one GPU from a rootless docker, the server's pod was given it under
the restricted standard, and the speech models ran on it (`check-gpu.sh`: 10 checks, none failed);
with Qwen3-ASR alone the server passed 79 checks, a person's whole way three times, and two people
at once, the other's jobs on the processor. Data: the JFK clip and the harness's three invented
people. Marks: agent-run, 12 December 2026; not agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** Whether the chart's GPU half works in a real cluster: the cuda image builds, a kind
node gets a GPU from a rootless docker, NVIDIA's device plugin offers it, the server's pod is given
it under the restricted pod security standard, and the speech models run on it there; and, on a
machine whose other GPUs are in other people's use, whether the node and its pods can be kept to
the one GPU they were given.

**Data.** The JFK clip (`desktop/tests/data/jfk.m4a`), in the pod and from Chrome's fake
microphone. The kind harness's three invented people (`deploy/kind/realm.json`).

**What ran.** Stage 1d ([The chart, on a kind cluster](deployment.md#the-chart-on-a-kind-cluster)) with the
GPUs' part of the harness that stage 1e has (`AUDIOCOOL_KIND_GPUS`, `AUDIOCOOL_KIND_NODE_DATA`, the
node's CDI spec made in the node), on 12 December 2026; stage 1e's first try on the GPUs is at the
end of that section, and stage 1e as committed at the end of this one.

**Method.** On a shared machine with eight RTX A5000s (24 GB each, driver 595.112.07, NVIDIA
Container Toolkit 1.20.2), of which one was free: this account's rootless docker (29.9.3) given
the GPUs as `deploy/kind/host-setup.sh` does it (a CDI spec, the NVIDIA runtime as docker's
default with settings of the account's own, CDI on), and host-setup's three `docker run` tries.
The cuda image built from `desktop/Dockerfile` (`FLAVOUR=cuda`). A second kind cluster beside the
CPU one, with its own name, state, network and ports, made by `deploy/kind/up.sh --gpu` with
`AUDIOCOOL_KIND_GPUS` naming the free GPU and `AUDIOCOOL_KIND_NODE_DATA` putting the node's images
and the models volume on a second disk; real Keycloak 26.8.2, oauth2-proxy v7.15.6, ingress-nginx
and NVIDIA's device plugin v0.20.2. Then `deploy/kind/check-gpu.sh`, `deploy/kind/check.sh`,
`deploy/kind/carry-bundle.sh` with a bundle of Parakeet and `check.sh` again, and
`desktop/tools/cluster_check.py` against the cluster (headless Chrome, muted). `up.sh --gpu` and
`check-gpu.sh` were then run once more on the same cluster.

**Result.**
- Docker: hello-world ran; a container asking as kind's node does (privileged, by a mount) and one
  asking by CDI (`--device nvidia.com/gpu=all`) each listed the eight GPUs; one that didn't ask got
  none. One asking by CDI for a single GPU had only that GPU.
- The cuda image built in 213 s, 7.83 GB (torch 2.8.0+cu128). In a container given one GPU,
  PyTorch saw it.
- The first `up.sh --gpu` failed: the device plugin's pod could not start, because the node's CDI
  spec, the host's mounted in, named a file of the driver where it is on the host
  (`/usr/share/vulkan/icd.d/nvidia_icd.json`), and the host's runtime puts it elsewhere in the node
  (`/etc/vulkan/icd.d/`). `up.sh` now makes the node's spec in the node. With that, `up.sh --gpu`
  made the cluster in 487 s (the speech models downloaded into the volume), and the node offered
  exactly one GPU.
- `check-gpu.sh`: 10 checks passed, none failed. The server's pod asked for one GPU with the
  runtime class `nvidia`, its nvidia-smi listed only the GPU it was given (by UUID), and the
  namespace still enforced the restricted standard. PyTorch saw one RTX A5000. Parakeet TDT 0.6B
  v3 and Qwen3-ASR 1.7B each transcribed the clip on `cuda:0` ("ask not what your country can do
  for you"). The run made again later gave the same 10.
- `check.sh`: 71 passed, none failed; after the bundle was carried in, 71 again.
- `cluster_check.py`: 31 passed, none failed, in 423 s. The recording's transcript came from
  Qwen3-ASR 1.7B, which the server put on GPU 0 (its log: 23.2 of 24.0 GB free there) and loaded
  in 8.3 s.

**Caveats.** One GPU only, so nothing here shows two GPUs in one pod, the summary model on a
second GPU, or the summary model at all (`up.sh --summaries` was not run: it doesn't fit beside
both speech models on one 24 GB card). Two people at once with real models was not run. A kind
node is a privileged container, so it has every GPU's device file whatever it asks for; what keeps
its pods to the chosen GPU is the node's CDI spec, which names only that one. The machine was
busy (load 35 to 50 on 56 cores), so the times are only a guide. Each run was made once, apart
from `up.sh --gpu` and `check-gpu.sh`, which were made twice.

**Marks.** Agent-run, 12 December 2026. The scripts' own rules (the GPUs chosen, the mounts, the
seeding and emptying of the node's folders) are automated, in `deploy/tests/test_kind_scripts.py`.
The cluster runs are not part of the suite. Not agent-checked, not person-checked.

**Stage 1e as committed, on a GPU, with Qwen3-ASR alone** (12 December 2026). The `cuda` image of
the commit (its 51 `audiocool_desktop` files the commit's, by SHA-256) on a new kind cluster, made
by `up.sh --gpu` with the one RTX A5000 that had room (`AUDIOCOOL_KIND_GPUS`, by UUID) and a values
file of the cluster's own on top of `values-gpu.yaml`, whose speech models are Qwen3-ASR 1.7B and
its aligner alone. Parakeet was left out at the owner's word: they want the best transcription
there is, and take Qwen3-ASR for the better of the two, which has not been measured on open data.
`up.sh --gpu` made the
cluster in 6 min 11 s, the speech models downloaded into its volume. `check.sh` passed 79 checks
and failed none, `check-gpu.sh`'s among them, and `check-gpu.sh` on its own 9: the volume held the
text reader, the voiceprint model, Qwen3-ASR 1.7B and its aligner, every file as pinned, and no
Parakeet; the server's pod had the one GPU given to the node; Qwen3-ASR 1.7B transcribed the clip
on `cuda:0`. Then `up.sh` ran again with the logins of `deploy/kind/logins.json`, in 45 s: the
realm had changed, so Keycloak started again, and the speech models were not fetched again.
`check.sh` passed 81 and failed none, the two more being the login `admin`, which signed in through
Keycloak's form, got the app's page, and was `admin`, an admin, by the server's word. Last, a
headless Chrome (muted) on another machine of the network, through an HTTPS proxy in front of the
cluster's two ports (the machine, the proxy and the script that drove the browser are not in the
repository), went through the whole way three times, 41 checks each, none failed: ada signed in
(0.3 to 0.5 s after the click, as everybody did), recorded 25 s with live text from Qwen3-ASR,
and got a session as long as the time recorded (25.2 s for 25.1 to 25.2 s) and its transcript
5 s after Stop; she uploaded a 65.0 s file (12.5 MB) from the Import page, transcribed 8 to 10 s
after she chose it; grace saw none of it; mallory was refused, on a page with a way to sign out,
and the API refused her (403); admin signed in, was an admin, got the admin settings and signed
out; ada deleted what she had made and signed out; every request stayed on the proxy's address,
none got a 5xx, none failed. The browser check's first three rounds had each stopped at mallory's
step, on a fault of its own: it asked the API from the refusal page, whose policy
(`default-src 'none'`) lets it make no request, and Chrome kept to that; it now opens the API's
address as a page instead. `cluster_check.py` and `two_people_check.py` did not run on this
cluster; they ran on the next one (below).
Marks: agent-run. The logins' rules are automated (`deploy/tests/test_kind_logins.py`). Not
agent-checked, not person-checked.

**Two people at once and a person's whole way, on the GPU, with Qwen3-ASR alone** (12 December
2026). The same image and values on the same machine, the cluster made again by `up.sh --gpu` on
another of its GPUs (by UUID), `check.sh` and `check-gpu.sh` passing. A headless Chrome (muted) on
that machine drove `desktop/tools/cluster_check.py` three times, 34 checks each, none failed:
ada signed in 0.5 to 0.8 s after the click, recorded 26 s from the fake microphone (the JFK clip
again and again), and had a recording of 26.2 s, whose transcript by Qwen3-ASR 1.7B on the pod's
GPU (2.3 to 2.8 s, by the server's own record of the job) was on her page 4.6 s after Stop (the
check looks every 2 s); the model loaded in 8.6 s as the first recording began. It drove
`desktop/tools/two_people_check.py` three times. While ada recorded, grace's three jobs ran on the
processor, each with a copy of the model of its own, as the server's rule for a server with one
GPU has it (its record of each: `cpu`): 105 to 115 s for 72 s of sound, the first of them started
again from the beginning when the recording began, and 23 to 26 s for 11 s, where with nobody
recording the GPU took 1.2 to 1.7 s for 11 s; all three were done while ada still recorded, 141 to
154 s after grace's upload. ada's own upload waited, and once she stopped ran on the GPU with her
recording's job (1.2 to 1.3 s, and 6.6 to 7.2 s for 153 to 165 s of recording). Her live text, by
Qwen3-ASR on the GPU, was on her page a median 1.0 to 1.3 s after each line's end (at most 4.2 to
5.6 s), with at most 4.2 s of the recording without a line. Every transcript and the live text had
the clip's "country", and neither person was told anything of the other's. The first of those
runs failed one check, by a fault of the check's own: it compares the phases grace's jobs show
beside the recording with those it sees of her jobs with nobody recording, and looking every half
second it missed the shorter phases of a job that is over in 1.2 s (the loading phase, a few
milliseconds with the model loaded, and the aligner's, 0.1 to 0.2 s). It now looks every 20 ms,
and names what looking can't tell, the jobs' loading phase, as skipped; the second and third runs
passed, 79 checks each, with that one skipped. On that machine a fresh Chrome also waited 18 to
25 s for a desktop keyring over D-Bus before its first request; the checks' Chrome now keeps the
key in its own profile (`--password-store=basic`), and its first page came in 0.3 s. Beside a
recording on a server with one GPU, a person's job shows "Loading Qwen3-ASR 1.7B" for as long as
its own copy takes to load on the processor, where with nobody recording the same words last
milliseconds. Marks: agent-run. The checks' judging is automated (`tests/test_two_people_check.py`,
`tests/test_cluster_check.py`); the runs are not part of the suite. Not agent-checked, not
person-checked.

</details>

## Speaker by speaker and summaries, in a cluster

**In short.** In a pod on one GPU, Pandemonium told the four voices of an AMI excerpt apart, with
the summary model writing a recap beside it, and the hybrid did too, but it did not finish a
49.5-minute meeting: the shared machine, short of memory, stopped the cluster. Data: a 120-second
excerpt of IS1009a, and EN2002c. Marks: agent-run, 12 and 13 December 2026; not agent-checked; not
person-checked.

<details><summary>The full entry</summary>

**Question.** Whether the optional Pandemonium engine runs in the chart's deployment, and the
summary model beside it and the speech models on one GPU. The models Job makes Pandemonium's
environment on the models volume with the image's own Python, and the server runs it in its pod
on a GPU: read-only, offline, under the restricted pod security standard.

**Data.** A 120-second excerpt of AMI meeting IS1009a (the mix of the headset microphones, from
460 s, 16 kHz mono). Its manual annotation has four people speaking in it. CC BY 4.0; not in
this repository. The JFK clip for the GPU checks.

**Method.** The cuda image built from `desktop/Dockerfile`, on the kind cluster of "The server on
a GPU, in a cluster", with one RTX A5000. `deploy/kind/up.sh --gpu --pandemonium`, with
Qwen3-ASR 1.7B and its aligner as the speech models. Then `deploy/kind/check.sh`, and
`deploy/kind/check-gpu.sh` with the excerpt (`check.py --meeting`): a person's command-line
token sends it to the server as an import, the server transcribes it with Qwen3-ASR and then
runs Pandemonium on it by itself, and the check reads how many voices were told apart. Done
twice. Beforehand, the volume's part was filled in a container with the Job's limits (2 GiB,
read-only root), carried as a bundle into a container with no network, and checked there.

**Result.**
- The Job made the environment in 176 s (pip 139 s), 6.9 GB and 56,254 files, each listed with
  its SHA-256. With the models, the part is 9.9 GB. The Job of the next image, with the same
  lock, found it whole and left it alone (80 s). In the container trial it kept within 2 GiB of
  memory.
- The first try on the GPU failed. The image had no C compiler, which Triton (under the engine's
  PyTorch) needs the first time it builds its CUDA driver module and NeMo's Triton kernels. The
  cuda image now has Debian's gcc and the C library's headers (212 MB).
- With that, `check.sh` and `check-gpu.sh` passed, the second one twice. Pandemonium told
  **four voices** apart in the excerpt, as many as the annotation has, and the transcript's lines
  went to all four. The speakers job took 52.9 s the first time in the pod and 46.6 s the second.
  Transcribing the excerpt took 16.9 s.
- Only the number of voices was compared with the annotation, not who spoke when.

**The summary model beside them, on the same GPU.** The image of the branch that also has the
wait for a GPU with room (`gpu.waitForRoom`; `desktop/README.md`, "Waiting for room instead"), on
the same cluster with it on: `up.sh --gpu --pandemonium --summaries`, so that Qwen3-ASR,
Pandemonium and the summary model (Gemma 4 26B, 14.8 GB on the GPU) take turns on the one RTX
A5000, of which CUDA contexts, other programs' and the server's own, held about 1.4 GB. `check.sh` and `check-gpu.sh`
passed again, the excerpt's four voices among them. Then a script outside the repository sent the
excerpt with ada's command-line token and read the session as its jobs ran, and the GPU's memory
every 2 s: Qwen3-ASR transcribed it in 14 s (the GPU at most 8.2 GB in use, the others' contexts
included), Pandemonium told its voices apart in 66 s (at most 5.5 GB), and the summary model wrote
the recap by itself in 8 s (at most 16.6 GB: the recap unloads the speech model first), 90 s after
the import: titled "Multifunctional Remote Control Design Discussion" (the AMI meetings are about
designing a remote control), 210 characters of summary, 3 topics, 1 decision, no action items
and no open questions. Seven minutes later the GPU was back to the 1.4 GB it began with: the
summary model stops after 5 minutes without a request. No job had to wait for room. Only that
the recap was written was checked, not what it says against the meeting.

**On the cluster of "Stage 1e as committed", from another machine.** The same image, on the cluster
of the last paragraph of
[The server on a GPU, in a cluster](#the-server-on-a-gpu-in-a-cluster)
(Qwen3-ASR alone, the logins of `deploy/kind/logins.json`), upgraded by `up.sh --gpu --pandemonium
--summaries` with the wait for room on, in 10 min 26 s. Its models Job fetched the summary model and
Pandemonium's models, made Pandemonium's environment (2 min 23 s, then 32 s to list its files), and
found the speech models as pinned: 30.5 GB on the volume. `check.sh` passed 83 checks and failed
none, and `check-gpu.sh` with the excerpt its 15: four voices of four, the speakers job 56 s, the
excerpt transcribed in 18 s. Then the headless Chrome on another machine of the network went the
whole way three times through the HTTPS proxy, with a step of its own now, in which ada uploads the
excerpt from the Import page and waits for its voices and its recap on its page: 46 checks each
time, none failed. Every sign-in took 0.3 to 0.4 s after the click (mallory's refusal 0.1 to 0.2 s),
and ada's 25 s recording had its transcript 5 s after Stop. The excerpt was transcribed 44 to 56 s
after she chose it, its lines went to four voices, and its recap, of 210 characters and 3 topics
each time, was written 1.5 to 1.8 minutes after she chose it (by the server's log): the summary
model was up in 4.3 to 4.4 s, and each recap took 1.7 to 6.1 s. Her upload of 65 s, transcribed 8 to
10 s after she chose it on this cluster before, was transcribed 40 to 79 s after. That is the queue.
With Pandemonium as the model for voices, each session has a speakers job after its transcript, and
the jobs take turns on the one GPU: Pandemonium took 31 to 47 s for her recording (one voice), 31 to
32 s for her upload, and 32 to 38 s for the excerpt, and each upload waited for the job before it.
The recaps waited for the other jobs and then ran one after another. No job had to wait for room.

**Marks.** Agent-run, 12 December 2026. People's reference: the number of speakers, from AMI's
annotation. Not agent-checked, not person-checked.

**The hybrid engine, in a cluster.** The same kind of cluster with one RTX A5000, the cuda image
built from the branch that puts the hybrid engine in the chart (`up.sh --gpu --hybrid`), Qwen3-ASR
1.7B and its aligner as the speech models, the wait for room on, no Pandemonium and no Parakeet.
Data: the excerpt above, and AMI's longest meeting, EN2002c (its first distant microphone,
Array1-01, 49.5 minutes, 16 kHz; CC BY 4.0, not in this repository).
- The models Job filled the volume with the hybrid's part in 12 minutes: its 10.8 GB of models,
  then about three minutes for each of its three environments, 30.5 GB in all. The Job of an
  image built again under the same tag, which `up.sh` now runs again, found it all as pinned in
  2 minutes.
- `check.sh` passed, and `check-gpu.sh` with the excerpt its 7 checks, twice (two images): the
  three environments see the GPU in the pod and import what their parts need; the hybrid told
  four voices apart, as many as the annotation has, and the transcript's lines went to all four;
  its own transcript had 41 lines, each one voice's, with 39 pairs of lines of two voices going
  on at once. The GPU was at most 8.4 GB in use (8,634 MiB by nvidia-smi, other programs' 1.1 GB
  included).
- The server's container, its memory read from its cgroup (`memory.current` and `memory.stat`
  every half second, `memory.peak` after), with a limit of 48 GiB: at most 19.1 GiB as the cgroup
  counts it (`memory.peak`). At the highest sample (19.1 GiB, as the hybrid finished its
  transcript), 16.6 GiB of it was the page cache of the model files and the environments'
  libraries the container had read, and 2.5 GiB its processes' own (anonymous) memory. The
  anonymous memory was at its highest, 3.1 GiB, while the hybrid's diarizer told the voices apart
  (the page cache then 15.9 GiB), at most 3.0 GiB while the hybrid transcribed the excerpt, and
  1.4 GiB in Qwen3-ASR's job. The limit was never reached (`memory.events`: max 0).
- With the chart's default limit, 8 GiB, EN2002c was imported, transcribed by Qwen3-ASR (94 s)
  and its voices told apart (30 s, four voices), and the hybrid began its own transcript. Less
  than two minutes into that, 4.4 minutes after the import began, the machine's systemd-oomd
  killed the account's docker service, every kind node with it, for memory pressure in the
  account's services; the machine, shared, was short of memory at the time. Until then the
  container was at most 4.2 GiB, well under its limit: its processes' own memory at most 4.0 GiB,
  the page cache at most 0.4 GiB (the files were in the cache already, from the run before, and
  counted elsewhere). The rest of that transcript was not measured.
- Only the number of voices was compared with the annotation, for the excerpt.

**Marks.** Agent-run, 13 December 2026. People's reference: the number of speakers, from AMI's
annotation. Not agent-checked, not person-checked.

</details>

## A GPU held for the server

**In short.** Held, the GPU left other programs 554 MiB of 23,264 while the server's own models and
programs still got their room and gave it back after each; the hybrid took 253 to 263 s over a
meeting held and 257 to 264 s not, and three slow held runs, 393 to 403 s, were not explained. Data:
AMI's IS1009a and EN2002c, and the JFK clip. Marks: agent-run, 14 December 2026; not agent-checked;
not person-checked.

<details><summary>The full entry</summary>

**Question.** Whether a server set to keep one GPU's memory for itself (`AUDIOCOOL_GPU_HOLD`,
desktop/README.md's "Holding a GPU") does so on a real GPU with PyTorch's own allocator: that
another program finds the GPU full, that the server's own models and programs still get their
room there, that the hold has the memory again after each, and what it costs a job in time and
in its transcript.

**Data.** The first four minutes of IS1009a and the whole of EN2002c (49.5 minutes), both from
the distant microphone (AMI, CC BY 4.0, not in this repository); the JFK clip
(`desktop/tests/data/jfk.m4a`, public domain) for the recordings and imports made through a
browser; and tensors of no content for the check of the allocator.

**Method.** On one RTX A5000 (24 GB, 23,474 MiB of it free) of a shared machine, given to the
runs by its UUID, with PyTorch 2.8.0 (CUDA 12.8) in the server's process, on 14 December 2026.
The figures are from the code as committed unless a line says otherwise.

- `desktop/tools/gpu_hold_check.py`, which is in this repository: the hold as the server makes
  it; another program asking for a gigabyte more than the hold leaves; tensors of mixed sizes
  in the process, as a model's; a program of the server's own that takes 3,000 MiB; one that
  asks for a gigabyte more than it was given; a program beside a model in the process; two
  threads' first matrix products while a model has room; and two programs given room at once.
  The driver's free memory is read every 100 ms. Run leaving the server's own half gigabyte
  free, and leaving 8 GB.
- The app itself (its job queue, library and web API in one process, as the tests run it, with
  stand-ins for live text and who-is-who's models), with the hold installed and its thread
  running. The four minutes, imported through the phone API, were transcribed by Qwen3-ASR, by
  the hybrid with Pandemonium, by Qwen3-ASR again and by Pandemonium alone, in that order, so
  that each kind of model follows the other; the whole meeting by Qwen3-ASR and then the
  hybrid. What the hold had, what the driver had free and what PyTorch had cached were sampled
  every 250 ms, and each thing the hold did with the memory was written down.
- The whole meeting with the GPU held and not, by turns, nothing else of these runs going on
  beside them: through the hybrid alone (three times each way), and through Qwen3-ASR and then
  the hybrid (six times held, in three of them with what SE-DiCoW's process did written down
  every second, and twice not). "Not" is the same script with a hold that has nothing, being
  told to leave more free than the GPU has. Once more with nothing held on a GPU of which
  another program had taken all but 13.2 GB, about what a model in the server has under the
  hold; and once, held, with the desktop's test suite running on the processor. These were run
  before the last changes to the code (below); the other bullets' runs were made again after
  them, the app's on the whole meeting once.
- The summary model's own server (llama.cpp, Gemma 4 26B) started under a hold that left 6 GB
  free, asked for one reply and stopped.
- The server itself, started as a hosted one is (`python -m audiocool_desktop` over HTTPS, a
  library of its own) and holding the GPU by its UUID, with the hybrid and Pandemonium,
  Qwen3-ASR for live text and the summary model. A headless Chrome on the same machine, twice
  over: 40 s recorded on the Record page from a fake microphone playing the clip, with live
  text, then the clip as a file of 45 s from the Import page; the server transcribed each with
  the hybrid and wrote each one's recap.

**Result.**

- The hold took the GPU from 23,264 MiB free to 554: 22,528 MiB in placeholders, and 182 MiB
  that it has PyTorch take first (below). Another program that then asked for 1,578 MiB ran
  out of memory.
- A model in the server's process: 4,411 MiB of tensors in the check, and Qwen3-ASR and the
  hybrid's aligner in the app (12 GB given to each). The driver never had more free while they
  were loaded than before: 554 MiB in the check, where PyTorch gave none of its cache back to
  find room for the tensors, and 522 to 554 MiB in the app, on the whole meeting as on the
  four minutes.
- A program of the server's own: the check's was given 4,652 MiB free for its 3,000, took them,
  and the hold had the memory again within 0.2 s of its end, having taken nothing while it ran.
  In the app the hybrid's parts were given 2 to 6 GB of what the hold had (the diarizer, by the
  meeting's length), 8 GB (SE-DiCoW, Cohere Transcribe) and 12 GB (Pandemonium) the same way,
  and the summary model's server 16 GB, on which it started in 4.6 s, wrote 103 tokens a second
  and answered.
- A program that asked for a gigabyte more than it was given ran out of memory, was run once
  more with all the hold had (23,084 MiB free) and ended well; the hold then had everything
  again. Beside a model in the process with 3,111 MiB of its room spare, a program was given
  its room and the model still had those 3,111 MiB after. Two programs given room at once, the
  second before the first had taken anything: 4,652 MiB free for the first, 8,748 with the
  second's on top, and both took their 3,000.
- After every job the hold had all it had before: 22,528 MiB after the four jobs on the four
  minutes and after the two on the whole meeting, with 546 MiB free.
- The server itself: every check of the browser's came out right in both rounds (the recording
  as long as the time recorded, live text, the upload's words on its page), its eight jobs
  ended well (four of the hybrid's, 66 to 70 s each, and four recaps), and its log has no
  error. It held 22,528 MiB as it started and gave the GPU back as it stopped.
- Time, on the whole meeting. The hybrid took 253 to 263 s, by its own count, in eleven runs
  with the GPU held, the one beside the test suite and the one with the code as committed (258
  s) among them, and 257 to 264 s in six with nothing held, the one on the part-taken GPU among
  them: the diarizer 19 to 20 s, SE-DiCoW 107 to 115 s, Cohere Transcribe, the aligner and the
  lines 82 to 88 s together (30 to 31 s of them Cohere Transcribe's), Pandemonium 42 to 46 s.
  Qwen3-ASR took 99 to 104 s either way. Three more runs under the hold took 393 to 403 s, 243
  to 257 of them SE-DiCoW's: see the caveats.
- The transcripts. Pandemonium's of the four minutes was the one made without a hold, line for
  line, times included ([Pandemonium's speakers for the
  hybrid](speech-recognition.md#pandemoniums-speakers-for-the-hybrid)), and the hybrid's had the same counts (31
  lines in four voices from 351 words, 2 of them given Pandemonium's speaker). On the whole
  meeting the hybrid wrote 777 lines in four voices from 10,561 words (5,950 SE-DiCoW's, 4,611
  Cohere Transcribe's, 60 given Pandemonium's speaker) every time. Run alone, its transcript
  under the hold was the one without in every field of every line. Run after Qwen3-ASR in the
  same process, it was that one again with nothing held, and under the hold another, the same
  in all twelve such runs, the one with the code as committed and those with other sizes of
  placeholder among them: no line's words or speaker differed, but some words' times in 11
  lines did, by 0.56 s at most, and with them four lines' starts or ends; Qwen3-ASR's own
  transcript had 511 lines for 509. By PyTorch's own count it ran out of memory 75 times during
  Qwen3-ASR's job under the hold, in each of the five runs in which that was read, each time
  inside itself (no batch was halved and the server's log has nothing), where the model has its
  12 GB and the half gigabyte left free; with nothing held and 13.2 GB free, on the part-taken
  GPU, not once, and the transcript was the one made with the whole GPU free. With the model's
  room in one piece of 12 GB, tried once, it was 50 times and the same transcript as in pieces
  of 4 GB: so the pieces are not what it ran short for. The likely path from there to the
  aligner's times, read in PyTorch's source (`aten/src/ATen/native/cudnn/Conv_v8.cpp`) and not
  shown by a run: a convolution whose workspace doesn't fit is run by another of cuDNN's plans,
  and that plan is kept for convolutions of that shape for as long as the process lives, the
  aligner's after it among them. Which of the two transcripts is nearer the reference was not
  scored.
- What the runs changed in the code. With the largest placeholders 2 GB, as first written, the
  driver had over a gigabyte free in 152 of 421 samples while Qwen3-ASR was loaded on the whole
  meeting (up to 4,540 MiB) and in 22 of 26 while the aligner was (up to 8,682 MiB): both ask
  for blocks of up to 2.2 GB, PyTorch had none of that size among those it was given, and gave
  its cache back to the driver to find one. They are 4 GB now. And PyTorch keeps a workspace of
  8.1 MiB for cuBLAS for each thread that runs matrix products at once, from the thread's first
  product on; taken while a model had room, it sat in a block the model was given, which the
  driver then couldn't have back. The first runs came back a block short after any model; and
  in the server itself, with two such blocks of 4 GB (the live text's thread and the job's),
  the summary model's server was 0.1 GB short of its room, ran out of memory as it loaded, and
  all four recaps of a first try failed. The server now has PyTorch make eight of them before
  it holds anything (the 182 MiB above), which the threads that come later are given: no block
  of a model's had anything of PyTorch's in it after, in the check, in the app or in the
  server, and a program that needed 21,504 MiB was given it. A second agent then read the code
  for faults in its locking and its counting, trying them against the tests' stand-in for the
  GPU, and three things were changed for it: two programs given room at once each have their
  own (the second had been given what was free for the first, and one of them ran out of
  memory), which the check has as its last step now; a reading of the free memory that fails
  once room has been given no longer leaves that room given for good, with nothing taken ever
  after; and the server waits for the hold's first look as it starts, so that the workspaces
  are made before anything else of it runs on a GPU.
- What the hold does not do. As a model in the server's process is let go of, PyTorch gives its
  memory to the driver and the hold takes it from there, and in between the driver had it free,
  for any program to take: 12,834 MiB for 0.29 to 0.32 s, five times. And a program's share is
  free memory while it runs, as the README says: with Pandemonium's share the driver had 12,834
  MiB free, of which it used 10.1 GB on the whole meeting, by PyTorch's count, and 4.8 GB on
  the four minutes.

**Caveats.** One GPU model and one PyTorch version, and one GPU: what the hold does where the
server loads a model on another GPU than the held one ran against a stand-in in the tests, not
on two GPUs. Nobody else's program asked for the GPU during the runs above but the check's own:
the moments in which the driver had memory free are measured, and what another program does
with them is not. It was seen once, unplanned and not in the runs counted above: a test of the
desktop's suite, run on the same machine with its GPUs in sight, started a second hold on the
same GPU (the test has a stand-in for PyTorch now). Within 11 s of the first hold giving the
hybrid's diarizer its 6 GB, the second had them and the diarizer ran out of memory as it
loaded; run once more with the 15.6 GB the first still held, it lost those to the second as
well, and the job failed with the message for a GPU out of memory. A program beside a model in
the process ran with the check's tensors, not with the app's models. In three runs of Qwen3-ASR
and then the hybrid under the hold (one with the code as it stood before the last changes
above, one before the workspaces were made ahead, one with a placeholder of 12 GB, which the
code doesn't have), SE-DiCoW's part took 243 to 257 s instead of 107 to 115 s and wrote the
same segments with the same memory; the other nine such runs under the hold, and every other
run above, did not. By the GPU's memory, sampled every half second, the time went between
SE-DiCoW's model being loaded and its decoding: 141 to 156 s there, for 6.5 to 11.5 s in ten
runs of the usual length. In the three runs watched every second, all of the usual length, a
data-loading process of SE-DiCoW's own (PyTorch's) was busy there for 5 to 7 s; what it did in
a slow run was not seen. Why was not found: SE-DiCoW's part is the processor's for most of its
time (the GPU was under half busy in 76 to 81 of its 109 to 113 s in three runs of the usual
length), the machine is other people's too, what else ran on it then was not recorded, and a
run with the test suite beside it was not slowed. The same was seen without a hold ([the
hybrid, as the app runs it](speech-recognition.md#the-hybrid-as-the-app-runs-it): 269 s for 87 s), and all three
here were under it: that the hold has nothing to do with it is not shown. The two transcripts
that differ in their words' times were not scored against the reference.

**Marks.** Agent-run, 14 December 2026. No reference: counts, times and readings of memory. Not
agent-checked, not person-checked: the second agent read the code, not these figures. The check
tool is in this repository; the scripts and outputs of the app's and the server's runs are kept
outside it.

</details>
