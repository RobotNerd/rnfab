"""The SessionStart hook's line about a repo's file problems."""

import io
import json
import os
import shutil
import subprocess
import sys

import pytest
from kaneo_fake import API_KEY, PROJECT_ID, WORKSPACE_ID, FakeKaneo

from rnfab import expected, status
from rnfab.doctor_checks import files

HOOK = [sys.executable, "-m", "rnfab", "status"]

CONFIG = """\
config_version = 1
branch_prefix = "ex-"
format_command = ""
lint_command = ""
remote = "origin"
test_command = "pytest"
throwaway_test_dir = ".rnfab/local/throwaway-tests"

[kaneo]
project_id = "{project_id}"
project_slug = "EX"
url = "{url}"
workspace_id = "{workspace_id}"

[outline]
collection_id = "collection-1"
url = "{url}"
"""


class RecordingKaneo(FakeKaneo):
    """A fake Kaneo that remembers every request it gets."""

    def __init__(self, *arguments, **keywords):
        self.requests = []
        super().__init__(*arguments, **keywords)

    def route(self, method, path, body):
        self.requests.append((method, path))
        return super().route(method, path, body)


@pytest.fixture
def kaneo():
    fake = RecordingKaneo([{"id": "task-1", "number": 1, "position": 0, "status": "in-progress", "title": "Open work"}])
    yield fake
    fake.close()


def make_repo(tmp_path, kaneo, url=None):
    """Make a repo that passes the file checks."""
    (tmp_path / ".rnfab").mkdir()
    config = CONFIG.format(project_id=PROJECT_ID, url=url or kaneo.url, workspace_id=WORKSPACE_ID)
    (tmp_path / ".rnfab/config.toml").write_text(config)
    (tmp_path / ".gitignore").write_text(".env\n.rnfab/local/\n")
    (tmp_path / ".env").write_text(f"KANEO_API_KEY={API_KEY}\n")
    (tmp_path / "AGENTS.md").write_text("# Rules\n")
    (tmp_path / "CLAUDE.md").write_text("@AGENTS.md\n")
    shutil.copytree(expected.DEFAULT_GUIDELINES_FOLDER, tmp_path / expected.GUIDELINES_FOLDER)
    subprocess.run(["git", "init", "--quiet"], check=True, cwd=tmp_path)
    return tmp_path


def run_hook(repo):
    environment = {name: value for name, value in os.environ.items() if name != "KANEO_API_KEY"}
    return subprocess.run(
        HOOK,
        capture_output=True,
        check=False,
        cwd=repo,
        env=environment,
        input=json.dumps({"cwd": str(repo)}),
        text=True,
    )


def doctor_line(result):
    return [line for line in result.stdout.splitlines() if "rnfab doctor" in line]


def test_one_line_with_the_count_ends_the_output_when_a_repo_has_file_problems(tmp_path, kaneo):
    repo = make_repo(tmp_path, kaneo)
    (repo / ".gitignore").write_text("")
    (repo / "AGENTS.md").unlink()
    run_hook(repo)
    requests_with_problems = list(kaneo.requests)
    kaneo.requests.clear()
    (repo / ".gitignore").write_text(".env\n.rnfab/local/\n")
    (repo / "AGENTS.md").write_text("# Rules\n")
    run_hook(repo)
    requests_when_clean = list(kaneo.requests)
    (repo / "AGENTS.md").unlink()
    (repo / ".gitignore").write_text("")

    result = run_hook(repo)

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert "EX-1" in result.stdout
    assert len(doctor_line(result)) == 1
    assert lines[-1] == doctor_line(result)[0]
    assert "3 problems" in lines[-1]
    assert requests_with_problems == requests_when_clean
    assert requests_with_problems


def test_the_line_counts_one_problem_in_the_singular(tmp_path, kaneo):
    repo = make_repo(tmp_path, kaneo)
    (repo / "AGENTS.md").unlink()

    result = run_hook(repo)

    assert "1 problem " in doctor_line(result)[0]


def test_the_line_counts_a_missing_guideline_section(tmp_path, kaneo):
    repo = make_repo(tmp_path, kaneo)
    (repo / expected.GUIDELINES_FOLDER / "review-policy.md").write_text("# Review policy\n")

    result = run_hook(repo)

    assert "1 problem " in doctor_line(result)[0]


def test_no_line_when_the_repo_is_clean(tmp_path, kaneo):
    result = run_hook(make_repo(tmp_path, kaneo))

    assert result.returncode == 0, result.stderr
    assert "EX-1" in result.stdout
    assert doctor_line(result) == []


def test_no_line_when_a_repo_has_only_warnings(tmp_path, kaneo):
    repo = make_repo(tmp_path, kaneo)
    config = repo / ".rnfab/config.toml"
    config.write_text(config.read_text() + "unused_key = 1\n")
    findings = files.check_files(repo)
    assert findings.problems == []
    assert findings.warnings

    result = run_hook(repo)

    assert result.returncode == 0, result.stderr
    assert "EX-1" in result.stdout
    assert doctor_line(result) == []


def test_the_tasks_still_print_when_the_check_cant_read_a_file(tmp_path, kaneo):
    repo = make_repo(tmp_path, kaneo)
    (repo / "CLAUDE.md").unlink()
    (repo / "CLAUDE.md").mkdir()

    result = run_hook(repo)

    assert result.returncode == 0, result.stderr
    assert "EX-1" in result.stdout
    assert "Traceback" not in result.stderr


def test_the_tasks_still_print_when_the_check_itself_raises(tmp_path, kaneo, monkeypatch, capsys):
    def broken(repo_root):
        raise OSError("disk went away")

    monkeypatch.setattr(files, "check_files", broken)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"cwd": str(make_repo(tmp_path, kaneo))})))
    monkeypatch.setenv("KANEO_API_KEY", API_KEY)

    exit_code = status.main()

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "EX-1" in output
    assert "rnfab doctor" not in output


def test_one_line_and_no_tasks_when_the_config_is_too_broken_to_load(tmp_path, kaneo):
    repo = make_repo(tmp_path, kaneo)
    config = repo / ".rnfab/config.toml"
    config.write_text(config.read_text().replace("config_version = 1", "config_version = 99"))

    result = run_hook(repo)

    assert result.returncode == 0, result.stderr
    assert len(doctor_line(result)) == 1
    assert "EX-1" not in result.stdout
    assert kaneo.requests == []


def test_nothing_prints_in_a_repo_with_no_config(tmp_path):
    subprocess.run(["git", "init", "--quiet"], check=True, cwd=tmp_path)

    result = run_hook(tmp_path)

    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


@pytest.mark.parametrize("content", [b"config_version = 1\n\xff\xfe", None], ids=["not-utf8", "unreadable"])
def test_hook_exits_zero_and_counts_the_problem_when_the_config_cannot_be_read(tmp_path, kaneo, content):
    repo = make_repo(tmp_path, kaneo)
    config = repo / ".rnfab/config.toml"
    if content:
        config.write_bytes(content)
    else:
        if os.geteuid() == 0:
            pytest.skip("root reads every file")
        config.chmod(0)

    result = run_hook(repo)

    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
    assert "1 problem " in doctor_line(result)[0]
    assert kaneo.requests == []


def test_hook_counts_the_problem_when_the_gitignore_cannot_be_read(tmp_path, kaneo):
    repo = make_repo(tmp_path, kaneo)
    (repo / ".gitignore").write_bytes(b"\xff\xfe")

    result = run_hook(repo)

    assert result.returncode == 0, result.stderr
    assert "EX-1" in result.stdout
    assert "1 problem " in doctor_line(result)[0]
