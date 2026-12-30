# Summaries, slides and what is on a screen

What the desktop takes from a meeting's screen: the slides shown, the words on them and Microsoft
Teams' layout, and what is known of its summaries. Part of [how AudioCool was
tested](../EVALUATION.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/slides-dark.svg">
  <img src="../figures/slides-light.svg" alt="Out of the video copy the app keeps, it read 91.9 % of the words on 36 drawn slides (3,003 of 3,269), and 76.2 % at 960 x 540, the smallest size. Every slide shown in the drawn meetings was found and none made up; summaries are not measured on open data.">
</picture>

- Out of the video copy the desktop keeps, 91.9 % of the words on 36 drawn slides were read, and
  76.2 % at 960 x 540, the smallest size ([Words on slides](#words-on-slides)).
- On drawn meetings the slide finder found every slide shown and made up none; on one public
  recording, 3 of its 24 entries were a camera's still picture or a name card ([Slides from a screen
  video](#slides-from-a-screen-video)).
- The Teams detector passed its fourteen tests on frames the tests draw; no real Teams recording has
  been scored in public ([Microsoft Teams' layout](#microsoft-teams-layout-on-a-meetings-screen)).
- Summaries, and names read from a recorded meeting's screen, have not been measured on open data
  ([Summaries, and names read from a screen](#summaries-and-names-read-from-a-screen)).

> [!NOTE]
> "AMI's annotations of the same 16 meetings" in [Summaries, and names read from a
> screen](#summaries-and-names-read-from-a-screen) means the 16 of [Meetings, on the
> desktop](speech-recognition.md#meetings-on-the-desktop), now on another page.

## Summaries, and names read from a screen

**In short.** Neither has been measured on open data: the automated tests check the code around the
summary model, and the names in meetings they draw. Data: none that can be published; AMI's
annotations of the decisions and actions are open data that summaries could be scored against.
Marks: automated tests of the code only; nothing measured.

<details><summary>The full entry</summary>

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

</details>

## Slides from a screen video

**In short.** On drawn meetings of ten kinds the slide finder found every slide shown and made up
none; on a public Wikimedia call, 21 of its 24 entries were shared content and 3 a camera's still
picture or a name card. Data: meetings drawn by `slides_check.py`, both sets tuned on, and one
Wikimedia Commons recording (CC BY-SA 4.0). Marks: agent-run, 9 December 2026; not agent-checked;
not person-checked.

<details><summary>The full entry</summary>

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

</details>

## Words on slides

**In short.** `slidetext.read` gave back 91.9 % of the words of drawn slides out of the video copy
(3,003 of 3,269), 76.2 % at 960 x 540 and 99.2 % or more at the larger sizes, at a median of 2.0 s a
slide on a processor. Data: 36 slides drawn by `slide_text.py`. Marks: agent-run, December 2026; not
agent-checked; not person-checked.

<details><summary>The full entry</summary>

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

</details>

## Microsoft Teams' layout on a meeting's screen

**In short.** The Teams detector passed all fourteen of its tests on drawn frames: tiles, the
speaker's mark, the layout chosen, and names written "Last, First" or cut short; no real Teams
recording has been scored in public. Data: frames drawn by the tests, with invented names. Marks:
automated; the timings agent-run, 9 December 2026; not agent-checked; not person-checked.

<details><summary>The full entry</summary>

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

</details>
