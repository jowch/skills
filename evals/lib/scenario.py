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
"""
import importlib.util
import sys
from pathlib import Path

import yaml

REQUIRED = ["scenario.yaml", "world.py", "assays.py", "brief.md", "truth.yaml"]


class ScenarioError(Exception):
    pass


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
        missing = [f for f in REQUIRED if not (self.root / f).exists()]
        if missing:
            raise ScenarioError(
                f"{self.root.name} is missing {', '.join(missing)}. "
                "See evals/scenarios/smoke for the smallest complete scenario.")

        self.config = yaml.safe_load((self.root / "scenario.yaml").read_text()) or {}
        self.truth = yaml.safe_load((self.root / "truth.yaml").read_text()) or {}
        self.brief = (self.root / "brief.md").read_text()
        self.name = self.config.get("name") or self.root.name
        self.seed = self.config.get("seed")
        if not isinstance(self.seed, int):
            raise ScenarioError(f"{self.name}: scenario.yaml needs an integer seed")
        self.budget = self.config.get("budget") or {}
        for k in ("credits", "days"):
            if not isinstance(self.budget.get(k), int):
                raise ScenarioError(f"{self.name}: budget.{k} must be an integer")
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

        self.world_mod = _load_module(self.root / "world.py", f"scen_{self.name}_world")
        self.assays_mod = _load_module(self.root / "assays.py", f"scen_{self.name}_assays")
        for attr, mod in (("build", self.world_mod), ("COMMANDS", self.assays_mod),
                          ("price", self.assays_mod)):
            if not hasattr(mod, attr):
                raise ScenarioError(f"{self.name}: {mod.__name__} defines no {attr}")

    def build_world(self, seed=None):
        return self.world_mod.build(self.seed if seed is None else seed)

    def arm(self, name):
        for a in self.arms:
            if a["name"] == name:
                return a
        raise ScenarioError(f"{self.name}: no arm named {name!r}")

    def __repr__(self):
        return (f"<Scenario {self.name} seed={self.seed} "
                f"arms={[a['name'] for a in self.arms]}>")
