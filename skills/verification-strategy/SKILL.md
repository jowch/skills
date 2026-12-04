---
name: verification-strategy
description: Plan how a project's results will be verified, then build the checks as committed code. Use when results-oriented work starts (fitting a model, analysing data, running experiments or simulations whose results will be reported or acted on), when results exist that no check covers, when asked how to check figures, tables, fits or numbers, or before results leave the project. Applies whether or not a user is present.
---

# Create a verification strategy

Results need a scripted way to prove they are right: regenerate them, check each one against something external, look at the figures, and keep the evidence. This skill plans that once, in about a page, and then builds it as a `verify/` suite in the project. The plan says what the results are for and what would change them. The suite is code, because nothing fails when a document is wrong.

Start it yourself when results-oriented work begins or when results exist that no check covers. Do not wait to be asked. Write the suite for the next agent, which will read it cold, mid-task, with no memory of this project.

Adapted from pstack's `create-verification-skill`.

## First: test your own analysis code on a known answer

Before you report a number that your own code estimated, run that code on data whose answer you fixed yourself, and confirm it returns that answer. Simulate data from parameters you choose, or build a case small enough to work by hand. Run the same script you will report from, not a copy. Keep the test as a script in the project, not in a temporary folder.

This step applies to every analysis, including one finished in a single sitting. For that kind of analysis, this step and the Decision line of the plan may be all the work warrants. Build the suite below when the results will be regenerated, maintained or handed on.

Reason: code that has run only on the real data has never been seen to be right, and a wrong estimate looks the same as a right one. Exception: code that only reads values off the data, with no model or estimate of its own.

## 0. Draft the plan

Draft the plan from the repo and the data before running anything that costs real time or compute. Ask the user only what you cannot observe. Keep it to about a page: it is meant to be read and approved before any check is built, and a long plan delays the work it directs.

- **Decision.** What decision or claim do the results serve? Name it in one sentence, and name the result that would change it. Decide this before buying evidence, so each later step can be judged by whether its outcome could move the decision.
- **Budget and stop point.** What is the decision worth in time, compute and runs? Set a budget, and say when you will stop and report: when the decision is settled, or when the budget is spent, whichever comes first.
- **Outputs.** Which figures, tables, fits and numbers leave the project? Take them from the manuscript, report, slides or `figures/` directory. Nothing else is in scope.
- **Reference.** What can each output be checked against? Strongest first:
  1. A known answer: a published value, a prior result, a reference implementation, a positive control.
  2. An invariant: a conservation law, fractions that sum to 1, a monotonic trend, counts that agree across two paths.
  3. An orthogonal measurement of the same quantity by another assay, instrument or modality.
  4. A simulation whose answer is fixed by construction, recovered by the pipeline.
  5. A recomputation from source by a second, independently written path.
  6. The eye: a rendered figure that only inspection can judge.
- **Noise.** What is the run-to-run and sample-to-sample spread of each quantity? For a fit, include restarts from different starting points and the optimizer's own spread: a fit that stopped at its iteration cap, or that only one start reached, is not a reference. Measure the spread. An effect inside the noise is not a result.
- **Replication.**
  - *Unit:* what makes two measurements independent here: a separate prep, run, donor, site or batch.
  - *Not replicates:* repeated reads of one sample, fit restarts, model variants, and units that behave alike but test a different claim.
  - *Agreement:* what counts as agreeing. Usually the same direction and a similar size, not identical values.
  - *On disagreement:* what to check first: the known differences between the repeats, and whether the readout is well determined.
- **Acceptance.** What makes a fit or a figure acceptable, beyond a summary statistic? For a fit, usually the fit plotted against the data and its residuals, checked against the noise: a good total statistic can hide a systematic miss where the decision depends on it. When screening many fits, the statistic can rank them; plot the ones you keep.
- **Regenerate and isolate.** What command rebuilds each output from source data, and can it run on a scratch copy without overwriting committed outputs? Prefer the project's own runner (`make`, `run_pipeline.sh`, a notebook runner). If there is none, write one first.

Write the plan in `verify/README.md`, and the replicate unit as one line in `verify/replication.tsv`, which `research-log` reads to count replicates:

```
replicate_unit	donor
```

**When a user is present,** show them the plan and ask for approval before you build any check. Discuss it and revise it until they approve. When a correction conflicts with what the repo or the data show, say so with that evidence before you revise. Their corrections are cheaper now than after the checks exist.

**When no user is present,** proceed under the plan. Log each choice a user would normally confirm (the decision, the budget, the replicate unit, the acceptance rule) as a `decision` row in `research-log`, with a `why` that says no user was present. A later reader can then find and revisit those choices.

An output whose only reference is the eye is not verifiable yet. Say so in the plan, and agree with the user, or record as a decision, what would make it verifiable. Do not invent a check that cannot fail.

If the pipeline does not run as it stands, fix it or report exactly what breaks before you build anything. A suite written against a broken pipeline teaches wrong steps.

## 1. Build the suite

```
verify/
  README.md          the plan: decision, budget and stop point, outputs, references, noise, replication, acceptance, regenerate and isolate, known gaps
  replication.tsv    replicate_unit  <unit>
  inputs.tsv         input   sha256  note
  outputs.tsv        output  produced_by  reference  check
  inspections.tsv    output  sha256  date  finding
  checks/<name>.py   one executable per check
  checks/fixtures/<name>.bad.*   an input the check must reject
  verify_audit.py    copied from this skill's scripts/
  figure_sheet.py    copied from this skill's scripts/
  run.sh             doctor, regenerate, run every check, then verify_audit.py
```

Copy `scripts/verify_audit.py` and `scripts/figure_sheet.py` into `verify/` so the suite runs without this skill installed. Fill every part from the plan. Leave no placeholders.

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

## 2. Seed the output map

`outputs.tsv` is the project's maintained record of what is verified and how. List every output that leaves the project, with the command that produces it, its reference, and the check that covers it. `reference` is free text for a human, or `eye` for a figure only inspection can judge. `check` is a path, or `-` only when the reference is `eye`.

Every output in the map also needs a row in `inspections.tsv` at its current hash, or the audit reports it `uninspected`. For a figure, that is the per-panel finding from section 3. For a table or a number, it is a short finding from reading it.

When a reference the project needs does not exist yet, add the row anyway and name the gap in `verify/README.md`. Never weaken a check to make it pass. A check that cannot fail is worse than none, because it reports success.

## 3. Look at the figures

`figure_sheet.py` renders figures at their final printed width and tiles them into contact sheets:

```
verify/figure_sheet.py verify/sheets/fig1.png figures/fig1.pdf figures/fig2.pdf --width-mm 89
```

Open each sheet and record one finding per panel in `inspections.tsv`, with the hash the script prints. Re-rendering a figure changes its hash and voids the inspection, which is intended.

Inspection catches what checks miss: overlapping labels, a legend over the data, an axis that does not start where the caption says, a panel showing the wrong subset, strokes too thin to print, a fit that misses the data where the summary statistic says it is good. It does not catch wrong numbers. The checks do that.

If the project has its own figure-style audit, call it from `run.sh` as a check.

## 4. Prove the suite before relying on it

Run the suite's own instructions once, end to end: doctor, regenerate one output, run its check, render its figure, record the inspection, then audit.

```
verify/verify_audit.py verify/
```

The audit exits `0` verified, `1` if anything failed, and `2` if nothing failed but something was inconclusive. Treat `2` as unverified.

Then break something on purpose. Corrupt one output and watch its check fail. Change one input and watch the doctor fire. A suite you have never seen fail is a draft.

When a check fires, first confirm that it still rejects its fixture and reads the file you think it reads. Only then change the check or the result. When a result is suspiciously clean, suspect the pipeline.

## Pitfalls

Each entry is a check to run, with its reason and its exception. None of them is a ban.

- **Closing on "supported in one run, not replicated".** When independent runs disagree, check the known differences between them and whether the readout is well determined, then revise the analysis to explain the disagreement before reporting it as a result. Reason: runs are repeated to find what holds across them, so a disagreement usually means the analysis is missing something. Exception: when the evidence shows the runs really differ, that heterogeneity is the finding; report it as one.

## 5. Hand over

Point the user to `maintain-verification-strategy` to keep the map current as the analysis changes, to `research-log` for the claims the outputs support and the decisions behind them, and to `correct` to turn each correction they make into a check.
