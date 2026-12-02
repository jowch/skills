---
name: verification-strategy
description: Build a project-local verification suite for an analysis or computational project, with the user, as committed checks. Use for "set up verification for this project", when results exist that nobody has verified, when asked how to check figures, tables or numbers, or before results leave the project.
---

# Create a verification strategy

An analysis needs a scripted way to prove its outputs are right: regenerate them, check each one against something external, look at the figures, and keep the evidence. This skill builds that as a `verify/` suite in the project. What counts as a check differs per project, so you design the suite with the user once and commit it as code. Do not hand over a strategy document instead. Nothing fails when a document is wrong.

Write the suite for the next agent. It will read the suite cold, mid-task, with no memory of this project.

Adapted from pstack's `create-verification-skill`.

## 1. Interview the project, not the user

Answer these from the repo and the data. Ask the user only what you cannot observe.

- **Outputs.** Which figures, tables and numbers leave the project? Take them from the manuscript, report, slides or `figures/` directory. Nothing else is in scope.
- **Regenerate.** What command rebuilds each output from source data? Prefer the project's own runner (`make`, `run_pipeline.sh`, a notebook runner). If there is none, write one first.
- **Reference.** What can each output be checked against? Strongest first:
  1. A known answer: a published value, a prior result, a reference implementation, a positive control.
  2. An invariant: a conservation law, fractions that sum to 1, a monotonic trend, counts that agree across two paths.
  3. An orthogonal measurement of the same quantity by another assay, instrument or modality.
  4. A simulation whose answer is fixed by construction, recovered by the pipeline.
  5. A recomputation from source by a second, independently written path.
  6. The eye: a rendered figure that only inspection can judge.
- **Noise.** What is the run-to-run and sample-to-sample spread of each quantity? Measure it. An effect inside the noise is not a result.
- **Isolate.** Can the pipeline run on a scratch copy without overwriting the committed outputs? If not, the suite says so and refuses to regenerate in place.

An output whose only reference is the eye is not verifiable yet. Say so, and agree with the user on what would make it verifiable. Do not invent a check that cannot fail.

If the pipeline does not run as it stands, fix it or report exactly what breaks before you build anything. A suite written against a broken pipeline teaches wrong steps.

## 2. Build the suite

```
verify/
  README.md          the agreed strategy: outputs, references, noise floor, known gaps
  inputs.tsv         input   sha256  note
  outputs.tsv        output  produced_by  reference  check
  inspections.tsv    output  sha256  date  finding
  checks/<name>.py   one executable per check
  checks/fixtures/<name>.bad.*   an input the check must reject
  verify_audit.py    copied from this skill's scripts/
  figure_sheet.py    copied from this skill's scripts/
  run.sh             doctor, regenerate, run every check, then verify_audit.py
```

Copy `scripts/verify_audit.py` and `scripts/figure_sheet.py` into `verify/` so the suite runs without this skill installed. Fill every part from what the interview found. Leave no placeholders.

- **Doctor.** A read-only check that answers "is this project worth verifying right now?" Step 0 of `verify_audit.py` compares the inputs against the hashes in `inputs.tsv` and fails when an input changed but the outputs were not rebuilt. Add any other check the project needs, such as the pinned environment, and have `run.sh` run the doctor before it regenerates anything. A stale output that still passes its checks is the hardest failure to see, so run the doctor first whenever anything looks off.
- **Regenerate.** The exact command that rebuilds each output, where it writes, and how to tell it finished rather than merely exited. Make `run.sh` rewrite `inputs.tsv` only after a successful rebuild, so rebuilding is easier than re-hashing by hand.
- **Check.** One executable per check. It takes an output path and exits `0` verified, `1` failed, or `2` inconclusive. Inconclusive means the check could not run: reference data is missing, a fit did not converge, the sample is too small. It is not a pass. The audit runs each check from the project root, so paths relative to the root work.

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

- **Fixture.** Every check ships a known-bad input that it must reject. A harness can be wrong, and an agent will then "fix" correct code to satisfy it. `verify_audit.py` runs each check on its fixture and fails any check that accepts it.
- **Evidence.** Check the real artifact: the committed figure, not the function that draws it; the number in the table, not a variable in memory. Contact sheets, inspection rows and check output stay in `verify/` after the run.

## 3. Seed the output map

`outputs.tsv` is the project's maintained record of what is verified and how. List every output that leaves the project, with the command that produces it, its reference, and the check that covers it. `reference` is free text for a human, or `eye` for a figure only inspection can judge. `check` is a path, or `-` only when the reference is `eye`.

Every output in the map also needs a row in `inspections.tsv` at its current hash, or the audit reports it `uninspected`. For a figure, that is the per-panel finding from section 4. For a table or a number, it is a short finding from reading it.

When a reference the project needs does not exist yet, add the row anyway and name the gap in `verify/README.md`. Never weaken a check to make it pass. A check that cannot fail is worse than none, because it reports success.

## 4. Look at the figures

`figure_sheet.py` renders figures at their final printed width and tiles them into contact sheets:

```
verify/figure_sheet.py verify/sheets/fig1.png figures/fig1.pdf figures/fig2.pdf --width-mm 89
```

Open each sheet and record one finding per panel in `inspections.tsv`, with the hash the script prints. Re-rendering a figure changes its hash and voids the inspection, which is intended.

Inspection catches what checks miss: overlapping labels, a legend over the data, an axis that does not start where the caption says, a panel showing the wrong subset, strokes too thin to print. It does not catch wrong numbers. The checks do that.

If the project has its own figure-style audit, call it from `run.sh` as a check.

## 5. Prove the suite before handing it over

Run the suite's own instructions once, end to end: doctor, regenerate one output, run its check, render its figure, record the inspection, then audit.

```
verify/verify_audit.py verify/
```

The audit exits `0` verified, `1` if anything failed, and `2` if nothing failed but something was inconclusive. Treat `2` as unverified.

Then break something on purpose. Corrupt one output and watch its check fail. Change one input and watch the doctor fire. A suite you have never seen fail is a draft.

When a check fires, first confirm that it still rejects its fixture and reads the file you think it reads. Only then change the check or the result. When a result is suspiciously clean, suspect the pipeline.

## 6. Hand over

Point the user to `maintain-verification-strategy` to keep the map current as the analysis changes, to `claim-ledger` for the claims the outputs support, and to `correct` to turn each correction they make into a check.
