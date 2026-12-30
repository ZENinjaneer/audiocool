# AudioCool features in detail

Everything the phone app does, feature by feature, with what you tap to get it. The short
version is the [README](../README.md); each section's **More** holds how it behaves in full.

## Recording and notes

<img src="screenshots/recording.png" align="right" width="30%" alt="Recording a lecture: a slide photo, the live transcript and a note being typed">

- Each note is linked to the moment you started typing it. Tap a note to play from 3 seconds
  before it (⋮ › **Tap a note: start 3s before** changes how far).
- ★ marks the moment without typing anything. Notes typed while replaying link to the playback
  position.
- Recording goes on with the screen off or in another app.

<details><summary>More about recording</summary>

- Playback from a note never reaches back past the previous note.
- Recording runs in a foreground service, which is why it continues with the screen off.
- Audio is recorded as AAC in ADTS framing (`.aac`), which stays playable even if the app is
  killed mid-recording, then converted to `.m4a` without re-encoding, so long recordings open and
  seek instantly.

</details>
<br clear="right">

## Live transcription

<img src="screenshots/dark.png" align="right" width="30%" alt="The timeline in dark mode, playing, with the word being said lit">

- While you record, each phrase is transcribed on the phone a moment after it's spoken, and
  nothing is uploaded. It needs NVIDIA Parakeet 0.6B (English, about 660 MB, downloaded once),
  which the app offers on the main screen and while recording.
- What was said reads as paragraphs on the timeline. Older recordings can be transcribed, or
  transcribed again, in the background.

<details><summary>More about transcription</summary>

- It uses [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx). A recording already going is
  transcribed from its start once the model arrives.
- **Noisy and distant speech:** the app finds speech in a noise-filtered copy of the audio
  (GTCRN), which catches far more of it in quiet, echoey or noisy rooms, but Parakeet always hears
  the original recording: every test of feeding it filtered audio made it worse. The recording
  itself is never altered. See [the accuracy numbers](DEVELOPMENT.md#transcription-accuracy).

</details>
<br clear="right">

## Photos and the text in them

<img src="screenshots/timeline.png" align="right" width="30%" alt="Playing it back: the slide, its text, a summary of that part, and the waveform scrubber">

- Tap the camera in the note box to photograph a slide. The photo becomes a note at that moment;
  tap it to see it full screen and play from when it was taken.
- ⋮ › **Add photos from gallery**: photos taken during a recording, with the camera app say, land
  at the moment they were taken.
- The text in every photo is read on the phone (ML Kit), shown under it and searchable. A session
  still named after its start time takes its title from its first photo that has one.

<details><summary>More about photos</summary>

- The first time, Android asks to let AudioCool use the camera. Photos are saved upright at up to
  2560 px.
- **Text in photo** shows a few lines; tap for all of it, long-press to copy it. Shared notes
  quote it under each photo.
- **Titles:** the biggest text of the photo, joined across lines, skipping signs, web addresses,
  slide numbers and anything the reader isn't sure of. A name you give a session is never
  changed.
- **Thumbnails and gallery view:** a session's first photo becomes its thumbnail (long-press
  another photo to use it instead). The grid button on the main screen switches between the list
  and a gallery of thumbnails with each session's name underneath; search results show them too.

</details>
<br clear="right">

## Hands-free slides (beta)

- While recording, ⋮ › **Hands-free slides** (or **Auto slides** on the lock-screen camera) has
  the camera catch the slides by itself. Prop the phone up facing the screen, zoomed in so the
  slides fill the picture.
- Each new slide is photographed once it has held still for a moment, and lands in the timeline
  where it went up. You are left with one photo a slide.

<details><summary>More about hands-free slides</summary>

- Going back to a slide doesn't save it again. When a slide's bullet points appear one at a time,
  its photo is retaken each time, so the one photo has everything on it; zooming retakes it too.
- Someone walking past or standing in front of the screen isn't a new slide, and neither is the
  camera adjusting its exposure or the lights flickering.
- After 30 seconds untouched the screen goes dark to save the battery, and keeps watching; the
  first tap only brings it back. It pauses with the recording.
- It's new: how well it does depends on the room. If it misses slides or saves too many, please
  open an issue.

</details>

## Spoken notes

- Hold the mic button next to the note box and say the note; it's transcribed on the phone and
  linked to the moment you started speaking. A quick tap listens hands-free until the next tap.
- With a headset plugged in or paired, notes are heard through its mic while the phone's own mic
  keeps recording the room.

<details><summary>More about spoken notes</summary>

- If both a headset and the phone mic are available, the recording screen lets you choose which
  one records the room, a clip-on mic near the speaker for instance.
- Some phones can't record from two mics at once. The app notices, keeps the recording safe, and
  takes spoken notes through the phone's mic instead.

</details>

## Lock screen

- While recording, the notification works without unlocking: ★ Mark, Pause/Resume and Stop.
  Tapping it opens a capture screen over the lock screen with the camera, spoken notes, mark,
  pause and stop; it never shows your notes.
- To *start* without unlocking, turn on the Record button (⋮ › **Lock screen controls**).

<details><summary>More about the lock screen</summary>

- The Record button is a quiet notification that's there while you're not recording. Tap it to
  record with the camera ready, or press its Record button to just record.
- There's also a Record tile for quick settings, which starts and stops recording; from the lock
  screen it asks you to unlock first.

</details>

## One timeline

<img src="screenshots/notes-only.png" align="right" width="30%" alt="Notes only: a slide, its summary and a spoken note">

- A session shows what was said, your notes, photos and ★ marks in the order they happened.
- Switch between **Everything**, **Notes + context** (only what was said around each note) and
  **Notes only**.
- Tap anything to play from there. While it plays, the word being said is highlighted and what's
  still to come is lighter, like karaoke.

<details><summary>More about the timeline</summary>

- What was said is in paragraphs; each note comes right after the paragraph it was written
  during; photos are chapters.
- **Notes + context** folds the rest into "2:15 of talk", which you can tap open.
- While it plays, the paragraph playing lights up, the latest photo opens up and each note grows
  as playback passes it; the timeline follows along.
- Tap a word to play from it. Recordings transcribed before 2.2 can get word timings with ⋮ ›
  **Transcribe again, word by word**; the desktop's transcripts have them too.
- Notes play from a few seconds before them.

</details>
<br clear="right">

## Waveform scrubber

<img src="screenshots/preview.png" align="right" width="30%" alt="A preview of a marked moment, quoting what was said">

- Drag along the recording's waveform to move through it; the timeline follows your finger.
- Notes, marks and photos sit above it as dots and thumbnails. Tap one for a quick preview, with
  **Play from** to go there.
- ±10 s, and speed from 0.75× to 2×.

<details><summary>More about the scrubber</summary>

- Press and slide along the markers to preview one after another. The preview is the note, the
  photo, or for a ★ what was being said, and it is outlined in the timeline too.
- Recordings keep their loudness as they're made; older ones are measured once.

</details>
<br clear="right">

## Who said what

<img src="screenshots/speakers.png" align="right" width="30%" alt="A meeting's transcript, each paragraph labeled with who's speaking">

- ⋮ › **Who said what** tells the voices apart and labels the timeline with who's speaking. The
  first time, it downloads a voice model (28 MB); it runs in the background, on the phone.
- Tap a label ("Speaker 2 · Who's this?") to name the voice. **Recognize this voice next time**
  keeps its voiceprint, on this phone only, and later recordings name it by themselves.
- It does best when people take turns and the phone is near the middle of the table.

<details><summary>More about who said what</summary>

- A paragraph starts where the speaker changes, even partway through a sentence.
- Naming a voice shows how much they said and a line of it (tap to hear it), with names from
  earlier meetings to pick from. Giving two voices the same name makes them one, for when one
  person was taken for two.
- Voiceprints are not in backups or on the desktop.
- Once a session has speakers, its new recordings are sorted by voice too. ⋮ › **Who said what
  again** redoes it, keeping the names.
- Many people talking over each other in a big room is hard for it.

</details>
<br clear="right">

## Look up a word, explain a slide

<img src="screenshots/lookup.png" align="right" width="30%" alt="Looking up REM: what it means in the talk, where it came up, and Wikipedia's article">

- Long-press a word in what was said and pick **Look up “…”**: what it means in this talk, the
  moments it was said (tap to play) and Wikipedia's article.
- Long-press a slide photo and pick **Explain this slide** (with summaries on): the slide in plain
  words, from its text and what was said while it was up.

<details><summary>More about looking up</summary>

- What it means in the talk is the summary model's reading of where it comes up, when summaries
  are on. The look-up also says how often it was said, and other meanings it can have.
- Only the word goes to Wikipedia. When it means several things there, the one that fits the talk
  is picked on the phone, from the meanings' one-line descriptions.
- **Add as a note** keeps the meaning as a note where you looked it up; **Open** shows the
  article.
- An explained slide comes with the moments it drew on, and the slide's key terms to look up.

</details>
<br clear="right">

## Summaries

<img src="screenshots/summary.png" align="right" width="30%" alt="The session's summary with key points and action items">

- ⋮ › **Summaries** downloads Google's Gemma 4 E2B (2.6 GB, once), which writes them on the phone.
- A session is cut into chapters, at each slide photo or, without slides, where the talk turns
  to something else. Each chapter gets a short title and a summary of two or three sentences as
  soon as it's complete, during a recording too.
- The finished session gets a summary at the top with key points and action items.
  ⋮ › **Chapters** lists the chapters; tap one to go there.
- With [AudioCool Desktop](../desktop/README.md) paired, a much bigger model writes them on your
  PC whenever the phone can reach it.

<details><summary>More about summaries</summary>

- Gemma runs through LiteRT-LM, in a background process of its own.
- A talk without slides, or a long stretch between them, is cut every few minutes. A chapter's
  summary is under its slide, or under a heading ("Chapter 3 · 12:38") when it has none.
- **Chapters** says what each is about and where it starts, the one playing marked. Chapter
  titles are searchable.
- Key points and action items are taken from the talk and your notes. A session still named with
  its date and time gets a title too.
- It runs at low priority with two CPU threads while recording, so live transcription keeps up,
  and waits while recordings are transcribed.
- If the engine fails on a phone, only its process stops; the app tries again without
  speculative decoding, then turns summaries off. The GPU is an experimental option.
- **On your desktop:** with its summary model set up there (Settings › Summaries: Gemma 4 26B),
  the summaries, answers to questions, look-ups and folder suggestions are written on the PC,
  even if the phone has no model of its own. Summaries the phone wrote are written again by the
  bigger model, and each one says where it was made. Away from the desktop, the phone's model (if
  downloaded) takes over. Search by meaning stays on the phone.

</details>
<br clear="right">

## Search

<img src="screenshots/search.png" align="right" width="30%" alt="Search results for caffeine, with filters for sessions, summaries, notes and slides">

- Find words in folder names, session names, summaries, notes, slide text and transcripts: from
  the main screen across everything, or within a session with its 🔍 button. Filters under the
  box narrow it to some kinds of result.
- **Search by meaning** (⋮ › **Search by meaning** on the main screen) finds things by what they
  mean, so "why we get sleepy" finds "adenosine builds up while you're awake". It needs IBM's
  Granite Embedding model (332 MB, downloaded once).
- **Ask a session** (with summaries on): type a question in its search ("Search or ask") and
  press Enter, or tap **✦ Ask** under what you typed. The answer comes from the recording only,
  with the moments to play.

<details><summary>More about search</summary>

- Summaries are searched with their key points and action items.
- Searching while a folder is shown keeps to that folder; the **In …** chip's ✕ searches
  everything.
- The filters are folders, sessions, summaries, notes, slides and what was said; each shows how
  many it found, and with none picked, everything shows.
- Tapping a result goes to it. From the main screen, a session's name opens the session, and
  anything else opens its session and plays from that moment. Within a session, the timeline
  scrolls to it and outlines it for a moment; a part's summary plays the part from its start.
- A session's search is kept, so 🔍 brings its results back for trying the next match.
- Results by meaning show under **✦ By meaning**, below the word-for-word ones, in both searches.
  Sessions are read for it in the background, and it runs on the phone, like the summaries (it
  doesn't need summaries on).
- To answer, the summary model reads the parts of the session most to do with the question (what
  was said, your notes, slide text) and answers in a few sentences, on the phone. It says so when
  the answer isn't in the recording.

</details>
<br clear="right">

## Folders

<img src="screenshots/sessions.png" align="right" width="30%" alt="The list of sessions with slide thumbnails">

- Long-press a session (or use ⋮ in it) and pick **Move to folder**, where you can also make a new
  one. The main screen then has a row of chips: **All**, each folder, and **+** for a new one.
- **Suggested folders:** with summaries on, the summary model groups sessions that go together
  and names each group; nothing moves until you have looked and tapped **Organize**.
- **File by calendar** (⋮ › Folders, off unless you turn it on): a session recorded during an
  event on your calendar goes in a folder named after it.

<details><summary>More about folders</summary>

- A folder's chip shows just its sessions, with how many there are and a menu to rename or delete
  the folder. Deleting a folder keeps its sessions, outside any folder.
- A session started while a folder is shown goes in it, and the app opens on the folder you last
  chose. In **All**, each session's line says which folder it's in. Moving sessions doesn't
  change their order.
- A session's folder is saved with it, so backups and the desktop keep it.
- Suggestions come once a few summarized sessions aren't in a folder: the same course, project or
  recurring meeting. A card on the main screen offers them; untick a folder or rename it, then
  **Organize**, with **Undo** if you change your mind. ⋮ › Folders › **Suggest folders** asks for
  suggestions any time.
- **Keep new sessions organized:** each new session goes in the folder that fits once its summary
  is ready, with a note to change it. It's on after you organize, and ⋮ › Folders turns it off
  and on.
- File by calendar only reads your calendar, and asks first.

</details>
<br clear="right">

## Backup and sharing

- **Backup:** pick a folder (⋮ › Backup & restore) and every session (audio, notes, transcript)
  is copied there automatically. The copy survives uninstalling; *Restore from a backup* brings
  it back.
- **Share** offers a **Web page** (the whole session in one .html file that opens in any browser,
  offline), **Notes and audio** (Markdown with the recordings and photos), **Just the audio**, and
  **✦ Summary** (the summary, key points and action items as text).

<details><summary>More about sharing</summary>

- The web page needs nothing installed. It has the summary, chapters, slides, notes and what was
  said (who said it, too), and the audio, made small (about 15 MB an hour). Tap a time or a word
  to play from there; what's playing lights up word by word.
- Notes and audio has the notes as Markdown with the summary and transcript.

</details>

## AudioCool Desktop

[AudioCool Desktop](../desktop/README.md) is the phone app's companion on your PC.

<img src="../desktop/docs/screenshots/meeting-play.gif" alt="In the Library a click opens the meeting Weekly sync; it plays, and the transcript lights the line and the word being played; after scrolling on, a click on a later line plays the meeting from there">

- **Pair the phone** on the same Wi-Fi ([Run it](desktop/run.md)): it transcribes a session with
  bigger models on your PC's GPU and sends the transcript back, and with its summary model writes
  the phone's summaries too.
- **[Record a meeting](desktop/recording.md)** in the browser.
- **[Who is who](desktop/voices.md)**, from the meeting's screen and the voices it knows.
- **[Slides](desktop/slides.md)** that were shown, and where people
  **[talk at once](desktop/talking-at-once.md)**.
- **A server for a team**: each person [signs in](desktop/sign-in.md) to
  [a space of their own](desktop/spaces.md), with [sharing](desktop/sharing.md),
  [teams](desktop/teams.md) and [sign-up](desktop/sign-up.md).

In use, with invented meetings and people, stand-ins for the models, and the player run faster than
it plays:

**Search** finds a word in every meeting and opens the moment it was said ([The library](desktop/library.md)).

<img src="../desktop/docs/screenshots/search-jump.gif" alt="The word friday is typed into the search box; the Search page lists the matches by meeting; a click on one opens that meeting, playing at that line">

**The recap** gives a meeting's topics, decisions and open questions; a click on a topic plays from
where it starts ([The recap](desktop/recap.md)).

<img src="../desktop/docs/screenshots/recap-jump.gif" alt="A meeting with its summary, topics, decisions and an open question; a click on a topic plays the meeting from where the topic starts, with the transcript at that line">

**Slides** change as the meeting plays, and each has a mark on the seek bar to play from
([Slides](desktop/slides.md)).

<img src="../desktop/docs/screenshots/slides-follow.gif" alt="A talk playing: the slide shown changes when the next one came up; pointing at a slide mark on the seek bar shows that slide, and a click there plays from where it was shown">

**A voice named once** has its name through the transcript ([Who is who](desktop/voices.md)).

<img src="../desktop/docs/screenshots/name-speaker.gif" alt="On the Speakers tab an unnamed voice, Speaker 2, is clicked; the name Grace Hopper is typed and saved, and that voice has the name through the transcript">

**Sharing with a team**, on a server people sign in to ([Sharing](desktop/sharing.md)).

<img src="../desktop/docs/screenshots/share-team.gif" alt="Signed in, a meeting has its sharing panel opened; the team research is typed, found and clicked, and it shows in the list of who the meeting is shared with">

## The app's log

⋮ › **Share the app's log** sends one text file with crash reports (version, phone, full stack)
and the app's own log, which logcat keeps in rotating files as the app runs (2 MB at most). After
a crash, the next launch offers to share it. No notes or recordings are in it.
