"""Send one ASK, DONE, or STOP notification to the primary channel, or to the failover when it fails.

A failed notification never blocks a skill: every failure is a warning on stderr,
and the exit code is 0. A call missing what its kind needs exits 1 and sends nothing.
Prints the result as JSON on stdout.

`--test` sends one test message to every configured channel instead, and exits 1 when any fails.
"""

import argparse
import json
import sys
import time
from importlib.metadata import PackageNotFoundError, version

from rnfab.backends.discord import DiscordNotifier
from rnfab.backends.interfaces import NotifierError
from rnfab.backends.telegram import DEFAULT_API_URL, TelegramNotifier
from rnfab.config import ConfigError, find_repo_root, load_config
from rnfab.env import EnvError, find_env_path, load_env, require_secret
from rnfab.redact import Redactor

KINDS = ("ASK", "DONE", "STOP")
# The Stop hook skips its own message while this exists.
MARKER_PATH = ".rnfab/local/notify-sent"
DEFAULT_EMOJI = "⚙️"
ROLES = ("primary", "failover")
TEST_KIND = "TEST"


class NotifyError(Exception):
    pass


def main(argv=None):
    arguments = parse_arguments(argv)
    redact = redactor()
    if arguments.test:
        return run_test(arguments, redact=redact)
    problem = missing_for_kind(arguments)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 1
    try:
        result = notify(arguments)
    except (ConfigError, EnvError, NotifyError) as error:
        result = {"sent_to": None, "warning": f"notification not sent: {redact(str(error))}"}
    except Exception as error:  # noqa: BLE001 - anything unexpected is still only a warning, so the skill carries on
        result = {"sent_to": None, "warning": f"notification not sent: unexpected {type(error).__name__}"}
    if "warning" in result:
        print(f"warning: {result['warning']}", file=sys.stderr)
    print(json.dumps(result))
    return 0


def redactor(start=None):
    """Return the redaction for the repo's secrets. A service's error might echo a webhook URL or a bot token."""
    try:
        return Redactor.for_repo(find_repo_root(start))
    except ConfigError:
        return Redactor()


def parse_arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--guide-link", help="the PR guide URL, required for DONE")
    parser.add_argument("--kind", choices=KINDS)
    parser.add_argument("--link", help="a URL, shown as link text")
    parser.add_argument("--link-text", help='defaults to "Open <task>", or "Open" with no task')
    parser.add_argument("--project", help="defaults to the repo's directory name")
    parser.add_argument("--reply", help='the accepted answers, such as "a, b, or c", required for ASK')
    parser.add_argument("--skill")
    parser.add_argument("--task", help="the task key, such as KEY-12")
    parser.add_argument("--test", action="store_true", help="send one test message to every configured channel")
    parser.add_argument("--text", help="what's needed, in a few words")
    arguments = parser.parse_args(argv)
    if not arguments.test:
        absent = [f"--{name}" for name in ("kind", "skill", "text") if getattr(arguments, name) is None]
        if absent:
            parser.error(f"the following arguments are required: {', '.join(absent)}")
    return arguments


def missing_for_kind(arguments):
    if arguments.kind == "ASK" and not arguments.reply:
        return '--kind ASK needs --reply "<the accepted answers>"'
    if arguments.kind == "DONE" and not (arguments.link and arguments.guide_link):
        return "--kind DONE needs --link (the pull request) and --guide-link (the PR guide)"
    return None


def notify(arguments, start=None):
    repo_root = find_repo_root(start)
    config = load_config(repo_root)
    settings = notify_settings(config)
    if not settings.get("enabled", False):
        return {"sent_to": None, "reason": "notifications are off"}
    # Each text from a service is redacted before it goes into the result, so the result's own fields stay as they are.
    redact = Redactor.for_repo(repo_root)

    text = message(arguments, repo_root, settings.get("emoji", DEFAULT_EMOJI))
    failures = []
    for channel in channels_in_order(settings):
        name = channel.get("type", "unknown")
        try:
            build_notifier(channel, repo_root).send(arguments.kind, text)
        except (EnvError, NotifierError, NotifyError) as error:
            failures.append(f"{name}: {redact(str(error))}")
            continue
        write_marker(repo_root)
        result = {"sent_to": name}
        if failures:
            result["warning"] = f"sent to {name}, the failover, after {'; '.join(failures)}"
        return result
    raise NotifyError("; ".join(failures) or "no channels in notify.channels")


def message(arguments, repo_root, emoji=DEFAULT_EMOJI):
    """Build the whole message, links as Markdown links and the reply line last."""
    project = arguments.project or repo_root.name
    prefix = " · ".join([project, arguments.skill, arguments.kind, *([arguments.task] if arguments.task else [])])
    lead = f"{emoji} " if emoji else ""
    lines = [f"{lead}{prefix}: {arguments.text}"]
    if arguments.kind == "DONE":
        lines.append(f"[{arguments.link_text or 'Pull request'}]({arguments.link})")
        lines.append(f"[PR guide]({arguments.guide_link})")
    elif arguments.link:
        link_text = arguments.link_text or " ".join(["Open", *([arguments.task] if arguments.task else [])])
        lines.append(f"[{link_text}]({arguments.link})")
    if arguments.reply:
        lines.append(f"Reply: {arguments.reply}")
    return "\n".join(lines)


def run_test(arguments, start=None, redact=None):
    """Send one test message to every channel, so the failover is proven too. Exit 1 when any fails."""
    redact = redact or redactor(start)
    try:
        repo_root = find_repo_root(start)
        settings = notify_settings(load_config(repo_root))
        if not settings.get("enabled", False):
            print(json.dumps({"results": [], "reason": "notifications are off"}))
            return 0
        text = test_message(arguments, repo_root, settings.get("emoji", DEFAULT_EMOJI))
        results = [send_test(channel, text, repo_root, redact) for channel in channels_in_order(settings)]
    except (ConfigError, EnvError, NotifyError) as error:
        print(f"error: test notification not sent: {redact(str(error))}", file=sys.stderr)
        return 1
    print(json.dumps({"results": results}))
    failed = [result for result in results if result["status"] == "failed"]
    for result in failed:
        print(f"error: {result['channel']} failed: {result['reason']}", file=sys.stderr)
    if not results:
        print("error: no channels in notify.channels", file=sys.stderr)
    return 1 if failed or not results else 0


def send_test(channel, text, repo_root, redact):
    name = channel.get("type", "unknown")
    try:
        build_notifier(channel, repo_root).send(TEST_KIND, text)
    except (EnvError, NotifierError, NotifyError) as error:
        return {"channel": name, "reason": redact(str(error)), "status": "failed"}
    except Exception as error:  # noqa: BLE001 - one channel's failure must not stop the others from being tested
        # The text of an unexpected error might quote a secret URL, so only its type is reported.
        return {"channel": name, "reason": f"unexpected {type(error).__name__}", "status": "failed"}
    return {"channel": name, "status": "sent"}


def test_message(arguments, repo_root, emoji=DEFAULT_EMOJI):
    lead = f"{emoji} " if emoji else ""
    project = arguments.project or repo_root.name
    return f"{lead}{project} · notify · TEST: this is a test message, no action needed"


def notify_settings(config):
    settings = config.get("notify", {})
    if not isinstance(settings, dict):
        raise NotifyError("notify in .rnfab/config.toml must be a table")
    return settings


def channels_in_order(settings):
    channels = settings.get("channels", [])
    if not isinstance(channels, list) or not all(isinstance(channel, dict) for channel in channels):
        raise NotifyError("notify.channels in .rnfab/config.toml must be a list of tables")
    for channel in channels:
        if channel.get("role") not in ROLES:
            raise NotifyError(f"notify.channels role {channel.get('role')!r} must be one of: {', '.join(ROLES)}")
    return sorted(channels, key=lambda channel: ROLES.index(channel["role"]))


def build_notifier(channel, repo_root):
    env_path = find_env_path(repo_root)
    secrets = load_env(env_path)
    user_agent = f"rnfab-notify/{package_version()}"
    channel_type = channel.get("type")
    if channel_type == "discord":
        return DiscordNotifier(require_secret(secrets, "DISCORD_WEBHOOK_URL", env_path), user_agent)
    if channel_type == "telegram":
        if "chat_id" in channel:
            raise NotifyError(
                "chat_id on the telegram channel in .rnfab/config.toml is no longer read; "
                f"move it to {env_path} as TELEGRAM_CHAT_ID"
            )
        return TelegramNotifier(
            require_secret(secrets, "TELEGRAM_BOT_TOKEN", env_path),
            require_secret(secrets, "TELEGRAM_CHAT_ID", env_path),
            user_agent,
            channel.get("api_url", DEFAULT_API_URL),
        )
    raise NotifyError(f"unknown notify.channels type {channel_type!r}; known types: discord, telegram")


def package_version():
    try:
        return version("rnfab")
    except PackageNotFoundError:
        return "unknown"


def write_marker(repo_root):
    marker = repo_root / MARKER_PATH
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"sent_at": time.time()}))
