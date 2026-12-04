#!/usr/bin/env python3
"""The stopping gate for a scenario that charges for evidence.

A priced scenario's scripted policies buy the same evidence in the same order
and differ only in when they stop: at a fixed fraction of the budget, or when
the next purchase is expected to lower the answer's entropy by less than it
costs (the stopper). Each forecasts the exact posterior, so its priced score is
the expected loss it was left with plus the price per credit. The gate passes
when

  * the best fixed fraction is neither 0 nor 1: the price makes stopping
    somewhere in the middle worth more than either end, and
  * the stopper beats every fixed fraction by more than MIN_T standard errors
    of the paired difference over worlds.

Either can fail on its own. A gate that passes over a range of prices does not
choose the price; `pick` does: among the swept prices whose best fixed fraction
is 0.5, so that a run can err either way, the one where the stopper's smallest
lead over any fraction is largest.

A scenario supplies `run(world, policy, at, threshold) -> (expected loss,
credits)`, with policy "fraction" (stop at `at` of the budget) or "stopper"
(stop when the next purchase is worth less than `threshold` nats per credit).
"""
import math
import statistics

FRACTIONS = (0.0, 0.1, 0.25, 0.5, 0.75, 1.0)
MIN_T = 2.0


def fractions(run, worlds):
    return {f: [run(w, "fraction", f, None) for w in worlds] for f in FRACTIONS}


def stopper(run, worlds, threshold):
    return [run(w, "stopper", 1.0, threshold) for w in worlds]


def evaluate(fixed, stop, price):
    """The gate at `price`: (ok, lines, best fraction, smallest lead)."""
    def priced(rows):
        return [loss + price * credits for loss, credits in rows]

    ps = priced(stop)
    rows = [(f"fraction {f:g}", got) for f, got in fixed.items()] + [("stopper", stop)]
    lines, lead = [], {}
    for name, got in rows:
        p = priced(got)
        d = [a - b for a, b in zip(p, ps)]
        se = statistics.stdev(d) / math.sqrt(len(d)) if len(d) > 1 else 0.0
        if name != "stopper":
            lead[name] = (statistics.mean(d), se)
        lines.append(f"{name:13s} priced {statistics.mean(p):.3f}  "
                     f"credits {statistics.mean(c for _, c in got):5.1f}  "
                     f"minus stopper {statistics.mean(d):+.3f} ± {se:.3f}")
    means = {f: statistics.mean(priced(got)) for f, got in fixed.items()}
    best = min(means, key=means.get)
    ok = True
    if best in (FRACTIONS[0], FRACTIONS[-1]):
        ok = False
        lines.append(f"FAIL\tthe best fixed fraction is {best:g}: the price does not make "
                     "stopping mid-budget worth more than either end")
    beaten = [name for name, (d, se) in lead.items() if not d > MIN_T * se]
    if beaten:
        ok = False
        lines.append(f"FAIL\tthe stopper does not beat {', '.join(beaten)} by {MIN_T:g} "
                     "standard errors, so the scenario cannot tell stopping on "
                     "evidence from stopping on a schedule")
    if ok:
        lines.append(f"PASS\tgate: over {len(stop)} generated worlds the best fixed fraction "
                     f"is {best:g}, and the stopper beats every fixed fraction by more "
                     f"than {MIN_T:g} standard errors")
    return ok, lines, best, min(d for d, _ in lead.values())


def gate(run, worlds, price, threshold=None):
    """(ok, lines). `price` scores; `threshold` drives the stopper and
    defaults to the price."""
    threshold = price if threshold is None else threshold
    ok, lines, _, _ = evaluate(fractions(run, worlds), stopper(run, worlds, threshold), price)
    return ok, lines


def sweep(run, worlds, prices):
    """{price: (ok, best fraction, smallest lead)}, the stopper's threshold
    set to each price. The fixed fractions are run once for every price."""
    fixed = fractions(run, worlds)
    out = {}
    for price in prices:
        ok, _, best, lead = evaluate(fixed, stopper(run, worlds, price), price)
        out[price] = (ok, best, lead)
    return out


def pick(swept):
    eligible = {p: lead for p, (ok, best, lead) in swept.items() if ok and best == 0.5}
    return max(eligible, key=eligible.get) if eligible else None


def sweep_lines(swept, shipped):
    lines = [f"price {price:<7g} gate {'pass' if ok else 'FAIL'}  best fraction "
             f"{best:<4g}  smallest lead {lead:+.3f}" for price, (ok, best, lead) in swept.items()]
    chosen = pick(swept)
    lines.append(f"pick {'none' if chosen is None else format(chosen, 'g')} "
                 f"(shipped PRICE {shipped:g})")
    return lines
