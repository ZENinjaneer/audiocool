# Developing AudioCool Desktop

This page is for contributors to the desktop half: how its tests run, what they cover, and where
the code is. Building the phone app, its tests and releases are in
[Developing AudioCool](../DEVELOPMENT.md).

## Tests

```sh
cd desktop
./run.sh test                 # everything
./run.sh test -m "not slow"   # without the real models
```

`./run.sh test` sets up `desktop/.venv` if needed and passes its arguments to pytest there. Where
the venv is already made, run pytest in it directly, as [CLAUDE.md](../../CLAUDE.md) ("Test what
you touch") says; those are the project's rules for testing a change.

- The fast tests need no GPU and no model download: a fake engine, stand-ins for the models and
  outside services, and audio and video made with PyAV (`tests/conftest.py`).
- The slow ones run the real default speech model on a short public-domain clip
  (`tests/data/jfk.m4a`) and the real slide reader; their models download on first use.
- The tests of the pages' own script (`tests/test_sharing_pages.py` and the others in *Which file
  tests what*, below) run in Node where it is installed, and are skipped where it isn't.
- The Record page and the other pages are checked in a real browser by the tools in
  [Tools reference](tools.md#checks-in-a-real-browser), which need Chrome and are not part of the
  suite.

<details><summary>Which file tests what</summary>

| Area | Test files (in `desktop/tests/`) |
|---|---|
| The phone API and the session format: auth on every route, every endpoint, validation and error codes, uploads, older and newer session data | `test_api.py`, `test_upload.py`, `test_phone_flow.py`, `test_compat.py`, `test_legacy_timing.py`, `test_timing_roundtrip.py`, `test_sidecar_unreadable.py`, `test_pairing_off.py` |
| Jobs and transcription: order, deduplication, persistence across a restart, errors, cancel, falling back to the CPU, what a result says of its own quality | `test_jobs.py`, `test_quality_reporting.py`, `test_engine_quality.py`, `test_vad_coverage.py` |
| Audio and video: AAC decoding, importing, the ADTS writer, splices | `test_audio.py`, `test_media_import.py`, `test_adts.py`, `test_find_splices.py` |
| The web UI's API: search, exports, edits, ranges, import, settings | `test_ui_api.py` |
| Models, engines and GPUs: the default, what is offered, the speaker-by-speaker engines with stand-ins for their workers, live text, waiting for room, the hold | `test_default_model.py`, `test_installed_models.py`, `test_models_asked.py`, `test_pandemonium.py`, `test_hybrid.py`, `test_live.py`, `test_gpus.py`, `test_gpu_hold.py`, `test_waiting_for_room.py` |
| Streams and the Record page: a server killed mid-stream, lost sound and what the pages say of it | `test_streams.py`, `test_loss_promise.py`, `test_pcm_reader.py`, `test_share_sound.py` |
| A meeting recorded in the browser: its channels, its screen, the person recording | `test_meeting.py`, `test_microphone.py`, `test_channels.py`, `test_screen.py` |
| Who is who, and the voice library | `test_naming.py`, `test_people.py`, `test_people_pictures.py`, `test_rooms.py`, `test_line_speakers.py`, `test_voice_profiles.py`, `test_voice_clips.py` |
| Talking at once, and who spoke how much | `test_talkover.py`, `test_stats.py`, `test_figures_page.py`, `test_figures_for_admins.py` |
| The recap and the summary model | `test_recap.py`, `test_summaries.py` |
| Slides | `test_slides.py`, `test_slidetext.py`, `test_slides_app.py` |
| Hosting: other machines refused without the switch and served with it, the `Host` rule, the banner's warning, a self-signed certificate; LAN addresses | `test_hosting.py`, `test_netinfo.py` |
| Agents (MCP) | `test_mcp.py` |
| Sign-in and each person's space, and what one person can't learn of another | `test_auth.py`, `test_signin.py`, `test_signin_attacks.py`, `test_refused.py`, `test_spaces.py`, `test_reissue.py`, `test_side_channels.py`, `test_sharing_the_server.py`, `test_beside_the_live_text.py`, the `test_review*.py` files |
| Sharing, teams and sign-up | `test_sharing.py`, `test_teams.py`, `test_keycloak_teams.py`, `test_team_libraries.py`, `test_team_suggestions.py`, `test_signups.py` |
| The pages' own rules, run in Node | `test_sharing_pages.py`, `test_library_pages.py`, `test_settings_pages.py`, `test_pairing_off_pages.py`, `test_team_suggestion_pages.py`, `test_theme_choice.py` (and parts of `test_figures_page.py`, `test_loss_promise.py`, `test_pcm_reader.py`, `test_share_sound.py`, `test_voice_profiles.py`) |
| The browser tools' own judgements | `test_cluster_check.py`, `test_two_people_check.py`, `test_signin_look_check.py`, `test_tone_faults.py` |
| The models volume and the image's locks | `test_model_volume.py`, `test_locks.py` |
| The documentation: links, the map, page sizes, the pages the code names | `test_docs.py` |
| The real models (slow) | `test_e2e_transcribe.py`, one test of `test_slidetext.py` |

</details>

## Code map

The server is `desktop/audiocool_desktop/`: `__main__.py` starts it, `server.py` has the routes,
`app.py` wires the parts together, `engines/` holds the models, and `static/` is the web UI. The
tools and the image's locks are in `desktop/tools/` and `desktop/docker/` ([tools.md](tools.md)).

<details><summary>Every module (all under <code>desktop/</code>)</summary>

| Path | What it holds |
|---|---|
| `run.sh` | sets up `.venv` and starts the server, the tests or the benchmark |
| `audiocool_desktop/__main__.py` | the command line, the banner, and starting the server |
| `audiocool_desktop/app.py` | wires the parts together: settings, library, models and the job queue |
| `audiocool_desktop/config.py` | the settings file, `config.json` |
| `audiocool_desktop/server.py` | HTTP routes (phone API, web UI API), auth, uploads, import |
| `audiocool_desktop/agents.py` | agents (MCP): the JSON-RPC messages at `/mcp` and the tools |
| `audiocool_desktop/library.py` | library folders, merging desktop data into sessions, imports |
| `audiocool_desktop/search.py` | search across notes, transcripts, titles and slides, by the phone app's rules |
| `audiocool_desktop/jobs.py` | SQLite job queue and the worker thread |
| `audiocool_desktop/engines/` | models (`qwen3.py`, `parakeet.py`; the optional `pandemonium.py` and the worker it runs in another environment, `pandemonium_worker.py`; the optional `hybrid.py`, its worker `hybrid_worker.py` and its join, `hybrid_join.py`), what every engine shares (`base.py`), the tests' stand-in (`fake.py`), VAD and chunking (`vad.py`), lines (`segmenter.py`) |
| `audiocool_desktop/engines/live.py` | live text: the interface, the phrase finder, and the engine that recognizes the open phrase again as it grows |
| `audiocool_desktop/models_cache.py` | downloading the speech models ahead of the first transcription, and which are there to run |
| `audiocool_desktop/model_volume.py` | filling a folder with the models for a server that doesn't download (a container's `/models`): fetching, checking, bundles |
| `audiocool_desktop/gpus.py` | which GPU a model goes on: the GPUs as nvidia-smi has them, the one with the most free memory that has room, waiting for one to have room, and what a program started on it is told |
| `audiocool_desktop/gpuhold.py` | the GPU hold: one GPU's memory kept for the server |
| `audiocool_desktop/sessionfmt.py` | `session.json` validation, voices and speaker turns, Markdown/SRT/TXT exports |
| `audiocool_desktop/turns.py` | speaker turns that didn't come with the transcript, put onto its lines |
| `audiocool_desktop/naming.py` | who is who: what each source's evidence comes to, and which name a voice goes by |
| `audiocool_desktop/people.py` | the voice library (`people.json`), voiceprints with the phone's model, matching |
| `audiocool_desktop/portraits.py` | where in a participant's tile the person is, for their picture |
| `audiocool_desktop/talkover.py` | talking at once: where somebody starts while somebody else is speaking, what came of it and how loud, and their marks in the transcript |
| `audiocool_desktop/stats.py` | who spoke how much: a session's speakers in figures |
| `audiocool_desktop/recap.py` | a session's recap: what the summary model is asked, the checks on what it answers, the days of due dates, the recap as the phone's `summary` |
| `audiocool_desktop/summaries.py` | the summary model: its download, llama.cpp's server and its life, replies as text (for the phone) or held to a JSON schema |
| `audiocool_desktop/screen.py` | the reduced copy kept of a recording's picture, and single frames out of it |
| `audiocool_desktop/screenread.py` | reading a meeting's screen: layouts (detectors), the text reader, the timeline of marked tiles, speech measured against it, speakers told apart by it |
| `audiocool_desktop/slides.py` | the slides of a meeting, found in the kept copy of its screen |
| `audiocool_desktop/slidetext.py` | reading the words on a slide, so that search finds them |
| `audiocool_desktop/channels.py` | a meeting recorded with the microphone beside it: the two channels' levels, which moments are the microphone's alone, how far apart the two are in time, and the one track the models hear |
| `audiocool_desktop/audio.py` | AAC decoding and encoding with PyAV |
| `audiocool_desktop/media.py` | probing audio and video files and storing them as recordings (copy, remux or encode) |
| `audiocool_desktop/streams.py` | recordings that arrive in pieces: append at an offset, ending, picking up after a restart, live text and its saving |
| `audiocool_desktop/adts.py` | AAC written as ADTS frames while the audio arrives; counting a file's whole frames |
| `audiocool_desktop/tls.py` | the self-signed certificate for `--https-self-signed` |
| `audiocool_desktop/netinfo.py` | LAN address detection |
| `audiocool_desktop/auth.py` | sign-in through a provider: the token a request carries, its checks, the provider's keys, groups |
| `audiocool_desktop/spaces.py` | each signed-in person's space: its folders, settings, pairing code and agent token; copying a single-user library in; moving every space to another issuer |
| `audiocool_desktop/sharing.py` | meetings shared between people: the shares in a sidecar, what each role may do, the checks on a share, the admins' openings, the index of what is shared with whom |
| `audiocool_desktop/teams.py` | teams kept as Keycloak groups under one parent, changed through Keycloak's admin API |
| `audiocool_desktop/signups.py` | sign-up: people who signed up at the provider, waiting until an admin lets them in |
| `audiocool_desktop/suggest.py` | the team suggested for a meeting of somebody's own library: names matched to the people on their teams, the threshold, the teams turned down |
| `audiocool_desktop/static/` | the web UI: `index.html`, `app.js` and `app.css`, and the Record page in `record.js`, `record.css`, `pcm-reader.js` (the capture straight from a track, in a worker) and `pcm-worklet.js` (the capture in an audio graph, on the browser's audio thread) |
| `tools/`, `docker/` | the tools and the image's locks ([tools.md](tools.md)) |
| `Dockerfile` | the image ([hosting.md](hosting.md#in-a-container)) |

</details>

## See also

- [Tools reference](tools.md): the tools and checks.
- [Settings reference](settings.md): the options and environment the server reads.
- [Phone API](api-phone.md) and [The web UI: pages and routes](api-web.md).
- [How AudioCool was tested](../EVALUATION.md): what was measured, and how.
