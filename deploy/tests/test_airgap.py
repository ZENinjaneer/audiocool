"""The package for a network without the internet (deploy/airgap/pack.py) and the kind scripts'
way of running from one (env.sh's AUDIOCOOL_KIND_PACKAGE, carry-bundle.sh's bundles.py, the
models Job taking bundles in turn), without docker, a cluster or the internet: docker, kind,
kubectl and python are the tests' own where a script would start them."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

DEPLOY = Path(__file__).resolve().parents[1]
KIND = DEPLOY / "kind"
CHART = DEPLOY / "helm" / "audiocool"
sys.path.insert(0, str(DEPLOY / "airgap"))
sys.path.insert(0, str(KIND))
import bundles  # noqa: E402
import pack  # noqa: E402

PINS = pack.env_pins()


# ---- What the checkout pins, read as the packer reads it ----


def test_the_packer_reads_every_pin_of_env_sh():
    assert set(PINS) == set(pack.PINS)
    assert PINS["NODE_IMAGE"].startswith("kindest/node:v") and "@sha256:" in PINS["NODE_IMAGE"]
    assert re.fullmatch(r"[0-9a-f]{64}", PINS["INGRESS_SHA256"]) and re.fullmatch(r"[0-9a-f]{64}", PINS["KIND_SHA256"])
    assert PINS["KIND_URL"].endswith("/kind-linux-amd64")


def test_the_packer_finds_the_images_a_manifest_names():
    released = (DEPLOY / "tests" / "data" / "nvidia-device-plugin.yml").read_text()
    assert pack.manifest_images(released) == ["nvcr.io/nvidia/k8s-device-plugin:v0.20.2"]
    text = ("        image: registry.k8s.io/ingress-nginx/controller:v1.15.1@sha256:" + "a" * 64 + "\n"
            "      - image: \"quay.io/x/y:1\"\n        image: registry.k8s.io/ingress-nginx/controller:v1.15.1@sha256:" + "a" * 64 + "\n"
            "  # image: not/this:one is a comment\n")
    assert pack.manifest_images(text) == ["registry.k8s.io/ingress-nginx/controller:v1.15.1@sha256:" + "a" * 64, "quay.io/x/y:1"]


@pytest.mark.parametrize("ref, parts", [
    ("kindest/node:v1.35.8@sha256:abc", ("kindest/node", "v1.35.8", "sha256:abc")),
    ("hello-world@sha256:abc", ("hello-world", None, "sha256:abc")),
    ("quay.io/keycloak/keycloak:26.8.2", ("quay.io/keycloak/keycloak", "26.8.2", None)),
    ("localhost:5000/a/b", ("localhost:5000/a/b", None, None)),
    ("localhost:5000/a/b:1", ("localhost:5000/a/b", "1", None)),
])
def test_image_references_are_split(ref, parts):
    assert pack.split_ref(ref) == parts


def test_an_archive_is_named_for_its_image():
    assert pack.archive_name("registry.k8s.io/ingress-nginx/controller:v1.15.1@sha256:" + "a" * 64) \
        == "registry.k8s.io_ingress-nginx_controller_v1.15.1.tar"
    assert pack.archive_name("hello-world@sha256:" + "5e22040d441e" + "0" * 52) == "hello-world_sha256-5e22040d441e.tar"


def test_the_chart_s_own_images_are_packaged_but_not_the_server_s():
    if shutil.which("helm") is None:
        pytest.skip("helm isn't installed")
    images = pack.chart_images("helm")
    assert images and all(not pack.split_ref(i)[0].endswith("audiocool-desktop") for i in images)
    assert any(i.startswith("quay.io/oauth2-proxy/oauth2-proxy:") for i in images)


# ---- Images: named in their archives ----


def docker_save(tmp: Path, config: bytes, tags: list[str]) -> Path:
    """An archive as docker save writes it of an image pulled by its digest alone (no name)."""
    config_id = hashlib.sha256(config).hexdigest()
    layer = b"layer"
    layer_id = hashlib.sha256(layer).hexdigest()
    manifest = json.dumps({"config": {"digest": "sha256:" + config_id}}).encode()
    manifest_id = hashlib.sha256(manifest).hexdigest()
    members = {
        f"blobs/sha256/{config_id}": config, f"blobs/sha256/{layer_id}": layer, f"blobs/sha256/{manifest_id}": manifest,
        "index.json": json.dumps({"schemaVersion": 2, "manifests": [{"digest": "sha256:" + manifest_id, "annotations": {}}]}).encode(),
        "manifest.json": json.dumps([{"Config": f"blobs/sha256/{config_id}", "RepoTags": tags,
                                      "Layers": [f"blobs/sha256/{layer_id}"]}]).encode(),
        "oci-layout": b'{"imageLayoutVersion":"1.0.0"}',
    }
    path = tmp / "saved.tar"
    with tarfile.open(path, "w") as tar:
        for name, body in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
    return path


def test_an_image_saved_by_its_digest_gets_its_name_in_both_indexes(tmp_path):
    saved = docker_save(tmp_path, b'{"config": 1}', [])
    out = tmp_path / "named.tar"
    got = pack.named_archive(saved, out, "kindest/node:v1.35.8")
    assert got == "sha256:" + hashlib.sha256(b'{"config": 1}').hexdigest()
    with tarfile.open(out) as tar:
        manifest = json.loads(tar.extractfile("manifest.json").read())
        index = json.loads(tar.extractfile("index.json").read())
        blobs = sorted(n for n in tar.getnames() if n.startswith("blobs/"))
    assert manifest[0]["RepoTags"] == ["kindest/node:v1.35.8"]
    assert index["manifests"][0]["annotations"] == {"io.containerd.image.name": "kindest/node:v1.35.8",
                                                    "org.opencontainers.image.ref.name": "v1.35.8"}
    with tarfile.open(saved) as tar:
        assert blobs == sorted(n for n in tar.getnames() if n.startswith("blobs/"))
    # One with no tag pinned (hello-world@sha256:...) keeps none, and is run by its ID.
    assert pack.named_archive(saved, tmp_path / "plain.tar", None) == got
    with tarfile.open(tmp_path / "plain.tar") as tar:
        assert json.loads(tar.extractfile("manifest.json").read())[0]["RepoTags"] == []


# ---- Models: which bundles, in pieces where they are large ----


FACTS = {
    "parts": {name: {"bytes": 1, "repos": [], "summaries": name == "summaries",
                     "environments": ["x"] if name in ("pandemonium", "hybrid") else [], "what": ""}
              for name in ("text-reader", "voiceprint", "summaries", "pandemonium", "hybrid")},
    "engines": [{"id": "qwen3-asr-1.7b", "name": "", "device": "cuda", "repos": ["Qwen/Qwen3-ASR-1.7B-hf", "Qwen/Qwen3-ForcedAligner-0.6B-hf"]},
                {"id": "parakeet-tdt-0.6b-v3", "name": "", "device": "cuda", "repos": ["nvidia/parakeet-tdt-0.6b-v3"]},
                {"id": "parakeet-tdt-0.6b-v3-cpu", "name": "", "device": "cpu", "repos": ["nvidia/parakeet-tdt-0.6b-v3"]}],
}
SPEECH = ["nvidia/parakeet-tdt-0.6b-v3@" + "1" * 40, "Qwen/Qwen3-ASR-1.7B-hf@" + "2" * 40,
          "Qwen/Qwen3-ForcedAligner-0.6B-hf@" + "3" * 40]
ALL_PARTS = list(FACTS["parts"])


def test_one_bundle_a_part_and_one_a_speech_engine():
    plan = pack.bundle_plan(FACTS, SPEECH, ALL_PARTS)
    names = [b["name"] for b in plan]
    assert names == ["text-reader", "voiceprint", "summaries", "pandemonium", "hybrid", "qwen3-asr-1.7b",
                     "parakeet-tdt-0.6b-v3"]
    by = {b["name"]: b for b in plan}
    assert by["qwen3-asr-1.7b"]["speech"] == SPEECH[1:3]  # Qwen3-ASR with its aligner
    assert by["parakeet-tdt-0.6b-v3"]["speech"] == SPEECH[:1]  # once, though two engines run it
    assert by["hybrid"]["parts"] == ["hybrid"] and by["hybrid"]["heavy"] == [True]


def test_only_the_parts_and_speech_models_chosen_are_bundled():
    plan = pack.bundle_plan(FACTS, SPEECH[:1], ["summaries", "pandemonium"])
    assert [b["name"] for b in plan] == ["summaries", "pandemonium", "parakeet-tdt-0.6b-v3"]
    assert [b["name"] for b in pack.bundle_plan(FACTS, SPEECH[:1], [])] == ["parakeet-tdt-0.6b-v3"]
    # Only an Qwen3-ASR's aligner without the model is a bundle of its own, not Qwen3-ASR's.
    assert [b["name"] for b in pack.bundle_plan(FACTS, SPEECH[2:], [])] == ["qwen3-forcedaligner-0.6b-hf"]
    with pytest.raises(SystemExit, match="no part"):
        pack.bundle_plan(FACTS, SPEECH, ["text-reader", "ocr"])
    with pytest.raises(SystemExit, match="none of the image's engines loads it"):
        pack.bundle_plan(FACTS, ["some/other-model@" + "4" * 40], [])
    with pytest.raises(SystemExit, match="40 hex digits"):
        pack.bundle_plan(FACTS, ["nvidia/parakeet-tdt-0.6b-v3@main"], [])


def test_the_models_step_leaves_nothing_but_what_is_chosen(tmp_path, monkeypatch):
    out = tmp_path / "package"
    models = out / "models"
    models.mkdir(parents=True)
    for name in ("text-reader.tar", "text-reader.tar.sha256", "hybrid.tar.000", "hybrid.tar.001", "hybrid.tar.sha256",
                 "summaries.tar", "summaries.tar.sha256"):
        (models / name).write_bytes(b"x")
    (models / ".check-hybrid").mkdir()
    pack.write_tsv(models / pack.MODELS_TSV, pack.MODEL_KEYS, [
        {"file": f"{n}.tar", "pieces": "0", "parts": n, "speech": "-", "bytes": "1", "sha256": "0"}
        for n in ("text-reader", "summaries", "hybrid")])
    made = []

    def fake_run(*command, capture=True, env=None, timeout=None):
        name = command[command.index("--out") + 1].removeprefix("/out/")
        made.append(name)
        (models / name).write_bytes(b"bundle")
        (models / (name + ".sha256")).write_text(hashlib.sha256(b"bundle").hexdigest() + f"  {name}\n")
        return ""

    monkeypatch.setattr(pack, "image_facts", lambda image: FACTS)
    monkeypatch.setattr(pack, "run", fake_run)
    package = pack.Package(out)
    cache = tmp_path / "hub"
    (cache / "models--nvidia--parakeet-tdt-0.6b-v3" / "snapshots" / ("1" * 40)).mkdir(parents=True)
    package.models("img", None, cache, ["summaries"], SPEECH[:1], False, ["parakeet-tdt-0.6b-v3"])
    assert made == ["parakeet-tdt-0.6b-v3.tar"]
    assert sorted(p.name for p in models.iterdir()) == [pack.FACTS_JSON, "models.tsv", "parakeet-tdt-0.6b-v3.tar",
                                                       "parakeet-tdt-0.6b-v3.tar.sha256", "summaries.tar", "summaries.tar.sha256"]
    assert [r["file"] for r in pack.read_tsv(models / pack.MODELS_TSV)] == ["summaries.tar", "parakeet-tdt-0.6b-v3.tar"]
    # A chosen bundle that isn't there and isn't being made stops it.
    (models / "summaries.tar").unlink()
    with pytest.raises(SystemExit, match="no bundle of \\['summaries'\\]"):
        package.models("img", None, cache, ["summaries"], SPEECH[:1], False, ["parakeet-tdt-0.6b-v3"])


def test_a_part_with_an_environment_comes_from_a_volume_never_a_cache(tmp_path):
    plan = {b["name"]: b for b in pack.bundle_plan(FACTS, SPEECH, ALL_PARTS)}
    held = {"parts": {"hybrid": True}, "speech": {}}
    assert pack.Package.bundle_source(plan["hybrid"], held, tmp_path, None, False) == "volume"
    with pytest.raises(SystemExit, match="--download"):
        pack.Package.bundle_source(plan["pandemonium"], held, tmp_path, tmp_path, False)
    cache = tmp_path / "hub"
    (cache / "models--nvidia--parakeet-tdt-0.6b-v3" / "snapshots" / ("1" * 40)).mkdir(parents=True)
    assert pack.Package.bundle_source(plan["parakeet-tdt-0.6b-v3"], held, None, cache, False) == "cache"


def test_a_large_bundle_is_written_in_pieces_that_make_the_whole(tmp_path, monkeypatch):
    monkeypatch.setattr(pack, "PIECE_BYTES", 1000)
    body = os.urandom(2500)
    path = tmp_path / "hybrid.tar"
    path.write_bytes(body)
    pieces = pack.split(path, hashlib.sha256(body).hexdigest())
    assert [p.name for p, _ in pieces] == ["hybrid.tar.000", "hybrid.tar.001", "hybrid.tar.002"]
    assert not path.exists() and all(p.stat().st_size <= 1000 for p, _ in pieces)
    assert b"".join(p.read_bytes() for p, _ in pieces) == body
    assert all(hashlib.sha256(p.read_bytes()).hexdigest() == d for p, d in pieces)
    with pytest.raises(SystemExit, match="aren't the whole"):
        (tmp_path / "x.tar").write_bytes(body)
        pack.split(tmp_path / "x.tar", "0" * 64)


# ---- The chart, packaged with nothing to fetch ----


def test_the_chart_is_packaged_and_rendered_with_no_network(tmp_path):
    if shutil.which("helm") is None:
        pytest.skip("helm isn't installed")
    package = pack.Package(tmp_path / "package")
    record = package.chart("helm")
    tgz = tmp_path / "package" / "charts" / record["file"]
    assert tgz.is_file() and (tmp_path / "package" / "charts" / (record["file"] + ".sha256")).is_file()
    assert record["documents"] > 5
    with tarfile.open(tgz) as tar:
        assert not any(n.startswith("audiocool/charts/") for n in tar.getnames())
        assert "dependencies:" not in tar.extractfile("audiocool/Chart.yaml").read().decode()
    # What the package says of the chart doesn't name where it was made.
    assert str(tmp_path) not in (tmp_path / "package" / "charts" / "chart.json").read_text()


# ---- The scan, and the README ----


def test_the_scan_finds_this_machine_s_names_and_keys_and_nothing_else(tmp_path):
    words = ["secret-host.example", "/home/someone"]
    clean = tmp_path / "clean"
    (clean / "models").mkdir(parents=True)
    (clean / "README.md").write_text("Nothing here but /opt/audiocool and https://huggingface.co/x/y\n")
    with tarfile.open(clean / "models" / "b.tar", "w") as tar:
        body = b'{"files": {"a": [1, "b"]}}'
        info = tarfile.TarInfo("audiocool-models.json")
        info.size = len(body)
        tar.addfile(info, io.BytesIO(body))
    assert pack.scan(clean, words) == []
    (clean / "notes.txt").write_text("made on secret-host.example\n")
    with tarfile.open(clean / "models" / "c.tar", "w") as tar:
        body = b"token hf_" + b"A" * 34 + b"\n"
        info = tarfile.TarInfo("home/someone/x")
        info.size = len(body)
        tar.addfile(info, io.BytesIO(body))
    found = pack.scan(clean, words)
    assert ("notes.txt", "names 'secret-host.example'") in found
    assert any(where == "models/c.tar:home/someone/x" and "key" in what for where, what in found)
    # The run's own names are looked for though nobody gives them.
    assert os.path.expanduser("~") in pack.private_words([])


def add_file(tar: tarfile.TarFile, name: str, body: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(body)
    tar.addfile(info, io.BytesIO(body))


# Made here, so that this file holds no key's header with a key after it.
HEADER = b"-----BEGIN RSA " + b"PRIVATE KEY-----"
KEY = HEADER + b"\n" + b"MIIEowIBAAKCAQEA" * 4 + b"\n-----END RSA " + b"PRIVATE KEY-----\n"


def test_the_scan_keeps_what_is_public_or_others_and_says_why(tmp_path):
    words = ["someone", "bighost"]
    out = tmp_path / "package"
    (out / "source").mkdir(parents=True)
    (out / "models").mkdir()
    (out / "images").mkdir()
    committed = b"package com.someone.app\n"
    (out / "source" / "source.json").write_text(json.dumps({"commit": "c" * 40, "file": "app-c.tar.gz", "folder": "app-c"}))
    with tarfile.open(out / "source" / "app-c.tar.gz", "w:gz") as tar:
        add_file(tar, "app-c/src/com/someone/App.kt", committed)  # as the commit has it
        add_file(tar, "app-c/notes.md", b"made by someone\n")  # changed since the commit
        add_file(tar, "app-c/new.md", b"on bighost\n")  # not in the commit
    public = {"src/com/someone/App.kt": pack.git_blob(committed), "notes.md": pack.git_blob(b"made by nobody\n")}
    with tarfile.open(out / "models" / "env.tar", "w") as tar:
        add_file(tar, "env/venv/lib/python3.12/site-packages/x/doc.py", b"that would be bighost, as a word\n")
        add_file(tar, "env/venv/lib/python3.12/site-packages/x/net.py", b"url = 'http://bighost:8080/'\n")
        add_file(tar, "env/venv/lib/python3.12/site-packages/x/tests/key.pem", KEY)
        add_file(tar, "env/venv/lib/python3.12/site-packages/x/conf.py", KEY)
        # A header alone is a program's constant, not a key.
        add_file(tar, "env/venv/lib/python3.12/site-packages/x/ssh.py", b'_START = b"' + HEADER + b'"\n_END = b"-----END"\n')
        add_file(tar, "env/venv/lib/python3.12/site-packages/x/who.py", b"by someone\n")
    result = pack.Scan(words, {"bighost"}, public).package(out)
    found = {(where.split(":")[-1], what) for where, what in result.found}
    kept = {(where.split(":")[-1], why.split(" ")[1]) for where, what, why in result.kept}
    assert found == {("app-c/notes.md", "names 'someone'"), ("app-c/new.md", "names 'bighost'"),
                     ("env/venv/lib/python3.12/site-packages/x/net.py", "names 'bighost'"),
                     ("env/venv/lib/python3.12/site-packages/x/conf.py", pack.Scan([]).text(KEY.decode())[0][0]),
                     ("env/venv/lib/python3.12/site-packages/x/who.py", "names 'someone'")}
    assert kept == {("app-c/src/com/someone/App.kt", "repository's"), ("env/venv/lib/python3.12/site-packages/x/doc.py", "machine's"),
                    ("env/venv/lib/python3.12/site-packages/x/tests/key.pem", "test")}
    report = result.report()
    assert report.index("app-c/new.md") < report.index("Kept (") < report.index("App.kt")
    # Outside others' packages the one-word name counts wherever it is.
    (out / "notes.txt").write_text("that would be bighost, as a word\n")
    assert ("notes.txt", "names 'bighost'") in pack.Scan(words, {"bighost"}, public).package(out).found


def test_the_readme_has_every_blank_filled_in(tmp_path):
    out = tmp_path / "package"
    for folder in ("source", "charts", "tools", "images", "manifests", "models"):
        (out / folder).mkdir(parents=True)
    (out / "source" / "source.json").write_text(json.dumps({"commit": "a" * 40, "changes": False, "file": "audiocool-a.tar.gz",
                                                            "folder": "audiocool-aaaaaaaaaaaa"}))
    (out / "charts" / "chart.json").write_text(json.dumps({"file": "audiocool-0.1.0.tgz", "version": "0.1.0", "appVersion": "1.1.0"}))
    (out / "tools" / "versions.json").write_text(json.dumps({"kind": "v0.33.0", "kubectl": "v1.35.8", "helm": "v4.3.3"}))
    rows = [{"file": "a.tar", "pinned": "audiocool-desktop:x-cpu", "name": "audiocool-desktop:x-cpu", "id": "sha256:1",
             "use": "server-cpu", "registry": "-", "bytes": "10"},
            {"file": "b.tar", "pinned": "audiocool-desktop:x-cuda", "name": "audiocool-desktop:x-cuda", "id": "sha256:2",
             "use": "server-cuda", "registry": "-", "bytes": "10"},
            {"file": "c.tar", "pinned": "quay.io/oauth2-proxy/oauth2-proxy:v1", "name": "quay.io/oauth2-proxy/oauth2-proxy:v1",
             "id": "sha256:3", "use": "node", "registry": "sha256:4", "bytes": "10"}]
    pack.write_tsv(out / "images" / pack.IMAGES_TSV, pack.IMAGE_KEYS, rows)
    pack.write_tsv(out / "manifests" / pack.MANIFESTS_TSV, ["file", "url", "sha256"], [{"file": "m.yaml", "url": "https://x/m.yaml", "sha256": "0" * 64}])
    pack.write_tsv(out / "models" / pack.MODELS_TSV, pack.MODEL_KEYS,
                   [{"file": "hybrid.tar", "pieces": "3", "parts": "hybrid", "speech": "-", "bytes": "30000000000", "sha256": "0" * 64}])
    pack.write_readme(pack.Package(out))
    text = (out / "README.md").read_text()
    assert "{{" not in text and "a" * 40 in text
    assert "cat hybrid.tar.??? > hybrid.tar" in text and "audiocool-desktop:x-cuda" in text


def selected_package(tmp: Path) -> Path:
    """A package's models tables for Parakeet, summaries and Pandemonium, as pack.py writes them."""
    out = tmp / "package"
    (out / "models").mkdir(parents=True)
    (out / "charts").mkdir()
    facts = json.loads(json.dumps(FACTS))
    facts["parts"]["text-reader"]["repos"] = ["PaddlePaddle/PP-OCRv5_mobile_det_safetensors@" + "5" * 40]
    facts["parts"]["pandemonium"]["repos"] = ["BUT-FIT/Pandemonium@" + "6" * 40, "nvidia/Nemotron-3-Diarization@" + "7" * 40]
    facts["parts"]["pandemonium"]["downloads"] = ["https://github.com/BUTSpeechFIT/Pandemonium/archive/x.tar.gz"]
    facts["parts"]["summaries"]["downloads"] = ["https://huggingface.co/google/gemma-4-26B-A4B-it-qat-q4_0-gguf/resolve/x/g.gguf",
                                                "https://github.com/ggml-org/llama.cpp/releases/download/b1/l.tar.gz"]
    (out / "models" / pack.FACTS_JSON).write_text(json.dumps(facts))
    pack.write_tsv(out / "models" / pack.MODELS_TSV, pack.MODEL_KEYS, [
        {"file": "summaries.tar", "pieces": "2", "parts": "summaries", "speech": "-", "bytes": str(14 * 2**30), "sha256": "0"},
        {"file": "pandemonium.tar", "pieces": "0", "parts": "pandemonium", "speech": "-", "bytes": str(10 * 2**30), "sha256": "0"},
        {"file": "parakeet-tdt-0.6b-v3.tar", "pieces": "0", "parts": "-", "speech": SPEECH[0], "bytes": str(2 * 2**30), "sha256": "0"}])
    return out


def test_the_readme_names_every_model_in_it_and_what_is_left_out(tmp_path):
    out = selected_package(tmp_path)
    pack.write_values(pack.Package(out))
    pack.write_readme(pack.Package(out))
    text = (out / "README.md").read_text()
    assert "{{" not in text
    for publisher in ("NVIDIA | ", "BUT Speech@FIT", "NVIDIA Corporation", "Google", "the ggml-org project"):
        assert publisher in text
    left = text[text.index("### What is left out"):text.index("### Source")]
    assert "`text-reader`" in left and "`voiceprint`" in left and "`hybrid`" in left and "qwen3-asr-1.7b" in left
    assert "PaddlePaddle" in left and "`summaries`" not in left and "`parakeet-tdt-0.6b-v3`" not in left
    assert "only `parakeet-tdt-0.6b-v3`" in text
    assert "for b in summaries pandemonium parakeet-tdt-0.6b-v3; do" in text and "up.sh --gpu --summaries --pandemonium\n" in text
    values = yaml.safe_load((out / "charts" / "values-package.yaml").read_text())
    assert values["models"] == {"fill": {"source": "bundle"}, "parts": ["summaries", "pandemonium"],
                                "speech": [{"repo": "nvidia/parakeet-tdt-0.6b-v3", "revision": "1" * 40}]}
    assert values["summaries"] == {"enabled": True} and values["persistence"]["models"]["size"] == "42Gi"
    # Where the package goes, no phone is paired, as its README says.
    assert values["app"] == {"pairing": False}
    assert "`charts/values-package.yaml` also turns phone pairing off (`app.pairing: false`)" in text


# ---- The kind scripts with a package ----


def fake_package(tmp: Path) -> Path:
    """A package's tables, as pack.py writes them, for the pins of env.sh (no archive in it)."""
    out = tmp / "package"
    for folder in ("images", "manifests", "tools", "models"):
        (out / folder).mkdir(parents=True)
    rows = []
    for ref, use in ((PINS["NODE_IMAGE"], "docker"), (PINS["HELLO_IMAGE"], "docker"), (PINS["GPU_TEST_IMAGE"], "docker"),
                     (PINS["DEVICE_PLUGIN_IMAGE"], "node-gpu"), (PINS["KEYCLOAK_IMAGE"], "node"),
                     ("registry.k8s.io/ingress-nginx/controller:v1.15.1@sha256:" + "c" * 64, "node"),
                     ("audiocool-desktop:t-cpu", "server-cpu"), ("audiocool-desktop:t-cuda", "server-cuda")):
        repo, tag, _ = pack.split_ref(ref)
        name = f"{repo}:{tag}" if tag else "-"
        rows.append({"file": pack.archive_name(ref), "pinned": ref, "name": name,
                     "id": "sha256:" + hashlib.sha256(ref.encode()).hexdigest(), "use": use, "registry": "-", "bytes": "1"})
    pack.write_tsv(out / "images" / pack.IMAGES_TSV, pack.IMAGE_KEYS, rows)
    (out / "manifests" / "ingress.yaml").write_text("released\n")
    pack.write_tsv(out / "manifests" / pack.MANIFESTS_TSV, ["file", "url", "sha256"],
                   [{"file": "ingress.yaml", "url": PINS["INGRESS_URL"], "sha256": PINS["INGRESS_SHA256"]}])
    (out / "tools" / "kind").write_text("#!/bin/sh\necho kind\n")
    (out / "tools" / "kind").chmod(0o755)
    return out


def image_id(ref: str) -> str:
    return "sha256:" + hashlib.sha256(ref.encode()).hexdigest()


def bash(script: str, tmp: Path, path: Path | None = None, **env: str) -> subprocess.CompletedProcess:
    full = {**{k: v for k, v in os.environ.items() if not k.startswith(("AUDIOCOOL_", "KUBECONFIG", "DOCKER_"))},
            "AUDIOCOOL_KIND_STATE": str(tmp / "state"), **env}
    if path is not None:
        full["PATH"] = f"{path}:{full['PATH']}"
    return subprocess.run(["bash", "-c", f'source "{KIND}/env.sh"\n{script}'], env=full, capture_output=True, text=True, timeout=60)


def test_without_a_package_the_pins_are_as_they_are(tmp_path):
    done = bash('printf "%s\\n" "$NODE_IMAGE" "$DEVICE_PLUGIN_IMAGE" "$KEYCLOAK_IMAGE" "$IMAGE" "${PACKAGE:-none}"', tmp_path, KIND="/bin/false")
    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == [PINS["NODE_IMAGE"], PINS["DEVICE_PLUGIN_IMAGE"], PINS["KEYCLOAK_IMAGE"], "audiocool-desktop:1.1.0-cpu", "none"]


def test_with_a_package_every_image_is_named_as_its_archive_holds_it(tmp_path):
    package = fake_package(tmp_path)
    done = bash('printf "%s\\n" "$NODE_IMAGE" "$DEVICE_PLUGIN_IMAGE" "$HELLO_IMAGE" "$KEYCLOAK_IMAGE" "$IMAGE" "$PACKAGE_CUDA_IMAGE" "$KIND"',
                tmp_path, AUDIOCOOL_KIND_PACKAGE=str(package))
    assert done.returncode == 0, done.stderr
    lines = done.stdout.split()
    repo, tag, _ = pack.split_ref(PINS["NODE_IMAGE"])
    assert lines[0] == f"{repo}:{tag}" and "@" not in lines[0]
    assert lines[1] == pack.split_ref(PINS["DEVICE_PLUGIN_IMAGE"])[0] + ":" + pack.split_ref(PINS["DEVICE_PLUGIN_IMAGE"])[1]
    assert lines[2] == image_id(PINS["HELLO_IMAGE"])  # pinned with no tag: run by its ID
    assert lines[3] == PINS["KEYCLOAK_IMAGE"]
    assert lines[4:6] == ["audiocool-desktop:t-cpu", "audiocool-desktop:t-cuda"]
    assert lines[6] == str(package / "tools" / "kind")
    # A KIND of one's own stays.
    done = bash('printf "%s\\n" "$KIND"', tmp_path, AUDIOCOOL_KIND_PACKAGE=str(package), KIND="/opt/kind")
    assert done.stdout.strip() == "/opt/kind"


def test_a_package_without_a_pinned_image_is_refused(tmp_path):
    package = fake_package(tmp_path)
    table = package / "images" / pack.IMAGES_TSV
    table.write_text("".join(line for line in table.read_text().splitlines(True) if "keycloak" not in line))
    done = bash("echo sourced", tmp_path, AUDIOCOOL_KIND_PACKAGE=str(package))
    assert done.returncode != 0 and "sourced" not in done.stdout
    assert "The package has no image for " + PINS["KEYCLOAK_IMAGE"] in done.stderr
    done = bash("echo sourced", tmp_path, AUDIOCOOL_KIND_PACKAGE=str(tmp_path / "nowhere"))
    assert done.returncode != 0 and "no such folder" in done.stderr


def tools(tmp: Path, docker: str = "", kind: str = "") -> Path:
    """A curl that fails loudly, and a docker and kind of the test's own."""
    bin_ = tmp / "bin"
    bin_.mkdir(exist_ok=True)
    scripts = {
        "curl": f"#!/bin/sh\necho curl \"$@\" >> {tmp}/reached-out\nexit 7\n",
        "docker": "#!/usr/bin/env python3\n" + docker,
        "kind": "#!/usr/bin/env python3\n" + kind,
    }
    for name, body in scripts.items():
        (bin_ / name).write_text(body)
        (bin_ / name).chmod(0o755)
    return bin_


def test_with_a_package_the_manifests_come_from_it_and_nothing_is_fetched(tmp_path):
    package = fake_package(tmp_path)
    bin_ = tools(tmp_path)
    done = bash('fetch_manifest "$INGRESS_URL" "$AUDIOCOOL_KIND_STATE.yaml" && cat "$AUDIOCOOL_KIND_STATE.yaml"\n'
                'fetch_manifest https://example.test/other.yaml "$AUDIOCOOL_KIND_STATE.other" || echo refused',
                tmp_path, bin_, AUDIOCOOL_KIND_PACKAGE=str(package), KIND="/bin/false")
    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == ["released", "refused"]
    assert "The package has no copy of https://example.test/other.yaml" in done.stderr
    assert not (tmp_path / "reached-out").exists()
    # Without a package, curl fetches it, as before.
    done = bash('fetch_manifest "$INGRESS_URL" "$AUDIOCOOL_KIND_STATE.yaml"', tmp_path, bin_, KIND="/bin/false")
    assert done.returncode == 7 and PINS["INGRESS_URL"] in (tmp_path / "reached-out").read_text()


def test_up_sh_fetches_nothing_but_through_fetch_manifest():
    up = (KIND / "up.sh").read_text()
    assert "curl" not in up
    assert up.count("fetch_manifest ") == 2
    assert 'k apply -f "$(package_manifest "$STATE/ingress-nginx.yaml")"' in up
    host = (KIND / "host-setup.sh").read_text()
    assert 'if [ -n "$PACKAGE" ]; then cp "$PACKAGE/tools/kind" "$STATE/bin/kind.part"' in host
    # The images host-setup.sh tries docker with are loaded from the package before they are run.
    assert host.index('package_docker_load "$HELLO_IMAGE"') < host.index('docker run --rm "$HELLO_IMAGE"')


def test_a_manifest_is_made_to_name_the_package_s_images(tmp_path):
    package = fake_package(tmp_path)
    controller = "registry.k8s.io/ingress-nginx/controller:v1.15.1@sha256:" + "c" * 64
    manifest = tmp_path / "ingress.yaml"
    manifest.write_text(f"spec:\n  containers:\n    - name: c\n      image: {controller}\n      imagePullPolicy: IfNotPresent\n"
                        f"    - image: \"{controller}\"\n")
    done = bash(f'package_manifest "{manifest}"', tmp_path, AUDIOCOOL_KIND_PACKAGE=str(package))
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == str(manifest)
    assert manifest.read_text().count("image: registry.k8s.io/ingress-nginx/controller:v1.15.1\n") == 2
    assert "@sha256" not in manifest.read_text()
    manifest.write_text("      image: registry.k8s.io/ingress-nginx/kube-webhook-certgen:v9@sha256:" + "d" * 64 + "\n")
    done = bash(f'package_manifest "{manifest}"', tmp_path, AUDIOCOOL_KIND_PACKAGE=str(package))
    assert done.returncode != 0 and "names images the package hasn't: registry.k8s.io/ingress-nginx/kube-webhook-certgen:v9@sha256" in done.stderr
    # Without a package, the manifest is applied as released.
    manifest.write_text(f"      image: {controller}\n")
    done = bash(f'package_manifest "{manifest}"', tmp_path, KIND="/bin/false")
    assert done.stdout.strip() == str(manifest) and controller in manifest.read_text()


DOCKER = r'''
import json, sys
from pathlib import Path
state = Path(__file__).resolve().parent.parent / "docker.json"
images = json.loads(state.read_text()) if state.exists() else {}
args = sys.argv[1:]
with open(state.parent / "calls.log", "a") as log:
    log.write("docker " + " ".join(args) + "\n")
if args[:2] == ["image", "inspect"]:
    ref = args[-1]
    if ref in images:
        print(images[ref]); sys.exit(0)
    sys.exit(1)
if args[:2] == ["load", "-i"]:
    loads = json.loads((state.parent / "loads.json").read_text())
    images.update(loads[Path(args[2]).name])
    state.write_text(json.dumps(images)); sys.exit(0)
if args[0] == "exec" and "crictl" in args:
    node = json.loads((state.parent / "node.json").read_text()) if (state.parent / "node.json").exists() else {}
    # An image imported a moment ago that the runtime doesn't list yet (pending.json: how many more asks).
    pending = json.loads((state.parent / "pending.json").read_text()) if (state.parent / "pending.json").exists() else {}
    if args[-1] in pending:
        if pending[args[-1]][0] > 0:
            pending[args[-1]][0] -= 1
            (state.parent / "pending.json").write_text(json.dumps(pending)); sys.exit(1)
        node[args[-1]] = pending.pop(args[-1])[1]
        (state.parent / "pending.json").write_text(json.dumps(pending))
    if args[-1] in node:
        print(json.dumps({"status": {"id": node[args[-1]], "repoTags": [args[-1]]}, "info": {"id": "x"}}, indent=2)); sys.exit(0)
    sys.exit(1)
sys.exit(9)
'''
KIND_LOAD = r'''
import json, sys
from pathlib import Path
here = Path(__file__).resolve().parent.parent
with open(here / "calls.log", "a") as log:
    log.write("kind " + " ".join(sys.argv[1:]) + "\n")
loaded = json.loads((here / "loads.json").read_text())[Path(sys.argv[3]).name]
if (here / "late").exists():  # listed by the runtime only after two more asks
    (here / "pending.json").write_text(json.dumps({name: [2, i] for name, i in loaded.items()}))
else:
    node = json.loads((here / "node.json").read_text()) if (here / "node.json").exists() else {}
    node.update(loaded)
    (here / "node.json").write_text(json.dumps(node))
'''


def test_docker_gets_an_image_from_its_archive_only_when_it_hasn_t_that_very_one(tmp_path):
    package = fake_package(tmp_path)
    bin_ = tools(tmp_path, DOCKER)
    repo, tag, _ = pack.split_ref(PINS["NODE_IMAGE"])
    name, archive, real = f"{repo}:{tag}", pack.archive_name(PINS["NODE_IMAGE"]), image_id(PINS["NODE_IMAGE"])
    (tmp_path / "loads.json").write_text(json.dumps({archive: {name: real}}))
    done = bash('package_docker_load "$NODE_IMAGE"', tmp_path, bin_, AUDIOCOOL_KIND_PACKAGE=str(package))
    assert done.returncode == 0, done.stderr
    assert f"docker load -i {package}/images/{archive}" in (tmp_path / "calls.log").read_text()
    (tmp_path / "calls.log").unlink()
    done = bash('package_docker_load "$NODE_IMAGE"', tmp_path, bin_, AUDIOCOOL_KIND_PACKAGE=str(package))
    assert done.returncode == 0 and "load" not in (tmp_path / "calls.log").read_text()
    # Another image under that name is replaced by the package's; an archive that doesn't hold the
    # image the package records is refused.
    (tmp_path / "docker.json").write_text(json.dumps({name: "sha256:other"}))
    (tmp_path / "loads.json").write_text(json.dumps({archive: {name: "sha256:not-the-one"}}))
    done = bash('package_docker_load "$NODE_IMAGE"', tmp_path, bin_, AUDIOCOOL_KIND_PACKAGE=str(package))
    assert done.returncode != 0 and f"isn't the package's ({real})" in done.stderr
    # An image the package hasn't (one built here) is left to docker.
    done = bash("package_docker_load audiocool-desktop:built-here", tmp_path, bin_, AUDIOCOOL_KIND_PACKAGE=str(package))
    assert done.returncode == 0


def test_the_node_gets_the_package_s_images_by_their_ids(tmp_path):
    package = fake_package(tmp_path)
    bin_ = tools(tmp_path, DOCKER, KIND_LOAD)
    keycloak, controller = PINS["KEYCLOAK_IMAGE"], "registry.k8s.io/ingress-nginx/controller:v1.15.1"
    pinned_controller = controller + "@sha256:" + "c" * 64
    (tmp_path / "node.json").write_text(json.dumps({keycloak: image_id(keycloak)}))  # there already
    (tmp_path / "loads.json").write_text(json.dumps({pack.archive_name(pinned_controller): {controller: image_id(pinned_controller)}}))
    done = bash("package_node_images node", tmp_path, bin_, AUDIOCOOL_KIND_PACKAGE=str(package), AUDIOCOOL_KIND_CLUSTER="audiocool-t",
                KIND=str(bin_ / "kind"))
    assert done.returncode == 0, done.stderr
    loads = [line for line in (tmp_path / "calls.log").read_text().splitlines() if line.startswith("kind ")]
    assert loads == [f"kind load image-archive {package}/images/{pack.archive_name(pinned_controller)} --name audiocool-t"]
    # An image the runtime lists only a moment after its import is waited for.
    (tmp_path / "node.json").write_text(json.dumps({keycloak: image_id(keycloak)}))
    (tmp_path / "late").touch()
    done = bash("package_node_images node", tmp_path, bin_, AUDIOCOOL_KIND_PACKAGE=str(package), AUDIOCOOL_KIND_CLUSTER="audiocool-t",
                KIND=str(bin_ / "kind"))
    assert done.returncode == 0, done.stderr
    (tmp_path / "late").unlink()
    # The device plugin's only with the GPUs; and an archive that gives the node another image is refused.
    (tmp_path / "loads.json").write_text(json.dumps({pack.archive_name(PINS["DEVICE_PLUGIN_IMAGE"]): {"x": "y"}}))
    done = bash("package_node_images node-gpu", tmp_path, bin_, AUDIOCOOL_KIND_PACKAGE=str(package), AUDIOCOOL_KIND_CLUSTER="audiocool-t",
                KIND=str(bin_ / "kind"), PACKAGE_LOAD_WAIT="2")
    assert done.returncode != 0 and "isn't the package's" in done.stderr


def test_up_sh_with_a_package_takes_the_models_from_its_bundles():
    up = (KIND / "up.sh").read_text()
    assert 'bundles.py" select "$PACKAGE" "$(model_parts $summaries $pandemonium $hybrid)" "$(model_parts 0 0 0)"' in up
    assert 'values+=(-f "$STATE/package-values.json" --set models.fill.source=bundle' in up
    # After every other values file, so that the package's models are the ones named.
    assert up.index('values+=(-f "$STATE/package-values.json"') > up.index('values+=(-f "$KIND_DIR/values-gpu.yaml")')
    # And its parts as --set after the options' --set, which outranks any values file.
    assert up.index('--set "$(python3 -I "$KIND_DIR/bundles.py" parts "$STATE/package-values.json")")') > up.index('values+=(--set "models.parts={$(model_parts')
    assert '"$KIND_DIR/carry-bundle.sh" --package' in up
    assert up.index("package_node_images node\n") < up.index('fetch_manifest "$INGRESS_URL"')
    assert up.index("package_node_images node-gpu") < up.index('k apply -f "$STATE/nvidia-device-plugin.pinned.yml"')


def test_the_package_s_parts_win_over_the_options_parts(tmp_path):
    """As up.sh --gpu --summaries --pandemonium gives them with a package without the small parts:
    the models Job waits for the package's parts alone."""
    out = selected_package(tmp_path)
    values = tmp_path / "package-values.json"
    values.write_text(json.dumps(bundles.select(out, ["text-reader", "voiceprint", "summaries", "pandemonium"],
                                                ["text-reader", "voiceprint"])[0]))
    parts = subprocess.run([sys.executable, "-I", str(KIND / "bundles.py"), "parts", str(values)], capture_output=True, text=True)
    assert parts.stdout.strip() == "models.parts={summaries,pandemonium}"
    _, args = job_command("gpu.enabled=true", "image.tag=1.1.0-cuda", "models.parts={text-reader,voiceprint,summaries,pandemonium}",
                          parts.stdout.strip())
    assert "text-reader" not in args and "summaries" in args and "pandemonium" in args


def test_a_package_without_parts_leaves_the_options_parts_out_too(tmp_path):
    """As up.sh gives them on a machine without GPUs, with a package of speech models and GPU parts:
    no part at all, which helm's --set can only say as null (``{}`` is one empty name, which the
    chart's schema refuses)."""
    out = selected_package(tmp_path)
    values = tmp_path / "package-values.json"
    values.write_text(json.dumps(bundles.select(out, ["text-reader", "voiceprint"], ["text-reader", "voiceprint"])[0]))
    parts = subprocess.run([sys.executable, "-I", str(KIND / "bundles.py"), "parts", str(values)], capture_output=True, text=True)
    assert parts.stdout.strip() == "models.parts=null"
    _, args = job_command("models.parts={text-reader,voiceprint}", parts.stdout.strip())
    assert "text-reader" not in args and "voiceprint" not in args
    assert bundles.parts_set([]) == "models.parts=null" and bundles.parts_set(["summaries"]) == "models.parts={summaries}"


# ---- Bundles: what they hold, and which the release needs ----


def bundle(path: Path, parts: dict, speech: dict, first: str = "audiocool-models.json") -> Path:
    body = json.dumps({"format": 1, "parts": parts, "speech": speech}).encode()
    with tarfile.open(path, "w") as tar:
        if first != "audiocool-models.json":
            info = tarfile.TarInfo(first)
            tar.addfile(info, io.BytesIO(b""))
        info = tarfile.TarInfo("audiocool-models.json")
        info.size = len(body)
        tar.addfile(info, io.BytesIO(body))
        info = tarfile.TarInfo("huggingface/hub/x")
        info.size = 100_000
        tar.addfile(info, io.BytesIO(b"\0" * 100_000))
    return path


def test_what_a_bundle_holds_is_read_from_its_first_member(tmp_path):
    b = bundle(tmp_path / "q.tar", {}, {"Qwen/Qwen3-ASR-1.7B-hf": {"revision": "2" * 40}, "Qwen/Qwen3-ForcedAligner-0.6B-hf": {"revision": "3" * 40}})
    assert bundles.holds(b) == ([], ["Qwen/Qwen3-ASR-1.7B-hf@" + "2" * 40, "Qwen/Qwen3-ForcedAligner-0.6B-hf@" + "3" * 40])
    # In pieces: the first is enough.
    data = b.read_bytes()
    (tmp_path / "p.tar.000").write_bytes(data[:2048])
    (tmp_path / "p.tar.001").write_bytes(data[2048:])
    assert bundles.holds(tmp_path / "p.tar") == bundles.holds(b)
    assert bundles.pieces(tmp_path / "p.tar") == [tmp_path / "p.tar.000", tmp_path / "p.tar.001"]
    (tmp_path / "p.tar.003").write_bytes(b"")
    with pytest.raises(SystemExit, match="piece 002 is missing"):
        bundles.pieces(tmp_path / "p.tar")
    with pytest.raises(SystemExit, match="isn't audiocool-models.json"):
        bundles.holds(bundle(tmp_path / "x.tar", {"hybrid": {}}, {}, first="huggingface/"))


def test_the_release_is_made_to_wait_for_what_the_bundles_hold_besides(tmp_path):
    values = {"models": {"parts": ["text-reader", "voiceprint"], "speech": [], "fill": {"source": "huggingface"}}}
    b = bundle(tmp_path / "p.tar", {}, {"nvidia/parakeet-tdt-0.6b-v3": {"revision": "1" * 40}})
    s = bundles.sets(values, [b])
    assert s == ["models.fill.source=bundle", "models.parts={text-reader,voiceprint}",
                 "models.speech[0].repo=nvidia/parakeet-tdt-0.6b-v3", "models.speech[0].revision=" + "1" * 40]
    h = bundle(tmp_path / "h.tar", {"hybrid": {}}, {})
    values = {"models": {"parts": ["text-reader"], "speech": [{"repo": "nvidia/parakeet-tdt-0.6b-v3", "revision": "0" * 40}],
                         "fill": {"source": "bundle"}}}
    s = bundles.sets(values, [h, b])
    assert "models.parts={text-reader,hybrid}" in s
    assert "models.speech[0].revision=" + "1" * 40 in s and len([x for x in s if x.startswith("models.speech")]) == 2
    # A release that waits for all of it already is left as it is.
    values = {"models": {"parts": ["hybrid"], "speech": [{"repo": "nvidia/parakeet-tdt-0.6b-v3", "revision": "1" * 40}],
                         "fill": {"source": "bundle"}}}
    assert bundles.sets(values, [h, b]) == []


def test_the_package_s_models_are_those_up_sh_asks_for_that_it_has(tmp_path):
    out = selected_package(tmp_path)
    run = lambda *a: subprocess.run([sys.executable, "-I", str(KIND / "bundles.py"), "select", str(out), *a],
                                    capture_output=True, text=True)
    done = run("text-reader,voiceprint,summaries,pandemonium", "text-reader,voiceprint")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"models": {"parts": ["summaries", "pandemonium"],
                                                  "speech": [{"repo": "nvidia/parakeet-tdt-0.6b-v3", "revision": "1" * 40}]},
                                       "persistence": {"models": {"size": "42Gi"}}}
    assert "no text-reader, voiceprint" in done.stderr
    assert json.loads(run("text-reader,voiceprint", "text-reader,voiceprint").stdout)["models"]["parts"] == []
    done = run("text-reader,voiceprint,hybrid", "text-reader,voiceprint")
    assert done.returncode != 0 and "no bundle of hybrid" in done.stderr
    # With those values, the bundles carried in are the package's three.
    values, _ = bundles.select(out, ["summaries", "pandemonium"], [])
    assert [p.name for p in bundles.package(values, out)] == ["summaries.tar", "pandemonium.tar", "parakeet-tdt-0.6b-v3.tar"]


def test_check_sh_loads_the_small_parts_only_where_the_volume_has_them():
    check = (KIND / "check.sh").read_text()
    block = check[check.index('say "The server\'s models, loaded with no network"'):check.index("if in_server python -m audiocool_desktop.model_volume wait")]
    assert 'if "text-reader" in held:' in block and 'if "voiceprint" in held:' in block
    assert '"none on the volume") echo' in block


def test_the_package_s_bundles_for_what_the_release_names(tmp_path):
    package = tmp_path / "package"
    (package / "models").mkdir(parents=True)
    pack.write_tsv(package / "models" / "models.tsv", pack.MODEL_KEYS, [
        {"file": "text-reader.tar", "pieces": "0", "parts": "text-reader", "speech": "-", "bytes": "1", "sha256": "0"},
        {"file": "voiceprint.tar", "pieces": "0", "parts": "voiceprint", "speech": "-", "bytes": "1", "sha256": "0"},
        {"file": "hybrid.tar", "pieces": "3", "parts": "hybrid", "speech": "-", "bytes": "1", "sha256": "0"},
        {"file": "qwen3-asr-1.7b.tar", "pieces": "0", "parts": "-",
         "speech": "Qwen/Qwen3-ASR-1.7B-hf@" + "2" * 40 + ",Qwen/Qwen3-ForcedAligner-0.6B-hf@" + "3" * 40, "bytes": "1", "sha256": "0"},
    ])
    values = {"models": {"parts": ["hybrid", "text-reader", "voiceprint"],
                         "speech": [{"repo": "Qwen/Qwen3-ForcedAligner-0.6B-hf", "revision": "3" * 40},
                                    {"repo": "Qwen/Qwen3-ASR-1.7B-hf", "revision": "2" * 40}]}}
    assert [p.name for p in bundles.package(values, package)] == ["text-reader.tar", "voiceprint.tar", "hybrid.tar", "qwen3-asr-1.7b.tar"]
    values["models"]["speech"].append({"repo": "nvidia/parakeet-tdt-0.6b-v3", "revision": "1" * 40})
    with pytest.raises(SystemExit, match="no bundle with nvidia/parakeet-tdt-0.6b-v3@"):
        bundles.package(values, package)


# ---- The models Job: bundles taken in turn ----


PYTHON = r'''#!/bin/sh
# A python of the test's own, standing in for model_volume: unpack counts bundles, wait passes
# once as many have been unpacked as the test wants.
state="$(dirname "$0")/.."
case "$3" in
  unpack) echo "unpack $4" >> "$state/calls"; n=$(($(cat "$state/unpacked" 2>/dev/null || echo 0) + 1)); echo $n > "$state/unpacked" ;;
  wait) echo wait >> "$state/calls"; [ "$(cat "$state/unpacked" 2>/dev/null || echo 0)" -ge "$(cat "$state/wanted")" ] ;;
esac
'''


def job_command(*sets: str) -> tuple[list[str], list[str]]:
    if shutil.which("helm") is None:
        pytest.skip("helm isn't installed")
    args = ["helm", "template", "ac", str(CHART), "-f", str(CHART / "tests" / "values" / "base.yaml"),
            "--show-only", "templates/models-job.yaml", "--set", "models.fill.source=bundle"]
    for s in sets:
        args += ["--set", s]
    done = subprocess.run(args, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    (job,) = [d for d in yaml.safe_load_all(done.stdout) if d]
    container = job["spec"]["template"]["spec"]["containers"][0]
    return container["command"], container["args"]


def run_job(tmp: Path, wanted: int, *sets: str) -> tuple[int, list[str]]:
    command, args = job_command(*sets)
    bin_ = tmp / "bin"
    bin_.mkdir(exist_ok=True)
    (bin_ / "python").write_text(PYTHON)
    (bin_ / "python").chmod(0o755)
    (tmp / "wanted").write_text(str(wanted))
    for f in ("calls", "unpacked"):
        (tmp / f).unlink(missing_ok=True)
    done = subprocess.run(command + args, env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}"},
                          capture_output=True, text=True, timeout=60)
    return done.returncode, (tmp / "calls").read_text().split("\n")[:-1] if (tmp / "calls").exists() else []


def test_the_models_job_takes_bundles_in_turn_until_the_volume_holds_it_all(tmp_path):
    status, calls = run_job(tmp_path, 3)
    assert status == 0
    bundle_ = "unpack /models/.incoming/audiocool-models.tar"
    assert calls == ["wait", bundle_, "wait", bundle_, "wait", bundle_, "wait"]


def test_the_models_job_needs_no_bundle_for_a_volume_that_holds_it_all(tmp_path):
    status, calls = run_job(tmp_path, 0)
    assert status == 0 and calls == ["wait"]


def test_the_models_job_takes_one_bundle_from_an_address(tmp_path):
    status, calls = run_job(tmp_path, 2, "models.fill.bundle.url=http://files.corp.test/b.tar",
                            "models.fill.bundle.sha256=" + "0" * 64)
    assert status == 1 and calls == ["wait", "unpack http://files.corp.test/b.tar", "wait"]


# carry-bundle.sh against a cluster that is only a kubectl and a helm of the test's own: the models
# Job's pod takes the bundle's .sha256 and ends, and the Job is marked complete only some asks
# later, as a cluster's Job controller marks it.
FAKE_CLUSTER = r"""
import json, sys
from pathlib import Path
here = Path(__file__).resolve().parent
state_file = here / "cluster.json"
state = json.loads(state_file.read_text())
args = sys.argv[1:]
tool = Path(sys.argv[0]).name
line = " ".join(args)
out, code = "", 0
if tool == "kubectl" and args[:2] == ["config", "current-context"]:
    out = "kind-audiocool-kind"
elif tool == "kubectl" and args[:2] == ["config", "view"]:
    out = "https://127.0.0.1:6443"
elif tool == "helm":
    out = json.dumps(state["values"]) if "values" in args else ""
elif " get job -l " in line:
    out = "audiocool-models-1"
elif " get job audiocool-models-1 " in line:            # the Job's conditions
    state["asked"] += state["sha256_in"]
    out = "Complete " if state["asked"] > state["late"] else ""
elif " get pod -l " in line:                             # the Job's pod, while it runs
    out = "" if state["sha256_in"] else "audiocool-models-1-abcde"
elif " get pod audiocool-models-1-abcde " in line:
    out = "true" if "containerStatuses" in line else (state["phase"] if state["sha256_in"] else "Running")
elif " exec " in line:
    if "cat > /models/.incoming/audiocool-models.tar.sha256" in line:
        sys.stdin.buffer.read()
        state["sha256_in"] = 1
    elif "cat > /models/.incoming/audiocool-models.tar" in line:
        state["bytes"] = len(sys.stdin.buffer.read())
    else:
        code = 1                                         # the pod has ended: nothing runs in it
state_file.write_text(json.dumps(state))
print(out)
sys.exit(code)
"""


def carry(tmp: Path, phase: str) -> subprocess.CompletedProcess:
    """Runs carry-bundle.sh with one small bundle against the fake cluster, whose Job's pod is in
    ``phase`` once it has the bundle."""
    bin_ = tmp / "bin"
    bin_.mkdir()
    for tool in ("kubectl", "helm"):
        (bin_ / tool).write_text(f"#!{sys.executable}\n{FAKE_CLUSTER}")
        (bin_ / tool).chmod(0o755)
    speech = {"nvidia/parakeet-tdt-0.6b-v3": {"revision": "5" * 40}}
    values = {"models": {"fill": {"source": "bundle"}, "parts": [],
                         "speech": [{"repo": repo, "revision": entry["revision"]} for repo, entry in speech.items()]}}
    (bin_ / "cluster.json").write_text(json.dumps({"values": values, "phase": phase, "sha256_in": 0, "asked": 0, "late": 3, "bytes": 0}))
    (tmp / "state").mkdir()
    (tmp / "state" / "kubeconfig").write_text("")
    bundle = tmp / "parakeet.tar"
    body = json.dumps({"parts": {}, "speech": speech}).encode()
    with tarfile.open(bundle, "w") as tar:
        info = tarfile.TarInfo("audiocool-models.json")
        info.size = len(body)
        tar.addfile(info, io.BytesIO(body))
    bundle.with_name("parakeet.tar.sha256").write_text(hashlib.sha256(bundle.read_bytes()).hexdigest() + "  parakeet.tar\n")
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(("AUDIOCOOL_", "KUBECONFIG", "DOCKER_"))},
           "AUDIOCOOL_KIND_STATE": str(tmp / "state"), "KIND": "/bin/false", "PATH": f"{bin_}:{os.environ['PATH']}"}
    done = subprocess.run(["bash", str(Path(KIND) / "carry-bundle.sh"), str(bundle)], env=env, capture_output=True, text=True, timeout=60)
    done.cluster = json.loads((bin_ / "cluster.json").read_text())
    return done


def test_a_models_job_whose_pod_ended_well_before_the_job_was_marked_complete_took_the_bundle(tmp_path):
    # Found on a cluster: the last bundle unpacked, the pod ended, the Job not yet marked complete,
    # and carry-bundle.sh said the pod had ended without taking it.
    done = carry(tmp_path, "Succeeded")
    assert done.returncode == 0, done.stderr
    assert "ended without taking" not in done.stderr
    assert done.cluster["bytes"] == (tmp_path / "parakeet.tar").stat().st_size


def test_a_models_job_whose_pod_failed_stops_the_carrying(tmp_path):
    done = carry(tmp_path, "Failed")
    assert done.returncode == 1 and "ended without taking" in done.stderr, done.stderr
