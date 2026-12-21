"""`rnfab guidelines`: compare a repo's guideline docs with the shipped defaults, section by section.

`list` prints the sections that are missing or different, and that no decision covers. `record` saves
a decision about one, with a hash of the default's text, so the section comes back only when its
default changes. Changes no doc: the `setup` skill edits them.
"""

import argparse
import hashlib
import json
import os
import sys

from rnfab import expected
from rnfab.config import ConfigError, find_repo_root
from rnfab.validate import split_sections

DECISIONS_PATH = ".rnfab/guidelines.json"
DECISIONS = ("take", "merge", "keep")
MISSING = "missing"
DIFFERENT = "different"


class ReviewError(Exception):
    pass


def main(argv=None, start=None):
    arguments = parse_arguments(argv)
    try:
        root = find_repo_root(start)
        if arguments.action == "list":
            report = {"sections": unreviewed_sections(root)}
        else:
            report = record_decision(root, arguments.doc, arguments.section, arguments.decision)
    except (ConfigError, ReviewError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"error: {error.strerror or type(error).__name__}: {error.filename or ''}".rstrip(": "), file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


def parse_arguments(argv):
    parser = argparse.ArgumentParser(prog="rnfab guidelines", description=__doc__.splitlines()[0])
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="print the unreviewed sections that are missing or different, as JSON")
    record = actions.add_parser("record", help="save a decision about one section")
    record.add_argument("doc", help="the doc's file name, such as review-policy.md")
    record.add_argument("section", help="the section's heading, such as Severity")
    record.add_argument("decision", choices=DECISIONS, help="take the default, merge the two, or keep the repo's text")
    return parser.parse_args(argv)


def section_hash(text):
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def read_text(path):
    """Return the file's text, or None when it doesn't exist."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        raise ReviewError(f"{path} can't be read: {getattr(error, 'strerror', None) or type(error).__name__}") from None


def default_sections(name):
    """Return the default doc's sections, in order, without the ones derived from the headings."""
    text = read_text(expected.DEFAULT_GUIDELINES_FOLDER / name)
    if text is None:
        raise ReviewError(f"rnfab's default {name} is missing from its package")
    return {
        section: body
        for section, body in split_sections(text).items()
        if section not in expected.DERIVED_GUIDELINE_SECTIONS
    }


def load_decisions(root):
    """Return the saved decisions as {doc: {section: {"decision", "default_hash"}}}."""
    text = read_text(root / DECISIONS_PATH)
    if text is None:
        return {}
    try:
        decisions = json.loads(text)
    except json.JSONDecodeError as error:
        raise ReviewError(f"{DECISIONS_PATH} isn't valid JSON: {error}") from None
    valid = isinstance(decisions, dict) and all(
        isinstance(sections, dict)
        and all(isinstance(entry, dict) and isinstance(entry.get("default_hash"), str) for entry in sections.values())
        for sections in decisions.values()
    )
    if not valid:
        raise ReviewError(f"{DECISIONS_PATH} isn't in the format `rnfab guidelines record` writes")
    return decisions


def unreviewed_sections(root):
    """Return each section that is missing or different, and that no decision for its current default covers."""
    decisions = load_decisions(root)
    entries = []
    for name in expected.GUIDELINE_DOCS:
        own_text = read_text(root / expected.GUIDELINES_FOLDER / name)
        own = split_sections(own_text) if own_text is not None else {}
        for section, default in default_sections(name).items():
            required = section in expected.REQUIRED_GUIDELINE_SECTIONS.get(name, ())
            state = MISSING if section not in own else DIFFERENT if own[section].strip() != default.strip() else None
            decision = decisions.get(name, {}).get(section)
            if state is None or (decision and decision["default_hash"] == section_hash(default)):
                continue
            entries.append(
                {
                    "doc": name,
                    "section": section,
                    "state": state,
                    "required": required,
                    "default": default.strip(),
                    "repo": own[section].strip() if state == DIFFERENT else None,
                }
            )
    # sorted() is stable, so the rest stays in doc and section order.
    return sorted(entries, key=lambda entry: not (entry["state"] == MISSING and entry["required"]))


def record_decision(root, doc, section, decision):
    name = doc if doc.endswith(".md") else f"{doc}.md"
    if name not in expected.GUIDELINE_DOCS:
        raise ReviewError(f"{doc!r} isn't one of the default docs: {', '.join(expected.GUIDELINE_DOCS)}")
    defaults = default_sections(name)
    if section not in defaults:
        raise ReviewError(f"{name} has no default section {section!r}; its sections are {', '.join(defaults)}")
    if decision == "keep" and section in expected.REQUIRED_GUIDELINE_SECTIONS.get(name, ()):
        own_text = read_text(root / expected.GUIDELINES_FOLDER / name)
        if own_text is None or section not in split_sections(own_text):
            raise ReviewError(
                f"{section!r} is missing from {expected.GUIDELINES_FOLDER}/{name}, and the skills need it, "
                "so `keep` isn't allowed. Take or merge the default."
            )
    decisions = load_decisions(root)
    decisions.setdefault(name, {})[section] = {"decision": decision, "default_hash": section_hash(defaults[section])}
    write_decisions(root / DECISIONS_PATH, decisions)
    return {"doc": name, "section": section, "decision": decision}


def write_decisions(path, decisions):
    """Write the file whole: to a new file first, then over the old one, so a failure leaves the old content."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.rnfab-tmp")
    ordered = {name: dict(sorted(sections.items())) for name, sections in sorted(decisions.items())}
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write((json.dumps(ordered, indent=2) + "\n").encode("utf-8"))
    temporary.replace(path)
