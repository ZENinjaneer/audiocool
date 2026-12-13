"""Only the models that are there to run are offered (models_cache.Installed, Registry.offered):
on a models volume, those its manifest lists; on a server with a cache of its own, those in it,
and its default model, which it fetches as it starts; a model that runs in an environment of its
own wherever that is set up. Whatever is offered is what /api/v1/ping, the web UI's pickers and
its Settings list. The models are stand-ins; nothing is downloaded."""

from __future__ import annotations

import dataclasses
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import Env

from audiocool_desktop import models_cache
from audiocool_desktop.app import PersonRegistry
from audiocool_desktop.engines import ModelSpec, Registry
from audiocool_desktop.engines.fake import EnergyDetector, FakeEngine
from audiocool_desktop.engines.live import default_live

#: The stand-ins: two speech models on the GPU, one on the CPU (of the second one's files, as the
#: CPU Parakeet is of Parakeet's), and one that tells speakers apart in an environment of its own,
#: which loads its models itself (no repos, as Pandemonium).
BEST, FAST, TELLER = ("acme/best", "acme/best-aligner"), ("acme/fast",), ()


def specs() -> list[ModelSpec]:
    engines = {mid: FakeEngine(mid, mid.title()) for mid in ("best", "fast", "fast-cpu", "teller")}

    def spec(mid: str, device: str, repos: tuple, speakers: bool = False) -> ModelSpec:
        return ModelSpec(mid, mid.title(), f"{mid} for tests", device, lambda dev, e=engines[mid]: e, repos=repos, speakers=speakers)

    return [spec("best", "cuda", BEST), spec("fast", "cuda", FAST), spec("fast-cpu", "cpu", FAST), spec("teller", "cuda", TELLER, True)]


def volume(tmp_path: Path, speech: tuple = (), parts: dict | None = None) -> Path:
    """A models volume as model_volume.py leaves it: its Hugging Face cache, and its manifest."""
    root = tmp_path / "models"
    (root / "huggingface" / "hub").mkdir(parents=True)
    (root / "audiocool-models.json").write_text(json.dumps({
        "format": 1, "parts": parts or {},
        "speech": {repo: {"revision": "a" * 40, "at": "2026-12-13T00:00:00Z", "bytes": 1, "files": {}} for repo in speech}}))
    return root


def cache(monkeypatch, *ready: str) -> None:
    """A server's own cache that holds these repositories, and none other."""
    monkeypatch.setattr(models_cache, "status", lambda repos: "ready" if all(r in ready for r in repos) else "missing")


def test_a_models_volume_is_known_by_its_manifest_beside_hf_home(tmp_path):
    assert models_cache.volume(tmp_path / "models" / "huggingface") is None
    root = volume(tmp_path, speech=FAST, parts={"voiceprint": {"repos": {"acme/voices": "b" * 40}}, "summaries": {"repos": {}}})
    assert models_cache.volume(root / "huggingface") == root
    assert models_cache.volume(root / "hf") is None  # not where model_volume puts a volume's cache
    # Its speech models: a part's repositories are at the revisions the server pins, for what
    # loads them there, not at "main", where a model loaded by its name looks.
    assert models_cache.volume_repos(root) == {"acme/fast"}
    (root / "audiocool-models.json").write_text("not json")
    assert models_cache.volume_repos(root) == set()


def test_a_parts_copy_of_a_models_repository_doesnt_make_that_model_there(tmp_path):
    # (Review, wave 6: on a volume whose speech models were Qwen3-ASR without its aligner, the
    # hybrid part's copy of the aligner made Qwen3-ASR offered, and the default, though it loads
    # the aligner by its name, at "main", which the part's copy, fetched at its commit, hasn't.)
    from huggingface_hub import try_to_load_from_cache

    from audiocool_desktop import model_volume
    from audiocool_desktop.engines import default_specs

    asr, aligner = default_specs()[0].repos
    hybrid = model_volume.parts()["hybrid"]
    pinned = {r.repo: r.revision for r in hybrid.repos}
    assert aligner in pinned
    root = volume(tmp_path, speech=(asr,), parts={"hybrid": {"repos": pinned}})
    hub = root / "huggingface" / "hub"

    def snapshot(repo: str, revision: str, main: bool) -> None:
        folder = hub / ("models--" + repo.replace("/", "--"))
        (folder / "snapshots" / revision).mkdir(parents=True, exist_ok=True)
        (folder / "snapshots" / revision / "config.json").write_text("{}")
        if main:  # as model_volume.fetch_speech leaves a speech model
            (folder / "refs").mkdir(exist_ok=True)
            (folder / "refs" / "main").write_text(revision)

    for repo in hybrid.repos:  # as fetch_pinned leaves a part's: at its commit, no "main"
        snapshot(repo.repo, repo.revision, main=False)
    snapshot(asr, "b" * 40, main=True)
    assert try_to_load_from_cache(aligner, "config.json", cache_dir=hub) is None  # by its name: not there
    assert try_to_load_from_cache(aligner, "config.json", cache_dir=hub, revision=pinned[aligner])  # at its commit
    assert "qwen3-asr-1.7b" not in Registry(default_specs(), cuda=True, there=models_cache.Installed(root)).offered
    # With the aligner a speech model of its own too, as Qwen3-ASR wants it, Qwen3-ASR is there.
    root = volume(tmp_path / "with-aligner", speech=(asr, aligner), parts={"hybrid": {"repos": pinned}})
    assert Registry(default_specs(), cuda=True, there=models_cache.Installed(root)).offered[0] == "qwen3-asr-1.7b"


def test_on_a_volume_only_what_it_holds_is_offered(tmp_path, monkeypatch):
    # (The kind clusters: Parakeet was offered beside Qwen3-ASR, though only Qwen3-ASR was on the volume.)
    cache(monkeypatch, *BEST, *FAST)  # the files the server's cache would find don't matter on a volume
    there = models_cache.Installed(volume(tmp_path, speech=FAST))
    assert not there.fetches
    registry = Registry(specs(), cuda=True, there=there)
    assert registry.offered == ["fast", "fast-cpu", "teller"]
    assert [m["id"] for m in registry.models()] == [m["id"] for m in registry.describe()] == ["fast", "fast-cpu", "teller"]
    assert registry.default_id == "fast" and registry.models()[0]["default"] is True
    assert registry.speaker_model == "teller"
    # Chosen in the settings before it went: the default is one that is there.
    registry.preferred_default = "best"
    assert registry.default_id == "fast" and "best" not in registry.offered
    # Without a GPU, the CPU's.
    assert Registry(specs(), cuda=False, there=there).default_id == "fast-cpu"
    # A model needs every repository it loads: Qwen3-ASR without its aligner isn't there.
    half = models_cache.Installed(volume(tmp_path / "half", speech=BEST[:1]))
    assert "best" not in Registry(specs(), cuda=True, there=half).offered
    # A job may still name one that isn't offered: it is known (and refused, or fails, as before).
    assert registry.get("best") is not None


def test_a_volume_with_only_a_speaker_model_has_it_as_its_default(tmp_path):
    there = models_cache.Installed(volume(tmp_path))
    registry = Registry(specs(), cuda=True, there=there)
    assert registry.offered == ["teller"] and registry.default_id == "teller"


def test_a_server_with_a_cache_of_its_own_offers_what_it_holds_and_its_default(monkeypatch):
    there = models_cache.Installed(None, offline=False)
    assert there.fetches
    # A fresh install: nothing downloaded yet. Its default is offered, as it fetches it as it starts.
    cache(monkeypatch)
    registry = Registry(specs(), cuda=True, there=there)
    assert registry.default_id == "best" and registry.offered == ["best", "teller"]
    assert Registry(specs(), cuda=False, there=there).offered == ["fast-cpu", "teller"]
    # What its cache holds is offered too, whoever downloaded it.
    cache(monkeypatch, *FAST)
    assert registry.offered == ["best", "fast", "fast-cpu", "teller"]
    # The default chosen in the settings is the one it fetches: the other isn't offered.
    registry.preferred_default = "fast"
    assert registry.default_id == "fast" and registry.offered == ["fast", "fast-cpu", "teller"]


def test_an_offline_server_offers_only_what_its_cache_holds(monkeypatch):
    cache(monkeypatch, *FAST)
    registry = Registry(specs(), cuda=True, there=models_cache.Installed(None, offline=True))
    assert not registry.fetches
    assert registry.offered == ["fast", "fast-cpu", "teller"] and registry.default_id == "fast"


def test_without_a_check_every_model_is_offered_as_before():
    registry = Registry(specs(), cuda=True)
    assert registry.offered == ["best", "fast", "fast-cpu", "teller"] and registry.default_id == "best"


def test_a_persons_own_default_is_one_that_is_there(tmp_path, monkeypatch):
    person = SimpleNamespace(default_model="best")
    on_volume = Registry(specs(), cuda=True, there=models_cache.Installed(volume(tmp_path, speech=FAST)))
    mine = PersonRegistry(on_volume, person)
    assert mine.default_id == "fast" and [m["id"] for m in mine.models() if m["default"]] == ["fast"]
    # Where the server fetches models, their own default stands (a job of theirs fetches it, if
    # they may have it fetched: App.may_load), and is offered to them.
    cache(monkeypatch, *FAST)
    fetching = PersonRegistry(Registry(specs(), cuda=True, there=models_cache.Installed(None, offline=False)),
                              SimpleNamespace(default_model="best"))
    assert fetching.default_id == "best" and [(m["id"], m["default"]) for m in fetching.describe()][0] == ("best", True)
    assert fetching.offered == ["best", "fast", "fast-cpu", "teller"]


def test_live_text_never_comes_from_a_model_that_isnt_there(tmp_path):
    # Without a GPU, live text is the CPU's model: not one that isn't on the volume.
    there = models_cache.Installed(volume(tmp_path, speech=BEST))
    live = default_live(Registry(specs(), cuda=False, there=there), wanted=lambda: "fast", detector=EnergyDetector)
    assert live.choice() == "best"


@pytest.fixture
def offered_env(tmp_path):
    """The web UI's and the phone's server, with stand-in models of which a volume holds one."""
    env = Env(tmp_path, engines=[FakeEngine("fake-best", "Fake best"), FakeEngine("fake-fast", "Fake fast")])
    for mid, repos in (("fake-best", BEST), ("fake-fast", FAST)):
        env.registry.specs[mid] = dataclasses.replace(env.registry.specs[mid], repos=repos)
    env.registry.there = models_cache.Installed(volume(tmp_path, speech=FAST))
    yield env
    env.close()


def test_the_server_lists_only_the_models_there_to_run(offered_env):
    env = offered_env
    info = env.ui("GET", "/info").json()
    assert [m["id"] for m in info["models"]] == ["fake-fast"] and info["defaultModel"] == "fake-fast"
    ping = env.client.get("/api/v1/ping", headers=env.auth).json()
    assert ping["models"] == [{"id": "fake-fast", "name": "Fake fast", "default": True}]
    settings = env.ui("GET", "/settings").json()
    assert settings["defaultModel"] == "fake-fast" and settings["liveModels"] == ["fake-fast"]
    assert env.ui("PUT", "/settings", json={"liveModel": "fake-best"}).status_code == 400


def test_a_model_that_isnt_there_is_refused_where_none_is_downloaded(offered_env):
    env = offered_env
    env.sync_with_audio()
    sid, transcribe = "a1b2c3d4e5f6", "/api/v1/sessions/a1b2c3d4e5f6/transcribe"
    # Named by the phone (or the web UI, or an agent's tool): refused, with what to do instead.
    r = env.client.post(transcribe, headers=env.auth, json={"model": "fake-best"})
    assert r.status_code == 400 and r.json()["error"] == \
        "Fake best isn't on this server, which downloads no model: see /api/v1/ping for the ones it has"
    r = env.client.post(transcribe, headers=env.auth, json={})
    assert r.status_code == 202 and r.json()["jobs"][0]["model"] == "fake-fast"
    env.wait_jobs()
    # Chosen as the default in Settings: refused the same way. Saved as the default before it was
    # taken off the volume: the server's own default takes its place (as a person's does).
    assert env.ui("PUT", "/settings", json={"defaultModel": "fake-best"}).status_code == 400
    env.registry.preferred_default = "fake-best"
    assert env.ui("GET", "/info").json()["defaultModel"] == "fake-fast"
    # A job queued for it before it was taken off says why it can't run.
    job = env.app.jobs.submit(sid, "r1", "fake-best")
    env.wait_jobs()
    done = env.app.jobs.get(job["id"])
    assert done["status"] == "error" and done["error"] == "Fake best isn't on this server, which downloads no model"


def test_with_no_model_there_a_transcription_is_refused_named_or_not(tmp_path):
    # (The review of wave 6: on a volume filled without a speech model, models.allowNoSpeech, the
    # default is one that isn't there. Named, the phone's request was refused; without a model, it
    # was queued, and the job failed.)
    env = Env(tmp_path, engines=[FakeEngine("fake-best", "Fake best"), FakeEngine("fake-fast", "Fake fast")])
    try:
        for mid, repos in (("fake-best", BEST), ("fake-fast", FAST)):
            env.registry.specs[mid] = dataclasses.replace(env.registry.specs[mid], repos=repos)
        env.registry.there = models_cache.Installed(volume(tmp_path))
        env.sync_with_audio()
        info = env.ui("GET", "/info").json()
        assert info["models"] == [] and env.client.get("/api/v1/ping", headers=env.auth).json()["models"] == []
        refused = (f"{env.registry.name_of(info['defaultModel'])} isn't on this server, which downloads no model: "
                   "see /api/v1/ping for the ones it has")
        transcribe = "/api/v1/sessions/a1b2c3d4e5f6/transcribe"
        for asked in ({"model": info["defaultModel"]}, {}, None):
            r = env.client.post(transcribe, headers=env.auth, json=asked)
            assert r.status_code == 400 and r.json()["error"] == refused, asked
        r = env.ui("POST", "/sessions/a1b2c3d4e5f6/transcribe", json={})
        assert r.status_code == 400 and r.json()["error"] == refused
        assert env.app.jobs.all() == []
    finally:
        env.close()


def test_a_model_that_isnt_offered_is_fetched_when_named_where_models_are_downloaded(tmp_path, monkeypatch):
    env = Env(tmp_path, engines=[FakeEngine("fake-best", "Fake best"), FakeEngine("fake-fast", "Fake fast")])
    try:
        for mid, repos in (("fake-best", BEST), ("fake-fast", FAST)):
            env.registry.specs[mid] = dataclasses.replace(env.registry.specs[mid], repos=repos)
        env.registry.preferred_default = "fake-fast"
        env.registry.there = models_cache.Installed(None, offline=False)
        cache(monkeypatch, *FAST)
        assert [m["id"] for m in env.ui("GET", "/info").json()["models"]] == ["fake-fast"]
        env.sync_with_audio()
        # As before: the single-user server downloads it for the job (here, a stand-in has it).
        r = env.client.post("/api/v1/sessions/a1b2c3d4e5f6/transcribe", headers=env.auth, json={"model": "fake-best"})
        assert r.status_code == 202 and r.json()["jobs"][0]["model"] == "fake-best"
        env.wait_jobs()
        assert env.app.jobs.get(r.json()["jobs"][0]["id"])["status"] == "done"
    finally:
        env.close()


def test_the_server_is_given_the_check_as_it_starts(tmp_path, monkeypatch):
    from audiocool_desktop import __main__, app as app_module

    made = []

    class Stop(Exception):
        pass

    def app(config, registry, **kwargs):
        made.append(registry)
        raise Stop()

    monkeypatch.setattr(app_module, "App", app)
    with pytest.raises(Stop):
        __main__.main(["--home", str(tmp_path / "home"), "--port", "0", "--no-prefetch"])
    assert isinstance(made[0].there, models_cache.Installed)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node to run the page's script")
def test_settings_keeps_the_saved_default_where_there_is_no_model_to_pick():
    # (The review of wave 6: with no model on the server the Settings page's picker has nothing in
    # it, and saving any other setting sent an empty default model, which the server refuses.) The
    # page's own function, taken out of its script and run in Node (test_loss_promise.py).
    from test_loss_promise import STATIC, declaration

    source = (STATIC / "app.js").read_text()
    assert "defaultModel: pickedModel($('#model', el), saved.defaultModel)," in source
    program = f"""'use strict';
{declaration(source, "const pickedModel")}
const none = {{ options: [], value: '' }}, two = {{ options: [{{}}, {{}}], value: 'fast' }};
process.stdout.write(JSON.stringify([pickedModel(none, 'best'), pickedModel(two, 'best')]));
"""
    done = subprocess.run([shutil.which("node"), "-e", program], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == ["best", "fast"]

