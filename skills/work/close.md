# Open, watch, and close the pull request

Runs after the review loop. Tool names for each capability are in `../capabilities.md`.

## Open

1. Push the batch branch, and open one pull request with the open-a-pull-request capability, unless one is open for the branch.
2. Its title says what the batch does. Its body, after anything `review.md` puts first:
   * each task's key and title, with a line on what changed, and any follow-up
   * the coder and the reviewer, as `review.md` says
   * when the diff against the default branch changes more than 400 lines, added plus deleted, a "Read in this order" list of the changed files, in the order that makes the change easiest to follow
3. Add one comment to each task in the batch, with the pull request link and nothing else. A task gets no other summary comment.
4. Request the pull request's guide with the link-a-pull-request-guide capability, then send DONE with both links:

   ```bash
   rnfab notify --skill work --kind DONE --text "<what the batch did>" --link "<PR url>" --guide-link "<guide url>"
   ```

5. Watch the pull request with the watch-a-pull-request capability, then end the turn. A runtime with no watch checks the pull request once, as that capability says, when the developer next writes: "merged", or the same `work` request.

## Fix

On a failed check, or a new review comment that asks for a change:

1. Start one coder child thread in the batch branch's own checkout, not a new worktree, with the brief in `roles.md`, the failed check's log, from the read-a-failed-check's-log capability, or the comment's text, file, and line, and the task keys the change belongs to.
2. It fixes the cause, or answers why the comment is wrong, runs the batch checks in `roles.md`, at most `quality_gate_attempts` times, and commits on the batch branch with the task's key as the commit scope. Still failing, stop as the skill's quality-gate rule says.
3. Push the batch branch, and keep watching. Send DONE again, with the same links, naming what was fixed or answered. Never reply on the pull request: the developer reads the answer in the notification.

A comment that needs the developer's decision, such as a design choice or an unclear criterion, is an ASK instead, with `--link` set to the comment. A check that fails with no change on the branch is flaky: follow the skill's flaky-test rule.

## Close

On the merge wake, or when the developer says "merged":

1. Check the pull request is merged: `gh pr view <PR url> --json state` prints `MERGED`. If not, stop.
2. Check out the default branch, pull, force-delete the local batch branch, since the merge is a squash, and `git fetch --prune`.
3. Move every task in the batch to done.
4. For each task, read its epic: the key on a `subtask` relation with direction `from` in `rnfab kaneo get`. Read each of the epic's subtasks, the keys on its `subtask` relations with direction `to`. When every one is done or archived, move the epic to done.

The close steps need no message from the developer. They are the same whether the watch or the word "merged" starts them.
