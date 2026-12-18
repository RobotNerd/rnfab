# Roles, coder brief, and merging

## Roles

The developer chooses them in the thread, never in config or on tasks. The recipes, and any role the request names, are the developer's explicit request for those models, so a tool that allows a model only on request may set one.

* **Orchestrator:** the thread's own model. It plans, starts and merges the coder threads, and reads only their summaries.
* **Coder:** the model every coder thread starts on, through the start-a-child-thread capability. That covers each task, and each fix for a conflict, a failed check, a review finding, or a review comment. The orchestrator edits code itself only for a fix of a few lines.
* **Reviewer:** the model the review loop's reviewer thread starts on.

### Recipes

A recipe is a set of the three roles. They name model families, not versions: use the newest version of the family that the list-providers capability shows. The list can be partial: search it for a family it doesn't show, and only a family the search doesn't find is unavailable.

| Orchestrator | Coder | Reviewer |
|--------------|-------|----------|
| Claude Opus | Claude Sonnet | Codex Astra |
| Codex Astra | Codex Sol | Claude Opus |

### Naming a role

A request names a role by model or by provider, such as `code with sonnet, review with codex`. A provider alone means the model that has that role for that provider in the recipes: reviewer Codex Astra or Claude Opus, coder Claude Sonnet or Codex Sol. A provider with no model for that role there, such as OpenCode, is an ASK offering to name one, never its first listed model. A named role replaces that role only. The request names no orchestrator: it is always the thread's model.

### Choosing

Run the first case below that fits, after the board check and before any branch. Each ends in one outcome; the roles a case doesn't set come from the case that fits.

1. **Recorded roles.** The batch's first task has a `Roles:` comment: reuse the newest one's coder and reviewer, and ignore its orchestrator. A comment from before orchestrators, as `Roles: coder X, reviewer Y`, works the same way. A role the request names replaces it. `reviewer none` isn't reused: choose the reviewer again by cases 2 to 6, as if the request named the recorded coder.
2. **Both named.** The request names a coder and a reviewer: use them.
3. **Exact match.** A recipe's orchestrator is the thread's model: use that recipe.
4. **Thread on a coder.** The thread's model is a recipe's coder, and the request names no coder: stop with an ASK.
5. **One recipe on the provider.** Exactly one recipe's orchestrator is on the thread's provider: use that recipe.
6. **No fit.** Any other thread, including one with several recipes on its provider: stop with an ASK.

### Checking the result

A role named by the request or a `Roles:` comment is *named*; one from a recipe is *the recipe's*. In T3, a model is unavailable when the provider list lacks it. Outside T3, the list covers at most the session's own provider, so these rules replace the T3 ones: a model is usable when the runtime can start a child on it, and can't be started when the runtime can't set a model or reach its provider.

| Role | In T3 | Outside T3 |
|------|-------|------------|
| Recipe's coder, unavailable or can't start | ASK | The session's model, said in the body |
| Named coder, unavailable or can't start | ASK | ASK |
| Recipe's reviewer, unavailable or on the coder's provider | The first provider other than the coder's, in the order Codex, Claude, OpenCode, whose model for the role is in the recipes and available; reaching OpenCode, or none, is an ASK | Reviews if it can start, which may include another provider in OpenCode; otherwise no review loop, said in the body |
| Named reviewer, unavailable or can't start | ASK | ASK |
| Named reviewer on the coder's provider | Reviews, said in the body | Reviews, said in the body |

Every ASK lists its choices, each as a coder and a reviewer: for each recipe, its coder and reviewer, and its reviewer with the thread's own model as the coder. It also says the request can name roles. Say what was unavailable or unclear.

* **Mid-batch:** a later message naming a role, such as `use claude for review`, replaces that role for the rest of the batch, and the coder threads after it, by the rules above. Update the comment.
* **Record:** one comment on the batch's first task, in the form `Roles: orchestrator <provider family>, coder <provider family>, reviewer <provider family>`, with the model each role runs on. A model with no family is recorded by its id. `reviewer none` means the review was skipped, not a reviewer. On resume, a new comment is only for a role the request changed, or a reviewer found after `none`.

### Pull request body

* The orchestrator, coder, and reviewer.
* A reviewer on the coder's provider, a coder that fell back to the session's model, and a review that didn't run, each said so.
* A mix of the three that isn't a recipe row, as a table row ready to paste into the Recipes table, since a project's copy of this file is overwritten by updates.

## Coder brief

Tell each coder child thread the task key, and to:

* set the task to in-progress with `rnfab kaneo set-status`, and implement it to its acceptance criteria and testing strategy
* follow `AGENTS.md` and the commit conventions, and read a `docs/guidelines/` file only when a step needs it
* run the repo's checks (`test_command`, `lint_command`, `format_command`), fixing and re-running until they pass, at most `quality_gate_attempts` times
* run every long, remote, or network command with a timeout, and never a command that waits for terminal input
* commit with the task key in the message, and never push
* never ask the developer; return a blocker instead
* return at most five lines: what changed, the checks' result, the commit, and any blocker or follow-up

## Batch checks

On the batch branch, run the repo's checks (`test_command`, `lint_command`, `format_command`), then the reference check:

```bash
rnfab reference-check
```

A passing run prints nothing and exits 0.

## Merging

* Merge in the batch branch's own checkout, one merge at a time, and merge each finished coder branch before starting a task it blocks.
* On a conflict, leave the merge in progress, and start no other merge. Start a new coder thread in that same checkout, not a new worktree, with the conflicting branch named, to resolve it and commit the merge. If it couldn't resolve it, the merge is still uncommitted: abort it with `git merge --abort`, and stop with an ASK naming the files. Once the merge is committed, run the checks; if they fail, a coder thread fixes them on the batch branch, at most `quality_gate_attempts` times, then stop as the skill's quality-gate rule says.
* **Resume:** a task is merged when a commit on the batch branch, and not on the default branch, has exactly its key as the commit scope, as in `feat(<key>): ...`. A key only mentioned in a message, or the prefix of a longer key, doesn't count. Move a merged task to in-review if it isn't there, and never start it again. A task in in-review with no such commit is lost: stop with an ASK naming it.
