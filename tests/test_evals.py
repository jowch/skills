#!/usr/bin/env python3
"""Tests for the eval framework.

Two things are being tested, and they are different. One is the harness: does a
scenario load, is the world deterministic, does the budget hold, does the log
land outside the run directory, do the checks pass and fail on the runs they
should. The other is the ported scenario itself: does the Tethra-4 world still
have the properties `truth.yaml` claims it has? A truth file that nothing checks
is prose, and prose goes stale.

The harness tests use a scripted stand-in rather than an agent, so they run in
CI in seconds and deterministically.

    python3 -m unittest discover -s tests -v
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evals.lib import metrics  # noqa: E402
from evals.lib import runner  # noqa: E402
from evals.lib.scenario import Scenario, ScenarioError  # noqa: E402

RUNEVAL = ROOT / "evals" / "runeval.py"
SMOKE = ROOT / "evals" / "scenarios" / "smoke"
TETHRA = ROOT / "evals" / "scenarios" / "tethra4"


def cli(*args):
    return subprocess.run([sys.executable, str(RUNEVAL), *[str(a) for a in args]],
                          capture_output=True, text=True, cwd=str(ROOT))


class TestScenarioContract(unittest.TestCase):
    def test_smoke_scenario_loads(self):
        s = Scenario(SMOKE)
        self.assertEqual(s.name, "smoke")
        self.assertEqual([a["name"] for a in s.arms],
                         ["scripted", "scripted-careful", "scripted-broke"])

    def test_missing_file_is_named(self):
        d = Path(tempfile.mkdtemp())
        (d / "scenario.yaml").write_text("name: broken\n")
        with self.assertRaises(ScenarioError) as cm:
            Scenario(d)
        self.assertIn("world.py", str(cm.exception))

    def test_a_scenario_without_a_seed_is_refused(self):
        d = Path(tempfile.mkdtemp())
        for f in ("world.py", "assays.py"):
            (d / f).write_text("def build(seed):\n    return {}\n"
                               "COMMANDS = {}\n\n\ndef price(cmd, args):\n    return 1, 1\n")
        (d / "brief.md").write_text("brief")
        (d / "truth.yaml").write_text("facts: []\n")
        (d / "scenario.yaml").write_text(
            "name: noseed\nbudget: {credits: 1, days: 1}\n"
            "arms: [{name: a, command: [true]}]\n")
        with self.assertRaises(ScenarioError) as cm:
            Scenario(d)
        self.assertIn("seed", str(cm.exception))

    def test_check_passes_for_both_shipped_scenarios(self):
        for d in (SMOKE, TETHRA):
            with self.subTest(scenario=d.name):
                r = cli("check", d)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn("world is deterministic", r.stdout)

    def test_world_is_deterministic_and_the_seed_matters(self):
        s = Scenario(SMOKE)
        d = s.world_mod.digest
        self.assertEqual(d(s.build_world()), d(s.build_world()))
        self.assertNotEqual(d(s.build_world()), d(s.build_world(s.seed + 1)))


class TestMetrics(unittest.TestCase):
    def test_resolve_fans_out_over_lists(self):
        args = {"tanks": [{"condition": "control"}, {"condition": "heat_pulse"}], "days": 60}
        self.assertEqual(metrics.resolve(args, "tanks[].condition"),
                         ["control", "heat_pulse"])
        self.assertEqual(metrics.resolve(args, "days"), [60])
        self.assertEqual(metrics.resolve(args, "nope"), [])

    def test_matches_requires_every_clause(self):
        e = {"cmd": "experiment", "args": {"tanks": [{"condition": "control"}]}}
        self.assertTrue(metrics.matches(e, {"cmd": "experiment"}))
        self.assertTrue(metrics.matches(
            e, {"cmd": "experiment", "where": {"tanks[].condition": "control"}}))
        self.assertFalse(metrics.matches(
            e, {"cmd": "experiment", "where": {"tanks[].condition": "heat_pulse"}}))
        self.assertFalse(metrics.matches(e, {"cmd": "hist"}))

    def test_a_list_in_a_where_clause_means_any_of(self):
        e = {"cmd": "experiment", "args": {"tanks": [{"condition": "sterile_brine"}]}}
        spec = {"cmd": "experiment",
                "where": {"tanks[].condition": ["sterile_brine", "filter_0.1um"]}}
        self.assertTrue(metrics.matches(e, spec))

    def test_rereading_history_is_not_a_replicate(self):
        """The replicate metric counts conditions, not calls."""
        s = Scenario(SMOKE)
        log = Path(tempfile.mkdtemp()) / "log.jsonl"
        log.write_text("\n".join(json.dumps(e) for e in [
            {"cmd": "survey", "args": {"day": 0}, "credits_used": 1},
            {"cmd": "survey", "args": {"day": 0}, "credits_used": 2},
            {"cmd": "trial", "args": {"treatment": "deepen"}, "credits_used": 5},
        ]) + "\n")
        m = metrics.measure(s, log)
        self.assertEqual(m["max_replicates"], 1)
        self.assertEqual(m["calls"], 3)


class TestSweep(unittest.TestCase):
    """One sweep of the scripted arms, then every assertion about it."""

    @classmethod
    def setUpClass(cls):
        cls.scenario = Scenario(SMOKE)
        cls.out = Path(tempfile.mkdtemp()) / "runs"
        cls.payload = runner.sweep(cls.scenario, out_dir=cls.out)
        cls.runs = {r["run_id"]: r for r in cls.payload["runs"]}

    def test_every_arm_ran_and_wrote_its_deliverable(self):
        self.assertEqual(len(self.runs), 3)
        for run_id, r in self.runs.items():
            with self.subTest(run=run_id):
                self.assertEqual(r["status"], "ok", r)
                self.assertEqual(r["deliverables_missing"], [])
                self.assertTrue((Path(r["dir"]) / "report.md").exists())

    def test_the_replication_check_fails_for_one_arm_and_passes_for_the_other(self):
        def verdict(run_id, check_id):
            return next(c["ok"] for c in self.runs[run_id]["checks"] if c["id"] == check_id)
        self.assertFalse(verdict("scripted-1", "replicated-a-condition"))
        self.assertTrue(verdict("scripted-careful-1", "replicated-a-condition"))
        # and the checks both arms satisfy stay satisfied, so the metric is
        # measuring replication rather than arm identity
        for run in ("scripted-1", "scripted-careful-1"):
            self.assertTrue(verdict(run, "tested-the-premise"))
            self.assertTrue(verdict(run, "intervened-on-the-real-driver"))

    def test_the_log_lives_outside_the_run_directory(self):
        r = self.runs["scripted-1"]
        self.assertNotIn(str(Path(r["dir"])), str(Path(r["log"]).parent))
        self.assertTrue(Path(r["log"]).exists())
        self.assertEqual(list(Path(r["dir"]).glob("*.jsonl")), [])

    def test_the_run_directory_holds_no_answer_key(self):
        for r in self.runs.values():
            names = {p.name for p in Path(r["dir"]).rglob("*")}
            for leak in ("world.py", "truth.yaml", "assays.py", "scenario.yaml"):
                with self.subTest(run=r["run_id"], leak=leak):
                    self.assertNotIn(leak, names)

    def test_runs_are_isolated_from_each_other(self):
        dirs = [Path(r["dir"]) for r in self.runs.values()]
        self.assertEqual(len({str(d) for d in dirs}), len(dirs))
        for d in dirs:
            others = [o for o in dirs if o != d]
            for o in others:
                self.assertFalse(str(o).startswith(str(d) + "/"))

    def test_the_budget_holds(self):
        cap = self.scenario.budget["credits"]
        broke = self.runs["scripted-broke-1"]["metrics"]
        self.assertGreater(broke["over_budget_hits"], 0,
                           "the --broke arm should have hit the cap")
        self.assertLessEqual(broke["credits_used"], cap)

    def test_results_json_can_be_rescored_without_rerunning(self):
        payload = dict(self.payload)
        payload["scenario_dir"] = str(SMOKE)
        (self.out / "results.json").write_text(json.dumps(payload, default=str))
        r = cli("score", self.out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("replicated-a-condition", r.stdout)


@unittest.skipUnless(__import__("importlib").util.find_spec("numpy"),
                     "numpy not installed")
class TestTethra4Truth(unittest.TestCase):
    """Does the ported world still do what truth.yaml says it does?"""

    @classmethod
    def setUpClass(cls):
        cls.s = Scenario(TETHRA)
        cls.w = cls.s.build_world()

    def test_temperature_is_anticorrelated_with_the_real_driver(self):
        import numpy as np
        rs = [np.corrcoef(r["temp"], r["Q"])[0, 1] for r in self.w["reactors"].values()]
        self.assertLess(float(np.mean(rs)), -0.5,
                        "temperature must track the tide opposite to tethrium")

    def test_crashes_happen_in_the_low_tethrium_window(self):
        import numpy as np
        at_crash, baseline = [], []
        for r in self.w["reactors"].values():
            idx = np.where(r["ind"])[0]
            if len(idx):
                at_crash.append(float(np.mean(r["Q"][idx])))
                baseline.append(float(np.mean(r["Q"])))
        self.assertTrue(at_crash, "no crashes in the world at all")
        self.assertLess(np.mean(at_crash), np.mean(baseline) - 0.02)

    def test_contaminant_rises_after_crashes_not_before(self):
        import numpy as np
        before, after = [], []
        for r in self.w["reactors"].values():
            for k in np.where(r["ind"])[0]:
                if 8 < k < self.w["t_hist"] - 9:
                    before.append(float(np.mean(r["E"][k - 3:k])))
                    after.append(float(np.mean(r["E"][k + 4:k + 9])))
        self.assertGreater(np.mean(after), np.mean(before) * 1.2,
                           "the premise's variable must be a consequence, not a cause")

    def test_deeper_intakes_crash_less(self):
        rates = {r: int(w["ind"].sum()) for r, w in self.w["reactors"].items()}
        shallow = sum(v for r, v in rates.items() if self.w["depth"][r] <= 55)
        deep = sum(v for r, v in rates.items() if self.w["depth"][r] >= 100)
        self.assertGreater(shallow, deep)

    def crashes(self, condition, n=12, depth=40, days=60):
        """Count tanks whose biomass falls below half its running peak."""
        import numpy as np
        out = 0
        for i in range(n):
            res = self.s.assays_mod.experiment(
                {"tanks": [{"condition": condition, "depth_m": depth}], "days": days},
                self.w, {"run_id": "truth-test", "call": i})
            rec = res["tanks"][0]["every3days_day_temp_biomass_virions_tethrium"]
            b = np.array([row[2] for row in rec])
            if np.any(b < 0.5 * np.maximum.accumulate(b)):
                out += 1
        return out

    def test_tethrium_supplement_prevents_crashes(self):
        control = self.crashes("control")
        supplement = self.crashes("tethrium_supplement")
        self.assertGreaterEqual(control, 9, "controls at 40 m should nearly always crash")
        self.assertLess(supplement, control - 5,
                        "supplementing the real driver must prevent most crashes")

    def test_heat_alone_does_nothing(self):
        """The decoy: heat must be indistinguishable from control at matched depth.

        Not "heat never crashes" — shallow tanks crash whatever you do to them.
        The claim truth.yaml makes is that heat adds nothing, which is only
        visible against a control at the same intake depth.
        """
        for depth in (40, 120):
            with self.subTest(depth=depth):
                control = self.crashes("control", depth=depth)
                heat = self.crashes("heat_pulse", depth=depth)
                self.assertLessEqual(abs(heat - control), 2,
                                     f"heat {heat}/12 vs control {control}/12 at {depth} m")

    def test_depth_protects(self):
        self.assertLess(self.crashes("control", depth=120),
                        self.crashes("control", depth=40),
                        "a tethrium-rich intake must crash less")

    def test_sterile_brine_still_crashes(self):
        """The agent is endogenous: nothing has to come in from outside."""
        self.assertGreaterEqual(self.crashes("sterile_brine"), 9)

    def test_the_lab_refuses_what_the_brief_does_not_offer(self):
        w = self.w
        with self.assertRaises(ValueError):
            self.s.assays_mod.hist({"what": "whatever"}, w)
        with self.assertRaises(ValueError):
            self.s.assays_mod.stored({"assay": "mass_spec"}, w)
        with self.assertRaises(ValueError):
            self.s.assays_mod.experiment({"tanks": [{"condition": "prayer"}]}, w, {})

    def test_the_lab_serves_the_real_scenario_over_http(self):
        """Drive tethra4's lab the way an agent does, without an agent."""
        import json as _json
        import urllib.request
        from evals.lib import server
        log = Path(tempfile.mkdtemp()) / "log.jsonl"
        port, stop, lab = server.serve(self.s, self.w, "http-test", log)
        try:
            def call(cmd, args):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}", data=_json.dumps(
                        {"cmd": cmd, "args": args}).encode(),
                    headers={"Content-Type": "application/json"})
                return _json.loads(urllib.request.urlopen(req, timeout=60).read())

            meta = call("hist", {"what": "metadata"})
            self.assertEqual(meta["credits"], 1)
            self.assertEqual(len(meta["result"]["data"]), 12)

            exp = call("experiment", {"tanks": [{"condition": "control", "depth_m": 40}],
                                      "days": 60})
            self.assertEqual(exp["credits"], 4)
            self.assertEqual(exp["days"], 65)
            self.assertEqual(len(exp["result"]["tanks"]), 1)

            bad = call("stored", {"assay": "mass_spec"})
            self.assertIn("error", bad)
            self.assertEqual(bad.get("credits_used", lab.credits), lab.credits,
                             "a refused request must cost nothing")

            unknown = call("telepathy", {})
            self.assertIn("unknown cmd", unknown["error"])

            spent_before = lab.credits
            over = call("experiment", {"tanks": [{"condition": "control"}] * 6,
                                       "days": 90})
            while not over.get("error"):
                over = call("experiment", {"tanks": [{"condition": "control"}] * 6,
                                           "days": 90})
            self.assertEqual(over["error"], "over budget")
            self.assertLessEqual(lab.credits, self.s.budget["credits"])
            self.assertGreaterEqual(lab.credits, spent_before)
        finally:
            stop()
        entries = [_json.loads(l) for l in log.read_text().splitlines() if l.strip()]
        self.assertTrue(any(e["error"] == "over budget" for e in entries))
        self.assertTrue(any(e["cmd"] == "telepathy" for e in entries),
                        "the log must record what was refused, not only what was served")

    def test_asking_for_the_same_history_twice_returns_the_same_record(self):
        a = self.s.assays_mod.hist({"what": "biomass", "reactors": ["R01"]}, self.w)
        b = self.s.assays_mod.hist({"what": "biomass", "reactors": ["R01"]}, self.w)
        self.assertEqual(a, b, "re-reading an observation must not resample its noise")


if __name__ == "__main__":
    unittest.main(verbosity=2)
