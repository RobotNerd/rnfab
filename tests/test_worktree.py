"""Secrets and repo checks in linked git worktrees, clones, and submodules."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from kaneo_fake import API_KEY, PROJECT_ID, FakeKaneo
from notify_fakes import SECRET_NAMES

ROOT = Path(__file__).resolve().parent.parent
WRONG_KEY = "fake-wrong-key"
CONFIG = """\
config_version = 1

[kaneo]
project_id = "{project_id}"
project_slug = "EX"
url = "{url}"

[notify]
enabled = true

[[notify.channels]]
api_url = "{telegram_url}"
role = "primary"
type = "telegram"

[outline]
url = "http://127.0.0.1:9"
"""


@pytest.fixture(autouse=True)
def isolated_tools(tmp_path, monkeypatch):
    """Keep the developer's git config, ignore files, and gh sign-in from changing a result."""
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    fake_gh = tmp_path / "bin/gh"
    fake_gh.parent.mkdir()
    fake_gh.write_text("#!/bin/sh\nexit 1\n")
    fake_gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake_gh.parent}{os.pathsep}{os.environ['PATH']}")


@pytest.fixture
def telegram(servers):
    return servers([(200, {"ok": True})])


@pytest.fixture
def repo(tmp_path, telegram):
    kaneo = FakeKaneo([{"id": "task-1", "number": 1, "position": 1, "status": "to-do", "title": "First"}])
    path = tmp_path / "main"
    (path / ".rnfab").mkdir(parents=True)
    config = CONFIG.format(project_id=PROJECT_ID, telegram_url=telegram.url, url=kaneo.url)
    (path / ".rnfab/config.toml").write_text(config)
    (path / ".gitignore").write_text(".env\n")
    git(path, "init", "--quiet")
    git(path, "add", ".")
    git(path, "commit", "--quiet", "--message", "start")
    yield path
    kaneo.close()


@pytest.fixture
def worktree(repo, tmp_path):
    path = tmp_path / "linked"
    git(repo, "worktree", "add", "--quiet", "--detach", str(path))
    return path


def git(cwd, *arguments):
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid"]
    command = ["git", *identity, "-c", "protocol.file.allow=always", *arguments]
    return subprocess.run(command, capture_output=True, check=True, cwd=cwd, text=True).stdout


def rnfab(cwd, *arguments, **variables):
    secrets = {"KANEO_API_KEY", "OUTLINE_API_KEY", *SECRET_NAMES}
    environment = {name: value for name, value in os.environ.items() if name not in secrets}
    return subprocess.run(
        [sys.executable, "-m", "rnfab", *arguments],
        capture_output=True,
        check=False,
        cwd=cwd,
        env={**environment, **variables},
        text=True,
    )


def write_key(checkout, key):
    (checkout / ".env").write_text(f"KANEO_API_KEY={key}\n")


def assert_key_missing(result, env_path):
    assert result.returncode == 1
    assert f"KANEO_API_KEY is not set; add it to {env_path} or" in result.stderr


def test_board_reads_the_main_checkouts_key_when_the_worktree_has_no_env_file(repo, worktree):
    write_key(repo, API_KEY)

    result = rnfab(worktree, "board")

    assert result.returncode == 0, result.stderr
    assert "EX-1" in result.stdout


def test_board_reads_the_main_checkouts_key_when_worktree_paths_are_relative(repo, worktree):
    write_key(repo, API_KEY)
    git_dir = (worktree / ".git").read_text().removeprefix("gitdir:").strip()
    (worktree / ".git").write_text(f"gitdir: {os.path.relpath(git_dir, worktree)}\n")

    result = rnfab(worktree, "board")

    assert result.returncode == 0, result.stderr


def test_notify_reads_the_main_checkouts_secrets_when_the_worktree_has_no_env_file(repo, worktree, telegram):
    (repo / ".env").write_text("TELEGRAM_BOT_TOKEN=fake-token\nTELEGRAM_CHAT_ID=5151\n")

    result = rnfab(worktree, "notify", "--kind", "STOP", "--skill", "work", "--text", "finished")

    assert json.loads(result.stdout) == {"sent_to": "telegram"}
    assert [request["json"]["chat_id"] for request in telegram.requests] == ["5151"]


def test_board_reads_the_worktrees_key_when_both_checkouts_have_an_env_file(repo, worktree):
    write_key(repo, WRONG_KEY)
    write_key(worktree, API_KEY)

    result = rnfab(worktree, "board")

    assert result.returncode == 0, result.stderr


def test_error_names_the_worktrees_env_file_when_only_the_main_checkouts_has_the_key(repo, worktree):
    write_key(repo, API_KEY)
    (worktree / ".env").write_text("OTHER_KEY=other\n")

    assert_key_missing(rnfab(worktree, "board"), worktree / ".env")


@pytest.mark.parametrize("has_own_file", [False, True])
def test_environment_key_wins_when_an_env_file_has_another(repo, worktree, has_own_file):
    write_key(worktree if has_own_file else repo, WRONG_KEY)

    result = rnfab(worktree, "board", KANEO_API_KEY=API_KEY)

    assert result.returncode == 0, result.stderr


def test_error_names_the_main_checkouts_env_file_when_neither_checkout_has_one(repo, worktree):
    assert_key_missing(rnfab(worktree, "board"), repo / ".env")


def test_error_hides_other_values_when_the_main_checkouts_env_file_lacks_the_key(repo, worktree):
    (repo / ".env").write_text("OTHER_KEY=fake-other-value\n")

    result = rnfab(worktree, "board")

    assert_key_missing(result, repo / ".env")
    assert "fake-other-value" not in result.stderr


def test_preflight_names_the_main_checkouts_env_file_when_neither_checkout_has_one(repo, worktree):
    failures = json.loads(rnfab(worktree, "preflight", "EX-1").stdout)["failures"]

    for key in ("KANEO_API_KEY", "OUTLINE_API_KEY"):
        assert any(f"{key} is not set; add it to {repo / '.env'} or" in failure for failure in failures)


def test_error_names_the_clones_own_env_file_when_it_has_none(repo, tmp_path):
    write_key(repo, API_KEY)
    git(tmp_path, "clone", "--quiet", str(repo), "clone")

    assert_key_missing(rnfab(tmp_path / "clone", "board"), tmp_path / "clone/.env")


def test_error_names_the_submodules_own_env_file_when_only_its_parent_has_one(repo, tmp_path):
    parent = tmp_path / "parent"
    parent.mkdir()
    git(parent, "init", "--quiet")
    git(parent, "submodule", "--quiet", "add", str(repo), "child")
    write_key(parent, API_KEY)

    assert_key_missing(rnfab(parent / "child", "board"), parent / "child/.env")


def test_board_reads_the_submodules_key_when_the_submodules_worktree_has_no_env_file(repo, tmp_path):
    parent = tmp_path / "parent"
    parent.mkdir()
    git(parent, "init", "--quiet")
    git(parent, "submodule", "--quiet", "add", str(repo), "child")
    git(parent / "child", "worktree", "add", "--quiet", "--detach", str(tmp_path / "linked"))
    write_key(parent, WRONG_KEY)
    write_key(parent / "child", API_KEY)

    result = rnfab(tmp_path / "linked", "board")

    assert result.returncode == 0, result.stderr


def test_error_names_the_worktrees_own_env_file_when_git_does_not_record_the_main_checkout(repo, tmp_path):
    separate = ["--separate-git-dir", str(tmp_path / "separate")]
    git(tmp_path, "clone", "--quiet", *separate, str(repo), "clone")
    git(tmp_path / "clone", "worktree", "add", "--quiet", "--detach", str(tmp_path / "linked"))

    assert_key_missing(rnfab(tmp_path / "linked", "board"), tmp_path / "linked/.env")


@pytest.mark.parametrize("bare_repo", ["bare.git", "project/.git"])
def test_error_names_the_worktrees_own_env_file_when_its_repo_is_bare(repo, tmp_path, bare_repo):
    git(tmp_path, "clone", "--quiet", "--bare", str(repo), bare_repo)
    write_key((tmp_path / bare_repo).parent, API_KEY)
    git(tmp_path / bare_repo, "worktree", "add", "--quiet", "--detach", str(tmp_path / "linked"))

    assert_key_missing(rnfab(tmp_path / "linked", "board"), tmp_path / "linked/.env")


def test_repo_checks_skip_a_file_when_it_is_under_claude_worktrees(tmp_path):
    git(tmp_path, "init", "--quiet")
    for name in (".gitignore", "pyproject.toml"):
        shutil.copy(ROOT / name, tmp_path)
    badly_formatted = tmp_path / ".claude/worktrees/task/bad.py"
    badly_formatted.parent.mkdir(parents=True)
    badly_formatted.write_text("import os\nx = {  'a':1 }\n")

    outputs = [git(tmp_path, "status", "--porcelain", "--untracked-files=all")]
    for arguments in (["check"], ["format", "--check"]):
        # Beside the interpreter, where pip installs it: the environment may not be activated.
        ruff = shutil.which("ruff", path=f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}")
        result = subprocess.run([ruff, *arguments, "."], capture_output=True, check=False, cwd=tmp_path, text=True)
        assert result.returncode == 0, result.stdout
        outputs.append(result.stdout + result.stderr)

    assert "pyproject.toml" in outputs[0]
    assert not any(".claude" in output for output in outputs)
