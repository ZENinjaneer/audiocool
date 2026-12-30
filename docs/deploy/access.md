# The way in

How requests reach the chart's server, and Keycloak's sign-in pages in AudioCool's look, for
whoever installs the chart and answers for who can reach it.

```mermaid
flowchart TD
  entrance["Ingress, HTTPRoute or yours"] --> proxy["oauth2-proxy"]
  proxy -->|"/healthz, /readyz:<br>no token"| server["Server"]
  proxy -->|"/api/, /mcp:<br>their own token"| server
  proxy -->|"other paths"| signed{"Signed in?"}
  signed -->|"yes: access token"| server
  signed -->|"no"| signin["Sign-in page, or<br>401 on /ui/api/"]
```

The server checks every token itself ([below](#what-the-proxy-lets-through)). How a browser signs
in, and what a person signed in may do: [Signing in with a provider](../desktop/sign-in.md).

## The entrance

- An **Ingress** (`ingress.enabled`), or a **Gateway API HTTPRoute** (`httpRoute.enabled`, with
  `httpRoute.parentRefs` naming the platform's gateway), or neither: point your own at the Service
  `<name>-oauth2-proxy`, port `service.port`. Not both.
- **Uploads.** A meeting's recording is uploaded whole, and the proxy waits up to an hour for the
  server: an Ingress or gateway in front needs a body size and timeout to match
  (`nginx.ingress.kubernetes.io/proxy-body-size: "0"`, and `proxy-read-timeout`). The chart's
  HTTPRoute asks for an hour.
- **HTTPS.** `https: false` only for a test cluster: browsers give the Record page the microphone
  only over HTTPS, and the session cookie would go over plain HTTP. Send HSTS ([why](#sign-out)).
- `oauth2Proxy.redirectUrl` is where the provider sends people back to
  (`https://<host>/oauth2/callback` unless set). Set it when people open the name at another port.

## What the proxy lets through

- **`oauth2Proxy.skipAuthRoutes` pass with no sign-in**: the server's `/healthz` and `/readyz`,
  the phone's API (`/api/`, unless [pairing is off](#phone-pairing-off)) and the agents' endpoint
  (`/mcp`). The proxy drops any `X-Forwarded-Access-Token` a client sent on them
  (`--skip-auth-strip-headers=true`, which the chart sets and won't let `extraArgs` undo). The
  server takes each person's own pairing code or agent token in `Authorization: Bearer` and checks
  it itself, or a provider token, which it verifies.
- **`oauth2Proxy.apiRoutes`** (`/ui/api/`, `/api/`, `/mcp`) with no sign-in are answered 401
  rather than a sign-in page.
- **A program with a provider token** in `Authorization: Bearer` gets through; the server checks it
  again.
- **Every other path** needs the proxy's sign-in.
- **The proxy signs in anybody**; the server turns away whoever is in neither group, on every
  request.
- **The server gets the access token** (`X-Forwarded-Access-Token`), never the ID token.
- **`oauth2Proxy.extraArgs`** may not hold the flags that decide who gets past the proxy and what
  it believes ([the list](values.md#what-stops-the-render)).

<details><summary>Why, and what else the chart guards</summary>

- The proxy is given no `--allowed-group` on purpose: a browser sign-in of somebody who has left
  the users group then reaches the server, which stops their phone's code and agents' token at
  once (`app.tokensLapseDays`). Turned away at the proxy, it never would, and they would work on
  until the days run out.
- `--pass-authorization-header` is left off, and the chart refuses it in `oauth2Proxy.extraArgs`.
  The server refuses an ID token in place of an access token.
- `oauth2Proxy.extraArgs` come after the chart's own flags, and oauth2-proxy takes the last of a
  flag given twice: that is why the chart refuses those flags there. A `--whitelist-domain` there
  is taken (the kind cluster needs one for its port) and adds to where the proxy may send a browser
  after sign-in and sign-out. The sign-out's `rd` can then send the person's ID token to that
  domain too, so name only AudioCool's own host.
- Every value the chart renders into a container is quoted or held to a pattern by the schema (the
  images' repositories and tags among them), so that none can end its line and add a key of its
  own, such as an environment the guards here don't see.

</details>

## Phone pairing off

`app.pairing: false`, for a deployment where nobody uses the phone app, pairs no phone: nobody,
admins included, is offered a Pair page or a pairing code, and every path of the phone's API is
answered 403 ("pairing with a phone is off on this server"), a phone paired before included
([Without phones](../desktop/hosting.md#without-phones)). The proxy then lets none of `/api/`
through without a sign-in. Agents are as before.

<details><summary>What the chart does with it</summary>

- The server is told so (`AUDIOCOOL_PAIRING=off`). It answers 403 whatever token a request carries.
- The chart leaves `^/api/` out of `oauth2Proxy.skipAuthRoutes`, whatever they are set to, and
  refuses any other route there that would let a path of the phone's API through, read as the
  proxy reads one (`METHOD=` and `METHOD!=` too). `/api/` stays among `apiRoutes` (401 rather than
  a sign-in page); the health checks and `/mcp` pass as before.
- The chart refuses `--no-pairing` in `app.extraArgs` and `AUDIOCOOL_PAIRING` in `app.extraEnv`:
  the proxy's routes follow `app.pairing` alone.
- Agents' tokens lapse as before (`app.tokensLapseDays`).
- How it was tried is in
  [the record](../evaluation/teams.md#phone-pairing-turned-off-and-the-statistics-for-admins-alone-on-a-kind-cluster).

</details>

## A sign-in page left open

A sign-in page still works for `oauth2Proxy.cookieCsrfExpire` (a day) after it was opened, and two
begun at once (two tabs) both do: the proxy gives each sign-in a cookie of its own
(`--cookie-csrf-per-request`, ten at most, the oldest going first).

<details><summary>Without it</summary>

With oauth2-proxy's default, one cookie kept for 15 minutes, a page left open overnight, or the
first of two, is answered 403 once the password is given.

</details>

## Forwarded headers

**Leave `oauth2Proxy.trustedProxyIps` empty.** The proxy then believes no `X-Forwarded-*` header,
and needs none: every address it sends people to is set. The chart takes it only with
`oauth2Proxy.trustedProxySetsForwardedUri: true` and never a network of every address (`/0`).

<details><summary>Why</summary>

With `--reverse-proxy` on and none named, oauth2-proxy would believe anybody's and match
`skipAuthRoutes` against a caller's own `X-Forwarded-Uri`, so that `X-Forwarded-Uri: /api/x` would
take any path past its sign-in (the server would still ask for a token). A controller named in
`trustedProxyIps` (the ingress controller's pods) passes on a client's own header unless it sets it
itself, and ingress-nginx passes it on (its `proxy-set-headers` ConfigMap can set it to
`$request_uri`; not tried). So `oauth2Proxy.trustedProxySetsForwardedUri: true` is your word that
each controller named sets it.

</details>

## Sign out

**Sign out ends the provider's session too**: the proxy's `/oauth2/sign_out` clears its cookie and
calls the provider's end-session endpoint with the person's ID token (`--backend-logout-url`, by
default `<issuer>/protocol/openid-connect/logout?id_token_hint={id_token}`, Keycloak's), so going
back to AudioCool asks for the password again.

- `oauth2Proxy.endSessionUrl` sets the end-session address for another provider;
  `oauth2Proxy.endProviderSession: false` leaves the provider's session alone; `app.signOutUrl`
  sends the page's Sign out elsewhere.
- A copy of the proxy's cookie taken before signing out works until the proxy next renews its token
  (`oauth2Proxy.cookieRefresh`), when the provider refuses.

> [!IMPORTANT]
> **Send HSTS from the ingress** (ingress-nginx does when it ends TLS). A sign-out link with
> `rd=http://<host>/%7Bid_token%7D` would otherwise send the person's ID token unencrypted.

<details><summary>Why HSTS</summary>

The browser is sent back to `/` on AudioCool's own host, so no other host is added to the proxy's
allowed redirects. oauth2-proxy puts the person's ID token in place of `{id_token}` in the `rd` it
sends the browser to as well, and takes as `rd` a path or an `http://` or `https://` address on
AudioCool's own host. So a link to `/oauth2/sign_out?rd=/%7Bid_token%7D` lands the browser on
`/<their ID token>`, which their history and the request logs then hold until it expires, and one
with `rd=http://<host>/%7Bid_token%7D` sends the token unencrypted, on port 80, unless the browser
already has the host's HSTS. The chart can't stop either. The token can't go to another host
(unless a `--whitelist-domain` in `oauth2Proxy.extraArgs` names one), and the server refuses an ID
token in place of an access token, so it opens nothing here.

</details>

## The provider's keys

- The server fetches the provider's keys over https only: the chart refuses an http
  `auth.oidc.jwksUrl` or `auth.oidc.issuerUrl` unless `auth.oidc.insecureHttp` (a test cluster).
- `auth.oidc.jwksUrl` fetches the keys from that address rather than by the issuer's discovery
  document (an address inside the cluster, say, for the NetworkPolicy).
- `auth.oidc.jwksFile` instead names a ConfigMap holding the provider's JWK Set (`key`, by default
  `jwks.json`), so the server fetches nothing. It reads the file again every 15 minutes and when a
  token names a key it doesn't hold: a change needs no restart. Not both.
- `auth.oidc.caBundle` names a ConfigMap with the provider's CA (`key`, by default `ca.crt`), for a
  private CA. The proxy, the server and the models Job trust it.

## The server's address and health checks

- `app.publicUrl` is the address the Pair page shows the phone (`AUDIOCOOL_PUBLIC_URL`; by default
  the base of `oauth2Proxy.redirectUrl`, or `https://<host>`).
- `app.trustedProxies` names the addresses whose `X-Forwarded-For` the server believes
  (`AUDIOCOOL_TRUSTED_PROXIES`): the cluster's pod network, as the proxy's pods' addresses change
  (with `networkPolicy` on, only the proxy reaches the server).
- With sign-in on, the kubelet checks the server at `/healthz` (started, alive) and `/readyz`
  (ready), which need no token. `app.probePath` sets one path for all three probes, for an image
  whose server has neither.

## NetworkPolicies

`networkPolicy.enabled` makes three, and one for the copy-in Job. With them and sign-in on, the
chart refuses an empty `networkPolicy.egressTo` unless `auth.oidc.jwksFile` is set, and with teams
on whatever the keys: the server needs a way to the provider's keys and to Keycloak's admin API.

<details><summary>Each policy</summary>

| Policy | Reached by | Reaches |
|---|---|---|
| the **server** | the proxy's pods only (without the proxy, what `networkPolicy.ingressFrom` names) | DNS and what `networkPolicy.egressTo` names: the provider's keys, which it fetches to verify tokens (`auth.oidc.jwksUrl` can point it at an address inside the cluster), and with teams Keycloak's admin API ([keycloak.md](keycloak.md)). It needs no internet. |
| the **proxy** | what `networkPolicy.ingressFrom` names (the ingress controller's or gateway's namespace) | not limited: it reaches the provider and the server |
| the **models Job** | nothing | anywhere while it downloads; nowhere but DNS while it waits for a bundle copied in |
| the **copy-in Job**, when there is one | nothing | nothing (`kubectl cp` and `exec` go through the kubelet, not the pod's network) |

An empty `ingressFrom` lets in anything in the cluster. DNS is `networkPolicy.dns` (by default the
pods `k8s-app: kube-dns` in `kube-system`). Without a way to the keys the server would turn
everybody away.

</details>

## Sign-in pages in AudioCool's look

Keycloak's pages on the way in (signing in, a first sign-in's new password, signing up, errors,
signing out) can be in AudioCool's look, dark unless the person chose otherwise: the login theme
`audiocool`, in `deploy/keycloak/themes/audiocool`, which needs no internet. The kind cluster's
Keycloak has it. For your own:

1. **Put it in Keycloak**, then start Keycloak again (in production mode it reads a theme only as it
   starts): the folder in `/opt/keycloak/themes/audiocool`, or a JAR of it in
   `/opt/keycloak/providers/` followed by `kc.sh build` for a Keycloak started `--optimized` (a
   plain `kc.sh start` builds it in). The Keycloak Operator takes an image of your own
   (`spec.image`).

   ```dockerfile
   COPY deploy/keycloak/themes/audiocool /opt/keycloak/themes/audiocool
   ```

   ```sh
   python3 -I deploy/keycloak/theme-jar.py     # or the JAR: writes audiocool-theme.jar (--out FILE)
   ```

2. **Set the realm to it**: *Realm settings*, *Themes*, *Login theme* `audiocool`; in a realm other
   applications share, on the proxy's client instead (*Clients*, the client, *Login settings*,
   *Login theme*). A theme Keycloak hasn't got gives its own pages.

   ```sh
   kcadm.sh update realms/<realm> -s loginTheme=audiocool
   ```

3. **Name the realm AudioCool** (*Realm settings*, *General*, *Display name*): Keycloak's own
   words in other languages, its emails and its account console use that name.
4. **A hint under the sign-up form's email field**, if you want one: the email attribute's
   `inputHelperTextAfter` annotation (*Realm settings*, *User profile*, `email`, *Annotations*):
   the words, or `${key}` with the key's words in the realm's *Localization*.

`desktop/tools/signin_look_check.py --keycloak <address> --realm <realm>` checks the pages in
Chrome, light and dark ([tools.md](../desktop/tools.md);
[the record](../evaluation/teams.md#sign-in-pages-in-audiocools-look)).

<details><summary>More of the theme</summary>

- It is Keycloak 26's own `keycloak.v2` pages with the app's name, icon, colours, type and words,
  and shows AudioCool where Keycloak would show the realm's name. The pages read the app's theme
  button only where Keycloak is at the app's own address. The theme loads no font and nothing from
  another address and has no page template of its own, so the fields and buttons are Keycloak's.
- The JAR is the way Keycloak's guide to themes has a theme kept in production; `theme-jar.py`
  uses Python's own library, no Java, prints the JAR's SHA-256, and the same folder makes the same
  JAR byte for byte.
- Browsers keep a theme's files up to 30 days, at an address Keycloak makes anew only when it is
  built (a new image, `kc.sh build`, or a plain start that builds), so after a plain restart of a
  Keycloak built before they may show the old look.
- The theme's pages say AudioCool whatever the realm is called, but in a language other than
  English (where the realm has more than one) their words are Keycloak's own.
- The theme puts the email hint under the field in the app's look; its words are the deployment's.
  A refusal (an address the realm doesn't take, by the email's validators) is shown under the field
  in the app's error colour.
- The theme's own words are in `login/messages/messages_en.properties`; a realm's *Localization*
  texts take their place, key by key.
- `signin_look_check.py` checks the name, the colours against `app.css`, contrast, the keyboard's
  focus, and that nothing is fetched from another address.

</details>

## See also

- [Teams and sign-up in Keycloak](keycloak.md)
- [The chart's values](values.md#the-proxy): every `oauth2Proxy.*`
- [Signing in, through a browser](../evaluation/teams.md#signing-in-through-a-browser), in the
  record
