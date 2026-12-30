# What AudioCool Desktop does not do

The limits of AudioCool Desktop as it is, for anyone deciding whether it fits; the hybrid's and
Pandemonium's own are on [Speaker by speaker](engines.md).

## Transcription

- English only by default (Qwen3-ASR is told so); the aligner supports 11 languages, Parakeet v3
  25 European ones.
- One transcription at a time, even with several GPUs.
- Speaker turns heard in the sound need Pandemonium or the hybrid.

<details><summary>Speakers without either engine</summary>

A transcript then gets speakers only from a meeting's screen, where a video of one was imported or
a meeting recorded: whoever the meeting app marked, and in a meeting recorded on the Record page
the person recording ([voices.md](voices.md)).

</details>

## Recording and streams

- Live text has no speakers or word timing.
- Notes made while recording can't be edited or deleted afterwards in the web UI.
- A recording can't be continued after the tab that made it is gone.
- Streams take 16-bit PCM only (the phone, which records AAC, doesn't stream yet).
- A recording streamed into a meeting the phone also sends drops out of that meeting's
  `session.json` when the phone next sends it; the audio file stays in the folder.
- Recording has been tried with fake microphones and drawn meetings only.

<details><summary>What has not been tried yet</summary>

- The Record page has been tried with fake microphones only, no real one yet: in Chrome, and its
  capture alone in Firefox ([tools.md](tools.md), `tools/capture_ways.py`). No other browser has
  been tried.
- Recording a meeting has been tried in headless Chrome with a drawn meeting, muted: a muted
  Chrome silences a shared tab, so the meeting's sound was a tone made in the page, and its
  microphone a file. Not yet tried: a real meeting's sound through the whole page, the browser's
  own dialog and its "Stop sharing" bar, the system's sound on Windows, echo cancellation against
  real loudspeakers, other browsers, and a recording longer than five minutes in a background
  tab.
- Telling the person recording apart by the microphone has been tried with tones, not yet on a
  real meeting. Somebody else alone at your microphone while you say nothing would be taken for
  you, and two people at one microphone are only asked about.

</details>

## Who is who

- Of meeting apps' screens, only Google Meet's grid and Microsoft Teams' strip and gallery are
  read, each in its dark theme.
- The screen can't tell the people of a room apart; names said aloud are not used yet.
- The desktop's voice library and the phone's remembered voices are kept apart: neither is sent
  to the other.

> [!IMPORTANT]
> A voiceprint is biometric data about the people in your recordings; whether you may keep it is
> for you to know.

<details><summary>Screens not read, or not tried</summary>

Zoom, a light theme, Teams' other views and its web client, a presentation shared in Google Meet
and more participants than fit the grid are not read or have not been tried, and no real
meeting's screen has been scored on open data.

</details>

## The recap

- It is as good as the summary model and the transcript let it be; every item shows its quote.
- English only: the checks on who takes a task on, and the due dates, read English words.
- The phone gets it only when it asks for the meeting, and the app doesn't use it yet.

<details><summary>What it gets wrong</summary>

It misses tasks taken on in passing, lists as action items things that were only said to be needed
(as nobody's), and now and then takes a remark for a decision. The checks keep a wrong owner and a
wrong time out; they can't tell whether a quote that is there means what the model made of it.

</details>

## The library and the web UI

- Search scans the library in memory: fine for thousands of meetings, not millions.
- Without sign-in ([sign-in.md](sign-in.md)), the web UI has no login ([hosting.md](hosting.md)).
- An imported video keeps only its first audio track, and a much reduced copy of its picture
  (Settings › Voices can turn that off; [library.md](library.md)).

## See also

- [How AudioCool was tested](../EVALUATION.md) and
  [What is not measured](../evaluation/not-measured.md).
