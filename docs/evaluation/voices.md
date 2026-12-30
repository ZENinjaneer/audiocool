# Who said what, and known voices

How well voices are told apart in a meeting, on the phone and on the desktop, and how often a voice
heard before gets its right name, or a wrong one. Part of [how AudioCool was
tested](../EVALUATION.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/voices-named-dark.svg">
  <img src="../figures/voices-named-light.svg" alt="With the desktop's naming rule as shipped, 71.4 % of known voices were named right and 93.6 % named or suggested when each person was remembered by the table's microphone, and 19.6 % and 85.2 % when remembered from a dial-in. Neither test gave a wrong name; over every scenario the rule before gave 13 wrong names and the rule as shipped 4.">
</picture>

- With the naming rule the desktop ships, neither test named anybody wrongly: 71.4 % of known voices
  were named right when each person was remembered by the table's microphone, and 19.6 % when
  remembered from a dial-in ([Voices that sound different](#voices-that-sound-different)).
- Over every scenario, wrong names went from 13 by the rule before to 4; the cost is fewer names
  given right ([Voices that sound different](#voices-that-sound-different)).
- A telephone's band and other voices in the sound are what take a print past the app's threshold,
  not a room, the phone app or a call's codec, and the app then refuses the voice rather than naming
  somebody else ([A voice heard another way](#a-voice-heard-another-way)).
- The voiceprint model, ERes2Net, gave 95.8 % of stretches to the right person, but single turns
  under 1.5 s go wrong more than one time in ten, so a voice is named only on 30 s or more of its
  speech ([Known voices](#known-voices)).
- Telling voices apart, Nemotron 3 Diarization, the desktop's speaker engine, had 31.8 % diarization
  error on three AMI meetings, confusing speakers in 1.2 % of the speech but missing 28.5 % ([Three
  ways of telling voices apart](#three-ways-of-telling-voices-apart-on-the-desktop)).

> [!NOTE]
> The rule the desktop ships is the one of [Voices that sound
> different](#voices-that-sound-different). Where an entry says "today" or "the app's rule", it
> means the rule of its own date; in that entry, "today's rule" is the rule before it. "The
> speech-recognition run above" in [Three ways of telling voices
> apart](#three-ways-of-telling-voices-apart-on-the-desktop) is [Meetings, on the
> desktop](speech-recognition.md#meetings-on-the-desktop), now on another page.

## Who said what

### On the phone

**In short.** The app's way of joining clusters gave 22 % diarization error from the headsets and
42 % from the distant microphone. Data: three AMI meetings of about seven minutes, built from the
test set's utterances of EN2002a-c. Marks: agent-run, October 2026; not agent-checked; not
person-checked.

<details><summary>The full entry</summary>

`DiarizationBenchHostTest` ran the phone's speaker models over three AMI meetings of about seven
minutes each, built from the test set's utterances of EN2002a-c laid end to end, once from the
headsets and once from the distant microphone. Four voiceprint models were compared, and the
app's way of joining clusters gave 22 % diarization error from the headsets and 42 % from the
distant microphone. The details are in
[DEVELOPMENT.md](../DEVELOPMENT.md#who-said-what-accuracy).

**Marks.** Agent-run, October 2026; the test is in the repository. People's reference. Not
agent-checked, not person-checked.

</details>

### Three ways of telling voices apart, on the desktop

**In short.** Nemotron 3 Diarization had the lowest diarization error, 31.8 % against 32.5 and
33.1 %, confusing speakers in 1.2 % of the speech where the others did in about 11 %, but missing
28.5 %. Data: three AMI meetings by the distant microphone, 57 minutes. Marks: agent-run, 5 December
2026; not agent-checked; not person-checked.

<details><summary>The full entry</summary>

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

</details>

## Known voices

**In short.** ERes2Net gave 95.8 % of stretches to the right person from a print of another meeting,
but only 88.6 % of single turns under 1.5 s, so a voice is named only on 30 s or more of its speech;
the phone and the desktop both use it. Data: the 16 AMI meetings by the distant microphone, 9,983
trials. Marks: agent-run, 5 December 2026; not agent-checked; not person-checked.

<details><summary>The full entry</summary>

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
[DEVELOPMENT.md](../DEVELOPMENT.md#who-said-what-accuracy).

</details>

### A voice heard another way

**In short.** Heard through a room, the phone app, a call or noise, the app's rule named 91.1 to
99.7 % of voices right, under other voices 58.2 % and through a telephone line 3.5 to 34.5 %, and in
no case named somebody else; an average for each band would name 13.4 points more. Data: 52 AMI
meetings in thirteen conditions, 2,028 prints of 156 voices. Marks: agent-run, 18 December 2026;
agent-checked; not person-checked.

<details><summary>The full entry</summary>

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

</details>

### Voices that sound different

**In short.** The rule the desktop ships (ways of sounding, naming only within a voice's band,
stricter values on a phone line) cut wrong names from 13 to 4 and named fewer right: 71.4 % against
77.7 % remembered by the table's microphone, 19.6 % against 49.8 % from a dial-in. Data: the study's
2,028 prints of 156 voices. Marks: agent-run, 18 and 19 December 2026; agent-checked; not
person-checked.

<details><summary>The full entry</summary>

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

</details>

### The speech kept with a voiceprint

**In short.** Encoded at 48 kbit/s, 6.1 kB a second, a clip still measures in the band the desktop
tells voices by: noise and a meeting's band as they went in, a telephone's still more than 50 dB
below the line; so clips are kept at 48 kbit/s. Data: generated sound, two minutes of each kind.
Marks: agent-run, 20 December 2026; automated at 48 kbit/s; not agent-checked; not person-checked.

<details><summary>The full entry</summary>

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

</details>
