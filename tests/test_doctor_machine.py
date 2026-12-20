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
from types import SimpleNamespace
from unittest import mock

import pytest

from rnfab import doctor as doctor_command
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
        self.sleeps = []
        self.gh_state = root / "gh-hosts.json"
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
        (dist_info / "direct_url.json").write_text(json.dumps(record))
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
        (skills / "plan").mkdir(parents=True, exist_ok=True)
        (skills / "plan/SKILL.md").write_text("---\nname: plan\n---\n")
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

    def doctor(self, *arguments):
        """Run `rnfab doctor` in this process, so the waits between retries can be skipped."""
        environment = {"GIT_CONFIG_NOSYSTEM": "1", "HOME": str(self.home), "PATH": str(self.bin)}
        output, errors = io.StringIO(), io.StringIO()
        with (
            mock.patch.dict(os.environ, environment, clear=True),
            mock.patch.object(machine_checks, "sleep", self.sleeps.append),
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
    assert only(result, "warnings")["check"] == "install-version"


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
    environment = {"HOME": str(machine.home), "PATH": f"{machine.bin}{os.pathsep}/usr/bin{os.pathsep}/bin"}
    subprocess.run(["sh", "-c", command], capture_output=True, check=True, env=environment, text=True)


def break_link_with_file(path):
    path.write_text("not a link")


def break_link_with_empty_folder(path):
    path.mkdir()


def break_link_with_dangling_link(path):
    path.symlink_to(path.parent / "gone")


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
    ],
    ids=["file", "empty-folder", "broken-link", "link-to-a-folder-without-skills"],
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
