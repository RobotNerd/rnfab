"""The role recipes in skills/work/roles.md."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROLES = (ROOT / "skills" / "work" / "roles.md").read_text()


def recipe_rows():
    section = ROLES.split("### Recipes")[1].split("###")[0]
    rows = [line for line in section.splitlines() if line.startswith("|")]
    return [[cell.strip() for cell in row.strip("|").split("|")] for row in rows[2:]]


def test_recipes_are_the_two_rows_of_three_roles():
    assert recipe_rows() == [
        ["Claude Opus", "Claude Sonnet", "Codex Astra"],
        ["Codex Astra", "Codex Sol", "Claude Opus"],
    ]


def test_recipes_name_families_not_versions():
    for row in recipe_rows():
        for cell in row:
            assert not re.search(r"\d", cell), f"{cell!r} names a version"


def test_skill_stays_under_the_line_limit_with_roles_in_roles_md():
    skill = (ROOT / "skills" / "work" / "SKILL.md").read_text()
    assert len(skill.splitlines()) < 60
    assert "orchestrator" in skill
