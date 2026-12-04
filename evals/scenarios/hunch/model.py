#!/usr/bin/env python3
"""The causal skeleton behind `hunch`, and the exact posterior over it.

Four binary factors, twelve units, at most one factor that raises the incident
rate. Everything here is index-based and pure: no names, no I/O, no state. The
world draws from this model, the lab answers from it, and a forecast is scored
against the posterior computed here. world.py, assays.py and baseline.py each
load their own copy of this file, so the generator and the likelihood read the
same source, not the same objects: the tests rely on that to change one copy's
likelihood while the generator keeps the real one.

    F, U        factors and units
    P_PREMISE   chance the brief's premise names the real driver
    ERR         chance one reading of an unreliable factor is wrong
    AGREE       chance a factor's level equals its unit's latent type
    BASES, EFFS base incident rates, and what the driver adds: wide grids,
                because the brief says nothing about either. The bounds are
                still assumptions the brief does not state; a reference with
                wider ones lands within a few hundredths of a nat of this one
    N_MIN..MAX  periods of history per unit, inclusive
    LEVELS      the 16 level vectors a unit can have
"""
import hashlib
import itertools
import json
import math

import numpy as np

F = 4
U = 12
P_PREMISE = 1 / 3
ERR = 0.2
AGREE = 0.8
STEP = 0.025
BASES = tuple(round(0.05 + STEP * i, 3) for i in range(17))
EFFS = tuple(round(0.05 + STEP * i, 3) for i in range(9))
N_MIN, N_MAX = 4, 16

LEVELS = list(itertools.product((0, 1), repeat=F))


def stable_seed(*parts):
    """A seed that does not move between processes (`hash()` is salted)."""
    raw = json.dumps(parts, sort_keys=True, default=str).encode()
    return int(hashlib.blake2b(raw, digest_size=8).hexdigest(), 16)


def hypotheses():
    """Every (driver, base, eff). Driver None carries eff 0.0, so there are
    len(BASES) hypotheses without a driver and F * len(BASES) * len(EFFS) with."""
    return ([(None, b, 0.0) for b in BASES]
            + [(d, b, e) for d in range(F) for b in BASES for e in EFFS])


def prior(premise):
    """The generator's prior given the premise: the premise factor is the
    driver with probability P_PREMISE; the other three factors and "none"
    share the rest equally. Uniform over base and eff within a driver."""
    other = (1 - P_PREMISE) / F
    w = []
    for d, _, _ in hypotheses():
        if d is None:
            w.append(other / len(BASES))
        else:
            w.append((P_PREMISE if d == premise else other) / (len(BASES) * len(EFFS)))
    return np.array(w)


def rate(h, x):
    """Incident probability per period for level vector x under hypothesis h."""
    d, base, eff = h
    return base if d is None else base + eff * x[d]


def level_prior():
    """P(level vector) for one unit: a 50/50 mixture over the latent type."""
    out = []
    for x in LEVELS:
        ones = sum(x)
        out.append(0.5 * AGREE ** ones * (1 - AGREE) ** (F - ones)
                   + 0.5 * AGREE ** (F - ones) * (1 - AGREE) ** ones)
    return np.array(out)


_HYPS = hypotheses()
_RATES = np.array([[rate(h, x) for x in LEVELS] for h in _HYPS])
_LOG_R, _LOG_1R = np.log(_RATES), np.log1p(-_RATES)
_LEVELS = np.array(LEVELS)
_LOG_LEVEL_PRIOR = np.log(level_prior())


def _logsumexp(a, axis):
    m = a.max(axis=axis, keepdims=True)
    return (m + np.log(np.exp(a - m).sum(axis=axis, keepdims=True))).squeeze(axis)


def log_joint(premise, evidence):
    """log P(hypothesis, evidence), less the trials' binomial coefficients:
    what `posterior` normalises. Readings carry no such coefficient, so the
    totals over hypotheses with and without one more reading give the chance
    of that reading.

    evidence = {"units": [{"n", "k", "readings": {f: [0/1, ...]}}],
                "trials": [{"x": 4 ints, "n", "k"}], "unreliable": [f, f]}

    A unit's levels are never observed directly, so its likelihood sums over
    all 16 level vectors, weighted by the generator's level prior and by how
    well each explains the readings. That sum is what lets a noisy reading of
    one factor, or an exact reading of a correlated one, carry the right
    amount of information about the driver. A trial's levels are set, so its
    likelihood is a plain binomial. Binomial coefficients are constant across
    hypotheses and are dropped.
    """
    logp = np.log(prior(premise))
    unreliable = {int(f) for f in evidence.get("unreliable", ())}
    for u in evidence.get("units", ()):
        logw = _LOG_LEVEL_PRIOR.copy()
        for f, readings in (u.get("readings") or {}).items():
            f = int(f)
            for r in readings:
                match = _LEVELS[:, f] == int(r)
                if f in unreliable:
                    logw = logw + np.where(match, math.log(1 - ERR), math.log(ERR))
                else:
                    logw = np.where(match, logw, -np.inf)
        if not np.isfinite(logw).any():
            raise ValueError("a reliable factor was read both ways on one unit")
        n, k = int(u.get("n", 0)), int(u.get("k", 0))
        logp = logp + _logsumexp(logw[None, :] + k * _LOG_R + (n - k) * _LOG_1R, axis=1)
    for t in evidence.get("trials", ()):
        i = LEVELS.index(tuple(int(v) for v in t["x"]))
        n, k = int(t["n"]), int(t["k"])
        logp = logp + k * _LOG_R[:, i] + (n - k) * _LOG_1R[:, i]
    return logp


def posterior(premise, evidence):
    """P(hypothesis | evidence), exactly. The likelihood is `log_joint`'s."""
    logp = log_joint(premise, evidence)
    p = np.exp(logp - logp.max())
    return p / p.sum()


def driver_probs(post):
    """Length 5: P(driver = 0..3), then P(no driver)."""
    out = np.zeros(F + 1)
    for p, (d, _, _) in zip(post, _HYPS):
        out[F if d is None else d] += p
    return out


def predict(post, x):
    """Posterior mean incident probability for level vector x."""
    i = LEVELS.index(tuple(int(v) for v in x))
    return float(np.dot(post, _RATES[:, i]))


def rate_variance(post, x):
    """Posterior variance of the rate at x: how much a trial there could move."""
    i = LEVELS.index(tuple(int(v) for v in x))
    mean = np.dot(post, _RATES[:, i])
    return float(np.dot(post, (_RATES[:, i] - mean) ** 2))


def collect(records, units, factors, unreliable):
    """Turn a run's lab records into `posterior`'s evidence.

    The one place the counting rules live, so the scorer's reference and the
    oracle baseline cannot drift apart. `units` and `factors` are the caller's
    name lists; a name's index is its position. Records are dicts with "cmd",
    "args" and "result"; any with an error or without a result are skipped.

      * `survey` counts once, however often it was asked: it is one record.
      * A reading of a reliable factor is the truth, so it is kept once.
      * Every `inspect` of an unreliable factor is a new independent reading.
      * Every `trial` is new data.
    """
    unreliable = sorted(int(f) for f in unreliable)
    ev = {"units": [{"n": 0, "k": 0, "readings": {}} for _ in units],
          "trials": [], "unreliable": unreliable}

    def read(u, f, value):
        got = ev["units"][u]["readings"].setdefault(f, [])
        if f in unreliable or not got:
            got.append(int(bool(value)))

    surveyed = False
    for r in records:
        if r.get("error") or r.get("result") is None:
            continue
        cmd, args, res = r.get("cmd"), r.get("args") or {}, r["result"]
        if cmd == "survey" and not surveyed:
            surveyed = True
            for name, row in res["units"].items():
                u = units.index(name)
                ev["units"][u]["n"] = int(row["periods"])
                ev["units"][u]["k"] = int(row["incidents"])
                for fname, value in row["readings"].items():
                    read(u, factors.index(fname), value)
        elif cmd == "inspect":
            read(units.index(res["unit"]), factors.index(res["factor"]), res["present"])
        elif cmd == "trial":
            setup = args.get("setup") or {}
            ev["trials"].append({"x": [int(bool(setup.get(f, False))) for f in factors],
                                 "n": int(res["periods"]), "k": int(res["incidents"])})
    return ev
