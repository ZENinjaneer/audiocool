"""HTTP server: the phone API (/api/v1, token required) and the web UI (localhost only).

Phone API: see docs/desktop/api-phone.md. Errors are JSON ``{"error": "..."}`` with 400 (bad input),
401 (missing/wrong token), 404 (unknown session or file).

Web UI: ``/`` serves a single-page app from ``static/``; it talks to ``/ui/api/...``. Both are
only served to this computer (loopback or one of its own addresses, with a matching Host
header), and requests that change something must carry an ``X-AudioCool: 1`` header, which a
cross-site page can't add without a CORS preflight that this server never approves.

``remote_ui`` (off unless asked for) serves the web UI to other machines as well. It has no
login, so that hands the library to whoever can reach the port; the Host header must still be
one of this machine's addresses or names.

With a ``verifier`` (auth.py: sign-in through a provider, switched on by the deployment's
``AUDIOCOOL_OIDC_*`` settings) every request is let in by a good token from the provider and
by nothing else, wherever it comes from, this computer included: the web UI's (which
oauth2-proxy passes on), the phone's and the agents' (``Authorization: Bearer``, a person's own
provider token). The pairing code, the agent token, the local address and ``remote_ui`` let no
one in then. Who the token names is ``request.state.identity`` for the routes
(``identity_of``); ``/healthz`` and ``/readyz`` answer without a token, for the cluster's probes.

Signed in, everybody has a space of their own (spaces.py), and a request is answered from the
space of the person it is from and from nothing else: each space has its own set of the routes
below, made for its own App (App.for_person), and the guard hands the request to it
(``request.state.space``). A phone and an agent are let in by their owner's own pairing code or
agent token too, which takes them to that person's space. What is the server's (its name, the
model for live text, the summary model) only an admin changes, and the admin's routes
(``/ui/api/admin/...``) say whose each space is and take a code or a token back. How much each
person spoke in a meeting (stats.py, talkover.py) is told to the admins alone (``sees_figures``),
whoever's the meeting is: on the single-user app, to whoever has the page. Where people
sign up themselves at the provider (signups.py), each waits for an admin, who lets them in or
turns them away there too; until then their browser is shown a page that says so
(``waiting_page``), and nothing else.

With pairing off (``pairing``: ``--no-pairing``, ``AUDIOCOOL_PAIRING=off``; on unless asked) no
phone is paired: every path of the phone API is refused outright (PAIRING_OFF), whatever token it
carries, a code that paired a phone before included; no route gives a pairing code or makes a new
one; and the page is told (``pairing`` in /ui/api/info), so that it offers none of it. Agents
(/mcp) are as before.

A meeting its owner shares (sharing.py) is reached by the others at
``/ui/api/shared/{space}/{id}``, followed by what follows ``/ui/api/sessions/{id}`` on its
owner's routes. ``_SpaceRoutes`` checks the request against the meeting's sharing and an
allowlist of those routes for each role (SHARED_ROUTES), and hands what passes to the owner's
routes with ``request.state.shared`` set to what it may do: they answer from the owner's space,
and leave out of their answer what is the owner's alone. Whatever else is asked there is
refused, and a meeting not shared with the asker is answered as one that isn't there.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import dataclasses
import functools
import hashlib
import html
import io
import ipaddress
import json
import logging
import os
import re
import secrets
import shutil
import socket
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Iterable
from urllib.parse import quote, urlsplit

import segno
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect
from starlette.routing import Match, Mount

from . import APP_ID, API_VERSION, __version__
from . import agents, gpuhold, gpus, media, models_cache, naming, netinfo, people, screen, screenread, sharing, stats, suggest, talkover
from . import sessionfmt as fmt
from .app import App, Busy
from .channels import mic_has_meeting
from .jobs import RECAP, SCREEN, SLIDES, SPEAKERS, TRANSCRIBE, VOICES
from .library import HEAR, PHONE_MODEL, PHOTO_NAME, SLIDE_NAME, SLIDES_DIR, Changed, Entry, MovedRefused, NotFound
from .engines.live import can_do_live
from .search import search_entries
from .streams import MAX_APPEND_S, MAX_OWN_STREAMS, MAX_STREAMS, PCM, Ahead, Conflict, OwnStreams, Stream, check_capture, check_format, delivery
from .summaries import MAX_PROMPT_CHARS, MAX_TOKENS, MODEL_ID, MODEL_NAME, NoRoom
from .sessionfmt import AUDIO_NAME, SESSION_ID, BadInput

if TYPE_CHECKING:  # auth.py needs PyJWT, which the single-user app does without
    from .auth import Verifier
    from .spaces import Space, Spaces

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
JSON_LIMIT = 64 * 1024 * 1024
#: Largest audio or video file taken as an upload. A file on this computer is imported by its
#: path instead, which has no limit.
IMPORT_LIMIT = 4 * 1024**3
WRITE_BLOCK = 1 << 20
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def error(status: int, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status, headers=headers)


class NotSignedIn(Exception):
    """A route asked who a request is from, with sign-in on, and the request names nobody: only
    the probes are let in so, and they don't ask. Answered 401, never as anybody."""


def identity_of(request: Request):
    """Who a request is from (an auth.Identity), as the guard found when it let it in; None in
    the single-user app, which has no sign-in. With sign-in on there is always somebody: a
    request without them raises NotSignedIn, so that "nobody" can never be taken for the owner
    of a single-user library."""
    identity = getattr(request.state, "identity", None)
    if identity is None and getattr(request.app.state, "signin", False):
        raise NotSignedIn()
    return identity


def check_session_id(sid: str) -> None:
    if not SESSION_ID.fullmatch(sid):
        raise BadInput("invalid session id")


def shared_of(request: Request) -> sharing.Access | None:
    """What a request about somebody else's meeting may do with it, as ``_SpaceRoutes`` found
    when it handed the request to the meeting's owner's routes (sharing.Access); None for the
    owner's own requests, and on the single-user app."""
    found = getattr(request.state, "shared", None)
    return found if isinstance(found, sharing.Access) and found.role != sharing.OWNER else None


def session_path(entry: Entry, view: sharing.Access | None = None) -> str:
    """Where a session's routes are for whoever asks: ``/ui/api/sessions/{id}``, or for somebody
    it is shared with (``view``) ``/ui/api/shared/{space}/{id}``."""
    if view is not None:
        return f"/ui/api/shared/{quote(view.space)}/{quote(entry.id)}"
    return f"/ui/api/sessions/{quote(entry.id)}"


async def read_json(request: Request, limit: int = JSON_LIMIT, required: bool = True) -> Any:
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise BadInput("request body too large")
    if not body:
        if required:
            raise BadInput("expected a JSON body")
        return None
    try:
        return json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise BadInput(f"invalid JSON: {e}") from e


async def read_body(request: Request, limit: int) -> bytes:
    """A small request body, whole; refused once it is longer than ``limit``."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise BadInput("request body too large")
    return bytes(body)


def whole_number(request: Request, name: str) -> int | None:
    """A query parameter that counts something (0 or more), or None if it isn't given."""
    value = request.query_params.get(name)
    if value is None:
        return None
    if not (value.isascii() and value.isdigit() and len(value) <= 18):
        raise BadInput(f"{name} must be a whole number")
    return int(value)


def host_name(header: str) -> str:
    """The host of a Host header without its port: "[::1]:8765" gives "::1"."""
    host = header.strip().lower()
    if host.startswith("["):
        return host[1:].split("]", 1)[0]
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def _fsync_close(f) -> None:
    f.flush()
    os.fsync(f.fileno())
    f.close()


async def receive_to_file(request: Request, path: Path, limit: int | None = None) -> int:
    """Streams a request body into ``path`` without holding it in memory; returns its size.

    A body longer than ``limit`` is refused: at once if its Content-Length says so, otherwise
    as soon as it has grown that long.
    """

    def check(size: int) -> None:
        if limit is not None and size > limit:
            raise BadInput(f"that is larger than an upload may be ({limit / 2**30:g} GB)")

    expected = request.headers.get("content-length")
    if expected is not None and expected.isdigit():
        check(int(expected))
    received = 0
    f = open(path, "wb")
    try:
        buf = bytearray()
        async for chunk in request.stream():
            buf += chunk
            received += len(chunk)
            check(received)
            if len(buf) >= WRITE_BLOCK:
                data, buf = bytes(buf), bytearray()
                await run_in_threadpool(f.write, data)
        if buf:
            await run_in_threadpool(f.write, bytes(buf))
        await run_in_threadpool(_fsync_close, f)
    except BaseException:
        f.close()
        path.unlink(missing_ok=True)
        raise
    if expected is not None and expected.isdigit() and int(expected) != received:
        path.unlink(missing_ok=True)
        raise BadInput(f"upload incomplete: got {received} of {expected} bytes")
    return received


# ---------------------------------------------------------------------------------------------
# JSON shapes


def api_job(job: dict) -> dict:
    return {k: job[k] for k in ("id", "recordingId", "model", "status", "progress", "error")}


def queued_job(job: dict) -> dict:
    return {k: job[k] for k in ("id", "recordingId", "model", "status")}


def api_session(entry: Entry) -> dict:
    """session.json as the phone knows it, with the desktop's transcripts (and their
    ``transcriptModel``) in place."""
    return json.loads(json.dumps(entry.session))


def latest_jobs(jobs: list[dict]) -> list[dict]:
    """What the phone needs to know about each recording (jobs are oldest first): its queued or
    running jobs if it has any, otherwise its newest job. Transcriptions only: the jobs that
    work out who is who are the desktop's own business.

    An old failure that a later job fixed would otherwise look like the current state, and a
    cancelled newer job mustn't hide an older one that is still running.
    """
    jobs = [j for j in jobs if j.get("kind", TRANSCRIBE) == TRANSCRIBE]
    active = {j["recordingId"] for j in jobs if j["status"] in ("queued", "running")}
    newest: dict[str, dict] = {}
    for job in jobs:
        newest[job["recordingId"]] = job
    return [
        j for j in jobs
        if (j["status"] in ("queued", "running") if j["recordingId"] in active else newest[j["recordingId"]] is j)
    ]


#: What the jobs that aren't transcriptions are called where a model's name would stand.
JOB_NAMES = {SCREEN: "Reading the screen", VOICES: "Matching voices", SPEAKERS: "Telling voices apart", RECAP: "Writing the recap",
             SLIDES: "Finding the slides"}
#: The width a small picture (a slide's, a moment of the screen) is asked for at (?w=) may be
#: from 16 to this many pixels.
SLIDE_WIDTH_MAX = 4096
#: How wide a speaker's picture cut from their tile is asked for, in the address the session's
#: detail gives (the page may ask for another width with ``w``).
FACE_PX = 88


def picture_width(w: str | None) -> int | None:
    """?w= of a route that serves a picture: a width of 16 to SLIDE_WIDTH_MAX pixels, or None."""
    if w is None:
        return None
    if not (w.isascii() and w.isdigit() and len(w) <= 5 and 16 <= int(w) <= SLIDE_WIDTH_MAX):
        raise BadInput(f"w must be a width of 16 to {SLIDE_WIDTH_MAX} pixels")
    return int(w)


def talkover_info(entry: Entry) -> tuple[dict, bool]:
    """For the session page: in each recording with speakers told apart, the places where
    somebody started while somebody else was speaking, as the Stats tab counts them
    (Entry.talkover_events), each where it is in the transcript with what both said then and
    whether the one who started was louder than their usual (``louder``: None where that
    couldn't be told); and whether those of a recording are still to be found with the level of
    the sound. A place of a voice that is no longer the session's is left out, as stats.py
    leaves it out of the counts. The marks are an extra: a recording whose marks can't be made
    has none, and the page is shown all the same."""
    person_of, _ = stats.people(entry.session)
    out, pending = {}, False
    for rec in entry.session.get("recordings", []):
        try:
            found = entry.talkover_events(rec["id"])
            if found is None:
                continue
            events, fresh = found
            out[rec["id"]] = [{**mark, "louder": talkover.louder(mark)} for mark in events
                              if person_of.get(mark["by"]) is not None and person_of.get(mark["over"]) is not None
                              and person_of[mark["by"]] != person_of[mark["over"]]]
            pending = pending or not fresh
        except Exception:  # noqa: BLE001 - the rest of the page stands without them
            log.exception("Where people started over each other in %s/%s could not be marked", entry.id, rec["id"])
    return out, pending


def slides_info(entry: Entry, base: str | None = None) -> dict:
    """For the session page: the slides found in each recording's picture whose slides have
    been looked for (none found: no ``items``), each with its picture at full size and small,
    and the words read on it. A slide whose picture isn't here (a sidecar that came without
    them) is left out; one shown again whose first showing is left out stands for itself.
    ``base`` is where the session's routes are (session_path)."""
    base = base or session_path(entry)
    out = {}
    for rec in entry.session.get("recordings", []):
        found = entry.slides(rec["id"])
        if found is None:
            continue
        items, here = [], {}
        for item in found["items"]:
            if not (entry.folder / SLIDES_DIR / item["file"]).is_file():
                continue
            here[item["id"]] = item
            first = here.get(item["again"])
            url = f"{base}/slides/{quote(rec['id'])}/{quote(item['file'])}"
            items.append({"id": item["id"], "t": item["t"], "end": item["end"], "url": url, "thumb": f"{url}?w=320",
                          "width": item["width"], "height": item["height"],
                          "again": first["id"] if first else None, "text": first["text"] if first else item["text"]})
        out[rec["id"]] = {"at": found["at"], "items": items}
    return out


def scaled_jpeg(data: bytes, width: int) -> bytes | None:
    """A JPEG scaled down to ``width`` pixels across; None if it is that narrow already. The
    decoder is asked for the picture already reduced as near that size as it can make it
    (``draft``), which takes a fraction of the time of decoding it whole."""
    from PIL import Image

    with Image.open(io.BytesIO(data)) as image:
        if image.width <= width:
            return None
        height = max(1, round(image.height * width / image.width))
        image.draft("RGB", (width, height))
        small = image.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    small.save(out, format="JPEG", quality=82)
    return out.getvalue()


@functools.lru_cache(maxsize=512)
def _small_slide(path: str, changed: int, width: int) -> bytes | None:
    return scaled_jpeg(Path(path).read_bytes(), width)


def small_picture(path: Path, width: int) -> bytes | None:
    """A slide's picture ``width`` pixels across (``scaled_jpeg``). A picture's name is never
    used for another, so the last few hundred made are kept in memory, by the file as it is
    (``changed``: its time), for the next browser that asks."""
    return _small_slide(str(path), path.stat().st_mtime_ns, width)


#: Names for the models the app transcribes with on the phone (its SpeechModel.ID).
PHONE_MODELS = {"parakeet-unified-en-0.6b": "Parakeet 0.6B (phone)"}


def mic_has_meeting_of(entry: Entry, rec_id: str) -> bool | None:
    """Whether a two-channel recording's microphone has the meeting's sound too, from what was
    measured of its audio as it is now (channels.mic_has_meeting): None if nothing was."""
    lag = entry.channel_lag(rec_id)
    if lag is None:
        return None
    share = entry.stream_info(rec_id)["lag"].get("copied")
    return mic_has_meeting(lag["ms"], share if isinstance(share, (int, float)) and not isinstance(share, bool) else None)


def recording_info(app: App, entry: Entry, rec: dict) -> dict:
    owned = entry.desktop_transcript(rec["id"])
    phone_model = rec.get("transcriptModel") if isinstance(rec.get("transcriptModel"), str) else None
    if owned is not None and owned.get("live"):
        # A stream's live text: shown as the transcript until the job's replaces it.
        source, name = "live", owned.get("modelName") or "Live text"
    elif owned is not None:
        source = "phone-edited" if owned.get("origin") == "phone" or owned["model"] == PHONE_MODEL else "desktop"
        name = PHONE_MODELS.get(owned["model"], "Phone") if source == "phone-edited" else (owned.get("modelName") or app.registry.name_of(owned["model"]))
    elif rec.get("transcript") is not None:
        source, name = "phone", PHONE_MODELS.get(phone_model or "", "Phone")
    else:
        source, name = None, None
    return {
        "id": rec["id"],
        "file": rec["file"],
        "createdAt": rec.get("createdAt", 0),
        "durationMs": entry.audio_duration_ms(rec),
        "hasAudio": entry.audio_file(rec) is not None,
        "transcriptSource": source,
        "model": owned["model"] if owned else phone_model,
        "modelName": name,
        "edited": bool(owned and owned.get("edited")),
        # What told the speakers apart, when it wasn't the model that made the transcript: "screen",
        # or the model that tells voices apart, run for its turns alone (and what that is called).
        "speakersFrom": owned.get("speakersFrom") if owned else None,
        "speakersName": app.registry.name_of(owned["speakersFrom"]) if owned and owned.get("speakersFrom") not in (None, naming.SCREEN) else None,
        "transcribedAt": owned.get("createdAt") if owned else None,
        # What it ran on: signed in, nobody's to see (beside somebody else's recording a job may
        # run on the processor: jobs.UNSHOWN).
        "device": owned.get("device") if owned and not app.owner else None,
        "quality": owned.get("quality") if owned else None,
        "segments": len(rec.get("transcript") or []),
        # What its two channels are, for a meeting recorded from a browser: ["recorder", "meeting"]
        # (the microphone of whoever recorded it, and the meeting's sound). None: nothing is known.
        "channelRoles": entry.channel_roles(rec["id"]),
        # For those, how far apart the two are, so that the page plays them in step (channels.py):
        # {"ms": 480}, how much later the meeting's sound is on its own channel than on the
        # microphone; {"ms": None} where the microphone holds no copy of it; None: not measured yet.
        "channelLag": entry.channel_lag(rec["id"]),
        # For those, whether the microphone has the meeting's sound too (loudspeakers in the room),
        # so that the page starts on the meeting's sound alone, or nothing but the person
        # recording (headphones), so that it starts on both: None where that isn't known.
        "micHasMeeting": mic_has_meeting_of(entry, rec["id"]),
        # For those, what the models are to hear of it when it is next transcribed ("both", "meeting"
        # or "mic": Entry.models_hear), and what the transcript it has was made of (None: the
        # recording as it is, or a transcript made before there was a choice).
        "hear": entry.models_hear(rec["id"]),
        "heard": owned.get("heard") if owned else None,
        # Whether who said its lines can be corrected here (None) or why not, and how many lines
        # a person has said somebody else said.
        "cannotCorrectSpeakers": entry.cannot_correct_speakers(rec["id"]),
        "speakersCorrected": len(entry.corrected_lines(rec["id"])),
        # For one that arrived as a stream: whether it is missing part of its sound, as the page
        # that recorded it measured, or as the time its stream ran shows (streams.delivery).
        "delivery": delivery(entry.stream_info(rec["id"]), entry.audio_duration_ms(rec)),
    }


def session_summary(app: App, entry: Entry, jobs: list[dict], base: str | None = None) -> dict:
    """A session as the list shows it; ``base`` is where its routes are (session_path)."""
    s = entry.session
    recs = [recording_info(app, entry, r) for r in s.get("recordings", [])]
    active = [j for j in jobs if j["status"] in ("queued", "running")]
    thumb = entry.thumbnail()
    base = base or session_path(entry)
    return {
        "id": entry.id,
        "title": s.get("title", ""),
        "createdAt": s.get("createdAt", 0),
        "updatedAt": s.get("updatedAt", 0),
        "durationMs": sum(r["durationMs"] for r in recs),
        "noteCount": len(s.get("notes", [])),
        # Who was in it: the names in use, how many people, and how many names wait to be confirmed.
        "people": entry.participants(),
        "photoCount": len(entry.photo_names()),
        "thumbnail": f"{base}/photo/{quote(thumb)}" if thumb else None,
        "recordings": recs,
        "activeJobs": active,
        # (A transcription's: latest_jobs leaves the other kinds out.)
        "lastError": next((j["error"] for j in reversed(latest_jobs(jobs)) if j["status"] == "error" and j["error"] != "Cancelled"), None),
        # Recordings streaming into it right now (see streams.py).
        "streams": app.streams.for_session(entry.id),
    }


def qr_svg(content: str) -> str:
    buf = io.BytesIO()
    segno.make(content, error="m").save(buf, kind="svg", scale=6, border=3, dark="#000", light="#fff", xmldecl=False, svgclass="qr")
    return buf.getvalue().decode()


def pair_info(app: App, port: int, scheme: str = "http", urls: list[str] | None = None) -> dict:
    """The Pair page: the pairing code, and a QR code for each address the phone may reach this
    server by (``urls``; by default, this machine's on the LAN)."""
    token = app.config.token
    if urls is None:
        urls = [f"{scheme}://{ip}:{port}" for ip in netinfo.lan_addresses()]
    codes = []
    for url in urls:
        content = f"audiocool://pair?url={quote(url, safe='')}&token={quote(token, safe='')}"
        codes.append({"url": url, "content": content, "svg": qr_svg(content)})
    return {"token": token, "urls": urls, "codes": codes, "port": port, "name": app.config.name}


def trusted_networks(text: str | Iterable[str]) -> tuple:
    """The proxies whose X-Forwarded-For is believed ($AUDIOCOOL_TRUSTED_PROXIES): addresses
    or networks (``10.0.0.0/8``), separated by commas or spaces. Raises ValueError for one that
    is neither."""
    parts = re.split(r"[,\s]+", text) if isinstance(text, str) else list(text)
    try:
        return tuple(ipaddress.ip_network(p.strip(), strict=False) for p in parts if p.strip())
    except ValueError as e:
        raise ValueError(f"not an address or a network: {e}") from None


def fixed_address(text: str | None) -> str | None:
    """The address the server is reached by, as the Pair page is to give it ($AUDIOCOOL_PUBLIC_URL):
    ``https://audiocool.example.com`` or with a port, and no path. Raises ValueError otherwise."""
    if text is None or not text.strip():
        return None
    parts = urlsplit(text.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.path not in ("", "/") or parts.query or parts.fragment \
            or parts.username or parts.password:
        raise ValueError(f"{text.strip()!r} isn't an address such as https://audiocool.example.com")
    return f"{parts.scheme}://{parts.netloc}"


#: What a request is answered with where pairing is off (403): on the phone API, whatever token
#: it carries, and where a pairing code would be given or made. The phone app shows the words of
#: an answer other than 401 and 404 to its person ("The desktop reported an error (HTTP 403) ...").
PAIRING_OFF = "pairing with a phone is off on this server"
#: The words of $AUDIOCOOL_PAIRING (pairing_setting) that leave pairing on, and those that turn it off.
PAIRING_ON_WORDS, PAIRING_OFF_WORDS = ("", "1", "yes", "true", "on"), ("0", "no", "false", "off")


def pairing_setting(text: str | None) -> bool:
    """Whether phones are paired, as $AUDIOCOOL_PAIRING says: on unless it says off ("off", "no",
    "false" or "0", in any case); unset or empty is on. Raises ValueError for anything else, so
    that a server meant to have pairing off doesn't start with it on for a word it didn't know."""
    value = (text or "").strip().lower()
    if value in PAIRING_ON_WORDS:
        return True
    if value in PAIRING_OFF_WORDS:
        return False
    raise ValueError(f"{(text or '').strip()[:40]!r} is neither on nor off")


#: The most characters a person's glossary may have (the Settings page takes no more).
GLOSSARY_MAX = 4000

#: Where the page's Sign out goes on a server people sign in to, unless $AUDIOCOOL_SIGNOUT_URL says
#: otherwise: the proxy's own, which ends its session (its cookie) and no more.
SIGNOUT_URL = "/oauth2/sign_out"


def signout_address(text: str | None) -> str:
    """The address the page's Sign out goes to ($AUDIOCOOL_SIGNOUT_URL): a path on this server
    (``/oauth2/sign_out?rd=...``) or an http(s) address, as the deployment builds it to end the
    provider's session too; SIGNOUT_URL when unset or empty. Raises ValueError for anything else
    (another scheme, a path that leaves the server, spaces or control characters)."""
    if text is None or not text.strip():
        return SIGNOUT_URL
    text = text.strip()
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in text) or "\\" in text:
        raise ValueError(f"{text[:120]!r} has spaces or control characters in it")
    parts = urlsplit(text)
    if parts.scheme or parts.netloc:
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
            raise ValueError(f"{text[:120]!r} isn't an address such as https://audiocool.example.com/oauth2/sign_out")
    elif not text.startswith("/") or text.startswith("//"):
        raise ValueError(f"{text[:120]!r} isn't a path on this server (/oauth2/sign_out) or an https:// address")
    return text


def wants_page(headers) -> bool:
    """Whether a request is a browser's for a page to show: a navigation (the address bar, a
    link, a redirect), not a script's fetch, an image or a stylesheet. A browser says so in
    Sec-Fetch-Mode where it sends it, which is the surest sign: a script may ask for text/html
    too. It doesn't send that header to an http address that isn't this computer (only to a
    secure context), and older browsers send none; then an Accept that names text/html first,
    or with no other type above it, is a navigation's (a fetch's own is */*, curl's too)."""
    mode = headers.get("sec-fetch-mode")
    if mode is not None:
        return mode.strip().lower() == "navigate"
    best: dict[str, float] = {}
    for part in (headers.get("accept") or "").split(","):
        kind, *params = [p.strip() for p in part.split(";")]
        quality = 1.0
        for param in params:
            name, _, value = param.partition("=")
            if name.strip().lower() == "q":
                try:
                    quality = float(value)
                except ValueError:
                    quality = 0.0
        if kind:
            best[kind.lower()] = max(quality, best.get(kind.lower(), 0.0))
    html_q = max(best.get("text/html", 0.0), best.get("application/xhtml+xml", 0.0))
    return html_q > 0 and all(q <= html_q for kind, q in best.items() if kind not in ("text/html", "application/xhtml+xml"))


#: The refusal's page (refusal_page): its own style, allowed by its hash and nothing else. Dark, as
#: the app and the sign-in pages are unless the person chose otherwise (a choice this page, which
#: runs no script, can't read), in the app's dark colours (app.css).
_REFUSAL_STYLE = ("body{font:16px/1.5 system-ui,sans-serif;margin:0;padding:12vh 1.5rem;color:#e9ebf1;background:#0e1015;color-scheme:dark}"
                  "main{max-width:32rem;margin:0 auto}h1{font-size:1.25rem;margin:0 0 .75rem}p{margin:0 0 1rem}"
                  "a{display:inline-block;padding:.5rem 1rem;border-radius:6px;background:#7c8cff;color:#0c0f1d;text-decoration:none}")
_REFUSAL_CSP = (f"default-src 'none'; style-src 'sha256-{base64.b64encode(hashlib.sha256(_REFUSAL_STYLE.encode()).digest()).decode()}'; "
                "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def refusal_page(message: str, signout: str, status: int = 403, headers: dict | None = None) -> Response:
    """The page a browser is shown when the server won't let its person in (they are in neither
    group, or have left the users group): the refusal's words, and a way to sign out at the
    address the page's own Sign out goes to (signout_address), so that the next person on that
    browser isn't kept out by the refused one's sessions. Nothing of the app's: no script, no
    picture, nothing fetched, and a policy that lets nothing else run or load; kept by no cache."""
    body = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>AudioCool</title><style>{_REFUSAL_STYLE}</style></head><body><main>'
            f'<h1>AudioCool: {html.escape(message)}</h1>'
            '<p>Sign out, so that you or somebody else can sign in with an account that may use it.</p>'
            f'<p><a id="sign-out" href="{html.escape(signout, quote=True)}">Sign out</a></p></main></body></html>\n')
    return Response(body.encode(), status_code=status, media_type="text/html; charset=utf-8", headers={
        **(headers or {}), "Cache-Control": "no-store", "Content-Security-Policy": _REFUSAL_CSP, "X-Frame-Options": "DENY",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"})


#: The waiting page's style (waiting_page): the refusal's, and its second link plainer than the first.
_WAITING_STYLE = (_REFUSAL_STYLE + "a+a{margin-left:.5rem;background:none;color:#a6b1ff;box-shadow:inset 0 0 0 1px #353a46}")
_WAITING_CSP = (f"default-src 'none'; style-src 'sha256-{base64.b64encode(hashlib.sha256(_WAITING_STYLE.encode()).digest()).decode()}'; "
                "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def waiting_page(standing: str, signout: str, check_again: str, status: int = 403) -> Response:
    """The page a browser of somebody who signed up is shown until an admin lets them in
    (signups.py; ``standing`` is Signups.standing's): that they have signed up and wait, or that an
    admin has turned them away, with a way to check again (``check_again``: a new sign-in at the
    provider, which gives a token that names their groups as they are then, and so the app once
    they are let in) and a way to sign out (as refusal_page's). Like that page, nothing of the
    app's and nothing of anybody's: no script, no picture, nothing fetched, kept by no cache."""
    if standing == "turned-away":
        title, said = ("An admin has turned your sign-up away",
                       "You can't use this AudioCool. If you think that is a mistake, ask one of its admins: they can still "
                       "let you in, and Check again then takes you in.")
    else:
        title, said = ("You have signed up for AudioCool",
                       "An admin of this AudioCool has still to let you in. Until one does, nothing of it is shown to you here. "
                       "Once an admin has let you in, Check again takes you in.")
    body = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>AudioCool</title><style>{_WAITING_STYLE}</style></head><body><main id="{html.escape(standing, quote=True)}">'
            f'<h1>{html.escape(title)}</h1><p>{html.escape(said)}</p>'
            f'<p><a id="check-again" href="{html.escape(check_again, quote=True)}">Check again</a>'
            f'<a id="sign-out" href="{html.escape(signout, quote=True)}">Sign out</a></p></main></body></html>\n')
    return Response(body.encode(), status_code=status, media_type="text/html; charset=utf-8", headers={
        "Cache-Control": "no-store", "Content-Security-Policy": _WAITING_CSP, "X-Frame-Options": "DENY",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"})


# ---------------------------------------------------------------------------------------------


def create_app(app: App, port: int = 8765, remote_ui: bool = False, hosts: Iterable[str] = (), https: bool = False,
               certificate: Path | None = None, verifier: Verifier | None = None, spaces: Spaces | None = None,
               space: Space | None = None, trusted_proxies: str | Iterable[str] = (), public_address: str | None = None,
               signout: str | None = None, tokens_lapse_days: float | None = None, teams: Any = None,
               peers: Callable[[Space], FastAPI] | None = None, signups: Any = None, pairing: bool = True) -> FastAPI:
    """``remote_ui`` serves the web UI to other machines too; ``hosts`` are further names this
    server is reached by; ``https`` says the server is started with a certificate, and
    ``certificate`` is that certificate's file where it was made here (self-signed), for an
    agent's computer to trust. ``verifier`` switches on sign-in through a provider (the module's
    docstring); without it, nothing of that is in the way. With it, ``spaces`` are everybody's
    spaces (by default, the App's: spaces.Spaces.of_app), and the server made is the guard and
    the admin's routes in front of the routes of each space. ``space`` is for that: the routes of
    one person's space, for their App, with no guard of their own. Signed in, ``trusted_proxies``
    are the proxies whose X-Forwarded-For says where a request came from (trusted_networks), and
    ``public_address`` is the address the Pair page gives (fixed_address) instead of the one a
    request names, and a name of the server's own (for /mcp's Origin check); ``signout`` is the
    address the page's Sign out goes to (signout_address); ``tokens_lapse_days`` how long a
    person's pairing code and agent token work after their last browser sign-in (spaces.py);
    ``teams`` the teams kept in the provider's groups (teams.Teams, None while they are off),
    whose routes the signed-in server has, and which each space's routes are given too. ``peers``,
    for a space's routes, gives the routes of another space, whose meetings shared with this one's
    person its agents read (sharing.py). ``signups`` are the people who signed up at the provider
    and wait for an admin (signups.Signups, None while sign-up is off): the guard shows them the
    waiting page, the signed-in server has the admins' routes, and each space's routes tell an
    admin's page how many wait. ``pairing`` False turns pairing with a phone off (the module's
    docstring): the guard refuses the phone API, and so do the routes of the pairing code,
    each space's and the admin's."""
    trusted = trusted_networks(trusted_proxies)
    public_address = fixed_address(public_address)
    signout = signout_address(signout)
    api = FastAPI(title="AudioCool Desktop", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    api.state.app = app
    # A space's routes are a server of their own behind the signed-in one, and are signed in too.
    api.state.signin = verifier is not None or space is not None
    lib = app.library
    # Whether answers say which folder of this computer the library and a session are in: on the
    # single-user app, whose person chooses it; never to people signed in to a server, who are not
    # to learn where it keeps anything, so that nobody can go and find it there (_HidePaths too).
    shows_folders = space is None
    url_scheme = "https" if https else "http"
    local_addrs = netinfo.all_local_addresses()
    own_names = {h.strip().lower() for h in hosts if h.strip()} | {"localhost"}
    if public_address:  # the address the deployment gives for the server is one of its names
        own_names.add((urlsplit(public_address).hostname or "").lower())
    if remote_ui:  # (looking up the full name can take a moment, so only when it is needed)
        node = os.uname().nodename.lower()
        own_names |= {node, f"{node}.local", socket.getfqdn().lower()}
    failures: dict[str, list[float]] = {}  # address -> times of recent wrong pairing codes
    penalty: dict[str, asyncio.Lock] = {}
    last_prune = [0.0]

    async def throttle_failure(ip: str) -> None:
        """After 10 wrong codes in a minute from one address, answer its wrong guesses one at a
        time, a second apart, however many it sends in parallel."""
        now = time.monotonic()
        if len(failures) > 1000 and now - last_prune[0] > 30:  # forget addresses that stopped guessing
            last_prune[0] = now
            for key in [k for k, v in failures.items() if not v or now - v[-1] > 60]:
                failures.pop(key, None)
                penalty.pop(key, None)
        recent = [t for t in failures.get(ip, []) if now - t < 60]
        recent.append(now)
        failures[ip] = recent[-50:]
        if len(recent) > 10:
            async with penalty.setdefault(ip, asyncio.Lock()):
                await asyncio.sleep(1.0)

    def client_address(request: Request) -> str:
        """Where a request came from, for throttling wrong codes: the address it was made from,
        unless that is a trusted proxy, whose X-Forwarded-For is then read from its end, past
        each trusted proxy, to the first address that isn't one."""
        found = request.client.host if request.client else "?"
        hops = [h.strip() for value in request.headers.getlist("x-forwarded-for") for h in value.split(",")]
        while hops and is_trusted(found):
            hop = hops.pop()
            try:
                ipaddress.ip_address(hop)
            except ValueError:
                break  # not an address: the proxy's is the last one known
            found = hop
        return found

    def is_trusted(address: str) -> bool:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False
        return any(ip in net for net in trusted)

    def is_local(request: Request) -> bool:
        client = request.client.host if request.client else ""
        if client.startswith("::ffff:"):
            client = client[7:]
        if not (client.startswith("127.") or client in local_addrs or client == "testclient"):
            return False
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]").lower()
        node = os.uname().nodename.lower()
        return host in {"localhost", "127.0.0.1", "::1", "testserver", node, f"{node}.local", app.config.name.lower()} | local_addrs

    def is_this_server(request: Request) -> bool:
        """Whether a request from another machine names this server in its Host header: one of
        its names, or any address (an address is nobody else's name). A page on another site
        whose own name was made to resolve here (DNS rebinding) names itself, and is refused."""
        host = host_name(request.headers.get("host") or "")
        if host in own_names or host == app.config.name.lower():
            return True
        try:
            ipaddress.ip_address(host)
        except ValueError:
            return False
        return True

    def own_origin(origin: str) -> bool:
        """Whether a web page's origin is this server's own."""
        host = host_name(origin.split("://", 1)[-1])
        return host in own_names or host in local_addrs or host in ("localhost", "127.0.0.1", "::1") or host == app.config.name.lower()

    async def guard(request: Request, call_next):
        path = request.url.path
        if path == "/mcp":
            # Agents (agents.py): with the agent token, from any machine that can reach the port.
            # A web page's request carries its Origin, and none but this server's own is let in.
            origin = request.headers.get("origin")
            if origin and not own_origin(origin):
                return error(403, "no web page may use /mcp")
            if app.config.agent_token is None:
                return error(404, f"agents aren't let in here: Settings › {'Phone and agents' if pairing else 'Agents'} makes a token for them")
            auth = request.headers.get("authorization", "")
            scheme, _, token = auth.partition(" ")
            if scheme.lower() != "bearer" or not token or not app.config.check_agent_token(token):
                await throttle_failure(request.client.host if request.client else "?")
                return error(401, "missing or wrong agent token", {"WWW-Authenticate": "Bearer"})
            return await call_next(request)
        if path.startswith("/api/"):
            if not pairing:  # (no code is looked at, so none is guessed at: nothing to throttle)
                return error(403, PAIRING_OFF)
            auth = request.headers.get("authorization", "")
            scheme, _, token = auth.partition(" ")
            if scheme.lower() != "bearer" or not token or not app.config.check_token(token.strip()):
                await throttle_failure(request.client.host if request.client else "?")
                return error(401, "missing or wrong pairing code", {"WWW-Authenticate": "Bearer"})
            return await call_next(request)
        if not is_local(request):
            if not remote_ui:
                return PlainTextResponse(
                    f"The AudioCool Desktop web UI only opens on this computer: http://localhost:{port}/\n"
                    'To use it from another machine, see docs/desktop/hosting.md, "Serve the web UI to other machines".\n',
                    status_code=403
                )
            if not is_this_server(request):
                name = host_name(request.headers.get("host") or "")[:120]
                return PlainTextResponse(
                    f"This AudioCool Desktop isn't known by the name {name!r}. Open it by its address, "
                    f"or start it with --allow-host {name}\n", status_code=403
                )
        if request.method not in SAFE_METHODS and request.headers.get("x-audiocool") != "1":
            return error(403, "missing X-AudioCool header")
        return web_headers(path, await call_next(request))

    def web_headers(path: str, response: Response) -> Response:
        if path == "/" or path.startswith("/ui/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        # No framing by other sites (clickjacking), no type sniffing, no referrers.
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    async def guard_signed_in(request: Request, call_next):
        """The guard with sign-in through a provider: every request needs a good token from it
        (the module's docstring), whatever address it comes from; a proxy beside the server
        reaches it from this computer, so being local counts for nothing."""
        from . import auth
        from .spaces import NotTheirs

        path = request.url.path
        if path in ("/healthz", "/readyz"):
            return await call_next(request)
        if not pairing and path.startswith("/api/"):
            # Pairing off: the phone API is nobody's, whatever token comes with the request (a
            # provider's, or a code that paired a phone before), so none is looked at.
            return refuse(path, 403, PAIRING_OFF)
        machine = path == "/mcp" or path.startswith("/api/")
        if path == "/mcp":
            origin = request.headers.get("origin")
            if origin and not own_origin(origin):
                return error(403, "no web page may use /mcp")
        scheme, _, bearer = request.headers.get("authorization", "").strip().partition(" ")
        if machine and scheme.lower() != "bearer":
            # The phone's and the agents' routes take only the token their caller sends itself,
            # never one a proxy added for a browser's cookie: else a page on another site could
            # have a signed-in browser send them requests that would carry one.
            return refuse(path, 401, "sign in: send your token as Authorization: Bearer", {"WWW-Authenticate": "Bearer"})
        if machine and bearer.strip() and "." not in bearer:
            # Not a provider's token (a signed token has dots): a person's own pairing code (the
            # phone's, on /api) or agent token (on /mcp), which says whose space it is for.
            return await own_code(request, call_next, path, bearer.strip())
        try:
            identity = await run_in_threadpool(verifier.identify, request.headers)
        except auth.AuthError as e:
            log.info("Refused %s %s: %s", request.method, path[:200], e)
            if isinstance(e, auth.NotAllowed) and from_browser(e.identity):
                # The provider says they are no longer in the users group: their phone's code and
                # their agents' token stop now, not when the days run out (spaces.py).
                await run_in_threadpool(spaces.refused, e.identity)
            # Somebody who signed up and waits for an admin, or was turned away (signups.py), is
            # refused as anybody in neither group is, in words of their own.
            standing = await run_in_threadpool(signups.standing, e.identity) \
                if isinstance(e, auth.NotAllowed) and signups is not None else None
            if isinstance(e, auth.NotAllowed) and not machine and not path.startswith(("/ui/api/", "/static/")) \
                    and request.method in ("GET", "HEAD") and wants_page(request.headers):
                # A browser's page: the refusal says the same, and gives a way to sign out (with
                # it, the sessions the refused person holds at the proxy and the provider end, so
                # that the next person on that browser can sign in). Everything else, the static
                # files among them, keeps its answer.
                if standing is not None:
                    from .signups import CHECK_AGAIN

                    return waiting_page(standing, signout, CHECK_AGAIN, e.status)
                return refusal_page(e.public, signout, e.status)
            if standing is not None:
                from .signups import TURNED_AWAY, WAITING

                return refuse(path, e.status, TURNED_AWAY if standing == "turned-away" else WAITING)
            return refuse(path, e.status, e.public, {"WWW-Authenticate": 'Bearer error="invalid_token"'} if e.status == 401 else None)
        except Exception as e:  # noqa: BLE001 (a surprise is a refusal, in one line, never a 500 with a traceback)
            log.warning("Refused %s %s: checking its token failed (%s: %s)", request.method, path[:200], type(e).__name__, str(e)[:80])
            return refuse(path, 401, auth.BadToken.public, {"WWW-Authenticate": 'Bearer error="invalid_token"'})
        if identity is None:
            return refuse(path, 401, "sign in first", {"WWW-Authenticate": "Bearer"})
        request.state.identity = identity
        # The deployment's users and admins groups, which a space's routes aren't given: the page
        # is told which of the person's groups they are (signed_in).
        request.state.signin_groups = (verifier.settings.users_group, verifier.settings.admins_group)
        try:
            request.state.space = await run_in_threadpool(spaces.of, identity, from_browser(identity))
        except NotTheirs as e:
            if not machine and not path.startswith(("/ui/api/", "/static/")) and request.method in ("GET", "HEAD") \
                    and wants_page(request.headers):
                return refusal_page(e.public, signout, e.status)
            return refuse(path, e.status, e.public)
        if machine:
            return await call_next(request)
        if request.method not in SAFE_METHODS and request.headers.get("x-audiocool") != "1":
            return error(403, "missing X-AudioCool header")
        response = web_headers(path, await call_next(request))
        if path == "/" or path.startswith("/ui/api/"):
            # A browser that people take turns on keeps nothing of anybody's: not a picture, a
            # sound, a transcript or an export in its cache, nor the page in its back-and-forward
            # cache, for the next person to be shown after a sign-out.
            response.headers["Cache-Control"] = "no-store"
        return response

    def from_browser(identity) -> bool:
        """Whether a provider's token was issued to the proxy's own client: a sign-in through the
        browser, which is what keeps a person's codes from lapsing (spaces.py)."""
        return identity is not None and identity.client == verifier.settings.audience

    async def own_code(request: Request, call_next, path: str, presented: str) -> Response:
        """Lets a phone or an agent in by its owner's pairing code or agent token (spaces.py)."""
        if request.headers.get("x-forwarded-access-token"):
            # A provider's token beside a code: which of them counts is not to be guessed.
            return refuse(path, 401, "sign in again", {"WWW-Authenticate": 'Bearer error="invalid_token"'})
        agent = path == "/mcp"
        found = await run_in_threadpool(spaces.by_agent_token if agent else spaces.by_pairing_code, presented)
        lapsed = spaces.lapsed(found) if found is not None else None
        if lapsed is not None:
            # Answered as a wrong one is: the caller learns nothing of whose it was.
            log.info("Refused %s %s: the %s of %s (%s) has lapsed: %s", request.method, path[:200],
                     "agent token" if agent else "pairing code", found.profile.get("username"), found.key, lapsed)
        if found is None or lapsed is not None:
            await throttle_failure(client_address(request))
            return refuse(path, 401, "missing or wrong agent token" if agent else "missing or wrong pairing code", {"WWW-Authenticate": "Bearer"})
        request.state.identity = found.identity("agent" if agent else "phone")
        request.state.space = found
        request.state.by_code = "agent" if agent else "phone"  # (and not a provider's token: sharer)
        # As for a provider's token: the deployment's users and admins groups (sees_figures).
        request.state.signin_groups = (verifier.settings.users_group, verifier.settings.admins_group)
        return await call_next(request)

    def refuse(path: str, status: int, message: str, headers: dict | None = None) -> Response:
        """JSON for the APIs, a line of text for a page."""
        if path == "/mcp" or path.startswith(("/api/", "/ui/api/")):
            return error(status, message, headers)
        return PlainTextResponse(f"AudioCool: {message}\n", status_code=status, headers=headers)

    if verifier is not None and space is None and spaces is None:
        from .spaces import Spaces as _Spaces

        spaces = _Spaces.of_app(app)
    if spaces is not None and tokens_lapse_days is not None:
        spaces.lapse_days = tokens_lapse_days
    if space is None:
        api.middleware("http")(guard if verifier is None else guard_signed_in)
    else:  # a space's routes are behind the signed-in server's guard, and take nothing else
        api.add_middleware(_OnlyItsOwner, space=space)
        # Nor does anything they answer say where the server keeps it: its folders are taken out of
        # every answer in JSON, the words of an error or of a job that failed among them (_HidePaths).
        system = getattr(app.config, "system", None)
        api.add_middleware(_HidePaths, roots=[lib.root, app.config.home, *((system.home, system.library) if system is not None else ())])

    if verifier is not None and space is None:
        @api.get("/healthz")
        def healthz():
            """For the cluster's liveness probe: the server answers. Nothing about sign-in."""
            return {"ok": True}

        @api.get("/readyz")
        def readyz():
            """For the readiness probe: tokens can be checked now (the provider's keys are had).
            Why not goes to the log, not to whoever asks."""
            why = verifier.ready()
            if why is not None:
                log.warning("Not ready: %s", why)
                return error(503, "sign-in is unavailable at the moment")
            return {"ok": True}

    @api.exception_handler(NotSignedIn)
    async def _nobody(_: Request, exc: NotSignedIn):
        return error(401, "sign in first", {"WWW-Authenticate": "Bearer"})

    @api.exception_handler(BadInput)
    async def _bad(_: Request, exc: BadInput):
        return error(400, str(exc))

    @api.exception_handler(Changed)
    async def _changed(_: Request, exc: Changed):
        return error(409, str(exc))

    @api.exception_handler(NotFound)
    async def _missing(_: Request, exc: NotFound):
        return error(404, str(exc))

    @api.exception_handler(MovedRefused)
    async def _not_put(_: Request, exc: MovedRefused):
        # (Nothing put into a team's library that is being deleted, or has been: Spaces.putting_into.)
        return error(exc.status, str(exc))

    @api.exception_handler(Conflict)
    async def _conflict(_: Request, exc: Conflict):
        # A piece of a stream sent at the wrong offset: the sender carries on from the right one.
        return JSONResponse({"error": f"wrong offset: {exc}", "offset": exc.offset, "durable": exc.durable}, status_code=409)

    @api.exception_handler(Ahead)
    async def _ahead(_: Request, exc: Ahead):
        # A picture of a moment the stream's audio hasn't reached: the sender sends it again later.
        return JSONResponse({"error": str(exc), "durationMs": exc.position_ms}, status_code=409)

    @api.exception_handler(RequestValidationError)
    async def _invalid(_: Request, exc: RequestValidationError):
        return error(400, "invalid request")

    @api.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        return error(exc.status_code, str(exc.detail) if exc.detail else "error")

    if verifier is not None and space is None:
        signed_in_routes(api, spaces, lambda each, peers: create_app(each.app, port=port, remote_ui=remote_ui, hosts=hosts, https=https,
                                                                      certificate=certificate, space=each, spaces=spaces,
                                                                      public_address=public_address, signout=signout, teams=teams,
                                                                      peers=peers, signups=signups, pairing=pairing),
                         teams, signups, pairing)
        return api

    def entry_or_404(sid: str) -> Entry:
        check_session_id(sid)
        entry = lib.get(sid)
        if entry is None:
            raise NotFound(f"unknown session {sid}")
        return entry

    def submit_jobs(entry: Entry, body: Any, admin: bool = False, into: App | None = None) -> list[dict]:
        """Queues the transcription a request asks for (transcription_asked), as this space's
        jobs, or ``into``'s: the App of the team's library a meeting was uploaded into, whose
        default model it gets."""
        into = into or app
        model, targets = transcription_asked(entry, body, admin, default=into.registry.default_id)
        return [into.jobs.submit(entry.id, r["id"], model) for r in targets]

    def is_admin(request: Request) -> bool:
        """Whether the request is an admin's of a server people sign in to (through the browser)."""
        return space is not None and identity_of(request).admin

    def model_on_server(model: str, admin: bool) -> None:
        """A model a request names must be one the server can run. A server that fetches no model
        (on a models volume, or with downloads switched off: Registry.fetches) refuses one that
        isn't there, to anybody. Signed in, it must be one the server has: it fetches none for
        anybody but an admin (App.may_load), whose asking lets it (App.allow_fetch)."""
        spec = app.registry.get(model)
        if spec is not None and not app.registry.fetches and not app.registry.there(spec):
            raise BadInput(f"{spec.name} isn't on this server, which downloads no model: see /api/v1/ping for the ones it has")
        if space is None or spec is None or app.may_load(spec):
            return
        if not admin:
            raise BadInput(f"{spec.name} isn't on this server: an admin of the server can put it there")
        app.allow_fetch(spec.id)

    def transcription_asked(entry: Entry, body: Any, admin: bool = False, default: str | None = None) -> tuple[str, list[dict]]:
        """The model and the recordings a request to transcribe asks for, checked. ``admin``:
        it is an admin's, who may name a model the server doesn't have yet (model_on_server).
        ``default``: the model where it names none (this space's default where not given)."""
        if body is None:
            body = {}
        if not isinstance(body, dict):
            raise BadInput("expected a JSON object")
        model = body.get("model")
        if model is None:
            model = default or app.registry.default_id
        if not isinstance(model, str) or app.registry.get(model) is None:
            raise BadInput(f"unknown model {model!r}; see /api/v1/ping for the list")
        if body.get("model") is not None:
            model_on_server(model, admin)
        elif not app.registry.fetches and not app.registry.there(app.registry.get(model)):
            # The default is one there to run while any is (Registry.default_id). With none there,
            # the job could only fail: it is refused as the default named would be.
            model_on_server(model, admin)
        rec_ids = body.get("recordingIds")
        recs = entry.session.get("recordings", [])
        if rec_ids is None:
            targets = [r for r in recs if entry.has_audio(r)]
            if not targets:
                raise BadInput("none of this session's recordings has its audio uploaded yet")
        else:
            if not isinstance(rec_ids, list) or not all(isinstance(r, str) for r in rec_ids):
                raise BadInput("recordingIds must be a list of recording ids or null")
            targets = []
            for rid in dict.fromkeys(rec_ids):
                rec = entry.recording(rid)
                if rec is None:
                    raise BadInput(f"unknown recording {rid!r}")
                if not entry.has_audio(rec):
                    raise BadInput(f"the audio for recording {rid!r} ({rec['file']}) hasn't been uploaded yet")
                targets.append(rec)
        return model, targets

    def import_result(entry: Entry, created: bool, transcribe: bool, into: Space | None = None) -> JSONResponse:
        """The answer to a media import: 201 with the new session's id and title, and the jobs
        queued to transcribe it with the default model, as if the phone had asked. A file the
        library already has is a 200 with the session it made the first time, left as it is.
        ``into``: the team's library it was uploaded into, whose jobs they are; the answer says
        which space the session is in (``space``), through the web UI's routes signed in."""
        there = into.app if into is not None else app
        jobs = submit_jobs(entry, None, into=there) if created and transcribe else []
        if created:
            # A video's screen is read without asking, after the transcription, and its slides are
            # looked for. (The transcription itself has the voices told apart afterwards, where a
            # model for that is set up.)
            there.queue_screen(entry.id)
            there.queue_slides(entry.id)
        if into is not None and into.team is not None and not there.jobs.active_for(entry.id, there.PICTURES_WAIT_FOR):
            # Into a team's library with no first jobs: nobody's voice library names it, its adder's
            # included (App.settle_names).
            there.settle_names(entry.id)
        body = {"id": entry.id, "title": entry.session.get("title", ""), "created": created, "jobs": [queued_job(j) for j in jobs]}
        if into is not None:
            body["space"] = into.key
        return JSONResponse(body, status_code=201 if created else 200)

    def asked_sharing(request: Request, asked: Any, before: list[dict] | None = None, team: Any = None) -> list[dict]:
        """The shares a request gives a meeting of this space's (or one made in the library of
        ``team``, a teams.Team, which is nobody's), checked (checked_shares)."""
        owner = None if team is not None else space.profile.get("subject")
        return checked_shares(identity_of(request), teams, spaces, owner, asked, before or [])

    def web_ui(request: Request) -> bool:
        """Whether a request is signed in, through the web UI's routes: only those take what the
        phone's don't (whom a meeting is shared with, the team it goes to), as anything else a
        request says that the route doesn't know is taken for nothing there."""
        return space is not None and request.scope["path"].startswith("/ui/api/")

    def sharing_asked(request: Request, asked: Any, team: Any = None) -> list[dict] | None:
        """Whom the meetings a request makes (a stream's new session, an import's) are to be
        shared with, checked: on a server people sign in to, and through the web UI's routes.
        None where it says nothing of it. Elsewhere it is taken for nothing, as anything else a
        request says that the route doesn't know: the phone's routes are as they were. In the
        library of ``team`` (a teams.Team) only its owners and the server's admins share
        beyond the team (anybody on it may ask for no share)."""
        if asked is None or not web_ui(request):
            return None
        shares = asked_sharing(request, asked, team=team)
        if team is not None and shares:
            who = identity_of(request)
            if not (who.admin or sharing.owns_team(who.groups, team.path)):
                raise StarletteHTTPException(403, "only the team's owners and admins share its meetings beyond the team")
        return shares

    def sharing_in_query(request: Request, team: Any = None) -> list[dict] | None:
        """sharing_asked for an upload, whose sharing is in ``?sharing=`` (URL-encoded JSON, as
        the body of PUT /ui/api/sessions/{id}/sharing)."""
        text = request.query_params.get("sharing")
        if text is None or not web_ui(request):
            return None
        try:
            asked = json.loads(text)
        except ValueError as e:
            raise BadInput('sharing is JSON: {"shares": [{"kind": "person", "subject": "...", "role": "viewer"}, ...]}') from e
        return sharing_asked(request, asked, team=team)

    async def team_in_query(request: Request) -> Any:
        """The team an upload is to go into (``?team=``, the team's id; team_named), through the
        web UI's routes signed in, as a teams.Team; None where it names none."""
        named = request.query_params.get("team")
        if named is None or not web_ui(request):
            return None
        return (await run_in_threadpool(team_named, spaces, teams, identity_of(request), named, False))[1]

    async def library_of(request: Request, team: Any) -> Space:
        """The library of ``team`` (a teams.Team, as team_named found it), made the first time a
        meeting goes into it, once what the request asks has been checked and what it sends has
        arrived: a refused request makes none. Asked inside ``spaces.putting_into(team.id)``, so
        that the team isn't deleted before the meeting is in."""
        return await run_in_threadpool(spaces.team_space, identity_of(request).issuer, team)

    def added_here(request: Request) -> dict:
        """The team record of a meeting that the request's person records or uploads into a
        team's library (sharing.added): named by their voice library until its first jobs are
        done."""
        return sharing.added(identity_of(request), names_from=space.key)

    async def receive_import(request: Request) -> Response:
        """Takes an uploaded audio or video file (the raw body) into the library as a session,
        shared as ``?sharing=`` says (sharing_in_query) where it is a new one, and made in the
        library of the team ``?team=`` names (team_in_query), signed in, where it names one."""
        query = request.query_params
        name = media.file_name(query.get("name", ""))
        if not name:
            raise BadInput("name is required: the file's name, as in ?name=meeting.m4a")
        transcribe = query.get("transcribe", "1").lower()
        if transcribe not in ("1", "true", "0", "false"):
            raise BadInput("transcribe must be 1 or 0")
        modified = query.get("modified") or None  # the file's own date, which an upload doesn't carry
        if modified is not None:
            if not (modified.isdecimal() and len(modified) <= 15 and int(modified) <= fmt.MAX_MS):
                raise BadInput("modified must be a time in milliseconds")
            modified = int(modified)
        named = await team_in_query(request)
        shares = sharing_in_query(request, team=named)  # (checked before anything is received)
        # Received next to the library's folders (a team's library is beside its adder's), so a
        # file kept as it is only has to be renamed.
        tmp = lib.root / f".import-{secrets.token_hex(6)}.part"
        into = None
        try:
            try:
                size = await receive_to_file(request, tmp, IMPORT_LIMIT)
            except ClientDisconnect:
                return Response(status_code=400)
            if size == 0:
                raise BadInput("the request has no body: send the file's bytes")
            if named is None:
                entry, created = await run_in_threadpool(functools.partial(lib.import_media, tmp, name, modified_ms=modified, move=True,
                                                                           shares=shares))
            else:
                await run_in_threadpool(media.probe, tmp)  # (what isn't audio or video makes the team no library)
                with spaces.putting_into(named.id):
                    into = await library_of(request, named)
                    entry, created = await run_in_threadpool(functools.partial(into.app.library.import_media, tmp, name, modified_ms=modified,
                                                                               move=True, shares=shares, team=added_here(request)))
        finally:
            tmp.unlink(missing_ok=True)
        return import_result(entry, created, transcribe in ("1", "true"), into=into or (space if web_ui(request) else None))

    # ---------------------------------------------------------------------------------------
    # Streams: recordings that arrive in pieces (streams.py). The phone API and the web UI's
    # have the same routes, added to each below by stream_routes().

    def lines_held(request: Request) -> int:
        """?lines=N: how many of the stream's live lines the sender has, so only the rest are sent."""
        return whole_number(request, "lines") or 0

    async def stream_create(request: Request):
        """Starts a stream. A new session may be shared from the start: ``"sharing"``, as the
        body of PUT /ui/api/sessions/{id}/sharing (sharing_asked). Signed in, through the web
        UI's routes, it may be made in the library of a team the person is on: ``"team"``, the
        team's id (team_named). The stream is theirs all the same (its routes are theirs, and
        it counts among theirs), its meeting the team's, whose jobs it gets as it ends; the
        answer says which space the meeting is in (``space``)."""
        body = await read_json(request)
        rate, channels, source, sid, title, roles = check_format(body)
        named = body.get("team") if web_ui(request) else None
        if named is not None and sid is not None:
            raise BadInput('"team" and "sessionId" together: a recording into a meeting that is there goes where that meeting is')
        team = (await run_in_threadpool(team_named, spaces, teams, identity_of(request), named, False))[1] if named is not None else None
        shares = sharing_asked(request, body.get("sharing"), team=team)
        if sid is not None and shares is not None:
            raise BadInput("a recording into a meeting that is there leaves whom it is shared with as it is: "
                           "PUT /ui/api/sessions/{id}/sharing changes that")
        if sid is not None:
            entry_or_404(sid)
        into = None
        if team is None:
            stream = await run_in_threadpool(functools.partial(app.streams.create, rate, channels, source, sid, title, roles, shares=shares))
        else:
            app.streams.manager.room_for(space.key)  # (a stream refused makes the team no library)
            with spaces.putting_into(team.id):
                into = await library_of(request, team)
                # The person's stream, made in the team's library and queued for the team's jobs.
                theirs = OwnStreams(app.streams.manager, space.key, into.app.library, into.app._queue_stream, lambda: app.config.keep_screen)
                stream = await run_in_threadpool(functools.partial(theirs.create, rate, channels, source, None, title, roles, shares=shares,
                                                                   team=added_here(request)))
        state = app.streams.state(stream)
        if web_ui(request):
            state["space"] = (into or space).key
        return JSONResponse(state, status_code=201)

    def stream_list(request: Request):
        """The streams that are running. Signed in, through the web UI's routes, each says which
        space its meeting is in (``space``): a team's library, for one recorded into it."""
        streams = [s for s in app.streams.all() if s.closed is None]
        found = [s.info() for s in streams]
        if web_ui(request):
            for info, stream in zip(found, streams):
                info["space"] = space.key if stream.library is lib else next(
                    (t.key for t in (spaces.teams() if spaces is not None else ()) if t.app.library is stream.library), None)
        return {"streams": found}

    def stream_get(stream_id: str, request: Request):
        return app.streams.state(app.streams.get(stream_id), lines_held(request))

    async def stream_append(stream_id: str, request: Request):
        """The body is the next piece of PCM, to go at ?offset=N. No body: a keep-alive."""
        stream: Stream = app.streams.get(stream_id)
        offset, held = whole_number(request, "offset"), lines_held(request)
        try:
            data = await read_body(request, MAX_APPEND_S * stream.sample_rate * stream.frame_bytes)
        except ClientDisconnect:
            return Response(status_code=400)
        await run_in_threadpool(stream.append, offset, data)
        return app.streams.state(stream, held)

    async def stream_frame(stream_id: str, request: Request):
        """The body is one picture of what the sender has on its screen (JPEG, WebP or PNG),
        ?at=N ms into the recording. One is kept for each half second of the recording."""
        app.streams.get(stream_id)
        at = whole_number(request, "at")
        if at is None:
            raise BadInput("at is required: how many ms into the recording the picture was taken")
        try:
            data = await read_body(request, screen.MAX_PICTURE_BYTES)
        except ClientDisconnect:
            return Response(status_code=400)
        if not data:
            raise BadInput("the request has no body: send one picture")
        return await run_in_threadpool(app.streams.add_picture, stream_id, at, data)

    async def stream_finalize(stream_id: str, request: Request):
        held = lines_held(request)
        stream = await run_in_threadpool(app.streams.finalize, stream_id)
        return app.streams.state(stream, held)

    async def stream_end(stream_id: str):
        result = await run_in_threadpool(app.streams.end, stream_id)
        return {**result, "jobs": [queued_job(j) for j in result["jobs"]]}

    async def stream_note(stream_id: str, request: Request):
        """A note in the stream's session, as the phone writes one while it records:
        {"text", "offsetMs"}, or {"mark": true, "offsetMs"} to mark the moment."""
        body = await read_json(request)
        if not isinstance(body, dict):
            raise BadInput('expected {"text": "...", "offsetMs": 1234} or {"mark": true, "offsetMs": 1234}')
        mark, offset = body.get("mark", False), body.get("offsetMs")
        if not isinstance(mark, bool):
            raise BadInput("mark must be true or false")
        text = fmt.MARK_TEXT if mark else body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise BadInput('a note needs some text, or "mark": true to mark the moment')
        if len(text) > 100_000:
            raise BadInput("that note is too long")
        if offset is not None and (isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= fmt.MAX_MS):
            raise BadInput("offsetMs must be milliseconds from the start of the recording")
        note = await run_in_threadpool(app.streams.add_note, stream_id, text.strip(), offset)
        return JSONResponse({"note": note}, status_code=201)

    def stream_routes(prefix: str) -> None:
        api.add_api_route(f"{prefix}/streams", stream_create, methods=["POST"])
        api.add_api_route(f"{prefix}/streams", stream_list, methods=["GET"])
        api.add_api_route(f"{prefix}/streams/{{stream_id}}", stream_get, methods=["GET"])
        api.add_api_route(f"{prefix}/streams/{{stream_id}}", stream_append, methods=["PATCH"])
        api.add_api_route(f"{prefix}/streams/{{stream_id}}/frames", stream_frame, methods=["POST"])
        api.add_api_route(f"{prefix}/streams/{{stream_id}}/finalize", stream_finalize, methods=["POST"])
        api.add_api_route(f"{prefix}/streams/{{stream_id}}/end", stream_end, methods=["POST"])
        api.add_api_route(f"{prefix}/streams/{{stream_id}}/notes", stream_note, methods=["POST"])

    # ---------------------------------------------------------------------------------------
    # Phone API

    @api.get("/api/v1/ping")
    def ping():
        # The phone sends its summaries' prompts here when this has a model for them.
        summaries = {"id": MODEL_ID, "name": MODEL_NAME} if app.summaries.ready else None
        return {"app": APP_ID, "version": API_VERSION, "name": app.config.name, "models": app.registry.models(), "summaries": summaries,
                # A recording can be sent as it is made (the streams routes), in these formats.
                "streams": {"formats": [PCM], "max": MAX_STREAMS if space is None else min(MAX_OWN_STREAMS, MAX_STREAMS)}}

    @api.post("/api/v1/reply")
    async def reply(request: Request):
        """What the summary model says to the phone's prompt: {"prompt", "maxTokens"} -> {"text", "model"}."""
        body = await read_json(request)
        if not isinstance(body, dict) or not isinstance(body.get("prompt"), str) or not body["prompt"].strip():
            raise BadInput("expected {\"prompt\": text, \"maxTokens\": number}")
        max_tokens = body.get("maxTokens", 512)
        if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or not 1 <= max_tokens <= MAX_TOKENS:
            raise BadInput(f"maxTokens must be 1 to {MAX_TOKENS}")
        if len(body["prompt"]) > MAX_PROMPT_CHARS:
            raise BadInput(f"the prompt is longer than {MAX_PROMPT_CHARS} characters")
        if not app.summaries.ready:
            return error(503, f"{MODEL_NAME} isn't set up on this computer (Settings › Summaries)")
        # On a server people sign in to, while anybody records, the model keeps off the GPU of
        # their live text, as a recap beside a recording does; and on any server, off the GPU of a
        # recording the hybrid engine is transcribing, whose models let go of it between them
        # (gpus.holding). Where it can't now, the phone is told to ask again shortly (and
        # meanwhile uses its own model).
        root = app._root or app
        beside = [app._live_place()] if app.signed_in and root.streams.busy else []
        beside += [("cuda", gpu) for gpu in gpus.held()]
        try:
            text = await run_in_threadpool(app.summaries.reply, body["prompt"], max_tokens, beside or None)
        except NoRoom as e:
            log.info("Summary reply put off: %s", e)
            return error(503, f"{MODEL_NAME} has no room just now: try again shortly")
        except Exception as e:  # noqa: BLE001 - the phone shows it, or uses its own model
            log.warning("Summary reply failed: %s", e)
            return error(500, str(e).splitlines()[0][:300] if str(e) else e.__class__.__name__)
        return {"text": text, "model": MODEL_ID}

    @api.get("/api/v1/sessions")
    def list_sessions():
        out = []
        for entry in sorted(lib.entries(), key=lambda e: e.session.get("createdAt", 0), reverse=True):
            models = entry.transcript_models()
            s = entry.session
            out.append({
                "id": entry.id,
                "title": s.get("title", ""),
                "createdAt": s.get("createdAt", 0),
                "updatedAt": s.get("updatedAt", 0),
                "recordings": [
                    {"id": r["id"], "durationMs": r.get("durationMs", 0), "transcribed": r["id"] in models, "model": models.get(r["id"])}
                    for r in s.get("recordings", [])
                ],
            })
        return {"sessions": out}

    @api.put("/api/v1/sessions/{sid}")
    async def put_session(sid: str, request: Request):
        check_session_id(sid)
        body = await read_json(request)
        if not isinstance(body, dict) or "session" not in body:
            raise BadInput('expected {"session": {...}, "files": {...}}')
        # Word timing that doesn't fit its line is dropped, not refused: the phone may hold a line
        # corrected in desktop 1.1.0 (which kept the old offsets) and would be refused on every sync.
        session = fmt.validate_session(body["session"], expected_id=sid, repair_timing=True)
        files = fmt.validate_files(body.get("files", {}))
        if spaces is not None and space is not None and not lib.holds(sid) and await run_in_threadpool(spaces.moved_away, space, sid):
            # Moved into a team's library (Spaces.move): sent again, it isn't made afresh here as a
            # second copy. To the phone it is a session the desktop doesn't have.
            raise NotFound(f"unknown session {sid}: it has been moved to a team's library")
        needed = await run_in_threadpool(lib.put_session, session, files)
        app.queue_talkover(sid)  # the phone's transcript or its speaker turns may be others
        return {"needed": needed}

    @api.get("/api/v1/sessions/{sid}")
    def get_session(sid: str):
        entry = entry_or_404(sid)
        return {
            "session": api_session(entry),
            "transcriptModels": entry.transcript_models(),
            "jobs": [api_job(j) for j in latest_jobs(app.jobs.for_session(sid))],
        }

    @api.put("/api/v1/sessions/{sid}/files/{name}", status_code=204)
    async def put_file(sid: str, name: str, request: Request):
        check_session_id(sid)
        is_photo = bool(PHOTO_NAME.fullmatch(name))  # extension: photos attached to notes
        if not AUDIO_NAME.fullmatch(name) and not is_photo:
            raise BadInput("file names must look like recording-N.aac or recording-N.m4a (or photo-ID.jpg)")
        entry = await run_in_threadpool(lib.get, sid)
        if entry is None:
            raise NotFound(f"unknown session {sid}")
        known = entry.photo_names() if is_photo else [r["file"] for r in entry.session.get("recordings", [])]
        if name not in known:
            raise NotFound(f"{name} is not a file of this session")
        tmp = entry.folder / f".{name}.{secrets.token_hex(6)}.part"
        arrival = lib.arriving(sid)  # (not moved to another library meanwhile: Spaces.move)
        await run_in_threadpool(arrival.__enter__)
        try:
            try:
                await receive_to_file(request, tmp)
            except ClientDisconnect:
                return Response(status_code=400)
            await run_in_threadpool(lib.commit_photo if is_photo else lib.commit_audio, sid, name, tmp)
        finally:
            await run_in_threadpool(arrival.__exit__, None, None, None)
        return Response(status_code=204)

    @api.post("/api/v1/sessions/{sid}/transcribe", status_code=202)
    async def transcribe(sid: str, request: Request):
        entry = entry_or_404(sid)
        body = await read_json(request, required=False)
        jobs = submit_jobs(entry, body)
        return JSONResponse({"jobs": [queued_job(j) for j in jobs]}, status_code=202)

    @api.post("/api/v1/imports", status_code=201)
    async def post_import(request: Request):
        return await receive_import(request)

    stream_routes("/api/v1")

    @api.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
    def api_unknown(rest: str):
        raise NotFound("no such API endpoint")

    # ---------------------------------------------------------------------------------------
    # Web UI API (local only)

    def signed_in(request: Request) -> dict | None:
        """Who is signed in, for the page (None on the single-user app): their names, and
        whether they are an admin, who may change what is the server's."""
        if space is None:
            return None
        who = identity_of(request)
        # Which of their groups are the deployment's users group (everybody with a login) and its
        # admins group: the page offers the first last, in words of its own, and not the other.
        users, admins = getattr(request.state, "signin_groups", None) or (None, None)
        groups = [{**g, "users": users is not None and g.get("path") == users, "admins": admins is not None and g.get("path") == admins}
                  for g in sharing.groups_shown(who, teams)]
        return {"username": who.username, "name": who.name, "admin": who.admin,
                # Their space's key, which doesn't change when their username does: the page
                # keeps what it keeps of theirs in the browser under a mark made of it.
                "key": space.key,
                # Where Sign out goes: built by the deployment to end the provider's session too.
                "signOutUrl": signout,
                # When their pairing code and agent token stop working unless they sign in
                # through the browser again before then (ms; None: they don't lapse by days).
                "codesLapseAt": spaces.lapses_at(space) if spaces is not None else None,
                # Their groups, as their token names them, which a meeting may be shared with:
                # [{"path", "name", "team", "owner", "users", "admins"}] (sharing.groups_shown).
                "groups": groups,
                # For an admin, with sign-up on: how many people signed up and wait for an admin to
                # let them in (None until Keycloak has been asked; signups.Signups.count).
                **({"signUps": signups.count()} if signups is not None and who.admin else {})}

    def public_url(request: Request) -> str:
        """The address a request reached the server by: its Host, and https where the proxy in
        front says the request came that way (X-Forwarded-Proto). For showing and pairing only:
        nothing is let in by it. A fixed one (public_address) is given whatever the request says."""
        if public_address:
            return public_address
        proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
        host = request.headers.get("x-forwarded-host") or request.headers.get("host") or f"localhost:{port}"
        return f"{proto if proto in ('http', 'https') else url_scheme}://{host.split(',')[0].strip()}"

    def only_admins(request: Request) -> Response | None:
        """A refusal for somebody who isn't an admin of a server people sign in to; None for an
        admin, and on the single-user app, where whoever has the page has it all."""
        if space is None or identity_of(request).admin:
            return None
        return error(403, "only an admin of this server can change that")

    @api.get("/ui/api/info")
    def ui_info(request: Request):
        reg = app.registry
        live = app.streams.live_model()
        models = reg.describe()
        for m in models:
            spec = reg.get(m["id"])
            m["status"] = models_cache.status(spec.repos) if spec and spec.repos else None
            if space is not None and not identity_of(request).admin:
                # Which model is loaded now says what somebody else's job or recording is using.
                m.pop("loaded", None)
        hold = gpuhold.describe()
        if hold is not None and space is not None and not identity_of(request).admin:
            # So does what the hold has just now, and how many models and programs have room from it.
            hold = {key: hold[key] for key in ("gpu", "uuid", "leaveMib")}
        return {
            "app": APP_ID,
            "version": __version__,
            "apiVersion": API_VERSION,
            "name": app.config.name,
            "library": str(lib.root) if shows_folders else None,
            "libraryOverridden": app.config.library_overridden if shows_folders else None,
            "models": models,
            "defaultModel": reg.default_id,
            "cuda": reg.cuda_available,
            "gpu": reg.gpu_name,
            # The GPU this server keeps for itself, where it is set to (gpuhold.py): nvidia-smi's
            # number for it and its UUID, what it holds there in MiB, what it leaves free, and how
            # many of its own models and programs have been given room from it just now (those two
            # for an admin only, where people sign in). None: none is.
            "gpuHold": hold,
            "port": port,
            "activeJobs": app.jobs.active_count(),
            # For the Record page: recordings streaming in now, the model that writes their live
            # text (None: there is no live text) and what it runs on, and how this server is served.
            "streams": len([s for s in app.streams.all() if s.closed is None]),
            # The model that tells voices apart, if one is set up: run on a recorded meeting for its speaker turns.
            "speakerModel": reg.speaker_model,
            # Signed in, the model the settings choose, not the one a recording under way (maybe
            # somebody else's) has loaded (StreamManager.live_model).
            "liveModel": live[1] if live else None,
            "liveDevice": live[2] if live else None,
            "remoteUi": remote_ui,
            "https": https,
            # Whether a phone is paired with this server: false where pairing is off, and the page
            # then offers nothing of it (no Pair page, code or hint).
            "pairing": pairing,
            # What the voice on the microphone of a meeting recorded here is called: the name set
            # in Settings (None: none is), else the plain label.
            "yourName": app.config.your_name, "recorderLabel": naming.RECORDER_LABEL,
            # On a server people sign in to: who is (signed_in); None on the single-user app.
            "signedIn": signed_in(request),
        }

    def suggester(request: Request | None, wait: float | None = None) -> Callable[[Entry], dict | None] | None:
        """Which team each meeting of its own Library is suggested to go to, for this space's
        person in the browser, as one request asks (suggest.py): a function of a meeting that
        gives its suggestion, or None. None where nothing is suggested to anybody: on the
        single-user app, in a team's library, for a meeting of somebody else's (shared_of: one
        shared with the asker, a team's meeting, an admin's opening of one), for a request a
        pairing code or an agent token let in, with teams off, and while the people on the
        person's teams aren't known (Teams.people_on_teams, which no list waits on for long). The
        people on their teams are asked for once a request, however many meetings it is about.
        A meeting that couldn't be moved just now (Spaces.move_refused: being recorded, a job of
        it queued or running, its audio still arriving) is suggested nowhere: its names may
        still change, and a move would be refused. ``wait``: how long to wait at most for those
        people the first time (None: the teams' own, teams.PEOPLE_WAIT; 0 in the event loop)."""
        people_on = getattr(teams, "people_on_teams", None) if teams is not None else None
        if request is None or space is None or space.team is not None or not callable(people_on) \
                or shared_of(request) is not None or getattr(request.state, "by_code", None) is not None:
            return None
        who = identity_of(request)
        try:
            found = people_on(who) if wait is None else people_on(who, wait=wait)
        except Exception:  # noqa: BLE001 - nothing suggested, and everything else as it is
            log.exception("The people on the teams of %s couldn't be had", who.username)
            return None
        if not found:
            return None
        made = suggest.Suggester(found, who.subject, [app.config.your_name, who.name, who.username,
                                                      space.profile.get("name"), space.profile.get("username")])

        def of(entry: Entry) -> dict | None:
            suggested = made.of(entry.session, entry.sidecar)
            if suggested is not None and spaces is not None and spaces.move_refused(space, entry) is not None:
                return None
            return suggested
        return of

    @api.get("/ui/api/sessions")
    def ui_sessions(request: Request):
        """The sessions of the library, newest first. Signed in, each with whom it is shared
        with (``shares``, as GET /ui/api/sessions/{id}/sharing gives them), for the page's list
        of what its person has shared, and the team it is suggested to go to (``teamSuggestion``,
        null for none: suggester)."""
        entries = sorted(lib.entries(), key=lambda e: e.session.get("createdAt", 0), reverse=True)
        jobs_by_session: dict[str, list[dict]] = {}
        for j in reversed(app.jobs.all(limit=500)):
            jobs_by_session.setdefault(j["sessionId"], []).append(j)
        found = [session_summary(app, e, jobs_by_session.get(e.id, [])) for e in entries]
        if space is not None:
            suggested = suggester(request)
            for summary, e in zip(found, entries):
                summary["shares"] = sharing.shares_of(e.sidecar)
                summary["teamSuggestion"] = suggested(e) if suggested is not None else None
        return {"sessions": found, "library": str(lib.root) if shows_folders else None}

    def known_names() -> list[str]:
        """Names to offer when a voice is named: the people of the voice library, and every
        name a voice has in the library of sessions."""
        names: dict[str, str] = {}
        for name in app.people.names() + [v["name"] for e in lib.entries() for v in fmt.voices(e.session) if "name" in v]:
            names.setdefault(name.casefold(), name)
        return sorted(names.values(), key=str.casefold)

    def meeting_names(entry: Entry) -> list[str]:
        """The names a meeting's voices go by: what is offered when one of them is named by
        somebody it is shared with, who is to learn nothing of its owner's other meetings."""
        names: dict[str, str] = {}
        for voice in fmt.voices(entry.session):
            if isinstance(voice.get("name"), str) and voice["name"]:
                names.setdefault(voice["name"].casefold(), voice["name"])
        return sorted(names.values(), key=str.casefold)

    def voice_pictures(entry: Entry, resolved: dict, view: sharing.Access | None = None) -> dict[int, dict]:
        """Each voice's picture, where it has one: ``{"url", "from": "screen"}``, the middle of
        its own tile in this meeting (App.own_tiles, through the frame route), or else
        ``{"url", "from": "library"}``, the picture the voice library keeps of the person it
        stands for (App.person_for). Voices of one name have one picture. For somebody the
        meeting is shared with (``view``), the meeting's own pictures alone, on their routes:
        the voice library is its owner's."""
        out = {}
        base = session_path(entry, view)
        for voice, tile in app.own_tiles(entry, resolved).items():
            out[voice] = {"url": f"{base}/screen/{quote(tile['recording'])}/frame?t={tile['t']}"
                                 f"&box={','.join(str(v) for v in tile['box'])}&w={FACE_PX}", "from": "screen"}
        if view is not None:
            return out
        for voice, found in resolved.items():
            person = app.person_for(found) if voice not in out else None
            if person is not None:
                url = person_picture(person)
                if url is not None:
                    out[voice] = {"url": url, "from": "library"}
        return out

    def person_picture(person: dict) -> str | None:
        """The address of a person's picture in the voice library (its file's name in it, so
        that a new picture has a new address), or None if they have none."""
        path = app.people.picture_file(person["id"])
        return f"/ui/api/people/{quote(person['id'])}/picture?v={quote(path.stem)}" if path is not None else None

    def who_is_who(entry: Entry, view: sharing.Access | None = None, figures: bool = True) -> dict:
        """For the session page: each voice's name with its source, evidence and suggestions
        (naming.resolve), how much it speaks, and what is known of each recording's screen.
        For somebody the meeting is shared with (``view``), nothing of its owner's voice library:
        no people of it, none of its pictures, no person a name stands for, nothing to remember,
        no suggestions (names the owner's voice library has, among others, which only the owner
        takes or turns down), nothing of what matching against it found but the name it gave
        (its reasons name the people it was set against), and as the names to offer, this
        meeting's own. Without ``figures`` (sees_figures), nothing of how long anybody spoke: no
        voice's ``speechMs`` or ``aloneMs``, and of the screen's tiles and of those it shows
        speaking whom the recording didn't hear, the names and not how long each was marked."""
        recs = entry.session.get("recordings", [])
        voices = {}
        library = app.people.all() if view is None else []
        remembered = {p["id"] for p in library}
        standing = app.people.standing(app.embedder) if view is None else {}
        # The ways of sounding voices of this session started for a person of the voice library
        # (People.started_in): they sounded different here from how the person was known.
        recordings = {r["id"] for r in recs}
        started = [s for s in app.people.started_in(entry.id) if s["recording"] in recordings] if view is None else []
        evidence = naming.section(entry.sidecar)["evidence"]
        resolved = entry.who()
        if view is not None:
            resolved = {voice: {**found, "person": None, "suggestions": [],
                                "evidence": [{k: v for k, v in c.items() if k != "person"} for c in found["evidence"] if c.get("source") != naming.VOICEPRINT],
                                "why": None if naming.VOICEPRINT in str(found.get("source") or "").split("+") else found.get("why")}
                        for voice, found in resolved.items()}
        pictures = voice_pictures(entry, resolved, view)
        given = naming.section(entry.sidecar)["given"]
        for voice, found in resolved.items():
            alone = max((sum(e - s for s, e in people.own_speech(fmt.speaker_turns(r), voice)) for r in recs), default=0)
            speech = sum(e - s for r in recs for s, e, v in fmt.speaker_turns(r) if v == voice)
            # What "Remember this voice" would keep of it (App.remembered_from): the seconds of
            # its own speech that would go into its print or sample, and where each person of the
            # library would stand if it were remembered for them (People.after: the seconds that
            # would count, and whether they would be recognized); null if its audio isn't here.
            source = app.remembered_from(entry, voice) if view is None else None
            keep = None
            if source:
                keep = {"seconds": people.tenths(min(people.own_seconds(source[1], voice), people.MAX_SECONDS)), "after": {}}
                if app.config.voice_library and keep["seconds"] >= people.SAMPLE_MIN_SECONDS:
                    # In the band the voice was heard in there, where matching measured it (what is
                    # kept may be damaged: then nobody knows).
                    matched = (evidence.get(source[0]["id"]) or {}).get(naming.VOICEPRINT)
                    heard = matched.get("voices") if isinstance(matched, dict) else None
                    mine = heard.get(str(voice)) if isinstance(heard, dict) else None
                    band = mine.get("band") if isinstance(mine, dict) else None
                    keep["after"] = {p["id"]: app.people.after(p["id"], entry.id, source[0]["id"], voice, keep["seconds"], app.embedder,
                                                               band=band if band in naming.BANDS else None) for p in library}
            # ``remembered``: the name stands for a person of the voice library, who is still there.
            # ``picture``: the voice's picture, its own tile's here or its person's (voice_pictures).
            # ``via``: "share" for a name given by somebody the meeting is shared with (sharing.py),
            # the one name they may take back.
            # ``profile``: the voice started a way of sounding of a person here ({"person", "name",
            # "band", "why", ...}: People.started_in) and is still named as that person, or null
            # (always, for somebody it is shared with).
            via = sharing.SHARED_NAME if found["source"] == naming.YOU and given.get(str(voice), {}).get("via") == sharing.SHARED_NAME else None
            voices[str(voice)] = {**found, **({"speechMs": speech, "aloneMs": alone} if figures else {}), "remembered": found["person"] in remembered,
                                  "picture": pictures.get(voice), "keep": keep, "via": via,
                                  "profile": next(({k: v for k, v in s.items() if k not in ("voices", "recording")}
                                                   for s in started if voice in s["voices"] and s["person"] == found.get("person")), None)}
        screens = {}
        timed = ("markedMs", "silentMs") if figures else ()
        for r in recs:
            kept, read = entry.screen_info(r["id"]), entry.screen_read(r["id"])
            if kept is None and read is None:
                continue
            # Each tile with how long it was marked; set against speaker turns, also how much of
            # that the recording has no speech (somebody whose sound isn't in it).
            measured = evidence.get(r["id"], {}).get(naming.SCREEN, {}).get("tiles")
            tiles = measured if isinstance(measured, list) else [
                {"name": t.get("name"), "markedMs": sum(e - s for s, e, _ in t.get("marked", [])), "silentMs": None} for t in (read or {}).get("tiles", [])]
            screens[r["id"]] = {
                "kept": {k: kept.get(k) for k in ("fps", "width", "height", "frames", "bytes")} if kept else None,
                "read": {"at": read.get("at"), "detector": read.get("detector"), "readFrames": read.get("readFrames"), "frames": read.get("frames"),
                         "tiles": [{k: t.get(k) for k in ("name", *timed)} for t in tiles if isinstance(t, dict)]} if read else None,
                # Whom the screen shows speaking and the recording didn't hear.
                "missed": [{k: v for k, v in m.items() if k in ("name", "moments", *timed)}
                           for m in naming.missed(evidence.get(r["id"], {}).get(naming.SCREEN, {}))],
            }
        # The speaker turns a model that tells voices apart found, by recording, apart from the transcript.
        heard = {r["id"]: {k: entry.audio_turns(r["id"]).get(k) for k in ("model", "modelName", "voices", "at")} for r in recs if entry.audio_turns(r["id"])}
        speaker = app.registry.speaker_model
        return {"voices": voices, "rooms": naming.rooms(resolved), "screens": screens, "turns": heard,
                # How many voiceprints and samples of the voice library were made from this
                # meeting: they and their speech stay when it is deleted (0 for somebody it is
                # shared with, whose library it isn't).
                "keptFrom": sum(1 for p in library for kind in ("prints", "samples") for x in p.get(kind) or [] if x.get("session") == entry.id),
                "speakerModel": {"id": speaker, "name": app.registry.name_of(speaker)} if speaker else None,
                # Whether that model can be run on this session for its speaker turns, picture or
                # not, and whether it has been: {"possible", "done", "automatic", "recordings"}.
                "tellVoices": app.tell_voices(entry),
                # How much of a person's speech has them recognized, and the least kept as a sample.
                "people": known_names() if view is None else meeting_names(entry),
                "voiceLibrary": app.config.voice_library and view is None, "rememberSeconds": people.MIN_SECONDS,
                "sampleSeconds": people.SAMPLE_MIN_SECONDS,
                # The people of the voice library, for giving a line to one of them, with the
                # seconds of their speech it has and whether they are recognized (People.standing).
                "library": [{"id": p["id"], "name": p["name"], **standing.get(p["id"], {"seconds": 0, "recognized": False})} for p in library]}

    def ui_detail(entry: Entry, view: sharing.Access | None = None, figures: bool | None = None,
                  request: Request | None = None, people_wait: float | None = 0) -> dict:
        """A session as its page has it. ``view``: what somebody it is shared with, or an admin,
        may do with it (shared_of); their answer has nothing that is its owner's alone (its
        folder, the voice library: who_is_who, recordings streaming into it now) and gives the
        addresses of its routes for them. Signed in, ``access`` says what the asker may do, and
        its owner is shown the admins' openings of it (``adminOpens``: sharing.py) and, asked by
        ``request``, the team it is suggested to go to (``teamSuggestion``: suggester; null for
        none, and for anybody else). ``people_wait``: how long that may wait for the people on
        the owner's teams when they aren't known yet (suggester's ``wait``): none by default, as
        most of the routes that answer with this run in the event loop. ``figures``: whether the
        asker is shown how much each person spoke (sees_figures; unsaid, on the single-user app
        only): without them the answer has no ``statistics`` and no ``talkover``, and who_is_who
        leaves out how long anybody spoke."""
        figures = space is None if figures is None else figures
        jobs = app.jobs.for_session(entry.id)
        recs = entry.session.get("recordings", [])
        over, pending = talkover_info(entry) if figures else ({}, False)
        if pending:
            app.queue_talkover(entry.id)  # found here without the level of the sound: the worker finds it with it
        base = session_path(entry, view)
        summary = session_summary(app, entry, jobs, base)
        if view is not None:
            # A meeting being recorded is shared with nobody until its recording ends
            # (sharing.recording): only an admin can open one then, who is shown no stream of it.
            summary["streams"] = []
            # How many names wait for a person's word counts the suggestions, which aren't shown.
            summary["people"] = {**summary["people"], "toConfirm": 0}
        found = {
            "session": entry.session,
            "summary": summary,
            "jobs": jobs,
            "folder": str(entry.folder) if view is None and shows_folders else None,
            # Who spoke each transcript line (a voice id for each, or null), for the recordings
            # that have speaker turns, and what each voice is called.
            "speakers": {r["id"]: fmt.line_voices(r) for r in recs if r.get("transcript") and fmt.speaker_turns(r)},
            # The lines a person said somebody else said, by recording: each line's number with the
            # voice the machine has for it (null: nobody), what giving it back returns it to.
            "corrected": {r["id"]: {str(i): was for i, was in entry.corrected_lines(r["id"]).items()} for r in recs if entry.corrected_lines(r["id"])},
            "voiceNames": {str(voice): name for voice, name in fmt.voice_names(entry.session).items()},
            # Where each voice's name comes from, the suggestions not applied, and the screen.
            "who": who_is_who(entry, view, figures),
            # What the meeting was about and what is to happen after it (recap.py): its summary, topics,
            # decisions, action items and open questions, and whether one can be written or is being.
            "recap": app.recap_info(entry, jobs),
            # What to know about the model behind a transcript, as kept with it.
            "limitations": entry.limitations(),
            # Photo notes whose file is here (they come with imported backups or the upload extension).
            "photos": {name: f"{base}/photo/{quote(name)}"
                       for name in entry.photo_names() if (entry.folder / name).is_file()},
            # The slides found in each recording's picture, by recording, once they have been looked for.
            "slides": slides_info(entry, base),
        }
        if figures:
            # Who spoke how much: each person's time, words and turns, and the session's totals (stats.py).
            found["statistics"] = entry.statistics()
            # Where somebody started while somebody else was speaking, by recording, with both
            # people's words then (talkover.py); the counts for each person are in the statistics.
            found["talkover"] = over
        if space is not None:
            # What the asker may do with it: {"role", "owner", "via", "space", "mayEdit", "mayManage"},
            # and in a team's library its team. The admins' openings are shown to its owner, and
            # a team's meeting's to the team's members.
            found["access"] = (view or sharing.Access(sharing.OWNER, None, space.key, space.person, True, True)).shown()
            if view is None or view.role == sharing.MEMBER:
                found["adminOpens"] = sharing.opens_of(entry.sidecar)
            # Who put it in a team's library, and when (null in a person's).
            found["addedBy"], found["addedAt"] = added_shown(spaces, space.profile.get("issuer"), entry.sidecar)
            # The team its owner might move it to, by the people named in it (null for none).
            suggested = suggester(request, wait=people_wait) if view is None else None
            found["teamSuggestion"] = suggested(entry) if suggested is not None else None
        return found

    api.state.detail = ui_detail  # (for the agents of those this space's meetings are shared with: shared_entry)

    @api.get("/ui/api/sessions/{sid}")
    def ui_session(sid: str, request: Request):
        # (Out of the event loop, as a plain def: so its page's first answer may wait a little for
        # the people on the owner's teams, as the Library's list does.)
        return ui_detail(entry_or_404(sid), shared_of(request), sees_figures(request), request=request, people_wait=None)

    @api.get("/ui/api/sessions/{sid}/search")
    def ui_session_search(sid: str, q: str = "", limit: int = 300):
        """The search of one session alone (search.py), as /ui/api/search does it for them all."""
        return search_entries([entry_or_404(sid)], q, limit=max(1, min(limit, 2000)))

    if space is not None:
        @api.get("/ui/api/sessions/{sid}/sharing")
        def ui_sharing(sid: str, request: Request):
            """Whom a meeting is shared with: ``{"shares": [...]}`` (sharing.py). Its owner's, and
            the admins' (through the shared routes)."""
            entry = entry_or_404(sid)
            if (no := not_managed(request)) is not None:
                return no
            return {"shares": sharing.shares_of(entry.sidecar)}

        @api.put("/ui/api/sessions/{sid}/sharing")
        async def ui_share(sid: str, request: Request):
            """Shares a meeting, or takes it back: ``{"shares": [...]}``, all of them (sharing.checked).
            A share taken away stops at once."""
            entry = entry_or_404(sid)
            if (no := not_managed(request)) is not None:
                return no
            shares = asked_sharing(request, await read_json(request), sharing.shares_of(entry.sidecar))
            entry = await run_in_threadpool(lib.set_sharing, sid, shares)
            who = identity_of(request)
            log.info("%s set %s/%s's sharing: %d share(s)", who.username, space.key, sid, len(shares))
            return {"shares": sharing.shares_of(entry.sidecar)}

        @api.delete("/ui/api/sessions/{sid}/team-suggestion/{team}")
        def ui_not_this_team(sid: str, team: str, request: Request):
            """"Not this one": the meeting isn't suggested to go to the team of the id ``team``
            again, whatever its names become (suggest.py), as its sidecar keeps. Its owner's, in
            their own Library: no shared route reaches it (SHARED_ROUTES), and a team's library
            has nobody's own requests. ``{"teamSuggestion"}``: what it is suggested now, another
            team or null."""
            entry_or_404(sid)
            if space.team is not None:
                raise NotFound("a team's meetings aren't suggested to go anywhere")
            if not suggest.TEAM_ID.fullmatch(team):
                raise BadInput("say which team: its id, as the suggestion gives it")
            entry = lib.decline_team(sid, team, int(time.time() * 1000))
            log.info("%s turned down the team %s for %s/%s", identity_of(request).username, team, space.key, sid)
            suggested = suggester(request)
            return {"teamSuggestion": suggested(entry) if suggested is not None else None}

    def not_managed(request: Request) -> Response | None:
        """A refusal for somebody who may not delete a meeting or change its sharing: only its owner
        and the server's admins may (the shared routes have refused the others before this)."""
        view = shared_of(request)
        if view is None or view.manage:
            return None
        return error(403, "only the meeting's owner and the server's admins can do that")

    # -- meetings of others shared with this space's person (sharing.py) ----------------------

    def sharer(request: Request):
        """Who a request is from, as what is shared with them is found by: as its token names
        them, or for an agent let in by its owner's agent token, which names no group, its owner
        in the groups the provider says they are in now (sharing.current_groups), and in none
        where it can't say or teams are off: then only what is shared with them by name is theirs."""
        who = identity_of(request)
        if getattr(request.state, "by_code", None) != "agent":
            return who
        groups = sharing.current_groups(teams, who.subject)
        return dataclasses.replace(who, groups=groups) if groups else who

    def sees_figures(request: Request | None) -> bool:
        """Whether whoever a request is from is shown how much each person spoke: the figures of
        stats.py, the places where somebody started while somebody else was speaking
        (talkover.py), and how long anybody spoke or was marked as speaking on a meeting's
        screen; in a meeting's answer, its exports and the agents' get_meeting. On the
        single-user app, whoever has the page. Signed in, the server's admins and nobody else:
        not a meeting's owner as such, nor a team's people, nor those it is shared with, so that
        the figures are no contest among them. An admin is a person in the deployment's admins
        group as the server knows them now: by the groups their own token names (the browser's
        sign-in, or a script's token of theirs), or for an agent let in by its owner's agent
        token, by those the provider says its owner is in now (sharer: none with teams off, and
        so no figures). A phone's pairing code names nobody's groups, and the phone's API has no
        figures. Worked out once a request."""
        if space is None:
            return True
        if request is None:
            return False
        known = getattr(request.state, "sees_figures", None)
        if isinstance(known, bool):
            return known
        _, admins = getattr(request.state, "signin_groups", None) or (None, None)
        if identity_of(request).admin:
            found = True
        elif not admins:
            found = False
        else:
            from .auth import in_group  # (auth.py needs PyJWT, which the single-user app does without)

            found = in_group(sharer(request).groups, admins)
        request.state.sees_figures = found
        return found

    def shared_entries(request: Request) -> list[sharing.SharedEntry]:
        """The meetings of others that are shared with the person a request is from (sharer;
        Spaces.shared_with), and those of the teams they are on, as their search and their agents
        have them beside their own (sharing.SharedEntry). None on the single-user app."""
        if space is None or spaces is None:
            return []
        figures = sees_figures(request)
        return [sharing.SharedEntry(entry, view, functools.partial(detail_in, there, entry.id, view, figures))
                for there, entry, view in spaces.shared_with(sharer(request), space.key, teams=True)]

    def shared_entry(request: Request, meeting: str) -> sharing.SharedEntry | None:
        """One of those by its id there (``<space>/<session id>``); None where it is none of them."""
        key, _, sid = meeting.partition("/")
        if space is None or spaces is None or not SESSION_ID.fullmatch(sid):
            return None
        found = spaces.access_to(sharer(request), space.key, key, sid)
        if found is None or found[2].role not in sharing.REACHED:  # (theirs, or an admin's to open: not shared)
            return None
        there, entry, view = found
        return sharing.SharedEntry(entry, view, functools.partial(detail_in, there, sid, view, sees_figures(request)))

    def detail_in(there: Space, sid: str, view: sharing.Access, figures: bool = False) -> dict:
        """A meeting of another space's as its own routes answer somebody it is shared with
        (``figures``: whether they are shown how much each person spoke, sees_figures)."""
        if peers is None:
            raise NotFound(f"unknown session {sid}")
        return peers(there).state.detail(there.app.library.require(sid), view, figures)

    # -- agents (MCP, agents.py) ---------------------------------------------------------------

    def agent_hooks(request: Request | None = None) -> agents.Hooks:
        """What the agents' tools take from the server; signed in, for the person a request is
        from, whose agents read the meetings shared with them too (and change none of those), and
        are told how much each person spoke where that person may be (sees_figures)."""
        shared = functools.cache(lambda: shared_entries(request)) if request is not None else (lambda: [])
        figures = functools.cache(lambda: sees_figures(request))
        return agents.Hooks(
            detail=lambda entry: ui_detail(entry, figures=figures()),
            search=lambda query, limit: search_entries([*lib.entries(), *shared()], query, limit=limit),
            name_voice=lambda sid, number, name, remember: name_voice(sid, number, name, remember, by_agent=True),
            transcribe=lambda entry, model: submit_jobs(entry, {"model": model} if model else {}),
            tell_voices_apart=lambda entry: tell_voices_apart(entry),
            shared=shared,
            shared_meeting=(lambda meeting: shared_entry(request, meeting)) if request is not None else (lambda meeting: None),
        )

    agent_tools = agents.Agents(app, agent_hooks())

    @api.post("/mcp")
    async def mcp(request: Request):
        """The Model Context Protocol's endpoint (Streamable HTTP, a JSON answer to each POST)."""
        try:
            body = json.loads(await request.body() or b"null")
        except ValueError:
            return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not JSON"}}, status_code=400)
        page = (public_url(request) if space is not None else
                f"{url_scheme}://{request.headers.get('host')}" if (remote_ui or is_local(request)) and request.headers.get("host") else "")
        tools = agents.Agents(app, agent_hooks(request)) if space is not None else agent_tools
        status, found = await run_in_threadpool(agents.answer, tools, body, page)
        return Response(status_code=202) if found is None else JSONResponse(found, status_code=status)

    @api.get("/mcp")
    @api.delete("/mcp")
    def mcp_other():
        """No event stream is offered, and there is no session to end."""
        return JSONResponse({"error": "POST JSON-RPC messages here"}, status_code=405, headers={"Allow": "POST"})

    def ui_agents_state() -> dict:
        return {"token": app.config.agent_token, "path": "/mcp", "certificate": certificate is not None and certificate.is_file(),
                "tools": [{"name": t.name, "title": t.title, "readOnly": t.read_only} for t in agent_tools.tools]}

    @api.get("/ui/api/agents")
    def ui_agents():
        """Whether agents are let in (the token, shown here), where they connect, and with what."""
        return ui_agents_state()

    @api.post("/ui/api/agents/token")
    def ui_agents_token():
        """Lets agents in, with a new token: one given before stops working."""
        app.config.make_agent_token()
        return ui_agents_state()

    @api.delete("/ui/api/agents/token")
    def ui_agents_off():
        """Lets no agent in any more."""
        app.config.drop_agent_token()
        return ui_agents_state()

    @api.get("/ui/api/agents/certificate")
    def ui_agents_certificate():
        """This server's own certificate (made here, self-signed), for an agent's computer to trust."""
        if certificate is None or not certificate.is_file():
            raise NotFound("this server has no certificate of its own")
        return FileResponse(certificate, media_type="application/x-pem-file", filename="audiocool-certificate.pem")

    @api.patch("/ui/api/sessions/{sid}")
    async def ui_rename(sid: str, request: Request):
        entry_or_404(sid)
        body = await read_json(request)
        if not isinstance(body, dict) or not isinstance(body.get("title"), str):
            raise BadInput("expected {\"title\": \"...\"}")
        await run_in_threadpool(lib.rename, sid, body["title"])
        return ui_detail(entry_or_404(sid), shared_of(request), sees_figures(request), request=request)

    @api.delete("/ui/api/sessions/{sid}")
    def ui_delete(sid: str, request: Request):
        entry_or_404(sid)
        if (no := not_managed(request)) is not None:
            return no
        app.streams.forget_session(sid)
        app.jobs.forget_session(sid)
        lib.delete(sid)
        if shared_of(request) is not None:
            log.info("%s deleted %s/%s, which wasn't theirs", identity_of(request).username, space.key, sid)
        return {"deleted": sid}

    @api.patch("/ui/api/sessions/{sid}/recordings/{rid}/transcript/{index}")
    async def ui_edit_line(sid: str, rid: str, index: int, request: Request):
        entry_or_404(sid)
        body = await read_json(request)
        if not isinstance(body, dict) or not isinstance(body.get("text"), str):
            raise BadInput("expected {\"text\": \"...\"}")
        start = body.get("s")
        if start is not None and (isinstance(start, bool) or not isinstance(start, int)):
            raise BadInput("s must be a number")
        seg = await run_in_threadpool(lib.edit_transcript_line, sid, rid, index, body["text"], start)
        app.queue_talkover(sid)  # a line's words say whether somebody's start was a "yeah" or more
        return {"segment": seg}

    @api.put("/ui/api/sessions/{sid}/recordings/{rid}/speakers")
    async def ui_line_speakers(sid: str, rid: str, request: Request):
        """Says who said lines of a recording's transcript: {"lines": [4, 5], "s": [their start
        times], "e": [their end times], and "voice": 1002, "person": "<voice library id>", "name":
        "Ada Lovelace" or "new": true}; or gives them back, {"lines": [...], "s": [...], "e": [...],
        "back": true}. Only those lines change (Library.set_line_speakers). Returns the session as
        it then is; 409 if its lines are not those any more. The owner's alone (SHARED_ROUTES): it
        has the voices matched against their voice library again (App.correct_speakers)."""
        entry = entry_or_404(sid)
        if entry.recording(rid) is None:
            raise NotFound("no such recording in this session")
        body = await read_json(request)
        if not isinstance(body, dict):
            raise BadInput('expected {"lines": [...], "s": [...], and who said them}')
        if body.get("back") is True:
            to = None
        elif "voice" in body:
            to = {"voice": body["voice"]}
        elif body.get("new") is True:
            to = {"new": True}
        elif "person" in body:
            found = app.people.get(body["person"]) if isinstance(body["person"], str) else None
            if found is None:
                raise BadInput("person must be the id of somebody in the voice library")
            to = {"name": found["name"], "person": found["id"]}
        elif isinstance(body.get("name"), str) and naming.clean_name(body["name"]):
            # Somebody already in the voice library is linked, as when a voice is named.
            found = app.people.named(naming.clean_name(body["name"]))
            to = {"name": found["name"], "person": found["id"]} if found else {"name": naming.clean_name(body["name"])}
        else:
            raise BadInput('expected "voice", "person", "name", "new": true or "back": true')
        if not isinstance(body.get("e"), list):
            raise BadInput('expected the lines\' end times, "e"')
        await run_in_threadpool(app.correct_speakers, sid, rid, body.get("lines"), body.get("s"), to, body["e"])
        return ui_detail(entry_or_404(sid), figures=sees_figures(request), request=request)

    def voice_of(entry: Entry, voice: str) -> int:
        if not (voice.isascii() and voice.isdigit() and len(voice) <= 10) or int(voice) not in entry.voice_ids():
            raise NotFound("no such voice in this session")
        return int(voice)

    @api.put("/ui/api/sessions/{sid}/voices/{voice}")
    async def ui_name_voice(sid: str, voice: str, request: Request):
        """Names a voice: {"name": "Ada Lovelace"}, with "remember": true to add its voice to the
        voice library as that person's (an explicit act; with 30 s of the voice's own speech it is
        a print, with 5 s to 30 s a sample, which adds up with the person's others). Somebody the
        meeting is shared with names it in this meeting alone, and remembers nothing: the voice
        library is its owner's, whose passes over it read the name the owner gave instead
        (Library.name_voice's ``shared``)."""
        number = voice_of(entry_or_404(sid), voice)
        view = shared_of(request)
        body = await read_json(request)
        name = naming.clean_name(body.get("name")) if isinstance(body, dict) else ""
        if not name:
            raise BadInput('expected {"name": "..."}')
        remember = body.get("remember", False)
        if not isinstance(remember, bool):
            raise BadInput("remember must be true or false")
        if remember and view is not None:
            return error(403, "a voice goes into the voice library of the meeting's owner, who alone remembers it")
        await run_in_threadpool(name_voice, sid, number, name, remember, False, view is not None)
        return ui_detail(entry_or_404(sid), view, sees_figures(request), request=request)

    def name_voice(sid: str, number: int, name: str, remember: bool, by_agent: bool = False, alone: bool = False,
                   source: str | None = None, person_id: str | None = None, confirmed: bool = False) -> str:
        """Names a voice of a session (the page, and the agents' name_speaker, ``by_agent``),
        linking it to the person of the voice library of that name, or, ``remember``, adding its
        voice to the library as that person's (and seeing to what follows if that has them
        recognized, or no longer: App.recognition_changed); the name as it is spelled then. The people's
        pictures are seen to afterwards, on the worker (App.queue_pictures): a moment later.
        ``alone``: a name of this meeting's alone, given by somebody the meeting is shared with,
        linked to nobody of the voice library and kept apart from the owner's (Library.name_voice's
        ``shared``): the voice library's pictures don't follow it, so nothing is seen to. A
        suggestion accepted and remembered at once (by the owner) says whose it was (``source``),
        the person it stands for (``person_id``) and whether it was suggested across the band
        (``confirmed``: App.remember_voice)."""
        name = naming.clean_name(name)
        if not name:
            raise BadInput("a name is needed")
        if remember:
            known = app.people.get(person_id) if person_id else app.people.named(name)
            before = app.recognized(known["id"]) if known else False
            person = app.remember_voice(sid, number, name, person=person_id, confirmed=confirmed)
            app.recognition_changed(person["id"], before, but=sid)
        elif alone:
            person = None
        else:
            person = app.people.named(name)  # somebody already known is linked, so that renaming them renames this
        if person:
            name = person["name"]  # as that person is spelled
        lib.name_voice(sid, number, name, person["id"] if person else None, source, by=naming.AGENT if by_agent else None, shared=alone)
        if remember:
            # Other voices here may be the same person: match again with the new print.
            for rec in entry_or_404(sid).session.get("recordings", []):
                if fmt.speaker_turns(rec):
                    app.jobs.submit(sid, rec["id"], VOICES, kind=VOICES)
        if not alone:
            app.queue_pictures(sid)  # the voice may now stand for a person of the voice library, or no longer
        return name

    @api.delete("/ui/api/sessions/{sid}/voices/{voice}")
    async def ui_clear_voice(sid: str, voice: str, request: Request):
        """Takes back the name given to a voice here (Library.clear_voice_name). Somebody the
        meeting is shared with takes back only a name given through a share, which gives the
        voice the owner's again: the owner's own stays theirs."""
        number = voice_of(entry_or_404(sid), voice)
        view = shared_of(request)
        if view is not None and not lib.given_through_share(sid, number):
            return error(403, "only a name given through a share is taken back by those it is shared with: give the voice another name instead")
        await run_in_threadpool(lib.clear_voice_name, sid, number)
        if view is None:
            app.queue_pictures(sid)
        return ui_detail(entry_or_404(sid), view, sees_figures(request), request=request)

    @api.post("/ui/api/sessions/{sid}/voices/{voice}/suggestion")
    async def ui_suggestion(sid: str, voice: str, request: Request):
        """Accepts or rejects a name a machine source has for a voice: {"name": "...", "accept": true}.
        Accepted, it is a name you gave; rejected, it is not offered for that voice again. The
        owner's alone (SHARED_ROUTES): suggestions come of their voice library, among others.
        ``"remember": true`` with it also adds the voice to the voice library as the person it
        stands for (``name_voice``), as the page does on confirming a voice suggested across the
        band: it is kept as the person's way of sounding in that band, which names from then on
        (people.People._profile_for)."""
        entry = entry_or_404(sid)
        number = voice_of(entry, voice)
        body = await read_json(request)
        name = naming.clean_name(body.get("name")) if isinstance(body, dict) else ""
        if not name or not isinstance(body.get("accept"), bool):
            raise BadInput('expected {"name": "...", "accept": true or false}')
        remember = body.get("remember", False)
        if not isinstance(remember, bool) or (remember and not body["accept"]):
            raise BadInput("remember must be true or false, and only with a name accepted")
        if body["accept"]:
            found = entry.who()[number]
            claim = next((c for c in found["evidence"] + found["suggestions"] if naming.same_name(c["name"], name)), None)
            if claim is None and found["room"] and naming.same_name(found["room"]["name"], name):
                # A voice of a room may be said to be the person on its tile whether or not the
                # question is still open: two voices there may be one person heard as two.
                claim = {"name": found["room"]["name"], "source": naming.SCREEN}
            if claim is None:
                raise BadInput(f"nothing suggests {name} for this voice")
            if remember:
                await run_in_threadpool(name_voice, sid, number, claim["name"], True, False, False, claim["source"],
                                        claim.get("person"), bool(claim.get("across")))
            else:
                await run_in_threadpool(lib.name_voice, sid, number, claim["name"], claim.get("person"), claim["source"])
        else:
            await run_in_threadpool(lib.reject_voice_name, sid, number, name)
        app.queue_pictures(sid)
        return ui_detail(entry_or_404(sid), figures=sees_figures(request), request=request)

    @api.post("/ui/api/sessions/{sid}/who")
    async def ui_who(sid: str):
        """Works out who is who again: reads the screen of the session's recordings afresh
        (which then names their voices), and matches their voices against the voice library."""
        entry = entry_or_404(sid)
        jobs = app.queue_screen(sid, again=True)
        for rec in entry.session.get("recordings", []):
            if entry.screen_file(rec["id"]) is None:
                jobs += await run_in_threadpool(app.name_voices, sid, rec["id"])
            else:
                jobs += app.queue_voices(sid, rec["id"])
        return {"jobs": jobs}

    @api.post("/ui/api/sessions/{sid}/speakers")
    def ui_speakers(sid: str):
        """Has the model that tells voices apart find the speaker turns of the session's
        recordings (again, if it has before), with a picture or without: the transcript's
        lines then go to the voices it heard. A meeting's screen names them, where there is
        one; otherwise you do, or the voice library. 400 with the reason when it can be run on
        none of the session's recordings."""
        return {"jobs": tell_voices_apart(entry_or_404(sid))}

    def tell_voices_apart(entry: Entry) -> list[dict]:
        """Queues the telling apart of a session's voices (the page's button, and the agents'):
        the jobs; BadInput with the reason when it can be done for none of its recordings."""
        if app.registry.speaker_model is None:
            raise BadInput('no model that tells voices apart is set up (docs/desktop/engines.md, "Set them up")')
        jobs = app.queue_speakers(entry.id, again=True)
        if not jobs:
            reasons = [found["why"] for found in app.tell_voices(entry)["recordings"].values() if found["why"]]
            raise BadInput(reasons[0] if reasons else "this session has no recordings")
        return jobs

    @api.get("/ui/api/sessions/{sid}/screen/{rid}/frame")
    async def ui_screen_frame(sid: str, rid: str, t: int = 0, box: str | None = None, w: str | None = None):
        """The picture ?t= ms into a recording (the part ?box=x0,y0,x1,y1 of it), as a JPEG:
        the moments the session page shows as evidence; ?w=N scales it down to N pixels wide
        at most (a speaker's small picture)."""
        width = picture_width(w)
        path = entry_or_404(sid).screen_file(rid)
        if path is None:
            raise NotFound("no picture of this recording is kept")
        corners = None
        if box is not None:
            parts = box.split(",")
            if len(parts) != 4 or not all(part.isascii() and part.isdigit() and len(part) <= 5 for part in parts):
                raise BadInput("box must be x0,y0,x1,y1")
            corners = tuple(int(part) for part in parts)
        if not 0 <= t <= fmt.MAX_MS:
            raise BadInput("t must be milliseconds from the start of the recording")
        image = await run_in_threadpool(screenread.crop, path, t, corners)
        if image is None:
            raise NotFound("no picture at that moment")
        if width is not None:
            image = await run_in_threadpool(scaled_jpeg, image, width) or image
        return Response(image, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})

    @api.delete("/ui/api/sessions/{sid}/screen/{rid}")
    async def ui_screen_delete(sid: str, rid: str, request: Request):
        """Deletes the picture kept of a recording (what was read from it stays)."""
        entry_or_404(sid)
        await run_in_threadpool(lib.drop_screen, sid, rid)
        return ui_detail(entry_or_404(sid), figures=sees_figures(request), request=request)

    @api.post("/ui/api/sessions/{sid}/slides")
    def ui_slides(sid: str, recording: str | None = None):
        """Finds the slides in the picture kept of each of the session's recordings (?recording=
        that one's alone), again where they were found before (what is found then takes the
        place of what was). 404 for a recording the session doesn't have; 400 when no recording
        asked about has its picture kept."""
        entry = entry_or_404(sid)
        if recording is not None and entry.recording(recording) is None:
            raise NotFound("no such recording in this session")
        jobs = app.queue_slides(sid, again=True, rec_id=recording)
        if not jobs:
            raise BadInput("this recording's picture isn't kept, so there is nothing to find slides in" if recording is not None
                           else "none of this session's recordings has its picture kept, so there is nothing to find slides in")
        return {"jobs": jobs}

    @api.get("/ui/api/sessions/{sid}/slides/{rid}/{name}")
    async def ui_slide(sid: str, rid: str, name: str, w: str | None = None):
        """The picture of a slide, as a JPEG; ?w=N for one N pixels wide at most (the small one
        the page shows over its scrubber). A picture's name is never used for another, so the
        browser may keep it."""
        width = picture_width(w)
        path = entry_or_404(sid).slide_file(rid, name)
        if path is None:
            raise NotFound("no such slide in this recording")
        headers = {"Cache-Control": "private, max-age=31536000, immutable"}
        if width is not None:
            small = await run_in_threadpool(small_picture, path, width)
            if small is not None:
                return Response(small, media_type="image/jpeg", headers=headers)
        return FileResponse(path, media_type="image/jpeg", headers=headers)

    @api.post("/ui/api/sessions/{sid}/recap")
    def ui_recap(sid: str):
        """Has the summary model write the session's recap (again, if it has one): its summary,
        topics, decisions, action items and open questions. The job waits for the session's
        other jobs. 400 with the reason when it can't be written."""
        entry = entry_or_404(sid)
        why = app.cannot_recap(entry)
        if why is not None:
            raise BadInput(why)
        return {"jobs": app.queue_recap(sid, again=True)}

    @api.put("/ui/api/sessions/{sid}/recap/actions/{action}")
    async def ui_mark_action(sid: str, action: str, request: Request):
        """Marks an action item of the session's recap as done, or as not done after all:
        {"done": true}. 404 where the recap has no item of that id."""
        entry_or_404(sid)
        body = await read_json(request)
        done = body.get("done") if isinstance(body, dict) else None
        if not isinstance(done, bool):
            raise BadInput('expected {"done": true} or {"done": false}')
        await run_in_threadpool(lib.mark_action, sid, action, done)
        return ui_detail(entry_or_404(sid), shared_of(request), sees_figures(request), request=request)

    @api.post("/ui/api/sessions/{sid}/transcribe")
    async def ui_transcribe(sid: str, request: Request):
        """Transcribes a session's recordings (again), as the phone's call does. The page may
        also say what the models are to hear of those recorded with the microphone beside the
        meeting's sound, ``"hear": "both" | "meeting" | "mic"``: it is kept with each, and its
        voices are told apart again in the same sound."""
        entry = entry_or_404(sid)
        body = await read_json(request, required=False)
        if not (isinstance(body, dict) and "hear" in body):
            return {"jobs": submit_jobs(entry, body, is_admin(request))}
        body = dict(body)
        hear = body.pop("hear")
        if hear not in HEAR:
            raise BadInput(f"hear must be one of {', '.join(HEAR)}")
        model, targets = transcription_asked(entry, body, is_admin(request))  # the rest is checked before anything is kept
        for rec in targets:
            if entry.channel_roles(rec["id"]) is not None:
                app.library.update_stream(entry.id, rec["id"], hear=hear)
        return {"jobs": [app.jobs.submit(entry.id, r["id"], model) for r in targets]}

    @api.get("/ui/api/sessions/{sid}/photo/{name}")
    def ui_photo(sid: str, name: str):
        entry = entry_or_404(sid)
        path = entry.photo_file(name)
        if path is None:
            raise NotFound("no such photo in this session")
        media = {".png": "image/png", ".webp": "image/webp"}.get(path.suffix.lower(), "image/jpeg")
        return FileResponse(path, media_type=media, headers={"Cache-Control": "no-cache"})

    @api.get("/ui/api/sessions/{sid}/audio/{rid}")
    def ui_audio(sid: str, rid: str):
        entry = entry_or_404(sid)
        rec = entry.recording(rid)
        if rec is None:
            raise NotFound("unknown recording")
        path = entry.audio_file(rec)
        if path is None:
            raise NotFound("this recording's audio isn't on the desktop yet")
        media = "audio/mp4" if path.suffix == ".m4a" else "audio/aac"
        return FileResponse(path, media_type=media, headers={"Cache-Control": "no-cache"})

    @api.get("/ui/api/sessions/{sid}/export.{ext}")
    def ui_export(sid: str, ext: str, request: Request, recording: str | None = None, download: int = 1):
        entry = entry_or_404(sid)
        s = entry.session
        base = fmt.safe_filename(s.get("title", ""), entry.id)
        names, limitations = entry.model_names(), entry.limitations()
        # Who spoke how much heads the Markdown and the text, for those shown it (sees_figures).
        figures = entry.statistics(talk_over=False) if ext in ("md", "txt") and sees_figures(request) else None
        if ext == "md":
            body, media, filename = fmt.session_markdown(s, True, names, limitations, figures), "text/markdown", f"{base}.md"
        elif ext == "txt":
            body, media, filename = fmt.session_text(s, names, limitations, figures), "text/plain", f"{base}.txt"
        elif ext == "srt":
            recs = s.get("recordings", [])
            rec = entry.recording(recording) if recording else next((r for r in recs if r.get("transcript")), recs[0] if recs else None)
            if rec is None:
                raise NotFound("no such recording")
            if not rec.get("transcript"):
                raise BadInput("this recording has no transcript yet")
            n = fmt.recording_number(s, rec["id"])
            body, media = fmt.recording_srt(rec, fmt.line_speakers(s, rec)), "application/x-subrip"
            filename = f"{base}.srt" if len(recs) == 1 else f"{base} - recording {n}.srt"
        else:
            raise NotFound("export formats: md, txt, srt")
        disposition = "attachment" if download else "inline"
        headers = {"Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(filename)}"}
        return Response(body.encode("utf-8"), media_type=f"{media}; charset=utf-8", headers=headers)

    @api.get("/ui/api/search")
    def ui_search(request: Request, q: str = "", limit: int = 300):
        """The search of every session (search.py). Signed in, of the meetings shared with the
        asker too, and those of their teams: a hit of one says so, ``shared: {space, role, via,
        owner}`` (and ``team``, for a team's), beside its own ``sessionId`` (which opens at
        /ui/api/shared/{space}/{sessionId})."""
        theirs = {e.id: e for e in shared_entries(request)}
        found = search_entries([*lib.entries(), *theirs.values()], q, limit=max(1, min(limit, 2000)))
        for hit in found["hits"]:
            shared = theirs.get(hit["sessionId"])
            if shared is not None:
                view = shared.access
                hit.update(sessionId=shared.entry.id, shared={"space": view.space, "role": view.role, "via": view.via, "owner": dict(view.owner),
                                                              **({"team": dict(view.team)} if view.team is not None else {})})
        return found

    @api.get("/ui/api/jobs")
    def ui_jobs():
        jobs = app.jobs.all(limit=300)
        titles: dict[str, Any] = {}
        for j in jobs:
            sid = j["sessionId"]
            if sid not in titles:
                titles[sid] = lib.get(sid)
            entry = titles[sid]
            j["sessionTitle"] = entry.session.get("title") if entry else None
            j["recordingNumber"] = fmt.recording_number(entry.session, j["recordingId"]) if entry else 0
            j["recordingCount"] = len(entry.session.get("recordings", [])) if entry else 0
            j["modelName"] = JOB_NAMES.get(j["kind"]) or app.registry.name_of(j["model"])
        return {"jobs": jobs}

    @api.delete("/ui/api/jobs/{jid}")
    def ui_cancel(jid: str):
        if not app.jobs.cancel(jid):
            raise NotFound("no such queued or running job")
        return {"cancelled": jid}

    @api.delete("/ui/api/sessions/{sid}/jobs/{jid}")
    def ui_cancel_of(sid: str, jid: str):
        """Cancels a queued or running job of the session ``sid``, as DELETE /ui/api/jobs/{jid}
        does; reached on a team's meeting by those who may run its jobs again (SHARED_ROUTES)."""
        job = app.jobs.get(jid)
        if job is None or job.get("sessionId") != sid or not app.jobs.cancel(jid):
            raise NotFound("no such queued or running job")
        return {"cancelled": jid}

    def pair_urls(request: Request) -> list[str] | None:
        """Where a phone reaches this server: on the single-user app, this machine's addresses
        on the LAN (None); signed in, the address the page itself was opened by, as the
        proxy in front of the server passes it on, since a phone reaches the server that way too."""
        return None if space is None else [public_url(request)]

    @api.get("/ui/api/pair")
    def ui_pair(request: Request):
        if not pairing:  # (no code given: none would let a phone in)
            return error(403, PAIRING_OFF)
        return pair_info(app, port, url_scheme, pair_urls(request))

    @api.post("/ui/api/pair/reset")
    def ui_pair_reset(request: Request):
        if not pairing:  # (nor is one made)
            return error(403, PAIRING_OFF)
        app.config.reset_token()
        return pair_info(app, port, url_scheme, pair_urls(request))

    @api.post("/ui/api/import/path")
    async def ui_import_path(request: Request):
        """A path on this computer: a backup folder, a zip of one, or an audio or video file."""
        if space is not None:
            # The server's disk holds everybody's spaces: nobody signed in imports from it by
            # name. A file is uploaded instead (import/media, import/zip).
            return error(403, "a file on the server can't be imported by its path here: upload it instead")
        body = await read_json(request)
        if not isinstance(body, dict) or not isinstance(body.get("path"), str) or not body["path"].strip():
            raise BadInput("expected {\"path\": \"...\"}")
        transcribe = body.get("transcribe", True)
        if not isinstance(transcribe, bool):
            raise BadInput("transcribe must be true or false")
        path = Path(os.path.expanduser(body["path"].strip()))
        if not path.exists():
            raise BadInput(f"{path} doesn't exist")
        if path.is_dir():
            return await run_in_threadpool(lib.import_tree, path)
        if not path.is_file():
            raise BadInput(f"{path} is not a file or a folder")
        if path.suffix.lower() == ".zip":
            work = Path(tempfile.mkdtemp(prefix="audiocool-import-"))
            try:
                return await run_in_threadpool(_import_zip, lib, path, work / "x")
            finally:
                shutil.rmtree(work, ignore_errors=True)
        entry, created = await run_in_threadpool(lib.import_media, path)
        return import_result(entry, created, transcribe)

    @api.post("/ui/api/import/media", status_code=201)
    async def ui_import_media(request: Request):
        return await receive_import(request)

    @api.post("/ui/api/import/zip")
    async def ui_import_zip(request: Request):
        """A zip of a backup folder, or of sessions' folders; those it adds are shared as
        ``?sharing=`` says (sharing_in_query), and made in the library of the team ``?team=``
        names (team_in_query). Signed in, the answer says which space they are in (``space``)."""
        named = await team_in_query(request)
        shares = sharing_in_query(request, team=named)
        work = Path(tempfile.mkdtemp(prefix="audiocool-import-"))
        into = None
        try:
            archive = work / "upload.zip"
            await receive_to_file(request, archive)
            if named is None:
                found = await run_in_threadpool(_import_zip, lib, archive, work / "x", shares)
            else:
                with spaces.putting_into(named.id):
                    def into_team():
                        # (Made once the zip has been found to have sessions in it: a refused one makes none.)
                        nonlocal into
                        into = spaces.team_space(identity_of(request).issuer, named)
                        return into.app.library

                    # (No jobs follow a zip's import: nobody's voice library names what it brings.)
                    found = await run_in_threadpool(_import_zip, into_team, archive, work / "x", shares, sharing.added(identity_of(request)))
        finally:
            shutil.rmtree(work, ignore_errors=True)
        if space is not None:
            found = {**found, "space": (into or space).key}
        return found

    def summaries_status(request: Request) -> dict:
        """The summary model's status. Signed in, whether it is running and how long its last
        reply took, and how fast, are for an admin: they come of anybody's recap or phone."""
        status = app.summaries.status()
        if space is not None and not identity_of(request).admin:
            for activity in ("running", "lastSeconds", "tokensPerSecond"):
                status.pop(activity, None)
        return status

    @api.get("/ui/api/summaries")
    def ui_summaries(request: Request):
        return summaries_status(request)

    # The summary model is the server's: signed in, only an admin fetches or deletes it.

    @api.post("/ui/api/summaries/download")
    def ui_summaries_download(request: Request):
        if (refused := only_admins(request)) is not None:
            return refused
        app.summaries.download()
        return summaries_status(request)

    @api.post("/ui/api/summaries/cancel")
    def ui_summaries_cancel(request: Request):
        if (refused := only_admins(request)) is not None:
            return refused
        app.summaries.cancel()
        return summaries_status(request)

    @api.delete("/ui/api/summaries")
    async def ui_summaries_delete(request: Request):
        if (refused := only_admins(request)) is not None:
            return refused
        await run_in_threadpool(app.summaries.delete)
        return summaries_status(request)

    @api.exception_handler(people.NotKnown)
    async def _unknown_person(_: Request, exc: people.NotKnown):
        return error(404, str(exc))

    @api.get("/ui/api/people")
    def ui_people():
        """The voice library: everybody in it, each print and sample with where it came from
        (never its numbers), their picture (``{"url", "session", "date", "at"}``, or None),
        whether one may be kept (``keepPicture``), and whether they are recognized in other
        recordings, with the seconds of their speech that counts for it (``recognized``,
        ``voiceSeconds``: People.standing; ``minSeconds`` are needed), and the ways their voice is
        known (``profiles``: People.profiles). Each print and sample has the speech it is made of
        to play (``clips``: ``{"url", "seconds", "made", "at"}`` and ``"transcriptChanged"`` where
        it says so, one for each of its voices' parts; none where nothing is kept), whether its
        meeting is still in the library (``meeting``) and, where there is no clip of a meeting
        that is, why none could be cut from it (``clipTrouble``, App.cut_clips_of)."""
        found = []
        standing = app.people.standing(app.embedder)
        profiles = app.people.profiles(app.embedder)
        here = {entry.id for entry in lib.entries()}
        for p in app.people.all():
            kept, url = p.pop("picture", None), person_picture(p)
            p["picture"] = {"url": url, **{k: kept.get(k) for k in ("session", "date", "at")}} if url and isinstance(kept, dict) else None
            p["keepPicture"] = not p.pop("noPicture", False)
            p.pop("pictureSources", None)
            now = standing.get(p["id"], {"seconds": 0, "recognized": False})
            p["recognized"], p["voiceSeconds"] = now["recognized"], now["seconds"]
            p["profiles"] = profiles.get(p["id"], [])
            for x in p["prints"] + p["samples"]:
                x["clips"] = [{"url": f"/ui/api/people/{quote(p['id'])}/prints/{quote(str(x.get('id')))}/clip?v={quote(Path(c['file']).stem)}"
                                      + (f"&part={c['part']}" if c["part"] else ""),
                               **{k: c[k] for k in ("seconds", "made", "at", "transcriptChanged") if k in c}} for c in x["clips"]]
                x["meeting"] = x.get("session") in here
                if not x["clips"] and x["meeting"] and app.clip_trouble.get(x.get("id")):
                    x["clipTrouble"] = app.clip_trouble[x["id"]]
            found.append(p)
        return {"people": found, "enabled": app.config.voice_library, "model": people.MODEL_ID, "minSeconds": people.MIN_SECONDS,
                "sampleSeconds": people.SAMPLE_MIN_SECONDS}

    @api.patch("/ui/api/people/{pid}")
    async def ui_person_rename(pid: str, request: Request):
        """Renames a person (``{"name"}``; the voices given them follow), or says whether a picture
        of them may be kept (``{"keepPicture": true}``, after it was forgotten), or both."""
        body = await read_json(request)
        if not isinstance(body, dict) or not ("name" in body or "keepPicture" in body):
            raise BadInput('expected {"name": "..."} or {"keepPicture": true}')
        if "name" in body and not naming.clean_name(body.get("name")):
            raise BadInput('expected {"name": "..."}')
        if "keepPicture" in body and not isinstance(body["keepPicture"], bool):
            raise BadInput("keepPicture must be true or false")
        app.people.get(pid)  # (404 before anything changes)
        if "name" in body:
            who = app.people.rename(pid, body["name"])
            await run_in_threadpool(lib.rename_person, pid, who["name"])  # the voices given this person follow
        if "keepPicture" in body:
            app.people.allow_picture(pid, body["keepPicture"])
            if body["keepPicture"]:
                # Seen to again in the sessions that last gave them one (people.picture_sources).
                for source in app.people.picture_sources(pid):
                    app.queue_pictures(source["session"])
        return ui_people()

    @api.get("/ui/api/people/{pid}/picture")
    def ui_person_picture(pid: str):
        """A person's picture, as a JPEG. Its address carries the file's name (``?v=``), which a
        new picture changes; the browser asks again each time all the same (a small file), so
        that a picture forgotten is gone from it too."""
        path = app.people.picture_file(pid)
        if path is None:
            raise NotFound("this person has no picture")
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, no-cache"})

    @api.delete("/ui/api/people/{pid}/picture")
    def ui_person_picture_delete(pid: str):
        """Forgets a person's picture; none is kept of them again until ``keepPicture`` allows it."""
        app.people.forget_picture(pid)
        return ui_people()

    @api.post("/ui/api/people/pictures")
    async def ui_people_pictures():
        """Goes once through every session for pictures of the voice library's people:
        ``{"kept", "people", "sessions", "skipped"}`` (App.keep_all_pictures). 409 while another
        call is going through them."""
        try:
            return await run_in_threadpool(app.keep_all_pictures)
        except Busy as e:
            return error(409, str(e))

    @api.delete("/ui/api/people/{pid}")
    async def ui_person_delete(pid: str):
        app.people.delete(pid)
        await run_in_threadpool(lib.forget_person, pid)
        return ui_people()

    @api.delete("/ui/api/people/{pid}/prints/{print_id}")
    def ui_print_delete(pid: str, print_id: str):
        """Deletes one print of a person's, or one sample (their ids are of one kind). The names
        their voice gave by the way of sounding it was of go, and where they are still
        recognized, those recordings are matched again by what is left of it
        (App.voice_taken_from)."""
        way = app.people.way_of(pid, entry=print_id)
        app.people.delete_print(pid, print_id)
        app.voice_taken_from(pid, way)
        return ui_people()

    @api.delete("/ui/api/people/{pid}/profiles/{profile_id}")
    def ui_profile_delete(pid: str, profile_id: str):
        """Forgets one of the ways a person's voice is known (a profile: People.forget_profile),
        every print and sample of it. The names their voice gave by it go, and where they are
        still recognized, those recordings are matched again by what is left of it
        (App.voice_taken_from)."""
        way = app.people.way_of(pid, profile=profile_id)
        app.people.forget_profile(pid, profile_id)
        app.voice_taken_from(pid, way)
        return ui_people()

    # What the voice library keeps of how a person sounds can be listened to, and swapped for a
    # voice of another meeting of theirs: the voice library's alone, like everything under
    # /ui/api/people (never a shared meeting's route, nor the phone's or the agents'). A browser
    # keeps none of it (``CLIP_HEADERS``), as it keeps no picture of a signed-in person's.
    CLIP_HEADERS = {"Cache-Control": "private, no-store"}

    @api.get("/ui/api/people/{pid}/prints/{print_id}/clip")
    def ui_print_clip(pid: str, print_id: str, part: int = 0):
        """The speech a print or sample of a person's is made of, as AAC in MP4 (people.CLIPS);
        ``?part=N`` for the N-th voice's of one that several voices of a recording gave. 404 where
        there is none (its meeting was deleted before it could be cut, say)."""
        path = app.people.clip_file(pid, print_id, part)
        if path is None:
            raise NotFound("no speech of it is kept to play")
        return FileResponse(path, media_type="audio/mp4", headers=CLIP_HEADERS)

    def voice_number(voice: str) -> int:
        if not (voice.isascii() and voice.isdigit() and len(voice) <= 10):
            raise NotFound("no such voice in this session")
        return int(voice)

    @api.get("/ui/api/people/{pid}/meetings")
    async def ui_person_meetings(pid: str):
        """The meetings a person's voice is named in, by a person or by the voice library, that
        none of their prints or samples come from (App.voices_elsewhere): ``{"meetings":
        [{"session", "title", "date", "voice", "recording", "seconds", "by", "band", "sound"}]}``,
        ``sound`` the address of what keeping it would keep, to listen to first."""
        found = await run_in_threadpool(app.voices_elsewhere, pid)
        for m in found:
            m["sound"] = f"/ui/api/people/{quote(pid)}/meetings/{quote(m['session'])}/voices/{m['voice']}/sound"
        return {"meetings": found}

    @api.get("/ui/api/people/{pid}/meetings/{sid}/voices/{voice}/sound")
    async def ui_person_meeting_sound(pid: str, sid: str, voice: str):
        """The speech keeping a voice named as the person in a meeting would keep, cut from it
        now and kept nowhere (App.voice_clip_in), as AAC in MP4."""
        check_session_id(sid)
        data = await run_in_threadpool(app.voice_clip_in, pid, sid, voice_number(voice))
        return Response(data, media_type="audio/mp4", headers=CLIP_HEADERS)

    @api.post("/ui/api/people/{pid}/meetings/{sid}/voices/{voice}")
    async def ui_person_keep(pid: str, sid: str, voice: str, request: Request):
        """Keeps a voice named as the person in a meeting as theirs (Settings' Keep this too),
        and with ``{"replace": "<print or sample id>"}`` deletes that one of theirs afterwards,
        with its speech (Keep this instead): App.keep_voice. Returns the voice library."""
        check_session_id(sid)
        number = voice_number(voice)
        body = await read_json(request, required=False)
        replace = body.get("replace") if isinstance(body, dict) else None
        if (body is not None and not isinstance(body, dict)) or (replace is not None and not isinstance(replace, str)):
            raise BadInput('expected {"replace": "<the id of a print or sample>"}, or nothing')
        await run_in_threadpool(app.keep_voice, pid, sid, number, replace)
        return await run_in_threadpool(ui_people)

    def live_models() -> list[str]:
        """The models that can write live text: those on offer that recognize a piece of audio by themselves."""
        reg = app.registry
        return [m for m in reg.offered if can_do_live(reg.specs[m].factory(reg.device_for(reg.specs[m])))]

    @api.get("/ui/api/settings")
    def ui_settings(request: Request):
        return {"library": str(lib.root) if shows_folders else None, "name": app.config.name, "defaultModel": app.registry.default_id,
                # Signed in: who is, and so what they may change here (signed_in).
                "signedIn": signed_in(request),
                "libraryOverridden": app.config.library_overridden if shows_folders else None,
                # The model for live text: None for the default model, which is how it starts out.
                "liveModel": app.config.live_model, "liveModels": live_models(),
                # Who is who: whether voices can be remembered and matched, and whether a video's picture is kept.
                "voiceLibrary": app.config.voice_library, "keepScreen": app.config.keep_screen,
                # Whether a recording that was just transcribed has its voices told apart by itself.
                "autoTellVoices": app.config.auto_tell_voices,
                # Whether a session's recap is written by itself once its recordings are transcribed.
                "autoRecap": app.config.auto_recap,
                # What the voice on the microphone of a meeting recorded from a browser is called
                # (naming.py): None, as it is unless set, for the plain label ("You").
                "yourName": app.config.your_name, "recorderLabel": naming.RECORDER_LABEL,
                # Signed in, the person's own names and terms for the speech model (None: none).
                # The single-user app's glossary is set in config.json alone, as it was.
                **({"glossary": app.config.glossary} if space is not None else {})}

    @api.put("/ui/api/settings")
    async def ui_settings_put(request: Request):
        body = await read_json(request)
        if not isinstance(body, dict):
            raise BadInput("expected an object")
        # Signed in, a person's settings are their own (config.PersonConfig); the server's name
        # and its model for live text are the server's, which only an admin changes, and the
        # library folder is the deployment's: each person's sessions are in a folder of their own.
        server = app.config.system if space is not None else app.config
        if space is not None:
            # (Refused whatever it names, so that it doesn't say whether a folder is the one.)
            if "library" in body:
                return error(403, "the library folder is the server's: your sessions are kept in a folder of your own")
            now = {"name": app.config.name, "liveModel": app.config.live_model}
            if any(key in body and (body[key] or None) != now[key] for key in now) and (refused := only_admins(request)) is not None:
                return refused
        if "name" in body:
            if not isinstance(body["name"], str) or not body["name"].strip():
                raise BadInput("the computer name can't be empty")
            server.update(name=body["name"].strip()[:60])
        if "defaultModel" in body:
            model = body["defaultModel"]
            if model is not None and app.registry.get(model) is None:
                raise BadInput(f"unknown model {model!r}")
            if model is not None and model != app.registry.default_id:
                model_on_server(model, is_admin(request))
            app.config.update(defaultModel=model)
            # (what the settings say now: with the choice cleared, the deployment's default, if
            # it has one, or for a person the server's)
            app.registry.preferred_default = app.config.default_model
        if "liveModel" in body:
            model = body["liveModel"] or None  # nothing: the default model
            if model is not None and model not in live_models():
                raise BadInput(f"{model!r} isn't a model that can write live text")
            server.update(liveModel=model)
        for switch in ("voiceLibrary", "keepScreen", "autoTellVoices", "autoRecap"):
            if switch in body:
                if not isinstance(body[switch], bool):
                    raise BadInput(f"{switch} must be true or false")
                app.config.update(**{switch: body[switch]})
        if "glossary" in body and space is not None:
            if body["glossary"] is not None and not isinstance(body["glossary"], str):
                raise BadInput("glossary must be text, or null for none")
            words = (body["glossary"] or "").strip()
            if len(words) > GLOSSARY_MAX:
                raise BadInput(f"the glossary is at most {GLOSSARY_MAX} characters")
            app.config.update(glossary=words or None)
        if "yourName" in body:
            if body["yourName"] is not None and not isinstance(body["yourName"], str):
                raise BadInput("yourName must be text, or null for none")
            mine, before = naming.clean_name(body["yourName"]) or None, app.config.your_name
            if mine != before:
                app.config.update(yourName=mine)
                # The voices already taken for the person recording are called by it too.
                await run_in_threadpool(lib.rename_recorder, mine, before, space.key if space is not None else None)
        if "library" in body:
            if not isinstance(body["library"], str) or not body["library"].strip():
                raise BadInput("the library folder can't be empty")
            target = Path(os.path.expanduser(body["library"].strip()))
            if target.resolve() != lib.root.resolve() or app.config.library_overridden:
                try:
                    target.mkdir(parents=True, exist_ok=True)
                except OSError as e:
                    raise BadInput(f"can't use {target}: {e}") from e
                await run_in_threadpool(app.set_library, target)
            else:
                await run_in_threadpool(lib.refresh, True)  # same folder: just look at it again
        return ui_settings(request)

    stream_routes("/ui/api")

    @api.post("/ui/api/streams/{stream_id}/capture")
    async def ui_stream_capture(stream_id: str, request: Request):
        """What the Record page measured of how much of the sound reached it, all of it so far
        (streams.check_capture). It is kept with the stream's record, and the session page says
        from it whether the recording is missing part of its sound. The web UI's alone: the
        phone records its own microphone, without a browser in between."""
        report = check_capture(await read_json(request))
        return {"capture": await run_in_threadpool(app.streams.note_capture, stream_id, report)}

    @api.api_route("/ui/{rest:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
    def ui_unknown(rest: str):
        raise NotFound("not found")

    # ---------------------------------------------------------------------------------------
    # The single-page app

    @api.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html", headers={"Cache-Control": "no-cache"})

    api.mount("/static", _Fresh(directory=STATIC_DIR), name="static")
    return api


# -- the teams' libraries (spaces.py) -------------------------------------------------------------

#: What a request naming a team is told while the provider can't be asked which team that is.
TEAMS_SLOW = "teams can't be asked just now which team that is: try again shortly"
#: The most meetings one request moves, or shares (POST /ui/api/move, /ui/api/sharing).
MOST_AT_ONCE = 500


def checked_shares(who: Any, teams: Any, spaces: Spaces | None, owner: str | None, asked: Any, before: list[dict]) -> list[dict]:
    """The shares a request from the person ``who`` names (an auth.Identity) gives a meeting,
    checked (sharing.checked): they share it, with the groups their token names or the page shows
    them (sharing.sharable_groups), never the teams' parent, and it is the person ``owner``'s (a
    subject; None for a team's library, which is nobody's: its shares are those beyond the team).
    ``before``: its shares as they are."""
    parent = getattr(teams, "parent", None) if teams is not None else None
    return sharing.checked(asked, who, owner, before,
                           known=lambda subject: spaces.known(who.issuer, subject) if spaces is not None else None,
                           groups=sharing.sharable_groups(who, teams), never=[parent] if isinstance(parent, str) else [])


def team_named(spaces: Spaces | None, teams: Any, who: Any, team_id: Any, make: bool = True) -> tuple[Space | None, Any]:
    """The library of the team of the id ``team_id`` (its group's id, as the teams routes name a
    team) that the person ``who`` names (an auth.Identity) is to put a meeting in, made the first
    time with ``make`` (else None until it is), with the team as the provider has it now
    (teams.Team): a team they are on by their token's groups, or any team for an admin. NotFound
    ("no such team") for any other id, and while teams are off; 503 where the provider can't be
    asked which team it is. It may wait on the provider: call it off the event loop."""
    lookup = getattr(teams, "lookup", None) if teams is not None else None
    if spaces is None or lookup is None or not isinstance(team_id, str):
        raise NotFound("no such team")
    try:
        team = lookup(team_id)
    except Exception as e:  # noqa: BLE001 - whatever went wrong, it can't be said which team it is
        log.warning("The team %s can't be looked up now: %s", team_id[:40], e)
        raise StarletteHTTPException(503, TEAMS_SLOW) from None
    if team is None or not (who.admin or sharing.on_team(who.groups, team.path)):
        raise NotFound("no such team")
    return spaces.team_space(who.issuer, team, make=make), team


def added_shown(spaces: Spaces | None, issuer: str | None, sidecar: Any) -> tuple[dict | None, int | None]:
    """Who put a meeting in a team's library, and when (sharing.team_record), as the page shows
    them: ``{"username", "name"}``, as their space here has them now (else as they were then),
    and the time in ms; (None, None) where the sidecar says nothing of it (a person's meeting)."""
    record = sharing.team_record(sidecar)
    if record is None:
        return None, None
    by, shown = record.get("addedBy"), None
    if by is not None:
        known = spaces.known(issuer, by["subject"]) if spaces is not None and isinstance(issuer, str) else None
        shown = {"username": (known or by).get("username"), "name": (known or by).get("name")}
    return shown, record.get("addedAt")


def meetings_asked(body: Any) -> list[dict]:
    """The meetings a request to move or share many names, ``{"meetings": [{"space", "id"}, ...]}``:
    each an object with a session's id and, but for one of the asker's own, its space's key."""
    meetings = body.get("meetings") if isinstance(body, dict) else None
    if not (isinstance(meetings, list) and 1 <= len(meetings) <= MOST_AT_ONCE
            and all(isinstance(m, dict) and isinstance(m.get("id"), str) and isinstance(m.get("space"), (str, type(None)))
                    for m in meetings)):
        raise BadInput(f'say which meetings, 1 to {MOST_AT_ONCE}: {{"meetings": [{{"space": "<key>", "id": "<session id>"}}, ...]}}')
    return meetings


def refused_one(meeting: dict, status: int, why: str) -> dict:
    """A refusal of one meeting of many, as POST /ui/api/move and /ui/api/sharing give it."""
    return {"space": meeting["space"], "id": meeting["id"], "ok": False, "status": status, "error": why}


def each_alone(meeting: dict, own: Space, one: Callable[[dict], dict], done: str) -> dict:
    """What ``one`` does with one meeting of many (POST /ui/api/move, /ui/api/sharing), named
    ``{"space", "id"}`` (the asker's own space, ``own``, where it names none): whatever goes
    wrong with it is its result alone (HTTP's status, else a 500 that is logged), and the others
    are seen to all the same. ``done`` is what was to be done with it ("moved", "shared")."""
    meeting = {"space": meeting.get("space") or own.key, "id": meeting["id"]}
    try:
        return one(meeting)
    except StarletteHTTPException as e:
        return refused_one(meeting, e.status_code, str(e.detail) if e.detail else "error")
    except Exception:  # noqa: BLE001 - one meeting's trouble isn't the others'
        log.exception("Meeting %s/%s couldn't be %s", meeting["space"], meeting["id"], done)
        return refused_one(meeting, 500, f"it couldn't be {done} just now: try again")


def signed_in_routes(api: FastAPI, spaces: Spaces, build, teams=None, signups=None, pairing: bool = True) -> None:
    """The routes of a server people sign in to, behind its guard: what is shared with the person
    a request is from; an admin's, which say whose each space is and take its pairing code or
    agent token back (never showing either, nor what is in the space; with ``pairing`` False, no
    new pairing code is made, as no phone is paired: create_app), and with ``signups``
    (signups.py) list the people who signed up and let them in or turn them away; the teams' when
    there are ``teams`` (teams.py); and then everything else, which is answered by the routes of
    the space of whoever the request is from, or of a meeting's owner for those it is shared with
    (``build(space, peers)`` makes a space's, once for each, ``peers`` giving the others';
    _SpaceRoutes)."""

    def refused(request: Request) -> Response | None:
        return None if identity_of(request).admin else error(403, "only an admin of this server can do that")

    @api.get("/ui/api/shared")
    def shared_with_me(request: Request):
        """The meetings of others shared with the person the request is from, with the groups its
        token names, newest first: ``{"sessions": [{space, id, title, startedAt, durationMs,
        owner: {username, name}, role, via, sharedBy}]}``, each of which opens at
        /ui/api/shared/{space}/{id}. ``sharedBy`` is who made the share that lets them in, as
        their space here has them (null where it can't be said); a team's meeting shared with
        them beyond the team says which team's it is (``team``). Those of the teams they are on
        are in /ui/api/team-libraries, not here."""
        who = identity_of(request)
        found = []
        for there, entry, view in spaces.shared_with(who, request.state.space.key):
            by = sharing.shared_by(entry.sidecar, who, view.via)
            known = spaces.known(who.issuer, by) if by else None
            item = {"space": there.key, "id": entry.id, "title": entry.session.get("title", ""),
                    "startedAt": entry.session.get("createdAt", 0),
                    "durationMs": sum(entry.audio_duration_ms(r) for r in entry.session.get("recordings", [])),
                    "owner": dict(view.owner), "role": view.role, "via": view.via,
                    "sharedBy": {"username": known.get("username"), "name": known.get("name")} if known else None}
            if view.team is not None:
                item["team"] = dict(view.team)
            found.append(item)
        return {"sessions": found}

    @api.post("/ui/api/sharing")
    async def share_many(request: Request):
        """Shares many meetings with one person or group, or takes that share away from them:
        ``{"meetings": [{space, id}, ...], "add": {kind, subject | path, role}}`` or ``"remove":
        {kind, subject | path}``. Each meeting is one the asker manages (their own; a team's, by
        its owners; any, by an admin) and is checked as PUT /ui/api/sessions/{id}/sharing checks
        it, its other shares left as they are; ``{"results": [...]}``, one for each, in order."""
        body = await read_json(request)
        meetings = meetings_asked(body)
        add, remove = body.get("add"), body.get("remove")
        if (add is None) == (remove is None):
            raise BadInput('say what to share: "add": {"kind", "subject" or "path", "role"}, or "remove": {"kind", "subject" or "path"}; one of them')
        whom = sharing.share_key(add if add is not None else remove)
        who, own = identity_of(request), request.state.space

        def one(meeting: dict) -> dict:
            if not SESSION_ID.fullmatch(meeting["id"]):
                return refused_one(meeting, 400, "invalid session id")
            if meeting["space"] == own.key:
                there, entry = own, own.app.library.get(meeting["id"])
                view = None
            else:
                found = spaces.access_to(who, own.key, meeting["space"], meeting["id"])
                there, entry, view = found if found is not None else (None, None, None)
            if entry is None:
                return refused_one(meeting, 404, f"unknown session {meeting['id']}")
            if view is not None and not view.manage:
                return refused_one(meeting, 403, "only the team's owners and the server's admins can share it beyond the team"
                                   if view.team is not None else "only the meeting's owner and the server's admins can do that")
            if view is not None and view.role == sharing.ADMIN:
                try:
                    spaces.admin_opened(there, meeting["id"], who)
                except NotFound:
                    return refused_one(meeting, 404, f"unknown session {meeting['id']}")
                except Exception:  # noqa: BLE001 - logged where it failed (Spaces.admin_opened)
                    return refused_one(meeting, 503, "your opening of it couldn't be written down for its owner, so it isn't changed: try again")
            before = sharing.shares_of(entry.sidecar)
            asked = [s for s in before if sharing.share_key(s) != whom]
            if add is not None:
                at = next((i for i, s in enumerate(before) if sharing.share_key(s) == whom), len(asked))
                asked.insert(at, add)
            try:
                shares = checked_shares(who, teams, spaces, there.profile.get("subject"), asked, before)
            except BadInput as e:
                return refused_one(meeting, 400, str(e))
            if shares != before:
                try:
                    entry = there.app.library.set_sharing(meeting["id"], shares)
                except NotFound:
                    return refused_one(meeting, 404, f"unknown session {meeting['id']}")
                log.info("%s set %s/%s's sharing: %d share(s)", who.username, there.key, meeting["id"], len(shares))
            return {**meeting, "ok": True, "changed": shares != before, "shares": sharing.shares_of(entry.sidecar)}

        return {"results": await run_in_threadpool(lambda: [each_alone(m, own, one, "shared") for m in meetings])}

    if teams is not None:
        if callable(getattr(teams, "lookup", None)):
            # A team's library is reached by its team's path as the provider has it now.
            spaces.team_lookup = teams.lookup

        @api.get("/ui/api/team-libraries")
        def team_libraries(request: Request):
            """The teams the person the request is from is on, with their meetings:
            ``{"teams": [{id, name, path, space, owner, mayManage, sessions}], "partial"}``, each
            meeting as /ui/api/sessions lists one, with its space, who added it and when, what
            they may do with it (``access``) and, for those who manage it, whom it is shared with
            beyond the team (``shares``). ``partial``: the provider can't be asked which teams
            they are on, and only the teams' libraries their token's groups name are there."""
            who, own = identity_of(request), request.state.space
            partial = False
            try:
                mine = [({"id": team.id, "name": team.name, "path": team.path}, spaces.team_space(who.issuer, team, make=False))
                        for team in teams.teams_of(who)]
            except Exception as e:  # noqa: BLE001 - whatever went wrong: the libraries known here, by the token
                log.info("The teams of %s can't be had from the provider now, so those of the libraries here are listed: %s",
                         who.username, e)
                partial = True
                mine = [(team, there) for there, team in spaces.team_libraries_of(who)]
            listed = []
            for team, there in mine:
                sessions = []
                if there is not None:
                    jobs: dict[str, list[dict]] = {}
                    for j in reversed(there.app.jobs.all(limit=500)):
                        jobs.setdefault(j["sessionId"], []).append(j)
                    for entry in sorted(there.app.library.entries(), key=lambda e: e.session.get("createdAt", 0), reverse=True):
                        view = sharing.access(who, own.key, there.key, there.person, entry.sidecar, team=team)
                        if view is None or view.role != sharing.MEMBER:  # (one another member is recording)
                            continue
                        summary = session_summary(there.app, entry, jobs.get(entry.id, []), session_path(entry, view))
                        summary["streams"] = []
                        summary["people"] = {**summary["people"], "toConfirm": 0}
                        added_by, added_at = added_shown(spaces, there.profile.get("issuer"), entry.sidecar)
                        summary.update(space=there.key, addedBy=added_by, addedAt=added_at, access=view.shown(),
                                       shares=sharing.shares_of(entry.sidecar) if view.manage else None)
                        sessions.append(summary)
                owner = sharing.owns_team(who.groups, team["path"]) if isinstance(team.get("path"), str) else False
                listed.append({**team, "space": there.key if there is not None else None, "owner": owner,
                               "mayManage": owner or bool(who.admin), "sessions": sessions})
            listed.sort(key=lambda t: ((t["name"] or "").casefold(), t["id"] or ""))
            return {"teams": listed, "partial": partial}

        @api.post("/ui/api/move")
        async def move_meetings(request: Request):
            """Moves meetings into the library of a team, or out of one into the asker's own:
            ``{"meetings": [{space, id}, ...], "to": {"team": id} | {"library": true}}``. Their own
            into a team they are on; a team's into another, or into their own Library, by its
            owners and the server's admins (Spaces.move). ``{"to": {space, team}, "results":
            [...]}``, one for each meeting, in order."""
            body = await read_json(request)
            meetings = meetings_asked(body)
            to = body.get("to")
            if not (isinstance(to, dict) and (set(to) == {"team"} and isinstance(to["team"], str)
                                              or set(to) == {"library"} and to["library"] is True)):
                raise BadInput('say where to: {"team": "<team id>"} or {"library": true}')
            who, own = identity_of(request), request.state.space

            def work() -> dict:
                if "team" in to:
                    # (Its library is made for the first meeting that may go into it: a move of
                    # nothing but meetings refused makes none.)
                    target, team = team_named(spaces, teams, who, to["team"], make=False)
                    shown = {"id": team.id, "name": team.name, "path": team.path}
                    gate = spaces.putting_into(team.id)
                else:
                    target, team, shown, gate = own, None, None, contextlib.nullcontext()
                added = sharing.added(who) if team is not None else None

                def one(meeting: dict) -> dict:
                    nonlocal target
                    if not SESSION_ID.fullmatch(meeting["id"]):
                        return refused_one(meeting, 400, "invalid session id")
                    if meeting["space"] == own.key:
                        source = own if own.app.library.get(meeting["id"]) is not None else None
                        view = None
                    else:
                        found = spaces.access_to(who, own.key, meeting["space"], meeting["id"])
                        source, view = (found[0], found[2]) if found is not None else (None, None)
                    if source is None:
                        return refused_one(meeting, 404, f"unknown session {meeting['id']}")
                    if view is not None and source.team is None:
                        return refused_one(meeting, 403, "only your own meetings and your teams' meetings can be moved")
                    if view is not None and not view.manage:
                        return refused_one(meeting, 403, "only the team's owners and the server's admins can move its meetings")
                    if target is not None and source.key == target.key:
                        return refused_one(meeting, 400, "it is in that library already")
                    if view is not None and view.role == sharing.ADMIN:
                        try:
                            spaces.admin_opened(source, meeting["id"], who)
                        except NotFound:
                            return refused_one(meeting, 404, f"unknown session {meeting['id']}")
                        except Exception:  # noqa: BLE001 - logged where it failed (Spaces.admin_opened)
                            return refused_one(meeting, 503, "your opening of it couldn't be written down for its owner, so it isn't moved: try again")
                    try:
                        if target is None:
                            refused = spaces.move_refused(source, source.app.library.require(meeting["id"]))
                            if refused is not None:
                                raise refused
                            target = spaces.team_space(who.issuer, team)
                        moved = spaces.move(source, target, meeting["id"], who, added)
                    except MovedRefused as e:
                        return refused_one(meeting, e.status, str(e))
                    except NotFound:
                        return refused_one(meeting, 404, f"unknown session {meeting['id']}")
                    return {**meeting, "ok": True, "moved": {"space": target.key, "id": moved.id}}

                with gate:
                    results = [each_alone(m, own, one, "moved") for m in meetings]
                return {"to": {"space": target.key if target is not None else None, "team": shown}, "results": results}

            return await run_in_threadpool(work)

    @api.get("/ui/api/admin/accounts/{key}/sessions")
    def admin_sessions(key: str, request: Request):
        """For an admin, a person's meetings to open, newest first: when each was and how long,
        and nothing of what it is. That an admin learns by opening it, which its owner is shown
        (sharing.py)."""
        if (no := refused(request)) is not None:
            return no
        there = spaces.get(key)
        if there is None:
            raise NotFound("no such account")
        entries = sorted(there.app.library.entries(), key=lambda e: e.session.get("createdAt", 0), reverse=True)
        return {"sessions": [{"space": there.key, "id": e.id, "startedAt": e.session.get("createdAt", 0),
                              "durationMs": sum(e.audio_duration_ms(r) for r in e.session.get("recordings", []))} for e in entries]}

    @api.get("/ui/api/admin/accounts")
    def admin_accounts(request: Request):
        """Everybody's space: whose it is (the names they signed in with lately), when they
        were first and last here, and whether an agent may use it; and the teams' libraries
        (``teams``: each one's team and how many meetings it has, nothing of what they are).
        The libraries with no meetings of teams that are gone are removed first
        (Spaces.drop_gone_teams); one with meetings is listed, for them to be moved out."""
        if (no := refused(request)) is not None:
            return no
        spaces.drop_gone_teams()
        return {"accounts": spaces.accounts(), "teams": spaces.team_accounts()}

    @api.post("/ui/api/admin/accounts/{key}/pairing")
    def admin_reset_pairing(key: str, request: Request):
        """Gives a space a new pairing code: the phone paired with it is let in no more."""
        if (no := refused(request)) is not None:
            return no
        if not pairing:
            return error(403, PAIRING_OFF)
        if not spaces.reset_pairing(key):
            raise NotFound("no such account")
        return {"accounts": spaces.accounts()}

    @api.delete("/ui/api/admin/accounts/{key}/agents")
    def admin_drop_agent(key: str, request: Request):
        """Takes a space's agent token back: no agent is let into it any more."""
        if (no := refused(request)) is not None:
            return no
        if not spaces.drop_agent(key):
            raise NotFound("no such account")
        return {"accounts": spaces.accounts()}

    if signups is not None:
        from .signups import routes as signups_routes

        signups_routes(api, signups, refused)
    if teams is not None:
        from .teams import routes as teams_routes

        # (With the spaces: a team that is deleted, or made under the name of one that is gone,
        # has the shares with it taken away, Spaces.drop_group_shares.)
        teams_routes(api, teams, spaces)
    api.router.routes.append(_EveryPath("", app=_SpaceRoutes(build, spaces)))


#: Where somebody reaches a meeting of somebody else's: /ui/api/shared/{space}/{id}, followed by
#: what follows /ui/api/sessions/{id} on its owner's routes.
SHARED_PREFIX = "/ui/api/shared/"
#: What may be done there, and by whom: READ by anybody it is shared with and by an admin, EDIT by
#: an editor (and its owner), MANAGE (deleting it, its sharing) by its owner and the server's
#: admins, and OWN by its owner alone: what would match the meeting's voices against the owner's
#: voice library, or have their pictures seen to by it (sharing.py): transcribing it again (which
#: tells the voices apart and matches them after), telling them apart, reading its screen, saying
#: who said a line, taking or turning down a suggestion. RERUN is what of that a member of a team
#: may do in the team's meetings too (transcribing them again, telling their voices apart, reading
#: their screen), which runs in the team's library against its own voice library, nobody's, and
#: cancelling a job of one (which would else hold up its being moved). Each
#: is a method and the rest of the path, which a regular expression matches whole; a HEAD counts
#: as a GET. Nothing else is reached there, whoever asks: what isn't in this list, a new route of
#: the session's among it, stays its owner's.
READ, EDIT, MANAGE, OWN, RERUN = "read", "edit", "manage", "own", "rerun"
SHARED_ROUTES: tuple[tuple[str, re.Pattern, str], ...] = tuple((method, re.compile(rest), need) for method, rest, need in (
    ("GET", r"", READ),
    ("GET", r"/screen/[^/]+/frame", READ),
    ("GET", r"/slides/[^/]+/[^/]+", READ),
    ("GET", r"/photo/[^/]+", READ),
    ("GET", r"/audio/[^/]+", READ),
    ("GET", r"/export\.[^/]+", READ),
    ("GET", r"/search", READ),
    ("PATCH", r"", EDIT),
    ("PATCH", r"/recordings/[^/]+/transcript/[^/]+", EDIT),
    ("PUT", r"/voices/[^/]+", EDIT),
    ("DELETE", r"/voices/[^/]+", EDIT),
    ("PUT", r"/recap/actions/[^/]+", EDIT),
    ("POST", r"/recap", EDIT),
    ("POST", r"/slides", EDIT),
    ("DELETE", r"", MANAGE),
    ("GET", r"/sharing", MANAGE),
    ("PUT", r"/sharing", MANAGE),
    ("PUT", r"/recordings/[^/]+/speakers", OWN),
    ("POST", r"/voices/[^/]+/suggestion", OWN),
    ("POST", r"/transcribe", RERUN),
    ("POST", r"/speakers", RERUN),
    ("POST", r"/who", RERUN),
    ("DELETE", r"/jobs/[^/]+", RERUN),
))


def shared_need(method: str, rest: str) -> str | None:
    """What a request to a shared meeting needs to be let through (SHARED_ROUTES): READ, EDIT,
    MANAGE, OWN or RERUN; None where it is no route of a shared meeting."""
    method = "GET" if method == "HEAD" else method
    return next((need for m, pattern, need in SHARED_ROUTES if m == method and pattern.fullmatch(rest)), None)


class _EveryPath(Mount):
    """Every path but the probes', which are answered as they would be without it (a HEAD is a
    405, say): what the server's own routes don't answer goes to a space's."""

    def matches(self, scope):
        if scope.get("type") == "http" and scope.get("path") in ("/healthz", "/readyz"):
            return Match.NONE, {}
        return super().matches(scope)


class _SpaceRoutes:
    """Hands each request on to the routes of the space the guard found for it (``build``
    makes a space's the first time they are needed), and one about a meeting of somebody else's
    (under SHARED_PREFIX) to its owner's routes, if it may go there at all (``shared``)."""

    def __init__(self, build, spaces: Spaces | None = None):
        self.build, self.spaces = build, spaces
        self._apis: dict[str, FastAPI] = {}
        self._lock = threading.Lock()

    def api(self, space: Space) -> FastAPI:
        """A space's routes, made the first time they are needed."""
        api = self._apis.get(space.key)
        if api is None:
            with self._lock:
                api = self._apis.get(space.key)
                if api is None:
                    api = self._apis[space.key] = self.build(space, self.api)
        return api

    async def __call__(self, scope, receive, send) -> None:
        state = scope.get("state") or {}
        space = state.get("space")
        if space is None:  # only the probes have none, and they are answered before this
            await error(404, "not found")(scope, receive, send)
            return
        if scope.get("type") == "http" and self.spaces is not None and scope.get("path", "").startswith(SHARED_PREFIX):
            await self.shared(scope, receive, send, state)
            return
        await self.api(space)(scope, receive, send)

    async def shared(self, scope, receive, send, state: dict) -> None:
        """A request about a meeting of somebody else's, ``SHARED_PREFIX{space}/{id}{rest}``. A
        meeting that isn't shared with the asker, or isn't there, or is in no space, is answered
        alike, whatever is asked of it. What may be done with one that is is in SHARED_ROUTES:
        a route of it the asker's role doesn't reach is refused (403), and anything else isn't
        there (404). What passes goes to its owner's routes as ``/ui/api/sessions/{id}{rest}``,
        with ``state.shared`` saying what the asker may do (sharing.Access; not for the owner, who
        is answered as on their own routes). An admin's opening of one neither theirs nor shared
        with them is written down for its owner first (Spaces.admin_opened); where it can't be,
        the admin is refused (503), and the meeting is answered as gone where it has gone."""
        own, identity = state["space"], state.get("identity")
        parts = scope["path"][len(SHARED_PREFIX):].split("/", 2)
        if len(parts) < 2 or not parts[1]:
            await error(404, "not found")(scope, receive, send)
            return
        key, sid, rest = parts[0], parts[1], "/" + parts[2] if len(parts) > 2 else ""
        if not SESSION_ID.fullmatch(sid):
            await error(400, "invalid session id")(scope, receive, send)
            return
        found = await run_in_threadpool(self.spaces.access_to, identity, own.key, key, sid) if identity is not None else None
        if found is None:
            await error(404, f"unknown session {sid}")(scope, receive, send)
            return
        there, _, view = found
        need = shared_need(scope["method"], rest)
        if need is None:
            await error(404, "not found")(scope, receive, send)
            return
        if need in (EDIT, OWN, RERUN) and not view.edit:
            why = ("an admin may open a meeting that isn't theirs, not change what is in it" if view.role == sharing.ADMIN
                   else "this meeting is shared with you to read, not to change")
            await error(403, why)(scope, receive, send)
            return
        if need == OWN and view.role != sharing.OWNER or need == RERUN and view.role not in (sharing.OWNER, sharing.MEMBER):
            why = ("only the meeting's owner can cancel its jobs" if rest.startswith("/jobs/")
                   else "only the meeting's owner can do that: it uses their voice library")
            await error(403, why)(scope, receive, send)
            return
        if need == MANAGE and not view.manage:
            why = ("only the team's owners and the server's admins can do that" if view.team is not None
                   else "only the meeting's owner and the server's admins can do that")
            await error(403, why)(scope, receive, send)
            return
        if view.role == sharing.ADMIN:
            try:
                await run_in_threadpool(self.spaces.admin_opened, there, sid, identity)
            except NotFound:
                await error(404, f"unknown session {sid}")(scope, receive, send)
                return
            except Exception:  # noqa: BLE001 - logged where it failed (Spaces.admin_opened)
                await error(503, "your opening of it couldn't be written down for its owner, so it isn't opened: try again")(scope, receive, send)
                return
        if need != READ and there.team is not None:
            # Whatever anybody does with a team's meeting through the team ends its adder's voice
            # library's naming it, which is for the first jobs of their adding it alone.
            await run_in_threadpool(there.app.settle_names, sid)
        inner = f"/ui/api/sessions/{sid}{rest}"
        handed = {**state, "space": there}
        if view.role != sharing.OWNER:
            handed["shared"] = view
        await self.api(there)({**scope, "path": inner, "raw_path": quote(inner).encode(), "state": handed}, receive, send)


class _OnlyItsOwner:
    """In front of a space's routes: lets through only what the signed-in server's guard has
    found to be for this space and from somebody. Reached in any other way (wired up wrongly,
    say), they answer as the guard does to a request with no token, and nobody is taken for the
    space's owner."""

    def __init__(self, app, space: Space):
        self.app, self.space = app, space

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] in ("http", "websocket"):
            state = scope.get("state") or {}
            if state.get("space") is not self.space or state.get("identity") is None:
                await error(401, "sign in first", {"WWW-Authenticate": "Bearer"})(scope, receive, send)
                return
        await self.app(scope, receive, send)


class _HidePaths:
    """In front of a space's routes: what they answer in JSON names none of ``roots`` (the folders
    the server keeps the space's sessions and settings in, and its own), each put as "…", so that
    the words of an error or of a job that failed say where in a session's folder, say, and not
    where the server keeps it. On a server people sign in to, nobody is told where their meetings
    are kept, so that nobody can go and find them there; the routes themselves give no folder
    there (``shows_folders``), and this is for words that would. A root is put as it is written
    and as it resolves, longest first: a space's folder is in the server's."""

    def __init__(self, app, roots):
        self.app = app
        found = {str(p) for root in roots if root for p in (Path(root), Path(root).resolve())}
        self.roots = [r.encode() for r in sorted(found, key=len, reverse=True) if len(r) > 1]

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or not self.roots:
            await self.app(scope, receive, send)
            return
        start: dict | None = None
        parts: list[bytes] = []

        async def sending(message) -> None:
            nonlocal start
            if message["type"] == "http.response.start":
                kind = next((v for k, v in message.get("headers", []) if k.lower() == b"content-type"), b"")
                if kind.split(b";")[0].strip() == b"application/json":
                    start = message  # (held until its body is all here)
                    return
            elif message["type"] == "http.response.body" and start is not None:
                parts.append(message.get("body", b""))
                if message.get("more_body"):
                    return
                body = b"".join(parts)
                for root in self.roots:
                    body = body.replace(root, "…".encode())
                headers = [(k, v) for k, v in start.get("headers", []) if k.lower() != b"content-length"]
                await send({**start, "headers": [*headers, (b"content-length", str(len(body)).encode())]})
                await send({"type": "http.response.body", "body": body})
                return
            await send(message)

        await self.app(scope, receive, sending)


class _Fresh(StaticFiles):
    """The web UI's files, which a browser is to check with the server each time it uses them
    (it is told "not modified" unless they have changed). Left to guess, a browser may go on
    using yesterday's script with today's page after an upgrade, and the page comes out broken."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers.setdefault("Cache-Control", "no-cache")
        return response


def _import_zip(lib, archive: Path, dest: Path, shares: list[dict] | None = None, team: dict | None = None) -> dict:
    """Unpacks only what a session needs (session.json, notes.md, audio, photos, sidecar, and
    the pictures of its slides in their folder), safely, and imports it; the sessions that adds
    are shared as ``shares`` say, and in a team's library have ``team`` for who added them
    (Library.import_tree). ``lib`` is the library, or what gives it once the zip has been found
    to have something to import (a team's, which a refused zip doesn't make)."""
    allowed = {"session.json", "notes.md", "audiocool-desktop.json"}
    try:
        zf = zipfile.ZipFile(archive)
    except zipfile.BadZipFile as e:
        raise BadInput("that isn't a zip file") from e
    count = 0
    with zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            parts = [p for p in info.filename.replace("\\", "/").split("/") if p not in ("", ".")]
            if not parts or any(p == ".." or p.startswith(".") for p in parts) or len(parts) > 6:
                continue
            name = parts[-1]
            slide = len(parts) >= 2 and parts[-2] == SLIDES_DIR and SLIDE_NAME.fullmatch(name)
            if name not in allowed and not AUDIO_NAME.fullmatch(name) and not PHOTO_NAME.fullmatch(name) and not slide:
                continue
            target = dest.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out, WRITE_BLOCK)
            count += 1
    if count == 0:
        raise BadInput("no AudioCool sessions in that zip (looking for folders with session.json)")
    return (lib() if callable(lib) else lib).import_tree(dest, max_depth=6, shares=shares, team=team)
