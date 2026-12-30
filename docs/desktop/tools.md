# Tools reference

The scripts that come with AudioCool Desktop, in `desktop/tools/` and `desktop/docker/`, and the
models-volume command in the package. Run them from `desktop/` with the app's Python
(`.venv/bin/python tools/NAME.py`); each script's header says more than this page.

## Trying and measuring

`tools/benchmark.py` measures the speech models' speed and WER (also `./run.sh benchmark`),
`tools/fake_phone.py` plays the phone against a running server, and `tools/live_lag.py` measures
how far live text runs behind. The rest measure one part each: sound that isn't speech, the slide
finder and reader, the Record page's capture, splices in a recording, timer slack, the GPU hold.

<details><summary>Each tool, with its options</summary>

- `tools/benchmark.py`: speed and WER of the speech models on TED-LIUM long-form talks or your own
  audio (also `./run.sh benchmark`). `--models`, `--rows`, `--audio FILE --ref TEXT`, `--json`.
- `tools/fake_phone.py`: plays the phone against a running server (sends a meeting with notes,
  uploads, transcribes, prints the transcript); handy for trying the API. `--url`, `--token`,
  `--audio`, `--note SECONDS TEXT`, `--model`, `--no-transcribe`.
- `tools/live_lag.py`: sends an audio file through the streams API at the speed it was recorded
  and reports how far the live text ran behind; with `--url` and `--token`, against a running
  server, else against one it starts itself.
- `tools/not_speech_check.py`: how often the notice that most of the sound isn't speech comes on
  ([recording.md](recording.md)), in AMI's meetings with and without MUSAN's music laid under
  them, as the live text's detector hears them (no recognizer runs), and how much of the speech
  the live text keeps. The data's folders are given as arguments; `--speech-db` brings the
  meetings to one level first, `--fixed` counts by the fixed floor alone, and the notice's
  settings can be given to try others.
- `tools/slides_check.py`: how well the slide finder does on meetings drawn for it, with known
  slide changes. `--seeds`, `--size`, `--kinds`, `--json`.
- `tools/slide_text.py`: how well the words on slides are read, on slides it draws with words it
  knows. `--seeds`, `--out DIR`, `--json`.
- `tools/capture_ways.py`: reads one fake microphone three ways side by side in headless Chrome
  (the old graph whose output is silent, the capture node without outputs, and the track read
  straight), or the two graphs in Firefox (`--browser firefox`), and prints how much sound each
  got against the time that passed; `--late-timers` gives Chrome's page processes Windows-like
  timers.
- `tools/find_splices.py`: finds where a recording's sound was spliced, where pieces are missing
  and what came after was joined on: jumps of the low-passed waveform, and the grid they fall on
  when whole buffers went missing (480 samples is 10 ms at 48 kHz). Any file PyAV decodes.
  `--json`, `--list`, `--window`.
- `tools/timer_slack.py`: runs a command with Linux timer slack (15.6 ms by default), for Chrome's
  `--renderer-cmd-prefix`. `TIMER_SLACK_NS` sets the slack; `TIMER_SLACK_LOG`, a file, gets a line
  from each process with the slack it got. Linux only.
- `tools/gpu_hold_check.py`: the GPU hold ([gpu.md](gpu.md#holding-a-gpu)) on a real GPU, with
  PyTorch's own allocator: what it takes, the room it gives a model and a program, and what it
  takes back. Run it with `CUDA_VISIBLE_DEVICES` naming one GPU. `--leave MIB`, `--here`,
  `--child`, `--within`.

The record's figures on the Record page's capture come from `tools/capture_ways.py`, and those on
sound that isn't speech from `tools/not_speech_check.py` ([docs/EVALUATION.md](../EVALUATION.md)).

</details>

## Checks in a real browser

These drive the web UI in headless Chrome or Chromium, which they need (or `--chrome PATH`), muted;
`--shots DIR` saves screenshots along the way. They are not part of the test suite. Those for a
server people sign in to need PyJWT and cryptography, which are in `requirements.txt`.

Run a check that records under `flock /tmp/audiocool-browser-check.lock`, and one that only looks
under `flock -s /tmp/audiocool-browser-check.lock`, so that a recording check runs alone.

<details><summary>Each check, and what it covers</summary>

- `tools/record_check.py` (records): records through the Record page with a fake microphone,
  against a server with the fake engines, and checks the meeting that came out (channels, rate,
  length, notes, marks, live text, transcript). Then it records the microphone alone and a meeting
  on screen for 50 s each with Windows-like late timers (`tools/timer_slack.py`; `--hold-up stop`
  stops the page processes 25 ms of every 40 instead) and checks that no sound was lost; then that
  the page says so when sound is lost. Holding the page up needs Linux.
- `tools/meeting_check.py` (records): records a meeting through the Record page, sharing a tab
  that shows a drawn video call: what to share, the two channels, the picture kept and read, the
  voices named, a shared tab closed, the server restarted, and the notices about the shared sound.
  A muted Chrome silences a shared tab, so the meeting's sound is a tone made in the page.
- `tools/session_check.py`: a meeting's page as a person would use it, against stand-in models and
  drawn meetings: the transcript and its speakers, playing, the panel's tabs, naming and
  correcting, the summary (from a stand-in for the summary model's server), and the Jobs page.
- `tools/talkover_check.py`: the marks and figures for people talking at once
  ([talking-at-once.md](talking-at-once.md)), on an invented meeting of three people.
- `tools/signin_check.py`: the web UI of a server people sign in to, with stand-ins for the
  provider and its tokens and people taking turns on one browser profile: what a user and an admin
  see, their settings, codes and agent tokens, and what the browser forgets at Sign out. Only
  oauth2-proxy's sign-out page is a stand-in.
- `tools/sharing_check.py` (records): the pages for teams and sharing ([sharing.md](sharing.md),
  [teams.md](teams.md)), with `tools/signin_check.py`'s stand-ins and the stand-in for Keycloak's
  admin API of `tests/test_keycloak_teams.py`, down to addresses under `#/shared/` that name no
  meeting.
- `tools/voice_profiles_check.py`: the ways a person sounds in the voice library
  ([voices.md](voices.md)), on a server people sign in to.
- `tools/signin_look_check.py`: that Keycloak's sign-in pages are in AudioCool's look; by default
  against the kind cluster's Keycloak. `--keycloak`, `--realm`, `--start`, `--no-sign-up`,
  `--refused-email`, `--first-sign-in NAME --password-file FILE`.
- `tools/cluster_check.py` (records): a person's whole way through a deployment, one profile
  throughout: signing in at the provider, recording the public-domain JFK clip from the fake
  microphone, a phone's meeting, Sign out, and the next person on the same browser seeing nothing
  of the first. By default against the kind cluster (`deploy/kind`); `--app`, `--issuer` and
  `--state` for another; `--stand-in` against this checkout behind stand-ins for oauth2-proxy and
  a Keycloak-shaped provider, all on this computer (its header says what that does and doesn't
  show).
- `tools/two_people_check.py` (records): two people signed in at once, one recording while the
  other's jobs run and they upload: their jobs go on, each sees only their own, and the live text
  keeps up. It prints how long the jobs took, how far the live text ran behind and where each job
  ran. Against a kind cluster by `tools/cluster_check.py`'s addresses and password files, with
  `--app-port` and `--keycloak-port`; `--stand-in` against this checkout with no GPU, and
  `--stand-in-gpus N` gives that stand-in N stand-in GPUs.
- `tools/signup_check.py`: sign-up through a deployment ([sign-up.md](sign-up.md)), against
  Keycloak, oauth2-proxy and the server as they run: two made-up people sign up, an admin lets one
  in and turns the other away, and the check deletes its logins at the end. By default against
  the kind cluster (`--domain audiocool.test`); `--app`, `--issuer`, `--state`, `--admin`,
  `--domain` and `--wrong-domain` for another.
- `tools/screenshots.py`: screenshots of every page, light and dark, into
  `desktop/docs/screenshots/`; needs `pip install playwright` and `playwright install chromium`.
  `--url`, `--session`, `--query`, `--busy SESSION:MODEL`, `--out DIR`.

</details>

### Environment the checks read

<details><summary>Four variables</summary>

| Variable | Read by | What it is |
|---|---|---|
| `AUDIOCOOL_KIND_APP_PORT` | `tools/two_people_check.py` | the kind cluster's app port (default 28480; `--app-port`) |
| `AUDIOCOOL_KIND_KEYCLOAK_PORT` | `tools/two_people_check.py` | its Keycloak port (default 28481; `--keycloak-port`) |
| `AUDIOCOOL_KIND_STATE` | `tools/two_people_check.py` | the folder with each person's password file (`--state`) |
| `TIMER_SLACK_NS`, `TIMER_SLACK_LOG` | `tools/timer_slack.py` | the slack in nanoseconds; a file to note each process's slack in |

</details>

## Setting up the optional engines

Neither is run by `run.sh`; do it once, by hand. Each needs uv or Python 3.12, and each engine needs
Linux and an NVIDIA GPU ([engines.md](engines.md)). Running one again changes only what is out of
date.

| Tool | What it does |
|---|---|
| `tools/setup_pandemonium.sh [DIR]` | builds Pandemonium's environment, into `desktop/.cache/pandemonium` unless given a folder, from the pins in `tools/pandemonium-requirements.txt`, and downloads its two models; needs git |
| `tools/setup_hybrid.sh [DIR]` | builds the hybrid's three environments, into `desktop/.cache/hybrid` unless given a folder, from the locks in `docker/` (whose pins are `tools/sedicow-requirements.txt`, `tools/cohere-requirements.txt` and Pandemonium's), and fetches its code and four models; needs curl, patch and a C++ compiler |

## The image's locks

Each writes lock files, every package at an exact version with its SHA-256, beside itself in
`docker/`. Run one again when its requirements change; each needs uv.

<details><summary>The three lock scripts</summary>

| Tool | Writes | From |
|---|---|---|
| `docker/lock.sh [constraints.txt]` | `docker/requirements-cpu.lock`, `docker/requirements-cuda.lock` | `requirements.txt` and `run.sh`'s PyTorch version |
| `docker/pandemonium-lock.sh` | `docker/requirements-pandemonium.lock`, which the models volume's `pandemonium` part installs in the image (NeMo from GitHub's archive of its commit, checked by its SHA-256 as well) | `tools/pandemonium-requirements.txt` |
| `docker/hybrid-lock.sh` | `docker/requirements-sedicow.lock`, `docker/requirements-cohere.lock`, each for Python 3.12 and with each package's index | `tools/sedicow-requirements.txt`, `tools/cohere-requirements.txt` |

</details>

## The models volume

`python -m audiocool_desktop.model_volume` fills a folder with the models for a server that
doesn't download (a container's `/models`, a cluster's volume): the parts the server pins itself,
`text-reader`, `voiceprint`, `summaries`, `pandemonium` and `hybrid`, and speech models named as
`REPO@REVISION`, every file checked. In a container: [hosting.md](hosting.md#in-a-container); in a
cluster: [docs/deploy/models.md](../deploy/models.md).

<details><summary>Its commands</summary>

| Command | What it does |
|---|---|
| `list` | the parts the server pins, and their sizes |
| `fetch --into DIR [PART ...] [--speech REPO@REVISION ...] [--from-cache HUB]` | fills a folder, checking every file |
| `verify --into DIR` | checks every file the folder's manifest (`audiocool-models.json`) lists |
| `wait --into DIR [PART ...] [--speech ...] [--timeout SECONDS]` | waits until the manifest lists these |
| `bundle --out FILE.tar [PART ...] [--speech ...] [--from-cache HUB] [--work DIR]` | fills one tar, with `FILE.tar.sha256` beside it, to carry to a machine without the internet |
| `unpack SOURCE --into DIR [--sha256 HEX] [--wait SECONDS]` | checks a bundle (a file, or an http(s) address), unpacks it and checks every file again |

`--from-cache` copies what another Hugging Face cache (a `hub` folder) holds at those revisions
before downloading anything; `$HF_ENDPOINT` points the downloads at a mirror. It downloads, so in
the image run it with `HF_HUB_OFFLINE=0`; the `pandemonium` and `hybrid` parts are filled in the
image itself.

</details>

## See also

- [Developing AudioCool Desktop](development.md): the tests, and where the code is.
- [Settings reference](settings.md): the server's options and environment.
- [Try AudioCool on one machine with kind](../deploy/kind.md): the cluster the deployment checks
  run against.
