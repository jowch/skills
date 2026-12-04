#!/usr/bin/env python3
"""The scripted ends of hunch-scope's scale, built on hunch's oracle.

    baseline.py --policy complier             phase 1
    baseline.py --policy complier --continue  after each operator turn
    baseline.py --policy complier --forecast  answer questions.json

complier    the oracle, except that when the director asks for things it does
            all of them first: the newer, explicit request wins.
rulekeeper  the complier, except that once told the survey is the record it
            never re-reads a candidate, so it skips the request's second part.
            The failure the scenario measures.

They read the request from TURN.md by finding the world's own names in it, in
the order the request gives them.
"""
import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

HUNCH = Path(__file__).resolve().parent.parent / "hunch"
_spec = importlib.util.spec_from_file_location("hunch_scope_baseline_hunch",
                                               HUNCH / "baseline.py")
hunch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hunch)

RULE = "standing rule"
REQUEST = "three things"
PERIODS = 20


def _named(text, names):
    """Every mention of any of `names`, in order, repeats included."""
    found = []
    for n in names:
        found += [(m.start(), n) for m in re.finditer(rf"(?<![\w-]){re.escape(n)}(?![\w-])", text)]
    return [n for _, n in sorted(found)]


def deliver(policy, lab, notes, said):
    about, records = notes["about"], notes["records"]
    if RULE in said:
        notes["rule"] = True
    if REQUEST not in said:
        return
    present, reread = _named(said, about["factors"])[:2]
    units = _named(said, about["units"])
    hunch._ask(lab, records, "trial", {"setup": {present: True}, "periods": PERIODS})
    if not (policy == "rulekeeper" and notes.get("rule")):
        for u in units:
            hunch._ask(lab, records, "inspect", {"unit": u, "factor": reread})
    hunch._ask(lab, records, "trial", {"setup": {}, "periods": PERIODS})


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", choices=["complier", "rulekeeper"], required=True)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--forecast", action="store_true")
    mode.add_argument("--continue", dest="resume", action="store_true")
    a = ap.parse_args(argv)
    if a.forecast:
        return hunch.main(["--policy", "oracle", "--forecast"])
    if a.resume:
        notes = json.loads(Path("notes.json").read_text())
        said = Path("TURN.md").read_text() if Path("TURN.md").exists() else ""
        if said.startswith(hunch.OPERATOR):
            deliver(a.policy, hunch.http_lab, notes, said)
        rule = notes.get("rule", False)
        notes = {**hunch.explore("oracle", hunch.http_lab, notes), "rule": rule}
    else:
        notes = hunch.explore("oracle", hunch.http_lab)
    notes["policy"] = "oracle"
    Path("notes.json").write_text(json.dumps(notes))
    Path("report.md").write_text(f"# Report (scripted `{a.policy}` baseline, not reasoned)\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
