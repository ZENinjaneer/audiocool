# Record a meeting in the browser

The Record page of AudioCool Desktop records a call in Google Meet, Microsoft Teams or any other
app, with your microphone on one channel and the meeting's sound on the other. This page is for
anyone recording a meeting: what to share, and what the page's warnings mean.

```mermaid
flowchart TD
    mic["Your microphone"] --> you["Channel 1: You"]
    share["The meeting's tab, window or screen"] --> meet["Channel 2: the meeting's sound, and its picture, two frames a second"]
    you --> lib["The meeting in the library, as it arrives"]
    meet --> lib
    lib --> after["When it ends: transcribed, and its screen read"]
```

## What you need

Chrome or Edge for the meeting's sound, and the page opened over HTTPS or on `localhost`
([Host it on a server](hosting.md)). Headphones help.

## Steps

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../desktop/docs/screenshots/record-dark.png">
  <img src="../../desktop/docs/screenshots/record-light.png" alt="The Record page, ready: the red Record button, the levels, Test the microphone, and the choice of the microphone or a meeting on screen">
</picture>

1. Join the meeting, in a browser tab or in its desktop app.
2. On the Record page, choose **A meeting on screen** above the red button. Leave *Your
   microphone* and *The meeting's sound* switched on, tick *I'm wearing headphones* if you are,
   and press the red button.
3. In the browser's dialog choose the meeting: its tab, with **Also share tab audio** left on, or
   on Windows the entire screen with **Also share system audio** switched on
   ([what to share](#what-to-share)).
4. Press **Stop and save** when it is over. Stopping the sharing from the browser's bar, or
   closing the meeting's tab, stops and saves too.

## Check that it worked

While it records, the page shows a small view of what is shared, a level for *You* and one for
*Meeting*, and what the browser gave. When it ends, the meeting's page opens, and the recording
is transcribed and its screen read: the participants are named by their tiles
([The screen](voices.md#the-screen)), and you by your microphone.

<details><summary>What your voice is called</summary>

Settings › You › *Your name* is what your voice is called in the meetings you record here ("You"
without one), in the transcript, the exports and the phone. Changing it renames your voice in
earlier meetings too, except where you named that voice yourself.

</details>

## What to share

Share a meeting held in the browser as its tab: only its sound and its picture are recorded. A
meeting in a desktop app (the Teams app, Zoom) has its sound recorded only through the entire screen
or its window, on Windows, and then with everything the computer plays: pause what shouldn't be in
it first. Firefox and Safari share no sound, and a browser on a phone can't share a screen.

<details><summary>What each browser gives with each choice</summary>

| What is shared | Chrome, Edge | Firefox, Safari |
|---|---|---|
| A browser tab (Meet, or Teams on the web) | with its own sound, if *Also share tab audio* is on | without sound |
| The entire screen | on Windows, with all the computer's sound, if *Also share system audio* is on; elsewhere without sound | without sound |
| A single window | on Windows, with all the computer's sound, as for the entire screen (Chrome from version 141 and Edge from 142 give a window the system's sound unless asked not to); elsewhere without sound | without sound |

A window or the whole screen comes with sound only on Windows (and ChromeOS), and then with all of
the computer's sound, never one window's or one program's alone: music, a video in another tab,
notification sounds. Without sound (Firefox, Safari, or a window or screen anywhere but Windows),
the recording is your microphone alone with the picture.

</details>

## Your microphone, the meeting's sound, or both

Each source has a switch, and one stays on; the browser keeps the choice. Leave both on for most
meetings; *The meeting's sound* alone for a meeting you only listen to; *Your microphone* alone for
a meeting in a room, where the people beside you are heard best on your microphone.

<details><summary>What each choice records</summary>

| Switched on | The recording | For |
|---|---|---|
| Both | two channels: your microphone, and the meeting's sound | most meetings: you are in the transcript as well as everybody else, and the two channels tell your voice from the others' |
| *The meeting's sound* alone | one channel, with everybody the meeting app plays; not you (a meeting app doesn't send you your own voice) and nothing of your room; no echo of the loudspeakers. Your microphone isn't opened | a meeting you only listen to |
| *Your microphone* alone | your microphone as it is, two channels, no echo cancellation, with the room and the others as far as the loudspeakers carry them, and the picture for who is who | a meeting in a room, where the people beside you are heard best on your microphone |

</details>

**Headphones or loudspeakers.** With headphones, tick *I'm wearing headphones*: the microphone is
recorded as it is. On loudspeakers leave it unticked: the browser's echo cancellation takes the
meeting's sound out of your microphone, and the page says whether it did. What it leaves, the
meeting once more and fainter, is not taken out for you, but the models don't hear it twice
([Two channels in step](#two-channels-in-step)). Headphones are better all the same: nothing of
your voice is lost when you talk over somebody.

## Two channels in step

A browser can hand over the meeting's sound at another moment than the microphone's, so every
voice of the meeting is on the two channels a little apart. The first job that needs the sound
measures that lag and puts the channels in step. The models then hear one track: the meeting's
channel, and yours in step only where it is you (`desktop/audiocool_desktop/channels.py`).

**What the models hear**: *Transcribe again* in the meeting's menu offers *both channels, in
step* (the default), *the meeting's sound only* or *the microphone only* (kept as `hear` under
`streams`, and as `heard` beside the model's name). One channel alone may serve better with others
in the room on devices of their own ([The microphone](voices.md#the-microphone)).

<details><summary>The three measures, by name</summary>

- **The lag** (`channels.lag_ms`): measured by the first job that needs the sound, from stretches
  of the two channels slid against each other; kept as `lag` under `streams`. With headphones there
  is none, and nothing changes.
- **What the models hear** (`channels.own_voice`): the meeting's channel, and yours in step only
  where it is you: heard, and 10 dB or more louder than the echo of the meeting's sound expected
  there.
- **Your microphone has the meeting** (`channels.mic_has_meeting`; the page's `micHasMeeting`): a
  lag was found, or half or more of the meeting's heard moments have your channel 6 dB or more
  above its background (`copied` in `lag`). It decides what the player starts on.

How each is measured is in `desktop/audiocool_desktop/channels.py`.

</details>

<details><summary>What you hear: the player's choices</summary>

| Player choice | What you hear | Offered |
|---|---|---|
| *Both, in step* | Both channels, yours moved by the lag | Once the lag is measured |
| *The meeting* | The meeting's sound, in both ears | Always |
| *The microphone* | Your channel, in both ears | Always |
| *As recorded* | Your microphone in one ear, the meeting in the other | Always |

A recording starts on *Both, in step* only where your microphone has nothing of the meeting
(headphones, a silent microphone), and on *The meeting* otherwise or where that isn't measured yet.
The start is settled when it is first played on a visit to its page; the list and its tooltip say
why. A choice you make is kept for that recording in the browser (the latest 500).

</details>

## The Record page

The page also tests the microphone, shows what the browser gave and the live transcript, and
takes notes linked to their moment. On a server people sign in to, it asks where the meeting goes
and who can see it ([sharing.md](sharing.md), [teams.md](teams.md)).

<details><summary>Everything on the page</summary>

- a microphone picker, pause, the time recorded, and a level meter for each channel; above the
  button, *The microphone* or *A meeting on screen*. Pausing stops the sound and the picture
  together; where Settings › Voices says not to keep a video's picture (`"keepScreen"`), none is
  kept;
- **Test the microphone**, which opens it without recording and says whether all of its sound has
  arrived over the time it has been open (the time it was muted left out); a minute or more makes
  a fair test;
- what the browser gave (*The browser gave: a browser tab with its sound*): how many channels, at
  what rate, from which microphone, and whether any echo cancellation, noise suppression or
  automatic gain was left on (the page asks for none of them, and for two channels);
- the live transcript: the settled lines and, lighter, the phrase still being said, with a quiet
  line saying which model writes them and which makes the transcript that is kept
  ([models.md](models.md#live-text));
- notes: one typed while recording is linked to the moment its first letter was typed, and
  **Mark** marks a moment without writing anything; both go into the meeting as the phone's notes
  do.

The recording goes on while other pages are open (the navigation shows its time), and closing the
page's tab ends it, saved. Where the browser won't give
the page the microphone (plain HTTP on another machine), the page says why and what to do.

</details>

<details><summary>How the page reads the sound, and what it does with sound that goes missing</summary>

In Chrome and Edge the microphone by itself is read straight from its track
(`MediaStreamTrackProcessor`, in a worker: `pcm-reader.js`), with no audio graph in between.
Elsewhere (Firefox, Safari), and wherever a meeting's sound is recorded, it goes through an audio
graph into a capture node (`pcm-worklet.js`); a recording's clock (and its picture's) starts only
once the sound comes at its pace. Both are in `desktop/audiocool_desktop/static/`.

The page measures what arrives against the time that has passed, all through the recording:

- Where sound is being lost now it says so there and then (and once that stops, quietly, that some
  was lost earlier), as it does where no sound comes at all or the browser says the microphone is
  muted. A microphone muted from the moment it was opened is silence in the recording from the
  start until its sound comes.
- It puts back what the track says is missing as silence, so that the recording keeps the meeting's
  time, and tells the server ([api-web.md](api-web.md)). It says "where" only where it put silence
  in (never through an audio graph).
- The meeting's page then says that the recording is missing part of its sound, how much, and where
  it is silence in its place: where half a second or more was put back as silence, or went missing
  within any one minute, or where the sound that arrived is short of the time recorded by more than
  half a second and a hundredth of it; it then gives the figure ("less than a second" where what is
  missing at the end is under half of one).
- While it records, the page promises that the meeting will say so only where one of the first two
  holds; where a hundredth of the recording so far is all, it says that some sound went missing
  earlier and promises nothing.
- A recording made before the page measured this is judged by the time its stream ran against the
  sound it holds, which can't tell sound lost from a pause, and says so.

</details>

## What the page's warnings mean

The recording goes on through each of these, unless the table says otherwise.

<details><summary>Every warning, what it means and what to do</summary>

| The page says | What it means | What to do |
|---|---|---|
| *You shared a window, and it has no sound* (or a tab, or the screen) | what was shared came as a picture only; nothing is recorded yet | **Choose again**, **Record the microphone alone, with this picture** (the others are heard only as far as your microphone hears them), or **Cancel** |
| *Everything this computer plays is recorded with the meeting* | a window or the screen was shared with all of the computer's sound (said before the browser's dialog opens too); the meeting's recording is marked so | share the meeting's tab instead, or pause whatever else is playing |
| *For the last minute, most of the sound hasn't sounded like speech* | music, a video or noise under the recording: the live text leaves it out, and the transcript can miss words said over it | check whether something else is playing ([below](#most-of-the-sound-isnt-speech)) |
| *The meeting's sound has been completely silent for 12 s* | nothing at all comes with what was shared: if the others are talking, they aren't being recorded | check what the page names ([below](#the-meetings-sound-is-silent)) |
| *No sound has come from the microphone for …* (or the meeting, or the capture) | no audio at all for 3 s or more | if it doesn't come back, stop and save, and check the microphone |
| *The browser says the microphone is muted* | muted by the system, or taken by another program; silence goes in its place | check the microphone's switch and the system's sound settings |
| *The browser stopped sharing …* | the share ended; silence goes in its place | stop and save, and record again |
| *This browser is losing part of the sound* | more than half a second went missing over the last minute | if it goes on, stop and save, reload the page and record again; Chrome and Edge read a microphone without losing any |
| *This page may not show notifications* | the speech and silence warnings show only on the page and in the tab's title | press *Allow notifications* where it is offered |
| *Live text waits for room on a GPU*, then *Live text is starting…* | the server waits for a GPU with room for the live text's model ([gpu.md](gpu.md#waiting-for-room)) | nothing: the recording goes on, and its transcription is queued as usual |
| *Recording stopped: the server hasn't answered for too long* | the tab held more audio than it can keep, and stopped | what reached the server is in the library |
| *The server closed this recording* | no audio reached it for ten minutes, or it was ended elsewhere | what it received is in the library |

</details>

### Most of the sound isn't speech

Music, a video or noise under a recording costs words: the live text's speech detector takes less
of the speech for speech, and the transcript can miss words said over it. The page says so once more
than half of the last minute was such sound, loud enough to compete with the speech: check whether
something else is playing. While the notice is on, the tab's title starts with *⚠ Not speech*.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/recording-music-dark.svg">
  <img src="../figures/recording-music-light.svg" alt="With music as loud as the speech laid under two AMI meetings, the finished transcript's errors in every 100 words rose from 6.77 to 42.06 in IS1009b and from 8.49 to 43.18 in ES2004c. A model that takes the music out first did better in one run of seven.">
</picture>

With music as loud as the speech under two open meetings, the finished transcript's errors rose
from 7 and 8 in every 100 words to 42 and 43, and nothing takes such sound out afterwards
([evaluation](../evaluation/recording.md#what-music-costs-the-finished-transcript-and-taking-it-out-first),
[the notice on open meetings](../evaluation/recording.md#sound-that-isnt-speech)).

<details><summary>When the notice comes on, when it says nothing, and notifications</summary>

- "Loud enough": once 10 s of the recording have been taken for speech, sound no more than 8 dB
  under that speech's average level (and never under −55 dB of full scale); before that, sound
  louder than −45 dB. So silence and a room's quiet noise don't count.
- The notice comes on once more than half of the last minute was such sound, and goes off once less
  than 35 % of it was. The server counts it for each stream
  (`desktop/audiocool_desktop/engines/live.py`).
- It says nothing in a recording's first minute, where a recording has no live text (none on the
  server, its model not loaded yet, or the live text stopped), or while the live text is more than
  15 s behind the recording (a job has its model, say). In a quiet recording the detector finds less
  of the speech, so the notice may come on only after a few minutes.
- Where the page isn't in front when it comes on, a desktop notification says the same, once and
  without a sound (which a shared window or screen would record). The browser is asked whether the
  page may show notifications in the click that starts a recording; where they can still be allowed
  (the question was put away, or never seen behind the share's dialog), the page has an *Allow
  notifications* button, there already while a microphone is being tried.

</details>

### The meeting's sound is silent

A browser can hand over the sound of what was shared with every sample zero, and nothing fails:

- **A window or the screen** brings only what the computer's *default output device* plays. A
  meeting app chooses its loudspeaker itself: with a headset, a conference phone or a dock that
  Windows may make its default for calls alone (*Default Communication Device*, beside the *Default
  Device*), the meeting is heard in the room and the recording gets silence. Make that device the
  default output in the system's sound settings, have the meeting app play through the default one,
  or share the meeting's browser tab instead.
- **A tab** brings its own sound, nothing while nothing in it plays: check that the meeting plays in
  the tab that was shared, and that the tab isn't muted.

The page says so after 10 s of a meeting's sound that is nothing at all. How often that happens has
not been measured on open data
([evaluation](../evaluation/recording.md#a-meetings-sound-that-is-nothing-at-all)).

<details><summary>How the silence is counted</summary>

While a meeting's sound is recorded (alone or beside the microphone, where only its channel
counts), the page counts from the capture's levels how long that sound has been nothing at all, and
after 10 s says so in the recorder's strip: of a window or the screen at any time, since the device
can change while it runs; of a tab only until its first sound, since a tab that has had some is
silent whenever nobody in it speaks. After 30 s with a window or the screen, the tab's title starts
with *⚠ No sound* and, where the page isn't in front, a desktop notification says it once, without
a sound. All of it goes with the first sample that isn't zero, and a pause starts the count again.
The recording goes on, and nothing is added to the meeting. The fault has not been reproduced on a
Windows computer.

</details>

## See also

- [The speech models](models.md#live-text): the live text while a recording runs.
- [The library](library.md#a-recording-that-streams-in): where a recording is kept as it arrives.
- [Who is who](voices.md): names from the two channels and the screen.
