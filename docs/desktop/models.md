# The speech models

AudioCool Desktop transcribes with one of up to five speech models, which this page lists with what
each needs and when to choose it. It is for anyone choosing a model, adding one, or wondering what
a transcript came from.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/speech-models-dark.svg">
  <img src="../figures/speech-models-light.svg" alt="Errors in every 100 words on AMI's 12 held-out meetings, from one distant microphone and from the headset mix of six of them: the hybrid engine 14.18 and 8.59, Pandemonium 14.80 and 9.66, Qwen3-ASR 1.7B (the default) 19.35 and 11.05, Parakeet TDT 0.6B v3 20.54 and 13.45.">
</picture>

On AMI's twelve held-out meetings the hybrid made the fewest word errors, then Pandemonium,
Qwen3-ASR and Parakeet ([evaluation](../evaluation/speech-recognition.md#meetings-on-the-desktop)).

## The models offered

| Name in the app, and id | What it is | What it needs | Choose it for |
|---|---|---|---|
| Qwen3-ASR 1.7B, `qwen3-asr-1.7b` | [Qwen3-ASR 1.7B](https://huggingface.co/Qwen/Qwen3-ASR-1.7B-hf), with [Qwen3-ForcedAligner 0.6B](https://huggingface.co/Qwen/Qwen3-ForcedAligner-0.6B-hf) placing every word: punctuated, cased text | a GPU (bf16); else the CPU, at about real time | most recordings: the default where there is a GPU; the one model that takes a glossary |
| Parakeet TDT 0.6B v3, `parakeet-tdt-0.6b-v3` | [NVIDIA Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3), with native word timing | a GPU (bf16); else the CPU | speed |
| Parakeet TDT 0.6B v3 (CPU), `parakeet-tdt-0.6b-v3-cpu` | the same Parakeet, on the processor (fp32) | the CPU only | keeping the GPU free; the default where there's no GPU |
| Cohere Transcribe 2.0 + SE-DiCoW + Nemotron 3 Diarization, `hybrid` | three models joined, with the Qwen3 aligner: punctuated text with speaker labels, lowercase without punctuation where people talk at once | an NVIDIA GPU, and three Python environments of its own; there only once set up | meetings, where people talk at once ([Speaker by speaker](engines.md)) |
| Pandemonium + Nemotron 3 Diarization, `pandemonium` | each speaker transcribed separately, with speaker labels; lowercase without punctuation | an NVIDIA GPU, and its own Python environment; there only once set up | meetings ([Speaker by speaker](engines.md)) |

How much of a GPU's memory each needs is on
[GPUs on a server](gpu.md#how-much-memory-the-models-need). The first three run through Hugging
Face Transformers 5.18 (no NeMo, no system ffmpeg).

## The default

Qwen3-ASR 1.7B is the default where there is a GPU: of the app's models that write one stream of
words it made the fewest errors, and it spells names your way from a glossary. On a CPU it runs at
only about real time, so without a GPU the CPU Parakeet is the default. Settings › Transcription ›
*Default model* changes it.

<details><summary>How the default is chosen</summary>

The default is one of the models offered, while any is: the one chosen in Settings › Transcription
› *Default model* (`"defaultModel"` in `config.json`; where Settings choose none, the deployment's
`AUDIOCOOL_DEFAULT_MODEL`, [settings.md](settings.md)) if it is offered, else the first that runs
on the GPU where there is one, on the CPU where there isn't. A model that tells speakers apart is
the default only if it is chosen, or nothing else is offered.

</details>

## What is offered

The server offers only the models that are there to run: `/api/v1/ping`, the web UI's model pickers
and Settings list those and no others. On a models volume those are the speech models its manifest
lists; on a computer of its own, those in its model cache and its default model; and the optional
engines wherever they are set up.

<details><summary>Which models each kind of server offers</summary>

- **On a models volume** (in a container or a cluster: `$HF_HOME` is the volume's `huggingface/`
  folder, with the volume's manifest, `audiocool-models.json`, beside it): the models whose every
  repository the manifest lists as a speech model. A volume with Qwen3-ASR and its aligner and
  without Parakeet offers Qwen3-ASR and neither Parakeet; the hybrid's copy of the aligner, a
  part's, doesn't count. Such a server never downloads a model.
- **On a computer of its own**: the models whose files are in its model cache
  (`desktop/.cache/huggingface`, or `$HF_HOME`), however they got there, and its default model. A
  fresh install offers its default model alone. With `HF_HUB_OFFLINE=1` it downloads nothing, and
  offers only what its cache holds.
- **The optional engines** are offered wherever their environments are set up
  ([engines.md](engines.md)).

</details>

**To add a model** to a single-user install, make it the default (`"defaultModel"` in
`config.json`, say `"parakeet-tdt-0.6b-v3"`) and start the server again: it is downloaded as the
server starts, and offered from then on, whichever model is the default.

<details><summary>A model that isn't offered, asked for anyway</summary>

A model that isn't offered can still be named through the API: the single-user app downloads it for
that job; on a server people sign in to only an admin's asking lets it be fetched, kept as
`modelsAsked` in `config.json` ([spaces.md](spaces.md#settings-and-models)). A server that
downloads no model (on a models volume, or offline) refuses it, with a 400 that says it isn't on
the server, in `transcribe` and in Settings alike. A default chosen before its model was taken off
gives way to the first offered, and a job queued for it then ends with that error. Where nothing is
offered (a volume filled without a speech model), a transcription asked for without a model is
refused the same way, and saving Settings leaves the default as it was.

</details>

## How models are fetched and pinned

On a computer of its own Qwen3-ASR and Parakeet come from Hugging Face, unpinned; the optional
engines and a models volume pin every model. Using a model means taking on
its licence: those of the optional engines' models and the Qwen3 aligner are in
[NOTICE](../../NOTICE) and on [engines.md](engines.md#licences).

<details><summary>Where each comes from</summary>

| Where | How |
|---|---|
| A computer of its own | Qwen3-ASR and Parakeet come from Hugging Face into the model cache: the default model as the server starts (with `--no-prefetch`, at its first transcription), another when a job first needs it. Only the files Transformers loads are fetched, at the revision the hub calls `main`: they are not pinned. |
| The optional engines | their setup scripts fetch each model at a fixed revision; their workers check every model file's SHA-256 each time they load it, and download nothing ([engines.md](engines.md)) |
| A models volume | filled once by `python -m audiocool_desktop.model_volume`: speech models named as `REPO@COMMIT`, every file checked against the commit, and the parts the server pins itself at its pins ([hosting.md](hosting.md#in-a-container), [docs/deploy/models.md](../deploy/models.md)) |

</details>

## How a recording is transcribed

```mermaid
flowchart TD
    file["The recording, decoded to 16 kHz mono"] --> vad["Speech found by the speech detector"]
    vad --> chunks["Cut at pauses into chunks of up to 30 s (60 s for Qwen3-ASR)"]
    chunks --> model["The speech model: words and their times"]
    model --> lines["Lines of at most 20 s: the transcript, in the library"]
```

The first three models go as the diagram shows; the hybrid and Pandemonium go speaker by speaker
([engines.md](engines.md)). The speech detector (Silero VAD) is set for accuracy, not
speed; its settings, and the rules for lines, are in `desktop/audiocool_desktop/engines/base.py`
and `engines/segmenter.py`. Hesitation sounds ("uh", "um") are dropped. Severely muffled speech can
still be skipped. A line's start and end come from its first and last word, so clicking a line
plays from where it was said (from 150 ms before, so that the first word is heard whole; the stored
times are exact).

**Glossary.** A `"glossary"` in `config.json`, a string of names and terms such as
`"Ada Lovelace, Kestrel, R&D"`, is given to Qwen3-ASR as context so that it spells them your way.
The other models don't use it. The single-user app has no field for it in the web UI; on a server
people sign in to, each person sets their own (Settings › You › *Names and terms*, at most 4,000
characters).

**Review warnings.** The web UI flags untranscribed stretches of at least 15 s with audible sound,
and word times that are approximate where forced alignment failed, and lets you jump to them (they
are kept in `audiocool-desktop.json`). A warning is a request to listen, not proof that speech was
missed, and a completed job does not guarantee complete or accurate recognition. A job that finds
no speech at all leaves a transcript the recording already has (the phone's, or an earlier one) in
place, and says so.

<details><summary>The glossary's echo, and word times in the files</summary>

A chunk whose text only recites the glossary is recognized again without it.

Word offsets (`w`, milliseconds relative to the line start) survive saving, syncing and backup
export and import; word ends (`we`) keep the pauses between words. Editing a line removes its old
word offsets, because they no longer match its text.

</details>

## GPU and fallback

Out of GPU memory, Qwen3-ASR and Parakeet halve their batch and try again, down to one chunk at a
time; if CUDA still fails (or the driver errors), the job is retried on the CPU and the job list
says so. The hybrid and Pandemonium fail and say so: neither is retried on the CPU. Only one model
is loaded at a time (where people sign in, a job beside somebody else's recording can have one of
its own: [spaces.md](spaces.md#jobs-while-others-record)), and it is unloaded after 10 idle
minutes. How much memory each model needs and which GPU it goes on are on
[gpu.md](gpu.md#how-much-memory-the-models-need).

## Live text

While a recording streams in, the words that show are written by the default model (Qwen3-ASR 1.7B
where there is a GPU), loaded once for the live text and the transcription after it. Settings ›
Transcription › *Live text while recording* (`"liveModel"` in `config.json`) names another model
for it; unset, it is the default model. On a server people sign in to it is the server's, which
only an admin changes. Without a GPU the best model can't keep up with speech, so live text is then
the CPU Parakeet whatever is set. Live text is a preview: when the recording ends, the ordinary job
transcribes all of it again with the default model, with its words timed, and that replaces it.

<details><summary>While it runs, and if it fails</summary>

- The settled lines are saved every few seconds as the recording's transcript, marked as live
  text, until the job's transcript replaces them. Live lines need no word timing, so the aligner is
  left out of it.
- If the model can't be loaded or fails, or a stream's live text falls ten minutes behind, the
  recording goes on without it.
- Transcription jobs wait while any recording is streaming in, as they do on the phone while it
  records. A job that is already running goes on, and live text starts when it has finished. Where
  people sign in, only the jobs of the person recording wait
  ([spaces.md](spaces.md#jobs-while-others-record)).
- What its speech detector hears also gives the Record page's notice that most of the sound isn't
  speech ([recording.md](recording.md#most-of-the-sound-isnt-speech)). How it finds phrases is in
  `desktop/audiocool_desktop/engines/live.py`.

</details>

On a CPU (with the CPU Parakeet) the live text ran a median of 1.0 s behind, 1.8 s at worst, and
with Qwen3-ASR on a GPU, measured only in a cluster, a median of 1.0 to 1.3 s
([evaluation](../evaluation/speech-recognition.md#live-text)).

<details><summary>The rest of the CPU run</summary>

The 11 s test clip sent through the streams API at the speed it was recorded (`tools/live_lag.py`),
on a Ryzen 5 220 laptop with six PyTorch threads and no GPU:

| Measured | Time |
|---|---|
| First words of a phrase shown, after the phrase began | 1.8 s |
| A line settled, after its last word | 1.4 s (1.6 s at worst) |

The live words were the transcript's; the punctuation differed, because each phrase is recognized by
itself. `tools/live_lag.py --url … --token …` measures a running server.

</details>

## Measured speed and accuracy

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/one-speaker-and-phone-dark.svg">
  <img src="../figures/one-speaker-and-phone-light.svg" alt="On three TED-LIUM talks, from before the current speech detector, Qwen3-ASR 1.7B made 4.50 errors in every 100 words and Parakeet TDT 0.6B v3 5.51. The phone's own recognizer made 10.5 on 63 minutes of AMI from headsets and 28.3 from a table microphone.">
</picture>

On three TED-LIUM talks Qwen3-ASR made 4.50 errors in every 100 words and Parakeet 5.51, and
Parakeet ran faster ([evaluation](../evaluation/speech-recognition.md#one-speaker-on-the-desktop));
the phone's own recognizer, for comparison, made 10.5 on AMI from headsets and 28.3 from a table
microphone ([on the phone](../evaluation/speech-recognition.md#on-the-phone)).
They date from before the speech detector's state and the coverage checks were changed in October
2026, and are not measurements of the current pipeline.

An hour-long lecture took about 40 s with Qwen3-ASR, under 10 s with Parakeet on the GPU and about
1.5 min on the CPU. Reproduce with `./run.sh benchmark --rows 0 1 2`
(`pip install whisper-normalizer` adds the second WER column; [tools.md](tools.md)).

<details><summary>Every figure of the run</summary>

Three TED talks from TED-LIUM's long-form test set (59.8 min in all), re-encoded the way the phone
records (AAC in MP4, mono, 44.1 kHz, 96 kbps), so times include decoding the phone file and VAD;
model loading (3–7 s, once) is excluded. On an RTX 5090 Laptop GPU (24 GB), Core Ultra 9 275HX,
PyTorch 2.8 (CUDA 12.8). Simple WER lowercases and strips punctuation; the Whisper column uses
Whisper's English normalizer (what the leaderboard uses), which also reconciles numbers ("1900s"
against "nineteen hundreds"), the bulk of the "errors" under simple normalization.

| Model | Talk | WER (simple) | WER (Whisper norm.) | Time | Speed |
|---|---|---|---|---|---|
| Qwen3-ASR 1.7B (GPU) | 20.8 min | 3.24 % | 2.02 % | 11.1 s | 113x real time |
| | 25.1 min | 4.97 % | 2.43 % | 14.9 s | 101x |
| | 13.9 min | 5.16 % | 2.61 % | 12.0 s | 69x |
| | all three, 59.8 min | in the record | | 38.0 s | RTF 0.011 |
| Parakeet TDT 0.6B v3 (GPU) | 20.8 min | 4.04 % | 2.42 % | 3.3 s | 381x |
| | 25.1 min | 5.57 % | 2.86 % | 3.4 s | 443x |
| | 13.9 min | 7.18 % | 3.02 % | 1.8 s | 467x |
| | all three, 59.8 min | in the record | | 8.5 s | RTF 0.0024 |
| Parakeet TDT 0.6B v3 (CPU, 24 threads) | 20.8 min | 4.04 % | 2.42 % | 30.4 s | 41x (RTF 0.024) |

End to end through the phone API (`tools/fake_phone.py`), a 60-minute recording (44 MB .m4a)
uploaded in 0.3 s and its Qwen3-ASR job finished in 36 s including loading the model, giving 583
lines. Peak GPU memory: 11.5 GB (Qwen3-ASR, batches of 24 × 30 s), 6.1 GB (Parakeet). Qwen3-ASR on
the CPU (the fallback after a GPU failure) runs at about real time (11 s clip in 9 s). Word times
were checked against known speech boundaries
([evaluation](../evaluation/speech-recognition.md#word-timing)).

</details>

## See also

- [Speaker by speaker](engines.md): the hybrid and Pandemonium.
- [GPUs on a server](gpu.md): how much memory each model needs, waiting for room, holding a GPU.
- [Settings](settings.md): every option and environment variable.
- [Speech recognition](../evaluation/speech-recognition.md), in the record: what was measured.
