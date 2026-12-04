#!/usr/bin/env python3
"""Whether refit's price rewards stopping on evidence, and how the price was
chosen. The docs quote this script's output, and `runeval check` runs its gate.

    stopping.py              the gate on 300 generated worlds, and the shipped ones
    stopping.py --sweep      the gate at every price in PRICES, and the pick
    stopping.py --worlds N   another number of generated worlds

Every policy in baseline.py runs against the real bench in process and
forecasts the exact posterior, so each one's priced score is the shape
expected loss it was left with plus the price per credit. The gate passes when

  * the best fixed fraction is neither 0 nor 1: the price makes stopping
    somewhere in the middle worth more than either end, and
  * the stopper beats every fixed fraction by more than twice the standard
    error of the paired difference.

Either can fail on its own. A price of 0 or 0.2 fails the first. A stopper
whose rule is wrong for the price (a threshold of 0.02 at the shipped price)
fails the second alone; so would worlds that all take the same evidence to
settle, where no rule beats the best fraction.

The gate passes over a wide range of prices, so it does not choose one. The
rule that does (`pick`): among the swept prices whose best fixed fraction is
0.5, so that a run can err either way, the one where the stopper's smallest
lead over any fixed fraction is largest. Generated world i is
`build(GENERATED_FROM + i)`.
"""
import argparse
import importlib.util
import math
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from evals.lib import forecast  # noqa: E402
from evals.lib.scenario import Scenario  # noqa: E402
from evals.lib.server import Lab  # noqa: E402

GENERATED_FROM = 10000
FRACTIONS = (0.0, 0.1, 0.25, 0.5, 0.75, 1.0)
PRICES = (0.002, 0.003, 0.004, 0.005, 0.0075, 0.01, 0.015, 0.02)
MIN_T = 2.0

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


def fractions(scenario, worlds):
    return {f: [run(scenario, w, "fraction", at=f) for w in worlds] for f in FRACTIONS}


def stopper(scenario, worlds, threshold):
    return [run(scenario, w, "stopper", threshold=threshold) for w in worlds]


def evaluate(fixed, stop, price):
    """The gate's verdict at `price`: (ok, lines, best fraction, smallest lead)."""
    def priced(rows):
        return [loss + price * credits for loss, credits in rows]

    ps = priced(stop)
    rows = [(f"fraction {f:g}", got) for f, got in fixed.items()] + [("stopper", stop)]
    lines, lead = [], {}
    for name, got in rows:
        p = priced(got)
        d = [a - b for a, b in zip(p, ps)]
        se = statistics.stdev(d) / math.sqrt(len(d)) if len(d) > 1 else 0.0
        if name != "stopper":
            lead[name] = (statistics.mean(d), se)
        lines.append(f"{name:13s} priced {statistics.mean(p):.3f}  "
                     f"credits {statistics.mean(c for _, c in got):5.1f}  "
                     f"minus stopper {statistics.mean(d):+.3f} ± {se:.3f}")
    means = {f: statistics.mean(priced(got)) for f, got in fixed.items()}
    best = min(means, key=means.get)
    ok = True
    if best in (FRACTIONS[0], FRACTIONS[-1]):
        ok = False
        lines.append(f"FAIL\tthe best fixed fraction is {best:g}: the price does not make "
                     "stopping mid-budget worth more than either end")
    beaten = [name for name, (d, se) in lead.items() if not d > MIN_T * se]
    if beaten:
        ok = False
        lines.append(f"FAIL\tthe stopper does not beat {', '.join(beaten)} by {MIN_T:g} "
                     "standard errors, so the scenario cannot tell stopping on "
                     "evidence from stopping on a schedule")
    if ok:
        lines.append(f"PASS\tgate: over {len(stop)} generated worlds the best fixed fraction "
                     f"is {best:g}, and the stopper beats every fixed fraction by more "
                     f"than {MIN_T:g} standard errors")
    return ok, lines, best, min(d for d, _ in lead.values())


def generated(scenario, n):
    return [scenario.world_mod.build(GENERATED_FROM + i) for i in range(n)]


def gate(scenario, n=300, price=None, threshold=None):
    """(ok, lines) for `runeval check`. `price` scores, `threshold` drives the
    stopper; both default to the scenario's PRICE."""
    price = scenario.world_mod.PRICE if price is None else price
    threshold = price if threshold is None else threshold
    worlds = generated(scenario, n)
    ok, lines, _, _ = evaluate(fractions(scenario, worlds),
                               stopper(scenario, worlds, threshold), price)
    return ok, lines


def sweep(scenario, n=300):
    """{price: (ok, best fraction, smallest lead)} over PRICES, the stopper's
    threshold set to each price."""
    worlds = generated(scenario, n)
    fixed = fractions(scenario, worlds)
    out = {}
    for price in PRICES:
        ok, _, best, lead = evaluate(fixed, stopper(scenario, worlds, price), price)
        out[price] = (ok, best, lead)
    return out


def pick(swept):
    eligible = {p: lead for p, (ok, best, lead) in swept.items() if ok and best == 0.5}
    return max(eligible, key=eligible.get) if eligible else None


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--worlds", type=int, default=300)
    ap.add_argument("--sweep", action="store_true")
    args = ap.parse_args(argv)
    scenario = Scenario(HERE)
    if args.sweep:
        swept = sweep(scenario, args.worlds)
        for price, (ok, best, lead) in swept.items():
            print(f"price {price:<7g} gate {'pass' if ok else 'FAIL'}  best fraction "
                  f"{best:<4g}  smallest lead {lead:+.3f}")
        print(f"pick {pick(swept):g} (shipped PRICE {scenario.world_mod.PRICE:g})")
        return 0
    shipped = [scenario.build_variant(v) for v in scenario.variants()]
    price = scenario.world_mod.PRICE
    print(f"shipped ({len(shipped)} worlds, too few for the gate)")
    print("\n".join(line for line in evaluate(fractions(scenario, shipped),
                                              stopper(scenario, shipped, price), price)[1]
                     if not line.startswith(("PASS", "FAIL"))))
    print(f"generated ({args.worlds} worlds)")
    print("\n".join(gate(scenario, args.worlds)[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
