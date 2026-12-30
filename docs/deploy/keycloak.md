# Teams and sign-up in Keycloak

What to set at Keycloak for the chart's teams (`teams.*`) and sign-up (`signup.*`): the groups, the
teams client and exactly which permissions it is given, for whoever runs Keycloak and the chart.
What people do with them in AudioCool is in [Teams](../desktop/teams.md) and
[Sign-up](../desktop/sign-up.md).

Both need Keycloak (26.8 here) and sign-in; sign-up needs teams and the proxy as well.
`deploy/kind/realm.json` has all of what follows ([Try AudioCool on one machine with
kind](kind.md)).

## Who does what

```mermaid
flowchart TD
  users["Users"] -->|"make teams"| teams["Teams page"]
  owners["Team owners"] -->|"add, remove"| teams
  admins["AudioCool admins"] -->|"let in"| people["Settings, People"]
  teams --> server["Server: teams client"]
  people --> server
  server -->|"admin API"| realm["Keycloak realm"]
  kadmin["Keycloak admin"] -->|"sets up once"| realm
```

AudioCool's admins are the people in `auth.oidc.adminsGroup`; a Keycloak admin is whoever may use
the realm's admin console (perhaps the same people). AudioCool's changes reach Keycloak only
through the server's own client.

<details><summary>Every task, who does it and where</summary>

| Task | Who | Where |
|---|---|---|
| Make the parent group, the teams client and its permissions; the waiting group, registration and the rule on addresses | a Keycloak admin | Keycloak's console, once |
| Make a team | anybody in the users group, who is then its first owner (`teams.creators: users`, at most `teams.maxPerPerson` each, 20), or AudioCool's admins only (`admins`); admins make any number | AudioCool's Teams page |
| Put people on a team, make them owners, take them off | the team's owners, and AudioCool's admins | AudioCool's Teams page |
| See and change every team, its members and its owners | a Keycloak admin, like any group | Keycloak's console |
| Let a person who signed up in, or turn them away | AudioCool's admins | AudioCool's Settings, *People* |
| Be rid of a login | a Keycloak admin | Keycloak's console |
| Change which addresses may sign up | a Keycloak admin | the realm's user profile; it counts at once |

</details>

## How teams are kept

A team is a group at Keycloak directly under `teams.parentGroup` (`/audiocool-teams`), such as
`/audiocool-teams/research`, and its owners are the members of its subgroup `owners`. The server
changes them through Keycloak's admin API, deciding each change from what Keycloak has then, and
changes nothing that isn't under the parent (`desktop/audiocool_desktop/teams.py`).
Sharing goes by the groups in a person's token, which the proxy renews every
`oauth2Proxy.cookieRefresh` (4 minutes), so a change to a team counts within about that long.

<details><summary>What the server checks, and keeps</summary>

Before each change the server checks whether the person asking owns the team or is an admin,
whether the person put on it is switched on and directly in the users group (any other id is "no
such login"), and whether the group named is a team at all. Each team keeps, as attributes of its
group, who made it and its name's key. For a request let in by an agent token, which names no
groups, the server reads the person's groups from Keycloak through the same client. The rest of how
teams behave is in [Teams](../desktop/teams.md).

</details>

## Set up teams at Keycloak

1. **The parent group**, `/audiocool-teams`, made by an admin.
2. **A client for the server alone** (`teams.clientId`, `audiocool-teams`): *Client authentication*
   on, *Service accounts roles* on, every flow off, and the client scope `kc-admin-api` among its
   default scopes (Keycloak 26.8 takes a token on its admin API only for that audience), with
   `basic`. Its secret goes in a Secret (`teams.existingSecret`, under `teams.secretKey`), which the
   server reads each time it signs in, so a new secret needs no restart:

   ```sh
   umask 077; printf %s '<the client secret>' > teams-secret     # (with an editor, to keep it out of the shell's history)
   kubectl -n audiocool create secret generic audiocool-teams --from-file=client-secret=teams-secret
   rm teams-secret
   ```

3. **No role** for its service account, not one of `realm-management`'s. What it may do comes from
   the realm's fine-grained admin permissions, version 2 (*Realm settings*, *Admin permissions* on;
   then *Permissions*), as in [the table below](#the-teams-clients-permissions).
4. **`admin-cli` without *Direct access grants*.** Nothing of AudioCool's signs in at the realm's
   own command-line client, `admin-cli`, which takes any login's password for a token of the admin
   API: turn its *Direct access grants* off (the kind realm has it so, and `login.sh teams` sets it
   in a kept realm). It is a second wall; the first is that no permission permits people.
5. **Set `teams.enabled: true` and `teams.existingSecret`**; the other `teams.*` values are in
   [values.md](values.md#teams-and-sign-up).

## The teams client's permissions

Each permission is of type Groups and decided *Unanimous*. Two user policies name the client's
service account (`service-account-audiocool-teams`): one positive (`AudioCool's teams client`), one
negative (`never AudioCool's teams client`). An allow applies the positive one. **A deny applies
both**: the positive one fails for everybody but the service account, and the negative one for the
service account, so it lets nobody in.

<details><summary>The six permissions</summary>

| | Groups | Scopes | Policies | For |
|---|---|---|---|---|
| allow | the users group | view, view-members, manage-membership-of-members | the client's | the login search reads the users group's members, and only its own people's memberships can change: nobody else can be put on a team |
| allow | the parent | view, view-members, manage | the client's | teams are made under it |
| allow | all groups | view, view-members, manage-membership, manage | the client's | every team is made later, so no permission can name it: seeing the teams, who is on them, changing their members and owners, making each team's `owners` group, an admin's deleting a team; and reading the groups of anybody in one: the asker's before each change, a person's for their agent's requests |
| deny | the users group, the admins group | manage, manage-membership | both | nobody put in or taken out of them, and neither changed |
| deny | the parent | manage-membership | both | nobody put in the parent itself |
| deny | every group that carries a role, and each other that matters | manage, manage-membership | both | the same for it (the kind realm denies `other-team`) |

A specific permission covers only the scopes it names, and its decision comes before the all-groups
one: so a deny names the scopes it takes away, and the others still come from the all-groups
permission.

</details>

With sign-up on, the users group's deny and the waiting group change
([sign-up's permissions](#sign-ups-permissions)).

> [!WARNING]
> **Never give a deny the negative policy alone.** A negative policy permits everybody it doesn't
> name, so such a "deny" gives its scopes to every login of the realm, and any login can use
> Keycloak's admin API (the admin console signs anybody in, and its token is one for the API).
> `deploy/kind/check.py` tries that as two of the test realm's logins.

## Why it is that wide, and what the secret can do

**Keep the client's secret as an admin's password is kept**, and **deny the client every group that
carries a role** (a realm role or any client's) and every other group that matters, as the users and
admins groups are denied: manage and manage-membership, with both policies. As it starts, the server
says in its log which groups outside the parent carry a role and aren't denied
(`Teams: the group ... carries roles (...)`), or that none do.

<details><summary>Why, and what somebody with the secret could do</summary>

Keycloak 26.8's permissions name groups by id, or all of them, and their scopes (view, manage,
manage-membership) don't reach a group's subgroups: with only the parent named, the client makes a
team and then can't see it, list its members, give it an owners group or put anybody on it. Nor can
the server write a permission for each new team, which takes manage-realm. So the third permission
names every group, and the server's own rule keeps the client to the parent: before every change it
looks the group up at Keycloak, and changes only a team (a group directly under the parent), the
team's `owners` group, and, when somebody is taken off a team, any group under that team they were
in.

With the secret, somebody could, at every group that isn't denied:

- put the users group's people in it or take them out, a group that carries a realm role or a
  client's role included, so giving them that role (not `realm-management`'s roles: Keycloak hands
  those on only through an admin who has them);
- rename it, move it or delete it, a group that carries `realm-admin` included; move the parent
  itself; and make new groups at the top of the realm;
- read every group's members, their usernames, names and email addresses with them.

They couldn't make, change or delete a login, set a password, map a role to a group, or put anybody
outside the users group in a group: no permission on users or roles is given. That is still
narrower than `realm-management`'s `manage-users`, which would let the client do all of that to
every login.

The server looks at the realm's groups, at every depth, as it starts (up to 5000). Each of these
was tried with the client's token on Keycloak 26.8.2
([the record](../evaluation/teams.md#what-keycloaks-admin-api-gives-the-teams-client)).

</details>

## How the server reaches Keycloak

At the issuer's address, or at `teams.keycloakUrl` (Keycloak's address before `/realms`: its
Service inside the cluster, say), over https unless `auth.oidc.insecureHttp`; with
`networkPolicy.enabled`, `networkPolicy.egressTo` has to let it there. A Keycloak that is slow or
gone holds up teams only. The chart passes `teams.*` as `AUDIOCOOL_TEAMS_*`
([what it refuses](values.md#what-stops-the-render)).

<details><summary>When Keycloak is slow or gone</summary>

Teams' requests wait on Keycloak in four threads of their own at most, and for five seconds after it
couldn't be reached they are told at once that it doesn't answer. The chart refuses
`AUDIOCOOL_TEAMS_*` in `app.extraEnv`, teams without sign-in or the Secret, a parent group at or
around the users or admins group, and an issuer that isn't a Keycloak realm's unless
`teams.keycloakUrl` is set.

</details>

## Sign-up

With `signup.enabled` (and `teams.enabled`, and the proxy), people sign up on Keycloak's sign-in
page (*Register*) with a username, a password and an address at the deployment's own domains, and
each waits until an admin of AudioCool lets them in. Keycloak sends no mail: the admin, never the
address, lets a person in.

*Let in* puts the person in `auth.oidc.usersGroup` through the teams client and takes them out of
`signup.group`. *Turn away* changes nothing at Keycloak: the server keeps it in its settings folder
(`signups.json`, by the login's id). The waiting page's *Check again* is a new sign-in at the proxy
(`/oauth2/start`), for a token with the person's groups as they are then, so sign-up needs the
proxy. What the person and the admins see is in [Sign-up](../desktop/sign-up.md).

### Set up sign-up at Keycloak

The kind realm has the group, the default group and the permissions, and `deploy/kind/login.sh
signup` sets the rest, in a test cluster's realm and a kept one's alike.

1. **The waiting group** (`signup.group`, `/audiocool-signups`), at the top of the realm, with no
   role, and the realm's **default group** (*Realm settings*, *User registration*, *Default
   groups*): Keycloak puts every login made after that in it. That is each sign-up, and also a
   login an admin makes (take it out again; `login.sh add` does) and the service account of a
   client made later (take it out; the server never counts a `service-account-*` login).
2. *Realm settings*, *Login*: *User registration* on.
3. *Realm settings*, *User profile*, the attribute `email`:
   - a validator **pattern**, with the pattern `^[^@\s]+@(example\.com|example\.org)$` (the
     domains, their dots escaped) and as its error message the words a refused address is shown,
     such as `This AudioCool takes addresses at example.com or example.org only.` (Keycloak lowers
     an address before it checks it);
   - the annotation `inputHelperTextAfter`, such as `Use your address at example.com or
     example.org.`, which the sign-up form shows under the address field (Keycloak puts nothing of
     the pattern in the form itself);
   - *Who can edit*: the user only, not admin.
4. *Authentication*, *Required actions*: *Update Email* enabled (not a default action).

Step 3's *Who can edit* and step 4 let logins at other domains keep their addresses and sign in
as before. **The costs:** an admin can't set or change anybody's address in Keycloak's console (the
person changes their own), and a login made without an address, as `login.sh add` makes them, has
to give one at the deployment's domains at its first sign-in.

<details><summary>Why step 3's <em>Who can edit</em> and step 4</summary>

With the pattern alone, Keycloak 26.8 checks every login's address against it, at sign-in and at
each change through the admin API, so a login at another domain is stopped at sign-in ("Account is
not fully set up") and can't be switched off or on. It skips the check where the address can't be
changed and wasn't: with *Update Email* enabled the profile pages show the address read-only (it
changes only on Update Email's own page, held to the rule), and without admin in *Who can edit* the
admin API can't change it.

</details>

### Sign-up's permissions

The teams client's permissions, changed and added to: the users group's deny keeps only manage, an
allow of manage-membership on it lets *Let in* put people in, and the waiting group gets an allow
and a deny.

<details><summary>The four changes</summary>

| | Groups | Scopes | Policies | For |
|---|---|---|---|---|
| deny | the users group | manage (no longer manage-membership) | both | the group itself is never renamed, moved or deleted |
| allow | the users group | manage-membership | the client's | *Let in* puts a person in it |
| allow | the waiting group | view, view-members, manage-membership, manage-membership-of-members | the client's | the list of who waits; taking somebody let in out of it; and changing the groups of its people, which with the row above is what lets the client put a person waiting in the users group, and nobody else |
| deny | the waiting group | manage | both | the group itself is never renamed, moved or deleted |

</details>

Deny the client every group that carries a role, as for teams.

<details><summary>What the secret can do besides</summary>

Besides what [the section above](#why-it-is-that-wide-and-what-the-secret-can-do) says (each tried
with the client's token on Keycloak 26.8.2): take anybody out of the users group (Keycloak's
manage-membership on a group goes both ways), which shuts them out of AudioCool until an admin puts
them back; put anybody waiting in the users group, as *Let in* does; put anybody waiting in a group
that isn't denied, as it could the users group's people before; and put the users group's people in
the waiting group, which gives them nothing (the server goes by the users group). The server only
ever does the second: *Let in* puts a person waiting in the users group and takes them out of the
waiting group, and only somebody directly in the users group goes on a team.

</details>

### The proxy, and the domains

- A sign-up's address is unverified, which oauth2-proxy turns away by default: with
  `signup.enabled` the chart gives it `--insecure-oidc-allow-unverified-email=true` (unless
  `oauth2Proxy.extraArgs` has it already). Nothing here goes by address: the proxy takes any
  (`--email-domain=*`), and the server checks the groups and keys each space by the subject.
- The domains are Keycloak's alone: changed in the user profile (step 3) they count at once. With
  none, turn *User registration* off. In the kind cluster,
  `deploy/kind/login.sh domains` says them, and `login.sh domains add|remove|set DOMAIN...` changes
  them, registration with them ([kept-instance.md](kept-instance.md#logins-and-passwords)).
- The chart passes `signup.group` as `AUDIOCOOL_SIGNUP_GROUP`
  ([what it refuses](values.md#what-stops-the-render)); the server refuses to start with it and
  without sign-in or the teams client.

## See also

- [Teams kept in Keycloak](../evaluation/teams.md#teams-kept-in-keycloak-on-a-kind-cluster),
  [Keycloak's admin API kept from the realm's people](../evaluation/teams.md#keycloaks-admin-api-kept-from-the-realms-people-on-a-kind-cluster)
  and [Sign-up at a deployment's domains](../evaluation/teams.md#sign-up-at-a-deployments-domains-on-keycloak-and-a-kind-cluster),
  in the record
- [The way in](access.md#sign-in-pages-in-audiocools-look): sign-in and sign-up pages in
  AudioCool's look
- [Moving a library in, and renaming the realm](operations.md#rename-the-realm): a rename keeps the
  teams client's permissions
