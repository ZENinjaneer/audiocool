# The recap

This page says what AudioCool Desktop writes about a meeting once it is transcribed, how each part
is held to the transcript, and what it needs. It is for people who read a meeting's Summary and
Actions tabs, and for whoever sets up the summary model.

The recap is written on this computer by a model you choose to set up; nothing of the meeting is
sent anywhere else for it.

```mermaid
flowchart TD
    tr["The transcript, its voices told apart"] --> whole["Read whole: title, summary, topics, open questions"]
    tr --> parts["Read in stretches: decisions and action items"]
    whole --> check["Checked against the transcript: quotes, owners, dates, times"]
    parts --> check
    check --> passes["An item that passes"]
    check --> possible["An item that fails: kept as possible, with the reason"]
    passes --> tabs["The Summary and Actions tabs"]
    possible --> tabs
```

## What you need

- **The summary model**, Google's Gemma 4 26B run by llama.cpp on an NVIDIA GPU: optional, and
  turned on in **Settings › Summaries**. Turning it on downloads 14.6 GB into
  `desktop/.cache/summaries`: llama.cpp's CUDA 12.8 build and the model in its 4-bit QAT build, at
  pinned versions, each checked by its SHA-256. It also writes the phone's chapter summaries and
  meeting summaries and the answers to its questions, whenever the phone can reach this computer.
- **About 14.8 GB of one GPU's memory**, held while it runs. It loads on the first request (about
  15 s) and unloads after five minutes without one, so the GPU is free for transcribing.
- **glibc 2.38** (Ubuntu 24.04) for the prebuilt llama.cpp. On an older system, build llama.cpp at
  the same tag with CUDA and put its `llama-server` and libraries in
  `desktop/.cache/summaries/llama-b11364/`.
- **A transcript** of 50 words or more: a shorter one isn't summarized.

Without it a meeting has no Summary tab, unless it already has a summary.

## What a recap holds

A title, a summary of a few sentences, the topics in order with the time each starts, the decisions
made, the action items, and the questions left open. An action item has who is to do it, the task,
by when, the moment it was said and the words of the transcript it rests on.

<details><summary>Everything an action item has</summary>

Who is to do it is one or two of the meeting's voices, somebody named aloud, or nobody; by when is
as it was said and as a date. It also says whether its owner committed to it, was given it by
somebody else or it is only implied, and how sure the model is.

</details>

## When it is written

By itself, once a meeting's recordings are transcribed and their voices told apart and matched,
and again when either leaves another transcript.
`"autoRecap": false` in `config.json` (or `PUT /ui/api/settings`, or the switch in Settings ›
Summaries) leaves it to `POST /ui/api/sessions/{id}/recap`, which writes one on request (400 with
the reason when it can't).

<details><summary>What starts it, and what it says while it runs</summary>

- The job waits until no other job is queued, so it reads what they leave.
- A line corrected by hand, a line given to somebody else and matching voices don't start it; the
  recap is then marked as made from another transcript (`stale`). Naming a voice needs no model:
  owners are kept by voice.
- The job unloads the speech model, loads the summary model ("Loading Gemma 4 26B") and says which
  pass it is at ("Reading the meeting", "Looking for decisions and action items, 3 of 8"). A
  recording that starts while it runs has the machine: the job stops between two replies and is
  queued again.

</details>

## The GPU

The model must be all on one GPU: where a part doesn't fit, llama.cpp keeps the rest on the CPU and
writes half a token a second where it should write a hundred. It starts on the GPU with the most
free memory that has the 14.8 GB it needs, waiting up to 20 seconds for one, or as long as it takes
on a server set to wait for room ([Waiting for room](gpu.md#waiting-for-room)). If it can't load
all of itself there, or runs slower than five tokens a second, the job fails and says why.

<details><summary>Its messages, and how it is started</summary>

- The variable that has a server wait for room is `AUDIOCOOL_GPU_WAIT_FOR_ROOM`
  ([settings.md](settings.md)).
- While it waits for room it says so: "Waiting for room on a GPU: 9.1 of the 14.8 GB it needs are
  free".
- It is told to load all of itself there or not start (`--fit off -ngl all`). If it can't, the job
  fails at once and says why: "It needs about 14.8 GB of a GPU's memory, and GPU 3 had 9.7 GB free
  as it started"; so does a reply for the phone.
- Its speed is measured as it starts: a model slower than five tokens a second is stopped. The
  phone's replies are not refused for being slow;
  `GET /ui/api/summaries` has the speed as `tokensPerSecond`.

</details>

## How it is made

The model reads the meeting twice: as a whole for the title, the summary, the topics and the open
questions, then in stretches of eight to ten minutes for the decisions and the action items. It is
not relied on for who said what, or when: an item whose quote isn't in the transcript near the time
the model gave, or whose owner isn't the quote's speaker or named in it, is kept as *possible*,
without an owner, with the reason (`desktop/audiocool_desktop/recap.py`). How often the items and
their owners are right has not been measured on open data
([evaluation](../evaluation/summaries-and-slides.md#summaries-and-names-read-from-a-screen)).

<details><summary>Every check the code makes</summary>

The second reading is told what the whole was about. The model runs with 32,768 tokens of context,
about an hour and a half of meeting. A longer one is read in parts for the first pass too, each told
what the parts before it were about, with one more reply for the title and summary of the whole.
Parts and stretches overlap by a minute, and what two of them found is listed once. Every reply is
held to a JSON schema as it is written (llama.cpp's constrained output), so it always parses, and an
owner can only be one of the session's speakers or "nobody".

- An action item's quote must be in the transcript within two minutes of the time the model gave,
  word for word or with four in five of its words in order. The item's moment is where the quote
  is, and the quote kept is the transcript's own words.
- Its owner must be the speaker of that quote, or be named in it as the one to do the thing.
  Whoever only asks in it ("can you send it?", "should I ask her?") hasn't taken it on, and a name
  after "to" or "with" is somebody it is done to.
- An item that fails either is kept as *possible*, without an owner, with the reason.
- The words of a due date must be in the transcript beside the quote. The date is worked out from
  the day of the recording ("tomorrow", "by Friday", "the beginning of next week", "in two weeks",
  "December 12"); words that name no day stay words.
- A topic, a decision or a question keeps its time only if the transcript has that moment.
- A question, a joke and what is already done are dropped; what was only said to be needed is kept
  as nobody's. A "decision" that is a task found at the same moment is listed once, as the task.

These checks are what stands between the model and the page.

</details>

## On the page

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../desktop/docs/screenshots/recap-dark.png">
  <img src="../../desktop/docs/screenshots/recap-light.png" alt="A meeting's Summary tab: the summary, three topics, a decision and an open question, each with its time, and the model that wrote it">
</picture>

The Summary tab, first in the panel and open once there is a summary, has the summary, the topics
(a click plays from where one starts), the decisions and the open questions.
The Actions tab has the action items and how many remain: those somebody is to do, then nobody's,
then the possible ones with the reason, each with its owners in their speaker colour, its due date
and the words it rests on, which a click plays.

**Done.** The tick at an item's left marks it as done, and a second click takes it back.

<details><summary>What the tabs say of the recap, and marking items done in full</summary>

A done item goes under Done at the foot of the tab, struck through and off the count, stays done
when the recap is written again, and is ticked in an export (`- [x]`).

Each item's due date shows as said with the day it is. Both tabs say when the summary waits for
other jobs, is being written, has failed and why, or is older than the transcript or its speakers,
with a button to write it again; the foot says which model wrote it and when.

An agent can mark an item done too, and so can
`PUT /ui/api/sessions/{id}/recap/actions/{action}` with `{"done": true}` (`false` takes it back).
That is somebody's word, so it is kept with the item in the sidecar as the time it was marked
(`done`), and stays when the recap is written again as long as the new one has the item: the same
words quoted, or much the same task at the same moment.

</details>

## Where it is kept

In the sidecar (`recap`), and in `session.json` as the meeting's `summary`, in the shape the app
writes. The phone's own summary of such a meeting gives way to it.

<details><summary>The fields in <code>session.json</code>, and where else it goes</summary>

| Field | What it holds |
|---|---|
| `text` | The summary |
| `keyPoints` | The topics |
| `actionItems` | Strings such as `"Ada Lovelace: send the draft (by Friday, Dec 11)"`: those somebody has first, then nobody's, then the possible ones, which say so, and last those marked as done, which say so too: `"Done: Ada Lovelace: send the draft"` |
| `title`, `basis`, `model`, `createdAt` | The title, what it was made from, the model (with `@desktop`), when |
| `origin: "desktop"`, `topics`, `decisions`, `actions`, `questions` | The desktop's own, which the app skips |

The recap's title becomes the meeting's while the meeting is still called after the file it was
imported from or after its date; a title you or the phone gave stays. `GET /ui/api/sessions/{id}`
has it as `recap`, with whether one can be written and the job writing one, and the Markdown and
text exports (and `notes.md`) start with it.

</details>

## See also

- [Who is who](voices.md): the voices an action item's owners are.
- [GPUs on a server](gpu.md), [Slides](slides.md).
