"""`rnfab guidelines`: a repo's guideline docs compared with the defaults, and each decision recorded."""

import contextlib
import io
import json
import subprocess

import pytest

from rnfab import cli, expected, guideline_review
from rnfab import doctor as doctor_command

CONFIG = """\
config_version = 1
branch_prefix = "ex-"
format_command = ""
lint_command = ""
remote = "origin"
test_command = ""
throwaway_test_dir = ".rnfab/local/throwaway-tests"

[kaneo]
project_id = "project-1"
project_slug = "EX"
url = "http://127.0.0.1:9"
workspace_id = "workspace-1"

[outline]
collection_id = "collection-1"
url = "http://127.0.0.1:9"
"""

DEFAULT_REVIEW_POLICY = (
    "# Review policy\n\nIntro.\n\n## Severity\n\nBlocker, major, minor.\n\n## Checks\n\nRead the diff.\n"
)
DEFAULT_TASK_STYLE = "# Task style\n\n## Risk tiers\n\nS, M, L.\n\n## Special tasks\n\nEpics.\n"
OWN_REVIEW_POLICY = (
    "# Review policy\n\n## Severity\n\nBlocker, major, minor.\n\n"
    "## Checks\n\nRead the diff and run it.\n\n## Our own rules\n\nBe kind.\n"
)
OWN_TASK_STYLE = "# Task style\n\n## Special tasks\n\nEpics.\n"
DOCS_FOLDER = "docs/guidelines"


@pytest.fixture
def defaults(tmp_path, monkeypatch):
    folder = tmp_path / "defaults"
    folder.mkdir()
    for name in expected.GUIDELINE_DOCS:
        (folder / name).write_text(f"# {name}\n\n## Only section\n\nSame everywhere.\n")
    (folder / "review-policy.md").write_text(DEFAULT_REVIEW_POLICY)
    (folder / "task-style.md").write_text(DEFAULT_TASK_STYLE)
    monkeypatch.setattr(expected, "DEFAULT_GUIDELINES_FOLDER", folder)
    return folder


@pytest.fixture
def repo(tmp_path, defaults):
    path = tmp_path / "repo"
    (path / ".rnfab").mkdir(parents=True)
    (path / ".rnfab/config.toml").write_text(CONFIG)
    (path / ".gitignore").write_text(".env\n.rnfab/local/\n")
    (path / ".env").write_text("KANEO_API_KEY=fake\n")
    (path / "AGENTS.md").write_text("# Rules\n")
    (path / "CLAUDE.md").write_text("@AGENTS.md\n")
    docs = path / DOCS_FOLDER
    docs.mkdir(parents=True)
    for name in expected.GUIDELINE_DOCS:
        (docs / name).write_text((defaults / name).read_text())
    (docs / "review-policy.md").write_text(OWN_REVIEW_POLICY)
    (docs / "task-style.md").write_text(OWN_TASK_STYLE)
    subprocess.run(["git", "init", "--quiet"], cwd=path, check=True)
    subprocess.run(["git", "add", "."], cwd=path, check=True)
    return path


def run_in(repo, *arguments):
    """Run `rnfab guidelines` in the repo. Return the exit code, stdout, and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = guideline_review.main(list(arguments), start=repo)
    return code, out.getvalue(), err.getvalue()


def listed(repo):
    code, out, _ = run_in(repo, "list")
    assert code == 0
    return json.loads(out)["sections"]


def names(sections):
    return [(entry["doc"], entry["section"], entry["state"]) for entry in sections]


def decisions_file(repo):
    return repo / ".rnfab/guidelines.json"


def test_lists_the_missing_required_section_first_then_the_different_one_and_not_the_repos_own(repo):
    sections = listed(repo)

    assert names(sections) == [
        ("task-style.md", "Risk tiers", "missing"),
        ("review-policy.md", "Checks", "different"),
    ]
    assert sections[0]["required"] is True
    assert sections[0]["default"] == "S, M, L."
    assert sections[0]["repo"] is None
    assert sections[1]["default"] == "Read the diff."
    assert sections[1]["repo"] == "Read the diff and run it."
    assert all(entry["section"] != "Our own rules" for entry in sections)


def test_lists_a_missing_required_section_first_even_when_its_doc_comes_later(repo):
    (repo / DOCS_FOLDER / "commit-conventions.md").write_text("# Commit conventions\n")

    sections = listed(repo)

    assert names(sections)[0] == ("task-style.md", "Risk tiers", "missing")
    assert ("commit-conventions.md", "Only section", "missing") in names(sections)


def test_lists_nothing_when_the_docs_match_the_defaults(repo, defaults):
    for name in expected.GUIDELINE_DOCS:
        (repo / DOCS_FOLDER / name).write_text((defaults / name).read_text())

    assert listed(repo) == []


def test_drops_each_section_once_recorded_and_brings_back_only_the_one_whose_default_changed(repo, defaults):
    for doc, section, decision in (
        ("task-style.md", "Risk tiers", "take"),
        ("review-policy.md", "Checks", "merge"),
    ):
        code, _, _ = run_in(repo, "record", doc, section, decision)
        assert code == 0
    assert listed(repo) == []

    (defaults / "review-policy.md").write_text(DEFAULT_REVIEW_POLICY.replace("Read the diff.", "Read the diff twice."))

    assert names(listed(repo)) == [("review-policy.md", "Checks", "different")]


def test_keeps_a_recorded_section_hidden_when_only_the_repos_text_changes(repo):
    run_in(repo, "record", "review-policy.md", "Checks", "keep")
    (repo / DOCS_FOLDER / "review-policy.md").write_text(OWN_REVIEW_POLICY.replace("run it", "run it twice"))

    assert ("review-policy.md", "Checks", "different") not in names(listed(repo))


def test_saves_the_decision_with_a_hash_of_the_default_section(repo):
    code, out, _ = run_in(repo, "record", "review-policy.md", "Checks", "merge")

    assert code == 0
    assert json.loads(out) == {"doc": "review-policy.md", "section": "Checks", "decision": "merge"}
    saved = json.loads(decisions_file(repo).read_text())["review-policy.md"]["Checks"]
    assert saved["decision"] == "merge"
    assert len(saved["default_hash"]) == 64


def test_refuses_keep_for_a_missing_required_section_and_saves_nothing(repo):
    code, _, error = run_in(repo, "record", "task-style.md", "Risk tiers", "keep")

    assert code == 1
    assert "Risk tiers" in error
    assert not decisions_file(repo).exists()


def test_leaves_an_existing_decisions_file_unchanged_when_keep_is_refused(repo):
    run_in(repo, "record", "review-policy.md", "Checks", "take")
    before = decisions_file(repo).read_text()

    code, _, _ = run_in(repo, "record", "task-style.md", "Risk tiers", "keep")

    assert code == 1
    assert decisions_file(repo).read_text() == before


def test_allows_keep_for_a_required_section_the_repo_has(repo):
    (repo / DOCS_FOLDER / "task-style.md").write_text(DEFAULT_TASK_STYLE.replace("S, M, L.", "Small, large."))

    code, _, _ = run_in(repo, "record", "task-style.md", "Risk tiers", "keep")

    assert code == 0


@pytest.mark.parametrize(
    "arguments",
    [
        ("record", "nonsense.md", "Checks", "take"),
        ("record", "review-policy.md", "No such section", "take"),
        ("record", "review-policy.md", "Checks", "ignore"),
    ],
)
def test_refuses_a_decision_for_something_unknown_and_saves_nothing(repo, arguments):
    try:
        code, _, error = run_in(repo, *arguments)
    except SystemExit as exit_:
        code, error = exit_.code, ""

    assert code != 0
    assert not decisions_file(repo).exists()
    assert error != "" or arguments[-1] == "ignore"


def test_fails_with_a_message_when_the_decisions_file_is_not_valid(repo):
    decisions_file(repo).write_text("{not json")

    code, _, error = run_in(repo, "list")

    assert code == 1
    assert ".rnfab/guidelines.json" in error


def test_is_reachable_as_a_subcommand_of_rnfab(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)

    code = cli.main(["guidelines", "list"])

    assert code == 0
    assert json.loads(capsys.readouterr().out)["sections"]


def doctor_warnings(repo, capsys):
    code = doctor_command.main(["--files"], start=repo)
    report = json.loads(capsys.readouterr().out)
    return code, [item for item in report["warnings"] if item["check"] == "guideline-review"]


def test_doctor_gives_one_warning_with_the_count_and_none_once_every_section_is_recorded(repo, capsys):
    code, warnings = doctor_warnings(repo, capsys)

    assert code == 1  # the missing required section is a problem of its own
    assert len(warnings) == 1
    assert "2 guideline sections" in warnings[0]["detail"]

    for doc, section in (("task-style.md", "Risk tiers"), ("review-policy.md", "Checks")):
        run_in(repo, "record", doc, section, "take")

    _, warnings = doctor_warnings(repo, capsys)
    assert warnings == []


def test_lists_a_missing_contents_section_like_any_other(repo, defaults):
    (defaults / "testing.md").write_text("# Testing\n\n## Contents\n\n* Only section\n\n## Only section\n\nSame.\n")
    (repo / DOCS_FOLDER / "testing.md").write_text("# Testing\n\n## Only section\n\nSame.\n")

    assert ("testing.md", "Contents", "missing") in names(listed(repo))


@pytest.mark.parametrize("fence", ["~~~", "````"])
def test_lists_a_required_section_that_only_a_fenced_example_has_as_missing(repo, fence):
    (repo / DOCS_FOLDER / "review-policy.md").write_text(f"# Review policy\n\n{fence}markdown\n## Severity\n{fence}\n")

    assert ("review-policy.md", "Severity", "missing") in names(listed(repo))
