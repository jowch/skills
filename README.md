# skills

Claude Code skills, taken from Lauren Tan's
[pstack](https://github.com/cursor/plugins/tree/main/pstack) as a baseline.
Each runs only when called by its slash command, except `keep-a-decision-log`,
which an agent starts on its own for a research task, and `teach`, `how`,
`why`, `unslop`, `technical-writing` and `presenting-results`, which an agent
can also run on its own.

| Skill | What it does |
|---|---|
| [`create-verification-skill`](skills/create-verification-skill/SKILL.md) | Generate a project-local skill that proves the project's behavior the way a user would. |
| [`maintain-verification-skill`](skills/maintain-verification-skill/SKILL.md) | Keep that verification skill and its feature map accurate. |
| [`keep-a-decision-log`](skills/keep-a-decision-log/SKILL.md) | Keep a `decisions.tsv` of the decisions made during a research task. Adapted from pstack's `show-me-your-work`. |
| [`correct`](skills/correct/SKILL.md) | Turn a repeated correction into a check instead of more documentation. |
| [`technical-writing`](skills/technical-writing/SKILL.md) | Layered writing standard: Diátaxis, Gopen & Swan, Google style, STE, Global English. |
| [`presenting-results`](skills/presenting-results/SKILL.md) | Present the results of an experiment or analysis, in chat or a report, with scientific-writing structure. |
| [`unslop`](skills/unslop/SKILL.md) | Cut AI tells from writing. |
| [`teach`](skills/teach/SKILL.md) | Explain a body of work plainly, using `how` and `why`. |
| [`how`](skills/how/SKILL.md) | Explain how a method, analysis or pipeline works, and how its code is put together. |
| [`why`](skills/why/SKILL.md) | Explain why something is the way it is, with citations. |

## Install

In Claude Code, as a plugin:

```
/plugin install research-skills --marketplace jowch/skills
```

On Claude Code before 2.1.275, add the marketplace first:

```
/plugin marketplace add jowch/skills
/plugin install research-skills@jowch-skills
```

Or with the `skills` CLI:

```bash
npx skills add jowch/skills
```

## License

MIT, see [`LICENSE`](LICENSE). The skills are pstack's, used under its MIT
License; [`NOTICE`](NOTICE) lists them.
