"""What the Kaneo and Outline check groups share: reading their settings and key, and describing a failed request.

A group that can't run reports one problem and stops, so doctor still runs every other group.
"""

import tomllib

from rnfab.config import ConfigError, load_config
from rnfab.env import EnvError, find_env_path, load_env, require_secret

REFUSED_STATUSES = (401, 403)


class MalformedResponse(Exception):
    """A service answered with success, in a shape rnfab doesn't expect."""


def require_list(answer, what):
    if not isinstance(answer, list) or not all(isinstance(item, dict) for item in answer):
        raise MalformedResponse(f"the {what} aren't a list of objects")
    return answer


def read_settings(repo_root, section, names, group, findings):
    """Return the config's `[section]` table, or None after adding a problem when `names` can't all be read."""
    try:
        table = load_config(repo_root).get(section, {})
    except (ConfigError, tomllib.TOMLDecodeError) as error:
        findings.problem(f"{group}-config", f"can't read the config to check {section}: {error}", "Fix the config.")
        return None
    if not isinstance(table, dict):
        findings.problem(
            f"{group}-config", f"{section} in the config must be a table", f"Make `{section}` a `[{section}]` table."
        )
        return None
    missing = [name for name in names if not isinstance(table.get(name), str) or not table[name]]
    if missing:
        keys = ", ".join(f"{section}.{name}" for name in missing)
        findings.problem(
            f"{group}-config", f"{keys} is not set to text in the config", f"Set {keys}; `rnfab setup` can."
        )
        return None
    return table


def read_key(repo_root, name, group, findings):
    """Return the API key named `name` from .env or the environment, or None after adding a problem."""
    try:
        env_path = find_env_path(repo_root)
        return require_secret(load_env(env_path), name, env_path)
    except EnvError as error:
        findings.problem(f"{group}-key", str(error), f"Add {name} to .env.")
    except OSError as error:
        findings.problem(
            f"{group}-key",
            f"the .env file can't be read: {error.strerror or type(error).__name__}",
            "Fix the file's access.",
        )
    return None


def report_failure(error, service, key_name, key, group, findings):
    """Add the problem for a failed request: a refused key, or a service that can't be asked."""
    # Nothing in a message should hold the key, but a service might echo one back.
    text = str(error).replace(key, "***")
    if error.status in REFUSED_STATUSES:
        findings.problem(
            f"{group}-key", f"{service} refused {key_name} (HTTP {error.status})", f"Replace {key_name} in .env."
        )
    else:
        findings.problem(f"{group}-unreachable", f"{service} can't be checked: {text}", f"Check {service} is running.")


def report_malformed(error, service, group, findings):
    """Add the problem for an answer with an unexpected shape, so the other groups still run."""
    # A KeyError's text is the missing field's name. Nothing else here is the service's own text.
    what = f"it has no {error}" if isinstance(error, KeyError) else str(error) or type(error).__name__
    findings.problem(
        f"{group}-response",
        f"{service} answered in a shape rnfab doesn't expect ({what})",
        f"Check that the URL in the config is {service} itself, not a proxy or a login page, and that it is current.",
    )
