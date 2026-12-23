"""`rnfab doctor --files`: a repo's files compared with what a configured repo has."""

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from rnfab import doctor as doctor_command
from rnfab import expected
from rnfab.doctor_checks import files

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
url = "{url}"
workspace_id = "workspace-1"

[notify]
enabled = true

[[notify.channels]]
role = "primary"
type = "discord"

[outline]
collection_id = "collection-1"
url = "{url}"
"""


class ConnectionCounter:
    """Listens on a local port and counts the connections made to it."""

    def __init__(self):
        self.count = 0
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen()
        self.url = f"http://127.0.0.1:{self.listener.getsockname()[1]}"
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            self.count += 1
            connection.close()

    def close(self):
        self.listener.close()


@pytest.fixture
def server():
    counter = ConnectionCounter()
    yield counter
    counter.close()


@pytest.fixture
def repo(tmp_path, server):
    path = tmp_path / "repo"
    (path / ".rnfab").mkdir(parents=True)
    (path / ".rnfab/config.toml").write_text(CONFIG.format(url=server.url))
    (path / ".gitignore").write_text(".env\n.rnfab/local/\n")
    (path / ".env").write_text("KANEO_API_KEY=fake\n")
    (path / "AGENTS.md").write_text("# Rules\n")
    (path / "CLAUDE.md").write_text("@AGENTS.md\n")
    shutil.copytree(expected.DEFAULT_GUIDELINES_FOLDER, path / expected.GUIDELINES_FOLDER)
    git(path, "init", "--quiet")
    git(path, "add", ".")
    return path


def git(cwd, *arguments):
    return subprocess.run(["git", *arguments], capture_output=True, check=True, cwd=cwd, text=True).stdout


def doctor(cwd, *arguments):
    environment = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(
        [sys.executable, "-m", "rnfab", "doctor", "--files", *arguments],
        capture_output=True,
        check=False,
        cwd=cwd,
        env=environment,
        text=True,
    )


def file_hashes(root):
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(Path(root).rglob("*"))
        if path.is_file() and ".git/" not in path.as_posix()
    }


def edit_config(repo, old, new):
    path = repo / ".rnfab/config.toml"
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def only_finding(result, group):
    report = json.loads(result.stdout)
    assert report["ok"] is False
    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    findings = report[group]
    assert len(findings) == 1, findings
    assert all(findings[0][field] for field in ("check", "detail", "fix"))
    return findings[0]


def test_ok_and_nothing_changed_when_the_repo_is_configured(repo, server):
    before = file_hashes(repo)

    result = doctor(repo)

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["ok"] is True
    assert report["problems"] == []
    assert report["warnings"] == []
    assert server.count == 0
    assert file_hashes(repo) == before


@pytest.mark.parametrize(
    ("old", "new", "name"),
    [
        ('branch_prefix = "ex-"\n', "", "branch_prefix"),
        ('branch_prefix = "ex-"', 'branch_prefix = ""', "branch_prefix"),
        ('remote = "origin"\n', "", "remote"),
        ('test_command = "pytest"\n', "", "test_command"),
        ('throwaway_test_dir = ".rnfab/local/throwaway-tests"\n', "", "throwaway_test_dir"),
        ('workspace_id = "workspace-1"\n', "", "kaneo.workspace_id"),
        ('workspace_id = "workspace-1"', 'workspace_id = ""', "kaneo.workspace_id"),
        ('collection_id = "collection-1"\n', "", "outline.collection_id"),
        ('project_slug = "EX"\n', "", "kaneo.project_slug"),
    ],
)
def test_problem_names_the_key_when_a_required_key_is_missing_or_empty(repo, old, new, name):
    edit_config(repo, old, new)

    finding = only_finding(doctor(repo), "problems")

    assert name in finding["detail"]


def test_empty_check_commands_are_fine_but_missing_ones_are_not(repo):
    edit_config(repo, 'lint_command = ""\n', "")

    finding = only_finding(doctor(repo), "problems")

    assert "lint_command" in finding["detail"]


def test_problem_names_the_move_when_the_config_is_still_in_the_old_folder(repo):
    (repo / ".rnfab").rename(repo / ".sdlc")

    finding = only_finding(doctor(repo), "problems")

    assert ".sdlc/config.toml" in finding["detail"]
    assert ".rnfab/config.toml" in finding["fix"]


def run_fix(repo, finding):
    """Run the command the finding's fix tells the developer to run."""
    command = finding["fix"].split("`")[1]
    subprocess.run(["sh", "-c", command], capture_output=True, check=True, cwd=repo, text=True)


def move_config_to_old_folder(repo, tracked=True):
    (repo / ".rnfab").rename(repo / ".sdlc")
    git(repo, "add", "-A")
    if not tracked:
        git(repo, "rm", "--cached", "--quiet", ".sdlc/config.toml")


@pytest.mark.parametrize(
    ("tracked", "new_folder_exists"),
    [(True, False), (False, False), (True, True), (False, True)],
    ids=["tracked", "untracked", "tracked-new-folder-exists", "untracked-new-folder-exists"],
)
def test_the_fix_for_a_config_in_the_old_folder_moves_it_and_the_scratch_files(repo, tracked, new_folder_exists):
    move_config_to_old_folder(repo, tracked)
    (repo / ".gitignore").write_text(".env\n.sdlc/local/\n")
    (repo / ".sdlc/local").mkdir()
    (repo / ".sdlc/local/scratch.txt").write_text("ignored scratch")
    if new_folder_exists:
        (repo / ".rnfab").mkdir()
    finding = next(p for p in json.loads(doctor(repo).stdout)["problems"] if p["check"] == "config-location")

    run_fix(repo, finding)

    assert (repo / ".rnfab/config.toml").is_file()
    assert (repo / ".rnfab/local/scratch.txt").read_text() == "ignored scratch"
    assert not (repo / ".sdlc").exists()
    assert not [p for p in json.loads(doctor(repo).stdout)["problems"] if p["check"] == "config-location"]


def fake_git(tmp_path, monkeypatch, body):
    bin_folder = tmp_path / "fake-bin"
    bin_folder.mkdir()
    (bin_folder / "git").write_text(f"#!/bin/sh\n{body}\n")
    (bin_folder / "git").chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_folder))


def doctor_files_report(repo, capsys):
    code = doctor_command.main(["--files"], start=repo)
    return code, json.loads(capsys.readouterr().out)


@pytest.mark.parametrize("body", ["exec /bin/sleep 60", None], ids=["stalled", "missing"])
def test_warning_alone_when_git_cannot_say_whether_env_is_tracked(repo, tmp_path, monkeypatch, capsys, body):
    if body:
        fake_git(tmp_path, monkeypatch, body)
    else:
        monkeypatch.setenv("PATH", str(tmp_path))
    # Real git answers in milliseconds. The patched wait keeps the stalled case from taking real time.
    monkeypatch.setattr(files, "GIT_TIMEOUT_SECONDS", 0.5)

    code, report = doctor_files_report(repo, capsys)

    assert code == 0
    assert report["problems"] == []
    assert [warning["check"] for warning in report["warnings"]] == ["env-tracked"]
    assert all(report["warnings"][0][field] for field in ("detail", "fix"))


@pytest.mark.parametrize("config", [b"config_version = 1\n\xff\xfe", None], ids=["not-utf8", "unreadable"])
def test_problem_when_the_config_cannot_be_read(repo, config):
    path = repo / ".rnfab/config.toml"
    if config:
        path.write_bytes(config)
    else:
        if os.geteuid() == 0:
            pytest.skip("root reads every file")
        path.chmod(0)

    result = doctor(repo)

    finding = only_finding(result, "problems")
    assert ".rnfab/config.toml" in finding["detail"]


@pytest.mark.parametrize(
    ("addition", "name"),
    [
        ("tick_interval_minutes = 5\n", "tick_interval_minutes"),
        ("worker_timeout_minutes = 30\n", "worker_timeout_minutes"),
    ],
)
def test_problem_names_the_setting_when_a_top_level_retired_setting_is_present(repo, addition, name):
    edit_config(repo, "config_version = 1\n", f"config_version = 1\n{addition}")

    finding = only_finding(doctor(repo), "problems")

    assert name in finding["detail"]


def test_problem_names_the_section_when_time_tracking_is_present(repo):
    (repo / ".rnfab/config.toml").write_text(
        (repo / ".rnfab/config.toml").read_text() + "\n[time_tracking]\nurl = 'x'\n"
    )

    finding = only_finding(doctor(repo), "problems")

    assert "time_tracking" in finding["detail"]


def test_problem_names_chat_id_when_a_notify_channel_has_one(repo):
    edit_config(repo, 'role = "primary"\n', 'chat_id = "42"\nrole = "primary"\n')

    finding = only_finding(doctor(repo), "problems")

    assert "chat_id" in finding["detail"]


@pytest.mark.parametrize("line", [".env", ".rnfab/local/"])
def test_problem_names_the_line_when_an_ignore_line_is_missing(repo, line):
    kept = [kept for kept in (repo / ".gitignore").read_text().splitlines() if kept != line]
    (repo / ".gitignore").write_text("\n".join(kept) + "\n")

    finding = only_finding(doctor(repo), "problems")

    assert line in finding["detail"]
    assert ".gitignore" in finding["fix"]


def test_problem_when_there_is_no_gitignore(repo):
    (repo / ".gitignore").unlink()

    report = json.loads(doctor(repo).stdout)

    assert sorted(problem["detail"].split("`")[1] for problem in report["problems"]) == [".env", ".rnfab/local/"]


def test_problem_when_env_is_tracked_by_git(repo):
    git(repo, "add", "--force", ".env")

    finding = only_finding(doctor(repo), "problems")

    assert ".env" in finding["detail"]
    assert "git rm --cached .env" in finding["fix"]


def test_problem_when_agents_md_is_missing(repo):
    (repo / "AGENTS.md").unlink()

    finding = only_finding(doctor(repo), "problems")

    assert "AGENTS.md" in finding["detail"]


@pytest.mark.parametrize("content", [None, "# Rules\n"])
def test_problem_when_claude_md_does_not_import_agents_md(repo, content):
    if content is None:
        (repo / "CLAUDE.md").unlink()
    else:
        (repo / "CLAUDE.md").write_text(content)

    finding = only_finding(doctor(repo), "problems")

    assert "CLAUDE.md" in finding["detail"]
    assert "@AGENTS.md" in finding["fix"]


def test_warning_alone_exits_zero_when_a_key_is_not_read(repo):
    edit_config(repo, "config_version = 1\n", "config_version = 1\ntoken_budget_per_batch = 5000000\n")

    result = doctor(repo)

    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert report["ok"] is True
    assert report["problems"] == []
    assert len(report["warnings"]) == 1
    warning = report["warnings"][0]
    assert "token_budget_per_batch" in warning["detail"]
    assert all(warning[field] for field in ("check", "detail", "fix"))


@pytest.mark.parametrize("addition", ["open_pr_cap = 2\n", "quality_gate_attempts = 3\n"])
def test_no_warning_when_an_optional_key_is_read(repo, addition):
    edit_config(repo, "config_version = 1\n", f"config_version = 1\n{addition}")

    report = json.loads(doctor(repo).stdout)

    assert report["warnings"] == []


def test_one_problem_names_the_missing_config_when_there_is_none(tmp_path):
    git(tmp_path, "init", "--quiet")

    result = doctor(tmp_path)

    finding = only_finding(result, "problems")
    assert ".rnfab/config.toml" in finding["detail"]
    assert "rnfab setup" in finding["fix"]


def test_problem_when_the_config_is_not_valid_toml(repo):
    (repo / ".rnfab/config.toml").write_text("config_version = [\n")

    finding = only_finding(doctor(repo), "problems")

    assert "TOML" in finding["detail"]


def test_exit_one_with_a_message_when_the_folder_is_not_a_git_repo(tmp_path):
    result = doctor(tmp_path)

    assert result.returncode == 1
    assert "git repository" in result.stderr
    assert "Traceback" not in result.stderr


def test_this_repo_has_no_findings():
    root = Path(__file__).resolve().parent.parent

    report = json.loads(doctor(root).stdout)

    assert report["problems"] == []
    assert report["warnings"] == []


def break_file(path, how):
    if how == "not-utf8":
        path.write_bytes(b"\xff\xfe not text")
    elif os.geteuid() == 0:
        pytest.skip("root reads every file")
    else:
        path.chmod(0)


@pytest.mark.parametrize("how", ["not-utf8", "unreadable"])
@pytest.mark.parametrize(
    ("name", "check"), [(".gitignore", "gitignore"), ("CLAUDE.md", "claude-md")], ids=["gitignore", "claude-md"]
)
def test_one_problem_and_the_other_files_still_checked_when_a_file_cannot_be_read(repo, how, name, check):
    break_file(repo / name, how)
    (repo / "AGENTS.md").unlink()

    result = doctor(repo)

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    problems = json.loads(result.stdout)["problems"]
    assert sorted(problem["check"] for problem in problems) == sorted([check, "agents-md"])
    unreadable = next(problem for problem in problems if problem["check"] == check)
    assert name in unreadable["detail"]
    assert unreadable["fix"]


def replace_kaneo_section(repo, text):
    path = repo / ".rnfab/config.toml"
    config = path.read_text()
    start = config.index("[kaneo]")
    end = config.index("[notify]")
    config = config[:start] + config[end:]
    path.write_text(config.replace("config_version = 1\n", f"config_version = 1\n{text}", 1))


def test_one_problem_when_a_section_is_not_a_table(repo):
    replace_kaneo_section(repo, 'kaneo = "oops"\n')

    finding = only_finding(doctor(repo), "problems")

    assert finding["check"] == "config-shape"
    assert "kaneo" in finding["detail"]


@pytest.mark.parametrize("value", ["5", "[1]", "true"])
def test_problem_when_a_required_setting_is_not_text(repo, value):
    edit_config(repo, 'branch_prefix = "ex-"', f"branch_prefix = {value}")

    finding = only_finding(doctor(repo), "problems")

    assert finding["check"] == "config-shape"
    assert "branch_prefix" in finding["detail"]


@pytest.mark.parametrize(
    "notify",
    ['notify = "oops"\n', "[notify]\nchannels = 5\n", "[notify]\nchannels = [1]\n"],
    ids=["text", "no-list", "no-tables"],
)
def test_one_problem_when_the_notify_settings_are_malformed(repo, notify):
    edit_config(repo, '[notify]\nenabled = true\n\n[[notify.channels]]\nrole = "primary"\ntype = "discord"\n', "")
    path = repo / ".rnfab/config.toml"
    config = path.read_text()
    path.write_text(notify + config if notify.startswith("notify") else config + "\n" + notify)

    finding = only_finding(doctor(repo), "problems")

    assert finding["check"] == "config-shape"
    assert "notify" in finding["detail"]


def test_one_group_crashing_is_one_problem_and_the_others_still_run(repo, monkeypatch, capsys):
    def crash(repo_root):
        raise RuntimeError("secret-text-in-the-message")

    monkeypatch.setattr(files, "check", crash)
    (repo / ".env").write_text("")
    monkeypatch.delenv("OUTLINE_API_KEY", raising=False)

    code = doctor_command.main(["--files", "--outline"], start=repo)

    captured = capsys.readouterr()
    assert code == 1
    problems = json.loads(captured.out)["problems"]
    crashed = [problem for problem in problems if problem["check"] == "files-crashed"]
    assert len(crashed) == 1
    assert "RuntimeError" in crashed[0]["detail"]
    assert "secret-text-in-the-message" not in captured.out + captured.err
    assert any(problem["check"].startswith("outline") for problem in problems)


@pytest.mark.parametrize(
    "content",
    [b"\xff\xfe", b"not a pair\n", b'KANEO_API_KEY="open\n', b"DISCORD_WEBHOOK_URL=https://[broken\n"],
    ids=["not-utf8", "bad-line", "open-quote", "broken-webhook"],
)
def test_ok_when_the_env_file_is_malformed_and_only_the_files_are_checked(repo, content):
    (repo / ".env").write_bytes(content)

    result = doctor(repo)

    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
    assert json.loads(result.stdout) == {"ok": True, "problems": [], "warnings": []}


def test_ok_when_the_webhook_is_malformed_in_the_environment(repo):
    environment = {**os.environ, "DISCORD_WEBHOOK_URL": "https://[broken", "KANEO_API_KEY": "x"}

    result = subprocess.run(
        [sys.executable, "-m", "rnfab", "doctor", "--files"],
        capture_output=True,
        check=False,
        cwd=repo,
        env=environment,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr


def remove_section(repo, name, section):
    """Cut a `## ` section out of a guideline doc, up to the next `## ` heading."""
    path = repo / expected.GUIDELINES_FOLDER / name
    text = path.read_text()
    start = text.index(f"\n## {section}\n")
    end = text.find("\n## ", start + 1)
    path.write_text(text[:start] + (text[end:] if end != -1 else "\n"))


@pytest.mark.parametrize(
    ("name", "section"),
    [("review-policy.md", "Severity"), ("task-style.md", "Risk tiers"), ("task-style.md", "Special tasks")],
)
def test_problem_names_the_doc_and_section_when_a_required_section_is_missing(repo, name, section):
    remove_section(repo, name, section)

    finding = only_finding(doctor(repo), "problems")

    assert name in finding["detail"]
    assert f"`{section}`" in finding["detail"]


def test_one_problem_per_section_when_a_doc_is_missing(repo):
    (repo / expected.GUIDELINES_FOLDER / "task-style.md").unlink()

    report = json.loads(doctor(repo).stdout)

    assert [finding["detail"].split(" is missing")[0] for finding in report["problems"]] == [
        "docs/guidelines/task-style.md"
    ] * 2
    assert all(
        "Risk tiers" in finding["detail"] or "Special tasks" in finding["detail"] for finding in report["problems"]
    )


def test_no_problem_when_a_doc_with_no_required_section_is_missing(repo):
    (repo / expected.GUIDELINES_FOLDER / "testing.md").unlink()

    assert doctor(repo).returncode == 0


@pytest.mark.parametrize("fence", ["```", "~~~", "````"])
def test_a_heading_inside_a_code_block_is_not_a_section(repo, fence):
    path = repo / expected.GUIDELINES_FOLDER / "review-policy.md"
    path.write_text(f"# Review policy\n\n{fence}markdown\n## Severity\n{fence}\n")

    finding = only_finding(doctor(repo), "problems")

    assert "`Severity`" in finding["detail"]


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_a_longer_or_different_fence_line_inside_a_block_does_not_end_it(repo, fence):
    other = "~~~" if fence == "```" else "```"
    path = repo / expected.GUIDELINES_FOLDER / "review-policy.md"
    path.write_text(f"# Review policy\n\n{fence}markdown\n{other}\n## Severity\n{fence}\n")

    assert "`Severity`" in only_finding(doctor(repo), "problems")["detail"]


@pytest.mark.parametrize("line", ["```foo``` bar", "````foo`bar", "```ts `x`"])
def test_a_line_that_starts_with_backticks_but_is_a_code_span_does_not_open_a_block(repo, line):
    path = repo / expected.GUIDELINES_FOLDER / "review-policy.md"
    path.write_text(f"# Review policy\n\n{line}\n\n## Severity\n\ntext\n")

    assert doctor(repo).returncode == 0


def test_a_heading_after_a_closed_tilde_block_is_a_section(repo):
    path = repo / expected.GUIDELINES_FOLDER / "review-policy.md"
    path.write_text("# Review policy\n\n~~~markdown\nexample\n~~~\n\n## Severity\n\ntext\n")

    assert doctor(repo).returncode == 0


def test_warning_names_a_retired_key_without_its_value_when_env_still_sets_it(repo):
    (repo / ".env").write_text("KANEO_API_KEY=fake\nKIMAI_API_TOKEN=hunter2-secret\n")
    before = (repo / ".env").read_bytes()

    result = doctor(repo)

    report = json.loads(result.stdout)
    assert result.returncode == 0
    assert [warning["check"] for warning in report["warnings"]] == ["env-retired-key"]
    assert "KIMAI_API_TOKEN" in report["warnings"][0]["detail"]
    assert "hunter2-secret" not in result.stdout + result.stderr
    assert (repo / ".env").read_bytes() == before


def test_warning_names_a_retired_key_on_the_first_line_when_env_starts_with_a_byte_order_mark(repo):
    (repo / ".env").write_bytes("\ufeffKIMAI_API_TOKEN=hunter2-secret\nKANEO_API_KEY=fake\n".encode())

    result = doctor(repo)

    report = json.loads(result.stdout)
    assert [warning["check"] for warning in report["warnings"]] == ["env-retired-key"]
    assert "KIMAI_API_TOKEN" in report["warnings"][0]["detail"]
    assert "hunter2-secret" not in result.stdout + result.stderr


def test_no_warning_when_env_has_no_retired_key(repo):
    assert json.loads(doctor(repo).stdout)["warnings"] == []


def write_settings(repo, allow):
    (repo / ".claude").mkdir(exist_ok=True)
    (repo / ".claude/settings.json").write_text(json.dumps({"permissions": {"allow": allow}}))


def test_warning_names_each_entry_when_the_allow_list_lacks_a_command_or_keeps_a_retired_one(repo):
    write_settings(repo, ["Bash(rnfab kaneo *)", "Bash(rnfab notify *)", "Bash(rnfab digest *)"])
    before = (repo / ".claude/settings.json").read_bytes()

    result = doctor(repo)

    report = json.loads(result.stdout)
    assert result.returncode == 0
    details = [warning["detail"] for warning in report["warnings"] if warning["check"] == "settings-allow"]
    assert len(details) == 2
    assert any("Bash(rnfab preflight *)" in detail for detail in details)
    assert any("Bash(rnfab digest *)" in detail for detail in details)
    assert (repo / ".claude/settings.json").read_bytes() == before


@pytest.mark.parametrize("linked", [".claude/settings.json", ".claude"])
def test_warning_and_the_link_is_not_followed_when_the_settings_file_or_its_folder_is_a_link(repo, tmp_path, linked):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "settings.json").write_text(json.dumps({"permissions": {"allow": ["Bash(rnfab digest *)"]}}))
    if linked == ".claude":
        (repo / ".claude").symlink_to(outside)
    else:
        (repo / ".claude").mkdir()
        (repo / ".claude/settings.json").symlink_to(outside / "settings.json")

    report = json.loads(doctor(repo).stdout)

    assert [warning["check"] for warning in report["warnings"]] == ["settings-allow"]
    assert linked in report["warnings"][0]["detail"]
    assert "is a link" in report["warnings"][0]["detail"]


@pytest.mark.parametrize("settings", [None, "{}", '{"permissions": {}}'])
def test_no_warning_when_the_repo_has_no_allow_list(repo, settings):
    if settings is not None:
        (repo / ".claude").mkdir()
        (repo / ".claude/settings.json").write_text(settings)

    assert json.loads(doctor(repo).stdout)["warnings"] == []


def test_warning_when_the_settings_file_is_not_json(repo):
    (repo / ".claude").mkdir()
    (repo / ".claude/settings.json").write_text("{ nope")

    report = json.loads(doctor(repo).stdout)

    assert [warning["check"] for warning in report["warnings"]] == ["settings-allow"]
