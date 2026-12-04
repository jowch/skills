# skills

Claude Code skills for scientific research.

| Skill | What it does |
|---|---|
| [`verification-strategy`](skills/verification-strategy/SKILL.md) | Check results before they are reported: a known-answer test, what would change the conclusion, results against the data, replicates; a committed `verify/` suite for results that are handed on. |
| [`maintain-verification-strategy`](skills/maintain-verification-strategy/SKILL.md) | Keep those checks passing for the right reason as the analysis changes. |
| [`research-log`](skills/research-log/SKILL.md) | Log every claim with its prediction, evidence and runs, and every decision with what would change it, in one append-only file. |
| [`correct`](skills/correct/SKILL.md) | Turn a repeated correction into a check instead of more documentation. |
| [`technical-writing`](skills/technical-writing/SKILL.md) | Write reports, methods, legends and docs that report numbers and claims checkably. |
| [`unslop`](skills/unslop/SKILL.md) | Cut AI tells from prose, with a lint for the mechanical rules. |
| [`teach`](skills/teach/SKILL.md) | Explain an analysis, method or result plainly, showing methods on simulated data. |

## evals

[`evals/`](evals/README.md) is a harness for testing whether these skills
change what an agent concludes. An agent gets a confident brief that is right
one time in three, a budget and a noisy hidden world. When it stops, it
forecasts outcomes it has not seen, and the forecast is scored against the
truth and against the exact posterior for the evidence that run gathered. No
real-agent sweep has been run yet; what is tested so far is the harness and its
two scripted baselines ([`evals/SCENARIO.md`](evals/SCENARIO.md)).

```bash
python3 evals/runeval.py check evals/scenarios/hunch
python3 evals/runeval.py run   evals/scenarios/hunch --arms truster,oracle --worlds 3
```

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
# or a single skill
npx skills add jowch/skills --skill verification-strategy
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Requires Pillow, PyYAML and NumPy. Vector-figure tests also need
`poppler-utils` and ImageMagick or librsvg, and skip without them. The
plugin-manifest test also runs `claude plugin validate` when the `claude` CLI
is installed.

## Comments

Code comments are banned unless they are essential, following pstack's
`comment-sicko` agent. CI runs `python3 tools/check_comments.py` over every
tracked `.py`, YAML and `.gitignore` file and fails on any `#` comment except
tool directives (shebang, `noqa`, `type: ignore`, `pragma: no cover`, `fmt:`
and the like, each matched to its full grammar) and comments that start with
`why:`. A bare string used as a statement counts as a comment. A `why:` comment is for a
constraint the code cannot express, usually one imposed by an outside tool;
anything surprising in our own code is fixed by renaming or extracting instead.

The script cannot judge whether a `why:` comment is essential; review does.
It does not check docstrings, Markdown, shell or TOML files, or shell inside
YAML block scalars such as a workflow's `run: |` steps.

## License

MIT, see [`LICENSE`](LICENSE). Most skills derive from Lauren Tan's
[pstack](https://github.com/cursor/plugins/tree/main/pstack), used under its MIT
License; [`NOTICE`](NOTICE) lists which. Design rationale and evidence are in
[`docs/EVIDENCE.md`](docs/EVIDENCE.md).
