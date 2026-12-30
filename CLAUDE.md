# AudioCool: notes for coding agents

AudioCool is an Android app (`app/`, Kotlin and Jetpack Compose) with a desktop companion
(`desktop/`, Python) and a small updater app (`updater/`). `README.md`, `docs/FEATURES.md` and
`desktop/README.md` say what it does; `docs/README.md` is the map of every other page, by what a
reader came to do; `docs/DEVELOPMENT.md` covers building, the optional engine tests and releases.
Read the part you are changing before you change it.

## Test what you touch

Both halves have fast test suites that need no phone, emulator, GPU or model download. Run the one
for the code you changed before you say it works, and add a test that fails without your change.

### Desktop (Python)

```sh
cd desktop
.venv/bin/python -m pytest -p no:cacheprovider -m "not slow" -q     # several minutes
```

- `desktop/.venv` is made by `./run.sh`, whose first run installs PyTorch and downloads several GB
  of models. Don't run `run.sh` just to test; if the venv is missing, say so.
- Without `-m "not slow"`, two more tests run real models: the default speech model, and the ones
  that read the words on a slide (downloads on first use).
- Tests use a fake engine and build their own audio with PyAV (`tests/conftest.py`).

### Android (Kotlin)

The tests are JVM tests under Robolectric, so no emulator or device is needed. They need JDK 17 or
later and the Android SDK (platform 35, build-tools 35.0.0).

```sh
export JAVA_HOME=~/.jdks/temurin-21 ANDROID_HOME=~/Android/Sdk       # wherever they are installed
./gradlew --no-daemon --console=plain testDebugUnitTest                           # everything
./gradlew --no-daemon --console=plain testDebugUnitTest --tests '*ChaptersTest*'  # one class
```

- Results land in `app/build/test-results/testDebugUnitTest/*.xml`; the UI tests save screenshots
  of what they check to `app/build/screenshots/`.
- Gradle skips tests whose inputs haven't changed. Put `--rerun` after the task name to force them.
- About 22 tests are skipped unless given real engines or a running desktop (`-PsherpaHostDir`,
  `-PdesktopUrl` and so on; see `docs/DEVELOPMENT.md`).
- Run one Gradle command at a time in this project; two fight over its locks.
- If the toolchain is missing, it installs under the home folder without root: a JDK tarball into
  `~/.jdks/`, Android's command-line tools into `~/Android/Sdk/cmdline-tools/latest`, then
  `sdkmanager "platform-tools" "platforms;android-35" "build-tools;35.0.0"`. Accepting the SDK's
  licence is for the person whose machine it is, so ask first.
- On a first run Robolectric downloads an Android runtime jar (about 200 MB for each SDK level)
  from Maven Central with no read timeout, so a stalled connection hangs the test task for good.
  If `:app:testDebugUnitTest` sits there using no CPU, stop Gradle and fetch the jar yourself into
  `~/.m2/repository/org/robolectric/android-all-instrumented/<version>/` with a download that gives
  up on a stall and resumes (`curl -fL --retry 6 --speed-limit 20000 --speed-time 30 -C - ...`).
- An emulator is not part of the test setup. The app ships arm64-only native libraries
  (`abiFilters` in `app/build.gradle.kts`), so its speech and summary models don't run usefully on
  an x86 emulator; the engines are tested on the host instead (`docs/DEVELOPMENT.md`, "Tests").

## Rules that are easy to break

- **`session.json` is shared by the phone and the desktop.** A change to its shape has to be read
  correctly by the other side and by older versions: add fields, don't change the type of an
  existing one, and test it on both sides. What only the desktop owns goes in its sidecar,
  `audiocool-desktop.json`.
- **Never put real recordings, transcripts, or names taken from them, in this repository.** It is
  public. Test audio is generated in the tests or comes from public-domain sources
  (`desktop/tests/data`).
- **The phone API is a contract** (`docs/desktop/api-phone.md`). Additions are listed there under
  "Differences from the original contract".
- **No new dependencies without asking.** The desktop takes uploads as raw request bodies because
  FastAPI's form-upload package is deliberately not installed.
- **Figures in the docs come from open data only.** The pages under `docs/evaluation/` are the
  record of what was tested, on what, how, and who or what checked it; `docs/EVALUATION.md` sums
  it up in charts. When you measure something, add an entry to the record: the data's source
  and licence, the method, the result, and its marks (an agent's run, an agent's check, a
  person's check). Nothing measured on a private recording goes into this repository, totals
  and timings included; where a choice rests on one, say that it has not been measured on open
  data.
- **A chart's numbers are the record's.** The charts are drawn by `docs/figures/draw.py` from
  `docs/figures/figures.json`, where each value names the page of the record it is copied from.
  Change a figure there, run the script, look at both pictures (light and dark), and run it
  with `--check`, which fails when a number is not in the record or a picture is out of step.
- **The docs are short pages with pictures, and a test keeps them so.** A page does one job,
  shows what it is about on its first screen, and folds away what only some readers need;
  each fact has one home, and other pages link to it (`docs/README.md`, "How these pages are
  kept"). Change the page in the same commit as the code it describes. When code names a page,
  it names it from the top of the repository, with the section's heading as it stands
  (`docs/desktop/engines.md`, "The hybrid"); `desktop/tests/test_docs.py` fails on a stale
  name, a broken link, a page off the map or one grown too long.
- **Models are pinned.** The phone downloads each model from a fixed revision and checks its
  SHA-256 (`speakers/VoiceModel.kt` is the pattern); keep that when adding one.
- Comments and docs are plain prose saying what the code does and why. Match the style around
  you, and don't change version numbers unless asked.
