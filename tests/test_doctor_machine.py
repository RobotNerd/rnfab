"""`rnfab doctor --machine`: the tools and installs on this machine, checked with fake programs and a fake home."""

import contextlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from rnfab import doctor as doctor_command
from rnfab import expected
from rnfab.doctor_checks import machine as machine_checks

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

SECRET_TOKEN = "ghp_fake_secret_token_5d2e"
# What `opencode mcp list` prints for servers that are set up, but that can't be reached.
FAILED_LISTING = "\u2717 {name}    failed: Version negotiation probe failed: getaddrinfo ENOTFOUND {name}.example.com"
NO_SERVERS = "No MCP servers configured"

GH_SCRIPT = """\
#!{python}
import json
import sys

arguments = sys.argv[1:]
with open({calls!r}, "a") as log:
    log.write("gh " + " ".join(arguments) + "\\n")
if arguments[:2] != ["auth", "status"]:
    sys.exit(0)
hosts = json.load(open({state!r}))
if "--hostname" in arguments:
    name = arguments[arguments.index("--hostname") + 1]
    hosts = {{name: hosts[name]}} if name in hosts else {{}}
if "--active" in arguments:
    hosts = {{name: [a for a in accounts if a["active"]] for name, accounts in hosts.items()}}
if "--json" in arguments:
    print(json.dumps({{"hosts": hosts}}))
    sys.exit(0)
# Without --json, any account with a problem, on any host asked about, fails the command.
bad = [a for accounts in hosts.values() for a in accounts if a["state"] != "success"]
print("X a problem with an account" if bad or not hosts else "ok", file=sys.stderr)
sys.exit(1 if bad or not hosts else 0)
"""


def account(state="success", active=True):
    return {"active": active, "login": "dev", "state": state, "token": SECRET_TOKEN}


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


def write_skills(folder, names):
    for name in names:
        (folder / name).mkdir(parents=True, exist_ok=True)
        (folder / name / "SKILL.md").write_text(f"---\nname: {name}\n---\n")


class Machine:
    """A fake machine: a home folder, a folder of fake programs as the whole path, and a git remote."""

    def __init__(self, root):
        self.root = root
        # The spaces make a fix that quotes nothing fail.
        self.home = root / "home dir"
        self.bin = root / "bin"
        self.home.mkdir()
        self.bin.mkdir()
        self.calls = root / "calls.log"
        self.calls.write_text("")
        self.sleeps = []
        self.skills_remote = None
        self.now = 0
        self.gh_state = root / "gh-hosts.json"
        self.program("git", f'exec {shutil.which("git")} "$@"')
        self.remote = root / "remote repo.git"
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

    def install_command(self, installer="uv", commit=None, vcs=True, override=None):
        folder = self.root / ("uv-tools" if installer == "uv" else "pipx-venvs") / "rnfab"
        (folder / "bin").mkdir(parents=True, exist_ok=True)
        (folder / "bin/rnfab").write_text("#!/bin/sh\n")
        (folder / "bin/rnfab").chmod(0o755)
        marker = "uv-receipt.toml" if installer == "uv" else "pipx_metadata.json"
        (folder / marker).write_text(
            '{"pipx_spec_version": "0.2", "main_package": {"package": "rnfab"}}'
            if installer == "pipx"
            else '[tool]\nrequirements = [{ name = "rnfab" }]\n'
        )
        dist_info = folder / "lib/python3.12/site-packages/rnfab-2.0.0.dist-info"
        dist_info.mkdir(parents=True, exist_ok=True)
        record = {"url": str(self.remote)}
        if vcs:
            record["vcs_info"] = {"commit_id": commit or self.newest, "vcs": "git"}
        else:
            record["dir_info"] = {"editable": True}
        (dist_info / "direct_url.json").write_text(json.dumps(record if override is None else override))
        (self.bin / "rnfab").unlink(missing_ok=True)
        (self.bin / "rnfab").symlink_to(folder / "bin/rnfab")

    def install_plugin(self, commit=None):
        plugins = self.home / ".claude/plugins"
        plugins.mkdir(parents=True, exist_ok=True)
        entry = {"scope": "user", "version": "abc", "gitCommitSha": commit or self.newest}
        (plugins / "installed_plugins.json").write_text(json.dumps({"version": 2, "plugins": {"rnfab@rnfab": [entry]}}))

    def python_program(self, name, source):
        path = self.bin / name
        path.write_text(source)
        path.chmod(0o755)

    def install_gh(self, hosts=None):
        self.set_gh_hosts({"github.com": [account()]} if hosts is None else hosts)
        script = GH_SCRIPT.format(python=sys.executable, calls=str(self.calls), state=str(self.gh_state))
        self.python_program("gh", script)

    def set_gh_hosts(self, hosts):
        self.gh_state.write_text(json.dumps(hosts))

    def install_claude(self, unconfigured=(), optional_unconfigured=(), output=None):
        """A `claude` that prints what `plugin configure --json` prints, or `output` when it is given."""
        schema = {name: {"required": True, "type": "string"} for name in ("kaneo_url", "outline_url")}
        schema.update({name: {"required": False, "type": "string"} for name in optional_unconfigured})
        names = list(schema)
        listing = {
            "configured": [name for name in names if name not in (*unconfigured, *optional_unconfigured)],
            "pluginId": "rnfab@rnfab",
            "schema": schema,
            "unconfigured": [*unconfigured, *optional_unconfigured],
        }
        text = json.dumps(listing) if output is None else output
        # Without --json it prints the older, human-readable listing.
        self.program(
            "claude",
            f"""
            case "$*" in
              *--json*) printf '%s\\n' {shlex.quote(text)};;
              *) echo "Options for rnfab (rnfab@rnfab):";;
            esac
            """,
        )

    def link_skills(self, runtime, parent_is_link=False):
        folder = self.home / (".agents/skills" if runtime == "codex" else ".config/opencode/skills")
        self.make_skills_clone()
        if parent_is_link:
            elsewhere = self.root / f"dotfiles-{runtime}"
            elsewhere.mkdir()
            folder.parent.mkdir(parents=True, exist_ok=True)
            folder.symlink_to(elsewhere)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "rnfab").symlink_to(self.home / ".local/share/rnfab/skills")

    def make_skills_clone(self):
        skills = self.home / ".local/share/rnfab/skills"
        write_skills(skills, expected.SHIPPED_SKILLS)
        return skills

    def skills_link_path(self, runtime):
        return self.home / (".agents/skills/rnfab" if runtime == "codex" else ".config/opencode/skills/rnfab")

    def install_codex(self, servers=("kaneo", "outline")):
        listing = json.dumps([{"name": name, "enabled": True} for name in servers])
        self.program("codex", f"printf '%s\\n' {shlex.quote(listing)}")

    def install_opencode(self, servers=("kaneo", "outline"), loading_runs=0, lines=None):
        """An `opencode` that says nothing is configured for its first `loading_runs` listings, as when loading."""
        lines = [FAILED_LISTING.format(name=name) for name in servers] if lines is None else lines
        text = "\n".join(lines) or NO_SERVERS
        counter = self.root / "opencode-runs"
        self.program(
            "opencode",
            f"""
            runs=0
            [ -f {counter} ] && read runs < {counter}
            echo $((runs + 1)) > {counter}
            if [ "$runs" -lt {loading_runs} ]; then
              echo {shlex.quote(NO_SERVERS)}
            else
              printf '%s\\n' {shlex.quote(text)}
            fi
            """,
        )

    def sleep(self, seconds):
        """Stand in for sleep: no real wait, and a clock that moves only by what was slept."""
        self.sleeps.append(seconds)
        self.now += seconds

    def make_skills_remote(self, later=()):
        """Make a git remote that holds the skills, without those in `later`, which `publish_later` adds."""
        self.skills_work = self.root / "skills-work"
        self.skills_work.mkdir()
        git(self.skills_work, "init", "--quiet", "--initial-branch=main")
        write_skills(self.skills_work / "skills", [name for name in expected.SHIPPED_SKILLS if name not in later])
        git(self.skills_work, "add", ".")
        git(self.skills_work, "commit", "--quiet", "-m", "skills")
        self.skills_remote = self.root / "skills remote.git"
        git(self.skills_work, "clone", "--bare", "--quiet", ".", str(self.skills_remote))
        git(self.skills_work, "remote", "add", "origin", str(self.skills_remote))

    def publish_later(self, names):
        write_skills(self.skills_work / "skills", names)
        git(self.skills_work, "add", ".")
        git(self.skills_work, "commit", "--quiet", "-m", "more skills")
        git(self.skills_work, "push", "--quiet", "origin", "main")

    def fix_environment(self):
        """The environment a developer's shell has, with the GitHub address of rnfab leading to the fake remote."""
        environment = {
            "GIT_CONFIG_NOSYSTEM": "1",
            "HOME": str(self.home),
            "PATH": f"{self.bin}{os.pathsep}/usr/bin{os.pathsep}/bin",
        }
        if self.skills_remote:
            environment.update(
                {
                    "GIT_CONFIG_COUNT": "1",
                    "GIT_CONFIG_KEY_0": f"url.{self.skills_remote}.insteadOf",
                    "GIT_CONFIG_VALUE_0": "https://github.com/RobotNerd/rnfab",
                }
            )
        return environment

    def doctor(self, *arguments):
        """Run `rnfab doctor` in this process, so the waits between retries can be skipped."""
        environment = {"GIT_CONFIG_NOSYSTEM": "1", "HOME": str(self.home), "PATH": str(self.bin)}
        output, errors = io.StringIO(), io.StringIO()
        with (
            mock.patch.dict(os.environ, environment, clear=True),
            mock.patch.object(machine_checks, "sleep", self.sleep),
            mock.patch.object(machine_checks, "monotonic", lambda: self.now),
            contextlib.chdir(self.repo),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            code = doctor_command.main(list(arguments), start=self.repo)
        return SimpleNamespace(returncode=code, stdout=output.getvalue(), stderr=errors.getvalue())


@pytest.fixture
def machine(tmp_path):
    """A machine with everything set up: gh signed in, Node 20, the Claude Code plugin, and the command."""
    fake = Machine(tmp_path)
    fake.install_gh()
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
    machine.set_gh_hosts({})

    result = machine.doctor()

    assert any(problem["check"] == "gh" for problem in report_of(result)["problems"])


@pytest.mark.parametrize(
    ("break_it", "check", "fix_has"),
    [
        (lambda machine: machine.remove_program("gh"), "gh", "gh auth login"),
        (lambda machine: machine.set_gh_hosts({}), "gh", "gh auth login"),
        (lambda machine: machine.remove_program("fakecheck"), "check-command", "Install `fakecheck`"),
        (
            lambda machine: machine.install_claude(unconfigured=("outline_url",)),
            "plugin-option",
            "claude plugin configure rnfab@rnfab --values-stdin",
        ),
        (lambda machine: machine.install_command(commit=machine.old), "install-mismatch", "uv tool upgrade rnfab"),
        (
            lambda machine: (machine.home / ".claude/plugins/installed_plugins.json").unlink(),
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
    machine.install_claude(unconfigured=("outline_url",))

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
def test_problems_for_each_server_when_a_runtime_has_a_skills_link_and_no_servers(machine, runtime):
    getattr(machine, f"install_{runtime}")(servers=())
    machine.link_skills(runtime)

    result = machine.doctor("--machine")

    assert result.returncode == 1
    problems = report_of(result)["problems"]
    assert [problem["check"] for problem in problems] == [f"{runtime}-mcp", f"{runtime}-mcp"]
    assert sorted(problem["detail"].split()[1] for problem in problems) == ["kaneo", "outline"]


@pytest.mark.parametrize("runtime", ["codex", "opencode"])
def test_nothing_about_a_runtime_that_has_nothing_at_its_skills_link(machine, runtime):
    getattr(machine, f"install_{runtime}")(servers=())

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    assert report_of(result) == {"ok": True, "problems": [], "warnings": []}
    assert f"{runtime} mcp" not in machine.calls.read_text()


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
    warning = only(result, "warnings")
    assert warning["check"] == "install-version"
    # The remote's path has a space, so the command to run holds it as one word.
    assert str(machine.remote) in shlex.split(warning["fix"].split("`")[1])


def edit_repo_config(machine, old, new):
    path = machine.repo / ".rnfab/config.toml"
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new))


def test_problem_names_the_path_not_an_install_when_a_check_command_is_a_path_in_the_repo(machine):
    edit_repo_config(machine, 'lint_command = ""', 'lint_command = ".venv/bin/ruff check ."')

    problem = only(machine.doctor("--machine"))

    assert problem["check"] == "check-command"
    assert ".venv/bin/ruff" in problem["detail"]
    assert "isn't on the path" not in problem["detail"]
    assert "Install `.venv/bin/ruff`" not in problem["fix"]
    assert "lint_command" in problem["fix"]


def test_no_problem_when_a_check_command_path_in_the_repo_exists(machine):
    edit_repo_config(machine, 'lint_command = ""', 'lint_command = ".venv/bin/ruff check ."')
    (machine.repo / ".venv/bin").mkdir(parents=True)
    (machine.repo / ".venv/bin/ruff").write_text("#!/bin/sh\n")

    assert machine.doctor("--machine").returncode == 0


def use_remote(machine, url):
    git(machine.repo, "remote", "add", "origin", url)


def test_no_problem_when_an_account_on_another_host_has_a_problem(machine):
    machine.set_gh_hosts({"github.com": [account()], "old.example.com": [account("error")]})

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    assert report_of(result) == {"ok": True, "problems": [], "warnings": []}


def test_no_problem_when_an_account_that_is_not_active_has_a_problem(machine):
    machine.set_gh_hosts({"github.com": [account(), account("error", active=False)]})

    assert machine.doctor("--machine").returncode == 0


@pytest.mark.parametrize(
    "url",
    [
        "git@git.example.com:owner/repo.git",
        "https://git.example.com/owner/repo.git",
        "ssh://git@git.example.com/o/r.git",
    ],
)
def test_problem_names_the_remotes_host_when_gh_is_not_signed_in_to_it(machine, url):
    use_remote(machine, url)

    result = machine.doctor("--machine")

    problem = only(result)
    assert problem["check"] == "gh"
    assert "git.example.com" in problem["detail"]
    assert "gh auth login --hostname git.example.com" in problem["fix"]


def test_no_problem_when_gh_is_signed_in_to_the_remotes_host(machine):
    use_remote(machine, "git@git.example.com:owner/repo.git")
    machine.set_gh_hosts({"git.example.com": [account()]})

    assert machine.doctor("--machine").returncode == 0


def test_problem_when_the_active_accounts_token_is_refused(machine):
    machine.set_gh_hosts({"github.com": [account("error")]})

    result = machine.doctor("--machine")

    problem = only(result)
    assert problem["check"] == "gh"
    assert "gh auth login" in problem["fix"]
    assert SECRET_TOKEN not in result.stdout + result.stderr


def test_warning_not_a_problem_when_gh_cannot_reach_the_host(machine):
    machine.set_gh_hosts({"github.com": [account("timeout")]})

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    assert only(result, "warnings")["check"] == "gh"
    assert report_of(result)["problems"] == []
    assert SECRET_TOKEN not in result.stdout + result.stderr


def test_warning_when_gh_cannot_say(machine):
    machine.program("gh", "echo 'unknown flag: --json' >&2; exit 1")

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    assert only(result, "warnings")["check"] == "gh"


def run_fix(machine, problem):
    """Run the fix's command with the fake home, as the developer would paste it."""
    command = problem["fix"].split("`")[1]
    subprocess.run(["sh", "-c", command], capture_output=True, check=True, env=machine.fix_environment(), text=True)


def break_link_with_file(path):
    path.write_text("not a link")


def break_link_with_empty_folder(path):
    path.mkdir()


def break_link_with_dangling_link(path):
    path.symlink_to(path.parent / "gone")


def break_link_to_an_unrelated_skill(path):
    (path.parent / "elsewhere/other").mkdir(parents=True)
    (path.parent / "elsewhere/other/SKILL.md").write_text("other")
    path.symlink_to(path.parent / "elsewhere")


def break_link_to_folders_named_skill_md(path):
    for name in expected.SHIPPED_SKILLS:
        (path.parent / "elsewhere" / name / "SKILL.md").mkdir(parents=True)
    path.symlink_to(path.parent / "elsewhere")


def break_link_to_a_folder_without_skills(path):
    (path.parent / "elsewhere").mkdir()
    path.symlink_to(path.parent / "elsewhere")


@pytest.mark.parametrize("runtime", ["codex", "opencode"])
@pytest.mark.parametrize(
    "break_it",
    [
        break_link_with_file,
        break_link_with_empty_folder,
        break_link_with_dangling_link,
        break_link_to_a_folder_without_skills,
        break_link_to_an_unrelated_skill,
        break_link_to_folders_named_skill_md,
    ],
    ids=[
        "file",
        "empty-folder",
        "broken-link",
        "link-to-a-folder-without-skills",
        "unrelated-skill",
        "skill-md-folders",
    ],
)
def test_problem_and_a_working_fix_when_the_skills_link_does_not_lead_to_skills(machine, runtime, break_it):
    getattr(machine, f"install_{runtime}")()
    machine.make_skills_clone()
    link = machine.skills_link_path(runtime)
    link.parent.mkdir(parents=True)
    break_it(link)

    problem = only(machine.doctor("--machine"))

    assert problem["check"] == f"{runtime}-skills"
    run_fix(machine, problem)
    assert machine.doctor("--machine").returncode == 0


@pytest.mark.parametrize("runtime", ["codex", "opencode"])
def test_ok_when_the_folder_holding_the_skills_link_is_itself_a_link(machine, runtime):
    getattr(machine, f"install_{runtime}")()
    machine.link_skills(runtime, parent_is_link=True)

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    assert report_of(result)["warnings"] == []


def test_opencode_fix_adds_the_server_to_the_global_config_and_restarts(machine):
    machine.install_opencode(servers=("kaneo",))
    machine.link_skills("opencode")

    problem = only(machine.doctor("--machine"))

    assert "opencode mcp add outline --url https://outline.example.com/mcp --global" in problem["fix"]
    assert "opencode service restart" in problem["fix"]
    assert problem["fix"].index("mcp add") < problem["fix"].index("service restart")


def test_no_problem_when_opencode_lists_both_servers_as_failed(machine):
    machine.install_opencode()
    machine.link_skills("opencode")

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    assert report_of(result)["problems"] == []


def test_a_server_named_only_in_another_servers_error_is_still_missing(machine):
    lines = ["\u2717 kaneo    failed: Version negotiation probe failed: getaddrinfo ENOTFOUND outline.example.com"]
    machine.install_opencode(lines=lines)
    machine.link_skills("opencode")

    problem = only(machine.doctor("--machine"))

    assert problem["check"] == "opencode-mcp"
    assert "outline" in problem["detail"]


def test_opencode_is_asked_again_while_its_server_is_loading(machine):
    machine.install_opencode(loading_runs=2)
    machine.link_skills("opencode")

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    assert report_of(result)["problems"] == []
    assert machine.calls.read_text().count("opencode mcp list") == 3
    assert machine.sleeps


def test_servers_are_reported_missing_only_after_a_bounded_number_of_tries(machine):
    machine.install_opencode(servers=())
    machine.link_skills("opencode")

    result = machine.doctor("--machine")

    assert [problem["check"] for problem in report_of(result)["problems"]] == ["opencode-mcp", "opencode-mcp"]
    assert 1 < machine.calls.read_text().count("opencode mcp list") <= 10
    assert sum(machine.sleeps) <= 30


def test_no_problem_when_an_option_that_is_not_required_is_unset(machine):
    machine.install_claude(optional_unconfigured=("telemetry",))

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    assert report_of(result) == {"ok": True, "problems": [], "warnings": []}


def test_warning_when_the_plugin_options_cannot_be_listed(machine):
    machine.install_claude(output="Options for rnfab: kaneo_url (required, not set)")

    result = machine.doctor("--machine")

    assert result.returncode == 0, result.stderr
    assert only(result, "warnings")["check"] == "plugin-option"


@pytest.mark.parametrize("config", [b"config_version = 1\n\xff\xfe", b"config_version = [\n"], ids=["not-utf8", "toml"])
def test_the_machine_is_still_checked_when_the_config_cannot_be_read(machine, config):
    (machine.repo / ".rnfab/config.toml").write_bytes(config)
    machine.remove_program("gh")

    result = machine.doctor("--machine")

    assert [problem["check"] for problem in report_of(result)["problems"]] == ["gh"]


def make_clone(machine):
    clone = machine.home / ".local/share/rnfab"
    git(machine.root, "clone", "--quiet", str(machine.skills_remote), str(clone))
    return clone


@pytest.mark.parametrize("runtime", ["codex", "opencode"])
@pytest.mark.parametrize(
    "state",
    [
        "absent",
        "git-skills-emptied",
        "git-skills-folder-gone",
        "git-deleted-beside-edits",
        "git-older-than-the-command",
        "plain-empty-skills-folder",
        "plain-other-files",
    ],
)
def test_the_fix_restores_the_skills_and_deletes_nothing_in_any_state_of_the_clone(machine, runtime, state):
    getattr(machine, f"install_{runtime}")()
    machine.make_skills_remote(later=("work",) if state == "git-older-than-the-command" else ())
    clone = machine.home / ".local/share/rnfab"
    if state.startswith("git"):
        make_clone(machine)
        if state == "git-skills-emptied":
            shutil.rmtree(clone / "skills/plan")
        elif state == "git-skills-folder-gone":
            shutil.rmtree(clone / "skills")
        elif state == "git-deleted-beside-edits":
            (clone / "skills/plan/SKILL.md").unlink()
            (clone / "skills/work/SKILL.md").write_text("the developer's edit\n")
            (clone / "skills/notes.txt").write_text("the developer's note")
        else:
            machine.publish_later(("work",))
    elif state == "plain-empty-skills-folder":
        (clone / "skills").mkdir(parents=True)
    elif state == "plain-other-files":
        clone.mkdir(parents=True)
        (clone / "notes.txt").write_text("the developer's own file")
    link = machine.skills_link_path(runtime)
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(clone / "skills")

    problem = next(p for p in report_of(machine.doctor("--machine"))["problems"] if p["check"] == f"{runtime}-skills")
    run_fix(machine, problem)

    assert machine.doctor("--machine").returncode == 0
    assert all((clone / "skills" / name / "SKILL.md").is_file() for name in expected.SHIPPED_SKILLS)
    if state == "git-deleted-beside-edits":
        assert (clone / "skills/work/SKILL.md").read_text() == "the developer's edit\n"
        assert (clone / "skills/notes.txt").read_text() == "the developer's note"
    if state == "git-older-than-the-command":
        assert "work" in problem["detail"]
        assert "pull --ff-only" in problem["fix"]
    if state == "plain-other-files":
        kept = list(machine.home.glob(".local/share/rnfab.old*/notes.txt"))
        assert [path.read_text() for path in kept] == ["the developer's own file"]


def test_fix_quotes_the_url_in_the_mcp_fix_for_each_runtime(machine):
    edit_repo_config(machine, "https://outline.example.com", "https://outline.example.com/a&b")
    machine.install_codex(servers=("kaneo",))
    machine.install_opencode(servers=("kaneo",))
    machine.link_skills("codex")
    machine.link_skills("opencode")

    fixes = [p["fix"] for p in report_of(machine.doctor("--machine"))["problems"]]

    assert len(fixes) == 2
    for fix in fixes:
        words = shlex.split(fix.split("`")[1])
        assert words[words.index("--url") + 1] == "https://outline.example.com/a&b/mcp"


@pytest.mark.parametrize("runtime", ["codex", "opencode"])
def test_fix_says_to_set_the_url_first_when_the_config_has_no_usable_url(machine, runtime):
    edit_repo_config(machine, 'url = "https://outline.example.com"', 'url = "outline.example.com"')
    getattr(machine, f"install_{runtime}")(servers=("kaneo",))
    machine.link_skills(runtime)

    problem = only(machine.doctor("--machine"))

    assert "outline.url" in problem["fix"]
    assert "<" not in problem["fix"]
    assert "mcp add" not in problem["fix"]


def test_plugin_option_fix_says_to_set_the_url_first_when_the_config_has_no_usable_url(machine):
    edit_repo_config(machine, 'url = "https://outline.example.com"', 'url = "outline.example.com"')
    machine.install_claude(unconfigured=("outline_url",))

    problem = only(machine.doctor("--machine"))

    assert "outline.url" in problem["fix"]
    assert "<" not in problem["fix"]
    assert "--values-stdin" not in problem["fix"]


def test_fix_names_the_default_host_when_the_remotes_host_is_not_a_host_name(machine):
    use_remote(machine, "https://evil;touch.example.com/owner/repo.git")
    machine.set_gh_hosts({})

    problem = only(machine.doctor("--machine"))

    assert ";" not in problem["fix"]
    assert "github.com" in problem["fix"]


def test_fix_holds_a_check_commands_program_as_one_word(machine):
    edit_repo_config(machine, 'lint_command = ""', 'lint_command = "weird;prog check"')

    problem = only(machine.doctor("--machine"))

    assert shlex.split(problem["fix"].split("`")[1]) == ["weird;prog"]


@pytest.mark.parametrize(
    "plugins",
    [{"rnfab@rnfab": ["text"]}, {"rnfab@rnfab": "text"}, {"rnfab@rnfab": [{"scope": "user", "gitCommitSha": 5}]}],
    ids=["text-record", "text-records", "number-commit"],
)
def test_no_crash_when_the_plugins_record_has_an_odd_shape(machine, plugins):
    path = machine.home / ".claude/plugins/installed_plugins.json"
    path.write_text(json.dumps({"version": 2, "plugins": plugins}))

    result = machine.doctor("--machine")

    assert not [p for p in report_of(result)["problems"] if p["check"].endswith("-crashed")]


@pytest.mark.parametrize(
    "record",
    [{"vcs_info": "text", "url": 5}, {"vcs_info": {"commit_id": 5}}, [], "text"],
    ids=["text-vcs", "number-commit", "list", "text"],
)
def test_no_crash_when_the_commands_install_record_has_an_odd_shape(machine, record):
    machine.install_command(override=record)

    result = machine.doctor("--machine")

    assert not [p for p in report_of(result)["problems"] if p["check"].endswith("-crashed")]


@pytest.mark.parametrize(
    "setting",
    ["remote = 5", "lint_command = 5", 'test_command = ["x"]', "kaneo = 5"],
    ids=["remote", "lint", "test", "kaneo"],
)
def test_no_crash_when_a_config_setting_has_the_wrong_type(machine, setting):
    key = setting.split(" = ")[0]
    path = machine.repo / ".rnfab/config.toml"
    lines = [line for line in path.read_text().splitlines() if not line.startswith(f"{key} =")]
    if key == "kaneo":
        text = "\n".join(
            line for line in lines if not line.startswith(("project_", "workspace_", "[kaneo]", 'url = "https://kaneo'))
        )
    else:
        text = "\n".join(lines)
    path.write_text(setting + "\n" + text + "\n")

    result = machine.doctor("--machine")

    assert not [p for p in report_of(result)["problems"] if p["check"].endswith("-crashed")]


def test_the_listing_gives_up_within_ten_seconds_in_all_when_no_servers_load(machine):
    machine.install_opencode(servers=())
    machine.link_skills("opencode")

    machine.doctor("--machine")

    assert 1 < machine.calls.read_text().count("opencode mcp list")
    assert sum(machine.sleeps) <= 10


def test_one_warning_and_no_long_wait_when_opencode_stalls(machine, monkeypatch):
    machine.program("opencode", "exec /bin/sleep 60")
    machine.link_skills("opencode")
    monkeypatch.setattr(machine_checks, "OPENCODE_LISTING_DEADLINE_SECONDS", 1)

    started = time.monotonic()
    result = machine.doctor("--machine")

    assert time.monotonic() - started < 10
    assert only(result, "warnings")["check"] == "opencode-mcp"
    assert report_of(result)["problems"] == []


def test_the_skills_shipped_are_the_skills_folder_of_this_repo():
    skills = Path(__file__).resolve().parent.parent / "skills"

    shipped = sorted(path.name for path in skills.iterdir() if (path / "SKILL.md").is_file())

    assert sorted(expected.SHIPPED_SKILLS) == shipped


def test_problem_names_the_skills_that_are_missing_when_the_link_leads_to_some_of_them(machine):
    machine.install_codex()
    folder = machine.home / "some skills"
    write_skills(folder, ("draw", "groom"))
    machine.make_skills_clone()
    link = machine.skills_link_path("codex")
    link.parent.mkdir(parents=True)
    link.symlink_to(folder)

    problem = only(machine.doctor("--machine"))

    assert "plan" in problem["detail"]
    assert "work" in problem["detail"]
    assert "draw" not in problem["detail"]
