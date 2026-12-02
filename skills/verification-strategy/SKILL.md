---
name: verification-strategy
description: Design a project's verification layer with the user and commit it as runnable checks. Use when starting an analysis or computational project, when results exist that nobody has verified, when asked how to check or validate outputs, or before a figure, table or number leaves the project. Covers the interview that picks a reference for each output, the outputs.tsv/inspections.tsv contract, figure contact sheets, and an audit that fails when an output is unchecked, uninspected or stale.
---

# Verification strategy

Verification differs per project, so it cannot be a fixed checklist. Design it
once per project, with the user, and commit the result as code. The deliverable
is a `verify/` directory that exits non-zero when verification is incomplete.
A strategy document is not the deliverable; prose goes stale and nothing fails
when it is wrong.

Three findings from agent-run analyses set the shape of this skill. Agents
reliably catch textbook statistical traps on their own, so this skill does not
restate them. What they skip is replication, inspecting their own figures, and
distrusting a suspiciously clean result. What fools them is a decoy variable
that is measured more densely than its rivals.

## 1. Interview the project, then the user

Answer from the repo and the data first. Ask the user only what cannot be
observed. One question drives the whole design:

**For each output, what can it be checked against?**

Rank the available references, strongest first:

1. **A known answer** — a published value, a prior result, a reference
   implementation, a positive control.
2. **An invariant** — conservation, a sum that must total 100%, a monotonicity,
   a symmetry, counts that must agree across two paths to the same number.
3. **An orthogonal measurement** — a different assay, instrument or modality
   measuring the same quantity.
4. **A simulation with known ground truth** — generate data where the answer is
   fixed by construction, then recover it.
5. **Recomputation** — the number recomputed from source data by a second,
   independently written path.
6. **The eye** — a rendered figure that only inspection can judge.

An output with no reference above the eye is not verifiable yet. Say so, and
agree with the user what would make it verifiable.

Also establish, and write into `verify/README.md`:

- **Which outputs matter.** Every figure, table and number that leaves the
  project. Nothing else.
- **How each output is produced**, as a command that regenerates it.
- **What a false pass looks like.** A verification harness can be wrong: in one
  published field report, a downsampling bug in the harness caused an agent to
  "fix" correct GPU code. Every check therefore ships with a case it must fail.
- **The noise floor.** The run-to-run spread of each quantity, measured, not
  assumed.

## 2. Commit the suite

```
verify/
  README.md          the agreed strategy: outputs, references, noise floor, known gaps
  outputs.tsv        output  produced_by  reference  check
  inspections.tsv    output  sha256  date  finding
  checks/<name>.py   one executable per check
  checks/fixtures/<name>.bad.*   an input that check MUST reject
  run.sh             regenerate outputs, run every check, then verify_audit.py
```

A check takes one path and exits non-zero on failure:

```python
#!/usr/bin/env python3
"""Row counts in the summary table must match the source data."""
import sys, pandas as pd
t = pd.read_csv(sys.argv[1])
src = pd.read_csv("data/raw.csv")
if int(t["n"].sum()) != len(src):
    print(f"n sums to {int(t['n'].sum())}, source has {len(src)} rows")
    sys.exit(1)
```

Then write `checks/fixtures/rowcount.bad.csv` with a wrong total, and confirm the
check rejects it. `verify_audit.py` enforces this, so a check without a failing
fixture is reported as a problem.

## 3. Look at the figures

Run `scripts/figure_sheet.py` to render every figure at its final printed width
and tile them into contact sheets, then **open each sheet and record one finding
per panel** in `inspections.tsv`:

```
scripts/figure_sheet.py verify/sheets/fig1.png figures/fig1.pdf figures/fig2.pdf --width-mm 89
```

The hash in the manifest is what goes in `inspections.tsv`. Re-rendering a figure
changes its hash and invalidates the inspection, which is the point.

Inspection catches what no check will: overlapping labels, a legend covering
data, axes that do not start where the caption claims, a panel showing the wrong
subset, strokes too thin to survive printing. It does not catch wrong numbers.
Numbers are checked by recomputation.

If the project has its own figure-style audit, call it from `run.sh` as a check
rather than duplicating it here.

## 4. Two rules the simulations earned

Both go in `verify/README.md` and are enforced in review, not by a script:

- **Sampling density before causality.** Before calling a variable causal, state
  how densely it is sampled against each rival explanation. In a controlled
  simulation where temperature had *no* causal effect, two of four agents named
  it a cause because it was logged daily while the true driver was sampled
  monthly. The best-measured variable looks the most causal.
- **Replication before a claim.** Across four simulated studies, not one agent
  spent any budget on a replicate; every one spent it all on new conditions. Any
  claim resting on a single unreplicated condition is labelled as such, or the
  condition is repeated. Pair this with `claim-ledger`.

## 5. Keep it honest

Re-run `run.sh` whenever an output changes. When a check fires, suspect the check
before the result; when a result is suspiciously clean, suspect the pipeline.
Each time the user corrects a mistake, add a check for it rather than a note:
see the `correct` skill.

Audit the suite with:

```
scripts/verify_audit.py verify/
```
