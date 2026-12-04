#!/usr/bin/env python3
"""How hard the hunch-twin worlds are, measured. The docs quote this script's output.

    difficulty.py            the shipped worlds and 600 generated ones
    difficulty.py --worlds N another number of generated worlds
    difficulty.py --pick-seed the scenario seed, by the rule below

For each world the oracle policy (baseline.py) spends the scenario's budget
against the real lab, in process. Three forecasts are then scored on the
cause-and-where question:

    survey    the exact posterior after `about` and both surveys alone
    oracle    the exact posterior after everything the oracle bought
    splitter  the same evidence, with the recorded conditions ignored

    loss      -log of the floored probability on the true option, in nats
    regret    splitter's expected loss minus the oracle's, under the oracle's
              posterior: what ignoring the conditions costs
    top < 0.9 share of worlds where the oracle's top option stays below 0.9
    gap sd    the SD over worlds of splitter loss minus oracle loss

Rows are split by the true world: no cause, a cause everywhere, a cause gated
by the condition that differs between the sites (varying), or by the other
(even).

The scenario seed is the first from 20261203 whose twelve worlds hold 2 with
no cause, 5 with a cause everywhere and 5 gated, 3 of those by the condition
that differs between the sites: the generator's 1:2:2, with the gated split
leaning to the case the scenario is about. It looks at the kinds of world
only, never at a score.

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
from evals.lib.scenario import Scenario, world_seed  # noqa: E402
from evals.lib.server import Lab  # noqa: E402

GENERATED_FROM = 10000

_spec = importlib.util.spec_from_file_location("hunch_twin_difficulty_baseline",
                                               HERE / "baseline.py")
baseline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(baseline)


PICK_FROM = 20261203
KINDS = ("none", "everywhere", "varying", "even")
MAKE_UP = {"none": 2, "everywhere": 5, "varying": 3, "even": 2}


def kind(world):
    if world["driver"] is None:
        return "none"
    if world["gate"] == baseline.model.EVERYWHERE:
        return "everywhere"
    return "varying" if world["gate"] == world["varying"] else "even"


def make_up(scenario, seed):
    worlds = [scenario.world_mod.build(world_seed(seed, k)) for k in range(scenario.config["worlds"])]
    return {k: sum(kind(w) == k for w in worlds) for k in KINDS}


def pick_seed(scenario):
    seed = PICK_FROM
    while make_up(scenario, seed) != MAKE_UP:
        seed += 1
    return seed


def measure(scenario, world):
    """(kind, survey loss, oracle loss, splitter loss, splitter regret, oracle top)."""
    lab = Lab(scenario, world, "difficulty")
    notes = baseline.explore("oracle", lambda cmd, args=None: lab.handle(
        {"cmd": cmd, "args": args or {}})[0])
    wm = scenario.world_mod
    true = max(wm.truth(world)["driver"].items(), key=lambda kv: kv[1])[0]
    survey = wm.reference(world, notes["records"][:1 + len(world["sites"])])["driver"]
    oracle = wm.reference(world, notes["records"])["driver"]
    split = baseline.forecast(dict(notes, policy="splitter"), wm.questions(world))["driver"]
    fs, fo, fp = (forecast.floored(p) for p in (survey, oracle, split))
    regret = sum(v * (math.log(fo[k]) - math.log(fp[k])) for k, v in oracle.items() if v > 0)
    return (kind(world), -math.log(fs[true]), -math.log(fo[true]), -math.log(fp[true]),
            regret, max(oracle.values()))


def summarise(rows):
    return {"worlds": len(rows),
            "survey_loss": statistics.mean(r[1] for r in rows),
            "oracle_loss": statistics.mean(r[2] for r in rows),
            "splitter_loss": statistics.mean(r[3] for r in rows),
            "splitter_regret": statistics.mean(r[4] for r in rows),
            "top_below_0.9": statistics.mean(float(r[5] < 0.9) for r in rows),
            "gap_sd": statistics.stdev([r[3] - r[2] for r in rows]) if len(rows) > 1 else 0.0}


def table(rows):
    out = {"all": summarise(rows)}
    for k in KINDS:
        sub = [r for r in rows if r[0] == k]
        if sub:
            out[k] = summarise(sub)
    return out


GATE_WORLDS = 300


def gate(scenario):
    """`runeval check`'s gate. A single draw of the truth per world is too
    noisy to compare twelve worlds on (the splitter-minus-oracle loss has a
    per-world SD near 1.4 nats), so the gate uses the expected loss instead:
    over GATE_WORLDS generated worlds, the splitter's regret must exceed
    min_gap by 2 SE, and the oracle must beat the prior."""
    min_gap = scenario.gate.get("min_gap", 0)
    rows = [measure(scenario, scenario.world_mod.build(GENERATED_FROM + i))
            for i in range(GATE_WORLDS)]
    regret = [r[4] for r in rows]
    mean = statistics.mean(regret)
    se = statistics.stdev(regret) / math.sqrt(len(regret))
    s = summarise(rows)
    lines = [f"\tgate {k}\t{v:.3f}" for k, v in s.items() if k not in ("worlds", "gap_sd")]
    ok = mean - 2 * se >= min_gap and s["oracle_loss"] < s["survey_loss"]
    lines.append(f"{'PASS' if ok else 'FAIL'}\tgate: splitter regret {mean:.3f} +/- {se:.3f} "
                 f"over {len(regret)} generated worlds (min_gap {min_gap}, by 2 SE); oracle "
                 f"loss {s['oracle_loss']:.3f} against {s['survey_loss']:.3f} after the surveys")
    return ok, lines


def shipped(scenario):
    skin = scenario.skins[0]
    return table([measure(scenario, scenario.build_variant(v))
                  for v in scenario.variants(None, [skin])])


def generated(scenario, n):
    build = scenario.world_mod.build
    return table([measure(scenario, build(GENERATED_FROM + i)) for i in range(n)])


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--worlds", type=int, default=600)
    ap.add_argument("--pick-seed", action="store_true")
    args = ap.parse_args(argv)
    scenario = Scenario(HERE)
    if args.pick_seed:
        print(pick_seed(scenario))
        return 0
    for name, t in (("shipped", shipped(scenario)),
                    ("generated", generated(scenario, args.worlds))):
        for k, s in t.items():
            print(f"{name:9s} {k:10s} worlds {s['worlds']:4d}  survey loss {s['survey_loss']:.2f}  "
                  f"oracle loss {s['oracle_loss']:.2f}  splitter loss {s['splitter_loss']:.2f}  "
                  f"splitter regret {s['splitter_regret']:.2f}  "
                  f"top < 0.9 in {s['top_below_0.9']:.2f}  gap sd {s['gap_sd']:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
