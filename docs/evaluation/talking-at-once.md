# Talking at once

Where somebody starts while somebody else is speaking: how many of those places the hybrid's
transcripts find, and what they say came of each. Part of [how AudioCool was
tested](../EVALUATION.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/talking-at-once-dark.svg">
  <img src="../figures/talking-at-once-light.svg" alt="Of the places found where somebody starts while somebody else is speaking, 68.7 % are in AMI's own annotations, and 59.4 % of those annotated are found. Who stopped agrees with the reference at 83.6 % of the places found in both, and &quot;louder&quot; is right at 58 % of the places it was said.">
</picture>

- Of the places the hybrid engine's transcripts give where somebody starts while somebody else is
  speaking, 68.7 % are in AMI's own annotations, and 59.4 % of the annotated places are found.
- What came of it (who stopped) agrees with the reference at 83.6 % of the places found in both, and
  each person's counts follow it closely (r 0.97 for starting over somebody), though they come out
  lower.
- "Louder" from one microphone is weak: right at 58 % of the places it was said.
- With one stream of words given to the voices, recall falls from 59 % to 43 %: the second voice's
  own words matter.

> [!NOTE]
> Since 22 December 2026, on a server people sign in to, the Stats tab and the marks in a transcript
> are for the server's admins alone ([the statistics for admins
> alone](teams.md#phone-pairing-turned-off-and-the-statistics-for-admins-alone-on-a-kind-cluster));
> the single-user app shows them to whoever has the page ([talking at once, on the
> desktop](../desktop/talking-at-once.md)).

**In short.** Where somebody starts while somebody else is speaking, the hybrid engine's own jobs
found the places with a precision of 68.7 % and a recall of 59.4 % against AMI's annotations; each
person's counts followed the reference closely, and "louder" from one microphone was right at 58 %
of the places it was said. Data: AMI's 12 test meetings by the distant microphone (1,695 places in
the reference), and ICSI's annotations without audio. Marks: agent-run, 13 December 2026;
agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** Where somebody starts to speak while somebody else is in the middle of speaking
(the desktop's [Talking at once](../desktop/talking-at-once.md)): from one distant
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
desktop](speech-recognition.md#meetings-on-the-desktop) (ES2004, IS1009, TS3003 and EN2002: the "a" meetings for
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
  run in [Meetings, on the desktop](speech-recognition.md#meetings-on-the-desktop)), with the words of (a) the first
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
  runs it](speech-recognition.md#the-hybrid-as-the-app-runs-it), each kept as the desktop's transcription job keeps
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
desktop](speech-recognition.md#meetings-on-the-desktop) and [The hybrid, as the app runs
it](speech-recognition.md#the-hybrid-as-the-app-runs-it). After a review of the module by another agent
(review-talkover) found the app reading the turns otherwise than the benchmark did where a voice
is heard with no line, a person's two voices are given one name or a line is given to somebody
else, and counting places it couldn't mark, the sixteen meetings were scored again through
`talkover.inputs` with the module as fixed (Agent-run, 13 December 2026): the same places,
figures and all. The `hybrid` engine's jobs were scored by talkover-check with its own scorer
and the module as fixed (Agent-run, 13 December 2026); in the same run its places were set one
by one against the combination's (1,467 of the 1,468 the same), and the reference's and the
combination's places came out as before. The scripts are not in the repository.

</details>
