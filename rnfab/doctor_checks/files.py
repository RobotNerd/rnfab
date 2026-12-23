"""The files group: compare a repo's config, .gitignore, .env keys, settings, AGENTS.md, CLAUDE.md, and guideline docs
with what's expected.

Reads only the repo's files and asks git what it tracks. It makes no network request and changes nothing.
"""

import json
import subprocess
import tomllib
from pathlib import Path

from rnfab import expected, guideline_review
from rnfab.config import CONFIG_PATH, LEGACY_CONFIG_PATH, SUPPORTED_CONFIG_VERSION, lookup
from rnfab.doctor_checks import Findings
from rnfab.env import find_env_path, key_of
from rnfab.validate import split_sections

NAME = "files"
SUMMARY = "check the repo's config, .gitignore, AGENTS.md, CLAUDE.md, and guideline docs, with no network"
# `git ls-files` reads the local index and answers in milliseconds. The session start hook has 30 seconds in all.
GIT_TIMEOUT_SECONDS = 5
# What a config folder holds besides the config: the scratch state the skills keep, which is git-ignored.
SCRATCH_FOLDER = "local"


def check(repo_root):
    return check_files(repo_root)


def check_files(repo_root):
    """Return the problems and warnings in the repo's files."""
    repo_root = Path(repo_root)
    findings = Findings()
    # A repo with no config isn't set up, so the other files are missing for the same reason.
    if not (repo_root / CONFIG_PATH).is_file() and not (repo_root / LEGACY_CONFIG_PATH).is_file():
        findings.problem("config", f"no config file; expected {CONFIG_PATH} at the repo root", "Run `rnfab setup`.")
        return findings
    check_config(repo_root, findings)
    check_ignore_lines(repo_root, findings)
    check_env_not_tracked(repo_root, findings)
    check_retired_env_keys(repo_root, findings)
    check_allow_list(repo_root, findings)
    check_agents_files(repo_root, findings)
    check_guideline_sections(repo_root, findings)
    check_guideline_review(repo_root, findings)
    return findings


def check_config(repo_root, findings):
    path = repo_root / CONFIG_PATH
    if not path.is_file():
        path = repo_root / LEGACY_CONFIG_PATH
        findings.problem(
            "config-location",
            f"the config is still at {LEGACY_CONFIG_PATH}",
            f"Run `{move_command(repo_root)}`, then commit the move.",
        )
    name = path.relative_to(repo_root).as_posix()
    try:
        config = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        findings.problem("config", f"{name} isn't valid TOML: {error}", "Fix the file.")
        return
    except OSError as error:
        findings.problem("config", f"{name} can't be read: {reason(error)}", "Fix the file's permissions.")
        return
    malformed = check_shapes(config, findings)
    check_required_keys(config, findings, malformed)
    check_settings(config, findings)


def move_command(repo_root):
    """Return a shell command that moves the old config folder's contents to the new one, whatever git tracks.

    `git mv` of the folder fails for an untracked config, and nests the folder when the new one exists.
    """
    old, new = Path(LEGACY_CONFIG_PATH).parent.as_posix(), Path(CONFIG_PATH).parent.as_posix()
    steps = [f"mkdir -p {new}", f"mv {LEGACY_CONFIG_PATH} {CONFIG_PATH}"]
    left = {entry.name for entry in (repo_root / old).iterdir()} - {Path(LEGACY_CONFIG_PATH).name}
    if SCRATCH_FOLDER in left and not (repo_root / new / SCRATCH_FOLDER).exists():
        steps.append(f"mv {old}/{SCRATCH_FOLDER} {new}/{SCRATCH_FOLDER}")
        left.remove(SCRATCH_FOLDER)
    if not left:
        steps.append(f"rmdir {old}")
    return " && ".join(steps)


def check_shapes(config, findings):
    """List each section that isn't a table, and channels that aren't a list of tables. Return the sections."""
    malformed = set()
    for section, known in expected.KNOWN_SETTINGS.items():
        if isinstance(known, dict) and section in config and not isinstance(config[section], dict):
            malformed.add(section)
            findings.problem(
                "config-shape",
                f"{section} in {CONFIG_PATH} must be a table, and it is {type(config[section]).__name__}",
                f"Make `{section}` a `[{section}]` table.",
            )
    channels = lookup(config, "notify.channels")
    if channels is not None and not (isinstance(channels, list) and all(isinstance(item, dict) for item in channels)):
        malformed.add("notify")
        findings.problem(
            "config-shape",
            f"notify.channels in {CONFIG_PATH} must be a list of tables",
            "Write each channel as a `[[notify.channels]]` table.",
        )
    return malformed


def check_required_keys(config, findings, malformed=()):
    for key in expected.REQUIRED_KEYS:
        if key.split(".")[0] in malformed:
            continue
        value = lookup(config, key)
        if value is not None and key != "config_version" and not isinstance(value, str):
            findings.problem(
                "config-shape",
                f"{key} in {CONFIG_PATH} must be text, and it is {type(value).__name__}",
                f"Set `{key}` to a quoted string.",
            )
        elif value is None:
            findings.problem("config-keys", f"{key} is missing from {CONFIG_PATH}", f"Add `{key}`; `rnfab setup` can.")
        elif value == "" and key not in expected.EMPTY_ALLOWED_KEYS:
            findings.problem("config-keys", f"{key} is empty in {CONFIG_PATH}", f"Set `{key}` to its value.")
    version = config.get("config_version")
    # bool is a subclass of int, so `true` would otherwise pass as 1.
    if version is not None and (type(version) is not int or version != SUPPORTED_CONFIG_VERSION):
        findings.problem(
            "config-version",
            f"config_version is {version!r}, and this rnfab supports {SUPPORTED_CONFIG_VERSION}",
            f"Set `config_version = {SUPPORTED_CONFIG_VERSION}`, or update rnfab.",
        )


def check_settings(config, findings):
    """List the settings that were retired as problems, and the keys nothing reads as warnings."""
    for path, retired in find_unexpected_settings(config, expected.KNOWN_SETTINGS):
        if retired:
            findings.problem("retired-settings", f"{path} is retired", expected.RETIRED_SETTINGS[path])
        else:
            findings.warning(
                "unread-keys", f"{path} is set, but nothing reads it", f"Delete `{path}` from {CONFIG_PATH}."
            )


def find_unexpected_settings(table, known, prefix=""):
    """Yield (path, retired) for each key that isn't in `known`. Arrays of tables share one path."""
    for key, value in table.items():
        path = f"{prefix}{key}"
        if path in expected.RETIRED_SETTINGS:
            yield path, True
        elif key not in known:
            yield path, False
        elif isinstance(known[key], dict):
            for child in value if isinstance(value, list) else [value]:
                if isinstance(child, dict):
                    yield from find_unexpected_settings(child, known[key], f"{path}.")


def check_ignore_lines(repo_root, findings):
    path = repo_root / ".gitignore"
    try:
        present = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()} if path.is_file() else set()
    except (OSError, UnicodeDecodeError) as error:
        findings.problem(
            "gitignore", f".gitignore can't be read: {reason(error)}", "Fix the file's encoding or access."
        )
        return
    for line in expected.IGNORE_LINES:
        if line not in present:
            findings.problem("gitignore", f"`{line}` is not in .gitignore", f"Add the line `{line}` to .gitignore.")


def check_env_not_tracked(repo_root, findings):
    fix = "Run `git ls-files .env` and fix what it reports."
    try:
        result = subprocess.run(
            ["git", "ls-files", "--", ".env"],
            capture_output=True,
            check=False,
            cwd=repo_root,
            stdin=subprocess.DEVNULL,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        findings.warning(
            "env-tracked", f"git didn't say whether .env is tracked within {GIT_TIMEOUT_SECONDS} seconds", fix
        )
        return
    except OSError as error:
        findings.warning("env-tracked", f"git couldn't run to say whether .env is tracked: {error}", fix)
        return
    if result.returncode != 0:
        findings.warning(
            "env-tracked",
            f"git couldn't say whether .env is tracked: {result.stderr.strip()}",
            fix,
        )
    elif result.stdout.strip():
        findings.problem(
            "env-tracked",
            ".env is tracked by git, so its secrets are committed",
            "Run `git rm --cached .env`, commit, and rotate every key in it.",
        )


def check_retired_env_keys(repo_root, findings):
    """Warn for each retired key still in .env. Reads only the key names, so no value is printed."""
    try:
        lines = find_env_path(repo_root).read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return
    present = {key_of(line) for line in lines}
    for key in expected.RETIRED_ENV_KEYS:
        if key in present:
            findings.warning(
                "env-retired-key",
                f"{key} is set in .env, and nothing reads it",
                f"Delete the `{key}` line from .env. rnfab never changes .env.",
            )


def find_allow_list(document):
    """Return the settings document's permissions.allow list, or None when it has none."""
    permissions = document.get("permissions") if isinstance(document, dict) else None
    allow = permissions.get("allow") if isinstance(permissions, dict) else None
    return allow if isinstance(allow, list) else None


def find_linked_settings(repo_root):
    """Return the settings file's path or its folder's, whichever is a link, or None when neither is."""
    folder = repo_root / Path(expected.SETTINGS_FILE).parent
    path = repo_root / expected.SETTINGS_FILE
    return next((link for link in (folder, path) if link.is_symlink()), None)


def check_allow_list(repo_root, findings):
    """Warn about the commands the allow list lacks, and the ones it still allows that no longer exist.

    A repo with no settings file, or one with no allow list, doesn't ask for the commands, so it has nothing to check.
    """
    linked = find_linked_settings(repo_root)
    if linked is not None:
        shown = linked.relative_to(repo_root)
        findings.warning(
            "settings-allow",
            f"{shown} is a link, so its allow list wasn't checked",
            f"Make {shown} a regular file or folder. rnfab won't follow a link that may point outside the repo.",
        )
        return
    path = repo_root / expected.SETTINGS_FILE
    if not path.is_file():
        return
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        findings.warning(
            "settings-allow",
            f"{expected.SETTINGS_FILE} can't be read as JSON: {reason(error)}",
            "Fix the file, so `rnfab setup` can check its allow list.",
        )
        return
    allow = find_allow_list(document)
    if allow is None:
        return
    for entry in expected.ALLOW_ENTRIES:
        if entry not in allow:
            findings.warning(
                "settings-allow",
                f"`{entry}` is not in the allow list of {expected.SETTINGS_FILE}",
                f"Add `{entry}` to permissions.allow; `rnfab setup files` can.",
            )
    for entry in expected.RETIRED_ALLOW_ENTRIES:
        if entry in allow:
            findings.warning(
                "settings-allow",
                f"`{entry}` is in the allow list of {expected.SETTINGS_FILE}, and its command is gone",
                f"Delete `{entry}` from permissions.allow; `rnfab setup files` can.",
            )


def reason(error):
    return getattr(error, "strerror", None) or type(error).__name__


def check_agents_files(repo_root, findings):
    if not (repo_root / expected.AGENTS_FILE).is_file():
        findings.problem(
            "agents-md",
            f"{expected.AGENTS_FILE} is missing",
            f"Create {expected.AGENTS_FILE} with the project's rules and checks.",
        )
    claude_path = repo_root / expected.CLAUDE_FILE
    try:
        lines = claude_path.read_text(encoding="utf-8").splitlines() if claude_path.is_file() else []
    except (OSError, UnicodeDecodeError) as error:
        findings.problem(
            "claude-md",
            f"{expected.CLAUDE_FILE} can't be read: {reason(error)}",
            "Fix the file's encoding or access.",
        )
        return
    if expected.CLAUDE_IMPORT_LINE not in (line.strip() for line in lines):
        detail = f"{expected.CLAUDE_FILE} " + ("doesn't import AGENTS.md" if lines else "is missing")
        findings.problem(
            "claude-md", detail, f"Put the line `{expected.CLAUDE_IMPORT_LINE}` in {expected.CLAUDE_FILE}."
        )


def check_guideline_sections(repo_root, findings):
    """List each section the skills depend on that its guideline doc lacks, or that a missing doc would hold."""
    for name, sections in expected.REQUIRED_GUIDELINE_SECTIONS.items():
        path = repo_root / expected.GUIDELINES_FOLDER / name
        shown = f"{expected.GUIDELINES_FOLDER}/{name}"
        default = expected.DEFAULT_GUIDELINES_FOLDER / name
        try:
            present = split_sections(path.read_text(encoding="utf-8")) if path.is_file() else None
        except (OSError, UnicodeDecodeError) as error:
            findings.problem("guideline-sections", f"{shown} can't be read: {reason(error)}", "Fix the file.")
            continue
        for section in sections:
            if present is None:
                detail = f"{shown} is missing, and the skills need its `{section}` section"
                fix = "Run `rnfab setup files`, which copies rnfab's default."
            elif section not in present:
                detail = f"{shown} has no `{section}` section, which the skills need"
                fix = f"Add a `## {section}` section. rnfab's default {name} is at {default}."
            else:
                continue
            findings.problem("guideline-sections", detail, fix)


def check_guideline_review(repo_root, findings):
    """Warn once, with a count, when guideline sections differ from the defaults and no decision covers them."""
    try:
        count = len(guideline_review.unreviewed_sections(repo_root))
    except guideline_review.ReviewError as error:
        findings.warning(
            "guideline-review", f"the guideline docs couldn't be compared with the defaults: {error}", "Fix it."
        )
        return
    if count:
        plural = "section is" if count == 1 else "sections are"
        findings.warning(
            "guideline-review",
            f"{count} guideline {plural} missing or different from rnfab's defaults, and no decision covers it",
            "Run `rnfab guidelines list`, then `rnfab guidelines record` for each.",
        )
