"""`rnfab doctor --machine`: the tools and installs on this machine, checked with fake programs and a fake home."""

import json
import os
import shlex
import shutil
import subprocess
import sys
import textwrap

import pytest

CONFIG = """\
config_version = 1
branch_prefix = "ex-"
format_command = ""
lint_command = ""
remote = "origin"
test_command = "fakecheck --all"
throwaway_test_dir = ".rnfab/local/throwaway-tests"

[kaneo]
project_id = "project-1"
project_slug = "EX"
url = "https://kaneo.example.com"
workspace_id = "workspace-1"

[outline]
collection_id = "collection-1"
url = "https://outline.example.com"
"""

OPTIONS_SET = """\
Options for rnfab (rnfab@rnfab):
  \u276f kaneo_url — Kaneo URL (required, set)
  \u276f outline_url — Outline URL (required, set)

Set values with /plugin configure <plugin> in Claude Code.
"""
OPTIONS_OUTLINE_UNSET = OPTIONS_SET.replace(
    "outline_url — Outline URL (required, set)", "outline_url — Outline URL (required, not set)"
)


def git(cwd, *arguments):
    environment = {
        **os.environ,
        "GIT_AUTHOR_EMAIL": "a@example.com",
        "GIT_AUTHOR_NAME": "A",
        "GIT_COMMITTER_EMAIL": "a@example.com",
        "GIT_COMMITTER_NAME": "A",
    }
    return subprocess.run(
        ["git", *arguments], capture_output=True, check=True, cwd=cwd, env=environment, text=True
    ).stdout.strip()


class Machine:
    """A fake machine: a home folder, a folder of fake programs as the whole path, and a git remote."""

    def __init__(self, root):
        self.root = root
        self.home = root / "home"
        self.bin = root / "bin"
        self.home.mkdir()
        self.bin.mkdir()
        self.calls = root / "calls.log"
        self.calls.write_text("")
        self.program("git", f'exec {shutil.which("git")} "$@"')
        self.remote = root / "remote.git"
        self.commits = self.make_remote()
        self.repo = root / "repo"
        (self.repo / ".rnfab").mkdir(parents=True)
        (self.repo / ".rnfab/config.toml").write_text(CONFIG)
        git(self.repo, "init", "--quiet")

    def make_remote(self):
        work = self.root / "work"
        work.mkdir()
        git(work, "init", "--quiet", "--initial-branch=main")
        commits = []
        for number in range(2):
            (work / "file").write_text(str(number))
            git(work, "add", ".")
            git(work, "commit", "--quiet", "-m", f"commit {number}")
            commits.append(git(work, "rev-parse", "HEAD"))
        git(work, "clone", "--bare", "--quiet", ".", str(self.remote))
        return commits

    @property
    def old(self):
        return self.commits[0]

    @property
    def newest(self):
        return self.commits[1]

    def program(self, name, body):
        path = self.bin / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> {self.calls}\n{textwrap.dedent(body)}\n')
        path.chmod(0o755)

    def remove_program(self, name):
        (self.bin / name).unlink()

    def install_command(self, installer="uv", commit=None, vcs=True):
        folder = self.root / ("uv-tools" if installer == "uv" else "pipx-venvs") / "rnfab"
        (folder / "bin").mkdir(parents=True, exist_ok=True)
        (folder / "bin/rnfab").write_text("#!/bin/sh\n")
        (folder / "bin/rnfab").chmod(0o755)
        marker = "uv-receipt.toml" if installer == "uv" else "pipx_metadata.json"
        (folder / marker).write_text("")
        dist_info = folder / "lib/python3.12/site-packages/rnfab-2.0.0.dist-info"
        dist_info.mkdir(parents=True, exist_ok=True)
        record = {"url": str(self.remote)}
        if vcs:
            record["vcs_info"] = {"commit_id": commit or self.newest, "vcs": "git"}
        else:
            record["dir_info"] = {"editable": True}
        (dist_info / "direct_url.json").write_text(json.dumps(record))
        (self.bin / "rnfab").unlink(missing_ok=True)
        (self.bin / "rnfab").symlink_to(folder / "bin/rnfab")

    def install_plugin(self, commit=None):
        plugins = self.home / ".claude/plugins"
        plugins.mkdir(parents=True, exist_ok=True)
        entry = {"scope": "user", "version": "abc", "gitCommitSha": commit or self.newest}
        (plugins / "installed_plugins.json").write_text(json.dumps({"version": 2, "plugins": {"rnfab@rnfab": [entry]}}))

    def install_claude(self, options=OPTIONS_SET):
        self.program("claude", f"printf '%s\\n' {shlex.quote(options)}")

    def link_skills(self, runtime):
        folder = self.home / (".agents/skills" if runtime == "codex" else ".config/opencode/skills")
        folder.mkdir(parents=True, exist_ok=True)
        skills = self.home / ".local/share/rnfab/skills"
        skills.mkdir(parents=True, exist_ok=True)
        (folder / "rnfab").symlink_to(skills)

    def install_codex(self, servers=("kaneo", "outline")):
        listing = json.dumps([{"name": name, "enabled": True} for name in servers])
        self.program("codex", f"printf '%s\\n' {shlex.quote(listing)}")

    def install_opencode(self, servers=("kaneo", "outline")):
        text = "\n".join(f"{name}  connected" for name in servers) or "No MCP servers configured"
        self.program("opencode", f"printf '%s\\n' {shlex.quote(text)}")

    def doctor(self, *arguments):
        environment = {
            "GIT_CONFIG_NOSYSTEM": "1",
            "HOME": str(self.home),
            "PATH": str(self.bin),
            "PYTHONPATH": os.environ["PYTHONPATH"],
        }
        return subprocess.run(
            [sys.executable, "-m", "rnfab", "doctor", *arguments],
            capture_output=True,
            check=False,
            cwd=self.repo,
            env=environment,
            text=True,
            timeout=60,
        )


@pytest.fixture
def machine(tmp_path):
    """A machine with everything set up: gh signed in, Node 20, the Claude Code plugin, and the command."""
    fake = Machine(tmp_path)
    fake.program("gh", "exit 0")
    fake.program("node", "echo v20.11.0")
    fake.program("fakecheck", "exit 0")
    fake.install_claude()
    fake.install_plugin()
    fake.install_command()
    return fake


def report_of(result):
    assert "Traceback" not in result.stderr
    return json.loads(result.stdout)


def only(result, group="problems"):
    report = report_of(result)
    assert len(report[group]) == 1, report
    finding = report[group][0]
    assert all(finding[field] for field in ("check", "detail", "fix"))
    return finding


def test_ok_when_the_machine_is_set_up(machine):
    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    assert report_of(result) == {"ok": True, "problems": [], "warnings": []}


def test_nothing_runs_when_only_files_are_checked(machine):
    machine.doctor("--files")

    # The files group asks git whether .env is tracked. Nothing else runs.
    assert machine.calls.read_text().splitlines() == ["git ls-files -- .env"]


def test_machine_is_checked_when_no_group_is_named(machine):
    machine.program("gh", "exit 1")

    result = machine.doctor()

    assert any(problem["check"] == "gh" for problem in report_of(result)["problems"])


@pytest.mark.parametrize(
    ("break_it", "check", "fix_has"),
    [
        (lambda machine: machine.remove_program("gh"), "gh", "gh auth login"),
        (lambda machine: machine.program("gh", "echo 'not logged in' >&2; exit 1"), "gh", "gh auth login"),
        (lambda machine: machine.remove_program("fakecheck"), "check-command", "fakecheck"),
        (
            lambda machine: machine.install_claude(OPTIONS_OUTLINE_UNSET),
            "plugin-option",
            "claude plugin configure rnfab@rnfab --values-stdin",
        ),
        (lambda machine: machine.install_command(commit=machine.old), "install-mismatch", "uv tool upgrade rnfab"),
        (
            lambda machine: (machine.root / "home/.claude/plugins/installed_plugins.json").unlink(),
            "plugin",
            "claude plugin install",
        ),
    ],
    ids=["gh-missing", "gh-signed-out", "check-program-missing", "option-not-set", "commit-mismatch", "plugin-missing"],
)
def test_problem_with_a_fix_when_an_item_is_broken(machine, break_it, check, fix_has):
    break_it(machine)

    result = machine.doctor("--machine")

    assert result.returncode == 1
    problem = only(result)
    assert problem["check"] == check
    assert fix_has in problem["fix"]


def test_fix_sets_the_option_to_the_url_the_repo_uses(machine):
    machine.install_claude(OPTIONS_OUTLINE_UNSET)

    problem = only(machine.doctor("--machine"))

    assert "outline_url" in problem["detail"]
    assert '{"outline_url": "https://outline.example.com"}' in problem["fix"]


def test_warnings_when_node_is_old_and_the_install_is_behind_main(machine):
    machine.program("node", "echo v18.0.0")
    machine.install_command(commit=machine.old)
    machine.install_plugin(commit=machine.old)

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    report = report_of(result)
    assert report["problems"] == []
    assert sorted(warning["check"] for warning in report["warnings"]) == ["install-behind", "node"]


def test_warning_when_node_is_missing(machine):
    machine.remove_program("node")

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    assert only(result, "warnings")["check"] == "node"


@pytest.mark.parametrize("runtime", ["codex", "opencode"])
def test_problems_when_a_runtime_has_no_skills_link_and_no_servers(machine, runtime):
    getattr(machine, f"install_{runtime}")(servers=())

    result = machine.doctor("--machine")

    assert result.returncode == 1
    details = " ".join(f"{p['check']} {p['detail']}" for p in report_of(result)["problems"])
    assert f"{runtime}-skills" in details
    assert "kaneo" in details
    assert "outline" in details
    assert len(report_of(result)["problems"]) == 3


@pytest.mark.parametrize("runtime", ["codex", "opencode"])
def test_problem_names_the_server_that_is_missing(machine, runtime):
    getattr(machine, f"install_{runtime}")(servers=("kaneo",))
    machine.link_skills(runtime)

    problem = only(machine.doctor("--machine"))

    assert problem["check"] == f"{runtime}-mcp"
    assert "outline" in problem["detail"]


@pytest.mark.parametrize("runtime", ["codex", "opencode"])
def test_ok_when_a_runtime_is_set_up(machine, runtime):
    getattr(machine, f"install_{runtime}")()
    machine.link_skills(runtime)

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    assert report_of(result)["warnings"] == []


def test_codex_fix_adds_the_server_with_the_repos_url(machine):
    machine.install_codex(servers=("kaneo",))
    machine.link_skills("codex")

    problem = only(machine.doctor("--machine"))

    assert "codex mcp add outline --url https://outline.example.com/mcp" in problem["fix"]


def test_nothing_about_a_runtime_that_is_not_installed(machine):
    machine.remove_program("claude")
    (machine.home / ".claude/plugins/installed_plugins.json").unlink()

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    report = report_of(result)
    text = json.dumps(report).lower()
    assert report["problems"] == []
    assert "claude" not in text
    assert "codex" not in text
    assert "opencode" not in text


@pytest.mark.parametrize(("installer", "upgrade"), [("uv", "uv tool upgrade rnfab"), ("pipx", "pipx upgrade rnfab")])
def test_fix_upgrades_the_command_with_the_tool_that_installed_it(machine, installer, upgrade):
    machine.install_command(installer=installer, commit=machine.old)

    problem = only(machine.doctor("--machine"))

    assert problem["check"] == "install-mismatch"
    assert upgrade in problem["fix"]
    assert "claude plugin update" not in problem["fix"]


def test_fix_updates_the_plugin_when_the_plugin_is_the_one_behind(machine):
    machine.install_plugin(commit=machine.old)

    problem = only(machine.doctor("--machine"))

    assert "claude plugin update rnfab@rnfab" in problem["fix"]
    assert "upgrade rnfab" not in problem["fix"]


def test_warning_only_when_the_install_has_no_commit(machine):
    machine.install_command(vcs=False)

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    warning = only(result, "warnings")
    assert warning["check"] == "install-version"
    assert report_of(result)["problems"] == []


def test_warning_only_when_the_remote_cannot_be_read(machine):
    shutil.rmtree(machine.remote)

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    assert only(result, "warnings")["check"] == "install-version"
