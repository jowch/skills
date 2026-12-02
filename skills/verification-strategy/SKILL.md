---
name: verification-strategy
description: Generate a project-local verification suite for an analysis or computational project, tailored to what its outputs can be checked against. Use for "set up verification for this project", when results exist that nobody has verified, when asked how to check or validate figures, tables or numbers, or before results leave the project. Covers the interview, the doctor, the output map, figure contact sheets, and proving the suite can fail before handing it over.
---

# Create a verification strategy

Every serious analysis needs a scripted way to prove its outputs are right:
regenerate them, check each against something external, look at the figures, and
capture the evidence. This skill generates that as a project-local `verify/`
suite tailored to the repo. Verification differs per project, so it is designed
once per project with the user and committed as code. A strategy document is not
the deliverable; prose goes stale and nothing fails when it is wrong.

You write the suite for the next agent, not for a human: it will be read cold,
mid-task, by an agent that has never seen this project.

Adapted from pstack's `create-verification-skill`, which does this for running
applications. The structure is hers; what changed is that an analysis has no app
to drive, so "drive the feature" becomes "check the number against something
external, and look at the figure".

## 1. Interview the project, not the user

Answer these from the repo and the data, and ask the user only what you cannot
observe:

- **Outputs:** which figures, tables and numbers leave this project? Get them
  from the manuscript, report, slide deck or `figures/` directory, not from a
  guess. Nothing else is in scope.
- **Regenerate:** what command rebuilds each output from source data? Prefer the
  project's own runner (`make`, `run_pipeline.sh`, a notebook runner). If there
  is none, write one before doing anything else.
- **Reference:** what can each output be checked against? This is the question
  the whole suite turns on. Rank what is available, strongest first:
  1. **A known answer** — a published value, a prior result, a reference
     implementation, a positive control.
  2. **An invariant** — conservation, a sum that must total 100%, a
     monotonicity, a symmetry, counts that must agree across two paths.
  3. **An orthogonal measurement** — a different assay, instrument or modality
     measuring the same quantity.
  4. **A simulation with known ground truth** — generate data whose answer is
     fixed by construction, then recover it.
  5. **Recomputation** — the number recomputed from source by a second,
     independently written path.
  6. **The eye** — a rendered figure that only inspection can judge.
- **Noise:** what is the run-to-run and sample-to-sample spread of each
  quantity? Measured, not assumed. An effect inside the noise floor is not a
  result.
- **Isolate:** can the pipeline run on a scratch copy without overwriting the
  committed outputs? If not, say so in the generated suite: refusing to
  regenerate in place beats destroying the results under review.

An output with no reference above the eye is not verifiable yet. Say so, and
agree with the user what would make it verifiable rather than inventing a check
that cannot fail.

If the pipeline does not run as-is, fix that first, or report it precisely,
before generating. A suite written against a broken pipeline teaches wrong steps.

## 2. Generate the suite

```
verify/
  README.md         the agreed strategy: outputs, references, noise floor, known gaps
  inputs.tsv        input   sha256  note
  outputs.tsv       output  produced_by  reference  check
  inspections.tsv   output  sha256  date  finding
  checks/<name>.py  one executable per check
  checks/fixtures/<name>.bad.*   an input that check MUST reject
  run.sh            doctor, regenerate, run every check, then verify_audit.py
```

Each section is grounded in what the interview actually found, with no
placeholders left:

- **Doctor.** One read-only check answering "is this project worth verifying
  right now?": are the input files the ones the committed outputs were built
  from, is the environment the pinned one, is the data snapshot the expected
  one. `inputs.tsv` holds the input hashes, and `verify_audit.py` fails when an
  input has changed without the outputs being regenerated. An agent runs the
  doctor first whenever anything looks off. A stale output that still passes its
  checks is the quietest way a verification suite lies.
- **Regenerate.** The exact command that rebuilds each output, and how to tell
  it finished rather than merely exited. Include where it writes. Have `run.sh`
  rewrite `inputs.tsv` only after a successful regenerate, so the cheapest way
  to clear a changed input is to rebuild rather than to re-hash.
- **Check.** One executable per check, taking an output path and exiting:
  `0` verified, `1` failed, `2` inconclusive (the check could not run: the
  reference data is missing, the fit did not converge, the sample is too small).
  Inconclusive is not a pass. Do not collapse it into either. The audit runs
  each check from the project root, so a check may use paths relative to it.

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

- **Evidence.** What a proof consists of and where it goes: the contact sheets,
  the inspection rows, the check output. Check the real artifact, not a proxy:
  the committed figure, not the function that draws it; the number in the table,
  not the variable in memory. Evidence survives teardown.
- **Fixtures.** Every check ships a known-bad input beside it that the check
  must reject. A verification harness can be wrong: in one published field
  report a downsampling bug in the harness made an agent "fix" correct GPU code.
  `verify_audit.py` runs each check against its fixture and reports any check
  that passes it.

## 3. Seed the output map

`outputs.tsv` is the project's maintained verification source. Start with every
output that leaves the project, and for each: how it is produced, what it is
checked against, and which check covers it. `reference` is free text for a human
(`eye` for a figure that only inspection can judge); `check` is a path, or `-`
only when the reference is `eye`.

If a reference the project needs does not exist yet, the row still goes in, with
the gap named in `verify/README.md`. **Never weaken a check to make it pass.** A
check that cannot fail is worse than no check, because it reports success.

## 4. Look at the figures

`scripts/figure_sheet.py` rasterizes figures at their final printed width and
tiles them into contact sheets:

```
scripts/figure_sheet.py verify/sheets/fig1.png figures/fig1.pdf figures/fig2.pdf --width-mm 89
```

Then **open each sheet and record one finding per panel** in `inspections.tsv`,
with the hash from the manifest. Re-rendering a figure changes its hash and
invalidates the inspection, which is the point.

Inspection catches what no check will: overlapping labels, a legend covering
data, axes that do not start where the caption claims, a panel showing the wrong
subset, strokes too thin to survive printing. It does not catch wrong numbers.
Numbers are checked by recomputation.

If the project has its own figure-style audit, call it from `run.sh` as a check
rather than duplicating it here.

## 5. Two rules the simulations earned

Both belong in `verify/README.md`, and are enforced in review rather than by a
script:

- **Sampling density before causality.** Before calling a variable causal, state
  how densely it is sampled against each rival explanation. In a controlled
  simulation where temperature had *no* causal effect, two of four agents named
  it a cause because it was logged daily while the true driver was sampled
  monthly. The best-measured variable looks the most causal.
- **Replication before a claim.** Any claim resting on a single unreplicated
  condition is labelled as such, or the condition is repeated. In the simulated
  studies, how much a run replicated tracked the interface rather than the
  agent: where a request was a free-text experiment, 1 of 8 runs ever repeated
  one; where a request was a list of tanks, every run filled it with repeats and
  reached n=2-5 on the condition that mattered — still thin for a stochastic
  outcome. State the number; do not assume either extreme. Pair with
  `claim-ledger`.

## 6. Prove the suite before handing it over

Run its own instructions end to end once: doctor, regenerate one output, run its
check, render its figure, record the inspection, audit.

```
scripts/verify_audit.py verify/
```

The audit exits `0` verified, `1` when something failed, `2` when nothing failed
but something could not be determined. Treat `2` as unverified.

Then break something on purpose and confirm the suite notices: corrupt one
output and watch its check fail, or touch one input and watch the doctor fire. A
suite that has never failed is a draft, not a deliverable.

When a check fires, suspect the observation method before the result. When a
result is suspiciously clean, suspect the pipeline.

## 7. Offer the maintenance loop

Point the user at `maintain-verification-strategy` for keeping the map honest as
the analysis changes, and at `correct` for turning each correction they make into
a check rather than a note.
