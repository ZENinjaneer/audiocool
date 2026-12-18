"""Fills in the test realm (realm.json, on standard input) with the passwords and the clients'
secrets up.sh keeps in its state folder, the app's port and the logins of a logins file, and
writes it to standard output.

    python3 -I fill-realm.py STATE APP_PORT [LOGINS] < realm.json > STATE/realm.json

The secrets are read from their files here, so that none of them is ever a program's argument
(which every account on the machine can read while the program runs). Only Python's standard
library.

LOGINS is who may sign in besides the checks' invented people (ada, grace and mallory): up.sh
gives logins.json beside this script, whose one login is admin with the password "password", or
the file AUDIOCOOL_KIND_LOGINS names. It is a JSON object whose "logins" is a list of

    {"username": "admin", "password": "password", "admin": true}

each with its password in the list ("password") or in a file of its own ("passwordFile", a path
from the logins file's folder, holding the password and at most a newline after it), so that a
password needn't be in the list. Each login may use AudioCool (the realm's users group), and
"admin": true makes it an admin of AudioCool too (the admins group). "name" ("First Last") and
"email" are optional; Keycloak asks a person at sign-in for any of them the realm lacks, so a
login without them gets "<Username> Example" and "<username>@audiocool.test". A login's id in
the realm is made from its username, the same on every run: Keycloak imports the realm afresh
each time it starts, and what a person keeps in AudioCool is kept under that id.
"""

from __future__ import annotations

import json
import re
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

#: What in realm.json stands for each secret, and the file of the state folder that holds it
#: (the proxy's client's secret, and that of AudioCool's client for teams).
MARKS = {"__ADA_PASSWORD__": "ada-password", "__GRACE_PASSWORD__": "grace-password",
         "__MALLORY_PASSWORD__": "mallory-password", "__CLIENT_SECRET__": "client-secret",
         "__TEAMS_CLIENT_SECRET__": "teams-client-secret"}

#: The groups of realm.json a login goes in: the users', and the admins' too for an admin.
USERS_GROUP, ADMINS_GROUP = "/audiocool-users", "/audiocool-admins"
#: What the logins' ids are made from, with their usernames (uuid5).
LOGIN_IDS = uuid.uuid5(uuid.NAMESPACE_URL, "audiocool.test/deploy/kind/logins")
#: Keycloak keeps usernames in lower case: one given otherwise would sign in as another name.
USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
KEYS = {"username", "password", "passwordFile", "admin", "name", "email"}


@dataclass(frozen=True)
class Login:
    username: str
    password: str
    admin: bool
    name: str
    email: str


def fill(realm: str, state: Path, app_port: str) -> str:
    for mark, name in MARKS.items():
        try:
            value = (state / name).read_text(encoding="utf-8").strip()
        except OSError as e:
            raise ValueError(f"{state / name} can't be read ({e.strerror}): up.sh makes it") from None
        if not value or any(c in value for c in '"\\'):
            raise ValueError(f"{state / name} isn't a secret up.sh made")
        realm = realm.replace(mark, value)
    if not app_port.isdigit():
        raise ValueError(f"{app_port!r} isn't a port")
    return realm.replace("__APP_PORT__", app_port)


def read_logins(path: Path) -> list[Login]:
    """The logins of a logins file, with their passwords; a ValueError says what is wrong in it."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"{path} isn't a logins file ({e})") from None
    entries = data.get("logins") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ValueError(f'{path} isn\'t a logins file: it wants an object with a "logins" list')
    logins: list[Login] = []
    for n, entry in enumerate(entries, 1):
        where = f"{path}, login {n}"
        if not isinstance(entry, dict):
            raise ValueError(f"{where} isn't an object")
        unknown = sorted(set(entry) - KEYS)
        if unknown:
            raise ValueError(f"{where} has {', '.join(unknown)}, which a login doesn't have (it has {', '.join(sorted(KEYS))})")
        username = entry.get("username")
        if not isinstance(username, str) or not USERNAME.fullmatch(username):
            raise ValueError(f"{where}: the username {username!r} isn't one of lower-case letters, digits, '.', '_' and '-'")
        if any(login.username == username for login in logins):
            raise ValueError(f"{where}: {username} is in the file twice")
        where = f"{where} ({username})"
        if ("password" in entry) == ("passwordFile" in entry):
            raise ValueError(f"{where} wants a password or a passwordFile, one of them")
        if "password" in entry:
            password = entry["password"]
        else:
            if not isinstance(entry["passwordFile"], str) or not entry["passwordFile"]:
                raise ValueError(f"{where}: its passwordFile isn't a path")
            try:
                password = (path.parent / entry["passwordFile"]).read_text(encoding="utf-8")
            except OSError as e:
                raise ValueError(f"{where}: its passwordFile can't be read ({e})") from None
            password = password.removesuffix("\n").removesuffix("\r")
        if not isinstance(password, str) or not password or "\n" in password or "\r" in password:
            raise ValueError(f"{where}: its password is empty, or more than one line")
        admin = entry.get("admin", False)
        if not isinstance(admin, bool):
            raise ValueError(f"{where}: admin is true or false")
        name = entry.get("name", f"{username.capitalize()} Example")
        if not isinstance(name, str) or len(name.split(None, 1)) != 2:
            raise ValueError(f"{where}: its name {name!r} isn't a first name and a last name")
        email = entry.get("email", f"{username}@audiocool.test")
        if not isinstance(email, str) or not re.fullmatch(r"[^@\s]+@[^@\s]+", email):
            raise ValueError(f"{where}: its email {email!r} isn't an address")
        logins.append(Login(username, password, admin, " ".join(name.split()), email))
    return logins


def add_logins(realm: dict, logins: list[Login]) -> dict:
    """The realm with a person in it for each login, in the users group and the admins' as said."""
    users = realm.setdefault("users", [])
    groups = {"/" + g["name"] for g in realm.get("groups", [])}
    if not {USERS_GROUP, ADMINS_GROUP} <= groups:
        raise ValueError(f"the realm has no {USERS_GROUP} and {ADMINS_GROUP} groups for the logins")
    for login in logins:
        if any(u.get("username") == login.username for u in users):
            raise ValueError(f"{login.username} is one of the checks' people (realm.json): a login needs another username")
        if any(u.get("email") == login.email for u in users):
            raise ValueError(f"{login.username}'s email {login.email} is somebody else's in the realm")
        first, last = login.name.split(" ", 1)
        users.append({
            "id": str(uuid.uuid5(LOGIN_IDS, login.username)),
            "username": login.username,
            "enabled": True,
            "email": login.email,
            "emailVerified": True,
            "firstName": first,
            "lastName": last,
            "credentials": [{"type": "password", "value": login.password, "temporary": False}],
            "groups": [USERS_GROUP] + ([ADMINS_GROUP] if login.admin else []),
        })
    return realm


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    try:
        realm = json.loads(fill(sys.stdin.read(), Path(argv[0]), argv[1]))
        if len(argv) == 3:
            logins = read_logins(Path(argv[2]))
            add_logins(realm, logins)
            print("logins: " + (", ".join(f"{login.username}{' (an admin)' if login.admin else ''}" for login in logins) or "none")
                  + f", from {argv[2]}", file=sys.stderr)
    except ValueError as e:
        print(f"fill-realm.py: {e}", file=sys.stderr)
        return 1
    sys.stdout.write(json.dumps(realm, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
