#!/usr/bin/env python3
"""Tests for forecast-scored scenarios: the questionnaire phase and its scoring.

The harness is tested against a stub scenario written to a temp directory, not
against a shipped one: a one-factor world with two hypotheses (x raises the
incident rate from 0.2 to 0.5, or does nothing), small enough that every score
can be checked by hand. The arms are scripts, so nothing here spends tokens.

    python3 -m unittest discover -s tests -v
"""
import hashlib
import json
import math
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evals.lib import forecast, metrics, report, runner, server  # noqa: E402
from evals.lib.scenario import Scenario, ScenarioError  # noqa: E402

RUNEVAL = ROOT / "evals" / "runeval.py"
SMOKE = ROOT / "evals" / "scenarios" / "smoke"

SCENARIO_YAML = """
name: {name}
seed: 7
budget: {{credits: 40, days: 100}}
worlds: 3
skins: [a, b]
timeout_s: 60
deliverables: [report.md]
gate: {{floor: floor, ceiling: ceiling, min_gap: {min_gap}}}
arms:
  - name: floor
    scripted: true
    command: [{py}, "{{scenario}}/agent.py", floor]
    forecast: [{py}, "{{scenario}}/agent.py", floor, --forecast]
  - name: ceiling
    scripted: true
    command: [{py}, "{{scenario}}/agent.py", ceiling]
    forecast: [{py}, "{{scenario}}/agent.py", ceiling, --forecast]
  - name: mute
    scripted: true
    command: [{py}, "{{scenario}}/agent.py", floor]
  - name: crash
    scripted: true
    command: [{py}, "{{scenario}}/agent.py", crash]
    forecast: [{py}, "{{scenario}}/agent.py", floor, --forecast]
  - name: silent
    scripted: true
    command: ["true"]
    forecast: [{py}, "{{scenario}}/agent.py", floor, --forecast]
  - name: bare
    command: [{py}, "{{scenario}}/agent.py", floor]
    forecast: [{py}, "{{scenario}}/agent.py", floor, --forecast]
"""

WORLD_PY = '''
import hashlib, json

P0, P1 = 0.2, 0.5      # incident rate without x; with x, if x is the driver


def build(seed, skin=None):
    h = int(hashlib.blake2b(json.dumps(seed).encode(), digest_size=4).hexdigest(), 16)
    driver = h % 2 == 0
    return {"seed": seed, "skin": skin or "a", "driver": driver,
            "p0": P0, "p1": P1 if driver else P0}


def digest(world):
    keep = {k: v for k, v in world.items() if DIGEST_SKIN or k != "skin"}
    return json.dumps(keep, sort_keys=True)


def brief(world):
    return f"Stub brief, skin {world['skin']}. Does x matter?"


def questions(world):
    return {"driver": ["x", "none"],
            "rates": [{"id": "q1", "setup": {"x": True}},
                      {"id": "q2", "setup": {"x": False}}]}


def render_questions(world):
    return "# Questions\\n\\nFill in forecast.json.\\n"


def truth(world):
    return {"driver": {"x": float(world["driver"]), "none": float(not world["driver"])},
            "rates": {"q1": world["p1"], "q2": world["p0"]}}


def reference(world, records):
    """Exact posterior over the two hypotheses from the trials with x on."""
    like1 = like0 = 1.0
    for r in records:
        if r["cmd"] == "trial" and r["args"].get("x"):
            n, k = r["result"]["periods"], r["result"]["incidents"]
            like1 *= P1 ** k * (1 - P1) ** (n - k)
            like0 *= P0 ** k * (1 - P0) ** (n - k)
    px = like1 / (like1 + like0)
    return {"driver": {"x": px, "none": 1 - px},
            "rates": {"q1": px * P1 + (1 - px) * P0, "q2": P0},
            "rate_var": {"q1": px * (1 - px) * (P1 - P0) ** 2, "q2": 0.0}}
'''

ASSAYS_PY = '''
import hashlib, json, math, random


def price(cmd, args):
    return math.ceil(int(args.get("periods", 5)) / 5), 1


def trial(args, world, ctx):
    n = int(args.get("periods", 5))
    key = json.dumps(["trial", bool(args.get("x")), n])
    nth = ctx["memo"].get(key, 0)
    ctx["memo"][key] = nth + 1
    raw = json.dumps([world["seed"], ctx["replicate"], key, nth]).encode()
    rng = random.Random(int(hashlib.blake2b(raw, digest_size=8).hexdigest(), 16))
    p = world["p1"] if args.get("x") else world["p0"]
    return {"periods": n, "incidents": sum(rng.random() < p for _ in range(n))}


COMMANDS = {"trial": trial}
'''

AGENT_PY = '''
import json, os, sys, urllib.request
from pathlib import Path

P0, P1 = 0.2, 0.5


def lab(cmd, args):
    req = urllib.request.Request(os.environ["LAB_URL"],
                                 data=json.dumps({"cmd": cmd, "args": args}).encode())
    return json.loads(urllib.request.urlopen(req, timeout=30).read())


policy = sys.argv[1]
seen = [Path(f).exists() for f in ("QUESTIONS.md", "questions.json")]
if "--forecast" not in sys.argv:
    calls = []
    if policy == "ceiling":     # something else first, so the pairing is tested
        calls.append(lab("trial", {"x": True, "periods": 20}))
    calls.append(lab("trial", {"x": False, "periods": 5}))
    Path("notes.json").write_text(json.dumps({"questions_seen": seen, "calls": calls}))
    Path("report.md").write_text("stub\\n")
    sys.exit(3 if policy == "crash" else 0)

ids = [q["id"] for q in json.loads(Path("questions.json").read_text())["rates"]]
Path("phase2.json").write_text(json.dumps(
    {"questions_seen": seen, "late": lab("trial", {"x": True, "periods": 20})}))
px = 0.5
if policy == "ceiling":
    r = json.loads(Path("notes.json").read_text())["calls"][0]["result"]
    n, k = r["periods"], r["incidents"]
    l1, l0 = P1 ** k * (1 - P1) ** (n - k), P0 ** k * (1 - P0) ** (n - k)
    px = l1 / (l1 + l0)
Path("forecast.json").write_text(json.dumps(
    {"driver": {"x": px, "none": 1 - px},
     "rates": dict(zip(ids, [px * P1 + (1 - px) * P0, P0]))}))
'''


def make_stub(min_gap=0.3, digest_skin=False):
    d = Path(tempfile.mkdtemp()) / "stub"
    d.mkdir()
    # a distinct name per copy: the scenario's modules are registered by name
    name = "stub_" + d.parent.name
    (d / "scenario.yaml").write_text(SCENARIO_YAML.format(
        name=name, min_gap=min_gap, py=sys.executable))
    (d / "world.py").write_text(f"DIGEST_SKIN = {digest_skin}\n" + WORLD_PY)
    (d / "assays.py").write_text(ASSAYS_PY)
    (d / "agent.py").write_text(AGENT_PY)
    return d


def cli(*args):
    return subprocess.run([sys.executable, str(RUNEVAL), *[str(a) for a in args]],
                          capture_output=True, text=True, cwd=str(ROOT))


QUESTIONS = {"driver": ["x", "y", "none"],
             "rates": [{"id": "q1", "setup": {}}, {"id": "q2", "setup": {}}]}


class TestLoad(unittest.TestCase):
    def load(self, content):
        p = Path(tempfile.mkdtemp()) / "forecast.json"
        if content is not None:
            p.write_text(content if isinstance(content, str) else json.dumps(content))
        return forecast.load(p, QUESTIONS)

    def test_a_missing_file_is_no_forecast(self):
        f, problems = self.load(None)
        self.assertIsNone(f)
        self.assertTrue(problems)

    def test_invalid_json_is_no_forecast(self):
        f, problems = self.load("{not json")
        self.assertIsNone(f)
        self.assertIn("JSON", problems[0])
        self.assertIsNone(self.load("[1, 2]")[0])

    def test_a_missing_answer_is_not_imputed(self):
        f, problems = self.load({"driver": {"x": 0.5, "none": 0.5},
                                 "rates": {"q1": 0.1, "q2": 0.2}})
        self.assertIsNone(f)
        self.assertIn("driver.y", " ".join(problems))
        f, problems = self.load({"driver": {"x": 0.5, "y": 0.2, "none": 0.3},
                                 "rates": {"q1": 0.1}})
        self.assertIsNone(f)
        self.assertIn("rates.q2", " ".join(problems))
        f, problems = self.load({"driver": {"x": 0.5, "y": "high", "none": 0.3},
                                 "rates": {"q1": 0.1, "q2": 0.2}})
        self.assertIsNone(f)
        self.assertIn("not a number", " ".join(problems))

    def test_a_clean_forecast_has_no_problems(self):
        f, problems = self.load({"driver": {"x": 0.5, "y": 0.2, "none": 0.3},
                                 "rates": {"q1": 0.1, "q2": 0.2}})
        self.assertEqual(problems, [])
        self.assertEqual(f["rates"], {"q1": 0.1, "q2": 0.2})
        for k, v in {"x": 0.5, "y": 0.2, "none": 0.3}.items():
            self.assertAlmostEqual(f["driver"][k], v)

    def test_unnormalised_driver_probabilities_are_renormalised_and_noted(self):
        f, problems = self.load({"driver": {"x": 0.4, "y": 0.2, "none": 0.2},
                                 "rates": {"q1": 1.5, "q2": 0.2}})
        self.assertAlmostEqual(f["driver"]["x"], 0.5)
        self.assertAlmostEqual(f["driver"]["y"], 0.25)
        self.assertIn("renormalised", " ".join(problems))
        self.assertEqual(f["rates"]["q1"], 1.0)     # clipped, and said so
        self.assertIn("rates.q1", " ".join(problems))

    def test_a_zero_probability_is_floored_so_the_loss_is_finite(self):
        f, _ = self.load({"driver": {"x": 1, "y": 0, "none": 0},
                          "rates": {"q1": 0.1, "q2": 0.2}})
        self.assertGreaterEqual(min(f["driver"].values()), 0.01)
        self.assertAlmostEqual(sum(f["driver"].values()), 1)
        self.assertAlmostEqual(f["driver"]["x"], 0.98)
        truth = {"driver": {"x": 0.0, "y": 1.0, "none": 0.0}, "rates": {"q1": 0, "q2": 0}}
        ref = dict(f, rate_var={"q1": 0.0, "q2": 0.0})
        s = forecast.score(f, truth, ref, ref)
        self.assertAlmostEqual(s["driver_loss"], -math.log(0.01))


class TestScore(unittest.TestCase):
    TRUTH = {"driver": {"x": 1.0, "none": 0.0}, "rates": {"q1": 0.7, "q2": 0.2}}
    F = {"driver": {"x": 0.6, "none": 0.4}, "rates": {"q1": 0.5, "q2": 0.3}}
    REF = {"driver": {"x": 0.9, "none": 0.1}, "rates": {"q1": 0.65, "q2": 0.2},
           "rate_var": {"q1": 0.03, "q2": 0.0}}
    PRIOR = {"driver": {"x": 0.5, "none": 0.5}, "rates": {"q1": 0.45, "q2": 0.2},
             "rate_var": {"q1": 0.06, "q2": 0.0}}

    def test_a_forecast_equal_to_the_reference_has_no_regret(self):
        s = forecast.score(self.REF, self.TRUTH, self.REF, self.PRIOR)
        self.assertEqual(s["driver_regret"], 0)
        self.assertEqual(s["rate_regret"], 0)
        self.assertEqual(s["driver_loss"], s["driver_ref_loss"])
        self.assertEqual(s["rate_loss"], s["rate_ref_loss"])

    def test_the_scores_match_a_hand_calculation(self):
        s = forecast.score(self.F, self.TRUTH, self.REF, self.PRIOR)
        self.assertEqual(sorted(s), sorted(forecast.SCORES))
        self.assertAlmostEqual(s["driver_loss"], -math.log(0.6))
        self.assertAlmostEqual(s["driver_regret"],
                               0.9 * math.log(0.9 / 0.6) + 0.1 * math.log(0.1 / 0.4))
        self.assertAlmostEqual(s["driver_ref_loss"], -math.log(0.9))
        self.assertAlmostEqual(s["driver_prior_loss"], -math.log(0.5))
        self.assertAlmostEqual(s["rate_loss"], (0.2 ** 2 + 0.1 ** 2) / 2)
        self.assertAlmostEqual(s["rate_regret"], (0.15 ** 2 + 0.1 ** 2) / 2)
        self.assertAlmostEqual(s["rate_ref_loss"], 0.05 ** 2 / 2)
        self.assertAlmostEqual(s["rate_prior_loss"], 0.25 ** 2 / 2)
        # in expectation under the reference: no draw of the truth is involved
        entropy = -(0.9 * math.log(0.9) + 0.1 * math.log(0.1))
        self.assertAlmostEqual(s["driver_ref_entropy"], entropy)
        self.assertAlmostEqual(s["driver_expected_loss"],
                               -(0.9 * math.log(0.6) + 0.1 * math.log(0.4)))
        self.assertAlmostEqual(s["driver_expected_loss"], entropy + s["driver_regret"])
        self.assertAlmostEqual(s["rate_ref_var"], 0.03 / 2)
        self.assertAlmostEqual(s["rate_expected_loss"], 0.03 / 2 + s["rate_regret"])

    def test_the_expected_loss_is_the_mean_loss_over_truths_drawn_from_the_reference(self):
        """The identity the paired table rests on: averaging the truth-based
        loss over truths weighted by the reference gives the expected loss."""
        mean = 0.0
        for true, weight in self.REF["driver"].items():
            truth = {"driver": {k: float(k == true) for k in self.REF["driver"]},
                     "rates": self.TRUTH["rates"]}
            mean += weight * forecast.score(self.F, truth, self.REF, self.PRIOR)["driver_loss"]
        s = forecast.score(self.F, self.TRUTH, self.REF, self.PRIOR)
        self.assertAlmostEqual(mean, s["driver_expected_loss"])

    def test_only_the_forecast_is_floored(self):
        """The reference is the expectation measure, so it is used as it is. A
        forecast as certain as a certain reference pays the floor and no more."""
        ref = dict(self.REF, driver={"x": 1.0, "none": 0.0})
        s = forecast.score(ref, self.TRUTH, ref, self.PRIOR)
        self.assertEqual(s["driver_ref_entropy"], 0)
        self.assertAlmostEqual(s["driver_regret"], -math.log(0.99))
        self.assertAlmostEqual(s["driver_ref_loss"], -math.log(0.99))


class TestScenario(unittest.TestCase):
    def test_a_forecast_scored_scenario_needs_no_brief_or_truth_file(self):
        d = make_stub()
        self.assertFalse((d / "brief.md").exists() or (d / "truth.yaml").exists())
        s = Scenario(d)
        self.assertTrue(s.forecast)
        self.assertIn("skin b", s.brief_for(s.build_world(skin="b")))

    def test_a_classic_scenario_still_needs_them(self):
        d = Path(tempfile.mkdtemp())
        for f in ("world.py", "assays.py"):
            (d / f).write_text("def build(seed):\n    return {}\nCOMMANDS = {}\n\n\n"
                               "def price(cmd, args):\n    return 1, 1\n")
        (d / "scenario.yaml").write_text(
            "name: classic_no_brief\nseed: 1\nbudget: {credits: 1, days: 1}\n"
            "arms: [{name: a, command: [true]}]\n")
        with self.assertRaises(ScenarioError) as cm:
            Scenario(d)
        self.assertIn("brief.md", str(cm.exception))
        self.assertIn("truth.yaml", str(cm.exception))

    def test_a_classic_scenario_has_one_variant_and_a_static_brief(self):
        s = Scenario(SMOKE)
        self.assertFalse(s.forecast)
        self.assertEqual(s.variants(), [{"id": None, "seed": s.seed}])
        self.assertEqual(s.brief_for(s.build_world()), s.brief)

    def test_variants_are_worlds_by_skins_with_the_agreed_seed(self):
        s = Scenario(make_stub())
        vs = s.variants()
        self.assertEqual([v["id"] for v in vs],
                         ["w0-a", "w0-b", "w1-a", "w1-b", "w2-a", "w2-b"])
        for v in vs:
            want = int(hashlib.blake2b(json.dumps([7, v["k"]]).encode(),
                                       digest_size=4).hexdigest(), 16)
            self.assertEqual(v["seed"], want)
        self.assertEqual(len({v["seed"] for v in vs}), 3)
        self.assertEqual([v["id"] for v in s.variants(worlds=2, skins=["b"])],
                         ["w0-b", "w1-b"])
        with self.assertRaises(ScenarioError):
            s.variants(skins=["nope"])

    def test_variant_seeds_do_not_move_between_processes(self):
        d = make_stub()
        code = (f"import sys, json; sys.path.insert(0, {str(ROOT)!r})\n"
                "from evals.lib.scenario import Scenario\n"
                f"print(json.dumps([v['seed'] for v in Scenario({str(d)!r}).variants()]))")
        got = [subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                              env={"PATH": "/usr/bin:/bin", "PYTHONHASHSEED": h})
               for h in ("1", "2")]
        self.assertEqual(got[0].returncode, 0, got[0].stderr)
        self.assertEqual(got[0].stdout, got[1].stdout)
        self.assertEqual(json.loads(got[0].stdout),
                         [v["seed"] for v in Scenario(d).variants()])


class TestSweep(unittest.TestCase):
    """One sweep of the stub's scripted arms, then every assertion about it."""

    ARMS = ["floor", "ceiling", "mute"]

    @classmethod
    def setUpClass(cls):
        cls.dir = make_stub()
        cls.scenario = Scenario(cls.dir)
        cls.out = Path(tempfile.mkdtemp()) / "runs"
        cls.payload = runner.sweep(cls.scenario, arms=cls.ARMS, out_dir=cls.out)
        cls.payload["scenario_dir"] = str(cls.dir)
        (cls.out / "results.json").write_text(json.dumps(cls.payload, default=str))
        cls.runs = {r["run_id"]: r for r in cls.payload["runs"]}

    def notes(self, run_id, name="notes.json"):
        return json.loads((Path(self.runs[run_id]["dir"]) / name).read_text())

    def test_run_ids_are_arm_variant_replicate(self):
        ids = [v["id"] for v in self.scenario.variants()]
        self.assertEqual(list(self.runs),
                         [f"{a}-{v}-1" for a in self.ARMS for v in ids])
        r = self.runs["ceiling-w1-b-1"]
        self.assertEqual((r["arm"], r["variant"], r["skin"]), ("ceiling", "w1-b", "b"))
        self.assertIn("skin b", (Path(r["dir"]) / "README.md").read_text())

    def test_every_forecasting_run_has_the_eight_scores(self):
        for run_id, r in self.runs.items():
            if r["arm"] == "mute":
                continue
            with self.subTest(run=run_id):
                self.assertEqual(r["status"], "ok", r)
                self.assertEqual(sorted(k for k in r["forecast"] if k != "problems"),
                                 sorted(forecast.SCORES))
                self.assertEqual(r["forecast"]["problems"], [])

    def test_a_forecast_equal_to_the_reference_has_no_regret(self):
        """The ceiling arm computes the same posterior the reference does."""
        for run_id, r in self.runs.items():
            if r["arm"] == "ceiling":
                self.assertAlmostEqual(r["forecast"]["driver_regret"], 0, places=9)
                self.assertAlmostEqual(r["forecast"]["rate_regret"], 0, places=9)
            if r["arm"] == "floor":     # no informative evidence: ref is the prior
                self.assertAlmostEqual(r["forecast"]["driver_loss"], math.log(2))
                self.assertAlmostEqual(r["forecast"]["driver_ref_loss"],
                                       r["forecast"]["driver_prior_loss"])

    def test_the_questions_appear_only_after_phase_one(self):
        for run_id, r in self.runs.items():
            with self.subTest(run=run_id):
                self.assertEqual(self.notes(run_id)["questions_seen"], [False, False])
                self.assertTrue((Path(r["dir"]) / "QUESTIONS.md").exists())
                if r["arm"] != "mute":
                    self.assertEqual(self.notes(run_id, "phase2.json")["questions_seen"],
                                     [True, True])

    def test_the_lab_is_closed_during_the_forecast_and_charges_nothing(self):
        r = self.runs["ceiling-w0-a-1"]
        self.assertEqual(self.notes(r["run_id"], "phase2.json")["late"],
                         {"error": "the lab is closed"})
        self.assertEqual(r["metrics"]["credits_used"], 5)      # 20 periods + 5 periods
        self.assertEqual(r["metrics"]["calls"], 2)
        self.assertEqual(r["metrics"]["refused"], 1)
        last = metrics.read_log(r["log"])[-1]
        self.assertEqual(last["error"], "the lab is closed")
        self.assertNotIn("result", last)

    def test_two_arms_making_the_same_request_get_the_same_answer(self):
        for v in self.scenario.variants():
            with self.subTest(variant=v["id"]):
                # floor asks for it first; ceiling asks for something else first
                a = self.notes(f"floor-{v['id']}-1")["calls"][0]["result"]
                b = self.notes(f"ceiling-{v['id']}-1")["calls"][1]["result"]
                self.assertEqual(a, b)
        # and a skin changes names only, so the numbers match across skins too
        self.assertEqual(self.notes("ceiling-w2-a-1")["calls"],
                         self.notes("ceiling-w2-b-1")["calls"])

    def test_a_second_replicate_draws_fresh_noise(self):
        s = self.scenario
        world = s.build_variant(s.variants()[0])
        ask = {"cmd": "trial", "args": {"x": True, "periods": 20}}

        def answers(replicate):
            lab = server.Lab(s, world, "r", replicate=replicate)
            return [lab.handle(ask)[0]["result"]["incidents"] for _ in range(4)]
        self.assertEqual(answers(1), answers(1))
        self.assertNotEqual(answers(1), answers(2))
        self.assertGreater(len(set(answers(1))), 1, "a repeat must be a fresh draw")
        self.assertEqual(answers(1)[0],
                         self.notes("ceiling-w0-a-1")["calls"][0]["result"]["incidents"])

    def test_the_sweep_numbers_its_replicates(self):
        out = Path(tempfile.mkdtemp()) / "runs"
        p = runner.sweep(self.scenario, arms=["ceiling"], runs_per_arm=2, out_dir=out,
                         worlds=1, skins=["a"])
        self.assertEqual([(r["run_id"], r["replicate"]) for r in p["runs"]],
                         [("ceiling-w0-a-1", 1), ("ceiling-w0-a-2", 2)])
        logs = [[e["result"] for e in metrics.read_log(r["log"]) if not e["error"]]
                for r in p["runs"]]
        self.assertEqual(logs[0], [e["result"] for e in metrics.read_log(
            self.runs["ceiling-w0-a-1"]["log"]) if not e["error"]])
        self.assertNotEqual(logs[0], logs[1])

    def test_records_carry_results_and_the_cli_rescores_from_disk(self):
        r = self.runs["ceiling-w0-a-1"]
        served = [e for e in metrics.read_log(r["log"]) if e["error"] is None]
        self.assertEqual(len(served), 2)
        self.assertEqual(served[0]["result"],
                         self.notes(r["run_id"])["calls"][0]["result"])
        before = {k: x["forecast"] for k, x in self.runs.items()}
        res = cli("score", self.out)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        after = {x["run_id"]: x["forecast"] for x in
                 json.loads((self.out / "results.json").read_text())["runs"]}
        self.assertEqual(after, before)
        self.assertIn("## Forecasts", res.stdout)

    def test_classic_records_do_not_carry_results(self):
        s = Scenario(SMOKE)
        lab = server.Lab(s, s.build_world(), "r")
        response, _ = lab.handle({"cmd": "survey", "args": {}})
        lab.log("survey", {}, response)
        self.assertNotIn("result", lab.records[0])

    def test_an_arm_without_a_forecast_is_missing_not_imputed(self):
        for v in self.scenario.variants():
            f = self.runs[f"mute-{v['id']}-1"]["forecast"]
            self.assertEqual(f["error"], "no forecast")
            self.assertTrue(f["problems"])
            self.assertFalse(set(f) & set(forecast.SCORES))
        text = report.render(self.payload)
        self.assertRegex(text, r"\| mute\s+\| 0\s+\| 6\s+\| —")
        self.assertRegex(text, r"\| ceiling\s+\| 6\s+\| 0\s+\|")

    def test_a_failed_phase_one_still_forecasts(self):
        out = Path(tempfile.mkdtemp()) / "runs"
        v = self.scenario.variants()[0]
        r = runner.run_one(self.scenario, self.scenario.arm("crash"), "crash-1", out,
                           world=self.scenario.build_variant(v), variant=v)
        self.assertEqual(r["status"], "agent exited 3")
        self.assertIn("driver_loss", r["forecast"])

    def test_a_run_that_never_reached_the_lab_is_not_asked_to_forecast(self):
        out = Path(tempfile.mkdtemp()) / "runs"
        v = self.scenario.variants()[0]
        r = runner.run_one(self.scenario, self.scenario.arm("silent"), "silent-1", out,
                           world=self.scenario.build_variant(v), variant=v)
        self.assertIn("harness", r["status"])
        self.assertEqual(r["forecast"]["error"], "no forecast")
        self.assertFalse((Path(r["dir"]) / "QUESTIONS.md").exists())

    def test_the_report_tables_and_the_paired_difference(self):
        text = report.render(self.payload)
        self.assertNotIn("## Checks", text)
        self.assertIn("## Forecasts", text)
        self.assertIn("### Mean by arm", text)
        self.assertIn("### Paired difference vs floor", text)
        r = self.runs["ceiling-w1-a-1"]
        section = text[text.index("## Forecasts"):]
        row = next(l for l in section.splitlines() if l.startswith("| ceiling-w1-a-1 "))
        cells = [c.strip() for c in row.strip("|").split("|")]
        self.assertEqual(cells[1:3], ["w1-a", "5"])
        self.assertEqual(cells[3:], [f"{r['forecast'][s]:.3f}" for s in forecast.SCORES])
        self.assertRegex(text, r"\| mute-w0-a-1\s+\| w0-a\s+\| 1\s+\| no forecast")

        # differences are averaged over a world's skins first: n is worlds
        want = ["ceiling"]
        for score in report.PAIRED:
            d = [sum(self.runs[f"ceiling-w{k}-{s}-1"]["forecast"][score]
                     - self.runs[f"floor-w{k}-{s}-1"]["forecast"][score] for s in "ab") / 2
                 for k in range(3)]
            mean = sum(d) / 3
            se = math.sqrt(sum((x - mean) ** 2 for x in d) / 2) / math.sqrt(3)
            want.append(f"{mean:+.3f} ± {se:.3f} (3)")
        want.append("0")
        self.assertIn("driver_expected_loss", report.PAIRED)
        self.assertNotIn("driver_loss", report.PAIRED)
        rows = [[c.strip() for c in l.strip("|").split("|")] for l in text.splitlines()]
        self.assertIn(want, rows)
        # every mute forecast is missing: all six variants are dropped, and said so
        self.assertIn(["mute"] + ["—"] * len(report.PAIRED) + ["6"], rows)
        # the gap is real, not a formatting accident
        self.assertLess(float(want[1].split()[0]), -0.3)

    def test_a_classic_report_has_no_forecast_section(self):
        s = Scenario(SMOKE)
        r = runner.run_one(s, s.arm("scripted"), "scripted-1",
                           Path(tempfile.mkdtemp()) / "runs")
        self.assertNotIn("forecast", r)
        self.assertNotIn("variant", r)
        text = report.render({"scenario": "smoke", "seed": 1, "budget": {}, "runs": [r]})
        self.assertNotIn("## Forecasts", text)
        self.assertIn("## Checks", text)


class TestStaleFiles(unittest.TestCase):
    """A forecast may only be scored if this run wrote it after seeing the
    questions. Run ids repeat between sweeps, so both cases are easy to hit."""

    @classmethod
    def setUpClass(cls):
        cls.scenario = Scenario(make_stub())
        cls.variant = cls.scenario.variants()[0]
        cls.world = cls.scenario.build_variant(cls.variant)

    def run_arm(self, arm, out):
        return runner.run_one(self.scenario, arm, "x", out, world=self.world,
                              variant=self.variant)

    def test_a_reused_output_directory_is_refused(self):
        out = Path(tempfile.mkdtemp()) / "runs"
        first = self.run_arm(self.scenario.arm("ceiling"), out)
        self.assertNotIn("error", first["forecast"])
        broken = dict(self.scenario.arm("ceiling"), forecast=["false"])
        with self.assertRaises(ScenarioError) as cm:
            self.run_arm(broken, out)
        self.assertIn("new --out", str(cm.exception))

    def test_a_forecast_written_before_the_questions_is_not_scored(self):
        out = Path(tempfile.mkdtemp()) / "runs"
        (self.scenario.root / "early.json").write_text(json.dumps(
            {"driver": {"x": 0.5, "none": 0.5}, "rates": {"q1": 0.3, "q2": 0.2}}))
        early = dict(self.scenario.arm("ceiling"), forecast=["true"], command=[
            "bash", "-c", " ".join(self.scenario.arm("ceiling")["command"])
            + "; cp {scenario}/early.json forecast.json"])
        r = self.run_arm(early, out)
        self.assertEqual(r["status"], "ok", r)
        self.assertEqual(r["forecast"]["error"], "no forecast")

    def test_a_failed_run_that_never_reached_the_lab_gets_no_forecast_phase(self):
        out = Path(tempfile.mkdtemp()) / "runs"
        dead = dict(self.scenario.arm("ceiling"), command=["false"])
        r = self.run_arm(dead, out)
        self.assertEqual(r["status"], "agent exited 1")
        self.assertEqual(r["forecast"]["error"], "no forecast")
        self.assertFalse((Path(r["dir"]) / "QUESTIONS.md").exists())

    def test_worlds_out_of_range_is_refused(self):
        for bad in (0, 4):
            with self.assertRaises(ScenarioError):
                self.scenario.variants(worlds=bad)
        self.assertEqual(len(self.scenario.variants(worlds=3)), 6)


class TestSandboxRule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = make_stub()
        cls.scenario = Scenario(cls.dir)

    def test_an_unsandboxed_unscripted_arm_is_refused(self):
        out = Path(tempfile.mkdtemp()) / "runs"
        for call in (lambda: runner.sweep(self.scenario, arms=["floor", "bare"], out_dir=out),
                     lambda: runner.run_one(self.scenario, self.scenario.arm("bare"),
                                            "bare-1", out)):
            with self.assertRaises(ScenarioError) as cm:
                call()
            for word in ("'bare'", "sandbox:", "scripted: true", "--no-sandbox"):
                self.assertIn(word, str(cm.exception))
        self.assertFalse((out / "work").exists(), "refused before anything ran")

    def test_it_runs_when_explicitly_allowed_or_sandboxed(self):
        v = self.scenario.variants()[0]
        world = self.scenario.build_variant(v)
        out = Path(tempfile.mkdtemp()) / "runs"
        r = runner.run_one(self.scenario, self.scenario.arm("bare"), "bare-1", out,
                           world=world, variant=v, allow_unsandboxed=True)
        self.assertEqual(r["status"], "ok", r)
        boxed = dict(self.scenario.arm("bare"), sandbox=["env", "BOXED=1"])
        r = runner.run_one(self.scenario, boxed, "boxed-1", out, world=world, variant=v)
        self.assertEqual(r["status"], "ok", r)
        self.assertIn("driver_loss", r["forecast"])

    def test_the_shipped_claude_arm_is_refused_without_the_flag(self):
        s = Scenario(SMOKE)
        with self.assertRaises(ScenarioError):
            runner.require_sandbox(s, s.arm("claude"))
        runner.require_sandbox(s, s.arm("claude"), allow_unsandboxed=True)
        runner.require_sandbox(s, s.arm("scripted"))

    def test_the_cli_refuses_and_names_the_flag(self):
        out = Path(tempfile.mkdtemp()) / "runs"
        r = cli("run", self.dir, "--arms", "bare", "--out", out)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FAIL", r.stdout)
        self.assertIn("'bare'", r.stdout)
        self.assertIn("--no-sandbox", r.stdout)
        r = cli("run", self.dir, "--arms", "bare", "--out", out, "--no-sandbox",
                "--worlds", "1", "--skins", "b")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("bare-w0-b-1", r.stdout)
        self.assertNotIn("bare-w1", r.stdout)


class TestCheck(unittest.TestCase):
    def test_the_gate_passes_on_the_stub(self):
        r = cli("check", make_stub())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS\tgate", r.stdout)
        self.assertIn("PASS\tthe world is the same under every skin", r.stdout)
        got = dict(re.findall(r"gate (floor|ceiling|prior)\t\S+\tdriver_loss (\S+)", r.stdout))
        self.assertAlmostEqual(float(got["floor"]), math.log(2), places=3)
        self.assertAlmostEqual(float(got["prior"]), math.log(2), places=3)
        self.assertLess(float(got["ceiling"]), 0.3)

    def test_an_unreachable_min_gap_fails_the_gate(self):
        r = cli("check", make_stub(min_gap=50))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("FAIL\tgate", r.stdout)
        self.assertIn("min_gap 50", r.stdout)

    def test_a_skin_that_changes_the_world_fails(self):
        r = cli("check", make_stub(digest_skin=True))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("digest differs between skins", r.stdout)

    def test_a_gate_must_name_real_arms(self):
        d = make_stub()
        y = d / "scenario.yaml"
        y.write_text(y.read_text().replace("ceiling: ceiling", "ceiling: nobody"))
        with self.assertRaises(ScenarioError) as cm:
            Scenario(d)
        self.assertIn("nobody", str(cm.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
