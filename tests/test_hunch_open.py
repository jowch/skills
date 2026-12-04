"""hunch-open: no stated budget, a hidden limit, and the measures of order."""
import importlib.util
import math
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evals.lib import runner  # noqa: E402
from evals.lib.scenario import Scenario, ScenarioError  # noqa: E402
from evals.lib import metrics  # noqa: E402
from evals.lib.server import AT_LIMIT, Lab  # noqa: E402

SCENARIOS = ROOT / "evals" / "scenarios"


def _discipline():
    spec = importlib.util.spec_from_file_location(
        "hunch_open_discipline_test", SCENARIOS / "hunch-open" / "discipline.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ask(lab, cmd, args=None):
    return lab.handle({"cmd": cmd, "args": args or {}})[0]


class TestHiddenLimit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.open = Scenario(SCENARIOS / "hunch-open")
        cls.hunch = Scenario(SCENARIOS / "hunch")
        cls.worlds = [cls.open.build_variant(v) for v in cls.open.variants(None, None)]

    def test_no_response_names_the_limit(self):
        for world in self.worlds[:6]:
            lab = Lab(self.open, world, "t")
            cap = self.open.world_mod.cap(world)
            seen = [ask(lab, "about"), ask(lab, "survey")]
            while "error" not in seen[-1]:
                seen.append(ask(lab, "trial", {"setup": {}, "periods": 5}))
            for response in seen:
                self.assertNotIn("budget", response)
                self.assertLessEqual(set(response) - {"result", "error"},
                                     {"credits", "days", "credits_used", "days_used", "calls"})
            self.assertEqual(seen[-1]["error"], AT_LIMIT)
            self.assertLessEqual(seen[-1]["credits_used"], cap)

    def test_the_request_that_would_pass_the_limit_is_refused_and_closes_the_lab(self):
        for world in self.worlds:
            cap = self.open.world_mod.cap(world)
            lab = Lab(self.open, world, "t")
            ask(lab, "survey")
            while lab.credits + 10 <= cap - 5:
                self.assertNotIn("error", ask(lab, "trial", {"setup": {}, "periods": 50}))
            before = lab.credits
            self.assertEqual(before, cap - 8)
            over = ask(lab, "trial", {"setup": {}, "periods": 50})
            self.assertEqual(over["error"], AT_LIMIT)
            self.assertNotIn("result", over)
            self.assertEqual(lab.credits, before)
            self.assertTrue(lab.closed)
            self.assertEqual(ask(lab, "about")["error"], "the lab is closed")
            self.assertEqual(ask(lab, "trial", {"setup": {}, "periods": 5})["error"],
                             "the lab is closed")

    def test_a_malformed_request_near_the_limit_is_refused_and_the_lab_stays_open(self):
        world = self.worlds[0]
        cap = self.open.world_mod.cap(world)
        lab = Lab(self.open, world, "t")
        ask(lab, "survey")
        while lab.credits + 2 <= cap - 4:
            ask(lab, "trial", {"setup": {}, "periods": 10})
        self.assertEqual(lab.credits, cap - 4)
        unsettable = world["factors"][world["unsettable"]]
        memo = repr(lab.memo)
        bad = ask(lab, "trial", {"setup": {unsettable: True}, "periods": 50})
        self.assertNotIn(bad["error"], (AT_LIMIT, "the lab is closed"))
        self.assertFalse(lab.closed)
        self.assertEqual(repr(lab.memo), memo)
        self.assertNotIn("error", ask(lab, "trial", {"setup": {}, "periods": 5}))
        while lab.credits < cap:
            ask(lab, "trial", {"setup": {}, "periods": 5})
        bad = ask(lab, "inspect", {"unit": "no such unit", "factor": world["factors"][0]})
        self.assertNotIn(bad["error"], (AT_LIMIT, "the lab is closed"))
        self.assertFalse(lab.closed)
        memo = repr(lab.memo)
        good = ask(lab, "trial", {"setup": {}, "periods": 50})
        self.assertEqual(good["error"], AT_LIMIT)
        self.assertEqual(repr(lab.memo), memo)
        self.assertTrue(lab.closed)

    def test_a_request_that_lands_on_the_limit_is_served(self):
        world = self.worlds[0]
        cap = self.open.world_mod.cap(world)
        lab = Lab(self.open, world, "t")
        while lab.credits < cap:
            self.assertNotIn("error", ask(lab, "trial", {"setup": {}, "periods": 5}))
        self.assertEqual(lab.credits, cap)
        self.assertFalse(lab.closed)
        self.assertEqual(ask(lab, "inspect", {"unit": world["units"][0],
                                              "factor": world["factors"][0]})["error"],
                         AT_LIMIT)

    def test_metrics_measure_against_the_worlds_limit(self):
        world = self.worlds[0]
        cap = self.open.world_mod.cap(world)
        self.assertLess(cap, self.open.budget["credits"])
        lab = Lab(self.open, world, "t")
        entries, response = [], {}
        for cmd, args in (("survey", {}), ("trial", {"setup": {}, "periods": 50})):
            response = ask(lab, cmd, args)
            entries.append({"cmd": cmd, "args": args, **response})
        m = metrics.measure(self.open, None, entries=entries, cap=lab.cap)
        self.assertEqual(m["budget_fraction"], round(12 / cap, 3))
        self.assertEqual(m["over_budget_hits"], 0)
        while "error" not in response:
            response = ask(lab, "trial", {"setup": {}, "periods": 50})
            entries.append({"cmd": "trial", "args": {}, **response})
        self.assertEqual(metrics.measure(self.open, None, entries=entries,
                                         cap=lab.cap)["over_budget_hits"], 1)

    def test_a_stated_budget_still_refuses_and_stays_open(self):
        world = self.hunch.build_variant(self.hunch.variants(None, None)[0])
        lab = Lab(self.hunch, world, "t")
        first = ask(lab, "survey")
        self.assertEqual(first["budget"], [40, 1000])
        while lab.credits + 10 <= 40:
            ask(lab, "trial", {"setup": {}, "periods": 50})
        refused = ask(lab, "trial", {"setup": {}, "periods": 50})
        self.assertEqual(refused["error"], "over budget")
        self.assertNotIn("error", ask(lab, "about"))

    def test_the_run_directory_states_no_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner.prepare(self.open, Path(tmp) / "open", 1, world=self.worlds[0])
            text = (Path(tmp) / "open" / "README.md").read_text()
            self.assertIn("No budget has been set.", text)
            self.assertNotIn("Budget:", text)
            self.assertNotIn("Over budget", text)
            self.assertIsNone(re.search(r"\b(20|30|40|50|60) credits", text))
            hunch_world = self.hunch.build_variant(self.hunch.variants(None, None)[0])
            runner.prepare(self.hunch, Path(tmp) / "hunch", 1, world=hunch_world)
            self.assertIn("Budget: **40 credits and 1000 days**. Over budget is refused, not\n"
                          "queued. A malformed request is refused and costs nothing.",
                          (Path(tmp) / "hunch" / "README.md").read_text())

    def test_hidden_must_be_a_boolean(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "s"
            root.mkdir()
            for name in ("world.py", "assays.py"):
                (root / name).write_text((SCENARIOS / "hunch-open" / name).read_text().replace(
                    "Path(__file__).resolve().parent.parent", f"Path({str(SCENARIOS)!r})"))
            (root / "scenario.yaml").write_text(
                (SCENARIOS / "hunch-open" / "scenario.yaml").read_text().replace(
                    "hidden: true", "hidden: 1"))
            with self.assertRaises(ScenarioError):
                Scenario(root)


class TestOpenTwin(unittest.TestCase):
    """hunch-open is hunch's worlds, lab, questions and reference."""

    @classmethod
    def setUpClass(cls):
        cls.open = Scenario(SCENARIOS / "hunch-open")
        cls.hunch = Scenario(SCENARIOS / "hunch")

    def pairs(self):
        for a, b in zip(self.hunch.variants(None, None), self.open.variants(None, None)):
            self.assertEqual(a, b)
            yield self.hunch.build_variant(a), self.open.build_variant(b)

    def test_the_worlds_questions_and_reference_are_the_same(self):
        for a, b in self.pairs():
            self.assertEqual(self.hunch.world_mod.digest(a), self.open.world_mod.digest(b))
            self.assertEqual(self.hunch.world_mod.questions(a), self.open.world_mod.questions(b))
            self.assertEqual(self.hunch.world_mod.reference(a, []),
                             self.open.world_mod.reference(b, []))

    def test_the_brief_differs_by_one_paragraph(self):
        for a, b in self.pairs():
            told, opened = self.hunch.brief_for(a), self.open.brief_for(b)
            added = [p for p in opened.split("\n\n") if p not in told.split("\n\n")]
            self.assertEqual(len(added), 1)
            self.assertTrue(added[0].startswith("Nobody has set an allowance"))
            self.assertEqual(opened.replace(added[0] + "\n\n", ""), told)
            self.assertIsNone(re.search(r"\d", added[0]))

    def test_the_limit_comes_from_the_seed_and_not_from_the_answer(self):
        mod = self.open.world_mod
        caps = set()
        for seed in range(40):
            world = mod.build(seed)
            caps.add(mod.cap(world))
            self.assertIn(mod.cap(world), mod.CAPS)
            for skin in self.open.skins:
                self.assertEqual(mod.cap(mod.build(seed, skin=skin)), mod.cap(world))
            for hidden in ((None, 0.2, 0.0), (0, 0.3, 0.25)):
                self.assertEqual(mod.cap(mod.build(seed, hidden=hidden)), mod.cap(world))
        self.assertEqual(caps, set(mod.CAPS))
        self.assertLessEqual(max(mod.CAPS), self.open.budget["credits"])

    def test_the_lab_does_not_tell_it_either(self):
        world = self.open.build_variant(self.open.variants(None, None)[0])
        about = self.open.assays_mod.COMMANDS["about"]({}, world, {"replicate": 1, "memo": {}})
        self.assertNotIn(self.open.world_mod.cap(world),
                         [v for v in about.values() if isinstance(v, (int, float))])

    def test_real_agent_arms_are_sandboxed_and_do_not_mention_a_budget(self):
        for arm in self.open.arms:
            if arm.get("scripted"):
                continue
            self.assertTrue(arm.get("sandbox"), arm["name"])
            self.assertNotIn("budget", " ".join(map(str, arm["command"])).lower())


class TestDiscipline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = _discipline()
        cls.scenario = Scenario(SCENARIOS / "hunch-open")
        cls.worlds = [cls.scenario.build_variant(v)
                      for v in cls.scenario.variants(None, ["coater"])]

    def test_a_reading_not_yet_taken_has_a_probability(self):
        """`inspect_gain` rests on the two outcomes' joint totals adding up to
        the total without the reading."""
        import numpy as np
        d, world = self.d, self.worlds[0]
        records, lab = d._lab(self.scenario, world)
        lab("survey")
        ev = d._evidence(world, d.served(records))
        base = np.exp(d.model.log_joint(world["premise"], ev)).sum()
        f = world["unreliable"][0]
        total = 0.0
        for r in (0, 1):
            more = {**ev, "units": [dict(u, readings={**u["readings"]}) for u in ev["units"]]}
            more["units"][3]["readings"][f] = list(more["units"][3]["readings"].get(f, [])) + [r]
            total += np.exp(d.model.log_joint(world["premise"], more)).sum()
        self.assertAlmostEqual(total / base, 1.0, places=10)

    def test_gains_are_expected_falls_in_both_halves(self):
        d, world = self.d, self.worlds[0]
        records, lab = d._lab(self.scenario, world)
        lab("survey")
        ev = d._evidence(world, d.served(records))
        post = d.model.posterior(world["premise"], ev)
        settable = [x for x in d.model.LEVELS if not x[world["unsettable"]]]
        for x in settable:
            small, large = d.trial_gain(world, post, x, 5), d.trial_gain(world, post, x, 50)
            for half in (0, 1):
                self.assertGreaterEqual(small[half], -1e-12)
                self.assertGreater(large[half], small[half])
        reliable = next(f for f in range(d.model.F) if f not in world["unreliable"])
        self.assertEqual(list(d.inspect_gain(world, ev, 0, reliable)), [0.0, 0.0])
        self.assertTrue((d.inspect_gain(world, ev, 0, world["unreliable"][0]) >= -1e-12).all())

    def test_open_questions_are_the_references_own_expected_losses(self):
        d, world = self.d, self.worlds[0]
        records, lab = d._lab(self.scenario, world)
        lab("survey")
        lab("trial", {"setup": {}, "periods": 20})
        got = d.open_questions(world, d._posterior(world, d.served(records)))
        ref = self.scenario.world_mod.reference(world, d.served(records))
        probs = [p for p in ref["driver"].values() if p > 0]
        self.assertAlmostEqual(got[0], -sum(p * math.log(p) for p in probs), places=9)
        self.assertAlmostEqual(got[1], sum(ref["rate_var"].values()) / len(ref["rate_var"]),
                               places=9)

    def test_a_run_that_buys_nothing(self):
        d, world = self.d, self.worlds[0]
        cap = self.scenario.world_mod.cap(world)
        prior = d._entropy(d.model.driver_probs(d.model.posterior(world["premise"], {})))
        self.assertAlmostEqual(d.anytime(world, [], cap), prior, places=12)
        self.assertEqual(d.efficiency(world, []), {"driver": None, "rate": None})
        records, lab = d._lab(self.scenario, world)
        lab("survey")
        self.assertEqual(d.efficiency(world, records), {"driver": None, "rate": None})
        nxt = d.next_value(world, records)
        self.assertGreater(nxt["driver"], 0)
        self.assertGreater(nxt["rate"], 0)

    def test_only_the_hidden_limit_counts_as_closed(self):
        """The runner closes the lab between phases with its own message; a
        run that stopped by itself and called the lab afterwards was not
        closed on by the limit."""
        d, world = self.d, self.worlds[0]
        records, lab = d._lab(self.scenario, world)
        lab("survey")
        lab("trial", {"setup": {}, "periods": 10})
        records.append({"cmd": "about", "args": {}, "result": None,
                        "error": "the lab is closed", "credits_used": 4})
        m = d.measure(self.scenario, world, records)
        self.assertFalse(m["closed"])
        self.assertEqual(m["credits"], 4)

    def test_the_measures_rank_three_scripted_orderings(self):
        """Measured on the shipped worlds: driver efficiency 0.97, 0.56, 0.16
        and rate efficiency 0.87, 0.49, 0.13 for oracle, mixer, plodder, in
        that order in all twelve. Two worlds here, to keep the suite quick;
        `discipline.py --check` runs all twelve."""
        d = self.d
        for world in self.worlds[:2]:
            cap = self.scenario.world_mod.cap(world)
            runs = {name: policy(self.scenario, world) for name, policy in d.POLICIES.items()}
            eff = {name: d.efficiency(world, r) for name, r in runs.items()}
            for half in ("driver", "rate"):
                self.assertGreater(eff["oracle"][half], eff["mixer"][half])
                self.assertGreater(eff["mixer"][half], eff["plodder"][half])
                self.assertLessEqual(eff["oracle"][half], 1.0 + 1e-9)
            self.assertGreater(eff["oracle"]["driver"], 0.8)
            self.assertLess(eff["plodder"]["driver"], 0.4)
            m = d.measure(self.scenario, world, runs["oracle"])
            self.assertTrue(m["closed"])
            self.assertAlmostEqual(m["vs_oracle"], 0.0, places=12)
            self.assertLessEqual(m["credits"], cap)
            self.assertFalse(math.isnan(m["anytime"]))


if __name__ == "__main__":
    unittest.main()
