# Try AudioCool on one machine with kind

This guide runs the whole multi-user AudioCool in a kind cluster on one Linux machine, to try the
chart or a change to it. A cluster that people use is installed as [Install AudioCool in
Kubernetes](install.md) says.

```mermaid
flowchart TD
  B["Your browser"]
  subgraph node[" "]
    I["ingress-nginx"] --> P["oauth2-proxy"]
    P --> S["AudioCool server"]
    P -.->|"sign-in"| K["Keycloak"]
    S -->|"loads models"| V["Models volume"]
  end
  B -->|"127.0.0.1:28480"| I
  B -->|"127.0.0.1:28481"| K
```

The box is one kind node in your rootless docker. `deploy/kind/up.sh` makes all of it, with the
chart's NetworkPolicies and the restricted pod security standard. What it makes is called
`audiocool-…` and has a kubeconfig of its own. Every option and variable: [The kind
scripts](kind-reference.md).

> [!WARNING]
> This is a stand-in: invented people, known passwords, plain HTTP, and every account on the
> machine can reach 127.0.0.1. A real person's library goes into a cluster people use.

## What you need

- A Linux machine (x86_64) and an account that is not root, logged in over ssh or a console (not
  `su`), so that it has a systemd user session. Everything runs in the account's own **rootless
  docker**; no step runs `sudo`.
- 100 GB free under the home folder, on a local file system (`~/.local/share/docker`), for the GPUs'
  images and models; without them `--free-gb N` asks for N GB instead.
- This repository, checked out. Every command runs from its root.

<details><summary>The programs, and what only an administrator can give</summary>

- Programs: `dockerd-rootless-setuptool.sh`, `rootlesskit` (2.3 or later, with
  gvisor-tap-vsock), `dockerd`, `docker`, `kubectl`, `helm`, `curl`, `openssl`, `sha256sum`,
  `awk`, `python3`, and the uidmap package (`newuidmap` and `newgidmap`, setuid).
- From an administrator: the account's lines in `/etc/subuid` and `/etc/subgid` (65536 ids at
  least, overlapping nobody's), cgroup v2 with the controllers `cpu cpuset io memory pids`
  delegated to the account, user namespaces, and the kernel modules `ip_tables`, `ip6_tables`,
  `iptable_nat` and `ip6table_nat`. Step 1 says exactly what to ask for.

</details>

## Steps

```mermaid
flowchart TD
  H["1-2. The account's docker and kind, once"] --> B["3. The server's image"]
  B --> U["4. The cluster, with no speech model"]
  U --> M["5. Parakeet on the models volume"]
  M --> O["6-7. Signed in as admin"]
```

1. **Check the machine.** It changes nothing and says what is missing, with the lines an
   administrator would add. Without NVIDIA GPUs, add `--no-gpu` here and in step 2.

   ```sh
   deploy/kind/host-setup.sh --check
   ```

2. **Set up the account's docker and kind**, once. If lingering is off and it can't turn it on,
   an administrator's `loginctl enable-linger <account>` keeps docker running when you log out.

   ```sh
   deploy/kind/host-setup.sh
   ```

3. **Build the server's image** with that docker:

   ```sh
   export DOCKER_HOST=unix://$XDG_RUNTIME_DIR/docker.sock
   docker build -f desktop/Dockerfile --build-arg FLAVOUR=cpu  -t audiocool-desktop:1.1.0-cpu  desktop
   ```

4. **Make the cluster**, about 5 minutes the first time, with new passwords for the test people.

   ```sh
   deploy/kind/up.sh
   ```

5. **Give it a speech model**: it has none at first. Bundle Parakeet with the desktop's own
   environment (`desktop/.venv`, [run.md](../desktop/run.md); 2.5 GB to fetch, or
   `--from-cache HUB` from a Hugging Face cache) and carry it in, as into a cluster without the
   internet:

   ```sh
   (cd desktop && .venv/bin/python -m audiocool_desktop.model_volume bundle --out ~/parakeet.tar \
       --speech nvidia/parakeet-tdt-0.6b-v3@541d1f99c6b0c3cd0b11a95167540bb8edefd82b)
   deploy/kind/carry-bundle.sh ~/parakeet.tar
   ```

6. **Let the browser find it**, with this line in `/etc/hosts`:

   ```text
   127.0.0.1  audiocool.audiocool.test keycloak.audiocool.test
   ```

7. **Open <http://audiocool.audiocool.test:28480/>** and sign in as `admin` with the password
   `password`.

GPUs, the summary model and the speaker-by-speaker engines: [GPUs](kind-reference.md#gpus).

## Sign in as the test people

| Login | Password | What it may do |
|---|---|---|
| `admin` | `password` (from `deploy/kind/logins.json`) | use AudioCool, as an admin of it |
| `ada` | the state folder's `ada-password` | use AudioCool, as an admin of it |
| `grace` | the state folder's `grace-password` | use AudioCool |
| `mallory` | the state folder's `mallory-password` | nothing: in neither group |

`up.sh` makes the passwords, one file each (`~/.local/state/audiocool-kind/<name>-password`).
Keycloak's admin console has its own `admin`, in the master realm, with the password in the state
folder's `keycloak-admin`. Other logins: [Logins](kind-reference.md#logins).

## Check that it worked

```sh
deploy/kind/check.sh
```

It signs the test people in and out, checks that each sees only their own meetings, and looks
inside the cluster. It ends with `All checks passed`, or `Some checks FAILED` and lines marked
`FAIL`.

<details><summary>Everything check.sh checks, and the other checks</summary>

From outside: sign-in and sign-out; ada and grace each send a meeting from their phone's own code
and each sees only their own, in lists, search and by id, by page, phone code, agent token and
command-line token; the admin gets the admin settings through the browser and not by a
command-line token; mallory gets nothing; after Sign out the browser is asked for the password
again; and each login of `logins.json` signs in, an admin or not as the file says. Inside the
cluster: the pods under the restricted standard, the models volume as pinned, the server's health,
its network closed to the outside but for the provider's keys, the NetworkPolicy, and the models
loading with no network. With the bundle of step 5, Parakeet transcribes the public-domain clip in
the pod.

| Command | What it checks |
|---|---|
| `(cd desktop && .venv/bin/python tools/cluster_check.py)` | a person's whole way in a browser (headless Chrome, muted): ada signs in, records, gets the transcript, sends a meeting from the phone's code and signs out; grace on the same browser sees nothing of ada's; mallory is refused, on a page with a way to sign out, and ada signs in again after. `--state DIR` if the state folder is elsewhere; `--shots DIR` keeps a screenshot of each step |
| `deploy/kind/check-copy-in.sh` | a made-up single-user library moved into ada's space with the chart's copy-in Job; then what ada and grace have |
| `(cd desktop && .venv/bin/python tools/two_people_check.py)` | two people signed in at once, one recording while the other's work goes on, each seeing only their own; with the speech model of step 5, the clip's words in the live text and every transcript |

The two tools are described in [tools.md](../desktop/tools.md).

</details>

What the checks found on real runs: [the
record](../evaluation/deployment.md#the-chart-on-a-kind-cluster).

## Take it down

```sh
deploy/kind/down.sh
```

It deletes the cluster, its docker network, and the state folder's passwords, secrets and
kubeconfig (`--keep-state` keeps them). What `host-setup.sh` made stays. The next `up.sh` makes a
new cluster with new passwords.

## See also

- [The kind scripts](kind-reference.md): every script, option and variable
- [A kind instance people keep](kept-instance.md)
- [A package for a network without the internet](airgap.md)
- [Tests of the chart and the deployment scripts](tests.md)
