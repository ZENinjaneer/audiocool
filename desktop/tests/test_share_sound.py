"""What the Record page says of the sound that comes with what is shared, and of the server's
notice that most of the sound hasn't been speech. In Chrome and Edge a tab comes with its own
sound, but a window or the whole screen only with all the computer's (no browser gives one
window's sound by itself), so everything else the computer plays is in such a recording. And
how the notice reaches someone looking at the meeting rather than the page: the tab's title, and
a silent desktop notification. The page's own functions are taken out of static/record.js and run in Node (as test_loss_promise.py
does). Skipped where Node isn't installed."""

import json
import subprocess

import pytest

from test_loss_promise import NODE, STATIC, declaration

pytestmark = pytest.mark.skipif(NODE is None, reason="needs Node to run the page's script")

NAMES = ["surfaceWords", "allTheSound", "shareSound", "allSoundWarning", "meetingSource", "notSpeechWords"]
LABEL = "Default - Microphone Array"


def page(calls: list) -> list:
    """Each of ``calls`` ([name, [arguments]]) run in Node on the page's functions."""
    source = (STATIC / "record.js").read_text()
    code = "\n".join(declaration(source, f"function {name}(") for name in NAMES)
    program = f"'use strict';\n{code}\nconst fns = {{{', '.join(NAMES)}}};\nconst calls = {json.dumps(calls)};\n" \
              "process.stdout.write(JSON.stringify(calls.map(([f, a]) => fns[f](...a))));\n"
    out = subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


def shared(surface: str | None, sound: bool) -> dict:
    return {"surface": surface, "sound": sound}


TAB, WINDOW, SCREEN = "browser", "window", "monitor"


def test_what_the_page_says_came_with_each_kind_of_share():
    cases = [(TAB, True), (WINDOW, True), (SCREEN, True), (TAB, False), (WINDOW, False), (SCREEN, False), (None, True)]
    said = page([["shareSound", [shared(*c)]] for c in cases] + [["allSoundWarning", [shared(*c)]] for c in cases])
    sound, warning = said[:len(cases)], said[len(cases):]
    assert sound == ["with its sound", "with all the computer's sound", "with all the computer's sound", "", "", "", "with its sound"]
    # Only a window or the screen that came with sound has everything the computer plays in it.
    assert [bool(w) for w in warning] == [False, True, True, False, False, False, False]
    assert warning[1] == warning[2]
    for words in ("Everything this computer plays is recorded", "music, videos, notification sounds", "meeting's browser tab", "pause whatever else is playing"):
        assert words in warning[1]


def test_what_the_recording_says_it_was_made_from():
    said = page([
        ["meetingSource", [shared(TAB, True), "both", LABEL]],
        ["meetingSource", [shared(WINDOW, True), "meeting", LABEL]],
        ["meetingSource", [shared(SCREEN, True), "both", LABEL]],
        ["meetingSource", [shared(WINDOW, True), "mic", LABEL]],
        ["meetingSource", [shared(WINDOW, False), "mic", LABEL]],
        ["meetingSource", [shared(SCREEN, False), "mic", LABEL]],
    ])
    assert said == [
        f"Browser: a meeting on screen (a browser tab with its sound) and the microphone: {LABEL}",
        "Browser: a meeting on screen (a window with all the computer's sound), without the microphone",
        f"Browser: a meeting on screen (the whole screen with all the computer's sound) and the microphone: {LABEL}",
        f"Browser: a meeting on screen (a window, its sound not recorded) and the microphone: {LABEL}",
        f"Browser: a meeting on screen (a window, without its sound) and the microphone: {LABEL}",
        f"Browser: a meeting on screen (the whole screen, without its sound) and the microphone: {LABEL}",
    ]
    assert all(len(s) <= 200 for s in said)  # (what a stream's source may be)


def test_the_notice_while_most_of_the_sound_has_not_been_speech():
    on = {"on": True, "share": 0.62, "stretchMs": 60000}
    said = page([
        ["notSpeechWords", [on, None]],
        ["notSpeechWords", [on, shared(TAB, True)]],
        ["notSpeechWords", [on, shared(WINDOW, True)]],
        ["notSpeechWords", [on, shared(SCREEN, True)]],
        ["notSpeechWords", [{**on, "stretchMs": 30000}, None]],
        ["notSpeechWords", [{"on": False, "share": 0.45, "stretchMs": 60000}, shared(WINDOW, True)]],
        ["notSpeechWords", [None, shared(WINDOW, True)]],  # no live text: nothing is said
    ])
    alone, tab, window, screen, shorter, off, none = said
    assert alone == tab == ("For the last minute, most of the sound hasn't sounded like speech. The live text leaves such sound out, "
                            "and the transcript can miss words said over it. Check whether something else is playing.")
    assert window == screen == alone.replace("playing.", "playing: everything this computer plays is recorded.")
    assert shorter.startswith("For the last 30 seconds, most of the sound")
    assert off == none == ""


# -- the notice outside the page: the tab's title and a desktop notification ---------------------

WORDS = ("For the last minute, most of the sound hasn't sounded like speech. The live text leaves such sound out, "
         "and the transcript can miss words said over it. Check whether something else is playing.")

STAND_INS = """
const made = [];
let asked = 0, answers = 0, focused = 0;
class Shown {
  constructor(title, options) { Object.assign(this, { title, options, closed: false }); made.push(this); }
  close() { this.closed = true; }
}
Shown.permission = 'granted';
Shown.requestPermission = () => { asked += 1; return Promise.resolve('granted'); };
const doc = { title: 'AudioCool Desktop', visibilityState: 'hidden', hasFocus: () => false };
const win = { focus() { focused += 1; }, isSecureContext: true };
const front = (yes) => { doc.visibilityState = yes ? 'visible' : 'hidden'; doc.hasFocus = () => yes; };
const seen = () => ({ title: doc.title, made: made.map((n) => ({ title: n.title, closed: n.closed, ...n.options })), asked, answers, focused });
"""


def alerts(steps: str) -> dict:
    """`steps` (JavaScript, with `alert` the page's notSpeechAlert on stand-ins for the page's
    document, window and Notification, and WORDS what the page says) run in Node; what came of
    it: {title, made: the notifications, asked, answers, focused}, as `seen()` gives them (the
    last value `steps` leaves in `out`, or seen() at the end)."""
    source = (STATIC / "record.js").read_text()
    code = "\n".join(declaration(source, start) for start in (
        "const NOT_SPEECH_TITLE", "const NOT_SPEECH_HEADING", "const NOT_SPEECH_TAG", "function notSpeechAlert("))
    program = f"'use strict';\n{code}\n{STAND_INS}\nconst WORDS = {json.dumps(WORDS)};\n" \
              "const make = (over = {}) => notSpeechAlert({ doc, win, Notification: Shown, answered: () => { answers += 1; }, ...over });\n" \
              f"let out = null;\n(async () => {{\n{steps}\nprocess.stdout.write(JSON.stringify(out || seen()));\n}})();\n"
    done = subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_a_notification_once_when_the_notice_comes_on_while_the_page_is_not_in_front():
    said = alerts("""
      const alert = make();
      alert.update('');
      alert.update(WORDS);
      alert.update(WORDS);  // (it stays on: no other)
      alert.update(WORDS);
    """)
    assert len(said["made"]) == 1
    shown = said["made"][0]
    assert shown["title"] == "AudioCool: most of the sound isn't speech"
    # Silent, since with a window or the screen shared its sound would be in the recording.
    assert shown["silent"] is True
    assert shown["tag"] == "audiocool-not-speech"
    assert shown["body"] == ("For the last minute, most of the sound hasn't sounded like speech. "
                             "Check whether something else is playing.")
    assert not shown["closed"]
    assert said["title"] == "⚠ Not speech · AudioCool Desktop"


def test_no_notification_while_the_page_is_in_front_and_it_goes_once_the_page_comes_to_the_front():
    said = alerts("""
      front(true);
      const alert = make();
      alert.update(WORDS);
      const inFront = seen();
      alert.update('');
      front(false);
      alert.update(WORDS);
      front(true);
      alert.update(WORDS);  // (what the page does when it comes to the front)
      out = { inFront, after: seen() };
    """)
    assert said["inFront"]["made"] == []
    assert said["inFront"]["title"].startswith("⚠ Not speech · ")
    assert [n["closed"] for n in said["after"]["made"]] == [True]
    assert said["after"]["title"] == "⚠ Not speech · AudioCool Desktop"  # (the title stays while the notice does)


def test_the_notification_goes_with_the_notice_and_a_later_one_replaces_it():
    said = alerts("""
      const alert = make();
      alert.update(WORDS);
      alert.update('');
      const offAgain = seen();
      alert.update(WORDS);
      out = { offAgain, again: seen() };
    """)
    assert [n["closed"] for n in said["offAgain"]["made"]] == [True]
    assert said["offAgain"]["title"] == "AudioCool Desktop"
    again = said["again"]["made"]
    assert len(again) == 2 and again[0]["closed"] and not again[1]["closed"]
    assert again[0]["tag"] == again[1]["tag"]  # (so that the browser replaces one with the other, not stacks them)


def test_a_click_on_the_notification_brings_the_page_to_the_front():
    said = alerts("""
      const alert = make();
      alert.update(WORDS);
      made[0].onclick();
    """)
    assert said["focused"] == 1
    assert said["made"][0]["closed"]


def test_where_notifications_are_refused_or_missing_nothing_breaks_and_nothing_is_asked():
    said = alerts("""
      const results = {};
      for (const [name, over] of [
        ['missing', { Notification: undefined }],
        ['refused', { Notification: Object.assign(class extends Shown {}, { permission: 'denied', requestPermission: Shown.requestPermission }) }],
        ['insecure', { win: { ...win, isSecureContext: false } }],
        ['throws', { Notification: Object.assign(class { constructor() { throw new TypeError('Illegal constructor'); } },
                                                 { permission: 'granted', requestPermission: Shown.requestPermission }) }],
      ]) {
        doc.title = 'AudioCool Desktop';
        const alert = make(over);
        alert.ask();
        alert.update(WORDS);
        const on = doc.title;
        alert.update('');
        results[name] = { notifications: alert.notifications(), on, title: doc.title };
      }
      out = { results, ...seen() };
    """)
    assert said["asked"] == 0
    assert said["made"] == []
    for name, result in said["results"].items():
        assert result["on"] == "⚠ Not speech · AudioCool Desktop", name  # (the title says it all the same)
        assert result["title"] == "AudioCool Desktop", name
        assert result["notifications"] == ("on" if name == "throws" else "off"), name


def test_the_browser_is_asked_only_where_it_has_not_been_and_without_waiting():
    said = alerts("""
      Shown.permission = 'default';
      const alert = make();
      alert.ask();
      const first = { asked, notifications: alert.notifications() };
      await new Promise((ok) => setTimeout(ok, 0));
      Shown.permission = 'granted';
      alert.ask();
      out = { first, ...seen() };
    """)
    assert said["first"] == {"asked": 1, "notifications": "ask"}
    assert said["asked"] == 1
    assert said["answers"] >= 1  # (the page draws itself again with the answer)


def test_the_click_that_starts_a_recording_asks_for_the_share_before_notifications():
    # getDisplayMedia must be called while the click is handled; the permission isn't waited for.
    source = (STATIC / "record.js").read_text()
    begin = declaration(source, "const begin = () => {")
    assert begin.index("start(") < begin.index("notSpeechAlerts.ask()")
    assert "await" not in begin
    meeting = declaration(source, "async function startMeeting(")
    assert meeting.index("askForScreen()") < meeting.index("await")


def test_where_notifications_are_not_allowed_the_page_says_so_and_offers_to_ask():
    # Not allowed yet (never asked, or the question put away unanswered, as when the share's
    # dialog was in front): said with a button that asks, while a microphone is tried and while
    # a recording runs. Refused: said, without the button, and only while a recording runs.
    # Allowed: nothing.
    calls = [["notificationsNote", [state, notifications]]
             for notifications in ("ask", "off", "on") for state in ("idle", "ready", "starting", "recording", "paused", "stopping")]
    source = (STATIC / "record.js").read_text()
    program = f"'use strict';\n{declaration(source, 'function notificationsNote(')}\nconst calls = {json.dumps(calls)};\n" \
              "process.stdout.write(JSON.stringify(calls.map(([, a]) => notificationsNote(...a))));\n"
    said = json.loads(subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True).stdout)
    ask, off, on = said[:6], said[6:12], said[12:]
    assert [n and n["ask"] for n in ask] == [None, True, True, True, True, True]
    assert [n and n["ask"] for n in off] == [None, None, False, False, False, False]
    assert on == [None] * 6
    words = ask[3]["words"]
    assert words == off[3]["words"]  # (true of both: refused, or not allowed yet)
    assert "may not show notifications" in words and "the tab's title" in words


def test_the_button_that_allows_notifications_asks_in_its_own_click():
    source = (STATIC / "record.js").read_text()
    drawn = declaration(source, "function notificationsOff(")
    assert 'id="rec-notify"' in drawn and "Allow notifications" in drawn
    wired = declaration(source, "function renderGranted(")
    assert "$('#rec-notify', granted)" in wired and "addEventListener('click', () => notSpeechAlerts.ask())" in wired
    # And asking from it is what ask() does where permission hasn't been answered:
    said = alerts("""
      Shown.permission = 'default';
      const alert = make();
      alert.ask();
      alert.ask();  // (the question put away unanswered, and asked again from the button)
    """)
    assert said["asked"] == 2


def test_the_page_scripts_have_no_lookbehind():
    # A regular expression with a lookbehind doesn't parse in Safari before 16.4, and the whole
    # script would fail to load there, recording from the microphone included.
    for script in sorted(STATIC.glob("*.js")):
        text = script.read_text()
        assert "(?<=" not in text and "(?<!" not in text, script.name


# -- a meeting's sound that is nothing at all ------------------------------------------------

SILENT = ["const SILENT_MS", "const SILENT_TELL_MS", "const SILENT_PEAK", "function meetingChannel(", "function heardLevel(", "function silentFor(",
          "function allTheSound(", "function silentNow("]


def silence(steps: str, rec: dict):
    """`steps` (JavaScript) run in Node on the page's own count of how long a meeting's sound has
    been nothing at all, with `rec` as the page's state and a clock `t` (ms) the steps set; what
    `out` holds at the end."""
    source = (STATIC / "record.js").read_text()
    code = "\n".join(declaration(source, start) for start in SILENT)
    program = f"'use strict';\nlet t = 0; const performance = {{ now: () => t }};\nconst rec = {json.dumps(rec)};\n{code}\n" \
              f"const out = [];\n{steps}\nprocess.stdout.write(JSON.stringify(out));\n"
    return json.loads(subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True).stdout)


ALONE = {"state": "recording", "capturing": True, "alone": True, "roles": None, "silentSince": None, "heard": False, "screen": shared(WINDOW, True)}
BOTH = {"state": "recording", "capturing": True, "alone": False, "roles": ["recorder", "meeting"], "silentSince": None, "heard": False, "screen": shared(WINDOW, True)}
MIC = {"state": "recording", "capturing": True, "alone": False, "roles": None, "silentSince": None, "heard": False, "screen": None}
# Zeros every 40 ms for `ms`, as the capture gives its levels.
ZEROS = "const zeros = (ms, mic = 0) => { for (let end = t + ms; t < end; t += 40) heardLevel([mic, 0]); };\n"


def test_a_meeting_sound_of_zeros_counts_as_silent_from_its_first_zero():
    # What a browser gives for a window "with all the computer's sound" whose meeting plays through
    # a device that isn't the computer's default output: a track, every sample of it zero.
    out = silence(ZEROS + "zeros(9000); out.push(silentFor() >= SILENT_MS); zeros(1100); out.push(silentFor() >= SILENT_MS, Math.round(silentFor() / 1000));"
                  "out.push(SILENT_MS, SILENT_TELL_MS);", {**ALONE, "roles": None})
    assert out == [False, True, 10, 10000, 30000]


def test_any_sound_ends_the_silence_and_the_quietest_sample_that_is_sent_counts_as_sound():
    out = silence(ZEROS + "zeros(20000); heardLevel([1 / 32768, 1 / 32768]); out.push(silentFor()); zeros(5000); out.push(Math.round(silentFor() / 1000));"
                  "heardLevel([0.4 / 32768, 0.4 / 32768]); out.push(silentFor() > 0);", dict(ALONE))
    assert out == [0, 5, True]


def test_with_the_microphone_beside_it_only_the_meetings_channel_counts():
    # The person recording talks on channel 0 the whole time; the meeting, channel 1, is zeros.
    out = silence("for (let end = 12000; t < end; t += 40) heardLevel([0.3, 0]); out.push(silentFor() >= SILENT_MS);"
                  "heardLevel([0, 0.01]); out.push(silentFor());", dict(BOTH))
    assert out == [True, 0]


def test_a_microphone_alone_a_pause_and_a_recording_not_begun_are_never_silent():
    assert silence(ZEROS + "zeros(60000); out.push(silentFor());", dict(MIC)) == [0]
    for state in ({"state": "paused"}, {"capturing": False}, {"state": "ready"}):
        out = silence(ZEROS + "zeros(60000); out.push(silentFor());", {**ALONE, **state})
        assert out == [0], state
    # Silent, then paused: it starts from nothing again when the recording goes on.
    out = silence(ZEROS + "zeros(15000); rec.state = 'paused'; heardLevel([0, 0]); out.push(silentFor()); rec.state = 'recording'; zeros(4000);"
                  "out.push(Math.round(silentFor() / 1000));", dict(ALONE))
    assert out == [0, 4]


def test_what_the_page_says_of_a_silent_share():
    source = (STATIC / "record.js").read_text()
    code = "\n".join(declaration(source, f"function {name}(") for name in ("allTheSound", "silentWords"))
    calls = [[shared(WINDOW, True), 12000], [shared(SCREEN, True), 95000], [shared(TAB, True), 10400], [shared(None, True), 31000]]
    program = f"'use strict';\n{code}\nprocess.stdout.write(JSON.stringify({json.dumps(calls)}.map(([s, ms]) => silentWords(s, ms))));\n"
    window, screen, tab, unknown = json.loads(subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True).stdout)
    start = "The meeting's sound has been completely silent for 12 s: nothing at all is coming with what was shared. If the others are talking, they aren't being recorded. "
    assert window.startswith(start)
    # A window or the screen: what the default output device plays, and what to do about it.
    for words in (window, screen):
        assert "default output device plays" in words and "a headset, a conference phone, a dock" in words
        assert "share the meeting's browser tab instead" in words
    assert "silent for 1 min:" in screen
    # A tab (or a share the browser doesn't name): nothing about the system's devices.
    for words in (tab, unknown):
        assert "default output" not in words and words.endswith("Check that the meeting plays in the tab that was shared, and that the tab isn't muted.")
    assert "silent for 10 s:" in tab and "silent for 31 s:" in unknown


def test_the_silent_share_has_a_mark_of_its_own_in_the_title_beside_the_other_notices():
    source = (STATIC / "record.js").read_text()
    code = "\n".join(declaration(source, start) for start in (
        "const NOT_SPEECH_TITLE", "const NOT_SPEECH_HEADING", "const NOT_SPEECH_TAG", "const SILENT_TITLE", "const SILENT_HEADING",
        "const SILENT_TAG", "function notSpeechAlert("))
    program = f"""'use strict';
{code}
const doc = {{ title: 'Record · AudioCool', visibilityState: 'hidden', hasFocus: () => false }};
const made = [];
function Shown(heading, options) {{ made.push([heading, options.tag, options.silent, options.body]); this.close = () => {{}}; }}
Shown.permission = 'granted';
const page = {{ doc, win: {{ isSecureContext: true, focus() {{}} }}, Notification: Shown }};
const speech = notSpeechAlert(page);
const silent = notSpeechAlert({{ ...page, marks: () => ({{ title: SILENT_TITLE, heading: SILENT_HEADING, tag: SILENT_TAG }}) }});
const out = [];
silent.update('Silent for 30 s. More. Do this.'); out.push(doc.title);
speech.update('Not speech.'); out.push(doc.title);
silent.update(''); out.push(doc.title);
silent.update('Silent again.'); speech.update(''); out.push(doc.title);
silent.update(''); out.push(doc.title);
process.stdout.write(JSON.stringify([out, made]));
"""
    titles, made = json.loads(subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True).stdout)
    assert titles == ["⚠ No sound · Record · AudioCool", "⚠ Not speech · ⚠ No sound · Record · AudioCool", "⚠ Not speech · Record · AudioCool",
                      "⚠ No sound · Record · AudioCool", "Record · AudioCool"]
    assert made[0] == ["AudioCool: the meeting's sound is silent", "audiocool-silent", True, "Silent for 30 s. Do this."]
    assert made[1][:3] == ["AudioCool: most of the sound isn't speech", "audiocool-not-speech", True]
    assert [m[1] for m in made] == ["audiocool-silent", "audiocool-not-speech", "audiocool-silent"]


def test_the_page_counts_the_silence_says_it_and_marks_the_title():
    source = (STATIC / "record.js").read_text()
    assert "heardLevel(m.peaks)" in declaration(source, "function heardFrom(")
    state = declaration(source, "function lossState(")
    assert state.index("return 'quiet'") < state.index("if (!testing && silentNow()) return 'silent'") < state.index("return 'losing'")
    assert "if (state === 'silent') return alert(silentWords(rec.screen, silentFor()))" in declaration(source, "function deliveryWords(")
    # It starts from nothing where a recording begins, goes on after a pause, or its capture closes.
    assert source.count("rec.capturing = true;\n    rec.silentSince = null;") == 2
    assert "muted: [], silentSince: null });" in declaration(source, "async function closeMic(")
    assert "roles: null, picture: null, heard: false });" in source  # (where a recording starts)
    assert "if (what === 'state' || what === 'delivery') alertSilent();" in source


def test_the_title_and_a_notification_say_it_after_thirty_seconds_and_only_of_a_window_or_the_screen():
    # A tab's sound doesn't depend on the device the meeting plays through, and is silent whenever
    # nobody in it makes a sound: of a tab only the page says it.
    source = (STATIC / "record.js").read_text()
    code = "\n".join(declaration(source, start) for start in ("const SILENT_TELL_MS", "function allTheSound(", "function silentWords(", "function silentNotice("))
    cases = [[shared(WINDOW, True), 29000, "silent"], [shared(WINDOW, True), 30000, "silent"], [shared(SCREEN, True), 45000, "silent"],
             [shared(TAB, True), 45000, "silent"], [shared(WINDOW, True), 45000, "gone"], [shared(WINDOW, True), 45000, ""]]
    program = f"""'use strict';
let ms = 0, state = '';
const rec = {{ screen: null }};
function silentFor() {{ return ms; }}
function lossState() {{ return state; }}
{code}
process.stdout.write(JSON.stringify({json.dumps(cases)}.map(([screen, forMs, loss]) => {{ rec.screen = screen; ms = forMs; state = loss; return silentNotice(); }})));
"""
    early, window, screen, tab, gone, nothing = json.loads(subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True).stdout)
    assert [early, tab, gone, nothing] == ["", "", "", ""]
    assert window.startswith("The meeting's sound has been completely silent for 30 s:") and "silent for 45 s:" in screen


def test_a_tab_is_said_to_be_silent_only_until_its_first_sound_a_window_or_the_screen_at_any_time():
    # A tab that has had sound is silent whenever nobody in it makes one. A window's or the screen's
    # sound depends on the device the meeting plays through, which can change while it is recorded.
    steps = ZEROS + "zeros(9000); out.push(silentNow()); zeros(2000); out.push(silentNow(), rec.heard);" \
                    "heardLevel([0.2, 0.2]); out.push(silentNow(), rec.heard); zeros(60000); out.push(silentNow());"
    for surface in (WINDOW, SCREEN):
        assert silence(steps, {**ALONE, "screen": shared(surface, True)}) == [False, True, False, False, True, True], surface
    for surface in (TAB, None):
        assert silence(steps, {**ALONE, "screen": shared(surface, True)}) == [False, True, False, False, True, False], surface
    # Sound before the recording runs, or in a pause, isn't the recording's.
    out = silence("rec.state = 'starting'; heardLevel([0.2, 0.2]); rec.state = 'paused'; heardLevel([0.2, 0.2]); out.push(rec.heard);", {**ALONE, "screen": shared(TAB, True)})
    assert out == [False]
