"""SOC > 50% 的真实极化曲线：论文 U 形先验的实证检验。

数据：从 Zenodo Batch 2 用 HTTP Range 抽取的原始 xlsx（工步层），
三只 25 Ah LMO 电芯，SOH 分别 0.747 / 0.859 / 0.955，SOC 覆盖到 70 / 80 / 85%。

口径：5 s、0.5C 充电脉冲，I = 0.5 × 25 = 12.5 A
      R0   = 0.5[(U2-U1)/I + (U3-U4)/I]
      R5   = (U3-U1)/I          （5 s 时刻的总极化电阻）
      Rpol = R5 - R0
"""
from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, ".")
sys.path.insert(0, "repro/tools")
from workstep import extract_features, read_sheet, to_matrix

CN = 25.0
I = 0.5 * CN

CELLS = [
    ("B157", "data/raw/LMO25_B157_SOC5-70.xlsx", "515100102714", 70),
    ("B61", "data/raw/LMO25_B61_SOC5-80.xlsx", "515093002193", 80),
    ("B90", "data/raw/LMO25_B90_SOC5-85.xlsx", "515092905201", 85),
]


def analyse(path, cell_id, soc_max):
    rows = read_sheet(path, "工步层")
    mat = to_matrix(rows)
    feats = extract_features(mat, soc_list=tuple(range(5, soc_max + 1, 5)), pt=5)
    out = []
    for f in feats:
        u1, u2, u3, u4, u5 = (f[f"U{i}"] for i in (1, 2, 3, 4, 5))
        r0 = 0.5 * ((u2 - u1) / I + (u3 - u4) / I)
        r5 = (u3 - u1) / I
        out.append(dict(soc=f["SOC"], u1=u1, r0=r0 * 1e3, r5=r5 * 1e3, rpol=(r5 - r0) * 1e3))
    return out


def main():
    ref = pd.read_excel("data/pulsebat/LMO_25Ah_W_5000.xlsx", sheet_name="SOC ALL")
    soh_of = ref.groupby("ID")["SOH"].first()

    res = {}
    print("%-6s %-7s %-6s %s" % ("cell", "SOH", "SOCmax", "R5(mOhm) by SOC"))
    for tag, path, cid, smax in CELLS:
        rec = analyse(path, cid, smax)
        soh = float(soh_of.loc[int(cid)]) if int(cid) in soh_of.index else float("nan")
        res[tag] = dict(soh=soh, id=cid, points=rec)
        s = "  ".join(f"{r['soc']:>3d}:{r['r5']:.2f}" for r in rec)
        print("%-6s %-7.4f %-6d %s" % (tag, soh, smax, s))

    # 共同 SOC 区段上的形状判定
    print("\n=== U 形检验（共同覆盖 SOC 段）===")
    for tag, d in res.items():
        pts = d["points"]
        s = np.array([p["soc"] for p in pts])
        r5 = np.array([p["r5"] for p in pts])
        r0 = np.array([p["r0"] for p in pts])
        lo, hi = s.min(), s.max()
        i_min = int(np.argmin(r5))
        print(f"{tag} (SOH {d['soh']:.3f}, SOC {lo:.0f}-{hi:.0f}%):")
        print(f"    R5 最小在 SOC={s[i_min]:.0f}%（值 {r5[i_min]:.3f} mΩ），"
              f"最大 {r5.max():.3f} mΩ，变化 {100*(r5.max()-r5.min())/r5.mean():.1f}%")
        print(f"    R0 从 {r0[0]:.3f} → {r0[-1]:.3f} mΩ（{'下降' if r0[-1] < r0[0] else '上升'}）")
        # 是否存在"中间低、两端高"：最低点是否落在中间 1/3
        mid_lo, mid_hi = lo + (hi - lo) / 3, hi - (hi - lo) / 3
        u_shape = (mid_lo <= s[i_min] <= mid_hi) and r5[0] > r5[i_min] and r5[-1] > r5[i_min]
        print(f"    中间低两端高？ {'是' if u_shape else '否'}"
              f"（末端 {r5[-1]:.3f} vs 最低 {r5[i_min]:.3f} → "
              f"{'末端回升' if r5[-1] > r5[i_min] * 1.02 else '末端未回升'}）")

    with open("repro/out/l5_soc_high_real.json", "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2, default=float)
    print("\nwrote repro/out/l5_soc_high_real.json")


if __name__ == "__main__":
    main()
