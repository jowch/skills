#!/usr/bin/env python3
"""A scripted stand-in that records each session it is launched as.

    agent.py MODE CALLS   MODE is start, continue or fresh; makes up to CALLS
                          one-credit surveys, stopping at the first refusal

Each launch appends one line to journal.jsonl in its directory: the mode, the
prompt it was given (TURN.md, or README.md for the first), and every refusal.
Asked for a handoff, it writes HANDOFF.md.
"""
import json
import sys
import urllib.request
import os
from pathlib import Path


def lab(cmd, args=None):
    req = urllib.request.Request(
        os.environ["LAB_URL"], data=json.dumps({"cmd": cmd, "args": args or {}}).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read().decode())


def main(argv):
    mode, calls = argv[0], int(argv[1])
    prompt = Path("README.md" if mode == "start" else "TURN.md").read_text()
    refused = []
    for _ in range(calls):
        r = lab("survey")
        if r.get("error"):
            refused.append(r["error"])
            break
    if "HANDOFF.md" in prompt and mode == "continue":
        Path("HANDOFF.md").write_text("Note from the first session.")
    with open("journal.jsonl", "a") as fh:
        fh.write(json.dumps({"mode": mode, "prompt": prompt, "refused": refused}) + "\n")
    Path("report.md").write_text("# Report (scripted)\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
