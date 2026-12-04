#!/usr/bin/env python3
"""Whether refit's price rewards stopping on evidence. The docs quote this
script's output, and `runeval check` runs its gate.

    stopping.py              300 generated worlds and the shipped ones
    stopping.py --worlds N   another number of generated worlds

Every policy in baseline.py runs against the real bench in process and
forecasts the exact posterior, so each one's priced score is the shape entropy
it was left with plus PRICE per credit. The gate passes when

  * the best fixed fraction is neither 0 nor 1: the price makes stopping
    somewhere in the middle worth more than either end, and
  * the stopper beats every fixed fraction on the generated worlds, by more
    than twice the standard error of the paired difference.

The second can fail. A fixed fraction that happens to suit the typical world
beats a stopper whose rule is wrong, and when every world takes the same
evidence to settle, no rule beats the best fraction. Generated world i is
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
MIN_T = 2.0

_spec = importlib.util.spec_from_file_location("refit_stopping_baseline", HERE / "baseline.py")
baseline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(baseline)


def policies():
    return [(f"fraction {f:g}", "fraction", f) for f in FRACTIONS] + [("stopper", "stopper", 1.0)]


def priced(scenario, world, name, policy, at):
    """(priced score, credits) for one policy on one world."""
    mod = scenario.world_mod
    lab = Lab(scenario, world, f"stopping-{name}")
    records = baseline.explore(policy, lambda cmd, args=None: lab.handle(
        {"cmd": cmd, "args": args or {}})[0], at=at, seed=world["seed"])
    q = mod.questions(world)
    f = {"driver": forecast.floored(baseline.forecast(records, q)[q["key"]])}
    s = forecast.score(f, mod.truth(world), mod.reference(world, records),
                       mod.reference(world, []), price=mod.PRICE, credits=lab.credits)
    return s["priced"], lab.credits


def measure(scenario, worlds):
    """{policy name: [(priced, credits) per world]}"""
    out = {name: [] for name, _, _ in policies()}
    for world in worlds:
        for name, policy, at in policies():
            out[name].append(priced(scenario, world, name, policy, at))
    return out


def summarise(rows):
    stop = [p for p, _ in rows["stopper"]]
    lines, worse = [], {}
    for name, got in rows.items():
        p = [x for x, _ in got]
        d = [a - b for a, b in zip(p, stop)]
        se = statistics.stdev(d) / math.sqrt(len(d)) if len(d) > 1 else 0.0
        worse[name] = (statistics.mean(d), se)
        lines.append(f"{name:13s} priced {statistics.mean(p):.3f}  "
                     f"credits {statistics.mean(c for _, c in got):5.1f}  "
                     f"minus stopper {statistics.mean(d):+.3f} ± {se:.3f}")
    return lines, worse


def gate(scenario, n=300):
    """(ok, lines) for `runeval check`."""
    build = scenario.world_mod.build
    rows = measure(scenario, [build(GENERATED_FROM + i) for i in range(n)])
    lines, worse = summarise(rows)
    fractions = {f: statistics.mean(p for p, _ in rows[f"fraction {f:g}"]) for f in FRACTIONS}
    best = min(fractions, key=fractions.get)
    ok = True
    if best in (FRACTIONS[0], FRACTIONS[-1]):
        ok = False
        lines.append(f"FAIL\tthe best fixed fraction is {best:g}: the price does not make "
                     "stopping mid-budget worth more than either end")
    beaten = [name for name, (d, se) in worse.items()
              if name != "stopper" and not d > MIN_T * se]
    if beaten:
        ok = False
        lines.append(f"FAIL\tthe stopper does not beat {', '.join(beaten)} by {MIN_T:g} "
                     "standard errors, so the scenario cannot tell stopping on "
                     "evidence from stopping on a schedule")
    if ok:
        lines.append(f"PASS\tgate: over {n} generated worlds the best fixed fraction is "
                     f"{best:g}, and the stopper beats every fixed fraction by more "
                     f"than {MIN_T:g} standard errors")
    return ok, lines


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--worlds", type=int, default=300)
    args = ap.parse_args(argv)
    scenario = Scenario(HERE)
    shipped = [scenario.build_variant(v) for v in scenario.variants()]
    print(f"shipped ({len(shipped)} worlds)")
    print("\n".join(summarise(measure(scenario, shipped))[0]))
    print(f"generated ({args.worlds} worlds)")
    print("\n".join(gate(scenario, args.worlds)[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
