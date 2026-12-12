"""An admin's asking for a model the server doesn't have outlives a restart (COMPLETENESS item
11): a job queued for it may still fetch it, and nobody else's asking lets a model be fetched."""

from __future__ import annotations

import json

from test_sharing_the_server import SharedEnv, detector, fetching, phone_job  # noqa: F401 (fixtures)
from test_spaces import BOB, BOSS, SID, Server


def test_an_admins_asking_for_a_model_is_kept_through_a_restart(fetching):
    server, env = fetching, fetching.env
    phone_job(server, BOB)
    env.wait_jobs()
    assert server.ui(BOB, "POST", f"/sessions/{SID}/transcribe", json={"model": "fake-big"}).status_code == 400
    assert "modelsAsked" not in json.loads((env.home / "config.json").read_text())
    phone_job(server, BOSS)
    env.wait_jobs()
    assert server.ui(BOSS, "POST", f"/sessions/{SID}/transcribe", json={"model": "fake-big"}).status_code == 200
    env.wait_jobs()
    assert json.loads((env.home / "config.json").read_text())["modelsAsked"] == ["fake-big"]
    # The server starts again: what the admin asked for still may be fetched.
    server.close()
    env.close()
    env.open()
    again = Server(env)
    try:
        assert again.ui(BOB, "POST", f"/sessions/{SID}/transcribe", json={"model": "fake-big"}).status_code == 200
        env.wait_jobs()
    finally:
        again.close()
