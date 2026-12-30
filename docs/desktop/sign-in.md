# Signing in with a provider

To run AudioCool Desktop for several people, put it behind an identity provider:
[oauth2-proxy](https://oauth2-proxy.github.io/oauth2-proxy/) signs each browser in with Keycloak,
and the server checks every request's token itself. Each person then has a space of their own
([Each person's space](spaces.md)); without these settings it is the single-user app.

```mermaid
sequenceDiagram
    participant B as Browser
    participant P as oauth2-proxy
    participant K as Keycloak
    participant S as AudioCool server
    B->>P: open the page
    P->>K: sign the person in
    K-->>P: access token, with their groups
    P->>S: the request and the access token
    S->>K: the provider's keys (kept, fetched again)
    S-->>P: the page, if the token is good and in a group
    P-->>B: the page
```

## How it works

The server checks the token itself, so a request that gets round the proxy gets nothing, and the
proxy's `X-Forwarded-User` and `X-Forwarded-Groups` aren't believed. Besides a provider's token,
only a person's own pairing code (their phone, on `/api/...`) and agent token (their agents, on
`/mcp`) let a request in: not the server's own code or token, not coming from the server's own
machine, not `--remote-ui`. The provider tried is Keycloak (OpenID Connect); one that doesn't mark
access tokens as Keycloak or RFC 9068 does isn't taken.

## What you need

- A Keycloak realm with a group for the people who may use it and, if you want admins, one for
  them.
- oauth2-proxy beside the server (in the same pod, say).
- PyJWT and cryptography, which `desktop/requirements.txt` installs.

In Kubernetes the chart does all of this ([The way in](../deploy/access.md),
[Teams and sign-up in Keycloak](../deploy/keycloak.md)).

## Set up Keycloak and oauth2-proxy

1. **In Keycloak**, give the proxy's client (`audiocool` here: confidential, standard flow):
   - an *Audience* mapper in the client's own (dedicated) scope, Included Client Audience
     `audiocool`, **Add to access token** on; without it the tokens don't name this client in
     `aud`, and are refused. (In a scope shared with other clients, their tokens name `audiocool`
     too, and are still refused unless their client is in `AUDIOCOOL_OIDC_CLIENTS`.)
   - a client scope `groups` with a *Group Membership* mapper: Token Claim Name `groups`, Full
     group path on, **Add to access token** on. The provider must put the groups in the access
     token: without them nobody is let in.
   - the `basic` client scope left on: it puts `sub`, the person's lasting id, in the access
     token (Keycloak 25 and later);
   - access tokens signed as Keycloak does by default (RS256); not "lightweight", and not bound
     to a key (DPoP), which are refused.
2. **Run oauth2-proxy** with these flags (each is also an `OAUTH2_PROXY_...` variable; why each is
   there is folded below):

   ```text
   --provider=keycloak-oidc
   --oidc-issuer-url=https://sso.example.com/realms/example
   --client-id=audiocool
   --client-secret-file=/etc/oauth2-proxy/client-secret     # the secret alone, no newline at its end
   --cookie-secret-file=/etc/oauth2-proxy/cookie-secret     # 32 random bytes: dd if=/dev/urandom bs=32 count=1
   --code-challenge-method=S256
   --redirect-url=https://audiocool.example.com/oauth2/callback
   --scope="openid profile email groups"
   --email-domain=*                      # the server's groups decide who comes in; without it, nobody does
   --pass-access-token=true              # the access token, in X-Forwarded-Access-Token: needed
   --cookie-refresh=4m                   # shorter than Keycloak's access token lifespan (5 minutes unless changed)
   --cookie-secure=true --cookie-samesite=lax
   --cookie-csrf-per-request=true --cookie-csrf-expire=24h --cookie-csrf-per-request-limit=10   # a sign-in page left open, or two at once, still signs in
   --skip-jwt-bearer-tokens=true         # scripts with a token of their own (below)
   --api-route=^/ui/api/ --api-route=^/mcp$ --api-route=^/api/
   --skip-auth-route=^/(healthz|readyz)$
   --skip-auth-route=^/api/ --skip-auth-route=^/mcp$   # the phone and agents: the server checks their codes
   --http-address=0.0.0.0:4180           # its default, 127.0.0.1:4180, can't be reached from outside the pod
   --upstream=http://127.0.0.1:8765/
   ```

3. **Start the server** with `--host 127.0.0.1`, so that nothing but the proxy reaches it (a
   probe from outside the pod then goes through the proxy), and the settings below:

   ```sh
   AUDIOCOOL_OIDC_ISSUER=https://sso.example.com/realms/example \
   AUDIOCOOL_OIDC_AUDIENCE=audiocool \
   AUDIOCOOL_OIDC_USERS_GROUP=/audiocool-users \
   AUDIOCOOL_OIDC_ADMINS_GROUP=/audiocool-admins \
   AUDIOCOOL_TRUSTED_PROXIES=127.0.0.1 \
   ./run.sh --host 127.0.0.1
   ```

4. **Make Sign out end the provider's session** (below).

<details><summary>Why each proxy flag</summary>

[oauth2-proxy's options](https://oauth2-proxy.github.io/oauth2-proxy/configuration/overview):

| Flag | Why |
|---|---|
| the secret files | Files (or `OAUTH2_PROXY_CLIENT_SECRET` and `OAUTH2_PROXY_COOKIE_SECRET` from a secret), not values on the command line, where anybody who can see the process list or the pod's spec could read them. |
| `--cookie-refresh` | Without it the proxy never renews the access token it passes on, and once that has run out every request is refused until the person signs in again. oauth2-proxy's advice is the token's lifespan less a minute. |
| `--skip-auth-route` for `/api/` and `/mcp` | The phone and agents have no login with the provider: the proxy lets them through and the server checks the code they bring. Every other route still needs the proxy's login. |
| `--skip-auth-strip-headers` | Keep it on (it is unless changed), so that on those routes the proxy drops an `X-Forwarded-Access-Token` a caller sent itself. |
| `--pass-authorization-header` | Leave it off: it passes the ID token, which is for the proxy, and a request that carries it as well as the access token is refused. |
| `--allowed-group` | Don't give it. The server turns away whoever is in neither group, and it has to see the browser sign-in of somebody who has left the users group to stop their phone's code and agents' token at once; turned away at the proxy, that sign-in never reaches it. |
| `--reverse-proxy` | Leave it off, behind an ingress or a gateway too: with every address the proxy sends people to set (`--redirect-url`), nothing needs it. With it on and no `--trusted-proxy-ip`, oauth2-proxy believes anybody's `X-Forwarded-Uri` and matches `--skip-auth-route` against it, so `X-Forwarded-Uri: /api/x` takes any path past its sign-in (the server still asks for a token); an ingress controller named in `--trusted-proxy-ip` passes a client's own header on unless it sets that header itself (ingress-nginx passes it on). |

</details>

### Sign out

> [!IMPORTANT]
> Sign out has to end the provider's session too, or the next person on that browser is signed
> straight back in as the last one while the provider's session lasts.

The chart (`deploy/helm/audiocool`) does it in the proxy: oauth2-proxy's `--backend-logout-url`
calls Keycloak's logout with the person's ID token, and `AUDIOCOOL_SIGNOUT_URL` is
`<public address>/oauth2/sign_out?rd=%2F`. Another way is `/oauth2/sign_out?rd=` followed by
Keycloak's logout address, URL-encoded, with Keycloak's host in the proxy's `--whitelist-domain`.

### Check that it worked

- `curl https://audiocool.example.com/readyz` answers `{"ok": true}` once the server can check
  tokens, and 503 until then; `/healthz` answers whenever the server does. Both answer without a
  token, and say nothing else.
- Open the address in a browser and sign in: somebody in neither group gets a page saying their
  account isn't allowed, with a Sign out button.

## Settings

Sign-in is on as soon as any `AUDIOCOOL_OIDC_*` name is in the environment, even empty (as a
chart renders a value nobody set). Then a needed one missing or empty, a name that isn't one of
these, or a value that makes no sense stops the server before it starts: it never runs without the
login it was meant to have. `AUDIOCOOL_PUBLIC_URL`, `AUDIOCOOL_TRUSTED_PROXIES`,
`AUDIOCOOL_SIGNOUT_URL` and `AUDIOCOOL_TOKENS_LAPSE_DAYS` are read only while sign-in is on, and a
bad value of one stops the server too. [settings.md](settings.md) lists every variable.

**Groups** are named by their full path, as Keycloak writes them with "Full group path" on
(`/audiocool-users`); a bare name stops the server, and a token with bare names lets nobody in (any
group of that name anywhere in the realm would share it), and the log says to turn it on. Somebody
in a subgroup (`/audiocool-users/team-a`) is in the group too, as Keycloak's subgroups take their
parent's roles, so whoever may make subgroups of the admins group makes admins: that should be
nobody but the realm's own administrators. A group that only begins the same way
(`/audiocool-users-old`) is another group, and case counts. Realm and client roles don't stand in
for groups.

<details><summary>Every variable of sign-in</summary>

| Variable | | Example | What it is |
|---|---|---|---|
| `AUDIOCOOL_OIDC_ISSUER` | needed | `https://sso.example.com/realms/example` | the tokens' `iss`, exactly (Keycloak: the realm's address, no trailing slash) |
| `AUDIOCOOL_OIDC_AUDIENCE` | needed | `audiocool` | what a token's `aud` must name: the proxy's client id |
| `AUDIOCOOL_OIDC_USERS_GROUP` | needed | `/audiocool-users` | who may use it: a group's full path |
| `AUDIOCOOL_OIDC_ADMINS_GROUP` | | `/audiocool-admins` | who manages it, through the browser (they may use it too), and sees who spoke how much ([sharing.md](sharing.md)): a group's full path |
| `AUDIOCOOL_OIDC_GROUPS_CLAIM` | | `groups` (the default) | the claim the groups are in |
| `AUDIOCOOL_OIDC_CLIENTS` | | `audiocool,audiocool-cli` | the clients whose tokens are taken (`azp`); unless given, the proxy's alone (the audience) |
| `AUDIOCOOL_OIDC_JWKS_URL` | | `https://keycloak.sso.svc:8443/realms/example/protocol/openid-connect/certs` | where the provider's keys are, instead of its discovery document |
| `AUDIOCOOL_OIDC_JWKS_FILE` | | `/etc/audiocool/jwks.json` | or a file of them (a JWK Set); not both |
| `AUDIOCOOL_OIDC_INSECURE_HTTP` | | `yes` | take the issuer and the keys over plain `http://`: for a test cluster only (below); `yes`, `true`, `on`, `1`, or `no`, `false`, `off`, `0`, empty |

Behind the proxy:

| Variable | Unset | What it does |
|---|---|---|
| `AUDIOCOOL_PUBLIC_URL` | the address the browser asked for (its `Host`, and `X-Forwarded-Proto`) | the address the Pair page gives the phone, such as `https://audiocool.example.com` (with a port, if any; no path). Its host also counts as the server's own name for `/mcp`'s check of a web page's `Origin`. |
| `AUDIOCOOL_TRUSTED_PROXIES` | every request behind a proxy counts as the proxy's | the proxies in front, addresses or networks (`127.0.0.1, 10.0.0.0/8`). After 10 wrong codes in a minute from one address, its wrong guesses are slowed down; from a proxy named here, `X-Forwarded-For` is read back past each named proxy to find that address. With oauth2-proxy beside the server, name `127.0.0.1`, and the ingress's network if one is in front of it. Nothing else reads `X-Forwarded-For` (uvicorn's own reading of it is off). |
| `AUDIOCOOL_SIGNOUT_URL` | `/oauth2/sign_out`, the proxy's sign-out | where the page's Sign out goes: a path on the server or an `http(s)://` address (`signedIn.signOutUrl`) |
| `AUDIOCOOL_TOKENS_LAPSE_DAYS` | `30` | the days a person's pairing code and agent token work after their last browser sign-in; `0` turns this off ([spaces.md](spaces.md#codes-that-lapse)) |

</details>

## What the server checks on a token

A token is taken only when it is a signed access token from this provider, for this proxy's client,
within its times, naming a person in the users or admins group.

<details><summary>The five checks</summary>

1. Signed by one of the provider's published keys, with an RS, PS, ES or EdDSA signature; never
   `none`, never a shared secret (RSA keys shorter than 2048 bits are left out).
2. Its `iss` is `AUDIOCOOL_OIDC_ISSUER` exactly, its `aud` names `AUDIOCOOL_OIDC_AUDIENCE`, and it
   was issued (`azp`) to the proxy's client or to one in `AUDIOCOOL_OIDC_CLIENTS`.
3. Within its times, give or take 30 seconds for clocks.
4. An access token, said so (Keycloak's `typ` `Bearer`, or RFC 9068's `at+jwt` header): not an ID
   or refresh token, and not bound to a key (DPoP).
5. It names a person (`sub`) in the users group or the admins group, and is the request's only
   token (not one in `X-Forwarded-Access-Token` and another in `Authorization`).

</details>

### The provider's keys

The keys come from the issuer's discovery document, over HTTPS only. In a cluster, point
`AUDIOCOOL_OIDC_JWKS_URL` at the Keycloak inside it by its service's HTTPS address, which needs no
way out to the internet (a private authority's certificate is trusted with the usual
`SSL_CERT_FILE`, PEM). With no network to a provider at all, put its key set in a file
(`AUDIOCOOL_OIDC_JWKS_FILE`) and replace the file when the provider's keys change. If the keys
can't be had, nobody gets in (503), and the log says what went wrong.

<details><summary>How the keys are fetched, and plain HTTP</summary>

No redirect is followed, and the discovery document (`/.well-known/openid-configuration`) must
name the issuer given here as its `issuer`. The keys are fetched again every 15 minutes, so that a
key the provider has dropped is dropped here too, and at once when a token names a key that isn't
known (rotated keys), but not more than once in 30 seconds. Those already held are used for up to
an hour while the provider doesn't answer.

Over plain HTTP, whoever can answer for that address between the server and the provider (another
pod, a spoofed name) could hand over keys of their own and sign in as anybody, admins included.
`AUDIOCOOL_OIDC_INSECURE_HTTP=yes` allows it anyway, for a test cluster whose Keycloak has no
certificate, and the server warns about it as it starts.

</details>

**How soon a change in Keycloak counts.** Somebody taken out of the groups, or disabled, keeps
access until their access token runs out (Keycloak's Access Token Lifespan, 5 minutes unless
changed, and 30 seconds for clocks): keep that lifespan short. A key the provider has dropped (one
that leaked, say) is taken for up to 15 minutes, or an hour while the provider can't be reached;
restarting the server drops it at once.

## Scripts with a token of their own

Scripts and agents can send a provider's token of their own as `Authorization: Bearer ...`, through
the proxy (`--skip-jwt-bearer-tokens`) or straight to the server. It works on the web UI's API
(`/ui/api/...`, with `X-AudioCool: 1` on changes), the phone's (`/api/v1/...`) and the agents'
(`/mcp`); on the last two only in `Authorization`, not as one the proxy added for a browser's
cookie. With Keycloak, make a public client `audiocool-cli` with the device authorization grant
on, the same Audience mapper and the `groups` scope, name it in `AUDIOCOOL_OIDC_CLIENTS`
(`audiocool,audiocool-cli`), and then:

```sh
SSO=https://sso.example.com/realms/example/protocol/openid-connect
curl -s $SSO/auth/device -d client_id=audiocool-cli -d "scope=openid groups"   # open verification_uri_complete, sign in
TOKEN=$(curl -s $SSO/token -d client_id=audiocool-cli -d device_code=<device_code> \
          -d grant_type=urn:ietf:params:oauth:grant-type:device_code | jq -r .access_token)
curl -H "Authorization: Bearer $TOKEN" https://audiocool.example.com/api/v1/sessions
```

- Ask for the `groups` scope unless it is one of the client's default scopes: without it the
  token has no groups, and is let in nowhere. The token lasts as long as Keycloak's access tokens
  do (5 minutes unless changed); the same answer has a refresh token for the next one.
- Admins are admins through the browser only: a token issued to any client but the proxy's own
  has a user's rights at most. A member of the admins group is let in by a script's token only if
  they are in the users group too, and then as a user.

> [!WARNING]
> The device grant has a risk (RFC 8628, section 5.4): anybody can start a sign-in as
> `audiocool-cli` and send a colleague the link, and whoever signs in through it hands over their
> tokens. Turn on the client's "Consent required", keep its device codes' lifespan short, and tell
> people never to sign in from a link somebody sent. Not needed? Leave it out,
> `AUDIOCOOL_OIDC_CLIENTS` unset.

## When something goes wrong

The answer says little on purpose; the server's log says why, in a line that begins
`Refused <method> <path>:`.

<details><summary>Every message and what it means</summary>

| You see | What it means |
|---|---|
| the server stops at start: `Can't sign people in: ...` | a needed setting is missing or empty, a name isn't one of the settings, a group isn't a full path, or a value makes no sense; the message names it. Teams and sign-up stop it the same way (`Can't keep teams: ...`, `Can't take sign-ups: ...`). |
| `Nobody can sign in yet: ...` in the log at start, and `/readyz` answers 503 | the provider's keys can't be had yet; nobody gets in until they can |
| 503 `sign-in is unavailable at the moment; try again shortly` | the keys can't be had now |
| 401 `sign in again` | the token was refused. The log's `the token isn't for 'audiocool'` or `has no 'aud' claim`: the Audience mapper is missing; `the token has no 'sub' claim`: the `basic` scope is off; `a token of kind 'ID'` or `one token in x-forwarded-access-token and another in Authorization`: the proxy passes the ID token (`--pass-access-token` off, or `--pass-authorization-header` on); `the token was issued to the client ...`: a client not in `AUDIOCOOL_OIDC_CLIENTS`; `the token has expired`: `--cookie-refresh` missing or longer than the token's lifespan |
| 403 `your account isn't allowed to use this AudioCool` | the person is in neither group; the log says which case: bare group names, an admin using a script's token who isn't in the users group, or no `groups` claim. Of that last it says the person is in no group at all (Keycloak's mapper then leaves the claim out) or the provider doesn't put the groups in the access token; once a token of the same client has had the claim since the server started, it says the person is in no group. |
| 401 `sign in: send your token as Authorization: Bearer` | a request to `/api/...` or `/mcp` whose token came from the proxy's cookie |
| 401 `missing or wrong pairing code` or `missing or wrong agent token` | wrong, or lapsed ([spaces.md](spaces.md#codes-that-lapse)); the log says which |
| 403 `your space here was set up for somebody else: ask an admin of this AudioCool to see to it` | the space was copied in for another username ([spaces.md](spaces.md#moving-a-single-user-library-in)) |
| 403 `missing X-AudioCool header` | a change to `/ui/api/...` without `X-AudioCool: 1` |
| 403 `no web page may use /mcp` | a web page of another origin asked |

Somebody turned away still holds a session at the proxy and the provider, so a browser navigating
to a page (`Sec-Fetch-Mode: navigate`, or without it an `Accept` preferring `text/html`) gets a
small page saying their account isn't allowed, with a Sign out button for the next person on that
browser: no script, a `Content-Security-Policy` that lets nothing else load, kept by no cache.
Every other refusal is JSON on `/ui/api/...`, `/api/...` and `/mcp`, and a line of text elsewhere.

</details>

## See also

- [Each person's space](spaces.md): what each person has once signed in
- [Sharing a meeting](sharing.md), [Teams](teams.md), [Letting people sign up](sign-up.md)
- [Host AudioCool Desktop on a server](hosting.md)
