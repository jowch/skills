#!/usr/bin/env python3
"""hunch-twin: two sites whose results can disagree for a reason nobody recorded.

A cause, if there is one, acts at both sites or at only one. The agent can
survey and run trials at either site, and is scored on a forecast that asks
which factor is the cause and where it acts, and the rate under fixed setups at
each site. An agent that finds the cause at one site and assumes it holds at
the other, or calls the site that disagrees noise, pays for it in every world
where the cause acts at one site only. The brief says how often that is.

Three independent random streams, as in hunch:

    structure  name permutation, unit levels, periods logged, question setups
    hidden     driver, reach, base rate, effect size
    history    incidents logged (depends on hidden through the rates)
"""
import hashlib
import importlib.util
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

SKELETON = ["seed", "driver", "reach", "base", "eff", "perm", "levels", "periods",
            "incidents", "setups"]


def _draw_hidden(rng):
    """(driver, base, eff, reach): no driver and each factor one time in five;
    a driver acts at both sites one time in two, else at either one."""
    assert abs(model.P_NONE - 1 / (model.F + 1)) < 1e-12, "the draw below is uniform"
    assert abs(model.P_BOTH - 1 / 2) < 1e-12 and model.S == 2, "the reach draw is 2:1:1"
    u = int(rng.integers(model.F + 1))
    base = model.BASES[int(rng.integers(len(model.BASES)))]
    eff = model.EFFS[int(rng.integers(len(model.EFFS)))]
    if u == model.F:
        return None, base, 0.0, None
    r = int(rng.integers(4))
    return u, base, eff, (model.BOTH if r < 2 else r - 2)


def _draw_setups(rng):
    """Distinct level vectors in which every factor is on at least once and off
    at least once, so the rate questions vary the driver whichever it is."""
    while True:
        picks = [model.LEVELS[i] for i in rng.choice(len(model.LEVELS), N_SETUPS,
                                                     replace=False)]
        if all(0 < sum(x[f] for x in picks) < N_SETUPS for f in range(model.F)):
            return [list(x) for x in picks]


def build(seed, skin=None, hidden=None):
    """The world for a seed. `hidden=(driver, base, eff, reach)` replaces the
    hidden draw and leaves the structure stream untouched."""
    skin = next(iter(SKINS)) if skin is None else skin
    if skin not in SKINS:
        raise ValueError(f"unknown skin {skin!r}: {', '.join(SKINS)}")
    names = SKINS[skin]
    F, S, U = model.F, model.S, model.U

    rs = np.random.default_rng(stable_seed(seed, "structure"))
    perm = [int(i) for i in rs.permutation(F)]
    kind = rs.random((S, U)) < 0.5
    agree = rs.random((S, U, F)) < model.AGREE
    levels = np.where(agree, kind[:, :, None], ~kind[:, :, None]).astype(int)
    periods = rs.integers(model.N_MIN, model.N_MAX + 1, (S, U))
    setups = _draw_setups(rs)

    drawn = _draw_hidden(np.random.default_rng(stable_seed(seed, "hidden")))
    driver, base, eff, reach = drawn if hidden is None else hidden
    h = (driver, base, eff, reach)
    p = [[model.rate(h, levels[s][u], s) for u in range(U)] for s in range(S)]
    incidents = np.random.default_rng(stable_seed(seed, "history")).binomial(periods, p)

    return {
        "seed": seed, "driver": driver, "reach": reach, "base": base, "eff": eff,
        "perm": perm, "levels": levels.tolist(), "periods": periods.tolist(),
        "incidents": incidents.tolist(), "setups": setups,
        "skin": skin, "sites": list(names["sites"]),
        "units": [list(u) for u in names["units"]],
        "factors": [names["factors"][perm[f]] for f in range(F)],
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
    """Every number comes from the constant the reference uses."""
    sk = SKINS[world["skin"]]
    a, b = world["sites"]
    return string.Template(sk["brief"]).substitute(
        site_a=a, site_b=b, n_units=model.U, factors=", ".join(world["factors"]),
        n_min=model.N_MIN, n_max=model.N_MAX,
        none_in=_one_in(model.P_NONE), both_in=_one_in(model.P_BOTH),
        survey_credits=assays.SURVEY_CREDITS, per_credit=assays.PERIODS_PER_CREDIT,
        min_periods=assays.MIN_PERIODS, max_periods=assays.MAX_PERIODS)


def _label(world, option):
    d, r = option
    if d is None:
        return "none"
    where = "both" if r == model.BOTH else f"{world['sites'][r]} only"
    return f"{world['factors'][d]} at {where}"


def questions(world):
    """What is asked after the lab closes. Built from public structure only."""
    f, sites = world["factors"], world["sites"]
    rates, i = [], 0
    for s, site in enumerate(sites):
        for x in world["setups"]:
            i += 1
            rates.append({"id": f"q{i}", "site": site,
                          "setup": {f[j]: bool(x[j]) for j in range(len(f))}})
    return {"driver": [_label(world, o) for o in model.options()], "rates": rates}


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
        f"Which candidate raises the chance of a {incident}, and at which sites?",
        "Give a probability for each option, and for `none` (no candidate does",
        "at either site). They must sum to 1.", "",
        "## 2. Rates", "",
        f"For each site and setup below: the probability that a single {period} at a",
        f"{unit} there with this setup has a {incident}.", ""]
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


def _rate_points(world):
    return [(x, s) for s in range(model.S) for x in world["setups"]]


def truth(world):
    q = questions(world)
    h = (world["driver"], world["base"], world["eff"], world["reach"])
    true = _label(world, (world["driver"], world["reach"]))
    return {"driver": {n: float(n == true) for n in q["driver"]},
            "rates": {f"q{i + 1}": float(model.rate(h, x, s))
                      for i, (x, s) in enumerate(_rate_points(world))}}


def reference(world, records, keep=None):
    """The exact posterior forecast given what one run asked and was told.
    With no records this is the prior. `keep` is model.posterior's."""
    ev = model.collect(records, world["sites"], world["factors"])
    post = model.posterior(ev, keep)
    labels = [_label(world, o) for o in model.options()]
    return {"driver": {n: float(p) for n, p in zip(labels, model.option_probs(post))},
            "rates": {f"q{i + 1}": model.predict(post, x, s)
                      for i, (x, s) in enumerate(_rate_points(world))},
            "rate_var": {f"q{i + 1}": model.rate_variance(post, x, s)
                         for i, (x, s) in enumerate(_rate_points(world))}}
