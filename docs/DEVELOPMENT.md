# Developing AudioCool

Building, testing and releasing the Android app. The desktop's tests are on
[Developing AudioCool Desktop](desktop/development.md), the chart's on
[Tests of the chart](deploy/tests.md).

## Build

You need JDK 17 or later and the Android SDK (platform 35, build-tools 35.0.0). The first build
downloads the sherpa-onnx Android library from its GitHub release into `app/libs/` and checks its
SHA-256.

```sh
export JAVA_HOME=/path/to/jdk-17-or-later ANDROID_HOME=~/Android/Sdk
./gradlew testDebugUnitTest assembleRelease
# -> app/build/outputs/apk/release/app-release.apk
```

`assembleRelease` builds AudioCool Updater (`updater/`) too, a small app that installs the
latest release.

## Tests

`./gradlew testDebugUnitTest` runs the unit and UI tests on the JVM with Robolectric, with no
phone or emulator. The UI tests save screenshots of what they check to `app/build/screenshots/`.

Some tests are skipped unless given real engines or data: the speech engine on Linux x86_64
(`-PsherpaHostDir`), a test set, meetings with known speakers or a running desktop.

<details><summary>Every property of these tests</summary>

| Property | Test | What it gives |
|---|---|---|
| `-PsherpaHostDir=<dir>` | `TranscriberHostTest`, `LiveTranscriberHostTest`, and the two benchmarks | a directory with `lib/` (sherpa-onnx's `linux-x64-jni` libraries), `models/` (the Parakeet model with its `test_wavs/`), `silero_vad.onnx` and `gtcrn_simple.onnx` |
| `-PasrBenchDir=<dir>` | `ModelBenchmarkHostTest` | the test set: `refs.json` and `wav/` |
| `-PasrBenchModels=type:dir,...` | `ModelBenchmarkHostTest` | the models to compare, word error rate and speed (types: `moonshine`, `nemo_transducer`, `canary`, `qwen3`, `whisper`) |
| `-PasrBenchThreads` | `ModelBenchmarkHostTest` | threads (4 unless set) |
| `-PasrBenchLeveling` | `ModelBenchmarkHostTest` | loudness leveling (`none` unless set) |
| `-PasrBenchMaxSegment` | `ModelBenchmarkHostTest` | the longest phrase, in seconds (the app's unless set) |
| `-PasrBenchDenoiser=<gtcrn_simple.onnx>` | `ModelBenchmarkHostTest` | looks for speech in denoised audio, as the app does |
| `-PdiarBenchDir=<dir>` | `DiarizationBenchHostTest` | `eval/<meeting>.wav` with `.json` turns (`[start s, end s, speaker]`), and the models |
| `-PdiarModels=a.onnx,b.onnx` | `DiarizationBenchHostTest` | the voiceprint models |
| `-PdiarThresholds`, `-PdiarSeg` | `DiarizationBenchHostTest` | clustering thresholds; the segmentation model's file |
| `-PdiarSame` | `DiarizationBenchHostTest` | runs the app's way, clusters that sound this alike joined |
| `-PdiarChunk` | `DiarizationBenchHostTest` | with `-PdiarSame`: a chunk of this many seconds at a time |
| `-PdiarSimilarities`, `-PdiarRecognition` | `DiarizationBenchHostTest` | run its similarity and its recognition tests |
| `-PdesktopUrl=http://localhost:8765 -PdesktopToken=<pairing code>` | `DesktopEndToEndHostTest` | a running AudioCool Desktop and its pairing code, to run the phone's desktop sync against |
| `-PreadmeScreenshots=docs/screenshots` | `ReadmeScreenshots` | where to draw the README's screenshots |

</details>

## README screenshots

`ReadmeScreenshots` draws them from a demo library. To redo them:

```sh
./gradlew :app:testDebugUnitTest --tests '*ReadmeScreenshots*' -PreadmeScreenshots=docs/screenshots
```

## Transcription accuracy

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/phone-denoise-dark.svg">
  <img src="figures/phone-denoise-light.svg" alt="On the phone, finding speech in a denoised copy of the audio cut Parakeet's errors in every 100 words from 16.1 to 6.0 in a simulated lecture hall, and from 27.5 to 15.9 in a distant, quiet synthetic lecture. It changed little elsewhere: 4.1 and 3.9 in a clean talk, 4.3 and 4.5 in a simulated classroom.">
</picture>

Finding speech in a denoised copy cut Parakeet's errors most in an echoey hall and a distant
lecture. A near mic matters more: on AMI, 10.5% by headset, 28.3% by table mic
([the record's entry](evaluation/speech-recognition.md#on-the-phone)).

<details><summary>The figures</summary>

Word error rate (lower is better) of Parakeet on long recordings, through the app's whole
pipeline:

| Recording | Speech found in the raw audio | Speech found in a denoised copy |
|---|---|---|
| TED talk, clean | 4.1% | 3.9% |
| Same talk, simulated lecture hall (quiet, echoey) | 16.1% | 6.0% |
| Same talk, simulated classroom | 4.3% | 4.5% |
| Synthetic lecture, distant and quiet with chatter | 27.5% | 15.9% |

On 63 minutes of real meetings (AMI) recorded by a table mic, Parakeet made 28.3% errors on the
original audio and 29.9% to 39.7% on denoised versions of it; the speakers' headset mics gave
10.5%. Distance matters far more than any filter: a mic near the speaker helps most.

</details>

## Who said what: accuracy

`DiarizationBenchHostTest` runs the phone's speaker models over meetings with known speakers:
22% diarization error on three AMI meetings by headset, 42% by a distant mic
([the record's entry](evaluation/voices.md#on-the-phone)).

<details><summary>How it was run, and what it found</summary>

It runs with `-PsherpaHostDir` and `-PdiarBenchDir` (`eval/<meeting>.wav` plus `.json` turns,
and the models). It was used on three ~7-minute AMI meetings (EN2002a-c, 3 or 4 people, fast
back-and-forth), built from the test set's utterances laid end to end, once from the headset mics
and once from the single distant mic (like a phone on the table).

- Voiceprint models (how alike two stretches of the same person are, against two different people,
  through the distant mic): 3D-Speaker ERes2Net told people apart best (median similarity 0.34 for
  the same person, 0.15 for others); CAM++ didn't at all (0.44 and 0.43); WeSpeaker ResNet34 and
  NeMo TitaNet small were in between.
- sherpa-onnx's own clustering split each person into many (dozens at its default threshold), so
  the app joins clusters that sound alike afterwards (`WhoSaidWhat`). With ERes2Net, clustering at
  1.1 and joining at 0.45: 22% diarization error and the right number of people on the headset
  meetings, 42% and within one person on the distant mic.
- Long recordings go a chunk at a time (10 minutes); in 3-minute chunks the error rose to 24%
  (headset) and 49% (distant mic), so voices carry across chunks well enough.
- A person's voice in one meeting against the same person in another: median similarity 0.85
  (headset) and 0.76 (distant mic), against 0.11 and 0.20 for other people; known voices need 0.6.
- Phrases (the transcript's) clustered by voice did badly (49 to 78%): in a fast exchange one
  phrase often holds several people. The app cuts phrases at speaker changes using the word timings
  instead.
- sherpa-onnx 1.13.8's `processWithCallback` throws `NoSuchMethodError` from Kotlin; use `process`.

</details>

## Releases and signing

- Each version is a GitHub release tagged `vX.Y.Z` whose APK is always named `AudioCool.apk`, so
  `releases/latest/download/AudioCool.apk` serves the newest, which AudioCool Updater installs.
- The release build and the Updater are signed with the key `keystore.properties` names
  (`storeFile`, `storePassword`, `keyAlias`, `keyPassword`), here `keystore/audiocool-release.jks`;
  both are git-ignored. Without the file the build uses the debug key.

> [!WARNING]
> Keep a backup of the key: an update must be signed with the same key to install over the app.
