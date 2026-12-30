# Moving a library in, and renaming the realm

Two tasks on a running install of the chart: moving one person's library from the single-user app
into their space, and renaming the Keycloak realm without anybody losing their space, for whoever
runs the chart with `kubectl` and `helm`. The commands assume the release `audiocool` in the
namespace `audiocool`, so the server's Deployment is `audiocool` and its claims
`audiocool-settings` and `audiocool-library` ([names](install.md#what-the-chart-makes)).

## Move one person's library in

The copy-in Job, in the server's image, moves one person's library from the single-user app (its
meetings, voice library and own settings) into their space:

```mermaid
sequenceDiagram
  participant You
  participant J as Copy-in Job
  participant S as Server
  You->>J: start it, copy the library in
  J-->>You: whose the space is
  You->>S: stop
  You->>J: touch /incoming/go
  J-->>You: copied in, ended
  You->>S: start
```

You need the person's subject at the provider (`sub`: in Keycloak, the user's ID), their username
there, and the chart's own issuer. The server runs while the library is copied into the Job's pod
and checked, and is stopped only while the copy into the space is made (seconds to minutes). The
single-user app's pairing code and agent token are left out: the person pairs their phone again
with their space's code.

### Steps

1. **Pack the library** where the single-user app's folders are (only Python's standard library is
   needed):

   ```sh
   python3 deploy/helm/audiocool/files/copy-in.py pack \
       --from-home ~/.config/audiocool-desktop --from-library "$HOME/AudioCool Library" --out copy-in.tar
   # writes copy-in.tar and copy-in.tar.sha256, readable by you alone
   ```

2. **Start the Job** for that person:

   ```sh
   helm upgrade audiocool deploy/helm/audiocool -n audiocool --reuse-values \
       --set copyIn.enabled=true --set-string copyIn.subject=<their sub> --set-string copyIn.username=<their username>
   kubectl -n audiocool wait --for=condition=Ready pod --timeout=300s \
       -l app.kubernetes.io/component=copy-in,app.kubernetes.io/instance=audiocool
   ```

3. **Copy the library in**, and follow the log. When it says whose the space of that subject is
   ("the space is <username>'s", or that there is none yet), **check that it is the person you
   meant.**

   ```sh
   pod=$(kubectl -n audiocool get pod -l app.kubernetes.io/component=copy-in,app.kubernetes.io/instance=audiocool \
       --field-selector=status.phase=Running -o name)
   kubectl -n audiocool cp copy-in.tar        ${pod#pod/}:/incoming/copy-in.tar        -c copy-in
   kubectl -n audiocool cp copy-in.tar.sha256 ${pod#pod/}:/incoming/copy-in.tar.sha256 -c copy-in
   kubectl -n audiocool logs -f ${pod#pod/}     # until "checked and unpacked"
   ```

4. **Stop the server, and tell the Job:**

   ```sh
   kubectl -n audiocool scale deploy/audiocool --replicas=0
   kubectl -n audiocool wait --for=delete pod -l app.kubernetes.io/component=server --timeout=300s
   kubectl -n audiocool exec ${pod#pod/} -c copy-in -- touch /incoming/go
   ```

5. **Follow the Job to its end**, then start the server again and take the Job out:

   ```sh
   kubectl -n audiocool logs -f ${pod#pod/} -c copy-in    # until the Job ends: what it copied, or why it failed
   kubectl -n audiocool get job -l app.kubernetes.io/component=copy-in    # Complete, or Failed
   kubectl -n audiocool scale deploy/audiocool --replicas=1
   helm upgrade audiocool deploy/helm/audiocool -n audiocool --reuse-values --set copyIn.enabled=false
   rm copy-in.tar copy-in.tar.sha256     # the whole library, every meeting of it
   ```

> [!WARNING]
> Start the server again only once the Job has ended: the copy reads the space's settings and voice
> library and writes them over at its end. Follow the log rather than
> `kubectl wait --for=condition=Complete`, which on a Job that failed waits out its whole timeout,
> with the server stopped.

`deploy/kind/copy-in.sh` does all of this on the kind cluster, and `deploy/kind/check-copy-in.sh`
checks it ([kind-reference.md](kind-reference.md)).

<details><summary>What the Job checks and copies</summary>

- The Job checks the tar's SHA-256 (a copy cut short is deleted, and it waits for another), unpacks
  it into its own `emptyDir` (`copyIn.sizeLimit`, 20Gi: twice the library), taking only folders and
  files (no links), and deletes the tar.
- A space that somebody other than `copyIn.username` has signed in to is refused there and then, and
  the Job ends having copied nothing.
- A meeting the space has already (by its id or its folder's name) is left as it is, and so is a
  voice library that has somebody in it, and each setting the space has (one the person has set
  since they signed in); the Job's log says what was copied and what was left.
- A copy stopped half-way (the pod killed, the volume full) leaves a hidden folder, which the next
  run deletes before it copies that meeting again.
- The Job waits up to `copyIn.waitSeconds` (a day) in all for the tar and the word, and ends
  without changing anything if they don't come.

</details>

### If the Job refuses, or fails

Take the Job out of the release before anything else, start the server again if it was stopped,
and wait for the Job's pod to go:

```sh
helm upgrade audiocool deploy/helm/audiocool -n audiocool --reuse-values --set copyIn.enabled=false
kubectl -n audiocool scale deploy/audiocool --replicas=1
kubectl -n audiocool wait --for=delete pod -l app.kubernetes.io/component=copy-in --timeout=300s
```

Then put right what the Job's log said and start again at step 2, with the same `copy-in.tar`.

<details><summary>What a refused or failed Job has copied, and why it is taken out first</summary>

Delete `copy-in.tar`, and its `.sha256`, once you are done or give up: it is the whole library. A
Job that was told to copy and is still running is copying: leave it to end before taking it out,
and change nothing of the release meanwhile.

A Job that refused the space (the wrong subject or username) or ran out of time has ended, and one
still waiting for a tar or the word can be given up: none of them has copied anything into the
space. One that failed during the copy has copied some meetings (its log says which); the next run
leaves those as they are and copies the rest.

Take the Job out first because it is named by a hash of everything in its pod (the subject, the
username, the image and the rest) and of its script: a value put right makes a new Job, but the same
values again give the same ended Job, with no pod to copy into. Taking out a Job that is copying, or
changing the release meanwhile, stops the copy half-way (which the next run tidies).

</details>

### A library copied in for a subject nobody has

It waits in a space nobody can reach; remove it by hand, with the server stopped.

<details><summary>Remove it by hand</summary>

Where the Job said "there is none yet" and the subject was a mistake that belongs to nobody, the
library waits in a space nobody can reach; the corrected try copies it again into the right space.
Remove the first by hand, with the server stopped: its folder, under `spaces/` in the settings
volume and in the library volume, is named by the key that `python -m audiocool_desktop.spaces key
--issuer <the chart's issuer> --subject <the wrong sub>` prints. `spaces whose` (with `--home`) says
whose a space is first, changing nothing: a space somebody has signed in to is theirs.

</details>

## Rename the realm

Each person's space is keyed by the issuer and their subject. A renamed realm keeps every subject,
but its issuer is another (`.../realms/<new name>`), so the server would give everybody a new,
empty space. So first move every space to its key under the new issuer with
`python -m audiocool_desktop.spaces reissue`, in the server's image (of this version or a later
one), with the server stopped. Everybody then signs in once more and finds all of theirs.

<details><summary>What a rename keeps, and what <code>reissue</code> does</summary>

Keycloak refuses the tokens it gave under the old name, the refresh tokens too. It keeps the users'
ids, passwords and groups, the groups' ids and paths, the clients and their
secrets, and the teams client's permissions. After the move, people find their meetings, what is
shared with them (by name or through a team) and what they share, the admins' openings of their
meetings, their voice library, their settings, and their phone's pairing code and agents' token as
they were.

| `reissue` | |
|---|---|
| `--from`, `--to` | the issuer now, and the issuer to come (a trailing slash makes no difference) |
| `--home`, `--library` | the server's settings and library folders |
| `--dry-run` | change nothing: say what would be moved, in counts and keys |
| `--server-stopped` | go on though the job queue's database looks open |
| `--json` | say it as JSON rather than in words |

- While it runs it keeps a record (`spaces/.reissue.json` in the settings volume): stopped
  half-way, it is run again with the same `--from` and `--to` and finishes, and until then the
  server doesn't open the spaces. Run again after it has ended, it moves nothing.
- It refuses, changing nothing, a move to a key that has a folder already (somebody who signed in
  under the new issuer before the move, say), and a run while the job queue's database looks open
  (a server still running).
- It says what it did, or would do, by the spaces' keys and counts only: no name and no title.
- The same steps the other way round (`--from` the new issuer, `--to` the old, and the realm's name
  put back) undo it.

</details>

### Steps

1. **Make a safety copy** of what the move changes: in the settings volume, each space's folder
   under `spaces/` (renamed to its new key, its `space.json` rewritten) and `jobs.db` (the job
   queue's owners); in the library volume, each space's folder under `spaces/` (renamed) and each
   meeting's `audiocool-desktop.json` (whose it is). Nothing else changes, and nothing is deleted.

2. **The move as a dry run**, while everything runs: a pod of the server's image (`image.repository`
   and `image.tag`) with the chart's claims `<release>-settings` and `<release>-library` (here
   `audiocool-settings` and `audiocool-library`) or the `existingClaim`s, beside the server's pod
   (for volumes one node at a time can mount), under the restricted pod security standard:

   ```yaml
   # reissue.yaml
   apiVersion: v1
   kind: Pod
   metadata:
     name: audiocool-reissue
     labels: {app.kubernetes.io/component: reissue}
   spec:
     restartPolicy: Never
     automountServiceAccountToken: false
     enableServiceLinks: false
     securityContext: {runAsNonRoot: true, runAsUser: 10001, runAsGroup: 10001, seccompProfile: {type: RuntimeDefault}}
     affinity:
       podAffinity:
         preferredDuringSchedulingIgnoredDuringExecution:
           - weight: 100
             podAffinityTerm:
               topologyKey: kubernetes.io/hostname
               labelSelector:
                 matchLabels: {app.kubernetes.io/name: audiocool, app.kubernetes.io/instance: audiocool, app.kubernetes.io/component: server}
     containers:
       - name: reissue
         image: registry.example.com/audiocool/audiocool-desktop:<tag>
         command: [python, -m, audiocool_desktop.spaces, reissue]
         args: [--from, "https://sso.example.com/realms/<old name>", --to, "https://sso.example.com/realms/<new name>",
                --home, /settings, --library, /library, --dry-run]
         securityContext: {allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities: {drop: [ALL]}}
         volumeMounts:
           - {name: settings, mountPath: /settings}
           - {name: library, mountPath: /library}
     volumes:
       - {name: settings, persistentVolumeClaim: {claimName: audiocool-settings}}
       - {name: library, persistentVolumeClaim: {claimName: audiocool-library}}
   ```

   ```sh
   kubectl -n audiocool apply -f reissue.yaml
   kubectl -n audiocool wait --for=jsonpath='{.status.phase}'=Succeeded pod/audiocool-reissue --timeout=300s
   kubectl -n audiocool logs audiocool-reissue      # each space's key now and to come, with what is in it
   kubectl -n audiocool delete pod audiocool-reissue
   ```

3. **Stop the proxy**, so that nobody signs in or is let through from then on, **then the server**:

   ```sh
   kubectl -n audiocool scale deploy/audiocool-oauth2-proxy --replicas=0
   kubectl -n audiocool scale deploy/audiocool --replicas=0
   kubectl -n audiocool wait --for=delete pod -l app.kubernetes.io/component=oauth2-proxy --timeout=300s
   kubectl -n audiocool wait --for=delete pod -l app.kubernetes.io/component=server --timeout=300s
   ```

4. **Rename the realm** in Keycloak: *Realm settings*, *Name*; or its admin API,
   `PUT /admin/realms/<old name>` with `{"realm": "<new name>"}`. A Keycloak that imports the realm
   from a file as it starts needs the file to name the new realm first, or it stops.

5. **The move**: the same pod without `--dry-run`. A pod that failed says why in its log; put it
   right and run it again, which goes on from where it stopped.

6. **The release under the new issuer**, once the proxy has been stopped for its cookie refresh
   (`oauth2Proxy.cookieRefresh`, 4 minutes), so that old cookies send people to sign in. Name the
   new realm in every value that has it (`auth.oidc.jwksUrl`, `app.signOutUrl`,
   `oauth2Proxy.endSessionUrl`, where set). The upgrade starts the proxy and the server again:

   ```sh
   helm upgrade audiocool deploy/helm/audiocool -n audiocool --reuse-values \
       --set auth.oidc.issuerUrl=https://sso.example.com/realms/<new name>
   ```

### Check that it worked

The move's `kubectl logs` says each space's counts before and after, which are the same; people
sign in once more and find their meetings. `deploy/kind/rename-realm.sh` does all of this on a kept
kind instance, its own Keycloak's realm included
([kept-instance.md](kept-instance.md#renaming-the-realm);
[the record](../evaluation/teams.md#a-realm-renamed-on-a-kind-cluster)).

<details><summary>Afterwards, in people's browsers; a realm imported from a file</summary>

A Keycloak that imports the realm from a file as it starts, with the file naming the old realm,
would import it afresh beside the renamed one, with the same ids, which Keycloak refuses, and stop.

What a browser kept of a person's meetings (the notices they put away, how they hear a recording)
is kept under their space's key, and so is gone once after the move. An AudioCool page left open
through it says the person is signed out, with *Sign in again*, which goes to the new realm's
sign-in page. A sign-in page left open from before the rename leads nowhere (Keycloak has no realm
of that name any more): opening AudioCool again gives the new one. Brought back before the cookie
refresh, the proxy would pass on an old cookie's token of the old issuer, which the server answers
with "sign in again" until the cookie is that old.

</details>

## See also

- [The chart's values](values.md#moving-a-library-in): `copyIn.*`
- [Each person's space](../desktop/spaces.md)
- [Teams and sign-up in Keycloak](keycloak.md): the teams client, whose permissions a rename keeps
