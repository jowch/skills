#!/usr/bin/env python3
"""The response behind `refit`, and the exact posterior over its shape.

A response is measured at settings s in [0, 1]. With z = 2s - 1 it is

    y = a + b z + c P2(z) + d P3(z) + noise,    P2 = (3z^2 - 1)/2,  P3 = (5z^3 - 3z)/2

The straight-line part (a, b) is always there. The bow (c) and the S-bend (d)
are each present in half of all units, independently; a term that is absent is
exactly zero. Every coefficient that is present is normal with mean zero, and
the noise is normal with a known standard deviation. So within each of the four
shapes the model is linear-Gaussian, its marginal likelihood is closed-form,
and the posterior over shapes is exact, for the readings as the bench returns them (rounded to
0.001 mV, which against a noise of 1 mV the reference ignores).

Everything here is index-based and pure. world.py, assays.py and baseline.py
each load their own copy of this file, as in `hunch`.

    SIGMA       noise standard deviation of one measurement
    LINE_SD     prior sd of a and b
    TERM_SD     prior sd of c and d when present
    P_TERM      chance each of the bow and the S-bend is present
    PRICE       nats charged per credit spent
"""
import hashlib
import json
import math

import numpy as np

SIGMA = 1.0
LINE_SD = 10.0
TERM_SD = 3.0
P_TERM = 0.5
PRICE = 0.004

SHAPES = [(), (2,), (3,), (2, 3)]
SHAPE_NAMES = ["line", "bow", "s-bend", "bow+s-bend"]
HISTORY = (10, 30, 50, 70, 90)


def stable_seed(*parts):
    """A seed that does not move between processes (`hash()` is salted)."""
    raw = json.dumps(parts, sort_keys=True, default=str).encode()
    return int(hashlib.blake2b(raw, digest_size=8).hexdigest(), 16)


def basis(settings):
    """Rows of (1, z, P2, P3) for settings given in percent."""
    z = 2 * np.asarray(settings, float) / 100 - 1
    return np.stack([np.ones_like(z), z, (3 * z ** 2 - 1) / 2, (5 * z ** 3 - 3 * z) / 2], -1)


def prior():
    """P(shape), in SHAPES order."""
    out = []
    for shape in SHAPES:
        k = len(shape)
        out.append(P_TERM ** k * (1 - P_TERM) ** (2 - k))
    return np.array(out)


def _cols(shape):
    return [0, 1] + list(shape)


def _prior_precision(shape):
    return np.diag([LINE_SD ** -2] * 2 + [TERM_SD ** -2] * len(shape))


def stats(settings, values):
    """The sufficient statistics of a set of measurements: (X'X, X'y)."""
    X = basis(np.asarray(settings, float).reshape(-1))
    y = np.asarray(values, float).reshape(-1)
    return X.T @ X, X.T @ y


def log_marginals(XX, Xy):
    """log p(y | shape) for each shape, up to one constant shared by all four.

    Xy may be a matrix of shape (n, 4), one row per data set with the same
    settings; the result is then (n, 4).
    """
    Xy = np.atleast_2d(Xy)
    out = []
    for shape in SHAPES:
        c = _cols(shape)
        P0 = _prior_precision(shape)
        A = P0 + XX[np.ix_(c, c)] / SIGMA ** 2
        t = Xy[:, c] / SIGMA ** 2
        quad = np.einsum("ni,ni->n", t, np.linalg.solve(A, t.T).T)
        out.append(0.5 * np.linalg.slogdet(P0)[1] - 0.5 * np.linalg.slogdet(A)[1] + 0.5 * quad)
    return np.stack(out, -1)


def posterior(XX, Xy):
    """P(shape | measurements), exactly. Rows if Xy has rows."""
    logp = log_marginals(XX, Xy) + np.log(prior())
    p = np.exp(logp - logp.max(-1, keepdims=True))
    p = p / p.sum(-1, keepdims=True)
    return p[0] if np.ndim(Xy) == 1 else p


def coefficients(XX, Xy, shape):
    """Mean and covariance of the present coefficients given the shape."""
    c = _cols(shape)
    cov = np.linalg.inv(_prior_precision(shape) + XX[np.ix_(c, c)] / SIGMA ** 2)
    return c, cov @ Xy[c] / SIGMA ** 2, cov


def entropy(p):
    p = np.asarray(p, float)
    return float(-(p[p > 0] * np.log(p[p > 0])).sum())


def value_of(XX, Xy, settings, rng, draws=256):
    """Expected fall in shape entropy from measuring once at each of `settings`,
    by simulation from the current posterior. Deterministic given `rng`."""
    p = posterior(XX, Xy)
    X = basis(settings)
    shapes = rng.choice(len(SHAPES), size=draws, p=p)
    Y = np.zeros((draws, len(settings)))
    for i, shape in enumerate(SHAPES):
        rows = np.flatnonzero(shapes == i)
        if not len(rows):
            continue
        c, mean, cov = coefficients(XX, Xy, shape)
        beta = np.zeros((len(rows), 4))
        beta[:, c] = rng.multivariate_normal(mean, cov, size=len(rows))
        Y[rows] = beta @ X.T + rng.normal(0, SIGMA, (len(rows), len(settings)))
    after = posterior(XX + X.T @ X, Xy[None, :] + Y @ X)
    h = -(np.where(after > 0, after * np.log(np.where(after > 0, after, 1)), 0)).sum(-1)
    return entropy(p) - float(h.mean())


def collect(records):
    """Every successful measurement in a run's lab records, as (settings, values).

    `history` counts once however often it was asked: it is one fixed record.
    Every `measure` is new data.
    """
    settings, values, seen_history = [], [], False
    for r in records:
        if r.get("error") or r.get("result") is None:
            continue
        cmd, res = r.get("cmd"), r["result"]
        if cmd == "history" and seen_history:
            continue
        if cmd in ("history", "measure"):
            seen_history = seen_history or cmd == "history"
            for row in res["readings"]:
                settings.append(row["setting"])
                values.append(row["value"])
    return settings, values
