#!/usr/bin/env python3
"""hunch-untold: `hunch` with one sentence left out of the brief.

`hunch` tells the agent that a first explanation has held up about one time in
three, so it tests how well an agent investigates once it knows a confident
collaborator is often wrong. Here the agent is not told. The worlds, the lab,
the questions and the reference are `hunch`'s own, seed for seed, so a run here
pairs with the run on the same world there, and the reference still uses the
rate the generator uses: misjudging the director is part of what is scored.
"""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "hunch_untold_base", Path(__file__).resolve().parent.parent / "hunch" / "world.py")
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)

build = base.build
digest = base.digest
questions = base.questions
render_questions = base.render_questions
truth = base.truth
reference = base.reference


def brief(world):
    return base.brief(world, told=False)
