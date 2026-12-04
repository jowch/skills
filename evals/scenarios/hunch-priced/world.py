#!/usr/bin/env python3
"""hunch-priced: `hunch` where evidence costs something.

In `hunch` credits are free, so a run that spends all forty loses nothing for
it. Here the brief says what each credit adds to the score of the cause
question, and `priced` (driver expected loss + PRICE x credits) is the score to
compare arms on. The worlds, the lab, the questions and the reference are
`hunch`'s own, seed for seed, so a run here pairs with the run on the same
world there. The rate questions are still asked and scored, unpriced.
"""
import importlib.util
import string
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


base = _load(HERE.parent / "hunch" / "world.py", "hunch_priced_base")
_baseline = _load(HERE / "baseline.py", "hunch_priced_world_baseline")
PRICE = _baseline.PRICE

build = base.build
digest = base.digest
questions = base.questions
render_questions = base.render_questions
truth = base.truth
reference = base.reference

PRICED = string.Template("""
## What evidence costs

Your answer to which candidate, if any, is the cause will be scored by log
loss, in nats: lower is better. Every credit you spend adds $price to that
score.
""")


def brief(world):
    """hunch's brief, then the price, from the constant the score uses."""
    text = base.brief(world)
    cut = text.index("The simulator's source code")
    return text[:cut] + PRICED.substitute(price=f"{PRICE:g}").lstrip("\n") + "\n" + text[cut:]


def gate(scenario):
    return _load(HERE / "stopping.py", "hunch_priced_world_stopping").gate(scenario)
