# Creating the files and services

A command that fails exits 1 and prints `error: <reason>` on stderr. Fix the cause, and rerun the same command.

## Files

The answers are a JSON object of config keys, such as `kaneo.project_slug`, `kaneo.workspace_id`, `kaneo.url`, `outline.url`, `test_command`, `lint_command`, and `format_command`. Show the dry run, then run it without `--dry-run`. Each prints `{"changes", "dry_run", "message"}` and exits 0. The message is `N changes would be made`, `N changes made`, or `nothing to change`. When the dry run says `nothing to change`, skip the second command.

```bash
rnfab setup files --dry-run --json '<answers>'
```

```bash
rnfab setup files --json '<answers>'
```

An error that names a missing answer needs the developer: ask for it.

## Services

Pass the agreed names to both the dry run and the approved run. Show the dry run, and wait for a yes. It prints the same JSON, with the message `nothing to create`, `N changes would be made`, or `N changes made`, and exits 0.

```bash
rnfab setup services --dry-run --project-name "<project name>" --collection-name "<collection name>"
```

It exits 1 on two kinds of error. Tell them apart by the key the message names:

- **A config key**, such as `kaneo.workspace_id isn't set` or `Kaneo has no project with the id ... (kaneo.project_id)`. For a key that is unset or blank, pass the answer to `rnfab setup files` and rerun. For an id that is wrong, name it, and wait for the developer to fix it.
- **An env key**, such as `KANEO_API_KEY is not set`. It exits 1 even when it also prints `nothing to create`. Name the key, wait until the developer has added it to `.env`, and rerun.

Rerun the dry run until it exits 0. After the yes, run it without `--dry-run`. Skip it only when the dry run said `nothing to create` and the config already sets `kaneo.project_id`, `kaneo.workspace_id`, and `outline.collection_id`: a dry run lists no id it would save, so an empty id is saved only by the real run. It prints `N changes made`, and exits 0. An error part way is safe to rerun: each id is saved as soon as it is known.

```bash
rnfab setup services --project-name "<project name>" --collection-name "<collection name>"
```
