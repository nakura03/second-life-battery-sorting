"""Build the single-file editorial briefing from the experiment outputs.

    python tools/build_briefing.py

Reads `tools/briefing_template.html`, replaces the {{CHART_*}} placeholders with
inline SVG generated here from `repro/out/*.json|csv`, and writes
`briefing.html`.  Standard library only; the output has no external assets,
fonts, scripts or network calls.
"""

from __future__ import annotations

import csv
import json
import math
import os
from html import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "repro", "out")


def load_json(name):
    with open(os.path.join(OUT, name), encoding="utf-8") as f:
        return json.load(f)


def load_csv(name):
    with open(os.path.join(OUT, name), encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


# --------------------------------------------------------------------------
# small SVG helpers
# --------------------------------------------------------------------------
def svg(body, w, h, aria, cls="chart"):
    return (f'<svg class="{cls}" viewBox="0 0 {w} {h}" role="img" '
            f'aria-label="{escape(aria)}" xmlns="http://www.w3.org/2000/svg">{body}</svg>')


def t(x, y, s, cls="tick", anchor="middle", extra=""):
    return (f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" '
            f'text-anchor="{anchor}" {extra}>{escape(str(s))}</text>')


def ln(x1, y1, x2, y2, cls="axis", extra=""):
    return (f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'class="{cls}" {extra}/>')


def rect(x, y, w, h, fill, extra=""):
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" '
            f'height="{max(h, 0):.1f}" fill="{fill}" {extra}/>')


def circle(x, y, r, fill, extra=""):
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" {extra}/>'


def fmt(v, d=2):
    return f"{v:.{d}f}"


# --------------------------------------------------------------------------
# 0. hero: thesis claim vs strict reproduction
# --------------------------------------------------------------------------
def chart_dumbbell():
    t51 = {r["system"]: r for r in load_json("l2_protocol_audit.json")["table51_paper21"]}
    rows = [("LMO10", "LMO 10 Ah", 80), ("NMC21", "NMC 21 Ah", 150),
            ("LFP35", "LFP 35 Ah", 220)]
    W, H = 960, 310
    left, right = 200, 70
    x = lambda v: left + v / 8.0 * (W - left - right)
    b = []
    # grid + axis
    for tick in range(0, 9, 2):
        b.append(ln(x(tick), 38, x(tick), 258, "grid"))
        b.append(t(x(tick), 285, f"{tick}", "tick"))
    b.append(ln(left, 258, W - right, 258, "axis"))
    b.append(t((left + W - right) / 2, 307, "SOH RMSE（百分点，越低越好）", "note"))
    b.append(circle(left - 4, 40, 5, "var(--faint)"))
    b.append(t(left + 8, 44, "论文声称", "note", "start"))
    b.append(circle(left + 92, 40, 5, "var(--accent)"))
    b.append(t(left + 104, 44, "本次复现", "note", "start"))
    for key, label, y in rows:
        r = t51[key]
        th, ours = float(r["thesis_rmse"]), float(r["rmse"])
        b.append(t(left - 28, y + 5, label, "ttl", "end"))
        b.append(ln(x(th), y, x(ours), y, "axis", 'stroke="var(--rule)" stroke-width="6"'))
        b.append(circle(x(th), y, 7, "var(--faint)"))
        b.append(circle(x(ours), y, 8, "var(--accent)"))
        b.append(t(x(th), y - 20, fmt(th), "val"))
        near_right = x(ours) > W - right - 40
        b.append(t(x(ours) - (10 if near_right else 0), y - 20, fmt(ours), "val",
                   "end" if near_right else "start"))
        d = ours - th
        b.append(t((x(th) + x(ours)) / 2, y + 26,
                   f"{d:+.2f} pp", "note",
                   'fill="var(--accent)" font-weight="600"'))
    return svg("".join(b), W, H,
               "哑铃图：三个体系的论文 RMSE 与复现 RMSE，LMO 10 Ah 差距最大")


# --------------------------------------------------------------------------
# 1. pipeline diagram
# --------------------------------------------------------------------------
def chart_pipeline():
    W, H = 960, 356
    boxes = [
        (30, 60, "5 s 直流脉冲", "100 Hz · 0.5C", "var(--teal)"),
        (265, 60, "二阶 RC 拟合", "R0 R1 C1 R2 C2", "var(--teal)"),
        (500, 60, "反演两个频点", "100 Hz / 1 Hz → 4 特征", "var(--gold)"),
        (735, 60, "× 额定容量", "Z × C_nominal", "var(--gold)"),
        (735, 205, "(SOC−50)²", "抛物线去耦", "var(--gold)"),
        (500, 205, "二阶升阶", "5 输入 → 21 列", "var(--accent)"),
        (265, 205, "岭回归 + IDW", "逆密度加权", "var(--accent)"),
        (30, 205, "LOBO-CV", "留一只物理电芯", "var(--ink)"),
    ]
    b = []
    for x, y, title, sub, col in boxes:
        b.append(rect(x, y, 195, 78, "var(--card)",
                      'stroke="var(--rule)" stroke-width="1" rx="3"'))
        b.append(rect(x, y, 4, 78, col))
        b.append(t(x + 16, y + 31, title, "ttl", "start"))
        b.append(t(x + 16, y + 55, sub, "note", "start"))
    # arrows, row 1
    for x0 in (225, 460, 695):
        b.append(ln(x0 + 6, 99, x0 + 33, 99, "arrow", 'marker-end="url(#ar)"'))
    # down from box 4 to box 5
    b.append(ln(832, 138, 832, 196, "arrow", 'marker-end="url(#ar)"'))
    # row 2 right-to-left
    for x0 in (730, 495, 230):
        b.append(ln(x0 - 6, 244, x0 - 33, 244, "arrow", 'marker-end="url(#ar)"'))
    b.append(t(480, 332, "每一步都可单独替换：我们替换了第 2–3 步的提取方式、第 5 步的 SOC 表达，以及第 6 步的列数。",
               "note"))
    defs = ('<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" '
            'markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
            '<path d="M 0 0 L 10 5 L 0 10 z" fill="var(--muted)"/></marker></defs>')
    return svg(defs + "".join(b), W, H,
               "流程图：从 5 秒脉冲到 SOH 预测的八步流水线")


# --------------------------------------------------------------------------
# 2. protocol comparison
# --------------------------------------------------------------------------
def chart_protocol():
    t51 = {r["system"]: r for r in load_json("l2_protocol_audit.json")["table51_paper21"]}
    ref = load_json("l2_protocol_audit.json")["reference_28col"]
    groups = [("LMO10", "LMO 10 Ah"), ("NMC21", "NMC 21 Ah"), ("LFP35", "LFP 35 Ah")]
    W, H = 960, 370
    left, right, top, bottom = 80, 50, 60, 70
    ymax = 8.5
    y = lambda v: (H - bottom) - v / ymax * (H - bottom - top)
    centers = [230, 480, 730]
    b = []
    for tick in range(0, 9, 2):
        b.append(ln(left, y(tick), W - right, y(tick), "grid"))
        b.append(t(left - 12, y(tick) + 4, str(tick), "tick", "end"))
    b.append(ln(left, y(0), W - right, y(0), "axis"))
    b.append(t(24, 38, "RMSE（百分点）", "note", "start"))
    for (key, label), cx in zip(groups, centers):
        vals = [("论文", float(t51[key]["thesis_rmse"]), "var(--faint)"),
                ("21 列", float(t51[key]["rmse"]), "var(--accent)"),
                ("28 列", float(ref[key]["rmse"]), "var(--teal)")]
        for i, (lab, v, col) in enumerate(vals):
            bx = cx + (i - 1) * 52
            b.append(rect(bx - 20, y(v), 40, y(0) - y(v), col))
            b.append(t(bx, y(v) - 8, fmt(v), "val"))
        b.append(t(cx, H - 38, label, "ttl"))
    b.append(t(80, H - 8, "21 列 = 论文规格（4 阻抗 + 抛物线）；28 列 = 早期脚本多加原始 SOC。", "note", "start"))
    b.append(rect(690, 78, 12, 12, "var(--faint)"))
    b.append(t(708, 88, "论文", "note", "start"))
    b.append(rect(760, 78, 12, 12, "var(--accent)"))
    b.append(t(778, 88, "21 列", "note", "start"))
    b.append(rect(830, 78, 12, 12, "var(--teal)"))
    b.append(t(848, 88, "28 列", "note", "start"))
    return svg("".join(b), W, H,
               "分组柱状图：三个体系在论文、21 列与 28 列下的 RMSE")


# --------------------------------------------------------------------------
# 3. LMO: three routes back to the thesis number
# --------------------------------------------------------------------------
def chart_lmo_paths():
    audit = load_json("l2_protocol_audit.json")
    d = audit["lmo10_diagnosis"]["ablation"]
    one = audit["single_soc_paper21"]["LMO10"]
    rows = [
        ("基线 · 跨 10 档 SOC 池化", d["baseline_21col"]["rmse"], "var(--accent)"),
        ("协议 · 仅评 50 % SOC", one["50"]["rmse"], "var(--gold)"),
        ("协议 · 仅评 5 % SOC", one["5"]["rmse"], "var(--gold)"),
        ("特征 · + U1（全 SOC）", d["plus_u1_28col"]["rmse"], "var(--teal)"),
        ("特征 · 只用 U1 + 抛物线", d["u1_only"]["rmse"], "var(--teal)"),
    ]
    W, H = 960, 360
    left, right = 320, 90
    ymax = 8.2
    x = lambda v: left + v / ymax * (W - left - right)
    b = []
    for tick in range(0, 9, 2):
        b.append(ln(x(tick), 40, x(tick), 288, "grid"))
        b.append(t(x(tick), 314, str(tick), "tick"))
    b.append(ln(left, 288, W - right, 288, "axis"))
    b.append(t(left, 350, "LOBO-CV RMSE（百分点）", "note", "start"))
    for i, (label, v, col) in enumerate(rows):
        yy = 66 + i * 48
        b.append(t(left - 16, yy + 5, label, "tick", "end", 'fill="var(--ink)"'))
        b.append(rect(left, yy - 15, x(v) - left, 30, col, 'rx="2"'))
        b.append(t(x(v) + 9, yy + 5, fmt(v), "val", "start"))
    th = 3.24
    b.append(ln(x(th), 40, x(th), 302, "zero", 'stroke="var(--faint)"'))
    b.append(t(x(th) + 7, 34, "论文 3.24", "note", "start", 'fill="var(--faint)"'))
    return svg("".join(b), W, H,
               "条形图：LMO 基线 7.34，仅 50% SOC 为 3.08，仅 5% SOC 为 3.61，加 U1 为 2.63，只用 U1 为 3.90")


# --------------------------------------------------------------------------
# 4. correlation sign flip
# --------------------------------------------------------------------------
def chart_corr():
    corr = load_json("l2_protocol_audit.json")["lmo10_diagnosis"]["z1_corr_by_soc"]
    pts = [(int(k), float(v["corr_z1_soh"])) for k, v in sorted(corr.items(), key=lambda kv: int(kv[0]))]
    W, H = 960, 340
    left, right, top, bottom = 100, 90, 40, 70
    x = lambda s: left + (s - 5) / 45 * (W - left - right)
    y = lambda r: (H - bottom) - (r + 0.8) / 1.6 * (H - bottom - top)
    b = []
    for tick in (-0.8, -0.4, 0, 0.4, 0.8):
        b.append(ln(left, y(tick), W - right, y(tick), "grid" if tick else "zero"))
        b.append(t(left - 12, y(tick) + 4, f"{tick:+.1f}", "tick", "end"))
    for tick in (5, 15, 25, 35, 45, 50):
        b.append(t(x(tick), H - 44, f"{tick}%", "tick"))
    b.append(ln(left, y(0), W - right, y(0), "zero"))
    b.append(t(left, 26, "容量归一化 Z1′ 与 SOH 的相关系数", "note", "start"))
    b.append(t((left + W - right) / 2, H - 10, "测试 SOC 档位", "note"))
    path = " ".join(("M" if i == 0 else "L") + f"{x(s):.1f},{y(r):.1f}"
                    for i, (s, r) in enumerate(pts))
    b.append(f'<path d="{path}" fill="none" stroke="var(--accent)" stroke-width="2.5"/>')
    for s, r in pts:
        b.append(circle(x(s), y(r), 6, "var(--accent)"))
    b.append(t(x(5) + 8, y(0.65) - 10, "+0.65", "val", "start",
               'fill="var(--teal)"'))
    b.append(t(x(50) - 8, y(-0.70) + 22, "−0.70", "val", "end",
               'fill="var(--teal)"'))
    b.append(t(x(28), y(0.92), "同一特征：低 SOC 时“越大越新”，高 SOC 时“越大越旧”",
               "note", 'fill="var(--muted)"'))
    return svg("".join(b), W, H,
               "折线图：Z1 与 SOH 的相关系数从 5% SOC 的 +0.65 降到 50% SOC 的 -0.70")


# --------------------------------------------------------------------------
# 5. singular-value spectrum
# --------------------------------------------------------------------------
def chart_svd():
    series = {
        "LMO 10 Ah": [54.18, 29.40, 0.3666, 9.2e-14],
        "NMC 21 Ah": [40.51, 20.83, 2.238, 4.7e-14],
        "LFP 35 Ah": [46.24, 9.40, 3.618, 1.9e-13],
    }
    W, H = 960, 400
    left, right, top, bottom = 100, 210, 50, 80
    x = lambda i: left + (i - 1) / 3 * (W - left - right)
    y = lambda v: (H - bottom) - ((math.log10(v) + 15) / 17) * (H - bottom - top)
    cols = ["var(--accent)", "var(--teal)", "var(--gold)"]
    b = []
    for e in (-15, -10, -5, 0):
        b.append(ln(left, y(10 ** e), W - right, y(10 ** e), "grid"))
        b.append(t(left - 12, y(10 ** e) + 4, f"1e{e}" if e else "1", "tick", "end"))
    for i in range(1, 5):
        b.append(t(x(i), H - 50, f"σ{i}", "tick"))
    b.append(t(left, 26, "标准化后设计矩阵的奇异值（对数轴）", "note", "start"))
    b.append(ln(left, y(1e-12), W - right, y(1e-12), "zero"))
    b.append(t(left + 6, y(1e-12) - 8, "≈ 机器精度：σ4 是构造性零", "note", "start",
               'fill="var(--faint)"'))
    for (name, vals), col in zip(series.items(), cols):
        path = " ".join(("M" if i == 0 else "L") + f"{x(i+1):.1f},{y(v):.1f}"
                        for i, v in enumerate(vals))
        b.append(f'<path d="{path}" fill="none" stroke="{col}" stroke-width="2.4"/>')
        for i, v in enumerate(vals):
            b.append(circle(x(i + 1), y(v), 5.5, col))
    # legend at the right, away from the σ4 cluster
    for i, ((name, _), col) in enumerate(zip(series.items(), cols)):
        yy = 100 + i * 30
        b.append(ln(700, yy, 728, yy, "axis", f'stroke="{col}" stroke-width="2.4"'))
        b.append(circle(714, yy, 4, col))
        b.append(t(740, yy + 4, name, "tick", "start", 'fill="var(--ink)"'))
    b.append(t(left, H - 14, "σ3 只解释 0.003 %–0.58 % 的方差 → 有效维度约 2–3", "note", "start"))
    return svg("".join(b), W, H,
               "折线图：三个体系标准化设计矩阵的四个奇异值，第四个落在机器精度")


# --------------------------------------------------------------------------
# 6. cross-capacity + LOCO
# --------------------------------------------------------------------------
def chart_cross():
    d = load_json("l4_cross_capacity_real.json")
    caps = ["10Ah", "25Ah", "26Ah"]
    thesis = {"10Ah": 5.3, "25Ah": 6.8, "26Ah": 6.6}
    W, H = 960, 430
    b = []
    # left panel: mixed LOBO
    lx0, lx1, top, bottom = 80, 455, 90, 330
    ymax = 16
    y = lambda v: bottom - v / ymax * (bottom - top)
    b.append(t(lx0, 54, "A · 混合 LOBO（论文 §5.2 协议）", "ttl", "start"))
    for tick in (0, 4, 8, 12, 16):
        b.append(ln(lx0, y(tick), lx1, y(tick), "grid"))
        b.append(t(lx0 - 10, y(tick) + 4, str(tick), "tick", "end"))
    for i, c in enumerate(caps):
        cx = lx0 + 62 + i * 108
        th = thesis[c]
        ours = d["mixed_LOBO_21col"]["per_capacity"][c]["rmse"]
        b.append(rect(cx - 26, y(th), 24, y(0) - y(th), "var(--faint)"))
        b.append(rect(cx + 2, y(ours), 24, y(0) - y(ours), "var(--accent)"))
        b.append(t(cx - 14, y(th) - 7, fmt(th, 1), "val"))
        b.append(t(cx + 14, y(ours) - 7, fmt(ours, 1), "val"))
        b.append(t(cx, bottom + 24, c.replace("Ah", " Ah"), "tick"))
    # right panel: LOCO
    rx0, rx1 = 590, 900
    y2max = 55
    y2 = lambda v: bottom - v / y2max * (bottom - top)
    b.append(t(rx0 - 30, 54, "B · LOCO（留出整个规格，论文未做）", "ttl", "start"))
    for tick in (0, 15, 30, 45):
        b.append(ln(rx0, y2(tick), rx1, y2(tick), "grid"))
        b.append(t(rx0 - 10, y2(tick) + 4, str(tick), "tick", "end"))
    for i, c in enumerate(caps):
        cx = rx0 + 52 + i * 100
        v = d["LOCO_21col"]["per_capacity"][c]["rmse"]
        b.append(rect(cx - 20, y2(v), 40, y2(0) - y2(v), "var(--teal)"))
        b.append(t(cx, y2(v) - 8, fmt(v, 1), "val"))
        b.append(t(cx, bottom + 24, c.replace("Ah", " Ah"), "tick"))
    b.append(t(rx0 + 10, 372, "留出 10 Ah 时：不归一化 260.6 → 归一化 47.2（仍不可用）", "note", "start",
               'fill="var(--muted)"'))
    b.append(rect(600, 396, 12, 12, "var(--faint)"))
    b.append(t(618, 406, "论文", "note", "start"))
    b.append(rect(670, 396, 12, 12, "var(--accent)"))
    b.append(t(688, 406, "复现（混合 LOBO）", "note", "start"))
    b.append(rect(810, 396, 12, 12, "var(--teal)"))
    b.append(t(828, 406, "复现（LOCO）", "note", "start"))
    return svg("".join(b), W, H,
               "双面板柱状图：混合 LOBO 与 LOCO 下各容量规格的 RMSE")


# --------------------------------------------------------------------------
# 7. real SOC polarisation curves
# --------------------------------------------------------------------------
def chart_soc():
    d = load_json("l5_soc_high_real.json")
    meta = {"B157": ("B157 · SOH 74.7%", "var(--accent)"),
            "B61": ("B61 · SOH 85.9%", "var(--teal)"),
            "B90": ("B90 · SOH 95.5%", "var(--gold)")}
    W, H = 960, 400
    left, right, top, bottom = 90, 130, 40, 70
    x = lambda s: left + (s - 5) / 80 * (W - left - right)
    y = lambda r: (H - bottom) - (r - 2.0) / 2.1 * (H - bottom - top)
    b = []
    # bands
    b.append(rect(x(5), top, x(15) - x(5), H - bottom - top, "var(--gold)", 'opacity="0.07"'))
    b.append(rect(x(55), top, x(85) - x(55), H - bottom - top, "var(--teal)", 'opacity="0.06"'))
    for tick in (2.0, 2.5, 3.0, 3.5, 4.0):
        b.append(ln(left, y(tick), W - right, y(tick), "grid"))
        b.append(t(left - 12, y(tick) + 4, f"{tick:.1f}", "tick", "end"))
    for tick in (5, 15, 25, 35, 45, 55, 65, 75, 85):
        b.append(t(x(tick), H - 44, f"{tick}", "tick"))
    b.append(t((left + W - right) / 2, H - 10, "SOC（% 额定容量）", "note"))
    b.append(t(left, 26, "5 s 脉冲的总极化电阻 R5（mΩ）", "note", "start"))
    b.append(t(x(10), 62, "低 SOC 一致抬升 15–49%", "note", 'fill="var(--gold)"'))
    b.append(t(x(70), 62, "高 SOC 无一致回升", "note", 'fill="var(--teal)"'))
    for key, (label, col) in meta.items():
        pts = sorted((p["soc"], p["r5"]) for p in d[key]["points"])
        path = " ".join(("M" if i == 0 else "L") + f"{x(s):.1f},{y(r):.1f}"
                        for i, (s, r) in enumerate(pts))
        b.append(f'<path d="{path}" fill="none" stroke="{col}" stroke-width="2.2"/>')
        for s, r in pts:
            b.append(circle(x(s), y(r), 3.2, col))
        s_end, r_end = pts[-1]
        b.append(t(x(s_end) + 12, y(r_end) + 4, label, "tick", "start", 'fill="var(--ink)"'))
    return svg("".join(b), W, H,
               "三条 25 Ah 电芯的 R5 随 SOC 变化曲线，低 SOC 抬升、高 SOC 不回升")


# --------------------------------------------------------------------------
# 8. two extraction paths
# --------------------------------------------------------------------------
def chart_twopath():
    d = load_json("l8_summary.json")["per_feature"]
    rows = [("Z100′（实部）", "Z100_re", "0.052", "var(--teal)"),
            ("Z100″（虚部）", "Z100_im", "0.036", "var(--accent)"),
            ("Z1′（实部）", "Z1_re", "0.279", "var(--teal)"),
            ("Z1″（虚部）", "Z1_im", "0.055", "var(--accent)")]
    W, H = 960, 320
    left, right = 280, 150
    xmax = 100
    x = lambda v: left + v / xmax * (W - left - right)
    b = []
    for tick in (0, 25, 50, 75, 100):
        b.append(ln(x(tick), 40, x(tick), 250, "grid"))
        b.append(t(x(tick), 276, f"{tick}%", "tick"))
    b.append(ln(left, 250, W - right, 250, "axis"))
    for i, (label, key, mdiff, col) in enumerate(rows):
        yy = 72 + i * 50
        v = float(d[key]["median_absolute_percent"])
        b.append(t(left - 16, yy + 5, label, "tick", "end", 'fill="var(--ink)"'))
        b.append(rect(left, yy - 14, x(v) - left, 28, col, 'rx="2"'))
        b.append(t(x(v) + 9, yy + 5, f"{v:.1f}%", "val", "start"))
        b.append(t(W - 12, yy + 5, f"{mdiff} mΩ", "note", "end"))
    b.append(t(left, 310, "中位绝对相对差；47 个 SOC 档 × 4 个分量 = 188 个配对值。", "note", "start"))
    b.append(t(W - 12, 310, "绝对差", "note", "end"))
    return svg("".join(b), W, H,
               "条形图：两种阻抗提取法在四个分量上的中位相对差，虚部差异最大")


# --------------------------------------------------------------------------
# 9. digitised Fig 5.1(a)
# --------------------------------------------------------------------------
def chart_scatter():
    pts = load_csv("l7_fig51_points.csv")
    W, H = 900, 560
    left, right, top, bottom = 90, 60, 60, 80
    x = lambda v: left + (v - 0.45) / 0.55 * (W - left - right)
    y = lambda v: (H - bottom) - (v - 0.45) / 0.55 * (H - bottom - top)
    b = []
    # +/- 5 pp guide lines around the identity line
    b.append(ln(x(0.45), y(0.50), x(0.95), y(1.0), "zero", 'stroke="var(--accent)" opacity="0.3"'))
    b.append(ln(x(0.50), y(0.45), x(1.0), y(0.95), "zero", 'stroke="var(--accent)" opacity="0.3"'))
    b.append(t(x(0.53), y(0.63), "±5 pp", "note", "start", 'fill="var(--faint)"'))
    for tick in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        b.append(ln(x(tick), top, x(tick), H - bottom, "grid"))
        b.append(ln(left, y(tick), W - right, y(tick), "grid"))
        b.append(t(x(tick), H - 50, f"{tick:.1f}", "tick"))
        b.append(t(left - 12, y(tick) + 4, f"{tick:.1f}", "tick", "end"))
    b.append(ln(left, y(0.45), W - right, y(0.45), "axis"))
    b.append(ln(left, y(0.45), left, top, "axis"))
    b.append(ln(x(0.45), y(0.45), x(1.0), y(1.0), "zero"))
    b.append(t(x(0.93), y(0.86), "y = x", "note", "start", 'fill="var(--faint)"'))
    for p in pts:
        b.append(circle(x(float(p["true_soh"])), y(float(p["predicted_soh"])), 6,
                        "var(--accent)", 'opacity="0.78"'))
    b.append(t(left, 30, "图 5.1(a) 的 16 个可分辨标记", "ttl", "start"))
    b.append(t(W - right, 30, "RMSE 6.13 · MAE 5.17", "ttl", "end",
               'fill="var(--accent)"'))
    b.append(t(left, H - 16, "横轴：真实 SOH；纵轴：图上的预测 SOH。印刷值为 3.24 / 2.37。",
               "note", "start"))
    return svg("".join(b), W, H,
               "散点图：从论文图 5.1(a) 量取的 16 个点，多数位于对角线上方")


# --------------------------------------------------------------------------
# 10. evidence ladder
# --------------------------------------------------------------------------
def chart_ladder():
    W, H = 960, 330
    tiers = [
        ("L1", "合成波形，已知真值", "只证明算法自洽，不证明数据", "var(--gold)"),
        ("L2", "真实 PulseBat 处理表", "能对账 Table 5.1 / 跨容量 / SOC 形状", "var(--teal)"),
        ("L3", "模型生成数据", "只证明机制方向，幅度不可引用", "var(--faint)"),
    ]
    b = []
    for i, (tag, title, note, col) in enumerate(tiers):
        y = 50 + i * 88
        xx = 90 + i * 45
        b.append(rect(xx, y, 780 - i * 90, 62, "var(--card)", 'stroke="var(--rule)" rx="3"'))
        b.append(rect(xx, y, 6, 62, col))
        b.append(t(xx + 22, y + 27, tag, "ttl", "start"))
        b.append(t(xx + 70, y + 27, title, "tick", "start", 'fill="var(--ink)"'))
        b.append(t(xx + 70, y + 48, note, "note", "start"))
    b.append(t(90, 318, "越往下越接近论文的原始条件；越往上越能独立重算。", "note", "start"))
    return svg("".join(b), W, H,
               "三层证据阶梯：合成验证、真实处理表、模型生成机制验证")


# --------------------------------------------------------------------------
# 11. next-step workstreams (deliberately no calendar dates)
# --------------------------------------------------------------------------
def chart_workplan():
    W, H = 960, 470
    lanes = [
        ("数据线", "var(--accent)", [
            ("10 Ah 原始波形", "9 只预选 · QC 501 点 / 5 s"),
            ("配对检验", "同一电芯 · 同一 SOC · 只换提取"),
            ("归因 ΔRMSE", "端点法 vs 波形法"),
        ]),
        ("特征线", "var(--teal)", [
            ("U1 去泄漏", "按真实可用容量重标定 SOC"),
            ("增益是否保留", "SOC 已知 / 未知两种设定"),
            ("特征方案", "可部署 / 仅协议校准"),
        ]),
        ("评估线", "var(--gold)", [
            ("统一 benchmark", "3 类方法 · 同一划分与指标"),
            ("分选代价层", "漏检 / 误检 / 阈值"),
            ("决策图", "什么时候用脉冲阻抗"),
        ]),
    ]
    b = []
    xs = [110, 370, 630]
    for i, (name, col, boxes) in enumerate(lanes):
        y = 52 + i * 100
        b.append(ln(30, y + 8, 78, y + 8, "axis", f'stroke="{col}" stroke-width="3"'))
        b.append(t(30, y + 30, name, "ttl", "start"))
        for j, (title, sub) in enumerate(boxes):
            x = xs[j]
            b.append(rect(x, y, 230, 64, "var(--card)",
                          'stroke="var(--rule)" stroke-width="1" rx="3"'))
            b.append(rect(x, y, 4, 64, col))
            b.append(t(x + 16, y + 26, title, "ttl", "start"))
            b.append(t(x + 16, y + 47, sub, "note", "start"))
            if j < 2:
                b.append(ln(x + 236, y + 32, x + 258, y + 32, "arrow",
                            'marker-end="url(#ar2)"'))
        # route down the right margin, then into the delivery box
        b.append(ln(xs[2] + 230, y + 32, 884, y + 32, "arrow", 'stroke="var(--faint)"'))
        b.append(ln(884, y + 32, 884, 358, "arrow", 'stroke="var(--faint)"'))
    b.append(ln(884, 358, 747, 358, "arrow", 'stroke="var(--faint)"'))
    b.append(ln(747, 358, 747, 380, "arrow", 'marker-end="url(#ar2)"'))
    b.append(rect(630, 382, 230, 52, "var(--ink)", 'rx="3"'))
    b.append(t(745, 414, "可复现包 + 报告", "ttl", "middle", 'style="fill:var(--paper)"'))
    b.append(t(30, 462, "优先顺序：数据 → 特征 → 评估；任何一环失败，都如实报告缺口，不猜结论。",
               "note", "start"))
    defs = ('<defs><marker id="ar2" viewBox="0 0 10 10" refX="9" refY="5" '
            'markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
            '<path d="M 0 0 L 10 5 L 0 10 z" fill="var(--muted)"/></marker></defs>')
    return svg(defs + "".join(b), W, H,
               "下一步的三条工作线：数据配对、特征去泄漏、评估与决策图，最终汇成可复现包")


CHARTS = {
    "{{CHART_DUMBBELL}}": chart_dumbbell,
    "{{CHART_PIPELINE}}": chart_pipeline,
    "{{CHART_PROTOCOL}}": chart_protocol,
    "{{CHART_ABLATION}}": chart_lmo_paths,
    "{{CHART_CORR}}": chart_corr,
    "{{CHART_SVD}}": chart_svd,
    "{{CHART_CROSS}}": chart_cross,
    "{{CHART_SOC}}": chart_soc,
    "{{CHART_TWOPATH}}": chart_twopath,
    "{{CHART_SCATTER}}": chart_scatter,
    "{{CHART_LADDER}}": chart_ladder,
    "{{CHART_WORKPLAN}}": chart_workplan,
}


def main():
    template_path = os.path.join(ROOT, "tools", "briefing_template.html")
    with open(template_path, encoding="utf-8") as f:
        html = f.read()
    for token, fn in CHARTS.items():
        if token not in html:
            print(f"warning: {token} not used in template")
            continue
        html = html.replace(token, fn())
    if "{{" in html:
        leftover = html[html.index("{{"):html.index("{{") + 40]
        raise SystemExit(f"unreplaced placeholder near: {leftover!r}")
    out_path = os.path.join(ROOT, "briefing.html")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"wrote {out_path} ({os.path.getsize(out_path) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
