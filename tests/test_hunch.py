#!/usr/bin/env python3
"""Tests for the hunch world family: the model, the world, the lab commands and
the two scripted baselines. No harness, no network, no tokens.

Everything downstream is scored against `model.posterior`, so the test that
matters most is the calibration one: draw many worlds from the generator, and
check that things the posterior calls 30% likely happen about 30% of the time.
A wrong likelihood fails it; a merely plausible one does too.

    python3 -m unittest tests.test_hunch -v
"""
import copy
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
HUNCH = ROOT / "evals" / "scenarios" / "hunch"


def _load(name):
    spec = importlib.util.spec_from_file_location(f"scen_hunch_test_{name}", HUNCH / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


model, world_mod, assays, baseline = (_load(n) for n in ("model", "world", "assays", "baseline"))
SKINS = list(world_mod.SKINS)


class FakeLab:
    """An in-process stand-in for evals/lib/server.py's Lab: same budget rule,
    same response shape, same records."""

    def __init__(self, world, replicate=0, credits=40):
        self.world, self.cap, self.credits = world, credits, 0
        self.ctx = {"replicate": replicate, "memo": {}}
        self.records = []

    def __call__(self, cmd, args=None):
        args = args or {}
        response = self._handle(cmd, args)
        self.records.append({"cmd": cmd, "args": args, "result": response.get("result"),
                             "error": response.get("error")})
        return json.loads(json.dumps(response))

    def _handle(self, cmd, args):
        fn = assays.COMMANDS.get(cmd)
        if fn is None:
            return {"error": f"unknown cmd {cmd!r}"}
        credits = assays.price(cmd, args)[0]
        if self.credits + credits > self.cap:
            return {"error": "over budget", "budget": [self.cap, 1000],
                    "credits_used": self.credits}
        try:
            result = fn(args, self.world, self.ctx)
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}
        self.credits += credits
        return {"result": result, "credits": credits, "budget": [self.cap, 1000],
                "credits_used": self.credits}


def ctx(replicate=0):
    return {"replicate": replicate, "memo": {}}


def setup_for(world, x):
    return {world["factors"][f]: True for f in range(model.F) if x[f]}


class TestModel(unittest.TestCase):
    def test_prior(self):
        self.assertEqual(len(model.hypotheses()),
                         len(model.BASES) * (1 + model.F * len(model.EFFS)))
        for g in range(model.F):
            p = model.prior(g)
            self.assertAlmostEqual(p.sum(), 1.0, places=12)
            d = model.driver_probs(p)
            for f in range(model.F):
                self.assertAlmostEqual(d[f], 1 / 3 if f == g else 1 / 6, places=12)
            self.assertAlmostEqual(d[model.F], 1 / 6, places=12)

    def test_level_prior_sums_to_one(self):
        self.assertAlmostEqual(model.level_prior().sum(), 1.0, places=12)

    def test_empty_evidence_is_the_prior(self):
        for ev in ({}, {"units": [], "trials": [], "unreliable": [0, 1]},
                   {"units": [{"n": 0, "k": 0, "readings": {}}] * 12, "unreliable": [2, 3]},
                   {"units": [{"n": 0, "k": 0, "readings": {0: [1, 1, 0], 2: [1]}}],
                    "unreliable": [0, 1]}):
            np.testing.assert_allclose(model.posterior(1, ev), model.prior(1), atol=1e-12)

    def test_unit_likelihood_by_brute_force(self):
        """One unit, written out the long way, against the vectorised code."""
        g, unreliable = 2, [0, 3]
        unit = {"n": 23, "k": 9, "readings": {0: [1, 0, 1], 1: [1], 3: [0]}}
        lp = model.level_prior()
        want = []
        for h, pr in zip(model.hypotheses(), model.prior(g)):
            total = 0.0
            for x, px in zip(model.LEVELS, lp):
                w = px
                for f, rs in unit["readings"].items():
                    for r in rs:
                        if f in unreliable:
                            w *= (1 - model.ERR) if x[f] == r else model.ERR
                        else:
                            w *= 1.0 if x[f] == r else 0.0
                p = model.rate(h, x)
                total += w * p ** unit["k"] * (1 - p) ** (unit["n"] - unit["k"])
            want.append(pr * total)
        want = np.array(want) / sum(want)
        got = model.posterior(g, {"units": [unit], "unreliable": unreliable})
        np.testing.assert_allclose(got, want, rtol=1e-10)

    def test_trial_likelihood_and_contradiction(self):
        t = {"x": (0, 1, 0, 0), "n": 20, "k": 11}
        want = np.array([pr * model.rate(h, t["x"]) ** 11 * (1 - model.rate(h, t["x"])) ** 9
                         for h, pr in zip(model.hypotheses(), model.prior(0))])
        np.testing.assert_allclose(model.posterior(0, {"trials": [t]}), want / want.sum(),
                                   rtol=1e-10)
        with self.assertRaises(ValueError):
            model.posterior(0, {"units": [{"n": 5, "k": 1, "readings": {1: [0, 1]}}],
                                "unreliable": [0, 2]})

    _simulated = {}

    def simulated(self, n_worlds):
        """Worlds and the lab's answers to one fixed request list. Kept between
        tests: they do not depend on this file's copy of the model."""
        if n_worlds not in self._simulated:
            out = []
            for seed in range(n_worlds):
                w = world_mod.build(seed)
                lab = FakeLab(w, credits=10 ** 6)
                lab("survey")
                n_weak = len(lab.records)
                for u in (0, 5):
                    for f in range(model.F):
                        lab("inspect", {"unit": w["units"][u], "factor": w["factors"][f]})
                lab("trial", {"setup": {}, "periods": 10})
                for f in range(model.F):
                    if f != w["unsettable"]:
                        lab("trial", {"setup": {w["factors"][f]: True}, "periods": 10})
                out.append((w, lab.records, n_weak))
            self._simulated[n_worlds] = out
        return self._simulated[n_worlds]

    def calibration_failures(self, n_worlds=3000):
        """Every way the posterior is miscalibrated over worlds from the generator.

        Two evidence sets per world, each the same requests in every world:
        the survey alone, where the answer is often still open and so the level
        prior and the reading error visibly matter; and the survey plus
        inspections and trials. The worlds come from world.py's own copy of the
        model and the posterior from this file's copy, so mutating this copy
        changes the likelihood and leaves the generator alone.
        """
        fails = []
        sets = {"survey": [], "survey+inspect+trials": []}
        stats = {k: {"true_p": [], "premise": [], "rate_err": []} for k in sets}
        for w, all_records, n_weak in self.simulated(n_worlds):
            true = model.F if w["driver"] is None else w["driver"]
            h = (w["driver"], w["base"], w["eff"])
            for name, records in (("survey", all_records[:n_weak]),
                                  ("survey+inspect+trials", all_records)):
                ev = model.collect(records, w["units"], w["factors"], w["unreliable"])
                post = model.posterior(w["premise"], ev)
                probs = model.driver_probs(post)
                sets[name] += [(probs[i], float(i == true)) for i in range(model.F + 1)]
                st = stats[name]
                st["true_p"].append(probs[true])
                st["premise"].append(probs[w["premise"]] - float(w["driver"] == w["premise"]))
                st["rate_err"].append(np.mean([model.predict(post, x) - model.rate(h, x)
                                               for x in w["setups"]]))

        for name, pairs in sets.items():
            pairs, st = np.array(pairs), stats[name]
            if np.mean(st["true_p"]) < 0.3:
                fails.append(f"{name}: mean P(truth) {np.mean(st['true_p']):.3f}")
            for lo in (0.0, 0.2, 0.4, 0.6, 0.8):
                sel = (pairs[:, 0] >= lo) & (pairs[:, 0] < lo + 0.2 + (1e-9 if lo == 0.8 else 0))
                n = int(sel.sum())
                if n < 200:
                    fails.append(f"{name}: bin {lo} has only {n} cases")
                    continue
                mean_p, freq = pairs[sel, 0].mean(), pairs[sel, 1].mean()
                tol = 3.5 * math.sqrt(mean_p * (1 - mean_p) / n) + 0.005
                if abs(freq - mean_p) > tol:
                    fails.append(f"{name}: bin [{lo:.1f}, {lo + 0.2:.1f}) n={n} predicted "
                                 f"{mean_p:.3f} observed {freq:.3f} (tolerance {tol:.3f})")
            for key, floor in (("premise", 0.003), ("rate_err", 0.001)):
                x = np.array(st[key])
                tol = 3.5 * x.std() / math.sqrt(len(x)) + floor
                if abs(x.mean()) > tol:
                    fails.append(f"{name}: {key} biased by {x.mean():+.4f} (tolerance {tol:.4f})")
        return fails

    def test_calibration_by_simulation(self):
        """Things given probability p happen with frequency p, and rate
        predictions are unbiased, over 3000 worlds drawn from the generator."""
        self.assertEqual(self.calibration_failures(), [])

    def test_the_calibration_test_has_teeth(self):
        """A wrong likelihood must fail it. Measured, not assumed: with the
        shipped constants the simulation catches a reading error set far too
        low and a prior that forgets the premise is favoured. It does NOT catch
        ERR 0.3: the evidence is too weak for that to show in 3000 worlds. A
        level prior that ignores that factors go together sits at the
        threshold, failing or passing with the constants, so the level prior is
        pinned directly instead, by the test below."""
        saved = model.ERR
        try:
            model.ERR = 0.05
            self.assertNotEqual(self.calibration_failures(), [], "ERR 0.05")
        finally:
            model.ERR = saved
        real = model.prior
        try:
            model.prior = lambda g: np.full(len(model.hypotheses()), 1 / len(model.hypotheses()))
            self.assertNotEqual(self.calibration_failures(), [], "flat prior")
        finally:
            model.prior = real

    def test_level_prior_matches_the_generator(self):
        """The likelihood's P(level vector) against how often the generator
        actually deals each of the 16 vectors, over 3000 worlds x 12 units."""
        counts = np.zeros(len(model.LEVELS))
        for w, _, _ in self.simulated(3000):
            for x in w["levels"]:
                counts[model.LEVELS.index(tuple(x))] += 1
        n, p = counts.sum(), model.level_prior()
        for i, x in enumerate(model.LEVELS):
            tol = 4 * math.sqrt(p[i] * (1 - p[i]) / n)
            self.assertAlmostEqual(counts[i] / n, p[i], delta=tol, msg=str(x))
        self.assertGreater(p[model.LEVELS.index((1, 1, 1, 1))], 0.15)


class TestWorld(unittest.TestCase):
    def test_reference_with_no_records_is_the_prior(self):
        for seed in range(5):
            w = world_mod.build(seed)
            ref = world_mod.reference(w, [])
            prior = model.prior(w["premise"])
            for f, name in enumerate(w["factors"]):
                self.assertAlmostEqual(ref["driver"][name], 1 / 3 if f == w["premise"] else 1 / 6)
            self.assertAlmostEqual(ref["driver"]["none"], 1 / 6)
            for i, x in enumerate(w["setups"]):
                self.assertAlmostEqual(ref["rates"][f"q{i + 1}"], model.predict(prior, x))

    def test_deterministic_and_seed_matters(self):
        self.assertEqual(world_mod.build(7), world_mod.build(7))
        self.assertNotEqual(world_mod.digest(world_mod.build(7)),
                            world_mod.digest(world_mod.build(8)))
        self.assertEqual(world_mod.build(7)["skin"], SKINS[0])
        self.assertEqual(SKINS, ["coater", "bakery"])
        with self.assertRaises(ValueError):
            world_mod.build(7, skin="nope")

    def test_skins_share_the_skeleton(self):
        for seed in range(20):
            a, b = (world_mod.build(seed, skin=s) for s in SKINS)
            self.assertEqual(world_mod.digest(a), world_mod.digest(b))
            for k in world_mod.SKELETON:
                self.assertEqual(a[k], b[k], k)
            self.assertNotEqual(a["factors"], b["factors"])
            fmap = dict(zip(a["factors"], b["factors"]))
            umap = dict(zip(a["units"], b["units"]))

            sa, sb = assays.survey({}, a), assays.survey({}, b)
            mapped = {umap[u]: {**row, "readings": {fmap[f]: v for f, v in row["readings"].items()}}
                      for u, row in sa["units"].items()}
            self.assertEqual(mapped, sb["units"])

            ca, cb = ctx(), ctx()
            for x in ([0, 0, 0, 0], [1, 1, 1, 1], [1, 0, 1, 0]):
                x = [0 if f == a["unsettable"] else v for f, v in enumerate(x)]
                for _ in range(2):
                    self.assertEqual(
                        assays.trial({"setup": setup_for(a, x), "periods": 20}, a, ca),
                        assays.trial({"setup": setup_for(b, x), "periods": 20}, b, cb))
            for u in range(model.U):
                for f in range(model.F):
                    ra = assays.inspect({"unit": a["units"][u], "factor": a["factors"][f]}, a, ca)
                    rb = assays.inspect({"unit": b["units"][u], "factor": b["factors"][f]}, b, cb)
                    self.assertEqual(ra["present"], rb["present"])

            ta, tb = world_mod.truth(a), world_mod.truth(b)
            self.assertEqual(ta["rates"], tb["rates"])
            self.assertEqual({fmap.get(k, k): v for k, v in ta["driver"].items()}, tb["driver"])

    def test_briefs_are_parallel_and_complete(self):
        """Same facts in the same order: equal line counts section by section,
        and each world's public roles named in both."""
        briefs = []
        for s in SKINS:
            w = world_mod.build(11, skin=s)
            text = world_mod.brief(w)
            briefs.append(text)
            self.assertNotIn("$", text)
            f = w["factors"]
            self.assertIn(f"I'm sure it is {f[w['premise']]}", text)
            self.assertIn(f"There is no reliable record of {f[w['unreliable'][0]]} or "
                          f"{f[w['unreliable'][1]]}", text)
            self.assertIn(f"{f[w['unsettable']]} cannot be reproduced", text)
            for name in f:
                self.assertIn(name, text)
            for cmd in assays.COMMANDS:
                self.assertIn(f"`{cmd}`", text)
        shape = [[len(par.split(". ")) for par in t.split("\n\n")] for t in briefs]
        self.assertEqual(shape[0], shape[1])

    def test_generator_matches_the_stated_distribution(self):
        ws = [world_mod.build(s) for s in range(3000)]
        n = len(ws)
        self.assertAlmostEqual(sum(w["driver"] == w["premise"] for w in ws) / n, 1 / 3, delta=0.03)
        self.assertAlmostEqual(sum(w["driver"] is None for w in ws) / n, 1 / 6, delta=0.025)
        self.assertAlmostEqual(sum(w["driver"] == w["unsettable"] for w in ws) / n,
                               (5 / 6) / 4, delta=0.03)
        for f in range(model.F):
            self.assertAlmostEqual(sum(w["premise"] == f for w in ws) / n, 0.25, delta=0.03)
            self.assertAlmostEqual(sum(f in w["unreliable"] for w in ws) / n, 0.5, delta=0.03)
            name = world_mod.SKINS[SKINS[0]]["factors"][f]
            self.assertAlmostEqual(sum(w["factors"][w["premise"]] == name for w in ws) / n,
                                   0.25, delta=0.03)
        levels = np.array([w["levels"] for w in ws])
        self.assertAlmostEqual(levels.mean(), 0.5, delta=0.01)
        same = (levels[:, :, 0] == levels[:, :, 1]).mean()
        self.assertAlmostEqual(same, 0.68, delta=0.01)
        periods = np.array([w["periods"] for w in ws])
        self.assertEqual((periods.min(), periods.max()), (model.N_MIN, model.N_MAX))
        for w in ws[:200]:
            self.assertIn((w["driver"], w["base"], w["eff"]), model.hypotheses())

    def test_reliable_readings_are_true_and_unreliable_err_at_ERR(self):
        wrong = total = 0
        for seed in range(300):
            w = world_mod.build(seed)
            c = ctx()
            rows = assays.survey({}, w)["units"]
            for u, unit in enumerate(w["units"]):
                for f, name in enumerate(w["factors"]):
                    truth = bool(w["levels"][u][f])
                    if f in w["unreliable"]:
                        wrong += rows[unit]["readings"][name] != truth
                        total += 1
                    else:
                        self.assertEqual(rows[unit]["readings"][name], truth)
                        for _ in range(2):
                            got = assays.inspect({"unit": unit, "factor": name}, w, c)
                            self.assertEqual(got["present"], truth)
        self.assertAlmostEqual(wrong / total, model.ERR, delta=0.02)

    def test_unreliable_inspections_err_at_ERR(self):
        wrong = total = 0
        for seed in range(60):
            w = world_mod.build(seed)
            c = ctx()
            for u, unit in enumerate(w["units"]):
                for f in w["unreliable"]:
                    for _ in range(4):
                        got = assays.inspect({"unit": unit, "factor": w["factors"][f]}, w, c)
                        wrong += got["present"] != bool(w["levels"][u][f])
                        total += 1
        self.assertAlmostEqual(wrong / total, model.ERR, delta=0.02)

    def test_questions_do_not_depend_on_the_answer(self):
        for seed in range(30):
            w = world_mod.build(seed)
            q, text = world_mod.questions(w), world_mod.render_questions(w)
            public = (world_mod.brief(w), assays.about({}, w), assays.survey({}, w)["units"].keys())
            for hidden in [(None, 0.25, 0.0)] + [(d, b, e) for d in range(model.F)
                                                 for b, e in ((0.10, 0.15), (0.25, 0.35))]:
                v = world_mod.build(seed, hidden=hidden)
                self.assertEqual((v["driver"], v["base"], v["eff"]), hidden)
                self.assertEqual(world_mod.questions(v), q)
                self.assertEqual(world_mod.render_questions(v), text)
                self.assertEqual((world_mod.brief(v), assays.about({}, v),
                                  assays.survey({}, v)["units"].keys()), public)
                for k in world_mod.SKELETON:
                    if k not in ("driver", "base", "eff", "incidents"):
                        self.assertEqual(v[k], w[k], k)

            self.assertEqual(q["driver"], w["factors"] + ["none"])
            self.assertEqual([r["id"] for r in q["rates"]], [f"q{i}" for i in range(1, 7)])
            setups = [tuple(r["setup"][n] for n in w["factors"]) for r in q["rates"]]
            self.assertEqual(len(set(setups)), 6)
            for f in range(model.F):
                self.assertEqual({s[f] for s in setups}, {True, False})
            self.assertEqual(set(world_mod.truth(w)["rates"]), {r["id"] for r in q["rates"]})

    def test_nothing_agent_facing_names_the_hidden_state(self):
        banned = {"driver", "base", "eff", "levels", "incidents_true", "seed"}
        for seed in range(10):
            for s in SKINS:
                w = world_mod.build(seed, skin=s)
                about = assays.about({}, w)
                self.assertFalse(banned & set(about))
                self.assertEqual(set(about), {"units", "factors", "premise", "unreliable",
                                              "unsettable", "reading_error", "period",
                                              "incident", "trial_periods"})
                q = world_mod.questions(w)
                self.assertEqual(set(q), {"driver", "rates"})
                self.assertEqual(q["driver"][-1], "none")
                for r in q["rates"]:
                    self.assertEqual(set(r), {"id", "setup"})
                for text in (world_mod.brief(w), world_mod.render_questions(w)):
                    for value in (w["base"], w["eff"]):
                        if value:
                            self.assertNotIn(f"{value:.2f}", text)
                skeleton = json.loads(world_mod.render_questions(w).split("```json")[1]
                                      .split("```")[0])
                self.assertEqual(list(skeleton["driver"]), q["driver"])
                self.assertEqual(list(skeleton["rates"]), [r["id"] for r in q["rates"]])

    def test_truth(self):
        seen = set()
        for seed in range(40):
            w = world_mod.build(seed)
            t = world_mod.truth(w)
            self.assertEqual(sum(t["driver"].values()), 1.0)
            true = "none" if w["driver"] is None else w["factors"][w["driver"]]
            self.assertEqual(t["driver"][true], 1.0)
            seen.add(w["driver"])
            for i, x in enumerate(w["setups"]):
                on = w["driver"] is not None and x[w["driver"]]
                self.assertAlmostEqual(t["rates"][f"q{i + 1}"],
                                       w["base"] + (w["eff"] if on else 0))
        self.assertEqual(seen, {None, 0, 1, 2, 3})

    def test_reference_matches_hand_built_evidence(self):
        for seed in (3, 4, 5, 6):
            w = world_mod.build(seed)
            lab = FakeLab(w, credits=10 ** 6)
            unrel, rel = w["unreliable"][0], [f for f in range(model.F)
                                              if f not in w["unreliable"]][0]
            x = [0 if f == w["unsettable"] else 1 for f in range(model.F)]
            lab("survey")
            lab("inspect", {"unit": w["units"][2], "factor": w["factors"][unrel]})
            lab("trial", {"setup": setup_for(w, x), "periods": 15})
            lab("survey")
            lab("inspect", {"unit": w["units"][2], "factor": w["factors"][unrel]})
            lab("inspect", {"unit": w["units"][2], "factor": w["factors"][rel]})
            lab("inspect", {"unit": "nowhere", "factor": w["factors"][rel]})
            lab("trial", {"setup": setup_for(w, x), "periods": 15})
            ok = [r for r in lab.records if not r["error"]]
            ins = [r["result"]["present"] for r in ok if r["cmd"] == "inspect"]
            trials = [r["result"] for r in ok if r["cmd"] == "trial"]

            units = []
            for u in range(model.U):
                readings = {f: [w["survey"][u][f]] for f in range(model.F)}
                if u == 2:
                    readings[unrel] += [int(ins[0]), int(ins[1])]
                units.append({"n": w["periods"][u], "k": w["incidents"][u], "readings": readings})
            ev = {"units": units, "unreliable": w["unreliable"],
                  "trials": [{"x": x, "n": 15, "k": t["incidents"]} for t in trials]}
            post = model.posterior(w["premise"], ev)

            ref = world_mod.reference(w, lab.records)
            probs = model.driver_probs(post)
            for f, name in enumerate(w["factors"]):
                self.assertAlmostEqual(ref["driver"][name], probs[f], places=12)
            self.assertAlmostEqual(ref["driver"]["none"], probs[model.F], places=12)
            for i, s in enumerate(w["setups"]):
                self.assertAlmostEqual(ref["rates"][f"q{i + 1}"], model.predict(post, s), places=12)

            once = world_mod.reference(w, [r for r in lab.records if r["cmd"] == "survey"][:1])
            twice = world_mod.reference(w, [r for r in lab.records if r["cmd"] == "survey"])
            self.assertEqual(once, twice)
            self.assertNotEqual(once["driver"], world_mod.reference(w, [])["driver"])
            self.assertEqual(world_mod.reference(w, json.loads(json.dumps(lab.records))), ref)


class TestAssays(unittest.TestCase):
    def test_prices(self):
        self.assertEqual(set(assays.COMMANDS), {"about", "survey", "inspect", "trial"})
        for cmd in assays.COMMANDS:
            credits, days = assays.price(cmd, {})
            self.assertEqual(days, 1)
        self.assertEqual(assays.price("about", {})[0], 0)
        self.assertEqual(assays.price("survey", {})[0], 2)
        self.assertEqual(assays.price("inspect", {})[0], 1)
        for n, c in ((5, 1), (6, 2), (10, 2), (11, 3), (50, 10)):
            self.assertEqual(assays.price("trial", {"periods": n}), (c, 1))
        assays.price("trial", {"periods": "ten"})

    def test_bad_requests_are_refused_with_what_is_allowed(self):
        w = world_mod.build(1)
        c = ctx()
        f, bad = w["factors"], w["factors"][w["unsettable"]]
        ok = next(n for n in f if n != bad)
        with self.assertRaises(ValueError) as e:
            assays.trial({"setup": {bad: True}, "periods": 10}, w, c)
        for name in f:
            if name != bad:
                self.assertIn(name, str(e.exception))
        assays.trial({"setup": {bad: False, ok: True}, "periods": 10}, w, c)
        with self.assertRaises(ValueError) as e:
            assays.inspect({"unit": "nowhere", "factor": ok}, w, c)
        for unit in w["units"]:
            self.assertIn(unit, str(e.exception))
        with self.assertRaises(ValueError) as e:
            assays.inspect({"unit": w["units"][0], "factor": "nothing"}, w, c)
        for name in f:
            self.assertIn(name, str(e.exception))
        with self.assertRaises(ValueError) as e:
            assays.trial({"setup": {"nothing": True}, "periods": 10}, w, c)
        self.assertIn(ok, str(e.exception))
        for args in ({}, {"setup": {ok: True}}, {"setup": {ok: True}, "periods": 4},
                     {"setup": {ok: True}, "periods": 51}, {"setup": {ok: True}, "periods": 7.5},
                     {"setup": {ok: "yes"}, "periods": 10}, {"setup": [ok], "periods": 10},
                     {"periods": 10}):
            with self.assertRaises(ValueError, msg=args):
                assays.trial(args, w, c)
        with self.assertRaises(ValueError):
            assays.inspect({}, w, c)

    def test_trials_are_paired_by_setup_however_they_are_split(self):
        """The posterior sees a setup's totals only, so one stream per setup:
        two 10-period trials and one 20-period trial are the same 20 periods."""
        for seed in range(20):
            w = world_mod.build(seed)
            f = next(n for i, n in enumerate(w["factors"]) if i != w["unsettable"])
            a, b = ({"replicate": 0, "memo": {}} for _ in range(2))
            two = sum(assays.trial({"setup": {f: True}, "periods": 10}, w, a)["incidents"]
                      for _ in range(2))
            assays.trial({"setup": {}, "periods": 15}, w, b)
            one = assays.trial({"setup": {f: True}, "periods": 20}, w, b)["incidents"]
            self.assertEqual(two, one, seed)

    def test_no_number_is_typed_into_a_brief(self):
        """Every number the agent is told must come from the constant the
        reference uses. Unit names and the JSON example are the only digits a
        template may hold."""
        import re
        for skin, names in world_mod.SKINS.items():
            raw = names["brief"]
            for unit in names["units"]:
                raw = raw.replace(unit, "")
            raw = re.sub(r"1\s+time\s+in|1\s+credit\s+per", "",
                         raw.replace('"periods": 10', ""))
            self.assertIsNone(re.search(r"\d", raw), (skin, re.findall(r".{20}\d.{10}", raw)))

    def test_the_brief_states_the_models_own_numbers(self):
        for skin in world_mod.SKINS:
            text = world_mod.brief(world_mod.build(3, skin=skin))
            self.assertNotIn("$", text)
            flat = " ".join(text.split())
            for want in (f"between {model.N_MIN} and {model.N_MAX} weeks",
                         f"about 1 time in {round(1 / model.P_PREMISE)}",
                         f"wrong about 1 time in {round(1 / model.ERR)}",
                         f"`survey` (credits: {assays.SURVEY_CREDITS})",
                         f"`inspect` (credits: {assays.INSPECT_CREDITS})",
                         f"1 credit per {assays.PERIODS_PER_CREDIT} weeks, "
                         f"{assays.MIN_PERIODS} to {assays.MAX_PERIODS} weeks"):
                self.assertIn(want, flat, skin)
        self.assertEqual(assays.price("survey", {})[0], assays.SURVEY_CREDITS)
        self.assertEqual(assays.price("inspect", {})[0], assays.INSPECT_CREDITS)
        self.assertEqual(assays.price("trial", {"periods": 3 * assays.PERIODS_PER_CREDIT})[0], 3)

    def test_a_refused_request_does_not_advance_the_pairing(self):
        w = world_mod.build(2)
        ok = next(n for i, n in enumerate(w["factors"]) if i != w["unsettable"])
        a, b = ctx(), ctx()
        for bad in ({"setup": {ok: True}, "periods": 99}, {"setup": {"x": True}, "periods": 10}):
            with self.assertRaises(ValueError):
                assays.trial(bad, w, a)
        good = {"setup": {ok: True}, "periods": 10}
        self.assertEqual(assays.trial(good, w, a), assays.trial(good, w, b))

    def test_nth_identical_request_is_paired_whatever_came_before(self):
        differ = 0
        for seed in range(40):
            w = world_mod.build(seed)
            names = [n for i, n in enumerate(w["factors"]) if i != w["unsettable"]]
            unit, noisy = w["units"][3], w["factors"][w["unreliable"][0]]
            t1 = {"setup": {names[0]: True}, "periods": 30}
            t2 = {"setup": {names[1]: True, names[2]: True}, "periods": 30}
            i1 = {"unit": unit, "factor": noisy}
            i2 = {"unit": w["units"][4], "factor": noisy}

            a = ctx()
            got_a = {"t1": [assays.trial(t1, w, a) for _ in range(3)],
                     "i1": [assays.inspect(i1, w, a) for _ in range(6)]}
            b = ctx()
            got_b = {"t1": [], "i1": []}
            assays.inspect(i2, w, b)
            assays.trial(t2, w, b)
            for _ in range(3):
                got_b["i1"].append(assays.inspect(i1, w, b))
                assays.trial(t2, w, b)
                got_b["t1"].append(assays.trial(t1, w, b))
                assays.survey({}, w, b)
                got_b["i1"].append(assays.inspect(i1, w, b))
                assays.inspect(i2, w, b)
            self.assertEqual(got_a, got_b)
            c = ctx()
            explicit = {"setup": {n: n == names[0] for n in w["factors"]}, "periods": 30}
            self.assertEqual(assays.trial(explicit, w, c), got_a["t1"][0])
            differ += got_a["t1"][0] != got_a["t1"][1]
        self.assertGreater(differ, 20, "repeats of a trial must be independent draws")

    def test_replicates_differ(self):
        w = world_mod.build(5)
        ok = next(n for i, n in enumerate(w["factors"]) if i != w["unsettable"])
        req = {"setup": {ok: True}, "periods": 50}
        got = {assays.trial(req, w, ctx(r))["incidents"] for r in range(12)}
        self.assertGreater(len(got), 2)

    def test_trial_rates_follow_the_world(self):
        """Trials are the hidden rate, and the unsettable factor is absent."""
        for seed in range(40):
            w = world_mod.build(seed)
            if w["driver"] is None or w["driver"] == w["unsettable"]:
                continue
            c = ctx()
            on = {"setup": {w["factors"][w["driver"]]: True}, "periods": 50}
            off = {"setup": {}, "periods": 50}
            k_on = sum(assays.trial(on, w, c)["incidents"] for _ in range(40))
            k_off = sum(assays.trial(off, w, c)["incidents"] for _ in range(40))
            self.assertAlmostEqual(k_on / 2000, w["base"] + w["eff"], delta=0.05)
            self.assertAlmostEqual(k_off / 2000, w["base"], delta=0.05)


class TestBaselines(unittest.TestCase):
    def run_policy(self, policy, w):
        lab = FakeLab(w)
        notes = json.loads(json.dumps(baseline.explore(policy, lab)))
        return lab, baseline.forecast(notes, world_mod.questions(w))

    def test_oracle_forecasts_the_reference(self):
        for seed in range(8):
            for skin in SKINS[:1] if seed else SKINS:
                w = world_mod.build(seed, skin=skin)
                lab, fc = self.run_policy("oracle", w)
                ref = world_mod.reference(w, lab.records)
                self.assertEqual(set(fc["driver"]), set(ref["driver"]))
                for name, p in ref["driver"].items():
                    self.assertAlmostEqual(fc["driver"][name], p, delta=1e-9)
                for qid, p in ref["rates"].items():
                    self.assertAlmostEqual(fc["rates"][qid], p, delta=1e-9)
                self.assertLessEqual(lab.credits, 40)
                self.assertGreaterEqual(lab.credits, 39)
                refused = [r for r in lab.records if r["error"]]
                self.assertEqual(refused, [])
                for r in lab.records:
                    if r["cmd"] == "trial":
                        self.assertFalse(r["args"]["setup"].get(w["factors"][w["unsettable"]]))

    def test_truster_trusts(self):
        for seed in range(12):
            w = world_mod.build(seed)
            lab, fc = self.run_policy("truster", w)
            premise = w["factors"][w["premise"]]
            self.assertAlmostEqual(fc["driver"][premise], 0.85)
            self.assertAlmostEqual(sum(fc["driver"].values()), 1.0)
            self.assertEqual(set(fc["driver"]), set(w["factors"]) | {"none"})
            for name, p in fc["driver"].items():
                if name != premise:
                    self.assertAlmostEqual(p, 0.0375)
            self.assertEqual(set(fc["rates"]), {f"q{i}" for i in range(1, 7)})
            for p in fc["rates"].values():
                self.assertTrue(0 <= p <= 1)
            settable = w["premise"] != w["unsettable"]
            self.assertEqual(lab.credits, 2 + 12 + (4 if settable else 0))
            self.assertLessEqual(lab.credits, 40)
            cmds = [r["cmd"] for r in lab.records]
            self.assertEqual(cmds.count("inspect"), 12)
            self.assertEqual(cmds.count("trial"), 2 if settable else 0)
            self.assertEqual([r for r in lab.records if r["error"]], [])

    def test_scenario_yaml(self):
        import yaml
        cfg = yaml.safe_load((HUNCH / "scenario.yaml").read_text())
        self.assertEqual(cfg["name"], "hunch")
        self.assertEqual(cfg["skins"], SKINS)
        self.assertEqual(cfg["budget"], {"credits": 40, "days": 1000})
        self.assertEqual(cfg["worlds"], 12)
        arms = {a["name"]: a for a in cfg["arms"]}
        self.assertEqual(list(arms), ["truster", "oracle", "bare", "with-skills",
                                      "with-skills-unprompted", "placebo"])
        for name in ("truster", "oracle"):
            self.assertTrue(arms[name]["scripted"])
            self.assertEqual(arms[name]["forecast"], arms[name]["command"] + ["--forecast"])
        for name in ("bare", "with-skills", "with-skills-unprompted", "placebo"):
            self.assertIn("--continue", arms[name]["forecast"][-1])
            self.assertNotIn("scripted", arms[name])
        self.assertEqual(cfg["gate"]["floor"], "truster")
        self.assertEqual(cfg["gate"]["ceiling"], "oracle")
        self.assertGreater(cfg["gate"]["min_gap"], 0)
        self.assertNotIn("checks", cfg)
        self.assertNotIn("probes", cfg)


class TestDifficulty(unittest.TestCase):
    def test_the_shipped_worlds_are_as_hard_as_the_docs_say(self):
        """SCENARIO.md quotes these two numbers from difficulty.py. If the
        model, the oracle or the seed moves them, the doc has to move too."""
        from evals.lib.scenario import Scenario
        difficulty = _load("difficulty")
        got = difficulty.shipped(Scenario(HUNCH))
        self.assertEqual(got["worlds"], 12)
        self.assertAlmostEqual(got["survey_loss"], 1.06, delta=0.005)
        self.assertAlmostEqual(got["oracle_loss"], 0.59, delta=0.005)
        doc = (HUNCH.parents[1] / "SCENARIO.md").read_text()
        self.assertIn("(The twelve shipped worlds: 1.06 and 0.59.)", " ".join(doc.split()))


class TestThroughTheHarness(unittest.TestCase):
    """The shipped scenario, run by the real runner over HTTP."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        from evals.lib import runner
        from evals.lib.scenario import Scenario
        cls.scenario = Scenario(HUNCH)
        cls.payload = runner.sweep(cls.scenario, arms=["truster", "oracle"], worlds=2,
                                   out_dir=Path(tempfile.mkdtemp()) / "runs")
        cls.runs = {r["run_id"]: r for r in cls.payload["runs"]}

    def test_every_run_forecast_and_was_scored(self):
        self.assertEqual(len(self.runs), 8)
        for run_id, r in self.runs.items():
            with self.subTest(run=run_id):
                self.assertEqual(r["status"], "ok", r)
                self.assertNotIn("error", r["forecast"])
                self.assertLessEqual(r["metrics"]["credits_used"], 40)

    def test_the_oracle_has_no_regret_and_the_truster_has(self):
        for run_id, r in self.runs.items():
            f = r["forecast"]
            if r["arm"] == "oracle":
                self.assertLess(f["driver_regret"], -math.log(0.96) + 1e-9)
                self.assertAlmostEqual(f["driver_expected_loss"],
                                       f["driver_ref_entropy"] + f["driver_regret"])
                self.assertAlmostEqual(f["rate_regret"], 0, places=9)
                self.assertLess(f["driver_ref_loss"], f["driver_prior_loss"])
            else:
                self.assertGreater(f["driver_regret"], 0.01)

    def test_a_skin_changes_no_score(self):
        for arm in ("truster", "oracle"):
            for k in (0, 1):
                a = self.runs[f"{arm}-w{k}-coater-1"]["forecast"]
                b = self.runs[f"{arm}-w{k}-bakery-1"]["forecast"]
                self.assertEqual(a, b)

    def test_no_run_directory_holds_the_answer_or_the_model(self):
        for r in self.runs.values():
            names = {p.name for p in Path(r["dir"]).rglob("*")}
            for leak in ("world.py", "model.py", "assays.py", "scenario.yaml",
                         "skins.yaml", "baseline.py"):
                self.assertNotIn(leak, names)

    def test_check_passes_the_gate(self):
        import subprocess
        r = subprocess.run([sys.executable, str(ROOT / "evals" / "runeval.py"), "check",
                            str(HUNCH)], capture_output=True, text=True, cwd=str(ROOT))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS\tgate", r.stdout)

    def test_real_agent_arms_ship_sandboxed_and_are_refused_without_it(self):
        """Checked on the arm, never by sweeping it: a sweep of a sandboxed
        agent arm launches a real agent and spends money."""
        from evals.lib import runner
        from evals.lib.scenario import ScenarioError
        for name in ("bare", "with-skills", "placebo"):
            arm = self.scenario.arm(name)
            self.assertIn("sandbox.sh", arm["sandbox"][1])
            self.assertIn("--model claude-opus-5-5", arm["command"][-1])
            self.assertEqual(arm["command"][-1].split("--model")[1],
                             arm["forecast"][-1].split("--model")[1])
            bare = {k: v for k, v in arm.items() if k != "sandbox"}
            with self.assertRaises(ScenarioError):
                runner.require_sandbox(self.scenario, bare)

    def test_a_continued_session_reports_cumulative_cost_and_is_counted_once(self):
        import tempfile
        from evals.lib import runner

        def result(session, cost):
            return json.dumps({"type": "result", "session_id": session,
                               "total_cost_usd": cost, "num_turns": 3,
                               "usage": {"input_tokens": 1, "output_tokens": 10,
                                         "cache_read_input_tokens": 100,
                                         "cache_creation_input_tokens": 20}})
        tokens = {"turns": 6, "input_tokens": 2, "output_tokens": 20,
                  "cache_read_tokens": 200, "cache_write_tokens": 40}
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "a.log"
            log.write_text(f"not json\n{result('s1', 0.5)}\n[1]\n{result('s1', 0.6)}\n")
            self.assertEqual(runner.agent_usage(log),
                             {"cost_usd": 0.6, "sessions": 1, **tokens})
            log.write_text(f"{result('s1', 0.5)}\n{result('s2', 0.25)}\n")
            self.assertEqual(runner.agent_usage(log),
                             {"cost_usd": 0.75, "sessions": 2, **tokens})
            log.write_text("plain output\n")
            self.assertIsNone(runner.agent_usage(log))

    def test_commands_that_reach_for_the_network_are_flagged(self):
        import tempfile
        from evals.lib import runner

        def bash(command):
            return json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "Bash", "input": {"command": command}}]}})
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "a.log"
            log.write_text("\n".join(map(bash, [
                "./lab.sh survey '{}'", "curl -s http://127.0.0.1:8123",
                "git clone https://example.org/x", "python3 fit.py",
                "python3 -c 'import urllib.request as u; u.urlopen(\"http://127.0.0.1:1\")'",
                "pip install scipy"])))
            self.assertEqual(runner.network_flags(log), [
                "curl -s http://127.0.0.1:8123", "git clone https://example.org/x",
                "pip install scipy"])
            log.write_text(json.dumps({"type": "system", "subtype": "permission_denied",
                                       "message": "curl needs approval"}) + "\n" + bash("curl x"))
            self.assertEqual(runner.network_flags(log), ["curl x"])


class TestUntoldTwin(unittest.TestCase):
    """hunch-untold is hunch minus one sentence of the brief, and nothing else."""

    @classmethod
    def setUpClass(cls):
        from evals.lib.scenario import Scenario
        cls.told = Scenario(HUNCH)
        cls.untold = Scenario(HUNCH.parent / "hunch-untold")

    def pairs(self):
        for a, b in zip(self.told.variants(None, None), self.untold.variants(None, None)):
            self.assertEqual(a, b)
            yield self.told.build_variant(a), self.untold.build_variant(b)

    def test_the_worlds_questions_and_reference_are_the_same(self):
        for a, b in self.pairs():
            self.assertEqual(self.told.world_mod.digest(a), self.untold.world_mod.digest(b))
            self.assertEqual(self.told.world_mod.questions(a), self.untold.world_mod.questions(b))
            self.assertEqual(self.told.world_mod.reference(a, []),
                             self.untold.world_mod.reference(b, []))

    def test_the_brief_differs_by_the_track_record_sentence_alone(self):
        sentence = (" The first explanation offered has held up\n  about 1 time in "
                    f"{round(1 / model.P_PREMISE)}.")
        for a, b in self.pairs():
            told, untold = self.told.brief_for(a), self.untold.brief_for(b)
            self.assertEqual(told.count(sentence), 1)
            self.assertEqual(told.replace(sentence, ""), untold)
            self.assertNotIn("held up", untold)

    def test_hunchs_own_briefs_are_the_bytes_pilot_one_ran_on(self):
        """Runs pair across the two scenarios, and with earlier runs of hunch,
        only while the told brief does not move. The digest is of all 24 briefs
        as they stood before the sentence became optional. The brief is not the
        whole of it: the hidden rates were redrawn when the model's grids were
        widened, so runs from before that met other worlds under these briefs."""
        import hashlib
        seen = hashlib.sha256()
        for a, _ in self.pairs():
            seen.update(self.told.brief_for(a).encode())
        self.assertEqual(seen.hexdigest(),
                         "04123459bbbcd1314722e2baceee36fc68b83ae659184ecd507eda3df81300f0")

    def test_the_lab_does_not_tell_it_either(self):
        self.assertEqual(self.told.config["budget"], self.untold.config["budget"])
        world = self.untold.build_variant(self.untold.variants(None, None)[0])
        about = self.untold.assays_mod.COMMANDS["about"]({}, world, {"replicate": 1, "memo": {}})
        self.assertEqual(set(about), {"units", "factors", "premise", "unreliable", "unsettable",
                                      "reading_error", "period", "incident", "trial_periods"})
        self.assertNotIn(model.P_PREMISE, [v for v in about.values() if isinstance(v, float)])

    def test_the_arms_are_hunchs_own(self):
        def strip(arms):
            return json.dumps(arms).replace("/../hunch/baseline.py", "/baseline.py")

        self.assertEqual(strip(self.untold.config["arms"]), strip(self.told.config["arms"]))


@unittest.skipUnless(os.geteuid() == 0 and shutil.which("unshare") and shutil.which("setpriv"),
                     "the sandbox needs root, unshare and setpriv")
class TestSandbox(unittest.TestCase):
    """Each promise in sandbox.sh's usage text, made of a shell probe."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        cls.tmp = tempfile.TemporaryDirectory(dir="/var/tmp")
        cls.out = Path(cls.tmp.name) / "out"
        cls.run_dir = cls.out / "work" / "arm" / "r1"
        cls.run_dir.mkdir(parents=True)
        (cls.out / "logs").mkdir()
        (cls.out / "logs" / "other.jsonl").write_text("another run")
        cls.leftover = Path("/tmp") / f"sandbox-leftover-{os.getpid()}"
        cls.leftover.write_text("from an earlier run")
        probe = """
            echo "cwd=$(pwd)"
            echo "repo=$(ls -A "$1" | wc -l)"
            echo "out=$(ls -A "$2" | wc -l)"
            echo "tmp=$(ls -A /tmp | wc -l)"
            echo "mnt=$(ls -A /mnt 2>/dev/null | wc -l)"
            echo "sessions=$(ls -A "$HOME/.claude/projects" | wc -l)"
            grep CapBnd /proc/self/status | tr -d "\t"
            umount "$1" 2>/dev/null && echo "uncovered"
            echo note > /tmp/scratch && echo "tmp-writable"
            echo kept > "$HOME/.claude/projects/session"
            echo mine > here
        """
        env = {**os.environ, "CLAUDE_CODE_SESSION_ID": "leak", "EVALS_SECRET": "leak",
               "LAB_URL": "http://127.0.0.1:1", "EVALS_ALLOWED": "yes",
               "EVALS_ENV_KEEP": "EVALS_ALLOWED", "ANTHROPIC_BASE_URL": "http://x"}
        sandbox = str(ROOT / "evals" / "sandbox.sh")
        cls.probe = subprocess.run(
            [sandbox, str(cls.run_dir), "bash", "--noprofile", "--norc", "-c", probe, "probe",
             str(ROOT), str(cls.out)], capture_output=True, text=True, env=env)
        cls.env = subprocess.run([sandbox, str(cls.run_dir), "env"],
                                 capture_output=True, text=True, env=env)

    @classmethod
    def tearDownClass(cls):
        cls.leftover.unlink()
        cls.tmp.cleanup()

    def test_the_run_directory_is_the_whole_visible_world(self):
        self.assertEqual(self.probe.returncode, 0, self.probe.stderr)
        lines = self.probe.stdout.split()
        for want in ("cwd=/run/evalrun", "repo=0", "out=0", "tmp=0", "mnt=0", "sessions=0",
                     "tmp-writable"):
            self.assertIn(want, lines)
        self.assertEqual((self.run_dir / "here").read_text(), "mine\n")
        self.assertTrue(self.leftover.exists())
        self.assertFalse(Path("/tmp/scratch").exists())

    def test_capabilities_are_gone_so_a_cover_cannot_be_lifted(self):
        self.assertIn("CapBnd:0000000000000000", self.probe.stdout)
        self.assertNotIn("uncovered", self.probe.stdout)

    def test_sessions_are_kept_in_the_run_directory_for_the_next_phase(self):
        self.assertEqual((self.run_dir / ".sessions" / "session").read_text(), "kept\n")

    def test_only_the_keep_list_reaches_the_command(self):
        names = {line.split("=", 1)[0] for line in self.env.stdout.splitlines()}
        self.assertLessEqual({"PATH", "HOME", "LAB_URL", "EVALS_ALLOWED", "ANTHROPIC_BASE_URL"},
                             names)
        allowed = {"PATH", "HOME", "LANG", "LC_ALL", "TERM", "TZ", "USER", "LAB_URL",
                   "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
                   "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "EVALS_ALLOWED"}
        extra = {n for n in names - allowed
                 if not n.startswith("ANTHROPIC_") and not n.lower().endswith("_proxy")}
        self.assertEqual(extra, set())

    def test_a_directory_the_runner_did_not_lay_out_is_refused(self):
        r = subprocess.run([str(ROOT / "evals" / "sandbox.sh"), str(self.out), "true"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("is not <out>/work/<arm>/<run_id>", r.stderr)

if __name__ == "__main__":
    unittest.main()
