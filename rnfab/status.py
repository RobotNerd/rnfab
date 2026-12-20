"""SessionStart hook: put the in-progress and in-review tasks in the session's context.

Claude Code adds this hook's stdout to the context. When doctor's file checks find problems, a last
line says how many, so the developer learns of them without running anything. The plugin's hooks run
in every project it's enabled in, so a project without .rnfab/config.toml is skipped silently.
The hook never blocks the session: it always exits 0.
"""

import contextlib
import io
import json
import sys

from rnfab import board
from rnfab.config import CONFIG_PATH, LEGACY_CONFIG_PATH, ConfigError, find_repo_root, load_config
from rnfab.doctor_checks import files

HEADING = "Kaneo tasks in progress or needing review (key, status, title, labels, blockers, id):"
STATUSES = "in-progress,in-review"


def main(api=None):
    try:
        repo_root = find_repo_root(hook_input().get("cwd"))
    except (ConfigError, ValueError):
        return 0
    try:
        load_config(repo_root)
    except ConfigError:
        # A config that can't be loaded is a file problem the developer needs to hear about, but with
        # no usable config there's no board to read. A repo with no config at all stays silent.
        if (repo_root / CONFIG_PATH).is_file() or (repo_root / LEGACY_CONFIG_PATH).is_file():
            print(files_line(repo_root), end="")
        return 0

    output, errors = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            exit_code = board.main(["--status", STATUSES], start=repo_root, api=api)
    except Exception as error:  # noqa: BLE001 - a failing hook must never block the session from starting
        exit_code = 1
        errors.write(f"{type(error).__name__}: {error}")
    if exit_code != 0:
        print(f"rnfab couldn't read the Kaneo board at session start: {errors.getvalue().strip()}")
    elif output.getvalue():
        print(f"{HEADING}\n{output.getvalue().rstrip()}")
    else:
        print("No Kaneo tasks are in progress or needing review.")
    print(files_line(repo_root), end="")
    return 0


def files_line(repo_root):
    """Return the line that counts the file problems, or "" when there are none or the check fails."""
    try:
        count = len(files.check_files(repo_root).problems)
    except Exception:  # noqa: BLE001 - a failing check must never block the session from starting
        return ""
    if not count:
        return ""
    noun = "problem" if count == 1 else "problems"
    return f"rnfab found {count} {noun} in this repo's files. Run `rnfab doctor` to see them.\n"


def hook_input():
    """Return the hook's JSON from stdin, or no input when run by hand with nothing piped in."""
    if sys.stdin.isatty():
        return {}
    text = sys.stdin.read()
    return json.loads(text) if text.strip() else {}
