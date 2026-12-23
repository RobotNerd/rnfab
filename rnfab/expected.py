"""What a configured repo looks like: its config keys, retired settings, ignore lines, .env key names, and the
Kaneo columns and labels and the Outline folder it needs.

`rnfab doctor` compares a repo with this. Each key listed here is read by code or by a skill.
"""

from pathlib import Path

AGENTS_FILE = "AGENTS.md"
CLAUDE_FILE = "CLAUDE.md"
CLAUDE_IMPORT_LINE = "@AGENTS.md"

ENV_KEYS = (
    "DISCORD_WEBHOOK_URL",
    "KANEO_API_KEY",
    "OUTLINE_API_KEY",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
)

# Keys that were removed from .env.example, because nothing reads them. Doctor reports one still in .env.
RETIRED_ENV_KEYS = ("KIMAI_API_TOKEN",)
ENV_EXAMPLE_HEADER = "# Copy to .env and fill in. .env is gitignored, and only scripts read it."

# The .env values that are secrets, which are hidden in any output. The chat id isn't one.
SECRET_ENV_KEYS = ("KANEO_API_KEY", "OUTLINE_API_KEY", "TELEGRAM_BOT_TOKEN")
# The .env values that are URLs with a secret in them.
SECRET_URL_ENV_KEYS = ("DISCORD_WEBHOOK_URL",)

# Where rnfab installs from, and the branch every install follows.
REPO_URL = "https://github.com/RobotNerd/rnfab"
MAIN_BRANCH = "main"
PLUGIN_ID = "rnfab@rnfab"
# Diagrams run `npx`, which needs this Node version or later.
MIN_NODE_MAJOR = 20

# The plugin's required options, each with the config key that holds the same URL.
PLUGIN_OPTIONS = {"kaneo_url": "kaneo.url", "outline_url": "outline.url"}

# The MCP servers Codex and OpenCode need, each with the config key for its base URL and its path.
MCP_SERVERS = {"kaneo": ("kaneo.url", "/api/mcp"), "outline": ("outline.url", "/mcp")}

# The skills the plugin ships, which are the folders in skills/. A skills link has to lead to all of them.
SHIPPED_SKILLS = ("draw", "groom", "plan", "setup", "work")

# Where each runtime reads skills from, and the clone the link points into, all under the home folder.
CODEX_SKILLS_LINK = ".agents/skills/rnfab"
OPENCODE_SKILLS_LINK = ".config/opencode/skills/rnfab"
SKILLS_CLONE = ".local/share/rnfab"

# Where a repo keeps its guideline docs, and the defaults `rnfab setup files` copies in for the ones it lacks.
GUIDELINES_FOLDER = "docs/guidelines"
DEFAULT_GUIDELINES_FOLDER = Path(__file__).parent / "guidelines"
GUIDELINE_DOCS = ("commit-conventions.md", "documentation-style.md", "review-policy.md", "task-style.md", "testing.md")
# The sections the skills depend on, by doc. Each is a `## ` heading.
REQUIRED_GUIDELINE_SECTIONS = {"review-policy.md": ("Severity",), "task-style.md": ("Risk tiers", "Special tasks")}

# Lines .gitignore needs, so secrets and local state are never committed.
IGNORE_LINES = (".env", ".rnfab/local/")

# The ignore line each older one became.
LEGACY_IGNORE_LINES = {".sdlc/local/": ".rnfab/local/"}

# The plugin's old and current name in the MCP tool names that .claude/settings.json allows.
OLD_PLUGIN_TOOL_PREFIX = "mcp__plugin_sdlc-llm_"
PLUGIN_TOOL_PREFIX = "mcp__plugin_rnfab_"

# The repo's Claude Code settings file. When its allow list exists, it holds the commands the skills run.
SETTINGS_FILE = ".claude/settings.json"
ALLOW_ENTRIES = ("Bash(rnfab kaneo *)", "Bash(rnfab notify *)", "Bash(rnfab preflight *)")
# Entries for commands that no longer exist.
RETIRED_ALLOW_ENTRIES = ("Bash(python3 */lib/notify.py *)", "Bash(rnfab digest *)", "Bash(rnfab next-batch)")

# The branch `rnfab setup` works on, which it may run on again with uncommitted changes.
SETUP_BRANCH = "rnfab-setup"

# Keys that must be set. The three check commands may be "": an empty one means the repo has no such check.
REQUIRED_KEYS = (
    "branch_prefix",
    "config_version",
    "format_command",
    "kaneo.project_id",
    "kaneo.project_slug",
    "kaneo.url",
    "kaneo.workspace_id",
    "lint_command",
    "outline.collection_id",
    "outline.url",
    "remote",
    "test_command",
    "throwaway_test_dir",
)
EMPTY_ALLOWED_KEYS = ("format_command", "lint_command", "test_command")
# What a missing key gets when the answers don't give it. The branch prefix comes from the project slug instead.
CONFIG_DEFAULTS = {
    "config_version": 1,
    "remote": "origin",
    "throwaway_test_dir": ".rnfab/local/throwaway-tests",
}
# Ids that a new repo doesn't have yet. They stay empty until `rnfab setup services` makes them.
IDS_SET_BY_SERVICES = ("kaneo.project_id", "kaneo.workspace_id", "outline.collection_id")

# Every key something reads, as a tree. A table's value lists its keys, and a key read as a whole is None.
# An array of tables, such as notify.channels, lists the keys of each of its tables.
KNOWN_SETTINGS = {
    "branch_prefix": None,
    "config_version": None,
    "format_command": None,
    "kaneo": {"project_id": None, "project_slug": None, "url": None, "workspace_id": None},
    "lint_command": None,
    "notify": {
        "channels": {"api_url": None, "role": None, "type": None},
        "emoji": None,
        "enabled": None,
        "stop_hook": None,
    },
    "open_pr_cap": None,
    "outline": {"collection_id": None, "url": None},
    "quality_gate_attempts": None,
    "reference_check": {"allow": None},
    "remote": None,
    "test_command": None,
    "throwaway_test_dir": None,
}

# Settings that were removed, each with how to fix it. A repo still setting one has a problem, not a warning.
RETIRED_SETTINGS = {
    "notify.channels.chat_id": "Move the value to TELEGRAM_CHAT_ID in .env, then delete the key.",
    "tick_interval_minutes": "Delete the key. Scheduled runs were removed.",
    "time_tracking": "Delete the [time_tracking] section. Time tracking was removed.",
    "worker_timeout_minutes": "Delete the key. Nothing reads it.",
}

# Retired settings whose value has to move to .env first. Setup stops until the developer has moved it.
RETIRED_SETTINGS_TO_MOVE = ("notify.channels.chat_id",)

# The Kaneo columns a project needs, in this order. `planned` and `archived` are built-in statuses, not columns.
KANEO_COLUMNS = ("to-do", "in-progress", "in-review", "done")
KANEO_FINAL_COLUMN = "done"

# The labels the workspace needs.
KANEO_LABELS = (
    "bug",
    "chore",
    "deferred",
    "docs",
    "epic",
    "feature",
    "follow-up",
    "manual",
    "needs-refinement",
    "refactor",
    "tier-l",
    "tier-m",
    "tier-s",
    "validation",
    "wont-do",
)

# The folder, at the top of the Outline collection, that holds specs and questions docs.
OUTLINE_SPEC_FOLDER = "spec"
