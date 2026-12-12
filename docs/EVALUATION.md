# How AudioCool was tested

This page is the record of what was tried, on what data, how it was scored, what came of it,
and who or what checked it. It covers the phone app and AudioCool Desktop.

Every figure here was measured on data anyone can download. Nothing on this page, or anywhere
else in this repository, is a measurement of a private recording. Where a choice in the apps
has no measurement on open data behind it, the page says so
([What is not measured](#what-is-not-measured)) and gives no number.

- [Who did the testing, and who checked it](#who-did-the-testing-and-who-checked-it)
- [The data](#the-data)
- [Speech recognition](#speech-recognition)
- [Who said what](#who-said-what)
- [Known voices](#known-voices)
- [Summaries, and names read from a screen](#summaries-and-names-read-from-a-screen)
- [Slides from a screen video](#slides-from-a-screen-video)
- [Words on slides](#words-on-slides)
- [Microsoft Teams' layout on a meeting's screen](#microsoft-teams-layout-on-a-meetings-screen)
- [Every sample from the Record page](#every-sample-from-the-record-page)
- [Automated tests](#automated-tests)
- [What is not measured](#what-is-not-measured)

## Who did the testing, and who checked it

Nearly all of the code, the tests and the experiments in this repository were written and run
by AI coding agents (Anthropic's Claude, in Claude Code) at the maintainer's direction: 69 of
the 70 commits up to `3755514` (10 December 2026) name one as co-author, and the commits after
it no longer carry that line. A person decided what to build and
what to measure, chose among the options the agents laid out, used the apps on a phone and in
a browser, and said what was wrong. So that a reader knows what stands behind a figure, each
result below carries one or more of these marks:

| Mark | What it means |
|---|---|
| **Automated** | A test in a suite. It runs on every change and passes or fails by itself. |
| **Agent-run** | An experiment whose scripts an AI agent wrote and ran. The figures are the scripts' output, as the agent reported them. |
| **Agent-checked** | A second AI session, or a second method inside the same run, reproduced or cross-checked the figure. The result says which. |
| **Person-checked** | A person re-derived the figure, looked through its inputs and outputs, or listened. The result says what was checked. |
| **People's reference** | The answers the result is scored against were written by people: the corpus's own transcripts and annotations. |

No figure on this page is person-checked. The references are people's work (the corpora's
annotators); the scoring, the runs and the reading of the results are the agents'. No check
by hand of any figure is on record, and neither is a line-by-line review of the code by a
person: the maintainer's review was of behaviour, in the running apps. A figure that a person
checks later gets the mark, with what was checked.

The code was reviewed once as a whole, in December 2026, by a team of AI agents: one read each
part, and a second had to confirm a finding before it was kept.

## The data

| Data | What it is | Licence | Used for |
|---|---|---|---|
| [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/) | Recorded meetings of three or four people in one room, with a word-level transcript of each speaker. The 16 meetings of its test partition were used (ES2004a-d, IS1009a-d, TS3003a-d, EN2002a-d): one distant microphone (`Array1-01`), the mix of the headset microphones, and the manual annotations, version 1.6.2. | CC BY 4.0 | Speech recognition in meetings, who said what, known voices |
| [TED-LIUM 3](https://www.openslr.org/51/), as [`distil-whisper/tedlium-long-form`](https://huggingface.co/datasets/distil-whisper/tedlium-long-form) | Whole TED talks with their transcripts. Three talks of the test split were used (59.8 minutes). | CC BY-NC-ND 3.0 | Speech recognition of one speaker, speed |
| [LibriSpeech](https://www.openslr.org/12/) | Read speech, one utterance a file. 21 utterances were joined with pauses between them. | CC BY 4.0 | Word timing |
| `desktop/tests/data/jfk.m4a` | Eleven seconds of a speech by John F. Kennedy. | Public domain | Live text, and the one test that runs a real model |
| Made by the tests | Tones for voices, meetings drawn frame by frame, invented meetings and their transcripts. | Part of this repository | The automated tests |
| [A Wikimedia community call](https://commons.wikimedia.org/wiki/File:August_2024_Future_Audiences_office_hours.webm), on Wikimedia Commons | A video call's own recording, 58 minutes, with slides and a live demo shared. | CC BY-SA 4.0 | Slides from a screen video (looked at, not scored) |
| Made by `desktop/tools/slides_check.py` | Meetings drawn frame by frame with an invented deck shared in them (`desktop/tests/drawn_meetings.py`), in several layouts and with the hard cases of sharing. | Part of this repository | Slides from a screen video |

None of the corpora is in this repository. AMI's audio and annotations come from the corpus's
own site, and `desktop/tools/benchmark.py` fetches the TED talks it needs.

## Speech recognition

### Meetings, on the desktop

**Question.** Which way of transcribing has the lowest word error on a meeting recorded by one
distant microphone, whatever it costs in time.

**Data.** AMI. Settings were chosen on four meetings (ES2004a, IS1009a, TS3003a, EN2002a;
14,722 reference words) and the figures reported on the other twelve (72,857 words), which no
setting was tuned on. For six of the twelve (ES2004b-d, IS1009b-d; 34,201 words) the headset
mix was scored as well, to show what a microphone near each speaker gives.

**Scoring**, the same for every system:

- The reference is AMI's manual transcript, a stream of words for each speaker, without
  punctuation or truncated words.
- Both sides go through Whisper's English normalizer (case, punctuation, contractions, numbers,
  British and American spellings). Hesitations, non-lexical backchannels and written-out
  laughter are then dropped on both sides.
- Every word of every speaker counts, those said while somebody else was talking included. A
  word of the transcript may match a word of any speaker within 5 s of it, keeping each
  speaker's own word order; the alignment is the exact minimum over all the ways the speakers
  can be interleaved (MeetEval's time-constrained MIMO word error rate, with a single output
  stream).
- A set's figure is pooled: all errors over all reference words.

Because every overlapped word counts, these figures are far above the AMI numbers of
leaderboards, which score one utterance at a time. They compare with each other and with
nothing else.

**Results**, word error on the twelve held-out meetings (lower is better):

| System | Distant microphone | Headset mix (six meetings) | In the app |
|---|---|---|---|
| Pandemonium + Nemotron 3 Diarization | 14.80 % | 9.66 % | the optional speaker-by-speaker engine |
| the same, when a word given to the wrong speaker is an error too | 17.31 % | 10.41 % | |
| A vote among three runs (Qwen3-ASR, Qwen3-ASR in 30 s chunks, Parakeet) | 18.69 % | not run | not adopted: 0.66 points for three times the work |
| Qwen3-ASR 1.7B, with a glossary made from each meeting's reference | 19.10 % | not run | the glossary setting |
| Qwen3-ASR 1.7B, with the speech detection and chunking the app has now | 19.35 % | 11.05 % | the default |
| Qwen3-ASR 1.7B, as the app was before that change | 20.03 % | 11.41 % | replaced |
| Parakeet TDT 0.6B v3, now / before | 20.54 % / 21.40 % | 13.45 % / 14.41 % | offered: faster, with its own word timing |
| faster-whisper large-v3 (beam 5, no conditioning on earlier text, no speech filter) | 25.71 % | 17.20 % | not adopted |

**Statistics.** The change to speech detection and chunking lowered Qwen3-ASR's error by 0.68
points on the distant microphone, with a 95 % bootstrap interval over the meetings of 0.25 to
1.25; it was lower on 10 of the 12. No interval was computed for the other differences, and
every system was run once.

**Where the errors are**, for the default and for the speaker-by-speaker engine:

| | Qwen3-ASR, distant | Pandemonium, distant | Qwen3-ASR, headset | Pandemonium, headset |
|---|---|---|---|---|
| Words said alone (75 % of the words on the distant microphone, 81 % on the headsets) | 10.5 % | 10.8 % | 4.8 % | 7.5 % |
| Words said while somebody else was talking | 44.6 % | 26.4 % | 37.2 % | 18.6 % |

More than half of the default's error is words said under another voice, which a recognizer
that writes one stream of words can't write down. On the same six meetings Qwen3-ASR scored
14.4 % from the distant microphone and 11.05 % from the headsets. Short turns such as "yeah"
and "okay" are 2 % of the words and cost about 1.3 points.

**Tried on the four development meetings only** (word error; the app before the change scored
27.76 % there and after it 26.19 %): Pandemonium 19.87 %, NVIDIA's multitalker Parakeet
21.78 %, Musci-ASR-qwen-1019 (a fine-tune of Qwen3-ASR) 30.46 %, faster-whisper large-v3
30.86 % (35.26 % when conditioned on its earlier text), Granite Speech 5.0 2B 32.01 %.

**What didn't help**, on the development meetings unless said otherwise: a stricter speech
detector (32.0 % against 27.8 %); a beam of four (27.56 % against 27.76 %); a repetition
penalty, and letting the model detect the language (slightly worse); overlap between chunks
(no gain); summing two of the array's microphones (28.4 to 28.7 % against 27.8 to 28.2 % for
one); and the detector's exit threshold fixed alone (20.01 % against 20.03 % on the twelve).

**The glossary.** With a glossary made from each meeting's reference, the share of its terms
that Qwen3-ASR wrote rose from 73 % to 85 %, and the terms written where nobody said them from
9 to 24 in 7.5 hours of audio.

**Caveats.** One corpus, in one kind of room. AMI's training meetings are among the training
data of Pandemonium, of the multitalker Parakeet and of Granite Speech, so AMI flatters them.
The glossaries were made from the references, which is the most a glossary can know.

**Marks.** Agent-run, 6 December 2026, on one RTX A5000. People's reference. Agent-checked in
two ways: every figure has a second score by a method that uses no word times (a plain edit
distance against all speakers' words merged in time order), and the app's code with the change
applied passed its tests and reproduced its figures before the change was committed. Not
person-checked. The scripts and each run's output are kept outside this repository, so the run
can't yet be repeated from the repository alone.

### One speaker, on the desktop

Three TED talks of TED-LIUM's long-form test set, re-encoded the way the phone records. Over
all three, Qwen3-ASR 1.7B made 4.50 % word errors (2.35 % with Whisper's normalizer on both
sides) at 94 times real time on a laptop's RTX 5090, and Parakeet TDT 0.6B v3 5.51 % (2.77 %)
at 424 times. The table for each talk, the hardware and the CPU figures are in
[desktop/README.md](../desktop/README.md#measured-speed-and-accuracy).

These figures are from before the fix to the speech detector of October 2026 and have not
been taken again since.

**Marks.** Agent-run, by October 2026. People's reference. Not agent-checked, not
person-checked. Repeatable: `./run.sh benchmark --rows 0 1 2` in `desktop/`.

### Word timing

Against 21 LibriSpeech utterances joined with pauses, the first word of an utterance starts
within a median of 20 ms of where the speech starts, and the last ends within 42 ms (Qwen3's
aligner) or 21 ms (Parakeet) of where it stops; nine in ten are within 0.4 s. With chunks of
60 s the share of AMI words more than a second off rose from 2.8 % to 3.5 %.

**Marks.** Agent-run. Not agent-checked, not person-checked. Which utterances were used was
not kept, and the script is not in the repository.

### On the phone

The phone's recognizer (Parakeet, through sherpa-onnx) was scored through the app's whole
pipeline: a TED talk as it is and played into simulated rooms, a synthetic lecture, and 63
minutes of AMI by table microphone (28.3 % word error) and by headset (10.5 %). The table is in
[DEVELOPMENT.md](DEVELOPMENT.md#transcription-accuracy).

**Marks.** Agent-run, by October 2026, with `ModelBenchmarkHostTest`, which is in the
repository and runs when it is given the models and a test set. People's reference. Not
agent-checked, not person-checked. Which talk and which AMI meetings were used, and how the
rooms were simulated, were not kept.

### Live text

How far the live text runs behind was measured on a CPU only, with the JFK clip sent at the
speed it was recorded: a median of 1.0 s and 1.8 s at worst. It has not been measured with
Qwen3-ASR on a GPU. The figures are in
[desktop/README.md](../desktop/README.md#models).

**Marks.** Agent-run. Repeatable: `desktop/tools/live_lag.py`. Not person-checked.

## Who said what

### On the phone

`DiarizationBenchHostTest` ran the phone's speaker models over three AMI meetings of about seven
minutes each, built from the test set's utterances of EN2002a-c laid end to end, once from the
headsets and once from the distant microphone. Four voiceprint models were compared, and the
app's way of joining clusters gave 22 % diarization error from the headsets and 42 % from the
distant microphone. The details are in
[DEVELOPMENT.md](DEVELOPMENT.md#who-said-what-accuracy).

**Marks.** Agent-run, October 2026; the test is in the repository. People's reference. Not
agent-checked, not person-checked.

### Three ways of telling voices apart, on the desktop

| Pipeline | Diarization error |
|---|---|
| The phone's pipeline, ported to Python | 33.1 % |
| Speech cut at pauses and at pyannote's changes of speaker, TitaNet-large voiceprints, the number of voices found by itself | 32.5 % |
| Nemotron 3 Diarization, offline | 31.8 % |

**Data.** Three AMI meetings by the distant microphone (IS1009a, ES2004a, TS3003a; 57 minutes).
No collar, overlapped speech counted.

The totals hide the difference. Nemotron confused speakers in 1.2 % of the speech where the
other two did in about 11 %, but it missed 28.5 % of the speech; neither matching the level of
the audio nor lower thresholds changed that. It needs no count of speakers and no thresholds
set by hand, which is why it is the desktop's speaker engine. In the speech-recognition run
above, the same diarizer with Pandemonium gave a speaker-attributed word error of 17.31 %.

**Marks.** Agent-run, 5 December 2026. People's reference. Not agent-checked, not
person-checked. The error was computed by the agent's own code, checked on made-up cases only,
and not by a standard scorer; three meetings are thin evidence; the scripts are not in the
repository.

## Known voices

**Question.** Whether a voice remembered from one meeting is known again in another, and by
which model.

**Data.** The 16 AMI meetings, in their four groups of four meetings with the same people, by
the distant microphone, cut at the reference's turns. A print is made from 60 s of a person's
speech in one meeting unless said otherwise, and each stretch of a single speaker in another
meeting is given to whoever of the group's people it is most like: 9,983 trials. For the last
two columns a voice is 30 s of one person's speech (1,107 voices), and somebody who is not in
the library should stay unnamed.

| Model, and where the print is from | Stretches given to the right person | Turns under 1.5 s | 1.5 to 3 s | 3 to 6 s | Equal error rate with unknown voices | At 0.60, voices of 30 s: wrongly named / wrongly refused |
|---|---|---|---|---|---|---|
| ERes2Net (3D-Speaker, English), another meeting | 95.8 % | 88.6 % | 97.7 % | 99.7 % | 13.0 % | 0 % / 0 % |
| the same, earlier in the same meeting | 95.6 % | 88.1 % | 97.9 % | 99.6 % | 14.1 % | 0 % / 0 % |
| the same, a print of 10 s | 94.1 % | 85.3 % | 96.2 % | 98.8 % | 15.7 % | 0 % / 9.5 % |
| the same, a print of 30 s | 95.8 % | 88.6 % | 97.8 % | 99.7 % | 13.3 % | 0 % / 0.1 % |
| the same, prints from three other meetings | 96.9 % | 90.8 % | 98.9 % | 99.8 % | 9.2 % | 0 % / 0 % |
| WeSpeaker ResNet34 (see below), another meeting | 95.7 % | 87.9 % | 98.0 % | 99.8 % | 12.3 % | 0 % / 0 % |
| TitaNet-large, another meeting | 93.8 % | 84.5 % | 95.7 % | 99.1 % | 19.0 % | 5.2 % / 0.6 % |

Turns of six seconds or more went to the right person 99.6 to 100 % of the time in every row.
A print made from the headsets named 95.6 % of the distant microphone's stretches (ERes2Net).
With ERes2Net and 30 s of speech, a person's own print was at least 0.77 alike in 95 of 100
cases and an unknown voice's best match at most 0.47 in 95 of 100, 0.55 at the most.

**What follows from it.** ERes2Net, which the phone already used, is kept on both. A voice is
named only on 30 s or more of its speech taken together, never turn by turn: single turns under
1.5 s go wrong more than one time in ten.

**Two things found on the way.** sherpa-onnx 2.0.3 mean-normalizes a model's features only
when the model's metadata asks for it, and the WeSpeaker files don't ask, which made them look
useless; with that one field corrected ResNet34 is level with ERes2Net, and that corrected file
is what the table scores. The English CAM++ models stayed at chance, for a reason that was not
found.

**Caveats.** Each AMI group shares one room and its microphones, so this is the same setting
twice, not a new one. The turns were the reference's; the app's own diarized voices are less
pure. The rule the app applies today is stricter than the one in the table (0.70 and a lead of
0.10, and more than half of a voice's ten-second pieces at 0.60 or more), and that rule has not
been measured on open data.

**Marks.** Agent-run, 5 December 2026. People's reference. Not agent-checked, not
person-checked. The scripts are not in the repository.

An earlier comparison of four models on the phone is in
[DEVELOPMENT.md](DEVELOPMENT.md#who-said-what-accuracy).

## Summaries, and names read from a screen

Neither has been measured on open data.

- **Summaries.** The phone writes them with Gemma 4 E2B and the desktop with Gemma 4 26B. How
  often a summary's action items, decisions and owners are right has not been measured for
  either on data that can be published. What the automated tests cover is the code around the
  model: with an invented meeting and a stand-in for the model they check that a quote which
  isn't in the transcript, an owner who didn't say the words and a time that doesn't exist are
  caught. AMI's annotations of the same 16 meetings include the decisions and the actions each
  meeting came to, which is the open data this could be scored against.
- **Names read from a recorded meeting's screen.** The tests draw a meeting frame by frame,
  with its tiles, name labels and speaking marks, and check that they are found and read. No
  real capture has been scored in public, and there is no open corpus of such captures that
  this project knows of.

## Slides from a screen video

**Question.** Whether the desktop's slide finder (`desktop/audiocool_desktop/slides.py`) finds
what was shared in a recorded meeting's screen: each slide that stayed up three seconds or more,
when it was up, where on the screen it was, and when it was shown again; and nothing in a
meeting where nothing was shared.

**Data.** Meetings drawn frame by frame by `desktop/tools/slides_check.py`
(`desktop/tests/drawn_meetings.py`): a meeting app's window with a toolbar and a clock, tiles
that are drawn cameras (a head that moves, and noise), a camera on a nearly still room, still
initials and a still logo, and an invented deck fitted beside them with bars, as the apps show
it. Ten kinds, each varied by a seed: tiles in a strip, tiles in a column, a light deck, a dark
deck beside grey bars nearly as dark, a slide held while the layout changes round it (strip,
column, a side panel), sharing that starts and stops, quick flips through slides (half a second
to two seconds each), a page scrolled by turns, a deck recorded with no meeting app, and a grid
of tiles with nothing shared. One slide in ten has a pointer moving over it, one in seven builds
line by line, one in ten has a pop-up over a corner, one in ten a video playing in a quarter of
it, and some earlier slides are shown again. Every meeting is encoded as the desktop keeps a
recording's screen (two frames a second, H.264, `screen._write`).

Two sets were scored: seeds 1 to 3 at 960 x 540, the meetings looked at while the finder was
written, and seeds 11 to 13 at 1280 x 720, which were first run when the finder was thought
done. That first run showed two faults (after the sharing stopped, a tile of the grid was taken
for the shared content; a slide that came back after a video was not linked to its first
showing), the first was fixed, and the figures below are from the run after the fix. So both
sets have been tuned on.

**Scoring.** A slide shown (once, however the layout changed round it while it was up) is
*found* when entries cover at least half of the time it was up, and *missed* otherwise. An entry
that covers no slide that counts (nothing shared, a slide flipped past) is *made up*; a picture
taken while a page rested between scrolls is counted apart. A slide shown once that came out as
two entries not linked by `again` is *split*. For each found slide: how far its start and end are
from the drawing's (seconds), and how its box compares with where the slide was drawn at the
moment of its picture (intersection over union, and the largest distance of a side in pixels).
For each slide shown a second time: whether its entry's `again` points at the first.

**Results.** Seeds 1 to 3, at 960 x 540:

| Kind | Minutes | Slides shown | Found | Missed | Made up | Split | Start off, median / 90th (s) | End off, median / 90th (s) | Box IoU, mean / least | Side off, most (px) | Shown again, linked |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Tiles in a strip | 11.5 | 32 | 32 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | 2 of 2 |
| Tiles in a column | 11.5 | 32 | 32 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 0.999 / 0.999 | 1 | 2 of 2 |
| Light deck | 11.5 | 32 | 32 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | 2 of 2 |
| Dark deck, dark bars | 11.5 | 32 | 32 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 0.999 / 0.999 | 1 | 2 of 2 |
| Layout changes | 8.5 | 23 | 23 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | 2 of 2 |
| Sharing starts and stops | 12.5 | 23 | 23 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | 2 of 2 |
| Quick flips | 8.9 | 24 | 24 | 0 | 0 | 0 | 0.0 / 1.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | none shown again |
| A page scrolled | 11.2 | 13 | 13 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | 1 of 1 |
| A deck, no meeting app | 11.5 | 32 | 32 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | 2 of 2 |
| A grid, nothing shared | 9.0 | 0 | | | 0 | | | | | | |

Seeds 11 to 13, at 1280 x 720:

| Kind | Minutes | Slides shown | Found | Missed | Made up | Split | Start off, median / 90th (s) | End off, median / 90th (s) | Box IoU, mean / least | Side off, most (px) | Shown again, linked |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Tiles in a strip | 12.6 | 36 | 36 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | 5 of 6 |
| Tiles in a column | 12.6 | 36 | 36 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | 5 of 6 |
| Light deck | 12.6 | 36 | 36 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | 5 of 6 |
| Dark deck, dark bars | 12.6 | 36 | 36 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 0.999 / 0.999 | 1 | 5 of 6 |
| Layout changes | 10.6 | 22 | 22 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | 2 of 2 |
| Sharing starts and stops | 15.0 | 23 | 23 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | 2 of 2 |
| Quick flips | 12.8 | 29 | 29 | 0 | 0 | 0 | 0.0 / 1.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | 5 of 5 |
| A page scrolled | 12.2 | 13 | 13 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | 1 of 1 |
| A deck, no meeting app | 12.6 | 36 | 36 | 0 | 0 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 1.000 / 1.000 | 0 | 5 of 6 |
| A grid, nothing shared | 9.0 | 0 | | | 0 | | | | | | |

The slide shown again and not linked is the same one in each of the five kinds (the meetings
share their sequence of slides): its first showing had a video playing in it and its second
didn't, so their pictures differ. A page scrolled by turns for 6 minutes in each set gave 5 and
3 pictures, each from a rest between scrolls.

Speed was measured on one machine only, an AMD Ryzen 5 220 (CPU only, under WSL) that other jobs
were using at the same time: the finder, which goes through the copy twice, took 0.4 to 0.9 s a
minute of meeting in the runs above (0.2 to 0.4 s before it looked for Teams' gallery as well as
Google Meet's grid, on a less busy day), and 0.8 to 1.0 s at 960 x 540 when a reviewer ran the
earlier version on that machine under other load. How fast it is elsewhere has not been
measured.

**One public recording, looked at.** Wikimedia Commons has a recorded community call with
slides and a live demo shared in it, under CC BY-SA 4.0:
[August 2024 Future Audiences office hours](https://commons.wikimedia.org/wiki/File:August_2024_Future_Audiences_office_hours.webm)
(58 min 35 s, 1440 x 810, AV1; the copy fetched on 9 December 2026 has SHA-256
`feddbafe0e575e56027b5da2bee0c913987defd50cc9a4d20070a3b817e4c393`). It is a video call's own
recording, which shows either the shared screen or the speaker's camera, full frame, and no
meeting window, so the finder took it for a recording with no meeting in it and the whole
picture for what is shared (the default). Making the kept copy took 158 s and the finder 35 to
40 s, on the machine above, on one day. It gave 24 entries. Looking at a contact sheet of their
pictures, 21 are shared content (the agenda and nine other slides, and eleven pages of the browser demo),
and 3 are not: two pictures of a speaker's camera and one of the name card of a participant
whose camera was off, each from a stretch with nothing shared in which the picture held still
for eight seconds or more. The recording has no reference of what was shared when, so slides
missed and the accuracy of the times were not counted.

**What follows from it.** On the drawings, the finder does what it was built to do, layout
changes, builds, pop-ups, videos in slides and flips included. The public recording shows a
weakness the drawings don't: in a recording that is not a meeting window, a camera's picture
that holds still is taken for a slide.

**Caveats.** The meetings are drawings, made by the same agent that wrote the finder, and say
nothing of how it does on a real meeting: real apps draw their windows differently, real
cameras behave differently, and real decks are not these. No real meeting recording has been
scored in public against a reference. The finder's thresholds (how much change is a change, how
long a slide must hold, what counts as a camera, a pop-up, a build) were chosen with private
recordings in view; they have not been measured on open data. The speeds are of one machine,
with other jobs running on it.

**Marks.** Agent-run, 9 December 2026. The reference for the drawn meetings is the drawing's
own record of what it drew, not people's. The reading of the public recording is the same
agent's look at its own output: not agent-checked, not person-checked. The tool is in the
repository: `desktop/tools/slides_check.py --seeds 3 --size 960x540` and
`--seeds 3 --first-seed 11 --size 1280x720`.

## Words on slides

**Question.** Of the words on a slide cut from a meeting's screen video, how many
`slidetext.read` gives back, in what order, and how long it takes on a processor.

**Data.** Slides drawn by `desktop/tools/slide_text.py`: 36 of them, six layouts (a title
slide, bullets, two columns with the second in a box of smaller letters, a table, a diagram of
labelled boxes with arrows, a page of small print), each on a dark and a light background and
each at 960 x 540, 1366 x 768 and 1920 x 1080, in DejaVu Sans, DejaVu Serif, Liberation Sans and
Liberation Serif. Titles are large; the label above a title, the footer and a diagram's
descriptions small (at 960 x 540 the small print is about 7 pixels high). Some slides carry a
picture with no words in it. They hold 3,269 words in 504 lines, drawn at random from a list of
ordinary words, with numbers, percentages, years, sums of money and made-up abbreviations
among them. The slides are part of the tool, so of this repository.

These are drawn slides, not real ones: plain fonts, level text, plain or gently shaded
backgrounds and layouts of the tool's own making. Real slides have photos, charts,
screenshots, logos, other fonts and coloured letters on coloured shapes, and will be read less
well than this.

**Method.** Each slide was read twice: as drawn, and as the app sees it, out of the kept copy of
a screen video. For the second, the slides were written as frames of a video by `screen.py`'s
own writer (H.264 at CRF 26, two frames a second, each slide held three seconds) and cut out
of the middle of their stretch with `screenread.crop`, a JPEG at quality 80, as the server
keeps a slide. The reader was the app's own, PP-OCRv5's mobile detector and PP-OCRv6's small
recognizer at their pinned revisions, on four threads. A word counts as read when the text
read has it, as drawn (case and punctuation included), as many times; characters are the edit
distance from each line drawn to the line read that is nearest it; a line is in order when the
line drawn before it, if read, comes before it in the text read. Times are of `slidetext.read`
alone, the models loaded, on a laptop's AMD Ryzen 5 220, while other work ran on the same
machine.

| Read | Words read | Of the words read, drawn | Character errors | Lines in order | Slides wholly in order | Seconds a slide, median (most) |
|---|---|---|---|---|---|---|
| As drawn | 95.4 % (3,118 of 3,269) | 95.3 % | 0.91 % | 98.7 % (460 of 466) | 30 of 36 | 2.0 (4.5) |
| Out of the video copy | 91.9 % (3,003 of 3,269) | 91.7 % | 2.22 % | 98.9 % (462 of 467) | 31 of 36 | 2.0 (4.0) |

By size, out of the copy: 76.2 % of the words at 960 x 540 (818 of 1,074), 99.2 % at
1366 x 768 (1,067 of 1,076) and 99.9 % at 1920 x 1080 (1,118 of 1,119); as drawn, 87.0 %,
99.1 % and 99.9 %. Nearly all the words lost are in the smallest letters of the smallest
slides, the page of small print and a diagram's descriptions at 960 x 540, and most of them
are one letter off ("leam" for "learn"). The lines out of order are mostly a diagram's
caption, which reaches under the first column of boxes only and is read after that column
rather than after all of them. Dark and light slides were read about as well: out of the
copy, 94.7 % and 89.2 % of the words, the light ones losing more of the small grey print.

A slide whose longer side is under 1,000 pixels is enlarged twice before its lines are looked
for. On the 12 drawn slides at 960 x 540, out of the copy, 73.7 % of the words were read
without that, 76.2 % with it and 75.2 % enlarged three times, at a median of 1.0, 2.3 and 5.8
seconds a slide. On the 12 at 1366 x 768, enlarging gained nothing (99.2 % of the words as
they are, 99.0 % enlarged twice) and took four times as long.

A line is kept when the recognizer is at least 0.7 sure of it. On the 36 slides out of the copy,
0.5, 0.6 and 0.7 kept the same words; 0.8 would have lost 1.1 % of them (90.8 % read) for
fewer wrong ones. What 0.7 leaves out on real slides, garbled readings of the tiny print in a
screenshot or a map, has not been measured on open data.

**Marks.** Agent-run, December 2026, with `desktop/tools/slide_text.py`, which repeats it (the
figures move a little with the fonts a machine has and with how busy it is). The comparison of
enlargements read the same tool's pictures with a short script that is not in the repository.
The reference is the text the tool drew, exactly. Not agent-checked, not person-checked.

**Not measured on open data.** How well real slides are read. Some of the reading-order rules
were shaped by looking at the slides of a private recording as well as the drawn ones; nothing
measured on those is recorded here. No open set of real slide pictures with their text written
out by people was found that could be fetched and scored quickly: the candidates seen carry
text read by another OCR program, or none. The correction of a capital I read as a lower-case l
("Al" for "AI", "APls" for "APIs") was made for what a private recording's slides showed; the
drawn slides have no such words, so how often it is right, and how often it changes a word it
should not, has not been measured on open data. The automated tests pin the words it changes
and a list of words it must leave alone.

## Microsoft Teams' layout on a meeting's screen

**Question.** Whether the desktop's Teams detector (`Teams` in
`desktop/audiocool_desktop/screenread.py`) finds the participants' tiles of a Teams window and
the one marked as speaking, whether a recording is read with the layout it shows (Teams, Google
Meet, or none), and whether names that Teams writes "Last, First" or cuts short end up as one
name each.

**Data.** Frames drawn by the tests (`desktop/tests/teams_frames.py`): a toolbar, tiles with a
thin border on a dark grey panel, circles with initials or a flat "camera", names in a dark pill
at the bottom left, a lavender outline round the speaker's tile, and a slide with a row of
outlined boxes on it. Three views: the strip under the toolbar while a slide is shared, the
column of tiles beside what is shared, and the gallery when nothing is. Google Meet grids drawn
by `standins.meeting_frame`, slides shown by themselves, noise. Invented names. Part of this
repository.

**Method.** `desktop/tests/test_teams.py`, fourteen tests: the tiles of each view found within 4
pixels of where they were drawn, with the right one marked and the label strip at the bottom
left; the toolbar's buttons and the slide's boxes not taken for tiles; no Teams tiles in a Meet
grid, and neither detector seeing a meeting in a slide or in noise; 24-frame videos, encoded as
H.264, chosen as Teams (strip and gallery), Google Meet, and nothing (slides); of two layouts
seen, the one seen in more frames chosen; a Meet recording read the same after a Teams one;
labels with the microphone's icon read by the stand-in reader; "Hopper, Grace" and "Hopper,
Gr..." brought to "Grace Hopper", a label only ever cut kept as "A… Turing", two people of one
surname kept two; one dot after a letter taken for an initial, not a cut ("Ada L."), and a tag
after a name kept after it; a cut name completed by the resolver only when one whole name in the
session fits it; a dark calendar of 140 bordered cells given up on before its boxes are looked at;
and a 70-second Teams meeting, imported, transcribed by the fake engine and read
through the kept copy, ending with both speakers named from the screen.

**Result.** All fourteen pass. Speed was timed once, on one laptop's Ryzen 5 220 processor (no
GPU is used), with other work running on it: the Teams detector took 7 to 9 ms for a drawn
960 x 600 frame and 14 ms for a 1920 x 1200 one, Google Meet's 1 to 3 and 10 ms. At that speed,
finding the tiles in an hour of a kept copy, two frames a second, takes one to two minutes of the
processor, before any name is read.

**Caveats.** The drawing is a description of Teams' layout, not Teams: real windows have other
sizes, fonts, compression, pop-ups and cameras. The thresholds of the detector were set by
looking at one private recording of a Teams meeting, in the dark theme of the desktop client,
showing the strip, the column and the gallery. **No real Teams recording has been scored in
public**, and how well tiles, marks and names are read from one has not been measured on open
data. Not covered at all: the light theme, Speaker, Together and Large gallery views, the web
client, and very large meetings. In the column, Teams writes no names, so those tiles stay
unnamed; a label read too seldom (in fewer than one in fifty of the recording's readings) is
dropped as text that passed by, as on Google Meet, so somebody there only briefly goes unnamed.

**Marks.** Automated (the fourteen tests). The timings are agent-run, 9 December 2026, on frames the
tests draw. Not agent-checked, not person-checked.

## Every sample from the Record page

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

## Automated tests

These show that the code does what it is meant to, with stand-ins for the models. They say
nothing about how accurate a model is.

| Suite | What runs | Data |
|---|---|---|
| Phone: `./gradlew testDebugUnitTest` | 186 tests on the JVM under Robolectric, the screens included | made by the tests |
| Phone, when given the engines and files (see [DEVELOPMENT.md](DEVELOPMENT.md#tests)) | five more classes that run the real recognizer and speaker models, the model comparisons above among them | AMI, a TED talk |
| Desktop: `.venv/bin/python -m pytest -m "not slow"` in `desktop/` | some 460 tests with a fake engine and stand-ins for the summary, speaker and voiceprint models | made by the tests |
| Desktop, the one slow test | the phone's calls end to end with the real default model | the JFK clip |
| Desktop, in a real browser: `tools/session_check.py`, `tools/record_check.py`, `tools/meeting_check.py` | a session's page, the Record page and a meeting recorded from a browser, gone through in headless Chrome | drawn meetings, made by the tools |

**Marks.** Automated, and written by agents. The browser checks are not part of the suite:
they need Chrome and are run before a change to those pages is committed.

## What is not measured

Stated plainly, so that nothing above is taken for more than it is.

- **No figure has been checked by a person.** Each is an agent's run against people's
  reference.
- **Three of the runs can't be repeated from this repository**: speech recognition on AMI,
  the three ways of telling voices apart, and known voices. Their scripts are kept outside it.
- **Runs were made once.** There are no repeats, and one interval (the change to speech
  detection).
- **The TED-LIUM figures are older than the current speech detector.**
- **The summaries' accuracy**, on the phone and on the desktop.
- **The rule by which the desktop names a known voice** as it stands today.
- **Speed and memory of the speaker-by-speaker engine and of the summary model**, on open data.
- **Rooms**: several people at one tile of a recorded meeting, told apart by voice.
- **Words by one model and voices by another**: how long the two jobs take, and how much of a
  transcript is left without a voice.
- **Names read from a real screen recording**, of Google Meet or of Microsoft Teams.
- **Slides found in a real meeting recording**: how many are found, missed or made up, how close
  their times and boxes are. The thresholds of `desktop/audiocool_desktop/slides.py` have only
  been scored on drawn meetings ([Slides from a screen video](#slides-from-a-screen-video)).
- **Live text with the default model on a GPU.**
- **The Record page's capture on a real computer**: how much a Windows laptop's Chrome or Edge
  loses through the old graph, whether the new capture is whole there, what a muted
  microphone's track hands over in Chrome, and Safari at all. The runs above are on Linux, with
  timer slack standing in for Windows' timers
  ([Every sample from the Record page](#every-sample-from-the-record-page)).
- **The two channels of a meeting recorded in a browser, put in step**: how often the lag
  between them is found, and how much of the echo the one track the models hear leaves, or of
  the person recording it takes away. The thresholds are reasoned and tested on generated sound
  only (`desktop/tests/test_channels.py`). An open corpus made for echo cancellation, with the far
  end's sound beside the microphone's, would be one way to measure them.
- **One sentence in the desktop's README has no run behind it that could be found**: that the
  diarizer got the number of speakers right in 14 of the 16 AMI test meetings.
