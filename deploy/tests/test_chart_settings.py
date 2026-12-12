"""The chart's values.schema.json against the server's own checks of the settings the chart
renders: every value the schema lets through is one the server takes at start, so that a
deployment the chart renders doesn't stop with exit 2. Run with the desktop's environment (the
server's checks import its packages)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DEPLOY.parent / "desktop"))

pytest.importorskip("fastapi")

from audiocool_desktop.gpus import WAIT_FOR_ROOM, waits_for_room  # noqa: E402
from audiocool_desktop.server import fixed_address, signout_address, trusted_networks  # noqa: E402
from audiocool_desktop.spaces import lapse_days  # noqa: E402

CHART = DEPLOY / "helm" / "audiocool"
SCHEMA = json.loads((CHART / "values.schema.json").read_text())
APP = SCHEMA["properties"]["app"]["properties"]
PROXY = SCHEMA["properties"]["oauth2Proxy"]["properties"]


def takes(check, value) -> bool:
    try:
        check(value)
        return True
    except ValueError:
        return False


def schema_takes(name: str, value: str, where: dict = APP) -> bool:
    item = where[name]["items"] if where[name]["type"] == "array" else where[name]
    return re.fullmatch(item["pattern"], value) is not None


SIGN_OUT = ["", "/oauth2/sign_out", "/oauth2/sign_out?rd=%2F", "/", "https://audiocool.corp.test/oauth2/sign_out?rd=%2F",
            "http://audiocool.corp.test:8080/oauth2/sign_out", "https://sso.corp.test/realms/demo/account", "https://sso.corp.test?x=1",
            # (and what the server refuses)
            "//elsewhere.corp.test/", "https://someone:secret@sso.corp.test/", "https://someone@sso.corp.test/",
            "https:///logout", "https://sso.corp.test\\logout", "javascript:alert(1)", "ftp://sso.corp.test/", "oauth2/sign_out",
            "/a b", "/a\x01b", "https://:80/", "https://sso.corp.test/a\tb"]
PUBLIC = ["", "https://audiocool.corp.test", "http://audiocool.corp.test:8080", "https://audiocool.corp.test/meetings",
          "https://someone@audiocool.corp.test", "https://audiocool.corp.test?x=1", "https://audiocool.corp.test#x", "ftp://a.test",
          "audiocool.corp.test", "https://:443"]
PROXIES = ["127.0.0.1", "10.244.0.0/16", "0.0.0.0/0", "::1", "fd00:10:244::/56", "::/0", "2001:db8::1/128",
           "1::", "1:2:3:4:5:6:7:8", "fd00::10:244:0:0:0/64",
           "999.1.2.3", "10.0.0.0/33", "010.0.0.1", "1.2.3", "fd00::/129", "10.0.0.1/08", "example.test",
           "1:::2", "1::2::3", ":1:2", "1:2:", "1:2:3:4:5:6:7:8:9", "12345::1"]


@pytest.mark.parametrize("value", SIGN_OUT)
def test_a_sign_out_address_the_chart_takes_the_server_takes(value):
    if schema_takes("signOutUrl", value):
        assert takes(signout_address, value), value


@pytest.mark.parametrize("value", PUBLIC)
def test_a_public_address_the_chart_takes_the_server_takes(value):
    if schema_takes("publicUrl", value):
        assert takes(fixed_address, value), value


@pytest.mark.parametrize("value", PROXIES)
def test_a_proxy_address_the_chart_takes_the_server_takes(value):
    if schema_takes("trustedProxies", value):
        assert takes(trusted_networks, value), value


def test_the_proxys_callback_gives_a_public_address_the_server_takes():
    for value in ("https://audiocool.corp.test/oauth2/callback", "http://audiocool.corp.test:8080/oauth2/callback",
                  "https://audiocool.corp.test/meetings/oauth2/callback", "https://a@audiocool.corp.test/oauth2/callback"):
        if schema_takes("redirectUrl", value, PROXY):
            assert takes(fixed_address, value.removesuffix("/oauth2/callback")), value


def test_the_usual_values_are_taken_by_both():
    for name, check, value in (("signOutUrl", signout_address, "https://audiocool.corp.test/oauth2/sign_out?rd=%2F"),
                               ("signOutUrl", signout_address, "/oauth2/sign_out?rd=%2F"),
                               ("publicUrl", fixed_address, "https://audiocool.corp.test"),
                               ("trustedProxies", trusted_networks, "fd00:10:244::/56")):
        assert schema_takes(name, value) and takes(check, value), (name, value)


def test_the_days_the_chart_takes_the_server_takes():
    days = APP["tokensLapseDays"]
    assert days["type"] == "integer"
    for n in (days["minimum"], 30, days["maximum"]):
        assert takes(lapse_days, str(n))
    assert not takes(lapse_days, str(days["maximum"] + 1))  # (the schema's maximum is the server's)


def test_waiting_for_room_as_the_chart_sets_it_is_on_for_the_server():
    """gpu.waitForRoom renders the setting with a value the server reads as on."""
    assert SCHEMA["properties"]["gpu"]["properties"]["waitForRoom"]["type"] == "boolean"
    rendered = re.search(rf'name: {re.escape(WAIT_FOR_ROOM)}, value: "([^"]*)"',
                         (CHART / "templates" / "deployment.yaml").read_text())
    assert rendered is not None
    assert waits_for_room({WAIT_FOR_ROOM: rendered[1]})
