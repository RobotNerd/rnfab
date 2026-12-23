# Migrate from sdlc-llm to rnfab

The GitHub repo, the plugin, its marketplace, and the per-repo config folder were renamed from `sdlc-llm` to `rnfab`.
Until a repo moves its config, the plugin falls back to `.sdlc/config.toml`. When both folders hold a config, `.rnfab/config.toml` wins.

This guide keeps the steps done once per machine. For each repo, run the `setup` skill after them. `rnfab setup files` and `rnfab setup services` make the repo's changes, and `rnfab doctor` reports what is left. See the `Setup` section of the README.

Each later change that needs a machine step adds it to this guide.

## Rename the plugin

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

## Update each repo

In each repo, start the `setup` skill: `/rnfab:setup` in Claude Code, `$rnfab:setup` in Codex, or `@setup` in OpenCode. It makes these changes, and `rnfab doctor` reports any it didn't make:

* Moves `.sdlc/` to `.rnfab/`, scratch files included, and changes the `.gitignore` line and `throwaway_test_dir` to match. `rnfab setup files` does it.
* Deletes the `[time_tracking]` section, `tick_interval_minutes`, and `worker_timeout_minutes` from the config. `rnfab setup files` does it, and `rnfab doctor --files` reports each as a retired setting.
* Removes `KIMAI_API_TOKEN` from `.env.example`. `rnfab setup files` does it. It never changes `.env`, so `rnfab doctor --files` warns, naming the key and never its value, when `.env` still sets it. Delete the line yourself.
* Moves a repo's rules from `CLAUDE.md` to `AGENTS.md`, and leaves `CLAUDE.md` with the one line `@AGENTS.md`. The skill does it.
* Checks that the config sets the Kaneo and Outline keys the commands read. `rnfab doctor --files` reports each missing one.
* Checks that `.env` sets `KANEO_API_KEY` and `OUTLINE_API_KEY`. `rnfab doctor --kaneo` and `rnfab doctor --outline` report a key that is missing or refused, once the repo's service ids are set. Before then, the skill's dry run of `rnfab setup services` fails naming the missing key, and the skill waits while you add it to `.env`.
* Adds the commands the skills run to the allow list in the repo's `.claude/settings.json`, and removes the entries for commands that are gone. `rnfab setup files` does it, and `rnfab doctor --files` reports each entry it would change. A repo with no allow list is left as it is.
* Asks whether to set `stop_hook` back to `true` under `[notify]`, when the config has `false`. The skill does it.
* Checks that no batch is in flight before it changes the repo. The skill does it.
* Creates the `tier-s`, `tier-m`, and `tier-l` labels in the Kaneo workspace. `rnfab setup services` does it.
* Adds the guideline docs and sections a repo lacks. The skill reviews each with you, one section at a time.

## Point a clone at the renamed repo

GitHub redirects the old name, but a clone of the plugin's repo should use the new one:

```bash
git remote set-url origin git@github.com:RobotNerd/rnfab.git
```

## Remove Kimai time tracking

The plugin no longer tracks time in Kimai. It has no time-tracking hook, no `kimai` MCP server, and no `kimai_mcp_url` option. The `setup` skill removes the `[time_tracking]` section from each repo's config.

1. Check the plugin's options. Claude Code may keep the old `kimai_mcp_url` value, which does no harm:

   ```bash
   claude plugin configure rnfab@rnfab
   ```

   The plugin's own options are now `kaneo_url` and `outline_url`. If either shows `(required, not set)`, save both, replacing each URL with your own:

   ```bash
   echo '{"kaneo_url":"https://kaneo.example.com","outline_url":"https://outline.example.com"}' | claude plugin configure rnfab@rnfab --values-stdin
   ```

2. Sign out of the `kimai` MCP server if you signed in to it. The plugin no longer starts it.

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

## Use the rnfab kaneo and rnfab preflight commands

The `plan`, `groom`, and `work` skills change Kaneo with `rnfab kaneo`, not the Kaneo MCP tools, and `work` runs `rnfab preflight` before a batch. Upgrade the command, as in the install steps above. Then check this machine, which includes `gh` being signed in:

```bash
rnfab doctor --machine
```

Each repo's config and keys are checked by `rnfab doctor`, which the `setup` skill runs. `open_pr_cap` is optional, and the README's `Config keys` section describes it.

## Allow the rnfab commands in your user settings

A repo's `.claude/settings.json` is updated by `rnfab setup files`. Where your user settings list the commands the skills run, add these entries:

* `Bash(rnfab kaneo *)`
* `Bash(rnfab notify *)`
* `Bash(rnfab preflight *)`

Delete an entry that allows `python3 */lib/notify.py *`, `rnfab next-batch`, or `rnfab digest *`.

## Send DONE notifications and reply lines

`rnfab notify` now has a `DONE` kind, and refuses an `ASK` that has no `--reply`. Upgrade the command, as in the install steps above. Then, in any script or hook of your own that calls `rnfab notify --kind ASK`, add `--reply "<the accepted answers>"`, or the call exits 1 and sends nothing. A `--kind DONE` call needs both `--link` and `--guide-link`.

## Let groom apply safe fixes

`groom` now applies re-ranking, moving a ready Planned task to To Do, and closing a finished epic without asking. It judges a task stale by `updated_at`, which `rnfab kaneo get` now prints, and it writes no `kept` comments. No step is needed. Old `kept` comments are harmless and can stay.

## Choose the coder and reviewer in the thread

`work` now builds tasks with no open blocker in parallel, each in its own worktree, and picks its reviewer from the request. No config or label changes.

## Review every batch with a second agent

`work` now reviews each batch with a reviewer child thread, up to 3 rounds, before it opens the pull request. Findings left open lead the pull request body, and the notification is an ASK. No config or label changes.

* To name the reviewer, end the request with `review with codex`, or another provider and model.
* With none named, `work` uses the reviewer of its recipe, or the first available provider other than the coder's when that one is unavailable, and stops with an ASK when there is none.
* A reviewer on the coder's own provider runs only when the request names it, and the pull request body says so.
* Outside T3 Code, a reviewer on another provider can't run, and the pull request body says the cross-agent review didn't run.

## Close merged pull requests without a message

`work` now requests a pull request guide, sends DONE, and watches the pull request. In T3 Code, a failed check or a review comment starts a fix on the batch branch, and the merge runs the close steps: pull the default branch, delete the batch branch, and move the tasks, and an epic whose subtasks are all done, to done. Each task gets one comment with the pull request link, instead of a summary. No config or label changes.

* In Claude Code and Codex, which can't watch a pull request, type `merged` after merging, as before.
* The fix and close steps run `gh pr checks`, `gh pr view`, and `gh run view` outside T3 Code. Check that `gh` is signed in:

  ```bash
  gh auth status
  ```

## Remove the scheduled runs

Earlier versions ran three T3 Code schedules, `rnfab tick`, `rnfab watchdog`, and `rnfab digest`, and the commands `rnfab next-batch` and `rnfab digest`. They are gone: `work` no longer takes a tick, and `rnfab notify` refuses the `DIGEST` kind. Do this once per machine that set them up. Skip it where none were. `rnfab setup files` deletes `tick_interval_minutes` and `worker_timeout_minutes` from each repo's config, and the `setup` skill asks whether to set `stop_hook` back to `true`.

1. In T3 Code, in each project that had them, delete the three schedules. Send this in any thread of the project:

   ```text
   List this project's scheduled tasks. Delete the ones titled `rnfab tick`, `rnfab watchdog`, and `rnfab digest`, and leave the rest. Then list the tasks again.
   ```

   A good result: the second list has none of the three.

2. Remove any cron entry, or other schedule, that runs `rnfab digest`. List the entries, and delete the line:

   ```bash
   crontab -l
   ```

3. Check that the commands are gone. Each of these should exit non-zero with `unknown command`:

   ```bash
   rnfab next-batch
   ```

   ```bash
   rnfab digest
   ```

4. Check that nothing still calls them. In T3 Code, list the project's scheduled tasks, and in a terminal, list the cron entries:

   ```bash
   crontab -l
   ```

   A good result: no schedule or entry runs `rnfab tick`, `rnfab watchdog`, `rnfab digest`, or `rnfab next-batch`.

## Code on a smaller model than the thread's

`work` now splits the thread's model, which orchestrates, from the coder threads, which run on a smaller model from the recipes in `skills/work/roles.md`: Claude Opus orchestrates, Claude Sonnet codes, and Codex Astra reviews; or Codex Astra orchestrates, Codex Sol codes, and Claude Opus reviews. No config or label changes.

* `work` picks the recipe for the thread's model, and stops with an ASK before any branch when none fits.
* To change a role, name it in the request, such as `code with sonnet, review with codex`.
* The `Roles:` comment now names the orchestrator too. A batch resumed from an older comment keeps its coder and reviewer.
* In a repo, `skills/work/roles.md` is an installed copy that updates overwrite. When a batch uses a mix that isn't a recipe, its pull request body gives a row to add by hand.
* Where a runtime can't start a recipe's coder, the coder uses the session's model, and the pull request body says so. A coder the request names that it can't start is an ASK. `skills/capabilities.md` lists each runtime.

## Use the skills from Codex or OpenCode

The skills also install into Codex and OpenCode. This is optional, and the Claude Code plugin needs no step. Follow `adapters/codex/README.md` or `adapters/opencode/README.md`, once per machine.
