"""The deployment's default model ($AUDIOCOOL_DEFAULT_MODEL, which the chart's models.default sets):
the model a recording is transcribed with where the settings choose none, on a computer of its own
and for everybody on a server people sign in to; a choice in Settings still comes first."""
from __future__ import annotations

from audiocool_desktop.config import Config, PersonConfig
from conftest import Env
from test_spaces import ADA, BOB, SID, Server


def transcribed_with(jobs: list[dict]) -> list[str]:
    return [j["model"] for j in jobs if j["kind"] == "transcribe"]


def test_the_settings_choice_comes_first_then_the_deployments(tmp_path, monkeypatch):
    config = Config(tmp_path / "home", library=tmp_path / "library")
    assert config.default_model is None
    monkeypatch.setenv("AUDIOCOOL_DEFAULT_MODEL", " fake-fast ")
    assert config.default_model == "fake-fast"
    config.update(defaultModel="fake-best")
    assert config.default_model == "fake-best"
    config.update(defaultModel=None)
    assert config.default_model == "fake-fast"
    # A person's own setting is what they chose, and only that: the deployment's is the server's.
    person = PersonConfig(tmp_path / "ada", tmp_path / "ada-library", config)
    assert person.default_model is None
    person.update(defaultModel="fake-best")
    assert person.default_model == "fake-best"


def test_a_computer_of_its_own_transcribes_with_the_deployments_default_until_settings_choose(tmp_path, monkeypatch):
    monkeypatch.setenv("AUDIOCOOL_DEFAULT_MODEL", "fake-fast")
    env = Env(tmp_path)
    try:
        assert env.ui("GET", "/info").json()["defaultModel"] == "fake-fast"
        assert [m["id"] for m in env.client.get("/api/v1/ping", headers=env.auth).json()["models"] if m["default"]] == ["fake-fast"]
        env.sync_with_audio()
        assert env.client.post(f"/api/v1/sessions/{SID}/transcribe", headers=env.auth).status_code == 202
        env.wait_jobs()
        assert transcribed_with(env.ui("GET", "/jobs").json()["jobs"]) == ["fake-fast"]
        # Settings choose another; cleared, the choice gives way to the deployment's again, not to
        # the first of the models.
        assert env.ui("PUT", "/settings", json={"defaultModel": "fake-best"}).status_code == 200
        assert env.ui("GET", "/info").json()["defaultModel"] == "fake-best"
        assert env.ui("PUT", "/settings", json={"defaultModel": None}).status_code == 200
        assert env.ui("GET", "/info").json()["defaultModel"] == "fake-fast"
    finally:
        env.close()


def test_a_default_the_server_doesnt_know_gives_way_to_its_own(tmp_path, monkeypatch):
    monkeypatch.setenv("AUDIOCOOL_DEFAULT_MODEL", "no-such-model")
    env = Env(tmp_path)
    try:
        assert env.ui("GET", "/info").json()["defaultModel"] == "fake-best"
    finally:
        env.close()


def test_everybody_signed_in_has_the_deployments_default_until_they_choose_another(tmp_path, monkeypatch):
    monkeypatch.setenv("AUDIOCOOL_DEFAULT_MODEL", "fake-fast")
    env = Env(tmp_path)
    server = Server(env)
    try:
        for who in (ADA, BOB):
            assert server.ui(who, "GET", "/settings").json()["defaultModel"] == "fake-fast"
            assert [m["id"] for m in server.phone(who, "GET", "/ping").json()["models"] if m["default"]] == ["fake-fast"]
        assert server.ui(BOB, "PUT", "/settings", json={"defaultModel": "fake-best"}).status_code == 200
        server.sync(ADA)
        server.sync(BOB, sid="b0b0b0b0b0b0")
        env.wait_jobs()
        assert transcribed_with(server.ui(ADA, "GET", "/jobs").json()["jobs"]) == ["fake-fast"]
        assert transcribed_with(server.ui(BOB, "GET", "/jobs").json()["jobs"]) == ["fake-best"]
        # His choice is his own: it is in his settings and not the server's, and cleared it is
        # the deployment's default again.
        assert env.config.default_model == "fake-fast" and server.space(BOB).config.default_model == "fake-best"
        assert server.ui(BOB, "PUT", "/settings", json={"defaultModel": None}).status_code == 200
        assert server.ui(BOB, "GET", "/settings").json()["defaultModel"] == "fake-fast"
    finally:
        server.close()
        env.close()
