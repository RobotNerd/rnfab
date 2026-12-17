"""Send one notification of merged pull requests, tasks waiting on the developer, and tasks in progress.

Sends nothing, and exits 0, when all three lists are empty. A failed notification is a warning
on stderr, and the exit code stays 0. With --dry-run, prints the message and sends nothing.
"""

import argparse
import json
import sys
from datetime import UTC, datetime, timedelta

from rnfab import board, notify, preflight
from rnfab.backends.rest import RestError
from rnfab.config import ConfigError, find_repo_root, load_config
from rnfab.env import EnvError

WINDOW = timedelta(hours=24)
# More pull requests than this can't merge in a day for one developer.
PR_LIST_LIMIT = 100
WAITING_STATUS = "in-review"
WAITING_LABELS = ("manual", "validation")
IN_PROGRESS_STATUS = "in-progress"


class DigestError(Exception):
    pass


def main(argv=None, start=None, api=None, now=None):
    arguments = parse_arguments(argv)
    try:
        repo_root = find_repo_root(start)
        config = load_config(repo_root)
        settings = config.get("kaneo", {})
        api = api or board.connect(repo_root, settings)
        now = now or datetime.now(UTC)
        merged = merged_pull_requests(repo_root, now)
        waiting, in_progress = open_tasks(api, settings)
    except (ConfigError, EnvError, RestError, DigestError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if not (merged or waiting or in_progress):
        print(json.dumps({"sent_to": None, "reason": "nothing to report"}))
        return 0
    text = digest_text(merged, waiting, in_progress)
    if arguments.dry_run:
        print(text)
        return 0
    print(json.dumps(send(arguments, text, repo_root)))
    return 0


def parse_arguments(argv):
    parser = argparse.ArgumentParser(prog="rnfab digest", description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="print the message and send nothing")
    parser.add_argument("--project", help="defaults to the repo's directory name")
    return parser.parse_args(argv)


def merged_pull_requests(repo_root, now):
    """Return the pull requests merged in the last 24 hours, as (title, url), newest first."""
    since = now - WINDOW
    try:
        listing = preflight.run_gh(
            repo_root,
            [
                "pr",
                "list",
                "--state",
                "merged",
                "--search",
                f"merged:>={since.date().isoformat()}",
                "--json",
                "title,url,mergedAt",
                "--limit",
                str(PR_LIST_LIMIT),
            ],
        )
        if listing.returncode != 0:
            raise DigestError(f"gh pr list failed: {listing.stderr.strip() or listing.stdout.strip()}")
        pulls = json.loads(listing.stdout)
    except FileNotFoundError:
        raise DigestError("gh isn't installed or isn't on the path") from None
    except ValueError:
        raise DigestError("gh pr list printed output that isn't JSON") from None
    recent = [pull for pull in pulls if parse_time(pull["mergedAt"]) >= since]
    recent.sort(key=lambda pull: pull["mergedAt"], reverse=True)
    return [(pull["title"], pull["url"]) for pull in recent]


def parse_time(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def open_tasks(api, settings):
    """Return the lines for tasks waiting on the developer, and for tasks in progress.

    A manual or validation task with an open blocker isn't waiting on the developer yet.
    """
    columns, tasks = board.read_board(api, settings["project_id"])
    open_statuses = [column["slug"] for column in columns if not column["isFinal"]] + [board.PLANNED]
    slug = settings.get("project_slug", "")
    waiting, in_progress = [], []
    for task in sorted((task for task in tasks if task["status"] in open_statuses), key=lambda t: t["number"]):
        labels = {label["name"] for label in task.get("labels", [])}
        line = f"{board.task_key(slug, task['number'])} {task['title']}"
        if task["status"] == WAITING_STATUS or (labels & set(WAITING_LABELS) and not is_blocked(api, task)):
            waiting.append(line)
        elif task["status"] == IN_PROGRESS_STATUS:
            in_progress.append(line)
    return waiting, in_progress


def is_blocked(api, task):
    """A manual or validation task waits on the developer only once nothing open blocks it."""
    return any(
        relation["relationType"] == "blocks"
        and relation["targetTaskId"] == task["id"]
        and board.is_open(relation["sourceTask"])
        for relation in api.task_relations(task["id"])
    )


def digest_text(merged, waiting, in_progress):
    sections = []
    if merged:
        sections.append(["Merged in the last 24 hours:", *(f"- [{title}]({url})" for title, url in merged)])
    if waiting:
        sections.append(["Waiting on you:", *(f"- {line}" for line in waiting)])
    if in_progress:
        sections.append(["In progress:", *(f"- {line}" for line in in_progress)])
    return "\n".join(["Daily digest", *("\n".join(section) for section in sections)])


def send(arguments, text, repo_root):
    argv = ["--kind", "DIGEST", "--skill", "digest", "--text", text]
    if arguments.project:
        argv += ["--project", arguments.project]
    notice = notify.parse_arguments(argv)
    try:
        result = notify.notify(notice, start=repo_root)
    except (ConfigError, EnvError, notify.NotifyError) as error:
        result = {"sent_to": None, "warning": f"notification not sent: {error}"}
    except Exception as error:  # noqa: BLE001 - anything unexpected is still only a warning
        result = {"sent_to": None, "warning": f"notification not sent: unexpected {type(error).__name__}"}
    if "warning" in result:
        print(f"warning: {result['warning']}", file=sys.stderr)
    return result
