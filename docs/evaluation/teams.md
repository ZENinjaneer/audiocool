# Sign-in, teams and sharing

Signing in, teams and sharing on a server many people use, tested mostly on kind clusters with
Keycloak: who may see and do what, team libraries, the realm, sign-up and the sign-in pages, and
phone pairing turned off. Part of [how AudioCool was tested](../EVALUATION.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/checks-teams-dark.svg">
  <img src="../figures/checks-teams-light.svg" alt="Every check of sign-in, teams and sharing passed in the end. Keycloak's admin API failed 14 of 35 checks before it was mended and passed 23 of 23 after; the others passed, from check.py's 90 checks for teams to check.sh's 197 with phone pairing off and on.">
</picture>

- Every check of sign-in, teams and sharing passed in the end, through the real proxy, Keycloak and
  ingress of a kind cluster: owners, members and admins could do what their roles allow, and nobody
  else ([Teams kept in Keycloak](#teams-kept-in-keycloak-on-a-kind-cluster), [Meetings
  shared](#meetings-shared-on-a-kind-cluster), [Team
  libraries](#team-libraries-moving-meetings-and-bulk-sharing-on-a-kind-cluster)).
- A security review found the kind realm letting any of its logins make, rename and move groups
  through Keycloak's admin API (14 of 35 checks failed); mended, 23 of 23 passed ([Keycloak's admin
  API kept from the realm's
  people](#keycloaks-admin-api-kept-from-the-realms-people-on-a-kind-cluster)).
- On a browser people take turns at, the next person sees nothing of the first one's, and Sign out
  ends the provider's session too, which is why the chart does it by default ([Signing in, through a
  browser](#signing-in-through-a-browser)).
- Renaming the realm carried every person's space across ([A realm
  renamed](#a-realm-renamed-on-a-kind-cluster)), sign-up took addresses at the deployment's domains
  only ([Sign-up](#sign-up-at-a-deployments-domains-on-keycloak-and-a-kind-cluster)), and Keycloak's
  pages took AudioCool's look, light and dark ([Sign-in pages](#sign-in-pages-in-audiocools-look)).

> [!NOTE]
> The kind realm that entries before 21 December call `demo` is `audiocool` since [A realm
> renamed](#a-realm-renamed-on-a-kind-cluster). The sections these entries name in
> `desktop/README.md` and the chart's README are now [teams](../desktop/teams.md),
> [sharing](../desktop/sharing.md) and [teams and sign-up in Keycloak](../deploy/keycloak.md).

## Signing in, through a browser

**In short.** With the fixes and the chart's sign-out, 31 checks passed and none failed: Sign out
ended at the provider's sign-in page, and the next person on the same browser found nothing of the
first one's; with the proxy's own sign-out only, the provider's session outlived it. Data: the JFK
clip, a drawn photo and three invented people, against a stand-in of the proxy and the provider.
Marks: agent-run, 11 December 2026; the stand-in's own tests automated; not agent-checked; not
person-checked.

<details><summary>The full entry</summary>

**Question.** Whether one person's way through a deployment people sign in to holds up in a real
browser that people take turns at: sent to the provider, a password typed, a meeting recorded and
transcribed, a sign-out that ends it, and the next person on the same browser seeing nothing of
the first one's.

**Data.** The JFK clip again and again from Chrome's fake microphone. A photo the check draws,
sent as the first person's phone would send it. Three invented people of the kind harness's test
realm (`deploy/kind/realm.json`): two in the users group, one in neither.

**Method.** `desktop/tools/cluster_check.py --stand-in`, in headless Chrome 159, muted, with one
profile throughout. No cluster could be started on the machine, so it ran against the stand-in
the tool starts itself: this checkout's server with sign-in on and the tests' stand-in engines,
behind a small proxy that plays oauth2-proxy with the chart's switches, and a provider shaped
like Keycloak, whose keys the server fetches over HTTP (the tool's header says what each does).
It ran twice on the code before the stage-1 fixes. The first time Sign out was the proxy's own,
as the chart had it then. The second time the proxy also ended the provider's session, as
oauth2-proxy's `--backend-logout-url` does. Then it ran twice on the code with the fixes (the
page's, the server's and the chart's together). There the stand-in follows the chart as it is
now: the proxy ends the provider's session too, and the server is given the chart's sign-out
address (`AUDIOCOOL_SIGNOUT_URL`, `<public address>/oauth2/sign_out?rd=%2F`) and public address.
The second of those runs had the proxy end only its own session again
(`--stand-in-proxy-sign-out-only`, the chart's `oauth2Proxy.endProviderSession: false`), to see
that the check still catches that. Each run has the same steps the tool takes against a cluster.
`desktop/tests/test_cluster_check.py` checks the stand-in's own rules without a browser.

**Result.** Before the fixes: with the proxy's own sign-out, 29 checks passed and 2 failed; with
the provider's session ended too, 30 passed and 1 failed. With the fixes, as the chart has it, 31
passed and none failed. With the fixes but the proxy's own sign-out only, 29 passed and 2
failed. Every run passed these: the public address sends a
browser to the provider; the page's API answers 401; the first person signs in with a password
and records 26 s. The recording is 26.1 to 26.3 s long, and the stand-in engine's transcript
comes. Their phone sends a meeting with a photo using their own pairing code, and their page
shows the photo. The second person, signed in on the same browser, finds none of the first one's
meetings, job ids, words or pictures: not in the lists, jobs, people, settings or search; by id
every one is 404; their pages show none of it; and the browser's cache gives back neither the
photo nor the recording. The person outside the users group is refused after a correct password.
Before the fixes, the failures were the same in both runs. (a) Going Back after a sign-out
brought back the first person's Settings page from the browser's back/forward cache, with their
name on it. (b) With the proxy's own sign-out only, the provider's session outlived Sign out:
the next visit was signed in again as the first person, without a password. Ending the
provider's session as well mended (b), not (a). With the fixes and the chart's sign-out, Sign
out ended at the provider's sign-in page, Back showed that page and nothing of the first
person's, and the provider asked for the password again. With the fixes but the proxy's own
sign-out only, (b) came back, and with it a failure of the Back step: the browser had been
signed in again as the first person, so the page Back showed was theirs, and rightly so for
whoever is signed in. That run is why the chart ends the provider's session by default.

**Caveats.** The stand-in imitates oauth2-proxy and Keycloak; it doesn't run them. So this shows
how the page, the server's sign-in and its spaces behave through a browser's redirects and
cookies, and nothing about the real proxy, provider, ingress, chart, image or network. The
transcript is the stand-in engine's. Each run was made once. The same tool has since run
against a real cluster, with the real proxy, provider and ingress and a real model
([The chart, on a kind cluster](deployment.md#the-chart-on-a-kind-cluster)).

**Marks.** Agent-run, 11 December 2026, the runs with the fixes by the agent that merged them.
`test_cluster_check.py` is automated (six tests). The browser check is not part of the suite.
Not agent-checked, not person-checked.

</details>

## Teams kept in Keycloak, on a kind cluster

**In short.** Through the whole stack, owners and admins did what teams allow and everybody else was
refused, and Keycloak refused the teams client the realm's other groups (`check.py`'s 90 checks
passed); `login.py teams` gave an older realm what `realm.json` has. Data: the test realm's three
invented people and a throwaway realm. Marks: agent-run, 18 December 2026; not agent-checked; not
person-checked.

<details><summary>The full entry</summary>

**Question.** Whether teams (the chart's `teams.*`: Keycloak groups under `/audiocool-teams`, run
from inside AudioCool through Keycloak's admin API) do through the whole stack what
`desktop/README.md`'s "Teams" says, with the teams client holding no role and only the
fine-grained admin permissions the chart README's "Teams" gives it: what owners and admins may
do, what everybody else may not, and what Keycloak itself refuses that client; and whether
`login.sh teams` gives a realm made before teams what `realm.json` has.

**Data.** The test realm's three invented people (ada, an admin; grace, a user; mallory, neither)
and its group outside the parent, `other-team`; two logins made up for a throwaway realm. No
recording.

**Method.** On 18 December 2026, on the kind cluster made by `deploy/kind/up.sh` with the cpu
image built from this change's working tree (on commit `8287607`, not yet committed), with
Keycloak 26.8.2.

- `deploy/kind/check.sh`. Its `check.py` goes through teams by the browser's API, through
  oauth2-proxy and the ingress, as ada, grace and mallory, and asks Keycloak's admin API with the
  teams client's own token for what Keycloak must refuse it. In the server's pod it asks
  `teams.current_groups`, with the server's own settings, for each of the three and for an id
  Keycloak hasn't.
- `login.py teams`, twice, on a throwaway realm in the same Keycloak, made as a kept instance's
  realm from before teams would be: the users and admins groups, another group, two logins, no
  admin permissions. Then that realm's teams client's token was tried on what it may and may not
  do, and the realm was deleted (a script not in the repository).

**Result.**

- `check.sh` passed on its last run (`check.py`'s 90 checks, then the rest, 0 failed), and
  `check.py`'s part on the run before it too. Ada
  made a team (201); the login search found grace and not mallory; grace, put on it, had it on
  her Teams page, and her next token named it. Grace, no owner, was refused changing anybody
  (403). Ada, its only owner, could be neither taken off nor made a member only (409); she made
  grace an owner, grace made ada a member only, and grace, then the last owner, was refused
  leaving (409). Mallory got 403 from each teams route tried (the page's, the login search, making
  a team, putting somebody on one) and could not be put on a team (400). The users group, the
  admins group, the parent and `other-team` were no team to AudioCool, even for an admin (404).
  Keycloak refused the teams client's own token (403) putting grace in the admins, users, parent
  or `other-team` group, taking ada out of the admins group, putting mallory on the team, and
  making a group under the users group. Grace, an owner, could not delete the team (403); ada,
  an admin, did (204, then 404). `current_groups` gave ada her two groups and grace hers, and
  mallory and the unknown id none.
- Runs before those failed, each in the checks' own code: a list compared before it was sorted;
  a shell pattern that needed a space between two names; one `check.sh` cut short, its script
  edited while it ran; and the first check of `current_groups`, which looked the people up by
  name: Keycloak refuses that client a search of the realm's logins (403), so the check now
  takes their ids from `realm.json`.
- The throwaway realm: the first run of `login.py teams` turned on the admin permissions and made
  the parent group, the client and 8 policies and permissions, and left out the one on
  `other-team`, which that realm hasn't; the second made nothing and set 9 again as they were. The
  client's token then read the parent (200), made a team and its `owners` group (201, 201), put a
  login on the team and took it off (204, 204), read the users group's members and a login's
  groups (200, 200), and deleted the team (204). It was refused (403) putting a login in the admins
  group, taking one out of the admins or the users group, putting one in the parent itself,
  renaming the users group and making a group under it. Its service account had the realm's
  default roles only.
- After a security review's fixes to `teams.py` later that day, `check.sh` passed to the end with
  the image built from the fixed tree, on each of its runs (see [Keycloak's admin API kept from the
  realm's people, on a kind cluster](#keycloaks-admin-api-kept-from-the-realms-people-on-a-kind-cluster)
  for how many). Mallory, not in the users group, could not be put on a team, and grace, who tried,
  was told only that there is no such login (404; before the fixes, 400, with mallory's username). The
  login search found nobody by a part of an address (`@audiocool.test`) and grace by her whole
  address with a capital letter. Grace was refused a team of the team's name in capitals and in
  Unicode's fullwidth letters (409, the same name). The team's group, read with the teams client's
  token, kept ada's id as who made it and a 64-character key of its name.

**What was not measured.** A kept instance itself: the team instance's realm was not touched.
A Keycloak other than 26.8.2. A server of more than one process (the chart runs one), which the
lock on one team's changes would not cover. Many teams or members (the paging has unit tests
only). How soon a change reaches a token, as a time. The Teams pages on this cluster. The
throwaway realm's steps were run once.

**Marks.** Agent-run, 18 December 2026, by the agent that wrote the change; the throwaway realm's
script is not in the repository. Not agent-checked. Not person-checked.

</details>

## Meetings shared, on a kind cluster

**In short.** A shared meeting reached its viewers, editors and a team's members with what their
roles allow, and nobody else (`check.py`'s 133 checks passed); an agent token saw a team's share
after 40 to 60 s, the server keeping Keycloak's answer for a minute. Data: the JFK clip imported as
two meetings, and the realm's invented people. Marks: agent-run, 18 December 2026; not
agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** Whether a meeting its owner shares does through the whole stack what
`desktop/README.md`'s "Sharing a meeting" says: for a person it is shared with as a viewer and as
an editor; for a team it is shared with, by that person's token and by their agent token, which
names no groups; for somebody it isn't shared with; and for an admin who opens a meeting that
isn't theirs.

**Data.** The JFK clip (public domain), imported as a meeting of ada's and as one of grace's. The
test realm's three invented people, and a team the check makes.

**Method.** On 18 December 2026, on the kind cluster made by `deploy/kind/up.sh` from the merged
change (the server's sharing, its pages and teams, in the lead's integration tree on commit
`8287607`, not yet committed), with the cpu image built from that tree and Keycloak 26.8.2.
`deploy/kind/check.sh`, whose `check.py` goes through sharing (`shared()`) as ada, grace and
mallory: by their browsers' API through oauth2-proxy and the ingress, by command-line tokens,
and by grace's agent token at `/mcp`. It deletes what it makes.

**Result.**

- `check.sh` passed to the end on the first two runs (`check.py`'s 133 checks each, then the
  rest, 0 failed). The check was changed twice after: its agent asks for the meeting by a word of
  its title, as the agents' list gives 20 meetings at a time and earlier runs' meetings stay;
  and the teams check leaves alone the teams of others under the parent, after a check of the
  pages from a browser on another machine, running at the same time, put grace on a team of its
  own and that check failed on it (the third run: 1 of 133). With both changes it passed to the
  end twice more (133 checks each, 0 failed); its wait for the agent was then made 90 s, from 75.
- The server transcribed the import on the CPU. Before it was shared, grace neither listed nor
  opened it (404). Shared with her by name as a viewer: she listed it among the meetings shared
  with her (ada's, by name), read it and its words with nothing in the answer that is its
  owner's alone (no folder, no `adminOpens`), had its sound, and her search found its words,
  marked as shared with her. Changing its title, deleting it, and reading or changing whom it is
  shared with were refused (403), and it wasn't in her own space (404). As an editor she changed
  its title, which ada's meeting then had; deleting it and changing whom it is shared with were
  refused (403). Mallory's token got 403 for the list of shared meetings, the meeting, its sound
  and the search, and her browser 403 for the meeting.
- Shared with the team instead, by a token of ada's that named the team: grace's own token that
  named it listed the meeting, shared through the team, read it, and couldn't change it (403).
  Her agent token listed and opened it after 40 s and 55 s on the first two runs and 60 s on the
  last two: the server had an answer of Keycloak's about her groups from the run's earlier
  checks of her agent, seconds before, which it keeps for a minute (its log has the times).
- Taken back: grace got 404 for it and no longer listed it, and her agent no longer had it.
- Ada, an admin, found grace's meeting in grace's list of meetings, given without its title,
  and opened it as an admin, her answer without `adminOpens`; changing its title was refused
  (403); grace's answer for it then named ada in its `adminOpens`.
- The two meetings and the team were deleted each time.

**What was not measured.** The pages of sharing (U's check, from a browser on another machine).
How long somebody taken off a team keeps seeing through their agent what is shared with it (up
to the minute the server keeps an answer of Keycloak's). An editor's other changes (a
transcript's lines, voices, jobs), exports, sharing with the users group, and more than one
server process.

**Marks.** Agent-run, 18 December 2026, by the agent that wrote teams and the check (not the
sharing). Not agent-checked. Not person-checked.

</details>

## Keycloak's admin API kept from the realm's people, on a kind cluster

**In short.** The kind realm let any of its logins make, rename and move groups through Keycloak's
admin API (`guarded()` failed 14 of 35 checks); mended, and `login.py teams` mending an older realm
in place, it passed 23 of 23. Data: the realm's invented people, and logins and groups the check
makes. Marks: agent-run, 18 December 2026, the fault found by an agent's security review; not
agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** A security review of teams found that the kind realm's denies (each a permission
with only the negative user policy that names the teams client's service account) permitted
everybody else: any login of the realm, with a token from the realm's `admin-cli`, could make
groups under the users, admins and `other-team` groups, rename them and move them, and so move the
users group under the admins group. Whether the mended realm (each deny with both user policies,
decided unanimously, and `admin-cli` taking no password) keeps every login but Keycloak's own
administrator from those groups and the parent of teams, whether `login.sh teams` mends a kept
realm made before, and whether `check.py`'s new check (`guarded()`) finds the fault where it is.

**Data.** The test realm's invented people (grace, a user; mallory, neither), a login the check
makes (switched off, no password) and deletes, and groups it makes and deletes. No recording.

**Method.** On 18 December 2026, Keycloak 26.8.2 on the kind cluster.

- Two throwaway realms in that Keycloak, imported through its admin API from `realm.json` as
  `fill-realm.py` fills it (the ids made new): one from the realm before the mending (commit
  `a3b10f5` of the integration tree), one from the mended. On the first, `guarded()`, then
  `login.py teams` twice with the mended `realm.json`, then `guarded()` again; on each, the
  permissions' policies read back, and the teams client's token tried on a team of its own. Both
  realms were deleted (a script not in the repository).
- `deploy/kind/up.sh` from the mended tree (its `realm.json` imported afresh into the realm
  `demo`), with the cpu image of the integration tree's server (`a3b10f5`), then
  `deploy/kind/check.sh`, whose `check.py` runs `guarded()` after the sharing checks. Then the
  same with the images of this tree's own server as the review's other fixes to teams came in:
  three images, four runs of `check.sh` (the last with the image of the tree as handed on, whose
  `teams.py` and `__main__.py` in the pod were the tree's, byte for byte).
- `guarded()`: grace's and mallory's passwords at `admin-cli`; then tokens of theirs from the
  realm's admin console (Keycloak's `security-admin-console` client, which signs in any login of
  the realm: the authorization code flow with PKCE), and an `admin-cli` token where one was given;
  with each, Keycloak's admin API asked for the users group's members, a group under each of the
  users, admins and `other-team` groups and the parent, each one's name set (to its own), each
  moved under another of them, the check's login put in each, the person in the admins group and
  ada out of it. What Keycloak let through was put back by its administrator. Then Keycloak's own
  administrator did each of those (a group made under each, moved and deleted; the name set; the
  login put in and taken out), and the four groups were read back at the top of the realm.

**Result.**

- The realm from before: `guarded()` failed 14 of its 35 checks. `admin-cli` gave grace and
  mallory tokens (200). With those and with their console tokens, a group was made under each of
  the users, admins and `other-team` groups (201), each renamed (204), the users and `other-team`
  groups moved under the admins group (204), and the admins group's move under the users group,
  which was under it by then, failed in Keycloak (500); 20 changes were put back, and the groups
  read back as they were. The parent, and putting a login in a group, were refused them (403).
- `login.py teams` mended that realm in place: its first run set the 10 policies and permissions
  again as the mended `realm.json` has them and switched `admin-cli`'s password grant off, the
  second changed nothing. Read back, each deny had both policies, unanimous: Keycloak's update of
  a permission replaces its policies. `guarded()` then passed 23 of 23: `admin-cli` refused both
  passwords (400); each console token got 403 for all of the above; Keycloak's administrator did
  each (201, 204, 204, 204, 204, 204). The teams client still made a team (201), put grace on it
  (204) and deleted it (204), and was refused (403) grace into the admins group or onto the parent
  and a group under the users group. The realm imported from the mended `realm.json` gave the same,
  23 of 23.
- `check.sh` on the cluster passed to the end on each of its five runs, `guarded()`'s 23 checks
  among them (the last three with 180 checks passed of `check.py`'s and the rest's, none failed).
- Any login of the realm can have a token for the admin API from the admin console, with
  `admin-cli` closed or not: what keeps them out is that no permission permits them.

**What was not measured.** A kept instance's realm (the team instance was not touched; `login.py
teams` was tried on the throwaway realm only). Other ways in to the admin API than these two
clients, and other scopes than those tried (impersonation, a login's own details). A Keycloak
other than 26.8.2. The throwaway realms' script was run twice, its first run's moves not counted
(they lacked the group's name, which Keycloak wants with a move: 400); the cluster's check was run
five times from this tree, on one cluster, and never with the integration tree's merge of every
builder's fixes.

**Marks.** Agent-run, 18 December 2026, by the agent that wrote teams and the mending; the fault
was found and shown by an agent's security review, which also said how to mend it. Not
agent-checked. Not person-checked.

</details>

## What Keycloak's admin API gives the teams client

**In short.** Keycloak 26.8.2 gives the teams client what `teams.py` relies on, but a group's roles
below the top level show only in the search by name, so the server's look at roles searches each
name, and warned of every group that carries one. Data: groups made and deleted in the kind realm.
Marks: agent-run, 18 December 2026; not agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** What Keycloak 26.8.2 answers the teams client for what `teams.py` now relies on: a
team made with attributes, the search of groups by attribute, the roles and access in a group's
representation, and whether a group's members say if they are switched on. And whether the
server's look at roles as it starts (`Teams.audit`) finds the groups it is meant to.

**Data.** Two groups made under the parent and one at the top of the realm, with a realm role
(`offline_access`) and a client's role (the `account` client's `view-applications`), in the kind
cluster's realm `demo`, made and deleted by a script (not in the repository). For the roles of a
group under another, a group at the top with one under it carrying the client's role and one under
that carrying the realm role. For the look at roles: a group at the top carrying `offline_access`,
the same three-deep groups, a group of the same name as the middle one under another top-level
group with no role, and `other-team` (which the realm denies the client) given `offline_access`;
all taken out again. The realm's invented people.

**Method.** On 18 December 2026, Keycloak 26.8.2 on the kind cluster, with the teams client's own
token, and Keycloak's administrator's for comparison; the role groups made and deleted by Keycloak's
administrator. The look at roles was run in the server's pod (its own settings and secret), against
the realm as it is, with the groups above, and after they were taken out: first the version that
read the roles of a group under another from its parent's list of children, then the one that
searches by name.

**Result.**

- A group made with attributes keeps them (`POST .../children` with `attributes`).
- `GET /groups?q=key:value` matches a value whole (a part of one found nothing), and answers with
  each matching group under its ancestors (the parent, its matches as `subGroups`); `first` and
  `max` count the matches (`max=1`: the parent with one of two matches). With
  `briefRepresentation=false` the matches have their attributes and the ancestors don't.
- `GET /groups/{id}/children?search=` is a search by a part of the name, case aside; with
  `exact=true` the whole name, case and all.
- Every group's representation has `access` (view, viewMembers, manageMembers, manage,
  manageMembership) as Keycloak decides it for the asker: for the teams client, manage and
  manageMembership false on the users and admins groups, true on a group nobody denies it.
- For the teams client, a top-level group's roles were in the list of the top level (`GET
  /groups?briefRepresentation=false`) and in the search by name, and not in its own `GET
  /groups/{id}`, nor in its role mappings. A group under another had none in its parent's list of
  children (`GET /groups/{id}/children?briefRepresentation=false`: `realmRoles` and `clientRoles`
  empty, at both depths), and the one under the top-level group none in its own `GET` nor in its
  role mappings (`{}`); it had them in the search of the groups by name (`GET
  /groups?search=readers&briefRepresentation=false`, the match under its ancestors). Keycloak's
  administrator had them in all of these. So the look at roles reads the top level's list and
  searches each name below it (`exact=true`).
- The look at roles that read the children's lists warned of the top-level group only: it missed
  the group under another, as the answers above say it would. The one that searches by name warned
  of the three groups that carry a role (the top-level one, the one under it and the one under
  that), and not of the group of the same name without one, nor of `other-team`. Against the realm
  as it is, and after the groups were taken out, both found nothing, and the server's log at start
  said so (`no group outside /audiocool-teams carries a role that the teams client could give
  anybody`).
- A group's members, in brief, say `enabled`.

**What was not measured.** More than a few groups; more groups of one name than a page of the
search (100), which has a unit test only.

**Marks.** Agent-run, 18 December 2026, by the agent that wrote `teams.py`: the answers once each,
the look at roles once in its first version and twice in the one that searches by name (the
second time in the image of the tree as handed on). Not agent-checked. Not person-checked.

</details>

## A realm renamed, on a kind cluster

**In short.** `rename-realm.sh` carried both people's meetings, voices, settings, codes, tokens and
shares from `demo` to `audiocool` (the check passed 31 of 31 after each of three runs, the undo 21
of 21), with the proxy and the server stopped about 5 minutes. Data: the realm's invented people
with made-up libraries. Marks: agent-run, 21 December 2026; not agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** Each person's space is keyed by the issuer and their subject, and the issuer is the
realm's address, so renaming a realm (the kind realm `demo` became `audiocool`) moves every space
to a new key. Whether `deploy/kind/rename-realm.sh`, and the move it runs (`python -m
audiocool_desktop.spaces reissue`), carry across all that people have on an instance they keep:
their meetings, voice libraries, settings, pairing codes and agent tokens, the meetings they share
and are shared, and an admin's openings written down. Whether a browser that still holds the
proxy's cookie from before ends at the new realm's sign-in form, not at an error or in a loop. And
what Keycloak 26.8.2 keeps of a realm it renames.

**Data.** The test realm's invented people ada (an admin) and grace, and a team made for the check.
For each, a made-up library of one meeting made from the JFK clip (public domain), with an
invented person in its voice library who has a picture and the speech of a print, moved into their
space with `copy-in.sh`. Then, through the server's API: a pairing code and an agent token each,
and a meeting sent with each phone's code (the JFK clip again); ada's copied-in meeting shared with
grace and her phone's with the team; grace's phone's shared with ada as an editor; and ada opening
grace's copied-in meeting as an admin, which is written down on its page. No recording of anybody.

**Method.** On 21 December 2026.

- What Keycloak keeps: a Keycloak 26.8.2 container of its own (`start-dev`, on 127.0.0.1, removed
  afterwards) with `deploy/kind/realm.json` imported as `demo`, renamed through the admin API
  (`PUT /admin/realms/demo` with `{"realm": "audiocool"}`), and read back before and after by a
  script that printed ids and yes or no only. Then it was started again with the old realm file
  still given it to import.
- A kind cluster in kept mode (`AUDIOCOOL_KIND_KEEP`), made by `up.sh` of main at `b691a53` (the
  realm `demo`) with that commit's cpu image, and filled as above. Then, from this change's tree with
  a cpu image built from it: `rename-realm.sh --check`, then `rename-realm.sh`. A check followed,
  going through the sign-in pages as a browser does, standard library only. For each person, with a
  cookie kept from just before the run, it looked at what the page's API answers and where the app
  sends the browser, and signed in there with the person's password. It compared what each sees with
  what they saw before: their meetings and pages, the shares both ways, their people with each
  picture's and clip's SHA-256, settings and teams, the phone's list by the old pairing code and the
  agent's by the old agent token. Last, it asked for the old realm's address.
- The undo, the same steps the other way (the realm renamed back, the move back, `up.sh` of
  `b691a53`), and the same comparison under `demo`, at the old keys. Then the rename twice more. The
  last time, two headless Chromes (muted) were signed in before it: grace's on a blank page holding
  its cookie, and ada's on the app's page, left open through the run.
- The suites: `pytest` of the desktop and of `deploy/tests`, and `helm unittest`. Each new test
  was also run against the code before the change, and the move's tests against seven ways of
  breaking the move (each of its refusals and steps left out in turn).

The scripts of the check, the undo and the browsers are not in the repository.

**Result.**

- Keycloak kept the realm's id, every login's id (so every subject), the groups' ids and paths,
  every client's id and secret, the teams client's service account and permissions, Remember me,
  and the sessions. It changed the issuer (the old realm's discovery answered 404) and the
  addresses of its own clients. A refresh token from before was refused at the new realm (400,
  "Invalid token issuer"). Started again with the old realm file, Keycloak's import failed on the
  file's fixed group ids, which the renamed realm holds, and Keycloak exited. So the script gives
  Keycloak's realm file the new name straight after the rename.
- `--check` changed nothing. It gave both spaces' keys now and to come, each with 2 sessions, 11
  files, 1 person in the voice library with 1 picture and 1 clip, and 1 or 2 shares, and the
  proxy's cookie refresh (240 s).
- Three runs from `demo` to `audiocool`. Each renamed the realm, keeping its id, and moved both
  spaces, each with the same counts after its move as before. The first broke after the move
  (below) and was finished by running it again, in 40 s; the second and third took 5 min 4 s and
  5 min 5 s. The proxy and the server were stopped for about 5 minutes. In the third run that was
  4 min 57 s: the move a few seconds, the wait for the proxy's cookie refresh 248 s, and `up.sh`
  about 40 s.
- After each run the check passed 31 of 31. Each person's old cookie got 401 from the page's API,
  as the proxy cleared it, and not the server's "sign in again". The app sent each person to the
  new realm's sign-in form, where their password signed them in. Each had a new key and the same
  meetings, pages (ada's opening written down on grace's), people, pictures and clips, settings
  and teams. The old pairing codes and agent tokens worked. grace opened ada's two meetings (one
  through the team) and ada opened grace's.
- The undo passed 21 of 21: the same keys as before the first run, and everything as before.
- In Chrome (7 of 7), a minute after the run, ada's page, left open, showed the app's own "You are
  signed out" card with "Sign in again". Reloaded, it was the new realm's sign-in form. grace's
  browser, opening the app with its old cookie, was at the same form. Both signed in with their
  passwords and were in the app.
- Found and mended on the way:
  - The move wrote its words on standard error and its report on standard output, and the two came
    out of `kubectl logs` out of order. Its words are all on standard output now, and the report
    is given only with `--json`.
  - An edit to `rename-realm.sh` by the agent while the script ran broke that run after the move,
    and the instance was left stopped. The next run finished it, as it is meant to. The script is
    now read whole before it starts, which a test checks.
  - The browser check's own connections to Chrome dropped twice in its long wait. That was the
    check's fault: its client reads a page's events only when asked.
- The new tests failed against the code before the change. Each of the seven breakages of the move
  failed one to seven of its ten tests.
- A second agent then read the code of this change, sign-up's and the look's. Two of its findings
  were in this script, and both were put right, each with tests that fail without its fix (four
  and five of them). A rename sent to Keycloak whose answer didn't come back was taken as not made,
  and the proxy and the server were started again under the old issuer, though Keycloak may have
  renamed the realm: Keycloak is now asked first, and they stay stopped unless the realm has its
  old name. And what `up.sh`, the last step, would refuse came out only after the stop and the
  rename: `up.sh --check` now runs what up.sh checks before it makes anything, changing nothing,
  and the script runs it before it stops anything. Neither fix was tried in a rename on a cluster.
- The three changes together, on the test cluster `audiocool-kind` (a cpu image of the whole tree,
  `up.sh`, then `check.sh`). That cluster had run under `demo` before, and the spaces made then
  were still there beside the new ones, with the same usernames, so `check.sh`'s check of an admin
  opening grace's meeting found her old space first (4 checks failed). It now finds hers by the
  meeting she made. With that and the review's fixes, `check.sh` passed 193 checks, none failed.

**What was not measured.**

- A GPU instance.
- More people, more meetings, or jobs in the queue: none moved in these runs, and the move of jobs
  has tests only.
- A site's own Keycloak, and a realm renamed in Keycloak's console.
- Another version of Keycloak than 26.8.2.
- More than one node.
- A real phone: its pairing code was tried through the API only.
- An instance with people's real meetings (none is recorded here).

Each step was run once, but for the rename (three times).

**Marks.** Agent-run, 21 December 2026, by the agent that wrote the change; the review was a second
agent's reading of the code, and the runs after it were made by the agent that merged the three
changes. Not agent-checked. Not person-checked.

</details>

## Sign-up at a deployment's domains, on Keycloak and a kind cluster

**In short.** Keycloak takes sign-ups only at a deployment's domains, without stopping the logins it
has at others, once only the person can change their address; sign-up, waiting, and an admin's Let
in and Turn away passed through the cluster (`signup_check.py`: 37 checks, twice). Data: the kind
realm, and logins made up at invented domains. Marks: agent-run, 21 December 2026; not
agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** How Keycloak 26.8.2 can take sign-ups only from addresses at a deployment's domains
without stopping the logins it has at other domains, or the admin API's changes to them
(`login.sh off` and `on`); what a default group does; what the teams client may do with the
permissions sign-up adds (`deploy/kind/realm.json`); and whether the whole way, sign-up, waiting,
an admin's Let in and Turn away, works through Keycloak, oauth2-proxy and the server.

**Data.** The kind realm and its invented people (ada, grace, mallory), and logins made up for
the runs at the invented domains `audiocool.test`, `example.test`, `example.com` and
`elsewhere.test`, deleted after. No recording.

**Method.** On 21 December 2026: a standalone Keycloak 26.8.2 (development mode, the kind realm
imported) driven through its admin API, its sign-in, sign-up and profile forms over plain HTTP,
and the password grant; its code read where it said why (`javap` of `DefaultAttributes.validate`
and the update-email condition). The teams client's permissions with its own token (the
client-credentials grant). Then the test cluster with the change (`deploy/kind/up.sh`), its
`check.sh`, and `desktop/tools/signup_check.py`: three headless Chrome browsers, two people
signing up and an admin, through the cluster's Keycloak, oauth2-proxy and server.

**Result.**

- A `pattern` validator on the user profile's email alone stopped every login at another domain
  at sign-in (the password grant: `invalid_grant`, "Account is not fully set up"), and refused
  `PUT /users/{id}` with `{"enabled": false}` for one (400, the pattern's message).
- Keycloak skips the check where the address is read-only in that context and unchanged. With the
  email editable by the user only (not admin) and the Update Email action enabled, the logins at
  other domains signed in with nothing asked, `login.sh off` and `on` worked for one (204, 204),
  a login made without an address was asked for one at its first sign-in and refused one at
  another domain, and the sign-up form refused an address at another domain with the pattern's
  message and made nobody. `Pat@AudioCool.TEST` was taken as `pat@audiocool.test`. The form
  carries no `pattern` attribute: the rule is the server's. The cost: an admin can't set or
  change an address through the admin API or the console.
- Email as username (`registrationEmailAsUsername`) made the admin API answer every existing
  login with its address as its username, `GET /users?username=` too.
- A default group got every login made after it: a sign-up, one made through the admin API, and
  the service account of a client made later; none of the logins imported with the realm.
- The teams client, with the permissions added: read the waiting group and its members, put a
  person waiting in the users group and take them out of the waiting group (204, 204; their next
  token named the users group); refused (403) mallory into the users group, a person waiting into
  the admins group, `other-team` or the parent, the waiting group renamed, deleted or given a
  group under it, a login made, a person switched off. It could also take anybody out of the
  users group and put a person waiting on a team (each 204), and, on the cluster, put a person of
  the users group in the waiting group (204, which gives them nothing), each of which the chart
  README says.
- A permission's description of more than 255 characters stopped the cluster's Keycloak as it
  imported the realm ("Value too long for column"); `deploy/tests` now checks realm.json's.
- On the test cluster with the change, `up.sh`'s `login.sh signup` had only the update-email
  action to turn on (the group and the default group came with the realm's import), and
  `signup_check.py` passed twice (37 checks each, 0 failed). The form named `audiocool.test` under
  the address field; an address at `elsewhere.test` was refused with "This AudioCool takes
  addresses at audiocool.test only." and no login was made; at `audiocool.test` the person landed
  on the waiting page (no script, no menu), the page's API answered 403 in the waiting words, and
  Check again left them there. The admin's count said 2, and Settings › People listed both by name
  and address. Let in put the first in the users group and out of the waiting group; Turn away
  left the second in the waiting group, listed as turned away by the admin. Check again then took
  the first into AudioCool as a user and no admin, and showed the second that they had been turned
  away, in words their requests got too; they signed out from that page. `check.sh` passed with
  the change (192 checks, 0 failed): the realm's people's own tokens changed nothing of the
  waiting group (403 each), and Keycloak's administrator changed each thing.
- The review of the three changes (in [A realm renamed, on a kind
  cluster](#a-realm-renamed-on-a-kind-cluster)) found that the chart took
  `--insecure-oidc-allow-unverified-email=false` among `oauth2Proxy.extraArgs` for the flag given,
  so the proxy would have refused every sign-up's address, which nothing verifies. Only the bare
  flag or `=true` counts now, and the chart refuses sign-up with any other value of it (a test of
  the chart says so). With the three changes together on the test cluster, `signup_check.py`
  passed 36 checks, none failed.

**What was not measured.** A mail server (nothing proves an address is the person's, which is why
an admin lets each in); a site's own Keycloak (only the kind realm and a standalone copy of it); a
kept instance's realm (its `login.sh signup` and `domains` are tested against a stand-in for
Keycloak's admin API only); Keycloak versions other than 26.8.2; more than a few sign-ups at once;
how long the admin's count takes to show a new sign-up (the server reads it at most every 30 s;
not timed).

**Marks.** Agent-run, 21 December 2026, by the agent that wrote the change; the scratch scripts of
the standalone runs are not in the repository. The review was a second agent's reading of the
code, and the run after it was made by the agent that merged the three changes. Not agent-checked.
Not person-checked.

</details>

## Sign-in pages in AudioCool's look

**In short.** Keycloak's pages in the `audiocool` theme said AudioCool, named no realm, fetched
nothing from elsewhere and kept the contrast checked (the lowest text ratio 4.52), light and dark,
in development and production mode and on the cluster (503, 185 and 185 checks, none failed); a
sign-in outlived Keycloak's restart. Data: the kind test realm and logins made for the check. Marks:
agent-run, 21 December 2026; not agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** Whether Keycloak's pages on the way in, in the login theme `audiocool`
(`deploy/keycloak/themes/audiocool`), are in the app's name, colours and type, light and dark; can
be read (WCAG AA's contrast, the keyboard's focus shown); name no realm; and fetch nothing from
another address: in Keycloak's development mode and in its production mode (whose theme cache is
on), the theme put in as a folder and as a JAR, and on the kind cluster as `up.sh` gives it to
Keycloak. And whether a sign-in outlives the restart of Keycloak that a changed theme brings.

**Data.** No recording. The kind test realm (`deploy/kind/realm.json`, invented people), with
logins made for the check in a throwaway Keycloak: one with a one-time password, one with that and
neither name nor email, one switched off; and a sign-up with an address the realm turns away
(`example.test`), the realm's rule a stand-in for the one of sign-up's (the email's pattern takes
`audiocool.test` only, with a hint under the field, in the words sign-up's rule gives them).

**Method.** On 21 December 2026, Keycloak 26.8.2 (the kind harness's image) in this account's
rootless docker, on 127.0.0.1:

- (a) `start-dev`, theme caching off, the theme's folder mounted, the realm imported from
  `realm.json` and given the look by `login.py look`, sign-up and the stand-in rule set through
  the admin API;
- (b) `start` (production mode, `--db=dev-file`), the folder in `/opt/keycloak/themes`;
- (c) the same with the JAR of `deploy/keycloak/theme-jar.py` in `/opt/keycloak/providers` (a
  plain start, which built it in);
- (d) the kind test cluster `audiocool-kind`, `deploy/kind/up.sh` from this tree (the server's
  image as it ran), then `deploy/kind/check.sh`.

On each, `desktop/tools/signin_look_check.py` in headless Chrome 159, muted, the browser's cookies
cleared before each page and each page looked at with the system light and dark (Chrome's emulated
`prefers-color-scheme`): sign in; a wrong password; sign up; sign up turned away; the expired page;
a first sign-in (the new password, and the name and email); a login switched off; the sign-out
confirmation; and, on (a)'s last run, the page its Sign out brings. On (b), (c) and (d) only those
that need no sign-up and no logins of the check's own (sign in, a wrong password, the expired page,
the sign-out confirmation); on (d) twice, from the realm's account console and from AudioCool's
address through the proxy. (b) to (d) were run before the last changes to the theme: the ring
below, and the words of the page after signing out. The colours are compared with
`app.css`'s, read there; the contrast is WCAG 2's ratio of the colours as Chrome computed them
(text 4.5:1, a field's edge 3:1). On (b), a password grant for an invented person, Keycloak
restarted, then the refresh token used; and the address Keycloak gives the theme's files read
before and after a restart and in a new container.

**Result.**

- (a) 503 checks passed, none failed, over the 10 pages; (b) and (c) 185 each, none failed; (d) 185
  each way, none failed, and `check.sh` passed every check (`check.py`'s 169, its new one of the
  look among them). Every page said AudioCool in its tab's title and above the form beside the
  app's icon, nothing on any said `demo`, the pages were in the app's colours and its fonts, and
  nothing was fetched from another address and no font at all.
- The ratios of the theme's colours (WCAG 2), light and dark: the text on the form 17.9 and 14.8;
  the muted text 5.5 and 5.9; a link 7.5 and 8.7; an error 5.2 and 7.5; the button's words 5.5
  and 6.4; an error in its notice 4.52 (the lowest of the text's) and 7.2; a field's edge 3.46
  and 3.25 (the app's own edge colour, 1.26 and 1.23, is why the theme has one of its own).
- The keyboard's ring round a field was 3 px of the accent at 22 %, the app's own ring, once its
  transition had ended (on (a)'s last run; (b) to (d) were run with it at 28 %, before it was made
  the app's; read too soon, part of the way, it was 2.7 px at 25 % of the 28), and the Sign in
  button's outline 2 px of the accent, light and dark.
- A sign-in outlived the restart: the refresh after it was answered 200 (Keycloak 26 keeps
  sign-ins in its database). The theme's files are kept by browsers 30 days (`Cache-Control:
  max-age=2592000`) at an address with a part Keycloak makes at each build: the same after a
  plain restart of one container, new in a new container (each of the kind cluster's new pods is
  one).
- On (d), Keycloak's pod started again once, for the theme's mount and `realm.json`'s new sum
  together, and `up.sh` took 41 s.
- With the three changes together on the test cluster (sign-up's rule on, at `audiocool.test`),
  the check took the sign-up page's hint, which names that domain, for the page naming the realm
  (2 checks failed). A domain or an address with the realm's name in it is no longer taken for it
  (a test says so), and the check then passed 282 checks, none failed.
- Then the pages were made dark by default, as the app was: the theme's script chooses from the
  app's theme button's choice, and keycloak.v2's own choice from the system's setting is off. On
  the test cluster with that change (its cpu image, `up.sh`), each page was looked at dark as it
  came, with nothing chosen and the system set to light, and light with light chosen and the
  system set to dark; on the first page the system's setting was chosen too, and the page
  followed it light and then dark. The check passed 308 checks, none failed, on its third run.
  The first two failed one check each on a fault of the check's own, not the pages': the theme's
  script it ran again hadn't been seen to arrive when the page's requests were looked at (the
  check now fetches it at an address of its own and waits for it). `signup_check.py` passed 36 checks and
  `tools/signin_check.py` 70, none failed; its first run had stopped when a click it was given on
  the theme button closed the account menu it was to click Sign out in.

**What was not measured.** The pages with another language chosen (the realm has one). A kept
instance (none with people's real meetings is recorded here; a kept instance's Keycloak is (b) with
its database on a volume). Screen readers, and a browser other than Chrome. The account console's
own pages, which AudioCool doesn't link to. Each run was made once.

**Marks.** Agent-run, 21 December 2026, by the agent that wrote the theme. The pictures of each
page, light and dark, were looked at by that agent. The run with the three changes together, and
the runs of the dark default, were made by the agent that merged them, which looked at the
picture of the sign-in page dark. Not agent-checked. Not person-checked.

</details>

## Team libraries, moving meetings and bulk sharing, on a kind cluster

**In short.** A team's library, moving meetings in and out and sharing many at once passed through
the pages and the whole stack (`sharing_check.py` 153 checks, `check.sh` 193, three runs each); a
review found 9 problems, none letting anybody reach a meeting they shouldn't, all fixed. Data: the
JFK clip and the realm's invented people. Marks: agent-run, 21 and 22 December 2026; agent-checked
by that review; not person-checked.

<details><summary>The full entry</summary>

**Question.** Whether a team's library, moving meetings into and out of one, and sharing many
meetings at once do what `desktop/README.md`'s "Team libraries" and "Sharing a meeting" say,
through the pages and the whole stack: for a team's members and owners, somebody a meeting is
shared with beyond the team, somebody on no team, and an admin; and whether a team's library goes
when the team is deleted.

**Data.** The JFK clip (public domain, `desktop/tests/data/jfk.m4a`), which the check from a
browser on another machine plays into the browser's microphone; the browser's stand-in microphone
for `desktop/tools/sharing_check.py`; the test realm's three invented people and the teams the
checks make.

**Method.** On 21 and 22 December 2026:

- The change's tests (`desktop/tests/test_team_libraries.py`, `test_library_pages.py`,
  `test_sharing_pages.py`), the desktop suite (not slow) and the deploy tests.
- `sharing_check.py`, in a muted headless Chrome, against the server with stand-ins for Keycloak
  and the models; its steps 11 to 22 are new: bulk sharing and taking back, "Shared by you",
  "Shared with you" by person and by team, a move into a team refused while the meeting records,
  another member editing and transcribing again in the team's library, a move back out.
- The kind cluster made by `deploy/kind/up.sh` with the cpu image of the change (before it was
  committed, then at `15f51d7`), Keycloak 26.8.2: `deploy/kind/check.sh`, and rounds of the check
  of the pages from a browser on another machine through the cluster's public address, as the
  realm's people, with new steps: two of ada's meetings shared with grace as viewers in one go and
  taken back in one go; grace's "Shared with you" grouped by person and by team, with the filter;
  ada's "Shared by you"; a meeting moved into ada's team, seen in the team's tab by both, "added
  by" ada, retitled there by grace, refused to mallory; the meeting moved back out; the team
  deleted.
- A review of the whole change by an agent that wrote none of it, which read it end to end and ran
  scratch tests of what it found, before the cluster runs of the fixed change.

**Result.**

- The desktop suite passed at `15f51d7` (1674 tests), and the deploy tests (437). Each of the
  review's findings and of the later fixes has a test that fails without its fix.
- `sharing_check.py` passed 153 checks, none failed, on each of three runs; `check.sh` 193, none
  failed, on each of three runs.
- The review found 9 problems (3 of middling weight, 5 small, 1 note), none letting anybody reach
  a team's meeting they shouldn't. The three: a meeting could be moved while the phone's audio for
  it was still arriving, when the team's copy never got it and the phone's next send made a second
  copy in its mover's Library; the microphone's voice lost its recorder's name after a re-run in a
  team's meeting; an upload into a team was still named by its adder's voice list after its first
  jobs. All nine were fixed before the cluster runs below.
- The first remote runs (one round, then two: 99 and 198 checks, none failed) found a deleted
  team's library left on the server, empty, in the admins' list, and the Library's "Move to…" menu
  running off a window 1280 pixels wide. With both fixed (`15f51d7`), two rounds passed 198
  checks, none failed, each finding the deleted team's library gone with it.

**What was not measured.** An instance with people's real meetings (none is recorded here). The
phone sending a meeting that has been moved, beyond the tests. Many meetings at once (the checks
share and move two). A move while the server restarts, beyond the tests. More than one server
process.

**Marks.** Agent-run, 21 and 22 December 2026: the tests and `sharing_check.py` by the agents that
wrote the change, the cluster runs by the agent that merged it, the remote rounds by an agent that
wrote their new steps and by the agent that merged it. Agent-checked: the review, by an agent that
wrote none of it. Not person-checked.

</details>

## Phone pairing turned off, and the statistics for admins alone, on a kind cluster

**In short.** With pairing off no pairing was offered and the phone's API was refused at the proxy
and the server, with it on everything worked as before, and a meeting's statistics reached the
admins alone (`check.sh`: 197 checks, none failed). Data: the JFK clip and the realm's invented
people. Marks: agent-run, 22 December 2026; not agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** Whether a deployment with phone pairing off (`app.pairing: false`, `up.sh
--no-pairing`) offers no pairing anywhere and refuses the phone's API at the proxy and the server,
while one with it on works as before; and whether a meeting's statistics and the transcript's marks
where people talk at once reach the server's admins alone, through the pages and the API.

**Data.** The JFK clip (public domain, `desktop/tests/data/jfk.m4a`), played into the browser's
microphone by the check from a browser on another machine; the test realm's three invented people,
of whom ada is an admin.

**Method.** On 22 December 2026: the changes' tests (`desktop/tests/test_pairing_off.py`,
`test_pairing_off_pages.py`, `test_figures_for_admins.py`, `test_figures_page.py`,
`deploy/tests/test_kind_pairing.py`, the chart's `pairing_test.yaml`), the desktop suite (not
slow), the deploy tests and the chart's; then the kind cluster made by `deploy/kind/up.sh` with the
cpu image of each change and of both together, with pairing off and then on: `deploy/kind/check.sh`
(with pairing off it checks that the phone's API lets nobody in and that no pairing code is given;
it checks the figures as an admin and as a person who is none), `desktop/tools/sharing_check.py`,
and two rounds of the check of the pages from the other machine, through the cluster's public
address.

**Result.**

- Both changes together: the desktop suite passed (1707 tests), the deploy tests (455) and the
  chart's (226).
- The pairing change alone, pairing off: `check.sh` 194 checks, none failed; `sharing_check.py`
  153; the two remote rounds 202. Pairing on again: `check.sh` 194, none failed.
- Both together, pairing off: `check.sh` 197 checks (three more, of the figures), none failed;
  `sharing_check.py` 153; the two remote rounds 202. Pairing on again: `check.sh` 197, none
  failed.

**What was not measured.** An instance with people's real meetings (none is recorded here). The
phone app itself against a server with pairing off (its answer, a 403 with the server's words, was
read from the app's code, not seen on a phone). Exports other than Markdown and text.

**Marks.** Agent-run, 22 December 2026: the tests by the agents that wrote each change, the cluster
runs and the remote rounds by the agent that merged them. Not agent-checked. Not person-checked.

</details>

## A team suggested by the people named in a meeting

**In short.** The tests (30 of the server, 5 of the page) and `sharing_check.py` (165 checks)
passed; the suggestion was not tried against a real Keycloak, whose test realm can't give one. Data:
names and teams made up for the tests. Marks: agent-run, 22 December 2026; not agent-checked; not
person-checked.

<details><summary>The full entry</summary>

**Question.** Whether a meeting's owner is offered the team most of the people named in it are on,
as `desktop/README.md` says, and nobody else is; and whether moving a meeting from the suggestion
works through the page.

**Data.** Names made up for the tests, and the test people and teams of the stand-in for
Keycloak's admin API that `desktop/tools/sharing_check.py` uses.

**Method.** On 22 December 2026: the change's tests (30 of the server, 5 of the page in Node), the
desktop suite (not slow) and the deploy tests; `sharing_check.py`, whose steps 23 and 24 are new
(the suggestion on the meeting's page and in the Library, Not this one, and a move from it), in a
muted headless Chrome; then the kind cluster made by `deploy/kind/up.sh` with the change's cpu
image: `deploy/kind/check.sh` and two rounds of the check of the pages from a browser on another
machine, which don't reach the suggestion (below) but go through the rest.

**Result.** The desktop suite passed (1746 tests) and the deploy tests (455); `sharing_check.py`
165 checks, none failed; `check.sh` 197, none failed; the two remote rounds 198, none failed.

**What was not measured.** The suggestion against a real Keycloak: the test realm's teams can hold
only two of its people (ada and grace), and a team is suggested only where at least two people
besides the owner are named, so nothing can be suggested there; the members' names it compares
with are those the Teams page shows, through the same client. How often a first name alone
matches the wrong person. An instance with people's real meetings (none is recorded here).

**Marks.** Agent-run, 22 December 2026: the tests and `sharing_check.py` by the agent that wrote
the change, the cluster runs and the remote rounds by the agent that merged it. Not agent-checked.
Not person-checked.

</details>
