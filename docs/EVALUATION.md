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
- [Talking at once](#talking-at-once)
- [Known voices](#known-voices)
- [Summaries, and names read from a screen](#summaries-and-names-read-from-a-screen)
- [Slides from a screen video](#slides-from-a-screen-video)
- [Words on slides](#words-on-slides)
- [Microsoft Teams' layout on a meeting's screen](#microsoft-teams-layout-on-a-meetings-screen)
- [Every sample from the Record page](#every-sample-from-the-record-page)
- [Sound that isn't speech](#sound-that-isnt-speech)
- [A meeting's sound that is nothing at all](#a-meetings-sound-that-is-nothing-at-all)
- [The desktop's packages](#the-desktops-packages)
- [Signing in, through a browser](#signing-in-through-a-browser)
- [The chart, on a kind cluster](#the-chart-on-a-kind-cluster)
- [The server on a GPU, in a cluster](#the-server-on-a-gpu-in-a-cluster)
- [Speaker by speaker and summaries, in a cluster](#speaker-by-speaker-and-summaries-in-a-cluster)
- [A GPU held for the server](#a-gpu-held-for-the-server)
- [An instance people keep, on a kind cluster](#an-instance-people-keep-on-a-kind-cluster)
- [A package for a network without the internet](#a-package-for-a-network-without-the-internet)
- [Teams kept in Keycloak, on a kind cluster](#teams-kept-in-keycloak-on-a-kind-cluster)
- [Meetings shared, on a kind cluster](#meetings-shared-on-a-kind-cluster)
- [Keycloak's admin API kept from the realm's people, on a kind cluster](#keycloaks-admin-api-kept-from-the-realms-people-on-a-kind-cluster)
- [What Keycloak's admin API gives the teams client](#what-keycloaks-admin-api-gives-the-teams-client)
- [A realm renamed, on a kind cluster](#a-realm-renamed-on-a-kind-cluster)
- [Sign-up at a deployment's domains, on Keycloak and a kind cluster](#sign-up-at-a-deployments-domains-on-keycloak-and-a-kind-cluster)
- [Sign-in pages in AudioCool's look](#sign-in-pages-in-audiocools-look)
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
part, and a second had to confirm a finding before it was kept. Sharing and teams were reviewed
for security on 18 December 2026 by three more agents, one each for the server's sharing, the
teams and the pages, none of them the agent that wrote the part; each finding was proven with a
test or a probe that failed, and fixed, and the last runs on a kind cluster below are of the
fixed code.

## The data

| Data | What it is | Licence | Used for |
|---|---|---|---|
| [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/) | Recorded meetings of three or four people in one room, with a word-level transcript of each speaker. The 16 meetings of its test partition were used (ES2004a-d, IS1009a-d, TS3003a-d, EN2002a-d): one distant microphone (`Array1-01`), the mix of the headset microphones, and the manual annotations, version 1.6.2 (the words, and for talking at once the dialogue acts too); for talking at once also each person's headset microphone (`Headset-0` to `-3`; in EN2002c `Headset-1` to `-3`). | CC BY 4.0 | Speech recognition in meetings, who said what, talking at once, known voices |
| [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/), 36 more meetings | The b, c and d meetings of ES2002, ES2008, ES2016, IS1004, TS3005, TS3007 and TS3009, IS1007a to c, and the b meeting of ES2003, ES2005, ES2006, ES2009, ES2012, ES2013, ES2015, TS3006, TS3008, TS3010, TS3012 and IS1000: the headset mix and `Array1-01`, with the manual word annotations, version 1.6.2. | CC BY 4.0 | A voice heard another way, voices that sound different |
| [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/), its development part and more of its test part | The 18 meetings of the development part of AMI's partition for speech recognition (ES2011a to d, IS1008a to d, TS3004a to d, IB4001 to IB4004, IB4010 and IB4011) from `Array1-01` and from the headset mix, and the headset mix of the ten test meetings not used from it before, with the manual word annotations, version 1.6.2. | CC BY 4.0 | Word times for the hybrid, on more of AMI |
| [ICSI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/icsi/download/), with the MRDA dialogue acts | Meetings of research groups at ICSI, with each speaker's words timed by forced alignment and every dialogue act labelled (`ICSI_core_NXT.zip`). The 12 validation and 12 test meetings of MRDA's split were used, the annotations only; for speech recognition, the audio of the 12 test meetings as well, as the mix of the headset microphones and one distant table microphone (D1). | CC BY 4.0 | Talking at once, speech recognition in meetings |
| [ICSI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/icsi/download/), its other 63 meetings | The 63 meetings that are not among MRDA's 12 test meetings (12 of the series Bed, 24 of Bmr, 19 of Bro, and Bdb001, Bns001 to Bns003, Bsr001, Btr001, Btr002 and Buw001): the mix of the headset microphones and one distant table microphone, with the corpus's transcripts and word times (`ICSI_core_NXT.zip`). | CC BY 4.0 | Word times for the hybrid, on the rest of the ICSI meetings |
| [TED-LIUM 3](https://www.openslr.org/51/), as [`distil-whisper/tedlium-long-form`](https://huggingface.co/datasets/distil-whisper/tedlium-long-form) | Whole TED talks with their transcripts. Three talks of the test split were used (59.8 minutes). | CC BY-NC-ND 3.0 | Speech recognition of one speaker, speed |
| [LibriSpeech](https://www.openslr.org/12/) | Read speech, one utterance a file. 21 utterances were joined with pauses between them; and 480 utterances of `test-clean` were placed at known positions, 240 one after another and 240 as pairs of two readers talking at once; then, by the same rules, the 1,278 other utterances of `test-clean` 4 to 20 s long and the 1,872 of `test-other`. | CC BY 4.0 | Word timing, word times against boundaries known from the signal and their repeat |
| [MUSAN](https://www.openslr.org/17/), its music | Music of popular genres from the Free Music Archive (`music/fma`, 128 tracks, 16 kHz mono; its `ANNOTATIONS` says which have vocals), laid under AMI's meetings. | CC BY 4.0; each track under its own Creative Commons licence, listed in the folder's `LICENSE` | Sound that isn't speech |
| [OpenSLR 28](https://www.openslr.org/28/), room impulse responses and noises (`RIRS_NOISES`) | Impulse responses measured in about twenty real rooms (211 of them, from the AIR, RWCP and REVERB 2014 databases) and noises (MUSAN's point-source noises, from Freesound, and the rooms' isotropic noises), laid over AMI's meetings. | Apache 2.0; the point-source noises come from MUSAN (CC BY 4.0), and the `LICENSE` beside them says each was marked public domain on Freesound | A voice heard another way, voices that sound different |
| `desktop/tests/data/jfk.m4a` | Eleven seconds of a speech by John F. Kennedy. | Public domain | Live text, the one test that runs a real model, and voices that sound different (the band of speech cut into short stretches) |
| Made by the tests | Tones for voices, meetings drawn frame by frame, invented meetings and their transcripts. | Part of this repository | The automated tests |
| [A Wikimedia community call](https://commons.wikimedia.org/wiki/File:August_2024_Future_Audiences_office_hours.webm), on Wikimedia Commons | A video call's own recording, 58 minutes, with slides and a live demo shared. | CC BY-SA 4.0 | Slides from a screen video (looked at, not scored) |
| Made by `desktop/tools/slides_check.py` | Meetings drawn frame by frame with an invented deck shared in them (`desktop/tests/drawn_meetings.py`), in several layouts and with the hard cases of sharing. | Part of this repository | Slides from a screen video |

None of the corpora is in this repository. AMI's audio and annotations, and ICSI's
annotations, come from the corpora's own site, and `desktop/tools/benchmark.py` fetches the TED
talks it needs.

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
| SE-DiCoW where the diarizer hears two people at once, Cohere Transcribe 2.0 elsewhere | 14.19 % | 8.60 % | the optional hybrid engine ([as the app runs it](#the-hybrid-as-the-app-runs-it)) |
| the same, when a word given to the wrong speaker is an error too | 17.70 % | 9.77 % | |
| Pandemonium + Nemotron 3 Diarization | 14.80 % | 9.66 % | the optional speaker-by-speaker engine |
| the same, when a word given to the wrong speaker is an error too | 17.31 % | 10.41 % | |
| DiCoW v3.3 large + Nemotron 3 Diarization | 15.05 % | 10.15 % | not in the app |
| the same, when a word given to the wrong speaker is an error too | 17.75 % | 10.84 % | |
| SE-DiCoW + Nemotron 3 Diarization | 15.26 % | 10.04 % | not in the app |
| the same, when a word given to the wrong speaker is an error too | 17.98 % | 10.82 % | |
| Cohere Transcribe 2.0, in Qwen3-ASR's place in the app's pipeline | 16.84 % | 11.30 % | not in the app |
| A vote among three runs (Qwen3-ASR, Qwen3-ASR in 30 s chunks, Parakeet) | 18.69 % | not run | not adopted: 0.66 points for three times the work |
| Qwen3-ASR 1.7B, with a glossary made from each meeting's reference | 19.10 % | not run | the glossary setting |
| Qwen3-ASR 1.7B, with the speech detection and chunking the app has now | 19.35 % | 11.05 % | the default |
| Qwen3-ASR 1.7B, as the app was before that change | 20.03 % | 11.41 % | replaced |
| Parakeet TDT 0.6B v3, now / before | 20.54 % / 21.40 % | 13.45 % / 14.41 % | offered: faster, with its own word timing |
| faster-whisper large-v3 (beam 5, no conditioning on earlier text, no speech filter) | 25.71 % | 17.20 % | not adopted |

**The newer systems** were run on 12 and 13 December 2026. Cohere Transcribe 2.0 (2.15 B
parameters) took Qwen3-ASR's place in the app's own pipeline: the same speech detection and
chunking, with chunks of at most 30 s (the model takes at most 35), the app's aligner for word
times, English, verbatim mode, greedy decoding. SE-DiCoW and DiCoW v3.3 large, from the Brno
University of Technology, are Whisper models (large-v3-turbo and large-v3) that write one
speaker at a time, conditioned on where each speaker talks. They were given Nemotron 3
Diarization's turns, from the same model file and with the same settings as the
speaker-by-speaker engine, and decoded greedily as in their authors' own benchmark. They time
segments, not words, so their words were spread over each segment by length.

The first row is made of two of them, from their outputs, without running either again: where
the diarizer gives two or more speakers a probability of at least 0.5, every SE-DiCoW segment
that touches the stretch is kept whole, and Cohere Transcribe's words are kept everywhere else,
each given the speaker the diarizer finds likeliest over the word. Its setting was chosen among
24 on the four development meetings, and the held-out meetings were then scored once.

Like Pandemonium, the DiCoW models write lower case without punctuation, where Qwen3-ASR and
Cohere Transcribe write cased, punctuated sentences. The scoring doesn't see the difference; a
reader of the transcript does. In the combination 45 % of the words are SE-DiCoW's, and the
style changes about six times a minute. Pandemonium's figures are those of 6 December; its
encoder is Parakeet TDT 0.6B v3's (its model card says so).

**Statistics.** The change to speech detection and chunking lowered Qwen3-ASR's error by 0.68
points on the distant microphone, with a 95 % bootstrap interval over the meetings of 0.25 to
1.25; it was lower on 10 of the 12. No interval was computed for the other differences of
6 December.

For the newer systems the intervals are paired bootstrap intervals over the twelve meetings
(10,000 resamples), at 95 %; one that takes in zero means the difference may go the other way.

| On the distant microphone | Points lower | 95 % interval | Lower on |
|---|---|---|---|
| Cohere Transcribe 2.0, than the default | 2.52 | 1.66 to 3.26 | 12 of the 12 meetings |
| SE-DiCoW, than the default | 4.09 | 2.24 to 5.82 | 11 |
| DiCoW v3.3 large, than the default | 4.30 | 2.57 to 5.98 | 11 |
| SE-DiCoW, than Cohere Transcribe | 1.58 | 0.34 to 2.81 | 7 |
| DiCoW v3.3 large, than Cohere Transcribe | 1.78 | 0.64 to 2.96 | 9 |
| DiCoW v3.3 large, than SE-DiCoW | 0.21 | -0.09 to 0.55 | 8 |
| the same, when a word given to the wrong speaker is an error too | 0.24 | -0.06 to 0.54 | 9 |
| Pandemonium, than SE-DiCoW | 0.46 | 0.22 to 0.67 | 10 |
| the same, when a word given to the wrong speaker is an error too | 0.67 | 0.22 to 1.06 | 10 |
| Pandemonium, than DiCoW v3.3 large | 0.25 | -0.16 to 0.65 | 4 (DiCoW v3.3 large on 7, one equal) |
| the same, when a word given to the wrong speaker is an error too | 0.43 | -0.13 to 0.96 | 6 |
| The combination, than SE-DiCoW | 1.07 | 0.69 to 1.54 | 12 |
| the same, when a word given to the wrong speaker is an error too | 0.28 | -0.29 to 0.91 | 7 |
| The combination, than DiCoW v3.3 large | 0.86 | 0.44 to 1.32 | 9 |
| The combination, than Pandemonium | 0.61 | 0.11 to 1.21 | 9 |
| the same, when a word given to the wrong speaker is an error too | -0.39 | -1.21 to 0.59 | 7 |

So the two DiCoW models can't be told apart here, and DiCoW v3.3 large can't be told from
Pandemonium. The combination is lower than each of them, Pandemonium included, but by little
once "ok" is read as "okay" (below): then it is 0.20 points below Pandemonium, with an interval
of 0.30 above to 0.79 below. It gives no fewer words to the wrong speaker than SE-DiCoW alone.
On the headset mix no newer system on its own differs clearly from the default by this scoring,
though the DiCoW models' intervals only just reach zero: Cohere Transcribe 0.25 points higher
(1.11 higher to 0.39 lower), SE-DiCoW 1.00 lower (2.03 lower to 0.02 higher), DiCoW v3.3 large
0.90 lower (1.76 lower to 0.03 higher); SE-DiCoW was 0.11 points below DiCoW v3.3 large there
(0.48 below to 0.20 above). The combination was 1.44 points below SE-DiCoW on the headset mix
(1.22 to 1.64), lower on all six meetings, and there it also gave fewer words to the wrong
speaker. Every system was run once.

**Where the errors are**, for the default and for the speaker-by-speaker engine:

| | Qwen3-ASR, distant | Pandemonium, distant | Qwen3-ASR, headset | Pandemonium, headset |
|---|---|---|---|---|
| Words said alone (75 % of the words on the distant microphone, 81 % on the headsets) | 10.5 % | 10.8 % | 4.8 % | 7.5 % |
| Words said while somebody else was talking | 44.6 % | 26.4 % | 37.2 % | 18.6 % |

More than half of the default's error is words said under another voice, which a recognizer
that writes one stream of words can't write down. On the same six meetings Qwen3-ASR scored
14.4 % from the distant microphone and 11.05 % from the headsets. Short turns such as "yeah"
and "okay" are 2 % of the words and cost about 1.3 points.

For the newer systems:

| | Words said alone, distant | Under another voice, distant | Words said alone, headset | Under another voice, headset |
|---|---|---|---|---|
| The combination | 9.5 % | 27.9 % | 5.8 % | 20.1 % |
| DiCoW v3.3 large + Nemotron 3 Diarization | 10.7 % | 28.0 % | 7.6 % | 20.9 % |
| SE-DiCoW + Nemotron 3 Diarization | 11.1 % | 27.5 % | 7.6 % | 20.6 % |
| Cohere Transcribe 2.0 | 8.0 % | 42.7 % | 4.9 % | 38.3 % |

On the distant microphone Cohere Transcribe makes the fewest errors on words said alone of any
system measured, 8.0 % against the default's 10.5 % (on the headsets the two are level, 4.9 and
4.8 %), but like the default it writes one stream of words and gets four in ten of those said
under another voice wrong or not at all. The two DiCoW models write each speaker separately and
get a little over a quarter of them wrong or not at all, close to Pandemonium (26.4 %). That is
where all of their gain over the default comes from: on words said alone they are no better than
the default on the distant microphone (10.7 and 11.1 % against 10.5 %) and clearly worse on the
headsets (7.6 % against 4.8 %). On those words they substitute and insert more than the default,
in about equal measure, and delete fewer. The combination takes SE-DiCoW's words under another
voice and mostly Cohere Transcribe's words said alone; its gain over SE-DiCoW is on the words
said alone, and was largest on the meetings with the least overlap. On the four development
meetings, given AMI's own speaker turns instead of the diarizer's, SE-DiCoW scored 19.29 %
(20.66 % when wrong speakers count) against 21.21 % (24.53 %). Once in 1,901 chunks Cohere
Transcribe repeated "uh" until its length limit, which lost 24 s of one headset-mix meeting (99
words of the reference, hesitations included).

**Tried on the four development meetings only** (word error; the app before the change scored
27.76 % there and after it 26.19 %): Pandemonium 19.87 %, NVIDIA's multitalker Parakeet 21.78 %,
Musci-ASR-qwen-1019 (a fine-tune of Qwen3-ASR) 30.46 %, faster-whisper large-v3 30.86 % (35.26 %
when conditioned on its earlier text), Granite Speech 5.0 2B 32.01 %. On 12 and 13 December:
Hojo-ASR-V1 32.57 % (more substitutions, deletions and insertions than the default alike) and
DiCoW v3.3 with the large-v3-turbo model 21.46 %; before their held-out runs SE-DiCoW scored
21.21 % there, DiCoW v3.3 large 21.23 %, Cohere Transcribe 2.0 22.09 % and the combination 19.66
%, and SE-DiCoW given AMI's own speaker turns 19.29 %.

**What didn't help**, on the development meetings unless said otherwise: a stricter speech
detector (32.0 % against 27.8 %); a beam of four (27.56 % against 27.76 %); a repetition
penalty, and letting the model detect the language (slightly worse); overlap between chunks
(no gain); summing two of the array's microphones (28.4 to 28.7 % against 27.8 to 28.2 % for
one); and the detector's exit threshold fixed alone (20.01 % against 20.03 % on the twelve).

**The glossary.** With a glossary made from each meeting's reference, the share of its terms
that Qwen3-ASR wrote rose from 73 % to 85 %, and the terms written where nobody said them from
9 to 24 in 7.5 hours of audio.

**Caveats.** One corpus, in one kind of room. AMI's training meetings are among the training
data of Pandemonium, of the multitalker Parakeet and of Granite Speech, so AMI flatters them;
they are among the training data of SE-DiCoW, DiCoW v3.3 (both sizes) and Nemotron 3 Diarization
too, so it flatters those and the combination as well. The model cards and technical reports of
Cohere Transcribe and Qwen3-ASR don't name the corpora they were trained on, and Hojo-ASR's card
doesn't either. The glossaries were made from the references, which is the most a glossary can
know. The DiCoW models' text, like Pandemonium's, is lower case with no punctuation, which the
scores don't see and a reader does: the app would show it so unless another model restored case
and punctuation. They also write "ok" where AMI writes "okay", which the scoring counts as a
substitution each time; with "ok" read as "okay", DiCoW v3.3 large scores 14.38 % (17.06 % with
wrong speakers), SE-DiCoW 14.58 % (17.32 %), Pandemonium, which writes "ok" too, 14.07 % (16.61
%), and the combination 13.87 % (17.37 %). The table's figures are without that change. The
scoring normalizes a speaker-by-speaker system's words as one stream in time order, so number
words of different speakers can be joined ("one", "one" read as "11"). Scored speaker by
speaker, SE-DiCoW, DiCoW v3.3 large and Pandemonium come out 0.10 to 0.17 points lower on the
held-out meetings, in the same order, and on the headset mix the intervals of SE-DiCoW and DiCoW
v3.3 large against the default no longer reach zero (1.15 points lower, 0.11 to 2.23; 1.04
lower, 0.04 to 1.96). The newer systems' settings were chosen on the four development meetings.
Speeds were measured on a machine shared with other work: the default ran up to 2.5 times slower
on some recordings than on 6 December, with the same output.

**Speed and memory**, on the same card over the twelve meetings: the default took about 64 s of
the GPU for each hour of audio and 13.0 GB of its memory; Cohere Transcribe 41 s (6.7 GB, and
9.1 GB for the aligner); SE-DiCoW with its diarizer 95 s (13.5 GB, and 2.4 GB for the diarizer);
DiCoW v3.3 large 175 s (15.1 GB); Pandemonium, on 6 December, 24 s (10.2 GB as PyTorch counts
its own allocations; the other figures are each process's peak, which is higher). The DiCoW
models were decoded sixteen speakers' streams at a time, and one meeting alone would need less
memory (not measured). The combination runs both of its engines on every meeting, about 136 s
for each hour of audio.

**Marks.** Agent-run, 6 December 2026, on one RTX A5000. People's reference. Agent-checked in
two ways: every figure has a second score by a method that uses no word times (a plain edit
distance against all speakers' words merged in time order), and the app's code with the change
applied passed its tests and reproduced its figures before the change was committed. Not
person-checked. The scripts and each run's output are kept outside this repository, so the run
can't yet be repeated from the repository alone.

**Marks** of the newer rows (12 and 13 December 2026). Agent-run, on the same RTX A5000.
People's reference. Agent-checked: the default's figures were reproduced from the app's code at
`a23020e`, word for word and on every meeting, before the newer systems were run through the
same pipeline; Pandemonium's kept output, scored again, gave 6 December's figures; each figure
that ignores who spoke has the second score that uses no word times, which ranks the
speaker-by-speaker systems lower, since merging every speaker's words in time order counts
overlapped words written in another order as errors; and a second agent re-scored the new
figures from the kept outputs with the harness, which gave every figure and interval again, the
combination's included, and with a scorer of its own, which agreed within 0.17 points (see
Caveats). It also found from the files' times that the combination's setting was chosen on the
development meetings before the held-out meetings were scored, once. Not person-checked. The
scripts and every run's output are kept outside this repository.

### The hybrid, as the app runs it

**Question.** Whether the desktop's hybrid engine (`desktop/audiocool_desktop/engines/hybrid.py`),
run as a transcription job runs it, gives the combination's figures above, and what it takes
of a GPU and of time.

**Data.** The recordings of [Meetings, on the desktop](#meetings-on-the-desktop): the four
development meetings and the twelve held-out ones from the distant microphone, and the headset
mix of six of the twelve (AMI, CC BY 4.0, not in this repository), as the 16 kHz samples the
evaluation decoded.

**Method.** The engine as committed in `7c89eb4` (what it computes has not changed since), made
by its registry spec as the app makes it, transcribed each recording by itself, as a job does,
on the same RTX A5000, shared with other work: the diarizer, SE-DiCoW and Cohere Transcribe each
in its own environment and process, one after another, then the aligner in the desktop's own
process, every model loaded for the recording and let go after it. Its words, with their times
and voices, were scored by the harness of the section above, unchanged (the same references,
normalizer and alignment), and by a copy of its speaker-attributed scorer that differs only in
where it reads and writes. What each part wrote was compared, file by file, with what the
evaluation's had. GPU memory is each process's, as nvidia-smi counts it (CUDA's own included),
sampled about every 0.8 s (half a second between samples, besides nvidia-smi's own time).

**Result.**

| | Development (4) | Held out, distant (12) | Headset mix (6) |
|---|---|---|---|
| The combination, as evaluated | 19.66 % | 14.19 % | 8.60 % |
| The app's hybrid engine | 19.61 % | 14.18 % | 8.59 % |
| the same, when a word given to the wrong speaker is an error too: as evaluated | 25.02 % | 17.70 % | 9.77 % |
| the app's | 24.98 % | 17.69 % | 9.75 % |

- The diarizer's probabilities and turns, the chunks and Cohere Transcribe's text were the
  evaluation's exactly, on all 22 recordings. SE-DiCoW's segments were not: 490 of the
  evaluation's 19,766 (2.5 %) were not among the app's. The evaluation decoded sixteen speakers'
  streams at a time, from several recordings together; the app decodes one recording's speakers
  together, and the GPU's arithmetic (in bfloat16) differs with what is decoded together. Given
  the evaluation's own input cut down to one recording, the same code wrote the app's segments
  exactly (EN2002a and ES2004a: none differed, by that run's own comparison; its segments were
  not kept), so nothing else in the app's input differs.
- Per meeting the word error differs by at most 0.13 points, either way; counting a word given
  to the wrong speaker as an error too, by at most 0.30 (ES2004a: 28.58 % against 28.88 %) and
  elsewhere by at most 0.09.
- Time: 309 s for each hour of audio over the 22 recordings (12.6 hours), all of it counted but
  the decoding of the recording's file (the engine was given the samples the evaluation decoded;
  a job decodes the stored file first, a few seconds): for a meeting of 40 minutes, about three
  and a half minutes. The models' own work took 178 s of each hour (SE-DiCoW 143 s, Cohere
  Transcribe 24 s, the diarizer 11 s); starting each part's process and loading its model for
  each recording 56 s (about 32 s a recording); speech detection, on the CPU, 55 s; the aligner
  and the lines 20 s. Above, SE-DiCoW and the diarizer took 95 s of each hour together, decoding
  sixteen speakers' streams at a time; the app decodes one recording's four or five at a time.
  One held-out meeting's SE-DiCoW decode (TS3003d) took 269 s where TS3003c's, of nearly the
  same length, took 70 s; run again by itself, it wrote the same segments in 87 s. Counted with
  that run, the figure is 295 s an hour. The machine is shared, and what else ran on it at the
  time was not recorded.
- GPU memory: at most 11.3 GB, in the aligner (the desktop's process, in batches of up to 24
  chunks of 30 s, as for Qwen3-ASR); SE-DiCoW at most 6.6 GB, Cohere Transcribe 6.8 GB, the
  diarizer 3.4 GB on the longest meeting (49.5 minutes), growing with length (about 4 GB for an
  hour). The parts never run at the same time, so the engine asks for a GPU with 12 GB free.
- Through the app itself (its job queue, library and web API in one process, as the tests run
  it, with stand-ins for the summary model, live text and who-is-who's models), on the first
  four minutes of IS1009a imported through the phone API: the hybrid's job wrote 33 lines in
  four voices and kept the diarizer's 82 turns and the 9 stretches where people talk at once
  beside them; on the next four minutes, imported as another recording, a stand-in model's
  transcript was given its voices by the job that then runs the hybrid's diarizer alone (17 s,
  where the whole hybrid took 64 s), which kept 102 turns in four voices and 19 such stretches.
- Again through the app, on the same two stretches, with the fixes to a review of the engine
  (wave 6) and the server set to wait for room on its GPUs: each of the four models looked for
  room on the GPU before it was loaded (the diarizer for 1.7 GB, by the recording's length;
  SE-DiCoW and Cohere Transcribe for 7.5 GB; the aligner for 12 GB), and the job for the turns
  alone looked for the diarizer's 1.7 GB, not 12 GB. With nvidia-smi's readings made to show
  20 GB less free than there was for 20 s from SE-DiCoW's first look, SE-DiCoW waited 23 s, the
  job saying "Waiting for room on a GPU: 3.2 of the 7.5 GB it needs are free", and then went
  on. The transcript, the turns and stretches kept beside it, and those of the turns alone were
  the same as in the run before, line for line and turn for turn. This run is an agent's alone,
  checked by no other.

**Marks.** Agent-run, 13 December 2026. People's reference. Agent-checked: each part's output
compared with the evaluation's, file by file; the scorer and its copy give the evaluation's own
figures again from its kept hypotheses; the decode of one recording's speakers by themselves
repeated from the evaluation's input. And by a second session (talkover-check, wave 6), 13
December 2026: every figure scored again from the app's and E1's hypotheses, with MeetEval
directly and with a copy of the harness's scorer; each part's files compared again with the
evaluation's; the times and the GPU memory re-derived from the runs' logs and records. All held.
Not person-checked. The scripts and every run's output are kept outside this repository.

### Pandemonium's speakers for the hybrid

**Question.** Whether the hybrid gives fewer words to the wrong speaker when Pandemonium, which
transcribes each speaker by themselves, says who spoke the words Cohere Transcribe writes, or
writes in SE-DiCoW's place where people talk at once (wave 7's experiment, E2); and whether the
app's code, which took the first of the two (rule 5 of desktop/README.md's "The hybrid"), gives
its figures.

**Data.** The recordings of [Meetings, on the desktop](#meetings-on-the-desktop): the four
development meetings, the twelve held-out ones from the distant microphone, and the headset mix
of six of the twelve (AMI, CC BY 4.0, not in this repository).

**Method.** From the evaluation's kept outputs, on the CPU, nothing run again on a GPU: the
hybrid's words as the evaluation built them (which the app's hybrid gives: [The hybrid, as the
app runs it](#the-hybrid-as-the-app-runs-it)), the diarizer's probabilities, Pandemonium's
words of 6 December with their speakers, and Cohere Transcribe's words. Pandemonium's speakers
are the diarizer's: on all sixteen meetings, each of its speakers' words, taken together, are
likeliest by the diarizer's probabilities under the diarizer's speaker of the same number (word
by word, 91.6 % of them on the eighteen held-out recordings). Two families of settings:

- *Relabel*: the hybrid's words, unchanged, each of Cohere Transcribe's given the speaker of
  Pandemonium's words that meet its span widened by 0, 0.25 or 0.5 s on each side: the speaker of
  the nearest one that is the same word (lower case, letters, digits and apostrophes only, "okay"
  read as "ok"), or, with none, of the speaker whose words cover the most of that window; or
  always the one that covers the most. For every one of Cohere Transcribe's words, or only where
  the diarizer's likeliest speaker there has a probability under 0.8. Where Pandemonium has no
  word near, the diarizer's speaker stands; SE-DiCoW's words keep theirs. Twelve settings.
- *Overlap*: Pandemonium in SE-DiCoW's place. Its words are joined into runs (one speaker's
  words, with gaps under 0.5 s), and a run is kept whole where it meets the stretches in which
  two or more speakers have a probability of at least 0.3 or 0.5, by any amount or for at least
  half its length; Cohere Transcribe's words are kept where their middle is outside every kept
  run, with the diarizer's speaker or the relabel family's (the same word, 0.25 s, fixed before
  any score was seen). Eight settings.

A few of Pandemonium's words end long after they start (up to 52 s; at most three in a meeting):
to find the words near a time, each is taken to end at most 3 s after its start. Each family's
setting was chosen on the development meetings, by the error that counts a word given to the
wrong speaker, and written down before any held-out meeting was built; each chosen setting was
then scored once on the held-out meetings. The scoring is that of [Meetings, on the
desktop](#meetings-on-the-desktop), unchanged, and so are the intervals (paired bootstrap over
the meetings, 10,000 resamples, 95 %).

**Result.** On the development meetings, counting a word given to the wrong speaker as an error
too: the hybrid 25.02 %; the relabel family 24.56 % to 25.09 %, its lowest with the same word,
0.5 s, for every one of Cohere Transcribe's words; the overlap family 24.34 % to 27.73 %, its
lowest with any amount, 0.5 and the relabel family's speakers; Pandemonium alone 22.51 %. The
two chosen, held out:

| | Held out, distant (12) | Headset mix (6) |
|---|---|---|
| The hybrid | 14.19 % | 8.60 % |
| with Pandemonium's speakers for Cohere Transcribe's words (relabel) | 14.19 % | 8.60 % |
| with Pandemonium where people talk at once (overlap) | 14.18 % | 9.01 % |
| Pandemonium alone | 14.80 % | 9.66 % |
| The hybrid, when a word given to the wrong speaker is an error too | 17.70 % | 9.77 % |
| relabel, the same | 17.50 % | 9.71 % |
| overlap, the same | 17.76 % | 10.42 % |
| Pandemonium alone, the same | 17.31 % | 10.41 % |

- Relabel, against the hybrid, when a word given to the wrong speaker is an error too: 0.21
  points lower on the distant microphone (0.10 to 0.33), lower on 11 of the 12 meetings and
  higher on one (IS1009d, by 7 errors); on the headset mix 0.06 lower (0.14 lower to 0.02
  higher), lower on 3 of the 6 and higher on 2. It changes no word, so the word error is the
  hybrid's. It gave another speaker to 395 of Cohere Transcribe's 38,699 words on the distant
  microphone (1.0 %), and to 125 of 19,217 on the headset mix.
- Relabel, against Pandemonium alone, with wrong speakers: 0.18 points higher on the distant
  microphone (0.76 lower to 0.97 higher), lower on 7 of the 12 meetings (Pandemonium alone was
  lower on all three of EN2002's); 0.70 lower on the headset mix (0.01 to 1.38), lower on 5 of
  the 6. Its word error is 0.61 points lower on the distant microphone (0.11 to 1.21) and 1.06
  lower on the headset mix (0.51 to 1.62).
- Overlap is no lower than the hybrid either way on the distant microphone (0.01 points lower,
  0.21 lower to 0.21 higher; with wrong speakers 0.05 higher, 0.29 lower to 0.39 higher), and
  higher on the headset mix (0.40, 0.02 to 0.83; with wrong speakers 0.65, 0.16 to 1.20).
- With "ok" read as "okay" (as in [Meetings, on the desktop](#meetings-on-the-desktop)), with
  wrong speakers: the hybrid 17.37 %, relabel 17.16 %, Pandemonium alone 16.61 % on the distant
  microphone; 9.34 %, 9.28 % and 9.52 % on the headset mix. Relabel is then 0.21 points below the
  hybrid again (0.10 to 0.33), and 0.56 above Pandemonium alone (0.35 below to 1.32 above).

So the app took the relabel family, as rule 5: it gives fewer words to the wrong speaker, by a
little, and changes nothing else. With wrong speakers counted, Pandemonium alone can't be told
from it on the distant microphone, and is higher on the headset mix; in words it is higher on
both. On the development meetings Pandemonium alone was 2.05 points below the chosen setting
with wrong speakers counted, which did not hold on the held-out meetings.

- The app's code (`hybrid_join.pandemonium_speakers`), given the same inputs, gave the words that
  were scored, every one with its time and speaker, on all 22 recordings (118,270 words), and its
  counts of what it changed were the experiment's on each (670 of Cohere Transcribe's 64,540
  words given another speaker, the development meetings' 150 included). The speakers it matched
  Pandemonium's to, by the diarizer's probabilities, were those of the same number on all 22.
- Through the app itself (as in [The hybrid, as the app runs it](#the-hybrid-as-the-app-runs-it):
  its job queue, library and web API in one process), on the first four minutes of IS1009a
  imported through the phone API, with Pandemonium's environment set up beside the hybrid's
  three, on one RTX A5000: the app offered the hybrid as "Cohere Transcribe 2.0 + SE-DiCoW +
  Nemotron 3 Diarization + Pandemonium", and Pandemonium by itself. The hybrid's job ran
  Pandemonium last and gave 2 of Cohere Transcribe's 282 words another speaker; it wrote 31 lines
  in four voices in 122 s, of which Pandemonium took 53 s, most of it loading its models (the
  first time; Pandemonium by itself then took 34 s, 23 s of it loading). The GPU's memory,
  sampled every half second, was at most 7.2 GB with everything else on it, the aligner in the
  app's own process included; the workers' own peaks, as PyTorch counts them, were at most
  5.0 GB (Cohere Transcribe; Pandemonium 4.8 GB).

**Caveats.** As in [Meetings, on the desktop](#meetings-on-the-desktop): one corpus, among whose
training data are Pandemonium's, SE-DiCoW's and the diarizer's. The experiment was thought of
after that section's held-out figures had shown Pandemonium giving fewer words to the wrong
speaker than the hybrid. Its settings were chosen on the development meetings, which come from
the same four series of meetings as the held-out ones, and the window chosen, 0.5 s, is the
widest that was tried. Pandemonium's words are those of its run of 6 December, not run again;
in the app it runs on the recording with its own run of the diarizer, and its speakers are
matched with the hybrid's diarizer's by the probabilities rather than by number. The figures are
of the words; the time Pandemonium adds to a hybrid job is above, for one recording, and not
measured on whole meetings.

**Marks.** Agent-run, 13 December 2026, on the CPU, and in the app on one RTX A5000. People's
reference. Agent-checked: the hybrid's and Pandemonium's held-out figures, scored again with the
rest, were those of [Meetings, on the desktop](#meetings-on-the-desktop) to the hundredth; the
app's code gave the scored words exactly (above). And by a second agent, 13 December 2026, from
the kept outputs: it scored every held-out figure again with the harness and with a scorer of its
own, which gave them all to the hundredth, meeting by meeting (the headset mix's with "ok" read as
"okay" it did not score again), and the intervals again with bootstrap code of its own; it built
both chosen settings' words again, with the builder and with code of its own, and found them the
same, the relabel family's words the hybrid's in text and time on all eighteen recordings, with
only Cohere Transcribe's speakers changed; it read the builder and found no fault; and it found
from the files' times that the development meetings were scored before any held-out meeting was
built, and that only the two chosen settings were built on them. Normalizing each word by
itself, rather than as the harness does (spoken numbers such as "twenty five" then count as two
words), moved the figures by at most 0.16 points, left their order and relabel's 0.20 points
below the hybrid with wrong speakers as they were, and moved Pandemonium alone about 0.15 points
in its favour against the two hybrids. Not person-checked. The scripts and every run's output
are kept outside this repository.

### Word times and other speech models for the hybrid

**Question.** The hybrid times Cohere Transcribe's words with Qwen3-ForcedAligner. This entry asks
whether it gives fewer wrong words, or fewer words to the wrong speaker, with Cohere Transcribe's
own word times or with FuseAlign's. FuseAlign is the most accurate forced aligner after Cohere
Transcribe on the two published timing benchmarks whose licence allows commercial use. The entry
also asks how close each system's word times come to AMI's. And it asks whether NVIDIA's Nemotron
3.5 Transcribe, alone or combined with the hybrid, or a word-by-word vote among three recognizers,
does better. For each, it gives the time and GPU memory.

**Data.** The recordings of [Meetings, on the desktop](#meetings-on-the-desktop) (AMI, CC BY 4.0,
not in this repository): the four development meetings and the twelve held-out ones from the distant
microphone, and the headset mix of six of the twelve. Each system got the 16 kHz samples the
evaluation decoded. The references are AMI's own transcripts and AMI's word times. The word times
were made by machine, in 10 ms steps, so the timing figures compare the systems with each other, not
with boundaries marked by hand.

**Method.** The hybrid at `8051993` was run again on one RTX A5000, each recording by itself as a
job runs it ([The hybrid, as the app runs it](#the-hybrid-as-the-app-runs-it)). Each part wrote what
the run of 13 December wrote: the diarizer's turns and probabilities, the chunks, Cohere
Transcribe's 1,901 texts and SE-DiCoW's 19,762 segments, on all 22 recordings. Two more passes then
timed the same text on the same GPU:

- Cohere Transcribe 2.0 at the app's revision, with Transformers' own word alignment (10 ms steps).
  The chunks were decoded again in the app's batches, with the alignment heads' output asked for;
  every chunk's text came out the same as the run's. SE-DiCoW's segments were force-aligned with the
  same model.
- FuseAlign multilingual v2 (Zyphra, Apache 2.0, revision `4aec425`, its code at `3f11097`), which
  predicts each word's start and end directly.

The app's own code then built each variant from the run's files. The new times went where the
aligner's output goes, so the app's checks, filler removal, lines and joining rules applied as
before. Fed the run's own aligner output, the same code gave the run's transcripts word for word.
One setting for each aligner was chosen on the development meetings, by the error that counts a word
given to the wrong speaker: SE-DiCoW's segments aligned over their own span (widening them by 0.5 s
scored 0.19 and 0.05 points higher). Nemotron 3.5 Transcribe ran in its 4-bit file (`IQ4_NL`,
revision `cbd72f20`, OpenMDW 1.1) through NeMo-Speech.cpp 0.3.1, given the model card's instruction
for who said what, with punctuation, and asked for word times and speakers.

On the 24 GB card, NeMo-Speech.cpp's documented setting holds 29 minutes, and only 3 of the 22
recordings are that short. Its batched path ran out of memory on the longest meeting (49.5 minutes)
in three settings. So every recording ran with the experts of 2 of the decoder's 52 blocks in the
computer's memory, which takes llama.cpp's own path. Each setting gave the same transcript twice.
The documented one, on the three short meetings, gave 9 to 16 % other words at about the same word
error.

The vote is the harness's own: Cohere Transcribe alone, Nemotron 3.5 and Qwen3-ASR, a tie to Cohere
(chosen on the development meetings). Scoring and intervals are those of [Meetings, on the
desktop](#meetings-on-the-desktop), unchanged. For timing, each word that normalizes to one token is
matched to AMI's by an edit distance over all the speakers' words in order of start, and counted
when the start (or end) is within 20 or 50 ms of AMI's. Time is wall time on the GPU for each hour
of audio, everything for a recording counted except decoding its file. GPU memory is nvidia-smi's
peak.

**Result.** Word error, and in brackets with a word given to the wrong speaker counted as an error
too:

| | Development (4) | Held out, distant (12) | Headset mix (6) |
|---|---|---|---|
| The hybrid as it is (Qwen3's aligner) | 19.61 % (24.98 %) | 14.18 % (17.69 %) | 8.59 % (9.75 %) |
| with Pandemonium's speakers for Cohere's words (rule 5) | 19.62 % (24.56 %) | 14.18 % (17.48 %) | 8.59 % (9.68 %) |
| Cohere Transcribe's own times for its words | 18.94 % (22.67 %) | 13.61 % (16.29 %) | 8.36 % (9.22 %) |
| the same, and Cohere aligns SE-DiCoW's words | 18.88 % (22.67 %) | 13.60 % (16.30 %) | 8.37 % (9.22 %) |
| FuseAlign's times for Cohere's words | 19.03 % (22.82 %) | 13.71 % (16.45 %) | 8.52 % (9.43 %) |
| the same, and FuseAlign aligns SE-DiCoW's words | 18.99 % (22.84 %) | 13.71 % (16.46 %) | 8.53 % (9.43 %) |
| Nemotron 3.5 Transcribe alone, its own speakers | 22.89 % (30.64 %) | 17.07 % (21.76 %) | 9.48 % (13.50 %) |
| the hybrid with Nemotron 3.5's words in Cohere's place | 21.51 % (26.24 %) | 16.40 % (19.87 %) | 9.92 % (11.20 %) |
| the hybrid's words with Nemotron 3.5's speakers | 19.64 % (25.95 %) | 14.20 % (18.64 %) | 8.59 % (12.24 %) |
| the vote of Cohere alone, Nemotron 3.5 and Qwen3-ASR (no speakers) | 21.27 % | 15.99 % | 9.87 % |
| the hybrid with the vote's words in Cohere's place | 19.54 % (24.87 %) | 14.06 % (17.64 %) | 8.37 % (9.60 %) |

- Cohere Transcribe's own times, against Qwen3's aligner, held out: word error 0.56 points lower
  (0.41 to 0.69), and with wrong speakers 1.40 lower (1.01 to 1.76), lower on all 12 meetings; on
  the headset mix 0.23 and 0.52 lower, on all 6. Against the app's default with Pandemonium's
  speakers, 1.19 points lower with wrong speakers (0.87 to 1.48). With these times, Pandemonium's
  speakers changed nothing held out (16.30 % against 16.29 %). The words differ too: the joining
  rules drop 221 more of Cohere's words where SE-DiCoW's are kept (23,551 against 23,330), so there
  are fewer insertions.
- FuseAlign's times, both aligning SE-DiCoW's words too, score 0.11 points worse than Cohere's on
  word error (0.04 to 0.19) and 0.16 worse with wrong speakers (0.08 to 0.27), but their times are
  closer to AMI's.
- Word times, held out (headset mix in brackets). The share of words starting within 50 ms of AMI's
  was 51.3 % (61.3 %) with Qwen3's aligner, and 67.8 % with Cohere's own times. With Cohere aligning
  SE-DiCoW's words too it was 86.6 % (90.1 %), and with FuseAlign for both 89.7 % (92.1 %). Both
  ends within 50 ms: 29.9 %, then 67.3 % and 70.8 %. Of Cohere's words, Qwen3's aligner put 64.1 %
  within 50 ms, Cohere 90.8 % and FuseAlign 91.5 %. Of SE-DiCoW's, the app's sharing of each
  segment's span by length puts 30.7 % there, Cohere 80.1 % and FuseAlign 87.0 %. Nemotron 3.5
  alone: 62.2 % and 33.6 %.
- Capitals and punctuation, held out: 6.4 % of the hybrid's words have a capital and 10.9 % end in
  punctuation, since SE-DiCoW's words (45 % of them) have neither. Cohere alone has 12.3 % and 20.4
  %, Nemotron 3.5 9.2 % and 27.6 %; the vote has none.
- Time for each hour of audio over the 22 recordings: the hybrid 302 s, with a peak of 11.5 GB, in
  the aligner. Without the aligner, with Cohere's own times, about 280 s and 8 GB, Cohere's pass
  being the largest. With Cohere aligning SE-DiCoW's words too, about 324 s. With FuseAlign about
  305 s, or 318 s with SE-DiCoW's words too, and it takes at most 4.2 GB itself. These four are sums
  of the measured parts, not runs of a changed app. Nemotron 3.5 alone took 175 s, at 22.5 GB.

**What was not measured.** None of the new times inside the app, whose code doesn't have them: the
figures are the app's code run on the hybrid run's own files. Pandemonium wasn't run again; its
words of 6 December gave rule 5, as in [Pandemonium's speakers for the
hybrid](#pandemoniums-speakers-for-the-hybrid). Qwen3's aligner was not tried on SE-DiCoW's words,
which the app times by length today. Nemotron 3.5 was not tried with other speaker counts in its
instruction; it names four, and these meetings have four. Timing was not checked against boundaries
marked by hand. There is one corpus, which is among the training data of SE-DiCoW, the diarizer,
Pandemonium and Nemotron 3.5. Using Cohere's own times in the app would add `torchaudio` to its
Cohere environment, which Transformers' alignment needs.

**Marks.** Agent-run, 22-23 December 2026, on one RTX A5000. People's reference (AMI's transcripts;
its word times were made by machine).

Agent-checked, 23 December 2026, by a second agent that was kept from this entry, from the first
one's figures, tables and logs and from its scoring scripts, and was told what each row is but not
how it scored. It scored the kept transcripts of every row three ways. Its own scorer, calling
MeetEval directly, gave every pooled figure within 0.03 points of the table's; most of the
difference is one word of EN2002b to which AMI gives 13 s, which the two scorers place differently,
and no other recording differs by more than 6 errors. The harness's scorer, run again by it, gave
every figure and every recording's count of errors exactly. A score that uses no word times kept the
order (19.10 % for the hybrid as it is, 18.44 % with Cohere's own times, 17.54 % with Cohere
aligning SE-DiCoW's words too). With its own paired bootstrap and an exact sign test, Cohere's own
times against Qwen3's aligner came to 0.56 points lower (0.41 to 0.68) and 1.40 lower with wrong
speakers (1.01 to 1.76), lower on 12 of 12 recordings (p = 0.0005); the sign and the verdict held
with collars of 2 s and 10 s, with every filler left in, with the mean of the recordings' rates in
place of the pooled one, and with each recording left out in turn. Its own matching of word times to
AMI's gave the held-out timing shares within 1.6 points of this entry's, in the same order.

It also compared the files. The hybrid's run here wrote the diarizer's turns, the chunks, Cohere's
texts and SE-DiCoW's segments of the 13 December run exactly, and the same transcripts, word for
word. Both timing passes timed that text, on all 22 recordings. Every variant keeps the same 5,181
segments and 31,888 words of SE-DiCoW held out, so only Cohere's words differ: with its own times
514 are in the hybrid as it is and not in the variant, and 285 the other way, short common words.
From the files' times, the setting for Cohere's alignment was chosen on the development meetings
before any held-out transcript with the new times existed; FuseAlign's was chosen while the held-out
transcripts with Cohere's times were being written, before its own.

What the check found against the entry: the 12 held-out recordings are of four groups of people,
three meetings each, so intervals drawn over recordings are probably too narrow, and nothing better
can be made from four groups; the comparisons are not corrected for their number; and Nemotron 3.5's
transcript of EN2002c, a held-out meeting, is from a trial run made before its development runs,
which the rows with Nemotron 3.5's words or speakers carry.

Not person-checked. The scripts and every run's output, the check's included, are kept outside this
repository.

### Word times for the hybrid, on more of AMI

**Question.** [Word times and other speech models for the
hybrid](#word-times-and-other-speech-models-for-the-hybrid) compared the hybrid as the app runs it
(A) with Cohere Transcribe's own times for its own words (B) and with Cohere timing SE-DiCoW's words
too (C), on twelve of AMI's test meetings from the distant microphone and six from the headset mix.
Its check found the twelve to be only four groups of people. This entry repeats the comparison,
every setting unchanged, on the AMI meetings not yet used. It is not complete: the training part has
not been run.

**Data.** The AMI Meeting Corpus (CC BY 4.0, <https://groups.inf.ed.ac.uk/ami/corpus/>; not in this
repository), by its own partition for speech recognition
(<https://groups.inf.ed.ac.uk/ami/corpus/datasets.shtml>, "Full-corpus-ASR partition of meetings"):
136 training, 18 development and 16 test meetings, the test part being the 16 of the earlier
entries. Three sets are in so far, 46 recordings: the headset mix of the ten test meetings not run
from it before (5.5 h; four of them, the "a" meetings, are the ones settings were chosen on from the
distant microphone, so the other six are also given alone), and the 18 development meetings from the
distant microphone `Array1-01` and from the headset mix (9.7 h each). The 136 training meetings are
to follow; the mirror has no `Array1-01` file for two of them (IS1003b, IS1007d), which are left out
of that set. References are AMI's manual annotations, version 1.6.2, built by the script that built
the earlier ones, which rebuilt those sixteen byte for byte.

Model cards on training data: Nemotron 3 Diarization's lists AMI's training and development parts
and reports on these 16 test recordings; SE-DiCoW's lists "AMI" without naming a part; Cohere's and
Qwen3's name no corpus. So the diarizer has seen the development meetings, and the error levels
there are not those of unseen meetings. A, B and C use the same models, so the comparison between
them is like for like. The sets are kept apart, and no figure adds them.

**Method.** The earlier entry's: A is the hybrid at `8051993` on one RTX A5000, one recording at a
time; B and C are rebuilt from A's kept files by the app's own code with Cohere's times; the score
is the share of words wrong, missing, added or given to the wrong speaker (tcpWER, 5 s collar,
fillers dropped), with the exact time-constrained word error, which counts no speakers, beside it.
Before anything new was scored the scoring gave the earlier figures exactly (17.69 / 16.29 / 16.30 %
and 9.75 / 9.22 / 9.22 %). Paired differences have two 95 % bootstrap intervals (10,000 resamples),
one over recordings and one over groups of people, a group being the meetings linked by shared
participants. The plan was written before any new recording was transcribed, and a difference counts
as shown only where both intervals leave out zero. Recordings ran in the order of the SHA-1 of their
names inside each part.

**Result.** With wrong speakers counted, A / B / C, then B against A with its interval over
recordings and over groups:

| | A / B / C, % | B against A, points | lower on |
|---|---|---|---|
| test, headset mix, ten meetings (4 groups) | 16.00 / 15.07 / 15.07 | −0.93 (−1.11 to −0.69; −1.08 to −0.65) | 10 of 10 |
| the six of them that chose nothing (2 groups) | 15.31 / 14.46 / 14.47 | −0.85 (−1.03 to −0.54; −1.00 to −0.59) | 6 of 6 |
| development, distant microphone (3 groups) | 16.23 / 15.06 / 15.07 | −1.17 (−1.59 to −0.84; −1.81 to −0.80) | 18 of 18 |
| development, headset mix (3 groups) | 11.79 / 11.09 / 11.09 | −0.71 (−0.93 to −0.52; −0.88 to −0.64) | 18 of 18 |

C against A is the same to 0.01 points in every row, and C is lower than A on every recording too.
The exact word error fell by 0.33 to 0.51 points with B (13.48 to 13.11 %, 13.23 to 12.72 % and
10.65 to 10.33 % in the three full sets), on every recording, mostly in words added: 2.77 to 2.62,
3.38 to 3.05 and 3.61 to 3.36 for every 100 said. Word starts within 50 ms of AMI's own times, which
a machine aligner made, A / B / C: 59.8 / 67.5 / 87.9 % (test headset), 51.4 / 64.5 / 86.0 %
(development, distant) and 58.6 / 65.1 / 88.6 % (development, headset); ends within 50 ms 48.1 /
53.3 / 72.3, 44.0 / 54.2 / 75.2 and 49.0 / 53.7 / 75.8 %.

Read as one stream in order of start, with no speakers and no collar, C scored about one point lower
than B: 18.47 against 19.48 %, 18.06 against 19.04 % and 15.85 against 16.91 %, on 7 of 10, 16 of 18
and 17 of 18 recordings. The interval over groups reaches zero in the test set and leaves it out in
both development sets. B and C have the same words; what differs is the order they come out in where
people talk at once.

**What was not measured.** The training part (136 meetings, 28 groups), which is most of the corpus;
anything on a meeting none of the models' cards lists, beyond the ten test recordings; why B and C
add fewer words; speed and memory. With two to four groups in a set, the interval over groups says
little.

**Marks.** Agent-run, 28 and 29 December 2026. The figures are the output of a script with no
judgment in it, written before the recordings ran. The session that directed the run made two
repairs before any figure of these recordings existed: the script that makes the figures had not
been made executable, so the queue could not start it; and one test recording (TS3003d) stood on a
list of failed downloads from an outage of AMI's mirror, though it had been fetched 23 minutes later
and passed its audio check, so the queue had left it out. Its two passes were run after the others,
by the queue's own script. That session also counted the table again from the run's per-recording
records.

Agent-checked, 29 December 2026, by a second agent kept from the figures and from the scoring
scripts. It fetched AMI's partition page itself: the lists, the groups and the order are the plan's,
and no meeting or person is in two parts. It built the references of all 28 meetings again from the
annotations: every speaker, word count and time is the same; 482 of 145,735 words differ only in how
a spelled letter is written, and 12 sentence ends differ. With its own scorer, every tcpWER, exact
word error and by-order score of the 184 recording-and-system pairs is the run's to two decimals, as
is every pooled figure, and every paired change and interval is within 0.03 points with the same
counts of recordings lower and higher. Its own matching of word times gave shares within 2 points
for a recording and 1.2 for a set. The plan was last changed before any of these transcripts
existed; all 46 recordings are present for every system; A rebuilt from its own files is A; the
development part ran exactly in order and the test part in order but for TS3003d, last, which is not
different in kind from the other nine.

It found one thing the plan words wrongly. The plan says the three differ only in how words are
timed. C's words are B's exactly. But B keeps 530 fewer of Cohere's words than A (116,314 against
116,844; 1,624 words differ in all), because Cohere's times decide which of its words fall inside
SE-DiCoW's spans and are dropped. So part of B's and C's gain is words the join no longer keeps
twice, which is what the times are for. Of the adjacent words that change order between B and C,
11,706 of 11,710 are SE-DiCoW's words of two different speakers; in the two recordings where C's
by-order score is worse, a short word spoken over someone lands one word early.

Not person-checked. The scripts and every run's output, the check's included, are kept outside this
repository.

### Word times for the hybrid, repeated on the ICSI meetings

**Question.** [Word times and other speech models for the
hybrid](#word-times-and-other-speech-models-for-the-hybrid) found, on AMI, that Cohere Transcribe's
own word times in place of Qwen3-ForcedAligner gave fewer wrong words and fewer words to the wrong
speaker, that FuseAlign's did nearly as well, and that with either the word times came much closer
to the corpus's. This entry asks whether that holds on meetings from another site, with another
room, other microphones and more people, with every setting as it was on AMI and nothing tuned.

**Data.** The [ICSI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/icsi/) (CC BY 4.0 for its
signals, transcripts and the annotations used, by the site's own statement; no sign-up; not in this
repository). The 12 test meetings of MRDA's split, a list fixed by other people: Bed006, Bed012,
Bed016, Bmr001, Bmr010, Bmr018, Bmr022, Bmr028, Bro008, Bro014, Bro021 and Bro027, 34 to 73 minutes
each, 10.5 hours, with 3 to 10 people. Each was taken twice: the mix of the headset microphones that
the site offers, and one distant table microphone, the first of the four on the table (D1, `chanE`),
by a rule fixed from the corpus's own documentation before anything was transcribed. Each system got
the 16 kHz samples of the desktop's own decode. The references are ICSI's transcripts and ICSI's
word times. Those times were made by a machine, by forced alignment on the close-talking channels,
so the timing figures are agreement with another aligner, not accuracy.

Three things about this data bear on the figures. Nemotron 3 Diarization's card lists ICSI among its
training data, so the diarizer has very probably heard these meetings. No other part's card names
ICSI as training data; Cohere Transcribe's and Qwen3-ForcedAligner's name no corpus, and FuseAlign's
names only one, in Dutch, so for those three it is not stated. In 10 of the 12 meetings people read
strings of digits aloud, 4,591 words that ICSI did not align; those regions are left out of the
transcripts and the references alike, and every score was also made with them kept. And the distant
channel does not lie on the timeline of ICSI's word times: measured on the audio alone, before any
transcription, its sound is 46 to 60 ms earlier than a headset channel's in ten meetings, 83 ms
earlier in one, and about 21 ms later in one.

**Method.** The plan was written, with its time, before any recording was transcribed. The hybrid at
`8051993` was run on one RTX A5000, each recording by itself as a job runs it, and the two timing
passes and the app's own code then built each variant from the run's files, exactly as in [Word
times and other speech models for the hybrid](#word-times-and-other-speech-models-for-the-hybrid):
Cohere Transcribe's own word times or FuseAlign's where the aligner's output goes, and SE-DiCoW's
segments aligned over their own span, the setting chosen on AMI's development meetings. Fed the
run's own aligner output, the same code gave the run's transcripts word for word on all 24
recordings. Pandemonium was run on every recording by the app's own worker, and rule 5 applied by
the app's code. Nothing failed on any recording, and no setting was changed.

One score could not be made as on AMI. The word error there is MeetEval's exact time-constrained
score, whose cost grows with the number of speakers; given 16 GB it ran out of memory on three of
the twelve meetings (those with 10, 8 and 7 people), in both sets. So word error is given exactly
for the other nine, and for all twelve by the evaluation's second score, which lines the
transcript's words up in order of start against every speaker's words merged in order of start. That
second score counts a word as wrong for being out of order where people talk at once, so it moves
with the word times; it is not the figure of the AMI entry. The plan fixed this before any
transcript existed. tcpWER (a word given to the wrong speaker counted too), cpWER, the timing
agreement and the intervals (paired bootstrap over the meetings, 95 %) are as on AMI. Paired
comparisons on the exact score, and FuseAlign against Cohere's times, were added after the headset
figures had been seen.

**Result.** Word error exactly on nine meetings, then by order of start on all twelve, then with a
word given to the wrong speaker counted (tcpWER) on all twelve:

| | Headset mix: exact (9) | by order (12) | wrong speakers (12) | Distant: exact (9) | by order (12) | wrong speakers (12) |
|---|---|---|---|---|---|---|
| The hybrid as it is (Qwen3's aligner) | 11.03 % | 20.56 % | 13.05 % | 14.50 % | 23.48 % | 19.72 % |
| with Pandemonium's speakers for Cohere's words (rule 5) | 11.03 % | 20.56 % | 13.03 % | 14.50 % | 23.49 % | 19.67 % |
| Cohere Transcribe's own times for its words | 10.87 % | 20.39 % | 12.72 % | 14.20 % | 23.18 % | 19.20 % |
| the same with rule 5 | 10.87 % | 20.39 % | 12.72 % | 14.20 % | 23.18 % | 19.17 % |
| the same, and Cohere aligns SE-DiCoW's words | 10.77 % | 16.79 % | 12.68 % | 14.12 % | 20.16 % | 19.16 % |
| the same with rule 5 | 10.77 % | 16.79 % | 12.68 % | 14.12 % | 20.16 % | 19.13 % |
| FuseAlign's times for Cohere's words | 10.93 % | 20.45 % | 12.91 % | 14.15 % | 23.15 % | 19.17 % |
| the same with rule 5 | 10.93 % | 20.45 % | 12.90 % | 14.15 % | 23.15 % | 19.15 % |
| the same, and FuseAlign aligns SE-DiCoW's words | 10.90 % | 16.53 % | 12.91 % | 14.09 % | 19.81 % | 19.16 % |
| the same with rule 5 | 10.90 % | 16.53 % | 12.90 % | 14.09 % | 19.81 % | 19.13 % |

- Cohere Transcribe's own times, against Qwen3's aligner, were lower on every meeting of both sets,
  by less than on AMI. With wrong speakers: 0.33 points lower on the headset mix (0.20 to 0.51) and
  0.52 from the distant microphone (0.36 to 0.79), on all 12; AMI's were 0.52 and 1.40. Exact word
  error: 0.16 lower (0.11 to 0.24) and 0.29 lower (0.20 to 0.46), on all 9.
- FuseAlign's times, against Qwen3's aligner: from the distant microphone 0.55 points lower with
  wrong speakers (0.34 to 0.90) and 0.34 lower in exact word error (0.20 to 0.63). On the headset
  mix the differences are 0.14 and 0.10 lower, with intervals that include zero, so not shown; cpWER
  is 0.21 lower (0.13 to 0.33). Against Cohere's own times FuseAlign's were 0.19 points worse with
  wrong speakers on the headset mix (0.01 to 0.52), most of it in two meetings, and not shown to
  differ from the distant microphone (0.03 lower, -0.12 to +0.03).
- Having SE-DiCoW's words aligned as well writes the same words with the same voices. With Cohere it
  scored 0.05 and 0.04 points lower with wrong speakers (0.02 to 0.08; 0.02 to 0.06) and 0.10 and
  0.09 lower in exact word error (0.06 to 0.13; 0.05 to 0.11); with FuseAlign 0.00 on the headset
  mix (-0.04 to +0.04) and 0.01 lower from the distant microphone (0.002 to 0.030). The 3.0 to 3.9
  points it takes off the by-order score are the order of the words, not the words.
- Rule 5 did next to nothing: with wrong speakers 0.02 points lower on the headset mix (-0.06 to
  +0.01, not shown) and 0.04 lower from the distant microphone (0.02 to 0.07), against 0.21 on AMI.
  With Cohere's own times it changed 0.00 and 0.02. It asked Pandemonium about 33,205 and 35,925 of
  Cohere's words and changed the speaker of 160 and 172.
- Word times, headset mix. The share of words starting within 50 ms of ICSI's was 33.0 % with
  Qwen3's aligner, 36.5 % with Cohere's own times, 87.4 % with Cohere aligning SE-DiCoW's words too,
  and with FuseAlign 36.5 % and 89.2 %. Both ends within 50 ms: 23.2 %, 28.7 %, 78.8 %, 28.7 % and
  80.8 %. Of Cohere's words, Qwen3's aligner put 80.3 % within 50 ms, Cohere 91.0 % and FuseAlign
  91.1 %, as on AMI. Of SE-DiCoW's, the app's sharing of each segment's span by length put 10.8 %
  there (about 30 % on AMI), Cohere 85.8 % and FuseAlign 88.4 %. The whole transcript gains little
  from timing Cohere's words alone because 71 % of the hybrid's words here are SE-DiCoW's, against
  45 % on AMI.
- Word times, distant microphone. As measured, 27.9 % of starts were within 50 ms with Qwen3's
  aligner, 30.2 % with Cohere's own times and 66.4 % with SE-DiCoW's words aligned too; with
  FuseAlign 31.4 % and 66.4 %. With each recording's measured offset taken off the transcript's
  times: 29.3 %, 37.8 %, 77.7 %, 37.8 % and 80.5 %. Neither is exact: with the offset taken off, the
  median start of the two systems that align every word is 12 to 40 ms late in the eleven meetings
  where the channel is early, where on the headset mix it is within 4 ms. Aligning SE-DiCoW's words
  adds 35 to 43 points either way. Within 20 ms, Cohere's own times against Qwen3's aligner are 1.5
  points lower as measured (-3.6 to +1.1) and 7.4 higher with the offset taken off (5.3 to 10.0), so
  that comparison is not settled from this microphone.
- These meetings have more talk at once than AMI's. The diarizer heard two voices at once in 12.5 to
  13.2 % of the time (6.2 to 6.5 % on AMI), the hybrid kept SE-DiCoW's words for 54 to 56 % of the
  time (24 to 25 %), and SE-DiCoW's segments were twice as long (median 2.2 s against 1.1 to 1.4 s).
  3.2 to 3.4 % of the hybrid's words have a capital and 5.5 to 5.6 % end in punctuation (6.4 % and
  10.9 % on AMI).
- What went wrong inside the runs. From the distant microphone Cohere Transcribe repeated one word
  156 times in one 19-second chunk of Bmr001; the app's pipeline kept 35 of them with Qwen3's times,
  9 with Cohere's and 1 with FuseAlign's. Qwen3's aligner fell back to estimated times in one chunk.
  The diarizer gives at most eight voices and Bed016 has ten people; in Bmr018 from the distant
  microphone it gave one person two voices, and 31.4 % of that meeting's words count as wrong with
  speakers, against 10.6 % on the headset mix. The corpus's transcript stops 198 s before Bed016's
  recording does and starts 82 s into Bed012's; what the systems wrote there counts as insertions
  for every system alike.
- Time for each hour of audio: the hybrid 288 s on both sets (302 s on AMI), with a peak of 11.5 GB
  in the aligner. SE-DiCoW's part reached 10.5 GB on these longer meetings (6.8 GB on AMI). With
  Cohere's own times about 277 s, or 312 to 313 s with SE-DiCoW's words too; with FuseAlign 289 to
  290 s, or 299 to 300 s. These four are sums of the measured parts. Pandemonium took 54 to 55 s
  more and up to 15.7 GB.

**What was not measured.** The exact word error on Bed016, Bmr028 and Bro021, which the scorer could
not compute in 16 GB. None of the new times inside the app: the figures are the app's code run on
the hybrid run's own files. Timing against boundaries marked by hand; from the distant microphone
its level is not established at all, for the offset above. Meetings the diarizer has not been
trained on. Any other distant microphone, room or meeting: these are twelve meetings in one room,
with one table microphone at one end. Whether the differences hold with the stretches that ICSI's
transcript does not cover cut out. Nothing was run twice.

**Marks.** Agent-run, 23 December 2026, on one RTX A5000. People's reference (ICSI's transcripts;
its word times were made by machine).

Agent-checked, 23 December 2026, by a second agent that was kept from this entry and from the first
one's figures, logs and scoring scripts. With a scorer of its own, calling MeetEval directly, and
the digit regions cut by the plan's rule as it read it, every row's figure with wrong speakers came
within 0.02 points (254 of 264 meetings' counts the same, none more than 15 errors apart), the exact
word error within 2 errors a meeting, and the by-order score within 0.07 points, where the two order
words of the same start differently. Its paired comparisons gave the same differences and counts:
Cohere's own times against Qwen3's aligner 0.33 points lower with wrong speakers on the headset mix
(0.21 to 0.51) and 0.52 from the distant microphone, on 12 of 12, and 0.16 and 0.29 lower in exact
word error, on 9 of 9, each with every meeting left out in turn. For FuseAlign against the aligner
on the headset mix its interval includes zero too, though 10 of 12 meetings are lower (sign test p =
0.039). With the digit regions kept the order is the same (13.35 % against 13.02 % on the headset
mix, 19.94 % against 19.38 % from the distant microphone). Its own matching of word times to ICSI's
gave the headset mix's shares within 1.5 points.

It built the reference of the first and the last meeting again from the annotations: every word with
a time of its own is the same in text and time but one, a word cut off that the reference keeps
whole; words without a time of their own are placed differently (up to 6.2 s for one speaker of
Bed006, a median of 10 to 19 ms in Bro027), and one pair of them is joined into one word. The hybrid
rebuilt from its own files is the run's on all 24 recordings. The variants keep SE-DiCoW's words
nearly, not exactly: of about 161,300 words, 29 or 30 are only in the hybrid as it is and up to 35
only in a variant, and with SE-DiCoW's words aligned one word differs and some recordings' voices
are numbered in another order, which the scores don't see. The timing passes timed the kept text;
the plan was last changed 345 s before the first transcript existed, and no transcript file was
changed after it was made. The distant channel is the one the rule names by the corpus's seating
chart, its decoded audio the corpus's file sample for sample in the two meetings looked at, a
different signal from the headset mix, not silent and not clipped.

Not checked: the exact word error on the three largest meetings, the timing from the distant
microphone, and the reference and audio of the other ten meetings. Not person-checked. The scripts
and every run's output, the check's included, are kept outside this repository.

### Word times for the hybrid, on the rest of the ICSI meetings

**Question.** [Word times for the hybrid, repeated on the ICSI
meetings](#word-times-for-the-hybrid-repeated-on-the-icsi-meetings) compared the hybrid as the app
runs it (A) with Cohere Transcribe's own times for its own words (B) and with Cohere timing
SE-DiCoW's words too (C) on 12 of the ICSI Meeting Corpus's 75 meetings. This entry repeats the
comparison of those three, every setting unchanged, on the other 63.

**Data.** The [ICSI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/icsi/) (CC BY 4.0; no sign-up;
not in this repository). Every meeting with words in its annotations that the earlier entry did not
use: 12 of the series Bed, 24 of Bmr, 19 of Bro, and Bdb001, Bns001 to Bns003, Bsr001, Btr001,
Btr002 and Buw001. None was chosen and none is left out. They last 17 to 103 minutes, 61.2 hours,
with 4 to 9 speakers in the reference. Each was taken twice, as before: the headset mix the site
offers, and one distant table microphone, 122.3 hours of audio in all. The earlier rule gives the
distant channel as `chanE`, and 60 of the 63 meetings' own channel lists agree. Three were decided
from the corpus's documentation before anything was downloaded: Bsr001 lists no `chanE`, though its
notes say that channel was recorded and is probably a table microphone, and `chanE` was taken; in
Btr001 and Btr002 `chanE` is a mock handheld's microphone, so the first of the table microphones by
name, `chanA`, was taken, whose place on the table is not documented. The distant figures are given
with and without those three.

What the earlier entry says of this data holds here. Nemotron 3 Diarization's card lists the whole
of ICSI among its training data, so no meeting here is unseen by the diarizer; that is the same for
A, B and C. People read strings of digits aloud in 53 of the 63 meetings; those regions are left out
of transcripts and references alike, and the scores were also made with them kept. Measured on the
audio alone before any transcription, the distant channel is 29 to 118 ms early against a headset
channel in 61 meetings and 9 and 15 ms late in two, and the headset mix is 9 to 48 ms early against
it in 17 meetings.

**Method.** The earlier entry's: A is the hybrid at `8051993` on one RTX A5000, each recording by
itself; B and C are rebuilt from A's kept files by the app's own code with Cohere's times. The plan
was written, with its time, before any of these recordings was transcribed; it fixed the order (the
headset mixes, then the distant channels, each in the order of the SHA-1 of the recording's name)
and that the whole list runs whatever the figures look like. Before anything new was scored, the
scoring was run on the earlier 24 recordings' kept files and gave every one of the earlier entry's
2,829 figures.

The score is the share of words wrong, missing, added or given to the wrong speaker (tcpWER, 5 s
collar, fillers dropped). The exact time-constrained word error, which counts no speakers, was
tried on every recording within the earlier limits (16 GB and five minutes for a transcript) and
finished for all three systems on 34 of the headset mixes and 33 of the distant recordings. The
by-order score (every speaker's words merged in order of start) is given for all. Paired differences
have two 95 % bootstrap intervals (10,000 resamples): one over meetings, and one over the corpus's
eight meeting series, a series' meetings drawn together. The same people meet again and again within
a series and a few cross between series, so groups that share nobody cannot be made, and with eight
series of very unequal size the second interval is coarse. A difference counts as shown only where
both intervals leave out zero.

**Result.** With wrong speakers counted, A / B / C, then B against A with its interval over meetings
and over series:

| | A / B / C, % | B against A, points | lower on |
|---|---|---|---|
| headset mix, 63 meetings | 14.13 / 13.87 / 13.82 | −0.26 (−0.30 to −0.22; −0.34 to −0.18) | 63 of 63 |
| distant microphone, 63 meetings | 19.61 / 19.18 / 19.14 | −0.43 (−0.50 to −0.37; −0.53 to −0.31) | 62 of 63 |
| distant, without Bsr001, Btr001 and Btr002 | 19.17 / 18.72 / 18.69 | −0.45 (−0.52 to −0.39; −0.57 to −0.35) | 59 of 60 |

- C against A: 0.31 points lower on the headset mix (0.27 to 0.35; 0.24 to 0.40), on 63 of 63, and
  0.47 lower from the distant microphone (0.41 to 0.54; 0.38 to 0.57), on 62 of 63. C against B:
  0.05 and 0.04 lower (0.03 to 0.07 and 0.02 to 0.07 over meetings; 0.02 to 0.11 and 0.01 to 0.11
  over series), lower on 39 and 32 meetings and higher on 7 and 14.
- One recording scored worse with B and C than with A: Bro025 from the distant microphone, 18.10 %
  against 19.19 % and 19.17 %, and 16.01 % against 17.38 % and 17.26 % in exact word error. The same
  meeting's headset mix scored better (13.49 % against 12.95 % and 12.87 %). The check below says
  why.
- By series, B against A on the headset mix: Bed 0.31 lower (16.29 to 15.98 %), Bmr 0.19 (13.08 to
  12.89 %), Bro 0.37 (12.55 to 12.18 %), the other eight meetings 0.19 (16.48 to 16.30 %). From the
  distant microphone: 0.47 (23.15 to 22.67 %), 0.38 (17.50 to 17.12 %), 0.60 (19.60 to 19.00 %) and
  0.28 (20.82 to 20.54 %).
- Exact word error, where it finished: 11.61 / 11.45 / 11.37 % on 34 headset mixes (B 0.17 lower,
  0.14 to 0.19; 0.13 to 0.21; on 33 of 34) and 15.32 / 15.06 / 14.98 % on 33 distant recordings
  (0.26 lower, 0.18 to 0.31; 0.21 to 0.29; on 32 of 33).
- With the digit regions kept: 14.39 / 14.13 / 14.09 % and 19.89 / 19.44 / 19.40 %, the same
  differences (B 0.26 and 0.45 lower, on 63 and 62 meetings).
- Read as one stream in order of start, C scored about three points lower than A and B: 20.25 /
  20.09 / 16.91 % on the headset mix and 23.21 / 22.96 / 20.20 % from the distant microphone, C
  lower than B on all 63 of each (3.18 lower, 2.75 to 3.61; 2.29 to 4.04; and 2.76 lower, 2.41 to
  3.10; 1.97 to 3.50). As in the earlier entry, that is the order of the words where people talk at
  once, not the words.
- Word times, headset mix. Starts within 50 ms of ICSI's own times, which a machine aligner made,
  A / B / C: 37.8 / 41.6 / 87.6 %; ends 36.6 / 40.4 / 86.8 %; starts within 20 ms 18.6 / 29.2 /
  67.9 %. Of the words matched, 62 % are SE-DiCoW's: the app's sharing of each segment's span by
  length put 11.4 % of them within 50 ms and Cohere 85.6 %. Of Cohere's own words, Qwen3's aligner
  put 81.0 % there and Cohere 90.8 %.
- Word times, distant microphone, as measured. Starts within 50 ms 31.5 / 34.4 / 69.8 %, ends 23.6 /
  30.6 / 62.1 %, starts within 20 ms 14.0 / 12.3 / 29.3 %. B's 1.8 points under A within 20 ms is
  not shown (−2.7 to −0.8 over meetings, −3.4 to +0.3 over series). Of SE-DiCoW's words 11.6 % were
  within 50 ms with the app's sharing and 70.9 % with Cohere; of Cohere's own, 60.9 % with Qwen3's
  aligner and 68.1 % with Cohere.
- The plan also gave the agreement with each recording's measured lag taken off the transcript's
  times: starts within 50 ms 36.7 / 41.1 / 85.9 % on the headset mix and 30.1 / 40.2 / 75.2 % from
  the distant microphone. The check below found that correction unsound, so the figures as measured
  are the ones to read.
- The worst recordings. Bro019 from the distant microphone scored 54.96 % with wrong speakers and
  14.74 % in exact word error, where its headset mix scored 12.51 %. Bed003 scored 36.82 % on the
  headset mix and 51.56 % from the distant microphone, and Bed008 39.62 % and 42.69 % (33.68 % and
  40.93 % in exact word error). The diarizer's voices were more than the reference's speakers in 13
  headset mixes and 23 distant recordings and fewer in 9 of each; it gives at most eight, and six
  meetings have nine speakers. The check below says what lies behind these.
- With the earlier 12, all 75 meetings: 13.97 / 13.70 / 13.65 % on the headset mix and 19.63 /
  19.18 / 19.14 % from the distant microphone.
- No pass failed and none ran out of memory. The hybrid took 5.0 minutes for an hour of audio and
  Cohere's timing pass 1.3 minutes, with a peak of 12.1 GB.

**What was not measured.** The exact word error on the 29 headset mixes and 30 distant recordings
where the scorer did not finish, which are the meetings with most speakers. Timing against
boundaries marked by hand. Meetings the diarizer has not been trained on: none of ICSI is. The new
times inside the app: B and C are the app's code run on the hybrid run's own files. Any other room.
Nothing was run twice.

**Marks.** Agent-run, 28 and 29 December 2026, on one RTX A5000. The figures are the output of a
script with no judgment in it, written before the recordings ran. The session that directed the run
counted the recordings lower and higher again from the run's records of each recording. People's
reference (ICSI's transcripts; its word times were made by machine).

Agent-checked, 29 December 2026, by a second agent kept from the figures, the scoring's logs and the
scoring scripts. Its own scorer first gave the six figures of the earlier entry that the plan names.
From the corpus's own files it found the 63 to be the corpus's 75 meetings less the earlier 12, each
meeting's distant channel to be the run's in 63 of 63, and the plan's account of who speaks in which
series to hold. It built all 63 references again: the digit regions are the same, and after
normalizing 18 of 647,934 words differ; words without a time of their own are placed differently, up
to 11.6 s. Scored against its own references every system's figure moves by 0.03 points and no
difference between systems moves. The decoded audio of 22 recordings is the corpus's file sample for
sample, each distant recording a different signal from its mix, and none silent.

With its own scorer, 354 of the 378 counts of errors with wrong speakers (a recording and a system
each) are the run's and none is more than 15 errors apart; every pooled figure is within 0.01
points. cpWER is the same throughout, and the by-order score within 0.27 points for a recording and
0.08 pooled. Its paired changes with wrong speakers are the run's to 0.01 points, intervals
included, with the same counts of meetings lower and higher but for one tie in C against B. The
exact word error finished for it on 33 meetings of each microphone, one headset mix fewer than for
the run; where both finished it is within 0.03 points for a recording, and pooled over its 33 it is
11.60 / 11.43 / 11.36 % and 15.32 / 15.06 / 14.98 %. Its own matching of word times, which pairs up
to 15 % more or fewer words in a recording, gave the headset mix's shares within 1.3 points and the
distant microphone's within 3.3: for C from the distant microphone 72.8 % of starts within 50 ms
where the run has 69.8 %, and up to 6.4 points apart for one recording.

The plan was last changed six seconds before its trial started, which was the queue's first
recording and was not run again; no output of a new meeting is older than the plan. All 126
recordings are present for every system, every pass ran once and ended without error, the order is
the plan's in 126 of 126, and A rebuilt from its own files is A as the app ran it, word, time and
speaker, in 126 of 126.

It found four things the figures do not show by themselves.

B and C do not keep exactly A's words. C's words are B's. But of A's 1,335,163 words B lacks 2,806
(2,491 of them Cohere's, 4 SE-DiCoW's, the rest of no recorded source) and has 1,436 that A lacks:
Cohere's times change which of its words the join drops, as on AMI.

The one recording that scored worse. At the very start of Bro025 from the distant microphone Cohere
Transcribe wrote one word 158 times where the reference has it four times. With Qwen3's times the
repeats are spread over nine seconds and the join keeps 84; with Cohere's own times all 158 have the
same start and all are kept, in B and in C. All of the recording's added errors are insertions in
its first ten minutes, and its voices are the same in all three. The session that directed the run
counted the same 84 and 158 in the kept transcripts. In the earlier entry's Bmr001 a run of repeats
went the other way: 35 kept with Qwen3's times and 9 with Cohere's.

The worst recordings. In Bed003 the corpus's transcript ends at 58 minutes of a 73-minute recording,
and in Bed008 one speaker's transcript thins out while the recording goes on; what the systems wrote
there counts as added words for all three alike. Over the 126 recordings 9,059 of A's words lie more
than 5 s after the reference's last word. In Bro019 from the distant microphone the words are mostly
right (19.1 % by order) and given to the wrong voices: three people are split over two voices each
and two share one. Bsr001 has nine people and eight voices. B and C change these recordings about as
they change the others.

The lag correction. Taking each recording's measured lag off makes the agreement worse on the
headset mix: in the meetings measured as early, C's starts already lie on ICSI's times, and
Bmr025's share within 50 ms falls from 90.0 to 56.2 %. From the distant microphone it overcorrects
in some meetings. So the lag measured against one headset channel is not the offset of ICSI's word
times, and the figures with it taken off are not a better estimate; the earlier entry's are made the
same way.

Not checked: the scores with the digit regions kept, intervals for the exact word error, and the
audio of the other 104 recordings. Its reference builder is the earlier check's code, so its reading
of the reference rules is not a third one. Not person-checked. The scripts and every run's output,
the check's included, are kept outside this repository.

### Word times against boundaries known from the signal

**Question.** [Word times and other speech models for the
hybrid](#word-times-and-other-speech-models-for-the-hybrid) compared three ways of timing the
hybrid's words with AMI's word times, which a machine aligner made. This entry asks how close the
same three come to boundaries known from the signal itself:
the start of the first word and the end of the last word of an utterance placed at a known sample
with digital silence around it. It asks it for one voice at a time and for two voices at once.

**Data.** LibriSpeech `test-clean` (CC BY 4.0, <https://www.openslr.org/12>; not in this
repository): read English, one reader at a time, close microphone. Of its utterances 4 to 20 s
long, sorted by id, 240 at even spacing (all 40 readers) for the first part; for the second, 240
more from 16 readers, as 120 pairs of two different readers. The choice was fixed by position in
the list before anything ran. LibriSpeech may be in the training data of some of these models;
that was not checked.

**Method.** The truth is a rule on each clean file: in 10 ms frames, speech is a frame within
35 dB of the file's loudest frame and at least 12 dB over its floor (the quietest 5 % of frames),
three frames in a row. A second rule (45 dB, 6 dB) says how sure that is: a boundary is "sure"
where the two rules agree within 20 ms and neither is within 50 ms of the file's edge. That left
115 of 240 starts and 81 of 240 ends sure in the first part, 138 and 86 in the second. Every
figure is given over all boundaries and over the sure ones. Twenty boundaries were read frame by
frame before any system ran: the sure ones are a jump of 10 to 30 dB within one or two frames; the
unsure ones a sound dying away, a breath or noise before the speech, or a noisy file.

- One voice: the 240 utterances in list order in four recordings of about ten minutes, with digital
  silence of 0.3, 0.6, 1.0 and 2.0 s in turn between them.
- Two voices: four recordings of six to eight minutes, four readers and 30 pairs each. In a pair
  the second utterance's speech starts 1, 2 or 3 s before the first one's ends, and the two clean
  signals are added sample by sample. This is a synthetic mix with no room in it.

The hybrid at `8051993` ran on each recording on one RTX A5000 (H0: Qwen3-ForcedAligner for
Cohere Transcribe's words, SE-DiCoW's words sharing each segment's span by length). As in the
earlier entry, the app's own code then rebuilt the transcript from that run's files with Cohere
Transcribe's own word times (H1) or FuseAlign multilingual v2's (H3) for Cohere's words, and with
SE-DiCoW's words aligned over each segment's own span by the same model (H2 with Cohere, H4 with
FuseAlign). Settings were those of the earlier entry; nothing was tuned. Fed the run's own aligner
output, the rebuild gave the run's transcripts word for word.

A boundary counts when the transcript has the utterance's first (last) word right, as a single
token, by an edit-distance alignment of the harness's normalized tokens; with two voices each
utterance is matched within the transcript voice that has most of its words. The error is the
word's start (end) minus the truth. Paired intervals are 95 % bootstrap intervals over utterances
(over pairs in the second part), 10,000 resamples. The plan with these rules was written before
any system ran.

**Result.** One voice at a time, 231 starts and 234 ends counted for each system (all boundaries /
sure ones):

| | starts: median error | within 20 ms | within 50 ms | within 100 ms | ends: median error | within 20 ms | within 50 ms | within 100 ms |
|---|---|---|---|---|---|---|---|---|
| H0, Qwen3's aligner | 35 / 33 ms | 34.6 / 31.9 % | 63.2 / 65.5 % | 84.4 / 92.9 % | 47 / 28 ms | 28.6 / 38.5 % | 53.4 / 74.4 % | 80.3 / 96.2 % |
| H1, Cohere's own times | 26 / 26 ms | 30.3 / 28.3 % | 78.8 / 87.6 % | 86.1 / 95.6 % | 24 / 20 ms | 41.9 / 52.6 % | 74.4 / 94.9 % | 84.2 / 98.7 % |
| H3, FuseAlign | 31 / 25 ms | 32.5 / 38.9 % | 75.3 / 85.8 % | 86.1 / 95.6 % | 29 / 18 ms | 37.2 / 56.4 % | 69.7 / 91.0 % | 82.5 / 97.4 % |

On the same boundaries, the share within 50 ms is higher than H0's by 15.6 points for H1 (95 %
interval 10.4 to 20.8) and 12.1 for H3 (6.5 to 17.7) at starts, and by 20.9 (15.4 to 26.9) and
16.2 (10.3 to 22.2) at ends; over the sure boundaries by 22.1 and 20.4 at starts and 20.5 and 16.7
at ends, every interval clear of zero. H1 is ahead of H3 by 3.5 points at starts (interval 0.0 to
6.9) and 4.7 at ends (1.3 to 8.5); over the sure boundaries by 1.8 and 3.8, both intervals
including zero. Within 20 ms the three are close and H0 is not behind at starts; within 100 ms
they are level. Qwen3's aligner gives times in 80 ms steps, Cohere's in 10 ms, FuseAlign's in
1 ms. The length of the silence made no steady difference. One boundary in 465 was an aligner's
gross miss (H0, a first word 3.7 s early); three more were over 0.5 s off for every system alike,
at unsure boundaries where the rule is wrong. Word error against LibriSpeech's transcripts: 1.29 %
(H0), 1.26 % (H1, H3). The diarizer heard two voices at once for about 0.2 s in these one-voice
recordings, and 64 of 5,613 words came from SE-DiCoW.

Two voices at once (a synthetic mix with no room in it): 96 % of the transcript's words came from
SE-DiCoW, because the join keeps whole every SE-DiCoW segment that touches an overlap and its
segments here are whole utterances. So H1 and H3 differ from H0 at fewer than one boundary in
twenty and their figures are H0's; this part measures SE-DiCoW's words shared by length (H0) against
aligned (H2, H4). Median error, and share within 50 ms over all / sure boundaries:

| | first utterance's start (outside the overlap) | second's start (inside) | first's end (inside) | second's end (outside) |
|---|---|---|---|---|
| H0 (H1 and H3 within 3.3 points) | 60.0 ms; 31.2 / 40.3 % | 70.0 ms; 18.2 / 19.7 % | 54.9 ms; 49.1 / 70.0 % | 65.0 ms; 40.4 / 57.5 % |
| H2, Cohere aligns SE-DiCoW's words | 15.0 ms; 90.1 / 95.2 % | 47.6 ms; 54.5 / 66.7 % | 85.0 ms; 33.3 / 42.5 % | 25.0 ms; 70.2 / 90.0 % |
| H4, FuseAlign aligns them | 27.0 ms; 79.3 / 87.1 % | 50.5 ms; 50.0 / 56.1 % | 39.0 ms; 60.2 / 72.5 % | 31.5 ms; 68.4 / 92.5 % |

Sharing by length put starts a median 60 ms early and ends 50 to 62 ms late, and 8 % of the first
starts and 5 % of the second ends more than 0.5 s off, most of them where SE-DiCoW wrote one
segment across two utterances of a reader and the silence between. Aligning removed those (none
over 0.5 s off outside the overlap). Against H0 on the same boundaries, within 50 ms: H2 +58.6
points (interval 49.5 to 67.6) and H4 +47.7 (38.7 to 56.8) at first starts; +36.4 (27.3 to 45.5)
and +31.8 (21.8 to 41.8) at second starts; +29.8 (19.3 to 40.4) and +28.1 (18.4 to 37.7) at second
ends. At the first utterance's end, under the second voice, H2 was worse than H0 by 15.7 points
(1.9 to 28.7), ending the word early (mean 106 ms), and H4 was 11.1 points better with an interval
that includes zero (−0.9 to 23.1). H2 was ahead of H4 at first starts by 10.8 points (4.5 to
17.1), H4 ahead of H2 at first ends by 26.9 (15.7 to 38.0); the other two kinds' intervals include
zero. Word error against the four readers' transcripts: 4.15 % for H0, H1 and H2, 5.28 % for H3
and H4; with wrong speakers counted 4.14 and 5.26 %. With FuseAlign's times 64 more of Cohere's
words fell outside SE-DiCoW's kept segments and were written a second time.

No run failed and no aligner fell back. FuseAlign found 12 of Cohere's words absent in the
two-voice recordings and none with one voice.

**What was not measured.** Boundaries inside an utterance: only first-word starts and last-word
ends, which sit beside silence or beside one other voice. Anything but read speech from a close
microphone; the overlaps are a sum of two clean signals, with no room, so the two-voice figures
say nothing certain about a real meeting. The truth is an energy rule, not a person's mark: half
the starts and two thirds of the ends are unsure by its own test, and on the sure ones every
system's starts are about 12 ms before it and ends 21 to 31 ms after it, so the rule may sit a
little inside the word and the shares within 20 ms depend on it most. The two-voice part does not
test the aligner of Cohere's words. Boundaries marked by hand were not measured: every English set
found with hand-marked word boundaries is non-commercial, paid or behind a registration (TIMIT and
its NLTK sample, Buckeye, KED TIMIT, L2-ARCTIC) or could not be read (DoReCo's English set), and
none was downloaded. Not measured either: Qwen3's aligner on SE-DiCoW's words, the new times
inside the app, speed and memory.

**Marks.** Agent-run, 23 December 2026, on one RTX A5000. The reference boundaries are a rule on the
signal, not a person's marks; the transcripts are LibriSpeech's. The agent that ran it read twenty
of the boundaries frame by frame, and the 22 boundaries some system had more than 0.5 s off (the 18
two-voice ones as a list, seven of them word by word).

Agent-checked, 23 December 2026, by a second agent that was kept from this entry and from the first
one's figures and scoring scripts. It made the truth again from the clean files by the plan's two
rules: every edge of the 480 utterances and every mark of sure or unsure is the list's, reading the
floor's "quietest 5 %" as rounded to the nearest frame (rounded down, 12 utterances differ, by up to
80 ms, and no figure moves by more than 5.5 points). The plan's rule gives the same utterances and
pairs from the corpus. For every twelfth utterance and pair, 40 utterances, the clean file sits at
the listed sample exactly: the one-voice recording equals it sample for sample, and the two-voice
recording less its two clean files is zero. With its own matching it counted four more starts and
three more ends with one voice (235 and 237), and every share within 50 ms came within 0.3 points of
the table's with one voice and 1.4 with two. Its paired differences are the entry's: Cohere's own
times against Qwen3's aligner 15.7 points higher at starts (10.6 to 21.3) and 20.7 at ends (15.2 to
26.2); Cohere aligning SE-DiCoW's words 15.6 points worse at the first utterance's end (2.8 to 28.4)
and better at the other three kinds; one interval differs in whether it reaches zero (Cohere's own
times ahead of FuseAlign's at starts with one voice, 0.4 to 6.8 where the entry has 0.0 to 6.9).
Word errors came out the same.

Not person-checked. The scripts and every run's output, the check's included, are kept outside this
repository.

### Word times against known boundaries, repeated on the rest of test-clean and on test-other

**Question.** [Word times against boundaries known from the
signal](#word-times-against-boundaries-known-from-the-signal) found one result against timing
SE-DiCoW's words with Cohere Transcribe (C): at the end of the first voice, while a second voice is
still talking, C put 33.3 % of 108 ends within 50 ms of the signal's boundary and the engine as it
is (A) 49.1 %. The other kinds of boundary favoured C, and with one voice at a time Cohere's own
times for its own words (B) were ahead of A. The samples were small. This entry repeats the test,
every rule unchanged, on several times as many utterances and on a second set of harder readers,
to see whether that result holds, grows, gets smaller or goes away.

**Data.** LibriSpeech (CC BY 4.0, <https://www.openslr.org/12>; not in this repository): read
English from LibriVox's public-domain audiobooks, one reader at a time, close microphone. Set 1 is
every utterance of `test-clean` 4 to 20 s long that the earlier test did not use (1,278 utterances,
40 readers). Set 2 is every utterance of `test-other` 4 to 20 s long (1,872, 33 readers; the corpus
says this speech was "automatically selected to be more "challenging" to recognize"), downloaded
with its published checksum. Each reader's utterances were split by a rule fixed before anything
ran: blocks of fifteen (the earlier test's unit) went to the two-voice part, four readers to a
recording, and the rest to the one-voice part. That gave 480 pairs (2.0 h) and 318 single
utterances (0.8 h) in set 1, and 780 pairs (3.1 h) and 312 utterances (0.8 h) in set 2. No model
card lists either test part as training data: the diarizer's card lists LibriSpeech's training
part, SE-DiCoW's lists LibriSpeech mixtures without saying which part, and Cohere's and Qwen3's name
no corpus. That is the same for all three systems, which differ only in who times the words.

**Method.** The same as the earlier entry. The truth is an energy rule on each clean file, and a
boundary is "sure" where a second, looser rule agrees within 20 ms. In the one-voice part the
utterances are placed with digital silence between them. In the two-voice part the second
utterance's speech starts 1, 2 or 3 s before the first one's ends, and the two signals are added
sample by sample, with no room in the mix. A is the hybrid at `8051993`, run on one RTX A5000. B
and C were rebuilt from A's kept files by the app's own code: B retimes Cohere's words with
Cohere's own times, and C also has Cohere time SE-DiCoW's words over each segment's span. Nothing
was tuned. Before anything new was scored, the scoring was run on the earlier test's kept output
and gave every one of its figures exactly. Paired differences in the share within 50 ms have two
95 % bootstrap intervals, one over pairs (or utterances) and one over readers, since a reader's
utterances share a voice. The plan fixed beforehand that the answer would come from set 1's new
boundaries alone, judged on the interval over readers. It would read "holds" if that interval lay
below zero and contained the earlier −15.7 points, "grows" or "smaller" if it lay wholly beyond or
short of −15.7, and "gone" if it contained zero.

**Result.** Within 50 ms, all counted boundaries, as A / B / C, then C − A with its interval over
readers (B − A in the one-voice rows):

| | set 1, test-clean | set 2, test-other |
|---|---|---|
| two voices, first start (outside the overlap) | 25.7 / 29.5 / 79.6; +53.8 (+45.4 to +62.1) | 33.7 / 35.2 / 81.2; +47.3 (+40.8 to +53.9) |
| second start (inside) | 18.9 / 18.9 / 56.5; +37.6 (+30.8 to +45.0) | 24.4 / 24.4 / 59.5; +35.2 (+28.5 to +41.8) |
| first end (inside) | 52.3 / 52.3 / 34.5; −17.8 (−27.1 to −7.5) | 46.2 / 46.2 / 39.6; −6.6 (−14.2 to +0.9) |
| second end (outside) | 44.5 / 47.6 / 72.8; +28.1 (+20.4 to +35.9) | 41.9 / 43.6 / 63.8; +21.9 (+16.2 to +27.7) |
| one voice, starts | 69.5 / 76.5 / 77.2; B − A +7.0 (+3.0 to +11.0) | 62.0 / 70.2 / 70.2; +8.2 (+3.2 to +13.8) |
| one voice, ends | 53.2 / 70.2 / 70.9; B − A +17.1 (+12.0 to +22.4) | 44.3 / 63.2 / 63.2; +18.9 (+12.6 to +26.5) |

The first-end result **holds** on set 1. There are 444 new boundaries from 36 readers, and the
interval over pairs is −24.1 to −11.7. The earlier 108 boundaries on their own, resampled by their
16 readers, gave −33.9 to +1.8, which is not clear of zero. On set 2, by the same rule, the result
is **gone**: the interval over readers reaches +0.9, though the one over pairs (−11.7 to −1.5) does
not reach zero. On the sure first ends alone the gap is about the same in both sets: −23.6 and
−22.6 points, both intervals clear of zero. The other three two-voice boundaries favour C in both
sets by 22 to 54 points. B's one-voice gain at ends holds, and its gain at starts is smaller than
before, though still clear of zero.

Every first end here is a word SE-DiCoW wrote, so B equals A there, and A's end is SE-DiCoW's own
segment end. At every kind of boundary C moves SE-DiCoW's segment edges inward. Where a segment's
edge sits in silence and is too wide, that helps. At the first voice's end under the second voice,
SE-DiCoW's segment already ends close to the truth: A is a mean 31 ms late in set 1 and 23 ms late
in set 2. There C ends a median 130 ms and 90 ms earlier than A, against 50 ms at an end in
silence, and at no first end is it more than 50 ms later than A. One reading, not measured, is
that Cohere's alignment does not give the first voice the tail of its last word while another voice
is over it. The gap does not change steadily with the overlap's length. Word error with two voices
was 2.99 / 2.90 / 2.74 % (set 1) and 6.25 / 6.07 / 6.02 % (set 2). With one voice it was the same
for all three: 2.24 % and 2.17 %.

**What was not measured.** Boundaries inside utterances; anything but read speech from a close
microphone; real overlaps (these are sums of two clean signals); a person's marks, since the truth
is an energy rule and more than half the boundaries are unsure by its own test; why C's first ends
are early, which is a reading of the pattern; any widening of SE-DiCoW's spans before timing (not
tried, since nothing was tuned); B in the two-voice part, where nearly every boundary word is
SE-DiCoW's; FuseAlign; speed and memory; whether these readers are in any model's training data.

**Marks.** Agent-run, 28 December 2026, on one RTX A5000, with the rules and the verdict rule fixed
in a plan written before any new recording was made. Run as a control first, the scoring gave the
earlier test's figures exactly. The agent that ran it read 18 of the 193 boundaries that some system
had more than 0.5 s off word by word, the first five of each part. Its closer look at first ends was
written after set 1's transcripts existed, and is a description, not a planned test.

Agent-checked, 28 December 2026, by a second agent that was kept from this entry, from the first
one's figures and from its scoring scripts. It made the selection again from the corpus by the
plan's rules, and all 1,890 list rows and all 52 recordings are the run's. It made the truth again
from the clean files, and all 12,600 edges and every mark of sure or unsure are the list's. Every
recording, rebuilt from the clean files, equals the made audio sample for sample. With its own
matching of words to boundaries it counted up to 13 more boundaries of a kind (450 and 663 first
ends where the entry has 444 and 651). Every share within 50 ms came within 1.0 point of the run's
(1.2 on sure boundaries) and every paired difference within 0.7 points (1.3 on sure). At first ends
it has C 17.6 points worse than A in set 1 (−26.7 to −7.5 over readers) and 6.5 worse in set 2
(−14.1 to +1.0), and 23.2 and 22.9 worse on the sure ones, both clear of zero: the same verdicts by
the plan's rule. The table's other ten intervals over readers lie on the same side of zero in both.
Its word-error counts are the run's in 11 of the 12 and one error apart in the twelfth (C, set 2,
two voices: 2,081 against 2,082 of 34,602 words).

It found the plan last changed 26 s before the audio was made and three minutes before the first
transcript was written; every recording present for every system; A rebuilt from its own files equal
to the app's run in all 71,752 words, times and voices; C's words exactly B's; and B's words
different from A's in 128 of Cohere's words (63 added, 65 missing), because Cohere's times decide
which of its words fall inside SE-DiCoW's spans. The truth lies on a 10 ms grid, so many errors are
exactly 50 ms: both counts take such an error as within, with a tolerance for rounding, and a count
without one moves a share by up to 4.5 points. Three things the plan does not account for: a few
words (10 in A) carry neither model's mark as their source; the diarizer gave five to eight voices
in every one-voice recording and in one two-voice recording of four readers; and SE-DiCoW ran in
only one of the one-voice recordings.

The session that directed both agents compared their figures by script, which is where the
differences above come from, and counted the table again from the run's kept boundary records: all
twelve rows, the intervals over pairs at first ends and the earlier 108 boundaries resampled by
reader are as the entry gives them. The earlier 108 first ends and set 1's 444 together give C 17.4
points worse than A (−26.1 to −8.3 over 40 readers).

Not checked by the second agent: whether a pass was run again for lack of GPU memory (the first
agent reports none), and the boundaries more than 0.5 s off. Not person-checked. The scripts and
every run's output, the check's included, are kept outside this repository.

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
speed it was recorded: a median of 1.0 s and 1.8 s at worst. The figures are in
[desktop/README.md](../desktop/README.md#models). With Qwen3-ASR 1.7B on a GPU it has been
measured only in a cluster, by `desktop/tools/two_people_check.py`'s own measure, with the clip
again and again from a browser's fake microphone and another person's jobs on the processor
beside it: a median of 1.0 to 1.3 s after each line's end, 5.6 s at worst
([The server on a GPU, in a cluster](#the-server-on-a-gpu-in-a-cluster)).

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

## Talking at once

**Question.** Where somebody starts to speak while somebody else is in the middle of speaking
(the desktop's [Talking at once](../desktop/README.md#talking-at-once)): from one distant
microphone, a diarizer's turns and a transcript's words, how many of those places can be found,
how well what came of them (who stopped) is told, how well each person's counts come out, and
how far "louder than their usual level" can be told from one microphone.

**The definition** (`desktop/audiocool_desktop/talkover.py`). A voice's speech is its turns,
pauses of up to 1 s closed. A place is where voice B starts while voice A is speaking, A having
started at least 300 ms before and going on at least 200 ms after B's start, unless every word B
says from there until B next pauses for more than 1 s is on a list of backchannels (31 words
such as "yeah", "mm-hmm", "right" and "okay", many of them spellings of one sound, with
hesitations such as "um" and "uh", and five pairs such as "all right") or B has no words there.
Where several are speaking, A is the one who started first. What came of it: "took" where A
stopped within 2 s and B went on at least 1 s after; "tried" where B stopped within 2 s and A
went on at least 1 s after; "both" otherwise. B's level while both spoke is the sound's power
less A's power over up to 3 s just before (A alone), against B's usual level when alone (the
median of B's alone stretches of 300 ms or more, the background taken off); "louder" is 6 dB or
more above it. No level is given for an overlap of under 300 ms, where A wasn't heard alone for
at least 200 ms in the 3 s before, or where the sound didn't rise by 0.5 dB when B came in.

**What it rests on.** Conversation analysis tells overlaps that are no bid for the floor
(continuers such as "mm hm", terminal overlap at a sentence's last syllable or so, choral
laughter) from those that start in the middle of somebody's turn (Schegloff 2000, Language in
Society 29(1):1-63, which also finds most overlaps resolved within about three syllables, and a
speaker who got louder dropping back once it is; the kinds of onset are Jefferson's, 1986, read
here only as later papers describe them). What makes an incoming competitive is raised pitch and
loudness together (French and Local 1983, J. Pragmatics 7(1):17-38, as Truong 2013 reports it),
and people labelling AMI's overlaps as competitive or not agree only at an alpha of 0.30 (Truong
2013, Interspeech); hence counts and the words, and no verdict. Two people starting within about
300 ms of each other started together (Yang and Heeman 2007, NAACL), and 200 ms is about the
fastest anybody reacts in speech (Heldner and Edlund 2010, J. Phonetics 38(4):555-568). The
outcomes follow Gravano and Hirschberg's simple interruptions and butting-in (2012, Interspeech).
No source gives a threshold in dB for "louder". A study that measures loudness in AMI's overlaps
normalises it by each speaker's own level (Truong 2013: each speaker's intensity, with its other
acoustic features, as z-scores over that speaker's speech; Kurtić, Brown and Wells 2010,
Interspeech, likewise normalise speech rate and pauses by the speaker's talk out of overlap),
which is what B against B's usual level does here.

**Data.** AMI: the same four development and twelve test meetings as [Meetings, on the
desktop](#meetings-on-the-desktop) (ES2004, IS1009, TS3003 and EN2002: the "a" meetings for
choosing, b to d for the figures), by the distant microphone (`Array1-01`); each person's headset
for the level only (63 files: `Headset-0` to `-3`, but for EN2002c, whose three people are on
channels 1 to 3, `Headset-1` to `-3`; its `Headset-0` is silent); the manual annotations 1.6.2,
words with their times and speakers and, for the ES, IS and TS meetings (EN2002 has none), the
dialogue acts, whose `bck` marks a backchannel. ICSI: the 12 validation and 12 test meetings of
MRDA's split as kept by [MRDA-Corpus](https://github.com/NathanDuran/MRDA-Corpus) (Shriberg et
al. 2004's sets, with the two meetings they left out added, one to each), the words with their
times and speakers and MRDA's labels: `%-` an act cut off, `%--` abandoned, `fg` a floor
grabber, `b` a backchannel. ICSI's channels, its distant microphones among them, are in a
compressed format the desktop's environment doesn't decode (only a mix of the headsets is
offered as WAV), so ICSI was used without audio and without a model.

**Method.**

- *The reference*: `talkover.find`, with the app's rules and word list, on AMI's manual words,
  each word a turn of its speaker's, with the distant microphone's level.
- *The systems*: `talkover.find` on Nemotron 3 Diarization's segments as the turns (from the
  run in [Meetings, on the desktop](#meetings-on-the-desktop)), with the words of (a) the first
  row there, SE-DiCoW where the diarizer hears two people at once and Cohere Transcribe 2.0
  elsewhere, each word with the diarizer's speaker; (b) Cohere Transcribe 2.0 alone, one stream
  of words given to the diarizer's voices as the app gives a model's words to voices
  (`turns.by_voice`). The diarizer's voices are mapped to AMI's speakers one to one by the most
  speech in common. These are the outputs of the benchmark's runs, not of the app's jobs; the
  app's own way of reading a recording's turns and words (`talkover.inputs`, given (a) in the
  shape the `hybrid` engine gives a transcript: one voice's words to a line, the diarizer's
  voices numbered as its lines) finds the same places in them, all 1,822 of the sixteen
  meetings. Of those, the page counts and marks the 1,819 at which both people have words in
  the transcript within about 3 s of the start (`talkover.marks`); the figures here are of all
  the places found. (c) The `hybrid` engine's own jobs on the same recordings: each recording
  imported as the desktop imports a file, its job's result kept as the job keeps it, the places
  found as the server finds them between jobs (`App.see_to_talkover`) and counted as the page
  counts them.
- *Matching*: a system place is a reference place where B's starts are within 500 ms of each
  other and B and A are the same people, one to one, nearest first ("whoever the people": the
  starts alone).
- *Per person*: for each person in each meeting, how often they started over somebody, were
  started over, and "took"; the reference's counts against the system's, Pearson's r over all
  47 people of the twelve meetings, and within meetings (each meeting's mean taken off).
- *The word list* against AMI's `bck` acts: every stretch of B's that starts while somebody
  else's speech is going on, whether or not it is a place, is AMI's backchannel where every word
  of it is in a `bck` act (the nine test meetings that have acts).
- *Level*: the same measure on B's own headset (B's power while both spoke less what of A the
  headset heard just before, against B's usual level on that headset) is the truth for the
  figure and for "louder", at the places with a figure from both; for a system, at the places
  found in both, against the reference place's headset figure.
- *ICSI*: the reference definition on ICSI's word times, set against MRDA's labels: for each
  outcome, how often A's act (that of A's word going on at B's start) is marked cut off; and of
  the acts marked cut off in which somebody else's speech starts between 300 ms after the act's
  first word and its end, how many are found as a place, with the last of those people as B and
  the act's speaker as A, within 500 ms of that start, and how many as "took". The word list
  against `b`. A word that ICSI's alignment gave no time of its own is left out unless it lies in
  a group of words that share one span (a word with only a start, words with none, a word with
  only an end), and a word with only a start whose group never closes is given no length: given
  its neighbours' times, such a word would span the whole gap to the next aligned word.
- *Choosing on development meetings only.* The pause closed in a voice's speech, on AMI's four
  development meetings: with the other rules as chosen, 300 ms found far fewer places than the
  reference (282 against 436, F 36 %); 1 s, F 60 %; 2 s scored a little higher, 65 %, but makes
  "while A was speaking" "while A was holding forth". How far A must go on past B's start, on
  ICSI's development meetings: A's act is marked cut off at 18 to 23 % of the places where A went
  on 200 ms to 1 s past B's start, against 9.5 % under 200 ms and 8.7 % at 2 s or more; 200 ms
  gave F 27 % against MRDA's cut-offs (the harmonic mean of the share of "took" places whose A's
  act is marked cut off and the share of cut-off acts found as "took"), 500 ms 19 %. The 6 dB,
  from AMI's development headsets: a person's level over the first 300 ms of a stretch they start
  with nobody else speaking is no more than 3 dB above their usual level three times in four
  (74 %), and no more than 6.5 dB above it nearly nine times in ten (88 %; 283 such starts). The
  word list from the words of the development meetings' `bck` acts, with the spellings speech
  models write. The figures in this item are the check's (see Marks), with the rules as frozen
  and the ICSI error below fixed; the first figures were taken with earlier rules, or with that
  error, or weren't kept with their scripts, and led to the same choices.
- *Frozen first.* The rules, the word list and the module's SHA-256 were written down at 03:24
  UTC on 13 December 2026, before any test meeting was scored, and the test meetings were scored
  once. The module grew afterwards by what the desktop needs around `find` (reading a session,
  keeping what was found, the transcript's marks); the test meetings scored again with the
  finished module gave the same output, line for line, for AMI and for ICSI. The test meetings'
  level and ICSI figures were scored again after the check found two errors in the scoring
  (EN2002c's headsets taken in the speakers' order; ICSI words with no time of their own given
  the gap to the next word), with the rules unchanged and the module as committed.

**Results**, AMI's twelve test meetings: 1,695 places in the reference.

| Words, with Nemotron 3 Diarization's turns | Precision | Recall |
|---|---|---|
| SE-DiCoW where two speak at once, Cohere Transcribe 2.0 elsewhere | 68.6 % | 59.4 % |
| the same, whoever the people | 76.4 % | 66.1 % |
| Cohere Transcribe 2.0 alone, one stream given to the voices | 66.5 % | 43.4 % |
| the same, whoever the people | 74.7 % | 48.7 % |

- *What came of it*, at the places found in both: the same at 83.6 % (842 of 1,007; Cohere
  alone 83.9 %). "Took" and "tried" were almost never swapped (3 and 5 places); most
  disagreements were "both" against one of the others.
- *Per person and meeting* (47 people), the combination: started over somebody r 0.97 (0.90
  within meetings), the counts 6.0 apart on average on a mean of 36.1 (the system's mean 30.9);
  started over r 0.96 (0.91); "took" r 0.95 (0.91), 2.5 apart on a mean of 12.2.
- *The word list* against `bck`: precision 72.5 %, recall 93.7 % (over the places' own
  stretches alone, 75.1 % and 93.8 %). Of what it calls a backchannel and AMI doesn't, 189 of
  296 stretches are AMI's assessments (`ass`: "yeah, right").
- *Level*: a figure at 64 % of the reference's places and 60 % of the combination's. Against
  B's headset, with the reference's turns: r 0.70, "louder" right at 62 % of the places it was
  said and said at 78 % of the places the headset had louder (1,082 places with a figure from
  both; the headset had 24 % louder). With the combination's: r 0.69, 58 % and 68 % (627
  places). On A's own headset, A's level while both spoke, the background taken off, was at the
  median 0.6 dB below what it was just before, but 3 dB or more above it at 26 % of the 1,435
  places where it could be measured: one microphone gives that to B.
- *The reference's own times*: AMI's word times have 377 words of over 2 s in the test meetings
  (the longest 13.2 s). With those left out, the reference has 1,631 places, and the
  combination's precision and recall are 69.1 % and 62.2 % (the check's figures).
- *The `hybrid` engine's own jobs*, its transcripts of these meetings in [The hybrid, as the app
  runs it](#the-hybrid-as-the-app-runs-it), each kept as the desktop's transcription job keeps
  it and read through `talkover.inputs`: their turns are the combination's, all 14,469, and 99.9
  % of their words, by text and voice, so their places are too. Of the 1,468 found, 1,467 are
  the combination's with the same figures, level and all, and the other is one at which the
  combination's words for B were all on the list. The page counts and marks 1,465 of them (at
  the other three, A has no words within about 3 s of B's start), and on those: precision 68.7
  %, recall 59.4 % (whoever the people, 76.5 % and 66.1 %); what came of it the same at 83.6 %
  (841 of 1,006); per person and meeting as for the combination, but for "took" within meetings,
  r 0.92; "louder" 58 % and 68 % (627 places). With the level of the AAC the desktop stores the
  recording as, instead of the WAV's, B's figures move by 0.3 dB at most and "louder" changes at
  one place.

The four development meetings (434 places): precision 67.0 %, recall 54.8 %; what came of it the
same at 79.0 %; per person r 0.98; "louder" 64 % and 81 % (the combination's; with the
reference's turns, 59 % and 81 %); the word list 66.7 % and 96.7 %. The `hybrid` engine's jobs:
355 places, 354 of them the combination's, all counted and marked; precision 66.8 %, recall
54.6 %, what came of it the same at 78.9 %, "louder" 64 % and 81 %.

ICSI's twelve test meetings, the reference's turns, 2,174 places:

| What came of it | Places | A's act marked cut off | A's act abandoned | B's act a floor grabber | B's act a backchannel |
|---|---|---|---|---|---|
| took (A stopped) | 885 | 17.7 % | 6.4 % | 9.5 % | 5.2 % |
| tried (B stopped) | 707 | 9.8 % | 8.9 % | 4.8 % | 5.1 % |
| both | 582 | 13.6 % | 6.9 % | 7.2 % | 5.7 % |

Of the 256 acts marked cut off in which somebody else's speech starts between 300 ms after the
act's first word and the act's end, 72.7 % are found as a place and 41.4 % as "took". The word
list against `b`: precision 68.5 %, recall 97.3 %. On the development meetings, 19.7 % of the
"took" places had A's act marked cut off, against 8.1 % ("tried") and 13.6 % ("both"), and
68.8 % of the cut-off acts were found.

**What it comes to.** Who started over whom is found well enough for counts per person to follow
the reference's closely, though four in ten of the reference's places are missed, and the counts
come out lower (31 a person against 36). With one stream of words given to voices, recall falls
from 59 % to 43 %: the second voice's own words matter. "Took" goes with what MRDA's annotators
mark as cut off more often than the other outcomes do (17.7 % of its places, against 9.8 % for
"tried" and 13.6 % for "both"), but at most of the places called "took" A's act isn't marked cut
off or abandoned (76 %): A stopping soon after B came in is not by itself A being cut off, which
is why the page gives the words. "Louder" from one microphone is weak, right about six times in
ten, and the page says so.

**Not measured.** The app's other speaker-by-speaker engines on this: Pandemonium's transcripts,
Qwen3-ASR with the speaker engine's turns and the phone's turns were not run, and no meeting
whose voices somebody had named or whose lines they had corrected. ICSI with any model (its
audio was not decoded). Level figures for a meeting recorded in a browser, which the desktop
doesn't give. Whether readers agree with what the marks show is not a question this measures:
the page leaves the judging to them.

**Cost.** On EN2002a's distant microphone (35.7 minutes), encoded as the phone records (AAC,
44.1 kHz, 96 kb/s, 26 MB): measuring its level, the one decode, took 2.4 s, and finding the
places 0.03 s (232 of them, from 1,588 turns and 7,301 words), on one server's CPU with other
work running. On the file as the desktop stores an imported recording (AAC at 16 kHz, 15.7 MB),
the whole of it as the server does it between jobs (decoding, finding, keeping) took 0.9 s. The
desktop does it on its worker between jobs.

**In the app.** `desktop/tests/test_talkover.py` (Automated) checks the definition on turns and
words written out by hand, what the places are found in whichever way a recording's speakers
were told apart, the counts for each person, and a meeting through the app with a stand-in
speaker engine and generated sound: the places kept in the sidecar with their level, the Stats
tab's figures, the transcript's marks, and the places found again when a line is given to
somebody else or two voices are given one name; that what the Stats tab counts is what the
transcript marks; and that a voice the diarizer heard with no line is in no place.
`desktop/tools/talkover_check.py` goes through the Stats tab and the marks in headless Chrome
(muted) with an invented meeting of three people and a tone for each; it passed on 13 December
2026 (Agent-run).

**Marks.** Agent-run, 13 December 2026 (the talkover agent of wave 6). People's reference: AMI's
words and dialogue acts, MRDA's labels; the headsets are a measurement, not people's work.
Agent-checked, 13 December 2026 (a second agent, talkover-check: every figure re-derived with
its own scorer from this Method, then with the talkover agent's scripts; the
level-against-headset and ICSI figures corrected as above, the others held; the choosing figures
and the reference's own times are its own measures). Not person-checked. No GPU was used here:
the systems' outputs were those already made for [Meetings, on the
desktop](#meetings-on-the-desktop) and [The hybrid, as the app runs
it](#the-hybrid-as-the-app-runs-it). After a review of the module by another agent
(review-talkover) found the app reading the turns otherwise than the benchmark did where a voice
is heard with no line, a person's two voices are given one name or a line is given to somebody
else, and counting places it couldn't mark, the sixteen meetings were scored again through
`talkover.inputs` with the module as fixed (Agent-run, 13 December 2026): the same places,
figures and all. The `hybrid` engine's jobs were scored by talkover-check with its own scorer
and the module as fixed (Agent-run, 13 December 2026); in the same run its places were set one
by one against the combination's (1,467 of the 1,468 the same), and the reference's and the
combination's places came out as before. The scripts are not in the repository.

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
0.10, and more than half of a voice's ten-second pieces at 0.60 or more), and that rule was
measured later, on AMI's reference turns ([A voice heard another
way](#a-voice-heard-another-way)).

**Marks.** Agent-run, 5 December 2026. People's reference. Not agent-checked, not
person-checked. The scripts are not in the repository.

An earlier comparison of four models on the phone is in
[DEVELOPMENT.md](DEVELOPMENT.md#who-said-what-accuracy).

### A voice heard another way

**Question.** How far a person's print moves when their voice reaches the app another way (a
headset or the table's microphone, the phone app's recording, a video call, a telephone line,
a dial-in heard through a call, noise, other voices, a reverberant room); whether the app's
rule then names them, names somebody else or nobody; which measures say a print can be
trusted; and which ways of keeping and comparing a person's several prints name more people
without naming anybody wrongly.

**Data.** 52 AMI meetings by two microphones, the headset mix and the table array's first
(`Mix-Headset`, `Array1-01`), cut at the turns of AMI's manual word annotations, version 1.6.2
(a speaker's words joined where one ends as the next begins; on the 16 meetings above this
gives their turns back, all 7,493 and one more): 40 meetings of 12 groups whose 48 people are
remembered and judged (the 16 above; the b, c and d meetings of ES2002, ES2008, ES2016,
IS1004, TS3005, TS3007 and TS3009; IS1007a to c), and the b meeting of 12 other groups
(ES2003, ES2005, ES2006, ES2009, ES2012, ES2013, ES2015, TS3006, TS3008, TS3010, TS3012,
IS1000) for a cohort of 48 other people and for other voices. OpenSLR 28 (`RIRS_NOISES`): 211
impulse responses measured in about twenty real rooms (AIR, RWCP, REVERB 2014; those whose
reverberation time could be measured and was 0.1 to 3.0 s, AIR's of phones held to a head
left out) and 935 noises (MUSAN's 843 point-source noises and the rooms' own 92). Only the two
microphones are real; the rest is simulated:

| Condition | Made from | How |
|---|---|---|
| `close`, `room` | the headset mix, the table's microphone | as recorded |
| `phone` | `room` | AAC at 96 kbps as the phone app records, decoded as the desktop does |
| `call`, `call-lo` | `close` | Opus (VoIP, 20 ms frames) at 24 and 12 kbps |
| `room-call` | `room` | Opus at 24 kbps |
| `tel`, `tel-lo` | `close` | 8 kHz, band-pass 300 to 3400 Hz, G.711 mu-law; or G.723.1 at 6.3 kbps in place of AMR-NB, which the FFmpeg used can't encode |
| `tel-call` | `tel` | Opus at 24 kbps |
| `close-noise`, `room-noise` | `close`, `room` | OpenSLR 28's noises at 5 dB below the meeting's speech |
| `close-babble` | `close` | six other meetings' headset mixes together, at 5 dB below the meeting's speech |
| `reverb` | `close` | a real room's response, RT60 0.4 s or more |

**Method.** The app's model and pieces (`people.voice_pieces` with the pinned ERes2Net file,
sherpa-onnx 2.0.3), every meeting in all thirteen conditions: 2,028 prints of 156 voices.
Voices of 30 s (three pieces) and of up to 120 s. A voice of 30 s is the first three pieces of
what `people.voice_pieces` takes of a voice that spoke for longer (a median of 383 s of its
own here): the start of its longest stretches. A voice's band is measured: the energy from 4
to 7.5 kHz against that from 0.3 to 3.4 kHz, below -40 dB, is narrowband. First, the same
speech in two conditions, and a person against their print of another meeting. Then twelve
measures of each print against whether the app's rule would name it against the person's
clean voice. Then a library of the 24 people of six groups, each remembered from one or two
meetings in one of nine scenarios (by the room's microphone, a headset, a call, a dial-in, or
two of these), every voice of a remaining meeting in every condition judged by the app's rule
with its person in the library and without (today's values by `naming.voiceprint_claims`
itself, other values by a copy of its rule); whatever a way needs set was set on the other six
groups with no wrong name allowed, then the halves were swapped; 95 % intervals by resampling
people.

**Result.** The same speech as by the headset, and the app's rule on voices of 30 s of another
meeting, in a library of all 48 people, each remembered from one meeting by the table's
microphone (no voice named as somebody else, and no unknown voice named, in any row):

| Heard | Alike to the headset's print of the same speech, prints of up to 120 s: mean (5th percentile) | Named right |
|---|---|---|
| `close` | | 99.7 % |
| `room` | 0.948 (0.914) | 99.1 % |
| `phone` | 0.948 (0.913); to `room`'s 1.000 | 99.1 % |
| `call` | 0.977 (0.950) | 99.4 % |
| `call-lo` | 0.923 (0.853) | 97.2 % |
| `room-call` | 0.913 (0.864) | 95.9 % |
| `reverb` | 0.960 (0.918) | 98.7 % |
| `close-noise` | 0.940 (0.820) | 91.1 % |
| `room-noise` | 0.902 (0.804) | 91.5 % |
| `close-babble` | 0.794 (0.400) | 58.2 % |
| `tel` | 0.735 (0.650) | 29.7 % |
| `tel-call` | 0.740 (0.658) | 34.5 % |
| `tel-lo` | 0.647 (0.542) | 3.5 % |

Remembered from a dial-in, it is the other way round: wideband voices 13 to 50 % named,
narrowband ones 91 to 100 %, with up to 1.5 % of unknown narrowband voices named. A person's
own print of 30 s by the table's microphone was 0.76 or more alike in 95 of 100 cases and
different people 0.56 at the most, much as above (0.77, and an unknown voice's best match 0.55
at the most).

Of twelve measures of a print, the band mattered most (taken out of a logistic model of eight
of them, the AUC for telling prints the rule would trust fell from 0.954 to 0.908), and it is
the condition itself; within a condition the model's output length (AUC 0.88) and the
agreement of a print's pieces (0.83) said most, signal-to-noise ratio measured blind,
reverberation (SRMR) and clipping 0.48 to 0.63. Ways of keeping and comparing a person's
prints, in a library of 24 people with values set on the other 24 (the threshold and lead of
the s-norm and calibrated rows for each scenario, the values of the last two rows once for all
scenarios), voices of 30 s, all thirteen conditions counted alike: known voices named right;
unknown voices named (in brackets, known voices named as somebody else):

| Way | Remembered by the table's microphone | From a dial-in | From a call and a dial-in |
|---|---|---|---|
| Today: one average, the app's rule | 77.7 %; 0.0 % | 49.8 %; 0.1 % | 91.4 %; 0.0 % |
| The nearest print, the app's rule | 77.7 %; 0.0 % | 49.8 %; 0.1 % | 92.5 %; 0.2 % |
| Weighted by quality, the app's rule | 77.7 %; 0.0 % | 49.8 %; 0.1 % | 90.1 %; 0.0 % |
| Adaptive s-norm, a threshold and lead | 73.2 %; 0.4 % (0.1 %) | 36.5 %; 0.3 % | 68.6 %; 0.1 % |
| Calibrated with quality measures, thresholds by band | 92.1 %; 0.3 % | 72.8 %; 1.2 % | 93.4 %; 0.7 % |
| An average for each band; the app's rule, values of its own across the band | 91.1 %; 0.0 % | 83.0 %; 0.1 % | 92.2 %; 0.1 % |
| The same, every vector centered on its band's mean; values for each pair of bands | 95.9 %; 0.0 % | 90.5 %; 0.2 % | 94.2 %; 0.3 % |

The figures are of each half's values, judged on the other half. For a narrowband voice
against wideband prints those were 0.55, a lead of 0.05 and the pieces at 0.55 on one half,
and 0.55, 0.10 and 0.45 on the other. For a wideband voice against narrowband prints they were
0.50, 0.25 and 0.40, and 0.475, 0.25 and 0.425. Set on all twelve groups they were 0.55, 0.05,
0.55 and 0.45, 0.25, 0.40. A threshold under 0.50 does nothing unless the rule's least for a
suggestion (`PRINT_SUGGEST`, 0.50, below which a voice is given no name at all) comes down with
it. No voice named in these runs had a score below 0.50. Remembered by the table's microphone,
telephone and dial-in voices were named 91.4 % (today 33 to 35 %) and the low-rate codec's
63.3 % (3.6 %), with no unknown voice named; wideband voices were judged as today, so all of
that gain is the narrowband voices'. Against today, an average for each band named 13.4 points
more in that scenario (95 % interval 12.3 to 14.7; of the narrowband voices 58.3, 52.9 to
63.8), 33.3 more from a dial-in (27.4 to 39.6) and 0.8 more from a call and a dial-in (0.1 to
1.6).

**What follows from it.** Nothing in the apps changed with this run; what then did is in
[Voices that sound different](#voices-that-sound-different). A telephone's band and other
voices in the sound, not a room, the phone app or a call's codec, are what take a print past
the app's threshold, and the app then refuses the voice rather than naming somebody else. The
proposal: keep each print's measured band beside it in `people.json` (new fields, which
today's code keeps on every entry it does not make again), compare a voice with the person's
prints of its own band, and give a comparison across the band values of its own; centering on
the band's mean waits for means made of data like the app's real lines.

**Caveats.** The telephones, calls, noise and all rooms but AMI's three are simulated; a real
line's AMR codec, a conference bridge, a call's noise suppression and a phone's own microphone
are not in it. The voices are AMI's reference turns, not the app's diarized voices. A group's
meetings were all recorded in one room. The cohort and the centering means come from the same
corpus and the same simulated lines as the test, so centering's gain is an upper end. A real
voice of 30 s does a little worse than the start of a long one. Made of all its stretches up
to 30 s (a median of 2.4 s each) and judged in the 48-person library remembered by the table's
microphone, 98.7 % of table-microphone voices were named against 99.1 %. Telephone voices with
the values across the band were named 85.8 % against 89.2 %, and no unknown voice either way.
The thirteen conditions count alike and three of them are telephone lines, so the figure for
all of them together rests on that mix. The band is measured, and misread: 8 % of the
reverberant voices read as narrowband and 4 % of the dial-in voices as wideband (13 and 6 of
156). With the band's line at -38 dB in place of -40, remembered from a dial-in, 88.3 % were
named and 0.6 % of unknown voices (at -40, 83.0 % and 0.1 %). The table microphone's scenario
stays at 91.0 to 91.4 % from -38 to -42 dB. In each library everybody was remembered the same
way; a library where only some people have dial-in prints was not measured. The intervals take
each half's values as given, and the ways in the table were chosen after all of them had been
scored on the same halves. The values across the band moved between the halves, and at 120 s
those set on one half named 2 to 5 of the other's unknown narrowband voices. The wrong names
counted are few (0.1 % of 1,820 is one or two voices), and a voice is judged in all thirteen
conditions, so the judgements are not independent: none named among 1,820 says only that the
rate is low.

**Marks.** Agent-run, 18 December 2026. People's reference (AMI's word annotations).
Agent-checked, 18 December 2026: a second session recomputed every other figure of this
section from the run's cached prints with code of its own, and got the same; its intervals,
drawn again with another seed, came within 0.6 points of these at their ends. In the run's
fuller tables, not shown here, one cell differs by three of 417 voices, from a rounding in the
run's code. It also remade two conditions of one meeting with the app's `voice_pieces`, and
the cached pieces were the same. It checked that every codec's output stays in step with its
source over two whole meetings, and that nobody is in both halves or in both the people judged
and the cohort. Not person-checked. The scripts are not in the repository.

### Voices that sound different

**Question.** Whether keeping a person's voice as ways of sounding (profiles: by the band it
was heard in, then by sound) and naming a voice only within its band names fewer people wrongly
than the rule before it, and what that costs; where a person's prints of different meetings
stop being alike, so that a voice remembered can be said to have sounded different; whether
a voice heard in a band where its person isn't known yet can be suggested without suggesting
somebody else; and where the line between the bands falls when a voice's band is measured
stretch by stretch, as the desktop measures it.

**Data.** The voice-quality study's prints, as it cached them ([A voice heard another
way](#a-voice-heard-another-way)): AMI's meetings by the headset mix and the table's microphone
in thirteen conditions, all but those two simulated (calls, telephone lines, a dial-in heard
through a call, OpenSLR 28's noises and rooms, other meetings' talk); 2,028 prints of 156 voices
of 12 groups, their bands measured again on the conditions as the study's own code makes them.
And the public-domain clip of the desktop's tests (`desktop/tests/data/jfk.m4a`), for speech cut
into short stretches.

**Method.** The desktop's own code, of this change and of `8287607` for the rule before it, set
up as the study's third question: the twelve groups in two halves; a library of one half's 24
people, each remembered by `People.remember` from one or two meetings, each in one condition (a
scenario: the study's nine; four where the second meeting sounded different within a meeting's
band, under noise, under other people's talk or in an echoing room, or where the only one was
under that talk; one where every other person of a group, every second one by AMI's speaker
ids, was remembered from a dial-in as well), with the band measured as the desktop measures it
(below) on the speech each print was made of, and that of a voice of 30 s on its own 30 s; each
other meeting of a group the test in turn (three rotations); every voice of it in each
condition, at 30 s (its first three ten-second pieces) and at all of its pieces (up to 120 s),
matched as `people.matches` does, with its person in the library and without; the evidence
judged by `naming.voiceprint_claims` as the desktop ships it, and with the guard near the line
between the bands set, an option it doesn't ship with (below). Values were set on one half with
no wrong name allowed (the study's grid of thresholds, leads and pieces' thresholds) and tried
on the other. Each scenario has 1,820 judgements of unknown voices at each length and as many of
known ones, but 1,807 where everybody was remembered from one meeting (one person has no voice
of 30 s in one of their meetings).

**The line between the bands.** A print is made of a voice's stretches alone run together, and
each join is a step in the sound, with energy of its own above 4 kHz. The study measured the
band on the stretches run together; the desktop measures each stretch on its own and averages
the windows of all of them (`people.band_db`). Measured so, the study's 468 prints of a phone
line's three conditions (`tel`, `tel-lo`, `tel-call`) were from -63.1 to -38.4 dB (99 % below
-40.6), and its 1,560 of a meeting's ten from -46.6 to -7.4 dB (99 % above -39.6). They overlap
from -46.6 to -38.4 dB, as they did run together. Of a meeting's conditions only the echoing
room reaches into that range (28 prints); of a phone line's, all three do (23 dial-ins heard
through a call, 10 prints of `tel` and one of `tel-lo`). With the echoing room aside, the bands
are apart, from -38.4 to -34.3 dB. At -40 dB, 4 of the 468 read as a meeting's (all dial-ins
through a call, from -39.3 to -38.4 dB) and 14 of the 1,560 as a phone line's (all of the
echoing room, from -46.6 to -40.0 dB); run together, 8 and 13. Of a voice's first 30 s, 5 and
18. Five prints crossed the line, four of a phone line's (by as much as 18 dB) and one echoing
one (by 0.2 dB), and the rest kept their band: a meeting's prints moved 0.9 dB at most (a median
of none), a phone line's a median of 0.3 dB down, though 85 of them more than 2 dB, all down and
away from the line (as much as 18.4 dB): the study's voices are AMI's reference turns, a median
of 8 stretches to a print. Cut into short stretches, the joins count for more. The tests' clip
through the study's telephone line measured -58.2 dB whole; in stretches of half a second to a
second, -47.4 dB run together and -58.3 dB stretch by stretch (through a call as well, -54.8,
-46.9 and -54.9 dB). The line stays at -40 dB. From -38 to -44 dB the rule as shipped gave the
same 4 wrong names, and named 17,521 to 17,746 of the 25,415 judgements of known voices of 30 s
right, more the lower the line. With the line lower, though, the dial-in print of one person of
IS1009, at -40.6 dB, reads as a meeting's: another person of that group, left out of the
library, was then suggested as them across the band 12 times (2 suggestions of somebody for an
unknown voice across the band at -38 and -40 dB, 14 at -42 and -44).

**Result.** Voices of 30 s, both halves, by today's rule (`8287607`) and by the rule as the
desktop ships it. Named right is the share of known voices given the right name; wrong names are
known voices named as somebody else and unknown voices named, a count:

| Remembered from | Today's rule: named right (narrowband voices; wideband); wrong names | As shipped: the same | The right person named or suggested: today; as shipped | Unknown voices suggested: today; as shipped |
|---|---|---|---|---|
| `room` | 77.7 % (26.5; 93.6); 0 | 71.4 % (0.0; 93.6); 0 | 97.3; 93.6 % | 3.4; 2.9 % |
| `close` | 77.3 % (29.5; 92.0); 0 | 70.3 % (0.0; 92.0); 0 | 97.1; 93.4 % | 1.9; 1.5 % |
| `call` | 79.8 % (39.8; 92.2); 0 | 70.4 % (0.0; 92.2); 0 | 97.9; 95.3 % | 3.4; 2.8 % |
| `tel-call` (a dial-in) | 49.8 % (95.3; 35.7); 2 | 19.6 % (81.7; 0.4); 0 | 96.8; 85.2 % | 9.2; 8.1 % |
| `room`, `room` | 79.5 % (32.6; 94.0); 0 | 71.8 % (0.0; 94.0); 0 | 97.8; 93.9 % | 3.7; 3.1 % |
| `close`, `room` | 80.3 % (37.7; 93.5); 0 | 71.4 % (0.0; 93.5); 0 | 97.7; 94.5 % | 3.2; 3.1 % |
| `call`, `room` | 81.9 % (43.0; 94.0); 0 | 71.8 % (0.0; 94.0); 0 | 98.0; 95.4 % | 3.8; 3.6 % |
| `call`, `tel-call` | 91.4 % (93.7; 90.6); 0 | 87.7 % (75.6; 91.5); 0 | 98.0; 97.9 % | 7.1; 10.8 % |
| `room`, `tel-call` | 92.5 % (92.6; 92.4); 0 | 88.7 % (75.6; 92.8); 0 | 98.2; 98.1 % | 7.0; 10.9 % |
| `room`, `close-noise` | 81.1 % (38.8; 94.2); 0 | 72.0 % (0.0; 94.2); 0 | 98.2; 94.7 % | 4.4; 3.8 % |
| `room`, `close-babble` | 77.1 % (30.7; 91.5); 1 | 71.2 % (0.0; 93.2); 1 | 97.6; 93.9 % | 8.1; 8.5 % |
| `room`, `reverb` | 80.3 % (36.7; 93.8); 0 | 71.9 % (0.7; 93.9); 0 | 97.8; 94.7 % | 3.8; 3.4 % |
| `close-babble` | 54.2 % (15.0; 66.4); 3 | 50.7 % (0.0; 66.4); 3 | 85.0; 79.6 % | 8.9; 8.5 % |
| `room`, and every other person `tel-call` too | 84.5 % (57.2; 92.9); 0 | 79.6 % (36.7; 92.8); 0 | 97.9; 95.0 % | 6.0; 8.8 % |

At 120 s, as shipped, 72.7 to 73.6 % were named right where everybody was remembered in a
meeting's band, other people's talk aside (today's rule 82.3 to 86.5 %), 21.5 % from a dial-in
(60.9 %) and 92.0 and 92.3 % from a call or the room and a dial-in (94.5 and 94.7 %), and
nobody wrongly (today's rule: 7, all of them voices on a phone line). Of the two lengths
together, today's rule gave 13 wrong names: 9 to voices on a phone line, all of them one pair of
people of one group (TS3007), each taken for the other when left out of the library, 0.70 to
0.77 alike, none of which the rule as shipped gave; and 4 to three voices under other people's
talk where the library had such talk too, which it gave the same (in a meeting's band the rule
is today's).

What the rule as shipped costs is names, in two parts. A voice heard in a band its person isn't
known in is never named, only suggested, and only on the values across the band (below):
remembered in a meeting's band (but under other people's talk alone), the narrowband voices of
30 s that today's rule named (26.5 to 43.0 %) are not, and the right person is suggested for
79.2 to 87.4 % of them, where today's rule named or suggested them for 95.1 to 98.4 %;
remembered from a dial-in, the wideband ones (35.7 % named; 0.4 % as shipped, those of people
whose dial-in was read as a meeting's sound). And within a phone line's band the values are
stricter, which costs more of its names than ways of sounding do:

| Narrowband voices named right (30 s; 120 s), remembered from | Today's rule | Ways of sounding, today's values within the band | As shipped: the stricter values |
|---|---|---|---|
| `tel-call` | 95.3; 98.3 % | 93.2; 96.2 % | 81.7; 89.4 % |
| `call`, `tel-call` | 93.7; 96.5 % | 89.1; 91.8 % | 75.6; 84.5 % |
| `room`, `tel-call` | 92.6; 95.3 % | 89.1; 91.8 % | 75.6; 84.5 % |

The band is taken as it was measured: 69 names in this data went to voices whose band was read
wrong (61 to dial-in voices read as a meeting's, 8 to echoing ones read as a phone line's), all
of them right, and neither of the 2 suggestions of somebody for an unknown voice across the band
(below) rests on a print read wrong. (Measured run together, 12 of 14 such suggestions did, all
on the dial-in print of IS1009 read as a meeting's, at -39.9 dB.)

**Once a person is known on a phone line.** Remembered from a call or the room and from a
dial-in (`call`, `tel-call` and `room`, `tel-call`), as Yes to a voice suggested across the band
makes a person, the rule as shipped named 75.6 % of their voices of 30 s on a phone line (today's
rule 93.7 and 92.6 %) and 84.5 % of those of 120 s (96.5 and 95.3 %), and named or suggested the
right person for 98.4 and 98.6 % of the first (today's rule 99.3 %) and 98.1 and 98.4 % of the
second (99.8 %). It named 91.5 and 92.8 % of their voices of 30 s in a meeting's band (90.6 and
92.4 %), and nobody wrongly (today's rule: an unknown voice on a phone line in each, at 120 s).

**The guard near the line, an option.** Set (`naming.PRINT_NEAR_DB` at -48 to -37 dB, around the
study's prints read in the wrong band), a voice or a way measured near the line between the
bands names nobody by its print, and across the band is suggested only on what a name within
either band would need. On this data it kept no wrong name from being given: 4 with it and 4
without, of both lengths, the 69 names to voices whose band was read wrong being all right. What
it costs is names: of narrowband voices of 30 s, with it set, 66.5 % were named right remembered
from a dial-in and 60.2 % from a call or the room and a dial-in (71.9 and 67.0 % at 120 s),
against 81.7 and 75.6 % as shipped (89.4 and 84.5 %); and up to 1.7 points of the voices in a
meeting's band.

**The values.** Within a phone line's band, values set on the first half (0.775, a lead of
0.10, the pieces at 0.675) named none of the second half's 1,619 judgements of unknown voices
and 1,227 of its 1,444 of known ones right; today's values named 3 there (one person of IS1009,
left out of the library, taken for another at 0.71) and 1,379 right. Set on the second half the
values came out as 0.725, 0.10 and 0.625, which named 19 of the first half's 1,717 (today's
values 24: seven voices of the same pair of TS3007, each taken for the other, in the four
scenarios with a dial-in). Set on all of it they are 0.775, 0.10 and 0.675 again (2,443 of 2,954
judgements of known voices right and none of 3,336 of unknown ones named; today's values 2,756
and 27), and the desktop takes them; within a meeting's band it keeps today's. What the stricter
values rest on is two pairs of people: TS3007's, in the half they were set on, and IS1009's, in
the other. Across the band a voice is only suggested, by the stricter, part by part, of the
values the study's halves chose: 0.55, 0.10, 0.55 for a narrowband voice against a meeting's way,
and 0.50, 0.25, 0.425 the other way about, never below the 0.50 from which the app suggests at
all (the study's 0.45, set on all of it, would do nothing at that floor, as it says). Of both
lengths and every scenario, as shipped those suggested the right person for 9,503 of the 11,780
judgements of known voices set against a way of the other band, the wrong person for none, and
somebody for 2 of 11,515 of unknown voices, both one of the pair of TS3007 for the other; with
the guard near the line set, 8,459 and 1. Within its band nobody is named while somebody known
only in the other band is alike enough to be suggested across it: that changed no figure here.
A way that a voice sounding different started names nobody until a voice of another meeting
joins it: without that, `room`, `close-babble` named two unknown voices of 30 s, not one; it
cost 0.3 points named right there (0.5 at 120 s) and 0.1 in three other scenarios.

**When a voice sounded different.** A person's prints of two meetings in one condition (print
against print, up to 120 s) were less alike than 0.70 1 % of the time in a meeting's band (5th
percentile 0.84), and never less than 0.775 on a phone line (the least 0.80); different
people's were 0.57 at the 99.9th percentile in a meeting's band and 0.69 on a phone line. So a
voice remembered less alike than its band's naming threshold to each of the person's ways there
starts a way of its own. Against the person's print of another meeting by the table's
microphone, 31 % of prints under other people's talk were below 0.70, 2 % of those under noise,
1 % of the low-rate call's and none of the other conditions of a meeting's band (those of a
phone line, of the other band, 51 to 90 %). Remembered from the room and a second meeting under
other people's talk, 36 of the 140 people's (and rotations') second meeting started a way of its
own, under noise 3; from a call and a dial-in, 131 had a way on a phone line beside their
meeting's (and one more that alone, with no voice of 30 s in the call), 4 people's dial-in read
as a meeting's sound (1 of them started a way of its own) and 4 had no voice of 30 s in the
dial-in; 10 echoing meetings read as a phone line started a way there, all within 5 dB of the
line. From 0.50 to 0.80 in both bands, that threshold changed the share named right by
1.2 points at most (wideband voices, remembered from the room and under other people's talk; 0.9 of
all voices) and gave no other wrong name.

**What follows from it.** The desktop keeps each print's band and quality, measured stretch by
stretch, keeps a person's voice as ways of sounding, names a voice only within its band, by
stricter values on a phone line, and asks about one heard in a band where its person isn't known
(Yes remembers it there). It has no guard near the line between the bands
(`naming.PRINT_NEAR_DB` is None): on 19 December 2026 the maintainer chose to ship without it,
as it kept no wrong name from being given in this data. Wrong names went from 13 to 4, the four
among voices under other people's talk as before; what removed the nine, the pair of TS3007 on a
phone line, is the stricter values there. Names given right went down by 3.5 to 10 points at 30
s and 5 to 13 at 120 s where everybody was remembered in a meeting's band, by 30 and 39 points
remembered from a dial-in, and by about 4 at 30 s and 2 at 120 s remembered from both (5 and 6
where every other person was); the right person named or suggested, by 3 to 5 points at 30 s and
2 to 7 at 120 s where everybody was remembered in a meeting's band, and by 12 and 8 from a
dial-in, suggestions across the band being kept to values that named nobody wrongly. The two
parts of that can be undone apart: the stricter values on a phone line (11.5 to 13.5 points of
narrowband voices of 30 s and about 7 at 120 s; without them, 27 more wrong names, 24 of the
pair of TS3007 and 3 of one person of IS1009 taken for another), and the rule that never names a
voice across the band (naming across it, as today's rule does, gave no wrong name here, but the
values for it moved between the halves and were never tried on data held out). Unknown voices
got more suggestions where people were known in both bands (at 30 s, from 7.1 to 10.8 %
remembered from a call and a dial-in, and from 7.0 to 10.9 % from the room and a dial-in), a way
of one band being more like a voice of that band than one average of both. A print remembered
under other people's talk can name the wrong person, with ways as before; its quality is kept,
unused.

**What it takes to read two channels.** The voices job reads a recording of two channels once,
for the mix the prints are made of and for the channels the bands are measured on
(`audio.decode_apart`). An hour of noise of two channels made by a script (AAC at 64 kbps, 28
MB), each run in a process of its own on one machine, took 12.2 to 12.6 s and at most 716 MB
to read so, against 8.0 to 8.1 s and 550 MB for the mix alone as before; read twice, once for
each, as a version of this change did before its review, it took 16.5 s and 1,274 MB.
Agent-run, 19 December 2026; not agent-checked, not person-checked.

**Caveats.** The study's: the lines, codecs, noise and all rooms but AMI's three are simulated,
the voices are AMI's reference turns rather than the app's diarized voices, and a group's
meetings were recorded in one room. A voice of 30 s here is the start of a longer one; made of
all of a voice's stretches up to 30 s, the study's telephone voices were named 3.4 points less
often, so the narrowband figures are an upper end. The line between the bands was set on these
same prints (and kept, measured stretch by stretch, by what the rule gave from -38 to -44 dB),
and a voice is judged by the band it is read in: the 69 names given here to voices whose band
was read wrongly were all right, but a real line, a conference bridge or a phone's own
microphone may fall elsewhere, and a voice read in the wrong band is set against that band's
ways, by its values. A recording that carries little above 4 kHz reads as a phone line's however
it came: the tests' clip, a broadcast of 1961, measures -41.4 dB as it is. The counts are
judgements of the same 156 voices, in 13 conditions, over 14 scenarios, three rotations and two
lengths: the wrong names on a phone line are one pair of people, the stricter values rest on two
pairs, and the unknown voices suggested across the band are one pair, so the rates are rough.
Every way of its own here was made of one meeting, so none of them named anybody: a way that a
later meeting joins, and that then names people, was not measured; nor were samples, which here
are none (every voice remembered has 30 s or more), nor the rule that a sample counts towards
that only when it is as alike to the way as a print must be to join. No suggestion was confirmed
here, so the way that Yes keeps, joined to samples of its band or beside them, was not measured
either. The study's recordings are of one channel: a voice of a recording of two that the models
hear mixed (one made with headphones on, or a file of two channels) has its band measured on the
channel that carries it, which has not been measured on open data. Samples add up within a way
only, where they added up across the bands before: how that changes who is recognized has not
been measured on open data. The figures are of sessions matched by the rule as shipped; a
session matched before keeps the rule from before (the evidence it kept says no band) until its
voices are matched again, and with it any wrong name that rule gave on a phone line. The pages
(the session page's line, Settings' list, the question that confirms a suggestion) were tested
by the desktop's suite and gone through in headless Chrome with the tests' stand-in for the
voiceprint model (`tools/voice_profiles_check.py`), not with these voices.

**Marks.** Agent-run, 18 December 2026, and judged again by the code as shipped on 19 December
2026, with the band measured stretch by stretch. People's reference (AMI's word annotations).
Agent-checked, 19 December 2026, with the band measured as the study measured it (run together):
a second session rebuilt the libraries, the matching and the rule from the study's cached prints
with code of its own, and got every count of today's rule and of the rule as shipped the same,
judgement by judgement; so too with the guard on and with the join threshold from 0.50 to 0.80.
Agent-checked again, 19 December 2026, with the band measured stretch by stretch: the same
session measured every print's band with code of its own, of the study's conditions remade by
the study's own code, and got the run's measure on every print. It got every count of today's
rule and of the rule as shipped the same, at -40 dB judgement by judgement and at -38, -42 and
-44 dB count by count, and the line's figures, the stricter values and the names given across
the band too. The guard, the join threshold and the tests' clip were not checked with the band
measured so. Not person-checked. The scripts are not in the repository.

### The speech kept with a voiceprint

**Question.** Whether the speech the desktop keeps with each voiceprint and sample, to be
listened to in Settings (AAC in MP4, 16 kHz mono), keeps what the voice's band is told by, at a
bit rate that keeps the files small, and so which bit rate.

**Data.** Sound made by a script, two minutes of each at 16 kHz: white noise (energy across the
band), a tone of 300 Hz alone (a telephone's band: nothing above 4 kHz) and the tone with one of
5 kHz a tenth as loud (a meeting's).

**Method.** Each encoded as the clips are (`audio.m4a_bytes`: FFmpeg's AAC encoder through PyAV
19.0.2) at 24, 32, 48 and 64 kbit/s, decoded again as the desktop decodes (`audio.decode`), and
the band measured on it as on a voice's speech (`people.band_db`, the energy from 4 to 7.5 kHz
against that from 0.3 to 3.4 kHz).

**Result.** As made, the noise measured 0.6 dB, the tone alone -119.5 dB and the tone with 5 kHz
-17.6 dB. At 48 kbit/s they measured 0.6, -96.1 and -17.6 dB: the noise and the meeting's band as
they went in, and the telephone's still more than 50 dB below the line between the bands (-40
dB). At 24 kbit/s, -0.1, -94.3 and -18.2 dB; at 32, 0.1, -95.9 and -17.5 dB; at 64, as at 48. Every
one decoded to its two minutes. At 48 kbit/s a clip takes 6.1 kB a second, 730 kB for the two
minutes a print is made of at most: the clips are kept at 48 kbit/s (`audio.CLIP_BITRATE`).

**Caveats.** Generated sound, not speech, and one encoder: the band measure is what the desktop
decides a voice's band by, but how a clip sounds to a person listening at this rate was not
judged. FFmpeg's encoder at other versions may differ.

**Marks.** Agent-run, 20 December 2026. Automated at 48 kbit/s on twenty seconds of each sound
(`desktop/tests/test_voice_clips.py`, within 0.3 dB). Not agent-checked, not person-checked. The
script of the other bit rates is not in the repository.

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

## Sound that isn't speech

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

### What music costs the finished transcript, and taking it out first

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
[Meetings, on the desktop](#meetings-on-the-desktop), unchanged. Three separation models were tried,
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
runs it](#the-hybrid-as-the-app-runs-it) gave for these two meetings (6.77 and 8.49 %, which that
section gives only pooled with four others), which checks the setup and nothing more. Not
agent-checked, not person-checked.

## A meeting's sound that is nothing at all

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

## The desktop's packages

**Question.** (1) Whether raising PyAV from 19.0.0 to 19.0.2 changes anything the desktop does
with sound. PyPI withdrew 19.0.0 and 19.0.1 ("Memory corruption (double free) when decoding
audio with custom channel layouts"), and 18.1.0 for the same fault. (2) Whether the image's lock
files can take each package from one index alone, PyTorch's or PyPI, and still install the very
same files. (3) Whether an environment made the repository's way (`run.sh`) has everything the
tests need with sign-in on.

**Data.** The JFK clip (`desktop/tests/data/jfk.m4a`, public domain), for the one test with a real
model. Tones, an AIFF in 7.1 and the other sound the tests make. PyPI's and PyTorch's package
indexes, for what they serve and what they have withdrawn.

**Method.** On one Linux machine (64 cores, two NVIDIA GPUs), in this checkout's own environment.
(1) PyAV's changelog from 19.0.0 to 19.0.2 was read for anything the desktop's sound code relies
on. The fast suite (`-m "not slow"`) ran on 19.0.0, and again on 19.0.2 with a new test; then the
slow tests, and the browser checks `session_check.py`, `meeting_check.py` and `record_check.py`.
The new test (`test_audio.py`, `test_decodes_audio_whose_channels_are_in_a_custom_order`) copies
a layout in an order of its own (`FR+FL`), writes a 7.1 AIFF, and has the desktop probe it, decode
it and store it as a meeting's recording, in a process of its own. It was run against 19.0.0 too,
each half alone. (2) `docker/lock.sh` now resolves each flavour from a small project file whose
sources tie `torch` (and, for CUDA, the `triton` it is built with) to PyTorch's index, marked
explicit, with PyPI the only other index. The old script was first run with the old lock's
versions as constraints, and wrote the old lock files byte for byte. The new one was then run with
the same constraints. Each package's version and hashes were compared between the two. Each lock
was installed into an empty environment by the Dockerfile's own `pip` command (`--require-hashes
--no-deps --only-binary :all:`), followed by `pip check` and an import of the server. Every release
in the locks was looked up in PyPI's JSON API, and PyTorch's own files in its index, for a
withdrawal. (3) A copy of `desktop/` without its environment: `./run.sh test -m "not slow"`, with
nothing put on `PYTHONPATH`.

**Result.** (1) Nothing in the changelog touches what the desktop uses. 19.0.1 mends reference
cycles in side data, motion vectors, index entries and filter pads. 19.0.2 mends the
custom-layout double free, hands an audio encoder's thread count to its resampler, and passes an
output container's options on when it opens; the desktop passes none. Fast suite: 880 passed on
19.0.0 and 881 on 19.0.2 (the new test the one more). Slow: 2 passed on 19.0.2, the default model's
transcript of the clip as before ("And so, my fellow Americans, ask not what your country can do
for you."). Browser checks on 19.0.2: `session_check.py` 324 checks ok, `meeting_check.py` 96 and
`record_check.py` 75, none failing. An earlier agent's run of the code before the change on
19.0.0 had the same counts. The new test passes
on 19.0.2. On 19.0.0 its child process aborted ("double
free or corruption", signal 6), on the copied layout alone and on the 7.1 file alone. (2) Of
the old lock's packages, PyTorch's index had served eleven besides torch: filelock, fsspec,
jinja2, markupsafe, mpmath, networkx, numpy, pillow, setuptools, sympy, typing-extensions, and
for CUDA the fourteen NVIDIA libraries and triton. Each now comes from the one index tied to it.
Every version is the same. Every package has the same hashes, but for three to which PyPI adds
files: jinja2 and setuptools (their source archives), and markupsafe (other platforms' wheels).
The old lock's one markupsafe file is PyPI's only wheel for the image's platform. PyTorch's triton
3.4.0 has no file in common with PyPI's, which is why triton stays on PyTorch's index. Both locks
installed with the Dockerfile's command, with nothing broken and the server importing; the CUDA
one saw a GPU. No release in the new locks is withdrawn; the old lock's PyAV 19.0.0 was the only
one. (3) The new environment had PyAV 19.0.2, PyJWT 2.15.1 and cryptography 51.0.1: 886 passed,
2 skipped (two tests that need the repository's history or the phone's source, absent from a copy).

**Caveats.** The image itself was not built: the machine has no container runtime yet. So the
locks were installed by the image's own command into a plain environment, not in the image.
The CUDA lock was imported, not run. The browser checks and the slow tests ran once. The CPU
image was built later on another machine, and the CUDA lock installed there in the image's own
base image ([The chart, on a kind cluster](#the-chart-on-a-kind-cluster)).

**Marks.** Agent-run, 11 December 2026. The new tests are automated: the one above, and
`test_locks.py`, which checks that every package of the locks is hashed and from its own index,
that they pin what `requirements.txt` and `run.sh` name, and that no withdrawn PyAV is pinned or
installed. Not agent-checked, not person-checked.

## Signing in, through a browser

**Question.** Whether one person's way through a deployment people sign in to holds up in a real
browser that people take turns at: sent to the provider, a password typed, a meeting recorded and
transcribed, a sign-out that ends it, and the next person on the same browser seeing nothing of
the first one's.

**Data.** The JFK clip again and again from Chrome's fake microphone. A photo the check draws,
sent as the first person's phone would send it. Three invented people of the kind harness's test
realm (`deploy/kind/realm.json`): two in the users group, one in neither.

**Method.** `desktop/tools/cluster_check.py --stand-in`, in headless Chrome 159, muted, with one
profile throughout. No cluster could be started on the machine, so it ran against the stand-in
the tool starts itself: this checkout's server with sign-in on and the tests' stand-in engines,
behind a small proxy that plays oauth2-proxy with the chart's switches, and a provider shaped
like Keycloak, whose keys the server fetches over HTTP (the tool's header says what each does).
It ran twice on the code before the stage-1 fixes. The first time Sign out was the proxy's own,
as the chart had it then. The second time the proxy also ended the provider's session, as
oauth2-proxy's `--backend-logout-url` does. Then it ran twice on the code with the fixes (the
page's, the server's and the chart's together). There the stand-in follows the chart as it is
now: the proxy ends the provider's session too, and the server is given the chart's sign-out
address (`AUDIOCOOL_SIGNOUT_URL`, `<public address>/oauth2/sign_out?rd=%2F`) and public address.
The second of those runs had the proxy end only its own session again
(`--stand-in-proxy-sign-out-only`, the chart's `oauth2Proxy.endProviderSession: false`), to see
that the check still catches that. Each run has the same steps the tool takes against a cluster.
`desktop/tests/test_cluster_check.py` checks the stand-in's own rules without a browser.

**Result.** Before the fixes: with the proxy's own sign-out, 29 checks passed and 2 failed; with
the provider's session ended too, 30 passed and 1 failed. With the fixes, as the chart has it, 31
passed and none failed. With the fixes but the proxy's own sign-out only, 29 passed and 2
failed. Every run passed these: the public address sends a
browser to the provider; the page's API answers 401; the first person signs in with a password
and records 26 s. The recording is 26.1 to 26.3 s long, and the stand-in engine's transcript
comes. Their phone sends a meeting with a photo using their own pairing code, and their page
shows the photo. The second person, signed in on the same browser, finds none of the first one's
meetings, job ids, words or pictures: not in the lists, jobs, people, settings or search; by id
every one is 404; their pages show none of it; and the browser's cache gives back neither the
photo nor the recording. The person outside the users group is refused after a correct password.
Before the fixes, the failures were the same in both runs. (a) Going Back after a sign-out
brought back the first person's Settings page from the browser's back/forward cache, with their
name on it. (b) With the proxy's own sign-out only, the provider's session outlived Sign out:
the next visit was signed in again as the first person, without a password. Ending the
provider's session as well mended (b), not (a). With the fixes and the chart's sign-out, Sign
out ended at the provider's sign-in page, Back showed that page and nothing of the first
person's, and the provider asked for the password again. With the fixes but the proxy's own
sign-out only, (b) came back, and with it a failure of the Back step: the browser had been
signed in again as the first person, so the page Back showed was theirs, and rightly so for
whoever is signed in. That run is why the chart ends the provider's session by default.

**Caveats.** The stand-in imitates oauth2-proxy and Keycloak; it doesn't run them. So this shows
how the page, the server's sign-in and its spaces behave through a browser's redirects and
cookies, and nothing about the real proxy, provider, ingress, chart, image or network. The
transcript is the stand-in engine's. Each run was made once. The same tool has since run
against a real cluster, with the real proxy, provider and ingress and a real model
([The chart, on a kind cluster](#the-chart-on-a-kind-cluster)).

**Marks.** Agent-run, 11 December 2026, the runs with the fixes by the agent that merged them.
`test_cluster_check.py` is automated (six tests). The browser check is not part of the suite.
Not agent-checked, not person-checked.

## The chart, on a kind cluster

**Question.** Whether the deployment the chart and the container make holds up with the real
programs around it: the image builds from its lock files; oauth2-proxy, Keycloak and
ingress-nginx sign people in and out as the chart sets them up; people are kept apart through
the whole stack; the server loads its models from their volume with no network; one person's
single-user library moves into their space; and none of the test realm's secrets is on a
program's command line, where any account on the machine could read it.

**Data.** The three invented people of the kind harness's test realm (`deploy/kind/realm.json`):
ada, in the users and admins groups; grace, in the users group; mallory, in neither. Their
passwords and the realm's secrets were made by `up.sh`, and made anew for stage 1d's cluster. The JFK clip
(public domain), from Chrome's fake microphone and as a phone's recording. Meetings, a photo and
a single-user library made up by the checks. Parakeet TDT 0.6B v3 at revision `541d1f99…`, from
Hugging Face, carried in as a bundle.

**What ran.** Candidates of the first multi-user stage, before the one committed: each is the
code at commit `3755514` with the stage's changes on top. Four were run, in turn:

- the stage's parts stacked before they were merged;
- *stage 1c*, the parts merged;
- *stage 1d*, stage 1c with the fixes of the code's review;
- *stage 1e*, stage 1d with the fixes of what its run found and of a second review, and the rule
  for a server with no GPU (below, with the two faults its first run found).

The first run found two faults (below), whose fixes were put on top of stage 1c and stage 1d
for their runs. Stage 1d with those two fixes is the base of the candidates after it.

**Method.** One Linux machine (56 cores, shared with other work and busy), in the account's own
rootless docker, with what `deploy/kind/env.sh` and the chart pin: kind v0.33.0 and its node
image for Kubernetes 1.35, ingress-nginx 1.15.1, Keycloak 26.8.2, oauth2-proxy v7.15.6. Plain
HTTP throughout, the ports on 127.0.0.1 only. **CPU only**: that docker gave containers no GPU,
and setting up its GPUs (`host-setup.sh` changes the docker's default runtime) was not done on a
machine whose GPUs and docker other work was using. For each candidate, a fresh cluster, and in
order:

1. the CPU image built from the candidate (`docker build ... --build-arg FLAVOUR=cpu`); for
   stage 1c and stage 1d, the files of `audiocool_desktop` in it compared with the candidate's
   by SHA-256;
2. `helm unittest` and `pytest deploy/tests`;
3. `deploy/kind/up.sh`, then `deploy/kind/check.sh` (`check.py`'s checks of people kept apart
   through the whole stack, and the pods, the volume, the network closed, the models loading
   offline);
4. `deploy/kind/carry-bundle.sh` with the Parakeet bundle, then `check.sh` again, which then has
   Parakeet transcribe the clip in the pod;
5. `desktop/tools/cluster_check.py` against the cluster, in headless Chrome 159, muted, with one
   profile throughout ([Signing in, through a browser](#signing-in-through-a-browser) has its
   steps);
6. `deploy/kind/check-copy-in.sh`, which moves a made-up library into ada's space with
   `copy-in.sh` and checks what ada and grace then have.

Besides those, short probes against the real proxy, by scripts that are not in the repository:
of three findings of the code's review that had been reasoned from oauth2-proxy's source but not
run (what happens when somebody leaves the users group, what a caller's own `X-Forwarded-Uri`
does, and where a crafted sign-out link sends a browser), and of what somebody the server
refuses gets and what a library sent to the wrong person does. Stage 1c's `up.sh` (again, on its
cluster) and stage 1d's `up.sh`, `check.sh`, `carry-bundle.sh` and `check-copy-in.sh` ran under
`strace -f -e trace=execve`, which writes down every program they start with its arguments; only
the count of command lines holding one of the six secrets was kept, and the trace deleted. The
CUDA lock was installed alone, without building the image or using a GPU: by the Dockerfile's
own `pip` command, in its own base image (by digest), into a folder deleted afterwards.

**Results.** The harness's scripts, run by run:

| Step | The parts stacked | Stage 1c, with the two fixes | Stage 1d, with the two fixes |
|---|---|---|---|
| CPU image | built, 1.86 GB | built, 1.86 GB | built, 1.86 GB: PyAV 19.0.2, PyJWT 2.15.1, cryptography 51.0.1, torch 2.8.0+cpu, user 10001 |
| `helm unittest` | 94 passed | 109 passed | 120 passed |
| `pytest deploy/tests` | not recorded | 68 passed | 73 passed |
| `up.sh` | up in 178 s | up in 164 s | up in 173 s |
| `check.sh` | 69 ok, 1 failed | 70 ok, 0 failed | 70 ok, 0 failed |
| `carry-bundle.sh` | carried in | carried in, 49 s | carried in, 52 s |
| `check.sh` again | 70 ok, 1 failed | 71 ok, 0 failed | 71 ok, 0 failed |
| `cluster_check.py` | 31 ok, 0 failed | 31 ok, 0 failed | 31 ok, 0 failed |
| `check-copy-in.sh` | stuck, then 5 ok | 5 ok, 0 failed, in 24 s | 5 ok, 0 failed, in 22 s |

The two faults the first run found, both of the harness and the chart's script, not of the
server: (1) `check.sh` failed one check on a healthy cluster, as an earlier check has grace's
phone send a meeting under the id of ada's on purpose, and the later one took grace's own meeting
of that id for ada's; it now tells them apart by their words. (2) The copy-in Job waited for the
word to copy with an empty file not counting, while the README, `copy-in.sh` and the Job's own
log say to give it with `touch`, which makes an empty file: so the Job waited, with the server
stopped, until a word with something in it was given by hand, and then copied. It now takes an
empty file, and a test gives the word with `touch`. With the fixes, `check-copy-in.sh` went
through in 22 to 24 s.

What `cluster_check.py` showed, the same on all three: nobody signed in is sent to Keycloak, and
the page's API answers 401. Ada signs in with her password and lands on AudioCool as herself.
She records 26 s from the fake microphone, and the transcript comes from Parakeet on the pod's
CPU, with "country" in it. Her phone, with her own pairing code, sends a meeting with a photo,
and her page shows it. Sign out ends at Keycloak's sign-in form, as the proxy ends Keycloak's
session too; Back shows nothing of hers, and a wrong password gets nowhere. Grace, on the same
browser, gets nothing of ada's from the API's lists, search, ada's ids, the pages or the
browser's cache. Mallory gets her password right and is refused.

**Somebody who leaves the users group.** Grace signs in and takes her pairing code and an agent
token; she is taken out of the users group at Keycloak and signs in again in a fresh browser.

| | The parts stacked: the proxy filtering by group | Stage 1d: the proxy lets in whoever signs in, the server filters |
|---|---|---|
| Her new sign-in | 403 from the proxy at its callback: it never reaches the server | through the proxy; 403 from the server ("your account isn't allowed to use this AudioCool") |
| Her pairing code and agent token, at once | 200 and 200 | 401 and 401 |
| The server's log | nothing | her code and token stop, as her browser sign-in was refused |
| The browser session she had before | 200 until the proxy renews it (240 s), then 403 and its cookie taken away | 200 until the proxy renews it (240 s), then 403 from the server |
| Her code and token about 330 s after she left | still 200 and 200 | still 401 and 401 |

Put back in the group, she signs in again and her code answers 200 again (stage 1d). So the
chart no longer gives the proxy the group to check, as the server can stop the codes only of a
refusal it sees.

**A caller's own `X-Forwarded-Uri`**, nobody signed in. On the parts stacked, with
`--reverse-proxy` on, the header took a request for `/ui/api/sessions`, `/` or
`/ui/api/admin/accounts` past the proxy's sign-in when it named a path the proxy lets through
(`/api/x`, `/mcp`), and the server answered: 401 every time, as its own check held. The proxy
warned at start that it believed every caller's `X-Forwarded-*` headers. On stage 1d, with
`--reverse-proxy` off, the proxy answered those requests itself, as it does without the header
(401, or the way to sign in), and gave no warning; sign-in, sign-out and the phone's routes
worked as before.

**A crafted sign-out link** (stage 1c and stage 1d): with grace signed in,
`/oauth2/sign_out?rd=/%7Bid_token%7D` signs her out and sends her browser to `/` followed by her
ID token, as the chart README says. Given to the server every way it takes a token (as a bearer
on `/api/v1/sessions` and on `/mcp`, and as `X-Forwarded-Access-Token` on `/ui/api/info`), that
ID token gets 401 each time; her access token, as a control, 200. The token was never printed and
the redirect not followed.

**The proxy's arguments** (stage 1d): the proxy starts with every argument the chart gives it,
and `--scope=openid profile email` is one argument in the running pod.

**Secrets on command lines.** Stage 1c's `up.sh` started 104 programs, of which three had
secrets among their arguments, all six of the realm's secrets between them. Stage 1d's `up.sh`,
`check.sh` twice, `carry-bundle.sh` and `check-copy-in.sh` started 559 programs, and none had
one. With the stage 1d cluster running, none of the six was on the command line of any of the
machine's processes (some 3,300); a made-up value put on a command line as a control was found
the same way.

**A library sent to the wrong person** (stage 1d): `copy-in.sh` with ada's subject and grace's
username. The Job said whose the space was, refused, and ended having copied nothing; the server
was never stopped.

**Found by the stage 1d run**, and still in that candidate:

- The refused copy-in left its Job in the release, and the packed library in the harness's
  state folder. The next try, with the right username, was refused by Helm ("field is
  immutable"), as the corrected Job had the failed one's name. Taking the Job out by hand
  (`helm upgrade ... --reuse-values --set copyIn.enabled=false`) let `check-copy-in.sh` pass
  again, 5 ok.
- Mallory, refused by the server after a correct password, gets a line of plain text with no way
  to sign out, while her proxy session lasts (up to `oauth2Proxy.cookieExpire`, 12 hours): on a
  browser people take turns at, everybody after her gets the same line until somebody clears
  its cookies or knows the sign-out address. `cluster_check.py` has nobody sign in after her.
- When grace was in no group at all, Keycloak left the groups out of her token, and the server's
  log gave her refusal as a provider set up wrongly.
- The admin's list of accounts didn't show that grace's code and token had stopped, or why.

**The CUDA lock**, installed alone (stage 1c): 91 packages, as many as the lock pins, none
refused for a hash not in the lock; `pip check` found nothing broken; torch 2.8.0+cu128, PyAV
19.0.2, PyJWT 2.15.1, cryptography 51.0.1; `python -m audiocool_desktop --help` ran. 7.3 GB, in
148 s.

**Stage 1e, on the CPU cluster** (12 December 2026). Stage 1e is stage 1d with the fixes of the
findings above, the rule for a server with no GPU (only the recorder's own jobs wait), the fixes
of a second review of the code, and the Record page's capture as it was then. Its run went as
stage 1d's did, on a fresh cluster (`down.sh`, then `up.sh` with new passwords), with three more
probes: what somebody in neither group meets after signing in, as `cluster_check.py` now has
somebody sign in after her; a copy-in refused and then put right; and two people at once with a
real speech model. Every step that the wrapper runs under `strace` was traced, as for stage 1d.

The first run found two faults of the candidate (and a comment in `deploy/kind/values.yaml`
that named an option `up.sh` doesn't have), and it was run again, whole and on a fresh cluster,
with their fixes:

- `check.sh`, started the moment `up.sh` ended, got 503 from ingress-nginx for every request from
  outside (10 failed, and the checks of people kept apart could not start). The proxy's pod had
  been ready for four seconds, and until it was the ingress's log had said the proxy's Service
  had no endpoint; its first answer that was not 503 was to the next request from outside, two
  minutes later. `up.sh`
  now waits until the ingress hands `/healthz` on (`wait_entrance` in `deploy/kind/env.sh`, up to
  180 s) before it says the cluster is up.
- In the probe of somebody leaving the users group, grace signed in, was taken out of the group
  and was refused within one second, as the probe does it. The browser she had first signed in
  with then made her pairing code and agent token work again at once (200 and 200, where stage 1d
  had 401 and 401), until the proxy renewed its token four minutes later and she was refused
  again. Its token named the users group and had been issued in the same second as the refused
  one, and a token's time of issue is in whole seconds: the server took it for one issued after
  the refusal. A token of the same second as the refused one no longer ends a refusal.

The image's `audiocool_desktop` files were compared with the candidate's by SHA-256 (51 files,
the same). Run again with the two fixes:

| Step | Stage 1e, with the two fixes |
|---|---|
| CPU image | built, 1.86 GB |
| `helm unittest` | 144 passed |
| `pytest deploy/tests` | 115 passed |
| `up.sh` | up in 171 s |
| `check.sh` | 70 ok, 0 failed |
| `carry-bundle.sh` | carried in, 54 s |
| `check.sh` again | 71 ok, 0 failed; Parakeet transcribed the clip in the pod with no network |
| `cluster_check.py` | 34 ok, 0 failed |
| `check-copy-in.sh` | 6 ok, 0 failed, in 24 s |
| `two_people_check.py` | 67 ok, 0 failed |

What `cluster_check.py` showed, besides what it showed of stage 1d: Parakeet's transcript on
the pod's CPU had "country" in it. Mallory, refused after her correct password, is shown a page
that says so with a Sign out on it, which goes where the page's own Sign out goes; with it her
sessions end, and the next visit asks for a password. Ada then signs in on the same browser, and
is ada: the refused sign-in before keeps nobody out (the stage 1d finding is mended). The probe
of the same, which asks as a script does and not as a browser, still gets the one line of plain
text, as every request that isn't a browser's page does; through her proxy session every page,
script and API route answers 403, and the proxy's sign-out ends her session.

**Somebody who leaves the users group** (stage 1e with the fixes): her new sign-in is refused by
the server, her code and token answer 401 at once and throughout, still 401 about 330 s later,
and the browser session she had before gets 200 until the proxy renews it (240 s), then 403. The
server's log now gives her refusal as somebody in no group at all
("the token has no 'groups' claim, and other tokens for 'audiocool' have had it: they are in no
group at all (Keycloak then leaves the claim out)"), not as a provider set up wrongly, and says
her code and token stop. The admin's list of accounts gives when she last signed in through the
browser, when her sign-in was refused, and when her code and token would lapse by days. Put back
in the group, she signs in again and her code answers 200.

**A library sent to the wrong person** (stage 1e): `copy-in.sh` with ada's subject and grace's
username. The Job said whose the space was and refused, nothing of the library reached ada's
space, and the server was never stopped. `copy-in.sh` then took its Job out of the release again
and deleted the packed library: no copy-in Job, ConfigMap or NetworkPolicy was left in the
namespace, the release was deployed with `copyIn.enabled` false, and nothing was left in the state
folder. The next try, with the right username (`check-copy-in.sh`), went through with nothing done
by hand: 2 of 2 meetings in ada's space, none in grace's, and the Job and the packed library gone
again (the stage 1d finding is mended).

**The proxy** (stage 1e): the probes of a caller's own `X-Forwarded-Uri` and of a crafted
sign-out link gave what they gave on stage 1d: 401 for every request that named a path the proxy
lets through, and an ID token that gets 401 every way the server takes a token, against 200 for
the access token.

**Secrets on command lines** (stage 1e): `up.sh`, `check.sh` twice, `carry-bundle.sh` and
`check-copy-in.sh` were traced, in both runs; in none did a program start with one of the six
secrets among its arguments.

**Two people at once, on the processor.** The owner's rule for a server with no GPU is that while
one person records, only that person's own jobs wait, and everybody else's go on, even if the live
text lags. `desktop/tools/two_people_check.py` ran against the CPU cluster with Parakeet carried in
(`models.speech` its one model; the server with `app.threads` 2 and no CPU limit), in two headless
Chromes 159, muted, one profile each, signed in at once through the real proxy and provider. Ada's
fake microphone played the JFK clip (`desktop/tests/data/jfk.m4a`, 11 s, public domain) again and
again; each upload was that clip as a WAV with a different length of silence after it. The tool's
header gives its steps. It started with the server's pod just restarted (the copy-in before it),
so grace's first job loaded the model. Results, of one run on one busy machine (56 cores, load
about 27), by the tool's own watch of the pages (to a poll's half second) and, in brackets, the
server's log:

- Grace's first job, with nobody recording: 8.2 s (8.3 s, of which 4.5 s loading Parakeet).
- While ada recorded, grace uploaded the clip twice. Both her jobs ran and were done while ada
  still recorded: 2.7 s and 3.9 s (4.2 s and 4.1 s; each loaded Parakeet for a job of its own,
  beside the live text's, with one of the processor's two threads), 6.5 s from her upload to the
  last one over. While one waited, her Jobs page said how many were ahead of it.
- Ada's own upload, made while she recorded, waited until she stopped, and her pages said it
  waited. She stopped, her recording became one meeting 26.4 s long (26.2 s by the tool's clock),
  and her recording's job and her upload's ran then: 5.1 s and 3.1 s (5.4 s and 2.8 s).
- Ada's live text, with grace's jobs beside it: each line was on her page a median of 2.9 s after
  the end of what it says, 5.2 s at most (8 lines); the server said its text ran a median of
  2.3 s behind, 4.0 s at most (51 readings). With nobody else's jobs beside it, on another
  machine, it was 1.0 s and 1.8 s ([Live text](#live-text)): not measured here alone.
- The clip's words: ada's live text read "My fellow Americans. Ask not! What your country can do
  for you. Ask what you can ...". All five transcripts, ada's two and grace's three, were
  Parakeet's on the pod's CPU and had "country" in them. The four of the uploads began "And so, my
  fellow Americans, ask not what your country can do"; ada's recording, from Chrome's fake
  microphone, began "My fellow Americans, ask not what your country can do for you", as
  `cluster_check.py`'s recordings have on every cluster run.
- Grace was told nothing of ada's recording: her API answers, her Record page and the live state
  a recording of hers starts in were as with nobody recording, her jobs said nothing of where they
  ran, and ada's stream and meetings were 404 to her by id. Afterwards each found only their own
  meetings, jobs and voices, in their API answers, search and pages, and by id.
- Memory: the server's container (limit 6 GiB) reached a peak of 2.47 GiB (`memory.peak` of its
  cgroup, read after the run; the pod had started 4 minutes before it, and had not restarted),
  with the live text's Parakeet and a job's own Parakeet loaded at once. The figure counts the
  page cache of the files the container read, model files included; in the run of the last
  candidate, below, it was 0.95 GiB.

**Caveats (stage 1e).** As for the runs before, and: the candidate is not the code committed (its
last changes were to tests and the docs). The two-people run was made once; its times are of one
busy machine, where a job loading a model of its own and the live text shared two threads, and the
first job's time includes loading the model. What the phone does against a signed-in server has not
run (out of scope this round, and no phone was paired with the cluster); nor have TLS, a Gateway
API route, a cluster that really has no internet, two people recording at the same time, and more
than two people at once.

**Marks (stage 1e).** Agent-run, 12 December 2026, by an agent that ran the harness's own scripts
through the same wrapper as for stage 1d, the probes (neither in the repository), and
`two_people_check.py`, holding the cluster to itself while they ran; the same agent read the
ingress's and the server's logs to find the two faults' causes, and made the fixes, each with a
test that fails without it. `helm unittest`, `pytest deploy/tests` and the desktop's tests are
automated. Not agent-checked: no second agent has gone over this run. Not person-checked.

**On the GPUs, stage 1e** (12 December 2026). The `cuda` image of stage 1e built on the GPU
agent's cache in 1 s: only the server's own layers ran, as its locks were unchanged (7.83 GB).
`up.sh --gpu` with it, on the GPU cluster made earlier, failed in Helm: the models Job was named
by its models and its fill settings alone, but its pod holds the image, and a Job's pod can't be
changed ("field is immutable"). As the chart keeps a finished models Job for a day, every upgrade
to a new image within a day of the last fill failed this way, after the server had already been
rolled to the new image. The Job is now named by a hash of its pod as well, as the copy-in Job is;
`up.sh --gpu` then upgraded the release in 45 s, and the new Job checked the full models volume
(8.51 GB) in 29 s. `check-gpu.sh`, `check.sh`, `cluster_check.py` and `two_people_check.py`
with real speech on a GPU did not run: in the three hours that followed, every GPU of the
machine was in other people's use or held by another server, and none was taken from them. Two
people at once with real speech models on a GPU is still not measured. (`check.sh` and
`check-gpu.sh` ran later on stage 1e as committed: see the end of [The server on a GPU, in a
cluster](#the-server-on-a-gpu-in-a-cluster).)
Marks: agent-run (the build and the upgrade); the Job's naming is automated
(`deploy/tests/test_models_job.py`, `tests/models_test.yaml`). Not agent-checked, not
person-checked.

**The last candidate, again** (12 December 2026). With the fixes of the second review, the CPU
cluster's release was upgraded to an image of the last candidate and run through the same wrapper
again, every harness script traced: the image built (the server's own layers), `helm unittest`
147 passed, `up.sh` upgraded the release in 54 s, `check.sh` 71 ok, `cluster_check.py` 34 ok,
`check-copy-in.sh` 6 ok, and the refused copy-in went as before (refused, nothing left behind, the
next try through). No program started with one of the six secrets among its arguments. Both
images' `audiocool_desktop` files (51) were the candidate's, by SHA-256. `two_people_check.py`
now also checks that a job already running when somebody starts to record goes on, that no job
goes back to the queue or shows its progress go back, that the number ahead in a person's API
answers is right, that a job beside a recording shows only the phases it shows with nobody
recording, and that the live text keeps up with the whole recording: 79 ok, 0 failed. Grace's
first job, with nobody recording, took 7.3 s (loading Parakeet included). While ada recorded,
grace's two uploads took 3.9 s and 2.7 s, and a longer one of hers, already running when ada
began, 16.2 s; all three were done while ada still recorded. Ada's two jobs took 5.1 s and 2.5 s
once she stopped. Each line of her live text was on her page a median of 2.7 s after the end of
what it says, 3.7 s at most (4 lines); the server said a median of 1.6 s, 3.9 s at most (28
readings). The server's container reached 0.95 GiB (`memory.peak`; the pod had started a minute
before the run). On the GPU cluster only what runs without the server: the `cuda` image built
(1 s), and `up.sh --gpu` read the GPU the cluster was made with from its node and refused another
choice before it changed anything; the release was left as it was, with no server pod. Its
pod was not started, as the cluster's GPU had another server of ours on it, one other people use.
Marks: agent-run; not agent-checked, not person-checked.

**Caveats.** The candidates are not the code committed: what this records is the stage as it
was before its last changes. On the CPU cluster only; what ran on a GPU is in [The server on a
GPU, in a cluster](#the-server-on-a-gpu-in-a-cluster): two people's jobs on the GPUs, the summary
model's mounts and the summary model on a second GPU have not run on a cluster. `host-setup.sh --check` found everything it checks present
but the free space, less than the 100 GB it asks for (the CPU runs used about 10 GB);
`host-setup.sh` itself was not run, as the account's rootless docker was there already. One
node, plain HTTP, no TLS, no Gateway API route; the NetworkPolicies stand in for a cluster with
no internet. Phones are stood in for by the checks' requests, and no real phone paired with the
cluster. Each run was made once; the times are of one busy machine.

**Marks.** Agent-run, 11 December 2026, by an agent that ran the harness's own scripts through a
wrapper of its own, and the probes, neither in the repository. `helm unittest` and
`pytest deploy/tests` are automated. Agent-checked only in part: the probes of the proxy
confirmed, by running it, what agents reviewing the code had read in oauth2-proxy's source, and
the count of secrets had a control. Not person-checked.

## The server on a GPU, in a cluster

**Question.** Whether the chart's GPU half works in a real cluster: the cuda image builds, a kind
node gets a GPU from a rootless docker, NVIDIA's device plugin offers it, the server's pod is given
it under the restricted pod security standard, and the speech models run on it there; and, on a
machine whose other GPUs are in other people's use, whether the node and its pods can be kept to
the one GPU they were given.

**Data.** The JFK clip (`desktop/tests/data/jfk.m4a`), in the pod and from Chrome's fake
microphone. The kind harness's three invented people (`deploy/kind/realm.json`).

**What ran.** Stage 1d ([The chart, on a kind cluster](#the-chart-on-a-kind-cluster)) with the
GPUs' part of the harness that stage 1e has (`AUDIOCOOL_KIND_GPUS`, `AUDIOCOOL_KIND_NODE_DATA`, the
node's CDI spec made in the node), on 12 December 2026; stage 1e's first try on the GPUs is at the
end of that section, and stage 1e as committed at the end of this one.

**Method.** On a shared machine with eight RTX A5000s (24 GB each, driver 595.112.07, NVIDIA
Container Toolkit 1.20.2), of which one was free: this account's rootless docker (29.9.3) given
the GPUs as `deploy/kind/host-setup.sh` does it (a CDI spec, the NVIDIA runtime as docker's
default with settings of the account's own, CDI on), and host-setup's three `docker run` tries.
The cuda image built from `desktop/Dockerfile` (`FLAVOUR=cuda`). A second kind cluster beside the
CPU one, with its own name, state, network and ports, made by `deploy/kind/up.sh --gpu` with
`AUDIOCOOL_KIND_GPUS` naming the free GPU and `AUDIOCOOL_KIND_NODE_DATA` putting the node's images
and the models volume on a second disk; real Keycloak 26.8.2, oauth2-proxy v7.15.6, ingress-nginx
and NVIDIA's device plugin v0.20.2. Then `deploy/kind/check-gpu.sh`, `deploy/kind/check.sh`,
`deploy/kind/carry-bundle.sh` with a bundle of Parakeet and `check.sh` again, and
`desktop/tools/cluster_check.py` against the cluster (headless Chrome, muted). `up.sh --gpu` and
`check-gpu.sh` were then run once more on the same cluster.

**Result.**
- Docker: hello-world ran; a container asking as kind's node does (privileged, by a mount) and one
  asking by CDI (`--device nvidia.com/gpu=all`) each listed the eight GPUs; one that didn't ask got
  none. One asking by CDI for a single GPU had only that GPU.
- The cuda image built in 213 s, 7.83 GB (torch 2.8.0+cu128). In a container given one GPU,
  PyTorch saw it.
- The first `up.sh --gpu` failed: the device plugin's pod could not start, because the node's CDI
  spec, the host's mounted in, named a file of the driver where it is on the host
  (`/usr/share/vulkan/icd.d/nvidia_icd.json`), and the host's runtime puts it elsewhere in the node
  (`/etc/vulkan/icd.d/`). `up.sh` now makes the node's spec in the node. With that, `up.sh --gpu`
  made the cluster in 487 s (the speech models downloaded into the volume), and the node offered
  exactly one GPU.
- `check-gpu.sh`: 10 checks passed, none failed. The server's pod asked for one GPU with the
  runtime class `nvidia`, its nvidia-smi listed only the GPU it was given (by UUID), and the
  namespace still enforced the restricted standard. PyTorch saw one RTX A5000. Parakeet TDT 0.6B
  v3 and Qwen3-ASR 1.7B each transcribed the clip on `cuda:0` ("ask not what your country can do
  for you"). The run made again later gave the same 10.
- `check.sh`: 71 passed, none failed; after the bundle was carried in, 71 again.
- `cluster_check.py`: 31 passed, none failed, in 423 s. The recording's transcript came from
  Qwen3-ASR 1.7B, which the server put on GPU 0 (its log: 23.2 of 24.0 GB free there) and loaded
  in 8.3 s.

**Caveats.** One GPU only, so nothing here shows two GPUs in one pod, the summary model on a
second GPU, or the summary model at all (`up.sh --summaries` was not run: it doesn't fit beside
both speech models on one 24 GB card). Two people at once with real models was not run. A kind
node is a privileged container, so it has every GPU's device file whatever it asks for; what keeps
its pods to the chosen GPU is the node's CDI spec, which names only that one. The machine was
busy (load 35 to 50 on 56 cores), so the times are only a guide. Each run was made once, apart
from `up.sh --gpu` and `check-gpu.sh`, which were made twice.

**Marks.** Agent-run, 12 December 2026. The scripts' own rules (the GPUs chosen, the mounts, the
seeding and emptying of the node's folders) are automated, in `deploy/tests/test_kind_scripts.py`.
The cluster runs are not part of the suite. Not agent-checked, not person-checked.

**Stage 1e as committed, on a GPU, with Qwen3-ASR alone** (12 December 2026). The `cuda` image of
the commit (its 51 `audiocool_desktop` files the commit's, by SHA-256) on a new kind cluster, made
by `up.sh --gpu` with the one RTX A5000 that had room (`AUDIOCOOL_KIND_GPUS`, by UUID) and a values
file of the cluster's own on top of `values-gpu.yaml`, whose speech models are Qwen3-ASR 1.7B and
its aligner alone. Parakeet was left out at the owner's word: they want the best transcription
there is, and take Qwen3-ASR for the better of the two, which has not been measured on open data.
`up.sh --gpu` made the
cluster in 6 min 11 s, the speech models downloaded into its volume. `check.sh` passed 79 checks
and failed none, `check-gpu.sh`'s among them, and `check-gpu.sh` on its own 9: the volume held the
text reader, the voiceprint model, Qwen3-ASR 1.7B and its aligner, every file as pinned, and no
Parakeet; the server's pod had the one GPU given to the node; Qwen3-ASR 1.7B transcribed the clip
on `cuda:0`. Then `up.sh` ran again with the logins of `deploy/kind/logins.json`, in 45 s: the
realm had changed, so Keycloak started again, and the speech models were not fetched again.
`check.sh` passed 81 and failed none, the two more being the login `admin`, which signed in through
Keycloak's form, got the app's page, and was `admin`, an admin, by the server's word. Last, a
headless Chrome (muted) on another machine of the network, through an HTTPS proxy in front of the
cluster's two ports (the machine, the proxy and the script that drove the browser are not in the
repository), went through the whole way three times, 41 checks each, none failed: ada signed in
(0.3 to 0.5 s after the click, as everybody did), recorded 25 s with live text from Qwen3-ASR,
and got a session as long as the time recorded (25.2 s for 25.1 to 25.2 s) and its transcript
5 s after Stop; she uploaded a 65.0 s file (12.5 MB) from the Import page, transcribed 8 to 10 s
after she chose it; grace saw none of it; mallory was refused, on a page with a way to sign out,
and the API refused her (403); admin signed in, was an admin, got the admin settings and signed
out; ada deleted what she had made and signed out; every request stayed on the proxy's address,
none got a 5xx, none failed. The browser check's first three rounds had each stopped at mallory's
step, on a fault of its own: it asked the API from the refusal page, whose policy
(`default-src 'none'`) lets it make no request, and Chrome kept to that; it now opens the API's
address as a page instead. `cluster_check.py` and `two_people_check.py` did not run on this
cluster; they ran on the next one (below).
Marks: agent-run. The logins' rules are automated (`deploy/tests/test_kind_logins.py`). Not
agent-checked, not person-checked.

**Two people at once and a person's whole way, on the GPU, with Qwen3-ASR alone** (12 December
2026). The same image and values on the same machine, the cluster made again by `up.sh --gpu` on
another of its GPUs (by UUID), `check.sh` and `check-gpu.sh` passing. A headless Chrome (muted) on
that machine drove `desktop/tools/cluster_check.py` three times, 34 checks each, none failed:
ada signed in 0.5 to 0.8 s after the click, recorded 26 s from the fake microphone (the JFK clip
again and again), and had a recording of 26.2 s, whose transcript by Qwen3-ASR 1.7B on the pod's
GPU (2.3 to 2.8 s, by the server's own record of the job) was on her page 4.6 s after Stop (the
check looks every 2 s); the model loaded in 8.6 s as the first recording began. It drove
`desktop/tools/two_people_check.py` three times. While ada recorded, grace's three jobs ran on the
processor, each with a copy of the model of its own, as the server's rule for a server with one
GPU has it (its record of each: `cpu`): 105 to 115 s for 72 s of sound, the first of them started
again from the beginning when the recording began, and 23 to 26 s for 11 s, where with nobody
recording the GPU took 1.2 to 1.7 s for 11 s; all three were done while ada still recorded, 141 to
154 s after grace's upload. ada's own upload waited, and once she stopped ran on the GPU with her
recording's job (1.2 to 1.3 s, and 6.6 to 7.2 s for 153 to 165 s of recording). Her live text, by
Qwen3-ASR on the GPU, was on her page a median 1.0 to 1.3 s after each line's end (at most 4.2 to
5.6 s), with at most 4.2 s of the recording without a line. Every transcript and the live text had
the clip's "country", and neither person was told anything of the other's. The first of those
runs failed one check, by a fault of the check's own: it compares the phases grace's jobs show
beside the recording with those it sees of her jobs with nobody recording, and looking every half
second it missed the shorter phases of a job that is over in 1.2 s (the loading phase, a few
milliseconds with the model loaded, and the aligner's, 0.1 to 0.2 s). It now looks every 20 ms,
and names what looking can't tell, the jobs' loading phase, as skipped; the second and third runs
passed, 79 checks each, with that one skipped. On that machine a fresh Chrome also waited 18 to
25 s for a desktop keyring over D-Bus before its first request; the checks' Chrome now keeps the
key in its own profile (`--password-store=basic`), and its first page came in 0.3 s. Beside a
recording on a server with one GPU, a person's job shows "Loading Qwen3-ASR 1.7B" for as long as
its own copy takes to load on the processor, where with nobody recording the same words last
milliseconds. Marks: agent-run. The checks' judging is automated (`tests/test_two_people_check.py`,
`tests/test_cluster_check.py`); the runs are not part of the suite. Not agent-checked, not
person-checked.

## Speaker by speaker and summaries, in a cluster

**Question.** Whether the optional Pandemonium engine runs in the chart's deployment, and the
summary model beside it and the speech models on one GPU. The models Job makes Pandemonium's
environment on the models volume with the image's own Python, and the server runs it in its pod
on a GPU: read-only, offline, under the restricted pod security standard.

**Data.** A 120-second excerpt of AMI meeting IS1009a (the mix of the headset microphones, from
460 s, 16 kHz mono). Its manual annotation has four people speaking in it. CC BY 4.0; not in
this repository. The JFK clip for the GPU checks.

**Method.** The cuda image built from `desktop/Dockerfile`, on the kind cluster of "The server on
a GPU, in a cluster", with one RTX A5000. `deploy/kind/up.sh --gpu --pandemonium`, with
Qwen3-ASR 1.7B and its aligner as the speech models. Then `deploy/kind/check.sh`, and
`deploy/kind/check-gpu.sh` with the excerpt (`check.py --meeting`): a person's command-line
token sends it to the server as an import, the server transcribes it with Qwen3-ASR and then
runs Pandemonium on it by itself, and the check reads how many voices were told apart. Done
twice. Beforehand, the volume's part was filled in a container with the Job's limits (2 GiB,
read-only root), carried as a bundle into a container with no network, and checked there.

**Result.**
- The Job made the environment in 176 s (pip 139 s), 6.9 GB and 56,254 files, each listed with
  its SHA-256. With the models, the part is 9.9 GB. The Job of the next image, with the same
  lock, found it whole and left it alone (80 s). In the container trial it kept within 2 GiB of
  memory.
- The first try on the GPU failed. The image had no C compiler, which Triton (under the engine's
  PyTorch) needs the first time it builds its CUDA driver module and NeMo's Triton kernels. The
  cuda image now has Debian's gcc and the C library's headers (212 MB).
- With that, `check.sh` and `check-gpu.sh` passed, the second one twice. Pandemonium told
  **four voices** apart in the excerpt, as many as the annotation has, and the transcript's lines
  went to all four. The speakers job took 52.9 s the first time in the pod and 46.6 s the second.
  Transcribing the excerpt took 16.9 s.
- Only the number of voices was compared with the annotation, not who spoke when.

**The summary model beside them, on the same GPU.** The image of the branch that also has the
wait for a GPU with room (`gpu.waitForRoom`; `desktop/README.md`, "Waiting for room instead"), on
the same cluster with it on: `up.sh --gpu --pandemonium --summaries`, so that Qwen3-ASR,
Pandemonium and the summary model (Gemma 4 26B, 14.8 GB on the GPU) take turns on the one RTX
A5000, of which CUDA contexts, other programs' and the server's own, held about 1.4 GB. `check.sh` and `check-gpu.sh`
passed again, the excerpt's four voices among them. Then a script outside the repository sent the
excerpt with ada's command-line token and read the session as its jobs ran, and the GPU's memory
every 2 s: Qwen3-ASR transcribed it in 14 s (the GPU at most 8.2 GB in use, the others' contexts
included), Pandemonium told its voices apart in 66 s (at most 5.5 GB), and the summary model wrote
the recap by itself in 8 s (at most 16.6 GB: the recap unloads the speech model first), 90 s after
the import: titled "Multifunctional Remote Control Design Discussion" (the AMI meetings are about
designing a remote control), 210 characters of summary, 3 topics, 1 decision, no action items
and no open questions. Seven minutes later the GPU was back to the 1.4 GB it began with: the
summary model stops after 5 minutes without a request. No job had to wait for room. Only that
the recap was written was checked, not what it says against the meeting.

**On the cluster of "Stage 1e as committed", from another machine.** The same image, on the cluster
of the last paragraph of
[The server on a GPU, in a cluster](#the-server-on-a-gpu-in-a-cluster)
(Qwen3-ASR alone, the logins of `deploy/kind/logins.json`), upgraded by `up.sh --gpu --pandemonium
--summaries` with the wait for room on, in 10 min 26 s. Its models Job fetched the summary model and
Pandemonium's models, made Pandemonium's environment (2 min 23 s, then 32 s to list its files), and
found the speech models as pinned: 30.5 GB on the volume. `check.sh` passed 83 checks and failed
none, and `check-gpu.sh` with the excerpt its 15: four voices of four, the speakers job 56 s, the
excerpt transcribed in 18 s. Then the headless Chrome on another machine of the network went the
whole way three times through the HTTPS proxy, with a step of its own now, in which ada uploads the
excerpt from the Import page and waits for its voices and its recap on its page: 46 checks each
time, none failed. Every sign-in took 0.3 to 0.4 s after the click (mallory's refusal 0.1 to 0.2 s),
and ada's 25 s recording had its transcript 5 s after Stop. The excerpt was transcribed 44 to 56 s
after she chose it, its lines went to four voices, and its recap, of 210 characters and 3 topics
each time, was written 1.5 to 1.8 minutes after she chose it (by the server's log): the summary
model was up in 4.3 to 4.4 s, and each recap took 1.7 to 6.1 s. Her upload of 65 s, transcribed 8 to
10 s after she chose it on this cluster before, was transcribed 40 to 79 s after. That is the queue.
With Pandemonium as the model for voices, each session has a speakers job after its transcript, and
the jobs take turns on the one GPU: Pandemonium took 31 to 47 s for her recording (one voice), 31 to
32 s for her upload, and 32 to 38 s for the excerpt, and each upload waited for the job before it.
The recaps waited for the other jobs and then ran one after another. No job had to wait for room.

**Marks.** Agent-run, 12 December 2026. People's reference: the number of speakers, from AMI's
annotation. Not agent-checked, not person-checked.

**The hybrid engine, in a cluster.** The same kind of cluster with one RTX A5000, the cuda image
built from the branch that puts the hybrid engine in the chart (`up.sh --gpu --hybrid`), Qwen3-ASR
1.7B and its aligner as the speech models, the wait for room on, no Pandemonium and no Parakeet.
Data: the excerpt above, and AMI's longest meeting, EN2002c (its first distant microphone,
Array1-01, 49.5 minutes, 16 kHz; CC BY 4.0, not in this repository).
- The models Job filled the volume with the hybrid's part in 12 minutes: its 10.8 GB of models,
  then about three minutes for each of its three environments, 30.5 GB in all. The Job of an
  image built again under the same tag, which `up.sh` now runs again, found it all as pinned in
  2 minutes.
- `check.sh` passed, and `check-gpu.sh` with the excerpt its 7 checks, twice (two images): the
  three environments see the GPU in the pod and import what their parts need; the hybrid told
  four voices apart, as many as the annotation has, and the transcript's lines went to all four;
  its own transcript had 41 lines, each one voice's, with 39 pairs of lines of two voices going
  on at once. The GPU was at most 8.4 GB in use (8,634 MiB by nvidia-smi, other programs' 1.1 GB
  included).
- The server's container, its memory read from its cgroup (`memory.current` and `memory.stat`
  every half second, `memory.peak` after), with a limit of 48 GiB: at most 19.1 GiB as the cgroup
  counts it (`memory.peak`). At the highest sample (19.1 GiB, as the hybrid finished its
  transcript), 16.6 GiB of it was the page cache of the model files and the environments'
  libraries the container had read, and 2.5 GiB its processes' own (anonymous) memory. The
  anonymous memory was at its highest, 3.1 GiB, while the hybrid's diarizer told the voices apart
  (the page cache then 15.9 GiB), at most 3.0 GiB while the hybrid transcribed the excerpt, and
  1.4 GiB in Qwen3-ASR's job. The limit was never reached (`memory.events`: max 0).
- With the chart's default limit, 8 GiB, EN2002c was imported, transcribed by Qwen3-ASR (94 s)
  and its voices told apart (30 s, four voices), and the hybrid began its own transcript. Less
  than two minutes into that, 4.4 minutes after the import began, the machine's systemd-oomd
  killed the account's docker service, every kind node with it, for memory pressure in the
  account's services; the machine, shared, was short of memory at the time. Until then the
  container was at most 4.2 GiB, well under its limit: its processes' own memory at most 4.0 GiB,
  the page cache at most 0.4 GiB (the files were in the cache already, from the run before, and
  counted elsewhere). The rest of that transcript was not measured.
- Only the number of voices was compared with the annotation, for the excerpt.

**Marks.** Agent-run, 13 December 2026. People's reference: the number of speakers, from AMI's
annotation. Not agent-checked, not person-checked.

## A GPU held for the server

**Question.** Whether a server set to keep one GPU's memory for itself (`AUDIOCOOL_GPU_HOLD`,
desktop/README.md's "Holding a GPU") does so on a real GPU with PyTorch's own allocator: that
another program finds the GPU full, that the server's own models and programs still get their
room there, that the hold has the memory again after each, and what it costs a job in time and
in its transcript.

**Data.** The first four minutes of IS1009a and the whole of EN2002c (49.5 minutes), both from
the distant microphone (AMI, CC BY 4.0, not in this repository); the JFK clip
(`desktop/tests/data/jfk.m4a`, public domain) for the recordings and imports made through a
browser; and tensors of no content for the check of the allocator.

**Method.** On one RTX A5000 (24 GB, 23,474 MiB of it free) of a shared machine, given to the
runs by its UUID, with PyTorch 2.8.0 (CUDA 12.8) in the server's process, on 14 December 2026.
The figures are from the code as committed unless a line says otherwise.

- `desktop/tools/gpu_hold_check.py`, which is in this repository: the hold as the server makes
  it; another program asking for a gigabyte more than the hold leaves; tensors of mixed sizes
  in the process, as a model's; a program of the server's own that takes 3,000 MiB; one that
  asks for a gigabyte more than it was given; a program beside a model in the process; two
  threads' first matrix products while a model has room; and two programs given room at once.
  The driver's free memory is read every 100 ms. Run leaving the server's own half gigabyte
  free, and leaving 8 GB.
- The app itself (its job queue, library and web API in one process, as the tests run it, with
  stand-ins for live text and who-is-who's models), with the hold installed and its thread
  running. The four minutes, imported through the phone API, were transcribed by Qwen3-ASR, by
  the hybrid with Pandemonium, by Qwen3-ASR again and by Pandemonium alone, in that order, so
  that each kind of model follows the other; the whole meeting by Qwen3-ASR and then the
  hybrid. What the hold had, what the driver had free and what PyTorch had cached were sampled
  every 250 ms, and each thing the hold did with the memory was written down.
- The whole meeting with the GPU held and not, by turns, nothing else of these runs going on
  beside them: through the hybrid alone (three times each way), and through Qwen3-ASR and then
  the hybrid (six times held, in three of them with what SE-DiCoW's process did written down
  every second, and twice not). "Not" is the same script with a hold that has nothing, being
  told to leave more free than the GPU has. Once more with nothing held on a GPU of which
  another program had taken all but 13.2 GB, about what a model in the server has under the
  hold; and once, held, with the desktop's test suite running on the processor. These were run
  before the last changes to the code (below); the other bullets' runs were made again after
  them, the app's on the whole meeting once.
- The summary model's own server (llama.cpp, Gemma 4 26B) started under a hold that left 6 GB
  free, asked for one reply and stopped.
- The server itself, started as a hosted one is (`python -m audiocool_desktop` over HTTPS, a
  library of its own) and holding the GPU by its UUID, with the hybrid and Pandemonium,
  Qwen3-ASR for live text and the summary model. A headless Chrome on the same machine, twice
  over: 40 s recorded on the Record page from a fake microphone playing the clip, with live
  text, then the clip as a file of 45 s from the Import page; the server transcribed each with
  the hybrid and wrote each one's recap.

**Result.**

- The hold took the GPU from 23,264 MiB free to 554: 22,528 MiB in placeholders, and 182 MiB
  that it has PyTorch take first (below). Another program that then asked for 1,578 MiB ran
  out of memory.
- A model in the server's process: 4,411 MiB of tensors in the check, and Qwen3-ASR and the
  hybrid's aligner in the app (12 GB given to each). The driver never had more free while they
  were loaded than before: 554 MiB in the check, where PyTorch gave none of its cache back to
  find room for the tensors, and 522 to 554 MiB in the app, on the whole meeting as on the
  four minutes.
- A program of the server's own: the check's was given 4,652 MiB free for its 3,000, took them,
  and the hold had the memory again within 0.2 s of its end, having taken nothing while it ran.
  In the app the hybrid's parts were given 2 to 6 GB of what the hold had (the diarizer, by the
  meeting's length), 8 GB (SE-DiCoW, Cohere Transcribe) and 12 GB (Pandemonium) the same way,
  and the summary model's server 16 GB, on which it started in 4.6 s, wrote 103 tokens a second
  and answered.
- A program that asked for a gigabyte more than it was given ran out of memory, was run once
  more with all the hold had (23,084 MiB free) and ended well; the hold then had everything
  again. Beside a model in the process with 3,111 MiB of its room spare, a program was given
  its room and the model still had those 3,111 MiB after. Two programs given room at once, the
  second before the first had taken anything: 4,652 MiB free for the first, 8,748 with the
  second's on top, and both took their 3,000.
- After every job the hold had all it had before: 22,528 MiB after the four jobs on the four
  minutes and after the two on the whole meeting, with 546 MiB free.
- The server itself: every check of the browser's came out right in both rounds (the recording
  as long as the time recorded, live text, the upload's words on its page), its eight jobs
  ended well (four of the hybrid's, 66 to 70 s each, and four recaps), and its log has no
  error. It held 22,528 MiB as it started and gave the GPU back as it stopped.
- Time, on the whole meeting. The hybrid took 253 to 263 s, by its own count, in eleven runs
  with the GPU held, the one beside the test suite and the one with the code as committed (258
  s) among them, and 257 to 264 s in six with nothing held, the one on the part-taken GPU among
  them: the diarizer 19 to 20 s, SE-DiCoW 107 to 115 s, Cohere Transcribe, the aligner and the
  lines 82 to 88 s together (30 to 31 s of them Cohere Transcribe's), Pandemonium 42 to 46 s.
  Qwen3-ASR took 99 to 104 s either way. Three more runs under the hold took 393 to 403 s, 243
  to 257 of them SE-DiCoW's: see the caveats.
- The transcripts. Pandemonium's of the four minutes was the one made without a hold, line for
  line, times included ([Pandemonium's speakers for the
  hybrid](#pandemoniums-speakers-for-the-hybrid)), and the hybrid's had the same counts (31
  lines in four voices from 351 words, 2 of them given Pandemonium's speaker). On the whole
  meeting the hybrid wrote 777 lines in four voices from 10,561 words (5,950 SE-DiCoW's, 4,611
  Cohere Transcribe's, 60 given Pandemonium's speaker) every time. Run alone, its transcript
  under the hold was the one without in every field of every line. Run after Qwen3-ASR in the
  same process, it was that one again with nothing held, and under the hold another, the same
  in all twelve such runs, the one with the code as committed and those with other sizes of
  placeholder among them: no line's words or speaker differed, but some words' times in 11
  lines did, by 0.56 s at most, and with them four lines' starts or ends; Qwen3-ASR's own
  transcript had 511 lines for 509. By PyTorch's own count it ran out of memory 75 times during
  Qwen3-ASR's job under the hold, in each of the five runs in which that was read, each time
  inside itself (no batch was halved and the server's log has nothing), where the model has its
  12 GB and the half gigabyte left free; with nothing held and 13.2 GB free, on the part-taken
  GPU, not once, and the transcript was the one made with the whole GPU free. With the model's
  room in one piece of 12 GB, tried once, it was 50 times and the same transcript as in pieces
  of 4 GB: so the pieces are not what it ran short for. The likely path from there to the
  aligner's times, read in PyTorch's source (`aten/src/ATen/native/cudnn/Conv_v8.cpp`) and not
  shown by a run: a convolution whose workspace doesn't fit is run by another of cuDNN's plans,
  and that plan is kept for convolutions of that shape for as long as the process lives, the
  aligner's after it among them. Which of the two transcripts is nearer the reference was not
  scored.
- What the runs changed in the code. With the largest placeholders 2 GB, as first written, the
  driver had over a gigabyte free in 152 of 421 samples while Qwen3-ASR was loaded on the whole
  meeting (up to 4,540 MiB) and in 22 of 26 while the aligner was (up to 8,682 MiB): both ask
  for blocks of up to 2.2 GB, PyTorch had none of that size among those it was given, and gave
  its cache back to the driver to find one. They are 4 GB now. And PyTorch keeps a workspace of
  8.1 MiB for cuBLAS for each thread that runs matrix products at once, from the thread's first
  product on; taken while a model had room, it sat in a block the model was given, which the
  driver then couldn't have back. The first runs came back a block short after any model; and
  in the server itself, with two such blocks of 4 GB (the live text's thread and the job's),
  the summary model's server was 0.1 GB short of its room, ran out of memory as it loaded, and
  all four recaps of a first try failed. The server now has PyTorch make eight of them before
  it holds anything (the 182 MiB above), which the threads that come later are given: no block
  of a model's had anything of PyTorch's in it after, in the check, in the app or in the
  server, and a program that needed 21,504 MiB was given it. A second agent then read the code
  for faults in its locking and its counting, trying them against the tests' stand-in for the
  GPU, and three things were changed for it: two programs given room at once each have their
  own (the second had been given what was free for the first, and one of them ran out of
  memory), which the check has as its last step now; a reading of the free memory that fails
  once room has been given no longer leaves that room given for good, with nothing taken ever
  after; and the server waits for the hold's first look as it starts, so that the workspaces
  are made before anything else of it runs on a GPU.
- What the hold does not do. As a model in the server's process is let go of, PyTorch gives its
  memory to the driver and the hold takes it from there, and in between the driver had it free,
  for any program to take: 12,834 MiB for 0.29 to 0.32 s, five times. And a program's share is
  free memory while it runs, as the README says: with Pandemonium's share the driver had 12,834
  MiB free, of which it used 10.1 GB on the whole meeting, by PyTorch's count, and 4.8 GB on
  the four minutes.

**Caveats.** One GPU model and one PyTorch version, and one GPU: what the hold does where the
server loads a model on another GPU than the held one ran against a stand-in in the tests, not
on two GPUs. Nobody else's program asked for the GPU during the runs above but the check's own:
the moments in which the driver had memory free are measured, and what another program does
with them is not. It was seen once, unplanned and not in the runs counted above: a test of the
desktop's suite, run on the same machine with its GPUs in sight, started a second hold on the
same GPU (the test has a stand-in for PyTorch now). Within 11 s of the first hold giving the
hybrid's diarizer its 6 GB, the second had them and the diarizer ran out of memory as it
loaded; run once more with the 15.6 GB the first still held, it lost those to the second as
well, and the job failed with the message for a GPU out of memory. A program beside a model in
the process ran with the check's tensors, not with the app's models. In three runs of Qwen3-ASR
and then the hybrid under the hold (one with the code as it stood before the last changes
above, one before the workspaces were made ahead, one with a placeholder of 12 GB, which the
code doesn't have), SE-DiCoW's part took 243 to 257 s instead of 107 to 115 s and wrote the
same segments with the same memory; the other nine such runs under the hold, and every other
run above, did not. By the GPU's memory, sampled every half second, the time went between
SE-DiCoW's model being loaded and its decoding: 141 to 156 s there, for 6.5 to 11.5 s in ten
runs of the usual length. In the three runs watched every second, all of the usual length, a
data-loading process of SE-DiCoW's own (PyTorch's) was busy there for 5 to 7 s; what it did in
a slow run was not seen. Why was not found: SE-DiCoW's part is the processor's for most of its
time (the GPU was under half busy in 76 to 81 of its 109 to 113 s in three runs of the usual
length), the machine is other people's too, what else ran on it then was not recorded, and a
run with the test suite beside it was not slowed. The same was seen without a hold ([the
hybrid, as the app runs it](#the-hybrid-as-the-app-runs-it): 269 s for 87 s), and all three
here were under it: that the hold has nothing to do with it is not shown. The two transcripts
that differ in their words' times were not scored against the reference.

**Marks.** Agent-run, 14 December 2026. No reference: counts, times and readings of memory. Not
agent-checked, not person-checked: the second agent read the code, not these figures. The check
tool is in this repository; the scripts and outputs of the app's and the server's runs are kept
outside it.

## An instance people keep, on a kind cluster

**Question.** Whether the kind setup's kept mode (`AUDIOCOOL_KIND_KEEP`, the chart README's "An
instance people keep") keeps what people have through what a machine does to it: the logins and
their passwords in Keycloak's own database, each person's library, the settings and the models,
through pods deleted, `up.sh` run again, the node restarted and killed, and the cluster taken
down and made again from the folders; whether a login made with `deploy/kind/login.sh` signs in
once with a password nobody chose and is then asked for its own; and whether wrong passwords
lock a login out for a while.

**Data.** Logins made up for the checks with `login.sh add`, and the three invented people of
the test realm. A library of two sessions made by `check.py --make-library` with the JFK clip
(public domain), moved into a made-up login's space with `copy-in.sh`. A 120-second excerpt of
AMI meeting IS1009a (CC BY 4.0, not in this repository; four people speak in it) for
`check-gpu.sh`.

**Method.** On 15 December 2026, a kind cluster made by `deploy/kind/up.sh --gpu --summaries
--hybrid --pandemonium` with `AUDIOCOOL_KIND_KEEP` naming a folder on another disk than the
node's images, one RTX A5000 given by its UUID, and the cuda image built from commit `2642acd`.
The scripts were this change's, as they stood before its last two changes (the folder written
down as the cluster's only after the secrets are made; a folder inside
`AUDIOCOOL_KIND_NODE_DATA` refused), which have tests and no run on a cluster.

- `deploy/kind/check.sh` and `check-gpu.sh` with the excerpt, and `check-copy-in.sh`.
- A made-up login with the two-session library, checked after each of: Keycloak's pod deleted;
  the server's pod deleted; `up.sh` run again; `docker restart` of the node; `down.sh` and then
  `up.sh` with the same folder and state folder; and `docker kill` of the node, then
  `docker start`. Each time it signed in with the password it had (a script went through the
  sign-in pages as a browser does), and its subject, its sessions and the SHA-256 of every file
  of its space were compared with those before.
- A first sign-in in headless Chrome (muted) on another machine of the network, through an
  HTTPS proxy in front of the cluster: two made-up logins, one of them an admin, each with the
  one-time password from the file `login.sh add` wrote.
- Two full rounds of a person's whole way through the deployment from that browser (the check
  of "The server on a GPU, in a cluster", from another machine), as ada and grace; and again
  after this change was merged with the next section's.
- The lockout: wrong passwords typed into Keycloak's sign-in form for one made-up login until
  it was refused, twice.

**Result.**

- `check.sh` passed (55 checks and its GPU checks' 4, 0 failed), and `check-gpu.sh` with the
  excerpt (4 and 7 checks, 0 failed): the hybrid told 4 voices apart, and its transcript of 40
  lines gave lines to all 4. `check-copy-in.sh` failed the first time, waiting out its timeout for
  a server pod left `Failed` when the node had been restarted (the kubelet came back before the GPU
  was offered); `copy-in.sh` and `up.sh` now delete such pods, and it passed (4 of 4).
- After each of the six, the made-up login signed in with its password, had the same subject,
  2 of 2 sessions, and 6 of 6 files the same. The first run of the step after `docker restart`
  failed in the check's own wait, which had not waited for the pods; run again, it passed.
  After `docker kill` the API server answered in 20 s, Keycloak's log said the realm was
  already there and its import was skipped, every login of the realm had the id and the admin flag
  it had before, the server's pod had its GPU, and one server pod was left `Failed`.
- First sign-in: Keycloak asked for the name and email, then for a new password, both at the
  link's own address; the Record page opened; the admin's settings answered 200; the login with
  a library had its 2 sessions and the other none; the chosen password then signed in with
  nothing asked, and the one-time password no longer did (32 checks, 0 failed). The check's
  first run failed, as it expected the password form first.
- The two rounds passed (66 checks, 0 failed; 216 s and 196 s), and after the merge again (66
  checks, 0 failed; 209 s and 192 s). `check.sh` and `check-gpu.sh` with the excerpt passed again
  then too (55, 4, 4 and 7 checks, 0 failed).
- The lockout: read back from the running Keycloak, `bruteForceProtected` true, not permanent,
  30 failures, waits from 60 s to 900 s, the same after `up.sh` was run again. The login was
  refused after 30 wrong passwords, its right password too while it was locked out;
  `login.sh list` said so; it was let in after `login.sh unlock`, and the second time by
  itself after 61 s.

**What was not measured.** The machine restarted; docker's daemon restarted; a cluster with a
second GPU; a database made new with the lockout set from its first start (the cluster's was
made before `login.sh guard` was written, and set by it afterwards); the longer waits of the
lockout; a mail server, so each login's email is the person's word (oauth2-proxy is told to
take it unverified, and the server uses no email that isn't verified); TLS inside the cluster;
more than one node. Each step was run once.

**Marks.** Agent-run, 15 December 2026, by the agent that wrote the change; the scripts of the
steps are not in the repository. Agent-checked in part: a second agent ran the two rounds, the
first sign-in and the `docker kill` step itself, and ran the suites. Not person-checked.

## A package for a network without the internet

**Question.** Whether the package `deploy/airgap/pack.py` writes is all a machine needs: a
cluster made from it alone, with its node unable to reach the internet, with the server on a
CPU and on a GPU; and what the server does without the models a package leaves out.

**Data.** The JFK clip (public domain). A three-minute excerpt of AMI meeting ES2004a (the mix
of the headset microphones, from 270 s; CC BY 4.0, not in this repository; four people speak
in it). Four pictures of a meeting's screen drawn by `desktop/tests/teams_frames.py`, with
invented names. The test realm's three invented people.

**Method.** On 15 December 2026. The package was written from this change's scripts on commit
`2642acd` (`--with-changes`), with the two images built from that commit, `--parts
summaries,pandemonium` and Parakeet TDT 0.6B v3 at revision `541d1f99…`: 59 files, 39.68 GB,
none larger than 12 GB. It was copied to another folder, checked there against its
`SHA256SUMS`, made read-only, and its source unpacked beside it; everything below ran from that
copy, with `AUDIOCOOL_KIND_PACKAGE` naming it and none of the machine's own kind, kubectl or
helm on the path.

- As soon as kind had made the node, its default routes were taken away (IPv4 and IPv6), and
  the cluster's Service addresses given a route on the node's own link: without any route the
  API server could not reach ingress-nginx's admission webhook. A check before and after each
  stage asked from the node and from a pod for a registry, Hugging Face, PyPI and a public
  address, and for an image the package doesn't hold.
- Stage 1: `up.sh` with the cpu image, then `check.sh`.
- Stage 2: `up.sh --gpu --summaries --pandemonium` with the cuda image on one RTX A5000, then
  `check.sh` and `check-gpu.sh` with the excerpt.
- At both stages a script, not in the repository, went through the server's features as ada by
  the browser's API: Settings, a recording with live text and the screen's pictures, an import
  of the excerpt, the voices told apart, a voice named, and the People page.

**Result.**

- Stage 1 passed (`check.sh`: 57 checks, 0 failed): the volume held Parakeet alone, every file
  as pinned, and it transcribed the clip with no network. Every line of the cut's check held:
  no address answered from the node or from a pod, and an image the package doesn't hold could
  not be pulled.
- Stage 2 passed (`check.sh` 57 checks and its GPU checks' 4, `check-gpu.sh` with the excerpt
  4 and 4, 0 failed): the volume held
  the summaries, Pandemonium and Parakeet, every file as pinned; Parakeet and the summary model
  ran on the GPU; Pandemonium told 4 voices apart in the excerpt, of the 4 who speak in it; the
  recap was written. The cut held after it.
- Stage 1 was run again from the package's last source, and passed; stage 2 ran on the source
  before the last changes to it (the texts of the package's README, and an empty list of parts
  given to helm as `null`), and was not run again.
- Both stages were run once more by a second agent from the package as it was then placed, its
  source commit `3829341`. A first try, with commit `5eef982`'s source, stopped in stage 1:
  `carry-bundle.sh` took the models Job's pod, which had ended well a moment before the Job was
  marked complete, for one that had failed (`3829341` is that fix, with tests). With the fix, stage
  2 passed (`check.sh` 57 checks and its GPU checks' 4, `check-gpu.sh` 4 and 4, 0 failed;
  Pandemonium told 4 voices apart in the 120-second excerpt of IS1009a of the section above, of the
  4 who speak in it), and stage 1 passed (57 checks, 0 failed) on its second run: the first stopped
  in kind's own making of the cluster, the API server not answering within its minute. The cut's
  check held before and after each. The features were not gone through again.
- Tries that failed, and what was changed: the node's list of images did not have Keycloak's
  yet just after its import (`env.sh` now waits up to a minute); `up.sh`'s own `models.parts`
  outranked the package's values, so the models Job waited for parts the package hasn't
  (`up.sh` now sets the package's after them); an empty list of parts given as `{}` was refused
  by the chart's schema; and once the API server did not answer within kind's minute, with
  nothing changed.
- Without the models left out (the text reader, the voiceprint model, Qwen3-ASR, the hybrid's):
  the server offered Parakeet alone, and Settings refused the others (400). Live text ran (7
  lines on the CPU, 11 on the GPU) and the import was transcribed (26 lines; on the GPU 40
  lines of 4 voices, with a recap). On the CPU the voices could not be told apart (400, as on
  any deployment without a GPU). **Two things failed badly.** A recording with a meeting's
  screen got a screen-reading job that ended in an error, the text reader's model not being
  there, and the slides job said the slides' words could not be read. And naming a voice with
  "remember" answered 500, while the People page still said the voice library was on; matching
  a meeting's voices against the library started no job. The package's README says each of
  these; the server was not changed.

**What was not measured.** A cluster with its own registry, ingress and identity provider (the
README's case (a)): `host-setup.sh` with a package has unit tests only. A machine that really
has no internet: only the node was cut off, and the machine's docker, which could still reach
the internet, had images of the package's already. The package carried to another machine. A
kept instance (the section above) made from a package: the two were not tried together.
The bundles made twice are not the same byte for byte.

**Marks.** Agent-run, 15 December 2026, by the agent that wrote the change; the scripts that cut
the node off and went through the features are not in the repository. People's reference: the
number of speakers, from AMI's annotation. Agent-checked in part: a second agent ran
both stages once more from the final package, and the suites. Not person-checked.

## Teams kept in Keycloak, on a kind cluster

**Question.** Whether teams (the chart's `teams.*`: Keycloak groups under `/audiocool-teams`, run
from inside AudioCool through Keycloak's admin API) do through the whole stack what
`desktop/README.md`'s "Teams" says, with the teams client holding no role and only the
fine-grained admin permissions the chart README's "Teams" gives it: what owners and admins may
do, what everybody else may not, and what Keycloak itself refuses that client; and whether
`login.sh teams` gives a realm made before teams what `realm.json` has.

**Data.** The test realm's three invented people (ada, an admin; grace, a user; mallory, neither)
and its group outside the parent, `other-team`; two logins made up for a throwaway realm. No
recording.

**Method.** On 18 December 2026, on the kind cluster made by `deploy/kind/up.sh` with the cpu
image built from this change's working tree (on commit `8287607`, not yet committed), with
Keycloak 26.8.2.

- `deploy/kind/check.sh`. Its `check.py` goes through teams by the browser's API, through
  oauth2-proxy and the ingress, as ada, grace and mallory, and asks Keycloak's admin API with the
  teams client's own token for what Keycloak must refuse it. In the server's pod it asks
  `teams.current_groups`, with the server's own settings, for each of the three and for an id
  Keycloak hasn't.
- `login.py teams`, twice, on a throwaway realm in the same Keycloak, made as a kept instance's
  realm from before teams would be: the users and admins groups, another group, two logins, no
  admin permissions. Then that realm's teams client's token was tried on what it may and may not
  do, and the realm was deleted (a script not in the repository).

**Result.**

- `check.sh` passed on its last run (`check.py`'s 90 checks, then the rest, 0 failed), and
  `check.py`'s part on the run before it too. Ada
  made a team (201); the login search found grace and not mallory; grace, put on it, had it on
  her Teams page, and her next token named it. Grace, no owner, was refused changing anybody
  (403). Ada, its only owner, could be neither taken off nor made a member only (409); she made
  grace an owner, grace made ada a member only, and grace, then the last owner, was refused
  leaving (409). Mallory got 403 from each teams route tried (the page's, the login search, making
  a team, putting somebody on one) and could not be put on a team (400). The users group, the
  admins group, the parent and `other-team` were no team to AudioCool, even for an admin (404).
  Keycloak refused the teams client's own token (403) putting grace in the admins, users, parent
  or `other-team` group, taking ada out of the admins group, putting mallory on the team, and
  making a group under the users group. Grace, an owner, could not delete the team (403); ada,
  an admin, did (204, then 404). `current_groups` gave ada her two groups and grace hers, and
  mallory and the unknown id none.
- Runs before those failed, each in the checks' own code: a list compared before it was sorted;
  a shell pattern that needed a space between two names; one `check.sh` cut short, its script
  edited while it ran; and the first check of `current_groups`, which looked the people up by
  name: Keycloak refuses that client a search of the realm's logins (403), so the check now
  takes their ids from `realm.json`.
- The throwaway realm: the first run of `login.py teams` turned on the admin permissions and made
  the parent group, the client and 8 policies and permissions, and left out the one on
  `other-team`, which that realm hasn't; the second made nothing and set 9 again as they were. The
  client's token then read the parent (200), made a team and its `owners` group (201, 201), put a
  login on the team and took it off (204, 204), read the users group's members and a login's
  groups (200, 200), and deleted the team (204). It was refused (403) putting a login in the admins
  group, taking one out of the admins or the users group, putting one in the parent itself,
  renaming the users group and making a group under it. Its service account had the realm's
  default roles only.
- After a security review's fixes to `teams.py` later that day, `check.sh` passed to the end with
  the image built from the fixed tree, on each of its runs (see [Keycloak's admin API kept from the
  realm's people, on a kind cluster](#keycloaks-admin-api-kept-from-the-realms-people-on-a-kind-cluster)
  for how many). Mallory, not in the users group, could not be put on a team, and grace, who tried,
  was told only that there is no such login (404; before the fixes, 400, with mallory's username). The
  login search found nobody by a part of an address (`@audiocool.test`) and grace by her whole
  address with a capital letter. Grace was refused a team of the team's name in capitals and in
  Unicode's fullwidth letters (409, the same name). The team's group, read with the teams client's
  token, kept ada's id as who made it and a 64-character key of its name.

**What was not measured.** A kept instance itself: the team instance's realm was not touched.
A Keycloak other than 26.8.2. A server of more than one process (the chart runs one), which the
lock on one team's changes would not cover. Many teams or members (the paging has unit tests
only). How soon a change reaches a token, as a time. The Teams pages on this cluster. The
throwaway realm's steps were run once.

**Marks.** Agent-run, 18 December 2026, by the agent that wrote the change; the throwaway realm's
script is not in the repository. Not agent-checked. Not person-checked.

## Meetings shared, on a kind cluster

**Question.** Whether a meeting its owner shares does through the whole stack what
`desktop/README.md`'s "Sharing a meeting" says: for a person it is shared with as a viewer and as
an editor; for a team it is shared with, by that person's token and by their agent token, which
names no groups; for somebody it isn't shared with; and for an admin who opens a meeting that
isn't theirs.

**Data.** The JFK clip (public domain), imported as a meeting of ada's and as one of grace's. The
test realm's three invented people, and a team the check makes.

**Method.** On 18 December 2026, on the kind cluster made by `deploy/kind/up.sh` from the merged
change (the server's sharing, its pages and teams, in the lead's integration tree on commit
`8287607`, not yet committed), with the cpu image built from that tree and Keycloak 26.8.2.
`deploy/kind/check.sh`, whose `check.py` goes through sharing (`shared()`) as ada, grace and
mallory: by their browsers' API through oauth2-proxy and the ingress, by command-line tokens,
and by grace's agent token at `/mcp`. It deletes what it makes.

**Result.**

- `check.sh` passed to the end on the first two runs (`check.py`'s 133 checks each, then the
  rest, 0 failed). The check was changed twice after: its agent asks for the meeting by a word of
  its title, as the agents' list gives 20 meetings at a time and earlier runs' meetings stay;
  and the teams check leaves alone the teams of others under the parent, after a check of the
  pages from a browser on another machine, running at the same time, put grace on a team of its
  own and that check failed on it (the third run: 1 of 133). With both changes it passed to the
  end twice more (133 checks each, 0 failed); its wait for the agent was then made 90 s, from 75.
- The server transcribed the import on the CPU. Before it was shared, grace neither listed nor
  opened it (404). Shared with her by name as a viewer: she listed it among the meetings shared
  with her (ada's, by name), read it and its words with nothing in the answer that is its
  owner's alone (no folder, no `adminOpens`), had its sound, and her search found its words,
  marked as shared with her. Changing its title, deleting it, and reading or changing whom it is
  shared with were refused (403), and it wasn't in her own space (404). As an editor she changed
  its title, which ada's meeting then had; deleting it and changing whom it is shared with were
  refused (403). Mallory's token got 403 for the list of shared meetings, the meeting, its sound
  and the search, and her browser 403 for the meeting.
- Shared with the team instead, by a token of ada's that named the team: grace's own token that
  named it listed the meeting, shared through the team, read it, and couldn't change it (403).
  Her agent token listed and opened it after 40 s and 55 s on the first two runs and 60 s on the
  last two: the server had an answer of Keycloak's about her groups from the run's earlier
  checks of her agent, seconds before, which it keeps for a minute (its log has the times).
- Taken back: grace got 404 for it and no longer listed it, and her agent no longer had it.
- Ada, an admin, found grace's meeting in grace's list of meetings, given without its title,
  and opened it as an admin, her answer without `adminOpens`; changing its title was refused
  (403); grace's answer for it then named ada in its `adminOpens`.
- The two meetings and the team were deleted each time.

**What was not measured.** The pages of sharing (U's check, from a browser on another machine).
How long somebody taken off a team keeps seeing through their agent what is shared with it (up
to the minute the server keeps an answer of Keycloak's). An editor's other changes (a
transcript's lines, voices, jobs), exports, sharing with the users group, and more than one
server process.

**Marks.** Agent-run, 18 December 2026, by the agent that wrote teams and the check (not the
sharing). Not agent-checked. Not person-checked.

## Keycloak's admin API kept from the realm's people, on a kind cluster

**Question.** A security review of teams found that the kind realm's denies (each a permission
with only the negative user policy that names the teams client's service account) permitted
everybody else: any login of the realm, with a token from the realm's `admin-cli`, could make
groups under the users, admins and `other-team` groups, rename them and move them, and so move the
users group under the admins group. Whether the mended realm (each deny with both user policies,
decided unanimously, and `admin-cli` taking no password) keeps every login but Keycloak's own
administrator from those groups and the parent of teams, whether `login.sh teams` mends a kept
realm made before, and whether `check.py`'s new check (`guarded()`) finds the fault where it is.

**Data.** The test realm's invented people (grace, a user; mallory, neither), a login the check
makes (switched off, no password) and deletes, and groups it makes and deletes. No recording.

**Method.** On 18 December 2026, Keycloak 26.8.2 on the kind cluster.

- Two throwaway realms in that Keycloak, imported through its admin API from `realm.json` as
  `fill-realm.py` fills it (the ids made new): one from the realm before the mending (commit
  `a3b10f5` of the integration tree), one from the mended. On the first, `guarded()`, then
  `login.py teams` twice with the mended `realm.json`, then `guarded()` again; on each, the
  permissions' policies read back, and the teams client's token tried on a team of its own. Both
  realms were deleted (a script not in the repository).
- `deploy/kind/up.sh` from the mended tree (its `realm.json` imported afresh into the realm
  `demo`), with the cpu image of the integration tree's server (`a3b10f5`), then
  `deploy/kind/check.sh`, whose `check.py` runs `guarded()` after the sharing checks. Then the
  same with the images of this tree's own server as the review's other fixes to teams came in:
  three images, four runs of `check.sh` (the last with the image of the tree as handed on, whose
  `teams.py` and `__main__.py` in the pod were the tree's, byte for byte).
- `guarded()`: grace's and mallory's passwords at `admin-cli`; then tokens of theirs from the
  realm's admin console (Keycloak's `security-admin-console` client, which signs in any login of
  the realm: the authorization code flow with PKCE), and an `admin-cli` token where one was given;
  with each, Keycloak's admin API asked for the users group's members, a group under each of the
  users, admins and `other-team` groups and the parent, each one's name set (to its own), each
  moved under another of them, the check's login put in each, the person in the admins group and
  ada out of it. What Keycloak let through was put back by its administrator. Then Keycloak's own
  administrator did each of those (a group made under each, moved and deleted; the name set; the
  login put in and taken out), and the four groups were read back at the top of the realm.

**Result.**

- The realm from before: `guarded()` failed 14 of its 35 checks. `admin-cli` gave grace and
  mallory tokens (200). With those and with their console tokens, a group was made under each of
  the users, admins and `other-team` groups (201), each renamed (204), the users and `other-team`
  groups moved under the admins group (204), and the admins group's move under the users group,
  which was under it by then, failed in Keycloak (500); 20 changes were put back, and the groups
  read back as they were. The parent, and putting a login in a group, were refused them (403).
- `login.py teams` mended that realm in place: its first run set the 10 policies and permissions
  again as the mended `realm.json` has them and switched `admin-cli`'s password grant off, the
  second changed nothing. Read back, each deny had both policies, unanimous: Keycloak's update of
  a permission replaces its policies. `guarded()` then passed 23 of 23: `admin-cli` refused both
  passwords (400); each console token got 403 for all of the above; Keycloak's administrator did
  each (201, 204, 204, 204, 204, 204). The teams client still made a team (201), put grace on it
  (204) and deleted it (204), and was refused (403) grace into the admins group or onto the parent
  and a group under the users group. The realm imported from the mended `realm.json` gave the same,
  23 of 23.
- `check.sh` on the cluster passed to the end on each of its five runs, `guarded()`'s 23 checks
  among them (the last three with 180 checks passed of `check.py`'s and the rest's, none failed).
- Any login of the realm can have a token for the admin API from the admin console, with
  `admin-cli` closed or not: what keeps them out is that no permission permits them.

**What was not measured.** A kept instance's realm (the team instance was not touched; `login.py
teams` was tried on the throwaway realm only). Other ways in to the admin API than these two
clients, and other scopes than those tried (impersonation, a login's own details). A Keycloak
other than 26.8.2. The throwaway realms' script was run twice, its first run's moves not counted
(they lacked the group's name, which Keycloak wants with a move: 400); the cluster's check was run
five times from this tree, on one cluster, and never with the integration tree's merge of every
builder's fixes.

**Marks.** Agent-run, 18 December 2026, by the agent that wrote teams and the mending; the fault
was found and shown by an agent's security review, which also said how to mend it. Not
agent-checked. Not person-checked.

## What Keycloak's admin API gives the teams client

**Question.** What Keycloak 26.8.2 answers the teams client for what `teams.py` now relies on: a
team made with attributes, the search of groups by attribute, the roles and access in a group's
representation, and whether a group's members say if they are switched on. And whether the
server's look at roles as it starts (`Teams.audit`) finds the groups it is meant to.

**Data.** Two groups made under the parent and one at the top of the realm, with a realm role
(`offline_access`) and a client's role (the `account` client's `view-applications`), in the kind
cluster's realm `demo`, made and deleted by a script (not in the repository). For the roles of a
group under another, a group at the top with one under it carrying the client's role and one under
that carrying the realm role. For the look at roles: a group at the top carrying `offline_access`,
the same three-deep groups, a group of the same name as the middle one under another top-level
group with no role, and `other-team` (which the realm denies the client) given `offline_access`;
all taken out again. The realm's invented people.

**Method.** On 18 December 2026, Keycloak 26.8.2 on the kind cluster, with the teams client's own
token, and Keycloak's administrator's for comparison; the role groups made and deleted by Keycloak's
administrator. The look at roles was run in the server's pod (its own settings and secret), against
the realm as it is, with the groups above, and after they were taken out: first the version that
read the roles of a group under another from its parent's list of children, then the one that
searches by name.

**Result.**

- A group made with attributes keeps them (`POST .../children` with `attributes`).
- `GET /groups?q=key:value` matches a value whole (a part of one found nothing), and answers with
  each matching group under its ancestors (the parent, its matches as `subGroups`); `first` and
  `max` count the matches (`max=1`: the parent with one of two matches). With
  `briefRepresentation=false` the matches have their attributes and the ancestors don't.
- `GET /groups/{id}/children?search=` is a search by a part of the name, case aside; with
  `exact=true` the whole name, case and all.
- Every group's representation has `access` (view, viewMembers, manageMembers, manage,
  manageMembership) as Keycloak decides it for the asker: for the teams client, manage and
  manageMembership false on the users and admins groups, true on a group nobody denies it.
- For the teams client, a top-level group's roles were in the list of the top level (`GET
  /groups?briefRepresentation=false`) and in the search by name, and not in its own `GET
  /groups/{id}`, nor in its role mappings. A group under another had none in its parent's list of
  children (`GET /groups/{id}/children?briefRepresentation=false`: `realmRoles` and `clientRoles`
  empty, at both depths), and the one under the top-level group none in its own `GET` nor in its
  role mappings (`{}`); it had them in the search of the groups by name (`GET
  /groups?search=readers&briefRepresentation=false`, the match under its ancestors). Keycloak's
  administrator had them in all of these. So the look at roles reads the top level's list and
  searches each name below it (`exact=true`).
- The look at roles that read the children's lists warned of the top-level group only: it missed
  the group under another, as the answers above say it would. The one that searches by name warned
  of the three groups that carry a role (the top-level one, the one under it and the one under
  that), and not of the group of the same name without one, nor of `other-team`. Against the realm
  as it is, and after the groups were taken out, both found nothing, and the server's log at start
  said so (`no group outside /audiocool-teams carries a role that the teams client could give
  anybody`).
- A group's members, in brief, say `enabled`.

**What was not measured.** More than a few groups; more groups of one name than a page of the
search (100), which has a unit test only.

**Marks.** Agent-run, 18 December 2026, by the agent that wrote `teams.py`: the answers once each,
the look at roles once in its first version and twice in the one that searches by name (the
second time in the image of the tree as handed on). Not agent-checked. Not person-checked.

## A realm renamed, on a kind cluster

**Question.** Each person's space is keyed by the issuer and their subject, and the issuer is the
realm's address, so renaming a realm (the kind realm `demo` became `audiocool`) moves every space
to a new key. Whether `deploy/kind/rename-realm.sh`, and the move it runs (`python -m
audiocool_desktop.spaces reissue`), carry across all that people have on an instance they keep:
their meetings, voice libraries, settings, pairing codes and agent tokens, the meetings they share
and are shared, and an admin's openings written down. Whether a browser that still holds the
proxy's cookie from before ends at the new realm's sign-in form, not at an error or in a loop. And
what Keycloak 26.8.2 keeps of a realm it renames.

**Data.** The test realm's invented people ada (an admin) and grace, and a team made for the check.
For each, a made-up library of one meeting made from the JFK clip (public domain), with an
invented person in its voice library who has a picture and the speech of a print, moved into their
space with `copy-in.sh`. Then, through the server's API: a pairing code and an agent token each,
and a meeting sent with each phone's code (the JFK clip again); ada's copied-in meeting shared with
grace and her phone's with the team; grace's phone's shared with ada as an editor; and ada opening
grace's copied-in meeting as an admin, which is written down on its page. No recording of anybody.

**Method.** On 21 December 2026.

- What Keycloak keeps: a Keycloak 26.8.2 container of its own (`start-dev`, on 127.0.0.1, removed
  afterwards) with `deploy/kind/realm.json` imported as `demo`, renamed through the admin API
  (`PUT /admin/realms/demo` with `{"realm": "audiocool"}`), and read back before and after by a
  script that printed ids and yes or no only. Then it was started again with the old realm file
  still given it to import.
- A kind cluster in kept mode (`AUDIOCOOL_KIND_KEEP`), made by `up.sh` of main at `b691a53` (the
  realm `demo`) with that commit's cpu image, and filled as above. Then, from this change's tree with
  a cpu image built from it: `rename-realm.sh --check`, then `rename-realm.sh`. A check followed,
  going through the sign-in pages as a browser does, standard library only. For each person, with a
  cookie kept from just before the run, it looked at what the page's API answers and where the app
  sends the browser, and signed in there with the person's password. It compared what each sees with
  what they saw before: their meetings and pages, the shares both ways, their people with each
  picture's and clip's SHA-256, settings and teams, the phone's list by the old pairing code and the
  agent's by the old agent token. Last, it asked for the old realm's address.
- The undo, the same steps the other way (the realm renamed back, the move back, `up.sh` of
  `b691a53`), and the same comparison under `demo`, at the old keys. Then the rename twice more. The
  last time, two headless Chromes (muted) were signed in before it: grace's on a blank page holding
  its cookie, and ada's on the app's page, left open through the run.
- The suites: `pytest` of the desktop and of `deploy/tests`, and `helm unittest`. Each new test
  was also run against the code before the change, and the move's tests against seven ways of
  breaking the move (each of its refusals and steps left out in turn).

The scripts of the check, the undo and the browsers are not in the repository.

**Result.**

- Keycloak kept the realm's id, every login's id (so every subject), the groups' ids and paths,
  every client's id and secret, the teams client's service account and permissions, Remember me,
  and the sessions. It changed the issuer (the old realm's discovery answered 404) and the
  addresses of its own clients. A refresh token from before was refused at the new realm (400,
  "Invalid token issuer"). Started again with the old realm file, Keycloak's import failed on the
  file's fixed group ids, which the renamed realm holds, and Keycloak exited. So the script gives
  Keycloak's realm file the new name straight after the rename.
- `--check` changed nothing. It gave both spaces' keys now and to come, each with 2 sessions, 11
  files, 1 person in the voice library with 1 picture and 1 clip, and 1 or 2 shares, and the
  proxy's cookie refresh (240 s).
- Three runs from `demo` to `audiocool`. Each renamed the realm, keeping its id, and moved both
  spaces, each with the same counts after its move as before. The first broke after the move
  (below) and was finished by running it again, in 40 s; the second and third took 5 min 4 s and
  5 min 5 s. The proxy and the server were stopped for about 5 minutes. In the third run that was
  4 min 57 s: the move a few seconds, the wait for the proxy's cookie refresh 248 s, and `up.sh`
  about 40 s.
- After each run the check passed 31 of 31. Each person's old cookie got 401 from the page's API,
  as the proxy cleared it, and not the server's "sign in again". The app sent each person to the
  new realm's sign-in form, where their password signed them in. Each had a new key and the same
  meetings, pages (ada's opening written down on grace's), people, pictures and clips, settings
  and teams. The old pairing codes and agent tokens worked. grace opened ada's two meetings (one
  through the team) and ada opened grace's.
- The undo passed 21 of 21: the same keys as before the first run, and everything as before.
- In Chrome (7 of 7), a minute after the run, ada's page, left open, showed the app's own "You are
  signed out" card with "Sign in again". Reloaded, it was the new realm's sign-in form. grace's
  browser, opening the app with its old cookie, was at the same form. Both signed in with their
  passwords and were in the app.
- Found and mended on the way:
  - The move wrote its words on standard error and its report on standard output, and the two came
    out of `kubectl logs` out of order. Its words are all on standard output now, and the report
    is given only with `--json`.
  - An edit to `rename-realm.sh` by the agent while the script ran broke that run after the move,
    and the instance was left stopped. The next run finished it, as it is meant to. The script is
    now read whole before it starts, which a test checks.
  - The browser check's own connections to Chrome dropped twice in its long wait. That was the
    check's fault: its client reads a page's events only when asked.
- The new tests failed against the code before the change. Each of the seven breakages of the move
  failed one to seven of its ten tests.
- A second agent then read the code of this change, sign-up's and the look's. Two of its findings
  were in this script, and both were put right, each with tests that fail without its fix (four
  and five of them). A rename sent to Keycloak whose answer didn't come back was taken as not made,
  and the proxy and the server were started again under the old issuer, though Keycloak may have
  renamed the realm: Keycloak is now asked first, and they stay stopped unless the realm has its
  old name. And what `up.sh`, the last step, would refuse came out only after the stop and the
  rename: `up.sh --check` now runs what up.sh checks before it makes anything, changing nothing,
  and the script runs it before it stops anything. Neither fix was tried in a rename on a cluster.
- The three changes together, on the test cluster `audiocool-kind` (a cpu image of the whole tree,
  `up.sh`, then `check.sh`). That cluster had run under `demo` before, and the spaces made then
  were still there beside the new ones, with the same usernames, so `check.sh`'s check of an admin
  opening grace's meeting found her old space first (4 checks failed). It now finds hers by the
  meeting she made. With that and the review's fixes, `check.sh` passed 193 checks, none failed.

**What was not measured.**

- A GPU instance.
- More people, more meetings, or jobs in the queue: none moved in these runs, and the move of jobs
  has tests only.
- A site's own Keycloak, and a realm renamed in Keycloak's console.
- Another version of Keycloak than 26.8.2.
- More than one node.
- A real phone: its pairing code was tried through the API only.
- An instance with people's real meetings (none is recorded here).

Each step was run once, but for the rename (three times).

**Marks.** Agent-run, 21 December 2026, by the agent that wrote the change; the review was a second
agent's reading of the code, and the runs after it were made by the agent that merged the three
changes. Not agent-checked. Not person-checked.

## Sign-up at a deployment's domains, on Keycloak and a kind cluster

**Question.** How Keycloak 26.8.2 can take sign-ups only from addresses at a deployment's domains
without stopping the logins it has at other domains, or the admin API's changes to them
(`login.sh off` and `on`); what a default group does; what the teams client may do with the
permissions sign-up adds (`deploy/kind/realm.json`); and whether the whole way, sign-up, waiting,
an admin's Let in and Turn away, works through Keycloak, oauth2-proxy and the server.

**Data.** The kind realm and its invented people (ada, grace, mallory), and logins made up for
the runs at the invented domains `audiocool.test`, `example.test`, `example.com` and
`elsewhere.test`, deleted after. No recording.

**Method.** On 21 December 2026: a standalone Keycloak 26.8.2 (development mode, the kind realm
imported) driven through its admin API, its sign-in, sign-up and profile forms over plain HTTP,
and the password grant; its code read where it said why (`javap` of `DefaultAttributes.validate`
and the update-email condition). The teams client's permissions with its own token (the
client-credentials grant). Then the test cluster with the change (`deploy/kind/up.sh`), its
`check.sh`, and `desktop/tools/signup_check.py`: three headless Chrome browsers, two people
signing up and an admin, through the cluster's Keycloak, oauth2-proxy and server.

**Result.**

- A `pattern` validator on the user profile's email alone stopped every login at another domain
  at sign-in (the password grant: `invalid_grant`, "Account is not fully set up"), and refused
  `PUT /users/{id}` with `{"enabled": false}` for one (400, the pattern's message).
- Keycloak skips the check where the address is read-only in that context and unchanged. With the
  email editable by the user only (not admin) and the Update Email action enabled, the logins at
  other domains signed in with nothing asked, `login.sh off` and `on` worked for one (204, 204),
  a login made without an address was asked for one at its first sign-in and refused one at
  another domain, and the sign-up form refused an address at another domain with the pattern's
  message and made nobody. `Pat@AudioCool.TEST` was taken as `pat@audiocool.test`. The form
  carries no `pattern` attribute: the rule is the server's. The cost: an admin can't set or
  change an address through the admin API or the console.
- Email as username (`registrationEmailAsUsername`) made the admin API answer every existing
  login with its address as its username, `GET /users?username=` too.
- A default group got every login made after it: a sign-up, one made through the admin API, and
  the service account of a client made later; none of the logins imported with the realm.
- The teams client, with the permissions added: read the waiting group and its members, put a
  person waiting in the users group and take them out of the waiting group (204, 204; their next
  token named the users group); refused (403) mallory into the users group, a person waiting into
  the admins group, `other-team` or the parent, the waiting group renamed, deleted or given a
  group under it, a login made, a person switched off. It could also take anybody out of the
  users group and put a person waiting on a team (each 204), and, on the cluster, put a person of
  the users group in the waiting group (204, which gives them nothing), each of which the chart
  README says.
- A permission's description of more than 255 characters stopped the cluster's Keycloak as it
  imported the realm ("Value too long for column"); `deploy/tests` now checks realm.json's.
- On the test cluster with the change, `up.sh`'s `login.sh signup` had only the update-email
  action to turn on (the group and the default group came with the realm's import), and
  `signup_check.py` passed twice (37 checks each, 0 failed). The form named `audiocool.test` under
  the address field; an address at `elsewhere.test` was refused with "This AudioCool takes
  addresses at audiocool.test only." and no login was made; at `audiocool.test` the person landed
  on the waiting page (no script, no menu), the page's API answered 403 in the waiting words, and
  Check again left them there. The admin's count said 2, and Settings › People listed both by name
  and address. Let in put the first in the users group and out of the waiting group; Turn away
  left the second in the waiting group, listed as turned away by the admin. Check again then took
  the first into AudioCool as a user and no admin, and showed the second that they had been turned
  away, in words their requests got too; they signed out from that page. `check.sh` passed with
  the change (192 checks, 0 failed): the realm's people's own tokens changed nothing of the
  waiting group (403 each), and Keycloak's administrator changed each thing.
- The review of the three changes (in [A realm renamed, on a kind
  cluster](#a-realm-renamed-on-a-kind-cluster)) found that the chart took
  `--insecure-oidc-allow-unverified-email=false` among `oauth2Proxy.extraArgs` for the flag given,
  so the proxy would have refused every sign-up's address, which nothing verifies. Only the bare
  flag or `=true` counts now, and the chart refuses sign-up with any other value of it (a test of
  the chart says so). With the three changes together on the test cluster, `signup_check.py`
  passed 36 checks, none failed.

**What was not measured.** A mail server (nothing proves an address is the person's, which is why
an admin lets each in); a site's own Keycloak (only the kind realm and a standalone copy of it); a
kept instance's realm (its `login.sh signup` and `domains` are tested against a stand-in for
Keycloak's admin API only); Keycloak versions other than 26.8.2; more than a few sign-ups at once;
how long the admin's count takes to show a new sign-up (the server reads it at most every 30 s;
not timed).

**Marks.** Agent-run, 21 December 2026, by the agent that wrote the change; the scratch scripts of
the standalone runs are not in the repository. The review was a second agent's reading of the
code, and the run after it was made by the agent that merged the three changes. Not agent-checked.
Not person-checked.

## Sign-in pages in AudioCool's look

**Question.** Whether Keycloak's pages on the way in, in the login theme `audiocool`
(`deploy/keycloak/themes/audiocool`), are in the app's name, colours and type, light and dark; can
be read (WCAG AA's contrast, the keyboard's focus shown); name no realm; and fetch nothing from
another address: in Keycloak's development mode and in its production mode (whose theme cache is
on), the theme put in as a folder and as a JAR, and on the kind cluster as `up.sh` gives it to
Keycloak. And whether a sign-in outlives the restart of Keycloak that a changed theme brings.

**Data.** No recording. The kind test realm (`deploy/kind/realm.json`, invented people), with
logins made for the check in a throwaway Keycloak: one with a one-time password, one with that and
neither name nor email, one switched off; and a sign-up with an address the realm turns away
(`example.test`), the realm's rule a stand-in for the one of sign-up's (the email's pattern takes
`audiocool.test` only, with a hint under the field, in the words sign-up's rule gives them).

**Method.** On 21 December 2026, Keycloak 26.8.2 (the kind harness's image) in this account's
rootless docker, on 127.0.0.1:

- (a) `start-dev`, theme caching off, the theme's folder mounted, the realm imported from
  `realm.json` and given the look by `login.py look`, sign-up and the stand-in rule set through
  the admin API;
- (b) `start` (production mode, `--db=dev-file`), the folder in `/opt/keycloak/themes`;
- (c) the same with the JAR of `deploy/keycloak/theme-jar.py` in `/opt/keycloak/providers` (a
  plain start, which built it in);
- (d) the kind test cluster `audiocool-kind`, `deploy/kind/up.sh` from this tree (the server's
  image as it ran), then `deploy/kind/check.sh`.

On each, `desktop/tools/signin_look_check.py` in headless Chrome 159, muted, the browser's cookies
cleared before each page and each page looked at with the system light and dark (Chrome's emulated
`prefers-color-scheme`): sign in; a wrong password; sign up; sign up turned away; the expired page;
a first sign-in (the new password, and the name and email); a login switched off; the sign-out
confirmation; and, on (a)'s last run, the page its Sign out brings. On (b), (c) and (d) only those
that need no sign-up and no logins of the check's own (sign in, a wrong password, the expired page,
the sign-out confirmation); on (d) twice, from the realm's account console and from AudioCool's
address through the proxy. (b) to (d) were run before the last changes to the theme: the ring
below, and the words of the page after signing out. The colours are compared with
`app.css`'s, read there; the contrast is WCAG 2's ratio of the colours as Chrome computed them
(text 4.5:1, a field's edge 3:1). On (b), a password grant for an invented person, Keycloak
restarted, then the refresh token used; and the address Keycloak gives the theme's files read
before and after a restart and in a new container.

**Result.**

- (a) 503 checks passed, none failed, over the 10 pages; (b) and (c) 185 each, none failed; (d) 185
  each way, none failed, and `check.sh` passed every check (`check.py`'s 169, its new one of the
  look among them). Every page said AudioCool in its tab's title and above the form beside the
  app's icon, nothing on any said `demo`, the pages were in the app's colours and its fonts, and
  nothing was fetched from another address and no font at all.
- The ratios of the theme's colours (WCAG 2), light and dark: the text on the form 17.9 and 14.8;
  the muted text 5.5 and 5.9; a link 7.5 and 8.7; an error 5.2 and 7.5; the button's words 5.5
  and 6.4; an error in its notice 4.52 (the lowest of the text's) and 7.2; a field's edge 3.46
  and 3.25 (the app's own edge colour, 1.26 and 1.23, is why the theme has one of its own).
- The keyboard's ring round a field was 3 px of the accent at 22 %, the app's own ring, once its
  transition had ended (on (a)'s last run; (b) to (d) were run with it at 28 %, before it was made
  the app's; read too soon, part of the way, it was 2.7 px at 25 % of the 28), and the Sign in
  button's outline 2 px of the accent, light and dark.
- A sign-in outlived the restart: the refresh after it was answered 200 (Keycloak 26 keeps
  sign-ins in its database). The theme's files are kept by browsers 30 days (`Cache-Control:
  max-age=2592000`) at an address with a part Keycloak makes at each build: the same after a
  plain restart of one container, new in a new container (each of the kind cluster's new pods is
  one).
- On (d), Keycloak's pod started again once, for the theme's mount and `realm.json`'s new sum
  together, and `up.sh` took 41 s.
- With the three changes together on the test cluster (sign-up's rule on, at `audiocool.test`),
  the check took the sign-up page's hint, which names that domain, for the page naming the realm
  (2 checks failed). A domain or an address with the realm's name in it is no longer taken for it
  (a test says so), and the check then passed 282 checks, none failed.
- Then the pages were made dark by default, as the app was: the theme's script chooses from the
  app's theme button's choice, and keycloak.v2's own choice from the system's setting is off. On
  the test cluster with that change (its cpu image, `up.sh`), each page was looked at dark as it
  came, with nothing chosen and the system set to light, and light with light chosen and the
  system set to dark; on the first page the system's setting was chosen too, and the page
  followed it light and then dark. The check passed 308 checks, none failed, on its third run.
  The first two failed one check each on a fault of the check's own, not the pages': the theme's
  script it ran again hadn't been seen to arrive when the page's requests were looked at (the
  check now fetches it at an address of its own and waits for it). `signup_check.py` passed 36 checks and
  `tools/signin_check.py` 70, none failed; its first run had stopped when a click it was given on
  the theme button closed the account menu it was to click Sign out in.

**What was not measured.** The pages with another language chosen (the realm has one). A kept
instance (none with people's real meetings is recorded here; a kept instance's Keycloak is (b) with
its database on a volume). Screen readers, and a browser other than Chrome. The account console's
own pages, which AudioCool doesn't link to. Each run was made once.

**Marks.** Agent-run, 21 December 2026, by the agent that wrote the theme. The pictures of each
page, light and dark, were looked at by that agent. The run with the three changes together, and
the runs of the dark default, were made by the agent that merged them, which looked at the
picture of the sign-in page dark. Not agent-checked. Not person-checked.

## Team libraries, moving meetings and bulk sharing, on a kind cluster

**Question.** Whether a team's library, moving meetings into and out of one, and sharing many
meetings at once do what `desktop/README.md`'s "Team libraries" and "Sharing a meeting" say,
through the pages and the whole stack: for a team's members and owners, somebody a meeting is
shared with beyond the team, somebody on no team, and an admin; and whether a team's library goes
when the team is deleted.

**Data.** The JFK clip (public domain, `desktop/tests/data/jfk.m4a`), which the check from a
browser on another machine plays into the browser's microphone; the browser's stand-in microphone
for `desktop/tools/sharing_check.py`; the test realm's three invented people and the teams the
checks make.

**Method.** On 21 and 22 December 2026:

- The change's tests (`desktop/tests/test_team_libraries.py`, `test_library_pages.py`,
  `test_sharing_pages.py`), the desktop suite (not slow) and the deploy tests.
- `sharing_check.py`, in a muted headless Chrome, against the server with stand-ins for Keycloak
  and the models; its steps 11 to 22 are new: bulk sharing and taking back, "Shared by you",
  "Shared with you" by person and by team, a move into a team refused while the meeting records,
  another member editing and transcribing again in the team's library, a move back out.
- The kind cluster made by `deploy/kind/up.sh` with the cpu image of the change (before it was
  committed, then at `15f51d7`), Keycloak 26.8.2: `deploy/kind/check.sh`, and rounds of the check
  of the pages from a browser on another machine through the cluster's public address, as the
  realm's people, with new steps: two of ada's meetings shared with grace as viewers in one go and
  taken back in one go; grace's "Shared with you" grouped by person and by team, with the filter;
  ada's "Shared by you"; a meeting moved into ada's team, seen in the team's tab by both, "added
  by" ada, retitled there by grace, refused to mallory; the meeting moved back out; the team
  deleted.
- A review of the whole change by an agent that wrote none of it, which read it end to end and ran
  scratch tests of what it found, before the cluster runs of the fixed change.

**Result.**

- The desktop suite passed at `15f51d7` (1674 tests), and the deploy tests (437). Each of the
  review's findings and of the later fixes has a test that fails without its fix.
- `sharing_check.py` passed 153 checks, none failed, on each of three runs; `check.sh` 193, none
  failed, on each of three runs.
- The review found 9 problems (3 of middling weight, 5 small, 1 note), none letting anybody reach
  a team's meeting they shouldn't. The three: a meeting could be moved while the phone's audio for
  it was still arriving, when the team's copy never got it and the phone's next send made a second
  copy in its mover's Library; the microphone's voice lost its recorder's name after a re-run in a
  team's meeting; an upload into a team was still named by its adder's voice list after its first
  jobs. All nine were fixed before the cluster runs below.
- The first remote runs (one round, then two: 99 and 198 checks, none failed) found a deleted
  team's library left on the server, empty, in the admins' list, and the Library's "Move to…" menu
  running off a window 1280 pixels wide. With both fixed (`15f51d7`), two rounds passed 198
  checks, none failed, each finding the deleted team's library gone with it.

**What was not measured.** An instance with people's real meetings (none is recorded here). The
phone sending a meeting that has been moved, beyond the tests. Many meetings at once (the checks
share and move two). A move while the server restarts, beyond the tests. More than one server
process.

**Marks.** Agent-run, 21 and 22 December 2026: the tests and `sharing_check.py` by the agents that
wrote the change, the cluster runs by the agent that merged it, the remote rounds by an agent that
wrote their new steps and by the agent that merged it. Agent-checked: the review, by an agent that
wrote none of it. Not person-checked.

## Phone pairing turned off, and the statistics for admins alone, on a kind cluster

**Question.** Whether a deployment with phone pairing off (`app.pairing: false`, `up.sh
--no-pairing`) offers no pairing anywhere and refuses the phone's API at the proxy and the server,
while one with it on works as before; and whether a meeting's statistics and the transcript's marks
where people talk at once reach the server's admins alone, through the pages and the API.

**Data.** The JFK clip (public domain, `desktop/tests/data/jfk.m4a`), played into the browser's
microphone by the check from a browser on another machine; the test realm's three invented people,
of whom ada is an admin.

**Method.** On 22 December 2026: the changes' tests (`desktop/tests/test_pairing_off.py`,
`test_pairing_off_pages.py`, `test_figures_for_admins.py`, `test_figures_page.py`,
`deploy/tests/test_kind_pairing.py`, the chart's `pairing_test.yaml`), the desktop suite (not
slow), the deploy tests and the chart's; then the kind cluster made by `deploy/kind/up.sh` with the
cpu image of each change and of both together, with pairing off and then on: `deploy/kind/check.sh`
(with pairing off it checks that the phone's API lets nobody in and that no pairing code is given;
it checks the figures as an admin and as a person who is none), `desktop/tools/sharing_check.py`,
and two rounds of the check of the pages from the other machine, through the cluster's public
address.

**Result.**

- Both changes together: the desktop suite passed (1707 tests), the deploy tests (455) and the
  chart's (226).
- The pairing change alone, pairing off: `check.sh` 194 checks, none failed; `sharing_check.py`
  153; the two remote rounds 202. Pairing on again: `check.sh` 194, none failed.
- Both together, pairing off: `check.sh` 197 checks (three more, of the figures), none failed;
  `sharing_check.py` 153; the two remote rounds 202. Pairing on again: `check.sh` 197, none
  failed.

**What was not measured.** An instance with people's real meetings (none is recorded here). The
phone app itself against a server with pairing off (its answer, a 403 with the server's words, was
read from the app's code, not seen on a phone). Exports other than Markdown and text.

**Marks.** Agent-run, 22 December 2026: the tests by the agents that wrote each change, the cluster
runs and the remote rounds by the agent that merged them. Not agent-checked. Not person-checked.

## A team suggested by the people named in a meeting

**Question.** Whether a meeting's owner is offered the team most of the people named in it are on,
as `desktop/README.md` says, and nobody else is; and whether moving a meeting from the suggestion
works through the page.

**Data.** Names made up for the tests, and the test people and teams of the stand-in for
Keycloak's admin API that `desktop/tools/sharing_check.py` uses.

**Method.** On 22 December 2026: the change's tests (30 of the server, 5 of the page in Node), the
desktop suite (not slow) and the deploy tests; `sharing_check.py`, whose steps 23 and 24 are new
(the suggestion on the meeting's page and in the Library, Not this one, and a move from it), in a
muted headless Chrome; then the kind cluster made by `deploy/kind/up.sh` with the change's cpu
image: `deploy/kind/check.sh` and two rounds of the check of the pages from a browser on another
machine, which don't reach the suggestion (below) but go through the rest.

**Result.** The desktop suite passed (1746 tests) and the deploy tests (455); `sharing_check.py`
165 checks, none failed; `check.sh` 197, none failed; the two remote rounds 198, none failed.

**What was not measured.** The suggestion against a real Keycloak: the test realm's teams can hold
only two of its people (ada and grace), and a team is suggested only where at least two people
besides the owner are named, so nothing can be suggested there; the members' names it compares
with are those the Teams page shows, through the same client. How often a first name alone
matches the wrong person. An instance with people's real meetings (none is recorded here).

**Marks.** Agent-run, 22 December 2026: the tests and `sharing_check.py` by the agent that wrote
the change, the cluster runs and the remote rounds by the agent that merged it. Not agent-checked.
Not person-checked.

## Automated tests

These show that the code does what it is meant to, with stand-ins for the models. They say
nothing about how accurate a model is.

| Suite | What runs | Data |
|---|---|---|
| Phone: `./gradlew testDebugUnitTest` | 186 tests on the JVM under Robolectric, the screens included | made by the tests |
| Phone, when given the engines and files (see [DEVELOPMENT.md](DEVELOPMENT.md#tests)) | five more classes that run the real recognizer and speaker models, the model comparisons above among them | AMI, a TED talk |
| Desktop: `.venv/bin/python -m pytest -m "not slow"` in `desktop/` | some 1,300 tests with a fake engine and stand-ins for the summary, speaker and voiceprint models and for the hybrid engine's parts | made by the tests |
| Desktop, the one slow test | the phone's calls end to end with the real default model | the JFK clip |
| Desktop, in a real browser: `tools/session_check.py`, `tools/record_check.py`, `tools/meeting_check.py`, `tools/talkover_check.py` | a session's page, the Record page and a meeting recorded from a browser, gone through in headless Chrome; the Stats tab's figures for who started while somebody else spoke, and the transcript's marks | drawn meetings, made by the tools; an invented meeting, with a tone for each person |
| Desktop, signed in, in a real browser: `tools/signin_check.py`, `tools/cluster_check.py`, `tools/two_people_check.py`, `tools/signup_check.py`, `tools/signin_look_check.py` | what each person's pages offer; a person's whole way through a deployment, and two people at once, one recording, against a cluster or a stand-in; people signing up and an admin letting one in and turning one away, against a cluster ([Signing in, through a browser](#signing-in-through-a-browser), [The chart, on a kind cluster](#the-chart-on-a-kind-cluster), [Sign-up at a deployment's domains, on Keycloak and a kind cluster](#sign-up-at-a-deployments-domains-on-keycloak-and-a-kind-cluster)); Keycloak's sign-in pages in AudioCool's look, light and dark ([Sign-in pages in AudioCool's look](#sign-in-pages-in-audiocools-look)) | invented people, the JFK clip |
| The chart and its scripts: `helm unittest deploy/helm/audiocool`, and `pytest deploy/tests` with the desktop's Python | the chart's renders and refusals; the copy-in script, the kind cluster's config and the GPUs it keeps, the device plugin's pinning, `host-setup.sh --check`, a kept instance's folders, logins, lockout and teams and the rename of its realm (with stand-ins for docker, kubectl and Keycloak), the packer and the kind scripts' package mode; the login theme against the app's stylesheet and icon, its JAR, and the ConfigMap and sum that give it to the kind cluster's Keycloak | made by the tests |
| The chart on a kind cluster: `deploy/kind/check.sh`, `check-copy-in.sh`, `check-gpu.sh` | sign-in, people kept apart, teams and shared meetings through the whole stack, and Keycloak's admin API kept from the realm's people ([Teams kept in Keycloak, on a kind cluster](#teams-kept-in-keycloak-on-a-kind-cluster), [Meetings shared, on a kind cluster](#meetings-shared-on-a-kind-cluster), [Keycloak's admin API kept from the realm's people, on a kind cluster](#keycloaks-admin-api-kept-from-the-realms-people-on-a-kind-cluster)), the pods, the volume, the network; a library moved in; the GPUs in the pod, and Pandemonium on a meeting given to `check-gpu.sh` ([The chart, on a kind cluster](#the-chart-on-a-kind-cluster), [Speaker by speaker and summaries, in a cluster](#speaker-by-speaker-and-summaries-in-a-cluster)) | invented people, the JFK clip, a made-up library; the meeting, of the one who runs it (not in the repository) |

**Marks.** Automated, and written by agents. The browser checks are not part of the suite:
they need Chrome and are run before a change to those pages is committed. Nor are the kind
cluster's checks, which need a cluster (the chart README's "Trying it on this machine").

## What is not measured

Stated plainly, so that nothing above is taken for more than it is.

- **No figure has been checked by a person.** Each is an agent's run against people's
  reference.
- **Five of the runs can't be repeated from this repository**: speech recognition on AMI,
  the three ways of telling voices apart, known voices, a voice heard another way, and voices
  that sound different. Their scripts are kept outside it.
- **Runs were made once.** There are no repeats. Intervals were computed for the change to
  speech detection, for the newer systems of December 2026 and for a voice heard another way
  only.
- **The newer recognizers in the app.** Of Cohere Transcribe 2.0, SE-DiCoW, DiCoW v3.3 and their
  combination, only the combination is in the app (the hybrid engine) and was run as its jobs run
  ([The hybrid, as the app runs it](#the-hybrid-as-the-app-runs-it)); the others were run through
  the benchmark's own scripts only. No model that would restore case and punctuation to the DiCoW
  models' text was tried.
- **The hybrid on meetings other than AMI's**, whose other meetings two of its three models were
  trained on, and on a meeting of more than five people: SE-DiCoW decodes every speaker of a
  recording together, so its memory grows with their number.
- **Separating voices that speak at once.** No model that splits a recording into one voice
  each, or picks one known voice out of it, was run; only recognizers that write each speaker
  from a diarization ([Meetings, on the desktop](#meetings-on-the-desktop)).
- **Talking at once with the app's other engines.** The places were measured on the `hybrid`
  engine's jobs and on the benchmark's outputs it is built from, not on Pandemonium's,
  Qwen3-ASR's with the speaker engine's turns, or the phone's ([Talking at
  once](#talking-at-once)).
- **"Louder" in a meeting recorded in a browser**: not given, so not measured.
- **The TED-LIUM figures are older than the current speech detector.**
- **The summaries' accuracy**, on the phone and on the desktop.
- **The rule by which the desktop names a known voice** on its own diarized voices, on real
  telephone lines and through a real call's processing.
- **Speed and memory of the Pandemonium engine and of the summary model**, on open data,
  but for one two-minute excerpt in a cluster
  ([Speaker by speaker and summaries, in a cluster](#speaker-by-speaker-and-summaries-in-a-cluster)):
  a whole meeting's time and memory are not measured.
- **The server's memory with the hybrid engine over a whole long meeting** (its GPU's is
  measured: [The hybrid, as the app runs it](#the-hybrid-as-the-app-runs-it)): in a cluster,
  only the excerpt's and the first minutes of one 49.5-minute meeting
  ([Speaker by speaker and summaries, in a cluster](#speaker-by-speaker-and-summaries-in-a-cluster)).
  Nor the hybrid with its container held at its memory limit, the kernel taking page cache back.
- **Rooms**: several people at one tile of a recorded meeting, told apart by voice.
- **Ways of sounding on real voices**: how often a person's voice starts a way of its own in
  real meetings, how often the line between the bands reads a real telephone line or dial-in
  wrongly, measured on the app's own diarized voices, how samples, which now add up within a
  way only, change who is recognized, and how the band reads for a voice of a recording of two
  channels heard mixed, measured on the channel that carries it (the study's recordings are of
  one) ([Voices that sound different](#voices-that-sound-different)).
- **Words by one model and voices by another**: how long the two jobs take, and how much of a
  transcript is left without a voice.
- **Names read from a real screen recording**, of Google Meet or of Microsoft Teams.
- **Slides found in a real meeting recording**: how many are found, missed or made up, how close
  their times and boxes are. The thresholds of `desktop/audiocool_desktop/slides.py` have only
  been scored on drawn meetings ([Slides from a screen video](#slides-from-a-screen-video)).
- **Live text with the default model on a GPU**, but in a cluster, with the JFK clip again and
  again and another person's jobs beside it ([Live text](#live-text)).
- **The notice that most of the sound isn't speech, on a real computer**: a window or the screen
  shared with all of a Windows computer's sound while music plays, and a room recorded on a
  laptop's microphone. It was measured only on AMI's meetings with music laid under them, at
  three levels made by scaling them ([Sound that isn't speech](#sound-that-isnt-speech)).
- **A silent share on a real computer**: what a Windows computer's Chrome or Edge gives for a window
  or the screen shared with the system's sound while the meeting plays through a device that isn't
  the default output, and how long a meeting app's sound is nothing at all while a meeting runs. The
  warning was checked only against a silent track made in the page ([A meeting's sound that is
  nothing at all](#a-meetings-sound-that-is-nothing-at-all)).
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
- **A deployment people sign in to, on GPUs, and as committed**: the chart has run on a kind
  cluster with the real proxy, provider and ingress, with candidates before the one committed
  ([The chart, on a kind cluster](#the-chart-on-a-kind-cluster)), and on one GPU with stage 1d
  and stage 1e ([The server on a GPU, in a cluster](#the-server-on-a-gpu-in-a-cluster)), one
  person recording while another's jobs went on among it, and the summary model and Pandemonium
  on that one GPU with the speech model, on one excerpt. Not tried on any cluster: two GPUs for
  one pod, a GPU's memory running short while other programs use it (the wait for room is tested
  with stand-ins only), TLS, a Gateway API route, a machine that really has no internet (a kind
  node cut off from it has run from a package alone:
  [A package for a network without the internet](#a-package-for-a-network-without-the-internet)),
  an instance people keep through the machine's own restart
  ([An instance people keep, on a kind cluster](#an-instance-people-keep-on-a-kind-cluster)), two
  people recording at the same time, and a real phone paired with a deployment (nor has a phone
  run against a signed-in server at all).
- **One sentence in the desktop's README has no run behind it that could be found**: that the
  diarizer got the number of speakers right in 14 of the 16 AMI test meetings.
