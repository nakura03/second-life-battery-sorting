"""Feature engineering of Chapters 3.3-3.5 and the lifting layer of 4.2.

  * capacity normalisation   Z_norm(f) = Z_raw(f) * C_nominal        (3.4)
  * SOC parabolic decoupling SOC_parabola = (SOC_raw - 50)^2          (3.5)
  * polynomial feature lifting, degree d = 2, with all cross terms    (4.2)
"""

from __future__ import annotations

import numpy as np

FEATURE_NAMES = ["Z100_re", "Z100_im", "Z1_re", "Z1_im"]


# --------------------------------------------------------------------------
def capacity_normalise(z, cn):
    """Z_norm(f) = Z_raw(f) * C_nominal  (Section 3.4, all four features)."""
    z = np.atleast_2d(np.asarray(z, dtype=float))
    cn = np.asarray(cn, dtype=float).reshape(-1, 1)
    return z * cn


def soc_parabola(soc):
    """SOC_parabola = (SOC_raw - 50)^2 with SOC in percent (Section 3.5)."""
    return (np.asarray(soc, dtype=float) - 50.0) ** 2


def build_raw_features(z, cn, soc, use_soc=True, use_parabola=True):
    """Assemble the design matrix of Chapter 3.

    z : (n, 4) raw impedance features  [Z100', Z100'', Z1', Z1'']
    cn: (n,) nominal capacity
    soc: (n,) SOC in percent
    """
    z = np.atleast_2d(np.asarray(z, dtype=float))
    zn = capacity_normalise(z, np.asarray(cn, dtype=float).reshape(-1, 1))
    cols = [zn]
    names = list(FEATURE_NAMES)
    if use_soc:
        cols.append(np.asarray(soc, dtype=float).reshape(-1, 1))
        names.append("SOC")
    if use_parabola:
        cols.append(soc_parabola(soc).reshape(-1, 1))
        names.append("SOC_parabola")
    return np.hstack(cols), names


# --------------------------------------------------------------------------
def poly_lift(x, degree=2, include_bias=False):
    """Full polynomial expansion with cross terms, as in Section 4.2.

    For degree 2 this is [x1..xn, x1^2, x1x2, ..., xn^2], plus an optional
    leading column of ones.
    """
    x = np.atleast_2d(np.asarray(x, dtype=float))
    n, p = x.shape
    cols = []
    names = []

    def rec(start, remaining, prefix, name_prefix):
        if remaining == 0:
            cols.append(prefix)
            names.append(name_prefix)
            return
        for j in range(start, p):
            rec(j, remaining - 1, prefix * x[:, j], name_prefix + f"|x{j}")

    base_names = getattr(poly_lift, "_names", None)
    for deg in range(1, degree + 1):
        rec(0, deg, np.ones(n), f"d{deg}")
    mat = np.column_stack(cols)
    if include_bias:
        mat = np.hstack([np.ones((n, 1)), mat])
    return mat


def standardise_fit(x):
    """Column mean / std used to put lifted features on a common scale."""
    mu = x.mean(axis=0)
    sd = x.std(axis=0)
    sd[sd < 1e-12] = 1.0
    return mu, sd


def standardise_apply(x, mu, sd):
    return (x - mu) / sd
