---
name: groom
description: Reviews the project's Kaneo backlog and proposes fixes. Use when the developer asks to groom, refine, tidy, triage, or review the backlog, to find blocked, stale, or under-specified tasks, or to check what's ready to work on.
allowed-tools: Bash(rnfab board*), Bash(rnfab kaneo *), Bash(rnfab notify *), Bash(rnfab validate *)
---

# groom

Reviews the open tasks, applies the safe fixes, and proposes the risky ones in one numbered list, making only the ones the developer confirms. The Kaneo project is in `.rnfab/config.toml`. A task's key is `<project_slug>-<number>`.

## Hard rules

- Apply a safe fix without asking: re-ranking a blocked order, moving a ready Planned task to To Do, and closing a finished epic. Every other change needs a confirmed answer; an unanswered or declined proposal changes nothing.
- Read task rules only from `docs/guidelines/task-style.md`.
- Change Kaneo only with `rnfab kaneo`, never with the Kaneo tools. Its commands take a task key and print the task as JSON: `get`, `set-status`, `comment`, `label`, `relate`, `create`, `position`, and `describe`. `rnfab kaneo --help` lists their arguments. Setting one task's position leaves the others alone, so re-ranking renumbers the whole column.

## Stop

To stop, run the notify script, then say what you need, and end your turn. Every `ASK` passes `--reply`, listing the answers the developer can give in one line:

```bash
rnfab notify --skill groom --kind <ASK or STOP> --text "<what's needed>" --reply "<the accepted answers, such as yes, no, or skip>"
```

## Review

Read the board with the board script. It prints one line per open task, in board order: key, status, title, labels, open blockers, and id.

```bash
rnfab board
```

Then read each to-do and Planned task, with its comments, using `rnfab kaneo get <key>`. Then find:
1. **Blocked chains:** each to-do task with an open blocker, as a chain written blocker first, such as `KEY-10 → KEY-11`. For information only.
2. **Manual tasks:** each open task with the `manual` label, with the count and keys of the open tasks it blocks, directly or through a chain, each counted once. Highest count first. For information only; none if no open task has the label.
3. **Blocked order:** a to-do task ranked above its own blocker. Safe: move each blocker up to just above the first task that needs it.
4. **Stale tasks:** a to-do or Planned task, not `deferred`, whose `updated_at` is more than 30 days ago. Choices: archive as `wont-do`, keep, or re-rank. Keeping it updates it, with no comment.
5. **Under-specified tasks:** run the draft validator once on every to-do and Planned task, then read each against `task-style.md`'s judgment rules. A `needs-refinement` comment is open unless a later comment starts with `refined`. Choices: refine it now, or leave it flagged. Pass the draft as JSON on one line in single quotes, each `'` in it written as `\u0027`:

   ```bash
   rnfab validate --json '<draft>'
   ```

6. **Ready tasks:** a Planned task that isn't under-specified, deferred, or an epic. Safe: move it to the end of To Do.
7. **Deferred tasks:** each `deferred` task. Choices: promote it to a full task in Planned, keep it, or archive it as `wont-do`.
8. **Finished epics:** an epic whose subtasks are all done or archived. Safe: move it to done. Publish nothing.

## Apply and propose

Apply the safe fixes first. Then write one reply: the blocked chains, the manual tasks list, the safe fixes listed as applied, then every risky proposal (archiving, refining, promoting a deferred task, and the stale choices) in one numbered list with its choices, recommended first. Stop; the developer answers by number.

Then apply only the confirmed answers, and report each change:

- **Re-rank or move to To Do:** set the status first, then renumber the column's positions in the new order.
- **Archive as `wont-do`:** add the `wont-do` label and a comment with the reason, then set the status to `archived`.
- **Keep:** touch the task so its update date moves, such as re-setting its status. Add no comment.
- **Refine:** ask for what's missing, rewrite the description by `task-style.md`, and run the validator until it passes. Then add a comment starting with `refined`.
- **Leave flagged:** add a `needs-refinement` comment listing the problems, unless an open one exists.
