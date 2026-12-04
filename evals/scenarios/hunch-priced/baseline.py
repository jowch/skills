#!/usr/bin/env python3
"""Scripted stoppers for hunch-priced. They differ only in when they stop.

    baseline.py --policy stopper             phase 1: query the lab
    baseline.py --policy fraction --at 0.5   phase 1, stopping at half the budget
    baseline.py --policy stopper --forecast  phase 2: answer questions.json

Every policy surveys, then runs 10-period trials, each at the settable setup
whose outcome is expected to lower the driver entropy most (`value_of`,
computed exactly over the trial's possible outcomes), and forecasts the exact
posterior.

fraction  stops before spending more than `--at` of the budget; 0 is the
          survey alone
stopper   stops when the best next trial is expected to lower the driver
          entropy by less than it costs at `threshold` nats per credit
          (default PRICE), or the budget runs out
"""
import argparse
import importlib.util
import itertools
import json
import math
import os
import sys
import urllib.request
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


hunch = _load(HERE.parent / "hunch" / "baseline.py", "hunch_priced_hunch_baseline")
model = hunch.model
PRICE = 0.015
TRIAL_PERIODS = hunch.TRIAL_PERIODS
TRIAL_CREDITS = -(-TRIAL_PERIODS // 5)


def http_lab(cmd, args=None):
    req = urllib.request.Request(
        os.environ["LAB_URL"],
        data=json.dumps({"cmd": cmd, "args": args or {}}).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=300).read().decode())


_DRIVER = np.zeros((len(model._HYPS), model.F + 1))
for _h, (_d, _, _) in enumerate(model._HYPS):
    _DRIVER[_h, model.F if _d is None else _d] = 1.0


def _entropy_rows(p):
    p = np.atleast_2d(p)
    safe = np.where(p > 0, p, 1.0)
    return -(p * np.log(safe)).sum(-1)


def value_of(post, x, n=TRIAL_PERIODS):
    """Expected fall in driver entropy from an n-period trial at setup x,
    summed exactly over the n + 1 possible incident counts."""
    i = model.LEVELS.index(tuple(int(v) for v in x))
    r = model._RATES[:, i]
    k = np.arange(n + 1)[:, None]
    log_choose = np.array([math.lgamma(n + 1) - math.lgamma(j + 1) - math.lgamma(n - j + 1)
                           for j in range(n + 1)])[:, None]
    joint = np.exp(log_choose + k * np.log(r)[None, :] + (n - k) * np.log1p(-r)[None, :]) * post
    by_driver = joint @ _DRIVER
    pk = by_driver.sum(1)
    keep = pk > 0
    after = float((pk[keep] * _entropy_rows(by_driver[keep] / pk[keep, None])).sum())
    return float(_entropy_rows(post @ _DRIVER)[0]) - after


def explore(policy, lab, at=1.0, threshold=None, observe=None):
    """Phase 1. Returns the notes phase 2 needs. `observe(post, value, spent)`,
    if given, sees the posterior, the best next trial's value and the credits
    spent at every decision point, including the last."""
    threshold = PRICE if threshold is None else threshold
    records = []
    about = hunch._ask(lab, records, "about")["result"]
    spent = hunch._ask(lab, records, "survey")
    factors = about["factors"]
    off = factors.index(about["unsettable"])
    setups = [x for x in itertools.product((0, 1), repeat=len(factors)) if not x[off]]
    while not spent.get("error"):
        post = hunch._posterior(about, records)
        values = {x: value_of(post, x) for x in setups}
        x = max(setups, key=values.get)
        if observe:
            observe(post, values[x], spent["credits_used"])
        budget = spent["budget"][0]
        if spent["credits_used"] + TRIAL_CREDITS > budget:
            break
        if policy == "fraction" and spent["credits_used"] + TRIAL_CREDITS > at * budget + 1e-9:
            break
        if policy == "stopper" and values[x] < threshold * TRIAL_CREDITS:
            break
        spent = hunch._ask(lab, records, "trial", {
            "setup": {f: True for f, on in zip(factors, x) if on}, "periods": TRIAL_PERIODS})
    return {"policy": policy, "about": about, "records": records}


def forecast(notes, questions):
    """The exact posterior, as hunch's oracle forecasts it."""
    return hunch._oracle_forecast(notes, questions)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", choices=["fraction", "stopper"], required=True)
    ap.add_argument("--at", type=float, default=1.0)
    ap.add_argument("--forecast", action="store_true")
    a = ap.parse_args(argv)
    if a.forecast:
        notes = json.loads(Path("notes.json").read_text())
        questions = json.loads(Path("questions.json").read_text())
        Path("forecast.json").write_text(json.dumps(forecast(notes, questions), indent=2))
        return 0
    notes = explore(a.policy, http_lab, at=a.at)
    Path("notes.json").write_text(json.dumps(notes))
    n = sum(r["cmd"] == "trial" for r in notes["records"])
    Path("report.md").write_text(
        f"# Report (scripted `{a.policy}` baseline, not reasoned)\n\n{n} trials.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
