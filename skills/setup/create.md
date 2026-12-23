# Creating the files and services

## Files

Show the dry run, then run it without `--dry-run`. Each prints `N changes would be made` or `N changes made`, and exits 0.

```bash
rnfab setup files --dry-run --json '<answers>'
```

```bash
rnfab setup files --json '<answers>'
```

## Services

Pass the agreed names to both the dry run and the approved run.

The dry run exits 1 when a key is missing from `.env`, even if it also prints `nothing to create`. Name the key, wait until the developer has added it, and rerun the dry run until it exits 0. Then show it, and wait for a yes.

```bash
rnfab setup services --dry-run --project-name "<project name>" --collection-name "<collection name>"
```

After the yes, run it without `--dry-run`. It prints `N changes made`, and exits 0.

```bash
rnfab setup services --project-name "<project name>" --collection-name "<collection name>"
```
