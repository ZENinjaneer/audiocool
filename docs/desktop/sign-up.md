# Letting people sign up

With teams on ([Teams](teams.md)), a deployment can let people sign themselves up on Keycloak's
sign-in page, with an address at its own domains, each then waiting until an admin of AudioCool
lets them in.

```mermaid
flowchart TD
    A["Somebody signs up at Keycloak"] --> B["The waiting group"]
    B --> C["An admin decides, in Settings › People"]
    C -->|"Let in"| D["The users group: they are in"]
    C -->|"Turn away"| E["Still waiting, and told so"]
```

Keycloak keeps the rule on the domains and puts every sign-up in the waiting group (its default
group): see [Teams and sign-up in Keycloak](../deploy/keycloak.md). Nothing mails a sign-up, so
nothing proves an address is theirs: an admin lets each one in, never their address.

## Turn it on

Set `AUDIOCOOL_SIGNUP_GROUP` to the waiting group's full path (`/audiocool-signups`): never the
users or admins group or the teams' parent, nor one above or under them. Without sign-in and teams
the server doesn't start (`Can't take sign-ups: ...`).

<details><summary>When Keycloak has no such group</summary>

Where Keycloak has no such group that the teams client can see, admins are told "sign-up isn't set
up in Keycloak yet", and the log says which group it looked for.

</details>

## What somebody waiting sees

The server refuses them as anybody in neither the users nor the admins group: no space is made for
them. Their browser is shown a page (403) that says "you have signed up, and an admin of this
AudioCool has still to let you in", or "an admin of this AudioCool has turned your sign-up away",
with **Check again** (`/oauth2/start?rd=%2F`: a new sign-in, with no password while the provider's
session lasts) and **Sign out**. Their requests get 403 with the same words.

## Let people in, or turn them away

1. How many wait is beside an admin's account menu, at the top bar's end.
2. Settings › People lists who waits: each person's name, address and when they signed up, with
   **Let in** and **Turn away**.

- **Let in** puts the person in the users group through the teams client, then out of the waiting
  group; their next sign-in (Check again) is in.
- **Turn away** changes nothing at Keycloak: the server writes it in its settings folder
  (`signups.json`), and an admin can still let them in.

<details><summary>The count, the file, and who is not a sign-up</summary>

- The count is `signedIn.signUps` in `/ui/api/info` and `/ui/api/settings`, for admins only, read
  from Keycloak at most every 30 seconds and never waited on.
- `signups.json` keeps each turned away by the login's id, with when and by whom. A login deleted
  at Keycloak is forgotten there at the next listing.
- Somebody who has used AudioCool here (a space they signed in to) and has left the users group
  since is no sign-up, whatever groups they are in: they are refused as before, their phone's code
  and agents' token stop, and they aren't listed, as putting them back is an admin's choice at
  Keycloak. Nor are a login switched off, a client's service account (`service-account-*`), or
  anybody in the users or admins group.

</details>

## See also

- [Teams and sign-up in Keycloak](../deploy/keycloak.md): sign-up and the teams client
- [Signing in with a provider](sign-in.md) and [Teams](teams.md), which sign-up needs; the code is
  `desktop/audiocool_desktop/signups.py`
- [The web UI: pages and routes](api-web.md#sign-up): the admins' routes
