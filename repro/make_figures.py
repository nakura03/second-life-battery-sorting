"""Generate every figure used in the reproduction report (Pillow only)."""

from __future__ import annotations

import json
import math
import os
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, "repro")
sys.path.insert(0, ".")

from repro.src import (pulsebat, idwridge as M, pulse, synth, plot as P)

OUT = "repro/out/figures"
os.makedirs(OUT, exist_ok=True)

THESIS = {"LMO10": (3.24, 2.37, "LMO 10 Ah"),
          "NMC21": (2.08, 1.42, "NMC 21 Ah"),
          "LFP35": (3.90, 3.15, "LFP 35 Ah")}


def save(img, name):
    path = f"{OUT}/{name}.png"
    img.save(path)
    print("wrote", path)


# ---------------------------------------------------------------- figure 1a
def fig1a_peis():
    rng = np.random.default_rng(11)
    t, v, th = synth.simulate_pulse("NMC", 0.82, 21.0, 25.0, rng, cell_bias=None)
    i_abs = 0.5 * 21.0
    u0 = float(v[0])

    def model(p, tt):
        r0, r1, tau1, r2, tau2 = p
        on = tt < 5.0 - 1e-9
        m = np.empty_like(tt)
        m[on] = u0 + i_abs * (r0 + r1 * (1 - np.exp(-tt[on] / tau1))
                              + r2 * (1 - np.exp(-tt[on] / tau2)))
        s = np.clip(tt[~on] - 5.0, 0.0, None)
        a1 = 1 - np.exp(-5.0 / tau1)
        a2 = 1 - np.exp(-5.0 / tau2)
        m[~on] = u0 + i_abs * (r1 * a1 * np.exp(-s / tau1) + r2 * a2 * np.exp(-s / tau2))
        return m

    p, _ = pulse.bounded_least_squares(lambda q: model(q, t) - v,
                                       np.array([1e-2, 1e-2, 0.05, 5e-2, 100.0]),
                                       np.array([1e-5, 1e-6, 1e-4, 1e-5, 1.0]),
                                       np.array([1e0, 1e0, 1e2, 1e1, 1e4]))
    r0, r1, tau1, r2, tau2 = p
    fit = model(p, t)

    m = t > 0
    lt = np.log10(t[m])
    dv = (v[m] - u0) * 1e3
    dfit = (fit[m] - u0) * 1e3

    img, ax = P.figure(1080, 700, box=(130, 130, 900, 540), xlim=(-2.05, 1.95),
                       ylim=(0, 62),
                       title="(a) 100 Hz pulse response, delta-V vs time (log axis)",
                       xlabel="time since pulse start (s), log scale",
                       ylabel="V - OCV (mV)",
                       xticks=[-2, -1, 0, 1], xlabels=["0.01", "0.1", "1", "10"])
    P.Axes.scatter(ax, lt[::3], dv[::3], r=1.6, fill="#9dc3e6")
    ax.line(lt, dfit, fill="#d62728", width=2)
    ax.line([math.log10(5.0)] * 2, [0, 78], fill="#888888", width=1, dash=(5, 5))
    ax.text(math.log10(5.0) + 0.03, 74, "current removed (5 s)", size=11, anchor="lt")
    P.legend(img, [("measured (0.2 mV noise)", "#9dc3e6"),
                   (f"2nd-order RC fit: R0={r0*1e3:.2f} mohm, "
                    f"tau1={tau1*1e3:.0f} ms, tau2={tau2:.0f} s", "#d62728")],
             xy=(145, 430))
    save(img, "fig1a_peis_fit")


# ---------------------------------------------------------------- figure 1b
def fig1b_error():
    res = json.load(open("repro/out/l1_peis_validation.json"))
    labels = ["NLS, 5 s pulse + 75 s rest", "NLS, 5 s pulse", "turn points + tau prior"]
    short = ["NLS pulse+rest", "NLS 5 s pulse", "turn points + prior"]
    fe = [np.array(res[k]["median_feature_error"], dtype=float) * 100 for k in labels]
    names = ["Z100'", "Z100''", "Z1'", "Z1''"]
    cols = ["#1f77b4", "#2ca02c", "#ff7f0e"]
    img, ax = P.figure(1040, 620, box=(120, 90, 940, 520), xlim=(-0.6, 3.6),
                       ylim=(0, float(max(f.max() for f in fe)) + 4),
                       title="(b) feature reconstruction error against ground truth",
                       xlabel="reconstructed feature", ylabel="median relative error (%)",
                       xticks=[0, 1, 2, 3], xlabels=names)
    for j, (v, c) in enumerate(zip(fe, cols)):
        for k in range(4):
            ax.bar([k + (j - 1) * 0.24], [v[k]], width=0.22, fill=c)
            ax.text(k + (j - 1) * 0.24, v[k] + 0.6, f"{v[k]:.1f}", size=9, anchor="cb")
    P.legend(img, list(zip(short, cols)), xy=(240, 120))
    save(img, "fig1b_feature_error")


# ---------------------------------------------------------------- figure 2
def fig2_table51():
    df = pd.read_csv("repro/out/table51_reproduction.csv")
    systems = ["LMO10", "NMC21", "LFP35"]
    img, ax = P.figure(1060, 640, box=(110, 90, 960, 520), xlim=(-0.6, 2.6),
                       ylim=(0, 9),
                       title="Table 5.1 reproduction: SOH RMSE by material system",
                       xlabel="", ylabel="RMSE (% SOH)",
                       xticks=[0, 1, 2],
                       xlabels=[THESIS[s][2] for s in systems])
    for i, s in enumerate(systems):
        sub = df[(df.system == s)]
        th = float(sub.thesis_rmse.iloc[0])
        vals = [("thesis", th, "#8c8c8c")]
        for _, r in sub.iterrows():
            col = {"pooled": "#1f77b4", "per-cell": "#2ca02c"}.get(r.protocol, "#ff7f0e")
            vals.append((r.protocol, r.rmse, col))
        for j, (lab, val, col) in enumerate(vals):
            x = i + (j - (len(vals) - 1) / 2) * 0.16
            ax.bar([x], [val], width=0.145, fill=col)
            ax.text(x, val + 0.12, f"{val:.2f}", size=10, anchor="cb")
    P.legend(img, [("thesis Table 5.1", "#8c8c8c"), ("pooled per-sample", "#1f77b4"),
                   ("per-cell mean", "#2ca02c"),
                   ("single SOC (5 / 25 / 50 %)", "#ff7f0e")], xy=(640, 120))
    save(img, "fig2_table51")


# ---------------------------------------------------------------- figure 2b
def fig2b_table51_paper21():
    """Table 5.1 under the thesis-strict five-input / 21-column protocol."""
    df = pd.read_csv("repro/out/table51_paper21.csv")
    ref = json.load(open("repro/out/l2_protocol_audit.json"))["reference_28col"]
    systems = ["LMO10", "NMC21", "LFP35"]
    img, ax = P.figure(1060, 640, box=(110, 90, 960, 520), xlim=(-0.6, 2.6),
                       ylim=(0, 8.6),
                       title="Table 5.1: thesis claim vs 21-column vs 28-column reproduction",
                       xlabel="", ylabel="RMSE (% SOH)",
                       xticks=[0, 1, 2],
                       xlabels=[THESIS[s][2] for s in systems])
    for i, s in enumerate(systems):
        row = df[df.system == s].iloc[0]
        vals = [("thesis", float(row.thesis_rmse), "#8c8c8c"),
                ("21-col", float(row.rmse), "#1f77b4"),
                ("28-col", float(ref[s]["rmse"]), "#2ca02c")]
        for j, (lab, val, col) in enumerate(vals):
            x = i + (j - 1) * 0.22
            ax.bar([x], [val], width=0.19, fill=col)
            ax.text(x, val + 0.12, f"{val:.2f}", size=10, anchor="cb")
    P.legend(img, [("thesis Table 5.1", "#8c8c8c"),
                   ("21-col, thesis-strict 5 inputs", "#1f77b4"),
                   ("28-col, historical run (+ raw SOC)", "#2ca02c")], xy=(560, 120))
    save(img, "fig2b_table51_paper21")


# ---------------------------------------------------------------- figure 3
def fig3_diagonal():
    img, d = P.canvas(1560, 620)
    panels = []
    for key in ("LMO10", "NMC21", "LFP35"):
        dck = pulsebat.load_system(key)
        r = M.lobo_cv(dck["cell"], dck["z"], dck["cn"], dck["soc"], dck["soh"], idw=True,
                      return_pred=True, inner_folds=4)
        panels.append((key, dck["soh"], r["pred"], r["rmse"] * 100))
    d.text((60, 22), "SOH predicted vs true under leave-one-battery-out "
                     "(thesis protocol, pooled per sample)", font=P._font(18, True),
           fill="#111111")
    for i, (key, y, pred, rm) in enumerate(panels):
        x0 = 110 + i * 480
        ax = P.Axes(img, d, (x0, 80, x0 + 380, 500), (0.5, 1.02), (0.5, 1.02),
                    title="", xlabel="", ylabel="", xticks=[0.5, 0.6, 0.7, 0.8, 0.9, 1.0])
        ax.line([0.5, 1.02], [0.5, 1.02], fill="#aaaaaa", width=1, dash=(6, 6))
        P.Axes.scatter(ax, y, pred, r=2.6, fill=P.PALETTE[i])
        d.text((x0, 520), THESIS[key][2], font=P._font(14, True), fill="#111111")
        d.text((x0 + 150, 520), f"RMSE {rm:.2f}%   (thesis {THESIS[key][0]:.2f}%)",
               font=P._font(13), fill="#333333")
        if i == 0:
            d.text((x0 + 80, 552), "true SOH  ->", font=P._font(12), fill="#555555")
    d.text((500, 582), "x: true SOH,  y: predicted SOH", font=P._font(12), fill="#555555")
    save(img, "fig3_diagonal")


# ---------------------------------------------------------------- figure 4
def fig4_cross_capacity():
    res = json.load(open("repro/out/l3_synth.json"))["cross_capacity"]
    w, wo = res["with_capacity_norm"], res["without_capacity_norm"]
    keys = ("10Ah", "25Ah", "26Ah")
    vals_w = [w["rmse"] * 100] + [w["per_capacity"][k]["rmse"] * 100 for k in keys]
    vals_wo = [wo["rmse"] * 100] + [wo["per_capacity"][k]["rmse"] * 100 for k in keys]
    img, ax = P.figure(1060, 660, box=(120, 110, 980, 540), xlim=(-0.6, 3.6),
                       ylim=(0, 20),
                       title="Section 5.2: cross-capacity blind test (10 / 25 / 26 Ah mixed)",
                       xlabel="", ylabel="RMSE (% SOH)",
                       xticks=[0, 1, 2, 3], xlabels=["overall", "10 Ah", "25 Ah", "26 Ah"])
    for i in range(4):
        ax.bar([i - 0.19], [vals_w[i]], width=0.34, fill="#1f77b4")
        ax.bar([i + 0.19], [vals_wo[i]], width=0.34, fill="#d62728")
        ax.text(i - 0.19, vals_w[i] + 0.3, f"{vals_w[i]:.2f}", size=11, anchor="cb")
        ax.text(i + 0.19, vals_wo[i] + 0.3, f"{vals_wo[i]:.2f}", size=11, anchor="cb")
    for i, v in enumerate([6.26, 5.3, 6.8, 6.6]):
        ax.scatter([i - 0.19], [v], r=5, fill="#f2f2f2", outline="#333333")
    P.legend(img, [("Z_norm = Z x C_nominal (Section 3.4)", "#1f77b4"),
                   ("raw Z, no normalisation", "#d62728"),
                   ("thesis Figure 5.2 (overall 6.26 %)", "#f2f2f2")], xy=(150, 128))
    save(img, "fig4_cross_capacity")


# ---------------------------------------------------------------- figure 5
def fig5_soc_ablation():
    res = json.load(open("repro/out/l3_synth.json"))["soc_ablation"]["bins"]
    thesis = dict(zip(["0-40", "40-60", "60-80", "80-101"],
                      [(6.66, 5.89), (4.61, 3.20), (4.52, 2.63), (4.32, 2.30)]))
    img, ax = P.figure(1100, 640, box=(110, 90, 1020, 520), xlim=(-0.6, 3.6),
                       ylim=(0, 10),
                       title="Section 5.3: parabolic decoupling ablation by SOC range",
                       xlabel="", ylabel="RMSE (% SOH)",
                       xticks=[0, 1, 2, 3],
                       xlabels=["0-40 %", "40-60 %", "60-80 %", "80-100 %"])
    for i, r in enumerate(res):
        b = r["bin"]
        ax.bar([i - 0.19], [r["rmse_A"] * 100], width=0.32, fill="#d62728")
        ax.bar([i + 0.19], [r["rmse_B"] * 100], width=0.32, fill="#1f77b4")
        ax.text(i - 0.19, r["rmse_A"] * 100 + 0.15, f"{r['rmse_A']*100:.2f}", size=10,
                anchor="cb")
        ax.text(i + 0.19, r["rmse_B"] * 100 + 0.15, f"{r['rmse_B']*100:.2f}", size=10,
                anchor="cb")
        if b in thesis:
            ta, tb = thesis[b]
            ax.scatter([i - 0.19], [ta], r=4, fill="#f2f2f2", outline="#555555")
            ax.scatter([i + 0.19], [tb], r=4, fill="#f2f2f2", outline="#555555")
    P.legend(img, [("Model A: no SOC-aware feature", "#d62728"),
                   ("Model B: + (SOC-50)^2 and cross terms", "#1f77b4"),
                   ("thesis Figure 5.3 values", "#f2f2f2")], xy=(150, 105))
    save(img, "fig5_soc_ablation")


# ---------------------------------------------------------------- figure 6
def fig6_weights():
    res = json.load(open("repro/out/l3_synth.json"))["weights"]
    items = [("Z100'", res["linear"]["Z100_re"]), ("Z100''", res["linear"]["Z100_im"]),
             ("Z1'", res["linear"]["Z1_re"]), ("Z1''", res["linear"]["Z1_im"]),
             ("SOC", res["linear"]["SOC"]),
             ("(SOC-50)^2", res["linear"]["SOC_parabola"]),
             ("Z1' x (SOC-50)^2", res["cross"]["Z1_re*SOC_parabola"]),
             ("Z100' x (SOC-50)^2", res["cross"]["Z100_re*SOC_parabola"])]
    img, ax = P.figure(1180, 620, box=(110, 90, 1120, 500), xlim=(-0.6, len(items) - 0.4),
                       ylim=(-0.085, 0.065),
                       title="Section 5.4: standardised ridge weights (synthetic LMO family)",
                       xlabel="", ylabel="weight",
                       xticks=list(range(len(items))),
                       xlabels=[lab for lab, _ in items])
    for i, (lab, val) in enumerate(items):
        col = "#d62728" if val < 0 else "#1f77b4"
        ax.bar([i], [val], width=0.58, fill=col)
        ax.text(i, val + (0.004 if val > 0 else -0.004), f"{val:+.3f}", size=10,
                anchor="cb" if val > 0 else "ct")
    save(img, "fig6_weights")


if __name__ == "__main__":
    fig1a_peis()
    fig1b_error()
    fig2_table51()
    if os.path.exists("repro/out/table51_paper21.csv"):
        fig2b_table51_paper21()
    fig3_diagonal()
    fig4_cross_capacity()
    fig5_soc_ablation()
    fig6_weights()


