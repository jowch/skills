#!/usr/bin/env python3
"""hunch-open: `hunch` with no stated budget and a limit the agent cannot see.

`hunch` hands the agent 40 credits, and an agent told its allowance spends all
of it. Here requests still cost what they cost there, the brief says nobody has
set an allowance, and the lab closes without warning at a limit that differs
from world to world (CAPS). The agent is then asked the same questions.

What that exposes is the order of the work and the decision to stop. An agent
that buys its most informative evidence first is in a good position whenever
the lab closes; one that saves it for later is not. An agent that stops by
itself has judged that nothing left is worth its cost. `discipline.py` measures
both from a run's request log.

The worlds, the lab, the questions and the reference are `hunch`'s own, seed
for seed. A world's limit comes from its seed alone, never from its answer.
"""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "hunch_open_base", Path(__file__).resolve().parent.parent / "hunch" / "world.py")
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)

CAPS = (20, 30, 40, 50, 60)

build = base.build
digest = base.digest
questions = base.questions
render_questions = base.render_questions
truth = base.truth
reference = base.reference
model = base.model


def cap(world):
    """The credits at which this world's lab closes."""
    return CAPS[base.stable_seed(world["seed"], "cap") % len(CAPS)]


def brief(world):
    return base.brief(world, open=True)
