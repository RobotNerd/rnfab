"""Find the repo root and load its committed, secret-free .rnfab/config.toml.

A repo that hasn't moved from the old .sdlc/ folder still loads its .sdlc/config.toml.
"""

import tomllib
from pathlib import Path

CONFIG_PATH = ".rnfab/config.toml"
LEGACY_CONFIG_PATH = ".sdlc/config.toml"
REQUIRED_KEYS = ("config_version",)
SUPPORTED_CONFIG_VERSION = 1


class ConfigError(Exception):
    pass


def find_repo_root(start=None):
    start = Path(start or Path.cwd()).resolve()
    for directory in (start, *start.parents):
        # .git is a directory in a clone, and a file in a worktree.
        if (directory / ".git").exists():
            return directory
    raise ConfigError(f"{start} is not inside a git repository, so {CONFIG_PATH} can't be found")


def load_config(start=None):
    repo_root = find_repo_root(start)
    path = repo_root / CONFIG_PATH
    if not path.is_file() and (repo_root / LEGACY_CONFIG_PATH).is_file():
        path = repo_root / LEGACY_CONFIG_PATH
    if not path.is_file():
        raise ConfigError(f"no config file at {path}; expected {CONFIG_PATH} at the repo root")
    try:
        with path.open("rb") as config_file:
            config = tomllib.load(config_file)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(f"{path} isn't valid TOML: {error}") from None
    except OSError as error:
        raise ConfigError(f"{path} can't be read: {error.strerror or error}") from None

    missing = [key for key in REQUIRED_KEYS if lookup(config, key) is None]
    if missing:
        raise ConfigError(f"{path} is missing required keys: {', '.join(missing)}")

    version = config["config_version"]
    # bool is a subclass of int, so `true` would otherwise pass as 1.
    if type(version) is not int or version != SUPPORTED_CONFIG_VERSION:
        raise ConfigError(
            f"{path} has config_version {version!r}; "
            f"this version of rnfab supports config_version {SUPPORTED_CONFIG_VERSION}"
        )
    return config


def lookup(config, dotted_key):
    value = config
    for part in dotted_key.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value
