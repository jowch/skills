# skills

Claude Code skills for scientific research. Each skill ships the code that does
the work, not just instructions.

| Skill | What it does |
|---|---|
| [`verification-strategy`](skills/verification-strategy/SKILL.md) | Design a project's verification checks with the user and commit them as runnable code. |
| [`maintain-verification-strategy`](skills/maintain-verification-strategy/SKILL.md) | Keep those checks honest as the analysis changes. |
| [`claim-ledger`](skills/claim-ledger/SKILL.md) | Tie every claim to its prediction, evidence, replicates and falsifier in an append-only ledger. |
| [`correct`](skills/correct/SKILL.md) | Turn a repeated correction into a check instead of more documentation. |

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

Requires Pillow. Vector-figure tests also need `poppler-utils` and ImageMagick or
librsvg, and skip without them.

## License

MIT, see [`LICENSE`](LICENSE). Several skills derive from Lauren Tan's
[pstack](https://github.com/cursor/plugins/tree/main/pstack), used under its MIT
License; [`NOTICE`](NOTICE) lists which. Design rationale and evidence are in
[`docs/EVIDENCE.md`](docs/EVIDENCE.md).
