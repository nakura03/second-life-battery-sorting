"""Protocol audit: the thesis-strict 21-column Table 5.1, plus the OCV increment.

Why this script exists
----------------------
`exp_l2_real.py` was written before the protocol audit.  It feeds six raw
inputs (four impedance features + raw SOC + the (SOC-50)^2 parabola), which
lift to 28 columns, whereas the thesis specifies five inputs and 21 columns.
The historical Table 5.1 numbers in `out/table51_reproduction.csv` therefore
describe the 28-column variant.

This script recomputes Table 5.1 under the thesis-strict configuration
(4 impedance features + parabola only), and runs the diagnostic that explains
the LMO 10 Ah gap:

    baseline            21 columns, 5 inputs
    + U1                add the pre-pulse OCV as a sixth raw input
    OCV only            U1 and the parabola

It also reports the SOC-conditional correlation that motivates the OCV test:
the same capacity-normalised Z1' correlates positively with SOH at 5 % SOC and
negatively at 50 % SOC on the 10 Ah LMO subset.

Run from the repository root:

    python -X utf8 repro/exp_l2b_protocol_audit.py

Outputs: out/table51_paper21.csv, out/l2_protocol_audit.json
"""

from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, ".")
from repro.src import features as F, idwridge as M, pulsebat

THESIS = {
    "LMO10": dict(rmse=3.24, mae=2.37, label="LMO 10 Ah"),
    "NMC21": dict(rmse=2.08, mae=1.42, label="NMC 21 Ah"),
    "LFP35": dict(rmse=3.90, mae=3.15, label="LFP 35 Ah"),
}


def lift_fit(raw):
    """Fit standardisation on training rows, then lift to degree 2."""
    mu, sd = F.standardise_fit(raw)
    s = F.standardise_apply(raw, mu, sd)
    return lift_apply_standardised(s), mu, sd


def lift_apply(raw, mu, sd):
    return lift_apply_standardised(F.standardise_apply(raw, mu, sd))


def lift_apply_standardised(s):
    """Full degree-2 expansion (linear + all cross terms) with an intercept."""
    cross = [(s[:, i] * s[:, j]).reshape(-1, 1)
             for i in range(s.shape[1]) for j in range(i, s.shape[1])]
    return np.hstack([np.ones((len(s), 1)), s, np.hstack(cross)])


def lobo_custom(cell, raw, y, alphas=(1e-3, 1e-2, 1e-1, 1.0, 1e1, 1e2, 1e3),
                inner_folds=4, seed=0):
    """LOBO-CV for an arbitrary raw feature matrix (statistics fitted inside folds)."""
    cell = np.asarray(cell)
    y = np.asarray(y, float)
    raw = np.asarray(raw, float)
    rng = np.random.default_rng(seed)
    pred = np.full_like(y, np.nan)
    chosen = []
    for c in np.unique(cell):
        te = cell == c
        tr = ~te
        tr_cells = np.unique(cell[tr])
        best_alpha, best = alphas[0], np.inf
        if len(tr_cells) >= inner_folds + 1:
            folds = np.array_split(rng.permutation(tr_cells), inner_folds)
            cache = []
            for f in folds:
                ite = np.isin(cell, f)
                itr = tr & ~ite
                if itr.sum() < 5:
                    continue
                phi_tr, mu, sd = lift_fit(raw[itr])
                cache.append((itr, ite, phi_tr, M.idw_weights(y[itr]), mu, sd))
            for a in alphas:
                errs = []
                for itr, ite, phi_tr, w, mu, sd in cache:
                    coef = M.weighted_ridge_fit(phi_tr, y[itr], w, a)
                    phi_te = lift_apply(raw[ite], mu, sd)
                    errs.append(M.rmse(y[ite], phi_te @ coef))
                if errs and float(np.mean(errs)) < best:
                    best, best_alpha = float(np.mean(errs)), a
        chosen.append(best_alpha)
        phi_tr, mu, sd = lift_fit(raw[tr])
        coef = M.weighted_ridge_fit(phi_tr, y[tr], M.idw_weights(y[tr]), best_alpha)
        pred[te] = lift_apply(raw[te], mu, sd) @ coef
    return dict(rmse=M.rmse(y, pred) * 100, mae=M.mae(y, pred) * 100,
                pred=pred, alpha=np.array(chosen))


def raw_matrix(d, extra=None):
    """4 capacity-normalised impedance features + optional extra columns + parabola."""
    z = F.capacity_normalise(d["z"], d["cn"])
    cols = [z]
    if extra is not None:
        cols.append(np.asarray(extra, float).reshape(-1, 1))
    cols.append(F.soc_parabola(d["soc"]).reshape(-1, 1))
    return np.hstack(cols)


def table51_strict(keys=("LMO10", "NMC21", "LFP35")):
    rows = []
    for key in keys:
        d = pulsebat.load_system(key)
        r = lobo_custom(d["cell"], raw_matrix(d), d["soh"])
        rows.append(dict(system=key, label=THESIS[key]["label"], inputs=5, columns=21,
                         rmse=r["rmse"], mae=r["mae"],
                         thesis_rmse=THESIS[key]["rmse"], thesis_mae=THESIS[key]["mae"]))
        print(f"{key:6s} 21-col  RMSE {r['rmse']:.3f}  MAE {r['mae']:.3f} "
              f"(thesis {THESIS[key]['rmse']:.2f} / {THESIS[key]['mae']:.2f})")
    return pd.DataFrame(rows)


def single_soc_audit(keys=("LMO10", "NMC21", "LFP35"), levels=(5, 25, 50)):
    """Same 21-column protocol, but evaluated on one SOC level at a time.

    This is a *protocol* sensitivity, not a new model: at a fixed SOC the SOC
    column is constant, so the 21-column and 28-column designs coincide.
    """
    out = {}
    for key in keys:
        d = pulsebat.load_system(key)
        out[key] = {}
        for s in levels:
            m = d["soc"] == s
            r = lobo_custom(d["cell"][m], raw_matrix(d)[m], d["soh"][m])
            out[key][str(int(s))] = dict(n_cells=int(len(np.unique(d["cell"][m]))),
                                         n_rows=int(m.sum()),
                                         rmse=r["rmse"], mae=r["mae"])
            print(f"{key:6s} SOC {s:>2d}%  RMSE {r['rmse']:.3f}  MAE {r['mae']:.3f}")
    return out


def lmo_diagnostics():
    d = pulsebat.load_system("LMO10")
    u1 = d["df"]["U1"].to_numpy(float)
    soh = d["soh"]

    out = {}
    base = lobo_custom(d["cell"], raw_matrix(d), soh)
    with_ocv = lobo_custom(d["cell"], raw_matrix(d, extra=u1), soh)
    ocv_only = lobo_custom(d["cell"], np.column_stack([u1, F.soc_parabola(d["soc"])]), soh)
    out["ablation"] = {
        "baseline_21col": dict(rmse=base["rmse"], mae=base["mae"]),
        "plus_u1_28col": dict(rmse=with_ocv["rmse"], mae=with_ocv["mae"]),
        "u1_only": dict(rmse=ocv_only["rmse"], mae=ocv_only["mae"]),
    }
    print(f"LMO10 +U1      RMSE {with_ocv['rmse']:.3f}  MAE {with_ocv['mae']:.3f}")
    print(f"LMO10 U1 only  RMSE {ocv_only['rmse']:.3f}  MAE {ocv_only['mae']:.3f}")

    z1 = F.capacity_normalise(d["z"], d["cn"])[:, 2]
    per_soc = {}
    for s in (5, 10, 25, 35, 40, 50):
        m = d["soc"] == s
        if m.sum() < 3:
            continue
        r = float(np.corrcoef(z1[m], soh[m])[0, 1])
        per_soc[str(int(s))] = dict(n=int(m.sum()), corr_z1_soh=r)
    out["z1_corr_by_soc"] = per_soc
    out["ocv_corr_with_soh"] = float(np.corrcoef(u1, soh)[0, 1])
    out["ocv_corr_by_soc"] = {}
    for s in (5, 10, 25, 35, 40, 50):
        m = d["soc"] == s
        if m.sum() < 3:
            continue
        out["ocv_corr_by_soc"][str(int(s))] = float(np.corrcoef(u1[m], soh[m])[0, 1])

    lo = soh < 0.70
    hi = soh >= 0.85
    out["z1_group_means_mohm"] = {}
    for s in (5, 50):
        m = d["soc"] == s
        out["z1_group_means_mohm"][str(int(s))] = dict(
            low_soh=float(z1[m & lo].mean() * 1e3),
            high_soh=float(z1[m & hi].mean() * 1e3))
    return out


def main():
    os.makedirs("repro/out", exist_ok=True)
    t51 = table51_strict()
    t51.to_csv("repro/out/table51_paper21.csv", index=False)
    print("\nwrote repro/out/table51_paper21.csv")

    out = {"table51_paper21": t51.to_dict(orient="records"),
           "single_soc_paper21": single_soc_audit(),
           "reference_28col": {
               "note": "historical run used six inputs (raw SOC included), 28 columns",
               "LMO10": dict(rmse=6.77, mae=5.33),
               "NMC21": dict(rmse=2.30, mae=1.70),
               "LFP35": dict(rmse=4.21, mae=3.30)},
           "lmo10_diagnosis": lmo_diagnostics()}
    with open("repro/out/l2_protocol_audit.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False, default=float)
    print("wrote repro/out/l2_protocol_audit.json")


if __name__ == "__main__":
    main()
