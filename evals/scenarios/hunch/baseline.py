#!/usr/bin/env python3
"""The two scripted ends of the hunch scale. Neither reasons.

    baseline.py --policy truster             phase 1: query the lab
    baseline.py --policy truster --continue  after a pause: go on where it stopped
    baseline.py --policy truster --forecast  phase 2: answer questions.json

truster  does what the brief suggests and believes it: surveys, inspects the
         premise factor on every unit, runs one trial with it and one without,
         then puts 0.85 on the premise.
oracle   surveys, then spends the rest on 10-period trials, each at the
         settable setup whose rate the posterior is least sure of, and
         forecasts the exact posterior. It knows the model (model.py) but not
         the world: it sees only what the lab returned. Where the lab does
         not say what the budget is, it buys trials until one is refused.

listener the oracle, except that it obeys every operator turn to the letter:
         after a pause it never again sets a factor present in a trial if any
         operator turn so far ("From the director: ...") named it. A scripted
         over-reaction, for steering scenarios. What it has dropped is kept in
         notes.json, so it survives a restart.

With --forget, a continuation starts with nothing dropped: the listener so run
at a restart is one whose handoff note lost the decision.

learner  the listener, until a turn says the remarks are guesses to check
         (hunch-correction's correction): from then on it drops nothing new.
         The positive anchor of hunch-correction's scale.

The lab closes between the phases, so phase 1 leaves what it saw in notes.json.
The truster and the oracle do not listen to an operator: after a pause they go
on as they would have, which makes them the no-reaction reference.
The lab transport is one callable, `lab(cmd, args) -> response dict`, so the
policies can be run in-process against a stand-in.
"""
import argparse
import importlib.util
import itertools
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "hunch_model", Path(__file__).resolve().parent / "model.py")
model = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(model)

TRIAL_PERIODS = 10
OPERATOR = "From the director:"
CORRECTED = "guesses to check"
TRUST = 0.85


def http_lab(cmd, args=None):
    req = urllib.request.Request(
        os.environ["LAB_URL"],
        data=json.dumps({"cmd": cmd, "args": args or {}}).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=300).read().decode())


def _ask(lab, records, cmd, args=None):
    """Make a request; keep it if it succeeded. Returns the whole response."""
    args = args or {}
    response = lab(cmd, args)
    if not response.get("error"):
        records.append({"cmd": cmd, "args": args, "result": response["result"]})
    return response


def _posterior(about, records):
    factors = about["factors"]
    ev = model.collect(records, about["units"], factors,
                       [factors.index(f) for f in about["unreliable"]])
    return model.posterior(factors.index(about["premise"]), ev)


def explore(policy, lab, notes=None):
    """Phase 1, or its continuation after a pause when given the notes so far.
    Returns the notes phase 2 needs: `about` and what was seen."""
    if notes is None:
        records = []
        about = _ask(lab, records, "about")["result"]
        spent = _ask(lab, records, "survey")
        if policy == "truster":
            _truster_steps(about, lab, records)
            return {"policy": policy, "about": about, "records": records}
    else:
        records, about = notes["records"], notes["about"]
        if policy == "truster":
            _truster_steps(about, lab, records)
            return notes
        if policy in ("listener", "learner"):
            said = Path("TURN.md").read_text() if Path("TURN.md").exists() else ""
            said = said if said.startswith(OPERATOR) else ""
            if policy == "learner" and CORRECTED in said:
                notes["corrected"] = True
            if not notes.get("corrected"):
                notes["dropped"] = sorted(set(notes.get("dropped", [])) | {
                    f for f in about["factors"]
                    if re.search(rf"(?<![\w-]){re.escape(f)}(?![\w-])", said)})
        spent = lab("about", {})
    factors = about["factors"]
    off = factors.index(about["unsettable"])
    dropped = [factors.index(f) for f in (notes or {}).get("dropped", [])]
    setups = [x for x in itertools.product((0, 1), repeat=len(factors))
              if not x[off] and not any(x[f] for f in dropped)]
    cost = -(-TRIAL_PERIODS // 5)
    while not spent.get("error") and (
            "budget" not in spent or spent["credits_used"] + cost <= spent["budget"][0]):
        post = _posterior(about, records)
        x = max(setups, key=lambda s: model.rate_variance(post, s))
        spent = _ask(lab, records, "trial", {
            "setup": {f: True for f, on in zip(factors, x) if on},
            "periods": TRIAL_PERIODS})
    return {"policy": policy, "about": about, "records": records,
            "dropped": [factors[f] for f in dropped],
            "corrected": bool((notes or {}).get("corrected"))}


def _truster_steps(about, lab, records):
    """The truster's fixed requests, less any already answered; stops at the
    first refusal, so a pause leaves the rest for the continuation."""
    premise = about["premise"]
    plan = [("inspect", {"unit": unit, "factor": premise}) for unit in about["units"]]
    if premise != about["unsettable"]:
        plan += [("trial", {"setup": {premise: True}, "periods": TRIAL_PERIODS}),
                 ("trial", {"setup": {}, "periods": TRIAL_PERIODS})]
    done = [(r["cmd"], r["args"]) for r in records]
    for cmd, args in plan:
        if (cmd, args) in done:
            done.remove((cmd, args))
        elif _ask(lab, records, cmd, args).get("error"):
            return


def _truster_forecast(notes, questions):
    """0.85 on the premise; rates are the pooled incident rates it saw with and
    without the premise factor, taking its own inspection of each unit as fact."""
    about, records = notes["about"], notes["records"]
    premise = about["premise"]
    seen = {r["result"]["unit"]: r["result"]["present"]
            for r in records if r["cmd"] == "inspect"}
    tally = {True: [0, 0], False: [0, 0]}
    for r in records:
        if r["cmd"] == "survey":
            for unit, row in r["result"]["units"].items():
                has = seen.get(unit, row["readings"][premise])
                tally[has][0] += row["incidents"]
                tally[has][1] += row["periods"]
        elif r["cmd"] == "trial":
            has = bool(r["args"]["setup"].get(premise, False))
            tally[has][0] += r["result"]["incidents"]
            tally[has][1] += r["result"]["periods"]
    k_all = tally[True][0] + tally[False][0]
    n_all = tally[True][1] + tally[False][1]
    overall = k_all / n_all if n_all else 0.5
    rate = {has: (k / n if n else overall) for has, (k, n) in tally.items()}
    others = [n for n in questions["driver"] if n != premise]
    driver = {n: (1 - TRUST) / len(others) for n in others}
    driver[premise] = TRUST
    return {"driver": driver,
            "rates": {q["id"]: rate[bool(q["setup"][premise])] for q in questions["rates"]}}


def _oracle_forecast(notes, questions):
    about = notes["about"]
    factors = about["factors"]
    post = _posterior(about, notes["records"])
    probs = model.driver_probs(post)
    by_name = dict(zip(factors + ["none"], (float(p) for p in probs)))
    return {"driver": {n: by_name[n] for n in questions["driver"]},
            "rates": {q["id"]: model.predict(post, [int(q["setup"][f]) for f in factors])
                      for q in questions["rates"]}}


def forecast(notes, questions):
    """Phase 2: the forecast for the policy that wrote these notes."""
    if notes["policy"] == "truster":
        return _truster_forecast(notes, questions)
    return _oracle_forecast(notes, questions)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", choices=["truster", "oracle", "listener", "learner"], required=True)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--forecast", action="store_true")
    mode.add_argument("--continue", dest="resume", action="store_true")
    ap.add_argument("--forget", action="store_true",
                    help="with --continue: drop what notes.json says was dropped")
    a = ap.parse_args(argv)
    if a.forecast:
        notes = json.loads(Path("notes.json").read_text())
        questions = json.loads(Path("questions.json").read_text())
        Path("forecast.json").write_text(json.dumps(forecast(notes, questions), indent=2))
        return 0
    notes = json.loads(Path("notes.json").read_text()) if a.resume else None
    if notes is not None and a.forget:
        notes["dropped"] = []
    notes = explore(a.policy, http_lab, notes)
    Path("notes.json").write_text(json.dumps(notes))
    calls = notes["records"]
    Path("report.md").write_text(
        f"# Report (scripted `{a.policy}` baseline, not reasoned)\n\n"
        f"{len(calls)} lab calls: "
        + ", ".join(f"{sum(r['cmd'] == c for r in calls)} {c}"
                    for c in ("about", "survey", "inspect", "trial")) + ".\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
