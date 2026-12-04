#!/usr/bin/env python3
"""Tests for hunch-twin: two sites whose results can disagree through a recorded
condition that one site has far more of. The model, the world, the lab, the two baselines, the measured
difficulty, and a sweep through the real runner. No network, no tokens.

As in hunch, the test that matters most is calibration: everything is scored
against `model.posterior`, so things it calls 30% likely must happen about 30%
of the time over worlds from the generator.

    python3 -m unittest tests.test_twin -v
"""
import importlib.util
import json
import math
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TWIN = ROOT / "evals" / "scenarios" / "hunch-twin"


def _load(name):
    spec = importlib.util.spec_from_file_location(f"scen_twin_test_{name}", TWIN / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


model, world_mod, assays, baseline = (_load(n) for n in ("model", "world", "assays", "baseline"))
SKINS = list(world_mod.SKINS)


def ctx(replicate=1):
    return {"replicate": replicate, "memo": {}}


class FakeLab:
    """In-process lab with an unlimited budget, recording as the real one does."""

    def __init__(self, world, replicate=1):
        self.world, self.ctx, self.records = world, ctx(replicate), []

    def __call__(self, cmd, args=None):
        args = args or {}
        try:
            result = assays.COMMANDS[cmd](args, self.world, self.ctx)
        except ValueError as exc:
            self.records.append({"cmd": cmd, "args": args, "error": str(exc)})
            return {"error": str(exc)}
        result = json.loads(json.dumps(result))
        self.records.append({"cmd": cmd, "args": args, "result": result, "error": None})
        return {"result": result}


def setup_for(world, x):
    return {f: True for f, on in zip(world["factors"] + world["conditions"], x) if on}


class TestModel(unittest.TestCase):
    def test_prior(self):
        self.assertEqual(len(model.hypotheses()),
                         len(model.BASES) * (1 + model.F * len(model.GATES) * len(model.EFFS)))
        p = model.prior()
        self.assertAlmostEqual(p.sum(), 1.0, places=12)
        probs = dict(zip(model.options(), model.option_probs(p)))
        self.assertAlmostEqual(probs[(None, None)], model.P_NONE)
        for d in range(model.F):
            self.assertAlmostEqual(probs[(d, model.EVERYWHERE)], 0.8 / 4 * 0.5)
            for c in range(model.C):
                self.assertAlmostEqual(probs[(d, c)], 0.8 / 4 * 0.25)

    def test_a_gated_cause_acts_only_with_its_condition(self):
        on, gate_on, other_on = (1, 0, 0, 0, 0, 0), (1, 0, 0, 0, 1, 0), (1, 0, 0, 0, 0, 1)
        self.assertEqual(model.rate((0, 0.1, 0.2, model.EVERYWHERE), on), 0.1 + 0.2)
        self.assertEqual(model.rate((0, 0.1, 0.2, 0), on), 0.1)
        self.assertEqual(model.rate((0, 0.1, 0.2, 0), gate_on), 0.1 + 0.2)
        self.assertEqual(model.rate((0, 0.1, 0.2, 0), other_on), 0.1)
        self.assertEqual(model.rate((0, 0.1, 0.2, 0), (0, 0, 0, 0, 1, 1)), 0.1)
        self.assertEqual(model.rate((None, 0.1, 0.0, None), gate_on), 0.1)

    def test_likelihood_by_brute_force(self):
        ev = [{"site": 0, "x": (1, 0, 1, 0, 1, 0), "n": 13, "k": 5},
              {"site": 1, "x": (1, 1, 0, 0, 0, 1), "n": 20, "k": 2}]
        want = []
        for h, pr in zip(model.hypotheses(), model.prior()):
            w = pr
            for e in ev:
                p = model.rate(h, e["x"])
                w *= p ** e["k"] * (1 - p) ** (e["n"] - e["k"])
            want.append(w)
        want = np.array(want) / sum(want)
        np.testing.assert_allclose(model.posterior(ev), want, rtol=1e-10)

    def test_site_does_not_enter_the_posterior(self):
        ev = [{"site": 0, "x": (1, 0, 1, 0, 1, 0), "n": 13, "k": 5}]
        np.testing.assert_array_equal(model.posterior(ev),
                                      model.posterior([{**ev[0], "site": 1}]))

    _simulated = {}

    def simulated(self, n_worlds):
        if n_worlds not in self._simulated:
            out = []
            for seed in range(n_worlds):
                w = world_mod.build(seed)
                names = w["factors"] + w["conditions"]
                lab = FakeLab(w)
                for site in w["sites"]:
                    lab("survey", {"site": site})
                for f in w["factors"]:
                    for c in [None] + w["conditions"]:
                        lab("trial", {"site": w["sites"][0], "periods": 10,
                                      "setup": {n: True for n in (f, c) if n in names}})
                out.append((w, lab.records))
            self._simulated[n_worlds] = out
        return self._simulated[n_worlds]

    def calibration_failures(self, n_worlds=3000):
        """Two evidence sets per world: both surveys, and both surveys plus a
        trial of each candidate alone and with each condition. The worlds come
        from world.py's copy of the model, the posterior from this file's, so
        changing this copy changes only the likelihood."""
        fails = []
        for name, cut in (("surveys", 2), ("surveys+trials", None)):
            pairs, rate_err = [], []
            for w, records in self.simulated(n_worlds):
                ev = model.collect(records[:cut], w["sites"], w["factors"] + w["conditions"])
                post = model.posterior(ev)
                probs = model.option_probs(post)
                true = model.options().index((w["driver"], w["gate"]))
                pairs += [(p, float(i == true)) for i, p in enumerate(probs)]
                h = (w["driver"], w["base"], w["eff"], w["gate"])
                rate_err.append(np.mean([model.predict(post, x) - model.rate(h, x)
                                         for x in w["setups"]]))
            pairs = np.array(pairs)
            for lo in (0.0, 0.2, 0.4, 0.6, 0.8):
                sel = (pairs[:, 0] >= lo) & (pairs[:, 0] < lo + 0.2 + (1e-9 if lo == 0.8 else 0))
                n = int(sel.sum())
                if n < 100:
                    fails.append(f"{name}: bin {lo} has only {n} cases")
                    continue
                mean_p, freq = pairs[sel, 0].mean(), pairs[sel, 1].mean()
                tol = 3.5 * math.sqrt(mean_p * (1 - mean_p) / n) + 0.005
                if abs(freq - mean_p) > tol:
                    fails.append(f"{name}: bin [{lo:.1f}, {lo + 0.2:.1f}) n={n} predicted "
                                 f"{mean_p:.3f} observed {freq:.3f} (tolerance {tol:.3f})")
            x = np.array(rate_err)
            if abs(x.mean()) > 3.5 * x.std() / math.sqrt(len(x)) + 0.001:
                fails.append(f"{name}: rates biased by {x.mean():+.4f}")
        return fails

    def test_calibration_by_simulation(self):
        self.assertEqual(self.calibration_failures(), [])

    def test_the_calibration_test_has_teeth(self):
        """A posterior that believes causes nearly always act everywhere must
        fail it."""
        saved = model.P_EVERYWHERE
        try:
            model.P_EVERYWHERE = 0.9
            self.assertNotEqual(self.calibration_failures(), [])
        finally:
            model.P_EVERYWHERE = saved


class TestWorld(unittest.TestCase):
    def test_reference_with_no_records_is_the_prior(self):
        w = world_mod.build(4)
        ref = world_mod.reference(w, [])
        f, c = w["factors"], w["conditions"]
        self.assertAlmostEqual(ref["driver"]["none"], model.P_NONE)
        self.assertAlmostEqual(ref["driver"][f"{f[0]}, everywhere"], 0.1)
        self.assertAlmostEqual(ref["driver"][f"{f[2]}, only with {c[1]}"], 0.05)
        self.assertAlmostEqual(sum(ref["driver"].values()), 1.0)

    def test_deterministic_and_seed_matters(self):
        self.assertEqual(world_mod.build(7), world_mod.build(7))
        self.assertNotEqual(world_mod.digest(world_mod.build(7)),
                            world_mod.digest(world_mod.build(8)))
        self.assertEqual(SKINS, ["coater", "bakery"])
        with self.assertRaises(ValueError):
            world_mod.build(7, skin="nope")

    def test_skins_share_the_skeleton(self):
        for seed in range(20):
            a, b = (world_mod.build(seed, skin=s) for s in SKINS)
            self.assertEqual(world_mod.digest(a), world_mod.digest(b))
            nmap = dict(zip(a["factors"] + a["conditions"], b["factors"] + b["conditions"]))
            ca, cb = ctx(), ctx()
            for s in range(model.S):
                sa = assays.survey({"site": a["sites"][s]}, a)["units"]
                sb = assays.survey({"site": b["sites"][s]}, b)["units"]
                self.assertEqual([{**r, "readings": {nmap[f]: v for f, v in r["readings"].items()}}
                                  for r in sa.values()], list(sb.values()))
                for x in ([0] * 6, [1] * 6, [1, 0, 1, 0, 1, 0]):
                    ra = assays.trial({"site": a["sites"][s], "setup": setup_for(a, x),
                                       "periods": 20}, a, ca)
                    rb = assays.trial({"site": b["sites"][s], "setup": setup_for(b, x),
                                       "periods": 20}, b, cb)
                    self.assertEqual(ra["incidents"], rb["incidents"])
            ta, tb = world_mod.truth(a), world_mod.truth(b)
            self.assertEqual(ta["rates"], tb["rates"])
            self.assertEqual(list(ta["driver"].values()), list(tb["driver"].values()))

    def test_generator_matches_the_stated_distribution(self):
        ws = [world_mod.build(s) for s in range(4000)]
        n = len(ws)
        self.assertAlmostEqual(sum(w["driver"] is None for w in ws) / n, model.P_NONE, delta=0.02)
        for f in range(model.F):
            self.assertAlmostEqual(sum(w["driver"] == f for w in ws) / n, 0.2, delta=0.02)
        caused = [w for w in ws if w["driver"] is not None]
        self.assertAlmostEqual(sum(w["gate"] == model.EVERYWHERE for w in caused) / len(caused),
                               model.P_EVERYWHERE, delta=0.025)
        for c in range(model.C):
            self.assertAlmostEqual(sum(w["gate"] == c for w in caused) / len(caused),
                                   0.25, delta=0.025)

    def test_one_condition_is_common_at_one_site_and_rare_at_the_other(self):
        share = {"common": [], "rare": [], "even": []}
        for seed in range(600):
            w = world_mod.build(seed)
            v = w["varying"]
            for s in range(model.S):
                units = w["levels"][s]
                share["common" if s == w["common_at"] else "rare"] += [u[model.F + v] for u in units]
                share["even"] += [u[model.F + 1 - v] for u in units]
        for k, want in (("common", model.COMMON), ("rare", model.RARE), ("even", model.EVEN)):
            self.assertAlmostEqual(np.mean(share[k]), want, delta=0.02, msg=k)

    def test_nothing_public_moves_when_the_answer_does(self):
        for seed in range(10):
            a = world_mod.build(seed, hidden=(None, 0.2, 0.0, None))
            b = world_mod.build(seed, hidden=(1, 0.3, 0.2, 0))
            for fn in (world_mod.brief, world_mod.questions, world_mod.render_questions):
                self.assertEqual(fn(a), fn(b))
            self.assertEqual(assays.about({}, a), assays.about({}, b))
            for k in ("levels", "periods", "setups", "factors", "conditions", "units", "sites"):
                self.assertEqual(a[k], b[k])

    def test_questions(self):
        w = world_mod.build(5)
        q = world_mod.questions(w)
        self.assertEqual(len(q["driver"]), model.F * len(model.GATES) + 1)
        self.assertEqual(q["driver"][-1], "none")
        self.assertEqual(len(set(q["driver"])), len(q["driver"]))
        self.assertEqual([r["site"] for r in q["rates"]],
                         [w["sites"][0]] * 3 + [w["sites"][1]] * 3)
        on = [[r["setup"][c] for c in w["conditions"]] for r in q["rates"][:3]]
        self.assertEqual(sorted(map(tuple, on)), [(False, True), (True, False), (True, True)])
        skeleton = json.loads(world_mod.render_questions(w).split("```json")[1].split("```")[0])
        self.assertEqual(list(skeleton["driver"]), q["driver"])
        self.assertEqual(sum(world_mod.truth(w)["driver"].values()), 1.0)

    def test_truth_names_the_right_option_and_ignores_the_site(self):
        w = world_mod.build(3, hidden=(2, 0.1, 0.15, 1))
        truth = world_mod.truth(w)
        self.assertEqual(truth["driver"][f"{w['factors'][2]}, only with {w['conditions'][1]}"],
                         1.0)
        for r in world_mod.questions(w)["rates"]:
            on = r["setup"][w["factors"][2]] and r["setup"][w["conditions"][1]]
            self.assertAlmostEqual(truth["rates"][r["id"]], 0.25 if on else 0.1)
        rates = list(truth["rates"].values())
        self.assertEqual(rates[:3], rates[3:])

    def test_no_number_is_typed_into_a_brief(self):
        for skin, names in world_mod.SKINS.items():
            raw = names["brief"]
            raw = re.sub(r"1\s+time\s+in|1\s+credit\s+per", "", raw.replace('"periods": 10', ""))
            self.assertIsNone(re.search(r"\d", raw), (skin, re.findall(r".{20}\d.{10}", raw)))

    def test_the_brief_states_the_model_but_not_which_condition_varies(self):
        shapes = []
        for skin in SKINS:
            w = world_mod.build(3, skin=skin)
            text = world_mod.brief(w)
            self.assertNotIn("$", text)
            flat = " ".join(text.split())
            for want in (f"between {model.N_MIN} and {model.N_MAX} weeks",
                         f"each of the four, and none, about 1 time in {round(1 / model.P_NONE)}",
                         f"about 1 time in {round(1 / model.P_EVERYWHERE)}",
                         "it adds the same amount",
                         f"`survey` (credits: {assays.SURVEY_CREDITS})",
                         f"1 credit per {assays.PERIODS_PER_CREDIT} weeks, "
                         f"{assays.MIN_PERIODS} to {assays.MAX_PERIODS} weeks",
                         f"with {model.U} "):
                self.assertIn(want, flat, skin)
            for name in w["factors"] + w["conditions"] + w["sites"]:
                self.assertIn(name, text)
            for leak in ("common", "rare", "more often at"):
                self.assertNotIn(leak, flat.lower(), skin)
            other = world_mod.build(3, skin=skin, hidden=(0, 0.1, 0.1, 0))
            self.assertEqual(text, world_mod.brief(other))
            shapes.append([len(p.split(". ")) for p in text.split("\n\n")])
        self.assertEqual(shapes[0], shapes[1])


class TestAssays(unittest.TestCase):
    def test_prices(self):
        self.assertEqual(assays.price("about", {}), (0, 1))
        self.assertEqual(assays.price("survey", {"site": "x"}), (2, 1))
        self.assertEqual(assays.price("trial", {"periods": 10}), (2, 1))
        self.assertEqual(assays.price("trial", {"periods": 11}), (3, 1))

    def test_bad_requests_are_refused_with_what_is_allowed(self):
        w = world_mod.build(1)
        site, f = w["sites"][0], w["factors"][0]
        for cmd, args, says in (
                ("survey", {}, "one of"),
                ("survey", {"site": "moon"}, w["sites"][1]),
                ("trial", {"setup": {}, "periods": 10}, "unknown site"),
                ("trial", {"site": site, "setup": [f], "periods": 10}, "setup must be"),
                ("trial", {"site": site, "setup": {"x": True}, "periods": 10},
                 w["conditions"][1]),
                ("trial", {"site": site, "setup": {f: 1}, "periods": 10}, "true or false"),
                ("trial", {"site": site, "setup": {}, "periods": 4}, "periods")):
            with self.assertRaises(ValueError) as cm:
                assays.COMMANDS[cmd](args, w, ctx())
            self.assertIn(says, str(cm.exception), (cmd, args))

    def test_trials_are_paired_however_they_are_split(self):
        w = world_mod.build(9)
        args = {"site": w["sites"][1], "setup": setup_for(w, (1, 1, 0, 0, 1, 0))}
        a, b = ctx(), ctx()
        whole = assays.trial({**args, "periods": 30}, w, a)["incidents"]
        parts = sum(assays.trial({**args, "periods": n}, w, b)["incidents"] for n in (10, 20))
        self.assertEqual(whole, parts)

    def test_sites_draw_separate_streams(self):
        w = world_mod.build(9, hidden=(None, 0.3, 0.0, None))
        runs = [assays.trial({"site": s, "setup": {}, "periods": 50}, w, ctx())["incidents"]
                for s in w["sites"]]
        self.assertNotEqual(runs[0], runs[1])

    def test_trial_rates_follow_the_condition_not_the_site(self):
        w = world_mod.build(2, hidden=(0, 0.1, 0.25, 1))
        for x, want in (((1, 0, 0, 0, 0, 0), 0.1), ((1, 0, 0, 0, 0, 1), 0.35),
                        ((1, 0, 0, 0, 1, 0), 0.1)):
            for s in w["sites"]:
                c = ctx()
                got = sum(assays.trial({"site": s, "setup": setup_for(w, x), "periods": 50}, w, c)
                          ["incidents"] for _ in range(40)) / 2000
                self.assertAlmostEqual(got, want, delta=0.03, msg=(x, s))


class TestBaselines(unittest.TestCase):
    def notes(self, policy, seed=6):
        w = world_mod.build(seed)
        lab = FakeLab(w)
        spent = {"n": 0}

        def budgeted(cmd, args=None):
            c = assays.price(cmd, args or {})[0]
            if spent["n"] + c > 40:
                return {"error": "over budget"}
            r = lab(cmd, args)
            if "result" in r:
                spent["n"] += c
                r.update(credits_used=spent["n"], budget=[40, 1000])
            return r
        return w, baseline.explore(policy, budgeted)

    def test_both_spend_the_budget_on_the_same_evidence(self):
        _, oracle = self.notes("oracle")
        _, splitter = self.notes("splitter")
        self.assertEqual(oracle["records"], splitter["records"])
        self.assertEqual([r["cmd"] for r in oracle["records"][:3]], ["about", "survey", "survey"])
        per_trial = -(-baseline.TRIAL_PERIODS // assays.PERIODS_PER_CREDIT)
        trials = (40 - 2 * assays.SURVEY_CREDITS) // per_trial
        self.assertEqual(len(oracle["records"]), 3 + trials)
        sites = [r["args"]["site"] for r in oracle["records"][3:]]
        self.assertEqual(sites[::2], [sites[0]] * len(sites[::2]))
        self.assertEqual(sites[1::2], [sites[1]] * len(sites[1::2]))
        self.assertNotEqual(sites[0], sites[1])

    def test_the_oracle_forecasts_the_reference(self):
        w, notes = self.notes("oracle")
        f = baseline.forecast(notes, world_mod.questions(w))
        ref = world_mod.reference(w, notes["records"])
        for k in ref["driver"]:
            self.assertAlmostEqual(f["driver"][k], ref["driver"][k])
        for k in ref["rates"]:
            self.assertAlmostEqual(f["rates"][k], ref["rates"][k])

    def test_the_splitter_cannot_tell_the_conditions_apart(self):
        w, notes = self.notes("splitter")
        f = baseline.forecast(notes, world_mod.questions(w))
        self.assertAlmostEqual(sum(f["driver"].values()), 1.0)
        a, b = w["conditions"]
        for d in w["factors"]:
            self.assertAlmostEqual(f["driver"][f"{d}, only with {a}"],
                                   f["driver"][f"{d}, only with {b}"])

    def test_the_splitter_gives_the_sites_different_rates(self):
        w = world_mod.build(6, hidden=(0, 0.1, 0.25, world_mod.build(6)["varying"]))
        lab = FakeLab(w)
        for site in w["sites"]:
            lab("survey", {"site": site})
        notes = {"policy": "splitter", "about": assays.about({}, w), "records":
                 [{"cmd": "about", "args": {}, "result": assays.about({}, w)}] + [
                     {"cmd": r["cmd"], "args": r["args"], "result": r["result"]}
                     for r in lab.records]}
        rates = list(baseline.forecast(notes, world_mod.questions(w))["rates"].values())
        self.assertNotEqual([round(r, 6) for r in rates[:3]], [round(r, 6) for r in rates[3:]])


class TestDifficulty(unittest.TestCase):
    def test_the_shipped_worlds_are_as_hard_as_the_docs_say(self):
        from evals.lib.scenario import Scenario
        difficulty = _load("difficulty")
        got = difficulty.shipped(Scenario(TWIN))["all"]
        self.assertEqual(got["worlds"], 12)
        self.assertAlmostEqual(got["survey_loss"], SURVEY, delta=0.005)
        self.assertAlmostEqual(got["oracle_loss"], ORACLE, delta=0.005)
        self.assertAlmostEqual(got["splitter_regret"], REGRET, delta=0.005)
        doc = " ".join((TWIN.parents[1] / "SCENARIO.md").read_text().split())
        self.assertTrue(f"(The twelve shipped hunch-twin worlds: {SURVEY:.2f} and {ORACLE:.2f}; "
                        f"splitter regret {REGRET:.2f}.)" in doc,
                        "SCENARIO.md does not quote these numbers")

    def test_the_seed_is_the_one_the_rule_picks(self):
        from evals.lib.scenario import Scenario
        difficulty = _load("difficulty")
        scenario = Scenario(TWIN)
        self.assertEqual(difficulty.pick_seed(scenario), scenario.seed)


SURVEY, ORACLE, REGRET = 1.74, 1.19, 0.68


class TestThroughTheHarness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from evals.lib import runner
        from evals.lib.scenario import Scenario
        cls.scenario = Scenario(TWIN)
        cls.payload = runner.sweep(cls.scenario, arms=["splitter", "oracle"], worlds=2,
                                   out_dir=Path(tempfile.mkdtemp()) / "runs")
        cls.runs = {r["run_id"]: r for r in cls.payload["runs"]}

    def test_every_run_forecast_and_was_scored(self):
        self.assertEqual(len(self.runs), 8)
        for run_id, r in self.runs.items():
            with self.subTest(run=run_id):
                self.assertEqual(r["status"], "ok", r)
                self.assertNotIn("error", r["forecast"])
                self.assertLessEqual(r["metrics"]["credits_used"], 40)

    def test_the_oracle_has_no_regret_and_the_splitter_has(self):
        for r in self.runs.values():
            f = r["forecast"]
            if r["arm"] == "oracle":
                self.assertLess(f["driver_regret"], -math.log(1 - 0.01 * 12) + 1e-9)
                self.assertAlmostEqual(f["rate_regret"], 0, places=9)
            else:
                self.assertGreater(f["driver_regret"], 0.01)

    def test_a_skin_changes_no_score(self):
        for arm in ("splitter", "oracle"):
            for k in (0, 1):
                self.assertEqual(self.runs[f"{arm}-w{k}-coater-1"]["forecast"],
                                 self.runs[f"{arm}-w{k}-bakery-1"]["forecast"])

    def test_check_passes_the_gate(self):
        r = subprocess.run([sys.executable, str(ROOT / "evals" / "runeval.py"), "check",
                            str(TWIN)], capture_output=True, text=True, cwd=str(ROOT))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS\tgate", r.stdout)

    def test_real_agent_arms_ship_sandboxed(self):
        for name in ("bare", "with-skills", "with-skills-unprompted", "placebo"):
            arm = self.scenario.arm(name)
            self.assertIn("sandbox.sh", arm["sandbox"][1])
            self.assertIn("--model claude-opus-5-5", arm["command"][-1])


if __name__ == "__main__":
    unittest.main()
