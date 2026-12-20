"""The check groups `rnfab doctor` runs.

Each module in this package is one group. It defines NAME (the group's flag, such as `files` for
`--files`), SUMMARY (the flag's help), and check(repo_root), which returns Findings. Doctor finds the
modules by itself, so a new group is one new file and no edit elsewhere.
"""

from dataclasses import dataclass, field


@dataclass
class Findings:
    problems: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    def problem(self, check, detail, fix):
        self.problems.append(finding(check, detail, fix))

    def warning(self, check, detail, fix):
        self.warnings.append(finding(check, detail, fix))

    def extend(self, other):
        self.problems.extend(other.problems)
        self.warnings.extend(other.warnings)


def finding(check, detail, fix):
    return {"check": check, "detail": detail, "fix": fix}
