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

from audiocool_desktop import gpuhold  # noqa: E402
from audiocool_desktop.gpus import HOLD, WAIT_FOR_ROOM, Gpu, waits_for_room  # noqa: E402
from audiocool_desktop.server import fixed_address, pairing_setting, signout_address, trusted_networks  # noqa: E402
from audiocool_desktop.spaces import lapse_days  # noqa: E402
from audiocool_desktop.teams import CREATORS, ENV as TEAMS_ENV, Settings as TeamsSettings, keycloak_address  # noqa: E402

CHART = DEPLOY / "helm" / "audiocool"
SCHEMA = json.loads((CHART / "values.schema.json").read_text())
APP = SCHEMA["properties"]["app"]["properties"]
PROXY = SCHEMA["properties"]["oauth2Proxy"]["properties"]
TEAMS = SCHEMA["properties"]["teams"]["properties"]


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
            "http://audiocool.corp.test:8080/oauth2/sign_out", "https://sso.corp.test/realms/audiocool/account", "https://sso.corp.test?x=1",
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


PARENTS = ["/audiocool-teams", "/groups/teams", "/audiocool-teams/", "/a b/c d", "/ä/ö", "/audiocool-users-teams",
           # (and what the server refuses)
           "", "/", "//", "/a//b", "audiocool-teams", " /a", "/ a", "/a/ b", "/a\tb", "/audiocool-users", "/audiocool-users/teams"]
KEYCLOAKS = ["https://sso.corp.test", "https://sso.corp.test/", "https://sso.corp.test:8443/auth", "http://keycloak.keycloak.svc.cluster.local:8080",
             "https://[fd00::1]:8443", "https://sso.corp.test/a@b",
             # (and what the server refuses)
             "https://someone@sso.corp.test", "https://sso.corp.test?x=1", "https://sso.corp.test#x", "https://", "https://:8443",
             "ftp://sso.corp.test", "sso.corp.test", "//sso.corp.test", "https://sso corp.test", "https://sso.corp.test/a b"]


def teams_with_parent(parent: str) -> TeamsSettings:
    return TeamsSettings(keycloak="https://sso.corp.test", realm="audiocool", client_id="audiocool-teams", client_secret_file=Path("unused"),
                         users_group="/audiocool-users", admins_group="/audiocool-admins", parent=parent)


@pytest.mark.parametrize("value", PARENTS)
def test_a_parent_group_the_chart_takes_the_server_takes(value):
    # The schema takes the form; validate.yaml refuses the users and admins groups, and the
    # groups above and under them, as the server does (teams_validate_test.yaml).
    if schema_takes("parentGroup", value, TEAMS) and value.rstrip("/") not in ("/audiocool-users", "/audiocool-admins") \
            and not value.startswith(("/audiocool-users/", "/audiocool-admins/")):
        assert takes(teams_with_parent, value), value


@pytest.mark.parametrize("value", KEYCLOAKS)
def test_a_keycloak_address_the_chart_takes_the_server_takes(value):
    # (An http address is the server's only with auth.oidc.insecureHttp, which validate.yaml asks for.)
    if value and schema_takes("keycloakUrl", value, TEAMS):
        assert takes(lambda v: keycloak_address(v, insecure_http=True), value), value


def test_the_teams_settings_the_chart_renders_are_the_servers():
    """Every AUDIOCOOL_TEAMS_ name the deployment renders is one the server reads (it stops on
    any other), and who makes teams is one of the server's two choices."""
    rendered = set(re.findall(r"name: (AUDIOCOOL_TEAMS_[A-Z_]+)", (CHART / "templates" / "deployment.yaml").read_text()))
    assert rendered == set(TEAMS_ENV.values())
    assert set(TEAMS["creators"]["enum"]) == set(CREATORS)
    assert takes(teams_with_parent, yaml_default("parentGroup"))


def yaml_default(name: str) -> str:
    found = re.search(rf"^  {name}: (\S+)$", (CHART / "values.yaml").read_text(), re.M)
    assert found is not None, name
    return found.group(1)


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


def test_pairing_off_as_the_chart_sets_it_is_off_for_the_server():
    """app.pairing false renders the server's setting with a value the server reads as off; true
    renders none, which the server takes as on, as it does on its own."""
    assert APP["pairing"]["type"] == "boolean"
    deployment = (CHART / "templates" / "deployment.yaml").read_text()
    rendered = re.findall(r'name: AUDIOCOOL_PAIRING, value: "([^"]*)"', deployment)
    assert rendered == ["off"] and pairing_setting(rendered[0]) is False
    assert '{{- if eq (toString $v.app.pairing) "false" }}' in deployment and pairing_setting(None) is True


def test_waiting_for_room_as_the_chart_sets_it_is_on_for_the_server():
    """gpu.waitForRoom renders the setting with a value the server reads as on."""
    assert SCHEMA["properties"]["gpu"]["properties"]["waitForRoom"]["type"] == "boolean"
    rendered = re.search(rf'name: {re.escape(WAIT_FOR_ROOM)}, value: "([^"]*)"',
                         (CHART / "templates" / "deployment.yaml").read_text())
    assert rendered is not None
    assert waits_for_room({WAIT_FOR_ROOM: rendered[1]})


class _NoGpu:
    """A stand-in for a GPU's memory that nothing is taken of (the hold isn't started)."""

    def give(self, block) -> None:
        pass

    def empty_cache(self) -> None:
        pass


def test_holding_a_gpu_as_the_chart_sets_it_is_read_by_the_server():
    """gpu.hold renders the setting in forms the server reads: true as the setting that holds the
    GPU with the most free memory, and a GPU's UUID (or the start of one), as the schema lets it
    through, as that GPU. A number isn't let through: to the server it is yes or no."""
    hold = SCHEMA["properties"]["gpu"]["properties"]["hold"]
    assert {"type": "boolean"} in hold["anyOf"]
    pattern = next(form["pattern"] for form in hold["anyOf"] if form["type"] == "string")
    template = (CHART / "templates" / "deployment.yaml").read_text()
    rendered = re.search(rf'name: {re.escape(HOLD)}, value: {{{{ if eq \(toString \$v.gpu.hold\) "true" }}}}"([^"]*)"', template)
    assert rendered is not None
    found = [Gpu(0, 0, "GPU-1a2b3c4d-0000-4000-8000-000000000000", 3_000, 24_564),
             Gpu(2, 1, "GPU-9f8e7d6c-0000-4000-8000-000000000000", 20_000, 24_564)]
    assert not re.fullmatch(pattern, "0") and not re.fullmatch(pattern, "2")
    # Nor capitals, which name no GPU as nvidia-smi lists them: the server would hold nothing.
    assert not re.fullmatch(pattern, "GPU-1A2B")
    for value, index in ((rendered[1], 2), ("GPU-1a2b", 0), ("GPU-9f8e7d6c-0000-4000-8000-000000000000", 2)):
        assert value == rendered[1] or re.fullmatch(pattern, value)
        try:
            held = gpuhold.start({HOLD: value}, memory=_NoGpu, read=lambda: found, run=False)
            assert held is not None and held.gpu.index == index, value
        finally:
            gpuhold.stop()
