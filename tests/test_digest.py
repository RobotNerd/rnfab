"""The `rnfab digest` command, against a fake Kaneo, a fake gh, and a fake Discord."""

import json
import os
import stat
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest
from kaneo_fake import API_KEY, PROJECT_ID, WORKSPACE_ID, FakeKaneo
from notify_fakes import fake_environment, make_repo

GH_SCRIPT = """\
#!/bin/sh
printf '%s' "$GH_FAKE_PRS"
"""
TELEGRAM_URL = "http://127.0.0.1:9"


def make_task(number, status="to-do", labels=()):
    return {
        "id": f"task-{number}",
        "labels": [{"id": f"label-{name}", "name": name} for name in labels],
        "number": number,
        "position": number,
        "status": status,
        "title": f"Task {number}",
    }


def pull(title, hours_ago):
    merged = datetime.now(UTC) - timedelta(hours=hours_ago)
    return {"mergedAt": merged.strftime("%Y-%m-%dT%H:%M:%SZ"), "title": title, "url": f"https://example.com/{title}"}


@pytest.fixture
def kaneos():
    created = []

    def make(tasks, relations=()):
        server = FakeKaneo(tasks, relations)
        created.append(server)
        return server

    yield make
    for server in created:
        server.close()


def run_digest(tmp_path, kaneo, discord, tasks_pulls=(), *arguments):
    repo = make_repo(tmp_path, TELEGRAM_URL)
    config = repo / ".rnfab/config.toml"
    config.write_text(
        config.read_text()
        + f'\n[kaneo]\nproject_id = "{PROJECT_ID}"\nproject_slug = "EX"\nurl = "{kaneo.url}"\n'
        + f'workspace_id = "{WORKSPACE_ID}"\n'
    )
    (repo / ".env").write_text(f"KANEO_API_KEY={API_KEY}\n")
    bin_dir = repo / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(GH_SCRIPT)
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    environment = {
        **fake_environment(discord),
        "GH_FAKE_PRS": json.dumps(list(tasks_pulls)),
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
    }
    return subprocess.run(
        [sys.executable, "-m", "rnfab", "digest", *arguments],
        capture_output=True,
        check=False,
        cwd=repo,
        env=environment,
        text=True,
        timeout=30,
    )


def sent_text(discord):
    return discord.requests[0]["json"]["content"]


def test_lists_only_pull_requests_merged_in_the_last_24_hours(tmp_path, servers, kaneos):
    discord = servers([(204, None)])
    pulls = [pull("recent", 2), pull("old", 72)]
    result = run_digest(tmp_path, kaneos([]), discord, pulls)
    assert result.returncode == 0
    assert "[recent](https://example.com/recent)" in sent_text(discord)
    assert "old" not in sent_text(discord)


def test_lists_in_review_and_manual_tasks_under_one_heading(tmp_path, servers, kaneos):
    discord = servers([(204, None)])
    tasks = [make_task(1, "in-review"), make_task(2, labels=("manual",)), make_task(3, labels=("validation",))]
    run_digest(tmp_path, kaneos(tasks), discord)
    text = sent_text(discord)
    assert text.count("Waiting on you:") == 1
    waiting = text.split("Waiting on you:")[1]
    assert "EX-1 Task 1" in waiting and "EX-2 Task 2" in waiting and "EX-3 Task 3" in waiting


def blocks(blocker, blocked):
    return {"relationType": "blocks", "sourceTaskId": f"task-{blocker}", "targetTaskId": f"task-{blocked}"}


def test_a_manual_or_validation_task_with_an_open_blocker_is_not_waiting(tmp_path, servers, kaneos):
    discord = servers([(204, None)])
    tasks = [
        make_task(1, "in-progress"),
        make_task(2, labels=("manual",)),
        make_task(3, labels=("validation",)),
        make_task(4, "done"),
        make_task(5, labels=("manual",)),
    ]
    relations = [blocks(1, 2), blocks(1, 3), blocks(4, 5)]
    run_digest(tmp_path, kaneos(tasks, relations), discord)
    text = sent_text(discord)
    assert "EX-2" not in text and "EX-3" not in text
    assert "Waiting on you:\n- EX-5 Task 5" in text


def test_lists_in_progress_tasks(tmp_path, servers, kaneos):
    discord = servers([(204, None)])
    run_digest(tmp_path, kaneos([make_task(4, "in-progress")]), discord)
    assert "In progress:\n- EX-4 Task 4" in sent_text(discord)


def test_a_done_manual_task_is_not_listed(tmp_path, servers, kaneos):
    discord = servers([(204, None)])
    run_digest(tmp_path, kaneos([make_task(1, "done", labels=("manual",)), make_task(2, "in-progress")]), discord)
    assert "EX-1" not in sent_text(discord)


def test_sends_nothing_and_exits_0_when_every_list_is_empty(tmp_path, servers, kaneos):
    discord = servers([(204, None)])
    result = run_digest(tmp_path, kaneos([make_task(1, "to-do")]), discord)
    assert result.returncode == 0
    assert discord.requests == []


def test_dry_run_prints_the_message_and_sends_nothing(tmp_path, servers, kaneos):
    discord = servers([(204, None)])
    result = run_digest(tmp_path, kaneos([make_task(4, "in-progress")]), discord, (), "--dry-run")
    assert "EX-4 Task 4" in result.stdout
    assert discord.requests == []
