"""The `rnfab preflight` command, against a fake Kaneo, a fake Outline, and a fake gh."""

import json
import os
import stat
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from kaneo_fake import API_KEY, PROJECT_ID, WORKSPACE_ID, FakeKaneo

OUTLINE_KEY = "fake-outline-key"

CONFIG = """\
config_version = 1
branch_prefix = "ex-"
test_command = "{test_command}"

[kaneo]
project_id = "{project_id}"
project_slug = "EX"
url = "{kaneo_url}"
workspace_id = "{workspace_id}"

[outline]
url = "{outline_url}"
"""

GH_SCRIPT = """\
#!/bin/sh
if [ "$1" = "auth" ]; then
  [ "$GH_FAKE_AUTH" = "fail" ] && { echo "not logged in" >&2; exit 1; }
  exit 0
fi
printf '%s' "$GH_FAKE_PRS"
"""


def make_task(number, status="to-do", labels=()):
    return {
        "id": f"task-{number}",
        "labels": [{"id": f"label-{name}", "name": name} for name in labels],
        "number": number,
        "position": number,
        "status": status,
    }


@pytest.fixture
def servers():
    created = []

    def kaneo(*arguments, **keywords):
        server = FakeKaneo(*arguments, **keywords)
        created.append(server)
        return server

    class Outline(BaseHTTPRequestHandler):
        def do_POST(self):
            allowed = self.headers["Authorization"] == f"Bearer {OUTLINE_KEY}"
            self.send_response(200 if allowed else 401)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *arguments):
            pass

    outline = ThreadingHTTPServer(("127.0.0.1", 0), Outline)
    threading.Thread(target=outline.serve_forever, args=(0.05,), daemon=True).start()
    yield kaneo, f"http://127.0.0.1:{outline.server_port}"
    outline.shutdown()
    outline.server_close()
    for server in created:
        server.close()


def run(
    tmp_path, kaneo, outline_url, *keys, test_command="python3 -m pytest", outline_key=OUTLINE_KEY, prs=(), gh_ok=True
):
    (tmp_path / ".git").mkdir(exist_ok=True)
    (tmp_path / ".rnfab").mkdir(exist_ok=True)
    (tmp_path / ".rnfab/config.toml").write_text(
        CONFIG.format(
            kaneo_url=kaneo.url,
            outline_url=outline_url,
            project_id=PROJECT_ID,
            test_command=test_command,
            workspace_id=WORKSPACE_ID,
        )
    )
    (tmp_path / ".env").write_text(f"KANEO_API_KEY={API_KEY}\nOUTLINE_API_KEY={outline_key}\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(GH_SCRIPT)
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    environment = {
        **os.environ,
        "GH_FAKE_AUTH": "ok" if gh_ok else "fail",
        "GH_FAKE_PRS": json.dumps([{"headRefName": branch} for branch in prs]),
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
    }
    return subprocess.run(
        [sys.executable, "-m", "rnfab", "preflight", *keys],
        capture_output=True,
        check=False,
        cwd=tmp_path,
        env=environment,
        text=True,
    )


def test_prints_ok_when_every_check_passes(tmp_path, servers):
    kaneo, outline_url = servers
    result = run(tmp_path, kaneo([make_task(1)]), outline_url, "EX-1")
    assert json.loads(result.stdout) == {"ok": True}
    assert result.returncode == 0


def test_names_kaneo_when_its_key_is_refused(tmp_path, servers):
    kaneo, outline_url = servers
    result = run(tmp_path, kaneo([make_task(1)], refuse=True), outline_url, "EX-1")
    assert result.returncode == 1
    assert "Kaneo refused KANEO_API_KEY" in result.stdout


def test_names_outline_when_its_key_is_refused(tmp_path, servers):
    kaneo, outline_url = servers
    result = run(tmp_path, kaneo([make_task(1)]), outline_url, "EX-1", outline_key="wrong")
    assert result.returncode == 1
    assert "Outline refused OUTLINE_API_KEY" in result.stdout


def test_names_gh_when_auth_status_fails(tmp_path, servers):
    kaneo, outline_url = servers
    result = run(tmp_path, kaneo([make_task(1)]), outline_url, "EX-1", gh_ok=False)
    assert result.returncode == 1
    assert "gh auth status failed" in result.stdout


def test_reports_the_command_when_its_program_is_missing(tmp_path, servers):
    kaneo, outline_url = servers
    result = run(tmp_path, kaneo([make_task(1)]), outline_url, "EX-1", test_command="nosuchtool --fast")
    assert result.returncode == 1
    assert "nosuchtool --fast" in result.stdout


def manual_blocker_board(kaneo):
    blocker = make_task(2, labels=("manual",))
    relation = {"relationType": "blocks", "sourceTaskId": "task-2", "targetTaskId": "task-1"}
    return kaneo([make_task(1), blocker], [relation])


def test_reports_both_keys_when_a_manual_task_blocks_the_batch(tmp_path, servers):
    kaneo, outline_url = servers
    result = run(tmp_path, manual_blocker_board(kaneo), outline_url, "EX-1")
    assert result.returncode == 1
    assert "EX-1" in result.stdout and "EX-2" in result.stdout


def test_passes_when_the_manual_blocker_is_done(tmp_path, servers):
    kaneo, outline_url = servers
    board = manual_blocker_board(kaneo)
    board.tasks["task-2"]["status"] = "done"
    result = run(tmp_path, board, outline_url, "EX-1")
    assert result.returncode == 0


def test_reports_count_and_cap_when_open_agent_pull_requests_reach_the_cap(tmp_path, servers):
    kaneo, outline_url = servers
    prs = ["ex-1-first", "ex-2-second", "feature/by-hand"]
    result = run(tmp_path, kaneo([make_task(1)]), outline_url, "EX-1", prs=prs)
    assert result.returncode == 1
    assert "2 of 2 open agent pull requests" in result.stdout


def test_lists_every_failure_when_several_checks_fail(tmp_path, servers):
    kaneo, outline_url = servers
    result = run(tmp_path, manual_blocker_board(kaneo), outline_url, "EX-1", test_command="nosuchtool")
    assert result.returncode == 1
    failures = json.loads(result.stdout)["failures"]
    assert len(failures) == 2
    assert any("nosuchtool" in failure for failure in failures)
    assert any("EX-2" in failure for failure in failures)
