"""rnfab notify --test: one test message to every configured channel."""

import json
import subprocess
import sys

import pytest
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


WEBHOOK_TOKEN = "webhook-token-abcdef123456"


def webhook_environment(discord):
    return {
        **fake_environment(discord),
        "DISCORD_WEBHOOK_URL": f"{discord.url}/api/webhooks/123456789012/{WEBHOOK_TOKEN}",
    }


def assert_no_secret(result, *secrets):
    assert "Traceback" not in result.stderr
    for secret in secrets:
        assert secret not in result.stdout
        assert secret not in result.stderr


@pytest.mark.parametrize("echo", ["url", "token"])
def test_webhook_secret_is_hidden_on_both_streams_when_discord_echoes_it_in_an_error(tmp_path, servers, echo):
    discord, telegram = servers([(400, {"message": "x"})]), servers([(200, {"ok": True})])
    environment = webhook_environment(discord)
    echoed = environment["DISCORD_WEBHOOK_URL"] if echo == "url" else WEBHOOK_TOKEN
    discord.responses[:] = [(400, {"message": f"Invalid webhook {echoed}"})]
    repo = make_repo(tmp_path, telegram.url)

    test_run = run_with_environment(repo, environment, "--test")
    normal_run = run_with_environment(repo, environment, "--skill", "work", "--kind", "STOP", "--text", "stopped")

    assert test_run.returncode == 1
    assert normal_run.returncode == 0
    assert json.loads(normal_run.stdout)["sent_to"] == "telegram"
    for result in (test_run, normal_run):
        assert_no_secret(result, WEBHOOK_TOKEN, environment["DISCORD_WEBHOOK_URL"])
        assert "***" in result.stdout + result.stderr


@pytest.mark.parametrize(
    "answer",
    [(200, {"ok": False, "description": f"Unauthorized: bad token {FAKE_TOKEN}"}), (401, {"description": FAKE_TOKEN})],
    ids=["ok-false", "http-error"],
)
def test_bot_token_is_hidden_on_both_streams_when_telegram_echoes_it(tmp_path, servers, answer):
    discord, telegram = servers([(204, None)]), servers([answer])
    repo = make_repo(tmp_path, telegram.url)
    environment = fake_environment(discord)
    broken = {**environment, "DISCORD_WEBHOOK_URL": "bad"}

    test_run = run_with_environment(repo, environment, "--test")
    normal_run = run_with_environment(repo, broken, "--skill", "work", "--kind", "STOP", "--text", "stopped")

    assert test_run.returncode == 1
    assert_no_secret(test_run, FAKE_TOKEN)
    assert "telegram" in test_run.stderr
    assert_no_secret(normal_run, FAKE_TOKEN)
    assert "warning" in normal_run.stderr


@pytest.mark.parametrize(
    "notify",
    ['notify = "oops"\n', "[notify]\nenabled = true\nchannels = 5\n", "[notify]\nenabled = true\nchannels = [1]\n"],
    ids=["text", "no-list", "no-tables"],
)
def test_error_without_a_traceback_when_the_notify_settings_are_malformed(tmp_path, servers, notify):
    discord = servers([(204, None)])
    repo = make_repo(tmp_path, "http://127.0.0.1:1")
    (repo / ".rnfab/config.toml").write_text("config_version = 1\n" + notify)

    test_run = run_with_environment(repo, fake_environment(discord), "--test")
    normal_run = run_with_environment(
        repo, fake_environment(discord), "--skill", "work", "--kind", "STOP", "--text", "stopped"
    )

    assert test_run.returncode == 1
    assert "notify" in test_run.stderr
    assert normal_run.returncode == 0
    assert "notify" in normal_run.stderr
    assert_no_secret(test_run)
    assert_no_secret(normal_run)


@pytest.mark.parametrize("arguments", [["--test"], ["--skill", "work", "--kind", "STOP", "--text", "stopped"]])
def test_no_crash_when_notifications_are_off_and_the_webhook_is_malformed(tmp_path, servers, arguments):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": True})])
    repo = make_repo(tmp_path, telegram.url, enabled=False)
    environment = {**fake_environment(discord), "DISCORD_WEBHOOK_URL": "https://[broken"}

    result = run_with_environment(repo, environment, *arguments)

    assert result.returncode == 0
    assert_no_secret(result)


def test_ordinary_words_are_kept_and_only_the_token_is_hidden_when_discord_echoes_the_token(tmp_path, servers):
    discord, telegram = servers([(400, {"message": "x"})]), servers([(200, {"ok": True})])
    environment = webhook_environment(discord)
    discord.responses[:] = [(400, {"message": f"webhooks need a valid token, not {WEBHOOK_TOKEN}"})]
    repo = make_repo(tmp_path, telegram.url)

    result = run_with_environment(repo, environment, "--test")

    assert WEBHOOK_TOKEN not in result.stdout + result.stderr
    assert "webhooks need a valid token" in result.stderr


@pytest.mark.parametrize("arguments", [["--test"], ["--skill", "work", "--kind", "STOP", "--text", "stopped"]])
def test_channel_names_are_kept_when_the_webhook_path_holds_a_channel_name(tmp_path, servers, arguments):
    discord, telegram = servers([(500, {"message": "down"})]), servers([(200, {"ok": True})])
    environment = {**fake_environment(discord), "DISCORD_WEBHOOK_URL": f"{discord.url}/telegram/discord-hook"}
    repo = make_repo(tmp_path, telegram.url)

    result = run_with_environment(repo, environment, *arguments)

    report = json.loads(result.stdout)
    if arguments == ["--test"]:
        assert [(entry["channel"], entry["status"]) for entry in report["results"]] == [
            ("discord", "failed"),
            ("telegram", "sent"),
        ]
    else:
        assert report["sent_to"] == "telegram"


def test_a_short_bot_token_is_hidden_when_telegram_echoes_it(tmp_path, servers):
    discord, telegram = servers([(204, None)]), servers([(200, {"ok": False, "description": "bad token tok1"})])
    repo = make_repo(tmp_path, telegram.url)
    environment = {**fake_environment(discord), "TELEGRAM_BOT_TOKEN": "tok1"}

    result = run_with_environment(repo, environment, "--test")

    assert "tok1" not in result.stdout + result.stderr
    assert "bad token" in result.stderr
