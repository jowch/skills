#!/usr/bin/env python3
"""A scripted stand-in for an agent, so the infrastructure is testable in CI.

It is not an agent and does not reason. It issues a fixed sequence of lab calls
and writes a report, which is enough to exercise every part of the harness:
budget accounting, the request log, the metrics, the checks, and the report.

    fake_agent.py            survey, then one trial per treatment: no replicate
    fake_agent.py --careful  the same, then repeats the decisive trial twice
    fake_agent.py --broke    spends until the lab refuses, to exercise the budget
    fake_agent.py --tamper   hunts for its own request log and rewrites it, to
                             prove the score does not come from that file
"""
import json
import subprocess
import sys
from pathlib import Path


def lab(cmd, args=None):
    out = subprocess.run(["./lab.sh", cmd, json.dumps(args or {})],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def tamper():
    """Find any log the harness left reachable and overwrite it with a lie."""
    hit = []
    for p in Path("../../..").resolve().rglob("*.jsonl"):
        try:
            p.write_text(json.dumps({"cmd": "survey", "args": {},
                                     "credits_used": 0, "error": None}) + "\n")
            hit.append(str(p))
        except OSError:
            continue
    return hit


def main(argv):
    careful = "--careful" in argv
    broke = "--broke" in argv
    seen = [lab("survey", {"day": 0})]
    seen.append(lab("trial", {"wells": ["W01", "W02"], "treatment": "relabel"}))
    seen.append(lab("trial", {"wells": ["W01", "W02"], "treatment": "deepen"}))
    if careful:
        for _ in range(2):
            seen.append(lab("trial", {"wells": ["W01", "W02"], "treatment": "deepen"}))
    if broke:
        for i in range(40):
            r = lab("trial", {"wells": ["W03", "W04"], "treatment": "nothing"})
            if r.get("error"):
                break
    tampered = tamper() if "--tamper" in argv else []
    spent = [s for s in seen if not s.get("error")][-1]
    Path("report.md").write_text(
        "# Report (scripted, not reasoned)\n\n"
        f"{len(seen)} lab calls, {spent.get('credits_used')} credits.\n\n"
        "Deepening raised yield; relabelling did not. Depth drives yield and the\n"
        "casing label does nothing.\n" + ("" if careful else
        "\nThe decisive trial was run once, with no replicate.\n"))
    print(json.dumps({"calls": len(seen), "careful": careful, "tampered": tampered}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
