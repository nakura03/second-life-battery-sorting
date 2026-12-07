# -*- coding: utf-8 -*-
"""画 SOC(5–85%) vs 极化电阻 R5 的真实曲线，检验 U 形先验。"""
import json
import sys

sys.path.insert(0, "repro")
sys.path.insert(0, ".")
from repro.src import plot as P

d = json.load(open("repro/out/l5_soc_high_real.json"))
cols = {"B157": "#1f77b4", "B61": "#2ca02c", "B90": "#d62728"}

img, ax = P.figure(1080, 660, box=(120, 110, 900, 540),
                   xlim=(0, 90), ylim=(1.8, 4.3),
                   title="Real 25 Ah LMO cells: 5 s polarisation resistance vs SOC",
                   xlabel="SOC (%)  [PulseBat definition: charge / nominal capacity]",
                   ylabel="R5 = (U3-U1)/I  (mOhm)")
for tag, v in d.items():
    s = [p["soc"] for p in v["points"]]
    r = [p["r5"] for p in v["points"]]
    ax.line(s, r, fill=cols[tag], width=2)
    ax.scatter(s, r, r=3, fill=cols[tag])
    ax.text(s[-1] + 1.5, r[-1], f"{tag}  SOH {v['soh']:.3f}", size=12,
            fill=cols[tag], anchor="lb")
ax.text(50, 4.15, "thesis prior: U-shape with a minimum at 50% SOC", size=12,
        fill="#666666", anchor="cb")
P.legend(img, [("B157  SOH 0.747, SOC 5-70%", cols["B157"]),
               ("B61   SOH 0.859, SOC 5-80%", cols["B61"]),
               ("B90   SOH 0.955, SOC 5-85%", cols["B90"])], xy=(150, 150))
img.save("repro/out/figures/fig7_soc_high_real.png")
print("wrote repro/out/figures/fig7_soc_high_real.png")
