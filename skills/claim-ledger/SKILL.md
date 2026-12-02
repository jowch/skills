---
name: claim-ledger
description: Tie every claim in a research project to the prediction made before the data was seen, its evidence, sample size, replicate count and falsifier, in an append-only TSV that a script validates. Use when writing a report, abstract, paper section or results summary, when asserting a conclusion from an analysis, when deciding whether a finding is confirmatory or exploratory, or when the data suggests a new hypothesis that needs its own test.
---

# Claim ledger

Keep one row per claim in an append-only `claims.tsv`, and validate it with `scripts/claims.py`. A report then cannot claim more than the data supports, and a revised belief leaves a trace instead of overwriting the old one. Agents fail in two ways this catches: a strong conclusion from one noisy condition, and an original framing defended against the agent's own data.

Adapted from pstack's `show-me-your-work` (the append-only TSV and the supersede rule) and `principle-explain-the-number` (write the prediction before you run).

## The ledger

```
claims.py init claims.tsv                # header and a commented example
claims.py log claims.tsv <11 fields>     # append one row, cells escaped
claims.py check claims.tsv               # non-zero exit on any problem
claims.py report claims.tsv              # markdown table of unsuperseded rows, strongest first
```

The columns, in order:

- **id.** A short slug, unique in the ledger.
- **claim.** One sentence stating what is asserted.
- **kind.** `causal`, `descriptive` or `predictive`. Most overclaiming is a descriptive result reported as a causal one.
- **predicted.** What you expected before you looked, and the result that would have changed your mind. Write it before you run, and never change it after. `falsifier` is different: it is what would overturn the claim as it stands now. A claim that came after the data is `post-hoc`, which is honest and keeps it exploratory. Without this column, every result looks expected in hindsight.
- **evidence.** Comma-separated paths, `run:<id>` run ids or URLs. A token with a `/` or a file extension must exist on disk, so a typo in a filename fails.
- **n.** The sample size the claim rests on, or `-`.
- **replicates.** Independent repeats of the key condition. This is the number most often zero.
- **rivals.** For a causal claim, the rival explanations you measured and how densely you sampled each. The best-measured variable looks the most causal, so a rival sampled less often than the favoured variable has not been ruled out.
- **falsifier.** The observation that would overturn the claim.
- **status.** `supported`, `unreplicated` (the evidence holds, but the key condition was not repeated), `exploratory` (the data that suggested it is the data that supports it) or `retired`.
- **supersedes.** The id of the row this one replaces, or `-`.

`check` holds every live row to these rules:

- Every claim states a prediction and a falsifier. `none` is not a falsifier.
- A `post-hoc` claim has status `exploratory`.
- A causal claim names measured rivals. `none` is not a rival. A causal claim with nothing to compare against is a descriptive one.
- A causal or predictive claim with fewer than two replicates cannot be `supported`. A descriptive claim ("the cohort has 18 donors") needs no replicates.
- Evidence resolves, and no cell starts with a spreadsheet formula character.

## Append-only

Never edit or delete a row. When a claim turns out wrong, append a new row whose `supersedes` names the old id. Only live rows are held to the rules: rows that nothing supersedes and that are not `retired`. `report` lists retired rows last, so you can see what was dropped.

An editable ledger records your current beliefs, which the report already does. An append-only ledger records how they changed. Two rows, one superseding the other with a different prediction, show that the data moved you.

`check` enforces this two ways. Where git tracks the ledger, the committed version must be a line prefix of the working file, so an edited row fails. And a `supported` row that supersedes a `post-hoc` or `exploratory` one must cite evidence the old row did not.

Append with `claims.py log`, not by hand. It escapes any cell a spreadsheet would run as a formula. A falsifier written "=0 after washout" otherwise becomes a formula when someone opens the file in a spreadsheet.

## Exploratory versus confirmatory

Research is a loop. You often end with a different question than you started with, and finding a better question for the data you have is normal. One rule keeps it honest: a hypothesis the data suggested cannot be confirmed by that same data.

So a claim stays `exploratory` while its only support is the data that suggested it. To make it `supported`, pick an independent test: a held-out split, a new dataset, an orthogonal assay, or an untested regime. Before you run it, append an `exploratory` row that states the prediction for that test. After the test, append a `supported` row that supersedes it and cites the new evidence. The lineage of rows sets each claim's status, so there is no plan to freeze up front.

## Writing the report

Every claim in the report maps to a live row. Before the report is done, `claims.py check` passes and you read `claims.py report` beside the draft. Cut any sentence with no row behind it, or give it a row.

Check the ledger against the transcript or the git history, not against the report. Each prediction must have been written before its evidence existed. A row whose `predicted` was written after the result is `post-hoc`, whatever it says.

State the result and what it rests on. The strength of a claim is carried by its `n`, `replicates` and `status`, not by adverbs. "No effect detected, minimum detectable effect 0.6 log-units" is a result. "May possibly suggest a trend" is not.

## When to stop and reframe

The script checks bookkeeping. It cannot tell you the question is wrong. A ledger of only `exploratory` rows against one unchanging question, with no supersessions, means results have stopped changing your plan. Stop and ask a different question.

`verification-strategy` checks the outputs that the evidence column points to.
