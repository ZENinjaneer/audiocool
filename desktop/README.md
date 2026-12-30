# AudioCool Desktop

A companion for the AudioCool Android app that runs on your PC. Over the same Wi-Fi, the phone
sends its recording sessions (audio plus timestamped notes) to the desktop; the desktop
transcribes them with much larger speech models on the GPU and sends the better transcripts
back. In the browser you can browse, play, search and export everything. Recordings made
elsewhere come in too: any audio or video file can be imported as a session. And it records by
itself: the page the web UI opens on records from the browser's microphone straight into the
library, so the desktop can be used without the phone, on this computer or
[hosted on a server](#hosting-it-on-a-server).

![Session page](docs/screenshots/session-light.png)

- **Record** (the page the web UI opens on): from the browser's microphone into the library as
  it is spoken, with all the microphone's channels, live text, notes linked to the moment they
  were begun, and marks. When the recording stops it is an ordinary session, transcribed again
  with the default model. Or **a meeting on screen** ([Recording a meeting](#recording-a-meeting)):
  a Google Meet or Teams call in a browser tab, or the whole screen, with the meeting's sound on
  one channel and your microphone on the other, and its picture, from which who was speaking is
  read. Your own voice is told apart by your microphone and named for you.
- **Library** in the phone's backup layout (one folder per session), so a phone backup folder can
  be imported or used directly as the library.
- **Import of any audio or video file** (m4a, mp3, wav, flac, ogg, mp4, mkv, webm…) as a session,
  by drag and drop, by path or through the API. Stereo stays stereo, and AAC is stored without
  being encoded again.
- **Transcription** with Qwen3-ASR 1.7B and forced word alignment,
  NVIDIA Parakeet TDT 0.6B v3 (fast) or Parakeet on the CPU; sentence-level lines with accurate
  start and end times.
- **Meetings speaker by speaker** (optional; see [Speaker by speaker](#speaker-by-speaker-optional)):
  the hybrid has Cohere Transcribe 2.0 write a meeting's words, BUT's SE-DiCoW write them where
  people talk at once and NVIDIA's Nemotron 3 Diarization say who spoke each one; BUT's
  Pandemonium, with the same diarizer, transcribes each speaker separately. Either way words said
  while someone else is talking are kept and every line says who spoke. Each has limitations of
  its own, which are shown wherever it is used, and runs in Python environments of its own.
- **Who is who** (see [Who is who](#who-is-who)): the voices of a recording get names from you,
  from the names a recorded meeting shows on its screen, from your microphone in a meeting you
  record on the Record page, and from voices you asked to have remembered. An imported video of a video call is read without asking and ends up with named
  speakers, also on a transcript by a model that doesn't tell voices apart. A name a machine gave
  is marked as such, with what it rests on, and is yours to change.
- **Talking at once** ([Talking at once](#talking-at-once)): where somebody started while
  somebody else was in the middle of speaking, counted for each person (and what came of it,
  and whether they were louder than their usual), and marked in the transcript with what both
  said, for the reader to judge. Where people sign in, this and who spoke how much are for the
  server's admins alone ([Each person's space](#each-persons-space)).
- **Summaries for the phone** (optional; Settings › Summaries): Google's Gemma 4
  26B, run by llama.cpp on the GPU, writes the phone's chapter and session summaries and answers
  its questions whenever the phone can reach this computer. The 14.6 GB download (llama.cpp's
  CUDA 12.8 build and Google's 4-bit QAT model, pinned versions, checked by SHA-256) goes into
  `desktop/.cache/summaries`. The model loads on the first request (about 15 s) and unloads after
  five minutes without one, so the GPU is free for transcribing. Its prebuilt llama.cpp needs
  glibc 2.38 (Ubuntu 24.04); on an older system, build llama.cpp at the same tag with CUDA and
  put its `llama-server` and libraries in `desktop/.cache/summaries/llama-b11364/`.
- **A recap of each session** ([The recap](#the-recap)), written by the same model on this
  computer: a title, a summary, the topics with their times, the decisions, the action items
  with who is to do them and by when, and the open questions. Every action item is held to
  the transcript: its quote must be there, and its owner must have said it or be named in it.
- **Slides** ([Slides](#slides)): the slides shared in a recorded meeting are taken out of its
  picture, a picture of each, shown on the session page in step with the audio, and the words on
  them are read and searched.
- **Web UI** (this computer only, unless it is switched on for others): recording, library,
  search with highlighted hits, a player with note markers, a transcript that follows playback,
  inline editing, import, export (Markdown, SRT, TXT), pairing with a QR code, and the job queue.
- **Phone API** on port 8765, protected by the pairing code. Any recorder can also send a
  recording through it as it is made (the [streams](#streams-a-recording-sent-as-it-is-made) routes).

## Run it

```sh
cd desktop
./run.sh
```

The first run creates `desktop/.venv`, installs PyTorch with CUDA 12.8 (needed for the RTX 50xx /
Blackwell GPUs; the CPU build is installed if there's no NVIDIA GPU) and the other dependencies,
and starts downloading the default model (about 6 GB, into `desktop/.cache/huggingface`). It uses
[uv](https://docs.astral.sh/uv/) when it's installed (faster), pip otherwise. Then it prints:

```
────────────────────────────────────────────────────────────────
  AudioCool Desktop 1.1.0
────────────────────────────────────────────────────────────────
  Web UI (this computer):   http://localhost:8765/
  Phone URL (same Wi-Fi):   http://192.168.23.160:8765
  Pairing code:             FC5BKVJB
  Library:                  /home/you/AudioCool Library
  GPU:                      NVIDIA GeForce RTX 5090 Laptop GPU (CUDA)
  Default model:            Qwen3-ASR 1.7B
  Live text (recording):    Qwen3-ASR 1.7B (GPU)
  Summaries for the phone:  Gemma 4 26B (ready)
────────────────────────────────────────────────────────────────
```

Open the web UI: it opens on **Record**. To use the phone, go to **Pair** and scan the QR code
with it (or type the address and the code). Ctrl+C stops the server; the job queue picks up where
it left off on the next start, and so does a recording that was streaming in (below).

Options (`./run.sh --help`): `--port`, `--host`, `--library DIR` (for this run only),
`--home DIR` (settings folder), `--no-prefetch`, and for [hosting it on a server](#hosting-it-on-a-server)
`--remote-ui`, `--allow-host NAME`, `--https-cert FILE` with `--https-key FILE`,
`--https-self-signed` and `--no-pairing` ([Without phones](#without-phones)). Also `./run.sh test`
and `./run.sh benchmark`.

| Setting | Where |
|---|---|
| Pairing code, library folder, computer name, default model, the model for live text | `~/.config/audiocool-desktop/config.json` (change them on the Settings/Pair pages); `$AUDIOCOOL_HOME` moves this folder |
| Job queue | `~/.config/audiocool-desktop/jobs.db` (SQLite) |
| The voice library (remembered voices) | `~/.config/audiocool-desktop/people.json`, and the speech each voiceprint was made of in `people-clips/` beside it, readable by you only; never in the library of sessions (see [Who is who](#who-is-who)) |
| Whether a video's picture is kept, and whether voices are remembered and matched | Settings › Voices (`"keepScreen"` and `"voiceLibrary"` in `config.json`; both on unless set to `false`) |
| Library | `~/AudioCool Library` by default; `--library` / `$AUDIOCOOL_LIBRARY` override it for one run |
| Models | `desktop/.cache/huggingface`, or your own `$HF_HOME` |
| The optional Pandemonium model | `"pandemoniumPython"` in `config.json`, or `$AUDIOCOOL_PANDEMONIUM_PYTHON` for one run (see [Speaker by speaker](#speaker-by-speaker-optional)) |
| The optional hybrid model | `"nemotronPython"`, `"seDicowPython"` and `"coherePython"` in `config.json`, or `$AUDIOCOOL_NEMOTRON_PYTHON`, `$AUDIOCOOL_SE_DICOW_PYTHON` and `$AUDIOCOOL_COHERE_PYTHON` for one run (see [The hybrid](#the-hybrid)) |
| Never loading a model on a GPU without room for it, for a server whose GPUs other programs use too | `$AUDIOCOOL_GPU_WAIT_FOR_ROOM=1` (see "Waiting for room instead" under [Hosting it on a server](#hosting-it-on-a-server)) |
| Keeping one GPU's memory for the server, so that other programs find it full | `$AUDIOCOOL_GPU_HOLD=1`, or one GPU by its UUID (see "Holding a GPU" under [Hosting it on a server](#hosting-it-on-a-server)) |
| A deployment's default model, e.g. `hybrid` | `$AUDIOCOOL_DEFAULT_MODEL`, the model's name: used where Settings choose none, and on a server people sign in to for each person until they choose another (the chart's `models.default` sets it) |
| Pairing with a phone off, for a server nobody's phone uses | `--no-pairing`, or `$AUDIOCOOL_PAIRING=off` (see [Without phones](#without-phones); the chart's `app.pairing: false` sets it) |

If port 8765 is taken, `run.sh` says so and exits (the phone expects 8765; `--port` picks
another for testing).

## Let the phone in: Windows firewall (WSL2, mirrored networking)

With `networkingMode=mirrored`, WSL shares the Windows network interfaces, so the server (bound to
0.0.0.0 in WSL) is reachable at the Windows host's LAN address. Two firewalls sit in the way:
Windows Defender Firewall and the Hyper-V firewall that filters traffic into WSL. Open
**PowerShell as Administrator** and run:

```powershell
# Windows Defender Firewall
New-NetFirewallRule -DisplayName "AudioCool Desktop" -Direction Inbound -Protocol TCP -LocalPort 8765 -Action Allow

# Hyper-V firewall for WSL ({40E0AC32-...} is WSL's VM creator id)
New-NetFirewallHyperVRule -Name "AudioCool-Desktop" -DisplayName "AudioCool Desktop (WSL)" -Direction Inbound `
  -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol TCP -LocalPorts 8765
```

Add `-Profile Private` to the first rule to allow it on private networks only (then Windows must
treat your Wi-Fi as a private network). Alternatively, allow all inbound connections to WSL with
`Set-NetFirewallHyperVVMSetting -Name '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -DefaultInboundAction Allow`.

To check: open `http://<PC address>:8765/api/v1/ping` in the phone's browser. A JSON
`{"error":"missing or wrong pairing code"}` means the phone can reach the server.

To undo:

```powershell
Remove-NetFirewallRule -DisplayName "AudioCool Desktop"
Remove-NetFirewallHyperVRule -Name "AudioCool-Desktop"
```

The phone must be on the same network as the PC (not a guest network that isolates clients).
The web UI only opens on the PC itself; other devices get only the token-protected API (unless
the web UI is switched on for them, next).

## Hosting it on a server

AudioCool Desktop can run on one machine, a server with a GPU say, and be used from the browser
of another: open it, press the red button, talk. Nothing about that is on by default. Two things
stand between a browser on another machine and the Record page, and there are two ways past them.

**1. The web UI answers only the computer it runs on.** `--remote-ui` (or
`AUDIOCOOL_REMOTE_UI=1`) serves it to other machines as well.

> **The web UI has no login.** With `--remote-ui`, anyone who can reach the port can read, play,
> change and delete every recording and transcript in the library, record into it, see the
> pairing code and change the settings. Use it only on a network where every machine and person
> that can reach the port may do all of that. The server says so when it starts. If that isn't
> your network, use the SSH tunnel below instead.

The page must still be opened by one of the server's own addresses or names (its host name, its
full name, `localhost`); a request that names anything else in its `Host` header is refused, so
that a page on some other website can't read the library through a visitor's browser by having
its own name point at the server. If you open the server by another name (an alias in your DNS),
say so: `--allow-host recorder.example`, as often as needed.

**2. Browsers give a page the microphone only over HTTPS or on `localhost`.** Over plain HTTP at
the server's address the library works, but the Record page can't record, and says so. For HTTPS:

- `--https-cert FILE --https-key FILE` serve with a certificate you have (PEM). One from an
  authority your devices already trust, for the name you open the server by, is the best there is:
  no warning anywhere, and the phone can pair over HTTPS too.
- `--https-self-signed` makes one with the `openssl` command (which has to be installed) and
  keeps it in the settings folder (`~/.config/audiocool-desktop/tls`): for the machine's host
  name, its full name, `localhost`, its LAN addresses and any `--allow-host` names, good for a
  little over a year, and made again when it has run out or the addresses have changed. The
  browser warns that it doesn't know who signed it, once; tell it to go on. **The phone app
  doesn't accept such a certificate**, so the phone can't pair with a server run this way.

With either, everything is HTTPS: the web UI, the phone API and the address in the pairing QR code.

```sh
./run.sh --remote-ui --https-self-signed      # then open https://<server address>:8765/
```

**Or: an SSH tunnel, which needs neither switch.** On the machine with the browser:

```sh
ssh -L 8765:localhost:8765 you@server         # then open http://localhost:8765/
```

The browser then talks to its own `localhost`, which browsers treat as secure, so the microphone
works; the server sees a request from itself, so the web UI is served without `--remote-ui`; and
nothing crosses the network unencrypted. Start the server with `--host 127.0.0.1` if nothing else
(the phone) needs to reach it. One caution for a server other people can log into: the web UI
trusts every program on the machine it runs on, which there means every account.

| Opened as | Switches on the server | Library | Recording | Who can use the web UI |
|---|---|---|---|---|
| `http://localhost:8765/` on the server itself | none | yes | yes | that machine |
| `http://localhost:8765/` through `ssh -L` | none | yes | yes | that machine, and whoever has an SSH login |
| `http://<server>:8765/` | `--remote-ui` | yes | no: the browser refuses the microphone | anyone who can reach the port |
| `https://<server>:8765/` | `--remote-ui` and an HTTPS option | yes | yes | anyone who can reach the port |

While a recording runs, the browser sends the microphone's audio to the server about four times
a second and nothing is kept in the browser but the last second or two, so closing the tab or
losing the network loses almost nothing: what arrived is in the library already. If the server
can't be reached, the page keeps recording, holds the audio and sends it when the server answers
again, even when the server was restarted in between.

**A server whose GPUs are shared.** Each time a model is loaded, it goes on the GPU with the most
free memory that has room for it, as nvidia-smi says at that moment, not on one picked when the
server started: a speech model in the server itself, Pandemonium and the summary model as
programs of their own that see that GPU and no other. So on a server whose GPUs other people's
jobs use too, don't tie the server to one GPU as it starts. Let it see them all, or set
`CUDA_VISIBLE_DEVICES` to the ones it may use, by nvidia-smi's numbers or UUIDs
(`CUDA_VISIBLE_DEVICES=4,5,6,7 ./run.sh`); given one GPU there, it has no choice. The server
has CUDA number the GPUs as nvidia-smi does (`CUDA_DEVICE_ORDER=PCI_BUS_ID`), whatever that was
set to. The room a model needs is about what it takes at its peak: 12 GB for Qwen3-ASR and 7 GB
for Parakeet (their figures under [Measured speed and accuracy](#measured-speed-and-accuracy),
and what CUDA takes for itself), 12 GB for Pandemonium (what an hour of meeting takes) and
14.8 GB for the summary model.

A speech model left loaded after a job stays on its GPU for the next job, or the next
recording's live text, as long as that GPU has room for it still (counting what it holds
there); once other programs have taken the room, it is loaded again before it is used, on
another GPU that has room, if one has. Where no GPU has room, the server waits up to 20 seconds
for one to have it (memory a program has just let go of can take a moment to come free), then
loads the model on the GPU with the most free memory anyway. Should it run out of memory there,
a speech model halves its batches and, if it must, goes to the CPU ([GPU and fallback](#models)),
Pandemonium fails and says so, and the summary model doesn't start and says how much it needs
([The recap](#the-recap)). CUDA keeps a few hundred MB for the server on each GPU a speech model
has been loaded on, until the server stops. Jobs still run one at a time, however many GPUs
there are.

**Waiting for room instead.** A model loaded on a GPU without room for it can push another
program's work there out of memory: two of these models together don't fit a 24 GB GPU at their
peaks. On a server whose GPUs other programs use too, set `AUDIOCOOL_GPU_WAIT_FOR_ROOM=1` (or
`yes`, `true`, `on`; the chart's `gpu.waitForRoom`), and no model is ever loaded on a GPU that
hasn't room for it, nor is a speech model left loaded by an earlier job taken up again, by a job
or a recording, where its GPU no longer has room for it: it is let go of, and loaded again once
a GPU has room. What wants a model waits instead, and has the first GPU to have room:

- A job (a transcription, Pandemonium's speaker turns, a recap's summary model) waits for as long
  as it takes without holding up anything else: it looks once, and where no GPU has room it is
  put off for ten seconds, queued again, and looks again then. So it has the job worker for a
  look only, however many jobs wait, and the jobs after it go on, as does a recording's live
  text. Of the jobs that wait for the same model, one looks at a time, and the others go by its
  look; when a recording ends, letting go of its live text's model, they look again at once. A
  job's step on the Jobs page, the session's page and the recap's tab says what it waits for
  while it is queued: "Waiting for room on a GPU: 9.1 of the 12.0 GB it needs are free" (the most
  that one GPU has free; no GPU or anybody's work is named). Cancelling the job ends the wait.
  Before a speech job looks, the summary model is stopped unless it is writing a reply: a reply
  for the phone may have kept it, or started it, since the job began. The hybrid engine's models
  after its first wait where they are instead ("On a GPU it shares", under [The hybrid](#the-hybrid)).
- With the setting, a model whose budget no GPU here can hold doesn't run on the GPUs at all: a
  job for it fails at once and says so. Some of a GPU's memory is never free (what the driver
  keeps, and the server's own CUDA context: about half a gigabyte is allowed for them), so a GPU
  holds a model only where its memory in all, less that, is at least the model's budget. A
  Qwen3-ASR job on a 12 GB card fails ("Qwen3-ASR 1.7B needs 12.0 GB of a GPU's memory free,
  more than any GPU here can have (the largest has 12.0 GB in all, about 0.5 GB of it never
  free)"), where without the setting the model is loaded after the 20 seconds and may run, with
  less to spare; so does a recap on a T4, whose 15 GB, less that half gigabyte, are short of the
  summary model's 14.8 GB.
- A recording never waits: its sound is taken and kept as it arrives, whatever the live text does.
  Where no GPU has room for the live text's model, the live text waits, for as long as the
  recordings it is being loaded for go on, and the Record page says *Live text waits for room on a
  GPU*, *the recording goes on* (the stream's state has the line as `live.waiting`). As soon as a
  GPU has room the page says *Live text is starting…* while the model loads there, and then the
  live text begins. If no GPU has room by the time the recording ends, the recording has no live
  text, and its transcription is queued as usual and waits for room in its turn. A recording that
  begins as another ends has the live text loaded again, for itself.
- A reply for the phone, which can't be cancelled, looks for 20 seconds, as without the setting,
  and is then refused (503, "try again shortly"); the phone then uses its own summary model, where
  it has it, until it looks for the desktop's again. Nothing that waits holds up anything else
  meanwhile: a recap's wait doesn't keep the reply from looking for itself, nor the summary
  model from being deleted.
- A job beside somebody else's recording, on a server people sign in to, never waited for room
  and still doesn't: it has another GPU with room, else the processor, or is put off and tried
  again shortly.
- Where nvidia-smi can't say (it isn't there, or lists no GPU), nothing waits, as without the
  setting. Once something has begun to wait, a reading that fails is taken as no room yet, and it
  waits on: it isn't loaded without a look at where the room is.

When a GPU has room again after a wait, what waited looks once more, after a random half second to
three seconds, before it loads: two servers that wait on the same GPU (two copies of the app, say)
would otherwise both see the room at the same look and both take it. This narrows that race but
can't close it between separate programs, which share nothing that would keep the room for one of
them: where several wait on one GPU, one may still find, as it loads, that another has taken it.
Nor can a look see what a model is still to take: a speech model's memory peaks only as it
transcribes, well after it has been loaded, and another program that looks in between sees as free
the room it will need.

The server's log says when a model begins to wait (how much it needs, and the most one GPU has
free) and when it stops waiting, not at each look or try. Without the setting nothing waits for
longer than the 20 seconds above.

**Holding a GPU.** Between two jobs a server that shares its GPUs holds nothing of them: a speech
model is let go of once it has been idle, the hybrid's parts and Pandemonium are programs that end
with each recording, and what a job used is given back to the driver as it ends. Another program may
take the GPU meanwhile, and the next job finds no room. Set `AUDIOCOOL_GPU_HOLD=1` (or `yes`,
`true`, `on`; the chart's `gpu.hold`), and the server keeps one GPU's memory for itself: as it
starts, it takes all that is free of the GPU with the most free memory, of those it may use, but
half a gigabyte, and every two seconds it takes what has come free since, as another program ends or
one of its own models is let go of. To hold another GPU, name it by its UUID or the start of one
(`AUDIOCOOL_GPU_HOLD=GPU-1a2b`, as `nvidia-smi -L` lists them and `CUDA_VISIBLE_DEVICES` takes
them); a number is yes or no (`0` holds nothing) and never a GPU's. What it holds counts as room for
its own models wherever the server looks for room, and that GPU comes first for them while it has
room, whatever another GPU has free; each is given its room from the hold as it starts: a model
loaded in the server (Qwen3-ASR, Parakeet, the hybrid's aligner) from memory that stays the server's
while it loads and runs, which no other program can take; a program of the server's own (the
hybrid's parts, Pandemonium, the summary model's server) as free memory, what it needs and half a
gigabyte more, just before it starts. Once the model is let go of, or the program has ended, however
it ended, the hold takes the memory back: a model's a moment after PyTorch has given it to the
driver, where any program could take it in that moment (up to 0.3 s for 12 GB on an RTX A5000), and
a program's as it ends. What it costs other programs is that GPU: they find it full for as long as
the server runs, whether or not it has anything to do, and one that wants memory there fails or
waits. So it is for a GPU that is the server's to take. Its limits:

- It holds one GPU. A model that doesn't fit there goes on another GPU with room, as without the
  setting, and that GPU is shared as before.
- While a model loaded in the server has room from the hold, or a program of the server's own
  runs, the hold takes nothing more of that GPU, so that it can't take back what it gave: memory
  another program lets go of meanwhile is taken once the model is let go of or the program has
  ended. A loaded speech model, the live text's among them, keeps it so for as long as it stays
  loaded.
- A program's share is free memory from the moment it is given until the program has taken it,
  and what the program doesn't use of it stays free while it runs: any program may take it. One
  that runs out of memory with its share (a longer meeting than its figure is for, or more
  people in it) is run once more with all the hold has, so the hold never costs a job the memory
  the GPU has. Against another program that takes memory as it comes free (a second hold on
  the same GPU did, once) that doesn't help: it took the share and then the rest, and the job
  failed for want of memory. Two programs of the server's own at once (Pandemonium for a job,
  the summary model for a phone's reply) each have their share: the second is given its own on
  top of what the first hasn't taken yet.
- PyTorch gives the cache of every GPU back to the driver at once. Where it has to while a model
  loaded in the server has room on the held GPU (a program is given its share beside it; a model
  of the server's on another GPU has been let go of), what was spare of that model's room is free
  memory for a moment, until the hold has put it back; a program that needs more than the hold
  has left is given that too.
- A model loaded in the server has its figure's worth of the GPU (12 GB for Qwen3-ASR and the
  hybrid's aligner, 7 GB for Parakeet) and the half gigabyte left free, and no more while the hold
  has the rest: where a batch wants more, it is halved, as whenever the GPU runs out of memory.
  Before that PyTorch makes do by itself where it can: on a meeting of 49.5 minutes Qwen3-ASR
  ran out of memory 75 times inside PyTorch with its 12 GB, no batch was halved, and the times of
  some words in 11 of the 777 lines the hybrid then wrote in the same server were other than
  without the hold, by 0.56 s at most; no word and no speaker was another
  ([docs/EVALUATION.md](../docs/evaluation/gpu.md#a-gpu-held-for-the-server)).
- A model in the server that asks for one block of memory larger than any the hold gave it (the
  largest are 4 GB) has PyTorch give what it has cached back to the driver to find room for it; the
  rest of that model's room is then free memory too, until the model is let go of. Qwen3-ASR and
  the hybrid's aligner asked for blocks of at most 2.2 GB on a meeting of 49.5 minutes.
- PyTorch keeps a few megabytes of a GPU for good for each thread that runs a model there at the
  same time (its workspace for cuBLAS, 8 MiB). Taken from a 4 GB block a model was given, they would
  keep that block from the driver, and so from a program of the server's: so the server has PyTorch
  make eight of them before it holds anything (180 MiB of an RTX A5000 in all), and the threads that
  run models later use those; the server waits for that as it starts, a few seconds, and for a
  minute and a half at the most. It has three such threads. Were there more than eight at once, each
  further one would cost a program up to 4 GB of what the hold counts; a model in the server would
  still have it.
- The memory is let go of when the server stops, and by the driver if the server is killed.
- Where PyTorch has no CUDA, nvidia-smi can't say which GPUs there are, or the setting names none
  of the GPUs the server may use, the log says so once and nothing is held: the server starts all
  the same.

It doesn't depend on `AUDIOCOOL_GPU_WAIT_FOR_ROOM`, and the two go together: what the hold has
counts as room for whatever waits, so a model waits only where neither the held GPU, with what it
holds, nor any other has room for it. The log says which GPU is held as the server starts, and what
it holds each time that changes by a gigabyte or more; the web UI's `/ui/api/info` says so too
(`gpuHold`: the GPU's number and UUID, what it leaves free, and, for an admin only where people
sign in, what is held in MiB and how many models and programs have room from it just now; null
where nothing is held). The phone's API doesn't.

### Without phones

Where nobody pairs a phone (a server at work, say), `--no-pairing`, or `AUDIOCOOL_PAIRING=off`
(also `0`, `no` or `false`; `on`, `1`, `yes`, `true` or nothing leave pairing on, and anything
else stops the server), turns pairing with a phone off. The chart's `app.pairing: false` sets it
(and then has the proxy let none of `/api/` through without a sign-in). It is on unless asked, on
the single-user app as on a server people sign in to.

- Nobody is offered it. The web UI has no Pair page (its address shows the page an unknown one
  does) and no Pair in the top bar, gives no pairing code, and says nothing of a phone on its
  pages: Settings has a section for agents alone (`#/settings/agents`), and an admin's People
  has no New pairing code and speaks of agent tokens alone. `/ui/api/info` says
  `"pairing": false`, which is how the page knows.
- The server refuses every route of the [phone's API](#api-phone) outright, before it looks at
  any token: `403 {"error": "pairing with a phone is off on this server"}`, for the code of a
  phone paired before, a provider's token or none alike, and does nothing. The app shows it as
  an error of the desktop's with those words. No route gives a pairing code or makes one: the
  Pair page's (`/ui/api/pair`, `/ui/api/pair/reset`) and an admin's
  (`/ui/api/admin/accounts/{key}/pairing`) answer the same 403. A person's code is kept as it
  was, and works again if pairing is turned on again.
- The Record page, imports, the web UI's API and agents ([Agents (MCP)](#agents-mcp)) are as
  before. Where people sign in, what lapses ([Each person's space](#each-persons-space)) is then
  their agent token alone.
- The banner says `Pairing: off` and prints no pairing code or phone address.

### In a container

`desktop/Dockerfile` builds the server as an image, in two flavours chosen at build time:

```sh
docker build -f desktop/Dockerfile --build-arg FLAVOUR=cpu  -t audiocool-desktop:1.1.0-cpu  desktop   # 1.9 GB
docker build -f desktop/Dockerfile --build-arg FLAVOUR=cuda -t audiocool-desktop:1.1.0-cuda desktop   # PyTorch for CUDA 12.8
```

Every package is pinned with its SHA-256 in `docker/requirements-cpu.lock` and
`docker/requirements-cuda.lock` (`docker/lock.sh` writes them from `requirements.txt` and
`run.sh`'s PyTorch version). The image holds no model, runs as user 10001, and writes only to
its mounts, so it runs with a read-only root file system:

| Mount | What | Set by |
|---|---|---|
| `/library` | the library of sessions | `$AUDIOCOOL_LIBRARY` |
| `/settings` | `config.json`, the job queue, the voice library | `$AUDIOCOOL_HOME` |
| `/models` | the models, filled beforehand; read-only is enough | `$HF_HOME` is `/models/huggingface` |
| `/tmp` | imports in progress, audio being worked on | |

It starts the server with `--no-prefetch` and `HF_HUB_OFFLINE=1`: it downloads nothing. The
models go on `/models` before it starts, with `python -m audiocool_desktop.model_volume` in the
same image (the parts the server pins itself, and speech models named as `REPO@COMMIT`, every
file checked; `bundle` and `unpack` carry them to a machine without the internet). Filling
downloads, so it runs with `HF_HUB_OFFLINE=0`:

```sh
docker run --rm -e HF_HUB_OFFLINE=0 -v audiocool-models:/models audiocool-desktop:1.1.0-cpu \
  python -m audiocool_desktop.model_volume fetch --into /models text-reader voiceprint \
  --speech nvidia/parakeet-tdt-0.6b-v3@541d1f99c6b0c3cd0b11a95167540bb8edefd82b
docker run --read-only --tmpfs /tmp -p 127.0.0.1:8765:8765 -e AUDIOCOOL_REMOTE_UI=1 \
  -v audiocool-models:/models:ro -v audiocool-library:/library -v audiocool-settings:/settings \
  audiocool-desktop:1.1.0-cpu
```

To the server in the container, the browser's requests come from outside it, so the web UI
opens only with `AUDIOCOOL_REMOTE_UI=1` (`--remote-ui`); the port published on 127.0.0.1 keeps
it to this computer.

Not in the image: llama.cpp, which the models volume carries with the summary model (the `cuda`
flavour, with a GPU; in a read-only container its folder,
`/opt/audiocool/desktop/.cache/summaries`, has to be a mount), and the optional Pandemonium
engine, whose environment of its own (another PyTorch and NeMo, 6.9 GB) the volume's
`pandemonium` part carries with its two models: `model_volume` makes it with the image's own
Python, from `docker/requirements-pandemonium.lock`, the one file of it in the image. What the
`cuda` image does have for it is a C compiler (Debian's gcc and the C library's headers, 212 MB):
Triton, under that PyTorch, builds its CUDA driver module and NeMo's own Triton kernels with one
the first time they are used, into `/tmp`, and without it Pandemonium can't run on a GPU. A volume
or a bundle with that part is filled in the image itself, and the server is told where the
environment's Python is:

```sh
docker run --rm -e HF_HUB_OFFLINE=0 -v audiocool-models:/models audiocool-desktop:1.1.0-cuda \
  python -m audiocool_desktop.model_volume fetch --into /models pandemonium
docker run ... -e AUDIOCOOL_PANDEMONIUM_PYTHON=/models/pandemonium/venv/bin/python audiocool-desktop:1.1.0-cuda
```

The optional hybrid engine's three environments (NeMo's, SE-DiCoW's and Cohere Transcribe 2.0's,
about 20 GB: each another PyTorch and Transformers than the image's) are carried the same way,
with its four models, by the volume's `hybrid` part: made with the image's Python from
`docker/requirements-pandemonium.lock` (NeMo's, without Pandemonium's code),
`docker/requirements-sedicow.lock` and `docker/requirements-cohere.lock`, and SE-DiCoW's inference
code (TS-ASR-Whisper, with BUT Speech@FIT's patch and decoding settings) put together beside its
environment, every file checked by its SHA-256. One of SE-DiCoW's packages, meeteval, is built
from source in C++ where its environment is made, so the `cuda` image has Debian's g++ as well.
The part has nothing of Parakeet's or Pandemonium's. The server is told where the three Pythons
are:

```sh
docker run --rm -e HF_HUB_OFFLINE=0 -v audiocool-models:/models audiocool-desktop:1.1.0-cuda \
  python -m audiocool_desktop.model_volume fetch --into /models hybrid
docker run ... -e AUDIOCOOL_NEMOTRON_PYTHON=/models/nemo/venv/bin/python \
  -e AUDIOCOOL_SE_DICOW_PYTHON=/models/sedicow/venv/bin/python \
  -e AUDIOCOOL_COHERE_PYTHON=/models/cohere/venv/bin/python audiocool-desktop:1.1.0-cuda
```

`deploy/helm/audiocool` runs the image in Kubernetes, for several people behind a sign-in; its
README says how.

## Signing in with a provider

For a server that several people use, AudioCool Desktop can have them sign in through Keycloak
(an OpenID Connect provider; others haven't been tried, and one that doesn't mark its access
tokens as Keycloak or RFC 9068 does isn't taken). It is off unless the settings below are there,
and the app started without them is the one described everywhere else here.

The browser's login is done by [oauth2-proxy](https://oauth2-proxy.github.io/oauth2-proxy/) in
front of the server, which passes each request on with the person's access token. The server
checks that token itself on every request, as if it had come from anybody: that it is signed by
one of the provider's published keys (RS, PS, ES or EdDSA signatures; never `none`, never a
shared secret), is from the issuer named here and for the audience named here, was issued to the
proxy's client (or another client named here), is within its times (give or take 30 seconds for
clocks), says it is an access token and not an ID or refresh token, and names a person in the
users group or the admins group. So a request that gets round the proxy gets nothing, and what
the proxy itself says about a person (`X-Forwarded-User`, `X-Forwarded-Groups`) isn't believed.
While sign-in is on, the only other way in is a person's own pairing code (for their phone) or
agent token (for their agents), each on its own routes (below, "Each person's space"). Nothing
else lets a request in: not the server's pairing code or agent token, not coming from the
server's own machine, not `--remote-ui`.

Settings, in the server's environment (the names and addresses are examples):

| Variable | | Example | What it is |
|---|---|---|---|
| `AUDIOCOOL_OIDC_ISSUER` | needed | `https://sso.example.com/realms/example` | the tokens' `iss`, exactly (Keycloak: the realm's address, no trailing slash) |
| `AUDIOCOOL_OIDC_AUDIENCE` | needed | `audiocool` | what a token's `aud` must name: the proxy's client id |
| `AUDIOCOOL_OIDC_USERS_GROUP` | needed | `/audiocool-users` | who may use it: a group's full path |
| `AUDIOCOOL_OIDC_ADMINS_GROUP` | | `/audiocool-admins` | who manages it, through the browser (they may use it too), and is told who spoke how much in a meeting ([Each person's space](#each-persons-space)): a group's full path |
| `AUDIOCOOL_OIDC_GROUPS_CLAIM` | | `groups` (the default) | the claim the groups are in |
| `AUDIOCOOL_OIDC_CLIENTS` | | `audiocool,audiocool-cli` | the clients whose tokens are taken (`azp`); unless given, the proxy's alone (the audience) |
| `AUDIOCOOL_OIDC_JWKS_URL` | | `https://keycloak.sso.svc:8443/realms/example/protocol/openid-connect/certs` | where the provider's keys are, instead of its discovery document |
| `AUDIOCOOL_OIDC_JWKS_FILE` | | `/etc/audiocool/jwks.json` | or a file of them (a JWK Set) |
| `AUDIOCOOL_OIDC_INSECURE_HTTP` | | `yes` | take the issuer and the keys over plain `http://`: for a test cluster only (below) |

Sign-in is on as soon as any of these names is in the environment, even with an empty value
(as a chart renders a value nobody set). Then a needed one that is missing or empty, a name that
isn't one of these, or a value that makes no sense stops the server before it starts: it never
runs without the login it was meant to have.

**Groups** are named by their full path, as Keycloak writes them with "Full group path" on:
`/audiocool-users`; a bare name stops the server. Somebody in one of its subgroups
(`/audiocool-users/team-a`) is in it too, as Keycloak's subgroups take their parent's roles: so
whoever may make subgroups of the admins group makes admins, which should be nobody but the
realm's own administrators. A group that only begins the same way (`/audiocool-users-old`) is
another group, and case counts. With "Full group path" off the token has bare names, which any
group of that name anywhere in the realm shares (one that somebody allowed to make subgroups of a
group they manage could make and join), so a token with bare names lets nobody in, and the log
says to turn it on. Realm and client roles don't stand in for groups.

**The provider's keys** are what every check rests on, so they are fetched over HTTPS only, and
a redirect isn't followed. They come from the issuer's discovery document
(`/.well-known/openid-configuration`, whose `issuer` must be the one named here), or from
`AUDIOCOOL_OIDC_JWKS_URL`: in a cluster, the Keycloak inside it by its service's HTTPS address,
which needs no way out to the internet; its certificate, if a private authority signed it, is
trusted with the usual `SSL_CERT_FILE` (the authority's certificate, PEM). With no network to a
provider at all, put its key set in a file (`AUDIOCOOL_OIDC_JWKS_FILE`) and replace the file
when the provider's keys change. Over plain HTTP, whoever can answer for that address between
the server and the provider (another pod, a spoofed name) could hand over keys of their own and
sign in as anybody, admins included; `AUDIOCOOL_OIDC_INSECURE_HTTP=yes` allows it anyway, for a
test cluster whose Keycloak has no certificate, and the server warns about it as it starts.

The keys are fetched again every 15 minutes, so that one the provider has dropped is dropped here
too, and at once when a token names a key that isn't known (the provider has rotated its keys),
but not more than once in 30 seconds however many such tokens arrive. If the keys can't be had,
nobody gets in (503): the keys already held are used for up to an hour while the provider
doesn't answer, and the server's log says what went wrong. `/healthz` answers whenever the
server does, and `/readyz` only when tokens can be checked; both answer without a token, and say
nothing else.

**What a change in Keycloak takes to reach the server.** The server takes a token for as long as
it is valid, so somebody taken out of the groups, or disabled, keeps their access until the
access token they have runs out: Keycloak's Access Token Lifespan (5 minutes unless changed),
and 30 seconds more for clocks. Keep that lifespan short. A key the provider has dropped (one
that has leaked, say) is still taken for up to 15 minutes, or up to an hour while the provider
can't be reached; restarting the server drops it at once.

**In Keycloak**, for the proxy's client (`audiocool` here: confidential, standard flow):

- an *Audience* mapper in the client's own (dedicated) scope, with Included Client Audience
  `audiocool` and **Add to access token** on. Without it, Keycloak's access tokens don't name
  this client in `aud`, and are refused. Put it in a scope shared with other clients and their
  tokens name `audiocool` too; they are still refused unless their client is in
  `AUDIOCOOL_OIDC_CLIENTS`;
- a client scope `groups` with a *Group Membership* mapper: Token Claim Name `groups`, Full group
  path on, **Add to access token** on; give the client that scope;
- the `basic` client scope left on the client: it puts `sub`, the person's lasting id, in the
  access token (Keycloak 25 and later);
- the access tokens signed as Keycloak does by default (RS256); not "lightweight", and not bound
  to a key (DPoP), which are refused.

**oauth2-proxy**, beside the server (the same pod, say), with the server started with
`--host 127.0.0.1` so that nothing but the proxy reaches it (a probe from outside the pod then
goes through the proxy, as below):

```
--provider=keycloak-oidc
--oidc-issuer-url=https://sso.example.com/realms/example
--client-id=audiocool
--client-secret-file=/etc/oauth2-proxy/client-secret     # the secret alone, no newline at its end
--cookie-secret-file=/etc/oauth2-proxy/cookie-secret     # 32 random bytes: dd if=/dev/urandom bs=32 count=1
--code-challenge-method=S256
--redirect-url=https://audiocool.example.com/oauth2/callback
--scope="openid profile email groups"
--email-domain=*                      # the server's groups decide who comes in; without it, nobody does
--pass-access-token=true              # the access token, in X-Forwarded-Access-Token: needed
--cookie-refresh=4m                   # shorter than Keycloak's access token lifespan (5 minutes unless changed)
--cookie-secure=true --cookie-samesite=lax
--cookie-csrf-per-request=true --cookie-csrf-expire=24h --cookie-csrf-per-request-limit=10   # a sign-in page left open, or two at once, still signs in
--skip-jwt-bearer-tokens=true         # scripts with a token of their own (below)
--api-route=^/ui/api/ --api-route=^/mcp$ --api-route=^/api/
--skip-auth-route=^/(healthz|readyz)$
--skip-auth-route=^/api/ --skip-auth-route=^/mcp$   # the phone and agents: the server checks their codes
--http-address=0.0.0.0:4180           # its default, 127.0.0.1:4180, can't be reached from outside the pod
--upstream=http://127.0.0.1:8765/
```

The secrets are files (or the matching `OAUTH2_PROXY_CLIENT_SECRET` and
`OAUTH2_PROXY_COOKIE_SECRET` variables from a secret), not values on the command line, where
anybody who can see the process list or the pod's spec could read them. Without
`--cookie-refresh`, oauth2-proxy never renews the access token it passes on, and once that has
run out every request is refused until the person signs in again; oauth2-proxy's own advice is
the token's lifespan less a minute. Leave `--pass-authorization-header` off: it passes the ID
token, which is for the proxy and not for the server, and a request that carries it as well as
the access token is refused. Don't give the proxy `--allowed-group`: the server turns away
whoever is in neither group on every request, and it has to see the browser sign-in of
somebody who has left the users group to stop their phone's code and agents' token at once
(below); turned away at the proxy, that sign-in never reaches it. Somebody it turns away still
holds a session at the proxy and at the provider, so a browser's request for a page (one it
navigates to: `Sec-Fetch-Mode: navigate`, or, where a browser sends no such header, an `Accept`
that prefers `text/html`) is answered with a small page of its own: it says that their account
isn't allowed to use this AudioCool, and has a Sign out button to the address the page's own
Sign out goes to (`AUDIOCOOL_SIGNOUT_URL`, below), so that the next person on that browser can
sign in. It has no script and nothing of the app's, its `Content-Security-Policy` lets nothing
else load, and no cache keeps it. Every other refusal is as it was: JSON on `/ui/api/...`,
`/api/...` and `/mcp`, a line of text for the rest, the static files among them. Leave
`--reverse-proxy` off, behind an ingress or a gateway too: with every address the proxy sends
people to set (`--redirect-url`), nothing needs it. With it on and no `--trusted-proxy-ip`,
oauth2-proxy believes anybody's `X-Forwarded-Uri`, and matches `--skip-auth-route` against it,
so that `X-Forwarded-Uri: /api/x` takes any path past its sign-in (the server still asks for a
token); and an ingress controller named in `--trusted-proxy-ip` passes on a client's own header
unless it sets that header itself (ingress-nginx passes it on). The phone and agents have no
login with the provider, so the proxy lets `/api/...` and `/mcp` through without one
(`--skip-auth-route`), and the server checks the code they bring. Keep oauth2-proxy's
`--skip-auth-strip-headers` on (it is unless changed), so that on those routes it drops an
`X-Forwarded-Access-Token` a caller sent itself. Every other route still needs the proxy's login.
The flags are oauth2-proxy's (its
[options](https://oauth2-proxy.github.io/oauth2-proxy/configuration/overview)); every one can be
given as an `OAUTH2_PROXY_...` variable instead.

**Scripts and agents** call the API with a token from the provider of their own, as
`Authorization: Bearer ...`, through the proxy (with `--skip-jwt-bearer-tokens`) or straight to
the server. The same token works on the web UI's API (`/ui/api/...`, with the `X-AudioCool: 1`
header on changes), the phone's (`/api/v1/...`) and the agents' (`/mcp`). On these last two the
token must be in `Authorization`: one the proxy added for a browser's cookie isn't taken there,
so a page on another site can't use a signed-in browser to reach them. A token for this is had
from the provider like any other. With Keycloak, a public client `audiocool-cli` with the device
authorization grant on, the same Audience mapper and the `groups` scope, named in
`AUDIOCOOL_OIDC_CLIENTS` (`audiocool,audiocool-cli`), and then:

```sh
SSO=https://sso.example.com/realms/example/protocol/openid-connect
curl -s $SSO/auth/device -d client_id=audiocool-cli -d "scope=openid groups"   # open verification_uri_complete, sign in
TOKEN=$(curl -s $SSO/token -d client_id=audiocool-cli -d device_code=<device_code> \
          -d grant_type=urn:ietf:params:oauth:grant-type:device_code | jq -r .access_token)
curl -H "Authorization: Bearer $TOKEN" https://audiocool.example.com/api/v1/sessions
```

Ask for the `groups` scope as above unless it is one of the client's default scopes: without it
the token has no groups, and is let in nowhere. The token lasts as long as Keycloak's access
tokens do (5 minutes unless changed); the same answer has a refresh token for the next one.

Admins are admins through the browser only: a token issued to any client but the proxy's own
has a user's rights at most, whoever it names. So a member of the admins group is let in by a
script's token only if they are in the users group too, and then as a user.

A public client with the device grant has a risk of its own (RFC 8628, section 5.4): anybody can
start a sign-in as `audiocool-cli` and send a colleague the link it gives; whoever opens it and
signs in hands the sender their tokens, refresh token included, and with them everything they
may do here as a user. Have Keycloak show a consent screen for that client
(its "Consent required"), so that it says what is being signed in to, keep the lifespan of its
device codes short, and tell people never to sign in from a link somebody sent them. If scripts
aren't needed, leave the client out, and `AUDIOCOOL_OIDC_CLIENTS` unset.

### Each person's space

When sign-in is on, everybody who signs in has a space of their own, made the first time they
sign in. It holds their meetings, their voice library (voice prints, the speech they were made of, and pictures), their phone's
pairing code, their agent token and their own settings. Nobody else sees any of it, with two
exceptions ([Sharing a meeting](#sharing-a-meeting)): a meeting its owner has shared with them,
and any meeting an admin opens in the web UI, which its owner is then shown. Otherwise somebody
else's meeting is answered as a meeting that doesn't exist, on every route: the web UI, the
phone's API, the agents', streams, jobs, files and pictures. Voices in a person's meetings are
matched against their own voice library only.

A space is a pair of folders, named by a key made from the provider's issuer and the person's
lasting id (`sub`), so that the same id at another provider is somebody else:

```
<settings folder>/spaces/u<32 hex>/   space.json (whose it is, when last here), config.json,
                                      people.json, people-pictures/, people-clips/
<library>/spaces/u<32 hex>/           the person's session folders, laid out as any library is
```

Each meeting's `audiocool-desktop.json` records its owner too (`"owner": {"issuer", "subject"}`).
The space a meeting's folder is in decides whose it is. Whom it is shared with, and the admins'
openings of it, are kept beside its owner ([Sharing a meeting](#sharing-a-meeting)).
`session.json` doesn't change.

**The phone and agents.** Each person pairs their phone from their own Pair page (unless the
server pairs no phone: [Without phones](#without-phones)). The pairing
code there is theirs and has 16 letters (about 79 bits), since it is the only thing that lets
a phone in from anywhere. Their agents get a token on their own Settings page. These go in
`Authorization: Bearer`, the code on `/api/...` and the agent token on `/mcp`. The server tells
them from a provider's token (which has dots) and finds whose space they open. A new code or
token takes the old one's place at once.

A person's code and token **lapse**. They stop working once the person hasn't signed in through
the browser for 30 days (`AUDIOCOOL_TOKENS_LAPSE_DAYS`, a number of days; `0` turns this off).
They also stop at once when a browser sign-in of theirs is refused because they are no longer
in the users group (behind oauth2-proxy, only when it is given no `--allowed-group`, as above).
Their next browser sign-in makes them work again, with a token the provider issued later than
the one it refused: a token another browser of theirs was given before they left doesn't count,
nor does one of the same second (a token's time of issue is in whole seconds). A lapsed code or
token is
answered as a wrong one is, and the server's log says why. The page is told when theirs will
lapse (`signedIn.codesLapseAt` in `/ui/api/info` and `/ui/api/settings`, milliseconds since
1970, or null with the days rule off), and Settings and the Pair page say so in words. Only a sign-in through the proxy's own client counts: a script's token
neither keeps them from lapsing nor stops them, and for somebody who has never signed in
through the browser the days count from when their space was made. The time of the last browser
sign-in is kept in `space.json` (`browserAt`) and written at most every 10 minutes; a refusal
(`refusedAt`, with `refusedIssued`, when the refused token was issued) is written at once, and
taken away by the good sign-in that ends it. The owner or an admin can still take them back at any time.
An admin's list of the people (`/ui/api/admin/accounts`, on Settings › People) gives for each, besides
who they are, when they last signed in through the browser (`browserAt`), when a refused browser
sign-in stopped their code and token (`refusedAt`, while that stands; null otherwise), and when
they lapse, or lapsed, unless the person signs in through the browser again (`lapsesAt`; null
with the days rule off), and Settings says it in words.

When a token has no `groups` claim, the server's log says that either the person is in no group
at all, which Keycloak's group mapper then leaves the claim out for, or the provider doesn't put
the groups in the access token. Once a token issued to the same client has had the claim since
the server started, the mapper is there, and the log says the person is in no group.

Settings in the server's environment for running behind a proxy:

- `AUDIOCOOL_PUBLIC_URL` (`https://audiocool.example.com`) is the address the Pair page gives
  the phone. Unset, the page gives the address the browser asked for (its `Host`, and
  `X-Forwarded-Proto`).
- `AUDIOCOOL_TRUSTED_PROXIES` (`127.0.0.1, 10.0.0.0/8`) lists the addresses or networks of the
  proxies in front of the server. After 10 wrong codes in a minute from one address, that
  address's wrong guesses are slowed down. The address used is the one a request came from,
  except from a proxy named here, where `X-Forwarded-For` is read back past each named proxy.
  With oauth2-proxy beside the server, name `127.0.0.1`, and the ingress's network if one is in
  front of it. Unset, every request behind a proxy counts as the proxy's. While sign-in is on,
  nothing else reads `X-Forwarded-For` (uvicorn's own reading of it is off).
- `AUDIOCOOL_SIGNOUT_URL` is where the page's Sign out goes: a path on the server or an
  `http(s)://` address. The default, `/oauth2/sign_out`, is the proxy's sign-out. On its own
  that ends only the proxy's session, so the next person on that browser would be signed
  straight back in as the last one while the provider's session lasts. The deployment has to
  end the provider's session too. The chart (`deploy/helm/audiocool`) does it in the proxy:
  oauth2-proxy's `--backend-logout-url` calls Keycloak's logout with the person's ID token, and
  this setting is `<public address>/oauth2/sign_out?rd=%2F`. Another way is
  `/oauth2/sign_out?rd=` followed by Keycloak's logout address, URL-encoded, with Keycloak's
  host in the proxy's `--whitelist-domain`. The page is told it in `signedIn.signOutUrl`.

A bad value of any of these stops the server from starting. `AUDIOCOOL_PUBLIC_URL`'s host also
counts as the server's own name for `/mcp`'s check of a web page's `Origin`. Each person may
stream 2 recordings at once, within the server's 4. When the server is full, the answer doesn't
say who else is recording.

**Jobs and recordings.** The jobs are one queue for everybody, done one at a time. The people
take turns in it: the next job is the oldest of whoever's last job started longest ago (by the
order the jobs started in since the server started, not by the clock, which may be set back), so one
person's thirty jobs don't keep another's one waiting behind all of them, and a person's recap
and slides wait for their own other jobs, not for everybody's. Each person sees their own, and
for one that waits, how many jobs are ahead of it (`ahead` in `/ui/api/jobs`: a number, nothing
of whose). The number counts the jobs that wait for now too (somebody's who is recording, or one
put off), as they run first as soon as they may: so it doesn't move when somebody else starts or
stops recording. A job may then start before all of those it was told were ahead of it have run,
as those held for a recording stay behind it: starting early says that somebody's jobs are held,
most likely as they are recording. While a person records, their own jobs wait, as on the phone; everybody else's
go on, on a server with no GPU too. The live text is the server's loaded speech model, so a job
that runs beside somebody else's recording gets a model of its own: on a GPU other than the live
text's that has room for it, else on the processor. Where the live text is on the processor as
well (a server with no GPU, or none with room for it), the two share the processor: the job has
half of PyTorch's threads and the live text keeps all of its own, and the job's model is a second
copy in memory for as long as the job runs. Nothing looks at how much memory is free first: a
server with no GPU needs room for the live text's model and the largest model a person may
choose at once (the chart's README, "GPUs", says how much). The live text may fall behind while the job runs
(`lagMs` in a stream's answer says by how much); it is not stopped for the job, and it catches up,
with nothing of the recording left out. A transcription of somebody else's that is running when a
recording starts goes on where it is, where the live text is on the processor: the model it has
becomes its own, and the live text loads another. Where the live text is on a GPU, the job stops
where it is and starts again at once beside the recording, with a model of its own, so that the
live text doesn't wait for it: first it waits for the live text to have loaded (two minutes at
most), so that a GPU other than the live text's can be found for it, and it doesn't go back to
the queue, so it keeps its place and its start. It makes way only once: started again beside a
recording, it goes on beside every recording after. A GPU that fails meanwhile (out of memory,
say) has it start again beside the recording too, rather than fail. Slides being found and a
recap being written that are running then go on in the same way where the live text is on the
processor, and else start again beside the recording in the same way. A recap started again
needs the summary model on a GPU other than the live text's: where none has room (a server with
one GPU, say), it goes back to the queue until the recording ends, and its owner sees it go from
running to queued just as somebody else starts recording; so does a model that only runs on a
GPU. Holding such a job where it is would hold everybody else's jobs behind it on the one worker
for as long as the recording goes on. A job that goes on, starts
again, or runs beside a recording, is shown to its owner as any other running job: nothing says
that somebody is recording, though it may take longer (what it does again, up to where it had
got, isn't shown: its progress stands still meanwhile). Somebody else's reading of a screen,
matching of voices or finding of slides doesn't hold up a recording's live text, as none of them
uses the speech model. On a server with one GPU, a job that started again on the processor beside
a recording goes on there to its end, though the recording may end first and leave the GPU free:
starting again on the GPU would lose what it had done once more. One of the
recorder's own that is running finishes first, and their live text waits for it, as on the
single-user app. A model that only runs on a GPU, with no GPU that has room, waits until there is
room or the recording ends. A recap beside a recording starts the summary model on another GPU,
or waits, and so does a phone's summary request (`/api/v1/reply` answers 503, "try again
shortly", meanwhile; so, where no other GPU has room, a pairing code's requests can tell when
somebody is recording). The summary model keeps no prompt for the next one signed in
(`cache_prompt` off): a reply that came back faster because its prompt began as the one before
would say something of somebody else's. Signed in, the jobs left in the server's own library (from before sign-in was on) wait
for good and its unfinished streams aren't picked up: that library is nobody's.

**Models.** The speech models and the summary model are the server's. A person chooses among
those the server has, which are the only ones it offers ([What is offered](#models)): naming one
it hasn't through the API, to transcribe with or as their default model, is refused, and a job
doesn't download one. On a models volume, a person's default model that isn't on it (taken off,
say) gives way to the server's. An admin's naming one lets the server fetch it, where it can
fetch models at all (on a models volume it is refused to an admin too), and is kept in its
settings (`modelsAsked` in `config.json`) through a restart. Only an admin sees whether a model
is loaded now (`loaded`), and whether the summary model is running and how long and how fast it
last replied (`running`, `lastSeconds`, `tokensPerSecond` in `/ui/api/summaries`): those come of
other people's work. Nor does anybody learn from what is theirs that somebody else is recording:
a recording's live text says it is ready once the model hears it, not when the model is (somebody
else's recording may have it loaded already); the live text's model named, in `/ui/api/info`
and a stream's state, is the one the settings choose, not one a recording under way has kept;
and a person's own jobs don't say what they ran on or when they started and ended (`device`,
`startedAt` and `finishedAt` are null), as a job beside somebody else's recording runs on a
model of its own, maybe on the processor, and so more slowly. A job's phases are the same beside
a recording as without one (signed in, "Loading" is shown at the start of every transcription,
whether its model is loaded already or not), and a GPU's failure is told without saying which
GPU it was. A transcript still says when it was written (`transcribedAt` in a recording's info,
"wrote the words" on its page), which is when its job ended: with when the job was queued
(its `createdAt`), that tells how long it waited and ran, as watching the job would. How soon live
text comes, how long a job takes, and how long a phone's summary request takes (the summary
model may have been started already for somebody else, or not), can still be timed by watching.

**What a browser keeps.** Signed in, the page (`/`) and every answer of `/ui/api/` are sent
with `Cache-Control: no-store`, pictures, sound, transcripts and exports included, so that a
browser people take turns on keeps nothing of anybody's after a sign-out. The page itself keeps
a little in the browser: what is heard of each recording, and the notices put away. Signed in,
that is kept under a mark of the person's own, made from their space's key (`signedIn.key`),
and only theirs is read; when somebody else signs in on that browser, what the one before kept
goes, and a page open at the time is loaded again for the new person. Sign out (in the menu of
the person's account: their initials at the very end of the top bar, on every page; and at the
top of Settings) takes everything the page keeps but the theme (local and session storage, the Cache API, service
workers and IndexedDB), and then goes to the sign-out address. A page left for another site is
loaded again when Back brings it back, and a page left open after its person signed out
elsewhere says so and shows nothing of theirs.

**Settings.** What is a person's own: their name (`yourName`), their default model, whether
their voice library is used, whether to keep a video's screen, and whether to tell voices apart and write a recap on their own.
Their glossary is theirs too ("Names and terms" on their Settings page, `glossary` in
`/ui/api/settings`, at most 4000 characters, kept as `"glossary"` in their space's
`config.json`): it holds names and terms of their meetings, and Qwen3-ASR sometimes writes
it out as if it had been said, so each person's jobs are given their own and nobody else's. The
live text, which is everybody's, is given none.
What is the server's, and only an admin changes: its name, the live text model and the
summary model. Nobody changes the library folder from the web UI, and nobody imports a file by
its path on the server. Both would reach outside the person's space. Nor is anybody told where
the server keeps anything, admins included, so that nobody can go and find meetings on its disk:
`library` (in `/ui/api/info`, `/ui/api/sessions` and `/ui/api/settings`) and a session's `folder`
are null, a change of settings that names a library folder is refused whatever it names, and the
server's folders are taken out of the words of every other answer in JSON (an error's, a failed
job's), each put as "…".

**Admins** (people in the admins group) have a list on their Settings page (People) of the
spaces on the server: who each belongs to and when they were last here. From there an admin can give a
person a new pairing code (for a lost phone, where phones pair) or take their agent token back. The admin never
sees a code or a token. An admin may open anybody's meeting, and its owner is shown that they
did ([Sharing a meeting](#sharing-a-meeting)). The same is in the web UI's API:
`GET /ui/api/admin/accounts`, `POST /ui/api/admin/accounts/{key}/pairing`,
`DELETE /ui/api/admin/accounts/{key}/agents` and `GET /ui/api/admin/accounts/{key}/sessions`.
An admin is one only when signed in through the browser. An admin's phone, their agents and
their scripts do what any person's may (who spoke how much aside, below): a pairing code or an
agent token never carries an admin's rights.

**Who spoke how much is for the admins.** On a server people sign in to, the figures of how much
each person spoke in a meeting go to its admins alone, whoever's the meeting is, so that nobody
makes a contest of them: the session page's Stats tab, each speaker's share of the speaking and
the bar of the shares on its Speakers tab, the transcript's marks where somebody came in while
somebody else was speaking ([Talking at once](#talking-at-once)), and how long each tile of a
meeting's screen was marked as speaking. A meeting's owner, its team and those it is shared with
read its transcript, its speakers' names and what its screen says of somebody the recording
didn't hear, without the figures. For them a meeting's answer in the web UI's API has no
`statistics` or `talkover`, no `speechMs` or `aloneMs` for its voices and no `markedMs` or
`silentMs` for its screen's tiles or for those the recording didn't hear (in `who`); its
Markdown and plain-text exports have no table of the speaking, and the agents' `get_meeting` no
share of it. Somebody is an admin for this as the server knows them at the time: signed in
through the browser, with a script's token that names the admins group, or by an agent token
whose owner is in that group at Keycloak now (with teams on, as for the agents below; with teams
off no agent token has the figures). A server without an admins group shows them to nobody. The
phone's API has none of them, whoever's phone it is, and the single-user app shows them all to
whoever has the page.

**Teams and sharing.** A meeting stays its owner's, in their space. Its owner, or an admin,
can share it with a person who has a login here, or with one of their own groups at the sign-in
service (a team is one: a group under the server's teams group), as a viewer or as an editor. A
viewer opens it, plays it, exports it and searches it. An editor also changes what is in it: its
title, the words of its lines, what its voices are called in that meeting, its action items, and
having it summarized or its slides found again. Only its owner and the admins delete it or
change whom it is shared with. Nothing an editor does changes or uses the owner's voice library:
what would match the meeting's voices against it (transcribing it again, telling its voices
apart, reading its screen, saying who said a line, taking a suggested name) is its owner's to
do, and a voice is remembered only in its owner's voice library, by its owner. A meeting being
recorded is shared with nobody until its recording ends. What a person may do is worked out from
their sign-in at each request: a share taken away counts at once, and a team joined or left from
their next sign-in, which names their teams. Each person's teams are on the Teams page, where a
team's owners add people and take them off; a team that is deleted takes its shares with it. An
admin can open anybody's meeting, and each visit is kept with the meeting and shown to its owner
on its page. The pages are described under [Web UI](#web-ui); on the single-user app there is
none of it.

**Moving a single-user library in.** A library used without sign-in can become one person's
space. Stop the server. Then copy it in with the person's `sub` (from their access token, or
Keycloak's user page). The issuer is the server's, `AUDIOCOOL_OIDC_ISSUER`: the tool takes it
from there, or from `--issuer`, and refuses one that isn't the server's. A trailing slash makes
no difference to which space it is.

```sh
AUDIOCOOL_OIDC_ISSUER=https://sso.example.com/realms/example \
python -m audiocool_desktop.spaces copy-in \
    --subject 3f2c... --from-home ~/.config/audiocool-desktop --from-library ~/"AudioCool Library" \
    --home /srv/audiocool/settings --library /srv/audiocool/library
```

It needs nothing but the folders: no provider, no models and no network, and it writes only
into the space's two folders. So it can run in a pod that mounts the server's two volumes and
a copy of the single-user folders, with the server scaled down, as the user the server runs
as. The chart has a Job that does that (`copyIn`, "Moving a library in" in
`deploy/helm/audiocool/README.md`). It says whether it made the space or found it there already
(somebody has signed in, or it was run before). With `--username`, a space that somebody else has
signed in to, or that was copied in for somebody else, is refused, and nothing is copied (a `sub`
given by mistake); a space it makes keeps that username (`copiedFor` in its `space.json`), and
until somebody has signed in to it, a sign-in as anybody else is refused (403, "ask an admin"),
so that a colleague who hasn't signed in yet isn't given the library; `spaces whose
--subject ... --home ...` says whose a space is without changing anything. The copy brings the
meetings, the voice library and the person's own settings, their glossary among them, each
setting only where the space hasn't one: what the person has set since they signed in stays. It leaves out
the server's pairing code and agent token, so the phone is paired again and agents get a new
token. Nothing in the source is changed. A meeting the space already has (the same id or
folder) is skipped, and the voice library is copied only into a space whose own is empty, so
running it twice copies nothing more. A copy that was stopped half-way leaves a hidden folder,
which the next run deletes before it copies that meeting again. `python -m audiocool_desktop.spaces key --issuer ...
--subject ...` prints the folder name a person's space has. Copying the two folders by hand
works too.

**When the issuer changes.** A Keycloak realm that is renamed keeps every person's `sub`, and
gives them another issuer (`.../realms/<new name>`): under it, the server would key everybody's
space anew. With the server stopped, every space of the old issuer is moved to its key under the
new one, and the server is then started with the new `AUDIOCOOL_OIDC_ISSUER`:

```sh
python -m audiocool_desktop.spaces reissue --dry-run \
    --from https://sso.example.com/realms/example --to https://sso.example.com/realms/renamed \
    --home /srv/audiocool/settings --library /srv/audiocool/library     # what it would move
python -m audiocool_desktop.spaces reissue \
    --from https://sso.example.com/realms/example --to https://sso.example.com/realms/renamed \
    --home /srv/audiocool/settings --library /srv/audiocool/library
```

Each space's folders are renamed to its new key, in both folders, and what names the issuer or
the key is rewritten: the space's `space.json`, each meeting's `audiocool-desktop.json` (whose it
is) and the job queue's owners. The pairing code, the agent token, the voice library, the shares
(which name people by their `sub`, and teams by their path) and the admins' openings stay as they
are. It says what it did, or would do, by keys and counts only,
and checks that each space has after the move what it had before. While it runs it keeps a record
(`spaces/.reissue.json` in the settings folder), and the server refuses to open the spaces until
it has ended: one stopped half-way is run again the same way and finishes. Run again once done, it
moves nothing. It refuses, with nothing changed, a move to a key that has a folder already, and a
run while the job queue's database looks open (`--server-stopped` says the server is stopped
all the same). On a cluster, "Renaming the realm" in `deploy/helm/audiocool/README.md` says how,
with the proxy's cookies.

### Sharing a meeting

On a server people sign in to, a meeting's owner can share it with other people there and with
their own groups at the provider (with Keycloak, a team such as `/audiocool-teams/research`),
each as a **viewer** or an **editor**. A viewer opens it, plays it, reads it, exports it and
searches it, and their agents read it. An editor may also change what is in it: its title (200
characters at most), the words of its lines (5,000 characters a line at most), what its voices
are called and its action items, and have its slides found or its recap written again, which are
its owner's jobs, queued and shown as theirs. Only the owner and the server's admins delete the
meeting or change whom it is shared with. Somebody it isn't shared with can't tell that it is
there.

Nothing an editor does changes or uses the owner's voice library. A name an editor gives a voice
is the meeting's, shown to everybody who opens it, but it is linked to nobody in the voice
library, remembers no voice, and is kept apart from the owner's (`"via": "share"` among the
sidecar's given names, with the name it took the place of in `"was"`): the owner's voice library
goes by the names the owner gave, so the pictures it keeps of people neither follow an editor's
naming nor are taken away by it, then or later. An editor takes back only a name given through a
share (a voice's `"via": "share"` in a meeting's answer says which), which gives the voice the
owner's name again. What would match the meeting's voices against the voice library, or rests on
its suggestions, is the owner's alone: transcribing the meeting again (which tells the voices
apart and matches them after), telling its voices apart, reading its screen, saying who said a
line, and taking or turning down a suggested name.

A meeting that is being recorded is shared with nobody until its recording ends: it is in
nobody else's list, search or agents' tools, and opening it is answered as for one that isn't
there. Then it is shared as its owner chose. An admin may open it meanwhile, as any meeting.

A person is shared with by the provider's lasting id for them (`sub`); the username and name kept
with it are for showing, taken from the person's space where they have one. A group is shared
with by its full path, and only one the sharer is in, as their token names it, or, with teams on,
a team they own by being in its `owners` group, as the Teams page shows it (a share with a group
that was there already, made by an admin say, can stay as it is); never the teams' parent group
itself, which every team is under. A group under the one shared with counts as in it, by the
rule the users group follows (`/audiocool-teams/research/ml` is in `/audiocool-teams/research`,
and `/audiocool-teams/research-old` isn't). A share never counts for whoever made it: sharing a
meeting with yourself by name is refused (one somebody else made with you stays as it is), and
an admin who shares one with a group they are in opens it as an admin all the same (written
down, and with nothing to change). A team that is deleted takes its shares with it, from every
meeting, and so does a team made under the name of one that is gone: a new team of an old name
gets nothing of what the old one was given. What a request may do is worked out at that
request, from its own token: a share taken away stops at once, and so does a group the person
has left, with their next token. The shares are kept in the meeting's `audiocool-desktop.json`,
and `session.json` doesn't change:

```json
"sharing": {"shares": [
  {"kind": "person", "subject": "<sub>", "username": "grace", "name": "Grace Hopper",
   "role": "viewer", "by": "<the sharer's sub>", "at": "2026-12-18T18:45:00Z"},
  {"kind": "group", "path": "/audiocool-teams/research", "name": "research",
   "role": "editor", "by": "<sub>", "at": "2026-12-18T18:46:10Z"}]}
```

A meeting imported from a folder or a zip, or copied in with a single-user library, doesn't
bring whom it was shared with, nor who opened it. The server keeps an index of what is shared
with whom, made from the sidecars when it starts and kept as they change, so that finding what
is shared with somebody doesn't read every meeting; what a request is answered rests on the
meeting's own sidecar as it is at that request.

**An admin** may open any meeting, read it, delete it and change whom it is shared with, and
changes nothing in it. Each visit to one that is neither theirs nor shared with them is written
in its sidecar once (`"adminOpens": [{"subject", "username", "name", "at"}]`, the latest 500),
and its owner's page shows them. A page left open asks for its meeting every few seconds; a
request that comes half an hour or more after the admin's last one about it begins a new visit,
and so does the server's restart (never two written down within a minute). Where the opening
can't be written down, the admin isn't let in (503). An admin's list of a person's meetings
(`/ui/api/admin/accounts/{key}/sessions`) gives each one's `space`, `id`, `startedAt` and
`durationMs`, not its title: what a meeting is, an admin learns by opening it.

In the web UI's API:

- `GET /ui/api/shared`: the meetings shared with you, newest first, `{"sessions": [{"space",
  "id", "title", "startedAt", "durationMs", "owner": {"username", "name"}, "role", "via",
  "sharedBy"}]}` (`via`: `"person"`, or the path of the group it is shared with; `sharedBy`:
  `{"username", "name"}` of whoever made the share that lets you in, null where that can't be
  said). A team's meeting shared with you beyond the team has `"team": {"id", "name", "path"}`
  too; the meetings of the teams you are on are not here, but in `/ui/api/team-libraries`
  ("Team libraries", below).
- `GET /ui/api/sessions`, signed in: each of your meetings also has `"shares"`, whom it is shared
  with, as `GET /ui/api/sessions/{id}/sharing` gives them.
- `/ui/api/shared/{space}/{id}` followed by what follows `/ui/api/sessions/{id}`: a shared
  meeting's routes, answered from its owner's space. A viewer has the meeting (`GET`),
  `/audio/{rid}`, `/photo/{name}`, `/slides/{rid}/{name}`, `/screen/{rid}/frame`,
  `/export.{ext}` and `/search?q=`. An editor has besides `PATCH` (its title),
  `PATCH /recordings/{rid}/transcript/{index}`, `PUT` and `DELETE /voices/{voice}` (`DELETE`
  only for a name given through a share), `PUT /recap/actions/{action}`, and `POST /recap` and
  `/slides`. The owner and admins have `DELETE` and `GET` and `PUT /sharing` too. The owner
  alone has `PUT /recordings/{rid}/speakers`, `POST /voices/{voice}/suggestion`, and `POST
  /transcribe`, `/speakers` and `/who`, which in a team's meeting its members have too (they run
  in the team's library, against its own voice library). A route there that your role doesn't
  reach is refused (403), and anything else is not found.
- `GET` and `PUT /ui/api/sessions/{id}/sharing`: `{"shares": [...]}`, all of them at once, as
  the sidecar keeps them; the server fills in `by`, `at` and a group's `name`. `POST
  /ui/api/streams` takes `"sharing"` in the same shape for the new meeting it makes, and
  `POST /ui/api/import/media` and `/ui/api/import/zip` take it in `?sharing=`, URL-encoded, for
  the meetings they add. A file imported before keeps the meeting it made then, as it is.
- `POST /ui/api/sharing`: one share added to many meetings, or taken away from them, `{"meetings":
  [{"space", "id"}, ...], "add": {"kind", "subject" | "path", "role"}}` or `"remove": {"kind",
  "subject" | "path"}` (1 to 500 meetings; `space` may be left out for your own). Each is one you
  manage (your own, a team's you own, any for an admin) and is checked as `PUT .../sharing` checks
  it, its other shares left as they are; `add` of somebody it is shared with already sets their
  role. The answer is `{"results": [{"space", "id", "ok": true, "changed", "shares"} | {"space",
  "id", "ok": false, "status", "error"}]}`, one for each meeting in the order asked. An admin's
  change to a meeting that isn't theirs is written down as their opening of it.
- A meeting's answer says what you may do with it, `"access": {"role", "owner": {"username",
  "name"}, "via", "space", "mayEdit", "mayManage"}`, where `role` is `owner`, `editor`, `viewer`,
  `member` (of the team whose library it is in) or `admin`, and a meeting in a team's library has
  `"team": {"id", "name", "path"}` there too; its owner (in a team's library, the team's members)
  is also given `adminOpens`, and signed in it has `addedBy` and `addedAt` (who put it in a team's
  library, and when; null in a person's). Anybody else's answer has nothing that is its
  owner's alone: no `folder`, nothing of the owner's voice library (`who.library` is empty,
  `who.people` holds this meeting's names, a voice's `person` is null, `who.voiceLibrary` is
  false, a voice's `suggestions` are empty and `summary.people.toConfirm` is 0, and of what
  matching against the voice library found, only the name it gave: no voiceprint `evidence`, no
  `why`) and no recording streaming into it (only an admin opens one that is being recorded);
  its addresses (photos, slides, pictures of the screen) are under `/ui/api/shared/{space}/{id}`.
  Who spoke how much is in nobody's answer but an admin's, the owner's included
  ([Each person's space](#each-persons-space)).
- `GET /ui/api/search` finds in the meetings shared with you too, and in your teams' meetings,
  each hit of one marked `"shared": {"space", "role", "via", "owner"}` (and `"team"` for a team's)
  beside its own `sessionId`.
  `GET /ui/api/sessions/{id}/search?q=` searches one meeting (without sign-in too).
- `signedIn.groups` in `/ui/api/info` and `/ui/api/settings`: your groups as your token names
  them, `[{"path", "name", "team", "owner"}]`, the ones a meeting can be shared with; which are
  teams, and whose owner you are, the teams' settings say (without them, none).

**Agents** read the meetings shared with their owner beside the owner's own: `list_meetings`,
`search` and `list_action_items` give each with the id `<space>/<id>` and `"shared": {"owner",
"role"}`, and `get_meeting` (marked the same way) and `get_transcript` read it. No tool changes
one, whatever the share lets its person do. An agent sees what its owner may see. One that
brings a token of the provider's (`Authorization: Bearer`) has that token's groups. One let in
by its owner's agent token brings no groups of its own: with teams on (the `AUDIOCOOL_TEAMS_*`
settings), the server asks the provider which groups its owner is in now, an answer at most a
minute old, and the agent has what is shared with those groups too. With teams off, or where the
provider can't say (it can't be reached, say), such an agent has only what is shared with its
owner by name. The phone has its owner's own meetings only, as before, and a meeting being
recorded reaches nobody's agents but its owner's until its recording ends.

### Teams

With sign-in on, people can make teams of their own and run them from the Teams page
(`teams.py`). A team is a group at Keycloak directly under a parent group the deployment names,
`/audiocool-teams` unless it names another: `/audiocool-teams/research`. Its owners are the
members of its subgroup `owners` (`/audiocool-teams/research/owners`). So an admin sees and changes
every team, and who is on it and owns it, in Keycloak's console like any group, and a person's
token names their teams as it names their other groups. It is off unless the settings below are
there.

- Anybody in the users group may make a team, and is then its first owner
  (`AUDIOCOOL_TEAMS_CREATORS=admins` keeps that to admins), up to 20 teams each
  (`AUDIOCOOL_TEAMS_MAX_PER_PERSON`; admins make any number). Each team keeps who made it, as an
  attribute of its group, so handing a team over makes no room for another.
- Two teams can't have the same name, and two names are the same when they are under Unicode's
  compatibility forms and case folding: "Research", "RESEARCH" and "ｒｅｓｅａｒｃｈ" are one name. A
  name is kept in Unicode's composed form (NFC).
- A team's owners, and admins, put people on it, make them owners or not, and take them off. A
  member may leave. Nobody takes off a team's last owner, nor makes them a member only; an owner
  whose login is switched off, or who is no longer directly in the users group, doesn't count.
- Only logins switched on and directly in the users group can be put on a team: any other id is
  "no such login" (404), so the answer tells nobody which other logins the realm has. The page
  finds people by username or name, or by their whole email address (never by a part of one, and
  never shown).
- Only an admin deletes a team, and only once its library ("Team libraries", below) has no
  meetings. What was shared with it goes with it, and is dropped again before a team of that name
  is made, so a new team never has an old one's meetings.

The server changes the groups at Keycloak through its admin API, as a client of its own with a
service account (the client-credentials grant), and decides every change from what Keycloak has
at that moment, never from the request or from what the person's token remembers: whether the
person asking owns the team or is an admin (in the admins group, signed in through the browser),
whether the person they add is in the users group, and whether the group named is a team at all.
A group that isn't directly under the parent is no team (404), and nothing is done to it. So the
server changes only groups under the parent: the teams, their `owners` groups and, when somebody
is taken off a team, any group under that team they were in. The changes to one team are made one
at a time, so two owners leaving at once leave one. What the client may do at Keycloak, which is
wider than that, and why, is in `deploy/helm/audiocool/README.md`, "Teams".

A change of who is on a team shows on the Teams page at once. Sharing goes by the groups in a
person's token, which Keycloak writes afresh each time the proxy renews it (`--cookie-refresh`,
every 4 minutes): so for what is shared with a team, a change counts at the person's first
request after that. A request let in by a person's agent token names no groups; for it the server
asks Keycloak for that person's groups (`teams.current_groups`, through the same client), keeps
the answer for a minute at most, and counts them as in no group where it gets none: Keycloak not
answering, or a login it hasn't, has switched off or hasn't directly in the users group.

Keycloak is waited on in at most four threads for the teams' routes, never in the server's own,
and in at most four of the server's for agents' groups (another agent's request meanwhile counts
as in no group): so a slow Keycloak holds up teams only. Once it can't be reached it isn't asked
again for five seconds, and the Teams page is told so at once. As it starts, the server looks at
the realm's groups and warns in its log of each group outside the parent that carries a role and
that the teams client may change (`deploy/helm/audiocool/README.md`, "Teams", says to deny the
client each one).

Settings, in the server's environment, beside the `AUDIOCOOL_OIDC_*` ones (the names are examples):

| Variable | | Example | What it is |
|---|---|---|---|
| `AUDIOCOOL_TEAMS_CLIENT_ID` | needed | `audiocool-teams` | the server's client at Keycloak: confidential, with a service account |
| `AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE` | needed | `/etc/audiocool/teams/client-secret` | a file holding its secret, read again each time the server signs in (a new secret is taken up without a restart) |
| `AUDIOCOOL_TEAMS_PARENT_GROUP` | | `/audiocool-teams` (the default) | the group teams are made under, as its full path; never the users or admins group, nor one above or under them |
| `AUDIOCOOL_TEAMS_CREATORS` | | `users` (the default) or `admins` | who may make a team |
| `AUDIOCOOL_TEAMS_MAX_PER_PERSON` | | `20` (the default) | the most teams one person makes, 1 to 10000; admins make any number |
| `AUDIOCOOL_TEAMS_KEYCLOAK_URL` | | `https://keycloak.sso.svc:8443` | Keycloak's address before `/realms`, where the server reaches it (inside a cluster, say); unless given, the issuer's |

As with sign-in, teams are on as soon as any of these names is in the environment, and then a
needed one that is missing, a name that isn't one of these, or a value that makes no sense
(teams without sign-in among them) stops the server before it starts. The realm is the
issuer's, which has to be a Keycloak realm's (`.../realms/NAME`). Keycloak is called over HTTPS,
or plain HTTP with `AUDIOCOOL_OIDC_INSECURE_HTTP`, with no redirect followed and 10 seconds for
each call; when it can't be reached, the Teams page says so (503) and the log says why. The log
never has the client's secret or its token.

The routes, in the web UI's API, are there only while teams are on (otherwise 404); refusals are
`{"error": "..."}` in plain words:

| Route | Who | |
|---|---|---|
| `GET /ui/api/teams` | anybody | `{teams: [{id, path, name, owner, member, canManage, members}], canCreate, parent}`: their own teams, and every team for an admin |
| `POST /ui/api/teams` `{name}` | the users group, or admins | 201 with the team, as below; 409 when a team of the same name is there; 403 past the asker's teams |
| `GET /ui/api/teams/{id}` | its members and owners, admins | `{id, path, name, owner, member, canManage, members: [{id, username, name, owner}], owners: [{id, username, name}]}`; anybody else gets 404 |
| `POST /ui/api/teams/{id}/members` `{user, owner}` | its owners, admins | puts the login `user` (its id) on the team, an owner or not (`owner` left out: as they are); 404 "no such login" for any id that isn't a login switched on and directly in the users group |
| `DELETE /ui/api/teams/{id}/members/{user}` | its owners, admins, the member themselves | 200 with the team, or 204 when the asker can no longer see it (they left); 409 for the last owner |
| `DELETE /ui/api/teams/{id}` | admins | 204; 409 while the team's library has meetings ("the team's library has 2 meetings: move them out or delete them first") |
| `GET /ui/api/logins?q=` | anybody | `{people: [{id, username, name}]}`: up to 20 enabled logins directly in the users group whose username or name has `q` in it, or whose email address is `q` (for teams and for sharing with a person; `id` is the person's `sub`) |

### Team libraries

With sign-in on, each team has a library of its own, where its meetings are kept: a meeting moved
into a team, or recorded or uploaded straight into it, is the team's, not the person's who put it
there. The library is a space like a person's (`spaces.py`), keyed by the issuer and the team's
group id at Keycloak (`t` and 32 hex digits), so a team renamed keeps it; it is made the first
time a meeting goes into it, and opened with the others when the server starts. It is nobody's:
no pairing code or agent token reaches it, and it isn't among the admins' list of people.

Everybody on the team (by the groups their token names, as for a group share; its owners are on
it too) opens its meetings, plays, reads, exports and searches them, and edits them as an editor
of a shared meeting does, and may have them transcribed again, their voices told apart and their
screen read, which run in the team's library against its own voice library (empty: nobody's is
used), and may cancel its jobs. The team's owners (its `owners` group) and the server's admins also delete them, move
them out and share them beyond the team, which works as sharing any meeting. While a meeting is
being recorded into a team, only the person recording it and the admins reach it. An admin who
isn't on the team opens it as any meeting, written down for the team's members to see. The team
is found by its id, its path as Keycloak has it now (asked at most once a minute, and where
Keycloak can't be asked, as its library last knew it); a team that is gone reaches nobody, and a
team made again under its name is another team, which reaches nothing of the old one's library.
A team is deleted only once its library has no meetings, and not while a meeting is being put
into it (409, "try again shortly"); meanwhile nothing is put into a team that is being deleted
(409 "that team is being deleted just now"). A refused request makes no library. A team deleted
in the app takes its library, empty, with it. The empty library of a team that has gone at
Keycloak itself (deleted in its console, say) goes when the server starts and whenever an admin
lists the libraries; one that still has meetings stays, listed for the admins with its team's
`path` null, for them to open its meetings and move them out.

A meeting moved keeps what is in it, its shares (but one with the person whose Library it goes
into), the admins' openings of it and its finished jobs; one being recorded, with a job queued or
running, or whose audio is still arriving from the phone ("its audio is still arriving from the
phone: move it once it is in"), isn't moved until that is over, as looked at again at the moment
it moves. Its names are made its own as it moves: nothing of
the voice library of the space it leaves goes with it (a name given stays a name given, a name a
voiceprint gave is kept as a given name, and what matching against that voice library found
goes), and its voice on the microphone is called by whoever recorded it, wherever it goes later
(a recording's stream says by whom: `recorder`, their space's key; Settings' "Your name" names
only what was recorded in that person's own space). A meeting recorded or uploaded into a team is
named in its first jobs, those its adding queued, by the voice library of whoever added it, as if
it had been made in their Library and then moved, and by nobody's after: its names are made its
own once those jobs are over (or one failed or was cancelled), at once where it is added with
none (an upload with `transcribe=0`), and before anything anybody does with it through the
team. Its jobs are the team's. Its sidecar keeps who put it in the team and when:

```json
"team": {"addedBy": {"subject": "<sub>", "username": "ada", "name": "Ada Lovelace"}, "addedAt": 1790000000000}
```

with `"namesFrom": "<their space's key>"` beside them until its names are its own. A meeting
imported from a zip keeps nothing of such a record, as it keeps nothing of whom it was shared
with. `spaces reissue` (a realm renamed) moves the teams' libraries with the people's spaces.

In the web UI's API, while teams are on (otherwise 404):

- `GET /ui/api/team-libraries`: the teams you are on, each with its meetings, `{"teams": [{"id",
  "name", "path", "space", "owner", "mayManage", "sessions"}], "partial"}`; `space` is null for a
  team whose library has no meeting yet. Each meeting is as `/ui/api/sessions` lists one, with
  `space`, `addedBy`, `addedAt`, `access`, and `shares` (its shares beyond the team, for those who
  may manage it; else null); it opens at `/ui/api/shared/{space}/{id}`, as a shared meeting does.
  `partial`: Keycloak couldn't be asked which teams you are on, so the libraries listed are those
  your token's groups name.
- `POST /ui/api/move`: `{"meetings": [{"space", "id"}, ...], "to": {"team": "<id>"} | {"library":
  true}}`, 1 to 500 meetings (`space` may be left out for your own): your own into a team you are
  on; a team's into another team, or into your own Library, by its owners and the admins (an
  admin may move into any team). The answer is `{"to": {"space", "team"}, "results": [{"space",
  "id", "ok": true, "moved": {"space", "id"}} | {"space", "id", "ok": false, "status",
  "error"}]}`, one for each meeting in the order asked: what goes wrong with one meeting (a disk
  full, say: 500, "it couldn't be moved just now: try again") is its result alone, as for
  `POST /ui/api/sharing`. `to.space` is null where nothing went into a team's library that had
  none. A team that isn't one, or one you aren't on, is 404 "no such team"; 503 while Keycloak
  can't be asked which team it is.
- `DELETE /ui/api/shared/{space}/{id}/jobs/{jid}` cancels a queued or running job of a team's
  meeting, for those who may transcribe it again (`DELETE /ui/api/sessions/{id}/jobs/{jid}` on
  your own); 404 for a job that isn't that meeting's.
- `POST /ui/api/streams` takes `"team": "<id>"` for a new meeting made in the team's library;
  the stream is yours, at your stream routes. `POST /ui/api/import/media` and
  `/ui/api/import/zip` take `?team=<id>`. Their answers, and each stream of `GET
  /ui/api/streams`, say which space the meeting is in (`"space"`). `"sharing"` with a team is its
  owners' and the admins'. The phone's routes take no team; a session the phone sends again
  after it was moved from your Library into a team's is a 404 there, and isn't made again (see
  `PUT /api/v1/sessions/{id}`).
- `GET /ui/api/admin/accounts` lists the teams' libraries apart, `"teams": [{"key", "team":
  {"id", "name", "path"}, "createdAt", "sessions"}]` (`path` null for a team that has gone), and `/ui/api/admin/accounts/{key}/sessions`
  takes a team library's key too.

### A team suggested for a meeting

With teams on, a meeting in a person's own Library is suggested to go to one of the teams they
are on, by the people named in it (`suggest.py`). Where at least two of the other people named in
it are on a team of theirs, its page says so above its transcript, "4 of the 5 people named are on
research", with **Move to research** and **Not this one**; its row in the Library says "Suggested:
research"; and the Library's select mode has **Move to suggested teams**, which moves each meeting
ticked into the team suggested for it (one with none stays where it is, and the bar says so).
Nothing moves until the person says so, and a move from a suggestion is a move like any other
(`POST /ui/api/move`, "Team libraries", above).

- The people named are the names its voices go by now, as its page shows them (given by a person,
  the phone's, or a machine's), each person once. What is counted is who is named, never who spoke
  how much: nothing of the meeting's figures comes with a suggestion, which is why its owner is
  shown it though the figures are for the admins alone. The person whose Library it is counts for
  nobody: not the voice on its microphone, nor any name that is theirs (their name in Settings, the
  name and username they sign in with, and any name that fits their own at Keycloak, as below).
- Each name is matched to the people on the person's teams by their names and usernames at
  Keycloak, compared under Unicode's compatibility forms, case and accents aside, a remark in
  brackets left out ("Ada Lovelace (Guest)"), apostrophes dropped and any other mark that is no
  letter or digit read as a space, its words in any order. A name fits somebody when it is their
  first and last name ("Ada Lovelace", or "Lovelace, Ada" as a meeting app may show it), their first
  given name and last name (a middle name left out), their first name or its first word alone
  ("Ada"), or their username, an address by its part before the @; a last name alone, or a name with
  an initial in it, fits nobody. A name that fits several people on a team counts once, and so do
  two names that fit only one of them (what is counted is the most names that can each be a
  different person). A login switched off is nobody to match.
- Only the teams the person is on now count, as for their teams' libraries: those Keycloak has
  them in that their token names too. Of the teams with two or more of the people named, the one
  with the most is suggested; of teams with as many, the one with fewer people on it (the meeting
  is more that team's), and then by name.
- Only a meeting's owner is suggested anything, in their own Library and in the browser: nothing
  is suggested in a team's library, for a meeting shared with somebody, or to an admin opening
  somebody else's; nor for a meeting that couldn't be moved just then (being recorded, with a job
  queued or running, or its audio still arriving from the phone), whose names may still change.
  Agents and the phone are told nothing of it.
- **Not this one** keeps that team from being suggested for that meeting again, whatever its
  names become later; another team the names fit may be suggested instead, and **Move to a
  team…** moves it anywhere still. A meeting moved out of a team's library into a person's has
  that team turned down for it the same way, so that it isn't suggested to go straight back. It is
  kept in the meeting's sidecar, and `session.json` doesn't change; a meeting imported from a zip
  brings none of it:

```json
"teamSuggestion": {"declined": [{"team": "<the team's group id>", "at": 1790000000000},
                                {"team": "<id>", "at": 1790000100000, "movedOut": true}]}
```

The people on a person's teams are asked of Keycloak in threads of their own, at most four at
once, and kept for a minute (each team's people for everybody on it; read again at once when
somebody is put on a team or taken off here, `teams.Teams.people_on_teams`): a list of many
meetings asks for them once. The Library's list and a meeting's page as it opens wait for them at
most a second, and only the first time; what the routes that change a meeting answer with never
waits. Until they are known, and while Keycloak can't be asked, nothing is suggested, and
everything else is as it is.

In the web UI's API, while teams are on:

- `GET /ui/api/sessions`, signed in: each meeting also has `"teamSuggestion": {"team": {"id",
  "name", "path"}, "named", "onTeam"}` (how many people besides you are named in it, and how many
  of them are on the team), or null; and so does a meeting's own answer for its owner (`GET
  /ui/api/sessions/{id}`, and the routes that answer with the meeting). Anybody else's has null.
- `DELETE /ui/api/sessions/{id}/team-suggestion/{team}`: Not this one, for the team of that id; the
  owner's alone (no route under `/ui/api/shared/` reaches it). The answer is `{"teamSuggestion"}`,
  what is suggested for it now: another team, or null.

### Sign-up

With teams on, a deployment can also let people sign up themselves on Keycloak's sign-in page,
with an address at its own domains, each then waiting until an admin of AudioCool lets them in
(`signups.py`). Keycloak keeps the rule on the domains and puts every sign-up in a waiting group
(its default group); what to set there is in `deploy/helm/audiocool/README.md`, "Sign-up". Nothing
mails a sign-up, so nothing proves an address is theirs: an admin lets each one in, never their
address.

- A person waiting is in neither the users group nor the admins group, so the server refuses
  them as it does anybody else in neither: no space is made for them, and nothing of anybody's
  reaches them. Their browser is shown a page that says they have signed up and an admin has
  still to let them in (403), or that an admin has turned them away, with *Check again* (a new
  sign-in at the provider through the proxy, `/oauth2/start`, which needs no password while their
  session there lasts) and *Sign out*; their requests get 403 with the same words.
- An admin sees how many wait beside the menu of their account, at the end of the top bar
  (`signedIn.signUps` in `/ui/api/info` and `/ui/api/settings`, for admins only, read from
  Keycloak at most every 30 seconds and never waited on), and who in Settings › People: each
  person's name, address and when they signed up, with **Let in** and **Turn away**.
- **Let in** puts the person in the users group through the teams client, then takes them out of
  the waiting group; their next sign-in (Check again) is in. **Turn away** changes nothing at
  Keycloak: the server writes it in its settings folder (`signups.json`, by the login's id, with
  when and by whom), the person stays in the waiting group and is told so, and an admin can still
  let them in. A login deleted at Keycloak is forgotten there at the next listing.
- Somebody who has used AudioCool here (a space they signed in to) and has left the users group
  since is no sign-up, whatever groups they are in: they are refused as before, their phone's code
  and agents' token stop, and they aren't listed, as putting them back is an admin's choice at
  Keycloak. Nor are a login switched off, a client's service account (`service-account-*`), or
  anybody in the users or admins group.

| Variable | | Example | What it is |
|---|---|---|---|
| `AUDIOCOOL_SIGNUP_GROUP` | needed | `/audiocool-signups` | the group Keycloak puts each sign-up in, as its full path; never the users or admins group or the teams' parent, nor one above or under them |

Sign-up is on when that name is in the environment; it needs sign-in and teams (`AUDIOCOOL_OIDC_*`,
`AUDIOCOOL_TEAMS_*`), and the server doesn't start without them. The admins' routes are there only
while it is on (otherwise 404); a person's id is their `sub`, and anybody who isn't a sign-up now
gets 404 "nobody who signed up has that id, or they may use AudioCool already":

| Route | Who | |
|---|---|---|
| `GET /ui/api/admin/signups` | admins | `{waiting: [{id, username, name, email, createdAt}], turnedAway: [{id, username, name, email, createdAt, at, by}]}`: oldest sign-up first, last turned away first |
| `POST /ui/api/admin/signups/{id}/let-in` | admins | the same, and `letIn`, the person let in |
| `POST /ui/api/admin/signups/{id}/turn-away` | admins | the same as `GET` |

## Recording a meeting

The Record page records a meeting on screen as well as a microphone: a call in Google Meet,
Microsoft Teams or any other app. Choose **A meeting on screen** above the red button. The
browser then asks what to share, and the recording gets two channels: your microphone on the
first and the meeting's sound on the second. So you are in the transcript as well as everybody
else, which a screen recorder that takes only the computer's sound leaves out, and the two
channels tell your voice from the others'. The picture goes along as single frames, two a second,
and who was speaking is read from it as from an imported video ([The screen](#the-screen)).

1. Join the meeting, in a browser tab or in its desktop app.
2. On the Record page, choose *A meeting on screen*, leave *Your microphone* and *The meeting's
   sound* switched on (or one of them off: below), tick *I'm wearing headphones* if you are, and
   press the red button.
3. In the browser's dialog choose the meeting: its tab, with **Also share tab audio** left on,
   or on Windows the entire screen with **Also share system audio** switched on, which records
   everything the computer plays (see below). The
   browser goes to what is shared, and the Record page records on in the background. It shows a
   small view of what is shared and a level for each channel, *You* and *Meeting*.
4. Press *Stop and save* when it is over. Stopping the sharing from the browser's bar, or closing
   the meeting's tab, stops and saves too.

The recording is then transcribed and its screen read without asking: the participants are named
by their tiles, and you by your microphone. If what was shared comes without sound, nothing is
recorded yet: the page says so and offers to choose again, to record your microphone alone with
the picture (nobody else is heard then), or to cancel. Pausing stops the sound and the picture
together. The picture is kept as single frames, far smaller than a video; when Settings says not
to keep a video's picture, none is kept and the recording is its two channels.

**Your microphone, the meeting's sound, or both.** Each has a switch; one stays on. With both, the
recording is the two channels above. With *The meeting's sound* alone your microphone isn't
opened: one channel, which has everybody the meeting app plays (not you, as a meeting app doesn't
send you your own voice, and nothing of your room) and no echo of the loudspeakers. That is for a
meeting you only listen to. With *Your microphone* alone the meeting's sound isn't asked for: the
recording is your microphone as it is, two channels and no echo cancellation, with the room and
the others as far as the loudspeakers carry them, and the picture for who is who. That is for a
meeting in a room, where the people beside you are heard best on your microphone. The choice is
kept in the browser. What the models then hear of a recording with both can be chosen too
([The microphone](#the-microphone), *The two channels in step*).

**What a browser can share.** A tab comes with its own sound; a window or the whole screen comes
with sound only on Windows (and ChromeOS), and then with all of the computer's sound, never one
window's or one program's alone; Firefox and Safari share no sound at all:

| What is shared | Chrome, Edge | Firefox, Safari |
|---|---|---|
| A browser tab (Meet, or Teams on the web) | with its own sound, if *Also share tab audio* is on | without sound |
| The entire screen | on Windows, with all the computer's sound, if *Also share system audio* is on; elsewhere without sound | without sound |
| A single window | on Windows, with all the computer's sound, as for the entire screen (Chrome from version 141 and Edge from 142 give a window the system's sound unless asked not to); elsewhere without sound | without sound |

So a meeting held in the browser is best shared as its tab, from Chrome or Edge: only the
meeting's sound is recorded, and only its picture. A meeting in a desktop app (the Teams app,
Zoom) is recorded with its sound only by sharing the entire screen, or its window, with the
system's sound, which Chrome and Edge do on Windows. Then **everything the computer plays is in
the meeting's channel**: music from a player in the background, a video in another tab,
notification sounds. The Record page says so, before the browser's dialog opens and while it
records (*The browser gave: a window with all the computer's sound*), and the session's
recording is marked the same way; whatever shouldn't be in the recording is best paused before
it starts. Firefox and Safari share pictures only: with them, as with a window or a screen
anywhere but Windows, the recording is your microphone alone with the picture. A browser on a
phone can't share a screen at all. Like the microphone, sharing needs the page to be opened over
HTTPS or on `localhost` ([Hosting it on a server](#hosting-it-on-a-server)).

**When most of the sound isn't speech.** Music, a video or noise under a recording costs words: the
live text's speech detector (*Live text*, under [Models](#models)) takes less of the speech for
speech the louder the rest is, and leaves out what it doesn't take for speech, and the transcript
made afterwards can miss words said over it too. So while a recording runs, from a microphone or a
meeting on screen, the server keeps count for each stream of how much of the last minute was sound
loud enough to compete with the speech that the live text didn't take for speech, and the Record
page shows a notice while that holds: *For the last minute, most of the sound hasn't sounded like
speech. The live text leaves such sound out, and the transcript can miss words said over it. Check
whether something else is playing* (and, for a window or the screen shared with all the computer's
sound, that everything the computer plays is recorded). For someone looking at the meeting rather
than the page, the tab's title starts with *⚠ Not speech* while the notice holds, and where the page
isn't in front when it comes on, a desktop notification says the same, once and without a sound (a
notification's sound would be recorded with a window or the screen). The browser is asked whether
the page may show notifications in the click that starts a recording, where it hasn't been answered;
while it may not, the page says so beside what the browser gave, and where they can still be allowed
(the question was put away, or never seen behind the share's dialog) it has an *Allow notifications*
button, there already while a microphone is being tried. "Loud enough" goes by the recording's own
speech, so that how loud the recording is matters less: once 10 s of it have been taken for speech,
sound counts when it is no more than 8 dB under that speech's average level (and never when under
−55 dB of full scale), and before that when louder than −45 dB, so that silence and a room's quiet
noise don't count. The notice comes on once more than half of the last minute was such sound, and
goes off again once less than 35 % of it was, so that it doesn't come and go from one moment to the
next. It says nothing in a recording's first minute, and nothing where a recording has no live text
(none on the server, its model not loaded yet, or the live text stopped) or where the live text is
more than 15 s behind the recording (a job has its model, say): it is the live text's detector that
tells, and it can only tell of what it has heard. On AMI's meetings with music laid under them, at
the level they were recorded at and brought to −30 and to −50 dB of full scale, it was on for 38 to
69 % of the time with the music as loud as the speech and for 62 to 81 % with it 5 dB louder, for 11
to 39 % with it 5 dB under and at most 9 % with it 10 dB under; without music, for 0 to 1 % of the
time through the headsets' mix and at most 2.6 % through a distant microphone, mostly as a
recording's first minute ends, but for up to a quarter of the time in two meetings recorded across
the room, in which the detector takes much of the speech for something else, and once for under a
minute late in a third ([docs/EVALUATION.md](../docs/evaluation/recording.md#sound-that-isnt-speech)). In a
quiet recording the detector finds less of the speech, so the notice may come on only after a few
minutes. Nothing takes such sound out of a recording afterwards: on two of those meetings, music as
loud as the speech took the finished transcript's word error from 7 and 8 % to 42 and 43 %, and
three models that separate voices from music, run over the recording first, made it no better
([docs/EVALUATION.md](../docs/evaluation/recording.md#what-music-costs-the-finished-transcript-and-taking-it-out-first)).

**When the meeting's sound is silent.** A browser can hand over a track for the sound of what was
shared that carries nothing at all, every sample zero, and nothing fails. A window or the screen
shared with the system's sound brings what the computer's *default output device* plays, and only
that (Chromium's own source says so: `media/audio/audio_device_description.h`), while a meeting app
chooses its loudspeaker itself: with a headset, a conference phone or a dock attached, which Windows
may make its default for calls alone (*Default Communication Device*, beside the *Default Device*),
the meeting is heard in the room and the recording gets silence. A tab brings its own sound, which
is nothing while nothing in the tab plays. So while a meeting's sound is recorded, alone or beside
the microphone (where only the meeting's channel counts), the Record page keeps count, from the
capture's levels, of how long that sound has been nothing at all. After 10 s it says so in the
recorder's strip: *The meeting's sound has been completely silent for 12 s: nothing at all is coming
with what was shared. If the others are talking, they aren't being recorded*, and what to check: for
a window or the screen, to make the device the meeting plays through the default output in the
system's sound settings, or to have the meeting app play through the default one, or to share the
meeting's browser tab instead; for a tab, that the meeting plays in the tab that was shared and that
the tab isn't muted. Of a window or the screen it says so at any time in a recording, since the
device can change while it runs (a headset plugged in); of a tab only until the tab's first sound,
since a tab that has had some is silent whenever nobody in it makes a sound. After 30 s of it with a
window or the screen, the tab's title starts with *⚠ No sound*, and where the page isn't in front a
desktop notification says it once, without a sound, as for the notice above; of a tab only the page
says it. All of it goes with the first sample that isn't zero, and a pause starts the count again.
This is silence in the strict sense: a quiet room or a hum is sound, and a meeting in which nobody
speaks is silent only where its app plays nothing at all meanwhile, which is why the page says *if
the others are talking*. The recording goes on throughout, and nothing is added to the session. How
often a meeting app's sound is nothing at all for ten seconds while a meeting runs has not been
measured on open data, and the fault has not been reproduced on a Windows computer
([docs/EVALUATION.md](../docs/evaluation/recording.md#a-meetings-sound-that-is-nothing-at-all)).

**Headphones or loudspeakers.** The meeting's sound is taken from the browser, not through the air,
so it is clean either way; what differs is what else reaches your microphone. With headphones,
tick *I'm wearing headphones*: the microphone is recorded as it is. On loudspeakers leave it
unticked. The browser's echo cancellation then takes the meeting's sound, which the loudspeakers
play into the room, out of your microphone again, as the meeting app itself does; the page says
whether the browser did. What echo cancellation leaves is the meeting once more, fainter, on your
channel, and not always at the moment the meeting's own channel has it; that is not taken for
you, and the models don't hear it twice. The session page starts such a recording on the meeting's
sound alone where what is left stands above the room's own noise, and one recorded with headphones
on both channels ([The microphone](#the-microphone)). Headphones are better all the same: none of the others
reaches your microphone, and nothing of your voice is lost when you talk over somebody.

**Your name.** Settings › You › *Your name* is what your voice is called in the meetings you record
here; without one it is "You". The name goes with your voice wherever the session goes: the
transcript, the exports and the phone. Setting or changing it renames your voice in the meetings
recorded before as well, except where you named that voice yourself.

## The library

```
~/AudioCool Library/
  2026-09-22_15-05_a1b2c3d4e5f6/      start time (local) + session id, as the phone names backups
    session.json                      the session, with the best transcripts merged in
    recording-1.m4a                   audio exactly as the phone recorded it
    screen-1.mp4                      of an imported video: its picture, much reduced (see Who is who)
    slides/slide-1-<batch>-<n>.jpg    the slides found in that picture (see Slides)
    photo-<id>.jpg                    photos attached to notes (from phone backups)
    notes.md                          notes and transcript, readable without the app
    audiocool-desktop.json            desktop-only data (see below)
```

`audiocool-desktop.json` holds what the desktop owns: transcripts made on the desktop (per
recording, with the model that made them, the audio length and timings and, from the optional
Pandemonium model, who spoke each line and the model's limitations), corrections made in
the web UI, a title changed in the web UI, cached audio lengths, for a session made from an
imported audio or video file where its audio came from (`import`, below), and who is who: the
names given to voices and what was found out about them (`names` and `screen`,
[below](#who-is-who)), and the slides found in a recording's picture (`slides`,
[below](#slides)). The phone never writes it,
so when the phone sends a session again (or overwrites `session.json` in a shared folder), the
desktop's transcripts survive and are merged back in. `session.json` stays in the phone's format,
with each recording's `transcriptModel` saying which model made its transcript (the desktop's id
for desktop transcripts, whatever the phone sent otherwise), so a library folder can also go back
into the phone's backup folder.

A recording that arrives as a stream (the Record page, or any recorder using the
[streams](#streams-a-recording-sent-as-it-is-made) routes) is in the library from its first
moment, as a session the phone could have made while recording: `recording-N.aac` (ADTS AAC, the
form the phone records in, with all the channels it was sent; 96 kbps a channel) growing as the
audio arrives, synced to the disk about once a second, with no length yet. When the stream ends
the file becomes `recording-N.m4a` without being encoded again and the recording gets its
length. `audiocool-desktop.json` keeps what sent it under `streams`:
`"streams": {"<recording id>": {"id": "<stream id>", "format": "pcm_s16le", "sampleRate": 48000, "channels": 2, "source": "Browser microphone: USB Audio", "state": "ended", "startedAt": 1790000000000, "endedAt": 1790000360000, "closed": "ended"}}`
(`state` is `live` while it runs; `closed` says what ended it: `ended` by its sender, or `idle`
after ten minutes without one). The text made while it streams is kept as the recording's
transcript, marked `"live": true`, until the transcription job's replaces it. A meeting recorded
on the Record page also says what its channels are, `"channelRoles": ["recorder", "meeting"]`,
and, once its jobs have measured it, how far apart they are in time, `"lag": {"ms": 480, "copied":
0.9, "bytes": 2883584}` (`ms` is `null` where the microphone holds no copy of the meeting's
sound; `copied` is how much of the meeting is on the microphone, a share from 0 to 1, which says
what the session page starts on, and is missing where it couldn't be measured or was measured
before it was kept; `bytes` is the size of the audio it was measured on: see [The microphone](#the-microphone)). The pictures of
its screen wait beside the audio in `screen-N.frames` as they arrive, until the job that reads
the screen makes them into `screen-N.mp4`.

An `audiocool-desktop.json` that can't be read is never replaced by an empty one. While reading
it fails (a network folder that has dropped out, say), the session is left out of the library
and nothing is written to its folder, until the file can be read again. One whose content is
damaged is kept as `audiocool-desktop.json.bad` and a new one is started.

The app's newer fields are understood: a note's `photo` (a JPEG in the session folder; the web UI
shows it), `photoText` (text read from the photo; searched, as on the phone) and the session's
`thumbnail` (shown in the library). The photo files arrive with imported backups, when the library
is the backup folder itself, or through an optional extension of the upload API (below); the
app's current desktop sync sends recordings only.

**Import** (web UI, by drag and drop or by a path on this computer; audio and video also through
the API):

- **Any audio or video file** becomes a session in the phone's format, as if the phone had made
  the recording: one recording and no notes, titled with the file's name, dated by the creation
  time in the file (or else the file's modification time). The audio is changed as little as
  possible:

  | The file | Stored as |
  |---|---|
  | AAC in MP4/M4A (Windows Sound Recorder, phones, most recorders) | `recording-1.m4a`, the file byte for byte |
  | AAC in another container, e.g. the audio track of a video (mp4 with a picture, mkv, mov, ts) | `recording-1.m4a`: the audio stream copied, not encoded again |
  | A bare ADTS `.aac` | `recording-1.aac`, as it is |
  | Anything else PyAV decodes (wav, mp3, flac, ogg/opus, webm, aiff…) | `recording-1.m4a`: encoded to AAC at 96 kbps per channel, at the source's sample rate (the next AAC rate up if it has none; 48 kHz at most) |

  The channels are kept (more than two are mixed down to stereo), because telling speakers apart
  works better with both; recognition still gets a mono mix. Of a video the audio is kept (its
  first audio track) and, beside it, a much reduced copy of the picture, `screen-1.mp4`, from
  which a meeting's speakers are read ([Who is who](#who-is-who); it can be switched off in
  Settings). `audiocool-desktop.json` records the import:
  `"import": {"name": "Standup.wav", "sha256": "…", "size": 34560044, "stored": "encoded", "channels": 2, "sampleRate": 48000, "source": {"container": "wav", "codec": "pcm_s16le", "channels": 2, "sampleRate": 48000}, "importedAt": 1790000000000}`,
  where `stored` is `copied`, `remuxed` or `encoded`, and `channels`/`sampleRate` describe the
  recording as stored. Importing the same file again (same SHA-256) gives the session it made the
  first time, not a second one. A new session is transcribed with the default model unless you
  turn that off.
- **A phone backup folder** (or one session folder) by path, e.g.
  `/mnt/c/Users/you/Documents/AudioCool Backup`, or a zip of it by drag and drop or by path. The
  newer copy of each session wins (by `updatedAt`): audio and photos the library lacks are always
  copied, and ones it has at a different size are replaced only when the imported copy is newer.
  Desktop transcripts are kept. Or set the library folder (Settings) to the backup folder itself.

## Models

The [Open ASR Leaderboard](https://huggingface.co/spaces/hf-audio/open_asr_leaderboard)
is useful context, but its datasets and scores change. Benchmark rankings do not establish the
best model for a particular recording: distant microphones, muffled speech and technical names
need direct comparison and listening. Qwen3-ASR is the default; Parakeet offers faster recognition
with native word timing. A completed job does not guarantee complete or accurate recognition.
What was tried, on which open data, how it was scored and who or what checked each figure is in
[docs/EVALUATION.md](../docs/EVALUATION.md).

| Id | Model | Use | Runs on |
|---|---|---|---|
| `qwen3-asr-1.7b` (default) | [Qwen3-ASR 1.7B](https://huggingface.co/Qwen/Qwen3-ASR-1.7B-hf) + [Qwen3-ForcedAligner 0.6B](https://huggingface.co/Qwen/Qwen3-ForcedAligner-0.6B-hf) | Punctuated text and forced word alignment | GPU (bf16), else CPU |
| `parakeet-tdt-0.6b-v3` | [NVIDIA Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) | Fast recognition and native word timing | GPU (bf16), else CPU |
| `parakeet-tdt-0.6b-v3-cpu` | the same Parakeet | Keeps the GPU free; the default when there's no GPU | CPU (fp32) |
| `hybrid` (optional) | [Cohere Transcribe 2.0](https://huggingface.co/CohereLabs/cohere-transcribe-2.0) + [SE-DiCoW](https://huggingface.co/BUT-FIT/SE-DiCoW) + [Nemotron 3 Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization), and the Qwen3 forced aligner | Meetings: punctuated text with speaker labels, lowercase without punctuation where people talk at once. Only there once [set up](#the-hybrid) | GPU only (bf16), in three environments of its own |
| `pandemonium` (optional) | [Pandemonium](https://huggingface.co/BUT-FIT/Pandemonium) + [Nemotron 3 Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization) | Meetings: each speaker transcribed separately, with speaker labels; lowercase text without punctuation. Only there once [set up](#speaker-by-speaker-optional) | GPU only (bf16), in its own environment |

The first three run through Hugging Face Transformers 5.18 (no NeMo, no system ffmpeg). Qwen3-ASR
writes punctuated, cased text but no times, so the Qwen3 forced aligner places every word (80 ms
resolution); Parakeet's transducer gives token times itself.

**What is offered.** The server offers only the models that are there to run: `/api/v1/ping`,
the web UI's model pickers and Settings list those and no others, so that nobody picks a model
the server would first have to download, or can't have at all.

- **On a models volume** (in a container or a cluster: `$HF_HOME` is the volume's `huggingface/`
  folder, with the volume's manifest, `audiocool-models.json`, beside it; [In a
  container](#in-a-container)), the models whose every repository the manifest lists as a speech
  model the volume was filled with. A volume with Qwen3-ASR and its aligner and without Parakeet
  offers Qwen3-ASR and neither Parakeet. A part's repositories don't count: they are at the
  revisions the server pins for what loads them, and a speech model is loaded by its name, so
  the hybrid engine's copy of the aligner doesn't make Qwen3-ASR there without the aligner as a
  speech model too. Such a server never downloads a model.
- **On a computer of its own**, the models whose files are in its model cache
  (`desktop/.cache/huggingface`, or `$HF_HOME`), however they got there, and its default model,
  which it downloads as it starts (with `--no-prefetch`, at its first transcription). So a fresh
  install offers its default model alone, Qwen3-ASR where there is a GPU and the CPU Parakeet where
  there isn't, and another once its files are in the cache. With `HF_HUB_OFFLINE=1` it downloads
  nothing, and offers only what its cache holds.
- **An optional engine with environments of its own** (Pandemonium, the hybrid engine) is offered
  wherever those environments are set up, as before: its workers fetch their own models on first
  use, and in a cluster its environments are on the volume only with its part.

The default model is one of those offered, while any is: the one chosen in Settings, if it is
offered, else the first that runs on the GPU where there is one, on the CPU where there isn't. A
model that tells speakers apart (the hybrid engine, Pandemonium) is the default only if it is
chosen, or nothing else is offered. A model that isn't offered can still be named through the API:
the single-user app downloads it for that job, as it did; on a server people sign in to only an
admin's asking lets it be fetched ([Each person's space](#each-persons-space)). A server that
downloads no model (on a models volume, or offline) refuses it to anybody, with a 400 that says it
isn't on the server, in `transcribe` and in Settings alike; a default chosen before it was taken
off gives way to the first offered, and a job queued for it then ends with that error. Where
nothing is offered (a volume filled without a speech model), a default is still named, which isn't
there: a transcription asked for without a model is refused the same way, and saving Settings
leaves the default as it was. To add one to a single-user install, make it the default
(`"defaultModel"` in `config.json`, say `"parakeet-tdt-0.6b-v3"`) and start the server again: it
is downloaded as the server starts, and offered from then on, whichever model is the default.

**Pipeline.** PyAV (bundled FFmpeg) decodes the AAC (ADTS or MP4) to 16 kHz mono (a stereo
recording is mixed down here; the stored file keeps its channels) → Silero VAD
finds speech in chronological order, preserving its recurrent state across the whole recording
→ speech is cut at pauses into chunks of up to 30 s (60 s for Qwen3-ASR; speech that runs longer
is cut at its quietest moment) → batches of chunks go through the model →
word times → hesitation sounds ("uh", "um") are dropped → words are grouped into lines: sentences,
split at the best pause or comma when longer than about 12–20 s, and short ones merged with a
neighbour (lines are at most 20 s and at least 2 s unless a short phrase stands alone between long
pauses; the median is 4–6 s on talks). Start and end times come from the first and last word, so
clicking a line starts right where it was said.

**Glossary.** A `"glossary"` in `config.json`, a string of names and terms such as
`"Ada Lovelace, Kestrel, R&D"`, is given to Qwen3-ASR as context so that it spells them your way.
A chunk whose text only recites the glossary is recognized again without it. On the single-user
app there is no field for it in the web UI yet; on a server people sign in to, each person sets
their own on their Settings page ([Each person's space](#each-persons-space)). Parakeet doesn't
use it.

**Review and timing.** New desktop transcripts store coverage diagnostics and alignment fallback
intervals in `audiocool-desktop.json`. The web UI flags long untranscribed intervals with audible
signal and lets you jump to them. Signal can be background noise; a warning is a request to
listen, not proof that speech was missed. Short omissions and recognition errors can still pass
these checks. If forced alignment fails, approximate word timing is explicitly flagged.
Word offsets (`w`, milliseconds relative to the line start) survive saving, syncing and backup
export/import. Editing a line removes its old word offsets because they no longer match its text.
Word ends (`we`) preserve pauses between words. Speech detection is set for
accuracy, not speed: a threshold of 0.02 (0.01 to leave speech), two seconds of silence before a
stretch ends and half a second of padding, with the detector's version and settings stored with
each result. On twelve AMI meetings recorded by a single distant microphone, these settings and
the longer chunks gave Qwen3-ASR a word error of 19.35% against 20.03% with the earlier ones.
Severely muffled speech can still be skipped. Review warnings
cover audible gaps of at least 15 seconds; they are not a check of every recognized word. A job
that finds no speech at all leaves a transcript the recording already has (the phone's, or an
earlier one made here) in place, and the job list says so.

**GPU and fallback.** Only one model is loaded at a time, and it's unloaded after 10 idle minutes;
cached GPU memory is handed back after every job. Where there are several GPUs, the model is
loaded on the one with the most free memory that has room for it ([A server whose GPUs are
shared](#hosting-it-on-a-server)); a server can be set to wait for room rather than load it on a
GPU without any (there, "Waiting for room instead"). If the GPU runs out of memory (say another
program holds most of it), the batch is halved and retried, down to one chunk at a time; if CUDA
still fails (or the driver errors), the job is retried on the CPU and the job list says so.
Without CUDA, the CPU Parakeet is the default.

**Live text.** While a recording streams in, the words that show are written by the default
model, the best one there is: Qwen3-ASR 1.7B where there is a GPU. It is the very model, loaded
once, that transcribes the recording afterwards, so nothing is loaded twice and the live words
come from the model the saved transcript will come from. Live lines need no word timing, so
Qwen3-ASR's aligner is left out of it. `"liveModel"` in `config.json` (Settings › Transcription ›
Live text while recording) names another model for it; unset, it is the default model. Without a GPU the
best model can't keep up with speech (Qwen3-ASR on a CPU runs at about real time), so live text
is then the CPU Parakeet whatever is set, which there is the default model anyway.

Each stream has a speech detector of its own (Silero, its recurrent state kept for as long as
the stream runs), which finds phrases by the rules of the phone's live transcription: a phrase
starts after a quarter of a second of speech, ends after half a second of silence, and is cut at
its quietest moment if it runs past 12 s. The phrase that is open is recognized again once a
second more of it has arrived, which gives the tail that may still change; a phrase that has
ended is recognized a last time and settled as a line. If recognizing takes longer than that
second, the updates come less often; no faster, weaker model takes over. All streams' phrases go
to the model in one batch. The settled lines are saved every few seconds as the recording's
transcript, marked as live text, so anyone looking at the session sees them. What the detector
makes of each window also says when most of a recording's sound for the last minute hasn't
sounded like speech, which the Record page then says ([When most of the sound isn't
speech](#recording-a-meeting)).

Live text is a preview and nothing depends on it. If the model can't be loaded or fails, the
recording goes on without it. When the recording ends, the ordinary job transcribes all of it
again with the default model, with its words timed, and that replaces the live text.
Transcription jobs wait while any recording is streaming in, as they do on the phone while it
records. A job that is already running goes on, and live text starts when it has finished,
since the two use one loaded model. (On a server that people sign in to, only the jobs of the
person recording wait: "Jobs and recordings", above.)

How far behind the live text runs has been measured on a CPU only (a Ryzen 5 220 laptop, six
PyTorch threads, no GPU, so with the CPU Parakeet), by sending the 11 s test clip through the
streams API at the speed it was recorded (`tools/live_lag.py`): the server's own figure with each
answer had a median of 1.0 s and a worst case of 1.8 s; the first words of a phrase showed 1.8 s
after the phrase began, and a line was settled 1.4 s after its last word (1.6 s at worst). The
words of the live text were the same as the transcript's; the punctuation differed, because each
phrase is recognized by itself. **Live text from Qwen3-ASR on a GPU has been measured only in a
cluster**, by `tools/two_people_check.py`, with the clip again and again: a median of 1.0 to 1.3 s
([docs/EVALUATION.md](../docs/evaluation/speech-recognition.md#live-text)). `tools/live_lag.py --url … --token …`
measures a running server.

### Measured speed and accuracy

The measurements below are historical, from before the October 2026 detector-state fix and
coverage checks. They are not performance or accuracy measurements of the current pipeline.

RTX 5090 Laptop GPU (24 GB), Core Ultra 9 275HX, PyTorch 2.8 (CUDA 12.8). Three TED talks from the
TED-LIUM long-form test set (59.8 min in total), re-encoded the way the phone records (AAC in
MP4, mono, 44.1 kHz, 96 kbps), so times include decoding the phone file and VAD. Model loading
(3–7 s, once) is excluded. WER uses simple normalization (lowercase, punctuation stripped), as
asked; the second WER column uses Whisper's English normalizer (what the leaderboard uses), which
also reconciles numbers ("1900s" vs "nineteen hundreds", "CO2" vs "co two"), the bulk of the
"errors" under simple normalization.

| Model | Talk | Length | WER (simple) | WER (Whisper norm.) | Time | Speed |
|---|---|---|---|---|---|---|
| Qwen3-ASR 1.7B (GPU) | Aimee Mullins | 20.8 min | 3.24 % | 2.02 % | 11.1 s | 113x real time |
| | Bill Gates | 25.1 min | 4.97 % | 2.43 % | 14.9 s | 101x |
| | Dan Barber | 13.9 min | 5.16 % | 2.61 % | 12.0 s | 69x |
| | **all three** | 59.8 min | **4.50 %** | **2.35 %** | 38.0 s | **94x** (RTF 0.011) |
| Parakeet TDT 0.6B v3 (GPU) | Aimee Mullins | 20.8 min | 4.04 % | 2.42 % | 3.3 s | 381x |
| | Bill Gates | 25.1 min | 5.57 % | 2.86 % | 3.4 s | 443x |
| | Dan Barber | 13.9 min | 7.18 % | 3.02 % | 1.8 s | 467x |
| | **all three** | 59.8 min | **5.51 %** | **2.77 %** | 8.5 s | **424x** (RTF 0.0024) |
| Parakeet TDT 0.6B v3 (CPU, 24 threads) | Aimee Mullins | 20.8 min | 4.04 % | 2.42 % | 30.4 s | 41x (RTF 0.024) |

**Timing.** Against a recording with known speech boundaries (21 LibriSpeech utterances joined
with pauses), the first word of each utterance starts within a median of 20 ms of the speech
onset (Qwen3 aligner: −20 ms, Parakeet: +7 ms) and the last word ends within a median of 42/21 ms
of the offset; 90 % are within 0.4 s. (In the web UI a clicked line plays
from 150 ms before its start so the first word is heard whole; the stored times are exact.)

So an hour-long lecture takes about 40 s with Qwen3-ASR, under 10 s with Parakeet on the GPU and
about 1.5 min on the CPU. End to end through the phone API (`tools/fake_phone.py`), a 60-minute
recording (44 MB .m4a) uploaded in 0.3 s and its Qwen3-ASR job finished in 36 s including loading
the model, giving 583 lines. Peak GPU memory: 11.5 GB (Qwen3-ASR, batches of 24 × 30 s), 6.1 GB
(Parakeet). Qwen3-ASR also runs on the CPU (the fallback after a GPU failure), but only at about
real time (11 s clip in 9 s). Reproduce with `./run.sh benchmark --rows 0 1 2`
(`pip install whisper-normalizer` adds the second WER column).

### Speaker by speaker (optional)

Two optional models are for meetings, `hybrid` and `pandemonium`. An ordinary recognizer writes
one stream of words, so where two people talk at once it loses most of what the second one says.
Both are told who speaks when by
[Nemotron 3 Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization) (NVIDIA), keep
words said under another voice, and give every line its speaker. Qwen3-ASR stays the default.
Where both are set up, the hybrid is the one that tells the voices apart in other models'
transcripts ([Words by one model, voices by another](#words-by-one-model-voices-by-another)).

#### The hybrid

`hybrid` puts three models' work together.
[Cohere Transcribe 2.0](https://huggingface.co/CohereLabs/cohere-transcribe-2.0) (Cohere Labs)
writes the words, in Qwen3-ASR's place in the desktop's own pipeline: the same speech detection,
chunks of at most 30 s, English, verbatim (as spoken), greedy decoding, and the Qwen3 forced
aligner's word times. The diarizer says who speaks when, with the setting Pandemonium's engine
uses. [SE-DiCoW](https://huggingface.co/BUT-FIT/SE-DiCoW) (BUT Speech@FIT), a Whisper model that
is told where each speaker talks, writes every speaker separately, decoded as its publishers'
benchmark decodes it. The two transcripts are joined by four rules (`engines/hybrid_join.py`):

1. Two or more people are talking at once wherever the diarizer gives two or more speakers a
   probability of at least 0.5 in the same 10 ms frame; two such stretches less than 0.5 s
   apart are one.
2. Every SE-DiCoW segment that touches such a stretch is kept whole, as its speaker's, with its
   words spread over it by their length. SE-DiCoW's other segments are left out.
3. Cohere's words whose middle falls inside a kept segment are dropped. Each of the others goes
   to the speaker the diarizer finds likeliest over the word.
4. The words are put in the order they start.

Cohere Transcribe makes the fewest errors on words said alone of any model measured here, and
SE-DiCoW loses far fewer of those said under another voice, so each writes where it does better.
SE-DiCoW isn't run on a recording where nobody talks at once.

Where Pandemonium (below) is set up too, the hybrid runs it as well, last, and a fifth rule says
who spoke Cohere's words:

5. Each of Cohere's words is given the speaker Pandemonium hears saying it: of Pandemonium's
   words that meet the word's span widened by 0.5 s on each side, the nearest that is the same
   word (in lower case, letters, digits and apostrophes only, "okay" read as "ok"); if none is,
   the speaker whose words cover the most of that window; if Pandemonium has no word there, the
   diarizer's, as rule 3 gives it. Pandemonium's speakers are the diarizer's (it runs the same
   one, with the same setting), each taken to be the one most probable over its words.

Rule 5 changes no word, time or order, only speakers, and only of Cohere's words: on the twelve
held-out meetings below, 395 of Cohere's 38,699 (1.0 %). Its model's name then ends "+
Pandemonium". If Pandemonium fails on a recording (out of GPU memory, say), the transcript is
made by the first four rules, and `audiocool-desktop.json` keeps why with it
(`engineInfo.pandemoniumError`).

**Measured.** Word error on twelve AMI meetings recorded by one distant microphone (72,857
words) and on the headset mix of six of them (34,201 words), where every word of every speaker
counts, those said while someone else was talking included:

| | Distant microphone | Headset mix |
|---|---|---|
| Qwen3-ASR 1.7B (the default) | 19.35 % | 11.05 % |
| Cohere Transcribe 2.0 alone, in the same pipeline | 16.84 % | 11.30 % |
| Pandemonium + Nemotron 3 Diarization | 14.80 % | 9.66 % |
| the hybrid | 14.19 % | 8.60 % |
| the same, when a word given to the wrong speaker counts as an error | 17.70 % | 9.77 % |
| the hybrid as the desktop runs it | 14.18 % | 8.59 % |
| the same, when a word given to the wrong speaker counts as an error | 17.69 % | 9.75 % |
| the hybrid with rule 5, Pandemonium saying who spoke Cohere's words | 14.19 % | 8.60 % |
| the same, when a word given to the wrong speaker counts as an error | 17.50 % | 9.71 % |
| Pandemonium, when a word given to the wrong speaker counts as an error | 17.31 % | 10.41 % |

Of the hybrid's words said alone 9.5 % were wrong (Qwen3-ASR's 10.5 %), and of those said under
another voice 27.9 % (44.6 %). These are the figures of the evaluation that chose the join's
setting on four other meetings ([docs/EVALUATION.md](../docs/evaluation/speech-recognition.md#meetings-on-the-desktop)).
The desktop's engine, run on the same recordings one at a time as its jobs run them, differs
from it only in some of SE-DiCoW's words, because the evaluation decoded several recordings'
speakers together ([docs/EVALUATION.md](../docs/evaluation/speech-recognition.md#the-hybrid-as-the-app-runs-it)).
Rule 5 gave fewer words to the wrong speaker than the first four rules on 11 of the 12
meetings, 0.21 points fewer errors in all; it can't be told from Pandemonium alone here at
that, and Pandemonium gets more of the words wrong (14.80 %). On the four development meetings,
where its setting was chosen, Pandemonium alone gave the fewest words to the wrong speaker by
far (22.51 %, against 24.56 % with rule 5 and 25.02 % without it)
([docs/EVALUATION.md](../docs/evaluation/speech-recognition.md#pandemoniums-speakers-for-the-hybrid)).
On one RTX A5000 it took about 5 minutes for each hour of meeting, every model loaded
for each recording, and at most 11.3 GB of the GPU's memory, in the aligner. Pandemonium, where
it runs too, adds its own time: 53 s on the first four minutes of a meeting, most of it loading
its models, and 42 to 46 s on a meeting of 49.5 minutes
([docs/EVALUATION.md](../docs/evaluation/gpu.md#a-gpu-held-for-the-server)).

**Limitations.** As with Pandemonium (below), this list is shown where the model is chosen, above
every transcript it made and at the top of that transcript's exports, and kept with the transcript:

- Where two or more people talk at once the words are SE-DiCoW's, and so are those of each
  stretch of one person's speech around such a moment (in AMI's meetings, nearly half of all the
  words): lowercase, with no punctuation. Everywhere else they are Cohere Transcribe 2.0's, with
  capitals and punctuation.
- It takes no glossary: names and uncommon terms can't be spelled out for it, as they can for
  Qwen3-ASR.
- At most eight speakers. One person can be split into two or two merged into one, and the
  words of anyone it misses are given to someone else.
- Speaker labels are machine guesses, least reliable where people talk at once. Words spoken over
  someone else, and short interjections such as "yeah", are also the words it gets wrong most.
- English only.
- Its measured accuracy (14.18% word error on AMI's held-out meetings, against Qwen3-ASR's
  19.35%) may flatter it: SE-DiCoW and the diarizer were trained on other AMI meetings, so
  recordings from elsewhere may score worse.
- It needs an NVIDIA GPU with about 12 GB free, and three Python environments of its own (and
  Pandemonium's, where that is set up too, which it then runs as well). Each of its models has as
  long as the recording lasts, and ten minutes more, to do its part; one that takes longer is
  stopped, and the job fails, unless it is Pandemonium, without which the transcript is made.

The figures are from the evaluation above; the rest is from the models' cards, which say more,
or was measured on AMI. Of the 19,762 segments SE-DiCoW wrote in the desktop's run on AMI (22
recordings), one had a capital letter (an "I"), three an apostrophe, and none a full stop, comma
or question mark. Cohere Transcribe takes no prompt or list of terms, and
SE-DiCoW is given none. The diarizer's card says it handles up to eight speakers; a word it
heard nobody say goes to the speaker it finds likeliest. On the held-out meetings, words of a
short acknowledgement ("yeah", "okay", "right", up to three words) were wrong 40 % of the time,
other words said under another voice 24 % and the rest 6.5 % (deleted or replaced; insertions
aside). SE-DiCoW's card lists AMI among its training data, and the
diarizer was trained on AMI's training and development meetings. Cohere Transcribe is made for
14 languages, but SE-DiCoW's training data are English, and the hybrid asks both for English.

**Lines and speakers.** As Pandemonium's (below): each speaker's words are cut into lines
separately from the other speakers', so a line never mixes two people, and where people talk at
once their lines overlap in time. Cohere's words keep their capitals and punctuation, so a line
can change style in the middle. The words' times are the aligner's, and SE-DiCoW's are spread
over each of its segments by length. Voices are numbered in the order their lines start.

`audiocool-desktop.json` keeps a speaker turn for each line and the voices, as it does for
Pandemonium's transcripts, and, beside the transcript, what the diarizer heard (`turns`, in [In
the files](#in-the-files)): its own turns, `[start ms, end ms, voice]` in the order they start,
in the voices the lines have, two voices' turns that overlap kept as they are; and the stretches
where two or more people talk at once, `"overlaps": [[1200, 1500, [0, 1]], ...]` (start, end and
the voices speaking there). A voice can have turns and no lines. In the hybrid's own transcripts
those turns are what the places where somebody starts while somebody else is speaking are found
in ([Talking at once](#talking-at-once)); the voice library and the speaking times go by the
lines. Where another model wrote the words, the turns give its lines their speakers ([Words by
one model, voices by another](#words-by-one-model-voices-by-another)). Where the diarizer hears
nobody, no turns are kept, by the transcription or by a run for the turns alone, and every line
is one voice's.

**Setting it up.** `run.sh` doesn't install it. Its three models need three different versions of
PyTorch and Transformers, none of them the desktop's, so each gets an environment of its own and
the desktop runs a worker there (`audiocool_desktop/engines/hybrid_worker.py`) as a separate
process, for each part of each recording in turn; the aligner runs in the desktop's own process,
once Cohere's worker has ended:

```sh
cd desktop
tools/setup_hybrid.sh        # into desktop/.cache/hybrid, or name another folder
```

That makes three Python 3.12 environments, each installed from a lock that gives every package's
file with its SHA-256 (pip's `--require-hashes`, as the models volume installs them): `nemo` for
the diarizer (6 GB, Pandemonium's packages, `docker/requirements-pandemonium.lock`), `sedicow`
(3.4 GB, the 108 packages of `tools/sedicow-requirements.txt`: those BUT run SE-DiCoW with, at
their versions, with PyTorch 2.13 for CUDA 13.0) and `cohere` (6.5 GB, the 55 of
`tools/cohere-requirements.txt`: Transformers 5.27.1 and PyTorch 2.8 for CUDA 12.8). These are
the hybrid's only packages; the desktop's own environment gets none. It fetches TS-ASR-Whisper,
BUT's code that runs SE-DiCoW, at a fixed commit, with BUT's patch and decoding settings, each
checked by its SHA-256, and downloads the four models (10.8 GB, fixed revisions) into the model
cache. The workers download nothing: they run offline, every library in them told so before it
is loaded, and one whose model files aren't in the cache says so (running the script again
fetches them). They check every model file's SHA-256 each time they load it, load the models
from those files and nothing else, and load checkpoints as data only. It needs curl, patch, a C++
compiler (meeteval, which SE-DiCoW's code imports, is built from source) and uv or Python 3.12,
on Linux with an NVIDIA driver recent enough for CUDA 13 (it was run with 595, and has not been
tried under WSL). Then add the three lines the script prints to `config.json`,
`"nemotronPython"`, `"seDicowPython"` and `"coherePython"`, or set `$AUDIOCOOL_NEMOTRON_PYTHON`,
`$AUDIOCOOL_SE_DICOW_PYTHON` and `$AUDIOCOOL_COHERE_PYTHON` for one run, and start the desktop
again. It is on offer only when all three are set and there: then it is in `/api/v1/ping`, in
the model picker and in Settings, and it is the default only if you make it so. With
`"pandemoniumPython"` set too ([Pandemonium](#pandemonium), `tools/setup_pandemonium.sh`), the
hybrid runs Pandemonium as well, for rule 5, and Pandemonium is on offer by itself too. If the
GPU runs out of memory the job fails and says so: this model isn't retried on the CPU. Using
the models means taking on their licences, Apache-2.0 for Cohere Transcribe, SE-DiCoW and the
aligner, and the OpenMDW License Agreement 1.1 for the diarizer (see [NOTICE](../NOTICE)).

**On a GPU it shares.** Each of its models lets go of the GPU when it is done, and another
program may take the GPU before the next one is loaded. On a server set to wait for room
("Waiting for room instead", under [Hosting it on a server](#hosting-it-on-a-server)), each of
the three models and the aligner waits, before it is loaded, until the GPU has room for it
(about 7.5 GB for SE-DiCoW and for Cohere Transcribe, 12 GB for the aligner, and for the
diarizer 1.5 GB and 1 MB for each second of the recording, 5 GB for an hour; Pandemonium, where
the hybrid runs it, 12 GB). The job says what it waits for, and waits where it is: put off, it
would have to do its first parts again. A run for the turns alone looks only for the room the
diarizer needs. While it transcribes a
recording, on any server, the summary model keeps off that GPU: a phone's reply goes to another
GPU with room, or is asked again shortly. On a server that holds the GPU ("Holding a GPU", under
[Hosting it on a server](#hosting-it-on-a-server)), each model is given its room from the hold as
it starts, and the hold takes it back as it ends.

#### Pandemonium

`pandemonium` is for meetings. An ordinary recognizer writes one stream of words, so where two
people talk at once it loses most of what the second one says.
[Pandemonium](https://huggingface.co/BUT-FIT/Pandemonium) (BUT Speech@FIT) is told who speaks when by
[Nemotron 3 Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization) (NVIDIA) and
transcribes every speaker separately, all of them in one pass over the whole recording. That keeps
words said under another voice, and each line comes with its speaker. Qwen3-ASR stays the default.

**Measured.** Word error on twelve AMI meetings recorded by one distant microphone (72,857 words),
where every word of every speaker counts, those said while someone else was talking included:

| | Word error |
|---|---|
| Qwen3-ASR 1.7B (the default) | 19.35 % |
| Pandemonium + Nemotron 3 Diarization | 14.8 % |
| the same, when a word given to the wrong speaker counts as an error | 17.3 % |

The difference is in overlapped speech. Of the words said while someone else was talking,
Pandemonium got 26.4 % wrong and Qwen3-ASR 44.6 %; of the words said alone, 10.8 % and 10.5 %.
The method, the other systems tried and who checked the figures are in
[docs/EVALUATION.md](../docs/evaluation/speech-recognition.md#meetings-on-the-desktop). The worker is started and
the models are loaded for every recording, so a job takes longer than the transcribing itself.
How long, and how much GPU memory, has been measured on open data only for one two-minute excerpt
of an AMI meeting, in a cluster: its job took 32 to 66 s, with the GPU at most 5.5 GB in use,
other programs' memory included
([docs/EVALUATION.md](../docs/evaluation/gpu.md#speaker-by-speaker-and-summaries-in-a-cluster)).

**Limitations.** This list is shown where the model is chosen, above every transcript it made and
at the top of that transcript's Markdown and plain-text exports, and it is kept with the transcript:

- The text is lowercase, with no punctuation.
- It takes no glossary: names and uncommon terms can't be spelled out for it, as they can for
  Qwen3-ASR.
- At most eight speakers. One person can be split into two or two merged into one, and anyone it
  misses is left out of the transcript.
- Speaker labels are machine guesses, least reliable where people talk at once. Words spoken over
  someone else, and short interjections such as "yeah", are also the words it gets wrong most.
- English only.
- Its measured accuracy (14.8% word error on AMI test meetings, against Qwen3-ASR's 19.35%) may
  flatter it: it was trained on other AMI meetings, so recordings from elsewhere may score worse.
- It is made for several people talking. One person speaking, as in a lecture, is transcribed
  better by Qwen3-ASR or Parakeet.
- It needs an NVIDIA GPU with about 12 GB free for an hour-long recording, more for a longer
  one, and its own Python environment.

The figures in it are from the evaluation above; the rest is from the two models' cards, which
say more. The last stage of Pandemonium's training used the training meetings of AMI and
NOTSOFAR-1 (the diarizer was trained on them too), and its publishers report 12 to 24 % (cpWER,
with this diarizer) on four collections it wasn't trained on, against 16 and 18 % on the test
meetings of those two. Its decoding sometimes drops letters inside a word, and on single
speakers its publishers measured 9.9 % where Parakeet has 6.8 %. The diarizer got the number of
speakers right in 14 of the 16 AMI test meetings, and may do worse on very long recordings, in
noise and in reverberant rooms. Neither was tried here on a recording much longer than an hour.

**Lines and speakers.** Each speaker's words are cut into lines by the rules above (a new line
after a pause of 1.5 s, lines of at most 20 s), separately from the other speakers, so a line
never mixes two people. The lines are listed in the order they start; where people talk at once
their lines overlap in time, and one that starts while another is still going comes after it. The
text is stored as the model writes it, less the hesitation sounds that are dropped for every
model. A "word" that seems to last more than 2 s (two fragments the model joined) is taken to end
2 s after it starts. Voices are numbered in the order they are first heard: "Speaker 1",
"Speaker 2", until they have names ([Who is who](#who-is-who)).

`audiocool-desktop.json` keeps, with the transcript, a speaker turn for each line in the same
order (`"speakers": [[400, 2640, 1000], ...]`: start, end and voice id) and the voices heard
(`"voices": [{"id": 1000}, {"id": 1001}]`). Both are merged into `session.json` in the shapes the
app uses for its own "who said what": `speakers` on the recording, in place of the phone's for
that recording, and `voices` on the session, after the phone's own. Like the transcript they
belong to the desktop: the phone sending the session again doesn't remove them, and they go when
another model's transcript replaces this one. A name the phone sends for one of these voices is
kept and shown, unless you gave the voice one here. The desktop's voice ids start at 1000 and
skip any id the session already uses, so they never meet the phone's, which count from 0.

**Setting it up.** `run.sh` doesn't install it. Pandemonium needs NeMo at a development commit and
PyTorch 2.14, which the desktop's own environment can't hold, so it gets an environment of its
own and the desktop runs a worker there (`audiocool_desktop/engines/pandemonium_worker.py`) as a
separate process for each recording:

```sh
cd desktop
tools/setup_pandemonium.sh        # into desktop/.cache/pandemonium, or name another folder
```

That makes a Python 3.12 environment (6 GB, every package pinned in
`tools/pandemonium-requirements.txt`), fetches Pandemonium's inference code at a fixed commit and
downloads the two models (3 GB, fixed revisions) into the model cache; the worker checks their
SHA-256 every time it loads them, and loads checkpoints as data only. It needs git, and uv or
Python 3.12, on Linux with an NVIDIA driver recent enough for CUDA 13 (it was run with 595, and
has not been tried under WSL). Then tell the desktop where that environment's Python is and
start it again: add the line the script prints to `config.json`,
`"pandemoniumPython": "/…/desktop/.cache/pandemonium/venv/bin/python"`, or set
`$AUDIOCOOL_PANDEMONIUM_PYTHON` for one run. The model is then in `/api/v1/ping`, in the model
picker and in Settings. Without the setting, or when that file isn't there, it is not; and it is
the default only if you make it so in Settings. If the GPU runs out of memory the job fails and
says so: this model isn't retried on the CPU. Using the models means taking on their licences,
CC-BY-4.0 and the OpenMDW License Agreement 1.1 (see [NOTICE](../NOTICE)).

In the container image, and so in a cluster, the models volume carries the same environment
instead, made with the image's Python from a lock of the same pins (its `pandemonium` part:
[In a container](#in-a-container), and deploy/helm/audiocool/README.md, "Speaker by speaker").

## Who is who

A transcript that tells speakers apart has voices, "Speaker 1" and "Speaker 2" until somebody
says who they are. A voice's name can come from:

| Source | What it is | Is it applied? |
|---|---|---|
| You | A name typed on the session page, or a suggestion accepted there | Always |
| The phone | A name the phone has for the voice (given in the app) | When you gave none here |
| The microphone | In a meeting recorded on the Record page, the voice on your microphone and not in the meeting's sound is you: "Your name" in Settings, or "You" | When it is clear and no other voice is on the microphone too ([The microphone](#the-microphone)); the strongest of the machines |
| The screen | The name on the tile a meeting app marked as speaking while the voice spoke | When it is clear, the tile has that one voice (a tile with several is a [room](#rooms)), and the voice library doesn't say somebody else |
| The voice library | A person whose remembered voice the voice sounds like | When it is clear, the person is known in the band the voice was heard in ([The voice library](#the-voice-library)), and the screen doesn't say somebody else |
| What was said | A name said aloud around the voice's turns | Never; it would only suggest. Not built yet: the resolver has its place |

The screen and the voice library are peers: the screen is direct evidence about this meeting, a
voiceprint is evidence from an earlier one. When one of them is clear and the other agrees or
has nothing to say, the name is applied (with both marks when both say it). When they name
different people, neither name is applied, however sure each is, and the page shows both as a
disagreement for you to settle. The microphone stands above both: when it is clear its name is
applied whatever they say, and one that says somebody else is shown as disagreeing; when it is
not clear, it holds them back from naming the voice somebody else, as they hold each other back.
Whatever is not applied is a suggestion: accept it (it is then a name you gave) or reject it (it
is not offered for that voice again). A wrong name is worse than no name, so every rule leans
towards leaving a voice "Speaker 2".

**On the session page** the Speakers card lists the voices: each with its name, a small mark
when a machine gave it (a microphone, a screen, a wave, or several) with the reason in words, how long it spoke,
its suggestions with Accept and "Not …", and for the screen a few moments as cropped frames (click
one to hear it). Clicking a speaker's label in the transcript, or Name/Rename, opens a field:
type a name or pick one already known (the people of the voice library and every name used in
the library). Giving two voices the same name makes them one person: one colour on the page, and
the exports say the speaker only where the person changes. Clear takes your name back. The
exports use the names in use, and say which of them no person has confirmed:
`_Speaker names not confirmed by a person: Ada Lovelace (from the screen)._`

**Names you give** are the desktop's. They are kept in `audiocool-desktop.json` and merged into
the session's `voices`, so the phone's shapes and every export carry them, and they stay when
the phone sends the session again. Transcribing a recording again keeps them: a name goes to
the voice of the new transcript that speaks at least four fifths of what the named voice spoke
(and the other way round), which for the same model is the same voice, and is dropped when no
voice is that one any more. As with a title, the phone has the last word if it speaks later:
the sidecar remembers what the phone called the voice when you named it, and a different name
from the phone after that replaces yours.

### Who said a line

A machine can put two people under one voice, or one line under the wrong one. A line's menu
in the transcript ("Somebody else said this") gives it to somebody else: one of the meeting's
speakers, a person of the voice library, a name typed in, or a new speaker nobody has named; for
that line, or from it to the end of its turn. A name typed in, or a person, goes to the voice of
this recording that a person has given that name (or that person), or else to a new voice given
it: a name only a machine gave a voice (the screen's, say) is not taken for it. Only those lines
change: nothing goes looking for others like them, and a line that overlaps one of them in time
(two people talking at once) is another line. The turn says "corrected", and the line's menu
offers it back to whom the machine had ("Give it back"), with the rest of its turn where you
gave that too; giving a line to the machine's own voice for it gives it back. It can't be done
where the phone told the speakers apart (its turns follow its own reading of the audio, and the
desktop leaves them be); transcribed here, the recording's lines can be given to anybody. A
transcript of the phone's with no speakers is held as the desktop's copy while lines of it are
given to somebody else; with the last of them given back the copy goes, its words not corrected,
and the transcript and any speakers the phone tells apart later are the phone's again.

What you said is your word, and outranks the machines. It is kept with the transcript in
`audiocool-desktop.json` (`corrections`), apart from the speaker turns the machine found: those
stay as they were, and the session's turns are theirs with your lines laid over them. So:

- **Reading the screen again, matching voices again, naming a voice**: the lines stay as you said.
- **A corrected line is evidence like any other**: the figures, the screen's and the
  microphone's evidence (measured again at once) and the voice library's matching (queued again)
  go by the turns as they are after it. Nothing else is queued: as when a line's words are
  corrected, the summary isn't written again by itself, and says it was made from another
  transcript until it is.
- **The voices told apart afresh** (Tell them apart again) numbers them anew. A line you gave to
  a voice that is heard again (as names are carried, four fifths of its speech the same) stays
  with that voice. One you gave to a name typed in or a person stays theirs: if their voice isn't
  heard again, the line goes to the voice a person has since given that name, or to a new voice
  given it; so does one given to a voice you named that isn't heard again. One given to a new
  speaker stays with that speaker. A line given to a voice nobody named that isn't heard again
  goes back to whoever the model hears. Where the new speakers cut a line in two, both pieces
  are what you said of it. The page says so before it starts.
- **Transcribing again** keeps what you said of a line that comes out again with the same times
  and the same words; the rest goes, as corrected words do, and the page says so first.
- **A voice that goes**: a line given to a voice the session no longer has (one of a recording
  the phone has since dropped, or whose audio was replaced by other audio) has the machine's
  voice again while it lacks it.

The phone gets the turns as you left them, one for each line that is somebody's, in its usual
shapes; every turn names one of the session's voices. A number a correction made for a new
speaker is never used again in that session, for anything kept about that voice (what matching
found of it, a summary's owners) is about that speaker alone. What a person typed for a line is
kept with the line as well as with its voice, so that a name survives being read and written by
a version from before this: such a version shows and sends the machine's speakers, and drops the
names of the voices corrections made, which come back from the lines when this version reads the
file again (what the screen and the voice library found of the recording, measured against the
corrected turns, is dropped by it too, and found again when who is who is worked out again).

### Words by one model, voices by another

Qwen3-ASR's text has capitals, punctuation and the glossary's terms, and doesn't say who spoke.
The optional speaker engine ([Speaker by speaker](#speaker-by-speaker-optional)) tells the voices
apart and writes lowercase text without punctuation (Pandemonium all of it, the hybrid where
people talk at once). So when that engine is set up, a recording gets both: the default model's
transcript, and then the engine run on the same audio for its speaker turns alone, a job of its
own ("Telling voices apart") that is queued by itself when a transcription ends. Of the hybrid
only the diarizer is run for it. That goes for any recording that a model which doesn't tell speakers apart
has just transcribed and that has no speaker turns, or only a screen's: an imported audio or
video file, what the phone sent, a recording made on the Record page. No picture is needed.

- **The words stay as they are.** Every word goes to the voice that was speaking for most of
  it (where two talk at once, to the one that went on speaking), or failing that to the voice
  whose turn is nearest, within a second. The lines are cut where the voice changes, so a line
  is one speaker's.
- **Words nobody was heard saying** (a word under the breath, a noise taken for one) are not a
  speaker. A line of them between two lines of one voice, each within two seconds of it, is
  that voice's. Any other has no speaker: no label in the transcript or the exports, no voice
  made for it, and "Not attributed" in the figures.
- **The voices are kept beside the transcript**, not in it (`turns` in the sidecar).
  Transcribing again with another model that writes words puts the new words onto the same
  voices without listening again, and their names stay.
- **Who they are** comes from the screen, where a meeting's was recorded, and otherwise from
  you and from the voice library.
- **Asking for it.** `POST /ui/api/sessions/{id}/speakers` runs the engine on the session's
  recordings (again, where it has run before) and answers 400 with the reason when there is
  nothing it can do. `who.tellVoices` in `GET /ui/api/sessions/{id}` says whether it can be
  done here and whether it has been: `{"possible", "done", "automatic", "recordings":
  {"<id>": {"possible", "done", "why"}}}`. It takes the recording's audio and a transcript
  made on the desktop by a model that doesn't tell speakers apart: a recording with only the
  phone's own transcript is transcribed here first, and a transcript Pandemonium or the hybrid
  wrote has its own speakers. `"autoTellVoices": false` in `config.json` (or `PUT /ui/api/settings`)
  stops the job being queued by itself; asking still works.
- **The phone** is told of transcriptions only, and takes its transcript when that job ends,
  which is before the lines are cut by voice.

How long the two jobs take, and how much of a transcript is left without a voice, has not
been measured on open data ([docs/EVALUATION.md](../docs/EVALUATION.md#what-is-not-measured)).

### The microphone

A meeting recorded on the Record page ([Recording a meeting](#recording-a-meeting)) knows whose
each channel is: the first is the microphone of the person recording, the second the meeting's
sound. A meeting app never sends anybody their own voice, so that person is heard on the
microphone and not in the meeting's sound. Everybody else is in the meeting's sound, and reaches
the microphone only as an echo of the loudspeakers or, for somebody in the same room who is in the
meeting on a laptop of their own, through the air. That makes the microphone the surest of the
machine sources, and its rule (`channels.py`) is this:

- **A moment** (a tenth of a second) **is the microphone's** when the microphone is at least
  12 dB above its own background, and at least 15 dB further above it than the meeting's sound is
  above its own. A channel's background is the level it stays above for all but the quietest
  twentieth of the recording, and no less than -70 dBFS: a fan behind the microphone or a hiss in
  the meeting counts as silence, and the two channels compare however loud each was captured.
- **A voice heard on both channels at once is not, by that alone, the person recording.** Where
  the meeting's sound is within 15 dB of the microphone's, the moment counts for nobody: an echo
  of the loudspeakers is always weaker on the microphone than in the meeting it echoes, somebody
  in the room comes through the meeting app at a speaking level as well, and you talking over
  somebody is both of you. Only where the meeting is quiet, or far quieter than the microphone,
  does a moment count for you.
- **A voice is the person recording** when at least four fifths of what it said alone (where
  anything is heard) is the microphone's, 10 s of it at least, and no other voice has 10 s or
  more of its own on the microphone. It is named by "Your name" in Settings, or "You", with the
  microphone's mark and the reason in words: "97% of what this voice said alone (8 min 12 s of
  8 min 27 s) was on the microphone of the person recording, and not in the meeting's sound."
  Short of that (at least half of what it said, and 3 s), or with a second voice on the
  microphone (somebody at it with you, or you heard as two voices), it is only suggested, for
  each such voice.
- **The screen leaves your words to the microphone.** Meeting apps are slow to move their mark,
  and you often answer somebody whose tile is still marked. So where the speakers are made from
  the screen alone, what is said on the microphone alone is a speaker of its own, whichever tile
  is marked; where a model heard the voices, those moments count for nobody in what the screen
  measures. Your own tile, marked while you speak, doesn't name you either: Settings does.

The two channels' levels are measured from the recording's audio when its speakers are first put
together, and kept in memory while its jobs come in. What
comes of them is kept as evidence (`microphone` in `names.evidence`, with the name it was
measured under, which changes with the setting) and found again when the speaker turns change.
Somebody else alone at your microphone while you say nothing would be taken for you.

**The two channels in step.** A browser can hand over a window's or a tab's sound at another
moment than the microphone's, so the echo of the meeting on your channel comes before or after
the meeting's own channel has the same sound. Mixed as they were recorded, every voice of the
meeting is there twice, a little apart: strange to listen to, and the models make of it broken
lines, too many changes of speaker and words lost. So the first job that needs a recording's sound
measures how far apart its two channels are (`channels.lag_ms`: a stretch of 30 s every minute,
the two channels slid against each other by up to 1.5 s with every pitch counting alike, and the
lag where three fifths of the stretches that fit agree to within 0.1 s, if, in step by it, your
channel is heard through at least half of what the meeting's is: two unrelated sounds can fit
each other by their edges, an echo is there all along). It keeps the lag with the recording
(`lag` under `streams`, above). Then:

- **What the models hear** (the transcript, telling voices apart, the voice library) is one
  track: the meeting's channel as it is, and your channel moved into step and only where it is you
  (`channels.own_voice`), heard and at least 10 dB louder than the echo to be expected there. That
  is the meeting's sound around the moment, fading by 6 dB a tenth of a second after it as in a
  room, made as much louder or quieter as the meeting's sound is on your channel where both are
  heard. Dips between your words and their rise and fall go with them. So an answer given at once
  keeps its start, and talking over somebody is kept where you are that much louder than their
  echo, and lost where you aren't.
- **The microphone's rule above** is taken with your channel in step.
- **The session page's player** offers *Both, in step*, *The meeting*, *The microphone* (each
  in both ears), and *As recorded* (one channel in each ear). A person listening hears what a
  model reads past: even in step, both together have everything your microphone picked up of the
  meeting twice, as the sound of loudspeakers reaches it by more than one way, and somebody beside
  you who is in the meeting on a device of their own reaches the meeting's sound by another delay
  than the lag. So a recording starts on *Both, in step* only where your microphone has nothing
  of the meeting (headphones, or a microphone that was silent), and on *The meeting* where it has
  and wherever that isn't known. That is measured with the lag, from the same levels, and kept
  beside it (`copied` in `lag`): of the moments the meeting's channel is heard, the share at which
  your channel is 6 dB or more above its background, at whatever offset of up to 1.5 s gives the
  most. A lag found, or half of those moments or more, and your microphone has the meeting too
  (`channels.mic_has_meeting`; the page is told it as `micHasMeeting`). What echo cancellation
  leaves on your channel counts where it stands above the room's own noise, however much fainter
  than the meeting it is. A recording measured before the share was kept, or whose share couldn't be
  measured, starts on *The meeting* until a job adds it. What a recording starts on is settled
  when it is first played on a visit to its page: a measurement that comes in while it plays takes
  effect the next time the page is opened, so nothing changes under the person listening. The list of choices is headed by why the recording starts where it
  does, and so is the box's tooltip. A choice made is kept for that recording, in the browser.
- **What the models hear can be chosen**, in the session page's menu, *Transcribe again*: *both
  channels, in step* (the default, as above), *the meeting's sound only*, or *the microphone only*
  (moved into step). It is kept with the recording (`hear` under `streams`) and used by every job
  on it: the transcript, telling voices apart and the voice library. The transcript and the speaker
  turns keep what they were made of (`heard`; the page says it beside the model's name), and turns
  found in other sound than the transcript's are found again. In a meeting where you are in the
  room with others who are in it on a device of their own, their voices reach the meeting's sound
  too, a little after your microphone has them; *both* then keeps the start of what they say from
  your microphone and the rest from the meeting's sound, and one channel alone may serve better.

With headphones there is no echo to tell the lag by, and none of this changes anything: the models
hear the recording as it is. These thresholds rest on reasoning and on generated sound
(`tests/test_channels.py`); they have not been measured on open data.

### The screen

A screen recording of a video call shows who is speaking: the app marks that person's tile and
writes a name on it. Nothing has to be asked for. Importing a video keeps a reduced copy of
its picture and queues the reading of it; when the recording has a transcript, the two are put
together, and again whenever the transcript changes.

- **What is kept.** `screen-N.mp4` beside `recording-N.m4a`: two frames a second at the size
  recorded (no wider than 1920), H.264, no sound. The names on the tiles are small, so the size
  is kept and the frame rate given up, which leaves a small part of the capture's size.
  It shows the participants' faces: Settings switches the keeping off, and the session page
  deletes a copy once it has been read (what was read stays).
- **Reading it** (`screenread.py`) takes a detector and a reader. The detector knows one app's
  layout: where the tiles are in a frame, which is marked, and where the name is written. Two
  are known:
  - `GoogleMeet`: Meet's grid in its dark theme, tiles of one size on a near-black background, a
    light-blue outline round the active speaker's, the name at the bottom left. It finds tiles
    by what separates them, the background's colour or the outline's, since an outline smears
    into the narrow gap beside it once the video is compressed.
  - `Teams`: the Microsoft Teams desktop client in its dark theme, tiles a few pixels apart on a
    dark grey panel, each with a thin border a little lighter than the panel, a lavender outline
    round the active speaker's, the name in a dark pill at the bottom left. It reads the strip of
    tiles under the toolbar while something is shared, the column of tiles beside what is shared,
    and the gallery when nothing is. It finds a tile's sides where the panel's grey stops or a
    thin line runs for most of a tile's height (rows are taken eight together, so that a faint
    border outlasts the compression), pairs them, keeps the boxes laid out as tiles, and takes a
    frame for Teams only where a tile shows Teams' border or outline. The column's tiles are too
    small for Teams to write names on them: their participants are tiles without a name. Not read
    or not seen: Teams' light theme, its Speaker, Together and Large gallery views, its web client,
    and other window sizes than those the detector was worked out on. The detector was worked out
    on a private recording and how well it reads has not been measured on open data.

  A recording is read with the layout seen in the most of 24 frames spread over it, of those
  seen in 30% of them at least; on a tie, the one listed first in `DETECTORS`, which is
  Teams. Meet's detector finds tiles in a Teams strip about as often as Teams' does, which the
  tie settles; Teams' finds them in a frame or two of a Meet grid now and then, far fewer than
  Meet's. Neither takes slides shown by themselves for a meeting, and a frame with more boxes
  than Teams ever shows tiles (49), a calendar's days, say, is given up on early. Another app's
  layout (Zoom), or another view of one, is another class with `name`, `title` and
  `tiles(frame)`, added to `screenread.DETECTORS`; nothing else changes.

  **Names as Teams writes them.** Teams writes a name as the organisation's directory has it,
  often "Last, First", and cuts it short with an ellipsis where the tile is narrow ("Hopper,
  Gr..."). A label written "Last, First" is kept as "First Last", the way the voice library and
  the rest of the app call people, with a tag after it kept after it ("Hopper, Grace
  (External)" is "Grace Hopper (External)"). Only an ellipsis, or two dots or more, says a label
  was cut: one dot after a letter is an initial ("Ada L.", "Lovelace, A." as "A. Lovelace"), in
  Meet's names as in Teams'. A label cut short is the whole one wherever that was read too
  (a speaker's label is often whole while their microphone is on, which leaves room for it); one
  that was only ever cut keeps an ellipsis where it was cut ("Gr… Hopper"). The resolver takes
  such a name for the one whole name in the session that it fits, one the voice library or a
  person gave, and otherwise leaves it as it is: it doesn't guess between two. A reading with
  fewer than two letters is no name (an icon beside the name, read as a character).

  The reader finds and reads text: PaddleOCR's PP-OCRv5 mobile detector (14 MB) and PP-OCRv6
  small recognizer (21 MB), Apache 2.0, run through Transformers on the processor, each pinned
  to a revision and checked by SHA-256 every time it loads. On 198 labels cut from a test
  capture (letters seven pixels high) the recognizer read 192 exactly; PP-OCRv5's mobile and
  server recognizers read 127 and 155, PP-OCRv6 tiny 162, and TrOCR's base models, sixty
  times the size, wrote capitals only or ran the words together. Labels are read every ten
  seconds until they read the same three times, then every thirty, and whenever tiles move.
  A participant is a name: if the grid is reordered or a side panel opens, the tile is theirs
  wherever it goes. Readings of one label are brought to one spelling, the one read most; a
  label half covered by a pop-up is still that label.
- **The timeline** that comes of it, for each name the stretches its tile was marked, is kept
  (`screen` in the sidecar) and used in two ways.
  - *A model heard the voices* (Pandemonium, for its own transcript or for another model's
    words, or the phone's own "who said what"): for every voice, how much of its speech fell
    while each name's tile was marked. Only speech the voice had to itself counts, from a
    second into each stretch, because the app's mark lags. A voice with at least 10 s of that,
    half of it at one name's tile, is suggested the name; with four fifths, and 30 s of it,
    and no other voice with real speech at that tile (which would make it a [room](#rooms)),
    it is given the name.
  - *No model did* (Qwen3-ASR or Parakeet, where the speaker engine isn't set up, hasn't run
    yet or failed): the speakers are told apart by the screen alone. Each word goes to the name
    whose tile was marked when it was said, the lines are cut where that changes, and the
    voices are the tiles. The marks are not taken at their word: one that drops out for a
    second or less was there all along, a brief one inside a longer one of somebody else is
    noise, and the words a participant says in the second and a half before their mark appears
    are theirs from the last pause on. A line said while no tile was marked is treated as one
    nobody was heard saying ([above](#words-by-one-model-voices-by-another)). Such turns are
    marked as the screen's (`"speakersFrom": "screen"`), and wherever the page shows them it
    says that people sharing a tile appear as one speaker, and what would tell them apart.
    They give way to the voices the speaker engine hears once it has run.
- **What the screen can't tell**, said on the page where it applies:
  - Which of several people at one tile is speaking: see [Rooms](#rooms).
  - Somebody who never speaks is never marked (a notetaker): listed as such.
  - Meeting apps mark the loudest source, not always the speaker, and move the mark late.
  - What somebody said whose sound isn't in the recording: see
    [Not in the recording](#not-in-the-recording).

How well names are read from a real capture, and how often the marked tile is the speaker,
has not been measured on open data: the tests draw a meeting frame by frame, and no open corpus
of such captures is known ([docs/EVALUATION.md](../docs/EVALUATION.md#what-is-not-measured)).

### Rooms

One tile can be several people: a conference room that joined the call as one participant. The
screen marks the tile and cannot say which of them is speaking; their voices can. So a tile at
which two or more voices each have real speech (10 s or more of their own while it was marked,
and at least half of what they said alone) is a room, not a mistake to warn about:

- The page lists the tile as a room with its voices under it, and the transcript and the
  exports label them with it until they have names: "Speaker 2 (Ada Lovelace's tile)".
- The screen gives the tile's name to none of them. The page asks instead which of them, if
  any, is the person named on the tile. Choosing one names that voice, as a name you gave;
  "None of them" is kept too, and the name is not offered there again. Once one of them has
  the name the others are asked about no more. Another voice there can still be given it, for
  one person heard as two voices, which the page points out where the voices of a tile never
  speak at once.
- The voice library names people in a room on its own strength, by its usual rule: there the
  screen names nobody, so it neither backs a voiceprint nor contradicts it.
- Each voice of a room is named and remembered like any other.
- A stray voice doesn't make a room. Somebody with a few seconds at a tile (less than 10 s of
  their own speech there) is left alone, and the tile's one real voice still gets its name.
- Without the speaker engine nothing tells the people of a room apart: speakers made from the
  screen are the tiles, and a room is one speaker under the tile's name.

This has been tried with drawn meetings only (the tests draw two people at one tile). It
has not been measured on open data; AMI's meetings, three or four people in one room on one
microphone, are where it could be ([docs/EVALUATION.md](../docs/EVALUATION.md#what-is-not-measured)).

### Not in the recording

A tile marked as speaking while the recording has no speech is somebody the recording didn't
hear, typically whoever recorded, whose microphone the recorder didn't capture. A participant
whose tile was marked for 20 s or more with nothing to hear, and for at least half the time it
was marked, is listed among the speakers as not in the recording, by the tile's name and with
how long. A notice above the transcript says that this person appears to have spoken for about
that long, that the recording has no sound from them, and that if it is your own tile your
microphone was probably not captured. Both show a few frames of the tile, marked, from inside
such a stretch. A tile marked only briefly, or never (somebody who didn't speak), is not
pointed out. A meeting recorded on the Record page has your microphone in it, so your own tile is
not one of these.

### The voice library

"Remember this voice", ticked when you name a voice, keeps its voiceprint under that name: a
list of 192 numbers the model makes of the voice, by which it is known again in other
recordings. It is only ever added by that tick, never by a machine's guess. With 30 s or more
of the voice speaking alone it is a print, and the person is recognized from then on; with less,
down to 5 s, it is kept as a sample, and samples add up.

- **Where.** In `people.json` in the settings folder, readable by its owner only: a voiceprint
  identifies a person, and the library of sessions is often a synced or shared folder that goes
  back to the phone. Each person has one print or sample for each recording they were remembered
  from, with the model that made it, the seconds of speech in it, the session and its date, how
  its voice was heard and the way of sounding it belongs to (below). What a session keeps of
  matching is names, scores and the band a voice was heard in, never a print.
- **Samples.** A voice with less than 30 s to itself is kept as a sample: a print of the same
  kind, made of what speech it has in ten-second pieces (one piece of its own length when it has
  less), in the person's `samples` beside their `prints`. The least kept is 5 s, a figure chosen
  by reasoning and not measured on open data: a sample names nobody by itself and counts only
  towards the 30 s, by its length, so a short one can do little harm, while somebody who says
  little in a meeting would otherwise never be kept. A sample whose seconds are not a sample's
  (a damaged file: not a number, under 5 s, 30 s or more) counts for nothing and isn't shown.
- **What counts towards the 30 s.** What a voice is compared with is one of the person's ways
  of sounding (below): its prints and samples together, each weighted by its seconds. Whether a
  way is recognized, matched in other recordings at all, is counted otherwise: each session
  once, by the most any one recording of it gave, since a session's recordings may be one
  meeting heard twice (two channels of it, where the same person is a voice of another number in
  each). Two recordings of one session that really are apart count for less than they hold,
  which is the safe side. A way with a print is recognized by it, whatever seconds it says (a
  print of an older file without its seconds weighs as one second, as it always did, and still
  has its person recognized); a way with samples alone, once what counts of them comes to 30 s.
  A person is recognized once one of their ways is, and Settings counts the most any one of them
  has. Samples add up within a way, not across ways: somebody with 20 s of samples from meetings
  and 15 s from phone lines is recognized in neither band, where before ways of sounding they
  were. How that changes who is recognized has not been measured on open data. The rule for when
  a voice of a recording is judged at all, and how, stays as below. The same meeting imported as
  two sessions would still count twice, which nothing here can tell.
- **Until then** they are a person of the library for everything that goes by name (offered
  where names are, kept a picture of), and Settings says they are not recognized yet, with how
  much counts of how much is needed. Where a voice is named, "Remember this voice" is offered
  from 5 s up and says what it will do for the name typed (the server works out where each
  person would stand, in the way of the band the voice was heard in): recognized from now on, or
  kept as a sample, with what that comes to. So that it can, the band of every voice with 5 s or
  more to itself is measured when a recording's voices are matched, which they are whenever
  anybody is in the library (with nobody recognized yet, that is all matching does). Where it
  wasn't (a session matched by a version from before bands, until it is matched again), it says
  what it would do in the band where that is worse: remembering measures the band all the same,
  and the voice may join the person's way or start one of its own.
- **Crossing the line.** When a sample takes a person over it, the sessions their samples came
  from are matched again, so that their other voices there can be recognized; no other session
  is, until it is read again. When they fall below it again (a print or sample deleted, or
  remembered again from less speech), the names their voice gave go from every session, as
  when a person is deleted; the names given by hand stay. "Read again" on a session where
  matching named somebody who isn't recognized any more matches it anew. A print or sample
  deleted, or a way forgotten, takes back the names their voice gave by that way even while the
  person is still recognized, as what matching found by it was found with what is gone: what
  matching found of them by it goes from every session (a match says the way it was made by; one
  kept before matches said, by its band), and the recordings it went from are matched again by
  what is left of the person. Until each is, what matching found there of anybody else only
  suggests: it was set beside a voice of theirs that is no longer as it was, and with theirs gone,
  somebody too close to them to be named would lead alone. Only those recordings are matched
  again, so deleting a phone line's sample leaves the meetings a person was matched in by a
  meeting's way as they are.
- **One recording, several voices.** A voice is remembered from the recording of its session it
  speaks most in. The same voice of that recording remembered again replaces what it gave, so
  it counts once; another voice of the recording is averaged into the same print or sample, and
  the two are a print once they come to 30 s. Each voice's part is kept in it (`parts`), so that
  one remembered again leaves the other's speech there; a print two voices gave before parts
  were kept can't be taken apart, and one of its voices remembered again replaces it whole.
- **How a voice was heard.** Each print and sample keeps how its voice was heard (`heard`: the
  band, the measure it was told by, `hfDb`, and `via`, how the recording came: a meeting's sound,
  the computer's microphone, the phone app or a file imported) and how good its sound was
  (`quality`: its pieces, how alike they are to each other, the signal-to-noise ratio within the
  speech), each with a version of its own. The band is measured on the voice's own speech, each of
  its stretches on its own (where two are run together, the step between them has sound above
  4 kHz of its own, which reads a voice cut into short turns nearer a meeting's): a telephone
  carries nothing from 4 to 7.5 kHz, so a voice whose energy there is 40 dB or more below that
  from 0.3 to 3.4 kHz came through a phone line; anything else is a meeting's sound. Of a
  recording of two channels that the models hear mixed (a meeting recorded with headphones on, its
  microphone beside its sound, or a file of two channels), each stretch is measured on the channel
  with the most of its energy, the one that carries the voice there: mixed, a room's sound on the
  microphone would read a phone line's voice as a meeting's. Its print is made of the mix, as the
  models hear it; the mix and the channels come of one pass through the file, of any number of
  channels, and where the channels can't be had apart, the mix is measured, as before. The
  voice-quality study's recordings are of one channel, so this has not been measured on open
  data. A print kept before this was measured counts as a meeting's. On the voice-quality study's
  open data that line read 4 of 156 dial-in voices as a meeting's and 14 of 156 voices of echoing
  rooms as a phone line's, all between -46.6 and -38.4 dB; a voice is judged by the band it was
  read in all the same, and a recording that carries little above 4 kHz, an old broadcast say,
  reads as a phone line's however it came. (A guard that names nobody by a voice or a way measured
  near the line, `naming.PRINT_NEAR_DB`, is off by default: on that data it kept no wrong name
  from being given.)
- **Ways a person sounds.** A person's prints and samples are grouped into ways of sounding
  (`profile`), by band first (a meeting's and a phone line's, for now), then by sound. A voice
  remembered for a person joins the most alike of their ways in its band. One less alike than
  0.70 to each of them in a meeting's band, or 0.775 on a phone line (where each band starts
  naming a voice), sounded different and starts a way of its own, as the first voice of a band
  does; a sample, too little to say, joins the nearest of its band. Each way is matched by
  itself, by its own prints and samples weighted by their seconds, and the person is as alike as
  the way the voice is most like. When remembering a voice starts a way, the session page says
  so while the voice has that person's name: "Grace Hopper sounded different here (a phone
  line): kept as another way Grace Hopper sounds." Settings lists a person's ways when there is
  more than one, or the one isn't a meeting's: the band, the meetings each came from, and Forget
  (`DELETE /ui/api/people/{id}/profiles/{profile id}`), which deletes every print and sample of
  it and takes back the names it gave (above). A way that a voice sounding different started has
  an id of its own kind (an `s` and ten hexadecimal digits, where the first way of a band has an
  `f`), so that it stays one whichever of its prints is deleted, and whatever an older version
  writes. A library from before ways were kept is one way for each band.
- **Deleting, and older versions.** A sample is deleted as a print is
  (`DELETE /ui/api/people/{id}/prints/{print id}`, or Settings). A version of the app from before
  samples reads `prints` only: it matches nobody by samples, and keeps them as they are when it
  writes the file (its page is sent their numbers, which nothing here can change). A print it
  makes of a recording a sample is from stands for that recording: the sample beside it no
  longer counts, as it may hold the same speech. How well a person is recognized from samples
  pooled this way, against a print of one recording, has not been measured on open data. A
  version from before ways of sounding reads `prints` and `samples` as it did and matches by
  all of a person's together, whatever their band; it leaves `heard`, `quality`, `profile` and
  `newProfile` as they are when it writes the file, and a print it makes has none of them, so it
  counts as a meeting's sound, in the person's first way there. Such a version reading sessions
  this one matched (a library folder two desktops share, or a server rolled back) judges them by
  its own rule, which knows nothing of bands or ways: it may name a voice that this one only
  suggests (against a way of the other band, by a way heard in one meeting, or on a phone line
  below 0.775), until it matches the recording's voices again itself.
- **The model** is the phone's: 3D-Speaker's ERes2Net (English, 26 MB, Apache 2.0), the same
  file at the same revision and SHA-256 as the app pins (`speakers/VoiceModel.kt`; a test keeps
  the two the same), run by sherpa-onnx as on the phone. A print is the average over ten-second
  pieces of up to two minutes of the voice's longest stretches alone.
- **The rule.** A voice is judged only on 30 s or more of its own speech, never a single turn,
  against the person whose way of sounding it is most like, of the ways recognized: those of the
  band it was heard in, where the person has one, else those of the other band. Within its band it
  is given that person's name when its speech taken together is 0.70 or more alike (cosine
  similarity), leads the next person known in that band by 0.10, and is that person's piece by
  piece as well: more than half of its ten-second pieces are each 0.60 or more alike. On a phone
  line, where different people sound more alike, that is 0.775, 0.10 and 0.675. From 0.50 up to
  that the name is suggested; below, nothing. Nobody is named, either, while somebody known only
  in the other band is alike enough to the voice to be suggested across it (from 0.55 for a phone
  line's voice, 0.50 for a meeting's): a voice can't be told apart from a person heard another
  way. Against a way of the other band (the person was never remembered in this one) a voice is
  never named, only suggested, and only from 0.55 with a lead of 0.10 and pieces of 0.55 (a phone
  line's voice against a meeting's way) or 0.50, 0.25 and 0.425 (a meeting's voice against a phone
  line's way): the page asks "Is Speaker 2 Grace Hopper, on a phone line?", and Yes names the
  voice and remembers it as her way in that band, by which a voice heard there is named from then
  on. Where she has samples of that band, not recognized yet, it joins them if it is as alike to
  them as a print must be to join a way, and else starts that way beside them: never one heard in
  one meeting. A way that a voice sounding different started by itself names nobody until a print
  of another meeting joins it, or a sample of another meeting as alike to what other meetings gave
  the way as a print must be to join (0.70, or 0.775 on a phone line: two samples of one meeting's
  two recordings, alike to each other, back nothing; a sample less alike counts towards the 30 s
  all the same). Prints of another model are not compared. A match made before the pieces were
  compared can only suggest, until the voices are matched again, and so can one left beside a
  match taken back (*Crossing the line*, above); one made before bands were measured, by an older
  version, is judged as it was, by the rule from before bands, until the recording's voices are
  matched again: a wrong name that rule gave a voice on a phone line stays until then.
- **People** are renamed (the voices given that person in your sessions follow) and deleted
  with their prints and samples (names you gave stay as plain names; names only matching gave go) in
  Settings, where a switch turns the whole voice library off: nothing is remembered or matched
  then, and what is in it stays until deleted.
- **Listening to what is kept.** Each print and sample keeps the speech it was made of, so that
  it can be listened to for its quality, and swapped for a better one: exactly what the model
  heard (the voice's longest stretches alone, up to two minutes, run together, 16 kHz mono), as
  AAC in MP4 at 48 kbit/s (6 kB a second), in `people-clips/` beside `people.json`, readable by
  its owner only. Its record names it (`clip`: `{"file", "seconds", "at", "made"}`; each part has
  its own where several voices of a recording gave one). In Settings › Voices, each print and
  sample of a person's line has its Play, its length, and how its sound was: a phone line or the
  full sound, its signal-to-noise ratio, how alike its pieces are to each other, and the seconds
  it was made of; each of their ways of sounding has a Play that plays its prints and samples one
  after another (`GET /ui/api/people/{id}/prints/{print id}/clip`, with `?part=N` for a part's;
  never kept by the browser).
- **Kept before there were clips.** A print or sample an earlier version kept has none. Its
  speech is cut from its meeting as the transcript is now, once, by itself (on the worker between
  jobs, a recording at a time while no job is waiting that could start, as the app starts, a
  person's space opens or the library folder changes), and kept as `"made": "later"`. So is that
  of a voice remembered whose speech couldn't be made or written as it was (the voice is
  remembered all the same). Where the voice's own seconds there now aren't what the
  print says it was made of (its transcript was corrected since), the clip says so
  (`"transcriptChanged": true`), and so does Settings. One whose meeting has been deleted has
  nothing to play, which Settings says; one whose recording or audio can't be had says why.
- **Keeping another instead.** A person's line says how many meetings their voice is named in (by
  you, or by the voice library) that none of their prints and samples come from, and shows them
  when asked (the count is a line of its own, so that nothing under it moves as it comes), each
  with the voice's own seconds there and a Play of what keeping it would keep, cut then (one at a
  time) and kept nowhere
  (`GET /ui/api/people/{id}/meetings`, `GET /ui/api/people/{id}/meetings/{session}/voices/{voice}/sound`).
  Keep this too remembers it for them as "Remember this voice" would; Keep this instead, of a
  print or sample chosen, remembers it and then deletes that one with its speech, in that order,
  so that a failure leaves what was kept; once it is remembered, the one it replaces is deleted
  even where matching again after it fails (`POST /ui/api/people/{id}/meetings/{session}/voices/{voice}`,
  with `{"replace": "<print id>"}` for instead, or nothing). Matching goes on from there as
  remembering and deleting make it go (above).
- **The speech, deleted.** A clip outlives its meeting, as a print does, and the dialog that
  deletes a meeting says so where voiceprints or samples were made from it (`who.keptFrom` of
  the session, their number). Deleting a print or
  sample deletes its clip; forgetting a way, those of its prints and samples; deleting a person,
  all of theirs. A clip that no record names (a write cut short, say) is deleted when the library
  is read, but not while a `people.json` that couldn't be read is set aside beside it: put back,
  it names its clips still (the speech of a meeting deleted since couldn't be cut again). Like a voiceprint it is kept apart from the
  sessions: nothing of it goes into a session's files, an export, the phone or an agent's tools.
  A version from before clips reads `people.json` as it did (they are only new fields); where it
  makes a print again, the clip of the one it replaced is deleted when this version next reads
  the file, and the new print's speech is cut from its meeting.
- **A person's picture.** In a meeting with its screen video, a voice whose name agrees with the
  tile its speech was marked at, and which shares that tile with nobody, has a picture of its
  own, cut from the video (the same rule decides it for the page and here, `naming.own_tiles`).
  The square is put where the person is (`portraits.py`): over a few seconds around the moments
  the voice spoke alone, what changes in the tile is the person, and where that is one compact
  part of it (somebody seated in a room the camera shows whole) the square is on the top of it.
  Where nothing moves (a profile photo, initials) or the tile changes nearly everywhere (a webcam
  close up), or two parts move (two people on one camera), it is the middle of the tile. The
  square is kept in the session's sidecar (`portraits`, by recording), so the page shows the same
  picture each time without the video being read again; until it is worked out, the middle of
  the tile stands in. How well this finds the person has not been measured on open data.
- **Kept in the voice library.** Where such a voice is a person of the voice library, the
  library keeps that picture as theirs, but only on firm ground, as a wrong face kept is worse
  than none: the voice's name is linked to them by you (a name you gave of somebody in the
  library, not an agent's) or by a voiceprint, under the name they have now; or the tile's own
  label, read whole (not filled out from one the screen showed cut short), is the voice's name
  and the name of exactly one person there, as in a meeting named from its screen before the
  library had anybody in it. The latest one is kept: a picture from a later meeting replaces
  it, one from an earlier meeting doesn't, and of two meetings of one date the same one wins
  each time. A picture whose reason goes (the voice is named otherwise or its name rejected, the
  tile turns out to be a room, the video is deleted) is taken back, and the latest other meeting
  that still gives one gives it again (the library remembers the last dozen that did).
- **When.** Once a meeting's jobs that may change its voices are over (transcribing, reading
  the screen, telling voices apart, matching them; not the slides or the recap), so that only
  what its voices end up as is kept; after you name a voice, take a name back, or accept or
  reject a suggestion, a moment later (it is done between jobs, not in the request); when a
  picture is allowed again, from the meetings that last gave one; and, for the meetings already
  there, with `POST /ui/api/people/pictures`, which goes through every session once, newest first,
  and is refused (409) while it is already doing so. Renaming a person in Settings, or deleting a
  second person of the same name, keeps nothing new until one of those happens. A meeting
  whose jobs were still running when the server stopped is seen to at its next job or naming.
- **Where it shows, and where it is kept.** Every meeting where the person is named and has no
  tile of their own, one without video and the people of a room among them, shows that picture
  beside their name. It is a small square JPEG (192 pixels a side at most) in `people-pictures/`
  beside `people.json`, readable by its owner only, and `people.json` says where it came from
  (the session and its date, the recording, the moment and the box). Like a voiceprint it is
  data about a person, kept apart from the sessions: nothing of it goes into a session's files,
  an export or to the phone. Forgetting it (`DELETE /ui/api/people/{id}/picture`) deletes it, and
  none is kept of that person again until it is allowed (`PATCH /ui/api/people/{id}` with
  `{"keepPicture": true}`); the browser is told to ask for it again each time, so that it is gone
  there too. A meeting where the person has a tile of their own still shows that tile: it is
  that meeting's picture, not the library's. Deleting a person deletes their picture; renaming
  keeps it; deleting a session leaves the picture the library took from it, as it leaves the
  voiceprints. A `people.json` that can't be read is set aside as before, and the pictures no
  person's record names are deleted then (they can be cut again from the sessions; the prints
  in the file set aside can't). With the voice library switched off, no picture is kept or shown.

On AMI's 16 test meetings, by one distant microphone, a print of 60 s made in one meeting
named 95.8 % of another meeting's single-speaker stretches; and given 30 s of a voice's speech,
nobody outside the library was named at 0.60 and nobody in it was refused
([docs/EVALUATION.md](../docs/evaluation/voices.md#known-voices) has the method, the other models
tried and the caveats). The rule above is stricter than that one. By band, it was measured on
AMI's meetings heard through a meeting's sound and through telephone lines, simulated
([docs/EVALUATION.md](../docs/evaluation/voices.md#voices-that-sound-different)): it named nobody
wrongly except, four times, voices heard under the chatter of other people, which the rule before
bands named the same.

sherpa-onnx 2.0.3 here and 1.13.8, which the app is built with, gave the same print to the
last bit for the same audio (on a PC; not compared on a phone).

### In the files

```
"names": {
  "given":    {"1000": {"name": "Ada Lovelace", "at": 1790000000000, "person": "p4f2a9c81d3e", "from": "screen", "phoneName": "Ada"}},
  "rejected": {"1001": ["Grace Hopper"]},
  "evidence": {"<recording id>": {
    "microphone": {"roles": ["recorder", "meeting"], "name": "Sam Osei", "turns": "…", "heardMs": 2410000, "micMs": 702000,
                   "voices": {"1002": {"aloneMs": 610000, "heardMs": 540000, "micMs": 531000}}},
    "screen":     {"detector": "google-meet", "turns": "…",
                   "tiles": [{"name": "Ada Lovelace", "box": [8, 84, 428, 374], "markedMs": 500000, "silentMs": 70000}],
                   "voices": {"1000": {"speechMs": 600000, "aloneMs": 450000, "markedMs": 440000, "together": {"1001": 1000},
                                       "names": [{"name": "Ada Lovelace", "ms": 420000, "moments": [{"t": 60000, "box": [8, 84, 428, 374]}]}]}}},
    "voiceprint": {"model": "3dspeaker-eres2net-en-voxceleb-16k", "turns": "…",
                   "voices": {"1000": {"seconds": 120.0, "band": "wide",
                                       "matches": [{"person": "p4f2a9c81d3e", "name": "Ada Lovelace", "score": 0.83, "against": "wide",
                                                    "profile": "f0a1b2c3d4e", "pieces": [0.81, 0.86, 0.79]}]}}}}}
},
"screen": {"<recording id>": {"file": "screen-1.mp4", "fps": 2, "width": 1280, "height": 720, "frames": 3600, "bytes": 52000000,
                              "read": {"detector": "google-meet", "reader": "…", "frames": 3600, "readFrames": 3590, "stepMs": 500,
                                       "tiles": [{"name": "Ada Lovelace", "boxes": [[8, 84, 428, 374]], "seenMs": 1795000, "marked": [[1000, 4500, 0]]}]}}},
"turns": {"<recording id>": {"model": "pandemonium", "modelName": "…", "at": 1790000000000, "audioDurationMs": 1800000, "voices": 2,
                             "turns": [[400, 2640, 0], [1200, 1440, 1]]}}
```

`given` is what you said (`from`: the source of a suggestion you accepted; `person`: who it is in
the voice library; `phoneName`: what the phone called the voice then). `evidence` is what each
machine source measured, with the speaker turns it is about (`turns`): it is dropped when those
change, and found again. Of a voice, the microphone's `heardMs` is how much of what it said alone
anything is heard in, and `micMs` how much of that was the microphone's; `name` is "Your name" as
it was set (none: "You"). A tile's `silentMs` is how long it was marked with no speech in the
recording, and a match's `pieces` how like the stored voice each ten-second piece of the voice
is. A voice's `band` is the band it was heard in (kept for every voice with 5 s or more of its own
speech, matched or not), a match's `against` the band of the way of sounding it was set against
and `profile` that way's id (`once` where that way names nobody:
[The voice library](#the-voice-library); `near`, on a voice or a match, only where the guard near
the line between the bands is set, which it isn't by default). `"again": true` on a recording's
`voiceprint` says somebody's print or way was deleted since it was matched: what is left only
suggests until it is matched again, which writes it anew.
The thresholds are applied when the page is shown (`naming.py`), not when the evidence is
kept. The top-level `turns` is what the speaker engine heard in a recording when it was run
for its turns alone, the voices as it numbers them: it stays when the transcript is replaced,
and is dropped with the transcript when the recording's audio is replaced by other audio. The
hybrid writes it with its own transcripts too, its diarizer's turns in the voices of its lines,
and adds `"overlaps": [[1200, 1500, [0, 1]], ...]`, the stretches where two or more people talk
at once and the voices speaking there ([The hybrid](#the-hybrid)).

In `session.json`, a voice named by a machine carries where the name came from, `{"id": 1000,
"name": "Ada Lovelace", "nameSource": "screen"}` (`microphone`, `voiceprint`, `screen`, or
several that agree joined by `+`, as `voiceprint+screen` or `microphone+voiceprint`), and a voice
that is one of several at a tile carries the tile's name,
`{"id": 1001, "room": "Ada Lovelace"}`. A recording whose speakers didn't come from the model
that wrote its transcript says what told them apart: `"speakersFrom": "screen"`, or the id of
the model whose turns they are (`"pandemonium"`, `"hybrid"`). Its `speakers` then has a turn for each line
that is somebody's, in the lines' order, and none for a line that is nobody's. The app ignores
the three fields, and a name without the mark is a person's.

A transcript in the sidecar whose lines somebody gave to somebody else ([Who said a
line](#who-said-a-line)) keeps `"corrections": {"lines": [{"s": 13000, "e": 22800, "t": "…",
"voice": 1003, "name": "Ada Lovelace", "person": "p4f2a9c81d3e", "at": 1790000000000}], "voices":
[1003]}`: each such line with its times, its words and the voice it was given (with the name
typed for it, or the person of the voice library), and the voices made for lines given to
somebody no machine heard. Its own `speakers` and `voices` stay the machine's; `session.json`
has the two together. The sidecar's `madeVoices` lists every voice a correction has made in the
session, in use or not: none of those numbers is made again.

Reading a screen, telling voices apart and matching voices are jobs like transcriptions, in the
same queue (shown on the Jobs page and the session page); the phone is told of transcriptions
only. So is finding the slides ([Slides](#slides)).

## Talking at once

People in a meeting talk at once all the time, and most of it is nothing: "mm-hmm" while
somebody speaks, two people starting together after a silence, somebody coming in on the last
word of a sentence. What is left is somebody starting while somebody else is in the middle of
speaking. Sometimes that is called for (a mistake caught in time, an answer somebody was
waiting for) and sometimes it isn't, and which it was is in the words and the room. So the
session page gives the facts and leaves the judging to the reader: in the Stats tab, how often
each person started while somebody else was speaking and what came of it; in the transcript, a
mark at each place, with what both of them said.

**What counts.** It needs speaker turns in which two people can speak at once: the speaker
engine's ([Speaker by speaker](#speaker-by-speaker-optional), and [Words by one model, voices by
another](#words-by-one-model-voices-by-another)), or the phone's. In turns where nobody does (one
stream of words given to voices by a meeting's screen alone, say), the only places found are
those where somebody came in during a pause of somebody else's, and the Stats tab says so. A
place is where somebody (B) starts to speak while somebody else (A) is speaking, a pause of up
to a second not counting as a stop, and:

- A started at least 0.3 s before. Two people who start within that of each other started
  together, and neither came in over the other.
- A goes on for at least 0.2 s after B starts. Coming in on somebody's last word is not
  starting while they speak.
- B says something other than "yeah", "mm-hmm", "right", "okay" and the like, which say "go on"
  and don't ask for the floor. Sound with no words in the transcript (a laugh, a cough) is not
  counted either, nor is a voice the speaker engine heard that has no line in the transcript:
  it neither comes in on anybody nor is come in on.
- Where several people are speaking, A is the one who has been speaking longest. Voices given
  one name are one person: one person heard as two voices is one person speaking on, and
  neither comes in on themselves nor stops for themselves.

What came of it: A stopped within 2 s and B went on for at least another second; B stopped
within 2 s and A went on; or neither, when both went on speaking or both stopped together.

**How loud.** B's level while both spoke is compared with B's own usual level when speaking
alone in the same recording, and "louder" is 6 dB or more above it: on AMI's headset
microphones, a person starting to speak with nobody else speaking was no more than 6.5 dB above
their usual level nearly nine times in ten. One microphone hears both people together, so B's
level is what the sound rose by when B came in: where A got louder too, that counts as B's, and
where the overlap is too short or the sound didn't rise there is no figure (at about four places
in ten). B is compared with B and not with A, because somebody sitting nearer the microphone
sounds louder than somebody further away who speaks as loud. A meeting recorded on the Record
page has no level figures: its two channels are your microphone and the meeting app's sound, in
which the app has evened out everybody's level.

**On the page.** The Stats tab has a row for each person: *Came in*, how often they started
while somebody else was speaking; *Other stopped* and *They stopped*, of those; *Louder*, of
those whose level could be measured, how often they were louder than usual; and *Came in on
them*, how often somebody else started while they were speaking. In the transcript, the line
somebody came in with begins with a mark, "while Ada spoke". Clicking it shows what Ada was
saying for a few seconds either side of the moment (a bar where the other came in), the first
words of the one who came in, who stopped and how soon, and their level; "Play from just
before" plays from 2 s before. The Stats tab counts the places the transcript marks: one where
either of the two has no words in the transcript within about 3 s of the moment is neither
counted nor marked (3 of the 1,822 places found in AMI's sixteen meetings). On a server people
sign in to, the Stats tab and the marks are its admins' alone, and nobody else's answer has the
places (`talkover`) ([Each person's space](#each-persons-space)); the single-user app shows them
to whoever has the page.

**When it is worked out.** After a transcription, telling voices apart or reading a screen, and
after a line is given to somebody else, its words are corrected or the phone sends the session
again: on the worker, between jobs, once none of the session's own is waiting or running, one
session between one job and the next. It takes the recording's sound, decoded once for the
levels. Until it is done, the page works the places out from the transcript as it is, without
levels, says that the levels are still being measured, and asks for them; so it does too when
two voices are given one name, which makes them one person's.

**Measured.** On twelve AMI test meetings by their distant microphone, with Nemotron 3
Diarization's turns and the words of Cohere Transcribe 2.0 and SE-DiCoW together (the first row
of [Meetings, on the desktop](../docs/evaluation/speech-recognition.md#meetings-on-the-desktop)), against the same
rules applied to AMI's own word-by-word transcript: 69 % of the places found were places there,
and 59 % of its places were found. What came of it agreed at 84 % of the places found in both,
and each person's counts in a meeting followed the transcript's closely (a correlation of 0.97).
The hybrid engine's own jobs on those meetings found the same places but for one, with the same
figures. Against each person's own headset microphone, "louder" was right at 58 % of the places it was
said, and said at 68 % of the places where the headset had them louder (of the places with a
figure from both). On ICSI's meetings (the rules applied to their own word times), whose
annotators marked each sentence that was cut off, A's sentence was marked so at 18 % of the
places where A stopped and B went on, against 10 and 14 % of the others. The thresholds were
chosen on other meetings of the two corpora before the test meetings were scored. The method,
who checked what, and the research the rules rest on (conversation analysis on overlapping
talk, and interruptions in meeting corpora) are in
[docs/EVALUATION.md](../docs/evaluation/talking-at-once.md#talking-at-once).

**In the files.** `audiocool-desktop.json` keeps what was found in each recording:

```
"talkover": {"<recording id>": {"at": 1790000000000, "key": "3f9c0a1b2c3d4e5f", "levels": true,
             "events": [{"s": 61200, "e": 62400, "by": 1001, "over": 1000, "aEnd": 62400, "bEnd": 70100,
                         "outcome": "took", "usualDb": 7.2, "otherDb": -1.5}]}}
```

`s` is where B (`by`) started while A (`over`) was speaking, `e` where the first of them
stopped, `aEnd` and `bEnd` where each stopped; `outcome` is `took` (A stopped), `tried` (B
stopped) or `both`; `usualDb` is B's level against B's usual level and `otherDb` against A's
just before, null where it can't be told; `levels` says whether the sound's level was measured.
`key` stands for the speaker turns, the words and the sound they were found in, with the
rules: when any of those changes the places are found again, and what is kept for another key
is not used. `session.json` doesn't have them and the phone isn't told; the voices are the
session's, so the names are whatever the voices are called now.

## The recap

With the summary model set up (Settings › Summaries), a session gets a recap: a
title, a summary of a few sentences, the topics in order with the time each starts, the
decisions made, the action items, and the questions left open. An action item has who is to do
it (one or two of the session's voices, somebody named aloud, or nobody), the task, by when
as it was said and as a date, the moment it was said, the words of the transcript it rests on,
whether its owner committed to it, was given it by somebody else or is only implied, and how
sure the model is.

**When.** By itself, once a session's recordings are transcribed and their voices told apart
and matched: the job waits until no other job is queued, so it reads what they leave, and it
runs again when a transcription or the telling apart of voices leaves another transcript.
`"autoRecap": false` in `config.json` (or `PUT /ui/api/settings`) leaves it to
`POST /ui/api/sessions/{id}/recap`, which writes one on request. A line corrected by hand
doesn't start it, nor does a line given to somebody else, nor matching voices (which changes
only what voices are called); the recap is then marked as made from another transcript
(`stale`). Naming a voice needs no model: owners are kept by voice.

The job unloads the speech model, loads the summary model ("Loading Gemma 4 26B") and then
says which pass it is at ("Reading the meeting", "Looking for decisions and action items, 3 of
8"). The model has to be all on the GPU: where a part of it doesn't fit, llama.cpp left to
itself keeps the rest on the CPU, which its log mentions only in passing, and the model writes
half a token a second where it should write a hundred. So it is started on the GPU with the most
free memory that has the 14.8 GB it needs, waiting up to 20 seconds for one to have it (or, on a
server set to wait for room, for as long as it takes, the job saying "Waiting for room on a GPU:
9.1 of the 14.8 GB it needs are free": [A server whose GPUs are shared](#hosting-it-on-a-server)),
and told to load all of itself there or not start (`--fit off -ngl all`). If it can't, the job
fails at once and says why: "It needs about 14.8 GB of a GPU's memory, and GPU 3 had 9.7 GB free
as it started"; so does a reply for the phone. How fast it writes is measured as it starts as
well, and a model slower than five tokens a second is stopped and the job fails at once, saying
so. (The phone's replies are not refused for being slow; `GET /ui/api/summaries` has the speed
as `tokensPerSecond`.) A recording that starts while the job runs has the machine: the job stops
between two replies and is queued again.

**How the model reads a meeting.** Twice. Once as a whole, for what it was about: the title, the
summary, the topics and the open questions. Then in stretches of eight to ten minutes, told
what the whole was about, for the decisions and the action items: asked about a whole hour at
once it named one task and no decision, and stretch by stretch it names many more of them.
The model runs with 32,768 tokens of context, which holds about an hour and a half of
meeting; a longer one is read in parts for the first pass too, each told what the parts before
it were about, with one more reply for the title and summary of the whole. Parts and stretches
overlap by a minute, and what two of them both found is listed once. Every reply is held to a
JSON schema as it is written (llama.cpp's constrained output), so it always parses, and an
owner can only be one of the session's speakers or "nobody".

**What is checked in code.** The model is good at saying what a meeting was about and is not
relied on for who said what, or when:

- An action item's quote must be in the transcript within two minutes of the time the model
  gave, word for word or with four in five of its words in order. The item's moment is where
  the quote is, and the quote kept is the transcript's own words.
- Its owner must be the speaker of that quote, or be named in it as the one to do the thing.
  Whoever only asks in it ("can you send it?", "should I ask her?") hasn't taken it on, and a
  name after "to" or "with" is somebody it is done to.
- An item that fails either is kept as *possible*, without an owner, with the reason.
- The words of a due date must be in the transcript beside the quote. The date is worked out
  from the day of the recording ("tomorrow", "by Friday", "the beginning of next week", "in
  two weeks", "December 12"); words that name no day stay words.
- A topic, a decision or a question keeps its time only if the transcript has that moment.
- Of everything that sounds like a task the model says what it takes it for. A question, a joke
  and what is already done are dropped; what was only said to be needed is kept as nobody's.
  A "decision" that is a task found at the same moment is listed once, as the task.

**Where it is kept.** In the sidecar (`recap`), and from there in `session.json` as the
session's `summary`, in the shape the app writes: `text`, the topics as `keyPoints`, the action
items as `actionItems` strings such as `"Ada Lovelace: send the draft (by Friday, Dec 11)"`
(those somebody has first, then nobody's, then the possible ones, which say so, and last
those marked as done, which say so too: `"Done: Ada Lovelace: send the draft"`), `title`,
`basis`, `model` and `createdAt`. Beside them, which the app skips: `origin: "desktop"` and the
lists themselves (`topics`, `decisions`, `actions`, `questions`). The phone's own summary of
such a session gives way to it. The recap's title becomes the session's while the session is
still called after the file it was imported from or after its date; a title you or the phone
gave stays. `GET /ui/api/sessions/{id}` has it as `recap`, with whether one can be written and
the job that is writing one, and the Markdown and text exports (and `notes.md`) start with it.

**Done.** An action item can be marked as done: on the page, by an agent, or with
`PUT /ui/api/sessions/{id}/recap/actions/{action}` and `{"done": true}` (`false` takes it
back). That is somebody's word, not the model's, so it is kept with the item in the sidecar,
as the time it was marked (`done`), and stays with the item when the recap is written again,
as long as the new one has it: the same words quoted, or much the same task at the same
moment. The meeting itself doesn't say whether a thing got done. An export ticks the box of an
item that is done (`- [x]`).

**On the page.** The session's page has a Summary tab, first in the panel beside the
transcript, and the page opens on it once there is a summary. It holds the summary, the topics
(a click plays from where one starts and takes the transcript there), the decisions and the open
questions. The action items have a tab of their own beside it, Actions, with how many are
still to do. An action item shows its owners as the speakers are shown, in their colour, its due date
as it was said with the day it is, and the words it rests on, which a click plays. Those
somebody is to do come first, then those nobody took on, then, set apart and with the reason,
the possible ones. The tick at an item's left marks it as done, and a second click takes that
back: what is done goes under Done at the foot of the tab, struck through, and off the tab's
count. Owners are the voices' names, so naming a voice
renames them in place. Both tabs say when the summary waits for the session's other jobs or is
being written, when it failed and why, and when the transcript or its speakers have changed
since it was written, with a button to write it again; its foot says which model wrote it and
when. A session has no Summary tab while the summary model isn't set up, unless it already has
a summary. The switch for writing summaries by themselves is in Settings › Summaries.

The model's server holds about 14.8 GB of GPU memory. How often the recap's items and their
owners are right has not been measured on open data
([docs/EVALUATION.md](../docs/evaluation/summaries-and-slides.md#summaries-and-names-read-from-a-screen)): the checks
above are what stands between the model and the page.

## Slides

A meeting recorded with its screen shows what was shared in it: a deck of slides, a document, a
demo. Of a recording whose picture is kept ([The screen](#the-screen)), the desktop takes out each
slide that stays up a few seconds, cut out of the meeting's window without the participants'
tiles, and keeps a picture of it with the stretch it was on the screen and the words on it. A
stretch with nothing shared has none. The session page shows them as the phone shows the photos
you take of slides: marks on the scrubber (hovering one shows the slide, a click plays from it),
and the slide that was up at the top of the panel beside the transcript as the recording plays.

- **When.** By itself, after the reading of the screen, when a video is imported and when a
  meeting recorded on the Record page ends (the reading of its screen makes the copy of its
  pictures first, and the slides are found in that). For a recording that was in the library
  before, `POST /ui/api/sessions/{id}/slides` finds them (`?recording=<recording id>`: that
  recording's alone), and finds them again where they were found before: what is found then
  takes the place of what was. The job ("Finding the slides", then "Reading the slides") runs on
  the processor, after every other job, the recap included, and changes neither the transcript
  nor the speakers, so the recap isn't written again for it. A recording that starts while it
  runs has the machine, as for the recap: the job stops, keeps nothing of what it did, and is
  queued again. With the picture not kept (Settings › Voices) there is nothing to find them
  in.
- **Finding them** (`slides.py`) knows no meeting app. It goes through the kept copy twice, in a
  grid of cells about 160 across.
  - *Where the shared content is.* A change is a large group of cells that change in one frame
    and then stay exactly still, with the rectangle round them, for three seconds, which a
    moving camera never does. Each change is widened to the straight edges round it (a slide
    against its bars, or the edge of the picture), and a layout's box is what most of its
    changes agree on, so one deck's pictures don't jump about. A change over half the picture
    that reaches outside the box (tiles moving, a panel opening, sharing starting or stopping)
    starts a new layout. A box that is small, a strip, or a known layout's grid of tiles is not
    shared content; a video with no meeting in it has its whole picture taken as shared.
  - *What was on it, and when.* Inside the box, a hold is a stretch where the picture stays the
    same but for a pointer or an animation in one part. A hold that keeps a slide's content and
    adds to it is the same slide building; one that hides content under one solid part is
    something put over the slide; anything else is a new slide. Holds under three seconds are
    passed over; content that only comes to rest after moving needs eight seconds of stillness
    and gives at most one picture in thirty seconds. A slide's picture is the frame of its
    fullest state, and a slide shown again is a new entry pointing at the first, unless it is
    back within a minute. A slide held unchanged for a whole recording is not found.
  A copy that can't be opened or decoded fails the job, saying so, and leaves the slides found
  before as they were.
- **Their words** (`slidetext.py`) are read by the reader that reads the names on a meeting's
  tiles, once for each slide; a slide shown again has the words of its first showing. Its line
  detector is run once over the whole slide at its own size (doubled first where the slide's
  longer side is under 1,000 pixels); each region it marks is grown back to the size of its
  letters, and pieces of one line are joined. Left out are regions the detector is unsure of,
  lines the recognizer is less than 0.7 sure of, lines without a letter or a digit, and single
  characters (on a shared screen mostly the pointer or a text cursor). The lines are put in
  reading order by cutting the slide where they leave a gap all the way across, the widest
  first: the title, then the columns, then down each column; a row of a table becomes one line,
  its cells two spaces apart. A capital I read as a small l is put right where that is safe.
  Where the reader's models can't be had (no network on their first use), the slides are kept
  without words and the job says so; finding them again reads them.
- **Where they are kept.** The pictures in the session's folder, `slides/slide-N-<batch>-<n>.jpg`
  (N the recording's number; each finding has a batch of its own, so a name is never used for
  another picture), and what was found in the sidecar, `slides`, by recording:
  `"slides": {"<recording id>": {"at": 1790000000000, "method": "…", "frames": 7200, "stepMs": 500, "reader": "…", "textError": null,`
  `"items": [{"id": "60000", "t": 60000, "end": 300000, "shot": 70000, "box": [64, 120, 1216, 700], "file": "slide-1-0c1d2e3f-0.jpg", "width": 1152, "height": 580, "again": null, "text": "…"}]}}`.
  `t` and `end` are the stretch the slide was up, in ms into the recording (the transcript's clock),
  `shot` the moment its picture was taken, `box` where it was in the kept copy, `again` the `id`
  of the slide's first showing for a slide shown again, `text` its words, a line of the slide to
  a line. The new pictures are written first and the sidecar last: a job that is cancelled or
  fails leaves the slides found before as they were, and its own pictures go. The sidecar's
  `slides` is kept as it is on disk, fields this version doesn't know included, and checked
  where it is read.
- **What they outlive, and what they don't.** Deleting the kept copy of the picture leaves them;
  they can't be found again then. A `session.json` that comes without one of the recordings (the
  phone's own, which hasn't the recordings made on the desktop, or an older copy) leaves its
  slides where they are, as it leaves its transcript: they are shown and searched again once the
  recording is back. They go with a recording the desktop takes back (a stream that ended before
  any audio came) and with a deleted session. They are the desktop's alone: nothing of them goes
  to the phone or into its backups, and `notes.md` and the Markdown and text exports are as they
  were without them.
- **Imported folders.** A session folder new to the library (by path, or in a zip) brings its
  slides' pictures along with its sidecar. Slides whose picture doesn't come are left out, and
  a recording none of whose pictures came is as if never looked at.
- **The page and the search.** `GET /ui/api/sessions/{id}` has them as `slides`, by recording,
  once they have been looked for: `{"at", "items": [{"id", "t", "end", "url", "thumb", "width",
  "height", "again", "text"}]}`, with `items` empty where none were found and without a slide
  whose picture isn't there. `GET /ui/api/sessions/{id}/slides/{recording id}/{file}` serves a
  picture as a JPEG, and with `?w=320` one 320 pixels wide for the scrubber (the decoder reduces
  it as it reads it, and the last few hundred are kept in memory). `?w=` does the same for a
  moment of the screen, `GET /ui/api/sessions/{id}/screen/{recording id}/frame?t=&box=&w=`. The
  search finds the words on slides whose picture is there, as hits of kind `slide` at the moment
  the slide went up (one for each showing), with the lines that matched as their text, as for a
  photo's words; so does the agents' `search`.

What was measured of finding slides and reading their words, on what and how, is in
[docs/EVALUATION.md](../docs/evaluation/summaries-and-slides.md#slides-from-a-screen-video) (and
[Words on slides](../docs/evaluation/summaries-and-slides.md#words-on-slides)).

## Agents (MCP)

AI agents, Claude Code among them, can use the library through the
[Model Context Protocol](https://modelcontextprotocol.io): read the meetings and do what the
session page does that loses nothing. It is off until Settings › Phone and agents › "Let agents in"
makes a token for them; the same place shows the address, the token and a command to paste,
makes a new token (the old one stops working) and lets no agent in any more.

```sh
claude mcp add --transport http audiocool https://this-server:8765/mcp --header "Authorization: Bearer <token>"
```

Where the server serves HTTPS with a certificate made here (`--https-self-signed`), the agent's
computer has to trust that certificate first: Settings offers it for download, and Claude Code
takes it from `NODE_EXTRA_CA_CERTS`.

**Tools.** Reading:

- `list_meetings`: newest first, each with its id, title, date, length, people, the start of its
  summary and how many action items; by words, by a person, by dates.
- `get_meeting`: the speakers (the name each voice goes by, where it came from, its share of the
  speaking, which on a server people sign in to only an admin's agent is told: [Each person's
  space](#each-persons-space)), the summary with its topics, decisions, open questions and
  action items (id, owners, due date, moment, quote, whether the transcript bears it out,
  whether it is marked as done), the notes, the page's address.
- `get_transcript`: a line for each speaker's turn, `[12:34] Name: words`, in pages (the answer
  says where the next starts); a stretch of time, one speaker, one recording.
- `search`: the library's search, each hit with its meeting, its kind, moment and speaker; the
  words on slides are among what it searches (kind `slide`).
- `list_action_items`: the action items of many meetings at once; by owner (or `nobody`), by dates,
  those marked as done or those still to do, with or without the ones the transcript doesn't
  bear out.
- `list_people`, `list_jobs`: the voice library and the names in the meetings (each person
  with their prints, their samples and whether they are recognized, `samples` and `recognized`);
  what the server is doing.

Doing, as the session page would: `name_speaker` (and `remember` the voice: the answer then
also says what was kept, `keptAs` `voiceprint` or `sample`, and where the person stands,
`recognized`, `voiceSeconds` of the `neededSeconds`; see [The voice library](#the-voice-library)), `rename_meeting`,
`mark_action_item` (done, or not done after all), `summarize`, `transcribe`, `tell_voices_apart`. Nothing deletes, and the tools say so to the
agent (`readOnlyHint`, `destructiveHint` false). On a server people sign in to, an agent also
reads the meetings others share with its owner, and changes none of those
([Sharing a meeting](#sharing-a-meeting)).

**The protocol.** Streamable HTTP in its simplest form: a POST of one JSON-RPC 2.0 message, or a
list of them, answered with JSON; notifications are answered 202; GET (an event stream) and
DELETE (a session) are refused, as there is neither. Methods: `initialize` (versions 2025-06-18,
2025-03-26 and 2024-11-05), `ping`, `tools/list`, `tools/call`. A tool that can't do what is
asked says why in its result (`isError`); an unknown tool or method is a JSON-RPC error.

**Who gets in.** The agent token, apart from the phone's pairing code, is needed from every
machine, this one too; `/mcp` answers machines on the network the way the phone API does, and
wrong tokens are slowed down as wrong pairing codes are. A web page can't use it: a request with
an `Origin` that isn't this server's is refused. An agent reads whatever it asks for, and one
that runs a cloud model sends that to its provider: making the token is that choice.

## API (phone)

Base URL `http://<PC address>:8765`. JSON in and out unless noted. Every `/api/v1` route needs
`Authorization: Bearer <pairing code>`; without it (or with a wrong one) the answer is
`401 {"error": "missing or wrong pairing code"}`. Errors are `{"error": "<message>"}` with 400
(bad input) or 404 (unknown session or file).

The pairing code is 8 characters from `ABCDEFGHJKMNPQRSTUVWXYZ23456789`, made on first run and
kept in the config file; the Pair page shows it and can make a new one. The QR code on the Pair
page contains `audiocool://pair?url=<url-encoded http://LAN-IP:8765>&token=<code>`; the LAN
addresses are the private IPv4 addresses (192.168/16, 10/8, 172.16/12) of real Wi-Fi/Ethernet
adapters, the one with the default route first.

**`GET /api/v1/ping`**

```json
{"app": "audiocool-desktop", "version": "1.0", "name": "Legion",
 "models": [{"id": "qwen3-asr-1.7b", "name": "Qwen3-ASR 1.7B", "default": true},
            {"id": "parakeet-tdt-0.6b-v3", "name": "Parakeet TDT 0.6B v3", "default": false},
            {"id": "parakeet-tdt-0.6b-v3-cpu", "name": "Parakeet TDT 0.6B v3 (CPU)", "default": false}],
 "summaries": {"id": "gemma-4-26b-a4b", "name": "Gemma 4 26B"},
 "streams": {"formats": ["pcm_s16le"], "max": 4}}
```

`summaries` is `null` until the summary model is downloaded (Settings). `models` lists the models
on offer, which are those there to run ([What is offered](#models)): on a fresh install, its
default model alone. It has another entry, `hybrid` or `pandemonium`, for each of those optional
models that is [set up](#speaker-by-speaker-optional).
`streams` says that a recording can be sent as it is made (below), in which formats, and how
many at once.

**`POST /api/v1/reply`** — body `{"prompt": "<text>", "maxTokens": 140}` → `{"text": "<the model's
reply>", "model": "gemma-4-26b-a4b"}`. The phone's summary prompts, answered by Gemma 4 26B as a
single user turn (temperature 0.3, top-k 40, top-p 0.95, thinking off, 32,768 tokens of context);
one at a time. 400 for an empty prompt, over 60,000 characters, or `maxTokens` outside 1–2048;
503 when the model isn't downloaded, or, on a server people sign in to, when it can't be
started just now away from the GPU of somebody's recording ("try again shortly"), or, on a
server set to wait for a GPU with room, when no GPU has had room for it for 20 seconds (also "try
again shortly"); 500 (with
the reason) when it fails. The first request after
a while loads the model, so allow a few minutes.

**`GET /api/v1/sessions`** — every session in the library, newest first.

```json
{"sessions": [{"id": "a1b2c3d4e5f6", "title": "Bio 101", "createdAt": 1790000000000, "updatedAt": 1790000000000,
               "recordings": [{"id": "r1", "durationMs": 3600000, "transcribed": true, "model": "qwen3-asr-1.7b"}]}]}
```

`transcribed`/`model` describe the transcript the desktop holds as its own: one it made, or a phone
transcript corrected in the web UI (then `model` is the phone's model id). A transcript that came
from the phone unchanged doesn't count.

**`PUT /api/v1/sessions/{id}`** — body `{"session": <session.json>, "files": {"recording-1.m4a": <bytes>, ...}}`.
Stores or updates the session and answers `{"needed": ["recording-1.m4a"]}`: the files listed in
`files` that the session references and that the desktop doesn't have at that size. Files the
phone doesn't list (e.g. a recording still in progress) are never needed; names in `files` that
the session doesn't reference are ignored. The phone's metadata (title, notes, recordings,
`updatedAt`) replaces what the desktop had, except that transcripts made on the desktop are
kept (the phone's transcript of such a recording is discarded; so are its speaker turns when the
desktop's transcript has its own), and a title edited on the desktop
is kept until the phone sends a different title than the one the edit replaced. Unknown fields are
kept. A renamed file (`recording-1.aac` → `recording-1.m4a`) is simply needed; the old file keeps
playing until the new one arrives and is then deleted. 400 for malformed sessions: `session.id`
must match the URL (letters, digits, `-`, `_`, max 64), files must be named `recording-N.aac` or
`recording-N.m4a`, recording ids unique, numbers numeric. A transcript line whose word timing
(`w`, `we`) doesn't fit it, as a line corrected in desktop 1.1.0 can be on the phone, is not
refused: the line is kept and only its word timing dropped. On a server people sign in to, a
session that has been moved from the person's Library into a team's (the web UI's Team
libraries) is answered 404, as one the desktop doesn't have, and isn't made again in their
Library: the phone keeps its copy.

**`PUT /api/v1/sessions/{id}/files/{name}`** — raw bytes (any content type) → `204`. The name
must match `recording-\d+\.(aac|m4a)` (else 400) and be a file of that session (else 404; 404
also for an unknown session). The body is streamed to a temporary file in the session folder,
synced and renamed into place, so a few hundred MB need no memory and an interrupted upload
leaves the previous file untouched (a `Content-Length` mismatch is a 400). If the new audio's
length differs from the audio a desktop transcript was made from by more than 2 s, that
transcript is dropped.

*Extension (not in the original contract, ignored by clients that don't use it):* photos attached
to notes travel the same way. List them in `files` (`"photo-<id>.jpg": <bytes>`) and they show up
in `needed` like recordings; upload them with this route. Only names matching
`photo-[\w-]+\.(jpg|jpeg|png|webp)` that a note's `photo` refers to are accepted. A photo no note
uses any more is deleted when the session is next sent, as the app's backup does.

**`POST /api/v1/sessions/{id}/transcribe`** — body `{"model": "<id>" | null, "recordingIds": [...] | null}`
(the body may be empty) → `202 {"jobs": [{"id": "5f2c9a0e1b7d", "recordingId": "r1", "model": "qwen3-asr-1.7b", "status": "queued"}]}`.
`null` model = the default model; `null` recordings = every recording whose audio is uploaded.
400 for an unknown model or recording, for a listed recording whose audio isn't uploaded yet, or
when no recording has audio; 404 for an unknown session. Asking again for a recording and model
that are already queued or running returns that job (its status may then be `running`).

**`GET /api/v1/sessions/{id}`**

```json
{"session": {"version": 1, "id": "a1b2c3d4e5f6", "...": "session.json, with each recording's transcript replaced by the desktop's when there is one"},
 "transcriptModels": {"r1": "qwen3-asr-1.7b"},
 "jobs": [{"id": "5f2c9a0e1b7d", "recordingId": "r1", "model": "qwen3-asr-1.7b", "status": "running", "progress": 0.42, "error": null}]}
```

`jobs` holds, for each recording that has jobs, its queued or running jobs if there are any, and
otherwise its newest job (so a failure that a later job fixed doesn't linger; the web UI's Jobs
page keeps the full history). Status is `queued`, `running`, `done`
or `error` (a job cancelled in the web UI ends as `error` with `"error": "Cancelled"`). Jobs run
one at a time, oldest first, on a background worker; the queue is in SQLite, and a job interrupted
by a restart runs again. Each recording's `transcriptModel` in `session` matches `transcriptModels`
for desktop transcripts and is whatever the phone sent for its own.

Transcript segments are `{"s": <ms>, "e": <ms>, "t": "<text>"}`, from the start of the
recording's file, 2–20 s long, punctuated and cased.

A transcript by the optional `pandemonium` or `hybrid` model differs: its segments are lowercase
without punctuation (the hybrid's only where people talk at once), one speaker each, as short as one word, in the order they start, and those of people
talking at once overlap in time. Its recording carries `"speakers": [[<start ms>, <end ms>, <voice id>], ...]`,
one turn for each segment in the same order, and the session carries `"voices": [{"id": 1000}, ...]`
after any voices the phone sent: the fields the app writes for its own "who said what".

**`POST /api/v1/imports?name=<file name>`** — *an addition to the original contract.* Raw bytes
of any audio or video file (any content type) →
`201 {"id": "0f3a9c2e7b1d", "title": "Standup 30 Nov", "created": true, "jobs": [{"id": "5f2c9a0e1b7d", "recordingId": "4be0a1c93d77", "model": "qwen3-asr-1.7b", "status": "queued"}]}`:
a new session with one recording, stored as described under Import above. `name` (required,
URL-encoded) is the file's name; the title is the name without its extension. By default the
recording is queued for the default model, as if `transcribe` had been called; `transcribe=0`
queues nothing and `jobs` is empty. `modified=<epoch ms>` gives the file's modification time,
which dates the session when the media holds no creation time (without it, the time of the
upload). The body is streamed to disk like the other uploads, 4 GB at most. A file that was
imported before (same SHA-256) answers `200` with the session it made then, `"created": false`
and no jobs. 400 for a file that isn't audio or video (a playlist or concat script, which only
names other files, is refused too), has no audio stream or can't be decoded, for a missing
`name`, and for an empty or too large body.

### Streams: a recording sent as it is made

*An addition to the original contract.* A stream is one recording on its way in, from anything
that can send while it records. Its one real operation is "append these bytes at this offset",
in small requests about four times a second, so a dropped connection costs nothing: the sender
asks where the stream is and carries on. The web UI's Record page uses the same routes, under
`/ui/api/streams`.

**`POST /api/v1/streams`** — body
`{"format": "pcm_s16le", "sampleRate": 48000, "channels": 2, "source": "Field recorder", "sessionId": null, "title": null}`
→ `201` with the stream's state (below), its `offset` 0. `format` is `pcm_s16le` (16-bit
little-endian PCM, channels interleaved), the only one for now. `sampleRate` is 8000 to 192000;
the audio is stored at that rate if AAC has it, else at the next AAC rate up (48 kHz at most).
`channels` is 1 or 2, and both are kept. `source` (up to 200 characters) says what is recording.
With a `sessionId` the recording is added to that session (404 if there is none); without, a
session is made for it, called `title` or, like the phone's, after the day and time. From this
moment the session is in the library, with the recording as `recording-N.aac` and no length yet.
At most four streams run at once (400 for a fifth). 400 for any other format, rate or channel count.
A stream of two channels may say what they are, `"channelRoles": ["recorder", "meeting"]` (or
the other way round): the microphone of whoever records, and the sound of the meeting they are
in. Who is who then knows that person's voice ([The microphone](#the-microphone)). Anything else
there is a 400; left out, the channels are just channels.

**`PATCH /api/v1/streams/{id}?offset=N`** — the raw body is the next piece of PCM and `N` the
number of bytes sent before it → `200` with the state. The piece is encoded and appended to the
recording at once. If `N` isn't where the stream is, nothing is written and the answer is
`409 {"error": "wrong offset: …", "offset": <where it is>, "durable": <bytes>}`: send again from
`offset`. That is the whole of resuming, whether an answer was lost, the connection dropped or
the server was restarted. A piece must be whole samples (a multiple of 2 bytes × channels) and
at most 30 s long, a stream at most 12 hours (400 otherwise). **No body is a keep-alive**: the
state comes back and the stream stays open (`offset` may be left out). 404 once the stream has
ended. `?lines=K` says the sender already has the first `K` live lines, so only later ones are sent.

The state, which `GET /api/v1/streams/{id}` also gives (and `GET /api/v1/streams` lists the
streams that are running):

```json
{"id": "9c41d07be2a35f68", "sessionId": "0f3a9c2e7b1d", "recordingId": "4be0a1c93d77",
 "offset": 1152000, "durable": 1126400, "channelRoles": ["recorder", "meeting"],
 "picture": {"fps": 2, "maxBytes": 2097152, "maxWidth": 1920, "frames": 23},
 "lines": [{"id": 0, "s": 420, "e": 3980, "t": "Let's start with last week's numbers."}],
 "buffer": "And then the", "bufferStart": 4600, "lagMs": 900,
 "live": {"state": "ready", "model": "Qwen3-ASR 1.7B", "error": null},
 "notSpeech": {"on": false, "share": 0.08, "stretchMs": 60000}}
```

`offset` is how many bytes the server has; `durable` how many of them are synced to its disk in
frames that play (within about a second of `offset`; a sender that keeps what it sent after
`durable` can always resume). `lines` are the live text's settled lines, times in ms from the start
of the recording; `buffer` is the phrase still being said, which may change, and `bufferStart` where
it began; `lagMs` is how far the live text is behind the audio. `live.state` is `loading`, `ready`,
`failed` (with `error`; the recording goes on) or `off`. On a server set to wait for a GPU with room
("Waiting for room instead", under Hosting), a `loading` live text whose model waits for one, or
that waits for a job that does, has `live.waiting`, a line for people saying so ("Waiting for room
on a GPU: 9.1 of the 12.0 GB it needs are free"); the recording goes on meanwhile. `notSpeech` says
whether most of the stream's sound for the last minute hasn't sounded like speech to the live text
([When most of the sound isn't speech](#recording-a-meeting)): `share` is the part of the last
`stretchMs` of what the live text heard that was sound loud enough to count (no more than 8 dB under
the stream's speech so far) it didn't take for speech, null until that much has been heard, and `on`
is the notice the Record page shows, on above half and off again below 35 %. It is null while no
live text hears the stream (`live.state` other than `ready`, or the live text stopped), and while
its detector has heard less than all but the last 15 s of the stream's audio (so that it says
nothing of the sound as it was a while ago). `channelRoles` is what the stream said its channels are
(null: nothing). `picture` says whether this server keeps pictures of the sender's screen and how
(below), with how many it has; null when Settings says not to keep a video's picture, and then a
sender needn't send any.

**`POST /api/v1/streams/{id}/frames?at=N`** — the raw body is one picture of what the sender has
on its screen, a JPEG, WebP or PNG of at most 2 MB and 4096 pixels a side, taken `N` ms into the
recording on the recording's own clock (pauses not counted) →
`200 {"kept": true, "frames": 24, "at": 12000}`. One picture is kept for each half second of the
recording: another for a half second that has one, or for an earlier one, isn't kept
(`"kept": false`), so a picture sent twice is harmless. A picture from more than 2 s beyond the
audio that has arrived is answered `409 {"error": "…", "durationMs": <how far the audio has got>}`:
send it again once the audio has. 400 for anything that isn't such a picture. The pictures wait
beside the audio as they arrive, survive a restart of the server with the stream, and are made
into the reduced copy of the recording's picture ([The screen](#the-screen)) by the job that reads
the screen, queued when the stream ends: a moment with no picture shows the one before it.

**`POST /api/v1/streams/{id}/finalize`** → the state. Settles the open phrase now instead of at
the next silence; for a sender that pauses.

**`POST /api/v1/streams/{id}/notes`** — body `{"text": "Budget is due on Friday", "offsetMs": 61200}`,
or `{"mark": true, "offsetMs": 61200}` to mark the moment without writing anything →
`201 {"note": {"id": "…", "text": "…", "createdAt": …, "recId": "…", "offsetMs": 61200}}`. The
note goes into the session as the phone writes its notes, linked to `offsetMs` of the recording
(left out: where the stream has got to); a mark is a note with the phone's text for one, "★ Marked".

**`POST /api/v1/streams/{id}/end`** →
`{"id": "…", "sessionId": "…", "recordingId": "…", "durationMs": 360021, "closed": "ended", "discarded": false, "frames": 720, "jobs": [{"id": "…", "recordingId": "…", "model": "qwen3-asr-1.7b", "status": "queued"}]}`.
The recording becomes `recording-N.m4a` without being encoded again, gets its length, and is
queued for the default model, as if `transcribe` had been called; `frames` is how many pictures
of the screen came with it, and with any, the reading of the screen is queued after the
transcription (not listed in `jobs`). Asking again gives the same answer. A stream that never
got any audio leaves no recording (`"discarded": true`), nor its pictures, and no session either
if the session was made for it and holds no note.

A stream nobody has sent to for ten minutes ends by itself (`"closed": "idle"` in the sidecar),
with the same result. A server that stops while a stream runs leaves a recording that plays up
to its last whole frame; at its next start it picks the stream up under the same id, at the
offset the disk bears out, and waits out what is left of the ten minutes for the sender.

The web UI has one route of its own beside these, not in the phone API:
**`POST /ui/api/streams/{id}/capture`** — body
`{"how": "track", "recordingMs": 61200, "lostMs": 0, "filledMs": 0, "worstMinuteMs": 0, "gaps": 0, "places": []}`,
what the Record page measured of how much of the sound reached it, all of it so far: how it read
the sound (`track` or `graph`), how long it has been recording (pauses left out; the time the
microphone was muted is in it, as its silence is in the recording), how much of that is missing,
how much of that it put back as silence, the most that went missing within any one minute of the
recording (what the page warns of while it records; a page from before it measured that leaves
it out, and it is taken as 0), how many times it saw sound go missing, and where it put the
silence (`[[ms into the recording, ms long], …]`, 200 at most) → `{"capture": …}`, the report
kept. It is kept in the sidecar with the stream's record (`capture`); a report covering
less time than the one kept came late and is let go. The session page's recordings carry
`delivery`, what that and the server's own check (the time recorded against the sound that
arrived) make of it.

### Differences from the original contract

None in request/response shapes or status codes. Choices the contract left open:

- The pairing code is accepted in any letter case and with spaces or dashes. After 10 failed
  attempts in a minute from one address, that address's wrong guesses are answered one at a time,
  a second apart (still 401).
- An unknown recording id in `recordingIds` is a 400 (bad input), not a 404.
- `transcribe` answers with the existing job (possibly `running`) for a recording and model that
  are already queued or running, instead of queuing a duplicate.
- `GET /api/v1/sessions/{id}`: `jobs` is each recording's current state (its active jobs, else
  its newest job) rather than the full history; `session` carries the title as the desktop has it
  (a title edited in the web UI wins until the phone renames the session) and `transcriptModel`
  on each transcribed recording.
- Times above the year 9999 are rejected as bad input.
- Addition: `files` and the upload route also accept note photos (see the extension above).
- Addition: `summaries` in `ping`, and `POST /api/v1/reply` (summaries for the phone), whose
  503 on a server people sign in to may also mean "try again shortly" (the GPU is the live
  text's of somebody's recording), as it may on a server set to wait for a GPU with room (no GPU
  has room for the model just now).
- Addition: `POST /api/v1/imports` (any audio or video file as a new session).
- Addition: `voices` on the session and `speakers` on a recording in `GET /api/v1/sessions/{id}`,
  for transcripts by the optional `pandemonium` and `hybrid` models, which are then also listed
  in `ping`.
- `models` in `ping` lists only the models that are there to run ([What is offered](#models)),
  not every model the server knows. A model that isn't listed can still be named in
  `transcribe`, as before, except on a server that downloads no model (on a models volume),
  which answers 400 with an `error` saying it isn't on the server.
- Addition: `nameSource` on a voice whose name a machine gave, and `speakersFrom` on a recording
  whose speaker turns were made from a meeting's screen ([Who is who](#who-is-who)). Voices named
  on the desktop carry their `name`, as the app writes it.
- `jobs` lists transcriptions only: the jobs that read a screen, match voices, find slides or
  write a recap are not the phone's business.
- On a server people sign in to, `PUT /api/v1/sessions/{id}` for a session moved from the
  person's Library into a team's is a 404 (unknown session) and makes nothing, so that the phone
  sending it again doesn't make a second copy of it.
- The slides found in a recording's picture ([Slides](#slides)) are the desktop's alone: nothing
  of them is in `session.json` or in any answer of the phone API, which is unchanged by them.
- Addition: a session with a recap made on the desktop ([The recap](#the-recap)) carries it as
  its `summary`, with `origin: "desktop"` and the lists `topics`, `decisions`, `actions` and
  `questions` beside the fields the app reads; the phone's own summary is not kept beside it.
  An action item marked as done on the desktop is last among the `actionItems` strings, and
  starts with `Done: `.
- Addition: the streams routes, and `streams` in `ping`. A recording that is streaming in, or
  whose transcription hasn't run yet, shows its live text as `transcript` (with a
  `transcriptModel` such as `live-qwen3-asr-1.7b`) in `GET /api/v1/sessions/{id}`, but it
  isn't listed in `transcriptModels` and counts as not `transcribed`: it is not a transcript the
  desktop has made.
- Addition: `channelRoles` when a stream is started, and the pictures of a sender's screen
  (`POST /api/v1/streams/{id}/frames`, `picture` in a stream's state, `frames` in the answer to
  `end` and in the list of streams), for a meeting recorded with its screen.
- Addition: `waiting` in a stream's `live`, on a server set to wait for a GPU with room, while the
  live text's model waits for one.
- Addition: `notSpeech` in a stream's state, whether most of its sound for the last minute hasn't
  sounded like speech to the live text (null without live text). The phone doesn't send streams,
  and a sender that doesn't know it can leave it unread.
- With HTTPS switched on (see Hosting), the phone API is served over HTTPS only.
- With sign-in through a provider switched on ([Signing in with a provider](#signing-in-with-a-provider)),
  the phone API takes as its bearer token either a token from the provider or the person's own
  pairing code, which has 16 letters, not 8. Either one opens only that person's space
  ([Each person's space](#each-persons-space)). There, a session id that is another person's is
  a session that doesn't exist: a `PUT` with it makes a new session of the caller's own.
  `streams.max` in `ping` is the person's own limit (2). A pairing code that has lapsed is
  answered as a wrong one (401), and `transcribe` naming a model the server doesn't have is a
  400. The shapes and status codes are as they are otherwise, with 403 for a person outside the
  deployment's groups and 503 while the provider's keys can't be had.
- "Localhost only" for the web UI means requests from this computer: loopback, or one of the PC's
  own addresses (e.g. opening `http://192.168.x.x:8765/` on the PC itself).
- On a server with pairing off ([Without phones](#without-phones): `--no-pairing`,
  `AUDIOCOOL_PAIRING=off`), every `/api/` route answers
  `403 {"error": "pairing with a phone is off on this server"}`, whatever the request carries
  (the code of a phone paired before, a provider's token, or none), and does nothing. 403 rather
  than 401, which the app takes for a wrong code and asks to pair again: the app shows a 403 as
  "The desktop reported an error (HTTP 403)" with the server's words.

## Web UI

Served at `http://localhost:8765/` to this computer only (loopback or the PC's own addresses,
with a matching `Host` header, so other sites can't reach it through DNS rebinding); requests that
change something must carry an `X-AudioCool: 1` header (a cross-site page can't send it without a
CORS preflight, which is never approved). `--remote-ui` serves it to other machines too, with no
login ([Hosting it on a server](#hosting-it-on-a-server)). Plain HTML/CSS/JS in
`audiocool_desktop/static`, no build step, no CDN: it works offline.

- **Record**, the page it opens on: a microphone picker, one button to start and to stop, pause,
  a level meter for each channel and the time recorded. It asks the browser for the microphone
  as it is (two channels; echo cancellation, noise suppression and automatic gain off) and shows
  what the browser gave: how many channels, at what rate, from which microphone, and whether any
  of that processing was left on. "Test the microphone" opens it without recording. The live
  transcript shows the settled lines and, lighter, the phrase still being said; a quiet line
  under it says which model writes them and which makes the transcript that is kept. A note typed
  while recording is linked to the moment its first letter was typed, and "Mark" marks a moment
  without writing anything; both go into the session as the phone's notes do. Stopping opens
  the session, where the recording is being transcribed with the default model. The recording
  goes on while other pages are open (the navigation shows its time), and a tab that is closed
  ends it, saved. Where the browser won't give the page the microphone (plain HTTP on another
  machine), the page says why and what to do. How many channels arrive is up to the browser and
  the microphone, which is why the page shows it. Above the button it offers *The microphone* or
  *A meeting on screen* ([Recording a meeting](#recording-a-meeting)); for a meeting it says what
  to choose in the browser's dialog for the sound to come along, and that a window or the screen
  brings everything the computer plays, asks about headphones, and while recording shows a small
  view of what is shared beside a level for *You* and one for *Meeting*, and says what sound came
  with it. While most of the sound of the last minute hasn't sounded like speech to the live
  text, it says so ([When most of the sound isn't speech](#recording-a-meeting)); while a meeting's
  recorded sound is nothing at all, it says that, and what to check ([When the meeting's sound is
  silent](#recording-a-meeting)).

  *Every sample.* In Chrome and Edge the microphone by itself is read straight from its track
  (`MediaStreamTrackProcessor`, in a worker: `pcm-reader.js`), with no audio graph in between;
  elsewhere (Firefox, Safari), and wherever a meeting's sound is recorded (beside the
  microphone, with which it has to stay in step, or alone, where a source that hands nothing
  over has to be silence while the time goes on), it goes through an audio graph into a capture
  node (`pcm-worklet.js`) that has no outputs. That matters: the page used to end its graph in
  the loudspeakers at a gain of zero, and Chrome runs a graph whose output has been silent for
  30 s from a timer instead of the sound card; on a computer whose timers wake late (a Windows
  laptop) that timer misses beats, and each beat missed throws away a 10 ms buffer of the
  microphone, heard as clicks and crackle, and the recording comes out short. A node without
  outputs keeps the sound card running the graph. A graph that has just started can stand still
  for a couple of seconds although it says it is running, so one is started as soon as a meeting
  is chosen, and a recording's clock (and its picture's) starts only once the sound comes at its
  pace. The page measures what arrives against the time that has passed (and, reading the track,
  against each buffer's own moment of capture), all through the recording: where sound is being
  lost now it says so there and then (and once that stops, quietly, that some was lost earlier),
  as it does where no sound comes at all or the browser says the microphone is muted; it puts
  back what the track says is missing as silence, so that the recording keeps the meeting's time,
  and tells the server, which keeps it with the stream's record. The session page then says that
  the recording is missing part of its sound, how much, and where it is silence in its place: it
  says so where half a second or more was put back as silence, or went missing within any one
  minute (what the page warns of, whatever the recording's length), or where the sound that
  arrived is short of the time recorded by more than half a second and a hundredth of it, and
  then gives the figure ("less than a second" where what is missing at the end is under half of
  one). While it records, the page promises that the session will say so only where one of the
  first two holds, since they can't be undone by the recording going on; a hundredth of the
  recording so far can be less than a hundredth of the whole, so where that is all, the page says
  that some sound went missing earlier and promises nothing. It says "where" only where it put
  silence in (never through an audio graph). A microphone muted from the moment it was opened
  is silence in the recording from the start until its sound comes. The test
  (*Test the microphone*) says whether all of the microphone's sound has arrived over the time it
  has been open (the time it was muted left out); a minute or more makes a fair test. A recording
  made before the page measured this is judged by the time its stream ran against the sound it
  holds, which can't tell sound lost from a pause, and says so.
- **Library**: sessions grouped by date with duration, note count and transcription status
  (live progress while transcribing, and "Recording" while one is streaming in). On a server
  people sign in to it has more lists, and **Select** (below, under Teams and sharing).
- **Search** (top bar, or press `/`): every word must match, case- and accent-insensitive, in
  notes, transcripts, titles and text read from photos; hits are highlighted, and clicking one
  opens the session and plays from that moment.
- **Session**: the transcript is the page, read as a conversation: who is speaking once a turn
  ("Speaker 1", or the voice's name; click it to name the voice, and "Hear them" there plays a few
  seconds of the voice, another moment of it each time, without moving the transcript), with their
  colour down the turn, and the time of each paragraph in the margin. A click on a line or a time
  plays from it; the line and the word being said are marked and followed during playback
  (scrolling by hand stops following, and "Back to" returns to the playback). Double-click a line
  to correct its words (Enter saves, Esc cancels). A line's pencil, in the margin beside the row
  where it ends, opens its menu: its words, and [who said it](#who-said-a-line). It shows for
  the line the pointer is on, and stays with it while the pointer crosses other lines on the way
  to it; on a touch screen, for the line last tapped; and for the keyboard, at each line's pencil
  in turn (Enter opens the menu, the arrows go through it, Esc puts it away). A right click on a
  line opens the menu too. The player is docked at the bottom
  of the window: note markers on the seek bar (hover for the note, click to play from just before
  it), speed, Follow, the keyboard (`Space`, `←`/`→`), and for a meeting recorded on the Record
  page what to hear of its two channels ([The microphone](#the-microphone)). Beside the transcript is a panel of
  tabs: **Summary** and **Actions** ([The recap](#the-recap)); **Speakers**, each voice with its
  name, where the name came from, its share of the speaking, the names waiting to be confirmed and
  the screen's evidence ([Who is who](#who-is-who)); **Stats**, who spoke how much (time, words,
  turns, words a minute) and who started while somebody else was speaking ([Talking at
  once](#talking-at-once)), which with the shares and the transcript's marks of it are for the
  admins alone where people sign in ([Each person's space](#each-persons-space)); **Notes**,
  where the session has notes, with their moments, photos of slides and the text read from them;
  and **Details**, about the transcript, the screen and the recording. What to know about a
  transcript (the model's limitations, stretches with sound but no words, somebody not in the
  recording) is a line each above it, and each can be put away. The title is editable in place;
  "Transcribe" with a model picker (which shows a model's limitations when it is picked) and live
  progress, copying the folder's path and deleting are in the "⋯" menu; export as Markdown, plain
  text or SRT, with the summary, the speakers (how much each spoke, for those the Stats tab is
  shown to) and the limitations.
  On a wide window the page fits the window: the title, the notices, the panel and the player stay
  where they are and the conversation scrolls in its own card (Page Up and Down, Home, End and the
  up and down arrows scroll it). At phone width the page scrolls, and the transcript and the
  panel's tabs are tabs of their own.
- **Import**: audio and video files and phone backups, by drag and drop (several files at once,
  with upload progress) or by a path on this computer (nothing is uploaded, so the quick way for
  big files); a switch for transcribing new audio straight away; the new session opens when its
  file is in. On a server people sign in to, files are uploaded, and **Where they go** offers the
  person's own Library or one of their teams' libraries (`#/import?team=<id>` chooses that team):
  a file uploaded into a team's library is the team's from the start (`?team=` of the upload),
  never in the person's own Library. For their own, **Who can see them** offers what the Record
  page's **Who can see it** does (`?sharing=`); a file imported before keeps its session as it is.
- **Pair** (QR code, code, LAN URLs, new code, firewall help), **Jobs** (a group for each meeting:
  its transcription and what followed it, such as reading the screen, telling voices apart and
  writing the summary, as steps in the order they ran, each with its progress, model and time; a
  meeting at work, waiting or failed is open on its steps, a finished one is one row that opens
  with a click; cancel a step, or all of a meeting's waiting and running ones: a summary being
  written stops at once, its model stopped with it), **Settings**, in sections, one shown at a
  time and each at an address of its own (`#/settings` for the first, `#/settings/<section>` for
  the others), with a menu of them at the side that is a row of tabs on a narrow window: **You**
  (who is signed in, with Sign out; your name for the meetings you record; names and terms),
  **Transcription** (default model, the model for live text, and a line for each speech model
  that opens on what it is and its limitations), **Voices** (Who is who: keeping a video's
  picture and telling voices apart; the voice library, a line for each person that opens on
  what is kept of them (each print and sample with its speech to play and how its sound was),
  the ways they are known (each to play), the other meetings their voice is named in (to listen
  to, and keep too or instead), their picture, Rename and Delete),
  **Summaries** (the summary model and whether it summarizes a session by itself), **Phone and
  agents** (until when the pairing code works, and whether agents are let in:
  [Agents (MCP)](#agents-mcp)), **People** (an admin's alone: everybody's space on the server)
  and **This computer** (**This server** where people sign in: the name shown to the phone, the
  library folder, the version). The Save of any section sends what changed in every section, so
  a change left in a section not shown isn't lost; each section saved says so. A hint is a line,
  with the rest of what there is to say under its "More".
- **Your account**, on a server people sign in to: the person's initials at the very end of the
  bar open its menu, with their name and username, whether they are an admin, the teams they are
  in (the way to the Teams page), Settings, and **Sign out**. Escape, a click elsewhere or the
  keyboard going on past it closes it; the arrow keys, Home and End go through it.
- **Teams and sharing**, on a server people sign in to ([Each person's space](#each-persons-space));
  the single-user app shows none of it. **Teams** is the people icon at the end of the bar, and
  the menu of the person's account and Settings › You say which teams the person is in, with a
  link to it. Each team says how
  many are in it and whether the person owns it; opened, it lists its people, its owners first.
  An owner adds a person found by name or username among the logins of the server (Enter adds
  the one person found for what is typed, and nobody where more than one is), makes somebody an
  owner or not, and takes somebody off; anybody can leave. What the server refuses
  (a team keeps one owner at least, a team's name that is taken) is said under it in the
  server's own words. **Make a team** is there where the server lets the person make one, who
  is then its first owner. A team that a person's sign-in doesn't name yet says that it counts for
  sharing from their next sign-in. An admin sees every team, under "Other teams on this server",
  and can delete one. Where the server doesn't manage teams, the page lists the groups the
  sign-in service names the person in. A team with meetings in its library isn't deleted, and the
  page says so under it in the server's words. The **Library** has a tab for **Yours**, one for
  each of the person's teams' libraries, **Shared with you** and **Shared by you**. **Shared with
  you** lists each shared meeting with whose it is, whether it is shared with the person or with
  one of their teams (and who shared it, where that isn't its owner), and **Can view** or **Can
  edit**. It is by date, or by who shared each (**By person**) or by the way each came (**By
  team**: "With you directly" first, then each team and group), with a choice beside the title
  filter of one person's or one way's alone; the address keeps both
  (`#/library/shared?by=team&only=...`). **Shared by you** lists the person's own meetings that are
  shared, under each team, group and person they are shared with, with **Can view** or **Can
  edit**, each opening its page. A team's library (`#/library/team/<the team's id>`) lists its
  meetings by date, each with who put it there ("added by Ada Example"), and says what the person
  may do with them; one opens at `#/shared/<the team's key>/<id>`, where the line under its date
  says so ("research's · in the team's library · you can edit it · added by Ada Example, Dec 21,
  2026"). Everybody on the team has there what an editor of a shared meeting has (below), and also
  transcribes it again, tells its voices apart and reads its screen again, which there go by the
  team's own voice library, nobody's; who said a line, the names suggested and "Remember this
  voice", which go by a person's, are nobody's there. Its owners and the server's admins also have
  **Move…**, **Share** (beyond the team) and **Delete**. With **Select**, the sessions of the
  person's own list, and of a team's for its owners and admins, are ticked one by one or all those
  shown at once, and a bar over the list offers **Share with…** (a person or a group, as viewers or
  as editors: whom each is shared with already keep it as they have it), **Stop sharing with…** (one
  of those they are shared with, each with how many of them) and **Move to…** (the person's own into
  one of their teams; a team's into another of the person's teams or into **My Library**), and in
  the person's own list **Move to suggested teams** (each ticked into the team suggested for it, by
  the people named in it: [A team suggested for a meeting](#a-team-suggested-for-a-meeting)). The
  server does each session on its own, and the bar says what was done ("research can edit 2 sessions
  now") and, for each it refused, why, in its words ("“Live call”: It is being recorded: move it
  once its recording has ended."). A meeting's own page has **Move to a team…** for its owner, and
  in a team's library **Move…** for the team's owners and admins; moved, it opens at its new
  address, and a page left open on it in the team's library says that it isn't there any more. A
  meeting of the person's own with a team suggested for it says so above its transcript ("4 of the
  5 people named are on research"), with **Move to research** and **Not this one**, and its row in
  the Library says "Suggested: research". A
  shared meeting opens at `#/shared/<space>/<id>`, and every request its page makes goes to
  `/ui/api/shared/<space>/<id>/...` (any other address under `#/shared/`, one with `..` in it
  say, is no page and asks for nothing); a line under its date says whose it is and what the person
  can do ("Ada Example's · shared with research · you can edit it"). Somebody who can view it
  plays it, reads it and exports it, and sees nothing that would change it: no pencil on the
  lines, names that aren't buttons, no questions about names, the action items' ticks shown but
  not to be ticked (pointing at one says why), no Transcribe, Summarize or Find the slides, no
  "⋯" menu. An editor changes its title, the words of its lines (in a line's menu, or with a double
  click), what its voices are called in it, and its action items, and has its slides found or its
  summary written again. They have no Delete, no Share, no "Remember this voice", no Cancel for its
  jobs, no folder path and no deleting of its screen's picture, and nothing that goes by its
  owner's voice library: no Transcribe, no telling the voices apart, no reading the screen again,
  no names suggested or to confirm, and no "Somebody else said this" in a line's menu. Their field
  for a voice's name says that a name given there is for this meeting alone, and has **Take back
  this name** only on a name given by somebody the meeting is shared with, which gives the voice
  the name it had before. Such a name says "Named by somebody it is shared with", to its owner too,
  and a name its owner gave says "Named by its owner" to anybody else. Where a share is taken away,
  a page open on it says at once (at its next refresh) that the meeting isn't shared with them any
  more, and shows nothing of it. Search finds words in shared meetings and in the person's teams'
  libraries too, each opening its page there. **Share**, on a meeting's page for its owner and for
  an admin, says how many it is shared with; its panel lists the people and groups with **Can view**
  or **Can edit** and a way to take each off, and adds a person (the same search of the logins, and
  Enter the same way; a group is chosen with a click) or one of the person's own groups. Its owner
  is shown the admins' visits to it: the latest under the date ("Opened by an admin: Boss Example,
  Dec 18, 2026 · 3:12 PM"), and in the panel a line for each admin and day, with how many visits
  ("Boss Example, 3 times on Dec 18, 2026, the last at 3:12 PM"). On the **Record** page, **Who can
  see it** offers *Only me* (as it starts every time), or one of the person's groups as viewers or
  as editors: the teams first, then their other groups, and the users group last, as "Everyone with
  a login here" (the admins group isn't offered: admins open every meeting anyway, and its owner is
  shown). Two groups of one name, here and everywhere a group is named, are told apart by the group
  each is under ("ops (/departments)"). The choice goes with the new stream (`sharing` in
  `POST /ui/api/streams`), and counts from when the recording ends: until then the meeting is shared
  with nobody, and the words beside the choice say so. When the recording ends, its page asks once
  more, "Who can see this meeting?", with what was chosen: **Keep it**, or change it and **Save**.
  Somebody it was shared with by name meanwhile keeps it whatever is chosen, and the page names them
  ("Only me and Grace Example"). Above it, **Where it goes** offers *My Library* or one of the
  person's teams' libraries (`#/?team=<id>`, from a team's list, chooses that team): a meeting
  recorded into a team's library is the team's from the start and never in the person's own Library
  (`team` in `POST /ui/api/streams`), so **Who can see it** isn't asked, nor is the question as it
  ends, and its page opens at the team's address. An admin's "People on this server" has
  **Meetings** for each person: their meetings by date and length, without titles, each opening the
  meeting's page as an admin, which its owner is then shown.
- Dark unless chosen otherwise: the button in the top bar switches between dark, light and the
  system's setting, and the browser keeps the choice (Keycloak's sign-in pages in AudioCool's look
  read it too, where they are at the app's address). Works at phone width.

| | |
|---|---|
| ![Library](docs/screenshots/library-light.png) | ![Library, dark](docs/screenshots/library-dark.png) |
| ![Search](docs/screenshots/search-light.png) | ![Session, dark](docs/screenshots/session-dark.png) |
| ![Photos of slides](docs/screenshots/session-photos-light.png) | ![Jobs, dark](docs/screenshots/jobs-dark.png) |
| ![Pair](docs/screenshots/pair-light.png) | ![Jobs](docs/screenshots/jobs-light.png) |

All screenshots (light and dark, plus one at phone width) are in
[docs/screenshots](docs/screenshots); they come from a demo instance on port 8790, filled through
the phone API with `tools/fake_phone.py`, using LibriSpeech recordings (CC BY 4.0) of
public-domain books.

## Tests

```sh
./run.sh test                 # everything, ~15 s with the GPU
./run.sh test -m "not slow"   # without the real speech model
```

They cover the API (auth on every route, every endpoint, validation and error codes), uploads
(the needed-files logic, renames, atomic replacement, an interrupted upload, a 320 MB upload
streamed through a real server while memory stays flat), the job lifecycle and queue with a fake
engine (order, deduplication, persistence across a restart, errors, cancel, falling back to the
CPU after a CUDA error), AAC decoding of both containers (files made with PyAV), importing audio
and video (what is copied, remuxed or encoded, channels, duplicates, both routes; every file is
made in the test), the web UI's API
(search, exports, edits, ranges, import, settings), the optional speaker-by-speaker model with a
stand-in for its worker process, who is who (names given, what they outlive and how they follow
a voice; the resolver's rules, conflicts included; a meeting drawn frame by frame, its tiles,
marks and labels found and read by a stand-in reader, speech measured against the marks,
speakers told apart by the marks alone, an imported video ending up named; the voice library
with tones for voices and a stand-in for the voiceprint model), talking at once (the places and
what came of them on turns and words written out by hand, what they are found in whichever way
the speakers were told apart, the counts for each person, and a meeting through the app: its
places kept with their level, counted, marked in the transcript, and found again when a line is
given to somebody else), the recap (an invented meeting
and a stand-in for the summary model: what is asked, a quote that isn't in the transcript, an
owner who didn't say it, a time that doesn't exist, due dates, a long meeting read in parts,
the phone's shape, the exports, an action item marked as done and still done when the recap is
written again, the job waiting for every other job, a model that writes far
too slowly refused with the reason), streams (the life of one, a piece sent at a stale offset, a
server killed in mid-stream and picked up again, one stopped in good order, a stream nobody
sends to, notes and marks, live text from the fake engine, jobs waiting meanwhile, the web UI's
routes and the phone's unchanged), a meeting recorded from a browser (its two channels, the
pictures of its screen sent as it records and made into the copy that is read, a server killed
meanwhile; the person recording told by the microphone, the levels at which a moment is theirs,
a voice on both channels not taken for them, their words not given to the participant marked on
the screen, "Your name" and what follows a change of it), the ADTS writer (frames, channels, a file cut short, a writer
taking over another's file), the phrase finder and the speech detector a stream keeps (against
the whole-file detector, on the JFK clip), hosting (other machines refused without the switch
and served with it, the Host rule, the banner's warning, a self-signed certificate and a real
HTTPS server using it), and one end-to-end run of the phone's calls with
the real default model on a short real clip (JFK's "ask not what your country can do for you",
public domain, `tests/data/jfk.m4a`). The pages' own rules for teams and sharing (what each part
in a meeting lets a person do, where a shared meeting's page asks for it and which addresses are
one, the words for whose it is and for the admins' openings, groups of one name told apart, what
Enter in a search for people adds, the question of who can see it, with each recording starting
at only me, what the Record page sends for it, and what an editor is offered of naming voices and
saying who said a line) are run in Node where it is installed (`tests/test_sharing_pages.py`).

The Record page itself is checked in a real browser by `tools/record_check.py` and, for a
meeting on screen, `tools/meeting_check.py` (below), which are not part of the suite: they need Chrome.

## Tools

- `tools/benchmark.py`: speed and WER on TED-LIUM long-form talks or your own audio.
- `tools/fake_phone.py`: plays the phone against a running server (send a session with notes,
  upload, transcribe, print the transcript), handy for trying the API.
- `tools/screenshots.py`: screenshots of every page, light and dark (needs `pip install playwright`
  and `playwright install chromium`).
- `tools/record_check.py`: records through the Record page in headless Chrome with a fake
  microphone (a generated stereo WAV), against a server with the fake engines, then checks the
  session that came out: the recording's channels, rate and length, the note and the mark and
  their moments, the live text and the job's transcript. Then, with a microphone that plays a
  tone without a break (and a meeting whose sound is another), the microphone alone and a meeting
  on screen are recorded for 50 s each in a Chrome whose page processes have timers that wake up
  to 15.6 ms late, as Windows' do (`tools/timer_slack.py`; `--hold-up stop` stops the processes
  25 ms of every 40 instead): each recording has to be as long as the time it ran (within
  0.4 s), every channel's tone whole (each tone dips every two seconds by its own clock, and the
  dips have to keep the recording's time, so that sound lost from both channels at once shows
  between the first dip and the last; the tones are chosen so that no piece of 10 to 250 ms
  holds a whole number of their cycles, and a lost piece leaves a splice, though a loss of a
  whole number of 0.26 s, which holds one of each, leaves none before the first dip or after
  the last), and a meeting's two channels in step. A meeting's channels
  go through an audio graph, which now and then puts in a 10 ms buffer of silence of one source
  by itself (or drops one): two such places in a channel are let pass, each only in one channel
  with the other whole there, and only where the tone moves by one buffer or the place is a
  buffer of silence; the channels may move 25 ms apart. The Record page used to lose a
  fifth of the microphone's sound under those timers, which is what this checks for. Then the
  page is stopped at once, for three seconds recording the microphone and for eight recording a
  meeting, and has to say that sound was lost, keep the microphone's time with silence, and have
  the session page say so; and a meeting is stopped for five seconds and recorded on until what
  that lost is under 0.8 % of it, where the session page has to say so all the same. Last the
  browser says the microphone's track is muted for a few seconds, in its test and in a
  recording: the test mustn't call that sound missing, nor the session, and the recording's time
  must count it. `--shots DIR` saves screenshots along the way. Needs Chrome or Chromium; nothing
  to install. Holding the page up needs Linux.
- `tools/find_splices.py`: finds where a recording's sound was spliced, where pieces are missing
  and what came after was joined on: jumps of the low-passed waveform, and the grid they fall on
  when whole buffers went missing (480 samples is 10 ms at 48 kHz). Any file PyAV decodes.
- `tools/capture_ways.py`: reads one fake microphone three ways side by side in headless Chrome
  (the old graph whose output is silent, the capture node without outputs, and the track read
  straight), or the two graphs in Firefox (`--browser firefox`), and prints how much sound each
  got against the time that passed; `--late-timers` gives Chrome's page processes Windows-like
  timers. The figures in `docs/EVALUATION.md` on the Record page's capture come from it.
- `tools/timer_slack.py`: runs a command with Linux timer slack (15.6 ms by default), for Chrome's
  `--renderer-cmd-prefix`.
- `tools/session_check.py`: goes through a session's page in headless Chrome as a person would,
  against a server with stand-in models and drawn meetings: the transcript and its speakers,
  playing, the panel's tabs against the server's figures, naming speakers and answering a room's
  question, correcting a line, the notices, the keyboard and a narrow window, telling voices
  apart, a line's pencil reached across the next line and who said a line given to somebody
  else and back, the summary (written by a stand-in for the summary model's server: waiting, failing,
  written, its moments and owners, a rename, an action item ticked off and back, a change after
  it), and the Jobs page's group for
  each meeting. `--shots DIR` saves screenshots. Needs Chrome or Chromium; Chrome is started
  muted.
- `tools/talkover_check.py`: who started while somebody else was speaking
  ([Talking at once](#talking-at-once)) on a session's page in headless Chrome (muted), against
  a server with stand-in models and an invented meeting of three people, a tone for each: the
  Stats tab's rows against the server's figures, a mark before each line somebody came in with
  and none for a "yeah", a mark's card (both people's words, who stopped, the level, playing
  from just before; put away by its mark, Escape and a click elsewhere), a line given to
  somebody else and back, a narrow window, the dark theme, and a meeting from the phone whose
  turns never overlap. `--shots DIR` saves screenshots. Needs Chrome or Chromium.
- `tools/meeting_check.py`: records a meeting through the Record page in headless Chrome, sharing
  a tab that shows a drawn video call: the choice and what the page says, a share without sound,
  a meeting recorded with its sound (who is on which channel and when, the picture kept and read,
  each mark at its moment, the voices named, yours from your microphone, and what the session
  page's player plays of each channel), the shared tab closed while recording, the server killed
  and started again, the meeting's sound alone and the microphone alone, and a window shared with
  all the computer's sound and the notice that most of it isn't speech (on the page, in the tab's
  title and in a stand-in for the browser's notifications), and the same of a share whose sound is
  nothing at all. Chrome runs muted,
  which silences a shared tab, so the meeting's sound is a tone made in the page in its place.
- `tools/signin_check.py`: the web UI of a server people sign in to, in headless Chrome (muted),
  with stand-ins for the provider and its tokens, and people taking turns on one browser profile.
  It checks what a user and an admin see on Settings (its sections, People an admin's alone) and
  Import and in the menu of their account (opened, gone through and closed with the keyboard
  too), a user saving their own
  settings and letting their agents in, and an admin giving a person a new pairing code and
  taking their agent token back. Then what the browser keeps: each person's things kept under
  their own mark, gone when somebody else signs in on it and, with everything else the page
  keeps, when they sign out with the menu's Sign out; Sign out going where the server says; the Back button and the
  back/forward cache not bringing a signed-out person's page back. And a person's Jobs (their
  own, with how many are ahead of one that waits), until when their pairing code and agent token
  work, and their own glossary. Only oauth2-proxy's sign-out page is a stand-in; the server is
  given the sign-out address the chart gives it. `--shots DIR` saves screenshots. Needs PyJWT
  and cryptography, and Chrome or Chromium.
- `tools/sharing_check.py`: the pages for teams and sharing in headless Chrome (muted), with the
  stand-ins for the provider and its tokens that `tools/signin_check.py` has, and teams on, kept in
  the stand-in for Keycloak's admin API of `tests/test_keycloak_teams.py`; everything else is the
  server's own. First the single-user app, which shows none of them; then a team's owner on the
  Teams page (adding a person found by the login search, the server's refusal to let a team's last
  owner go, making an owner, taking somebody off, Enter in the search, making a team and one whose
  name is taken), recording on the Record page with "Who can see it" set to her team, the question
  again as it ends and the Record page back at *Only me* after it, and her Share panel, Enter in
  its search too (nobody from what an earlier search found, nor where more than one is found);
  somebody in the team finding the meeting under "Shared with you" and changing its title and a
  line's words, without Delete, Share, Transcribe or saying who said a line; somebody it is shared with to view it, with nothing on its page to change it; an
  admin opening it from a person's meetings on Settings (People), and its owner shown that he did; the
  team's page left open when the share is taken away; and addresses under `#/shared/` that name no
  meeting, which are no page and ask for nothing. It records, so it
  is run under `flock /tmp/audiocool-browser-check.lock`. `--shots DIR` saves screenshots. Needs
  PyJWT and cryptography, and Chrome or Chromium.
- `tools/voice_profiles_check.py`: the ways a person sounds in the voice library, in headless
  Chrome (muted), on a server people sign in to (the stand-ins for the provider and its tokens
  that `tools/signin_check.py` has) and with the tests' stand-in for the voiceprint model. A
  voice named and remembered in a meeting; the same voice in a dial-in, which is only asked about
  ("Is ... on a phone line?"), with Yes keeping it as how that person sounds on a phone line, and
  the voice's tag and sentence after; a voice that sounded different in a meeting's sound, named
  and remembered in the page's own field; Settings › Voices with the person's line, which opens
  on their ways and stays open as the list is drawn again, and one way forgotten; each print's
  Play loading and playing its speech, a way's playing its prints one after another, and the
  person's voice in other meetings listened to and kept too, and instead of a print; and
  an editor of the dial-in, who sees none of the question, the names suggested, what remembers or
  the ways of sounding, and whom the server refuses them too. It doesn't record, so it can share
  the browser checks' lock (`flock -s /tmp/audiocool-browser-check.lock`). `--shots DIR` saves
  screenshots. Needs PyJWT and cryptography, and Chrome or Chromium.
- `tools/cluster_check.py`: a person's whole way through a deployment in headless Chrome
  (muted), one profile throughout: sent to the provider, a password typed, a meeting recorded
  from the fake microphone (the public-domain JFK clip) and transcribed, a phone's meeting with a
  photo, Sign out (in the menu of their account) ending the provider's session and Back showing nothing of theirs, then the
  next person on the same browser seeing none of the first one's meetings, ids or pictures, and
  somebody outside the users group refused. By default against the kind cluster
  (`deploy/kind`); `--stand-in` runs it against this checkout behind a stand-in for oauth2-proxy
  (as the chart sets it up) and a Keycloak-shaped provider, all on this computer. The tool's
  header says what the stand-in does and doesn't show.
- `tools/two_people_check.py`: two people signed in at once, each in a headless Chrome of their
  own (muted): one starts recording from the fake microphone (the JFK clip) while a longer job of
  the other's is running, and the other then uploads the clip through the Import page. The
  other's jobs have to go on and finish meanwhile, none going back to the queue once it has run
  or showing its progress go back, with the phases a job of hers shows with nobody recording, and
  her Jobs page saying how many are ahead of the one that waits (at least her own ahead of it);
  the recorder's own upload has to wait until she stops, and her pages say so. While one records,
  the other's API answers and Record page have to say what they said with nobody recording: not
  the live state a recording of theirs starts in, not where their jobs ran or anything else of
  how. Then each sees only their own meetings, jobs and voices, in the API, search and pages and
  by id. The live text has to keep up with the whole recording, however far it lags (no stretch
  of two rounds of the clip without a line). With a real speech model, the live text and every
  transcript have the clip's "country"; without one it says what it skipped. It prints how long the other's jobs took while one recorded and with nobody recording,
  how far the live text ran behind, and where each job ran. Against a kind cluster by the same
  addresses and password files as `tools/cluster_check.py`, the ports from `--app-port` and
  `--keycloak-port` (or the harness's environment); `--stand-in` runs it against this checkout
  behind cluster_check's stand-ins, with no GPU and the server's own way of having live text, so
  the rule for a server with no GPU is the one that decides; `--stand-in-gpus N` gives that
  stand-in N stand-in GPUs.
- `tools/signup_check.py`: sign-up through a deployment ([Sign-up](#sign-up)), in three headless
  Chromes (muted), against Keycloak, oauth2-proxy and the server as they run: two people it makes
  up sign up on the provider's page (an address at another domain refused first, in the rule's
  words), each lands on the waiting page and is refused by the page's API; an admin sees the
  count beside their account and both in Settings › People, lets one in and turns the other
  away; Check again takes the first into AudioCool and shows the second that they were turned
  away. It deletes its logins at the end, as Keycloak's administrator. By default against the
  kind cluster (`--domain audiocool.test`); `--app`, `--issuer`, `--state` and `--domain` for
  another.
- `tools/live_lag.py`: sends an audio file through the streams API at the speed it was recorded
  and reports how far the live text ran behind; with `--url` and `--token`, against a running server.
- `tools/not_speech_check.py`: how often the notice that most of the sound isn't speech comes on
  ([When most of the sound isn't speech](#recording-a-meeting)), in AMI's meetings with and without
  MUSAN's music laid under them, as the live text's detector hears them (no recognizer runs), and
  how much of the speech the live text keeps; the data's folders are given as arguments, and
  `--speech-db` brings the meetings to one level first, `--fixed` counts by the fixed floor alone,
  and the notice's settings can be given to try others. The figures in `docs/EVALUATION.md` come
  from it.
- `tools/setup_pandemonium.sh`: builds the environment of the optional Pandemonium model
  ([Speaker by speaker](#speaker-by-speaker-optional)); `tools/pandemonium-requirements.txt` pins it.
  `docker/pandemonium-lock.sh` writes the same pins, each package with its SHA-256, as
  `docker/requirements-pandemonium.lock`, which the models volume's `pandemonium` part installs
  in the image (NeMo from GitHub's archive of its commit, checked by its SHA-256 as well); run it
  again when the requirements change (it needs uv).
- `tools/setup_hybrid.sh`: builds the three environments of the optional hybrid model and
  fetches its code and models ([The hybrid](#the-hybrid)); `tools/sedicow-requirements.txt` and
  `tools/cohere-requirements.txt` pin two of them (the third is Pandemonium's).
  `docker/hybrid-lock.sh` writes the same pins, each package with its SHA-256, as
  `docker/requirements-sedicow.lock` and `docker/requirements-cohere.lock`, each for Python 3.12
  and with each package's index; run it again when the requirements change (it needs uv).

## Code map

| | |
|---|---|
| `audiocool_desktop/server.py` | HTTP routes (phone API, web UI API), auth, uploads, import |
| `audiocool_desktop/agents.py` | agents (MCP): the JSON-RPC messages at `/mcp` and the tools |
| `audiocool_desktop/library.py` | library folders, merging desktop data into sessions, imports |
| `audiocool_desktop/jobs.py` | SQLite job queue and the worker thread |
| `audiocool_desktop/engines/` | models (`qwen3.py`, `parakeet.py`; the optional `pandemonium.py` and the worker it runs in another environment, `pandemonium_worker.py`; the optional `hybrid.py`, its worker `hybrid_worker.py` and its join, `hybrid_join.py`), VAD and chunking (`vad.py`), lines (`segmenter.py`) |
| `audiocool_desktop/sessionfmt.py` | session.json validation, voices and speaker turns, Markdown/SRT/TXT exports |
| `audiocool_desktop/naming.py` | who is who: what each source's evidence comes to, and which name a voice goes by |
| `audiocool_desktop/talkover.py` | talking at once: where somebody starts while somebody else is speaking, what came of it and how loud, what a recording's places are found in, and their marks in the transcript |
| `audiocool_desktop/recap.py` | a session's recap: what the summary model is asked, the checks on what it answers, the days of due dates, the recap as the phone's `summary` |
| `audiocool_desktop/summaries.py` | the summary model: its download, llama.cpp's server and its life, replies as text (for the phone) or held to a JSON schema |
| `audiocool_desktop/gpus.py` | which GPU a model goes on: the GPUs as nvidia-smi has them, the one with the most free memory that has room, waiting for one to have room (and, set so, for as long as it takes), and what a program started on it is told |
| `audiocool_desktop/screen.py` | the reduced copy kept of a recording's picture (an imported video's, or made of the pictures a stream sent), and single frames out of it |
| `audiocool_desktop/channels.py` | a meeting recorded with the microphone beside it: the two channels' levels, which moments are the microphone's alone, and how much of each voice's speech; how far apart the two are in time, and the one track the models hear |
| `audiocool_desktop/screenread.py` | reading a meeting's screen: layouts (detectors), the text reader, the timeline of marked tiles, speech measured against it, speakers told apart by it |
| `audiocool_desktop/people.py` | the voice library (`people.json`), voiceprints with the phone's model, matching |
| `audiocool_desktop/audio.py` | AAC decoding/encoding with PyAV |
| `audiocool_desktop/media.py` | probing audio and video files and storing them as recordings (copy, remux or encode) |
| `audiocool_desktop/streams.py` | recordings that arrive in pieces: append at an offset, ending, picking up after a restart, live text and its saving |
| `audiocool_desktop/adts.py` | AAC written as ADTS frames while the audio arrives; counting a file's whole frames |
| `audiocool_desktop/engines/live.py` | live text: the interface, the phrase finder, and the engine that recognizes the open phrase again as it grows |
| `audiocool_desktop/tls.py` | the self-signed certificate for `--https-self-signed` |
| `audiocool_desktop/auth.py` | sign-in through a provider: the token a request carries, its checks, the provider's keys, groups |
| `audiocool_desktop/spaces.py` | each signed-in person's space: its folders, settings, pairing code and agent token; copying a single-user library in; moving every space to another issuer |
| `audiocool_desktop/sharing.py` | meetings shared between people: the shares in a sidecar, what each role may do, the checks on a share, the admins' openings, the index of what is shared with whom |
| `audiocool_desktop/suggest.py` | the team suggested for a meeting of somebody's own Library: names folded and matched to the people on their teams, the threshold, the teams turned down |
| `audiocool_desktop/model_volume.py` | filling a folder with the models for a server that doesn't download (a container's `/models`): fetching, checking, bundles |
| `audiocool_desktop/netinfo.py` | LAN address detection |
| `audiocool_desktop/static/` | the web UI: `app.js` and `app.css`, and the Record page in `record.js`, `record.css`, `pcm-reader.js` (the capture straight from a track, in a worker) and `pcm-worklet.js` (the capture in an audio graph, on the browser's audio thread) |

## Limitations

- English only by default (Qwen3-ASR is told the language is English; the aligner supports 11
  languages, Parakeet v3 25 European languages).
- One transcription at a time; a long queue on the CPU takes a while.
- Search scans the library in memory (fine for thousands of sessions, not millions).
- The web UI has no login: it relies on being reachable only from this computer, and with
  `--remote-ui` on whoever can reach the port being welcome to all of it.
- Recording in the browser: live text has no speaker labels, and its lines carry no word
  timing; notes can be added while recording but not edited or deleted afterwards in the web UI; a
  recording can't be continued after the tab that made it is gone; only Chrome with a fake
  microphone has been tried, no other browser and no real microphone yet.
- Streams take 16-bit PCM only (the phone, which records AAC, doesn't stream yet). A recording
  streamed into a session that the phone also sends is dropped from that session's
  `session.json` the next time the phone sends it (the audio file stays in the folder): the
  phone's copy of a session replaces its recordings and notes.
- Speaker turns heard in the sound come only from the optional Pandemonium model. The other
  models' transcripts get speakers only from a meeting's screen, where a video of one was
  imported or a meeting recorded, and those are whoever the meeting app marked, and in a meeting
  recorded on the Record page the person recording.
- Recording a meeting has been tried in headless Chrome with a drawn meeting, muted: a muted
  Chrome silences a shared tab, so the meeting's sound was a tone made in the page, and its
  microphone a file. Not yet tried: a real meeting's sound through the whole page, the browser's
  own dialog and its "Stop sharing" bar, the system's sound on Windows, echo cancellation against
  real loudspeakers, other browsers, and a recording longer than five minutes in a background
  tab. Telling the person recording apart by the microphone has been tried with tones, not yet
  on a real meeting; somebody else alone at your microphone while you say nothing would be taken
  for you, and two people at one microphone are only asked about.
- The recap is as good as the summary model and the transcript let it be: it misses tasks that
  are taken on in passing, lists as action items things that were only said to be needed (as
  nobody's), and now and then takes a remark for a decision. The checks keep a wrong owner and
  a wrong time out; they can't tell whether a quote that is there means what the model made of
  it, so every item shows its quote. English only: the checks on who takes a task on, and the
  due dates, read English words. It is not sent to the phone unless the phone asks for the
  session, and the app doesn't yet use it when it does.
- Who is who: the layouts read are Google Meet's grid and Microsoft Teams' strip and gallery,
  each in its dark theme. Zoom, a light theme, Teams' other views and its web client, a
  presentation shared in Google Meet and more participants than fit the grid are not read or
  have not been tried, and no real meeting's screen has been scored on open data
  (`docs/EVALUATION.md`). The screen can't tell the people of a room apart.
  Names said aloud are not used yet. The voice library is the desktop's own: the phone's
  remembered voices stay on the phone, and neither is sent to the other. A voiceprint is
  biometric data about the people in your recordings; whether you may keep it is for you to know.
- Of an imported video only the audio is kept, and only its first audio track.
