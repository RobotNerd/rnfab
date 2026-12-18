# Migrate from sdlc-llm to rnfab

The GitHub repo, the plugin, its marketplace, and the per-repo config folder were renamed from `sdlc-llm` to `rnfab`.
Until a repo moves its config, the plugin falls back to `.sdlc/config.toml`. When both folders hold a config, `.rnfab/config.toml` wins.

Each later change that needs a migration step adds it to this guide.

## Rename the plugin and the config folder

1. Remove the old plugin:

   ```bash
   claude plugin uninstall sdlc-llm@sdlc-llm
   ```

2. Remove the old marketplace:

   ```bash
   claude plugin marketplace remove sdlc-llm
   ```

3. Add the marketplace again, so it loads under its new name:

   ```bash
   claude plugin marketplace add RobotNerd/rnfab
   ```

4. Install the plugin under its new name:

   ```bash
   claude plugin install rnfab@rnfab --scope user
   ```

5. Re-enter the plugin options, which don't carry over. List them, with each one's state:

   ```bash
   claude plugin configure rnfab@rnfab
   ```

   Then save the values, replacing each URL with your own:

   ```bash
   echo '{"kaneo_url":"https://kaneo.example.com","outline_url":"https://outline.example.com"}' | claude plugin configure rnfab@rnfab --values-stdin
   ```

   Restart Claude Code to apply them.

6. In each repo that uses the plugin, move the config folder, scratch state included:

   ```bash
   git mv .sdlc .rnfab
   ```

7. In each repo, replace the ignore line `.sdlc/local/` in `.gitignore` with this one:

   ```text
   .rnfab/local/
   ```

8. If the repo's config sets `throwaway_test_dir` under `.sdlc/local/`, change it to `.rnfab/local/`.

9. Commit the move.

## Point a clone at the renamed repo

GitHub redirects the old name, but a clone of the plugin's repo should use the new one:

```bash
git remote set-url origin git@github.com:RobotNerd/rnfab.git
```

## Remove Kimai time tracking

The plugin no longer tracks time in Kimai. It has no time-tracking hook, no `kimai` MCP server, and no `kimai_mcp_url` option.

1. In each repo, delete the `[time_tracking]` section from `.rnfab/config.toml`, or from `.sdlc/config.toml`. Delete the header and its `url`, `project_id`, `activity_id`, and `agent_user` keys. The plugin ignores a section left behind, so a skipped step breaks nothing.

2. In each repo, delete the `KIMAI_API_TOKEN` line from `.env`. Scripts no longer read it. This command removes it:

   ```bash
   python3 -c "import pathlib; p = pathlib.Path('.env'); p.write_text(''.join(l for l in p.read_text().splitlines(True) if not l.startswith('KIMAI_API_TOKEN=')))"
   ```

3. Check the plugin's options. Claude Code may keep the old `kimai_mcp_url` value, which does no harm:

   ```bash
   claude plugin configure rnfab@rnfab
   ```

   The plugin's own options are now `kaneo_url` and `outline_url`. If either shows `(required, not set)`, save both, replacing each URL with your own:

   ```bash
   echo '{"kaneo_url":"https://kaneo.example.com","outline_url":"https://outline.example.com"}' | claude plugin configure rnfab@rnfab --values-stdin
   ```

4. Sign out of the `kimai` MCP server if you signed in to it. The plugin no longer starts it.

## Install the rnfab command

The skills and hooks now call an `rnfab` command, not scripts inside the plugin. Install it once per machine, from the GitHub repo. It needs Python 3.11 or later.

1. Install it with `pipx`:

   ```bash
   pipx install git+https://github.com/RobotNerd/rnfab
   ```

   With `uv`, run this instead:

   ```bash
   uv tool install git+https://github.com/RobotNerd/rnfab
   ```

2. Check that it is on the path:

   ```bash
   rnfab --help
   ```

3. After each plugin update, upgrade the command too:

   ```bash
   pipx upgrade rnfab
   ```

   With `uv`, run this instead:

   ```bash
   uv tool upgrade rnfab
   ```

   If `pipx` isn't available, `uv tool install` is the fallback: run the install command from step 1 again.

4. In each repo, check that the command reads the config:

   ```bash
   rnfab status
   ```

5. If a repo's `.claude/settings.json` allows `python3 */lib/notify.py *`, replace it with this entry:

   ```text
   Bash(rnfab notify *)
   ```

## Use the rnfab kaneo command

The `plan`, `groom`, and `work` skills now change Kaneo with `rnfab kaneo`, not the Kaneo MCP tools. The command reads the Kaneo API key from `.env`.

1. Upgrade the command, as in the install steps above.

2. In each repo, check that `.rnfab/config.toml` sets `project_id`, `project_slug`, `url`, and `workspace_id` under `[kaneo]`. The command reads each task by its key, and attaches labels from the workspace.

3. Check that `.env` or the environment sets `KANEO_API_KEY`, then read a task of the repo:

   ```bash
   rnfab kaneo get <project_slug>-1
   ```

   A refused key prints a message naming `KANEO_API_KEY`.

4. If a repo's `.claude/settings.json` lists the skills' commands, add this entry:

   ```text
   Bash(rnfab kaneo *)
   ```

## Use AGENTS.md for a repo's rules

The skills no longer pin a model or name Claude Code's tools. They name capabilities, mapped to each runtime's tools in `skills/capabilities.md`. Runtimes other than Claude Code read `AGENTS.md`, so a repo's rules move there. This is optional; a repo that keeps its rules in `CLAUDE.md` still works in Claude Code.

1. In each repo, move the rules to `AGENTS.md`:

   ```bash
   git mv CLAUDE.md AGENTS.md
   ```

2. Leave `CLAUDE.md` with one line, which imports `AGENTS.md`:

   ```bash
   printf '@AGENTS.md\n' > CLAUDE.md
   ```

3. Commit both files.

## Use the rnfab preflight command

`rnfab preflight <keys>` checks that a batch can run unattended, before any branch exists. It needs the `gh` command on the path and signed in.

1. Upgrade the command, as in the install steps above.

2. Check that `gh` is signed in:

   ```bash
   gh auth status
   ```

3. Check that `.env` or the environment sets `KANEO_API_KEY` and `OUTLINE_API_KEY`, and that `.rnfab/config.toml` sets `url` under `[outline]`.

4. Optionally, set the number of open agent pull requests that stops a batch. It defaults to 2, and an agent pull request is one whose branch starts with `branch_prefix`:

   ```toml
   open_pr_cap = 2
   ```

5. Run it for a task of the repo:

   ```bash
   rnfab preflight <project_slug>-1
   ```

   A passing run prints `{"ok": true}`. A failing run lists every failure and exits 1.

6. If a repo's `.claude/settings.json` lists the skills' commands, add this entry:

   ```text
   Bash(rnfab preflight *)
   ```

## Send DONE notifications and reply lines

`rnfab notify` now has a `DONE` kind, and refuses an `ASK` that has no `--reply`. Upgrade the command, as in the install steps above. Then, in any script or hook of your own that calls `rnfab notify --kind ASK`, add `--reply "<the accepted answers>"`, or the call exits 1 and sends nothing. A `--kind DONE` call needs both `--link` and `--guide-link`.

## Send a daily digest

`rnfab digest` sends one notification listing the pull requests merged in the last 24 hours, the tasks waiting on you (In Review, and open `manual` and `validation` tasks), and the tasks In Progress. With nothing to list, it sends nothing. It needs `gh` on the path and signed in, and the Kaneo and notification settings that `rnfab notify` uses.

1. Upgrade the command, as in the install steps above.

2. Preview the message without sending it:

   ```bash
   rnfab digest --dry-run
   ```

3. To send it every day, schedule `rnfab digest` from the repo's directory, for example with cron.

4. If a repo's `.claude/settings.json` lists the skills' commands, add this entry:

   ```text
   Bash(rnfab digest *)
   ```

## Add the risk tier labels

`plan` now gives each lone task and epic one tier label, and only a `tier-l` plan stops for spec approval and task review. Create the three labels once in each Kaneo workspace, in addition to the labels in the README's Kaneo setup:

* `tier-s`
* `tier-m`
* `tier-l`

Without them, `rnfab kaneo label` fails when `plan` attaches a tier.

## Let groom apply safe fixes

`groom` now applies re-ranking, moving a ready Planned task to To Do, and closing a finished epic without asking. It judges a task stale by `updated_at`, which `rnfab kaneo get` now prints, and it writes no `kept` comments. No step is needed. Old `kept` comments are harmless and can stay.

## Choose the coder and reviewer in the thread

`work` now builds tasks with no open blocker in parallel, each in its own worktree, and picks its reviewer from the request. No config or label changes. If a repo's `.claude/settings.json` lists the skills' commands, add this entry:

```text
Bash(rnfab preflight *)
```

## Review every batch with a second agent

`work` now reviews each batch with a reviewer child thread, up to 3 rounds, before it opens the pull request. Findings left open lead the pull request body, and the notification is an ASK. No config or label changes.

* To name the reviewer, end the request with `review with codex`, or another provider and model.
* With none named, `work` uses the first available provider other than the thread's own, and stops with an ASK when there is none.
* A reviewer on the thread's own provider runs only when the request names it, and the pull request body says so.
* Outside T3 Code, a reviewer on another provider can't run, and the pull request body says the cross-agent review didn't run.

## Close merged pull requests without a message

`work` now requests a pull request guide, sends DONE, and watches the pull request. In T3 Code, a failed check or a review comment starts a fix on the batch branch, and the merge runs the close steps: pull the default branch, delete the batch branch, and move the tasks, and an epic whose subtasks are all done, to done. Each task gets one comment with the pull request link, instead of a summary. No config or label changes.

* In Claude Code and Codex, which can't watch a pull request, type `merged` after merging, as before.
* The fix and close steps run `gh pr checks`, `gh pr view`, and `gh run view` outside T3 Code. Check that `gh` is signed in:

  ```bash
  gh auth status
  ```

## Let a scheduled run start the next batch

`work` now takes a tick: a run whose prompt says `tick`, such as `/rnfab:work tick, review with codex`. It runs `rnfab next-batch`, and starts a batch only when no task is In Progress, the open agent pull requests are under `open_pr_cap`, and a To Do task is ready. Otherwise it changes nothing and sends nothing. No config or label changes.

1. Upgrade the command, as in the install steps above.

2. Check it from the repo's root. It prints `{"keys": [...]}`, with an empty list and a reason when no batch would start:

   ```bash
   rnfab next-batch
   ```

3. If a repo's `.claude/settings.json` lists the skills' commands, add this entry:

   ```text
   Bash(rnfab next-batch)
   ```

## Create the T3 schedules

Three T3 Code schedules run the factory: the tick, a watchdog for coder and reviewer threads that run too long, and the daily digest. Do this once per repo, after the steps above.

1. Optionally, change the defaults. These go at the top level of `.rnfab/config.toml`, above the first `[section]`. If a key is already there, such as `open_pr_cap` from an earlier step, change its value instead of adding it again: a repeated key makes the file invalid. `rnfab` reads `open_pr_cap`; only the schedule prompts read the other two:

   ```toml
   open_pr_cap = 2
   tick_interval_minutes = 60
   worker_timeout_minutes = 60
   ```

2. If the config sets `stop_hook = true` under `[notify]`, turn it off, or the Stop hook sends a message each time a scheduled turn ends on Claude. To keep it, run the watchdog and digest threads on another provider:

   ```toml
   stop_hook = false
   ```

3. Remove any other schedule you set up for `rnfab digest`, such as a cron entry, so it isn't sent twice.

4. In T3 Code, start three threads in the repo's project, in its main checkout and not a worktree. Paste one prompt into each, from the README's [Schedules](../README.md#schedules) section: Tick, Watchdog, and Digest.

5. Check them. In any of the three threads, send:

   ```text
   List this project's scheduled tasks, with each one's schedule and next run time.
   ```

   A good result lists `rnfab tick`, `rnfab watchdog`, and `rnfab digest`.

## Use the skills from Codex or OpenCode

The skills also install into Codex and OpenCode. This is optional, and the Claude Code plugin needs no step. Follow `adapters/codex/README.md` or `adapters/opencode/README.md`, once per machine.
