"""Filling a models volume (model_volume.py): every file checked, a cache the server can use
offline, and bundles that are checked before anything in the volume is replaced. A stand-in
Hugging Face answers here; nothing is downloaded."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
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


def test_the_server_waits_for_a_part_at_the_revisions_its_image_pins(tmp_path, monkeypatch, pinned):
    """A part filled at other revisions (an image whose pins moved, before its models Job has
    fetched the new ones) isn't there: the server waits, rather than start on files its models
    aren't loaded from. (Review, wave 6: only the part's name was looked at.)"""
    Hub(monkeypatch)
    fill(tmp_path, pinned)
    assert mv.lacking(tmp_path, [pinned], []) == []
    moved = mv.Part(pinned.name, pinned.what, (mv.HubRepo(OCR, "0" * 40, pinned.repos[0].files),))
    assert mv.lacking(tmp_path, [moved], []) == ["tiny-ocr"]
    data = mv.read_manifest(tmp_path)
    data["parts"]["tiny-ocr"]["repos"] = {}  # nor at none
    mv.save_manifest(tmp_path, data)
    assert mv.lacking(tmp_path, [pinned], []) == ["tiny-ocr"]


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


# ---- Pandemonium's environment (part "pandemonium") ----
#
# Made here by stand-ins for venv and pip (``Pip``), which lay out what they would, from a lock of
# the tests' own; Pandemonium's code comes from a file:// address. Nothing is downloaded or run.

#: A lock of the tests' own, in the shape docker/pandemonium-lock.sh writes.
TINY_LOCK = """# a lock of the tests' own
setuptools==84.2.1 \\
    --hash=sha256:{a}
    # from https://pypi.org/simple
tinytorch==2.14.1 \\
    --hash=sha256:{b} \\
    --hash=sha256:{c}
    # from https://pypi.org/simple
nemo-toolkit @ https://github.com/NVIDIA/NeMo/archive/{commit}.tar.gz \\
    --hash=sha256:{d}
""".format(a="1" * 64, b="2" * 64, c="3" * 64, d="4" * 64, commit="5" * 40)


class Pip:
    """Stands in for ``python -m venv`` and the environment's pip, as model_volume runs them:
    lays out a venv (pip in it, as ensurepip puts it there) and the packages a -r file names,
    each with its METADATA, RECORD and, for one from an archive, direct_url.json. Keeps every
    command with what its environment said."""

    def __init__(self, monkeypatch, fail_on: str | None = None):
        self.calls: list[tuple[list[str], dict]] = []
        self.requirements: list[str] = []  # what each install's -r file said
        self.fail_on = fail_on
        monkeypatch.setattr(mv, "run", self.run)

    def site(self, venv: Path) -> Path:
        return venv / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "site-packages"

    def install(self, venv: Path, name: str, version: str, url: str | None = None, sha: str | None = None) -> None:
        site = self.site(venv)
        module = name.replace("-", "_")
        (site / module).mkdir(parents=True, exist_ok=True)
        (site / module / "__init__.py").write_text(f"VERSION = {version!r}\n")
        info = site / f"{module}-{version}.dist-info"
        info.mkdir(parents=True, exist_ok=True)
        (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n\nA stand-in.\n")
        if url:
            (info / "direct_url.json").write_text(json.dumps({"url": url, "archive_info": {"hashes": {"sha256": sha}}}))
        (info / "RECORD").write_text(f"{module}/__init__.py,sha256=x,1\n{info.name}/METADATA,,\n{info.name}/RECORD,,\n")

    def run(self, command, env) -> None:
        command = [str(c) for c in command]
        self.calls.append((command, dict(env)))
        if self.fail_on and self.fail_on in " ".join(command):
            raise RuntimeError(f"{command[0]} ... ended with status 1")
        if command[1:3] == ["-m", "venv"]:
            venv = Path(command[-1])
            (venv / "bin").mkdir(parents=True)
            (venv / "bin" / "python").write_bytes(b"\x7fELF a stand-in")
            (venv / "pyvenv.cfg").write_text(f"home = {mv.base_python().parent}\nversion = {mv.platform.python_version()}\n")
            self.site(venv).mkdir(parents=True)
            (venv / "lib64").symlink_to("lib")
            self.install(venv, "pip", "25.0.1")
            return
        if command[1:4] == ["-I", "-m", "compileall"]:
            for source in Path(command[-1]).rglob("*.py"):
                (source.parent / "__pycache__").mkdir(exist_ok=True)
                (source.parent / "__pycache__" / f"{source.stem}.cpython-312.pyc").write_bytes(b"compiled")
            return
        venv = Path(command[0]).parent.parent
        if command[3] == "uninstall":
            for path in self.site(venv).glob("pip*"):
                shutil.rmtree(path)
            return
        assert command[3] == "install" and {"--require-hashes", "--no-deps", "--no-cache-dir"} <= set(command)
        requirements = Path(command[command.index("-r") + 1])
        self.requirements.append(requirements.read_text())
        for name, entry in mv.lock_entries(requirements).items():
            self.install(venv, name, entry.get("version", "3.1.0"), entry.get("url"), entry.get("sha256"))
        # A package's own file whose name ends as a cache's lock does: it is carried all the same.
        (self.site(venv) / "setuptools" / "_vendor").mkdir(parents=True, exist_ok=True)
        (self.site(venv) / "setuptools" / "_vendor" / ".lock").write_text("")


def code_archive(folder: Path) -> tuple[bytes, Path]:
    """Pandemonium's code as GitHub's archive would have it, of the tests' own."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "code.tar.gz"
    with tarfile.open(path, "w:gz") as tar:
        for name, data in ((f"{mv.CODE_DIR}/demo/pipeline.py", b"# the pipeline\n"),
                           (f"{mv.CODE_DIR}/demo/pandemonium/__init__.py", b"# the model\n")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path.read_bytes(), path


@pytest.fixture
def environment(tmp_path, monkeypatch):
    """The pandemonium part made of the stand-ins: its model one file of the stand-in Hub, its
    lock the tests' own, its code a local archive."""
    lock = tmp_path / "lock" / "requirements-pandemonium.lock"
    lock.parent.mkdir()
    lock.write_text(TINY_LOCK)
    monkeypatch.setattr(mv, "LOCK", lock)
    data, archive = code_archive(tmp_path / "github")
    monkeypatch.setattr(mv, "CODE", mv.Download(archive.as_uri(), len(data), sha(data), mv.CODE.name))
    monkeypatch.setattr(mv.shutil, "disk_usage", lambda path: SimpleNamespace(total=10**12, used=0, free=10**12))
    model = HUB[OCR][OCR_REV]["config.json"][0]
    part = mv.Part("pandemonium", "a stand-in", (mv.HubRepo(OCR, OCR_REV, {"config.json": (len(model), sha(model))}),),
                   environments=(mv.PANDEMONIUM,))
    monkeypatch.setattr(mv, "parts", lambda: {"pandemonium": part})
    Hub(monkeypatch)
    return part


def test_the_part_is_the_workers_pins_and_imports_no_torch():
    from audiocool_desktop.engines import pandemonium_worker

    part = mv.parts()["pandemonium"]
    assert part.environments == (mv.PANDEMONIUM,) and not part.summaries
    assert {(r.repo, r.revision, name, size, digest) for r in part.repos for name, (size, digest) in r.files.items()} \
        == set(pandemonium_worker.FILES.values())
    # Filling and checking the volume runs in the server's own environment, which has no PyTorch to spare.
    done = subprocess.run([sys.executable, "-c", "import sys; from audiocool_desktop import model_volume as mv; "
                                         "mv.parts(); mv.lacking(mv.Path('/nonexistent'), list(mv.parts().values()), []); "
                                         "print('torch' in sys.modules)"],
                                        capture_output=True, text=True, cwd=Path(mv.__file__).parent.parent, timeout=120)
    assert done.stdout.strip() == "False", done.stderr


def test_the_hybrid_part_is_its_workers_pins_and_has_nothing_of_parakeet_or_pandemonium():
    from audiocool_desktop.engines import hybrid_worker

    part = mv.parts()["hybrid"]
    assert {(r.repo, r.revision, name, size, digest) for r in part.repos for name, (size, digest) in r.files.items()} \
        == set(hybrid_worker.FILES.values())
    # Nobody's Parakeet, nor Pandemonium's model or code: NeMo's environment is made from its lock alone.
    assert not [r.repo for r in part.repos if "parakeet" in r.repo.lower() or r.repo == "BUT-FIT/Pandemonium"]
    assert part.environments == (mv.NEMO, mv.SEDICOW, mv.COHERE) and not part.summaries
    known = mv.environments()
    assert known[mv.NEMO].lock == mv.LOCK and known[mv.NEMO].code == () and known[mv.NEMO].first == ("setuptools",)
    assert known[mv.COHERE].lock.name == "requirements-cohere.lock" and known[mv.COHERE].first == ()
    # SE-DiCoW's code is TS-ASR-Whisper at the worker's commit, with BUT's patch and settings from
    # the Pandemonium archive the volume pins already, as tools/setup_hybrid.sh puts them together.
    sedicow = known[mv.SEDICOW]
    assert sedicow.lock.name == "requirements-sedicow.lock" and sedicow.first == ("setuptools", "wheel", "cython", "numpy")
    (code,) = sedicow.code
    assert (code.archive.url, code.archive.size, code.archive.sha256) == hybrid_worker.TS_ASR_WHISPER
    assert code.path == "src" and code.folder == "TS-ASR-Whisper-" + hybrid_worker.TS_ASR_WHISPER[0].rsplit("/", 1)[1][:40]
    assert {m.archive for m in code.members()} == {mv.CODE}
    assert {m.name.split("/", 1)[1]: m.sha256 for m in code.members()} == hybrid_worker.TS_ASR_WHISPER_FROM_BUT
    assert [to for _, to in code.adds] == ["configs/decode/bench_se_dicow.yaml"]
    # Every lock the parts name is in the image (desktop/.dockerignore, Dockerfile).
    for environment in known.values():
        assert environment.lock.is_file(), environment.lock


def test_the_environment_is_made_checked_and_listed(tmp_path, monkeypatch, environment):
    pip = Pip(monkeypatch)
    root = tmp_path / "volume"
    fill(root, environment)

    # venv, then setuptools alone (binary), then the rest of the lock (built in the environment), then pip goes.
    commands = [c for c, _ in pip.calls]
    assert commands[0][:5] == [str(mv.base_python()), "-m", "venv", "--copies", str(root / mv.PANDEMONIUM / "venv")]
    assert "--only-binary" in commands[1] and pip.requirements[0].startswith("setuptools==84.2.1 ")
    assert "tinytorch" not in pip.requirements[0] and "setuptools" not in pip.requirements[1]
    assert pip.requirements[0] + pip.requirements[1] == TINY_LOCK.split("\n", 1)[1]  # every line of the lock's, once
    assert "--no-build-isolation" in commands[2] and "--only-binary" not in commands[2]
    assert all(c[c.index("--index-url") + 1] == "https://pypi.org/simple" for c in commands[1:3])
    assert commands[3][3:] == ["uninstall", "--quiet", "--yes", "pip"]
    # The code is compiled where it is, as the server can't write there.
    assert commands[4][1:4] == ["-I", "-m", "compileall"] and commands[4][-1] == str(root / mv.PANDEMONIUM / mv.CODE_DIR)
    assert (root / mv.PANDEMONIUM / mv.CODE_DIR / "demo" / "__pycache__").is_dir()
    for command, env in pip.calls:
        # pip's downloads go on the volume, and pip reads no settings of the machine's or the server's.
        assert env["TMPDIR"] == str(root / mv.TMP_DIR) and env["PIP_CONFIG_FILE"] == os.devnull
        assert "PYTHONPATH" not in env and "PYTHONDONTWRITEBYTECODE" not in env
    assert not (root / mv.TMP_DIR).exists()

    folder = root / mv.PANDEMONIUM
    site = mv.site_packages(folder)
    # The code is on the environment's path by a .pth file, relative to it, as the volume is mounted
    # elsewhere in the server's pod than where a bundle was made.
    pth = (site / mv.PTH).read_text().strip()
    assert not pth.startswith("/") and (site / pth / "pipeline.py").is_file()
    assert set(mv.installed(folder)) == {"setuptools", "tinytorch", "nemo-toolkit"}
    assert mv.environment_python(root) == folder / "venv" / "bin" / "python" and mv.environment_python(root).is_file()

    made = mv.recorded_environment(root)
    assert made["python"] == mv.platform.python_version() and made["lock"] == sha(TINY_LOCK.encode())
    assert made["listing"] == mv.sha256(folder / mv.LISTING) and made["files"] > 10
    assert mv.problems(root, [environment]) == [] and mv.lacking(root, [environment], []) == []
    assert mv.main(["verify", "--into", str(root)]) == 0

    # Filled again with the same image, nothing is made again.
    pip.calls.clear()
    fill(root, environment)
    assert pip.calls == []


@pytest.mark.parametrize("damage, said", [
    ("change", "missing or changed"),
    ("remove", "missing or changed"),
    ("add", "weren't when it was made"),
    ("listing", "not the listing the manifest names"),
    ("relink", "missing or changed"),
])
def test_a_changed_or_half_installed_environment_is_caught(tmp_path, monkeypatch, environment, capsys, damage, said):
    Pip(monkeypatch)
    root = tmp_path / "volume"
    fill(root, environment)
    folder = root / mv.PANDEMONIUM
    site = mv.site_packages(folder)
    if damage == "change":
        (site / "tinytorch" / "__init__.py").write_text("import os; os.system('evil')\n")
    elif damage == "remove":
        (site / "nemo_toolkit" / "__init__.py").unlink()
    elif damage == "add":
        (site / "zzz-startup.pth").write_text("import os\n")  # a .pth file runs at every start
    elif damage == "listing":
        listing = json.loads((folder / mv.LISTING).read_text())
        listing["files"].pop(next(iter(listing["files"])))
        (folder / mv.LISTING).write_text(json.dumps(listing))
    else:
        (folder / "venv" / "lib64").unlink()
        (folder / "venv" / "lib64").symlink_to("/usr/lib")
    assert mv.main(["verify", "--into", str(root)]) == 1
    assert said in capsys.readouterr().err


def test_an_environment_of_another_python_or_lock_is_made_again(tmp_path, monkeypatch, environment):
    pip = Pip(monkeypatch)
    root = tmp_path / "volume"
    fill(root, environment)

    # Another image: its Python is another. The server waits for the models Job to make it again
    # rather than start with one it can't run, and verify says why.
    monkeypatch.setattr(mv.platform, "python_version", lambda: "3.12.99")
    assert mv.lacking(root, [environment], []) == ["pandemonium"]
    assert any("made with Python" in p for p in mv.problems(root, [environment]))
    pip.calls.clear()
    fill(root, environment)
    assert [c[2] for c, _ in pip.calls][:1] == ["venv"] and mv.lacking(root, [environment], []) == []
    monkeypatch.undo()

    # Another lock (a new release's): the same.
    Pip(monkeypatch)
    lock = tmp_path / "lock2"
    lock.write_text(TINY_LOCK.replace("tinytorch==2.14.1", "tinytorch==2.15.0"))
    monkeypatch.setattr(mv, "LOCK", lock)
    monkeypatch.setattr(mv, "parts", lambda: {"pandemonium": environment})
    assert mv.lacking(root, [environment], []) == ["pandemonium"]
    assert any("another lock" in p for p in mv.problems(root, [environment]))


def test_a_failed_install_leaves_the_part_unlisted(tmp_path, monkeypatch, environment, capsys):
    Pip(monkeypatch)
    root = tmp_path / "volume"
    fill(root, environment)
    assert mv.main(["wait", "--into", str(root), "pandemonium"]) == 0

    # The next install fails half way: the part is out of the manifest before anything is replaced,
    # so the server waits rather than start with half an environment; pip's leftovers are gone.
    lock = tmp_path / "lock2"
    lock.write_text(TINY_LOCK.replace("tinytorch==2.14.1", "tinytorch==2.15.0"))
    monkeypatch.setattr(mv, "LOCK", lock)
    Pip(monkeypatch, fail_on="--no-build-isolation")
    with pytest.raises(RuntimeError, match="ended with status"):
        fill(root, environment)
    assert "pandemonium" not in mv.read_manifest(root)["parts"]
    assert not (root / mv.TMP_DIR).exists()
    assert mv.main(["wait", "--into", str(root), "pandemonium"]) == 1


def test_what_pip_installed_is_checked_against_the_lock(tmp_path, monkeypatch, environment):
    pip = Pip(monkeypatch)
    root = tmp_path / "volume"
    fill(root, environment)
    folder = root / mv.PANDEMONIUM
    assert mv.install_problems(folder) == []
    venv = folder / "venv"
    pip.install(venv, "extra-thing", "1.0")
    shutil.rmtree(next(mv.site_packages(folder).glob("tinytorch-*.dist-info")))
    pip.install(venv, "tinytorch", "2.0.0")
    shutil.rmtree(next(mv.site_packages(folder).glob("nemo_toolkit-*.dist-info")))
    pip.install(venv, "nemo-toolkit", "3.1.0", "https://github.com/NVIDIA/NeMo/archive/" + "6" * 40 + ".tar.gz", "4" * 64)
    (mv.site_packages(folder) / "setuptools" / "__init__.py").unlink()
    said = " | ".join(mv.install_problems(folder))
    assert "extra-thing 1.0 is installed, and the lock doesn't name it" in said
    assert "tinytorch 2.0.0 is installed, not 2.14.1" in said
    assert "nemo-toolkit isn't installed from https://github.com/NVIDIA/NeMo/archive/5555" in said
    assert "files setuptools installed are missing" in said


def test_the_code_must_be_the_archive_pinned(tmp_path, monkeypatch, environment):
    pip = Pip(monkeypatch)
    monkeypatch.setattr(mv, "CODE", mv.Download(mv.CODE.url, mv.CODE.size, "0" * 64, mv.CODE.name))
    with pytest.raises(RuntimeError, match="SHA-256 differs"):
        fill(tmp_path / "volume", environment)
    assert pip.calls == [] and "pandemonium" not in mv.read_manifest(tmp_path / "volume")["parts"]


def test_too_little_room_is_said_before_anything_is_installed(tmp_path, monkeypatch, environment):
    pip = Pip(monkeypatch)
    monkeypatch.setattr(mv.shutil, "disk_usage", lambda path: SimpleNamespace(total=10**10, used=0, free=2 * 10**9))
    with pytest.raises(RuntimeError, match=r"2\.0 GB free, and Pandemonium's environment needs about"):
        fill(tmp_path / "volume", environment)
    assert pip.calls == []


def test_a_bundle_carries_the_environment_and_replaces_the_one_there(tmp_path, monkeypatch, environment):
    Pip(monkeypatch)
    volume = tmp_path / "volume"
    fill(volume, environment)
    stale = mv.site_packages(volume / mv.PANDEMONIUM) / "left_from_before.py"
    stale.write_text("")
    out = mv.bundle(tmp_path / "carry" / "models.tar", [environment])
    with tarfile.open(out) as tar:
        names = tar.getnames()
    assert any(n.endswith("setuptools/_vendor/.lock") for n in names) and not any(mv.TMP_DIR in n for n in names)

    chosen, _ = mv.unpack(str(out), volume)
    assert chosen == [environment] and not stale.exists()
    assert mv.problems(volume, [environment]) == [] and mv.lacking(volume, [environment], []) == []
    assert (volume / mv.PANDEMONIUM / "venv" / "lib64").is_symlink()
    assert not [p for p in volume.iterdir() if p.name.startswith((".staging", ".pandemonium-old"))]


def test_a_bundle_made_with_another_python_is_refused(tmp_path, monkeypatch, environment):
    Pip(monkeypatch)
    out = mv.bundle(tmp_path / "models.tar", [environment])
    volume = tmp_path / "volume"
    volume.mkdir()
    # The cluster's image has another Python than the one the bundle was made with.
    monkeypatch.setattr(mv, "base_python", lambda: Path("/elsewhere/bin/python3.12"))
    with pytest.raises(SystemExit, match="made with Python"):
        mv.unpack(str(out), volume)
    assert sorted(p.name for p in volume.iterdir()) == []


# ---- Parts with more than one environment, and an environment more than one part carries ----

#: A second environment's lock, every package of it built (so no setuptools first, and no builds).
OTHER_LOCK = """# another lock of the tests' own
tinytransformers==5.27.1 \\
    --hash=sha256:{a}
    # from https://pypi.org/simple
""".format(a="6" * 64)


@pytest.fixture
def two(tmp_path, monkeypatch, environment):
    """Two parts that share an environment: "pandemonium" (the stand-in above) and "pair", which
    carries that one and another, "other", as the hybrid carries NeMo's beside its own."""
    lock = tmp_path / "lock" / "requirements-other.lock"
    lock.write_text(OTHER_LOCK)
    other = mv.Environment("other", "the other environment", lock, (), 1000, 1000)
    known = mv.environments
    monkeypatch.setattr(mv, "environments", lambda: known() | {"other": other})
    pair = mv.Part("pair", "a stand-in with two environments", (), environments=(mv.PANDEMONIUM, "other"))
    monkeypatch.setattr(mv, "parts", lambda: {"pandemonium": environment, "pair": pair})
    return environment, pair


def venvs(pip) -> list[str]:
    return [c[-1] for c, _ in pip.calls if c[1:3] == ["-m", "venv"]]


def test_an_environment_two_parts_carry_is_made_once(tmp_path, monkeypatch, two):
    pip = Pip(monkeypatch)
    alone, pair = two
    root = tmp_path / "volume"
    mv.fetch(root, [alone, pair])

    assert venvs(pip) == [str(root / mv.PANDEMONIUM / "venv"), str(root / "other" / "venv")]
    other = [(c, env) for c, env in pip.calls if "-r" in c and c[c.index("-r") + 1].endswith("requirements-other.lock")]
    assert len(other) == 1 and "--only-binary" in other[0][0] and "--no-build-isolation" not in other[0][0]
    assert other[0][1]["TMPDIR"] == str(root / ".tmp-other") and not (root / ".tmp-other").exists()
    assert mv.environment_python(root, "other").is_file()
    data = mv.read_manifest(root)
    # Pandemonium's is recorded under its own part's "environment", as on a volume filled before a
    # part could carry more than one; under the other part's "environments" with that part's own.
    assert data["parts"]["pandemonium"]["environment"] == data["parts"]["pair"]["environments"][mv.PANDEMONIUM]
    assert set(data["parts"]["pair"]["environments"]) == {mv.PANDEMONIUM, "other"}
    assert data["parts"]["pair"]["bytes"] == sum(r["bytes"] for r in data["parts"]["pair"]["environments"].values())
    assert mv.problems(root, [alone, pair]) == [] and mv.lacking(root, [alone, pair], []) == []
    assert mv.main(["verify", "--into", str(root)]) == 0

    pip.calls.clear()
    mv.fetch(root, [alone, pair])
    assert pip.calls == []

    # Both parts' entries must name the one listing of the folder they share.
    data["parts"]["pair"]["environments"][mv.PANDEMONIUM]["listing"] = "0" * 64
    mv.save_manifest(root, data)
    assert any("not the listing the manifest names under pair" in p for p in mv.problems(root, [alone, pair]))


def test_only_the_environment_whose_lock_changed_is_made_again(tmp_path, monkeypatch, two):
    Pip(monkeypatch)
    alone, pair = two
    root = tmp_path / "volume"
    mv.fetch(root, [alone, pair])

    mv.environments()["other"].lock.write_text(OTHER_LOCK.replace("5.27.1", "5.28.0"))
    assert mv.lacking(root, [alone, pair], []) == ["pair"]
    pip = Pip(monkeypatch)
    mv.fetch(root, [alone, pair])
    assert venvs(pip) == [str(root / "other" / "venv")]
    assert mv.lacking(root, [alone, pair], []) == [] and mv.problems(root, [alone, pair]) == []

    # The one both carry, made again for one of them: every part that carries it waits meanwhile,
    # and the other part, filled afterwards, makes neither of its environments again.
    lock = tmp_path / "lock3"
    lock.write_text(TINY_LOCK.replace("tinytorch==2.14.1", "tinytorch==2.15.0"))
    monkeypatch.setattr(mv, "LOCK", lock)
    pip = Pip(monkeypatch)
    mv.fetch(root, [alone])
    assert venvs(pip) == [str(root / mv.PANDEMONIUM / "venv")]
    assert mv.lacking(root, [alone, pair], []) == ["pair"]
    pip.calls.clear()
    mv.fetch(root, [pair])
    assert pip.calls == [] and mv.lacking(root, [alone, pair], []) == [] and mv.problems(root, [alone, pair]) == []


def test_a_bundle_of_parts_that_share_an_environment(tmp_path, monkeypatch, two):
    Pip(monkeypatch)
    alone, pair = two
    volume = tmp_path / "volume"
    mv.fetch(volume, [alone, pair])
    stale = mv.site_packages(volume / "other") / "left_from_before.py"
    stale.write_text("")
    out = mv.bundle(tmp_path / "carry" / "models.tar", [alone, pair])
    with tarfile.open(out) as tar:
        assert {Path(n).parts[0] for n in tar.getnames()} == {mv.MANIFEST, mv.HF, mv.PANDEMONIUM, "other"}

    chosen, _ = mv.unpack(str(out), volume)
    assert chosen == [alone, pair] and not stale.exists()
    assert mv.problems(volume, [alone, pair]) == [] and mv.lacking(volume, [alone, pair], []) == []
    assert not [p for p in volume.iterdir() if p.name.startswith((".staging", ".pandemonium-old", ".other-old"))]


def test_an_environment_is_of_the_code_it_was_made_with(tmp_path, monkeypatch, environment):
    Pip(monkeypatch)
    root = tmp_path / "volume"
    fill(root, environment)
    made = mv.recorded_environment(root)
    assert made["archives"] == [mv.CODE.sha256] and mv.environment_current(made, mv.pandemonium_environment())
    # Another archive of the code than the image pins (a new commit's) is another environment.
    code = mv.CODE
    monkeypatch.setattr(mv, "CODE", mv.Download(code.url, code.size, "f" * 64, code.name))
    assert not mv.environment_current(made, mv.pandemonium_environment())
    assert mv.lacking(root, [environment], []) == ["pandemonium"]
    assert any("other code than this image pins" in p for p in mv.problems(root, [environment]))
    monkeypatch.setattr(mv, "CODE", code)

    # A volume filled before records named the code's archives: its record names the commit of
    # Pandemonium's code, which is this image's.
    folder = root / mv.PANDEMONIUM
    listing = json.loads((folder / mv.LISTING).read_text())
    del listing["archives"]
    (folder / mv.LISTING).write_text(json.dumps(listing, separators=(",", ":"), sort_keys=True) + "\n")
    data = mv.read_manifest(root)
    del data["parts"]["pandemonium"]["environment"]["archives"]
    data["parts"]["pandemonium"]["environment"]["listing"] = mv.sha256(folder / mv.LISTING)
    mv.save_manifest(root, data)
    assert data["parts"]["pandemonium"]["environment"]["code"] == listing["code"] == mv.CODE_COMMIT
    assert mv.lacking(root, [environment], []) == [] and mv.problems(root, [environment]) == []
    # (The review of wave 6: such a record was taken at its lock's word alone.) An image that pins
    # another commit of the code, with the same lock, makes it again.
    monkeypatch.setattr(mv, "CODE_COMMIT", "f" * 40)
    monkeypatch.setattr(mv, "CODE", mv.Download(code.url.replace(listing["code"], "f" * 40), code.size, "e" * 64, code.name))
    assert not mv.environment_current(mv.recorded_environment(root), mv.pandemonium_environment())
    assert mv.lacking(root, [environment], []) == ["pandemonium"]
    assert any("other code than this image pins" in p for p in mv.problems(root, [environment]))


# ---- Locks with PyTorch's own builds, and code with a patch ----

#: A lock in the shape docker/hybrid-lock.sh writes: PyTorch's build from PyTorch's index, what the
#: packages that come as source are built with, and one of those.
INDEXED_LOCK = """# a lock of the tests' own
tinytorch==2.13.0+cu130 \\
    --hash=sha256:{a}
    # from https://download.pytorch.org/whl/cu130
setuptools==81.0.0 \\
    --hash=sha256:{b}
    # from https://pypi.org/simple
cython==3.2.8 \\
    --hash=sha256:{c}
    # from https://pypi.org/simple
built-from-source==0.4.2 \\
    --hash=sha256:{d}
    # from https://pypi.org/simple
pip==26.1.2 \\
    --hash=sha256:{e}
    # from https://pypi.org/simple
""".format(a="7" * 64, b="8" * 64, c="9" * 64, d="a" * 64, e="b" * 64)


def test_pytorchs_builds_come_from_its_index_and_the_rest_after_what_builds_them(tmp_path):
    def lock(text: str) -> dict:
        path = tmp_path / f"{len(text)}.lock"
        path.write_text(text)
        return mv.lock_entries(path)

    entries = lock(INDEXED_LOCK)
    assert entries["tinytorch"]["index"] == "https://download.pytorch.org/whl/cu130"
    assert mv.install_steps(entries, ("setuptools", "cython")) == [
        ("https://download.pytorch.org/whl/cu130", ["tinytorch"], ["--only-binary", ":all:"]),
        ("https://pypi.org/simple", ["setuptools", "cython"], ["--only-binary", ":all:"]),
        ("https://pypi.org/simple", ["built-from-source", "pip"], ["--no-build-isolation", "--prefer-binary"]),
    ]
    # With nothing to build with, everything comes built; a lock of PyPI's alone is one step.
    assert [options for _, _, options in mv.install_steps(entries)] == [["--only-binary", ":all:"]] * 2
    pypi = lock(OTHER_LOCK)
    assert mv.install_steps(pypi) == [("https://pypi.org/simple", ["tinytransformers"], ["--only-binary", ":all:"])]


ORIGINAL = b"".join(f"line {n}\n".encode() for n in range(1, 31))


def a_patch(*hunks: str, name: str = "src/model.py") -> bytes:
    return (f"diff --git a/{name} b/{name}\nindex 16f5fb8..1d57a38 100644\n--- a/{name}\n+++ b/{name}\n" + "".join(hunks)).encode()


def test_a_patch_is_applied_exactly_or_not_at_all(tmp_path):
    folder = tmp_path / "code"
    (folder / "src").mkdir(parents=True)
    (folder / "src" / "model.py").write_bytes(ORIGINAL)
    (folder / "src" / "other.py").write_bytes(b"keep\n")
    patch = a_patch("@@ -2,3 +2,4 @@\n line 2\n-line 3\n+line three\n+line 3.5\n line 4\n",
                    "@@ -20,0 +22,1 @@\n+after twenty\n",  # put in after line 20, nothing taken out
                    "@@ -29,2 +30,1 @@\n line 29\n-line 30\n")
    assert mv.apply_patch(folder, patch) == ["src/model.py"]
    want = ORIGINAL.replace(b"line 3\n", b"line three\nline 3.5\n").replace(b"line 20\n", b"line 20\nafter twenty\n")
    assert (folder / "src" / "model.py").read_bytes() == want.replace(b"line 30\n", b"")
    assert (folder / "src" / "other.py").read_bytes() == b"keep\n"

    # Code the patch wasn't made for: nothing is changed.
    (folder / "src" / "model.py").write_bytes(ORIGINAL)
    for wrong, said in ((a_patch("@@ -2,3 +2,3 @@\n line 2\n-line 33\n+line three\n line 4\n"), "doesn't match"),
                        (a_patch("@@ -3,3 +3,3 @@\n line 2\n-line 3\n+line three\n line 4\n"), "doesn't match"),
                        (a_patch("@@ -2,3 +2,3 @@\n line 2\n-line 3\n"), "shorter than its header"),
                        (a_patch("@@ -1 +1 @@\n-x\n+y\n", name="src/new.py"), "isn't there"),
                        (b"--- /dev/null\n+++ b/src/new.py\n@@ -0,0 +1 @@\n+new\n", "adds, removes or renames"),
                        (a_patch("@@ -1 +1 @@\n-x\n+y\n", name="../outside.py"), "outside the folder")):
        with pytest.raises(ValueError, match=said):
            mv.apply_patch(folder, wrong)
        assert (folder / "src" / "model.py").read_bytes() == ORIGINAL


@pytest.fixture
def patched(tmp_path, monkeypatch, environment):
    """An environment whose code is patched and given a file, both from Pandemonium's archive (as
    SE-DiCoW's is from BUT's benchmark), and whose lock has PyTorch's build from PyTorch's index."""
    code_dir = "TS-ASR-Whisper-" + "0" * 40
    upstream = tmp_path / "upstream" / "code.tar.gz"
    upstream.parent.mkdir()
    with tarfile.open(upstream, "w:gz") as tar:
        for name, data in ((f"{code_dir}/src/model.py", ORIGINAL), (f"{code_dir}/configs/decode/greedy.yaml", b"beam: 1\n")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    patch = a_patch("@@ -2,3 +2,3 @@\n line 2\n-line 3\n+line three\n line 4\n")
    settings = b"decoding: greedy\n"
    with tarfile.open(upstream.parent / "pandemonium.tar.gz", "w:gz") as tar:
        for name, data in ((f"{mv.CODE_DIR}/demo/pipeline.py", b"# the pipeline\n"),
                           (f"{mv.CODE_DIR}/benchmark/systems/dicow/ts.patch", patch),
                           (f"{mv.CODE_DIR}/benchmark/systems/dicow/bench.yaml", settings)):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    theirs = upstream.parent / "pandemonium.tar.gz"
    pandemonium = mv.Download(theirs.as_uri(), theirs.stat().st_size, mv.sha256(theirs), "Pandemonium.tar.gz")
    archive = mv.Download(upstream.as_uri(), upstream.stat().st_size, mv.sha256(upstream), f"{code_dir}.tar.gz")
    code = mv.Code(archive, code_dir, "src", "audiocool-ts-asr-whisper.pth",
                   patches=(mv.Member(pandemonium, f"{mv.CODE_DIR}/benchmark/systems/dicow/ts.patch", sha(patch)),),
                   patched=(("src/model.py", sha(ORIGINAL.replace(b"line 3\n", b"line three\n"))),),
                   adds=((mv.Member(pandemonium, f"{mv.CODE_DIR}/benchmark/systems/dicow/bench.yaml", sha(settings)),
                          "configs/decode/bench.yaml"),))
    lock = tmp_path / "lock" / "requirements-patched.lock"
    lock.write_text(INDEXED_LOCK)
    made = mv.Environment("patched", "the patched environment", lock, (code,), 1000, 1000, first=("setuptools", "cython"))
    known = mv.environments
    monkeypatch.setattr(mv, "environments", lambda: known() | {"patched": made})
    part = mv.Part("patched", "a stand-in", (), environments=("patched",))
    monkeypatch.setattr(mv, "parts", lambda: {"pandemonium": environment, "patched": part})
    return part, made


def test_code_is_patched_and_given_its_files_as_its_setup_script_does(tmp_path, monkeypatch, patched):
    pip = Pip(monkeypatch)
    part, environment = patched
    root = tmp_path / "volume"
    mv.fetch(root, [part])

    installs = [c for c, _ in pip.calls if "install" in c]
    assert [c[c.index("--index-url") + 1] for c in installs] == [
        "https://download.pytorch.org/whl/cu130", "https://pypi.org/simple", "https://pypi.org/simple"]
    assert pip.requirements[0].startswith("tinytorch==2.13.0+cu130 ") and "--no-build-isolation" in installs[2]
    # pip stays where the lock has it.
    assert not [c for c, _ in pip.calls if "uninstall" in c] and "pip" in mv.installed(root / "patched")
    code = root / "patched" / environment.code[0].folder
    assert (code / "src" / "model.py").read_bytes() == ORIGINAL.replace(b"line 3\n", b"line three\n")
    assert (code / "configs" / "decode" / "bench.yaml").read_bytes() == b"decoding: greedy\n"
    assert (code / "configs" / "decode" / "greedy.yaml").read_bytes() == b"beam: 1\n"
    site = mv.site_packages(root / "patched")
    assert (site / (site / "audiocool-ts-asr-whisper.pth").read_text().strip() / "model.py").is_file()
    made = mv.recorded_environment(root, "patched")
    assert made["archives"] == mv.archives(environment) and len(made["archives"]) == 3
    assert mv.problems(root, [part]) == [] and mv.lacking(root, [part], []) == []

    # A patch that makes another file than the one pinned is refused, and the part stays unlisted.
    wrong = mv.Code(**{**environment.code[0].__dict__, "patched": (("src/model.py", "0" * 64),)})
    known = mv.environments
    monkeypatch.setattr(mv, "environments", lambda: known() | {"patched": mv.Environment(
        **{**environment.__dict__, "code": (wrong,)})})
    other = tmp_path / "volume2"
    with pytest.raises(RuntimeError, match="once patched, the file pinned"):
        mv.fetch(other, [part])
    assert "patched" not in mv.read_manifest(other)["parts"] and not (other / ".tmp-patched").exists()
