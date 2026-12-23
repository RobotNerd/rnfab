# AGENTS.md

rnfab is a software factory for one developer: skills that plan, track, and implement work,
and the `rnfab` command they run. It installs into Claude Code, Codex, and OpenCode. Tasks live in Kaneo. Specs and reports live in Outline, in the
`sdlc-llm` collection. This repo holds only code, tests, and config.

## Verifying your work

- **Tests:** `.venv/bin/python -m pytest`. Healthy output ends with `passed`, and no `failed`
  or `error` lines. Python 3.11 or later, standard library only; `pytest` and `ruff` are the
  dev dependencies, installed in `.venv`.
- **Lint:** `.venv/bin/ruff check .`. Healthy output is `All checks passed!`.
- **Format:** `.venv/bin/ruff format --check .`. Healthy output ends with
  `files already formatted`, and no `Would reformat` lines

## Running the plugin

This repo runs the plugin as released on `main` on GitHub, installed once per machine at user
scope by the README's Install steps. Start `claude` here with no flags. Don't load this repo
with `--plugin-dir`: the session would then run the files it edits.

The manifest has no `version`, so Claude Code versions the install by commit SHA, and every
merge to `main` reaches it. Auto-update brings a merge in the background. To bring it in
right away, run these, then start a new session:

```bash
claude plugin marketplace update rnfab
```

```bash
claude plugin update rnfab@rnfab
```

## Guidelines

The guideline docs live in `docs/guidelines/`. Read the one a step needs, when it needs it:

- `docs/guidelines/architecture.md`: before deciding where new code goes.
- `docs/guidelines/code-style.md`: before writing or reviewing code.
- `docs/guidelines/commit-conventions.md`: before committing.
- `docs/guidelines/documentation-style.md`: before writing any doc, task text, or comment.
- `docs/guidelines/review-policy.md`: when reviewing a change.
- `docs/guidelines/skill-authoring.md`: before changing a skill.
- `docs/guidelines/task-style.md`: before writing or refining a task.
- `docs/guidelines/testing.md`: before writing tests or a task's testing strategy.

The design authority is the spec `spec/Software factory: unattended, agent-neutral pipeline` in
Outline. For what it doesn't cover, it's `spec/PRD v3: sdlc-llm`.

## Rules

- Never push to `main`, and never merge a pull request. The developer merges.
- Force-push only with `--force-with-lease`, and only on the current task's branch.
- Committed files never cite tracker items: no task keys, epic keys, or spec ids.
- `.tmp/prompts.md` is the developer's private scratch pad. Don't read it or act on it.
- Never read `.env`. Only scripts read secrets.
- A change to what a repo needs, such as a config key, an ignore line, a Kaneo column or label, or a required guideline section, also changes the expected state in `rnfab/expected.py`, which `rnfab doctor` and `rnfab setup` read.

## Things agents get wrong

None yet.
