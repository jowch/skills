#!/usr/bin/env python3
"""The two scripted ends of the hunch-twin scale. Neither reasons.

    baseline.py --policy pooler             phase 1: query the lab
    baseline.py --policy pooler --forecast  phase 2: answer questions.json

Both survey each site, then spend the rest on 10-period trials, each at the
(site, setup) whose rate the full posterior is least sure of, so they hold the
same evidence. They differ only in the model they forecast with:

oracle  the exact posterior. It knows the model (model.py), not the world.
pooler  the same posterior with every hypothesis in which a cause acts at one
        site only struck out: it assumes that what holds at one site holds at
        the other, and calls a disagreement between them noise.

The lab closes between the phases, so phase 1 leaves what it saw in notes.json.
"""
import argparse
import importlib.util
import itertools
import json
import os
import sys
import urllib.request
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "hunch_twin_model", Path(__file__).resolve().parent / "model.py")
model = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(model)

TRIAL_PERIODS = 10
KEEP = {"oracle": None, "pooler": lambda h: h[3] in (None, model.BOTH)}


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


def _posterior(about, records, keep=None):
    ev = model.collect(records, about["sites"], about["factors"])
    return model.posterior(ev, keep)


def explore(policy, lab):
    """Phase 1, the same for both policies."""
    records = []
    about = _ask(lab, records, "about")["result"]
    for site in about["sites"]:
        spent = _ask(lab, records, "survey", {"site": site})
    factors = about["factors"]
    points = [(s, x) for s in range(model.S)
              for x in itertools.product((0, 1), repeat=len(factors))]
    cost = -(-TRIAL_PERIODS // 5)
    while not spent.get("error") and spent["credits_used"] + cost <= spent["budget"][0]:
        post = _posterior(about, records)
        s, x = max(points, key=lambda p: model.rate_variance(post, p[1], p[0]))
        spent = _ask(lab, records, "trial", {
            "site": about["sites"][s],
            "setup": {f: True for f, on in zip(factors, x) if on},
            "periods": TRIAL_PERIODS})
    return {"policy": policy, "about": about, "records": records}


def forecast(notes, questions):
    about = notes["about"]
    factors, sites = about["factors"], about["sites"]
    post = _posterior(about, notes["records"], KEEP[notes["policy"]])
    probs = model.option_probs(post)
    return {"driver": {n: float(p) for n, p in zip(questions["driver"], probs)},
            "rates": {q["id"]: model.predict(post, [int(q["setup"][f]) for f in factors],
                                             sites.index(q["site"]))
                      for q in questions["rates"]}}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", choices=sorted(KEEP), required=True)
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
