"""The documentation holds together.

The pages were once three files of thousands of lines each. They are short pages now, each with one
job, and these tests keep them so: every relative link leads to a file and a section that exist,
every page under ``docs/`` is on the map (``docs/README.md``), no page has grown past what anybody
reads, and a document or section that the code names is there. ``docs/README.md``, "How these pages
are kept", says what goes where.

They also keep what makes a page quick to read on GitHub: a page shows a few screens and folds the
rest (``<details>``), a fold leaves its heading outside so that links still land on it, every
picture is there and says what it shows, each diagram is of a kind GitHub draws, and every figure
is drawn from the numbers of the record (``docs/figures/draw.py``). None of it needs a browser or
the network.
"""
import importlib.util
import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"

pytestmark = pytest.mark.skipif(not (DOCS / "README.md").is_file(), reason="the desktop's folder without the repository's docs")

#: Folders that hold no documentation and no code of ours.
SKIPPED = {".git", ".claude", ".venv", ".cache", ".gradle", ".idea", ".pytest_cache", "__pycache__", "build", "node_modules", "data"}
#: The most lines a page may have. The record of what was tested (docs/evaluation/) is kept whole,
#: entry by entry, and has no limit; its front page, like every other page, does.
LONGEST = 450
LONGEST_README = {"README.md": 170, "desktop/README.md": 120, "deploy/helm/audiocool/README.md": 120, "deploy/airgap/README.md": 60}
#: The most lines a page may show before anything is opened, outside its folded sections: about four
#: screens. What a reader does not need on first sight is folded. The pages allowed more, each with
#: its reason (no more than three may be):
SHOWN = 220
SHOWN_ALLOWED = {}
#: The kinds of Mermaid diagram the pages use; GitHub draws both in light and dark.
DIAGRAMS = ("flowchart", "sequenceDiagram")
#: What a writer leaves where a figure or a screenshot is still to come. None may be left.
PLACEHOLDER = re.compile(r"<!--\s*(?:FIGURE|SHOT)\s*:")
#: Code and configuration whose comments and messages name pages.
CODE = {".py", ".js", ".kt", ".kts", ".sh", ".yaml", ".yml", ".toml", ".txt", ".html", ".tpl", ".properties", ".cfg"}
CODE_NAMES = {"Dockerfile", "NOTICE"}


def walk(top: Path):
    for folder, names, files in os.walk(top):
        names[:] = [n for n in names if n not in SKIPPED]
        for name in files:
            yield Path(folder) / name


def pages() -> list:
    """The documentation: the READMEs, CLAUDE.md and everything under docs/. The README that goes
    into the airgap package is left out: its links are the package's, not this repository's."""
    found = [ROOT / "README.md", ROOT / "CLAUDE.md", *[p for p in walk(DOCS) if p.suffix == ".md"]]
    for top in ("desktop", "deploy", "updater", "app"):
        found += [p for p in walk(ROOT / top) if p.name == "README.md"]
    return sorted(p for p in found if p.is_file())


def slug(title: str) -> str:
    """The anchor GitHub gives a heading."""
    title = re.sub(r"`([^`]*)`", r"\1", title)
    title = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", title)
    return re.sub(r"[^\w\- ]", "", title.strip().lower()).replace(" ", "-")


def headings(page: Path) -> list:
    out, fenced = [], False
    for line in page.read_text(encoding="utf-8").split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        found = None if fenced else re.match(r"^#{1,6} (.+?)\s*$", line)
        if found:
            out.append(found.group(1))
    return out


def anchors(page: Path) -> set:
    seen, out = {}, set()
    for title in headings(page):
        name = slug(title)
        out.add(name if name not in seen else f"{name}-{seen[name]}")
        seen[name] = seen.get(name, 0) + 1
    return out


def links(page: Path) -> list:
    text = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.S)
    text = re.sub(r"`[^`\n]*`", "", text)
    found = re.findall(r"\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)", text) + re.findall(r"""(?:href|src)=["']([^"']+)["']""", text)
    return [target for target in found if not re.match(r"^(?:https?:|mailto:)", target)]


def test_every_relative_link_leads_somewhere():
    broken = []
    for page in pages():
        for target in links(page):
            path, _, anchor = target.partition("#")
            there = page if not path else (page.parent / path).resolve()
            if not there.exists():
                broken.append(f"{page.relative_to(ROOT)}: no file {target}")
            elif anchor and there.suffix == ".md" and anchor not in anchors(there):
                broken.append(f"{page.relative_to(ROOT)}: no section {target}")
    assert broken == []


def test_every_page_is_on_the_map():
    on_the_map = {(DOCS / target.partition("#")[0]).resolve() for target in links(DOCS / "README.md")}
    missing = [p.relative_to(ROOT).as_posix() for p in walk(DOCS) if p.suffix == ".md" and p != DOCS / "README.md" and p.resolve() not in on_the_map]
    assert missing == []
    # And the READMEs people land on lead to the map.
    for readme in ("README.md", "desktop/README.md", "deploy/helm/audiocool/README.md"):
        targets = {(ROOT / readme).parent.joinpath(t.partition("#")[0]).resolve() for t in links(ROOT / readme)}
        assert (DOCS / "README.md").resolve() in targets, readme


def test_no_page_has_grown_too_long():
    too_long = {}
    for page in pages():
        name = page.relative_to(ROOT).as_posix()
        if name.startswith("docs/evaluation/") or name == "CLAUDE.md":
            continue
        most = LONGEST_README.get(name, LONGEST)
        lines = page.read_text(encoding="utf-8").count("\n")
        if lines > most:
            too_long[name] = (lines, most)
    assert too_long == {}, "split the page, or say it shorter (docs/README.md, \"How these pages are kept\")"


def test_a_page_starts_with_its_title_and_goes_no_deeper_than_three_levels():
    wrong = []
    for page in pages():
        name = page.relative_to(ROOT).as_posix()
        if not name.startswith("docs/") or name.startswith("docs/evaluation/"):
            continue
        text = page.read_text(encoding="utf-8")
        if not text.startswith("# "):
            wrong.append(f"{name}: does not start with its title")
        if re.search(r"^#{4,} ", re.sub(r"```.*?```", "", text, flags=re.S), flags=re.M):
            wrong.append(f"{name}: a heading deeper than ###")
    assert wrong == []


def masked(text: str) -> str:
    """The page with its code blanked out, line for line: fenced blocks and inline spans, so that a
    `<details>` or a `#` shown as an example is not taken for the real thing."""
    blank = lambda found: re.sub(r"[^\n]", " ", found.group(0))
    text = re.sub(r"^[ \t]*```.*?^[ \t]*```[^\n]*$", blank, text, flags=re.S | re.M)
    return re.sub(r"`[^`\n]*`", blank, text)


def folds(text: str) -> list:
    """Where each folded section (<details>) starts and ends in the text; a fold inside another is
    part of the outer one. A fold left open, or closed twice, is a ValueError."""
    spans, depth, start = [], 0, 0
    code = masked(text)
    for tag in re.finditer(r"</?details\b[^>]*>", code):
        line = code.count("\n", 0, tag.start()) + 1
        if tag.group(0).startswith("</"):
            if depth == 0:
                raise ValueError(f"line {line}: </details> with no <details> open")
            depth -= 1
            if depth == 0:
                spans.append((start, tag.end()))
        else:
            if depth == 0:
                start = tag.start()
            depth += 1
    if depth:
        raise ValueError("a <details> that is never closed")
    return spans


def shown_lines(text: str) -> int:
    """The lines a reader sees before opening anything."""
    hidden = sum(text.count("\n", 0, end) - text.count("\n", 0, start) + 1 for start, end in folds(text))
    return len(text.splitlines()) - hidden


def test_a_page_shows_a_few_screens_and_folds_the_rest():
    assert len(SHOWN_ALLOWED) <= 3, "fold more of the longest pages instead of allowing them more"
    too_long = {}
    for page in pages():
        name = page.relative_to(ROOT).as_posix()
        if name == "CLAUDE.md":
            continue
        try:
            shown = shown_lines(page.read_text(encoding="utf-8"))
        except ValueError:
            continue  # test_a_fold_leaves_its_heading_outside_and_renders says so
        most = SHOWN_ALLOWED.get(name, (SHOWN, ""))[0]
        if shown > most:
            too_long[name] = (shown, most)
    assert too_long == {}, "fold what a reader does not need on first sight (docs/README.md, \"How these pages are kept\")"


def test_a_fold_leaves_its_heading_outside_and_renders():
    """A heading inside a fold is hidden from the links that lead to it, so the heading stays above
    the <details> and only the body folds. And GitHub reads the Markdown in a fold only after a
    blank line: <details><summary>What it holds</summary>, a blank line, the Markdown."""
    wrong = []
    for page in pages():
        name = page.relative_to(ROOT).as_posix()
        text = page.read_text(encoding="utf-8")
        try:
            spans = folds(text)
        except ValueError as e:
            wrong.append(f"{name}: {e}")
            continue
        code = masked(text)
        for start, end in spans:
            for heading in re.finditer(r"^#{1,6} .*$", code[start:end], flags=re.M):
                wrong.append(f"{name}:{code.count(chr(10), 0, start + heading.start()) + 1}: a heading inside a fold")
        for tag in re.finditer(r"<details\b[^>]*>", code):
            if not re.match(r"[ \t]*\n?[ \t]*<summary\b[^>]*>[^\n]*?</summary>[ \t]*\n[ \t]*\n", code[tag.end():]):
                wrong.append(f"{name}:{code.count(chr(10), 0, tag.start()) + 1}: a fold without <summary>...</summary> and a blank line after it")
    assert wrong == []


def attributes(tag: str) -> dict:
    return {key.lower(): value for key, value in re.findall(r"""([\w-]+)\s*=\s*["']([^"']*)["']""", tag)}


def test_every_picture_is_there_and_says_what_it_shows():
    """Every image a page shows is a file that exists and has words for those who cannot see it
    (`alt`), and a picture drawn for both themes (<picture>) has both its files, the dark one for
    GitHub's dark theme. Only a small decoration (an icon, at most 100 px wide) may have an empty alt."""
    wrong = []
    for page in pages():
        name = page.relative_to(ROOT).as_posix()
        text = masked(page.read_text(encoding="utf-8"))
        there = lambda target: target.startswith(("http://", "https://")) or (page.parent / target.partition("#")[0]).resolve().is_file()
        for picture in re.finditer(r"<picture>(.*?)</picture>", text, flags=re.S):
            line = text.count("\n", 0, picture.start()) + 1
            imgs = [attributes(t) for t in re.findall(r"<img\b[^>]*>", picture.group(1))]
            dark = [attributes(t).get("srcset", "") for t in re.findall(r"<source\b[^>]*>", picture.group(1))
                    if "prefers-color-scheme: dark" in attributes(t).get("media", "")]
            if len(imgs) != 1 or len(dark) != 1:
                wrong.append(f"{name}:{line}: a <picture> needs one <source> for the dark theme and one <img>")
                continue
            src, srcset = imgs[0].get("src", ""), dark[0].split(",")[0].split()[0] if dark[0].strip() else ""
            if not srcset or not there(srcset):
                wrong.append(f"{name}:{line}: no file {srcset or '(no srcset)'}")
            if "-light." in src and srcset != src.replace("-light.", "-dark."):
                wrong.append(f"{name}:{line}: the dark picture of {src} is {srcset}")
        for tag in re.finditer(r"<img\b[^>]*>", text):
            line, img = text.count("\n", 0, tag.start()) + 1, attributes(tag.group(0))
            if not img.get("src") or not there(img["src"]):
                wrong.append(f"{name}:{line}: no file {img.get('src', '(no src)')}")
            icon = img.get("width", "").isdigit() and int(img["width"]) <= 100
            if not img.get("alt", "").strip() and not (icon and "alt" in img):
                wrong.append(f"{name}:{line}: an image without its alt: {img.get('src', '')}")
        for alt, target in re.findall(r"!\[([^\]]*)\]\(([^)\s]+)", text):
            if not alt.strip():
                wrong.append(f"{name}: an image without its alt: {target}")
            if not there(target):
                wrong.append(f"{name}: no file {target}")
    assert wrong == []


def test_every_diagram_is_one_github_draws_in_both_themes():
    """GitHub draws a Mermaid diagram as it is, in light and dark: a flowchart or a sequence diagram
    with no colours or styles of the page's own (they would be wrong in one of the two themes). A
    diagram it cannot draw shows as an error box, which no test here can see: render it and look."""
    wrong = []
    for page in pages():
        name = page.relative_to(ROOT).as_posix()
        text = page.read_text(encoding="utf-8")
        for block in re.finditer(r"^[ \t]*```mermaid[ \t]*\n(.*?)^[ \t]*```", text, flags=re.S | re.M):
            line = text.count("\n", 0, block.start()) + 1
            body = [row.strip() for row in block.group(1).splitlines() if row.strip()]
            first = next((row for row in body if not row.startswith("%%") or row.startswith("%%{")), "")
            if not first.startswith(DIAGRAMS):
                wrong.append(f"{name}:{line}: a diagram that is not a flowchart or a sequenceDiagram: {first[:40]}")
            for row in body:
                if re.match(r"(?:style|classDef|class|linkStyle)\s", row) or row.startswith("%%{") or ":::" in row:
                    wrong.append(f"{name}:{line}: colours or styles of its own: {row[:40]}")
    assert wrong == []


def test_every_figure_is_drawn_from_the_record():
    """`docs/figures/draw.py --check`, as a test: each figure's two files are what draw.py writes
    from figures.json, and each number drawn is in the page of the record it is said to come from."""
    script = DOCS / "figures" / "draw.py"
    assert script.is_file()
    spec = importlib.util.spec_from_file_location("audiocool_docs_figures", script)
    draw = importlib.util.module_from_spec(spec)
    # Leave no __pycache__ in docs/figures: nothing there is ignored by git.
    writes, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(draw)
    finally:
        sys.dont_write_bytecode = writes
    assert draw.check() == []


def test_no_figure_or_screenshot_is_left_to_come():
    """A writer marks where a figure or a screenshot is still to come with <!-- FIGURE: id --> or
    <!-- SHOT: name -->; a page is finished when none is left."""
    left = []
    for page in pages():
        text = page.read_text(encoding="utf-8")
        left += [f"{page.relative_to(ROOT).as_posix()}:{text.count(chr(10), 0, m.start()) + 1}" for m in PLACEHOLDER.finditer(text)]
    assert left == []


def code_files():
    for top in ("app/src", "desktop", "deploy", "updater", "tools"):
        if (ROOT / top).is_dir():
            for path in walk(ROOT / top):
                if path.suffix in CODE or path.name in CODE_NAMES:
                    yield path
    yield ROOT / "NOTICE"


#: A page named with one of its sections, as the comments do it: docs/desktop/engines.md, "The hybrid"
#: or docs/desktop/engines.md ("The hybrid").
NAMED = re.compile(r"""((?:[\w.-]+/)+[\w.-]+\.md)(?:,\s*|\s*\(\s*)["“]([^"”]{2,120})["”]""")
PAGE = re.compile(r"""(?<![\w./-])((?:docs|desktop|deploy)/(?:[\w.-]+/)*[\w.-]+\.md)(?![\w-])""")


def test_what_the_code_names_exists():
    """A comment or a message that sends its reader to a page, or to a section of one, sends them
    somewhere. Pages are named from the repository's top (docs/desktop/models.md), so that the
    name means the same wherever it is read."""
    missing = []
    for path in code_files():
        if not path.is_file() or path == Path(__file__).resolve():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        # A comment that runs over several lines is read as one.
        flat = re.sub(r"\n[ \t]*(?:#:?|//|\*|--|<!--)?[ \t]*", " ", text)
        # A name in a message written inside a quoted string: (docs/deploy/operations.md, \"Rename the realm\").
        flat = flat.replace('\\"', '"')
        where = path.relative_to(ROOT).as_posix()
        for page in set(PAGE.findall(flat)):
            if not (ROOT / page).is_file():
                missing.append(f"{where}: no page {page}")
        for page, title in set(NAMED.findall(flat)):
            there = ROOT / page
            if there.is_file() and " ".join(title.split()).lower() not in {" ".join(h.split()).lower() for h in headings(there)}:
                missing.append(f"{where}: {page} has no section \"{title}\"")
    assert missing == []


def test_the_record_names_its_data_and_its_marks():
    """What was tested (docs/EVALUATION.md) starts from data anyone can fetch: its front page links
    out to every data set, and every page of the record leads back to the front page, where the
    marks are explained."""
    front = (DOCS / "EVALUATION.md").read_text(encoding="utf-8")
    assert len(re.findall(r"\]\(https?://", front)) >= 5
    for page in sorted((DOCS / "evaluation").glob("*.md")):
        assert "(../EVALUATION.md" in page.read_text(encoding="utf-8"), page.name
        assert f"evaluation/{page.name}" in front, page.name
