# The chart's values

Every value of `deploy/helm/audiocool/values.yaml` that a person installing the chart would set, by
topic, with the file's defaults; then the server settings the chart renders and every check that
stops the render. Open a topic for its table; each row links to the page that explains it.

Every install sets `image.repository`, `host`, `auth.oidc.issuerUrl`, `auth.oidc.usersGroup`,
`oauth2Proxy.existingSecret` and a speech model in `models.speech` ([Install AudioCool in
Kubernetes](install.md#install)).
`values.schema.json` checks each value's type and form; the forms it allows are given where they
matter.

## Image, names and pods

The server's image, the names and labels of what the chart makes, the pods' security and where
they run.

<details><summary>The values</summary>

| Value | Default | What it does | Page |
|---|---|---|---|
| `image.repository` | `""` | the server's image (`desktop/Dockerfile`) in your registry; required | [install](install.md) |
| `image.tag` | `"1.1.0-cpu"` | its tag, never `latest`: the `cpu` flavour for nodes without a GPU, the `cuda` flavour for nodes with one | [install](install.md), [gpus](gpus.md) |
| `image.pullPolicy` | `IfNotPresent` | `Always` is refused | |
| `imagePullSecrets` | `[]` | for every pod of the chart | |
| `nameOverride`, `fullnameOverride` | `""` | the chart's name, and the `<name>` its objects start with | [install](install.md#what-the-chart-makes) |
| `commonLabels` | `{}` | labels on everything the chart makes | |
| `serviceAccount.create`, `.name` | `true`, `""` | the pods' ServiceAccount; no token is mounted | |
| `podSecurityContext` | `runAsNonRoot: true`, `runAsUser: 10001`, `runAsGroup: 10001`, `fsGroup: 10001`, `fsGroupChangePolicy: OnRootMismatch`, `seccompProfile: {type: RuntimeDefault}` | every pod's; the restricted standard | |
| `securityContext` | `allowPrivilegeEscalation: false`, `readOnlyRootFilesystem: true`, `capabilities: {drop: [ALL]}` | every container's | |
| `nodeSelector`, `tolerations` | `{}`, `[]` | the server's pod, the models Job and the copy-in Job | [gpus](gpus.md) |
| `affinity` | `{}` | the server's pod | |

</details>

## The address and the server

The name people open, and the server's own port, probes, pairing, public address and resources.

<details><summary>The values</summary>

| Value | Default | What it does | Page |
|---|---|---|---|
| `host` | `""` | the name people open it by: no scheme, port or path; required | [install](install.md) |
| `https` | `true` | whether people open it over HTTPS (a TLS-terminating Ingress or gateway in front); off only for a test cluster | [access](access.md#the-entrance) |
| `app.port` | `8765` | the server's port in its pod (1024 to 65535) | |
| `app.logLevel` | `info` | `debug`, `info`, `warning` or `error` | |
| `app.probePath` | `""` | one path for all three probes; empty: `/healthz` and `/readyz` with sign-in, a TCP check without | [access](access.md#the-servers-address-and-health-checks) |
| `app.threads` | `""` | PyTorch's threads on the CPU (`OMP_NUM_THREADS`); empty: one per core of the node | [gpus](gpus.md#the-servers-memory) |
| `app.pairing` | `true` | whether phones pair with the server; `false` refuses the phone's API, at the proxy too | [access](access.md#phone-pairing-off) |
| `app.publicUrl` | `""` | the address the Pair page shows, `scheme://name[:port]` with no path; empty: the base of `oauth2Proxy.redirectUrl`, or `https://<host>` (`http` without `https`) | [access](access.md#the-servers-address-and-health-checks) |
| `app.trustedProxies` | `[]` | IPv4 or IPv6 addresses or networks whose `X-Forwarded-For` the server believes: the cluster's pod network, e.g. `[10.244.0.0/16]` | [access](access.md#the-servers-address-and-health-checks) |
| `app.tokensLapseDays` | `30` | a person's pairing code and agent tokens stop working after this many days without a browser sign-in, and at once when one shows they have left the users group (1 to 99999) | [access](access.md#what-the-proxy-lets-through) |
| `app.signOutUrl` | `""` | where the page's Sign out goes: an http(s) address or a path on the server; empty: the proxy's sign-out | [access](access.md#sign-out) |
| `app.extraArgs`, `app.extraEnv` | `[]` | more of the server's options and environment; some are refused ([below](#what-stops-the-render)) | |
| `app.resources` | requests `cpu: 500m`, `memory: 2Gi`; limits `memory: 8Gi` | the server's container; with `gpu.enabled` the chart adds the GPUs to the limits | [gpus](gpus.md#the-servers-memory) |
| `app.podAnnotations`, `app.podLabels` | `{}` | on the server's pod | [models](models.md#when-the-job-runs-again) |

</details>

## Storage

The three volumes and the server's `/tmp`. The claims the chart makes are kept when the release is
uninstalled.

<details><summary>The values</summary>

| Value | Default | What it does | Page |
|---|---|---|---|
| `persistence.library` | `size: 50Gi` | the library of meetings: recordings, transcripts | |
| `persistence.settings` | `size: 1Gi` | `config.json`, the job queue (SQLite: keep it off NFS), the voice library, people's spaces | |
| `persistence.models` | `size: 20Gi` | the models, mounted read-only by the server; add 15Gi for `summaries`, 15Gi for `pandemonium` and 40Gi for `hybrid` | [models](models.md#what-goes-on-it) |
| `persistence.*.existingClaim` | `""` | a claim that exists, used instead of one the chart makes | |
| `persistence.*.storageClass` | `""` | the claim's class; `-` writes an empty one | |
| `persistence.*.accessModes` | `[ReadWriteOnce]` | | |
| `tmp.sizeLimit` | `20Gi` | the server's `/tmp`: uploads being imported and audio being worked on | |

</details>

## Sign-in

The provider, the groups, and where the server gets the provider's keys.

<details><summary>The values</summary>

| Value | Default | What it does | Page |
|---|---|---|---|
| `auth.oidc.issuerUrl` | `""` | the provider's issuer, exactly as its tokens' `iss`; without it the chart refuses to render | [install](install.md) |
| `auth.oidc.audience` | `audiocool` | a value the token's `aud` must hold: the proxy's client id | [install](install.md#what-you-need-first) |
| `auth.oidc.usersGroup` | `""` | who may use it, as a full path: `/audiocool-users` | [install](install.md#what-you-need-first) |
| `auth.oidc.adminsGroup` | `""` | who manages it: `/audiocool-admins` | [install](install.md#what-you-need-first) |
| `auth.oidc.groupsClaim` | `groups` | the token's claim with the groups | [install](install.md#what-you-need-first) |
| `auth.oidc.clients` | `""` | only tokens issued to these clients (comma-separated, their `azp`); empty: the proxy's `clientId` | [install](install.md#what-you-need-first) |
| `auth.oidc.jwksUrl` | `""` | the keys from here, not by the issuer's discovery document | [access](access.md#the-providers-keys) |
| `auth.oidc.jwksFile.configMap`, `.key` | `""`, `jwks.json` | the keys from a JWK Set in a ConfigMap, so the server fetches nothing | [access](access.md#the-providers-keys) |
| `auth.oidc.insecureHttp` | `false` | lets the server use an http issuer, key address or Keycloak: a test cluster only | [access](access.md#the-providers-keys) |
| `auth.oidc.caBundle.configMap`, `.key` | `""`, `ca.crt` | the provider's CA, for a private CA | [access](access.md#the-providers-keys) |
| `allowNoSignIn` | `false` | renders a server with no sign-in, one person's, reached by `kubectl port-forward` only | [install](install.md#without-sign-in-for-one-person) |

</details>

## The proxy

oauth2-proxy: its client, its cookies, sign-out, and the paths it lets through.

<details><summary>The values</summary>

| Value | Default | What it does | Page |
|---|---|---|---|
| `oauth2Proxy.enabled` | `true` | oauth2-proxy in front of the server | [access](access.md) |
| `oauth2Proxy.image` | `quay.io/oauth2-proxy/oauth2-proxy`, `v7.15.6`, `IfNotPresent` | | |
| `oauth2Proxy.clientId` | `audiocool` | the proxy's client at the provider | [install](install.md#what-you-need-first) |
| `oauth2Proxy.existingSecret` | `""` | a Secret with `client-secret` and `cookie-secret`; required | [install](install.md#what-you-need-first) |
| `oauth2Proxy.redirectUrl` | `""` | where the provider sends people back; empty: `https://<host>/oauth2/callback` | [access](access.md#the-entrance) |
| `oauth2Proxy.scope` | `openid profile email groups` | the scopes it asks for | [install](install.md#what-you-need-first) |
| `oauth2Proxy.cookieRefresh` | `4m` | how often the token passed to the server is renewed; keep it shorter than the provider's access token lifespan | [install](install.md#what-you-need-first) |
| `oauth2Proxy.cookieExpire` | `12h` | how long the proxy's cookie lasts | |
| `oauth2Proxy.cookieCsrfExpire` | `24h` | how long a sign-in page stays good | [access](access.md#a-sign-in-page-left-open) |
| `oauth2Proxy.endProviderSession` | `true` | Sign out ends the provider's session too | [access](access.md#sign-out) |
| `oauth2Proxy.endSessionUrl` | `""` | the end-session address, `{id_token}` for the ID token; empty: Keycloak's | [access](access.md#sign-out) |
| `oauth2Proxy.apiRoutes` | `^/ui/api/`, `^/api/`, `^/mcp$` | paths answered 401 rather than sent to sign in | [access](access.md#what-the-proxy-lets-through) |
| `oauth2Proxy.skipAuthRoutes` | `^/(healthz\|readyz)$`, `^/api/`, `^/mcp$` | paths let through with no sign-in at the proxy (regular expressions, optionally `METHOD=`) | [access](access.md#what-the-proxy-lets-through) |
| `oauth2Proxy.trustedProxyIps` | `[]` | whose `X-Forwarded-*` headers the proxy believes; leave it empty | [access](access.md#forwarded-headers) |
| `oauth2Proxy.trustedProxySetsForwardedUri` | `false` | your word that each controller in `trustedProxyIps` sets `X-Forwarded-Uri` itself | [access](access.md#forwarded-headers) |
| `oauth2Proxy.extraArgs` | `[]` | more of the proxy's flags; some are refused | [access](access.md#what-the-proxy-lets-through) |
| `oauth2Proxy.resources` | requests `cpu: 50m`, `memory: 64Mi`; limits `memory: 256Mi` | | |

</details>

## The entrance and NetworkPolicies

The Service, the Ingress or HTTPRoute, and the NetworkPolicies.

<details><summary>The values</summary>

| Value | Default | What it does | Page |
|---|---|---|---|
| `service.type`, `service.port` | `ClusterIP`, `80` | the entrance's Service: `ClusterIP`, `NodePort` or `LoadBalancer` | [access](access.md#the-entrance) |
| `ingress.enabled`, `.className`, `.annotations`, `.tls` | `false`, `""`, `{}`, `[]` | an Ingress for `host`; `tls: [{secretName: ...}]` | [access](access.md#the-entrance) |
| `httpRoute.enabled`, `.annotations`, `.parentRefs` | `false`, `{}`, `[]` | a Gateway API HTTPRoute, attached to the gateways in `parentRefs` (`name`, `namespace`, `sectionName`) | [access](access.md#the-entrance) |
| `networkPolicy.enabled` | `false` | the NetworkPolicies | [access](access.md#networkpolicies) |
| `networkPolicy.ingressFrom` | `[]` | NetworkPolicy peers that may reach the entrance, e.g. `namespaceSelector: {matchLabels: {kubernetes.io/metadata.name: ingress-nginx}}`; empty: anything in the cluster | [access](access.md#networkpolicies) |
| `networkPolicy.egressTo` | `[]` | where the server may connect besides DNS | [access](access.md#networkpolicies) |
| `networkPolicy.dns.namespace`, `.podLabels` | `kube-system`, `{k8s-app: kube-dns}` | the cluster's DNS, which every policy lets out | |

</details>

## Models

What the models Job puts on the models volume, and how it fills it.

<details><summary>The values</summary>

| Value | Default | What it does | Page |
|---|---|---|---|
| `models.parts` | `[text-reader, voiceprint]` | parts the server pins: also `summaries`, `pandemonium`, `hybrid` | [models](models.md#what-goes-on-it) |
| `models.speech` | `[]` | speech models, each `repo` and `revision` (a commit's 40 hex digits) | [models](models.md#what-goes-on-it) |
| `models.allowNoSpeech` | `false` | lets the render through with no speech model | [models](models.md#what-goes-on-it) |
| `models.default` | `""` | everybody's model until they choose another, e.g. `hybrid`; empty: the server's choice | [models](models.md#the-model-people-get-by-default) |
| `models.verifyOnStart` | `false` | check every file each time the server starts | [models](models.md#how-the-job-fills-it) |
| `models.waitSeconds` | `3600` | how long the server's pod waits for the Job before it waits again (at least 60) | [models](models.md#how-the-job-fills-it) |
| `models.fill.enabled` | `true` | make the models Job | |
| `models.fill.source` | `huggingface` | `huggingface` (downloaded) or `bundle` (carried in) | [models](models.md#with-no-internet) |
| `models.fill.hfEndpoint` | `""` | a mirror of Hugging Face | [models](models.md#with-no-internet) |
| `models.fill.hfTokenSecret` | `""` | a Secret with an `HF_TOKEN` key, for a Hub that asks for one | [models](models.md#with-no-internet) |
| `models.fill.bundle.url`, `.sha256` | `""`, `""` | a bundle to fetch over http(s), and its SHA-256 | [models](models.md#with-no-internet) |
| `models.fill.bundle.waitSeconds` | `86400` | how long the Job waits for a bundle copied in | [models](models.md#with-no-internet) |
| `models.fill.backoffLimit` | `2` | the Job's tries | |
| `models.fill.activeDeadlineSeconds` | `172800` | the Job's deadline | |
| `models.fill.ttlSecondsAfterFinished` | `86400` | how long a finished Job is kept | |
| `models.fill.resources` | requests `cpu: 250m`, `memory: 512Mi`; limits `memory: 2Gi` | | |
| `models.fill.podAnnotations` | `{}` | on the Job's pod: another value is another Job | [models](models.md#when-the-job-runs-again) |

</details>

## GPU and summaries

The GPUs the server's pod asks for, waiting for room and the hold, and the summary model.

<details><summary>The values</summary>

| Value | Default | What it does | Page |
|---|---|---|---|
| `gpu.enabled` | `false` | asks for `gpu.count` of `gpu.resourceName`; needs the cuda image | [gpus](gpus.md) |
| `gpu.resourceName` | `nvidia.com/gpu` | the device plugin's resource | [gpus](gpus.md) |
| `gpu.count` | `1` | GPUs for the one server pod | [gpus](gpus.md#two-gpus) |
| `gpu.runtimeClassName` | `""` | the RuntimeClass that gives a pod its GPUs, where the nodes have one (the kind cluster's is `nvidia`) | [gpus](gpus.md) |
| `gpu.waitForRoom` | `false` | never load a model on a GPU without room for it; wait instead | [gpus](gpus.md#gpus-that-other-programs-use-too) |
| `gpu.hold` | `false` | keep one GPU's memory for the server: `true`, or a GPU's UUID or its start (`GPU-1a2b`) | [gpus](gpus.md#gpus-that-other-programs-use-too) |
| `summaries.enabled` | `false` | the summary model on the server's GPU; needs `gpu.enabled` and `summaries` in `models.parts` | [gpus](gpus.md#values-for-a-gpu) |
| `summaries.llamaDir`, `.modelFile` | `llama-b11364`, `gemma-4-26B_q4_0-it.gguf` | the names `summaries.py` looks for in its folder | |

</details>

## Teams and sign-up

Teams kept as Keycloak groups, and people signing themselves up.

<details><summary>The values</summary>

| Value | Default | What it does | Page |
|---|---|---|---|
| `teams.enabled` | `false` | teams kept as Keycloak groups; needs sign-in | [keycloak](keycloak.md) |
| `teams.parentGroup` | `/audiocool-teams` | the group teams are made under, as its full path; it must exist | [keycloak](keycloak.md#how-teams-are-kept) |
| `teams.creators` | `users` | who may make a team: `users` (who is then its first owner) or `admins` | [keycloak](keycloak.md#who-does-what) |
| `teams.maxPerPerson` | `20` | the most teams one person makes (1 to 10000); admins make any number | [keycloak](keycloak.md#who-does-what) |
| `teams.clientId` | `audiocool-teams` | the confidential client, with a service account, that changes the teams | [keycloak](keycloak.md#set-up-teams-at-keycloak) |
| `teams.existingSecret`, `.secretKey` | `""`, `client-secret` | the Secret with that client's secret, and its key | [keycloak](keycloak.md#set-up-teams-at-keycloak) |
| `teams.keycloakUrl` | `""` | Keycloak's address before `/realms`, as the server reaches it; empty: the issuer's | [keycloak](keycloak.md#how-the-server-reaches-keycloak) |
| `signup.enabled` | `false` | people sign up themselves and wait for an admin; needs teams and the proxy | [keycloak](keycloak.md#sign-up) |
| `signup.group` | `/audiocool-signups` | the realm's default group, where each sign-up waits; it must exist | [keycloak](keycloak.md#set-up-sign-up-at-keycloak) |

</details>

## Moving a library in

The copy-in Job, which moves one person's single-user library into their space.

<details><summary>The values</summary>

| Value | Default | What it does | Page |
|---|---|---|---|
| `copyIn.enabled` | `false` | the copy-in Job; turn it off again afterwards, and after a refusal before trying again | [operations](operations.md#move-one-persons-library-in) |
| `copyIn.subject`, `.username` | `""` | the person's `sub` at the provider, and their username there | [operations](operations.md#move-one-persons-library-in) |
| `copyIn.waitSeconds` | `86400` | how long the Job waits for the library, and then for the server to stop | [operations](operations.md#move-one-persons-library-in) |
| `copyIn.sizeLimit` | `20Gi` | room in the Job's pod: twice the library | [operations](operations.md#move-one-persons-library-in) |
| `copyIn.ttlSecondsAfterFinished` | `86400` | how long an ended Job is kept | |
| `copyIn.resources` | requests `cpu: 100m`, `memory: 256Mi`; limits `memory: 1Gi` | | |

</details>

## Server settings the chart sets

The server's container runs this, then `app.extraArgs`:

```text
python -m audiocool_desktop --no-prefetch --port=<app.port> --log-level=<app.logLevel> --allow-host=<host>
```

Its environment is this, then `app.extraEnv`. What each variable does on the server is in
[the desktop's settings](../desktop/settings.md).

<details><summary>Every variable, and when it is set</summary>

| Variable | From | When |
|---|---|---|
| `AUDIOCOOL_OIDC_ISSUER`, `_AUDIENCE`, `_USERS_GROUP`, `_GROUPS_CLAIM` | `auth.oidc.issuerUrl`, `.audience`, `.usersGroup`, `.groupsClaim` | with sign-in |
| `AUDIOCOOL_OIDC_ADMINS_GROUP`, `AUDIOCOOL_OIDC_JWKS_URL` | `auth.oidc.adminsGroup`, `.jwksUrl` | where set |
| `AUDIOCOOL_OIDC_CLIENTS` | `auth.oidc.clients`, or the proxy's `clientId` | with sign-in |
| `AUDIOCOOL_OIDC_JWKS_FILE` | `/etc/audiocool/provider-keys/jwks.json`, from `auth.oidc.jwksFile` | with a ConfigMap; unset: the keys are fetched from the provider |
| `AUDIOCOOL_OIDC_INSECURE_HTTP` | `yes` | with `auth.oidc.insecureHttp` |
| `AUDIOCOOL_TOKENS_LAPSE_DAYS` | `app.tokensLapseDays` (the server's `0`, no lapse, isn't offered) | with sign-in |
| `AUDIOCOOL_SIGNOUT_URL` | `app.signOutUrl`, or `<public URL>/oauth2/sign_out?rd=%2F` with the proxy | with sign-in |
| `AUDIOCOOL_TEAMS_CLIENT_ID`, `_PARENT_GROUP`, `_CREATORS`, `_MAX_PER_PERSON` | `teams.clientId`, `.parentGroup`, `.creators`, `.maxPerPerson` | with teams |
| `AUDIOCOOL_TEAMS_CLIENT_SECRET_FILE` | `/etc/audiocool/teams/client-secret`: `teams.existingSecret`'s key `teams.secretKey`, readable by the pod's group only | with teams |
| `AUDIOCOOL_TEAMS_KEYCLOAK_URL` | `teams.keycloakUrl` | with teams, where set |
| `AUDIOCOOL_SIGNUP_GROUP` | `signup.group` | with `signup.enabled` |
| `AUDIOCOOL_PAIRING` | `off` | with `app.pairing: false` |
| `AUDIOCOOL_PUBLIC_URL` | `app.publicUrl`, or its default | always |
| `AUDIOCOOL_TRUSTED_PROXIES` | `app.trustedProxies`, comma-separated | where set; set it to the cluster's pod network |
| `SSL_CERT_FILE` | `/etc/audiocool/provider-ca/ca.crt` | with `auth.oidc.caBundle` (the proxy and the models Job too) |
| `AUDIOCOOL_PANDEMONIUM_PYTHON` | `/models/pandemonium/venv/bin/python` | with `pandemonium` in `models.parts` |
| `AUDIOCOOL_NEMOTRON_PYTHON`, `AUDIOCOOL_SE_DICOW_PYTHON`, `AUDIOCOOL_COHERE_PYTHON` | `/models/nemo/`, `/models/sedicow/`, `/models/cohere/` + `venv/bin/python` | with `hybrid` in `models.parts` |
| `AUDIOCOOL_DEFAULT_MODEL` | `models.default` | where set |
| `OMP_NUM_THREADS` | `app.threads` | where set |
| `AUDIOCOOL_GPU_WAIT_FOR_ROOM` | `yes` | with `gpu.waitForRoom` |
| `AUDIOCOOL_GPU_HOLD` | `yes`, or the UUID given | with `gpu.hold` |

The image itself sets `HF_HUB_OFFLINE=1`. The models Job sets `HF_HUB_OFFLINE=0`,
`HF_XET_CHUNK_CACHE_SIZE_BYTES=0` (no chunk cache on the volume), and `HF_ENDPOINT` and `HF_TOKEN`
from `models.fill`.

</details>

## What stops the render

A value the chart needs that is missing, still an example, or at odds with another stops the render
with a message naming it: `AudioCool can't be installed with these values:`, then a line for each.

<details><summary>Every check</summary>

- **Missing or an example.** `image.repository`, `host`, and with the proxy
  `oauth2Proxy.existingSecret` and `oauth2Proxy.clientId`; with the proxy or sign-in,
  `auth.oidc.issuerUrl`, `auth.oidc.audience` and `auth.oidc.usersGroup`. A value of
  `image.repository`, `host`, `auth.oidc.issuerUrl`, `auth.oidc.jwksUrl`, `app.publicUrl` or
  `teams.keycloakUrl` with `example.com` or `CHANGE-ME` in it.
- **The image.** A `latest` or empty tag; `image.pullPolicy: Always`; `gpu.enabled` with a tag that
  has `-cpu` in it.
- **`host`** with a scheme, port or path.
- **No sign-in.** No `auth.oidc.issuerUrl` without `allowNoSignIn: true`; with it, an Ingress, a
  route, or a `service.type` other than `ClusterIP`.
- **The provider's keys.** An http `auth.oidc.issuerUrl` or `auth.oidc.jwksUrl` without
  `auth.oidc.insecureHttp`; `auth.oidc.jwksUrl` and `auth.oidc.jwksFile` both.
- **`app.extraArgs`**: `--remote-ui`, or any start of it from three characters (`--r`,
  `--remote`); `--no-pairing`, or any start of it that is no other option's.
- **`app.extraEnv`**: `AUDIOCOOL_REMOTE_UI`, `AUDIOCOOL_HOST`, `AUDIOCOOL_OIDC_*`,
  `AUDIOCOOL_TEAMS_*`, `AUDIOCOOL_SIGNUP_*`, `AUDIOCOOL_PAIRING`.
- **`oauth2Proxy.extraArgs`**: `--allowed-group`, `--allowed-role`, `--keycloak-group`,
  `--provider`, `--oidc-issuer-url`, `--email-domain`, `--reverse-proxy`, `--trusted-proxy-ip`,
  `--trusted-ip`, `--skip-auth-route`, `--skip-auth-regex`, `--upstream`, `--config`,
  `--alpha-config`, `--pass-authorization-header`, `--client-secret`, `--cookie-secret`,
  `--skip-auth-strip-headers`; with sign-up, `--insecure-oidc-allow-unverified-email=` anything
  but `true`.
- **`oauth2Proxy.trustedProxyIps`** with a network of every address (`/0`), or without
  `oauth2Proxy.trustedProxySetsForwardedUri: true`.
- **Pairing off.** With `app.pairing: false`, a route in `oauth2Proxy.skipAuthRoutes` other than
  `^/api/` that would let a path of the phone's API through.
- **The entrance.** `ingress` and `httpRoute` both on; `httpRoute` without `parentRefs`.
- **Models.** An empty `models.speech` (with `models.fill.enabled`) without `models.allowNoSpeech`;
  a `repo` not written `owner/name`; a `revision` that isn't 40 hex digits; a `Qwen/Qwen3-ASR-*`
  without `Qwen/Qwen3-ForcedAligner-0.6B-hf`; `models.fill.bundle.url` without its `sha256`;
  `models.default` of `hybrid` or `pandemonium` without that part.
- **GPU.** `summaries.enabled` without `gpu.enabled` or without `summaries` in `models.parts`;
  `pandemonium` or `hybrid` in `models.parts` without `gpu.enabled`.
- **NetworkPolicies.** With sign-in, an empty `networkPolicy.egressTo` unless `auth.oidc.jwksFile`
  is set; with teams, an empty one whatever the keys.
- **Teams.** Without sign-in or `teams.existingSecret` or `teams.clientId`; an issuer that isn't a
  Keycloak realm's (`.../realms/NAME`) unless `teams.keycloakUrl` is set; a `teams.parentGroup`
  that is the users or admins group or above or under either; a `teams.keycloakUrl` with the realm
  in it, or http without `auth.oidc.insecureHttp`.
- **Sign-up.** Without teams or without the proxy; an empty `signup.group`, or one that is the users
  group, the admins group or the teams' parent, or above or under one.
- **Copy-in.** Without sign-in, or without `copyIn.subject` or `copyIn.username`.
- **Forms**, by `values.schema.json`: groups as full paths with the leading slash; `app.port` 1024
  to 65535; `app.tokensLapseDays` 1 to 99999; `teams.maxPerPerson` 1 to 10000; `gpu.hold` `true`,
  `false` or `GPU-` and small hex letters; and the rest.

</details>

## See also

- `deploy/helm/audiocool/values.yaml`, whose comments say the same in more words
- [Tests of the chart and the deployment scripts](tests.md), which render these values
