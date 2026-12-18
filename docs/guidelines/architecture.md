# Architecture

How rnfab is built, where new code goes, and the decisions behind it.

## What it is

A plugin for one developer, with runtime-neutral skills: four skills that plan, groom, implement, and draw. Tasks live in Kaneo. Specs and questions docs live in Outline. Each project's repo holds its code, tests, config, and guideline docs.

## Components

| Component | Role |
|-----------|------|
| Skills (`skills/<name>/SKILL.md`) | Judgment. `plan` turns an idea into tasks, `groom` reviews the backlog, `work` implements a batch of tasks, and `draw` makes a diagram. Each states its goal, its hard rules, and when to stop. |
| The `rnfab` command (`rnfab/`) | Work that must be exact, or would load a large payload into context. A stdlib Python package, installed once per machine with `pipx` or `uv tool`, with one subcommand per job. |
| Notifiers (`rnfab/backends/`) | Discord and Telegram senders for `rnfab notify`, behind the `Notifier` interface. |
| Kaneo client (`rnfab/backends/kaneo.py`, `rnfab/backends/rest.py`) | Kaneo's REST API, for `rnfab kaneo` and `rnfab board`. Skills change Kaneo only through these commands. |
| Hooks (`hooks/hooks.json`) | `rnfab status` runs on SessionStart, and puts the in-progress and in-review tasks in the session's context. `rnfab stop-notify` runs on Stop and StopFailure, and notifies with the session's state. |
| Adapters (`adapters/<runtime>/`) | What Codex and OpenCode need to run the skills: the MCP config snippet, and the steps that link `skills/` into the runtime's skills folder. The Claude Code plugin stays at the repo root, because a plugin manifest can't name a skills folder outside its own. |
| MCP config (`mcp.json`) | Declares the `kaneo` and `outline` MCP servers, each reached over HTTP, with URLs from the plugin's `userConfig`. The manifest names it, because a root `.mcp.json` would also load as the repo's own project MCP config. |

### Subcommands

| Module | What it does |
|--------|--------------|
| `rnfab/board.py` (`rnfab board`) | Prints one line per open Kaneo task, so a skill reads the board without loading every description |
| `rnfab/digest.py` (`rnfab digest`) | Sends one notification of the pull requests merged in the last 24 hours, the tasks waiting on the developer, and the tasks in progress, or nothing when all are empty |
| `rnfab/kaneo.py` (`rnfab kaneo`) | Reads and changes one Kaneo task by its key, with the `.env` API key, and prints JSON. It replaces the Kaneo MCP tools in skills, because the MCP sign-in expires |
| `rnfab/next_batch.py` (`rnfab next-batch`) | Picks the next batch for a scheduled `work` run: the top unblocked, non-manual To Do tasks of one epic, or the top lone task, or none while a batch is building or the open agent pull request cap is reached |
| `rnfab/notify.py` (`rnfab notify`) | Sends an ASK, DIGEST, DONE, or STOP notification to Discord, with Telegram as the fallback |
| `rnfab/preflight.py` (`rnfab preflight`) | Checks that a batch can run unattended, and prints every failure: the Kaneo, Outline, and `gh` sign-ins, the check commands, manual blockers, and the open agent pull request cap |
| `rnfab/reference_check.py` (`rnfab reference-check`) | Fails, in CI, when a committed file cites a tracker item |
| `rnfab/svg_theme.py` (`rnfab svg-theme`) | Makes an exported diagram SVG follow the viewer's light or dark mode |
| `rnfab/status.py` (`rnfab status`) | Prints the in-progress and in-review tasks, for the SessionStart hook |
| `rnfab/stop_notify.py` (`rnfab stop-notify`) | Notifies with the state a turn ended in, for the Stop hooks |
| `rnfab/transcript.py` | Reads a session transcript: its entries, usage-limit notes, and background subagents and shell commands still running. Shared by the hooks. |
| `rnfab/validate.py` (`rnfab validate`) | Checks task drafts against the task format |

## Per-repo files

A project using the plugin keeps everything unique to it in its own repo. The skills read only these:

* `.env`: the Kaneo API key, the notification tokens, and the Telegram chat id, which isn't a secret. Read only by scripts. A git worktree without its own `.env` uses the main checkout's.
* `.rnfab/config.toml`: the Kaneo project, the Outline collection, and repo settings such as the check commands.
* `AGENTS.md`: the project's rules and checks. `CLAUDE.md` imports it with `@AGENTS.md`.
* `docs/guidelines/`: the project's guideline docs, with fixed file names.

## Where state lives

| State | Owner |
|-------|-------|
| Tasks, epics, deferred work, status, order, dependencies, task comments | Kaneo |
| Specs and questions docs | Outline |
| Code, tests, config, guideline docs | The repo |
| Drafts and other scratch state | `.rnfab/local/` (gitignored) |
| Secrets | `.env` (gitignored), read only by scripts |

Kaneo carries a batch's state between sessions: a new session resumes from the tasks' statuses. The only links between Kaneo and the repo are task keys in commit messages. Committed files never cite tracker items.

## Repo layout

```
.claude-plugin/        plugin and marketplace manifests
adapters/<runtime>/    Codex and OpenCode: MCP config snippet and install steps
docs/diagrams/         diagrams
docs/guidelines/       guideline docs
hooks/                 plugin hooks
rnfab/                 the rnfab command: one module per subcommand, config, .env loader
rnfab/backends/        notifiers and the Kaneo REST client
mcp.json               Kaneo and Outline MCP servers
skills/<name>/         SKILL.md
skills/capabilities.md the capability table: each capability's tool in T3 Code, Claude Code, Codex, and OpenCode
tests/                 command tests and fakes
```

Shared code lives only in `rnfab/`. `rnfab/cli.py` maps each subcommand to its module's `main`. Skills, hooks, and CI call `rnfab <command>`, never a file path.

## Command rules

* Python ≥ 3.11, standard library only.
* JSON in (a file path or a `--json` argument), JSON out on stdout. Exit 0 on success. On failure, exit non-zero with a specific message on stderr.
* Each subcommand checks its own preconditions.
* Idempotent where it can be: running it twice leaves the same state.

## Key decisions

* **Built for one developer.** No backend abstraction and no install path for other people. Kaneo and Outline are the only backends. Skills change Kaneo with `rnfab kaneo` and use the Outline MCP tools.
* **A real tracker, not files in the repo.** A markdown tracker needed a generator and hooks just to stay consistent, and its archives went stale.
* **Short skills, scripts for exact work.** A skill states the goal, the hard rules, and when to stop, and leaves the tool calls to Claude. A step becomes a script only when it must be exact or cheap.
* **A pull request per batch, merged by the developer.** `work` commits each task on one branch and opens one pull request. Skills never push to the default branch or merge.
* **A child thread per task,** so the main session holds only short summaries and stays cheap.
* **Diagrams render on the dev machine.** The `draw` skill runs a pinned `mcp-excalidraw-server` through `npx`, so concurrent sessions share no scene. This is the plugin's first dependency outside Python, and it needs Node 20 or later.
* **Guidelines in each repo,** so each project can differ, and reading one is a cheap local read.
