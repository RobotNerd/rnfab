"""Check a repo against what a configured repo looks like.

Each check group is a module in rnfab/doctor_checks/, and has a flag named for it. With no flag,
every group runs. Prints {"ok", "problems", "warnings"} as JSON on stdout, and each finding as a
line on stderr. Exits 1 when there is a problem. A warning alone exits 0. Changes nothing.
"""

import argparse
import importlib
import json
import pkgutil
import sys

from rnfab import doctor_checks
from rnfab.config import ConfigError, find_repo_root
from rnfab.doctor_checks import Findings
from rnfab.redact import Redactor


def main(argv=None, start=None):
    groups = find_groups()
    arguments = parse_arguments(argv, groups)
    try:
        repo_root = find_repo_root(start)
    except ConfigError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    selected = [group for group in groups if getattr(arguments, group.NAME) or not any_selected(arguments, groups)]
    findings = Findings()
    for group in selected:
        try:
            findings.extend(group.check(repo_root))
        except Exception as error:  # noqa: BLE001 - one group's bug must not stop the others or lose the report
            # The message is left out, because it might hold a secret.
            findings.problem(
                f"{group.NAME}-crashed",
                f"the {group.NAME} checks stopped on an unexpected {type(error).__name__}",
                f"This is a bug in rnfab. Run `rnfab doctor --{group.NAME}` to see if it repeats, and report it.",
            )
    redact = Redactor.for_repo(repo_root)
    problems, warnings = redact_all(findings.problems, redact), redact_all(findings.warnings, redact)
    report = {"ok": not problems, "problems": problems, "warnings": warnings}
    print(json.dumps(report, indent=2))
    for kind, items in (("error", problems), ("warning", warnings)):
        for item in items:
            print(f"{kind}: {item['check']}: {item['detail']} {item['fix']}", file=sys.stderr)
    return 0 if report["ok"] else 1


def redact_all(items, redact):
    """Hide secrets in every finding, since a service's answer can end up in a detail or a fix."""
    # The check's name is structure, so it is left as it is.
    return [{**item, "detail": redact(item["detail"]), "fix": redact(item["fix"])} for item in items]


def find_groups():
    names = [module.name for module in pkgutil.iter_modules(doctor_checks.__path__)]
    modules = [importlib.import_module(f"{doctor_checks.__name__}.{name}") for name in names]
    return sorted(modules, key=lambda module: module.NAME)


def parse_arguments(argv, groups):
    parser = argparse.ArgumentParser(prog="rnfab doctor", description=__doc__.splitlines()[0])
    for group in groups:
        parser.add_argument(f"--{group.NAME}", action="store_true", help=group.SUMMARY)
    return parser.parse_args(argv)


def any_selected(arguments, groups):
    return any(getattr(arguments, group.NAME) for group in groups)
