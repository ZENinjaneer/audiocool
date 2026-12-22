"""Writes a package of everything AudioCool's multi-user server needs on a network without the
internet, from the checkout it is run from (deploy/airgap/README.md says what is in it and how
it is used on the other side):

    python3 -I deploy/airgap/pack.py --out DIR --server-cpu IMAGE --server-cuda IMAGE \\
        --parts PART,... --speech REPO@REVISION [--speech ...] \\
        [--models-from VOLUME] [--hf-cache HUB] [--steps STEP,...] [--with-changes] [--gentle]

- ``images/``: one archive per image (``docker save``), each with its SHA-256, and
  ``images.tsv``, which says of each the reference the kind scripts and the manifests pin it by,
  the name the archive loads it under and its ID. An image saved by docker loses the digest it was
  pulled by, so a manifest that names ``image@sha256:...`` would find nothing in a cluster that
  can't pull: the package's scripts name each image by the name its archive holds and check that
  what is loaded has the ID recorded here (env.sh, ``AUDIOCOOL_KIND_PACKAGE``). The ID is the
  digest of the image's configuration, which names every layer by the digest of its content.
- ``charts/``: the chart, packaged (``helm package``); it has no dependencies, which is checked,
  and it is linted and rendered with no network at all.
- ``manifests/``: what deploy/kind/up.sh fetches (ingress-nginx's, NVIDIA's device plugin's), at
  the versions env.sh pins, each checked against the SHA-256 it pins.
- ``tools/``: kind, kubectl and helm for linux/amd64, each checked against the checksum its
  publisher gives (and kind against env.sh's pin too), with their licences.
- ``models/``: bundles of models (``model_volume unpack`` takes them), one per part of the models
  volume and one per speech model (with its aligner, for Qwen3-ASR), each with its ``.sha256``,
  of the parts and speech models chosen (--parts, --speech: which go in is always said, and
  nothing else is left in the folder);
  one larger than 12 GB in pieces of at most 12 GB (``cat NAME.tar.??? > NAME.tar``). They are
  made in the server's cuda image (bundle_models.py) from a filled models volume (--models-from)
  or a Hugging Face cache (--hf-cache), with no network; a part neither has is downloaded only
  with --download.
- ``source/``: the repository at the commit (``git archive``), or with --with-changes the files
  of the checkout as they are (tracked and new, not ignored), said so in the README.
- ``licenses/``: the licence files of the images' projects, as their repositories have them at
  the versions packaged, where they could be fetched.
- ``charts/values-package.yaml``: the chart's values for what the bundles hold (the parts, the
  speech models, the bundles carried in), an example to start from, with phone pairing off
  (``app.pairing: false``).
- ``README.md`` and ``SHA256SUMS`` (over everything).

The steps (--steps; all by default, in this order): source, tools, manifests, chart, images,
models, finish (README, SHA256SUMS and the scan for anything private). A step run again
replaces what it wrote. The scan looks through every text file of the package, and the names
and small text files in its archives, for this machine's and this account's names and paths and
for anything shaped like a key; what it finds goes to --scan-report (outside the package), and a
find fails the step. It keeps, and reports with the reason, what is public or others': the
repository's files as the commit has them, and in others' packages (the images' layers, the
Python environments) their test keys and the machine's one-word name used as a word.
"""

from __future__ import annotations

import argparse
import datetime
import getpass
import hashlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
KIND_DIR = REPO / "deploy" / "kind"
CHART_DIR = REPO / "deploy" / "helm" / "audiocool"

#: Helm, which the kind setup doesn't pin: the release the chart's tests were run with (Helm 4,
#: deploy/helm/audiocool/README.md).
HELM_VERSION = "v4.3.3"
#: The largest file of the package: a bundle larger than this is written in pieces.
PIECE_BYTES = 12_000_000_000
STEPS = ("source", "tools", "manifests", "chart", "images", "models", "finish")
#: What env.sh pins that the package carries.
PINS = ("KIND_VERSION", "KIND_URL", "KIND_SHA256", "NODE_IMAGE", "DEVICE_PLUGIN_URL", "DEVICE_PLUGIN_SHA256",
        "DEVICE_PLUGIN_IMAGE", "HELLO_IMAGE", "GPU_TEST_IMAGE", "INGRESS_URL", "INGRESS_SHA256", "KEYCLOAK_IMAGE")
#: Where the licence of an image's project is, by the image's repository: the GitHub repository,
#: its ref (from the image's tag) and the file.
LICENSES = {
    "registry.k8s.io/ingress-nginx/controller": ("kubernetes/ingress-nginx", "controller-{tag}", "LICENSE"),
    "nvcr.io/nvidia/k8s-device-plugin": ("NVIDIA/k8s-device-plugin", "{tag}", "LICENSE"),
    "quay.io/oauth2-proxy/oauth2-proxy": ("oauth2-proxy/oauth2-proxy", "{tag}", "LICENSE"),
    "quay.io/keycloak/keycloak": ("keycloak/keycloak", "{tag}", "LICENSE.txt"),
    "kindest/node": ("kubernetes/kubernetes", "{tag}", "LICENSE"),
}
IMAGES_TSV = "images.tsv"
MODELS_TSV = "models.tsv"
MANIFESTS_TSV = "manifests.tsv"


def log(*what: object) -> None:
    print(time.strftime("%H:%M:%S"), *what, flush=True)


def run(*command: str, capture: bool = True, env: dict | None = None, timeout: float | None = None) -> str:
    done = subprocess.run(list(command), capture_output=capture, text=True, env=env, timeout=timeout)
    if done.returncode != 0:
        raise SystemExit(f"{' '.join(command[:4])} ... failed ({done.returncode}): {(done.stderr or '').strip()[-800:]}")
    return done.stdout if capture else ""


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(8 << 20):
            h.update(block)
    return h.hexdigest()


def write_sha256(path: Path, digest: str | None = None) -> str:
    """PATH.sha256 beside it, as sha256sum writes it (and model_volume bundle does)."""
    digest = digest or sha256(path)
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n")
    return digest


# ---- What the checkout pins ----


def env_pins(kind_dir: Path = KIND_DIR) -> dict[str, str]:
    """The pins of env.sh, read by sourcing it as the kind scripts do (with no state folder of
    anybody's, no kind and no package)."""
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("AUDIOCOOL_", "KUBECONFIG", "DOCKER_"))}
    with tempfile.TemporaryDirectory() as tmp:
        clean.update(AUDIOCOOL_KIND_STATE=str(Path(tmp) / "state"), KIND="/bin/false")
        script = f'source "{kind_dir}/env.sh"\n' + "".join(f'printf "%s\\t%s\\n" {name} "${name}"\n' for name in PINS)
        out = run("bash", "-c", script, env=clean)
    pins = dict(line.split("\t", 1) for line in out.splitlines() if "\t" in line)
    missing = [name for name in PINS if not pins.get(name)]
    if missing:
        raise SystemExit(f"env.sh doesn't pin {', '.join(missing)}")
    return pins


IMAGE_LINE = re.compile(r"""^\s*(?:-\s*)?image:\s*["']?([^"'\s]+)["']?\s*$""", re.M)


def manifest_images(text: str) -> list[str]:
    """The images a manifest names (its ``image:`` lines), each once, in order."""
    return list(dict.fromkeys(IMAGE_LINE.findall(text)))


def split_ref(ref: str) -> tuple[str, str | None, str | None]:
    """An image reference's repository, tag and digest (either may be None)."""
    name, _, digest = ref.partition("@")
    last = name.rsplit("/", 1)[-1]
    if ":" in last:
        name, tag = name.rsplit(":", 1)
    else:
        tag = None
    return name, tag, digest or None


def chart_images(helm: str, chart: Path = CHART_DIR) -> list[str]:
    """The images the chart's templates name, but for the server's own: rendered with every
    option on (ci/full-values.yaml)."""
    rendered = run(helm, "template", "ac", str(chart), "-f", str(chart / "ci" / "full-values.yaml"))
    return [ref for ref in manifest_images(rendered) if not split_ref(ref)[0].endswith("audiocool-desktop")]


def archive_name(ref: str) -> str:
    """The file an image is saved in, named for it."""
    repo, tag, digest = split_ref(ref)
    stem = repo.replace("/", "_") + "_" + (tag or (digest or "").replace("sha256:", "sha256-")[:19])
    return re.sub(r"[^A-Za-z0-9._-]", "-", stem) + ".tar"


# ---- Downloads ----


def fetch(url: str, dest: Path, digest: str | None = None, tries: int = 4) -> str:
    """Downloads url into dest (by way of a .part file); checks its SHA-256 if one is given, and
    returns it."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    for attempt in range(1, tries + 1):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "audiocool-pack"})
            with urllib.request.urlopen(request, timeout=120) as r, open(part, "wb") as f:
                shutil.copyfileobj(r, f, 8 << 20)
            break
        except OSError as e:
            if attempt == tries:
                raise SystemExit(f"{url}: {e}") from e
            time.sleep(5 * attempt)
    got = sha256(part)
    if digest is not None and got != digest:
        part.unlink()
        raise SystemExit(f"{url} is not the file pinned: its SHA-256 is {got}, not {digest}")
    part.replace(dest)
    return got


def published_sha256(text: str, name: str | None = None) -> str:
    """The SHA-256 a publisher's checksum file gives: its only one, or the one for name."""
    found = re.findall(r"\b([0-9a-f]{64})\b(?:\s+\*?(\S+))?", text)
    for digest, file in found:
        if name is None or file in (None, "", name) or Path(file).name == name:
            return digest
    raise SystemExit(f"no SHA-256 for {name} in a checksum file")


def licence_name(text: str) -> str:
    """The licence a licence file is, where its first lines say it plainly."""
    head = " ".join(text.split()[:40])
    if re.search(r"Apache License,? Version 2\.0", head) or ("Apache License" in head and "Version 2.0" in head):
        return "Apache-2.0"
    if re.match(r"(The )?MIT License", head):
        return "MIT"
    return "see the file"


# ---- Steps ----


class Package:
    def __init__(self, out: Path, gentle: bool = False):
        self.out = out
        self.gentle = gentle
        self.sums_known: dict[str, str] = {}
        out.mkdir(parents=True, exist_ok=True)

    def path(self, *parts: str) -> Path:
        return self.out.joinpath(*parts)

    def fresh(self, folder: str) -> Path:
        path = self.path(folder)
        if path.exists():
            shutil.rmtree(path)
        path.mkdir(parents=True)
        return path

    def note(self, path: Path, digest: str) -> None:
        self.sums_known[path.relative_to(self.out).as_posix()] = digest

    # -- source --

    def source(self, with_changes: bool) -> dict:
        folder = self.fresh("source")
        commit = run("git", "-C", str(REPO), "rev-parse", "HEAD").strip()
        dirty = run("git", "-C", str(REPO), "status", "--porcelain", "--untracked-files=normal").strip()
        prefix = f"audiocool-{commit[:12]}"
        out = folder / f"{prefix}.tar.gz"
        if dirty and not with_changes:
            raise SystemExit("the checkout has changes that aren't committed: commit them, or --with-changes to "
                             "package the files as they are (the README says so)")
        if not dirty:
            run("git", "-C", str(REPO), "archive", "--format=tar.gz", f"--prefix={prefix}/", "-o", str(out), "HEAD")
        else:
            names = run("git", "-C", str(REPO), "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
            with tarfile.open(out, "w:gz") as tar:
                for name in sorted(n for n in names if n):
                    path = REPO / name
                    if path.is_symlink() or path.is_file():
                        info = tar.gettarinfo(str(path), arcname=f"{prefix}/{name}")
                        info.uid = info.gid = 0
                        info.uname = info.gname = ""
                        if info.isreg():
                            with open(path, "rb") as f:
                                tar.addfile(info, f)
                        else:
                            tar.addfile(info)
        self.note(out, write_sha256(out))
        record = {"commit": commit, "changes": bool(dirty), "file": out.name, "folder": prefix}
        (folder / "source.json").write_text(json.dumps(record, indent=2) + "\n")
        log("source:", out.name, "(with the checkout's changes)" if dirty else "")
        return record

    # -- tools --

    def tools(self, pins: dict[str, str]) -> None:
        folder = self.fresh("tools")
        (folder / "checksums").mkdir()
        (folder / "licenses").mkdir()
        kubernetes = split_ref(pins["NODE_IMAGE"])[1]  # the node image's tag: v1.35.8
        # kind: env.sh's pin, and the checksum its release gives.
        kind_sums = folder / "checksums" / "kind-linux-amd64.sha256sum"
        fetch(pins["KIND_URL"] + ".sha256sum", kind_sums)
        if published_sha256(kind_sums.read_text(), "kind-linux-amd64") != pins["KIND_SHA256"]:
            raise SystemExit("kind's release gives another SHA-256 than env.sh pins")
        fetch(pins["KIND_URL"], folder / "kind", pins["KIND_SHA256"])
        fetch(f"https://raw.githubusercontent.com/kubernetes-sigs/kind/{pins['KIND_VERSION']}/LICENSE", folder / "licenses" / "kind-LICENSE")
        # kubectl: the Kubernetes release of the node image.
        base = f"https://dl.k8s.io/release/{kubernetes}/bin/linux/amd64/kubectl"
        kubectl_sums = folder / "checksums" / "kubectl.sha256"
        fetch(base + ".sha256", kubectl_sums)
        fetch(base, folder / "kubectl", published_sha256(kubectl_sums.read_text()))
        fetch(f"https://raw.githubusercontent.com/kubernetes/kubernetes/{kubernetes}/LICENSE", folder / "licenses" / "kubectl-LICENSE")
        # helm: HELM_VERSION, from its release's archive.
        name = f"helm-{HELM_VERSION}-linux-amd64.tar.gz"
        helm_sums = folder / "checksums" / f"{name}.sha256sum"
        fetch(f"https://get.helm.sh/{name}.sha256sum", helm_sums)
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / name
            fetch(f"https://get.helm.sh/{name}", archive, published_sha256(helm_sums.read_text(), name))
            with tarfile.open(archive) as tar:
                for member, dest in (("linux-amd64/helm", folder / "helm"), ("linux-amd64/LICENSE", folder / "licenses" / "helm-LICENSE")):
                    with tar.extractfile(member) as src, open(dest, "wb") as f:
                        shutil.copyfileobj(src, f)
            (folder / "checksums" / "helm.from-archive").write_text(
                f"helm and licenses/helm-LICENSE are linux-amd64/helm and linux-amd64/LICENSE of {name}, "
                f"whose SHA-256 is in {name}.sha256sum\n")
        for tool in ("kind", "kubectl", "helm"):
            (folder / tool).chmod(0o755)
        versions = {"kind": pins["KIND_VERSION"], "kubectl": kubernetes, "helm": HELM_VERSION}
        for tool, version in versions.items():
            said = run(str(folder / tool), *({"kind": ["version"], "kubectl": ["version", "--client"], "helm": ["version", "--short"]}[tool]))
            if version not in said:
                raise SystemExit(f"tools/{tool} says {said.strip()!r}, not {version}")
        (folder / "versions.json").write_text(json.dumps(versions, indent=2) + "\n")
        log("tools:", versions)

    # -- manifests --

    def manifests(self, pins: dict[str, str]) -> None:
        folder = self.fresh("manifests")
        lines = ["# file\turl\tsha256"]
        for url, digest in ((pins["INGRESS_URL"], pins["INGRESS_SHA256"]), (pins["DEVICE_PLUGIN_URL"], pins["DEVICE_PLUGIN_SHA256"])):
            parts = url.split("/")
            # raw.githubusercontent.com/OWNER/REPO/REF/...: named REPO-REF-FILE.
            name = f"{parts[4]}-{parts[5]}-{parts[-1]}" if "raw.githubusercontent.com" in url else parts[-1]
            fetch(url, folder / name, digest)
            self.note(folder / name, digest)
            lines.append(f"{name}\t{url}\t{digest}")
        (folder / MANIFESTS_TSV).write_text("\n".join(lines) + "\n")
        log("manifests:", ", ".join(line.split("\t")[0] for line in lines[1:]))

    # -- chart --

    def chart(self, helm: str) -> dict:
        folder = self.fresh("charts")
        chart_yaml = (CHART_DIR / "Chart.yaml").read_text()
        if re.search(r"^dependencies:", chart_yaml, re.M) or (CHART_DIR / "charts").exists() or (CHART_DIR / "Chart.lock").exists():
            raise SystemExit("the chart has dependencies: the package would need them too")
        with tempfile.TemporaryDirectory() as tmp:
            env = offline_helm_env(Path(tmp))
            run(helm, "package", str(CHART_DIR), "-d", str(folder), env=env)
            (tgz,) = folder.glob("audiocool-*.tgz")
            with tarfile.open(tgz) as tar:
                names = tar.getnames()
            if any(n.startswith("audiocool/charts/") for n in names):
                raise SystemExit(f"{tgz.name} holds charts of others")
            # Linted and rendered from the archive alone, with no network and no repository.
            values = str(CHART_DIR / "ci" / "full-values.yaml")
            no_net = offline_prefix(helm)
            run(*no_net, helm, "lint", str(tgz), "-f", values, env=env)
            rendered = run(*no_net, helm, "template", "ac", str(tgz), "-f", values, env=env)
            deps = run(*no_net, helm, "dependency", "list", str(tgz), env=env)
        self.note(tgz, write_sha256(tgz))
        version = re.search(r"^version:\s*(\S+)", chart_yaml, re.M).group(1)
        app = re.search(r'^appVersion:\s*"?([^"\s]+)', chart_yaml, re.M).group(1)
        record = {"file": tgz.name, "version": version, "appVersion": app, "documents": rendered.count("\n---"),
                  "offline": " ".join(no_net) or "proxies pointed nowhere", "dependencies": deps.strip().replace(str(tgz), tgz.name)}
        (folder / "chart.json").write_text(json.dumps(record, indent=2) + "\n")
        log("chart:", tgz.name, f"linted and rendered with no network ({record['offline']}), {record['documents']} documents")
        return record

    # -- images --

    def images(self, pins: dict[str, str], server: dict[str, str], helm: str) -> list[dict]:
        folder = self.fresh("images")
        wanted: list[tuple[str, str]] = [(pins["NODE_IMAGE"], "docker"), (pins["HELLO_IMAGE"], "docker"),
                                         (pins["GPU_TEST_IMAGE"], "docker"), (pins["DEVICE_PLUGIN_IMAGE"], "node-gpu"),
                                         (pins["KEYCLOAK_IMAGE"], "node")]
        listed = self.path("manifests", MANIFESTS_TSV)
        manifest = next((self.path("manifests", m["file"]) for m in read_tsv(listed) if m["url"] == pins["INGRESS_URL"]),
                        None) if listed.exists() else None
        if manifest is None:
            raise SystemExit("the manifests step comes first: the images ingress-nginx's manifest names are packaged too")
        wanted += [(ref, "node") for ref in manifest_images(manifest.read_text())]
        wanted += [(ref, "node") for ref in chart_images(helm)]
        wanted += [(ref, f"server-{flavour}") for flavour, ref in server.items()]
        records = []
        for ref, use in dict.fromkeys(wanted):
            records.append(self.image(folder, ref, use))
        write_tsv(folder / IMAGES_TSV, IMAGE_KEYS, [{k: str(r[k]) for k in IMAGE_KEYS} for r in records])
        return records

    def image(self, folder: Path, ref: str, use: str) -> dict:
        repo, tag, digest = split_ref(ref)
        local = f"{repo}@{digest}" if digest else ref
        if subprocess.run(["docker", "image", "inspect", local], capture_output=True).returncode != 0:
            if use.startswith("server"):
                raise SystemExit(f"{ref} isn't in this docker: build it first (desktop/Dockerfile)")
            log("pulling", local)
            run("docker", "pull", "--platform", "linux/amd64", local, capture=False)
        info = json.loads(run("docker", "image", "inspect", local))[0]
        if info.get("Architecture") != "amd64" or info.get("Os") != "linux":
            raise SystemExit(f"{ref} is {info.get('Os')}/{info.get('Architecture')}, not linux/amd64")
        name = f"{repo}:{tag}" if tag else None
        registry = digest or next((d.split("@", 1)[1] for d in info.get("RepoDigests") or [] if d.startswith(repo + "@")), "")
        out = folder / archive_name(ref)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            saved = Path(tmp) / "saved.tar"
            run("docker", "save", "-o", str(saved), local)
            got = named_archive(saved, out, name)
        if got != info["Id"]:
            raise SystemExit(f"{out.name} holds {got}, not {ref}'s {info['Id']}")
        self.note(out, write_sha256(out))
        log("image:", ref, "->", out.name, f"({out.stat().st_size / 1e9:.2f} GB, {info['Id'][:19]})")
        return {"file": out.name, "pinned": ref, "name": name or "-", "id": info["Id"], "use": use,
                "registry": registry or "-", "bytes": out.stat().st_size}

    # -- models --

    def models(self, image: str, volume: Path | None, cache: Path | None, parts: list[str], speech: list[str],
               download: bool, only: list[str] | None = None) -> list[dict]:
        folder = self.path("models")
        folder.mkdir(exist_ok=True)
        facts = image_facts(image)
        everything = bundle_plan(facts, speech, parts)
        # Nothing but the chosen bundles stays in the folder: one made before of something not
        # chosen now goes.
        chosen = {b["name"] for b in everything}
        for old in folder.iterdir():
            if old.name not in (MODELS_TSV, FACTS_JSON) and re.sub(r"\.tar(\.\d{3}|\.sha256)?$", "", old.name) not in chosen:
                log("models: removed", old.name, "(not chosen)")
                shutil.rmtree(old) if old.is_dir() else old.unlink()
        plan = [b for b in everything if not only or b["name"] in only]
        if only and len(plan) != len(set(only)):
            raise SystemExit(f"no bundle called {sorted(set(only) - {b['name'] for b in plan})}: there are {[b['name'] for b in everything]}")
        held = volume_holds(volume) if volume else {"parts": {}, "speech": {}}
        records = []
        for bundle in plan:
            for old in folder.glob(bundle["name"] + ".tar*"):
                old.unlink()
            source = self.bundle_source(bundle, held, volume, cache, download)
            out = folder / f"{bundle['name']}.tar"
            args = ["--out", f"/out/{out.name}", "--check", f"/out/.check-{bundle['name']}", *bundle["parts"]]
            for spec in bundle["speech"]:
                args += ["--speech", spec]
            mounts = ["-v", f"{folder}:/out", "-v", f"{HERE}:/airgap:ro"]
            if source == "volume":
                mounts += ["-v", f"{volume}:/source:ro"]
                args += ["--from", "/source"]
            elif source == "cache":
                mounts += ["-v", f"{cache}:/cache:ro"]
                args += ["--from-cache", "/cache"]
            command = ["docker", "run", "--rm", "--name", "audiocool-pack-models", "--user", "0",
                       "-e", "HF_HUB_OFFLINE=0", "-e", "CUDA_VISIBLE_DEVICES=", *mounts]
            if source != "download":
                command += ["--network", "none"]
            command += ["--entrypoint", "ionice" if self.gentle else "python", image]
            command += (["-c3", "nice", "-n", "10", "python"] if self.gentle else []) + ["-P", "/airgap/bundle_models.py", *args]
            log("models:", bundle["name"], f"from the {source}:", ", ".join(bundle["parts"] + bundle["speech"]))
            run(*command, capture=False)
            digest = out.with_name(out.name + ".sha256").read_text().split()[0]
            size = out.stat().st_size
            pieces = split(out, digest) if size > PIECE_BYTES else [(out, digest)]
            for path, piece_digest in pieces:
                self.note(path, piece_digest)
            self.note(out.with_name(out.name + ".sha256"), sha256(out.with_name(out.name + ".sha256")))
            records.append({"file": out.name, "pieces": len(pieces) if len(pieces) > 1 else 0, "parts": bundle["parts"],
                            "speech": bundle["speech"], "bytes": size, "sha256": digest, "from": source})
        existing = read_tsv(folder / MODELS_TSV) if (folder / MODELS_TSV).exists() else []
        done = {r["file"] for r in records}
        # Bundles made before (--bundles) stay, if chosen and still there.
        kept = [r for r in existing if r["file"] not in done and r["file"].removesuffix(".tar") in chosen
                and ((folder / r["file"]).exists() or (folder / (r["file"] + ".000")).exists())]
        missing = chosen - {f.removesuffix(".tar") for f in done} - {r["file"].removesuffix(".tar") for r in kept}
        if missing:
            raise SystemExit(f"no bundle of {sorted(missing)} in {folder}: the models step makes them (without --bundles)")
        rows = kept + [
            {"file": r["file"], "pieces": str(r["pieces"]), "parts": ",".join(r["parts"]) or "-",
             "speech": ",".join(r["speech"]) or "-", "bytes": str(r["bytes"]), "sha256": r["sha256"]} for r in records]
        order = [b["name"] + ".tar" for b in everything]
        rows.sort(key=lambda r: order.index(r["file"]) if r["file"] in order else len(order))
        write_tsv(folder / MODELS_TSV, MODEL_KEYS, rows)
        (folder / FACTS_JSON).write_text(json.dumps(facts, indent=2) + "\n")
        return records

    @staticmethod
    def bundle_source(bundle: dict, held: dict, volume: Path | None, cache: Path | None, download: bool) -> str:
        in_volume = (all(held["parts"].get(p) for p in bundle["parts"])
                     and all(held["speech"].get(s.split("@")[0]) == s.split("@")[1] for s in bundle["speech"]))
        if volume and in_volume:
            return "volume"
        light = not any(bundle["heavy"])
        if cache and light and all((cache / ("models--" + s.split("@")[0].replace("/", "--")) / "snapshots" / s.split("@")[1]).is_dir()
                                   for s in bundle["speech"]) and not bundle["parts"]:
            return "cache"
        if download:
            return "download"
        raise SystemExit(f"neither the volume nor the cache has {bundle['name']} ({', '.join(bundle['parts'] + bundle['speech'])}): "
                         "--download fetches it")

    # -- finish --

    def finish(self, report: Path | None, private: list[str]) -> list[str]:
        write_values(self)
        write_readme(self)
        source = self.out / "source" / "source.json"
        public = committed_blobs(json.loads(source.read_text())["commit"]) if source.exists() else {}
        result = Scan(private_words(private), short_host_names(), public).package(self.out)
        if report:
            report.write_text(result.report())
        self.write_sums()
        log("finish: README.md, SHA256SUMS;", f"the scan found {len(result.found)} things" if result.found else "the scan found nothing",
            f"(and kept {len(result.kept)}, with the reasons in the report)" if result.kept else "")
        return [where for where, _ in result.found]

    def write_sums(self) -> None:
        lines = []
        for path in sorted(p for p in self.out.rglob("*") if p.is_file() and not p.is_symlink()):
            rel = path.relative_to(self.out).as_posix()
            if rel == "SHA256SUMS" or "/.check-" in rel or rel.endswith(".part"):
                continue
            digest = self.sums_known.get(rel) or sha256(path)
            lines.append(f"{digest}  {rel}")
        (self.out / "SHA256SUMS").write_text("\n".join(lines) + "\n")


def offline_prefix(helm: str) -> list[str]:
    """A command that runs helm with no network (a network namespace of its own), where the
    machine lets an account make one and helm runs there (a snap's doesn't); else nothing, and
    helm's proxies point nowhere."""
    prefix = ["unshare", "--net", "--map-root-user"]
    if shutil.which("unshare") and subprocess.run(prefix + [helm, "version"], capture_output=True).returncode == 0:
        return prefix
    return []


def offline_helm_env(tmp: Path) -> dict:
    """helm with no repository, registry login or plugin of anybody's, and no way out."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("HELM_")}
    for name in ("cache", "config", "data"):
        (tmp / name).mkdir(exist_ok=True)
    env.update(HELM_CACHE_HOME=str(tmp / "cache"), HELM_CONFIG_HOME=str(tmp / "config"), HELM_DATA_HOME=str(tmp / "data"),
               HELM_REPOSITORY_CONFIG=str(tmp / "config" / "repositories.yaml"),
               HTTPS_PROXY="http://127.0.0.1:9", HTTP_PROXY="http://127.0.0.1:9", NO_PROXY="")
    return env


def named_archive(saved: Path, out: Path, name: str | None) -> str:
    """Copies docker's archive of an image, naming it ``name`` in both its indexes (docker's
    manifest.json and the OCI index.json, which containerd reads): an image pulled by its digest
    alone has no name in it otherwise. Returns the image's ID as the archive has it."""
    image_id = None
    with tarfile.open(saved) as src, tarfile.open(out.with_name(out.name + ".part"), "w") as dst:
        for member in src:
            data = src.extractfile(member) if member.isreg() else None
            if member.name in ("manifest.json", "index.json"):
                doc = json.loads(data.read())
                if member.name == "manifest.json":
                    if len(doc) != 1:
                        raise SystemExit(f"{saved}: {len(doc)} images in one archive")
                    doc[0]["RepoTags"] = [name] if name else []
                    image_id = "sha256:" + Path(doc[0]["Config"]).name
                else:
                    for entry in doc.get("manifests", []):
                        notes = {k: v for k, v in (entry.get("annotations") or {}).items()
                                 if k not in ("io.containerd.image.name", "org.opencontainers.image.ref.name")}
                        if name:
                            notes["io.containerd.image.name"] = name
                            notes["org.opencontainers.image.ref.name"] = name.rsplit(":", 1)[1]
                        entry["annotations"] = notes
                body = json.dumps(doc, separators=(",", ":")).encode()
                member.size = len(body)
                dst.addfile(member, io.BytesIO(body))
            else:
                dst.addfile(member, data)
    out.with_name(out.name + ".part").replace(out)
    if image_id is None:
        raise SystemExit(f"{saved} has no manifest.json")
    return image_id


def split(path: Path, digest: str) -> list[tuple[Path, str]]:
    """Writes path as pieces of at most PIECE_BYTES (path.000, path.001, ...), checks that
    together they are the whole, and removes the whole. Returns each piece with its SHA-256."""
    whole = hashlib.sha256()
    pieces = []
    with open(path, "rb") as f:
        n = 0
        while True:
            piece = path.with_name(f"{path.name}.{n:03d}")
            h, written = hashlib.sha256(), 0
            with open(piece, "wb") as out:
                while written < PIECE_BYTES and (block := f.read(min(8 << 20, PIECE_BYTES - written))):
                    out.write(block)
                    h.update(block)
                    whole.update(block)
                    written += len(block)
            if written == 0:
                piece.unlink()
                break
            pieces.append((piece, h.hexdigest()))
            n += 1
    if whole.hexdigest() != digest:
        raise SystemExit(f"the pieces of {path.name} aren't the whole")
    path.unlink()
    return pieces


#: The columns of images.tsv: the archive; the reference the kind scripts and manifests name the
#: image by; the name the archive loads it under ("-": none, by its ID only); its ID; what uses it
#: (docker on the machine, the cluster, the cluster with GPUs, or the server); the digest it was
#: pulled by from its registry; the archive's size.
IMAGE_KEYS = ["file", "pinned", "name", "id", "use", "registry", "bytes"]
#: The columns of models.tsv: the bundle; how many pieces (0: one file); the parts and the speech
#: models it holds ("-": none); its size and SHA-256 as one file.
MODEL_KEYS = ["file", "pieces", "parts", "speech", "bytes", "sha256"]
#: What the image says of every part and speech engine it has (image_facts), chosen or not: the
#: README names what isn't in the package from it.
FACTS_JSON = "image-models.json"


def read_tsv(path: Path) -> list[dict]:
    """A table of the package's: its first line names the columns ("# a<TAB>b..."), the rest are rows."""
    head, *lines = path.read_text().splitlines()
    keys = head.lstrip("# ").split("\t")
    return [dict(zip(keys, line.split("\t"))) for line in lines if line and not line.startswith("#")]


def write_tsv(path: Path, keys: list[str], rows: list[dict]) -> None:
    path.write_text("# " + "\t".join(keys) + "\n" + "".join("\t".join(r[k] for k in keys) + "\n" for r in rows))


# ---- Models: what the image has, and what goes in which bundle ----


FACTS = r"""
import json
from audiocool_desktop import model_volume as mv
from audiocool_desktop.engines import default_specs
from audiocool_desktop import summaries
envs = mv.environments()
parts = {p.name: {"bytes": p.size, "repos": [r.repo + "@" + r.revision for r in p.repos], "summaries": p.summaries,
                  "environments": list(p.environments), "what": p.what,
                  "downloads": ([summaries.MODEL.url, summaries.LLAMA.url] if p.summaries else [])
                               + [c.archive.url for name in p.environments for c in envs[name].code]}
         for p in mv.parts().values()}
engines = [{"id": s.id, "name": s.name, "device": s.device, "repos": list(s.repos)} for s in default_specs() if s.repos]
print(json.dumps({"parts": parts, "engines": engines}))
"""


def image_facts(image: str) -> dict:
    """The parts of the models volume and the speech engines, as the image has them."""
    out = run("docker", "run", "--rm", "--network", "none", "-e", "CUDA_VISIBLE_DEVICES=", "--entrypoint", "python", image, "-c", FACTS)
    return json.loads(out.strip().splitlines()[-1])


def bundle_plan(facts: dict, speech: list[str], parts: list[str]) -> list[dict]:
    """The bundles of what is chosen: one per part, and one per speech engine whose models are all
    among those named (Qwen3-ASR with its aligner), one per model left over. A part the image
    hasn't, or a speech model none of its engines loads, is refused."""
    unknown = [name for name in parts if name not in facts["parts"]]
    if unknown:
        raise SystemExit(f"no part {unknown}: the image has {', '.join(facts['parts'])}")
    loaded = {r for engine in facts["engines"] for r in engine["repos"]}
    for spec in speech:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", spec):
            raise SystemExit(f"{spec!r}: a speech model is REPO@REVISION, the revision a commit's 40 hex digits")
        if spec.split("@")[0] not in loaded:
            raise SystemExit(f"{spec!r}: none of the image's engines loads it (they load {', '.join(sorted(loaded))})")
    plan = [{"name": name, "parts": [name], "speech": [], "heavy": [bool(p["summaries"] or p["environments"])]}
            for name, p in facts["parts"].items() if name in parts]
    by_repo = {s.split("@")[0]: s for s in speech}
    taken: set[str] = set()
    for engine in facts["engines"]:
        repos = engine["repos"]
        if all(r in by_repo for r in repos) and not set(repos) <= taken:
            plan.append({"name": engine["id"].removesuffix("-cpu"), "parts": [], "speech": [by_repo[r] for r in repos], "heavy": [False]})
            taken.update(repos)
    for repo, spec in by_repo.items():
        if repo not in taken:
            plan.append({"name": repo.split("/")[-1].lower(), "parts": [], "speech": [spec], "heavy": [False]})
    return plan


def volume_holds(volume: Path) -> dict:
    """What a filled models volume's manifest says it holds: its parts, and its speech models' revisions."""
    data = json.loads((volume / "audiocool-models.json").read_text())
    return {"parts": {name: True for name in data.get("parts", {})},
            "speech": {repo: entry.get("revision") for repo, entry in data.get("speech", {}).items()}}


# ---- The scan ----


# A private key is its header and the key itself after it (a header alone is a program's
# constant: cryptography's ssh.py has one).
KEYS = [re.compile(p) for p in (r"-----BEGIN [A-Z ]*PRIVATE KEY-----\r?\n(?:[A-Za-z0-9-]+: .*\r?\n)*\r?\n?[A-Za-z0-9+/=]{40}", r"\bhf_[A-Za-z0-9]{30,}\b", r"\bsk-ant-[A-Za-z0-9_-]{20,}",
                                r"\bgh[pousr]_[A-Za-z0-9]{30,}\b", r"\bAKIA[0-9A-Z]{16}\b")]


def private_words(extra: list[str]) -> list[str]:
    """This machine's and this account's names and paths, found as the packer runs (none of them
    is written in the repository), and any given."""
    words = {getpass.getuser(), socket.gethostname(), socket.getfqdn(), str(Path.home()), str(REPO)}
    words.update(w for w in extra if w)
    return sorted((w for w in words if len(w) >= 4 and w not in ("localhost", "localhost.localdomain")), key=len, reverse=True)


def short_host_names() -> set[str]:
    """The machine's names that are a single word: in others' files such a word is often just a
    word, so there it counts only where it is written as a host."""
    return {w for w in (socket.gethostname(), socket.getfqdn()) if re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*", w)}


# Where others' packages keep their test keys and their records of hashes.
THIRD_PARTY_FIXTURE = re.compile(r"(^|/)(tests?|testing)/|(^|/)testing_utils\.py$|\.dist-info/RECORD$")


class Scan:
    """What in the package names this machine or account, or looks like a key (found), and what of
    that is kept and why (kept): the repository's own files as the commit has them (it is public),
    and in others' packages (image layers, Python environments) their test keys and the machine's
    one-word name used as a word."""

    def __init__(self, words: list[str], loose: set[str] = frozenset(), public: dict[str, str] | None = None):
        self.words, self.loose, self.public = words, set(loose), public or {}
        self.found: list[tuple[str, str]] = []
        self.kept: list[tuple[str, str, str]] = []

    def text(self, text: str, third_party: bool = False) -> tuple[list[str], list[str]]:
        """The words and the key shapes in text: (ones that count, ones that don't)."""
        hits, kept = [], []
        for w in self.words:
            if w not in text:
                continue
            if third_party and w in self.loose and not re.search(
                    rf"(?<![\w.-]){re.escape(w)}(?=\.[A-Za-z]|:\d)|(?:@|//){re.escape(w)}\b", text):
                kept.append(f"names {w!r}")
            else:
                hits.append(f"names {w!r}")
        for k in KEYS:
            if k.search(text):
                hits.append(f"has something shaped like a key ({k.pattern})")
        return hits, kept

    def record(self, where: str, hits: list[str], kept: list[str], third_party: bool = False, public: str = "") -> None:
        for what in kept:
            self.kept.append((where, what, "the machine's one-word name used as a word, in another project's file"))
        for what in hits:
            if public:
                self.kept.append((where, what, public))
            elif third_party and "key" in what and THIRD_PARTY_FIXTURE.search(where.rsplit(":", 1)[-1]):
                self.kept.append((where, what, "a test key or a record of hashes in another project's package"))
            else:
                self.found.append((where, what))

    def tar(self, tar: tarfile.TarFile, where: str, depth: int = 0, prefix: str = "") -> None:
        public = "the repository's file as the commit has it (the repository is public)"
        folders = {f.rsplit("/", i)[0] for f in self.public for i in range(1, f.count("/") + 1)} if prefix else set()
        for member in tar:
            spot = f"{where}:{member.name}"
            third_party = depth > 0 or "/site-packages/" in member.name
            path = member.name[len(prefix):].rstrip("/") if prefix and member.name.startswith(prefix) else None
            committed = path is not None and (path in self.public or (member.isdir() and path in folders))
            self.record(spot, *self.text(member.name + " " + member.linkname, third_party), third_party,
                        public if committed else "")
            if not member.isreg():
                continue
            if member.size <= 256 * 1024:
                data = tar.extractfile(member).read()
                if b"\0" not in data[:4096]:
                    same = path is not None and self.public.get(path) == git_blob(data)
                    self.record(spot, *self.text(data.decode("utf-8", "replace"), third_party), third_party,
                                public if same else "")
            elif depth == 0 and member.name.startswith("blobs/sha256/"):
                # An image's layer: its names and small text files too.
                try:
                    with tarfile.open(fileobj=tar.extractfile(member), mode="r:*") as layer:
                        self.tar(layer, spot, depth + 1)
                except (tarfile.TarError, OSError, EOFError):
                    pass  # a blob that isn't a layer (a configuration, a manifest)

    def package(self, out: Path) -> "Scan":
        source = json.loads((out / "source" / "source.json").read_text()) if (out / "source" / "source.json").exists() else {}
        for path in sorted(p for p in out.rglob("*") if p.is_file()):
            rel = path.relative_to(out).as_posix()
            if "/.check-" in rel or rel == "SHA256SUMS":
                continue
            self.record(rel, *self.text(rel))
            if re.search(r"\.tar(\.\d{3})?$|\.tgz$|\.tar\.gz$", rel):
                if re.search(r"\.tar\.\d{3}$", rel):
                    if not rel.endswith(".000"):
                        continue
                    with open_pieces(path) as stream, tarfile.open(fileobj=stream, mode="r|") as tar:
                        self.tar(tar, rel)
                else:
                    prefix = source["folder"] + "/" if source and rel == f"source/{source['file']}" else ""
                    try:
                        with tarfile.open(path, mode="r:*") as tar:
                            self.tar(tar, rel, prefix=prefix)
                    except (tarfile.TarError, OSError, EOFError) as e:
                        self.found.append((rel, f"can't be read as an archive to be looked through ({type(e).__name__}: {e})"))
            elif path.stat().st_size <= 4 * 1024 * 1024:
                data = path.read_bytes()
                if b"\0" not in data[:4096]:
                    self.record(rel, *self.text(data.decode("utf-8", "replace")))
        return self

    def report(self) -> str:
        lines = [f"{where}: {what}\n" for where, what in self.found] or ["nothing found\n"]
        if self.kept:
            lines.append(f"\nKept ({len(self.kept)}), with the reason:\n")
            lines += [f"{where}: {what}: {why}\n" for where, what, why in self.kept]
        return "".join(lines)


def git_blob(data: bytes) -> str:
    """Git's name for a file's contents."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def committed_blobs(commit: str) -> dict[str, str]:
    """Each file of the commit, by its path, with git's name for its contents."""
    listing = run("git", "-C", str(REPO), "ls-tree", "-r", "-z", "--full-tree", commit)
    blobs = {}
    for entry in listing.split("\0"):
        if entry:
            meta, path = entry.split("\t", 1)
            blobs[path] = meta.split()[2]
    return blobs


def scan(out: Path, words: list[str], loose: set[str] = frozenset(), public: dict[str, str] | None = None) -> list[tuple[str, str]]:
    """What in the package names this machine or account, or looks like a key, and isn't kept."""
    return Scan(words, loose, public).package(out).found


class open_pieces(io.RawIOBase):
    """A bundle's pieces (NAME.tar.000, .001, ...) read as one file."""

    def __init__(self, first: Path):
        stem = first.name[:-4]
        self.paths = sorted(first.parent.glob(stem + ".[0-9][0-9][0-9]"))
        self.current = None

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        while True:
            if self.current is None:
                if not self.paths:
                    return 0
                self.current = open(self.paths.pop(0), "rb")
            n = self.current.readinto(buffer)
            if n:
                return n
            self.current.close()
            self.current = None

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        if self.current:
            self.current.close()


# ---- README ----


#: What NOTICE and desktop/README.md record of the models' licences, by repository (quoted
#: there; nothing here that they don't say).
#: Who publishes each model and the code a part fetches, and its licence, as NOTICE and
#: desktop/README.md record them (by Hugging Face repository, or the start of an address).
MODEL_SOURCES = {
    "nvidia/parakeet-tdt-0.6b-v3": ("NVIDIA Parakeet TDT 0.6B v3", "NVIDIA",
                                    "not stated in the repository's docs for this model itself; NOTICE quotes Pandemonium's "
                                    "model card calling it \"Parakeet-TDT-0.6b-v3 (CC-BY-4.0, NVIDIA)\""),
    "BUT-FIT/Pandemonium": ("Pandemonium", "BUT Speech@FIT, Brno University of Technology",
                            "CC-BY-4.0, as its model card states; it asks those who use it to cite its paper (NOTICE)"),
    "nvidia/Nemotron-3-Diarization": ("Nemotron 3 Diarization", "NVIDIA Corporation",
                                      "the OpenMDW License Agreement, version 1.1, as its model card states (NOTICE)"),
    "https://huggingface.co/google/gemma-4-": ("Gemma 4 26B (the summary model)", "Google",
                                               "not recorded in the repository's docs"),
    "https://github.com/ggml-org/llama.cpp/": ("llama.cpp's CUDA build (runs the summary model)", "the ggml-org project",
                                               "not recorded in the repository's docs"),
    "https://github.com/BUTSpeechFIT/Pandemonium/": ("Pandemonium's inference code", "BUT Speech@FIT, Brno University of Technology",
                                                     "Apache-2.0 (NOTICE)"),
    "https://github.com/BUTSpeechFIT/TS-ASR-Whisper/": ("TS-ASR-Whisper (runs SE-DiCoW)", "BUT Speech@FIT, Brno University of Technology",
                                                        "Apache-2.0 (NOTICE)"),
    "PaddlePaddle/PP-OCRv5_mobile_det_safetensors": ("PP-OCRv5 mobile detection", "the PaddleOCR authors (PaddlePaddle)",
                                                     "Apache-2.0 (NOTICE)"),
    "PaddlePaddle/PP-OCRv6_small_rec_safetensors": ("PP-OCRv6 small recognition", "the PaddleOCR authors (PaddlePaddle)",
                                                    "Apache-2.0 (NOTICE)"),
    "csukuangfj/speaker-embedding-models": ("3D-Speaker's ERes2Net, in the form sherpa-onnx publishes",
                                            "3D-Speaker (Alibaba DAMO Academy)", "Apache-2.0 (NOTICE)"),
    "Qwen/Qwen3-ASR-1.7B-hf": ("Qwen3-ASR 1.7B", "the Qwen team, Alibaba", "not recorded in the repository's docs"),
    "Qwen/Qwen3-ForcedAligner-0.6B-hf": ("Qwen3-ForcedAligner 0.6B", "the Qwen team, Alibaba", "Apache-2.0 (NOTICE)"),
    "CohereLabs/cohere-transcribe-2.0": ("Cohere Transcribe 2.0", "Cohere Labs", "Apache-2.0, as its model card states (NOTICE)"),
    "BUT-FIT/SE-DiCoW": ("SE-DiCoW", "BUT Speech@FIT, Brno University of Technology",
                         "Apache-2.0, as its model card states (NOTICE)"),
}


#: What the server does without a part or a speech model, as tried on a kind cluster made from a
#: package without it (2026-12-15, with the server of commit 2642acd).
WITHOUT: dict[str, str] = {
    "text-reader": "Without it, a recording that shows a meeting's screen (pictures sent with a recording from the "
                   "browser, or an imported video) gets a screen-reading job that ends in an error (\"Couldn't download "
                   "config.json from PaddlePaddle/...\"), so the names on the screen don't name the voices; the slides job "
                   "finds the slides and says their words couldn't be read. The recording and its transcript are not "
                   "affected, and a screen with no meeting on it is passed over as before.",
    "voiceprint": "Without it, there is no voice library: naming a voice for this meeting works, but naming it with "
                  "\"remember\" answers 500 (the server's log says \"Couldn't download the voiceprint model\") and "
                  "nobody is added; the People page opens with nobody on it, though it still names the voiceprint "
                  "model; and matching a meeting's voices against the library starts no job, so no voice is named "
                  "from it. Telling voices apart (Pandemonium) is not affected.",
    "hybrid": "Without it, the model pickers and Settings don't offer `hybrid` (asked for, Settings answers 400, "
              "\"unknown model\").",
    "qwen3-asr-1.7b": "Without it, the server doesn't offer Qwen3-ASR, and Settings refuses it (400, \"isn't on this "
                      "server, which downloads no model\"); Parakeet is everybody's default and writes the live text.",
}


def model_source(name: str) -> tuple[str, str, str]:
    """(what, publisher, licence) of a repository (REPO or REPO@REVISION) or an address."""
    repo = name.split("@")[0]
    if repo in MODEL_SOURCES:
        return MODEL_SOURCES[repo]
    for key, value in MODEL_SOURCES.items():
        if key.startswith("https://") and name.startswith(key):
            return value
    return (repo, "not recorded in the repository's docs", "not recorded in the repository's docs")


def selection(out: Path) -> dict:
    """What the package's bundles hold (models/models.tsv) and what the image has besides
    (models/image-models.json): the parts and speech models chosen, those left out, and the
    image's engines with whether their models are there."""
    rows = read_tsv(out / "models" / MODELS_TSV) if (out / "models" / MODELS_TSV).exists() else []
    facts = json.loads((out / "models" / FACTS_JSON).read_text()) if (out / "models" / FACTS_JSON).exists() else {"parts": {}, "engines": []}
    parts = [x for r in rows for x in r["parts"].split(",") if x and x != "-"]
    speech = [x for r in rows for x in r["speech"].split(",") if x and x != "-"]
    held = {x.split("@")[0] for x in speech}
    return {"rows": rows, "facts": facts, "parts": parts, "speech": speech,
            "left_parts": [name for name in facts["parts"] if name not in parts],
            "engines": [dict(e, there=all(r in held for r in e["repos"])) for e in facts["engines"]]}


def write_values(package: Package) -> None:
    """charts/values-package.yaml: the chart's values for what the bundles hold."""
    chosen = selection(package.out)
    if not chosen["rows"]:
        return
    sizes = [int(r["bytes"]) for r in chosen["rows"]]
    # What the bundles unpack into, and room for the largest while it is unpacked (file and contents).
    size = -(-(sum(sizes) + max(sizes)) // 2**30) + 2
    gpu = [name for name in chosen["parts"] if chosen["facts"]["parts"].get(name, {}).get("summaries")
           or chosen["facts"]["parts"].get(name, {}).get("environments")]
    lines = ["# The chart's values for what this package's bundles hold (models/models.tsv), written by",
             "# deploy/airgap/pack.py: an example to start from, given after values of your own (the image,",
             "# host, auth.oidc and the rest; the chart's README says what each is).",
             "models:",
             "  fill:",
             "    source: bundle    # carried in, one bundle after another (README.md, case (a))",
             f"  parts: [{', '.join(chosen['parts'])}]" + (f"    # {', '.join(gpu)}: GPU only; without GPUs, parts: []" if gpu else ""),
             "  speech:"]
    lines += [f"    - {{repo: {x.split('@')[0]}, revision: \"{x.split('@')[1]}\"}}" for x in chosen["speech"]]
    if "summaries" in chosen["parts"]:
        lines += ["summaries:", "  enabled: true       # the summary model, on a GPU; without GPUs, false"]
    lines += ["persistence:", "  models:",
              f"    size: {size}Gi    # what the bundles unpack into, and room for the largest while it is unpacked"]
    # Where a package goes, phones aren't paired: no Pair page or pairing code, and the phone's
    # API refused, at the proxy and by the server (the chart's README, "The way in").
    lines += ["app:", "  pairing: false      # no phone is paired; true pairs them (the chart's default)"]
    (package.out / "charts" / "values-package.yaml").write_text("\n".join(lines) + "\n")


def write_readme(package: Package) -> None:
    out = package.out
    source = json.loads((out / "source" / "source.json").read_text()) if (out / "source" / "source.json").exists() else {}
    chart = json.loads((out / "charts" / "chart.json").read_text()) if (out / "charts" / "chart.json").exists() else {}
    tools = json.loads((out / "tools" / "versions.json").read_text()) if (out / "tools" / "versions.json").exists() else {}
    images = read_tsv(out / "images" / IMAGES_TSV) if (out / "images" / IMAGES_TSV).exists() else []
    manifests = read_tsv(out / "manifests" / MANIFESTS_TSV) if (out / "manifests" / MANIFESTS_TSV).exists() else []
    models = read_tsv(out / "models" / MODELS_TSV) if (out / "models" / MODELS_TSV).exists() else []
    licences = sorted((out / "licenses").glob("*")) if (out / "licenses").exists() else []
    text = (HERE / "README.package.md").read_text()

    def gb(n: str | int) -> str:
        return f"{int(n) / 1e9:.2f} GB"

    commit = source.get("commit", "?")
    fill = {
        "COMMIT": commit,
        "SHORT": commit[:12],
        "CHANGES": (" with changes that were not yet committed (the packer's --with-changes): the source is the files "
                    "of the checkout as they were") if source.get("changes") else "",
        "DATE": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d"),
        "SOURCE_FILE": source.get("file", "?"),
        "SOURCE_FOLDER": source.get("folder", "?"),
        "CHART_FILE": chart.get("file", "?"),
        "CHART_VERSION": chart.get("version", "?"),
        "APP_VERSION": chart.get("appVersion", "?"),
        "KIND_VERSION": tools.get("kind", "?"),
        "KUBECTL_VERSION": tools.get("kubectl", "?"),
        "HELM_VERSION": tools.get("helm", "?"),
    }
    server = {r["use"]: r for r in images if r["use"].startswith("server-")}
    fill["SERVER_CPU"] = server.get("server-cpu", {}).get("name", "?")
    fill["SERVER_CUDA"] = server.get("server-cuda", {}).get("name", "?")
    fill["SERVER_CPU_FILE"] = server.get("server-cpu", {}).get("file", "?")
    fill["SERVER_CUDA_FILE"] = server.get("server-cuda", {}).get("file", "?")
    proxy = next((r for r in images if r["pinned"].startswith("quay.io/oauth2-proxy/")), {})
    fill["PROXY"] = proxy.get("name", "?")
    fill["PROXY_FILE"] = proxy.get("file", "?")
    licence_of = {}
    for path in licences:
        licence_of[path.name] = licence_name(path.read_text(errors="replace"))

    rows = ["| Archive | Image | Used by | Size | Licence |", "|---|---|---|---|---|"]
    uses = {"docker": "docker on the machine (kind's node; host-setup.sh's trials)", "node": "the cluster",
            "node-gpu": "the cluster, with GPUs", "server-cpu": "AudioCool's server, without a GPU",
            "server-cuda": "AudioCool's server, with NVIDIA GPUs"}
    for r in images:
        repo = split_ref(r["pinned"])[0]
        file = next((p.name for p in licences if p.name.startswith(repo.replace("/", "_") + "-")), None)
        if r["use"].startswith("server-"):
            lic = "built from this repository's desktop/ (which has no licence file of its own at this commit)"
        elif file:
            lic = f"{licence_of[file]} (licenses/{file})"
        else:
            lic = "not recorded in the repository's docs"
        rows.append(f"| `images/{r['file']}` | `{r['pinned']}`<br>loads as `{r['name'] if r['name'] != '-' else r['id']}` "
                    f"| {uses.get(r['use'], r['use'])} | {gb(r['bytes'])} | {lic} |")
    fill["IMAGES"] = "\n".join(rows)
    fill["MANIFESTS"] = "\n".join(f"- `manifests/{m['file']}`: from {m['url']}, SHA-256 `{m['sha256']}` (env.sh's pin)"
                                  for m in manifests) if manifests else "(none)"
    rows = ["| Bundle | Holds | Size | Pieces |", "|---|---|---|---|"]
    for m in models:
        holds = [p for p in m["parts"].split(",") if p and p != "-"] + [s for s in m["speech"].split(",") if s and s != "-"]
        pieces = f"{m['pieces']}: `cat {m['file']}.??? > {m['file']}`" if m["pieces"] not in ("0", "") else "one file"
        rows.append(f"| `models/{m['file']}` | {', '.join(holds)} | {gb(m['bytes'])} | {pieces} |")
    fill["MODELS"] = "\n".join(rows)
    chosen = selection(out)
    listed = []
    for name in chosen["parts"]:
        part = chosen["facts"]["parts"].get(name, {})
        for item in part.get("repos", []) + part.get("downloads", []):
            listed.append((f"the `{name}` part", item))
    listed += [("a speech model", x) for x in chosen["speech"]]
    rows = ["| Model or code | Publisher | Licence, as the repository's docs record it | In | From |", "|---|---|---|---|---|"]
    for where, item in listed:
        what, publisher, licence = model_source(item)
        source = (f"https://huggingface.co/{item.split('@')[0]} at `{item.split('@')[1]}`" if not item.startswith("https://")
                  else item)
        rows.append(f"| {what} | {publisher} | {licence} | {where} | {source} |")
    fill["MODEL_LIST"] = "\n".join(rows)
    left = []
    for name in chosen["left_parts"]:
        part = chosen["facts"]["parts"][name]
        makers = sorted({model_source(r)[1] for r in part.get("repos", [])})
        left.append(f"- `{name}`: {part.get('what', '')}" + (f" (models by {', '.join(makers)})" if makers else "")
                    + f". {WITHOUT.get(name, '')} A bundle of it: `pack.py ... --parts {name}`.".replace(".  ", ". "))
    for engine in chosen["engines"]:
        if not engine["there"]:
            makers = sorted({model_source(r)[1] for r in engine["repos"]})
            left.append(f"- The speech model `{engine['id']}` ({engine['name']}; models by {', '.join(makers)}). "
                        f"{WITHOUT.get(engine['id'], '')} A bundle of it: `pack.py ... --speech REPO@REVISION` for each of "
                        f"{', '.join(engine['repos'])}.".replace(".  ", ". "))
    fill["LEFT_OUT"] = "\n".join(left) or "- Nothing: every part and speech model the image knows is here."
    fill["PARTS"] = ", ".join(f"`{x}`" for x in chosen["parts"]) or "none"
    fill["SPEECH"] = ", ".join(f"`{x.split('@')[0]}`" for x in chosen["speech"]) or "none"
    names = [r["file"].removesuffix(".tar") for r in chosen["rows"]]
    cpu = [r["file"].removesuffix(".tar") for r in chosen["rows"] if not any(
        chosen["facts"]["parts"].get(x, {}).get("summaries") or chosen["facts"]["parts"].get(x, {}).get("environments")
        for x in r["parts"].split(","))]
    fill["BUNDLES"] = " ".join(names) or "(none)"
    fill["CPU_BUNDLES"] = ", ".join(f"`{x}`" for x in cpu) or "none"
    gpu_flags = [f"--{x}" for x in chosen["parts"] if x in ("summaries", "pandemonium", "hybrid")]
    fill["GPU_FLAGS"] = " ".join(["--gpu"] + gpu_flags)
    sizes = {}
    for path in out.rglob("*"):
        if path.is_file():
            top = path.relative_to(out).parts[0]
            sizes[top] = sizes.get(top, 0) + path.stat().st_size
    fill["SIZES"] = "\n".join(f"| `{top}/` | {gb(n)} |" if (out / top).is_dir() else f"| `{top}` | {gb(n)} |"
                              for top, n in sorted(sizes.items()))
    fill["TOTAL"] = gb(sum(sizes.values()))
    largest = max((p for p in out.rglob("*") if p.is_file()), key=lambda p: p.stat().st_size, default=None)
    fill["LARGEST"] = f"`{largest.relative_to(out)}`, {gb(largest.stat().st_size)}" if largest else "?"
    for key, value in fill.items():
        text = text.replace("{{" + key + "}}", value)
    left = re.findall(r"\{\{[A-Z_]+\}\}", text)
    if left:
        raise SystemExit(f"README.package.md has {left} that nothing fills in")
    (out / "README.md").write_text(text)


# ---- Command line ----


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", required=True, type=Path, help="the package's folder (made if it isn't there)")
    p.add_argument("--server-cpu", metavar="IMAGE", help="the server's cpu image, built from this checkout's desktop/")
    p.add_argument("--server-cuda", metavar="IMAGE", help="the server's cuda image (the model bundles are made in it)")
    p.add_argument("--models-from", type=Path, metavar="VOLUME", help="a filled models volume to make the bundles from (read only)")
    p.add_argument("--hf-cache", type=Path, metavar="HUB", help="a Hugging Face cache's hub folder, for speech models")
    p.add_argument("--parts", metavar="PART,...", help="the models step: the parts of the models volume that go in "
                   "(comma-separated; \"none\" for none)")
    p.add_argument("--speech", action="append", default=[], metavar="REPO@REVISION",
                   help="the models step: a speech model that goes in (again for each)")
    p.add_argument("--bundles", help="only these bundles (by name, comma-separated), for the models step")
    p.add_argument("--download", action="store_true", help="download what neither the volume nor the cache has")
    p.add_argument("--steps", default=",".join(STEPS), help=f"which steps, comma-separated ({', '.join(STEPS)})")
    p.add_argument("--with-changes", action="store_true", help="package the checkout's files as they are, changes and all")
    p.add_argument("--gentle", action="store_true", help="make the bundles at the lowest disk and processor priority")
    p.add_argument("--scan-report", type=Path, help="where the scan writes what it found (outside the package)")
    p.add_argument("--private", action="append", default=[], metavar="WORD", help="another word the scan looks for")
    args = p.parse_args(argv)
    steps = [s for s in args.steps.split(",") if s]
    unknown = [s for s in steps if s not in STEPS]
    if unknown:
        p.error(f"no step {unknown}: there are {', '.join(STEPS)}")
    out = args.out.resolve()
    if out == REPO or REPO in out.parents:
        p.error("the package goes outside the checkout")
    package = Package(out, args.gentle)
    pins = env_pins()
    helm = str(out / "tools" / "helm") if (out / "tools" / "helm").exists() else (shutil.which("helm") or "helm")
    for step in STEPS:
        if step not in steps:
            continue
        if step == "source":
            package.source(args.with_changes)
        elif step == "tools":
            package.tools(pins)
            helm = str(out / "tools" / "helm")
        elif step == "manifests":
            package.manifests(pins)
        elif step == "chart":
            package.chart(helm)
        elif step == "images":
            server = {k: v for k, v in (("cpu", args.server_cpu), ("cuda", args.server_cuda)) if v}
            if set(server) != {"cpu", "cuda"}:
                p.error("the images step needs --server-cpu and --server-cuda")
            package.images(pins, server, helm)
            fetch_licences(package, pins)
        elif step == "models":
            if not args.server_cuda:
                p.error("the models step needs --server-cuda: the bundles are made in it")
            if args.parts is None or not args.speech:
                p.error("the models step needs --parts and --speech: which models go in is always said")
            parts = [] if args.parts == "none" else [x for x in args.parts.split(",") if x]
            package.models(args.server_cuda, args.models_from, args.hf_cache, parts, args.speech, args.download,
                           args.bundles.split(",") if args.bundles else None)
        elif step == "finish":
            found = package.finish(args.scan_report, args.private)
            if found:
                print(f"The scan found {len(found)} things that may be private (see the report): the package is not ready",
                      file=sys.stderr)
                return 1
    return 0


def fetch_licences(package: Package, pins: dict[str, str]) -> None:
    """The licence file of each image's project, as its repository has it at the version packaged."""
    folder = package.fresh("licenses")
    sources = []
    for r in read_tsv(package.path("images", IMAGES_TSV)):
        repo, tag, _ = split_ref(r["pinned"])
        if repo not in LICENSES or tag is None:
            continue
        github, ref, name = LICENSES[repo]
        url = f"https://raw.githubusercontent.com/{github}/{ref.format(tag=tag)}/{name}"
        file = f"{repo.replace('/', '_')}-{name}"
        if not (folder / file).exists():
            try:
                fetch(url, folder / file)
                sources.append(f"{file}: {url}\n")
            except SystemExit as e:
                log("licence not fetched:", e)
    (folder / "SOURCES.txt").write_text("".join(sources))


if __name__ == "__main__":
    sys.exit(main())
