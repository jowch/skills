# skills

Claude Code skills, split into three plugins that install separately from one
marketplace.

| Plugin | Add it to |
|---|---|
| [`general-skills`](#general-skills) | Any project |
| [`research-skills`](#research-skills) | Data analyses, experiments and investigations |
| [`review-skills`](#review-skills) | Repositories where pull requests are reviewed by a separate session |

## Install

From a project's directory, add the marketplace and the plugins that project needs. Run
these in a shell:

```bash
claude plugin marketplace add jowch/skills --scope project
claude plugin install general-skills@jowch-skills --scope project
claude plugin install research-skills@jowch-skills --scope project
claude plugin install review-skills@jowch-skills --scope project
```

`--scope project` records both in the project's `.claude/settings.json`. Leave it out
to have the plugins in every project.

With the `skills` CLI, name the skills you want:

```bash
npx skills add jowch/skills --skill unslop
```

[`CHANGELOG.md`](CHANGELOG.md) lists what changed in each version, including what to do
when a skill moves or is removed.

## general-skills

| Skill | What it does |
|---|---|
| [`how`](plugins/general-skills/skills/how/SKILL.md) | Explain how a method, analysis or pipeline works, and how its code is put together. |
| [`why`](plugins/general-skills/skills/why/SKILL.md) | Explain why something is the way it is, with citations. |
| [`teach`](plugins/general-skills/skills/teach/SKILL.md) | Explain a body of work plainly, using `how` and `why`. |
| [`technical-writing`](plugins/general-skills/skills/technical-writing/SKILL.md) | Layered writing standard: Diátaxis, Gopen & Swan, Google style, STE, Global English. |
| [`unslop`](plugins/general-skills/skills/unslop/SKILL.md) | Cut AI tells from writing. |
| [`show-proof`](plugins/general-skills/skills/show-proof/SKILL.md) | Prove that a result or feature is correct with plots, screenshots, video or output the user can look at. |
| [`correct`](plugins/general-skills/skills/correct/SKILL.md) | Verify a correction, then turn a repeated mistake into a check instead of more documentation. |

The plugin also gives Claude Opus 5 [writing guidance](plugins/general-skills/hooks/opus-5-writing.md)
when a session starts on that model or switches to it. Switching needs Claude Code
2.1.251 or later. If Claude Code switches by itself after a safeguard stops another
model, the guidance starts with your next message, not with the reply it retries.

Claude Code doesn't always tell the plugin which model is running. Then the guidance
loads anyway, and its first line tells other models to ignore it. The `skills` CLI
doesn't install this part.

## research-skills

| Skill | What it does |
|---|---|
| [`create-verification-skill`](plugins/research-skills/skills/create-verification-skill/SKILL.md) | Write or update a project's own verification skill: how to run its analyses or features, and what each should show if it is correct. |
| [`keep-a-decision-log`](plugins/research-skills/skills/keep-a-decision-log/SKILL.md) | Keep a `decisions.tsv` of the decisions made during a research task. Adapted from pstack's `show-me-your-work`. |
| [`presenting-results`](plugins/research-skills/skills/presenting-results/SKILL.md) | Tell the user what an experiment or analysis run found, in a chat message. |
| [`scientific-figures`](plugins/research-skills/skills/scientific-figures/SKILL.md) | Keep text off research figures and put it in the caption. |

These work without `general-skills`, but `technical-writing` and `unslop` there help
with written reports.

## review-skills

| Skill | What it does |
|---|---|
| [`request-pr-review`](plugins/review-skills/skills/request-pr-review/SKILL.md) | Open a pull request, answer each review and merge if the project allows it. The author's side. |
| [`review-pr`](plugins/review-skills/skills/review-pr/SKILL.md) | Review a pull request in full once, then only the fixes and new commits. The reviewer's side. |
| [`coordinate-pr-review`](plugins/review-skills/skills/coordinate-pr-review/SKILL.md) | Start the reviewer, connect it to the author and bring decisions to the user. Optional. |

The author and reviewer run in **separate Claude Code sessions**, and the pull
request is the record of the review:

- Marking the PR ready for review starts the loop.
- Each blocking finding is an inline review thread that only the reviewer resolves.
- An approval covers one commit. A later commit needs a new approval, unless it only
  merges the base branch and leaves the PR's own changes identical.
- The author shows evidence that the change works, such as output, plots or
  screenshots, and the reviewer reruns it.
- Both sides check CI.

### Recommended GitHub settings

In a ruleset for the default branch, turn on **Require status checks to pass** and
**Require conversation resolution before merging**. GitHub then refuses to merge
while CI is red or a blocking finding is open.

### Setup

The author and reviewer skills need an authenticated [GitHub CLI](https://cli.github.com/).
Run `gh auth login` first.

A Claude project's coordinator may not have the plugin installed. Add this line to the
project instructions, which every session in the project reads:

> For PR review, the coordinator follows
> https://raw.githubusercontent.com/jowch/skills/main/plugins/review-skills/skills/coordinate-pr-review/SKILL.md

### Usage

In the session that owns the branch:

> "Open a PR and get it reviewed" triggers `request-pr-review`.

In a second session you start:

> "Review PR #123" triggers `review-pr`.

In a session that coordinates others:

> "Get PR #123 reviewed" triggers `coordinate-pr-review`.

The author and reviewer skills also support a `--once` mode for a single round.

## License

MIT, see [`LICENSE`](LICENSE). Most of the general and research skills are adapted from
Lauren Tan's [pstack](https://github.com/cursor/plugins/tree/main/pstack), used under its
MIT License. [`NOTICE`](NOTICE) lists the third-party content.
