# Reading the first doctor run

Every problem needs a fix. A warning is **actionable** or **advisory**, by its `check`.

**Actionable.** Setup fixes these:

- `guideline-review`: unreviewed guideline sections. Step 7 decides each.
- `settings-allow`: an entry missing from, or stale in, the allow list of `.claude/settings.json`. `rnfab setup files` fixes it.

**Advisory.** Leave these alone, and list them in the pull request, or in the closing message when there is none. Show a machine warning's `fix`, and run it only when the developer asks.

- `kaneo-columns`: an extra column, which the developer may use by hand.
- `unread-keys`, `env-retired-key`, `env-tracked`: the developer's own config and `.env`.
- `gh`, `node`, `install-version`, `install-behind`, `plugin`, `plugin-option`, `codex-mcp`, `opencode-mcp`: the machine.

The repo is up to date when no problem and no actionable warning remains, and no file changed.
