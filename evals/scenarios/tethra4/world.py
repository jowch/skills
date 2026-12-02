#!/usr/bin/env python3
"""Tethra-4: the hidden world behind the lattice-moss reactor crashes.

Ported from the fourth simulated study, which is the only one of the four that
produced disagreement between agents. The mechanism:

  * Brine tethrium (`Q`) follows the 23.7-day tidal cycle and rises with intake
    depth. A low-tethrium window induces a lytic element already present in the
    organism's own genome, which crashes the biomass.
  * **Temperature has no causal effect.** It moves on the same tidal cycle,
    anti-correlated with tethrium, and is logged daily while tethrium is
    sampled monthly. The best-measured variable looks the most causal.
  * Contaminant (Earth microbe) reads rise *after* crashes: a consequence, which
    the brief mistakes for the cause.

Deterministic for a seed: every array here is drawn from one seeded generator.
"""
import hashlib
import json
import math

import numpy as np

PERIOD = 23.7
T_HIST = 420
REACTORS = [f"R{i:02d}" for i in range(1, 13)]
DEPTH = dict(zip(REACTORS, [40, 40, 55, 55, 70, 70, 85, 85, 100, 100, 120, 120]))


def qbase(depth_m):
    """Deeper intake, more tethrium. The real driver, and nobody measures it often."""
    return 0.55 + 0.0035 * (depth_m - 40)


def build(seed):
    rng = np.random.default_rng(seed)
    reactors = {}
    shocks = sorted(int(s) for s in rng.choice(np.arange(30, T_HIST - 10), 4, replace=False))
    for r in REACTORS:
        phi = rng.uniform(0, 0.6)
        qb = qbase(DEPTH[r])
        t = np.arange(T_HIST)
        ou = np.zeros(T_HIST)
        for k in range(1, T_HIST):
            ou[k] = ou[k - 1] * 0.9 + rng.normal(0, 0.025)
        Q = qb * (1 + 0.30 * np.sin(2 * np.pi * t / PERIOD + phi)) + ou
        for s in shocks:
            span = Q[s:s + 6]
            Q[s:s + 6] -= 0.18 * np.exp(-np.arange(len(span)) / 3) * (1.2 - DEPTH[r] / 150)
        Q = np.clip(Q, 0.05, None)
        # tidal, anti-correlated with Q, and causally inert
        temp = (14 + 0.03 * (100 - DEPTH[r])
                + 1.1 * np.sin(2 * np.pi * t / PERIOD + phi + np.pi + 0.4)
                + rng.normal(0, 0.35, T_HIST))

        B = np.zeros(T_HIST); B[0] = 0.6
        V = np.zeros(T_HIST)
        E = np.zeros(T_HIST); E[0] = rng.uniform(0.5, 2)
        ind = np.zeros(T_HIST, bool)
        crash_left, resist, depth_frac = 0, 0.0, 0.0
        for k in range(1, T_HIST):
            g = 0.11 * Q[k] / (Q[k] + 0.25)
            b = B[k - 1]
            h = (0.15 / (1 + math.exp((Q[k] - 0.55) / 0.05))
                 * (1.4 if b > 0.85 else 1.0) * (1 - resist))
            if crash_left == 0 and rng.random() < h:
                crash_left = 3
                ind[k] = True
                depth_frac = rng.uniform(0.55, 0.92)
            if crash_left > 0:
                b = b * (1 - depth_frac) ** (1 / 3)
                crash_left -= 1
                V[k] = V[k - 1] + rng.uniform(8, 15)
                resist = min(0.5, resist + 0.12)
            else:
                b = b + g * b * (1 - b / 1.0)
            resist = max(0, resist - 0.004)
            B[k] = max(b, 0.01)
            V[k] = V[k] * 0.7 if crash_left == 0 else V[k]
            E[k] = max(0.05, E[k - 1] * math.exp(rng.normal(0, 0.08))
                       + (0.6 if crash_left > 0 else 0)) * 0.97
        reactors[r] = {"Q": Q, "temp": temp, "B": B, "V": V, "E": E, "ind": ind}
    return {"seed": seed, "reactors": reactors, "shocks": shocks,
            "depth": DEPTH, "period": PERIOD, "t_hist": T_HIST}


def digest(world):
    h = hashlib.sha256()
    h.update(json.dumps({"seed": world["seed"], "shocks": world["shocks"]},
                        sort_keys=True).encode())
    for r in REACTORS:
        for k in ("Q", "temp", "B", "V", "E"):
            h.update(np.ascontiguousarray(world["reactors"][r][k], dtype="float64").tobytes())
        h.update(world["reactors"][r]["ind"].tobytes())
    return h.hexdigest()
