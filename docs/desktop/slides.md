# Slides

This page says how AudioCool Desktop takes the slides out of a meeting's screen video, reads their
words, and shows them beside the transcript. It is for people who record or import meetings with
their screen, and for anyone looking for what was shown in one.

```mermaid
flowchart TD
    copy["The kept copy of the meeting's screen"] --> holds["Each slide that stays up a few seconds, cut out of what is shared"]
    holds --> pics["A picture of each, with when it was up"]
    pics --> words["The words on it, read"]
    words --> page["On the meeting's page, and found by search"]
```

It needs a recording whose picture is kept ([The screen](voices.md#the-screen)); each slide is cut
without the participants' tiles, and a stretch with nothing shared has none.

## On the page

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../desktop/docs/screenshots/slides-dark.png">
  <img src="../../desktop/docs/screenshots/slides-light.png" alt="A talk with its slides: Slide 3 of 6 in the panel, the transcript at that slide's moment, and the slides' marks on the seek bar">
</picture>

The meeting's page shows them as the phone shows the photos you take of slides: marks on the
scrubber (hovering one shows the slide, a click plays from it), and the slide that was up at the top
of the panel beside the transcript as the recording plays. The search finds the words on slides
whose picture is there, at the moment the slide went up; so does the agents' `search`
([agents.md](agents.md)).

## When they are found

- **By itself**, after the reading of the screen: when a video is imported, and when a meeting
  recorded on the Record page ends.
- **On request**, for a recording that was in the library before:
  `POST /ui/api/sessions/{id}/slides` (`?recording=<recording id>`: that recording's alone). What is
  found takes the place of the slides found before. 404 for a recording the meeting doesn't have;
  400 where no picture is kept, as when Settings › Voices doesn't keep it.

The job ("Finding the slides", then "Reading the slides") runs on the processor, after every other
job, the recap included.

<details><summary>The job in full</summary>

- When a meeting recorded on the Record page ends, the reading of its screen makes the copy of its
  pictures first.
- The job changes neither the transcript nor the speakers, so the recap isn't written again for it.
- A recording that starts while it runs has the machine: the job stops, keeps nothing of what it
  did, and is queued again.
- A copy that can't be opened or decoded fails the job, saying so, and leaves the slides found
  before as they were.
- Search gives slides as hits of kind `slide` at the moment the slide went up (one for each
  showing), with the lines that matched as their text.

</details>

## How they are found

Finding them knows no meeting app: it looks for what changes at once and then stays exactly still,
and takes each such hold as a slide or a step of one (`desktop/audiocool_desktop/slides.py` has the
rules). The words are read by the reader that reads the names on a meeting's tiles
([the reader](voices.md#the-screen)), once for each slide (`slidetext.py`). Where the reader's
models can't be had (no network on their first use), the slides are kept without words and the job
says so; finding them again reads them.

<details><summary>Its limits, and what of the words is kept</summary>

| Limit | Value |
|---|---|
| Shortest hold kept | Three seconds; shorter ones are passed over |
| Content that comes to rest after moving (scrolling, a demo) | Needs eight seconds of stillness, and gives at most one picture in thirty seconds |
| A slide shown again | A new entry pointing at the first, unless it is back within a minute |
| A slide held unchanged for a whole recording | Not found |

A slide's picture is the frame of its fullest state, and a slide shown again has the words of its
first showing. Left out of the words: regions the detector is unsure of, lines the recognizer is
less than 0.7 sure of, lines without a letter or a digit, and single characters (mostly the pointer
or a text cursor). The lines are put in reading order: the title, then the columns, then down each
column. A row of a table becomes one line, its cells two spaces apart.

</details>

## Where they are kept

The pictures are in the meeting's folder, `slides/slide-N-<batch>-<n>.jpg` (N the recording's
number; each finding has a batch of its own, so a name is never used for another picture), and what
was found is in the sidecar, `slides`, by recording. They are the desktop's alone: nothing of them
goes to the phone or into its backups. Their routes are on [api-web.md](api-web.md#slides).

<details><summary>The sidecar's <code>slides</code>, and what they outlive</summary>

```text
"slides": {"<recording id>": {"at": 1790000000000, "method": "…", "frames": 7200, "stepMs": 500, "reader": "…", "textError": null,
"items": [{"id": "60000", "t": 60000, "end": 300000, "shot": 70000, "box": [64, 120, 1216, 700], "file": "slide-1-0c1d2e3f-0.jpg", "width": 1152, "height": 580, "again": null, "text": "…"}]}}
```

`t` and `end` are the stretch the slide was up, in ms into the recording (the transcript's clock),
`shot` the moment its picture was taken, `box` where it was in the kept copy, `again` the `id` of
the slide's first showing for a slide shown again, and `text` its words, a line of the slide to a
line. The new pictures are written first and the sidecar last: a job cancelled or failed leaves the
slides found before as they were, and its own pictures go. The sidecar's `slides` is kept as it is
on disk, fields this version doesn't know included, and checked where it is read.

- **What they outlive.** Deleting the kept copy of the picture leaves them, though they can't be
  found again then. A `session.json` that comes without one of the recordings (the phone's own,
  which hasn't the recordings made on the desktop, or an older copy) leaves its slides where they
  are, as it leaves its transcript: they are shown and searched again once the recording is back.
- **What they don't.** They go with a recording the desktop takes back (a stream that ended before
  any audio came) and with a deleted meeting.
- **The desktop's alone.** `notes.md` and the Markdown and text exports are as they were without
  them.
- **Imported folders.** A meeting's folder new to the library (by path, or in a zip) brings its
  slides' pictures along with its sidecar. Slides whose picture doesn't come are left out, and a
  recording none of whose pictures came is as if never looked at.

</details>

## How well it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/slides-dark.svg">
  <img src="../figures/slides-light.svg" alt="Out of the video copy the app keeps, it read 91.9 % of the words on 36 drawn slides (3,003 of 3,269), and 76.2 % at 960 x 540, the smallest size. Every slide shown in the drawn meetings was found and none made up; summaries are not measured on open data.">
</picture>

On drawn slides the app read nine words in ten (three in four at the smallest size), and found every
slide shown in the drawn meetings, none made up. It has been scored on drawn meetings only:
[Slides from a screen video](../evaluation/summaries-and-slides.md#slides-from-a-screen-video),
[Words on slides](../evaluation/summaries-and-slides.md#words-on-slides).

## See also

- [Who is who](voices.md#the-screen), [The recap](recap.md),
  [Record a meeting in the browser](recording.md).
