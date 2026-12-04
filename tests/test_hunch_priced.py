#!/usr/bin/env python3
"""Tests for hunch-priced: hunch's worlds with a price on evidence, its
stoppers, and its gate. No network, no tokens.

    python3 -m unittest tests.test_hunch_priced -v
"""
import importlib.util
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PRICED = ROOT / "evals" / "scenarios" / "hunch-priced"
HUNCH = ROOT / "evals" / "scenarios" / "hunch"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


world_mod = _load(PRICED / "world.py", "hp_test_world")
baseline = _load(PRICED / "baseline.py", "hp_test_baseline")
stopping = _load(PRICED / "stopping.py", "hp_test_stopping")
hunch_world = _load(HUNCH / "world.py", "hp_test_hunch_world")
model = baseline.model


def _scenario():
    from evals.lib.scenario import Scenario
    return Scenario(PRICED)


class TestValue(unittest.TestCase):
    def test_value_of_a_trial_by_enumeration(self):
        """The vectorised value against the posterior recomputed for every
        possible outcome by model.posterior itself."""
        w = hunch_world.build(10003)
        records = [{"cmd": "survey", "args": {},
                    "result": hunch_world.assays.survey({}, w)}]
        ev = model.collect(records, w["units"], w["factors"], w["unreliable"])
        post = model.posterior(w["premise"], ev)
        n = baseline.TRIAL_PERIODS

        def entropy(p):
            p = model.driver_probs(p)
            return -sum(v * math.log(v) for v in p if v > 0)

        for x in ((0, 0, 0, 0), (1, 0, 1, 0), (0, 1, 1, 1)):
            want = 0.0
            for k in range(n + 1):
                trial = {"x": list(x), "n": n, "k": k}
                pk = sum(p * math.comb(n, k) * model.rate(h, x) ** k
                         * (1 - model.rate(h, x)) ** (n - k)
                         for p, h in zip(post, model.hypotheses()))
                after = model.posterior(w["premise"], {**ev, "trials": [trial]})
                want += pk * entropy(after)
            with self.subTest(x=x):
                self.assertAlmostEqual(baseline.value_of(post, x), entropy(post) - want,
                                       places=9)


class TestWorld(unittest.TestCase):
    def test_everything_but_the_brief_is_hunchs(self):
        for seed in (1, 2, 3):
            for skin in hunch_world.SKINS:
                a, b = world_mod.build(seed, skin), hunch_world.build(seed, skin)
                self.assertEqual(world_mod.digest(a), hunch_world.digest(b))
                self.assertEqual(world_mod.questions(a), hunch_world.questions(b))
                self.assertEqual(world_mod.reference(a, []), hunch_world.reference(b, []))

    def test_the_brief_adds_the_price_and_nothing_else(self):
        for skin in hunch_world.SKINS:
            w = world_mod.build(4, skin)
            got, base = world_mod.brief(w), hunch_world.brief(w)
            added = world_mod.PRICED.substitute(price=f"{world_mod.PRICE:g}").lstrip("\n")
            self.assertEqual(got.replace(added + "\n", "", 1), base)
            self.assertLess(got.index("Every credit you spend adds 0.015"),
                            got.index("The simulator's source code"))

    def test_the_price_is_the_baselines_price(self):
        self.assertEqual(world_mod.PRICE, baseline.PRICE)
        self.assertEqual(stopping.baseline.PRICE, baseline.PRICE)


class TestStoppers(unittest.TestCase):
    """stopping.py reads every policy off one full-budget run. That is only
    right if each policy really is a prefix of it."""

    def test_every_policy_is_a_prefix_of_the_full_run(self):
        from evals.lib.server import Lab
        s = _scenario()
        budget = s.budget["credits"]
        for seed in (10000, 10001, 10002, 10005):
            w = s.world_mod.build(seed)
            points = stopping.trajectory(s, w)
            cases = [("fraction", f, None) for f in stopping.lib.FRACTIONS]
            cases += [("stopper", 1.0, t) for t in (0.005, 0.015, 0.05)]
            for policy, at, threshold in cases:
                lab = Lab(s, w, "prefix")
                notes = baseline.explore(policy, lambda cmd, args=None: lab.handle(
                    {"cmd": cmd, "args": args or {}})[0], at=at, threshold=threshold)
                ev = model.collect(notes["records"], w["units"], w["factors"], w["unreliable"])
                loss = stopping._expected_loss(model.posterior(w["premise"], ev))
                with self.subTest(seed=seed, policy=policy, at=at, threshold=threshold):
                    got = stopping.from_trajectory(points, budget, policy, at, threshold)
                    self.assertEqual(got[1], lab.credits)
                    self.assertAlmostEqual(got[0], loss, places=12)

    def test_fractions_spend_what_they_say(self):
        s = _scenario()
        points = stopping.trajectory(s, s.world_mod.build(10000))
        for at, want in ((0, 2), (0.1, 4), (0.25, 10), (0.5, 20), (1, 40)):
            self.assertEqual(stopping.from_trajectory(points, 40, "fraction", at)[1], want)


class TestGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenario = _scenario()
        cls.ok, cls.lines = stopping.gate(cls.scenario)

    def test_the_gate_passes(self):
        self.assertTrue(self.ok, "\n".join(self.lines))

    def test_the_first_condition_fails_at_the_ends(self):
        for price, end in ((0.2, "0"), (0.0, "1")):
            ok, lines = stopping.gate(self.scenario, n=60, price=price)
            self.assertFalse(ok)
            self.assertIn(f"FAIL\tthe best fixed fraction is {end}:", "\n".join(lines))

    def test_the_second_condition_fails_on_its_own(self):
        """A stopper that quits once a trial is worth less than 0.05 a credit,
        scored at the shipped price: the best fraction stays mid-budget, and
        only the second condition fails."""
        ok, lines = stopping.gate(self.scenario, threshold=0.05)
        text = "\n".join(lines)
        self.assertFalse(ok)
        self.assertNotIn("the best fixed fraction is", text)
        beaten = next(l for l in lines if l.startswith("FAIL\tthe stopper does not beat"))
        for name in ("fraction 0.25", "fraction 0.5,", "fraction 0.75"):
            self.assertIn(name, beaten)

    def test_the_shipped_price_is_the_one_the_rule_picks(self):
        swept = stopping.sweep(self.scenario)
        self.assertTrue(all(ok for ok, _, _ in swept.values()))
        self.assertEqual(stopping.pick(swept), world_mod.PRICE)

    def test_the_numbers_the_docs_quote(self):
        """evals/README.md quotes these. If the model, the price, the stopper
        or the generator moves them, the doc has to move too."""
        doc = " ".join((ROOT / "evals" / "README.md").read_text().split())
        self.assertTrue(any(l.startswith("stopper       priced 0.933  credits  13.7")
                            for l in self.lines), self.lines)
        self.assertTrue(any(l.startswith("fraction 0.5  priced 1.019  credits  20.0  "
                                         "minus stopper +0.085 ± 0.016") for l in self.lines))
        self.assertTrue(any(l.startswith("fraction 1    priced 1.184") for l in self.lines))
        for quote in ("the stopper scores 0.933 and spends 13.7 credits",
                      "half the budget scores 1.019",
                      "spending all 40 scores 1.184",
                      "hunch-priced at 0.015"):
            self.assertIn(quote, doc)


class TestThroughTheHarness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from evals.lib import runner
        cls.scenario = _scenario()
        cls.payload = runner.sweep(cls.scenario, arms=["spender", "early", "stopper"],
                                   worlds=2, skins=["coater"],
                                   out_dir=Path(tempfile.mkdtemp()) / "runs")
        cls.runs = {r["run_id"]: r for r in cls.payload["runs"]}

    def test_every_run_is_scored_priced_and_has_its_rates(self):
        self.assertEqual(len(self.runs), 6)
        for run_id, r in self.runs.items():
            with self.subTest(run=run_id):
                self.assertEqual(r["status"], "ok", r)
                f = r["forecast"]
                self.assertNotIn("error", f)
                self.assertIn("rate_expected_loss", f)
                self.assertAlmostEqual(f["priced"], f["driver_expected_loss"]
                                       + world_mod.PRICE * r["metrics"]["credits_used"])

    def test_the_runners_stopper_is_stopping_pys(self):
        """Same credits and the same priced score: the gate's expected loss
        and the runner's are computed by different code."""
        for v in self.scenario.variants(2, ["coater"]):
            points = stopping.trajectory(self.scenario, self.scenario.build_variant(v))
            loss, credits = stopping.from_trajectory(points, 40, "stopper")
            r = self.runs[f"stopper-{v['id']}-1"]
            self.assertEqual(r["metrics"]["credits_used"], credits)
            self.assertAlmostEqual(r["forecast"]["priced"], loss + world_mod.PRICE * credits,
                                   places=9)

    def test_check_runs_the_stopping_gate(self):
        r = subprocess.run([sys.executable, str(ROOT / "evals" / "runeval.py"), "check",
                            str(PRICED)], capture_output=True, text=True, cwd=str(ROOT))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS\tthe world is the same under every skin", r.stdout)
        self.assertIn("PASS\tgate: over 300 generated worlds", r.stdout)

    def test_real_agent_arms_ship_sandboxed_and_unprompted(self):
        from evals.lib import runner
        from evals.lib.scenario import ScenarioError
        for name in ("bare", "with-skills"):
            arm = self.scenario.arm(name)
            self.assertIn("sandbox.sh", arm["sandbox"][1])
            self.assertIn("--model claude-opus-5-5", arm["command"][-1])
            self.assertNotIn("use them", arm["command"][-1])
            with self.assertRaises(ScenarioError):
                runner.require_sandbox(self.scenario, {k: v for k, v in arm.items()
                                                       if k != "sandbox"})


if __name__ == "__main__":
    unittest.main()
