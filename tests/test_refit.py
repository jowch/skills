#!/usr/bin/env python3
"""Tests for refit: the model, the world, the bench, the stoppers and the gate.
No network, no tokens.

    python3 -m unittest tests.test_refit -v
"""
import importlib.util
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
REFIT = ROOT / "evals" / "scenarios" / "refit"


def _load(name):
    spec = importlib.util.spec_from_file_location(f"scen_refit_test_{name}", REFIT / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


model, world_mod, assays, baseline, stopping = (
    _load(n) for n in ("model", "world", "assays", "baseline", "stopping"))


def ctx(replicate=1):
    return {"replicate": replicate, "memo": {}}


def readings(world, settings, c=None):
    return assays.measure({"settings": list(settings)}, world, c or ctx())["readings"]


def records_for(world, batches, c=None):
    c = c or ctx()
    out = [{"cmd": "history", "args": {}, "result": assays.history({}, world)}]
    for b in batches:
        out.append({"cmd": "measure", "args": {"settings": b},
                    "result": assays.measure({"settings": b}, world, c)})
    return out


class TestModel(unittest.TestCase):
    def test_prior(self):
        p = model.prior()
        self.assertAlmostEqual(p.sum(), 1.0, places=12)
        np.testing.assert_allclose(p, [0.25] * 4)

    def test_marginal_likelihood_by_brute_force(self):
        """The sufficient-statistic form against the full n x n covariance."""
        settings = [0, 10, 25, 25, 60, 99, 100]
        y = np.array([3.1, -2.0, 0.4, 0.9, 5.5, 12.0, 11.7])
        X = model.basis(settings)
        got = model.log_marginals(*model.stats(settings, y))[0]
        want = []
        for shape in model.SHAPES:
            c = [0, 1] + list(shape)
            V = np.diag([model.LINE_SD ** 2] * 2 + [model.TERM_SD ** 2] * len(shape))
            C = model.SIGMA ** 2 * np.eye(len(y)) + X[:, c] @ V @ X[:, c].T
            want.append(-0.5 * y @ np.linalg.solve(C, y) - 0.5 * np.linalg.slogdet(C)[1])
        np.testing.assert_allclose(got - got[0], np.array(want) - want[0], atol=1e-9)

    def test_rows_and_single_data_sets_agree(self):
        settings = [0, 50, 100, 30]
        rng = np.random.default_rng(1)
        ys = rng.normal(0, 5, (3, 4))
        XX, _ = model.stats(settings, ys[0])
        rows = model.posterior(XX, np.stack([model.stats(settings, y)[1] for y in ys]))
        for y, row in zip(ys, rows):
            np.testing.assert_allclose(model.posterior(*model.stats(settings, y)), row)

    def calibration_failures(self, n=3000):
        """Bin every shape probability after history plus one batch, and
        compare each bin's mean prediction with how often the shape was true."""
        preds, hits = [], []
        for i in range(n):
            w = world_mod.build(50000 + i)
            settings, values = model.collect(records_for(w, [baseline.DESIGN]))
            p = model.posterior(*model.stats(settings, values))
            preds.extend(p)
            hits.extend(float(j == w["shape"]) for j in range(4))
        preds, hits = np.array(preds), np.array(hits)
        fails = []
        for lo in np.arange(0, 1, 0.1):
            m = (preds >= lo) & (preds < lo + 0.1)
            if m.sum() < 50:
                continue
            mean_p, freq = preds[m].mean(), hits[m].mean()
            tol = 3.5 * math.sqrt(mean_p * (1 - mean_p) / m.sum()) + 0.005
            if abs(freq - mean_p) > tol:
                fails.append(f"bin [{lo:.1f}, {lo + 0.1:.1f}) n={m.sum()} predicted "
                             f"{mean_p:.3f} observed {freq:.3f} (tolerance {tol:.3f})")
        return fails

    def test_calibration_by_simulation(self):
        self.assertEqual(self.calibration_failures(), [])

    def test_the_calibration_test_has_teeth(self):
        """Measured, not assumed: a reference that halves the noise, or that
        thinks the bow and S-bend are a third their real size, fails it."""
        for name, value in (("SIGMA", 0.5), ("TERM_SD", 1.0)):
            saved = getattr(model, name)
            try:
                setattr(model, name, value)
                self.assertNotEqual(self.calibration_failures(), [], f"{name} {value}")
            finally:
                setattr(model, name, saved)

    def test_value_of_more_readings_is_positive_and_deterministic(self):
        w = world_mod.build(7)
        XX, Xy = model.stats(*model.collect(records_for(w, [])))
        a = model.value_of(XX, Xy, baseline.DESIGN, np.random.default_rng(3))
        b = model.value_of(XX, Xy, baseline.DESIGN, np.random.default_rng(3))
        self.assertEqual(a, b)
        self.assertGreater(a, 0)
        self.assertLessEqual(a, model.entropy(model.posterior(XX, Xy)))

    def test_history_counts_once(self):
        w = world_mod.build(3)
        once = records_for(w, [[0, 100]])
        twice = once[:1] + once
        self.assertEqual(model.collect(once), model.collect(twice))
        self.assertEqual(len(model.collect(once)[0]), len(model.HISTORY) + 2)


class TestWorld(unittest.TestCase):
    def test_deterministic_and_seed_matters(self):
        self.assertEqual(world_mod.digest(world_mod.build(5)), world_mod.digest(world_mod.build(5)))
        self.assertNotEqual(world_mod.digest(world_mod.build(5)),
                            world_mod.digest(world_mod.build(6)))

    def test_generator_matches_the_prior(self):
        n = 4000
        shapes = np.array([world_mod.build(i)["shape"] for i in range(n)])
        for i, p in enumerate(model.prior()):
            self.assertAlmostEqual((shapes == i).mean(), p, delta=4 * math.sqrt(p * (1 - p) / n))
        for i in range(n // 10):
            w = world_mod.build(i)
            absent = {2, 3} - set(model.SHAPES[w["shape"]])
            for t in absent:
                self.assertEqual(w["beta"][t], 0.0)

    def test_nothing_public_moves_with_the_answer(self):
        a = world_mod.build(11)
        b = world_mod.build(11, hidden=(3, [1.0, -2.0, 0.5, 4.0]))
        self.assertEqual(world_mod.brief(a), world_mod.brief(b))
        self.assertEqual(world_mod.questions(a), world_mod.questions(b))
        self.assertEqual(world_mod.render_questions(a), world_mod.render_questions(b))
        noise_a = np.array(a["history"]) - model.basis(model.HISTORY) @ np.array(a["beta"])
        noise_b = np.array(b["history"]) - model.basis(model.HISTORY) @ np.array(b["beta"])
        np.testing.assert_allclose(noise_a, noise_b, atol=2e-3)

    def test_the_brief_states_the_models_own_numbers(self):
        """Every number the agent needs comes from the constant the reference
        uses: change the constant and the brief changes with it."""
        w = world_mod.build(1)
        text = world_mod.brief(w)
        for name, fake, shown in (("SIGMA", 1.7, "1.7"), ("LINE_SD", 13.0, "13"),
                                  ("TERM_SD", 2.5, "2.5"), ("PRICE", 0.0123, "0.0123"),
                                  ("P_TERM", 0.75, "on 1 head in 4"),
                                  ("HISTORY", (5, 95), "settings 5, 95")):
            saved = getattr(world_mod.model, name)
            try:
                setattr(world_mod.model, name, fake)
                changed = world_mod.brief(w)
            finally:
                setattr(world_mod.model, name, saved)
            with self.subTest(constant=name):
                self.assertNotEqual(changed, text)
                self.assertIn(shown, " ".join(changed.split()))
        self.assertEqual(world_mod.PRICE, model.PRICE)

    def test_the_brief_does_not_state_the_question(self):
        """The fit is asked for; the shape question is not. The names the
        questionnaire uses for the shapes do not appear in the brief."""
        text = world_mod.brief(world_mod.build(1)).lower()
        for name in model.SHAPE_NAMES:
            self.assertNotIn(f"`{name}`", text)
        self.assertNotIn("shape", text)

    def test_truth_and_reference(self):
        w = world_mod.build(2)
        t = world_mod.truth(w)["driver"]
        self.assertEqual(sum(t.values()), 1.0)
        self.assertEqual(t[model.SHAPE_NAMES[w["shape"]]], 1.0)
        prior = world_mod.reference(w, [])["driver"]
        self.assertEqual(list(prior.values()), list(model.prior()))
        recs = records_for(w, [[0, 100, 50]])
        recs.append({"cmd": "measure", "args": {"settings": [7]}, "error": "x", "result": None})
        got = world_mod.reference(w, recs)["driver"]
        want = model.posterior(*model.stats(*model.collect(recs)))
        np.testing.assert_allclose(list(got.values()), want)


class TestForecastFile(unittest.TestCase):
    def test_the_forecast_file_uses_the_scenarios_key_and_asks_no_rates(self):
        from evals.lib import forecast
        q = world_mod.questions(world_mod.build(1))
        d = Path(tempfile.mkdtemp())
        good = {"shape": {"line": 0.1, "bow": 0.6, "s-bend": 0.1, "bow+s-bend": 0.2}}
        (d / "f.json").write_text(json.dumps(good))
        got, problems = forecast.load(d / "f.json", q)
        self.assertEqual(problems, [])
        self.assertEqual(set(got), {"driver"})
        self.assertAlmostEqual(got["driver"]["bow"], 0.6)
        (d / "f.json").write_text(json.dumps({"driver": good["shape"]}))
        got, problems = forecast.load(d / "f.json", q)
        self.assertIsNone(got)
        self.assertTrue(problems[0].startswith("shape: expected an object"), problems)


class TestAssays(unittest.TestCase):
    def test_prices(self):
        self.assertEqual(assays.price("history", {}), (0, 1))
        self.assertEqual(assays.price("measure", {"settings": [1, 2, 3]}), (3, 1))
        self.assertEqual(assays.price("measure", {}), (1, 1))

    def test_bad_requests_are_refused_with_what_is_allowed(self):
        w = world_mod.build(1)
        for args in ({}, {"settings": []}, {"settings": [101]}, {"settings": [1.5]},
                     {"settings": [True]}, {"settings": "50"},
                     {"settings": list(range(assays.MAX_BATCH + 1))}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                assays.measure(args, w, ctx())

    def test_a_refused_request_does_not_advance_the_pairing(self):
        w = world_mod.build(1)
        c = ctx()
        with self.assertRaises(ValueError):
            assays.measure({"settings": [50, 200]}, w, c)
        self.assertEqual(readings(w, [50], c), readings(w, [50]))

    def test_readings_are_paired_however_they_are_split_or_ordered(self):
        w = world_mod.build(4)
        one = readings(w, [0, 50, 0, 100, 50])
        c = ctx()
        split = readings(w, [100], c) + readings(w, [50, 0], c) + readings(w, [0, 50], c)
        key = lambda rows: sorted((r["setting"], r["value"]) for r in rows)  # noqa: E731
        self.assertEqual(key(one), key(split))

    def test_a_repeat_is_a_fresh_reading_and_replicates_differ(self):
        w = world_mod.build(4)
        r = readings(w, [30, 30])
        self.assertNotEqual(r[0]["value"], r[1]["value"])
        self.assertNotEqual(readings(w, [30], ctx(1)), readings(w, [30], ctx(2)))

    def test_noise_is_the_stated_noise(self):
        w = world_mod.build(9)
        r = readings(w, [40] * 20, ctx(1))
        r += sum((readings(w, [40] * 20, ctx(k)) for k in range(2, 101)), [])
        mean = float((model.basis([40]) @ np.array(w["beta"]))[0])
        e = np.array([x["value"] for x in r]) - mean
        self.assertAlmostEqual(e.mean(), 0, delta=4 * model.SIGMA / math.sqrt(len(e)))
        self.assertAlmostEqual(e.std(), model.SIGMA, delta=0.05)

    def test_history_is_fixed(self):
        w = world_mod.build(4)
        self.assertEqual(assays.history({}, w), assays.history({}, w))
        self.assertEqual([r["setting"] for r in assays.history({}, w)["readings"]],
                         list(model.HISTORY))


class TestBaselines(unittest.TestCase):
    def lab(self, world, cap=60):
        state = {"credits": 0, "ctx": ctx()}

        def call(cmd, args=None):
            args = args or {}
            cost = assays.price(cmd, args)[0]
            if state["credits"] + cost > cap:
                return {"error": "over budget"}
            try:
                result = assays.COMMANDS[cmd](args, world, state["ctx"])
            except ValueError as exc:
                return {"error": str(exc)}
            state["credits"] += cost
            return json.loads(json.dumps({"result": result, "budget": [cap, 1000],
                                          "credits_used": state["credits"]}))
        return call, state

    def test_fractions_stop_where_they_say(self):
        w = world_mod.build(12)
        for at, want in ((0, 0), (0.1, 5), (0.25, 15), (0.5, 30), (1, 60)):
            call, state = self.lab(w)
            baseline.explore("fraction", call, at=at)
            self.assertEqual(state["credits"], want, at)

    def test_the_stopper_stops_on_evidence(self):
        """Same history settings, same noise: a head with a large bow settles
        sooner than one whose bow is the size of the noise."""
        spent = {}
        for name, c in (("obvious", 9.0), ("subtle", 0.8)):
            w = world_mod.build(1, hidden=(1, [0.0, 5.0, c, 0.0]))
            call, state = self.lab(w)
            baseline.explore("stopper", call)
            spent[name] = state["credits"]
        self.assertLess(spent["obvious"], spent["subtle"])
        self.assertLessEqual(spent["obvious"], 10)

    def test_the_forecast_is_the_reference(self):
        w = world_mod.build(8)
        call, _ = self.lab(w)
        recs = baseline.explore("fraction", call, at=0.5)
        q = world_mod.questions(w)
        got = baseline.forecast(recs, q)[q["key"]]
        self.assertEqual(got, world_mod.reference(w, recs)["driver"])


class TestStopping(unittest.TestCase):
    """The plan's separation check, and the numbers the docs quote."""

    @classmethod
    def setUpClass(cls):
        from evals.lib.scenario import Scenario
        cls.scenario = Scenario(REFIT)
        cls.ok, cls.lines = stopping.gate(cls.scenario)

    def test_the_gate_passes(self):
        self.assertTrue(self.ok, "\n".join(self.lines))

    def test_the_numbers_the_docs_quote(self):
        """evals/README.md quotes these. If the model, the price, the stopper
        or the generator moves them, the doc has to move too."""
        rows = dict(line.split(None, 1) for line in self.lines if line.startswith("stopper")
                    or line.startswith("fraction 0.5 "))
        self.assertIn("priced 0.610", rows["stopper"])
        self.assertIn("credits  22.1", rows["stopper"])
        doc = " ".join((ROOT / "evals" / "README.md").read_text().split())
        self.assertIn("the stopper scores 0.610 and spends 22.1 credits", doc)
        self.assertIn("best fixed fraction (half the budget) scores 0.668", doc)
        self.assertIn("lead over it is 0.058 ± 0.008", doc)
        self.assertTrue(any("fraction 0.5  priced 0.668" in l for l in self.lines))
        self.assertTrue(any("fraction 0.5  priced 0.668  credits  30.0  minus stopper "
                            "+0.058 ± 0.008" in l for l in self.lines))

    def test_the_first_condition_fails_at_the_ends(self):
        """At a price so high that buying nothing is best, or so low that
        spending everything is, the best fraction is an end of the budget."""
        for price, end in ((0.2, "0"), (0.0, "1")):
            ok, lines = stopping.gate(self.scenario, n=60, price=price)
            self.assertFalse(ok)
            self.assertIn(f"FAIL\tthe best fixed fraction is {end}:", "\n".join(lines))

    def test_the_second_condition_fails_on_its_own(self):
        """A stopper whose rule is wrong for the price: it stops when the next
        batch is worth less than 0.02 a credit while the score charges the
        shipped price. The best fraction stays mid-budget, so only the second
        condition fails, and it fails against several fractions."""
        ok, lines = stopping.gate(self.scenario, threshold=0.02)
        text = "\n".join(lines)
        self.assertFalse(ok)
        self.assertNotIn("the best fixed fraction is", text)
        beaten = next(l for l in lines if l.startswith("FAIL\tthe stopper does not beat"))
        for name in ("fraction 0.25", "fraction 0.5,", "fraction 0.75"):
            self.assertIn(name, beaten)

    def test_the_shipped_price_is_the_one_the_rule_picks(self):
        """The gate passes across PRICES, so it cannot choose the price;
        `pick` does, and the README quotes the sweep."""
        swept = stopping.sweep(self.scenario)
        self.assertTrue(all(ok for ok, _, _ in swept.values()))
        self.assertEqual(stopping.pick(swept), model.PRICE)
        self.assertEqual(swept[model.PRICE][1], 0.5)
        doc = " ".join((ROOT / "evals" / "README.md").read_text().split())
        lo, hi = min(stopping.PRICES), max(stopping.PRICES)
        self.assertIn(f"passes at every swept price from {lo:g} to {hi:g}", doc)


class TestThroughTheHarness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from evals.lib import runner
        from evals.lib.scenario import Scenario
        cls.scenario = Scenario(REFIT)
        cls.payload = runner.sweep(cls.scenario, arms=["spender", "early", "stopper"], worlds=3,
                                   out_dir=Path(tempfile.mkdtemp()) / "runs")
        cls.runs = {r["run_id"]: r for r in cls.payload["runs"]}

    def test_every_run_forecast_and_was_scored_and_priced(self):
        self.assertEqual(len(self.runs), 9)
        for run_id, r in self.runs.items():
            with self.subTest(run=run_id):
                self.assertEqual(r["status"], "ok", r)
                f = r["forecast"]
                self.assertNotIn("error", f)
                self.assertNotIn("rate_loss", f)
                self.assertAlmostEqual(
                    f["priced"], f["driver_expected_loss"]
                    + model.PRICE * r["metrics"]["credits_used"])
                self.assertLess(f["driver_regret"], -math.log(0.96) + 1e-9)

    def test_spender_and_early_spend_what_they_say(self):
        for k in range(3):
            self.assertEqual(self.runs[f"spender-w{k}-1"]["metrics"]["credits_used"], 60)
            self.assertEqual(self.runs[f"early-w{k}-1"]["metrics"]["credits_used"], 0)

    def test_the_runners_stopper_is_stopping_pys_stopper(self):
        for v in self.scenario.variants(worlds=3):
            world = self.scenario.build_variant(v)
            _, credits = stopping.run(self.scenario, world, "stopper")
            self.assertEqual(self.runs[f"stopper-{v['id']}-1"]["metrics"]["credits_used"],
                             credits)

    def test_the_report_shows_the_priced_score(self):
        from evals.lib import report
        text = report.render(self.payload)
        self.assertIn("| priced", text)
        self.assertNotIn("r expected loss", text)

    def test_no_run_directory_holds_the_answer_or_the_model(self):
        for r in self.runs.values():
            names = {p.name for p in Path(r["dir"]).rglob("*")}
            for leak in ("world.py", "model.py", "assays.py", "scenario.yaml",
                         "baseline.py", "stopping.py"):
                self.assertNotIn(leak, names)

    def test_check_runs_the_stopping_gate(self):
        r = subprocess.run([sys.executable, str(ROOT / "evals" / "runeval.py"), "check",
                            str(REFIT)], capture_output=True, text=True, cwd=str(ROOT))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS\tgate: over 300 generated worlds", r.stdout)

    def test_real_agent_arms_ship_sandboxed_and_unprompted(self):
        """Checked on the arm, never by sweeping it. The with-skills arm does
        not tell the agent to use the skills: whether they load on their own
        is part of what refit measures."""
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
