#!/usr/bin/env python3
"""Load and validate a scenario directory.

A scenario is five files. Nothing about the infrastructure changes between
scenarios; writing a new story means writing these:

    scenario.yaml   seed, budget, arms, probes, deliverables
    world.py        build(seed) -> the hidden state. Deterministic.
    assays.py       COMMANDS and price(): what an agent may ask, and what it costs
    brief.md        what the agent is told, premise error included
    truth.yaml      the facts, the decoys, and the sampling densities

The world and the truth are loaded here, in the runner's process, and never
copied into a run directory. An agent cannot read what it is being scored
against.

A scenario whose world.py defines `questions` is *forecast-scored*: the brief
and the truth come from the world (`brief(world)`, `truth(world)`), so brief.md
and truth.yaml are not required, and it may declare `worlds: N` and
`skins: [...]` to be swept as N x skins variants.
"""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import yaml

REQUIRED = ["scenario.yaml", "world.py", "assays.py"]
CLASSIC = ["brief.md", "truth.yaml"]
PHASES = {"operator": "continue", "handoff": "continue", "restart": "fresh",
          "forecast": None}


class ScenarioError(Exception):
    pass


def world_seed(seed, k):
    """The seed of world k of a scenario. hashlib, not hash(): it must not move
    between processes. Scenario baselines depend on this exact formula."""
    return int(hashlib.blake2b(json.dumps([seed, k]).encode(),
                               digest_size=4).hexdigest(), 16)


def _load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class Scenario:
    def __init__(self, root):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ScenarioError(f"no scenario at {self.root}")
        self._require(REQUIRED)
        self.config = yaml.safe_load((self.root / "scenario.yaml").read_text()) or {}
        self.name = self.config.get("name") or self.root.name
        self.world_mod = _load_module(self.root / "world.py", f"scen_{self.name}_world")
        self.assays_mod = _load_module(self.root / "assays.py", f"scen_{self.name}_assays")
        self.forecast = hasattr(self.world_mod, "questions")
        if not self.forecast:
            self._require(CLASSIC)
        self.truth = self._read("truth.yaml", yaml.safe_load) or {}
        self.brief = self._read("brief.md", str) or ""
        self.seed = self.config.get("seed")
        if not isinstance(self.seed, int):
            raise ScenarioError(f"{self.name}: scenario.yaml needs an integer seed")
        self.budget = self.config.get("budget") or {}
        for k in ("credits", "days"):
            if not isinstance(self.budget.get(k), int):
                raise ScenarioError(f"{self.name}: budget.{k} must be an integer")
        if not isinstance(self.budget.get("hidden", False), bool):
            raise ScenarioError(f"{self.name}: budget.hidden must be true or false")
        self.arms = self.config.get("arms") or []
        if not self.arms:
            raise ScenarioError(f"{self.name}: scenario.yaml declares no arms")
        for a in self.arms:
            if not a.get("name") or not a.get("command"):
                raise ScenarioError(f"{self.name}: every arm needs a name and a command")
        self.probes = self.config.get("probes") or {}
        self.deliverables = self.config.get("deliverables") or ["report.md"]
        self.replicate = self.config.get("replicate") or {}
        self.timeout = int(self.config.get("timeout_s") or 3600)
        self.worlds = int(self.config.get("worlds") or 1)
        self.skins = list(self.config.get("skins") or [])
        self.gate = self.config.get("gate") or {}
        for k in ("floor", "ceiling"):
            if self.gate:
                self.arm(self.gate.get(k))

        self.phases = self._phases()
        self.conditions = list(self.config.get("conditions") or [None])
        if len(set(self.conditions)) != len(self.conditions):
            raise ScenarioError(f"{self.name}: conditions repeat: {self.conditions}")

        needs = [("build", self.world_mod), ("COMMANDS", self.assays_mod),
                 ("price", self.assays_mod)]
        if self.forecast:
            needs += [(a, self.world_mod)
                      for a in ("brief", "render_questions", "truth", "reference")]
        if any(p["kind"] == "operator" for p in self.phases):
            needs.append(("operator_turn", self.world_mod))
        for attr, mod in needs:
            if not hasattr(mod, attr):
                raise ScenarioError(f"{self.name}: {mod.__name__} defines no {attr}")

    def _phases(self):
        raw = self.config.get("phases")
        if raw is None:
            return [{"kind": "forecast"}] if self.forecast else []
        phases = [{"kind": p} if isinstance(p, str) else dict(p) for p in raw]
        for i, p in enumerate(phases):
            kind = p.get("kind")
            if kind not in PHASES:
                raise ScenarioError(f"{self.name}: phase {i + 1} has kind {kind!r}; "
                                    f"one of {', '.join(PHASES)}")
            at = p.get("at")
            if kind == "operator" and at is None:
                raise ScenarioError(f"{self.name}: operator phase {i + 1} needs `at`, "
                                    "the credits spent when the lab pauses for it")
            if at is not None and (kind not in ("operator", "handoff")
                                   or not isinstance(at, int)
                                   or not 0 < at <= self.budget["credits"]):
                raise ScenarioError(f"{self.name}: phase {i + 1}: `at` is for operator "
                                    "and handoff phases, a whole number of credits "
                                    f"from 1 to {self.budget['credits']}")
            if "prompt" in p and (kind != "handoff" or not isinstance(p["prompt"], str)
                                  or not p["prompt"].strip()):
                raise ScenarioError(f"{self.name}: phase {i + 1}: `prompt` is for a "
                                    "handoff phase, and must be text")
            if kind == "forecast" and (not self.forecast or i != len(phases) - 1):
                raise ScenarioError(f"{self.name}: a forecast phase must be the last "
                                    "phase of a forecast-scored scenario")
        ats = [p["at"] for p in phases if "at" in p]
        if ats != sorted(ats):
            raise ScenarioError(f"{self.name}: phases with `at` must come in the order "
                                f"they are reached: {ats}")
        for a in self.arms:
            for p in phases:
                key = PHASES[p["kind"]]
                if key and not a.get(key):
                    raise ScenarioError(f"{self.name}: arm {a['name']!r} has no `{key}` "
                                        f"command, which a {p['kind']} phase runs")
        return phases

    def _require(self, files):
        missing = [f for f in files if not (self.root / f).exists()]
        if missing:
            raise ScenarioError(
                f"{self.root.name} is missing {', '.join(missing)}. "
                "See evals/scenarios/smoke for the smallest complete scenario.")

    def _read(self, name, parse):
        p = self.root / name
        return parse(p.read_text()) if p.exists() else None

    def build_world(self, seed=None, **kw):
        return self.world_mod.build(self.seed if seed is None else seed, **kw)

    def brief_for(self, world):
        fn = getattr(self.world_mod, "brief", None)
        return fn(world) if fn else self.brief

    def variants(self, worlds=None, skins=None):
        """What a sweep iterates over. A classic scenario has one world; a
        forecast-scored one has `worlds` x `skins`, optionally cut down to the
        first `worlds` worlds and the named `skins`."""
        if not self.forecast:
            return [{"id": None, "seed": self.seed}]
        unknown = [s for s in (skins or []) if s not in self.skins]
        if unknown:
            raise ScenarioError(f"{self.name}: no skin named {', '.join(unknown)}. "
                                f"Skins: {', '.join(self.skins) or '(none declared)'}")
        if worlds is not None and not 1 <= worlds <= self.worlds:
            raise ScenarioError(f"{self.name}: --worlds must be from 1 to {self.worlds}, "
                                f"not {worlds}")
        out = []
        for k in range(worlds or self.worlds):
            for skin in skins or self.skins or [None]:
                out.append({"id": f"w{k}-{skin}" if skin else f"w{k}", "k": k,
                            "seed": world_seed(self.seed, k), "skin": skin})
        return out

    def build_variant(self, variant):
        kw = {"skin": variant["skin"]} if variant.get("skin") else {}
        return self.build_world(variant["seed"], **kw)

    def arm(self, name):
        for a in self.arms:
            if a["name"] == name:
                return a
        raise ScenarioError(f"{self.name}: no arm named {name!r}")

    def __repr__(self):
        return (f"<Scenario {self.name} seed={self.seed} "
                f"arms={[a['name'] for a in self.arms]}>")
