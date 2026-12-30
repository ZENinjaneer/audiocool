# Each person's space

On a server people sign in to ([Signing in with a provider](sign-in.md)), everybody has a space of
their own, made at their first sign-in. This page says what is in it, what the server keeps apart,
and how an admin moves a single-user library in.

```mermaid
flowchart TD
    P["A person signs in"] --> S["Their space"]
    S --> M["Their meetings"]
    S --> V["Their voice library"]
    S --> C["Their pairing code and agent token"]
    S --> G["Their settings"]
    H["Meetings shared with them"] --> P
    T["Their teams' libraries"] --> P
```

Nobody else sees anything in a space but a meeting shared with them or one an admin opens
([Sharing a meeting](sharing.md)): anybody else's is answered as a meeting that doesn't exist, on
every route. The voice library holds the voiceprints, the speech they were made of and the pictures, and
voices are matched against the person's own voice library only.

<details><summary>Where a space is kept</summary>

A space is a pair of folders keyed by the issuer and the person's lasting id (`sub`), so the same
id at another provider is somebody else:

```text
<settings folder>/spaces/u<32 hex>/   space.json (whose it is, when last here), config.json,
                                      people.json, people-pictures/, people-clips/
<library>/spaces/u<32 hex>/           the person's session folders, laid out as any library is
```

Each meeting's `audiocool-desktop.json` records its owner (`"owner": {"issuer", "subject"}`), but
the space its folder is in decides whose it is; `session.json` doesn't change.

</details>

## Your account

The person's initials at the very end of the top bar open the account menu: their name and
username, whether they are an admin, the teams they are in (the way to the Teams page), Settings,
and **Sign out**. Escape, a click elsewhere or the keyboard going on past it closes it; the arrow
keys, Home and End go through it.

## The phone and agents

Each person pairs their phone on their own Pair page (unless no phone pairs:
[hosting.md](hosting.md)) with a code of 16 letters (about 79 bits); their agents get a token in
Settings › Phone and agents (or › Agents). Both go in `Authorization: Bearer`, the code on
`/api/...`, the token on `/mcp`; the server tells them from a provider's token (which has dots). A
new one replaces the old at once, and neither ever carries an admin's rights.

### Codes that lapse

A person's code and token stop working once they haven't signed in through the browser for 30 days
(`AUDIOCOOL_TOKENS_LAPSE_DAYS`, `0` for never; for somebody who never has, from when their space
was made), and at once when a browser sign-in of theirs is refused because they are no longer in
the users group (behind oauth2-proxy, only when it has no `--allowed-group`). The next browser
sign-in makes them work again; the owner or an admin can take them back at any time.

<details><summary>The rest of the rule</summary>

- The sign-in that makes them work again has a token issued later than the refused one (not one
  another browser of theirs had before they left, nor one of the same second: a token's time of
  issue is in whole seconds). A script's token neither keeps them from lapsing nor stops them.
- A lapsed one is answered as a wrong one is, and the log says why. Settings and the Pair page say
  in words when they lapse (`signedIn.codesLapseAt`).
- `space.json` keeps the last browser sign-in (`browserAt`, written at most every 10 minutes) and a
  refusal (`refusedAt`, and `refusedIssued`, when the refused token was issued: written at once,
  taken away by the good sign-in that ends it), which admins see
  ([sharing.md](sharing.md#what-admins-can-do)).

</details>

## Settings and models

- **A person's own:** their name (`yourName`), default model, whether their voice library is used,
  whether to keep a video's screen, whether to tell voices apart and write a recap on their own,
  and their glossary ("Names and terms", `glossary` in `/ui/api/settings`, at most 4000
  characters, kept as `"glossary"` in their space's `config.json`). Each person's jobs get their
  own glossary only; the live text gets none.
- **The server's**, which only an admin changes: its name, the live text model and the summary
  model.
- **No server folders.** Nobody changes the library folder from the web UI or imports a file by
  its path on the server, and nobody is told where the server keeps anything, admins included.
- **Models** are the server's. A person chooses among those it has ([models.md](models.md)), and
  a job doesn't download one. An admin's naming one lets the server fetch it where it can (not on
  a models volume), kept through a restart as `modelsAsked` in its `config.json`.
- **Nobody is told what others are doing.**

<details><summary>How folders, models and others' work are kept from view</summary>

- `library` (in `/ui/api/info`, `/ui/api/sessions`, `/ui/api/settings`) and a session's `folder`
  are null, a change of settings naming a library folder is refused, and the server's folders are
  put as "…" in every other answer in JSON (an error's, a failed job's).
- Naming a model the server doesn't have through the API, to transcribe with or as a default, is
  refused. On a models volume, a default that isn't on it gives way to the server's.

Only an admin sees `loaded`, and `running`, `lastSeconds`, `tokensPerSecond` in
`/ui/api/summaries`. Live text says it is ready once the model hears it; the live model in
`/ui/api/info` and a stream's state is the settings' choice; jobs have `device`, `startedAt` and
`finishedAt` null and the same phases beside a recording ("Loading" at the start of every
transcription), and a GPU's failure doesn't say which GPU. A transcript says when it was written
(`transcribedAt`, "wrote the words"), which with the job's `createdAt` tells how long it waited and
ran; speeds can still be timed by watching. The summary model keeps no prompt for the next person
(`cache_prompt` off).

</details>

## Jobs while others record

- **Turns.** One queue for everybody, one job at a time, taken in turns so that one person's
  thirty jobs don't keep another's one waiting (`desktop/audiocool_desktop/jobs.py`).
- **Your own recording.** While you record, your own jobs wait; everybody else's go on beside it,
  on a GPU other than the live text's that has room, else on the processor. Each person may
  stream 2 recordings at once, within the server's 4; a full server doesn't say who else is
  recording.
- **Memory.** Nothing checks free memory first: a server with no GPU needs room for the live
  text's model and the largest a person may choose ([gpus.md](../deploy/gpus.md)).
- **A recap** needs the summary model on a GPU other than the live text's; where none has room
  (one GPU, say), it waits until the recording ends, and so does a model that only runs on a GPU.
  A phone's summary request meanwhile gets 503, "try again shortly" (`/api/v1/reply`).
- Jobs left in the server's own library from before sign-in wait for good, and its unfinished
  streams aren't picked up: that library is nobody's.

<details><summary>How a job makes way for a recording</summary>

- The next job is the oldest of whoever's last job started longest ago, by the order jobs started
  since the server started, not the clock; a recap and slides wait for their owner's other jobs
  only. `ahead` in `/ui/api/jobs` counts the jobs ahead of one that waits, nothing of whose, those
  held for now (somebody recording, or put off) among them.
- While you record, a job of yours already running finishes first, and your live text waits for
  it; others' jobs go on with no GPU too.
- A job beside a recording gets a speech model of its own; on the processor it takes half of
  PyTorch's threads and a second copy of the model in memory. The live text may fall behind (`lagMs`
  in a stream's answer), and catches up with nothing left out.
- A job running when a recording starts goes on where the live text is on the processor (which
  loads another model). Where the live text is on a GPU, the job starts again at once beside the
  recording once the live text has loaded (two minutes at most), keeping its place and start; it
  makes way only once, and a GPU failing meanwhile (out of memory, say) has it start again beside
  the recording rather than fail. Slides and recaps do the same. With one GPU, a job started again
  on the processor stays there to its end.
- A recap sent back to the queue is seen by its owner to go from running to queued, and the phone
  can tell from the 503 that somebody is recording. Reading a
  screen, matching voices and finding slides don't hold up a live text. A job beside a recording
  shows as any running job (its progress stands still while it redoes what it had done).

</details>

## What a browser keeps

A shared browser keeps nothing of anybody's: the page and every answer of `/ui/api/` are sent with
`Cache-Control: no-store`. **Sign out** (the account menu, and the top of Settings) takes
everything the page keeps but the theme, then goes to the sign-out address.

<details><summary>What the page keeps, and what Sign out takes</summary>

`no-store` covers the page (`/`) and pictures, sound, transcripts and exports. What the page keeps
(what is heard of each recording, the notices put away) is under a mark made of `signedIn.key`, and
only that person's is read; when somebody else signs in, the last person's goes and an open page is
loaded again. Sign out takes local and session storage, the Cache API, service workers and
IndexedDB. A page left for another site is loaded again when Back brings it back, and one left open
after its person signed out elsewhere says so and shows nothing of theirs.

</details>

<details><summary>What the page is told: <code>signedIn</code></summary>

`signedIn` in `/ui/api/info` and `/ui/api/settings` (null on the single-user app):

| Field | What it is |
|---|---|
| `username`, `name`, `admin` | who is signed in, and whether as an admin |
| `key` | their space's key: what the page keeps in the browser is kept under a mark made of it |
| `signOutUrl` | where Sign out goes (`AUDIOCOOL_SIGNOUT_URL`) |
| `codesLapseAt` | when their pairing code and agent token lapse, in milliseconds since 1970; null with the days rule off |
| `groups` | their groups as their token names them, `[{"path", "name", "team", "owner", "users", "admins"}]`: those a meeting can be shared with, which are teams and whose owner they are (the teams' settings say; without them, none), and which are the users and admins groups |
| `signUps` | for an admin, with sign-up on: how many wait ([sign-up.md](sign-up.md)) |

</details>

## Moving a single-user library in

A library used without sign-in can become one person's space. It brings the meetings, the voice
library and the person's own settings (the glossary too), each setting only where the space hasn't
one; not the server's pairing code and agent token (pair the phone again, make agents a new token).
Nothing in the source changes.

1. Stop the server.
2. Find the person's `sub`, in their access token or on Keycloak's user page.
3. Copy the library in:

   ```sh
   AUDIOCOOL_OIDC_ISSUER=https://sso.example.com/realms/example \
   python -m audiocool_desktop.spaces copy-in \
       --subject 3f2c... --from-home ~/.config/audiocool-desktop --from-library ~/"AudioCool Library" \
       --home /srv/audiocool/settings --library /srv/audiocool/library
   ```

4. Start the server. It says whether it made the space or found it (somebody has signed in, or it
   ran before).

On a cluster, the chart's Job `copyIn` runs it ([operations.md](../deploy/operations.md)).

<details><summary>What copy-in checks, and its other commands</summary>

- The issuer is the server's, `AUDIOCOOL_OIDC_ISSUER`, or `--issuer`; one that isn't the server's
  is refused, and a trailing slash makes no difference.
- It needs only the folders (no provider, models or network) and writes only the space's two, so
  it can run in a pod that mounts the server's two volumes and a copy of the single-user folders,
  the server scaled down, as the user the server runs as.
- A meeting the space has (same id or folder) is skipped, and the voice library goes only into a
  space whose own is empty, so a second run copies nothing more. A copy stopped half-way leaves a
  hidden folder, which the next run deletes before copying that meeting again.
- With `--username`, a space somebody else has signed in to, or copied in for somebody else, is
  refused with nothing copied (a `sub` given by mistake). A space it makes keeps that username
  (`copiedFor` in its `space.json`), and until somebody has signed in to it, a sign-in as anybody
  else is refused (403, "ask an admin").
- `python -m audiocool_desktop.spaces whose --subject ... --home ...` says whose a space is,
  changing nothing; `python -m audiocool_desktop.spaces key --issuer ... --subject ...` prints its
  folder name. Copying the two folders by hand works too.

</details>

## When the issuer changes

A Keycloak realm renamed keeps every person's `sub` and gives them another issuer
(`.../realms/<new name>`), under which every space would be keyed anew. Move every space of the old
issuer to its key under the new one:

1. Stop the server.
2. See what it would move:

   ```sh
   python -m audiocool_desktop.spaces reissue --dry-run \
       --from https://sso.example.com/realms/example --to https://sso.example.com/realms/renamed \
       --home /srv/audiocool/settings --library /srv/audiocool/library     # what it would move
   ```

3. Move them, the same command without `--dry-run`:

   ```sh
   python -m audiocool_desktop.spaces reissue \
       --from https://sso.example.com/realms/example --to https://sso.example.com/realms/renamed \
       --home /srv/audiocool/settings --library /srv/audiocool/library
   ```

4. Start the server with the new `AUDIOCOOL_OIDC_ISSUER`.

On a cluster, [operations.md](../deploy/operations.md) says how, with the proxy's cookies.

<details><summary>What reissue moves, and when it refuses</summary>

- Each space's folders (the teams' libraries too) are renamed to the new key, and what names the
  issuer or the key is rewritten: `space.json`, each meeting's `audiocool-desktop.json` and the
  job queue's owners. The pairing code, the agent token, the voice library, the shares (which name
  people by `sub` and teams by path) and the admins' openings stay as they are.
- It says what it did, or would do, by keys and counts only (`--json`: as JSON), and checks that
  each space has after the move what it had before. While it runs it keeps a record
  (`spaces/.reissue.json` in the settings folder) and the server won't open the spaces: one stopped
  half-way is run again the same way and finishes; run again once done, it moves nothing.
- It refuses, changing nothing, a move to a key that has a folder already, and a run while the job
  queue's database looks open (`--server-stopped` says the server is stopped all the same).

</details>

## See also

- [Signing in with a provider](sign-in.md): putting the server behind a provider
- [Sharing a meeting](sharing.md), [Teams](teams.md): what reaches a person beyond their space
