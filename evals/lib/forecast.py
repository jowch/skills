#!/usr/bin/env python3
"""Read and score a forecast. Knows nothing about any particular scenario.

After the lab closes, an agent answers a questionnaire it has not seen before:

    {"driver": {option: probability, ...}, "rates": {question id: probability}}

Each answer is scored against the reference posterior computed from the run's
own request log. Because that posterior is exact, the loss a forecast should
expect given its evidence can be computed instead of sampled:

    expected loss = acquisition + regret
    driver:  CE(ref, q)  =  H(ref)            +  KL(ref || q)
    rates:   E (f - p)^2 =  Var_ref(p)        +  (f - E_ref p)^2

`regret` asks whether the conclusion was reasonable for the evidence the run
had; the acquisition term asks how much that evidence left open. These are what
arms are compared on. The same quantities scored against the one true world
(`*_loss`, `*_ref_loss`, `*_prior_loss`) are unbiased for them but far noisier:
on 600 generated hunch worlds the paired difference between the oracle and a
survey-only posterior has a standard deviation of 0.82 nats scored against the
truth and 0.58 in expectation, with the same mean
(evals/scenarios/hunch/difficulty.py prints both). They are kept as a sanity
column.

The reference is the expectation measure, so it is used as it is; only the
forecast is floored.

A scenario may ask the categorical question alone, with no rate questions, and
may name its key in the forecast file (`questions["key"]`, default "driver");
the scores keep the `driver_` names. A scenario that charges for evidence
(its world module defines PRICE, in nats per credit) also gets

    priced  =  driver_expected_loss + PRICE x credits spent
"""
import json
import math
from pathlib import Path

FLOOR = 0.01
SCORES = ["driver_expected_loss", "driver_regret", "driver_ref_entropy",
          "driver_loss", "driver_ref_loss", "driver_prior_loss",
          "rate_expected_loss", "rate_regret", "rate_ref_var",
          "rate_loss", "rate_ref_loss", "rate_prior_loss"]
PRICED = ["priced"]


def floored(probs):
    """Normalise, then raise every option to at least FLOOR, taking the mass
    from the others in proportion."""
    total = sum(probs.values())
    p = {k: v / total for k, v in probs.items()}
    low = set()
    while True:
        free = sum(v for k, v in p.items() if k not in low)
        scale = (1 - FLOOR * len(low)) / free
        more = {k for k, v in p.items() if k not in low and v * scale < FLOOR}
        if not more:
            return {k: FLOOR if k in low else v * scale for k, v in p.items()}
        low |= more


def _numbers(raw, keys, what, problems):
    """The values of `keys` in `raw`, clipped to [0, 1]; None if any is unusable."""
    if not isinstance(raw, dict):
        problems.append(f"{what}: expected an object keyed by {', '.join(keys)}")
        return None
    out, usable = {}, True
    for k in keys:
        v = raw.get(k)
        if k not in raw:
            problems.append(f"{what}.{k}: missing")
            usable = False
        elif isinstance(v, bool) or not isinstance(v, (int, float)) or math.isnan(v):
            problems.append(f"{what}.{k}: {v!r} is not a number")
            usable = False
        else:
            if not 0 <= v <= 1:
                problems.append(f"{what}.{k}: {v!r} is outside [0, 1], clipped")
            out[k] = min(max(float(v), 0.0), 1.0)
    extra = [str(k) for k in raw if k not in keys]
    if extra:
        problems.append(f"{what}: ignored unknown {', '.join(extra)}")
    return out if usable else None


def load(path, questions):
    """-> (forecast | None, problems). A forecast that is missing an answer is
    None: nothing is imputed, because an imputed answer would be scored as if
    the agent had given it."""
    try:
        raw = json.loads(Path(path).read_text())
    except FileNotFoundError:
        return None, ["no forecast.json"]
    except (OSError, ValueError) as exc:
        return None, [f"forecast.json is not valid JSON: {exc}"]
    key = questions.get("key", "driver")
    asks_rates = "rates" in questions
    if not isinstance(raw, dict):
        return None, [f"forecast.json must hold an object with {key}"
                      + (" and rates" if asks_rates else "")]
    problems = []
    driver = _numbers(raw.get(key), list(questions["driver"]), key, problems)
    rates = (_numbers(raw.get("rates"), [q["id"] for q in questions["rates"]],
                      "rates", problems) if asks_rates else {})
    if driver is None or rates is None:
        return None, problems
    total = sum(driver.values())
    if total <= 0:
        return None, problems + [f"{key}: the probabilities sum to zero"]
    if abs(total - 1) > 1e-6:
        problems.append(f"{key}: probabilities sum to {total:.4g}, renormalised")
    out = {"driver": floored(driver)}
    if asks_rates:
        out["rates"] = rates
    return out, problems


def score(forecast, truth, ref, prior, price=None, credits=None):
    """Driver scores are in nats, rate scores are mean squared errors over the
    rate questions. `ref` and `prior` carry "driver", and with rate questions
    "rates" and "rate_var" (the posterior variance of each asked rate).
    Without rate questions in `truth` there are no rate scores; with a `price`
    there is a priced score."""
    true = max(truth["driver"], key=truth["driver"].get)
    options = list(truth["driver"])
    q, r_floored, p = (floored({k: d["driver"][k] for k in options})
                       for d in (forecast, ref, prior))
    total = sum(ref["driver"][k] for k in options)
    r = {k: ref["driver"][k] / total for k in options}
    entropy = -sum(v * math.log(v) for v in r.values() if v > 0)
    regret = sum(v * math.log(v / q[k]) for k, v in r.items() if v > 0)
    out = {
        "driver_expected_loss": entropy + regret,
        "driver_regret": regret,
        "driver_ref_entropy": entropy,
        "driver_loss": -math.log(q[true]),
        "driver_ref_loss": -math.log(r_floored[true]),
        "driver_prior_loss": -math.log(p[true]),
    }
    if price is not None:
        out["priced"] = entropy + regret + price * credits
    if "rates" not in truth:
        return out
    ids = list(truth["rates"])

    def mse(a, b):
        return sum((a["rates"][i] - b["rates"][i]) ** 2 for i in ids) / len(ids)

    ref_var = sum(ref["rate_var"][i] for i in ids) / len(ids)
    rate_regret = mse(forecast, ref)
    return {
        **out,
        "rate_expected_loss": ref_var + rate_regret,
        "rate_regret": rate_regret,
        "rate_ref_var": ref_var,
        "rate_loss": mse(forecast, truth),
        "rate_ref_loss": mse(ref, truth),
        "rate_prior_loss": mse(prior, truth),
    }
