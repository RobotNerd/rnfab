# Architecture

How rnfab is built, where new code goes, and the decisions behind it.

## Contents

* What it is
* Components
* Per-repo files
* Where state lives
* Repo layout
* Command rules
* Key decisions

## What it is

A software factory for one developer. It turns an idea into a reviewed pull request, and needs the developer only to approve large specs, do physical or privileged work, answer what only they can decide, and merge. Five skills hold the judgment, and the `rnfab` command does the exact work.

It installs into any agent runtime: Claude Code, Codex, and OpenCode. T3 Code is the preferred place to run them, because it adds agents from other providers and pull request watching. Without it, the skills still run, with the limits listed in `skills/capabilities.md`.

Tasks live in Kaneo. Specs and questions docs live in Outline. Each project's repo holds its code, tests, config, and guideline docs.

## Components

| Component | Role |
|-----------|------|
| Skills (`skills/<name>/SKILL.md`) | Judgment. `plan` turns an idea into tasks, `groom` reviews the backlog, `work` implements a batch of tasks, has it reviewed, and opens its pull request, `setup` configures a repo or brings it up to date, and `draw` makes a diagram. Each states its goal, its hard rules, and when to stop. |
| Capability table (`skills/capabilities.md`) | Maps each capability a skill names, such as starting a child thread, to its tool in T3 Code, Claude Code, Codex, and OpenCode. Skills name no runtime's tools for these. |
| The `rnfab` command (`rnfab/`) | Work that must be exact, or would load a large payload into context. A stdlib Python package, installed once per machine with `pipx` or `uv tool`, with one subcommand per job. |
| Notifiers (`rnfab/backends/`) | Discord and Telegram senders for `rnfab notify`, behind the `Notifier` interface. |
| Kaneo and Outline clients (`rnfab/backends/kaneo.py`, `rnfab/backends/outline.py`, `rnfab/backends/rest.py`) | Kaneo's and Outline's REST APIs, for `rnfab kaneo`, `rnfab board`, `rnfab doctor`, and `rnfab setup services`. The Outline client reads for doctor, and finds or creates the collection and its `spec` folder for setup. Skills change Kaneo only through `rnfab kaneo` and `rnfab setup services`. `rnfab board` only reads it. |
| Claude Code plugin (`.claude-plugin/`, `hooks/`, `mcp.json`) | The manifests, hooks, and MCP config for Claude Code. They stay at the repo root, because a plugin manifest can't name a skills folder outside its own. |
| Hooks (`hooks/hooks.json`) | Claude Code only. `rnfab status` runs on SessionStart, and puts the in-progress and in-review tasks in the session's context, plus one line when doctor's file checks find problems. `rnfab stop-notify` runs on Stop and StopFailure, and notifies with the session's state. |
| Adapters (`adapters/<runtime>/`) | What Codex and OpenCode need to run the skills: the MCP config snippet, and the steps that link `skills/` into the runtime's skills folder. |
| MCP config (`mcp.json`) | Claude Code only. Declares the `kaneo` and `outline` MCP servers, each reached over HTTP, with URLs from the plugin's `userConfig`. The manifest names it, because a root `.mcp.json` would also load as the repo's own project MCP config. |

### Subcommands

| Module | What it does |
|--------|--------------|
| `rnfab/atomic_write.py` | Writes a file whole, through a new file in the same folder, so a failure leaves the old content. Shared by `rnfab setup files` and `rnfab guidelines` |
| `rnfab/board.py` (`rnfab board`) | Prints one line per open Kaneo task, so a skill reads the board without loading every description |
| `rnfab/doctor.py` (`rnfab doctor`) | Compares a repo with what a configured repo looks like, and prints its problems and warnings as JSON. Each check group is a module in `rnfab/doctor_checks/`, found by itself, so a group is one new file and takes a flag named for it. `rnfab/expected.py` holds the expected state, and `rnfab/doctor_services.py` holds what the Kaneo and Outline groups share |
| `rnfab/guideline_review.py` (`rnfab guidelines`) | Lists the sections of a repo's guideline docs that are missing or different from the defaults, and records a decision about one in `.rnfab/guidelines.json`, so it comes back only when its default changes |
| `rnfab/kaneo.py` (`rnfab kaneo`) | Reads and changes one Kaneo task by its key, with the `.env` API key, and prints JSON. It replaces the Kaneo MCP tools in skills, because the MCP sign-in expires |
| `rnfab/notify.py` (`rnfab notify`) | Sends an ASK, DONE, or STOP notification to Discord, with Telegram as the fallback. `--test` sends one test message to every configured channel instead |
| `rnfab/preflight.py` (`rnfab preflight`) | Checks that a batch can run unattended, and prints every failure: the Kaneo, Outline, and `gh` sign-ins, the check commands, manual blockers, and the open agent pull request cap |
| `rnfab/reference_check.py` (`rnfab reference-check`) | Fails, in CI, when a committed file cites a tracker item |
| `rnfab/setup.py` (`rnfab setup`) | Dispatches to a setup job. `files` (`rnfab/setup_files.py`) creates or updates the repo's config, ignore lines, `.env.example`, `.env`, and `.claude/settings.json` from the expected state, and copies the default guideline docs in `rnfab/guidelines/` that the repo lacks, with the answers it can't work out as JSON. `rnfab/config_edit.py` edits TOML by its lines, so every other line and comment stays. `services` (`rnfab/setup_services.py`) creates the Kaneo project, columns, and labels and the Outline collection and `spec` folder that the repo lacks, and writes their ids to the config |
| `rnfab/status.py` (`rnfab status`) | Prints the in-progress and in-review tasks, and a count of file problems when doctor's file checks find any, for the SessionStart hook |
| `rnfab/stop_notify.py` (`rnfab stop-notify`) | Notifies with the state a turn ended in, for the Stop hooks |
| `rnfab/svg_theme.py` (`rnfab svg-theme`) | Makes an exported diagram SVG follow the viewer's light or dark mode |
| `rnfab/transcript.py` | Reads a session transcript: its entries, usage-limit notes, and background subagents and shell commands still running. Shared by the hooks. |
| `rnfab/validate.py` (`rnfab validate`) | Checks task drafts against the task format |

## Per-repo files

A project using rnfab keeps everything unique to it in its own repo. The skills read only these:

* `.env`: the Kaneo and Outline API keys, the notification tokens, and the Telegram chat id, which isn't a secret. Read only by scripts. A git worktree without its own `.env` uses the main checkout's.
* `.rnfab/config.toml`: the Kaneo project, the Outline collection, and repo settings such as the check commands.
* `.rnfab/guidelines.json`: the decisions about each guideline section that differs from rnfab's default.
* `AGENTS.md`: the project's rules and checks. `CLAUDE.md` imports it with `@AGENTS.md`.
* `docs/guidelines/`: the project's guideline docs, with fixed file names.

## Where state lives

| State | Owner |
|-------|-------|
| Tasks, epics, deferred work, status, order, dependencies, task comments, and a batch's orchestrator, coder, reviewer, and review rounds | Kaneo |
| Specs and questions docs | Outline |
| Code, tests, config, guideline docs | The repo |
| Drafts and other scratch state | `.rnfab/local/` (gitignored) |
| Secrets | `.env` (gitignored), read only by scripts |

Kaneo is the only source of a batch's state. A new session resumes from the tasks' statuses, and from the comments on the batch's first task, which name the orchestrator, coder, and reviewer and list each review round. T3 Code owns threads and pull request watches. They aren't durable state: a new session resumes a batch without them.

Task keys link the repo to Kaneo. They appear only in commit messages and pull requests. Committed files never cite tracker items.

## Repo layout

```
.claude/               Claude Code settings for working on this repo
.claude-plugin/        Claude Code plugin and marketplace manifests
.env.example           the keys a repo's .env needs
.github/workflows/     CI: the reference check and the tests
.gitignore             ignored files, such as .env and .rnfab/local/
.rnfab/config.toml     this repo's own rnfab config
.rnfab/guidelines.json this repo's decisions about guideline sections that differ from the defaults
AGENTS.md              this repo's rules and checks, for every runtime
CLAUDE.md              imports AGENTS.md, for Claude Code
README.md              install, setup, commands, and workflows
adapters/codex/        Codex: MCP config snippet and install steps
adapters/opencode/     OpenCode: MCP config snippet and install steps
docs/guidelines/       guideline docs
docs/migrate-from-sdlc-llm.md  steps to move a repo from sdlc-llm to rnfab
hooks/                 Claude Code plugin hooks
mcp.json               Kaneo and Outline MCP servers for the Claude Code plugin
pyproject.toml         the rnfab package, its dev dependencies, and tool settings
rnfab/                 the rnfab command: one module per subcommand, config, .env loader
rnfab/guidelines/      default guideline docs shipped in the package, which `rnfab setup files` copies into a repo and `rnfab guidelines` compares against
rnfab/backends/        notifiers, and the Kaneo and Outline REST clients
skills/<name>/         SKILL.md, and the files it reads for a step
skills/capabilities.md the capability table
tests/                 command, plugin, and guideline tests, and fakes
```

Diagrams for repo docs go in `docs/diagrams/`, which the first one creates. `documentation-style.md` has the paths.

Shared code lives only in `rnfab/`. `rnfab/cli.py` maps each subcommand to its module's `main`. Skills, hooks, and CI call `rnfab <command>`, never a file path.

## Command rules

* Python ≥ 3.11, standard library only.
* JSON in (a file path or a `--json` argument), JSON out on stdout. Exit 0 on success. On failure, exit non-zero with a specific message on stderr.
* Each subcommand checks its own preconditions.
* Idempotent where it can be: running it twice leaves the same state.

## Key decisions

* **One developer, any runtime.** rnfab supports no other people's installs, and Kaneo and Outline are the only backends. The skills use one format and name capabilities, so any agent runtime can run them.
* **A real tracker, not files in the repo.** A markdown tracker needed a generator and hooks just to stay consistent, and its archives went stale.
* **Scripts own Kaneo access.** Skills read and change Kaneo only with `rnfab kaneo`, `rnfab board`, `rnfab doctor`, and `rnfab setup services`, which use the REST API and the `.env` key. An expired Kaneo MCP sign-in can't stop a skill. The Kaneo MCP server stays for the developer's own requests. Skills use the Outline MCP tools for docs.
* **Short skills, scripts for exact work.** A skill states the goal, the hard rules, and when to stop, and leaves the tool calls to the agent. A step becomes a script only when it must be exact or cheap.
* **Risk tiers set the gates.** `plan` labels each lone task or epic `tier-s`, `tier-m`, or `tier-l`. Small and medium work goes to To Do with no approval stop. Only large work waits for spec approval and task review. `task-style.md` has the tier table.
* **Roles are chosen in the thread.** The thread's model orchestrates, and a recipe in `skills/work/roles.md` picks a smaller coder and a reviewer from another provider. The request can name any role. None goes in config or on task labels, so switching needs no edit. `work` records all three in a task comment.
* **The orchestrator doesn't code.** It plans, starts and merges the coders, and reads only their summaries, so the large model's tokens go to judgment, and a smaller model writes the code.
* **A coder thread per task, in its own worktree.** Unblocked tasks build in parallel on the coder's model, and the main session holds only short summaries and stays cheap.
* **A reviewer on another agent.** Before the pull request opens, an agent from another provider than the coder's looks for reasons not to merge, for up to 3 rounds. The same provider reviews only when the request names it. A reviewer on another provider needs T3 Code, or OpenCode with that provider configured; without one, the pull request says the cross-agent review didn't run.
* **A pull request per batch, merged by the developer.** `work` commits each task on one branch and opens one pull request. Skills never push to the default branch or merge. After the merge, `work` cleans up the branch and closes the tasks and a finished epic.
* **A cap on open pull requests.** Preflight starts no batch while the open agent pull requests are at `open_pr_cap`, so unreviewed work doesn't pile up.
* **Diagrams render on the dev machine.** The `draw` skill runs a pinned `mcp-excalidraw-server` through `npx`, so concurrent sessions share no scene. It needs Node 20 or later.
* **One definition of a configured repo, read by the check and the fix.** `rnfab/expected.py` holds the config keys, retired settings, ignore lines, `.env` key names, columns, labels, and required guideline sections. `rnfab doctor` compares a repo with it, and `rnfab setup` brings a repo to it, so the two can't disagree. A change to what a repo needs is made there, and nowhere else.
* **Setup is a skill, over commands.** `setup` updates repos that have fallen behind as well as creating new ones, which is repeated work with rules. The commands do the exact steps, and the skill keeps the judgment: choosing check commands, splitting `CLAUDE.md`, and merging guidelines. An update compares a repo with the expected state, not with a list of past migrations, so a repo partly updated by hand still comes out right.
* **Guidelines in each repo,** so each project can differ, and reading one is a cheap local read.
