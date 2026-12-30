# Talking at once

This page says how AudioCool Desktop finds the places where somebody started to speak while somebody
else was speaking, what it shows of them and to whom. It is for people who read the Stats tab or the
marks in a transcript, and for whoever runs a server people sign in to.

```mermaid
flowchart TD
    start["B starts to speak while A is speaking"] --> counted["Counted if A began at least 0.3 s before, goes on at least 0.2 s more, and B says more than yeah"]
    counted --> who["Who stopped within 2 s?"]
    who --> took["A stopped, B went on: B took over (took)"]
    who --> tried["B stopped, A went on: B only tried (tried)"]
    who --> both["Neither, or both, stopped (both)"]
```

Most talking at once is nothing; whether the rest was called for is in the words and the room, so
the page gives the facts, not a verdict.

## Who sees it

On a server people sign in to, the Stats tab and the marks are for the server's admins alone, and
the server leaves the places (`talkover`) out of everybody else's answers
([Sharing a meeting](sharing.md#who-spoke-how-much-is-for-the-admins)). The single-user app shows
them to whoever has the page. Neither the phone nor `session.json` has them.

## What counts

The diagram is the rule; "yeah", "mm-hmm", "right", "okay" and the like don't count as B's words. It
needs speaker turns in which two people can speak at once: the speaker engine's
([engines.md](engines.md)) or the phone's.

<details><summary>Every rule</summary>

- A started at least 0.3 s before B, and goes on for at least 0.2 s after B starts. A pause of up
  to a second doesn't count as a stop.
- Two people who start closer than 0.3 s apart started together; coming in on somebody's last word
  doesn't count.
- Sound with no words in the transcript (a laugh, a cough) doesn't count, nor does a voice the
  speaker engine heard that has no line in the transcript.
- Where several are speaking, A is the one who has been speaking longest. Voices given one name are
  one person, who neither comes in on themselves nor stops for themselves.
- `took` needs B to go on for at least another second after A stops. `both` is neither: both went
  on speaking, or both stopped together.
- In turns where nobody speaks at once (words given to voices by a meeting's screen alone, say),
  the only places found are those where somebody came in during a pause of somebody else's, and the
  Stats tab says so. A transcript that is still a stream's live text has none.
- A place where either of the two has no words in the transcript within about 3 s of the moment is
  neither counted nor marked.

The rules are in `talkover.py` (`Rules`).

</details>

## How loud

B is "louder" when B's level while both spoke is 6 dB or more above B's own usual level when
speaking alone in the same recording. A meeting recorded on the Record page has no level figures:
the meeting app has evened out everybody's level in its sound.

<details><summary>How the level is told</summary>

B is compared with B, not with A, because somebody nearer the microphone sounds louder.
One microphone hears both together, so B's level is what the sound rose by when B came in: where A
got louder too, that counts as B's, and where the overlap is too short or the sound didn't rise
there is no figure.

</details>

## On the page

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../desktop/docs/screenshots/talk-at-once-dark.png">
  <img src="../../desktop/docs/screenshots/talk-at-once-light.png" alt="A talk-at-once mark opened on both people's words, who stopped and the level, beside the Stats tab's table">
</picture>

| Stats tab column | What it counts |
|---|---|
| *Came in* | How often they started while somebody else was speaking |
| *Other stopped* | Of those, how often the one speaking stopped (`took`) |
| *They stopped* | Of those, how often they stopped (`tried`) |
| *Louder* | Of those whose level could be measured, how often they were louder than usual |
| *Came in on them* | How often somebody else started while they were speaking |

In the transcript, the line somebody came in with begins with a mark, "while Ada spoke". Clicking it
shows Ada's words a few seconds either side, the first words of whoever came in, who stopped and how
soon, and their level; "Play from just before" plays from 2 s before.

## When it is worked out

After anything that changes the transcript or its speakers, between jobs; until then the page shows
the places without levels.

<details><summary>Exactly when</summary>

After a transcription, telling voices apart or reading a screen; after a line is given to somebody
else or its words are corrected; and when the phone sends the session again. It runs on the worker,
between jobs, one meeting at a time, once none of the meeting's own jobs is waiting or running, and
decodes the recording's sound once for the levels. Until then the page works the places out from
the transcript without levels, says the levels are still being measured, and asks for them; so it
does too when two voices are given one name. In the mark's view, a bar shows where the other came
in.

</details>

## How well it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/talking-at-once-dark.svg">
  <img src="../figures/talking-at-once-light.svg" alt="Of the places found where somebody starts while somebody else is speaking, 68.7 % are in AMI's own annotations, and 59.4 % of those annotated are found. Who stopped agrees with the reference at 83.6 % of the places found in both, and &quot;louder&quot; is right at 58 % of the places it was said.">
</picture>

On AMI's test meetings about two in three of the places found are in AMI's own annotations, and six
in ten of those annotated are found. The thresholds were chosen on other meetings before these were
scored
([evaluation](../evaluation/talking-at-once.md#talking-at-once)).

## In the files

`audiocool-desktop.json` keeps what was found in each recording, under `talkover`.

<details><summary>The sidecar's <code>talkover</code></summary>

```text
"talkover": {"<recording id>": {"at": 1790000000000, "key": "3f9c0a1b2c3d4e5f", "levels": true,
             "events": [{"s": 61200, "e": 62400, "by": 1001, "over": 1000, "aEnd": 62400, "bEnd": 70100,
                         "outcome": "took", "usualDb": 7.2, "otherDb": -1.5}]}}
```

| Field | What it is |
|---|---|
| `s` | Where B (`by`) started while A (`over`) was speaking |
| `e` | Where the first of them stopped |
| `aEnd`, `bEnd` | Where each stopped |
| `outcome` | `took`, `tried` or `both` |
| `usualDb`, `otherDb` | B's level against B's usual level, and against A's just before; null where it can't be told |
| `levels` | Whether the sound's level was measured |
| `key` | Stands for the speaker turns, the words and the sound the places were found in, with the rules: when any of those changes the places are found again, and what is kept for another key is not used |

The voices are the meeting's, so the names are whatever the voices are called now.

</details>

## See also

- [Who is who](voices.md), [Speaker by speaker](engines.md).
- [Sharing a meeting](sharing.md): what those a meeting is shared with see.
