# Speaker by speaker: the hybrid and Pandemonium

Two optional models, `hybrid` and `pandemonium`, transcribe a meeting speaker by speaker, so that
words said while somebody else is talking are kept and every line has its speaker. This page says
what each does, how to set it up, and what to know before relying on it.

```mermaid
flowchart TD
    rec["The hybrid: a recording"] --> diar["Nemotron 3 Diarization: who speaks when"]
    diar --> sed["SE-DiCoW: each speaker's words where people talk at once"]
    sed --> coh["Cohere Transcribe 2.0, timed by the Qwen3 aligner: the words everywhere else"]
    coh --> join["The join: one transcript, speaker by speaker"]
    coh -.-> pan["Pandemonium, where it is set up: who said Cohere's words"]
    pan -.-> join
```

Both models are told who speaks when by [Nemotron 3
Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization) (NVIDIA, "the diarizer"). On
twelve open AMI meetings held out from every choice, the hybrid made the fewest word errors and
Pandemonium the next fewest, both well under Qwen3-ASR, the default
([The speech models](models.md#the-default),
[evaluation](../evaluation/speech-recognition.md#meetings-on-the-desktop)). Where both are set up,
the hybrid is the one that tells the voices apart in other models' transcripts
([Who is who](voices.md#voices-for-a-model-that-doesnt-tell-them-apart)).

## The hybrid

`hybrid` runs three models one after another for each recording, and joins their work:

1. **The diarizer** gives each speaker's probability of speaking in every 10 ms frame.
2. **[SE-DiCoW](https://huggingface.co/BUT-FIT/SE-DiCoW)** (BUT Speech@FIT), a Whisper model that is
   told where each speaker talks, writes every speaker separately. It isn't run on a recording
   where nobody talks at once.
3. **[Cohere Transcribe 2.0](https://huggingface.co/CohereLabs/cohere-transcribe-2.0)** (Cohere
   Labs) writes the words, in Qwen3-ASR's place in the desktop's own pipeline, and the Qwen3 forced
   aligner gives them their times.
4. **The join** keeps SE-DiCoW's words wherever two or more people talk at once, Cohere's
   everywhere else, and gives each of Cohere's words the speaker the diarizer finds likeliest. Its
   rules are in `desktop/audiocool_desktop/engines/hybrid_join.py`.

**With Pandemonium.** Where Pandemonium is set up too, the hybrid runs it as well, last, and gives
each of Cohere's words the speaker Pandemonium hears saying it; no word, time or order changes. The
model's name then ends "+ Pandemonium". If Pandemonium fails on a recording (out of GPU memory,
say), the transcript is made without it, and `audiocool-desktop.json` keeps why with it
(`engineInfo.pandemoniumError`). With Pandemonium's speakers fewer words went to the wrong speaker
on most meetings; the record has that, the app's own run and its time
([speakers](../evaluation/speech-recognition.md#pandemoniums-speakers-for-the-hybrid),
[as the app runs it](../evaluation/speech-recognition.md#the-hybrid-as-the-app-runs-it),
[time](../evaluation/gpu.md#a-gpu-held-for-the-server)).

### The hybrid's limitations

This list is shown where the model is chosen, above every transcript it made and at the top of that
transcript's Markdown and plain-text exports, and kept with the transcript:

- Where two or more people talk at once the words are SE-DiCoW's, and so are those of each stretch
  of one person's speech around such a moment (in AMI's meetings, nearly half of all the words):
  lowercase, with no punctuation. Everywhere else they are Cohere Transcribe 2.0's, with capitals
  and punctuation.
- It takes no glossary: names and uncommon terms can't be spelled out for it, as they can for
  Qwen3-ASR.
- At most eight speakers. One person can be split into two or two merged into one, and the words of
  anyone it misses are given to someone else.
- Speaker labels are machine guesses, least reliable where people talk at once. Words spoken over
  someone else, and short interjections such as "yeah", are also the words it gets wrong most.
- English only.
- Its measured accuracy (14.18% word error on AMI's held-out meetings, against Qwen3-ASR's 19.35%)
  may flatter it: SE-DiCoW and the diarizer were trained on other AMI meetings, so recordings from
  elsewhere may score worse.
- It needs an NVIDIA GPU with about 12 GB free, and three Python environments of its own (and
  Pandemonium's, where that is set up too, which it then runs as well). Each of its models has as
  long as the recording lasts, and ten minutes more, to do its part; one that takes longer is
  stopped, and the job fails, unless it is Pandemonium, without which the transcript is made.

<details><summary>What the list rests on</summary>

They rest on the evaluation, the models' cards and the desktop's run on AMI. Of the 19,762 segments
SE-DiCoW wrote there (22 recordings), one had a capital letter (an "I"), three an apostrophe, and
none a full stop, comma or question mark. Cohere Transcribe takes no prompt or list of terms, and
SE-DiCoW is given none. The diarizer's card says it handles up to eight speakers; a word it heard
nobody say goes to the speaker it finds likeliest. SE-DiCoW's card lists AMI among its training
data, and the diarizer was trained on AMI's training and development meetings. Cohere Transcribe is
made for 14 languages, but SE-DiCoW's training data are English, and the hybrid asks both for
English. On the held-out meetings, the hybrid's words wrong (deleted or replaced; insertions aside):

| Words | Wrong |
|---|---|
| a short acknowledgement ("yeah", "okay", "right", up to three words) | 40 % |
| other words said under another voice | 24 % |
| the rest | 6.5 % |

</details>

## Pandemonium

[Pandemonium](https://huggingface.co/BUT-FIT/Pandemonium) (BUT Speech@FIT) is told who speaks when
by the diarizer and transcribes every speaker separately, all of them in one pass over the whole
recording. Its worker and models are loaded for every recording, which adds to a job's time; that
has been measured on open data only on a two-minute excerpt of an AMI meeting, in a cluster
([evaluation](../evaluation/gpu.md#speaker-by-speaker-and-summaries-in-a-cluster)).

### Pandemonium's limitations

Shown and kept as the hybrid's list is:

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
- It needs an NVIDIA GPU with about 12 GB free for an hour-long recording, more for a longer one,
  and its own Python environment.

<details><summary>What the list rests on</summary>

They rest on the evaluation and the two models' cards, which say more. The last stage of
Pandemonium's training used the training meetings of AMI and NOTSOFAR-1 (the diarizer was trained on
them too), and its publishers report 12 to 24 % (cpWER, with this diarizer) on four collections it
wasn't trained on, against 16 and 18 % on the test meetings of those two. Its decoding sometimes
drops letters inside a word, and on single speakers its publishers measured 9.9 % where Parakeet has
6.8 %. The diarizer's [card](https://huggingface.co/nvidia/Nemotron-3-Diarization) reports the
number of speakers right in 14 of the 16 AMI test meetings (its speaker-counting accuracy, 87.50 %),
which was not measured here; it may do worse on very long recordings, in noise and in reverberant
rooms. Neither was tried here on a recording much longer than an hour.

</details>

## Lines, speakers and files

- Each speaker's words are cut into lines separately from the other speakers' (a new line after a
  pause of 1.5 s, lines of at most 20 s), so a line never mixes two people. Where people talk at
  once lines overlap in time; they are listed in the order they start.
- Voices are numbered in the order their lines start: "Speaker 1", "Speaker 2", until they have
  names ([voices.md](voices.md)).

<details><summary>Word times, and what is kept in the files</summary>

Pandemonium's text is stored as the model writes it, less the hesitation sounds dropped for every
model. A "word" that seems to last more than 2 s (two fragments the model joined) is taken to end
2 s after it starts. In the hybrid's lines Cohere's words keep their capitals and punctuation, so a
line can change style in the middle; the words' times are the aligner's; SE-DiCoW's are spread
over each of its segments by length.

`audiocool-desktop.json` keeps, with the transcript, a speaker turn for each line in the same order
(`"speakers": [[400, 2640, 1000], ...]`: start, end and voice id) and the voices heard
(`"voices": [{"id": 1000}, {"id": 1001}]`). Both are merged into `session.json` in the shapes the
app uses for its own "who said what": `speakers` on the recording, in place of the phone's for that
recording, and `voices` on the session, after the phone's own. Like the transcript they belong to
the desktop: the phone sending the session again doesn't remove them, and they go when another
model's transcript replaces this one. A name the phone sends for one of these voices is kept and
shown, unless you gave the voice one here. The desktop's voice ids start at 1000 and skip any id
the session already uses, so they never meet the phone's, which count from 0.

The hybrid also keeps what the diarizer heard (`turns`): its own turns, `[start ms, end ms, voice]`
in the order they start, two voices' turns that overlap kept as they are, and the stretches where
two or more people talk at once, `"overlaps": [[1200, 1500, [0, 1]], ...]`
([voices.md](voices.md#a-meetings-sidecar)). A voice can have turns and no
lines. In the hybrid's own transcripts, where somebody starts while somebody else is speaking is
found in those turns ([talking-at-once.md](talking-at-once.md)); the voice library and the speaking
times go by the lines. Where the diarizer hears nobody, no turns are kept, and every line is one
voice's.

</details>

## Set them up

`run.sh` installs neither: each runs as a worker in Python environments of its own, with other
versions of PyTorch and Transformers than the desktop's. Both need Linux with an NVIDIA driver
recent enough for CUDA 13 (they were run with 595, and have not been tried under WSL), and uv or
Python 3.12. If the GPU runs out of memory the job fails and says so: neither is retried on the
CPU.

### Set up Pandemonium

1. Run the setup script (it needs git):

   ```sh
   cd desktop
   tools/setup_pandemonium.sh        # into desktop/.cache/pandemonium, or name another folder
   ```

   It makes a Python 3.12 environment (6 GB) and downloads the two models (3 GB, fixed revisions)
   into the model cache.
2. Add the line it prints to `config.json`,
   `"pandemoniumPython": "/…/desktop/.cache/pandemonium/venv/bin/python"`, or set
   `$AUDIOCOOL_PANDEMONIUM_PYTHON` for one run ([settings.md](settings.md)), and start the desktop
   again.
3. Check that it worked: the model is in `/api/v1/ping`, the model picker and Settings. Without the
   setting, or where that file isn't there, it is not (the log says why). It is the default only if
   you make it so in Settings.

<details><summary>What the script installs, and what the worker checks</summary>

The environment holds PyTorch 2.14.1 and NeMo at a development commit, every package pinned in
`tools/pandemonium-requirements.txt`; the script also fetches Pandemonium's inference code at a
fixed commit. The worker, `audiocool_desktop/engines/pandemonium_worker.py`, runs for each
recording, checks the models' SHA-256 every time it loads them, and loads checkpoints as data only.

</details>

### Set up the hybrid

1. Run the setup script (it needs curl, patch and a C++ compiler):

   ```sh
   cd desktop
   tools/setup_hybrid.sh        # into desktop/.cache/hybrid, or name another folder
   ```

   It makes three Python 3.12 environments, `nemo` for the diarizer (6 GB; a Python that
   `tools/setup_pandemonium.sh` made serves as well), `sedicow` (3.4 GB) and `cohere` (6.5 GB), and
   downloads the four models (10.8 GB, fixed revisions) into the model cache.
2. Add the three lines it prints to `config.json`, `"nemotronPython"`, `"seDicowPython"` and
   `"coherePython"`, or set `$AUDIOCOOL_NEMOTRON_PYTHON`, `$AUDIOCOOL_SE_DICOW_PYTHON` and
   `$AUDIOCOOL_COHERE_PYTHON` for one run, and start the desktop again.
3. Check that it worked: it is on offer only when all three are set and there; then it is in
   `/api/v1/ping`, the model picker and Settings, and the default only if you make it so. With
   `"pandemoniumPython"` set too, the hybrid runs Pandemonium as well, and Pandemonium is on offer
   by itself.

<details><summary>What the script installs, and what the workers check</summary>

Each environment comes from a lock that gives every package's file with its SHA-256 (pip's
`--require-hashes`, as the models volume installs them):

- `nemo`: Pandemonium's packages, `docker/requirements-pandemonium.lock`.
- `sedicow`: the 108 packages of `tools/sedicow-requirements.txt` that BUT run SE-DiCoW with, at
  their versions, with PyTorch 2.13 for CUDA 13.0 (`docker/requirements-sedicow.lock`).
- `cohere`: the 55 of `tools/cohere-requirements.txt`, Transformers 5.27.1 and PyTorch 2.8 for
  CUDA 12.8 (`docker/requirements-cohere.lock`).

The script fetches TS-ASR-Whisper, BUT's code that runs SE-DiCoW, at a fixed commit, with BUT's
patch and decoding settings, each checked by its SHA-256. It needs the C++ compiler for meeteval,
which SE-DiCoW's code imports, and which is built from source.

The worker, `audiocool_desktop/engines/hybrid_worker.py`, runs for each part of each recording in
turn; the aligner runs in the desktop's own process, once Cohere's worker has ended. These are the
hybrid's only packages: the desktop's own environment gets none. The workers download nothing:
they run offline, every library in them told so before it is loaded, and one whose model files
aren't in the cache says so (running the script again fetches them). They check every model file's
SHA-256 each time they load it, load the models from those files alone, and load checkpoints as
data only.

</details>

**In a container or a cluster** the image carries neither: the models volume's `pandemonium` and
`hybrid` parts do ([hosting.md](hosting.md#what-the-image-leaves-to-the-models-volume),
[docs/deploy/models.md](../deploy/models.md)).

## On a GPU it shares

Each of the hybrid's models lets go of the GPU when it is done, so another program may take the GPU
before the next one is loaded. On a server set to wait for room
([gpu.md](gpu.md#waiting-for-room)), each part waits where it is, before it is loaded, until the
GPU has the room that part needs ([how much](gpu.md#how-much-memory-the-models-need)), and the job
says what it waits for.

<details><summary>The diarizer alone, the summary model, and a held GPU</summary>

A run for the turns alone looks only for the room the diarizer needs. While it transcribes a
recording, on any server, the summary model keeps off that GPU: a phone's reply goes to another GPU
with room, or is asked again shortly. On a server that holds the GPU
([gpu.md](gpu.md#holding-a-gpu)), each model is given its room from the hold as it starts, and the
hold takes it back as it ends.

</details>

## Licences

Using the models means taking on their licences ([NOTICE](../../NOTICE)): Apache-2.0 for Cohere
Transcribe 2.0, SE-DiCoW and Qwen3-ForcedAligner 0.6B; CC-BY-4.0 for Pandemonium; the OpenMDW
License Agreement 1.1 for Nemotron 3 Diarization.

## See also

- [The speech models](models.md): every one, and the default.
- [Who is who](voices.md): naming the voices told apart.
- [Talking at once](talking-at-once.md).
- [GPUs on a server](gpu.md): each part's memory, waiting for room and holding a GPU.
