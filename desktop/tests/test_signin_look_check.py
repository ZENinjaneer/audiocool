"""The judgements tools/signin_look_check.py makes of Keycloak's sign-in pages in a browser, on
values in the forms Chrome computes them: the app's colours, read from app.css, light and dark;
colours as Chrome gives them; WCAG's contrast; the ring round a field the keyboard is in, as its
transition leaves it; the fonts of a font list; and where a page names the realm. (The pages
themselves need a Keycloak and Chrome: the tool's own run.)"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import signin_look_check as look  # noqa: E402


def test_the_apps_colours_are_read_light_and_dark_the_dark_over_the_light():
    # The dark ones are the app's dark theme's (chosen, or by default), not those it takes from the
    # system's setting when that is chosen (the same in app.css, which test_keycloak_theme checks).
    css = (':root {\n  --bg: #fff;\n  /* a word */\n  --font: a, "b c";\n}\n'
           '@media (prefers-color-scheme: dark) {\n  :root:not([data-theme="light"]) {\n    --bg: #000;\n  }\n}\n'
           ':root[data-theme="dark"] { --bg: #111; }\n')
    assert look.app_variables(css) == {"light": {"--bg": "#fff", "--font": 'a, "b c"'},
                                       "dark": {"--bg": "#111", "--font": 'a, "b c"'}}
    # The app's own: each colour the check compares is there, light and dark, and one it can read.
    colours = look.app_variables(look.APP_CSS.read_text())
    for scheme in ("light", "dark"):
        for name in ("--bg", "--bg-elev", "--text", "--muted", "--accent", "--on-accent", "--accent-text", "--err"):
            assert look.rgb(colours[scheme][name])[3] == 1.0, (scheme, name)
    assert colours["light"]["--bg"] != colours["dark"]["--bg"] and colours["light"]["--font"] == colours["dark"]["--font"]


def test_colours_are_read_in_each_form_chrome_gives_them():
    assert look.rgb("#4f5bd5") == (79, 91, 213, 1.0) and look.rgb("#fff") == (255, 255, 255, 1.0)
    assert look.rgb("rgb(79, 91, 213)") == (79.0, 91.0, 213.0, 1.0)
    assert look.rgb("rgba(0, 0, 0, 0.5)")[3] == 0.5 and look.rgb("rgb(0 0 0 / 25%)")[3] == 0.25
    r, g, b, a = look.rgb("color(srgb 0.309804 0.356863 0.835294 / 0.28)")
    assert (round(r), round(g), round(b), a) == (79, 91, 213, 0.28)
    assert look.same_colour("rgb(79, 91, 213)", "#4f5bd5") and not look.same_colour("rgb(79, 91, 216)", "#4f5bd5")
    assert not look.same_colour("rgba(79, 91, 213, 0.5)", "#4f5bd5")
    with pytest.raises(ValueError):
        look.rgb("oklab(0.5 0 0)")


def test_contrast_is_wcags_with_a_see_through_colour_as_it_looks_over_what_is_behind_it():
    assert look.contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert look.contrast("#767676", "#ffffff") == pytest.approx(4.54, abs=0.01)
    assert look.contrast("#ffffff", "#767676") == pytest.approx(4.54, abs=0.01)
    assert look.contrast("rgba(0, 0, 0, 0)", "#ffffff") == pytest.approx(1.0)


def test_the_ring_round_a_field_is_read_as_its_transition_leaves_it():
    assert look.ring("none") == (0.0, 0.0) and look.ring("") == (0.0, 0.0)
    # Settled, as Chrome computes the theme's ring (color-mix of the accent, 3px).
    assert look.ring("color(srgb 0.309804 0.356863 0.835294 / 0.28) 0px 0px 0px 3px") == (0.28, 3.0)
    assert look.ring("rgba(79, 91, 213, 0.28) 0px 0px 0px 3px") == (0.28, 3.0)
    # Where the transition starts, and part of the way, as Chrome gave them before the check waited.
    assert look.ring("oklab(0 0 0 / 0) 0px 0px 0px 0px") == (0.0, 0.0)
    alpha, spread = look.ring("oklab(0.531552 0.012927 -0.185075 / 0.248466) 0px 0px 0px 2.66213px")
    assert 0 < alpha < 0.28 and 2 < spread < 3


def test_a_font_list_is_read_as_its_names():
    assert look.fonts('ui-sans-serif, system-ui, "Segoe UI", Roboto') == ["ui-sans-serif", "system-ui", "segoe ui", "roboto"]


def test_a_page_that_names_the_realm_is_found_out():
    assert look.realm_named("Sign in to AudioCool", "demo") == []
    # A realm called audiocool may be shown under the app's name, never as its own.
    assert look.realm_named("Sign in to AudioCool", "audiocool") == []
    assert look.realm_named("Sign in to audiocool", "audiocool")
    assert look.realm_named("Sign in to demo", "demo") and look.realm_named("DEMO", "audiocool")
    # A domain or an address with the realm's name in it is a domain's, not the realm's.
    assert look.realm_named("Use your address at audiocool.test.", "audiocool") == []
    assert look.realm_named("pat@audiocool.test", "audiocool") == []
    assert look.realm_named("Welcome to audiocool.", "audiocool") and look.realm_named("the audiocool realm", "audiocool")
    assert look.realm_named("Welcome to team-a", "team-a")
