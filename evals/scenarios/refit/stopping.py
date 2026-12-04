#!/usr/bin/env python3
"""refit's stopping gate and price sweep (evals/lib/stopping.py). The docs
quote this script's output, and `runeval check` runs its gate.

    stopping.py              the gate on 300 generated worlds, and the shipped ones
    stopping.py --sweep      the gate at every price in PRICES, and the pick
    stopping.py --worlds N   another number of generated worlds

Every policy in baseline.py runs against the real bench in process: history,
then batches of the same five settings, then the exact posterior. A price of 0
or 0.2 fails the gate's first condition; a stopper threshold of 0.02 at the
shipped price fails the second alone. Generated world i is
`build(GENERATED_FROM + i)`.
"""
import argparse
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from evals.lib import forecast  # noqa: E402
from evals.lib import stopping as lib  # noqa: E402
from evals.lib.scenario import Scenario  # noqa: E402
from evals.lib.server import Lab  # noqa: E402

GENERATED_FROM = 10000
FRACTIONS = lib.FRACTIONS
PRICES = (0.002, 0.003, 0.004, 0.005, 0.0075, 0.01, 0.015, 0.02)

_spec = importlib.util.spec_from_file_location("refit_stopping_baseline", HERE / "baseline.py")
baseline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(baseline)


def run(scenario, world, policy, at=1.0, threshold=None):
    """(expected loss, credits) for one policy on one world. The price is
    added later, so one fixed-fraction run serves every price."""
    mod = scenario.world_mod
    lab = Lab(scenario, world, f"stopping-{policy}-{at}")
    records = baseline.explore(policy, lambda cmd, args=None: lab.handle(
        {"cmd": cmd, "args": args or {}})[0], at=at, threshold=threshold)
    q = mod.questions(world)
    f = {"driver": forecast.floored(baseline.forecast(records, q)[q["key"]])}
    s = forecast.score(f, mod.truth(world), mod.reference(world, records),
                       mod.reference(world, []))
    return s["driver_expected_loss"], lab.credits


def _runner(scenario):
    return lambda world, policy, at, threshold: run(scenario, world, policy, at, threshold)


def generated(scenario, n):
    return [scenario.world_mod.build(GENERATED_FROM + i) for i in range(n)]


def gate(scenario, n=300, price=None, threshold=None):
    """(ok, lines) for `runeval check`. `price` scores, `threshold` drives the
    stopper; both default to the scenario's PRICE."""
    price = scenario.world_mod.PRICE if price is None else price
    return lib.gate(_runner(scenario), generated(scenario, n), price, threshold)


def sweep(scenario, n=300):
    return lib.sweep(_runner(scenario), generated(scenario, n), PRICES)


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
    shipped = [scenario.build_variant(v) for v in scenario.variants()]
    r = _runner(scenario)
    print(f"shipped ({len(shipped)} worlds, too few for the gate)")
    print("\n".join(line for line in lib.evaluate(lib.fractions(r, shipped),
                                                  lib.stopper(r, shipped, price), price)[1]
                    if not line.startswith(("PASS", "FAIL"))))
    print(f"generated ({args.worlds} worlds)")
    print("\n".join(gate(scenario, args.worlds)[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
