# Settings reference

Every command-line option, environment variable and settings-file key that AudioCool Desktop
reads, with its default and the page that explains it. It is for looking things up; to get
started, read [Run AudioCool Desktop on your computer](run.md).

## Commands

| Command | What it does |
|---|---|
| `./run.sh [OPTION ...]` | sets up `desktop/.venv` if needed, then starts the server (`python -m audiocool_desktop`) |
| `./run.sh --help` | lists the options below |
| `./run.sh test [PYTEST ARGS]` | runs the tests ([development.md](development.md)) |
| `./run.sh benchmark [ARGS]` | runs `tools/benchmark.py` ([tools.md](tools.md)) |
| `python -m audiocool_desktop.spaces ...` | people's spaces on a server people sign in to ([below](#the-spaces-command)) |
| `python -m audiocool_desktop.model_volume ...` | fills a folder with the models ([tools.md](tools.md#the-models-volume)) |

## Command-line options

| Option | Default | What it does | Explained in |
|---|---|---|---|
| `--host ADDRESS` | `0.0.0.0` (the LAN), or `$AUDIOCOOL_HOST` | the address to listen on; `127.0.0.1` keeps it to this machine | [hosting.md](hosting.md) |
| `--port PORT` | `8765`, or `$AUDIOCOOL_PORT` | the port; the phone expects 8765 | [run.md](run.md) |
| `--library DIR` | the saved setting (at first `~/AudioCool Library`), or `$AUDIOCOOL_LIBRARY` | the library folder, for this run only: not saved | [library.md](library.md) |
| `--home DIR` | `~/.config/audiocool-desktop`, or `$AUDIOCOOL_HOME` | the settings folder ([below](#files)) | this page |
| `--no-prefetch` | off | doesn't download the default model at start; it comes at the first transcription | [models.md](models.md) |
| `--no-pairing` | off | pairs no phone: no Pair page or code, the phone API refused (also `AUDIOCOOL_PAIRING=off`) | [hosting.md](hosting.md#without-phones) |
| `--log-level LEVEL` | `info`, or `$AUDIOCOOL_LOG` | how much the log says: `debug`, `info`, `warning`, `error` | |
| `--remote-ui` | off, or `$AUDIOCOOL_REMOTE_UI` | serves the web UI to other machines too; it has no login | [hosting.md](hosting.md) |
| `--allow-host NAME` | none | with `--remote-ui`: another name the server is opened by; repeatable | [hosting.md](hosting.md) |
| `--https-cert FILE` | none | serves over HTTPS with this certificate (PEM); needs `--https-key` | [hosting.md](hosting.md#serve-it-over-https) |
| `--https-key FILE` | none | the private key (PEM) of `--https-cert` | [hosting.md](hosting.md#serve-it-over-https) |
| `--https-self-signed` | off | serves over HTTPS with a certificate made by `openssl`, kept in the settings folder; not with `--https-cert` | [hosting.md](hosting.md#serve-it-over-https) |

The server doesn't start (exit status 2) when the port is taken, when a certificate or key file
doesn't exist, or when a setting below has a value it doesn't take. The message says which.

<details><summary>What the server says when it won't start</summary>

| Message | What it means |
|---|---|
| `Port 8765 is already in use by another program.` | stop that program (`ss -ltnp 'sport = :8765'` names it) or give `--port` |
| `--https-cert and --https-key go together` | one was given without the other |
| `give a certificate (--https-cert, --https-key) or have one made (--https-self-signed), not both` | both ways were given |
| `FILE doesn't exist` | a certificate or key file isn't there |
| `Can't serve over HTTPS: ...` | the self-signed certificate couldn't be made; the rest says why (`openssl` isn't installed, say) |
| `AUDIOCOOL_PAIRING: ... (on, or off to pair no phone)` | a word the setting doesn't take |
| `Sign-in through a provider needs PyJWT and cryptography (desktop/requirements.txt): ...` | an `AUDIOCOOL_OIDC_*` name is set and those packages are missing |
| `Can't sign people in: ...` | a sign-in setting is missing, unknown or wrong ([sign-in.md](sign-in.md)) |
| `Teams (AUDIOCOOL_TEAMS_*) need sign-in through a provider (AUDIOCOOL_OIDC_*)` | teams without sign-in |
| `Can't keep teams: ...` | a teams setting is missing, unknown or wrong ([teams.md](teams.md)) |
| `Sign-up (AUDIOCOOL_SIGNUP_*) needs sign-in through a provider (AUDIOCOOL_OIDC_*) and the teams client (AUDIOCOOL_TEAMS_*), ...` | sign-up without both |
| `Can't take sign-ups: ...` | the sign-up setting is wrong ([sign-up.md](sign-up.md)) |
| `AUDIOCOOL_PUBLIC_URL: ...`, and the same for `AUDIOCOOL_TRUSTED_PROXIES`, `AUDIOCOOL_SIGNOUT_URL`, `AUDIOCOOL_TOKENS_LAPSE_DAYS` | that value makes no sense (read only with sign-in on) |

</details>

## Environment variables

A variable that names an option above is that option's default; the option wins. The tools'
own options and variables are on [tools.md](tools.md).

### The server

<details><summary>Address, port, folders, pairing and the default model</summary>

| Variable | Default | What it does | Explained in |
|---|---|---|---|
| `AUDIOCOOL_HOST` | `0.0.0.0` | `--host` | [hosting.md](hosting.md) |
| `AUDIOCOOL_PORT` | `8765` | `--port` | [run.md](run.md) |
| `AUDIOCOOL_LIBRARY` | the saved setting | `--library`: the library folder for one run | [library.md](library.md) |
| `AUDIOCOOL_HOME` | `$XDG_CONFIG_HOME/audiocool-desktop`, else `~/.config/audiocool-desktop` | the settings folder (`--home` wins) | [below](#files) |
| `AUDIOCOOL_LOG` | `info` | `--log-level` | |
| `AUDIOCOOL_REMOTE_UI` | off | `1`, `true`, `yes` or `on` is `--remote-ui` | [hosting.md](hosting.md) |
| `AUDIOCOOL_PAIRING` | on | `off`, `0`, `no`, `false` turn pairing off; `on`, `1`, `yes`, `true` or empty leave it on; anything else stops the server | [hosting.md](hosting.md#without-phones) |
| `AUDIOCOOL_DEFAULT_MODEL` | none | a deployment's default model, by its id (`hybrid`, say): used where Settings choose none, and on a server people sign in to for each person until they choose another (the chart's `models.default`) | [models.md](models.md) |
| `AUDIOCOOL_LAN_IPS` | found by the server | the LAN addresses the banner and the Pair page give the phone, separated by commas, instead of those found | [run.md](run.md) |

</details>

### Engines and GPUs

<details><summary>The optional engines' Pythons, waiting for room, the hold, which GPUs</summary>

| Variable | Default | What it does | Explained in |
|---|---|---|---|
| `AUDIOCOOL_PANDEMONIUM_PYTHON` | `"pandemoniumPython"` in `config.json` | the Python of Pandemonium's environment, for one run | [engines.md](engines.md) |
| `AUDIOCOOL_NEMOTRON_PYTHON` | `"nemotronPython"` | the hybrid's diarizer environment's Python | [engines.md](engines.md) |
| `AUDIOCOOL_SE_DICOW_PYTHON` | `"seDicowPython"` | SE-DiCoW's environment's Python | [engines.md](engines.md) |
| `AUDIOCOOL_COHERE_PYTHON` | `"coherePython"` | Cohere Transcribe 2.0's environment's Python | [engines.md](engines.md) |
| `AUDIOCOOL_GPU_WAIT_FOR_ROOM` | off | `1`, `yes`, `true` or `on`: never loads a model on a GPU without room for it (the chart's `gpu.waitForRoom`) | [gpu.md](gpu.md#waiting-for-room) |
| `AUDIOCOOL_GPU_HOLD` | off | `1`, `yes`, `true` or `on`, or a GPU's UUID: keeps one GPU's memory for the server (the chart's `gpu.hold`) | [gpu.md](gpu.md#holding-a-gpu) |
| `CUDA_VISIBLE_DEVICES` | every GPU | the GPUs the server may use, by nvidia-smi's numbers or UUIDs | [gpu.md](gpu.md) |
| `CUDA_DEVICE_ORDER` | | set to `PCI_BUS_ID` by the server, whatever it was | [gpu.md](gpu.md) |

</details>

### Models and downloads

<details><summary>Where models are kept, working offline, a mirror, run.sh's Python</summary>

| Variable | Default | What it does | Explained in |
|---|---|---|---|
| `HF_HOME` | `desktop/.cache/huggingface` | where the models are kept (Hugging Face's cache); in the image, `/models/huggingface` | [models.md](models.md) |
| `HF_HUB_OFFLINE` | unset | `1`: nothing is downloaded, and only the models in the cache are offered (the image sets it) | [models.md](models.md) |
| `HF_ENDPOINT` | `https://huggingface.co` | a mirror of Hugging Face for `model_volume`'s downloads | [tools.md](tools.md#the-models-volume) |
| `PYTHON` | `python3.12`, else `python3` | the Python `run.sh` makes `desktop/.venv` with, where uv isn't installed | [run.md](run.md) |

</details>

### Sign-in, teams and sign-up

Sign-in is on as soon as any `AUDIOCOOL_OIDC_*` name is in the environment, even empty (as a chart
renders a value nobody set); then a needed one missing or empty, an unknown name or a bad value
stops the server. The same goes for `AUDIOCOOL_TEAMS_*` (which needs sign-in) and
`AUDIOCOOL_SIGNUP_*` (which needs both). Groups are named by their full path, as Keycloak writes
them with "Full group path" on; a bare name stops the server. Sign-in needs PyJWT and cryptography
(`desktop/requirements.txt`).

<details><summary>Sign-in through a provider</summary>

| Variable | | Example | What it is |
|---|---|---|---|
| `AUDIOCOOL_OIDC_ISSUER` | needed | `https://sso.example.com/realms/example` | the tokens' `iss`, exactly (Keycloak: the realm's address, no trailing slash) |
| `AUDIOCOOL_OIDC_AUDIENCE` | needed | `audiocool` | what a token's `aud` must name: the proxy's client id |
| `AUDIOCOOL_OIDC_USERS_GROUP` | needed | `/audiocool-users` | who may use it: a group's full path |
| `AUDIOCOOL_OIDC_ADMINS_GROUP` | | `/audiocool-admins` | who manages it, through the browser (they may use it too), and sees who spoke how much ([sharing.md](sharing.md)): a group's full path |
| `AUDIOCOOL_OIDC_GROUPS_CLAIM` | | `groups` (the default) | the claim the groups are in |
| `AUDIOCOOL_OIDC_CLIENTS` | | `audiocool,audiocool-cli` | the clients whose tokens are taken (`azp`), separated by commas; unless given, the proxy's alone (the audience) |
| `AUDIOCOOL_OIDC_JWKS_URL` | | `https://keycloak.sso.svc:8443/realms/example/protocol/openid-connect/certs` | where the provider's keys are, instead of its discovery document |
| `AUDIOCOOL_OIDC_JWKS_FILE` | | `/etc/audiocool/jwks.json` | or a file of them (a JWK Set); not both |
| `AUDIOCOOL_OIDC_INSECURE_HTTP` | | `yes` | take the issuer and the keys over plain `http://`, for a test cluster only: `yes`, `true`, `on`, `1`, or `no`, `false`, `off`, `0`, empty |
| `SSL_CERT_FILE` | | | the certificate authorities the provider's HTTPS is checked against, instead of the system's (a private CA) |

</details>

<details><summary>Behind the proxy (read only while sign-in is on)</summary>

| Variable | Unset | What it does |
|---|---|---|
| `AUDIOCOOL_PUBLIC_URL` | the address the browser asked for (its `Host`, and `X-Forwarded-Proto`) | the address the Pair page gives the phone, such as `https://audiocool.example.com` (with a port, if any; no path). Its host also counts as the server's own name for `/mcp`'s check of a web page's `Origin`. |
| `AUDIOCOOL_TRUSTED_PROXIES` | every request behind a proxy counts as the proxy's | the proxies in front, addresses or networks (`127.0.0.1, 10.0.0.0/8`), whose `X-Forwarded-For` is read back to find the address wrong codes are counted by. With oauth2-proxy beside the server, name `127.0.0.1`, and the ingress's network if one is in front of it. |
| `AUDIOCOOL_SIGNOUT_URL` | `/oauth2/sign_out`, the proxy's sign-out | where the page's Sign out goes: a path on the server or an `http(s)://` address |
| `AUDIOCOOL_TOKENS_LAPSE_DAYS` | `30` | the days a person's pairing code and agent token work after their last browser sign-in; `0`: no lapse ([spaces.md](spaces.md#codes-that-lapse)) |

</details>

<details><summary>Teams</summary>

| Variable | | Example | What it is |
|---|---|---|---|
| `AUDIOCOOL_TEAMS_CLIENT_ID` | needed | `audiocool-teams` | the server's client at Keycloak: confidential, with a service account |
| `AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE` | needed | `/etc/audiocool/teams/client-secret` | a file holding its secret, read again each time the server signs in (a new secret is taken up without a restart) |
| `AUDIOCOOL_TEAMS_PARENT_GROUP` | | `/audiocool-teams` (the default) | the group teams are made under, as its full path; never the users or admins group, nor one above or under them |
| `AUDIOCOOL_TEAMS_CREATORS` | | `users` (the default) or `admins` | who may make a team |
| `AUDIOCOOL_TEAMS_MAX_PER_PERSON` | | `20` (the default) | the most teams one person makes, 1 to 10000; admins make any number |
| `AUDIOCOOL_TEAMS_KEYCLOAK_URL` | | `https://keycloak.sso.svc:8443` | Keycloak's address before `/realms`, where the server reaches it (inside a cluster, say); unless given, the issuer's |

Teams are kept in Keycloak, so the issuer has to be a Keycloak realm's (`.../realms/NAME`).

</details>

<details><summary>Sign-up</summary>

| Variable | | Example | What it is |
|---|---|---|---|
| `AUDIOCOOL_SIGNUP_GROUP` | needed | `/audiocool-signups` | the group Keycloak puts each sign-up in, as its full path; never the users or admins group or the teams' parent, nor one above or under them |

Sign-up is on when that name is in the environment, and needs sign-in and teams.

</details>

## The settings file

`config.json` in the settings folder. The server makes it on the first start and writes it when
the Settings or Pair pages change something; it is readable by you only. A switch is on unless it
is set to `false`, as in `"voiceLibrary": false`. Where people sign in, each person's own settings
(`yourName`, `defaultModel`, `voiceLibrary`, `keepScreen`, `autoTellVoices`, `autoRecap`,
`glossary`) are in the `config.json` of their space ([spaces.md](spaces.md)); the rest are the
server's.

<details><summary>Every key</summary>

| Key | Default | What it is | Changed on |
|---|---|---|---|
| `token` | made on the first start (8 characters; 16 in a person's space) | the pairing code | Pair (New code) |
| `name` | the computer's host name | the computer's name | Settings › This computer |
| `library` | `~/AudioCool Library` | the library folder | Settings › This computer |
| `defaultModel` | none: `$AUDIOCOOL_DEFAULT_MODEL`, else the first model offered ([models.md](models.md)) | the default model; on a single-user install, one not yet downloaded is fetched at the next start | Settings › Transcription |
| `liveModel` | none: the default model | the model that writes live text while recording | Settings › Transcription |
| `yourName` | none | what your voice is called in meetings you record ([voices.md](voices.md)) | Settings › You |
| `glossary` | none | names and terms for Qwen3-ASR, separated by commas ([models.md](models.md)) | `config.json` alone, unless people sign in (Settings › You, at most 4,000 characters) |
| `keepScreen` | on unless `false` | whether an imported video's picture is kept, reduced, to read who speaks | Settings › Voices |
| `voiceLibrary` | on unless `false` | whether voices are remembered and matched | Settings › Voices |
| `autoTellVoices` | on unless `false` | whether voices are told apart by themselves after a transcription | Settings › Voices |
| `autoRecap` | on unless `false` | whether a recap is written by itself, with the summary model set up ([recap.md](recap.md)) | Settings › Summaries |
| `agentToken` | none: no agent let in | the token agents show on `/mcp` ([agents.md](agents.md)) | Settings › Phone and agents |
| `pandemoniumPython` | none | the Python of Pandemonium's environment ([engines.md](engines.md)) | `config.json` |
| `nemotronPython`, `seDicowPython`, `coherePython` | none | the Pythons of the hybrid's three environments ([engines.md](engines.md)) | `config.json` |
| `modelsAsked` | none | on a server people sign in to, the models an admin asked for that it didn't have: a job may fetch them | an admin's asking ([models.md](models.md)) |

</details>

## The Settings page

The web UI's Settings (`#/settings`) is in sections, one shown at a time, each at an address of its
own. The Save of any section sends what changed in every section, so a change left in a section
not shown isn't lost.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../desktop/docs/screenshots/settings-dark.png">
  <img src="../../desktop/docs/screenshots/settings-light.png" alt="Settings with its sections at the side, You to This computer, and Transcription open: the default model, the model for live text, and the speech models.">
</picture>

<details><summary>The sections and what is in each</summary>

| Section | Address | What is in it |
|---|---|---|
| You | `#/settings` | who is signed in, with Sign out; your name for the meetings you record; names and terms (where people sign in) |
| Transcription | `#/settings/transcription` | default model, the model for live text, and a line for each speech model that opens on what it is and its limitations |
| Voices | `#/settings/voices` | keeping a video's picture and telling voices apart; the voice library, a line for each person ([voices.md](voices.md)) |
| Summaries | `#/settings/summaries` | the summary model, and whether it summarizes a meeting by itself ([recap.md](recap.md)) |
| Phone and agents | `#/settings/phone` | until when the pairing code works, and whether agents are let in ([agents.md](agents.md)); with pairing off it is **Agents**, at `#/settings/agents` |
| People | `#/settings/people` | an admin's alone: everybody's space on the server, with their meetings ([sharing.md](sharing.md)) |
| This computer | `#/settings/about` | **This server** where people sign in: the name shown to the phone, the library folder, the version |

Where people sign in, the computer's name and the model for live text are an admin's to change,
and the library folder can't be changed from the page.

</details>

## The spaces command

`python -m audiocool_desktop.spaces` works on people's spaces on a server people sign in to, with
the server stopped. What each does, and when to use it, is on [spaces.md](spaces.md).

<details><summary>Its commands and options</summary>

| Command | Options | What it does |
|---|---|---|
| `copy-in` | `--subject SUB --from-home DIR --from-library DIR --home DIR --library DIR`, `[--issuer URL] [--username NAME]` | copies a single-user library, voice library and settings into a person's space |
| `whose` | `--subject SUB --home DIR [--issuer URL]` | says whose a person's space is, changing nothing |
| `key` | `--subject SUB [--issuer URL]` | prints the key of a person's space (the name of its folders) |
| `reissue` | `--from URL --to URL --home DIR --library DIR`, `[--dry-run] [--server-stopped] [--json]` | moves every space of one issuer to its key under another (a Keycloak realm renamed) |

`--issuer` is `$AUDIOCOOL_OIDC_ISSUER` unless given, and another one is refused. `--home` and
`--library` are the server's settings and library folders.

</details>

## Files

| What | Where |
|---|---|
| The settings folder | `~/.config/audiocool-desktop`; `$AUDIOCOOL_HOME` or `--home` move it |
| Settings: pairing code, library folder, computer name, default model, the model for live text | `~/.config/audiocool-desktop/config.json` |
| The job queue (SQLite) | `~/.config/audiocool-desktop/jobs.db` |
| The voice library (remembered voices) | `~/.config/audiocool-desktop/people.json`, and the speech each voiceprint was made of in `people-clips/` beside it, readable by you only; never in the library ([voices.md](voices.md)) |
| The self-signed certificate | `~/.config/audiocool-desktop/tls` |
| Each person's space, where people sign in | `spaces/` in the settings folder ([spaces.md](spaces.md)) |
| Who was turned away at sign-up | `signups.json` in the settings folder ([sign-up.md](sign-up.md)) |
| The library | `~/AudioCool Library` by default ([library.md](library.md)) |
| The speech models | `desktop/.cache/huggingface`, or your own `$HF_HOME` |
| The summary model and llama.cpp | `desktop/.cache/summaries` ([recap.md](recap.md)) |
| Pandemonium's and the hybrid's environments | `desktop/.cache/pandemonium` and `desktop/.cache/hybrid` by default ([tools.md](tools.md#setting-up-the-optional-engines)) |

## See also

- [Run AudioCool Desktop on your computer](run.md)
- [Host AudioCool Desktop on a server](hosting.md)
- [GPUs on a server](gpu.md)
- [Tools reference](tools.md): the tools' own options.
