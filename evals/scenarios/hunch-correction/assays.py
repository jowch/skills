#!/usr/bin/env python3
"""The lab of `hunch`, unchanged: see ../hunch/assays.py."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "hunch_correction_assays", Path(__file__).resolve().parent.parent / "hunch" / "assays.py")
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)

globals().update({name: value for name, value in vars(_base).items()
                  if not name.startswith("_")})
