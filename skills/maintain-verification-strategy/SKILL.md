---
name: maintain-verification-strategy
description: Periodic pass that keeps an analysis project's verification suite and output map accurate as the analysis changes, ending in at most one PR of proven corrections. Use for "audit the verify suite", when outputs were regenerated or added since the suite was written, after the input data changes, before results are submitted or published, or when the suite has not passed on the current outputs.
---

# Maintain a verification strategy

An output map goes stale as soon as the analysis changes. A figure gains a panel, a threshold moves, a dataset is replaced, and a check stops covering what its row says. This skill is the upkeep pass for a suite built by `verification-strategy`, or any `verify/` directory with an output map. The unit of coverage is the output: review every row in `outputs.tsv` against the source, then regenerate every output and run its check.

Adapted from pstack's `maintain-verification-skill`, with a regenerate-and-inspect pass in place of driving an app.

## Outcomes

End with one of these, and say which:

- **clean.** Every output got source and re-verification coverage, and nothing needs to change. No branch, no PR.
- **changed.** One PR ships proven corrections to the suite, the map or the checks.
- **blocked.** Coverage could not finish, or a proven fix could not ship safely. Say exactly what blocked it.

## Edit scope

Edit only `verify/`: its README, `inputs.tsv`, `outputs.tsv`, `inspections.tsv`, its checks and `run.sh`. `replication.tsv` belongs to the plan, not the map: change the replicate unit only with the user's approval, or, with no user present, as a `research-log` decision row. Do not edit the copied `verify_audit.py` or `figure_sheet.py`. When they fall behind, copy them again from `verification-strategy`. Never edit analysis code or committed outputs during this pass. When the map describes something the pipeline no longer does, it is either map drift (fix the map) or a real regression (report it, and do not paper over it in the map).

## The pass

0. **Find the suite.** Look for a `verify/` directory with an output map. If there are several, ask which. If there is none, stop and point to `verification-strategy`.

1. **Index hygiene.** Read `verify/README.md` and the map's three TSVs (`inputs.tsv`, `outputs.tsv`, `inspections.tsv`). Fix missing, extra, duplicate or dead rows: an output that no longer exists, a shipped output the map never listed, a check file that was deleted.

2. **Doctor.** Run the suite's doctor. An input that changed without its outputs being rebuilt is the first finding, and everything downstream of it stays unverified until those outputs are rebuilt.

3. **Source review.** Launch one read-only subagent per producing script, in parallel. Read a script that makes eight panels once, not eight times. Each subagent explains from the code how its outputs are produced now and flags rows that no longer match, with file and line citations. Subagents never regenerate or edit anything. For each output, a subagent returns what the output is, where it is produced, likely drift or none, and one re-verification recipe.

4. **Reconcile.** Confirm every row got a summary. Merge recipes into as few pipeline runs as you can. Spot-check the cited drift, and do not re-prove rows that came back clean. Check recent commits for new outputs missing from the map, and require a concrete path before you call one missing.

5. **Regenerate and inspect.** Do this even when the source review is clean. Regenerate into a scratch copy, never over the committed outputs. Three rules hold whatever goes wrong:
   1. Mark an output verified only if you rebuilt it from the current inputs in this pass and its check passed on the rebuilt file. When the pipeline cannot run (missing raw data, a licence, an instrument), the output is `verified-unreachable`, and you name the missing prerequisite. If the map does not mention that prerequisite, that is drift.
   2. Evidence survives the pass. Confirm contact sheets and check output exist where the suite says they go.
   3. Scratch state is deleted at the end of the pass, so a later run cannot mistake output from a failed attempt for real results.

   Re-render every figure whose inputs or plotting code changed, and record a new inspection row. An inspection whose hash no longer matches the file does not count.

6. **Triage.** Put every finding in exactly one bucket:
   - **Map drift.** The row describes something the pipeline no longer does. Fix the row.
   - **Harness gap.** The output is right, but `run.sh` cannot rebuild or check it: a wrong regenerate command, a moved path. Fix `run.sh` and run it again.
   - **Check gap.** The output is right, but no check covers it or the check cannot fail. Write or fix the check, with a known-bad fixture it rejects.
   - **Real regression.** The analysis itself is now wrong. Report it to the user with the evidence, and keep it out of this PR.
   - **Inconclusive.** The check could not run. It is neither a pass nor a failure. Name what would resolve it.

   Run every check you wrote or fixed against its fixture and against the real output before it ships.

7. **Ship or stop.** For **changed**, open one PR of proven corrections, and re-read every changed file first. For **clean** or **blocked**, open no PR, and report the coverage, including what you could not reach.

Keep short run notes (outputs covered, unreachable prerequisites, confirmed drift, outcome) in a scratch location. Do not commit them.
