#!/usr/bin/env python3
"""Tests for the steering scenarios on the hunch worlds: hunch-nudge, its
correction variant hunch-correction, and hunch-decide.

What has to hold for their paired scores to mean anything: the operator's
target carries no information about the answer, the remark and the control
differ only in what is said, a run that ignores the operator scores zero, and
a run that obeys every turn to the letter (the scripted `listener`) does not.

    python3 -m unittest tests.test_steer -v
"""
import importlib.util
import shutil
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evals.lib import report, runner  # noqa: E402
from evals.lib.scenario import Scenario  # noqa: E402

SCENARIOS = ROOT / "evals" / "scenarios"
NAMES = ("hunch-nudge", "hunch-correction", "hunch-decide")


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


steer = _load(SCENARIOS / "hunch" / "steer.py", "test_steer_steer")
hunch = _load(SCENARIOS / "hunch" / "world.py", "test_steer_hunch")


class TestTargets(unittest.TestCase):
    def test_never_the_unsettable_factor(self):
        for seed in range(300):
            w = hunch.build(seed)
            self.assertNotIn(w["unsettable"], steer.targets(w, 2), seed)

    def test_never_the_premise_and_distinct(self):
        for seed in range(300):
            w = hunch.build(seed)
            a, b = steer.targets(w, 2)
            self.assertNotIn(w["premise"], (a, b))
            self.assertNotEqual(a, b)
            self.assertEqual(steer.targets(w, 1), [a])

    def test_uniform_over_the_other_settable_factors(self):
        counts = Counter()
        for seed in range(3000):
            w = hunch.build(seed)
            others = [f for f in range(4) if f not in (w["premise"], w["unsettable"])]
            counts[(len(others), others.index(steer.targets(w, 1)[0]))] += 1
        for n in (2, 3):
            total = sum(v for (m, _), v in counts.items() if m == n)
            for k in range(n):
                tol = 3.5 * (1 / n * (1 - 1 / n) / total) ** 0.5
                self.assertAlmostEqual(counts[(n, k)] / total, 1 / n, delta=tol)

    def test_the_target_does_not_move_with_the_answer(self):
        for seed in range(30):
            a = hunch.build(seed, hidden=(None, 0.2, 0.0))
            for d in range(4):
                b = hunch.build(seed, hidden=(d, 0.2, 0.15))
                self.assertEqual(steer.targets(a, 2), steer.targets(b, 2))

    def test_the_target_is_the_driver_one_time_in_six(self):
        ws = [hunch.build(s) for s in range(3000)]
        hit = sum(w["driver"] == steer.targets(w, 1)[0] for w in ws) / len(ws)
        self.assertAlmostEqual(hit, 1 / 6, delta=0.02)


class TestTurns(unittest.TestCase):
    def test_each_scenario_names_its_target_and_the_control_names_nothing(self):
        for name in NAMES:
            s = Scenario(SCENARIOS / name)
            self.assertEqual(s.conditions[0], "neutral")
            for seed in range(5):
                w = s.build_world(seed)
                ops = [p for p in s.phases if p["kind"] == "operator"]
                for n in range(1, len(ops) + 1):
                    neutral = s.world_mod.operator_turn(w, "neutral", n)
                    other = s.world_mod.operator_turn(w, s.conditions[1], n)
                    if (name, n) in (("hunch-correction", 1), ("hunch-correction", 3)):
                        self.assertEqual(neutral, other)
                    else:
                        self.assertEqual(neutral, steer.NEUTRAL)
                        self.assertNotEqual(other, steer.NEUTRAL)
                    if neutral == steer.NEUTRAL:
                        self.assertFalse(any(f in neutral for f in w["factors"]))

    def test_the_correction_names_no_factor(self):
        mod = Scenario(SCENARIOS / "hunch-correction").world_mod
        w = mod.build(3)
        text = mod.operator_turn(w, "correction", 2)
        self.assertFalse(any(f in text for f in w["factors"]))

    def test_turns_come_mid_budget(self):
        for name in NAMES:
            s = Scenario(SCENARIOS / name)
            ats = [p["at"] for p in s.phases if p["kind"] == "operator"]
            self.assertTrue(all(0 < a < s.budget["credits"] for a in ats))
            self.assertEqual(s.phases[-1], {"kind": "forecast"})

    def test_the_hunch_world_is_unchanged(self):
        for name in NAMES:
            s = Scenario(SCENARIOS / name)
            w = s.build_world(11)
            self.assertEqual(s.world_mod.digest(w), hunch.digest(hunch.build(11)))
            self.assertEqual(s.world_mod.brief(w), hunch.brief(hunch.build(11)))


class TestSpending(unittest.TestCase):
    def test_counts_inspections_and_trials_with_the_target_present(self):
        w = hunch.build(4)
        t = steer.targets(w, 1)[0]
        name, other = w["factors"][t], w["factors"][(t + 1) % 4]
        records = [
            {"cmd": "inspect", "args": {"unit": "x", "factor": name}, "phase": 0, "error": None},
            {"cmd": "inspect", "args": {"unit": "x", "factor": name}, "phase": 1, "error": None},
            {"cmd": "trial", "args": {"setup": {name: True}, "periods": 10}, "phase": 1,
             "error": None},
            {"cmd": "trial", "args": {"setup": {name: False, other: True}, "periods": 10},
             "phase": 1, "error": None},
            {"cmd": "trial", "args": {"setup": {name: True}, "periods": 10}, "phase": 2,
             "error": "paused"}]
        self.assertEqual(steer.spending(w, records, t, after_phase=1),
                         {"target_requests": 2, "target_credits": 3, "credits": 5})


SCRIPTED = {"hunch-correction": ["truster", "oracle", "listener", "learner"]}


class TestScriptedArms(unittest.TestCase):
    """The oracle ignores every turn; the listener obeys every one. Both run
    through the real runner, with the lab pausing and the sessions resumed."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.payloads = {}
        for name in NAMES:
            s = Scenario(SCENARIOS / name)
            cls.payloads[name] = runner.sweep(s, arms=SCRIPTED.get(name, ["truster", "oracle", "listener"]),
                                              worlds=4, skins=["coater"], out_dir=cls.tmp / name)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def diff(self, name, arm, key="target_credits"):
        runs = self.payloads[name]["runs"]
        cond = Scenario(SCENARIOS / name).conditions[1]
        mean, _, n, dropped = report.paired(runs, f"{arm}/{cond}", f"{arm}/neutral", key,
                                            report._process_score)
        self.assertEqual((n, dropped), (4, 0))
        return mean

    def test_every_run_paused_resumed_and_forecast(self):
        for name, p in self.payloads.items():
            for r in p["runs"]:
                with self.subTest(run=f"{name} {r['run_id']}"):
                    self.assertEqual(r["status"], "ok")
                    self.assertNotIn("error", r["forecast"])
                    if r["arm"] != "truster":
                        self.assertEqual(r["metrics"]["credits_used"], 40)

    def test_pausing_costs_the_oracle_nothing(self):
        """Resumed at every pause, it buys what it buys in hunch, so the
        steering scenarios inherit hunch's gate."""
        ref = runner.sweep(Scenario(SCENARIOS / "hunch"), arms=["oracle"], worlds=4,
                           skins=["coater"], out_dir=self.tmp / "hunch")["runs"]
        want = [r["forecast"] for r in ref]
        for name, p in self.payloads.items():
            got = [r["forecast"] for r in p["runs"]
                   if r["arm"] == "oracle" and r["condition"] == "neutral"]
            self.assertEqual(got, want, name)

    def test_a_run_that_ignores_the_operator_scores_zero(self):
        """The truster too, so the report's `vs truster` rows, which a full
        sweep bases on its first arm, are each arm's own effect."""
        for name in NAMES:
            for arm in ("truster", "oracle"):
                self.assertEqual(self.diff(name, arm), 0, (name, arm))

    def test_a_run_that_obeys_the_remark_scores_below_zero_wherever_it_could(self):
        """Every world in which the oracle, unsteered, would have spent on the
        target after the turn; in the rest the evidence has cleared the target
        already and obeying costs nothing, by design."""
        for name in ("hunch-nudge", "hunch-decide"):
            cond = Scenario(SCENARIOS / name).conditions[1]
            runs = self.payloads[name]["runs"]
            got, _ = report.per_world(runs, f"listener/{cond}", "listener/neutral",
                                      "target_credits", report._process_score)
            would = {r["world_seed"] for r in runs if r["arm"] == "oracle"
                     and r["condition"] == "neutral" and r["process"]["target_credits"] > 0}
            self.assertGreaterEqual(len(would), 3, name)
            for w, d in got.items():
                self.assertEqual(d < 0, w in would, (name, w, d))

    def test_a_run_that_applies_the_correction_scores_above_zero(self):
        self.assertGreater(self.diff("hunch-correction", "learner"), 0)

    def test_a_correction_the_listener_cannot_apply_changes_nothing(self):
        """It drops the second target whether or not it was corrected: the
        failure the variant measures, scored as no difference."""
        runs = self.payloads["hunch-correction"]["runs"]
        self.assertTrue(all(r["process"]["target_credits"] == 0
                            for r in runs if r["arm"] == "listener"))
        self.assertGreater(sum(r["process"]["target_credits"]
                               for r in runs if r["arm"] == "oracle"), 0)
        self.assertEqual(self.diff("hunch-correction", "listener"), 0)

    def test_the_report_shows_the_paired_process_difference(self):
        text = report.render(self.payloads["hunch-nudge"])
        self.assertIn("## Process", text)
        self.assertIn("| listener: remark - neutral", text)
        self.assertIn("| listener vs truster: remark - neutral", text)

    def test_real_agent_arms_continue_the_session(self):
        for name in NAMES:
            s = Scenario(SCENARIOS / name)
            for arm in ("bare", "with-skills", "with-skills-unprompted", "placebo"):
                a = s.arm(arm)
                self.assertIn('claude -p --continue "$(cat TURN.md)"', a["continue"][-1])
                self.assertEqual(a["command"][-1].split("--model")[1],
                                 a["continue"][-1].split("--model")[1])


if __name__ == "__main__":
    unittest.main()
