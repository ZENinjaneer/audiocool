# AudioCool Desktop

A companion for the AudioCool Android app that runs on your PC. Over the same Wi-Fi, the phone
sends its recording sessions (audio plus timestamped notes) to the desktop; the desktop
transcribes them with much larger speech models on the GPU and sends the better transcripts
back. In the browser you can browse, play, search and export everything. Recordings made
elsewhere come in too: any audio or video file can be imported as a session.

![Session page](docs/screenshots/session-light.png)

- **Library** in the phone's backup layout (one folder per session), so a phone backup folder can
  be imported or used directly as the library.
- **Import of any audio or video file** (m4a, mp3, wav, flac, ogg, mp4, mkv, webm…) as a session,
  by drag and drop, by path or through the API. Stereo stays stereo, and AAC is stored without
  being encoded again.
- **Transcription** with Qwen3-ASR 1.7B and forced word alignment,
  NVIDIA Parakeet TDT 0.6B v3 (fast) or Parakeet on the CPU; sentence-level lines with accurate
  start and end times.
- **Meetings speaker by speaker** (optional; see [Speaker by speaker](#speaker-by-speaker-optional)):
  BUT's Pandemonium with NVIDIA's Nemotron 3 Diarization transcribes each speaker separately, so
  words said while someone else is talking are kept and every line says who spoke. It has
  limitations of its own, which are shown wherever it is used, and runs in its own Python environment.
- **Summaries for the phone** (optional; Settings › Summaries for the phone): Google's Gemma 4
  26B, run by llama.cpp on the GPU, writes the phone's chapter and session summaries and answers
  its questions whenever the phone can reach this computer. The 14.6 GB download (llama.cpp's
  CUDA 12.8 build and Google's 4-bit QAT model, pinned versions, checked by SHA-256) goes into
  `desktop/.cache/summaries`. The model loads on the first request (about 15 s) and unloads after
  five minutes without one, so the GPU is free for transcribing.
- **Web UI** (this computer only): library, search with highlighted hits, a player with note
  markers, a transcript that follows playback, inline editing, import, export (Markdown, SRT,
  TXT), pairing with a QR code, and the job queue.
- **Phone API** on port 8765, protected by the pairing code.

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
  Summaries for the phone:  Gemma 4 26B (ready)
────────────────────────────────────────────────────────────────
```

Open the web UI, go to **Pair** and scan the QR code with the phone (or type the address and the
code). Ctrl+C stops the server; the job queue picks up where it left off on the next start.

Options (`./run.sh --help`): `--port`, `--host`, `--library DIR` (for this run only),
`--home DIR` (settings folder), `--no-prefetch`. Also `./run.sh test` and `./run.sh benchmark`.

| Setting | Where |
|---|---|
| Pairing code, library folder, computer name, default model | `~/.config/audiocool-desktop/config.json` (change them on the Settings/Pair pages); `$AUDIOCOOL_HOME` moves this folder |
| Job queue | `~/.config/audiocool-desktop/jobs.db` (SQLite) |
| Library | `~/AudioCool Library` by default; `--library` / `$AUDIOCOOL_LIBRARY` override it for one run |
| Models | `desktop/.cache/huggingface`, or your own `$HF_HOME` |
| The optional Pandemonium model | `"pandemoniumPython"` in `config.json`, or `$AUDIOCOOL_PANDEMONIUM_PYTHON` for one run (see [Speaker by speaker](#speaker-by-speaker-optional)) |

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
The web UI only opens on the PC itself; other devices get only the token-protected API.

## The library

```
~/AudioCool Library/
  2026-09-22_15-05_a1b2c3d4e5f6/      start time (local) + session id, as the phone names backups
    session.json                      the session, with the best transcripts merged in
    recording-1.m4a                   audio exactly as the phone recorded it
    photo-<id>.jpg                    photos attached to notes (from phone backups)
    notes.md                          notes and transcript, readable without the app
    audiocool-desktop.json            desktop-only data (see below)
```

`audiocool-desktop.json` holds what the desktop owns: transcripts made on the desktop (per
recording, with the model that made them, the audio length and timings and, from the optional
Pandemonium model, who spoke each line and the model's limitations), corrections made in
the web UI, a title changed in the web UI, cached audio lengths and, for a session made from an
imported audio or video file, where its audio came from (`import`, below). The phone never writes it,
so when the phone sends a session again (or overwrites `session.json` in a shared folder), the
desktop's transcripts survive and are merged back in. `session.json` stays in the phone's format,
with each recording's `transcriptModel` saying which model made its transcript (the desktop's id
for desktop transcripts, whatever the phone sent otherwise), so a library folder can also go back
into the phone's backup folder.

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
  works better with both; recognition still gets a mono mix. Of a video only the audio is kept
  (its first audio track). `audiocool-desktop.json` records the import:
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

| Id | Model | Use | Runs on |
|---|---|---|---|
| `qwen3-asr-1.7b` (default) | [Qwen3-ASR 1.7B](https://huggingface.co/Qwen/Qwen3-ASR-1.7B-hf) + [Qwen3-ForcedAligner 0.6B](https://huggingface.co/Qwen/Qwen3-ForcedAligner-0.6B-hf) | Punctuated text and forced word alignment | GPU (bf16), else CPU |
| `parakeet-tdt-0.6b-v3` | [NVIDIA Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) | Fast recognition and native word timing | GPU (bf16), else CPU |
| `parakeet-tdt-0.6b-v3-cpu` | the same Parakeet | Keeps the GPU free; the default when there's no GPU | CPU (fp32) |
| `pandemonium` (optional) | [Pandemonium](https://huggingface.co/BUT-FIT/Pandemonium) + [Nemotron 3 Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization) | Meetings: each speaker transcribed separately, with speaker labels; lowercase text without punctuation. Only there once [set up](#speaker-by-speaker-optional) | GPU only (bf16), in its own environment |

The first three run through Hugging Face Transformers 5.18 (no NeMo, no system ffmpeg). Qwen3-ASR
writes punctuated, cased text but no times, so the Qwen3 forced aligner places every word (80 ms
resolution); Parakeet's transducer gives token times itself.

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
A chunk whose text only recites the glossary is recognized again without it. There is no field for
it in the web UI yet, and Parakeet doesn't use it.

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
cached GPU memory is handed back after every job. If the GPU runs out of memory (say another
program holds most of it), the batch is halved and retried, down to one chunk at a time; if CUDA
still fails (or the driver errors), the job is retried on the CPU and the job list says so.
Without CUDA, the CPU Parakeet is the default.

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
Pandemonium got 26.4 % wrong and Qwen3-ASR 44.6 %; of the words said alone, 10.8 % and 10.5 %. On
a 54-minute meeting with five speakers, on an RTX A5000 in a shared machine, finding the speakers
took 8 to 15 s and transcribing them 12 s. Starting the worker and loading the models, which
happens for every recording, took another 24 to 36 s, so the job was done in one to one and a
half minutes. GPU memory in use peaked at 12.3 GB (PyTorch counted 10.8 GB allocated).

**Limitations.** This list is shown where the model is chosen, above every transcript it made and
at the top of that transcript's Markdown and plain-text exports, and it is kept with the transcript:

- The text is lowercase, with no punctuation.
- Names and uncommon terms are less reliable than Qwen3-ASR's, and it takes no glossary. On one
  test recording it wrote the glossary's terms 37 times, Qwen3-ASR 68 times (85 with the glossary).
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
"Speaker 2". They can't be named in the web UI yet, and nothing matches the speakers of one
recording to those of another.

`audiocool-desktop.json` keeps, with the transcript, a speaker turn for each line in the same
order (`"speakers": [[400, 2640, 1000], ...]`: start, end and voice id) and the voices heard
(`"voices": [{"id": 1000}, {"id": 1001}]`). Both are merged into `session.json` in the shapes the
app uses for its own "who said what": `speakers` on the recording, in place of the phone's for
that recording, and `voices` on the session, after the phone's own. Like the transcript they
belong to the desktop: the phone sending the session again doesn't remove them, and they go when
another model's transcript replaces this one. A name the phone sends for one of these voices is
kept and shown. The desktop's voice ids start at 1000 and skip any id the session already uses,
so they never meet the phone's, which count from 0.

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
 "summaries": {"id": "gemma-4-26b-a4b", "name": "Gemma 4 26B"}}
```

`summaries` is `null` until the summary model is downloaded (Settings). `models` has a fourth
entry, `pandemonium`, once that optional model is [set up](#speaker-by-speaker-optional).

**`POST /api/v1/reply`** — body `{"prompt": "<text>", "maxTokens": 140}` → `{"text": "<the model's
reply>", "model": "gemma-4-26b-a4b"}`. The phone's summary prompts, answered by Gemma 4 26B as a
single user turn (temperature 0.3, top-k 40, top-p 0.95, thinking off, 8,192 tokens of context);
one at a time. 400 for an empty prompt, over 60,000 characters, or `maxTokens` outside 1–2048;
503 when the model isn't downloaded; 500 (with the reason) when it fails. The first request after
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
refused: the line is kept and only its word timing dropped.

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

A transcript by the optional `pandemonium` model differs: its segments are lowercase without
punctuation, one speaker each, as short as one word, in the order they start, and those of people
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
- Addition: `summaries` in `ping`, and `POST /api/v1/reply` (summaries for the phone).
- Addition: `POST /api/v1/imports` (any audio or video file as a new session).
- Addition: `voices` on the session and `speakers` on a recording in `GET /api/v1/sessions/{id}`,
  for transcripts by the optional `pandemonium` model, which is then also listed in `ping`.
- "Localhost only" for the web UI means requests from this computer: loopback, or one of the PC's
  own addresses (e.g. opening `http://192.168.x.x:8765/` on the PC itself).

## Web UI

Served at `http://localhost:8765/` to this computer only (loopback or the PC's own addresses,
with a matching `Host` header, so other sites can't reach it through DNS rebinding); requests that
change something must carry an `X-AudioCool: 1` header (a cross-site page can't send it without a
CORS preflight, which is never approved). Plain HTML/CSS/JS in `audiocool_desktop/static`, no
build step, no CDN: it works offline.

- **Library**: sessions grouped by date with duration, note count and transcription status
  (live progress while transcribing).
- **Search** (top bar, or press `/`): every word must match, case- and accent-insensitive, in
  notes, transcripts, titles and text read from photos; hits are highlighted, and clicking one
  opens the session and plays from that moment.
- **Session**: player with note markers on the seek bar (hover for the note, click to play from
  just before it), speed control, keyboard (`Space`, `←`/`→`); notes with timestamps (click to
  play), including photos of slides and the text read from them; transcript with timestamps,
  current line highlighted and followed during playback
  (scrolling by hand pauses following), the model that made it, and inline editing (double-click
  a line or use the pencil; Enter saves, Esc cancels); the speaker beside each line when the
  recording has speaker turns ("Speaker 1", or the voice's name), and the model's limitations
  above a transcript by a model that has some; the title is editable in place;
  "Transcribe" with a model picker (which shows a model's limitations when it is picked) and live
  progress; export as Markdown, plain text or SRT, with the speakers and the limitations.
- **Import**: audio and video files and phone backups, by drag and drop (several files at once,
  with upload progress) or by a path on this computer (nothing is uploaded, so the quick way for
  big files); a switch for transcribing new audio straight away; the new session opens when its
  file is in.
- **Pair** (QR code, code, LAN URLs, new code, firewall help), **Jobs** (queue with
  progress, cancel), **Settings** (computer name shown to the phone, default model, library
  folder, model status and limitations).
- Light and dark (follows the system; the button in the top bar switches), works at phone width.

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
stand-in for its worker process, and one end-to-end run of the phone's calls with
the real default model on a short real clip (JFK's "ask not what your country can do for you",
public domain, `tests/data/jfk.m4a`).

## Tools

- `tools/benchmark.py`: speed and WER on TED-LIUM long-form talks or your own audio.
- `tools/fake_phone.py`: plays the phone against a running server (send a session with notes,
  upload, transcribe, print the transcript), handy for trying the API.
- `tools/screenshots.py`: screenshots of every page, light and dark (needs `pip install playwright`
  and `playwright install chromium`).
- `tools/setup_pandemonium.sh`: builds the environment of the optional Pandemonium model
  ([Speaker by speaker](#speaker-by-speaker-optional)); `tools/pandemonium-requirements.txt` pins it.

## Code map

| | |
|---|---|
| `audiocool_desktop/server.py` | HTTP routes (phone API, web UI API), auth, uploads, import |
| `audiocool_desktop/library.py` | library folders, merging desktop data into sessions, imports |
| `audiocool_desktop/jobs.py` | SQLite job queue and the worker thread |
| `audiocool_desktop/engines/` | models (`qwen3.py`, `parakeet.py`; the optional `pandemonium.py` and the worker it runs in another environment, `pandemonium_worker.py`), VAD and chunking (`vad.py`), lines (`segmenter.py`) |
| `audiocool_desktop/sessionfmt.py` | session.json validation, voices and speaker turns, Markdown/SRT/TXT exports |
| `audiocool_desktop/audio.py` | AAC decoding/encoding with PyAV |
| `audiocool_desktop/media.py` | probing audio and video files and storing them as recordings (copy, remux or encode) |
| `audiocool_desktop/netinfo.py` | LAN address detection |
| `audiocool_desktop/static/` | the web UI |

## Limitations

- English only by default (Qwen3-ASR is told the language is English; the aligner supports 11
  languages, Parakeet v3 25 European languages).
- One transcription at a time; a long queue on the CPU takes a while.
- Search scans the library in memory (fine for thousands of sessions, not millions).
- The web UI has no login: it relies on being reachable only from this computer.
- Speaker labels (diarization) come only from the optional Pandemonium model; the other models
  don't tell speakers apart. Voices can't be named in the web UI yet.
- Of an imported video only the audio is kept, and only its first audio track.
