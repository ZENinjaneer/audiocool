"""Settings kept in a small JSON file: the pairing code, library location and computer name.

The file lives in the app home (``$AUDIOCOOL_HOME``, default ``~/.config/audiocool-desktop``),
next to the job queue database. It is created with a fresh pairing code on first run.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import socket
import threading
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

DEFAULT_PORT = 8765
# No 0/O, 1/I/L: easy to read off the screen and type on a phone keyboard.
TOKEN_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
TOKEN_LENGTH = 8


def app_home() -> Path:
    env = os.environ.get("AUDIOCOOL_HOME")
    if env:
        return Path(env).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME") or "~/.config"
    return Path(base).expanduser() / "audiocool-desktop"


def default_library() -> Path:
    return Path("~/AudioCool Library").expanduser()


def new_token(length: int = TOKEN_LENGTH) -> str:
    return "".join(secrets.choice(TOKEN_ALPHABET) for _ in range(length))


def normalize_token(value: str) -> str:
    """Case and separators don't matter when the code is typed in by hand."""
    return "".join(ch for ch in value.upper() if ch.isalnum())


def computer_name() -> str:
    name = socket.gethostname().split(".")[0]
    return name or "AudioCool Desktop"


def atomic_write_text(path: Path, text: str, mode: int | None = None) -> None:
    """Writes a file so readers see either the old or the new content, never half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


class Config:
    #: How long a pairing code is made, and the shortest one taken from the file.
    TOKEN_LENGTH, TOKEN_LEAST = TOKEN_LENGTH, 6

    def __init__(self, home: Path | None = None, library: Path | None = None):
        self.home = home or app_home()
        self.path = self.home / "config.json"
        self._lock = threading.Lock()
        self._data: dict[str, Any] = {}
        self._load()
        # A library given on the command line / environment wins for this run without being saved.
        self._library_override = Path(library).expanduser() if library else None

    def _load(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        data: dict[str, Any] = {}
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("not an object")
            except (OSError, ValueError) as e:
                log.warning("Couldn't read %s (%s); starting with fresh settings", self.path, e)
                data = {}
        changed = False
        token = data.get("token")
        if not isinstance(token, str) or len(normalize_token(token)) < self.TOKEN_LEAST:
            data["token"] = new_token(self.TOKEN_LENGTH)
            changed = True
        if not isinstance(data.get("library"), str) or not data["library"]:
            data["library"] = str(default_library())
            changed = True
        if not isinstance(data.get("name"), str) or not data["name"].strip():
            data["name"] = computer_name()
            changed = True
        self._data = data
        if changed:
            self._save()

    def _save(self) -> None:
        atomic_write_text(self.path, json.dumps(self._data, indent=2) + "\n", mode=0o600)

    # -- values ---------------------------------------------------------------------------

    @property
    def token(self) -> str:
        return self._data["token"]

    def check_token(self, presented: str) -> bool:
        return secrets.compare_digest(normalize_token(presented).encode(), normalize_token(self.token).encode())

    def reset_token(self) -> str:
        with self._lock:
            self._data["token"] = new_token(self.TOKEN_LENGTH)
            self._save()
            return self._data["token"]

    @property
    def agent_token(self) -> str | None:
        """What an AI agent shows to use /mcp (agents.py); None while agents aren't let in. It is
        apart from the pairing code, so that either can be changed without the other."""
        value = self._data.get("agentToken")
        return value if isinstance(value, str) and len(value) >= 20 else None

    def make_agent_token(self) -> str:
        """Lets agents in, with a new token (the one before, if any, no longer works)."""
        with self._lock:
            self._data["agentToken"] = secrets.token_urlsafe(24)
            self._save()
            return self._data["agentToken"]

    def drop_agent_token(self) -> None:
        """Lets no agent in any more."""
        with self._lock:
            if self._data.pop("agentToken", None) is not None:
                self._save()

    def check_agent_token(self, presented: str) -> bool:
        token = self.agent_token
        return token is not None and secrets.compare_digest(presented.strip().encode(), token.encode())

    @property
    def library(self) -> Path:
        if self._library_override is not None:
            return self._library_override
        return Path(self._data["library"]).expanduser()

    @property
    def library_overridden(self) -> bool:
        return self._library_override is not None

    @property
    def name(self) -> str:
        return self._data["name"]

    @property
    def your_name(self) -> str | None:
        """The name of the person who records meetings from the browser here ("yourName" in
        config.json): their voice, on the microphone, is called by it (naming.py). None, as it
        is unless set, for the plain label naming.RECORDER_LABEL."""
        value = self._data.get("yourName")
        return " ".join(value.split()) if isinstance(value, str) and value.strip() else None

    @property
    def glossary(self) -> str | None:
        """Names and terms for the speech model, e.g. "Ada Lovelace, ZEPHYR, ACME" ("glossary" in config.json)."""
        value = self._data.get("glossary")
        return value.strip() if isinstance(value, str) and value.strip() else None

    @property
    def pandemonium_python(self) -> str | None:
        """The Python of the environment that runs the optional Pandemonium engine: "pandemoniumPython"
        in config.json, or ``$AUDIOCOOL_PANDEMONIUM_PYTHON`` for one run. Unset, the engine isn't on offer."""
        value = os.environ.get("AUDIOCOOL_PANDEMONIUM_PYTHON") or self._data.get("pandemoniumPython")
        return os.path.expanduser(value.strip()) if isinstance(value, str) and value.strip() else None

    @property
    def hybrid_pythons(self) -> tuple[str | None, str | None, str | None]:
        """The Pythons of the three environments that run the optional hybrid engine: its diarizer's,
        SE-DiCoW's and Cohere Transcribe 2.0's ("nemotronPython", "seDicowPython" and "coherePython"
        in config.json, or ``$AUDIOCOOL_NEMOTRON_PYTHON``, ``$AUDIOCOOL_SE_DICOW_PYTHON`` and
        ``$AUDIOCOOL_COHERE_PYTHON`` for one run). Unless all three are set, the engine isn't on offer."""
        out = []
        for key, variable in (("nemotronPython", "AUDIOCOOL_NEMOTRON_PYTHON"), ("seDicowPython", "AUDIOCOOL_SE_DICOW_PYTHON"),
                              ("coherePython", "AUDIOCOOL_COHERE_PYTHON")):
            value = os.environ.get(variable) or self._data.get(key)
            out.append(os.path.expanduser(value.strip()) if isinstance(value, str) and value.strip() else None)
        return out[0], out[1], out[2]

    def _chosen_model(self) -> str | None:
        value = self._data.get("defaultModel")
        return value if isinstance(value, str) and value else None

    @property
    def default_model(self) -> str | None:
        """The model a job or a recording has unless another is named: the one the settings choose
        ("defaultModel" in config.json, which Settings writes), else ``$AUDIOCOOL_DEFAULT_MODEL``,
        the deployment's (the chart's models.default sets it); None, as it is unless one of them is
        set, for the server's own choice (Registry.default_id). A model the server doesn't know,
        or on a models volume one that isn't there, gives way to that choice too."""
        return self._chosen_model() or (os.environ.get("AUDIOCOOL_DEFAULT_MODEL") or "").strip() or None

    @property
    def live_model(self) -> str | None:
        """The model that writes the live text of a recording in progress ("liveModel" in
        config.json); None, as it is unless set, for the default model."""
        value = self._data.get("liveModel")
        return value if isinstance(value, str) and value else None

    @property
    def models_asked(self) -> list[str]:
        """On a server people sign in to, the models an admin has asked for that the server
        didn't have ("modelsAsked" in config.json): a job may fetch them (App.allow_fetch), after a
        restart too."""
        value = self._data.get("modelsAsked")
        return [m for m in value if isinstance(m, str) and m] if isinstance(value, list) else []

    @property
    def keep_screen(self) -> bool:
        """Whether an imported video's picture is kept, reduced, so that who is speaking can be
        read from a meeting's screen ("keepScreen" in config.json; on unless set to false)."""
        return self._data.get("keepScreen") is not False

    @property
    def auto_tell_voices(self) -> bool:
        """Whether the model that tells voices apart, when one is set up, is run by itself for
        its speaker turns on a recording that has just been transcribed and has none
        ("autoTellVoices" in config.json; on unless set to false)."""
        return self._data.get("autoTellVoices") is not False

    @property
    def auto_recap(self) -> bool:
        """Whether a session's recap is written by itself once its recordings are transcribed
        and their speakers told apart, when the summary model is set up ("autoRecap" in
        config.json; on unless set to false)."""
        return self._data.get("autoRecap") is not False

    @property
    def voice_library(self) -> bool:
        """Whether voices can be remembered and recordings are matched against the voice library
        ("voiceLibrary" in config.json; on unless set to false)."""
        return self._data.get("voiceLibrary") is not False

    def update(self, **values: Any) -> None:
        """Saves new values; ``library`` also clears a command-line override."""
        with self._lock:
            for key, value in values.items():
                if key == "library":
                    self._library_override = None
                    self._data["library"] = str(Path(value).expanduser())
                elif key in ("defaultModel", "liveModel", "yourName", "glossary"):
                    if value:
                        self._data[key] = value
                    else:
                        self._data.pop(key, None)
                else:
                    self._data[key] = value
            self._save()


#: The settings that are a person's own on a server people sign in to (spaces.py), and the
#: other settings of config.json, which are the server's and stay with it. The glossary is a
#: person's: it holds names and terms of their meetings, and the speech model sometimes writes it
#: out as if it had been said, so one person's mustn't be given another's recordings.
PERSONAL = ("yourName", "defaultModel", "voiceLibrary", "keepScreen", "autoTellVoices", "autoRecap", "glossary")


class PersonConfig(Config):
    """One person's settings on a server people sign in to (spaces.py): a config.json of their
    own, in their space's settings folder, holding their pairing code, their agent token and the
    settings that are theirs (``PERSONAL``, their glossary among them). What is the server's (its
    name, the model for live text, Pandemonium's Python) is read from ``system``, the server's own
    Config, and their library is the folder of their space, which they can't move.

    Their pairing code is longer than the single-user app's, as it says whose space a phone
    writes to, on a server that many can reach: 16 characters of the same alphabet (about 79
    bits), and nothing shorter is taken from the file."""

    TOKEN_LENGTH, TOKEN_LEAST = 16, 16

    def __init__(self, home: Path, library: Path, system: Config):
        self.system = system
        super().__init__(home, library=library)

    @property
    def name(self) -> str:
        return self.system.name

    @property
    def live_model(self) -> str | None:
        return self.system.live_model

    @property
    def default_model(self) -> str | None:
        """The one they chose, and only that: where they have chosen none, the server's default is
        theirs (PersonRegistry), which is the deployment's ($AUDIOCOOL_DEFAULT_MODEL) where it has
        one."""
        return self._chosen_model()

    @property
    def pandemonium_python(self) -> str | None:
        return self.system.pandemonium_python

    @property
    def hybrid_pythons(self) -> tuple[str | None, str | None, str | None]:
        return self.system.hybrid_pythons

    @property
    def library_overridden(self) -> bool:
        return False

    def update(self, **values: Any) -> None:
        """Saves the person's own settings; anything else is the server's and isn't theirs to set."""
        others = set(values) - set(PERSONAL)
        if others:
            raise ValueError(f"not a person's own setting: {', '.join(sorted(others))}")
        super().update(**values)
