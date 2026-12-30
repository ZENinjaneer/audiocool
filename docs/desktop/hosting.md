# Host AudioCool Desktop on a server

This page is for running AudioCool Desktop on a server, one with a GPU say, and using it from
another machine's browser: open it, press the red button, talk. None of it is on by default.

```mermaid
flowchart TD
    browser["A browser on another machine"]
    tunnel["SSH tunnel: nothing to turn on"]
    plain["http:// and --remote-ui: no microphone"]
    https["https:// and --remote-ui: everything"]
    server["The server, port 8765"]
    phone["The phone app"]
    agent["An AI agent"]
    browser --> tunnel --> server
    browser --> plain --> server
    browser --> https --> server
    server ---|"/api/ and the pairing code"| phone
    server ---|"/mcp and the agent token"| agent
```

Browsers give a page the microphone only over HTTPS or on `localhost`, so `http://<server>:8765/`
opens the library but can't record, and `https://<server>:8765/` does both.

> [!WARNING]
> **The web UI has no login of its own.** With `--remote-ui`, anyone who can reach the port can
> read, play, change and delete every recording and transcript in the library, record into it,
> see the pairing code and change the settings. Use it only where everyone who can reach the port
> may, or use an SSH tunnel. For a server several people sign in to, see
> [Signing in with a provider](sign-in.md).

## Through an SSH tunnel

On the machine with the browser:

```sh
ssh -L 8765:localhost:8765 you@server         # then open http://localhost:8765/
```

The browser talks to its own `localhost`, so the microphone works, and the server sees a request
from itself, so it serves the web UI. Start the server with `--host 127.0.0.1` if no phone needs
it. On a server others log in to, the web UI then trusts every account there.

## Serve the web UI to other machines

```sh
./run.sh --remote-ui --https-self-signed      # then open https://<server address>:8765/
```

`--remote-ui` (or `AUDIOCOOL_REMOTE_UI=1`) serves the web UI to other machines. Without it they
get a page that says the web UI only opens on that computer.

The page must be opened by one of the server's own names: any IP address, its host name (and
`<host name>.local`), its full name, `localhost`, or the computer name set in Settings; any other
`Host` is refused. For an alias in your DNS, add `--allow-host recorder.example`, as often as
needed.

## Serve it over HTTPS

Over plain HTTP the Record page can't record, and says so. Pick one:

- `--https-cert FILE --https-key FILE`: a certificate you have (PEM). One your devices trust, for
  the name you open the server by, is best: no warning, and the phone can pair over HTTPS too.
- `--https-self-signed` makes one with `openssl` (which has to be installed), kept in
  `~/.config/audiocool-desktop/tls`. The browser warns once; go on. **The phone app doesn't
  accept such a certificate**, so a phone can't pair with a server run this way.

With either, everything is HTTPS: the web UI, the phone API and the pairing QR code.

<details><summary>What the self-signed certificate covers</summary>

The machine's host name, its full name, `localhost` and 127.0.0.1, its LAN addresses, the `--host`
address where one is given, and any `--allow-host` names. It is good for a little over a year, and
made again when it has run out or the addresses have changed.

</details>

## What else other machines can reach

Unless the server listens on `127.0.0.1` alone, other machines reach two routes whatever the
switches: `/api/` for the phone ([api-phone.md](api-phone.md)), behind the pairing code; and
`/mcp` for AI agents ([agents.md](agents.md)), behind the agent token made in Settings (none until
then). After 10 wrong codes in a minute from one address, its guesses are slowed down. Where people
sign in, each has a code and token of their own ([spaces.md](spaces.md#the-phone-and-agents)).

## A recording over the network

The browser sends the audio about four times a second, so closing the tab or losing the network
loses almost nothing. While the server can't be reached the page records on, and sends what it
holds when the server answers again, even after a restart.

## Without phones

```sh
./run.sh --no-pairing          # or AUDIOCOOL_PAIRING=off
```

Where nobody pairs a phone, turn pairing off. `AUDIOCOOL_PAIRING` takes `off`, `0`, `no` or
`false` to turn it off; `on`, `1`, `yes`, `true` or nothing leave it on; any other word stops the
server. The chart's `app.pairing: false` sets it, and has the proxy let none
of `/api/` through without a sign-in. Pairing is on unless asked.

- Every phone API route is refused, before any token is looked at:
  `403 {"error": "pairing with a phone is off on this server"}`, which the phone app shows.
- The Record page, imports, the web UI and agents work as before.
- The banner says `Pairing: off: no phone is paired, and the phone API is refused`.

<details><summary>What else changes with pairing off</summary>

- Nobody is offered it. The web UI has no Pair page (its address shows the page an unknown one
  does) and no Pair in the top bar, gives no pairing code, and says nothing of a phone. Settings
  has a section for agents alone (`#/settings/agents`), and an admin's People has no New pairing
  code and speaks of agent tokens alone. `/ui/api/info` says `"pairing": false`, which is how the
  page knows.
- The 403 is the same for the code of a phone paired before, a provider's token or none. No route
  gives or makes a pairing code: the Pair page's (`/ui/api/pair`, `/ui/api/pair/reset`) and an
  admin's (`/ui/api/admin/accounts/{key}/pairing`) answer the same 403. A person's code is kept,
  and works again if pairing is turned on again.
- The banner prints no pairing code or phone address.
- Where people sign in, what lapses ([spaces.md](spaces.md#codes-that-lapse)) is then their agent
  token alone.

</details>

## In a container

`desktop/Dockerfile` builds the server as an image, in two flavours chosen at build time:

```sh
docker build -f desktop/Dockerfile --build-arg FLAVOUR=cpu  -t audiocool-desktop:1.1.0-cpu  desktop   # 1.9 GB
docker build -f desktop/Dockerfile --build-arg FLAVOUR=cuda -t audiocool-desktop:1.1.0-cuda desktop   # PyTorch for CUDA 12.8
```

Every package is pinned with its SHA-256 (`docker/requirements-cpu.lock`,
`docker/requirements-cuda.lock`; [tools.md](tools.md)). The image holds no model, downloads
nothing (`--no-prefetch`, `HF_HUB_OFFLINE=1`), runs as user 10001 and writes only to its mounts,
so its root file system can be read-only.

<details><summary>The mounts</summary>

| Mount | What | Set by |
|---|---|---|
| `/library` | the library of meetings | `$AUDIOCOOL_LIBRARY` |
| `/settings` | `config.json`, the job queue, the voice library | `$AUDIOCOOL_HOME` |
| `/models` | the models, filled beforehand; read-only is enough | `$HF_HOME` is `/models/huggingface` |
| `/tmp` | imports in progress, audio being worked on, caches, and what the optional engines' Triton and PyTorch compile | |

</details>

Fill `/models` first with `model_volume` in the same image, with `HF_HUB_OFFLINE=0`
([its commands](tools.md#the-models-volume); `bundle` and `unpack` carry a volume to a machine
without the internet). Then start it. The browser is outside the container, so the web UI needs
`AUDIOCOOL_REMOTE_UI=1`; the port published on 127.0.0.1 keeps it to this computer:

```sh
docker run --rm -e HF_HUB_OFFLINE=0 -v audiocool-models:/models audiocool-desktop:1.1.0-cpu \
  python -m audiocool_desktop.model_volume fetch --into /models text-reader voiceprint \
  --speech nvidia/parakeet-tdt-0.6b-v3@541d1f99c6b0c3cd0b11a95167540bb8edefd82b
docker run --read-only --tmpfs /tmp -p 127.0.0.1:8765:8765 -e AUDIOCOOL_REMOTE_UI=1 \
  -v audiocool-models:/models:ro -v audiocool-library:/library -v audiocool-settings:/settings \
  audiocool-desktop:1.1.0-cpu
```

For several people behind a sign-in in Kubernetes, use the chart
([docs/deploy/install.md](../deploy/install.md)).

### What the image leaves to the models volume

The models volume's `summaries` part holds the summary model and llama.cpp (the `cuda` flavour,
with a GPU); in a read-only container their folder, `/opt/audiocool/desktop/.cache/summaries`, has
to be a mount. Its `pandemonium` part holds Pandemonium's environment (6.9 GB) and two models, and
`hybrid` the hybrid's three environments (about 20 GB) and four models. Fill those two in the
`cuda` image itself, and tell the server each environment's Python:

```sh
docker run --rm -e HF_HUB_OFFLINE=0 -v audiocool-models:/models audiocool-desktop:1.1.0-cuda \
  python -m audiocool_desktop.model_volume fetch --into /models pandemonium
docker run ... -e AUDIOCOOL_PANDEMONIUM_PYTHON=/models/pandemonium/venv/bin/python audiocool-desktop:1.1.0-cuda

docker run --rm -e HF_HUB_OFFLINE=0 -v audiocool-models:/models audiocool-desktop:1.1.0-cuda \
  python -m audiocool_desktop.model_volume fetch --into /models hybrid
docker run ... -e AUDIOCOOL_NEMOTRON_PYTHON=/models/nemo/venv/bin/python \
  -e AUDIOCOOL_SE_DICOW_PYTHON=/models/sedicow/venv/bin/python \
  -e AUDIOCOOL_COHERE_PYTHON=/models/cohere/venv/bin/python audiocool-desktop:1.1.0-cuda
```

<details><summary>What the two environments are made of</summary>

- Pandemonium's (another PyTorch and NeMo) comes from `docker/requirements-pandemonium.lock`, the
  one file of it in the image.
- The hybrid's three (NeMo's, SE-DiCoW's and Cohere Transcribe 2.0's, each with another PyTorch
  and Transformers than the image's) come from `docker/requirements-pandemonium.lock` (NeMo's,
  without Pandemonium's code), `docker/requirements-sedicow.lock` and
  `docker/requirements-cohere.lock`, with SE-DiCoW's inference code (TS-ASR-Whisper, with BUT
  Speech@FIT's patch and decoding settings) beside its environment, every file checked by its
  SHA-256. The part has nothing of Parakeet's or Pandemonium's.
- The `cuda` image has a C compiler (Debian's gcc and the C library's headers), without which
  Pandemonium can't run on a GPU: Triton builds its CUDA driver module and NeMo's kernels with it
  the first time they are used, into `/tmp`. It has Debian's g++ as well, for meeteval, one of
  SE-DiCoW's packages, which is built from C++ source.

</details>

## See also

- [GPUs on a server](gpu.md): shared with other programs.
- [Settings reference](settings.md): every option and environment variable.
- [Signing in with a provider](sign-in.md).
- [The models volume](../deploy/models.md) in Kubernetes.
