# Roles, coder brief, and merging

## Roles

The developer chooses them in the thread, never in config or on tasks.

* **Coder:** the agent the thread runs on. Child threads inherit its provider, model, and options; in T3 Code, `delegate_task` does so when its `target` is left to default.
* **Reviewer:** the one the request names, such as `review with codex` or `review with claude opus`. With none named, the first available provider other than the coder's, in the order Codex, Claude, OpenCode. List the available providers and models with the list-providers capability. With none available, stop with an ASK, unless the request names the coder's own provider: then use it, and say so in the pull request body.
* **Mid-batch:** a later message naming a reviewer, such as `use claude for review`, replaces it for the rest of the batch. Update the comment.
* **Record:** one comment on the batch's first task, in the form `Roles: coder <provider model>, reviewer <provider model>`. On resume, read the first task's comments, and reuse the newest `Roles:` comment unless the request names others.
* **Outside T3:** the reviewer on another provider needs T3. Without it, say in the pull request body that the cross-agent review didn't run.

## Coder brief

Tell each coder child thread the task key, and to:

* set the task to in-progress with `rnfab kaneo set-status`, and implement it to its acceptance criteria and testing strategy
* follow `AGENTS.md` and the commit conventions, and read a `docs/guidelines/` file only when a step needs it
* run the repo's checks (`test_command`, `lint_command`, `format_command`), fixing and re-running until they pass, at most `quality_gate_attempts` times
* run every long, remote, or network command with a timeout, and never a command that waits for terminal input
* commit with the task key in the message, and never push
* never ask the developer; return a blocker instead
* return at most five lines: what changed, the checks' result, the commit, and any blocker or follow-up

## Merging

* Merge each finished coder branch into the batch branch before starting a task it blocks.
* On a conflict, start a new coder thread on the batch branch to resolve it, with the conflicting branch named. If it can't, stop with an ASK naming the files.
