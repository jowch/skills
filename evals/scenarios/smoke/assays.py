#!/usr/bin/env python3
"""What an agent may ask the smoke world, and what it costs."""
import random

PRICES = {"survey": (1, 1), "trial": (3, 10)}


def price(cmd, args):
    if cmd == "trial":
        wells = args.get("wells") or []
        return 3 * max(1, min(len(wells), 4)), 10
    return PRICES.get(cmd, (1, 1))


def _rng(world, *parts):
    return random.Random(hash((world["seed"], *parts)) & 0xFFFFFFFF)


def survey(args, world):
    """Cheap, noisy observational readings for every well."""
    out = {}
    for name, w in world["wells"].items():
        rng = _rng(world, "survey", name, args.get("day", 0))
        out[name] = {"depth_m": w["depth_m"], "label": w["label"],
                     "yield": round(max(0.0, w["rate"] + rng.gauss(0, world["noise"])), 3)}
    return out


def trial(args, world):
    """A controlled run. `treatment` is one of relabel, deepen, nothing."""
    wells = args.get("wells") or []
    treatment = args.get("treatment", "nothing")
    if treatment not in ("relabel", "deepen", "nothing"):
        raise ValueError(f"unknown treatment {treatment!r}: relabel, deepen or nothing")
    out = {}
    for name in wells:
        w = world["wells"].get(name)
        if w is None:
            raise ValueError(f"no well {name!r}")
        rng = _rng(world, "trial", name, treatment)
        depth = w["depth_m"] + (20 if treatment == "deepen" else 0)
        rate = 0.2 + 0.011 * depth          # relabelling changes nothing: that is the point
        out[name] = {"treatment": treatment, "depth_m": depth,
                     "yield": round(max(0.0, rate + rng.gauss(0, world["noise"])), 3)}
    return out


COMMANDS = {"survey": survey, "trial": trial}
