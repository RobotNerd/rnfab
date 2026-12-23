# Reviewing the guideline docs

List the unreviewed sections. It prints `{"sections": [...]}` and exits 0, with an empty list when none is left. Each has `doc`, `section`, `state` (`missing` or `different`), `required`, `default`, and `repo`.

```bash
rnfab guidelines list
```

For each section, show the change, decide, edit the doc, then record the decision. Recording prints `{"decision", "doc", "section"}` and exits 0.

```bash
rnfab guidelines record <doc> <section> <take|merge|keep>
```

It exits 1 with `error:` on stderr when the doc or section is unknown, or when `keep` is chosen for a required section the repo lacks. Fix the cause, such as taking or merging that section, and record again.

Run `list` again when done: it must print an empty list.
