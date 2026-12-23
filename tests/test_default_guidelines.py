"""The default guideline docs in the rnfab package: shipped, in step with this repo's docs, and free of this repo."""

import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from rnfab.validate import split_sections

# A doc longer than this starts with a contents list.
CONTENTS_THRESHOLD_LINES = 100
ROOT = Path(__file__).resolve().parent.parent
DEFAULTS = ROOT / "rnfab/guidelines"
OWN_DOCS = ROOT / "docs/guidelines"
NAMES = ("commit-conventions.md", "documentation-style.md", "review-policy.md", "task-style.md", "testing.md")
# Text that only makes sense in this repo: docs a using repo doesn't get, and the rules for testing skills.
THIS_REPO_ONLY = ("architecture.md", "code-style.md", "roles.md", "skill-authoring", "skills/", "test_plugin_layout")
# Paths a doc names that no repo has at the start: the diagram files the `draw` skill creates.
CREATED_BY_WORK = ("docs/diagrams/excalidraw/<name>.excalidraw", "docs/diagrams/svg/<name>.svg")
ANSWERS = {
    "format_command": "",
    "kaneo": {"project_slug": "EX", "url": "https://kaneo.example.com", "workspace_id": "workspace-1"},
    "lint_command": "",
    "outline": {"url": "https://outline.example.com"},
    "test_command": "",
}


def differing_sections(default_text, own_text):
    """Return the names of the `## ` sections that both texts have, and that differ."""
    default, own = split_sections(default_text), split_sections(own_text)
    shared = default.keys() & own.keys()
    return sorted(name for name in shared if default[name].strip() != own[name].strip())


def without_own_sections_in_contents(default_text, own_text):
    """Return this repo's doc without the Contents entries for sections only it has, so Contents compares."""
    own_only = split_sections(own_text).keys() - split_sections(default_text).keys()
    lines, in_contents = [], False
    for line in own_text.splitlines():
        if line.startswith("## "):
            in_contents = line[3:].strip() == "Contents"
        if not (in_contents and line.startswith("* ") and line[2:].strip() in own_only):
            lines.append(line)
    return "\n".join(lines)


def paths_named_in(text):
    """Return each inline code span in the text that names a file or folder."""
    spans = re.findall(r"`([^`\n]+)`", text)
    return sorted(
        {
            span
            for span in spans
            if re.fullmatch(r"[\w.<>/-]+", span) and ("/" in span or span.endswith((".md", ".toml")))
        }
    )


def test_the_package_holds_exactly_the_five_defaults():
    assert sorted(path.name for path in DEFAULTS.glob("*.md")) == list(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_every_shared_section_is_the_same_in_the_default_and_this_repos_doc(name):
    default, own = (DEFAULTS / name).read_text(), (OWN_DOCS / name).read_text()

    assert differing_sections(default, without_own_sections_in_contents(default, own)) == []


@pytest.mark.parametrize("name", NAMES)
def test_the_comparison_names_the_section_when_one_shared_line_is_changed(name):
    default = (DEFAULTS / name).read_text()
    sections = split_sections(default)
    section = next(iter(sections))
    line = next(line for line in sections[section].splitlines() if line.strip())
    changed = default.replace(line, f"{line} (changed)", 1)

    assert differing_sections(default, changed) == [section]


def test_the_comparison_includes_the_contents_section():
    default = "## Contents\n\n* A\n\n## A\n\ntext\n"
    own = "## Contents\n\n* A\n* B\n\n## A\n\ntext\n"

    assert differing_sections(default, own) == ["Contents"]


@pytest.mark.parametrize("name", NAMES)
def test_a_long_default_starts_with_contents_that_lists_its_sections_in_order(name):
    text = (DEFAULTS / name).read_text()
    headings = list(split_sections(text))
    if len(text.splitlines()) <= CONTENTS_THRESHOLD_LINES:
        pytest.skip("short enough to need no contents list")

    entries = re.findall(r"^\* (.+)$", split_sections(text)["Contents"], re.MULTILINE)
    assert headings[0] == "Contents"
    assert entries == headings[1:]


def test_the_comparison_ignores_a_heading_inside_a_code_block():
    own = "## Same\n\ntext\n\n```markdown\n## Template\n```\n"
    default = "## Same\n\ntext\n\n```markdown\n## Other template\n```\n"

    assert differing_sections(default, own) == ["Same"]


@pytest.mark.parametrize("name", NAMES)
def test_a_default_names_nothing_that_only_this_repo_has(name):
    text = (DEFAULTS / name).read_text()

    assert [term for term in THIS_REPO_ONLY if term in text] == []


def test_every_path_a_default_names_exists_in_a_newly_set_up_repo_or_is_made_by_work(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet", "-b", "rnfab-setup"], check=True, cwd=repo)
    subprocess.run(
        [sys.executable, "-m", "rnfab", "setup", "files", "--json", json.dumps(ANSWERS)],
        capture_output=True,
        check=True,
        cwd=repo,
        stdin=subprocess.DEVNULL,
        text=True,
    )
    missing = []
    for name in NAMES:
        for path in paths_named_in((DEFAULTS / name).read_text()):
            exists = (repo / path).exists() or (repo / "docs/guidelines" / path).exists()
            if not exists and path not in CREATED_BY_WORK:
                missing.append(f"{name}: {path}")

    assert missing == []


def test_the_built_package_holds_the_five_docs_unchanged(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    shutil.copy(ROOT / "pyproject.toml", source)
    shutil.copytree(ROOT / "rnfab", source / "rnfab", ignore=shutil.ignore_patterns("__pycache__"))
    output = tmp_path / "wheel"

    build = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "--quiet", "--wheel-dir", str(output), str(source)],
        capture_output=True,
        check=False,
        stdin=subprocess.DEVNULL,
        text=True,
        timeout=300,
    )

    assert build.returncode == 0, build.stderr
    with zipfile.ZipFile(next(output.glob("*.whl"))) as wheel:
        files = {name: wheel.read(name).decode() for name in wheel.namelist() if name.startswith("rnfab/guidelines/")}
    assert sorted(files) == [f"rnfab/guidelines/{name}" for name in NAMES]
    for name in NAMES:
        assert files[f"rnfab/guidelines/{name}"] == (DEFAULTS / name).read_text()
