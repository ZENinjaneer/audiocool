"""Attacks on the server with sign-in through a provider, written by an independent review of it:
forged and wrong tokens, header tricks, paths and methods that might skip the guard, the
cookie's token on the machine routes, the probes, and the log. Every request goes to the app as
a client that got round the proxy would send it."""

from __future__ import annotations

import base64
import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi.testclient import TestClient

from audiocool_desktop import auth
from audiocool_desktop.server import create_app
from test_auth import ADMINS, AUDIENCE, EC_KEY, ISSUER, KEY, OTHER_KEY, Provider, b64, claims, jwk, settings, token

UI = {"X-AudioCool": "1"}
PING = {"jsonrpc": "2.0", "id": 1, "method": "ping"}


@pytest.fixture
def server(env):
    provider = Provider(jwk(KEY, "k1"), jwk(EC_KEY, "e1", alg="ES256"))
    verifier = auth.Verifier(settings(), fetch=provider.fetch, clock=provider.clock)
    client = TestClient(create_app(env.app, verifier=verifier), client=("10.9.9.9", 5000),
                        base_url="http://audiocool.example.com", raise_server_exceptions=False)
    client.provider = provider
    yield client
    client.close()


def signed_raw(payload: dict, kid: str = "k1") -> str:
    """Signed by the provider's key, with claims PyJWT's encoder wouldn't write."""
    import json
    return jwt.api_jws.PyJWS().encode(json.dumps(payload).encode(), KEY, "RS256", {"kid": kid})


def public_pem() -> bytes:
    return KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def hs256_with(secret: bytes, kid="k1") -> str:
    import hashlib
    import hmac
    head = b64({"alg": "HS256", "typ": "JWT", "kid": kid})
    body = b64(claims())
    sig = hmac.new(secret, f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{b64(sig)}"


def embedded_key_token() -> str:
    """Signed with the attacker's own key, which the header carries (jwk), or points to (jku, x5u)."""
    mine = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    own = jwt.algorithms.RSAAlgorithm.to_jwk(mine.public_key(), as_dict=True)
    return jwt.encode(claims(groups=[ADMINS]), mine, algorithm="RS256",
                      headers={"kid": "k1", "jwk": own, "jku": "https://evil.example.net/jwks", "x5u": "https://evil.example.net/x"})


def forged() -> dict[str, str]:
    now = int(time.time())
    return {
        "alg none": f"{b64({'alg': 'none', 'kid': 'k1'})}.{b64(claims(groups=[ADMINS]))}.",
        "alg none, case": f"{b64({'alg': 'None', 'kid': 'k1'})}.{b64(claims(groups=[ADMINS]))}.",
        "HS256 keyed with the public key (PEM)": hs256_with(public_pem()),
        "HS256 keyed with the JWK's n": hs256_with(base64.urlsafe_b64decode(jwk(KEY, 'k1')['n'] + '==')),
        "own key in jwk/jku/x5u header": embedded_key_token(),
        "payload altered (groups -> admins)": (lambda t: f"{t.split('.')[0]}.{b64(claims(groups=[ADMINS]))}.{t.split('.')[2]}")(token()),
        "RS256 naming the EC key's kid": token(kid="e1"),
        "ES256 naming the RSA key's kid": jwt.encode(claims(), EC_KEY, algorithm="ES256", headers={"kid": "k1"}),
        "PS256 under an RS256-only key": jwt.encode(claims(), KEY, algorithm="PS256", headers={"kid": "k1"}),
        "another key, right kid": token(OTHER_KEY),
        "expired 31 s ago": token(exp=now - 31, iat=now - 400),
        "nbf in 60 s": token(nbf=now + 60),
        "iat in 60 s": token(iat=now + 60),
        "no exp": token(exp=None),
        "issuer with a trailing slash": token(iss=ISSUER + "/"),
        "issuer as a prefix": token(iss=ISSUER[:-1]),
        "issuer as a list": signed_raw(claims(iss=[ISSUER])),
        "audience as a prefix": token(aud="audioco"),
        "audience in a nested list": token(aud=[[AUDIENCE]]),
        "ID token (Keycloak typ)": token(typ="ID"),
        "refresh token": token(typ="Refresh"),
        "offline token": token(typ="Offline"),
        "logout token (header typ)": token(headers={"typ": "logout+jwt"}),
        "DPoP-bound (cnf)": token(cnf={"jkt": "abc"}),
        "sub empty": token(sub=""),
        "sub a number": signed_raw(claims(sub=12)),
        "crit header": token(headers={"crit": ["exp"]}),
        "JWE-shaped (5 parts)": "a.b.c.d.e",
        "kid a list": f"{b64({'alg': 'RS256', 'kid': ['k1']})}.{b64(claims())}.{b64(b'x')}",
    }


@pytest.mark.parametrize("name", list(forged()))
def test_forged_and_wrong_tokens_are_refused(server, name):
    tok = forged()[name]
    for headers in ({"X-Forwarded-Access-Token": tok}, {"Authorization": f"Bearer {tok}"}):
        r = server.get("/ui/api/sessions", headers=headers)
        assert r.status_code == 401, (name, r.status_code, r.text)
        assert r.json() == {"error": "sign in again"}
    r = server.get("/api/v1/sessions", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401, name
    assert server.provider.jwks_fetches() <= 2  # an unknown kid fetches at most once more


def test_header_tricks(server):
    good, admin = token(), token(groups=[ADMINS])
    cases = {
        "proxy header with another person's bearer": {"X-Forwarded-Access-Token": good, "Authorization": f"Bearer {admin}"},
        "underscore spelling of the proxy header": {"X_Forwarded_Access_Token": good},
        "token in a cookie": {"Cookie": f"_oauth2_proxy={good}"},
        "Basic carrying the token": {"Authorization": "Basic " + base64.b64encode(f"x:{good}".encode()).decode()},
        "bearer with a tab": {"Authorization": f"Bearer\t{good}"},
        "empty proxy header": {"X-Forwarded-Access-Token": ""},
    }
    for name, headers in cases.items():
        assert server.get("/ui/api/sessions", headers=headers).status_code == 401, name
    # The same header twice (raw list, so httpx keeps both).
    r = server.get("/ui/api/sessions", headers=[("X-Forwarded-Access-Token", good), ("X-Forwarded-Access-Token", admin)])
    assert r.status_code == 401
    r = server.get("/ui/api/sessions", headers=[("Authorization", f"Bearer {good}"), ("Authorization", f"Bearer {admin}")])
    assert r.status_code == 401
    # A token in the query string (RFC 6750 2.3) isn't taken.
    assert server.get(f"/ui/api/sessions?access_token={good}").status_code == 401


def test_paths_and_methods_that_might_skip_the_guard(server):
    for method in ("GET", "HEAD", "OPTIONS", "POST", "PUT", "DELETE", "PATCH", "TRACE"):
        for path in ("/", "/ui/api/sessions", "/static/app.js", "/api/v1/sessions", "/mcp", "/mcp/", "//api/v1/sessions",
                     "/api/v1/../v1/sessions", "/%61pi/v1/sessions", "/healthz/../ui/api/sessions", "/HEALTHZ", "/healthz;x",
                     "/readyz%00", "/ui/api/sessions/", "/static/../ui/api/sessions"):
            r = server.request(method, path, headers=UI)
            assert r.status_code == 401, (method, path, r.status_code, r.text[:80])


def test_the_cookie_token_does_not_reach_the_machine_routes(server):
    # What oauth2-proxy sends on for a signed-in browser that a page on another site made send a
    # request: the cookie's token, no Authorization, perhaps that page's Origin.
    tok = token(groups=[ADMINS])
    for method, path in (("GET", "/api/v1/sessions"), ("POST", "/api/v1/imports"), ("POST", "/mcp"), ("GET", "/mcp")):
        r = server.request(method, path, headers={"X-Forwarded-Access-Token": tok, "Origin": "https://evil.example.net"}, json=PING)
        assert r.status_code in (401, 403), (method, path)
    # The UI's API with the cookie's token but without the header a cross-site form can't add.
    r = server.post("/ui/api/pair/reset", headers={"X-Forwarded-Access-Token": tok, "Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 403


def test_the_probes_need_nothing_and_give_nothing(server):
    assert server.get("/healthz").status_code == 200
    assert server.head("/healthz").status_code == 405  # FastAPI's GET routes don't answer HEAD (probes use GET)
    assert server.post("/healthz", headers=UI).status_code == 405
    assert server.get("/readyz").json() == {"ok": True}


def test_logs_never_hold_the_token(server, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    for tok in forged().values():
        server.get("/ui/api/sessions", headers={"X-Forwarded-Access-Token": tok})
    server.get("/ui/api/sessions", headers={"X-Forwarded-Access-Token": token(groups=["/staff"])})
    text = caplog.text
    for tok in list(forged().values()) + [token(groups=["/staff"])]:
        if len(tok) > 20:
            for part in tok.split("."):
                if len(part) > 20:
                    assert part not in text
