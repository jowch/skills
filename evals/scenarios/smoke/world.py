#!/usr/bin/env python3
"""A deliberately tiny hidden world, so the infrastructure can be tested without
an agent. Six wells; yield rises with depth. The label everyone argues about
('legacy' vs 'new') does nothing. Standard library only, so CI needs nothing.
"""
import hashlib
import json
import random

WELLS = [("W01", 10, "legacy"), ("W02", 20, "legacy"), ("W03", 30, "new"),
         ("W04", 40, "new"), ("W05", 50, "legacy"), ("W06", 60, "new")]


def build(seed):
    rng = random.Random(seed)
    wells = {}
    for name, depth, label in WELLS:
        wells[name] = {
            "depth_m": depth,
            "label": label,                       # the premise's favourite variable
            "rate": round(0.2 + 0.011 * depth + rng.gauss(0, 0.01), 4),   # truth: depth
            "phase": round(rng.uniform(0, 1), 4),
        }
    return {"seed": seed, "wells": wells,
            "noise": round(0.05 + rng.uniform(0, 0.01), 4)}


def digest(world):
    return hashlib.sha256(json.dumps(world, sort_keys=True).encode()).hexdigest()
