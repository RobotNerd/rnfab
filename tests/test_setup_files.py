"""`rnfab setup files`: a repo's files brought to the state `rnfab doctor --files` expects."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

DEFAULT_DOCS = Path(__file__).resolve().parent.parent / "rnfab/guidelines"
DOC_NAMES = ("commit-conventions.md", "documentation-style.md", "review-policy.md", "task-style.md", "testing.md")
DOCS_FOLDER = "docs/guidelines"

ANSWERS = {
    "format_command": "",
    "kaneo": {"project_slug": "EX", "url": "https://kaneo.example.com", "workspace_id": "workspace-1"},
    "lint_command": "ruff check .",
    "outline": {"url": "https://outline.example.com"},
    "test_command": "pytest",
}

OLD_CONFIG = """\
# The config format this file follows.
config_version = 1
branch_prefix = "ex-"
format_command = ""
lint_command = ""
remote = "origin"
test_command = "pytest"
# Retired.
tick_interval_minutes = 5
throwaway_test_dir = ".sdlc/local/throwaway-tests"

[kaneo]
# The project.
project_id = "project-1"
project_slug = "EX"
url = "https://kaneo.example.com"

[time_tracking]
# Kimai.
url = "https://kimai.example.com"

[outline]
collection_id = "collection-1"
url = "https://outline.example.com"
"""

OLD_ENV_EXAMPLE = """\
# My keys.
KANEO_API_KEY=
KIMAI_API_TOKEN=
MY_OWN_KEY=
"""

OLD_SETTINGS = """\
{
  "permissions": {
    "allow": [
      "mcp__plugin_sdlc-llm_kaneo__get_task",
      "Bash(git *)"
    ]
  }
}
"""


@pytest.fixture(autouse=True)
def isolated_git(tmp_path, monkeypatch):
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def git(repo, *arguments, check=True):
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    return subprocess.run(
        ["git", *identity, *arguments], capture_output=True, check=check, cwd=repo, stdin=subprocess.DEVNULL, text=True
    )


def make_repo(tmp_path, branch="rnfab-setup", files=None):
    """Make a git repo on `branch` with one commit holding `files` (path to text), which may be empty."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "--quiet", "-b", branch)
    for name, content in {"README.md": "x\n", **(files or {})}.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(content)
    git(repo, "add", "-A")
    git(repo, "commit", "--quiet", "-m", "first")
    return repo


def old_layout(tmp_path, branch="rnfab-setup"):
    repo = make_repo(
        tmp_path,
        branch,
        {
            ".claude/settings.json": OLD_SETTINGS,
            ".env.example": OLD_ENV_EXAMPLE,
            ".gitignore": ".env\n.sdlc/local/\n*.pyc\n",
            ".sdlc/config.toml": OLD_CONFIG,
        },
    )
    (repo / ".sdlc/local").mkdir()
    (repo / ".sdlc/local/draft.md").write_text("scratch\n")
    return repo


def setup_files(repo, *arguments, answers=ANSWERS):
    command = [sys.executable, "-m", "rnfab", "setup", "files", *arguments]
    if answers is not None:
        command += ["--json", json.dumps(answers)]
    return subprocess.run(command, capture_output=True, check=False, cwd=repo, stdin=subprocess.DEVNULL, text=True)


def changes_of(result):
    return json.loads(result.stdout)["changes"]


def snapshot(repo):
    """Return a hash of every file outside .git, by path."""
    return {
        path.relative_to(repo).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(repo.rglob("*"))
        if path.is_file() and ".git" not in path.relative_to(repo).parts[:1]
    }


def test_files_are_created_then_nothing_changes_when_a_new_repo_is_set_up_twice(tmp_path):
    repo = make_repo(tmp_path)

    first = setup_files(repo)
    after_first = snapshot(repo)
    second = setup_files(repo)

    assert first.returncode == 0, first.stderr
    for name in (".rnfab/config.toml", ".gitignore", ".env.example", ".env"):
        assert (repo / name).is_file()
    config = tomllib.loads((repo / ".rnfab/config.toml").read_text())
    assert config["kaneo"]["project_slug"] == "EX"
    assert config["kaneo"]["project_id"] == ""
    assert config["branch_prefix"] == "ex-"
    assert config["test_command"] == "pytest"
    assert (repo / ".env").read_text().splitlines()[0].endswith("=")
    assert all(line.endswith("=") for line in (repo / ".env").read_text().splitlines())
    assert git(repo, "check-ignore", ".env", check=False).returncode == 0
    for name in DOC_NAMES:
        assert (repo / DOCS_FOLDER / name).read_text() == (DEFAULT_DOCS / name).read_text()
    assert second.returncode == 0
    assert changes_of(second) == []
    assert json.loads(second.stdout)["message"] == "nothing to change"
    assert snapshot(repo) == after_first


def test_the_other_four_docs_are_created_and_an_existing_one_is_untouched_when_a_repo_has_its_own_testing_doc(tmp_path):
    own = "# Testing\n\nOur own rules.\n"
    repo = make_repo(tmp_path, files={f"{DOCS_FOLDER}/testing.md": own})

    result = setup_files(repo)

    assert result.returncode == 0, result.stderr
    created = [change["file"] for change in changes_of(result) if change["file"].startswith(DOCS_FOLDER)]
    assert created == [f"{DOCS_FOLDER}/{name}" for name in DOC_NAMES if name != "testing.md"]
    assert (repo / DOCS_FOLDER / "testing.md").read_text() == own
    for name in DOC_NAMES:
        assert (repo / DOCS_FOLDER / name).is_file()


def test_no_doc_is_changed_when_the_docs_exist_even_if_they_differ_from_the_defaults(tmp_path):
    docs = {f"{DOCS_FOLDER}/{name}": "" if name == "task-style.md" else f"# {name}\n" for name in DOC_NAMES}
    repo = make_repo(tmp_path, files=docs)

    result = setup_files(repo)

    assert [change for change in changes_of(result) if change["file"].startswith(DOCS_FOLDER)] == []
    for path, content in docs.items():
        assert (repo / path).read_text() == content


def test_no_doc_is_created_when_dry_run_is_used(tmp_path):
    repo = make_repo(tmp_path)

    result = setup_files(repo, "--dry-run")

    assert len([change for change in changes_of(result) if change["file"].startswith(DOCS_FOLDER)]) == len(DOC_NAMES)
    assert not (repo / DOCS_FOLDER).exists()


def test_folder_is_moved_and_cleaned_when_a_repo_has_the_old_layout(tmp_path):
    repo = old_layout(tmp_path)

    result = setup_files(repo)

    assert result.returncode == 0, result.stderr
    assert not (repo / ".sdlc").exists()
    assert (repo / ".rnfab/local/draft.md").read_text() == "scratch\n"
    new = (repo / ".rnfab/config.toml").read_text()
    old = OLD_CONFIG.splitlines()
    differing = [line for line in new.splitlines() if line not in old]
    assert differing == [
        'lint_command = "ruff check ."',
        'throwaway_test_dir = ".rnfab/local/throwaway-tests"',
        'workspace_id = "workspace-1"',
    ]
    removed = [line for line in old if line not in new.splitlines()]
    assert removed == [
        'lint_command = ""',
        "# Retired.",
        "tick_interval_minutes = 5",
        'throwaway_test_dir = ".sdlc/local/throwaway-tests"',
        "[time_tracking]",
        "# Kimai.",
        'url = "https://kimai.example.com"',
    ]
    assert "# The project." in new
    assert tomllib.loads(new)["kaneo"]["workspace_id"] == "workspace-1"
    assert (repo / ".gitignore").read_text() == ".env\n.rnfab/local/\n*.pyc\n"
    example = (repo / ".env.example").read_text().splitlines()
    assert "KIMAI_API_TOKEN=" not in example
    assert "MY_OWN_KEY=" in example
    assert {"DISCORD_WEBHOOK_URL=", "OUTLINE_API_KEY=", "TELEGRAM_BOT_TOKEN=", "TELEGRAM_CHAT_ID="} <= set(example)
    settings = (repo / ".claude/settings.json").read_text()
    assert "mcp__plugin_rnfab_kaneo__get_task" in settings
    assert "sdlc-llm" not in settings
    assert json.loads(settings)["permissions"]["allow"][1] == "Bash(git *)"


def test_the_old_folder_is_merged_when_the_new_one_exists(tmp_path):
    repo = old_layout(tmp_path)
    (repo / ".rnfab/local").mkdir(parents=True)
    (repo / ".rnfab/local/other.md").write_text("kept\n")
    (repo / ".sdlc/config.toml").rename(repo / ".sdlc/moved.toml")
    git(repo, "add", "-A")
    git(repo, "commit", "--quiet", "-m", "second")
    (repo / ".rnfab/config.toml").write_text(OLD_CONFIG)
    git(repo, "add", "-A")
    git(repo, "commit", "--quiet", "-m", "third")

    result = setup_files(repo)

    assert result.returncode == 0, result.stderr
    assert not (repo / ".sdlc").exists()
    assert (repo / ".rnfab/local/draft.md").read_text() == "scratch\n"
    assert (repo / ".rnfab/local/other.md").read_text() == "kept\n"
    assert (repo / ".rnfab/moved.toml").is_file()


@pytest.mark.parametrize("arguments", [(), ("--dry-run",)])
@pytest.mark.parametrize("linked", [".sdlc", ".rnfab"])
def test_exit_1_and_nothing_changes_when_a_config_folder_is_a_link(tmp_path, arguments, linked):
    repo = old_layout(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("not the repo's\n")
    if linked == ".sdlc":
        (repo / ".rnfab").mkdir()
        (repo / ".rnfab/keep.txt").write_text("x\n")
        git(repo, "rm", "-r", "--quiet", "--cached", ".sdlc")
        shutil.rmtree(repo / ".sdlc")
        (repo / ".sdlc").symlink_to(outside)
    else:
        (repo / ".rnfab").symlink_to(outside)
    git(repo, "add", "-A")
    git(repo, "commit", "--quiet", "-m", "link")
    before = snapshot(repo)

    result = setup_files(repo, *arguments)

    assert result.returncode == 1
    assert linked in result.stderr
    assert (repo / linked).is_symlink()
    assert snapshot(repo) == before
    assert [path.name for path in outside.iterdir()] == ["secret.txt"]


def test_nothing_changes_when_both_folders_hold_a_config(tmp_path):
    repo = old_layout(tmp_path)
    (repo / ".rnfab").mkdir()
    (repo / ".rnfab/config.toml").write_text(OLD_CONFIG)
    git(repo, "add", "-A")
    git(repo, "commit", "--quiet", "-m", "second")
    before = snapshot(repo)

    result = setup_files(repo)

    assert result.returncode == 1
    assert ".sdlc/config.toml" in result.stderr
    assert snapshot(repo) == before


def test_only_the_missing_key_is_added_when_a_repo_is_partly_updated(tmp_path):
    config = OLD_CONFIG.replace("tick_interval_minutes = 5\n", "").replace(".sdlc/local", ".rnfab/local")
    config = config.split("[time_tracking]")[0] + "[outline]" + config.split("[outline]")[1]
    repo = make_repo(
        tmp_path,
        files={
            ".env": "KANEO_API_KEY=abc\n",
            ".env.example": "\n".join(f"{key}=" for key in ("DISCORD_WEBHOOK_URL", "KANEO_API_KEY", "OUTLINE_API_KEY"))
            + "\nTELEGRAM_BOT_TOKEN=\nTELEGRAM_CHAT_ID=\n",
            ".gitignore": ".env\n.rnfab/local/\n",
            ".rnfab/config.toml": config,
            **{f"{DOCS_FOLDER}/{name}": (DEFAULT_DOCS / name).read_text() for name in DOC_NAMES},
        },
    )

    answers = {**ANSWERS, "lint_command": ""}
    first = setup_files(repo, answers=answers)
    second = setup_files(repo, answers=answers)

    assert [change["change"] for change in changes_of(first)] == ["add kaneo.workspace_id to .rnfab/config.toml"]
    updated = (repo / ".rnfab/config.toml").read_text()
    assert tomllib.loads(updated)["kaneo"]["workspace_id"] == "workspace-1"
    # The key lands in [kaneo], and the table order is unchanged.
    assert updated.index("workspace_id") < updated.index("[outline]")
    assert changes_of(second) == []


def test_a_key_goes_inside_its_table_when_the_tables_are_in_another_order(tmp_path):
    config = (
        'config_version = 1\nbranch_prefix = "ex-"\nformat_command = ""\nlint_command = ""\nremote = "origin"\n'
        'test_command = ""\nthrowaway_test_dir = ".rnfab/local/t"\n\n'
        '[outline]\ncollection_id = "c"\nurl = "u"\n\n# Last.\n[kaneo]\nproject_id = "p"\nproject_slug = "EX"\n'
        'url = "u"\n\n[notify]\nenabled = true\n'
    )
    repo = make_repo(tmp_path, files={".gitignore": ".env\n.rnfab/local/\n", ".rnfab/config.toml": config})

    result = setup_files(repo)

    assert result.returncode == 0, result.stderr
    parsed = tomllib.loads((repo / ".rnfab/config.toml").read_text())
    assert parsed["kaneo"]["workspace_id"] == "workspace-1"
    assert parsed["notify"] == {"enabled": True}
    assert "# Last.\n[kaneo]" in (repo / ".rnfab/config.toml").read_text()


def test_an_existing_env_is_untouched_when_setup_runs(tmp_path):
    repo = make_repo(tmp_path, files={".env": "KANEO_API_KEY=secret-value\n"})
    git(repo, "rm", "--quiet", "--cached", ".env")
    git(repo, "commit", "--quiet", "-m", "untrack")
    before = (repo / ".env").read_bytes()

    result = setup_files(repo)

    assert result.returncode == 0, result.stderr
    assert (repo / ".env").read_bytes() == before
    assert ".env" not in [change["file"] for change in changes_of(result)]
    assert "secret-value" not in result.stdout + result.stderr


def test_same_list_and_no_change_when_dry_run_is_used(tmp_path):
    repo = old_layout(tmp_path)
    before = snapshot(repo)

    dry = setup_files(repo, "--dry-run")
    after_dry = snapshot(repo)
    left_alone = (repo / ".sdlc/local/draft.md").is_file() and not (repo / ".rnfab").exists()
    real = setup_files(repo)

    assert dry.returncode == 0, dry.stderr
    assert json.loads(dry.stdout)["dry_run"] is True
    assert after_dry == before
    assert left_alone
    assert changes_of(dry) == changes_of(real)
    assert changes_of(real)


def test_nothing_changes_when_there_are_uncommitted_changes_off_the_setup_branch(tmp_path):
    repo = make_repo(tmp_path, branch="main")
    (repo / "README.md").write_text("edited\n")
    before = snapshot(repo)

    refused = setup_files(repo)
    after_refusal = snapshot(repo)
    git(repo, "switch", "--quiet", "-c", "rnfab-setup")
    allowed = setup_files(repo)

    assert refused.returncode == 1
    assert "uncommitted" in refused.stderr
    assert after_refusal == before
    assert allowed.returncode == 0, allowed.stderr
    assert (repo / ".rnfab/config.toml").is_file()


def test_exit_1_names_the_answer_when_the_project_slug_is_missing(tmp_path):
    repo = make_repo(tmp_path)
    answers = {**ANSWERS, "kaneo": {"url": "https://kaneo.example.com"}}

    result = setup_files(repo, answers=answers)

    assert result.returncode == 1
    assert "kaneo.project_slug" in result.stderr
    assert not (repo / ".rnfab").exists()
    assert not (repo / ".env").exists()


def test_the_config_is_kept_when_it_is_not_valid_toml(tmp_path):
    repo = make_repo(tmp_path, files={".rnfab/config.toml": 'config_version = 1\nbranch_prefix = "oops\n'})
    before = (repo / ".rnfab/config.toml").read_bytes()

    result = setup_files(repo)

    assert result.returncode == 1
    assert ".rnfab/config.toml" in result.stderr
    assert (repo / ".rnfab/config.toml").read_bytes() == before
    assert not (repo / ".env").exists()


def test_the_config_is_kept_when_a_table_cannot_take_a_new_key(tmp_path):
    config = OLD_CONFIG.replace(".sdlc/local", ".rnfab/local").split("[kaneo]")[0] + 'kaneo = "text"\n'
    repo = make_repo(tmp_path, files={".rnfab/config.toml": config})
    before = (repo / ".rnfab/config.toml").read_bytes()

    result = setup_files(repo)

    assert result.returncode == 1
    assert "kaneo" in result.stderr
    assert (repo / ".rnfab/config.toml").read_bytes() == before


def test_exit_1_naming_the_key_and_where_it_goes_when_a_config_still_sets_the_chat_id(tmp_path):
    config = OLD_CONFIG.replace(".sdlc/local", ".rnfab/local") + (
        '\n[notify]\nenabled = true\n\n[[notify.channels]]\nchat_id = "123"\nrole = "failover"\ntype = "telegram"\n'
    )
    repo = make_repo(tmp_path, files={".rnfab/config.toml": config})
    before = snapshot(repo)

    result = setup_files(repo)

    assert result.returncode == 1
    assert "notify.channels.chat_id" in result.stderr
    assert "TELEGRAM_CHAT_ID" in result.stderr
    assert snapshot(repo) == before
    assert not (repo / ".env").exists()


@pytest.mark.parametrize("arguments", [(), ("--dry-run",)])
def test_exit_1_and_nothing_changes_when_gitignore_unignores_env(tmp_path, arguments):
    repo = make_repo(tmp_path, files={".gitignore": ".env\n!.env\n"})
    before = snapshot(repo)

    result = setup_files(repo, *arguments)

    assert result.returncode == 1
    assert ".env" in result.stderr
    assert snapshot(repo) == before


def test_exit_1_and_nothing_changes_when_gitignore_unignores_env_and_env_exists(tmp_path):
    repo = make_repo(tmp_path, files={".gitignore": ".env\n!.env\n"})
    (repo / ".env").write_text("KANEO_API_KEY=secret\n")
    before = snapshot(repo)

    result = setup_files(repo)

    assert result.returncode == 1
    assert ".env" in result.stderr
    assert snapshot(repo) == before


@pytest.mark.parametrize("arguments", [(), ("--dry-run",)])
def test_exit_1_and_nothing_changes_when_gitignore_is_a_link_with_the_lines(tmp_path, arguments):
    repo = make_repo(tmp_path)
    (repo / "shared-ignore").write_text(".env\n.rnfab/local/\n")
    (repo / ".gitignore").symlink_to("shared-ignore")
    git(repo, "add", "-A")
    git(repo, "commit", "--quiet", "-m", "link")
    before = snapshot(repo)

    result = setup_files(repo, *arguments)

    assert result.returncode == 1
    assert ".gitignore" in result.stderr
    assert (repo / ".gitignore").is_symlink()
    assert snapshot(repo) == before
    assert not (repo / ".env").exists()


@pytest.mark.parametrize("arguments", [(), ("--dry-run",)])
def test_exit_1_and_nothing_changes_when_env_is_tracked_but_missing_from_the_folder(tmp_path, arguments):
    repo = make_repo(tmp_path, files={".gitignore": ".env\n.rnfab/local/\n"})
    (repo / ".env").write_text("KANEO_API_KEY=secret\n")
    git(repo, "add", "--force", ".env")
    git(repo, "commit", "--quiet", "-m", "track")
    (repo / ".env").unlink()
    before = snapshot(repo)

    result = setup_files(repo, *arguments)

    assert result.returncode == 1
    assert ".env" in result.stderr
    assert "tracked" in result.stderr
    assert snapshot(repo) == before
    assert not (repo / ".env").exists()


def test_exit_1_and_nothing_changes_when_a_later_gitignore_line_unignores_the_scratch_folder(tmp_path):
    repo = make_repo(tmp_path, files={".gitignore": ".env\n.rnfab/local/\n!.rnfab/local/\n"})
    before = snapshot(repo)

    result = setup_files(repo)

    assert result.returncode == 1
    assert ".rnfab/local" in result.stderr
    assert snapshot(repo) == before


def test_env_is_created_when_the_planned_gitignore_line_ignores_it(tmp_path):
    repo = make_repo(tmp_path, files={".gitignore": "*.pyc\n"})

    result = setup_files(repo, "--dry-run")
    created = setup_files(repo)

    assert result.returncode == 0, result.stderr
    assert {"change": "add .env to .gitignore", "file": ".gitignore"} in changes_of(result)
    assert created.returncode == 0, created.stderr
    assert git(repo, "check-ignore", ".env", check=False).returncode == 0


def test_exit_1_and_nothing_changes_when_env_example_is_a_link(tmp_path):
    repo = make_repo(tmp_path, files={".gitignore": ".env\n.rnfab/local/\n"})
    (repo / ".env").write_text("KANEO_API_KEY=secret\n")
    (repo / ".env.example").symlink_to(".env")
    before = snapshot(repo)

    result = setup_files(repo)

    assert result.returncode == 1
    assert ".env.example" in result.stderr
    assert (repo / ".env.example").is_symlink()
    assert snapshot(repo) == before


@pytest.mark.parametrize("arguments", [(), ("--dry-run",)])
@pytest.mark.parametrize("linked", [".claude/settings.json", ".claude"])
def test_exit_1_and_nothing_changes_when_the_settings_file_or_its_folder_is_a_link(tmp_path, arguments, linked):
    repo = make_repo(tmp_path, files={".gitignore": ".env\n.rnfab/local/\n"})
    outside = tmp_path / "outside"
    outside.mkdir()
    private = '{"permissions": {"allow": []}, "env": {"TOKEN": "private"}}\n'
    if linked == ".claude":
        (outside / "settings.json").write_text(private)
        (repo / ".claude").symlink_to(outside)
    else:
        (outside / "shared.json").write_text(private)
        (repo / ".claude").mkdir()
        (repo / ".claude/settings.json").symlink_to(outside / "shared.json")
    before = snapshot(repo)
    outside_before = snapshot(outside)

    result = setup_files(repo, *arguments)

    assert result.returncode == 1
    assert linked in result.stderr
    assert (repo / linked).is_symlink()
    assert snapshot(repo) == before
    assert snapshot(outside) == outside_before


def test_a_dangling_env_link_stays_when_setup_runs(tmp_path):
    repo = make_repo(tmp_path)
    (repo / ".env").symlink_to("nowhere/.env")

    result = setup_files(repo)

    assert result.returncode == 0, result.stderr
    assert all(change["file"] != ".env" for change in changes_of(result))
    assert (repo / ".env").is_symlink()
    assert os.readlink(repo / ".env") == "nowhere/.env"
    assert not (repo / "nowhere").exists()


def test_the_new_env_is_private_and_no_temporary_file_is_left_when_setup_runs(tmp_path):
    repo = make_repo(tmp_path)

    result = setup_files(repo)

    assert result.returncode == 0, result.stderr
    assert (repo / ".env").stat().st_mode & 0o777 == 0o600
    assert not [path for path in repo.rglob("*.tmp") if ".git" not in path.relative_to(repo).parts[:1]]


def test_exit_1_when_an_untracked_file_exists_and_git_hides_untracked_files(tmp_path):
    repo = make_repo(tmp_path, branch="main")
    git(repo, "config", "status.showUntrackedFiles", "no")
    (repo / "notes.txt").write_text("mine\n")
    before = snapshot(repo)

    result = setup_files(repo)

    assert result.returncode == 1
    assert "uncommitted" in result.stderr
    assert snapshot(repo) == before


def test_config_bytes_outside_the_edits_stay_when_the_config_uses_crlf_and_has_no_final_newline(tmp_path):
    config = (
        'config_version = 1\nbranch_prefix = "ex-"\nformat_command = ""\nlint_command = ""\nremote = "origin"\n'
        'test_command = ""\nthrowaway_test_dir = ".sdlc/local/t"  # kept in .sdlc/ for now\n\n'
        '[kaneo]\nproject_id = "p"\nproject_slug = "EX"\nurl = "https://kaneo.example.com"\n\n'
        '[outline]\ncollection_id = "c"\nurl = "https://outline.example.com"'
    ).replace("\n", "\r\n")
    repo = make_repo(tmp_path, files={".rnfab/config.toml": config})

    result = setup_files(repo, answers={**ANSWERS, "lint_command": "", "test_command": ""})

    assert result.returncode == 0, result.stderr
    expected_text = config.replace('".sdlc/local/t"', '".rnfab/local/t"').replace(
        'url = "https://kaneo.example.com"\r\n', 'url = "https://kaneo.example.com"\r\nworkspace_id = "workspace-1"\r\n'
    )
    assert (repo / ".rnfab/config.toml").read_bytes() == expected_text.encode()


def test_exit_1_naming_the_answer_when_a_required_answer_is_empty(tmp_path):
    repo = make_repo(tmp_path)
    answers = {**ANSWERS, "kaneo": {**ANSWERS["kaneo"], "url": ""}}

    result = setup_files(repo, answers=answers)

    assert result.returncode == 1
    assert "kaneo.url" in result.stderr
    assert not (repo / ".rnfab").exists()


def test_an_empty_field_is_filled_when_an_answer_gives_its_value(tmp_path):
    config = OLD_CONFIG.replace(".sdlc/local", ".rnfab/local").replace(
        'url = "https://outline.example.com"', 'url = ""  # set me'
    )
    repo = make_repo(tmp_path, files={".rnfab/config.toml": config})

    result = setup_files(repo)

    assert result.returncode == 0, result.stderr
    assert tomllib.loads((repo / ".rnfab/config.toml").read_text())["outline"]["url"] == "https://outline.example.com"
    assert 'url = "https://outline.example.com"  # set me\n' in (repo / ".rnfab/config.toml").read_text()


def test_exit_1_when_an_existing_required_field_is_empty_and_no_answer_fills_it(tmp_path):
    config = OLD_CONFIG.replace(".sdlc/local", ".rnfab/local").replace(
        'url = "https://outline.example.com"', 'url = ""'
    )
    repo = make_repo(tmp_path, files={".rnfab/config.toml": config})

    result = setup_files(repo, answers={})

    assert result.returncode == 1
    assert "outline.url" in result.stderr


@pytest.mark.parametrize("line", ["project_slug = 7", "project_slug = true", 'project_slug = ["EX"]'])
def test_exit_1_naming_the_key_and_nothing_changes_when_a_required_value_is_not_text(tmp_path, line):
    config = OLD_CONFIG.replace(".sdlc/local", ".rnfab/local").replace('project_slug = "EX"', line)
    repo = make_repo(tmp_path, files={".rnfab/config.toml": config})
    before = snapshot(repo)

    result = setup_files(repo)

    assert result.returncode == 1
    assert "kaneo.project_slug" in result.stderr
    assert snapshot(repo) == before


def test_exit_1_when_the_answers_name_an_unknown_key(tmp_path):
    repo = make_repo(tmp_path)

    result = setup_files(repo, answers={**ANSWERS, "colour": "red"})

    assert result.returncode == 1
    assert "colour" in result.stderr
    assert Path(repo / ".rnfab").exists() is False


def test_each_line_keeps_its_own_ending_and_new_lines_use_the_most_common_one_when_endings_are_mixed(tmp_path):
    config = (
        'config_version = 1\nbranch_prefix = "ex-"\r\nformat_command = ""\nlint_command = ""\nremote = "origin"\n'
        'test_command = ""\nthrowaway_test_dir = ".rnfab/local/t"\n\n'
        '[kaneo]\nproject_id = "p"\nproject_slug = "EX"\nurl = "https://kaneo.example.com"\n\n'
        '[outline]\ncollection_id = "c"\nurl = "https://outline.example.com"\n'
    )
    repo = make_repo(tmp_path, files={".rnfab/config.toml": config})

    result = setup_files(repo, answers={**ANSWERS, "lint_command": "", "test_command": ""})

    assert result.returncode == 0, result.stderr
    expected_text = config.replace(
        'url = "https://kaneo.example.com"\n', 'url = "https://kaneo.example.com"\nworkspace_id = "workspace-1"\n'
    )
    assert (repo / ".rnfab/config.toml").read_bytes() == expected_text.encode()


def test_a_comment_at_the_top_of_the_config_stays_when_a_retired_key_follows_it(tmp_path):
    config = "# My project's settings.\n# Keep this header.\ntick_interval_minutes = 5\n" + OLD_CONFIG.replace(
        ".sdlc/local", ".rnfab/local"
    ).replace("tick_interval_minutes = 5\n", "")
    repo = make_repo(tmp_path, files={".rnfab/config.toml": config})

    result = setup_files(repo)

    assert result.returncode == 0, result.stderr
    new = (repo / ".rnfab/config.toml").read_text()
    assert new.startswith("# My project's settings.\n# Keep this header.\n# The config format")
    assert "tick_interval_minutes" not in new


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("fixtures/my.sdlc/tests", "fixtures/my.sdlc/tests"),
        ("tests/.sdlc/local", "tests/.sdlc/local"),
        (".sdlc/local/a/.sdlc/b", ".rnfab/local/a/.sdlc/b"),
        (".sdlc", ".rnfab"),
        ("./.sdlc/local/throwaway-tests", "./.rnfab/local/throwaway-tests"),
        ("./.sdlc", "./.rnfab"),
        ("./fixtures/.sdlc/local", "./fixtures/.sdlc/local"),
    ],
)
def test_only_a_leading_old_folder_is_moved_when_the_test_dir_is_a_path(tmp_path, before, after):
    config = OLD_CONFIG.replace(".sdlc/local/throwaway-tests", before)
    repo = make_repo(tmp_path, files={".rnfab/config.toml": config})

    result = setup_files(repo)

    assert result.returncode == 0, result.stderr
    assert tomllib.loads((repo / ".rnfab/config.toml").read_text())["throwaway_test_dir"] == after


def test_a_supplied_test_dir_under_the_old_folder_is_moved_in_the_first_run(tmp_path):
    config = OLD_CONFIG.replace('throwaway_test_dir = ".sdlc/local/throwaway-tests"\n', "")
    repo = make_repo(tmp_path, files={".rnfab/config.toml": config})

    first = setup_files(repo, answers={**ANSWERS, "throwaway_test_dir": ".sdlc/local/mine"})
    second = setup_files(repo, answers={**ANSWERS, "throwaway_test_dir": ".sdlc/local/mine"})

    assert first.returncode == 0, first.stderr
    assert tomllib.loads((repo / ".rnfab/config.toml").read_text())["throwaway_test_dir"] == ".rnfab/local/mine"
    assert changes_of(second) == []


def test_a_supplied_test_dir_with_a_leading_dot_slash_is_moved_in_the_first_run(tmp_path):
    config = OLD_CONFIG.replace('throwaway_test_dir = ".sdlc/local/throwaway-tests"\n', "")
    repo = make_repo(tmp_path, files={".rnfab/config.toml": config})

    result = setup_files(repo, answers={**ANSWERS, "throwaway_test_dir": "./.sdlc/local/mine"})

    assert result.returncode == 0, result.stderr
    assert tomllib.loads((repo / ".rnfab/config.toml").read_text())["throwaway_test_dir"] == "./.rnfab/local/mine"


def test_the_answer_is_written_as_valid_toml_when_it_holds_an_emoji_and_control_characters(tmp_path):
    command = "echo \u2705 \U0001f389\tdone\x7f\x01"
    repo = make_repo(tmp_path)

    result = setup_files(repo, answers={**ANSWERS, "lint_command": command})

    assert result.returncode == 0, result.stderr
    assert tomllib.loads((repo / ".rnfab/config.toml").read_text())["lint_command"] == command


def test_exit_1_and_no_file_when_an_answer_holds_a_lone_surrogate(tmp_path):
    repo = make_repo(tmp_path)

    result = setup_files(repo, "--dry-run", answers={**ANSWERS, "lint_command": "bad\ud800"})

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert not (repo / ".rnfab").exists()


def test_an_existing_required_field_with_only_spaces_counts_as_empty(tmp_path):
    config = OLD_CONFIG.replace(".sdlc/local", ".rnfab/local").replace(
        'url = "https://kaneo.example.com"', 'url = "  "'
    )
    repo = make_repo(tmp_path, files={".rnfab/config.toml": config})

    refused = setup_files(repo, answers={})
    filled = setup_files(repo)

    assert refused.returncode == 1
    assert "kaneo.url" in refused.stderr
    assert filled.returncode == 0, filled.stderr
    assert tomllib.loads((repo / ".rnfab/config.toml").read_text())["kaneo"]["url"] == "https://kaneo.example.com"


def test_an_unrelated_file_with_the_old_temporary_name_and_the_permissions_stay_when_the_config_is_rewritten(tmp_path):
    config = OLD_CONFIG.replace(".sdlc/local", ".rnfab/local")
    repo = make_repo(tmp_path, files={".rnfab/config.toml": config, ".rnfab/config.toml.rnfab-tmp": "precious\n"})
    (repo / ".rnfab/config.toml").chmod(0o640)

    result = setup_files(repo)

    assert result.returncode == 0, result.stderr
    assert (repo / ".rnfab/config.toml").stat().st_mode & 0o777 == 0o640
    assert (repo / ".rnfab/config.toml.rnfab-tmp").read_text() == "precious\n"
    assert sorted(path.name for path in (repo / ".rnfab").iterdir()) == ["config.toml", "config.toml.rnfab-tmp"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores folder permissions")
def test_exit_1_and_the_config_is_kept_when_its_folder_cannot_be_written(tmp_path):
    config = OLD_CONFIG.replace(".sdlc/local", ".rnfab/local")
    repo = make_repo(tmp_path, files={".rnfab/config.toml": config})
    folder = repo / ".rnfab"
    before = snapshot(repo)
    folder.chmod(0o500)
    try:
        result = setup_files(repo)
        names = sorted(path.name for path in folder.iterdir())
    finally:
        folder.chmod(0o700)

    assert result.returncode == 1
    assert names == ["config.toml"]
    assert snapshot(repo) == before


ALLOW_ENTRIES = ["Bash(rnfab kaneo *)", "Bash(rnfab notify *)", "Bash(rnfab preflight *)"]


def test_allow_entries_are_added_and_retired_ones_removed_when_the_allow_list_is_out_of_date(tmp_path):
    allow = '["Bash(git *)", "Bash(rnfab digest *)", "Bash(rnfab kaneo *)"]'
    settings = f'{{\n\t"permissions": {{\n\t\t"allow": {allow}\n\t}}\n}}\n'
    repo = make_repo(tmp_path, files={".claude/settings.json": settings})

    first = setup_files(repo, answers={**ANSWERS, "kaneo": {**ANSWERS["kaneo"], "project_id": "p"}})
    second = setup_files(repo, answers=None)

    assert first.returncode == 0, first.stderr
    text = (repo / ".claude/settings.json").read_text()
    assert json.loads(text)["permissions"]["allow"] == ["Bash(git *)", "Bash(rnfab kaneo *)", *ALLOW_ENTRIES[1:]]
    assert text.startswith('{\n\t"permissions"')
    assert text.endswith("}\n")
    assert [change["change"] for change in changes_of(first) if change["file"] == ".claude/settings.json"] == [
        "remove Bash(rnfab digest *) in .claude/settings.json",
        "add Bash(rnfab notify *) in .claude/settings.json",
        "add Bash(rnfab preflight *) in .claude/settings.json",
    ]
    assert not [change for change in changes_of(second) if change["file"] == ".claude/settings.json"]


@pytest.mark.parametrize("settings", [None, "{}", '{"permissions": {}}', "{ nope"])
def test_settings_are_untouched_when_there_is_no_allow_list_to_complete(tmp_path, settings):
    files = {} if settings is None else {".claude/settings.json": settings}
    repo = make_repo(tmp_path, files=files)

    result = setup_files(repo)

    assert result.returncode == 0, result.stderr
    assert not [change for change in changes_of(result) if change["file"] == ".claude/settings.json"]
    assert ((repo / ".claude/settings.json").read_text() if settings is not None else None) == settings
    assert (repo / ".claude/settings.json").exists() is (settings is not None)
