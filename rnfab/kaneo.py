"""Read and change Kaneo tasks by key, and print JSON.

Skills use these commands instead of the Kaneo MCP tools, because the REST API signs in with
the .env key and doesn't expire. A task key is `<project_slug>-<number>`. Exits 1 with the
reason on stderr when a task or label is unknown, or the API key is refused. Nothing changes
before every key and label in the call is checked.
"""

import argparse
import json
import re
import sys
from pathlib import Path

from rnfab import board
from rnfab.backends.rest import RestError
from rnfab.config import ConfigError, find_repo_root, load_config
from rnfab.env import EnvError

KEY_PATTERN = re.compile(r"(.+)-(\d+)")
RELATION_TYPES = ("blocks", "subtask")
# New tasks wait in Planned until the developer approves them.
DEFAULT_CREATE_STATUS = "planned"
REFUSED_STATUSES = (401, 403)


class KaneoError(Exception):
    pass


def main(argv=None, start=None, api=None):
    arguments = parse_arguments(argv)
    try:
        repo_root = find_repo_root(start)
        settings = load_config(repo_root).get("kaneo", {})
        api = api or board.connect(repo_root, settings)
        result = COMMANDS[arguments.command](api, settings, arguments)
    except RestError as error:
        if error.status in REFUSED_STATUSES:
            error = f"Kaneo refused KANEO_API_KEY (HTTP {error.status}); check the key in .env: {error}"
        print(f"error: {error}", file=sys.stderr)
        return 1
    except (ConfigError, EnvError, KaneoError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


def parse_arguments(argv):
    parser = argparse.ArgumentParser(prog="rnfab kaneo", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name, summary):
        command = commands.add_parser(name, help=summary, description=summary)
        if name != "create":
            command.add_argument("key", help="the task key, such as EX-12")
        return command

    add("get", "print a task's id, number, title, status, labels, description, and relations")
    add("set-status", "move a task to a status").add_argument("status", help="a column slug, such as in-review")
    add("comment", "add a comment to a task").add_argument("text", help="the comment, in markdown")
    add("position", "move a task to a position in its column").add_argument("position", type=int)
    add("describe", "replace a task's description").add_argument("description_file", help="a file holding the markdown")
    add("label", "attach a workspace label to a task").add_argument("label", help="the label's name")
    relate = add("relate", "link a task to another")
    relate.add_argument("relation", choices=RELATION_TYPES, help="`EX-1 blocks EX-2` or `EX-1 subtask EX-2`")
    relate.add_argument("other_key", help="the key of the task the relation points to")
    create = add("create", "create a task, and print its key and id")
    create.add_argument("--title", required=True)
    create.add_argument("--description-file", required=True, help="a file holding the markdown description")
    create.add_argument("--status", default=DEFAULT_CREATE_STATUS)
    create.add_argument("--label", action="append", default=[], help="a label name; repeat for more")
    return parser.parse_args(argv)


def find_task(api, settings, key):
    match = KEY_PATTERN.fullmatch(key)
    if not match or match[1] != settings.get("project_slug"):
        raise KaneoError(f"no task {key}")
    _, tasks = board.read_board(api, settings["project_id"])
    for task in tasks:
        if task["number"] == int(match[2]):
            return task
    raise KaneoError(f"no task {key}")


def find_label_id(api, settings, name):
    labels = api.list_workspace_labels(settings["workspace_id"])
    # The workspace's own label has no task. The same name on a task is that task's copy.
    for label in labels:
        if label["name"] == name and label.get("taskId") is None:
            return label["id"]
    raise KaneoError(f"no label {name!r}")


def task_json(api, settings, task):
    slug = settings["project_slug"]
    detail = api.get_task(task["id"])
    relations = []
    for relation in api.task_relations(task["id"]):
        outgoing = relation["sourceTaskId"] == task["id"]
        other = relation["targetTask" if outgoing else "sourceTask"]
        relations.append(
            {
                "direction": "to" if outgoing else "from",
                "key": other and board.task_key(slug, other["number"]),
                "type": relation["relationType"],
            }
        )
    return {
        "comments": [comment["content"] for comment in api.task_comments(task["id"])],
        "description": detail["description"],
        "id": task["id"],
        "key": board.task_key(slug, task["number"]),
        "labels": sorted(label["name"] for label in task["labels"]),
        "number": task["number"],
        "relations": relations,
        "status": detail["status"],
        "title": detail["title"],
        "updated_at": last_update(api, task["id"], detail),
    }


def last_update(api, task_id, detail):
    """Kaneo tasks carry no update date, so take the newest activity: a change, a comment, or the creation."""
    dates = [item["createdAt"] for item in api.task_activity(task_id) if item.get("createdAt")]
    return max(dates, default=detail.get("createdAt"))


def refresh(api, settings, key):
    """Read the task again, so the printed task shows the change."""
    return task_json(api, settings, find_task(api, settings, key))


def get(api, settings, arguments):
    return refresh(api, settings, arguments.key)


def set_status(api, settings, arguments):
    api.set_status(find_task(api, settings, arguments.key)["id"], arguments.status)
    return refresh(api, settings, arguments.key)


def comment(api, settings, arguments):
    api.add_comment(find_task(api, settings, arguments.key)["id"], arguments.text)
    return refresh(api, settings, arguments.key)


def position(api, settings, arguments):
    task = find_task(api, settings, arguments.key)
    api.replace_task(api.get_task(task["id"]), position=arguments.position)
    return refresh(api, settings, arguments.key)


def describe(api, settings, arguments):
    task = find_task(api, settings, arguments.key)
    description = Path(arguments.description_file).read_text(encoding="utf-8")
    api.replace_task(api.get_task(task["id"]), description=description)
    return refresh(api, settings, arguments.key)


def label(api, settings, arguments):
    task = find_task(api, settings, arguments.key)
    api.attach_label(find_label_id(api, settings, arguments.label), task["id"])
    return refresh(api, settings, arguments.key)


def relate(api, settings, arguments):
    source = find_task(api, settings, arguments.key)
    target = find_task(api, settings, arguments.other_key)
    api.create_relation(source["id"], target["id"], arguments.relation)
    return refresh(api, settings, arguments.key)


def create(api, settings, arguments):
    description = Path(arguments.description_file).read_text(encoding="utf-8")
    label_ids = [find_label_id(api, settings, name) for name in arguments.label]
    created = api.create_task(settings["project_id"], arguments.title, description, arguments.status)
    for label_id in label_ids:
        api.attach_label(label_id, created["id"])
    return {"id": created["id"], "key": board.task_key(settings["project_slug"], created["number"])}


COMMANDS = {
    "comment": comment,
    "create": create,
    "describe": describe,
    "get": get,
    "label": label,
    "position": position,
    "relate": relate,
    "set-status": set_status,
}
