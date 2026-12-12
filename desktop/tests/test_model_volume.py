"""Filling a models volume (model_volume.py): every file checked, a cache the server can use
offline, and bundles that are checked before anything in the volume is replaced. A stand-in
Hugging Face answers here; nothing is downloaded."""

from __future__ import annotations

import hashlib
import io
import json
import os
import tarfile
from pathlib import Path
from types import SimpleNamespace

import huggingface_hub
import pytest

from audiocool_desktop import model_volume as mv
from audiocool_desktop.summaries import Summaries

ASR, ASR_REV = "acme/tiny-asr", "a" * 40
OTHER, OTHER_REV = "acme/other-asr", "c" * 40
OCR, OCR_REV = "acme/tiny-ocr", "b" * 40
#: What the stand-in Hub holds: repository -> revision -> file -> (content, kept in LFS).
HUB = {
    ASR: {ASR_REV: {"config.json": (b'{"model": "tiny"}', False), "model.safetensors": (b"weights" * 1000, True),
                    "README.md": (b"# not loaded", False)}},
    OTHER: {OTHER_REV: {"config.json": (b'{"model": "other"}', False), "model.safetensors": (b"other" * 1000, True)}},
    OCR: {OCR_REV: {"config.json": (b'{"ocr": 1}', False)}},
}


def git_id(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Hub:
    """Stands in for huggingface_hub's download and its API; counts what was downloaded."""

    def __init__(self, monkeypatch, damaged: set[str] = frozenset(), offline: bool = False):
        self.downloads: list[str] = []
        hub = self

        def download(repo, name, revision, cache_dir):
            if offline:
                raise OSError("no network")
            hub.downloads.append(f"{repo}/{name}")
            data = HUB[repo][revision][name][0]
            if name in damaged:
                data = data[:-1] + b"!"
            path = Path(cache_dir) / ("models--" + repo.replace("/", "--")) / "snapshots" / revision / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return str(path)

        class Api:
            def model_info(self, repo, revision, files_metadata):
                if offline:
                    raise OSError("no network")
                siblings = []
                for name, (data, lfs) in HUB[repo][revision].items():
                    siblings.append(SimpleNamespace(
                        rfilename=name, size=len(data), blob_id=git_id(data) if not lfs else "0" * 40,
                        lfs=SimpleNamespace(size=len(data), sha256=sha(data)) if lfs else None))
                return SimpleNamespace(siblings=siblings)

        monkeypatch.setattr(huggingface_hub, "hf_hub_download", download)
        monkeypatch.setattr(huggingface_hub, "HfApi", Api)


@pytest.fixture
def pinned(monkeypatch):
    """A part the server pins itself, of the stand-in Hub's files."""
    data = HUB[OCR][OCR_REV]["config.json"][0]
    part = mv.Part("tiny-ocr", "a stand-in", (mv.HubRepo(OCR, OCR_REV, {"config.json": (len(data), sha(data))}),))
    monkeypatch.setattr(mv, "parts", lambda: {"tiny-ocr": part})
    return part


def fill(root: Path, part, *speech: str) -> list[mv.HubRepo]:
    return mv.fetch(root, [part] if part else [], [mv.speech_repo(s) for s in speech])


def test_a_speech_model_is_named_by_a_commit(pinned):
    assert mv.speech_repo(f"{ASR}@{ASR_REV}") == mv.HubRepo(ASR, ASR_REV, speech=True)
    for wrong in (f"{ASR}@main", f"{ASR}@v1.0", ASR, f"{ASR}@{'A' * 40}", f"../x@{ASR_REV}", f"acme@{ASR_REV}"):
        with pytest.raises(SystemExit):
            mv.speech_repo(wrong)
    with pytest.raises(SystemExit, match="no part called"):
        mv.choose(["parakeet"])


def test_fetch_checks_every_file_and_the_server_finds_the_model_offline(tmp_path, monkeypatch, pinned):
    hub = Hub(monkeypatch)
    done = fill(tmp_path, pinned, f"{ASR}@{ASR_REV}")

    # Only what Transformers loads: no README.
    assert sorted(done[0].files) == ["config.json", "model.safetensors"]
    assert sorted(hub.downloads) == [f"{ASR}/config.json", f"{ASR}/model.safetensors", f"{OCR}/config.json"]
    assert mv.problems(tmp_path, [pinned], done) == []
    chosen, speech = mv.recorded(tmp_path)
    assert chosen == [pinned] and speech == done

    # The server loads a speech model by name at "main", with no network: the cache says main is the commit.
    monkeypatch.undo()
    found = huggingface_hub.snapshot_download(ASR, cache_dir=str(tmp_path / mv.HF / "hub"), local_files_only=True)
    assert Path(found) == tmp_path / mv.HF / "hub" / "models--acme--tiny-asr" / "snapshots" / ASR_REV

    # Filling again downloads nothing that is there and right.
    hub = Hub(monkeypatch)
    fill(tmp_path, pinned, f"{ASR}@{ASR_REV}")
    assert hub.downloads == []


def test_a_damaged_download_is_refused(tmp_path, monkeypatch, pinned):
    Hub(monkeypatch, damaged={"model.safetensors"})
    with pytest.raises(RuntimeError, match="not the file the commit says"):
        fill(tmp_path, None, f"{ASR}@{ASR_REV}")
    assert not (tmp_path / mv.HF / "hub" / "models--acme--tiny-asr" / "snapshots" / ASR_REV / "model.safetensors").exists()
    assert not (tmp_path / mv.MANIFEST).exists()

    Hub(monkeypatch, damaged={"config.json"})
    with pytest.raises(RuntimeError, match="SHA-256 differs"):
        fill(tmp_path, pinned)


def hf_cache(hub: Path, repo: str, revision: str) -> None:
    """Another Hugging Face cache holding a repository, laid out as huggingface_hub lays it out:
    blobs named by their content's id, and the snapshot's files links to them."""
    folder = hub / ("models--" + repo.replace("/", "--"))
    for name, (data, lfs) in HUB[repo][revision].items():
        blob = folder / "blobs" / (sha(data) if lfs else git_id(data))
        blob.parent.mkdir(parents=True, exist_ok=True)
        blob.write_bytes(data)
        link = folder / "snapshots" / revision / name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(os.path.relpath(blob, link.parent))


def test_from_another_cache_without_the_network(tmp_path, monkeypatch, pinned):
    cache = tmp_path / "other-cache" / "hub"
    hf_cache(cache, ASR, ASR_REV)
    hub = Hub(monkeypatch, offline=True)
    done = mv.fetch(tmp_path / "vol", [], [mv.speech_repo(f"{ASR}@{ASR_REV}")], cache=cache)
    assert hub.downloads == [] and sorted(done[0].files) == ["config.json", "model.safetensors"]
    assert mv.problems(tmp_path / "vol", [], done) == []

    # A file in that cache that isn't what its blob's name says is not taken.
    blob = next((cache / "models--acme--tiny-asr" / "blobs").glob("?" * 64))
    blob.chmod(0o644)
    blob.write_bytes(b"something else")
    with pytest.raises(OSError):
        mv.fetch(tmp_path / "vol2", [], [mv.speech_repo(f"{ASR}@{ASR_REV}")], cache=cache)


def test_a_bundle_unpacks_beside_what_the_volume_has(tmp_path, monkeypatch, pinned):
    Hub(monkeypatch)
    volume = tmp_path / "volume"
    other = fill(volume, None, f"{OTHER}@{OTHER_REV}")
    out = mv.bundle(tmp_path / "carry" / "models.tar", [pinned], [mv.speech_repo(f"{ASR}@{ASR_REV}")])
    assert (tmp_path / "carry" / "models.tar.sha256").read_text().split()[0] == mv.sha256(out)
    with tarfile.open(out) as tar:
        assert not [m.name for m in tar if m.name.endswith((".lock", ".incomplete")) or ".locks" in m.name]

    chosen, speech = mv.unpack(str(out), volume)
    assert chosen == [pinned] and [r.repo for r in speech] == [ASR]
    everything = mv.recorded(volume)
    assert [r.repo for r in everything[1]] == [OTHER, ASR]
    assert mv.problems(volume, *everything) == [] and mv.problems(volume, [], other) == []
    assert not [p for p in volume.iterdir() if p.name.startswith(".staging")]


def damaged_bundle(good: Path, bad: Path, name_end: str) -> None:
    """A copy of a bundle with the content of its larger files changed, its manifest unchanged."""
    with tarfile.open(good) as src, tarfile.open(bad, "w") as dst:
        for member in src:
            data = src.extractfile(member).read() if member.isfile() else None
            if data is not None and member.name != mv.MANIFEST and member.name.endswith(name_end) and member.size > 100:
                data = b"x" * len(data)
            dst.addfile(member, io.BytesIO(data) if data is not None else None)


def test_a_bundle_that_does_not_check_out_changes_nothing(tmp_path, monkeypatch, pinned):
    Hub(monkeypatch)
    volume = tmp_path / "volume"
    fill(volume, None, f"{OTHER}@{OTHER_REV}")
    before = sorted(str(p.relative_to(volume)) for p in volume.rglob("*"))
    good = mv.bundle(tmp_path / "good.tar", [pinned], [mv.speech_repo(f"{ASR}@{ASR_REV}")])

    with pytest.raises(SystemExit, match="SHA-256"):
        mv.unpack(str(good), volume, digest="0" * 64)

    bad = tmp_path / "bad.tar"
    damaged_bundle(good, bad, "")  # the weights
    with pytest.raises(SystemExit, match="doesn't check out"):
        mv.unpack(str(bad), volume)

    foreign = tmp_path / "foreign.tar"
    with tarfile.open(foreign, "w") as tar:
        info = tarfile.TarInfo("etc/cron.d/x")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(SystemExit, match="no place"):
        mv.unpack(str(foreign), volume)

    assert sorted(str(p.relative_to(volume)) for p in volume.rglob("*")) == before


def test_waiting_for_a_bundle_copied_in(tmp_path, monkeypatch, pinned):
    Hub(monkeypatch)
    good = mv.bundle(tmp_path / "models.tar", [pinned])
    incoming = tmp_path / "volume" / ".incoming"
    incoming.mkdir(parents=True)
    (incoming / "models.tar").write_bytes(good.read_bytes())
    # Without its .sha256 the copy may be half done: it isn't taken.
    with pytest.raises(SystemExit, match="aren't there"):
        mv.unpack(str(incoming / "models.tar"), tmp_path / "volume", wait_s=0.1)
    (incoming / "models.tar.sha256").write_text((tmp_path / "models.tar.sha256").read_text())
    assert mv.unpack(str(incoming / "models.tar"), tmp_path / "volume", wait_s=5)[0] == [pinned]
    assert not incoming.exists()


def test_verify_says_what_is_wrong(tmp_path, monkeypatch, pinned, capsys):
    assert mv.main(["verify", "--into", str(tmp_path)]) == 1
    Hub(monkeypatch)
    fill(tmp_path, pinned, f"{ASR}@{ASR_REV}")
    assert mv.main(["verify", "--into", str(tmp_path)]) == 0
    (tmp_path / mv.HF / "hub" / "models--acme--tiny-asr" / "refs" / "main").write_text("d" * 40)
    assert mv.main(["verify", "--into", str(tmp_path)]) == 1
    assert "doesn't name revision" in capsys.readouterr().err


def test_fetch_says_so_when_downloads_are_switched_off(tmp_path, monkeypatch, pinned, capsys):
    """The image sets HF_HUB_OFFLINE=1 for the server; a fetch run in it without HF_HUB_OFFLINE=0
    stops at once and says what to set, rather than failing on the first file."""
    monkeypatch.setattr(huggingface_hub.constants, "HF_HUB_OFFLINE", True)
    assert mv.main(["fetch", "--into", str(tmp_path), "tiny-ocr"]) == 2
    assert "HF_HUB_OFFLINE=0" in capsys.readouterr().err
    assert not (tmp_path / mv.MANIFEST).exists()


def test_the_server_waits_for_what_its_values_name(tmp_path, monkeypatch, pinned):
    """The server's pod starts once the volume's manifest lists every model its values name, at
    those revisions; another revision of a model doesn't count."""
    args = ["wait", "--into", str(tmp_path), "tiny-ocr", "--speech", f"{ASR}@{ASR_REV}"]
    assert mv.main(args) == 1
    Hub(monkeypatch)
    fill(tmp_path, pinned)
    assert mv.lacking(tmp_path, [pinned], [mv.speech_repo(f"{ASR}@{ASR_REV}")]) == [f"{ASR}@aaaaaaaa"]
    fill(tmp_path, None, f"{ASR}@{ASR_REV}")
    assert mv.main(args) == 0
    assert mv.main(["wait", "--into", str(tmp_path), "--speech", f"{ASR}@{'e' * 40}"]) == 1


def test_the_volume_is_laid_out_as_the_server_looks_for_it(tmp_path):
    """The summaries folder is where Summaries looks for llama.cpp and the model (the chart mounts
    the volume's summaries/ there), and the real parts are the server's own pins."""
    from audiocool_desktop import people, screenread, summaries

    s = Summaries(tmp_path / mv.SUMMARIES, launcher=lambda *a: None)
    assert s.server_path.parent.parent == tmp_path / mv.SUMMARIES
    assert s.model_path == tmp_path / mv.SUMMARIES / summaries.MODEL.name
    assert mv.llama_archive(tmp_path).parent == tmp_path / mv.SUMMARIES
    real = mv.parts()
    assert [(r.repo, r.revision) for r in real["text-reader"].repos] == [screenread.FIND[:2], screenread.RECOGNIZE[:2]]
    assert real["voiceprint"].repos[0].files == {people.MODEL[2]: (people.MODEL[3], people.MODEL[4])}
    assert json.loads(json.dumps(mv.read_manifest(tmp_path))) == {"format": 1, "parts": {}, "speech": {}}
