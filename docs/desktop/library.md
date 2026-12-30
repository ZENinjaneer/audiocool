# The library

The library is the folder where AudioCool Desktop keeps every meeting, one folder for each, in the
same layout as the phone's backups. This page says where it is, what each file holds, how meetings
come in, and how to find, move and delete them.

```mermaid
flowchart TD
    in["The phone app, the Record page and Import"] --> lib["The library: a folder for each meeting"]
    lib --> pages["The Library page, Search and each meeting's page"]
    lib --> jobs["Jobs: transcribing, and what follows"]
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../desktop/docs/screenshots/library-dark.png">
  <img src="../../desktop/docs/screenshots/library-light.png" alt="The Library: eight meetings by day, with their people and lengths">
</picture>

## Where it is

`~/AudioCool Library` by default. Settings changes it; `--library` and `AUDIOCOOL_LIBRARY` override
it for one run ([Settings](settings.md)). On a server people sign in to, each person's meetings
are in a folder of their own ([Each person's space](spaces.md)), and a team's in its library
([Teams](teams.md#team-libraries)).

## A meeting's folder

```text
~/AudioCool Library/
  2026-09-22_15-05_a1b2c3d4e5f6/      start time (local) + session id, as the phone names backups
    session.json                      the meeting, with the best transcripts merged in
    recording-1.m4a                   audio exactly as the phone recorded it
    screen-1.mp4                      of an imported video: its picture, much reduced (see Who is who)
    slides/slide-1-<batch>-<n>.jpg    the slides found in that picture (see Slides)
    photo-<id>.jpg                    photos attached to notes (from phone backups)
    notes.md                          notes and transcript, readable without the app
    audiocool-desktop.json            desktop-only data (see below)
    recording-2.aac                   a recording still streaming in (becomes recording-2.m4a)
    screen-2.frames                   the pictures of a recorded screen, until a job makes screen-2.mp4
```

Who is who and the screen are on
[voices.md](voices.md); slides on [slides.md](slides.md). **`session.json`** stays in the phone's
format, so a library folder can also go back into the phone's backup folder.
**`audiocool-desktop.json`** (the sidecar) holds what the desktop owns; the phone never writes it,
so when the phone sends a meeting again, the desktop's transcripts survive and are merged back in.

<details><summary>What <code>session.json</code> and the sidecar hold</summary>

`session.json` has each recording's `transcriptModel` saying which model made its transcript (the
desktop's id for desktop transcripts, whatever the phone sent otherwise). The app's newer fields are
understood: a note's `photo` (an image in the meeting's folder, `.jpg`, `.jpeg`, `.png` or `.webp`;
the web UI shows it), `photoText` (text read from the photo; searched, as on the phone) and the
session's `thumbnail` (shown in the library). Photos arrive with imported backups, when the library
is the backup folder itself, or through an optional extension of the upload API
([api-phone.md](api-phone.md#put-apiv1sessionsidfilesname)); the app's desktop sync sends recordings
only. The sidecar survives the phone overwriting `session.json` in a shared folder too.

| Key | What it holds | More |
|---|---|---|
| `transcripts` | transcripts made on the desktop, per recording: the model, the audio length and timings, coverage diagnostics and alignment fallback intervals, corrections made in the web UI, and from a model that tells speakers apart who spoke each line and the model's limitations | [models.md](models.md), [engines.md](engines.md) |
| `title` | a title changed in the web UI | |
| `audio` | cached audio lengths | |
| `import` | for a meeting made from an imported file, where its audio came from | [below](#import) |
| `streams` | for a recording that arrived as a stream, what sent it | [below](#a-recording-that-streams-in) |
| `names`, `screen`, `turns`, `portraits` | who is who: names given to voices and what was found out about them, the kept picture, speaker turns for another model's transcript, where a voice's picture is cut from | [voices.md](voices.md#a-meetings-sidecar) |
| `slides` | the slides found in a recording's picture | [slides.md](slides.md) |
| `talkover` | where people talked over each other | [talking-at-once.md](talking-at-once.md) |
| `recap` | the meeting's summary | [recap.md](recap.md) |
| `owner`, `sharing`, `adminOpens`, `team`, `teamSuggestion` | on a server people sign in to: whose it is, whom it is shared with, team libraries | [sharing.md](sharing.md), [teams.md](teams.md) |

An `audiocool-desktop.json` that can't be read is never replaced by an empty one. While reading it
fails (a network folder that has dropped out, say), the meeting is left out of the library and
nothing is written to its folder, until the file can be read again. One whose content is damaged is
kept as `audiocool-desktop.json.bad` (or `.bad-2` and so on, where that is taken) and a new one is
started.

</details>

## The library's pages

- **Library**: the meetings grouped by date. On a server people sign in to it has more lists,
  and **Select** ([sharing.md](sharing.md), [teams.md](teams.md)).
- **A meeting's page**: the transcript read as a conversation, the player at the bottom, and a
  panel of tabs beside it.
- **Jobs**: each meeting's transcription and what followed it, as steps with their progress, model
  and time. Cancel a step, or all of a meeting's waiting and running ones.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../desktop/docs/screenshots/meeting-dark.png">
  <img src="../../desktop/docs/screenshots/meeting-light.png" alt="A meeting's page: the transcript by speaker with their pictures, the Speakers tab, the player">
</picture>

<details><summary>A meeting's page in full, and the Library and Jobs pages</summary>

The Library shows live progress while a meeting is transcribed, and "Recording" while one is
streaming in. The Jobs page groups each meeting's jobs: its transcription and what followed it, such
as reading the screen, telling voices apart and writing the summary, as steps in the order they ran.
A summary being written stops at once when it is cancelled, its model stopped with it. Search
highlights its hits.

- The transcript is the page, read as a conversation: who is speaking once a turn ("Speaker 1", or
  the voice's name; click it to name the voice, and "Hear them" there plays a few seconds of the
  voice, another moment of it each time, without moving the transcript), with their colour down
  the turn, and the time of each paragraph in the margin.
- A click on a line or a time plays from it; the line and the word being said are marked and
  followed during playback (scrolling by hand stops following, and "Back to" returns to the
  playback).
- Double-click a line to correct its words (Enter saves, Esc cancels). A line's pencil, in the
  margin beside the row where it ends, opens its menu: its words, and who said it
  ([voices.md](voices.md#who-said-a-line)). It shows for the line the pointer is on, and stays
  with it while the pointer crosses other lines on the way to it; on a touch screen, for the line
  last tapped; and for the keyboard, at each line's pencil in turn (Enter opens the menu, the
  arrows go through it, Esc puts it away). A right click on a line opens the menu too.
- The player is docked at the bottom of the window: note markers on the seek bar (hover for the
  note, click to play from just before it), speed, Follow, the keyboard (`Space`, `←`/`→`), and for
  a meeting recorded on the Record page what to hear of its two channels
  ([recording.md](recording.md#two-channels-in-step)).
- What to know about a transcript (the model's limitations, stretches with sound but no words,
  somebody not in the recording) is a line each above it, and each can be put away.
- The title is editable in place; "Transcribe" with a model picker (which shows a model's
  limitations when it is picked) and live progress, copying the folder's path and deleting are in
  the "⋯" menu; export as Markdown, plain text or SRT, with the summary, the speakers (how much each
  spoke, for those the Stats tab is shown to) and the limitations.
- On a wide window the page fits the window: the title, the notices, the panel and the player stay
  where they are and the conversation scrolls in its own card (Page Up and Down, Home, End and the
  up and down arrows scroll it). At phone width the page scrolls, and the transcript and the
  panel's tabs are tabs of their own.

| Tab | What it shows |
|---|---|
| Summary, Actions | the recap ([recap.md](recap.md)) |
| Speakers | each voice with its name, where the name came from, its share of the speaking, the names waiting to be confirmed and the screen's evidence ([voices.md](voices.md)) |
| Stats | who spoke how much (time, words, turns, words a minute) and who started while somebody else was speaking ([talking-at-once.md](talking-at-once.md)); this, the shares and the transcript's marks of it are for the admins alone where people sign in ([sharing.md](sharing.md#who-spoke-how-much-is-for-the-admins)) |
| Notes | where the meeting has notes: their moments, photos of slides and the text read from them |
| Details | about the transcript, the screen and the recording |

A finished meeting on the Jobs page is one row that opens with a click; one at work, waiting or
failed is open on its steps.

</details>

## A recording that streams in

A recording from the Record page, or from any recorder using the streams routes
([api-phone.md](api-phone.md#streams-a-recording-sent-as-it-is-made)), is in the library from its
first moment: `recording-N.aac` grows as the audio arrives and becomes `recording-N.m4a` when the
stream ends, without being encoded again. Its live text is kept as its transcript, marked
`"live": true`, until the transcription job's replaces it.

<details><summary>The file as it grows, and what the sidecar keeps of the stream</summary>

It is a meeting the phone could have made while recording. `recording-N.aac` is ADTS AAC, the form
the phone records in, with all the channels it was sent (96 kbps a channel); it is synced to the
disk about once a second, and has no length until the stream ends. A stream to which nothing ever
arrived makes no recording. The pictures of a recorded screen wait beside the audio in
`screen-N.frames` until the job that reads the screen makes them into `screen-N.mp4`.

The sidecar keeps what sent it under `streams`:

```json
"streams": {"<recording id>": {"id": "<stream id>", "format": "pcm_s16le", "sampleRate": 48000, "channels": 2, "source": "Browser microphone: USB Audio", "state": "ended", "startedAt": 1790000000000, "endedAt": 1790000360000, "closed": "ended"}}
```

`state` is `live` while it runs; `closed` says what ended it: `ended` by its sender, or `idle` after
ten minutes without one.

A meeting recorded on the Record page also says what its channels are,
`"channelRoles": ["recorder", "meeting"]`, and, once its jobs have measured it, how far apart they
are in time, `"lag": {"ms": 480, "copied": 0.9, "bytes": 2883584}`:

| Field | Meaning |
|---|---|
| `ms` | the lag; `null` where the microphone holds no copy of the meeting's sound |
| `copied` | how much of the meeting is on the microphone, a share from 0 to 1, which says what the meeting's page starts on; missing where it couldn't be measured or was measured before it was kept |
| `bytes` | the size of the audio it was measured on |

[recording.md](recording.md#two-channels-in-step) and [voices.md](voices.md#the-microphone) say
what the meeting's page does with them.

</details>

## Import

The Import page takes audio and video files and phone backups, several at once, dropped on it or
by a path on this computer (nothing is uploaded: the quick way for big files); the API takes audio
and video too. A switch says whether new audio is transcribed straight away, with the default
model; the new meeting opens when its file is in.

- **Any audio or video file** becomes a meeting in the phone's format with one recording and no
  notes, titled with the file's name and dated by its creation time (or else its modification
  time). Its audio is changed as little as possible. The same file again (same SHA-256) gives the
  meeting it made the first time, not a second one.
- **A phone backup folder** (or one meeting's folder) by path, e.g.
  `/mnt/c/Users/you/Documents/AudioCool Backup`, or a zip of it by drag and drop or by path. The
  newer copy of each meeting wins (by `updatedAt`). Or set the library folder (Settings) to the
  backup folder itself.
- **On a server people sign in to**, files are uploaded, into the person's own Library or a team's:
  a path on the server is refused.

<details><summary>Where uploads go, and who can see them</summary>

**Where they go** offers the person's own Library or one of their teams' libraries
(`#/import?team=<id>` chooses that team): a file uploaded into a team's library is the team's from
the start (`?team=` of the upload), never in the person's own Library. For their own, **Who can see
them** offers what the Record page's **Who can see it** does (`?sharing=`); a file imported before
keeps its meeting as it is. Uploads show their progress.

</details>

<details><summary>How each file is stored, and what the sidecar keeps of it</summary>

| The file | Stored as |
|---|---|
| AAC in MP4/M4A (Windows Sound Recorder, phones, most recorders) | `recording-1.m4a`, the file byte for byte |
| AAC in another container, e.g. the audio track of a video (mp4 with a picture, mkv, mov, ts) | `recording-1.m4a`: the audio stream copied, not encoded again |
| A bare ADTS `.aac` | `recording-1.aac`, as it is |
| Anything else PyAV decodes (wav, mp3, flac, ogg/opus, webm, aiff…) | `recording-1.m4a`: encoded to AAC at 96 kbps per channel, at the source's sample rate (the next AAC rate up if it has none; 48 kHz at most) |

The channels are kept (more than two are mixed down to stereo), because telling speakers apart
works better with both; recognition still gets a mono mix. Of a video the audio is kept (its first
audio track) and, beside it, a much reduced copy of the picture, `screen-1.mp4`, from which a
meeting's speakers are read (Settings › Voices can switch it off). The sidecar records the import:

```json
"import": {"name": "Standup.wav", "sha256": "…", "size": 34560044, "stored": "encoded", "channels": 2, "sampleRate": 48000, "source": {"container": "wav", "codec": "pcm_s16le", "channels": 2, "sampleRate": 48000}, "importedAt": 1790000000000}
```

`stored` is `copied`, `remuxed` or `encoded`, and `channels`/`sampleRate` describe the recording as
stored.

Of a backup, audio and photos the library lacks are always copied, and ones it has at a different
size are replaced only when the imported copy is newer. Desktop transcripts are kept, unless the
audio they were made from is replaced by a recording of a different length.

</details>

## Find, move and delete

- **Search** (top bar, or press `/`): every word must match, case- and accent-insensitive, in notes,
  transcripts, titles, text read from photos and the words read on slides; a hit opens the meeting
  and plays from that moment.
- **Move**: on a server people sign in to, into a team's library
  ([teams.md](teams.md#moving-a-meeting-into-or-out-of-a-team)); a single-user library moves in
  whole ([spaces.md](spaces.md#moving-a-single-user-library-in)). On the single-user app the
  meeting's "⋯" menu copies its folder's path.
- **Delete** is in the meeting's "⋯" menu; where people sign in, only for its owner and the server's
  admins ([sharing.md](sharing.md#who-can-do-what)).

> [!WARNING]
> Deleting a meeting removes its folder, its audio with it, from the disk, and can't be undone.
> Voiceprints made from it stay in the voice library until you delete them in Settings › Voices
> ([voices.md](voices.md#the-voice-library)); a phone that sent the meeting keeps its copy.

## See also

- [Record a meeting in the browser](recording.md).
- [The web UI: pages and routes](api-web.md).
- [Who is who](voices.md): the voice library, which is kept outside this folder.
