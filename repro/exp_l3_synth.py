"""Section 5.2-5.4 mechanism reproduction on physically generated pulse data.

The cross-capacity experiment of Section 5.2 needs the 25 Ah and 26 Ah LMO
workbooks, and the four-bin SOC ablation of Section 5.3 needs SOC levels above
50 %; neither is in the publicly reachable release (its processed features stop
at 50 % SOC, and the 25/26 Ah workbooks are on the blocked host).  Both are
therefore run on traces generated from the thesis' own second-order RC model,
where nominal capacity and SOC are controlled covariates and the true SOH is
known exactly.

What is being tested is the *architecture*, not the dataset:
  * does Z_norm = Z * C_nominal remove the capacity barrier (Section 3.4)?
  * does the (SOC-50)^2 term plus its interaction remove the SOC barrier
    (Section 3.5, Figure 5.3)?
  * do the fitted weights show the hedging signs claimed in Figure 5.4?
"""

from __future__ import annotations

import json
import sys
import numpy as np

sys.path.insert(0, "repro")
sys.path.insert(0, ".")

from repro.src import synth, pulse, idwridge as M, features as F

SOCS = [5, 15, 25, 35, 45, 55, 65, 75, 85]


def build_lmo_family(n_per_cap=10, capacities=(10.0, 25.0, 26.0), seed=1):
    rng = np.random.default_rng(seed)
    z, cn, soc, y, cell, cap = [], [], [], [], [], []
    for ci in range(n_per_cap * len(capacities)):
        c = float(capacities[ci % len(capacities)])
        soh = float(rng.uniform(*synth.MATERIALS["LMO"]["soh_range"]))
        bias = (rng.lognormal(0, 0.10), rng.lognormal(0, 0.12), rng.lognormal(0, 0.15))
        for s in SOCS:
            t, v, th = synth.simulate_pulse("LMO", soh, c, s, rng, cell_bias=bias)
            z.append(pulse.four_features(th))
            cn.append(c)
            soc.append(s)
            y.append(soh)
            cell.append(ci)
            cap.append(c)
    return (np.array(z), np.array(cn), np.array(soc), np.array(y),
            np.array(cell), np.array(cap))


def cross_capacity_experiment(z, cn, soc, y, cell, cap):
    """Section 5.2: blind test across 10/25/26 Ah with and without Z*C_nominal."""
    out = {}
    for tag, use_norm in (("with_capacity_norm", True), ("without_capacity_norm", False)):
        r = M.lobo_cv(cell, z, cn, soc, y, idw=True, use_capacity_norm=use_norm,
                      return_pred=True, inner_folds=3)
        d = dict(rmse=r["rmse"], mae=r["mae"], per_capacity={})
        for c in np.unique(cap):
            m = cap == c
            d["per_capacity"][f"{c:.0f}Ah"] = dict(
                rmse=M.rmse(y[m], r["pred"][m]), mae=M.mae(y[m], r["pred"][m]))
        out[tag] = d
    return out


def soc_ablation(z, cn, soc, y, cell, bins=((0, 40), (40, 60), (60, 80), (80, 101))):
    """Section 5.3: Model A (no SOC feature) vs Model B (parabola + cross terms)."""
    preds = {}
    for tag, kw in (("A", dict(use_soc=False, use_parabola=False)),
                    ("B", dict(use_soc=False, use_parabola=True))):
        r = M.lobo_cv(cell, z, cn, soc, y, idw=True, return_pred=True, **kw)
        preds[tag] = r["pred"]
        preds[tag + "_all"] = dict(rmse=r["rmse"], mae=r["mae"])
    rows = []
    for lo, hi in bins:
        m = (soc >= lo) & (soc < hi)
        if m.sum() == 0:
            continue
        rows.append(dict(bin=f"{lo}-{hi}", n=int(m.sum()),
                         rmse_A=M.rmse(y[m], preds["A"][m]),
                         rmse_B=M.rmse(y[m], preds["B"][m])))
    return dict(overall=dict(A=preds["A_all"], B=preds["B_all"]), bins=rows)


def weight_signs(z, cn, soc, y):
    """Section 5.4: sign and magnitude of the physical ridge weights."""
    coef, st = M.fit_full(z, cn, soc, y, alpha=0.3, idw=True, use_soc=True,
                          use_parabola=True)
    names = ["Z100_re", "Z100_im", "Z1_re", "Z1_im", "SOC", "SOC_parabola"]
    n = len(names)
    lin = coef[1:1 + n]
    cross = {}
    k = 1 + n
    for i in range(n):
        for j in range(i, n):
            cross[(names[i], names[j])] = float(coef[k])
            k += 1
    return dict(linear={nm: float(v) for nm, v in zip(names, lin)},
                cross={f"{a}*{b}": v for (a, b), v in cross.items()})


def main():
    z, cn, soc, y, cell, cap = build_lmo_family()
    print(f"synthetic LMO family: {len(np.unique(cell))} cells, {len(y)} samples, "
          f"capacities {sorted(set(cap.tolist()))}, SOH {y.min():.3f}-{y.max():.3f}")
    out = {}

    print("\n--- Section 5.2 cross-capacity blind test (thesis: RMSE 6.26%, MAE 4.85%) ---")
    cc = cross_capacity_experiment(z, cn, soc, y, cell, cap)
    out["cross_capacity"] = cc
    for tag, d in cc.items():
        print(f"  {tag:24s} RMSE={d['rmse']*100:6.3f}%  MAE={d['mae']*100:6.3f}%   " +
              "  ".join(f"{k}:{v['rmse']*100:.2f}%" for k, v in d["per_capacity"].items()))

    print("\n--- Section 5.3 SOC ablation (thesis A: 6.66/4.61/4.52/4.32, "
          "B: 5.89/3.20/2.63/2.30) ---")
    ab = soc_ablation(z, cn, soc, y, cell)
    out["soc_ablation"] = ab
    for r in ab["bins"]:
        print(f"  SOC {r['bin']:>6s}%  n={r['n']:4d}   A={r['rmse_A']*100:6.3f}%  "
              f"B={r['rmse_B']*100:6.3f}%   reduction="
              f"{100*(r['rmse_A']-r['rmse_B'])/r['rmse_A']:5.1f}%")
    print(f"  overall A={ab['overall']['A']['rmse']*100:.3f}%  "
          f"B={ab['overall']['B']['rmse']*100:.3f}%")

    print("\n--- Section 5.4 weight signs ---")
    ws = weight_signs(z, cn, soc, y)
    out["weights"] = ws
    print("  linear:", {k: round(v, 4) for k, v in ws["linear"].items()})
    print("  cross Z1_re*SOC_parabola =", round(ws["cross"]["Z1_re*SOC_parabola"], 4),
          " Z100_re*SOC_parabola =", round(ws["cross"]["Z100_re*SOC_parabola"], 4))
    print("  SOC_parabola^2 =", round(ws["cross"]["SOC_parabola*SOC_parabola"], 4))

    with open("repro/out/l3_synth.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, default=float)


if __name__ == "__main__":
    main()
