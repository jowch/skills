#!/usr/bin/env python3
"""The smoke lab, unchanged."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "phased_smoke_assays",
    Path(__file__).resolve().parents[3] / "evals" / "scenarios" / "smoke" / "assays.py")
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)

price = _base.price
COMMANDS = _base.COMMANDS
