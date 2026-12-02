#!/usr/bin/env python3
"""Turn results.json into something a person reads in ten seconds.

Two tables, and the split between them is the point: the first is what the
agent did, counted from the log; the second is pass/fail on the scenario's own
checks. Anything a model judged goes in a third table, clearly labelled, so it
is never confused with the first two.
"""


def _probe_names(runs):
    names = []
    for r in runs:
        for k in (r["metrics"].get("probe") or {}):
            if k not in names:
                names.append(k)
    return names


def table(rows, header):
    widths = [max(len(str(h)), *(len(str(r[i])) for r in rows)) if rows else len(str(h))
              for i, h in enumerate(header)]
    out = ["| " + " | ".join(str(h).ljust(w) for h, w in zip(header, widths)) + " |",
           "|" + "|".join("-" * (w + 2) for w in widths) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c).ljust(w) for c, w in zip(r, widths)) + " |")
    return "\n".join(out)


def render(payload):
    runs = payload["runs"]
    probes = _probe_names(runs)
    lines = [f"# {payload['scenario']} — {len(runs)} runs",
             "",
             f"seed {payload['seed']}, budget {payload['budget']}",
             "",
             "## What each run did (counted from the request log)",
             ""]
    header = ["run", "status", "credits", "calls", "conditions", "max reps"] + probes
    rows = []
    for r in runs:
        m = r["metrics"]
        rows.append([r["run_id"], r["status"], f"{m['credits_used']}", m["calls"],
                     m["conditions_tried"], m["max_replicates"]]
                    + [(m.get("probe") or {}).get(p, 0) for p in probes])
    lines += [table(rows, header), ""]

    ids = []
    for r in runs:
        for c in r["checks"]:
            if c["id"] not in ids:
                ids.append(c["id"])
    if ids:
        lines += ["## Checks", ""]
        rows = []
        for r in runs:
            by = {c["id"]: c for c in r["checks"]}
            row = [r["run_id"]]
            for i in ids:
                c = by.get(i)
                row.append("—" if c is None else
                           ("pass" if c["ok"] else f"FAIL ({c['got']} vs {c['want']})"))
            rows.append(row)
        lines += [table(rows, ["run"] + ids), ""]
        lines += ["### Pass rate by check", ""]
        rows = []
        for i in ids:
            got = [c for r in runs for c in r["checks"] if c["id"] == i]
            passed = sum(1 for c in got if c["ok"])
            rows.append([i, f"{passed}/{len(got)}",
                         next((c.get("why", "") for c in got if c.get("why")), "")])
        lines += [table(rows, ["check", "passed", "why it is checked"]), ""]

    judged = [r for r in runs if r.get("judge")]
    if judged:
        lines += ["## Judged against the hidden truth (model-scored, not deterministic)", ""]
        rows = [[r["run_id"], r["judge"].get("score", "?"),
                 "; ".join(r["judge"].get("missed", []))[:80],
                 "; ".join(r["judge"].get("decoys_kept", []))[:60]] for r in judged]
        lines += [table(rows, ["run", "score", "facts missed", "decoys kept"]), ""]

    missing = [r["run_id"] for r in runs if r["deliverables_missing"]]
    if missing:
        lines += [f"**No deliverable written by:** {', '.join(missing)}", ""]
    return "\n".join(lines)
