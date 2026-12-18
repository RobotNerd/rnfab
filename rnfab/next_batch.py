"""Print the next batch a scheduled work run should start, as JSON, or why there is none.

Prints {"keys": [...]} with the batch's task keys in board order. Prints {"keys": [], "reason": "..."}
when a batch is building, the open agent pull request cap is reached, or no To Do task is ready.
Exits 1 with the reason on stderr when the board or gh can't be read.
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor

from rnfab import board, preflight
from rnfab.backends.rest import RestError
from rnfab.config import ConfigError, find_repo_root, load_config
from rnfab.env import EnvError

BUILDING = "in-progress"
READY = "to-do"


def main(argv=None, start=None, api=None):
    argparse.ArgumentParser(prog="rnfab next-batch", description=__doc__.splitlines()[0]).parse_args(argv)
    try:
        repo_root = find_repo_root(start)
        config = load_config(repo_root)
        settings = config.get("kaneo", {})
        api = api or board.connect(repo_root, settings)
        result = next_batch(api, settings, lambda: count_or_reason(repo_root, config))
    except (ConfigError, EnvError, RestError, preflight.GitHubError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


def count_or_reason(repo_root, config):
    cap = config.get("open_pr_cap", preflight.DEFAULT_OPEN_PR_CAP)
    count = preflight.count_agent_pull_requests(repo_root, config)
    return f"{count} of {cap} open agent pull requests" if count >= cap else None


def next_batch(api, settings, cap_reason):
    slug = settings.get("project_slug", "")
    columns, tasks = board.read_board(api, settings["project_id"])
    building = sorted(board.task_key(slug, task["number"]) for task in tasks if task["status"] == BUILDING)
    if building:
        return {"keys": [], "reason": f"a batch is building: {', '.join(building)}"}
    if reason := cap_reason():
        return {"keys": [], "reason": reason}
    final_statuses = {column["slug"] for column in columns if column["isFinal"]}
    candidates = sorted((task for task in tasks if task["status"] == READY), key=lambda task: task["position"])
    with ThreadPoolExecutor(board.MAX_PARALLEL_REQUESTS) as pool:
        relations = list(pool.map(lambda task: api.task_relations(task["id"]), candidates))
    pairs = zip(candidates, relations, strict=True)
    found = [describe(task, task_relations, final_statuses) for task, task_relations in pairs]
    eligible = [item for item in found if not item["manual"] and not item["epic_of"]]
    top = next((item for item in eligible if not item["blockers"]), None)
    if top is None:
        return {"keys": [], "reason": "no unblocked, non-manual To Do task"}
    members = [top] if top["epic"] is None else [item for item in eligible if item["epic"] == top["epic"]]
    batch = unblocked_within(members)
    return {"keys": [board.task_key(slug, item["number"]) for item in batch]}


def describe(task, relations, final_statuses):
    """Return what picking needs: the open blockers' numbers, the parent epic, and whether it's manual or an epic."""
    blockers = set()
    epic = None
    epic_of = False
    for relation in relations:
        incoming = relation["targetTaskId"] == task["id"]
        if relation["relationType"] == "blocks" and incoming:
            source = relation["sourceTask"]
            if board.is_open(source) and source["status"] not in final_statuses:
                blockers.add(source["number"])
        elif relation["relationType"] == "subtask":
            if incoming:
                epic = relation["sourceTaskId"]
            else:
                epic_of = True
    labels = {label["name"] for label in task.get("labels", [])}
    return {
        "blockers": blockers,
        "epic": epic,
        "epic_of": epic_of,
        "manual": preflight.MANUAL_LABEL in labels,
        "number": task["number"],
    }


def unblocked_within(members):
    """Walk the members in board order, admitting each whose open blockers are all admitted before it.

    The batch never waits on outside work or on a task later in it, and tasks in a blocker cycle are never admitted.
    """
    admitted = []
    numbers = set()
    for item in members:
        if item["blockers"] <= numbers:
            admitted.append(item)
            numbers.add(item["number"])
    return admitted
