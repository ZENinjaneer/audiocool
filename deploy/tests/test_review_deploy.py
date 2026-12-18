"""The deploy review of stage 1c: each test is the behaviour a finding asked for, and failed on
the tree as reviewed. Run from the repository's root with the desktop's environment:

    desktop/.venv/bin/python -m pytest -p no:cacheprovider deploy/tests/test_review_deploy.py
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

DEPLOY = Path(__file__).resolve().parents[1]
CHART = DEPLOY / "helm" / "audiocool"
KIND = DEPLOY / "kind"
sys.path.insert(0, str(DEPLOY.parent / "desktop"))


def render(*sets: str) -> list[dict]:
    if shutil.which("helm") is None:
        pytest.skip("helm isn't installed")
    args = ["helm", "template", "rv", str(CHART), "-f", str(CHART / "tests" / "values" / "base.yaml")]
    for s in sets:
        args += ["--set", s]
    done = subprocess.run(args, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return [d for d in yaml.safe_load_all(done.stdout) if d]


def proxy_args(docs: list[dict]) -> list[str]:
    (proxy,) = [d for d in docs if d["kind"] == "Deployment" and d["metadata"]["name"].endswith("-oauth2-proxy")]
    return proxy["spec"]["template"]["spec"]["containers"][0]["args"]


# D2. With --reverse-proxy and no --trusted-proxy-ip, oauth2-proxy v7.15.6 believes every caller's
# X-Forwarded-* headers, and matches --skip-auth-route against X-Forwarded-Uri: anybody's
# "X-Forwarded-Uri: /api/x" on GET /ui/api/... passes the proxy without signing in.
def test_d2_the_proxy_believes_forwarded_headers_only_from_named_proxies():
    args = proxy_args(render())
    if "--reverse-proxy=true" in args:
        assert any(a.startswith("--trusted-proxy-ip=") for a in args), \
            "--reverse-proxy without --trusted-proxy-ip: every source address may set X-Forwarded-Uri"


# D4. up.sh hands the test realm's passwords, the client secret, the cookie secret and Keycloak's
# admin password to kubectl and sed as arguments, which every account on the machine can read in
# /proc/<pid>/cmdline while they run (/proc is mounted without hidepid here).
def test_d4_up_sh_puts_no_secret_on_a_command_line():
    script = (KIND / "up.sh").read_text()
    carried = [line.strip() for line in script.splitlines()
               if not line.lstrip().startswith("#")
               and re.search(r'--from-literal=[^ ]*=\S*\$\((secret|cat "\$STATE/cookie-secret")|s/__[A-Z_]+__/\$\(secret', line)]
    assert not carried, "secrets as arguments:\n" + "\n".join(carried)


# D5. copy-in.py pack writes the tar of a whole library with the umask's mode (0644 under the usual
# 022), whatever the library's own folders allow.
def test_d5_the_packed_library_is_readable_by_its_owner_only(tmp_path):
    home, library = tmp_path / "home", tmp_path / "library"
    (library / "s1").mkdir(parents=True)
    home.mkdir()
    (home / "config.json").write_text('{"yourName": "A"}')
    (library / "s1" / "session.json").write_text("{}")
    for p in (home, library, library / "s1"):
        p.chmod(0o700)
    old = os.umask(0o022)
    try:
        done = subprocess.run([sys.executable, "-I", str(CHART / "files" / "copy-in.py"), "pack", "--from-home", str(home),
                               "--from-library", str(library), "--out", str(tmp_path / "copy-in.tar")],
                              capture_output=True, text=True, timeout=60)
    finally:
        os.umask(old)
    assert done.returncode == 0, done.stderr
    mode = stat.S_IMODE((tmp_path / "copy-in.tar").stat().st_mode)
    assert mode & 0o077 == 0, f"copy-in.tar is {mode:o}"


# D2, the other way: with the proxy's addresses named, it believes those, and only those.
def test_d2_the_proxy_believes_forwarded_headers_from_the_addresses_named():
    args = proxy_args(render("oauth2Proxy.trustedProxyIps={10.244.0.0/16}", "oauth2Proxy.trustedProxySetsForwardedUri=true"))
    assert "--reverse-proxy=true" in args and "--trusted-proxy-ip=10.244.0.0/16" in args


# D4, the realm: filled from the state folder's files by a script that is given only their folder.
def test_d4_the_realm_is_filled_from_the_state_folders_files(tmp_path):
    for name, value in (("ada-password", "a" * 32), ("grace-password", "b" * 32), ("mallory-password", "c" * 32), ("client-secret", "d" * 32),
                        ("teams-client-secret", "e" * 32)):
        (tmp_path / name).write_text(value)
    done = subprocess.run([sys.executable, "-I", str(KIND / "fill-realm.py"), str(tmp_path), "28480"],
                          input=(KIND / "realm.json").read_text(), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert "__" not in "".join(re.findall(r"__[A-Z_]+__", done.stdout))
    realm = json.loads(done.stdout)
    users = {u["username"]: u["credentials"][0]["value"] for u in realm["users"] if "serviceAccountClientId" not in u}
    assert users == {"ada": "a" * 32, "grace": "b" * 32, "mallory": "c" * 32}
    assert any(c.get("secret") == "d" * 32 for c in realm["clients"])
    assert [c.get("secret") for c in realm["clients"] if c["clientId"] == "audiocool-teams"] == ["e" * 32]
    assert "28480" in done.stdout
