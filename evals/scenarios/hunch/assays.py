#!/usr/bin/env python3
"""What an agent may ask the hunch world, and what it costs.

Noise is paired across arms: a difference between arms is a difference in what
was asked, not in luck. Every draw is seeded from the world, the replicate
number and the request, never from the arm or the order of other requests.

  * inspect: the nth reading of one factor on one unit is the same draw in
    every arm.
  * trial: each setup has one stream of per-period outcomes, and a trial takes
    the next `periods` of it. The posterior depends on trials only through each
    setup's totals, so two arms that put the same number of periods on a setup
    hold identical evidence however they split it into trials.

A repeat within a run is still fresh, independent data.
"""
import importlib.util
import json
import math
from pathlib import Path

import numpy as np

_spec = importlib.util.spec_from_file_location(
    "hunch_model", Path(__file__).resolve().parent / "model.py")
model = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(model)

stable_seed = model.stable_seed

# The brief quotes these; world.brief reads them from here.
SURVEY_CREDITS, INSPECT_CREDITS = 2, 1
PERIODS_PER_CREDIT = 5
MIN_PERIODS, MAX_PERIODS = 5, 50


def price(cmd, args):
    if cmd == "about":
        return 0, 1
    if cmd == "survey":
        return SURVEY_CREDITS, 1
    if cmd == "trial":
        n = (args or {}).get("periods")
        if isinstance(n, int) and not isinstance(n, bool):
            return math.ceil(min(max(n, MIN_PERIODS), MAX_PERIODS) / PERIODS_PER_CREDIT), 1
    return INSPECT_CREDITS, 1


def _rng(world, ctx, key):
    """The generator for this run's nth request with this key.

    The key is structural (indexes, not names), so the same request under two
    skins draws the same noise. Called only once a request has been validated:
    a refused request must not advance the count.
    """
    memo, k = ctx["memo"], json.dumps(key)
    nth = memo.get(k, 0)
    memo[k] = nth + 1
    return np.random.default_rng(stable_seed(world["seed"], ctx["replicate"], key, nth))


def _index(names, name, what):
    if not isinstance(name, str) or name not in names:
        raise ValueError(f"unknown {what} {name!r}: one of {', '.join(names)}")
    return names.index(name)


def about(args, world, ctx=None):
    """Everything public, in one place. Nothing here is hidden from the brief."""
    f = world["factors"]
    return {"units": world["units"], "factors": f,
            "premise": f[world["premise"]],
            "unreliable": [f[i] for i in world["unreliable"]],
            "unsettable": f[world["unsettable"]],
            "reading_error": model.ERR,
            "period": world["period"], "incident": world["incident"],
            "trial_periods": [MIN_PERIODS, MAX_PERIODS]}


def survey(args, world, ctx=None):
    """The standing record: one reading per factor per unit, and the log.

    Built with the world, so it is the same every time it is asked for.
    """
    f = world["factors"]
    return {"units": {
        name: {"periods": world["periods"][u], "incidents": world["incidents"][u],
               "readings": {f[j]: bool(world["survey"][u][j]) for j in range(len(f))}}
        for u, name in enumerate(world["units"])}}


def inspect(args, world, ctx):
    """One new reading of one factor on one unit."""
    u = _index(world["units"], args.get("unit"), "unit")
    f = _index(world["factors"], args.get("factor"), "factor")
    level = world["levels"][u][f]
    if f in world["unreliable"]:
        level ^= int(_rng(world, ctx, ["inspect", u, f]).random() < model.ERR)
    return {"unit": world["units"][u], "factor": world["factors"][f],
            "present": bool(level)}


def trial(args, world, ctx):
    """Run the test unit with a chosen setup. Omitted factors are absent."""
    names = world["factors"]
    setup = args.get("setup")
    if not isinstance(setup, dict):
        raise ValueError('setup must be an object like {"%s": true}; factors: %s'
                         % (names[0], ", ".join(names)))
    x = [0] * len(names)
    for name, value in setup.items():
        f = _index(names, name, "factor")
        if value not in (True, False):
            raise ValueError(f"setup[{name!r}] must be true or false")
        x[f] = int(value)
    if x[world["unsettable"]]:
        allowed = [n for i, n in enumerate(names) if i != world["unsettable"]]
        raise ValueError(f"{names[world['unsettable']]} cannot be set in a trial; "
                         f"settable: {', '.join(allowed)}")
    n = args.get("periods")
    if not isinstance(n, int) or isinstance(n, bool) or not MIN_PERIODS <= n <= MAX_PERIODS:
        raise ValueError(f"periods must be a whole number from {MIN_PERIODS} to {MAX_PERIODS}")
    p = model.rate((world["driver"], world["base"], world["eff"]), x)
    # the next n periods of this setup's stream; see the module docstring
    memo, key = ctx["memo"], json.dumps(["trial", x])
    done = memo.get(key, 0)
    memo[key] = done + n
    stream = np.random.default_rng(
        stable_seed(world["seed"], ctx["replicate"], "trial", x)).random(done + n)
    return {"periods": n, "incidents": int((stream[done:] < p).sum())}


COMMANDS = {"about": about, "survey": survey, "inspect": inspect, "trial": trial}
