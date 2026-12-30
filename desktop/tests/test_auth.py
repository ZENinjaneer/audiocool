"""Sign-in through a provider (auth.py): which tokens are taken, and every way one is refused.

The provider here is a stand-in: keys made by the tests, a discovery document and a key set
served by a fake fetch, a clock the tests move. Nothing goes over the network.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import threading
import time
import urllib.error
import urllib.request

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
from starlette.datastructures import Headers

from audiocool_desktop import auth

ISSUER = "https://sso.example.com/realms/example"
AUDIENCE = "audiocool"
USERS = "/audiocool-users"
ADMINS = "/audiocool-admins"
DISCOVERY = ISSUER + "/.well-known/openid-configuration"
JWKS = ISSUER + "/protocol/openid-connect/certs"


def rsa_key(bits: int = 2048):
    return rsa.generate_private_key(public_exponent=65537, key_size=bits)


KEY = rsa_key()
OTHER_KEY = rsa_key()
NEW_KEY = rsa_key()
EC_KEY = ec.generate_private_key(ec.SECP256R1())
ED_KEY = ed25519.Ed25519PrivateKey.generate()


def jwk(private, kid: str, alg: str | None = "RS256", **extra) -> dict:
    public = private.public_key()
    if isinstance(public, rsa.RSAPublicKey):
        data = jwt.algorithms.RSAAlgorithm.to_jwk(public, as_dict=True)
    elif isinstance(public, ec.EllipticCurvePublicKey):
        data = jwt.algorithms.ECAlgorithm.to_jwk(public, as_dict=True)
    else:
        data = jwt.algorithms.OKPAlgorithm.to_jwk(public, as_dict=True)
    data.update({"kid": kid, "use": "sig", **extra})
    if alg:
        data["alg"] = alg
    return data


def claims(**changes) -> dict:
    """An access token's claims as Keycloak writes them, for somebody in the users group."""
    now = int(time.time())
    out = {
        "exp": now + 300, "iat": now, "jti": "a1b2", "iss": ISSUER, "aud": [AUDIENCE, "account"],
        "sub": "0f8fad5b-d9cb-469f-a165-70867728950e", "typ": "Bearer", "azp": AUDIENCE,
        "scope": "openid profile email groups", "email_verified": True, "name": "Ada Example",
        "preferred_username": "ada", "email": "ada@example.com", "groups": [USERS],
    }
    out.update(changes)
    return {k: v for k, v in out.items() if v is not None}


def token(key=KEY, kid: str = "k1", alg: str = "RS256", headers: dict | None = None, **changes) -> str:
    return jwt.encode(claims(**changes), key, algorithm=alg, headers={"kid": kid, **(headers or {})})


def b64(data: bytes | dict) -> str:
    if isinstance(data, dict):
        data = json.dumps(data).encode()
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Provider:
    """A stand-in for Keycloak's discovery document and key set, and a clock."""

    def __init__(self, *keys: dict):
        self.keys = list(keys) or [jwk(KEY, "k1")]
        self.issuer = ISSUER
        self.down = False
        self.calls: list[str] = []
        self.now = 1000.0

    def fetch(self, url: str) -> bytes:
        self.calls.append(url)
        if self.down:
            raise OSError("connection refused")
        if url == DISCOVERY:
            return json.dumps({"issuer": self.issuer, "jwks_uri": JWKS}).encode()
        if url == JWKS:
            return json.dumps({"keys": self.keys}).encode()
        raise OSError(f"no such address {url}")

    def clock(self) -> float:
        return self.now

    def jwks_fetches(self) -> int:
        return self.calls.count(JWKS)


def settings(**changes) -> auth.Settings:
    values = dict(issuer=ISSUER, audience=AUDIENCE, users_group=USERS, admins_group=ADMINS)
    values.update(changes)
    return auth.Settings(**values)


@pytest.fixture
def provider():
    return Provider()


@pytest.fixture
def verifier(provider):
    return auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)


def refused(verifier, tok: str, kind=auth.BadToken) -> str:
    with pytest.raises(kind) as e:
        verifier.verify(tok)
    message = str(e.value)
    if len(tok) >= 40:
        assert tok[:40] not in message and tok[-40:] not in message  # the token is never in the log line
    return message


# -- a good token -------------------------------------------------------------------------------


def test_a_good_token_says_who_it_is(verifier, provider):
    who = verifier.identify({"X-Forwarded-Access-Token": token()})
    assert who == auth.Identity(
        subject="0f8fad5b-d9cb-469f-a165-70867728950e", username="ada", name="Ada Example", email="ada@example.com",
        groups=(USERS,), admin=False, client=AUDIENCE, expires=who.expires, issuer=ISSUER,
    )
    assert who.expires > time.time()
    assert who.key == (ISSUER, "0f8fad5b-d9cb-469f-a165-70867728950e")  # OpenID Connect Core 5.7: iss and sub together
    assert provider.calls == [DISCOVERY, JWKS]  # the keys, found through the discovery document


def test_the_keys_are_kept_and_not_fetched_for_every_request(verifier, provider):
    for _ in range(20):
        verifier.verify(token())
    assert provider.jwks_fetches() == 1


def test_no_token_is_nobody(verifier, provider):
    assert verifier.identify({}) is None
    assert verifier.identify({"Authorization": "Basic YWRhOg=="}) is None  # oauth2-proxy's --pass-basic-auth
    assert verifier.identify(Headers({"accept": "text/html"})) is None
    assert provider.calls == []


def test_an_unverified_address_is_not_given():
    assert auth.Verifier(settings(), fetch=Provider().fetch).verify(token(email_verified=False)).email is None
    assert auth.Verifier(settings(), fetch=Provider().fetch).verify(token(email_verified=None)).email is None


def test_without_a_username_the_subject_stands_in(verifier):
    who = verifier.verify(token(preferred_username=None, name=None))
    assert who.username == who.subject and who.name is None


def test_elliptic_curve_and_edwards_keys_are_taken():
    provider = Provider(jwk(EC_KEY, "ec1", "ES256"), jwk(ED_KEY, "ed1", "EdDSA"))
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    assert verifier.verify(token(EC_KEY, "ec1", "ES256")).username == "ada"
    assert verifier.verify(token(ED_KEY, "ed1", "EdDSA")).username == "ada"


def test_rsa_pss_is_taken_from_a_key_that_names_no_algorithm():
    provider = Provider(jwk(KEY, "k1", None))
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    assert verifier.verify(token(alg="PS256")).username == "ada"
    assert verifier.verify(token(alg="RS512")).username == "ada"


# -- times --------------------------------------------------------------------------------------


def test_an_expired_token_is_refused(verifier):
    assert "expired" in refused(verifier, token(exp=int(time.time()) - 120))


def test_clocks_are_allowed_a_little_and_no_more(verifier):
    now = int(time.time())
    assert verifier.verify(token(exp=now - 10)).username == "ada"
    assert verifier.verify(token(nbf=now + 10, iat=now + 10)).username == "ada"
    refused(verifier, token(exp=now - 45))


def test_a_token_not_yet_valid_is_refused(verifier):
    now = int(time.time())
    assert "isn't valid yet" in refused(verifier, token(nbf=now + 120))
    assert "isn't valid yet" in refused(verifier, token(iat=now + 120))


def test_a_token_without_its_times_is_refused(verifier):
    assert "has no 'exp' claim" in refused(verifier, token(exp=None))
    assert "has no 'iat' claim" in refused(verifier, token(iat=None))


# -- issuer and audience ------------------------------------------------------------------------


def test_another_issuer_is_refused(verifier):
    for iss in ("https://sso.example.org/realms/example", ISSUER + "2", ISSUER + "/", ISSUER.upper(), "http://sso.example.com/realms/example"):
        assert "another issuer" in refused(verifier, token(iss=iss)), iss
    assert "'iss'" in refused(verifier, token(iss=None))


def test_another_audience_is_refused(verifier):
    for aud in ("account", ["account", "other-app"], AUDIENCE + "-old", [AUDIENCE.upper()], "audio"):
        assert "isn't for 'audiocool'" in refused(verifier, token(aud=aud)), aud
    assert verifier.verify(token(aud=AUDIENCE)).username == "ada"  # one audience, as a string


def test_a_token_whose_audience_is_only_its_client_is_refused(verifier):
    # Keycloak's access token without an Audience mapper: the client is in azp, not in aud.
    message = refused(verifier, token(aud=None, azp=AUDIENCE))
    assert "'aud'" in message and "Audience mapper" in message


def test_only_the_named_clients_when_some_are_named(provider):
    verifier = auth.Verifier(settings(clients=("audiocool", "audiocool-cli")), fetch=provider.fetch, clock=provider.clock)
    assert verifier.verify(token(azp="audiocool-cli")).client == "audiocool-cli"
    assert "issued to the client" in refused(verifier, token(azp="some-other-app"))
    assert "issued to the client" in refused(verifier, token(azp=None))


def test_with_no_clients_named_only_the_proxys_own_is_taken(provider):
    # (review F4) Another application of the realm whose tokens name audiocool in aud too (an
    # audience mapper in a shared scope, or Keycloak's audience resolve for a person with a
    # client role of it).
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    assert verifier.verify(token()).client == AUDIENCE
    for azp in ("some-other-app", "audiocool-cli", None, "", AUDIENCE.upper()):
        assert "issued to the client" in refused(verifier, token(azp=azp, aud=["some-other-app", AUDIENCE])), azp
    # A token that names its client as RFC 9068 does (client_id) rather than azp.
    assert verifier.verify(token(azp=None, client_id=AUDIENCE)).client == AUDIENCE
    refused(verifier, token(azp=None, client_id="some-other-app"))


def test_a_token_that_names_nobody_is_refused(verifier):
    assert "'sub'" in refused(verifier, token(sub=None))
    refused(verifier, token(sub=""))
    refused(verifier, token(sub=12345))


# -- forgeries ----------------------------------------------------------------------------------


def test_a_token_signed_by_another_key_is_refused(verifier):
    assert "signature is wrong" in refused(verifier, token(OTHER_KEY, "k1"))


def test_a_token_naming_no_key_is_refused(verifier):
    tok = jwt.encode(claims(), KEY, algorithm="RS256")  # no kid
    assert "doesn't name its key" in refused(verifier, tok)


def test_alg_none_is_refused(verifier, provider):
    for alg in ("none", "None", "NONE", None):
        tok = f"{b64({'alg': alg, 'typ': 'JWT', 'kid': 'k1'})}.{b64(claims())}."
        assert "isn't taken" in refused(verifier, tok), alg
        refused(verifier, tok + "c2lnbmF0dXJl")
    assert provider.calls == []  # refused before anything is fetched


def test_a_shared_secret_algorithm_with_the_public_key_as_its_secret_is_refused(verifier, provider):
    public = KEY.public_key()
    secrets = [
        public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo),
        public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.PKCS1),
        json.dumps(jwk(KEY, "k1")).encode(),
    ]
    for alg, digest in (("HS256", hashlib.sha256), ("HS384", hashlib.sha384), ("HS512", hashlib.sha512)):
        for secret in secrets:
            signing_input = f"{b64({'alg': alg, 'typ': 'JWT', 'kid': 'k1'})}.{b64(claims())}"
            tok = signing_input + "." + b64(hmac.new(secret, signing_input.encode(), digest).digest())
            assert "isn't taken" in refused(verifier, tok), alg
    assert provider.calls == []


def test_a_shared_secret_published_as_a_key_is_never_used(provider):
    secret = b"a shared secret, which the provider would never publish"
    provider.keys = [{"kty": "oct", "kid": "k1", "k": b64(secret), "alg": "HS256"}, jwk(KEY, "k2")]
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    tok = jwt.encode(claims(), secret, algorithm="HS256", headers={"kid": "k1"})
    refused(verifier, tok)
    assert verifier.verify(token(kid="k2")).username == "ada"


def test_a_tampered_payload_is_refused(verifier):
    head, _, sig = token().split(".")
    for changed in (claims(sub="someone-else"), claims(groups=[ADMINS]), claims(exp=int(time.time()) + 10**6)):
        assert "signature is wrong" in refused(verifier, f"{head}.{b64(changed)}.{sig}")


def test_a_tampered_header_is_refused(verifier):
    _, body, sig = token().split(".")
    refused(verifier, f"{b64({'alg': 'RS384', 'typ': 'JWT', 'kid': 'k1'})}.{body}.{sig}")


def test_garbage_is_refused(verifier, provider):
    for junk in ("", "x", "a.b", "a.b.c", "....", "not a token at all", "Bearer", "%%%.%%%.%%%",
                 b64(b"\xff\xfe") + ".e30.", "x" * 20_000, "e30.e30.e30", b64({'alg': 'RS256', 'kid': 'k1'}) + ".bm90IGpzb24.c2ln"):
        refused(verifier, junk)


def test_a_key_the_token_names_by_the_wrong_kind_is_refused(provider):
    # A key published for RS256 is used for RS256 alone, and an RSA key for no curve's algorithm.
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    refused(verifier, token(alg="PS256"))
    refused(verifier, token(EC_KEY, "k1", "ES256"))


@pytest.mark.filterwarnings("ignore:The RSA key is 1024 bits")
def test_keys_that_are_not_for_signing_or_too_weak_are_left_out(provider):
    weak = rsa_key(1024)
    provider.keys = [jwk(KEY, "enc1", "RS256", use="enc"), jwk(weak, "weak1"), jwk(KEY, "ops1", key_ops=["encrypt"]),
                     dict(jwk(KEY, "priv1"), d="AQAB"), jwk(EC_KEY, "ec384", "ES384"), jwk(KEY, "k1")]
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    for kid, key, alg in (("enc1", KEY, "RS256"), ("weak1", weak, "RS256"), ("ops1", KEY, "RS256"),
                          ("priv1", KEY, "RS256"), ("ec384", EC_KEY, "ES256")):
        refused(verifier, token(key, kid, alg))
    assert verifier.verify(token()).username == "ada"
    assert verifier.keys.status()["keys"] == 1


# -- the kind of token --------------------------------------------------------------------------


def test_an_id_token_is_refused(verifier):
    # What oauth2-proxy's --pass-authorization-header would pass: refused, and the log says what to do.
    message = refused(verifier, token(typ="ID", aud=AUDIENCE))
    assert "--pass-access-token" in message


def test_other_kinds_of_token_are_refused(verifier):
    for typ in ("Refresh", "Offline", "Logout", "DPoP", "bearer", ""):
        refused(verifier, token(typ=typ))
    refused(verifier, token(headers={"typ": "logout+jwt"}))
    refused(verifier, token(headers={"typ": "id_token+jwt"}))
    assert verifier.verify(token(headers={"typ": "at+jwt"})).username == "ada"
    refused(verifier, token(typ="ID", headers={"typ": "at+jwt"}))  # what the payload says counts too


def test_a_token_must_say_it_is_an_access_token(verifier):
    # Neither Keycloak's typ claim nor RFC 9068's header: it could be an ID token for the same client.
    assert "doesn't say it is an access token" in refused(verifier, token(typ=None))
    refused(verifier, token(typ=None, headers={"typ": "JWT"}))
    for typ in ("at+jwt", "application/at+jwt", "AT+JWT"):
        assert verifier.verify(token(typ=None, headers={"typ": typ})).username == "ada"


def test_an_id_token_without_keycloaks_typ_claim_is_refused(verifier):
    # (review F3) An ID token as another provider writes it: aud the client, no typ claim, header JWT.
    refused(verifier, token(typ=None, aud=AUDIENCE, nonce="n-0S6_WzA2Mj", at_hash="77QmUPtjPfzWtF2AnpK9RQ", auth_time=int(time.time())))


def test_a_token_bound_to_a_key_is_refused(verifier):
    assert "cnf" in refused(verifier, token(cnf={"jkt": "0ZcOCORZNYy-DWpqq30jZyJGHTN0d2HglBV3uiguA4I"}))


def test_a_token_needing_unknown_extensions_is_refused(verifier):
    assert "extension" in refused(verifier, token(headers={"crit": ["exp"]}))


# -- the provider's keys ------------------------------------------------------------------------


def test_a_rotated_key_is_fetched_when_a_token_names_it(verifier, provider):
    assert verifier.verify(token()).username == "ada"
    provider.keys = [jwk(NEW_KEY, "k2"), jwk(KEY, "k1")]  # Keycloak: a new active key, the old one passive
    provider.now += auth.KeySet.UNKNOWN_KEY_WAIT
    assert verifier.verify(token(NEW_KEY, "k2")).username == "ada"
    assert verifier.verify(token()).username == "ada"
    assert provider.jwks_fetches() == 2


def test_a_dropped_key_is_dropped_here_too(verifier, provider):
    verifier.verify(token())
    provider.keys = [jwk(NEW_KEY, "k2")]
    provider.now += auth.KeySet.REFRESH_EVERY - 1
    assert verifier.verify(token()).username == "ada"  # not fetched yet
    provider.now += 2
    assert "doesn't have" in refused(verifier, token())
    assert verifier.verify(token(NEW_KEY, "k2")).username == "ada"


def test_a_stream_of_tokens_naming_unknown_keys_fetches_at_most_once_in_a_while(verifier, provider):
    verifier.verify(token())
    provider.now += 60
    for i in range(200):
        refused(verifier, token(OTHER_KEY, f"forged-{i}"))
        provider.now += 0.1  # 20 seconds of them
    assert provider.jwks_fetches() == 2
    provider.now += auth.KeySet.UNKNOWN_KEY_WAIT
    refused(verifier, token(OTHER_KEY, "forged-again"))
    assert provider.jwks_fetches() == 3


def test_a_token_naming_an_unknown_key_soon_after_a_fetch_is_refused_without_another(verifier, provider):
    verifier.verify(token())
    provider.keys = [jwk(NEW_KEY, "k2"), jwk(KEY, "k1")]
    provider.now += 5
    refused(verifier, token(NEW_KEY, "k2"))  # too soon after the first fetch for another
    assert provider.jwks_fetches() == 1
    provider.now += auth.KeySet.UNKNOWN_KEY_WAIT
    refused(verifier, token(OTHER_KEY, "nope"))  # fetches, and the rotated key comes with it
    provider.now += 5
    assert verifier.verify(token(NEW_KEY, "k2")).username == "ada"
    assert provider.jwks_fetches() == 2


def test_an_unreachable_provider_lets_nobody_in(provider):
    provider.down = True
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    message = refused(verifier, token(), auth.KeysUnavailable)
    assert ISSUER in message and "connection refused" in message  # for the operator
    with pytest.raises(auth.KeysUnavailable) as e:
        verifier.verify(token())
    assert ISSUER not in e.value.public and "refused" not in e.value.public and e.value.status == 503
    assert verifier.ready() is not None and "connection refused" in verifier.ready()


def test_an_unreachable_provider_is_not_hammered(provider):
    provider.down = True
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    for _ in range(100):
        refused(verifier, token(), auth.KeysUnavailable)
    assert len(provider.calls) == 1
    provider.now += auth.KeySet.RETRY_WAIT
    provider.down = False
    assert verifier.verify(token()).username == "ada"


def test_keys_held_are_used_for_a_while_when_the_provider_stops_answering(verifier, provider):
    verifier.verify(token())
    provider.down = True
    provider.now += auth.KeySet.REFRESH_EVERY + 1
    assert verifier.verify(token()).username == "ada"
    assert "connection refused" in verifier.keys.status()["error"]
    provider.now += auth.KeySet.KEEP_FOR - auth.KeySet.REFRESH_EVERY
    refused(verifier, token(), auth.KeysUnavailable)


def test_a_provider_with_no_usable_keys_lets_nobody_in(provider):
    provider.keys = [jwk(KEY, "enc1", use="enc")]
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    assert "no signing keys" in refused(verifier, token(kid="enc1"), auth.KeysUnavailable)
    assert verifier.ready() is not None


def test_a_broken_key_set_lets_nobody_in(provider):
    for body in (b"<html>gateway timeout</html>", b'{"keys": "none"}', b"[]"):
        verifier = auth.Verifier(settings(), fetch=lambda url, body=body: body if url == JWKS else provider.fetch(url),
                                 clock=provider.clock)
        refused(verifier, token(), auth.KeysUnavailable)


def test_a_discovery_document_for_another_issuer_is_refused(provider):
    provider.issuer = "https://sso.example.org/realms/example"
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    assert "discovery document names the issuer" in refused(verifier, token(), auth.KeysUnavailable)
    assert JWKS not in provider.calls


def test_the_keys_from_an_address_the_deployment_names(provider):
    inside = "https://keycloak.sso.svc:8443/realms/example/protocol/openid-connect/certs"
    verifier = auth.Verifier(settings(jwks_url=inside),
                             fetch=lambda url: provider.fetch(JWKS) if url == inside else provider.fetch(url), clock=provider.clock)
    assert verifier.verify(token()).username == "ada"
    assert DISCOVERY not in provider.calls


def test_the_keys_from_a_file(tmp_path, provider):
    path = tmp_path / "jwks.json"
    path.write_text(json.dumps({"keys": [jwk(KEY, "k1")]}))

    def no_network(url):
        raise AssertionError(f"fetched {url}")

    verifier = auth.Verifier(settings(jwks_file=path), fetch=no_network, clock=provider.clock)
    assert verifier.verify(token()).username == "ada"
    path.write_text(json.dumps({"keys": [jwk(NEW_KEY, "k2")]}))  # the file is changed (a rotation)
    provider.now += auth.KeySet.UNKNOWN_KEY_WAIT
    assert verifier.verify(token(NEW_KEY, "k2")).username == "ada"
    path.unlink()
    provider.now += auth.KeySet.KEEP_FOR + 1
    assert "key file" in refused(verifier, token(NEW_KEY, "k2"), auth.KeysUnavailable)


def test_fetching_only_takes_web_addresses():
    for url in ("file:///etc/passwd", "ftp://example.com/keys", "/etc/passwd", "http://sso.example.com/keys"):
        with pytest.raises(OSError, match="not an https address"):
            auth.http_get(url)
    with pytest.raises(OSError, match="not an https address"):
        auth.http_get("file:///etc/passwd", insecure_http=True)


def test_redirects_are_not_followed():
    # One could lead from https to http, or to anybody's keys.
    request = urllib.request.Request("https://sso.example.com/realms/example/protocol/openid-connect/certs")
    with pytest.raises(urllib.error.HTTPError, match="isn't followed"):
        auth._NoRedirects().redirect_request(request, None, 302, "Found", {}, "http://evil.example.net/keys")
    assert any(isinstance(h, auth._NoRedirects) for h in auth._opener.handlers)
    assert not any(type(h) is urllib.request.HTTPRedirectHandler for h in auth._opener.handlers)


def test_keys_over_plain_http_are_not_taken_silently(provider, caplog):
    # (review F2) Whoever can answer for an http address between here and the provider could
    # serve keys of their own, and sign in as anybody.
    with pytest.raises(auth.SettingsError, match="INSECURE_HTTP"):
        settings(issuer="http://sso.example.com/realms/example")
    with pytest.raises(auth.SettingsError, match="INSECURE_HTTP"):
        settings(jwks_url="http://keycloak.sso.svc:8080/realms/example/protocol/openid-connect/certs")
    # A discovery document that sends the keys to an http address.
    doc = json.dumps({"issuer": ISSUER, "jwks_uri": "http://sso.example.com/certs"}).encode()
    verifier = auth.Verifier(settings(), fetch=lambda url: doc if url == DISCOVERY else provider.fetch(JWKS), clock=provider.clock)
    assert "isn't an https address" in refused(verifier, token(), auth.KeysUnavailable)
    # With the switch, for a test cluster, it is taken, and the log says what that means.
    caplog.set_level(logging.WARNING, logger="audiocool_desktop.auth")
    inside = "http://keycloak.sso.svc:8080/realms/example/protocol/openid-connect/certs"
    verifier = auth.Verifier(settings(jwks_url=inside, insecure_http=True),
                             fetch=lambda url: provider.fetch(JWKS) if url == inside else provider.fetch(url), clock=provider.clock)
    assert verifier.verify(token()).username == "ada"
    assert "INSECURE_HTTP is on" in caplog.text and "test cluster" in caplog.text


def test_the_insecure_switch_from_the_environment():
    base = {"AUDIOCOOL_OIDC_ISSUER": "http://keycloak.sso.svc:8080/realms/example", "AUDIOCOOL_OIDC_AUDIENCE": AUDIENCE,
            "AUDIOCOOL_OIDC_USERS_GROUP": USERS}
    for value in ("yes", "true", "1", "YES"):
        assert auth.Settings.from_env({**base, "AUDIOCOOL_OIDC_INSECURE_HTTP": value}).insecure_http
    for value in ("", "no"):
        with pytest.raises(auth.SettingsError, match="https"):
            auth.Settings.from_env({**base, "AUDIOCOOL_OIDC_INSECURE_HTTP": value})
    with pytest.raises(auth.SettingsError, match="yes or no"):
        auth.Settings.from_env({**base, "AUDIOCOOL_OIDC_INSECURE_HTTP": "please"})


# -- groups -------------------------------------------------------------------------------------


def test_groups_as_full_paths(verifier):
    who = verifier.verify(token(groups=["/staff", USERS, "/staff/night"]))
    assert who.groups == ("/staff", USERS, "/staff/night") and not who.admin
    assert who.in_group("/staff") and who.in_group("/staff/night") and not who.in_group("/night")


def test_a_subgroup_of_the_users_group_is_in_it(verifier):
    assert verifier.verify(token(groups=[USERS + "/team-a"])).username == "ada"
    assert verifier.verify(token(groups=[USERS + "/team-a/north"])).username == "ada"


def test_groups_named_like_the_users_group_are_not_it(verifier):
    for groups in (["/audiocool-users-old"], ["/audiocool-users2"], ["/audiocool-user"], ["audiocool-users"],
                   ["/other/audiocool-users"], ["/AudioCool-Users"], ["/audiocool-users "], [" /audiocool-users"],
                   ["/audiocool-users~/x"], ["//audiocool-users"], ["/audiocool"], [], ["/"], ["audiocool-users/x"]):
        refused(verifier, token(groups=groups), auth.NotAllowed)
    assert "not in '/audiocool-users'" in refused(verifier, token(groups=["/audiocool-users-old"]), auth.NotAllowed)


def test_groups_as_bare_names_let_nobody_in(verifier):
    # Keycloak's Group Membership mapper with "Full group path" off writes the names alone, which
    # any group of that name anywhere in the realm shares; the log says what to turn on.
    for groups in (["audiocool-users"], ["audiocool-admins"], ["staff", "audiocool-users"]):
        assert "Full group path" in refused(verifier, token(groups=groups), auth.NotAllowed)


def test_a_bare_group_name_in_the_settings_stops_the_start():
    # (review F7) A bare name would be any group of that name, including one somebody who may
    # make subgroups of a group they manage could make and join.
    for changes in ({"users_group": "audiocool-users"}, {"admins_group": "audiocool-admins"}, {"users_group": "a/b"}):
        with pytest.raises(auth.SettingsError, match="full path"):
            settings(**changes)
    with pytest.raises(auth.SettingsError, match="full path"):
        auth.Settings.from_env({"AUDIOCOOL_OIDC_ISSUER": ISSUER, "AUDIOCOOL_OIDC_AUDIENCE": AUDIENCE,
                                "AUDIOCOOL_OIDC_USERS_GROUP": "audiocool-users"})


def test_groups_as_a_single_string(verifier):
    assert verifier.verify(token(groups=USERS)).groups == (USERS,)


def test_groups_of_odd_shapes_are_no_groups(verifier):
    for groups in ({"/audiocool-users": True}, 7, [7, None, {"name": USERS}], True):
        refused(verifier, token(groups=groups), auth.NotAllowed)
    assert verifier.verify(token(groups=[USERS, USERS, 3])).groups == (USERS,)


def test_a_token_without_groups_says_where_they_should_be(verifier):
    message = refused(verifier, token(groups=None), auth.NotAllowed)
    assert "no 'groups' claim" in message


def test_without_groups_the_log_says_what_it_means_as_far_as_the_server_can_tell(verifier, provider):
    """(the kind cluster run's finding 9) Keycloak leaves the groups claim out of the token of
    somebody in no group at all, so a token without it isn't by itself a realm set up wrongly. Until a token
    for the same client has had the claim, the log gives both readings; after one has, the
    mapper is there, and the person is in no group."""
    message = refused(verifier, token(groups=None), auth.NotAllowed)
    assert "in no group at all" in message and "must" in message and "docs/desktop/sign-in.md" in message
    assert verifier.verify(token(sub="someone-else", groups=[USERS])).username == "ada"  # a token with the claim
    message = refused(verifier, token(groups=None), auth.NotAllowed)
    assert "they are in no group at all" in message and "other tokens for 'audiocool' have had it" in message
    assert "must" not in message and "docs/desktop/sign-in.md" not in message
    # Another client's tokens are another mapper's: for them it is still either.
    cli = auth.Verifier(settings(clients=(AUDIENCE, "audiocool-cli")), fetch=provider.fetch, clock=provider.clock)
    cli.verify(token(groups=[USERS]))
    message = refused(cli, token(groups=None, azp="audiocool-cli"), auth.NotAllowed)
    assert "no token for 'audiocool-cli' has had it" in message and "must" in message


def test_another_groups_claim(provider):
    verifier = auth.Verifier(settings(groups_claim="audiocool_groups"), fetch=provider.fetch, clock=provider.clock)
    assert verifier.verify(token(groups=None, audiocool_groups=[USERS])).username == "ada"
    refused(verifier, token(), auth.NotAllowed)  # the groups claim isn't the one named


def test_a_person_outside_the_users_group_is_not_allowed(verifier):
    with pytest.raises(auth.NotAllowed) as e:
        verifier.verify(token(groups=["/staff"]))
    assert e.value.identity.username == "ada" and e.value.status == 403
    assert "ada" in str(e.value) and "ada" not in e.value.public


def test_an_admin(verifier):
    who = verifier.verify(token(groups=[USERS, ADMINS]))
    assert who.admin
    assert verifier.verify(token(groups=[ADMINS])).admin  # an admin gets in without the users group too
    assert verifier.verify(token(groups=[ADMINS + "/ops"])).admin
    for groups in ([USERS, "/audiocool-admins-old"], [USERS, "audiocool-admins"], [USERS, "/x/audiocool-admins"]):
        assert not verifier.verify(token(groups=groups)).admin


def test_without_an_admins_group_nobody_is_an_admin(provider):
    verifier = auth.Verifier(settings(admins_group=None), fetch=provider.fetch, clock=provider.clock)
    assert not verifier.verify(token(groups=[USERS, ADMINS])).admin
    refused(verifier, token(groups=[ADMINS]), auth.NotAllowed)


def test_roles_are_not_groups(verifier):
    # Realm roles don't stand in for groups: a role named like the users group lets nobody in.
    tok = token(groups=None, realm_access={"roles": [USERS, "audiocool-users"]}, roles=[USERS])
    refused(verifier, tok, auth.NotAllowed)


# -- which token a request carries --------------------------------------------------------------


def test_the_proxys_header_or_a_bearer_token():
    tok = token()
    assert auth.presented_token({"X-Forwarded-Access-Token": tok}) == tok
    assert auth.presented_token({"authorization": f"Bearer {tok}"}) == tok
    assert auth.presented_token({"Authorization": f"bearer  {tok} "}) == tok
    assert auth.presented_token(Headers({"x-forwarded-access-token": tok, "authorization": f"Bearer {tok}"})) == tok
    assert auth.presented_token({"X-Forwarded-Access-Token": tok, "Authorization": "Basic YWRhOg=="}) == tok
    assert auth.presented_token({"Authorization": "Basic YWRhOg=="}) is None
    assert auth.presented_token({"X-Forwarded-User": "ada", "X-Forwarded-Groups": ADMINS}) is None


def test_two_different_tokens_or_one_header_twice_are_refused():
    a, b = token(), token(NEW_KEY, "k2")
    for headers in ({"X-Forwarded-Access-Token": a, "Authorization": f"Bearer {b}"},
                    Headers(raw=[(b"authorization", f"Bearer {a}".encode()), (b"authorization", f"Bearer {b}".encode())]),
                    Headers(raw=[(b"x-forwarded-access-token", a.encode()), (b"x-forwarded-access-token", a.encode())]),
                    {"Authorization": "Bearer "}, {"X-Forwarded-Access-Token": " "}):
        with pytest.raises(auth.BadToken):
            auth.presented_token(headers)


def test_what_the_proxy_says_about_the_person_is_not_believed(verifier):
    tok = token(groups=["/staff"])
    with pytest.raises(auth.NotAllowed):
        verifier.identify({"X-Forwarded-Access-Token": tok, "X-Forwarded-Groups": USERS, "X-Forwarded-User": "root"})


# -- settings -----------------------------------------------------------------------------------


def test_settings_from_the_environment():
    assert auth.Settings.from_env({}) is None
    assert auth.Settings.from_env({"AUDIOCOOL_HOME": "/x"}) is None
    s = auth.Settings.from_env({
        "AUDIOCOOL_OIDC_ISSUER": ISSUER, "AUDIOCOOL_OIDC_AUDIENCE": AUDIENCE, "AUDIOCOOL_OIDC_USERS_GROUP": USERS + "/",
        "AUDIOCOOL_OIDC_ADMINS_GROUP": ADMINS, "AUDIOCOOL_OIDC_CLIENTS": "audiocool, audiocool-cli,",
        "AUDIOCOOL_OIDC_JWKS_FILE": "/etc/audiocool/jwks.json",
    })
    assert (s.issuer, s.audience, s.users_group, s.admins_group, s.groups_claim) == (ISSUER, AUDIENCE, USERS, ADMINS, "groups")
    assert s.clients == ("audiocool", "audiocool-cli") and str(s.jwks_file) == "/etc/audiocool/jwks.json"


def test_settings_half_given_are_an_error_and_never_off():
    for env in ({"AUDIOCOOL_OIDC_AUDIENCE": AUDIENCE}, {"AUDIOCOOL_OIDC_ISSUER": ISSUER, "AUDIOCOOL_OIDC_AUDIENCE": AUDIENCE},
                {"AUDIOCOOL_OIDC_USERS_GROUP": USERS}, {"AUDIOCOOL_OIDC_ADMINS_GROUP": ADMINS}):
        with pytest.raises(auth.SettingsError, match="needs AUDIOCOOL_OIDC_"):
            auth.Settings.from_env(env)


def test_a_misspelt_setting_is_an_error_and_never_off():
    with pytest.raises(auth.SettingsError, match="unknown setting AUDIOCOOL_OIDC_ISUER"):
        auth.Settings.from_env({"AUDIOCOOL_OIDC_ISUER": ISSUER, "AUDIOCOOL_OIDC_AUDIENCE": AUDIENCE, "AUDIOCOOL_OIDC_USERS_GROUP": USERS})
    with pytest.raises(auth.SettingsError):
        auth.Settings.from_env({"AUDIOCOOL_OIDC_GROUPS": USERS})


def test_settings_that_make_no_sense():
    for changes in ({"issuer": "sso.example.com"}, {"issuer": "http://sso.example.com/realms/example"}, {"audience": " "},
                    {"users_group": ""}, {"users_group": "/"},
                    {"users_group": "/a//b"}, {"groups_claim": ""}, {"leeway": 3600},
                    {"jwks_url": JWKS, "jwks_file": "/tmp/k.json"}, {"jwks_url": "file:///etc/keys"}):
        with pytest.raises(auth.SettingsError):
            settings(**changes)


def test_the_public_messages_say_nothing_useful():
    for error in (auth.BadToken, auth.NotAllowed, auth.KeysUnavailable):
        assert not any(word in error.public for word in ("kid", "issuer", "audience", "group", "key", "signature"))
    assert (auth.BadToken.status, auth.NotAllowed.status, auth.KeysUnavailable.status) == (401, 403, 503)


# -- from the independent review ----------------------------------------------------------------


def raw_token(header: dict, payload: dict | None = None) -> str:
    """A token whose header is whatever the sender likes (signature junk: it is never reached)."""
    return f"{b64(header)}.{b64(payload or {'sub': 'x'})}.{b64(b'sig')}"


@pytest.mark.parametrize("header", [{"alg": ["RS256"], "kid": "k1"}, {"alg": {"x": 1}, "kid": "k1"}])
def test_an_odd_alg_is_refused_not_a_crash(header):
    # (review F5) An unhashable alg made `alg not in ALGORITHMS` raise TypeError.
    verifier = auth.Verifier(settings(), fetch=Provider().fetch, clock=Provider().clock)
    with pytest.raises(auth.BadToken):
        verifier.verify(raw_token(header))


def test_a_deeply_nested_header_is_refused_not_a_crash():
    verifier = auth.Verifier(settings(), fetch=Provider().fetch, clock=Provider().clock)
    header = b64(("[" * 5000 + "]" * 5000).encode())
    with pytest.raises(auth.BadToken):
        verifier.verify(f"{header}.{b64({'sub': 'x'})}.{b64(b'sig')}")


def test_anything_unexpected_while_checking_is_a_refusal(verifier, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("something PyJWT didn't expect")

    monkeypatch.setattr(auth.jwt, "decode", boom)
    message = refused(verifier, token())
    assert "RuntimeError" in message and "\n" not in message


def test_settings_present_but_empty_are_never_off():
    # (review F1) What a chart renders from unset values: the names are there, the values empty.
    for env in ({"AUDIOCOOL_OIDC_ISSUER": "", "AUDIOCOOL_OIDC_AUDIENCE": "", "AUDIOCOOL_OIDC_USERS_GROUP": ""},
                {"AUDIOCOOL_OIDC_ISSUER": "  "}, {"AUDIOCOOL_OIDC_CLIENTS": ""}, {"AUDIOCOOL_OIDC_INSECURE_HTTP": ""}):
        with pytest.raises(auth.SettingsError, match="needs AUDIOCOOL_OIDC_"):
            auth.Settings.from_env(env)


def test_a_slow_fetch_for_an_unknown_key_does_not_hold_up_good_tokens():
    # (review F6) One thread fetches; the others go on with the keys held.
    provider = Provider()
    slow = threading.Event()

    def fetch(url):
        if slow.is_set():
            time.sleep(2.0)  # the provider is slow (or an address that takes its time to time out)
        return provider.fetch(url)

    verifier = auth.Verifier(settings(), fetch=fetch, clock=provider.clock)
    verifier.verify(token())          # the keys are had
    provider.now += auth.KeySet.UNKNOWN_KEY_WAIT
    slow.set()
    attacker = threading.Thread(target=lambda: pytest.raises(auth.BadToken, verifier.verify, token(kid="nope")))
    attacker.start()
    time.sleep(0.2)                    # the attacker's token is fetching
    started = time.monotonic()
    verifier.verify(token())           # a good token, with a key that is known
    waited = time.monotonic() - started
    another_unknown = time.monotonic()
    refused(verifier, token(kid="nope-too"))  # doesn't wait for the fetch either, and doesn't start another
    waited_unknown = time.monotonic() - another_unknown
    attacker.join()
    assert waited < 0.5, f"a good token waited {waited:.1f} s for somebody else's key fetch"
    assert waited_unknown < 0.5 and provider.jwks_fetches() == 2


def test_a_slow_scheduled_fetch_holds_up_only_the_request_that_makes_it():
    provider = Provider()
    slow = threading.Event()

    def fetch(url):
        if slow.is_set():
            time.sleep(2.0)
        return provider.fetch(url)

    verifier = auth.Verifier(settings(), fetch=fetch, clock=provider.clock)
    verifier.verify(token())
    provider.now += auth.KeySet.REFRESH_EVERY  # the keys are due to be fetched again
    slow.set()
    first = threading.Thread(target=verifier.verify, args=(token(),))
    first.start()
    time.sleep(0.2)  # the first request is fetching
    started = time.monotonic()
    assert verifier.verify(token()).username == "ada"  # the next goes on with the keys held
    waited = time.monotonic() - started
    first.join()
    assert waited < 0.5, f"waited {waited:.1f} s for another request's fetch"
    assert provider.jwks_fetches() == 2


def test_with_no_keys_held_the_threads_wait_for_one_fetch():
    provider = Provider()
    gate = threading.Event()

    def fetch(url):
        gate.wait(5)
        return provider.fetch(url)

    verifier = auth.Verifier(settings(), fetch=fetch, clock=provider.clock)
    results: list[str] = []
    threads = [threading.Thread(target=lambda: results.append(verifier.verify(token()).username)) for _ in range(8)]
    for t in threads:
        t.start()
    time.sleep(0.2)
    gate.set()
    for t in threads:
        t.join()
    assert results == ["ada"] * 8 and provider.jwks_fetches() == 1


# -- admins through the browser only ------------------------------------------------------------


@pytest.fixture
def with_cli(provider):
    return auth.Verifier(settings(clients=(AUDIENCE, "audiocool-cli")), fetch=provider.fetch, clock=provider.clock)


def test_an_admin_through_the_proxys_client_is_an_admin(with_cli):
    for groups in ([USERS, ADMINS], [ADMINS]):
        who = with_cli.verify(token(groups=groups))
        assert who.admin and who.client == AUDIENCE
    assert with_cli.verify(token(azp=None, client_id=AUDIENCE, groups=[ADMINS])).admin


def test_the_same_admin_through_another_client_is_a_user(with_cli):
    who = with_cli.verify(token(azp="audiocool-cli", groups=[USERS, ADMINS]))
    assert not who.admin and who.client == "audiocool-cli" and who.in_group(ADMINS)
    assert not with_cli.verify(token(azp=None, client_id="audiocool-cli", groups=[USERS, ADMINS + "/ops"])).admin


def test_an_admins_only_member_through_another_client_is_refused(with_cli):
    message = refused(with_cli, token(azp="audiocool-cli", groups=[ADMINS]), auth.NotAllowed)
    assert "through the browser" in message
