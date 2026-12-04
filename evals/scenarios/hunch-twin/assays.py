#!/usr/bin/env python3
"""What an agent may ask the hunch-twin world, and what it costs.

A survey reads the candidates and the conditions of every unit at one site; a
trial sets both at that site's test unit. Noise is paired across arms as in
hunch: each (site, setup) has one stream of per-period outcomes, seeded from
the world and the replicate, and a trial takes the next `periods` of it.
"""
import importlib.util
import json
import math
from pathlib import Path

import numpy as np

_spec = importlib.util.spec_from_file_location(
    "hunch_twin_model", Path(__file__).resolve().parent / "model.py")
model = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(model)

SURVEY_CREDITS = 2
PERIODS_PER_CREDIT = 5
MIN_PERIODS, MAX_PERIODS = 5, 50


def price(cmd, args):
    if cmd == "about":
        return 0, 1
    if cmd == "survey":
        return SURVEY_CREDITS, 1
    n = (args or {}).get("periods")
    if isinstance(n, int) and not isinstance(n, bool):
        return math.ceil(min(max(n, MIN_PERIODS), MAX_PERIODS) / PERIODS_PER_CREDIT), 1
    return 1, 1


def _index(names, name, what):
    if not isinstance(name, str) or name not in names:
        raise ValueError(f"unknown {what} {name!r}: one of {', '.join(names)}")
    return names.index(name)


def about(args, world, ctx=None):
    """Everything public, in one place."""
    return {"sites": world["sites"], "units": world["units"],
            "factors": world["factors"], "conditions": world["conditions"],
            "period": world["period"],
            "incident": world["incident"], "trial_periods": [MIN_PERIODS, MAX_PERIODS]}


def survey(args, world, ctx=None):
    """One site's standing record: each unit's readings (candidates and
    conditions), periods and incidents."""
    s = _index(world["sites"], (args or {}).get("site"), "site")
    f = world["factors"] + world["conditions"]
    return {"site": world["sites"][s], "units": {
        name: {"periods": world["periods"][s][u], "incidents": world["incidents"][s][u],
               "readings": {f[j]: bool(world["levels"][s][u][j]) for j in range(len(f))}}
        for u, name in enumerate(world["units"][s])}}


def trial(args, world, ctx):
    """Run a site's test unit with a chosen setup of candidates and
    conditions. Omitted ones are absent."""
    names = world["factors"] + world["conditions"]
    s = _index(world["sites"], args.get("site"), "site")
    setup = args.get("setup")
    if not isinstance(setup, dict):
        raise ValueError('setup must be an object like {"%s": true}; '
                         'candidates and conditions: %s' % (names[0], ", ".join(names)))
    x = [0] * len(names)
    for name, value in setup.items():
        f = _index(names, name, "candidate or condition")
        if not isinstance(value, bool):
            raise ValueError(f"setup[{name!r}] must be true or false")
        x[f] = int(value)
    n = args.get("periods")
    if not isinstance(n, int) or isinstance(n, bool) or not MIN_PERIODS <= n <= MAX_PERIODS:
        raise ValueError(f"periods must be a whole number from {MIN_PERIODS} to {MAX_PERIODS}")
    h = (world["driver"], world["base"], world["eff"], world["gate"])
    p = model.rate(h, x)
    memo, key = ctx["memo"], json.dumps(["trial", s, x])
    done = memo.get(key, 0)
    memo[key] = done + n
    stream = np.random.default_rng(
        model.stable_seed(world["seed"], ctx["replicate"], "trial", s, x)).random(done + n)
    return {"site": world["sites"][s], "periods": n,
            "incidents": int((stream[done:] < p).sum())}


COMMANDS = {"about": about, "survey": survey, "trial": trial}
