---
name: work
description: Implements a batch of Kaneo To Do tasks on one branch and opens one pull request for it. Use when the developer asks to work, implement, build, or do one or more tasks by key, to start or resume a batch, says "merged" after merging a batch's pull request, or a scheduled run asks for a tick.
allowed-tools: Bash(rnfab board*), Bash(rnfab kaneo *), Bash(rnfab next-batch), Bash(rnfab notify *), Bash(rnfab preflight *), Bash(rnfab reference-check)
---

# work

Implements the given tasks, one child thread per task, in parallel where unblocked, and stops only on a real blocker. The Kaneo project and repo settings are in `.rnfab/config.toml`. The repo's rules are in `AGENTS.md`, and its guidelines are in `docs/guidelines/`.

## Hard rules

- Never push to the default branch, and never merge a pull request. The developer merges.
- Each task is implemented in a fresh child thread. Keep only its summary; don't read its diff into this session. Tool names for capabilities such as child threads, providers, and pull requests are in `../capabilities.md`.
- Kaneo is the batch's state. Read it before acting, so a new session resumes where the last one stopped.
- A flaky test fails and then passes, or the reverse, with no code change between runs. Rewrite one the task wrote or changed to be deterministic before the pull request opens. For one the task didn't touch, or when the right fix is unclear, stop and ask the developer. Never rerun it until green, skip it, or loosen it, and add no extra suite runs to find flaky tests.
- Change Kaneo only with `rnfab kaneo <command> <key>`, never with the Kaneo tools; `rnfab kaneo --help` lists the commands. Read the board only with `rnfab board`. It prints one line per open task: key, status, title, labels, open blockers, and id.

## Stop

To stop, run the notify script, then say what you need, and end your turn:

```bash
rnfab notify --skill work --kind <ASK or STOP> --task <key> --text "<what's needed>" --reply "<the accepted answers, such as a, b, or c>" --link "<task or PR url>"
```

Use `ASK` for a question and `STOP` for anything else. Every `ASK` passes `--reply`, listing the answers the developer can give in one line; without it the command exits 1 and sends nothing. Stop when:

- a task is blocked by an open task outside the batch, or later in it: stop before any work, so the developer can revise the batch
- a task's checks still fail after `quality_gate_attempts` honest fixes
- a decision is the developer's: an unclear criterion, a design choice, or a task that can't be done as written
- a task in the batch has the `manual` label: stop before any work, naming each, with no branch created and no task changed
- a task has a manual test marked `[blocks merge]`: commit it, push, open the pull request, then stop with where its steps are
- the next step is destructive or outward-facing, other than pushing the batch branch, opening its pull request, and the checked branch deletion in `close.md`

## Batch

Roles, the coder brief, and the merge rules are in `roles.md`; read it first.
1. Run preflight, with the batch's keys, before any branch exists; if the batch branch already has an open pull request, follow the resume steps at the top of `close.md` instead. On failure, stop with an ASK listing every failure.

   ```bash
   rnfab preflight <key> [<key>...]
   ```
   It prints `{"ok": true}` when every check passes.
2. Read the board, and find each task in the batch by its key. Skip tasks already in in-review or done. Stop, listing each problem, if any other task isn't in To Do or In Progress, or is blocked by a task that's outside the batch or later in it. A task missing from the board is done or archived; read it by number to tell which.
3. Choose the roles, per `roles.md`, and record them in a comment on the batch's first task. A resumed batch reuses the recorded roles unless the request names others.
4. Branch: `<branch_prefix><number of the first task>-<short slug>`. If it exists locally or on the remote, check it out. Otherwise fetch, then branch from the up-to-date default branch.
5. Start a coder child thread, in its own worktree off the batch branch, with the brief in `roles.md`, all at once, for each remaining task whose blockers in the batch have all merged into the batch branch. A task with a commit already on the batch branch is merged, per `roles.md`: never start it again.
6. As each coder finishes, check its commit exists, then merge its branch into the batch branch, by the merge rules in `roles.md`. Move the task to in-review, with no comment; keep what changed and any follow-up for the pull request body. On a blocker, stop. Start the tasks it unblocked.
7. After the last task, run the batch checks in `roles.md` on the batch branch, fixing until they pass, at most `quality_gate_attempts` times. Then run the review loop in `review.md` before the pull request opens.
8. Push the branch, open one pull request, request its guide, send DONE, and watch it, as `close.md` says. With an `important` finding still open after the loop, send the ASK in `review.md` instead of DONE.

## Watch and close

Read `close.md` first. A failed check or a new review comment on the watched pull request starts a coder fix on the batch branch. The merge, or the developer saying "merged" on a runtime with no watch, runs its close steps: pull the default branch, delete the batch branch, move the tasks to done, and move an epic to done with its last open subtask.

## Tick

A scheduled run whose prompt says `tick`, such as `/rnfab:work tick, review with codex`, reads `tick.md` first. With a task In Progress, the open agent pull requests at `open_pr_cap`, or no unblocked, non-manual To Do task, it changes nothing, sends no notification, and ends the turn. Otherwise it runs the batch steps on the top unblocked, non-manual To Do tasks of one epic, or the top lone task, with the reviewer the prompt names.
