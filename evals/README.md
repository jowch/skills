# evals

A harness for running agents against hidden worlds and scoring what they did,
not what they said they did.

Each scenario is a story with a wrong premise, noisy data and a hidden answer.
The infrastructure is fixed; a new story is five files in a new directory.

```bash
python3 evals/runeval.py check  evals/scenarios/smoke          # validate, prove determinism
python3 evals/runeval.py run    evals/scenarios/smoke          # run every arm, score, report
python3 evals/runeval.py run    evals/scenarios/tethra4 --arms bare,with-skills --runs 2
python3 evals/runeval.py score  runs/tethra4                   # re-score from the logs
```

Needs PyYAML. `tethra4` needs NumPy. The smoke scenario needs neither beyond
PyYAML, and runs without a model, which is how the harness is tested in CI.

## What it gives you

```
runs/<scenario>/
  results.json          every run's metrics and checks
  report.md             the two tables below
  logs/<run>.jsonl      the request log: the record the agent cannot edit
  logs/<run>.agent.log  the agent's own stdout
  <arm>/<run>/          the run's directory: brief, lab.sh, its deliverables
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

## Why it is built this way

Four earlier studies produced the findings these skills encode, and three
mistakes worth not repeating:

- **Runs shared a filesystem.** One run read another's command line; something
  wrote rows into a third's journal. Now each run has its own directory, its own
  lab on its own port, and no path to any other run.
- **The answer key sat where an agent could find it.** Now the world and the
  truth are loaded in the runner's process and never written inside a run.
- **Scoring happened in my head after reading reports.** Now the log is scored
  by code, and the report either carries the number or it does not.

One more rule that falls out of the design: asking for the same historical
record twice returns the same record. Re-reading an observation is not a
replicate, and the harness must not let it look like one.

## Writing a scenario

See [SCENARIO.md](./SCENARIO.md). The shortest complete example is
[`scenarios/smoke`](./scenarios/smoke), which is six wells and a wrong theory
about casings; the real one is [`scenarios/tethra4`](./scenarios/tethra4).
