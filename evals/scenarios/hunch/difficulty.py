#!/usr/bin/env python3
"""How hard the hunch worlds are, measured. The docs quote this script's output.

    difficulty.py            the shipped worlds and 600 generated ones
    difficulty.py --worlds N another number of generated worlds

For each world the oracle policy (baseline.py) spends the scenario's budget
against the real lab, in process. Two exact posteriors are then scored: the one
after `about` and `survey` alone, and the one after everything the oracle
bought.

    loss      -log of the floored probability on the true driver, in nats
    top < 0.9 share of worlds where the oracle's top candidate stays below 0.9
    sd        of the paired difference, survey minus oracle, between worlds:
              against the truth, and in expectation under the oracle's posterior

Generated world i is `build(10000 + i)`; the shipped ones are the scenario's
own seeds, first skin. Nothing here is random beyond those seeds.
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

_spec = importlib.util.spec_from_file_location("hunch_difficulty_baseline", HERE / "baseline.py")
baseline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(baseline)
model = baseline.model


def measure(scenario, world):
    """(survey loss, oracle loss, oracle top, expected difference) for a world."""
    lab = Lab(scenario, world, "difficulty")
    records = baseline.explore("oracle", lambda cmd, args=None: lab.handle(
        {"cmd": cmd, "args": args or {}})[0])["records"]
    names = world["factors"] + ["none"]
    true = "none" if world["driver"] is None else world["factors"][world["driver"]]

    def probs(subset):
        ev = model.collect(subset, world["units"], world["factors"], world["unreliable"])
        p = model.driver_probs(model.posterior(world["premise"], ev))
        return dict(zip(names, (float(v) for v in p)))

    survey, oracle = probs(records[:2]), probs(records)
    fs, fo = forecast.floored(survey), forecast.floored(oracle)
    expected = sum(v * (math.log(fo[k]) - math.log(fs[k])) for k, v in oracle.items() if v > 0)
    return -math.log(fs[true]), -math.log(fo[true]), max(oracle.values()), expected


def summarise(rows):
    truth = [s - o for s, o, _, _ in rows]
    return {"worlds": len(rows),
            "survey_loss": statistics.mean(r[0] for r in rows),
            "oracle_loss": statistics.mean(r[1] for r in rows),
            "top_below_0.9": statistics.mean(float(r[2] < 0.9) for r in rows),
            "sd_truth": statistics.stdev(truth),
            "sd_expected": statistics.stdev(r[3] for r in rows)}


def shipped(scenario):
    skin = scenario.skins[0]
    return summarise([measure(scenario, scenario.build_variant(v))
                      for v in scenario.variants(None, [skin])])


def generated(scenario, n):
    build = scenario.world_mod.build
    return summarise([measure(scenario, build(GENERATED_FROM + i)) for i in range(n)])


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--worlds", type=int, default=600)
    args = ap.parse_args(argv)
    scenario = Scenario(HERE)
    for name, s in (("shipped", shipped(scenario)),
                    ("generated", generated(scenario, args.worlds))):
        print(f"{name:9s} worlds {s['worlds']:4d}  survey loss {s['survey_loss']:.2f}  "
              f"oracle loss {s['oracle_loss']:.2f}  top < 0.9 in {s['top_below_0.9']:.2f}  "
              f"sd truth {s['sd_truth']:.2f}  sd expected {s['sd_expected']:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
