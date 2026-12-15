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
