# Phone API

The phone app sends its sessions to AudioCool Desktop and gets transcripts back through this HTTP
API; this page is its reference, for anybody writing a client or changing the server. A
**session** is a meeting as the phone keeps it, `session.json` and its recordings, as in the
routes' paths.

> [!IMPORTANT]
> It is a contract the phone app depends on: a change keeps every shape and status code, and an
> addition is listed under [Differences from the original contract](#differences-from-the-original-contract).

The phone pairs once, from the code on the Pair page, then sends each session: first its
`session.json`, then the files the desktop says it needs, then it asks for the transcription and
asks again until no job is left.

```mermaid
sequenceDiagram
    Note over Phone,Desktop: the phone scans the Pair page's QR code
    Phone->>Desktop: GET /api/v1/ping (Bearer code)
    Desktop-->>Phone: its name and models
    Phone->>Desktop: PUT /api/v1/sessions/{id}
    Desktop-->>Phone: the files it needs
    Phone->>Desktop: PUT .../files/{name}, each one
    Phone->>Desktop: POST .../transcribe
    Desktop-->>Phone: 202: the jobs
    loop until no job is queued or running
        Phone->>Desktop: GET /api/v1/sessions/{id}
        Desktop-->>Phone: transcripts and jobs
    end
```

| Method | Path | Sends | Answers |
|---|---|---|---|
| `GET` | [`/api/v1/ping`](#get-apiv1ping) | nothing | the server, its models, summaries, streams |
| `POST` | [`/api/v1/reply`](#post-apiv1reply) | a prompt | the summary model's reply |
| `GET` | [`/api/v1/sessions`](#get-apiv1sessions) | nothing | every session, newest first |
| `PUT` | [`/api/v1/sessions/{id}`](#put-apiv1sessionsid) | session.json and its files' sizes | the files the desktop needs |
| `PUT` | [`/api/v1/sessions/{id}/files/{name}`](#put-apiv1sessionsidfilesname) | a file's raw bytes | `204` |
| `POST` | [`/api/v1/sessions/{id}/transcribe`](#post-apiv1sessionsidtranscribe) | a model and recordings, or nothing | `202` with the jobs |
| `GET` | [`/api/v1/sessions/{id}`](#get-apiv1sessionsid) | nothing | the session with the desktop's transcripts, and its jobs |
| `POST` | [`/api/v1/imports?name=`](#post-apiv1importsnamefile-name) | an audio or video file's raw bytes | `201` with a new session (addition) |
| `POST` | [`/api/v1/streams`](#start-post-apiv1streams) | a recording's format, to send it as it is made | starts a stream: `201` with its state ([Streams](#streams-a-recording-sent-as-it-is-made), an addition) |
| `PATCH` | [`/api/v1/streams/{id}?offset=N`](#append-patch-apiv1streamsidoffsetn) | the next piece of PCM | appends it: `200` with the state |
| `GET` | [`/api/v1/streams/{id}`](#the-state-get-apiv1streamsid) | nothing | the state |
| `GET` | [`/api/v1/streams`](#running-streams-get-apiv1streams) | nothing | the streams that are running |
| `POST` | [`/api/v1/streams/{id}/frames?at=N`](#pictures-post-apiv1streamsidframesatn) | one picture of the sender's screen | `200` |
| `POST` | [`/api/v1/streams/{id}/finalize`](#finalize-post-apiv1streamsidfinalize) | nothing | settles the open phrase: the state |
| `POST` | [`/api/v1/streams/{id}/notes`](#notes-post-apiv1streamsidnotes) | a note | `201` |
| `POST` | [`/api/v1/streams/{id}/end`](#end-post-apiv1streamsidend) | nothing | ends it |

## The basics

| | |
|---|---|
| Base URL | `http://<PC address>:8765` |
| Format | JSON in and out unless noted |
| Sign in | every `/api/v1` route needs `Authorization: Bearer <pairing code>` |
| Without it, or with a wrong one | `401 {"error": "missing or wrong pairing code"}` |
| Errors | `{"error": "<message>"}` with 400 (bad input) or 404 (unknown session or file) |
| The pairing code | 8 characters from `ABCDEFGHJKMNPQRSTUVWXYZ23456789`, made on first run and kept in the config file; the Pair page shows it and can make a new one |
| The QR code on the Pair page | contains `audiocool://pair?url=<url-encoded http://LAN-IP:8765>&token=<code>`; the LAN addresses are the private IPv4 addresses (192.168/16, 10/8, 172.16/12) of real Wi-Fi/Ethernet adapters, the one with the default route first |
| Every path under `/api/` | needs the code; one that is no route then answers `404 {"error": "no such API endpoint"}` |
| A JSON body | 64 MB at most (400) |

## `GET /api/v1/ping`

<details><summary>The answer, field by field</summary>

```json
{"app": "audiocool-desktop", "version": "1.0", "name": "My-PC",
 "models": [{"id": "qwen3-asr-1.7b", "name": "Qwen3-ASR 1.7B", "default": true},
            {"id": "parakeet-tdt-0.6b-v3", "name": "Parakeet TDT 0.6B v3", "default": false},
            {"id": "parakeet-tdt-0.6b-v3-cpu", "name": "Parakeet TDT 0.6B v3 (CPU)", "default": false}],
 "summaries": {"id": "gemma-4-26b-a4b", "name": "Gemma 4 26B"},
 "streams": {"formats": ["pcm_s16le"], "max": 4}}
```

- `summaries` is `null` until the summary model is downloaded (Settings).
- `models` lists the models on offer, which are those there to run
  ([models.md](models.md#what-is-offered)): on a fresh install, its default model alone. It has
  another entry, `hybrid` or `pandemonium`, for each of those optional models that is set up
  ([engines.md](engines.md#set-them-up)).
- `streams` says that a recording can be sent as it is made (below), in which formats, and how
  many at once.

</details>

## `POST /api/v1/reply`

Body `{"prompt": "<text>", "maxTokens": 140}` → `{"text": "<the model's reply>", "model":
"gemma-4-26b-a4b"}`.

<details><summary>How it answers, and its statuses</summary>

The phone's summary prompts, answered by Gemma 4 26B as a single user turn (temperature 0.3,
top-k 40, top-p 0.95, thinking off, 32,768 tokens of context); one at a time. `maxTokens` left out
is 512. The first request after a while loads the model, so allow a few minutes.

| Status | When |
|---|---|
| 400 | an empty prompt, over 60,000 characters, or `maxTokens` outside 1–2048 |
| 503 | the model isn't downloaded |
| 503 "try again shortly" | on a server people sign in to, when it can't be started just now away from the GPU of somebody's recording |
| 503 "try again shortly" | on any server, while the hybrid transcribes a recording on a GPU, when no other GPU has room for it |
| 503 "try again shortly" | on a server set to wait for a GPU with room, when no GPU has had room for it for 20 seconds |
| 500 | it fails (with the reason) |

</details>

## `GET /api/v1/sessions`

Every session in the library, newest first.

<details><summary>The answer</summary>

```json
{"sessions": [{"id": "a1b2c3d4e5f6", "title": "Bio 101", "createdAt": 1790000000000, "updatedAt": 1790000000000,
               "recordings": [{"id": "r1", "durationMs": 3600000, "transcribed": true, "model": "qwen3-asr-1.7b"}]}]}
```

`transcribed`/`model` describe the transcript the desktop holds as its own: one it made, or a phone
transcript corrected in the web UI (then `model` is the phone's model id). A transcript that came
from the phone unchanged doesn't count.

</details>

## `PUT /api/v1/sessions/{id}`

Body `{"session": <session.json>, "files": {"recording-1.m4a": <bytes>, ...}}`. Stores or updates
the session and answers `{"needed": ["recording-1.m4a"]}`: the files listed in `files` that the
session references and that the desktop doesn't have at that size.

<details><summary>What is kept, and what is refused</summary>

- Files the phone doesn't list (e.g. a recording still in progress) are never needed; names in
  `files` that the session doesn't reference are ignored.
- The phone's metadata (title, notes, recordings, `updatedAt`) replaces what the desktop had,
  except that transcripts made on the desktop are kept (the phone's transcript of such a recording
  is discarded; so are its speaker turns when the desktop's transcript has its own), and a title
  edited on the desktop is kept until the phone sends a different title than the one the edit
  replaced. Unknown fields are kept.
- A renamed file (`recording-1.aac` → `recording-1.m4a`) is simply needed; the old file keeps
  playing until the new one arrives and is then deleted.
- 400 for malformed sessions: `session.id` must match the URL (letters, digits, `-`, `_`, max 64),
  files must be named `recording-N.aac` or `recording-N.m4a`, recording ids unique, numbers
  numeric.
- A transcript line whose word timing (`w`, `we`) doesn't fit it, as a line corrected in desktop
  1.1.0 can be on the phone, is not refused: the line is kept and only its word timing dropped.
- On a server people sign in to, a session that has been moved from the person's Library into a
  team's (the web UI's Team libraries) is answered 404, as one the desktop doesn't have, and isn't
  made again in their Library: the phone keeps its copy.

</details>

## `PUT /api/v1/sessions/{id}/files/{name}`

Raw bytes (any content type) → `204`.

<details><summary>Names, uploads and photos</summary>

- The name must match `recording-\d+\.(aac|m4a)` (else 400) and be a file of that session (else
  404; 404 also for an unknown session).
- The body is streamed to a temporary file in the session folder, synced and renamed into place,
  so a few hundred MB need no memory and an interrupted upload leaves the previous file untouched
  (a `Content-Length` mismatch is a 400).
- If the new audio's length differs from the audio a desktop transcript was made from by more than
  2 s, that transcript is dropped.

*Extension (not in the original contract, ignored by clients that don't use it):* photos attached
to notes travel the same way. List them in `files` (`"photo-<id>.jpg": <bytes>`) and they show up
in `needed` like recordings; upload them with this route. Only names matching
`photo-[\w-]+\.(jpg|jpeg|png|webp)` that a note's `photo` refers to are accepted. A photo no note
uses any more is deleted when the session is next sent, as the app's backup does.

</details>

## `POST /api/v1/sessions/{id}/transcribe`

Body `{"model": "<id>" | null, "recordingIds": [...] | null}` (the body may be empty) →
`202 {"jobs": [{"id": "5f2c9a0e1b7d", "recordingId": "r1", "model": "qwen3-asr-1.7b", "status": "queued"}]}`.

<details><summary>Defaults and statuses</summary>

`null` model = the default model; `null` recordings = every recording whose audio is uploaded.

- 400 for an unknown model or recording, for a listed recording whose audio isn't uploaded yet, or
  when no recording has audio; 404 for an unknown session.
- Asking again for a recording and model that are already queued or running returns that job (its
  status may then be `running`).

</details>

## `GET /api/v1/sessions/{id}`

<details><summary>The answer, jobs and transcripts</summary>

```json
{"session": {"version": 1, "id": "a1b2c3d4e5f6", "...": "session.json, with each recording's transcript replaced by the desktop's when there is one"},
 "transcriptModels": {"r1": "qwen3-asr-1.7b"},
 "jobs": [{"id": "5f2c9a0e1b7d", "recordingId": "r1", "model": "qwen3-asr-1.7b", "status": "running", "progress": 0.42, "error": null}]}
```

- `jobs` holds, for each recording that has jobs, its queued or running jobs if there are any, and
  otherwise its newest job (so a failure that a later job fixed doesn't linger; the web UI's Jobs
  page keeps the full history).
- Status is `queued`, `running`, `done` or `error` (a job cancelled in the web UI ends as `error`
  with `"error": "Cancelled"`).
- Jobs run one at a time, oldest first, on a background worker; the queue is in SQLite, and a job
  interrupted by a restart runs again.
- Each recording's `transcriptModel` in `session` matches `transcriptModels` for desktop
  transcripts and is whatever the phone sent for its own.

Transcript segments are `{"s": <ms>, "e": <ms>, "t": "<text>"}`, from the start of the
recording's file, 2–20 s long, punctuated and cased.

A transcript by the optional `pandemonium` or `hybrid` model differs: its segments are lowercase
without punctuation (the hybrid's only where people talk at once), one speaker each, as short as
one word, in the order they start, and those of people talking at once overlap in time. Its
recording carries `"speakers": [[<start ms>, <end ms>, <voice id>], ...]`, one turn for each
segment in the same order, and the session carries `"voices": [{"id": 1000}, ...]` after any
voices the phone sent: the fields the app writes for its own "who said what".

</details>

## `POST /api/v1/imports?name=<file name>`

*An addition to the original contract.* Raw bytes of any audio or video file (any content type) →
`201 {"id": "0f3a9c2e7b1d", "title": "Standup 30 Nov", "created": true, "jobs": [{"id": "5f2c9a0e1b7d", "recordingId": "4be0a1c93d77", "model": "qwen3-asr-1.7b", "status": "queued"}]}`:
a new session with one recording, stored as described under [Import](library.md#import).

<details><summary>Its query, limits and statuses</summary>

| Query | Meaning |
|---|---|
| `name` | required, URL-encoded: the file's name; the title is the name without its extension |
| `transcribe=0` | queues nothing and `jobs` is empty; by default the recording is queued for the default model, as if `transcribe` had been called |
| `modified=<epoch ms>` | the file's modification time, which dates the session when the media holds no creation time (without it, the time of the upload) |

- The body is streamed to disk like the other uploads, 4 GB at most.
- A file that was imported before (same SHA-256) answers `200` with the session it made then,
  `"created": false` and no jobs.
- 400 for a file that isn't audio or video (a playlist or concat script, which only names other
  files, is refused too), has no audio stream or can't be decoded, for a missing `name`, and for an
  empty or too large body.

</details>

## Streams: a recording sent as it is made

*An addition to the original contract.* A stream is one recording on its way in, from anything
that can send while it records. Its one real operation is "append these bytes at this offset", in
small requests about four times a second, so a dropped connection costs nothing: the sender asks
where the stream is and carries on. The web UI's Record page uses the same routes, under
`/ui/api/streams` ([api-web.md](api-web.md#recording-and-jobs)).

```mermaid
sequenceDiagram
    Sender->>Server: POST /api/v1/streams
    Server-->>Sender: 201: the state, offset 0
    loop about four times a second
        Sender->>Server: PATCH /api/v1/streams/{id}?offset=N
        Server-->>Sender: 200: the state, live lines
    end
    Note over Sender,Server: an answer lost, or the connection dropped
    Sender->>Server: PATCH ...?offset=N
    Server-->>Sender: 409: where it is, to send from
    Sender->>Server: POST /api/v1/streams/{id}/end
    Server-->>Sender: the recording, queued to transcribe
```

### Start: `POST /api/v1/streams`

Body `{"format": "pcm_s16le", "sampleRate": 48000, "channels": 2, "source": "Field recorder", "sessionId": null, "title": null}`
→ `201` with the stream's state ([below](#the-state-get-apiv1streamsid)), its `offset` 0.

<details><summary>Its fields and limits</summary>

| Field | Meaning |
|---|---|
| `format` | `pcm_s16le` (16-bit little-endian PCM, channels interleaved), the only one for now |
| `sampleRate` | 8000 to 192000; the audio is stored at that rate if AAC has it, else at the next AAC rate up (48 kHz at most) |
| `channels` | 1 or 2, and both are kept |
| `source` | up to 200 characters: what is recording |
| `sessionId` | the recording is added to that session (404 if there is none); without, a session is made for it, called `title` or, like the phone's, after the day and time |
| `channelRoles` | a stream of two channels may say what they are, `"channelRoles": ["recorder", "meeting"]` (or the other way round): the microphone of whoever records, and the sound of the meeting they are in. Who is who then knows that person's voice ([voices.md](voices.md#the-microphone)). Anything else there is a 400; left out, the channels are just channels |

From this moment the session is in the library, with the recording as `recording-N.aac` and no
length yet. At most four streams run at once (400 for a fifth). 400 for any other format, rate or
channel count.

</details>

### Append: `PATCH /api/v1/streams/{id}?offset=N`

The raw body is the next piece of PCM and `N` the number of bytes sent before it → `200` with the
state. The piece is encoded and appended to the recording at once.

<details><summary>Resuming, limits and keep-alives</summary>

- If `N` isn't where the stream is, nothing is written and the answer is `409 {"error": "wrong
  offset: …", "offset": <where it is>, "durable": <bytes>}`: send again from `offset`. That is the
  whole of resuming, whether an answer was lost, the connection dropped or the server was
  restarted.
- A piece must be whole samples (a multiple of 2 bytes × channels) and at most 30 s long, a stream
  at most 12 hours (400 otherwise).
- **No body is a keep-alive**: the state comes back and the stream stays open (`offset` may be left
  out).
- 404 once the stream has ended.
- `?lines=K` says the sender already has the first `K` live lines, so only later ones are sent
  (here, and on the state's `GET` and `finalize`).

</details>

### The state: `GET /api/v1/streams/{id}`

The stream's state, which the other stream routes answer with too.

<details><summary>The state, field by field</summary>

```json
{"id": "9c41d07be2a35f68", "sessionId": "0f3a9c2e7b1d", "recordingId": "4be0a1c93d77",
 "offset": 1152000, "durable": 1126400, "channelRoles": ["recorder", "meeting"],
 "picture": {"fps": 2, "maxBytes": 2097152, "maxWidth": 1920, "frames": 23},
 "lines": [{"id": 0, "s": 420, "e": 3980, "t": "Let's start with last week's numbers."}],
 "buffer": "And then the", "bufferStart": 4600, "lagMs": 900,
 "live": {"state": "ready", "model": "Qwen3-ASR 1.7B", "error": null},
 "notSpeech": {"on": false, "share": 0.08, "stretchMs": 60000}}
```

| Field | Meaning |
|---|---|
| `offset` | how many bytes the server has |
| `durable` | how many of them are synced to its disk in frames that play (within about a second of `offset`; a sender that keeps what it sent after `durable` can always resume) |
| `lines` | the live text's settled lines, times in ms from the start of the recording |
| `buffer`, `bufferStart` | the phrase still being said, which may change, and where it began |
| `lagMs` | how far the live text is behind the audio |
| `live.state` | `loading`, `ready`, `failed` (with `error`; the recording goes on) or `off` |
| `live.waiting` | on a server set to wait for a GPU with room ([gpu.md](gpu.md#waiting-for-room)), a `loading` live text whose model waits for one, or that waits for a job that does, has it: a line for people saying so ("Waiting for room on a GPU: 9.1 of the 12.0 GB it needs are free"); the recording goes on meanwhile |
| `notSpeech` | whether most of the stream's sound for the last minute hasn't sounded like speech to the live text ([recording.md](recording.md#most-of-the-sound-isnt-speech)); below |
| `channelRoles` | what the stream said its channels are (null: nothing) |
| `picture` | whether this server keeps pictures of the sender's screen and how ([below](#pictures-post-apiv1streamsidframesatn)), with how many it has; null when Settings says not to keep a video's picture, and then a sender needn't send any |

`notSpeech`: `share` is the part of the last `stretchMs` of what the live text heard that was sound
loud enough to count (no more than 8 dB under the stream's speech so far) it didn't take for
speech, null until that much has been heard, and `on` is the notice the Record page shows, on above
half and off again below 35 %. It is null while no live text hears the stream (`live.state` other
than `ready`, or the live text stopped), and while its detector has heard less than all but the
last 15 s of the stream's audio (so that it says nothing of the sound as it was a while ago).

</details>

### Running streams: `GET /api/v1/streams`

The streams that are running, `{"streams": [...]}`, each with its `id`, `sessionId`,
`recordingId`, `source`, `format`, `sampleRate`, `channels`, `channelRoles`, `startedAt`,
`durationMs`, `idleMs` and `frames`.

### Pictures: `POST /api/v1/streams/{id}/frames?at=N`

The raw body is one picture of what the sender has on its screen, a JPEG, WebP or PNG of at most
2 MB and 4096 pixels a side, taken `N` ms into the recording on the recording's own clock (pauses
not counted) → `200 {"kept": true, "frames": 24, "at": 12000}`.

<details><summary>Which are kept, and what becomes of them</summary>

- One picture is kept for each half second of the recording: another for a half second that has
  one, or for an earlier one, isn't kept (`"kept": false`), so a picture sent twice is harmless.
- A picture from more than 2 s beyond the audio that has arrived is answered `409 {"error": "…",
  "durationMs": <how far the audio has got>}`: send it again once the audio has.
- 400 for anything that isn't such a picture.
- The pictures wait beside the audio as they arrive, survive a restart of the server with the
  stream, and are made into the reduced copy of the recording's picture
  ([voices.md](voices.md#the-screen)) by the job that reads the screen, queued when the stream ends:
  a moment with no picture shows the one before it.

</details>

### Finalize: `POST /api/v1/streams/{id}/finalize`

→ the state. Settles the open phrase now instead of at the next silence; for a sender that pauses.

### Notes: `POST /api/v1/streams/{id}/notes`

Body `{"text": "Budget is due on Friday", "offsetMs": 61200}`, or `{"mark": true, "offsetMs": 61200}`
to mark the moment without writing anything →
`201 {"note": {"id": "…", "text": "…", "createdAt": …, "recId": "…", "offsetMs": 61200}}`. The note
goes into the session as the phone writes its notes, linked to `offsetMs` of the recording (left
out: where the stream has got to); a mark is a note with the phone's text for one, "★ Marked".

### End: `POST /api/v1/streams/{id}/end`

→ `{"id": "…", "sessionId": "…", "recordingId": "…", "durationMs": 360021, "closed": "ended", "discarded": false, "frames": 720, "jobs": [{"id": "…", "recordingId": "…", "model": "qwen3-asr-1.7b", "status": "queued"}]}`.

<details><summary>What becomes of the recording</summary>

- The recording becomes `recording-N.m4a` without being encoded again, gets its length, and is
  queued for the default model, as if `transcribe` had been called; `frames` is how many pictures
  of the screen came with it, and with any, the reading of the screen is queued after the
  transcription (not listed in `jobs`). Asking again gives the same answer.
- A stream that never got any audio leaves no recording (`"discarded": true`), nor its pictures,
  and no session either if the session was made for it and holds no note.
- A stream nobody has sent to for ten minutes ends by itself (`"closed": "idle"` in the sidecar),
  with the same result.
- A server that stops while a stream runs leaves a recording that plays up to its last whole
  frame; at its next start it picks the stream up under the same id, at the offset the disk bears
  out, and waits out what is left of the ten minutes for the sender.

</details>

## Differences from the original contract

None in request/response shapes or status codes. The choices it left open, and every addition:

<details><summary>Every difference and addition</summary>

| About | The difference |
|---|---|
| The pairing code | The pairing code is accepted in any letter case and with spaces or dashes. After 10 failed attempts in a minute from one address, that address's wrong guesses are answered one at a time, a second apart (still 401). |
| `transcribe` | An unknown recording id in `recordingIds` is a 400 (bad input), not a 404. |
| `transcribe` | `transcribe` answers with the existing job (possibly `running`) for a recording and model that are already queued or running, instead of queuing a duplicate. |
| `GET /api/v1/sessions/{id}` | `GET /api/v1/sessions/{id}`: `jobs` is each recording's current state (its active jobs, else its newest job) rather than the full history; `session` carries the title as the desktop has it (a title edited in the web UI wins until the phone renames the session) and `transcriptModel` on each transcribed recording. |
| Times | Times above the year 9999 are rejected as bad input. |
| Note photos | Addition: `files` and the upload route also accept note photos (see the extension above). |
| Summaries | Addition: `summaries` in `ping`, and `POST /api/v1/reply` (summaries for the phone), whose 503 on a server people sign in to may also mean "try again shortly" (the GPU is the live text's of somebody's recording), as it may on any server while the hybrid transcribes on the GPU it would use, and on a server set to wait for a GPU with room (no GPU has room for the model just now). |
| Imports | Addition: `POST /api/v1/imports` (any audio or video file as a new session). |
| Speakers | Addition: `voices` on the session and `speakers` on a recording in `GET /api/v1/sessions/{id}`, for transcripts by the optional `pandemonium` and `hybrid` models, which are then also listed in `ping`. |
| `models` in `ping` | `models` in `ping` lists only the models that are there to run ([models.md](models.md#what-is-offered)), not every model the server knows. A model that isn't listed can still be named in `transcribe`, as before, except on a server that downloads no model (on a models volume), which answers 400 with an `error` saying it isn't on the server. |
| Names | Addition: `nameSource` on a voice whose name a machine gave, and `speakersFrom` on a recording whose speaker turns were made from a meeting's screen ([voices.md](voices.md#the-screen)). Voices named on the desktop carry their `name`, as the app writes it. |
| Jobs | `jobs` lists transcriptions only: the jobs that read a screen, match voices, find slides or write a recap are not the phone's business. |
| Team libraries | On a server people sign in to, `PUT /api/v1/sessions/{id}` for a session moved from the person's Library into a team's is a 404 (unknown session) and makes nothing, so that the phone sending it again doesn't make a second copy of it. |
| Slides | The slides found in a recording's picture ([slides.md](slides.md)) are the desktop's alone: nothing of them is in `session.json` or in any answer of the phone API, which is unchanged by them. |
| Recaps | Addition: a session with a recap made on the desktop ([recap.md](recap.md)) carries it as its `summary`, with `origin: "desktop"` and the lists `topics`, `decisions`, `actions` and `questions` beside the fields the app reads; the phone's own summary is not kept beside it. An action item marked as done on the desktop is last among the `actionItems` strings, and starts with `Done: `. |
| Streams | Addition: the streams routes, and `streams` in `ping`. A recording that is streaming in, or whose transcription hasn't run yet, shows its live text as `transcript` (with a `transcriptModel` such as `live-qwen3-asr-1.7b`) in `GET /api/v1/sessions/{id}`, but it isn't listed in `transcriptModels` and counts as not `transcribed`: it is not a transcript the desktop has made. |
| A meeting's screen | Addition: `channelRoles` when a stream is started, and the pictures of a sender's screen (`POST /api/v1/streams/{id}/frames`, `picture` in a stream's state, `frames` in the answer to `end` and in the list of streams), for a meeting recorded with its screen. |
| Waiting for a GPU | Addition: `waiting` in a stream's `live`, on a server set to wait for a GPU with room, while the live text's model waits for one. |
| Not speech | Addition: `notSpeech` in a stream's state, whether most of its sound for the last minute hasn't sounded like speech to the live text (null without live text). The phone doesn't send streams, and a sender that doesn't know it can leave it unread. |
| HTTPS | With HTTPS switched on ([hosting.md](hosting.md#serve-it-over-https)), the phone API is served over HTTPS only. |
| Sign-in through a provider | With sign-in through a provider switched on ([sign-in.md](sign-in.md)), the phone API takes as its bearer token either a token from the provider or the person's own pairing code, which has 16 characters, not 8. Either one opens only that person's space ([spaces.md](spaces.md)). There, a session id that is another person's is a session that doesn't exist: a `PUT` with it makes a new session of the caller's own. `streams.max` in `ping` is the person's own limit (2). A pairing code that has lapsed is answered as a wrong one (401), and `transcribe` naming a model the server doesn't have is a 400. The shapes and status codes are as they are otherwise, with 403 for a person outside the deployment's groups and 503 while the provider's keys can't be had. |
| Localhost only | "Localhost only" for the web UI means requests from this computer: loopback, or one of the PC's own addresses (e.g. opening `http://192.168.x.x:8765/` on the PC itself). |
| Pairing off | On a server with pairing off ([hosting.md](hosting.md#without-phones): `--no-pairing`, `AUDIOCOOL_PAIRING=off`), every `/api/` route answers `403 {"error": "pairing with a phone is off on this server"}`, whatever the request carries (the code of a phone paired before, a provider's token, or none), and does nothing. 403 rather than 401, which the app takes for a wrong code and asks to pair again: the app shows a 403 as "The desktop reported an error (HTTP 403)" with the server's words. |

</details>

## See also

- [The web UI: pages and routes](api-web.md): the web UI's own routes, which may change.
- [Connect an agent (MCP)](agents.md): agents over MCP, on the same port.
- [Host AudioCool Desktop on a server](hosting.md): another network, HTTPS, pairing off.
- [Signing in with a provider](sign-in.md), [Each person's space](spaces.md): each one's own code.
