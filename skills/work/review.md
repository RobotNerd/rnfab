# Review loop

Runs after the batch's checks pass and before the pull request opens.

## Reviewer thread

Start a reviewer child thread on the chosen reviewer's provider and model, as `roles.md` chose it, with the start-a-child-thread capability. Give it:

* the batch branch's diff against the default branch
* the tasks' text, with their acceptance criteria
* `docs/guidelines/review-policy.md`, which sets the checklist and the severities
* the local checks' results: CI runs only after the push, so the reviewer judges the checks by these, and CI is checked on the pull request

Its brief is to find reasons not to merge. It also checks every external command, flag, and API the diff uses against that tool's documentation, and reports one it can't verify as `important`. It never edits files, and returns each finding with its severity, file, line, and what to change.

## Rounds

1. Run round 1 on the diff. A resumed batch with a round comment instead continues after its newest one, restoring the findings, answers, and nits it lists, and still stops after round 3. A round counts as finished only for the commit it names: if the batch branch has moved past it, the next round reviews the new commits. With no round left, list the unreviewed commits at the top of the pull request body, and send the ASK.
2. For each `important` finding, the coder fixes it or answers why it's wrong, then reruns the checks, fixing until they pass, at most `quality_gate_attempts` times. Still failing, stop as the skill's quality-gate rule says. Fixes are committed on the batch branch, never pushed.
3. After each round, add a comment on the batch's first task: `Review round <n>: <count> important, <count> nits, at <commit>`, listing each open `important` finding with the coder's answer, and each nit, with file and line.
4. Start the next round with the new diff and the coder's answers. A round with no `important` finding ends the loop.
5. After 3 rounds, stop starting rounds, even if an `important` finding is open.

Nits never start a round. Collect them across rounds, without duplicates.

## Pull request body

* With an `important` finding open after round 3, the body starts with a section of those findings, each with its file and line. The notification is an ASK naming them, with `--reply "merge, fix, or close"`.
* Nits follow the task list, in a section of their own.
* The coder and the reviewer are named in the body. When the reviewer is on the coder's provider, say so.
* Outside T3 with a reviewer on another provider, no cross-agent review ran: say so in the body, and run no review loop. A same-provider reviewer, started with the runtime's own subagents, still runs the loop.
