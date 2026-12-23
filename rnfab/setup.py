"""`rnfab setup`: bring a repo to what a configured repo looks like. Each job is one subcommand."""

import sys

from rnfab import setup_files, setup_services

# Each module's `main` takes the arguments after the subcommand name, and returns the exit code.
SUBCOMMANDS = {
    "files": (setup_files.main, "create or update the repo's config, ignore lines, .env.example, and .env"),
    "services": (setup_services.main, "create the missing Kaneo project, columns, and labels, and Outline collection"),
}
USAGE = "usage: rnfab setup <subcommand> [arguments]"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        width = max(map(len, SUBCOMMANDS))
        lines = [f"  {name.ljust(width)}  {summary}" for name, (_, summary) in SUBCOMMANDS.items()]
        print("\n".join([USAGE, "", "subcommands:", *lines, "", "Run `rnfab setup <subcommand> --help` for details."]))
        return 0 if argv else 2
    if argv[0] not in SUBCOMMANDS:
        print(f"{USAGE}\nerror: unknown subcommand {argv[0]!r}; subcommands: {', '.join(SUBCOMMANDS)}", file=sys.stderr)
        return 2
    return SUBCOMMANDS[argv[0]][0](argv[1:])
