# skills

Claude Code skills for scientific research. Each one ships the code that does
the work, because prose goes stale and nothing fails when prose is wrong.

| Skill | What it does |
|---|---|
| [`verification-strategy`](skills/verification-strategy/SKILL.md) | Design a project's verification layer with the user and commit it as runnable checks. Renders figures at final size for inspection, and audits that every output is checked against a reference, inspected at its current hash, and covered by a check that provably fails on a known-bad input. |
| [`claim-ledger`](skills/claim-ledger/SKILL.md) | Tie every claim to its evidence, sample size, replicate count and falsifier. Refuses a causal claim that rests on one replicate or names no measured rivals. |
| [`correct`](skills/correct/SKILL.md) | Turn a repeated correction into a check instead of another line of documentation. Vendored from [pstack](https://github.com/cursor/plugins/tree/main/pstack). |

## Why these three

They come from four simulated studies run with autonomous agents, in which the
brief's premise was wrong and the data was noisy and underdetermined. The
transcripts and the world models are the evidence behind each design choice.

What the agents did **not** need help with: rejecting a wrong premise, spotting
confounding, refusing to treat pseudo-replicates as independent, or finding a
latent subgroup. They did all of that unprompted. A skill that re-explained
those would be prose nobody needs.

What they got wrong, every time:

- **No replication.** Across four studies, not one agent spent any budget on
  repeating a condition. Every one spent it all on new conditions.
- **Overclaiming from one noisy result.** One agent called a single curve "the
  one result that could not happen" if its hypothesis were true. The effect was
  real and three parallel runs measured it.
- **Trusting the best-measured variable.** In a world where temperature had no
  causal effect at all, two of four agents named it a cause, because it was
  logged daily while the true driver was sampled monthly.
- **Not looking at their own figures** unless told to.

`verification-strategy` and `claim-ledger` exist to make those four failures
hard. An explicit reframing checkpoint was also tested across all four studies
and dropped: it produced both the best and the worst run, with no consistent
benefit.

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

Requires Pillow. `poppler-utils` (for PDF) and ImageMagick or librsvg (for SVG)
are needed to rasterize vector figures; the related tests skip without them.

## License

MIT — see [`LICENSE`](./LICENSE).

### Third-party content

`skills/correct/SKILL.md` is a verbatim copy of the `correct` skill from
[pstack](https://github.com/cursor/plugins/tree/main/pstack), used under the MIT
License, Copyright (c) 2026 Lauren Tan. Its license is kept alongside it at
[`skills/correct/LICENSE.pstack`](skills/correct/LICENSE.pstack).
