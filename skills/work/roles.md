# Roles, coder brief, and merging

## Roles

The developer chooses them in the thread, never in config or on tasks.

* **Coder:** the agent the thread runs on. Coder child threads inherit its provider, model, and options, as the start-a-child-thread capability says.
* **Reviewer:** the one the request names, such as `review with codex` or `review with claude opus`. With none named, the first available provider other than the coder's, in the order Codex, Claude, OpenCode. List the available providers and models with the list-providers capability. With none available in T3, stop with an ASK, unless the request names the coder's own provider: then use it, and say so in the pull request body. Outside T3, follow the outside-T3 rule instead of asking.
* **Mid-batch:** a later message naming a reviewer, such as `use claude for review`, replaces it for the rest of the batch. Update the comment.
* **Record:** after the board check and before any branch, one comment on the batch's first task, in the form `Roles: coder <provider model>, reviewer <provider model>`. On resume, read the first task's comments, and reuse the newest `Roles:` comment unless the request names others.
* **Outside T3:** a reviewer on another provider needs T3. Without it, don't ask for one: unless the request names the coder's own provider, run no review loop, and say in the pull request body that the cross-agent review didn't run.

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

* Merge in the batch branch's own checkout, one merge at a time, and merge each finished coder branch before starting a task it blocks.
* On a conflict, leave the merge in progress, and start no other merge. Start a new coder thread in that same checkout, not a new worktree, with the conflicting branch named, to resolve it and commit the merge. When it returns, check the merge commit exists and the checks pass. If it couldn't resolve it, abort the merge and stop with an ASK naming the files.
* **Resume:** a task whose key is in a commit message on the batch branch is merged. Move it to in-review if it isn't there, and never start it again. A task in in-review with no such commit is lost: stop with an ASK naming it.
