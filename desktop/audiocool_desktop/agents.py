"""Agents (MCP): the library of sessions as tools an AI agent can use, over the Model Context
Protocol (https://modelcontextprotocol.io), at ``/mcp`` on the same port as the rest.

The transport is MCP's Streamable HTTP, in its simplest form: a client POSTs one JSON-RPC 2.0
message (or a list of them) and gets one JSON answer; the server offers no event stream, so GET
is refused, and it keeps no session. Methods: ``initialize``, ``ping``, ``tools/list`` and
``tools/call``; notifications are taken and answered 202. A request carries the agent token
(``Authorization: Bearer ...``), which Settings makes, shows and takes back: without one the
endpoint isn't there (server.py checks it, and the request's Origin, before anything here).

The tools read the library: the meetings (sessions) with their speakers, summaries, topics,
decisions, action items and open questions; transcripts with who said each line and when; the
search; the action items of many meetings at once; the people of the voice library; the jobs.
And they do what the session page does that loses nothing: name a speaker (and remember the
voice), rename a meeting, have a summary written, a transcription made, or voices told apart.
Nothing here deletes.

An agent connected here reads what it asks for, and an agent that runs a cloud model sends
that to its provider: letting one in is the choice of whoever makes the token.

On a server people sign in to, an agent works for the person whose token it has. Beside their
own meetings it reads those that others share with them (sharing.py), whose ids are the owner's
space and the meeting's (``<space>/<id>``) and which say whose they are (``shared``); it changes
none of those, whatever the share lets the person do on the meeting's page. How much each speaker
spoke (``get_meeting``'s ``shareOfSpeaking``, ``spoke`` and ``words``) it is told only where its
person is one of the server's admins (server.sees_figures), as the session page shows it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

from . import __version__, recap
from . import sessionfmt as fmt
from .library import NotFound
from .people import MIN_SECONDS, NotKnown
from .sharing import SharedEntry

#: The protocol's versions this speaks, newest first; a client asking for another gets the newest.
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_NAME = "audiocool"
INSTRUCTIONS = (
    "AudioCool Desktop: recorded meetings (sessions), transcribed on this server, with who spoke "
    "each line, a summary, topics, decisions, action items with their owners, and open questions. "
    "Start with list_meetings or search; get_meeting gives a meeting's speakers and summary, and "
    "get_transcript its words, in pages. Names come from people, a meeting's screen or the voice "
    "library and can be wrong; a summary is a model's reading, so check an action item against its "
    "quote before relying on it. Whether an action item is done is a person's word: it is done "
    "where somebody marked it so (mark_action_item), and the meetings themselves don't say."
)

#: What each kind of job does, as the Jobs page says it.
JOB_STEPS = {"transcribe": "Transcribing", "screen": "Reading the screen", "voices": "Matching voices",
             "speakers": "Telling voices apart", "recap": "Writing the summary", "slides": "Finding the slides"}


class BadCall(Exception):
    """A call that can't be made as asked: its arguments, or the state of the library. The agent
    is told why, as the tool's result."""


class UnknownTool(Exception):
    """A tool that isn't one of these: a protocol error, not a tool's."""


@dataclass
class Hooks:
    """What the tools take from the server, so that they do what its pages do."""

    detail: Callable[[Any], dict]  # a session as its page has it (server.ui_detail)
    search: Callable[[str, int], dict]  # search.search_entries over the library (and the meetings shared with its owner)
    name_voice: Callable[[str, int, str, bool], str]  # what naming a voice on the page does; the name it got
    transcribe: Callable[[Any, str | None], list[dict]]  # the Transcribe button: the jobs queued
    tell_voices_apart: Callable[[Any], list[dict]]  # the "Tell the voices apart" button: the jobs queued
    # The meetings of others shared with the owner (sharing.SharedEntry), and one of them by its id here.
    shared: Callable[[], list] = lambda: []
    shared_meeting: Callable[[str], Any] = lambda meeting: None


@dataclass
class Tool:
    name: str
    title: str
    description: str
    properties: dict
    run: Callable[[dict, str], Any]
    required: list[str] = field(default_factory=list)
    read_only: bool = True

    def listed(self) -> dict:
        return {"name": self.name, "title": self.title, "description": self.description,
                "inputSchema": {"type": "object", "properties": self.properties, "required": self.required, "additionalProperties": False},
                "annotations": {"title": self.title, "readOnlyHint": self.read_only, "destructiveHint": False,
                                "idempotentHint": self.read_only, "openWorldHint": False}}


# -- what goes in and out -------------------------------------------------------------------------

def when(ms: Any) -> str | None:
    """A moment as people read it: "2026-12-08 14:59 EST", in this server's time zone, which it
    names (a server's clock is often on UTC while its people are not)."""
    return datetime.fromtimestamp(ms / 1000).astimezone().strftime("%Y-%m-%d %H:%M %Z") if isinstance(ms, (int, float)) and ms > 0 else None


def length(ms: Any) -> str:
    """'45 s', '12 min', '1 h 05 min'."""
    t = round((ms or 0) / 1000)
    if t < 60:
        return f"{t} s"
    if t < 3600:
        return f"{round(t / 60)} min"
    return f"{t // 3600} h {(t % 3600) // 60:02d} min"


_CLOCK = re.compile(r"^(?:(\d+):)?(\d{1,3}):(\d{2})(?:\.\d+)?$")


def moment(value: Any, what: str) -> int | None:
    """A moment in a recording, from "12:34", "1:02:03" or seconds; None when not given."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise BadCall(f"{what} is a moment: \"12:34\", \"1:02:03\" or a number of seconds")
    if isinstance(value, (int, float)):
        return max(0, int(value * 1000))
    m = _CLOCK.match(str(value).strip())
    if m:
        return (int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))) * 1000
    try:
        return max(0, int(float(str(value).strip()) * 1000))
    except ValueError:
        raise BadCall(f"{what} is a moment: \"12:34\", \"1:02:03\" or a number of seconds, not {value!r}") from None


def day(value: Any, what: str, end: bool = False) -> int | None:
    """The start (or, ``end``, the end) of a day or a moment given as "2026-12-08" or
    "2026-12-08 14:00", in this server's time zone, as ms; None when not given."""
    if value is None or value == "":
        return None
    text = str(value).strip().replace("T", " ")
    for form, whole_day in (("%Y-%m-%d", True), ("%Y-%m-%d %H:%M", False), ("%Y-%m-%d %H:%M:%S", False)):
        try:
            at = datetime.strptime(text, form)
        except ValueError:
            continue
        ms = at.timestamp() * 1000
        return int(ms + (86_400_000 - 1 if end and whole_day else 0))
    raise BadCall(f"{what} is a day such as \"2026-12-08\" (or \"2026-12-08 14:00\"), not {value!r}")


def text_arg(args: dict, key: str, required: bool = False, longest: int = 500) -> str:
    value = args.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise BadCall(f"{key} is needed")
        return ""
    if not isinstance(value, str):
        raise BadCall(f"{key} is text")
    return value.strip()[:longest]


def number_arg(args: dict, key: str, default: int, least: int, most: int) -> int:
    value = args.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BadCall(f"{key} is a number")
    return max(least, min(most, int(value)))


def bool_arg(args: dict, key: str) -> bool:
    value = args.get(key, False)
    if not isinstance(value, bool):
        raise BadCall(f"{key} is true or false")
    return value


def plain_action(a: dict) -> dict:
    """An action item of a recap as an agent gets it: with the id it is marked as done by, and
    whether (and when) somebody has."""
    due = a.get("due")
    return {"id": a["id"], "task": a["task"], "owners": [o["name"] for o in a["owners"]],
            "due": (due["said"] + (f" ({due['date']})" if due.get("date") else "")) if due else None,
            "time": a.get("time"), "quote": a.get("quote") or None,
            "status": "checked against the transcript" if a["status"] == recap.CHECKED else "possible: the transcript doesn't bear it out",
            "how": {"committed": "the owner said they would", "assigned": "somebody else asked the owner", "implied": "implied"}.get(a.get("how"), a.get("how")),
            "done": bool(a.get("done")), **({"markedDone": when(a["done"])} if a.get("done") else {}),
            **({"note": a["note"]} if a.get("note") else {})}


# -- the tools ------------------------------------------------------------------------------------

class Agents:
    """The tools, and the JSON-RPC messages that use them."""

    def __init__(self, app: Any, hooks: Hooks):
        self.app = app
        self.lib = app.library
        self.hooks = hooks
        meeting = {"meeting": {"type": "string", "description": "The meeting's id, as list_meetings or search gives it."}}
        since_until = {"since": {"type": "string", "description": "Only meetings on or after this day: \"2026-12-01\" (the server's time zone, which dates name)."},
                       "until": {"type": "string", "description": "Only meetings on or before this day: \"2026-12-08\"."}}
        self.tools = [
            Tool("list_meetings", "List meetings",
                 "The meetings in the library, newest first: each one's id, title, date, length, who was in it, the start of its "
                 "summary and how many action items it has. Narrow it down by words in the title, summary or names, by a person, "
                 "or by dates.",
                 {"query": {"type": "string", "description": "Words that must all be in the title, the summary or the names of the people."},
                  "person": {"type": "string", "description": "Only meetings with somebody of this name (part of it will do)."},
                  **since_until, "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 20}},
                 self.list_meetings),
            Tool("get_meeting", "Get a meeting",
                 "One meeting: its title, date and length, its speakers (the name each voice goes by, where the name came from, "
                 "and how much each spoke, which a server people sign in to tells its admins' agents alone), and its summary with "
                 "topics, decisions, open questions and action items (each with "
                 "its owners, when it is due, the moment it was said and the words it rests on), its notes, and the web page's "
                 "address. The words themselves: get_transcript.",
                 meeting, self.get_meeting, required=["meeting"]),
            Tool("get_transcript", "Read a transcript",
                 "What was said in a meeting, a line for each speaker's turn: \"[12:34] Name: words\". Long meetings come in "
                 "pages: the answer says where the next one starts. Narrow it to a stretch of time or one speaker.",
                 {**meeting, "start": {"type": "string", "description": "From this moment: \"12:34\", \"1:02:03\" or seconds. Default: the start."},
                  "end": {"type": "string", "description": "Up to this moment. Default: the end."},
                  "speaker": {"type": "string", "description": "Only the turns of a speaker of this name (part of it will do)."},
                  "recording": {"type": "integer", "minimum": 1, "description": "A meeting of several recordings: only this one (1, 2, ...)."},
                  "max_lines": {"type": "integer", "minimum": 1, "maximum": 3000, "default": 600, "description": "Most transcript lines in one answer."}},
                 self.get_transcript, required=["meeting"]),
            Tool("search", "Search",
                 "Search every meeting's transcript, notes, titles and the words on the slides shown in it: every word must be "
                 "there, in any case and with or without accents. Each hit has its meeting, its kind (\"speech\", \"note\", "
                 "\"photo\", \"slide\", \"title\"), the moment, who spoke (for words that were said) and the text.",
                 {"query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 300, "default": 30}},
                 self.search, required=["query"]),
            Tool("list_action_items", "List action items",
                 "The action items of many meetings at once, newest meeting first: each with its meeting, id, task, owners, due "
                 "date, moment and quote, and whether somebody marked it as done. For one person's items give owner; \"nobody\" "
                 "lists what was needed and nobody took on; done false lists what is still to do. Items the transcript doesn't "
                 "bear out are left out unless include_possible is true.",
                 {"owner": {"type": "string", "description": "A person's name (part of it will do), or \"nobody\"."},
                  "done": {"type": "boolean", "description": "true: only those marked as done; false: only those that aren't. Left out: both."},
                  **since_until, "include_possible": {"type": "boolean", "default": False},
                  "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 100}},
                 self.list_action_items),
            Tool("list_people", "List people",
                 "The people of the voice library (whose voices are recognized in new meetings), and every name the meetings' "
                 "speakers go by, with how many meetings each is in.",
                 {}, self.list_people),
            Tool("list_jobs", "List jobs",
                 "What the server is doing or has done: transcriptions and what follows them, for each meeting, with their "
                 "progress, errors and times.",
                 {"limit": {"type": "integer", "minimum": 1, "maximum": 300, "default": 30}}, self.list_jobs),
            Tool("name_speaker", "Name a speaker",
                 "Give a meeting's speaker a name, as naming them on the meeting's page does: every line of theirs, and the "
                 "action items they own, follow. With remember true their voice goes into the voice library: with 30 s of "
                 "them speaking alone it is a voiceprint, and they are recognized in other meetings from then on; with 5 s "
                 "or more it is kept as a sample, and they are recognized once their samples add up to 30 s. The answer "
                 "says which (keptAs) and whether they are recognized now.",
                 {**meeting, "speaker": {"type": ["string", "integer"], "description": "The speaker as get_meeting gives them: the voice number, "
                                                                                       "or the name they go by now (\"Speaker 2\")."},
                  "name": {"type": "string"}, "remember": {"type": "boolean", "default": False}},
                 self.name_speaker, required=["meeting", "speaker", "name"], read_only=False),
            Tool("rename_meeting", "Rename a meeting", "Give a meeting another title.",
                 {**meeting, "title": {"type": "string"}}, self.rename_meeting, required=["meeting", "title"], read_only=False),
            Tool("mark_action_item", "Mark an action item as done",
                 "Mark an action item of a meeting as done, or (done false) as not done after all, as ticking it on the meeting's "
                 "Actions tab does. It is kept with the item, and stays when the summary is written again.",
                 {**meeting, "item": {"type": "string", "description": "The action item's id, as get_meeting and list_action_items give it."},
                  "done": {"type": "boolean", "default": True}},
                 self.mark_action_item, required=["meeting", "item"], read_only=False),
            Tool("summarize", "Write the summary",
                 "Have the summary model write a meeting's summary, topics, decisions, action items and open questions (again, "
                 "if it has them). It is a job: it waits for the meeting's other jobs and takes a minute or so; get_meeting has "
                 "the summary when it is done.",
                 meeting, self.summarize, required=["meeting"], read_only=False),
            Tool("transcribe", "Transcribe",
                 "Transcribe a meeting's recordings again, with the server's default speech model or another (list_jobs and "
                 "get_meeting show how it goes). The names given to its voices stay with them.",
                 {**meeting, "model": {"type": "string", "description": "A speech model's id; default: the server's default."}},
                 self.transcribe, required=["meeting"], read_only=False),
            Tool("tell_voices_apart", "Tell the voices apart",
                 "Have the model that tells voices apart find who speaks when in a meeting's recordings (again), and give the "
                 "transcript's lines to the voices it hears.",
                 meeting, self.tell_voices_apart, required=["meeting"], read_only=False),
        ]
        self.by_name = {t.name: t for t in self.tools}

    # -- JSON-RPC --------------------------------------------------------------------------------

    def handle(self, message: Any, base_url: str = "") -> dict | None:
        """The answer to one JSON-RPC message; None for a notification (which has no answer)."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            return _error(message.get("id") if isinstance(message, dict) else None, -32600, "not a JSON-RPC 2.0 request")
        if "id" not in message:
            return None  # notifications/initialized, notifications/cancelled, ...: nothing to say
        mid, method, params = message["id"], message["method"], message.get("params") or {}
        if not isinstance(params, dict):
            return _error(mid, -32602, "params is an object")
        if method == "initialize":
            asked = params.get("protocolVersion")
            result: dict = {"protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                            "capabilities": {"tools": {"listChanged": False}},
                            "serverInfo": {"name": SERVER_NAME, "title": "AudioCool Desktop", "version": __version__},
                            "instructions": INSTRUCTIONS}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": [t.listed() for t in self.tools]}
        elif method == "tools/call":
            try:
                result = self.call(params.get("name"), params.get("arguments") or {}, base_url)
            except UnknownTool as e:
                return _error(mid, -32602, str(e))
        else:
            return _error(mid, -32601, f"no such method: {method}")
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def call(self, name: Any, args: Any, base_url: str = "") -> dict:
        """A tool's result: what it found or did, as text and as data, or why it couldn't."""
        tool = self.by_name.get(name) if isinstance(name, str) else None
        if tool is None:
            raise UnknownTool(f"no such tool: {name!r}")
        if not isinstance(args, dict):
            return _failed("arguments is an object")
        unknown = sorted(set(args) - set(tool.properties))
        if unknown:
            return _failed(f"{tool.name} takes no {', '.join(unknown)}")
        try:
            found = tool.run(args, base_url)
        except BadCall as e:
            return _failed(str(e))
        except (fmt.BadInput, NotFound, NotKnown) as e:  # the library's own refusals carry their reason
            return _failed(str(e.args[0]) if e.args else type(e).__name__)
        if isinstance(found, str):
            return {"content": [{"type": "text", "text": found}], "isError": False}
        return {"content": [{"type": "text", "text": json.dumps(found, ensure_ascii=False, indent=1)}], "structuredContent": found, "isError": False}

    # -- reading ---------------------------------------------------------------------------------

    def find(self, meeting: str) -> Any:
        """A meeting by the id the tools give it: the library's, or one shared with the owner
        (``<space>/<id>``: a SharedEntry). None where there is none."""
        return self.hooks.shared_meeting(meeting) if "/" in meeting else self.lib.get(meeting)

    def entry(self, args: dict, write: bool = False) -> Any:
        """The meeting a call names. ``write``: the call changes it, which no meeting shared with
        the owner is changed by."""
        sid = text_arg(args, "meeting", required=True, longest=128)
        entry = self.find(sid)
        if entry is None:
            raise BadCall(f"no meeting {sid!r}: list_meetings or search give the ids")
        if write and isinstance(entry, SharedEntry):
            raise BadCall(f"{entry.owner_name or 'somebody else'}'s meeting {sid!r} is shared with you to read: "
                          "an agent changes nothing in a meeting shared with its owner")
        return entry

    def entries(self, since: int | None = None, until: int | None = None) -> list:
        found = sorted([*self.lib.entries(), *self.hooks.shared()], key=lambda e: e.session.get("createdAt", 0), reverse=True)
        return [e for e in found if (since is None or e.session.get("createdAt", 0) >= since) and (until is None or e.session.get("createdAt", 0) <= until)]

    @staticmethod
    def page(base_url: str, entry: Any) -> str | None:
        if not base_url:
            return None
        return f"{base_url}/#/shared/{entry.id}" if isinstance(entry, SharedEntry) else f"{base_url}/#/session/{entry.id}"

    @staticmethod
    def whose(entry: Any) -> dict:
        """For a meeting shared with the owner: ``{"shared": {"owner": whose it is, "role"}}``."""
        return {"shared": {"owner": entry.owner_name, "role": entry.access.role}} if isinstance(entry, SharedEntry) else {}

    @staticmethod
    def recap_of(entry: Any) -> dict | None:
        kept = recap.clean(entry.sidecar.get("recap"))
        return recap.shown(entry.session, kept) if kept is not None else None

    def list_meetings(self, args: dict, base_url: str) -> dict:
        query = text_arg(args, "query").casefold().split()
        person = text_arg(args, "person").casefold()
        limit = number_arg(args, "limit", 20, 1, 200)
        found, more = [], False
        for entry in self.entries(day(args.get("since"), "since"), day(args.get("until"), "until", end=True)):
            s = entry.session
            names = entry.participants()["names"]
            if person and not any(person in n.casefold() for n in names):
                continue
            shown = self.recap_of(entry)
            summary = (shown or {}).get("text") or ((s.get("summary") or {}).get("text") if isinstance(s.get("summary"), dict) else None) or ""
            if query and not all(word in " ".join([s.get("title", ""), summary, *names]).casefold() for word in query):
                continue
            if len(found) >= limit:
                more = True
                break
            recs = s.get("recordings", [])
            found.append({"id": entry.id, "title": s.get("title", ""), "date": when(s.get("createdAt")),
                          "length": length(sum(entry.audio_duration_ms(r) for r in recs)), "people": names,
                          "summary": (summary[:280] + "…") if len(summary) > 280 else summary or None,
                          "actionItems": len((shown or {}).get("actions", [])), "transcribed": any(r.get("transcript") for r in recs),
                          "url": self.page(base_url, entry), **self.whose(entry)})
        return {"meetings": found, "more": more}

    def get_meeting(self, args: dict, base_url: str) -> dict:
        entry = self.entry(args)
        d = entry.detail() if isinstance(entry, SharedEntry) else self.hooks.detail(entry)
        s = d["session"]
        people = {}
        for row in (d.get("statistics") or {}).get("rows", []):
            for p in (row.get("people") if row.get("kind") == "room" else [row] if row.get("kind") == "person" else []):
                for voice in p.get("voices", []):
                    people[voice] = p
        speakers = []
        for v, name in d["voiceNames"].items():
            w = d["who"]["voices"].get(v, {})
            p = people.get(int(v))
            # How much each spoke, where the meeting's answer has it: signed in, an admin's agent's alone (server.sees_figures).
            spoke = {"shareOfSpeaking": f"{round(p['share'] * 100)}%" if p else None, "spoke": length(p["speechMs"]) if p else None,
                     "words": p.get("words") if p else None} if "statistics" in d else {}
            speakers.append({"voice": int(v), "name": name, "named": bool(w.get("name")),
                             "nameFrom": {"you": "a person", "phone": "the phone", "voiceprint": "the voice library", "screen": "the meeting's screen",
                                          "voiceprint+screen": "the voice library and the screen"}.get(w.get("source"), w.get("source")) if w.get("name") else None,
                             "suggested": [c["name"] for c in w.get("suggestions", [])] or None, **spoke})
        rc = d["recap"]
        summary = None
        if rc.get("text"):
            point = lambda x: {"time": x.get("time"), "text": x["text"]}  # noqa: E731
            summary = {"title": rc.get("title"), "text": rc["text"], "topics": [point(x) for x in rc["topics"]],
                       "decisions": [point(x) for x in rc["decisions"]], "openQuestions": [point(x) for x in rc["questions"]],
                       "actionItems": [plain_action(a) for a in rc["actions"]], "writtenBy": rc.get("modelName"), "writtenAt": when(rc.get("at")),
                       **({"outOfDate": "written before the transcript or its speakers last changed"} if rc.get("stale") else {})}
        elif isinstance(s.get("summary"), dict) and s["summary"].get("text"):
            summary = {"text": s["summary"]["text"], "keyPoints": s["summary"].get("keyPoints"), "actionItems": s["summary"].get("actionItems"), "writtenBy": "the phone"}
        recs = d["summary"]["recordings"]
        return {"id": entry.id, "title": s.get("title", ""), "date": when(s.get("createdAt")), "length": length(d["summary"]["durationMs"]),
                "url": self.page(base_url, entry), **self.whose(entry), "speakers": speakers, "summary": summary,
                "summaryCanBeWritten": rc.get("possible", False), **({"whyNoSummary": rc["why"]} if not rc.get("text") and rc.get("why") else {}),
                "notes": [{"time": fmt.note_label(s, n), "text": n.get("text", "")} for n in s.get("notes", []) if n.get("text")],
                "recordings": [{"number": i + 1, "id": r["id"], "length": length(r["durationMs"]), "transcribedBy": r.get("modelName"),
                                "lines": len(next((x.get("transcript") or [] for x in s.get("recordings", []) if x["id"] == r["id"]), []))}
                               for i, r in enumerate(recs)],
                "jobsAtWork": [{"step": JOB_STEPS.get(j.get("kind"), j.get("kind")), "status": j["status"], "progress": f"{round(j['progress'] * 100)}%"}
                               for j in d["jobs"] if j["status"] in ("queued", "running")]}

    def get_transcript(self, args: dict, base_url: str) -> str:
        entry = self.entry(args)
        s = entry.session
        start, end = moment(args.get("start"), "start") or 0, moment(args.get("end"), "end")
        speaker = text_arg(args, "speaker").casefold()
        most = number_arg(args, "max_lines", 600, 1, 3000)
        which = args.get("recording")
        recs = s.get("recordings", [])
        if which is not None:
            if isinstance(which, bool) or not isinstance(which, int) or not 1 <= which <= len(recs):
                raise BadCall(f"recording is a number from 1 to {len(recs)}")
            recs = [recs[which - 1]]
        names = fmt.voice_names(s)
        out: list[str] = []
        count, next_at = 0, None
        for rec in recs:
            lines = rec.get("transcript") or []
            voices = fmt.line_voices(rec) or [None] * len(lines)
            turn = None  # (voice, the index into out) of the turn being written
            for i, seg in enumerate(lines):
                if seg["s"] < start or (end is not None and seg["s"] > end):
                    continue
                voice = voices[i] if i < len(voices) else None
                who = names.get(voice) if voice is not None else None
                if speaker and (who is None or speaker not in who.casefold()):
                    turn = None
                    continue
                if count >= most:
                    next_at = fmt.time_label(s, rec["id"], seg["s"])
                    break
                count += 1
                if turn is not None and turn[0] == voice:
                    out[turn[1]] += " " + seg["t"]
                else:
                    out.append(f"[{fmt.time_label(s, rec['id'], seg['s'])}] {who or 'Unknown'}: {seg['t']}")
                    turn = (voice, len(out) - 1)
            if next_at:
                break
        if not out:
            return "Nothing was said there." if any(r.get("transcript") for r in recs) else "This meeting has no transcript yet."
        head = f"{s.get('title', '')} ({when(s.get('createdAt'))}): {count} lines"
        tail = f"\n… more from {next_at}: ask again with start=\"{next_at.split(' ')[-1]}\"" + (" and the same recording" if len(s.get("recordings", [])) > 1 else "") if next_at else ""
        return head + "\n\n" + "\n".join(out) + tail

    def search(self, args: dict, base_url: str) -> dict:
        query = text_arg(args, "query", required=True)
        res = self.hooks.search(query, number_arg(args, "limit", 30, 1, 300))
        voices_of: dict[str, Any] = {}
        # A hit in a meeting shared with the owner says so, as list_meetings does.
        theirs = {e.id: e for e in self.hooks.shared()} if any("/" in h["sessionId"] for h in res["hits"]) else {}
        hits = []
        for h in res["hits"]:
            who = None
            if h["kind"] == "speech" and h.get("line") is not None:
                if h["sessionId"] not in voices_of:
                    e = self.find(h["sessionId"])
                    voices_of[h["sessionId"]] = (e, fmt.voice_names(e.session)) if e else None
                found = voices_of[h["sessionId"]]
                rec = found and next((r for r in found[0].session.get("recordings", []) if r["id"] == h.get("recId")), None)
                if rec:
                    voices = fmt.line_voices(rec) or []
                    voice = voices[h["line"]] if h["line"] < len(voices) else None
                    who = found[1].get(voice) if voice is not None else None
            hits.append({"meeting": h["sessionId"], "title": h["sessionTitle"], "date": when(h["sessionCreatedAt"]), "kind": h["kind"],
                         "time": h.get("label"), **({"speaker": who} if who else {}), "text": h["text"][:500],
                         **(self.whose(theirs[h["sessionId"]]) if h["sessionId"] in theirs else {})})
        return {"query": query, "hits": hits, "total": res["total"], "more": res["truncated"]}

    def list_action_items(self, args: dict, base_url: str) -> dict:
        owner = text_arg(args, "owner").casefold()
        done = args.get("done")
        if done is not None and not isinstance(done, bool):
            raise BadCall("done is true or false")
        possible = bool_arg(args, "include_possible")
        limit = number_arg(args, "limit", 100, 1, 500)
        items, more = [], False
        for entry in self.entries(day(args.get("since"), "since"), day(args.get("until"), "until", end=True)):
            shown = self.recap_of(entry)
            for a in (shown or {}).get("actions", []):
                if a["status"] != recap.CHECKED and not possible or done is not None and done != bool(a.get("done")):
                    continue
                names = [o["name"] for o in a["owners"]]
                if owner == "nobody" and names or owner and owner != "nobody" and not any(owner in n.casefold() for n in names):
                    continue
                if len(items) >= limit:
                    more = True
                    break
                items.append({"meeting": entry.id, "meetingTitle": entry.session.get("title", ""), "date": when(entry.session.get("createdAt")),
                              **plain_action(a), "url": self.page(base_url, entry), **self.whose(entry)})
            if more:
                break
        return {"actionItems": items, "more": more}

    def list_people(self, args: dict, base_url: str) -> dict:
        # (Beside what there was, a person's samples, and whether they are recognized: one kept by
        # samples alone isn't until they come to enough.)
        standing = self.app.people.standing(self.app.embedder)
        library = [{"name": p["name"], "prints": len(p.get("prints", [])), "speech": length(sum(x.get("seconds", 0) for x in p.get("prints", [])) * 1000),
                    "samples": len(p.get("samples", [])), "recognized": standing.get(p["id"], {}).get("recognized", False)}
                   for p in self.app.people.all()]
        seen: dict[str, list] = {}
        for entry in self.lib.entries():
            for name in set(entry.participants()["names"]):
                seen.setdefault(name, []).append(entry.id)
        return {"voiceLibrary": sorted(library, key=lambda p: p["name"].casefold()),
                "namesInMeetings": sorted(({"name": n, "meetings": len(ids)} for n, ids in seen.items()), key=lambda p: (-p["meetings"], p["name"].casefold()))}

    def list_jobs(self, args: dict, base_url: str) -> dict:
        titles: dict[str, str] = {}
        out = []
        for j in self.app.jobs.all(limit=number_arg(args, "limit", 30, 1, 300)):
            if j["sessionId"] not in titles:
                e = self.lib.get(j["sessionId"])
                titles[j["sessionId"]] = e.session.get("title", "") if e else "(deleted)"
            out.append({"meeting": j["sessionId"], "title": titles[j["sessionId"]], "step": JOB_STEPS.get(j.get("kind"), j.get("kind")),
                        "model": self.app.registry.name_of(j["model"]) if j.get("kind", "transcribe") == "transcribe" else None,
                        "status": j["status"], "progress": f"{round(j['progress'] * 100)}%", **({"phase": j["phase"]} if j.get("phase") else {}),
                        **({"error": j["error"]} if j.get("error") else {}), **({"info": j["info"]} if j.get("info") else {}),
                        "queued": when(j.get("createdAt")), "took": length(j["finishedAt"] - j["startedAt"]) if j.get("finishedAt") and j.get("startedAt") else None})
        return {"jobs": out}

    # -- doing -----------------------------------------------------------------------------------

    def name_speaker(self, args: dict, base_url: str) -> dict:
        entry = self.entry(args, write=True)
        name = text_arg(args, "name", required=True, longest=120)
        remember = bool_arg(args, "remember")
        names = fmt.voice_names(entry.session)
        said = args.get("speaker")
        if isinstance(said, int) and not isinstance(said, bool):
            voice = said if said in names else None
        elif isinstance(said, str) and said.strip().isdigit():
            voice = int(said.strip()) if int(said.strip()) in names else None
        elif isinstance(said, str) and said.strip():
            matches = [v for v, n in names.items() if n.casefold() == said.strip().casefold()]
            if len(matches) > 1:
                raise BadCall(f"{len(matches)} speakers go by {said!r}: give the voice number (get_meeting has them)")
            voice = matches[0] if matches else None
        else:
            raise BadCall("speaker is a voice number or the name a speaker goes by")
        if voice is None:
            raise BadCall(f"no speaker {said!r} in this meeting; its speakers: " + ", ".join(f"{v} ({n})" for v, n in sorted(names.items())))
        given = self.hooks.name_voice(entry.id, voice, name, remember)
        answer = {"meeting": entry.id, "voice": voice, "name": given, "remembered": remember}
        if remember:
            # What remembering it did: a voiceprint or a sample, and whether the person is
            # recognized now, with how much of their speech the library has of how much is needed.
            person = self.app.people.named(given)
            if person is not None:
                now = self.app.people.standing(self.app.embedder)[person["id"]]
                answer.update(keptAs={"print": "voiceprint", "sample": "sample"}.get(self.app.people.kept_from(person["id"], entry.id, voice, self.app.embedder)),
                              recognized=now["recognized"], voiceSeconds=now["seconds"], neededSeconds=MIN_SECONDS)
        return answer

    def rename_meeting(self, args: dict, base_url: str) -> dict:
        entry = self.entry(args, write=True)
        self.lib.rename(entry.id, text_arg(args, "title", required=True, longest=200))
        return {"meeting": entry.id, "title": self.lib.get(entry.id).session.get("title", "")}

    def mark_action_item(self, args: dict, base_url: str) -> dict:
        entry = self.entry(args, write=True)
        item = text_arg(args, "item", required=True, longest=64)
        done = args.get("done", True)
        if not isinstance(done, bool):
            raise BadCall("done is true or false")
        self.lib.mark_action(entry.id, item, done)
        shown = self.recap_of(self.lib.get(entry.id))
        return {"meeting": entry.id, **plain_action(next(a for a in shown["actions"] if a["id"] == item))}

    def queued(self, entry: Any, jobs: list[dict]) -> dict:
        return {"meeting": entry.id, "queued": [{"job": j["id"], "step": JOB_STEPS.get(j.get("kind"), j.get("kind")), "status": j["status"]} for j in jobs]}

    def summarize(self, args: dict, base_url: str) -> dict:
        entry = self.entry(args, write=True)
        why = self.app.cannot_recap(entry)
        if why is not None:
            raise BadCall(why)
        return self.queued(entry, self.app.queue_recap(entry.id, again=True))

    def transcribe(self, args: dict, base_url: str) -> dict:
        entry = self.entry(args, write=True)
        return self.queued(entry, self.hooks.transcribe(entry, text_arg(args, "model", longest=120) or None))

    def tell_voices_apart(self, args: dict, base_url: str) -> dict:
        entry = self.entry(args, write=True)
        return self.queued(entry, self.hooks.tell_voices_apart(entry))


def _error(mid: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def _failed(why: str) -> dict:
    return {"content": [{"type": "text", "text": why}], "isError": True}


def answer(agents: Agents, body: Any, base_url: str) -> tuple[int, Any]:
    """The HTTP status and JSON body for what was POSTed to /mcp (None: nothing but 202)."""
    if isinstance(body, list):
        if not body:
            return 400, _error(None, -32600, "an empty batch")
        answers = [a for a in (agents.handle(m, base_url) for m in body) if a is not None]
        return (200, answers) if answers else (202, None)
    found = agents.handle(body, base_url)
    return (202, None) if found is None else (200, found)
