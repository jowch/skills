# skills

Claude Code skills for scientific research. Each one ships the code that does
the work, because prose goes stale and nothing fails when prose is wrong.

| Skill | What it does |
|---|---|
| [`verification-strategy`](skills/verification-strategy/SKILL.md) | Design a project's verification layer with the user and commit it as runnable checks. Renders figures at final size for inspection, and audits that every output is checked against a reference, inspected at its current hash, and covered by a check that provably fails on a known-bad input. |
| [`maintain-verification-strategy`](skills/maintain-verification-strategy/SKILL.md) | Keep that suite honest as the analysis changes: index hygiene, the doctor, a per-output source review, a regenerate-and-inspect pass, and triage of map drift versus a real regression. |
| [`claim-ledger`](skills/claim-ledger/SKILL.md) | Tie every claim to the prediction made before the data was seen, its evidence, sample size, replicate count and falsifier, in an append-only ledger. Refuses a causal claim that rests on one replicate or names no measured rivals. |
| [`correct`](skills/correct/SKILL.md) | Turn a repeated correction into a check instead of another line of documentation. Vendored from [pstack](https://github.com/cursor/plugins/tree/main/pstack). |

## Lineage

Three of these are adaptations of Lauren Tan's [pstack](https://github.com/cursor/plugins/tree/main/pstack)
skills rather than fresh writing: `create-verification-skill`,
`maintain-verification-skill` and `show-me-your-work`. Her inverse trust pyramid
is the design — codebase, static analysis, verification, prose, human review, in
that order — and what changed here is the bottom of it. An analysis has no
application to drive, so "drive the feature" becomes "check the number against
something external, and look at the figure at print size". `NOTICE` records what
came from where.

## Why these

They come from four simulated studies run with autonomous agents, in which the
brief's premise was wrong and the data was noisy and underdetermined. The
transcripts and the world models are the evidence behind what was added to
pstack's base, and behind what was tried and dropped.

What the agents did **not** need help with: rejecting a wrong premise, spotting
confounding, refusing to treat pseudo-replicates as independent, or finding a
latent subgroup. They did all of that unprompted. A skill that re-explained
those would be prose nobody needs.

What they got wrong, with the counts:

- **No replication: 16 of 16 runs.** Not one agent in any study spent budget on
  repeating a condition. Every one spent it all on new conditions.
- **Overclaiming from one noisy result: 1 run.** It called a single curve "the
  one result that could not happen" if its hypothesis were true. The effect was
  real and three parallel runs measured it.
- **Trusting the best-measured variable: 2 of 4 runs in round 4.** In a world
  where temperature had no causal effect at all, two agents named it a cause,
  because it was logged daily while the true driver was sampled monthly.

Figure inspection is here for a different reason: not a measured failure in the
simulations, which had no figures, but a standing requirement — verification
means looking at the output, including figure panels and tables.

These skills exist to make those failures hard. An explicit reframing checkpoint was also tested across all four studies
and dropped: it produced both the best and the worst run, with no consistent
benefit.

## evals

[`evals/`](evals/README.md) is the harness these skills were validated with: an
agent is given a brief whose premise is wrong, a budget, a noisy hidden world
and nobody to ask, and what it *did* is scored from the lab's request log rather
than from its report. A scenario is five files, so a new story is a new
directory — see [`evals/SCENARIO.md`](evals/SCENARIO.md). The round-4 world that
produced the findings above ships as
[`evals/scenarios/tethra4`](evals/scenarios/tethra4), and a scripted scenario
runs the whole harness in CI without a model.

```bash
python3 evals/runeval.py check evals/scenarios/tethra4
python3 evals/runeval.py run   evals/scenarios/tethra4 --arms bare,with-skills --runs 2
```

## Install

```bash
npx skills add jowch/skills
# or a single skill
npx skills add jowch/skills --skill verification-strategy
```

## Tests

Every script is tested in both directions: the good case passes and the
known-bad case fails. A check that cannot fail proves nothing.

```bash
python3 -m unittest discover -s tests -v
```

Requires Pillow, PyYAML and NumPy. `poppler-utils` (for PDF) and ImageMagick or
librsvg (for SVG) are needed to rasterize vector figures; the related tests skip
without them.

## License

MIT — see [`LICENSE`](./LICENSE).

### Third-party content

Four skills derive from [pstack](https://github.com/cursor/plugins/tree/main/pstack)
by Lauren Tan, used under the MIT License: `correct` verbatim, and
`verification-strategy`, `maintain-verification-strategy` and `claim-ledger` as
adaptations. Each of those directories carries its own copy of the upstream
license as `LICENSE.pstack`, because a skill is installed one directory at a
time and the notice has to travel with the files it covers.
[`NOTICE`](./NOTICE) records what derives from what and reproduces the license
in full. Tests fail if an adapted skill is missing either.
