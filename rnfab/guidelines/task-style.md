# Task style guide

How tasks are structured and worded. `plan` and `groom` read this, along with `documentation-style.md` and `testing.md`, which it builds on. A task that breaks these rules gets flagged as under-specified.

## Contents

* Principles
* Title
* Description template
* Sections
* Sizing
* Risk tiers
* Special tasks
* Examples

## Principles

* Short and plain. Short sentences, common words, no filler.
* A reader who knows the codebase can do the task from its text alone.
* Every statement is checkable. If it can't be checked, cut it or make it concrete.
* One term per concept. "Task", never "ticket" or "story".

## Title

* An imperative verb phrase: "Add batch state resume", not "Batch state resume" or "Adds…".
* Says the outcome, not the activity: "Reject batches with out-of-order blockers", not "Work on batch validation".
* Under about 70 characters. No trailing period. No task key.

## Description template

```markdown
## Description
## Acceptance criteria
- [ ] ...
## Testing strategy
### Automated
### Manual
## Notes
```

All four top-level sections are always present. A section with nothing in it says `None`.

## Sections

**Description**

* Two to five sentences: what changes, and why.
* Name the files, commands, or skill steps involved when they're known.
* Out of scope: list it here in one line when there's an obvious neighbor the task doesn't touch.

**Acceptance criteria**

* A `- [ ]` checklist. No hard limit on count, but each one earns its place.
* One observable behavior per criterion.
* Objective: two people would agree whether it's met. "Exits 1 with the message `no tasks found`", not "handles errors well".
* Behavior, not implementation: say what the user sees, not which function changes. Name a file only when the file itself is the outcome.

**Testing strategy**

* Follows the format in `testing.md`: automated tests first, then manual, each as Given/When/Then plus steps, each naming the criterion it covers.
* Every criterion has at least one test.
* Manual tests are a last resort, for what no automated test or agent-run check can observe. The Manual section opens with a **Why manual:** line for each test: the behavior it checks, and why it can't be automated. See Manual tests in `testing.md`.
* A manual test runs at the end of its epic, in the epic's validation task, unless the human marks it `[blocks merge]` while reviewing the task. Its steps run against the default branch.
* Manual tests are written out in full on the task: every command, agent prompt, and value to paste, and the expected result of each step, so the developer can run them from the task alone. When the steps can only be settled during implementation, the Manual section says so, and the implementer adds the full steps as a task comment before handing the task over.
* Manual steps are formatted for copying: commands, agent prompts, and values to paste each stand in their own code block or bulleted list, never inline in a sentence. A file to create is given as its name, then its content, each in its own block. See "Formatting for the reader" in `documentation-style.md`.

**Notes**

* Context the implementer needs that isn't a requirement: links to the spec, known pitfalls, related tasks.
* Not a place for requirements. If it must be true, it's a criterion.

## Sizing

* One task is one commit in a batch, done by one subagent in one sitting.
* Split it if the criteria describe separately shippable pieces, the changes span unrelated areas, or the testing needs several unrelated setups.
* Split by behavior (vertical slices), not by layer. "Add the endpoint and show it in the UI" is a slice; "do the backend" is not.

## Risk tiers

`plan` gives each lone task and each epic one tier label. When in doubt, it takes the higher tier.

| Tier | Label | Example | Gates before the pull request |
|------|-------|---------|-------------------------------|
| S | `tier-s` | Copy change, one-file fix, dependency bump | None. Created in To Do. |
| M | `tier-m` | A feature that fits one batch, with no architecture change | None. Created in To Do. The developer may ask for task review. |
| L | `tier-l` | Architecture change, new service, data migration, or anything touching secrets, infrastructure, or money | Spec approval, then task review and release |

At every tier, the developer merges, and every destructive or outward step other than pushing the batch branch and opening its pull request stops with an ASK. A human-only prerequisite at any tier becomes a manual task that blocks each task it gates.

## Special tasks

**Epic** (labels `epic` and its tier): Goal, In scope, Out of scope, Success criteria, and a link to the spec. No testing strategy; its tasks have their own.

**Deferred** (label `deferred`):

```markdown
## Deferred
<what was deferred>
## Why
<why it was deferred>
## Brings it back
<what would make it worth doing>
## Source
<link to the spec or PRD that deferred it>
```

**Validation** (label `validation`): the last task of an epic that has deferred manual tests. It runs those tests after the rest of the epic has merged. It's a subtask of the epic, and every task whose tests it lists blocks it. It has nothing to implement: `work` stops on it for the developer, who runs the tests and moves it to done when they pass. When a task with a deferred manual test joins an epic, its tests are added to the validation task, which is created if the epic doesn't have one yet. Each task key in the validation task is a Markdown link to that task, so the developer can jump to its steps.

```markdown
## Description
Run the manual tests deferred from this epic's tasks, on the default branch. Each test's steps are on its own task.
## Acceptance criteria
- [ ] [KEY-NNN](<task link>) <task title>: <manual test title> passes
## Testing strategy
### Automated
None
### Manual
**Why manual:** each test's own task says why.
#### Every deferred test → passes   (criteria: all) [blocks merge]
* **Given:** every other task in the epic is merged
* **When:** the human runs each listed test from its task
* **Then:** each one passes, and its criterion is ticked
## Notes
A failing test gets a bug task in the epic, which blocks this task.
```

**Manual** (label `manual`, plus its type label): work only the developer can do by hand, such as running cable, buying hardware, or installing an OS. It has nothing to implement: `work` refuses a batch that includes it, and the developer moves it to done. It `blocks` each task it gates, so the board shows which manual step unblocks the most work. It has a `## Steps` section with numbered steps only when its steps can be written out, such as installing an OS; purely physical work has none.

```markdown
## Description
<what the developer does by hand, and which tasks it unblocks>
## Steps
1. <only when the steps can be written out>
## Acceptance criteria
- [ ] <an observable end state, such as the machine answering ssh>
## Testing strategy
### Automated
None
### Manual
**Why manual:** the developer does this task by hand.
#### Done by hand → each criterion holds   (criteria: all)
## Notes
None
```

**Follow-up** (label `follow-up`, created during a batch): the normal template. Notes says which task it came from and why it was split off.

**Needs refinement:** a task created with gaps carries a `needs-refinement` comment listing them. It stays in Planned until the gaps are filled.

## Examples

**Good**

```markdown
Title: Reject batches whose blockers come later in the order

## Description
Batch validation accepts a task whose blocker is in the same batch but ordered after it. The batch then starts a task before its blocker is merged. Add the check to `build batch`.

## Acceptance criteria
- [ ] A batch where a task's blocker is later in the order stops before any work, naming both tasks.
- [ ] A batch where every blocker comes first starts normally.

## Testing strategy
### Automated
#### Blocker after its dependent → batch refused   (criterion: first)
* **Given:** two to-do tasks, B blocked by A, ordered B then A
* **When:** a batch is built from that range
* **Then:** it exits non-zero, names A and B, and no branch is created
1. Set up the fake tracker with A and B.
2. Run the batch builder with the range — expected: exit 1, message names A and B.
3. Check `git branch` — expected: no new branch.
#### Blockers first → batch starts   (criterion: second)
* **Given:** two to-do tasks, B blocked by A, ordered A then B
* **When:** a batch is built from that range
* **Then:** it exits 0, and the batch lists A, then B
1. Set up the fake tracker with A and B.
2. Run the batch builder with the range — expected: exit 0, and the batch lists A, then B.
### Manual
None

## Notes
None
```

**Bad**

```markdown
Title: Batch validation improvements

## Description
Make batch validation better and handle more edge cases.

## Acceptance criteria
- [ ] Validation is more robust.
```

It has no outcome in the title, a vague description, a criterion nobody can check, and no testing strategy.
