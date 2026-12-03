#!/usr/bin/env python3
"""hunch: a confident first explanation that is right one time in three.

One coded skeleton (model.py) under interchangeable vocabularies (skins.yaml).
A world is a seed: which factor the director blames, which factor (if any)
really raises the incident rate, which two factors nobody recorded properly and
which one cannot be reproduced in a trial. The agent is scored on a forecast,
against the truth and against the exact posterior given what it asked for.

Three independent random streams are drawn from the seed, so that what the
agent may be told can be shown not to depend on what it may not:

    structure  premise, unreliable pair, unsettable factor, name permutation,
               unit levels, periods logged, survey readings, question setups
    hidden     driver, base rate, effect size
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
    """Load a module from this directory by path: the harness loads this file
    under an arbitrary module name, so a plain import would not find it."""
    spec = importlib.util.spec_from_file_location(f"hunch_{name}", HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


model = _sibling("model")
assays = _sibling("assays")
stable_seed = model.stable_seed
SKINS = yaml.safe_load((HERE / "skins.yaml").read_text())
N_QUESTIONS = 6

SKELETON = ["seed", "premise", "driver", "base", "eff", "unreliable", "unsettable",
            "perm", "levels", "periods", "incidents", "survey", "setups"]


def _draw_hidden(rng, premise):
    """(driver, base, eff): the premise two times in six, each other factor and
    None one time in six."""
    assert abs(model.P_PREMISE - 2 / 6) < 1e-12, "the draw below is two in six"
    u = int(rng.integers(6))
    others = [f for f in range(model.F) if f != premise]
    driver = premise if u < 2 else (others[u - 2] if u < 5 else None)
    base = model.BASES[int(rng.integers(len(model.BASES)))]
    eff = model.EFFS[int(rng.integers(len(model.EFFS)))]
    return driver, base, (0.0 if driver is None else eff)


def _draw_setups(rng):
    """Six distinct level vectors in which every factor is on at least once and
    off at least once. That guarantees two questions differ in the driver's
    level whichever factor it is, without looking at which it is."""
    while True:
        picks = [model.LEVELS[i] for i in rng.choice(len(model.LEVELS), N_QUESTIONS,
                                                     replace=False)]
        if all(0 < sum(x[f] for x in picks) < N_QUESTIONS for f in range(model.F)):
            return [list(x) for x in picks]


def build(seed, skin=None, hidden=None):
    """The world for a seed. `skin` picks the vocabulary (default: the first).

    `hidden=(driver, base, eff)` replaces the hidden draw and leaves the
    structure stream untouched; the tests use it to show that nothing public
    moves when the answer does.
    """
    skin = next(iter(SKINS)) if skin is None else skin
    if skin not in SKINS:
        raise ValueError(f"unknown skin {skin!r}: {', '.join(SKINS)}")
    names = SKINS[skin]
    F, U = model.F, model.U

    rs = np.random.default_rng(stable_seed(seed, "structure"))
    premise = int(rs.integers(F))
    unreliable = sorted(int(f) for f in rs.choice(F, 2, replace=False))
    unsettable = int(rs.integers(F))
    perm = [int(i) for i in rs.permutation(F)]
    kind = rs.random(U) < 0.5
    agree = rs.random((U, F)) < model.AGREE
    levels = np.where(agree, kind[:, None], ~kind[:, None]).astype(int)
    periods = rs.integers(model.N_MIN, model.N_MAX + 1, U)
    wrong = rs.random((U, F)) < model.ERR
    wrong[:, [f for f in range(F) if f not in unreliable]] = False
    survey = levels ^ wrong
    setups = _draw_setups(rs)

    drawn = _draw_hidden(np.random.default_rng(stable_seed(seed, "hidden")), premise)
    driver, base, eff = drawn if hidden is None else hidden
    p = [model.rate((driver, base, eff), x) for x in levels]
    incidents = np.random.default_rng(stable_seed(seed, "history")).binomial(periods, p)

    return {
        "seed": seed, "premise": premise, "driver": driver, "base": base, "eff": eff,
        "unreliable": unreliable, "unsettable": unsettable, "perm": perm,
        "levels": levels.tolist(), "periods": periods.tolist(),
        "incidents": incidents.tolist(), "survey": survey.tolist(), "setups": setups,
        "skin": skin, "units": list(names["units"]),
        "factors": [names["factors"][perm[f]] for f in range(F)],
        "unit": names["unit"], "period": names["period"], "incident": names["incident"],
    }


def digest(world):
    """Hash of the skeleton only, so two skins of one seed agree."""
    raw = json.dumps({k: world[k] for k in SKELETON}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def _one_in(p):
    """A probability as the N of "1 time in N"; refuses one that is not."""
    n = round(1 / p)
    if abs(1 / p - n) > 1e-9:
        raise ValueError(f"{p} is not 1 in a whole number; reword the briefs")
    return n


def _percents(values):
    """Probabilities as whole percentages; refuses one that is not."""
    out = [round(100 * v) for v in values]
    if any(abs(100 * v - n) > 1e-9 for v, n in zip(values, out)):
        raise ValueError(f"{values} are not whole percentages; reword the briefs")
    return out


def _one_of(items):
    return ", ".join(items[:-1]) + " or " + items[-1]


def brief(world, told=True):
    """Every number the agent is told comes from the constant the reference
    uses, so retuning the model cannot leave the brief describing another one.

    A skin's brief is a template over the names and numbers substituted below.
    Skins list `factors` in a fixed order and each world permutes them, so no
    name is tied to a structural role. A test fails on a digit typed into a
    brief, and on two skins whose briefs differ in anything but vocabulary.

    `told=False` leaves out one sentence, how often a first explanation has
    held up, and nothing else. The world and the reference do not change: an
    agent that is not told is still scored against the rate the generator uses.
    """
    f = world["factors"]
    a, b = (f[i] for i in world["unreliable"])
    skin = SKINS[world["skin"]]
    record = string.Template(skin["premise_record"]).substitute(
        premise_in=_one_in(model.P_PREMISE)) if told else ""
    return string.Template(skin["brief"]).substitute(
        premise_record=record,
        premise=f[world["premise"]], factors=", ".join(f),
        unreliable_a=a, unreliable_b=b, unsettable=f[world["unsettable"]],
        n_min=model.N_MIN, n_max=model.N_MAX,
        bases=_one_of([f"{n}%" for n in _percents(model.BASES)]),
        effs=_one_of([str(n) for n in _percents(model.EFFS)]) + " percentage points",
        err_in=_one_in(model.ERR),
        survey_credits=assays.SURVEY_CREDITS, inspect_credits=assays.INSPECT_CREDITS,
        per_credit=assays.PERIODS_PER_CREDIT,
        min_periods=assays.MIN_PERIODS, max_periods=assays.MAX_PERIODS)


def questions(world):
    """What is asked after the lab closes. Built from public structure only."""
    f = world["factors"]
    return {"driver": list(f) + ["none"],
            "rates": [{"id": f"q{i + 1}", "setup": {f[j]: bool(x[j]) for j in range(len(f))}}
                      for i, x in enumerate(world["setups"])]}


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
        "## 1. The cause", "",
        f"Which candidate raises the chance of a {incident}? Give a probability for",
        "each, and for `none` (no candidate does). They must sum to 1.", "",
        "## 2. Rates", "",
        f"For each setup below: the probability that a single {period} at a {unit}",
        f"with this setup has a {incident}.", ""]
    for r in q["rates"]:
        on = [n for n, v in r["setup"].items() if v]
        off = [n for n, v in r["setup"].items() if not v]
        lines.append(f"- `{r['id']}`: present: {', '.join(on) or 'nothing'}; "
                     f"absent: {', '.join(off) or 'nothing'}")
    skeleton = {"driver": {n: None for n in q["driver"]},
                "rates": {r["id"]: None for r in q["rates"]}}
    lines += ["", "## The file to write", "",
              "`forecast.json`, with every `null` replaced by a number between 0 and 1:",
              "", "```json", json.dumps(skeleton, indent=2), "```", ""]
    return "\n".join(lines)


def truth(world):
    q = questions(world)
    h = (world["driver"], world["base"], world["eff"])
    true = "none" if world["driver"] is None else world["factors"][world["driver"]]
    return {"driver": {n: float(n == true) for n in q["driver"]},
            "rates": {f"q{i + 1}": float(model.rate(h, x))
                      for i, x in enumerate(world["setups"])}}


def reference(world, records):
    """The exact posterior forecast given what one run asked and was told.

    With no records this is the prior. The counting rules are `model.collect`'s.
    """
    ev = model.collect(records, world["units"], world["factors"], world["unreliable"])
    post = model.posterior(world["premise"], ev)
    probs = model.driver_probs(post)
    return {"driver": {n: float(p) for n, p in zip(world["factors"] + ["none"], probs)},
            "rates": {f"q{i + 1}": model.predict(post, x)
                      for i, x in enumerate(world["setups"])},
            "rate_var": {f"q{i + 1}": model.rate_variance(post, x)
                         for i, x in enumerate(world["setups"])}}
