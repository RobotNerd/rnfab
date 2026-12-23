# Migrating an existing project

Run both checks before any change. A command that fails stops the skill: name the error, and wait.

First, stop if a batch is in flight. It prints one line per open task and exits 0, or prints nothing when none is open. Stop when any task prints.

```bash
rnfab board --status in-progress,in-review
```

Then, with a git remote, check the open pull requests. Skip this check when `git remote` prints nothing, as in a local-only repo. It prints one line per open pull request and exits 0, or prints nothing when none is open. Stop when a pull request is open on a branch starting with the config's `branch_prefix`. Name the task or pull request, and wait until the batch is merged or closed.

```bash
gh pr list --state open
```

## A config with `stop_hook = false`

Ask now whether it was off only because of scheduled runs, which are removed, and keep the answer. Don't edit the config yet: the `Files` step moves a legacy `.sdlc/` config, and refuses when `.rnfab/config.toml` already exists. After that step, set `stop_hook` in the `[notify]` section of `.rnfab/config.toml` to `true` only when the developer agreed. Otherwise leave it.
