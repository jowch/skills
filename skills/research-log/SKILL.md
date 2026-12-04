---
name: research-log
description: Keep an append-only, script-validated log of a research project's claims and the decisions behind them. Each claim carries its prediction, evidence, run ids and falsifier; each decision carries why it was made and the result that would change it. Use when writing a report, abstract, paper section or results summary, when asserting a conclusion from an analysis, when choosing the next experiment, fit or refinement, when deciding whether a finding is confirmatory or exploratory, or when the data suggests a new hypothesis that needs its own test.
---

# Research log

Keep one append-only `research-log.tsv` per project, and validate it with `scripts/log.py`. It holds two kinds of row. A claim row ties a conclusion to the prediction made before the data was seen, its evidence and what would overturn it. A decision row records a choice, why it was made, and the result that would change it. A report then cannot claim more than the data supports, and a revised belief or a reversed choice leaves a trace instead of overwriting the old one.

Agents fail in three ways this catches: a strong conclusion from one noisy condition, an original framing defended against the agent's own data, and refinement work that continues after no result could change the answer.

Adapted from pstack's `show-me-your-work` (the append-only decision TSV and the supersede rule) and `principle-explain-the-number` (write the prediction before you run).

## The log

```
log.py init   research-log.tsv                         # header and commented examples
log.py log    research-log.tsv id=... kind=... ...     # append one row; unset columns become -
log.py check  research-log.tsv                         # non-zero exit on any problem
log.py report research-log.tsv                         # markdown: live claims, then decisions
```

The columns:

| column | claim row | decision row |
|---|---|---|
| `id` | short slug, unique in the log | same |
| `kind` | `causal`, `descriptive` or `predictive` | `decision` |
| `text` | one sentence stating what is asserted | one sentence stating what was chosen |
| `why` | `-` | why it was chosen. If no user was present to confirm a choice a user would normally make, say so here |
| `predicted` | what you expected before you looked, or `post-hoc` | `-` |
| `evidence` | comma-separated paths, `run:<id>` run ids or URLs | the same, or `-` for a choice made before any data |
| `n` | the sample size the claim rests on, or `-` | `-` |
| `rivals` | for a causal claim, the rivals measured and how densely each was sampled | `-` |
| `would_change` | the observation that would overturn the claim | the result of the step this starts that would change the claim or decision it serves, and what you would do instead |
| `status` | `supported`, `unreplicated`, `exploratory` or `retired` | `-` or `retired` |
| `supersedes` | the id of the row this one replaces, or `-` | same |

Example rows, one of each kind:

```
log.py log research-log.tsv id=exposure-plan kind=decision \
  text="Measure crash rate under tethrium supplement before any heat series" \
  why="the decision is whether to dose the tanks; heat cannot be changed on site" \
  would_change="crashes under supplement would drop dosing and move the budget to heat"

log.py log research-log.tsv id=tethrium-trigger kind=causal \
  text="Low brine tethrium, not temperature, triggers the crashes" \
  predicted="supplemented tanks would stop crashing; a crash under supplement would refute it" \
  evidence=verify/checks/tethrium.py,run:tankA,run:tankB,run:tankC n=18 \
  rivals="temperature (daily, 420 d) and crowding (per 3 d) both measured" \
  would_change="A heat pulse at high tethrium that still crashes" status=supported
```

Most overclaiming is a descriptive result reported as a causal one, so pick `kind` with care. `predicted` is written before you run and never changed after; `would_change` on a claim is what would overturn it as it stands now. A claim that came after the data is `post-hoc`, which is honest and keeps it exploratory.

`check` holds every live row to these rules:

- Every row states what would change it. `none` is not an answer.
- Every decision states why it was made.
- Every claim states a prediction. A `post-hoc` claim has status `exploratory`.
- A causal claim names measured rivals. `none` is not a rival. A causal claim with nothing to compare against is a descriptive one.
- Evidence resolves: a token with a `/` or a file extension must exist on disk, so a typo in a filename fails. No cell starts with a spreadsheet formula character.
- A causal or predictive claim is `supported` only with `run:<id>` evidence from at least two distinct runs, and only when the project declares its replicate unit (below). A descriptive claim ("the cohort has 18 donors") needs no replicates.

## Replicates

A replicate is whatever makes two measurements independent in this project: a separate prep, donor, site, batch or run. `verification-strategy` settles it and records it as one line in `verify/replication.tsv`:

```
replicate_unit	donor
```

`check` reads that line from the log's directory or the nearest parent that has one, and counts the distinct `run:<id>` tokens in a claim's evidence. Cite each independent repeat as its own run id. Repeated reads of one sample, fit restarts and model variants are not replicates, so do not cite them as separate runs. When no unit is declared, `check` says so and a causal or predictive claim cannot be `supported`; declare the unit or use `unreplicated`.

`unreplicated` means the evidence holds but the key condition was not repeated independently. It is a valid status while work continues, and `report` lists such claims as open work.

## Append-only

Never edit or delete a row. When a claim turns out wrong or a decision is reversed, append a new row whose `supersedes` names the old id. Only live rows are held to the rules: rows that nothing supersedes and that are not `retired`. `report` lists retired claims last, so you can see what was dropped.

An editable log records your current beliefs, which the report already does. An append-only log records how they changed. Two rows, one superseding the other, show that the data moved you.

`check` enforces this two ways. Where git tracks the log, the committed version must be a line prefix of the working file, so an edited row fails. And a `supported` claim that supersedes a `post-hoc` or `exploratory` one must cite evidence the old row did not.

Append with `log.py log`, not by hand. It escapes any cell a spreadsheet would run as a formula; "=0 after washout" otherwise becomes a formula when someone opens the file in a spreadsheet.

## Exploratory versus confirmatory

Research is a loop. You often end with a different question than you started with, and finding a better question for the data you have is normal. One rule keeps it honest: a hypothesis the data suggested cannot be confirmed by that same data.

So a claim stays `exploratory` while its only support is the data that suggested it. To make it `supported`, pick an independent test: a held-out split, a new dataset, an orthogonal assay, or an untested regime. Before you run it, append an `exploratory` row that states the prediction for that test. After the test, append a `supported` row that supersedes it and cites the new evidence. The lineage of rows sets each claim's status, so there is no plan to freeze up front.

## Pitfalls

- **A step no result could change.** Before running a refinement, a variant or another fit, read its decision row's `would_change`. If no possible outcome of the step would change the claim or decision it serves, check that the step is worth its cost before you run it. Reason: refinements with no stated stake are how a project patches and reacts for weeks without converging. Exception: a control, or a setup step that a later test needs, is worth running even though its own outcome changes nothing.

## Writing the report

Every claim in the report maps to a live row. Before the report is done, `log.py check` passes and you read `log.py report` beside the draft. Cut any sentence with no row behind it, or give it a row.

Check the log against the transcript or the git history, not against the report. Each prediction must have been written before its evidence existed. A row whose `predicted` was written after the result is `post-hoc`, whatever it says.

State the result and what it rests on. The strength of a claim is carried by its `n`, its run count and its `status`, not by adverbs. "No effect detected, minimum detectable effect 0.6 log-units" is a result. "May possibly suggest a trend" is not.

## When to stop and reframe

The script checks bookkeeping. It cannot tell you the question is wrong. A log of only `exploratory` claims against one unchanging question, with no supersessions, means results have stopped changing your plan. Stop and ask a different question.

`verification-strategy` checks the outputs that the evidence column points to, and declares the replicate unit this log counts against.
