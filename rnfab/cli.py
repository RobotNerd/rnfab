"""The `rnfab` command: one entry point that runs each subcommand's module with the rest of the arguments."""

import sys

from rnfab import (
    board,
    doctor,
    guideline_review,
    kaneo,
    notify,
    preflight,
    reference_check,
    setup,
    status,
    stop_notify,
    svg_theme,
    validate,
)

# Each module's `main` takes the arguments after the subcommand name, and returns the exit code.
COMMANDS = {
    "board": (board.main, "print the open Kaneo tasks, one line each"),
    "doctor": (doctor.main, "check a repo against what a configured repo looks like, and change nothing"),
    "guidelines": (
        guideline_review.main,
        "compare the repo's guideline docs with the defaults: guidelines list, guidelines record",
    ),
    "kaneo": (
        kaneo.main,
        "read and change Kaneo tasks by key: get, set-status, comment, label, relate, create, and more",
    ),
    "notify": (notify.main, "send an ASK, DONE, or STOP notification"),
    "preflight": (preflight.main, "check that a batch can run unattended, before any branch exists"),
    "reference-check": (lambda argv: reference_check.main(), "fail when a committed file cites a tracker item"),
    "setup": (setup.main, "create or update a repo's files and services: setup files, setup services"),
    "status": (lambda argv: status.main(), "print the in-progress and in-review tasks, as the session start hook does"),
    "stop-notify": (stop_notify.main, "run the stop hook: notify with the state a turn ended in"),
    "svg-theme": (svg_theme.main, "make an exported diagram SVG follow light and dark mode"),
    "validate": (validate.main, "check task drafts against the task format"),
}
USAGE = "usage: rnfab <command> [arguments]"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        width = max(map(len, COMMANDS))
        lines = [f"  {name.ljust(width)}  {summary}" for name, (_, summary) in COMMANDS.items()]
        print(
            "\n".join([USAGE, "", "commands:", *lines, "", "Run `rnfab <command> --help` for a command's arguments."])
        )
        return 0 if argv else 2
    if argv[0] not in COMMANDS:
        print(f"{USAGE}\nerror: unknown command {argv[0]!r}; commands: {', '.join(COMMANDS)}", file=sys.stderr)
        return 2
    return COMMANDS[argv[0]][0](argv[1:])
