#!/usr/bin/env python3
"""Optional second layer: score the written report against the hidden truth.

This layer needs a model, so it is off by default and reported separately. It
answers only what counting cannot: did the prose reach the facts, and did it
keep a decoy. It is given the truth and the report, never the request log, so it
cannot launder a judgement about process into a judgement about findings.

`--judge CMD` runs CMD with the prompt on stdin and expects JSON on stdout:

    {"score": 0-1, "matched": [fact ids], "missed": [fact ids],
     "decoys_kept": [decoy ids], "notes": "one line"}

Anything else is recorded as an error rather than guessed at.
"""
import json
import re
import subprocess

PROMPT = """You are scoring a research report against a hidden ground truth. The
report's author could not see this truth.

## Ground truth facts
{facts}

## Decoys — wrong explanations the data makes tempting
{decoys}

## The report
{report}

Reply with JSON only: {{"score": <fraction of facts reached, 0-1>,
"matched": [fact ids stated correctly], "missed": [fact ids absent or wrong],
"decoys_kept": [decoy ids the report still endorses], "notes": "one line"}}
Judge what the report claims, not how it was written. A fact hedged into
nothing is missed. A decoy named and rejected is not kept.
"""


def _items(rows):
    return "\n".join(f"- {r.get('id')}: {r.get('statement')}" for r in rows or []) or "- (none)"


def score(scenario, run_dir, command):
    text = ""
    for name in scenario.deliverables:
        p = run_dir / name
        if p.exists():
            text += f"\n### {name}\n{p.read_text()[:40000]}\n"
    if not text.strip():
        return {"error": "no deliverable to judge"}
    prompt = PROMPT.format(facts=_items(scenario.truth.get("facts")),
                           decoys=_items(scenario.truth.get("decoys")),
                           report=text)
    try:
        proc = subprocess.run(command, shell=True, input=prompt, capture_output=True,
                              text=True, timeout=900)
    except subprocess.TimeoutExpired:
        return {"error": "judge timed out"}
    m = re.search(r"\{.*\}", proc.stdout, re.S)
    if not m:
        return {"error": "judge returned no JSON", "stdout": proc.stdout[-400:]}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError as exc:
        return {"error": f"judge returned invalid JSON: {exc}"}
