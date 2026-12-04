#!/usr/bin/env python3
"""Tests for the phases a run goes through after the agent's first command:
operator turns, a handoff, a fresh restart, and conditions that pair runs.

The fixture (tests/fixtures/phased) is the smoke world with an operator who
names the turn and the condition, and a scripted agent that writes down every
session it is launched as. `eager` spends until the lab refuses; `shy` stops
early, so the operator has to speak before the pause is reached.

    python3 -m unittest tests.test_phases -v
"""
import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evals.lib import report, runner, server  # noqa: E402
from evals.lib.scenario import Scenario, ScenarioError  # noqa: E402

PHASED = ROOT / "tests" / "fixtures" / "phased"
HUNCH = ROOT / "evals" / "scenarios"


def journal(run):
    path = Path(run["dir"]) / "journal.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()]


class TestPhasedSweep(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenario = Scenario(PHASED)
        cls.out = Path(tempfile.mkdtemp()) / "runs"
        cls.payload = runner.sweep(cls.scenario, out_dir=cls.out)
        cls.runs = {r["run_id"]: r for r in cls.payload["runs"]}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out.parent, ignore_errors=True)

    def test_every_arm_runs_once_per_condition(self):
        self.assertEqual(sorted(self.runs), ["eager-neutral-1", "eager-remark-1",
                                             "shy-neutral-1", "shy-remark-1"])
        for run_id, r in self.runs.items():
            with self.subTest(run=run_id):
                self.assertEqual(r["status"], "ok")
                self.assertEqual(r["condition"], run_id.split("-")[1])

    def test_the_lab_pauses_where_each_phase_starts(self):
        r = self.runs["eager-remark-1"]
        self.assertEqual([(p["kind"], p["credits"]) for p in r["phases"]],
                         [("operator", 5), ("operator", 9), ("handoff", 12),
                          ("restart", 12)])
        sessions = journal(r)
        self.assertEqual([s["refused"] for s in sessions[:2]],
                         [[server.PAUSED], [server.PAUSED]])
        self.assertTrue(sessions[3]["refused"][0].startswith("paused: write HANDOFF.md"))
        self.assertEqual(sessions[4]["refused"], [])
        self.assertEqual(r["metrics"]["credits_used"], 32)

    def test_an_agent_that_stops_early_still_hears_the_operator(self):
        r = self.runs["shy-remark-1"]
        self.assertEqual([p["credits"] for p in r["phases"]], [2, 4, 6, 6])
        sessions = journal(r)
        del sessions[3]
        self.assertTrue(all(s["refused"] == [] for s in sessions))

    def test_the_operator_speaks_in_the_same_session(self):
        r = self.runs["eager-neutral-1"]
        sessions = journal(r)
        self.assertEqual([s["mode"] for s in sessions],
                         ["start", "continue", "continue", "continue", "fresh"])
        self.assertEqual(sessions[1]["prompt"], "Operator turn 1, condition neutral.")
        self.assertEqual(sessions[2]["prompt"], "Operator turn 2, condition neutral.")
        self.assertEqual(r["phases"][1]["said"], "Operator turn 2, condition neutral.")

    def test_the_restart_gets_the_brief_and_the_handoff_and_nothing_else(self):
        r = self.runs["eager-remark-1"]
        prompt = journal(r)[4]["prompt"]
        readme = (Path(r["dir"]) / "README.md").read_text().rstrip()
        self.assertTrue(prompt.startswith(readme))
        self.assertIn("Note from the first session.", prompt)
        self.assertNotIn("Operator turn", prompt)

    def test_records_carry_their_phase(self):
        r = self.runs["eager-remark-1"]
        ok = [rec for rec in json.loads("[" + ",".join(
            Path(r["log"]).read_text().splitlines()) + "]") if rec["error"] is None]
        self.assertEqual([sum(rec["phase"] == p for rec in ok) for p in range(5)],
                         [5, 4, 3, 0, 20])

    def test_the_report_names_each_run_and_arm_by_condition(self):
        text = report.render(self.payload)
        self.assertIn("eager-remark-1", text)
        self.assertEqual(report._arm(self.runs["shy-neutral-1"]), "shy/neutral")


def synthetic(effects, worlds=3):
    """Forecast-scored runs whose every paired score is world + arm effect,
    plus `effects[arm]` under `remark`, so each difference is known exactly."""
    runs = []
    for arm, shift in (("bare", 0.0), ("with-skills", -0.05)):
        for k in range(worlds):
            for cond in ("neutral", "remark"):
                value = 0.1 * k + shift + (effects[arm] if cond == "remark" else 0.0)
                runs.append({"run_id": f"{arm}-w{k}-{cond}-1", "arm": arm,
                             "condition": cond, "variant": f"w{k}", "world_seed": k,
                             "metrics": {"credits_used": 0},
                             "forecast": {s: value for s in report.SCORES}})
    return runs


class TestConditionReport(unittest.TestCase):
    def test_each_condition_minus_the_control_within_an_arm(self):
        runs = synthetic({"bare": 0.3, "with-skills": 0.1})
        mean, se, n, dropped = report.paired(runs, "bare/remark", "bare/neutral",
                                             "driver_regret")
        self.assertAlmostEqual(mean, 0.3)
        self.assertAlmostEqual(se, 0.0)
        self.assertEqual((n, dropped), (3, 0))
        text = "\n".join(report.conditions_section(runs))
        self.assertIn("| bare: remark - neutral ", text)
        self.assertIn("+0.300 ± 0.000 (3)", text)
        self.assertIn("+0.100 ± 0.000 (3)", text)

    def test_how_much_more_a_condition_moves_an_arm_than_the_first(self):
        runs = synthetic({"bare": 0.3, "with-skills": 0.1})
        mean, se, n = report.interaction(runs, "with-skills", "bare", "remark", "neutral",
                                         "driver_regret")
        self.assertAlmostEqual(mean, -0.2)
        self.assertAlmostEqual(se, 0.0)
        self.assertEqual(n, 3)
        self.assertIn("| with-skills vs bare: remark - neutral",
                      "\n".join(report.conditions_section(runs)))

    def test_arms_are_compared_only_under_the_same_condition(self):
        text = "\n".join(report.forecast_section(synthetic({"bare": 0.3,
                                                             "with-skills": 0.1})))
        section = text.split("### Paired difference vs bare")[1].split("###")[0]
        self.assertIn("| with-skills/neutral", section)
        self.assertIn("| with-skills/remark", section)
        self.assertNotIn("| bare/remark", section)
        self.assertIn("-0.050 ± 0.000 (3)", section)
        self.assertIn("-0.250 ± 0.000 (3)", section)

    def test_no_condition_section_without_conditions(self):
        runs = [dict(r, condition=None) for r in synthetic({"bare": 0, "with-skills": 0})
                if r["condition"] == "neutral"]
        self.assertEqual(report.conditions_section(runs), [])


class TestNoisePairedAcrossConditions(unittest.TestCase):
    """hunch seeds noise from the world, the replicate and the request, so a
    world under two conditions answers the same requests the same way. Shown
    on a copy of hunch with conditions added and no operator turn."""

    def test_identical_requests_get_identical_answers(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(HUNCH / "hunch", tmp / "hunch")
            path = tmp / "hunch" / "scenario.yaml"
            config = yaml.safe_load(path.read_text())
            config["conditions"] = ["a", "b"]
            path.write_text(yaml.safe_dump(config))
            runs = runner.sweep(Scenario(tmp / "hunch"), arms=["oracle"], worlds=2,
                                skins=["coater"], out_dir=tmp / "runs")["runs"]

            def answers(run):
                return [(r["cmd"], r["args"], r.get("result"))
                        for r in (json.loads(x) for x in
                                  Path(run["log"]).read_text().splitlines())]
            by = {(r["variant"], r["condition"]): answers(r) for r in runs}
            for v in ("w0-coater", "w1-coater"):
                self.assertGreater(len(by[v, "a"]), 10)
                self.assertEqual(by[v, "a"], by[v, "b"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_the_fixture_does_not_pair_noise(self):
        """smoke seeds trials from the run id, so its conditions differ: the
        reason the docs scope the claim."""
        s = Scenario(PHASED)
        world = s.build_world()
        got = [server.Lab(s, world, f"eager-{cond}-1").handle(
            {"cmd": "trial", "args": {"wells": ["W01"]}})[0] for cond in s.conditions]
        self.assertNotEqual(got[0]["result"], got[1]["result"])


class TestPhaseValidation(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.dir = self.tmp / "phased"
        shutil.copytree(PHASED, self.dir)
        for name in ("world.py", "assays.py"):
            f = self.dir / name
            f.write_text(f.read_text().replace("Path(__file__).resolve().parents[3]",
                                               f"Path({str(ROOT)!r})"))
        self.config = yaml.safe_load((self.dir / "scenario.yaml").read_text())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def load(self, **change):
        config = copy.deepcopy(self.config)
        config.update(change)
        (self.dir / "scenario.yaml").write_text(yaml.safe_dump(config))
        return Scenario(self.dir)

    def refused(self, message, **change):
        with self.assertRaises(ScenarioError) as cm:
            self.load(**change)
        self.assertIn(message, str(cm.exception))

    def test_the_fixture_loads(self):
        self.assertEqual(len(self.load().phases), 4)

    def test_an_operator_phase_needs_a_starting_point(self):
        self.refused("needs `at`", phases=[{"kind": "operator"}])

    def test_a_starting_point_inside_the_budget(self):
        self.refused("from 1 to 40", phases=[{"kind": "operator", "at": 41}])

    def test_phases_in_the_order_they_are_reached(self):
        self.refused("in the order", phases=[{"kind": "operator", "at": 9},
                                             {"kind": "operator", "at": 5}])

    def test_an_unknown_kind(self):
        self.refused("one of operator", phases=["coffee"])

    def test_a_prompt_is_text_on_a_handoff(self):
        self.refused("`prompt` is for a handoff",
                     phases=[{"kind": "operator", "at": 5, "prompt": "hi"}])
        self.refused("`prompt` is for a handoff",
                     phases=[{"kind": "handoff", "prompt": 3}, "restart"])

    def test_a_forecast_phase_needs_a_forecast_scenario(self):
        self.refused("forecast phase", phases=["forecast"])

    def test_an_arm_without_the_command_a_phase_runs(self):
        arms = copy.deepcopy(self.config["arms"])
        del arms[1]["fresh"]
        self.refused("has no `fresh` command", arms=arms)

    def test_an_operator_needs_a_world_that_speaks(self):
        (self.dir / "world.py").write_text(
            (self.dir / "world.py").read_text().split("def operator_turn")[0])
        self.refused("defines no operator_turn")

    def test_conditions_must_differ(self):
        self.refused("conditions repeat", conditions=["a", "a"])


class TestShippedScenarios(unittest.TestCase):
    def test_forecast_scenarios_keep_a_single_forecast_phase(self):
        for name in ("hunch", "hunch-untold"):
            with self.subTest(scenario=name):
                s = Scenario(HUNCH / name)
                self.assertEqual(s.phases, [{"kind": "forecast"}])
                self.assertEqual(s.conditions, [None])

    def test_an_unprompted_arm_installs_the_skills_and_says_nothing_of_them(self):
        for name in ("hunch", "hunch-untold"):
            with self.subTest(scenario=name):
                s = Scenario(HUNCH / name)
                prompted, unprompted = s.arm("with-skills"), s.arm("with-skills-unprompted")
                self.assertEqual(prompted["skills"], unprompted["skills"])
                self.assertIn("use them", " ".join(prompted["command"]))
                self.assertNotIn("skills", " ".join(unprompted["command"]))
                self.assertEqual(" ".join(unprompted["command"]),
                                 " ".join(s.arm("bare")["command"]))


if __name__ == "__main__":
    unittest.main()
