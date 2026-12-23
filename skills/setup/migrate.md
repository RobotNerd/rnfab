# Migrating an existing project

Before any change, stop if a batch is in flight:

```bash
rnfab board --status in-progress,in-review
```

It prints one line per task, and nothing when none is open. Stop when any task prints.

```bash
gh pr list --state open
```

Stop when a pull request is open on a branch starting with the config's `branch_prefix`. Name the task or pull request, and wait until the batch is merged or closed.

## A config with `stop_hook = false`

Ask whether it was off only because of scheduled runs, which are removed. Set `stop_hook` in the `[notify]` section of `.rnfab/config.toml` to `true` only when the developer agrees. Otherwise leave it.
