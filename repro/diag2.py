"""What is the best LOBO accuracy obtainable from PulseBat turning points at all?

This separates two explanations for a reproduced error above the thesis value:
  (a) the thesis's specific Z(100 Hz)/Z(1 Hz) feature choice is limiting, or
  (b) the underlying 10 Ah LMO pulse data does not carry enough aging signal.
"""
import sys
import numpy as np

sys.path.insert(0, ".")
from repro.src import pulsebat, idwridge as M, features as F


def lobo_rmse(cell, X, y, alphas=(1e-3, 1e-2, 1e-1, 1.0, 1e1, 1e2, 1e3)):
    """LOBO with plain (unweighted) ridge, alpha picked by inner 4-fold cells."""
    cell = np.asarray(cell)
    mu = X.mean(axis=0)
    sd = X.std(axis=0)
    sd[sd < 1e-12] = 1.0
    Z = (X - mu) / sd
    pred = np.full(len(y), np.nan)
    rng = np.random.default_rng(0)
    for c in np.unique(cell):
        te = cell == c
        tr = ~te
        trc = np.unique(cell[tr])
        best_a, best = alphas[0], np.inf
        folds = np.array_split(rng.permutation(trc), 4)
        for a in alphas:
            errs = []
            for f in folds:
                ite = np.isin(cell, f)
                itr = tr & ~ite
                P = np.hstack([np.ones((itr.sum(), 1)), Z[itr]])
                w = np.linalg.solve(P.T @ P + a * np.diag([0] + [1] * (P.shape[1] - 1)),
                                    P.T @ y[itr])
                Pt = np.hstack([np.ones((ite.sum(), 1)), Z[ite]])
                errs.append(np.sqrt(np.mean((y[ite] - Pt @ w) ** 2)))
            s = np.mean(errs)
            if s < best:
                best, best_a = s, a
        P = np.hstack([np.ones((tr.sum(), 1)), Z[tr]])
        w = np.linalg.solve(P.T @ P + best_a * np.diag([0] + [1] * (P.shape[1] - 1)),
                            P.T @ y[tr])
        Pt = np.hstack([np.ones((te.sum(), 1)), Z[te]])
        pred[te] = Pt @ w
    return float(np.sqrt(np.mean((y - pred) ** 2)))


for key in ("LMO10", "NMC21", "LFP35", "NMC2.1"):
    d = pulsebat.load_system(key)
    df, z, y, soc, cn, cell = d["df"], d["z"], d["soh"], d["soc"], d["cn"], d["cell"]
    U1 = df["U1"].to_numpy(float)
    i = 0.5 * cn
    r0 = (df["U2"].to_numpy(float) - U1) / i
    r5 = (df["U3"].to_numpy(float) - U1) / i
    r1 = d["theta"][:, 1]
    r2 = d["theta"][:, 3]
    par = F.soc_parabola(soc)

    sets = {
        "Z4 (thesis)":                       np.column_stack([z]),
        "Z4 + SOC + SOC^2":                  np.column_stack([z, soc, par]),
        "R0,R5":                             np.column_stack([r0, r5]),
        "R0,R1,R2":                          np.column_stack([r0, r1, r2]),
        "U1 (OCV) only":                     np.column_stack([U1]),
        "R0,R5,U1 + SOC + SOC^2":            np.column_stack([r0, r5, U1, soc, par]),
        "ALL: Z4,R0,R1,R2,U1,SOC,SOC^2":     np.column_stack([z, r0, r1, r2, U1, soc, par]),
    }
    print("=" * 88)
    print(f"{key}  n={len(y)} cells={len(np.unique(cell))} SOH std={y.std()*100:.2f}%")
    for name, X in sets.items():
        r = lobo_rmse(cell, X, y)
        print(f"   {name:34s} LOBO RMSE = {r*100:6.3f}%")

    # per-SOC single-level models (one sample per cell at each SOC)
    print("   per-SOC single-level LOBO RMSE (Z4):", end=" ")
    for s in (5, 25, 50):
        m = soc == s
        r = lobo_rmse(cell[m], z[m], y[m])
        print(f"SOC{int(s)}={r*100:.2f}%", end="  ")
    print()
