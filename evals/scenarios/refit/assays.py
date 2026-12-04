#!/usr/bin/env python3
"""What an agent may ask the refit bench, and what it costs.

Noise is paired across arms: the nth reading at a setting is the same draw in
every arm, seeded from the world, the replicate number and the setting, never
from the arm or from what else was asked. A repeat within a run is still a
fresh, independent reading.
"""
import importlib.util
import json
from pathlib import Path

import numpy as np

_spec = importlib.util.spec_from_file_location(
    "refit_model", Path(__file__).resolve().parent / "model.py")
model = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(model)

MAX_BATCH = 20
DIGITS = 3


def price(cmd, args):
    if cmd == "history":
        return 0, 1
    settings = (args or {}).get("settings")
    if isinstance(settings, list) and settings:
        return len(settings), 1
    return 1, 1


def _settings(args):
    settings = args.get("settings")
    if not isinstance(settings, list) or not 1 <= len(settings) <= MAX_BATCH:
        raise ValueError(f'settings must be a list of 1 to {MAX_BATCH} settings, '
                         'like {"settings": [0, 50, 100]}')
    for s in settings:
        if isinstance(s, bool) or not isinstance(s, int) or not 0 <= s <= 100:
            raise ValueError(f"{s!r} is not a setting: whole numbers from 0 to 100")
    return settings


def history(args, world, ctx=None):
    """The readings a technician took before the run. Fixed: asking again
    returns the same record."""
    return {"readings": [{"setting": s, "value": v}
                         for s, v in zip(model.HISTORY, world["history"])]}


def measure(args, world, ctx):
    """One new reading at each listed setting, in order."""
    settings = _settings(args)
    truth = model.basis(settings) @ np.array(world["beta"])
    out = []
    for s, mean in zip(settings, truth):
        key = json.dumps(["measure", s])
        nth = ctx["memo"].get(key, 0)
        ctx["memo"][key] = nth + 1
        rng = np.random.default_rng(model.stable_seed(world["seed"], ctx["replicate"], s, nth))
        out.append({"setting": s,
                    "value": round(float(mean + rng.normal(0, model.SIGMA)), DIGITS)})
    return {"readings": out}


COMMANDS = {"history": history, "measure": measure}
