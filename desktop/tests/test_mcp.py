"""Agents (MCP) at /mcp: let in only with the agent token Settings makes, never by a web page;
the protocol (initialize, tools/list, tools/call, notifications, batches, errors); the tools
that read a meeting, its transcript, the search and the action items of many meetings; and the
ones that do something, which change what the session page would. The meeting is
test_recap.py's invented one, summarized by a stand-in for the summary model."""

from __future__ import annotations

import pytest

from conftest import Env
from test_recap import ALAN, DETAIL, GRACE, OUTLINE, SID, Minutes, script, transcribed
from test_summaries import make_ready


@pytest.fixture
def meeting(tmp_path):
    """An app with agents let in, and a transcribed meeting of three unnamed voices with its summary."""
    env = Env(tmp_path, engines=[Minutes()])
    make_ready(env.app.summaries)
    env.sync_with_audio(seconds=50, title="Tue Sep 22, 3:05 PM")
    script(env, OUTLINE, DETAIL)
    transcribed(env)
    env.token = env.ui("POST", "/agents/token").json()["token"]
    yield env
    env.close()


def rpc(env: Env, method: str, params: dict | None = None, mid=1, client=None, token: str | None = None):
    headers = {"Authorization": f"Bearer {token or env.token}"}
    return (client or env.client).post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": mid, "method": method, **({"params": params} if params is not None else {})})


def tool(env: Env, which: str, **arguments) -> dict:
    """A tool's result (its data, or its text), failing the test where the call failed."""
    r = rpc(env, "tools/call", {"name": which, "arguments": arguments})
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert result["isError"] is False, result["content"][0]["text"]
    return result.get("structuredContent", result["content"][0]["text"])


def refused(env: Env, which: str, **arguments) -> str:
    r = rpc(env, "tools/call", {"name": which, "arguments": arguments})
    result = r.json()["result"]
    assert r.status_code == 200 and result["isError"] is True
    return result["content"][0]["text"]


def test_agents_get_in_only_with_the_token_that_settings_makes(tmp_path):
    env = Env(tmp_path)
    try:
        call = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        assert env.ui("GET", "/agents").json()["token"] is None
        assert env.client.post("/mcp", json=call).status_code == 404  # not let in at all yet
        token = env.ui("POST", "/agents/token").json()["token"]
        assert len(token) >= 30 and token != env.config.token  # its own, not the phone's pairing code
        assert env.client.post("/mcp", json=call).status_code == 401
        assert env.client.post("/mcp", json=call, headers={"Authorization": f"Bearer {env.config.token}"}).status_code == 401
        assert env.client.post("/mcp", json=call, headers={"Authorization": f"Bearer {token}"}).json() == {"jsonrpc": "2.0", "id": 1, "result": {}}
        # From another machine too (the web UI isn't served there), but no web page may use it.
        assert env.remote.post("/mcp", json=call, headers={"Authorization": f"Bearer {token}"}).status_code == 200
        assert env.remote.get("/ui/api/agents").status_code == 403
        assert env.client.post("/mcp", json=call, headers={"Authorization": f"Bearer {token}", "Origin": "https://somewhere.example"}).status_code == 403
        # A new token puts the old one out; taking it back lets nobody in.
        again = env.ui("POST", "/agents/token").json()["token"]
        assert again != token and env.client.post("/mcp", json=call, headers={"Authorization": f"Bearer {token}"}).status_code == 401
        assert env.ui("DELETE", "/agents/token").json()["token"] is None
        assert env.client.post("/mcp", json=call, headers={"Authorization": f"Bearer {again}"}).status_code == 404
        assert env.ui("GET", "/agents/certificate").status_code == 404  # served over plain HTTP: no certificate of its own
    finally:
        env.close()


def test_the_protocol(meeting):
    env = meeting
    hello = rpc(env, "initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}).json()["result"]
    assert hello["protocolVersion"] == "2025-03-26" and hello["capabilities"] == {"tools": {"listChanged": False}} and hello["serverInfo"]["name"] == "audiocool"
    assert "list_meetings" in hello["instructions"]
    assert rpc(env, "initialize", {"protocolVersion": "1999-01-01"}).json()["result"]["protocolVersion"] == "2025-06-18"
    # A notification has no answer; neither does a batch of notifications.
    note = env.client.post("/mcp", headers={"Authorization": f"Bearer {env.token}"}, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert note.status_code == 202 and note.content == b""
    both = env.client.post("/mcp", headers={"Authorization": f"Bearer {env.token}"},
                           json=[{"jsonrpc": "2.0", "id": "a", "method": "ping"}, {"jsonrpc": "2.0", "method": "notifications/initialized"}])
    assert both.json() == [{"jsonrpc": "2.0", "id": "a", "result": {}}]
    tools = rpc(env, "tools/list").json()["result"]["tools"]
    assert [t["name"] for t in tools] == ["list_meetings", "get_meeting", "get_transcript", "search", "list_action_items", "list_people", "list_jobs",
                                          "name_speaker", "rename_meeting", "mark_action_item", "summarize", "transcribe", "tell_voices_apart"]
    assert all(t["inputSchema"]["type"] == "object" and t["description"] for t in tools)
    assert {t["name"] for t in tools if not t["annotations"]["readOnlyHint"]} == {
        "name_speaker", "rename_meeting", "mark_action_item", "summarize", "transcribe", "tell_voices_apart"}
    assert not any(t["annotations"]["destructiveHint"] for t in tools)  # nothing deletes
    # Errors: a method that isn't, a tool that isn't, arguments that aren't, and what isn't JSON.
    assert rpc(env, "resources/list").json()["error"]["code"] == -32601
    assert rpc(env, "tools/call", {"name": "delete_meeting", "arguments": {}}).json()["error"]["code"] == -32602
    assert refused(env, "get_meeting", meeting=SID, everything=True) == "get_meeting takes no everything"
    assert "no meeting 'nope'" in refused(env, "get_meeting", meeting="nope")
    bad = env.client.post("/mcp", headers={"Authorization": f"Bearer {env.token}", "Content-Type": "application/json"}, content=b"{not json")
    assert bad.status_code == 400 and bad.json()["error"]["code"] == -32700
    assert env.client.get("/mcp", headers={"Authorization": f"Bearer {env.token}"}).status_code == 405


def test_reading_a_meeting(meeting):
    env = meeting
    listed = tool(env, "list_meetings")["meetings"]
    assert len(listed) == 1 and listed[0]["id"] == SID and listed[0]["title"] == OUTLINE["title"]
    assert listed[0]["summary"] == OUTLINE["summary"] and listed[0]["actionItems"] == 4 and listed[0]["transcribed"] is True
    assert tool(env, "list_meetings", query="spring release")["meetings"] and not tool(env, "list_meetings", query="spring holiday")["meetings"]
    assert not tool(env, "list_meetings", since="2099-01-01")["meetings"] and tool(env, "list_meetings", until="2099-01-01")["meetings"]
    assert "a day such as" in refused(env, "list_meetings", since="last tuesday")

    got = tool(env, "get_meeting", meeting=SID)
    assert got["title"] == OUTLINE["title"] and [s["name"] for s in got["speakers"]] == ["Speaker 1", "Speaker 2", "Speaker 3"]
    assert all(s["shareOfSpeaking"].endswith("%") and s["named"] is False for s in got["speakers"])
    summary = got["summary"]
    assert summary["text"] == OUTLINE["summary"] and summary["topics"][1] == {"time": "00:17", "text": "The budget"}
    send = summary["actionItems"][0]
    assert (send["task"], send["owners"], send["time"], send["quote"]) == ("Send Alan the budget", ["Speaker 2"], "00:24", "I'll send the budget tomorrow morning.")
    assert send["due"].startswith("tomorrow morning (") and send["status"] == "checked against the transcript"
    assert isinstance(send["id"], str) and send["done"] is False and "markedDone" not in send

    text = tool(env, "get_transcript", meeting=SID)
    assert "[00:24] Speaker 2: Sure, I'll send the budget tomorrow morning." in text and text.startswith(f"{OUTLINE['title']} (")
    # In pages, by speaker, and over a stretch.
    first = tool(env, "get_transcript", meeting=SID, max_lines=2)
    assert first.count("\n[") == 2 and first.endswith('more from 00:17: ask again with start="00:17"')
    assert tool(env, "get_transcript", meeting=SID, start="00:17", max_lines=1).split("\n\n", 1)[1].startswith("[00:17] Speaker 1: Fine")
    only = tool(env, "get_transcript", meeting=SID, speaker="speaker 3")
    assert "Speaker 3:" in only and "Speaker 1:" not in only
    assert "[00:43]" in tool(env, "get_transcript", meeting=SID, start=40) and "[00:09]" not in tool(env, "get_transcript", meeting=SID, end="00:05")

    hits = tool(env, "search", query="bigger room")["hits"]
    assert hits and hits[0]["meeting"] == SID and hits[0]["time"] == "00:43" and hits[0]["speaker"] == "Speaker 3"

    items = tool(env, "list_action_items")["actionItems"]
    assert [i["task"] for i in items] == [a["task"] for a in summary["actionItems"] if a["status"].startswith("checked")]
    assert [i["task"] for i in tool(env, "list_action_items", owner="speaker 2")["actionItems"]] == ["Send Alan the budget"]
    assert [i["task"] for i in tool(env, "list_action_items", owner="nobody")["actionItems"]] == ["Find a bigger room"]
    assert tool(env, "list_people")["namesInMeetings"] == [] and tool(env, "list_jobs")["jobs"][0]["step"] == "Writing the summary"


def test_agents_mark_action_items_as_done(meeting):
    env = meeting
    items = tool(env, "list_action_items")["actionItems"]
    assert all(isinstance(i["id"], str) and i["done"] is False and "markedDone" not in i for i in items) and len(items) == 4
    send = items[0]
    marked = tool(env, "mark_action_item", meeting=SID, item=send["id"])
    assert marked["meeting"] == SID and marked["task"] == send["task"] and marked["done"] is True and marked["markedDone"].startswith("20")
    # What is done and what is still to do, across meetings and in the meeting itself; the page has the same.
    assert [i["id"] for i in tool(env, "list_action_items", done=True)["actionItems"]] == [send["id"]]
    assert [i["id"] for i in tool(env, "list_action_items", done=False)["actionItems"]] == [i["id"] for i in items[1:]]
    assert len(tool(env, "list_action_items")["actionItems"]) == len(items)
    assert [a["done"] for a in tool(env, "get_meeting", meeting=SID)["summary"]["actionItems"]][:2] == [True, False]
    assert env.ui("GET", f"/sessions/{SID}").json()["recap"]["actions"][0]["done"]
    # Taken back; and what can't be marked says why.
    assert tool(env, "mark_action_item", meeting=SID, item=send["id"], done=False)["done"] is False
    assert not tool(env, "list_action_items", done=True)["actionItems"]
    assert "no action item 'nope'" in refused(env, "mark_action_item", meeting=SID, item="nope")
    assert refused(env, "mark_action_item", meeting=SID, item=send["id"], done="yes") == "done is true or false"
    assert refused(env, "list_action_items", done="yes") == "done is true or false"


def test_what_agents_can_do(meeting):
    env = meeting
    # Naming a speaker by the name they go by: their lines and their action items follow, as on the page.
    named = tool(env, "name_speaker", meeting=SID, speaker="Speaker 2", name=GRACE)
    assert named == {"meeting": SID, "voice": 1001, "name": GRACE, "remembered": False}
    got = tool(env, "get_meeting", meeting=SID)
    assert got["speakers"][1]["name"] == GRACE and got["speakers"][1]["nameFrom"] == "a person"
    assert got["summary"]["actionItems"][0]["owners"] == [GRACE] and f"[00:24] {GRACE}: Sure" in tool(env, "get_transcript", meeting=SID)
    assert tool(env, "list_action_items", owner="grace")["actionItems"][0]["task"] == "Send Alan the budget"
    assert tool(env, "name_speaker", meeting=SID, speaker=1002, name=ALAN)["voice"] == 1002
    assert "no speaker 'Speaker 9'" in refused(env, "name_speaker", meeting=SID, speaker="Speaker 9", name="Edsger")
    assert {p["name"]: p["meetings"] for p in tool(env, "list_people")["namesInMeetings"]} == {GRACE: 1, ALAN: 1}

    assert tool(env, "rename_meeting", meeting=SID, title="Spring release, the plan")["title"] == "Spring release, the plan"
    # Having the summary written again: a job, after which the meeting has the new one.
    script(env, {**OUTLINE, "summary": "The same meeting, read again."}, DETAIL, named=(GRACE, ALAN))
    queued = tool(env, "summarize", meeting=SID)["queued"]
    assert [q["step"] for q in queued] == ["Writing the summary"]
    env.wait_jobs()
    assert tool(env, "get_meeting", meeting=SID)["summary"]["text"] == "The same meeting, read again."
    assert [q["step"] for q in tool(env, "transcribe", meeting=SID)["queued"]] == ["Transcribing"]
    env.wait_jobs()
    assert "unknown model 'nope'" in refused(env, "transcribe", meeting=SID, model="nope")
    # (No model that tells voices apart is set up here: the reason is the answer.)
    assert "no model that tells voices apart" in refused(env, "tell_voices_apart", meeting=SID)


def test_a_speaker_remembered_by_an_agent_says_whether_a_voiceprint_or_a_sample_was_kept(env):
    from test_people import ADA, HIGH, LOW, recording

    env.token = env.ui("POST", "/agents/token").json()["token"]
    (described,) = [t["description"] for t in rpc(env, "tools/list").json()["result"]["tools"] if t["name"] == "name_speaker"]
    assert "with 5 s or more it is kept as a sample" in described and "that takes 30 s" not in described
    voices = recording(env, "a1b2c3d4e5f6", [(18, LOW), (2, 0), (40, HIGH)])
    # Too little for a voiceprint: kept as a sample, and the answer says so, what there was before kept as it was.
    sample = tool(env, "name_speaker", meeting="a1b2c3d4e5f6", speaker=voices[LOW], name=ADA, remember=True)
    assert sample == {"meeting": "a1b2c3d4e5f6", "voice": voices[LOW], "name": ADA, "remembered": True,
                      "keptAs": "sample", "recognized": False, "voiceSeconds": 18.0, "neededSeconds": 30}
    whole = tool(env, "name_speaker", meeting="a1b2c3d4e5f6", speaker=voices[HIGH], name=GRACE, remember=True)
    assert (whole["remembered"], whole["keptAs"], whole["recognized"], whole["voiceSeconds"]) == (True, "voiceprint", True, 40.0)
    # Without remember, the answer is what it always was.
    assert tool(env, "name_speaker", meeting="a1b2c3d4e5f6", speaker=voices[HIGH], name=GRACE) == {
        "meeting": "a1b2c3d4e5f6", "voice": voices[HIGH], "name": GRACE, "remembered": False}
    # The voice library's people say whether they are recognized, and their samples.
    listed = {p["name"]: p for p in tool(env, "list_people")["voiceLibrary"]}
    assert (listed[ADA]["prints"], listed[ADA]["samples"], listed[ADA]["recognized"]) == (0, 1, False)
    assert (listed[GRACE]["prints"], listed[GRACE]["samples"], listed[GRACE]["recognized"]) == (1, 0, True)
    env.wait_jobs()
