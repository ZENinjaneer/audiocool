"""Sign-up through a deployed AudioCool, in real browsers: people sign up themselves on the
provider's sign-in page, wait, and an admin lets one in and turns another away.

    .venv/bin/python tools/signup_check.py                  the kind cluster (deploy/kind)
    .venv/bin/python tools/signup_check.py --app URL --issuer URL --state DIR --domain example.com

Headless Chrome (muted), a browser of its own for each person, as on three computers. Against
Keycloak, oauth2-proxy and the server as they run (the chart's ``signup.enabled``, and the realm
as ``deploy/kind/login.sh signup`` sets it). The steps:

1. Somebody new (a login the check makes up, ``signup-<run>-a``) opens AudioCool, is sent to the
   provider's sign-in page, and signs up there (Register). The form says under the address field
   which domain it takes; an address at another (``--wrong-domain``) is refused with words that
   name the domain, and no login is made.
2. With an address at the domain (``--domain``), the sign-up is taken, and the person lands on
   AudioCool's waiting page: they have signed up and an admin has still to let them in, with
   Check again and Sign out, and nothing of the app's (no script, no menu); the page's API
   answers 403 with the same words. Check again leaves them there.
3. A second person (``signup-<run>-b``) signs up the same way, in a browser of their own.
4. An admin (``--admin``, ada) signs in: beside the menu of their account a count says that
   people wait (two at least), and Settings › People lists both, with their names, addresses and
   when they signed up.
5. The admin lets the first in and turns the second away (each asked first, as the page does).
   The first moves off the list; the second is listed as turned away, by the admin.
6. The first clicks Check again on their waiting page and is in: AudioCool, signed in as
   themselves, a user and no admin, whose page's API gives nothing of the admins'.
7. The second clicks Check again and is told that an admin has turned their sign-up away; their
   requests are refused with those words. They sign out from that page, and AudioCool asks for a
   password again.

Every login the check made is deleted at the end, through Keycloak's admin API as its own
administrator (``--state``'s keycloak-admin), and nothing of their passwords is written or shown.
The kind harness's defaults: its address and issuer (deploy/kind/env.sh), its state folder (the
admin's password in ``<admin>-password``), and the test cluster's sign-up domain, audiocool.test.
Names ending in ``.test`` are sent to 127.0.0.1, by Chrome and by this script. ``--shots DIR``
saves a screenshot after each step. Needs Chrome or Chromium on the PATH. Run it with the page
checks' lock held: ``flock -s /tmp/audiocool-browser-check.lock``.
"""

from __future__ import annotations

import argparse
import json
import secrets
import shutil
import sys
import tempfile
import time
import urllib.parse
import wave
from pathlib import Path

DESKTOP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DESKTOP))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cluster_check import KIND_APP, KIND_ISSUER, KIND_STATE, Run, request, send_test_names_to_loopback  # noqa: E402
from record_check import Chrome  # noqa: E402

#: The server's words to a sign-up's requests (signups.WAITING, signups.TURNED_AWAY).
WAITING = "you have signed up, and an admin of this AudioCool has still to let you in"
TURNED_AWAY = "an admin of this AudioCool has turned your sign-up away"
REGISTER = 'a[href*="/login-actions/registration"]'


def where(run: Run, timeout: float = 30.0) -> str:
    """Waits for the page to be done loading: 'register' (the provider's sign-up form), 'form'
    (its sign-in form), 'waiting' or 'turned-away' (AudioCool's waiting page), 'app', or 'other'."""
    return run.until("document.readyState === 'complete' && (document.querySelector('#kc-register-form') ? 'register'"
                     " : document.querySelector('#kc-form-login') ? 'form'"
                     " : document.querySelector('main#waiting') ? 'waiting' : document.querySelector('main#turned-away') ? 'turned-away'"
                     " : document.querySelector('nav a[data-nav], .nav a[data-nav]') ? 'app' : document.body ? 'other' : '')",
                     timeout, "a page")


def text(run: Run, selector: str) -> str:
    return " ".join((run.js(f"(document.querySelector({selector!r}) || {{innerText: ''}}).innerText") or "").split())


def fill(run: Run, fields: dict[str, str]) -> None:
    """Types each value into the form's field of that id, as a person would."""
    for field, value in fields.items():
        run.js(f"document.querySelector({'#' + field!r}).value = ''")
        run.tab.click(f"#{field}")
        run.tab.type(value)


class Keycloak:
    """Keycloak's admin API of the realm, as its own administrator: to see that a refused sign-up
    made no login, and to delete the check's logins at the end."""

    def __init__(self, issuer: str, admin_password: str):
        self.base, self.realm = issuer.rsplit("/realms/", 1)
        status, _, body = request(self.base + "/realms/master/protocol/openid-connect/token", "POST", urllib.parse.urlencode({
            "grant_type": "password", "client_id": "admin-cli", "username": "admin", "password": admin_password}).encode(),
            {"Content-Type": "application/x-www-form-urlencoded"})
        self.token = json.loads(body).get("access_token") if status == 200 else None
        if not self.token:
            raise RuntimeError(f"Keycloak's administrator couldn't sign in ({status})")

    def call(self, method: str, where: str) -> tuple[int, object]:
        status, _, body = request(f"{self.base}/admin/realms/{self.realm}{where}", method, None, {"Authorization": f"Bearer {self.token}"})
        try:
            return status, (json.loads(body) if body.strip() else None)
        except ValueError:
            return status, None

    def login(self, username: str) -> dict | None:
        status, found = self.call("GET", "/users?" + urllib.parse.urlencode({"username": username, "exact": "true"}))
        return next((u for u in found if u.get("username") == username), None) if status == 200 and isinstance(found, list) else None


def silence(path: Path) -> Path:
    """A second of silence, for the fake microphone Chrome is started with (nothing records here)."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * 16000)
    return path


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--app", default=KIND_APP, help=f"the public address (default the kind harness's, {KIND_APP})")
    p.add_argument("--issuer", default=KIND_ISSUER, help=f"the provider's issuer (default {KIND_ISSUER})")
    p.add_argument("--state", type=Path, default=KIND_STATE,
                   help="the folder with <admin>-password and keycloak-admin (default the kind harness's)")
    p.add_argument("--admin", default="ada", help="an admin of AudioCool, who lets people in (default ada)")
    p.add_argument("--domain", default="audiocool.test", help="a domain the realm takes sign-ups at (default audiocool.test)")
    p.add_argument("--wrong-domain", default="elsewhere.test", help="one it doesn't (default elsewhere.test)")
    p.add_argument("--shots", help="folder for a screenshot after each step")
    p.add_argument("--chrome", default=None, help="the browser to drive (default: google-chrome, chromium or chromium-browser on the PATH)")
    args = p.parse_args()
    binary = args.chrome or next((b for b in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser") if shutil.which(b)), None)
    if binary is None:
        print("No Chrome or Chromium on the PATH.", file=sys.stderr)
        return 2
    shots = Path(args.shots) if args.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    send_test_names_to_loopback()
    app, issuer, domain = args.app.rstrip("/"), args.issuer.rstrip("/"), args.domain.lower()
    try:
        admin_password = (args.state / f"{args.admin}-password").read_text().strip()
        kc = Keycloak(issuer, (args.state / "keycloak-admin").read_text().strip())
    except (OSError, RuntimeError) as e:
        print(f"Can't begin: {e} (the kind harness's up.sh writes the state folder)", file=sys.stderr)
        return 2
    print(f"AudioCool at {app}, its provider at {issuer}; sign-ups at {domain}", flush=True)

    run_id = secrets.token_hex(3)
    first, second = f"signup-{run_id}-a", f"signup-{run_id}-b"
    # Passwords made here for the check's own logins, held in memory only.
    password = {first: secrets.token_urlsafe(18), second: secrets.token_urlsafe(18)}
    names = {first: ("Avery", f"Signup {run_id}"), second: ("Blake", f"Signup {run_id}")}
    work = Path(tempfile.mkdtemp(prefix="audiocool-signup-check-"))
    wav = silence(work / "silence.wav")
    origin = urllib.parse.urlsplit(app)
    switches = ("--host-resolver-rules=MAP *.test 127.0.0.1",)
    failures: list[str] = []
    browsers: list[Chrome] = []

    def browser(name: str, scripts_past_the_page: bool = False) -> Run:
        """A browser of its own. ``scripts_past_the_page``: the check's own scripts run in pages
        whose policy allows none (the waiting page's), to ask the server as the person's browser."""
        chrome = Chrome(wav, work / f"profile-{name}", binary, switches=switches)
        browsers.append(chrome)
        chrome.first.size(1280, 900)
        if scripts_past_the_page:
            chrome.first.call("Page.setBypassCSP", enabled=True)
        run = Run(chrome.first, app, issuer, shots / name if shots else None)
        if run.shots:
            run.shots.mkdir(parents=True, exist_ok=True)
        run.failures = failures  # (one list for the whole check)
        return run

    def sign_up(run: Run, user: str, address: str) -> str:
        """The form filled as the person would, and sent: where it ended."""
        given, family = names[user]
        fill(run, {"username": user, "email": address, "firstName": given, "lastName": family,
                   "password": password[user], "password-confirm": password[user]})
        run.click_away("#kc-register-form [type=submit]")
        return where(run)

    def opened_sign_up(run: Run) -> bool:
        run.go(app + "/")
        if not run.check(where(run) == "form" and run.js("location.href").startswith(issuer),
                         f"AudioCool sends somebody new to the provider's sign-in page ({run.js('location.origin')})"):
            return False
        if not run.check(bool(run.js(f"!!document.querySelector({REGISTER!r})")), "... which has a way to sign up (Register)"):
            return False
        run.click_away(REGISTER)
        return run.check(where(run) == "register", "... to the sign-up form")

    def api(run: Run, path: str, method: str = "GET") -> tuple[int, str]:
        answer = run.js(f"fetch({path!r}, {{method: {method!r}, headers: {{'X-AudioCool': '1'}}}})"
                        ".then(async (r) => ({status: r.status, body: await r.text()})).catch((e) => ({status: 0, body: String(e)}))") or {}
        return answer.get("status", 0), answer.get("body", "")

    try:
        a, b, adm = browser("first", True), browser("second", True), browser("admin")

        print(f"1. {first} signs up, at {args.wrong_domain} first", flush=True)
        if not opened_sign_up(a):
            raise RuntimeError("no sign-up form: nothing else can be checked")
        hint = text(a, "#form-help-text-after-email")
        a.check(domain in hint, f"the form says under the address field which domain it takes ({hint!r})")
        a.shot("sign-up-form")
        ended = sign_up(a, first, f"{first}@{args.wrong_domain}")
        said = text(a, "#input-error-container-email")
        a.check(ended == "register" and "takes addresses at" in said and domain in said and args.wrong_domain not in said,
                f"an address at {args.wrong_domain} is refused, in words that name {domain} ({ended}: {said!r})")
        a.check(kc.login(first) is None, "... and no login is made")
        a.shot("refused")

        print(f"2. {first} signs up at {domain}, and waits", flush=True)
        ended = sign_up(a, first, f"{first}@{domain}")
        a.check(ended == "waiting" and a.js("location.origin") == f"{origin.scheme}://{origin.netloc}",
                f"the sign-up is taken, and AudioCool's waiting page is shown ({ended} at {a.js('location.origin')})")
        a.check(text(a, "h1") == "You have signed up for AudioCool", f"... saying so ({text(a, 'h1')!r})")
        a.check(bool(a.js("!!document.querySelector('#check-again') && !!document.querySelector('#sign-out')")),
                "... with Check again and Sign out")
        a.check(a.js("document.scripts.length") == 0 and not a.js("!!document.querySelector('#account-btn, nav')"),
                "... and nothing of the app's: no script, no menu")
        a.shot("waiting")
        made = kc.login(first)
        a.check(made is not None and made.get("email") == f"{first}@{domain}" and made.get("emailVerified") is False,
                f"Keycloak has the login, with its address unverified ({made and made.get('emailVerified')})")
        for path in ("/ui/api/info", "/ui/api/sessions", "/ui/api/admin/signups"):
            status, body = api(a, path)
            a.check(status == 403 and WAITING in body and "signedIn" not in body,
                    f"the page's API at {path} answers 403, that they wait ({status} {body[:80]!r})")
        a.click_away("#check-again")
        a.check(where(a) == "waiting", "Check again, before an admin has let them in, leaves them waiting")

        print(f"3. {second} signs up, in a browser of their own", flush=True)
        if opened_sign_up(b):
            ended = sign_up(b, second, f"{second}@{domain}")
            b.check(ended == "waiting", f"{second}'s sign-up is taken, and they wait ({ended})")
            b.shot("waiting")

        print(f"4. {args.admin}, an admin, sees who waits", flush=True)
        ended = adm.sign_in(args.admin, admin_password)
        adm.check(ended == "app", f"{args.admin} signs in ({ended})")
        if ended != "app":
            raise RuntimeError(f"{args.admin} couldn't sign in: nothing else can be checked")
        try:
            # (The server counts at most every 30 s, and the page asks every 4.)
            shown = adm.until("(() => { const b = document.querySelector('#signup-count');"
                              " return b && !b.hidden && Number(b.textContent) >= 2 ? b.textContent : ''; })()", 90, "the count of the people waiting")
        except TimeoutError:
            shown = text(adm, "#signup-count")
        adm.check(shown not in ("", None) and int(shown) >= 2, f"beside the menu of their account, a count of the people waiting ({shown!r})")
        label = adm.js("(document.querySelector('#signup-count') || {}).title") or ""
        adm.check("wait to be let in" in label, f"... which says what it counts ({label!r})")
        adm.shot("count")
        adm.tab.click("#signup-count")
        adm.until("location.hash === '#/settings/people'", 15, "Settings › People, from the count")
        adm.until(f"!!document.querySelector('#signups [data-signup-of]') && document.querySelector('#signups').innerText.includes({second!r})",
                  60, "the people waiting, in Settings › People")
        listed = text(adm, "#signups-waiting")
        for user in (first, second):
            adm.check(names[user][0] in listed and f"{user}@{domain}" in listed, f"Settings › People lists {user}, by name and address")
        adm.check("Signed up on" in listed, "... and when each signed up")
        adm.shot("people")

        print(f"5. {args.admin} lets {first} in and turns {second} away", flush=True)
        status, listing = api(adm, "/ui/api/admin/signups")
        ids = {p["username"]: p["id"] for p in json.loads(listing).get("waiting", [])} if status == 200 else {}
        adm.check(first in ids and second in ids, f"the admins' list has both ({status})")
        adm.js("window.confirm = () => true")  # (as the admin answers the page's question)
        if first in ids:
            adm.tab.click(f"[data-let-in={json.dumps(ids[first])}]")
            adm.until(f"!document.querySelector('#signups').innerText.includes({first!r})", 30, f"{first} to go from the list")
            adm.check(True, f"{first} is let in, and goes from the list")
        if second in ids:
            adm.tab.click(f"[data-turn-away={json.dumps(ids[second])}]")
            adm.until("!!document.querySelector('#signups-away')", 30, f"{second} to be listed as turned away")
            away = text(adm, "#signups-away")
            adm.check(second in away and f"by {args.admin}" in away, f"{second} is listed as turned away, by {args.admin} ({away[:120]!r})")
        adm.shot("let-in-and-turned-away")
        groups = kc.call("GET", f"/users/{ids.get(first, '-')}/groups")[1] or []
        paths = sorted(g.get("path") for g in groups if isinstance(g, dict))
        adm.check(paths == ["/audiocool-users"], f"at Keycloak, {first} is in the users group and out of the waiting group ({paths})")
        groups = kc.call("GET", f"/users/{ids.get(second, '-')}/groups")[1] or []
        paths = sorted(g.get("path") for g in groups if isinstance(g, dict))
        adm.check(paths == ["/audiocool-signups"], f"... and {second} is where they were, in the waiting group ({paths})")

        print(f"6. {first} checks again, and is in", flush=True)
        a.click_away("#check-again")
        ended = where(a)
        me = a.who() if ended == "app" else None
        a.check(ended == "app" and bool(me) and me.get("username") == first and not me.get("admin") and "signUps" not in me,
                f"Check again takes {first} into AudioCool, signed in as themselves, no admin ({ended}, {me and me.get('username')})")
        status, _ = api(a, "/ui/api/admin/signups")
        a.check(status == 403, f"... and the admins' list of sign-ups isn't theirs ({status})")
        a.check(not a.js("(() => { const b = document.querySelector('#signup-count'); return b && !b.hidden; })()"),
                "... nor the count")
        a.shot("in")

        print(f"7. {second} checks again, and is told they were turned away", flush=True)
        b.click_away("#check-again")
        ended = where(b)
        b.check(ended == "turned-away" and text(b, "h1") == "An admin has turned your sign-up away",
                f"Check again shows {second} that an admin turned their sign-up away ({ended}: {text(b, 'h1')!r})")
        status, body = api(b, "/ui/api/info")
        b.check(status == 403 and TURNED_AWAY in body, f"... and their requests are refused in those words ({status})")
        b.shot("turned-away")
        b.click_away("#sign-out")
        ended = where(b)
        if ended == "other" and b.js("!!document.querySelector('#kc-logout')"):  # (the provider asks first)
            b.click_away("#kc-logout")
        b.go(app + "/")
        b.check(where(b) == "form", "they sign out from that page, and AudioCool asks for a password again")
        b.shot("signed-out")
    except Exception as e:  # noqa: BLE001 (said, and counted as a failure)
        print(f"  FAIL the check stopped: {e}", flush=True)
        failures.append(str(e))
    finally:
        for chrome in browsers:
            chrome.close()
        for user in (first, second):
            found = kc.login(user)
            if found is not None:
                status, _ = kc.call("DELETE", f"/users/{found['id']}")
                print(f"     (the check's login {user} deleted: {status})", flush=True)
        shutil.rmtree(work, ignore_errors=True)
    print(f"{'All well' if not failures else f'{len(failures)} failed'}.", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
