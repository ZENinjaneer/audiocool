"""Makes and looks after the logins of the kind cluster's realm, through Keycloak's admin API, as
Keycloak's own administrator (the state folder's keycloak-admin). login.sh runs it.

    python3 -I login.py --state DIR --keycloak URL --realm REALM add NAME [--admin] [--out FILE]
    python3 -I login.py ... reset NAME [--out FILE]
    python3 -I login.py ... off NAME [NAME ...]
    python3 -I login.py ... on NAME [NAME ...]
    python3 -I login.py ... list
    python3 -I login.py ... unlock NAME [NAME ...]
    python3 -I login.py ... guard
    python3 -I login.py ... remember
    python3 -I login.py ... signup [--domains DOMAIN[,DOMAIN...]] [--check]
    python3 -I login.py ... domains [add|remove|set DOMAIN ...]
    python3 -I login.py ... look
    python3 -I login.py ... teams [--realm-file FILE]
    python3 -I login.py ... rename --from OLD [--check]

``add`` makes a login for a person: the username, in the realm's users group, and in its admins
group too with --admin (an admin of AudioCool). It has a one-time password, which the person
must change at their first sign-in, where Keycloak also asks them for their name and email (so
none is given here). ``reset`` gives a login a new one-time password, to be changed at the next
sign-in. Either writes the password to FILE (by default STATE/logins/NAME.password), a new file
that only its owner can read, and nowhere else: it is never a program's argument, never printed
and never logged. ``off`` switches logins off (they can't sign in, and their sessions at Keycloak
are ended) and ``on`` back on; the checks' invented people (ada, grace, mallory) are switched off
and on the same way. ``list`` says each login's username, id (the subject a person's space is
keyed by, which copy-in.sh wants), whether it is on, whether it is an admin of AudioCool, and
whether its first sign-in is still to come, and whether it is locked out.

``guard`` turns on the realm's brute-force detection, Keycloak's own, at Keycloak's default
thresholds and temporary only (never a permanent lockout): a login that gets its password wrong
again and again is locked out for a while, its right password refused too, and let in again once
the wait has passed. up.sh runs it on every run of a kept instance, so that a database made
before it, which realm.json doesn't reach, has it too. It sets nothing else: no password policy.
``unlock`` lets a locked-out login in again at once.

``remember`` puts Keycloak's own "Remember me" box on the realm's sign-in page. Ticked, a
sign-in lasts through 12 hours away and for 7 days at most; unticked, as Keycloak's defaults
have it, through 30 minutes away (no AudioCool page open, or the computer asleep) and for 10
hours at most, which it leaves as they are. up.sh runs it on every run, of a test cluster as of a
kept instance: through the admin API, as for ``guard``, so that a database made before it has it
too, and so that realm.json, whose sum starts Keycloak again when it changes, stays as it was.

``signup`` puts sign-up's settings into the realm (the chart's ``signup.*``;
docs/deploy/keycloak.md, "Sign-up"): people sign up themselves on the sign-in page with an address
at one of the domains the realm takes, and wait in the group /audiocool-signups until an admin of
AudioCool lets them in (AudioCool puts them in the users group then, through its teams client). So:
that group, made if the realm hasn't it, and the realm's default group, which every login made after
it is put in (a sign-up, and a login made through the admin API: ``add`` takes its own out again);
the address rule, a pattern of the declarative user profile on the address, with a message that
names the domains, and words under the sign-up form's address field that name them before anybody is
refused; the address editable by the person only, not through the admin API (so the rule never
stops ``off`` or ``on`` for a login whose address is at another domain), and Keycloak's update-email
action on (so that a login's address is theirs to change only through it, and the rule never asks
a login made before it to change one at sign-in: Keycloak 26.8 doesn't check an address that
can't be changed where it is shown); registration on while the realm takes some domain, and off
while it takes none; and the service accounts of the realm's clients taken out of the waiting
group, which a client made after it would otherwise be in. The domains are kept in a realm
attribute (audiocool.signupDomains); ``--domains`` replaces them, and without it the realm's own
stay. up.sh runs it on every run, as for ``remember``: a test cluster's with the kind realm's
domain (audiocool.test), a kept instance's with what AUDIOCOOL_KIND_SIGNUP_DOMAINS names, or none
(its realm's stay). The permissions that let the teams client let people in are realm.json's,
which a kept instance gets from ``teams``. With --check it only checks the domains given, as it
would take them, and asks Keycloak nothing: up.sh does so before it makes anything (env.sh's
signup_domains_ok), so that domains it can't take stop it before a cluster is half made, or
before rename-realm.sh has stopped an instance.

``domains`` says which domains the realm takes sign-ups at, and with ``add``, ``remove`` or
``set`` changes them at once, in the realm's running Keycloak: AudioCool is told of none of them,
so it needn't start again. With none left, nobody can sign up.

``look`` gives the realm's sign-in pages AudioCool's look: its login theme ``audiocool``
(deploy/keycloak/themes/audiocool, which up.sh mounts into Keycloak's pod), and the name
AudioCool where Keycloak shows the realm's (the theme puts the app's name on its pages whatever
the realm is called; the name is for what the theme doesn't draw, such as Keycloak's own pages
in a language the theme has no words for). It stops, setting nothing, if Keycloak hasn't the
theme, as a realm set to a theme Keycloak can't find shows Keycloak's own pages instead. up.sh
runs it on every run, of a test cluster as of a kept instance, whose database realm.json's
loginTheme doesn't reach.

``teams`` gives the realm what realm.json has for teams (the chart's ``teams.*``;
docs/deploy/keycloak.md, "Set up teams at Keycloak"): the realm's fine-grained admin permissions on,
the parent group /audiocool-teams, AudioCool's client audiocool-teams with the state folder's
teams-client-secret, the permissions that let that client's service account keep the teams, and the
realm's own command-line client (admin-cli) taking nobody's password. up.sh runs it on every run of
a kept instance, whose database may have been made before them (realm.json reaches only a new one).
What is missing is made, what is there is set as realm.json has it, so a second run changes
nothing; a permission whose groups the realm hasn't (realm.json's other-team, a group for the
checks) is left out. A permission set again gets realm.json's policies in place of its own: an
earlier realm.json's denies applied the negative policy alone, which let everybody but the client
in. It ends by signing in as that client and reading the parent group with its token, as
AudioCool does.

``rename`` gives the realm called OLD the name of the realm given (--realm). Keycloak keeps all
that is in it as it is: the realm's id, every login's id (the subject a person's space is keyed
by), its password and groups, the groups' ids and paths, the clients and their secrets, the teams
client's permissions and the sessions at Keycloak. What changes is its issuer, which every token
names: Keycloak refuses the tokens it gave under the old name from then on (the refresh tokens
too), and so does AudioCool, whose spaces are keyed by the issuer. rename-realm.sh runs it, with
the server and the proxy stopped, and moves every space to the new issuer. Run again once the
realm is renamed, it says so and changes nothing; a Keycloak with both realms, or with neither,
is refused, with nothing changed. With --check it only says which of those it is, by its exit
status too: 0 if it would rename the realm, 3 if the realm is renamed already, 1 if it would
refuse.

Only Python's standard library; the names *.audiocool.test are sent to 127.0.0.1 here.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

_getaddrinfo = socket.getaddrinfo


def _local(host, *args, **kwargs):
    if isinstance(host, str) and host.endswith(".audiocool.test"):
        host = "127.0.0.1"
    return _getaddrinfo(host, *args, **kwargs)


socket.getaddrinfo = _local

#: The realm's groups (realm.json): who may use AudioCool, and who is an admin of it.
USERS_GROUP, ADMINS_GROUP = "/audiocool-users", "/audiocool-admins"
#: The parent of the teams (realm.json, and the chart's teams.parentGroup by default); AudioCool's
#: client for Keycloak's admin API (the chart's teams.clientId); and Keycloak's own client of the
#: realm's fine-grained admin permissions, which holds them.
TEAMS_GROUP, TEAMS_CLIENT, PERMISSIONS_CLIENT = "/audiocool-teams", "audiocool-teams", "admin-permissions"
#: Sign-up (``signup``, ``domains``): the group of the people who signed up and wait for an admin of
#: AudioCool (realm.json's, and the chart's signup.group by default), the realm attribute that keeps
#: the domains whose addresses may sign up, Keycloak's update-email action, and the annotation of
#: the user profile whose words the sign-up form shows under the address field.
SIGNUP_GROUP, DOMAINS_ATTRIBUTE, UPDATE_EMAIL = "/audiocool-signups", "audiocool.signupDomains", "UPDATE_EMAIL"
HINT = "inputHelperTextAfter"
#: A domain as ``domains`` takes it: a name of letters, digits and hyphens in two parts or more,
#: lower case (Keycloak keeps addresses so), with no wildcard.
DOMAIN = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?")
#: The realm's own command-line client, and what of it realm.json sets so that nobody signs in at it.
ADMIN_CLI = "admin-cli"
CLOSED = ("standardFlowEnabled", "implicitFlowEnabled", "directAccessGrantsEnabled", "serviceAccountsEnabled")
#: As fill-realm.py has it: Keycloak keeps usernames in lower case.
USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
#: A realm's name as rename takes it: one that is a single part of an address as it is.
REALM_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


class Failed(Exception):
    """What went wrong, said to the operator (never with a password in it)."""


class Keycloak:
    """The admin API of one realm, as the master realm's admin."""

    def __init__(self, base: str, realm: str, admin_password: str, admin: str = "admin"):
        self.base, self.realm = base.rstrip("/"), realm
        status, body = self._call("POST", f"/realms/master/protocol/openid-connect/token", form={
            "grant_type": "password", "client_id": "admin-cli", "username": admin, "password": admin_password})
        if status != 200:
            raise Failed(f"Keycloak's administrator couldn't sign in at {self.base} ({status}): is it the state folder's keycloak-admin?")
        self.token = json.loads(body)["access_token"]

    def _call(self, method: str, path: str, body=None, form: dict | None = None, token: str | None = None) -> tuple[int, str]:
        """``token`` is another's (``""``: none); by default, the administrator's."""
        headers = {"User-Agent": "audiocool-kind-login"}
        data = None
        if form is not None:
            data = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        bearer = getattr(self, "token", None) if token is None else token
        if bearer:
            headers["Authorization"] = f"Bearer {bearer}"
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")
        except OSError as e:
            raise Failed(f"Keycloak can't be reached at {self.base}: {e}") from None

    def call(self, method: str, path: str, body=None, want: tuple[int, ...] = (200, 201, 204)):
        status, text = self._call(method, f"/admin/realms/{self.realm}{path}", body=body)
        if status not in want:
            # Keycloak's own words (an error's name), not the request, which may hold a password.
            try:
                said = json.loads(text)
                said = said.get("errorMessage") or said.get("error") or said if isinstance(said, dict) else said
            except ValueError:
                said = text[:200]
            raise Failed(f"Keycloak refused {method} {path.split('?')[0]} ({status}): {said}")
        return json.loads(text) if text.strip() else None

    def user(self, username: str) -> dict | None:
        found = self.call("GET", "/users?" + urllib.parse.urlencode({"username": username, "exact": "true"}))
        found = [u for u in found if u.get("username") == username]
        return found[0] if found else None

    def need(self, username: str) -> dict:
        found = self.user(username)
        if found is None:
            raise Failed(f"the realm {self.realm} has no login {username}")
        return found

    def group_id(self, path: str) -> str:
        for group in self.call("GET", "/groups?" + urllib.parse.urlencode({"search": path.lstrip("/"), "exact": "true"})):
            if group.get("path") == path:
                return group["id"]
        raise Failed(f"the realm {self.realm} has no group {path}")

    def groups_of(self, uid: str) -> list[str]:
        return [g.get("path") for g in self.call("GET", f"/users/{uid}/groups")]

    def group(self, path: str) -> dict | None:
        found = self.call("GET", "/group-by-path/" + urllib.parse.quote(path.lstrip("/")), want=(200, 404))
        return found if isinstance(found, dict) and found.get("id") and found.get("path") == path else None

    def client(self, client_id: str) -> dict | None:
        found = self.call("GET", "/clients?" + urllib.parse.urlencode({"clientId": client_id}))
        found = [c for c in found if c.get("clientId") == client_id]
        return found[0] if found else None

    def themes(self, kind: str) -> list[str]:
        """The names of the themes of a kind ("login", "account", ...) that Keycloak has."""
        status, text = self._call("GET", "/admin/serverinfo")
        if status != 200:
            raise Failed(f"Keycloak didn't say which themes it has ({status})")
        try:
            return [t.get("name") for t in json.loads(text).get("themes", {}).get(kind, [])]
        except (ValueError, AttributeError):
            raise Failed("Keycloak's server info isn't what it should be (no list of themes)") from None


def one_time_password() -> str:
    return secrets.token_urlsafe(18)


def password_file(state: Path, username: str, given: Path | None) -> Path:
    return given if given is not None else state / "logins" / f"{username}.password"


def write_password(path: Path, password: str) -> None:
    """The password into ``path``, a file only its owner can read (made so before anything is in
    it); its folder is made, only its owner's, where it isn't there."""
    if not path.parent.exists():
        path.parent.mkdir(mode=0o700, parents=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, (password + "\n").encode())
    finally:
        os.close(fd)


def add(kc: Keycloak, username: str, admin: bool, out: Path) -> None:
    if kc.user(username) is not None:
        raise Failed(f"the realm {kc.realm} has a login {username} already (login.sh reset {username} gives it a new one-time password)")
    groups = [USERS_GROUP] + ([ADMINS_GROUP] if admin else [])
    ids = [kc.group_id(g) for g in groups]
    # Keycloak asks for what a login lacks at its first sign-in: a new password (the one given is
    # temporary) and the person's name and email (UPDATE_PROFILE).
    kc.call("POST", "/users", {"username": username, "enabled": True, "requiredActions": ["UPDATE_PROFILE"]})
    made = kc.need(username)
    try:
        for gid in ids:
            kc.call("PUT", f"/users/{made['id']}/groups/{gid}")
        # A realm with sign-up puts every new login in the waiting group (its default group): a
        # login made here is let in already, and isn't one that signed up.
        out_of_waiting(kc, made["id"])
        give_password(kc, made, out)
    except BaseException:
        kc.call("DELETE", f"/users/{made['id']}", want=(204, 404))
        raise
    print(f"Made the login {username} (id {made['id']}), {'an admin of AudioCool and a user' if admin else 'a user of AudioCool'}: "
          f"its one-time password is in {out}, readable by you alone. At the first sign-in the person sets a password of "
          f"their own and gives their name and email.")


def give_password(kc: Keycloak, user: dict, out: Path) -> None:
    """A new one-time password for ``user``, written to ``out`` first: a password Keycloak has
    and nobody can read would be no use."""
    password = one_time_password()
    write_password(out, password)
    try:
        kc.call("PUT", f"/users/{user['id']}/reset-password", {"type": "password", "value": password, "temporary": True})
    except BaseException:
        out.unlink(missing_ok=True)
        raise


def reset(kc: Keycloak, username: str, out: Path) -> None:
    user = kc.need(username)
    give_password(kc, user, out)
    print(f"Gave {username} a new one-time password, in {out} (readable by you alone): it is to be changed at the next sign-in.")


def switch(kc: Keycloak, usernames: list[str], on: bool) -> None:
    for username in usernames:
        user = kc.need(username)
        kc.call("PUT", f"/users/{user['id']}", {"enabled": on})
        if not on:
            kc.call("POST", f"/users/{user['id']}/logout")
        print(f"{username}: " + ("on" if on else "off (it can't sign in, and its sessions at Keycloak are ended)"))


#: The realm's brute-force detection, as guard sets it: Keycloak's own, its thresholds left at
#: Keycloak's defaults, temporary only.
GUARD = {"bruteForceProtected": True, "permanentLockout": False}
#: What guard says of the thresholds (Keycloak's names), as the realm has them.
THRESHOLDS = ("failureFactor", "waitIncrementSeconds", "maxFailureWaitSeconds", "maxDeltaTimeSeconds",
              "quickLoginCheckMilliSeconds", "minimumQuickLoginWaitSeconds")


def guard(kc: Keycloak) -> None:
    kc.call("PUT", "", GUARD)
    realm = kc.call("GET", "")
    if any(realm.get(k) != v for k, v in GUARD.items()):
        raise Failed(f"the realm {kc.realm} didn't keep its brute-force detection: "
                     + ", ".join(f"{k}={realm.get(k)}" for k in GUARD))
    print(f"The realm {kc.realm} locks a login out for a while after repeated wrong passwords (temporary, never permanent): "
          + ", ".join(f"{k} {realm.get(k)}" for k in THRESHOLDS))


#: The realm's "Remember me", as remember sets it: the box on the sign-in page, and how long a
#: sign-in with it ticked lasts (seconds; Keycloak's 0 would be the same as without it).
REMEMBER = {"rememberMe": True, "ssoSessionIdleTimeoutRememberMe": 12 * 3600, "ssoSessionMaxLifespanRememberMe": 7 * 24 * 3600}
#: How long a sign-in without the box lasts (Keycloak's names), which remember leaves as it is.
UNTICKED = ("ssoSessionIdleTimeout", "ssoSessionMaxLifespan")


def span(seconds) -> str:
    """Seconds in words: '30 minutes', '12 hours', '7 days'."""
    if not isinstance(seconds, int) or isinstance(seconds, bool):
        return repr(seconds)
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size and seconds % size == 0:
            return f"{seconds // size} {unit}{'s' if seconds != size else ''}"
    return f"{seconds} seconds"


def remember(kc: Keycloak) -> None:
    kc.call("PUT", "", REMEMBER)
    realm = kc.call("GET", "")
    if any(realm.get(k) != v for k, v in REMEMBER.items()):
        raise Failed(f"the realm {kc.realm} didn't keep its Remember me: " + ", ".join(f"{k}={realm.get(k)}" for k in REMEMBER))
    idle, most = (realm.get(k) for k in UNTICKED)
    print(f"The realm {kc.realm}'s sign-in page has Remember me. Ticked, a sign-in lasts through "
          f"{span(realm['ssoSessionIdleTimeoutRememberMe'])} away and {span(realm['ssoSessionMaxLifespanRememberMe'])} at most; "
          f"unticked, through {span(idle)} away and {span(most)} at most.")


def domain_list(text: str) -> list[str]:
    """Domains given as one argument or several (``a.test,b.test`` or ``a.test b.test``), each
    checked (DOMAIN) and in lower case, each once, in the order given. Raises Failed for one that
    isn't a domain."""
    found: list[str] = []
    for part in re.split(r"[,\s]+", text.strip().lower()):
        if not part:
            continue
        if not DOMAIN.fullmatch(part):
            raise Failed(f"{part!r} isn't a domain (such as example.com: letters, digits and hyphens, and a dot between parts)")
        if part not in found:
            found.append(part)
    return found


def domains_in_words(domains: list[str]) -> str:
    """'a.test', 'a.test or b.test', 'a.test, b.test or c.test'."""
    return domains[0] if len(domains) == 1 else ", ".join(domains[:-1]) + " or " + domains[-1]


def address_rule(domains: list[str]) -> dict:
    """The user profile's pattern for an address at one of ``domains``, with the words a refused
    address is shown. A domain is letters, digits, hyphens and dots (``DOMAIN``), so escaping its
    dots is enough; Keycloak lowers an address before it checks it (Pat@AudioCool.TEST is taken as
    pat@audiocool.test). The words are the message itself, not a key of the theme's, as they name
    the deployment's own domains."""
    return {"pattern": r"^[^@\s]+@(" + "|".join(d.replace(".", r"\.") for d in domains) + r")$",
            "error-message": f"This AudioCool takes addresses at {domains_in_words(domains)} only."}


def address_hint(domains: list[str]) -> str:
    """The words under the address field of the sign-up form (the email attribute's
    ``inputHelperTextAfter`` annotation), naming the domains before anybody is refused."""
    return f"Use your address at {domains_in_words(domains)}."


def signup_domains(kc: Keycloak) -> list[str]:
    """The domains the realm takes sign-ups at, as its attribute keeps them."""
    text = (kc.call("GET", "").get("attributes") or {}).get(DOMAINS_ATTRIBUTE) or ""
    return [d for d in text.split() if DOMAIN.fullmatch(d)]


def put_domains(kc: Keycloak, domains: list[str]) -> None:
    """The address rule and registration as ``domains`` say (the module's docstring, ``signup``),
    and the domains kept in the realm's attribute; checked as the realm then has them."""
    profile = kc.call("GET", "/users/profile")
    email = next((a for a in profile.get("attributes", []) if a.get("name") == "email"), None)
    if email is None:
        raise Failed(f"the realm {kc.realm}'s user profile has no email attribute")
    # The person may change their own address (through the update-email page, held to the rule);
    # the admin API may not, so that it never checks the address of a login it switches on or off.
    email.setdefault("permissions", {}).update(edit=["user"])
    validations = email.setdefault("validations", {})
    annotations = email.setdefault("annotations", {})
    if domains:
        validations["pattern"] = address_rule(domains)
        annotations[HINT] = address_hint(domains)
    else:
        validations.pop("pattern", None)
        annotations.pop(HINT, None)
    kc.call("PUT", "/users/profile", profile)
    kc.call("PUT", "", {"registrationAllowed": bool(domains), "attributes": {DOMAINS_ATTRIBUTE: " ".join(domains)}})
    realm = kc.call("GET", "")
    shown = next((a for a in kc.call("GET", "/users/profile").get("attributes", []) if a.get("name") == "email"), {})
    rule = (shown.get("validations") or {}).get("pattern")
    hint = (shown.get("annotations") or {}).get(HINT)
    if realm.get("registrationAllowed") != bool(domains) or signup_domains(kc) != domains \
            or (rule, hint) != ((address_rule(domains), address_hint(domains)) if domains else (None, None)):
        raise Failed(f"the realm {kc.realm} didn't keep its sign-up domains as given ({', '.join(domains) or 'none'})")


def out_of_waiting(kc: Keycloak, user: str) -> None:
    """A login taken out of the waiting group, where the realm has it: its default group puts
    every login made after it there, a login made here and a client's service account too."""
    waiting = kc.group(SIGNUP_GROUP)
    if waiting is not None:
        kc.call("DELETE", f"/users/{user}/groups/{waiting['id']}", want=(204, 404))


def service_accounts(kc: Keycloak) -> set[str]:
    """The ids of the service accounts of the realm's clients (their users)."""
    found = set()
    for client in kc.call("GET", "/clients?max=1000"):
        if client.get("serviceAccountsEnabled"):
            user = kc.call("GET", f"/clients/{client['id']}/service-account-user", want=(200, 404))
            if isinstance(user, dict) and user.get("id"):
                found.add(user["id"])
    return found


def signup(kc: Keycloak, domains: list[str] | None) -> None:
    """Sign-up's settings in the realm ``kc`` keeps, with ``domains`` (None: the realm's own): see
    the module's docstring. What is there already is left as it is, so a second run changes
    nothing."""
    made = []
    group = kc.group(SIGNUP_GROUP)
    if group is None:
        kc.call("POST", "/groups", {"name": SIGNUP_GROUP.lstrip("/")})
        group = kc.group(SIGNUP_GROUP)
        if group is None:
            raise Failed(f"the realm {kc.realm} didn't keep the group {SIGNUP_GROUP}")
        made.append(f"the group {SIGNUP_GROUP}")
    if SIGNUP_GROUP not in {g.get("path") for g in kc.call("GET", "/default-groups")}:
        kc.call("PUT", f"/default-groups/{group['id']}")
        made.append(f"{SIGNUP_GROUP} the realm's default group")
    action = kc.call("GET", f"/authentication/required-actions/{UPDATE_EMAIL}", want=(200, 404))
    if not isinstance(action, dict):
        raise Failed(f"the realm {kc.realm}'s Keycloak has no update-email action ({UPDATE_EMAIL}): the address rule needs it")
    if not action.get("enabled"):
        kc.call("PUT", f"/authentication/required-actions/{UPDATE_EMAIL}", dict(action, enabled=True))
        made.append("the update-email action on")
    domains = signup_domains(kc) if domains is None else domains
    put_domains(kc, domains)
    # Every login made after the waiting group became the default one is in it, a client's service
    # account too; nobody signs in as one, and AudioCool's admins aren't to be asked to let one in.
    accounts, out = service_accounts(kc), []
    for member in kc.call("GET", f"/groups/{group['id']}/members?max=1000"):
        if member.get("id") in accounts:
            kc.call("DELETE", f"/users/{member['id']}/groups/{group['id']}")
            out.append(member.get("username") or member["id"])
    print(f"The realm {kc.realm} takes sign-ups "
          + (f"with an address at {domains_in_words(domains)}" if domains else "from nobody: it takes no domain (login.sh domains add DOMAIN)")
          + f"; people who sign up wait in {SIGNUP_GROUP} for an admin of AudioCool to let them in. "
          f"Made: {', '.join(made) or 'nothing'}." + (f" Service accounts taken out of {SIGNUP_GROUP}: {', '.join(out)}." if out else ""))


def domains(kc: Keycloak, how: str | None, given: list[str]) -> None:
    """The domains the realm takes sign-ups at: said, or with ``how`` (add, remove, set) changed."""
    now = signup_domains(kc)
    if how is None:
        print(f"The realm {kc.realm} takes sign-ups with an address at {domains_in_words(now)}." if now else
              f"The realm {kc.realm} takes sign-ups at no domain: nobody can sign up (login.sh domains add DOMAIN).")
        return
    if kc.group(SIGNUP_GROUP) is None:
        raise Failed(f"the realm {kc.realm} has no sign-up yet: login.sh signup puts it in (up.sh runs it)")
    wanted = domain_list(" ".join(given))
    if how == "add":
        wanted = now + [d for d in wanted if d not in now]
    elif how == "remove":
        wanted = [d for d in now if d not in wanted]
    put_domains(kc, wanted)
    print(f"The realm {kc.realm} takes sign-ups with an address at {domains_in_words(wanted)} from now on." if wanted else
          f"The realm {kc.realm} takes sign-ups at no domain from now on: nobody can sign up.")


#: AudioCool's look on the realm's sign-in pages, as look sets it (and realm.json has it): the
#: login theme (deploy/keycloak/themes/audiocool), and the app's name for the realm's.
LOOK = {"loginTheme": "audiocool", "displayName": "AudioCool", "displayNameHtml": "AudioCool"}


def look(kc: Keycloak) -> None:
    have = kc.themes("login")
    if LOOK["loginTheme"] not in have:
        raise Failed(f"Keycloak at {kc.base} has no login theme {LOOK['loginTheme']} (it has {', '.join(sorted(filter(None, have)))}): "
                     "is deploy/keycloak/themes/audiocool mounted in its pod (up.sh, keycloak.yaml)?")
    kc.call("PUT", "", LOOK)
    realm = kc.call("GET", "")
    if any(realm.get(k) != v for k, v in LOOK.items()):
        raise Failed(f"the realm {kc.realm} didn't keep AudioCool's look: " + ", ".join(f"{k}={realm.get(k)}" for k in LOOK))
    print(f"The realm {kc.realm}'s sign-in pages are in AudioCool's look (the login theme {LOOK['loginTheme']}), "
          f"and its name is {LOOK['displayName']} where Keycloak shows it.")


def locked(kc: Keycloak, uid: str) -> bool:
    status = kc.call("GET", f"/attack-detection/brute-force/users/{uid}", want=(200, 404)) or {}
    return bool(status.get("disabled"))


def unlock(kc: Keycloak, usernames: list[str]) -> None:
    for username in usernames:
        user = kc.need(username)
        was = locked(kc, user["id"])
        kc.call("DELETE", f"/attack-detection/brute-force/users/{user['id']}")
        print(f"{username}: {'unlocked' if was else 'was not locked out'}; its count of wrong passwords starts again")


def listed(kc: Keycloak) -> None:
    for user in sorted(kc.call("GET", "/users?max=1000"), key=lambda u: u.get("username", "")):
        groups = kc.groups_of(user["id"])
        flags = ["on" if user.get("enabled") else "off",
                 "admin" if ADMINS_GROUP in groups else "user" if USERS_GROUP in groups else
                 "signed up, not let in (waiting, or turned away in AudioCool)" if SIGNUP_GROUP in groups else "not a user of AudioCool"]
        if user.get("requiredActions"):
            flags.append("first sign-in to come" if "UPDATE_PASSWORD" in user["requiredActions"] else "asked at next sign-in: " + ",".join(user["requiredActions"]))
        if locked(kc, user["id"]):
            flags.append("locked out for now (login.sh unlock)")
        print(f"{user.get('username')}  {user['id']}  {', '.join(flags)}")


def _paths(groups: list, parent: str = "") -> dict:
    """realm.json's groups: each one's id there, to its path."""
    paths = {}
    for group in groups:
        path = f"{parent}/{group['name']}"
        if group.get("id"):
            paths[group["id"]] = path
        paths.update(_paths(group.get("subGroups", []), path))
    return paths


def _wanted(realm: dict, client_id: str) -> dict:
    found = [c for c in realm.get("clients", []) if c.get("clientId") == client_id]
    if not found:
        raise Failed(f"the realm file has no client {client_id}")
    return found[0]


def teams(kc: Keycloak, realm: dict, secret: str) -> None:
    """What ``realm`` (realm.json, as fill-realm.py fills it) has for teams, in the realm ``kc``
    keeps: see the module's docstring."""
    made, again, left_out = [], [], []
    if not kc.call("GET", "").get("adminPermissionsEnabled"):
        kc.call("PUT", "", {"adminPermissionsEnabled": True})
        made.append("the fine-grained admin permissions")
    if kc.group(TEAMS_GROUP) is None:
        kc.call("POST", "/groups", {"name": TEAMS_GROUP.lstrip("/")})
        made.append(f"the group {TEAMS_GROUP}")

    rep = dict(_wanted(realm, TEAMS_CLIENT), secret=secret)
    client = kc.client(TEAMS_CLIENT)
    if client is None:
        kc.call("POST", "/clients", rep)
        client = kc.client(TEAMS_CLIENT)
        if client is None:
            raise Failed(f"the realm {kc.realm} didn't keep the client {TEAMS_CLIENT}")
        made.append(f"the client {TEAMS_CLIENT}")
    else:
        kc.call("PUT", f"/clients/{client['id']}", dict(rep, id=client["id"]))
        again.append(f"the client {TEAMS_CLIENT}")
    # Its service account, made with it, is in the waiting group where sign-up's default group was
    # there first (login.sh signup): it signs nobody up.
    out_of_waiting(kc, kc.call("GET", f"/clients/{client['id']}/service-account-user")["id"])
    # Its tokens need the scopes realm.json gives it (kc-admin-api: Keycloak's admin API takes no
    # token without that audience), which a client made through the admin API may not get.
    have = {s.get("name") for s in kc.call("GET", f"/clients/{client['id']}/default-client-scopes")}
    for name in rep.get("defaultClientScopes", []):
        if name not in have:
            scope = [s for s in kc.call("GET", "/client-scopes") if s.get("name") == name]
            if not scope:
                raise Failed(f"the realm {kc.realm} has no client scope {name}, which {TEAMS_CLIENT}'s tokens need")
            kc.call("PUT", f"/clients/{client['id']}/default-client-scopes/{scope[0]['id']}")
    # The realm's own command-line client as realm.json has it, taking nobody's password: a
    # person's token from there is one for the admin API, and nothing of AudioCool's signs in at it.
    cli = kc.client(ADMIN_CLI)
    if cli is not None:
        closed = {k: v for k, v in _wanted(realm, ADMIN_CLI).items() if k in CLOSED}
        if any(cli.get(k) != v for k, v in closed.items()):
            kc.call("PUT", f"/clients/{cli['id']}", dict(cli, **closed))
            made.append(f"{ADMIN_CLI} without passwords")

    holder = kc.client(PERMISSIONS_CLIENT)
    if holder is None:
        raise Failed(f"the realm {kc.realm} has no client {PERMISSIONS_CLIENT}: its fine-grained admin permissions didn't come on")
    server = f"/clients/{holder['id']}/authz/resource-server"
    there = {}
    for kind in ("policy", "permission"):
        there.update({p.get("name"): p for p in kc.call("GET", f"{server}/{kind}?first=0&max=1000")})
    # The service accounts realm.json names by username, each its client's (a realm made through
    # the admin API names them so too, but finds them by their client).
    accounts = {u["username"]: u["serviceAccountClientId"] for u in realm.get("users", []) if u.get("serviceAccountClientId")}

    def user_id(username: str) -> str:
        if username in accounts:
            owner = kc.client(accounts[username])
            if owner is None:
                raise Failed(f"the realm {kc.realm} has no client {accounts[username]}, whose service account a permission names")
            return kc.call("GET", f"/clients/{owner['id']}/service-account-user")["id"]
        return kc.need(username)["id"]

    paths = _paths(realm.get("groups", []))
    for policy in _wanted(realm, PERMISSIONS_CLIENT).get("authorizationSettings", {}).get("policies", []):
        config = policy.get("config", {})
        want = {k: policy[k] for k in ("name", "description", "type", "logic", "decisionStrategy") if k in policy}
        if policy.get("type") == "user":
            want["users"] = [user_id(name) for name in json.loads(config.get("users", "[]"))]
            where = f"{server}/policy/user"
        elif policy.get("type") == "scope":
            kind = config.get("defaultResourceType", "Groups")
            named = json.loads(config.get("resources", "[]"))
            want.update(resourceType=kind, scopes=json.loads(config.get("scopes", "[]")),
                        policies=json.loads(config.get("applyPolicies", "[]")))
            if named != [kind]:  # not every one of its kind: the groups it names, by their ids here
                unknown = [g for g in named if g not in paths]
                if kind != "Groups" or unknown:
                    raise Failed(f"the realm file's permission {policy['name']!r} names what isn't one of its groups ({kind}: {unknown})")
                found = [kc.group(paths[g]) for g in named]
                if not any(found):
                    left_out.append(repr(policy["name"]))
                    continue
                want["resources"] = [g["id"] for g in found if g]
            where = f"{server}/permission/scope"
        else:
            raise Failed(f"the realm file's {policy.get('name')!r} is a policy of a type this doesn't make ({policy.get('type')})")
        old = there.get(want["name"])
        if old is None:
            kc.call("POST", where, want)
            made.append(repr(want["name"]))
        else:
            kc.call("PUT", f"{where}/{old['id']}", dict(want, id=old["id"]))
            again.append(repr(want["name"]))

    # As AudioCool does: the client's own token (the client-credentials grant), and with it the
    # parent group through the admin API.
    status, text = kc._call("POST", f"/realms/{kc.realm}/protocol/openid-connect/token", token="", form={
        "grant_type": "client_credentials", "client_id": TEAMS_CLIENT, "client_secret": secret})
    if status != 200:
        raise Failed(f"{TEAMS_CLIENT} couldn't sign in with the state folder's teams-client-secret ({status})")
    status, _ = kc._call("GET", f"/admin/realms/{kc.realm}/group-by-path/{urllib.parse.quote(TEAMS_GROUP.lstrip('/'))}",
                         token=json.loads(text)["access_token"])
    if status != 200:
        raise Failed(f"{TEAMS_CLIENT}'s token can't read {TEAMS_GROUP} through Keycloak's admin API ({status})")
    print(f"The realm {kc.realm} keeps teams under {TEAMS_GROUP}, and {TEAMS_CLIENT} (the state folder's teams-client-secret) "
          f"signs in and reads it through Keycloak's admin API. Made: {', '.join(made) or 'nothing'}. "
          f"Set again as realm.json has them: {len(again)}."
          + (f" Left out, as the realm has none of their groups: {', '.join(left_out)}." if left_out else ""))


def realm_named(kc: Keycloak, name: str) -> dict | None:
    """The realm called ``name`` as the admin API gives it, or None if Keycloak has none."""
    status, text = kc._call("GET", f"/admin/realms/{name}")
    if status == 404:
        return None
    if status != 200:
        raise Failed(f"Keycloak refused GET /admin/realms/{name} ({status})")
    return json.loads(text)


#: rename --check's exit status for a realm renamed already.
RENAMED_ALREADY = 3


def rename(kc: Keycloak, old: str, check: bool = False) -> int:
    """The realm ``old`` given the name ``kc.realm`` (with ``check``, only said): see the
    module's docstring, which says what it returns."""
    new = kc.realm
    for name in (old, new):
        if not REALM_NAME.fullmatch(name):
            raise Failed(f"{name!r} isn't a realm's name of letters, digits, '.', '_' and '-'")
    if old == new:
        raise Failed(f"the realm is to be renamed from {old} to another name")
    was, now = realm_named(kc, old), realm_named(kc, new)
    if was is None and now is not None:
        print(f"The realm is called {new} already (Keycloak has no realm {old}): nothing to rename.")
        return RENAMED_ALREADY if check else 0
    if was is None:
        raise Failed(f"Keycloak has neither a realm {old} nor a realm {new}: nothing renamed")
    if now is not None:
        raise Failed(f"Keycloak has a realm {old} and a realm {new} too: nothing renamed. The realm {new} is another, "
                     f"which those who sign in at {old} have no login in")
    if check:
        print(f"The realm {old} (id {was.get('id')}) is to be renamed {new}; Keycloak has no realm {new}.")
        return 0
    status, _ = kc._call("PUT", f"/admin/realms/{old}", body={"realm": new})
    if status not in (200, 204):
        raise Failed(f"Keycloak refused to rename the realm {old} to {new} ({status})")
    # The realm it was, under its new name only: the same id, and nothing left at the old name.
    renamed = realm_named(kc, new)
    if renamed is None or renamed.get("id") != was.get("id") or realm_named(kc, old) is not None:
        raise Failed(f"Keycloak said the realm {old} was renamed to {new}, but it doesn't have it so")
    print(f"Renamed the realm {old} to {new}, everything in it kept (the realm's id {was.get('id')}, every login's id): "
          f"its issuer is {kc.base}/realms/{new} now, and tokens given under {old} are refused.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--state", type=Path, required=True, help="the cluster's state folder (keycloak-admin)")
    p.add_argument("--keycloak", required=True, help="Keycloak, e.g. http://keycloak.audiocool.test:28481")
    p.add_argument("--realm", default="audiocool")
    sub = p.add_subparsers(dest="what", required=True)
    a = sub.add_parser("add", help="a login for a person, with a one-time password")
    a.add_argument("username")
    a.add_argument("--admin", action="store_true", help="an admin of AudioCool too")
    a.add_argument("--out", type=Path, help="the file for its one-time password (STATE/logins/NAME.password)")
    r = sub.add_parser("reset", help="a new one-time password")
    r.add_argument("username")
    r.add_argument("--out", type=Path)
    for name in ("off", "on"):
        s = sub.add_parser(name, help=f"switch logins {name}")
        s.add_argument("usernames", nargs="+")
    sub.add_parser("list", help="the realm's logins")
    u = sub.add_parser("unlock", help="let locked-out logins in again at once")
    u.add_argument("usernames", nargs="+")
    sub.add_parser("guard", help="the realm's brute-force detection on (up.sh, in a kept instance)")
    sub.add_parser("remember", help="a Remember me box on the realm's sign-in page (up.sh, on every run)")
    g = sub.add_parser("signup", help="sign-up's settings in the realm (up.sh, on every run)")
    g.add_argument("--domains", help="the domains whose addresses may sign up, comma-separated (none given: the realm's own stay; '' for none)")
    g.add_argument("--check", action="store_true", help="only check the domains given, asking Keycloak nothing (up.sh, before it makes anything)")
    d = sub.add_parser("domains", help="the domains the realm takes sign-ups at: said, added, removed or set")
    d.add_argument("how", nargs="?", choices=("add", "remove", "set"))
    d.add_argument("given", nargs="*", metavar="DOMAIN")
    sub.add_parser("look", help="AudioCool's look on the realm's sign-in pages: its theme and name (up.sh, on every run)")
    t = sub.add_parser("teams", help="the realm's teams as realm.json has them (up.sh, in a kept instance)")
    t.add_argument("--realm-file", type=Path, help="the realm as fill-realm.py filled it (STATE/realm.json)")
    n = sub.add_parser("rename", help="the realm called --from given the name --realm (rename-realm.sh)")
    n.add_argument("--from", dest="old", required=True, help="the realm's name now")
    n.add_argument("--check", action="store_true", help=f"only say what it would do (exit status 0, {RENAMED_ALREADY} if renamed already, 1 if refused)")
    args = p.parse_args(argv)
    names = [args.username] if hasattr(args, "username") else getattr(args, "usernames", [])
    for name in names:
        if not USERNAME.fullmatch(name):
            print(f"login.py: the username {name!r} isn't one of lower-case letters, digits, '.', '_' and '-'", file=sys.stderr)
            return 2
    if args.what == "signup" and args.check:
        # (Before up.sh makes anything, when the state folder may have no admin password yet.)
        try:
            domain_list(args.domains or "")
        except Failed as e:
            print(f"login.py: {e}", file=sys.stderr)
            return 1
        return 0
    try:
        admin_password = (args.state / "keycloak-admin").read_text(encoding="utf-8").strip()
    except OSError as e:
        print(f"login.py: Keycloak's admin password can't be read from the state folder ({e})", file=sys.stderr)
        return 1
    try:
        kc = Keycloak(args.keycloak, args.realm, admin_password)
        if args.what == "add":
            add(kc, args.username, args.admin, password_file(args.state, args.username, args.out))
        elif args.what == "reset":
            reset(kc, args.username, password_file(args.state, args.username, args.out))
        elif args.what in ("off", "on"):
            switch(kc, args.usernames, args.what == "on")
        elif args.what == "unlock":
            unlock(kc, args.usernames)
        elif args.what == "guard":
            guard(kc)
        elif args.what == "remember":
            remember(kc)
        elif args.what == "signup":
            signup(kc, None if args.domains is None else domain_list(args.domains))
        elif args.what == "domains":
            if args.how in ("add", "remove") and not args.given:
                raise Failed(f"say which domains to {args.how}")
            domains(kc, args.how, args.given)
        elif args.what == "look":
            look(kc)
        elif args.what == "teams":
            try:
                realm = json.loads((args.realm_file or args.state / "realm.json").read_text(encoding="utf-8"))
                secret = (args.state / "teams-client-secret").read_text(encoding="utf-8").strip()
            except OSError as e:
                raise Failed(f"{e.filename} can't be read ({e.strerror}): up.sh makes it") from None
            except ValueError:
                raise Failed("the realm file isn't JSON, or the state folder's teams-client-secret isn't text") from None
            if not secret:
                raise Failed("the state folder's teams-client-secret is empty")
            teams(kc, realm, secret)
        elif args.what == "rename":
            return rename(kc, args.old, args.check)
        else:
            listed(kc)
    except Failed as e:
        print(f"login.py: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
