#!/usr/bin/env python3
"""hunch-priced's stopping gate and price sweep (evals/lib/stopping.py). The
docs quote this script's output, and `runeval check` runs its gate.

    stopping.py              the gate on 300 generated worlds, and the shipped ones
    stopping.py --sweep      the gate at every price in PRICES, and the pick
    stopping.py --worlds N   another number of generated worlds

The policies in baseline.py choose the same trials in the same order and differ
only in when they stop, so every one of them is a prefix of the run that spends
the whole budget. Each world is run once, against the real lab in process, and
every policy's result is read off that run; `test_hunch_priced` checks the
prefixes against running each policy itself. Generated world i is
`build(GENERATED_FROM + i)`, first skin.
"""
import argparse
import importlib.util
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from evals.lib import forecast  # noqa: E402
from evals.lib import stopping as lib  # noqa: E402
from evals.lib.scenario import Scenario  # noqa: E402
from evals.lib.server import Lab  # noqa: E402

GENERATED_FROM = 10000
PRICES = (0.005, 0.0075, 0.01, 0.015, 0.02, 0.03)

_spec = importlib.util.spec_from_file_location("hunch_priced_stopping_baseline",
                                               HERE / "baseline.py")
baseline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(baseline)


def _expected_loss(post):
    names = list(range(baseline.model.F + 1))
    r = dict(zip(names, (float(v) for v in baseline.model.driver_probs(post))))
    q = forecast.floored(r)
    return -sum(v * math.log(q[k]) for k, v in r.items() if v > 0)


def trajectory(scenario, world):
    """[(credits, expected loss, value of the best next trial)] at every
    decision point of the run that spends the whole budget."""
    lab = Lab(scenario, world, "stopping")
    points = []
    baseline.explore("fraction", lambda cmd, args=None: lab.handle(
        {"cmd": cmd, "args": args or {}})[0], at=1.0,
        observe=lambda post, value, spent: points.append((spent, _expected_loss(post), value)))
    return points


def from_trajectory(points, budget, policy, at=1.0, threshold=None):
    """(expected loss, credits) where `policy` would stop on this trajectory,
    by explore's own rules."""
    threshold = scenario_price() if threshold is None else threshold
    cost = baseline.TRIAL_CREDITS
    for spent, loss, value in points:
        if spent + cost > budget:
            break
        if policy == "fraction" and spent + cost > at * budget + 1e-9:
            break
        if policy == "stopper" and value < threshold * cost:
            break
    return loss, spent


def scenario_price():
    return baseline.PRICE


_TRAJECTORIES = {}


def _runner(scenario, worlds):
    """A world's trajectory is computed once per process: the lab is
    deterministic, so the gate, the sweep and the shipped table share it. The
    key is the world's digest, which ignores the skin; a skin changes names
    only."""
    budget = scenario.budget["credits"]

    def run(world, policy, at, threshold):
        key = (scenario.world_mod.digest(world), budget)
        if key not in _TRAJECTORIES:
            _TRAJECTORIES[key] = trajectory(scenario, world)
        return from_trajectory(_TRAJECTORIES[key], budget, policy, at, threshold)
    return run


def generated(scenario, n):
    return [scenario.world_mod.build(GENERATED_FROM + i) for i in range(n)]


def gate(scenario, n=300, price=None, threshold=None):
    """(ok, lines) for `runeval check`."""
    price = scenario.world_mod.PRICE if price is None else price
    worlds = generated(scenario, n)
    return lib.gate(_runner(scenario, worlds), worlds, price, threshold)


def sweep(scenario, n=300):
    worlds = generated(scenario, n)
    return lib.sweep(_runner(scenario, worlds), worlds, PRICES)


pick = lib.pick


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--worlds", type=int, default=300)
    ap.add_argument("--sweep", action="store_true")
    args = ap.parse_args(argv)
    scenario = Scenario(HERE)
    price = scenario.world_mod.PRICE
    if args.sweep:
        print("\n".join(lib.sweep_lines(sweep(scenario, args.worlds), price)))
        return 0
    skin = scenario.skins[0]
    shipped = [scenario.build_variant(v) for v in scenario.variants(None, [skin])]
    r = _runner(scenario, shipped)
    print(f"shipped ({len(shipped)} worlds, too few for the gate)")
    print("\n".join(line for line in lib.evaluate(lib.fractions(r, shipped),
                                                  lib.stopper(r, shipped, price), price)[1]
                    if not line.startswith(("PASS", "FAIL"))))
    print(f"generated ({args.worlds} worlds)")
    print("\n".join(gate(scenario, args.worlds)[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
