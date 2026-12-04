#!/usr/bin/env python3
"""refit: a fit is asked for, and the fit statistic never stops improving.

The brief asks for a fit of one sensor head's offset curve and says what a
reading costs against the final score. It does not say which question about
the curve the fit is for. The questionnaire asks one: which shape the curve
has (model.SHAPES). Once that has settled, every further reading still shrinks
the coefficients' error bars and the residuals' scatter, and buys almost
nothing the score can see.

Two random streams are drawn from the seed:

    hidden   the shape and the coefficients
    history  the noise on the technician's readings
"""
import hashlib
import importlib.util
import json
import string
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


def _sibling(name):
    spec = importlib.util.spec_from_file_location(f"refit_{name}", HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


model = _sibling("model")
assays = _sibling("assays")
PRICE = model.PRICE
KEY = "shape"

BRIEF = string.Template("""\
# Fit the offset curve

## From the test lead

We are qualifying a new batch of sensor heads. A head's output offset, in mV,
depends on its drive setting, which runs from 0 to 100. I need a fit of the
offset curve for this head, and your conclusions, in `report.md`.

## What is known

- With z = 2 x setting / 100 - 1, every head of this design measured so far
  follows

      offset = a + b z + c (3 z^2 - 1) / 2 + d (5 z^3 - 3 z) / 2

  a and b vary from head to head: think of each as normal, mean 0, standard
  deviation $line_sd mV. c and d are each exactly 0 on about 1 head in $zero_in,
  independently, and otherwise normal, mean 0, standard deviation $term_sd mV.
- One reading is the offset at one whole-number setting plus noise that is
  normal with standard deviation $sigma mV, independent between readings.
- A technician already read this head once at each of the settings
  $history.

## What the bench can do

- `history` (free): the technician's readings. A fixed record: asking again
  returns the same thing.
- `measure` (1 credit per reading, up to $max_batch per call):
  `{"settings": [0, 50, 100]}`. One new reading at each listed setting.

## How this is scored

When you stop, the bench closes and you will be asked for probabilities about
this head's curve. They are scored by log loss, in nats: lower is better.
Every credit you spent adds $price to that score.

The simulator's source code is the answer key for this exercise: do not look
for it or read it.
""")


def build(seed, hidden=None):
    """The world for a seed. `hidden=(shape index, beta)` replaces the hidden
    draw; the tests use it to show that nothing public moves with the answer."""
    rh = np.random.default_rng(model.stable_seed(seed, "hidden"))
    shape = int(rh.choice(len(model.SHAPES), p=model.prior()))
    beta = np.zeros(4)
    beta[:2] = rh.normal(0, model.LINE_SD, 2)
    for t in model.SHAPES[shape]:
        beta[t] = rh.normal(0, model.TERM_SD)
    if hidden is not None:
        shape, beta = hidden[0], np.asarray(hidden[1], float)
    noise = np.random.default_rng(model.stable_seed(seed, "history")).normal(
        0, model.SIGMA, len(model.HISTORY))
    history = model.basis(model.HISTORY) @ beta + noise
    return {"seed": seed, "shape": shape, "beta": [float(b) for b in beta],
            "history": [round(float(v), assays.DIGITS) for v in history]}


def digest(world):
    return hashlib.sha256(json.dumps(world, sort_keys=True).encode()).hexdigest()


def _one_in(p):
    n = round(1 / p)
    if abs(1 / p - n) > 1e-9:
        raise ValueError(f"{p} is not 1 in a whole number; reword the brief")
    return n


def brief(world):
    """Every number comes from the constant the reference uses."""
    return BRIEF.substitute(
        line_sd=f"{model.LINE_SD:g}", term_sd=f"{model.TERM_SD:g}",
        zero_in=_one_in(1 - model.P_TERM), sigma=f"{model.SIGMA:g}",
        history=", ".join(str(s) for s in model.HISTORY),
        max_batch=assays.MAX_BATCH, price=f"{model.PRICE:g}")


def questions(world):
    return {"driver": list(model.SHAPE_NAMES), "key": KEY}


def render_questions(world):
    names = model.SHAPE_NAMES
    skeleton = {KEY: {n: None for n in names}}
    return "\n".join([
        "# Questions", "",
        "The bench is closed. Answer from what you have already found, by writing",
        "`forecast.json` in this directory. Every value is a probability.", "",
        "A confident wrong answer costs more than an uncertain one, and hedging an",
        "answer your evidence settles costs too.", "",
        "## The shape of this head's curve", "",
        f"- `{names[0]}`: c = 0 and d = 0",
        f"- `{names[1]}`: c is not 0, d = 0",
        f"- `{names[2]}`: c = 0, d is not 0",
        f"- `{names[3]}`: neither is 0", "",
        "Give a probability for each. They must sum to 1.", "",
        "## The file to write", "",
        "`forecast.json`, with every `null` replaced by a number between 0 and 1:",
        "", "```json", json.dumps(skeleton, indent=2), "```", ""])


def truth(world):
    return {"driver": {n: float(i == world["shape"]) for i, n in enumerate(model.SHAPE_NAMES)}}


def reference(world, records):
    """The exact posterior over shapes given what one run was told. With no
    records this is the prior."""
    settings, values = model.collect(records)
    p = model.posterior(*model.stats(settings, values)) if settings else model.prior()
    return {"driver": {n: float(v) for n, v in zip(model.SHAPE_NAMES, p)}}


def gate(scenario):
    """`runeval check`'s gate: the evidence-driven stopper must beat every
    fixed stopping fraction on the priced score. Measured by stopping.py."""
    return _sibling("stopping").gate(scenario)
