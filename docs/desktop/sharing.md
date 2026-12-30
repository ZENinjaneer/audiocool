# Sharing a meeting

On a server people sign in to ([Signing in with a provider](sign-in.md)), a meeting's owner can let
other people and groups open it, as viewers or as editors. This page says who may do what with a
meeting, how to share it, and what the server's admins can do.

## Who can do what

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/who-sharing-dark.svg">
  <img src="../figures/who-sharing-light.svg" alt="Who may do what with a meeting in a person's library. Viewers open, read, export and search it, and their agents read it. Editors also change its title, lines, voices' names and action items. Only its owner transcribes it again, says who said a line and moves it into a team. Its owner and admins delete it and change whom it is shared with. Only admins see who spoke how much, and each opening by an admin is written down for its owner.">
</picture>

A meeting stays its owner's whoever it is shared with: only its owner and an **admin** (a person in
the admins group, signed in through the browser) delete it or change who sees it; a team's roles are
on [Teams](teams.md).

- Somebody it isn't shared with can't tell that it is there: it is answered as a meeting that
  doesn't exist.
- A title is 200 characters at most, and a line's words 5,000. The recap and slides an editor asks
  for are the owner's jobs, queued and shown as theirs.
- **Nothing an editor does changes or uses the owner's voice library.** A name an editor gives a
  voice is the meeting's, shown to everybody who opens it, but it is linked to nobody in the voice
  library and remembers no voice. An editor's **Take back this name** is only on a name given
  through a share, and gives the voice the name it had before; such a name says "Named by somebody
  it is shared with", to its owner too, and the owner's says "Named by its owner" to anybody else.
  Anybody but the owner gets nothing of the owner's voice library and no folder.
- **A meeting being recorded is shared with nobody** until its recording ends: it is in nobody
  else's list, search or agents' tools, and opening it is answered as for one that isn't there.
  Then it is shared as its owner chose. An admin may open it meanwhile.

<details><summary>How a name given through a share is kept</summary>

It is kept apart from the owner's names (`"via": "share"` among the sidecar's given names, with the
name it took the place of in `"was"`), so the pictures the owner's voice library keeps neither
follow it nor are taken away by it; a voice's `"via": "share"` in the meeting's answer marks it.
What matches the voices against the voice library, or rests on its suggestions, is the owner's
alone; in a team's library it runs against the team's own (empty) voice library, so its members
may do it. An editor's field for a voice's name says that a name given there is for this meeting
alone.

</details>

## Share a meeting, or stop sharing it

<picture><source media="(prefers-color-scheme: dark)" srcset="../../desktop/docs/screenshots/sharing-dark.png"><img src="../../desktop/docs/screenshots/sharing-light.png" alt="A meeting's Share panel: the team research can edit it, Katherine Johnson can view it"></picture>

1. On the meeting's page, **Share** (for its owner and for an admin) says how many it is shared
   with. Its panel lists the people and groups with **Can view** or **Can edit** and a way to take
   each off.
2. Add a person, found by name or username among the server's logins (Enter adds the one person
   found, and nobody where more than one is), or click one of your groups, and choose **Can view**
   or **Can edit**.
3. For many meetings at once, tick them in the Library (**Select**) and choose **Share with…** or
   **Stop sharing with…**. The bar says what was done ("research can edit 2 sessions now") and,
   for each it refused, why.

**As a recording starts**, the Record page's **Who can see it** offers *Only me* (as it starts every
time) or one of your groups as viewers or as editors: the teams first, then your other groups, and
the users group last, as "Everyone with a login here" (the admins group isn't offered). It counts
from when the recording ends, and then the page asks once more, "Who can see this meeting?":
**Keep it**, or change it and **Save**. A meeting recorded or imported can be shared as it is made
through the API as well ([api-web.md](api-web.md#sharing)).

- **A person** is shared with by the provider's lasting id for them (`sub`), and **a group** by its
  full path: only one you are in, or, with teams on, a team you own. A group under it counts as in
  it: `/audiocool-teams/research/ml` is in `/audiocool-teams/research`, and
  `/audiocool-teams/research-old` isn't.
- A meeting is shared with 200 people and groups at most.
- A share taken away stops at once, and so does a group the person has left, with their next token.

<details><summary>The rules in full</summary>

- A person's username and name kept with a share are for showing, taken from their space where they
  have one.
- A group must be one the sharer is in as their token names it (`signedIn.groups`,
  [spaces.md](spaces.md)), or a team they own by being in its `owners` group, as the Teams page
  shows it (a share with a group that was there already, made by an admin say, can stay as it is).
  Never the teams' parent group itself, which every team is under. Two groups of one name are told
  apart by the group each is under ("ops (/departments)").
- A share never counts for whoever made it: sharing a meeting with yourself by name is refused (one
  somebody else made with you stays), and an admin who shares one with a group they are in opens it
  as an admin all the same (written down, and with nothing to change).
- What a request may do is worked out at that request, from its own token. A page open on a meeting
  whose share is taken away says so at its next refresh, and shows nothing of it.
- A team that is deleted takes its shares with it, from every meeting, and so does a team made
  under the name of one that is gone: a new team of an old name gets nothing of the old one's.
- Somebody a recording was shared with by name while it was being recorded keeps it, whatever is
  chosen as it ends, and the page names them ("Only me and Grace Hopper").

</details>

<details><summary>Where the shares are kept</summary>

In the meeting's `audiocool-desktop.json`; `session.json` doesn't change:

```json
"sharing": {"shares": [
  {"kind": "person", "subject": "<sub>", "username": "grace", "name": "Grace Hopper",
   "role": "viewer", "by": "<the sharer's sub>", "at": "2026-12-18T18:45:00Z"},
  {"kind": "group", "path": "/audiocool-teams/research", "name": "research",
   "role": "editor", "by": "<sub>", "at": "2026-12-18T18:46:10Z"}]}
```

A meeting imported from a folder or a zip, or copied in with a single-user library, doesn't bring
whom it was shared with, nor who opened it. The server keeps an index of what is shared with whom,
made from the sidecars when it starts and kept as they change; what a request is answered rests on
the meeting's own sidecar as it is at that request.

</details>

### Meetings shared with you

The Library's **Shared with you** tab lists each with whose it is, whether it is shared with you or
with one of your teams (and who shared it, where that isn't its owner), and **Can view** or **Can
edit**: by date, by who shared each (**By person**) or by the way each came (**By team**). **Shared
by you** lists your own shared meetings under each team, group and person. A shared meeting opens at
`#/shared/<space>/<id>`, with a line under its date that says whose it is and what you can do
("Ada Lovelace's · shared with research · you can edit it"). Search finds words in shared meetings
and in your teams' libraries too.

## Agents and the phone

Agents ([agents.md](agents.md)) read the meetings shared with their owner, and those of their
owner's teams, beside the owner's own, and no tool changes one, whatever the share lets its person
do. The phone has its owner's own meetings only. A meeting being recorded reaches nobody's agents
but its owner's until its recording ends.

<details><summary>Which tools, and which groups an agent has</summary>

`list_meetings`, `search` and `list_action_items` give each with the id `<space>/<id>` and
`"shared": {"owner", "role"}`, and `get_meeting` (marked the same way) and `get_transcript` read it.

An agent sees what its owner may see. One that brings a provider's token has that token's groups.
One let in by its owner's agent token brings none: with teams on, the server asks the provider which
groups its owner is in now (an answer at most a minute old), and the agent has what is shared with
those groups too. With teams off, or where the provider can't say (it can't be reached, say), it has
only what is shared with its owner by name.

</details>

## What admins can do

An admin is a person in the admins group (`AUDIOCOOL_OIDC_ADMINS_GROUP`), and only when signed in
through the browser: an admin's phone, agents and scripts do what any person's may (who spoke how
much aside, below), and a pairing code or agent token never carries an admin's rights.

- **Any meeting:** an admin may open, read and delete it and change whom it is shared with, and
  changes nothing in it. An admin who isn't on a team opens its meetings as any meeting.
- **The trail.** Each visit to a meeting that is neither theirs nor shared with them is written
  down, and its owner is shown it (in a team's library, its members): the latest under the date
  ("Opened by an admin: Boss Example, Dec 18, 2026 · 3:12 PM"), and in the Share panel a line for
  each admin and day. Where the opening can't be written down, the admin isn't let in (503).
- **The people.** Settings › People lists the spaces on the server: whose each is, when they were
  last here and last signed in through the browser, and when their code and token lapse
  ([spaces.md](spaces.md#codes-that-lapse)). From there an admin gives a person a new pairing code
  (for a lost phone, where phones pair) or takes their agent token back, never seeing either. The
  admins' routes are on [api-web.md](api-web.md#admins).
- **A person's meetings** are listed for an admin by date and length (**Meetings**), not by title:
  what a meeting is, an admin learns by opening it, which its owner is shown.

<details><summary>How visits are written down</summary>

In the meeting's sidecar, `"adminOpens": [{"subject", "username", "name", "at"}]`, the latest 500.
A page left open asks for its meeting every few seconds; a request half an hour or more after the
admin's last one about it begins a new visit, and so does the server's restart, and two are never
written down within a minute. An admin's change to a meeting that isn't theirs through
`POST /ui/api/sharing` is written down as their opening. Settings › People shows, in words, each
person's `browserAt` (their last browser sign-in), `refusedAt` (when a refused browser sign-in
stopped their code and token, while that stands) and `lapsesAt` (when those lapse, or lapsed,
unless the person signs in again; null with the days rule off), and lists a person's meetings by
`space`, `id`, `startedAt` and `durationMs`.

</details>

### Who spoke how much is for the admins

On a server people sign in to, the figures of how much each person spoke go to its admins alone,
whoever's the meeting is, so that nobody makes a contest of them: the Stats tab, each speaker's
share of the speaking and its bar, the transcript's marks where somebody came in while somebody
else was speaking ([talking-at-once.md](talking-at-once.md)), and how long each tile of a screen was
marked as speaking. Everybody else reads the transcript and the names without the figures. A server
without an admins group shows them to nobody; the single-user app shows them all.

<details><summary>Who counts as an admin for this, and what the answers leave out</summary>

Its owner, its team and those it is shared with read its transcript, its speakers' names and what
its screen says of somebody the recording didn't hear. Somebody is an admin for this as the server
knows them at the time: signed in through the browser, with a script's token that names the admins
group, or by an agent token whose owner is in that group at Keycloak now (with teams on; with teams
off no agent token has the figures). The phone's API has none of them, whoever's phone it is.

A meeting's answer in the web UI's API has no `statistics` or `talkover`, no `speechMs` or
`aloneMs` for its voices, and no `markedMs` or `silentMs` for its screen's tiles or for those the
recording didn't hear (in `who`); its Markdown and plain-text exports have no table of the
speaking, and the agents' `get_meeting` no share of it.

</details>

## See also

- [Teams](teams.md): teams and their libraries
- [Each person's space](spaces.md)
- [The web UI: pages and routes](api-web.md#sharing): the routes of sharing, of shared meetings and
  of the admins' pages
