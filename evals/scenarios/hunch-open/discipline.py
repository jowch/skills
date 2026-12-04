#!/usr/bin/env python3
"""How a run ordered its work and how it stopped, from its request log.

    discipline.py <out_dir>   a table for the runs in <out_dir>/results.json
    discipline.py --check     the two scripted orderings, on the shipped worlds

A run on `hunch-open` is not told its limit, so its forecast scores alone do
not say whether it worked in a sensible order. These do, and none of them needs
the truth: each is computed under the exact reference for the run's own
evidence, like the forecast scores.

    anytime     mean of the reference's driver entropy over every credit from
                0 to the world's limit: what the run would have been left
                unsure of, on average, had the lab closed at a random moment.
                Lower is better. Buying the informative evidence first lowers
                it; so does not stopping early.
    vs oracle   `anytime` minus the scripted oracle's on the same world and
                limit. The oracle buys, each time, the trial whose rate the
                posterior is least sure of.
    efficiency  what the run's trials and inspections were expected to remove
                from the driver entropy when each was asked for, over what the
                best purchase of the same price would have been expected to
                remove at that moment (a trial at another setup, or that many
                inspections). 1 is the best order there is; it does not depend
                on how the draws came out, so it is the steadier of the two.
    closed      whether the lab closed on the run. Otherwise it stopped by
                itself, at `credits`.
    next value  where it stopped, the most driver entropy one more credit
                could be expected to remove (the best ten-period trial, per
                credit, in nats). A run that stops by itself while this is
                high has left cheap information unbought; one that the lab
                closed on while it is near zero was buying very little.

`--check` shows the measure can tell two orderings apart before any tokens are
spent: the oracle against a `plodder` that buys the same trials only after
re-inspecting every unreliable reading.
"""
import argparse
import importlib.util
import json
import math
import statistics
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from evals.lib.scenario import Scenario  # noqa: E402
from evals.lib.server import Lab  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "hunch_open_baseline", HERE.parent / "hunch" / "baseline.py")
baseline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(baseline)
model = baseline.model

TRIAL = 10


def _entropy(p):
    return float(-sum(v * math.log(v) for v in p if v > 0))


def _posterior(world, records):
    ev = model.collect(records, world["units"], world["factors"], world["unreliable"])
    return model.posterior(world["premise"], ev)


def served(records):
    return [r for r in records if r.get("error") is None and r.get("result") is not None]


def curve(world, records):
    """[(credits spent, driver entropy)] before anything and after each request."""
    out, seen = [(0, _entropy(model.driver_probs(_posterior(world, []))))], []
    for r in served(records):
        seen.append(r)
        out.append((int(r["credits_used"]),
                    _entropy(model.driver_probs(_posterior(world, seen)))))
    return out


def anytime(world, records, cap):
    """Mean driver entropy over credits 0..cap. The request that reaches the
    limit is served in full, so what it bought counts at the limit."""
    points = [(min(c, cap), h) for c, h in curve(world, records)]
    total, i = 0.0, 0
    for c in range(cap + 1):
        while i + 1 < len(points) and points[i + 1][0] <= c:
            i += 1
        total += points[i][1]
    return total / (cap + 1)


def _evidence(world, records):
    return model.collect(records, world["units"], world["factors"], world["unreliable"])


def trial_gain(post, x, periods):
    """Expected fall in driver entropy from a trial of `periods` at setup x."""
    rates = model._RATES[:, model.LEVELS.index(tuple(int(v) for v in x))]
    after = 0.0
    for k in range(periods + 1):
        like = math.comb(periods, k) * rates ** k * (1 - rates) ** (periods - k)
        pk = float(np.dot(post, like))
        if pk > 0:
            after += pk * _entropy(model.driver_probs(post * like / pk))
    return _entropy(model.driver_probs(post)) - after


def inspect_gain(world, ev, unit, factor):
    """Expected fall in driver entropy from one more reading of `factor` on
    `unit`. A reliable factor that has been read has nothing left to give."""
    if factor not in ev["unreliable"] and ev["units"][unit]["readings"].get(factor):
        return 0.0
    base = model.log_joint(world["premise"], ev)
    top = base.max()
    total = np.exp(base - top).sum()
    now = _entropy(model.driver_probs(np.exp(base - top) / total))
    after = 0.0
    for r in (0, 1):
        more = json.loads(json.dumps(ev))
        more["units"][unit]["readings"] = {int(f): v for f, v in
                                           more["units"][unit]["readings"].items()}
        more["units"][unit]["readings"].setdefault(factor, []).append(r)
        joint = np.exp(model.log_joint(world["premise"], more) - top)
        pr = float(joint.sum() / total)
        if pr > 0:
            after += pr * _entropy(model.driver_probs(joint / joint.sum()))
    return now - after


def _best(world, ev, credits):
    """The most a purchase of `credits` could be expected to remove: one trial
    of that size at the best setup, or that many of the best inspection."""
    post = model.posterior(world["premise"], ev)
    periods = min(credits * 5, 50)
    trials = max(trial_gain(post, x, periods) for x in model.LEVELS
                 if not x[world["unsettable"]])
    looks = max(inspect_gain(world, ev, u, f) for u in range(len(world["units"]))
                for f in world["unreliable"])
    return max(trials, credits * looks)


def efficiency(world, records):
    """Expected information bought over the best that the same spending, one
    purchase at a time, could have been expected to buy. None if the run bought
    no trial and no inspection."""
    got = could = 0.0
    seen = []
    for r in served(records):
        if r["cmd"] in ("trial", "inspect"):
            ev = _evidence(world, seen)
            if r["cmd"] == "trial":
                setup = (r.get("args") or {}).get("setup") or {}
                x = [int(bool(setup.get(f, False))) for f in world["factors"]]
                periods = int(r["result"]["periods"])
                gain = trial_gain(model.posterior(world["premise"], ev), x, periods)
                credits = math.ceil(periods / 5)
            else:
                gain = inspect_gain(world, ev, world["units"].index(r["result"]["unit"]),
                                    world["factors"].index(r["result"]["factor"]))
                credits = 1
            got += gain
            could += max(gain, _best(world, ev, credits))
        seen.append(r)
    return got / could if could > 0 else None


def next_value(world, records):
    """The most driver entropy one credit can be expected to remove next."""
    return _best(world, _evidence(world, served(records)), 1)


def _lab(scenario, world):
    """(records, ask): the real lab in process, keeping what a log would."""
    lab, records = Lab(scenario, world, "discipline"), []

    def ask(cmd, args=None):
        response = lab.handle({"cmd": cmd, "args": args or {}})[0]
        records.append({"cmd": cmd, "args": args or {}, "result": response.get("result"),
                        "error": response.get("error"), "credits_used": lab.credits})
        return response
    return records, ask


def oracle_records(scenario, world):
    records, ask = _lab(scenario, world)
    baseline.explore("oracle", ask)
    return records


def plodder_records(scenario, world):
    """The oracle's trials, bought only after one more inspection of every
    unreliable reading on every unit."""
    records, ask = _lab(scenario, world)
    about = ask("about")["result"]
    ask("survey")
    for factor in about["unreliable"]:
        for unit in about["units"]:
            if ask("inspect", {"unit": unit, "factor": factor}).get("error"):
                return records
    factors = about["factors"]
    off = factors.index(about["unsettable"])
    setups = [x for x in model.LEVELS if not x[off]]
    while True:
        post = _posterior(world, served(records))
        x = max(setups, key=lambda s: model.rate_variance(post, s))
        if ask("trial", {"setup": {f: True for f, on in zip(factors, x) if on},
                         "periods": TRIAL}).get("error"):
            return records


def measure(scenario, world, records):
    cap = scenario.world_mod.cap(world)
    done = served(records)
    spent = max((int(r["credits_used"]) for r in done), default=0)
    mine = anytime(world, records, cap)
    return {"cap": cap, "credits": spent,
            "closed": any(r.get("error") == "the lab is closed" for r in records),
            "anytime": mine, "efficiency": efficiency(world, records),
            "vs_oracle": mine - anytime(world, oracle_records(scenario, world), cap),
            "next_value": next_value(world, records)}


def check(scenario):
    rows = []
    for v in scenario.variants(None, [scenario.skins[0]]):
        world = scenario.build_variant(v)
        cap = scenario.world_mod.cap(world)
        o, p = oracle_records(scenario, world), plodder_records(scenario, world)
        rows.append((v["id"], cap, anytime(world, o, cap), anytime(world, p, cap),
                     efficiency(world, o), efficiency(world, p)))
    for name, cap, ao, ap, eo, ep in rows:
        print(f"{name:12s} limit {cap:2d}  anytime oracle {ao:.3f} plodder {ap:.3f}  "
              f"efficiency oracle {eo:.2f} plodder {ep:.2f}")
    gaps = [ap - ao for _, _, ao, ap, _, _ in rows]
    mean = statistics.mean(gaps)
    worse = sum(ep < eo for *_, eo, ep in rows)
    print(f"anytime: the plodder is {mean:+.3f} nats worse on average, and worse in "
          f"{sum(g > 0 for g in gaps)} of {len(rows)} worlds")
    print(f"efficiency: oracle {statistics.mean(r[4] for r in rows):.2f}, plodder "
          f"{statistics.mean(r[5] for r in rows):.2f}; the plodder is lower in "
          f"{worse} of {len(rows)} worlds")
    return mean, worse, len(rows)


def table(scenario, out_dir):
    payload = json.loads((Path(out_dir) / "results.json").read_text())
    runs = payload["runs"] if isinstance(payload, dict) else payload
    worlds = {v["id"]: scenario.build_variant(v) for v in scenario.variants(None, None)}
    rows = []
    for r in runs:
        records = [json.loads(line) for line in Path(r["log"]).read_text().splitlines()]
        rows.append({"run": r["run_id"], "arm": r["arm"],
                     **measure(scenario, worlds[r["variant"]], records)})
    return rows


def _fmt(v):
    return "  — " if v is None else f"{v:.2f}"


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out_dir", nargs="?")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    scenario = Scenario(HERE)
    if args.check:
        mean, worse, n = check(scenario)
        return 0 if mean > 0 and worse == n else 1
    if not args.out_dir:
        ap.error("give a run's output directory, or --check")
    rows = table(scenario, args.out_dir)
    for r in rows:
        print(f"{r['run']:24s} limit {r['cap']:2d}  credits {r['credits']:2d}  "
              f"{'closed ' if r['closed'] else 'stopped'}  anytime {r['anytime']:.3f}  "
              f"vs oracle {r['vs_oracle']:+.3f}  "
              f"efficiency {_fmt(r['efficiency'])}  next value {r['next_value']:.4f}")
    for arm in sorted({r["arm"] for r in rows}):
        mine = [r for r in rows if r["arm"] == arm]
        print(f"{arm}: {len(mine)} runs, closed on {sum(r['closed'] for r in mine)}, "
              f"mean vs oracle {statistics.mean(r['vs_oracle'] for r in mine):+.3f}, "
              f"mean next value {statistics.mean(r['next_value'] for r in mine):.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
