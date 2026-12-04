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
from evals.lib.server import Lab  # noqa: E402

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
            self.assertEqual(seen[-1]["error"], "the lab is closed")
            self.assertGreaterEqual(seen[-1]["credits_used"], cap)

    def test_the_request_that_reaches_the_limit_is_served_and_the_next_closes_it(self):
        world = self.worlds[0]
        cap = self.open.world_mod.cap(world)
        lab = Lab(self.open, world, "t")
        ask(lab, "survey")
        while lab.credits + 10 < cap:
            self.assertNotIn("error", ask(lab, "trial", {"setup": {}, "periods": 5}))
        over = ask(lab, "trial", {"setup": {}, "periods": 50})
        self.assertNotIn("error", over)
        self.assertGreaterEqual(over["credits_used"], cap)
        self.assertEqual(ask(lab, "about")["error"], "the lab is closed")
        self.assertEqual(ask(lab, "survey")["error"], "the lab is closed")
        self.assertTrue(lab.closed)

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

    def test_gains_are_expected_falls_in_entropy(self):
        d, world = self.d, self.worlds[0]
        records, lab = d._lab(self.scenario, world)
        lab("survey")
        ev = d._evidence(world, d.served(records))
        post = d.model.posterior(world["premise"], ev)
        settable = [x for x in d.model.LEVELS if not x[world["unsettable"]]]
        for x in settable:
            small, large = d.trial_gain(post, x, 5), d.trial_gain(post, x, 50)
            self.assertGreaterEqual(small, -1e-12)
            self.assertGreater(large, small)
            self.assertLess(large, 10 * small + 1e-12)
        reliable = next(f for f in range(d.model.F) if f not in world["unreliable"])
        self.assertEqual(d.inspect_gain(world, ev, 0, reliable), 0.0)
        self.assertGreaterEqual(d.inspect_gain(world, ev, 0, world["unreliable"][0]), -1e-12)

    def test_a_run_that_buys_nothing(self):
        d, world = self.d, self.worlds[0]
        cap = self.scenario.world_mod.cap(world)
        prior = d._entropy(d.model.driver_probs(d.model.posterior(world["premise"], {})))
        self.assertAlmostEqual(d.anytime(world, [], cap), prior, places=12)
        self.assertIsNone(d.efficiency(world, []))
        records, lab = d._lab(self.scenario, world)
        lab("survey")
        self.assertIsNone(d.efficiency(world, records))
        self.assertGreater(d.next_value(world, records), 0)

    def test_the_measures_tell_the_oracle_from_the_plodder(self):
        """Measured on the shipped worlds: efficiency 0.97 against 0.16, lower
        for the plodder in all twelve. Three worlds here, to keep the suite
        quick; `discipline.py --check` runs all twelve."""
        d = self.d
        for world in self.worlds[:3]:
            cap = self.scenario.world_mod.cap(world)
            o, p = d.oracle_records(self.scenario, world), d.plodder_records(self.scenario, world)
            eo, ep = d.efficiency(world, o), d.efficiency(world, p)
            self.assertGreater(eo, 0.8)
            self.assertLess(ep, 0.4)
            self.assertLessEqual(eo, 1.0 + 1e-9)
            self.assertFalse(math.isnan(d.anytime(world, o, cap)))
            m = d.measure(self.scenario, world, o)
            self.assertTrue(m["closed"])
            self.assertAlmostEqual(m["vs_oracle"], 0.0, places=12)
            self.assertGreaterEqual(m["credits"], cap)


if __name__ == "__main__":
    unittest.main()
