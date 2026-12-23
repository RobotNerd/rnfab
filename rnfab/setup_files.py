"""`rnfab setup files`: create a repo's files, or bring them to the state `rnfab doctor --files` expects.

The answers it can't work out, such as ids, URLs, and check commands, come in as JSON, mirroring the config's
tables. It plans every change before it makes any, so a missing answer or an unreadable result changes nothing.
Prints {"changes", "dry_run", "message"} as JSON on stdout. Exits 1 on an error, with the reason on stderr.
"""

import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from rnfab import expected
from rnfab.atomic_write import create_file_exclusively, write_file_atomically
from rnfab.config import CONFIG_PATH, LEGACY_CONFIG_PATH, ConfigError, find_repo_root, lookup
from rnfab.config_edit import (
    ConfigEditError,
    join_lines,
    parse,
    remove_table,
    remove_top_level_key,
    replace_leading_path,
    set_string_values,
    split_lines,
    verify,
)
from rnfab.doctor_checks.files import find_allow_list, find_linked_settings, find_unexpected_settings
from rnfab.env import find_env_path, key_of

GIT_TIMEOUT_SECONDS = 30
LEGACY_FOLDER = Path(LEGACY_CONFIG_PATH).parent.as_posix()
FOLDER = Path(CONFIG_PATH).parent.as_posix()
ENV_EXAMPLE = ".env.example"
SETTINGS_FILE = expected.SETTINGS_FILE
# Config keys that hold a path, which moves with the config folder.
PATH_KEYS = ("throwaway_test_dir",)
# A key a person answers: every required key but the version, which is the same for everyone.
ANSWER_KEYS = tuple(key for key in expected.REQUIRED_KEYS if key != "config_version")
# A file in the scratch folder, which the ignore rules must cover.
SCRATCH_PROBE = f"{FOLDER}/local/probe"
# Required keys whose value isn't text.
NON_TEXT_KEYS = ("config_version",)


class SetupError(Exception):
    pass


@dataclass
class Change:
    file: str
    what: str
    apply: Callable | None = None


def main(argv=None, start=None):
    arguments = parse_arguments(argv)
    try:
        root = find_repo_root(start)
        answers = load_answers(arguments)
        check_clean(root)
        changes = plan(root, answers)
        if not arguments.dry_run:
            for change in changes:
                if change.apply:
                    change.apply()
    except (ConfigError, ConfigEditError, SetupError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"error: {error.strerror or type(error).__name__}: {error.filename or ''}".rstrip(": "), file=sys.stderr)
        return 1
    count = len(changes)
    plural = "change" if count == 1 else "changes"
    if not count:
        message = "nothing to change"
    elif arguments.dry_run:
        message = f"{count} {plural} would be made"
    else:
        message = f"{count} {plural} made"
    report = {
        "changes": [{"change": change.what, "file": change.file} for change in changes],
        "dry_run": arguments.dry_run,
        "message": message,
    }
    print(json.dumps(report, indent=2))
    print(f"rnfab setup files: {message}", file=sys.stderr)
    return 0


def parse_arguments(argv):
    parser = argparse.ArgumentParser(prog="rnfab setup files", description=__doc__.splitlines()[0])
    parser.add_argument("--answers", help="path to a JSON file with the answers")
    parser.add_argument("--json", help="the answers, as JSON text")
    parser.add_argument("--dry-run", action="store_true", help="list the changes, and make none")
    return parser.parse_args(argv)


def load_answers(arguments):
    """Return the answers as a dict of dotted key to text. An unknown key or a non-text value is an error."""
    if arguments.answers and arguments.json:
        raise SetupError("give the answers with --answers or --json, not both")
    if arguments.answers:
        text = read_text(Path(arguments.answers)) or ""
        source = arguments.answers
    else:
        text, source = arguments.json or "{}", "--json"
    try:
        answers = json.loads(text)
    except json.JSONDecodeError as error:
        raise SetupError(f"the answers in {source} aren't valid JSON: {error}") from None
    if not isinstance(answers, dict):
        raise SetupError(f"the answers in {source} must be a JSON object")
    flat = flatten(answers)
    for key, value in flat.items():
        if key not in ANSWER_KEYS:
            raise SetupError(f"unknown answer {key!r}; the answers are {', '.join(ANSWER_KEYS)}")
        if not isinstance(value, str):
            raise SetupError(f"the answer {key} must be text")
    return flat


def flatten(table, prefix=""):
    flat = {}
    for key, value in table.items():
        if isinstance(value, dict):
            flat.update(flatten(value, f"{prefix}{key}."))
        else:
            flat[f"{prefix}{key}"] = value
    return flat


def run_git(root, *arguments):
    try:
        result = subprocess.run(
            ["git", *arguments],
            capture_output=True,
            check=False,
            cwd=root,
            stdin=subprocess.DEVNULL,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SetupError(f"git {arguments[0]} didn't run: {error}") from None
    return result


def check_clean(root):
    status = run_git(root, "status", "--porcelain", "--untracked-files=all")
    if status.returncode != 0:
        raise SetupError(f"git couldn't say whether the repo has uncommitted changes: {status.stderr.strip()}")
    if not status.stdout.strip():
        return
    branch = run_git(root, "symbolic-ref", "--short", "-q", "HEAD").stdout.strip()
    if branch != expected.SETUP_BRANCH:
        raise SetupError(
            f"the repo has uncommitted changes, so nothing was changed. Commit or stash them, "
            f"or switch to the {expected.SETUP_BRANCH} branch, which setup may continue on."
        )


def read_text(path):
    """Return the file's text, or None when it doesn't exist."""
    try:
        # Bytes, so a CRLF file isn't read as LF.
        return path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        raise SetupError(f"{path} can't be read: {getattr(error, 'strerror', None) or type(error).__name__}") from None


def write_text(path, text, mode=None):
    """Write the file whole, keeping the text's newlines as given."""
    write_file_atomically(path, text.encode("utf-8"), mode)


def plan(root, answers):
    """Return the changes to make, in order. Makes none."""
    changes = [*plan_move(root), *plan_config(root, answers)]
    changes.extend(plan_gitignore(root))
    changes.extend(plan_env_example(root))
    changes.extend(plan_settings(root))
    changes.extend(plan_guidelines(root))
    changes.extend(plan_env(root))
    return changes


def is_tracked(root, path):
    return bool(run_git(root, "ls-files", "--", path.relative_to(root).as_posix()).stdout.strip())


def relative(root, path):
    return path.relative_to(root).as_posix()


def plan_move(root):
    old, new = root / LEGACY_FOLDER, root / FOLDER
    if not old.is_dir() and not old.is_symlink():
        return []
    for folder in (old, new):
        if folder.is_symlink():
            raise SetupError(
                f"{relative(root, folder)} is a link, so nothing was changed. "
                "Setup won't move files through it, since it may lead outside the repo. Make it a real folder."
            )
    moves, folders = [], [old]
    if new.exists():
        collect_moves(root, old, new, moves, folders)
    else:
        moves.append((old, new))

    def apply():
        for source, target in moves:
            target.parent.mkdir(parents=True, exist_ok=True)
            if is_tracked(root, source):
                result = run_git(root, "mv", relative(root, source), relative(root, target))
                if result.returncode != 0:
                    raise SetupError(f"git mv {relative(root, source)} failed: {result.stderr.strip()}")
            else:
                shutil.move(source, target)
        for folder in folders:
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()

    return [Change(f"{LEGACY_FOLDER}/", f"move {LEGACY_FOLDER}/ to {FOLDER}/, with its scratch files", apply)]


def collect_moves(root, source_folder, target_folder, moves, folders):
    """List what moves from one folder into another that exists, and fail on a name both have."""
    for entry in sorted(source_folder.iterdir()):
        target = target_folder / entry.name
        if not target.exists() and not target.is_symlink():
            moves.append((entry, target))
        elif entry.is_dir() and target.is_dir() and not entry.is_symlink() and not target.is_symlink():
            collect_moves(root, entry, target, moves, folders)
            folders.insert(0, entry)
        else:
            raise SetupError(
                f"can't move {relative(root, entry)}, because {relative(root, target)} exists. Remove one of them."
            )


def plan_config(root, answers):
    new_path, old_path = root / CONFIG_PATH, root / LEGACY_CONFIG_PATH
    source = new_path if new_path.is_file() else old_path if old_path.is_file() else None
    text = read_text(source) if source else ""
    new_text, descriptions = edit_config(text if text is not None else "", answers)
    if not descriptions:
        return []

    def apply():
        write_text(new_path, new_text)

    if source is None:
        return [Change(CONFIG_PATH, f"create {CONFIG_PATH}", apply)]
    changes = [Change(CONFIG_PATH, description) for description in descriptions]
    changes[0].apply = apply
    return changes


def migrate_path(value):
    """Return the path with a leading old config folder changed to the new one. A similar name elsewhere stays.

    A leading `./` is the same path, and stays.
    """
    prefix = "./" if value.startswith("./") else ""
    rest = value[len(prefix) :]
    if rest == LEGACY_FOLDER or rest.startswith(f"{LEGACY_FOLDER}/"):
        return prefix + FOLDER + rest[len(LEGACY_FOLDER) :]
    return value


def edit_config(text, answers):
    """Return the config's new text and what changed. Raises when the result wouldn't be the intended config."""
    config = parse(text, CONFIG_PATH)
    lines, ending = split_lines(text)
    result = copy.deepcopy(config)
    descriptions = []
    for path, retired in find_unexpected_settings(config, expected.KNOWN_SETTINGS):
        if retired and path in expected.RETIRED_SETTINGS_TO_MOVE:
            raise SetupError(
                f"{path} is still set in the config, and it's retired, so nothing was changed. "
                f"{expected.RETIRED_SETTINGS[path]} Then run setup again."
            )
        # A retired setting inside an array of tables has no line of its own to remove.
        if not retired or "." in path:
            continue
        edited = remove_table(lines, path) if isinstance(config[path], dict) else None
        edited = edited if edited is not None else remove_top_level_key(lines, path)
        if edited is None:
            raise ConfigEditError(f"can't find {path} in {CONFIG_PATH} to remove it")
        lines = edited
        del result[path]
        descriptions.append(f"remove {path} from {CONFIG_PATH}")
    for key in PATH_KEYS:
        value = config.get(key)
        if isinstance(value, str) and migrate_path(value) != value:
            lines = replace_leading_path(lines, key, LEGACY_FOLDER, FOLDER)
            result[key] = migrate_path(value)
            descriptions.append(f"update {key} in {CONFIG_PATH}")
    answers = {key: migrate_path(value) if key in PATH_KEYS else value for key, value in answers.items()}
    updates = []
    for table, key, value, exists in missing_keys(config, answers):
        if table and table in config and not isinstance(config[table], dict):
            raise ConfigEditError(f"{table} in {CONFIG_PATH} must be a table, so {key} can't be added to it")
        (result.setdefault(table, {}) if table else result)[key] = value
        updates.append((table, key, value))
        name = f"{table}.{key}" if table else key
        descriptions.append(f"set {name} in {CONFIG_PATH}" if exists else f"add {name} to {CONFIG_PATH}")
    lines = set_string_values(lines, config, updates)
    new_text = join_lines(lines, ending)
    if descriptions:
        verify(new_text, result, CONFIG_PATH)
    return new_text, descriptions


def missing_keys(config, answers):
    """Return (table, key, value, exists) for each required key the config lacks, or has empty and an answer fills.

    Raises naming each answer it needs. An empty answer counts as none, except for a key that may be empty.
    """
    slug = answers.get("kaneo.project_slug") or lookup(config, "kaneo.project_slug")
    updates, missing, malformed = [], [], []
    for dotted in expected.REQUIRED_KEYS:
        current = lookup(config, dotted)
        if current is not None and dotted not in NON_TEXT_KEYS and not isinstance(current, str):
            malformed.append(dotted)
            continue
        may_be_empty = dotted in expected.EMPTY_ALLOWED_KEYS or dotted in expected.IDS_SET_BY_SERVICES
        answer = answers.get(dotted)
        if current is not None:
            blank = isinstance(current, str) and not current.strip()
            if blank and answer and answer.strip():
                value = answer
            elif blank and not may_be_empty:
                missing.append(dotted)
                continue
            else:
                continue
        elif answer is not None and (answer.strip() or may_be_empty):
            value = answer
        elif answer is None and dotted in expected.CONFIG_DEFAULTS:
            value = expected.CONFIG_DEFAULTS[dotted]
        elif answer is None and dotted in expected.IDS_SET_BY_SERVICES:
            value = ""
        elif answer is None and dotted == "branch_prefix" and isinstance(slug, str) and slug.strip():
            value = f"{slug.lower()}-"
        else:
            missing.append(dotted)
            continue
        table, _, key = dotted.rpartition(".")
        updates.append((table, key, value, current is not None))
    if malformed:
        raise SetupError(f"{', '.join(malformed)} in {CONFIG_PATH} must be text, so nothing was changed. Fix it.")
    if missing:
        raise SetupError(
            f"the answers lack {', '.join(missing)}, which {CONFIG_PATH} needs, and an empty answer doesn't count. "
            'Give each as JSON, nested like the config, such as {"kaneo": {"project_slug": "APP"}}.'
        )
    return updates


def edit_gitignore(root):
    """Return the .gitignore's new text and what changed."""
    if (root / ".gitignore").is_symlink():
        raise SetupError(
            ".gitignore is a link, so nothing was changed. Git doesn't read the rules of a linked .gitignore. "
            "Make it a regular file."
        )
    text = read_text(root / ".gitignore")
    lines, ending = split_lines(text or "")
    present = {line.strip() for line in lines}
    kept, descriptions = [], []
    for line in lines:
        target = expected.LEGACY_IGNORE_LINES.get(line.strip())
        if target is None:
            kept.append(line)
        elif target in present:
            descriptions.append(f"remove {line.strip()} from .gitignore")
        else:
            kept.append(target)
            present.add(target)
            descriptions.append(f"replace {line.strip()} with {target} in .gitignore")
    for line in expected.IGNORE_LINES:
        if line not in present:
            kept.append(line)
            descriptions.append(f"add {line} to .gitignore")
    return join_lines(kept, ending), descriptions


def plan_gitignore(root):
    path = root / ".gitignore"
    new_text, descriptions = edit_gitignore(root)
    if not descriptions:
        return []
    changes = [Change(".gitignore", description) for description in descriptions]
    changes[0].apply = lambda: write_text(path, new_text)
    return changes


def plan_env_example(root):
    path = root / ENV_EXAMPLE
    if path.is_symlink():
        raise SetupError(
            f"{ENV_EXAMPLE} is a link, so nothing was changed. "
            "Setup won't read or replace it, since it may point at a file with secrets. Make it a regular file."
        )
    text = read_text(path)
    if text is None:
        content = join_lines([expected.ENV_EXAMPLE_HEADER, *(f"{key}=" for key in expected.ENV_KEYS)], "\n")
        return [Change(ENV_EXAMPLE, f"create {ENV_EXAMPLE}", lambda: write_text(path, content))]
    lines, ending = split_lines(text)
    kept, descriptions = [], []
    for line in lines:
        if key_of(line) in expected.RETIRED_ENV_KEYS:
            descriptions.append(f"remove {key_of(line)} from {ENV_EXAMPLE}")
        else:
            kept.append(line)
    present = {key_of(line) for line in kept}
    for key in expected.ENV_KEYS:
        if key not in present:
            kept.append(f"{key}=")
            descriptions.append(f"add {key} to {ENV_EXAMPLE}")
    if not descriptions:
        return []
    changes = [Change(ENV_EXAMPLE, description) for description in descriptions]
    changes[0].apply = lambda: write_text(path, join_lines(kept, ending))
    return changes


def plan_settings(root):
    """Plan the settings file's changes: the plugin's new tool names, and the allow list's entries."""
    linked = find_linked_settings(root)
    if linked is not None:
        shown = relative(root, linked)
        raise SetupError(
            f"{shown} is a link, so nothing was changed. "
            f"Setup won't read or replace {SETTINGS_FILE} through it, since it may point outside the repo. "
            "Make it a regular file or folder."
        )
    path = root / SETTINGS_FILE
    text = read_text(path)
    if text is None:
        return []
    new_text, descriptions = text, []
    if expected.OLD_PLUGIN_TOOL_PREFIX in text:
        new_text = text.replace(expected.OLD_PLUGIN_TOOL_PREFIX, expected.PLUGIN_TOOL_PREFIX)
        descriptions.append(f"replace {expected.OLD_PLUGIN_TOOL_PREFIX} with {expected.PLUGIN_TOOL_PREFIX}")
    try:
        document = json.loads(new_text)
    except json.JSONDecodeError:
        # A file that isn't valid JSON is left as it is. The text replacement can't make it valid.
        document = None
    allow = find_allow_list(document)
    if allow is not None:
        kept = [entry for entry in allow if entry not in expected.RETIRED_ALLOW_ENTRIES]
        added = [entry for entry in expected.ALLOW_ENTRIES if entry not in kept]
        descriptions += [f"remove {entry}" for entry in allow if entry in expected.RETIRED_ALLOW_ENTRIES]
        descriptions += [f"add {entry}" for entry in added]
        if kept != allow or added:
            document["permissions"]["allow"] = kept + added
            new_text = dump_like(new_text, document)
    if not descriptions:
        return []
    changes = [Change(SETTINGS_FILE, f"{description} in {SETTINGS_FILE}") for description in descriptions]
    changes[0].apply = lambda: write_text(path, new_text)
    return changes


def dump_like(text, document):
    """Return the document as JSON, indented as `text` is and ending its line as `text` does."""
    indent = next((line[: len(line) - len(line.lstrip())] for line in text.splitlines() if line[:1] in " \t"), "  ")
    return json.dumps(document, indent=indent, ensure_ascii=False) + ("\n" if text.endswith("\n") else "")


def plan_guidelines(root):
    """Plan a copy of each default guideline doc the repo lacks. A doc the repo has is never changed."""
    changes = []
    for name in expected.GUIDELINE_DOCS:
        path = root / expected.GUIDELINES_FOLDER / name
        if path.exists() or path.is_symlink():
            continue
        default = read_text(expected.DEFAULT_GUIDELINES_FOLDER / name)
        if default is None:
            raise SetupError(f"rnfab's default {name} is missing, so the install is broken. Reinstall rnfab.")
        file = relative(root, path)
        changes.append(
            Change(file, f"create {file} from rnfab's default", lambda path=path, text=default: write_text(path, text))
        )
    return changes


def check_env_ignored(root):
    """Raise unless .env is untracked, and git would ignore it and the scratch folder with the planned .gitignore."""
    if is_tracked(root, root / ".env"):
        raise SetupError(".env is tracked by git, so nothing was changed. Untrack it with git rm --cached .env.")
    new_text, _ = edit_gitignore(root)
    exclude = run_git(root, "rev-parse", "--git-path", "info/exclude").stdout.strip()
    exclude_path = root / exclude
    with tempfile.TemporaryDirectory() as folder:
        trial = Path(folder)
        if run_git(trial, "init", "--quiet").returncode != 0:
            raise SetupError("git couldn't say whether it ignores .env")
        (trial / ".gitignore").write_bytes(new_text.encode("utf-8"))
        if exclude and exclude_path.is_file():
            shutil.copyfile(exclude_path, trial / ".git/info/exclude")
        for name, probe in ((".env", ".env"), (f"{FOLDER}/local/", SCRATCH_PROBE)):
            if run_git(trial, "check-ignore", "-q", "--", probe).returncode != 0:
                raise SetupError(
                    f"git wouldn't ignore {name}, so nothing was changed. Check .gitignore for a line like !{name}."
                )


def plan_env(root):
    check_env_ignored(root)
    path = root / ".env"
    if os.path.lexists(path) or find_env_path(root).is_file():
        return []

    def apply():
        create_file_exclusively(path, join_lines([f"{key}=" for key in expected.ENV_KEYS], "\n").encode("utf-8"), 0o600)

    return [Change(".env", "create .env with empty values", apply)]
