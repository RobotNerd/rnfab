"""What the Kaneo and Outline check groups share: reading their settings and key, and describing a failed request.

A group that can't run reports one problem and stops, so doctor still runs every other group.
"""

import tomllib

from rnfab.config import ConfigError, load_config
from rnfab.env import EnvError, find_env_path, load_env, require_secret

REFUSED_STATUSES = (401, 403)


def read_settings(repo_root, section, names, group, findings):
    """Return the config's `[section]` table, or None after adding a problem when `names` can't all be read."""
    try:
        table = load_config(repo_root).get(section, {})
    except (ConfigError, tomllib.TOMLDecodeError) as error:
        findings.problem(f"{group}-config", f"can't read the config to check {section}: {error}", "Fix the config.")
        return None
    missing = [name for name in names if not table.get(name)]
    if missing:
        keys = ", ".join(f"{section}.{name}" for name in missing)
        findings.problem(f"{group}-config", f"{keys} is not set in the config", f"Set {keys}; `rnfab setup` can.")
        return None
    return table


def read_key(repo_root, name, group, findings):
    """Return the API key named `name` from .env or the environment, or None after adding a problem."""
    env_path = find_env_path(repo_root)
    try:
        return require_secret(load_env(env_path), name, env_path)
    except EnvError as error:
        findings.problem(f"{group}-key", str(error), f"Add {name} to .env.")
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
