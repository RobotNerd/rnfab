"""The `rnfab next-batch` command, against a fake Kaneo and a fake gh."""

import json
import os
import stat
import subprocess
import sys

import pytest
from kaneo_fake import API_KEY, PROJECT_ID, WORKSPACE_ID, FakeKaneo

CONFIG = """\
config_version = 1
branch_prefix = "ex-"

[kaneo]
project_id = "{project_id}"
project_slug = "EX"
url = "{kaneo_url}"
workspace_id = "{workspace_id}"
"""

GH_SCRIPT = """\
#!/bin/sh
[ "$1" = "auth" ] && exit 0
printf '%s' "$GH_FAKE_PRS"
"""


def make_task(number, status="to-do", labels=(), position=None):
    return {
        "id": f"task-{number}",
        "labels": [{"id": f"label-{name}", "name": name} for name in labels],
        "number": number,
        "position": number if position is None else position,
        "status": status,
    }


def relation(kind, source, target):
    return {"relationType": kind, "sourceTaskId": f"task-{source}", "targetTaskId": f"task-{target}"}


@pytest.fixture
def kaneo():
    created = []

    def start(*arguments):
        server = FakeKaneo(*arguments)
        created.append(server)
        return server

    yield start
    for server in created:
        server.close()


def run(tmp_path, server, prs=()):
    (tmp_path / ".git").mkdir(exist_ok=True)
    (tmp_path / ".rnfab").mkdir(exist_ok=True)
    (tmp_path / ".rnfab/config.toml").write_text(
        CONFIG.format(kaneo_url=server.url, project_id=PROJECT_ID, workspace_id=WORKSPACE_ID)
    )
    (tmp_path / ".env").write_text(f"KANEO_API_KEY={API_KEY}\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(GH_SCRIPT)
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    environment = {
        **os.environ,
        "GH_FAKE_PRS": json.dumps([{"headRefName": branch} for branch in prs]),
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
    }
    result = subprocess.run(
        [sys.executable, "-m", "rnfab", "next-batch"],
        capture_output=True,
        check=False,
        cwd=tmp_path,
        env=environment,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


# Criterion: a tick with a batch building changes nothing.
def test_picks_no_batch_when_a_task_is_in_progress(tmp_path, kaneo):
    server = kaneo([make_task(1, status="in-progress"), make_task(2)])
    result = run(tmp_path, server)
    assert result["keys"] == []
    assert "EX-1" in result["reason"]
    assert server.changes == []


# Criterion: a tick at the cap changes nothing.
def test_picks_no_batch_when_open_agent_pull_requests_reach_the_cap(tmp_path, kaneo):
    server = kaneo([make_task(1)])
    result = run(tmp_path, server, prs=["ex-3-first", "ex-4-second", "feature/by-hand"])
    assert result == {"keys": [], "reason": "2 of 2 open agent pull requests"}


def test_picks_the_top_lone_task_when_it_has_no_epic(tmp_path, kaneo):
    server = kaneo([make_task(1, position=2), make_task(2, position=1)])
    assert run(tmp_path, server, prs=["ex-3-first"]) == {"keys": ["EX-2"]}


# Criterion: a tick starts a batch from one epic's top unblocked, non-manual To Do tasks.
def test_picks_the_top_tasks_of_one_epic_when_the_top_task_has_one(tmp_path, kaneo):
    tasks = [
        make_task(1, status="in-review"),
        make_task(2),
        make_task(3),
        make_task(4, labels=("manual",)),
        make_task(5),
        make_task(6),
        make_task(7),
        make_task(9),
    ]
    relations = [
        *(relation("subtask", 1, number) for number in (2, 3, 4, 5, 6)),
        relation("blocks", 2, 3),
        relation("blocks", 9, 5),
        relation("blocks", 5, 6),
    ]
    assert run(tmp_path, kaneo(tasks, relations)) == {"keys": ["EX-2", "EX-3"]}


def test_skips_blocked_manual_and_epic_tasks_when_picking_the_top(tmp_path, kaneo):
    tasks = [make_task(1), make_task(2, labels=("manual",)), make_task(3), make_task(4), make_task(5)]
    relations = [relation("subtask", 1, 5), relation("blocks", 2, 3)]
    assert run(tmp_path, kaneo(tasks, relations)) == {"keys": ["EX-4"]}


def test_ignores_a_blocker_that_is_done_when_picking_the_top(tmp_path, kaneo):
    tasks = [make_task(1, status="done"), make_task(2)]
    assert run(tmp_path, kaneo(tasks, [relation("blocks", 1, 2)])) == {"keys": ["EX-2"]}


# Criterion: with no ready task, a tick changes nothing.
def test_picks_no_batch_when_no_to_do_task_is_ready(tmp_path, kaneo):
    tasks = [make_task(1, labels=("manual",)), make_task(2), make_task(3, status="planned")]
    result = run(tmp_path, kaneo(tasks, [relation("blocks", 1, 2)]))
    assert result["keys"] == []
    assert "no unblocked" in result["reason"]


def test_skips_a_task_whose_blocker_comes_later_in_board_order(tmp_path, kaneo):
    tasks = [make_task(1, status="in-review"), make_task(2), make_task(3), make_task(4)]
    relations = [*(relation("subtask", 1, number) for number in (2, 3, 4)), relation("blocks", 3, 2)]
    assert run(tmp_path, kaneo(tasks, relations)) == {"keys": ["EX-3", "EX-4"]}


def test_never_picks_tasks_in_a_blocker_cycle(tmp_path, kaneo):
    tasks = [make_task(1, status="in-review"), make_task(2), make_task(3), make_task(4)]
    relations = [
        *(relation("subtask", 1, number) for number in (2, 3, 4)),
        relation("blocks", 2, 3),
        relation("blocks", 3, 2),
    ]
    assert run(tmp_path, kaneo(tasks, relations)) == {"keys": ["EX-4"]}


def test_picks_no_batch_when_only_a_blocker_cycle_is_left(tmp_path, kaneo):
    tasks = [make_task(1), make_task(2)]
    result = run(tmp_path, kaneo(tasks, [relation("blocks", 1, 2), relation("blocks", 2, 1)]))
    assert result["keys"] == []
    assert "no unblocked" in result["reason"]
