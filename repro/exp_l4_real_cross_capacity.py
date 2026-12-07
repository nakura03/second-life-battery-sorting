"""§5.2 cross-capacity reproduction on REAL data, now that Zenodo is reachable.

此前 25/26 Ah 工作簿只在 Zenodo（被 DNS 屏蔽），只能用合成数据做机制验证。
2026-12-04 起 Zenodo 可经真实 IP 访问，已用 HTTP Range 从 Batch 2 抽取：

    ProcessedData_adjustable/25Ah LMO/LMO_25Ah_W_5000.xlsx   318417 B
    ProcessedData_adjustable/26Ah LMO/LMO_26Ah_W_5000.xlsx   327491 B

本脚本给出三组结果：
  A. 混合 10/25/26 Ah 的 LOBO（论文 §5.2 的协议）
  B. 与不归一化的对照
  C. LOCO-CV：整容量留出（论文没做，P1-06 要求的对照）
"""

from __future__ import annotations

import json
import sys

import numpy as np

sys.path.insert(0, ".")
from repro.src import idwridge as M, pulsebat

LMO_KEYS = ("LMO10", "LMO25", "LMO26")
THESIS = dict(overall=(6.26, 4.85), per_cap={"10": (5.3, 6.8), "25": (6.8, 0.0), "26": (6.6, 0.0)})


def stack(keys):
    zs, cns, socs, ys, cells, caps = [], [], [], [], [], []
    off = 0
    for k in keys:
        d = pulsebat.load_system(k)
        n = len(d["soh"])
        zs.append(d["z"]); cns.append(d["cn"]); socs.append(d["soc"]); ys.append(d["soh"])
        cells.append(np.array([f"{k}_{c}" for c in d["cell"]]))
        caps.append(np.full(n, float(k[3:]) if k[3:].replace('.', '').isdigit() else 0.0))
        off += n
    return (np.vstack(zs), np.concatenate(cns), np.concatenate(socs),
            np.concatenate(ys), np.concatenate(cells), np.concatenate(caps), off)


def group_cv(cell, group, z, cn, soc, y, use_soc=True, use_capacity_norm=True,
             alphas=(1e-3, 1e-2, 1e-1, 1.0, 1e1, 1e2, 1e3), inner_folds=3, seed=0):
    """留出一整个 group（LOCO），内层在训练 group 的电芯里选 alpha。"""
    cell = np.asarray(cell); group = np.asarray(group)
    pred = np.full(len(y), np.nan)
    rng = np.random.default_rng(seed)
    for g in np.unique(group):
        te = group == g
        tr = ~te
        tr_cells = np.unique(cell[tr])
        folds = np.array_split(rng.permutation(tr_cells), min(inner_folds, max(2, len(tr_cells))))
        best_a, best = alphas[0], np.inf
        for a in alphas:
            errs = []
            for f in folds:
                ite = np.isin(cell, f)
                itr = tr & ~ite
                if itr.sum() < 10:
                    continue
                phi, st = M.make_design(z[itr], cn[itr], soc[itr], use_soc=use_soc,
                                        use_capacity_norm=use_capacity_norm)
                coef = M.weighted_ridge_fit(phi, y[itr], M.idw_weights(y[itr]), a)
                phit, _ = M.make_design(z[ite], cn[ite], soc[ite], standard=st,
                                        use_soc=use_soc,
                                        use_capacity_norm=use_capacity_norm)
                errs.append(np.mean((y[ite] - phit @ coef) ** 2))
            s = float(np.mean(errs)) if errs else np.inf
            if s < best:
                best, best_a = s, a
        phi, st = M.make_design(z[tr], cn[tr], soc[tr], use_soc=use_soc,
                                use_capacity_norm=use_capacity_norm)
        coef = M.weighted_ridge_fit(phi, y[tr], M.idw_weights(y[tr]), best_a)
        phit, _ = M.make_design(z[te], cn[te], soc[te], standard=st, use_soc=use_soc,
                                use_capacity_norm=use_capacity_norm)
        pred[te] = phit @ coef
    return pred


def main():
    z, cn, soc, y, cell, cap, n = stack(LMO_KEYS)
    print(f"LMO family: {len(np.unique(cell))} cells, {n} samples, "
          f"caps={sorted(set(cap.tolist()))}, SOH {y.min():.4f}-{y.max():.4f}")
    out = {"n_cells": int(len(np.unique(cell))), "n_samples": int(n)}

    for tag, us in (("21col", False), ("28col", True)):
        r = M.lobo_cv(cell, z, cn, soc, y, idw=True, use_soc=us, use_parabola=True,
                      inner_folds=3, return_pred=True)
        row = dict(rmse=r["rmse"] * 100, mae=r["mae"] * 100, per_capacity={})
        for c in np.unique(cap):
            m = cap == c
            row["per_capacity"][f"{c:.0f}Ah"] = dict(
                rmse=M.rmse(y[m], r["pred"][m]) * 100, mae=M.mae(y[m], r["pred"][m]) * 100)
        out[f"mixed_LOBO_{tag}"] = row
        print(f"\n[A] mixed LOBO, {tag}:  RMSE {row['rmse']:.3f}%  MAE {row['mae']:.3f}%")
        for k, v in row["per_capacity"].items():
            print(f"      {k:>6s}  RMSE {v['rmse']:6.3f}%  MAE {v['mae']:6.3f}%")

    # 不归一化对照（只跑 21 列，够说明问题）
    r = M.lobo_cv(cell, z, cn, soc, y, idw=True, use_soc=False, use_parabola=True,
                  use_capacity_norm=False, inner_folds=3)
    out["mixed_LOBO_21col_no_norm"] = dict(rmse=r["rmse"] * 100, mae=r["mae"] * 100)
    print(f"\n[B] mixed LOBO, 21col, NO capacity normalisation: "
          f"RMSE {r['rmse']*100:.3f}%  MAE {r['mae']*100:.3f}%")

    # LOCO
    print("\n[C] LOCO (leave one capacity out), 21col:")
    pred = group_cv(cell, cap, z, cn, soc, y, use_soc=False, use_capacity_norm=True)
    loco = dict(rmse=M.rmse(y, pred) * 100, mae=M.mae(y, pred) * 100, per_capacity={})
    for c in np.unique(cap):
        m = cap == c
        loco["per_capacity"][f"{c:.0f}Ah"] = dict(
            rmse=M.rmse(y[m], pred[m]) * 100, mae=M.mae(y[m], pred[m]) * 100)
        print(f"      held-out {c:>4.0f} Ah:  RMSE {loco['per_capacity'][f'{c:.0f}Ah']['rmse']:6.3f}%")
    print(f"      overall: RMSE {loco['rmse']:.3f}%  MAE {loco['mae']:.3f}%")
    out["LOCO_21col"] = loco

    pred = group_cv(cell, cap, z, cn, soc, y, use_soc=True, use_capacity_norm=True)
    out["LOCO_28col"] = dict(rmse=M.rmse(y, pred) * 100, mae=M.mae(y, pred) * 100)
    print(f"\n[C2] LOCO, 28col: RMSE {out['LOCO_28col']['rmse']:.3f}%  "
          f"MAE {out['LOCO_28col']['mae']:.3f}%")

    with open("repro/out/l4_cross_capacity_real.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, default=float)
    print("\nwrote repro/out/l4_cross_capacity_real.json")

    print("\n参照 论文 §5.2：RMSE 6.26% / MAE 4.85%；分容量 5.3 / 6.8 / 6.6%")


if __name__ == "__main__":
    main()
