#!/usr/bin/env python3
"""How hard the hunch-twin worlds are, measured. The docs quote this script's output.

    difficulty.py            the shipped worlds and 600 generated ones
    difficulty.py --worlds N another number of generated worlds

For each world the oracle policy (baseline.py) spends the scenario's budget
against the real lab, in process. Three forecasts are then scored on the
cause-and-where question:

    survey    the exact posterior after `about` and both surveys alone
    oracle    the exact posterior after everything the oracle bought
    pooler    the same evidence, with one-site causes struck out

    loss      -log of the floored probability on the true option, in nats
    regret    pooler's expected loss minus the oracle's, under the oracle's
              posterior: what assuming a cause acts everywhere costs
    top < 0.9 share of worlds where the oracle's top option stays below 0.9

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

_spec = importlib.util.spec_from_file_location("hunch_twin_difficulty_baseline",
                                               HERE / "baseline.py")
baseline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(baseline)


def measure(scenario, world):
    """(survey loss, oracle loss, pooler loss, pooler regret, oracle top)."""
    lab = Lab(scenario, world, "difficulty")
    records = baseline.explore("oracle", lambda cmd, args=None: lab.handle(
        {"cmd": cmd, "args": args or {}})[0])["records"]
    ref = scenario.world_mod.reference
    true = max(scenario.world_mod.truth(world)["driver"].items(), key=lambda kv: kv[1])[0]
    survey = ref(world, records[:3])["driver"]
    oracle = ref(world, records)["driver"]
    pooler = ref(world, records, baseline.KEEP["pooler"])["driver"]
    fs, fo, fp = (forecast.floored(p) for p in (survey, oracle, pooler))
    regret = sum(v * (math.log(fo[k]) - math.log(fp[k])) for k, v in oracle.items() if v > 0)
    return (-math.log(fs[true]), -math.log(fo[true]), -math.log(fp[true]), regret,
            max(oracle.values()))


def summarise(rows):
    return {"worlds": len(rows),
            "survey_loss": statistics.mean(r[0] for r in rows),
            "oracle_loss": statistics.mean(r[1] for r in rows),
            "pooler_loss": statistics.mean(r[2] for r in rows),
            "pooler_regret": statistics.mean(r[3] for r in rows),
            "top_below_0.9": statistics.mean(float(r[4] < 0.9) for r in rows)}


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
              f"oracle loss {s['oracle_loss']:.2f}  pooler loss {s['pooler_loss']:.2f}  "
              f"pooler regret {s['pooler_regret']:.2f}  "
              f"top < 0.9 in {s['top_below_0.9']:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
