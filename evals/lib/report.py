#!/usr/bin/env python3
"""Turn results.json into something a person reads in ten seconds.

Two tables, and the split between them is the point: the first is what the
agent did, counted from the log; the second is pass/fail on the scenario's own
checks. Anything a model judged goes in a third table, clearly labelled, so it
is never confused with the first two.

A forecast-scored sweep adds its own section: the forecast scores per run,
their means per arm, and each arm's paired difference from the first arm. An
arm run under several conditions appears once per condition, as arm/condition.
"""
import math

from .forecast import PRICED, SCORES

PAIRED = ["driver_expected_loss", "driver_regret", "driver_ref_entropy",
          "rate_expected_loss", "rate_regret", "rate_ref_var"]


def _arm(r):
    """An arm under a condition is compared as an arm of its own, so the paired
    difference between two conditions of one arm is the condition's effect."""
    return r["arm"] if r.get("condition") is None else f"{r['arm']}/{r['condition']}"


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


def _mean(xs):
    return sum(xs) / len(xs)


def _forecast_score(r, score):
    return None if "error" in r["forecast"] else r["forecast"].get(score)


def _process_score(r, score):
    return (r.get("process") or {}).get(score)


def per_world(runs, arm, base, score, get=_forecast_score):
    """{world: mean of (arm - base) on `score`}, and how many variants were
    dropped.

    A difference is taken within a variant (same world, same skin, same noise)
    where both were scored, replicates averaged first. Differences are then
    averaged within a world, because two skins of one world share its data and
    are not independent: the unit is the world. `dropped` counts variants where
    either ran and they could not be compared; if forecasts go missing on the
    hard worlds, the rest are a selected sample."""
    by, world, ran = {}, {}, set()
    for r in runs:
        if _arm(r) in (arm, base):
            ran.add(r["variant"])
        value = get(r, score)
        if value is not None:
            by.setdefault((_arm(r), r["variant"]), []).append(value)
            world[r["variant"]] = r.get("world_seed", r["variant"])
    both = [v for v in ran if (arm, v) in by and (base, v) in by]
    diffs = {}
    for v in both:
        diffs.setdefault(world[v], []).append(_mean(by[arm, v]) - _mean(by[base, v]))
    return {w: _mean(d) for w, d in diffs.items()}, len(ran) - len(both)


def summary(diffs):
    """Mean and standard error over worlds. -> (mean | None, se | None, n)"""
    xs = list(diffs.values())
    if not xs:
        return None, None, 0
    mean, n = _mean(xs), len(xs)
    if n < 2:
        return mean, None, n
    sd = math.sqrt(sum((d - mean) ** 2 for d in xs) / (n - 1))
    return mean, sd / math.sqrt(n), n


def paired(runs, arm, base, score, get=_forecast_score):
    """Mean of (arm - base) on `score`, its standard error over worlds, n and
    dropped (see per_world). -> (mean | None, se | None, n, dropped)"""
    diffs, dropped = per_world(runs, arm, base, score, get)
    return (*summary(diffs), dropped)


def interaction(runs, arm, base_arm, cond, control, score, get=_forecast_score):
    """How much more `cond` moves `arm` than it moves `base_arm`: per world,
    (arm/cond - arm/control) - (base_arm/cond - base_arm/control). Only worlds
    where all four were scored count. -> (mean | None, se | None, n)"""
    mine, _ = per_world(runs, f"{arm}/{cond}", f"{arm}/{control}", score, get)
    theirs, _ = per_world(runs, f"{base_arm}/{cond}", f"{base_arm}/{control}", score, get)
    return summary({w: mine[w] - theirs[w] for w in mine if w in theirs})


def _fmt(mean, se, n):
    return ("—" if mean is None else
            f"{mean:+.3f} ± {'?' if se is None else format(se, '.3f')} ({n})")


def conditions_section(runs, scores=PAIRED, get=_forecast_score):
    """Each condition's effect within an arm, paired by world, and how that
    effect differs from the first arm's. Empty when no run has a condition.
    A scenario lists its control condition first."""
    conds, arms = [], []
    for r in runs:
        if r.get("condition") is not None:
            if r["condition"] not in conds:
                conds.append(r["condition"])
            if r["arm"] not in arms:
                arms.append(r["arm"])
    if len(conds) < 2:
        return []
    control = conds[0]
    lines = [f"### Condition effects (each condition minus {control})", "",
             "Within one arm, on the same worlds and noise; mean ± standard error "
             "over worlds (n). The first rows are each arm's own effect; the "
             f"`vs {arms[0]}` rows are how much more the condition moved that arm "
             f"than it moved {arms[0]}, world by world.", ""]
    rows = []
    for c in conds[1:]:
        for a in arms:
            rows.append([f"{a}: {c} - {control}"]
                        + [_fmt(*paired(runs, f"{a}/{c}", f"{a}/{control}", s, get)[:3])
                           for s in scores])
        for a in arms[1:]:
            rows.append([f"{a} vs {arms[0]}: {c} - {control}"]
                        + [_fmt(*interaction(runs, a, arms[0], c, control, s, get))
                           for s in scores])
    return lines + [table(rows, ["effect"] + list(scores)), ""]


def forecast_section(runs):
    scores = [s for s in PRICED + SCORES if any(s in r["forecast"] for r in runs)] or SCORES
    paired_scores = [s for s in PRICED + PAIRED if s in scores]
    short = [s.replace("driver_", "d ").replace("rate_", "r ").replace("_", " ")
             for s in scores]
    lines = ["## Forecasts", "",
             "d = driver (nats), r = rates (squared error). Lower is better. "
             "`expected loss` = `regret` + what the evidence left open "
             "(`ref entropy`, `ref var`), all computed under the reference "
             "posterior for the evidence the run itself gathered. `loss`, "
             "`ref loss` and `prior loss` score the forecast, that reference and "
             "the prior against the one true world: same means, more noise.",
             "`priced`, where a scenario charges for evidence, is d expected loss "
             "plus its price per credit times the credits spent.", ""]
    rows = []
    for r in runs:
        f = r["forecast"]
        rows.append([r["run_id"], r["variant"], r["metrics"]["credits_used"]]
                    + (["no forecast"] + ["—"] * (len(scores) - 1) if "error" in f
                       else [f"{f[s]:.3f}" for s in scores]))
    lines += [table(rows, ["run", "variant", "credits"] + short), ""]

    arms = []
    for r in runs:
        if _arm(r) not in arms:
            arms.append(_arm(r))
    lines += ["### Mean by arm", ""]
    rows = []
    for a in arms:
        mine = [r["forecast"] for r in runs if _arm(r) == a]
        scored = [f for f in mine if "error" not in f]
        rows.append([a, len(scored), len(mine) - len(scored)]
                    + [f"{_mean([f[s] for f in scored]):.3f}" if scored else "—"
                       for s in scores])
    lines += [table(rows, ["arm", "scored", "missing"] + short), ""]

    def condition(label):
        return label.partition("/")[2]

    pairs = [(a, next(b for b in arms if condition(b) == condition(a))) for a in arms]
    pairs = [(a, b) for a, b in pairs if a != b]
    if pairs:
        first = pairs[0][1].partition("/")[0]
        lines += [f"### Paired difference vs {first}", "",
                  f"arm minus {first}, under the same condition, on the same worlds; "
                  "mean ± standard error over the worlds where both were scored (n). "
                  "Negative is better. `dropped` is the variants left out because a "
                  "forecast was missing: if it is not 0, the rest are a selected "
                  "sample.", ""]
        rows = []
        for a, b in pairs:
            row, dropped = [a], 0
            for s in paired_scores:
                mean, se, n, dropped = paired(runs, a, b, s)
                row.append(_fmt(mean, se, n))
            rows.append(row + [dropped])
        lines += [table(rows, ["arm"] + paired_scores + ["dropped"]), ""]
    return lines + conditions_section(runs, paired_scores)


def process_section(runs):
    """What a scenario's world counts from each run's requests (`process` in
    world.py): the mean by arm, then the condition effects on each count."""
    keys = []
    for r in runs:
        keys += [k for k in r["process"] if k not in keys]
    labels = []
    for r in runs:
        if _arm(r) not in labels:
            labels.append(_arm(r))
    rows = [[a] + [f"{_mean([r['process'][k] for r in runs if _arm(r) == a]):.2f}"
                   for k in keys] for a in labels]
    return (["## Process", "", "Counted from each run's requests by the scenario. "
             "Mean by arm:", "", table(rows, ["arm"] + keys), ""]
            + conditions_section(runs, keys, _process_score))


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

    if any("forecast" in r for r in runs):
        lines += forecast_section([r for r in runs if "forecast" in r])
    if any(r.get("process") for r in runs):
        lines += process_section([r for r in runs if r.get("process")])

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
