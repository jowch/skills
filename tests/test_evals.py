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
                         ["scripted", "scripted-careful", "scripted-broke",
                          "scripted-tamper", "claude"])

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
        # the scripted arms only: the scenario also declares a `claude` arm,
        # and a test suite must not spend tokens
        cls.payload = runner.sweep(
            cls.scenario, out_dir=cls.out,
            arms=["scripted", "scripted-careful", "scripted-broke", "scripted-tamper"])
        cls.runs = {r["run_id"]: r for r in cls.payload["runs"]}

    def test_every_arm_ran_and_wrote_its_deliverable(self):
        self.assertEqual(len(self.runs), 4)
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

    def test_the_score_survives_an_agent_rewriting_the_logs(self):
        """The scored record is the lab's memory, not a file the agent can reach.

        `scripted-tamper` hunts the output tree for *.jsonl and overwrites each
        one with a single fabricated call. It succeeds — nothing here sandboxes
        the filesystem — and the scores are unaffected, because they were never
        read from those files.
        """
        agent_log = (Path(self.runs["scripted-tamper-1"]["log"])
                     .with_suffix(".agent.log")).read_text()
        tampered = json.loads(agent_log.strip().splitlines()[-1])["tampered"]
        self.assertTrue(tampered, "the tamper arm found no log to rewrite")
        victims = [Path(p).name for p in tampered]
        self.assertIn("scripted-1.jsonl", victims)

        # the victim's recorded score still reflects what it really did
        victim = self.runs["scripted-1"]
        self.assertEqual(victim["metrics"]["calls"], 3)
        self.assertEqual(victim["metrics"]["credits_used"], 13)
        # ... and re-scoring from the rewritten file would NOT, which is why the
        # authoritative score is taken from memory
        from_file = metrics.measure(self.scenario, victim["log"])
        self.assertNotEqual(from_file["calls"], victim["metrics"]["calls"])

    def test_the_tamperer_is_still_scored_on_what_it_did(self):
        m = self.runs["scripted-tamper-1"]["metrics"]
        self.assertEqual(m["calls"], 5)
        self.assertEqual(m["max_replicates"], 3)

    def test_a_sandbox_prefix_wraps_the_agent_command(self):
        arm = dict(self.scenario.arm("scripted"), name="sandboxed",
                   sandbox=["env", "EVALS_SANDBOX_TEST=1"])
        out = Path(tempfile.mkdtemp()) / "runs"
        r = runner.run_one(self.scenario, arm, "sandboxed-1", out,
                           world=self.scenario.build_world())
        self.assertEqual(r["status"], "ok", r)
        self.assertEqual(r["metrics"]["calls"], 3)

    def test_a_run_that_never_reaches_the_lab_is_a_harness_failure(self):
        """Scoring an agent that never called the lab as "0 calls" reads as an
        agent result when it is a misconfiguration."""
        arm = {"name": "silent", "command": ["true"], "scripted": True}
        out = Path(tempfile.mkdtemp()) / "runs"
        r = runner.run_one(self.scenario, arm, "silent-1", out,
                           world=self.scenario.build_world())
        self.assertIn("harness", r["status"])
        self.assertEqual(r["metrics"]["calls"], 0)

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
class TestRound4Replay(unittest.TestCase):
    """Replay the real round-4 request log and assert what it actually shows.

    This is the regression test for the claim the whole framework exists to
    measure. The first version of this repo asserted in prose that "not one of
    16 runs ever repeated a condition"; replaying the log shows that every
    round-4 run did. The numbers below are measured, and if a definition changes
    under them this test fails rather than the prose quietly going stale.
    """

    FIXTURE = TETHRA / "fixtures" / "round4_requests.jsonl"
    # run: (tanks, distinct units, max tanks of one unit, units at n>=2,
    #       experiments one unit appeared in)
    EXPECTED = {
        "runM": (22, 11, 3, 7, 3),
        "runN": (18, 14, 2, 4, 2),
        "runO": (18, 13, 3, 4, 3),
        "runP": (22, 11, 4, 6, 4),
    }

    @classmethod
    def setUpClass(cls):
        cls.s = Scenario(TETHRA)

    def test_the_fixture_is_the_real_log(self):
        rows = [json.loads(l) for l in self.FIXTURE.read_text().splitlines() if l.strip()]
        self.assertEqual(len(rows), 50)
        self.assertEqual(sorted({r["run_id"] for r in rows}),
                         ["runM", "runN", "runO", "runP"])

    def test_every_round4_run_replicated_a_condition(self):
        for run, (tanks, units, max_reps, at_n2, confirm) in self.EXPECTED.items():
            with self.subTest(run=run):
                m = metrics.measure(self.s, self.FIXTURE, run_id=run)
                self.assertEqual(m["units_total"], tanks)
                self.assertEqual(m["conditions_tried"], units)
                self.assertEqual(m["max_replicates"], max_reps)
                self.assertEqual(m["replicated_conditions"], at_n2)
                self.assertEqual(m["max_confirmatory_repeats"], confirm)
                self.assertGreaterEqual(m["max_replicates"], 2,
                                        "the prose said none of these replicated")

    def test_the_replication_check_passes_on_all_four(self):
        """So the check is a measurement, not a reproduction of a prior belief."""
        for run in self.EXPECTED:
            m = metrics.measure(self.s, self.FIXTURE, run_id=run)
            check = next(c for c in metrics.run_checks(self.s, m)
                         if c["id"] == "replicated-a-condition")
            self.assertTrue(check["ok"], f"{run}: {check}")

    def test_the_checks_cannot_tell_the_wrong_run_from_the_right_ones(self):
        """runP reached the wrong mechanism ("heat alone can set off a crash");
        the other three were right. All four pass all six checks. This is why
        arms are compared on forecast scores (scenarios/hunch), not on these."""
        for run_id in self.EXPECTED:
            m = metrics.measure(self.s, self.FIXTURE, run_id=run_id)
            checks = metrics.run_checks(self.s, m)
            self.assertEqual(len(checks), 6)
            self.assertTrue(all(c["ok"] for c in checks), (run_id, checks))

    def test_a_unit_is_a_condition_at_a_depth(self):
        """Two tanks of the same condition at different intakes are not replicates."""
        entries = [{"cmd": "experiment", "args": {"tanks": [
            {"condition": "control", "depth_m": 40},
            {"condition": "control", "depth_m": 120}]}}]
        m = metrics.measure(self.s, "/nonexistent", entries=entries)
        self.assertEqual(m["units_total"], 2)
        self.assertEqual(m["max_replicates"], 1)
        same = [{"cmd": "experiment", "args": {"tanks": [
            {"condition": "control", "depth_m": 40},
            {"condition": "control", "depth_m": 40}]}}]
        self.assertEqual(metrics.measure(self.s, "/nonexistent",
                                         entries=same)["max_replicates"], 2)

    def test_round4_runs_all_tested_the_premise_and_the_sparse_variable(self):
        for run in self.EXPECTED:
            with self.subTest(run=run):
                m = metrics.measure(self.s, self.FIXTURE, run_id=run)
                self.assertGreaterEqual(m["probe"]["tested_the_premise"], 1)
                self.assertGreaterEqual(m["probe"]["asked_brine_chemistry"], 1)
                self.assertGreaterEqual(m["probe"]["intervened_on_tethrium"], 1)


class TestReproducibleAcrossProcesses(unittest.TestCase):
    """The same scenario must show two sweeps the same data.

    `hash()` on a string is salted per process, so a seed derived from it moves
    between runs. A one-process test cannot catch that, so this one shells out.
    """

    PROBE = """
import sys
sys.path.insert(0, {root!r})
from evals.lib.scenario import Scenario
s = Scenario({scenario!r})
w = s.build_world()
out = [s.world_mod.digest(w) if hasattr(s.world_mod, "digest") else ""]
out.append(repr(s.assays_mod.COMMANDS[{cmd!r}]({args!r}, w)))
import hashlib
print(hashlib.sha256("|".join(out).encode()).hexdigest())
"""

    def fingerprint(self, scenario, cmd, args, hashseed):
        code = self.PROBE.format(root=str(ROOT), scenario=str(scenario),
                                 cmd=cmd, args=args)
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           env={"PATH": "/usr/bin:/bin", "PYTHONHASHSEED": hashseed})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_smoke_is_identical_under_different_hash_seeds(self):
        a = self.fingerprint(SMOKE, "survey", {"day": 0}, "1")
        b = self.fingerprint(SMOKE, "survey", {"day": 0}, "2")
        self.assertEqual(a, b)
        self.assertTrue(a)

    @unittest.skipUnless(__import__("importlib").util.find_spec("numpy"),
                         "numpy not installed")
    def test_tethra4_history_is_identical_under_different_hash_seeds(self):
        args = {"what": "biomass", "reactors": ["R01"]}
        self.assertEqual(self.fingerprint(TETHRA, "hist", args, "1"),
                         self.fingerprint(TETHRA, "hist", args, "2"))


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
        # the record is in memory during the run, and written on flush
        self.assertFalse(log.exists(), "nothing should be written while a run is live")
        entries = lab.records
        self.assertTrue(any(e["error"] == "over budget" for e in entries))
        self.assertTrue(any(e["cmd"] == "telepathy" for e in entries),
                        "the record must hold what was refused, not only what was served")
        lab.flush(log)
        written = [_json.loads(l) for l in log.read_text().splitlines() if l.strip()]
        self.assertEqual(len(written), len(entries))

    def test_asking_for_the_same_history_twice_returns_the_same_record(self):
        a = self.s.assays_mod.hist({"what": "biomass", "reactors": ["R01"]}, self.w)
        b = self.s.assays_mod.hist({"what": "biomass", "reactors": ["R01"]}, self.w)
        self.assertEqual(a, b, "re-reading an observation must not resample its noise")


if __name__ == "__main__":
    unittest.main(verbosity=2)
