---
name: claim-ledger
description: Keep every claim in a research project tied to its evidence, sample size, replicate count and falsifier, in a validated TSV ledger. Use when writing a report, abstract, paper section or summary of results, when a conclusion is being asserted from analysis, when deciding whether a finding is confirmatory or exploratory, or when a hypothesis the data itself suggested needs to be tested. Enforces that causal claims name the rivals they measured and cannot be 'supported' on one replicate.
---

# Claim ledger

A claim keeps its evidence attached to it. One row per claim in `claims.tsv`,
validated by a script, so a report cannot assert more than the data supports.

This exists because of two failures seen repeatedly in agent-run analyses: an
agent asserting a strong conclusion from a single noisy condition, and an agent
defending its original framing against its own data. Both are invisible in a
polished report and obvious in a ledger.

## The ledger

```
claims.py init claims.tsv
```

Columns: `id`, `claim`, `kind`, `evidence`, `n`, `replicates`, `rivals`,
`falsifier`, `status`.

- **kind** — `causal`, `descriptive` or `predictive`. Being explicit matters:
  most overclaiming is a descriptive result reported as a causal one.
- **evidence** — paths, run ids or URLs. Must resolve.
- **n** and **replicates** — the sample size, and how many independent repeats
  of the key condition. `replicates` is the number most often zero and least
  often mentioned.
- **rivals** — for a causal claim, the rival explanations that were measured and
  **how densely each was sampled**. A rival sampled less often than the favoured
  variable has not been ruled out, it has been under-measured.
- **falsifier** — the observation that would overturn the claim. "None" is not a
  falsifier; a claim nothing could overturn is not a result.
- **status** — `supported`, `exploratory`, `unreplicated` or `retired`.

```
claims.py check claims.tsv     # exits non-zero on any problem
claims.py report claims.tsv    # markdown table, strongest first
```

`check` refuses a causal claim with fewer than two replicates and the status
`supported`, refuses a causal claim that names no measured rivals, and refuses
any claim without a falsifier.

## Exploratory versus confirmatory

Research is a loop. The question you end with is rarely the one you started
with, and finding a better question for the data you have is the normal move,
not a sin. The one rule that keeps it honest:

**A hypothesis the data suggested cannot be confirmed by that same data.**

So a claim is `exploratory` when the data that generated it is the data that
supports it. To move it to `supported`, name the independent test in the
`falsifier` column and run it: a held-out split, a new dataset, an orthogonal
assay, or a prediction in an untested regime, with the prediction written down
first. Statuses follow from the lineage, which is why no plan is frozen up
front.

A corollary worth stating: a pre-specified plan is a tool for confirmatory work.
For exploratory work it is the wrong instrument, and pretending otherwise
produces a plan that is quietly edited after the results arrive. Track lineage
instead.

## Writing the report

Every claim in a report maps to a ledger row. Before the report is finished,
`claims.py check` passes and `claims.py report` is read side by side with the
draft. A sentence in the draft with no row behind it is either cut or given a
row.

State the result and what it rests on. No hedging language and no caution
padding: the strength of a claim is carried by its `n`, `replicates` and
`status`, not by adverbs. "No effect detected, minimum detectable effect 0.6
log-units" is a result. "May possibly suggest a trend" is not.

## What this does not do

The judgment stays with you: whether a result moved your belief, and whether the
question is still the right one. A script can enforce the bookkeeping and refuse
the obvious overclaims. It cannot tell you the framing is wrong. Re-read
`claims.py report` when results stop changing your plan; a ledger of nothing but
`exploratory` rows against one unchanging question is the signal to stop and ask
a different one.

Pair with `verification-strategy`, which checks the outputs the evidence column
points at.
