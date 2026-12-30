"""Who is asking: the person a request's signed token names, when sign-in through a provider
(Keycloak) is switched on.

In front of the server, oauth2-proxy does the browser's login and passes the person's access
token on with each request (``X-Forwarded-Access-Token``, its ``--pass-access-token``); a script
that has a token of its own sends it as ``Authorization: Bearer ...``. Nothing here trusts the
proxy: every token is checked as if it came from anybody, so a request that gets round the proxy
gets no further than one that doesn't.

A token is taken when it is signed by one of the provider's published keys, with one of the
signature algorithms such a provider uses (never ``none``, never a shared secret); names this
deployment's issuer exactly and its audience among its own; was issued to the proxy's client,
or to another client the deployment names; is within its times, give or take a small allowance
for clocks; says it is an access token (Keycloak's ``typ: Bearer``, or RFC 9068's ``at+jwt``
header), so that an ID token, a refresh token or one bound to a key its bearer must prove is
refused; and names somebody (``sub``). Then the person must be in the users group, or the admins
group, that the deployment names. Groups are Keycloak's full paths, compared whole: a subgroup of
a named group counts as in it (``/audiocool/team`` is in ``/audiocool``), as Keycloak's subgroups
take their parent's roles, and nothing else that merely starts the same way does.

The provider's keys come from its discovery document, or from an address or a file the
deployment names (a cluster with no internet has its Keycloak inside, or the keys in a file),
over HTTPS and without following redirects: the keys are what every check rests on. They are
kept, fetched again every quarter of an hour so that a key the provider has dropped is dropped
here too, and fetched at once when a token names a key that isn't known (the provider has
rotated its keys), but not more than once in 30 seconds however many such tokens arrive. A fetch
is made by one thread while the others go on with the keys held. When the keys can't be had,
nobody gets in: the keys held are used for up to an hour while the provider doesn't answer, and
after that every request is refused until it does.

The errors say what was wrong for the operator's log (``str(error)``) and nothing useful to
whoever sent the token (``error.public``). None of them ever contains the token.

Settings come from the environment (``Settings.from_env``, the ``AUDIOCOOL_OIDC_*`` names below).
With none of those names there, sign-in through a provider is off and the app is the
single-user app; with any of them there, even empty, it is on, and must be complete.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

log = logging.getLogger(__name__)

#: The header oauth2-proxy passes the person's access token in (``--pass-access-token``).
ACCESS_TOKEN_HEADER = "x-forwarded-access-token"

#: The signature algorithms taken, each with the kind of key (and curve) it must be made with:
#: those of RFC 7518 and RFC 8037 that use a key pair, which are the ones Keycloak signs with.
#: Not ``none``, and not the HMAC ones, whose key is a shared secret.
ALGORITHMS: dict[str, tuple[str, str | None]] = {
    "RS256": ("RSA", None), "RS384": ("RSA", None), "RS512": ("RSA", None),
    "PS256": ("RSA", None), "PS384": ("RSA", None), "PS512": ("RSA", None),
    "ES256": ("EC", "P-256"), "ES384": ("EC", "P-384"), "ES512": ("EC", "P-521"),
    "EdDSA": ("OKP", "Ed25519"),
}
MIN_RSA_BITS = 2048
LEEWAY = 30.0                # seconds either way, for clocks that don't quite agree
MAX_TOKEN_LENGTH = 16_384    # a token with every group of a large realm is a few kB
MAX_KEYS_DOCUMENT = 1 << 20  # bytes of a discovery document or a key set
FETCH_TIMEOUT = 5.0          # seconds for a discovery document or a key set, all told

#: The ``typ`` header values of a JWT: Keycloak's ``JWT``, or RFC 9068's for an access token.
#: Anything else (``logout+jwt``, say) is some other kind of token.
ACCESS_TOKEN_HEADER_TYPES = {"jwt", "at+jwt", "application/at+jwt"}
#: The header values that by themselves say "an access token" (RFC 9068, section 2.1).
RFC9068_TYPES = {"at+jwt", "application/at+jwt"}

ENV = {
    "issuer": "AUDIOCOOL_OIDC_ISSUER",
    "audience": "AUDIOCOOL_OIDC_AUDIENCE",
    "users_group": "AUDIOCOOL_OIDC_USERS_GROUP",
    "admins_group": "AUDIOCOOL_OIDC_ADMINS_GROUP",
    "groups_claim": "AUDIOCOOL_OIDC_GROUPS_CLAIM",
    "jwks_url": "AUDIOCOOL_OIDC_JWKS_URL",
    "jwks_file": "AUDIOCOOL_OIDC_JWKS_FILE",
    "clients": "AUDIOCOOL_OIDC_CLIENTS",
    "insecure_http": "AUDIOCOOL_OIDC_INSECURE_HTTP",
}
YES, NO = ("1", "yes", "true", "on"), ("", "0", "no", "false", "off")


# -- errors -----------------------------------------------------------------------------------


class AuthError(Exception):
    """Something that keeps a request out. ``str()`` is for the operator; ``public`` and
    ``status`` are what the request is answered with."""

    status = 401
    public = "sign in again"


class BadToken(AuthError):
    """The token can't be taken: forged, expired, not yet valid, for another audience or client
    or from another issuer, of the wrong kind, or not a token at all."""


class NotAllowed(AuthError):
    """The token is good, but the person it names is in neither the users group nor the admins
    group of this deployment. ``identity`` is who they are, for the log."""

    status = 403
    public = "your account isn't allowed to use this AudioCool"

    def __init__(self, message: str, identity: Identity):
        super().__init__(message)
        self.identity = identity


class KeysUnavailable(AuthError):
    """The provider's signing keys can't be had, so no token can be checked and nobody gets in."""

    status = 503
    public = "sign-in is unavailable at the moment; try again shortly"


class SettingsError(ValueError):
    """The deployment's settings for sign-in are incomplete or don't make sense."""


# -- who ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Identity:
    """A person, as a good token names them. What is theirs is kept by ``key``, the issuer and
    the subject together: OpenID Connect Core 1.0, section 5.7, has those two, used together, as
    the only lasting identifier of a person; ``username`` and ``email`` can change."""

    subject: str                # the provider's lasting id for them (``sub``), within its issuer
    username: str               # what they log in as (``preferred_username``; ``sub`` when there is none)
    name: str | None            # their name to show (``name``)
    email: str | None           # their address, only when the provider says it has checked it
    groups: tuple[str, ...]     # every group the token says they are in, as it writes them
    admin: bool                 # in the admins group the deployment names
    client: str | None = None   # the client the token was issued to (``azp``): the proxy, a script's
    expires: float = 0.0        # when the token runs out (``exp``, seconds since 1970)
    issuer: str = ""            # the provider that vouches for them (``iss``)
    # When the provider issued the token (``iat``, seconds since 1970, by its clock): which of two
    # tokens is the later (spaces.py), not who they name, so it isn't compared.
    issued: float = field(default=0.0, compare=False)

    @property
    def key(self) -> tuple[str, str]:
        """(issuer, subject): the key to keep a person's things by."""
        return (self.issuer, self.subject)

    def in_group(self, group: str) -> bool:
        """Whether they are in ``group``, by the same rule as the users and admins groups."""
        return in_group(self.groups, group)


def normalize_group(group: str) -> str:
    """A group as the deployment names it: its full Keycloak path (``/a/b``; a trailing slash is
    dropped). A bare name is refused: with "Full group path" off, Keycloak writes any group of
    that name, anywhere in the realm, alike, including one that somebody allowed to make
    subgroups of a group they manage could make and join."""
    group = group.strip()
    if not group.startswith("/"):
        raise SettingsError(f"{group!r} isn't a group's full path: write it as Keycloak's tokens do with "
                            f"\"Full group path\" on, from the top (/{group or 'audiocool-users'})")
    group = group.rstrip("/")
    if not group or "//" in group:
        raise SettingsError(f"{group or '/'!r} isn't a group's path")
    return group


def in_group(claimed: Iterable[str], group: str) -> bool:
    """Whether the groups a token names put the person in ``group`` (a full path): the same path
    exactly, or a path under it (``/audiocool/team`` is in ``/audiocool``). Case counts, a group
    whose name only starts the same way (``/audiocool-old``) is another group, and a bare name in
    the token (``audiocool``, "Full group path" off) is in no path."""
    group = normalize_group(group)
    prefix = group + "/"
    return any(g == group or g.startswith(prefix) for g in claimed)


def groups_of(claims: Mapping[str, Any], claim: str) -> tuple[str, ...]:
    """The groups in a token's ``claim``: a list of paths (Keycloak's Group Membership mapper),
    or a single one written as a string. Anything that isn't a string is left out."""
    value = claims.get(claim)
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return ()
    seen: dict[str, None] = {}
    for item in value:
        if isinstance(item, str) and item:
            seen.setdefault(item, None)
    return tuple(seen)


# -- settings -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Settings:
    """How a deployment signs people in. ``issuer``, ``audience`` and ``users_group`` are
    needed; the keys come from the issuer's discovery document unless ``jwks_url`` or
    ``jwks_file`` says where they are."""

    issuer: str                          # exactly as tokens write it: https://sso.example.com/realms/example
    audience: str                        # what a token's aud must contain: the proxy's client id
    users_group: str                     # who may use it (a full path)
    admins_group: str | None = None      # who manages it, and may use it (a full path)
    groups_claim: str = "groups"         # the claim the groups are in
    jwks_url: str | None = None          # the provider's keys, where the discovery document isn't wanted
    jwks_file: Path | None = None        # or a file of them (a JWK Set), read again when it changes
    clients: tuple[str, ...] = ()        # the clients whose tokens are taken (azp); none given: the audience's alone
    insecure_http: bool = False          # take keys over plain http (a test cluster only)
    leeway: float = LEEWAY

    def __post_init__(self) -> None:
        schemes = ("https://", "http://") if self.insecure_http else ("https://",)
        if not self.issuer.startswith(schemes):
            raise SettingsError(f"the issuer must be the provider's https:// address, not {self.issuer!r}"
                                + ("" if not self.issuer.startswith("http://") else f" ({ENV['insecure_http']}=yes allows http for a test cluster)"))
        if not self.audience.strip():
            raise SettingsError("the audience is empty")
        if not self.groups_claim.strip():
            raise SettingsError("the groups claim is empty")
        object.__setattr__(self, "users_group", normalize_group(self.users_group))
        if self.admins_group is not None:
            object.__setattr__(self, "admins_group", normalize_group(self.admins_group))
        if self.jwks_url and self.jwks_file:
            raise SettingsError("name the keys' address or their file, not both")
        if self.jwks_url and not self.jwks_url.startswith(schemes):
            raise SettingsError(f"the keys' address must be https://, not {self.jwks_url!r}"
                                + ("" if not self.jwks_url.startswith("http://") else f" ({ENV['insecure_http']}=yes allows http for a test cluster)"))
        if not 0 <= self.leeway <= 300:
            raise SettingsError("the allowance for clocks is between 0 and 300 seconds")

    @property
    def allowed_clients(self) -> tuple[str, ...]:
        """The clients whose tokens are taken: those named, else the proxy's own (the audience)."""
        return self.clients or (self.audience,)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings | None:
        """The settings in the environment; None when no ``AUDIOCOOL_OIDC_*`` name is there at all
        (sign-in through a provider is off). Any of them there, even empty, switches it on, and
        then a needed one that is missing or empty, or a name that isn't one of them, is an error,
        never "off": a deployment that meant to have a login must not start without one (a chart
        renders an unset value as an empty one)."""
        env = os.environ if env is None else env
        present = sorted(name for name in env if name.startswith("AUDIOCOOL_OIDC_"))
        if not present:
            return None
        unknown = [name for name in present if name not in ENV.values()]
        if unknown:  # a misspelt name would otherwise be left out
            raise SettingsError(f"unknown setting {', '.join(unknown)} (the settings are {', '.join(ENV.values())})")
        given = {key: env.get(name, "").strip() for key, name in ENV.items()}
        missing = [ENV[key] for key in ("issuer", "audience", "users_group") if not given[key]]
        if missing:
            raise SettingsError(f"sign-in through a provider is on ({', '.join(present)} given) and needs "
                                f"{', '.join(missing)} as well")
        insecure = given["insecure_http"].lower()
        if insecure not in YES + NO:
            raise SettingsError(f"{ENV['insecure_http']} is yes or no, not {given['insecure_http']!r}")
        return cls(
            issuer=given["issuer"], audience=given["audience"], users_group=given["users_group"],
            admins_group=given["admins_group"] or None, groups_claim=given["groups_claim"] or "groups",
            jwks_url=given["jwks_url"] or None, jwks_file=Path(given["jwks_file"]).expanduser() if given["jwks_file"] else None,
            clients=tuple(c.strip() for c in given["clients"].split(",") if c.strip()), insecure_http=insecure in YES,
        )


# -- the provider's keys ------------------------------------------------------------------------


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Redirects aren't followed: one could lead from https to http, or anywhere else."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "a redirect, which isn't followed", headers, fp)


_opener = urllib.request.build_opener(_NoRedirects)


def http_get(url: str, timeout: float = FETCH_TIMEOUT, insecure_http: bool = False) -> bytes:
    """A discovery document or a key set: over HTTPS (plain HTTP only when ``insecure_http``),
    with no redirects, in ``timeout`` seconds all told. HTTPS is checked against the system's
    certificate authorities, or those in ``$SSL_CERT_FILE`` (a provider with a private CA)."""
    if not url.startswith(("https://", "http://") if insecure_http else ("https://",)):
        raise OSError(f"not an https address: {url!r}")
    deadline = time.monotonic() + timeout
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "AudioCool-Desktop"})
    data = bytearray()
    with _opener.open(request, timeout=timeout) as response:
        while chunk := response.read(65536):
            data += chunk
            if len(data) > MAX_KEYS_DOCUMENT:
                raise OSError(f"{url} answered with more than {MAX_KEYS_DOCUMENT} bytes")
            if time.monotonic() > deadline:
                raise OSError(f"{url} took more than {timeout:g} s to answer")
    return bytes(data)


def parse_key_set(data: Any) -> dict[str, list[dict[str, Any]]]:
    """The signing keys of a JWK Set (RFC 7517) that can be used here, by key id. Keys for
    encryption, private and shared-secret keys, keys of a kind no algorithm here takes or that
    don't fit the algorithm they name, and RSA keys shorter than 2048 bits are left out."""
    if not isinstance(data, dict) or not isinstance(data.get("keys"), list):
        raise ValueError("not a JWK Set (no \"keys\" list)")
    kinds = {kty for kty, _ in ALGORITHMS.values()}
    keys: dict[str, list[dict[str, Any]]] = {}
    for jwk in data["keys"]:
        if not isinstance(jwk, dict) or not isinstance(jwk.get("kid"), str) or jwk.get("kty") not in kinds:
            continue
        if jwk.get("use", "sig") != "sig" or "d" in jwk:
            continue  # a key for encryption, or a private key (which a provider never publishes)
        ops = jwk.get("key_ops")
        if ops is not None and (not isinstance(ops, list) or "verify" not in ops):
            continue
        if "alg" in jwk:
            if not isinstance(jwk["alg"], str) or jwk["alg"] not in ALGORITHMS:
                continue
            kty, crv = ALGORITHMS[jwk["alg"]]
            if jwk["kty"] != kty or (crv is not None and jwk.get("crv") != crv):
                continue  # a key published for an algorithm it can't be used with
        try:
            key = jwt.PyJWK(jwk, algorithm=jwk.get("alg") or _any_algorithm_for(jwk)).key
        except (jwt.PyJWKError, jwt.InvalidKeyError, ValueError, TypeError, KeyError):
            continue
        if isinstance(key, rsa.RSAPublicKey) and key.key_size < MIN_RSA_BITS:
            continue
        keys.setdefault(jwk["kid"], []).append(jwk)
    return keys


def _any_algorithm_for(jwk: Mapping[str, Any]) -> str:
    for alg, (kty, crv) in ALGORITHMS.items():
        if jwk.get("kty") == kty and (crv is None or jwk.get("crv") == crv):
            return alg
    raise ValueError("no algorithm for this key")


class _Held:
    """A key set as fetched at one time; replaced whole, never changed (but for the keys built
    from it, which are only added)."""

    def __init__(self, keys: dict[str, list[dict[str, Any]]], fetched: float):
        self.keys, self.fetched = keys, fetched
        self.built: dict[tuple[str, str], Any] = {}

    def pick(self, kid: str, alg: str) -> Any | None:
        if (kid, alg) in self.built:
            return self.built[(kid, alg)]
        kty, crv = ALGORITHMS[alg]
        for jwk in self.keys.get(kid, []):
            if jwk.get("kty") != kty or (crv is not None and jwk.get("crv") != crv) or jwk.get("alg", alg) != alg:
                continue
            try:
                key = jwt.PyJWK(jwk, algorithm=alg).key
            except (jwt.PyJWKError, jwt.InvalidKeyError, ValueError, TypeError, KeyError):
                continue
            self.built[(kid, alg)] = key
            return key
        return None


class KeySet:
    """The provider's signing keys, kept and fetched again as the module's docstring says.

    ``read`` gives the key set as parsed JSON (and raises when it can't be had); ``clock`` is a
    monotonic clock in seconds. Safe to use from several threads: tokens are checked with the keys
    held, without waiting; one thread at a time fetches, and the others go on with those keys
    meanwhile, and wait for its fetch only when there are none they may use. A fetch blocks the
    thread that makes it for as long as the provider takes to answer (five seconds at most by
    default), so call ``key`` off the event loop."""

    REFRESH_EVERY = 900.0   # fetched again this often, so that a dropped key is dropped here
    UNKNOWN_KEY_WAIT = 30.0  # at most one fetch in this long for tokens naming an unknown key
    RETRY_WAIT = 10.0        # after a failed fetch, none again for this long: the error stands
    KEEP_FOR = 3600.0        # keys held are used this long after they were fetched, while fetches fail

    def __init__(self, read: Callable[[], Any], describe: str, clock: Callable[[], float] = time.monotonic):
        self._read = read
        self.describe = describe
        self._clock = clock
        self._lock = threading.Lock()     # held by the thread that fetches
        self._held: _Held | None = None
        self._attempted = float("-inf")  # when a fetch was last tried
        self._error: str | None = None   # why the last fetch failed, while it stands
        self.fetches = 0

    def key(self, kid: str, alg: str) -> Any | None:
        """The public key of id ``kid`` to check an ``alg`` signature with; None when the provider
        has no such key. Raises KeysUnavailable when the keys can't be had."""
        now = self._clock()
        held = self._usable(now)
        if now - held.fetched >= self.REFRESH_EVERY:
            held = self._fetch_if_free(lambda: now - self._held.fetched >= self.REFRESH_EVERY) or held
        found = held.pick(kid, alg)
        if found is None and kid not in held.keys and now - self._attempted >= self.UNKNOWN_KEY_WAIT:
            fresh = self._fetch_if_free(lambda: now - self._attempted >= self.UNKNOWN_KEY_WAIT)
            if fresh is not None:
                held, found = fresh, fresh.pick(kid, alg)
        if found is None and not held.keys:
            raise KeysUnavailable(f"{self.describe} has no signing keys of a kind this takes")
        return found

    def check(self) -> None:
        """Raises KeysUnavailable unless the keys can be had now (for a readiness probe)."""
        now = self._clock()
        held = self._usable(now)
        if now - held.fetched >= self.REFRESH_EVERY:
            held = self._fetch_if_free(lambda: now - self._held.fetched >= self.REFRESH_EVERY) or held
        if not held.keys:
            raise KeysUnavailable(f"{self.describe} has no signing keys of a kind this takes")

    def status(self) -> dict[str, Any]:
        """For the operator: how many keys are held, how long ago they were fetched, the error."""
        held, now = self._held, self._clock()
        return {"source": self.describe, "keys": sum(len(v) for v in (held.keys if held else {}).values()),
                "age": None if held is None else round(now - held.fetched, 1), "error": self._error}

    def _usable(self, now: float) -> _Held:
        """The keys held, if they may still be used; else those of a fetch, waited for."""
        held = self._held
        if held is not None and now - held.fetched < self.KEEP_FOR:
            return held
        with self._lock:
            held, now = self._held, self._clock()
            if held is not None and now - held.fetched < self.KEEP_FOR:
                return held  # fetched by another thread while this one waited
            if self._error is not None and now - self._attempted < self.RETRY_WAIT:
                raise KeysUnavailable(self._error)
            if not self._fetch(now):
                raise KeysUnavailable(self._error or f"couldn't get the signing keys from {self.describe}")
            return self._held  # type: ignore[return-value]

    def _fetch_if_free(self, still_due: Callable[[], bool]) -> _Held | None:
        """A fetch, unless another thread is making one (or has just made it, or failed at it
        a moment ago): the new keys, or None."""
        if not self._lock.acquire(blocking=False):
            return None
        try:
            now = self._clock()
            if not still_due() or (self._error is not None and now - self._attempted < self.RETRY_WAIT):
                return None
            return self._held if self._fetch(now) else None
        finally:
            self._lock.release()

    def _fetch(self, now: float) -> bool:
        """Fetches the keys (the lock is held). False when that failed; the keys held stay."""
        self._attempted = now
        self.fetches += 1
        try:
            keys = parse_key_set(self._read())
        except Exception as e:  # noqa: BLE001 (whatever the cause, the answer is the same: no new keys)
            self._error = f"couldn't get the signing keys from {self.describe}: {_short(e)}"
            log.warning("%s", self._error)
            return False
        if not keys:
            log.warning("%s has no signing keys of a kind this takes", self.describe)
        self._held, self._error = _Held(keys, now), None
        return True


def _short(e: BaseException) -> str:
    text = str(e) or type(e).__name__
    if isinstance(e, urllib.error.HTTPError):
        text = f"HTTP {e.code}" + (f" ({e.msg})" if e.msg else "")
    return text[:300]


def _shown(value: Any) -> str:
    """A value from a token, for the log: it is whatever the sender wrote, so quoted and cut short."""
    return repr(value)[:120]


# -- the verifier -------------------------------------------------------------------------------


def presented_token(headers: Mapping[str, str]) -> str | None:
    """The provider token a request carries: oauth2-proxy's ``X-Forwarded-Access-Token``, or else
    ``Authorization: Bearer ...``. None when it carries neither (an ``Authorization`` of another
    scheme, such as the Basic one oauth2-proxy can add, isn't a token). Raises BadToken when the
    request carries two different tokens, or one header twice: which of them would count is not
    something to guess. ``headers`` is Starlette's ``request.headers`` or any mapping of them."""
    def values(name: str) -> list[str]:
        if hasattr(headers, "getlist"):
            return list(headers.getlist(name))  # type: ignore[attr-defined]
        return [v for k, v in headers.items() if k.lower() == name]

    forwarded, authorization = values(ACCESS_TOKEN_HEADER), values("authorization")
    if len(forwarded) > 1 or len(authorization) > 1:
        raise BadToken("the request carries the same header more than once")
    bearer = None
    if authorization:
        scheme, _, rest = authorization[0].strip().partition(" ")
        if scheme.lower() == "bearer":
            bearer = rest.strip()
            if not bearer:
                raise BadToken("an empty bearer token")
    token = forwarded[0].strip() if forwarded else None
    if forwarded and not token:
        raise BadToken(f"an empty {ACCESS_TOKEN_HEADER}")
    if token and bearer and token != bearer:
        raise BadToken(f"the request carries one token in {ACCESS_TOKEN_HEADER} and another in Authorization "
                       "(is oauth2-proxy's --pass-authorization-header on? It passes the ID token, which isn't taken)")
    return token or bearer


def _unexpected(e: Exception) -> BadToken:
    """Anything a token makes go wrong that isn't one of the checks: still a refusal, never a
    crash, and one short line for the log (the type and the start of the message, not the token)."""
    return BadToken(f"the token couldn't be read ({type(e).__name__}: {str(e)[:80]})")


class Verifier:
    """Says who a request's token names, by the deployment's ``settings``. ``fetch`` gets an
    address's body (tests give their own; the default is ``http_get``)."""

    def __init__(self, settings: Settings, fetch: Callable[[str], bytes] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.settings = settings
        #: The clients whose good tokens have had the groups claim since the server started: the
        #: provider's mapper puts it in theirs, so one of theirs without it is somebody in no group.
        self._groups_seen: set[str | None] = set()
        self._fetch = fetch or (lambda url: http_get(url, insecure_http=settings.insecure_http))
        self._jwks_uri: str | None = settings.jwks_url
        if settings.insecure_http:
            log.warning("%s is on: the provider's keys may be fetched over plain http, where whoever can answer "
                        "for that address can sign in as anybody. Only for a test cluster.", ENV["insecure_http"])
        if settings.jwks_file is not None:
            self.keys = KeySet(self._read_file, f"the key file {settings.jwks_file}", clock)
        elif settings.jwks_url:
            self.keys = KeySet(self._read_url, settings.jwks_url, clock)
        else:
            self.keys = KeySet(self._read_discovered, f"the provider {settings.issuer}", clock)

    # where the keys come from

    def _get(self, url: str) -> Any:
        if not url.startswith(("https://", "http://") if self.settings.insecure_http else ("https://",)):
            raise ValueError(f"{_shown(url)} isn't an https address")
        return json.loads(self._fetch(url))

    def _read_file(self) -> Any:
        assert self.settings.jwks_file is not None
        data = self.settings.jwks_file.read_bytes()
        if len(data) > MAX_KEYS_DOCUMENT:
            raise ValueError(f"it is larger than {MAX_KEYS_DOCUMENT} bytes")
        return json.loads(data)

    def _read_url(self) -> Any:
        assert self._jwks_uri is not None
        return self._get(self._jwks_uri)

    def _read_discovered(self) -> Any:
        """The keys at the ``jwks_uri`` of the issuer's discovery document (OpenID Connect
        Discovery 1.0, sections 4 and 4.3), whose ``issuer`` must be the issuer exactly."""
        if self._jwks_uri is None:
            doc = self._get(self.settings.issuer.rstrip("/") + "/.well-known/openid-configuration")
            if not isinstance(doc, dict) or doc.get("issuer") != self.settings.issuer:
                raise ValueError(f"its discovery document names the issuer {_shown(doc.get('issuer') if isinstance(doc, dict) else None)}, "
                                 f"not {self.settings.issuer!r}")
            uri = doc.get("jwks_uri")
            if not isinstance(uri, str):
                raise ValueError("its discovery document has no jwks_uri")
            data = self._get(uri)  # over https too: a document that sends the keys elsewhere is refused
            self._jwks_uri = uri
            return data
        return self._get(self._jwks_uri)

    # who

    def identify(self, headers: Mapping[str, str]) -> Identity | None:
        """Who the request's token names; None when it carries no token. Raises BadToken,
        NotAllowed or KeysUnavailable (see each). May block while the keys are fetched."""
        token = presented_token(headers)
        return None if token is None else self.verify(token)

    def verify(self, token: str) -> Identity:
        """Who ``token`` names, if it is good and they may use this deployment."""
        claims = self.claims(token)
        try:
            identity = self._identity(claims)
        except Exception as e:  # noqa: BLE001
            raise _unexpected(e) from None
        s = self.settings
        if s.groups_claim in claims:
            self._groups_seen.add(identity.client)
        if not (identity.admin or in_group(identity.groups, s.users_group)):
            if s.groups_claim not in claims:
                # Keycloak's group mapper leaves the claim out of the token of somebody in no
                # group at all, so the claim's absence alone doesn't say the realm is set up
                # wrongly: another token for the same client that had it does say it isn't.
                if identity.client in self._groups_seen:
                    why = (f"the token has no {s.groups_claim!r} claim, and other tokens for {identity.client!r} have had it: "
                           "they are in no group at all (Keycloak then leaves the claim out)")
                else:
                    why = (f"the token has no {s.groups_claim!r} claim, and no token for {identity.client!r} has had it since the "
                           "server started: either they are in no group at all (Keycloak then leaves the claim out), or the "
                           "provider doesn't put the groups in the access token, which it must "
                           '(docs/desktop/sign-in.md, "Set up Keycloak and oauth2-proxy")')
            elif identity.groups and not any(g.startswith("/") for g in identity.groups):
                why = "its groups are bare names: turn \"Full group path\" on in the provider's groups mapper"
            elif s.admins_group and in_group(identity.groups, s.admins_group):
                why = (f"they are in {s.admins_group!r} but not in {s.users_group!r}, and the token was issued to "
                       f"{identity.client!r}: admins are admins through the browser (the proxy's client) only")
            else:
                why = f"they are not in {s.users_group!r}" + (f" or {s.admins_group!r}" if s.admins_group else "")
            raise NotAllowed(f"{identity.username} ({identity.subject}) may not use this AudioCool: {why}", identity)
        return identity

    def claims(self, token: str) -> dict[str, Any]:
        """The claims of a token that is good for this deployment, whoever it names."""
        try:
            return self._claims(token)
        except AuthError:
            raise
        except Exception as e:  # noqa: BLE001
            raise _unexpected(e) from None

    def _claims(self, token: str) -> dict[str, Any]:
        s = self.settings
        if not isinstance(token, str) or len(token) > MAX_TOKEN_LENGTH or token.count(".") != 2:
            raise BadToken("not a signed token (a JWT of three parts)")
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as e:
            raise BadToken(f"not a readable token: {_short(e)}") from None
        alg, kid = header.get("alg"), header.get("kid")
        if not isinstance(alg, str) or alg not in ALGORITHMS:
            raise BadToken(f"signed with {_shown(alg)}, which isn't taken (only {', '.join(ALGORITHMS)})")
        if not isinstance(kid, str) or not kid:
            raise BadToken("the token doesn't name its key (kid)")
        if "crit" in header:
            raise BadToken(f"the token needs extensions this doesn't know ({_shown(header['crit'])})")
        typ = header.get("typ")
        if typ is not None and (not isinstance(typ, str) or typ.lower() not in ACCESS_TOKEN_HEADER_TYPES):
            raise BadToken(f"a token of type {_shown(typ)}, not an access token")
        key = self.keys.key(kid, alg)
        if key is None:
            raise BadToken(f"signed with a key the provider doesn't have (kid {_shown(kid)}, {alg})")
        try:
            claims = jwt.decode(
                token, key=key, algorithms=[alg], audience=s.audience, issuer=s.issuer, leeway=s.leeway,
                options={"require": ["exp", "iat", "iss", "aud", "sub"], "verify_signature": True, "verify_exp": True,
                         "verify_nbf": True, "verify_iat": True, "verify_iss": True, "verify_aud": True},
            )
        except jwt.ExpiredSignatureError:
            raise BadToken("the token has expired") from None
        except jwt.ImmatureSignatureError:
            raise BadToken("the token isn't valid yet (nbf or iat in the future)") from None
        except jwt.InvalidIssuerError:
            raise BadToken(f"the token is from another issuer than {s.issuer!r}") from None
        except jwt.MissingRequiredClaimError as e:
            hint = (" (Keycloak puts the audience in an access token only with an Audience mapper)" if e.claim == "aud" else
                    " (Keycloak puts sub in an access token through its \"basic\" client scope)" if e.claim == "sub" else "")
            raise BadToken(f"the token has no {e.claim!r} claim{hint}") from None
        except jwt.InvalidAudienceError:
            raise BadToken(f"the token isn't for {s.audience!r} (its aud doesn't name it; Keycloak adds it with an Audience mapper)") from None
        except jwt.InvalidSignatureError:
            raise BadToken("the token's signature is wrong") from None
        except jwt.PyJWTError as e:
            raise BadToken(f"the token can't be taken: {_short(e)}") from None
        # An access token, said so: Keycloak writes the kind of token in its payload ("Bearer" for
        # an access token; "ID", "Refresh", "Offline", "Logout", or "DPoP" for one bound to a
        # key), RFC 9068 in the header (at+jwt). A token that says neither could be an ID token,
        # whose audience is the proxy's client too, and isn't taken (RFC 8725, 2.8 and 3.11).
        kind = claims.get("typ")
        if kind is not None and kind != "Bearer":
            raise BadToken(f"a token of kind {_shown(kind)}, not an access token"
                           + (" (oauth2-proxy passes the access token with --pass-access-token)" if kind == "ID" else ""))
        if kind is None and (not isinstance(typ, str) or typ.lower() not in RFC9068_TYPES):
            raise BadToken("the token doesn't say it is an access token (no typ \"Bearer\" in it, no at+jwt header)")
        if "cnf" in claims:
            raise BadToken("the token is bound to a key its bearer must prove (cnf), which isn't checked here")
        if not isinstance(claims.get("sub"), str) or not claims["sub"]:
            raise BadToken("the token names nobody (sub)")
        client = claims.get("azp", claims.get("client_id"))
        if client not in s.allowed_clients:
            raise BadToken(f"the token was issued to the client {_shown(client)}, not one of {', '.join(s.allowed_clients)} "
                           f"(others are named in {ENV['clients']})")
        return claims

    def _identity(self, claims: Mapping[str, Any]) -> Identity:
        def text(name: str) -> str | None:
            value = claims.get(name)
            return value.strip() if isinstance(value, str) and value.strip() else None

        groups = groups_of(claims, self.settings.groups_claim)
        admins = self.settings.admins_group
        client = text("azp") or text("client_id")
        # An admin is one only with a token issued to the proxy's own client, that is through the
        # browser: a token another client was given (a script's) has a user's rights at most.
        return Identity(
            subject=claims["sub"], username=text("preferred_username") or claims["sub"], name=text("name"),
            email=text("email") if claims.get("email_verified") is True else None, groups=groups,
            admin=admins is not None and in_group(groups, admins) and client == self.settings.audience, client=client,
            expires=float(claims["exp"]), issuer=claims["iss"], issued=float(claims["iat"]),
        )

    def ready(self) -> str | None:
        """None when tokens can be checked now; else why not, for the operator (a readiness probe)."""
        try:
            self.keys.check()
        except KeysUnavailable as e:
            return str(e)
        return None
