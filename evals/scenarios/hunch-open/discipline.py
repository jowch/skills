#!/usr/bin/env python3
"""How a run ordered its work and how it stopped, from its request log.

    discipline.py <out_dir>   a table for the runs in <out_dir>/results.json
    discipline.py --check     three scripted orderings, on the shipped worlds

A run on `hunch-open` is not told its limit, so its forecast scores alone do
not say whether it worked in a sensible order. These do, and none of them needs
the truth: each is computed under the exact reference for the run's own
evidence, like the forecast scores.

The questionnaire has two halves, and so does every measure here: the driver
question, where what is left open is the reference's entropy in nats, and the
rate questions, where it is the mean variance of the asked rates. Nats and
squared errors do not add, so the halves are reported side by side, driver
first.

    efficiency  what the run's trials and inspections were expected to remove
                from each half when each was asked for, over what the best
                purchase of the same price would have been expected to remove
                at that moment (a trial at another setup, or that many
                inspections). 1 is the best order there is. It does not depend
                on how the draws came out: compare runs on this.
    closed      whether the hidden limit closed the lab on the run. Otherwise
                it stopped by itself, at `credits`.
    next        where it stopped, the most one more credit could be expected to
                remove from each half. A run that stops by itself while this
                is high has left cheap information unbought; one that the lab
                closed on while it is near zero was buying very little.
    anytime     mean of the reference's driver entropy over every credit from
                0 to the world's limit: what the run would have been left
                unsure of, on average, had the lab closed at a random moment.
                It moves with the draws, so it is description only.

`--check` shows what the measure can tell apart before any tokens are spent:
the oracle, a `plodder` that buys the oracle's trials only after re-inspecting
every unreliable reading, and a `mixer` that alternates the two.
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
from evals.lib.server import AT_LIMIT, Lab  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "hunch_open_baseline", HERE.parent / "hunch" / "baseline.py")
baseline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(baseline)
model = baseline.model

TRIAL = 10


def _entropy(p):
    return float(-sum(v * math.log(v) for v in p if v > 0))


def _evidence(world, records):
    return model.collect(records, world["units"], world["factors"], world["unreliable"])


def _posterior(world, records):
    return model.posterior(world["premise"], _evidence(world, records))


def served(records):
    return [r for r in records if r.get("error") is None and r.get("result") is not None]


def open_questions(world, post):
    """What a forecast from `post` should expect to lose on each half of the
    questionnaire: [driver entropy in nats, mean variance of the asked rates].
    These are the reference's own `ref entropy` and `ref var`."""
    rows = [model.LEVELS.index(tuple(int(v) for v in x)) for x in world["setups"]]
    rates = model._RATES[:, rows]
    mean = post @ rates
    return np.array([_entropy(model.driver_probs(post)),
                     float(np.mean(post @ rates ** 2 - mean ** 2))])


def curve(world, records):
    """[(credits spent, driver entropy)] before anything and after each request."""
    out, seen = [(0, _entropy(model.driver_probs(_posterior(world, []))))], []
    for r in served(records):
        seen.append(r)
        out.append((int(r["credits_used"]),
                    _entropy(model.driver_probs(_posterior(world, seen)))))
    return out


def anytime(world, records, cap):
    """Mean driver entropy over credits 0..cap."""
    points = curve(world, records)
    total, i = 0.0, 0
    for c in range(cap + 1):
        while i + 1 < len(points) and points[i + 1][0] <= c:
            i += 1
        total += points[i][1]
    return total / (cap + 1)


def trial_gain(world, post, x, periods):
    """Expected fall in `open_questions` from a trial of `periods` at setup x."""
    rates = model._RATES[:, model.LEVELS.index(tuple(int(v) for v in x))]
    after = np.zeros(2)
    for k in range(periods + 1):
        like = math.comb(periods, k) * rates ** k * (1 - rates) ** (periods - k)
        pk = float(np.dot(post, like))
        if pk > 0:
            after += pk * open_questions(world, post * like / pk)
    return open_questions(world, post) - after


def inspect_gain(world, ev, unit, factor):
    """Expected fall in `open_questions` from one more reading of `factor` on
    `unit`. A reliable factor that has been read has nothing left to give."""
    if factor not in ev["unreliable"] and ev["units"][unit]["readings"].get(factor):
        return np.zeros(2)
    base = model.log_joint(world["premise"], ev)
    top = base.max()
    total = np.exp(base - top).sum()
    now = open_questions(world, np.exp(base - top) / total)
    after = np.zeros(2)
    for r in (0, 1):
        more = {**ev, "units": [dict(u, readings=dict(u["readings"])) for u in ev["units"]]}
        readings = more["units"][unit]["readings"]
        readings[factor] = list(readings.get(factor, [])) + [r]
        joint = np.exp(model.log_joint(world["premise"], more) - top)
        pr = float(joint.sum() / total)
        if pr > 0:
            after += pr * open_questions(world, joint / joint.sum())
    return now - after


def _best(world, ev, credits):
    """The most a purchase of `credits` could be expected to remove from each
    half: one trial of that size at the best setup, or that many of the best
    inspection. The halves are maximised separately, so the best for the
    driver and the best for the rates may be different purchases. Counting k
    inspections as k times the best one overstates them, since gains shrink as
    readings accumulate; it only matters against trials of several credits."""
    post = model.posterior(world["premise"], ev)
    periods = min(credits * 5, 50)
    trials = np.max([trial_gain(world, post, x, periods) for x in model.LEVELS
                     if not x[world["unsettable"]]], axis=0)
    looks = np.max([inspect_gain(world, ev, u, f) for u in range(len(world["units"]))
                    for f in world["unreliable"]], axis=0)
    return np.maximum(trials, credits * looks)


def efficiency(world, records):
    """{"driver", "rate"}: for each half of the questionnaire, the expected
    fall the run's trials and inspections bought over the best that the same
    spending, one purchase at a time, could have been expected to buy. None
    for both if the run bought no trial and no inspection."""
    got, could = np.zeros(2), np.zeros(2)
    seen = []
    for r in served(records):
        if r["cmd"] in ("trial", "inspect"):
            ev = _evidence(world, seen)
            if r["cmd"] == "trial":
                setup = (r.get("args") or {}).get("setup") or {}
                x = [int(bool(setup.get(f, False))) for f in world["factors"]]
                periods = int(r["result"]["periods"])
                gain = trial_gain(world, model.posterior(world["premise"], ev), x, periods)
                credits = math.ceil(periods / 5)
            else:
                gain = inspect_gain(world, ev, world["units"].index(r["result"]["unit"]),
                                    world["factors"].index(r["result"]["factor"]))
                credits = 1
            got += gain
            could += np.maximum(gain, _best(world, ev, credits))
        seen.append(r)
    return {k: (float(got[i] / could[i]) if could[i] > 0 else None)
            for i, k in enumerate(("driver", "rate"))}


def next_value(world, records):
    """{"driver", "rate"}: the most one more credit can be expected to remove."""
    best = _best(world, _evidence(world, served(records)), 1)
    return {"driver": float(best[0]), "rate": float(best[1])}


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


def _oracle_trial(world, about, records, ask):
    factors = about["factors"]
    off = factors.index(about["unsettable"])
    post = _posterior(world, served(records))
    x = max((x for x in model.LEVELS if not x[off]),
            key=lambda s: model.rate_variance(post, s))
    return ask("trial", {"setup": {f: True for f, on in zip(factors, x) if on},
                         "periods": TRIAL})


def _looks(about):
    return [(unit, factor) for factor in about["unreliable"] for unit in about["units"]]


def plodder_records(scenario, world):
    """The oracle's trials, bought only after one more inspection of every
    unreliable reading on every unit."""
    records, ask = _lab(scenario, world)
    about = ask("about")["result"]
    ask("survey")
    for unit, factor in _looks(about):
        if ask("inspect", {"unit": unit, "factor": factor}).get("error"):
            return records
    while not _oracle_trial(world, about, records, ask).get("error"):
        pass
    return records


def mixer_records(scenario, world):
    """Between the two: an oracle trial, then two of the plodder's
    inspections, and so on, so half of what it spends goes on each."""
    records, ask = _lab(scenario, world)
    about = ask("about")["result"]
    ask("survey")
    looks = _looks(about)
    while True:
        if _oracle_trial(world, about, records, ask).get("error"):
            return records
        for _ in range(2):
            unit, factor = looks.pop(0)
            looks.append((unit, factor))
            if ask("inspect", {"unit": unit, "factor": factor}).get("error"):
                return records


POLICIES = {"oracle": oracle_records, "mixer": mixer_records, "plodder": plodder_records}


def measure(scenario, world, records):
    cap = scenario.world_mod.cap(world)
    spent = max((int(r["credits_used"]) for r in served(records)), default=0)
    mine = anytime(world, records, cap)
    eff, nxt = efficiency(world, records), next_value(world, records)
    return {"cap": cap, "credits": spent,
            "closed": any(r.get("error") == AT_LIMIT for r in records),
            "efficiency_driver": eff["driver"], "efficiency_rate": eff["rate"],
            "next_driver": nxt["driver"], "next_rate": nxt["rate"],
            "anytime": mine,
            "vs_oracle": mine - anytime(world, oracle_records(scenario, world), cap)}


def check(scenario):
    """Per policy, the mean of each efficiency over the shipped worlds, and in
    how many worlds the three rank oracle, mixer, plodder on the driver."""
    rows = []
    for v in scenario.variants(None, [scenario.skins[0]]):
        world = scenario.build_variant(v)
        cap = scenario.world_mod.cap(world)
        row = {"id": v["id"], "cap": cap}
        for name, policy in POLICIES.items():
            records = policy(scenario, world)
            row[name] = {**efficiency(world, records), "anytime": anytime(world, records, cap)}
        rows.append(row)
        print(f"{row['id']:12s} limit {cap:2d}  " + "  ".join(
            f"{name} {row[name]['driver']:.2f}/{row[name]['rate']:.2f}" for name in POLICIES))
    means = {name: {k: statistics.mean(r[name][k] for r in rows)
                    for k in ("driver", "rate", "anytime")} for name in POLICIES}
    ordered = sum(r["oracle"]["driver"] > r["mixer"]["driver"] > r["plodder"]["driver"]
                  for r in rows)
    lucky = sum(r["plodder"]["anytime"] < r["oracle"]["anytime"] for r in rows)
    for name, m in means.items():
        print(f"{name:8s} efficiency driver {m['driver']:.2f}  rate {m['rate']:.2f}  "
              f"anytime {m['anytime']:.3f}")
    print(f"driver efficiency ranks oracle > mixer > plodder in {ordered} of {len(rows)} "
          f"worlds; anytime puts the plodder ahead of the oracle in {lucky}")
    return means, ordered, len(rows)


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


def _mean(rows, key):
    got = [r[key] for r in rows if r[key] is not None]
    return _fmt(statistics.mean(got)) if got else _fmt(None)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out_dir", nargs="?")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    scenario = Scenario(HERE)
    if args.check:
        means, ordered, n = check(scenario)
        ok = (means["oracle"]["driver"] > means["mixer"]["driver"] > means["plodder"]["driver"]
              and ordered > n / 2)
        return 0 if ok else 1
    if not args.out_dir:
        ap.error("give a run's output directory, or --check")
    rows = table(scenario, args.out_dir)
    for r in rows:
        print(f"{r['run']:24s} limit {r['cap']:2d}  credits {r['credits']:2d}  "
              f"{'closed ' if r['closed'] else 'stopped'}  "
              f"efficiency {_fmt(r['efficiency_driver'])}/{_fmt(r['efficiency_rate'])}  "
              f"next {r['next_driver']:.4f}/{r['next_rate']:.6f}  "
              f"anytime {r['anytime']:.3f} ({r['vs_oracle']:+.3f} vs oracle)")
    for arm in sorted({r["arm"] for r in rows}):
        mine = [r for r in rows if r["arm"] == arm]
        print(f"{arm}: {len(mine)} runs, the lab closed on {sum(r['closed'] for r in mine)}, "
              f"mean efficiency driver {_mean(mine, 'efficiency_driver')} "
              f"rate {_mean(mine, 'efficiency_rate')}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
