# rnfab

Skills for a solo developer who builds software with an LLM, for Claude Code, Codex, and
OpenCode. They plan work, groom the backlog, and implement batches of tasks, from branch to
pull request.

Tasks live in [Kaneo](https://kaneo.app), a self-hosted tracker. Specs and questions docs
live in [Outline](https://www.getoutline.com), a self-hosted wiki. Notifications for anything
that needs the developer go to Discord, with Telegram as the fallback. The developer reviews
and merges every pull request; the skills never push to `main` or merge.

## Install

Install the `rnfab` command, then the skills for each runtime you use. Each step is once per
machine.

### The rnfab command

The skills and hooks call the `rnfab` command. It needs Python 3.11 or later and `pipx`:

```bash
pipx install git+https://github.com/RobotNerd/rnfab
```

With `uv`, run this instead:

```bash
uv tool install git+https://github.com/RobotNerd/rnfab
```

To check that it is on the path, run:

```bash
rnfab --help
```

Diagrams need Node 20 or later, because the `draw` skill runs `npx`. To check the version, run:

```bash
node --version
```

An Excalidraw canvas is optional. It is only for editing a diagram by hand, as the
[Edit a diagram by hand](#edit-a-diagram-by-hand) section describes.

### Claude Code

Install the plugin at user scope, from the marketplace on GitHub:

```bash
claude plugin marketplace add RobotNerd/rnfab
```

```bash
claude plugin install rnfab@rnfab --scope user
```

The plugin has two options:

* `kaneo_url`: the Kaneo URL
* `outline_url`: the Outline URL

Claude Code asks for them when it installs the plugin. To list the options and see which are
set, run:

```bash
claude plugin configure rnfab@rnfab
```

Each option shows `(required, set)` or `(required, not set)`. Inside a session,
`/plugin configure rnfab@rnfab` does the same.

The plugin brings its own Kaneo and Outline MCP servers. A repo needs no `mcp.json` or
`.mcp.json` for them. The skills change Kaneo only with `rnfab kaneo`, which uses the API key in
`.env`, so an expired MCP sign-in doesn't stop them. The Kaneo MCP server stays for your own requests.

### Codex

Clone the repo, unless the clone is already there for OpenCode, and link its `skills` folder into
your Codex skills:

```bash
git clone https://github.com/RobotNerd/rnfab ~/.local/share/rnfab
```

```bash
mkdir -p ~/.agents/skills
```

```bash
ln -sfn ~/.local/share/rnfab/skills ~/.agents/skills/rnfab
```

Then follow [adapters/codex/README.md](adapters/codex/README.md) to check the skills, add the
Kaneo and Outline MCP servers, and let `rnfab` use the network. Start a skill with `$`, such as
`$rnfab:groom`.

### OpenCode

Clone the repo, unless the clone is already there for Codex, and link its `skills` folder into
your OpenCode skills:

```bash
git clone https://github.com/RobotNerd/rnfab ~/.local/share/rnfab
```

```bash
mkdir -p ~/.config/opencode/skills
```

```bash
ln -sfn ~/.local/share/rnfab/skills ~/.config/opencode/skills/rnfab
```

Then follow [adapters/opencode/README.md](adapters/opencode/README.md) to check the skills and
add the Kaneo and Outline MCP servers. Start a skill with `@`, such as `@groom`.

### Upgrade

In Claude Code, auto-update brings each merge to `main` to the install in the background. Without running
anything, the install catches up on its own.

To bring the install to the latest `main` right away, run these two commands:

```bash
claude plugin marketplace update rnfab
```

```bash
claude plugin update rnfab@rnfab --scope user
```

For Codex and OpenCode, update the clone their skills link to:

```bash
git -C ~/.local/share/rnfab pull --ff-only
```

Then upgrade the command, so it matches the skills:

```bash
pipx upgrade rnfab
```

With `uv`, run this instead:

```bash
uv tool upgrade rnfab
```

If `pipx` isn't available, `uv tool install` is the fallback: run the install command from the
Install steps again.

Then start a new session. A running session keeps the version it started with.

An update can add an option. Claude Code asks for options only at install, so the new option
stays unset, and its MCP server fails to connect. After an update, list the options:

```bash
claude plugin configure rnfab@rnfab
```

Set each one marked `(required, not set)`. This command reads a JSON object of single-line
strings from stdin and saves it. Options left out keep their values. Replace the URL with
your own:

```bash
echo '{"outline_url": "https://outline.example.com"}' | claude plugin configure rnfab@rnfab --values-stdin
```

## Setup

Make a repo ready for `plan`, `groom`, and `work`. Do these steps once per repo, in order.
The steps are manual.

1. Create a project in Kaneo. Note its slug, and find its id and your workspace's id in the
   project's URL.
2. Give the project these columns, in this order. Mark `done` as the final column. `planned`
   and `archived` are built-in Kaneo statuses and need no column.

   * `to-do`
   * `in-progress`
   * `in-review`
   * `done`

3. Create these labels in the workspace:

   * `bug`
   * `chore`
   * `deferred`
   * `docs`
   * `epic`
   * `feature`
   * `follow-up`
   * `manual`
   * `needs-refinement`
   * `refactor`
   * `tier-l`
   * `tier-m`
   * `tier-s`
   * `validation`
   * `wont-do`

4. Create an Outline collection for the repo's specs and questions docs. Note its id.
5. Create a Kaneo API key and an Outline API key. In the repo, copy `.env.example` to
   `.env`, then fill in the keys:

   ```bash
   cp .env.example .env
   ```

   Copy `.env.example` from this plugin's repo if the repo has none. It holds these keys:

   * `DISCORD_WEBHOOK_URL`
   * `KANEO_API_KEY`
   * `OUTLINE_API_KEY`
   * `TELEGRAM_BOT_TOKEN`
   * `TELEGRAM_CHAT_ID`

   Leave the notification keys empty if notifications are off.

6. Add these lines to `.gitignore`:

   * `.env`
   * `.rnfab/local/`

7. Create `.rnfab/config.toml` in an editor, with this content. Replace the ids, the slug,
   and the URLs. Set the three commands to the repo's own test, lint, and format checks, or
   to `""` if it has none:

   ```toml
   config_version = 1
   branch_prefix = "app-"
   remote = "origin"
   test_command = "pytest"
   lint_command = "ruff check ."
   format_command = "ruff format --check ."
   throwaway_test_dir = ".rnfab/local/throwaway-tests"

   [kaneo]
   project_id = "<project id>"
   project_slug = "APP"
   url = "https://kaneo.example.com"
   workspace_id = "<workspace id>"

   [outline]
   collection_id = "<collection id>"
   url = "https://outline.example.com"
   ```

   The optional key `open_pr_cap`, with its default, is in [Config keys](#config-keys).

   To turn on notifications, add this to the file. A second channel with `type = "telegram"`,
   `role = "failover"` is the fallback; its chat id is `TELEGRAM_CHAT_ID` in `.env`:

   ```toml
   [notify]
   enabled = true
   stop_hook = true
   # Starts every message, so projects sharing a channel are told apart. "" turns it off.
   emoji = "⚙️"

   [[notify.channels]]
   role = "primary"
   type = "discord"
   ```

8. Create `AGENTS.md` in the repo root, and a `CLAUDE.md` holding the one line `@AGENTS.md`. `AGENTS.md` holds the project's rules and its test, lint, and format commands.
9. Add the guideline docs. `rnfab setup files` refuses to run with uncommitted changes, except
   on the `rnfab-setup` branch. Switch to that branch, which keeps the files from the steps above,
   then run it. It copies rnfab's default of each of `commit-conventions.md`,
   `documentation-style.md`, `review-policy.md`, `task-style.md`, and `testing.md` that
   `docs/guidelines/` lacks, and changes nothing else in this repo:

   ```bash
   git switch -c rnfab-setup
   ```

   ```bash
   rnfab setup files
   ```

   Then add any of the optional docs listed in `Per-repo files`, and check the result:

   ```bash
   rnfab doctor --files
   ```

10. Check the setup. Start a session in the repo:

    ```bash
    claude
    ```

    A good result: the SessionStart hook prints either the in-progress and in-review
    tasks, or `No Kaneo tasks are in progress or needing review.`, and no error. Then send:

    ```text
    /rnfab:groom
    ```

    A good result: the skill reads the board and proposes fixes, or says the backlog is
    clean.

## Per-repo files

Everything unique to a project lives in its own repo. The skills read only these:

* `.env`: the Kaneo API key and the notification tokens. Gitignored, and read only by
  scripts. `.env.example` lists the keys. A git worktree without its own `.env` uses the main
  checkout's. In a repo cloned with `--separate-git-dir`, git doesn't record the main
  checkout, so give each worktree its own `.env`.
* `.rnfab/config.toml`: the Kaneo project, the Outline collection, and repo settings such as
  the branch prefix and the test, lint, and format commands. A repo that still has
  `.sdlc/config.toml` keeps working; see `docs/migrate-from-sdlc-llm.md` to move it.
* `AGENTS.md`: the project's rules and checks. `CLAUDE.md` imports it with `@AGENTS.md`.
* `docs/guidelines/`: the project's guideline docs. A skill reads only the one a step needs.

The guideline docs have fixed file names, so the skills can find them. `rnfab setup files`
copies rnfab's default of `commit-conventions.md`, `documentation-style.md`, `review-policy.md`,
`task-style.md`, and `testing.md` into each one the repo lacks, and never changes one it has.

`rnfab doctor --files` fails when a required doc or section is missing. These are required,
because the skills depend on them:

* `review-policy.md`, with a `Severity` section
* `task-style.md`, with `Risk tiers` and `Special tasks` sections

`rnfab guidelines list` prints each section of the five default docs that's missing or different
from the default, and `rnfab guidelines record` saves what was decided about one, in
`.rnfab/guidelines.json`, so it comes back only when its default changes. `rnfab doctor --files`
warns with the count of the sections no decision covers.

These docs are optional. A repo may leave any of them out:

* `architecture.md`
* `code-style.md`
* `commit-conventions.md`
* `documentation-style.md`
* `skill-authoring.md`
* `testing.md`

## Config keys

This optional key goes at the top level of `.rnfab/config.toml`, above the first `[section]`:

| Key | Default | Read by |
|-----|---------|---------|
| `open_pr_cap` | `2` | Code: `rnfab preflight`. At this many open agent pull requests, no batch starts. |

## Skills

| Skill | What it does |
|-------|--------------|
| `draw` | Draws or edits a diagram as an Excalidraw source and a dark and light mode SVG, rendered on this machine, and places both in an Outline doc or the repo. |
| `groom` | Reviews the backlog: blocked chains, tasks ranked above their blocker, stale and under-specified tasks, Planned tasks ready for To Do, deferred tasks, and finished epics. It applies the safe fixes itself, proposes the risky ones in one numbered list, and makes only the ones you confirm. |
| `plan` | Turns an idea into tasks. It interviews you in an Outline questions doc, writes a spec when the work is bigger than one task, and creates the epic and its tasks in Kaneo. |
| `setup` | Configures a repo for rnfab, or brings a configured one up to date. It runs `rnfab doctor`, `rnfab setup`, and `rnfab guidelines`, asks what the repo doesn't answer, merges guideline improvements one section at a time, and opens one pull request from `rnfab-setup`. |
| `work` | Implements a batch of To Do tasks on one branch. The thread's model orchestrates, a smaller model codes one thread per task, and an agent from another provider reviews. It opens one pull request, and stops only on a real blocker. |

No skill pins a model: each runs on the agent and model you start the thread with. `work` is the one split: that model orchestrates, and `skills/work/roles.md` picks the smaller coder model and the reviewer from its recipes. Name a role in the request, such as `code with sonnet, review with codex`, to change it.

### Edit a diagram by hand

The `draw` skill needs no canvas. To change a diagram by hand, load its `.excalidraw` source
onto an Excalidraw canvas, edit it in a browser, and save it back. Both commands need Node 20
or later. Replace `https://excalidraw.example.com` with your canvas URL, with no trailing
slash, and `<name>` with the diagram's name. With a trailing slash, the commands can't reach
the canvas. `EXCALIDRAW_NO_AUTOSTART=1` stops the commands from starting a local canvas
when yours is unreachable.

Load the source onto the canvas, replacing what is there:

```bash
EXPRESS_SERVER_URL=https://excalidraw.example.com EXCALIDRAW_NO_AUTOSTART=1 npx -y mcp-excalidraw-server@2.1.2 import docs/diagrams/excalidraw/<name>.excalidraw --replace
```

Edit the diagram in the browser, then save the canvas back to the same file:

```bash
EXPRESS_SERVER_URL=https://excalidraw.example.com EXCALIDRAW_NO_AUTOSTART=1 npx -y mcp-excalidraw-server@2.1.2 export --out docs/diagrams/excalidraw/<name>.excalidraw
```

Then ask the `draw` skill to re-render the diagram from its source.

## Commands and hooks

| Name | Kind | What it does |
|------|------|--------------|
| `rnfab status` | SessionStart hook | Prints the in-progress and in-review tasks, so a new session knows where things stand. When the repo's files have problems, it ends with one line giving their count and `rnfab doctor` |
| `rnfab stop-notify` | Stop and StopFailure hook | Notifies with the session's state, including a usage limit and when it resets |
| `rnfab board` | command | Prints one line per open task: key, status, title, labels, open blockers, and id |
| `rnfab doctor` | command | Compares the repo with what a configured repo looks like, prints `ok`, `problems`, and `warnings` as JSON, and changes nothing. Each finding names the check, what's wrong, and the fix. `--files` checks only the repo's files, with no network: the config's required keys, retired settings, and unread keys, the `.gitignore` lines, `.env` not tracked, `AGENTS.md` imported by `CLAUDE.md`, and the sections the skills need in `task-style.md` and `review-policy.md`. `--kaneo` and `--outline` ask each service, with the `.env` keys, whether the project's id, slug, workspace, columns, and labels, and the collection and its `spec` folder, match the config. A service that can't be reached is one problem, and the other checks still run. `--machine` checks this machine, over the network: `gh`, the check commands' programs, Node, the command's and plugin's versions against `main`, and, for Claude Code, the plugin and its options. For Codex and OpenCode, it checks the skills link and the `kaneo` and `outline` MCP servers only when something is at the link's path, so a runtime you don't use rnfab in adds nothing. Exits 1 on a problem, and 0 on a warning alone |
| `rnfab guidelines` | command | Compares the repo's guideline docs with rnfab's defaults, section by section, and changes no doc. `list` prints JSON with each missing or different section no decision covers: its doc, section, state, default text, and the repo's text, with missing required sections first. A section only the repo has is never listed. `record <doc> <section> <take\|merge\|keep>` saves the decision in `.rnfab/guidelines.json` with a hash of the default section, so the section comes back only when its default changes. It refuses `keep` for a missing required section, and exits 1 |
| `rnfab kaneo` | command | Reads and changes Kaneo tasks by key, with the `.env` API key, and prints JSON: `get`, `set-status`, `comment`, `label`, `relate`, `create`, `position`, and `describe` |
| `rnfab notify` | command | Sends an ASK, DONE, or STOP notification to Discord, with Telegram as the fallback. `--test` sends a test message to every channel |
| `rnfab preflight` | command | Checks that a batch can run unattended: the Kaneo, Outline, and `gh` sign-ins, the check commands, manual blockers, and the open agent pull request cap |
| `rnfab reference-check` | command, CI | Fails when a committed file cites a tracker item |
| `rnfab setup files` | command | Creates or updates the repo's files to what `rnfab doctor --files` expects: `.rnfab/config.toml` (moved from `.sdlc/` when needed), the `.gitignore` lines, `.env.example`, a new `.env` with empty values, the plugin's name in `.claude/settings.json`, and a default of each of five guideline docs the repo lacks, under `docs/guidelines/`. Takes the answers it can't work out, such as ids, URLs, and check commands, as JSON with `--json` or `--answers <file>`. It keeps every other line and comment, never changes an existing `.env` or guideline doc, and on a second run says `nothing to change`. `--dry-run` lists the changes and makes none. It refuses to run with uncommitted changes, unless the branch is `rnfab-setup` |
| `rnfab setup services` | command | Creates what the repo is missing in Kaneo and Outline, and writes the ids to `.rnfab/config.toml`: the Kaneo project, its columns in order with `done` final, and the workspace labels, then the Outline collection and its `spec` folder. It finds the project by `kaneo.project_id`, or by `kaneo.project_slug` in `kaneo.workspace_id`, and the collection by `outline.collection_id`, or by name (`--collection-name`, default the slug in lowercase). A new project is named by `--project-name` (default the slug). It reads both services first, and stops with exit 1, creating nothing, when a configured id isn't there. It never deletes or renames anything, except the default columns of a project it creates in that run. Each id is saved as soon as it is known, so a rerun after a failure creates no duplicate, and a second run creates nothing. `--dry-run` lists what would be created and sends no change |
| `rnfab svg-theme` | command | Makes an exported diagram SVG follow the viewer's light or dark mode |
| `rnfab validate` | command | Checks task drafts against the task format |

The hooks do nothing in a repo without `.rnfab/config.toml` or the older `.sdlc/config.toml`.

## Workflows

### Plan and build a feature

1. Start planning:

   ```text
   /rnfab:plan Let a batch skip tasks that are already merged
   ```

2. Answer each question in the Outline questions doc the skill links to, replacing its
   `> Answer: TODO` line. Then type:

   ```text
   continue
   ```

3. Read the spec. Edit it if you like, then type:

   ```text
   approved
   ```

4. Review the tasks it created in Planned, then type `approved` again to release them to To
   Do.
5. Implement them, using the keys it listed:

   ```text
   /rnfab:work KEY-12 KEY-13 KEY-14
   ```

6. Review and merge the pull request on GitHub. In T3 Code, the skill watches the pull
   request: it fixes failed checks and review comments on the branch, and on the merge it
   updates `main`, deletes the branch, and moves the tasks, and a finished epic, to done.
   In other runtimes, type this after merging, to run the same steps:

   ```text
   merged
   ```

### Groom the backlog

1. Start a review:

   ```text
   /rnfab:groom
   ```

2. Answer with the numbers of the proposals to apply, and a choice where one is offered:

   ```text
   1, 3, 4 keep, 6 archive
   ```

3. Start a batch with the tasks now at the top of To Do:

   ```text
   /rnfab:work KEY-15 KEY-16
   ```

### Pick up after a break or a usage limit

1. Start a new session in the repo:

   ```bash
   claude
   ```

2. Read the in-progress and in-review tasks the SessionStart hook prints at the top.
3. If the pull request is still open, or the batch stopped partway, run the same `work`
   command again. It resumes from the tasks' Kaneo status:

   ```text
   /rnfab:work KEY-12 KEY-13 KEY-14
   ```

4. If you merged the pull request while away, type:

   ```text
   merged
   ```

## Without a skill

Some work is a plain request. The repo's guidelines and `AGENTS.md` carry the rules. Earlier
versions had skills for some of these; they were dropped as not worth a skill.

Add a single task (was `add-task`):

```text
Add a task to Kaneo: <what and why>. Follow docs/guidelines/task-style.md, and check it with validate_draft.py.
```

Defer an idea:

```text
File a deferred task for <idea>: why it's deferred, and what would bring it back.
```

Review docs (was `review-docs`):

```text
Review README.md and AGENTS.md for paths that don't exist, stale skill names, and tracker references. List the problems; fix only what I confirm.
```

Set up a new repo (was `setup-project`): follow `Setup`.

Ask what blocks a task:

```text
What blocks KEY-14, and what's left on each blocker?
```

Refine one task:

```text
Rewrite the acceptance criteria of KEY-14 by docs/guidelines/task-style.md, and show me the change before you save it.
```

Archive a task:

```text
Archive KEY-14 as wont-do: <reason>.
```

## Development

Python 3.11 or later, standard library only. `pytest` and `ruff` are the dev dependencies:

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -e '.[dev]'
```

```bash
.venv/bin/python -m pytest
```

```bash
.venv/bin/ruff check .
```

```bash
.venv/bin/ruff format --check .
```
