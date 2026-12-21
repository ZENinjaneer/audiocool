"""Light or dark: dark unless the person chose otherwise with the app's theme button (light, dark,
or the system's setting, kept in localStorage as ac-theme). The app's own (currentTheme and
applyTheme in static/app.js, and the lines of static/index.html that put the theme on before the
page is drawn) and the sign-in pages' (the login theme's js/theme.js, deploy/keycloak), run in Node
with stand-ins for the page. Skipped where Node isn't installed (it is no dependency of the app;
tools/signin_look_check.py sees the sign-in pages in Chrome)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

NODE = shutil.which("node") or shutil.which("nodejs")
pytestmark = pytest.mark.skipif(NODE is None, reason="needs Node to run the pages' script")

DESKTOP = Path(__file__).resolve().parents[1]
STATIC = DESKTOP / "audiocool_desktop" / "static"
THEME_JS = DESKTOP.parent / "deploy" / "keycloak" / "themes" / "audiocool" / "login" / "resources" / "js" / "theme.js"

#: A page as the scripts see it: localStorage holding `stored` under ac-theme (null: nothing, or
#: throwing as a browser with storage turned off does), the system's setting, the page's element.
PAGE = r"""
const stored = %(stored)s, throws = %(throws)s;
let systemDark = %(system_dark)s;
const listeners = [], kept = {}, classes = new Set(), attributes = {}, dataset = {};
const localStorage = {
  getItem(k) { if (throws) throw new Error('storage is off'); return k === 'ac-theme' ? stored : null; },
  setItem(k, v) { kept[k] = v; },
};
const document = { documentElement: {
  setAttribute(k, v) { attributes[k] = v; }, getAttribute(k) { return k in attributes ? attributes[k] : null; },
  classList: { add(c) { classes.add(c); }, remove(c) { classes.delete(c); }, contains(c) { return classes.has(c); } },
  dataset,
} };
const window = { localStorage, matchMedia: () => ({ get matches() { return systemDark; }, addEventListener(e, f) { listeners.push(f); } }) };
const seen = () => ({ attribute: document.documentElement.getAttribute('data-theme'), dark: classes.has('pf-v5-theme-dark'),
                      dataset: dataset.theme === undefined ? null : dataset.theme, kept: { ...kept } });
"""


def run(code: str, stored=None, system_dark=False, throws=False):
    page = PAGE % {"stored": json.dumps(stored), "system_dark": json.dumps(system_dark), "throws": json.dumps(throws)}
    done = subprocess.run([NODE, "-e", page + code], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def declaration(source: str, start: str) -> str:
    """The declaration in `source` that begins with `start`: a one-line `const` to its end, or a
    function to its closing brace."""
    at = source.index(start)
    if start.startswith("const "):
        return source[at:source.index(";\n", at) + 1]
    depth, i = 0, source.index("{", at)
    while True:
        depth += {"{": 1, "}": -1}.get(source[i], 0)
        if depth == 0:
            return source[at:i + 1]
        i += 1


def signin(stored=None, system_dark=False, throws=False, then_system_dark=None):
    """The sign-in pages' script on a page; with `then_system_dark`, the system's setting changed
    after, as the page hears of it."""
    code = THEME_JS.read_text() + "\nconst first = seen();\n"
    if then_system_dark is not None:
        code += f"systemDark = {json.dumps(then_system_dark)}; listeners.forEach((f) => f());\n"
    code += "console.log(JSON.stringify([first, seen()]));"
    return run(code, stored, system_dark, throws)


@pytest.mark.parametrize("stored", [None, "auto", "dark", "nonsense"])
@pytest.mark.parametrize("system_dark", [False, True])
def test_the_sign_in_pages_are_dark_with_nothing_chosen_whatever_the_system_says(stored, system_dark):
    # ('auto' is what the app kept for everybody before dark was the default: it is no choice.)
    first, _ = signin(stored, system_dark)
    assert first["attribute"] == "dark" and first["dark"] is True


def test_the_sign_in_pages_are_light_where_light_was_chosen_whatever_the_system_says():
    for system_dark in (False, True):
        first, then = signin("light", system_dark, then_system_dark=not system_dark)
        assert first["attribute"] == "light" and first["dark"] is False
        assert then == first  # (the system changing changes nothing)


def test_the_sign_in_pages_follow_the_system_where_that_was_chosen_as_it_changes():
    first, then = signin("system", False, then_system_dark=True)
    assert (first["attribute"], first["dark"]) == ("light", False)
    assert (then["attribute"], then["dark"]) == ("dark", True)
    first, then = signin("system", True, then_system_dark=False)
    assert (first["attribute"], first["dark"], then["attribute"], then["dark"]) == ("dark", True, "light", False)
    # Nothing chosen, the system changing changes nothing either.
    first, then = signin(None, False, then_system_dark=True)
    assert first == then and first["attribute"] == "dark"


def test_the_sign_in_pages_are_dark_where_the_browser_keeps_nothing():
    first, _ = signin(throws=True)
    assert first["attribute"] == "dark" and first["dark"] is True


def before_paint(stored=None, throws=False):
    """index.html's lines that put the theme on before the page is drawn."""
    html = (STATIC / "index.html").read_text()
    script = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    return run(script + "\nconsole.log(JSON.stringify(seen()));", stored, throws=throws)["dataset"]


def test_the_app_is_put_dark_before_it_is_drawn_unless_light_or_the_system_was_chosen():
    assert before_paint(None) == "dark" and before_paint("auto") == "dark" and before_paint("dark") == "dark"
    assert before_paint("light") == "light"
    assert before_paint("system") is None  # (app.css's colours then follow the system's setting)
    assert before_paint(throws=True) == "dark"


def app(calls: str, stored=None, throws=False):
    source = (STATIC / "app.js").read_text()
    code = "\n".join(declaration(source, start) for start in ("const THEMES", "function currentTheme", "function applyTheme"))
    stand_ins = "const button = { innerHTML: '', title: '' }; const $ = () => button; const ICONS = { auto: 'A', sun: 'S', moon: 'M' };\n"
    return run(stand_ins + code + "\n" + calls, stored, throws=throws)


def test_the_apps_theme_is_dark_unless_chosen_and_kept_only_when_chosen():
    for stored, theme in ((None, "dark"), ("auto", "dark"), ("nonsense", "dark"), ("dark", "dark"), ("light", "light"), ("system", "system")):
        assert app("console.log(JSON.stringify(currentTheme()));", stored) == theme, stored
    assert app("console.log(JSON.stringify(currentTheme()));", throws=True) == "dark"
    # As the page opens: the theme put on, and nothing kept (a choice is kept only when it is made).
    opened = app("applyTheme(currentTheme(), false); console.log(JSON.stringify([seen(), button.innerHTML]));")
    assert opened == [{"attribute": None, "dark": False, "dataset": "dark", "kept": {}}, "M"]
    # The button: dark, then light, then the system's setting, then dark again, each kept.
    order = app("const out = []; let t = currentTheme();"
                " for (let i = 0; i < 3; i++) { t = THEMES[(THEMES.indexOf(t) + 1) % THEMES.length]; applyTheme(t, true);"
                " out.push([t, seen().dataset, seen().kept['ac-theme'], button.innerHTML]); }"
                " console.log(JSON.stringify(out));")
    assert order == [["light", "light", "light", "S"], ["system", None, "system", "A"], ["dark", "dark", "dark", "M"]]
