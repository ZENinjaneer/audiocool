"""What the pages make of Settings in sections and of the menu of a person's account: the
sections each person gets (an admin, somebody else signed in, the single-user app) and the
address of each, what a Save sends (what changed in every section, whichever Save it is), a
hint as a line with the rest folded under it,
a person of the voice library in a line, how each of their voiceprints and samples sounded, its
speech to play (or a way's, one after another) and what is said of it, the words of when codes
lapse as a line and the rest,
a person's initials and the menu of their account, with Sign out in it. The pages' own
functions are taken out of static/app.js and run in Node (as test_loss_promise.py does).
Skipped where Node isn't installed; tools/signin_check.py, tools/sharing_check.py and
tools/voice_profiles_check.py see the same pages in Chrome."""

import json
import re
import subprocess
import time
from datetime import datetime, timezone

import pytest

from test_loss_promise import NODE, STATIC, declaration

pytestmark = pytest.mark.skipif(NODE is None, reason="needs Node to run the pages' script")

APP = ["const ESC", "const esc", "class Raw", "const raw", "const out", "const html", "const plural", "const wholeSeconds", "const BAND_ON",
       "function parseHash(", "function signOutUrl(", "const groupName", "function groupCalled(", "function groupsWords(", "const myGroups",
       "function initials(", "function accountMenu(", "function settingsSections(", "function settingsHash(", "function settingsShown(",
       "const SECTION_FIELDS", "function sectionChanges(", "function settingsChanges(", "function foldHint(", "function speechLength(", "function voiceLine(",
       "function lapseParts(", "function lapseWords(", "function accountCodesWords(", "const pad2", "function soundWords(", "function clipQueue(",
       "function clipClock(", "function playButton(", "function clipNote(", "function keptWords(", "function signupCount(",
       "function signupCountWords(", "function signupsCard("]
#: The page's date and time as the tests have them (the ISO day, and the ISO time), and its icons
#: as their names alone; ``location`` for parseHash, set by ``hashOf``.
STUBS = ("const fmtDateTime = (ms) => new Date(ms).toISOString();\nconst fmtDate = (ms) => new Date(ms).toISOString().slice(0, 10);\n"
         "const icon = (name) => raw(`<svg data-icon=\"${name}\"></svg>`);\nconst location = { hash: '' };\n")
CALLABLE = ["parseHash", "signOutUrl", "groupsWords", "myGroups", "initials", "accountMenu", "settingsSections", "settingsHash",
            "settingsShown", "sectionChanges", "settingsChanges", "foldHint", "speechLength", "voiceLine", "lapseParts", "lapseWords", "accountCodesWords",
            "soundWords", "clipQueue", "clipClock", "playButton", "clipNote", "keptWords", "signupCount", "signupCountWords", "signupsCard"]

RESEARCH = {"path": "/audiocool-teams/research", "name": "research", "team": True, "owner": True}
EVERYBODY = {"path": "/audiocool-users", "name": "audiocool-users", "team": False, "owner": False, "users": True, "admins": False}
ADMINS = {"path": "/audiocool-admins", "name": "audiocool-admins", "team": False, "owner": False, "users": False, "admins": True}
ADA = {"username": "ada", "name": "Ada Example", "admin": True, "key": "k-ada", "signOutUrl": "/oauth2/sign_out?rd=%2F", "groups": [EVERYBODY, ADMINS, RESEARCH]}
BOB = {"username": "bob", "name": "Bob Example", "admin": False, "key": "k-bob", "groups": [EVERYBODY]}
DAY = 86_400_000


def page(calls: list) -> list:
    """Each of ``calls`` ([name, [arguments]]) run in Node on the pages' functions; what the page
    would put in it as HTML (html``) as its text."""
    app = (STATIC / "app.js").read_text()
    code = "\n".join(declaration(app, n) for n in APP)
    program = (f"'use strict';\n{code}\n{STUBS}"
               "const hashOf = (h) => { location.hash = h; const r = parseHash(); return { name: r.name, args: r.args }; };\n"
               f"const fns = {{{', '.join(CALLABLE)}, hashOf, SECTION_FIELDS: () => SECTION_FIELDS}};\nconst calls = {json.dumps(calls)};\n"
               "const plain = (v) => (v instanceof Raw ? v.s : v);\n"
               "process.stdout.write(JSON.stringify(calls.map(([f, a]) => plain(fns[f](...a)) ?? null)));\n")
    done = subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


def keys(sections: list) -> list:
    return [key for key, _ in sections]


def test_the_sections_each_person_gets():
    alone, someone, admin = page([["settingsSections", [None]], ["settingsSections", [BOB]], ["settingsSections", [ADA]]])
    assert alone == [["you", "You"], ["transcription", "Transcription"], ["voices", "Voices"], ["summaries", "Summaries"],
                     ["phone", "Phone and agents"], ["about", "This computer"]]
    # Signed in, what is the computer's is the server's; People (everybody's spaces) is an admin's alone.
    assert someone == alone[:-1] + [["about", "This server"]]
    assert admin == alone[:-1] + [["people", "People"], ["about", "This server"]]


def test_each_section_is_at_an_address_of_its_own():
    sections = page([["settingsSections", [ADA]]])[0]
    hashes = page([["settingsHash", [key, sections]] for key in keys(sections)])
    assert hashes == ["#/settings", "#/settings/transcription", "#/settings/voices", "#/settings/summaries", "#/settings/phone",
                      "#/settings/people", "#/settings/about"]
    # Each address, read back as the router reads it, shows its own section.
    shown = page([["settingsShown", [page([["hashOf", [h]]])[0]["args"], sections]] for h in hashes])
    assert shown == keys(sections)
    assert page([["hashOf", ["#/settings/voices"]], ["hashOf", ["#/settings"]]]) == [{"name": "settings", "args": ["voices"]}, {"name": "settings", "args": []}]


def test_an_address_that_names_none_of_a_persons_sections_shows_the_first():
    bob = page([["settingsSections", [BOB]]])[0]
    said = page([["settingsShown", [[], bob]], ["settingsShown", [["people"], bob]], ["settingsShown", [["nothing"], bob]],
                 ["settingsShown", [["voices", "more"], bob]], ["settingsShown", [None, bob]], ["settingsShown", [["voices"], bob]]])
    # (People isn't his: an admin's address for it shows him You.)
    assert said == ["you", "you", "you", "you", "you", "voices"]


def test_each_section_saves_its_own_fields_and_of_those_what_changed():
    fields = page([["SECTION_FIELDS", []]])[0]
    assert fields == {"you": ["yourName", "glossary"], "transcription": ["defaultModel", "liveModel"], "about": ["name", "library"]}
    saved = {"name": "studio", "yourName": "", "defaultModel": "best", "library": "/srv/library", "liveModel": "", "glossary": ""}
    now = {**saved, "name": "back-office", "yourName": "Ada", "liveModel": "small"}
    said = page([["sectionChanges", [now, saved, fields["you"]]], ["sectionChanges", [now, saved, fields["transcription"]]],
                 ["sectionChanges", [now, saved, fields["about"]]], ["sectionChanges", [saved, saved, fields["you"]]],
                 # (Without a glossary on the server, the form has none: nothing of it is sent.)
                 ["sectionChanges", [{k: v for k, v in now.items() if k != "glossary"}, {k: v for k, v in saved.items() if k != "glossary"}, fields["you"]]]])
    assert said == [{"yourName": "Ada"}, {"liveModel": "small"}, {"name": "back-office"}, {}, {"yourName": "Ada"}]


def test_a_save_in_any_section_sends_what_changed_in_all_of_them():
    saved = {"name": "studio", "yourName": "", "defaultModel": "best", "library": "/srv/library", "liveModel": "", "glossary": ""}
    said = page([["settingsChanges", [{**saved, "yourName": "Ada", "defaultModel": "small"}, saved]], ["settingsChanges", [{**saved, "name": "back-office"}, saved]],
                 ["settingsChanges", [saved, saved]]])
    # A name typed under You and a model picked under Transcription both go, whichever section's
    # Save is pressed (a change left in a section not shown isn't lost); the sections saved are
    # named, in the menu's order, for each to say so.
    assert said[0] == {"changes": {"yourName": "Ada", "defaultModel": "small"}, "sections": ["you", "transcription"]}
    assert said[1] == {"changes": {"name": "back-office"}, "sections": ["about"]}
    assert said[2] == {"changes": {}, "sections": []}
    app = (STATIC / "app.js").read_text()
    route = app[app.index("routes.settings = async (el, r) => {"):app.index("routes.notfound = async")]
    assert "const { changes, sections: changed } = settingsChanges(fields(), saved);" in route


def test_a_hint_is_a_line_with_the_rest_folded_under_it():
    shut, opened, line = page([["foldHint", ["glossary", "Names & words.", "Such as “R&D”.", False]], ["foldHint", ["glossary", "Names & words.", "Such as “R&D”.", True]],
                               ["foldHint", ["model", "Used when nothing is picked.", ""]]])
    assert 'id="hint-glossary">Names &amp; words. <button class="link more" type="button" data-more="glossary" aria-expanded="false" aria-controls="more-glossary">More</button>' in shut
    assert re.search(r'id="more-glossary"\s+hidden>Such as “R&amp;D”\.</div>', shut)
    assert 'aria-expanded="true"' in opened and ">Less</button>" in opened and re.search(r'id="more-glossary"\s+>', opened)
    # Nothing more to say: the line alone, and no button.
    assert line == '<div class="hint" id="hint-model">Used when nothing is picked.</div>'


def test_a_person_of_the_voice_library_in_a_line():
    said = page([["voiceLine", [{"prints": [{}, {}, {}], "samples": [{}, {}], "seconds": 250.4, "profiles": [{"band": "wide"}, {"band": "narrow"}]}]],
                 ["voiceLine", [{"prints": [{}], "samples": [], "seconds": 40, "profiles": [{"band": "wide"}]}]],
                 ["voiceLine", [{"prints": [], "samples": [{}], "seconds": 18.9, "profiles": []}]],
                 ["voiceLine", [{"prints": [{}], "seconds": 31, "profiles": [{"band": "narrow"}]}]],
                 ["voiceLine", [{"prints": [{}, {}], "samples": [{}], "seconds": 3930, "profiles": [{"band": "wide"}, {"band": "wide"}, {"band": "narrow"}]}]]])
    assert said == ["3 voiceprints, 2 samples, 4 min 10 s of speech, known 2 ways", "1 voiceprint, 40 s of speech", "1 sample, 18 s of speech",
                    "1 voiceprint, 31 s of speech, known on a phone line", "2 voiceprints, 1 sample, 1 h 5 min of speech, known 3 ways"]


def test_how_a_voiceprint_or_sample_sounded_in_a_few_words():
    said = page([["soundWords", [{"heard": {"v": 1, "band": "wide", "hfDb": -18.0}, "quality": {"v": 1, "pieces": 12, "agreement": 0.714, "stnrDb": 31.44}}]],
                 ["soundWords", [{"heard": {"v": 1, "band": "narrow", "hfDb": -55.0}, "quality": {"v": 1, "stnrDb": 12.6}}]],
                 ["soundWords", [{"quality": {"v": 1, "agreement": 0.5}}]],
                 ["soundWords", [{}]]])
    assert said == ["full sound, 31 dB signal to noise, pieces 0.71 alike", "phone line, 13 dB signal to noise", "pieces 0.50 alike", "sound not measured"]


def test_the_speech_of_voiceprints_and_samples_to_play_one_after_another():
    url = "/ui/api/people/p1/prints/e1/clip?v="
    standup = {"clips": [{"url": f"{url}c1", "seconds": 45.0, "made": "remembered"}], "meeting": True}
    two = {"clips": [{"url": f"{url}c2", "seconds": 30.0}, {"url": f"{url}c3&part=1", "seconds": 12.5}], "meeting": True}
    gone = {"clips": [], "meeting": False}
    queue, empty = page([["clipQueue", [[standup, gone, two]]], ["clipQueue", [[gone, {}]]]])
    assert queue == {"urls": [f"{url}c1", f"{url}c2", f"{url}c3&part=1"], "lengths": [45, 30, 12.5], "seconds": 87.5}
    assert empty == {"urls": [], "lengths": [], "seconds": 0}
    # A Play button holds what it plays, and says how long that is.
    (button,) = page([["playButton", [queue, "how Ada sounds in a meeting"]]])
    assert f'data-play="{url}c1 {url}c2 {url}c3&amp;part=1" data-seconds="45 30 12.5"' in button
    assert 'aria-label="Play how Ada sounds in a meeting" title="Play how Ada sounds in a meeting, 1:27"' in button
    assert button.startswith('<button class="play-clip" type="button"') and button.endswith('<svg data-icon="play"></svg><span>1:27</span></button>')
    assert page([["clipClock", [s]] for s in (0, None, 44.99, 45, 120, 3601)]) == ["0:00", "0:00", "0:44", "0:45", "2:00", "60:01"]


def test_what_is_said_of_a_voiceprints_speech():
    url = "/ui/api/people/p1/prints/e1/clip?v=c1"
    said = page([["clipNote", [x]] for x in (
        {"seconds": 45.0, "clips": [{"url": url, "seconds": 45.0, "made": "remembered"}], "meeting": True},
        {"seconds": 45.0, "clips": [{"url": url, "seconds": 45.0, "made": "later"}], "meeting": False},  # (a clip outlives its meeting)
        {"seconds": 40.0, "clips": [{"url": url, "seconds": 30.0, "made": "later", "transcriptChanged": True}], "meeting": True},
        {"seconds": 45.0, "clips": [], "meeting": False},
        {"seconds": 45.0, "clips": [], "meeting": True, "clipTrouble": "its recording's audio isn't here"},
        {"seconds": 45.0, "clips": [], "meeting": True})])
    assert said == ["", "", "cut later from its meeting, whose transcript has changed since: 30 s of its speech there now, of the 40 s this was made of",
                    "its meeting has been deleted: nothing to play", "nothing to play: its recording's audio isn't here",
                    "nothing to play yet: its speech is being cut from its meeting"]


def test_deleting_a_meeting_says_that_the_voiceprints_made_from_it_stay_with_their_speech():
    said = page([["keptWords", [n]] for n in (0, None, 1, 3)])
    assert said[:2] == ["", ""]
    assert said[2] == ("\n\nA voiceprint or sample of the voice library was made from it: it stays, with up to 2 minutes of the speech it was made of,"
                       " until you delete it in Settings › Voices.")
    assert said[3].startswith("\n\n3 voiceprints or samples of the voice library were made from it: they stay, with up to 2 minutes each")
    # (The dialog that deletes a meeting says it, from the meeting's who-is-who.)
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "${keptWords((data.who || {}).keptFrom)}" in script.split("Delete ${whose}", 1)[1].split("\n", 1)[0]


def test_how_much_speech_in_words_rounded_down():
    said = page([["speechLength", [s]] for s in (0, None, 29.9999, 45, 60, 250, 599.99, 3600, 3900, 3959)])
    # (Rounded down, as everything of a voice is: just short of what is needed is never said to have it.)
    assert said == ["0 s", "0 s", "29 s", "45 s", "1 min", "4 min 10 s", "9 min 59 s", "1 h", "1 h 5 min", "1 h 5 min"]


def test_when_codes_lapse_as_a_line_and_the_rest():
    now = int(time.time() * 1000)
    soon, gone = now + int(10.5 * DAY), now - 2 * DAY
    day = datetime.fromtimestamp(soon / 1000, timezone.utc).strftime("%Y-%m-%d")
    said = page([["lapseParts", [soon, "Your pairing code"]], ["lapseWords", [soon, "This code"]], ["lapseParts", [gone, "The token"]],
                 ["lapseWords", [gone, "The token"]], ["lapseParts", [None, "The token"]], ["lapseWords", [None, "The token"]]])
    assert said[0] == [f"Your pairing code works until {day} (11 days from now).",
                       "Each time you sign in here through the browser, that is put off again; without that, it stops working then. "
                       "It stops at once if a sign-in shows that your account may no longer use this server."]
    # The Pair page says it all, as before.
    assert said[1] == f"This code works until {day} (11 days from now). " + said[0][1]
    gone_day = datetime.fromtimestamp(gone / 1000, timezone.utc).strftime("%Y-%m-%d")
    assert said[2:] == [[f"The token has stopped working (since {gone_day}).", ""], f"The token has stopped working (since {gone_day}).", None, ""]


def test_an_admins_words_for_a_persons_codes_as_a_line_and_the_rest():
    at = 1_790_000_000_000
    said = page([["accountCodesWords", [{"refusedAt": at, "lapsesAt": at + DAY}]], ["accountCodesWords", [{"lapsesAt": at, "lapsed": True, "browserAt": at - 30 * DAY}]],
                 ["accountCodesWords", [{"lapsesAt": at, "lapsed": False, "browserAt": at - DAY}]], ["accountCodesWords", [{"lapsesAt": at}]],
                 ["accountCodesWords", [{}]]])
    assert said[0][0].startswith("Their pairing code and agent token stopped working on ") and said[0][0].endswith(": their sign-in through the browser was refused.")
    assert said[0][1] == "Their account isn't in the users group any more. They work again once a sign-in of theirs is let in."
    assert said[1] == ["Their pairing code and agent token stopped working on 2026-09-21: they haven't signed in through the browser since 2026-08-22.", "They work again once they do."]
    assert said[2] == ["Their pairing code and agent token work until 2026-09-21.", "Last signed in through the browser: 2026-09-20. Each sign-in through the browser puts that off."]
    assert said[3][1] == "Last signed in through the browser: never; counted from when their space was made. Each sign-in through the browser puts that off."
    assert said[4] is None


def test_a_persons_initials_for_the_button_of_their_account():
    said = page([["initials", [n, u]] for n, u in (("Ada Lovelace", "ada"), ("Ada", "ada"), ("ada lovelace", ""), ("Grace Brewster Murray Hopper", "grace"),
                                                   ("  ", "ada.lovelace"), (None, "grace@example.com"), ("", "bob_smith-jones"), ("(she/her) Ada Example", "ada"),
                                                   ("Ada Example (she/her)", "ada"), ("Émile Zola", "emile"), ("李 小龍", "lee"), ("42 Club", "club"),
                                                   ("ßen Ölmann", "x"), ("", ""), (None, None))])
    assert said == ["AL", "A", "AL", "GH", "AL", "G", "BJ", "AE", "AE", "ÉZ", "李小", "4C", "ßÖ", "", ""]


def test_the_menu_of_a_persons_account():
    menu, plain, odd = page([["accountMenu", [ADA, {}]], ["accountMenu", [{"username": "bob", "admin": False, "groups": []}, {"signOutUrl": "https://sso.example.com/logout"}]],
                             ["accountMenu", [{"username": "eve", "name": "<b>Eve</b>", "groups": [], "signOutUrl": "javascript:alert(1)"}, {}]]])
    # Who they are, that they are an admin, their teams in words as the way to the Teams page,
    # Settings, and Sign out going where the server says.
    assert "<strong>Ada Example</strong>" in menu and ">ada <span class=\"badge accent\">Admin</span>" in menu and ">AE</span>" in menu
    assert re.search(r'<a role="menuitem" href="#/teams" id="account-teams">.*Teams <span class="desc">You are in research</span>', menu)
    assert '<a role="menuitem" href="#/settings" id="account-settings">' in menu
    assert '<button role="menuitem" type="button" id="sign-out" data-href="/oauth2/sign_out?rd=%2F">' in menu and "<span>Sign out</span>" in menu
    assert '<div role="menu" id="account-menu" aria-labelledby="account-who">' in menu
    # Without a name, the username; without teams, "in no team yet"; the server's sign-out address where the person has none.
    assert "<strong>bob</strong>" in plain and "Admin" not in plain and ">B</span>" in plain and "You are in no team yet" in plain
    assert 'data-href="https://sso.example.com/logout"' in plain
    # A name is the person's own words (escaped), and only an address of the site or http(s) is gone to.
    assert "&lt;b&gt;Eve&lt;/b&gt;" in odd and "<b>" not in odd and 'data-href="/oauth2/sign_out"' in odd


def test_the_top_bar_has_the_account_on_a_server_people_sign_in_to():
    index = (STATIC / "index.html").read_text()
    box = index[index.index('id="account-box"') - 40:index.index("</div>", index.index('id="account-box"'))]
    assert " hidden>" in box and 'id="account-btn" type="button" aria-haspopup="menu" aria-expanded="false" aria-controls="account-menu"' in box
    assert index.index('id="theme-btn"') < index.index('id="account-box"') < index.index("</header>")  # (at the very end of the bar)
    app = (STATIC / "app.js").read_text()
    # Drawn from what /info says of who is signed in, and gone as the page is left (signed out).
    assert "$('#teams-nav').hidden = !INFO.signedIn;\n    drawAccount(INFO.signedIn);" in app
    left = app[app.index("function leavePage() {"):app.index("function leavePage() {") + 300]
    assert "drawAccount(null);" in left
    # Sign out is the menu's: the Settings page no longer has a link of that id, and its own button signs out the same way.
    assert len(re.findall(r'id="sign-out"', app)) == 1 and "if (item.id === 'sign-out') signOut(item.dataset.href);" in app
    assert "$('#settings-sign-out', el)?.addEventListener('click', (e) => signOut(e.currentTarget.dataset.href));" in app
    # Drawn again while the keyboard is in it (the server's answer every few seconds has changed),
    # the keyboard stays on the item it was on.
    drawn = app[app.index("function drawAccount(me) {"):app.index("const accountItems = ")]
    assert "const had = accountPop.contains(document.activeElement) ? document.activeElement.id || 'account-btn' : '';" in drawn
    assert "if (open) openAccount(true);\n    if (had) (document.getElementById(had) || accountBtn).focus();" in drawn


def test_the_top_bar_has_room_for_the_account_between_the_narrow_bar_and_a_wide_one():
    # (tools/signin_check.py measures it in Chrome: one row, the initials in the window, at 821 to 907 px.)
    css = (STATIC / "app.css").read_text()
    block = css[css.index("@media (min-width: 821px) and (max-width: 960px) {"):]
    block = block[:block.index("\n}\n")]
    for rule in (".brand-sub { display: none; }", ".search { min-width: 110px; }", ".search-kbd { display: none; }"):
        assert rule in block, rule
    assert "@media (max-width: 820px) {" in css  # (where the narrow bar begins to be)


def test_the_settings_page_has_a_section_for_each_and_shows_another_without_being_drawn_again():
    app = (STATIC / "app.js").read_text()
    route = app[app.index("routes.settings = async (el, r) => {"):app.index("routes.notfound = async")]
    for key in ("you", "transcription", "voices", "summaries", "about"):
        assert f'<section class="settings-section" data-section="{key}" hidden>' in route, key
    # (The phone's and the agents', or the agents' alone where the server pairs no phone: test_pairing_off_pages.py.)
    assert "<section class=\"settings-section\" data-section=\"${pairing ? 'phone' : 'agents'}\" hidden>" in route
    # People is an admin's: with sign-up on (signedIn has signUps), the people waiting to be let in come first.
    assert ('${me && me.admin ? html`<section class="settings-section" data-section="people" hidden>${Object.prototype.hasOwnProperty.call(me, \'signUps\') '
            '? html`<div class="card card-pad stack" id="signups"></div>` : \'\'}<div class="card card-pad stack" id="accounts"></div></section>` : \'\'}') in route
    for form, save in (("you-form", "you"), ("transcription-form", "transcription"), ("about-form", "about")):
        assert f'<form class="card card-pad stack" id="{form}" data-save="{save}">' in route and f'id="{save}-saved"' in route
    assert "return { sections: true, update: (r2) => { showFor(r2.args); window.scrollTo(0, 0); }" in route
    # Left while the server is being asked, it draws nothing, and the address stays the page's gone to.
    assert "const here = page;\n    const [s, info] = await Promise.all([api('/settings'), loadInfo()]);\n    if (page !== here) return null;" in route
    assert "&& parseHash().name === 'settings') history.replaceState(" in route
    assert "if (page && page.update && (page.key === key || (page.sections && page.name === r.name))) { page.key = key; page.update(r); return; }" in app
    # The ids the checks and the other pages go by are all still there.
    for kept in ('id="name"', 'id="your-name"', 'id="glossary"', 'id="model"', 'id="live-model"', 'id="library"', 'id="keep-screen"', 'id="voice-library"',
                 'id="auto-tell"', 'id="auto-recap"', 'id="summaries"', 'id="who"', 'id="phone"', 'id="agents"', 'id="accounts"', 'id="my-teams"',
                 'id="agent-on"', 'id="agent-token"', 'id="agent-show"', 'id="agent-command"', 'id="agent-off"', 'id="agent-new"', 'id="agent-copy"',
                 'id="phone-lapse"', 'id="agent-lapse"', "data-forget-profile=", "data-delete-print=", "data-forget-picture=", "data-allow-picture=",
                 "data-rename=", "data-forget=", "data-meetings=", "data-pairing=", "data-agents=", "data-codes=", "data-meetings-of=",
                 'id="voice-player"', "data-others=", "data-keep-too=", "data-keep-instead=", "[data-play]", 'id="signups"', "renderSignups();"):
        assert kept in route, kept


def test_the_count_of_the_people_waiting_beside_an_admins_account():
    counts = page([["signupCount", [m]] for m in ({**ADA, "signUps": 3}, {**ADA, "signUps": 0}, {**ADA, "signUps": None}, ADA,
                                                  {**ADA, "signUps": "3"}, {**BOB, "signUps": 3}, None)])
    # An admin's alone, where the server takes sign-ups and somebody waits; nothing while it hasn't the number yet.
    assert counts == [3, 0, 0, 0, 0, 0, 0]
    assert page([["signupCountWords", [1]], ["signupCountWords", [4]]]) == ["1 person waits to be let in", "4 people wait to be let in"]
    # Beside the account's button, before it (the keyboard comes to it first), going to Settings › People.
    index = (STATIC / "index.html").read_text()
    box = index[index.index('id="account-box"'):index.index("</div>", index.index('id="account-box"'))]
    assert box.index('<a class="account-count" id="signup-count" href="#/settings/people" hidden></a>') < box.index('id="account-btn"')
    # Drawn apart from the menu, which isn't drawn again for it, from what /info says every few seconds.
    app = (STATIC / "app.js").read_text()
    assert "drawAccount(INFO.signedIn);\n    drawSignupCount(INFO.signedIn);" in app
    drawn = app[app.index("function drawAccount(me) {"):app.index("const accountItems = ")]
    assert "signUps" not in drawn and "signup" not in drawn.lower()
    css = (STATIC / "app.css").read_text()
    assert ".account-count {\n  position: absolute;" in css


def test_the_card_of_the_people_who_signed_up():
    t, later = 1_766_300_000_000, 1_766_400_000_000
    kim = {"id": "k-1", "username": "kim", "name": "Kim Example", "email": "kim@audiocool.test", "createdAt": t}
    pat = {"id": "p-1", "username": "pat", "name": None, "email": None, "createdAt": None}
    eve = {"id": "e-1", "username": "eve", "name": "<b>Eve</b>", "email": "eve@example.com", "createdAt": t}
    lee = {"id": "l-1", "username": "lee", "name": "Lee Example", "email": "lee@example.com", "createdAt": t, "at": later, "by": "ada"}
    card, empty = page([["signupsCard", [{"waiting": [kim, pat, eve], "turnedAway": [lee]}, []]],
                        ["signupsCard", [{"waiting": [], "turnedAway": []}, ["signups"]]]])
    iso = lambda ms: datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    assert "<h2>Waiting to be let in</h2>" in card and 'data-more="signups" aria-expanded="false"' in card
    line = lambda pid: card[card.index(f'data-signup-of="{pid}"'):].split('data-signup-of="', 2)[1]
    # Each with their name and username, their address, when they signed up, Let in and Turn away.
    assert "<strong>Kim Example</strong> <span class=\"muted small\">kim</span>" in line("k-1")
    assert '<span class="signup-address">kim@audiocool.test</span>' in line("k-1") and f"Signed up on {iso(t)}" in line("k-1")
    assert 'data-let-in="k-1"' in line("k-1") and 'data-turn-away="k-1"' in line("k-1")
    # Without a name, the username alone; without an address or a time, neither.
    assert "<strong>pat</strong>" in line("p-1") and "signup-address" not in line("p-1") and "Signed up</div>" in line("p-1")
    # A name is the person's own words (escaped).
    assert "&lt;b&gt;Eve&lt;/b&gt;" in line("e-1") and "<b>" not in card
    # Who was turned away: when, by whom, and Let in (no Turn away again), under a heading of its own.
    away = card[card.index("<h3>Turned away</h3>"):]
    assert f"Turned away on {iso(later)} by ada" in away and 'data-let-in="l-1"' in away and 'data-turn-away="l-1"' not in away
    assert card.index('data-signup-of="e-1"') < card.index("<h3>Turned away</h3>")
    # Nobody: said so, and nothing turned away; a fold that was open stays open.
    assert 'id="signups-waiting">Nobody is waiting.</p>' in empty and "<h3>Turned away</h3>" not in empty and 'aria-expanded="true"' in empty


def test_the_functions_taken_out_here_are_each_the_only_one_of_their_name():
    # (A second function of the same name in the page's script would take the place of the one
    # tested here, without a word, and these tests would test what the page doesn't run.)
    source = (STATIC / "app.js").read_text()
    for name in {s.split("function ", 1)[1].split("(")[0] for s in APP if s.startswith("function ")}:
        declared = re.findall(rf"\bfunction\s+{name}\s*\(", source)
        assert len(declared) == 1, f"app.js has {len(declared)} functions called {name}"
