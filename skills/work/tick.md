# Tick

A tick is a scheduled `work` run that starts the next ready batch, or does nothing. Its prompt says `tick` and may name the reviewer in the same words as a request, such as `/rnfab:work tick, review with codex`. The coder is the schedule thread's own agent.

## Pick

1. Run the pick command, before any other step:

   ```bash
   rnfab next-batch
   ```

   It prints `{"keys": ["<key>", ...]}` with the batch's keys in board order, or `{"keys": [], "reason": "<why>"}`.
2. With no keys, change nothing, send no notification, say the reason in one line, and end the turn. The reasons are:
   * a task is In Progress, so a batch is building
   * the open agent pull requests, those whose branch starts with `branch_prefix`, are at `open_pr_cap`
   * no To Do task is unblocked and free of the `manual` label
3. On a non-zero exit, stop with a STOP naming its error.

## Pick rule

The command takes the top To Do task, in board order, that has no open blocker, no `manual` label, and no subtasks of its own. When that task is in an epic, the batch is that epic's To Do tasks with no `manual` label, walked in board order, admitting a task only when every open blocker of it was admitted before it. A task in a blocker cycle is never admitted. Otherwise the batch is that task alone.

## Start

Run the skill's batch steps with the printed keys, from preflight on, and the reviewer the prompt names. With none named, choose it as `roles.md` says. Every stop after the pick is the same as in a batch the developer started.
