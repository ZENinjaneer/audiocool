# Word times: three ways of timing the hybrid's words

When each of the hybrid's words starts, timed three ways, and what that does to the speaker each
word is given; scored on AMI, ICSI and LibriSpeech. Part of [how AudioCool was
tested](../EVALUATION.md).

A is the hybrid as the app times its words today, B has Cohere Transcribe time its own words, and C
has it time SE-DiCoW's words too. B and C are not in the app: they were built from the hybrid's kept
output by the app's own code.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/word-times-meetings-dark.svg">
  <img src="../figures/word-times-meetings-light.svg" alt="The share of words starting within 50 ms of the corpus's own machine-made times: on AMI's 12 held-out meetings 51.3 % with A, 67.8 % with B and 86.6 % with C; on its training meetings 47.6 %, 65.3 % and 83.3 % from the distant microphone and 60.1 %, 67.7 % and 88.4 % from the headset mix; on 63 ICSI meetings by headset mix 37.8 %, 41.6 % and 87.6 %.">
</picture>

- With C, 86.6 % of words started within 50 ms of the corpus's own times on AMI's 12 held-out
  meetings, and 87.6 % on 63 ICSI meetings by the headset mix, against 51.3 % and 37.8 % with A;
  on AMI's training meetings 83.3 and 88.4 %, against 47.6 and 60.1 %. Those times were made by a
  machine aligner, so this is agreement, not accuracy ([on
  AMI](#word-times-and-other-speech-models-for-the-hybrid), [AMI's training
  meetings](#word-times-for-the-hybrid-on-amis-training-meetings), [on
  ICSI](#word-times-for-the-hybrid-on-the-rest-of-the-icsi-meetings)).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/word-times-errors-dark.svg">
  <img src="../figures/word-times-errors-light.svg" alt="Errors in every 100 words, wrong speakers counted, in eight sets of AMI and ICSI meetings: B and C are a little lower than A in every set and almost the same as each other. On AMI's 12 held-out meetings A made 17.69, B 16.29 and C 16.30; on its 134 training meetings from the distant microphone 17.12, 15.53 and 15.53; on all 75 of ICSI's from the distant microphone 19.63, 19.18 and 19.14.">
</picture>

- B and C also made slightly fewer errors than A, wrong speakers counted, in every set: 16.29 and
  16.30 % against 17.69 % on AMI's 12 held-out meetings, 19.18 and 19.14 % against 19.63 % on all 75
  ICSI meetings from the distant microphone ([on
  AMI](#word-times-and-other-speech-models-for-the-hybrid), [more of
  AMI](#word-times-for-the-hybrid-on-more-of-ami), [AMI's training
  meetings](#word-times-for-the-hybrid-on-amis-training-meetings), [all of
  ICSI](#word-times-for-the-hybrid-on-the-rest-of-the-icsi-meetings)).
- Part of that gain is words the join no longer keeps twice: Cohere's own times change which of its
  words fall inside SE-DiCoW's stretches ([more of AMI](#word-times-for-the-hybrid-on-more-of-ami)).
- Not on every recording: on 4 of the 270 recordings of AMI's training meetings B and C made more
  errors than A. In two of those, Cohere's text repeats a word or two over 300 times and its timing
  pass gives that stretch no times ([AMI's training
  meetings](#word-times-for-the-hybrid-on-amis-training-meetings)).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/word-times-known-dark.svg">
  <img src="../figures/word-times-known-light.svg" alt="Against boundaries known from the signal, within 50 ms. One voice at a time, B and C are ahead of A: starts 76.5 and 77.2 % against 69.5 %, ends 70.2 and 70.9 % against 53.2 %. With two voices, C is far ahead at the first voice's start (79.6 % against 25.7 % for A on test-clean, 81.2 % against 33.7 % on test-other) and behind at its end while the second talks (34.5 % against 52.3 %; on test-other 39.6 % against 46.2 %, a difference not shown).">
</picture>

- Against boundaries known from the signal, on LibriSpeech's test-clean, B and C were ahead of A
  with one voice at a time (starts within 50 ms: 76.5 and 77.2 % against 69.5 %). With two voices, C
  was far ahead where the first voice starts (79.6 % against 25.7 %) and behind where it stops while
  the second talks (34.5 % against 52.3 %) ([known
  boundaries](#word-times-against-boundaries-known-from-the-signal),
  [repeated](#word-times-against-known-boundaries-repeated-on-the-rest-of-test-clean-and-on-test-other)).

### Word times and other speech models for the hybrid

**In short.** Cohere Transcribe's own times for its words (B), in place of Qwen3's aligner, gave
fewer errors with wrong speakers counted, 16.29 % against 17.69 %, lower on all 12 meetings, and
times nearer AMI's: 67.8 % of starts within 50 ms against 51.3 %. FuseAlign did nearly as well;
Nemotron 3.5 Transcribe and a vote of three did worse. Data: AMI's 12 held-out meetings. Marks:
agent-run, 22 and 23 December 2026; agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** The hybrid times Cohere Transcribe's words with Qwen3-ForcedAligner. This entry asks
whether it gives fewer wrong words, or fewer words to the wrong speaker, with Cohere Transcribe's
own word times or with FuseAlign's. FuseAlign is the most accurate forced aligner after Cohere
Transcribe on the two published timing benchmarks whose licence allows commercial use. The entry
also asks how close each system's word times come to AMI's. And it asks whether NVIDIA's Nemotron
3.5 Transcribe, alone or combined with the hybrid, or a word-by-word vote among three recognizers,
does better. For each, it gives the time and GPU memory.

**Data.** The recordings of [Meetings, on the desktop](speech-recognition.md#meetings-on-the-desktop) (AMI, CC BY 4.0,
not in this repository): the four development meetings and the twelve held-out ones from the distant
microphone, and the headset mix of six of the twelve. Each system got the 16 kHz samples the
evaluation decoded. The references are AMI's own transcripts and AMI's word times. The word times
were made by machine, in 10 ms steps, so the timing figures compare the systems with each other, not
with boundaries marked by hand.

**Method.** The hybrid at `8051993` was run again on one RTX A5000, each recording by itself as a
job runs it ([The hybrid, as the app runs it](speech-recognition.md#the-hybrid-as-the-app-runs-it)). Each part wrote what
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
desktop](speech-recognition.md#meetings-on-the-desktop), unchanged. For timing, each word that normalizes to one token is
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
hybrid](speech-recognition.md#pandemoniums-speakers-for-the-hybrid). Qwen3's aligner was not tried on SE-DiCoW's words,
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

</details>

### Word times for the hybrid, on more of AMI

**In short.** On 46 more recordings of AMI, B made fewer errors than A on every one, wrong speakers
counted (by 0.71 to 1.17 points a set), and C the same as B; with C, 86.0 to 88.6 % of starts were
within 50 ms of AMI's times. Data: AMI's test meetings by the headset mix and its 18 development
meetings; the 136 training meetings are in [the next entry](#word-times-for-the-hybrid-on-amis-training-meetings).
Marks: agent-run, 28 and 29 December 2026; agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** [Word times and other speech models for the
hybrid](#word-times-and-other-speech-models-for-the-hybrid) compared the hybrid as the app runs it
(A) with Cohere Transcribe's own times for its own words (B) and with Cohere timing SE-DiCoW's words
too (C), on twelve of AMI's test meetings from the distant microphone and six from the headset mix.
Its check found the twelve to be only four groups of people. This entry repeats the comparison,
every setting unchanged, on the AMI meetings not yet used. The training part is in [the next
entry](#word-times-for-the-hybrid-on-amis-training-meetings).

**Data.** The AMI Meeting Corpus (CC BY 4.0, <https://groups.inf.ed.ac.uk/ami/corpus/>; not in this
repository), by its own partition for speech recognition
(<https://groups.inf.ed.ac.uk/ami/corpus/datasets.shtml>, "Full-corpus-ASR partition of meetings"):
136 training, 18 development and 16 test meetings, the test part being the 16 of the earlier
entries. Three sets are in this entry, 46 recordings: the headset mix of the ten test meetings not run
from it before (5.5 h; four of them, the "a" meetings, are the ones settings were chosen on from the
distant microphone, so the other six are also given alone), and the 18 development meetings from the
distant microphone `Array1-01` and from the headset mix (9.7 h each). References are AMI's manual
annotations, version 1.6.2, built by the script that built the earlier ones, which rebuilt those
sixteen byte for byte.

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

**What was not measured.** In this entry, the training part (136 meetings, 28 groups), which is most
of the corpus: it is [the next entry](#word-times-for-the-hybrid-on-amis-training-meetings);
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

</details>

### Word times for the hybrid, on AMI's training meetings

**In short.** On AMI's 136 training meetings B made fewer errors than A, wrong speakers counted: on
all 134 recordings from the distant microphone (15.53 against 17.12 %) and on 132 of 136 from the
headset mix (12.61 against 13.38 %), and C the same as B; with C, 83.3 and 88.4 % of starts were
within 50 ms of AMI's times. Data: AMI's training meetings, which the model that finds who is
talking was trained on, so the levels are not those of unseen meetings. Marks: agent-run, 29 to 31
December 2026; agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** [Word times for the hybrid, on more of
AMI](#word-times-for-the-hybrid-on-more-of-ami) left out AMI's training part, which is most of the
corpus. This entry makes the same comparison on it, every setting unchanged: the hybrid as the app
runs it (A), Cohere Transcribe's own times for its own words (B), and Cohere timing SE-DiCoW's
words too (C).

**Data.** The AMI Meeting Corpus (CC BY 4.0, <https://groups.inf.ed.ac.uk/ami/corpus/>; not in this
repository): the 136 meetings of the training part of its partition for speech recognition
(<https://groups.inf.ed.ac.uk/ami/corpus/datasets.shtml>, "Full-corpus-ASR partition of meetings"),
which are 28 groups of people. Two sets, kept apart: the headset mix of all 136 (80.7 h) and the
distant microphone `Array1-01` of 134 of them (79.7 h), AMI's mirror having no `Array1-01` file for
IS1003b and IS1007d; 270 recordings in all. References are AMI's manual annotations, version 1.6.2,
built by the script of the earlier entries.

Model cards on training data: Nemotron 3 Diarization's lists AMI's training and development parts,
and SE-DiCoW's lists "AMI" without naming a part; Cohere's and Qwen3's name no corpus. So the
diarizer has seen every one of these meetings, and SE-DiCoW may have. The error levels here are not
those of unseen meetings and are not to be set beside the test part's. A, B and C use the same
models, so the comparison between them is like for like. No figure adds the two sets.

**Method.** The earlier entry's, under its plan, which was written before any of these recordings
was transcribed: A is the hybrid at `8051993` on one RTX A5000, one recording at a time; B and C are
rebuilt from A's kept files by the app's own code with Cohere's times; the score is the share of
words wrong, missing, added or given to the wrong speaker (tcpWER, 5 s collar, fillers dropped),
with the exact time-constrained word error, which counts no speakers, beside it. Paired differences
have two 95 % bootstrap intervals (10,000 resamples), one over recordings and one over groups of
people, and a difference counts as shown only where both leave out zero. The scoring had given the
earlier figures exactly (17.69 / 16.29 / 16.30 % and 9.75 / 9.22 / 9.22 %) before any new recording
ran. The passes ran from 29 to 31 December 2026, in the order of the SHA-1 of the recordings' names.

**Result.** With wrong speakers counted, A / B / C, then B against A with its interval over
recordings and over groups:

| | A / B / C, % | B against A, points | lower on |
|---|---|---|---|
| training, distant microphone, 134 recordings (28 groups) | 17.12 / 15.53 / 15.53 | −1.58 (−1.74 to −1.44; −1.89 to −1.38) | 134 of 134 |
| training, headset mix, 136 recordings (28 groups) | 13.38 / 12.61 / 12.61 | −0.77 (−0.86 to −0.68; −0.88 to −0.67) | 132 of 136 |

C against A is the same to 0.01 points in both rows, on the same recordings. C against B is not
shown: they are 3 and 10 errors apart in all. The exact word error fell with B from 14.30 to
13.61 % and from 11.93 to 11.58 %, mostly in words added: 4.57 to 4.18 and 4.40 to 4.20 for every
100 said.

Word starts within 50 ms of AMI's own times, which a machine aligner made, A / B / C: 47.6 / 65.3 /
83.3 % (distant) and 60.1 / 67.7 / 88.4 % (headset); ends within 50 ms 40.8 / 53.9 / 72.3 and 49.2 /
54.6 / 74.3 %. C's share of starts was higher than A's on 133 of 134 and on 136 of 136 recordings.
By whose words they are: Cohere's went from 59.2 to 89.0 % and from 79.8 to 92.6 % with its own
times, SE-DiCoW's from 30.8 to 75.3 % and from 32.0 to 82.5 % with C.

Read as one stream in order of start, with no speakers and no collar, C scored lower than B: 18.03
against 18.82 % and 16.10 against 17.01 %, on 125 of 134 and 129 of 136 recordings, both intervals
leaving out zero.

Five recordings go against the rest. On four from the headset mix B and C made more errors than A:
TS3009a (26.37 against 24.06 %), EN2001e (14.89 against 14.35 %), ES2005a (two errors more) and
IS1004a (one more). In the first two, Cohere's own text has a stretch where it repeats a word or
two over 300 times, and Cohere's timing pass gave that stretch no times. B and C then put its words
on one instant, and the join with SE-DiCoW's words kept more of them than with A's times (342
against 246, and 316 against 200). On one recording from the distant microphone, IN1013, C's starts
agreed with AMI's less than A's did (4.9 against 20.7 %; on its headset mix 85.1 against 45.1 %);
B and C still made fewer errors there.

**What was not measured.** Anything on unseen meetings: all of these are training data of the
diarizer, and maybe of SE-DiCoW. Why Cohere's timing pass leaves a repeating stretch untimed, and
whether timing such a stretch another way would mend the two recordings. Speed and memory in the
app: B's and C's times came from a pass of their own beside the hybrid's (about 100 s of GPU time
for an hour of audio, where the hybrid took about 330 s), not from the app.

**Marks.** Agent-run, 29 to 31 December 2026. The figures are the output of a script with no
judgment in it, written before the recordings ran. The run stopped twice, and the session that
directed it started it again both times with the queue's own script, unchanged. On 29 December the
machine went down, and came back the next day with a newer NVIDIA driver (595.112.13 for
595.112.07); 263 of the run's 632 passes, the earlier entry's among them, had ended before. On 30
December the machine's system disk was filled by other work, and 158 passes ended within seconds,
before any model ran and with no output; their logs are kept, and each was run again. As a control
for the driver, that session ran the hybrid again, after the change, on four recordings from before
it, two of the development part and two of the training part: every word, speaker and time was the
same. Cohere's timing pass was not run again. It also counted the table again from the run's
per-recording records.

Agent-checked, 31 December 2026, by a second agent kept from the figures and from the scoring
scripts. It fetched AMI's partition page itself: the training part is these 136 meetings, in 28
groups, and no meeting or person is in two parts. It built the references of all 136 meetings again
from the annotations: every speaker and word count is the same; 4,096 of 772,438 words differ only
in how a spelled letter is written, 118 sentence ends differ, and one word's time does (AMI gives it
an end before its start). With the scorer the earlier check wrote, every tcpWER and by-order score
of the 1,080 recording-and-system pairs is the run's, the error counts identical, as are the exact
word error of the 810 it ran and every pooled figure of the three scores, to two decimals. Every
paired change and interval in errors is within 0.01 points, with the same counts of recordings lower
and higher. Its own matching of word times gave shares within 50 ms that are within 3.5 points of
the run's for a recording and 1.3 for a set.

On the two stops it found every one of the 270 recordings whole for every system, each kept pass
ended well and none overlapping another, and nothing kept from a failed pass. The 158 recordings
whose first pass failed show much the same change from A to B as the 112 that ran once: 16.82 to
15.26 % against 17.52 to 15.89 % from the distant microphone, and 13.09 to 12.32 % against 13.84 to
13.08 % from the headset mix.

It traced the five recordings. With the repeated words taken out of all three systems alike, B and C
made fewer errors than A on both TS3009a (714 against 733) and EN2001e (1,607 against 1,682).
Cohere's timing pass left a stretch untimed in 5 of the 136 headset recordings, 2,494 of its words
in all, and only 2 single words in the distant ones; in three of the five the repeated word is a
filler that is dropped. IN1013's distant file lags its own headset mix by 90 ms from end to end, so
it is out of step with AMI's times, which agree with the headset mix: C's starts, the most tightly
placed, nearly all fall outside 50 ms by that shift. And as on the other sets, B and C keep fewer of
Cohere's words than A (398,663 against 401,113, and 408,706 against 409,859), so part of their gain
is words the join no longer keeps twice. It did not read the code of Cohere's timing pass, so why a
repeating stretch gets no times is not established.

Not person-checked. The scripts and every run's output, the check's included, are kept outside this
repository.

</details>

### Word times for the hybrid, repeated on the ICSI meetings

**In short.** On another corpus, B was again lower than A on every meeting, by less than on AMI:
0.33 points with wrong speakers on the headset mix and 0.52 from the distant microphone. C put
87.4 % of starts within 50 ms of ICSI's times on the headset mix, against 33.0 % for A. Data: ICSI's
12 test meetings of MRDA's split, by the headset mix and one table microphone. Marks: agent-run, 23
December 2026; agent-checked; not person-checked.

<details><summary>The full entry</summary>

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

</details>

### Word times for the hybrid, on the rest of the ICSI meetings

**In short.** On the other 63 meetings, B was lower than A with wrong speakers counted, 13.87 %
against 14.13 % by the headset mix (on 63 of 63) and 19.18 % against 19.61 % from the distant
microphone (62 of 63); C put 87.6 % of starts within 50 ms on the headset mix, against 37.8 % for A.
Data: ICSI's other 63 meetings, 122.3 hours of audio from two microphones. Marks: agent-run, 28 and
29 December 2026; agent-checked; not person-checked.

<details><summary>The full entry</summary>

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

</details>

### Word times against boundaries known from the signal

**In short.** With one voice at a time, Cohere's own times put 78.8 % of starts within 50 ms of the
signal's boundary, against 63.2 % for Qwen3's aligner. With two voices, SE-DiCoW's words aligned by
Cohere were far ahead at the first voice's start (90.1 % against 31.2 %) and behind at its end under
the second voice (33.3 % against 49.1 %). Data: 480 LibriSpeech test-clean utterances, set in
silence or added in pairs. Marks: agent-run, 23 December 2026; agent-checked; not person-checked.

<details><summary>The full entry</summary>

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

</details>

### Word times against known boundaries, repeated on the rest of test-clean and on test-other

**In short.** C's shortfall at the first voice's end, under a second voice, holds on test-clean
(34.5 % within 50 ms against 52.3 % for A) and by the plan's rule is gone on test-other (39.6 %
against 46.2 %); C was far ahead at the other three kinds of boundary, and B ahead of A with one
voice. Data: the other 1,278 utterances of LibriSpeech's test-clean and the 1,872 of test-other.
Marks: agent-run, 28 December 2026; agent-checked; not person-checked.

<details><summary>The full entry</summary>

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

</details>
