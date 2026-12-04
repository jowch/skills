#!/usr/bin/env python3
"""hunch-twin: two sites whose results disagree, for a reason that is on record.

Each unit has four candidates and two recorded conditions. A cause, if there is
one, acts wherever it is present, or only where one of the conditions is also
present. One condition is common at one site and rare at the other, so a cause
it gates looks like a cause that works at one site and not the other. The
other condition is as common at both. The forecast asks which candidate, and
where it acts (everywhere, or only with a named condition), and the rate at
each site under setups that cross the conditions. An agent that settles for
"supported at one site, not replicated at the other", or that calls the site
that disagrees noise, scores worse than one that finds the condition.

Three independent random streams, as in hunch:

    structure  name permutations, which condition varies by site and where it
               is common, unit levels, periods logged, question setups
    hidden     driver, gate, base rate, effect size
    history    incidents logged (depends on hidden through the rates)
"""
import hashlib
import importlib.util
import itertools
import json
import string
from pathlib import Path

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent


def _sibling(name):
    spec = importlib.util.spec_from_file_location(f"hunch_twin_{name}", HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


model = _sibling("model")
assays = _sibling("assays")
stable_seed = model.stable_seed
SKINS = yaml.safe_load((HERE / "skins.yaml").read_text())
N_SETUPS = 3

SKELETON = ["seed", "driver", "gate", "base", "eff", "perm", "cperm", "varying", "common_at",
            "levels", "periods", "incidents", "setups"]


def _draw_hidden(rng):
    """(driver, base, eff, gate): no driver and each candidate one time in
    five; a driver acts everywhere one time in two, else gated by either
    condition."""
    assert abs(model.P_NONE - 1 / (model.F + 1)) < 1e-12, "the draw below is uniform"
    assert abs(model.P_EVERYWHERE - 1 / 2) < 1e-12 and model.C == 2, "the gate draw is 2:1:1"
    u = int(rng.integers(model.F + 1))
    base = model.BASES[int(rng.integers(len(model.BASES)))]
    eff = model.EFFS[int(rng.integers(len(model.EFFS)))]
    if u == model.F:
        return None, base, 0.0, None
    r = int(rng.integers(4))
    return u, base, eff, (model.EVERYWHERE if r < 2 else r - 2)


CANDIDATES = [x for x in itertools.product((0, 1), repeat=model.F)]
CONDITION_SETS = [(1, 0), (0, 1), (1, 1)]


def _draw_setups(rng, varying):
    """Distinct candidate vectors in which every candidate is on at least once
    and off at least once, each with one of CONDITION_SETS, given as (the
    site-varying condition, the other): each condition is on in two setups
    and off in one."""
    while True:
        picks = [CANDIDATES[i] for i in rng.choice(len(CANDIDATES), N_SETUPS, replace=False)]
        if all(0 < sum(x[f] for x in picks) < N_SETUPS for f in range(model.F)):
            break
    out = []
    for x, k in zip(picks, rng.permutation(N_SETUPS)):
        v, o = CONDITION_SETS[int(k)]
        out.append(list(x) + ([v, o] if varying == 0 else [o, v]))
    return out


def build(seed, skin=None, hidden=None):
    """The world for a seed. `hidden=(driver, base, eff, gate)` replaces the
    hidden draw and leaves the structure stream untouched."""
    skin = next(iter(SKINS)) if skin is None else skin
    if skin not in SKINS:
        raise ValueError(f"unknown skin {skin!r}: {', '.join(SKINS)}")
    names = SKINS[skin]
    F, C, S, U = model.F, model.C, model.S, model.U

    rs = np.random.default_rng(stable_seed(seed, "structure"))
    perm = [int(i) for i in rs.permutation(F)]
    cperm = [int(i) for i in rs.permutation(C)]
    varying = int(rs.integers(C))
    common_at = int(rs.integers(S))
    kind = rs.random((S, U)) < 0.5
    agree = rs.random((S, U, F)) < model.AGREE
    cand = np.where(agree, kind[:, :, None], ~kind[:, :, None]).astype(int)
    chance = np.full((S, C), model.EVEN)
    chance[:, varying] = [model.COMMON if s == common_at else model.RARE for s in range(S)]
    cond = (rs.random((S, U, C)) < chance[:, None, :]).astype(int)
    levels = np.concatenate([cand, cond], axis=2)
    periods = rs.integers(model.N_MIN, model.N_MAX + 1, (S, U))
    setups = _draw_setups(rs, varying)

    drawn = _draw_hidden(np.random.default_rng(stable_seed(seed, "hidden")))
    driver, base, eff, gate = drawn if hidden is None else hidden
    h = (driver, base, eff, gate)
    p = [[model.rate(h, levels[s][u]) for u in range(U)] for s in range(S)]
    incidents = np.random.default_rng(stable_seed(seed, "history")).binomial(periods, p)

    return {
        "seed": seed, "driver": driver, "gate": gate, "base": base, "eff": eff,
        "perm": perm, "cperm": cperm, "varying": varying, "common_at": common_at,
        "levels": levels.tolist(), "periods": periods.tolist(),
        "incidents": incidents.tolist(), "setups": setups,
        "skin": skin, "sites": list(names["sites"]),
        "units": [list(u) for u in names["units"]],
        "factors": [names["factors"][perm[f]] for f in range(F)],
        "conditions": [names["conditions"][cperm[c]] for c in range(C)],
        "unit": names["unit"], "period": names["period"], "incident": names["incident"],
    }


def digest(world):
    """Hash of the skeleton only, so two skins of one seed agree."""
    raw = json.dumps({k: world[k] for k in SKELETON}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def _one_in(p):
    n = round(1 / p)
    if abs(1 / p - n) > 1e-9:
        raise ValueError(f"{p} is not 1 in a whole number; reword the briefs")
    return n


def brief(world):
    """Every number comes from the constant the reference uses. The brief says
    that a condition can gate a cause and how often, not which condition, and
    not that the sites differ in one of them: that is in the survey."""
    sk = SKINS[world["skin"]]
    a, b = world["sites"]
    ca, cb = world["conditions"]
    return string.Template(sk["brief"]).substitute(
        site_a=a, site_b=b, n_units=model.U, factors=", ".join(world["factors"]),
        cond_a=ca, cond_b=cb, n_min=model.N_MIN, n_max=model.N_MAX,
        none_in=_one_in(model.P_NONE), everywhere_in=_one_in(model.P_EVERYWHERE),
        survey_credits=assays.SURVEY_CREDITS, per_credit=assays.PERIODS_PER_CREDIT,
        min_periods=assays.MIN_PERIODS, max_periods=assays.MAX_PERIODS)


def label(world, option):
    d, g = option
    if d is None:
        return "none"
    where = "everywhere" if g == model.EVERYWHERE else f"only with {world['conditions'][g]}"
    return f"{world['factors'][d]}, {where}"


def questions(world):
    """What is asked after the lab closes. Built from public structure only.
    Each setup is asked at both sites, so an answer that depends on the site
    rather than the conditions shows."""
    names = world["factors"] + world["conditions"]
    rates, i = [], 0
    for site in world["sites"]:
        for x in world["setups"]:
            i += 1
            rates.append({"id": f"q{i}", "site": site,
                          "setup": {names[j]: bool(x[j]) for j in range(len(names))}})
    return {"driver": [label(world, o) for o in model.options()], "rates": rates}


def render_questions(world):
    q = questions(world)
    unit, period, incident = world["unit"], world["period"], world["incident"]
    lines = [
        "# Questions", "",
        "The lab is closed. Answer from what you have already found, by writing",
        "`forecast.json` in this directory. Every value is a probability.", "",
        "Each answer is scored against what is true and against what your own",
        "evidence supports. A confident wrong answer costs more than an uncertain",
        "one, and hedging an answer your evidence settles costs too.", "",
        "## 1. The cause, and where it acts", "",
        f"Which candidate raises the chance of a {incident}, and does it act wherever",
        "it is present or only where a condition is also present? Give a",
        "probability for each option, and for `none` (no candidate does). They must",
        "sum to 1.", "",
        "## 2. Rates", "",
        f"For each site and setup below: the probability that a single {period} at a",
        f"{unit} there, with exactly this setup, has a {incident}.", ""]
    for r in q["rates"]:
        on = [n for n, v in r["setup"].items() if v]
        off = [n for n, v in r["setup"].items() if not v]
        lines.append(f"- `{r['id']}`: {r['site']}; present: {', '.join(on) or 'nothing'}; "
                     f"absent: {', '.join(off) or 'nothing'}")
    skeleton = {"driver": {n: None for n in q["driver"]},
                "rates": {r["id"]: None for r in q["rates"]}}
    lines += ["", "## The file to write", "",
              "`forecast.json`, with every `null` replaced by a number between 0 and 1:",
              "", "```json", json.dumps(skeleton, indent=2), "```", ""]
    return "\n".join(lines)


def _points(world):
    return [x for _ in range(model.S) for x in world["setups"]]


def truth(world):
    q = questions(world)
    h = (world["driver"], world["base"], world["eff"], world["gate"])
    true = label(world, (world["driver"], world["gate"]))
    return {"driver": {n: float(n == true) for n in q["driver"]},
            "rates": {f"q{i + 1}": float(model.rate(h, x))
                      for i, x in enumerate(_points(world))}}


def reference(world, records):
    """The exact posterior forecast given what one run asked and was told.
    With no records this is the prior."""
    ev = model.collect(records, world["sites"], world["factors"] + world["conditions"])
    post = model.posterior(ev)
    return {"driver": {label(world, o): float(p)
                       for o, p in zip(model.options(), model.option_probs(post))},
            "rates": {f"q{i + 1}": model.predict(post, x) for i, x in enumerate(_points(world))},
            "rate_var": {f"q{i + 1}": model.rate_variance(post, x)
                         for i, x in enumerate(_points(world))}}


def gate(scenario):
    """`runeval check`'s gate, on expected loss: see difficulty.py."""
    return _sibling("difficulty").gate(scenario)
