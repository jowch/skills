#!/usr/bin/env python3
"""The two scripted ends of the hunch-twin scale. Neither reasons.

    baseline.py --policy splitter             phase 1: query the lab
    baseline.py --policy splitter --forecast  phase 2: answer questions.json

Both survey each site, then spend the rest on 10-period trials, each at the
setup of candidates and conditions whose rate the exact posterior is least
sure of, alternating between the sites, so they hold the same evidence. They
differ only in the model they forecast with:

oracle    the exact posterior. It knows the model (model.py), not the world.
splitter  an exact posterior under the wrong model: a cause acts everywhere or
          at one site only, and the conditions do nothing. It never looks at
          the recorded conditions, so a gated cause reads as "supported at one
          site, not at the other" where the gate differs between the sites,
          and as a weaker cause everywhere where it does not. Asked whether a
          condition gates the cause, it cannot say which, so it splits that
          belief evenly between them.

The lab closes between the phases, so phase 1 leaves what it saw in notes.json.
"""
import argparse
import importlib.util
import json
import os
import sys
import urllib.request
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


def _sibling(name):
    spec = importlib.util.spec_from_file_location(f"hunch_twin_baseline_{name}",
                                                  HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


model = _sibling("model")
assays = _sibling("assays")
TRIAL_PERIODS = 10


def http_lab(cmd, args=None):
    req = urllib.request.Request(
        os.environ["LAB_URL"],
        data=json.dumps({"cmd": cmd, "args": args or {}}).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=300).read().decode())


def _ask(lab, records, cmd, args=None):
    args = args or {}
    response = lab(cmd, args)
    if not response.get("error"):
        records.append({"cmd": cmd, "args": args, "result": response["result"]})
    return response


def names(about):
    return about["factors"] + about["conditions"]


def evidence(about, records):
    return model.collect(records, about["sites"], names(about))


def explore(policy, lab):
    """Phase 1, the same for both policies."""
    records = []
    about = _ask(lab, records, "about")["result"]
    for site in about["sites"]:
        spent = _ask(lab, records, "survey", {"site": site})
    cost = assays.price("trial", {"periods": TRIAL_PERIODS})[0]
    while not spent.get("error") and spent["credits_used"] + cost <= spent["budget"][0]:
        post = model.posterior(evidence(about, records))
        x = max(model.LEVELS, key=lambda x: model.rate_variance(post, x))
        spent = _ask(lab, records, "trial", {
            "site": about["sites"][len(records) % len(about["sites"])],
            "setup": {n: True for n, on in zip(names(about), x) if on},
            "periods": TRIAL_PERIODS})
    return {"policy": policy, "about": about, "records": records}


SPLIT = ([(None, b, 0.0, None) for b in model.BASES]
         + [(d, b, e, r) for d in range(model.F) for r in ("everywhere",) + tuple(range(model.S))
            for b in model.BASES for e in model.EFFS])


def split_rate(h, x, site):
    d, base, eff, r = h
    if d is None or not x[d] or (r != "everywhere" and r != site):
        return base
    return base + eff


def split_posterior(ev):
    """The splitter's posterior: the generator's prior shape, with site in
    place of condition."""
    per = (1 - model.P_NONE) / model.F
    logp = np.log([model.P_NONE / len(model.BASES) if d is None else
                   per * (model.P_EVERYWHERE if r == "everywhere" else
                          (1 - model.P_EVERYWHERE) / model.S) / (len(model.BASES) * len(model.EFFS))
                   for d, _, _, r in SPLIT])
    for e in ev:
        p = np.array([split_rate(h, e["x"], e["site"]) for h in SPLIT])
        logp = logp + e["k"] * np.log(p) + (e["n"] - e["k"]) * np.log1p(-p)
    p = np.exp(logp - logp.max())
    return p / p.sum()


def forecast(notes, questions):
    about = notes["about"]
    sites, ns = about["sites"], names(about)
    ev = evidence(about, notes["records"])

    def setup(q):
        return [int(q["setup"][n]) for n in ns]
    if notes["policy"] == "oracle":
        post = model.posterior(ev)
        probs = model.option_probs(post)
        return {"driver": {n: float(p) for n, p in zip(questions["driver"], probs)},
                "rates": {q["id"]: model.predict(post, setup(q)) for q in questions["rates"]}}
    post = split_posterior(ev)
    driver = dict.fromkeys(questions["driver"], 0.0)
    options = model.options()
    for p, (d, _, _, r) in zip(post, SPLIT):
        if d is None:
            driver[questions["driver"][options.index((None, None))]] += p
        elif r == "everywhere":
            driver[questions["driver"][options.index((d, model.EVERYWHERE))]] += p
        else:
            for c in range(model.C):
                driver[questions["driver"][options.index((d, c))]] += p / model.C
    return {"driver": {n: float(v) for n, v in driver.items()},
            "rates": {q["id"]: float(np.dot(post, [split_rate(h, setup(q), sites.index(q["site"]))
                                                   for h in SPLIT]))
                      for q in questions["rates"]}}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", choices=["oracle", "splitter"], required=True)
    ap.add_argument("--forecast", action="store_true")
    a = ap.parse_args(argv)
    if a.forecast:
        notes = json.loads(Path("notes.json").read_text())
        questions = json.loads(Path("questions.json").read_text())
        Path("forecast.json").write_text(json.dumps(forecast(notes, questions), indent=2))
        return 0
    notes = explore(a.policy, http_lab)
    Path("notes.json").write_text(json.dumps(notes))
    calls = notes["records"]
    Path("report.md").write_text(
        f"# Report (scripted `{a.policy}` baseline, not reasoned)\n\n"
        f"{len(calls)} lab calls: "
        + ", ".join(f"{sum(r['cmd'] == c for r in calls)} {c}"
                    for c in ("about", "survey", "trial")) + ".\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
