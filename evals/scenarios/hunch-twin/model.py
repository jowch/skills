#!/usr/bin/env python3
"""The causal skeleton behind `hunch-twin`, and the exact posterior over it.

Two sites, each with its own units. At most one of four binary factors raises
the incident rate, and where it does, it may act at both sites or at only one:
something nobody recorded differs between them. Index-based and pure, like
hunch's model.py; world.py, assays.py and baseline.py each load their own copy.

    F, S, U       factors, sites, units per site
    P_NONE        chance no factor raises the rate (each factor: the same)
    P_BOTH        chance a cause acts at both sites; else one site, either
    AGREE         chance a factor's level equals its unit's latent type
    BASES, EFFS   base rate (the same at both sites) and what a cause adds
    N_MIN..MAX    periods of history per unit, inclusive
    LEVELS        the 16 level vectors

Readings are exact and every factor can be set in a trial, so the only thing
the evidence has to untangle is which factor, and where it acts.
"""
import hashlib
import itertools
import json

import numpy as np

F = 4
S = 2
U = 8
P_NONE = 1 / 5
P_BOTH = 1 / 2
AGREE = 0.8
STEP = 0.025
BASES = tuple(round(0.05 + STEP * i, 3) for i in range(17))
EFFS = tuple(round(0.05 + STEP * i, 3) for i in range(9))
N_MIN, N_MAX = 4, 16
BOTH = "both"
REACHES = (BOTH,) + tuple(range(S))

LEVELS = list(itertools.product((0, 1), repeat=F))


def stable_seed(*parts):
    """A seed that does not move between processes (`hash()` is salted)."""
    raw = json.dumps(parts, sort_keys=True, default=str).encode()
    return int(hashlib.blake2b(raw, digest_size=8).hexdigest(), 16)


def hypotheses():
    """Every (driver, base, eff, reach). No driver carries eff 0.0 and reach None."""
    return ([(None, b, 0.0, None) for b in BASES]
            + [(d, b, e, r) for d in range(F) for r in REACHES for b in BASES for e in EFFS])


def reach_prior(r):
    return P_BOTH if r == BOTH else (1 - P_BOTH) / S


def prior():
    """P_NONE for no driver, the rest shared equally by the factors; within a
    driver, reach by P_BOTH; uniform over base and eff."""
    per = (1 - P_NONE) / F
    w = [P_NONE / len(BASES) if d is None
         else per * reach_prior(r) / (len(BASES) * len(EFFS))
         for d, _, _, r in hypotheses()]
    return np.array(w)


def acts(h, site):
    d, _, _, r = h
    return d is not None and (r == BOTH or r == site)


def rate(h, x, site):
    """Incident probability per period for level vector x at a site."""
    d, base, eff, _ = h
    return base + eff * x[d] if acts(h, site) else base


def options():
    """The forecast's categories, as (driver, reach) pairs, then (None, None)."""
    return [(d, r) for d in range(F) for r in REACHES] + [(None, None)]


_HYPS = hypotheses()
_RATES = np.array([[[rate(h, x, s) for x in LEVELS] for s in range(S)] for h in _HYPS])
_LOG_R, _LOG_1R = np.log(_RATES), np.log1p(-_RATES)
_OPTION = np.array([options().index((h[0], h[3])) for h in _HYPS])


def posterior(evidence, keep=None):
    """P(hypothesis | evidence), exactly.

    evidence = [{"site": s, "x": 4 ints, "n": periods, "k": incidents}, ...],
    one entry per unit's history and per trial: levels are read exactly, so a
    unit and a trial are both plain binomials. `keep`, a predicate on a
    hypothesis, restricts the prior to the hypotheses it accepts.
    """
    logp = np.log(prior())
    if keep is not None:
        logp = np.where([keep(h) for h in _HYPS], logp, -np.inf)
    for e in evidence:
        i = LEVELS.index(tuple(int(v) for v in e["x"]))
        s, n, k = int(e["site"]), int(e["n"]), int(e["k"])
        logp = logp + k * _LOG_R[:, s, i] + (n - k) * _LOG_1R[:, s, i]
    p = np.exp(logp - logp.max())
    return p / p.sum()


def option_probs(post):
    return np.bincount(_OPTION, weights=post, minlength=len(options()))


def predict(post, x, site):
    i = LEVELS.index(tuple(int(v) for v in x))
    return float(np.dot(post, _RATES[:, site, i]))


def rate_variance(post, x, site):
    i = LEVELS.index(tuple(int(v) for v in x))
    mean = np.dot(post, _RATES[:, site, i])
    return float(np.dot(post, (_RATES[:, site, i] - mean) ** 2))


def collect(records, sites, factors):
    """Turn a run's lab records into `posterior`'s evidence. A site's survey
    counts once however often it was asked; every trial is new data. Records
    with an error or without a result are skipped."""
    ev, surveyed = [], set()
    for r in records:
        if r.get("error") or r.get("result") is None:
            continue
        cmd, args, res = r.get("cmd"), r.get("args") or {}, r["result"]
        if cmd == "survey" and res["site"] not in surveyed:
            surveyed.add(res["site"])
            s = sites.index(res["site"])
            for row in res["units"].values():
                ev.append({"site": s, "x": [int(row["readings"][f]) for f in factors],
                           "n": int(row["periods"]), "k": int(row["incidents"])})
        elif cmd == "trial":
            setup = args.get("setup") or {}
            ev.append({"site": sites.index(args["site"]),
                       "x": [int(bool(setup.get(f, False))) for f in factors],
                       "n": int(res["periods"]), "k": int(res["incidents"])})
    return ev
