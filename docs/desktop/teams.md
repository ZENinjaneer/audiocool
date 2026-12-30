# Teams

With sign-in on ([Signing in with a provider](sign-in.md)), people can make teams of their own and
run them from the Teams page; each team has a library of its own for its meetings. This page says
who may do what, how to turn teams on, how a team's library works, and how a meeting is suggested
to go to a team.

## What a team is

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/who-teams-dark.svg">
  <img src="../figures/who-teams-light.svg" alt="Who may do what with a team. Anybody in the users group may make one, unless only admins may. Its members open its meetings, change them, transcribe them again and record into it, and may leave. Its owners also put people on it, move its meetings out, delete them and share them beyond the team; the last owner can't leave. An admin who isn't on it may do what its owners may, but not change its meetings or transcribe them again, and each opening is written down. Only an admin deletes a team, once its library is empty.">
</picture>

Its members work on a team's meetings; its owners also run the team and its library; only an admin
deletes a team. Others reach one of its meetings only where it is shared with them beyond the team.
A team is a group directly under the parent group: `/audiocool-teams/research`. Its owners are the
members of its subgroup `owners` (`/audiocool-teams/research/owners`), so an admin sees and changes
every team in Keycloak's console like any group, and a person's token names their teams as it names
their other groups.

**Making one.** Anybody in the users group may make a team, an admin too only if in the users
group, and is then its first owner (`AUDIOCOOL_TEAMS_CREATORS=admins` keeps that to admins), up to
20 teams each by default (`AUDIOCOOL_TEAMS_MAX_PER_PERSON`; admins any number). Each team keeps
who made it, as an attribute of its group, so handing a team over makes no room for another.

**The Teams page** is the people icon at the end of the top bar. **Make a team** is there where the
server lets you make one; an owner finds people by username or name, or by their whole email
address. A change of who is on a team shows there at once, and counts for sharing from the person's
next token (the proxy renews it every 4 minutes, `--cookie-refresh`).

<details><summary>The rules in full: names, members, deleting a team, and Keycloak</summary>

- **Names.** 1 to 64 characters, with a letter or a digit, and no `/`, `~`, `\` or characters that
  don't print. Two teams can't have the same name, compared under Unicode's compatibility forms
  and case folding: "Research", "RESEARCH" and "ｒｅｓｅａｒｃｈ" are one name. Its spaces are run
  together, and it is kept in Unicode's composed form (NFC).
- **Members.** A team's owners, and admins, put people on it, make them owners or not, and take them
  off; a member may leave. Nobody takes off a team's last owner, nor makes them a member only; an
  owner whose login is switched off, or who is no longer directly in the users group, doesn't count.
- **Who can be put on.** Only logins switched on and directly in the users group: any other id is
  "no such login" (404), so the answer tells nobody which other logins the realm has.
- **Deleting one.** Only an admin deletes a team, and only once its library has no meetings. What
  was shared with it goes with it, and is dropped again before a team of that name is made, so a
  new team never has an old one's meetings.
- **Agents.** Its members' agents read its meetings, as they read meetings shared with their
  owner, and change nothing in them ([Connect an agent (MCP)](agents.md)).
- The account menu and Settings › You say which teams you are in, with a link to the Teams page.
  Each team says how many are in it and whether you own it; opened, it lists its people, its owners
  first. An email address is never found by a part of one, and never shown; Enter adds the one
  person found, and nobody where more than one is. What the server refuses is said under it in the
  server's own words. A team that your sign-in doesn't name yet counts for sharing from your next
  sign-in. An admin sees every team, under "Other teams on this server", and can delete one. Where
  the server doesn't manage teams, the page lists the groups the sign-in service names you in.
- Sharing goes by the groups in a person's token, which Keycloak writes afresh each time the proxy
  renews it, so for what is shared with a team a change counts at the person's first request after
  that. For a request let in by an agent token, the server asks Keycloak for its owner's groups and
  keeps the answer for a minute at most.
- The server decides every change from what Keycloak has at that moment, never from the request or
  from what the person's token remembers: whether the person asking owns the team or is an admin (in
  the admins group, signed in through the browser), whether the person they add is in the users
  group, and whether the group named is a team at all. A group that isn't directly under the parent
  is no team (404), and nothing is done to it. So the server changes only groups under the parent:
  the teams, their `owners` groups and, when somebody is taken off a team, any group under that team
  they were in. The changes to one team are made one at a time, so two owners leaving at once leave
  one.
- A request let in by an agent token counts as in no group where Keycloak gives no answer
  (Keycloak not answering, or a login it hasn't, has switched off or hasn't directly in the users
  group). Keycloak is waited on in at most four threads for the teams' routes, and in at most four
  of the server's for agents' groups (another agent's request meanwhile counts as in no group).

</details>

## Turn teams on

A team is a Keycloak group, which the server changes through Keycloak's admin API as a client of
its own with a service account (the client-credentials grant). Give the server these, beside the
`AUDIOCOOL_OIDC_*` ones (the names are examples; [settings.md](settings.md) has them all):

| Variable | Needed | Example | What it is |
|---|---|---|---|
| `AUDIOCOOL_TEAMS_CLIENT_ID` | yes | `audiocool-teams` | the server's client at Keycloak: confidential, with a service account |
| `AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE` | yes | `/etc/audiocool/teams/client-secret` | a file holding its secret, read again each time the server signs in (a new secret is taken up without a restart) |
| `AUDIOCOOL_TEAMS_PARENT_GROUP` | | `/audiocool-teams` (the default) | the group teams are made under, as its full path; never the users or admins group, nor one above or under them |
| `AUDIOCOOL_TEAMS_CREATORS` | | `users` (the default) or `admins` | who may make a team |
| `AUDIOCOOL_TEAMS_MAX_PER_PERSON` | | `20` (the default) | the most teams one person makes, 1 to 10000; admins make any number |
| `AUDIOCOOL_TEAMS_KEYCLOAK_URL` | | `https://keycloak.sso.svc:8443` | Keycloak's address before `/realms`, where the server reaches it (inside a cluster, say); unless given, the issuer's |

- As with sign-in, teams are on as soon as any of these names is in the environment. Then a needed
  one that is missing, a name that isn't one of these, or a value that makes no sense (teams
  without sign-in among them) stops the server before it starts (`Can't keep teams: ...`).
- The realm is the issuer's, which has to be a Keycloak realm's (`.../realms/NAME`).
- What the client may do at Keycloak, and why, is in [keycloak.md](../deploy/keycloak.md). As it
  starts, the server warns in its log of each group outside the parent that carries a role and that
  the teams client may change; deny the client each one.

<details><summary>How the server calls Keycloak</summary>

Over HTTPS, or plain HTTP with `AUDIOCOOL_OIDC_INSECURE_HTTP`, with no redirect followed and 10
seconds for each call. When it can't be reached, the Teams page says so (503) and the log says why;
once it can't be reached it isn't asked again for five seconds. The log never has the client's
secret or its token. A slow Keycloak holds up teams only: it is waited on in threads of its own,
never in the server's (`desktop/audiocool_desktop/teams.py`).

</details>

## Team libraries

<picture><source media="(prefers-color-scheme: dark)" srcset="../../desktop/docs/screenshots/team-library-dark.png"><img src="../../desktop/docs/screenshots/team-library-light.png" alt="The Library's research tab: the team's three meetings, each with who added it"></picture>

Each team has a library of its own: a meeting moved into a team, or recorded or uploaded straight
into it, is the team's, not the person's who put it there. In the Library it is a tab of its own
(`#/library/team/<the team's id>`), its meetings by date, each with who put it there ("added by Ada
Lovelace"). A team's meeting opens at `#/shared/<the team's key>/<id>`, with a line under its date
("research's · in the team's library · you can edit it · added by Ada Lovelace, Dec 21, 2026").

- It is nobody's: no pairing code or agent token is the team's own, so no phone reaches it; its
  members' agents read it, as they read what is shared with them, and change nothing. Its jobs run
  against the team's own voice library, which is empty, so nobody there says who said a line, takes
  a suggested name or has "Remember this voice".
- Everybody on the team (by the groups their token names) may do what the figure above gives a
  member. While a meeting is being recorded into a team, only the person recording it and the
  admins reach it.
- A team is deleted only once its library has no meetings ("the team's library has 2 meetings: move
  them out or delete them first"), and not while a meeting is being put into it (409, "try again
  shortly"); meanwhile nothing is put into a team that is being deleted (409, "that team is being
  deleted just now").

<details><summary>Where a team's library is kept, and a team that is gone</summary>

It isn't among the admins' list of people (it is listed apart). An admin who isn't on the team
opens its meetings as any meeting, written down for the team's members. A team that is gone reaches
nobody, and a team made again under its name is another team, which reaches nothing of the old
library. A team deleted in the app takes its library, empty, with it.

The library is a space like a person's, keyed by the issuer and the team's group id at Keycloak
(`<settings folder>/spaces/t<32 hex>/` and `<library>/spaces/t<32 hex>/`), so a team renamed keeps
it. It is made the first time a meeting goes into it (a refused request makes none), and opened with
the others when the server starts. The team is found by its id, at its path as Keycloak has it now
(asked at most once a minute, and where Keycloak can't be asked, as its library last knew it).

The empty library of a team that has gone at Keycloak itself (deleted in its console, say) goes
when the server starts and whenever an admin lists the libraries; one that still has meetings stays,
listed for the admins with its team's `path` null, for them to move its meetings out.

</details>

### Moving a meeting into or out of a team

Your own meetings go into a team you are on; a team's go into another team, or into your own
Library, by its owners and the admins (an admin may move into any team).

1. In the Library, tick the meetings (**Select**) and choose **Move to…**: your own into one of your
   teams, a team's into another of your teams or into **My Library**. Or, on a meeting's page,
   **Move to a team…** (its owner) or, in a team's library, **Move…** (its owners and admins).
2. The bar says what was moved and, for each it refused, why. A meeting moved opens at its new
   address, and a page left open on it in the team's library says that it isn't there any more.

- A meeting moved keeps what is in it, its shares (but one with the person whose Library it goes
  into), the admins' openings of it and its finished jobs.
- It isn't moved while it is being recorded, has a job queued or running, or its audio is still
  arriving from the phone ("its audio is still arriving from the phone: move it once it is in"), as
  looked at again at the moment it moves (409).
- Its names are made its own as it moves: nothing of the voice library of the space it leaves goes
  with it.
- `spaces reissue` (a realm renamed: [spaces.md](spaces.md#when-the-issuer-changes)) moves the teams'
  libraries with the people's spaces.

<details><summary>Names, the phone, and a meeting recorded into a team</summary>

- As a meeting moves, a name given stays a name given, a name a voiceprint gave is kept as a given
  name, and what matching against the voice library it leaves found goes. Its voice on the
  microphone is called by whoever recorded it, wherever it goes later (a recording's stream says by
  whom: `recorder`, their space's key); Settings' "Your name" names only what was recorded in that
  person's own space.
- The phone's routes take no team. A meeting the phone sends again after it was moved from your
  Library into a team's is a 404 there, and isn't made again (`PUT /api/v1/sessions/{id}`): your
  space keeps the ids of the meetings moved out of it, the newest 2000, in `moved-away.json`.
- On the Record page, **Where it goes** offers *My Library* or one of your teams' libraries
  (`#/?team=<id>`, from a team's list, chooses that team). A meeting recorded into a team's library
  is the team's from the start and never in your own Library, so **Who can see it** isn't asked,
  nor is the question as it ends, and its page opens at the team's address.
- A meeting recorded or uploaded into a team is named in its first jobs, those its adding queued, by
  the voice library of whoever added it, as if it had been made in their Library and then moved, and
  by nobody's after. Its names are made its own once those jobs are over (or one failed or was
  cancelled), at once where it is added with none (an upload with `transcribe=0`), and before
  anything anybody does with it through the team. Its sidecar keeps who put it in the team and when,
  with `"namesFrom": "<their space's key>"` beside them until its names are its own:

  ```json
  "team": {"addedBy": {"subject": "<sub>", "username": "ada", "name": "Ada Lovelace"}, "addedAt": 1790000000000}
  ```

  A meeting imported from a zip keeps nothing of such a record, as it keeps nothing of whom it was
  shared with.

</details>

## A team suggested for a meeting

```mermaid
flowchart TD
    A["The names in your meeting, yours left out"] --> B["Matched to the people on your teams"]
    B --> C["Two or more of them on one team?"]
    C -->|no| D["Nothing suggested"]
    C -->|yes| E["The team with the most of them"]
    E --> F["Move to it, or Not this one"]
```

With teams on, a meeting in your own Library is suggested to go to one of your teams, by the people
named in it. Its page says so above its transcript, "4 of the 5 people named are on research", with
**Move to research** and **Not this one**; its row in the Library says "Suggested: research"; and
the Library's select mode has **Move to suggested teams**, which moves each meeting ticked into the
team suggested for it (one with none stays where it is, and the bar says so). Nothing moves until
you say so.

- **Who is counted.** The names its voices go by now, each person once, never who spoke how much;
  you count for nobody. A name fits somebody on a team by their first and last name, their first
  name, or their username; a last name alone, or a name with an initial in it, fits nobody (the
  full rule: `desktop/audiocool_desktop/suggest.py`).
- **Which team.** Of the teams you are on now, the one with the most of them; of teams with as
  many, the one with fewer people on it, and then by name.
- **Where.** Only a meeting's owner is suggested anything, in their own Library and in the browser:
  not in a team's library, for a meeting shared with somebody, to an admin, nor for a meeting that
  couldn't be moved just then. Agents and the phone are told nothing of it.
- **Not this one** keeps that team from being suggested for that meeting again, whatever its names
  become later; another team may be suggested instead, and **Move to a team…** moves it anywhere
  still. A meeting moved out of a team's library into a person's has that team turned down for it
  the same way.

<details><summary>The rest of the rule, and where it is kept</summary>

- The names are those given by a person, the phone's, or a machine's, the first 100 names of a
  meeting at most. Nothing of the meeting's figures comes with a suggestion, which is why its owner
  is shown it though the figures are for the admins alone. Your names are your name in Settings,
  the name and username you sign in with, and any name that fits your own at Keycloak.
- Names are compared under Unicode's compatibility forms, case and accents aside, a remark in
  brackets left out ("Ada Lovelace (Guest)"), apostrophes dropped and any other mark that is no
  letter or digit read as space, its words in any order. "Lovelace, Ada", as a meeting app may show
  it, fits; so do a first given name and last name (a middle name left out), a first name's first
  word alone ("Ada"), and an address by its part before the @. A name that fits several people on a
  team counts once, and so do two names that fit only one of them. A login switched off is nobody
  to match.
- Only the teams Keycloak has you in that your token names too count. A meeting being recorded,
  with a job queued or running, or with its audio still arriving from the phone, whose names may
  still change, is suggested nothing.
- The teams turned down are kept in the meeting's sidecar (the latest 200), and `session.json`
  doesn't change; a meeting imported from a zip brings none of it:

  ```json
  "teamSuggestion": {"declined": [{"team": "<the team's group id>", "at": 1790000000000},
                                  {"team": "<id>", "at": 1790000100000, "movedOut": true}]}
  ```

- The people on your teams are asked of Keycloak in threads of their own, at most four at once, and
  kept for a minute (each team's people for everybody on it; read again at once when somebody is put
  on a team or taken off here). The Library's list and a meeting's page as it opens wait for them at
  most a second, and only the first time; until they are known, and while Keycloak can't be asked,
  nothing is suggested.

</details>

## See also

- [Sharing a meeting](sharing.md): roles, sharing beyond the team
- [Letting people sign up](sign-up.md), which needs the teams client
- [Teams and sign-up in Keycloak](../deploy/keycloak.md): what the teams client is given there
- [The web UI: pages and routes](api-web.md#teams): the routes of teams, team libraries, moves and
  suggestions
