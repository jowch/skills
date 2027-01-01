---
name: keep-a-decision-log
description: "Keep a decision log while working on a research task: a `decisions.tsv` with one row per decision (what, why, evidence, result), appended with the bundled `scripts/log.sh`. Use on your own, without being asked, whenever you start or resume a research task: a data analysis, an experiment, or an investigation. Also /keep-a-decision-log."
---

# Keep a decision log

Record each decision as one row in `decisions.tsv`, in the work directory. Commit the log with the work it describes. Add rows with the bundled script:

`scripts/log.sh decisions.tsv <phase> <decision> <why> <evidence> <result>`

Log a decision when someone could later ask why you made it: a method chosen over another, data excluded, a threshold set, a result checked, a change to the question, or an approach abandoned. Skip routine actions.

- Write each cell as one line, in plain words.
- For evidence, give a path, a commit, or a link. Don't explain it there. Prefer the output of a committed script to a one-off made by hand.
- For the result, give the outcome, or "open" if there isn't one yet.
- Never edit or delete a row. When a decision was wrong, add a new row that says so.

```
ts	phase	decision	why	evidence	result
2026-05-24T09:02:00Z	qc	dropped cells with fewer than 500 genes or over 15% mitochondrial reads	these look like empty or dying droplets and would skew the comparison	scripts/qc.py, figures/qc_violin.png	kept 8,412 of 9,950 cells
2026-05-24T09:40:00Z	design	compared treated and control per donor, not per cell	cells from one donor are not independent, so counting each cell as a sample overstates the evidence	scripts/pseudobulk.py:41	6 donors, 3 per group
2026-05-24T12:30:00Z	question	stopped testing for a treatment effect and looked at run day instead	all treated samples were run on one day, so the difference could be the day	figures/umap_by_run_day.png	open, asked for the run sheet
```
