"""The machine group: the tools and installs the skills need on this machine.

Checks `gh`, the repo's check commands, Node, the rnfab command, and each agent runtime that is installed
(Claude Code, Codex, OpenCode). A runtime that isn't installed adds nothing. Neither does Codex or OpenCode when
nothing is at its rnfab skills link, because the developer doesn't use rnfab there. Anything at that path, even a
broken link, is checked, along with the runtime's MCP servers. It runs only read-only commands, each with a timeout and
no input, and changes nothing.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, sleep

from rnfab import expected
from rnfab.config import ConfigError, load_config, lookup
from rnfab.doctor_checks import Findings
from rnfab.preflight import find_unusable_commands

NAME = "machine"
SUMMARY = "check the tools, installs, and runtime setup on this machine; it uses the network"

# gh and git reach the network, so they get time to answer, but a hung one must not hang doctor.
COMMAND_TIMEOUT_SECONDS = 30
# A commit id is long, and twelve characters are enough to tell two apart.
SHORT_COMMIT_LENGTH = 12
# When no remote says otherwise, gh is asked about GitHub.
DEFAULT_GIT_HOST = "github.com"
SSH_URL = re.compile(r"^[\w.+-]+://(?:[^@/]+@)?([^/:]+)")
# The short form `user@host:path`.
SCP_URL = re.compile(r"^(?:[^@/\s]+@)?([^/:\s]+):(?!//)")
# The background server of OpenCode answers "none" while it is still loading, so a listing is asked for again.
# The whole listing, with its tries and waits, gets this long, so a machine with no servers isn't held up.
OPENCODE_LISTING_DEADLINE_SECONDS = 10
OPENCODE_LIST_WAIT_SECONDS = 2
MIN_COMMAND_TIMEOUT_SECONDS = 1
# A host name has no characters a shell reads.
HOST_NAME = re.compile(r"^[A-Za-z0-9.-]+$")
HTTP_URL = re.compile(r"^https?://\S+$")
OPENCODE_NO_SERVERS = "no mcp servers configured"
# A listing line is a status mark, the server's name, then its status.
OPENCODE_SERVER_LINE = re.compile(r"^\s*[^\w\s]+\s+([\w.-]+)(?:\s|$)", re.MULTILINE)
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
SKILL_FILE = "SKILL.md"
PLUGIN_UPDATE_FIX = (
    f"`claude plugin marketplace update rnfab`, then `claude plugin update {expected.PLUGIN_ID} --scope user`"
)


@dataclass
class Install:
    name: str
    commit: str
    fix: str


def check(repo_root):
    findings = Findings()
    home = Path.home()
    config = read_config(repo_root)
    check_gh(repo_root, config, findings)
    check_check_commands(repo_root, config, findings)
    check_node(findings)
    plugin_commit = check_claude(config, findings) if shutil.which("claude") else None
    clone = None
    for runtime, link_path, check_servers in (
        ("codex", expected.CODEX_SKILLS_LINK, check_codex_servers),
        ("opencode", expected.OPENCODE_SKILLS_LINK, check_opencode_servers),
    ):
        link = home / link_path
        # lexists is true for a broken link, which still shows the developer meant to set rnfab up.
        if shutil.which(runtime) and os.path.lexists(link):
            check_skills_link(runtime, link, home, findings)
            check_servers(config, findings)
            clone = clone or find_clone(link)
    check_versions(find_command_install(), plugin_commit, clone, findings)
    return findings


def read_config(repo_root):
    try:
        return load_config(repo_root)
    except ConfigError:
        # The files group reports a missing or broken config.
        return {}


def run(arguments, environment=None, timeout=COMMAND_TIMEOUT_SECONDS):
    """Run a read-only command. Return the finished process, or None when it timed out or couldn't start."""
    try:
        return subprocess.run(
            arguments,
            capture_output=True,
            check=False,
            env=environment,
            errors="replace",
            stdin=subprocess.DEVNULL,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def command_failure(result):
    if result is None:
        return f"didn't finish in {COMMAND_TIMEOUT_SECONDS} seconds"
    return (result.stderr.strip() or result.stdout.strip() or f"exited {result.returncode}").splitlines()[0]


def check_gh(repo_root, config, findings):
    if not shutil.which("gh"):
        findings.problem(
            "gh",
            "gh isn't installed or isn't on the path",
            "Install the GitHub CLI (`brew install gh` on macOS, or https://cli.github.com), then run `gh auth login`.",
        )
        return
    host = find_remote_host(repo_root, config)
    # Plain `gh auth status` exits 1 when any account on any host has a problem, so the JSON form is read instead.
    result = run(["gh", "auth", "status", "--active", "--hostname", host, "--json", "hosts"])
    hosts = read_gh_hosts(result)
    if hosts is None:
        findings.warning(
            "gh",
            f"`gh auth status` couldn't say whether gh is signed in to {host}: {gh_failure(result)}",
            f"Run `gh auth status --hostname {shlex.quote(host)}` and fix what it reports.",
        )
        return
    active = next((account for account in hosts.get(host) or [] if account.get("active")), None)
    login_fix = f"Run `gh auth login --hostname {shlex.quote(host)}`."
    if active is None:
        findings.problem("gh", f"gh isn't signed in to {host}, the host of this repo's remote", login_fix)
    elif active.get("state") == "timeout":
        findings.warning(
            "gh",
            f"gh couldn't reach {host} to check its login",
            f"Check the network, then run `gh auth status --hostname {shlex.quote(host)}`.",
        )
    elif active.get("state") != "success":
        findings.problem("gh", f"gh's login to {host} was refused, so it needs a new one", login_fix)


def gh_failure(result):
    """Say why gh gave no answer. Only stderr is quoted, because stdout can hold a token."""
    if result is None:
        return f"it didn't finish in {COMMAND_TIMEOUT_SECONDS} seconds"
    if result.returncode == 0:
        return "it printed no JSON listing"
    return (result.stderr.strip().splitlines() or [f"exited {result.returncode}"])[0]


def read_gh_hosts(result):
    """Return gh's {host: accounts} from `--json hosts`, or None when it didn't answer with that."""
    if result is None or result.returncode != 0:
        return None
    try:
        hosts = json.loads(result.stdout)["hosts"]
    except (KeyError, TypeError, ValueError):
        return None
    return hosts if isinstance(hosts, dict) else None


def find_remote_host(repo_root, config):
    """Return the host of the repo's remote, which is the host gh has to be signed in to."""
    remote = lookup(config, "remote")
    remote = remote if isinstance(remote, str) and remote else "origin"
    result = run(["git", "-C", str(repo_root), "remote", "get-url", "--", remote])
    url = result.stdout.strip() if result and result.returncode == 0 else ""
    match = SSH_URL.match(url) or SCP_URL.match(url)
    return match.group(1) if match and HOST_NAME.match(match.group(1)) else DEFAULT_GIT_HOST


def check_check_commands(repo_root, config, findings):
    # A setting that isn't text is the files group's finding.
    texts = {name: value for name, value in config.items() if isinstance(value, str)}
    for name, command, program in find_unusable_commands(repo_root, texts):
        if program is None:
            findings.problem(
                "check-command",
                f"{name} {command!r} can't be split into a program and arguments",
                f"Fix `{name}` in .rnfab/config.toml.",
            )
        elif "/" in program:
            findings.problem(
                "check-command",
                f"{name} {command!r}: {program} doesn't exist in the repo",
                f"Create {program} by setting up the repo's tools, as its README or AGENTS.md says, "
                f"or fix `{name}` in .rnfab/config.toml.",
            )
        else:
            findings.problem(
                "check-command",
                f"{name} {command!r}: {program} isn't on the path",
                f"Install `{shlex.quote(program)}`, or fix `{name}` in .rnfab/config.toml.",
            )


def check_node(findings):
    fix = "Install Node 20 or later, such as `brew install node`. Only the draw skill needs it."
    if not shutil.which("node"):
        findings.warning("node", "Node isn't installed or isn't on the path", fix)
        return
    result = run(["node", "--version"])
    match = re.match(r"v(\d+)", result.stdout) if result and result.returncode == 0 else None
    if not match:
        findings.warning("node", f"`node --version` gave no version: {command_failure(result)}", fix)
    elif int(match.group(1)) < expected.MIN_NODE_MAJOR:
        findings.warning(
            "node", f"Node is {result.stdout.strip()}, and the draw skill needs {expected.MIN_NODE_MAJOR} or later", fix
        )


def configured_url(config, key, suffix=""):
    """Return the URL the config has at `key`, with `suffix` added, or None when it isn't an http(s) URL."""
    url = lookup(config, key)
    return f"{url.rstrip('/')}{suffix}" if isinstance(url, str) and HTTP_URL.match(url) else None


def check_claude(config, findings):
    """Check the plugin and its options. Return the plugin's installed commit, or None when it has none."""
    claude_dir = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    plugin = read_plugin_record(claude_dir, findings)
    if plugin is None:
        return None
    commit = plugin.get("gitCommitSha")
    commit = commit if isinstance(commit, str) and commit else None
    if not commit:
        findings.warning(
            "install-version",
            "the Claude Code plugin has no commit in its install record, so its version can't be compared",
            f"Run {PLUGIN_UPDATE_FIX}.",
        )
    result = run(["claude", "plugin", "configure", expected.PLUGIN_ID, "--json"])
    unset = read_required_unset_options(result)
    if unset is None:
        why = command_failure(result) if result is None or result.returncode != 0 else "it printed no JSON listing"
        findings.warning(
            "plugin-option",
            f"`claude plugin configure --json` couldn't list the plugin's options: {why}",
            f"Run `claude plugin configure {expected.PLUGIN_ID}` and fix what it reports.",
        )
        return commit
    for option in unset:
        url_key = expected.PLUGIN_OPTIONS.get(option)
        url = configured_url(config, url_key) if url_key else None
        if url:
            values = shlex.quote(json.dumps({option: url}))
            fix = f"Run `echo {values} | claude plugin configure {expected.PLUGIN_ID} --values-stdin`."
        elif url_key:
            fix = f"Set `{url_key}` in .rnfab/config.toml to your URL, then run `rnfab doctor` again for the command."
        else:
            fix = f"Set {option} with `/plugin configure rnfab` in Claude Code."
        findings.problem("plugin-option", f"the plugin option {option} isn't set", fix)
    return commit


def read_required_unset_options(result):
    """Return the required options that have no value, from `claude plugin configure --json`, or None."""
    if result is None or result.returncode != 0:
        return None
    try:
        listing = json.loads(result.stdout)
        schema, unconfigured = listing["schema"], listing["unconfigured"]
        return [option for option in unconfigured if isinstance(option, str) and schema.get(option, {}).get("required")]
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def read_plugin_record(claude_dir, findings):
    """Return the plugin's install record, preferring the user-scope one. Report a plugin that isn't installed."""
    path = claude_dir / "plugins/installed_plugins.json"
    try:
        records = json.loads(path.read_text(encoding="utf-8"))["plugins"].get(expected.PLUGIN_ID, [])
    except FileNotFoundError:
        records = []
    except (KeyError, AttributeError, OSError, ValueError):
        records = None
    if not isinstance(records, list) or not all(isinstance(record, dict) for record in records):
        findings.warning("plugin", f"{path} couldn't be read", "Run `claude plugin list` to see what is installed.")
        return None
    if not records:
        findings.problem(
            "plugin",
            f"the Claude Code plugin {expected.PLUGIN_ID} isn't installed",
            f"Run `claude plugin marketplace add {expected.REPO_URL.removeprefix('https://github.com/')}`, "
            f"then `claude plugin install {expected.PLUGIN_ID} --scope user`.",
        )
        return None
    return next((record for record in records if record.get("scope") == "user"), records[0])


def missing_skills(folder):
    """Return the skills the plugin ships that the folder lacks. Each is a folder with a SKILL.md file."""
    return [name for name in expected.SHIPPED_SKILLS if not (folder / name / SKILL_FILE).is_file()]


def find_deleted_files(clone):
    """Return the tracked files under skills/ that are deleted from the clone, or None when git can't say."""
    result = run(["git", "-C", str(clone), "ls-files", "--deleted", "-z", "--", "skills"])
    if result is None or result.returncode != 0:
        return None
    return [path for path in result.stdout.split("\0") if path]


def restore_clone_steps(clone, missing):
    """Return the steps that make the clone hold the skills, and what is wrong with it. Nothing is deleted."""
    quoted = shlex.quote(str(clone))
    if not os.path.lexists(clone):
        return [f"git clone {expected.REPO_URL} {quoted}"], ""
    why = f", and the clone at {clone} is missing the skills {', '.join(missing)}"
    deleted = find_deleted_files(clone) if (clone / ".git").exists() else None
    if deleted:
        # Only the deleted files are restored, since `git restore skills` would also undo the developer's edits.
        return [f"git -C {quoted} ls-files --deleted -z -- skills | xargs -0 git -C {quoted} restore --"], why
    if deleted == [] and len(missing) < len(expected.SHIPPED_SKILLS):
        # Nothing is deleted and some skills are there, so the clone is older than the command.
        return [f"git -C {quoted} pull --ff-only"], why
    # Nothing in a clone that isn't usable can be restored, and it might hold the developer's files.
    return [f"mv {quoted} {shlex.quote(str(unused_name(clone)))}", f"git clone {expected.REPO_URL} {quoted}"], why


def unused_name(path):
    """Return `path` with `.old` added, and a number when that is taken, so a move aside never replaces anything."""
    candidate = Path(f"{path}.old")
    number = 2
    while os.path.lexists(candidate):
        candidate = Path(f"{path}.old-{number}")
        number += 1
    return candidate


def check_skills_link(runtime, link, home, findings):
    missing = missing_skills(link) if link.is_dir() else list(expected.SHIPPED_SKILLS)
    if not missing:
        return
    if link.is_symlink() and not link.exists():
        detail = f"{link} is a link to a folder that's gone"
    elif link.is_dir():
        detail = f"{link} leads to a folder that is missing the skills {', '.join(missing)}"
    else:
        detail = f"{link} is a file, not a link to the skills folder"
    clone = home / expected.SKILLS_CLONE
    steps = []
    clone_missing = missing_skills(clone / "skills")
    if clone_missing:
        steps, why = restore_clone_steps(clone, clone_missing)
        detail += why
    steps.append(f"mkdir -p {shlex.quote(str(link.parent))}")
    if link.exists() and not link.is_symlink():
        # ln would put the link inside a folder, and `-f` would delete a file.
        steps.append(f"mv {shlex.quote(str(link))} {shlex.quote(str(unused_name(link)))}")
    steps.append(f"ln -sfn {shlex.quote(str(clone / 'skills'))} {shlex.quote(str(link))}")
    findings.problem(f"{runtime}-skills", detail, f"Run `{' && '.join(steps)}`.")


def report_missing_servers(runtime, config, listed, findings, fix_for):
    for server, (url_key, path) in expected.MCP_SERVERS.items():
        if server not in listed:
            url = configured_url(config, url_key, path)
            fix = (
                fix_for(server, shlex.quote(url))
                if url
                else f"Set `{url_key}` in .rnfab/config.toml to your {server} URL, "
                "then run `rnfab doctor` again for the command."
            )
            findings.problem(f"{runtime}-mcp", f"the {server} MCP server isn't set up in {runtime}", fix)


def check_codex_servers(config, findings):
    result = run(["codex", "mcp", "list", "--json"])
    try:
        listed = {server["name"] for server in json.loads(result.stdout)} if result and result.returncode == 0 else None
    except (KeyError, TypeError, ValueError):
        listed = None
    if listed is None:
        findings.warning(
            "codex-mcp",
            f"`codex mcp list --json` couldn't list the servers: {command_failure(result)}",
            "Run `codex mcp list` and fix what it reports.",
        )
        return
    report_missing_servers(
        "codex", config, listed, findings, lambda server, url: f"Run `codex mcp add {server} --url {url}`."
    )


def list_opencode_servers():
    """Return OpenCode's `mcp list` result, asking again while its server answers that none are configured.

    The tries and the waits between them share one deadline.
    """
    deadline = monotonic() + OPENCODE_LISTING_DEADLINE_SECONDS
    while True:
        timeout = max(MIN_COMMAND_TIMEOUT_SECONDS, min(COMMAND_TIMEOUT_SECONDS, deadline - monotonic()))
        result = run(["opencode", "mcp", "list"], timeout=timeout)
        if result is None or result.returncode != 0 or OPENCODE_NO_SERVERS not in result.stdout.lower():
            return result
        if deadline - monotonic() <= OPENCODE_LIST_WAIT_SECONDS:
            return result
        sleep(OPENCODE_LIST_WAIT_SECONDS)


def check_opencode_servers(config, findings):
    result = list_opencode_servers()
    if result is None or result.returncode != 0:
        findings.warning(
            "opencode-mcp",
            f"`opencode mcp list` couldn't list the servers: {command_failure(result)}",
            "Run `opencode service restart`, then `opencode mcp list`.",
        )
        return
    text = ANSI_ESCAPE.sub("", result.stdout)
    listed = set(OPENCODE_SERVER_LINE.findall(text))
    if not listed and OPENCODE_NO_SERVERS not in text.lower():
        findings.warning(
            "opencode-mcp",
            "`opencode mcp list` printed a listing doctor can't read",
            "Run `opencode mcp list` and check that `kaneo` and `outline` are in it.",
        )
        return
    report_missing_servers(
        "opencode",
        config,
        listed,
        findings,
        lambda server, url: f"Run `opencode mcp add {server} --url {url} --global && opencode service restart`.",
    )


def find_clone(link):
    """Return the clone a skills link points into, when it is a git clone."""
    if not link.exists():
        return None
    clone = link.resolve().parent
    return clone if (clone / ".git").exists() else None


@dataclass
class CommandInstall:
    commit: str | None
    installer: str | None
    url: str | None


def find_command_install():
    """Read how the rnfab command on the path was installed, from its virtual environment. None if it isn't there."""
    program = shutil.which("rnfab")
    if not program:
        return None
    venv = Path(program).resolve().parent.parent
    if (venv / "uv-receipt.toml").is_file():
        installer = "uv"
    elif (venv / "pipx_metadata.json").is_file():
        installer = "pipx"
    else:
        installer = None
    commit = url = None
    for path in sorted(venv.glob("lib/python*/site-packages/rnfab-*.dist-info/direct_url.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        vcs = record.get("vcs_info")
        commit = vcs.get("commit_id") if isinstance(vcs, dict) else None
        commit = commit if isinstance(commit, str) and commit else None
        url = record.get("url")
        url = url.removeprefix("git+") if isinstance(url, str) and url else None
        # A URL that starts with a dash would be read by git as an option.
        url = None if url and url.startswith("-") else url
    return CommandInstall(commit, installer, url)


def command_upgrade_fix(installer):
    if installer == "uv":
        return "`uv tool upgrade rnfab`"
    if installer == "pipx":
        return "`pipx upgrade rnfab`"
    return f"`pipx install --force git+{expected.REPO_URL}`"


def find_main_commit(url):
    environment = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    result = run(["git", "ls-remote", url, f"refs/heads/{expected.MAIN_BRANCH}"], environment)
    if result is None or result.returncode != 0 or not result.stdout.strip():
        return None, command_failure(
            result
        ) if result is None or result.returncode != 0 else f"{url} has no {expected.MAIN_BRANCH} branch"
    return result.stdout.split()[0], None


def short(commit):
    return commit[:SHORT_COMMIT_LENGTH]


def check_versions(command, plugin_commit, clone, findings):
    """Compare each install's commit with the newest on main, and the command's with the plugin's."""
    installs = []
    if command is None:
        findings.warning(
            "install-version",
            "the rnfab command isn't on the path, so its version can't be compared",
            f"Install it with {command_upgrade_fix(None)}.",
        )
    elif command.commit is None:
        findings.warning(
            "install-version",
            "the rnfab command's install record has no commit, as in a local install, so its version can't be compared",
            f"To follow main, install it from GitHub with {command_upgrade_fix(command.installer)}.",
        )
    else:
        installs.append(Install("the rnfab command", command.commit, command_upgrade_fix(command.installer)))
    if plugin_commit:
        installs.append(Install("the Claude Code plugin", plugin_commit, PLUGIN_UPDATE_FIX))
    clone_commit = None
    if clone is not None:
        result = run(["git", "-C", str(clone), "rev-parse", "HEAD"])
        clone_commit = result.stdout.strip() if result and result.returncode == 0 else None
    if clone_commit:
        installs.append(
            Install(f"the skills clone at {clone}", clone_commit, f"`git -C {shlex.quote(str(clone))} pull --ff-only`")
        )
    if not installs:
        return
    url = (command.url if command else None) or expected.REPO_URL
    main_commit, why_not = find_main_commit(url)
    if main_commit is None:
        findings.warning(
            "install-version",
            f"the newest commit on {expected.MAIN_BRANCH} couldn't be read from {url}: {why_not}",
            f"Check the network, then run `git ls-remote {shlex.quote(url)} refs/heads/{expected.MAIN_BRANCH}`.",
        )
    compare(installs, main_commit, findings)


def compare(installs, main_commit, findings):
    by_name = {install.name: install for install in installs}
    command = by_name.get("the rnfab command")
    plugin = by_name.get("the Claude Code plugin")
    others = [install for install in installs if install not in (command, plugin)]
    if command and plugin and command.commit != plugin.commit:
        stale = [install for install in (command, plugin) if main_commit is None or install.commit != main_commit]
        findings.problem(
            "install-mismatch",
            f"the rnfab command is at {short(command.commit)}, and the Claude Code plugin is at {short(plugin.commit)}",
            f"Run {' and '.join(install.fix for install in stale)}.",
        )
        behind = []
    else:
        behind = [install for install in (command, plugin) if install and main_commit and install.commit != main_commit]
    if behind:
        names = " and ".join(install.name for install in behind)
        findings.warning(
            "install-behind",
            f"{names} {'is' if len(behind) == 1 else 'are'} behind the newest commit on {expected.MAIN_BRANCH}",
            f"Run {' and '.join(install.fix for install in behind)}.",
        )
    for install in others:
        if main_commit and install.commit != main_commit:
            findings.warning(
                "install-behind",
                f"{install.name} is behind the newest commit on {expected.MAIN_BRANCH}",
                f"Run {install.fix}.",
            )
