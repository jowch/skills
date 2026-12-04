---
name: keep-a-decision-log
description: "Keep a decision log while working on a research task: a `decisions.tsv` with one row per decision (what, why, evidence, result), appended with the bundled `scripts/log.sh`. Use on your own, without being asked, whenever you start or resume a research task: a data analysis, an experiment, or an investigation. Also /keep-a-decision-log."
---

# Keep a decision log

Keep one canonical log.

## The format

A single TSV file, one row per decision. Cells stay single-line. Evidence is a pointer, not prose.

Copy `references/decision-log-template.tsv` (the header row) to start a clean log. Columns:

- **ts.** ISO8601 timestamp.
- **phase.** The phase or workstream.
- **decision.** What was chosen or done, one line.
- **why.** The reason in plain words. If a principle drove it, say it plainly, not as a jargon tag.
- **evidence.** A link or path that proves it: commit SHA, PR number, `file:line`, or an artifact, trace, or screenshot path. Never a paragraph.
- **result.** The outcome or predicate state: `tests green`, `reverted`, `pixel-diff 0`, `INCONCLUSIVE`, `open`.

An example, plain-spoken so a reviewer reads it at a glance.

```
ts	phase	decision	why	evidence	result
2026-05-24T09:02:00Z	qc	dropped cells with fewer than 500 genes or over 15% mitochondrial reads	these look like empty or dying droplets and would skew the comparison	scripts/qc.py, figures/qc_violin.png	kept 8,412 of 9,950 cells
2026-05-24T09:40:00Z	design	compared treated and control per donor, not per cell	cells from one donor are not independent, so counting each cell as a sample overstates the evidence	scripts/pseudobulk.py:41	6 donors, 3 per group
2026-05-24T11:15:00Z	check	ran the test on data with a planted two-fold change in 50 genes	wanted to see the code find an effect that is really there before trusting it on ours	scripts/planted_effect.py, results/planted.tsv	found 47 of 50, no false hits
2026-05-24T12:30:00Z	question	stopped testing for a treatment effect and looked at run day instead	all treated samples were run on one day, so the difference could be the day	figures/umap_by_run_day.png	open, asked for the run sheet
```

## Logging a row

Write each entry the way you'd tell a teammate what you did. Plain words, concrete actions, no AI speak or abstract jargon (the **unslop** skill applies to log text too).

Use the helper `scripts/log.sh <logfile> <phase> <decision> <why> <evidence> <result>`. It stamps `ts`, writes the header on first use, strips stray tabs/newlines, and prefixes any cell starting with `=`, `+`, `-`, or `@` with a single quote. A bare `printf` appending a row works too, but mind those same bytes if cells come from generated or user-supplied text.

Log decision points and checkpoints, not every action: a method or test chosen over an alternative, samples or data excluded and the rule used, a parameter or threshold set, a change to the question or hypothesis, a result checked and what the check showed, an approach abandoned and what triggered it, a blocker surfaced. For loop runs, one row per iteration. Skip the trivial and self-evident.

## Where it lives

By default the log is a working artifact, not committed. Keep it at `decisions.tsv` in the work dir, or `.audit/<task-slug>.tsv` when several efforts run at once, and leave it out of git.

Commit it only when the work is ambitious enough that a reviewer needs the trail to trust the result.

## Rules

- Append-only. A wrong call gets a new row that supersedes it. Never edit or delete history.
- Prefer evidence produced by committed scripts over hand-made one-offs.

## Reviewing the trail

Read top to bottom, follow the evidence pointers, spot-check. GitHub renders a committed TSV as a table. `column -s$'\t' -t decisions.tsv` renders it in a terminal.

## Composing this skill

Other skills route their audit trail here instead of inventing one. Reference it by name and let it own the format. Don't restate the columns.
