# AudioCool features in detail

Everything the app does and how it behaves. For the short version, see the [README](../README.md).

- [Recording and notes](#recording-and-notes)
- [One timeline](#one-timeline)
- [Waveform scrubber](#waveform-scrubber)
- [Photos and the text in them](#photos-and-the-text-in-them)
- [Live transcription](#live-transcription)
- [Summaries](#summaries)
- [Folders](#folders)
- [Search](#search)
- [Lock screen](#lock-screen)
- [Spoken notes](#spoken-notes)
- [AudioCool Desktop](#audiocool-desktop)
- [Backup and sharing](#backup-and-sharing)
- [The app's log](#the-apps-log)

## Recording and notes

- Each note is linked to the moment in the recording when you started typing it. Tap a note to play
  from just before that moment (3 seconds by default, never reaching back past the previous note).
- Notes typed while replaying link to the playback position. ★ marks the current moment without
  typing anything.
- Recording runs in a foreground service, so it continues with the screen off or in another app.
- Audio is recorded as AAC in ADTS framing (`.aac`), which stays playable even if the app is killed
  mid-recording, then converted to `.m4a` without re-encoding, so long recordings open and seek instantly.

## One timeline

A session shows everything in the order it happened: what was said, in paragraphs; each note right
after the paragraph it was written during; photos as chapters; ★ marks.

- Switch between **Everything**, **Notes + context** (only what was said around each note, the rest
  folded into "2:15 of talk", which you can tap open) and **Notes only**.
- While it plays, the paragraph playing lights up, the latest photo opens up and each note grows as
  playback passes it; the timeline follows along.
- **Word by word:** in the paragraph playing, the word being said is highlighted and what's still to
  come is lighter, like karaoke. Tap a word to play from it. Recordings transcribed before 2.2 can get
  word timings with ⋮ › **Transcribe again, word by word**; the desktop's transcripts have them too.
- Tap anything to play from there (notes from a few seconds before).

## Waveform scrubber

- Drag along the recording's waveform to move through it, and the timeline follows your finger.
- Notes, marks and photos sit above it as dots and thumbnails. Tap one, or press and slide along
  them, for a quick preview (the note, the photo, or for a ★ what was being said), outlined in the
  timeline too, with **Play from** to go there.
- ±10 s and speed (0.75× to 2×) as well.
- Recordings keep their loudness as they're made; older ones are measured once.

## Photos and the text in them

- **Photos:** tap the camera in the note box to photograph a slide. The photo becomes a note linked
  to that moment; tap it to see it full screen and play the recording from when it was taken. The
  first time, Android asks to let AudioCool use the camera.
- **From the gallery** (⋮ › Add photos from gallery): photos taken during a recording, e.g. with the
  camera app, land at the moment they were taken. Photos are saved upright at up to 2560 px.
- **Text in photos:** the text in every photo is read on the phone (ML Kit) and shown with it on the
  timeline ("Text in photo": a few lines, tap for all of it; long-press to copy it). It's searchable,
  and shared notes quote it under each photo.
- **Titles:** a session still named after its start time takes its title from its first photo that
  has one: the biggest text, joined across lines, skipping signs, web addresses, slide numbers and
  anything the reader isn't sure of. A name you give a session is never changed.
- **Thumbnails and gallery view:** a session's first photo becomes its thumbnail (long-press another
  photo to use it instead). The grid button on the main screen switches between the list and a
  gallery of thumbnails with each session's name underneath; search results show them too.

## Look up a word, explain a slide

- Long-press a word in what was said and pick **Look up “…”**. You get what it means in this talk (the
  summary model's reading of where it comes up, when summaries are on), the moments it was said (tap
  to play) and how often, and Wikipedia's take, with other meanings it can have.
- Only the word goes to Wikipedia. When it means several things there, the one that fits the talk is
  picked on the phone, from the meanings' one-line descriptions.
- **Add as a note** keeps the meaning as a note where you looked it up; **Open** shows the article.
- Long-press a slide photo and pick **Explain this slide** (with summaries on): an explanation in plain
  words from the slide's text and what was said while it was up, the moments it drew on, and the
  slide's key terms to look up.

## Who said what

- ⋮ › **Who said what** tells the voices in a session apart and labels the timeline with who's
  speaking: a paragraph starts where the speaker changes, even partway through a sentence. The first
  time, it downloads a voice model (28 MB); it runs in the background, on the phone.
- Tap a label ("Speaker 2 · Who's this?") to name the voice. You see how much they said and a line of
  it (tap to hear it), with names from earlier meetings to pick from. Giving two voices the same name
  makes them one, for when one person was taken for two.
- **Recognize this voice next time**: the voice's voiceprint is kept (on this phone only; not in
  backups or on the desktop), and later recordings name it by themselves.
- Once a session has speakers, its new recordings are sorted by voice too. ⋮ › **Who said what again**
  redoes it, keeping the names.
- It does best when people take turns and the phone is near the middle of the table. Many people
  talking over each other in a big room is hard for it.

## Hands-free slides (beta)

- While recording, ⋮ › **Hands-free slides** (or **Auto slides** on the lock-screen camera) has the
  camera catch the slides by itself. Prop the phone up facing the screen, zoomed in so the slides fill
  the picture; each new slide is photographed once it has held still for a moment and lands in the
  timeline where it went up.
- Going back to a slide doesn't save it again. When a slide's bullet points appear one at a time, its
  photo is retaken each time, so you're left with one photo with everything on it; zooming retakes it
  too. Someone walking past or standing in front of the screen isn't a new slide, and neither is the
  camera adjusting its exposure or the lights flickering.
- After 30 seconds untouched the screen goes dark to save the battery, and keeps watching; the first
  tap only brings it back. It pauses with the recording.
- It's new: how well it does depends on the room. If it misses slides or saves too many, please open
  an issue.

## Live transcription

- While you record, each phrase is transcribed on the phone a moment after it's spoken, and nothing is
  uploaded. It uses [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) and NVIDIA Parakeet 0.6B
  (English), downloaded once (about 660 MB). The app offers the download on the main screen and
  while recording; a recording already going is transcribed from its start once it arrives.
- What was said reads as paragraphs on the timeline; tap one to play from there. Older recordings
  can be transcribed (or re-transcribed) in the background.
- **Noisy and distant speech:** the app finds speech in a noise-filtered copy of the audio (GTCRN),
  which catches far more of it in quiet, echoey or noisy rooms, but Parakeet always hears the
  original recording: every test of feeding it filtered audio made it worse. The recording itself
  is never altered. See [the accuracy numbers](DEVELOPMENT.md#transcription-accuracy).

## Summaries

Google's Gemma 4 E2B (2.6 GB, downloaded once; ⋮ › Summaries) runs on the phone through LiteRT-LM,
in a background process of its own. Or a much bigger model writes them on your PC: see *On your
desktop* below.

- A session is cut into chapters: each slide photo and what was said until the next one. A talk
  without slides (or a long stretch between them) is cut where it turns to something else, every few
  minutes. Each chapter gets a short title and a summary of two or three sentences as soon as it's
  complete, during a recording too: under its slide, or as a heading ("Chapter 3 · 12:38") when it
  has none.
- ⋮ › **Chapters** lists them with what each is about and where it starts, the one playing marked;
  tap one to go there. Chapter titles are searchable.
- When the whole session is done, it gets a summary at the top with key points and action items
  (taken from the talk and your notes), and a title if it still has its date-and-time name.
- It runs at low priority with two CPU threads while recording, so live transcription keeps up, and
  waits while recordings are transcribed.
- If the engine fails on a phone, only its process stops; the app tries again without speculative
  decoding, then turns summaries off. The GPU is an experimental option.
- **On your desktop:** with [AudioCool Desktop](../desktop/README.md) paired and its summary model
  set up there (Settings › Summaries: Gemma 4 26B), the summaries, answers to
  questions, look-ups and folder suggestions are written on the PC whenever the phone can reach it,
  even if the phone has no model of its own. Summaries the phone wrote are written again by the
  bigger model, and each one says where it was made. Away from the desktop, the phone's model (if
  downloaded) takes over. Search by meaning stays on the phone.

## Folders

- Long-press a session (or use ⋮ in it) and pick **Move to folder**, where you can also make a new folder.
- Once there's a folder, the main screen has a row of chips: **All**, each folder, and **+** for a new
  one. A folder's chip shows just its sessions, with how many there are and a menu to rename or
  delete the folder. Deleting a folder keeps its sessions, outside any folder.
- A session started while a folder is shown goes in it, and the app opens on the folder you last chose.
- In **All**, each session's line says which folder it's in. Moving sessions doesn't change their order.
- A session's folder is saved with it, so backups and the desktop keep it.
- **Suggested folders:** with summaries on (⋮ › Summaries), once a few summarized sessions aren't in a
  folder, the summary model groups the ones that go together (the same course, project or recurring
  meeting) and names each group. A card on the main screen offers them, and nothing moves until you've
  looked: untick a folder or rename it, then **Organize**, with **Undo** if you change your mind.
  ⋮ › Folders › **Suggest folders** asks for suggestions any time.
- **Keep new sessions organized:** each new session goes in the folder that fits once its summary is
  ready, with a note to change it. It's on after you organize, and ⋮ › Folders turns it off and on.
- **File by calendar** (off unless you turn it on, in ⋮ › Folders): a session recorded during an event
  on your calendar goes in a folder named after the event. It only reads your calendar, and asks first.

## Search

- Find words in folder names, session names, summaries (with their key points and action items),
  notes, slide text and transcripts: across everything from the main screen, or within one session
  with its 🔍 button.
- Searching while a folder is shown keeps to that folder; the **In …** chip's ✕ searches everything.
- Filters under the search box narrow it to some kinds of result: folders, sessions, summaries, notes,
  slides or what was said. Each shows how many it found; with none picked, everything shows.
- Tapping a result goes to it. From the main screen, a session's name opens the session, and anything
  else opens its session and plays from that moment. Within a session, the timeline scrolls to it and
  outlines it for a moment; a part's summary plays the part from its start.
- A session's search is kept, so 🔍 brings its results back for trying the next match.
- **Search by meaning** (⋮ › Search by meaning on the main screen): finds things by what they mean,
  not only their words, so "why we get sleepy" finds "adenosine builds up while you're awake". Those
  results show under **✦ By meaning**, below the word-for-word ones, in both searches. It needs IBM's
  Granite Embedding model (332 MB, downloaded once); sessions are read for it in the background, and
  it runs on the phone, like the summaries (it doesn't need summaries on).
- **Ask a session** (with summaries on): type a question in its search ("Search or ask") and press
  Enter, or tap **✦ Ask** under what you typed. The summary model reads the parts of the session most to
  do with the question (what was said, your notes, slide text) and answers in a few sentences, with the
  moments it came from to tap and play. It answers from the recording only, and says so when the
  answer isn't in it. Like the summaries, it runs on the phone.

## Lock screen

- While recording, the notification works without unlocking: ★ Mark, Pause/Resume and Stop.
- Tapping the notification opens a capture screen over the lock screen with the camera, spoken notes,
  mark, pause and stop. It never shows your notes.
- To *start* without unlocking, turn on the Record button (⋮ › Lock screen controls): a quiet
  notification that's there while you're not recording. Tap it to record with the camera ready, or
  press its Record button to just record.
- There's also a Record tile for quick settings, which starts and stops recording; from the lock
  screen it asks you to unlock first.

## Spoken notes

- Hold the mic button next to the note box and say the note. It's transcribed on the phone and linked
  to the moment you started speaking. A quick tap listens hands-free until the next tap.
- With a headset plugged in or paired, notes are heard through the headset's mic while the phone's
  own mic keeps recording the room.
- If both a headset and the phone mic are available, the recording screen lets you choose which one
  records the room, e.g. a clip-on mic near the speaker.
- Some phones can't record from two mics at once. The app notices, keeps the recording safe, and
  takes spoken notes through the phone's mic instead.

## AudioCool Desktop

Pair with [AudioCool Desktop](../desktop/README.md) on the same Wi-Fi and send a session to be
transcribed by bigger models on your PC's GPU; the transcript comes back to the phone. It can also
write the phone's summaries, with Gemma 4 26B (see *On your desktop* under Summaries). From a
recorded meeting's screen it reads who the meeting app marked as speaking and the names on the
tiles, and names the voices with them: Google Meet's grid, and Microsoft Teams' desktop client in
its dark theme (the strip of tiles over a shared screen, the column beside it, and the gallery);
see [The screen](../desktop/README.md#the-screen).

A meeting the desktop has with its screen (an imported video, or a meeting recorded in a browser on
its Record page) has the slides that were shared in it taken out of the picture, one for each slide,
as the photos you take of slides are on the phone: marks on the session page's scrubber show them,
the slide that was up shows beside the transcript as the recording plays, and the words on them are
searched. They stay on the desktop ([Slides](../desktop/README.md#slides)); the phone doesn't get
them.

On the desktop's session page each speaker of such a meeting has their picture beside their name,
cut from their own tile where they have one; a person of the voice library keeps the latest of
theirs, which is then shown wherever they are named, in meetings without a picture too, and can be
forgotten in Settings ([The voice library](../desktop/README.md#the-voice-library)). Each voiceprint
and sample the desktop's voice library keeps has the speech it was made of with it, so that in
Settings › Voices it can be listened to, with how its sound was (a phone line or the full sound, its
signal-to-noise ratio, how alike its pieces are), and swapped for the person's voice in another
meeting, listened to first. A line of the
transcript has a menu to correct its words or to say that somebody else said it: another of the
meeting's speakers, a person of the voice library, a name typed in or a new speaker, for that line
or to the end of its turn; it can be given back
([Who said a line](../desktop/README.md#who-said-a-line)). A meeting recorded on two channels
starts playing on both only where your microphone has nothing of the meeting on it, and on the
meeting's sound alone otherwise, so that it doesn't echo
([The microphone](../desktop/README.md#the-microphone)).

Where the speakers of a meeting were told apart, the session page's Stats tab says how often each
person started to speak while somebody else was in the middle of speaking, how often the other
stopped or they did, how often they were louder than their own usual level, and how often somebody
else started while they spoke. The transcript has a mark at each of those places that shows what
both of them said then. It gives the facts only: whether it was called for is for whoever reads
the words to judge ([Talking at once](../desktop/README.md#talking-at-once)). On a server people
sign in to, the Stats tab, each speaker's share of the speaking and these marks are for its admins
alone, whoever's the meeting is, so that nobody makes a contest of them; the others read the
transcript and the names without the figures, and the desktop app on your own computer shows them
all to you ([Each person's space](../desktop/README.md#each-persons-space)).

The desktop can also be a server a team signs in to through its provider, Keycloak for one
([Signing in with a provider](../desktop/README.md#signing-in-with-a-provider)). Each person then
has a space of their own, which nobody else sees ([Each person's space](../desktop/README.md#each-persons-space)),
and shares a meeting from its page, or when they set up a recording, with somebody else there or
with one of their groups, to read it or to change it too; only its owner and the server's admins
delete it or change whom it is shared with, and each time an admin opens somebody's meeting, its
owner is shown that they did ([Sharing a meeting](../desktop/README.md#sharing-a-meeting)). People
can make teams on the Teams page and run their own, which the server keeps as the provider's groups
([Teams](../desktop/README.md#teams)). Each team has a library of its own: a meeting moved there
from somebody's Library, or recorded or uploaded straight into it, is the team's, and everybody on
the team opens it and changes what is in it, while the team's owners and the server's admins also
move it out again, share it beyond the team and delete it
([Team libraries](../desktop/README.md#team-libraries)). In the Library, people tick meetings, or
all of them at once, to share them with a person or a team, to stop sharing them with one, or to
move them, and are told what was done and, for each meeting refused, why. Where at least two of
the other people named in a meeting of somebody's own are on one of their teams, its page suggests
moving it there ("4 of the 5 people named are on research", with Move to research and Not this
one), its row in the Library says so, and the Library can move each meeting ticked to the team
suggested for it; nothing moves until they say so, and a team turned down isn't suggested for
that meeting again ([A team suggested for a meeting](../desktop/README.md#a-team-suggested-for-a-meeting)). "Shared with you" can be
grouped by who shared each meeting or by the team it came through, and "Shared by you" lists a
person's own meetings that are shared, under whom they are shared with. A deployment can let people
sign up themselves at its own email domains: each waits, seeing nothing of anybody's, until an
admin lets them in from Settings › People, where a count beside the admin's account says how many
wait ([Sign-up](../desktop/README.md#sign-up)). A deployment where nobody uses the phone app can
turn pairing off: nobody is offered a Pair page, a pairing code or anything of a phone, and the
server refuses the phone's API, for a phone paired before as well; agents work as before
([Without phones](../desktop/README.md#without-phones)).

## Backup and sharing

- **Backup:** pick a folder (⋮ › Backup & restore) and every session (audio, notes, transcript) is
  copied there automatically. The copy survives uninstalling; *Restore from a backup* brings it back.
- **Share** offers:
  - **Web page**: the whole session in one .html file that opens in any browser, offline, with nothing
    to install: the summary, chapters, slides, notes and what was said (who said it, too), and the
    audio, made small (about 15 MB an hour). Tap a time or a word to play from there; what's playing
    lights up word by word.
  - **Notes and audio**: the notes as Markdown (with the summary and transcript), plus the recordings
    and photos.
  - **Just the audio**, and **✦ Summary** (the summary, key points and action items as text).

## The app's log

⋮ › Share the app's log sends one text file with crash reports (version, phone, full stack) and the
app's own log, which logcat keeps in rotating files as the app runs (2 MB at most). After a crash, the
next launch offers to share it. No notes or recordings are in it.
