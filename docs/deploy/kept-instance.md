# A kind instance people keep

By default the kind cluster ([Try AudioCool on one machine with kind](kind.md)) is a test harness.
`AUDIOCOOL_KIND_KEEP=/a/folder`, given when the cluster is made, makes it an instance people keep,
for a team on one machine.

```mermaid
flowchart TD
  K["Kept folder: the data"] --> U["up.sh"]
  S["State folder: the secrets"] --> U
  U --> C["The instance"]
  C --> D["down.sh"]
  D -.->|"both folders stay"| U
```

The instance is its two folders: the kept folder holds the library, the settings, the models and
Keycloak's data (every login), and the state folder its secrets. `up.sh` with the same two makes
the same instance again, with the GPUs it is given then.

> [!IMPORTANT]
> **The state folder is part of the instance:** keep the two together, and back them up together.

## How it differs from a test cluster

| | Test cluster | Kept instance |
|---|---|---|
| Keycloak | development mode, its data in its pod | production mode, its data on the `keycloak/` volume |
| The realm | imported at each start: later logins and changed passwords go | imported only into a new database: changes stay |
| Volumes | the local-path provisioner's: a cluster made again starts empty | folders in the kept folder, the same in a cluster made again |
| Logins | `logins.json`, or `AUDIOCOOL_KIND_LOGINS` | no logins file, no known password: `login.sh add` |
| `down.sh` | deletes the state folder's files | leaves the folder and the state folder |

The kept Keycloak runs one pod at a time, with plain HTTP inside the cluster, and its file database
(`dev-file`, H2) serves one Keycloak. A later change to `realm.json` reaches only a new database.

## Steps

1. **Make it**, naming both folders:

   ```sh
   export AUDIOCOOL_KIND_KEEP=/big/disk/audiocool-keep AUDIOCOOL_KIND_STATE=~/audiocool-state
   deploy/kind/up.sh --gpu ...    # the same arguments as ever
   ```

2. **Give each person a login**, with a one-time password in a file that you hand over your own
   way. At their first sign-in Keycloak has them set a password of their own and give their name
   and email.

   ```sh
   deploy/kind/login.sh add kim --admin  # a login, with a one-time password in a file
   deploy/kind/login.sh list             # every login: its id (subject), on or off, admin
   ```

3. **Switch the checks' people off** once `check.sh` and `check-copy-in.sh` are done (and on for
   the next checks):

   ```sh
   deploy/kind/login.sh off ada grace mallory    # the checks' people, once the checks are done
   ```

## The folder

It (mode 700) holds `library/`, `settings/`, `models/` and `keycloak/`, and the issuer
(`issuer`) and cluster (`cluster-name`) it was made for: each person's space is keyed by the issuer
and their subject.

<details><summary>Its volumes, and what up.sh refuses</summary>

The folders are mounted in the node at `/audiocool-kept`, each a retained PersistentVolume
`audiocool-kept-<name>` bound to a claim that `up.sh` makes and gives the chart (`existingClaim`),
each made only where it isn't there.

| Folder | Claim | Asks for | Owner, mode |
|---|---|---|---|
| `library/` | `audiocool/audiocool-kept-library` | 200Gi | 10001:10001, 0750 |
| `settings/` | `audiocool/audiocool-kept-settings` | 1Gi | 10001:10001, 0750 |
| `models/` | `audiocool/audiocool-kept-models` | 200Gi | 10001:10001, 0750 |
| `keycloak/` | `keycloak/keycloak-data` | 1Gi | 1000:0, 0700 |

The owners are the pods' users, the account's subordinate ids. `up.sh` refuses:

- a path that isn't absolute, of letters, digits and `._-/`, or one inside
  `AUDIOCOOL_KIND_NODE_DATA`;
- the folder under another issuer (another Keycloak port or realm) or for another cluster (one made
  before the realm was renamed `audiocool`, when it was `demo`, is [renamed](#renaming-the-realm)
  first);
- another folder than the node's own, or one for a cluster made without (a node's mounts can't be
  changed; a run that names none takes the node's own);
- a folder that has been a cluster's when the state folder lacks its `client-secret`,
  `cookie-secret`, `keycloak-admin` or the three passwords.

</details>

## Logins and passwords

`deploy/kind/login.sh` works as Keycloak's administrator, through Keycloak's published port (on a
test cluster, what it does lasts until Keycloak's pod starts again).

| Command | What it does |
|---|---|
| `login.sh add NAME [--admin] [--out FILE]` | a login in the users group (and the admins' with `--admin`), with a one-time password in a new file only its owner can read (`$STATE/logins/NAME.password`, or `FILE`): never an argument, never printed |
| `login.sh reset NAME [--out FILE]` | a new one-time password |
| `login.sh off NAME...`, `login.sh on NAME...` | switches logins off (they can't sign in; their sessions at Keycloak end) and on |
| `login.sh list` | each login's username, id (its subject), on or off, admin, locked out; who signed up and isn't let in |
| `login.sh unlock NAME...` | lets a locked-out login in again at once |
| `login.sh domains [add\|remove\|set D...]` | the domains that may sign up, said or changed at once; none: nobody can |
| `login.sh guard`, `remember`, `signup [--domains D,...]`, `look`, `teams` | what `up.sh` sets ([below](#what-upsh-sets-in-the-realm)) |
| `login.sh rename --from OLD` | renames the realm called OLD to this realm's name (`rename-realm.sh` runs it) |

A login switched off keeps its space; its phone's pairing code and agent token lapse in time
(`app.tokensLapseDays`), or at once where an admin resets them. With no mail server, emails are not
verified (`--insecure-oidc-allow-unverified-email`): an email a person gives is only their word.

## What up.sh sets in the realm

Remember me, sign-up, AudioCool's look, the guard against wrong passwords and the teams: `up.sh`
sets them through Keycloak's admin API on every run, so that an older database has them too.

<details><summary>Every setting</summary>

| Setting | Where | What |
|---|---|---|
| Remember me (`login.sh remember`) | both | ticked, a sign-in lasts through 12 hours away and a week at most; unticked, as Keycloak's defaults have it, through 30 minutes with no AudioCool page open (or the computer asleep) and 10 hours at most |
| Sign-up (`login.sh signup`; [Teams and sign-up in Keycloak](keycloak.md)) | both | at `audiocool.test` on a test cluster; on a kept instance at its own domains, none at first, until `login.sh domains add DOMAIN` names one (`AUDIOCOOL_KIND_SIGNUP_DOMAINS=a,b` puts others in their place on a run); `login.sh domains` changes them while it runs, and AudioCool needn't start again. Who signs up waits until an admin lets them in, in Settings, *People* |
| AudioCool's look (`login.sh look`; [The way in](access.md)) | both | the login theme and display name; `up.sh` mounts a ConfigMap of `deploy/keycloak/themes/audiocool` in Keycloak's themes folder, and a changed theme, and only a changed one, starts Keycloak again (a kept instance's sign-ins outlive that) |
| Wrong passwords (`login.sh guard`) | kept | Keycloak's brute-force detection, at its default thresholds and only ever for a while: a login whose password is got wrong again and again (30 times, or faster than once a second) is refused, its right password too, with the same "Invalid username or password", until the wait has passed (a minute at first, growing to 15 minutes at most); no password policy is set |
| Teams (`login.sh teams`) | kept | the parent group, AudioCool's client for Keycloak's admin API and what its service account may do, as `realm.json` has them |

`login.sh signup --check` checks the domains given without asking Keycloak (`up.sh` runs it before
it makes anything), and `login.sh teams --realm-file FILE` takes the realm from that file
(`$STATE/realm.json`).

</details>

## Renaming the realm

`rename-realm.sh` renames the realm of a kept instance made before the kind realm was renamed
`audiocool` (it was `demo`), and moves every space to the new issuer; [Rename the
realm](operations.md#rename-the-realm) does the same on any cluster. Give it `up.sh`'s arguments:

```sh
deploy/kind/rename-realm.sh --check --gpu ...     # what it would do, changing nothing
deploy/kind/rename-realm.sh --gpu ...             # does it, and ends with up.sh --gpu ...
```

Back up first what it changes: the folder's `settings/` (the spaces' folders, `space.json`,
`jobs.db`), `library/spaces/` (the spaces' folders, each meeting's `audiocool-desktop.json`),
`keycloak/` and `issuer`, and the state folder's `realm.json`. A run stopped part of the way is run
again with the same arguments and goes on.

<details><summary>What it does, in order, and after a failure</summary>

`--check`, with everything running, says the realm's name now and to come, each space's key now and
to come with what is in it (counts only), and whether `up.sh` would take the arguments. Without it,
in order: `up.sh --check`; the move as a dry run in a pod of the server's image (`AUDIOCOOL_IMAGE`,
loaded into the node); the proxy and the server stopped; the realm renamed
(`login.sh rename --from OLD`) and its file in the Secret `keycloak-realm` given the new name;
every space moved; `issuer` written anew; the proxy kept stopped for its cookie refresh; `up.sh`.
Until the realm is renamed a failed run starts the proxy and the server again, and after, they stay
stopped until a run gets to the end (a rename whose answer was lost is asked of Keycloak first).
`login.sh rename --check` says what it would do (`deploy/kind/login.py`).

</details>

## Deleting it

The folder's files belong to the pods' users, so a container of this docker deletes them after
`down.sh`:

```sh
docker run --rm -v /big/disk/audiocool-keep:/k --entrypoint /bin/rm <the node image> \
    -rf /k/library /k/settings /k/models /k/keycloak
rm -r /big/disk/audiocool-keep ~/audiocool-state
```

## See also

- [The kind scripts](kind-reference.md): every script, option and variable
- [Moving a library in, and renaming the realm](operations.md), on any cluster
- The record: [a kept
  instance](../evaluation/deployment.md#an-instance-people-keep-on-a-kind-cluster), [a realm
  renamed](../evaluation/teams.md#a-realm-renamed-on-a-kind-cluster)
