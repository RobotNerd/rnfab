# Open, watch, and close the pull request

Runs after the review loop. Tool names for each capability are in `../capabilities.md`.

A resumed batch whose branch already has an open pull request skips preflight, which would count that pull request against `open_pr_cap`. Read the board, then restore the roles from the `Roles:` comment, as `roles.md` says, before watching or starting a fix. Check out the batch branch, stopping with an ASK if the checkout has uncommitted changes, then resume at Open step 3: add any missing task comments, request the guide again, and watch.

## Open

1. Push the batch branch, and open one pull request with the open-a-pull-request capability, unless one is open for the branch.
2. Its title says what the batch does. Its body, after anything `review.md` puts first:
   * each task's key and title, with a line on what changed, and any follow-up
   * the roles and the recipe row, as `roles.md` says
   * when the diff against the default branch changes more than 400 lines, added plus deleted, a "Read in this order" list of the changed files, in the order that makes the change easiest to follow
3. Add one comment to each task in the batch, with the pull request link and nothing else. Skip a task whose comments, in `rnfab kaneo get`, already hold the link. A task gets no other summary comment.
4. Request the pull request's guide with the link-a-pull-request-guide capability, then send DONE with both links. When an `important` review finding is still open, which on resume the pull request body's top section shows, send the ASK in `review.md` instead:

   ```bash
   rnfab notify --skill work --kind DONE --text "<what the batch did>" --link "<PR url>" --guide-link "<guide url>"
   ```

5. Watch the pull request with the watch-a-pull-request capability, then end the turn. A runtime with no watch checks the pull request once, as that capability says, when the developer next writes: "merged", or the same `work` request.

## Fix

On a failed check, or a new review comment that asks for a change:

1. Check the batch branch is checked out, and check it out if not. If the checkout has uncommitted changes, stop with an ASK naming them: never stash, discard, or carry them into the fix. Start one coder thread, on the coder's model, in that checkout, not a new worktree, with the brief in `roles.md` minus its set-status step, so the tasks stay in in-review, the failed check's log, from the read-a-failed-check's-log capability, or the comment's text, file, and line, and the task keys the change belongs to.
2. It fixes the cause, or answers why the comment is wrong, runs the batch checks in `roles.md`, at most `quality_gate_attempts` times, and commits on the batch branch with the task's key as the commit scope. Still failing, stop as the skill's quality-gate rule says.
3. Push the batch branch, and keep watching. Send DONE again, with the same links, naming what was fixed or answered. Never reply on the pull request: the developer reads the answer in the notification.

A comment that needs the developer's decision, such as a design choice or an unclear criterion, is an ASK instead, with `--link` set to the comment. A failed check is a real failure, fixed as above, even on a commit whose checks passed locally. It's flaky only when CI shows the same check both passing and failing on the same commit: then follow the skill's flaky-test rule. Never rerun a check to find out.

## Close

On the merge wake, or when the developer says "merged":

1. Check the pull request is merged: `gh pr view <PR url> --json state` prints `MERGED`. If not, stop.
2. Clean up the local branches:
   * Check the batch branch's tip matches the merged pull request's head commit, which `gh pr view <PR url> --json headRefOid` prints.
   * If the current checkout is on the batch branch, switch it to the default branch when no other worktree has that branch checked out, else detach it with `git switch --detach`.
   * Update the default branch where it's checked out, found with `git worktree list`: `git -C <that path> pull --ff-only`. When no worktree has it, `git fetch <remote> <default>:<default>`.
   * Only when the tips matched, check the tip once more, then delete the local batch branch with `git branch -D <batch branch>`, since the merge is a squash. This is the one destructive step `work` takes without stopping. A branch already deleted is fine.
   * Run `git fetch --prune`.
3. Move every task in the batch to done.
4. For each task, read its epic: the key on a `subtask` relation with direction `from` in `rnfab kaneo get`. Read each of the epic's subtasks, the keys on its `subtask` relations with direction `to`. When every one is done or archived, move the epic to done.

The close steps need no message from the developer. They are the same whether the watch or the word "merged" starts them.
