# AudioCool Desktop

AudioCool Desktop is the PC companion of the AudioCool Android app: the phone sends it recordings
over the same Wi-Fi, and it sends back better transcripts from much larger speech models on the
GPU. It also records, imports and keeps meetings of its own, on your computer or
[on a server](../docs/desktop/hosting.md) for a team.

```mermaid
flowchart TD
  phone["Phone app"] -- "recordings, notes" --> desktop["AudioCool Desktop"]
  desktop -- "transcripts, summaries" --> phone
  browser["Your browser"] -- "record, import, read" --> desktop
  desktop --- models["Speech models, on the GPU or the CPU"]
```

<img src="docs/screenshots/meeting-play.gif" alt="In the Library a click opens the meeting Weekly sync; it plays, and the transcript lights the line and the word being played; after scrolling on, a click on a later line plays the meeting from there">

The meetings and people in these pages' pictures are invented, and the animation runs faster than
the player does.

## What it does

- **Records** [a meeting in the browser](../docs/desktop/recording.md), with its sound, your
  microphone and its screen, or imports any audio or video file.
- **Transcribes** with Qwen3-ASR 1.7B or Parakeet, on the GPU or the CPU, and speaker by speaker
  with the hybrid or Pandemonium ([The speech models](../docs/desktop/models.md)).
- **Tells [who is who](../docs/desktop/voices.md)** from names you give, the meeting's screen and
  voices it remembers, and marks where people [talk at once](../docs/desktop/talking-at-once.md).
- **Summarizes** each meeting in [the recap](../docs/desktop/recap.md), and writes the phone's
  summaries.
- **Keeps [the library](../docs/desktop/library.md)** in the phone's backup layout, to search,
  play, edit and export to Markdown, SRT or text.

## What you need

Linux or WSL2 with bash and Python 3.12 (or uv), and an NVIDIA GPU for the best model; without
one it transcribes on the CPU.

## Run it

```sh
cd desktop
./run.sh
```

Then open `http://localhost:8765/`. To pair the phone, open **Pair** and scan the QR code.
[Run AudioCool Desktop](../docs/desktop/run.md) covers disk space, the first run, the phone on
your network and the Windows firewall.

## API (phone)

The phone talks to it on port 8765, behind a pairing code:
[the phone API](../docs/desktop/api-phone.md), a contract.

## See also

- [Every page](../docs/README.md), by what you came to do
- [Settings](../docs/desktop/settings.md): every option, variable and settings key
- [How AudioCool was tested](../docs/EVALUATION.md)
- [The chart](../deploy/helm/audiocool/README.md), to run it for several people in Kubernetes
