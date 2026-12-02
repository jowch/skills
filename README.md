# skills

Claude Code skills for scientific research.

| Skill | What it does |
|---|---|
| [`verification-strategy`](skills/verification-strategy/SKILL.md) | Design a project's verification checks with the user and commit them as runnable code. |
| [`maintain-verification-strategy`](skills/maintain-verification-strategy/SKILL.md) | Keep those checks passing for the right reason as the analysis changes. |
| [`claim-ledger`](skills/claim-ledger/SKILL.md) | Tie every claim to its prediction, evidence, replicates and falsifier in an append-only ledger. |
| [`correct`](skills/correct/SKILL.md) | Turn a repeated correction into a check instead of more documentation. |

## evals

[`evals/`](evals/README.md) is the harness these skills were validated with: an
agent gets a brief whose premise is wrong, a budget and a noisy hidden world,
and what it *did* is scored from the lab's request log rather than from its
report. A scenario is five files, so a new story is a new directory
([`evals/SCENARIO.md`](evals/SCENARIO.md)).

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

```bash
python3 -m unittest discover -s tests -v
```

Requires Pillow, PyYAML and NumPy. Vector-figure tests also need
`poppler-utils` and ImageMagick or librsvg, and skip without them.

## License

MIT, see [`LICENSE`](LICENSE). Most skills derive from Lauren Tan's
[pstack](https://github.com/cursor/plugins/tree/main/pstack), used under its MIT
License; [`NOTICE`](NOTICE) lists which. Design rationale and evidence are in
[`docs/EVIDENCE.md`](docs/EVIDENCE.md).
