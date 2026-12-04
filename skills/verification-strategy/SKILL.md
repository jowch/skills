---
name: verification-strategy
description: Check that results are right before they are reported or acted on. Test your own analysis code on a known answer, say what result would change the conclusion, compare results with the data, and settle what a replicate is. For results that will be regenerated or handed on, build the checks as a committed verify/ suite. Use whenever you fit a model, analyse data or run a simulation whose result someone will act on, however small the task, and before results leave the project.
---

# Verify results

A result that has never been checked against something external has not been shown to be right. This skill has a core that applies to every analysis, and a suite for results that will be regenerated, maintained or handed on. Start it yourself when results-oriented work begins. Do not wait to be asked.

Adapted from pstack's `create-verification-skill`.

## Every analysis

1. **Test your own code on a known answer.** Before you report a number that your own code estimated, run that code on data whose answer you fixed yourself: simulate from parameters you chose, or build a case small enough to work by hand. Run the same script you will report from, not a copy, and keep the test as a script in the project. Reason: code that has run only on the real data has never been seen to be right, and a wrong estimate looks the same as a right one. Exception: code that only reads values off the data, with no model or estimate of its own.
2. **Say what would change the conclusion.** Before you run the analysis, write in one sentence what the results are for and which result would change that. Judge each later step by whether its outcome could change it.
3. **Look at the result against the data, not only its summary number.** Put what the analysis produced (a fit, an estimate, a classification, a simulation) next to the observations it claims to explain, look at where it misses, and compare the misses with the run-to-run spread. One summary number, such as a fit statistic, an accuracy or a p-value, can hide a systematic miss exactly where the conclusion depends on it. A result that only one starting point or seed reached, or that came from a search stopped at its limit, is not a result yet.
4. **Settle what a replicate is.** Name what makes two measurements independent here: a separate prep, run, donor, site or batch. Repeated reads of one sample, fit restarts and model variants are not replicates. Repeats agree when they show the same direction and a similar size, not identical values. When independent repeats disagree, check the known differences between them and whether the readout is well determined, and revise the analysis before you report "not replicated". Exception: when the evidence shows the repeats really differ, that difference is the finding. Record the unit as one line in `verify/replication.tsv`, which `research-log` reads to count replicates:

   ```
   replicate_unit	donor
   ```

For an analysis finished in one sitting, this may be all the work warrants.

## Results that will be regenerated or handed on

Write a plan in `verify/README.md`, then build it as a `verify/` suite of committed checks. A document cannot fail when it is wrong; a check can. Follow [references/suite.md](references/suite.md) for the plan, the layout, the checks and how to prove the suite. The suite runs this skill's `scripts/verify_audit.py` and `scripts/figure_sheet.py`, copied into `verify/`.

When a user is present, show them the plan and revise it until they approve, before you build any check. When a correction conflicts with what the repo or the data show, say so with that evidence before you revise. When no user is present, proceed under the plan, and log each choice a user would have confirmed as a `decision` row in `research-log`.

Afterwards, `maintain-verification-strategy` keeps the suite current as the analysis changes, and `correct` turns each correction into a check.
