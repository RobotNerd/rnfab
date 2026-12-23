"""The repo is a valid Claude Code plugin, and is its own marketplace."""

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parent.parent
USER_CONFIG_REF = re.compile(r"\$\{user_config\.([A-Za-z_][A-Za-z0-9_]*)\}")


def load_json(relative_path):
    return json.loads((ROOT / relative_path).read_text())


def test_manifest_names_the_plugin_and_asks_for_the_server_urls():
    manifest = load_json(".claude-plugin/plugin.json")

    assert manifest["name"] == "rnfab"
    assert set(manifest["userConfig"]) == {"kaneo_url", "outline_url"}
    for option in manifest["userConfig"].values():
        assert {"type", "title", "description"} <= set(option)
        assert option["required"] is True
        assert re.search(r"https?://\S+[^/\s,.]", option["description"])


def test_every_component_path_in_the_manifest_exists_inside_the_plugin():
    manifest = load_json(".claude-plugin/plugin.json")

    for key in ("mcpServers", "hooks", "skills", "commands", "agents"):
        paths = manifest.get(key, [])
        for path in [paths] if isinstance(paths, str) else paths:
            assert path.startswith("./"), f"{key} path {path!r} must start with ./"
            resolved = (ROOT / path).resolve()
            assert resolved.is_relative_to(ROOT), f"{key} path {path!r} escapes the plugin"
            assert resolved.exists(), f"{key} path {path!r} doesn't exist"


def test_mcp_servers_use_only_declared_user_config_values():
    declared = set(load_json(".claude-plugin/plugin.json")["userConfig"])
    servers = load_json("mcp.json")["mcpServers"]

    assert set(servers) == {"kaneo", "outline"}
    for name, server in servers.items():
        assert server["type"] == "http"
        referenced = set(USER_CONFIG_REF.findall(server["url"]))
        assert referenced, f"{name} URL doesn't come from userConfig"
        assert referenced <= declared, f"{name} URL references undeclared {referenced - declared}"


def test_marketplace_lists_the_plugin_at_the_repo_root():
    marketplace = load_json(".claude-plugin/marketplace.json")

    entries = {entry["name"]: entry for entry in marketplace["plugins"]}
    assert entries["rnfab"]["source"] == "./"
    assert (ROOT / ".claude-plugin/plugin.json").exists()


def test_plugin_manifest_points_at_the_github_repo_the_install_steps_use():
    repository = load_json(".claude-plugin/plugin.json")["repository"]
    assert repository == "https://github.com/RobotNerd/rnfab"


def test_no_version_pins_the_installed_plugin():
    # A version in either place keeps an install on its cached copy until the string
    # changes. Without one, Claude Code versions the install by commit SHA, so every
    # merge to main reaches it.
    assert "version" not in load_json(".claude-plugin/plugin.json")
    for entry in load_json(".claude-plugin/marketplace.json")["plugins"]:
        assert "version" not in entry


def test_standard_directories_and_hooks_file_exist():
    for directory in ("skills", "rnfab/backends", "tests"):
        assert (ROOT / directory).is_dir(), f"{directory}/ is missing"
    assert "hooks" in load_json("hooks/hooks.json")


def test_hooks_run_only_session_start_and_the_stop_notification():
    hooks = load_json("hooks/hooks.json")["hooks"]

    assert set(hooks) == {"SessionStart", "Stop", "StopFailure"}
    for event in ("Stop", "StopFailure"):
        commands = [hook["command"] for group in hooks[event] for hook in group["hooks"]]
        assert len(commands) == 1
        assert commands[0] == "rnfab stop-notify"


def test_no_project_mcp_file_at_the_root():
    # A root .mcp.json would also load as this repo's own project MCP config, where
    # ${user_config.*} never resolves. The plugin's servers live in mcp.json instead.
    assert not (ROOT / ".mcp.json").exists()


def test_skills_use_only_declared_user_config_values():
    declared = set(load_json(".claude-plugin/plugin.json")["userConfig"])

    for skill in (ROOT / "skills").glob("*/SKILL.md"):
        referenced = set(USER_CONFIG_REF.findall(skill.read_text()))
        assert referenced <= declared, f"{skill.parent.name} references undeclared {referenced - declared}"


def pinned_model(name, text):
    """Return a problem naming the skill when its frontmatter has a model key."""
    frontmatter = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL).group(1)
    if re.search(r"^model:", frontmatter, re.MULTILINE):
        return f"skill {name} pins a model"
    return None


@pytest.mark.parametrize("name", ("draw", "groom", "plan", "setup", "work"))
def test_skill_is_short_with_valid_frontmatter(name):
    text = (ROOT / f"skills/{name}/SKILL.md").read_text()
    match = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, "SKILL.md has no frontmatter"
    fields = dict(line.split(": ", 1) for line in match.group(1).splitlines())

    assert fields["name"] == name
    assert 0 < len(fields["description"]) <= 1024
    assert len(text.splitlines()) < 60
    assert not pinned_model(name, text)


def test_only_the_v3_skills_exist():
    assert sorted(path.name for path in (ROOT / "skills").iterdir() if path.is_dir()) == [
        "draw",
        "groom",
        "plan",
        "setup",
        "work",
    ]


def test_a_skill_that_pins_a_model_fails_the_layout_check(tmp_path):
    copy = tmp_path / "work.md"
    copy.write_text((ROOT / "skills/work/SKILL.md").read_text().replace("\n---\n", "\nmodel: opus\n---\n", 1))

    assert "work" in pinned_model("work", copy.read_text())


def test_every_capability_has_an_entry_for_each_runtime():
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in (ROOT / "skills/capabilities.md").read_text().splitlines()
        if line.startswith("| ") and not line.startswith("| Capability")
    ]

    assert len(rows) >= 5
    for row in rows:
        assert len(row) == 5 and all(row), f"capability row {row} has an empty cell"


def test_claude_md_only_imports_agents_md():
    assert (ROOT / "CLAUDE.md").read_text().strip() == "@AGENTS.md"
    assert "## Rules" in (ROOT / "AGENTS.md").read_text()


def test_the_commands_the_migration_guide_tells_the_developer_to_run_exist():
    guide = (ROOT / "docs/migrate-from-sdlc-llm.md").read_text()
    spans = re.findall(r"`rnfab ((?:setup|doctor)[^`]*)`", guide)

    assert spans
    for span in spans:
        words = [word for word in span.split() if re.fullmatch(r"[a-z]+", word)]
        flags = [word for word in span.split() if word.startswith("--")]
        result = subprocess.run(
            [sys.executable, "-m", "rnfab", *words, "--help"], capture_output=True, check=False, text=True
        )

        assert result.returncode == 0, f"`rnfab {span}` doesn't exist"
        for flag in flags:
            assert flag in result.stdout, f"`rnfab {span}` has no {flag}"
    assert (ROOT / "skills/setup/SKILL.md").is_file()


def test_help_lists_the_subcommands():
    result = subprocess.run([sys.executable, "-m", "rnfab", "--help"], capture_output=True, check=False, text=True)

    assert result.returncode == 0
    names = {line.split()[0] for line in result.stdout.split("commands:")[1].splitlines() if line.strip()}
    assert {"board", "notify", "validate", "reference-check", "svg-theme", "status"} <= names
    assert not {"next-batch", "digest"} & names


def test_the_removed_commands_exit_non_zero():
    for name in ("next-batch", "digest"):
        result = subprocess.run([sys.executable, "-m", "rnfab", name], capture_output=True, check=False, text=True)

        assert result.returncode == 2
        assert f"unknown command '{name}'" in result.stderr


def test_an_unknown_subcommand_exits_2():
    result = subprocess.run([sys.executable, "-m", "rnfab", "nope"], capture_output=True, check=False, text=True)

    assert result.returncode == 2
    assert "unknown command 'nope'" in result.stderr


def test_the_package_installs_the_rnfab_command():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())

    assert project["project"]["scripts"] == {"rnfab": "rnfab.cli:main"}


def test_nothing_runs_a_script_by_path():
    # Skills, hooks, workflows, and docs call `rnfab <command>`. Only the migration guide names the old paths.
    checked = [
        *ROOT.glob("skills/**/*.md"),
        *ROOT.glob("hooks/*.json"),
        *ROOT.glob(".github/**/*.yml"),
        ROOT / "README.md",
    ]
    checked += [path for path in ROOT.glob("docs/**/*.md") if path.name != "migrate-from-sdlc-llm.md"]
    checked += [ROOT / ".claude/settings.json"]
    for path in checked:
        text = path.read_text()
        assert not re.search(r"lib/\w+\.py|hooks/\w+\.py", text), f"{path} runs a script by path"
        assert "lib/" not in text, f"{path} names lib/"


def test_the_migration_guide_has_the_install_command_in_its_own_block():
    guide = (ROOT / "docs/migrate-from-sdlc-llm.md").read_text()
    readme = (ROOT / "README.md").read_text()

    for text in (guide, readme):
        assert re.search(r"^ *```bash\n *pipx install git\+https://github.com/RobotNerd/rnfab\n *```$", text, re.M)


def test_marketplace_lists_the_plugin_at_the_root_with_its_skills():
    marketplace = load_json(".claude-plugin/marketplace.json")

    assert [(plugin["name"], plugin["source"]) for plugin in marketplace["plugins"]] == [("rnfab", "./")]
    assert {"groom", "plan", "work"} <= {path.parent.name for path in (ROOT / "skills").glob("*/SKILL.md")}


def test_adapters_configure_the_same_mcp_servers_as_the_plugin():
    plugin = load_json("mcp.json")["mcpServers"]
    expected = {name: urlsplit(USER_CONFIG_REF.sub("https://x", server["url"])).path for name, server in plugin.items()}
    codex = tomllib.loads((ROOT / "adapters/codex/config.toml").read_text())["mcp_servers"]
    opencode = load_json("adapters/opencode/opencode.json")["mcp"]["servers"]

    for servers in (codex, opencode):
        assert {name: urlsplit(server["url"]).path for name, server in servers.items()} == expected
        assert all(urlsplit(server["url"]).hostname.endswith(".example.com") for server in servers.values())
    assert {server["type"] for server in opencode.values()} == {"remote"}


@pytest.mark.parametrize(
    ("runtime", "heading", "skills_dir"),
    (("codex", "Codex", ".agents/skills"), ("opencode", "OpenCode", ".config/opencode/skills")),
)
def test_install_steps_link_the_skills_where_the_runtime_reads_them(tmp_path, runtime, heading, skills_dir):
    readme = (ROOT / "README.md").read_text()
    section = re.search(rf"^### {heading}\n(.*?)^##", readme, re.M | re.S).group(1)
    steps = re.findall(r"```bash\n(.*?)\n```", section, re.S)
    adapter = (ROOT / f"adapters/{runtime}/README.md").read_text()
    clone = tmp_path / ".local/share/rnfab"
    clone.parent.mkdir(parents=True)
    clone.symlink_to(ROOT)

    for step in steps:
        assert len(step.splitlines()) == 1
        assert step in adapter
        if not step.startswith("git clone "):
            subprocess.run(["/bin/sh", "-c", step], env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}, check=True)

    linked = tmp_path / skills_dir / "rnfab"
    for name in ("groom", "plan", "setup", "work"):
        assert (linked / name / "SKILL.md").is_file()
    assert (linked / "work/../capabilities.md").is_file()
    assert (linked / "capabilities.md").is_file()


def test_readme_has_an_install_section_per_runtime():
    install = (ROOT / "README.md").read_text().split("\n## Install\n")[1].split("\n## ")[0]

    assert {"Claude Code", "Codex", "OpenCode"} <= set(re.findall(r"^### (.+)$", install, re.M))
