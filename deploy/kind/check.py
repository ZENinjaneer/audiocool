"""The sign-in checks of the kind cluster, from outside it, with real requests (check.sh runs it).

Opens AudioCool as a browser would, at its published port on 127.0.0.1, by its invented name:
without signing in, as each of the test realm's people, and with a forged session cookie. Then
it checks that people are kept apart through the whole stack: ada and grace each send a meeting
from their phone's own code, and each sees only their own, by page, phone code, agent token and
command-line token; admin rights come with the browser's sign-in only; mallory gets nothing.
Last, ada signs out, and her browser is asked for a password again (Keycloak's session ended
with the proxy's), and grace, signing in next on it, has her own space. Only Python's standard
library; the names *.audiocool.test are sent to 127.0.0.1 here.

    python3 -I check.py --state DIR --app http://audiocool.audiocool.test:28480 \\
        --issuer http://keycloak...:28481/realms/demo --clip desktop/tests/data/jfk.m4a
    python3 -I check.py ... --copied ID [--copied ID ...]     (after check-copy-in.sh)
    python3 -I check.py ... --meeting MEETING.wav [--speakers N]   (check-gpu.sh MEETING.wav)

--meeting checks only the engine that tells voices apart (up.sh --gpu --pandemonium, or --hybrid;
--speaker-model says which, Pandemonium by default): that the server offers it as the model that
tells voices apart, and that it tells apart more than one voice in a recording of several people,
sent as ada's command-line token would send it (an open recording, such as an excerpt of the AMI
corpus: never kept in the repository). The hybrid engine then transcribes it too, speaker by
speaker, where people talk at once as well.

Without a cluster, --local DESKTOP starts that folder's server on this machine with sign-in on,
keys of its own and tokens made here as the proxy and the realm would hand them on, and runs
the checks that need neither Keycloak nor the proxy (local.py), so that the checks themselves
are known to work:

    PYTHONPATH=<PyJWT and cryptography> desktop/.venv/bin/python deploy/kind/check.py \\
        --local desktop --clip desktop/tests/data/jfk.m4a
"""

from __future__ import annotations

import argparse
import html
import http.cookiejar
import json
import re
import secrets
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

_getaddrinfo = socket.getaddrinfo


def _local(host, *args, **kwargs):
    if isinstance(host, str) and host.endswith(".audiocool.test"):
        host = "127.0.0.1"
    return _getaddrinfo(host, *args, **kwargs)


socket.getaddrinfo = _local


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Browser:
    """Cookies, and redirects followed one at a time so that each can be looked at."""

    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), NoRedirect)
        self.trail: list[str] = []

    def one(self, url: str, data: dict | None = None, headers: dict | None = None, body: bytes | None = None,
            method: str | None = None):
        """One request: a form (data), or a body as it is; no redirect followed."""
        if data is not None:
            body = urllib.parse.urlencode(data).encode()
        req = urllib.request.Request(url, data=body, method=method, headers={"User-Agent": "audiocool-kind-check", **(headers or {})})
        try:
            r = self.opener.open(req, timeout=30)
            return r.status, dict(r.headers), r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read().decode("utf-8", "replace")

    def go(self, url: str, data: dict | None = None, hops: int = 15):
        """Follows redirects from url; the last answer (status, headers, body) and where it was."""
        for _ in range(hops):
            status, headers, body = self.one(url, data)
            self.trail.append(f"{status} {url.split('?')[0]}")
            location = headers.get("Location") or headers.get("location")
            if status in (301, 302, 303, 307, 308) and location:
                url, data = urllib.parse.urljoin(url, location), None
                continue
            return status, headers, body, url
        raise RuntimeError("too many redirects: " + " -> ".join(self.trail))


def sign_in(app: str, user: str, password: str):
    """Opens the app, signs in at Keycloak's form, and returns where that ended."""
    b = Browser()
    status, _, body, url = b.go(app + "/")
    form = re.search(r'<form[^>]+id="kc-form-login"[^>]+action="([^"]+)"', body)
    if status != 200 or form is None:
        raise RuntimeError(f"no sign-in form for {user} (got {status} at {url}): " + " -> ".join(b.trail))
    status, headers, body, url = b.go(html.unescape(form.group(1)), {"username": user, "password": password, "credentialId": ""})
    return b, status, body, url


def read_logins(path: Path) -> list:
    """The logins of a logins file, as fill-realm.py reads them for the realm (by its path:
    python -I puts no folder on the path)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("audiocool_kind_fill_realm", Path(__file__).with_name("fill-realm.py"))
    fill_realm = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = fill_realm  # (its dataclass looks itself up there as it is made)
    spec.loader.exec_module(fill_realm)
    return fill_realm.read_logins(path)


RESULTS: list[tuple[bool, str]] = []


def check(ok: bool, what: str) -> None:
    RESULTS.append((ok, what))
    print(f"{'ok  ' if ok else 'FAIL'} {what}", flush=True)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--clip", type=Path, help="a public-domain recording (desktop/tests/data/jfk.m4a): needed but for --copied and --make-library")
    p.add_argument("--state", type=Path, help="(the cluster) the folder of the test realm's passwords")
    p.add_argument("--app", help="(the cluster) where AudioCool is, e.g. http://audiocool.audiocool.test:28480")
    p.add_argument("--issuer", help="(the cluster) the test realm's issuer")
    p.add_argument("--logins", type=Path, help="(the cluster) the logins file up.sh gave the realm (env.sh's LOGINS): each signs in too")
    p.add_argument("--copied", metavar="ID", action="append",
                   help="(the cluster) only check that ada has the meeting of this id, copied in, and grace hasn't")
    p.add_argument("--local", type=Path, metavar="DESKTOP",
                   help="no cluster: start the server of this desktop/ folder here, with sign-in on and keys of its own, "
                        "and check what needs neither Keycloak nor the proxy (local.py)")
    p.add_argument("--make-library", type=Path, metavar="DIR",
                   help="only make up a single-user library in DIR (home/ and library/) and print its meetings' ids")
    p.add_argument("--meeting", type=Path, metavar="WAV",
                   help="(the cluster, up.sh --gpu --pandemonium) only check that Pandemonium tells apart the voices of this "
                        "recording of several people (an open one, e.g. an excerpt of the AMI corpus)")
    p.add_argument("--speakers", type=int, metavar="N", help="with --meeting: how many people speak in it, to say beside what was found")
    p.add_argument("--speaker-model", default="pandemonium", choices=sorted(SPEAKER_MODELS),
                   help="with --meeting: the engine expected to tell the voices apart (default: pandemonium)")
    args = p.parse_args()
    if args.make_library:
        print(" ".join(made_up_library(args.make_library)))
        return 0
    if args.meeting and not args.meeting.is_file():
        p.error(f"--meeting {args.meeting}: there is no such file")
    if not args.copied and not args.clip and not args.meeting:
        p.error("--clip is needed")
    if args.local:
        # local.py, by its path (python -I puts no folder on the path): it needs PyJWT and
        # cryptography, for tokens of its own, which the cluster's checks don't.
        import importlib.util

        spec = importlib.util.spec_from_file_location("audiocool_kind_local", Path(__file__).with_name("local.py"))
        local = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(local)
        return local.run_local(args.local, args.clip.read_bytes(), sys.modules[__name__])
    if not (args.state and args.app and args.issuer):
        p.error("--state, --app and --issuer are needed (or --local)")
    app, issuer = args.app.rstrip("/"), args.issuer.rstrip("/")
    password = {u: (args.state / f"{u}-password").read_text().strip() for u in ("ada", "grace", "mallory")}
    if args.copied:
        copied(app, lambda user: cli_token(issuer, user, password[user]), args.copied)
        return summary()
    if args.meeting:
        told_apart(app, lambda: cli_token(issuer, "ada", password["ada"]), args.meeting, args.speakers, args.speaker_model)
        return summary()

    # Nobody signed in.
    b = Browser()
    status, headers, _ = b.one(app + "/")
    location = headers.get("Location", "")
    check(status in (302, 303) and (location.startswith(issuer + "/protocol/openid-connect/auth") or "/oauth2/" in location),
          f"without signing in, / sends one to sign in ({status} -> {location.split('?')[0]})")
    status, _, body, url = b.go(app + "/")
    check(status == 200 and 'id="kc-form-login"' in body and url.startswith(issuer),
          f"... and that is Keycloak's sign-in page ({' -> '.join(b.trail)})")
    status, _, _ = Browser().one(app + "/ui/api/sessions")
    check(status == 401, f"without signing in, the page's API answers 401, not a page ({status})")
    status, _, _ = Browser().one(app + "/static/app.js")
    check(status in (302, 303, 401, 403), f"without signing in, the page's script is not handed out ({status})")
    status, headers, body = Browser().one(app + "/api/v1/ping")
    check(status == 401 and "Location" not in headers and "Authorization: Bearer" in body,
          f"without a code, the phone's API passes the proxy and the server answers 401 ({status} {body.strip()[:80]})")
    status, headers, body = Browser().one(app + "/mcp", body=b"{}", headers={"Content-Type": "application/json"}, method="POST")
    check(status == 401 and "Location" not in headers, f"without a token, /mcp passes the proxy and the server answers 401 ({status})")
    for path in ("/healthz", "/readyz"):
        status, headers, body = Browser().one(app + path)
        check(status == 200 and '"ok":true' in body.replace(" ", ""), f"{path} passes the proxy unsigned-in and the server is {path[1:]} ({status} {body.strip()})")
    forged = Browser()
    forged.jar.set_cookie(http.cookiejar.Cookie(0, "_oauth2_proxy", "forged|123|abc", None, False, urllib.parse.urlsplit(app).hostname, False, False,
                                                "/", True, False, None, False, None, None, {}))
    status, headers, _ = forged.one(app + "/")
    check(status in (302, 303), f"a forged session cookie is sent to sign in ({status})")
    status, _, _ = Browser().one(app + "/", headers={"Authorization": "Bearer not.a.token"})
    check(status in (302, 303, 401, 403), f"a made-up bearer token gets nothing ({status})")

    # The people of the test realm.
    browsers: dict[str, Browser] = {}
    for user, allowed in (("ada", True), ("grace", True), ("mallory", False)):
        b, status, body, url = sign_in(app, user, password[user])
        browsers[user] = b
        if allowed:
            check(status == 200 and "<title>AudioCool Desktop</title>" in body and url.startswith(app),
                  f"{user} (in /audiocool-users) signs in and gets the app's page ({' -> '.join(b.trail)})")
            status, _, _ = b.one(app + "/ui/api/info", headers={"X-AudioCool": "1"})
            check(status == 200, f"{user}'s page can use its API ({status})")
        else:
            check(status == 403 and "<title>AudioCool Desktop</title>" not in body,
                  f"{user} (not in the groups) is refused after signing in ({' -> '.join(b.trail)})")
            status, _, _ = b.one(app + "/ui/api/info", headers={"X-AudioCool": "1"})
            check(status in (401, 403), f"... and {user}'s session gets nothing from the API ({status})")

    # The logins of the logins file: each signs in through the browser as itself, an admin or not
    # as the file says.
    for login in read_logins(args.logins) if args.logins else []:
        b, status, body, url = sign_in(app, login.username, login.password)
        check(status == 200 and "<title>AudioCool Desktop</title>" in body and url.startswith(app),
              f"{login.username} (a login of {args.logins.name}) signs in and gets the app's page ({' -> '.join(b.trail)})")
        status, _, body = b.one(app + "/ui/api/info", headers={"X-AudioCool": "1"})
        signed = (json.loads(body).get("signedIn") or {}) if status == 200 else {}
        check(signed.get("username") == login.username and (signed.get("admin") is True) == login.admin,
              f"... as {login.username}, {'an admin' if login.admin else 'not an admin'}"
              f" ({status}: {signed.get('username')!r}, admin {signed.get('admin')!r})")

    # A wrong password stays at Keycloak.
    b, status, body, url = sign_in(app, "grace", "wrong-" + password["grace"])
    check(url.startswith(issuer) and "<title>AudioCool Desktop</title>" not in body, f"a wrong password stays at Keycloak ({status})")

    sid, word = kept_apart(app, browsers, lambda user: cli_token(issuer, user, password[user]), args.clip.read_bytes())
    signed_out(app, issuer, browsers["ada"], password, sid, word)
    return summary()


def summary() -> int:
    failed = [what for ok, what in RESULTS if not ok]
    print(json.dumps({"checks": len(RESULTS), "failed": len(failed)}))
    return 1 if failed else 0


def signed_out(app: str, issuer: str, b: Browser, password: dict[str, str], sid: dict[str, str], word: dict[str, str]) -> None:
    """Sign out ends the session at Keycloak too (oauth2-proxy's --backend-logout-url): after ada
    signs out, the next visit on her browser, which still holds Keycloak's cookies, is asked for
    a password again rather than signed straight back in as her; and grace, signing in next on
    that browser, gets her own space and not ada's. (Her space is told by the meetings' words and
    not their ids: kept_apart had her phone send a meeting of her own under the id of ada's.)"""
    signout = app + "/oauth2/sign_out?rd=%2F"
    status, _, body = b.one(app + "/ui/api/info", headers={"X-AudioCool": "1"})
    given = (json.loads(body).get("signedIn") or {}).get("signOutUrl") if status == 200 else None
    if given is not None:  # (a server that says where the page's Sign out goes: AUDIOCOOL_SIGNOUT_URL)
        check(given == signout, f"the page's Sign out goes to the proxy's sign-out ({given})")
    b.trail.clear()
    status, _, body, url = b.go(signout)
    check(status == 200 and 'id="kc-form-login"' in body and url.startswith(issuer) and "<title>AudioCool Desktop</title>" not in body,
          f"after Sign out, going back to the app asks for the password again ({' -> '.join(b.trail)})")
    status, _, _ = b.one(app + "/ui/api/info", headers={"X-AudioCool": "1"})
    check(status == 401, f"... and ada's browser gets nothing from the API ({status})")
    form = re.search(r'<form[^>]+id="kc-form-login"[^>]+action="([^"]+)"', body)
    if form is None or not sid:
        return
    b.go(html.unescape(form.group(1)), {"username": "grace", "password": password["grace"], "credentialId": ""})
    status, _, body = b.one(app + "/ui/api/sessions", headers={"X-AudioCool": "1"})
    check(status == 200 and sid["grace"] in body and word["grace"] in body and word["ada"] not in body,
          f"grace, signing in next on that browser, has her own meetings and not ada's ({status})")


def copied(app: str, cli: Callable[[str], str | None], ids: list[str]) -> None:
    """After a single-user library is copied into ada's space (check-copy-in.sh): ada has its
    meetings, grace has none of them, and neither has its pairing code as their phone's code."""
    for user, has in (("ada", True), ("grace", False)):
        auth = {"Authorization": f"Bearer {cli(user) or 'x'}"}
        status, _, body = Browser().one(app + "/ui/api/sessions", headers=auth)
        there = [i for i in ids if i in body]
        check(status == 200 and (there == ids if has else not there),
              f"{user} {'has' if has else 'has none of'} the meetings copied into ada's space ({status}, {len(there)} of {len(ids)})")
        status, _, body = Browser().one(app + "/ui/api/pair", headers={**auth, "X-AudioCool": "1"})
        check(status == 200 and MADE_UP_CODE not in body, f"{user}'s phone code isn't the single-user app's ({status})")


#: The pairing code of the made-up single-user app, which is never to be copied in.
MADE_UP_CODE = "made-up-pairing-code-0000"


def made_up_library(folder: Path) -> list[str]:
    """A single-user app's settings folder (folder/home) and library (folder/library), made up:
    two meetings with nothing in them, and a pairing code and agent token that are left behind
    when it is copied in. Returns the meetings' ids."""
    home, library = folder / "home", folder / "library"
    home.mkdir(parents=True)
    (home / "config.json").write_text(json.dumps({"token": MADE_UP_CODE, "agentToken": "made-up-agent-token"}) + "\n")
    ids = []
    for n in (1, 2):
        sid = secrets.token_hex(6)
        now = int(time.time() * 1000)
        meeting = library / f"2026-01-0{n}_10-00_{sid}"
        meeting.mkdir(parents=True)
        (meeting / "session.json").write_text(json.dumps({"version": 1, "id": sid, "title": f"Copied in {n}", "createdAt": now,
                                                          "updatedAt": now, "recordings": [], "notes": [
                                                              {"id": "n1", "text": "an invented note", "createdAt": now}]}))
        ids.append(sid)
    return ids


#: The engines that tell voices apart, by their ids, with their names as the checks say them.
SPEAKER_MODELS = {"pandemonium": "Pandemonium", "hybrid": "The hybrid engine"}


def told_apart(app: str, cli: Callable[[], str | None], meeting: Path, people: int | None, model: str = "pandemonium",
               minutes: int = 30) -> None:
    """The engine that tells voices apart on the cluster (``model``: Pandemonium, up.sh --gpu
    --pandemonium, or the hybrid engine, --hybrid): on offer as the model that tells voices
    apart, on the GPU, and run as the app runs it on a meeting sent to it, after the
    transcription (or asked for, where that is switched off): more than one voice found in a
    recording of several people. The hybrid engine then transcribes the meeting itself
    (``transcribed_apart``). ada's command-line token sends the meeting and reads what came of
    it; the meeting is deleted again when all went well."""
    name = SPEAKER_MODELS[model]
    token = [cli()]
    check(token[0] is not None, "ada gets a command-line token from the test realm's command-line client")
    if token[0] is None:
        return

    def call(path: str, method: str = "GET", body: bytes | None = None) -> tuple[int, dict]:
        for again in (False, True):
            if again:
                token[0] = cli() or token[0]  # it lapsed while the jobs ran
            headers = {"Authorization": f"Bearer {token[0]}", "X-AudioCool": "1"}
            if body is not None:
                headers["Content-Type"] = "application/octet-stream"
            status, _, answer = Browser().one(app + path, headers=headers, body=body, method=method)
            if status != 401:
                break
        try:
            return status, json.loads(answer)
        except ValueError:
            return status, {"text": answer[:200]}

    status, info = call("/ui/api/info")
    offered = {m.get("id"): m for m in info.get("models", [])}
    engine = offered.get(model) or {}
    check(info.get("speakerModel") == model and engine.get("device") == "cuda",
          f"the server offers {name if model == 'pandemonium' else name[0].lower() + name[1:]} as the model that tells voices "
          f"apart, on the GPU ({status}: models {sorted(offered)}, speakerModel {info.get('speakerModel')!r}, "
          f"device {engine.get('device')!r})")
    if not engine:
        return

    path = f"/ui/api/import/media?name={urllib.parse.quote(meeting.name)}&transcribe=1"
    status, made = call(path, "POST", meeting.read_bytes())
    if status == 200 and made.get("created") is False:  # left by a run that failed: sent again from nothing
        call(f"/ui/api/sessions/{made.get('id')}", "DELETE")
        status, made = call(path, "POST", meeting.read_bytes())
    sid = made.get("id")
    check(status == 201 and bool(sid), f"ada's token sends {meeting.name} ({meeting.stat().st_size / 1e6:.1f} MB), "
                                       f"and it is transcribed ({status}: {made.get('jobs') and made['jobs'][0].get('model')})")
    if not sid:
        return

    # Each job's time is seen from here (a person isn't shown when their jobs ran): to a second.
    seen: dict[str, dict] = {}
    asked = False
    deadline = time.monotonic() + minutes * 60
    while time.monotonic() < deadline:
        status, detail = call(f"/ui/api/sessions/{sid}")
        jobs = detail.get("jobs", []) if status == 200 else []
        now = time.monotonic()
        for job in jobs:
            one = seen.setdefault(job["id"], {"kind": job["kind"], "model": job["model"], "seen": now})
            if job["status"] == "running":
                one.setdefault("running", now)
            elif job["status"] != "queued" and "ended" not in one:
                one.update(ended=now, status=job["status"], info=job.get("info"), error=job.get("error"))
        speakers = [j for j in jobs if j["kind"] == "speakers"]
        if speakers and all(j["status"] not in ("queued", "running") for j in speakers):
            break
        if (jobs and not speakers and all(j["status"] not in ("queued", "running") for j in jobs)
                and any(j["kind"] == "transcribe" and j["model"] == model for j in jobs)):
            # Transcribed by the model that tells voices apart (everybody's default, models.default):
            # its lines are each one voice's already, and there is nothing to ask for.
            break
        if jobs and not speakers and not asked and all(j["status"] not in ("queued", "running") for j in jobs):
            # Transcribed, and not told apart by itself (switched off in Settings): asked for, as the page's button does.
            call(f"/ui/api/sessions/{sid}/speakers", "POST", b"")
            asked = True
        time.sleep(1)
    for one in seen.values():
        took = one["ended"] - one.get("running", one["seen"]) if "ended" in one else None
        print(f"     ({one['kind']} job, {one['model']}: {one.get('status', 'not finished')}"
              + (f" in about {took:.0f} s" if took is not None else "")
              + (f"; {one['info']}" if one.get("info") else "") + (f"; {one['error']}" if one.get("error") else "") + ")", flush=True)

    status, detail = call(f"/ui/api/sessions/{sid}")
    who = detail.get("who") or {}
    heard = next(iter((who.get("turns") or {}).values()), {}) or {}
    voices = heard.get("voices") or 0
    lines = next(iter((detail.get("speakers") or {}).values()), []) or []
    check(heard.get("model") == model and voices > 1 and len({v for v in lines if v is not None}) > 1,
          f"{name} tells {voices} voices apart in {meeting.name}"
          + (f", of the {people} people who speak in it" if people else "")
          + f", and the transcript's lines go to {len({v for v in lines if v is not None})} of them")
    speech = sorted(((v.get("speechMs") or 0) / 1000 for v in (who.get("voices") or {}).values()), reverse=True)
    print("     (each voice's speech: " + ", ".join(f"{s:.1f} s" for s in speech) + ")", flush=True)
    if model == "hybrid":
        transcribed_apart(call, sid, meeting, minutes)
    if all(ok for ok, _ in RESULTS):
        call(f"/ui/api/sessions/{sid}", "DELETE")
    else:
        print(f"     (ada's meeting {sid} is left for a look)", flush=True)


def transcribed_apart(call: Callable[..., tuple[int, dict]], sid: str, meeting: Path, minutes: int) -> None:
    """The hybrid engine's own transcript of the meeting, asked for as the page asks: its lines
    speaker by speaker, of more than one voice, and, where people talk at once, lines of two
    voices at the same time (SE-DiCoW's), each line with its words' times."""
    status, asked = call(f"/ui/api/sessions/{sid}/transcribe", "POST", json.dumps({"model": "hybrid"}).encode())
    jobs = asked.get("jobs") or []
    check(status == 200 and [j.get("model") for j in jobs] == ["hybrid"],
          f"the meeting is transcribed again, by the hybrid engine ({status}: {[j.get('model') for j in jobs] or asked})")
    if not jobs:
        return
    started, job = time.monotonic(), {}
    deadline = started + minutes * 60
    while time.monotonic() < deadline:
        status, detail = call(f"/ui/api/sessions/{sid}")
        job = next((j for j in (detail.get("jobs") or []) if j.get("id") == jobs[0].get("id")), {})
        if job.get("status") not in ("queued", "running", None):
            break
        time.sleep(1)
    print(f"     (transcribe job, hybrid: {job.get('status', 'not finished')} after about {time.monotonic() - started:.0f} s"
          + (f"; {job['info']}" if job.get("info") else "") + (f"; {job['error']}" if job.get("error") else "") + ")", flush=True)
    recording = next(iter((detail.get("session") or {}).get("recordings") or []), {})
    lines = recording.get("transcript") or []
    voices = next(iter((detail.get("speakers") or {}).values()), []) or []
    said = [(line, voice) for line, voice in zip(lines, voices) if voice is not None]
    timed = sum(1 for line in lines if line.get("w"))
    together = sum(1 for i, (a, va) in enumerate(said) for b, vb in said[i + 1:]
                   if va != vb and a["s"] < b["e"] and b["s"] < a["e"])
    check(job.get("status") == "done" and len(said) == len(lines) > 0 and len({v for _, v in said}) > 1 and timed > 0,
          f"its transcript has {len(lines)} lines, each one voice's, of {len({v for _, v in said})} voices, "
          f"{timed} of them with their words' times")
    check(together > 0, f"and where people talk at once, lines of two voices go on at the same time ({together} pairs)")


def cli_token(issuer: str, user: str, password: str) -> str | None:
    """A person's access token from the test realm's command-line client (a password grant,
    which only the test realm allows), as a script would hold one."""
    status, _, body = Browser().one(issuer + "/protocol/openid-connect/token", {
        "grant_type": "password", "client_id": "audiocool-cli", "username": user, "password": password, "scope": "openid"})
    return json.loads(body).get("access_token") if status == 200 else None


def kept_apart(app: str, browsers: dict[str, "Browser"], cli: Callable[[str], str | None], clip: bytes) -> tuple[dict[str, str], dict[str, str]]:
    """With sign-in on, each person's meetings are theirs: made by their phone's own code, seen
    in their lists, search and by id, and by nobody else's page, code, agent token or
    command-line token; admin rights come with the browser's sign-in only."""
    run = secrets.token_hex(4)
    ui = {"X-AudioCool": "1"}

    def page(user: str, path: str, method: str = "GET"):
        status, _, body = browsers[user].one(app + path, headers=ui, method=method, body=b"" if method != "GET" else None)
        return status, body

    def bearer(token: str, path: str, method: str = "GET", body: bytes | None = None, extra: dict | None = None):
        headers = {"Authorization": f"Bearer {token}", **(extra or {})}
        if body is not None:
            headers.setdefault("Content-Type", "application/json")
        status, _, answer = Browser().one(app + path, headers=headers, body=body, method=method)
        return status, answer

    def mcp(token: str, tool: str, arguments: dict):
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
        return bearer(token, "/mcp", "POST", json.dumps(message).encode(), {"Accept": "application/json, text/event-stream"})

    # Each person's own pairing code and agent token, from their own page.
    code, agent = {}, {}
    for user in ("ada", "grace"):
        status, body = page(user, "/ui/api/pair")
        code[user] = json.loads(body).get("token") if status == 200 else None
        status, body = page(user, "/ui/api/agents/token", "POST")
        agent[user] = json.loads(body).get("token") if status == 200 else None
    check(all(code.values()) and code["ada"] != code["grace"], "ada and grace each have a pairing code of their own")
    check(all(agent.values()) and agent["ada"] != agent["grace"], "ada and grace each have an agent token of their own")
    if not (all(code.values()) and all(agent.values())):
        return {}, {}

    # Each makes a meeting with their phone's code: the session, then the public-domain clip.
    sid, word = {}, {}
    for user in ("ada", "grace"):
        sid[user], word[user] = f"kind-{user}-{run}", f"{user}word{run}"
        now = int(time.time() * 1000)
        session = {"id": sid[user], "version": 1, "title": f"Meeting {word[user]}", "createdAt": now, "updatedAt": now,
                   "recordings": [{"id": "r1", "file": "recording-1.m4a", "durationMs": 11000, "createdAt": now}],
                   "notes": [{"id": "n1", "text": f"A note of {user}'s about {word[user]}", "createdAt": now}]}
        status, body = bearer(code[user], f"/api/v1/sessions/{sid[user]}", "PUT", json.dumps({"session": session, "files": {}}).encode())
        made = status == 200
        status, _ = bearer(code[user], f"/api/v1/sessions/{sid[user]}/files/recording-1.m4a", "PUT", clip, {"Content-Type": "application/octet-stream"})
        check(made and status == 204, f"{user}'s phone, with {user}'s code, sends a meeting and its recording (public-domain clip) ({status})")
    other = {"ada": "grace", "grace": "ada"}

    for user in ("ada", "grace"):
        them = other[user]
        status, body = page(user, "/ui/api/sessions")
        check(status == 200 and sid[user] in body and sid[them] not in body, f"{user}'s page lists {user}'s meeting and not {them}'s ({status})")
        status, body = page(user, f"/ui/api/search?q={word[user]}")
        mine = status == 200 and json.loads(body).get("total", 0) > 0
        status, body = page(user, f"/ui/api/search?q={word[them]}")
        check(mine and status == 200 and json.loads(body).get("total") == 0 and sid[them] not in body,
              f"{user}'s search finds {user}'s words and not {them}'s")
        status, _ = page(user, f"/ui/api/sessions/{sid[user]}")
        theirs, _ = page(user, f"/ui/api/sessions/{sid[them]}")
        audio, _ = page(user, f"/ui/api/sessions/{sid[them]}/audio/r1")
        check(status == 200 and theirs == 404 and audio == 404, f"by id, {user}'s page opens {user}'s meeting, not {them}'s nor its sound ({status}, {theirs}, {audio})")
        status, body = bearer(code[user], "/api/v1/sessions")
        check(status == 200 and sid[user] in body and sid[them] not in body, f"{user}'s code lists {user}'s meeting and not {them}'s on the phone's API ({status})")
        status, _ = bearer(code[user], f"/api/v1/sessions/{sid[them]}")
        check(status == 404, f"{user}'s code can't open {them}'s meeting ({status})")
        status, _ = bearer(code[user], f"/api/v1/sessions/{sid[them]}/files/recording-1.m4a", "PUT", b"x", {"Content-Type": "application/octet-stream"})
        check(status == 404, f"{user}'s code can't put a file into {them}'s meeting ({status})")
        def result(status: int, body: str) -> dict:
            return json.loads(body).get("result", {}) if status == 200 else {}
        ids = [m["id"] for m in result(*mcp(agent[user], "list_meetings", {})).get("structuredContent", {}).get("meetings", [])]
        opened = result(*mcp(agent[user], "get_meeting", {"meeting": sid[user]}))
        theirs = result(*mcp(agent[user], "get_meeting", {"meeting": sid[them]}))
        found = result(*mcp(agent[user], "search", {"query": word[user]})).get("structuredContent", {}).get("total")
        not_found = result(*mcp(agent[user], "search", {"query": word[them]})).get("structuredContent", {}).get("total")
        check(sid[user] in ids and sid[them] not in ids and opened.get("isError") is False and theirs.get("isError") is True
              and found and not_found == 0,
              f"{user}'s agent token lists, opens and finds {user}'s meetings only (listed {len(ids)}, found {found} of "
              f"{user}'s words and {not_found} of {them}'s; {them}'s meeting: {(theirs.get('content') or [{}])[0].get('text', '')[:40]!r})")

    # Codes and tokens used where they don't belong.
    status, _ = bearer(code["grace"], "/mcp", "POST", b'{"jsonrpc":"2.0","id":1,"method":"ping"}')
    check(status == 401, f"grace's pairing code is no agent token ({status})")
    status, _ = bearer(agent["grace"], "/api/v1/sessions")
    check(status == 401, f"grace's agent token is no pairing code ({status})")
    status, _ = bearer("ABCDEFGHJKLMNPQR", "/api/v1/sessions")
    check(status == 401, f"a made-up code gets nothing ({status})")
    status, _, body = browsers["ada"].one(app + "/ui/api/sessions", headers={**ui, "Authorization": f"Bearer {code['grace']}"})
    check(status in (401, 403) or (status == 200 and sid["grace"] not in body),
          f"ada's page can't use grace's code ({status})")
    ada_cli = cli("ada")
    status, body = bearer(code["grace"], "/api/v1/sessions", extra={"X-Forwarded-Access-Token": ada_cli or "x"})
    check(sid["ada"] not in body, f"grace's code with ada's token beside it gets nothing of ada's ({status})")
    status, body = bearer(code["grace"], f"/api/v1/sessions/{sid['ada']}", "PUT", json.dumps({"session": {
        "id": sid["ada"], "title": f"Taken {run}", "recordings": []}, "files": {}}).encode())
    _, mine = page("ada", f"/ui/api/sessions/{sid['ada']}")
    check(f"Meeting {word['ada']}" in mine and f"Taken {run}" not in mine,
          f"a meeting grace's phone sends with the id of ada's is grace's own; ada's is as it was ({status})")

    # Admin rights: through the browser only.
    status, body = page("ada", "/ui/api/admin/accounts")
    check(status == 200 and len(json.loads(body).get("accounts", [])) >= 2, f"ada (an admin), signed in through the browser, gets the admin settings ({status})")
    _, body = page("ada", "/ui/api/info")
    check((json.loads(body).get("signedIn") or {}).get("admin") is True, "... and her page says she is an admin")
    status, _ = page("grace", "/ui/api/admin/accounts")
    check(status == 403, f"grace (not an admin) doesn't get them ({status})")
    check(ada_cli is not None, "ada gets a command-line token from the test realm's command-line client")
    if ada_cli:
        status, body = bearer(ada_cli, "/ui/api/sessions")
        check(status == 200 and sid["ada"] in body and sid["grace"] not in body, f"ada's command-line token has her own meetings ({status})")
        status, _ = bearer(ada_cli, "/ui/api/admin/accounts")
        check(status == 403, f"ada's command-line token doesn't get the admin settings ({status})")

    # Mallory, who is in neither group.
    mallory_cli = cli("mallory")
    for path in ("/ui/api/sessions", "/api/v1/sessions", "/ui/api/admin/accounts"):
        status, body = bearer(mallory_cli or "x", path)
        check(status in (401, 403) and sid["ada"] not in body and sid["grace"] not in body, f"mallory's token gets nothing at {path} ({status})")
    status, _, body = browsers["mallory"].one(app + "/ui/api/sessions", headers=ui)
    check(status in (401, 403), f"mallory's browser gets nothing ({status})")
    print("     (mallory's token: " + ("the realm gives her one; AudioCool refuses it)" if mallory_cli else "the realm gave none)"), flush=True)
    return sid, word


if __name__ == "__main__":
    sys.exit(main())
