---
name: claim-ledger
description: Keep every claim in a research project tied to the prediction made before the data was seen, its evidence, sample size, replicate count and falsifier, in an append-only validated TSV ledger. Use when writing a report, abstract, paper section or summary of results, when a conclusion is being asserted from analysis, when deciding whether a finding is confirmatory or exploratory, or when a hypothesis the data itself suggested needs to be tested. Enforces that causal claims name the rivals they measured and cannot be 'supported' on one replicate.
---

# Claim ledger

A claim keeps its evidence attached to it, and keeps the prediction that was made
before the data arrived. One row per claim in an append-only `claims.tsv`,
validated by a script, so a report cannot assert more than the data supports and
a revised belief leaves a trace instead of overwriting history.

This exists because of two failures seen repeatedly in agent-run analyses: an
agent asserting a strong conclusion from a single noisy condition, and an agent
defending its original framing against its own data. Both are invisible in a
polished report and obvious in a ledger.

Adapted from pstack's `show-me-your-work`. The append-only TSV, the
supersede-rather-than-edit rule, the write-the-decision-before-you-run discipline
and the formula escaping are hers; the research columns (`n`, `replicates`,
`rivals`, `falsifier`) and their rules are what an analysis needs that an
engineering decision log does not.

## The ledger

```
claims.py init claims.tsv
```

Columns: `id`, `claim`, `kind`, `predicted`, `evidence`, `n`, `replicates`,
`rivals`, `falsifier`, `status`, `supersedes`.

- **kind** — `causal`, `descriptive` or `predictive`. Being explicit matters:
  most overclaiming is a descriptive result reported as a causal one.
- **predicted** — **write the decision before you run.** What you expected, and
  the result that would have changed your mind. A claim that came after the data
  is written `post-hoc`, which is honest and forces `exploratory`. Without this
  column a surprise is indistinguishable from a confirmation after the fact, and
  every result looks expected in hindsight.
- **evidence** — paths, `run:<id>` run ids or URLs. Must resolve: a token
  holding a `/` or a file extension has to exist on disk, so a filename typo is
  caught rather than read as a run id.
- **n** and **replicates** — the sample size, and how many independent repeats
  of the key condition. `replicates` is the number most often zero and least
  often mentioned.
- **rivals** — for a causal claim, the rival explanations that were measured and
  **how densely each was sampled**. A rival sampled less often than the favoured
  variable has not been ruled out, it has been under-measured. Required on a
  causal claim, and `none` is not a rival: a causal claim with nothing to
  compare against is a descriptive one.
- **falsifier** — the observation that would overturn the claim. "None" is not a
  falsifier; a claim nothing could overturn is not a result.
- **status** — `supported`, `exploratory`, `unreplicated` or `retired`.
- **supersedes** — the id of the row this one replaces, or `-`.

```
claims.py log claims.tsv <11 fields>   # append one row, cells escaped
claims.py check claims.tsv             # exits non-zero on any problem
claims.py report claims.tsv            # markdown table, live rows, strongest first
```

`check` validates live rows: it refuses a causal or predictive claim with fewer
than two replicates and the status `supported`, refuses a causal claim that
names no measured rivals, refuses any claim without a falsifier or without a
prediction, and refuses a `post-hoc` claim marked `supported`. A descriptive
claim ("the cohort has 18 donors") needs no replicate.

## Append-only

**Never edit or delete a row.** A claim that turns out wrong gets a *new* row
whose `supersedes` names the old id. The old row stays exactly as written, and
`check` holds only live rows — those nothing supersedes — to the rules.

Two checks hold this up rather than good intentions. Where the ledger is tracked
by git, `check` requires the committed version to be a line-prefix of the working
file, so a row edited in place fails. And a `supported` row that supersedes a
`post-hoc` or `exploratory` one must cite at least one piece of evidence the old
row did not, so a claim cannot be promoted by the data that suggested it.

This is the part that does the work. A ledger you can edit records your current
beliefs, which the report already does. A ledger you can only append to records
how your beliefs changed, which is the thing nobody writes down and the thing
that shows whether the data moved you. Two rows, one superseding the other, with
different predictions, is the evidence that the loop ran.

Prefer `claims.py log` over editing the file by hand: it escapes any cell a
spreadsheet would execute. A claim beginning `=` or `-` is not hypothetical — a
falsifier worded "=0 after washout" becomes a formula the moment someone opens
the TSV in Excel, and silently changes the record.

## Exploratory versus confirmatory

Research is a loop. The question you end with is rarely the one you started
with, and finding a better question for the data you have is the normal move,
not a sin. The one rule that keeps it honest:

**A hypothesis the data suggested cannot be confirmed by that same data.**

So a claim is `exploratory` when the data that generated it is the data that
supports it. To move it to `supported`, append a new row that supersedes it,
name the independent test in the `falsifier` column, and run it: a held-out
split, a new dataset, an orthogonal assay, or a prediction in an untested
regime, with the prediction written in `predicted` first. Statuses follow from
the lineage, which is why no plan is frozen up front.

A corollary worth stating: a pre-specified plan is a tool for confirmatory work.
For exploratory work it is the wrong instrument, and pretending otherwise
produces a plan that is quietly edited after the results arrive. The prediction
column is the small, per-claim version that survives contact with a real
project; track lineage instead of freezing a document.

## Writing the report

Every claim in a report maps to a live ledger row. Before the report is
finished, `claims.py check` passes and `claims.py report` is read side by side
with the draft. A sentence in the draft with no row behind it is either cut or
given a row.

Audit the ledger against what actually happened, not against the report: walk
the rows and confirm each prediction was recorded before its evidence, and that
nothing was revised in place. A row whose `predicted` was written after the
result is a `post-hoc` row, however it reads.

State the result and what it rests on. No hedging language and no caution
padding: the strength of a claim is carried by its `n`, `replicates` and
`status`, not by adverbs. "No effect detected, minimum detectable effect 0.6
log-units" is a result. "May possibly suggest a trend" is not.

## What this does not do

The judgment stays with you: whether a result moved your belief, and whether the
question is still the right one. A script can enforce the bookkeeping and refuse
the obvious overclaims. It cannot tell you the framing is wrong. Re-read
`claims.py report` when results stop changing your plan; a ledger of nothing but
`exploratory` rows against one unchanging question, with no supersessions, is the
signal to stop and ask a different one.

Pair with `verification-strategy`, which checks the outputs the evidence column
points at.
