# Who is who

AudioCool Desktop puts names to the voices of a transcript, "Speaker 1" and "Speaker 2", from the
names you give, the microphone, the screen and the voices it remembers, and this page says how you
correct it. A wrong name is worse than no name, so every rule leans towards leaving a voice
"Speaker 2" and suggesting a name instead.

```mermaid
flowchart TD
    A["Named by a person?"] -->|yes| N["That name stands"]
    A -->|no| B["Clearly the microphone's voice?"]
    B -->|yes| M["Your name, from Settings"]
    B -->|no| C["Screen or voice library clear, the other not against?"]
    C -->|yes| S["That name, applied"]
    C -->|no| G["Only suggested: the voice stays Speaker 2"]
```

## Where a name comes from

A name a person gave, on the meeting's page or in the phone app, always stands. Of the machines the
microphone is the strongest: when it is clear its name is applied whatever the others say, and when
it is not it holds them back from naming the voice somebody else. The screen and the voice library
are peers: when they name different people, neither is applied, and the page shows both for you to
settle. Whatever is not applied is a suggestion: accept it and it is a name you gave; reject it and
it is not offered for that voice again.

<details><summary>Each source, and when it is applied</summary>

| Source | What it is | Is it applied? |
|---|---|---|
| You | A name typed on the meeting's page, or a suggestion accepted there | Always |
| The phone | A name the phone has for the voice (given in the app) | When you gave none here |
| The microphone | In a meeting recorded on the Record page, the voice on your microphone and not in the meeting's sound: "Your name" in Settings, or "You" | When it is clear and no other voice is on the microphone too; the strongest of the machines |
| The screen | The name on the tile a meeting app marked as speaking while the voice spoke | When it is clear, the tile has that one voice (a tile with several is a [room](#rooms)), and the voice library doesn't say somebody else |
| The voice library | A person whose remembered voice the voice sounds like | When it is clear, the person is known in the band the voice was heard in, and the screen doesn't say somebody else |
| What was said | A name said aloud around the voice's turns | Never, only suggested; nothing produces this evidence yet |

When the screen or the voice library is clear and the other agrees or has nothing to say, the name
is applied, with both marks when both say it. The thresholds behind "clear" are applied when the
page is shown, not when the evidence is kept, and are in `desktop/audiocool_desktop/naming.py`.

</details>

## Naming a voice

A meeting's Speakers tab lists the voices, each with its name, a mark and the reason in words
when a machine gave it, how long it spoke, and its suggestions with Accept and "Not …".

1. Click a speaker's label in the transcript, or Name or Rename on the Speakers tab.
2. Type a name, or pick one already known: the people of the voice library and every name used in
   the library.
3. Tick "Remember this voice" to have it recognized in other recordings
   ([The voice library](#the-voice-library)).

Giving two voices the same name makes them one person; Clear takes your name back. The exports say
which names no person has confirmed: `_Speaker names not confirmed by a person: Ada Lovelace (from
the screen)._`

<details><summary>Where names are kept, and the phone's names</summary>

The marks are a microphone, a screen, a wave for the voice library, or several. Two voices of one
name have one colour, and the exports say the speaker only where the person changes. Names you give
are kept in `audiocool-desktop.json` and merged into the session's `voices`, so the phone and every
export carry them. They stay when the phone sends the meeting again, and when it is transcribed
again (on the voice that speaks the same part of the recording). If the phone renames the voice
after you named it, the phone's name wins, as for a title.

</details>

## Who said a line

A line's menu in the transcript, "Somebody else said this", gives it to one of the meeting's
speakers, a person of the voice library, a name typed in, or a new speaker; for that line, or from
it to the end of its turn. The turn says "corrected", and the menu offers "Give it back". What you
said outranks the machines, and the page says what will go before it tells voices apart or
transcribes again. It can't be done where the phone told the speakers apart.

<details><summary>What a correction changes, and what keeps it</summary>

- Transcribed on the desktop, any line can be given to anybody. A typed name or a person goes to the
  voice of this recording that a person gave that name, or else to a new voice. A name only a
  machine gave a voice is not taken. "Give it back" on a line given with the rest of its turn gives
  back the rest as well; giving a line to the machine's own voice for it gives it back too.
- Only those lines change. Nothing goes looking for others like them, and a line that overlaps one
  of them in time (two people talking at once) is another line.
- It is kept beside the machine's turns (`corrections`), which stay as they were. Reading the screen
  again, matching voices again and naming a voice leave your lines as they are. Anything that goes
  by the turns (the figures, the screen's and the microphone's evidence) is measured again at once,
  and matching against the voice library is queued again. The summary isn't written again by
  itself, and says it was made from another transcript until it is.
- **Telling voices apart again** numbers the voices anew. A line given to a voice heard again (four
  fifths of its speech the same) stays with it; given to a typed name, a person, or a voice you
  named that isn't heard again, it goes to the voice a person has since given that name, or a new
  voice given it; given to a new speaker, it stays with it; given to an unnamed voice not heard
  again, it goes back to whoever the model hears. A line cut in two by the new speakers keeps it in
  both pieces.
- **Transcribing again** keeps a line that comes out with the same times and words; the rest goes,
  as corrected words do. A line whose voice goes (a recording dropped by the phone, or its audio
  replaced) has the machine's voice again.
- A phone transcript with no speakers is held as the desktop's copy while lines of it are given to
  somebody else; when the last is given back the copy goes (its words not corrected), and the
  transcript and any speakers the phone tells apart later are the phone's again. The phone gets one
  turn for each line that is somebody's, each naming one of the meeting's voices. A number made for
  a new speaker is never used again in that meeting.

</details>

## Voices for a model that doesn't tell them apart

Qwen3-ASR writes capitals, punctuation and the glossary's terms, but doesn't say who spoke; the
speaker engines ([engines.md](engines.md)) tell voices apart but write lowercase text without
punctuation. So when one is set up, a recording gets both: the default model's transcript, then the
engine's speaker turns alone, a job of its own ("Telling voices apart"). Each word goes to the voice
speaking for most of it. The Speakers tab has a button for it, and Settings › Voices a switch for
running it by itself (`autoTellVoices`).

<details><summary>Which recordings, and where the voices are kept</summary>

- Pandemonium writes all of its text so, the hybrid where people talk at once; of the hybrid only
  the diarizer is run. The job is queued when a transcription ends, for any recording a model which
  doesn't tell speakers apart has just transcribed and that has no speaker turns, or only a
  screen's: an imported file, what the phone sent, a Record page meeting. No picture is needed.
- The words stay as they are, and lines are cut where the voice changes. A word goes to the voice
  speaking for most of it (two at once: the one that went on), else to the voice whose turn is
  nearest, within a second. Words nobody was heard saying have no speaker ("Not attributed" in the
  figures) unless they sit between two lines of one voice, each within two seconds.
- The voices are kept beside the transcript (`turns` in the sidecar): transcribing again with
  another model puts the new words onto the same voices, and their names stay. The button is Tell
  the voices apart, or Tell them apart again.
- The phone is told of transcriptions only, and takes its transcript before the lines are cut by
  voice.
- How long the two jobs take, and how much of a transcript is left without a voice, has not been
  measured on open data ([What is not measured](../evaluation/not-measured.md#speech-and-voices)).

</details>

## The microphone

A meeting recorded on the Record page ([recording.md](recording.md)) has two channels: the
microphone of the person recording, and the meeting's sound. A meeting app never sends anybody their
own voice, so a voice nearly all of whose speech alone was on the microphone is you, named by "Your
name" in Settings › You, or "You", with the reason: "97% of what this voice said alone (8 min 12 s
of 8 min 27 s) was on the microphone of the person recording, and not in the meeting's sound."

<details><summary>When it is only suggested, and its limits</summary>

- Short of that, or with a second voice having much of its own on the microphone, it is only
  suggested.
- The screen leaves your words to the microphone, since meeting apps move their mark late; your own
  tile doesn't name you, Settings does.
- Somebody else alone at your microphone while you say nothing would be taken for you.
- The two channels are put in step, and you choose what you hear and what the models hear
  ([Two channels in step](recording.md#two-channels-in-step)).
- The rule's thresholds are in `desktop/audiocool_desktop/channels.py` and `naming.py`; they rest on
  reasoning and on generated sound (`tests/test_channels.py`), and have not been measured on open
  data.

</details>

## The screen

<picture><source media="(prefers-color-scheme: dark)" srcset="../../desktop/docs/screenshots/meeting-dark.png"><img src="../../desktop/docs/screenshots/meeting-light.png" alt="A video call's meeting page: each speaker's name and picture taken from their tile on the screen"></picture>

A screen recording of a video call shows who is speaking: the app marks that person's tile and
writes a name on it. Importing a video keeps a reduced copy of its picture and reads it, with
nothing to ask for. The apps read are Google Meet's grid and the Microsoft Teams desktop client,
each in its dark theme. The copy (`screen-N.mp4`) shows the participants' faces, so Settings ›
Voices switches the keeping off (`keepScreen`), and the meeting's page deletes it once read.

<details><summary>What is read, what isn't, and how</summary>

- Not read or not seen: Teams' light theme, its Speaker, Together and Large gallery views, its web
  client, and other window sizes than those the detector was worked out on; Zoom.
- The reading is put together with the transcript, and again whenever the transcript changes. Where
  a model heard the voices, a voice whose speech alone fell mostly at one name's tile is suggested
  that name, and given it when nearly all did, over enough speech, with no other voice at that tile.
- Where no model did (Qwen3-ASR or Parakeet, where the speaker engine isn't set up, hasn't run yet
  or failed), the voices are the tiles: each word goes to the tile marked when it was said. Such
  turns are marked as the screen's (`"speakersFrom": "screen"`), the page says that people sharing a
  tile appear as one speaker, and they give way to the speaker engine's voices once it has run.
- The copy is `screen-N.mp4` beside `recording-N.m4a`: two frames a second at the size recorded (no
  wider than 1920), H.264, no sound. What was read stays when it is deleted.
- The screen can't tell which of several people at one tile is speaking ([Rooms](#rooms)), sees
  nothing of somebody who never speaks (a notetaker, listed as such), and follows the meeting app,
  which marks the loudest source and moves the mark late. The Teams detector was worked out on a
  private recording. How well names are read from a real capture, and how often the marked tile is
  the speaker, has not been measured on open data
  ([Summaries, and names read from a screen](../evaluation/summaries-and-slides.md#summaries-and-names-read-from-a-screen)).
- `desktop/audiocool_desktop/screenread.py` takes a detector, which knows one app's layout
  (`GoogleMeet`, `Teams`), and a reader of text: PaddleOCR's PP-OCRv5 mobile detector (14 MB) and
  PP-OCRv6 small recognizer (21 MB), through Transformers on the processor, each pinned to a
  revision and checked by SHA-256 every time it loads (licences: [NOTICE](../../NOTICE)). Another
  app (Zoom) or view is another class with `name`, `title` and `tiles(frame)`, added to
  `screenread.DETECTORS`.
- A label shown "Last, First" is kept as "First Last" ("Hopper, Grace (External)" is "Grace Hopper
  (External)"); one cut short ("Hopper, Gr...") is taken for the one whole name in the meeting it
  fits, never a guess between two.

</details>

## Rooms

One tile can be several people: a conference room that joined the call as one participant. A tile
at which two or more voices each have real speech is a room, and the screen names none of them: the
page asks which of them, if any, is the person named on the tile.

<details><summary>How a room is shown and named</summary>

- The page lists it with its voices under it, and the transcript and the exports label them with it
  until they have names: "Speaker 2 (Ada Lovelace's tile)".
- Your answer is a name you gave, and "None of them" (or "Neither") is kept too. Another voice there
  can still be given the name, for one person heard as two, which the page points out where the
  voices never speak at once.
- Each voice of a room is named and remembered like any other. Without the speaker engine a room is
  one speaker under the tile's name. This has been tried with drawn meetings only, and not measured
  on open data.

</details>

## Not in the recording

A tile marked as speaking for a good while with no speech in the recording is somebody it didn't
hear, typically whoever recorded, whose microphone wasn't captured. It is listed among the speakers
as not in the recording, with how long, and a notice above the transcript says so, with a few frames
of the tile. A Record page meeting has your microphone in it, so your own tile is not one of these.

## The voice library

<picture><source media="(prefers-color-scheme: dark)" srcset="../../desktop/docs/screenshots/voices-dark.png"><img src="../../desktop/docs/screenshots/voices-light.png" alt="Settings, Voices: a voice library of four people, Grace Hopper's line open on what is kept of her"></picture>

"Remember this voice", ticked when you name a voice, keeps its voiceprint under that name: a list of
192 numbers a model makes of the voice, by which it is known again in other recordings. It is only
ever added by that tick, never by a machine's guess.

- **Recognized at 30 s.** With 30 s or more of the voice speaking alone it is a print, and the
  person is recognized from then on. With less, down to 5 s, it is a sample; samples add up, and
  until they come to 30 s the person is offered by name but not recognized.
- **Ways of sounding.** A person's prints are grouped by band (a meeting's sound, or a phone line)
  and then by sound; a voice that sounds too different starts a way of its own. A person known only
  in the other band is only suggested: "Is Speaker 2 Grace Hopper, on a phone line?".
- **People** are renamed and deleted in Settings › Voices, where a switch turns the whole voice
  library off (`voiceLibrary`).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/voices-named-dark.svg">
  <img src="../figures/voices-named-light.svg" alt="With the desktop's naming rule as shipped, 71.4 % of known voices were named right and 93.6 % named or suggested when each person was remembered by the table's microphone, and 19.6 % and 85.2 % when remembered from a dial-in. Neither test gave a wrong name; over every scenario the rule before gave 13 wrong names and the rule as shipped 4.">
</picture>

On open meeting data the rule named no known voice wrongly in either test, and named fewer right
when the person was remembered from a dial-in ([Known voices](../evaluation/voices.md#known-voices),
[Voices that sound different](../evaluation/voices.md#voices-that-sound-different)).

<details><summary>The rest of the rule, and the model</summary>

- Settings says how far a person's samples have to go to 30 s. "Remember this voice" is offered from
  5 s up and says which it will be.
- A voice that starts a way of its own is said so on the meeting's page: "Grace Hopper sounded
  different here (a phone line): kept as another way Grace Hopper sounds."
- A name is applied only on 30 s or more of the voice's own speech, when it is alike taken together
  and piece by piece and clearly ahead of the next person, in the band it was heard in; a little
  less alike, it is suggested. Yes to a person known in the other band names the voice and remembers
  it in that band.
- Renaming a person, their voices follow. Deleting one, names you gave stay as plain names, and
  names only matching gave go. With the voice library off, nothing is remembered or matched, and
  what is in it stays until deleted. Deleting a print, a sample or a way takes back the names it
  gave, and the meetings it named are matched again by what is left.
- The rules for prints, samples, ways and bands are in `desktop/audiocool_desktop/people.py` and
  `naming.py`.
- The model is 3D-Speaker's ERes2Net (English, 26 MB), the phone's: the same file at the same
  revision and SHA-256 as the app pins (`speakers/VoiceModel.kt`; a test keeps the two the same),
  run by sherpa-onnx as on the phone. Prints of another model are not compared.

</details>

## Listening to what is kept

Each print and sample keeps the speech it was made of, so that you can play it in Settings › Voices,
forget a way of sounding, or keep the voice of another meeting instead.

<details><summary>Play, Forget, and keeping another instead</summary>

- **Play.** Each print and sample has its Play, its length, and how its sound was: a phone line or
  the full sound, its signal-to-noise ratio, how alike its pieces are, and the seconds it was made
  of. Each way of sounding has a Play that plays all of it.
- **Forget a way.** A person with more than one way, or one that isn't a meeting's, has them listed
  (the band, the meetings each came from) with Forget, which deletes every print and sample of it
  and takes back the names it gave.
- **Keeping another instead.** A person's line can show the meetings where their voice is named that
  none of their prints come from, each with a Play of what keeping it would keep. *keep this too*
  remembers it; a print or sample chosen under *instead of…* is replaced by it: the new one is
  remembered, then the chosen one deleted.
- **Older prints** get their speech cut from their meeting once, by itself. Settings says where the
  meeting's transcript was corrected since, or the meeting is gone.
- **Deleting.** A clip outlives its meeting, as a print does, and the dialog that deletes a meeting
  says so. A clip goes with its print or sample, its way, or its person.

</details>

## A person's picture

In a meeting with its screen video, a voice whose name agrees with its own tile, shared with nobody,
has a picture cut from the video. The voice library keeps the latest such picture of a person only
on firm ground, as a wrong face kept is worse than none, and shows it beside their name where they
have no tile. Forget it in Settings, and none is kept of them again until you allow it.

<details><summary>Which picture, and when it is taken back</summary>

- The picture is a square put where the person is in the tile, or its middle (`naming.own_tiles`,
  `portraits.py`). How well this finds the person has not been measured on open data.
- Firm ground: you named the voice that person (not an agent), a voiceprint did, or the tile's own
  label, read whole, is the name of exactly one person there. A picture whose reason goes (the voice
  named otherwise, the tile a room, the video deleted) is taken back.
- Every meeting where the person is named and has no tile of their own shows it. With the voice
  library off, no picture is kept or shown. For meetings that were there before,
  `POST /ui/api/people/pictures` goes through them once.
- A picture is kept until the person is deleted: renaming keeps it, and deleting a meeting leaves
  it, as it leaves the voiceprints.

</details>

## Settings, routes and files

The switches named above are in Settings › Voices, and "Your name" (`yourName`) in Settings › You;
each switch is on unless set to `false` ([The settings file](settings.md#the-settings-file)). The
routes are on api-web.md ([Who is who in a meeting](api-web.md#who-is-who-in-a-meeting),
[The voice library](api-web.md#the-voice-library)). The voice library's files are readable by
their owner only, and a meeting keeps of matching only names, scores and the band, never a print.

<details><summary>The switches, the jobs and the files</summary>

A switch is set in `config.json` or with `PUT /ui/api/settings`: `"autoTellVoices": false` stops the
job being queued by itself, and asking still works. Reading a screen, telling voices apart and
matching voices are jobs in the transcriptions' queue (the Jobs page and the meeting's page); the
phone is told of transcriptions only. The files are kept from others because a voiceprint identifies
a person, and the library of meetings is often a synced or shared folder.

| What | Where | To the phone, exports, agents |
|---|---|---|
| Names you gave, corrected lines, each machine's evidence, speaker turns, the screen's reading | [A meeting's sidecar](#a-meetings-sidecar), `audiocool-desktop.json` | Names and turns, through `session.json` |
| A video's reduced picture | `screen-N.mp4` in the meeting's folder | No |
| Voiceprints and samples | `people.json` in the settings folder | No |
| The speech of each print and sample | `people-clips/` beside `people.json` | No |
| People's pictures, square JPEGs of 192 pixels a side at most | `people-pictures/` beside `people.json` | No |

A clip is exactly what the model heard (the voice's longest stretches alone, up to two minutes, run
together, 16 kHz mono), as AAC in MP4 at 48 kbit/s (6 kB a second), and goes into no meeting's
files, export, the phone or an agent's tools. A `people.json` that can't be read is set aside: the
pictures no record names are deleted (they can be cut again; its prints can't), its clips kept (put
back, it names them still). Its format is in `desktop/audiocool_desktop/people.py`.

</details>

### A meeting's sidecar

What the desktop keeps of who is who in a meeting's `audiocool-desktop.json`, beside
`session.json`, written by `desktop/audiocool_desktop/naming.py` and `turns.py`.

<details><summary>Its fields, what <code>session.json</code> carries, and older versions</summary>

- `names.given`: what you said (`from`, the source of a suggestion you accepted; `person`, who it
  is in the voice library; `phoneName`, what the phone called the voice then, so that a different
  name from the phone after that replaces yours); `names.rejected`: the names you said a voice is
  not.
- `names.evidence`: what each machine source measured (`microphone`, `screen`, `voiceprint`), with
  the turns it is about; dropped when they change, and found again. `"again": true` on a
  recording's `voiceprint`: a print or way was deleted since, and what is left only suggests until
  matched again.
- `screen`: the kept picture and what was read of it; `portraits`: where each picture's square is,
  by recording.
- `turns`: what the speaker engine heard when run for its turns alone. It stays when the transcript
  is replaced, and goes with it when the audio is replaced. The hybrid writes it with its own
  transcripts too, with `"overlaps"`: where two or more talk at once, and who
  ([Lines, speakers and files](engines.md#lines-speakers-and-files)).
- `corrections` on a transcript: each line given to somebody else, with its times, words and the
  voice given; `madeVoices`: every voice a correction has made in the meeting, so that none is made
  again. `session.json` has the machine's speakers and the corrections together.

In `session.json`, a machine's name says where it came from (`"nameSource": "screen"`, or
`microphone`, `voiceprint`, or several that agree joined by `+`, as `voiceprint+screen` or
`microphone+voiceprint`); a name without it is a person's. One of several voices at a tile carries
the tile's name (`{"id": 1001, "room": "Ada Lovelace"}`). A recording whose speakers didn't come
from its transcript's model says what told them apart (`"speakersFrom"`: `"screen"`,
`"pandemonium"`, `"hybrid"`), and its `speakers` then has a turn for each line that is somebody's.
The phone app ignores the three fields.

Older versions read the fields they know and keep the rest as they are when they write the file. One
from before samples, ways of sounding or bands matches by what it knows, so on meetings this one
matched (a shared library folder, a server rolled back) it may name a voice this one only suggests,
until this one matches again. One from before corrections shows and sends the machine's speakers; a
typed name is kept with its line too, so all of it comes back when this version reads the file.

</details>

## See also

- [Talking at once](talking-at-once.md), [The recap](recap.md), [Slides](slides.md).
- [Sharing a meeting](sharing.md): somebody a meeting is shared with sees its names, and nothing of
  its owner's voice library.
- The record: [Who said what, and known voices](../evaluation/voices.md).
