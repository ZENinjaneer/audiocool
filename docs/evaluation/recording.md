# Recording in the browser

What the Record page in the browser keeps of a meeting's sound: whether every sample arrives, sound
that isn't speech, such as music, and what it does to the transcript, and a meeting whose sound is
nothing at all. Part of [how AudioCool was tested](../EVALUATION.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/recording-capture-dark.svg">
  <img src="../figures/recording-capture-light.svg" alt="With late timers, the old audio graph captured 51.8 s of 74.9 s recorded, and the track read straight, as the page now does, 74.8 s. Recorded for 50.1 s, the microphone alone came out 40.3 s long with 648 splices before the change, and 50.2 s with no splice after it.">
</picture>

- With a computer's timers waking late, the old audio graph captured 51.8 s of 74.9 s recorded, and
  the track read straight, as the page now reads it, 74.8 s ([Every sample from the Record
  page](#every-sample-from-the-record-page)).
- Through the page, the microphone alone came out 40.3 s long for 50.1 s of recording, with 648
  splices, before the change, and 50.2 s with no splice after it ([Every sample from the Record
  page](#every-sample-from-the-record-page)).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/recording-music-dark.svg">
  <img src="../figures/recording-music-light.svg" alt="With music as loud as the speech laid under two AMI meetings, the finished transcript's errors in every 100 words rose from 6.77 to 42.06 in IS1009b and from 8.49 to 43.18 in ES2004c. A model that takes the music out first did better in one run of seven.">
</picture>

- Music as loud as the speech took the finished transcript's word error from 6.77 and 8.49 % to
  42.06 and 43.18 %; a model that takes the music out first did better in one run of seven ([What
  music costs the finished
  transcript](#what-music-costs-the-finished-transcript-and-taking-it-out-first)).
- The Record page's notice of sound that isn't speech came on for 38 to 69 % of the time with music
  as loud as the speech, and for 2.6 % at most without music ([Sound that isn't
  speech](#sound-that-isnt-speech)).
- A shared sound that is nothing at all is warned of after 10 s, and in the tab's title and a
  notification after 30 s ([A meeting's sound that is nothing at
  all](#a-meetings-sound-that-is-nothing-at-all)).

> [!NOTE]
> [Sound that isn't speech](#sound-that-isnt-speech) does not say which six headset mixes of ES2004
> and IS1009 it used; [Meetings, on the desktop](speech-recognition.md#meetings-on-the-desktop)
> scored those of ES2004b-d and IS1009b-d.

## Every sample from the Record page

**In short.** The old capture through an audio graph lost whole buffers on a computer whose timers
wake late (40.3 s for 50.1 s, 648 splices); reading the microphone straight from its track, the page
now gets it whole (50.2 s for 50.1 s, no splice). Data: tones from Chrome's and Firefox's fake
microphones, and the JFK clip. Marks: agent-run, 11 and 12 December 2026; automated; agent-checked;
not person-checked.

<details><summary>The full entry</summary>

**Question.** Whether the Record page's capture gets every sample a microphone delivers, on a
computer whose timers wake late, and whether the tool that finds splices in a recording
(`desktop/tools/find_splices.py`) finds them. The page used to read the microphone through an
audio graph ending in the loudspeakers at a gain of zero. Chromium's source
(`media/base/silent_sink_suspender.cc`, with the 30 s set in `content/renderer/media/renderer_webaudiodevice_impl.cc` and the rule in
`third_party/blink/renderer/modules/webaudio/realtime_audio_destination_handler.cc`) swaps the
sound card for a timer once such a graph's output has been silent for 30 s and the graph has no
node that is pulled for its own sake; the timer (`media/base/fake_audio_worker.cc`) skips the
beats it is late for rather than catching up, and the microphone's queue
(`third_party/blink/renderer/modules/mediastream/webaudio_media_stream_audio_sink.cc`) then throws
whole capture buffers away. The page now reads the microphone alone straight from its track
where the browser can (`pcm-reader.js`), and ends a graph (a meeting's sound, and everything in
browsers without `MediaStreamTrackProcessor`) in a capture node without outputs, which Chromium
counts as pulled for its own sake (`audio_worklet_handler.cc`).

**Data.** Tones the checks and tests make: two tones on the two channels of Chrome's fake
microphone and a third for a shared meeting's sound, each without a break and dipping in loudness
every two seconds by its own clock (the checks: 440, 660 and 330 Hz in the runs of 11 December,
226.9, 334.6 and 165.4 Hz in those of 12 December, (4) below); Firefox's own fake microphone;
440 Hz and 1000 Hz and made-up buffers (the tests), and the checks' new tones, 20 s of them, with
faults cut in and put through the server's own AAC encoder (`test_tone_faults.py`). JFK's
inaugural clip (`desktop/tests/data/jfk.m4a`, public domain), taken at 48 kHz.

**Method.** All on one Linux machine (56 cores, shared with other work and busy), in headless
Chrome 159 and Firefox 161, muted. As a stand-in for a computer whose timers wake late, Chrome's
page processes were started through `desktop/tools/timer_slack.py`, which sets Linux timer slack
to 15.6 ms (a timer wakes up to that much late, as Windows' do on their default tick); the fake
microphone runs in another process and keeps time. (1) `desktop/tools/capture_ways.py
--late-timers --seconds 75`: the old graph, the capture node without outputs, and the track read
straight, side by side on copies of one fake microphone, with the page's own `pcm-worklet.js` and
`pcm-reader.js`; the same for 40 s without `--late-timers`; and `--browser firefox --seconds 40`
(the two graphs: Firefox has no `MediaStreamTrackProcessor`). (2) `desktop/tools/record_check.py
--tone-only`, under the same late timers: the microphone alone and then a meeting on screen
recorded through the page for 50 s each; each recording's length against the time it ran,
`find_splices` on each channel, and the dips of a meeting's two channels against each other;
then the page stopped (SIGSTOP) for 3 s while recording the microphone, and for 8 s while
recording a meeting. Run on the code before the change (commit 3755514 with the new check and
tools put in) and on the change, and once on the change without late timers (`--hold-up none`).
(3) The automated tests: `desktop/tests/test_find_splices.py` (on tones, and on the JFK clip
whole and with a quarter of its 10 ms buffers thrown away at random), `test_pcm_reader.py` (the
track reader on made-up buffers, in Node: steady, jittered, lost, held up, moments that step,
muted, flushed, paused, begun while muted), `test_tone_faults.py` (the check's own judgement, on
made-up meetings and microphones with faults cut in) and `test_streams.py` (what the session page
is told).
(4) On 12 December, on the same machine, after a second AI session's review of the change had
found three things wrong with it: a meeting that lost under a hundredth of its sound was told
live that its session would say how much was missing, and the session said nothing; the test of
the microphone called the time its track was muted missing sound; and the check let a loss
common to both of a meeting's channels pass, and its tones hid a lost piece of a quarter of a
second (440 and 660 Hz hold a whole number of cycles in every 50 ms, 330 Hz in every 100 ms). The
page now tells the server the most it measured missing within any one minute of a recording, and
the session says sound is missing wherever that reaches half a second; a mute pauses the test's
measure too. The check now judges each channel's dips against the recording's own samples (two
seconds apart within 1 ms, the small moves adding up to 100 ppm at most), lets a place where the
graph put in or dropped a buffer pass only in one channel, with the other whole within 40 ms of
it, and only where the dips move by one buffer (10 ms within 2) or the place is a buffer of
silence, two at most a channel; it wants the length within 0.4 s of the time it ran (the capture
holds 350 ms at most: a piece of a quarter of a second, and on a track ten buffers of 10 ms); and
its tones are 100/26 Hz times 59, 87 and 43, so that no piece of 10 to 250 ms holds a whole number
of their cycles, nor comes within a 26th of a cycle of one. To try the judgement, faults were cut
into the decoded sound of two passing recordings of the check (one with the old tones, one with
the new), and the old rules and the new were applied to each. `record_check.py` got three more
recordings: a meeting stopped for 5 s at 60 s and recorded on until what the page said it lost
was under 0.8 % of the recording, and at least 65 s past the stop; and the microphone's track
said to be muted for 5 s (its `mute` and `unmute` events, dispatched by the check while the fake
microphone plays on), in the test and in a recording. The whole check (all five sections, late
timers) was run on the change, and section 5 on the code before it (3755514 with the new check
put in) and on a copy of the change without its wait for the sound's pace, with a script in the
page that throws away what a capture node sends for its first two seconds (a stand-in for the
stall of a fresh graph seen in (1)).
(5) On 12 December, after an independent check of the fixes (a fourth AI session) found that the
page still promised what the session wouldn't say where sound went missing in two pieces about
a minute apart: the page judged a hundredth of the recording on the recording so far, and the
server on the whole of it. The page now promises that the session will say how much only where
half a second was put back as silence or went missing within one minute, which only grow; on a
hundredth of the recording so far alone it says that some sound went missing earlier, and
promises nothing. The session page says less than half a second missing as "less than a second"
(the worst minute can carry a recording over the rule while the total stays under half a
second, and whole seconds said "0 s"). And the track reader, given a track muted since it was
opened, which has given nothing yet, puts the time up to its first buffer in as silence (in the
page such a track gives no buffer at all, so the page goes over to the graph after 8 s, where a
muted microphone is silence as it comes). The check's own script, which takes frames out of a capture node's messages in the page at set
moments (a loss through a graph), was run on the change for two meetings: 450 ms taken at 8 s and
again at 72 s of 130 s, and 560 ms at 10 s of 75 s; then the whole `record_check.py` twice.

**Result.** (1) Chrome under late timers, 75 s: both graphs began about 2 s behind (the first
audio graph of a fresh page process here stands still for about two seconds although it says it
is running; the page now starts one as soon as a meeting is chosen, and a recording's clock once
the sound comes at its pace). Then the old graph kept pace until the 30th second and got 23.8 s
of sound in the 45 s after it (51.8 s in all for 74.9 s); the node without outputs kept pace to
the end (73.0 s for 74.9 s, the same 1.9 s behind); the track got 74.8 s for 74.9 s (the rest on
its way), and saw one 10 ms buffer missing by its moment, which it put back as silence. Without
late timers, 40 s: all three kept pace past the 30th second (37.8, 38.0 and 39.8 s for 39.9 s).
Firefox, 40 s: both graphs kept pace (37.8 s for 38.0 s and 35.8 s for 35.8 s, the rest on its
way in pieces of a quarter of a second).
(2) On the code before the change, the check fails: the microphone alone came out 40.3 s long for
50.1 s of recording, with 648 splices on its first channel and 348 on its second, from 30.3 s on,
gathered on a grid of 441 samples (10 ms at the 44.1 kHz this Chrome runs at); a meeting on
screen 40.5 s for 50.1 s, on the same grid on both channels; neither the page nor the session
page said anything was missing. On the change, in four runs: the microphone alone 50.2 s for
50.1 s each time, without a splice on either channel, the page's own measure at 0 to 11 ms lost;
a meeting on screen 50.2 s for 50.1 s each time. A meeting's two channels go through one graph,
and in three of the four runs it put a 10 ms buffer of silence into the microphone's channel by
itself, once or twice in the 50 s (a source whose sound came late to it), which moved that
channel 10 to 20 ms against the meeting's; in the fourth both channels were whole and in step to
0.3 ms. The page can't see that (the graph hands it whole, even blocks), and the check lets two
such places in a channel pass (since 12 December only as (4) says). A graph asking for the
browser's larger buffers (`latencyHint` `'playback'`) was tried twice, had such places too, and
isn't used. Without late timers, once:
both recordings whole, a meeting's channels in step to 0.2 ms. Stopped for 3 s at once, the page
recording the microphone lost 1.9 s (the browser held the rest), said so while recording, put
1.9 s of silence in its place where it was lost, and the session page said so; stopped for 8 s,
the page recording a meeting lost about 4.75 s each time (the browser held about three seconds
for the stopped graph), said so without telling somebody in Chrome to use Chrome, the recording
was short by as much, and the session page said so.
(3) On the JFK clip: 20 places found in the 11 s of the whole clip, on no grid; with a quarter of
its buffers thrown away (205 joins), 51 found, 33 of them joins (most joins fall in quiet or join
in step, and leave no mark), gathered 0.69 on the 480-sample grid and called that grid. The
other tests pass: a whole tone has no splices; of buffers thrown away at random, at least 85 % of
the joins are found within 12 samples, nothing else is reported, and they gather above 0.95 on
480 samples (and on 128 for render quanta); pieces missing at random lengths gather on no grid; a
tone through the server's own AAC encoder stays whole. The track reader puts silence only where
whole buffers are missing, not where their moments step or jitter or a flush comes, keeps a muted
track's time with silence (also where the recording began while it was muted), and after a pause
hands on only what came after it; the session page says a recording is missing sound wherever half
a second or more of it was put back as silence, or the page measured half a second or more missing
within one minute of it, however long the recording; and the check's judgement fails each of 16
made-up faults in a meeting (among them a quarter of a second, two quarters and 0.6 s lost from
both channels, one buffer or one render quantum lost from or put into both, the first 0.8 s or
the last 0.6 s lost, and the old fault at a fifth, 2 % and 0.5 % of the buffers) and the
microphone alone with a buffer put in or lost, and passes a whole meeting and microphone, a
buffer of silence the graph puts into one channel (once, twice, or inside a dip) and a buffer it
drops from one.
(4) The faults cut into two passing recordings (a meeting and the microphone alone each, one run
with the old tones and one with the new): under the old rules a quarter of a second, two quarters
and 0.6 s lost from both of a meeting's channels passed, and so did 20 ms lost from one channel,
one buffer or one render quantum lost from or put into both, the first 0.8 s and the last 0.6 s
lost, and a quarter of a second lost from both channels of the microphone alone (old tones); under
the new rules every one of them fails, and so do the old fault at a fifth, 2 % and 0.5 % of the
buffers, as they did before. Both recordings as they came pass, and so do a buffer of silence put
into one channel and one dropped from one. (Put into one channel at two more places, beside the
one the graph had already put there, the meeting fails, as three are more than the two let pass.)
The faults the review had found reproduced through the page on the code before the fixes: a
meeting stopped 5 s at 60 s lost 1.70 s of 213.5 s (0.80 %), the page warned that the session
would say how much was missing and later that it would say where, and the session said nothing;
after a mute of 5 s the test said "4.9 s of the 00:10 checked is missing (45 %)"; and a recording
muted for 5 s was reported 15.1 s long for 20.1 s. On the fixes: the long meeting lost 1.72 s of
213.4 s (0.80 %; 1.75 s within its worst minute), the page said the session would say how much and
not where, and the session page said so, in one notice; the test said all of the sound had
arrived, the time it was muted left out; the muted recording was reported 20.10 s long for 20.11 s,
16 ms lost, nothing missing. Under the new rules, in each of three meetings recorded through the
change the graph put a 10 ms buffer of silence into a channel by itself (in one of them into each
channel once), each let pass with the other channel whole there; the meetings came out 50.2 to
50.4 s for 50.1 to 50.3 s, in step to about 10 ms; the microphone alone 50.2 s for 50.1 s, 25 dips a channel, each
within a tenth of a millisecond of two seconds after the one before (a quarter of one on a
meeting's first channel, which holds both of the microphone's tones), no place, 1 to 18 ms lost by
the page's measure. On the code before the change, section 5 fails as before (the microphone alone
40.3 s for 50.1 s, its dips out of time from the 30th second on, 672 and 664 splices; the
meeting 40.3 s for 50.1 s; page and session silent). Without the wait for the sound's pace, the
stand-in's stall threw away 1.75 s of a meeting's start: 28.37 s for 30.05 s, which fails on the
length (the tones after the start are whole), and the page measured 1.75 s lost and said so. On
the three fixes together, in two runs of the whole check: the microphone alone 50.2 and 50.1 s for
50.1 s, without a place, 7 and 12 ms lost by the page's measure; a meeting on screen 50.2 s for
50.1 s, with the graph's buffer of silence in its first channel once each time, let pass, and in
step to 10.2 ms; the microphone stopped for 3 s, 1.9 s put back as silence; a meeting stopped for
8 s, 4.77 and 4.75 s missing; the long meeting 211.8 s for 213.5 s each time, 1.70 s lost (0.80 %),
1.74 s within its worst minute, the page and the session page saying so as above; the test after a
mute, all of the sound arrived; the muted recording reported 20.10 s long for 20.13 s, 6 and 11 ms
lost, nothing missing.
(5) The two pieces of 450 ms: the page measured 0.86 s lost, 0.45 s at most within a minute; from
the 76th second to the 87th it said "About 0.9 s of the sound went missing earlier; none is being
lost now." and no more, and the session said nothing, as 0.86 s is under a hundredth of 130 s.
The 560 ms: 0.54 s lost, 0.55 s within its worst minute; the page warned that the session would
say how much was missing, and later that some had gone missing earlier, which it would say; the
session said so, in one notice ("About 1 s of the 1 min recorded"). The tests run the pages' own
functions in Node: whatever the page promises on a report it can make, the server says on the
same report at the end of a recording up to a hundred times as long (`test_loss_promise.py`),
and the session's sentence for 460 ms missing begins "Less than a second"; the track reader puts
3.005 s of silence before the first buffer of a track muted from its opening, where the recording
began 3 s before the track came and its buffer arrived 15 ms after (5 ms of the time the buffer
took to arrive counts as silence: nothing says when it was captured), and nothing where the
track wasn't muted. The whole check passed twice on the change: the microphone alone 50.2 s for
50.1 s; a meeting on screen 50.2 s for 50.1 s, in step to 0.2 ms; the microphone stopped for 3 s,
1.9 s put back as silence; a meeting stopped for 8 s, 4.76 and 4.77 s missing; the long meeting
211.8 and 211.7 s for 213.5 and 213.4 s, 1.72 and 1.71 s lost (0.80 %), 1.75 and 1.74 s within its
worst minute, the page and the session page saying so as above; the muted recording reported
20.09 s long for 20.11 and 20.13 s, 7 and 0 ms lost, nothing missing.

**Caveats.** Timer slack is a stand-in for a Windows laptop's timers, not one: it shows the
mechanism and that the new capture doesn't depend on it, not how much the old one lost on any
particular computer. The fault as heard was on a private recording, and **how much a Windows
laptop loses through the old graph, and whether the new capture is whole on one, has not been
measured on open data**. Safari was not tried (WebKit's source counts a node without outputs as
pulled for its own sake). What a muted microphone's track hands over in Chrome was not tried: the
check dispatches the track's `mute` and `unmute` while the fake microphone plays on, which tries
what the page does on them, not what the browser sends meanwhile; the reader's handling of a muted
track's buffers is tested on made-up buffers only. Sound lost before the first dip or after
the last (up to about two seconds from either end) can't always be seen in the sound: the dips
can't see those stretches, the length is let be 0.4 s out, and a loss of a whole number of
0.26 s leaves no join on any tone there (each of the three tones has a whole number of cycles in
0.26 s); 260 ms taken from both channels there passed the check in 11 of 12 tries by the
independent check of (5). Only the page's own measure tells of such a loss. How long a
graph's sources hold the sound for a stopped page differs between machines (about three seconds
here, one to two seconds on the machine where the review of (4) ran), so the long meeting runs
until its loss is under 0.8 %, not for a set time. The splice finder finds joins in
sound, not in silence, and speech has sharp edges of its own (the 20 places in the whole JFK
clip, an old broadcast recording): what tells missing buffers is the grid, not the count.

**Marks.** (1) and (2) agent-run, 11 December 2026. The old fault under late timers was
agent-checked: a second AI session, reviewing the change, reproduced it through the page on the
code before the change, on the same machine, with its own script (the microphone alone 40.4 s for
50.1 s, on the same grid). (2) is also a browser check (`record_check.py`, section 5), and (3)
automated (thirteen tests, and the delivery tests in `test_streams.py`). (4) agent-run,
12 December 2026, by the agents that made the fixes, with their own scripts for the faults cut in.
The passing runs of the whole check were repeated on the three fixes together by a third AI
session, the one that merged them, with the results above, which makes those agent-checked; the
judgement's cases are automated (`test_tone_faults.py`, 26 of them, and the
new cases in `test_pcm_reader.py` and `test_streams.py`). (5) agent-run, 12 December 2026, by
the agent that made its fixes, with the independent check's script for the losses taken out in
the page (a fourth AI session's, which found the fault through the page on the code before them);
the pages' rules and the reader's case are automated (`test_loss_promise.py`, two tests, and a new
case in `test_pcm_reader.py`). (5) was agent-checked by a fifth AI session, which repeated it on
the same code with cases of its own on either side of the minute rule (480 and 540 ms taken at
10 s of 75 s, 450 ms at 8 s and at 72 s of 82 s, three pieces of 400 ms spread over 200 s, and
490 ms taken from the microphone alone on the track path) and ran the whole `record_check.py`
twice: wherever the page promised that the session would say how much was missing, the session
said so, and it never said less than the page. It found the page's live figure on a track about
0.1 s over what went missing (the reader holds a tenth of a second back before it hands any on),
which errs on the safe side. Not person-checked.

</details>

## Sound that isn't speech

**In short.** With its floor set by the recording's own speech, the notice came on for 38 to 69 % of
the time with music as loud as the speech, at every level, and for 2.6 % at most without music; a
fixed floor said nothing in a quiet recording until the music was louder than the speech. Data:
AMI's 16 meetings, 9.1 hours by the distant microphone and 3.5 by six headset mixes, with MUSAN's
music laid under them. Marks: agent-run, 14 December 2026; not agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** When music, a video or noise plays under a meeting, the live text's speech detector
takes less of the speech for speech, and the words said over it go missing. The Record page shows
a notice while most of the last minute was sound loud enough to compete with the speech that the
live text didn't take for speech: on above half of the minute, off again below 35 % (`NotSpeech`
in `desktop/audiocool_desktop/engines/live.py`, `notSpeech` in a stream's answer). "Loud enough"
is a floor on each 32 ms window's level: once 10 s of the stream have been taken for speech, the
mean power of that speech so far less 8 dB, and never under −55 dB of full scale; before that,
−45 dB. How often does the notice come on without music, where it shouldn't, and how much with
music under the speech, at any level a recording may have? And is a floor that goes by the
recording's own speech better than a fixed one?

**Data.** AMI's 16 test meetings (ES2004a-d, IS1009a-d, TS3003a-d, EN2002a-d), as the app
decodes them (16 kHz mono): the distant microphone (`Array1-01`, all 16, 9.1 hours) and the mix
of the headsets (the six that are there of ES2004 and IS1009, 3.5 hours), with AMI's manual word
times for where there is speech. MUSAN's music (`music/fma`): for each meeting and microphone its
own order of the tracks (106 of the 128 were used), each brought to one level as a player that
levels its tracks would, laid end to end from the meeting's first moment and scaled so that the
meeting's speech (its level over the reference's words) is 10, 5 or 0 dB above the music or 5 dB
under it. Each mix at three levels: as the meeting was recorded (the headset mixes' speech at −34
to −41 dB of full scale, the distant microphone's at −33 to −48), and with the meeting's speech
brought to −30 dB and to −50 dB first. The mixes are made as the tool runs; none is kept.

**Method.** `desktop/tools/not_speech_check.py` hears each mix as the live text hears a stream:
the app's `PhraseSession` with the Silero detector a stream has, fed a quarter of a second at a
time and taking each in at once, as the streams' thread does; it notes after each whether the
notice is on (no recognizer runs). It also measures how much of the reference's speech time the
live text's phrases kept. It was run at the three levels (`--speech-db -30`, `--speech-db -50`)
with the app's settings, and with the fixed floor alone (`--fixed`) to compare.

The settings were chosen beforehand, on the same meetings, from the detector's output for each
window of each mix at each of the three levels, kept from one pass (scripts of the agent's own,
outside the repository). First with a fixed floor: floors of −70 to −40 dB, stretches of 30, 60
and 90 s, the share counted over the whole stretch or over the part of it that was sound, a
window taken for speech when above the detector's bar or also when within a phrase, and shares of
0.5 and 0.6 to come on and 0.3 to 0.4 to go off. The part of the stretch that was sound, rather
than the part of the sound, keeps a quiet minute with a few noises in it from counting as all
noise; counting windows within a phrase as speech keeps the detector's dips in a phrase from
counting; a minute came and went about half as often as half a minute; and on above half is what
the notice's words ("most of the sound") need. −45 dB was the best fixed floor at the recorded
levels. Then a floor by the speech heard so far: its level as the mean power of the windows taken
for speech or as their median, a margin of 3 to 12 dB under it, 5, 10 or 20 s of speech before it
takes over from the fixed floor, and no lower bound or one of −60, −55 or −50 dB. The mean did
better than the median, which brought the notice on more without music (with the distant
microphone at −30 dB, 7.7 % of the time against 2.6 %, at a margin of 8 dB). A smaller margin
brought it on less without music and less with it (6 dB: at most 1.4 % without music, 35 to 43 %
with the headset mixes' music as loud as the speech; 10 dB: 5.3 % and 43 to 53 %); 8 dB is
between. Without a lower bound, or at −60 dB, the distant microphone at its recorded level had
the notice for 2.7 % of the time without music, against 1.0 % at −55 dB; at −50 dB a quiet
recording lost half its notices (the headset mixes at −50 dB, music as loud as the speech: on 26 %
of the time against 50 %). How much speech before the floor takes over (5, 10 or 20 s) made
little difference.

**Result.** The notice, of the time, with the floor by the speech (the app's) and with the fixed
floor of −45 dB alone, at each level; in brackets, the mixes it came on in at all:

| Microphone | Music under the speech | As recorded: by the speech | fixed | At −30 dB: by the speech | fixed | At −50 dB: by the speech | fixed |
|---|---|---|---|---|---|---|---|
| Headsets' mix | none | 0.5 % (3 of 6) | 0.6 % (3) | 0.0 % (0) | 0.0 % (0) | 0.0 % (0) | 0.0 % (0) |
| Headsets' mix | 10 dB under | 2.4 % (4) | 5.1 % (4) | 3.1 % (5) | 10.0 % (6) | 0.0 % (0) | 0.0 % (0) |
| Headsets' mix | 5 dB under | 11.1 % (6) | 13.3 % (6) | 12.4 % (6) | 19.1 % (6) | 12.7 % (5) | 0.0 % (0) |
| Headsets' mix | as loud | 37.7 % (6) | 39.5 % (6) | 38.3 % (6) | 41.8 % (6) | 47.8 % (6) | 0.0 % (0) |
| Headsets' mix | 5 dB over | 61.7 % (6) | 66.0 % (6) | 62.5 % (6) | 65.6 % (6) | 69.4 % (6) | 32.9 % (6) |
| Distant microphone | none | 1.0 % (4 of 16) | 0.1 % (2) | 2.6 % (13) | 8.9 % (14) | 0.4 % (2) | 0.0 % (0) |
| Distant microphone | 10 dB under | 8.1 % (14) | 1.7 % (4) | 8.9 % (16) | 16.5 % (16) | 4.4 % (11) | 0.0 % (0) |
| Distant microphone | 5 dB under | 35.9 % (16) | 5.5 % (8) | 19.8 % (16) | 26.6 % (16) | 38.5 % (16) | 0.0 % (0) |
| Distant microphone | as loud | 59.1 % (16) | 28.5 % (11) | 43.9 % (16) | 48.2 % (16) | 68.7 % (16) | 0.0 % (0) |
| Distant microphone | 5 dB over | 77.5 % (16) | 65.8 % (16) | 77.9 % (16) | 80.4 % (16) | 80.6 % (16) | 47.0 % (16) |

How much of the reference's speech time the live text's phrases kept, the same for both floors (it
is the detector's, not the notice's), at the three levels:

| Microphone | none | 10 dB under | 5 dB under | as loud | 5 dB over |
|---|---|---|---|---|---|
| Headsets' mix, as recorded / −30 dB / −50 dB | 95.7 / 96.1 / 92.7 % | 88.1 / 89.8 / 77.7 % | 78.5 / 80.5 / 63.3 % | 59.0 / 59.0 / 46.2 % | 37.7 / 36.6 / 28.7 % |
| Distant microphone, as recorded / −30 dB / −50 dB | 84.0 / 91.3 / 76.9 % | 68.7 / 85.5 / 56.2 % | 56.3 / 76.8 / 42.8 % | 41.4 / 56.2 / 27.9 % | 23.9 / 23.8 / 17.8 % |

So the floor by the speech is the app's. The fixed floor said nothing at all in a quiet recording
until the music was louder than the speech (at −50 dB, music as loud as the speech: never, while
the live text kept under half of the speech), and in a loud recording of a room through a distant
microphone it came on without music for 8.9 % of the time; the floor by the speech came on, with
music as loud as the speech, for 38 to 69 % of the time at every level, and without music for
2.6 % at most. With music 10 dB under, where the live text loses least, it came on for 0 to 9 %
of the time.

Without music, where it came on. In the headset mixes, only at their recorded level and only at
the start of IS1009b, c and d, as the first minute ended, for 18 to 21 s (their first 37 to 40 s
have sound and no words). In the distant microphone at its recorded level, in four meetings: at
the start of IS1009b and c (22 and 13 s); in ES2004a from 80 s on, three times, for 24 % of its
time; and in ES2004b once, from 826 s, for 50 s. At −30 dB in 13 of the 16, each from the end of
the first minute, for 14 to 86 s a meeting in all, but for 24 % of ES2004a's time and 15 % of
TS3003a's. At −50 dB in two: ES2004a, from 449 s, for 8 % of its time, and ES2004b once, from
832 s, for 43 s. In ES2004a and TS3003a the detector takes much of the distant speech for
something else.

With music from the start the notice can come on once a whole minute has been heard. In the
headset mixes at the recorded level and at −30 dB, and the distant microphone at −30 dB, the
median first came at 60 s; for the distant microphone at its recorded level it came later
unless the music was the louder (medians of 245 s with the music 10 dB under, 148 s with it 5 dB
under and 133 s with the two as loud; 60 s with the music 5 dB over). At −50 dB it came later
still (with music as loud as the speech, after a median of 234 s with either microphone), the
detector there finding less of the speech to go by.

**Caveats.** The settings were chosen on the same meetings they are reported on, and each run was
made once, with one order of the music for each meeting. The music is laid under the meeting's
sound, not played in a room or by a computer, and nothing of a real shared screen with all of a
computer's sound was recorded: how loud a music player is against a meeting app on a real
computer is not known here. The levels are made by scaling one recording, so they show what the
floor does with a recording's gain, not what another microphone or room would give; the detector
itself hears a recording differently at another level (the distant microphone's speech kept,
without music: 84 % as recorded, 91 % at −30 dB, 77 % at −50 dB). How much the music costs
depends on the music: an earlier run of the same kind on ES2004c and IS1009b alone, with another
order of the tracks, kept 73 to 82 % of the speech with the music as loud as the speech, against
59 % here over six headset mixes.

**Marks.** Agent-run, 14 December 2026: `desktop/tools/not_speech_check.py --audio … --ref … --music
…` as it is now, six runs: at the recorded level, with `--speech-db -30` and with `--speech-db -50`,
each with the app's settings and with `--fixed`. (The fixed floor at the recorded level and at
−30 dB had been run before, with the tool before the floor by the speech was added; run again with
`--fixed`, every figure came out the same.) The choice of settings by scripts of the agent's own,
outside the repository. The notice's arithmetic, its floor at different gains, the field in a
stream's answer and the page's words are automated (`desktop/tests/test_live.py`, `test_streams.py`,
`test_share_sound.py`). Not agent-checked, not person-checked. People's reference (AMI's word
times).

</details>

### What music costs the finished transcript, and taking it out first

**In short.** Music as loud as the speech took the finished transcript's word error from 7 and 8 %
to 42 and 43 %; a model run first to take the music out did better in one run of seven, so nothing
tried takes music out once it is in. Data: the headset mixes of IS1009b and ES2004c with MUSAN's
music. Marks: agent-run, 14 December 2026; not agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** The transcript made once a recording stops hears with a much lower bar for speech than
the live text. What does music under a meeting cost it, and does a model that separates voices from
music, run over the recording first, win the words back? And would another bar, or a detector that
starts afresh every so often, keep more of the speech for the live text?

**Data.** The headsets' mix of IS1009b (34 minutes) and ES2004c (39 minutes), with MUSAN's music
laid under them as above, in one order of the tracks for both (eight and nine tracks; six of each
have singing, by MUSAN's `ANNOTATIONS`). For the transcript: the music as loud as the speech, and
for IS1009b also 5 dB louder. For the detector: both meetings with the music 10, 5 and 0 dB under
the speech and 5 dB over it.

**Method.** The hybrid engine as the app runs it in `4c107eb` (Cohere Transcribe 2.0 + SE-DiCoW +
Nemotron 3 Diarization + Pandemonium), made by its registry spec, transcribed each recording by
itself on one RTX A5000 shared with other work, and its words were scored by the harness of
[Meetings, on the desktop](speech-recognition.md#meetings-on-the-desktop), unchanged. Three separation models were tried,
each run over the mix first (at 44.1 kHz, its result brought back to 16 kHz mono) and the engine
then given what it kept: Demucs 4.1.0's `htdemucs` (its "vocals"; trained on songs, where the voice
is the singer's), and the two models of [Dynamic Band
Splitting](https://github.com/JusperLee/Dynamic-Band-Splitting) trained on Divide and Remaster v2 to
tell a soundtrack's speech from its music and effects, `DBS-TIGER-DnR` and `DBS-BSRNN-DnR` (their
"speech"; 6 s windows every 3 s and 3 s windows every 1.5 s, as their cards say). None of the three
is part of the app or installed with it (Demucs's code is MIT-licensed and its authors call the
licence of its weights unclear; Dynamic Band Splitting's code and weights are Apache-2.0). For the
detector, the app's `PhraseFinder` was run over the detector's probabilities for each mix (no
recognizer), with the detector's memory kept for the whole recording, as the app keeps it, or
started afresh every 60, 30, 10 or 5 s, and with the bar at 0.5 (the app's), 0.35, 0.2, 0.1, 0.05
and 0.02; what it kept was compared with AMI's word times.

**Result.** Word error of the finished transcript (inserted, deleted and substituted words in
brackets):

| Meeting | Music | As it is | Demucs's voices first | DBS-TIGER's speech first | DBS-BSRNN's speech first |
|---|---|---|---|---|---|
| IS1009b | none | 6.77 % (1.88, 1.55, 3.34) | | 8.01 % (1.28, 3.44, 3.29) | |
| IS1009b | as loud as the speech | 42.06 % (17.34, 12.62, 12.10) | 43.16 % (21.24, 7.52, 14.41) | 50.17 % (25.08, 9.89, 15.21) | 53.02 % (26.29, 9.58, 17.15) |
| IS1009b | 5 dB louder | 60.36 % (22.93, 20.00, 17.44) | 59.36 % (25.04, 14.61, 19.71) | 61.00 % (22.50, 15.80, 22.69) | |
| ES2004c | none | 8.49 % (2.76, 1.62, 4.11) | | | |
| ES2004c | as loud as the speech | 43.18 % (5.69, 18.74, 18.75) | 54.96 % (27.37, 10.18, 17.41) | 49.79 % (18.57, 10.52, 20.70) | |

Music as loud as the speech took the transcript from 7 and 8 % to 42 and 43 %, and 5 dB louder to
60 %. Of the seven runs with a model first, one was better than the mix as it is, by one point, and
six were worse, by 1 to 12 points. Each lost fewer of the meeting's words (deletions fell by 3 to 9
points), and six of the seven wrote down more that are not the meeting's (insertions rose by 2 to 22
points; in the seventh the substitutions rose by 5). Which words those are was not looked into; six
of the tracks in each mix have singing, and a singer's words are a voice to a model that keeps
voices. On the meeting without music, `DBS-TIGER-DnR` cost 1.2 points. The engine told four voices
apart in each meeting without music; with the music, six and eight in IS1009b and four in ES2004c;
and seven or eight in every run with a model first over music (five in the one without music). So
nothing here takes music out of a recording once it is in it.

The live text's phrases kept, of the reference's speech time, with the music 10, 5 and 0 dB under
the speech and 5 dB over it: 88, 81, 73 and 57 % in ES2004c (95 % without music) and 97, 94, 82 and
74 % in IS1009b (99 %). A detector started afresh every 60 or 30 s kept within three points of that
either way, every 10 s up to five points less, and every 5 s up to seven less. A bar of 0.2 kept 84
and 90 % with the music as loud as the speech, against 73 and 82 % at 0.5, and took in 38 and 60 %
of the time in which nobody speaks, against 24 and 49 %. What a whole file is heard with (a stretch
from 0.02 until 2 s under 0.01, half a second kept on either side) kept 90 and 96 %, and 61 and 74 %
of the rest. The detector and its bar are left as they are: what a lower bar would add to the live
text under music is the music's words as much as the meeting's, and no recognizer was run here to
say which.

**Caveats.** Two meetings, one order of the music, each run once. The music is laid under the
meeting's sound at one level throughout, not played by a computer beside a meeting. Other separation
models exist; these three were the ones found with weights that can be had without asking.

**Marks.** Agent-run, 14 December 2026, with scripts of the agent's own, outside the repository.
People's reference. The two figures without music equal what the runs of [The hybrid, as the app
runs it](speech-recognition.md#the-hybrid-as-the-app-runs-it) gave for these two meetings (6.77 and 8.49 %, which that
section gives only pooled with four others), which checks the setup and nothing more. Not
agent-checked, not person-checked.

</details>

## A meeting's sound that is nothing at all

**In short.** The Record page said a shared sound was completely silent after 10 s, the tab's title
and a notification after 30 s, and said nothing of a tab silent between turns; the 10 s and the 30 s
are chosen, not measured. Data: nothing recorded; a silent share made in the page by
`meeting_check.py`. Marks: agent-run, 16 December 2026; automated; not agent-checked; not
person-checked.

<details><summary>The full entry</summary>

**Question.** A browser can give the Record page a track for the sound of what was shared whose
every sample is zero, and nothing fails: a window or the screen shared with the system's sound
brings what the computer's default output device plays, and a meeting app that plays through another
device (a headset, a conference phone) is not in it. Does the page say so, how soon, and does it
keep quiet where nothing is wrong: a microphone alone, a pause, a tab between people's turns?

**Data.** Nothing recorded. The share's sound is made in the page by the check
(`desktop/tools/meeting_check.py`): a track out of an audio graph, a tone while somebody in the
drawn meeting speaks and a gain of 0, so exact zeros, while nobody does. The tests give the page's
functions their levels directly.

**Method.** (1) The page's own functions, run in Node (`desktop/tests/test_share_sound.py`, nine
tests): the count of how long the meeting's channel has been nothing at all, from levels given every
40 ms as the capture gives them; what ends it (the quietest sample that is sent as other than 0);
the microphone talking beside it; a pause; a tab against a window or the screen; the words; the
title's mark beside the other notice's; and when the title and a notification say it. The same tests
were run against the page as it was before the change. (2) `meeting_check.py` in headless Chrome
159, muted, on Linux. In its step 9 a share said to be a window with all the computer's sound,
recorded alone, has nobody speaking: the check waits for the warning in the recorder's strip, sees
that the tab's title and the notifications (a stand-in for the browser's) don't say it yet, waits
for those, and then has somebody speak. In its step 3, a tab recorded beside the microphone, the
meeting has had sound and then has none while the person recording speaks, for some 20 s: the check
sees that nothing is said. The check was run seven times while the change was made: three times on
the code as committed, and four on earlier states of it, all before the rule for a tab and so
without the look at step 3's silence (two of them also before the title's warning was kept to a
window or the screen). As a control, the check as it was before the change was run three times on
the code before it. (3) Which sound a browser's system audio is was read in Chromium's source (its
main branch on 16 December 2026), not measured: `media/audio/audio_device_description.h` (the
loopback device, "capturing audio currently being played on the default playback device"),
`chrome/browser/media/webrtc/desktop_capture_devices_util.cc` (which gives that device to a screen,
and to a window where the page didn't ask for the window's own sound) and
`media/audio/win/audio_low_latency_input_win.cc` (which opens Windows' default render endpoint for
it, as a loopback).

**Result.** (1) The nine pass; against the page as it was, all nine fail. The desktop's fast suite:
1335 passed. (2) In all seven runs, in step 9, the strip said *The meeting's sound has been
completely silent for 10 s* when first seen, and neither the title nor a notification did then; the
title's mark and one notification, silent and under a tag of its own, came with the words *for 30 s*
(*31 s* in two runs); and all three went once the share had a tone again. The three runs on the code
as committed: 112 checks each, all of them right, step 3's among them: nothing was said of the tab.
Of the four earlier runs, two had all 111 right, and two failed one check of step 3 that is not
about the sound: the first speaker's tile was read as marked from 11.0 to 11.5 s of the recording,
where she spoke from 0 to 11 s. The three control runs passed (107 checks each); the same check
failed in the same way in a run of 11 December 2026 on that day's code, and the change touches
neither the picture that is sent nor how it is read. That makes it likely an older fault of the
check's timing, not shown to be one: three controls can't rule the change out.

**Caveats.** Nothing here was done on a Windows computer. The silent share is a stand-in, and that a
window or the screen comes as exact zeros there while the meeting plays through another device is
read from the source, not recorded; Edge's source was not read. The 10 s and the 30 s are chosen,
not measured: how long a meeting app's sound is nothing at all while a meeting runs (between turns,
or with everybody muted), and so how often the warning comes where nothing is wrong, has not been
measured on open data. A tab is warned of only until its first sound for that reason; a window or
the screen at any time.

**Marks.** Agent-run, 16 December 2026, by the agent that wrote the change. The page's rules and
words are automated (`test_share_sound.py`). No reference: what a page said, and when. Not
agent-checked, not person-checked.

</details>
