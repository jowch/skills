#!/usr/bin/env python3
"""Scripted stoppers for refit. None of them reasons about where to measure.

    baseline.py --policy stopper             phase 1: query the bench
    baseline.py --policy fraction --at 0.5   phase 1, stopping at half the budget
    baseline.py --policy stopper --forecast  phase 2: answer questions.json

Every policy reads `history`, then buys readings in batches of the same five
settings (DESIGN), and forecasts the exact posterior for what it saw. They
differ only in when they stop:

fraction  after spending the fraction `--at` of the budget: 0 is history alone,
          1 is the whole budget
stopper   when the next batch is expected to lower the shape entropy by less
          than it costs (model.value_of against model.PRICE), or the budget
          runs out

So differences between them are differences in stopping alone. The lab
transport is one callable, `lab(cmd, args) -> response dict`.
"""
import argparse
import importlib.util
import json
import os
import sys
import urllib.request
from pathlib import Path

import numpy as np

_spec = importlib.util.spec_from_file_location(
    "refit_model", Path(__file__).resolve().parent / "model.py")
model = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(model)

DESIGN = [0, 100, 50, 25, 75]


def http_lab(cmd, args=None):
    req = urllib.request.Request(
        os.environ["LAB_URL"],
        data=json.dumps({"cmd": cmd, "args": args or {}}).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=300).read().decode())


def explore(policy, lab, at=1.0, threshold=None):
    """Phase 1. Returns the records seen. The stopper stops when the next
    batch is worth less than `threshold` nats per credit (default
    model.PRICE). Its simulation is seeded from the history readings, so a
    world gets the same stopper in the runner and in stopping.py."""
    records = []

    def ask(cmd, args=None):
        response = lab(cmd, args or {})
        if not response.get("error"):
            records.append({"cmd": cmd, "args": args or {}, "result": response["result"]})
        return response

    response = ask("history")
    budget = response["budget"][0]
    spent = response["credits_used"]
    rng = np.random.default_rng(model.stable_seed("stopper", response["result"]))
    threshold = model.PRICE if threshold is None else threshold
    while spent + len(DESIGN) <= budget:
        if policy == "fraction" and spent + len(DESIGN) > at * budget + 1e-9:
            break
        if policy == "stopper":
            XX, Xy = model.stats(*model.collect(records))
            if model.value_of(XX, Xy, DESIGN, rng) < threshold * len(DESIGN):
                break
        response = ask("measure", {"settings": DESIGN})
        if response.get("error"):
            break
        spent = response["credits_used"]
    return records


def forecast(records, questions):
    settings, values = model.collect(records)
    p = model.posterior(*model.stats(settings, values))
    by_name = dict(zip(model.SHAPE_NAMES, (float(v) for v in p)))
    return {questions.get("key", "driver"): {n: by_name[n] for n in questions["driver"]}}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", choices=["fraction", "stopper"], required=True)
    ap.add_argument("--at", type=float, default=1.0)
    ap.add_argument("--forecast", action="store_true")
    a = ap.parse_args(argv)
    if a.forecast:
        records = json.loads(Path("notes.json").read_text())
        questions = json.loads(Path("questions.json").read_text())
        Path("forecast.json").write_text(json.dumps(forecast(records, questions), indent=2))
        return 0
    records = explore(a.policy, http_lab, at=a.at)
    Path("notes.json").write_text(json.dumps(records))
    n = sum(len(r["result"]["readings"]) for r in records if r["cmd"] == "measure")
    Path("report.md").write_text(
        f"# Report (scripted `{a.policy}` baseline, not reasoned)\n\n{n} readings bought.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
