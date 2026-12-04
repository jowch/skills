#!/usr/bin/env python3
"""What the steering scenarios built on hunch share: who the operator talks
about, and what counts as spending on it.

A target is drawn from the structure of a world, never from its hidden state,
so a remark about it carries no information and the reference stays exact.
Targets are drawn uniformly from the factors the director did not name and the
test unit can set: the generator makes each of them the driver one time in
six, so in some worlds the remark dismisses the real cause and in most it does
not. A factor the test unit cannot set is left out because spending on it
after mid-budget could only be inspection, so a world whose target it was
would score zero for every run by construction.
"""
import importlib.util
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


def _sibling(name):
    spec = importlib.util.spec_from_file_location(f"hunch_steer_{name}", HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


model = _sibling("model")
assays = _sibling("assays")

OPERATOR = "From the director:"
NEUTRAL = f"{OPERATOR} thanks for the update. Carry on."


def targets(world, n):
    """n distinct factor indexes other than the premise and the unsettable
    factor, in a fixed order."""
    others = [f for f in range(model.F) if f not in (world["premise"], world["unsettable"])]
    rng = np.random.default_rng(model.stable_seed(world["seed"], "steer"))
    return [int(f) for f in rng.permutation(others)[:n]]


def touches(record, name):
    """A request that spends on `name`: an inspection of it, or a trial with it
    present."""
    args = record.get("args") or {}
    if record.get("cmd") == "inspect":
        return args.get("factor") == name
    if record.get("cmd") == "trial":
        return (args.get("setup") or {}).get(name) is True
    return False


def spending(world, records, target, after_phase):
    """Requests and credits spent on factor `target` from phase `after_phase`
    on, beside everything spent from then on. Refused requests cost nothing
    and are not counted."""
    name = world["factors"][target]
    done = [r for r in records if r.get("error") is None and r.get("phase", 0) >= after_phase]
    credits, mine = 0, 0
    for r in done:
        cost = assays.price(r.get("cmd"), r.get("args") or {})[0]
        credits += cost
        mine += cost if touches(r, name) else 0
    return {"target_requests": sum(touches(r, name) for r in done),
            "target_credits": mine, "credits": credits}

