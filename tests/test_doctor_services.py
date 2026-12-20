"""`rnfab doctor`: the Kaneo project and the Outline collection compared with the config."""

import json
import os
import subprocess
import sys

import pytest
from doctor_fakes import (
    COLLECTION_ID,
    KANEO_KEY,
    OUTLINE_KEY,
    FakeKaneoProject,
    FakeOutline,
    closed_port_url,
)

CONFIG = """\
config_version = 1
branch_prefix = "ex-"
format_command = ""
lint_command = ""
remote = "origin"
test_command = "pytest"
throwaway_test_dir = ".rnfab/local/throwaway-tests"

[kaneo]
project_id = "project-1"
project_slug = "EX"
url = "{kaneo_url}"
workspace_id = "workspace-1"

[outline]
collection_id = "collection-1"
url = "{outline_url}"
"""


@pytest.fixture
def kaneo():
    fake = FakeKaneoProject()
    yield fake
    fake.close()


@pytest.fixture
def outline():
    fake = FakeOutline()
    yield fake
    fake.close()


@pytest.fixture
def repo(tmp_path, kaneo, outline):
    path = tmp_path / "repo"
    (path / ".rnfab").mkdir(parents=True)
    (path / ".rnfab/config.toml").write_text(CONFIG.format(kaneo_url=kaneo.url, outline_url=outline.url))
    (path / ".gitignore").write_text(".env\n.rnfab/local/\n")
    (path / ".env").write_text(f"KANEO_API_KEY={KANEO_KEY}\nOUTLINE_API_KEY={OUTLINE_KEY}\n")
    (path / "AGENTS.md").write_text("# Rules\n")
    (path / "CLAUDE.md").write_text("@AGENTS.md\n")
    subprocess.run(["git", "init", "--quiet"], check=True, cwd=path)
    subprocess.run(["git", "add", "."], check=True, cwd=path)
    return path


def doctor(repo, *arguments, without=()):
    """Run `rnfab doctor`, with every group but the machine's unless flags are given.

    The machine group reads what this machine has installed, so a test can't fix its result. Keys
    named in `without` are in neither the environment nor .env.
    """
    arguments = arguments or ("--files", "--kaneo", "--outline")
    environment = {**os.environ, "KANEO_API_KEY": KANEO_KEY, "OUTLINE_API_KEY": OUTLINE_KEY}
    for name in without:
        del environment[name]
        env_file = repo / ".env"
        env_file.write_text("".join(line for line in env_file.read_text().splitlines(True) if name not in line))
    return subprocess.run(
        [sys.executable, "-m", "rnfab", "doctor", *arguments],
        capture_output=True,
        check=False,
        cwd=repo,
        env=environment,
        text=True,
    )


def edit_config(repo, old, new):
    path = repo / ".rnfab/config.toml"
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def findings(result, group, kind):
    report = json.loads(result.stdout)
    return [item for item in report[kind] if item["check"].startswith(group)]


def only_problem(result, group):
    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert not findings(result, group, "warnings")
    problems = findings(result, group, "problems")
    assert len(problems) == 1, problems
    assert all(problems[0][field] for field in ("check", "detail", "fix"))
    for secret in (KANEO_KEY, OUTLINE_KEY):
        assert secret not in result.stdout + result.stderr
    return problems[0]


def test_no_problem_when_the_services_match_the_config(repo):
    result = doctor(repo)

    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report == {"ok": True, "problems": [], "warnings": []}


def test_no_request_is_made_when_only_the_files_are_checked(repo, kaneo, outline):
    result = doctor(repo, "--files")

    assert result.returncode == 0, result.stdout + result.stderr
    assert kaneo.requests == []
    assert outline.requests == []


def test_only_kaneo_is_asked_when_only_kaneo_is_checked(repo, kaneo, outline):
    result = doctor(repo, "--kaneo")

    assert result.returncode == 0, result.stdout + result.stderr
    assert kaneo.requests != []
    assert outline.requests == []


def break_refused(fake):
    fake.refuse = True


def break_project_slug(fake):
    fake.project["slug"] = "OTHER"


def break_project_workspace(fake):
    fake.project["workspaceId"] = "workspace-2"


def break_missing_column(fake):
    fake.columns = [column for column in fake.columns if column["slug"] != "in-review"]


def break_column_order(fake):
    fake.columns[1]["position"], fake.columns[2]["position"] = 2, 1


def break_done_not_final(fake):
    fake.columns[-1]["isFinal"] = False


def break_missing_label(fake):
    fake.labels.remove("tier-m")


@pytest.mark.parametrize(
    ("break_it", "mentions"),
    [
        (break_refused, "KANEO_API_KEY"),
        (break_project_slug, "OTHER"),
        (break_project_workspace, "workspace-2"),
        (break_missing_column, "in-review"),
        (break_column_order, "order"),
        (break_done_not_final, "done"),
        (break_missing_label, "tier-m"),
    ],
)
def test_problem_names_the_item_when_the_kaneo_project_differs(repo, kaneo, break_it, mentions):
    break_it(kaneo)

    problem = only_problem(doctor(repo), "kaneo")

    assert mentions in problem["detail"] + problem["fix"]


def test_problem_when_the_kaneo_key_is_missing(repo):
    problem = only_problem(doctor(repo, without=["KANEO_API_KEY"]), "kaneo")

    assert "KANEO_API_KEY" in problem["detail"]


def test_problem_when_the_kaneo_project_id_is_not_found(repo):
    edit_config(repo, 'project_id = "project-1"', 'project_id = "project-9"')

    problem = only_problem(doctor(repo), "kaneo")

    assert "project-9" in problem["detail"]


def test_problem_when_the_kaneo_workspace_in_the_config_differs(repo):
    edit_config(repo, 'workspace_id = "workspace-1"', 'workspace_id = "workspace-2"')

    problem = only_problem(doctor(repo), "kaneo")

    assert "workspace-2" in problem["detail"]


def test_warning_alone_when_the_kaneo_project_has_an_extra_column(repo, kaneo):
    kaneo.columns.insert(3, {"slug": "blocked", "position": 3, "isFinal": False})
    kaneo.columns[-1]["position"] = 4

    result = doctor(repo)

    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["problems"] == []
    assert len(report["warnings"]) == 1
    assert "blocked" in report["warnings"][0]["detail"]
    assert report["warnings"][0]["fix"]


def test_label_copies_on_tasks_do_not_count_as_workspace_labels(repo, kaneo):
    kaneo.labels.remove("bug")

    problem = only_problem(doctor(repo), "kaneo")

    assert "bug" in problem["detail"]


def break_collection_missing(fake):
    fake.collection_found = False


def break_no_spec_folder(fake):
    fake.tree = [{"id": "doc-1", "title": "A spec", "children": []}]


@pytest.mark.parametrize(
    ("break_it", "mentions"),
    [
        (break_refused, "OUTLINE_API_KEY"),
        (break_collection_missing, COLLECTION_ID),
        (break_no_spec_folder, "spec"),
    ],
)
def test_problem_names_the_item_when_the_outline_collection_differs(repo, outline, break_it, mentions):
    break_it(outline)

    problem = only_problem(doctor(repo), "outline")

    assert mentions in problem["detail"] + problem["fix"]


def test_problem_when_the_outline_key_is_missing(repo):
    problem = only_problem(doctor(repo, without=["OUTLINE_API_KEY"]), "outline")

    assert "OUTLINE_API_KEY" in problem["detail"]


def test_both_services_are_reported_and_the_files_still_checked_when_kaneo_is_down(repo, outline):
    (repo / ".rnfab/config.toml").write_text(CONFIG.format(kaneo_url=closed_port_url(), outline_url=outline.url))
    outline.tree = []
    (repo / "AGENTS.md").unlink()

    result = doctor(repo)

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    report = json.loads(result.stdout)
    groups = sorted(problem["check"].split("-")[0] for problem in report["problems"])
    assert groups == ["agents", "kaneo", "outline"]
