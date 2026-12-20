"""rnfab notify --test: one test message to every configured channel."""

import json
import subprocess
import sys

from notify_fakes import FAKE_TOKEN, MARKER, fake_environment, make_repo

NOTIFY_TEST = [sys.executable, "-m", "rnfab", "notify", "--test"]


def run_notify_test(repo, discord, *arguments):
    return subprocess.run(
        [*NOTIFY_TEST, *arguments],
        capture_output=True,
        check=False,
        cwd=repo,
        env=fake_environment(discord),
        text=True,
        timeout=30,
    )


def test_every_channel_gets_one_test_message_when_both_work(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)

    result = run_notify_test(repo, discord)

    assert result.returncode == 0, result.stderr
    assert len(discord.requests) == 1
    assert len(telegram.requests) == 1
    assert "TEST" in discord.requests[0]["json"]["content"]
    assert "TEST" in telegram.requests[0]["json"]["text"]
    report = json.loads(result.stdout)
    assert [(entry["channel"], entry["status"]) for entry in report["results"]] == [
        ("discord", "sent"),
        ("telegram", "sent"),
    ]
    assert not (repo / MARKER).exists()


def test_fallback_is_still_tested_and_exit_is_1_when_the_primary_fails(tmp_path, servers):
    discord = servers([(404, {"message": "Unknown Webhook", "code": 10015})])
    telegram = servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)

    result = run_notify_test(repo, discord)

    assert result.returncode == 1
    assert len(telegram.requests) == 1
    report = json.loads(result.stdout)
    by_channel = {entry["channel"]: entry for entry in report["results"]}
    assert by_channel["telegram"]["status"] == "sent"
    assert by_channel["discord"]["status"] == "failed"
    assert "Unknown Webhook" in by_channel["discord"]["reason"]
    assert "discord" in result.stderr
    assert "Unknown Webhook" in result.stderr
    assert FAKE_TOKEN not in result.stderr
    assert "/api/webhooks/" not in result.stderr


def test_nothing_is_sent_and_exit_is_0_when_notifications_are_off(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url, enabled=False)

    result = run_notify_test(repo, discord)

    assert result.returncode == 0, result.stderr
    assert discord.requests == []
    assert telegram.requests == []
    assert "notifications are off" in json.loads(result.stdout)["reason"]


def test_a_channel_missing_its_secret_is_reported_without_stopping_the_others(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)
    environment = fake_environment(discord)
    del environment["TELEGRAM_CHAT_ID"]

    result = subprocess.run(
        NOTIFY_TEST, capture_output=True, check=False, cwd=repo, env=environment, text=True, timeout=30
    )

    assert result.returncode == 1
    assert len(discord.requests) == 1
    assert telegram.requests == []
    assert "telegram" in result.stderr
    assert "TELEGRAM_CHAT_ID" in result.stderr


SECRET_WEBHOOK = "hooks.example.com/api/webhooks/1/leaky-secret-xyz"


def run_with_environment(repo, environment, *arguments):
    return subprocess.run(
        [sys.executable, "-m", "rnfab", "notify", *arguments],
        capture_output=True,
        check=False,
        cwd=repo,
        env=environment,
        text=True,
        timeout=30,
    )


def test_channel_fails_without_the_url_and_the_next_is_tested_when_the_webhook_has_no_scheme(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)
    environment = {**fake_environment(discord), "DISCORD_WEBHOOK_URL": SECRET_WEBHOOK}

    result = run_with_environment(repo, environment, "--test")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert "leaky-secret-xyz" not in result.stdout + result.stderr
    assert len(telegram.requests) == 1
    by_channel = {entry["channel"]: entry for entry in json.loads(result.stdout)["results"]}
    assert by_channel["telegram"]["status"] == "sent"
    assert by_channel["discord"]["status"] == "failed"
    assert by_channel["discord"]["reason"]


def test_channel_fails_without_the_token_when_the_telegram_api_url_has_no_scheme(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, "api.example.com")

    result = run_notify_test(repo, discord)

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert FAKE_TOKEN not in result.stdout + result.stderr
    assert len(discord.requests) == 1
    by_channel = {entry["channel"]: entry for entry in json.loads(result.stdout)["results"]}
    assert by_channel["discord"]["status"] == "sent"
    assert by_channel["telegram"]["status"] == "failed"
    assert telegram.requests == []


def test_failover_gets_a_normal_notification_without_the_url_leaking_when_the_webhook_has_no_scheme(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url)
    environment = {**fake_environment(discord), "DISCORD_WEBHOOK_URL": SECRET_WEBHOOK}

    result = run_with_environment(repo, environment, "--skill", "work", "--kind", "STOP", "--text", "stopped")

    assert result.returncode == 0
    assert "Traceback" not in result.stderr
    assert "leaky-secret-xyz" not in result.stdout + result.stderr
    assert len(telegram.requests) == 1
    assert json.loads(result.stdout)["sent_to"] == "telegram"
