# Reading the first doctor run

Every problem needs a fix. A warning is **actionable** or **advisory**, by its `check`.

**Actionable.** Setup fixes these:

- `guideline-review`: unreviewed guideline sections. Step 7 decides each.
- `settings-allow`: an entry missing from, or stale in, the allow list of `.claude/settings.json`. `rnfab setup files` fixes it. When the warning is still there after the files step, as with an unreadable `.claude/settings.json`, setup can't fix it: name the `settings-allow` warning, and stop for the developer.

**Advisory.** Leave these alone, and list them in the pull request, or in the closing message when there is none. Show a machine warning's `fix`, and run it only when the developer asks.

- `kaneo-columns`: an extra column, which the developer may use by hand.
- `unread-keys`, `env-retired-key`, `env-tracked`: the developer's own config and `.env`.
- `gh`, `node`, `install-version`, `install-behind`, `plugin`, `plugin-option`, `codex-mcp`, `opencode-mcp`: the machine.

Doctor doesn't detect every file migration, such as a `.sdlc` path in `throwaway_test_dir`, `KIMAI_API_TOKEN` in `.env.example`, or the old plugin prefix in the allow list. So before declaring the repo up to date, run the files dry run with no answers. On a configured repo it needs none, prints `{"changes", "dry_run", "message"}`, and exits 0. Its message is `nothing to change` or `N changes would be made`. When it lists changes, or exits 1, continue to the files step.

```bash
rnfab setup files --dry-run
```

The repo is up to date when no problem and no actionable warning remains, the dry run says `nothing to change`, and no file changed.
