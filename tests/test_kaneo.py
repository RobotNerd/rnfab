"""The `rnfab kaneo` command, against a fake Kaneo."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from kaneo_fake import API_KEY, PROJECT_ID, WORKSPACE_ID, FakeKaneo

SKILLS = Path(__file__).resolve().parent.parent / "skills"
KANEO_TOOL_NAME = re.compile(
    r"mcp__\w*kaneo|kaneo mcp|\b(get_task|update_task|create_task|move_task|list_tasks)\b", re.IGNORECASE
)

CONFIG = """\
config_version = 1

[kaneo]
project_id = "{project_id}"
project_slug = "EX"
url = "{url}"
workspace_id = "{workspace_id}"
"""


def make_task(number, status="to-do", title=None, description=""):
    return {
        "description": description,
        "id": f"task-{number}",
        "labels": [],
        "number": number,
        "position": number,
        "status": status,
        "title": title or f"Task {number}",
    }


@pytest.fixture
def fake():
    created = []

    def make(*arguments, **keywords):
        server = FakeKaneo(*arguments, **keywords)
        created.append(server)
        return server

    yield make
    for server in created:
        server.close()


def run(tmp_path, server, *arguments):
    (tmp_path / ".git").mkdir(exist_ok=True)
    (tmp_path / ".rnfab").mkdir(exist_ok=True)
    config = CONFIG.format(project_id=PROJECT_ID, url=server.url, workspace_id=WORKSPACE_ID)
    (tmp_path / ".rnfab/config.toml").write_text(config)
    (tmp_path / ".env").write_text(f"KANEO_API_KEY={API_KEY}\n")
    return subprocess.run(
        [sys.executable, "-m", "rnfab", "kaneo", *arguments],
        capture_output=True,
        check=False,
        cwd=tmp_path,
        text=True,
    )


def two_task_board(fake):
    first = make_task(1, description="The first task.")
    second = make_task(2)
    relation = {"relationType": "blocks", "sourceTaskId": "task-1", "targetTaskId": "task-2"}
    return fake([first, second], [relation], labels=("bug", "feature"))


def test_get_prints_the_task_as_json_when_it_exists(tmp_path, fake):
    server = two_task_board(fake)
    server.tasks["task-1"]["labels"] = [{"id": "label-bug", "name": "bug"}]
    server.activity["task-1"] = [
        {"createdAt": "2026-10-01T00:00:00.000Z"},
        {"createdAt": "2026-11-01T00:00:00.000Z"},
    ]

    result = run(tmp_path, server, "get", "EX-1")

    assert result.returncode == 0
    assert json.loads(result.stdout) == {
        "comments": [],
        "description": "The first task.",
        "id": "task-1",
        "key": "EX-1",
        "labels": ["bug"],
        "number": 1,
        "relations": [{"direction": "to", "key": "EX-2", "type": "blocks"}],
        "status": "to-do",
        "title": "Task 1",
        "updated_at": "2026-11-01T00:00:00.000Z",
    }


def test_get_takes_the_update_date_from_creation_when_there_is_no_activity(tmp_path, fake):
    server = two_task_board(fake)
    server.tasks["task-1"]["createdAt"] = "2026-09-01T00:00:00.000Z"

    result = run(tmp_path, server, "get", "EX-1")

    assert json.loads(result.stdout)["updated_at"] == "2026-09-01T00:00:00.000Z"


def test_each_change_applies_to_the_task_named_by_key(tmp_path, fake):
    server = two_task_board(fake)

    status = run(tmp_path, server, "set-status", "EX-2", "in-review")
    comment = run(tmp_path, server, "comment", "EX-1", "Done in one commit.")
    label = run(tmp_path, server, "label", "EX-2", "feature")
    relate = run(tmp_path, server, "relate", "EX-2", "subtask", "EX-1")

    assert [result.returncode for result in (status, comment, label, relate)] == [0, 0, 0, 0]
    assert server.changes == [
        ("status", "task-2", "in-review"),
        ("comment", "task-1", "Done in one commit."),
        ("label", "task-2", "feature"),
        ("relation", "task-2", "subtask", "task-1"),
    ]
    assert json.loads(status.stdout)["status"] == "in-review"
    assert json.loads(label.stdout)["labels"] == ["feature"]
    assert {"direction": "to", "key": "EX-1", "type": "subtask"} in json.loads(relate.stdout)["relations"]


def test_position_and_describe_replace_the_task_and_keep_its_other_fields(tmp_path, fake):
    server = two_task_board(fake)
    server.tasks["task-2"].update({"priority": "no-priority", "projectId": PROJECT_ID})
    description = tmp_path / "description.md"
    description.write_text("New text.\n")

    moved = run(tmp_path, server, "position", "EX-2", "0")
    described = run(tmp_path, server, "describe", "EX-2", str(description))

    assert (moved.returncode, described.returncode) == (0, 0)
    assert server.changes[0][2] == {
        "position": 0,
        "priority": "no-priority",
        "projectId": PROJECT_ID,
        "status": "to-do",
        "title": "Task 2",
    }
    assert json.loads(described.stdout)["description"] == "New text.\n"
    assert json.loads(described.stdout)["title"] == "Task 2"


def test_create_prints_the_key_and_id_and_attaches_the_labels(tmp_path, fake):
    server = two_task_board(fake)
    description = tmp_path / "description.md"
    description.write_text("## Description\n\nBody.\n")

    result = run(
        tmp_path, server, "create", "--title", "New work", "--description-file", str(description),
        "--status", "planned", "--label", "feature", "--label", "bug",
    )  # fmt: skip

    assert result.returncode == 0
    assert json.loads(result.stdout) == {"id": "task-3", "key": "EX-3"}
    created = server.tasks["task-3"]
    assert (created["title"], created["description"], created["status"]) == (
        "New work",
        "## Description\n\nBody.\n",
        "planned",
    )
    assert [label["name"] for label in created["labels"]] == ["feature", "bug"]


def test_an_unknown_key_exits_1_and_changes_nothing(tmp_path, fake):
    server = two_task_board(fake)

    result = run(tmp_path, server, "set-status", "EX-9", "done")

    assert result.returncode == 1
    assert "no task EX-9" in result.stderr
    assert server.changes == []


def test_an_unknown_label_exits_1_and_creates_nothing(tmp_path, fake):
    server = two_task_board(fake)
    description = tmp_path / "description.md"
    description.write_text("Body.\n")

    result = run(tmp_path, server, "create", "--title", "T", "--description-file", str(description), "--label", "nope")

    assert result.returncode == 1
    assert "nope" in result.stderr
    assert server.changes == []


def test_a_refused_api_key_exits_1_naming_the_key_and_changes_nothing(tmp_path, fake):
    server = fake([make_task(1)], refuse=True)

    result = run(tmp_path, server, "set-status", "EX-1", "done")

    assert result.returncode == 1
    assert "KANEO_API_KEY" in result.stderr
    assert result.stdout == ""
    assert server.changes == []


def test_no_skill_names_a_kaneo_tool():
    for skill in SKILLS.glob("*/SKILL.md"):
        assert not KANEO_TOOL_NAME.search(skill.read_text()), skill
