# The web UI: pages and routes

This is the reference of AudioCool Desktop's web UI: the address of each page, and the routes under
`/ui/api` that the pages call, by area. Those routes are the pages' own and change with them,
unlike the [phone API](api-phone.md), which is a contract; a program that needs a stable interface
uses that, or an [agent's tools](agents.md).

```mermaid
flowchart TD
    A["A request from a browser"] --> B["Is its sender let in?"]
    B -- "no" --> X["Refused"]
    B -- "yes" --> C["Does it change something?"]
    C -- "yes, without X-AudioCool: 1" --> X
    C -- "no, or with the header" --> D["Is it about a shared meeting?"]
    D -- "no" --> E["The asker's own routes"]
    D -- "yes, as the role allows" --> F["Its owner's routes"]
```

## How it is served

It is served at `http://localhost:8765/` to this computer only (loopback or the PC's own addresses,
with a matching `Host` header, so other sites can't reach it through DNS rebinding). `--remote-ui`
serves it to other machines too, with no login, and sign-in through a provider puts every request
behind the provider's token ([hosting.md](hosting.md#serve-the-web-ui-to-other-machines),
[sign-in.md](sign-in.md)). Requests that change something must carry an `X-AudioCool: 1` header (a
cross-site page can't send it without a CORS preflight, which is never approved); without it the
answer is `403 {"error": "missing X-AudioCool header"}`.

It is plain HTML/CSS/JS in `audiocool_desktop/static`, no build step, no CDN: it works offline,
and works at phone width. It is dark unless chosen otherwise: the button in the top bar switches
between dark, light and the system's setting, and the browser keeps the choice (Keycloak's sign-in
pages in AudioCool's look read it too, where they are at the app's address). Screenshots are in
[desktop/docs/screenshots](../../desktop/docs/screenshots).

## The pages

What each page offers is on the page its name links to.

| Page | Address |
|---|---|
| [Record](recording.md) | `#/` (`#/?team=<id>`: into that team's library); the page it opens on |
| [Library](library.md) | `#/library`; where people sign in, also `#/library/team/<the team's id>`, `#/library/shared?by=team&only=...` and `#/library/by-you` ([sharing.md](sharing.md), [teams.md](teams.md)) |
| [Search](library.md) | `#/search?q=`, or press `/` |
| [Meeting](library.md) | `#/session/<id>`; a search hit adds `?rec=`, `t=` (ms), `note=` or `slide=` |
| [Shared meeting](sharing.md) | `#/shared/<space>/<id>`, a team's at `#/shared/<the team's key>/<id>` ([teams.md](teams.md)), whose requests all go to `/ui/api/shared/<space>/<id>/...` ([Sharing](#sharing)); any other address under `#/shared/` (one with `..` in it, say) is no page and asks for nothing |
| [Import](library.md#import) | `#/import` (`?team=<id>`) |
| [Pair](run.md) | `#/pair`; not there with pairing off |
| [Jobs](library.md) | `#/jobs` |
| [Teams](teams.md) | `#/teams`, where people sign in |
| [Settings](settings.md) | `#/settings` (You), `#/settings/<section>` for the others: `transcription`, `voices`, `summaries`, `phone` (`agents` with pairing off), `people`, `about` |

## The routes

Errors are `{"error": "<message>"}`: 400 for bad input, 403 for what the asker may not do, 404 for
what isn't there (any other path under `/ui/` too), 409 where the meeting changed meanwhile, 503
where something it needs can't be had just now. `…` below is `/ui/api/sessions/{id}`.

### The app and the library

The page itself, what it is told on loading, the list, the search and importing.

<details><summary>Its routes</summary>

| Route | Sends | Answers or does |
|---|---|---|
| `GET /` | | the page |
| `GET /static/...` | | the page's own files (`audiocool_desktop/static`) |
| `GET /ui/api/info` | | what the page needs: `app`, `version`, `apiVersion`, `name`, `library`, `models` (with their download `status`), `defaultModel`, `cuda`, `gpu`, `gpuHold`, `port`, `activeJobs`, `streams`, `speakerModel`, `liveModel`, `liveDevice`, `remoteUi`, `https`, `pairing`, `yourName`, `recorderLabel`, `signedIn` |
| `GET /ui/api/sessions` | | `{"sessions", "library"}`, newest first, each as the list shows it; signed in, each with `shares` ([Sharing](#sharing)) and `teamSuggestion` ([Teams](#teams)) |
| `GET /ui/api/search` | `?q=&limit=` (1–2000, 300) | the search of every session; signed in, of the meetings shared with the asker and their teams' too, such a hit with `shared` (`space`, `role`, `via`, `owner`, and `team`) |
| `POST /ui/api/import/path` | `{"path", "transcribe"}` | imports a backup folder, a zip of one, or an audio or video file on this computer; 403 where people sign in |
| `POST /ui/api/import/media` | raw bytes, `?name=` | as `POST /api/v1/imports`; signed in, also `?team=` and `?sharing=` |
| `POST /ui/api/import/zip` | raw bytes | a zip of a backup folder, or of sessions' folders (only what a session needs is unpacked); signed in, also `?team=` and `?sharing=` |
| `GET /healthz`, `GET /readyz` | without a token | only where people sign in: the cluster's probes ([hosting.md](hosting.md)), `{"ok": true}`; `/readyz` is a 503 while tokens can't be checked |

</details>

### A meeting

A meeting's page: the meeting, its title, its lines, its transcription, its files, its export and
its recap. Who is who and the slides have their own areas below.

<details><summary>Its routes</summary>

| Route | Sends | Answers or does |
|---|---|---|
| `GET …` | | the session as its page has it: `session`, `summary`, `jobs`, `folder`, `speakers`, `corrected`, `voiceNames`, `who` ([below](#who-is-who-in-a-meeting)), `recap`, `limitations`, `photos`, `slides` ([below](#slides)); `statistics` and `talkover` for those shown the figures; signed in, `access`, `adminOpens`, `addedBy`, `addedAt` ([Sharing](#sharing)), `teamSuggestion` ([Teams](#teams)) |
| `PATCH …` | `{"title"}` | renames it; the session |
| `DELETE …` | | deletes it: `{"deleted": "<id>"}` |
| `GET …/search` | `?q=&limit=` | the search of this session alone |
| `PATCH …/recordings/{rid}/transcript/{index}` | `{"text", "s"}` | corrects a line's words (`s`, its start, if given) → `{"segment"}`; 409 if the transcript has changed |
| `POST …/transcribe` | `{"model", "recordingIds", "hear"}` or nothing | transcribes again, as the phone's call does; `hear` (`both`, `meeting` or `mic`) for a recording with the microphone beside the meeting's sound → `{"jobs"}` |
| `GET …/audio/{rid}` | | the recording's audio |
| `GET …/photo/{name}` | | a note's photo |
| `GET …/export.{ext}` | `md`, `txt` or `srt`; `?recording=`, `?download=0` | the export (`download=0`: shown, not saved) |
| `POST …/recap` | | has the recap written (again) → `{"jobs"}`; 400 with the reason ([recap.md](recap.md)) |
| `PUT …/recap/actions/{action}` | `{"done": true}` or `false` | marks an action item → the session |

</details>

### Who is who in a meeting

Naming a meeting's voices, saying who said a line, and reading its screen
([voices.md](voices.md)).

<details><summary>Its routes</summary>

| Route | Sends | Answers or does |
|---|---|---|
| `GET …` | | the session with `who`: voices, names, suggestions, rooms, screens. `who.tellVoices`: `{"possible", "done", "automatic", "recordings": {"<id>": {"possible", "done", "why"}}}`; `who.keptFrom`: how many voiceprints and samples were made from it |
| `PUT …/voices/{voice}` | `{"name", "remember"}` | names a voice (`{"name": "Ada Lovelace"}`; `"remember": true` adds it to the voice library) → the session |
| `DELETE …/voices/{voice}` | | takes back the name given here → the session |
| `POST …/voices/{voice}/suggestion` | `{"name", "accept", "remember"}` | takes (`"accept": true`) or turns down (`false`) a machine's suggested name → the session |
| `PUT …/recordings/{rid}/speakers` | `{"lines", "s", "e"}` and `"voice"`, `"person"`, `"name"` or `"new": true`; or `"back": true` | who said those lines, or gives them back ([voices.md](voices.md#who-said-a-line)) → the session; 409 if its lines have changed |
| `POST …/who` | | reads the screen afresh and matches the voices again ("Read the screen again", shown where the screen's copy is kept) → `{"jobs"}` |
| `POST …/speakers` | | has the model that tells voices apart run (again, where it has run) → `{"jobs"}`; 400 with the reason where it can't. It needs the audio and a desktop transcript by a model that doesn't tell speakers apart: a phone-only transcript is transcribed here first; Pandemonium's or the hybrid's has its own speakers |
| `GET …/screen/{rid}/frame` | `?t=` (ms), `box=x0,y0,x1,y1`, `w=` (16–4096) | the kept picture at that moment, or a box of it, `w` pixels wide, as a JPEG |
| `DELETE …/screen/{rid}` | | deletes the picture kept of a recording (what was read from it stays) |

Reading a screen, telling voices apart and matching voices are jobs in the transcriptions' queue
(the Jobs page and the session page). The phone is told of transcriptions only.

</details>

### The voice library

The people the voice library knows, their voiceprints and samples, and their pictures
([voices.md](voices.md#the-voice-library)).

<details><summary>Its routes</summary>

| Route | Sends | Answers or does |
|---|---|---|
| `GET /ui/api/people` | | the voice library's people: `{"people", "enabled", "model", "minSeconds", "sampleSeconds"}` |
| `PATCH /ui/api/people/{pid}` | `{"name"}`, `{"keepPicture": true}` or both | renames a person, or lets a picture of them be kept again |
| `DELETE /ui/api/people/{pid}` | | deletes a person with their prints, samples, clips and picture |
| `GET /ui/api/people/{pid}/picture` | | their picture; the browser is told to ask again each time |
| `DELETE /ui/api/people/{pid}/picture` | | forgets it; none is kept until `keepPicture` allows it |
| `POST /ui/api/people/pictures` | | goes once through every session for pictures, newest first: `{"kept", "people", "sessions", "skipped"}`; 409 while another call is at it |
| `DELETE /ui/api/people/{pid}/prints/{print}` | | deletes one print or sample, and its clip |
| `DELETE /ui/api/people/{pid}/profiles/{profile}` | | forgets one way their voice is known, every print and sample of it |
| `GET /ui/api/people/{pid}/prints/{print}/clip` | `?part=N` for a part's | the speech it is made of (AAC in MP4); never kept by the browser |
| `GET /ui/api/people/{pid}/meetings` | | the other meetings their voice is named in (by you or the voice library) that none of their prints and samples come from, with the voice's seconds there |
| `GET /ui/api/people/{pid}/meetings/{sid}/voices/{voice}/sound` | | what keeping that voice would keep, cut then (one at a time), kept nowhere |
| `POST /ui/api/people/{pid}/meetings/{sid}/voices/{voice}` | `{"replace": "<id>"}` or nothing | Keep this too: remembers that voice for the person; with `replace`, Keep this instead: that print or sample is then deleted |

</details>

### Slides

The slides found in a recording's picture ([slides.md](slides.md)).

<details><summary>Its routes</summary>

| Route | Sends | Answers or does |
|---|---|---|
| `GET …` | | has them as `slides`, by recording, once they have been looked for: `{"at", "items": [{"id", "t", "end", "url", "thumb", "width", "height", "again", "text"}]}`, with `items` empty where none were found and without a slide whose picture isn't there |
| `POST …/slides` | `?recording=` | finds the slides (again) → `{"jobs"}`; 400 where no picture is kept |
| `GET …/slides/{rid}/{name}` | `?w=` | a slide's picture as a JPEG; with `?w=320`, one 320 pixels wide for the scrubber (the decoder reduces it as it reads it, and the last few hundred are kept in memory) |

`?w=` does the same for a moment of the screen, `GET …/screen/{rid}/frame?t=&box=&w=`.

</details>

### Settings, summaries, pairing and agents

The settings, the summary model's download, the Pair page's code and letting agents in.

<details><summary>Its routes</summary>

| Route | Sends | Answers or does |
|---|---|---|
| `GET`, `PUT /ui/api/settings` | any of `name`, `defaultModel`, `liveModel`, `voiceLibrary`, `keepScreen`, `autoTellVoices`, `autoRecap`, `yourName`, `library`; signed in, `glossary` (4,000 characters at most) | the settings; signed in, `name` and `liveModel` are an admin's to change, and `library` is refused |
| `GET /ui/api/summaries` | | the summary model's status ([recap.md](recap.md)) |
| `POST /ui/api/summaries/download`, `/cancel`; `DELETE /ui/api/summaries` | | fetches, stops fetching or deletes it; signed in, an admin's |
| `GET /ui/api/pair`, `POST /ui/api/pair/reset` | | `{"token", "urls", "codes", "port", "name"}`, after a new code for `reset`; 403 with pairing off |
| `GET /ui/api/agents` | | `{"token", "path", "certificate", "tools"}` |
| `POST`, `DELETE /ui/api/agents/token` | | lets agents in with a new token; lets none in |
| `GET /ui/api/agents/certificate` | | the server's own certificate, where it made one |

</details>

### Recording and jobs

The Record page's stream, and the Jobs page.

<details><summary>Its routes, and the capture report</summary>

| Route | Sends | Answers or does |
|---|---|---|
| `/ui/api/streams...` | | the phone API's [streams](api-phone.md#streams-a-recording-sent-as-it-is-made) routes; signed in, `POST` also takes `sharing` and `team`, and the answers say the meeting's `space` |
| `POST /ui/api/streams/{id}/capture` | the Record page's report (below) | `{"capture": …}`, the report kept |
| `GET /ui/api/jobs` | | the last 300 jobs, each with `sessionTitle`, `recordingNumber`, `recordingCount` and `modelName` |
| `DELETE /ui/api/jobs/{jid}` | | cancels a queued or running job → `{"cancelled"}` |
| `DELETE …/jobs/{jid}` | | the same for a job of that session |

The capture report, which the phone API has no route for, is
`{"how": "track", "recordingMs": 61200, "lostMs": 0, "filledMs": 0, "worstMinuteMs": 0, "gaps": 0, "places": []}`:
what the Record page measured of how much of the sound reached it, all of it so far. In order: how
it read the sound (`track` or `graph`), how long it has been recording (pauses left out; the time
the microphone was muted is in it, as its silence is in the recording), how much of that is
missing, how much of that it put back as silence, the most that went missing within any one minute
(a page from before it measured that leaves it out, taken as 0), how many times it saw sound go
missing, and where it put the silence (`[[ms into the recording, ms long], …]`, 200 at most). It is
kept in the sidecar with the stream's record (`capture`); a report covering less time than the one
kept came late and is let go. The session page's recordings carry `delivery`, what that and the
server's own check (the time recorded against the sound that arrived) make of it.

</details>

### Sharing

Only on a server people sign in to ([sharing.md](sharing.md)). A refusal is `{"error": "..."}`.
A shared meeting's routes are its owner's, under `/ui/api/shared/{space}/{id}`, as far as the
asker's role reaches.

<details><summary>Its routes, a shared meeting's, and what a meeting's answer says</summary>

| Route | Who | What |
|---|---|---|
| `GET /ui/api/shared` | anybody | the meetings shared with you, newest first: `{"sessions": [{"space", "id", "title", "startedAt", "durationMs", "owner": {"username", "name"}, "role", "via", "sharedBy"}]}`. `via` is `"person"`, or the path of the group it is shared with; `sharedBy` is `{"username", "name"}` of whoever made the share that lets you in, null where that can't be said. A team's meeting shared with you beyond the team has `"team": {"id", "name", "path"}` too; your teams' own meetings are in `/ui/api/team-libraries` ([Teams](#teams)). |
| `GET /ui/api/sessions` | anybody | each of your meetings also has `"shares"`, whom it is shared with, as `GET /ui/api/sessions/{id}/sharing` gives them |
| `GET` and `PUT /ui/api/sessions/{id}/sharing` | its owner, admins (through the shared routes) | `{"shares": [...]}`, all of them at once, as the sidecar keeps them; the server fills in `by`, `at` and a group's `name` |
| `POST /ui/api/streams`, `POST /ui/api/import/media`, `/ui/api/import/zip` | anybody | take the shares for the new meeting: `"sharing"` in the stream's body, in the same shape; `?sharing=`, URL-encoded, on the imports. A file imported before keeps the meeting it made then, as it is. `"sharing"` with a `"sessionId"` (a recording into a meeting that is there) is refused: `PUT .../sharing` changes that. |
| `POST /ui/api/sharing` | whoever manages each meeting | one share added to many meetings, or taken away: `{"meetings": [{"space", "id"}, ...], "add": {"kind", "subject" \| "path", "role"}}` or `"remove": {"kind", "subject" \| "path"}` (1 to 500 meetings; `space` may be left out for your own). Each is one you manage (your own, a team's you own, any for an admin), checked as `PUT .../sharing` checks it, its other shares left as they are; `add` of somebody it is shared with already sets their role. The answer is `{"results": [{"space", "id", "ok": true, "changed", "shares"} \| {"space", "id", "ok": false, "status", "error"}]}`, one for each meeting in the order asked. |
| `GET /ui/api/search` | anybody | finds in the meetings shared with you and your teams' meetings too, each hit of one marked `"shared": {"space", "role", "via", "owner"}` (and `"team"` for a team's) beside its own `sessionId` |
| `GET /ui/api/sessions/{id}/search?q=` | its owner | searches one meeting (without sign-in too) |

**A shared meeting's routes** are `/ui/api/shared/{space}/{id}` followed by what follows
`/ui/api/sessions/{id}` on its owner's routes, answered from its owner's space. A route your role
doesn't reach is refused (403), and anything else is not found:

| Role | Routes after `/ui/api/shared/{space}/{id}` |
|---|---|
| viewer | the meeting (`GET`), `/audio/{rid}`, `/photo/{name}`, `/slides/{rid}/{name}`, `/screen/{rid}/frame`, `/export.{ext}`, `/search?q=` |
| editor, besides | `PATCH` (its title), `PATCH /recordings/{rid}/transcript/{index}`, `PUT` and `DELETE /voices/{voice}` (`DELETE` only for a name given through a share), `PUT /recap/actions/{action}`, `POST /recap` and `/slides` |
| owner and admins, besides | `DELETE`, and `GET` and `PUT /sharing` (for a team's meeting, its owners and admins) |
| owner alone | `PUT /recordings/{rid}/speakers`, `POST /voices/{voice}/suggestion`; and `POST /transcribe`, `/speakers` and `/who`, and `DELETE /jobs/{jid}`, which in a team's meeting its members have too |

**A meeting's answer says what you may do with it:** `"access": {"role", "owner": {"username",
"name"}, "via", "space", "mayEdit", "mayManage"}`, where `role` is `owner`, `editor`, `viewer`,
`member` (of the team whose library it is in) or `admin`; a meeting in a team's library has
`"team": {"id", "name", "path"}` there too. Its owner (in a team's library, the team's members) is
also given `adminOpens`, and signed in it has `addedBy` and `addedAt` (who put it in a team's
library, and when; null in a person's). Anybody else's answer has nothing that is its owner's alone:

- no `folder`, and nothing of the owner's voice library: `who.library` is empty, `who.people`
  holds this meeting's names, a voice's `person` is null, `who.voiceLibrary` is false, a voice's
  `suggestions` are empty and `summary.people.toConfirm` is 0, and of what matching against the
  voice library found only the name it gave (no voiceprint `evidence`, no `why`);
- no recording streaming into it (only an admin opens one that is being recorded);
- its addresses (photos, slides, pictures of the screen) under `/ui/api/shared/{space}/{id}`;
- who spoke how much only for an admin, the owner's answer included.

</details>

### Teams

There only while teams are on (otherwise 404); [teams.md](teams.md) says who may do what. Refusals
are `{"error": "..."}` in plain words.

<details><summary>Its routes</summary>

| Route | Who | |
|---|---|---|
| `GET /ui/api/teams` | anybody | `{teams: [{id, path, name, owner, member, canManage, members}], canCreate, parent}`: their own teams, and every team for an admin |
| `POST /ui/api/teams` `{name}` | the users group, or admins | 201 with the team, as below; 409 when a team of the same name is there; 403 past the asker's teams |
| `GET /ui/api/teams/{id}` | its members and owners, admins | `{id, path, name, owner, member, canManage, members: [{id, username, name, owner}], owners: [{id, username, name}]}`; anybody else gets 404 |
| `POST /ui/api/teams/{id}/members` `{user, owner}` | its owners, admins | puts the login `user` (its id) on the team, an owner or not (`owner` left out: as they are); 404 "no such login" for any id that isn't a login switched on and directly in the users group |
| `DELETE /ui/api/teams/{id}/members/{user}` | its owners, admins, the member themselves | 200 with the team, or 204 when the asker can no longer see it (they left); 409 for the last owner |
| `DELETE /ui/api/teams/{id}` | admins | 204; 409 while the team's library has meetings ("the team's library has 2 meetings: move them out or delete them first") |
| `GET /ui/api/logins?q=` | anybody | `{people: [{id, username, name}]}`: up to 20 enabled logins directly in the users group whose username or name has `q` in it, or whose email address is `q` (for teams and for sharing with a person; `id` is the person's `sub`) |
| `GET /ui/api/team-libraries` | anybody | the teams you are on, each with its meetings: `{"teams": [{"id", "name", "path", "space", "owner", "mayManage", "sessions"}], "partial"}`. `space` is null for a team whose library has no meeting yet. Each meeting is as `/ui/api/sessions` lists one, with `space`, `addedBy`, `addedAt`, `access`, and `shares` (its shares beyond the team, for those who may manage it; else null); it opens at `/ui/api/shared/{space}/{id}`, as a shared meeting does. `partial`: Keycloak couldn't be asked which teams you are on, so the libraries listed are those your token's groups name. |
| `POST /ui/api/move` | see [teams.md](teams.md#moving-a-meeting-into-or-out-of-a-team) | `{"meetings": [{"space", "id"}, ...], "to": {"team": "<id>"} \| {"library": true}}`, 1 to 500 meetings (`space` may be left out for your own). The answer is `{"to": {"space", "team"}, "results": [{"space", "id", "ok": true, "moved": {"space", "id"}} \| {"space", "id", "ok": false, "status", "error"}]}`, one for each meeting in the order asked; what goes wrong with one (a disk full, say: 500, "it couldn't be moved just now: try again") is its result alone. `to.space` is null where nothing went into a team's library that had none. A team that isn't one, or one you aren't on, is 404 "no such team"; 503 while Keycloak can't be asked which team it is. |
| `DELETE /ui/api/shared/{space}/{id}/jobs/{jid}` | those who may transcribe it again | cancels a queued or running job of a team's meeting (`DELETE /ui/api/sessions/{id}/jobs/{jid}` on your own); 404 for a job that isn't that meeting's |
| `POST /ui/api/streams` `"team": "<id>"`; `POST /ui/api/import/media` and `/ui/api/import/zip` `?team=<id>` | its members, admins | a new meeting made in the team's library; the stream is yours, at your stream routes. `"team"` with `"sessionId"` (a recording into a meeting that is there) is refused. The answers, and each stream of `GET /ui/api/streams`, say which space the meeting is in (`"space"`). `"sharing"` with a team is its owners' and the admins'. |
| `GET /ui/api/sessions`, `GET /ui/api/sessions/{id}` | the owner | each meeting also has `"teamSuggestion": {"team": {"id", "name", "path"}, "named", "onTeam"}` (how many people besides you are named in it, and how many of them are on the team), or null; so do the routes that answer with the meeting. Anybody else's has null. |
| `DELETE /ui/api/sessions/{id}/team-suggestion/{team}` | the owner alone (no route under `/ui/api/shared/` reaches it) | Not this one, for the team of that id ([teams.md](teams.md#a-team-suggested-for-a-meeting)). The answer is `{"teamSuggestion"}`, what is suggested for it now: another team, or null. |

The teams' libraries, as admins see them, are under [Admins](#admins).

</details>

### Admins

The server's admins' own routes, where people sign in
([sharing.md](sharing.md#what-admins-can-do)).

<details><summary>Its routes</summary>

| Route | Who | What |
|---|---|---|
| `GET /ui/api/admin/accounts` | admins | the people's spaces (`key`, `username`, `name`, `createdAt`, `seenAt`, `agents`, `browserAt`, `refusedAt`, `lapsesAt`, `lapsed`), and the teams' libraries apart: `"teams": [{"key", "team": {"id", "name", "path"}, "createdAt", "sessions"}]` (`path` null for a team that has gone; `sessions` a count) |
| `GET /ui/api/admin/accounts/{key}/sessions` | admins | that space's meetings, newest first: `space`, `id`, `startedAt`, `durationMs`; a team library's key is taken too |
| `POST /ui/api/admin/accounts/{key}/pairing` | admins | a new pairing code for that space; 403 where the server pairs no phone |
| `DELETE /ui/api/admin/accounts/{key}/agents` | admins | takes that space's agent token back |

The sign-ups waiting for an admin are under [Sign-up](#sign-up).

</details>

### Sign-up

There only while sign-up is on (otherwise 404; [sign-up.md](sign-up.md)).

<details><summary>Its routes</summary>

A person's id is their `sub`; anybody who isn't a sign-up now gets 404 "nobody who signed up has
that id, or they may use AudioCool already".

| Route | Who | |
|---|---|---|
| `GET /ui/api/admin/signups` | admins | `{waiting: [{id, username, name, email, createdAt}], turnedAway: [{id, username, name, email, createdAt, at, by}]}`: oldest sign-up first, last turned away first |
| `POST /ui/api/admin/signups/{id}/let-in` | admins | the same, and `letIn`, the person let in |
| `POST /ui/api/admin/signups/{id}/turn-away` | admins | the same as `GET` |

</details>

## See also

- [Phone API](api-phone.md): the contract.
- [Connect an agent (MCP)](agents.md): agents over MCP.
- [Record a meeting in the browser](recording.md), [The library](library.md),
  [Sharing a meeting](sharing.md), [Teams](teams.md), [Settings reference](settings.md): what the
  pages offer.
