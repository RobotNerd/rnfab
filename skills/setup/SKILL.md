---
name: setup
description: Configures a repo for rnfab, or brings a configured one up to date. Use when the developer asks to set up, configure, install, update, upgrade, or migrate a repo for rnfab, or when doctor or a session start reports setup problems.
allowed-tools: Bash(rnfab board*), Bash(rnfab doctor*), Bash(rnfab guidelines *), Bash(rnfab notify *), Bash(rnfab setup *), Bash(gh pr list*), Bash(git status*), Bash(git switch *), Bash(git add *), Bash(git commit *), Bash(git push *)
---

# setup

Makes the repo's files, Kaneo project, and Outline collection match what `rnfab doctor` expects, then opens one pull request from the branch `rnfab-setup`. The repo's answers are in `.rnfab/config.toml`. Tool names for capabilities, such as running a command and opening a pull request, are in `../capabilities.md`.

## Hard rules

- Never read `.env`, and never ask for a secret in chat. The developer adds keys to `.env` themselves; only commands read it.
- Create nothing in Kaneo or Outline, and upgrade nothing, before the developer agrees to the list shown. In an existing project or collection, delete and rename nothing.
- Stage files by name, never all at once. The `.gitignore` lines come before any `.env`, so `git add` can't pick it up.
- Change a guideline section only by the recorded decision: **take** the default, **merge** the improvement and keep the repo's wording, or **keep** the repo's section. Never overwrite the repo's own wording unasked.
- Run each `rnfab` command alone, in its own command block, with nothing chained to it.

## Stop

To stop, run the notify script, then say what you need, and end your turn. With no keys to send with yet, ask in chat only:

```bash
rnfab notify --skill setup --kind <ASK or STOP> --text "<what's needed>" --reply "<the accepted answers, such as yes or no>"
```

Stop when:

- the first doctor run has no problems and no warnings: say the repo is up to date, and change nothing. A run resumed on `rnfab-setup` never exits here
- a machine problem needs a command: show it, and run it only after the developer agrees. A skills upgrade needs a new session, so stop after it
- there are uncommitted changes other than this run's own on `rnfab-setup`, or no first commit
- a batch is in flight in a migrated project, or a key is missing from `.env`: name it, and wait until it's fixed or added
- the dry run of `rnfab setup services` is shown: wait for a yes
- a guideline section needs a decision: ask for each, recommending one answer. Required sections come first and can't be skipped
- the check commands, or the repo's own `architecture.md` and `code-style.md`, are unclear: propose, and wait
- test notifications were sent: wait for the developer to confirm each channel's arrival

## Steps

1. **Check.** Run `rnfab doctor`; it prints JSON with `ok`, `problems`, and `warnings`, each with its fix. With only a `guideline-review` warning, go to step 7.
2. **Branch.** Create `rnfab-setup`, or continue on it when a run stopped partway.
3. **Migrate.** For a repo with an existing project, follow `migrate.md` before any change.
4. **Interview.** In chat, ask only for what the repo and its config don't answer. Propose the slug, the project and collection names, and the test, lint, and format commands found in the build files.
5. **Files.** Follow `create.md`. Move the rules in `CLAUDE.md` to `AGENTS.md`, so `CLAUDE.md` only imports it.
6. **Services.** Follow `create.md`, with the names agreed in the interview.
7. **Guidelines.** List the unreviewed sections; it prints them as JSON. For each, show the change, decide, edit the doc, then record it. Offer to draft a missing `architecture.md` or `code-style.md` from the repo's code.

   ```bash
   rnfab guidelines list
   ```

   ```bash
   rnfab guidelines record <doc> <section> <take|merge|keep>
   ```

8. **Verify.** Follow `verify.md`. Setup is finished only when it all passes.
9. **Deliver.** Make one commit of the changed files by name. With a remote, push `rnfab-setup` and open one pull request listing what changed. With no remote, stop at the commit. The developer merges.
