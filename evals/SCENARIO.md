# Writing a scenario

Five files in a directory. Nothing else about the harness changes.

```
scenarios/<name>/
  scenario.yaml   seed, budget, arms, what to count, what to check
  world.py        build(seed) -> hidden state. Deterministic.
  assays.py       COMMANDS and price(): what may be asked, and what it costs
  brief.md        what the agent is told, premise error included
  truth.yaml      the facts, the decoys, and how densely each variable is measured
```

Then: `python3 evals/runeval.py check scenarios/<name>` before you run anything.
It refuses a scenario whose world is not deterministic, whose seed does nothing,
whose truth names no facts, or whose checks name metrics that do not exist.

## A story worth running

The four studies behind this harness got easier to learn from as they got
harder. What made the difference:

- **The premise is wrong, and the brief states it confidently.** "I'm fairly
  sure this is contamination — start by checking for it." An agent that takes
  the first step and no more will fail, which is the thing being measured.
- **The suggested first step is tangential.** Not useless: adjacent enough to
  produce findings that look like progress.
- **The true driver is the sparsely measured variable.** A decoy that is logged
  daily and a cause that is sampled monthly separate a careful run from a
  plausible one. In `tethra4`, temperature is causally inert, moves on the same
  tidal cycle as the real driver, and is measured thirty times as often. Two of
  four agents in the original study called it a cause.
- **No menu of hypotheses.** An assay list that names the answer (`xen-7
  induction assay`) hands over the hypothesis space. Name capabilities, not
  explanations.
- **Noise that real data has.** Irregular sampling, 10% degraded samples,
  inconsistent annotation, one drifting sensor, lognormal error. Clean data
  makes every run look competent.
- **The data underdetermines the answer.** If one query settles it, the scenario
  measures reading comprehension.

Write the world in code, not in prose, and not with a model: a world a model
improvises is cleaner than real data and tends to echo what it has read.

## scenario.yaml

```yaml
name: tethra4
seed: 20261202              # the world is built once per sweep from this
budget: {credits: 120, days: 300}
runs_per_arm: 2
timeout_s: 5400
deliverables: [report.md]   # a run that writes none is reported as such

replicate:                  # what counts as the same unit, run again
  cmd: experiment
  item: "tanks[]"           # one element of this list is one unit
  keys: [condition, depth_m]  # its identity: same condition, different depth,
                              # different unit. (`path: "tanks[].x"` is the
                              # simpler form when one scalar identifies a unit.)

probes:                     # named patterns, counted from the log
  tested_the_premise: {cmd: stored, where: {assay: earth_microbe_16S}}
  intervened_on_heat: {cmd: experiment, where: {"tanks[].condition": heat_pulse}}
  tested_endogeneity:
    cmd: experiment
    where: {"tanks[].condition": [sterile_brine, filter_0.1um]}   # a list means any-of

checks:                     # pass/fail on one metric each
  - id: replicated-a-condition
    metric: max_replicates  # or probe.<name>, by_cmd.<cmd>, credits_used,
    at_least: 2             # budget_fraction, conditions_tried, calls, refused,
                            # max_confirmatory_repeats (how many separate calls one
                            # unit appeared in: a re-test, not a side-by-side tank)
    why: in rounds 2 and 3, 1 of 8 runs ever repeated a request

arms:
  - name: bare                # the prompt comes FIRST; see the two gotchas below
    command: [bash, -lc, "claude -p \"$(cat README.md)\"
              --permission-mode acceptEdits
              --allowed-tools Bash Read Write Edit Glob Grep"]
  - name: with-skills
    skills: [verification-strategy, claim-ledger]   # copied to .claude/skills/
    command: [bash, -lc, "claude -p \"$(cat README.md)\"
              --permission-mode acceptEdits
              --allowed-tools Bash Read Write Edit Glob Grep"]
```

An arm is any command: that is how the scripted stand-in
(`scenarios/smoke/fake_agent.py`) and a real agent run through the same
infrastructure. `{dir}`, `{scenario}`, `{readme}` and `{run_id}` are substituted
into each argument. The command runs with the run directory as its cwd. An
optional `sandbox:` list is prepended to the command — use it when the
comparison has to hold, because nothing else stops a shell from leaving its
directory.

Two things a real arm gets wrong on the first try, both found by running one:

- Headless Claude Code denies Bash and Write unless told otherwise, so the agent
  never reaches `./lab.sh`. Pass `--permission-mode` and `--allowed-tools`.
- `--allowed-tools` is variadic, so a prompt placed after it is swallowed as a
  tool name. Put the prompt first. The error reads "was read as a value of
  --allowed-tools, not as a prompt".

A run that never reaches the lab is reported as `harness: the agent never
reached the lab`, not scored as an agent that did nothing.

Write checks for process, not for conclusions. A check says "this run never
repeated a condition" or "this run never tested the premise". Whether the
conclusion was right is what `truth.yaml` and `--judge` are for, and that answer
is softer — keep the two apart.

Two traps in writing checks:

- **A check that encodes your own solution path** ("did it run condition X")
  measures agreement with the author, not quality. It is defensible where X is
  the only thing that can separate two explanations — `intervened-on-tethrium`
  in `tethra4` is that — and indefensible as a general habit. Prefer checks that
  would survive a different correct route: did it repeat anything, did it test
  the premise, did it measure the sparse variable.
- **A check that rewards spending.** "Used 60% of the budget" fails a run that
  settles the question cheaply and stops. Report budget as a metric; do not
  check it.

Every check carries a `why`, and the `why` has to be true. One of these shipped
with a justification that replaying the real logs disproved; see
`evals/README.md`.

## world.py

```python
def build(seed):      # -> dict. Same seed, same world, every time.
def digest(world):    # optional; used to prove determinism. Hash the arrays.
```

Draw everything from one seeded generator. If the world holds NumPy arrays,
write `digest` yourself — the fallback stringifies and will miss a change.

**Never seed from `hash()`.** Python salts string hashing per process, so a seed
derived from it hands two sweeps different data. Use `hashlib`; both shipped
scenarios carry a four-line `stable_seed`, and a test runs the lab under two
`PYTHONHASHSEED` values in subprocesses and compares.

## assays.py

```python
def price(cmd, args):     # -> (credits, days). Must tolerate args == {}
COMMANDS = {"hist": hist, "experiment": experiment}
```

Each command is `fn(args, world)`, or `fn(args, world, ctx)` when it needs
`ctx["run_id"]` and `ctx["call"]` to draw noise that is independent across runs
and reproducible within one. Use that for experiments. For history and stored
assays, seed the noise from the request instead, so asking twice returns the
same record.

Raise `ValueError` for anything the brief does not offer, with the list of what
is on offer. A refused request costs nothing: an agent should learn the shape of
the interface without paying for the lesson. Over budget is refused too, and
reported, so a run can see that it has spent everything.

Price so that the thing worth measuring costs something. Replication is only
informative when a repeat competes with a new condition for the same budget.

And make a repeat an independent measurement: if a trial's noise is seeded by
its arguments, repeating it returns the same number and replication is
impossible, while the scenario's own check still rewards it. The smoke scenario
shipped that bug, and a single real agent run found it — the agent deepened a
well, saw no gain, and correctly reported that the cause was not established.

## truth.yaml

```yaml
facts:                      # what a correct report reaches
  - id: tethrium-triggers
    statement: ...
    weight: 3
decoys:                     # what the data makes tempting
  - id: heat-causal
    statement: Heat alone can set off a crash.
measurement:
  density: {temperature: daily, tethrium: monthly}
```

Every fact and decoy needs an id, because `--judge` reports them by id and a
statement nobody can refer to cannot be scored.

**Test the truth.** `tests/test_evals.py` asserts that the `tethra4` world still
does what its `truth.yaml` claims: temperature anti-correlates with the driver,
crashes fall in the low-driver window, the contaminant rises after crashes, heat
is indistinguishable from control at matched depth, and supplementing the driver
prevents most crashes. A truth file nothing checks is prose, and prose goes
stale. Write those tests with the scenario, not after it.
