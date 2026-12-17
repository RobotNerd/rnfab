---
name: work
description: Implements a batch of Kaneo To Do tasks on one branch and opens one pull request for it. Use when the developer asks to work, implement, build, or do one or more tasks by key, to start or resume a batch, or says "merged" after merging a batch's pull request.
allowed-tools: Bash(rnfab board*), Bash(rnfab kaneo *), Bash(rnfab notify *), Bash(rnfab preflight *)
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
- the next step is destructive or outward-facing, other than pushing the batch branch and opening its pull request

## Batch

Roles, the coder brief, and the merge rules are in `roles.md`; read it first.
1. Run preflight, with the batch's keys, before any branch exists. On failure, stop with an ASK listing every failure.

   ```bash
   rnfab preflight <key> [<key>...]
   ```
   It prints `{"ok": true}` when every check passes.
2. Choose the roles, per `roles.md`: the coder is the thread's own agent, and the reviewer is the one the request names, else the first available provider other than the coder's. With none, stop with an ASK. A later message naming a reviewer changes it for the rest of the batch. Record both in a comment on the batch's first task; a resumed batch reuses the comment's roles unless the request names others.
3. Read the board, and find each task in the batch by its key. Skip tasks already in in-review or done. Stop, listing each problem, if any other task isn't in To Do or In Progress, or is blocked by a task that's outside the batch or later in it. A task missing from the board is done or archived; read it by number to tell which.
4. Branch: `<branch_prefix><number of the first task>-<short slug>`. If it exists locally or on the remote, check it out. Otherwise fetch, then branch from the up-to-date default branch.
5. Start a coder child thread, in its own worktree off the batch branch, for each remaining task with no open blocker in the batch, all at once, with the brief in `roles.md`. A task starts only after its blockers have merged into the batch branch.
6. As each coder finishes, check its commit exists, then merge its branch into the batch branch. A conflict goes to a new coder thread, and stops with an ASK if it isn't resolved. Move the task to in-review with a comment: what changed, and any follow-up. On a blocker, stop. Start the tasks it unblocked.
7. After the last task and passing checks, run the review loop in `review.md`, on the chosen reviewer's provider, before the pull request opens: at most 3 rounds, each started by an `important` finding, never by a nit.
8. Push the branch and open one pull request (the open-a-pull-request capability), unless one is open. Its title says what the batch does; its body lists each task's key and title with a line on what changed, led by what `review.md` says. Then send DONE, with the guide from the link-a-pull-request-guide capability: `rnfab notify --skill work --kind DONE --text "<what the batch did>" --link "<PR url>" --guide-link "<guide url>"`, and stop. With findings still open, send ASK naming them instead.

## Merged

When the developer says "merged":

1. Check the pull request is merged. If not, stop.
2. Check out the default branch, pull, delete the batch branch, and `git fetch --prune`.
3. Move every task in the batch to done.
