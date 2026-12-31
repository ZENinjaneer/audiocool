# How AudioCool was tested

What was tested in the phone app and AudioCool Desktop, on which public data, and what came of it,
in one chart for each area. Every number comes from the record, whose entries say how it was
measured and scored and who or what checked it; none is a measurement of a private recording.

## At a glance

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/at-a-glance-dark.svg">
  <img src="figures/at-a-glance-light.svg" alt="The record of tests at a glance: 8 public data sets, 245 whole meetings transcribed (170 of AMI, 75 of ICSI), 488 recordings of them, 3,630 read utterances placed at known positions, 9 areas tested, and no figure checked by a person.">
</picture>

Nine areas, on eight public data sets with 245 whole meetings and 3,630 read utterances among them.
No figure has been checked by a person ([the marks](#who-did-the-testing-and-who-checked-it)).

## The data

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/data-sets-dark.svg">
  <img src="figures/data-sets-light.svg" alt="The eight public data sets the record uses, with each one's licence and how much of it was used: the AMI and ICSI meeting corpora (CC BY 4.0), TED-LIUM 3 (CC BY-NC-ND 3.0), LibriSpeech (CC BY 4.0), MUSAN's music (CC BY 4.0, each track under its own Creative Commons licence), OpenSLR 28's rooms and noises (Apache 2.0), a public-domain clip in this repository and a Wikimedia community call (CC BY-SA 4.0).">
</picture>

Each links to its source; [The data](evaluation/data.md) gives the parts used, and what for.

- [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/), CC BY 4.0: meetings in one room.
- [ICSI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/icsi/download/), with MRDA's dialogue
  acts, CC BY 4.0: meetings of research groups.
- [TED-LIUM 3](https://www.openslr.org/51/), as
  [`distil-whisper/tedlium-long-form`](https://huggingface.co/datasets/distil-whisper/tedlium-long-form),
  CC BY-NC-ND 3.0: whole TED talks.
- [LibriSpeech](https://www.openslr.org/12/), CC BY 4.0: read English.
- [MUSAN](https://www.openslr.org/17/), its music: CC BY 4.0, each track under its own Creative
  Commons licence.
- [OpenSLR 28](https://www.openslr.org/28/), `RIRS_NOISES`: Apache 2.0; its point-source noises
  from MUSAN, CC BY 4.0.
- [`desktop/tests/data/jfk.m4a`](../desktop/tests/data/jfk.m4a), in this repository: public domain.
- [A Wikimedia community call](https://commons.wikimedia.org/wiki/File:August_2024_Future_Audiences_office_hours.webm):
  CC BY-SA 4.0.

## Results by area

### Speech recognition in meetings

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/speech-models-dark.svg">
  <img src="figures/speech-models-light.svg" alt="Errors in every 100 words on AMI's 12 held-out meetings, from one distant microphone and from the headset mix of six of them: the hybrid engine 14.18 and 8.59, Pandemonium 14.80 and 9.66, Qwen3-ASR 1.7B (the default) 19.35 and 11.05, Parakeet TDT 0.6B v3 20.54 and 13.45.">
</picture>

The hybrid engine makes the fewest errors: 14.18 in every 100 words from one distant microphone,
against 19.35 for the default, Qwen3-ASR 1.7B. AMI flatters the hybrid and Pandemonium: some of
their models were trained on its other meetings
([the full entries](evaluation/speech-recognition.md)).

<details><summary>One speaker, and the phone's own recognizer</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/one-speaker-and-phone-dark.svg">
  <img src="figures/one-speaker-and-phone-light.svg" alt="On three TED-LIUM talks, from before the current speech detector, Qwen3-ASR 1.7B made 4.50 errors in every 100 words and Parakeet TDT 0.6B v3 5.51. The phone's own recognizer made 10.5 on 63 minutes of AMI from headsets and 28.3 from a table microphone.">
</picture>

On three TED talks, before the current speech detector, Qwen3-ASR 1.7B made 4.50 errors in every
100 words and Parakeet TDT 0.6B v3 5.51
([One speaker, on the desktop](evaluation/speech-recognition.md#one-speaker-on-the-desktop)). The
phone's recognizer made 10.5 on 63 minutes of AMI from headsets and 28.3 from a table microphone
([On the phone](evaluation/speech-recognition.md#on-the-phone)).

</details>

### Word timing

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/word-times-meetings-dark.svg">
  <img src="figures/word-times-meetings-light.svg" alt="The share of words starting within 50 ms of the corpus's own machine-made times: on AMI's 12 held-out meetings 51.3 % with A, 67.8 % with B and 86.6 % with C; on its training meetings 47.6 %, 65.3 % and 83.3 % from the distant microphone and 60.1 %, 67.7 % and 88.4 % from the headset mix; on 63 ICSI meetings by headset mix 37.8 %, 41.6 % and 87.6 %.">
</picture>

A is how the app times the hybrid's words today; B and C are two ways it does not have. With C,
86.6 % and 87.6 % of words start within 50 ms of AMI's and ICSI's own times, against 51.3 % and
37.8 % with A, and 83.3 and 88.4 % on AMI's training meetings, against 47.6 and 60.1 %. Those
times are a machine aligner's: agreement, not accuracy
([the full entries](evaluation/word-times.md)).

<details><summary>The hybrid's steps, its word errors, and boundaries known from a signal</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/hybrid-steps-dark.svg">
  <img src="figures/hybrid-steps-light.svg" alt="The hybrid engine works in four steps, one after another: Nemotron 3 Diarization finds who is talking when; SE-DiCoW writes the words where people talk over each other; Cohere Transcribe 2.0 writes the words everywhere else; and the fourth step gives every word a time, today Qwen3-ForcedAligner for Cohere's words. The word-time charts compare ways of doing that fourth step.">
</picture>

A, B and C differ only in the last of the hybrid's four steps. No choice between them has been
made.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/word-times-errors-dark.svg">
  <img src="figures/word-times-errors-light.svg" alt="Errors in every 100 words, wrong speakers counted, in eight sets of AMI and ICSI meetings: B and C are a little lower than A in every set and almost the same as each other. On AMI's 12 held-out meetings A made 17.69, B 16.29 and C 16.30; on its 134 training meetings from the distant microphone 17.12, 15.53 and 15.53; on all 75 of ICSI's from the distant microphone 19.63, 19.18 and 19.14.">
</picture>

B and C make slightly fewer errors than A in every set, wrong speakers counted: on AMI's 12
held-out meetings 16.29 and 16.30 in every 100 words, against 17.69. Not on every recording: on 4
of the 270 recordings of AMI's training meetings they made more
([AMI's training meetings](evaluation/word-times.md#word-times-for-the-hybrid-on-amis-training-meetings)).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/word-times-known-dark.svg">
  <img src="figures/word-times-known-light.svg" alt="Against boundaries known from the signal, within 50 ms. One voice at a time, B and C are ahead of A: starts 76.5 and 77.2 % against 69.5 %, ends 70.2 and 70.9 % against 53.2 %. With two voices, C is far ahead at the first voice's start (79.6 % against 25.7 % for A on test-clean, 81.2 % against 33.7 % on test-other) and behind at its end while the second talks (34.5 % against 52.3 %; on test-other 39.6 % against 46.2 %, a difference not shown).">
</picture>

Against boundaries known from LibriSpeech's signal, C is far ahead where a voice starts before a
second joins it (79.6 % within 50 ms against 25.7 % with A, on `test-clean`) and behind where it
stops while the second talks (34.5 % against 52.3 %).

</details>

### Who said what, and known voices

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/voices-named-dark.svg">
  <img src="figures/voices-named-light.svg" alt="With the desktop's naming rule as shipped, 71.4 % of known voices were named right and 93.6 % named or suggested when each person was remembered by the table's microphone, and 19.6 % and 85.2 % when remembered from a dial-in. Neither test gave a wrong name; over every scenario the rule before gave 13 wrong names and the rule as shipped 4.">
</picture>

With the naming rule as shipped, 71.4 % of known voices were named right when each person was
remembered by the table's microphone and 19.6 % from a dial-in, with no wrong name in either test.
Over every scenario it gave 4 wrong names, the rule before 13
([the full entries](evaluation/voices.md)).

### Talking at once

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/talking-at-once-dark.svg">
  <img src="figures/talking-at-once-light.svg" alt="Of the places found where somebody starts while somebody else is speaking, 68.7 % are in AMI's own annotations, and 59.4 % of those annotated are found. Who stopped agrees with the reference at 83.6 % of the places found in both, and &quot;louder&quot; is right at 58 % of the places it was said.">
</picture>

From one distant microphone, 68.7 % of the places the hybrid's jobs find where somebody starts while
somebody else is speaking are in AMI's annotations, and 59.4 % of those annotated are found
([the full entry](evaluation/talking-at-once.md#talking-at-once)).

### Summaries and slides

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/slides-dark.svg">
  <img src="figures/slides-light.svg" alt="Out of the video copy the app keeps, it read 91.9 % of the words on 36 drawn slides (3,003 of 3,269), and 76.2 % at 960 x 540, the smallest size. Every slide shown in the drawn meetings was found and none made up; summaries are not measured on open data.">
</picture>

Summaries are not measured on open data. On meetings the app's own tool draws, every slide shown
was found and none made up, and 91.9 % of the words on 36 drawn slides were read, 76.2 % at
960 x 540 ([the full entries](evaluation/summaries-and-slides.md)).

### Recording in the browser

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/recording-capture-dark.svg">
  <img src="figures/recording-capture-light.svg" alt="With late timers, the old audio graph captured 51.8 s of 74.9 s recorded, and the track read straight, as the page now does, 74.8 s. Recorded for 50.1 s, the microphone alone came out 40.3 s long with 648 splices before the change, and 50.2 s with no splice after it.">
</picture>

With late timers standing in for Windows', the old audio graph captured 51.8 s of 74.9 s and the
page as it is now 74.8 s, in headless Chrome on Linux; nothing was measured on a Windows computer
([the full entries](evaluation/recording.md)).

<details><summary>What music under the speech costs</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/recording-music-dark.svg">
  <img src="figures/recording-music-light.svg" alt="With music as loud as the speech laid under two AMI meetings, the finished transcript's errors in every 100 words rose from 6.77 to 42.06 in IS1009b and from 8.49 to 43.18 in ES2004c. A model that takes the music out first did better in one run of seven.">
</picture>

With music as loud as the speech laid under two AMI meetings, the finished transcript's errors rose
from 6.77 and 8.49 in every 100 words to 42.06 and 43.18; a model that takes the music out first
did better in one run of seven
([What music costs](evaluation/recording.md#what-music-costs-the-finished-transcript-and-taking-it-out-first)).

</details>

### Installing and hosting

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/checks-hosting-dark.svg">
  <img src="figures/checks-hosting-light.svg" alt="Of the checks of installing and hosting, the desktop's packages, the chart on a kind cluster, the secrets kept off command lines, the instance people keep and the cluster made from the package alone passed. Without the models the package leaves out, two things failed: reading a meeting's screen, and naming a voice (500).">
</picture>

On one machine every check passed except two, both expected: on a server without the models that
the package for a network without the internet leaves out, reading a meeting's screen and naming a
voice failed, as that package's README says they do ([the full entries](evaluation/deployment.md)).

### GPUs

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/checks-gpus-dark.svg">
  <img src="figures/checks-gpus-light.svg" alt="On one GPU in a kind cluster, the server with Qwen3-ASR passed its 79 checks and a person's whole way three times, Pandemonium and the summary model passed, and the hybrid engine passed on a 120-second excerpt; on a 49.5-minute meeting the hybrid did not finish, the shared machine having stopped the cluster for want of memory.">
</picture>

On one RTX A5000 in a kind cluster every check passed in the end but one. The server, Pandemonium
with the summary model, and the hybrid on a 120-second excerpt passed, the server and Pandemonium
after a first try failed: the node's GPU setup was mended, and the image given a C compiler. On a
49.5-minute meeting the hybrid did not finish, the shared machine having stopped the cluster for
want of memory ([the full entries](evaluation/gpu.md)).

<details><summary>A meeting's time with the GPU held, and not held</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/gpu-times-dark.svg">
  <img src="figures/gpu-times-light.svg" alt="The hybrid engine took 253 to 263 s over a 49.5-minute meeting in eleven runs with the GPU held, and 257 to 264 s in six runs without; three more held runs took 393 to 403 s, which was not explained.">
</picture>

With the GPU held, the hybrid took 253 to 263 s over a 49.5-minute meeting in eleven runs, and 257
to 264 s in six without; three more held runs took 393 to 403 s, which was not explained
([A GPU held for the server](evaluation/gpu.md#a-gpu-held-for-the-server)).

</details>

### Sign-in, teams and sharing

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/checks-teams-dark.svg">
  <img src="figures/checks-teams-light.svg" alt="Every check of sign-in, teams and sharing passed in the end. Keycloak's admin API failed 14 of 35 checks before it was mended and passed 23 of 23 after; the others passed, from check.py's 90 checks for teams to check.sh's 197 with phone pairing off and on.">
</picture>

Every check passed, one only after a fix: Keycloak's admin API failed 14 of its 35 checks before
it was mended, and passed 23 of 23 after ([the full entries](evaluation/teams.md)).

## Who did the testing, and who checked it

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/marks-dark.svg">
  <img src="figures/marks-light.svg" alt="The five marks a result can carry: Automated, a test in a suite; Agent-run, scripts an AI agent wrote and ran; Agent-checked, reproduced or cross-checked by a second AI session or method; Person-checked, re-derived or looked through by a person; People's reference, scored against answers people wrote. No figure is person-checked.">
</picture>

Nearly all of the code, the tests and the experiments were written and run by AI coding agents
(Anthropic's Claude, in Claude Code) at the maintainer's direction; a person decided what to build
and measure, used the apps and said what was wrong. No figure is person-checked: the references
are people's, the runs, the scoring and the reading of the results the agents'. The code was
reviewed as a whole by a team of AI agents in December 2026, and sharing and teams for security
on 18 December 2026; no line-by-line review by a person is on record.

<details><summary>Each mark in full, and the reviews</summary>

| Mark | What it means |
|---|---|
| **Automated** | A test in a suite. It runs on every change and passes or fails by itself. |
| **Agent-run** | An experiment whose scripts an AI agent wrote and ran. The figures are the scripts' output, as the agent reported them. |
| **Agent-checked** | A second AI session, or a second method inside the same run, reproduced or cross-checked the figure. The result says which. |
| **Person-checked** | A person re-derived the figure, looked through its inputs and outputs, or listened. The result says what was checked. |
| **People's reference** | The answers the result is scored against were written by people: the corpus's own transcripts and annotations. |

69 of the 70 commits up to `3755514` (10 December 2026) name an AI agent as co-author, and the
commits after it no longer carry that line. The maintainer chose among the options the agents laid
out and reviewed behaviour, in the running apps, on a phone and in a browser. No check by hand of
any figure is on record; a figure that a person checks later gets the mark, with what was checked.

In the review as a whole one agent read each part and a second had to confirm a finding before it
was kept. The security review of sharing and teams was by three more agents, one each for the
server's sharing, the teams and the pages, none of them the agent that wrote the part; each finding
was proven with a test or a probe that failed, and fixed, and the runs on a kind cluster in
[Sign-in, teams and sharing](evaluation/teams.md) after it are of the fixed code.

</details>

## What is not measured

The five things most worth knowing; [everything not measured](evaluation/not-measured.md) is on a
page of its own.

- **How good the summaries are**, on the phone and on the desktop: no data for it can be published.
- **The hybrid on meetings none of its models was trained on.** Its diarizer's card lists ICSI and
  AMI's training and development meetings among its training data, and SE-DiCoW's lists AMI
  without naming a part.
- **Naming known voices in real meetings**: the rule was scored on AMI's voices cut at the
  reference's turns, with calls and telephone lines simulated, not on the desktop's own voices.
- **Recording on a real computer**: the Record page was checked in headless Chrome on Linux, and
  the notice of sound that isn't speech on AMI with music laid under it; nothing on Windows.
- **Reading a real meeting's screen**: slides were scored on meetings the app's own tool draws, and
  no real Google Meet or Microsoft Teams recording was read for names.

## Automated tests

The suites show that the code does what it is meant to, with stand-ins for the models; they say
nothing about how accurate a model is. The browser checks, which need Chrome, and the kind
cluster's, which need a cluster, are not part of them
([the suites, one by one](evaluation/automated-tests.md)).
