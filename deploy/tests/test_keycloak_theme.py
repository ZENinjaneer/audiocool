"""AudioCool's look for Keycloak's sign-in pages, the login theme deploy/keycloak/themes/audiocool:
keycloak.v2's pages in the app's colours, type, icon and words, with nothing fetched from
elsewhere; the JAR deploy/keycloak/theme-jar.py makes of it for a Keycloak of a site's own; and how
the kind harness gives it to Keycloak's pod (env.sh: a ConfigMap of its files, mounted at their
paths, and the theme's sum in the pod's annotations, which starts Keycloak again only when the
theme has changed). Nothing here needs a Keycloak or a cluster; desktop/tools/signin_look_check.py
looks at the pages in a browser.

    desktop/.venv/bin/python -m pytest -p no:cacheprovider deploy/tests/test_keycloak_theme.py
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

REPO = Path(__file__).resolve().parents[2]
KIND = REPO / "deploy" / "kind"
THEME = REPO / "deploy" / "keycloak" / "themes" / "audiocool"
LOGIN = THEME / "login"
THEME_CSS = LOGIN / "resources" / "css" / "audiocool.css"
THEME_JS = LOGIN / "resources" / "js" / "theme.js"
APP_STATIC = REPO / "desktop" / "audiocool_desktop" / "static"
# theme-jar.py is run with the machine's own python3 at a site, which may be older than this one.
PYTHONS = [sys.executable] + [p for p in {shutil.which("python3"), "/usr/bin/python3"} if p and Path(p).exists()]

#: The app's variables the theme takes, light and dark: its colours, shadows, corners and type.
APP_NAMES = ("--bg", "--bg-elev", "--bg-sunken", "--bg-hover", "--text", "--text-2", "--muted", "--border", "--border-strong",
             "--accent", "--accent-hover", "--accent-soft", "--accent-text", "--on-accent", "--ok", "--ok-soft", "--warn",
             "--warn-soft", "--err", "--err-soft", "--shadow-sm", "--shadow", "--radius", "--radius-sm", "--font", "--mono")
#: The theme's own, which the app hasn't (audiocool.css says why).
THEME_ONLY = {"--field-edge", "--ring"}


def theme_files(theme: Path = THEME) -> list[str]:
    return sorted(p.relative_to(theme).as_posix() for p in theme.rglob("*") if p.is_file())


def properties(path: Path) -> dict[str, str]:
    """A .properties file's keys and values, as the theme's write them (key=value a line, and
    comments)."""
    found = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith(("#", "!")):
            key, _, value = line.partition("=")
            found[key.strip()] = value.strip()
    return found


def block(css: str, start: int) -> str:
    """What is between the brace at or after ``start`` and the brace that closes it."""
    i = j = css.index("{", start) + 1
    depth = 1
    while depth:
        depth += {"{": 1, "}": -1}.get(css[j], 0)
        j += 1
    return css[i:j - 1]


def custom_properties(declarations: str) -> dict[str, str]:
    return {m.group(1): " ".join(m.group(2).split()) for m in re.finditer(r"(--[\w-]+)\s*:\s*([^;]+);", declarations)}


def schemes(css: str) -> dict[str, dict[str, str]]:
    """A stylesheet's variables, light (its first ``:root``) and dark (those of its
    ``:root[data-theme="dark"]``, the dark theme chosen or by default, over them)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    light = custom_properties(block(css, css.index(":root")))
    dark = custom_properties(block(css, css.index(':root[data-theme="dark"]')))
    return {"light": light, "dark": {**light, **dark}}


def contrast(a: str, b: str) -> float:
    """WCAG's contrast ratio of two colours written #rrggbb."""
    def luminance(colour: str) -> float:
        channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def bash(script: str, tmp: Path, **env: str) -> subprocess.CompletedProcess:
    """``script`` after env.sh, with a state folder of the test's own."""
    environment = {k: v for k, v in os.environ.items() if not k.startswith(("AUDIOCOOL_", "KUBECONFIG", "DOCKER_", "KIND"))}
    environment.update({"AUDIOCOOL_KIND_STATE": str(tmp / "state"), "AUDIOCOOL_DOCKER_GPU_DIR": str(tmp / "docker-gpu"),
                        "KIND": "/bin/false", **env})
    return subprocess.run(["bash", "-c", f'source "{KIND}/env.sh"\n{script}'], env=environment, capture_output=True, text=True, timeout=60)


def theme_copy(tmp: Path) -> Path:
    copy = tmp / "themes" / "audiocool"
    shutil.copytree(THEME, copy)
    return copy


def sum_of(tmp: Path, theme: Path) -> str:
    done = bash(f'THEME_DIR="{theme}"\ntheme_sum', tmp)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


# ---------------------------------------------------------------------------------------------
# The theme


def test_the_theme_is_keycloak_v2s_pages_with_a_stylesheet_and_icon_of_its_own():
    settings = properties(LOGIN / "theme.properties")
    assert settings["parent"] == "keycloak.v2"
    # keycloak.v2's stylesheet first, which a theme's own list would otherwise leave out, then its own.
    assert settings["styles"].split() == ["css/styles.css", "css/audiocool.css"]
    assert settings["favicons"] == "img/icon.svg" and (LOGIN / "resources" / "img" / "icon.svg").is_file()
    # The icons it names in place of Font Awesome's are drawn by its stylesheet.
    css = THEME_CSS.read_text()
    named = {c for value in settings.values() for c in value.split() if c.startswith("ac-")}
    assert named and all(re.search(rf"\.{re.escape(c)}\b", css) for c in named), named
    # No template of its own: the pages are keycloak.v2's, with the ids the proxy's sign-in and the
    # checks rely on (kc-form-login, username, password, kc-login, kc-logout) as they are.
    assert not list(THEME.rglob("*.ftl"))
    assert {p.name for p in THEME.iterdir()} == {"login"}


def test_the_themes_colours_and_type_are_the_apps_light_and_dark():
    app_css = re.sub(r"/\*.*?\*/", "", (APP_STATIC / "app.css").read_text(), flags=re.S)
    app = schemes(app_css)
    theme = schemes(THEME_CSS.read_text())
    # The app's dark for the system's setting (when that is chosen) is its dark theme's.
    media = app_css.index("@media (prefers-color-scheme: dark)")
    assert custom_properties(block(app_css, app_css.index(':root:not([data-theme="light"])', media))) == \
        custom_properties(block(app_css, app_css.index(':root[data-theme="dark"]')))
    for scheme in ("light", "dark"):
        ours, apps = theme[scheme], app[scheme]
        assert set(APP_NAMES) <= set(ours) and set(APP_NAMES) <= set(apps), scheme
        shared = [name for name in ours if name in apps]
        assert {n: ours[n] for n in shared} == {n: apps[n] for n in shared}, scheme
        assert set(ours) - set(apps) == THEME_ONLY, scheme
    # The dark ones are not the light ones (the dark block is read, not passed over).
    assert theme["dark"]["--bg"] != theme["light"]["--bg"]


def test_the_pages_are_dark_unless_light_or_the_system_was_chosen_by_the_themes_script_not_keycloaks():
    settings = properties(LOGIN / "theme.properties")
    # keycloak.v2's own choice, from the system's setting alone, is off, and the theme's script is
    # the theme's own file.
    assert settings["darkMode"] == "false"
    assert settings["scripts"].split() == ["js/theme.js"] and THEME_JS.is_file()
    css = re.sub(r"/\*.*?\*/", "", THEME_CSS.read_text(), flags=re.S)
    assert "prefers-color-scheme" not in css and ':root[data-theme="dark"]' in css
    js = THEME_JS.read_text()
    # It reads the app's choice and nothing else, and fetches nothing.
    assert re.findall(r"localStorage\.(\w+)", js) == ["getItem"] and "\"ac-theme\"" in js
    assert not re.search(r"\b(fetch|XMLHttpRequest|WebSocket|EventSource|import|sendBeacon|cookie)\b", js)
    assert "pf-v5-theme-dark" in js and "prefers-color-scheme: dark" in js


def test_a_fields_edge_stands_out_from_the_card_at_wcags_3_to_1_light_and_dark():
    # (The app's own edge, --border, is too faint for that: why the theme has one of its own.)
    theme = schemes(THEME_CSS.read_text())
    for scheme in ("light", "dark"):
        assert contrast(theme[scheme]["--field-edge"], theme[scheme]["--bg-elev"]) >= 3.0, scheme
        assert contrast(theme[scheme]["--border"], theme[scheme]["--bg-elev"]) < 3.0, scheme


def test_the_themes_icon_is_the_apps():
    assert (LOGIN / "resources" / "img" / "icon.svg").read_bytes() == (APP_STATIC / "icon.svg").read_bytes()


def test_the_theme_loads_no_font_and_nothing_from_another_address():
    css = re.sub(r"/\*.*?\*/", "", THEME_CSS.read_text(), flags=re.S)
    assert "@import" not in css and "@font-face" not in css
    targets = [next(g for g in m.groups() if g is not None)
               for m in re.finditer(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^)'"\s]*))\s*\)""", css)]
    assert targets
    for target in targets:
        if target.startswith("data:"):
            continue
        assert not re.match(r"[a-zA-Z][\w+.-]*:|//", target), target
        assert (THEME_CSS.parent / target).resolve().is_file(), target
    # The only address in any of its files is SVG's namespace, which is a name and not fetched.
    for name in theme_files():
        text = (THEME / name).read_text(encoding="utf-8")
        assert set(re.findall(r"https?://[^\s'\")]+", text)) <= {"http://www.w3.org/2000/svg"}, name
    # Its one script is a file of its own (above).
    assert properties(LOGIN / "theme.properties")["scripts"] == "js/theme.js"


def test_the_words_name_audiocool_and_never_the_realm():
    words = properties(LOGIN / "messages" / "messages_en.properties")
    # The tab's title and the name above the form, which Keycloak's own words make the realm's.
    assert words["loginTitle"] == "Sign in to AudioCool" and words["loginTitleHtml"] == "AudioCool"
    assert "AudioCool" in words["logoutConfirmTitle"] and "AudioCool" in words["frontchannel-logout.title"]
    assert not [key for key, value in words.items() if re.search(r"\{\d\}", value)]
    # Nothing of the theme says demo, the kind realm's name.
    for name in theme_files():
        assert not re.search(r"demo", (THEME / name).read_text(encoding="utf-8"), re.I), name


# ---------------------------------------------------------------------------------------------
# The JAR, for a Keycloak of a site's own


@pytest.mark.parametrize("python", PYTHONS)
def test_the_jar_holds_the_theme_as_keycloak_reads_one_and_the_same_folder_makes_the_same_jar(tmp_path, python):
    for name in ("a.jar", "b.jar"):
        done = subprocess.run([python, "-I", str(REPO / "deploy" / "keycloak" / "theme-jar.py"), "--out", str(tmp_path / name)],
                              capture_output=True, text=True, timeout=60, cwd=tmp_path)
        assert done.returncode == 0, done.stderr
    jar_bytes = (tmp_path / "a.jar").read_bytes()
    assert jar_bytes == (tmp_path / "b.jar").read_bytes()
    assert f"SHA-256 {hashlib.sha256(jar_bytes).hexdigest()}" in done.stdout
    with zipfile.ZipFile(tmp_path / "a.jar") as jar:
        assert json.loads(jar.read("META-INF/keycloak-themes.json")) == {"themes": [{"name": "audiocool", "types": ["login"]}]}
        held = {n.removeprefix("theme/audiocool/"): jar.read(n) for n in jar.namelist() if n.startswith("theme/")}
        assert held == {name: (THEME / name).read_bytes() for name in theme_files()}
        assert set(jar.namelist()) - {f"theme/audiocool/{n}" for n in held} == {"META-INF/MANIFEST.MF", "META-INF/keycloak-themes.json"}
        # Nothing of the machine it was made on: one date, one mode.
        assert {(i.date_time, i.external_attr >> 16) for i in jar.infolist()} == {((1980, 1, 1, 0, 0, 0), 0o100644)}


# ---------------------------------------------------------------------------------------------
# The kind harness: a ConfigMap of the theme's files, mounted at their paths, and the theme's sum


def test_theme_files_lists_every_file_of_the_theme(tmp_path):
    done = bash("theme_files", tmp_path)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == theme_files()


def test_the_themes_sum_changes_with_its_files_and_only_with_them(tmp_path):
    theme = theme_copy(tmp_path)
    first = sum_of(tmp_path, theme)
    assert re.fullmatch(r"[0-9a-f]{16}", first) and sum_of(tmp_path, THEME) == first
    css = theme / "login" / "resources" / "css" / "audiocool.css"
    # A file's date and mode are not the theme.
    os.utime(css, (0, 0))
    css.chmod(0o600)
    assert sum_of(tmp_path, theme) == first
    # Its contents are.
    kept = css.read_bytes()
    css.write_bytes(kept + b"\n/* another word */\n")
    assert sum_of(tmp_path, theme) != first
    css.write_bytes(kept)
    assert sum_of(tmp_path, theme) == first
    # And which files it has, by their paths.
    extra = theme / "login" / "messages" / "messages_de.properties"
    extra.write_text("loginTitle=Anmelden bei AudioCool\n")
    assert sum_of(tmp_path, theme) != first
    extra.unlink()
    (theme / "login" / "resources" / "img" / "icon.svg").rename(theme / "login" / "resources" / "img" / "logo.svg")
    assert sum_of(tmp_path, theme) != first


@pytest.mark.parametrize("keep", ["", "/data/keep"])
def test_keycloaks_pod_has_every_file_of_the_theme_at_its_path_and_the_themes_sum(tmp_path, keep):
    done = bash("keycloak_manifest 0123abcd", tmp_path, **({"AUDIOCOOL_KIND_KEEP": keep} if keep else {}))
    assert done.returncode == 0, done.stderr
    (deployment,) = [o for o in yaml.safe_load_all(done.stdout) if o and o["kind"] == "Deployment"]
    pod = deployment["spec"]["template"]["spec"]
    (volume,) = [v for v in pod["volumes"] if v["name"] == "theme"]
    assert volume["configMap"]["name"] == "keycloak-theme"
    assert volume["configMap"]["items"] == [{"key": name.replace("/", "__"), "path": name} for name in theme_files()]
    assert {"name": "theme", "mountPath": "/opt/keycloak/themes/audiocool", "readOnly": True} in pod["containers"][0]["volumeMounts"]
    annotations = deployment["spec"]["template"]["metadata"]["annotations"]
    assert annotations == {"audiocool.test/realm": "0123abcd", "audiocool.test/theme": sum_of(tmp_path, THEME)}


def test_the_configmap_takes_every_file_of_the_theme_under_its_path_with_two_underscores_for_each_slash(tmp_path):
    # (k, the kubectl of the cluster's own context, as a stand-in that prints what it is given.)
    done = bash("k() { printf '%s\\n' \"$@\"; }\ntheme_configmap", tmp_path)
    assert done.returncode == 0, done.stderr
    args = done.stdout.splitlines()
    assert args[:5] == ["-n", "keycloak", "create", "configmap", "keycloak-theme"] and args[-3:] == ["--dry-run=client", "-o", "yaml"]
    given = [a.removeprefix("--from-file=").split("=", 1) for a in args[5:-3]]
    assert [key for key, _ in given] == [name.replace("/", "__") for name in theme_files()]
    assert [Path(path).resolve() for _, path in given] == [(THEME / name).resolve() for name in theme_files()]


@pytest.mark.skipif(shutil.which("kubectl") is None, reason="no kubectl here")
def test_kubectls_configmap_holds_each_file_of_the_theme_as_it_is(tmp_path):
    done = bash('k() { kubectl "$@"; }\ntheme_configmap', tmp_path)
    assert done.returncode == 0, done.stderr
    made = yaml.safe_load(done.stdout)
    held = {**{k: v.encode() for k, v in (made.get("data") or {}).items()},
            **{k: base64.b64decode(v) for k, v in (made.get("binaryData") or {}).items()}}
    assert held == {name.replace("/", "__"): (THEME / name).read_bytes() for name in theme_files()}


@pytest.mark.parametrize("name", ["login/resources/css/a b.css", "login/resources/css/x__y.css", "login/.hidden",
                                  "login/resources/css/audiocool.css~", "login/-x.css"])
def test_a_file_the_configmap_couldnt_keep_under_its_own_path_stops_up_saying_which(tmp_path, name):
    theme = theme_copy(tmp_path)
    (theme / name).write_text("x")
    for step in ("theme_files", "theme_sum", "theme_configmap", "keycloak_manifest 0123abcd"):
        done = bash(f'k() {{ echo kubectl was run; }}\nTHEME_DIR="{theme}"\n{step}', tmp_path)
        assert done.returncode != 0 and f"The theme's file {theme}/{name} can't go in" in done.stderr, step
        assert "kubectl was run" not in done.stdout and "kind: Deployment" not in done.stdout, step


def test_no_theme_stops_up_saying_where_it_looked(tmp_path):
    (tmp_path / "empty").mkdir()
    done = bash(f'THEME_DIR="{tmp_path / "empty"}"\nkeycloak_manifest 0123abcd', tmp_path)
    assert done.returncode != 0 and f"No login theme at {tmp_path / 'empty'}" in done.stderr


def test_up_makes_the_themes_configmap_before_keycloaks_pod_which_mounts_it():
    up = (KIND / "up.sh").read_text()
    made = "theme_configmap | k apply -f -"
    assert up.count(made) == 1
    assert (up.index('say "Keycloak, realm') < up.index(made) < up.index('keycloak_manifest "$realm_sum" | k apply -f -')
            < up.index("k -n keycloak rollout status deployment/keycloak"))
