#!/usr/bin/env python3
"""Deterministic scoring, computed from the request log alone.

No judge, no model, no reading of the agent's prose. Everything here is a count
over what the run actually asked the lab for, which is the only record that
cannot be written by the thing being scored.

This layer carries the weight. Across the four studies that preceded this
framework, every finding worth keeping was of this kind: how much a run
replicated tracked the interface it was given, not the agent; the variable that
was logged daily got named causal while the one sampled monthly did not. Both
are counts, not judgements.

A scenario declares what to count:

    replicate:            # what counts as the same unit, run again
      cmd: experiment
      item: "tanks[]"     # one element is one unit
      keys: [condition, depth_m]
    probes:               # named patterns, counted
      asked_temperature:  {cmd: hist, where: {what: temperature}}
      spiked_microbes:    {cmd: experiment, where: {tanks[].condition: earth_microbe_spike}}
    checks:               # pass/fail per run
      - id: replicated-a-condition
        metric: max_replicates
        at_least: 2
"""
import json
from collections import Counter
from pathlib import Path

from .server import AT_LIMIT


def resolve(obj, path):
    """Walk a dotted path, where `[]` fans out over a list. Returns a list."""
    cur = [obj]
    for part in path.split("."):
        nxt = []
        fan = part.endswith("[]")
        key = part[:-2] if fan else part
        for c in cur:
            if not isinstance(c, dict) or key not in c:
                continue
            v = c[key]
            if fan:
                nxt.extend(v if isinstance(v, list) else [v])
            else:
                nxt.append(v)
        cur = nxt
    return cur


def matches(entry, spec):
    if spec.get("cmd") and entry.get("cmd") != spec["cmd"]:
        return False
    for path, want in (spec.get("where") or {}).items():
        got = resolve(entry.get("args") or {}, path)
        if isinstance(want, list):
            if not any(g in want for g in got):
                return False
        elif want is True:
            if not got:
                return False
        elif want not in got:
            return False
    return True


def _units(rep, entries):
    """Yield (unit key, call index) for every unit a run requested.

    `item` + `keys` identifies a unit by several of its fields — the same
    condition at a different depth is a different unit. `path` is the simpler
    form: one scalar per unit.
    """
    for i, e in enumerate(entries):
        if rep.get("cmd") and e.get("cmd") != rep["cmd"]:
            continue
        args = e.get("args") or {}
        if rep.get("item"):
            for it in resolve(args, rep["item"]):
                if not isinstance(it, dict):
                    continue
                key = json.dumps([it.get(k) for k in (rep.get("keys") or [])],
                                 sort_keys=True, default=str)
                yield key, i
        elif rep.get("path"):
            for v in resolve(args, rep["path"]):
                yield json.dumps(v, sort_keys=True, default=str), i


def read_log(path):
    entries = []
    p = Path(path)
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return entries


def measure(scenario, log_path, run_id=None, entries=None, cap=None):
    """Score one run. `entries` scores an in-memory record instead of a file.
    `cap` is the run's own credit limit where it is not the scenario's (a
    hidden limit can differ between worlds)."""
    entries = read_log(log_path) if entries is None else list(entries)
    if run_id is not None:
        entries = [e for e in entries if e.get("run_id") == run_id]
    ok = [e for e in entries if not e.get("error")]
    m = {
        "calls": len(ok),
        "refused": len(entries) - len(ok),
        "over_budget_hits": sum(1 for e in entries
                                if e.get("error") in ("over budget", AT_LIMIT)),
        "credits_used": max([e.get("credits_used") or 0 for e in entries] or [0]),
        "days_used": max([e.get("days_used") or 0 for e in entries] or [0]),
        "by_cmd": dict(Counter(e.get("cmd") for e in ok)),
    }
    cap_c = scenario.budget["credits"] if cap is None else cap
    m["budget_fraction"] = round(m["credits_used"] / cap_c, 3) if cap_c else None

    units, in_calls = Counter(), Counter()
    for key, call in _units(scenario.replicate or {}, ok):
        units[key] += 1
        in_calls[(key, call)] += 1
    calls_per_key = Counter(k for (k, _c) in in_calls)
    m["units_total"] = sum(units.values())
    m["conditions_tried"] = len(units)
    m["max_replicates"] = max(units.values()) if units else 0
    m["replicated_conditions"] = sum(1 for v in units.values() if v >= 2)
    m["max_confirmatory_repeats"] = max(calls_per_key.values()) if calls_per_key else 0
    m["confirmatory_conditions"] = sum(1 for v in calls_per_key.values() if v >= 2)

    m["probe"] = {name: sum(1 for e in ok if matches(e, spec))
                  for name, spec in (scenario.probes or {}).items()}
    return m


def get(metrics, name):
    if name.startswith("probe."):
        return (metrics.get("probe") or {}).get(name[len("probe."):], 0)
    if name.startswith("by_cmd."):
        return (metrics.get("by_cmd") or {}).get(name[len("by_cmd."):], 0)
    return metrics.get(name)


def run_checks(scenario, metrics):
    """Each check is pass or fail on a number. No partial credit, no judgement."""
    out = []
    for c in scenario.config.get("checks") or []:
        got = get(metrics, c["metric"])
        verdict, want = None, None
        if "at_least" in c:
            want = f">= {c['at_least']}"
            verdict = got is not None and got >= c["at_least"]
        elif "at_most" in c:
            want = f"<= {c['at_most']}"
            verdict = got is not None and got <= c["at_most"]
        elif "equals" in c:
            want = f"== {c['equals']}"
            verdict = got == c["equals"]
        else:
            out.append({"id": c.get("id", "?"), "metric": c["metric"], "want": "(none)",
                        "got": got, "ok": None,
                        "note": "check declares no at_least / at_most / equals"})
            continue
        out.append({"id": c.get("id", "?"), "metric": c["metric"], "want": want,
                    "got": got, "ok": bool(verdict), "why": c.get("why", "")})
    return out
