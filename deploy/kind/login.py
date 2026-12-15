"""Makes and looks after the logins of the kind cluster's realm, through Keycloak's admin API, as
Keycloak's own administrator (the state folder's keycloak-admin). login.sh runs it.

    python3 -I login.py --state DIR --keycloak URL --realm REALM add NAME [--admin] [--out FILE]
    python3 -I login.py ... reset NAME [--out FILE]
    python3 -I login.py ... off NAME [NAME ...]
    python3 -I login.py ... on NAME [NAME ...]
    python3 -I login.py ... list
    python3 -I login.py ... unlock NAME [NAME ...]
    python3 -I login.py ... guard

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
#: As fill-realm.py has it: Keycloak keeps usernames in lower case.
USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")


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

    def _call(self, method: str, path: str, body=None, form: dict | None = None) -> tuple[int, str]:
        headers = {"User-Agent": "audiocool-kind-login"}
        data = None
        if form is not None:
            data = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if getattr(self, "token", None):
            headers["Authorization"] = f"Bearer {self.token}"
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
                 "admin" if ADMINS_GROUP in groups else "user" if USERS_GROUP in groups else "not a user of AudioCool"]
        if user.get("requiredActions"):
            flags.append("first sign-in to come" if "UPDATE_PASSWORD" in user["requiredActions"] else "asked at next sign-in: " + ",".join(user["requiredActions"]))
        if locked(kc, user["id"]):
            flags.append("locked out for now (login.sh unlock)")
        print(f"{user.get('username')}  {user['id']}  {', '.join(flags)}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--state", type=Path, required=True, help="the cluster's state folder (keycloak-admin)")
    p.add_argument("--keycloak", required=True, help="Keycloak, e.g. http://keycloak.audiocool.test:28481")
    p.add_argument("--realm", default="demo")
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
    args = p.parse_args(argv)
    names = [args.username] if hasattr(args, "username") else getattr(args, "usernames", [])
    for name in names:
        if not USERNAME.fullmatch(name):
            print(f"login.py: the username {name!r} isn't one of lower-case letters, digits, '.', '_' and '-'", file=sys.stderr)
            return 2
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
        else:
            listed(kc)
    except Failed as e:
        print(f"login.py: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
