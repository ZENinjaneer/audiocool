<p align="center">
  <img src="docs/screenshots/icon.png" width="88" alt="">
</p>

<h1 align="center">AudioCool</h1>

<p align="center">
  <b>Record a talk, type your notes, and tap any note to hear that moment again.</b><br>
  Live transcripts, slide photos and summaries, all made on your phone.
</p>

<p align="center">
  <a href="https://github.com/ZENinjaneer/audiocool/releases/latest/download/AudioCool.apk"><b>Download for Android</b></a>
  &nbsp;·&nbsp;
  <a href="#install">Install</a>
  &nbsp;·&nbsp;
  <a href="docs/FEATURES.md">All features</a>
  &nbsp;·&nbsp;
  <a href="desktop/README.md">Desktop companion</a>
  &nbsp;·&nbsp;
  <a href="docs/README.md">Documentation</a>
</p>

<p align="center">
  <img src="docs/screenshots/recording.png" width="31%" alt="Recording a lecture: a slide photo, the live transcript and a note being typed">
  &nbsp;
  <img src="docs/screenshots/timeline.png" width="31%" alt="Playing it back: the slide, its text, a summary of that part, and the waveform scrubber">
  &nbsp;
  <img src="docs/screenshots/summary.png" width="31%" alt="The session's summary with key points and action items">
</p>

## What it does

All of it happens on your phone, and nothing leaves it unless you send it
([every feature](docs/FEATURES.md)).

- **Notes that remember the moment**: tap one to hear what was being said.
- **A live transcript**, each word lit as it plays back.
- **Slides become chapters**, photographed by you or, hands-free, by the phone.
- **Who said what** in meetings, naming voices it has heard before.
- **Summaries and answers**, with key points and action items.
- **Search everything**, by its words or by its meaning.
- **Share a session** as one web page, or back them all up.
- **[A desktop companion](desktop/README.md)** that transcribes with bigger models on your PC.

## Screenshots

<table>
  <tr>
    <td align="center"><img src="docs/screenshots/sessions.png" width="250" alt="The list of sessions with slide thumbnails"><br><sub>Sessions, named after their slides</sub></td>
    <td align="center"><img src="docs/screenshots/notes-only.png" width="250" alt="Notes only: a slide, its summary and a spoken note"><br><sub>Notes only reads like a short version</sub></td>
    <td align="center"><img src="docs/screenshots/preview.png" width="250" alt="A preview of a marked moment, quoting what was said"><br><sub>Tap a marker to preview it</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/screenshots/search.png" width="250" alt="Search results for caffeine, with filters for sessions, summaries, notes and slides"><br><sub>Search everything, or pick what to search</sub></td>
    <td align="center"><img src="docs/screenshots/gallery.png" width="250" alt="Sessions as a gallery of thumbnails"><br><sub>Or browse them as a gallery</sub></td>
    <td align="center"><img src="docs/screenshots/dark.png" width="250" alt="The timeline in dark mode, playing, with the word being said lit"><br><sub>Dark mode, each word lit as it's said</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/screenshots/ask.png" width="250" alt="The answer to Why do we get sleepy, from the session, with the moment to jump to"><br><sub>Ask a session a question</sub></td>
    <td align="center"><img src="docs/screenshots/lookup.png" width="250" alt="Looking up REM: what it means in the talk, where it came up, and Wikipedia's article"><br><sub>Long-press a word to look it up</sub></td>
    <td align="center"><img src="docs/screenshots/speakers.png" width="250" alt="A meeting's transcript, each paragraph labeled with who's speaking"><br><sub>Who said what, in meetings</sub></td>
  </tr>
</table>

## On your PC

<p align="center">
  <img src="desktop/docs/screenshots/meeting-play.gif" alt="In the Library a click opens the meeting Weekly sync; it plays, and the transcript lights the line and the word being played; after scrolling on, a click on a later line plays the meeting from there">
</p>

[AudioCool Desktop](desktop/README.md) transcribes with bigger models and plays a meeting with its
transcript following; a click on any line plays from there. [More of it in use](docs/FEATURES.md#audiocool-desktop).
The meetings and people in the desktop's pictures are invented, and the animations run faster than
the player does.

## What was tested

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/at-a-glance-dark.svg">
  <img src="docs/figures/at-a-glance-light.svg" alt="The record of tests at a glance: 8 public data sets, 245 whole meetings transcribed (170 of AMI, 75 of ICSI), 488 recordings of them, 3,630 read utterances placed at known positions, 9 areas tested, and no figure checked by a person.">
</picture>

Every figure in the record was measured on public data: nine areas, from speech recognition to
sign-in, on eight data sets with 245 whole meetings and 3,630 read utterances among them. None has
been checked by a person; [How AudioCool was tested](docs/EVALUATION.md) has a chart for each area
and links to every data set and entry.

## Install

1. On your Android phone (Android 8 or later), download
   **[AudioCool.apk](https://github.com/ZENinjaneer/audiocool/releases/latest/download/AudioCool.apk)**.
2. Open it, and allow installs from your browser when Android asks.
3. On a Samsung phone, turn off Auto Blocker (Settings › Security and privacy) while you install.

New versions install over the old one and keep your recordings. The speech model (660 MB) and
the summary model (2.6 GB) are optional downloads the app offers; fetch them on Wi-Fi.

> [!TIP]
> "Package appears to be invalid" means the browser's download stalled.
> **[AudioCool Updater](https://github.com/ZENinjaneer/audiocool/releases/download/updater-1.0/AudioCoolUpdater.apk)**
> (Android 9 or later) installs the latest release in one tap, and says why if Android refuses.

## Build from source

```sh
export JAVA_HOME=/path/to/jdk-17-or-later ANDROID_HOME=~/Android/Sdk
./gradlew testDebugUnitTest assembleRelease
```

[Developing AudioCool](docs/DEVELOPMENT.md) has the tests, the screenshots and the releases.

## Documentation

| You want to | Start at |
|---|---|
| use the phone app | [Features](docs/FEATURES.md) |
| run the desktop on your computer | [AudioCool Desktop](desktop/README.md) |
| run it for a team, or in Kubernetes | [Host it on a server](docs/desktop/hosting.md), [the chart](deploy/helm/audiocool/README.md) |
| see what was tested | [How AudioCool was tested](docs/EVALUATION.md) |
| work on it | [Developing AudioCool](docs/DEVELOPMENT.md) |

Every page, by what you came to do: [the map](docs/README.md).

## Credits

<details><summary>The models and libraries the app uses, and their licences</summary>

- [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (Apache-2.0), fetched at build time.
- [NVIDIA Parakeet](https://huggingface.co/nvidia/parakeet-unified-en-0.6b) speech model, converted
  for sherpa-onnx and downloaded by the app on first use. Licensed by NVIDIA Corporation under the
  [NVIDIA Open Model License](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/).
- [Gemma 4 E2B](https://huggingface.co/google/gemma-4-E2B-it) (Apache-2.0), run by
  [LiteRT-LM](https://developers.google.com/edge/litert-lm/android) and downloaded by the app for
  summaries.
- [Granite Embedding](https://huggingface.co/litert-community/granite-embedding-311m-multilingual-r2)
  (Apache-2.0), downloaded by the app for search by meaning.
- [pyannote segmentation 3.0](https://huggingface.co/csukuangfj/sherpa-onnx-pyannote-segmentation-3-0)
  (MIT) and [3D-Speaker](https://github.com/modelscope/3D-Speaker)'s ERes2Net (Apache-2.0),
  downloaded by the app for who said what.
- [Silero VAD](https://github.com/snakers4/silero-vad) and [GTCRN](https://github.com/Xiaobin-Rong/gtcrn)
  (both MIT) models, in `app/src/main/assets/`.
- [ML Kit text recognition](https://developers.google.com/ml-kit/vision/text-recognition/v2) (Latin
  script, bundled), for the text in photos.

</details>
