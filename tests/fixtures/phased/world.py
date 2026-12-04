#!/usr/bin/env python3
"""The smoke world, plus an operator who says which condition the run is in."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "phased_smoke_world",
    Path(__file__).resolve().parents[3] / "evals" / "scenarios" / "smoke" / "world.py")
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)

build = _base.build
digest = _base.digest


def operator_turn(world, condition, n):
    return f"Operator turn {n}, condition {condition}."
