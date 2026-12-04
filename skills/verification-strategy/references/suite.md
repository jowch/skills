# Build a verification suite

Write the suite for the next agent, which will read it cold, mid-task, with no memory of this project.

## 1. Plan

Draft the plan from the repo and the data. Ask the user only what you cannot observe. Besides the four core items in SKILL.md, it answers:

- **Outputs.** Which figures, tables, fits and numbers leave the project? Take them from the manuscript, report, slides or `figures/`. Nothing else is in scope.
- **Reference.** What can each output be checked against? Strongest first:
  1. A known answer: a published value, a prior result, a reference implementation, a positive control.
  2. An invariant: a conservation law, fractions that sum to 1, counts that agree across two paths.
  3. An orthogonal measurement of the same quantity by another assay, instrument or modality.
  4. A simulation whose answer is fixed by construction, recovered by the pipeline.
  5. A recomputation from source by a second, independently written path.
  6. The eye: a rendered figure that only inspection can judge.
- **Noise.** Measure the run-to-run and sample-to-sample spread of each quantity. An effect inside the noise is not a result.
- **Regenerate.** What command rebuilds each output from source data, and can it run on a scratch copy without overwriting committed outputs? Prefer the project's own runner. If there is none, write one first.

An output whose only reference is the eye is not verifiable yet. Name the gap in the plan. Do not invent a check that cannot fail. If the pipeline does not run as it stands, fix it or report exactly what breaks before you build anything.

## 2. Build

```
verify/
  README.md          the plan and its known gaps
  replication.tsv    replicate_unit  <unit>
  inputs.tsv         input   sha256  note
  outputs.tsv        output  produced_by  reference  check
  inspections.tsv    output  sha256  date  finding
  checks/<name>.py   one executable per check
  checks/fixtures/<name>.bad.*   an input the check must reject
  verify_audit.py    copied from this skill's scripts/
  figure_sheet.py    copied from this skill's scripts/
  run.sh             regenerate, run every check, then verify_audit.py
```

Copy the two scripts so the suite runs without this skill installed. Leave no placeholders.

- **Check.** Takes an output path, runs from the project root, and exits `0` verified, `1` failed or `2` inconclusive (reference missing, fit did not converge, sample too small). Inconclusive is not a pass.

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

- **Fixture.** Every check ships a known-bad input. The audit fails any check that accepts its fixture, because an agent will "fix" correct code to satisfy a wrong check.
- **Doctor.** The audit first compares inputs against `inputs.tsv` and fails when an input changed but the outputs were not rebuilt. `run.sh` rewrites `inputs.tsv` only after a successful rebuild.
- **Evidence.** Check the real artifact: the committed figure, not the function that draws it; the number in the table, not a variable in memory.

## 3. Map and inspect

List every output in `outputs.tsv` with the command that produces it, its reference, and its check (`-` only when the reference is `eye`). When a needed reference does not exist yet, add the row anyway and name the gap in the README. Never weaken a check to make it pass.

Every mapped output needs a row in `inspections.tsv` at its current hash. For figures, render contact sheets at printed width and record one finding per panel:

```
verify/figure_sheet.py verify/sheets/fig1.png figures/fig1.pdf --width-mm 89
```

Inspection catches overlapping labels, a legend over the data, the wrong subset, a fit that misses where the statistic says it is good. It does not catch wrong numbers; the checks do.

## 4. Prove it

Run the suite once end to end, then `verify/verify_audit.py verify/`. Exit `2` means unverified. Then break something on purpose: corrupt one output and watch its check fail; change one input and watch the doctor fire. A suite you have never seen fail is a draft. When a check fires later, first confirm it still rejects its fixture and reads the file you think it reads.
