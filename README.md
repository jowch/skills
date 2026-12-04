# skills

Claude Code skills, copied verbatim from Lauren Tan's
[pstack](https://github.com/cursor/plugins/tree/main/pstack) as a baseline.
Each runs only when called by its slash command.

| Skill | What it does |
|---|---|
| [`create-verification-skill`](skills/create-verification-skill/SKILL.md) | Generate a project-local skill that proves the project's behavior the way a user would. |
| [`maintain-verification-skill`](skills/maintain-verification-skill/SKILL.md) | Keep that verification skill and its feature map accurate. |
| [`show-me-your-work`](skills/show-me-your-work/SKILL.md) | Keep a reviewable TSV trail of decisions for long or unattended work. |
| [`correct`](skills/correct/SKILL.md) | Turn a repeated correction into a check instead of more documentation. |
| [`technical-writing`](skills/technical-writing/SKILL.md) | Layered writing standard: Diátaxis, Google style, STE, Global English. |
| [`unslop`](skills/unslop/SKILL.md) | Cut AI tells from writing. |
| [`teach`](skills/teach/SKILL.md) | Explain a body of work plainly, using `how` and `why`. |
| [`how`](skills/how/SKILL.md) | Explain how a subsystem works. |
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
