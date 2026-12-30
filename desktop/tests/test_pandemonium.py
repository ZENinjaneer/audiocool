"""The optional speaker-by-speaker engine (Pandemonium), with a stand-in for its worker process."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import wave
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from audiocool_desktop import sessionfmt as fmt
from audiocool_desktop.config import Config
from audiocool_desktop.engines import ModelSpec, Registry, default_specs, pandemonium_spec
from audiocool_desktop.engines import pandemonium
from audiocool_desktop.gpus import Gpu
from audiocool_desktop.engines.pandemonium import LIMITATIONS, MODEL_NAME, PandemoniumEngine, build_lines, write_wav
from audiocool_desktop.library import Library
from conftest import ENGINES_PAGE, Env, aac_bytes, list_items, phone_session, wait_for

FAKE = Path(__file__).parent / "fake_pandemonium.py"
SID = "a1b2c3d4e5f6"
# What the stand-in's meeting comes to: four lines, the second spoken while the first is going on.
LINES = [
    {"s": 400, "e": 2640, "t": "so the kestrel launch moved to friday", "w": [0, 240, 400, 880, 1280, 1600, 1760], "we": [160, 320, 800, 1200, 1520, 1680, 2240]},
    {"s": 1200, "e": 1440, "t": "yeah", "w": [0], "we": [240]},
    {"s": 3440, "e": 4560, "t": "friday works for me", "w": [0, 480, 800, 960], "we": [400, 720, 880, 1120]},
    {"s": 6400, "e": 6640, "t": "good", "w": [0], "we": [240]},
]
TURNS = [[400, 2640, 1000], [1200, 1440, 1001], [3440, 4560, 1001], [6400, 6640, 1000]]


@pytest.fixture
def env(tmp_path, monkeypatch):
    """An app whose models are the two fake ones and Pandemonium, run by the stand-in worker."""
    for name in ("FAKE_PANDEMONIUM", "AUDIOCOOL_PANDEMONIUM_PYTHON"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FAKE_PANDEMONIUM_LOG", str(tmp_path / "worker-runs.txt"))
    e = Env(tmp_path, cuda=True)
    fakes = [ModelSpec(x.id, x.name, f"{x.name} for tests", "cuda", (lambda dev, x=x: x)) for x in e.engines]
    e.app.registry = e.registry = Registry(fakes + [pandemonium_spec(sys.executable, FAKE)], cuda=True)
    # With Pandemonium set up, a recording another model transcribed has it run for its speaker
    # turns by itself. That is switched off here, so that these tests see each model's transcript
    # as that model leaves it; the test of it switches it on.
    e.config.update(autoTellVoices=False)
    yield e
    e.close()


def transcribe(env, model="pandemonium", sid=SID, seconds=8.0):
    if env.app.library.get(sid) is None:
        env.sync_with_audio(sid, seconds=seconds)
    r = env.client.post(f"/api/v1/sessions/{sid}/transcribe", headers=env.auth, json={"model": model})
    assert r.status_code == 202, r.text
    env.wait_jobs()
    return env.app.jobs.for_session(sid)[-1]


def test_another_models_words_get_the_voices_pandemonium_hears_by_themselves(env):
    env.config.update(autoTellVoices=True)
    transcribe(env, "fake-fast")
    assert [(j["kind"], j["model"], j["status"]) for j in env.app.jobs.for_session(SID)] == [("transcribe", "fake-fast", "done"), ("speakers", "pandemonium", "done")]
    detail = env.ui("GET", f"/sessions/{SID}").json()
    rec, info = detail["session"]["recordings"][0], detail["summary"]["recordings"][0]
    # The words are still fake-fast's. Each line goes to the voice that spoke for most of it: the
    # stand-in's first speaker has 2.2 s of the first four seconds, its second 0.6 s of the rest.
    assert [seg["t"] for seg in rec["transcript"]] == ["First half by fake-fast.", "Second half by fake-fast."]
    assert detail["speakers"] == {"r1": [1000, 1001]} and rec["speakersFrom"] == "pandemonium" and detail["voiceNames"] == {"1000": "Speaker 1", "1001": "Speaker 2"}
    assert (info["model"], info["speakersFrom"], info["speakersName"]) == ("fake-fast", "pandemonium", MODEL_NAME)
    assert detail["who"]["tellVoices"] == {"possible": True, "done": True, "automatic": True, "recordings": {"r1": {"possible": True, "done": True, "why": None}}}
    # Its turns are kept beside the transcript (word by word, joined where a voice goes on), not its words.
    kept = sidecar(env)["turns"]["r1"]
    assert (kept["model"], kept["voices"]) == ("pandemonium", 2) and "segments" not in kept and all(len(turn) == 3 for turn in kept["turns"])
    # The phone is told of the transcription alone.
    assert [j["model"] for j in phone_view(env)["jobs"]] == ["fake-fast"]


def phone_view(env, sid=SID):
    return env.client.get(f"/api/v1/sessions/{sid}", headers=env.auth).json()


def sidecar(env, sid=SID):
    return json.loads((env.app.library.get(sid).folder / "audiocool-desktop.json").read_text())


def runs(env):
    """One line for each time the stand-in worker ran: its process id, the seconds of audio it got, and
    the GPU it was given (CUDA_VISIBLE_DEVICES and CUDA_DEVICE_ORDER, "-" where one isn't set)."""
    log = env.tmp / "worker-runs.txt"
    return [line.split() for line in log.read_text().splitlines()] if log.exists() else []


# ---------------------------------------------------------------------------------------------
# Through the job queue


def test_a_meeting_is_transcribed_speaker_by_speaker(env):
    job = transcribe(env)
    assert (job["status"], job["error"], job["device"], job["info"]) == ("done", None, "cuda", None)
    assert [float(run[1]) for run in runs(env)] == [pytest.approx(8.0, abs=0.2)]  # it got the whole recording, once
    body = phone_view(env)
    assert body["transcriptModels"] == {"r1": "pandemonium"}
    rec = body["session"]["recordings"][0]
    # Lowercase and unpunctuated as the model writes it, the hesitation dropped, word timing kept.
    assert rec["transcript"] == LINES and rec["transcriptModel"] == "pandemonium"
    # Who spoke, in the app's own shapes: a turn for every line, and the two voices that said something.
    assert rec["speakers"] == TURNS
    assert body["session"]["voices"] == [{"id": 1000}, {"id": 1001}]
    kept = sidecar(env)["transcripts"]["r1"]
    assert kept["segments"] == LINES and kept["speakers"] == TURNS and kept["voices"] == [{"id": 1000}, {"id": 1001}]
    assert kept["limitations"] == list(LIMITATIONS) and kept["modelName"] == MODEL_NAME
    # The diarizer heard three speakers and fourteen words came back: one said nothing, one word was a hesitation.
    assert kept["engineInfo"] == {"speakersFound": 3, "wordsRecognized": 14, "gpu": "Stand-in GPU", "torch": "0.0",
                                  "peakGpuGb": 1.5, "peakGpuReservedGb": 2.0}
    assert kept["timings"]["load"] == 0.01 and kept["timings"]["diarization"] == 0.02 and kept["timings"]["asr"] == 0.03
    assert kept["speechSeconds"] == pytest.approx(4.7, abs=0.01) and kept["chunks"] == 1
    assert kept["quality"]["detector"]["name"] == "nemotron-3-diarization" and kept["quality"]["warnings"] == []
    folder = env.app.library.get(SID).folder
    assert json.loads((folder / "session.json").read_text())["voices"] == [{"id": 1000}, {"id": 1001}]
    assert "- [00:01] **Speaker 2:** yeah" in (folder / "notes.md").read_text()


def test_speakers_and_limitations_outlive_a_restart_without_the_engine(env):
    transcribe(env)
    env.close()
    env.open()  # as started without pandemoniumPython: the fake models only
    assert [m["id"] for m in env.client.get("/api/v1/ping", headers=env.auth).json()["models"]] == ["fake-best", "fake-fast"]
    detail = env.ui("GET", f"/sessions/{SID}").json()
    assert detail["speakers"] == {"r1": [1000, 1001, 1001, 1000]} and detail["limitations"] == {"r1": list(LIMITATIONS)}
    session = phone_view(env)["session"]
    # Read back from session.json, which already holds them: once each, not twice.
    assert session["recordings"][0]["speakers"] == TURNS and session["voices"] == [{"id": 1000}, {"id": 1001}]


def test_a_recording_where_nobody_speaks(env, monkeypatch):
    monkeypatch.setenv("FAKE_PANDEMONIUM", "silent")
    job = transcribe(env)
    assert (job["status"], job["info"]) == ("done", "No speech was found.")
    kept = sidecar(env)["transcripts"]["r1"]
    assert kept["segments"] == [] and "speakers" not in kept and "voices" not in kept
    session = phone_view(env)["session"]
    assert "voices" not in session and "speakers" not in session["recordings"][0]


def test_the_worker_runs_on_the_gpu_with_the_most_free_memory_and_sees_no_other(env, monkeypatch):
    # This process may use GPUs 4 and 6 (its "cuda:0" and "cuda:1"), and only 6 has the room.
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "4,6")
    now = [[Gpu(4, 0, "GPU-a4", 9_000, 24_564), Gpu(6, 1, "GPU-a6", 20_000, 24_564)]]
    env.app.registry = env.registry = Registry([pandemonium_spec(sys.executable, FAKE)], cuda=True, nvidia_smi=lambda: now[0])
    assert transcribe(env)["status"] == "done"
    # The GPU is chosen each time the worker starts: for the next recording, GPU 4 has the room.
    now[0] = [replace(now[0][0], free_mib=22_000), replace(now[0][1], free_mib=1_000)]
    assert transcribe(env)["status"] == "done"
    assert [run[2:] for run in runs(env)] == [["6", "PCI_BUS_ID"], ["4", "PCI_BUS_ID"]]


def test_too_short_a_recording_is_not_sent_to_the_worker(env):
    result = env.registry.engine("pandemonium").transcribe_array(np.zeros(4000, np.float32))
    assert result.segments == [] and result.line_voices is None and result.duration_ms == 250
    assert runs(env) == []


# ---------------------------------------------------------------------------------------------
# The worker failing


def test_a_worker_that_fails_gives_its_reason_and_is_not_retried_on_the_cpu(env, monkeypatch):
    monkeypatch.setenv("FAKE_PANDEMONIUM", "fail")
    job = transcribe(env)
    assert job["status"] == "error"
    assert job["error"] == (f"{MODEL_NAME} failed: The GPU ran out of memory (2.0 of its 24.0 GB were free). "
                            "Pandemonium takes a whole recording at once: an hour needs about 12 GB, a longer one more.")
    # Other models fall back to the CPU when the GPU runs out of memory. This one can't run there.
    assert len(runs(env)) == 1
    assert phone_view(env)["transcriptModels"] == {} and env.ui("GET", f"/sessions/{SID}").json()["summary"]["lastError"] == job["error"]


@pytest.mark.parametrize("mode, reason", [
    ("crash", "Segmentation fault"),
    ("garbage", "can't be read (a word isn't [text, start, end, speaker])"),
])
def test_a_worker_that_dies_or_writes_nonsense(env, monkeypatch, mode, reason):
    monkeypatch.setenv("FAKE_PANDEMONIUM", mode)
    job = transcribe(env)
    assert job["status"] == "error" and job["error"].startswith(MODEL_NAME) and job["error"].endswith(reason)
    assert phone_view(env)["transcriptModels"] == {}


def test_a_python_that_has_gone_missing(env):
    env.app.registry = env.registry = Registry([pandemonium_spec(env.tmp / "no-such-python", FAKE)], cuda=True)
    job = transcribe(env)
    assert job["status"] == "error" and job["error"].startswith(f"{MODEL_NAME} couldn't start (") and "no-such-python" in job["error"]


def test_cancelling_stops_the_worker(env, monkeypatch):
    monkeypatch.setenv("FAKE_PANDEMONIUM", "slow")
    env.sync_with_audio(seconds=8.0)
    r = env.client.post(f"/api/v1/sessions/{SID}/transcribe", headers=env.auth, json={"model": "pandemonium"})
    job_id = r.json()["jobs"][0]["id"]
    assert wait_for(lambda: runs(env) and env.app.jobs.get(job_id)["phase"] == "Loading Pandemonium")
    pid = int(runs(env)[0][0])
    assert env.ui("DELETE", f"/jobs/{job_id}").status_code == 200
    env.wait_jobs()
    assert env.app.jobs.get(job_id)["error"] == "Cancelled"
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_the_real_worker_in_the_wrong_environment_says_what_is_wrong(tmp_path, monkeypatch):
    """The desktop's own Python has no NeMo, and here no model files and no network to get them."""
    monkeypatch.setenv("HF_HOME", str(tmp_path / "hf"))
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    engine = PandemoniumEngine(sys.executable)
    with pytest.raises(RuntimeError) as failure:
        engine.transcribe_array(np.zeros(16000, np.float32))
    message = str(failure.value)
    assert message.startswith(f"{MODEL_NAME} failed: ")
    assert "needs an NVIDIA GPU" in message or "Couldn't download cp_wer=0.1597-epoch=16.ckpt from BUT-FIT/Pandemonium" in message


# ---------------------------------------------------------------------------------------------
# Only when it is set up


def test_the_engine_is_on_offer_only_when_its_python_is_there(tmp_path):
    three = ["qwen3-asr-1.7b", "parakeet-tdt-0.6b-v3", "parakeet-tdt-0.6b-v3-cpu"]
    assert [s.id for s in default_specs()] == three
    assert [s.id for s in default_specs(pandemonium_python=str(tmp_path / "venv" / "bin" / "python"))] == three
    specs = default_specs(pandemonium_python=sys.executable)
    assert [s.id for s in specs] == three + ["pandemonium"]
    assert specs[-1].limitations == LIMITATIONS and specs[-1].gpu_only and not any(s.limitations or s.gpu_only for s in specs[:3])
    # It is never the default by itself, with a GPU or without, and never said to run on the CPU.
    assert Registry(specs, cuda=True).default_id == "qwen3-asr-1.7b" and Registry(specs, cuda=False).default_id == "parakeet-tdt-0.6b-v3-cpu"
    assert [m["device"] for m in Registry(specs, cuda=False).describe()] == ["cpu", "cpu", "cpu", "cuda"]
    engine = specs[-1].factory("cuda")
    assert (engine.python, engine.worker, engine.loaded) == (sys.executable, pandemonium.WORKER, False)
    assert pandemonium.WORKER.is_file()


def test_its_python_comes_from_the_settings_file_or_the_environment(tmp_path, monkeypatch):
    monkeypatch.delenv("AUDIOCOOL_PANDEMONIUM_PYTHON", raising=False)
    assert Config(tmp_path / "plain").pandemonium_python is None
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.json").write_text(json.dumps({"pandemoniumPython": " ~/pandemonium/venv/bin/python "}))
    assert Config(home).pandemonium_python == os.path.expanduser("~/pandemonium/venv/bin/python")
    monkeypatch.setenv("AUDIOCOOL_PANDEMONIUM_PYTHON", "/opt/other/bin/python")
    assert Config(home).pandemonium_python == "/opt/other/bin/python"


def test_the_phone_and_the_web_ui_see_the_model_and_its_limitations(env):
    models = env.client.get("/api/v1/ping", headers=env.auth).json()["models"]
    assert models[-1] == {"id": "pandemonium", "name": MODEL_NAME, "default": False}
    info = {m["id"]: m for m in env.ui("GET", "/info").json()["models"]}
    assert info["pandemonium"]["limitations"] == list(LIMITATIONS) and info["pandemonium"]["loaded"] is False
    assert info["fake-best"]["limitations"] == []
    assert env.ui("PUT", "/settings", json={"defaultModel": "pandemonium"}).json()["defaultModel"] == "pandemonium"


def test_the_engines_page_gives_the_same_limitations():
    # docs/desktop/engines.md, "Pandemonium's limitations": each word for word, an item of its own.
    items = list_items(ENGINES_PAGE)
    for line in LIMITATIONS:
        assert " ".join(line.split()) in items, line


# ---------------------------------------------------------------------------------------------
# Speakers and voices in the library


def test_voices_and_turns_are_merged_stripped_and_survive_the_phone(env):
    # Before the desktop adds anything, what the phone says about voices passes through untouched.
    phone = phone_session(recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": 1790000000000, "durationMs": 8000,
                                       "transcript": [{"s": 0, "e": 900, "t": "Phone words."}], "speakers": [[0, 8000, 0]]}])
    phone["voices"] = [{"id": 0, "name": "Ada Lovelace"}, {"id": 1}]
    data = aac_bytes(env.tmp, 8.0)
    assert env.put_session(phone, {"recording-1.m4a": len(data)}).json() == {"needed": ["recording-1.m4a"]}
    assert env.upload(SID, "recording-1.m4a", data).status_code == 204
    session = phone_view(env)["session"]
    assert session["voices"] == phone["voices"] and session["recordings"][0]["speakers"] == [[0, 8000, 0]]

    transcribe(env)
    session = phone_view(env)["session"]
    assert session["voices"] == [{"id": 0, "name": "Ada Lovelace"}, {"id": 1}, {"id": 1000}, {"id": 1001}]
    assert session["recordings"][0]["speakers"] == TURNS
    # The phone sends its session again, knowing nothing of the desktop's voices: they are still there.
    assert env.put_session(dict(phone, updatedAt=1790000009999), {"recording-1.m4a": len(data)}).json() == {"needed": []}
    session = phone_view(env)["session"]
    assert session["updatedAt"] == 1790000009999
    assert session["voices"] == [{"id": 0, "name": "Ada Lovelace"}, {"id": 1}, {"id": 1000}, {"id": 1001}]
    assert session["recordings"][0]["speakers"] == TURNS and session["recordings"][0]["transcript"] == LINES
    # Numbered after the phone's own, as the app would number them.
    assert env.ui("GET", f"/sessions/{SID}").json()["voiceNames"] == {"0": "Ada Lovelace", "1": "Speaker 2", "1000": "Speaker 3", "1001": "Speaker 4"}

    # The phone's own part of the session has none of it.
    base = Library._base(env.app.library.get(SID))
    assert base["voices"] == phone["voices"]
    assert not {"speakers", "transcript", "transcriptModel"} & set(base["recordings"][0])

    # A model that doesn't tell speakers apart takes over: the desktop's voices and turns go.
    transcribe(env, "fake-fast")
    session = phone_view(env)["session"]
    assert session["voices"] == phone["voices"] and "speakers" not in session["recordings"][0]
    assert not {"speakers", "voices"} & set(sidecar(env)["transcripts"]["r1"])
    # At its next sync the phone's own turns are back, and now label the desktop's lines.
    env.put_session(phone, {"recording-1.m4a": len(data)})
    detail = env.ui("GET", f"/sessions/{SID}").json()
    assert detail["session"]["recordings"][0]["speakers"] == [[0, 8000, 0]] and detail["speakers"] == {"r1": [0, 0]}
    assert "- [00:00] **Ada Lovelace:** First half by fake-fast." in env.ui("GET", f"/sessions/{SID}/export.md").text


def test_a_name_the_phone_gives_one_of_the_desktops_voices_is_kept(env):
    """The phone can come to know the desktop's voices, from a library folder used as its backup."""
    transcribe(env)
    data = aac_bytes(env.tmp, 8.0)
    phone = phone_session(recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": 1790000000000, "durationMs": 8000, "speakers": TURNS}])
    phone["voices"] = [{"id": 1000, "name": "Ada Lovelace"}, {"id": 1001}, {"id": [7]}]
    assert env.put_session(phone, {"recording-1.m4a": len(data)}).status_code == 200
    named = [{"id": [7]}, {"id": 1000, "name": "Ada Lovelace"}, {"id": 1001}]
    assert phone_view(env)["session"]["voices"] == named
    assert env.ui("GET", f"/sessions/{SID}").json()["voiceNames"] == {"1000": "Ada Lovelace", "1001": "Speaker 2"}
    assert "- [00:00] **Ada Lovelace:** so the kestrel" in env.ui("GET", f"/sessions/{SID}/export.md").text
    # It outlives the desktop writing the session again, and reading it back from disk.
    env.ui("PATCH", f"/sessions/{SID}", json={"title": "Planning"})
    env.close()
    env.open()
    assert phone_view(env)["session"]["voices"] == named
    # The name is the phone's, so it stays in the phone's part; the voices as such are the desktop's.
    assert Library._base(env.app.library.get(SID))["voices"] == [{"id": [7]}, {"id": 1000, "name": "Ada Lovelace"}]


def test_a_session_with_only_desktop_voices_has_none_left_once_they_go(env):
    transcribe(env)
    base = Library._base(env.app.library.get(SID))
    assert "voices" not in base and "speakers" not in base["recordings"][0]
    transcribe(env, "fake-best")
    session = phone_view(env)["session"]
    assert "voices" not in session and "speakers" not in session["recordings"][0]
    assert env.ui("GET", f"/sessions/{SID}").json()["speakers"] == {}


def test_voices_of_a_second_recording_and_of_a_second_run(env):
    data = aac_bytes(env.tmp, 8.0)
    recordings = [{"id": f"r{n}", "file": f"recording-{n}.m4a", "createdAt": 1790000000000 + n, "durationMs": 8000} for n in (1, 2)]
    phone = phone_session(recordings=recordings, notes=[])
    phone["voices"] = [{"id": 1000, "name": "Ada Lovelace"}]  # a voice of the phone's own, where the desktop's would start
    env.put_session(phone, {"recording-1.m4a": len(data), "recording-2.m4a": len(data)})
    for n in (1, 2):
        assert env.upload(SID, f"recording-{n}.m4a", data).status_code == 204
    transcribe(env)
    session = phone_view(env)["session"]
    # Nothing says the second recording's speakers are the first's, so they are new voices.
    assert session["voices"] == [{"id": 1000, "name": "Ada Lovelace"}, {"id": 1001}, {"id": 1002}, {"id": 1003}, {"id": 1004}]
    assert [turn[2] for turn in session["recordings"][0]["speakers"]] == [1001, 1002, 1002, 1001]
    assert [turn[2] for turn in session["recordings"][1]["speakers"]] == [1003, 1004, 1004, 1003]
    assert "- [#2 00:00] **Speaker 4:** so the kestrel" in env.ui("GET", f"/sessions/{SID}/export.md").text
    # Transcribing the first one again gives its voices the ids they had, clear of everyone else's.
    env.client.post(f"/api/v1/sessions/{SID}/transcribe", headers=env.auth, json={"model": "pandemonium", "recordingIds": ["r1"]})
    env.wait_jobs()
    assert phone_view(env)["session"] == session


def test_a_damaged_record_of_who_spoke_is_not_used(env):
    transcribe(env)
    folder = env.app.library.get(SID).folder
    for damage in ({"voices": [{"id": 1000}]}, {"speakers": [[400, 2640, "1000"]]}, {"voices": [{"id": 1000}, {"id": "1001"}]}, {"voices": None}):
        kept = sidecar(env)
        kept["transcripts"]["r1"].update(speakers=TURNS, voices=[{"id": 1000}, {"id": 1001}])
        kept["transcripts"]["r1"].update(damage)
        (folder / "audiocool-desktop.json").write_text(json.dumps(kept))
        env.app.library.refresh(force=True)
        entry = env.app.library.get(SID)
        assert not {"speakers", "voices"} & set(entry.sidecar["transcripts"]["r1"]), damage
        assert entry.session["recordings"][0]["transcript"] == LINES  # the words are still good
        # What session.json already held is now the phone's to keep or replace, like any other field.
        assert Library._base(entry)["voices"] == [{"id": 1000}, {"id": 1001}]


def test_what_the_phone_sends_about_voices_need_not_make_sense(env):
    s = phone_session()
    s["voices"] = "everyone"
    s["recordings"][0].update(transcript=[{"s": 0, "e": 900, "t": "Phone words."}], speakers=[[0, 900], "x", [0, 900, 7], [0, 900, True]])
    assert env.put_session(s).status_code == 200
    assert "- [00:00] Phone words." in env.ui("GET", f"/sessions/{SID}/export.md").text
    assert env.ui("GET", f"/sessions/{SID}/export.srt").text.endswith("\nPhone words.\n")
    detail = env.ui("GET", f"/sessions/{SID}").json()
    assert detail["speakers"] == {"r1": [7]} and detail["voiceNames"] == {}
    assert phone_view(env)["session"]["voices"] == "everyone"  # kept as sent, like any field the desktop doesn't own


# ---------------------------------------------------------------------------------------------
# Showing who spoke: the web UI's API and the exports


def test_the_web_ui_gets_who_spoke_each_line_and_the_limitations(env):
    transcribe(env)
    detail = env.ui("GET", f"/sessions/{SID}").json()
    assert detail["speakers"] == {"r1": [1000, 1001, 1001, 1000]}
    assert detail["voiceNames"] == {"1000": "Speaker 1", "1001": "Speaker 2"}
    assert detail["limitations"] == {"r1": list(LIMITATIONS)}
    rec = detail["summary"]["recordings"][0]
    assert (rec["transcriptSource"], rec["model"], rec["modelName"], rec["segments"]) == ("desktop", "pandemonium", MODEL_NAME, 4)
    # Correcting a line doesn't lose who said it.
    r = env.ui("PATCH", f"/sessions/{SID}/recordings/r1/transcript/1", json={"text": "Yeah.", "s": 1200})
    assert r.status_code == 200
    detail = env.ui("GET", f"/sessions/{SID}").json()
    assert detail["speakers"] == {"r1": [1000, 1001, 1001, 1000]} and detail["session"]["recordings"][0]["transcript"][1]["t"] == "Yeah."
    # Other models' transcripts have neither.
    transcribe(env, "fake-best")
    detail = env.ui("GET", f"/sessions/{SID}").json()
    assert detail["speakers"] == {} and detail["limitations"] == {} and detail["voiceNames"] == {}


def test_exports_say_who_spoke_and_start_with_the_limitations(env):
    transcribe(env)
    quoted = "\n".join(f"> - {line}" for line in LIMITATIONS)
    md = env.ui("GET", f"/sessions/{SID}/export.md").text
    assert md.endswith(f"""## Transcript

_Transcribed with {MODEL_NAME}._

> **Limitations of {MODEL_NAME}**
{quoted}

- [00:00] **Speaker 1:** so the kestrel launch moved to friday
- [00:01] **Speaker 2:** yeah
- [00:03] friday works for me
- [00:06] **Speaker 1:** good
""")
    assert md == (env.app.library.get(SID).folder / "notes.md").read_text()
    listed = "\n".join(f"- {line}" for line in LIMITATIONS)
    txt = env.ui("GET", f"/sessions/{SID}/export.txt").text
    assert txt.endswith(f"""TRANSCRIPT

(Transcribed with {MODEL_NAME})

Limitations of {MODEL_NAME}:
{listed}

[00:00] Speaker 1: so the kestrel launch moved to friday
[00:01] Speaker 2: yeah
[00:03] friday works for me
[00:06] Speaker 1: good
""")
    assert env.ui("GET", f"/sessions/{SID}/export.srt").text == """1
00:00:00,400 --> 00:00:02,640
Speaker 1: so the kestrel launch moved to friday

2
00:00:01,200 --> 00:00:01,440
Speaker 2: yeah

3
00:00:03,440 --> 00:00:04,560
Speaker 2: friday works for me

4
00:00:06,400 --> 00:00:06,640
Speaker 1: good
"""
    # A transcript by another model says nothing of limitations or speakers.
    transcribe(env, "fake-fast")
    md = env.ui("GET", f"/sessions/{SID}/export.md").text
    assert "Limitations" not in md and "Speaker" not in md and "- [00:00] First half by fake-fast." in md


# ---------------------------------------------------------------------------------------------
# The pieces


def test_lines_are_one_speaker_each_in_the_order_they_start():
    words = [
        ("alpha", 0.0, 0.4, 3), ("beta", 0.5, 0.9, 3), ("gamma", 3.0, 3.4, 3),  # a pause of over 1.5 s: a new line
        ("delta", 0.0, 0.9, 0),  # starts and ends with "alpha beta": the speaker the diarizer found first goes first
        ("mm", 1.0, 1.2, 5),  # only a hesitation: no line, and so no voice
        ("epsilon", 0.2, 0.3, 7), ("zeta", 0.6, 0.7, 7),  # spoken while the others talk: after them, by its start
        ("stretched", 10.0, 75.52, 7),  # two fragments the model joined into a word of over a minute: cut to 2 s
    ]
    lines, voices = build_lines(words)
    assert [(line["s"], line["e"], line["t"]) for line in lines] == [
        (0, 900, "delta"), (0, 900, "alpha beta"), (200, 700, "epsilon zeta"), (3000, 3400, "gamma"), (10000, 12000, "stretched")]
    assert voices == [0, 1, 2, 1, 2]  # numbered as they are first heard, whatever the diarizer called them
    assert lines[1]["w"] == [0, 500] and lines[1]["we"] == [400, 900]
    assert build_lines([]) == ([], [])


def test_who_spoke_a_line_when_turns_do_not_follow_the_lines():
    """The app's own turns follow the audio: a line goes to the voice speaking most of it."""
    rec = {"transcript": [{"s": 0, "e": 1000, "t": "a"}, {"s": 1000, "e": 3000, "t": "b"}, {"s": 5000, "e": 6000, "t": "c"},
                          {"s": 7000, "e": 7000, "t": "d"}, {"s": 8000, "e": 9000, "t": "e"}],
           "speakers": [[900, 2500, 2], [0, 950, 1], [2000, 3000, 3], [8000, 9500, 4], [7500, 9000, 5], "junk", [1, 2, 3, 4]]}
    assert fmt.speaker_turns(rec) == [(900, 2500, 2), (0, 950, 1), (2000, 3000, 3), (8000, 9500, 4), (7500, 9000, 5)]
    # 1 speaks 950 ms of the first line; 2 most of the second; nobody the third; the fourth has no
    # length; 4 and 5 both speak all of the last, and the turn stored first wins, as in the app.
    assert fmt.line_voices(rec) == [1, 2, None, None, 4]
    session = {"voices": [{"id": 5, "name": " Ada Lovelace "}, {"id": 2}, {"id": 1, "name": ""}, {"id": 2, "name": "twice"}, {"id": -1}, {"id": True}, 7]}
    assert fmt.voices(session) == [{"id": 5, "name": "Ada Lovelace"}, {"id": 2}, {"id": 1}]
    assert fmt.voice_names(session) == {1: "Speaker 1", 2: "Speaker 2", 5: "Ada Lovelace"}
    assert fmt.line_speakers(session, rec) == ["Speaker 1", "Speaker 2", None, None, None]
    assert fmt.line_voices({"transcript": rec["transcript"]}) == [None] * 5


def test_set_transcript_checks_who_spoke(env):
    env.sync_with_audio()
    lib = env.app.library
    for wrong in ([0], [0, "1"], [0, -1], [0, True], "01"):
        with pytest.raises(fmt.BadInput):
            lib.set_transcript(SID, "r1", LINES[:2], model="m", model_name="M", line_voices=wrong)
    # Turns and voices are made from line_voices only, whatever else a caller passes.
    lib.set_transcript(SID, "r1", LINES[:2], model="m", model_name="M", line_voices=[4, 4], speakers="x", voices="y")
    kept = lib.get(SID).sidecar["transcripts"]["r1"]
    assert kept["speakers"] == [[400, 2640, 1000], [1200, 1440, 1000]] and kept["voices"] == [{"id": 1000}]


def test_the_wav_the_engine_writes_is_what_the_worker_reads(tmp_path):
    spec = importlib.util.spec_from_file_location("pandemonium_worker", pandemonium.WORKER)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)  # importing it loads no model and takes over no output
    samples = (np.random.default_rng(0).standard_normal(16000) * 1e-3).astype(np.float32)
    write_wav(tmp_path / "float.wav", samples)
    assert np.array_equal(worker.read_wav(str(tmp_path / "float.wav")), samples)
    with wave.open(str(tmp_path / "pcm.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((samples * 100 * 32767).astype("<i2").tobytes())
    assert np.allclose(worker.read_wav(str(tmp_path / "pcm.wav")), samples * 100, atol=1e-4)
    with wave.open(str(tmp_path / "cd.wav"), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\0" * 400)
    with pytest.raises(worker.Problem, match="must be 16 kHz mono"):
        worker.read_wav(str(tmp_path / "cd.wav"))
    (tmp_path / "text.wav").write_text("not audio at all")
    with pytest.raises(worker.Problem, match="is not a wav file"):
        worker.read_wav(str(tmp_path / "text.wav"))
    # The pinned files: a full commit hash and a SHA-256 for each.
    assert all(len(revision) == 40 and len(digest) == 64 and size > 0 for _, revision, _, size, digest in worker.FILES.values())
    assert (worker.VERSION, worker.MIN_SECONDS) == (pandemonium.RESULT_VERSION, pandemonium.MIN_SECONDS)
