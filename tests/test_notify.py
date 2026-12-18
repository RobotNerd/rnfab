"""The notify script: one message to the primary channel, or to the failover when it fails."""

import json
import subprocess
import sys
from pathlib import Path

from notify_fakes import FAKE_TOKEN, MARKER, fake_environment, make_repo

ROOT = Path(__file__).resolve().parent.parent
NOTIFY = [sys.executable, "-m", "rnfab", "notify"]
LINK = "https://kaneo.example.com/task?id=12&view=full"


def run_notify(repo, discord, *arguments, chat_id="4242"):
    command = [*NOTIFY, "--project", "rnfab", "--skill", "implement-task", "--kind", "STOP"]
    return subprocess.run(
        [*command, *arguments],
        capture_output=True,
        check=False,
        cwd=repo,
        env=fake_environment(discord, chat_id),
        text=True,
        timeout=30,
    )


def test_nothing_is_sent_when_notifications_are_off(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url, enabled=False)

    result = run_notify(repo, discord, "--text", "critic rejected 3×, decision needed")

    assert result.returncode == 0
    assert discord.requests == []
    assert telegram.requests == []
    assert not (repo / MARKER).exists()


def test_one_discord_message_is_sent_when_discord_is_up(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)

    result = run_notify(
        repo, discord, "--task", "EX-12", "--text", "critic rejected 3×, decision needed", "--link", LINK
    )

    assert result.returncode == 0, result.stderr
    assert len(discord.requests) == 1
    request = discord.requests[0]
    assert request["path"] == "/api/webhooks/1/fake"
    assert request["json"]["content"] == (
        f"⚙️ rnfab · implement-task · STOP · EX-12: critic rejected 3×, decision needed\n[Open EX-12]({LINK})"
    )
    assert request["headers"]["User-Agent"].startswith("rnfab-notify/")
    assert telegram.requests == []
    assert (repo / MARKER).is_file()


def test_telegram_gets_the_message_when_discord_fails(tmp_path, servers):
    discord, telegram = servers([(503, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)

    result = run_notify(repo, discord, "--task", "EX-12", "--text", "tests <failed> & stopped", "--link", LINK)

    assert result.returncode == 0, result.stderr
    assert len(telegram.requests) == 1
    request = telegram.requests[0]
    assert request["path"] == f"/bot{FAKE_TOKEN}/sendMessage"
    assert request["headers"]["User-Agent"].startswith("rnfab-notify/")
    assert request["json"]["chat_id"] == "4242"
    assert request["json"]["parse_mode"] == "HTML"
    assert request["json"]["link_preview_options"] == {"is_disabled": True}
    assert request["json"]["text"] == (
        "⚙️ rnfab · implement-task · STOP · EX-12: tests &lt;failed&gt; &amp; stopped\n"
        '<a href="https://kaneo.example.com/task?id=12&amp;view=full">Open EX-12</a>'
    )
    assert discord.requests[0]["headers"]["User-Agent"].startswith("rnfab-notify/")
    assert (repo / MARKER).is_file()
    assert "sent to telegram" in result.stderr
    assert "not sent" not in result.stderr


def test_telegram_chat_id_is_read_from_the_env_file(tmp_path, servers):
    discord, telegram = servers([(503, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)
    (repo / ".env").write_text("TELEGRAM_CHAT_ID=5151\n")

    result = run_notify(repo, discord, "--text", "batch finished", chat_id=None)

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["sent_to"] == "telegram"
    assert [request["json"]["chat_id"] for request in telegram.requests] == ["5151"]


def test_warning_names_the_key_and_env_path_when_the_chat_id_is_missing(tmp_path, servers):
    discord, telegram = servers([(503, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)

    result = run_notify(repo, discord, "--text", "batch finished", chat_id=None)

    assert result.returncode == 0
    assert telegram.requests == []
    assert "TELEGRAM_CHAT_ID" in result.stderr
    assert str(repo / ".env") in result.stderr


def test_warning_says_to_move_a_chat_id_left_in_the_config(tmp_path, servers):
    discord, telegram = servers([(503, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url, chat_id="4242")

    result = run_notify(repo, discord, "--text", "batch finished")

    assert result.returncode == 0
    assert telegram.requests == []
    assert "move it to" in result.stderr
    assert "TELEGRAM_CHAT_ID" in result.stderr


def test_discord_is_retried_once_when_it_answers_429(tmp_path, servers):
    discord = servers([(429, {"retry_after": 0.01}), (204, None)])
    telegram = servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)

    result = run_notify(repo, discord, "--text", "batch finished")

    assert result.returncode == 0, result.stderr
    assert len(discord.requests) == 2
    assert telegram.requests == []


def test_telegram_gets_the_message_when_discord_still_answers_429_after_a_retry(tmp_path, servers):
    discord = servers([(429, {"retry_after": 0.01})])
    telegram = servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)

    result = run_notify(repo, discord, "--text", "batch finished")

    assert result.returncode == 0, result.stderr
    assert len(discord.requests) == 2
    assert len(telegram.requests) == 1


def test_warning_and_exit_0_when_both_channels_fail(tmp_path, servers):
    discord, telegram = servers([(503, None)]), servers([(503, None)])
    repo = make_repo(tmp_path, telegram.url)

    result = run_notify(repo, discord, "--text", "batch finished")

    assert result.returncode == 0
    assert "warning" in result.stderr.lower()
    assert FAKE_TOKEN not in result.stderr
    assert "/api/webhooks/" not in result.stderr
    assert not (repo / MARKER).exists()


def test_warning_gives_the_services_reason_when_a_channel_refuses_the_message(tmp_path, servers):
    discord = servers([(404, {"message": "Unknown Webhook", "code": 10015})])
    telegram = servers([(400, {"ok": False, "error_code": 400, "description": "Bad Request: chat not found"})])
    repo = make_repo(tmp_path, telegram.url)

    result = run_notify(repo, discord, "--text", "batch finished")

    assert result.returncode == 0
    assert "Unknown Webhook" in result.stderr
    assert "Bad Request: chat not found" in result.stderr
    assert FAKE_TOKEN not in result.stderr


def test_warning_and_exit_0_when_the_config_is_missing(tmp_path, servers):
    discord = servers([(204, None)])
    (tmp_path / ".git").mkdir()

    result = run_notify(tmp_path, discord, "--text", "batch finished")

    assert result.returncode == 0
    assert ".rnfab/config.toml" in result.stderr
    assert discord.requests == []


def test_message_starts_with_the_default_emoji_when_the_config_has_none(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)

    run_notify(repo, discord, "--text", "batch finished")

    assert discord.requests[0]["json"]["content"].startswith("⚙️ rnfab · ")


def test_message_starts_with_the_configured_emoji_on_both_channels(tmp_path, servers):
    discord, telegram = servers([(503, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url, emoji="🌸")

    run_notify(repo, discord, "--text", "batch finished")

    assert discord.requests[0]["json"]["content"].startswith("🌸 rnfab · ")
    assert telegram.requests[0]["json"]["text"].startswith("🌸 rnfab · ")


def test_message_starts_with_the_project_when_the_emoji_is_empty(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url, emoji="")

    run_notify(repo, discord, "--text", "batch finished")

    assert discord.requests[0]["json"]["content"].startswith("rnfab · ")


def test_done_message_has_both_links_when_both_are_given(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)
    guide = "https://t3.example.com/guide/9"

    result = run_notify(repo, discord, "--kind", "DONE", "--text", "batch ready", "--link", LINK, "--guide-link", guide)

    assert result.returncode == 0, result.stderr
    assert [request["json"]["content"] for request in discord.requests] == [
        f"⚙️ rnfab · implement-task · DONE: batch ready\n[Pull request]({LINK})\n[PR guide]({guide})"
    ]


def test_ask_message_ends_with_the_reply_line_when_reply_is_given(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)

    result = run_notify(repo, discord, "--kind", "ASK", "--text", "which?", "--link", LINK, "--reply", "a, b, or c")

    assert result.returncode == 0, result.stderr
    assert discord.requests[0]["json"]["content"].endswith("\nReply: a, b, or c")


def test_ask_exits_1_and_sends_nothing_when_reply_is_missing(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)

    result = run_notify(repo, discord, "--kind", "ASK", "--text", "which?")

    assert result.returncode == 1
    assert "--reply" in result.stderr
    assert discord.requests == []
    assert telegram.requests == []
    assert not (repo / MARKER).exists()


def test_digest_exits_2_and_sends_nothing_because_the_kind_was_removed(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)

    result = run_notify(repo, discord, "--kind", "DIGEST", "--text", "merged and waiting")

    assert result.returncode == 2
    assert "invalid choice: 'DIGEST'" in result.stderr
    assert discord.requests == []
    assert telegram.requests == []
    assert not (repo / MARKER).exists()


def test_each_remaining_kind_is_sent_once(tmp_path, servers):
    discord, telegram = servers([(204, None)] * 3), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)
    extra = {"ASK": ["--reply", "a or b"], "DONE": ["--link", LINK, "--guide-link", LINK], "STOP": []}

    for kind, arguments in extra.items():
        result = run_notify(repo, discord, "--kind", kind, "--text", "message", *arguments)
        assert result.returncode == 0, result.stderr

    assert [request["json"]["content"].split(": ")[0].split(" · ")[2] for request in discord.requests] == [
        "ASK",
        "DONE",
        "STOP",
    ]
