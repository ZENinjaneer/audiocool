"""Downloading the speech models ahead of the first transcription, and which are there to run."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

# Enough for Transformers to load each model (skips e.g. Parakeet's .nemo and .gguf copies).
ALLOW = ["*.json", "*.safetensors", "*.jinja", "*.model", "*.txt"]
RECHECK_S = 30.0  # how long "not downloaded" is believed before looking at the disk again

_state: dict[str, str] = {}  # repo -> "cached" | "downloading" | "missing" | "error: ..."
_checked: dict[str, float] = {}  # repo -> when "missing" was last confirmed
_lock = threading.Lock()


def is_cached(repo: str) -> bool:
    try:
        from huggingface_hub import snapshot_download

        snapshot_download(repo, allow_patterns=ALLOW, local_files_only=True)
        return True
    except Exception:
        return False


def _repo_state(repo: str) -> str:
    with _lock:
        state = _state.get(repo)
        if state in ("cached", "downloading") or (state is not None and time.monotonic() - _checked.get(repo, 0) < RECHECK_S):
            return state
    cached = is_cached(repo)  # the user may have downloaded it some other way
    with _lock:
        if _state.get(repo) == "downloading":
            return "downloading"
        if cached:
            _state[repo] = "cached"
        elif not str(_state.get(repo, "")).startswith("error"):
            _state[repo] = "missing"
        _checked[repo] = time.monotonic()
        return _state[repo]


def status(repos: tuple[str, ...]) -> str:
    """'ready', 'downloading', 'missing' or 'error: ...' for a model made of these repos."""
    states = [_repo_state(r) for r in repos]
    if all(s == "cached" for s in states):
        return "ready"
    if any(s == "downloading" for s in states):
        return "downloading"
    errors = [s for s in states if s.startswith("error")]
    return errors[0] if errors else "missing"


def download(repos: tuple[str, ...]) -> None:
    from huggingface_hub import snapshot_download

    for repo in repos:
        with _lock:
            if _state.get(repo) in ("cached", "downloading"):
                continue
            _state[repo] = "downloading"
        try:
            if not is_cached(repo):
                log.info("Downloading %s from Hugging Face…", repo)
            snapshot_download(repo, allow_patterns=ALLOW)
            with _lock:
                _state[repo] = "cached"
            log.info("Model files ready: %s", repo)
        except Exception as e:  # offline, disk full...
            log.warning("Couldn't download %s: %s", repo, e)
            with _lock:
                _state[repo] = f"error: {str(e).splitlines()[0][:200]}"
                _checked[repo] = time.monotonic()


def prefetch_in_background(repos: tuple[str, ...]) -> threading.Thread:
    t = threading.Thread(target=download, args=(repos,), name="model-download", daemon=True)
    t.start()
    return t


# ---- Which models are there to run ----
#
# The server offers only the models that are there to run (Registry.offered): in /api/v1/ping,
# the web UI's model pickers and its Settings. Not one it would have to download first, nor one
# that isn't on its models volume. docs/desktop/models.md, "What is offered", says what is offered
# and why.

#: What a models volume has at its top (model_volume.MANIFEST), beside the Hugging Face cache that
#: is the server's $HF_HOME there (model_volume.HF): in the image, /models/huggingface.
VOLUME_MANIFEST = "audiocool-models.json"
VOLUME_HF = "huggingface"


def volume(hf_home: str | os.PathLike | None = None) -> Path | None:
    """The models volume the server runs from, if it runs from one: the folder that holds its
    $HF_HOME (``hf_home``, else huggingface_hub's) and a volume's manifest, as model_volume.py
    fills one. None for a server with a cache of its own, which downloads into it what it needs."""
    if hf_home is None:
        from huggingface_hub import constants

        hf_home = constants.HF_HOME
    home = Path(hf_home)
    return home.parent if home.name == VOLUME_HF and (home.parent / VOLUME_MANIFEST).is_file() else None


def volume_repos(root: Path) -> set[str]:
    """The Hugging Face repositories a models volume's manifest says it holds as speech models:
    the ones a speech model is loaded from, by name, at the revision the cache calls "main"
    (model_volume.fetch_speech writes that). A part's repositories don't count, though the
    manifest lists them too: they are fetched at the revisions the server pins (with no "main"),
    for what loads them there, so the hybrid part's copy of Qwen3-ASR's aligner doesn't make
    Qwen3-ASR there. Nothing where the manifest can't be read."""
    try:
        data = json.loads((Path(root) / VOLUME_MANIFEST).read_text())
    except (OSError, ValueError):
        return set()
    if not isinstance(data, dict):
        return set()
    speech = data.get("speech") if isinstance(data.get("speech"), dict) else {}
    return {str(repo) for repo in speech}


_LOOK = object()  # Installed: find the volume from $HF_HOME


class Installed:
    """Whether a model is there to run (``installed(spec)``), which is what the server offers.

    - On a models volume (``volume``): a model whose every repository the volume's manifest lists
      as a speech model (``volume_repos``). The volume was filled before the server started, and
      the server can't write to it, so its manifest is read once.
    - On a server with a cache of its own: a model whose every repository is in that cache
      (``status`` "ready"), whoever downloaded it.
    - A model that runs in an environment of its own and loads its models there (Pandemonium:
      ``ModelSpec.repos`` is empty) is in the registry only where that environment is set up
      (engines.default_specs): there to run wherever it is.

    ``fetches`` says whether the server downloads a model it hasn't got: one with a cache of its
    own does, unless huggingface_hub is offline (``HF_HUB_OFFLINE``). Such a server fetches its
    default model as it starts, and on first use, so that model is offered too
    (Registry.offered): a fresh install offers its default model, and more once they are in its
    cache. A server on a models volume never downloads one."""

    def __init__(self, root: Path | None | object = _LOOK, offline: bool | None = None):
        self.root = volume() if root is _LOOK else root
        if offline is None:
            from huggingface_hub import constants

            offline = bool(constants.HF_HUB_OFFLINE)
        self.fetches = self.root is None and not offline
        self._listed: set[str] | None = None

    def __call__(self, spec) -> bool:
        repos = tuple(getattr(spec, "repos", ()) or ())
        if not repos:
            return True
        if self.root is not None:
            if self._listed is None:
                self._listed = volume_repos(self.root)
            return all(repo in self._listed for repo in repos)
        return status(repos) == "ready"

    def describe(self) -> str:
        """Where it looks, for the server's log."""
        if self.root is not None:
            return f"the models volume at {self.root} (its {VOLUME_MANIFEST})"
        return "this server's model cache" + ("" if self.fetches else " (offline: nothing more is downloaded)")
