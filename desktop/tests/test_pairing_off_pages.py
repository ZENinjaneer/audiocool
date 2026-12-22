"""What the pages offer of a phone where the server pairs none (``pairing`` false in
/ui/api/info: --no-pairing, AUDIOCOOL_PAIRING=off): no Pair in the top bar, the Pair page's
address answered as an unknown one's without a code asked for, no section, card, hint or button
of a phone in Settings or an admin's People, and no word of a phone on the pages that spoke of
one; and that where it pairs phones (or says nothing of it, as a server from before) all is as it
was. The pages' own functions are taken out of static/app.js and run in Node (as
test_settings_pages.py does); skipped where Node isn't installed."""

import json
import re
import subprocess

import pytest

from test_loss_promise import NODE, STATIC, declaration

pytestmark = pytest.mark.skipif(NODE is None, reason="needs Node to run the pages' script")

APP = ["function pairingOn(", "function phoneWords(", "function settingsSections(", "function settingsHash(", "function settingsShown(",
       "function accountCodesWords("]
STUBS = ("const fmtDateTime = (ms) => new Date(ms).toISOString();\nconst fmtDate = (ms) => new Date(ms).toISOString().slice(0, 10);\n"
         # Each of phoneWords' words as the page shows it: a function called with what goes beside it.
         "const said = (words, ...args) => Object.fromEntries(Object.entries(words).map(([k, v]) => [k, typeof v === 'function' ? v(...args) : v]));\n")
CALLABLE = ["pairingOn", "settingsSections", "settingsHash", "settingsShown", "accountCodesWords"]
#: What the pages said of a phone before pairing could be off, as they still say it where it is on.
BEFORE = {
    "library": "Record one here, pair the AudioCool app on your phone and send a session, or import an audio or video file or a phone backup folder.",
    "jobs": "Transcriptions you start here or from the phone show up in this list, with what follows them.",
    "kept": " (the phone keeps its copy)",
    "awaited": "Waiting for the audio from the phone.",
    "awaitedFile": "The audio for this recording (recording-1.m4a) hasn't arrived from the phone yet.",
    "model": "Used when the phone or the Transcribe button doesn't pick one.",
    "name": "Shown on the phone when it finds this computer.",
    "folder": "Sessions are stored here in the phone's backup layout: this can be the phone's backup folder.",
    "voicesKept": "never in the library of sessions or on the phone",
    "backup": "Sessions from an AudioCool phone backup (Backup & restore on the phone) update the ones already here; desktop transcripts are kept.",
    "summaries": ["recording-1.m4a writes each session's summary here, and the phone's while the phone can reach this computer.",
                  "The phone then has it write its summaries here (chapters, whole sessions, answers to questions) instead of its own much smaller "
                  "model: better, and quicker on this GPU. A session's summary has its topics, decisions and action items (the Summary tab of a "
                  "session's page). It runs only while it is needed."],
    "summariesDelete": "Delete recording-1.m4a? The phone goes back to its own model until it's downloaded again.",
    "accounts": ["Everybody who has signed in has a space of their own: their meetings, voice library, phone and agents.",
                 "Nobody else sees it unless they share a meeting. An admin can open anybody's meeting from here, and its owner is shown on its "
                 "page that they did. Here an admin can also stop a lost phone or a leaked agent token from getting in: the person pairs the "
                 "phone again, or makes a new token, on their own Settings."],
}
BOB = {"username": "bob", "name": "Bob Example", "admin": False, "key": "k-bob"}
BOSS = {"username": "boss", "name": "Boss Example", "admin": True, "key": "k-boss"}
DAY = 86_400_000


def node(program: str):
    done = subprocess.run([NODE, "-e", f"'use strict';\n{program}"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def page(calls: list) -> list:
    """Each of ``calls`` ([name, [arguments]]) run in Node on the pages' functions."""
    app = (STATIC / "app.js").read_text()
    code = "\n".join(declaration(app, n) for n in APP)
    return node(f"{code}\n{STUBS}const fns = {{{', '.join(CALLABLE)}, words: (p, ...a) => said(phoneWords(p), ...a), "
                "name: (p, server) => phoneWords(p).name(server)};\n"
                f"const calls = {json.dumps(calls)};\nprocess.stdout.write(JSON.stringify(calls.map(([f, a]) => fns[f](...a) ?? null)));\n")


def phoney(text) -> list:
    """What in ``text`` (words, or a list of them) speaks of a phone or of pairing."""
    return re.findall(r"phone|pair", json.dumps(text), re.IGNORECASE)


def test_a_server_pairs_phones_unless_it_says_it_does_not():
    assert page([["pairingOn", [x]] for x in ({"pairing": False}, {"pairing": True}, {}, None, {"pairing": None}, {"pairing": 0})]) == \
        [False, True, True, True, True, True]


def test_where_it_pairs_phones_the_pages_say_what_they_said_and_where_not_nothing_of_a_phone():
    on, off, off_alone, *named = page([["words", [True, "recording-1.m4a", True]], ["words", [False, "recording-1.m4a", True]],
                                       ["words", [False, "recording-1.m4a", False]], ["name", [False, True]], ["name", [False, False]],
                                       ["name", [True, True]], ["name", [True, False]]])
    assert on == BEFORE
    assert set(off) == set(on) and all(off[k] for k in off if k != "kept")
    assert phoney(off) == [] and phoney(off_alone) == []
    # (The name of this server, signed in, or of this computer.)
    assert named == ["What the Record page calls this server.", "What the Record page calls this computer.", BEFORE["name"], BEFORE["name"]]
    assert off["kept"] == ""
    assert off["summaries"][0] == "recording-1.m4a writes each session's summary here."
    assert off["accounts"][0] == "Everybody who has signed in has a space of their own: their meetings, voice library and agents."


def test_where_it_pairs_none_settings_has_the_agents_section_at_an_address_of_its_own():
    alone, bob, boss = page([["settingsSections", [None, False]], ["settingsSections", [BOB, False]], ["settingsSections", [BOSS, False]]])
    assert alone == [["you", "You"], ["transcription", "Transcription"], ["voices", "Voices"], ["summaries", "Summaries"],
                     ["agents", "Agents"], ["about", "This computer"]]
    assert bob == alone[:-1] + [["about", "This server"]] and boss == alone[:-1] + [["people", "People"], ["about", "This server"]]
    assert phoney(boss) == []
    # The phone's address of before shows the first section, as any that isn't one of the person's does.
    assert page([["settingsHash", ["agents", boss]], ["settingsShown", [["agents"], boss]], ["settingsShown", [["phone"], boss]]]) == \
        ["#/settings/agents", "agents", "you"]
    # Where it pairs phones (and where nothing is said: the page's default), as before.
    assert page([["settingsSections", [BOSS, True]], ["settingsSections", [BOSS]]]) == [boss[:4] + [["phone", "Phone and agents"]] + boss[5:]] * 2


def test_an_admins_words_for_a_persons_codes_are_of_their_agent_token_alone():
    at = 1_790_000_000_000
    said = page([["accountCodesWords", [{"refusedAt": at, "lapsesAt": at + DAY, "agents": True}, False]],
                 ["accountCodesWords", [{"lapsesAt": at, "lapsed": True, "browserAt": at - 30 * DAY, "agents": True}, False]],
                 ["accountCodesWords", [{"lapsesAt": at, "lapsed": False, "browserAt": at - DAY, "agents": True}, False]],
                 ["accountCodesWords", [{"lapsesAt": at, "agents": False}, False]], ["accountCodesWords", [{"refusedAt": at}, False]],
                 ["accountCodesWords", [{"lapsesAt": at, "agents": False}, True]]])
    assert said[0][0].startswith("Their agent token stopped working on ") and said[0][0].endswith(": their sign-in through the browser was refused.")
    assert said[0][1] == "Their account isn't in the users group any more. It works again once a sign-in of theirs is let in."
    assert said[1] == ["Their agent token stopped working on 2026-09-21: they haven't signed in through the browser since 2026-08-22.", "It works again once they do."]
    assert said[2] == ["Their agent token works until 2026-09-21.", "Last signed in through the browser: 2026-09-20. Each sign-in through the browser puts that off."]
    # Somebody who lets no agent in has nothing that lapses; where phones pair, their code does, as before.
    assert said[3] is None and said[4] is None
    assert said[5] == ["Their pairing code and agent token work until 2026-09-21.",
                       "Last signed in through the browser: never; counted from when their space was made. Each sign-in through the browser puts that off."]
    assert phoney(said[:5]) == []


def test_the_top_bar_has_pair_only_once_the_server_says_it_pairs_phones():
    index = (STATIC / "index.html").read_text()
    (link,) = re.findall(r'<a href="#/pair"[^>]*>', index)
    assert 'id="pair-nav"' in link and link.endswith(" hidden>")
    app = (STATIC / "app.js").read_text()
    shown = node(f"""{declaration(app, "function pairingOn(")}
let INFO = null, refused = 0, answer = null;
const keeping = {{ who: null, know: () => true }};
const bar = {{ '#jobs-badge': {{ hidden: true, textContent: '' }}, '#teams-nav': {{ hidden: true }}, '#pair-nav': {{ hidden: true }} }};
const $ = (s) => bar[s], drawAccount = () => {{}}, drawSignupCount = () => {{}}, signedOutHere = () => {{}};
const api = async () => answer;
{declaration(app, "async function loadInfo(")}
(async () => {{
  const seen = [];
  for (const a of [{{ pairing: false }}, {{ pairing: true }}, {{ pairing: false }}, {{}}]) {{
    answer = {{ signedIn: null, activeJobs: 0, ...a }};
    await loadInfo();
    seen.push(bar['#pair-nav'].hidden);
  }}
  process.stdout.write(JSON.stringify(seen));
}})();
""")
    # Off: hidden; on: shown; off again: hidden again; a server that says nothing of it: shown.
    assert shown == [True, False, True, False]


def test_the_pair_page_of_a_server_that_pairs_no_phone_is_not_found_and_asks_for_no_code():
    app = (STATIC / "app.js").read_text()
    seen = node(f"""{declaration(app, "function pairingOn(")}
const routes = {{ notfound: async (el) => {{ el.innerHTML = 'Page not found'; }} }};
let about = null, asked = [];
const loadInfo = async () => {{ if (about instanceof Error) throw about; return about; }};
const api = async (path) => {{ asked.push(path); throw new Error('stop here'); }};
{declaration(app, "routes.pair = async (el, r) => {")};
(async () => {{
  const seen = [];
  for (const a of [{{ pairing: false }}, {{ pairing: true }}, {{}}, new Error('not reached')]) {{
    about = a; asked = [];
    const el = {{ innerHTML: '' }};
    try {{ await routes.pair(el, {{ name: 'pair', args: [] }}); }} catch (e) {{ /* (where it asks for the code) */ }}
    seen.push([el.innerHTML, asked]);
  }}
  process.stdout.write(JSON.stringify(seen));
}})();
""")
    assert seen == [["Page not found", []], ["", ["/pair"]], ["", ["/pair"]], ["", ["/pair"]]]


def test_the_pages_take_their_words_of_a_phone_from_what_the_server_says():
    app = (STATIC / "app.js").read_text()
    # The empty Library offers Pair your phone only where phones pair.
    assert "${pairingOn(INFO) ? html`<a class=\"btn\" href=\"#/pair\">${icon('phone')}Pair your phone</a>` : ''}" in app
    # A link to the Pair page is there and on the card of the phone in Settings (renderPhone), drawn only where phones pair.
    guard = app.index("${pairingOn(INFO) ? html`<a class=\"btn\" href=\"#/pair\">")
    card = app.index("const renderPhone = () => {")
    for at in (m.start() for m in re.finditer('href="#/pair"', app)):
        assert guard < at < guard + 60 or card < at < app.index("renderPhone();", card), app[at - 100:at]
    # Settings: the agents' section, with no card of the phone, and an admin's New pairing code only where phones pair.
    route = app[app.index("routes.settings = async (el, r) => {"):app.index("routes.notfound = async")]
    assert "const pairing = pairingOn(info), words = phoneWords(pairing);\n    const sections = settingsSections(me, pairing);" in route
    assert ("<section class=\"settings-section\" data-section=\"${pairing ? 'phone' : 'agents'}\" hidden>\n"
            "            ${pairing ? html`<div class=\"card card-pad stack\" id=\"phone\"></div>` : ''}") in route
    assert "${pairing ? html`<button class=\"btn sm\" type=\"button\" data-pairing=\"${a.key}\">New pairing code…</button>` : ''}" in route
    assert "accountCodesWords(a, pairing)" in route
    renderer = route[route.index("const renderPhone = () => {"):]
    assert renderer.split("\n")[1:3] == ["      const box = $('#phone', el);", "      if (!box || !document.body.contains(box)) return;"]
    # Every word of phoneWords is used, and the page's words of a phone are nowhere else.
    used = set(re.findall(r"\bphoneWords\(pairingOn\(INFO\)\)\.(\w+)", app)) | set(re.findall(r"\bwords\.(\w+)", route))
    assert set(BEFORE) <= used
    table = declaration(app, "function phoneWords(")
    for said in ("pair the AudioCool app on your phone", "or from the phone show up", "the phone keeps its copy", "Waiting for the audio from the phone",
                 "arrived from the phone yet", "Used when the phone or the Transcribe", "Shown on the phone when it finds", "backup layout: this can be the",
                 "never in the library of sessions or on the phone", "AudioCool phone backup (Backup", "while the phone can reach this computer",
                 "The phone then has it write its summaries", "The phone goes back to its own model", "voice library, phone and agents",
                 "stop a lost phone or a leaked agent token"):
        assert app.count(said) == 1 and said in table, said
    # The pages that may be opened first ask who the server is before they say anything of a phone.
    for start in ("routes.jobs = async", "routes.import = async", "async function sessionPage("):
        body = app[app.index(start):][:600]
        assert "loadInfo()" in body, start


def test_the_functions_taken_out_here_are_each_the_only_one_of_their_name():
    source = (STATIC / "app.js").read_text()
    for name in {s.split("function ", 1)[1].split("(")[0] for s in APP + ["async function loadInfo("]}:
        assert len(re.findall(rf"\bfunction\s+{name}\s*\(", source)) == 1, name
    assert source.count("routes.pair = ") == 1
