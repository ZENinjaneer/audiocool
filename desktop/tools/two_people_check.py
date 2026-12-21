"""Two people using one signed-in AudioCool at the same time, in two real browsers, kept apart:
one records while the other's jobs go on (the owner's decision 1), and each sees their own jobs
and how many are ahead of them, and nothing of the other's (decision 5).

    .venv/bin/python tools/two_people_check.py                    the CPU kind cluster (deploy/kind)
    .venv/bin/python tools/two_people_check.py --app-port 28490 --keycloak-port 28491 --state DIR
    .venv/bin/python tools/two_people_check.py --app URL --issuer URL --state DIR
    .venv/bin/python tools/two_people_check.py --stand-in         a stand-in with no GPU, started here
    .venv/bin/python tools/two_people_check.py --stand-in-gpus 2  the same with two stand-in GPUs

Two headless Chromes (muted), one profile each, signed in at once: the recorder (``--recorder``,
ada) and the other (``--other``, grace). ada's fake microphone plays a public-domain clip
(``--clip``, desktop/tests/data/jfk.m4a) again and again; what each uploads is that clip too, as a
WAV with a different length of silence after it (so that no two are the same file). The steps:

0. Both sign in at the provider. With nobody recording, grace uploads the clip through the
   Import page twice, one after the other, and each is transcribed: how long the first takes,
   and on what, with nobody recording, and what phases a job shows then, its model loaded (the
   second). What grace's API and Record page say then is kept, and so is the first live state
   of a recording she starts and ends at once with no sound (the server's first answer only:
   how soon the live text is ready is not judged).
1. grace uploads six rounds of the clip, and while that job of hers runs, ada starts recording
   on the Record page, and her live text comes (the job running then goes on, or starts again
   beside the recording, by the server's rules).
2. While she records, grace uploads the clip twice in one go. All three of her jobs run and
   finish while ada still records (others' jobs go on), none goes back to the queue once it has
   run, and none's progress goes back. Her Jobs page shows them, and the one that waits says
   how many are ahead of it: at least her own ahead of it, and on the stand-in no more than
   there are. Their phases are those of her job with nobody recording: on the stand-in the
   server's own record of every phase, the same in turn; on a cluster, each phase seen among
   those seen with nobody recording (looked at every 20 ms then), but for what looking can't
   tell, which is said to be skipped: the job's loading phase, which with its model loaded
   lasts a few milliseconds, and a phase seen in one look only beside the recording too.
3. Meanwhile ada, in a second window, uploads the clip too. Her job waits while she records (the
   recorder's own jobs wait), and her pages say that it waits.
4. ada stops: her stream becomes a session, as long as she recorded, and her waiting job runs.
5. Neither is told that the other records. Before ada stops, with grace's jobs over: grace's
   API and Record page say what they said with nobody recording; a recording grace starts
   begins in the live state it began in with nobody recording; her jobs say they ran on what her
   first did, and nothing else of how; ada's stream and meeting are not found by grace, by id.
   Afterwards: each sees only their own meetings, jobs and voices, in their API answers, search
   and pages, and by id.
6. The live text kept up with the whole of ada's recording, however far it lagged: no stretch of
   it longer than two rounds of the clip without a line, and its last line within that and the
   most the server said it lagged of the recording's end. With a real speech model, the live
   text that reached ada's page and every transcript of both people have the clip's word
   (``--expect``, "country"). Without one (the stand-in's fake engine, or a cluster with no
   speech model) the transcripts are only checked to be there, and the check says what it
   skipped.

It measures and prints, where it can: how long grace's jobs took while ada recorded and with
nobody recording, how far ada's live text ran behind her recording, and where each job ran: what
each person is told of their own, what the admin's status says of the models if one of the two
is an admin, and on the stand-in the server's own record of every job.

Against a cluster: the address, the issuer and the people's passwords are the kind harness's, as
tools/cluster_check.py has them, with the ports from AUDIOCOOL_KIND_APP_PORT and
AUDIOCOOL_KIND_KEYCLOAK_PORT (or ``--app-port`` and ``--keycloak-port``: 28480 and 28481 for the
CPU cluster, 28490 and 28491 for the GPU one) and the passwords from AUDIOCOOL_KIND_STATE (or
``--state``), one file ``<name>-password`` each. What it makes stays in the two people's spaces.

The stand-in (``--stand-in``) runs, in this process and on this computer only, AudioCool with
sign-in on behind tools/cluster_check.py's stand-in proxy and provider, with a fake speech model
that takes a second to load and ``--job-seconds`` for each round of the clip in a job. Unlike
cluster_check's, its live text is the server's own way of having it (engines.live.SharedLive,
from the registry's loaded model, with the tests' stand-in speech detector, waiting for a job as
the server's own does), so that the server's rules for jobs beside a recording decide what runs:
with no GPU, the rule for a server with no GPU.
``--stand-in-gpus N`` gives the stand-in N stand-in GPUs (as nvidia-smi would list them; nothing
runs on a real GPU), where a job beside a recording has a GPU of its own (two) or the processor
(one). The stand-in proves the server's rules and the pages through a browser's real sign-in; not
the cluster, a real model's words, or how fast anything is.

``--shots DIR`` saves a screenshot of each browser after each step. Needs Chrome or Chromium on
the PATH, and the app's own environment.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import statistics
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import wave
from pathlib import Path

import numpy as np

DESKTOP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DESKTOP))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cluster_check import (  # noqa: E402
    ADMINS, CLIENT, KIND_STATE, PEOPLE, USERS, Run, StandInProvider, StandInProxy, free_port, make_clip_wav,
    send_test_names_to_loopback,
)
from record_check import Chrome, Tab  # noqa: E402

CLIP = DESKTOP / "tests" / "data" / "jfk.m4a"
APP_HOST, KEYCLOAK_HOST, REALM = "audiocool.audiocool.test", "keycloak.audiocool.test", "audiocool"
#: The fake engine's model, and what its transcripts say ("First half by fake-best.").
FAKE_MODEL = "fake-best"
#: A recording that starts with no sound, to see the live state it starts in.
PROBE = {"format": "pcm_s16le", "sampleRate": 16000, "channels": 1, "source": "two-people-check"}


# -- the judging (tests/test_two_people_check.py) ----------------------------------------------


def cluster_addresses(environ: dict, app_port: int | None = None, keycloak_port: int | None = None) -> tuple[str, str]:
    """The kind harness's address and issuer (deploy/kind/env.sh), on the ports given, else those
    in the environment its env.sh reads, else the CPU cluster's."""
    app = app_port or int(environ.get("AUDIOCOOL_KIND_APP_PORT") or 28480)
    keycloak = keycloak_port or int(environ.get("AUDIOCOOL_KIND_KEYCLOAK_PORT") or 28481)
    return f"http://{APP_HOST}:{app}", f"http://{KEYCLOAK_HOST}:{keycloak}/realms/{REALM}"


def state_folder(environ: dict, given: Path | None = None) -> Path:
    """Where the people's passwords are: as given, else the harness's state folder."""
    if given is not None:
        return given
    return Path(environ["AUDIOCOOL_KIND_STATE"]) if environ.get("AUDIOCOOL_KIND_STATE") else KIND_STATE


#: What a person's answers may say differently from one minute to the next, of their own: when
#: their pairing code lapses moves on as they go on signing in through the browser.
OWN_CHANGES = frozenset({"signedIn.codesLapseAt"})


def differences(before, after, ignore=OWN_CHANGES, path: str = "") -> list[str]:
    """Where two JSON answers differ: the path of each value that isn't the same in both, but for
    those in ``ignore``."""
    if path in ignore:
        return []
    if isinstance(before, dict) and isinstance(after, dict):
        out = []
        for key in sorted(set(before) | set(after), key=str):
            where = f"{path}.{key}" if path else str(key)
            if where in ignore:
                continue
            out += [where] if key not in before or key not in after else differences(before[key], after[key], ignore, where)
        return out
    if isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
        return [d for i, (b, a) in enumerate(zip(before, after)) for d in differences(b, a, ignore, f"{path}[{i}]")]
    return [] if before == after else [path or "the whole answer"]


def marks_in(text: str, marks, but=()) -> list[str]:
    """Which of ``marks`` (ids, words) are in ``text``, but for those in ``but`` (what was asked for:
    an answer may say it back)."""
    return sorted({m for m in marks if m and m in text and m not in but})


def live_state_verdict(alone: str | None, beside: str | None) -> tuple[bool | None, str]:
    """Whether the live state a recording starts in says that somebody else is recording: True
    where it says nothing (it is what it is with nobody recording), False where it does, None
    where this can't be told (no answer, or the model loads at once even with nobody recording)."""
    if alone is None or beside is None:
        return None, f"no live state to compare (alone {alone}, beside {beside})"
    if alone == "ready":
        return None, "can't tell: with nobody recording, too, the live text is ready at once"
    if beside == alone:
        return True, f"{beside!r} at first, as with nobody else recording"
    return False, f"{beside!r} at first, where with nobody else recording it is {alone!r}"


def ahead_shown(text: str) -> int | None:
    """The number in a Jobs page's line under a waiting job: "next" is 0, "3 ahead" is 3."""
    text = " ".join((text or "").split()).lower()
    if text == "next":
        return 0
    found = re.fullmatch(r"(\d+) ahead", text)
    return int(found.group(1)) if found else None


def beside_verdict(last: dict[str, dict], waited_s: float, failing: bool = False) -> tuple[bool, str]:
    """Whether a person's jobs went on beside somebody else's recording: ``last`` is each job's
    last state seen while the other recorded ({id: {"status", "ahead", "error", "started"}}),
    over ``waited_s``. ``failing``: on a server with no speech model, where every transcription
    fails, a job that failed was let run all the same. The words say which ones didn't, and how."""
    if not last:
        return False, "no job of theirs was found to wait for"
    over = ("done", "error") if failing else ("done",)
    undone = {jid: j for jid, j in last.items() if j.get("status") not in over}
    if not undone:
        return True, (f"all {len(last)} over while the other recorded (failed for want of a speech model, as with nobody recording)"
                      if failing and any(j.get("status") == "error" for j in last.values()) else f"all {len(last)} done while the other recorded")
    said = []
    for j in undone.values():
        if j.get("status") == "error":
            said.append(f"one failed ({j.get('error')})")
        elif j.get("status") == "running":
            said.append("one still running")
        elif j.get("started"):
            said.append("one queued again after it had started (put off)")
        else:
            said.append(f"one queued throughout ({j.get('ahead')} ahead)")
    why = f"{len(undone)} of {len(last)} not done after {waited_s:.0f} s: " + ", ".join(said)
    if all(j.get("status") == "queued" and not j.get("started") for j in undone.values()):
        why += (". Nothing of theirs was let run beside the other's recording: here everybody's jobs wait while anybody"
                " records, where decision 1 has only the recorder's own wait")
    return False, why


def went_back(statuses: list[str]) -> bool:
    """Whether a job, by the states seen of it in turn, went back to the queue after it had run:
    its owner would see that it was put off, just as somebody else began to record."""
    return "running" in statuses and "queued" in statuses[statuses.index("running"):]


def progress_went_back(values: list[float]) -> bool:
    """Whether a running job's progress, as its owner saw it poll by poll, ever went back: a job
    that starts again beside somebody else's recording shows nothing of what it does again."""
    return any(later < earlier - 1e-9 for earlier, later in zip(values, values[1:]))


def ahead_verdict(seen: list[tuple[int, int, int | None]]) -> tuple[bool, str]:
    """Whether the number of jobs ahead of a waiting job of a person's was right each time it was
    read: ``seen`` holds (the number, how many of the person's own jobs were ahead of it then,
    the most there could be: every other job queued or running then, or None where that can't be
    known). It counts their own that are ahead at least, and no more jobs than there are."""
    if not seen:
        return False, "never read"
    wrong = [(n, own, most) for n, own, most in seen if n < own or (most is not None and n > most)]
    if wrong:
        n, own, most = wrong[0]
        return False, (f"{len(wrong)} of {len(seen)} readings wrong: {n} ahead, with {own} of the person's own ahead of it"
                       + (f" and {most} jobs in all" if most is not None else ""))
    return True, f"{len(seen)} readings, {sorted({n for n, _, _ in seen})} ahead, each at least the person's own ahead of it" + (
        " and no more than there were" if all(most is not None for _, _, most in seen) else "")


def phases_verdict(beside: dict[str, list[str]], alone: list[str], exact: bool, untold=()) -> tuple[bool, str]:
    """Whether the phases a person's jobs showed beside somebody else's recording are those a job
    shows with nobody recording (``alone``): the same, in order, where they are the server's own
    record of every phase (``exact``, the stand-in), else each one seen among those seen alone (the
    pages are polled, and a phase of a few milliseconds may not be seen), but for those in
    ``untold``, which looking can't tell (``untold_phases``): they are named, and not held against
    the jobs."""
    if not beside:
        return False, "no job of theirs beside the recording to compare"
    for job_id, phases in beside.items():
        if exact and phases != alone:
            return False, f"a job beside the recording showed {phases}, where with nobody recording {alone}"
        foreign = set(phases) - set(alone) - set(untold)
        if not exact and foreign:
            return False, f"a job beside the recording showed {sorted(foreign)}, never seen with nobody recording ({alone})"
    unseen = sorted({p for phases in beside.values() for p in phases} - set(alone)) if not exact else []
    return True, (f"{'the same' if exact else 'among those'} as with nobody recording ({alone})"
                  + (f", but for {unseen}, which looking can't tell" if unseen else ""))


#: How often a job of hers with nobody recording is looked at, to see its phases (s). On a GPU it
#: is over in about 2 s, and its phases last from a few milliseconds (the loading phase, its model
#: loaded already) to a second and a half; looked at every half second, a phase of 0.1 s goes unseen.
ALONE_LOOK_S = 0.02
#: How often the jobs beside the recording are looked at, while they run (s).
BESIDE_LOOK_S = 0.3


def untold_phases(beside: dict[str, dict], alone: list[str], models) -> dict[str, str]:
    """Which phases a person's jobs showed beside somebody else's recording, never seen with nobody
    recording, that looking can't tell from a phase shown then too, each with why: the jobs'
    loading phase (as the server words it for a model named in ``models``), which with the model
    loaded already lasts a few milliseconds where beside the recording a job loads a model of its
    own; and one seen in a single look of each job beside the recording that showed it, which
    lasted less than two looks there and may pass between two looks with nobody recording, where
    a job runs as fast or faster. ``beside`` is each job's history ({"phases", "looks": {phase: n}})."""
    loading = {f"Loading {name}" for name in models if name} | {f"Downloading {name} (first use only)" for name in models if name}
    out: dict[str, str] = {}
    for seen in beside.values():
        for phase in seen.get("phases", []):
            if phase in alone or phase in out:
                continue
            if phase in loading:
                out[phase] = "the jobs' loading phase: with the model loaded, a job with nobody recording is past it in a few milliseconds"
            elif all(other.get("looks", {}).get(phase, 0) <= 1 for other in beside.values()):
                out[phase] = (f"seen in one look only beside the recording too (looked at every {BESIDE_LOOK_S:g} s), so shorter there"
                              f" than {2 * BESIDE_LOOK_S:g} s, and may pass between two looks with nobody recording ({ALONE_LOOK_S * 1000:.0f} ms)")
    return out


def live_gaps_verdict(lines: list[dict], recorded_ms: int, round_ms: int, lag_ms: int) -> tuple[bool, str]:
    """Whether the live text kept up with all of a recording, whatever it lagged by: no stretch of
    it longer than two rounds of the clip (``round_ms``, the clip and the silence after it)
    without a line, from its start to its last line, and its last line no earlier than
    ``recorded_ms`` less the most the server said its text ran behind (``lag_ms``) and two rounds.
    A stall that never caught up, or lines lost, leave such a stretch."""
    if not lines:
        return False, "no line at all"
    spans = sorted((line["s"], line["e"]) for line in lines)
    most_gap, at, end = spans[0][0], 0, spans[0][1]
    for s, e in spans[1:]:
        if s - end > most_gap:
            most_gap, at = s - end, end
        end = max(end, e)
    tail = recorded_ms - end
    allowed = 2 * round_ms
    if most_gap > allowed:
        return False, f"{most_gap / 1000:.1f} s of the recording without a line, from {at / 1000:.1f} s (at most {allowed / 1000:.1f} s)"
    if tail > allowed + lag_ms + 5000:
        return False, f"nothing after {end / 1000:.1f} s of {recorded_ms / 1000:.1f} s (it said it ran {lag_ms / 1000:.1f} s behind at most)"
    return True, (f"{len(lines)} lines, at most {most_gap / 1000:.1f} s of the recording without one; the last ends "
                  f"{max(tail, 0) / 1000:.1f} s before the recording did")


def speech_verdict(asked: str, status: str | None, error: str | None, text: str, expect: str) -> tuple[bool | None, str]:
    """Whether the server has a real speech model, from the first job's outcome: True (the word is
    in the transcript), False (it has none: the job failed, or its transcript is empty) or None
    where it can't be told (the job didn't end) or it has one that didn't hear the word.
    ``asked`` is "yes", "no" or "auto"."""
    if asked == "yes":
        return True, "a real speech model, as asked"
    if asked == "no":
        return False, "no real speech model, as asked"
    if status not in ("done", "error"):
        return None, f"the first job didn't end in time ({status})"
    if error:
        return False, f"no speech model to be had (the first job: {error})"
    if expect and expect.lower() in (text or "").lower():
        return True, f"the first transcript has {expect!r}"
    if not (text or "").strip():
        return False, "the first transcript is empty: no speech model"
    return None, f"a model that didn't hear {expect!r} ({text[:80]!r})"


def summary(values: list[float], unit: str = "s") -> str:
    """A median and a most, with how many there were."""
    if not values:
        return "nothing measured"
    return f"median {statistics.median(values):.1f} {unit}, most {max(values):.1f} {unit} (of {len(values)})"


class JobClock:
    """When this check first saw each job running and first saw it over, by its own clock: a
    person may not be told when their jobs started and ended (only the server's own records
    have that), and how long they took is measured all the same, to a poll's half second."""

    def __init__(self):
        self.first: dict[str, dict[str, float]] = {}  # job id -> {"queued" | "running" | "over": when (monotonic)}

    def saw(self, jobs: list[dict], now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        for job in jobs:
            status = "over" if job.get("status") in ("done", "error") else job.get("status")
            self.first.setdefault(job["id"], {}).setdefault(status, now)

    def started(self, job_id: str) -> float | None:
        return self.first.get(job_id, {}).get("running")

    def took(self, job: dict) -> float | None:
        """How long a job ran (s): by the server's word where the person is told, else as seen."""
        if job.get("startedAt") and job.get("finishedAt"):
            return max((job["finishedAt"] - job["startedAt"]) / 1000, 0.0)
        seen = self.first.get(job.get("id"), {})
        return seen["over"] - seen["running"] if "over" in seen and "running" in seen else None


def seconds(value: float | None) -> str:
    return "?" if value is None else f"{value:.1f}"


def distinct_wavs(samples: np.ndarray, rate: int, folder: Path, names: list[str]) -> list[Path]:
    """The clip (mono float samples) as a WAV for each name, each with its own length of silence
    after it: no two have the same bytes, so a library doesn't take one for another it has."""
    out = []
    pads = secrets.SystemRandom().sample(range(200, 1000), len(names))
    for name, pad_ms in zip(names, pads):
        whole = np.concatenate([samples, np.zeros(rate * pad_ms // 1000, np.float32)])
        path = folder / name
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((np.clip(whole, -1, 1) * 32767).astype("<i2").tobytes())
        out.append(path)
    return out


# -- the stand-in --------------------------------------------------------------------------------


def start_stand_in(work: Path, gpus: int, job_seconds: float, load_seconds: float = 1.0, clip_seconds: float = 11.0
                   ) -> tuple[str, str, dict[str, str], callable, callable]:
    """AudioCool with sign-in on behind cluster_check's stand-in proxy and provider, with live text
    from the registry's loaded model (SharedLive, waiting for a job as the server's own does) and
    ``gpus`` stand-in GPUs (0: none): (address, issuer, passwords, stop, records). Each job takes
    ``job_seconds`` for every ``clip_seconds`` of sound, at least ``job_seconds``. ``records()``
    is the server's own record of every job (everybody's, with where each ran, and ``phases``:
    every phase it was told of, in turn), which nobody is shown through the pages."""
    import uvicorn

    from audiocool_desktop import auth
    from audiocool_desktop import gpus as gpu_info
    from audiocool_desktop.app import App
    from audiocool_desktop.config import Config
    from audiocool_desktop.engines import ModelSpec, Registry
    from audiocool_desktop.engines.fake import EnergyDetector, FakeEngine
    from audiocool_desktop.engines.live import SharedLive
    from audiocool_desktop.server import create_app
    from audiocool_desktop.summaries import Summaries

    class Model(FakeEngine):
        """The fake engine, made for each place asked, taking a while to load as a model does
        (so that a recording's live text is first "loading", as with a real one)."""

        loads = False

        @property
        def loaded(self) -> bool:
            return self.loads

        def load(self) -> None:
            time.sleep(load_seconds)
            self.loads = True

        def unload(self) -> None:
            self.loads = False

        def transcribe_file(self, path, progress=lambda f, phase=None: None, cancelled=lambda: False):
            from audiocool_desktop import audio

            self.delay_s = job_seconds * max(1.0, audio.probe_duration_ms(path) / 1000 / clip_seconds)
            return super().transcribe_file(path, progress, cancelled)

    send_test_names_to_loopback()
    passwords = {user: secrets.token_hex(12) for user in PEOPLE}
    app_port, proxy_port, provider_port = free_port(), free_port(), free_port()
    proxy = StandInProxy(proxy_port, app_port, backend_logout=True)
    provider = StandInProvider(provider_port, passwords, proxy.origin + "/oauth2/callback", proxy.origin)
    proxy.provider = provider
    settings = auth.Settings(issuer=provider.issuer, audience=CLIENT, users_group=USERS, admins_group=ADMINS, insecure_http=True)
    config = Config(work / "home", library=work / "library")
    config.update(name="Studio PC")
    spec = ModelSpec(FAKE_MODEL, "Fake best", "A stand-in", "cuda" if gpus else "cpu",
                     lambda dev: Model(FAKE_MODEL, "Fake best", dev, delay_s=job_seconds))
    smi = (lambda: [gpu_info.Gpu(i, i, f"GPU-{i}", 20000, 24576) for i in range(gpus)]) if gpus else (lambda: None)
    registry = Registry([spec], cuda=bool(gpus), nvidia_smi=smi)
    made: dict = {}
    # As App's own default_live, with the stand-in speech detector of the tests (no Silero).
    live = SharedLive(registry, wanted=lambda: config.live_model, detector=EnergyDetector, busy=lambda: made["app"]._live_waits())
    app = made["app"] = App(config, registry, live=live, summaries=Summaries(work / "summaries"), start_worker=False,
                            recover_streams=False)
    told: dict[str, list[str]] = {}
    plain = app.jobs.runner

    def runner(job, progress, cancelled):  # (every phase a job is told of, as the server keeps it)
        def report(fraction, phase=None):
            if phase:
                told.setdefault(job["id"], []).append(phase)
            progress(fraction, phase)

        return plain(job, report, cancelled)

    app.jobs.runner = runner
    api = create_app(app, port=app_port, verifier=auth.Verifier(settings), public_address=proxy.origin,
                     signout=proxy.origin + "/oauth2/sign_out?rd=%2F")
    app.jobs.start()
    server = uvicorn.Server(uvicorn.Config(api, host="127.0.0.1", port=app_port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)

    def stop() -> None:
        server.should_exit = True
        for s in (proxy.server, provider.server):
            s.shutdown()
            s.server_close()
        app.close()

    return proxy.origin, provider.issuer, passwords, stop, lambda: [{**j, "phases": told.get(j["id"], [])} for j in app.jobs.all(limit=300)]


# -- the browsers' side ---------------------------------------------------------------------------


class Checks:
    """What came out right and wrong, by step, and what was skipped or measured."""

    def __init__(self):
        self.step = "0"
        self.failures: list[str] = []
        self.skipped: list[str] = []
        self.measured: list[str] = []

    def __call__(self, ok: bool, what: str) -> bool:
        print(f"  {'ok  ' if ok else 'FAIL'} {what}", flush=True)
        if not ok:
            self.failures.append(f"step {self.step}: {what}")
        return ok

    def begin(self, step: str, title: str) -> None:
        self.step = step
        print(f"{step}. {title}", flush=True)

    def skip(self, what: str) -> None:
        print(f"  skip {what}", flush=True)
        self.skipped.append(f"step {self.step}: {what}")

    def measure(self, what: str) -> None:
        print(f"  measured: {what}", flush=True)
        self.measured.append(what)


class QuietTab(Tab):
    """record_check's Tab, on a connection that waits as long as it is left: one tab is left alone
    for minutes while the other person's jobs run, and Chrome sends it events meanwhile. A
    connection that holds only so many of those stops reading, and then closes for want of an
    answer to its pings."""

    def __init__(self, ws_url: str):
        from websockets.sync.client import connect

        self.connection = connect(ws_url, max_size=None, max_queue=None, ping_interval=None, proxy=None)
        self.ws = self.connection.__enter__()
        self.next_id = 0
        self.problems: list[str] = []
        for domain in ("Page", "Runtime", "Log"):
            self.call(f"{domain}.enable")


def first_page(chrome: Chrome) -> QuietTab:
    """A connection of this check's own to a Chrome's first page (in place of Chrome.first's)."""
    chrome.first.connection.close()
    pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{chrome.port}/json/list"))
    return QuietTab(next(p["webSocketDebuggerUrl"] for p in pages if p["type"] == "page"))


class Person:
    """One person's browser: a Chrome of their own, its first tab, and the steps on it."""

    def __init__(self, name: str, chrome: Chrome, app: str, issuer: str, shots: Path | None):
        self.name, self.chrome, self.app = name, chrome, app
        self.tab = first_page(chrome)
        self.tab.size(1280, 900)
        self.run = Run(self.tab, app, issuer, shots / name if shots else None)
        if shots:
            (shots / name).mkdir(parents=True, exist_ok=True)
        self.me: dict = {}
        self.clock = JobClock()
        #: Each job's states, in turn, as seen poll by poll: {id: {"statuses", "progress", "phases",
        #: "looks"}} (a state again only where it changed; progress and phases while it ran, and
        #: in how many polls it was seen in each phase).
        self.history: dict[str, dict] = {}

    def call(self, path: str, method: str = "GET", body=None, tab: Tab | None = None) -> dict:
        """The page's own fetch of the page's API: {"status", "body"}, the body parsed where it is JSON."""
        init = {"method": method, "headers": {"X-AudioCool": "1", **({"Content-Type": "application/json"} if body is not None else {})}}
        if body is not None:
            init["body"] = json.dumps(body)
        expression = (f"fetch({path!r}, {json.dumps(init)}).then(async (r) => ({{status: r.status, body: await r.text()}}))"
                      ".catch((e) => ({status: 0, body: String(e)}))")
        try:
            answer = (tab or self.tab).js(expression) or {"status": 0, "body": ""}
        except (RuntimeError, TimeoutError) as e:
            answer = {"status": 0, "body": str(e)}
        try:
            answer["json"] = json.loads(answer["body"])
        except ValueError:
            answer["json"] = None
        return answer

    def get(self, path: str, tab: Tab | None = None):
        answer = self.call(path, tab=tab)
        return answer["json"] if answer["status"] == 200 else None

    def jobs(self) -> list[dict]:
        jobs = (self.get("/ui/api/jobs") or {}).get("jobs", [])
        self.clock.saw(jobs)
        for job in jobs:
            seen = self.history.setdefault(job["id"], {"statuses": [], "progress": [], "phases": [], "looks": {}})
            if not seen["statuses"] or seen["statuses"][-1] != job.get("status"):
                seen["statuses"].append(job.get("status"))
            if job.get("status") == "running":
                seen["progress"].append(float(job.get("progress") or 0.0))
                if job.get("phase"):
                    seen["looks"][job["phase"]] = seen["looks"].get(job["phase"], 0) + 1
                    if not seen["phases"] or seen["phases"][-1] != job["phase"]:
                        seen["phases"].append(job["phase"])
        return jobs

    def wait_running(self, sid: str, timeout: float) -> dict | None:
        """Waits for a session's transcription to be running: the job, or None if it isn't in time."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            job = self.transcription_of(sid)
            if job and job["status"] != "queued":
                return job
            time.sleep(0.2)
        return None

    def sessions(self) -> list[dict]:
        return (self.get("/ui/api/sessions") or {}).get("sessions", [])

    def text_of(self, sid: str) -> tuple[str, str | None]:
        """A session's transcript (its words, one string) and the model it is by."""
        session = (self.get(f"/ui/api/sessions/{sid}") or {}).get("session") or {}
        recordings = session.get("recordings") or []
        model = next((r.get("transcriptModel") for r in recordings if r.get("transcriptModel")), None)
        return " ".join(seg.get("t", "") for r in recordings for seg in r.get("transcript") or []), model

    def upload(self, paths: list[Path], tab: Tab | None = None, run: Run | None = None) -> None:
        """Uploads files through the Import page, as a person choosing them would."""
        tab, run = tab or self.tab, run or self.run
        run.go(self.app + "/#/import")
        run.until("!!document.querySelector('#file')", what="the Import page")
        root = tab.call("DOM.getDocument", depth=1)["root"]["nodeId"]
        node = tab.call("DOM.querySelector", nodeId=root, selector="#file")["nodeId"]
        tab.call("DOM.setFileInputFiles", files=[str(p) for p in paths], nodeId=node)
        run.until(f"location.hash.startsWith('#/session/') || document.querySelectorAll('#up-result .result').length >= {len(paths)}",
                  timeout=300, what=f"{self.name}'s upload")

    def sessions_named(self, stems: list[str], timeout: float = 30.0) -> dict[str, str]:
        """The sessions uploaded files became, by the files' names: {stem: session id}."""
        deadline = time.monotonic() + timeout
        found: dict[str, str] = {}
        while time.monotonic() < deadline:
            for s in self.sessions():
                for stem in stems:
                    if stem in (s.get("title") or ""):
                        found[stem] = s["id"]
            if len(found) == len(stems):
                break
            time.sleep(0.5)
        return found

    def transcription_of(self, sid: str, jobs: list[dict] | None = None) -> dict | None:
        """The latest transcription job of a session."""
        mine = [j for j in (jobs if jobs is not None else self.jobs()) if j.get("sessionId") == sid and j.get("kind", "transcribe") == "transcribe"]
        return max(mine, key=lambda j: j.get("createdAt") or 0) if mine else None

    def wait_done(self, sids: list[str], timeout: float, tick=None, every: float = 0.5) -> dict[str, dict]:
        """Waits for each session's transcription to be over (done or failed), looking at the
        jobs ``every`` so many seconds: {sid: job}."""
        deadline = time.monotonic() + timeout
        last: dict[str, dict] = {}
        while time.monotonic() < deadline:
            jobs = self.jobs()
            last = {sid: j for sid in sids if (j := self.transcription_of(sid, jobs))}
            if len(last) == len(sids) and all(j["status"] in ("done", "error") for j in last.values()):
                break
            if tick:
                tick()
            time.sleep(every)
        return last

    def page_text(self, selector: str = "body", but: str | None = None) -> str:
        """The text of a part of the page, without a part of it (``but``)."""
        expression = (f"(() => {{ const e = document.querySelector({selector!r}); if (!e) return ''; const c = e.cloneNode(true);"
                      f" {'c.querySelectorAll(' + repr(but) + ').forEach((x) => x.remove());' if but else ''} return c.innerText || c.textContent || ''; }})()")
        return self.run.js(expression) or ""

    def shot(self, name: str) -> None:
        self.run.shot(name)


class LiveWatcher:
    """Follows the recorder's live text from her own Record page (a connection of its own to the
    tab): each line once, with how much of the recording had arrived when it was first there, and
    the server's own word of how far its text runs behind (lagMs)."""

    def __init__(self, ws_url: str):
        self.tab = QuietTab(ws_url)
        self.lines: dict[int, dict] = {}
        self.lags_ms: list[int] = []
        self.stream: dict | None = None
        self.live: dict | None = None
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        expression = """(async () => { const h = {headers: {'X-AudioCool': '1'}};
          const list = await (await fetch('/ui/api/streams', h)).json();
          const s = (list.streams || []).sort((x, y) => y.startedAt - x.startedAt)[0]; if (!s) return null;
          const st = await (await fetch(`/ui/api/streams/${s.id}?lines=HELD`, h)).json();
          return {stream: s, lines: st.lines || [], lagMs: st.lagMs, live: st.live}; })().catch(() => null)"""
        while not self.stop_event.is_set():
            try:
                seen = self.tab.js(expression.replace("HELD", str(len(self.lines))))
            except Exception:  # noqa: BLE001 (the page is between documents, or gone: look again)
                seen = None
            if seen:
                self.stream, self.live = seen["stream"], seen["live"]
                if isinstance(seen.get("lagMs"), int):
                    self.lags_ms.append(seen["lagMs"])
                for line in seen["lines"]:
                    if line["id"] not in self.lines:
                        self.lines[line["id"]] = {**line, "arrivedMs": seen["stream"].get("durationMs") or 0}
            self.stop_event.wait(0.5)

    def line_lags_s(self) -> list[float]:
        """For each line: how far behind its end the recording was when it was first there (s)."""
        return [max(line["arrivedMs"] - line["e"], 0) / 1000 for line in self.lines.values()]

    def text(self) -> str:
        return " ".join(line["t"] for line in sorted(self.lines.values(), key=lambda line: line["id"]))

    def stop(self) -> None:
        self.stop_event.set()
        self.thread.join(5)


def second_window(person: Person, url: str) -> tuple[Tab, Run]:
    """Another window of the same browser (not a tab: the first stays in front, and records as it would)."""
    target = person.tab.call("Target.createTarget", url="about:blank", newWindow=True)["targetId"]
    tab = QuietTab(f"ws://127.0.0.1:{person.chrome.port}/devtools/page/{target}")
    tab.size(1280, 900)
    run = Run(tab, person.app, person.run.issuer, None)
    run.go(url)
    return tab, run


def probe_live_state(person: Person) -> str | None:
    """Starts a recording with no sound and ends it at once: the live state it started in."""
    made = person.call("/ui/api/streams", "POST", PROBE)
    stream = made["json"] if made["status"] == 201 else None
    if not stream:
        return None
    person.call(f"/ui/api/streams/{stream['id']}/end", "POST")
    return (stream.get("live") or {}).get("state")


def snapshot(person: Person, check: Checks) -> dict:
    """What a person's API and Record page say when nothing of theirs runs."""
    out = {path: person.get(path) for path in ("/ui/api/info", "/ui/api/streams", "/ui/api/summaries")}
    person.run.go(person.app + "/#/")
    try:
        person.run.until("!!document.querySelector('#rec-main')", timeout=15, what="the Record page")
    except TimeoutError:
        # Seen once in six runs, going from the Jobs page to the Record page. Likely the Jobs
        # page's poll: a load() whose answer comes after the page was left still renders, into
        # the view the next page has (app.js, routes.jobs). Said as a failure, and reloaded to go on.
        shown = " ".join(person.page_text("main, body").split())[:120]
        check(False, f"{person.name}'s Record page opens at #/ (it shows {shown!r} instead: the page left before may have drawn itself over it)")
        person.tab.call("Page.reload")
        person.run.until("document.readyState === 'complete' && !!document.querySelector('#rec-main')", what="the Record page, reloaded")
    time.sleep(1.5)  # (what it fetches as it opens)
    out["Record page"] = person.page_text("#record", but="#rec-recent")
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--stand-in", action="store_true", help="run against a stand-in with no GPU, started here, not a cluster")
    p.add_argument("--stand-in-gpus", type=int, default=None, metavar="N", help="the stand-in, with N stand-in GPUs (implies --stand-in)")
    p.add_argument("--job-seconds", type=float, default=1.5, help="how long each of the stand-in's jobs takes (s, default 1.5)")
    p.add_argument("--app", default=None, help="the public address (default the kind harness's, on --app-port)")
    p.add_argument("--issuer", default=None, help="the provider's issuer (default the kind harness's, on --keycloak-port)")
    p.add_argument("--app-port", type=int, default=None, help="the kind cluster's app port (default AUDIOCOOL_KIND_APP_PORT, else 28480)")
    p.add_argument("--keycloak-port", type=int, default=None, help="its Keycloak port (default AUDIOCOOL_KIND_KEYCLOAK_PORT, else 28481)")
    p.add_argument("--state", type=Path, default=None, help="the folder with each person's <name>-password (default AUDIOCOOL_KIND_STATE, else the kind harness's)")
    p.add_argument("--recorder", default="ada", help="who records (default ada)")
    p.add_argument("--other", default="grace", help="who uploads meanwhile (default grace)")
    p.add_argument("--clip", type=Path, default=CLIP, help="what the microphone plays and the uploads are (default the public-domain jfk.m4a)")
    p.add_argument("--expect", default="country", help="a word of the clip's that a real model's text has (default 'country')")
    p.add_argument("--speech", choices=("auto", "yes", "no"), default="auto",
                   help="whether the server has a real speech model: auto tells by the first transcript (the stand-in has none)")
    p.add_argument("--seconds", type=float, default=None, help="the least the recording runs (default two rounds of the clip and 2 s)")
    p.add_argument("--beside-timeout", type=float, default=None,
                   help="how long the other's jobs may take while the recorder records (s; default 60 for the stand-in, 600 for a cluster)")
    p.add_argument("--transcript-timeout", type=float, default=900.0, help="how long to wait for a transcript otherwise (s, default 900)")
    p.add_argument("--shots", help="folder for screenshots after each step")
    p.add_argument("--chrome", default=None, help="the browser to drive (default: google-chrome, chromium or chromium-browser on the PATH)")
    args = p.parse_args()
    binary = args.chrome or next((b for b in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser") if shutil.which(b)), None)
    if binary is None:
        print("No Chrome or Chromium on the PATH.", file=sys.stderr)
        return 2
    stand_in = args.stand_in or args.stand_in_gpus is not None
    shots = Path(args.shots) if args.shots else None
    rec_name, other_name = args.recorder, args.other

    send_test_names_to_loopback()
    work = Path(tempfile.mkdtemp(prefix="audiocool-two-people-"))
    stop = lambda: None  # noqa: E731
    records = None
    if stand_in:
        gpus = args.stand_in_gpus or 0
        app, issuer, passwords, stop, records = start_stand_in(work / "server", gpus, args.job_seconds)
        speech_asked, expect = "no", FAKE_MODEL
        print(f"The stand-in: AudioCool at {app}, its provider at {issuer} (this computer only), "
              f"{f'{gpus} stand-in GPU' + ('s' if gpus != 1 else '') if gpus else 'no GPU'}", flush=True)
    else:
        default_app, default_issuer = cluster_addresses(os.environ, args.app_port, args.keycloak_port)
        app, issuer = (args.app or default_app).rstrip("/"), (args.issuer or default_issuer).rstrip("/")
        folder = state_folder(os.environ, args.state)
        speech_asked, expect = args.speech, args.expect
        try:
            passwords = {u: (folder / f"{u}-password").read_text().strip() for u in (rec_name, other_name)}
        except OSError as e:
            print(f"No password for one of the two in {folder} ({e}); the kind harness's up.sh writes them.", file=sys.stderr)
            return 2
        print(f"AudioCool at {app}, its provider at {issuer}", flush=True)
    beside_timeout = args.beside_timeout or (60.0 if stand_in else 600.0)

    from audiocool_desktop import audio

    period = make_clip_wav(args.clip, work / "microphone.wav", seconds=beside_timeout + 120)  # (it plays once, from when it is opened)
    least = args.seconds or 2 * period + 2
    clip16 = audio.decode(args.clip, sample_rate=16000)
    word = {rec_name: f"recword{secrets.token_hex(3)}", other_name: f"otherword{secrets.token_hex(3)}"}
    names = {other_name: [f"{word[other_name]}-alone.wav", f"{word[other_name]}-first.wav", f"{word[other_name]}-second.wav"],
             rec_name: [f"{word[rec_name]}-upload.wav"]}
    (work / "uploads").mkdir()
    files = {who: distinct_wavs(clip16, 16000, work / "uploads", n) for who, n in names.items()}
    # A second job with nobody recording, the model loaded (what a job shows then), and a longer
    # one, six rounds of the clip, to be running as the recording starts.
    (warm,) = distinct_wavs(clip16, 16000, work / "uploads", [f"{word[other_name]}-warm.wav"])
    rounds = np.tile(np.concatenate([clip16, np.zeros(16000, np.float32)]), 6)
    (longer,) = distinct_wavs(rounds, 16000, work / "uploads", [f"{word[other_name]}-running.wav"])
    extra = {"warm": warm, "running": longer}
    origin = urllib.parse.urlsplit(app)
    switches = ["--host-resolver-rules=MAP *.test 127.0.0.1"]
    if origin.scheme == "http" and origin.hostname not in ("localhost", "127.0.0.1"):
        switches.append(f"--unsafely-treat-insecure-origin-as-secure={origin.scheme}://{origin.netloc}")
    browsers: list[Chrome] = []
    people: list[Person] = []
    check = Checks()
    try:
        for who in (rec_name, other_name):
            browsers.append(Chrome(work / "microphone.wav", work / f"profile-{who}", binary, switches=tuple(switches)))
        people.append(Person(rec_name, browsers[0], app, issuer, shots))
        people.append(Person(other_name, browsers[1], app, issuer, shots))
        ada, grace = people
        _steps(check, ada, grace, passwords, files, extra, word, least, period, beside_timeout, args.transcript_timeout, speech_asked, expect,
               records)
    except Exception as e:  # noqa: BLE001
        check(False, f"the check couldn't go on: {e}")
        for person in people:  # (what each page showed then, to see why)
            person.shot("could-not-go-on")
            shown = " ".join((person.run.js("document.body ? document.body.innerText : ''") or "").split())
            print(f"  ({person.name}'s page at {person.run.js('location.href')}: {shown[:300]!r}; its script's errors: {person.tab.problems[-3:]})", flush=True)
    finally:
        for chrome in browsers:
            chrome.close()
        stop()
        shutil.rmtree(work, ignore_errors=True)
    print()
    if check.measured:
        print("Measured:\n" + "\n".join(f"  {m}" for m in check.measured))
    if check.skipped:
        print("Skipped:\n" + "\n".join(f"  {s}" for s in check.skipped))
    print("Something came out wrong:\n" + "\n".join(f"  {f}" for f in check.failures) if check.failures else "All of it came out right.")
    return 1 if check.failures else 0




def until(condition, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.2)
    return bool(condition())


def _phases_seen(person: Person, job_ids) -> list[str]:
    """Every phase seen of some jobs of a person's, in the order first seen."""
    out: list[str] = []
    for job_id in job_ids:
        out += [p for p in person.history.get(job_id, {}).get("phases", []) if p not in out]
    return out


def _once_each(phases: list[str]) -> list[str]:
    """The phases in turn, a phase told again at once counted once (its owner sees no change)."""
    return [p for i, p in enumerate(phases) if i == 0 or phases[i - 1] != p]


def _steps(check: Checks, ada: Person, grace: Person, passwords: dict[str, str], files: dict[str, list[Path]], extra: dict[str, Path],
           word: dict[str, str], least: float, period: float, beside_timeout: float, transcript_timeout: float, speech_asked: str,
           expect: str, records=None) -> None:
    """The steps (the module's docstring), one after another. A check that fails says so, and the
    steps go on where they can. ``records`` is the stand-in server's own record of the jobs.
    ``extra`` holds grace's second upload with nobody recording ("warm") and the longer one that is
    running as the recording starts ("running"); ``period`` is one round of the microphone's clip."""
    stand_in = records is not None
    a, g, app = ada.name, grace.name, ada.app
    stems = {who: [f.stem for f in fs] for who, fs in files.items()}
    #: What would show of each person's anywhere: their meetings', jobs', stream's and recordings'
    #: ids, their run's word (in every title) and their name.
    marks: dict[str, set[str]] = {a: {word[a]}, g: {word[g]}}
    meetings: dict[str, list[str]] = {a: [], g: []}

    check.begin("0", f"{a} and {g} sign in; {g}'s first job, with nobody recording")
    for person in (ada, grace):
        where = person.run.sign_in(person.name, passwords[person.name])
        person.me = (person.run.who() if where == "app" else None) or {}
        check(where == "app" and person.me.get("username") == person.name, f"{person.name} signs in at the provider and is {person.name} ({where})")
        person.shot("signed-in")
        if where != "app":
            raise RuntimeError(f"{person.name} couldn't sign in: nothing else can be checked")
        if person.me.get("name"):
            marks[person.name].add(person.me["name"])
    admin = next((p for p in (ada, grace) if p.me.get("admin")), None)
    alone_state = probe_live_state(grace)
    check(alone_state is not None, f"a recording {g} starts with nobody else recording begins with the live state {alone_state!r}")
    grace.upload(files[g][:1])
    sid_alone = grace.sessions_named(stems[g][:1]).get(stems[g][0])
    check(bool(sid_alone), f"{g}'s upload is a meeting of hers ({sid_alone})")
    alone_job = (grace.wait_done([sid_alone], transcript_timeout, every=ALONE_LOOK_S) if sid_alone else {}).get(sid_alone) or {}
    alone_text, alone_model = grace.text_of(sid_alone) if sid_alone else ("", None)
    real, why = speech_verdict(speech_asked, alone_job.get("status"), alone_job.get("error"), alone_text, expect)
    if real is None:
        check(False, f"the server's speech model: {why}")
        real = True
    print(f"  ({why}: the clip's words are {'checked' if real else 'not checked'})", flush=True)
    # A cluster with no speech model: every transcription fails, which shows all the same whether
    # it was let run. (The stand-in's fake model transcribes.)
    no_model = not real and not stand_in
    over = ("done", "error") if no_model else ("done",)
    check(alone_job.get("status") in over,
          f"{g}'s job with nobody recording is over ({alone_job.get('status')}, {alone_job.get('error') or 'no error'}, by {alone_model})")
    alone_took = grace.clock.took(alone_job) if alone_job else None
    check.measure(f"{g}'s job with nobody recording took {seconds(alone_took)} s, on {alone_job.get('device') or 'what she is not told'}")
    meetings[g] += [sid_alone] if sid_alone else []
    marks[g].add(alone_job.get("id", ""))
    grace.upload([extra["warm"]])
    sid_warm = grace.sessions_named([extra["warm"].stem]).get(extra["warm"].stem)
    warm_job = (grace.wait_done([sid_warm], transcript_timeout, every=ALONE_LOOK_S) if sid_warm else {}).get(sid_warm) or {}
    check(warm_job.get("status") in over, f"{g}'s second job with nobody recording, its model loaded, is over ({warm_job.get('status')})")
    meetings[g] += [sid_warm] if sid_warm else []
    marks[g].add(warm_job.get("id", ""))
    before = snapshot(grace, check)
    grace.shot("record-page-alone")

    check.begin("1", f"{g}'s longer job is running, and {a} records")
    grace.upload([extra["running"]])
    sid_long = grace.sessions_named([extra["running"].stem]).get(extra["running"].stem)
    long_job = grace.wait_running(sid_long, transcript_timeout) if sid_long else None
    check(bool(long_job) and long_job["status"] == "running", f"{g}'s longer upload is a job of hers that runs ({(long_job or {}).get('status')})")
    meetings[g] += [sid_long] if sid_long else []
    marks[g].add((long_job or {}).get("id", ""))
    ada.run.go(app + "/#/")
    ada.run.until("!!document.querySelector('#rec-main')", what="the Record page")
    ada.tab.click("#rec-title")
    ada.tab.type(f"Two people {word[a]}")
    ada.tab.click("#rec-main")
    ada.run.until("!!document.querySelector('.rec-status .badge.rec')", what="the recording to start")
    began = time.monotonic()
    pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{ada.chrome.port}/json/list"))
    watcher = LiveWatcher(next(p["webSocketDebuggerUrl"] for p in pages if p["type"] == "page"))
    try:
        until(lambda: watcher.stream is not None, 30)
        stream = watcher.stream or {}
        at_start = grace.transcription_of(sid_long) if sid_long else None
        check(bool(stream), f"{a}'s recording streams in ({stream.get('id')})")
        if at_start and at_start["status"] == "running":
            check(True, f"{g}'s longer job was running as {a}'s recording began ({at_start.get('progress', 0):.0%})")
        else:
            check.skip(f"a job of {g}'s running as {a}'s recording began: it was {(at_start or {}).get('status')} by then")
        marks[a] |= {stream.get("id", ""), stream.get("sessionId", ""), stream.get("recordingId", "")}
        until(lambda: (watcher.live or {}).get("state") in ("ready", "failed", "off"), 120)
        live_state = (watcher.live or {}).get("state")
        if live_state in ("off", None):
            check.skip(f"the live text: the server has none ({live_state})")
        else:
            check(live_state == "ready", f"{a}'s live text is ready ({live_state}, {(watcher.live or {}).get('model')})")
        ada.shot("recording")

        check.begin("2", f"while {a} records, {g} uploads the clip twice")
        grace.upload(files[g][1:])
        found = grace.sessions_named(stems[g][1:])
        check(len(found) == 2, f"{g}'s two uploads are two meetings of hers ({len(found)})")
        sids_g = list(found.values())
        meetings[g] += sids_g

        check.begin("3", f"meanwhile {a} uploads the clip, in a second window")
        tab2, run2 = second_window(ada, app + "/#/import")
        ada.upload(files[a], tab=tab2, run=run2)
        sid_a_up = ada.sessions_named(stems[a]).get(stems[a][0])
        check(bool(sid_a_up), f"{a}'s upload is a meeting of hers ({sid_a_up})")
        meetings[a] += [sid_a_up] if sid_a_up else []

        check.begin("2", f"{g}'s jobs go on while {a} records")
        grace.run.go(app + "/#/jobs")
        start = time.monotonic()
        beside = sids_g + ([sid_long] if sid_long else [])
        last: dict[str, dict] = {}
        ahead_seen: list[int] = []
        readings: list[tuple[int, int, int | None]] = []
        ada_seen: set[str] = set()
        while time.monotonic() - start < beside_timeout:
            # (The server's own count first: jobs only end meanwhile, so it is the most there can be.)
            active = sum(1 for j in records() if j["status"] in ("queued", "running")) if records is not None else None
            jobs = grace.jobs()
            for sid in beside:
                job = grace.transcription_of(sid, jobs)
                if job:
                    started = last.get(job["id"], {}).get("started") or job["status"] in ("running", "done")
                    last[job["id"]] = {**job, "started": started}
            for job in jobs:
                if job.get("status") == "queued" and isinstance(job.get("ahead"), int):
                    own = sum(1 for o in jobs if o["id"] != job["id"] and (o.get("status") == "running" or (
                        o.get("status") == "queued" and (o.get("createdAt") or 0) < (job.get("createdAt") or 0))))
                    readings.append((job["ahead"], own, None if active is None else active - 1))
            if any(j["status"] == "queued" for j in last.values()):
                ahead_seen += [n for t in grace.run.js("[...document.querySelectorAll('.ahead')].map((e) => e.textContent)") or []
                               if (n := ahead_shown(t)) is not None]
            hers = ada.transcription_of(sid_a_up) if sid_a_up else None
            if hers:
                ada_seen.add(hers["status"])
            if len(last) == len(beside) and all(j["status"] in ("done", "error") for j in last.values()):
                break  # (a failure is told as one, by beside_verdict)
            time.sleep(BESIDE_LOOK_S)
        waited = time.monotonic() - start
        grace.shot("jobs-beside")
        went_on, words = beside_verdict(last, waited, failing=no_model)
        check(went_on, f"{g}'s jobs go on while {a} records: {words}")
        check(len(last) == len(beside), f"{g}'s Jobs page has her own jobs ({len(last)} of {len(beside)})")
        back = [jid for jid in last if went_back(grace.history.get(jid, {}).get("statuses", []))]
        check(not back, f"none of {g}'s jobs went back to the queue once it had run"
                        f"{' (' + '; '.join(' > '.join(grace.history[jid]['statuses']) for jid in back) + ')' if back else ''}")
        back = [jid for jid in last if progress_went_back(grace.history.get(jid, {}).get("progress", []))]
        check(not back, f"no job of {g}'s showed its progress go back{' (' + str([grace.history[j]['progress'] for j in back]) + ')' if back else ''}")
        check(bool(ahead_seen), f"while one of {g}'s jobs waited, her Jobs page said how many are ahead of it ({sorted(set(ahead_seen))})")
        ok, words = ahead_verdict(readings)
        check(ok, f"and how many were ahead, in her API's answers, was right: {words}")
        if records is not None:
            ran = {j["id"]: j for j in records()}
            alone_phases = _once_each(ran.get(warm_job.get("id"), {}).get("phases", []))
            ok, words = phases_verdict({jid: _once_each(ran.get(jid, {}).get("phases", [])) for jid in last}, alone_phases, exact=True)
            check(ok, f"{g}'s jobs beside {a}'s recording showed the phases a job shows with nobody recording, by the server's own record: {words}")
        else:
            alone_phases = _phases_seen(grace, [alone_job.get("id"), warm_job.get("id")])
            untold = untold_phases({jid: grace.history.get(jid, {}) for jid in last}, alone_phases,
                                   {j.get("modelName") for j in [*last.values(), alone_job, warm_job]})
            ok, words = phases_verdict({jid: grace.history.get(jid, {}).get("phases", []) for jid in last}, alone_phases, exact=False,
                                       untold=untold)
            check(ok, f"{g}'s jobs beside {a}'s recording showed only phases seen with nobody recording: {words}")
            for phase, why in untold.items():
                check.skip(f"whether {phase!r}, seen beside {a}'s recording, is shown with nobody recording too: {why}")
        done_beside = [j for j in last.values() if j["status"] in over]
        if done_beside:
            check.measure(f"{g}'s jobs while {a} recorded took {', '.join(seconds(grace.clock.took(j)) for j in done_beside)} s each "
                          f"({seconds(alone_took)} s with nobody recording), {waited:.1f} s from her upload to the last over, "
                          f"on {', '.join(str(j.get('device') or 'what she is not told') for j in done_beside)}")
        marks[g] |= set(last)

        check.begin("3", f"{a}'s own job waits while she records")
        hers = ada.transcription_of(sid_a_up) if sid_a_up else None
        check(bool(hers) and hers["status"] == "queued" and ada_seen <= {"queued"},
              f"{a}'s job waits while she records ({(hers or {}).get('status')}; seen {sorted(ada_seen)})")
        marks[a].add((hers or {}).get("id", ""))
        run2.go(f"{app}/#/session/{sid_a_up}")
        said = run2.until("(document.querySelector('#banner') || {innerText: ''}).innerText", timeout=15, what="the meeting's banner") or ""
        check("Waiting in the queue" in said, f"her meeting's page says it waits ({' '.join(said.split())[:80]!r})")
        run2.go(f"{app}/#/jobs")
        listed = run2.until("document.querySelector('.jobs') ? document.querySelector('.jobs').innerText : ''", timeout=15, what="her Jobs page") or ""
        check("Queued" in listed, f"her Jobs page says it is queued ({' '.join(listed.split())[:100]!r})")

        check.begin("5", f"what {g} sees while {a} records, with nothing of hers running")
        during = snapshot(grace, check)
        # (Where her own jobs are still waiting, her own count of them is left aside.)
        ignore = OWN_CHANGES if went_on else OWN_CHANGES | {"activeJobs"}
        for what in before:
            changed = differences(before[what], during[what], ignore)
            check(not changed, f"{g}'s {what} says what it said with nobody recording{' (but ' + ', '.join(changed[:6]) + ')' if changed else ''}"
                               f"{'' if went_on else ', but for how many jobs of hers are active: they still wait'}")
        if not grace.me.get("admin"):
            models = (during["/ui/api/info"] or {}).get("models", [])
            check(not any("loaded" in m for m in models), f"{g}'s /ui/api/info says nothing of which model is loaded (the models' status is for admins)")
        for what, path in (("stream", f"/ui/api/streams/{stream.get('id')}"), ("meeting", f"/ui/api/sessions/{stream.get('sessionId')}")):
            answer = grace.call(path)
            check(answer["status"] == 404, f"{g} asks for {a}'s {what} by id: {answer['status']}")
        beside_state = probe_live_state(grace)
        ok, words = live_state_verdict(alone_state, beside_state)
        if ok is None:
            check.skip(f"whether the live state a recording of {g}'s starts in says {a} is recording: {words}")
        else:
            check(ok, f"a recording {g} starts while {a} records begins with {words}")
        if done_beside:
            devices = sorted({str(j.get("device")) for j in done_beside})
            if devices == ["None"] and alone_job.get("device") is None:
                check(True, f"{g}'s jobs say nothing of where they ran, beside {a}'s recording or not")
            else:
                check(devices == [str(alone_job.get("device"))],
                      f"{g}'s jobs beside {a}'s recording say they ran on what her first did ({', '.join(devices)}; with nobody recording {alone_job.get('device')})")
            infos = sorted({str(j.get("info")) for j in done_beside})
            check(infos == [str(alone_job.get("info"))], f"and say nothing else of how they ran ({infos})")
        if admin is not None:
            status = admin.get("/ui/api/info") or {}
            loaded = [m["id"] for m in status.get("models", []) if m.get("loaded")]
            check.measure(f"the admin's status ({admin.name}) while {a} records: live text by {status.get('liveModel')} on "
                          f"{status.get('liveDevice')}, GPU {status.get('gpu') or 'none'}, models loaded: {', '.join(loaded) or 'none'}")
        else:
            check.skip("the admin's status: neither of the two is an admin")
        grace.shot("record-page-beside")

        while time.monotonic() - began < least:
            time.sleep(0.2)
        shown = ada.run.js("document.querySelectorAll('#rec-lines .line').length") or 0
        ada.shot("recording-live")
        check.begin("4", f"{a} stops")
        ada.tab.click("#rec-main")
        stopped = time.monotonic()
        recorded = stopped - began
        ada.run.until("location.hash.startsWith('#/session/')", timeout=60, what="the session page after stopping")
    finally:
        watcher.stop()
    sid_rec = ada.run.js("location.hash").split("/")[-1]
    check(sid_rec == stream.get("sessionId"), f"her recording is a meeting of hers ({sid_rec})")
    meetings[a].append(sid_rec)
    ended = ada.wait_done([s for s in (sid_rec, sid_a_up) if s], transcript_timeout)
    recordings = ((ada.get(f"/ui/api/sessions/{sid_rec}") or {}).get("session") or {}).get("recordings") or []
    length = recordings[0].get("durationMs", 0) / 1000 if recordings else 0
    check(len(recordings) == 1 and abs(length - recorded) < 3, f"one recording, as long as she recorded ({length:.1f} s of {recorded:.1f} s)")
    for sid, what in ((sid_rec, "her recording's job"), (sid_a_up, "her upload's job, which waited")):
        job = ended.get(sid) or {}
        marks[a].add(job.get("id", ""))
        check(job.get("status") in over, f"{what} runs and is {'over' if no_model else 'done'} ({job.get('status')}, {job.get('error') or 'no error'})")
    check.measure(f"{a}'s jobs once she stopped took {', '.join(seconds(ada.clock.took(ended.get(s) or {})) for s in (sid_rec, sid_a_up) if s)} s, "
                  f"on {', '.join(str((ended.get(s) or {}).get('device') or 'what she is not told') for s in (sid_rec, sid_a_up) if s)}")
    if not went_on:
        late = grace.wait_done(sids_g, transcript_timeout)
        check.measure(f"{g}'s jobs, which waited while {a} recorded: {', '.join(str(j.get('status')) for j in late.values())} once she "
                      f"stopped, seen running {', '.join(seconds((grace.clock.started(j['id']) or stopped) - stopped) for j in late.values())} s after")
    ada.shot("stopped")
    if records is not None:
        ran = {j["id"]: j for j in records()}
        for person in (grace, ada):
            mine = [ran[m] for m in marks[person.name] if m in ran]
            mine.sort(key=lambda j: j.get("createdAt") or 0)
            check.measure(f"where {person.name}'s jobs ran, by the stand-in server's own records: "
                          + ", ".join(f"{j.get('device')} ({(j.get('finishedAt') or 0) - (j.get('startedAt') or 0)} ms)" for j in mine))

    check.begin("5", "each sees only their own meetings, jobs and voices")
    for person in (ada, grace):
        for sid in meetings[person.name]:
            marks[person.name].add(sid)
            session = (person.get(f"/ui/api/sessions/{sid}") or {}).get("session") or {}
            marks[person.name] |= {r.get("id", "") for r in session.get("recordings") or []}
        marks[person.name].discard("")
    for person, other in ((ada, grace), (grace, ada)):
        theirs = marks[other.name]
        for path in ("/ui/api/sessions", "/ui/api/jobs", "/ui/api/people", "/ui/api/info", "/ui/api/settings", "/ui/api/streams", "/ui/api/summaries"):
            answer = person.call(path)
            leaked = marks_in(answer["body"], theirs)
            check(answer["status"] == 200 and not leaked, f"{person.name}'s {path}: nothing of {other.name}'s ({answer['status']}{', ' + str(leaked) if leaked else ''})")
        asked = word[other.name]
        answer = person.call(f"/ui/api/search?q={asked}")
        leaked = marks_in(answer["body"], theirs, but={asked})
        check(answer["status"] == 200 and (answer["json"] or {}).get("total") == 0 and not leaked,
              f"{person.name}'s search for {other.name}'s word finds nothing ({answer['status']}, total {(answer['json'] or {}).get('total')}{', ' + str(leaked) if leaked else ''})")
        for sid in meetings[other.name]:
            answer = person.call(f"/ui/api/sessions/{sid}")
            check(answer["status"] == 404, f"{person.name} asks for {other.name}'s meeting {sid} by id: {answer['status']}")
        for hash_ in ("#/", "#/library", "#/jobs", "#/people"):
            person.run.go(f"{app}/{hash_}")
            time.sleep(1.5)
            leaked = marks_in(person.run.js("document.documentElement.outerHTML") or "", theirs)
            check(not leaked, f"{person.name}'s page at {hash_}: nothing of {other.name}'s{' (' + str(leaked) + ')' if leaked else ''}")
        person.shot("library")
        listed = {s["id"] for s in person.sessions()}
        check(set(meetings[person.name]) <= listed, f"{person.name}'s library has her own {len(meetings[person.name])} meetings")

    check.begin("6", "the live text and the transcripts")
    said = watcher.text()
    if live_state in ("off", None):
        check.skip("the live text: the server has none")
    else:
        check(bool(watcher.lines) and shown > 0,
              f"live text reached {a}'s page while she recorded ({shown} lines on the page; {len(watcher.lines)} from the server: {said[:80]!r})")
        ok, words = live_gaps_verdict(list(watcher.lines.values()), int((length or recorded) * 1000), int(period * 1000),
                                      max(watcher.lags_ms or [0]))
        check(ok, f"and it kept up with the whole recording, beside {g}'s jobs, whatever it lagged by: {words}")
        if real:
            check(expect.lower() in said.lower(), f"{a}'s live text has the clip's {expect!r}")
        else:
            check.skip(f"the clip's words in the live text (no real speech model: its words are the fake engine's)")
        lags = watcher.line_lags_s()
        if lags:
            server_said = f"; the server said its text ran {summary([x / 1000 for x in watcher.lags_ms])} behind" if watcher.lags_ms else ""
            check.measure(f"{a}'s live text, with {g}'s jobs beside it: each line was there {summary(lags)} after its end{server_said}")
    for person in (ada, grace):
        for sid in meetings[person.name]:
            text, model = person.text_of(sid)
            if real:
                check(expect.lower() in text.lower(), f"{person.name}'s meeting {sid} has the clip's {expect!r}, by {model} ({text[:60]!r})")
            else:
                check(bool(text) and (not stand_in or expect in text), f"{person.name}'s meeting {sid} has a transcript, by {model} ({text[:50]!r})")
    if not real:
        check.skip("the clip's words in the transcripts (no real speech model)")


if __name__ == "__main__":
    sys.exit(main())
