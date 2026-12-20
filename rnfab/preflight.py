"""Check that a batch can run unattended, before any branch exists.

Prints {"ok": true} and exits 0 when every check passes. Otherwise prints each failure, not just the
first, as JSON on stdout and as lines on stderr, and exits 1.
"""

import argparse
import json
import shlex
import shutil
import subprocess
import sys

from rnfab import board, kaneo
from rnfab.backends.rest import RestClient, RestError
from rnfab.config import ConfigError, find_repo_root, load_config
from rnfab.env import EnvError, find_env_path, load_env, require_secret

CHECK_COMMAND_KEYS = ("format_command", "lint_command", "test_command")
# Two agent pull requests wait for review at once, so a batch can't pile up unreviewed work.
DEFAULT_OPEN_PR_CAP = 2
# More open pull requests than the cap is already a failure, so the count only needs to pass the cap.
PR_LIST_LIMIT = 100
MANUAL_LABEL = "manual"


def main(argv=None, start=None, api=None):
    arguments = parse_arguments(argv)
    try:
        repo_root = find_repo_root(start)
        config = load_config(repo_root)
    except ConfigError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    failures = [
        *check_kaneo_and_blockers(repo_root, config, arguments.keys, api),
        *check_outline(repo_root, config),
        *check_github(repo_root, config),
        *check_commands(repo_root, config),
    ]
    if not failures:
        print(json.dumps({"ok": True}))
        return 0
    print(json.dumps({"failures": failures, "ok": False}, indent=2))
    for failure in failures:
        print(f"error: {failure}", file=sys.stderr)
    return 1


def parse_arguments(argv):
    parser = argparse.ArgumentParser(prog="rnfab preflight", description=__doc__.splitlines()[0])
    parser.add_argument("keys", nargs="+", help="the batch's task keys, such as EX-12")
    return parser.parse_args(argv)


def check_kaneo_and_blockers(repo_root, config, keys, api):
    settings = config.get("kaneo", {})
    try:
        api = api or board.connect(repo_root, settings)
        columns, tasks = board.read_board(api, settings["project_id"])
        return find_manual_blockers(api, settings, columns, tasks, keys)
    except RestError as error:
        if error.status in kaneo.REFUSED_STATUSES:
            return [f"Kaneo refused KANEO_API_KEY (HTTP {error.status}); check the key in .env"]
        return [f"Kaneo can't be reached: {error}"]
    except (ConfigError, EnvError, kaneo.KaneoError) as error:
        return [f"Kaneo: {error}"]


def find_manual_blockers(api, settings, columns, tasks, keys):
    final_statuses = {column["slug"] for column in columns if column["isFinal"]}
    labels_by_number = {task["number"]: {label["name"] for label in task["labels"]} for task in tasks}
    slug = settings.get("project_slug", "")
    failures = []
    for key in keys:
        task = kaneo.find_task(api, settings, key)
        for relation in api.task_relations(task["id"]):
            blocker = relation["sourceTask"]
            if relation["relationType"] != "blocks" or relation["targetTaskId"] != task["id"]:
                continue
            if not board.is_open(blocker) or blocker["status"] in final_statuses:
                continue
            if MANUAL_LABEL in labels_by_number.get(blocker["number"], set()):
                blocker_key = board.task_key(slug, blocker["number"])
                failures.append(f"{key} is blocked by {blocker_key}, which is labeled {MANUAL_LABEL} and still open")
    return failures


def check_outline(repo_root, config):
    url = config.get("outline", {}).get("url")
    if not url:
        return ["Outline: outline.url is not set in .rnfab/config.toml"]
    env_path = find_env_path(repo_root)
    try:
        key = require_secret(load_env(env_path), "OUTLINE_API_KEY", env_path)
        RestClient("Outline", f"{url.rstrip('/')}/api", key).request("check the API key", "POST", "/auth.info", {})
    except RestError as error:
        if error.status in kaneo.REFUSED_STATUSES:
            return [f"Outline refused OUTLINE_API_KEY (HTTP {error.status}); check the key in .env"]
        return [f"Outline can't be reached: {error}"]
    except EnvError as error:
        return [f"Outline: {error}"]
    return []


class GitHubError(Exception):
    pass


def check_github(repo_root, config):
    cap = config.get("open_pr_cap", DEFAULT_OPEN_PR_CAP)
    try:
        count = count_agent_pull_requests(repo_root, config)
    except GitHubError as error:
        return [str(error)]
    if count >= cap:
        return [f"{count} of {cap} open agent pull requests; merge or close one before starting a batch"]
    return []


def count_agent_pull_requests(repo_root, config):
    """Count the open pull requests whose branch starts with branch_prefix, after checking gh is signed in."""
    prefix = config.get("branch_prefix", "")
    try:
        auth = run_gh(repo_root, ["auth", "status"])
        if auth.returncode != 0:
            raise GitHubError(f"gh auth status failed: {auth.stderr.strip() or auth.stdout.strip()}")
        listing = run_gh(
            repo_root, ["pr", "list", "--state", "open", "--json", "headRefName", "--limit", str(PR_LIST_LIMIT)]
        )
        if listing.returncode != 0:
            raise GitHubError(f"gh pr list failed: {listing.stderr.strip() or listing.stdout.strip()}")
        branches = [pull["headRefName"] for pull in json.loads(listing.stdout)]
    except FileNotFoundError as error:
        raise GitHubError("gh isn't installed or isn't on the path, so gh auth status can't run") from error
    except ValueError as error:
        raise GitHubError("gh pr list printed output that isn't JSON") from error
    return sum(1 for branch in branches if branch.startswith(prefix))


def run_gh(repo_root, arguments):
    return subprocess.run(["gh", *arguments], capture_output=True, check=False, cwd=repo_root, text=True)


def check_commands(repo_root, config):
    failures = []
    for name, command, program in find_unusable_commands(repo_root, config):
        if program is None:
            failures.append(f"{name} {command!r} can't be split into a program and arguments")
        else:
            failures.append(f"{name} {command!r}: {program} isn't on the path")
    return failures


def find_unusable_commands(repo_root, config):
    """Return (key, command, program) for each check command whose program can't be run.

    The program is None when the command can't be split into a program and arguments.
    """
    unusable = []
    for name in CHECK_COMMAND_KEYS:
        command = config.get(name)
        if not command:
            continue
        try:
            program = shlex.split(command)[0]
        except (IndexError, ValueError):
            unusable.append((name, command, None))
            continue
        # A program with a slash is a path in the repo, as in .venv/bin/ruff.
        found = (repo_root / program).is_file() if "/" in program else shutil.which(program)
        if not found:
            unusable.append((name, command, program))
    return unusable
