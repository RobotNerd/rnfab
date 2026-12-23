"""Edit a TOML file by its lines, so every other line and comment stays as it was.

The standard library reads TOML but can't write it. Each edit works on a list of lines, and `verify` parses
the result and compares it with what the edit should have produced.
"""

import json
import re
import tomllib
from collections import Counter

HEADER_PATTERN = re.compile(r"^\s*(\[\[?)\s*([^\[\]]+?)\s*\]\]?\s*(#.*)?$")
KEY_PATTERN = re.compile(r"""^\s*([A-Za-z0-9_-]+|"[^"]*"|'[^']*')\s*=""")
STRING_VALUE_PATTERN = re.compile(r"""^(\s*[^=]+=\s*)("(?:[^"\\]|\\.)*"|'[^']*')""")


class ConfigEditError(Exception):
    pass


def parse(text, name):
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigEditError(f"{name} isn't valid TOML: {error}") from None


class Line(str):
    """A line without its terminator, which also records the terminator it had, or None when it had none."""

    ending = None

    def __new__(cls, text, ending=None):
        line = super().__new__(cls, text)
        line.ending = ending
        return line


class LineEnding(str):
    """The terminator new lines get, which also records whether the text it came from ended with one."""

    final_newline = True

    def __new__(cls, newline, final_newline=True):
        ending = super().__new__(cls, newline)
        ending.final_newline = final_newline
        return ending


def split_lines(text):
    """Return the lines and the terminator new lines get, which `join_lines` puts back with each line's own.

    Every line keeps its own terminator. The most common one, or the first when they tie, is for new lines.
    """
    if not text:
        return [], LineEnding("\n")
    parts = re.split(r"(\r?\n)", text)
    contents, terminators = parts[0::2], parts[1::2]
    final_newline = text.endswith("\n")
    if final_newline:
        contents.pop()
    lines = [
        Line(content, terminators[index] if index < len(terminators) else None)
        for index, content in enumerate(contents)
    ]
    dominant = Counter(terminators).most_common(1)[0][0] if terminators else "\n"
    return lines, LineEnding(dominant, final_newline)


def join_lines(lines, ending):
    final_newline = getattr(ending, "final_newline", True)
    pieces = []
    for index, line in enumerate(lines):
        terminator = getattr(line, "ending", None) or ending
        if index == len(lines) - 1 and not final_newline:
            terminator = ""
        pieces.append(f"{line}{terminator}")
    return "".join(pieces)


def keep_ending(line, text):
    """Return `text` as a line that ends the way `line` did."""
    return Line(text, getattr(line, "ending", None))


def header_name(line):
    """Return (dotted name, is an array of tables) for a table header line, or None for any other line."""
    match = HEADER_PATTERN.match(line)
    if not match:
        return None
    parts = [part.strip().strip("\"'") for part in match.group(2).split(".")]
    return ".".join(parts), match.group(1) == "[["


def header_indexes(lines):
    return [index for index, line in enumerate(lines) if header_name(line)]


def is_comment(line):
    return line.strip().startswith("#")


def body_range(lines, header_index):
    """Return the (start, end) of the lines under a header, or of the top of the file for None."""
    headers = header_indexes(lines)
    start = 0 if header_index is None else header_index + 1
    following = [index for index in headers if index >= start]
    return start, following[0] if following else len(lines)


def find_table(lines, name):
    for index in header_indexes(lines):
        if header_name(lines[index]) == (name, False):
            return index
    return None


def insertion_point(lines, start, end):
    """Return where a new key goes: after the section's last line, before the comment that heads the next table."""
    point = end
    if end < len(lines):
        while point > start and is_comment(lines[point - 1]):
            point -= 1
    while point > start and not lines[point - 1].strip():
        point -= 1
    return point


def toml_string(value):
    """Return the text as a TOML basic string. JSON's escapes are TOML's, except that TOML also needs DEL escaped."""
    if any("\ud800" <= character <= "\udfff" for character in value):
        raise ConfigEditError("a value has a character that TOML can't hold, so it wasn't written")
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def format_value(value):
    return str(value) if isinstance(value, int) else toml_string(value)


def add_keys(lines, config, additions):
    """Return the lines with each (table, key, value) added to its table, which is "" for the top of the file.

    A key goes inside its own table, whatever order the tables are in. A table the file lacks is added at the end.
    """
    lines = list(lines)
    tables = sorted({table for table, _, _ in additions})
    for table in tables:
        entries = sorted((key, value) for owner, key, value in additions if owner == table)
        new_lines = [f"{key} = {format_value(value)}" for key, value in entries]
        if not table:
            point = insertion_point(lines, *body_range(lines, None))
            lines[point:point] = new_lines
            continue
        header_index = find_table(lines, table)
        if header_index is not None:
            point = insertion_point(lines, *body_range(lines, header_index))
            lines[point:point] = new_lines
        elif table in config:
            raise ConfigEditError(f"can't add keys to {table}, which isn't written as a [{table}] table")
        else:
            while lines and not lines[-1].strip():
                lines.pop()
            lines.extend(([""] if lines else []) + [f"[{table}]", *new_lines])
    return lines


def set_string_values(lines, config, updates):
    """Return the lines with each (table, key, value) set. A key the file has changes in place, and any other is added.

    `table` is "" for the top of the file. A key's comment and the lines around it stay.
    """
    additions = []
    for table, key, value in updates:
        owner = config.get(table) if table else config
        if not isinstance(owner, dict) or key not in owner:
            additions.append((table, key, value))
            continue
        header_index = find_table(lines, table) if table else None
        if table and header_index is None:
            raise ConfigEditError(f"can't change {key} in {table}, which isn't written as a [{table}] table")
        start, end = body_range(lines, header_index)
        for index in range(start, end):
            match = KEY_PATTERN.match(lines[index])
            if match and match.group(1).strip("\"'") == key:
                changed = replace_string_value(lines[index], key, value)
                lines = [*lines[:index], keep_ending(lines[index], changed), *lines[index + 1 :]]
                break
        else:
            raise ConfigEditError(f"can't find {key} to update it")
    return add_keys(lines, config, additions) if additions else list(lines)


def replace_string_value(line, key, value):
    text = toml_string(value)
    changed = STRING_VALUE_PATTERN.sub(lambda match: match.group(1) + text, line, count=1)
    if changed == line and text not in line:
        raise ConfigEditError(f"can't change {key}, whose value isn't written as text")
    return changed


def replace_leading_path(lines, key, old, new):
    """Return the lines with the leading path component `old` of a top-level key's string value changed to `new`.

    Only the first component changes: `old/x` becomes `new/x`, `./old/x` becomes `./new/x`, and `my.old/x` stays.
    A comment stays.
    """
    start, end = body_range(lines, None)
    for index in range(start, end):
        match = KEY_PATTERN.match(lines[index])
        if match and match.group(1).strip("\"'") == key:

            def move(value):
                quote, inner = value.group(2)[0], value.group(2)[1:-1]
                prefix = "./" if inner.startswith("./") else ""
                rest = inner[len(prefix) :]
                if rest != old and not rest.startswith(f"{old}/"):
                    raise ConfigEditError(f"can't change {key}, whose value doesn't start with {old}")
                return f"{value.group(1)}{quote}{prefix}{new}{rest[len(old) :]}{quote}"

            changed = STRING_VALUE_PATTERN.sub(move, lines[index], count=1)
            if changed == lines[index]:
                raise ConfigEditError(f"can't change {key}, whose value isn't written as text")
            return [*lines[:index], keep_ending(lines[index], changed), *lines[index + 1 :]]
    raise ConfigEditError(f"can't find {key} to update it")


def attached_comment_start(lines, index):
    """Return the index of the first comment line directly above a line, or the line's own index."""
    while index > 0 and is_comment(lines[index - 1]):
        index -= 1
    return index


def owned_comment_start(lines, index):
    """Return where the comment that belongs to a line starts. A comment block at the top of the file is a header."""
    first = attached_comment_start(lines, index)
    return index if first == 0 else first


def remove_top_level_key(lines, key):
    """Return the lines without a top-level key and the comment directly above it, or None if it isn't there.

    A comment at the top of the file stays, since it is more likely a header than the key's own comment.
    """
    start, end = body_range(lines, None)
    for index in range(start, end):
        match = KEY_PATTERN.match(lines[index])
        if match and match.group(1).strip("\"'") == key:
            first = owned_comment_start(lines, index)
            return lines[:first] + lines[index + 1 :]
    return None


def remove_table(lines, name):
    """Return the lines without a table, its sub-tables, and the comment directly above each, or None."""
    headers = header_indexes(lines)
    bounds = [*headers, len(lines)]
    dropped = set()
    for number, index in enumerate(headers):
        section = header_name(lines[index])[0]
        if section != name and not section.startswith(f"{name}."):
            continue
        end = bounds[number + 1]
        # A comment directly above the next header belongs to that table.
        end = max(index + 1, attached_comment_start(lines, end)) if end < len(lines) else end
        dropped.update(range(owned_comment_start(lines, index), end))
    if not dropped:
        return None
    result = [line for index, line in enumerate(lines) if index not in dropped]
    while result and not result[-1].strip():
        result.pop()
    return result


def verify(text, expected, name):
    """Raise unless the text parses to the expected config."""
    if parse(text, name) != expected:
        raise ConfigEditError(f"the edit would change {name} in a way setup didn't intend, so it wasn't made")
