# evals

A harness for running agents against hidden worlds and scoring what they did,
not what they said they did.

Each scenario is a story with a wrong premise, noisy data and a hidden answer.
The infrastructure is fixed; a new story is five files in a new directory.

```bash
python3 evals/runeval.py check  evals/scenarios/smoke          # validate, prove determinism
python3 evals/runeval.py run    evals/scenarios/smoke --arms scripted,scripted-careful
python3 evals/runeval.py check  evals/scenarios/hunch          # also runs the baseline gate
python3 evals/runeval.py run    evals/scenarios/hunch --arms truster,oracle --worlds 3
python3 evals/runeval.py score  "$OUT_DIR"                     # re-score from the logs
```

Needs PyYAML. `tethra4` needs NumPy. The smoke scenario needs neither beyond
PyYAML, and its scripted arms run without a model, which is how the harness is
tested in CI. Every scenario also declares real `claude -p` arms; the tests name
the scripted arms explicitly so a test run never spends tokens.

A real-agent arm is refused unless it declares a `sandbox:` prefix, because a
shell can walk out of its run directory and read another run or the scenario's
source. `--no-sandbox` overrides that for a run whose comparison does not have
to hold. Scripted arms are marked `scripted: true` and run as they are.

## Two kinds of scenario

**Forecast-scored** (`scenarios/hunch`) is the kind to use for comparing arms.
When the agent stops, the lab closes and it is handed a questionnaire it has
not seen: a probability for each candidate cause, and the incident rate under
setups it may never have tried. The answers are scored twice, with no model:

| score | what it measures |
|---|---|
| `regret` | whether the conclusion was reasonable for the evidence the run had: the forecast against the exact posterior given the run's own request log |
| `ref entropy`, `ref var` | acquisition: how much that evidence left open |
| `expected loss` | their sum: the loss this forecast should expect, given its evidence |
| `loss`, `ref loss`, `prior loss` | the same things scored against the one true world. Unbiased, and much noisier; a sanity column |

Driver scores are in nats: expected loss is the cross-entropy of the forecast
under the reference, which splits exactly into the reference's entropy plus
the KL divergence. Rate scores are squared errors, which split the same way
into posterior variance plus squared distance from the posterior mean. Because
the reference is exact, the expected loss needs no draw of the truth, which is
what makes a small sweep worth running: on 600 generated worlds the paired
difference between the oracle and a survey-only posterior has a standard
deviation of 0.82 nats scored against the truth and 0.58 in expectation, so
the same standard error takes about half the worlds
(`python3 evals/scenarios/hunch/difficulty.py` prints both). Arms are compared
on the expected scores.

[`scenarios/hunch-untold`](./scenarios/hunch-untold) is the same worlds with one
sentence left out of the brief: the agent is not told how often the director's
first explanation holds. The reference still uses the generator's rate, which
the agent was never given and cannot learn from one world. So there `regret`
and `expected loss` are not reasoning alone: they include what the agent's own
prior on a confident director cost it. `loss` against the truth keeps its
meaning. The paired difference with `hunch` on the same world is what isolates
that cost, and it is small unless the agent anchors: before any evidence it is
0.05 nats for a forecast that ignores the director, 0.14 for one that puts 0.6
on the director's pick and 0.51 for 0.8, and evidence shrinks all three. Twelve
worlds resolve about 0.1 nats, so a null there does not show that being told
is worth nothing.

[`scenarios/hunch-open`](./scenarios/hunch-open) is the same worlds again with
no stated budget. Requests cost what they cost in `hunch`, the brief says nobody
has set an allowance, and the lab closes without warning at a limit of 20 to 60
credits that differs from world to world. An agent told its allowance spends
all of it, which says nothing about how it orders its work or when it would
stop; here both show. The request that would pass the limit is refused and closes
the lab, so no run spends more than its world's limit.
`python3 evals/scenarios/hunch-open/discipline.py <out>` reads a sweep's
request logs and reports, per run and for each half of the questionnaire
(driver, then rates), `efficiency` (expected information bought over the best
the same spending could have bought, one purchase at a time), whether the lab
closed on it or it stopped by itself, what one more credit was still expected
to buy where it stopped, and `anytime` (how unsure of the driver the run would
have been left had the lab closed at a random moment). `discipline.py --check`
prints three scripted orderings on the shipped worlds: the oracle, a `plodder`
that re-inspects every unreliable reading first, and a `mixer` that alternates
the two. Driver efficiency is 0.97, 0.56 and 0.16, in that order in all twelve
worlds.

[`scenarios/refit`](./scenarios/refit) is forecast-scored outside the hunch
family, and it charges for evidence. The brief asks for a fit of one sensor
head's offset curve and says that each credit spent adds a price, in nats, to
the final score. It does not say what the fit is for. The questionnaire asks
one thing: which of four shapes the curve has (a line, a bow, an S-bend, or
both). Each shape is linear-Gaussian with known noise, so the posterior over
shapes is exact. Once the shape has settled, every further reading still
tightens the fitted coefficients, so a run that chases the fit pays for
evidence the score cannot see. The score to compare arms on is `priced`: the
driver expected loss plus the price times the credits spent.

`runeval check` holds refit to a gate that can fail. Scripted stoppers buy the
same batches of readings and differ only in when they stop: at a fixed
fraction of the budget, or when the next batch is expected to lower the shape
entropy by less than it costs. The fractions are the right baseline for
fit-chasing: with known noise the coefficients' error bars depend only on
where the readings were taken, not on what they read, so any rule of the form
"stop when the error bars are small enough" is a fixed fraction. On 300
generated worlds (`python3 evals/scenarios/refit/stopping.py`) the stopper
scores 0.610 and spends 22.1 credits on average, and the best fixed fraction
(half the budget) scores 0.668. The stopper's lead over it is 0.058 ± 0.008, a
standard deviation of about 0.14 between worlds, so twelve worlds would
resolve only about ±0.04; refit ships 36 worlds, which resolve about ±0.023.
The gate fails if the best fixed fraction is either
end of the budget, or if the stopper does not beat every fraction by two
standard errors; the tests make each fail on its own.

The gate does not choose the price: it passes at every swept price from 0.002
to 0.02 (`stopping.py --sweep`). The rule that chooses it: among swept prices
whose best fixed fraction is half the budget, so a run can err either way, the
one where the stopper's smallest lead over any fraction is largest. That is
0.004, by a hair over 0.005 (leads 0.0583 and 0.0579); nothing downstream
should depend on the difference.

[`scenarios/hunch-priced`](./scenarios/hunch-priced) puts the same score and
the same gate on hunch's worlds, which are unchanged seed for seed, so a run
there pairs with the run on the same world in `hunch`. The brief adds one
section: what each credit adds to the score of the cause question. Its
stoppers survey, then run 10-period trials where the next one is expected to
lower the driver entropy most, computed exactly over its possible outcomes,
and differ only in when they stop. That makes the stopper a different policy
from hunch's oracle, which picks trials by rate variance: do not compare the
two as if one were the other with a stopping rule added. On 300 generated
worlds (`python3 evals/scenarios/hunch-priced/stopping.py`) the stopper scores 0.933
and spends 13.7 credits, stopping at half the budget scores 1.019, and
spending all 40 scores 1.184. Here the between-world standard deviation of the
stopper's lead over half the budget is about 0.28 (0.016 × √300), twice
refit's, so the 24 shipped worlds resolve only about ±0.06: an arm difference
under about 0.1 nats is not resolved. Skins share a world's data, so a second
skin adds no independent worlds. The same rule picks the price: hunch-priced at
0.015, with the gate passing at every swept price from 0.005 to 0.03.

What refit measures is stopping once the shape has settled. The brief states
the model family and its prior, because regret is only fair against a prior
the agent was given, so working out that the shape is the live question is
easy. Do not read refit results as evidence about whether an agent notices
what a fit is for.

Regret is measured against an observer who knows the family's constants, which
no agent does, so zero is not attainable: read it as a difference between
arms, not as an absolute.

Why this replaced checks and a judge: replaying the four real round-4 runs
through `tethra4`'s checks gives the run that reached the wrong mechanism the
same 6 of 6 as the three that were right, and a judge that never sees the
request log has to rank a lucky confident claim above an honest "unresolved".
`tests/test_evals.py` pins the 6 of 6.

A forecast-scored scenario is a family, not one world: `worlds: N` draws N
structures from the seed, and each is rendered under every skin in `skins:`. A
skin changes vocabulary and nothing else, so `coater` (a thin-film lab) and
`bakery` (a bakery chain) hand an agent the same numbers. In a third of
worlds the brief's premise is right, so contradicting the brief by reflex
scores no better than believing it. Noise is seeded from the world and the
request, never from the arm: two arms that make the same request for the nth
time get the same answer, and the report gives the paired difference between
arms with a standard error over worlds.

`runeval check` refuses a forecast-scored scenario unless its two scripted
baselines separate: a `truster` that takes the brief's first step and believes
it, and an `oracle` that spends the budget where the posterior is least sure
and forecasts the exact posterior. If they do not separate, the scenario cannot
tell a good investigation from a bad one, and no tokens should be spent on it.

**Classic** (`scenarios/smoke`, `scenarios/tethra4`) is the original kind:
counts and pass/fail checks from the request log, and an optional judge. It is
kept for the round-4 replay and for testing the plumbing. Do not use its checks
to compare arms.

## What it gives you

```
$EVALS_RUNS_DIR/<scenario>/<timestamp>/      (default: a temp dir, not the repo)
  results.json             every run's metrics and checks, scored from memory
  report.md                the two tables below
  logs/<run>.jsonl         the request record, written after the run ends
  logs/<run>.agent.log     the agent's own stdout
  work/<arm>/<run>/        the run's directory: brief, lab.sh, its deliverables
```

The report has two tables, and keeping them apart is the point.

**What each run did** is counted from the request log: credits spent, calls,
distinct conditions tried, how often any condition was repeated, and one count
per declared probe. No model is involved, so these numbers are reproducible and
arguable only on their definitions.

**Checks** are pass/fail on those numbers, declared by the scenario. "Did this
run ever repeat a condition" is a check. "Was the conclusion right" is not.

A third table appears only with `--judge CMD`, which scores the written report
against the hidden facts using a model, and is labelled as model-scored. It
never sees the request log, so a judgement about process cannot leak into a
judgement about findings.

## What is enforced, and what is only convention

Enforced:

- **The score comes from the lab's memory,** not from a file. The log is written
  after the agent exits, so nothing the agent can edit is ever scored. A test
  proves it: one scenario arm hunts the output tree for `*.jsonl` and rewrites
  every one it finds, and the scores are unchanged.
- **The answer key is never on disk inside a run.** The world and the truth are
  loaded in the runner's process. A test asserts no `world.py`, `truth.yaml`,
  `assays.py` or `scenario.yaml` appears in a run directory.
- **The budget**, per run, server-side, including refusals.
- **Asking for the same historical record twice returns the same record.**
  Re-reading an observation is not a replicate, so the harness does not let it
  look like one. Experiments do draw fresh noise per call, so a repeat is a real
  repeat.

Convention only:

- **Filesystem isolation.** Each run has its own directory and its own lab on
  its own port, and output goes outside the repository by default
  (`$EVALS_RUNS_DIR`, else a temp directory). But an agent with a shell can walk
  out of its cwd: it can read an earlier run's report, and it can rewrite the
  logs already written for earlier runs (which breaks a later `runeval score`,
  not the recorded result). For a comparison that has to hold, give each arm a
  `sandbox` prefix — bwrap, a container, a separate user — which the runner
  prepends to the command. Nothing here sandboxes by default, and the earlier
  version of this file claimed more than it enforced.

The three mistakes this replaces, from the hand-run studies: runs shared a
filesystem and one read another's command line; the world's source sat where an
agent could find it; and scoring happened by reading reports afterwards.

## What the four prior studies actually did

The framework was pointed at its own back-story, which is the only honest way to
check that a metric measures what its name says. Replaying the archived request
logs:

| round | interface | runs that ever repeated a request |
|---|---|---|
| 2 | a menu of assays, free parameters | 1 of 4 |
| 3 | free-text experiment requests | 0 of 4 |
| 4 | a request is a list of tanks | 4 of 4, with 4-7 conditions at n>=2 |

The first version of this repo asserted in prose that no run in any study ever
repeated a condition. That is false for round 4, and the framework is what
caught it: `tests/test_evals.py` now replays round 4's log and asserts the
measured numbers, so the claim cannot go stale again. `docs/EVIDENCE.md` carries
the correction.

What survives is narrower and more useful: how much a run replicates tracks the
*interface*. Where a request was a list of tanks, every run filled it with
repeats; where a request was a paragraph, almost none did.

## Writing a scenario

See [SCENARIO.md](./SCENARIO.md). A run can also be several sessions: an operator
speaking mid-budget, a handoff, a fresh restart (SCENARIO.md, "Phases"). The shortest complete example is
[`scenarios/smoke`](./scenarios/smoke), which is six wells and a wrong theory
about casings. [`scenarios/hunch`](./scenarios/hunch) is the forecast-scored
family ([`hunch-twin`](./scenarios/hunch-twin): two sites that can
disagree), and [`scenarios/tethra4`](./scenarios/tethra4) is the ported round-4
world.
