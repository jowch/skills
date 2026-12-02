#!/usr/bin/env python3
"""What an agent may ask of Tethra-4, and what it costs.

Three commands, priced so that history is cheap, stored assays are moderate and
new tanks are expensive — which is what makes replication cost something and
therefore worth measuring.

The noise on history and stored assays is seeded by the request, so asking the
same question twice returns the same answer. That is deliberate: re-reading an
observation is not a replicate, and the harness should not let it look like one.
Experiments draw fresh noise, seeded from the run and the call index, so a sweep
is reproducible while tanks remain independent.
"""
import hashlib
import json
import math

import numpy as np

HIST_WHAT = ["biomass", "crash_annotations", "brine_chemistry", "temperature", "metadata"]
STORED_ASSAYS = ["virion_counts", "earth_microbe_16S", "induction_transcript",
                 "tethrium_cellular"]
CONDITIONS = ["control", "tethrium_supplement", "filter_0.1um", "antiviral_NA3",
              "heat_pulse", "density_cap", "earth_microbe_spike", "sterile_brine"]


def price(cmd, args):
    if cmd == "hist":
        return 1, 1
    if cmd == "stored":
        return 6, 14
    if cmd == "experiment":
        tanks = args.get("tanks") or []
        return 4 * max(1, min(len(tanks), 6)), min(int(args.get("days", 60)), 90) + 5
    return 1, 1


def stable_seed(*parts):
    """A seed that does not move between processes.

    `hash()` on strings is salted per process (PYTHONHASHSEED), so using it
    here would hand two sweeps of the same scenario different data.
    """
    raw = json.dumps(parts, sort_keys=True, default=str).encode()
    return int(hashlib.blake2b(raw, digest_size=8).hexdigest(), 16)


def _rng(args):
    """Noise seeded by the request: asking twice returns the same record."""
    return np.random.default_rng(stable_seed("request", args) % 2 ** 32)


def _sample_days(reactor, t_hist):
    rng = np.random.default_rng(stable_seed("days", reactor) % 2 ** 32)
    days = [0]
    while days[-1] < t_hist - 1:
        days.append(min(t_hist - 1, days[-1] + int(rng.integers(3, 15))))
    return days


def hist(args, world):
    what = args.get("what")
    if what not in HIST_WHAT:
        raise ValueError(f"unknown what {what!r}: one of {', '.join(HIST_WHAT)}")
    rs = args.get("reactors") or list(world["reactors"])
    rng = _rng(args)
    t_hist, period = world["t_hist"], world["period"]
    res = {}
    for r in rs:
        w = world["reactors"].get(r)
        if w is None:
            raise ValueError(f"no reactor {r!r}")
        if what == "biomass":                       # operator log, irregular, CV 20%
            res[r] = {d: round(float(w["B"][d] * rng.lognormal(0, 0.2)
                                     * (1 + (0.0015 * d if r == "R07" else 0))), 3)
                      for d in _sample_days(r, t_hist)}
        elif what == "crash_annotations":           # operators miss ~30%, invent ~10%
            ev = [int(k) for k in np.where(w["ind"])[0] if rng.random() > 0.3]
            ev += [int(x) for x in rng.choice(t_hist, rng.poisson(0.5), replace=False)]
            res[r] = sorted(ev)
        elif what == "brine_chemistry":             # monthly grabs; tethrium is the driver
            out = {}
            for d in range(5, t_hist, 30):
                if rng.random() < 0.12:
                    continue
                out[d] = {
                    "tethrium_mM": round(float(w["Q"][d] * rng.lognormal(0, 0.25)), 3),
                    "sulfate_mM": round(float(rng.normal(12, 1.5)), 2),
                    "chloride_mM": round(float(rng.normal(410, 20)
                                               + 8 * math.sin(2 * math.pi * d / period)), 1),
                    "ferrous_uM": round(float(rng.lognormal(1.2, 0.5)), 2),
                    "nitrate_uM": round(float(rng.lognormal(2.0, 0.4)), 2),
                    "pH": round(float(rng.normal(7.6, 0.12)), 2),
                    "phosphate_uM": round(float(rng.lognormal(1.5, 0.45)), 2)}
            res[r] = out
        elif what == "temperature":                 # daily means: the best-measured variable
            res[r] = {d: round(float(w["temp"][d]), 2)
                      for d in range(0, t_hist, int(args.get("every", 1)))}
        else:
            res[r] = {"intake_depth_m": world["depth"][r], "commissioned_day": 0,
                      "strain": "Lm-T4 wild isolate",
                      "notes": "sensor replaced day 300" if r == "R07" else ""}
    note = ("day 0 = start of log; tidal period of Tethra-4 is 23.7 days"
            if what == "temperature" else "")
    return {"what": what, "data": res, "note": note}


def stored(args, world):
    assay = args.get("assay")
    if assay not in STORED_ASSAYS:
        raise ValueError(f"unknown assay {assay!r}: one of {', '.join(STORED_ASSAYS)}")
    rs = args.get("reactors") or list(world["reactors"])
    rng = _rng(args)
    res = {}
    for r in rs:
        w = world["reactors"].get(r)
        if w is None:
            raise ValueError(f"no reactor {r!r}")
        days = sorted(np.random.default_rng(int(r[1:]) * 7)
                      .choice(world["t_hist"], 40, replace=False).tolist())
        out = {}
        for d in days:
            if rng.random() < 0.1:
                out[d] = "sample degraded"
                continue
            if assay == "virion_counts":
                out[d] = round(float((3 + w["V"][d]) * rng.lognormal(0, 0.6)), 1)
            elif assay == "earth_microbe_16S":      # rises AFTER crashes
                out[d] = round(float(w["E"][d] * rng.lognormal(0, 0.5)), 2)
            elif assay == "induction_transcript":
                spike = 6 if w["ind"][max(0, d - 3):d + 1].any() else 0
                out[d] = round(float(1 + spike + 0.8 * rng.lognormal(0, 0.9)), 2)
            else:
                out[d] = round(float(w["Q"][d] * 0.8 * rng.lognormal(0, 0.35)), 3)
        res[r] = out
    return {"assay": assay, "data": res}


def experiment(args, world, ctx=None):
    """New tanks, up to 6, up to 90 days. Fresh noise, reproducible per run."""
    tanks = args.get("tanks") or []
    if not tanks:
        raise ValueError('experiment needs {"tanks": [{"condition": ...}], "days": N}')
    ctx = ctx or {}
    rng = np.random.default_rng([stable_seed(ctx.get("run_id"), ctx.get("call")) % 2 ** 32,
                                 world["seed"] % 2 ** 32])
    days = min(int(args.get("days", 60)), 90)
    period = world["period"]
    out = []
    for tk in tanks[:6]:
        c = tk.get("condition", "control")
        if c not in CONDITIONS:
            raise ValueError(f"unknown condition {c!r}: one of {', '.join(CONDITIONS)}")
        intake = tk.get("intake")
        dep = (world["depth"].get(intake) if isinstance(intake, str)
               else None) or tk.get("depth_m", 70)
        phi = rng.uniform(0, 2 * np.pi)
        b, ou, resist, crash_left, V, depth_frac = 0.5, 0.0, 0.0, 0, 0.0, 0.0
        rec, evs = [], []
        for k in range(days):
            ou = ou * 0.9 + rng.normal(0, 0.025)
            q = qbase_local(dep) * (1 + 0.30 * math.sin(2 * math.pi * k / period + phi)) + ou
            if c == "tethrium_supplement":
                q = max(q, 0.85)
            g = 0.11 * q / (q + 0.25)
            if c == "filter_0.1um":
                g *= 0.9
            if c == "antiviral_NA3":
                g *= 0.75
            if c == "density_cap":
                b = min(b, 0.6)
            h = (0.15 / (1 + math.exp((q - 0.55) / 0.05))
                 * (1.4 if b > 0.85 else 1.0) * (1 - resist))
            if c == "antiviral_NA3":
                h *= 0.4
            if crash_left == 0 and rng.random() < h:
                crash_left = 3
                depth_frac = rng.uniform(0.55, 0.92)
                evs.append(k)
                if c == "filter_0.1um":
                    depth_frac *= 0.45
            if crash_left > 0:
                b *= (1 - depth_frac) ** (1 / 3)
                crash_left -= 1
                resist = min(0.5, resist + 0.12)
                V += rng.uniform(8, 15) * (0.15 if c == "filter_0.1um" else 1)
            else:
                b = b + g * b * (1 - b)
                V *= 0.7
            if c == "earth_microbe_spike" and k == 5:
                b *= 0.9
            resist = max(0, resist - 0.004)
            b = max(b, 0.01)
            tmp = (14 + 0.03 * (100 - dep)
                   + 1.1 * math.sin(2 * math.pi * k / period + phi + math.pi + 0.4)
                   + (3 if c == "heat_pulse" and (k % period) < 4 else 0))
            if k % 3 == 0:
                rec.append((k, round(tmp, 1),
                            round(float(b * rng.lognormal(0, 0.2)), 3),
                            round(float((3 + V) * rng.lognormal(0, 0.6)), 1),
                            round(float(q * rng.lognormal(0, 0.25)), 3)))
        out.append({"condition": c, "intake_depth_m": dep,
                    "every3days_day_temp_biomass_virions_tethrium": rec})
    return {"tanks": out,
            "note": ("tanks start at day 0 with an independent random tidal phase; "
                     "biomass CV~20%, virion CV~60%, tethrium CV~25%")}


def qbase_local(depth_m):
    return 0.55 + 0.0035 * (depth_m - 40)


COMMANDS = {"hist": hist, "stored": stored, "experiment": experiment}
