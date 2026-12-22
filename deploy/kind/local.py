"""check.py --local: the kind cluster's checks of people kept apart, against a server started on
this machine, with no container, so that the checks are known to work before a cluster runs.

The server is a copy of the given desktop/ folder's package in a folder of its own (so that its
summary model's folder is that folder's too, and empty), started with sign-in on, the keys of a
provider made up here in a JWK Set file (AUDIOCOOL_OIDC_JWKS_FILE: nothing is fetched), no GPU
(CUDA_VISIBLE_DEVICES empty), offline, and its library and settings in the same folder. The
people's tokens are made here as the test realm signs them, and a "browser" sends its person's
as oauth2-proxy would (X-Forwarded-Access-Token), except on the phone's API and the agents'
endpoint, which the proxy lets through without it. What only Keycloak and the proxy do (the
sign-in page, the cookie, sign-out) is left to the cluster. With --pairing off the server is
started with pairing off (AUDIOCOOL_PAIRING=off), and the browser sends its token on the phone's
API as well, as the proxy then does (it lets none of it through without a sign-in).
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import uuid
from pathlib import Path
from types import ModuleType

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

ISSUER = "https://sso.audiocool.test/realms/audiocool"
AUDIENCE = "audiocool"
USERS, ADMINS, OTHERS = "/audiocool-users", "/audiocool-admins", "/other-team"
#: The test realm's people (realm.json), each with the groups it gives them.
PEOPLE = {"ada": [USERS, ADMINS], "grace": [USERS], "mallory": [OTHERS]}


class Provider:
    """A made-up provider: one key, its JWK Set, and access tokens as Keycloak writes them."""

    def __init__(self, folder: Path):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
        self.jwks = folder / "jwks.json"
        self.jwks.write_text(json.dumps({"keys": [{**public, "kid": "local", "use": "sig", "alg": "RS256"}]}))
        self.subject = {user: str(uuid.uuid5(uuid.NAMESPACE_URL, f"audiocool-local/{user}")) for user in PEOPLE}

    def token(self, user: str, client: str = AUDIENCE, key=None) -> str:
        now = int(time.time())
        claims = {"exp": now + 300, "iat": now, "jti": uuid.uuid4().hex, "iss": ISSUER, "aud": [AUDIENCE, "account"],
                  "sub": self.subject[user], "typ": "Bearer", "azp": client, "sid": uuid.uuid4().hex,
                  "scope": "openid profile email", "email_verified": True, "name": f"{user.title()} Example",
                  "preferred_username": user, "email": f"{user}@audiocool.test", "groups": PEOPLE[user]}
        return jwt.encode(claims, key or self.key, algorithm="RS256", headers={"kid": "local"})


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(desktop: Path, folder: Path, provider: Provider, port: int, pairing: bool = True) -> subprocess.Popen:
    package = folder / "desktop" / "audiocool_desktop"
    shutil.copytree(desktop / "audiocool_desktop", package, ignore=shutil.ignore_patterns("__pycache__"))
    public = f"http://audiocool.audiocool.test:{port}"
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("AUDIOCOOL_")},
        "PYTHONPATH": os.pathsep.join([str(package.parent), os.environ.get("PYTHONPATH", "")]).rstrip(os.pathsep),
        "AUDIOCOOL_OIDC_ISSUER": ISSUER, "AUDIOCOOL_OIDC_AUDIENCE": AUDIENCE,
        "AUDIOCOOL_OIDC_USERS_GROUP": USERS, "AUDIOCOOL_OIDC_ADMINS_GROUP": ADMINS,
        "AUDIOCOOL_OIDC_CLIENTS": "audiocool,audiocool-cli", "AUDIOCOOL_OIDC_JWKS_FILE": str(provider.jwks),
        # What the chart sets beside them (the proxy's address, and the page's address and Sign out).
        "AUDIOCOOL_TRUSTED_PROXIES": "127.0.0.1", "AUDIOCOOL_PUBLIC_URL": public,
        "AUDIOCOOL_TOKENS_LAPSE_DAYS": "30", "AUDIOCOOL_SIGNOUT_URL": public + "/oauth2/sign_out?rd=%2F",
        "HF_HOME": str(folder / "huggingface"), "HF_HUB_OFFLINE": "1", "CUDA_VISIBLE_DEVICES": "",
        "HOME": str(folder), "XDG_CACHE_HOME": str(folder / "cache"),
        **({} if pairing else {"AUDIOCOOL_PAIRING": "off"}),  # (as the chart sets it for app.pairing false)
    }
    log = (folder / "server.log").open("w")
    return subprocess.Popen([sys.executable, "-m", "audiocool_desktop", "--host", "127.0.0.1", f"--port={port}", "--no-prefetch",
                             f"--home={folder / 'settings'}", f"--library={folder / 'library'}"],
                            cwd=folder, env=env, stdout=log, stderr=subprocess.STDOUT)


def copy_in_first(folder: Path, provider: Provider, desktop: Path, check_py: ModuleType) -> list[str]:
    """A made-up single-user library, moved into ada's space as the chart's copy-in Job moves it
    (its files/copy-in.py: pack, then receive, told at once that the server is stopped, as it
    hasn't started), into the folders the server then starts on. Returns the meetings' ids."""
    script = Path(__file__).resolve().parents[1] / "helm" / "audiocool" / "files" / "copy-in.py"
    ids = check_py.made_up_library(folder / "single-user")
    incoming = folder / "incoming"
    incoming.mkdir()
    env = {**os.environ, "PYTHONPATH": str(desktop)}
    steps = [["pack", f"--from-home={folder / 'single-user' / 'home'}", f"--from-library={folder / 'single-user' / 'library'}",
              f"--out={incoming / 'copy-in.tar'}"],
             ["receive", f"--incoming={incoming}", f"--staging={incoming / 'staging'}", "--wait=60", f"--issuer={ISSUER}",
              f"--subject={provider.subject['ada']}", f"--home={folder / 'settings'}", f"--library={folder / 'library'}"]]
    (incoming / "go").write_text("the server hasn't started\n")
    for step in steps:
        done = subprocess.run([sys.executable, str(script), *step], env=env, capture_output=True, text=True, timeout=120)
        check_py.check(done.returncode == 0, f"copy-in.py {step[0]} ({done.returncode}{': ' + done.stderr.strip()[-200:] if done.returncode else ''})")
    return ids


def run_local(desktop: Path, clip: bytes, check_py: ModuleType, pairing: bool = True) -> int:
    check, Browser = check_py.check, check_py.Browser
    folder = Path(tempfile.mkdtemp(prefix="audiocool-local-check-"))
    provider = Provider(folder)
    port = free_port()
    app = f"http://audiocool.audiocool.test:{port}"
    copied_ids = copy_in_first(folder, provider, Path(desktop).resolve(), check_py)
    server = start_server(Path(desktop).resolve(), folder, provider, port, pairing)
    try:
        for _ in range(240):
            if server.poll() is not None:
                break
            try:
                if Browser().one(app + "/healthz")[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(0.5)
        log = (folder / "server.log").read_text(errors="replace")
        check(server.poll() is None and "Sign-in:" in log, f"the server started with sign-in on ({folder / 'server.log'})")
        if server.poll() is not None:
            print(log[-2000:])
            return check_py.summary()

        class Proxied(Browser):
            """A browser behind the proxy: its person's token on every path the proxy signs in for
            (with pairing off, the phone's API among them)."""

            def __init__(self, token: str | None):
                super().__init__()
                self.token = token

            def one(self, url, data=None, headers=None, body=None, method=None):
                path = urllib.parse.urlsplit(url).path
                passed = (pairing and path.startswith("/api/")) or path == "/mcp"
                extra = {} if passed or self.token is None else {"X-Forwarded-Access-Token": self.token}
                return super().one(url, data=data, headers={**extra, **(headers or {})}, body=body, method=method)

        # Nobody signed in, and made-up tokens.
        status, _, _ = Browser().one(app + "/ui/api/sessions")
        check(status == 401, f"without a token, the page's API answers 401 ({status})")
        status, _, body = Browser().one(app + "/api/v1/ping")
        if pairing:
            check(status == 401 and "Authorization: Bearer" in body, f"without a code, the phone's API answers 401 ({status} {body.strip()[:80]})")
        else:
            check(status == 403 and check_py.PAIRING_OFF in body, f"pairing off: the phone's API answers 403, with its words ({status} {body.strip()[:80]})")
        status, _, _ = Browser().one(app + "/mcp", body=b"{}", headers={"Content-Type": "application/json"}, method="POST")
        check(status == 401, f"without a token, /mcp answers 401 ({status})")
        for path in ("/healthz", "/readyz"):
            status, _, body = Browser().one(app + path)
            check(status == 200 and '"ok":true' in body.replace(" ", ""), f"{path} answers with no token ({status} {body.strip()})")
        status, _, _ = Browser().one(app + "/", headers={"Authorization": "Bearer not.a.token"})
        check(status == 401, f"a made-up bearer token gets nothing ({status})")
        forged = provider.token("ada", key=rsa.generate_private_key(public_exponent=65537, key_size=2048))
        status, _, _ = Proxied(forged).one(app + "/ui/api/info", headers={"X-AudioCool": "1"})
        check(status == 401, f"a token signed by another key gets nothing ({status})")

        browsers = {user: Proxied(provider.token(user)) for user in PEOPLE}
        for user in ("ada", "grace"):
            status, _, body = browsers[user].one(app + "/ui/api/info", headers={"X-AudioCool": "1"})
            who = (json.loads(body).get("signedIn") or {}) if status == 200 else {}
            check(status == 200 and who.get("username") == user, f"{user}'s page, through the proxy, is {user}'s ({status})")
            if "signOutUrl" in who:  # (a server that takes AUDIOCOOL_SIGNOUT_URL)
                check(who["signOutUrl"] == app + "/oauth2/sign_out?rd=%2F", f"{user}'s Sign out goes to the proxy's ({who['signOutUrl']})")
        status, _, _ = browsers["mallory"].one(app + "/ui/api/info", headers={"X-AudioCool": "1"})
        check(status == 403, f"mallory (in neither group) is refused ({status})")
        check_py.pairs_phones(app, browsers["ada"], "on" if pairing else "off")

        cli = lambda user: provider.token(user, client="audiocool-cli")  # noqa: E731
        check_py.copied(app, cli, copied_ids)
        check_py.kept_apart(app, browsers, cli, clip, pairing)
        print("     (sign-in at Keycloak, the proxy's cookie and Sign out are the cluster's to check: check.sh)", flush=True)
    finally:
        server.terminate()
        try:
            server.wait(timeout=30)
        except subprocess.TimeoutExpired:
            server.kill()
    result = check_py.summary()
    if result == 0:
        shutil.rmtree(folder, ignore_errors=True)
    else:
        print(f"     (the server's folder and log are kept: {folder})")
    return result
