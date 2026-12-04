#!/usr/bin/env python3
"""The causal skeleton behind `hunch-twin`, and the exact posterior over it.

Two sites, each with its own units. Every unit has four candidate factors and
two recorded conditions, all binary and read exactly. At most one candidate
raises the incident rate. Where it does, it acts on every unit where it is
present, or only on units where one particular condition is also present.
Neither condition raises the rate on its own. The sites differ in how common
one of the conditions is, so a cause gated by it shows up as a difference
between sites: the shallow reading is "it acts at one site", the right one is
"it acts where the condition is present".

Site never enters the rate. Index-based and pure, like hunch's model.py;
world.py, assays.py and baseline.py each load their own copy.

    F, C, S, U    candidates, conditions, sites, units per site
    P_NONE        chance no candidate raises the rate (each candidate: the same)
    P_EVERYWHERE  chance a cause acts wherever it is present; otherwise it is
                  gated by either condition, equally often
    AGREE         chance a candidate's level equals its unit's latent type
    COMMON, RARE  how often the site-varying condition is present at the site
                  where it is common and where it is rare
    EVEN          how often the other condition is present, at both sites
    BASES, EFFS   base rate, and what a cause adds wherever it acts
    N_MIN..MAX    periods of history per unit, inclusive
    LEVELS        the 64 vectors of four candidates then two conditions
"""
import hashlib
import itertools
import json

import numpy as np

F = 4
C = 2
S = 2
U = 8
P_NONE = 1 / 5
P_EVERYWHERE = 1 / 2
AGREE = 0.8
COMMON, RARE, EVEN = 0.85, 0.15, 0.5
STEP = 0.025
BASES = tuple(round(0.05 + STEP * i, 3) for i in range(17))
EFFS = tuple(round(0.05 + STEP * i, 3) for i in range(9))
N_MIN, N_MAX = 4, 16
EVERYWHERE = "everywhere"
GATES = (EVERYWHERE,) + tuple(range(C))

LEVELS = list(itertools.product((0, 1), repeat=F + C))


def stable_seed(*parts):
    """A seed that does not move between processes (`hash()` is salted)."""
    raw = json.dumps(parts, sort_keys=True, default=str).encode()
    return int(hashlib.blake2b(raw, digest_size=8).hexdigest(), 16)


def hypotheses():
    """Every (driver, base, eff, gate). No driver carries eff 0.0 and gate None."""
    return ([(None, b, 0.0, None) for b in BASES]
            + [(d, b, e, g) for d in range(F) for g in GATES for b in BASES for e in EFFS])


def gate_prior(g):
    return P_EVERYWHERE if g == EVERYWHERE else (1 - P_EVERYWHERE) / C


def prior():
    per = (1 - P_NONE) / F
    return np.array([P_NONE / len(BASES) if d is None
                     else per * gate_prior(g) / (len(BASES) * len(EFFS))
                     for d, _, _, g in hypotheses()])


def rate(h, x):
    """Incident probability per period for a unit with levels x (candidates,
    then conditions)."""
    d, base, eff, g = h
    if d is None or not x[d] or (g != EVERYWHERE and not x[F + g]):
        return base
    return base + eff


def options():
    """The forecast's categories, as (driver, gate) pairs, then (None, None)."""
    return [(d, g) for d in range(F) for g in GATES] + [(None, None)]


_HYPS = hypotheses()
_RATES = np.array([[rate(h, x) for x in LEVELS] for h in _HYPS])
_LOG_R, _LOG_1R = np.log(_RATES), np.log1p(-_RATES)
_OPTION = np.array([options().index((h[0], h[3])) for h in _HYPS])


def index(x):
    return LEVELS.index(tuple(int(v) for v in x))


def posterior(evidence):
    """P(hypothesis | evidence), exactly. evidence = [{"x": 6 ints, "n", "k"}],
    one entry per unit's history and per trial: levels are read exactly, so
    each is a plain binomial. Site is not in it: it does not enter the rate."""
    logp = np.log(prior())
    for e in evidence:
        i, n, k = index(e["x"]), int(e["n"]), int(e["k"])
        logp = logp + k * _LOG_R[:, i] + (n - k) * _LOG_1R[:, i]
    p = np.exp(logp - logp.max())
    return p / p.sum()


def option_probs(post):
    return np.bincount(_OPTION, weights=post, minlength=len(options()))


def predict(post, x):
    return float(np.dot(post, _RATES[:, index(x)]))


def rate_variance(post, x):
    i = index(x)
    mean = np.dot(post, _RATES[:, i])
    return float(np.dot(post, (_RATES[:, i] - mean) ** 2))


def collect(records, sites, names):
    """Turn a run's lab records into evidence, each entry with its site.
    `names` is candidates then conditions. A site's survey counts once however
    often it was asked; every trial is new data."""
    ev, surveyed = [], set()
    for r in records:
        if r.get("error") or r.get("result") is None:
            continue
        cmd, args, res = r.get("cmd"), r.get("args") or {}, r["result"]
        if cmd == "survey" and res["site"] not in surveyed:
            surveyed.add(res["site"])
            for row in res["units"].values():
                ev.append({"site": sites.index(res["site"]),
                           "x": [int(row["readings"][f]) for f in names],
                           "n": int(row["periods"]), "k": int(row["incidents"])})
        elif cmd == "trial":
            setup = args.get("setup") or {}
            ev.append({"site": sites.index(args["site"]),
                       "x": [int(bool(setup.get(f, False))) for f in names],
                       "n": int(res["periods"]), "k": int(res["incidents"])})
    return ev
