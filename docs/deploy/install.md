# Install AudioCool in Kubernetes

This guide installs AudioCool Desktop's server for several people with the Helm chart in
`deploy/helm/audiocool`, for whoever runs the cluster. First, you can
[try AudioCool on one machine with kind](kind.md).

## What the chart makes

```mermaid
flowchart TD
  people["Browsers, phones"] --> entrance["Ingress or HTTPRoute"]
  entrance --> proxy["oauth2-proxy"]
  proxy -->|"sign-in"| provider["Sign-in provider"]
  proxy --> server["Server: one pod"]
  server -->|"keys; teams' admin API"| provider
  job["Models Job"] --> models[("Models volume")]
  models -->|"read-only"| server
  server --> data[("Library, settings")]
```

[oauth2-proxy](https://oauth2-proxy.github.io/oauth2-proxy/) signs people in; the server checks
each token itself and gives each person a space ([Signing in](../desktop/sign-in.md)).
Objects are `<name>`: `<release>-audiocool`, or the release's name alone where it has `audiocool`
in it (`helm install audiocool` makes `audiocool`, `audiocool-oauth2-proxy`, and so on).

<details><summary>Every object, and the pods' security</summary>

| Object | What it is |
|---|---|
| Deployment `<name>` | the server: one pod, **replaced, not rolled** (`Recreate`), as its volumes are mounted by one pod at a time and its job queue is one SQLite file |
| Deployment `<name>-oauth2-proxy` | the sign-in: the browser's through the provider, and the provider's access token passed on to the server with every request |
| Job `<name>-models-<hash>` | fills the models volume with what `models.parts` and `models.speech` name, every file checked ([models.md](models.md)) |
| PersistentVolumeClaims `-library`, `-settings`, `-models` | kept when the release is uninstalled (`helm.sh/resource-policy: keep`) |
| Services; as options an Ingress or a Gateway API HTTPRoute, and NetworkPolicies | [access.md](access.md) |
| ServiceAccount `<name>` | with no API token mounted (`serviceAccount.create`) |
| Job and ConfigMap `<name>-copy-in-<hash>` | off unless `copyIn.enabled`: moves one person's single-user library into their space ([operations.md](operations.md)) |

Every pod meets the **restricted** pod security standard: not root (user 10001), seccomp
`RuntimeDefault`, every capability dropped, no privilege escalation, a read-only root file system.
The server writes only to its volumes and an `emptyDir` at `/tmp`. Images are pinned by tag and
pulled `IfNotPresent`.

</details>

## What you need first

1. **The image**, built from the repository and pushed to your registry:

   ```sh
   docker build -f desktop/Dockerfile --build-arg FLAVOUR=cpu  -t <registry>/audiocool-desktop:1.1.0-cpu  desktop
   docker build -f desktop/Dockerfile --build-arg FLAVOUR=cuda -t <registry>/audiocool-desktop:1.1.0-cuda desktop
   ```

   `cpu` (1.9 GB) is for nodes without a GPU; `cuda` (PyTorch's CUDA 12.8 build, the driver from
   the node) for NVIDIA GPUs ([gpus.md](gpus.md)).

2. **A client at the provider** for oauth2-proxy: confidential, with the standard flow and the
   redirect URI `https://<host>/oauth2/callback`. Its access tokens must carry:
   - `aud` holding `auth.oidc.audience` (in Keycloak, an *Audience* mapper with *Add to access
     token* on);
   - the groups, in the claim `auth.oidc.groupsClaim` (in Keycloak, a *Group Membership* mapper
     with *Full group path* and *Add to access token* on, in a client scope `groups` given to the
     client, as the proxy asks for `oauth2Proxy.scope`);
   - `sub` (Keycloak's `basic` scope).

   Keep the access token's lifespan above `oauth2Proxy.cookieRefresh` (4 minutes; Keycloak's
   default is 5). The server takes only tokens issued to `auth.oidc.clients` (their `azp`), which
   is the proxy's `oauth2Proxy.clientId` unless set.

3. **Two groups** at the provider: who may use it (`auth.oidc.usersGroup`) and who manages it
   (`auth.oidc.adminsGroup`), as full paths with the leading slash (`/audiocool-users`); the chart
   refuses a bare name.

4. **A Secret for the proxy**, named by `oauth2Proxy.existingSecret`, with the keys
   `client-secret` and `cookie-secret`, made from files so that neither is on a command line:

   ```sh
   umask 077; mkdir proxy-secret
   printf %s '<the client secret>' > proxy-secret/client-secret     # (with an editor, to keep it out of the shell's history)
   openssl rand -base64 32 | tr -- '+/' '-_' | tr -d '\n' > proxy-secret/cookie-secret
   kubectl -n audiocool create secret generic audiocool-oauth2-proxy \
     --from-file=client-secret=proxy-secret/client-secret --from-file=cookie-secret=proxy-secret/cookie-secret
   rm -r proxy-secret
   ```

<details><summary>How long a sign-in lasts at Keycloak, and other details</summary>

Keycloak ends a sign-in after 30 minutes with no AudioCool page open (or the computer asleep), and
after 10 hours in any case, unless the realm says otherwise (*Realm settings*, *Sessions*). Its
*Remember me* (*Realm settings*, *Login*) puts a box on the sign-in page; a sign-in with it ticked
lasts for the realm's *Remember Me* idle and maximum times instead. The kind cluster's realm has the
box, ticked lasting through 12 hours away and a week at most ([kind.md](kind.md)).

The proxy reads its secrets with `--client-secret-file` and `--cookie-secret-file`, so they are on
no command line and in no environment. `values.schema.json` checks the values' types and forms, the
server's settings in the forms the server takes (`deploy/tests/test_chart_settings.py` compares the
two). Every Python package in the image is pinned with its SHA-256
(`desktop/docker/requirements-*.lock`, written by `desktop/docker/lock.sh`).

</details>

## Install

1. Write a values file. This is the least it names. Replace every `example.com` with yours (the
   chart refuses it):

   ```yaml
   image:
     repository: registry.example.com/audiocool/audiocool-desktop
     tag: 1.1.0-cpu
   host: audiocool.example.com
   auth:
     oidc:
       issuerUrl: https://sso.example.com/realms/example
       usersGroup: /audiocool-users
       adminsGroup: /audiocool-admins
   oauth2Proxy:
     existingSecret: audiocool-oauth2-proxy
   models:
     speech:
       - repo: nvidia/parakeet-tdt-0.6b-v3
         revision: 541d1f99c6b0c3cd0b11a95167540bb8edefd82b
   ingress:
     enabled: true
     className: nginx
     annotations:
       nginx.ingress.kubernetes.io/proxy-body-size: "0"   # a meeting's recording is uploaded whole
     tls:
       - secretName: audiocool-tls
   ```

2. Install it, and follow the models Job:

   ```sh
   helm install audiocool deploy/helm/audiocool --namespace audiocool --create-namespace -f my-values.yaml
   kubectl -n audiocool logs -f job/<the models Job>     # the server starts when it has finished
   ```

A value missing, still an example, or at odds with another stops the render with a message naming
it ([the list](values.md#what-stops-the-render)). For a GPU, teams or no internet:
[See also](#see-also).

## Check that it worked

1. `helm -n audiocool status audiocool` prints the chart's notes: the address people open, who gets
   in, and the `kubectl logs -f job/...` command for the models Job.
2. `kubectl -n audiocool get pods` shows the server ready once the models Job has ended (its init
   container `wait-for-models` waits for it).
3. Open `https://<host>/` and sign in as somebody in the users group. Somebody in neither group is
   turned away by the server.

On kind, `deploy/kind/check.sh` checks the spaces through the whole stack ([tests.md](tests.md)).

## Without sign-in, for one person

Without `auth.oidc.issuerUrl` the chart refuses to render, unless `allowNoSignIn: true`: then it
renders one person's server, reached only by `kubectl port-forward`:

```sh
kubectl -n audiocool port-forward deploy/audiocool 8765     # then http://localhost:8765/
```

<details><summary>What the chart then does and refuses</summary>

Whoever reaches a server without sign-in has everything in it, so the chart then makes no proxy
and refuses an Ingress, a route, or a Service other than `ClusterIP`. The server keeps its web UI to its own loopback: the chart never renders `--remote-ui`, and refuses
it in `app.extraArgs` and `AUDIOCOOL_REMOTE_UI`, `AUDIOCOOL_HOST` and `AUDIOCOOL_OIDC_*` in
`app.extraEnv`. Its probes are TCP ones. Its phone API takes the pairing code in its log from
whatever reaches the Service.

</details>

## Upgrade

```sh
helm upgrade audiocool deploy/helm/audiocool -n audiocool -f my-values.yaml
```

- The server's pod stops before the new one starts (`Recreate`): people lose the page while it
  starts. A job in progress has 60 seconds to go back in the queue.
- The models Job runs again when its pod changes, the image's tag among them. Give each build its
  own tag ([why](models.md#when-the-job-runs-again)).
- A changed proxy setting restarts the proxy.
- `helm uninstall` leaves the three volumes; delete their claims yourself to be rid of the library.

## See also

- [The chart's values](values.md) and their defaults
- [GPUs in the cluster](gpus.md); [The models volume](models.md)
- [Teams and sign-up in Keycloak](keycloak.md)
- [A package for a network without the internet](airgap.md);
  [With no internet](models.md#with-no-internet)
- [The way in](access.md): the proxy, sign-in pages' look,
  [phone pairing off](access.md#phone-pairing-off)
- [Moving a library in, and renaming the realm](operations.md)
- [The chart on a kind cluster](../evaluation/deployment.md#the-chart-on-a-kind-cluster), in the
  record
