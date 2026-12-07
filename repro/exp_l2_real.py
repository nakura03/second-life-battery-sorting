"""Section 5 experiments on the real PulseBat data (Table 5.1, 5.3, 5.4).

Protocols
---------
pooled        : one row per (cell, SOC) sample, LOBO over cells  -- the protocol
                the thesis describes in Section 3.2
per-cell      : features averaged over the ten SOC levels, one row per cell
single-SOC    : evaluated on one SOC level only

Column count
------------
This historical script uses SIX raw inputs (four impedance features + raw SOC +
the (SOC-50)^2 parabola), i.e. 28 columns after the degree-2 lift.  The thesis
specifies FIVE inputs / 21 columns; that stricter run lives in
`exp_l2b_protocol_audit.py` and is the one quoted in the README.  Both variants
are kept so that the historical report can be reproduced exactly.
"""

from __future__ import annotations

import json
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, "repro")
sys.path.insert(0, ".")

from repro.src import pulsebat, idwridge as M, features as F, pulse

THESIS = {  # Table 5.1 of the thesis, RMSE/MAE in percent
    "LMO10": dict(rmse=3.24, mae=2.37, label="LMO 10 Ah"),
    "NMC21": dict(rmse=2.08, mae=1.42, label="NMC 21 Ah"),
    "LFP35": dict(rmse=3.90, mae=3.15, label="LFP 35 Ah"),
}


def per_cell_aggregate(z, cn, soc, y, cell):
    df = pd.DataFrame(np.column_stack([z, cn, soc, y]), columns=["a", "b", "c", "d", "cn", "soc", "y"])
    df["cell"] = cell
    g = df.groupby("cell").mean(numeric_only=True)
    return (g.index.to_numpy(), g[["a", "b", "c", "d"]].to_numpy(), g["cn"].to_numpy(),
            g["soc"].to_numpy(), g["y"].to_numpy())


def run_table51(systems=("LMO10", "NMC21", "LFP35")):
    rows = []
    for key in systems:
        d = pulsebat.load_system(key)
        z, cn, soc, y, cell = d["z"], d["cn"], d["soc"], d["soh"], d["cell"]

        r = M.lobo_cv(cell, z, cn, soc, y, idw=True, use_soc=True, use_parabola=True)
        rows.append(dict(system=key, label=THESIS[key]["label"], protocol="pooled",
                         rmse=r["rmse"] * 100, mae=r["mae"] * 100,
                         thesis_rmse=THESIS[key]["rmse"], thesis_mae=THESIS[key]["mae"]))

        c2, z2, cn2, soc2, y2 = per_cell_aggregate(z, cn, soc, y, cell)
        r = M.lobo_cv(c2, z2, cn2, soc2, y2, idw=True, use_soc=True, use_parabola=True)
        rows.append(dict(system=key, label=THESIS[key]["label"], protocol="per-cell",
                         rmse=r["rmse"] * 100, mae=r["mae"] * 100,
                         thesis_rmse=THESIS[key]["rmse"], thesis_mae=THESIS[key]["mae"]))

        for s in (5, 25, 50):
            m = soc == s
            r = M.lobo_cv(cell[m], z[m], cn[m], soc[m], y[m], idw=True,
                          use_soc=True, use_parabola=True)
            rows.append(dict(system=key, label=THESIS[key]["label"],
                             protocol=f"single-SOC {int(s)}%",
                             rmse=r["rmse"] * 100, mae=r["mae"] * 100,
                             thesis_rmse=THESIS[key]["rmse"],
                             thesis_mae=THESIS[key]["mae"]))
    return pd.DataFrame(rows)


def run_soc_ablation(key="LMO10", bins=((5, 40), (40, 60))):
    """Section 5.3: Model A (no SOC-aware feature) vs Model B (parabolic + cross)."""
    d = pulsebat.load_system(key)
    z, cn, soc, y, cell = d["z"], d["cn"], d["soc"], d["soh"], d["cell"]
    out = []
    predA = {}
    predB = {}
    for name, kw in (("A_no_soc", dict(use_soc=False, use_parabola=False)),
                     ("B_parabola", dict(use_soc=False, use_parabola=True))):
        r = M.lobo_cv(cell, z, cn, soc, y, idw=True, return_pred=True, **kw)
        (predA if name.startswith("A") else predB)["pred"] = r["pred"]
        out.append(dict(model=name, all_rmse=r["rmse"] * 100, all_mae=r["mae"] * 100))
    for lo, hi in bins:
        m = (soc >= lo) & (soc < hi)
        ra = M.rmse(y[m], predA["pred"][m]) * 100
        rb = M.rmse(y[m], predB["pred"][m]) * 100
        out.append(dict(model="bin", bin=f"{lo}-{hi}%", rmse_A=ra, rmse_B=rb,
                        reduction_pct=100 * (ra - rb) / ra))
    return out


def run_idw_ablation(key="NMC21"):
    d = pulsebat.load_system(key)
    z, cn, soc, y, cell = d["z"], d["cn"], d["soc"], d["soh"], d["cell"]
    res = {}
    for idw in (False, True):
        r = M.lobo_cv(cell, z, cn, soc, y, idw=idw, return_pred=True)
        res[f"idw={idw}"] = dict(rmse=r["rmse"] * 100, mae=r["mae"] * 100,
                                 tail_rmse=M.rmse(y[y < 0.85], r["pred"][y < 0.85]) * 100,
                                 head_rmse=M.rmse(y[y >= 0.85], r["pred"][y >= 0.85]) * 100)
    return res


def run_weight_analysis(key="LMO10"):
    """Section 5.4: signs of the ridge weights on the physical terms."""
    d = pulsebat.load_system(key)
    z, cn, soc, y = d["z"], d["cn"], d["soc"], d["soh"]
    coef, st = M.fit_full(z, cn, soc, y, alpha=0.1, idw=True, use_soc=True,
                          use_parabola=True)
    lin = F.standardise_apply(np.hstack([F.capacity_normalise(z, cn),
                                         soc.reshape(-1, 1),
                                         F.soc_parabola(soc).reshape(-1, 1)]), *st)
    names = ["Z100'", "Z100''", "Z1'", "Z1''", "SOC", "(SOC-50)^2"]
    nh = len(names)
    lin_coef = coef[1:1 + nh]
    cross = {}
    idx = 1 + nh
    for i in range(nh):
        for j in range(i, nh):
            cross[(names[i], names[j])] = coef[idx]
            idx += 1
    return dict(linear=dict(zip(names, lin_coef.tolist())),
                cross={f"{a}*{b}": float(v) for (a, b), v in cross.items()})


if __name__ == "__main__":
    t51 = run_table51()
    print(t51.round(3).to_string(index=False))
    t51.to_csv("repro/out/table51_reproduction.csv", index=False)

    print("\n--- Section 5.3 SOC ablation (LMO 10 Ah, real SOC range 5-50%) ---")
    for r in run_soc_ablation("LMO10"):
        print("  ", r)
    for r in run_soc_ablation("NMC21", bins=((5, 40), (40, 60))):
        print("  NMC", r)

    print("\n--- Section 4.4 IDW ablation (NMC 21 Ah long tail) ---")
    print(json.dumps(run_idw_ablation("NMC21"), indent=2))

    print("\n--- Section 5.4 weight signs (LMO 10 Ah) ---")
    w = run_weight_analysis("LMO10")
    print(json.dumps(w["linear"], indent=2))
