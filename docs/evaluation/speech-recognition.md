# Speech recognition

How often the speech models get words wrong: in whole meetings on the desktop, with one speaker, and
in the phone app's own recognizer; and where words start and how far behind the live text runs. Part
of [how AudioCool was tested](../EVALUATION.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/speech-models-dark.svg">
  <img src="../figures/speech-models-light.svg" alt="Errors in every 100 words on AMI's 12 held-out meetings, from one distant microphone and from the headset mix of six of them: the hybrid engine 14.18 and 8.59, Pandemonium 14.80 and 9.66, Qwen3-ASR 1.7B (the default) 19.35 and 11.05, Parakeet TDT 0.6B v3 20.54 and 13.45.">
</picture>

- The hybrid engine made the fewest word errors on AMI's 12 held-out meetings: 14.18 % from one
  distant microphone, against 14.80 % for Pandemonium and 19.35 % for the default, Qwen3-ASR 1.7B
  ([Meetings, on the desktop](#meetings-on-the-desktop), [The hybrid, as the app runs
  it](#the-hybrid-as-the-app-runs-it)).
- Most of the default's errors are words said while somebody else talks (44.6 % of them wrong,
  against 10.5 % of words said alone), which a model that writes one stream of words can't write
  down ([Meetings, on the desktop](#meetings-on-the-desktop)).
- Letting Pandemonium say who spoke Cohere Transcribe's words gave fewer words to the wrong speaker,
  17.50 % against 17.70 % counting those as errors, and changed no word; the app does it
  ([Pandemonium's speakers for the hybrid](#pandemoniums-speakers-for-the-hybrid)).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/one-speaker-and-phone-dark.svg">
  <img src="../figures/one-speaker-and-phone-light.svg" alt="On three TED-LIUM talks, from before the current speech detector, Qwen3-ASR 1.7B made 4.50 errors in every 100 words and Parakeet TDT 0.6B v3 5.51. The phone's own recognizer made 10.5 on 63 minutes of AMI from headsets and 28.3 from a table microphone.">
</picture>

- On three TED talks, one speaker at a time, Qwen3-ASR 1.7B made 4.50 % word errors and Parakeet TDT
  0.6B v3 5.51 %, measured before the October 2026 fix to the speech detector ([One speaker, on the
  desktop](#one-speaker-on-the-desktop)).
- The phone's own recognizer made 10.5 % on 63 minutes of AMI by headset and 28.3 % by a table
  microphone ([On the phone](#on-the-phone)).

> [!NOTE]
> These entries name `desktop/README.md`, which has since been split into pages: the hybrid's rule 5
> is now on [the hybrid and Pandemonium](../desktop/engines.md#the-hybrid), and the measured speeds
> and the live text's lag are on [the speech models](../desktop/models.md).

### Meetings, on the desktop

**In short.** SE-DiCoW where two people talk at once and Cohere Transcribe 2.0 elsewhere, the
hybrid's way, had the lowest word error, 14.19 % from one distant microphone, against 19.35 % for
the default, Qwen3-ASR 1.7B; counting words given to the wrong speaker, Pandemonium was lower,
17.31 % against 17.70 %. Data: AMI's 12 held-out meetings, settings chosen on 4 others. Marks:
agent-run, 6, 12 and 13 December 2026; agent-checked; not person-checked.

<details><summary>The full entry</summary>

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

</details>

### The hybrid, as the app runs it

**In short.** The desktop's hybrid engine, run as a transcription job, matched the evaluation:
14.18 % word error on the held-out meetings against 14.19 % as evaluated, and 17.69 % against
17.70 % with wrong speakers counted; it took 309 s for each hour of audio and at most 11.3 GB of GPU
memory. Data: the same AMI meetings, 22 recordings. Marks: agent-run, 13 December 2026;
agent-checked; not person-checked.

<details><summary>The full entry</summary>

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

</details>

### Pandemonium's speakers for the hybrid

**In short.** Letting Pandemonium say who spoke Cohere Transcribe's words gave fewer words to the
wrong speaker, 17.50 % against the hybrid's 17.70 % held out, and changed no word; Pandemonium in
SE-DiCoW's place, where people talk at once, was no better. The app took the first. Data: the same
AMI recordings, from the kept outputs. Marks: agent-run, 13 December 2026; agent-checked; not
person-checked.

<details><summary>The full entry</summary>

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

</details>

### One speaker, on the desktop

**In short.** Qwen3-ASR 1.7B made 4.50 % word errors and Parakeet TDT 0.6B v3 5.51 %, measured
before the October 2026 fix to the speech detector and not since. Data: three talks of TED-LIUM's
long-form test set. Marks: agent-run, by October 2026; not agent-checked; not person-checked.

<details><summary>The full entry</summary>

Three TED talks of TED-LIUM's long-form test set, re-encoded the way the phone records. Over
all three, Qwen3-ASR 1.7B made 4.50 % word errors (2.35 % with Whisper's normalizer on both
sides) at 94 times real time on a laptop's RTX 5090, and Parakeet TDT 0.6B v3 5.51 % (2.77 %)
at 424 times. The table for each talk, the hardware and the CPU figures are in
[desktop/README.md](../desktop/models.md#measured-speed-and-accuracy).

These figures are from before the fix to the speech detector of October 2026 and have not
been taken again since.

**Marks.** Agent-run, by October 2026. People's reference. Not agent-checked, not
person-checked. Repeatable: `./run.sh benchmark --rows 0 1 2` in `desktop/`.

</details>

### Word timing

**In short.** The first word of an utterance started within a median of 20 ms of where the speech
starts, and nine in ten boundaries were within 0.4 s. Data: 21 LibriSpeech utterances joined with
pauses (which ones was not kept). Marks: agent-run; not agent-checked; not person-checked.

<details><summary>The full entry</summary>

Against 21 LibriSpeech utterances joined with pauses, the first word of an utterance starts
within a median of 20 ms of where the speech starts, and the last ends within 42 ms (Qwen3's
aligner) or 21 ms (Parakeet) of where it stops; nine in ten are within 0.4 s. With chunks of
60 s the share of AMI words more than a second off rose from 2.8 % to 3.5 %.

**Marks.** Agent-run. Not agent-checked, not person-checked. Which utterances were used was
not kept, and the script is not in the repository.

</details>

### On the phone

**In short.** The phone's recognizer, Parakeet through sherpa-onnx, made 10.5 % word errors on AMI
by headset and 28.3 % by table microphone. Data: 63 minutes of AMI, a TED talk and a synthetic
lecture (which ones was not kept). Marks: agent-run, by October 2026; not agent-checked; not
person-checked.

<details><summary>The full entry</summary>

The phone's recognizer (Parakeet, through sherpa-onnx) was scored through the app's whole
pipeline: a TED talk as it is and played into simulated rooms, a synthetic lecture, and 63
minutes of AMI by table microphone (28.3 % word error) and by headset (10.5 %). The table is in
[DEVELOPMENT.md](../DEVELOPMENT.md#transcription-accuracy).

**Marks.** Agent-run, by October 2026, with `ModelBenchmarkHostTest`, which is in the
repository and runs when it is given the models and a test set. People's reference. Not
agent-checked, not person-checked. Which talk and which AMI meetings were used, and how the
rooms were simulated, were not kept.

</details>

### Live text

**In short.** On a CPU the live text ran a median of 1.0 s behind, 1.8 s at worst; with Qwen3-ASR
1.7B on a GPU in a cluster, a median of 1.0 to 1.3 s after each line's end, 5.6 s at worst. Data:
the JFK clip, sent at the speed it was recorded. Marks: agent-run; not person-checked.

<details><summary>The full entry</summary>

How far the live text runs behind was measured on a CPU only, with the JFK clip sent at the
speed it was recorded: a median of 1.0 s and 1.8 s at worst. The figures are in
[desktop/README.md](../desktop/models.md#live-text). With Qwen3-ASR 1.7B on a GPU it has been
measured only in a cluster, by `desktop/tools/two_people_check.py`'s own measure, with the clip
again and again from a browser's fake microphone and another person's jobs on the processor
beside it: a median of 1.0 to 1.3 s after each line's end, 5.6 s at worst
([The server on a GPU, in a cluster](gpu.md#the-server-on-a-gpu-in-a-cluster)).

**Marks.** Agent-run. Repeatable: `desktop/tools/live_lag.py`. Not person-checked.

</details>
